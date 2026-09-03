import React, { useMemo, useState } from 'react';
import {
  Alert,
  Card,
  DatePicker,
  Empty,
  Segmented,
  Select,
  Spin,
  Statistic,
  Table,
  Tag,
  Typography,
} from 'antd';
import type { TableColumnsType } from 'antd';
import dayjs from 'dayjs';
import ReactECharts from 'echarts-for-react';
import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '../../api/client';

const { Text, Title } = Typography;

interface FactorOption {
  code: string;
  label: string;
  category: string;
  category_label: string;
  source_subpool: string;
}

interface FactorCategoryOption {
  code: string;
  label: string;
  count: number;
}

interface DomainOption {
  code: string;
  label: string;
  resolver_kind: string;
  dependencies: string[];
  benchmark: {
    kind: string;
    components: string[];
    name: string;
    weight_lag: number;
  };
}

interface MetricOption {
  code: string;
  label: string;
  direction: string;
  input_kind: string;
  min_periods: number;
  scope: string;
}

interface FrequencyOption {
  code: string;
  label: string;
}

interface CoverageCell {
  strategy_code: string;
  factor: string;
  factor_label: string;
  domain: string;
  domain_label: string;
  rebalance_frequency: string;
  frequency_label: string;
  rows: number;
  active_rows: number;
  active_ratio: number;
  first_active: string | null;
  last_active: string | null;
  inactive_reasons: Record<string, number>;
}

interface MonitorOverview {
  round: string;
  registry_snapshot_id: string;
  date_start: string;
  date_end: string;
  dates: string[];
  factor_pool_id: string;
  factors: FactorOption[];
  factor_categories: FactorCategoryOption[];
  domains: DomainOption[];
  metrics: MetricOption[];
  rebalance_frequencies: FrequencyOption[];
  horizons: number[];
  return_basis: string;
  summary: {
    factor_count: number;
    domain_count: number;
    cell_count: number;
    candidate_count: number;
    expected_candidates: number;
    completed_cells: number;
    expected_cells: number;
    active_cells: number;
    inactive_cells: number;
    full_active_cells: number;
    metric_count: number;
    pass: number;
    fail: number;
    suspect: number;
  };
  inactive_reason_totals: Record<string, number>;
  coverage_cells: CoverageCell[];
  artifact_rows: Record<string, number>;
  notes: string[];
}

interface SleevePoint {
  date: string;
  net_nav: number | null;
  index_nav: number | null;
  excess_nav: number | null;
  active: boolean;
  coverage: number | null;
  domain_size: number | null;
  group_count: number | null;
  candidate_count: number | null;
  reason: string | null;
}

interface SleeveSeries {
  round: string;
  factor: string;
  factor_label: string;
  domain: string;
  domain_label: string;
  rebalance_frequency: string;
  frequency_label: string;
  benchmark: DomainOption['benchmark'];
  points: SleevePoint[];
}

interface MetricSeries {
  round: string;
  factor: string;
  domain: string;
  rebalance_frequency: string;
  metric: string;
  metric_label: string;
  direction: string;
  scope: string;
  return_basis: string;
  series: { horizon: number | null; label?: string; points: [string, number | null][] }[];
}

interface SnapshotRow {
  factor: string;
  factor_label: string;
  factor_category: string;
  factor_category_label: string;
  source_subpool: string;
  value: number | null;
  active: boolean;
  coverage: number | null;
  reason: string | null;
  active_ratio: number;
  first_active: string | null;
  last_active: string | null;
}

interface MetricSnapshot {
  round: string;
  date: string;
  domain: string;
  domain_label: string;
  rebalance_frequency: string;
  frequency_label: string;
  metric: string;
  metric_label: string;
  scope: string;
  horizon: number | null;
  rows: SnapshotRow[];
}

const PERCENT_METRICS = new Set([
  'window_return',
  'volatility',
  'max_drawdown_abs',
  'bias',
  'new_high_distance',
  'holding_momentum_return',
  'holding_nonlimit_reversal',
  'holding_return_volatility',
  'holding_positive_breadth',
  'coverage',
]);

