import React, { useState } from 'react';
import { Input, Tabs, Button, Typography, Tooltip, Tag, Spin } from 'antd';
import { PlusOutlined, SearchOutlined, CheckCircleOutlined, WarningOutlined, CloseCircleOutlined } from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import { useSearchParams } from 'react-router-dom';
import dayjs from 'dayjs';
import { apiFetch } from '../../api/client';
import FactorEditor from './_components/FactorEditor';
import FactorQuickCheck from './_components/FactorQuickCheck';
import FactorDataTopology from './_components/FactorDataTopology';
import FactorGlobalDashboard from './_components/FactorGlobalDashboard';

const { Text } = Typography;

export interface FactorMeta {
  factor_code: string;
  name: string;            // slug, 如 np_ttm_yoy
  factor_name?: string;    // 中文标签, 如 "净利润TTM同比"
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
  matrix_deps: {
    name: string;
    exists: boolean;
    mtime: string;
    update_time?: string;
    time_range?: string;
    watermark_date?: string;
    frequency?: string;
  }[];
  all_matrix_ok: boolean;
  matrix_count: number;
  cache_status: 'ok' | 'stale' | 'missing';
  cache_first_date?: string;
  cache_last_date: string;
  cache_gap_days: number;
  stale_threshold?: number;
  factor_updated_at?: string;
  cache_updated_at?: string;
  standard_updated_at?: string;
  data_watermark_date?: string;
  upstream_watermark_date?: string;
  last_run_end?: string;
  state_updated_at?: string;
}

const STYLE_COLORS: Record<string, string> = {
  value: 'blue', momentum: 'orange', volatility: 'red', quality: 'green',
  growth: 'purple', liquidity: 'cyan', profit: 'green', sentiment: 'magenta',
  size: 'geekblue', reversal: 'volcano', other: 'default',
};
const DETAIL_TABS = new Set(['editor', 'backtest', 'labels', 'data-topology']);

function shortDate(value?: string): string {
  if (!value) return '-';
  return value.slice(0, 10);
}

function shortDateTime(value?: string): string {
  if (!value) return '-';
  const normalized = value.replace('T', ' ');
  return normalized.length > 16 ? normalized.slice(0, 16) : normalized;
}

function statusText(status?: FactorDataStatus): string {
  if (!status) return '未知';
  if (!status.all_matrix_ok) return 'Matrix 缺失';
  if (status.cache_status === 'missing') return 'Cache 缺失';
  if (status.cache_status === 'stale') return '数据滞后';
  return '数据正常';
}

function statusTooltip(status: FactorDataStatus): React.ReactNode {
  const missing = status.matrix_deps.filter((m) => !m.exists).map((m) => m.name);
  return (
    <div style={{ fontSize: 12, lineHeight: 1.7 }}>
      <div>{statusText(status)}</div>
      <div>因子更新: {shortDateTime(status.factor_updated_at || status.cache_updated_at || status.standard_updated_at)}</div>
      <div>数据水位: {shortDate(status.data_watermark_date || status.cache_last_date)}</div>
      <div>依赖水位: {shortDate(status.upstream_watermark_date)}</div>
      <div>Cache 水位: {shortDate(status.cache_last_date)} · 滞后 {status.cache_gap_days < 0 ? '-' : `${status.cache_gap_days}d`}</div>
      {missing.length > 0 && <div>缺失 Matrix: {missing.slice(0, 3).join(', ')}{missing.length > 3 ? ` +${missing.length - 3}` : ''}</div>}
    </div>
  );
}

const DataStatusDot: React.FC<{ status?: FactorDataStatus }> = ({ status }) => {
  if (!status) return null;
  const { cache_status, all_matrix_ok } = status;

  if (cache_status === 'ok' && all_matrix_ok) {
    return <Tooltip title={statusTooltip(status)}>
      <CheckCircleOutlined style={{ fontSize: 10, color: 'var(--success)' }} />
    </Tooltip>;
  }
  if (cache_status === 'missing' || !all_matrix_ok) {
    return <Tooltip title={statusTooltip(status)}>
      <CloseCircleOutlined style={{ fontSize: 10, color: '#ef4444' }} />
    </Tooltip>;
  }
  return <Tooltip title={statusTooltip(status)}>
    <WarningOutlined style={{ fontSize: 10, color: '#d97706' }} />
  </Tooltip>;
};

