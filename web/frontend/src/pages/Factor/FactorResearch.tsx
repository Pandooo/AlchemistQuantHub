import React, { useEffect, useState } from 'react';
import { Typography, Tag, Empty, Spin, Input, Tabs, Tooltip, Button } from 'antd';
import {
  SearchOutlined, FileTextOutlined, CodeOutlined,
  CheckCircleOutlined, ExperimentOutlined, AimOutlined,
  AppstoreAddOutlined, MenuFoldOutlined, MenuUnfoldOutlined,
  OrderedListOutlined, UpOutlined, DownOutlined,
} from '@ant-design/icons';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from '../../api/client';
import RoundsViewer from '../../components/shared/RoundsViewer';
import DocPreview from '../../components/shared/DocPreview';
import CodeEditor from '../../components/shared/CodeEditor';
import FactorDataTopology from './_components/FactorDataTopology';
import ExperiencePool from './_components/ExperiencePool';
import AgentMarketResearchTrainingMonitor from './_components/AgentMarketResearchTrainingMonitor';
import UiErrorBoundary from '../../components/shared/UiErrorBoundary';
import ResearchProgress from '../../components/shared/ResearchProgress';

const { Text } = Typography;

interface ResearchFactor {
  name: string;
  research_key: string;
  user: string;
  path: string;
  plugin: string;
  method: string;
  has_spec: boolean;
  has_align: boolean;
  has_code: boolean;
  has_standard: boolean;
  phase: string;
  round_count: number;
  latest_round: number;
  align_kind: string;       // "" | "spec-only" | "r{N}"
  mtime: string;
  title: string;
  factor_code: string;
  factor_name: string;
  category: string;
  style: string;
  frequency: string;
  source: string;
}

interface FactorDetail extends ResearchFactor {
  spec: string;
  code: string;
  align: string;
}

const STYLE_COLORS: Record<string, string> = {
  value: 'blue', momentum: 'orange', volatility: 'red', quality: 'green',
  growth: 'purple', liquidity: 'cyan', profit: 'green', sentiment: 'magenta',
  size: 'geekblue', reversal: 'volcano', other: 'default',
};

const PHASE_CONFIG: Record<string, { label: string; color: string; icon: React.ReactNode }> = {
  spec: { label: 'SPEC', color: 'default', icon: <FileTextOutlined /> },
  construct: { label: '构建', color: 'processing', icon: <CodeOutlined /> },
  backtest: { label: '回测', color: 'warning', icon: <ExperimentOutlined /> },
  align: { label: '对齐', color: 'success', icon: <CheckCircleOutlined /> },
  standard: { label: '标准化', color: 'gold', icon: <AppstoreAddOutlined /> },
};

/** 进度短标签: SPEC / 构建(r{N}) / 回测(r{N}) / 对齐(spec-only|r{N}) / 标准化 */
function phaseShortLabel(f: ResearchFactor): string {
  const base = PHASE_CONFIG[f.phase]?.label || f.phase;
  if (f.phase === 'construct' && f.latest_round > 0) return `${base}(r${f.latest_round})`;
  if (f.phase === 'construct') return base;
  if (f.phase === 'backtest') return `${base}(r${f.latest_round || f.round_count || 1})`;
  if (f.phase === 'align') return `${base}(${f.align_kind || 'spec-only'})`;
  return base;
}

function researchItemKey(f: ResearchFactor): string {
  return f.research_key || f.path || f.name;
}

function latestStatusLabel(f: ResearchFactor): string {
  if (f.has_standard) return '已标准化';
  if (f.phase === 'align') return `已对齐 ${f.align_kind || ''}`.trim();
  if (f.phase === 'backtest') return `已回测 r${f.latest_round || f.round_count || 1}`;
  if (f.phase === 'construct') return f.latest_round > 0 ? `构建 r${f.latest_round}` : '已构建';
  if (f.has_spec) return 'SPEC 就绪';
  return '待启动';
}

