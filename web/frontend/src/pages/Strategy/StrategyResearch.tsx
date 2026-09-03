import React, { Suspense, useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Typography, Tag, Empty, Spin, Input, Tabs, Tooltip, Button } from 'antd';
import {
  SearchOutlined, FileTextOutlined, CodeOutlined,
  CheckCircleOutlined, ExperimentOutlined, AimOutlined,
  LineChartOutlined, MenuFoldOutlined, MenuUnfoldOutlined,
  OrderedListOutlined, UpOutlined, DownOutlined,
  BarChartOutlined,
} from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '../../api/client';
import RoundsViewer from '../../components/shared/RoundsViewer';
import DocPreview from '../../components/shared/DocPreview';
import ResearchProgress from '../../components/shared/ResearchProgress';
import StrategyTracking from './StrategyTracking';

const StrategyBacktest = React.lazy(() => import('./StrategyBacktest'));
const AiFactorDomainMonitorResults = React.lazy(() => import('./AiFactorDomainMonitorResults'));
const AiFactorMomentumTimingResearch = React.lazy(() => import('./AiFactorMomentumTimingResearch'));

const { Text } = Typography;

interface ResearchStrategy {
  name: string;
  research_key: string;
  user: string;
  category: string;
  path: string;
  plugin: string;
  method: string;
  pipeline_method?: { plugin?: string; method?: string; workflow_kind?: string };
  has_spec: boolean;
  has_align: boolean;
  has_code: boolean;
  phase: string;
  rounds: { round: string; has_report: boolean; has_results: boolean }[];
  mtime: string;
  title: string;
  source: string;
  strategy_code: string;
  strategy_name: string;
  horizon: string;
  asset: string;
  turnover: string;
}

interface StrategyDetail extends ResearchStrategy {
  spec: string;
  code: string;
  align: string;
  layer: string;
}

const CATEGORY_COLORS: Record<string, string> = {
  active: 'blue', rotation: 'orange', timing: 'purple',
  enhancement: 'green', arbitrage: 'cyan', cta: 'red',
};

const PHASE_CONFIG: Record<string, { label: string; color: string; icon: React.ReactNode }> = {
  spec: { label: 'SPEC', color: 'default', icon: <FileTextOutlined /> },
  construct: { label: '构建', color: 'processing', icon: <CodeOutlined /> },
  backtest: { label: '回测', color: 'warning', icon: <ExperimentOutlined /> },
  align: { label: '对齐', color: 'success', icon: <CheckCircleOutlined /> },
};

const DEFAULT_STRATEGY_NAME = 'factor_momentum_tracking';

const isHorseRacingStrategy = (s?: ResearchStrategy | StrategyDetail | null) =>
  s?.name === 'factor_momentum_tracking';

const isAiFactorDomainMonitor = (s?: ResearchStrategy | StrategyDetail | null) =>
  s?.name === 'ai_factor_domain_monitor'
  || s?.strategy_code === 'AI_FACTOR_DOMAIN_MONITOR_V1';

const isFactorDomainMonitor = (s?: ResearchStrategy | StrategyDetail | null) =>
  s?.name === 'factor_domain_monitor'
  || s?.strategy_code === 'FACTOR_DOMAIN_MONITOR_V1';

