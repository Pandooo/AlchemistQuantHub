import React, { useCallback, useMemo, useState } from 'react';
import { Alert, Button, DatePicker, Empty, Select, Spin, Statistic, Table, Typography } from 'antd';
import { ThunderboltOutlined } from '@ant-design/icons';
import type { TableColumnsType } from 'antd';
import dayjs from 'dayjs';
import type { Dayjs } from 'dayjs';
import { useSearchParams } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from '../../../api/client';
import { ChartRenderer } from '../../../components/chart/ChartRenderer';

const { RangePicker } = DatePicker;
const { Text } = Typography;

interface Props {
  factor: { code: string; name: string; style: string };
  focus?: 'backtest' | 'labels';
}

interface ChartSeries {
  name: string;
  data: [number, number][];
  yAxis?: number;
  type?: string;
}

interface GroupBarItem {
  name: string;
  value: number | null;
}

interface BacktestReport {
  factor_code: string;
  factor_name: string;
  round: string;
  result_path: string;
  analysis_name: string;
  pool: string;
  preprocess_mode: string;
  long_method: string;
  label_horizon: string;
  rebalance_mode: string;
  rebalance_period: number;
  groups: number;
  available_rebalance_modes: string[];
  available_rebalance_periods: number[];
  available_groups: number[];
  available_pools: string[];
  available_preprocess_modes: string[];
  available_long_methods: string[];
  available_label_horizons: string[];
  date_range: { start: string | null; end: string | null };
  warnings: string[];
  computed_on_demand?: boolean;
  summary: Record<string, number | string | null>;
  period_labels: Record<string, number | string | null>[];
  coverage_meta?: {
    target_universe: string | null;
    target_universe_matrix: string | null;
    source_factor_codes: string[];
    inferred_from: string;
    primary: string;
    diagnostic: string | null;
  };
  charts: {
    long_excess_drawdown: { series: ChartSeries[] };
    group_nav: { series: ChartSeries[] };
    group_bar: { data: GroupBarItem[] };
    ic: { series: ChartSeries[] };
    coverage: { series: ChartSeries[] };
    start_offset_long_nav: { series: ChartSeries[] };
  };
}

// 与后端按需计算支持集对齐 (quant_core.factor.analysis_build.UNIVERSE_SPECS):
// 选中未缓存的组合时后端实时回测并缓存
const DEFAULT_POOLS = ['all_market', 'csi800', 'hs300', 'csi500', 'csi1000'];
const REBALANCE_MODE_OPTIONS = [
  { value: 'month_end', label: '月末调仓' },
  { value: 'fixed_interval', label: '固定间隔' },
];
const REBALANCE_PERIOD_OPTIONS = [5, 10, 20, 60];
const DEFAULT_GROUPS = [20, 10, 5];
const DEFAULT_LONG_METHODS = ['group_top', 'top30', 'top50', 'top100'];
const DEFAULT_MODES = ['raw', 'neutralized'];
const POOL_LABELS: Record<string, string> = {
  all_market: '全A',
  csi2000: '中证2000',
  csi1000: '中证1000',
  csi800: '中证800',
  csi500: '中证500',
  hs300: '沪深300',
  sse50: '上证50',
  a500: 'A500',
  '000016_xshg': '上证50',
  '000300_xshg': '沪深300',
  '000510_xshg': '中证A500',
  '000852_xshg': '中证1000',
  '000905_xshg': '中证500',
  '000906_xshg': '中证800',
  '000985_xshg': '中证全指',
  '932000_indx': '中证2000',
};
const LONG_LABELS: Record<string, string> = {
  group_top: '分组多头',
  top30: 'Top30',
  top50: 'Top50',
  top100: 'Top100',
};
const MODE_LABELS: Record<string, string> = {
  raw: '原始',
  neutralized: '中性化',
};
const HORIZON_LABELS: Record<string, string> = {
  '1w': '1周',
  '1m': '1月',
  '1q': '1季',
  half_year: '半年',
  '1y': '1年',
  ytd: 'YTD',
  '3y': '3年',
};

