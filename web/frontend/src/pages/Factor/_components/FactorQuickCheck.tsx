import React, { useMemo } from 'react';
import { Typography, Tag, Button, Select, DatePicker, Table } from 'antd';
import { PlayCircleOutlined } from '@ant-design/icons';
import Highcharts from 'highcharts';
import HighchartsReact from 'highcharts-react-official';
import { getChartTokens } from '../../../components/charts/chart-tokens';
import { useThemeStore } from '../../../stores/themeStore';

const { Text, Title } = Typography;

interface Props {
  factor: { code: string; name: string; style: string };
}

const DEMO_IC = {
  dates: ['2024-01', '2024-02', '2024-03', '2024-04', '2024-05', '2024-06',
    '2024-07', '2024-08', '2024-09', '2024-10', '2024-11', '2024-12',
    '2025-01', '2025-02', '2025-03', '2025-04', '2025-05', '2025-06'],
  values: [0.03, -0.01, 0.05, 0.02, 0.04, -0.02, 0.06, 0.03, 0.01, 0.05, 0.04, 0.02,
    0.07, 0.03, -0.01, 0.05, 0.04, 0.06],
  cumulative: [0.03, 0.02, 0.07, 0.09, 0.13, 0.11, 0.17, 0.20, 0.21, 0.26, 0.30, 0.32,
    0.39, 0.42, 0.41, 0.46, 0.50, 0.56],
};

const DEMO_GROUP_NAV = {
  dates: ['2024-01', '2024-04', '2024-07', '2024-10', '2025-01', '2025-04'],
  groups: [
    { name: 'Q1 (高)', data: [1.0, 1.05, 1.12, 1.08, 1.18, 1.25] },
    { name: 'Q2', data: [1.0, 1.03, 1.07, 1.05, 1.10, 1.14] },
    { name: 'Q3', data: [1.0, 1.01, 1.03, 1.02, 1.05, 1.07] },
    { name: 'Q4', data: [1.0, 0.99, 1.01, 0.98, 1.02, 1.03] },
    { name: 'Q5 (低)', data: [1.0, 0.97, 0.95, 0.93, 0.96, 0.94] },
    { name: '多空', data: [1.0, 1.08, 1.17, 1.15, 1.22, 1.31] },
  ],
};

const PERF_COLUMNS = [
  { title: '分组', dataIndex: 'group', key: 'group' },
  { title: '年化收益', dataIndex: 'annRet', key: 'annRet' },
  { title: '年化波动', dataIndex: 'annVol', key: 'annVol' },
  { title: 'IR', dataIndex: 'ir', key: 'ir' },
  { title: '最大回撤', dataIndex: 'maxDd', key: 'maxDd' },
];

const PERF_DATA = [
  { key: '1', group: 'Q1 (高)', annRet: '18.2%', annVol: '22.1%', ir: '0.82', maxDd: '-12.3%' },
  { key: '2', group: 'Q2', annRet: '10.5%', annVol: '20.8%', ir: '0.50', maxDd: '-15.1%' },
  { key: '3', group: 'Q3', annRet: '5.2%', annVol: '19.5%', ir: '0.27', maxDd: '-18.6%' },
  { key: '4', group: 'Q4', annRet: '2.1%', annVol: '21.3%', ir: '0.10', maxDd: '-20.2%' },
  { key: '5', group: 'Q5 (低)', annRet: '-4.8%', annVol: '23.7%', ir: '-0.20', maxDd: '-25.4%' },
  { key: '6', group: '多空', annRet: '23.0%', annVol: '14.2%', ir: '1.62', maxDd: '-8.7%' },
];