const FactorStatusBar: React.FC<{ status?: FactorDataStatus }> = ({ status }) => {
  if (!status) return null;
  const watermark = status.data_watermark_date || status.cache_last_date;
  const updatedAt = status.factor_updated_at || status.cache_updated_at || status.standard_updated_at;
  return (
    <div style={{
      flexShrink: 0,
      padding: '6px 16px',
      borderBottom: '1px solid var(--line)',
      display: 'flex',
      alignItems: 'center',
      gap: 8,
      flexWrap: 'wrap',
      background: 'var(--bg-panel)',
      fontSize: 12,
    }}>
      <Tooltip title={statusTooltip(status)}>
        <Tag color={status.cache_status === 'ok' && status.all_matrix_ok ? 'success' : status.cache_status === 'stale' ? 'warning' : 'error'}>
          {statusText(status)}
        </Tag>
      </Tooltip>
      <Text type="secondary">因子更新</Text>
      <Text>{shortDateTime(updatedAt)}</Text>
      <Text type="secondary">数据水位</Text>
      <Text>{shortDate(watermark)}</Text>
      <Text type="secondary">依赖水位</Text>
      <Text>{shortDate(status.upstream_watermark_date)}</Text>
      <Text type="secondary">Matrix</Text>
      <Text>{status.matrix_count} 个 · {status.all_matrix_ok ? '完整' : '缺失'}</Text>
    </div>
  );
};

