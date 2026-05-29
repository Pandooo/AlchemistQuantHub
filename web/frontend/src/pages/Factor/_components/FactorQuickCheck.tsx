import React, { useMemo, useState } from 'react';
import { Alert, Button, DatePicker, Empty, Select, Space, Spin, Typography } from 'antd';
import dayjs from 'dayjs';
import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '../../../api/client';
import { ChartRenderer } from '../../../components/chart/ChartRenderer';

const { Text } = Typography;

interface Props {
  factor: { code: string; name: string; style: string };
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
  rebalance_period: number;
  groups: number;
  available_rebalance_periods: number[];
  available_groups: number[];
  date_range: { start: string | null; end: string | null };
  warnings: string[];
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

const REBALANCE_PERIOD_OPTIONS = [5, 10, 20, 60].map((v) => ({ value: v, label: `${v}d` }));
const GROUP_OPTIONS = [20, 10].map((v) => ({ value: v, label: `${v}组` }));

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

const FactorQuickCheck: React.FC<Props> = ({ factor }) => {
  const [draftRebalancePeriod, setDraftRebalancePeriod] = useState(10);
  const [draftGroups, setDraftGroups] = useState(20);
  const [draftRange, setDraftRange] = useState<[string, string]>(['', '']);
  const [applied, setApplied] = useState({
    rebalancePeriod: 10,
    groups: 20,
    start: '',
    end: '',
    tick: 0,
  });

  const query = useMemo(() => {
    const p = new URLSearchParams();
    p.set('rebalance_period', String(applied.rebalancePeriod));
    p.set('groups', String(applied.groups));
    if (applied.start) p.set('start', applied.start);
    if (applied.end) p.set('end', applied.end);
    return p.toString();
  }, [applied]);

  const { data, isLoading, isFetching, error } = useQuery({
    queryKey: ['factor-backtest-report', factor.name, applied],
    queryFn: () => apiFetch<BacktestReport>(`/factor/detail/${factor.name}/backtest-report?${query}`),
    enabled: !!factor.name,
  });

  const applyFilters = () => {
    setApplied({
      rebalancePeriod: draftRebalancePeriod,
      groups: draftGroups,
      start: draftRange[0],
      end: draftRange[1],
      tick: Date.now(),
    });
  };

  if (isLoading) {
    return <div style={{ display: 'flex', justifyContent: 'center', paddingTop: 80 }}><Spin /></div>;
  }

  if (error) {
    const msg = error instanceof Error ? error.message : String(error);
    return <Alert type="warning" showIcon message="暂无标准回测报告" description={msg} style={{ margin: 16 }} />;
  }

  const report = data;
  if (!report) return <Empty description="暂无报告" style={{ marginTop: 80 }} />;

  const rangeValue: [dayjs.Dayjs | null, dayjs.Dayjs | null] = [
    draftRange[0] ? dayjs(draftRange[0]) : null,
    draftRange[1] ? dayjs(draftRange[1]) : null,
  ];

  const longSeries = report.charts.long_excess_drawdown.series;
  const groupSeries = report.charts.group_nav.series;
  const groupBar = report.charts.group_bar.data;
  const icSeries = report.charts.ic.series;
  const coverageSeries = report.charts.coverage.series;
  const coverageTitle = report.coverage_meta?.diagnostic
    ? `因子覆盖度（${report.coverage_meta.target_universe || '目标 universe'} / 全市场）`
    : '因子覆盖度';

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
        <div style={{ display: 'flex', flexDirection: 'column', marginRight: 8 }}>
          <Text strong>{report.factor_name || report.factor_code}</Text>
          <Text type="secondary" style={{ fontSize: 11 }}>
            {report.round} · {report.result_path}
          </Text>
        </div>
        <Space size={8} wrap>
          <Select
            size="small"
            value={draftRebalancePeriod}
            options={REBALANCE_PERIOD_OPTIONS}
            style={{ width: 92 }}
            onChange={setDraftRebalancePeriod}
          />
          <Select
            size="small"
            value={draftGroups}
            options={GROUP_OPTIONS}
            style={{ width: 92 }}
            onChange={setDraftGroups}
          />
          <DatePicker.RangePicker
            size="small"
            allowEmpty={[true, true]}
            value={rangeValue}
            placeholder={[report.date_range.start || '开始', report.date_range.end || '结束']}
            onChange={(_, dates) => setDraftRange([dates[0], dates[1]])}
          />
          <Button type="primary" size="small" onClick={applyFilters} loading={isFetching}>
            确认
          </Button>
        </Space>
        <Text type="secondary" style={{ marginLeft: 'auto', fontSize: 11 }}>
          当前区间 {report.date_range.start || '-'} 至 {report.date_range.end || '-'}
        </Text>
      </div>

      {report.warnings.length > 0 && (
        <Alert
          type="warning"
          showIcon
          message={report.warnings.join('；')}
          style={{ margin: '10px 16px 0', flexShrink: 0 }}
        />
      )}

      <div style={{ flex: 1, overflow: 'auto', padding: 16, minHeight: 0 }}>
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
      </div>
    </div>
  );
};

export default FactorQuickCheck;
