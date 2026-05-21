import React, { useState } from 'react';
import { Input, Tabs, Button, Typography, Tooltip, Tag, Spin } from 'antd';
import { PlusOutlined, SearchOutlined, CheckCircleOutlined, WarningOutlined, CloseCircleOutlined } from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { apiFetch } from '../../api/client';
import FactorEditor from './_components/FactorEditor';
import FactorQuickCheck from './_components/FactorQuickCheck';
import FactorTopology from './_components/FactorTopology';
import FactorDataTopology from './_components/FactorDataTopology';
import GlobalTopology from './_components/GlobalTopology';

const { Text } = Typography;

export interface FactorMeta {
  factor_code: string;
  name: string;
  category: string;
  style: string;
  version?: string;
  package_version?: string;
  standard_path?: string;
  origin?: string;
  matrices?: string[];
}

interface FactorDataStatus {
  factor_code: string;
  name: string;
  style: string;
  matrix_deps: { name: string; exists: boolean; mtime: string }[];
  all_matrix_ok: boolean;
  matrix_count: number;
  cache_status: 'ok' | 'stale' | 'missing';
  cache_last_date: string;
  cache_gap_days: number;
}

const STYLE_COLORS: Record<string, string> = {
  value: 'blue', momentum: 'orange', volatility: 'red', quality: 'green',
  growth: 'purple', liquidity: 'cyan', profit: 'green', sentiment: 'magenta',
  size: 'geekblue', reversal: 'volcano', other: 'default',
};

const DataStatusDot: React.FC<{ status?: FactorDataStatus }> = ({ status }) => {
  if (!status) return null;
  const { cache_status, all_matrix_ok } = status;

  if (cache_status === 'ok' && all_matrix_ok) {
    return <Tooltip title={`数据正常 · 截止 ${status.cache_last_date}`}>
      <CheckCircleOutlined style={{ fontSize: 10, color: 'var(--success)' }} />
    </Tooltip>;
  }
  if (cache_status === 'missing' || !all_matrix_ok) {
    const msg = !all_matrix_ok ? 'Matrix 缺失' : 'Cache 缺失';
    return <Tooltip title={msg}>
      <CloseCircleOutlined style={{ fontSize: 10, color: '#ef4444' }} />
    </Tooltip>;
  }
  return <Tooltip title={`数据滞后 ${status.cache_gap_days} 天`}>
    <WarningOutlined style={{ fontSize: 10, color: '#d97706' }} />
  </Tooltip>;
};

