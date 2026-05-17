import React, { useState } from 'react';
import { Typography, Tag, Empty, Spin, Input, Card, Drawer, Button } from 'antd';
import {
  SearchOutlined, FileTextOutlined, CodeOutlined,
  CheckCircleOutlined, ExperimentOutlined, AimOutlined,
  RocketOutlined, ClockCircleOutlined,
} from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '../../api/client';

const { Text, Title, Paragraph } = Typography;

interface ResearchStrategy {
  name: string;
  user: string;
  category: string;
  path: string;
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

interface StrategyDetail {
  spec: string;
  code: string;
  align: string;
  layer: string;
}

const CATEGORY_COLORS: Record<string, string> = {
  active: 'blue',
  rotation: 'orange',
  timing: 'purple',
  enhancement: 'green',
  arbitrage: 'cyan',
  cta: 'red',
};

const PHASE_CONFIG: Record<string, { label: string; color: string; icon: React.ReactNode }> = {
  spec: { label: 'SPEC', color: 'default', icon: <FileTextOutlined /> },
  construct: { label: '构建', color: 'processing', icon: <CodeOutlined /> },
  backtest: { label: '回测', color: 'warning', icon: <ExperimentOutlined /> },
  align: { label: '对齐', color: 'success', icon: <CheckCircleOutlined /> },
};

const Research: React.FC = () => {
  const [search, setSearch] = useState('');
  const [selectedName, setSelectedName] = useState<string | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);

  const { data, isLoading } = useQuery({
    queryKey: ['strategy-research'],
    queryFn: () => apiFetch<{ items: ResearchStrategy[]; total: number }>('/strategy/research'),
  });

  const { data: detailData } = useQuery({
    queryKey: ['strategy-detail', selectedName],
    queryFn: () => apiFetch<ResearchStrategy & StrategyDetail>(`/strategy/detail/${selectedName}`),
    enabled: !!selectedName,
  });

  const items = data?.items || [];
  const filtered = items.filter((s) => {
    if (!search) return true;
    const q = search.toLowerCase();
    return s.name.includes(q) || s.title.toLowerCase().includes(q) || s.category.includes(q) || s.user.includes(q);
  });

  const handleSelect = (name: string) => {
    setSelectedName(name);
    setDrawerOpen(true);
  };

  if (isLoading) {
    return <div style={{ flex: 1, display: 'flex', justifyContent: 'center', alignItems: 'center' }}><Spin /></div>;
  }

