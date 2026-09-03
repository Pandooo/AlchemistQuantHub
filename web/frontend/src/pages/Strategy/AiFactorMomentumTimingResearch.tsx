import React, { useMemo, useState } from 'react';
import {
  Alert,
  Card,
  Empty,
  Segmented,
  Select,
  Spin,
  Table,
  Tag,
  Typography,
} from 'antd';
import type { TableColumnsType } from 'antd';
import ReactECharts from 'echarts-for-react';
import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '../../api/client';
import { getChartTokens } from '../../components/charts/chart-tokens';
import { useThemeStore } from '../../stores/themeStore';

const { Text, Title } = Typography;

interface CodeLabel {
  code: string;
  label: string;
}

interface TimingMetric extends CodeLabel {
  scope: string;
  horizons: number[];
}

interface TimingSummaryRow {
  [key: `bucket_${number}_final_nav`]: number | null;
  study_id: string;
  domain: string | null;
  domain_label: string;
  rebalance_frequency: string | null;
  frequency_label: string;
  metric: string | null;
  metric_label: string;
  horizon: number | null;
  metric_scope: string;
  signal_rows: number;
  valid_forward_rows: number;
  comparable_periods: number;
  first_exit_date: string | null;
  last_exit_date: string | null;
  extreme_nav_spread: number | null;
  terminal_monotonicity_spearman: number | null;
  mean_historical_monotonicity_spearman: number | null;
  positive_historical_spearman_rate: number | null;
  exact_increasing_rate: number | null;
  exact_decreasing_rate: number | null;
  classification: string;
  classification_label: string;
  is_aggregate: boolean;
  child_study_count: number;
  source_child_study_count?: number;
  aggregation_dimensions: TimingDimension[];
  dimension_members: Record<TimingDimension, string[]>;
}

type TimingDimension = 'domain' | 'rebalance_frequency' | 'metric' | 'horizon';

interface MomentumTimingResearchProps {
  apiBase?: string;
  pageTitle?: string;
}

interface TimingAvailableValues {
  domain: CodeLabel[];
  rebalance_frequency: CodeLabel[];
  metric: CodeLabel[];
  horizon: CodeLabel[];
}

interface TimingOverview {
  round: string;
  source_round: string;
  schema_version: string;
  date_start: string;
  date_end: string;
  domains: CodeLabel[];
  rebalance_frequencies: CodeLabel[];
  metrics: TimingMetric[];
  summary: {
    study_count: number;
    expected_studies: number;
    source_study_count?: number;
    signal_rows: number;
    comparable_period_rows: number;
    classification_counts: Record<string, number>;
  };
  rows: TimingSummaryRow[];
  available_values?: TimingAvailableValues;
  aggregation?: {
    dimensions: TimingDimension[];
    dimension_labels: string[];
    exclusions: string[];
    source_study_count: number;
    weighting: string;
    alignment: string;
  };
  method: {
    signal_bins: number[];
    signal_labels: number[];
    bucket_count: number;
    [key: string]: unknown;
  };
  notes: string[];
}

interface BucketPoint {
  signal_date: string;
  entry_date: string;
  exit_date: string;
  return: number | null;
  nav: number | null;
  factor_count: number;
}

interface TimingResult {
  round: string;
  summary: TimingSummaryRow;
  bucket_series: {
    signal: number;
    label: string;
    points: BucketPoint[];
  }[];
  monotonicity_points: {
    [key: `bucket_${number}_nav`]: number | null;
    date: string;
    spearman: number | null;
    exact_increasing: boolean;
    exact_decreasing: boolean;
  }[];
  indicator_ic: {
    frequency: string;
    forward_horizons: number[];
    mean: number | null;
    points: {
      date: string;
      entry_date: string | null;
      exit_date: string | null;
      raw_ic: number | null;
      cumulative_ic: number | null;
      cumulative_win_rate: number | null;
      factor_count: number | null;
      child_study_count: number;
    }[];
  };
}

const DEFAULT_SIGNAL_LABELS = [0, 1, 2, 3];
const CLASSIFICATION_COLORS: Record<string, string> = {
  stable_momentum: 'green',
  stable_reversal: 'volcano',
  unstable: 'default',
  insufficient_history: 'gold',
};
const TIMING_DIMENSION_OPTIONS: { value: TimingDimension; label: string }[] = [
  { value: 'domain', label: '域' },
  { value: 'rebalance_frequency', label: '调仓' },
  { value: 'metric', label: '指标' },
  { value: 'horizon', label: '截面周期' },
];