const FactorWorkbench: React.FC = () => {
  const [search, setSearch] = useState('');
  const [selectedCode, setSelectedCode] = useState<string>('');
  const [activeTab, setActiveTab] = useState('editor');
  const navigate = useNavigate();

  const { data: catalogData, isLoading: catalogLoading } = useQuery({
    queryKey: ['factor-catalog'],
    queryFn: () => apiFetch<{ factors: FactorMeta[] }>('/factor/catalog'),
  });

  const { data: topoData } = useQuery({
    queryKey: ['factor-topology'],
    queryFn: () => apiFetch<{ factors: FactorMeta[] }>('/factor/topology'),
  });

  const { data: dataStatusResp } = useQuery({
    queryKey: ['factor-data-status'],
    queryFn: () => apiFetch<{ items: FactorDataStatus[] }>('/data/factor-data-status'),
  });

  const factors = catalogData?.factors || [];
  const topoFactors = topoData?.factors || [];
  const selected = factors.find((f) => f.factor_code === selectedCode) || factors[0];

  const dataStatusMap = new Map<string, FactorDataStatus>();
  for (const ds of dataStatusResp?.items || []) {
    dataStatusMap.set(ds.factor_code, ds);
  }

  const selectedDataStatus = selected ? dataStatusMap.get(selected.factor_code) : undefined;

  const filtered = factors.filter((f) => {
    if (!search) return true;
    const q = search.toLowerCase();
    return f.factor_code.toLowerCase().includes(q) || f.name.includes(q) || f.style.includes(q);
  });

  const byStyle = filtered.reduce<Record<string, FactorMeta[]>>((acc, f) => {
    const s = f.style || 'other';
    (acc[s] ||= []).push(f);
    return acc;
  }, {});

  if (catalogLoading) {
    return <div style={{ flex: 1, display: 'flex', justifyContent: 'center', alignItems: 'center' }}><Spin /></div>;
  }

  return (
    <div style={{ flex: 1, display: 'flex', overflow: 'hidden' }}>
      {/* 因子列表 */}
      <div
        style={{
          width: 260,
          minWidth: 260,
          background: 'var(--bg-sidebar)',
          borderRight: '1px solid var(--line)',
          display: 'flex',
          flexDirection: 'column',
        }}
      >
        <div style={{ padding: '12px 12px 8px', display: 'flex', alignItems: 'center', gap: 8, flexShrink: 0 }}>
          <Input
            prefix={<SearchOutlined />}
            placeholder="搜索因子..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            size="small"
            style={{ flex: 1 }}
          />
          <Tooltip title="新建因子">
            <Button type="text" size="small" icon={<PlusOutlined />} />
          </Tooltip>
        </div>

        <div style={{ flex: 1, overflow: 'auto', padding: '0 4px', minHeight: 0 }}>
          {Object.entries(byStyle).map(([style, items]) => (
            <div key={style}>
              <div style={{ padding: '8px 8px 4px', fontSize: 11, fontWeight: 600, color: 'var(--muted)', textTransform: 'uppercase' }}>
                {style} ({items.length})
              </div>
              {items.map((f) => {
                const ds = dataStatusMap.get(f.factor_code);
                return (
                  <div
                    key={f.factor_code}
                    onClick={() => setSelectedCode(f.factor_code)}
                    style={{
                      padding: '6px 8px',
                      borderRadius: 4,
                      cursor: 'pointer',
                      background: selected?.factor_code === f.factor_code ? 'var(--accent-soft)' : 'transparent',
                      marginBottom: 1,
                    }}
                  >
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 4, flex: 1, minWidth: 0 }}>
                        <DataStatusDot status={ds} />
                        <Text strong style={{ fontSize: 12, fontFamily: 'var(--font-mono)' }} ellipsis>{f.name}</Text>
                      </div>
                      <Tag color={STYLE_COLORS[f.style] || 'default'} style={{ fontSize: 10, lineHeight: '16px', padding: '0 4px', margin: 0 }}>
                        {f.style}
                      </Tag>
                    </div>
                    <Text type="secondary" style={{ fontSize: 11 }}>{f.factor_code} · {f.package_version || 'v1'}</Text>
                  </div>
                );
              })}
            </div>
          ))}
        </div>
      </div>

      {/* 工作区 */}
      <div style={{ flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden', minHeight: 0 }}>
        <Tabs
          activeKey={activeTab}
          onChange={setActiveTab}
          style={{ padding: '0 16px', marginBottom: 0, flexShrink: 0 }}
          items={[
            { key: 'editor', label: '编辑' },
            { key: 'data', label: '数据' },
            { key: 'quickcheck', label: '测试' },
            { key: 'topology', label: '因子拓扑' },
            { key: 'data-topology', label: '数据拓扑' },
            { key: 'global', label: '全局拓扑' },
          ]}
        />
        <div style={{ flex: 1, overflow: 'hidden', minHeight: 0, position: 'relative' }}>
          {selected && activeTab === 'editor' && (
            <FactorEditor factor={{ code: selected.name, name: selected.factor_code, path: selected.standard_path || '', style: selected.style }} />
          )}
          {selected && activeTab === 'data' && (
            <FactorDataPanel dataStatus={selectedDataStatus} onNavigateUpdates={() => navigate('/factor/updates')} />
          )}
          {selected && activeTab === 'quickcheck' && (
            <FactorQuickCheck factor={{ code: selected.name, name: selected.factor_code, style: selected.style }} />
          )}
          {selected && activeTab === 'topology' && (
            <FactorTopology factorCode={selected.factor_code} factorName={selected.name} />
          )}
          {selected && activeTab === 'data-topology' && (
            <FactorDataTopology factorName={selected.name} factorCode={selected.factor_code} />
          )}
          {activeTab === 'global' && (
            <GlobalTopology factors={topoFactors} selectedCode={selected?.factor_code || ''} />
          )}
        </div>
      </div>
    </div>
  );
};