const AMOUNT_METRICS = new Set([
  'holding_amount_mean',
  'holding_amount_floor',
]);

const REASON_LABELS: Record<string, string> = {
  active: '正常形成信号',
  active_delayed: '分数延迟后形成信号',
  deferred_signal_unresolved: '本周期未形成信号（延续原持仓）',
  empty_domain: '域内无可用股票',
  no_domain_scores: '域内无有效分数',
  constant_or_invalid_score: '域内分数恒定或无效',
  insufficient_valid_scores_for_disjoint_groups: '有效分数不足以分离两侧',
  factor_axis_not_cn_stock: '非股票资产轴',
  missing_exact_date: '当日分数缺失',
};

const HORIZON_COLORS: Record<number, string> = {
  5: '#1677ff',
  10: '#13c2c2',
  20: '#52c41a',
  60: '#fa8c16',
  120: '#722ed1',
};

function queryPath(path: string, params: Record<string, string | number>): string {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => search.set(key, String(value)));
  return `${path}?${search.toString()}`;
}

function cssVar(name: string, fallback: string): string {
  if (typeof window === 'undefined') return fallback;
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;
}

function formatValue(metric: string, value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '-';
  if (PERCENT_METRICS.has(metric)) return `${(value * 100).toFixed(2)}%`;
  if (AMOUNT_METRICS.has(metric)) return `${(value / 100_000_000).toFixed(2)}亿`;
  return value.toFixed(4);
}

function reasonText(reason: string | null): string {
  if (!reason) return '-';
  return REASON_LABELS[reason] || reason;
}

function panelStyle(extra: React.CSSProperties = {}): React.CSSProperties {
  return {
    background: 'var(--bg-panel)',
    border: '1px solid var(--line)',
    borderRadius: 8,
    ...extra,
  };
}

interface MonitorResultsProps {
  apiBase?: string;
  pageTitle?: string;
  factorTitle?: string;
  showCategoryFilter?: boolean;
}