const FactorWorkbench: React.FC = () => {
  const [search, setSearch] = useState('');
  const [searchParams, setSearchParams] = useSearchParams();
  const selectedCode = searchParams.get('factor') || searchParams.get('code') || '';
  const activeTab = searchParams.get('tab') || (selectedCode ? 'editor' : 'global');

  const { data: catalogData, isLoading: catalogLoading } = useQuery({
    queryKey: ['factor-catalog'],
    queryFn: () => apiFetch<{ factors: FactorMeta[] }>('/factor/catalog'),
  });

  const { data: dataStatusResp } = useQuery({
    queryKey: ['factor-data-status'],
    queryFn: () => apiFetch<{ items: FactorDataStatus[] }>('/data/factor-data-status'),
  });

  const factors = catalogData?.factors || [];
  const selected = factors.find((f) => f.factor_code === selectedCode);

  const dataStatusMap = new Map<string, FactorDataStatus>();
  const dataStatusByCode: Record<string, FactorDataStatus> = {};
  for (const ds of dataStatusResp?.items || []) {
    dataStatusMap.set(ds.factor_code, ds);
    dataStatusByCode[ds.factor_code] = ds;
  }

  const filtered = factors.filter((f) => {
    if (!search) return true;
    const q = search.toLowerCase();
    return (
      f.factor_code.toLowerCase().includes(q)
      || f.name.includes(q)
      || (f.factor_name ?? '').toLowerCase().includes(q)
      || f.style.includes(q)
    );
  });

  const byStyle = filtered.reduce<Record<string, FactorMeta[]>>((acc, f) => {
    const s = f.style || 'other';
    (acc[s] ||= []).push(f);
    return acc;
  }, {});

  if (catalogLoading) {
    return <div style={{ flex: 1, display: 'flex', justifyContent: 'center', alignItems: 'center' }}><Spin /></div>;
  }

  const patchParams = (patch: Record<string, string | number | null>, replace = false) => {
    const next = new URLSearchParams(searchParams);
    for (const [key, value] of Object.entries(patch)) {
      if (value === null || value === '') {
        next.delete(key);
      } else {
        next.set(key, String(value));
      }
    }
    setSearchParams(next, { replace });
  };

  const openFactor = (factorCode: string, tab?: string) => {
    const nextTab = tab || (DETAIL_TABS.has(activeTab) ? activeTab : 'editor');
    patchParams({ factor: factorCode, code: null, tab: nextTab });
  };

  const globalParams = {
    pool: searchParams.get('pool') || 'all_market',
    preprocessMode: searchParams.get('mode') || 'raw',
    rebalancePeriod: Number(searchParams.get('period') || 20),
    longMethod: searchParams.get('long') || 'group_top',
    startDate: searchParams.get('start') || dayjs().subtract(1, 'year').format('YYYY-MM-DD'),
    endDate: searchParams.get('end') || dayjs().format('YYYY-MM-DD'),
    factorStatus: searchParams.get('status') || 'all',
  };
  const effectiveTab = selected
    ? (DETAIL_TABS.has(activeTab) ? activeTab : 'editor')
    : 'global';
  const selectedStatus = selected ? dataStatusMap.get(selected.factor_code) : undefined;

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

        <div
          onClick={() => patchParams({ factor: null, code: null, tab: 'global' })}
          style={{
            margin: '0 8px 8px',
            padding: '7px 8px',
            borderRadius: 4,
            cursor: 'pointer',
            background: !selected && effectiveTab === 'global' ? 'var(--accent-soft)' : 'transparent',
            border: '1px solid var(--line)',
          }}
        >
          <Text strong style={{ fontSize: 12 }}>全局统计</Text>
          <div><Text type="secondary" style={{ fontSize: 11 }}>风险收益 · 两两相关性 · 风格暴露</Text></div>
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
                    onClick={() => openFactor(f.factor_code)}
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
                        <Text strong style={{ fontSize: 12 }} ellipsis>
                          {f.factor_name || f.name}
                        </Text>
                      </div>
                      <Tag color={STYLE_COLORS[f.style] || 'default'} style={{ fontSize: 10, lineHeight: '16px', padding: '0 4px', margin: 0 }}>
                        {f.style}
                      </Tag>
                    </div>
                    <Text type="secondary" style={{ fontSize: 11, fontFamily: 'var(--font-mono)' }}>
                      {f.factor_code} · {f.package_version || 'v1'}
                    </Text>
                    <div style={{ display: 'flex', gap: 8, marginTop: 2, minWidth: 0 }}>
                      <Text type="secondary" style={{ fontSize: 10 }}>
                        水位 {shortDate(ds?.data_watermark_date || ds?.cache_last_date)}
                      </Text>
                      <Text type="secondary" style={{ fontSize: 10 }} ellipsis>
                        更新 {shortDate(ds?.factor_updated_at || ds?.cache_updated_at || ds?.standard_updated_at)}
                      </Text>
                    </div>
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
          activeKey={effectiveTab}
          onChange={(tab) => patchParams({ tab })}
          style={{ padding: '0 16px', marginBottom: 0, flexShrink: 0 }}
          items={[
            { key: 'global', label: '全局', disabled: !!selected },
            { key: 'editor', label: '编辑', disabled: !selected },
            { key: 'backtest', label: '回测', disabled: !selected },
            { key: 'labels', label: '标签', disabled: !selected },
            { key: 'data-topology', label: '数据拓扑', disabled: !selected },
          ]}
        />
        {selected && <FactorStatusBar status={selectedStatus} />}
        <div style={{ flex: 1, overflow: 'hidden', minHeight: 0, position: 'relative' }}>
          {!selected && effectiveTab === 'global' && (
            <FactorGlobalDashboard
              params={globalParams}
              statusByCode={dataStatusByCode}
              onParamsChange={(patch) => patchParams({
                ...(patch.pool !== undefined ? { pool: patch.pool } : {}),
                ...(patch.preprocessMode !== undefined ? { mode: patch.preprocessMode } : {}),
                ...(patch.rebalancePeriod !== undefined ? { period: patch.rebalancePeriod } : {}),
                ...(patch.longMethod !== undefined ? { long: patch.longMethod } : {}),
                ...(patch.startDate !== undefined ? { start: patch.startDate } : {}),
                ...(patch.endDate !== undefined ? { end: patch.endDate } : {}),
                ...(patch.factorStatus !== undefined ? { status: patch.factorStatus } : {}),
              })}
              onOpenFactor={openFactor}
            />
          )}
          {!selected && effectiveTab === 'data-topology' && (
            <FactorDataTopology factorName="" factorCode="全局拓扑" />
          )}
          {selected && effectiveTab === 'backtest' && (
            <FactorQuickCheck factor={{ code: selected.name, name: selected.factor_code, style: selected.style }} />
          )}
          {selected && effectiveTab === 'labels' && (
            <FactorQuickCheck factor={{ code: selected.name, name: selected.factor_code, style: selected.style }} focus="labels" />
          )}
          {selected && effectiveTab === 'editor' && (
            <FactorEditor factor={{ code: selected.name, name: selected.factor_code, path: selected.standard_path || '', style: selected.style }} />
          )}
          {selected && effectiveTab === 'data-topology' && (
            <FactorDataTopology factorName={selected.name} factorCode={selected.factor_code} />
          )}
        </div>
      </div>
    </div>
  );
};

export default FactorWorkbench;