/* ── Factor Data Panel (inline "数据" tab) ── */

const FactorDataPanel: React.FC<{
  dataStatus?: FactorDataStatus;
  onNavigateUpdates: () => void;
}> = ({ dataStatus, onNavigateUpdates }) => {
  if (!dataStatus) {
    return <div style={{ padding: 40, textAlign: 'center', color: 'var(--muted)' }}>无数据状态信息</div>;
  }

  const { factor_code, cache_status, cache_last_date, cache_gap_days, matrix_deps, all_matrix_ok } = dataStatus;

  return (
    <div style={{ padding: '16px 24px', overflow: 'auto', height: '100%' }}>
      {/* Summary */}
      <div style={{
        display: 'flex', gap: 16, marginBottom: 20, padding: '12px 16px',
        background: 'var(--bg-panel)', borderRadius: 8, border: '1px solid var(--line)',
      }}>
        <div>
          <Text type="secondary" style={{ fontSize: 11 }}>Cache 状态</Text>
          <div style={{ marginTop: 4 }}>
            {cache_status === 'ok' && <Tag icon={<CheckCircleOutlined />} color="success">正常</Tag>}
            {cache_status === 'stale' && <Tag icon={<WarningOutlined />} color="warning">滞后 {cache_gap_days} 天</Tag>}
            {cache_status === 'missing' && <Tag icon={<CloseCircleOutlined />} color="error">缺失</Tag>}
          </div>
        </div>
        <div>
          <Text type="secondary" style={{ fontSize: 11 }}>数据截止</Text>
          <div style={{ marginTop: 4, fontFamily: 'var(--font-mono)', fontSize: 13 }}>{cache_last_date || '-'}</div>
        </div>
        <div>
          <Text type="secondary" style={{ fontSize: 11 }}>Matrix 依赖</Text>
          <div style={{ marginTop: 4 }}>
            {all_matrix_ok
              ? <Tag color="success">{matrix_deps.length} 个全部就绪</Tag>
              : <Tag color="error">{matrix_deps.filter(d => !d.exists).length} / {matrix_deps.length} 缺失</Tag>
            }
          </div>
        </div>
        <div style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center' }}>
          <Button type="link" size="small" onClick={onNavigateUpdates}>
            查看全局更新状态 →
          </Button>
        </div>
      </div>

      {/* Matrix deps detail */}
      <Text strong style={{ fontSize: 13 }}>Matrix 依赖链</Text>
      <div style={{ marginTop: 8, display: 'flex', flexDirection: 'column', gap: 4 }}>
        {matrix_deps.map((dep) => (
          <div
            key={dep.name}
            style={{
              display: 'flex', alignItems: 'center', gap: 10,
              padding: '8px 12px', borderRadius: 6,
              background: 'var(--bg-panel)', border: '1px solid var(--line)',
              cursor: 'pointer',
            }}
            onClick={onNavigateUpdates}
          >
            {dep.exists
              ? <CheckCircleOutlined style={{ color: 'var(--success)' }} />
              : <CloseCircleOutlined style={{ color: '#ef4444' }} />
            }
            <Text style={{ fontFamily: 'var(--font-mono)', fontSize: 11, flex: 1 }}>{dep.name}</Text>
            {dep.exists && <Text type="secondary" style={{ fontSize: 11 }}>更新: {dep.mtime}</Text>}
            {!dep.exists && <Tag color="error" style={{ fontSize: 10, margin: 0 }}>缺失</Tag>}
          </div>
        ))}
        {matrix_deps.length === 0 && (
          <Text type="secondary">无 matrix 依赖 (可能是纯计算因子)</Text>
        )}
      </div>
    </div>
  );
};

export default FactorWorkbench;