const AiFactorDomainMonitorResults: React.FC<MonitorResultsProps> = ({
  apiBase = '/strategy/ai-factor-domain-monitor',
  pageTitle = '第一阶段 · AI 因子多域监控结果',
  factorTitle = 'AI 因子',
  showCategoryFilter = false,
}) => {
  const [factor, setFactor] = useState('');
  const [factorCategories, setFactorCategories] = useState<string[]>([]);
  const [domain, setDomain] = useState('');
  const [metric, setMetric] = useState('');
  const [frequency, setFrequency] = useState('weekly');
  const [horizon, setHorizon] = useState<number>(20);
  const [snapshotDate, setSnapshotDate] = useState('');

  const overviewQuery = useQuery({
    queryKey: ['factor-domain-monitor-overview', apiBase],
    queryFn: () => apiFetch<MonitorOverview>(`${apiBase}/overview`),
    retry: false,
  });
  const overview = overviewQuery.data;
  const filteredFactors = useMemo(() => {
    const all = overview?.factors || [];
    if (!showCategoryFilter || factorCategories.length === 0) return all;
    const selected = new Set(factorCategories);
    return all.filter((item) => selected.has(item.category));
  }, [factorCategories, overview?.factors, showCategoryFilter]);
  const activeFactor = filteredFactors.some((item) => item.code === factor)
    ? factor
    : filteredFactors[0]?.code || '';
  const activeDomain = overview?.domains.some((item) => item.code === domain)
    ? domain
    : overview?.domains[0]?.code || '';
  const activeFrequency = overview?.rebalance_frequencies.some(
    (item) => item.code === frequency,
  )
    ? frequency
    : overview?.rebalance_frequencies[0]?.code || '';
  const activeMetric = overview?.metrics.some((item) => item.code === metric)
    ? metric
    : overview?.metrics.find((item) => item.code === 'sharpe')?.code
      || overview?.metrics[0]?.code
      || '';
  const activeHorizon = overview?.horizons.includes(horizon)
    ? horizon
    : overview?.horizons[0] || 20;
  const activeSnapshotDate = overview?.dates.includes(snapshotDate)
    ? snapshotDate
    : overview?.date_end || '';
  const availableSnapshotDates = useMemo(
    () => new Set(overview?.dates || []),
    [overview?.dates],
  );

  const sleeveQuery = useQuery({
    queryKey: ['factor-domain-sleeve', apiBase, activeFactor, activeDomain, activeFrequency],
    queryFn: () => apiFetch<SleeveSeries>(queryPath(
      `${apiBase}/sleeve`,
      { factor: activeFactor, domain: activeDomain, frequency: activeFrequency },
    )),
    enabled: Boolean(activeFactor && activeDomain && activeFrequency),
    retry: false,
  });

  const metricQuery = useQuery({
    queryKey: ['factor-domain-metric', apiBase, activeFactor, activeDomain, activeFrequency, activeMetric],
    queryFn: () => apiFetch<MetricSeries>(queryPath(
      `${apiBase}/metrics`,
      {
        factor: activeFactor,
        domain: activeDomain,
        frequency: activeFrequency,
        metric: activeMetric,
      },
    )),
    enabled: Boolean(activeFactor && activeDomain && activeFrequency && activeMetric),
    retry: false,
  });

  const snapshotQuery = useQuery({
    queryKey: [
      'ai-factor-domain-snapshot',
      apiBase,
      activeDomain,
      activeFrequency,
      activeMetric,
      activeHorizon,
      activeSnapshotDate,
    ],
    queryFn: () => apiFetch<MetricSnapshot>(queryPath(
      `${apiBase}/snapshot`,
      {
        domain: activeDomain,
        frequency: activeFrequency,
        metric: activeMetric,
        horizon: activeHorizon,
        date: activeSnapshotDate,
      },
    )),
    enabled: Boolean(
      activeDomain
      && activeFrequency
      && activeMetric
      && activeHorizon
      && activeSnapshotDate
    ),
    retry: false,
  });

  const selectedDomain = overview?.domains.find((item) => item.code === activeDomain);
  const selectedMetric = overview?.metrics.find((item) => item.code === activeMetric);
  const isPeriodMetric = selectedMetric?.scope === 'period_series';

  const navOptions = useMemo(() => {
    const points = sleeveQuery.data?.points || [];
    const text = cssVar('--text', '#122033');
    const muted = cssVar('--muted', '#617289');
    const line = cssVar('--chart-split-line', '#d9d9d9');
    return {
      animation: false,
      textStyle: { color: text },
      tooltip: { trigger: 'axis' },
      legend: { top: 2, textStyle: { color: muted } },
      grid: { left: 54, right: 18, top: 42, bottom: 54 },
      xAxis: {
        type: 'category',
        data: points.map((point) => point.date),
        axisLabel: { color: muted },
        axisLine: { lineStyle: { color: line } },
      },
      yAxis: {
        type: 'value',
        scale: true,
        axisLabel: { color: muted },
        splitLine: { lineStyle: { color: line, opacity: 0.55 } },
      },
      dataZoom: [{ type: 'inside' }, { type: 'slider', height: 18, bottom: 8 }],
      series: [
        {
          name: '多头净值',
          type: 'line',
          showSymbol: false,
          connectNulls: false,
          lineStyle: { width: 1.5, color: '#1677ff' },
          itemStyle: { color: '#1677ff' },
          data: points.map((point) => point.net_nav),
        },
        {
          name: '域指数',
          type: 'line',
          showSymbol: false,
          connectNulls: false,
          lineStyle: { width: 1.2, color: '#8c8c8c' },
          itemStyle: { color: '#8c8c8c' },
          data: points.map((point) => point.index_nav),
        },
        {
          name: '净超额',
          type: 'line',
          showSymbol: false,
          connectNulls: false,
          lineStyle: { width: 1.6, color: '#52c41a' },
          itemStyle: { color: '#52c41a' },
          data: points.map((point) => point.excess_nav),
        },
      ],
    };
  }, [sleeveQuery.data]);

  const metricOptions = useMemo(() => {
    const data = metricQuery.data;
    const text = cssVar('--text', '#122033');
    const muted = cssVar('--muted', '#617289');
    const line = cssVar('--chart-split-line', '#d9d9d9');
    const dates = Array.from(new Set(
      (data?.series || []).flatMap((item) => item.points.map((point) => point[0])),
    )).sort();
    const boundedCorrelation = activeMetric === 'domain_ic'
      || activeMetric === 'peer_score_spearman_mean';
    return {
      animation: false,
      textStyle: { color: text },
      tooltip: {
        trigger: 'axis',
        valueFormatter: (value: number | null) => formatValue(activeMetric, value),
      },
      legend: { top: 2, textStyle: { color: muted } },
      grid: { left: 58, right: 18, top: 42, bottom: 54 },
      xAxis: {
        type: 'category',
        data: dates,
        axisLabel: { color: muted },
        axisLine: { lineStyle: { color: line } },
      },
      yAxis: {
        type: 'value',
        scale: !boundedCorrelation,
        min: boundedCorrelation ? -1 : undefined,
        max: boundedCorrelation ? 1 : undefined,
        axisLabel: {
          color: muted,
          formatter: (value: number) => formatValue(activeMetric, value),
        },
        splitLine: { lineStyle: { color: line, opacity: 0.55 } },
      },
      dataZoom: [{ type: 'inside' }, { type: 'slider', height: 18, bottom: 8 }],
      series: (data?.series || []).map((item) => {
        const pointByDate = new Map(item.points);
        const color = item.horizon === null
          ? '#722ed1'
          : HORIZON_COLORS[item.horizon];
        return {
          name: item.label || (item.horizon === null ? data?.metric_label : `${item.horizon}d`),
          type: 'line',
          showSymbol: false,
          connectNulls: false,
          lineStyle: { width: item.horizon === null || item.horizon === activeHorizon ? 2.2 : 1.1 },
          itemStyle: { color },
          data: dates.map((date) => pointByDate.get(date) ?? null),
          markLine: boundedCorrelation ? {
            symbol: 'none',
            silent: true,
            lineStyle: { color: muted, type: 'dashed', opacity: 0.7 },
            data: [{ yAxis: 0 }],
          } : undefined,
        };
      }),
    };
  }, [metricQuery.data, activeMetric, activeHorizon]);

  const snapshotRows = useMemo(() => {
    const rows = snapshotQuery.data?.rows || [];
    if (!showCategoryFilter || factorCategories.length === 0) return rows;
    const selected = new Set(factorCategories);
    return rows.filter((row) => selected.has(row.factor_category));
  }, [factorCategories, showCategoryFilter, snapshotQuery.data?.rows]);

  const snapshotColumns = useMemo<TableColumnsType<SnapshotRow>>(() => [
    {
      title: factorTitle,
      dataIndex: 'factor_label',
      key: 'factor_label',
      width: 260,
      fixed: 'left',
      sorter: (a, b) => a.factor_label.localeCompare(b.factor_label),
      filters: filteredFactors.map((item) => ({ text: item.label, value: item.code })),
      filterSearch: true,
      onFilter: (value, row) => row.factor === value,
      render: (value: string, row) => (
        <div style={{ lineHeight: 1.25 }}>
          <div style={{ fontWeight: 600 }}>{value}</div>
          <Text type="secondary" style={{ fontSize: 10, fontFamily: 'var(--font-mono)' }}>
            {row.factor}
          </Text>
        </div>
      ),
    },
    ...(showCategoryFilter ? [{
      title: '类别',
      dataIndex: 'factor_category_label',
      key: 'factor_category',
      width: 100,
      sorter: (a: SnapshotRow, b: SnapshotRow) => (
        a.factor_category_label.localeCompare(b.factor_category_label)
      ),
      filters: (overview?.factor_categories || []).map((item) => ({
        text: `${item.label} (${item.count})`,
        value: item.code,
      })),
      onFilter: (value: React.Key | boolean, row: SnapshotRow) => row.factor_category === value,
      render: (value: string, row: SnapshotRow) => (
        <Tag color={row.source_subpool === 'current_ai' ? 'purple' : 'blue'}>{value}</Tag>
      ),
    }] : []),
    {
      title: isPeriodMetric
        ? (selectedMetric?.label || activeMetric)
        : `${selectedMetric?.label || activeMetric} · ${activeHorizon}d`,
      dataIndex: 'value',
      key: 'value',
      width: 150,
      sorter: (a, b) => (a.value ?? Number.NEGATIVE_INFINITY) - (b.value ?? Number.NEGATIVE_INFINITY),
      defaultSortOrder: 'descend',
      render: (value: number | null) => (
        <Text strong={value !== null}>{formatValue(activeMetric, value)}</Text>
      ),
    },
    {
      title: '当日资格',
      dataIndex: 'active',
      key: 'active',
      width: 96,
      filters: [
        { text: 'Active', value: true },
        { text: 'Inactive', value: false },
      ],
      onFilter: (value, row) => row.active === value,
      sorter: (a, b) => Number(a.active) - Number(b.active),
      render: (value: boolean) => (
        <Tag color={value ? 'success' : 'default'}>{value ? 'Active' : 'Inactive'}</Tag>
      ),
    },
    {
      title: '当日覆盖率',
      dataIndex: 'coverage',
      key: 'coverage',
      width: 110,
      sorter: (a, b) => (a.coverage ?? Number.NEGATIVE_INFINITY) - (b.coverage ?? Number.NEGATIVE_INFINITY),
      render: (value: number | null) => formatValue('coverage', value),
    },
    {
      title: '全期 Active',
      dataIndex: 'active_ratio',
      key: 'active_ratio',
      width: 110,
      sorter: (a, b) => a.active_ratio - b.active_ratio,
      render: (value: number) => `${(value * 100).toFixed(1)}%`,
    },
    {
      title: '有效区间',
      key: 'active_range',
      width: 210,
      sorter: (a, b) => `${a.first_active || ''}|${a.last_active || ''}`.localeCompare(
        `${b.first_active || ''}|${b.last_active || ''}`,
      ),
      render: (_, row) => (
        <Text type="secondary">{row.first_active || '-'} → {row.last_active || '-'}</Text>
      ),
    },
    {
      title: 'Inactive 原因',
      dataIndex: 'reason',
      key: 'reason',
      width: 140,
      sorter: (a, b) => reasonText(a.reason).localeCompare(reasonText(b.reason)),
      filters: Array.from(new Set(snapshotRows.map((row) => row.reason).filter(Boolean)))
        .map((value) => ({ text: reasonText(value), value: value as string })),
      filterSearch: true,
      onFilter: (value, row) => row.reason === value,
      render: (value: string | null) => reasonText(value),
    },
  ], [
    activeHorizon,
    activeMetric,
    factorTitle,
    filteredFactors,
    isPeriodMetric,
    overview?.factor_categories,
    selectedMetric,
    showCategoryFilter,
    snapshotRows,
  ]);

  if (overviewQuery.isLoading) {
    return (
      <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
        <Spin size="large" />
      </div>
    );
  }

  if (overviewQuery.error || !overview) {
    return (
      <div style={{ padding: 16 }}>
        <Alert
          type="error"
          showIcon
          title="多维结果读取失败"
          description={String(overviewQuery.error || '本轮结果产物不存在')}
        />
      </div>
    );
  }

  const benchmarkText = selectedDomain
    ? `${selectedDomain.benchmark.components.join(' + ')}${selectedDomain.benchmark.weight_lag ? '（T-1 自由流通市值）' : ''}`
    : '-';

  return (
    <div style={{ flex: 1, overflow: 'auto', minHeight: 0, padding: 16 }}>
      <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 12, marginBottom: 12 }}>
        <div>
          <Title level={5} style={{ margin: 0 }}>{pageTitle}</Title>
          <Text type="secondary">
            {overview.date_start} → {overview.date_end} · registry {overview.registry_snapshot_id}
          </Text>
        </div>
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', justifyContent: 'flex-end' }}>
          <Tag color="blue">latest → {overview.round}</Tag>
          <Tag color="green">{overview.summary.pass} PASS</Tag>
          <Tag>{overview.return_basis}</Tag>
        </div>
      </div>

      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 12 }}
        title="本页是第一阶段监控结果，不是动态配置策略"
        description={overview.notes.join(' ')}
      />

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: 8, marginBottom: 12 }}>
        <Card size="small"><Statistic title={factorTitle} value={overview.summary.factor_count} /></Card>
        <Card size="small"><Statistic title="宽基域" value={overview.summary.domain_count} /></Card>
        <Card size="small"><Statistic title="候选账户" value={overview.summary.candidate_count} suffix={`/ ${overview.summary.expected_candidates}`} /></Card>
        <Card size="small"><Statistic title="因子 × 域 × 频率" value={overview.summary.completed_cells} suffix={`/ ${overview.summary.expected_cells}`} /></Card>
        <Card size="small"><Statistic title="曾有有效信号" value={overview.summary.active_cells} suffix={`/ ${overview.summary.cell_count}`} /></Card>
        <Card size="small"><Statistic title="已注册指标" value={overview.summary.metric_count} /></Card>
        <Card size="small"><Statistic title="指标立方体" value={(overview.artifact_rows.metric_cube || 0) + (overview.artifact_rows.holding_market_metric_cube || 0)} groupSeparator="," /></Card>
      </div>

      <div style={{ ...panelStyle({ padding: 12, marginBottom: 12 }) }}>
        <div style={{ display: 'flex', gap: 12, alignItems: 'flex-end', flexWrap: 'wrap' }}>
          {showCategoryFilter && (
            <label style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
              <Text type="secondary" style={{ fontSize: 11 }}>因子类别</Text>
              <Select
                mode="multiple"
                allowClear
                maxTagCount="responsive"
                placeholder="全部类别"
                value={factorCategories}
                onChange={setFactorCategories}
                options={(overview.factor_categories || []).map((item) => ({
                  label: `${item.label} (${item.count})`,
                  value: item.code,
                }))}
                style={{ minWidth: 220, maxWidth: 360 }}
              />
            </label>
          )}
          <label style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            <Text type="secondary" style={{ fontSize: 11 }}>{factorTitle}</Text>
            <Select
              showSearch={{ optionFilterProp: 'label' }}
              value={activeFactor}
              onChange={setFactor}
              options={filteredFactors.map((item) => ({
                label: showCategoryFilter ? `${item.label} · ${item.category_label}` : item.label,
                value: item.code,
              }))}
              style={{ width: 280 }}
            />
          </label>
          <label style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            <Text type="secondary" style={{ fontSize: 11 }}>域</Text>
            <Select
              value={activeDomain}
              onChange={setDomain}
              options={overview.domains.map((item) => ({ label: item.label, value: item.code }))}
              style={{ width: 130 }}
            />
          </label>
          <label style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            <Text type="secondary" style={{ fontSize: 11 }}>调仓频率</Text>
            <Segmented<string>
              value={activeFrequency}
              onChange={setFrequency}
              options={overview.rebalance_frequencies.map((item) => ({
                label: item.label,
                value: item.code,
              }))}
            />
          </label>
          <label style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            <Text type="secondary" style={{ fontSize: 11 }}>指标</Text>
            <Select
              showSearch={{ optionFilterProp: 'label' }}
              value={activeMetric}
              onChange={setMetric}
              options={overview.metrics.map((item) => ({ label: item.label, value: item.code }))}
              style={{ width: 180 }}
            />
          </label>
          {isPeriodMetric ? (
            <label style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
              <Text type="secondary" style={{ fontSize: 11 }}>指标周期</Text>
              <Tag style={{ margin: 0, padding: '4px 10px' }}>按调仓周期</Tag>
            </label>
          ) : (
            <label style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
              <Text type="secondary" style={{ fontSize: 11 }}>横截面周期</Text>
              <Segmented<number>
                value={activeHorizon}
                onChange={setHorizon}
                options={overview.horizons.map((value) => ({ label: `${value}d`, value }))}
              />
            </label>
          )}
          <label style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            <Text type="secondary" style={{ fontSize: 11 }}>横截面日期</Text>
            <DatePicker
              allowClear={false}
              value={activeSnapshotDate ? dayjs(activeSnapshotDate) : null}
              minDate={dayjs(overview.date_start)}
              maxDate={dayjs(overview.date_end)}
              disabledDate={(current) => (
                !availableSnapshotDates.has(current.format('YYYY-MM-DD'))
              )}
              format="YYYY-MM-DD"
              onChange={(value) => {
                if (value) setSnapshotDate(value.format('YYYY-MM-DD'));
              }}
              style={{ width: 142 }}
            />
          </label>
          <div style={{ marginLeft: 'auto', minWidth: 240 }}>
            <Text type="secondary" style={{ fontSize: 11 }}>域指数基准</Text>
            <div style={{ fontSize: 12, fontWeight: 600 }}>{benchmarkText}</div>
          </div>
        </div>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(460px, 1fr))', gap: 12, marginBottom: 12 }}>
        <div style={{ ...panelStyle({ minHeight: 360, padding: 10 }) }}>
          <div style={{ fontWeight: 600, marginBottom: 4 }}>
            多头、域指数与净超额净值 · {sleeveQuery.data?.frequency_label || activeFrequency}
          </div>
          {sleeveQuery.isLoading ? (
            <div style={{ height: 310, display: 'flex', alignItems: 'center', justifyContent: 'center' }}><Spin /></div>
          ) : sleeveQuery.error ? (
            <Alert type="error" showIcon title="NAV 读取失败" description={String(sleeveQuery.error)} />
          ) : sleeveQuery.data?.points.length ? (
            <ReactECharts option={navOptions} style={{ height: 320, width: '100%' }} />
          ) : (
            <Empty description="暂无 NAV" />
          )}
        </div>
        <div style={{ ...panelStyle({ minHeight: 360, padding: 10 }) }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 4 }}>
            <span style={{ fontWeight: 600 }}>
              {selectedMetric?.label || metric}{isPeriodMetric ? ' · 调仓周期序列' : ' · 多周期'}
            </span>
            <Text type="secondary" style={{ fontSize: 11 }}>
              {selectedMetric?.direction || '-'} · {metricQuery.data?.return_basis || overview.return_basis}
            </Text>
          </div>
          {metricQuery.isLoading ? (
            <div style={{ height: 310, display: 'flex', alignItems: 'center', justifyContent: 'center' }}><Spin /></div>
          ) : metricQuery.error ? (
            <Alert type="error" showIcon title="指标时序读取失败" description={String(metricQuery.error)} />
          ) : metricQuery.data?.series.length ? (
            <ReactECharts option={metricOptions} style={{ height: 320, width: '100%' }} />
          ) : (
            <Empty description="暂无指标时序" />
          )}
        </div>
      </div>

      <div style={{ ...panelStyle({ padding: 10 }) }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, marginBottom: 8 }}>
          <div>
            <span style={{ fontWeight: 600 }}>因子横截面对比</span>
            <Text type="secondary" style={{ marginLeft: 8 }}>
              {selectedDomain?.label} · {sleeveQuery.data?.frequency_label || activeFrequency} · {activeSnapshotDate} · {selectedMetric?.label}
              {isPeriodMetric ? '' : ` · ${activeHorizon}d`}
            </Text>
          </div>
          <Text type="secondary" style={{ fontSize: 11 }}>
            {isPeriodMetric
              ? 'IC 取截至所选日期最后一个已结束持有期；资格状态按最近一期调仓信号判断'
              : 'Inactive 按最近一期调仓信号判断；NaN 表示完整窗口不足或包含 Inactive'}
          </Text>
        </div>
        {snapshotQuery.isLoading ? (
          <div style={{ height: 280, display: 'flex', alignItems: 'center', justifyContent: 'center' }}><Spin /></div>
        ) : snapshotQuery.error ? (
          <Alert type="error" showIcon title="横截面读取失败" description={String(snapshotQuery.error)} />
        ) : (
          <Table<SnapshotRow>
            rowKey="factor"
            size="small"
            columns={snapshotColumns}
            dataSource={snapshotRows}
            pagination={false}
            scroll={{ x: showCategoryFilter ? 1180 : 1080, y: 560 }}
            sticky
          />
        )}
      </div>
    </div>
  );
};

export default AiFactorDomainMonitorResults;
