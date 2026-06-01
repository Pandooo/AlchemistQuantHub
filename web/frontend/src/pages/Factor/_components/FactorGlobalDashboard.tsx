import React from 'react';
import { Alert, DatePicker, Empty, Select, Spin, Statistic, Table, Tag, Tooltip, Typography } from 'antd';
import type { TableColumnsType } from 'antd';
import { useQuery } from '@tanstack/react-query';
import dayjs from 'dayjs';
import type { Dayjs } from 'dayjs';
import ReactECharts from 'echarts-for-react';
import { apiFetch } from '../../../api/client';
import FactorStyleTrajectoryChart from './FactorStyleTrajectoryChart';

const { RangePicker } = DatePicker;
const { Text } = Typography;

type DashboardParams = {
  pool: string;
  preprocessMode: string;
  rebalancePeriod: number;
  groups: number;
  longMethod: string;
  startDate: string;
  endDate: string;
  factorStatus: string;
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
  available_rebalance_periods?: number[];
  available_groups?: number[];
  available_pools?: string[];
  available_preprocess_modes?: string[];
  warnings?: string[];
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
  period_snapshots?: MetricRow[];
  style_clusters: ClusterRow[];
};

type FactorStatus = {
  all_matrix_ok?: boolean;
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
const PERIOD_OPTIONS = [5, 10, 20, 60];
const GROUP_OPTIONS = [20, 10, 5];
const LONG_OPTIONS = ['group_top', 'top50', 'top100'];
const MODE_OPTIONS = [
  { value: 'raw', label: '原始' },
  { value: 'neutralized', label: '中性化' },
];
const STATUS_OPTIONS = [
  { value: 'all', label: '全部' },
  { value: 'ok', label: '数据正常' },
  { value: 'stale', label: '数据滞后' },
  { value: 'missing', label: '产物缺失' },
];
const METRIC_TABLE_HEIGHT = 260;
const DEFAULT_METRIC_COLUMN_WIDTHS: Record<string, number> = {
  factor: 260,
  style: 82,
  scope: 124,
  data_watermark: 112,
  factor_updated_at: 136,
  cumulative_return: 96,
  relative_return: 96,
  annualized_return: 96,
  relative_annualized_return: 96,
  max_drawdown: 86,
  volatility: 86,
  sharpe: 86,
  calmar: 86,
  ic: 82,
  coverage: 86,
};
const HORIZON_LABELS: Record<string, string> = {
  '1w': '1周',
  '1m': '1月',
  '1q': '1季',
  half_year: '半年',
  '1y': '1年',
  ytd: 'YTD',
  '3y': '3年',
  interval: '区间',
};

function finite(value: number | null | undefined): number | null {
  if (value === null || value === undefined || Number.isNaN(value)) return null;
  return Number.isFinite(value) ? value : null;
}

function pct(value: number | null | undefined): string {
  const n = finite(value);
  return n === null ? '-' : `${(n * 100).toFixed(2)}%`;
}

function num(value: number | null | undefined): string {
  const n = finite(value);
  return n === null ? '-' : n.toFixed(3);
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

function horizonLabel(value?: string): string {
  return HORIZON_LABELS[String(value || '')] || String(value || '-');
}

function cssVar(name: string, fallback: string): string {
  if (typeof window === 'undefined') return fallback;
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;
}

function escapeHtml(value: string): string {
  return value
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#039;');
}

function truncateLabel(value: string, size = 18): string {
  return value.length > size ? `${value.slice(0, size - 1)}...` : value;
}

function mean(values: Array<number | null | undefined>): number | null {
  const nums = values.map(finite).filter((value): value is number => value !== null);
  return nums.length ? nums.reduce((acc, value) => acc + value, 0) / nums.length : null;
}

function statusBucket(status?: FactorStatus): string {
  if (!status) return 'missing';
  if (status.cache_status === 'missing' || status.all_matrix_ok === false) return 'missing';
  if (status.cache_status === 'stale') return 'stale';
  return 'ok';
}

function matchesStatus(factorCode: string, statusFilter: string, statusByCode: Record<string, FactorStatus | undefined>): boolean {
  if (statusFilter === 'all') return true;
  return statusBucket(statusByCode[factorCode]) === statusFilter;
}

const FilterField: React.FC<{ label: string; children: React.ReactNode; width?: number }> = ({ label, children, width }) => (
  <label style={{ display: 'flex', flexDirection: 'column', gap: 4, width }}>
    <Text type="secondary" style={{ fontSize: 11 }}>{label}</Text>
    {children}
  </label>
);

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

type ResizeHeaderCellProps = React.ThHTMLAttributes<HTMLTableCellElement> & {
  width?: number;
  onResize?: (width: number) => void;
};

const ResizeHeaderCell: React.FC<ResizeHeaderCellProps> = ({ width, onResize, children, style, ...rest }) => {
  const startResize = React.useCallback((event: React.MouseEvent<HTMLSpanElement>) => {
    if (!width || !onResize) return;
    event.preventDefault();
    event.stopPropagation();
    const startX = event.clientX;
    const startWidth = width;
    const handleMove = (moveEvent: MouseEvent) => {
      onResize(Math.max(64, startWidth + moveEvent.clientX - startX));
    };
    const handleUp = () => {
      window.removeEventListener('mousemove', handleMove);
      window.removeEventListener('mouseup', handleUp);
      document.body.style.cursor = '';
      document.body.style.userSelect = '';
    };
    document.body.style.cursor = 'col-resize';
    document.body.style.userSelect = 'none';
    window.addEventListener('mousemove', handleMove);
    window.addEventListener('mouseup', handleUp);
  }, [onResize, width]);

  return (
    <th {...rest} style={{ ...style, position: 'relative' }}>
      {children}
      {onResize ? (
        <span
          onMouseDown={startResize}
          style={{
            position: 'absolute',
            top: 0,
            right: -3,
            width: 8,
            height: '100%',
            cursor: 'col-resize',
            zIndex: 2,
          }}
        />
      ) : null}
    </th>
  );
};

type HeatmapDatum = [number, number, number];

const PairwiseHeatmap: React.FC<{
  rows: PairwiseRow[];
  meta: DashboardResp['pairwise_meta'];
  onOpenFactor: (factorCode: string, tab?: string) => void;
}> = ({ rows, meta, onOpenFactor }) => {
  const heatmap = React.useMemo(() => {
    const labels: string[] = [];
    for (const row of rows) {
      for (const factor of [row.factor_a, row.factor_b]) {
        if (factor && !labels.includes(factor)) labels.push(factor);
      }
    }
    if (!labels.length) return null;

    const index = new Map(labels.map((factor, i) => [factor, i]));
    const data: HeatmapDatum[] = labels.map((_, i) => [i, i, 1]);
    for (const row of rows) {
      const value = finite(row.corr_last ?? row.corr_mean);
      const ia = index.get(row.factor_a);
      const ib = index.get(row.factor_b);
      if (value === null || ia === undefined || ib === undefined) continue;
      data.push([ia, ib, value], [ib, ia, value]);
    }

    const muted = cssVar('--muted', '#8c8c8c');
    const axisLine = cssVar('--chart-axis-line', '#d9d9d9');
    const splitLine = cssVar('--chart-split-line', '#f0f0f0');
    const labelLeft = Math.min(180, Math.max(92, Math.max(...labels.map((label) => label.length)) * 6 + 28));
    const option = {
      backgroundColor: 'transparent',
      grid: { left: labelLeft, right: 28, top: 18, bottom: 96 },
      tooltip: {
        confine: true,
        formatter: (param: { data?: HeatmapDatum | { value?: HeatmapDatum } }) => {
          const raw = Array.isArray(param.data) ? param.data : param.data?.value;
          if (!raw) return '';
          const [x, y, value] = raw;
          return [
            `<strong>${escapeHtml(labels[y] || '-')}</strong> / <strong>${escapeHtml(labels[x] || '-')}</strong>`,
            `相关性: ${num(value)}`,
            meta.latest_date ? `日期: ${escapeHtml(meta.latest_date)}` : '',
          ].filter(Boolean).join('<br/>');
        },
      },
      xAxis: {
        type: 'category',
        data: labels,
        axisLine: { lineStyle: { color: axisLine } },
        axisLabel: { color: muted, rotate: 45, interval: 0, fontSize: 10, formatter: (value: string) => truncateLabel(value, 16) },
        splitArea: { show: true, areaStyle: { color: ['rgba(0,0,0,0.012)', 'transparent'] } },
      },
      yAxis: {
        type: 'category',
        data: labels,
        inverse: true,
        axisLine: { lineStyle: { color: axisLine } },
        axisLabel: { color: muted, fontSize: 10, formatter: (value: string) => truncateLabel(value, 20) },
        splitLine: { show: true, lineStyle: { color: splitLine } },
      },
      visualMap: {
        min: -1,
        max: 1,
        calculable: true,
        orient: 'horizontal',
        left: 'center',
        bottom: 12,
        itemHeight: 160,
        textStyle: { color: muted, fontSize: 11 },
        inRange: { color: ['#2563eb', '#f8fafc', '#dc2626'] },
      },
      series: [{
        type: 'heatmap',
        data,
        label: { show: false },
        emphasis: { itemStyle: { borderColor: '#111827', borderWidth: 1.2 } },
      }],
    };
    return { labels, option, height: Math.max(320, Math.min(560, labels.length * 18 + 160)) };
  }, [meta.latest_date, rows]);

  const events = React.useMemo(() => ({
    click: (event: { data?: HeatmapDatum | { value?: HeatmapDatum } }) => {
      const raw = Array.isArray(event.data) ? event.data : event.data?.value;
      if (!raw || !heatmap) return;
      const [x, y] = raw;
      const factor = heatmap.labels[x] || heatmap.labels[y];
      if (factor) onOpenFactor(factor, 'backtest');
    },
  }), [heatmap, onOpenFactor]);

  if (!heatmap) {
    return (
      <div style={{ height: 260, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
        <Empty description={meta.status === 'missing' ? '暂无相关性产物' : '暂无可展示相关性'} />
      </div>
    );
  }

  return (
    <ReactECharts
      option={heatmap.option}
      style={{ height: heatmap.height, width: '100%' }}
      notMerge
      lazyUpdate
      onEvents={events}
    />
  );
};

const FactorGlobalDashboard: React.FC<Props> = ({ params, statusByCode = {}, onParamsChange, onOpenFactor }) => {
  const query = new URLSearchParams({
    pool: params.pool,
    preprocess_mode: params.preprocessMode,
    rebalance_period: String(params.rebalancePeriod),
    groups: String(params.groups),
    long_method: params.longMethod,
    horizon: '1y',
    start: params.startDate,
    end: params.endDate,
    limit: '240',
  }).toString();

  const { data, isLoading, isFetching } = useQuery({
    queryKey: ['factor-dashboard', params],
    queryFn: () => apiFetch<DashboardResp>(`/factor/dashboard?${query}`),
  });

  const [metricColumnWidths, setMetricColumnWidths] = React.useState<Record<string, number>>(DEFAULT_METRIC_COLUMN_WIDTHS);
  const setMetricColumnWidth = React.useCallback((key: string, width: number) => {
    setMetricColumnWidths((prev) => ({ ...prev, [key]: Math.round(Math.max(64, width)) }));
  }, []);

  React.useEffect(() => {
    if (!data) return;
    const availableGroups = data.available_groups || [];
    if (
      params.groups !== 20
      && data.summary.analysis_ready === 0
      && availableGroups.includes(20)
      && !availableGroups.includes(params.groups)
    ) {
      onParamsChange({ groups: 20 });
    }
  }, [data, onParamsChange, params.groups]);

  const metricColumns: TableColumnsType<MetricRow> = [
    {
      key: 'factor',
      title: '因子',
      dataIndex: 'factor_code',
      fixed: 'left',
      width: 260,
      ellipsis: true,
      render: (_, row) => {
        const label = row.factor_name || row.factor_code;
        return (
          <Tooltip title={`${label} · ${row.factor_code}`}>
            <button
              type="button"
              onClick={() => onOpenFactor(row.factor_code, 'backtest')}
              style={{
                border: 0,
                padding: 0,
                background: 'transparent',
                color: 'var(--accent)',
                cursor: 'pointer',
                textAlign: 'left',
                width: '100%',
                overflow: 'hidden',
                textOverflow: 'ellipsis',
                whiteSpace: 'nowrap',
                fontWeight: 600,
              }}
            >
              {label}
            </button>
          </Tooltip>
        );
      },
    },
    { key: 'style', title: '风格', dataIndex: 'style', width: 82, render: (v) => <Tag>{v}</Tag> },
    {
      key: 'scope',
      title: '口径',
      width: 132,
      render: (_, row) => (
        <Tooltip title={row.metric_source || '-'}>
          <Text style={{ fontSize: 12 }}>
            {horizonLabel(row.metric_horizon)}{row.metric_date ? ` · ${row.metric_date}` : ''}
          </Text>
        </Tooltip>
      ),
    },
    {
      key: 'data_watermark',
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
      key: 'factor_updated_at',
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
    { key: 'cumulative_return', title: '区间累计', dataIndex: 'cumulative_return', width: 96, align: 'right', render: pct, sorter: (a, b) => (a.cumulative_return ?? -99) - (b.cumulative_return ?? -99) },
    { key: 'relative_return', title: '区间相对', dataIndex: 'relative_return', width: 96, align: 'right', render: pct, sorter: (a, b) => (a.relative_return ?? -99) - (b.relative_return ?? -99) },
    { key: 'annualized_return', title: '区间年化', dataIndex: 'annualized_return', width: 96, align: 'right', render: pct, sorter: (a, b) => (a.annualized_return ?? -99) - (b.annualized_return ?? -99) },
    { key: 'relative_annualized_return', title: '相对年化', dataIndex: 'relative_annualized_return', width: 96, align: 'right', render: pct, sorter: (a, b) => (a.relative_annualized_return ?? -99) - (b.relative_annualized_return ?? -99) },
    { key: 'max_drawdown', title: '回撤', dataIndex: 'max_drawdown', width: 86, align: 'right', render: pct, sorter: (a, b) => (a.max_drawdown ?? -99) - (b.max_drawdown ?? -99) },
    { key: 'volatility', title: '波动', dataIndex: 'volatility', width: 86, align: 'right', render: pct },
    { key: 'sharpe', title: 'Sharpe', dataIndex: 'sharpe', width: 86, align: 'right', render: num, sorter: (a, b) => (a.sharpe ?? -99) - (b.sharpe ?? -99), defaultSortOrder: 'descend' },
    { key: 'calmar', title: 'Calmar', dataIndex: 'calmar', width: 86, align: 'right', render: num },
    { key: 'ic', title: 'IC', dataIndex: 'ic', width: 82, align: 'right', render: num },
    { key: 'coverage', title: '覆盖', dataIndex: 'coverage', width: 86, align: 'right', render: pct },
  ];

  const resizableMetricColumns = metricColumns.map((column) => {
    const key = String(column.key || '');
    const width = metricColumnWidths[key] ?? Number(column.width) ?? 96;
    return {
      ...column,
      width,
      onHeaderCell: () => ({
        width,
        onResize: (nextWidth: number) => setMetricColumnWidth(key, nextWidth),
      } as ResizeHeaderCellProps),
    };
  }) as TableColumnsType<MetricRow>;
  const metricTableWidth = Object.values(metricColumnWidths).reduce((acc, width) => acc + width, 0);

  if (isLoading) {
    return <div style={{ flex: 1, display: 'flex', justifyContent: 'center', alignItems: 'center' }}><Spin /></div>;
  }

  if (!data) {
    return <Empty description="暂无标准因子全局统计" style={{ marginTop: 80 }} />;
  }

  const visibleFactor = (factorCode: string) => matchesStatus(factorCode, params.factorStatus, statusByCode);
  const riskRows = data.risk_return.filter((row) => visibleFactor(row.factor_code));
  const periodRows = (data.period_snapshots || []).filter((row) => visibleFactor(row.factor_code));
  const pairwiseRows = data.pairwise.filter((row) => visibleFactor(row.factor_a) && visibleFactor(row.factor_b));
  const statusItems = Object.entries(statusByCode)
    .filter(([factorCode, status]) => Boolean(status) && visibleFactor(factorCode))
    .map(([, status]) => status as FactorStatus);
  const latestUpdate = latestValue(statusItems.map((item) => item.factor_updated_at || item.cache_updated_at || item.standard_updated_at || ''));
  const earliestWatermark = earliestValue(statusItems.map((item) => item.data_watermark_date || item.cache_last_date || ''));
  const rangeValue: [Dayjs, Dayjs] = [dayjs(params.startDate), dayjs(params.endDate)];
  const avgSharpe = mean(riskRows.map((row) => row.sharpe));
  const avgIc = mean(riskRows.map((row) => row.ic));
  const groupOptions = Array.from(new Set([...GROUP_OPTIONS, ...(data.available_groups || [])]))
    .sort((a, b) => b - a)
    .map((value) => ({ value, label: `${value}组` }));

  return (
    <div style={{ height: '100%', minHeight: 0, overflow: 'auto', padding: 16, background: 'var(--bg)' }}>
      <div style={{ marginBottom: 12 }}>
        <Typography.Title level={4} style={{ margin: 0 }}>标准因子全局统计</Typography.Title>
        <Text type="secondary">基于 factor_standard cache 的风格暴露、区间风险收益与两两相关性</Text>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(120px, 1fr))', gap: 12, marginBottom: 16 }}>
        <Panel title="当前样本"><div style={{ padding: 12 }}><Statistic value={riskRows.length} loading={isFetching} /></div></Panel>
        <Panel title="标准因子"><div style={{ padding: 12 }}><Statistic value={data.summary.factor_total} /></div></Panel>
        <Panel title="Score Ready"><div style={{ padding: 12 }}><Statistic value={data.summary.cache_ready} /></div></Panel>
        <Panel title="Analysis Ready"><div style={{ padding: 12 }}><Statistic value={data.summary.analysis_ready} loading={isFetching} /></div></Panel>
        <Panel title="平均 Sharpe"><div style={{ padding: 12 }}><Statistic value={avgSharpe ?? 0} precision={3} /></div></Panel>
        <Panel title="平均 IC"><div style={{ padding: 12 }}><Statistic value={avgIc ?? 0} precision={3} /></div></Panel>
        <Panel title="最新因子更新">
          <div style={{ padding: 12 }}>
            <Text strong style={{ fontFamily: 'var(--font-mono)', fontSize: 18 }}>{shortDate(latestUpdate)}</Text>
          </div>
        </Panel>
        <Panel title="最低数据水位">
          <div style={{ padding: 12 }}>
            <Text strong style={{ fontFamily: 'var(--font-mono)', fontSize: 18 }}>{shortDate(earliestWatermark)}</Text>
          </div>
        </Panel>
      </div>

      <section style={{ border: '1px solid var(--line)', borderRadius: 6, background: 'var(--bg-panel)', padding: 12, marginBottom: 16 }}>
        <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'flex-end' }}>
          <FilterField label="起止时间" width={246}>
            <RangePicker
              size="small"
              allowClear={false}
              value={rangeValue}
              onChange={(value) => {
                if (value?.[0] && value[1]) {
                  onParamsChange({
                    startDate: value[0].format('YYYY-MM-DD'),
                    endDate: value[1].format('YYYY-MM-DD'),
                  });
                }
              }}
            />
          </FilterField>
          <FilterField label="Universe" width={128}>
            <Select size="small" value={params.pool} options={POOL_OPTIONS} onChange={(pool) => onParamsChange({ pool })} />
          </FilterField>
          <FilterField label="因子状态" width={126}>
            <Select size="small" value={params.factorStatus} options={STATUS_OPTIONS} onChange={(factorStatus) => onParamsChange({ factorStatus })} />
          </FilterField>
          <FilterField label="处理口径" width={104}>
            <Select size="small" value={params.preprocessMode} options={MODE_OPTIONS} onChange={(preprocessMode) => onParamsChange({ preprocessMode })} />
          </FilterField>
          <FilterField label="窗口期" width={88}>
            <Select size="small" value={params.rebalancePeriod} options={PERIOD_OPTIONS.map((value) => ({ value, label: `${value}D` }))} onChange={(rebalancePeriod) => onParamsChange({ rebalancePeriod })} />
          </FilterField>
          <FilterField label="分组" width={82}>
            <Select size="small" value={params.groups} options={groupOptions} onChange={(groups) => onParamsChange({ groups })} />
          </FilterField>
          <FilterField label="多头类型" width={120}>
            <Select size="small" value={params.longMethod} options={LONG_OPTIONS.map((value) => ({ value, label: value }))} onChange={(longMethod) => onParamsChange({ longMethod })} />
          </FilterField>
        </div>
      </section>

      {(data.warnings || []).length > 0 && (
        <Alert
          type="warning"
          showIcon
          title={(data.warnings || []).join('；')}
          style={{ marginBottom: 16 }}
        />
      )}

      <FactorStyleTrajectoryChart
        params={params}
        onOpenFactor={onOpenFactor}
      />

      <Panel title="区间风险收益统计" extra={<Text type="secondary" style={{ fontSize: 11 }}>{params.startDate} - {params.endDate}</Text>}>
        <Table
          rowKey="factor_code"
          size="small"
          columns={resizableMetricColumns}
          dataSource={riskRows}
          pagination={false}
          virtual
          tableLayout="fixed"
          components={{ header: { cell: ResizeHeaderCell } }}
          scroll={{ x: metricTableWidth, y: METRIC_TABLE_HEIGHT }}
        />
      </Panel>

      <div style={{ marginTop: 16 }}>
        <Panel title="多周期风险收益特征" extra={<Text type="secondary" style={{ fontSize: 11 }}>截至 {params.endDate}</Text>}>
          <Table
            rowKey={(row) => `${row.factor_code}-${row.metric_horizon}-${row.metric_date}`}
            size="small"
            columns={resizableMetricColumns}
            dataSource={periodRows}
            pagination={false}
            virtual
            tableLayout="fixed"
            components={{ header: { cell: ResizeHeaderCell } }}
            scroll={{ x: metricTableWidth, y: METRIC_TABLE_HEIGHT }}
          />
        </Panel>
      </div>

      <div style={{ marginTop: 16 }}>
        <Panel title="两两截面相关性" extra={<Text type="secondary" style={{ fontSize: 11 }}>{data.pairwise_meta.latest_date || data.pairwise_meta.status}</Text>}>
          <div style={{ padding: 12 }}>
            <PairwiseHeatmap rows={pairwiseRows} meta={data.pairwise_meta} onOpenFactor={onOpenFactor} />
          </div>
        </Panel>
      </div>
    </div>
  );
};

export default FactorGlobalDashboard;