const FactorQuickCheck: React.FC<Props> = ({ factor }) => {
  const theme = useThemeStore((s) => s.theme);

  const icOptions = useMemo((): Highcharts.Options => {
    const t = getChartTokens();
    return {
      chart: { height: 260, backgroundColor: 'transparent', animation: false },
      credits: { enabled: false },
      title: { text: `${factor.code} 月度 IC`, style: { color: t.text, fontSize: '14px' } },
      xAxis: { categories: DEMO_IC.dates, labels: { style: { color: t.axis, fontSize: '10px' } }, lineColor: t.axisLine },
      yAxis: [
        { title: { text: 'IC', style: { color: t.axis } }, gridLineColor: t.splitLine, labels: { style: { color: t.axis } } },
        { title: { text: '累计 IC', style: { color: t.axis } }, opposite: true, gridLineColor: 'transparent', labels: { style: { color: t.axis } } },
      ],
      legend: { itemStyle: { color: t.text } },
      plotOptions: { series: { animation: false } },
      series: [
        {
          type: 'column', name: '月度 IC', data: DEMO_IC.values, yAxis: 0,
          color: t.bar, negativeColor: t.barNegative,
        },
        {
          type: 'line', name: '累计 IC', data: DEMO_IC.cumulative, yAxis: 1,
          color: t.accent, lineWidth: 2, marker: { enabled: false },
        },
      ],
    };
  }, [factor.code, theme]);

  const groupNavOptions = useMemo((): Highcharts.Options => {
    const t = getChartTokens();
    const palette = t.groupPalette;
    return {
      chart: { height: 280, backgroundColor: 'transparent', animation: false },
      credits: { enabled: false },
      title: { text: '5 组净值与多空净值', style: { color: t.text, fontSize: '14px' } },
      xAxis: { categories: DEMO_GROUP_NAV.dates, labels: { style: { color: t.axis, fontSize: '10px' } }, lineColor: t.axisLine },
      yAxis: { title: { text: '净值', style: { color: t.axis } }, gridLineColor: t.splitLine, labels: { style: { color: t.axis } } },
      legend: { itemStyle: { color: t.text, fontSize: '11px' } },
      plotOptions: { series: { animation: false } },
      series: DEMO_GROUP_NAV.groups.map((g, i) => ({
        type: 'line' as const,
        name: g.name,
        data: g.data,
        color: palette[i] || palette[0],
        lineWidth: g.name === '多空' ? 2.5 : 1.5,
        dashStyle: (g.name === '多空' ? 'Dash' : 'Solid') as Highcharts.DashStyleValue,
        marker: { enabled: false },
      })),
    };
  }, [theme]);

  return (
    <div style={{ overflow: 'auto', padding: '16px', height: '100%' }}>
      {/* 控制栏 */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 16, flexWrap: 'wrap' }}>
        <Select defaultValue="all_a" style={{ width: 140 }} size="small" options={[
          { value: 'all_a', label: '全 A 股' },
          { value: 'csi300', label: '沪深300' },
          { value: 'csi500', label: '中证500' },
          { value: 'csi1000', label: '中证1000' },
        ]} />
        <Select defaultValue="1m" style={{ width: 100 }} size="small" options={[
          { value: '1m', label: '月频' },
          { value: '1w', label: '周频' },
          { value: '1d', label: '日频' },
        ]} />
        <Text type="secondary" style={{ fontSize: 12 }}>2020-01 ~ 2025-06</Text>
        <Button type="primary" icon={<PlayCircleOutlined />} size="small" style={{ marginLeft: 'auto' }}>
          计算
        </Button>
      </div>

      {/* KPI 条 */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 12, marginBottom: 20 }}>
        {[
          { label: '状态', value: '通过', color: 'var(--success)' },
          { label: '覆盖率', value: '96.2%', color: 'var(--text)' },
          { label: '平均月 IC', value: '0.031', color: 'var(--text)' },
          { label: '年化 ICIR', value: '1.62', color: 'var(--success)' },
        ].map((kpi) => (
          <div
            key={kpi.label}
            style={{
              padding: '12px 16px',
              border: '1px solid var(--line)',
              borderRadius: 8,
              background: 'var(--bg-panel)',
            }}
          >
            <Text type="secondary" style={{ fontSize: 12 }}>{kpi.label}</Text>
            <div style={{ fontSize: 22, fontWeight: 700, color: kpi.color }}>{kpi.value}</div>
          </div>
        ))}
      </div>

      {/* IC 图表 */}
      <div style={{ marginBottom: 20 }}>
        <HighchartsReact highcharts={Highcharts} options={icOptions} immutable />
      </div>

      {/* 分组净值 */}
      <div style={{ marginBottom: 20 }}>
        <HighchartsReact highcharts={Highcharts} options={groupNavOptions} immutable />
      </div>

      {/* 分组业绩表 */}
      <div style={{ marginBottom: 20 }}>
        <Title level={5} style={{ color: 'var(--text)', fontSize: 14, marginBottom: 8 }}>5 组分层业绩</Title>
        <Table columns={PERF_COLUMNS} dataSource={PERF_DATA} pagination={false} size="small" />
      </div>
    </div>
  );
};

export default FactorQuickCheck;
