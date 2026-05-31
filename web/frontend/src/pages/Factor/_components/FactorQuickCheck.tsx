import React, { useMemo } from 'react';
import { Alert, DatePicker, Empty, Select, Spin, Statistic, Table, Typography } from 'antd';
import type { TableColumnsType } from 'antd';
import dayjs from 'dayjs';
import type { Dayjs } from 'dayjs';
import { useSearchParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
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
  rebalance_period: number;
  groups: number;
  available_rebalance_periods: number[];
  available_groups: number[];
  available_pools: string[];
  available_preprocess_modes: string[];
  available_long_methods: string[];
  available_label_horizons: string[];
  date_range: { start: string | null; end: string | null };
  warnings: string[];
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
  };
}

const DEFAULT_POOLS = ['all_market', 'csi2000', 'csi1000', 'csi800', 'csi500', 'hs300', 'sse50', 'a500'];
const DEFAULT_REBALANCE_PERIODS = [5, 10, 20, 60];
const DEFAULT_LONG_METHODS = ['group_top', 'top50', 'top100'];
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

const VIZ_LONG = `
return {
  chart: { type: 'line' },
  yAxis: [
    { title: { text: '净值' }, opposite: false },
    { title: { text: '回撤' }, opposite: true, labels: { format: '{value:.0%}' } }
  ],
  tooltip: { valueDecimals: 4 },
  plotOptions: { area: { fillOpacity: 0.18, lineWidth: 1 } },
  series: (result.series || []).map((s) => ({
    ...s,
    type: s.type || 'line',
    yAxis: s.yAxis || 0,
    tooltip: { valueDecimals: s.yAxis === 1 ? 2 : 4, valueSuffix: s.yAxis === 1 ? '%' : '' }
  }))
};
`;

const VIZ_GROUP_NAV = `
return {
  chart: { type: 'line' },
  yAxis: { title: { text: '分组净值' } },
  tooltip: { valueDecimals: 4 },
  legend: { enabled: true },
  series: result.series || []
};
`;

