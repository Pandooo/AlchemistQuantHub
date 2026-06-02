import React, { useEffect, useMemo, useState } from 'react';
import { Alert, Button, Empty, Space, Spin, Tag, Tooltip, Typography } from 'antd';
import { PauseCircleOutlined, PlayCircleOutlined, RedoOutlined } from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import ReactECharts from 'echarts-for-react';
import { apiFetch } from '../../../api/client';

const { Text } = Typography;

type DashboardParams = {
  pool: string;
  preprocessMode: string;
  rebalancePeriod: number;
  groups: number;
  longMethod: string;
  startDate: string;
  endDate: string;
};

type TrajectoryPoint = {
  date: string;
  x: number;
  y: number;
  large_cap_exposure?: number | null;
  small_cap_exposure?: number | null;
  growth_exposure?: number | null;
  value_exposure?: number | null;
};

type TrajectorySeries = {
  factor_code: string;
  factor_name: string;
  style: string;
  cumulative_return: number | null;
  points: TrajectoryPoint[];
};

type TrajectoryResp = {
  meta: {
    status: string;
    factor_count: number;
    date_range: { start?: string | null; end?: string | null };
    warnings: string[];
  };
  styles: { style: string; count: number }[];
  series: TrajectorySeries[];
};

type ChartDatum = {
  value: [number, number];
  date: string;
  factor_code: string;
  factor_name: string;
  style: string;
  cumulative_return: number | null;
  large_cap_exposure?: number | null;
  small_cap_exposure?: number | null;
  growth_exposure?: number | null;
  value_exposure?: number | null;
};

interface Props {
  params: DashboardParams;
  onOpenFactor: (factorCode: string, tab?: string) => void;
}

