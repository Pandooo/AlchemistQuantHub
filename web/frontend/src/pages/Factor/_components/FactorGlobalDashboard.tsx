import React from 'react';
import { Empty, Select, Space, Spin, Statistic, Table, Tag, Tooltip, Typography } from 'antd';
import type { TableColumnsType } from 'antd';
import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '../../../api/client';
import FactorStyleTrajectoryChart from './FactorStyleTrajectoryChart';

const { Text } = Typography;

type DashboardParams = {
  pool: string;
  preprocessMode: string;
  rebalancePeriod: number;
  longMethod: string;
  horizon: string;
};

type MetricRow = {
  factor_code: string;
  factor_name: string;
  style: string;
  pool: string;
  preprocess_mode: string;
  rebalance_period: number;
  long_method: string;
  metric_horizon?: string;
  metric_date?: string;
  metric_source?: string;
  cumulative_return: number | null;
  relative_return: number | null;
  annualized_return: number | null;
  relative_annualized_return: number | null;
  max_drawdown: number | null;
  volatility: number | null;
  sharpe: number | null;
  calmar: number | null;
  ic: number | null;
  coverage: number | null;
};

type PairwiseRow = {
  date: string;
  factor_a: string;
  factor_b: string;
  horizon: string;
  corr_mean: number | null;
  corr_abs_mean: number | null;
  corr_last: number | null;
  n_obs: number | null;
};

type ClusterRow = {
  cluster: string;
  method: string;
  style: string;
  factor_count: number;
  avg_sharpe?: number | null;
  factors: string[];
};

type DashboardResp = {
  summary: {
    factor_total: number;
    cache_ready: number;
    analysis_ready: number;
    style_count: number;
    avg_sharpe: number | null;
    avg_ic: number | null;
  };
  styles: { style: string; count: number }[];
  risk_return: MetricRow[];
  pairwise: PairwiseRow[];
  pairwise_meta: { status: string; latest_date?: string; path?: string };
  style_clusters: ClusterRow[];
};

type FactorStatus = {
  factor_updated_at?: string;
  cache_updated_at?: string;
  standard_updated_at?: string;
  data_watermark_date?: string;
  upstream_watermark_date?: string;
  cache_last_date?: string;
  cache_gap_days?: number;
  cache_status?: string;
};

interface Props {
  params: DashboardParams;
  statusByCode?: Record<string, FactorStatus | undefined>;
  onParamsChange: (patch: Partial<DashboardParams>) => void;
  onOpenFactor: (factorCode: string, tab?: string) => void;
}

const POOL_OPTIONS = [
  { value: 'all_market', label: '全A' },
  { value: 'csi2000', label: '中证2000' },
  { value: 'csi1000', label: '中证1000' },
  { value: 'csi800', label: '中证800' },
  { value: 'csi500', label: '中证500' },
  { value: 'hs300', label: '沪深300' },
  { value: 'sse50', label: '上证50' },
  { value: 'a500', label: 'A500' },
];
const MODE_OPTIONS = ['raw', 'neutralized'];
const PERIOD_OPTIONS = [5, 10, 20, 60];
const LONG_OPTIONS = ['group_top', 'top50', 'top100'];
const HORIZON_OPTIONS = ['1w', '1m', '1q', 'half_year', '1y', 'ytd', '3y'];

function pct(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '-';
  return `${(value * 100).toFixed(2)}%`;
}

function num(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '-';
  return value.toFixed(3);
}

function shortDate(value?: string): string {
  if (!value) return '-';
  return value.slice(0, 10);
}

function shortDateTime(value?: string): string {
  if (!value) return '-';
  const normalized = value.replace('T', ' ');
  return normalized.length > 16 ? normalized.slice(0, 16) : normalized;
}

function latestValue(values: string[]): string {
  const items = values.filter(Boolean).sort();
  return items[items.length - 1] || '';
}

function earliestValue(values: string[]): string {
  const items = values.filter(Boolean).sort();
  return items[0] || '';
}