const StrategyResearch: React.FC = () => {
  const [searchParams, setSearchParams] = useSearchParams();
  const urlStrategy = searchParams.get('code') || '';
  const [search, setSearch] = useState('');
  const [selectedKey, setSelectedKey] = useState<string>(urlStrategy);
  const [detailTab, setDetailTab] = useState('spec');
  const [listCollapsed, setListCollapsed] = useState(false);
  const [progressCollapsed, setProgressCollapsed] = useState(false);

  const { data, isLoading } = useQuery({
    queryKey: ['strategy-research'],
    queryFn: () => apiFetch<{ items: ResearchStrategy[]; total: number }>('/strategy/research'),
  });

  const { data: detailData } = useQuery({
    queryKey: ['strategy-detail', selectedKey],
    queryFn: () => apiFetch<StrategyDetail>(`/strategy/detail/${encodeURIComponent(selectedKey)}`),
    enabled: !!selectedKey,
  });

  const items = data?.items || [];
  const itemKeyOf = (s: ResearchStrategy) => s.research_key || s.path || s.name;
  const isCommitteeStrategy = (s?: ResearchStrategy | StrategyDetail | null) => (
    s?.method === 'committee_factor_allocation'
    || s?.pipeline_method?.method === 'committee_factor_allocation'
  );
  const filtered = items.filter((s) => {
    if (!search) return true;
    const q = search.toLowerCase();
    return s.name.includes(q)
      || (s.strategy_name || '').includes(q)
      || (s.category || '').includes(q)
      || (s.user || '').includes(q)
      || (s.plugin || '').includes(q)
      || (s.method || '').includes(q);
  });

  const byCategory = filtered.reduce<Record<string, ResearchStrategy[]>>((acc, s) => {
    const c = s.category || 'other';
    (acc[c] ||= []).push(s);
    return acc;
  }, {});

  const selectedStrategy = useMemo(
    () => items.find((s) => itemKeyOf(s) === selectedKey),
    [items, selectedKey],
  );

  const selectStrategy = (key: string) => {
    setSelectedKey(key);
    const s = items.find((it) => itemKeyOf(it) === key);
    const code = s?.name || key;
    setSearchParams({ code }, { replace: true });
  };

  useEffect(() => {
    if (!items.length) return;
    if (selectedKey) {
      const current = items.find((s) => itemKeyOf(s) === selectedKey || s.name === selectedKey);
      if (current && detailTab === 'spec') {
        if (isHorseRacingStrategy(current)) setDetailTab('backtest');
        else if (isCommitteeStrategy(current)) setDetailTab('tracking');
      }
      return;
    }
    const fromUrl = urlStrategy
      ? items.find((s) => s.name === urlStrategy || itemKeyOf(s) === urlStrategy)
      : null;
    const preferred = fromUrl
      || items.find((s) => s.name === DEFAULT_STRATEGY_NAME)
      || items.find((s) => isCommitteeStrategy(s))
      || items[0];
    const key = itemKeyOf(preferred);
    setSelectedKey(key);
    const defaultTab = isHorseRacingStrategy(preferred) ? 'backtest'
      : isCommitteeStrategy(preferred) ? 'tracking' : 'spec';
    setDetailTab(defaultTab);
    setSearchParams({ code: preferred.name }, { replace: true });
  }, [items]);

  if (isLoading) {
    return <div style={{ flex: 1, display: 'flex', justifyContent: 'center', alignItems: 'center' }}><Spin /></div>;
  }

  return (
    <div style={{ flex: 1, display: 'flex', overflow: 'hidden' }}>
      {/* 策略列表 */}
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
            placeholder="搜索研究策略..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            size="small"
            style={{ flex: 1 }}
          />
          <Text type="secondary" style={{ fontSize: 11, whiteSpace: 'nowrap' }}>{filtered.length}</Text>
        </div>
        <div style={{ flex: 1, overflow: 'auto', padding: '0 4px', minHeight: 0 }}>
          {filtered.length === 0 ? (
            <Empty description="暂无研究策略" style={{ marginTop: 40 }} />
          ) : (
            Object.entries(byCategory).map(([cat, strategies]) => (
              <div key={cat}>
                <div style={{ padding: '8px 8px 4px', fontSize: 11, fontWeight: 600, color: 'var(--muted)', textTransform: 'uppercase' }}>
                  {cat} ({strategies.length})
                </div>
                {strategies.map((s) => {
                  const phaseConf = PHASE_CONFIG[s.phase] || PHASE_CONFIG.spec;
                  const itemKey = itemKeyOf(s);
                  return (
                    <div
                      key={itemKey}
                      onClick={() => {
                        selectStrategy(itemKey);
                        setDetailTab(isHorseRacingStrategy(s) ? 'backtest' : isCommitteeStrategy(s) ? 'tracking' : 'spec');
                      }}
                      style={{
                        padding: '6px 8px', borderRadius: 4, cursor: 'pointer',
                        background: selectedKey === itemKey ? 'var(--accent-soft)' : 'transparent',
                        marginBottom: 1,
                      }}
                    >
                      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 4, flex: 1, minWidth: 0 }}>
                          <Tooltip title={phaseConf.label}>
                            <span style={{ fontSize: 10, color: 'var(--muted)' }}>{phaseConf.icon}</span>
                          </Tooltip>
                          <Text strong style={{ fontSize: 12 }} ellipsis>{s.strategy_name || s.name}</Text>
                        </div>
                        <Tag color={CATEGORY_COLORS[s.category] || 'default'} style={{ fontSize: 10, lineHeight: '16px', padding: '0 4px', margin: 0 }}>
                          {s.category}
                        </Tag>
                      </div>
                      <div style={{ display: 'flex', gap: 4, marginTop: 2 }}>
                        <Text type="secondary" style={{ fontSize: 11, fontFamily: 'var(--font-mono)' }}>{s.strategy_code || s.name}</Text>
                        {s.horizon && <Text type="secondary" style={{ fontSize: 11 }}>· {s.horizon}</Text>}
                        <Text type="secondary" style={{ fontSize: 11 }}>· {s.user}</Text>
                        {s.method && <Text type="secondary" style={{ fontSize: 11 }}>· {s.method}</Text>}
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
            <Text type="secondary">从左侧选择一个研究策略查看详情</Text>
          </div>
        ) : !detailData ? (
          <div style={{ flex: 1, display: 'flex', justifyContent: 'center', alignItems: 'center' }}><Spin /></div>
        ) : (
          <>
            {/* 标题行 */}
            <div style={{ padding: '8px 16px 4px', flexShrink: 0 }}>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, minWidth: 0 }}>
                  <Tooltip title={listCollapsed ? '展开策略列表' : '收起策略列表'}>
                    <Button
                      size="small"
                      type="text"
                      icon={listCollapsed ? <MenuUnfoldOutlined /> : <MenuFoldOutlined />}
                      onClick={() => setListCollapsed((v) => !v)}
                    />
                  </Tooltip>
                  <Text strong style={{ fontSize: 14 }} ellipsis>{detailData.strategy_name || detailData.name}</Text>
                  {detailData.category && <Tag color={CATEGORY_COLORS[detailData.category]}>{detailData.category}</Tag>}
                  {detailData.horizon && <Tag>{detailData.horizon}</Tag>}
                  {detailData.asset && <Tag>{detailData.asset}</Tag>}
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

            {!progressCollapsed && <ResearchProgress itemName={selectedKey} apiPrefix="/strategy" />}

            <div style={{ padding: '4px 16px 0', borderBottom: '1px solid var(--line)', flexShrink: 0 }}>
              <Tabs
                activeKey={detailTab}
                onChange={setDetailTab}
                size="small"
                items={[
                  ...(isHorseRacingStrategy(detailData || selectedStrategy) ? [{ key: 'backtest', label: '回测', icon: <BarChartOutlined /> }] : []),
                  ...(isCommitteeStrategy(detailData || selectedStrategy) ? [{ key: 'tracking', label: '跟踪', icon: <LineChartOutlined /> }] : []),
                  { key: 'spec', label: 'SPEC' },
                  { key: 'code', label: '代码' },
                  ...(detailData.align ? [{ key: 'align', label: '对齐报告' }] : []),
                  ...(detailData.rounds && detailData.rounds.length > 0 ? [{ key: 'rounds', label: `轮次 (${detailData.rounds.length})` }] : []),
                  ...(isFactorDomainMonitor(detailData || selectedStrategy) ? [{ key: 'factor-domain-results', label: '多维结果', icon: <BarChartOutlined /> }] : []),
                  ...(isAiFactorDomainMonitor(detailData || selectedStrategy) ? [{ key: 'multi-domain-results', label: '多维结果', icon: <BarChartOutlined /> }] : []),
                  ...(
                    isAiFactorDomainMonitor(detailData || selectedStrategy)
                    || isFactorDomainMonitor(detailData || selectedStrategy)
                      ? [{ key: 'momentum-timing', label: '动量研究', icon: <LineChartOutlined /> }]
                      : []
                  ),
                ]}
                style={{ marginBottom: 0 }}
              />
            </div>
            {detailTab === 'backtest' ? (
              <Suspense fallback={<div style={{ flex: 1, display: 'flex', justifyContent: 'center', alignItems: 'center' }}><Spin /></div>}>
                <StrategyBacktest strategyKey={selectedKey} initialRound={searchParams.get('round') || undefined} />
              </Suspense>
            ) : detailTab === 'tracking' ? (
              <StrategyTracking strategyKey={selectedKey} />
            ) : detailTab === 'rounds' ? (
              <RoundsViewer itemName={selectedKey} apiPrefix="/strategy" />
            ) : detailTab === 'multi-domain-results' ? (
              <Suspense fallback={<div style={{ flex: 1, display: 'flex', justifyContent: 'center', alignItems: 'center' }}><Spin /></div>}>
                <AiFactorDomainMonitorResults />
              </Suspense>
            ) : detailTab === 'factor-domain-results' ? (
              <Suspense fallback={<div style={{ flex: 1, display: 'flex', justifyContent: 'center', alignItems: 'center' }}><Spin /></div>}>
                <AiFactorDomainMonitorResults
                  apiBase="/strategy/factor-domain-monitor"
                  pageTitle="传统因子 + current AI · 多域监控结果"
                  factorTitle="因子"
                  showCategoryFilter
                />
              </Suspense>
            ) : detailTab === 'momentum-timing' ? (
              <Suspense fallback={<div style={{ flex: 1, display: 'flex', justifyContent: 'center', alignItems: 'center' }}><Spin /></div>}>
                <AiFactorMomentumTimingResearch
                  apiBase={
                    isFactorDomainMonitor(detailData || selectedStrategy)
                      ? '/strategy/factor-domain-monitor'
                      : '/strategy/ai-factor-domain-monitor'
                  }
                  pageTitle={
                    isFactorDomainMonitor(detailData || selectedStrategy)
                      ? '传统因子 + current AI · 指标十分位动量研究'
                      : 'AI 因子 · 指标四分位动量研究'
                  }
                />
              </Suspense>
            ) : (
              <div style={{ flex: 1, overflow: 'auto', padding: 16, minHeight: 0 }}>
                {detailTab === 'spec' && (
                  <DocPreview
                    content={detailData.spec}
                    kind="markdown"
                    empty="无 SPEC 内容"
                  />
                )}
                {detailTab === 'code' && (
                  <DocPreview
                    content={detailData.code}
                    kind="code"
                    empty="无代码 — 使用 /auto-strategy-replicate:construct 构建"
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

export default StrategyResearch;