function panelStyle(extra: React.CSSProperties = {}): React.CSSProperties {
  return {
    background: 'var(--bg-panel)',
    border: '1px solid var(--line)',
    borderRadius: 8,
    ...extra,
  };
}

function queryPath(path: string, params: Record<string, string | number | null>): string {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value !== null) search.set(key, String(value));
  });
  return `${path}?${search.toString()}`;
}

function formatNumber(value: number | null | undefined, digits = 4): string {
  return value === null || value === undefined || Number.isNaN(value)
    ? '-'
    : value.toFixed(digits);
}

function formatPercent(value: number | null | undefined): string {
  return value === null || value === undefined || Number.isNaN(value)
    ? '-'
    : `${(value * 100).toFixed(1)}%`;
}

function compareText(left: string, right: string): number {
  return left.localeCompare(right, 'zh-CN');
}

function compareNullableNumber(
  left: number | null | undefined,
  right: number | null | undefined,
): number {
  if (left === null || left === undefined || Number.isNaN(left)) {
    return right === null || right === undefined || Number.isNaN(right) ? 0 : -1;
  }
  if (right === null || right === undefined || Number.isNaN(right)) return 1;
  return left - right;
}

function labelFilters(
  rows: TimingSummaryRow[],
  field: 'domain_label' | 'frequency_label' | 'metric_label' | 'classification_label',
) {
  return Array.from(new Set(rows.map((row) => row[field])))
    .sort(compareText)
    .map((value) => ({ text: value, value }));
}

function horizonCode(value: number | null): string {
  return value === null ? 'raw' : String(value);
}