// 从 factor.py 代码文本里抽 Dependency("xxx", ...) 的第一个字符串参数 + VAR = "xxx" 间接引用
function extractMatrixDeps(code: string): string[] {
  if (!code) return [];
  const varMap: Record<string, string> = {};
  for (const m of code.matchAll(/^([A-Za-z_]\w*)\s*=\s*"([^"]+)"/gm)) {
    varMap[m[1]] = m[2];
  }
  const seen = new Set<string>();
  const out: string[] = [];
  for (const m of code.matchAll(/Dependency\(\s*"([^"]+)"/g)) {
    if (!seen.has(m[1])) { seen.add(m[1]); out.push(m[1]); }
  }
  for (const m of code.matchAll(/Dependency\(\s*([A-Za-z_]\w+)\s*[,)]/g)) {
    const v = varMap[m[1]];
    if (v && !seen.has(v)) { seen.add(v); out.push(v); }
  }
  return out;
}

const FactorResearch: React.FC = () => {
  const [search, setSearch] = useState('');
  const [selectedKey, setSelectedKey] = useState<string>('');
  const [detailTab, setDetailTab] = useState('spec');
  const [listCollapsed, setListCollapsed] = useState(false);
  const [progressCollapsed, setProgressCollapsed] = useState(false);
  const queryClient = useQueryClient();

  const { data, isLoading } = useQuery({
    queryKey: ['factor-research'],
    queryFn: () => apiFetch<{ items: ResearchFactor[]; total: number }>('/factor/research'),
  });

  const { data: detailData } = useQuery({
    queryKey: ['factor-research-detail', selectedKey],
    queryFn: () => apiFetch<FactorDetail>(`/factor/research-detail/${encodeURIComponent(selectedKey)}`),
    enabled: !!selectedKey,
  });

  const handleSaveCode = async (code: string) => {
    const res = await apiFetch<{ ok?: boolean; path?: string; error?: string }>(
      `/factor/research-detail/${encodeURIComponent(selectedKey)}/save`,
      { method: 'POST', body: JSON.stringify({ code }) },
    );
    if (!res.ok) throw new Error(res.error || '未知错误');
    await queryClient.invalidateQueries({ queryKey: ['factor-research-detail', selectedKey] });
    // factor.py 改动会影响 research-factors AST 结果 → 数据拓扑也需刷新
    await queryClient.invalidateQueries({ queryKey: ['factor-research-factors', selectedKey] });
  };

  const items = data?.items || [];
  const filtered = items.filter((f) => {
    if (!search) return true;
    const q = search.toLowerCase();
    return f.name.includes(q)
      || (f.factor_name || '').includes(q)
      || (f.factor_code || '').toLowerCase().includes(q)
      || (f.style || '').includes(q)
      || (f.user || '').includes(q)
      || (f.plugin || '').includes(q)
      || (f.method || '').includes(q);
  });

  const byStyle = filtered.reduce<Record<string, ResearchFactor[]>>((acc, f) => {
    const s = f.style || f.category || 'other';
    (acc[s] ||= []).push(f);
    return acc;
  }, {});

  const hasTrainingMonitorPage = detailData?.name === 'agent_market_research_training';

  useEffect(() => {
    if (filtered.length === 0) return;
    const selectedVisible = filtered.some((f) => researchItemKey(f) === selectedKey);
    if (!selectedKey || !selectedVisible) {
      setSelectedKey(researchItemKey(filtered[0]));
      setDetailTab('spec');
    }
  }, [filtered, selectedKey]);

  if (isLoading) {
    return <div style={{ flex: 1, display: 'flex', justifyContent: 'center', alignItems: 'center' }}><Spin /></div>;
  }

  return (
    <div style={{ flex: 1, display: 'flex', overflow: 'hidden' }}>
      {/* 因子列表 */}
      <div style={{
        width: listCollapsed ? 0 : 280,
        minWidth: listCollapsed ? 0 : 280,
        background: 'var(--bg-sidebar)',
        borderRight: listCollapsed ? 0 : '1px solid var(--line)',
        display: 'flex',
        flexDirection: 'column',
        overflow: 'hidden',
        transition: 'width 160ms ease, min-width 160ms ease',
      }}>
        <div style={{ padding: '12px 12px 8px', display: 'flex', alignItems: 'center', gap: 8, flexShrink: 0 }}>
          <Input
            prefix={<SearchOutlined />}
            placeholder="搜索研究因子..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            size="small"
            style={{ flex: 1 }}
          />
          <Text type="secondary" style={{ fontSize: 11, whiteSpace: 'nowrap' }}>{filtered.length}</Text>
        </div>
        <div style={{ flex: 1, overflow: 'auto', padding: '0 4px', minHeight: 0 }}>
          {filtered.length === 0 ? (
            <Empty description="暂无研究因子" style={{ marginTop: 40 }} />
          ) : (
            Object.entries(byStyle).map(([style, factors]) => (
              <div key={style}>
                <div style={{ padding: '8px 8px 4px', fontSize: 11, fontWeight: 600, color: 'var(--muted)', textTransform: 'uppercase' }}>
                  {style} ({factors.length})
                </div>
                {factors.map((f) => {
                  const phaseConf = PHASE_CONFIG[f.phase] || PHASE_CONFIG.spec;
                  const itemKey = researchItemKey(f);
                  const statusLabel = latestStatusLabel(f);
                  const phaseLabel = phaseShortLabel(f);
                  return (
                    <div
                      key={itemKey}
                      onClick={() => { setSelectedKey(itemKey); setDetailTab('spec'); }}
                      style={{
                        padding: '6px 8px', borderRadius: 4, cursor: 'pointer',
                        background: selectedKey === itemKey ? 'var(--accent-soft)' : 'transparent',
                        marginBottom: 1,
                      }}
                    >
                      <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 6 }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 4, flex: 1, minWidth: 0 }}>
                          <Tooltip title={phaseConf.label}>
                            <span style={{ fontSize: 10, color: 'var(--muted)' }}>{phaseConf.icon}</span>
                          </Tooltip>
                          <Tooltip title={`factor_name: ${f.factor_name || f.name}`}>
                            <Text strong style={{ fontSize: 12, minWidth: 0 }} ellipsis>
                              {f.factor_name || f.name}
                            </Text>
                          </Tooltip>
                        </div>
                        <Tooltip title={`最新状态: ${statusLabel} · 阶段: ${phaseLabel}`}>
                          <Tag color={phaseConf.color} style={{ fontSize: 10, lineHeight: '16px', padding: '0 4px', margin: 0 }}>
                            {statusLabel}
                          </Tag>
                        </Tooltip>
                      </div>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 4, marginTop: 4, flexWrap: 'wrap' }}>
                        <Tooltip title={`factor_code: ${f.factor_code || f.name}`}>
                          <Tag style={{ fontSize: 10, lineHeight: '16px', padding: '0 4px', margin: 0, fontFamily: 'var(--font-mono)' }}>
                            {f.factor_code || f.name}
                          </Tag>
                        </Tooltip>
                        <Tooltip title={`pipeline_method.plugin: ${f.plugin || 'unknown'}`}>
                          <Tag color="geekblue" style={{ fontSize: 10, lineHeight: '16px', padding: '0 4px', margin: 0 }}>
                            {f.plugin || 'unknown-plugin'}
                          </Tag>
                        </Tooltip>
                        {f.style || f.category ? (
                          <Text type="secondary" style={{ fontSize: 11 }}>{f.style || f.category}</Text>
                        ) : null}
                        <Text type="secondary" style={{ fontSize: 11 }}>· {f.user}</Text>
                        {f.method && <Text type="secondary" style={{ fontSize: 11 }}>· {f.method}</Text>}
                      </div>
                    </div>
                  );
                })}
              </div>
            ))
          )}
        </div>
      </div>

      {/* 详情区 */}
      <div style={{ flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden', minHeight: 0 }}>
        {!selectedKey ? (
          <div style={{ flex: 1, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 12 }}>
            <AimOutlined style={{ fontSize: 40, color: 'var(--muted)' }} />
            <Text type="secondary">从左侧选择一个研究因子查看详情</Text>
          </div>
        ) : !detailData ? (
          <div style={{ flex: 1, display: 'flex', justifyContent: 'center', alignItems: 'center' }}><Spin /></div>
        ) : (
          <>
            {/* 标题行 */}
            <div style={{ padding: '8px 16px 4px', flexShrink: 0 }}>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, minWidth: 0 }}>
                  <Tooltip title={listCollapsed ? '展开因子列表' : '收起因子列表'}>
                    <Button
                      size="small"
                      type="text"
                      icon={listCollapsed ? <MenuUnfoldOutlined /> : <MenuFoldOutlined />}
                      onClick={() => setListCollapsed((v) => !v)}
                    />
                  </Tooltip>
                  <Text strong style={{ fontSize: 14 }} ellipsis>{detailData.factor_name || detailData.name}</Text>
                  {detailData.style && <Tag color={STYLE_COLORS[detailData.style]}>{detailData.style}</Tag>}
                  {detailData.frequency && <Tag>{detailData.frequency}</Tag>}
                  <Tag color={PHASE_CONFIG[detailData.phase]?.color}>{PHASE_CONFIG[detailData.phase]?.label}</Tag>
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 4, flexShrink: 0 }}>
                  <Tooltip title={progressCollapsed ? '展开流程进度' : '收起流程进度'}>
                    <Button
                      size="small"
                      type="text"
                      icon={progressCollapsed ? <DownOutlined /> : <UpOutlined />}
                      onClick={() => setProgressCollapsed((v) => !v)}
                    />
                  </Tooltip>
                  <OrderedListOutlined style={{ color: 'var(--muted)', fontSize: 13 }} />
                </div>
              </div>
            </div>

            {/* 进度面板 (标题下方, tabs 上方) — antd Steps 替代 auto-factor-replicate:factor ASCII 表格 */}
            {!progressCollapsed && (
              <ResearchProgress
                itemName={selectedKey}
                apiPrefix="/factor"
                pluginName={detailData.plugin || 'auto-factor-replicate'}
              />
            )}

            {/* Tab 切换 */}
            <div style={{ padding: '4px 16px 0', borderBottom: '1px solid var(--line)', flexShrink: 0 }}>
              <Tabs
                activeKey={detailTab}
                onChange={setDetailTab}
                size="small"
                items={[
                  { key: 'spec', label: 'SPEC' },
                  { key: 'code', label: '代码' },
                  ...(detailData.align ? [{ key: 'align', label: '对齐报告' }] : []),
                  ...(detailData.round_count > 0 ? [{ key: 'rounds', label: `轮次 (${detailData.round_count})` }] : []),
                  { key: 'data-topology', label: '数据拓扑' },
                  { key: 'experience', label: '经验池' },
                  ...(hasTrainingMonitorPage ? [{ key: 'training-monitor', label: '训练监控' }] : []),
                ]}
                style={{ marginBottom: 0 }}
              />
            </div>
            {detailTab === 'rounds' ? (
              <RoundsViewer itemName={selectedKey} apiPrefix="/factor" />
            ) : detailTab === 'training-monitor' ? (
              <UiErrorBoundary
                scope="训练监控专项"
                resetKey={`${selectedKey}:${detailTab}`}
              >
                <AgentMarketResearchTrainingMonitor researchKey={selectedKey} />
              </UiErrorBoundary>
            ) : detailTab === 'data-topology' ? (
              <FactorDataTopology
                factorName={detailData.name}
                factorCode={detailData.factor_code || detailData.name}
                lookupKey={selectedKey}
                matrixDeps={extractMatrixDeps(detailData.code)}
                research
                style={detailData.style || detailData.category}
              />
            ) : detailTab === 'experience' ? (
              <ExperiencePool factorName={detailData.name} lookupKey={selectedKey} />
            ) : detailTab === 'code' ? (
              <CodeEditor
                code={detailData.code}
                editorKey={selectedKey}
                title={
                  <>
                    <Text strong style={{ fontFamily: 'var(--font-mono)' }}>
                      {detailData.factor_code || detailData.name}
                    </Text>
                    <Text type="secondary">{detailData.path}/exploration/factor.py</Text>
                  </>
                }
                onSave={handleSaveCode}
                emptyHint="无代码 — 使用 /auto-factor-replicate:construct 构建"
              />
            ) : (
              <div style={{ flex: 1, overflow: 'auto', padding: 16, minHeight: 0 }}>
                {detailTab === 'spec' && (
                  <DocPreview
                    content={detailData.spec}
                    kind="markdown"
                    empty="无 SPEC 内容"
                  />
                )}
                {detailTab === 'align' && (
                  <DocPreview
                    content={detailData.align}
                    kind="markdown"
                    empty="无对齐报告"
                  />
                )}
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
};

export default FactorResearch;