const VIZ_GROUP_BAR = `
const data = (result.data || []).map((d) => [d.name, d.value]);
return {
  chart: { type: 'column' },
  xAxis: { type: 'category', labels: { rotation: -45 } },
  yAxis: { title: { text: '区间累计收益' }, labels: { format: '{value:.1%}' } },
  tooltip: { pointFormat: '<b>{point.y:.2%}</b>' },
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
return {
  chart: { type: 'line' },
  yAxis: { title: { text: '覆盖率' }, labels: { format: '{value:.0%}' }, min: 0, max: 1 },
  tooltip: { valueDecimals: 4 },
  series: result.series || []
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
  height: number;
  vizCode: string;
  result: Record<string, unknown>;
  empty?: boolean;
  renderType?: 'highstock' | 'highcharts';
}> = ({ title, height, vizCode, result, empty, renderType = 'highstock' }) => (
  <div style={{
    border: '1px solid var(--line)',
    borderRadius: 6,
    overflow: 'hidden',
    background: 'var(--bg-panel)',
    minHeight: height + 34,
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
    <div style={{ height }}>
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

  const selectedPool = searchParams.get('pool') || 'all_market';
  const selectedMode = searchParams.get('mode') || 'raw';
  const selectedPeriod = Number(searchParams.get('period') || 20);
  const selectedLong = searchParams.get('long') || 'group_top';
  const selectedHorizon = 'all';
  const selectedGroups = Number(searchParams.get('groups') || 20);
  const selectedStart = searchParams.get('start') || dayjs().subtract(1, 'year').format('YYYY-MM-DD');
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
    p.set('rebalance_period', String(selectedPeriod));
    p.set('groups', String(selectedGroups));
    p.set('pool', selectedPool);
    p.set('preprocess_mode', selectedMode);
    p.set('long_method', selectedLong);
    p.set('horizon', selectedHorizon);
    p.set('start', selectedStart);
    p.set('end', selectedEnd);
    return p.toString();
  }, [selectedPeriod, selectedGroups, selectedPool, selectedMode, selectedLong, selectedHorizon, selectedStart, selectedEnd]);

  const { data, isLoading, isFetching, error } = useQuery({
    queryKey: ['factor-backtest-report', factor.name, query],
    queryFn: () => apiFetch<BacktestReport>(`/factor/detail/${factor.name}/backtest-report?${query}`),
    enabled: !!factor.name,
  });

  if (isLoading) {
    return <div style={{ display: 'flex', justifyContent: 'center', paddingTop: 80 }}><Spin /></div>;
  }

  if (error) {
    const msg = error instanceof Error ? error.message : String(error);
    return <Alert type="warning" showIcon message="暂无标准回测报告" description={msg} style={{ margin: 16 }} />;
  }

  const report = data;
  if (!report) return <Empty description="暂无报告" style={{ marginTop: 80 }} />;

  const rangeValue: [Dayjs, Dayjs] = [dayjs(selectedStart), dayjs(selectedEnd)];

  const longSeries = report.charts.long_excess_drawdown.series;
  const groupSeries = report.charts.group_nav.series;
  const groupBar = report.charts.group_bar.data;
  const icSeries = report.charts.ic.series;
  const coverageSeries = report.charts.coverage.series;
  const coverageTitle = report.coverage_meta?.diagnostic
    ? `因子覆盖度（${report.coverage_meta.target_universe || '目标 universe'} / 全市场）`
    : '因子覆盖度';
  const poolOptions = (report.available_pools.length ? report.available_pools : DEFAULT_POOLS).map((value) => ({ value, label: poolLabel(value) }));
  const modeOptions = (report.available_preprocess_modes.length ? report.available_preprocess_modes : DEFAULT_MODES).map((value) => ({ value, label: modeLabel(value) }));
  const periodOptions = (report.available_rebalance_periods.length ? report.available_rebalance_periods : DEFAULT_REBALANCE_PERIODS).map((value) => ({ value, label: `${value}D` }));
  const longOptions = (report.available_long_methods.length ? report.available_long_methods : DEFAULT_LONG_METHODS).map((value) => ({ value, label: longLabel(value) }));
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
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column', overflow: 'hidden', background: 'var(--bg)' }}>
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
          <Text strong>{report.factor_name || report.factor_code}</Text>
          <Text type="secondary" style={{ fontSize: 11 }}>
            {poolLabel(report.pool)} · {modeLabel(report.preprocess_mode)} · {longLabel(report.long_method)} · {report.result_path}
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
              value={report.pool}
              options={poolOptions}
              onChange={(pool) => patchParams({ pool })}
            />
          </FilterField>
          <FilterField label="处理口径" width={104}>
            <Select
              size="small"
              value={report.preprocess_mode}
              options={modeOptions}
              onChange={(mode) => patchParams({ mode })}
            />
          </FilterField>
          <FilterField label="窗口期" width={88}>
            <Select
              size="small"
              value={report.rebalance_period}
              options={periodOptions}
              onChange={(period) => patchParams({ period })}
            />
          </FilterField>
          <FilterField label="多头类型" width={120}>
            <Select
              size="small"
              value={report.long_method}
              options={longOptions}
              onChange={(long) => patchParams({ long })}
            />
          </FilterField>
        </div>
        <Text type="secondary" style={{ marginLeft: 0, fontSize: 11 }}>
          当前区间 {report.date_range.start || '-'} 至 {report.date_range.end || '-'}
          {isFetching ? ' · 更新中' : ''}
        </Text>
      </div>

      <div style={{ flex: 1, overflow: 'auto', padding: 16, minHeight: 0 }}>
        {report.warnings.length > 0 && (
          <Alert
            type="warning"
            showIcon
            message={report.warnings.join('；')}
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
                title="多头绝对收益 / 相对基准收益 / 回撤"
                height={420}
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
                title={`${report.groups}组收益时序`}
                height={340}
                vizCode={VIZ_GROUP_NAV}
                result={chartResult({ series: groupSeries })}
                empty={groupSeries.length === 0}
              />
              <ChartBox
                title={`${report.groups}组区间累计收益`}
                height={340}
                vizCode={VIZ_GROUP_BAR}
                result={chartResult({ data: groupBar })}
                empty={groupBar.length === 0}
                renderType="highcharts"
              />
            </div>

            <div style={{ marginBottom: 16 }}>
              <ChartBox
                title={`IC 主线 (${report.rebalance_period}d)`}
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
      valueStyle={{ fontSize: 18 }}
    />
  </div>
);

export default FactorQuickCheck;