function colorWithOpacity(color: string, opacity: number): string {
  const normalized = color.trim().replace(/^#/, '');
  const expanded = normalized.length === 3
    ? normalized.split('').map((item) => `${item}${item}`).join('')
    : normalized;
  if (!/^[0-9a-f]{6}$/i.test(expanded)) return color;
  const red = Number.parseInt(expanded.slice(0, 2), 16);
  const green = Number.parseInt(expanded.slice(2, 4), 16);
  const blue = Number.parseInt(expanded.slice(4, 6), 16);
  return `rgba(${red}, ${green}, ${blue}, ${opacity.toFixed(3)})`;
}

function bucketCurveColors(count: number, darkTheme: boolean): string[] {
  const red = darkTheme ? '#ff7875' : '#dc2626';
  const green = darkTheme ? '#95de64' : '#059669';
  const blue = darkTheme ? '#69b1ff' : '#1677ff';
  if (count <= 1) return [red];
  if (count === 2) return [red, green];
  const blueCount = count - 2;
  const blueColors = Array.from({ length: blueCount }, (_, index) => (
    colorWithOpacity(blue, 0.3 + (0.7 * index) / Math.max(blueCount - 1, 1))
  ));
  return [red, ...blueColors, green];
}

const AiFactorMomentumTimingResearch: React.FC<MomentumTimingResearchProps> = ({
  apiBase = '/strategy/ai-factor-domain-monitor',
  pageTitle = 'AI 因子 · 指标四分位动量研究',
}) => {
  const theme = useThemeStore((state) => state.theme);
  const darkTheme = theme === 'dark' || theme === 'cyberpunk';
  const chartTokens = useMemo(() => {
    const tokens = getChartTokens();
    const chartDarkTheme = theme === 'dark' || theme === 'cyberpunk';
    return {
      ...tokens,
      text: tokens.text || (chartDarkTheme ? '#e6e9ef' : '#122033'),
      bg: tokens.bg || (chartDarkTheme ? '#171f29' : '#ffffff'),
    };
  }, [theme]);
  const [domain, setDomain] = useState('csi300');
  const [frequency, setFrequency] = useState('weekly');
  const [metric, setMetric] = useState('sharpe');
  const [horizon, setHorizon] = useState<number | null>(20);
  const [aggregateDimensions, setAggregateDimensions] = useState<TimingDimension[]>([]);
  const [exclusions, setExclusions] = useState<string[]>([]);

  const overviewQuery = useQuery({
    queryKey: ['factor-momentum-timing-overview', apiBase],
    queryFn: () => apiFetch<TimingOverview>(
      `${apiBase}/momentum-timing/overview`,
    ),
    retry: false,
  });
  const baseOverview = overviewQuery.data;
  const signalLabels = useMemo(() => {
    const labels = baseOverview?.method.signal_labels;
    return Array.isArray(labels) && labels.length > 1 ? labels : DEFAULT_SIGNAL_LABELS;
  }, [baseOverview?.method.signal_labels]);
  const bucketCount = signalLabels.length;
  const bucketWidth = 100 / bucketCount;
  const lowestSignal = signalLabels[0];
  const highestSignal = signalLabels[signalLabels.length - 1];
  const bucketColors = useMemo(
    () => bucketCurveColors(bucketCount, darkTheme),
    [bucketCount, darkTheme],
  );
  const aggregateParam = aggregateDimensions.join(',');
  const exclusionParam = exclusions.join(',');
  const customOverviewQuery = useQuery({
    queryKey: [
      'factor-momentum-timing-custom-overview',
      apiBase,
      aggregateParam,
      exclusionParam,
    ],
    queryFn: () => apiFetch<TimingOverview>(queryPath(
      `${apiBase}/momentum-timing/custom-overview`,
      { aggregate: aggregateParam, exclude: exclusionParam },
    )),
    enabled: Boolean(baseOverview),
    retry: false,
  });
  const overview = customOverviewQuery.data;
  const availableValues = overview?.available_values;
  const domainOptions = availableValues?.domain || overview?.domains || [];
  const frequencyOptions = availableValues?.rebalance_frequency
    || overview?.rebalance_frequencies
    || [];
  const metricOptions = availableValues?.metric || overview?.metrics || [];
  const aggregatesDomain = aggregateDimensions.includes('domain');
  const aggregatesFrequency = aggregateDimensions.includes('rebalance_frequency');
  const aggregatesMetric = aggregateDimensions.includes('metric');
  const aggregatesHorizon = aggregateDimensions.includes('horizon');
  const activeDomain = domainOptions.some((item) => item.code === domain)
    ? domain
    : domainOptions[0]?.code || '';
  const activeFrequency = frequencyOptions.some((item) => item.code === frequency)
    ? frequency
    : frequencyOptions[0]?.code || '';
  const activeMetric = metricOptions.some((item) => item.code === metric)
    ? metric
    : metricOptions[0]?.code || '';

  const tableRows = useMemo(
    () => (overview?.rows || []).filter((row) => (
      (aggregatesDomain || row.domain === activeDomain)
      && (aggregatesFrequency || row.rebalance_frequency === activeFrequency)
    )),
    [
      overview?.rows,
      aggregatesDomain,
      activeDomain,
      aggregatesFrequency,
      activeFrequency,
    ],
  );
  const horizonOptions = useMemo(() => {
    if (aggregatesHorizon) return [];
    const codes = new Set(
      tableRows
        .filter((row) => aggregatesMetric || row.metric === activeMetric)
        .map((row) => horizonCode(row.horizon)),
    );
    return Array.from(codes)
      .sort((left, right) => {
        if (left === 'raw') return -1;
        if (right === 'raw') return 1;
        return Number(left) - Number(right);
      })
      .map((code) => ({
        value: code,
        label: code === 'raw' ? '原始周期' : `${code}日`,
      }));
  }, [tableRows, aggregatesHorizon, aggregatesMetric, activeMetric]);
  const requestedHorizonCode = horizonCode(horizon);
  const activeHorizonCode = horizonOptions.some((item) => item.value === requestedHorizonCode)
    ? requestedHorizonCode
    : horizonOptions[0]?.value || 'raw';
  const selectedRow = useMemo(
    () => tableRows.find((row) => (
      (aggregatesMetric || row.metric === activeMetric)
      && (aggregatesHorizon || horizonCode(row.horizon) === activeHorizonCode)
    )) || tableRows[0],
    [
      tableRows,
      aggregatesMetric,
      activeMetric,
      aggregatesHorizon,
      activeHorizonCode,
    ],
  );

  const resultQuery = useQuery({
    queryKey: [
      'factor-momentum-timing-custom-result',
      apiBase,
      selectedRow?.study_id,
      aggregateParam,
      exclusionParam,
    ],
    queryFn: () => apiFetch<TimingResult>(queryPath(
      `${apiBase}/momentum-timing/custom-result`,
      {
        study_id: selectedRow?.study_id || '',
        aggregate: aggregateParam,
        exclude: exclusionParam,
      },
    )),
    enabled: Boolean(selectedRow?.study_id),
    retry: false,
  });
  const result = resultQuery.data;

  const exclusionOptions = useMemo(() => {
    const horizonCodes = Array.from(new Set(
      (baseOverview?.rows || []).map((row) => horizonCode(row.horizon)),
    )).sort((left, right) => {
      if (left === 'raw') return -1;
      if (right === 'raw') return 1;
      return Number(left) - Number(right);
    });
    return [
      {
        label: '域',
        options: (baseOverview?.domains || []).map((item) => ({
          label: item.label,
          value: `domain:${item.code}`,
        })),
      },
      {
        label: '调仓',
        options: (baseOverview?.rebalance_frequencies || []).map((item) => ({
          label: item.label,
          value: `rebalance_frequency:${item.code}`,
        })),
      },
      {
        label: '指标',
        options: (baseOverview?.metrics || []).map((item) => ({
          label: item.label,
          value: `metric:${item.code}`,
        })),
      },
      {
        label: '截面周期',
        options: horizonCodes.map((code) => ({
          label: code === 'raw' ? '原始周期' : `${code}日`,
          value: `horizon:${code}`,
        })),
      },
    ];
  }, [baseOverview]);
  const tableContext = [
    aggregatesDomain
      ? '域聚合'
      : domainOptions.find((item) => item.code === activeDomain)?.label || activeDomain,
    aggregatesFrequency
      ? '调仓聚合'
      : frequencyOptions.find((item) => item.code === activeFrequency)?.label || activeFrequency,
  ].join(' · ');

  const navOption = useMemo(() => {
    const tokens = chartTokens;
    return {
      animation: false,
      color: bucketColors,
      textStyle: { color: tokens.text },
      tooltip: {
        trigger: 'axis',
        backgroundColor: tokens.bg,
        borderColor: tokens.axisLine,
        textStyle: { color: tokens.text },
      },
      legend: { type: 'scroll', top: 0, textStyle: { color: tokens.text } },
      grid: { left: 56, right: 24, top: 42, bottom: 48 },
      xAxis: {
        type: 'category',
        boundaryGap: false,
        data: result?.bucket_series[0]?.points.map((point) => point.exit_date) || [],
        axisLabel: { color: tokens.text, hideOverlap: true },
        axisLine: { lineStyle: { color: tokens.axisLine } },
      },
      yAxis: {
        type: 'value',
        scale: true,
        axisLabel: { color: tokens.text },
        axisLine: { lineStyle: { color: tokens.axisLine } },
        splitLine: { lineStyle: { color: tokens.splitLine } },
      },
      series: (result?.bucket_series || []).map((series, index) => ({
        name: `${series.label}（${series.signal * bucketWidth}%~${(series.signal + 1) * bucketWidth}%）`,
        type: 'line',
        showSymbol: false,
        connectNulls: false,
        data: series.points.map((point) => point.nav),
        lineStyle: {
          color: bucketColors[index],
          width: series.signal === highestSignal ? 2.5 : 1.8,
        },
        itemStyle: { color: bucketColors[index] },
      })),
    };
  }, [bucketColors, bucketWidth, chartTokens, highestSignal, result]);

  const indicatorIcOption = useMemo(() => {
    const tokens = chartTokens;
    const points = result?.indicator_ic.points || [];
    const mean = result?.indicator_ic.mean;
    const rawIc = points.map((point) => point.raw_ic);
    const smoothedIc = rawIc.map((_, index) => {
      if (index < 4) return null;
      const window = rawIc.slice(index - 4, index + 1);
      if (window.some((value) => value === null)) return null;
      return window.reduce<number>((total, value) => total + Number(value), 0) / 5;
    });
    const axisPercent = (value: number) => `${(value * 100).toFixed(1)}%`;
    return {
      animation: false,
      textStyle: { color: tokens.text },
      tooltip: {
        trigger: 'axis',
        backgroundColor: tokens.bg,
        borderColor: tokens.axisLine,
        textStyle: { color: tokens.text },
      },
      legend: { type: 'scroll', top: 0, textStyle: { color: tokens.text } },
      grid: { left: 118, right: 56, top: 42, bottom: 48 },
      xAxis: {
        type: 'category',
        boundaryGap: false,
        data: points.map((point) => point.date),
        axisLabel: { color: tokens.text, hideOverlap: true },
        axisLine: { lineStyle: { color: tokens.axisLine } },
      },
      yAxis: [
        {
          type: 'value',
          name: '累计 IC',
          scale: true,
          nameTextStyle: { color: tokens.text },
          axisLabel: { color: tokens.text },
          axisLine: { show: true, lineStyle: { color: tokens.axisLine } },
          splitLine: { lineStyle: { color: tokens.splitLine } },
        },
        {
          type: 'value',
          name: '累计胜率',
          position: 'left',
          offset: 62,
          min: 0,
          max: 1,
          nameTextStyle: { color: tokens.text },
          axisLabel: { color: tokens.text, formatter: axisPercent },
          axisLine: { show: true, lineStyle: { color: tokens.axisLine } },
          splitLine: { show: false },
        },
        {
          type: 'value',
          name: '5日平滑 IC',
          position: 'right',
          scale: true,
          nameTextStyle: { color: tokens.text },
          axisLabel: { color: tokens.text, formatter: axisPercent },
          axisLine: { show: true, lineStyle: { color: tokens.axisLine } },
          splitLine: { show: false },
        },
      ],
      series: [
        {
          name: '累计 IC',
          type: 'line',
          yAxisIndex: 0,
          showSymbol: false,
          connectNulls: false,
          data: points.map((point) => point.cumulative_ic),
          lineStyle: { color: '#1677ff', width: 2.2 },
          itemStyle: { color: '#1677ff' },
          tooltip: { valueFormatter: (value: number | null) => formatNumber(value) },
        },
        {
          name: '累计 IC 胜率',
          type: 'line',
          yAxisIndex: 1,
          showSymbol: false,
          connectNulls: false,
          data: points.map((point) => point.cumulative_win_rate),
          lineStyle: { color: '#52c41a', width: 1.8 },
          itemStyle: { color: '#52c41a' },
          tooltip: { valueFormatter: (value: number | null) => formatPercent(value) },
        },
        {
          name: '5日平滑 IC',
          type: 'line',
          yAxisIndex: 2,
          showSymbol: false,
          connectNulls: false,
          data: smoothedIc,
          lineStyle: { color: '#fa8c16', width: 1.2, opacity: 0.72 },
          itemStyle: { color: '#fa8c16' },
          tooltip: { valueFormatter: (value: number | null) => formatPercent(value) },
        },
        ...(mean === null || mean === undefined ? [] : [{
          name: `平均原始 IC ${formatPercent(mean)}`,
          type: 'line',
          yAxisIndex: 2,
          showSymbol: false,
          silent: true,
          data: points.map(() => mean),
          lineStyle: { color: '#ff4d4f', type: 'dashed', width: 1.5 },
          itemStyle: { color: '#ff4d4f' },
          tooltip: { valueFormatter: (value: number | null) => formatPercent(value) },
        }]),
      ],
    };
  }, [chartTokens, result]);

  const indicatorIcTitle = useMemo(() => {
    const horizons = result?.indicator_ic.forward_horizons || [];
    const horizonText = horizons.length ? ` · 未来${horizons.join('/')}日` : '';
    return `指标 IC（日频${horizonText}）`;
  }, [result]);

  const columns: TableColumnsType<TimingSummaryRow> = [
    ...(!aggregatesMetric ? [{
      title: '指标',
      dataIndex: 'metric_label',
      width: 150,
      fixed: 'left',
      sorter: (a, b) => compareText(a.metric_label, b.metric_label),
      filters: labelFilters(tableRows, 'metric_label'),
      filterSearch: true,
      onFilter: (value, row) => row.metric_label === String(value),
    } satisfies NonNullable<TableColumnsType<TimingSummaryRow>[number]>] : []),
    ...(!aggregatesHorizon ? [{
      title: '截面周期',
      dataIndex: 'horizon',
      width: 92,
      render: (value: number | null) => (value === null ? '原始周期' : `${value}日`),
      sorter: (a, b) => compareNullableNumber(a.horizon, b.horizon),
    } satisfies NonNullable<TableColumnsType<TimingSummaryRow>[number]>] : []),
    {
      title: '判断',
      dataIndex: 'classification_label',
      width: 100,
      fixed: aggregatesMetric ? 'left' : undefined,
      sorter: (a, b) => compareText(a.classification_label, b.classification_label),
      filters: labelFilters(tableRows, 'classification_label'),
      filterSearch: true,
      onFilter: (value, row) => row.classification_label === String(value),
      render: (value: string, row) => (
        <Tag color={CLASSIFICATION_COLORS[row.classification]}>{value}</Tag>
      ),
    },
    ...(aggregateDimensions.length ? [{
      title: '子组合',
      dataIndex: 'child_study_count',
      width: 82,
      sorter: (a, b) => a.child_study_count - b.child_study_count,
    } satisfies NonNullable<TableColumnsType<TimingSummaryRow>[number]>] : []),
    { title: '可比期', dataIndex: 'comparable_periods', width: 82, sorter: (a, b) => a.comparable_periods - b.comparable_periods },
    ...signalLabels.map((signal) => ({
      title: `${signal}档终值`,
      dataIndex: `bucket_${signal}_final_nav`,
      width: 92,
      render: (value: number | null) => formatNumber(value),
      sorter: (a: TimingSummaryRow, b: TimingSummaryRow) => compareNullableNumber(
        a[`bucket_${signal}_final_nav`],
        b[`bucket_${signal}_final_nav`],
      ),
    })),
    {
      title: `${highestSignal}档-${lowestSignal}档`,
      dataIndex: 'extreme_nav_spread',
      width: 96,
      render: (value: number | null) => formatNumber(value),
      sorter: (a, b) => compareNullableNumber(a.extreme_nav_spread, b.extreme_nav_spread),
    },
    {
      title: '完全递增占比',
      dataIndex: 'exact_increasing_rate',
      width: 116,
      render: (value: number | null) => formatPercent(value),
      sorter: (a, b) => compareNullableNumber(a.exact_increasing_rate, b.exact_increasing_rate),
    },
    {
      title: '终值 Spearman',
      dataIndex: 'terminal_monotonicity_spearman',
      width: 120,
      render: (value: number | null) => formatNumber(value, 2),
      sorter: (a, b) => compareNullableNumber(
        a.terminal_monotonicity_spearman,
        b.terminal_monotonicity_spearman,
      ),
    },
  ];

  if (overviewQuery.isLoading || customOverviewQuery.isLoading) {
    return <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center' }}><Spin /></div>;
  }
  if (overviewQuery.error || customOverviewQuery.error || !overview) {
    return <div style={{ padding: 16 }}><Alert type="error" showIcon title="动量研究结果加载失败" description={String(overviewQuery.error || customOverviewQuery.error || '本轮暂无研究产物')} /></div>;
  }

  return (
    <div style={{ flex: 1, overflow: 'auto', padding: 16, minHeight: 0 }}>
      <div style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', gap: 12, marginBottom: 12 }}>
        <div>
          <Title level={5} style={{ margin: 0 }}>{pageTitle}</Title>
          <Text type="secondary">
            {overview.round} · {overview.date_start} 至 {overview.date_end} · {overview.summary.study_count}/{overview.summary.expected_studies} 组
          </Text>
        </div>
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', justifyContent: 'flex-end' }}>
          <Tag color="green">稳定动量 {overview.summary.classification_counts.stable_momentum || 0}</Tag>
          <Tag color="volcano">稳定反转 {overview.summary.classification_counts.stable_reversal || 0}</Tag>
          <Tag>不稳定 {overview.summary.classification_counts.unstable || 0}</Tag>
        </div>
      </div>

      <Alert
        type="info"
        showIcon
        title="研究口径"
        description={`每个因子指标按自身过去一年分位分成 0~${highestSignal} 共 ${bucketCount} 档，每档 ${bucketWidth}%。个性化聚合对纳入的细分研究组合等权，在共同有效区间起点归一为 1、按交易日以前值对齐后平均，并重新计算单调性；本页仅用于诊断。`}
        style={{ marginBottom: 12 }}
      />

      <Card size="small" styles={{ body: { padding: 12 } }} style={panelStyle({ marginBottom: 12 })}>
        <div style={{ display: 'grid', gridTemplateColumns: 'minmax(280px, 1fr) minmax(360px, 2fr)', gap: 12 }}>
          <div>
            <Text type="secondary" style={{ display: 'block', marginBottom: 6 }}>聚合维度</Text>
            <Select<TimingDimension[]>
              mode="multiple"
              allowClear
              size="small"
              value={aggregateDimensions}
              style={{ width: '100%' }}
              maxTagCount="responsive"
              placeholder="不聚合，展示细分结果"
              options={TIMING_DIMENSION_OPTIONS}
              onChange={(values) => setAggregateDimensions(values)}
            />
          </div>
          <div>
            <Text type="secondary" style={{ display: 'block', marginBottom: 6 }}>剔除项目</Text>
            <Select<string[]>
              mode="multiple"
              allowClear
              size="small"
              value={exclusions}
              style={{ width: '100%' }}
              maxTagCount="responsive"
              showSearch={{ optionFilterProp: 'label' }}
              placeholder="选择不参与聚合且不展示的域、调仓、指标或周期"
              options={exclusionOptions}
              onChange={(values) => setExclusions(values)}
            />
          </div>
        </div>
        <div style={{ borderTop: '1px solid var(--line)', margin: '12px 0' }} />
        <div style={{ display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap' }}>
          {!aggregatesDomain && (
            <Segmented
              size="small"
              value={activeDomain}
              options={domainOptions.map((item) => ({ value: item.code, label: item.label }))}
              onChange={(value) => setDomain(String(value))}
            />
          )}
          {!aggregatesFrequency && (
            <Segmented
              size="small"
              value={activeFrequency}
              options={frequencyOptions.map((item) => ({ value: item.code, label: item.label }))}
              onChange={(value) => setFrequency(String(value))}
            />
          )}
          {!aggregatesMetric && (
            <Select
              size="small"
              showSearch={{ optionFilterProp: 'label' }}
              value={activeMetric}
              style={{ width: 210 }}
              options={metricOptions.map((item) => ({ value: item.code, label: item.label }))}
              onChange={(value) => {
                setMetric(value);
                const next = tableRows.find((row) => row.metric === value);
                setHorizon(next?.horizon ?? null);
              }}
            />
          )}
          {!aggregatesHorizon && (
            <Select<string>
              size="small"
              value={activeHorizonCode}
              style={{ width: 120 }}
              options={horizonOptions}
              onChange={(value) => setHorizon(value === 'raw' ? null : Number(value))}
            />
          )}
          {aggregateDimensions.length === TIMING_DIMENSION_OPTIONS.length && (
            <Tag color="blue">全部维度已聚合</Tag>
          )}
          {exclusions.length > 0 && <Tag color="gold">已剔除 {exclusions.length} 项</Tag>}
          {aggregateDimensions.length > 0 && (
            <Tag color="blue">当前配置保留 {overview.summary.source_study_count || 0} 个细分组合</Tag>
          )}
        </div>
      </Card>

      {resultQuery.isLoading ? (
        <div style={{ minHeight: 420, display: 'flex', alignItems: 'center', justifyContent: 'center' }}><Spin /></div>
      ) : resultQuery.error || !result ? (
        <Empty description={String(resultQuery.error || '该组合暂无结果')} />
      ) : (
        <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 3fr) minmax(360px, 2fr)', gap: 12, marginBottom: 12 }}>
          <Card title={`${bucketCount}档择时累计净值`} size="small" styles={{ body: { padding: '8px 12px 4px' } }} style={panelStyle()}>
            <ReactECharts option={navOption} style={{ height: 390 }} notMerge lazyUpdate />
          </Card>
          <Card title={indicatorIcTitle} size="small" styles={{ body: { padding: '8px 12px 4px' } }} style={panelStyle()}>
            <ReactECharts option={indicatorIcOption} style={{ height: 390 }} notMerge lazyUpdate />
          </Card>
        </div>
      )}

      <Card title={`${tableContext} · ${tableRows.length} 组结果（点击行联动上方图表）`} size="small" styles={{ body: { padding: 0 } }} style={panelStyle()}>
        <Table<TimingSummaryRow>
          size="small"
          virtual
          rowKey="study_id"
          columns={columns}
          dataSource={tableRows}
          pagination={false}
          scroll={{ x: Math.max(1250, 720 + signalLabels.length * 92), y: 560 }}
          showSorterTooltip={{ target: 'sorter-icon' }}
          onRow={(row) => ({
            onClick: () => {
              if (!aggregatesMetric && row.metric) setMetric(row.metric);
              if (!aggregatesHorizon) setHorizon(row.horizon);
            },
            style: { cursor: 'pointer' },
          })}
        />
      </Card>
    </div>
  );
};

export default AiFactorMomentumTimingResearch;