const STYLE_COLORS: Record<string, string> = {
  value: '#d46b08',
  growth: '#389e0d',
  profit: '#13a8a8',
  quality: '#722ed1',
  momentum: '#1677ff',
  liquidity: '#8c8c8c',
  other: '#595959',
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

function escapeHtml(value: string): string {
  return value
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#039;');
}

function styleColor(style: string): string {
  return STYLE_COLORS[String(style || '').toLowerCase()] || STYLE_COLORS.other;
}

function markerSize(value: number | null | undefined): number {
  const n = Math.min(Math.abs(finite(value) ?? 0), 0.8);
  return 8 + Math.sqrt(n) * 18;
}

function axisBound(values: number[]): number {
  const maxAbs = values.reduce((acc, value) => Math.max(acc, Math.abs(value)), 0);
  return Math.max(0.5, Math.ceil(maxAbs * 12) / 10);
}

function cssVar(name: string, fallback: string): string {
  if (typeof window === 'undefined') return fallback;
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;
}

function tooltipFormatter(param: unknown): string {
  const item = Array.isArray(param) ? param[0] : param;
  const data = (item as { data?: ChartDatum })?.data;
  if (!data) return '';
  return [
    `<strong>${escapeHtml(data.factor_name || data.factor_code)}</strong>`,
    `<span style="font-family: var(--font-mono)">${escapeHtml(data.factor_code)}</span> · ${escapeHtml(data.date)}`,
    `风格: ${escapeHtml(data.style || 'other')}`,
    `区间累计: ${pct(data.cumulative_return)}`,
    `市值暴露轴: ${num(data.value[0])} · 成长价值暴露轴: ${num(data.value[1])}`,
    `大盘 ${num(data.large_cap_exposure)} / 小盘 ${num(data.small_cap_exposure)}`,
    `成长 ${num(data.growth_exposure)} / 价值 ${num(data.value_exposure)}`,
  ].join('<br/>');
}

const FactorStyleTrajectoryChart: React.FC<Props> = ({ params, onOpenFactor }) => {
  const [isPlaying, setIsPlaying] = useState(false);
  const [playhead, setPlayhead] = useState<number | null>(null);
  const [hoveredFactor, setHoveredFactor] = useState<string | null>(null);

  const query = useMemo(() => new URLSearchParams({
    pool: params.pool,
    preprocess_mode: params.preprocessMode,
    rebalance_period: String(params.rebalancePeriod),
    groups: String(params.groups),
    long_method: params.longMethod,
    start: params.startDate,
    end: params.endDate,
    limit: '120',
  }).toString(), [params.endDate, params.groups, params.longMethod, params.pool, params.preprocessMode, params.rebalancePeriod, params.startDate]);

  const { data, isLoading, isFetching } = useQuery({
    queryKey: ['factor-style-trajectory', query],
    queryFn: () => apiFetch<TrajectoryResp>(`/factor/dashboard/style-trajectory?${query}`),
  });

  const maxPoints = useMemo(() => (
    data?.series.reduce((acc, item) => Math.max(acc, item.points.length), 0) ?? 0
  ), [data]);

  useEffect(() => {
    setIsPlaying(false);
    setPlayhead(null);
    setHoveredFactor(null);
  }, [query]);

  useEffect(() => {
    if (!isPlaying || maxPoints <= 0) return undefined;
    const timer = window.setInterval(() => {
      setPlayhead((prev) => Math.min((prev ?? 1) + 5, maxPoints));
    }, 90);
    return () => window.clearInterval(timer);
  }, [isPlaying, maxPoints]);

  useEffect(() => {
    if (isPlaying && playhead !== null && playhead >= maxPoints) {
      setIsPlaying(false);
    }
  }, [isPlaying, maxPoints, playhead]);

  const option = useMemo(() => {
    if (!data?.series.length) return null;
    const fullPoints = data.series.flatMap((item) => item.points);
    const xBound = axisBound(fullPoints.map((point) => point.x));
    const yBound = axisBound(fullPoints.map((point) => point.y));
    const axisLine = cssVar('--chart-axis-line', '#d9d9d9');
    const splitLine = cssVar('--chart-split-line', '#f0f0f0');
    const muted = cssVar('--muted', '#8c8c8c');
    const limit = playhead ?? maxPoints;
    const chartSeries = data.series.flatMap((item) => {
      const points = item.points.slice(0, limit);
      if (!points.length) return [];
      const color = styleColor(item.style);
      const isFocused = hoveredFactor === item.factor_code;
      const isDimmed = hoveredFactor !== null && !isFocused;
      const pointOpacity = isDimmed ? 0.07 : isFocused ? 1 : 0.92;
      const datum = (point: TrajectoryPoint): ChartDatum => ({
        value: [point.x, point.y],
        date: point.date,
        factor_code: item.factor_code,
        factor_name: item.factor_name,
        style: item.style,
        cumulative_return: item.cumulative_return,
        large_cap_exposure: point.large_cap_exposure,
        small_cap_exposure: point.small_cap_exposure,
        growth_exposure: point.growth_exposure,
        value_exposure: point.value_exposure,
      });
      const pointData = points.map(datum);
      const latestPoint = pointData[pointData.length - 1];
      return [
        {
          name: item.factor_code,
          type: 'scatter',
          data: [latestPoint],
          symbolSize: markerSize(item.cumulative_return) + (isFocused ? 8 : 0),
          itemStyle: {
            color,
            borderColor: (item.cumulative_return ?? 0) >= 0 ? '#ffffff' : '#262626',
            borderWidth: isFocused ? 3 : 1.5,
            shadowBlur: isFocused ? 16 : 0,
            shadowColor: color,
            opacity: pointOpacity,
          },
          emphasis: { scale: 1.35 },
          animationDuration: 650,
          animationEasing: 'cubicOut',
          z: isFocused ? 24 : isDimmed ? 2 : 8,
        },
      ];
    });

    return {
      backgroundColor: 'transparent',
      animation: true,
      grid: { left: 54, right: 28, top: 28, bottom: 46 },
      toolbox: {
        top: 2,
        right: 8,
        itemSize: 14,
        feature: {
          dataZoom: { yAxisIndex: 'none' },
          restore: {},
        },
      },
      dataZoom: [
        { type: 'inside', xAxisIndex: 0, filterMode: 'none', throttle: 50 },
        { type: 'inside', yAxisIndex: 0, filterMode: 'none', throttle: 50 },
      ],
      tooltip: {
        trigger: 'item',
        confine: true,
        formatter: tooltipFormatter,
      },
      xAxis: {
        type: 'value',
        min: -xBound,
        max: xBound,
        name: '小盘 ← 回归暴露 → 大盘',
        nameLocation: 'middle',
        nameGap: 30,
        axisLine: { lineStyle: { color: axisLine } },
        axisLabel: { color: muted },
        splitLine: { lineStyle: { color: splitLine } },
      },
      yAxis: {
        type: 'value',
        min: -yBound,
        max: yBound,
        name: '价值 ← 回归暴露 → 成长',
        nameLocation: 'middle',
        nameGap: 38,
        axisLine: { lineStyle: { color: axisLine } },
        axisLabel: { color: muted },
        splitLine: { lineStyle: { color: splitLine } },
      },
      series: [
        {
          type: 'scatter',
          data: [],
          silent: true,
          markArea: {
            silent: true,
            label: { color: 'rgba(60, 60, 60, 0.55)', fontSize: 11 },
            data: [
              [{ name: '小盘成长', xAxis: -xBound, yAxis: 0, itemStyle: { color: 'rgba(22, 119, 255, 0.08)' } }, { xAxis: 0, yAxis: yBound }],
              [{ name: '大盘成长', xAxis: 0, yAxis: 0, itemStyle: { color: 'rgba(82, 196, 26, 0.08)' } }, { xAxis: xBound, yAxis: yBound }],
              [{ name: '小盘价值', xAxis: -xBound, yAxis: -yBound, itemStyle: { color: 'rgba(250, 173, 20, 0.09)' } }, { xAxis: 0, yAxis: 0 }],
              [{ name: '大盘价值', xAxis: 0, yAxis: -yBound, itemStyle: { color: 'rgba(235, 47, 150, 0.07)' } }, { xAxis: xBound, yAxis: 0 }],
            ],
          },
          markLine: {
            silent: true,
            symbol: 'none',
            lineStyle: { color: 'rgba(120, 120, 120, 0.45)', type: 'dashed', width: 1 },
            data: [{ xAxis: 0 }, { yAxis: 0 }],
          },
        },
        ...chartSeries,
      ],
    };
  }, [data, hoveredFactor, maxPoints, playhead]);

  const onChartEvents = useMemo(() => ({
    mouseover: (event: { data?: ChartDatum }) => {
      if (event.data?.factor_code) setHoveredFactor(event.data.factor_code);
    },
    globalout: () => {
      setHoveredFactor(null);
    },
    click: (event: { data?: ChartDatum }) => {
      if (event.data?.factor_code) onOpenFactor(event.data.factor_code, 'backtest');
    },
  }), [onOpenFactor]);

  const replay = () => {
    if (!maxPoints) return;
    setPlayhead(1);
    setIsPlaying(true);
  };

  const body = (() => {
    if (isLoading) {
      return <div style={{ height: 420, display: 'flex', alignItems: 'center', justifyContent: 'center' }}><Spin /></div>;
    }
    if (!data?.series.length || !option) {
      return (
        <div style={{ height: 420, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
          <Empty description={data?.meta.warnings?.[0] || '暂无因子风格轨迹'} />
        </div>
      );
    }
    return (
      <ReactECharts
        option={option}
        style={{ height: 420, width: '100%' }}
        notMerge
        lazyUpdate
        onEvents={onChartEvents}
      />
    );
  })();

  return (
    <section style={{ border: '1px solid var(--line)', borderRadius: 6, background: 'var(--bg-panel)', overflow: 'hidden', marginBottom: 16 }}>
      <div style={{
        minHeight: 42,
        padding: '6px 12px',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        gap: 12,
        borderBottom: '1px solid var(--line)',
        flexWrap: 'wrap',
      }}>
        <Space size={8} wrap>
          <Text strong style={{ fontSize: 13 }}>因子风格暴露轨迹</Text>
          <Tag>{data?.meta.factor_count ?? 0} 个因子</Tag>
          {data?.meta.date_range.start && data?.meta.date_range.end && (
            <Text type="secondary" style={{ fontSize: 12, fontFamily: 'var(--font-mono)' }}>
              {data.meta.date_range.start} - {data.meta.date_range.end}
            </Text>
          )}
        </Space>
        <Space size={8} wrap>
          <Tooltip title={isPlaying ? '暂停回放' : '播放轨迹'}>
            <Button
              size="small"
              type="text"
              icon={isPlaying ? <PauseCircleOutlined /> : <PlayCircleOutlined />}
              disabled={!maxPoints}
              onClick={() => {
                if (isPlaying) {
                  setIsPlaying(false);
                } else {
                  setPlayhead(playhead === null || playhead >= maxPoints ? 1 : playhead);
                  setIsPlaying(true);
                }
              }}
            />
          </Tooltip>
          <Tooltip title="重新播放">
            <Button size="small" type="text" icon={<RedoOutlined />} disabled={!maxPoints} onClick={replay} />
          </Tooltip>
        </Space>
      </div>
      {data?.meta.warnings?.length ? (
        <Alert
          type={data.series.length ? 'warning' : 'info'}
          showIcon
          title={data.meta.warnings[0]}
          style={{ borderRadius: 0, borderLeft: 0, borderRight: 0, borderTop: 0 }}
        />
      ) : null}
      <div style={{ position: 'relative' }}>
        {isFetching && !isLoading && (
          <Spin size="small" style={{ position: 'absolute', right: 14, top: 12, zIndex: 10 }} />
        )}
        {body}
      </div>
    </section>
  );
};

export default FactorStyleTrajectoryChart;