// Highcharts 12 不支持 '{value:.0%}' 百分比 format spec (输出字面量 '.0%'), 统一用 formatter。
// 收益序列走 Highstock compare='percent': zoom / 切换区间时以可见区间起点重新归一对比,
// 此时轴值与 point.change 已是百分数 (5 = 5%), 与小数比率口径 (pct*) 区分开。
const VIZ_PCT_HELPERS = `
const pct = (v, d) => (v == null || !isFinite(v) ? '-' : (v * 100).toFixed(d) + '%');
const pctAxis = (d) => function () { return pct(this.value, d); };
const pctPoint = (d) => function () {
  return '<span style="color:' + this.color + '">\\u25CF</span> ' + this.series.name +
    ': <b>' + pct(this.y, d) + '</b><br/>';
};
const cmpAxis = function () {
  const v = Number(this.value);
  return (v > 0 ? '+' : '') + v.toFixed(0) + '%';
};
const cmpPoint = (d) => function () {
  const v = this.change;
  return '<span style="color:' + this.color + '">\\u25CF</span> ' + this.series.name +
    ': <b>' + (v == null || !isFinite(v) ? '-' : (v > 0 ? '+' : '') + v.toFixed(d) + '%') + '</b><br/>';
};
`;

const VIZ_LONG = `
${VIZ_PCT_HELPERS}
return {
  chart: { type: 'line' },
  yAxis: [
    { title: { text: '累计收益' }, opposite: false, labels: { formatter: cmpAxis } },
    { title: { text: '回撤' }, opposite: true, labels: { formatter: pctAxis(0) } }
  ],
  plotOptions: { area: { fillOpacity: 0.18, lineWidth: 1 } },
  series: (result.series || []).map((s) => (
    (s.yAxis || 0) === 0
      // 净值序列: compare 模式下随可见区间起点重新归一 (数据保持净值原值)
      ? { ...s, type: s.type || 'line', yAxis: 0, compare: 'percent', compareStart: true,
          tooltip: { pointFormatter: cmpPoint(2) } }
      // 回撤序列 (yAxis 1) 是全区间口径的比率, 不参与 compare
      : { ...s, type: s.type || 'line', yAxis: 1, tooltip: { pointFormatter: pctPoint(2) } }
  ))
};
`;

const VIZ_GROUP_NAV = `
${VIZ_PCT_HELPERS}
const parseGroupIndex = (name, fallback) => {
  const text = String(name || '');
  const match = text.match(/(?:^|[^0-9])g(?:roup)?\\s*0*(\\d+)/i) || text.match(/0*(\\d+)$/);
  return match ? Number(match[1]) : fallback + 1;
};
const lerp = (a, b, t) => Math.round(a + (b - a) * t);
const groupColor = (index, total) => {
  const t = total <= 1 ? 0 : (index - 1) / (total - 1);
  const start = [37, 99, 235];
  const end = [220, 38, 38];
  return 'rgb(' + lerp(start[0], end[0], t) + ',' + lerp(start[1], end[1], t) + ',' + lerp(start[2], end[2], t) + ')';
};
// 净值序列走 compare='percent': zoom 时各组从可见区间起点重新归一对比
const seriesRaw = result.series || [];
const groupTotal = Math.max(
  seriesRaw.length,
  ...seriesRaw.map((s, i) => parseGroupIndex(s.name, i)).filter(Number.isFinite)
);
return {
  chart: { type: 'line' },
  yAxis: { title: { text: '累计收益' }, labels: { formatter: cmpAxis } },
  legend: { enabled: true },
  series: seriesRaw.map((s, i) => {
    const groupIndex = parseGroupIndex(s.name, i);
    const middleGroup = groupIndex > 1 && groupIndex < groupTotal;
    return {
      ...s,
      compare: 'percent',
      compareStart: true,
      color: groupColor(groupIndex, groupTotal),
      dashStyle: middleGroup ? 'ShortDash' : 'Solid',
      lineWidth: middleGroup ? 1.4 : 2.2,
      opacity: middleGroup ? 0.5 : 1,
      states: { hover: { lineWidthPlus: 1.4 } },
      tooltip: { pointFormatter: cmpPoint(2) }
    };
  })
};
`;