const Panel: React.FC<{ title: string; children: React.ReactNode; extra?: React.ReactNode }> = ({ title, children, extra }) => (
  <section style={{ border: '1px solid var(--line)', borderRadius: 6, background: 'var(--bg-panel)', overflow: 'hidden' }}>
    <div style={{
      height: 38,
      padding: '0 12px',
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'space-between',
      borderBottom: '1px solid var(--line)',
      fontWeight: 600,
      fontSize: 13,
    }}>
      <span>{title}</span>
      {extra}
    </div>
    {children}
  </section>
);

const FactorGlobalDashboard: React.FC<Props> = ({ params, statusByCode = {}, onParamsChange, onOpenFactor }) => {
  const query = new URLSearchParams({
    pool: params.pool,
    preprocess_mode: params.preprocessMode,
    rebalance_period: String(params.rebalancePeriod),
    long_method: params.longMethod,
    horizon: params.horizon,
    limit: '120',
  }).toString();

  const { data, isLoading, isFetching } = useQuery({
    queryKey: ['factor-dashboard', params],
    queryFn: () => apiFetch<DashboardResp>(`/factor/dashboard?${query}`),
  });

  const metricColumns: TableColumnsType<MetricRow> = [
    {
      title: '因子',
      dataIndex: 'factor_code',
      fixed: 'left',
      width: 180,
      render: (_, row) => (
        <button
          type="button"
          onClick={() => onOpenFactor(row.factor_code, 'backtest')}
          style={{ border: 0, padding: 0, background: 'transparent', color: 'var(--accent)', cursor: 'pointer', textAlign: 'left' }}
        >
          <div style={{ fontWeight: 600 }}>{row.factor_name || row.factor_code}</div>
          <Text type="secondary" style={{ fontSize: 11 }}>{row.factor_code}</Text>
        </button>
      ),
    },
    { title: '风格', dataIndex: 'style', width: 96, render: (v) => <Tag>{v}</Tag> },
    {
      title: '口径',
      width: 92,
      render: (_, row) => (
        <Tooltip title={row.metric_source || '-'}>
          <Text style={{ fontSize: 12 }}>
            {row.metric_horizon || '-'}{row.metric_date ? ` · ${row.metric_date}` : ''}
          </Text>
        </Tooltip>
      ),
    },
    {
      title: '数据水位',
      width: 112,
      sorter: (a, b) => shortDate(statusByCode[a.factor_code]?.data_watermark_date || statusByCode[a.factor_code]?.cache_last_date)
        .localeCompare(shortDate(statusByCode[b.factor_code]?.data_watermark_date || statusByCode[b.factor_code]?.cache_last_date)),
      render: (_, row) => {
        const status = statusByCode[row.factor_code];
        return (
          <Tooltip title={`依赖水位: ${shortDate(status?.upstream_watermark_date)} · Cache: ${shortDate(status?.cache_last_date)}`}>
            <Text style={{ fontFamily: 'var(--font-mono)', fontSize: 12 }}>
              {shortDate(status?.data_watermark_date || status?.cache_last_date)}
            </Text>
          </Tooltip>
        );
      },
    },
    {
      title: '因子更新',
      width: 136,
      sorter: (a, b) => shortDateTime(statusByCode[a.factor_code]?.factor_updated_at || statusByCode[a.factor_code]?.cache_updated_at || statusByCode[a.factor_code]?.standard_updated_at)
        .localeCompare(shortDateTime(statusByCode[b.factor_code]?.factor_updated_at || statusByCode[b.factor_code]?.cache_updated_at || statusByCode[b.factor_code]?.standard_updated_at)),
      render: (_, row) => {
        const status = statusByCode[row.factor_code];
        return (
          <Tooltip title={`cache 更新: ${shortDateTime(status?.cache_updated_at)} · standard 更新: ${shortDateTime(status?.standard_updated_at)}`}>
            <Text style={{ fontFamily: 'var(--font-mono)', fontSize: 12 }}>
              {shortDateTime(status?.factor_updated_at || status?.cache_updated_at || status?.standard_updated_at)}
            </Text>
          </Tooltip>
        );
      },
    },
    { title: '累计', dataIndex: 'cumulative_return', width: 86, align: 'right', render: pct, sorter: (a, b) => (a.cumulative_return ?? -99) - (b.cumulative_return ?? -99) },
    { title: '相对', dataIndex: 'relative_return', width: 86, align: 'right', render: pct, sorter: (a, b) => (a.relative_return ?? -99) - (b.relative_return ?? -99) },
    { title: '年化', dataIndex: 'annualized_return', width: 86, align: 'right', render: pct, sorter: (a, b) => (a.annualized_return ?? -99) - (b.annualized_return ?? -99) },
    { title: '相对年化', dataIndex: 'relative_annualized_return', width: 96, align: 'right', render: pct, sorter: (a, b) => (a.relative_annualized_return ?? -99) - (b.relative_annualized_return ?? -99) },
    { title: '回撤', dataIndex: 'max_drawdown', width: 86, align: 'right', render: pct, sorter: (a, b) => (a.max_drawdown ?? -99) - (b.max_drawdown ?? -99) },
    { title: '波动', dataIndex: 'volatility', width: 86, align: 'right', render: pct },
    { title: 'Sharpe', dataIndex: 'sharpe', width: 86, align: 'right', render: num, sorter: (a, b) => (a.sharpe ?? -99) - (b.sharpe ?? -99), defaultSortOrder: 'descend' },
    { title: 'Calmar', dataIndex: 'calmar', width: 86, align: 'right', render: num },
    { title: 'IC', dataIndex: 'ic', width: 82, align: 'right', render: num },
    { title: '覆盖', dataIndex: 'coverage', width: 86, align: 'right', render: pct },
  ];

  const pairwiseColumns: TableColumnsType<PairwiseRow> = [
    { title: '日期', dataIndex: 'date', width: 92 },
    {
      title: '因子 A',
      dataIndex: 'factor_a',
      render: (v) => <Text style={{ cursor: 'pointer', color: 'var(--accent)' }} onClick={() => onOpenFactor(String(v), 'backtest')}>{v}</Text>,
    },
    {
      title: '因子 B',
      dataIndex: 'factor_b',
      render: (v) => <Text style={{ cursor: 'pointer', color: 'var(--accent)' }} onClick={() => onOpenFactor(String(v), 'backtest')}>{v}</Text>,
    },
    { title: '窗口', dataIndex: 'horizon', width: 76 },
    { title: '均值', dataIndex: 'corr_mean', width: 82, align: 'right', render: num },
    { title: '|均值|', dataIndex: 'corr_abs_mean', width: 82, align: 'right', render: num },
    { title: '最新', dataIndex: 'corr_last', width: 82, align: 'right', render: num },
  ];

  const clusterColumns: TableColumnsType<ClusterRow> = [
    { title: '聚类', dataIndex: 'cluster', width: 150 },
    { title: '方法', dataIndex: 'method', width: 150 },
    { title: '风格', dataIndex: 'style', width: 120 },
    { title: '数量', dataIndex: 'factor_count', width: 72, align: 'right' },
    { title: '平均 Sharpe', dataIndex: 'avg_sharpe', width: 110, align: 'right', render: num },
    {
      title: '成员',
      dataIndex: 'factors',
      render: (items: string[]) => (
        <Space size={[4, 4]} wrap>
          {(items || []).map((code) => (
            <Tag key={code} onClick={() => onOpenFactor(code, 'backtest')} style={{ cursor: 'pointer' }}>{code}</Tag>
          ))}
        </Space>
      ),
    },
  ];

  if (isLoading) {
    return <div style={{ flex: 1, display: 'flex', justifyContent: 'center', alignItems: 'center' }}><Spin /></div>;
  }

  if (!data) {
    return <Empty description="暂无标准因子全局统计" style={{ marginTop: 80 }} />;
  }

  const statusItems = Object.values(statusByCode).filter(Boolean) as FactorStatus[];
  const latestUpdate = latestValue(statusItems.map((item) => item.factor_updated_at || item.cache_updated_at || item.standard_updated_at || ''));
  const earliestWatermark = earliestValue(statusItems.map((item) => item.data_watermark_date || item.cache_last_date || ''));

  return (
    <div style={{ height: '100%', minHeight: 0, overflow: 'auto', padding: 16, background: 'var(--bg)' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 16, flexWrap: 'wrap' }}>
        <div style={{ marginRight: 'auto' }}>
          <Typography.Title level={4} style={{ margin: 0 }}>标准因子全局统计</Typography.Title>
          <Text type="secondary">基于 factor_standard cache 的横截面风险收益、相关性与风格聚类</Text>
        </div>
        <Select size="small" value={params.pool} style={{ width: 128 }} options={POOL_OPTIONS} onChange={(pool) => onParamsChange({ pool })} />
        <Select size="small" value={params.preprocessMode} style={{ width: 124 }} options={MODE_OPTIONS.map((value) => ({ value, label: value }))} onChange={(preprocessMode) => onParamsChange({ preprocessMode })} />
        <Select size="small" value={params.rebalancePeriod} style={{ width: 86 }} options={PERIOD_OPTIONS.map((value) => ({ value, label: `${value}D` }))} onChange={(rebalancePeriod) => onParamsChange({ rebalancePeriod })} />
        <Select size="small" value={params.longMethod} style={{ width: 116 }} options={LONG_OPTIONS.map((value) => ({ value, label: value }))} onChange={(longMethod) => onParamsChange({ longMethod })} />
        <Select size="small" value={params.horizon} style={{ width: 96 }} options={HORIZON_OPTIONS.map((value) => ({ value, label: value }))} onChange={(horizon) => onParamsChange({ horizon })} />
      </div>

      <FactorStyleTrajectoryChart
        params={params}
        onParamsChange={onParamsChange}
        onOpenFactor={onOpenFactor}
      />

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(120px, 1fr))', gap: 12, marginBottom: 16 }}>
        <Panel title="标准因子"><div style={{ padding: 12 }}><Statistic value={data.summary.factor_total} /></div></Panel>
        <Panel title="Score Ready"><div style={{ padding: 12 }}><Statistic value={data.summary.cache_ready} /></div></Panel>
        <Panel title="Analysis Ready"><div style={{ padding: 12 }}><Statistic value={data.summary.analysis_ready} loading={isFetching} /></div></Panel>
        <Panel title="风格数"><div style={{ padding: 12 }}><Statistic value={data.summary.style_count} /></div></Panel>
        <Panel title="平均 Sharpe"><div style={{ padding: 12 }}><Statistic value={data.summary.avg_sharpe ?? 0} precision={3} /></div></Panel>
        <Panel title="平均 IC"><div style={{ padding: 12 }}><Statistic value={data.summary.avg_ic ?? 0} precision={3} /></div></Panel>
        <Panel title="最新因子更新">
          <div style={{ padding: 12 }}>
            <Text strong style={{ fontFamily: 'var(--font-mono)', fontSize: 18 }}>{shortDate(latestUpdate)}</Text>
          </div>
        </Panel>
        <Panel title="最早数据水位">
          <div style={{ padding: 12 }}>
            <Text strong style={{ fontFamily: 'var(--font-mono)', fontSize: 18 }}>{shortDate(earliestWatermark)}</Text>
          </div>
        </Panel>
      </div>

      <Panel title="截面风险收益统计">
        <Table
          rowKey="factor_code"
          size="small"
          columns={metricColumns}
          dataSource={data.risk_return}
          pagination={{ pageSize: 18, showSizeChanger: false }}
          scroll={{ x: 1560 }}
        />
      </Panel>

      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1.2fr) minmax(420px, 0.8fr)', gap: 16, marginTop: 16 }}>
        <Panel title="两两截面相关性" extra={<Text type="secondary" style={{ fontSize: 11 }}>{data.pairwise_meta.latest_date || data.pairwise_meta.status}</Text>}>
          <Table
            rowKey={(row) => `${row.date}-${row.factor_a}-${row.factor_b}-${row.horizon}`}
            size="small"
            columns={pairwiseColumns}
            dataSource={data.pairwise}
            pagination={{ pageSize: 12, showSizeChanger: false }}
          />
        </Panel>
        <Panel title="风格聚类">
          <Table
            rowKey="cluster"
            size="small"
            columns={clusterColumns}
            dataSource={data.style_clusters}
            pagination={{ pageSize: 12, showSizeChanger: false }}
          />
        </Panel>
      </div>
    </div>
  );
};

export default FactorGlobalDashboard;