  return (
    <div style={{ flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
      <div style={{ padding: '16px 24px 8px', flexShrink: 0 }}>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <Input
            prefix={<SearchOutlined />}
            placeholder="搜索策略 (名称、标题、类别)..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            style={{ flex: 1, maxWidth: 500 }}
            allowClear
          />
          <Text type="secondary" style={{ fontSize: 12, whiteSpace: 'nowrap' }}>
            {filtered.length} 个策略
          </Text>
        </div>
      </div>

      <div style={{ flex: 1, overflow: 'auto', padding: '8px 24px 24px' }}>
        {filtered.length === 0 ? (
          <Empty
            description={items.length === 0 ? '暂无研究策略 — 使用 /auto-strategy:strategy 开始新策略研究' : '无匹配策略'}
            style={{ marginTop: 80 }}
          />
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            {filtered.map((s) => {
              const phaseConf = PHASE_CONFIG[s.phase] || PHASE_CONFIG.spec;
              return (
                <Card
                  key={s.path}
                  size="small"
                  hoverable
                  onClick={() => handleSelect(s.name)}
                  styles={{ body: { padding: '12px 16px' } }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4 }}>
                        <Text strong style={{ fontSize: 14 }}>{s.strategy_name || s.title || s.name}</Text>
                        <Tag icon={phaseConf.icon} color={phaseConf.color} style={{ fontSize: 11, margin: 0 }}>
                          {phaseConf.label}
                        </Tag>
                        <Tag color={CATEGORY_COLORS[s.category] || 'default'} style={{ fontSize: 11, margin: 0 }}>
                          {s.category}
                        </Tag>
                      </div>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                        <Text type="secondary" style={{ fontSize: 12, fontFamily: 'var(--font-mono)' }}>
                          {s.strategy_code || s.name}
                        </Text>
                        {s.horizon && <Tag style={{ fontSize: 10, margin: 0 }}>{s.horizon}</Tag>}
                        {s.asset && <Tag style={{ fontSize: 10, margin: 0 }}>{s.asset}</Tag>}
                        {s.turnover && <Tag style={{ fontSize: 10, margin: 0 }}>换手: {s.turnover}</Tag>}
                        <Text type="secondary" style={{ fontSize: 11 }}>
                          {s.user} · {s.mtime}
                        </Text>
                      </div>
                      {s.source && (
                        <Text type="secondary" style={{ fontSize: 11, display: 'block', marginTop: 2 }}>
                          来源: {s.source}
                        </Text>
                      )}
                    </div>
                    <div style={{ display: 'flex', gap: 4, flexShrink: 0, marginLeft: 12 }}>
                      {s.has_spec && <Tag style={{ fontSize: 10, margin: 0 }}>SPEC</Tag>}
                      {s.has_code && <Tag color="blue" style={{ fontSize: 10, margin: 0 }}>CODE</Tag>}
                      {s.has_align && <Tag color="green" style={{ fontSize: 10, margin: 0 }}>ALIGN</Tag>}
                      {s.rounds.length > 0 && (
                        <Tag color="orange" style={{ fontSize: 10, margin: 0 }}>
                          R{s.rounds.length}
                        </Tag>
                      )}
                    </div>
                  </div>
                </Card>
              );
            })}
          </div>
        )}
      </div>

      <Drawer
        title={detailData?.title || selectedName || '策略详情'}
        placement="right"
        width={640}
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
      >
        {detailData ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            <div style={{ padding: '8px 12px', background: 'var(--surface-subtle)', borderRadius: 6 }}>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 4 }}>
                {detailData.strategy_code && (
                  <Text style={{ fontFamily: 'var(--font-mono)', fontSize: 12 }}>{detailData.strategy_code}</Text>
                )}
                {detailData.category && <Tag>{detailData.category}</Tag>}
                {detailData.horizon && <Tag>{detailData.horizon}</Tag>}
                {detailData.asset && <Tag>{detailData.asset}</Tag>}
              </div>
              {detailData.source && <Text type="secondary" style={{ fontSize: 12 }}>来源: {detailData.source}</Text>}
            </div>

            {detailData.spec && (
              <div>
                <Text strong style={{ fontSize: 13, display: 'block', marginBottom: 4 }}>SPEC.md</Text>
                <pre style={{
                  background: 'var(--bg-panel)', border: '1px solid var(--line)',
                  borderRadius: 6, padding: 12, fontSize: 11, lineHeight: 1.5,
                  maxHeight: 400, overflow: 'auto', whiteSpace: 'pre-wrap',
                  fontFamily: 'var(--font-mono)',
                }}>
                  {detailData.spec}
                </pre>
              </div>
            )}

            {detailData.align && (
              <div>
                <Text strong style={{ fontSize: 13, display: 'block', marginBottom: 4 }}>ALIGN_REPORT.md</Text>
                <pre style={{
                  background: 'var(--bg-panel)', border: '1px solid var(--line)',
                  borderRadius: 6, padding: 12, fontSize: 11, lineHeight: 1.5,
                  maxHeight: 300, overflow: 'auto', whiteSpace: 'pre-wrap',
                  fontFamily: 'var(--font-mono)',
                }}>
                  {detailData.align}
                </pre>
              </div>
            )}

            {detailData.code && (
              <div>
                <Text strong style={{ fontSize: 13, display: 'block', marginBottom: 4 }}>strategy.py</Text>
                <pre style={{
                  background: 'var(--bg-panel)', border: '1px solid var(--line)',
                  borderRadius: 6, padding: 12, fontSize: 11, lineHeight: 1.5,
                  maxHeight: 400, overflow: 'auto', whiteSpace: 'pre-wrap',
                  fontFamily: 'var(--font-mono)',
                }}>
                  {detailData.code}
                </pre>
              </div>
            )}
          </div>
        ) : (
          <div style={{ display: 'flex', justifyContent: 'center', padding: 40 }}>
            <Spin />
          </div>
        )}
      </Drawer>
    </div>
  );
};

export default Research;