const VIZ_GROUP_BAR = `
${VIZ_PCT_HELPERS}
const parseGroupIndex = (name, fallback) => {
  const text = String(name || '');
  const match = text.match(/(?:^|[^0-9])g(?:roup)?\\s*0*(\\d+)/i) || text.match(/0*(\\d+)$/);
  return match ? Number(match[1]) : fallback + 1;
};
const lerp = (a, b, t) => Math.round(a + (b - a) * t);
const groupColor = (index, total) => {
  const t = total <= 1 ? 0 : (index - 1) / (total - 1);
  const start = [37, 99, 235];
  const end = [220, 38, 38];
  return 'rgb(' + lerp(start[0], end[0], t) + ',' + lerp(start[1], end[1], t) + ',' + lerp(start[2], end[2], t) + ')';
};
const rows = result.data || [];
const groupTotal = Math.max(
  rows.length,
  ...rows.map((d, i) => parseGroupIndex(d.name, i)).filter(Number.isFinite)
);
const data = rows.map((d, i) => {
  const groupIndex = parseGroupIndex(d.name, i);
  return { name: d.name, y: d.value, color: groupColor(groupIndex, groupTotal) };
});
return {
  chart: { type: 'column' },
  xAxis: { type: 'category', labels: { rotation: -45 } },
  yAxis: { title: { text: '区间累计收益' }, labels: { formatter: pctAxis(1) } },
  tooltip: { pointFormatter: pctPoint(2) },
  series: [{ name: '分组累计收益', data }]
};
`;

const VIZ_IC = `
return {
  chart: { type: 'line' },
  yAxis: [
    { title: { text: 'IC' }, opposite: false },
    { title: { text: '累计IC' }, opposite: true }
  ],
  tooltip: { valueDecimals: 4 },
  series: (result.series || []).map((s) => ({ ...s, yAxis: s.yAxis || 0 }))
};
`;

const VIZ_COVERAGE = `
${VIZ_PCT_HELPERS}
return {
  chart: { type: 'line' },
  yAxis: { title: { text: '覆盖率' }, labels: { formatter: pctAxis(0) }, min: 0, max: 1 },
  series: (result.series || []).map((s) => ({ ...s, tooltip: { pointFormatter: pctPoint(1) } }))
};
`;

const VIZ_OFFSET = `
${VIZ_PCT_HELPERS}
return {
  chart: { type: 'line' },
  yAxis: { title: { text: '累计收益' }, labels: { formatter: cmpAxis } },
  legend: { enabled: true },
  series: (result.series || []).map((s) => ({
    ...s,
    compare: 'percent',
    compareStart: true,
    tooltip: { pointFormatter: cmpPoint(2) }
  }))
};
`;

function chartResult(payload: Record<string, unknown>): Record<string, unknown> {
  return payload;
}

function poolLabel(value: string): string {
  return POOL_LABELS[value] || value;
}

function longLabel(value: string): string {
  return LONG_LABELS[value] || value;
}

function modeLabel(value: string): string {
  return MODE_LABELS[value] || value;
}

function horizonLabel(value: string): string {
  return HORIZON_LABELS[value] || value;
}

const FilterField: React.FC<{ label: string; children: React.ReactNode; width?: number }> = ({ label, children, width }) => (
  <label style={{ display: 'flex', flexDirection: 'column', gap: 4, width }}>
    <Text type="secondary" style={{ fontSize: 11 }}>{label}</Text>
    {children}
  </label>
);

const ChartBox: React.FC<{
  title: string;
  height?: number;
  /** CSS aspect-ratio (如 '16 / 9'), 设置后高度随容器宽度自适应, height 退化为 minHeight */
  aspect?: string;
  vizCode: string;
  result: Record<string, unknown>;
  empty?: boolean;
  renderType?: 'highstock' | 'highcharts';
}> = ({ title, height = 320, aspect, vizCode, result, empty, renderType = 'highstock' }) => (
  <div style={{
    border: '1px solid var(--line)',
    borderRadius: 6,
    overflow: 'hidden',
    background: 'var(--bg-panel)',
  }}>
    <div style={{
      height: 34,
      padding: '0 12px',
      display: 'flex',
      alignItems: 'center',
      borderBottom: '1px solid var(--line)',
      fontSize: 12,
      fontWeight: 600,
    }}>
      {title}
    </div>
    <div style={aspect ? { aspectRatio: aspect, minHeight: height } : { height }}>
      {empty ? (
        <div style={{ height: '100%', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
          <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="无可用产物" />
        </div>
      ) : (
        <ChartRenderer vizCode={vizCode} renderType={renderType} result={result} readonly />
      )}
    </div>
  </div>
);

const FactorQuickCheck: React.FC<Props> = ({ factor, focus = 'backtest' }) => {
  const [searchParams, setSearchParams] = useSearchParams();
  const queryClient = useQueryClient();
  const [forceToken, setForceToken] = useState<number | null>(null);

  const selectedPool = searchParams.get('pool') || 'all_market';
  const selectedMode = searchParams.get('mode') || 'raw';
  const selectedRebalanceMode = searchParams.get('rebalance_mode') || 'month_end';
  const selectedPeriod = Number(searchParams.get('period') || 20);
  const selectedLong = searchParams.get('long') || 'group_top';
  const selectedHorizon = 'all';
  const selectedGroups = Number(searchParams.get('groups') || 20);
  const selectedStart = searchParams.get('start') || dayjs().subtract(5, 'year').format('YYYY-MM-DD');
  const selectedEnd = searchParams.get('end') || dayjs().format('YYYY-MM-DD');

  const patchParams = (patch: Record<string, string | number | null>) => {
    const next = new URLSearchParams(searchParams);
    for (const [key, value] of Object.entries(patch)) {
      if (value === null || value === '') {
        next.delete(key);
      } else {
        next.set(key, String(value));
      }
    }
    setSearchParams(next, { replace: false });
  };

  const query = useMemo(() => {
    const p = new URLSearchParams();
    p.set('rebalance_mode', selectedRebalanceMode);
    p.set('rebalance_period', String(selectedPeriod));
    p.set('groups', String(selectedGroups));
    p.set('pool', selectedPool);
    p.set('preprocess_mode', selectedMode);
    p.set('long_method', selectedLong);
    p.set('label_horizon', selectedHorizon);
    p.set('start', selectedStart);
    p.set('end', selectedEnd);
    if (forceToken) p.set('force', 'true');
    return p.toString();
  }, [selectedRebalanceMode, selectedPeriod, selectedGroups, selectedPool, selectedMode, selectedLong, selectedHorizon, selectedStart, selectedEnd, forceToken]);

  const { data, isLoading, isFetching, error } = useQuery({
    queryKey: ['factor-backtest-report', factor.name, query, forceToken],
    queryFn: async () => {
      const result = await apiFetch<BacktestReport>(`/factor/detail/${factor.name}/backtest-report?${query}`);
      if (forceToken) setForceToken(null);
      return result;
    },
    enabled: !!factor.name,
  });

  const handleForceCompute = useCallback(() => {
    setForceToken(Date.now());
  }, []);

  const rangeValue: [Dayjs, Dayjs] = [dayjs(selectedStart), dayjs(selectedEnd)];

  const optionSets = (report?: BacktestReport) => {
    const pools = report?.available_pools?.length ? report.available_pools : DEFAULT_POOLS;
    const modes = report?.available_preprocess_modes?.length ? report.available_preprocess_modes : DEFAULT_MODES;
    const periods = report?.available_rebalance_periods?.length ? report.available_rebalance_periods : REBALANCE_PERIOD_OPTIONS;
    const groups = Array.from(new Set([...DEFAULT_GROUPS, ...(report?.available_groups || [])])).sort((a, b) => b - a);
    const longs = report?.available_long_methods?.length ? report.available_long_methods : DEFAULT_LONG_METHODS;
    return {
      poolOptions: pools.map((value) => ({ value, label: poolLabel(value) })),
      modeOptions: modes.map((value) => ({ value, label: modeLabel(value) })),
      periodOptions: periods.map((value) => ({ value, label: `${value}D` })),
      groupOptions: groups.map((value) => ({ value, label: `${value}组` })),
      longOptions: longs.map((value) => ({ value, label: longLabel(value) })),
    };
  };

  const renderToolbar = (report?: BacktestReport) => {
    const { poolOptions, modeOptions, periodOptions, groupOptions, longOptions } = optionSets(report);
    return (
      <div style={{
        padding: '10px 16px',
        borderBottom: '1px solid var(--line)',
        background: 'var(--bg-panel)',
        display: 'flex',
        alignItems: 'center',
        gap: 12,
        flexWrap: 'wrap',
        flexShrink: 0,
      }}>
        <div style={{ display: 'flex', flexDirection: 'column', marginRight: 'auto', minWidth: 240 }}>
          <Text strong>{report?.factor_name || report?.factor_code || factor.name}</Text>
          <Text type="secondary" style={{ fontSize: 11 }}>
            {report
              ? `${poolLabel(report.pool)} · ${modeLabel(report.preprocess_mode)} · ${report.rebalance_mode === 'month_end' ? '月末' : report.rebalance_period + 'D'} · ${longLabel(report.long_method)} · ${report.result_path}`
              : `${poolLabel(selectedPool)} · ${modeLabel(selectedMode)} · ${selectedRebalanceMode === 'month_end' ? '月末' : selectedPeriod + 'D'} · ${longLabel(selectedLong)} · ${selectedGroups}组`}
          </Text>
        </div>
        <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'flex-end' }}>
          <FilterField label="起止时间" width={246}>
            <RangePicker
              size="small"
              allowClear={false}
              value={rangeValue}
              onChange={(value) => {
                if (value?.[0] && value[1]) {
                  patchParams({
                    start: value[0].format('YYYY-MM-DD'),
                    end: value[1].format('YYYY-MM-DD'),
                  });
                }
              }}
            />
          </FilterField>
          <FilterField label="Universe" width={128}>
            <Select
              size="small"
              value={report?.pool || selectedPool}
              options={poolOptions}
              onChange={(pool) => patchParams({ pool })}
            />
          </FilterField>
          <FilterField label="处理口径" width={104}>
            <Select
              size="small"
              value={report?.preprocess_mode || selectedMode}
              options={modeOptions}
              onChange={(mode) => patchParams({ mode })}
            />
          </FilterField>
          <FilterField label="调仓模式" width={108}>
            <Select
              size="small"
              value={report?.rebalance_mode || selectedRebalanceMode}
              options={REBALANCE_MODE_OPTIONS}
              onChange={(rebalance_mode) => patchParams({ rebalance_mode })}
            />
          </FilterField>
          {(report?.rebalance_mode || selectedRebalanceMode) === 'fixed_interval' && (
            <FilterField label="调仓周期" width={88}>
              <Select
                size="small"
                value={report?.rebalance_period || selectedPeriod}
                options={periodOptions}
                onChange={(period) => patchParams({ period })}
              />
            </FilterField>
          )}
          <FilterField label="分组" width={82}>
            <Select
              size="small"
              value={report?.groups || selectedGroups}
              options={groupOptions}
              onChange={(groups) => patchParams({ groups })}
            />
          </FilterField>
          <FilterField label="多头类型" width={120}>
            <Select
              size="small"
              value={report?.long_method || selectedLong}
              options={longOptions}
              onChange={(long) => patchParams({ long })}
            />
          </FilterField>
          <Button
            size="small"
            type="primary"
            icon={<ThunderboltOutlined />}
            loading={isFetching && !!forceToken}
            onClick={handleForceCompute}
            style={{ alignSelf: 'flex-end', marginBottom: 1 }}
          >
            计算
          </Button>
        </div>
      </div>
    );
  };

  if (isLoading) {
    return <div style={{ display: 'flex', justifyContent: 'center', paddingTop: 80 }}><Spin /></div>;
  }

  if (error) {
    const msg = error instanceof Error ? error.message : String(error);
    return (
      <div style={{ height: '100%', overflow: 'auto', background: 'var(--bg)' }}>
        {renderToolbar()}
        <Alert type="warning" showIcon title="回测报告加载失败" description={msg} style={{ margin: 16 }} />
      </div>
    );
  }

  const report = data;
  if (!report) return <Empty description="暂无报告" style={{ marginTop: 80 }} />;

  const longSeries = report.charts.long_excess_drawdown.series;
  const groupSeries = report.charts.group_nav.series;
  const groupBar = report.charts.group_bar.data;
  const icSeries = report.charts.ic.series;
  const coverageSeries = report.charts.coverage.series;
  const offsetSeries = report.charts.start_offset_long_nav?.series || [];
  const coverageTitle = report.coverage_meta?.diagnostic
    ? `因子覆盖度（${report.coverage_meta.target_universe || '目标 universe'} / 全市场）`
    : '因子覆盖度';
  const labelColumns: TableColumnsType<Record<string, number | string | null>> = [
    { title: '日期', dataIndex: 'date', width: 110, fixed: 'left' },
    { title: '窗口', dataIndex: 'horizon', width: 88, render: (value) => horizonLabel(String(value)) },
    { title: '累计收益', dataIndex: 'cumulative_return', width: 100, align: 'right', render: (v) => formatPct(v) },
    { title: '相对收益', dataIndex: 'relative_return', width: 100, align: 'right', render: (v) => formatPct(v) },
    { title: '年化收益', dataIndex: 'annualized_return', width: 100, align: 'right', render: (v) => formatPct(v) },
    { title: '相对年化', dataIndex: 'relative_annualized_return', width: 100, align: 'right', render: (v) => formatPct(v) },
    { title: '最大回撤', dataIndex: 'max_drawdown', width: 100, align: 'right', render: (v) => formatPct(v) },
    { title: '波动率', dataIndex: 'volatility', width: 92, align: 'right', render: (v) => formatPct(v) },
    { title: 'Sharpe', dataIndex: 'sharpe', width: 86, align: 'right', render: (v) => formatNum(v) },
    { title: 'Calmar', dataIndex: 'calmar', width: 86, align: 'right', render: (v) => formatNum(v) },
  ];
  const labelsOnly = focus === 'labels';

  return (
    <div style={{ height: '100%', overflow: 'auto', background: 'var(--bg)' }}>
      {renderToolbar(report)}

      <div style={{ padding: 16 }}>
        {isFetching && (
          <Alert
            type="info"
            showIcon
            title="正在加载所选参数集…未缓存的参数组合或超出已缓存范围的时间窗口会实时回测（首次约 10~60 秒），完成后自动缓存，后续切换秒开。"
            style={{ marginBottom: 16 }}
          />
        )}
        {report.warnings.length > 0 && (
          <Alert
            type="warning"
            showIcon
            title={report.warnings.join('；')}
            style={{ marginBottom: 16 }}
          />
        )}

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(110px, 1fr))', gap: 12, marginBottom: 16 }}>
          <MetricStat title="累计收益" value={report.summary.cumulative_return ?? report.summary.long_cumulative_return} percent />
          <MetricStat title="相对收益" value={report.summary.relative_return ?? report.summary.long_relative_return} percent />
          <MetricStat title="年化收益" value={report.summary.annualized_return ?? report.summary.long_annualized_return} percent />
          <MetricStat title="相对年化" value={report.summary.relative_annualized_return ?? report.summary.long_relative_annualized_return} percent />
          <MetricStat title="最大回撤" value={report.summary.max_drawdown} percent />
          <MetricStat title="波动率" value={report.summary.volatility} percent />
          <MetricStat title="Sharpe" value={report.summary.sharpe} />
          <MetricStat title="Calmar" value={report.summary.calmar} />
        </div>

        {!labelsOnly && (
          <>
            <div style={{ marginBottom: 16 }}>
              <ChartBox
                title="多头累计收益 / 相对基准收益 / 回撤"
                aspect="16 / 6"
                height={320}
                vizCode={VIZ_LONG}
                result={chartResult({ series: longSeries })}
                empty={longSeries.length === 0}
              />
            </div>

            <div style={{
              display: 'grid',
              gridTemplateColumns: 'minmax(0, 1fr) minmax(320px, 420px)',
              gap: 16,
              marginBottom: 16,
            }}>
              <ChartBox
                title={`${report.groups}组累计收益时序`}
                height={370}
                vizCode={VIZ_GROUP_NAV}
                result={chartResult({ series: groupSeries })}
                empty={groupSeries.length === 0}
              />
              <ChartBox
                title={`${report.groups}组区间累计收益`}
                height={370}
                vizCode={VIZ_GROUP_BAR}
                result={chartResult({ data: groupBar })}
                empty={groupBar.length === 0}
                renderType="highcharts"
              />
            </div>

            <div style={{ marginBottom: 16 }}>
              <ChartBox
                title={report.rebalance_mode === 'month_end' ? 'IC 主线 (月末)' : `IC 主线 (${report.rebalance_period}d)`}
                height={320}
                vizCode={VIZ_IC}
                result={chartResult({ series: icSeries })}
                empty={icSeries.length === 0}
              />
            </div>

            <ChartBox
              title={coverageTitle}
              height={300}
              vizCode={VIZ_COVERAGE}
              result={chartResult({ series: coverageSeries })}
              empty={coverageSeries.length === 0}
            />

            {report.rebalance_mode === 'fixed_interval' && offsetSeries.length > 0 && (
              <div style={{ marginTop: 16 }}>
                <ChartBox
                  title="交错入场多头净值对比"
                  aspect="16 / 6"
                  height={320}
                  vizCode={VIZ_OFFSET}
                  result={chartResult({ series: offsetSeries })}
                  empty={offsetSeries.length === 0}
                />
              </div>
            )}
          </>
        )}

        <div style={{
          marginTop: labelsOnly ? 0 : 16,
          border: '1px solid var(--line)',
          borderRadius: 6,
          background: 'var(--bg-panel)',
          overflow: 'hidden',
        }}>
          <div style={{ height: 34, padding: '0 12px', display: 'flex', alignItems: 'center', borderBottom: '1px solid var(--line)', fontSize: 12, fontWeight: 600 }}>
            每期标签快照
          </div>
          <Table
            rowKey={(row) => `${row.date}-${row.long_method}-${row.horizon}`}
            size="small"
            columns={labelColumns}
            dataSource={report.period_labels}
            pagination={{ pageSize: 8, showSizeChanger: false }}
            scroll={{ x: 980 }}
          />
        </div>
      </div>
    </div>
  );
};

function formatPct(value: unknown): string {
  const n = Number(value);
  return Number.isFinite(n) ? `${(n * 100).toFixed(2)}%` : '-';
}

function formatNum(value: unknown): string {
  const n = Number(value);
  return Number.isFinite(n) ? n.toFixed(3) : '-';
}

const MetricStat: React.FC<{ title: string; value: unknown; percent?: boolean }> = ({ title, value, percent }) => (
  <div style={{ border: '1px solid var(--line)', borderRadius: 6, background: 'var(--bg-panel)', padding: '10px 12px' }}>
    <Statistic
      title={title}
      value={percent ? formatPct(value) : formatNum(value)}
      styles={{ content: { fontSize: 18 } }}
    />
  </div>
);

export default FactorQuickCheck;
