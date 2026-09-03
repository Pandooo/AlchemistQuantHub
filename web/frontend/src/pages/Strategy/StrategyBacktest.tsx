import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Select, Spin, Empty, Tag, Table, Typography, Button, DatePicker } from 'antd';
import { UpOutlined, DownOutlined } from '@ant-design/icons';
import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { useQuery } from '@tanstack/react-query';
import { useSearchParams } from 'react-router-dom';
import Highcharts from 'highcharts/highstock';
import { HighchartsReact } from 'highcharts-react-official';
import { mergeWithDefaults } from '../../components/chart/highstock-defaults';
import dayjs from 'dayjs';
import { apiFetch } from '../../api/client';

const { Text } = Typography;

interface BacktestProps { strategyKey: string; initialRound?: string }

interface RoundMeta {
  round: string;
  metadata: {
    profiles?: Record<string, { code: string; label: string; description: string }>;
    universe?: string;
    default_benchmark?: { code: string; name: string };
    strategy_codes?: string[];
    data_format?: string;
    [k: string]: unknown;
  };
}

interface StrategySummary {
  strategy_code: string;
  status: string;
  annualized_return: number;
  sharpe: number;
  max_drawdown: number;
  calmar: number;
  turnover: number;
  excess_annualized_return: number;
  excess_max_drawdown?: number;
  [k: string]: unknown;
}

interface NavData {
  dates: string[];
  nav: number[];
  benchmark_nav: (number | null)[];
  excess_nav?: number[];
  drawdown: number[];
  relative_drawdown?: number[];
}

interface StatsData {
  overall: Record<string, number | string>;
  by_year: Record<string, number | string>[];
}

interface FactorsAreaData {
  months: string[];
  categories: string[];
  series: Record<string, number[]>;
}

interface StockHolding {
  obid: string; name: string; market_value: number; weight: number;
  industry: string; period_return: number | null; status: string;
}
interface FactorHolding {
  name: string; cn_name?: string; category: string;
  weight: number; sharpe: number; status?: string;
}
interface HoldingsData {
  date: string;
  stocks: StockHolding[];
  factors: FactorHolding[];
  available_dates: string[];
  rebal_dates?: string[];
  factor_date?: string;
}

const PROFILE_COLORS: Record<string, string> = {
  recommended: '#52c41a', aggressive: '#fa541c', conservative: '#1890ff',
};
const CATEGORY_COLORS: Record<string, string> = {
  '价值': '#1890ff', '盈利': '#52c41a', '成长': '#fa8c16',
  '动量': '#eb2f96', '波动': '#722ed1', '规模': '#13c2c2',
  '流动性': '#2f54eb', '技术/AI': '#f5222d', '复合': '#a0d911',
  '其他': '#8c8c8c',
};
const STATUS_COLORS: Record<string, string> = {
  '新增': 'green', '持有': 'blue', '缓冲': 'orange', '未买入': 'default',
};

const pct = (v: number | string | null | undefined) => {
  if (v == null || v === '') return '-';
  const n = typeof v === 'string' ? parseFloat(v) : v;
  if (isNaN(n)) return '-';
  return `${(n * 100).toFixed(2)}%`;
};
const fmt2 = (v: number | string | null | undefined) => {
  if (v == null || v === '') return '-';
  const n = typeof v === 'string' ? parseFloat(v) : v;
  if (isNaN(n)) return '-';
  return n.toFixed(2);
};

// ── Wave 分组定义 (Excess Return vs Excess MDD 散点配色; 模块级常量保证引用稳定) ──
const WAVE_DEFS: { key: string; label: string; color: string; codes: string[] }[] = [
  { key: 'w1', label: 'W1 基线·打分法', color: '#8c8c8c',
    codes: ['R8_IC_K30', 'R8_ICIR_K30', 'R8_ICIR_WGT_K30', 'R8_EWM_WGT_K30',
            'R8_COMP_WGT_K30', 'R8_COMP_WGT_K50', 'R8_EWMIR_WGT_K30', 'R8_ADAPT_WGT'] },
  { key: 'w2', label: 'W2 因子数/窗口', color: '#2563eb',
    codes: ['R8_ICIR_WGT_K20', 'R8_ICIR_WGT_K15', 'R8_ICIR_WGT_K40',
            'R8_ICIR_WGT_K30_LB6', 'R8_COMP_WGT_K20', 'R8_ICIR_WGT_K30_N20'] },
  { key: 'w3', label: 'W3 得分加权', color: '#52c41a',
    codes: ['R8_ICIR_SW_K30', 'R8_COMP_SW_K20', 'R8_COMP_WGT_K25', 'R8_ICIR_WGT_K25',
            'R8_ICIR_WGT_K30_LB18', 'R8_ICIR_SW_K25'] },
  { key: 'w4', label: 'W4 收益夏普融合', color: '#fa541c',
    codes: ['R8_RETSH_WGT_K30', 'R8_RETSH_SW_K30', 'R8_BLEND50_SW_K30', 'R8_BLEND70_SW_K30',
            'R8_BLEND30_SW_K30', 'R8_BLEND50_SW_K20', 'R8_RETSH_SW_K20'] },
  { key: 'w5', label: 'W5 交叉优选', color: '#722ed1',
    codes: ['R8_COMP_SW_K25', 'R8_COMP_SW_K15', 'R8_ICIR_SW_K20', 'R8_COMP_SW_K20_N40',
            'R8_COMP_WGT_K20_N40', 'R8_COMP_SW_K20_LB6', 'R8_BLEND30_SW_K25', 'R8_COMP_SW_K20_EWM2'] },
  { key: 'w6', label: 'W6 趋势·极致K', color: '#d4380d',
    codes: ['R8_SLOPE_SW_K20', 'R8_TSTAT_SW_K20', 'R8_SCOMP_SW_K20', 'R8_SCOMP_SW_K20_EWM2',
            'R8_MULTIZ_SW_K20', 'R8_ICMOM_SW_K20', 'R8_COMP_SW_K10_EWM2', 'R8_COMP_SW_K7_EWM2',
            'R8_COMP_SW_K5_EWM2', 'R8_SCOMP_SW_K10_EWM2', 'R8_SCOMP_SW_K5', 'R8_MDDADJ_SW_K20'] },
  { key: 'w7', label: 'W7 锐度提升', color: '#13c2c2',
    codes: ['R8_ZTHRESH_SW', 'R8_ZTHRESH_TIGHT_SW',
            'R8_DUALMOM_SW_K15', 'R8_DUALMOM_SW_K10', 'R8_DUALMOM_SW_K7',
            'R8_HITRATE_SW_K15', 'R8_HITRATE_SW_K10', 'R8_HITRATE_TIGHT_SW_K10',
            'R8_ROBUST_SW_K15', 'R8_ROBUST_SW_K10',
            'R8_COMP_SW_K7', 'R8_MULTIZ_SW_K10', 'R8_MULTIZ_SW_K7'] },
  { key: 'w8', label: 'W8 结构杠杆', color: '#eb2f96',
    codes: ['R8_ASYM_SW_K20', 'R8_ASYM_SW_K15',
            'R8_CROWD_SW_K20', 'R8_CROWD_SW_K15', 'R8_CROWD_HI_SW_K20',
            'R8_REGIME_SW_K20', 'R8_REGIME_SW_K15', 'R8_REGIME_BETA_SW_K20',
            'R8_COMP_CSN_SW_K20', 'R8_COMP_DEDUP_SW_K20', 'R8_COMP_DEDUP_SW_K15'] },
  { key: 'w9', label: 'W9 精简·高频微调', color: '#fa8c16',
    codes: ['R8_COMP_SW_K3_EWM2', 'R8_COMP_CSN_SW_K3_EWM2', 'R8_COMP_CSN_SW_K5_EWM2',
            'R8_ICIR_SW_K3', 'R8_ICIR_SW_K5', 'R8_ZTHRESH_U_SW', 'R8_COMP_SW_K3', 'R8_COMP_SW_K5',
            'R8_COMP_SW_K10_EWM2_W5', 'R8_COMP_SW_K10_EWM2_W10', 'R8_COMP_SW_K10_EWM2_W20',
            'R8_COMP_CSN_SW_K5_EWM2_W10', 'R8_BLEND30_SW_K30_W10',
            'R8_COMP_SW_K10_EWM2_BM', 'R8_COMP_CSN_SW_K5_EWM2_BM',
            'R8_COMP_SW_K10_EWM2_BM_W10', 'R8_COMP_CSN_SW_K5_EWM2_BM_W10'] },
];

// 散点图自动分组调色板 (非 r8 轮次按场景 token 分组时循环取色)
const GROUP_PALETTE = ['#2563eb', '#52c41a', '#fa541c', '#722ed1', '#13c2c2', '#eb2f96',
  '#fa8c16', '#185FA5', '#A32D2D', '#0F6E56', '#d4380d', '#8c8c8c'];

// 场景 token: R10_MKTZ_BLEND30_SW_K15_BM_D1 → MKTZ; R11_ICCALMAR_... → ICCALMAR
// 用于 r8 之外的轮次自动分组 (这些轮次没有 r8 的 W 波次概念)
const scenarioToken = (code: string): string => {
  const m = code.match(/^R\d+_([A-Z0-9]+)/);
  return m ? m[1] : '其他';
};

// ── r12 起的多池方案: 码形如 R{n}_<池>_<算法>_<SW|NSW>_K..._BM_<W|D 微调> ──
// 等权过滤: NSW = Not-Score-Weighted = 等权, 全页面隐藏 (只看非等权 SW)。
// 仅匹配 NSW token (r12+ 专属), 不误伤 r6/r7 的 WGT(加权共识) 与 r8 的 WGT(等权) —— 三者语义不同。
const isEqualWeightHidden = (code: string): boolean => /(^|_)NSW(_|$)/.test(code);

// 解析码 → 股票池 / 算法 / 权重 / 微调 四维 (结构 token K../BM/EWM./CS./N. 跳过)
interface SchemeParts { universe: string | null; algo: string; weight: string | null; finetune: string | null; }
const parseScheme = (code: string): SchemeParts => {
  const parts = code.split('_');
  let universe: string | null = null, weight: string | null = null, finetune: string | null = null;
  const mid: string[] = [];
  for (let i = 1; i < parts.length; i++) {
    const p = parts[i];
    if (universe === null && (/^\d{3,4}$/.test(p) || p === 'allA')) universe = p;
    else if (p === 'SW' || p === 'NSW' || p === 'WGT') weight = p;
    else if (/^[WD]\d+$/.test(p)) finetune = p;
    else if (p === 'BM' || /^K\d+$/.test(p) || /^EWM\d+$/.test(p) || /^CS\d+$/.test(p) || /^N\d+$/.test(p) || /^LB\d+$/.test(p)) { /* 结构 token, 跳过 */ }
    else mid.push(p);
  }
  return { universe, weight, finetune, algo: mid.join('_') || '?' };
};

// 股票池 → 颜色 (300/500/800/1000 已知, 其余回落到 GROUP_PALETTE); 形状随算法循环分配
const UNIVERSE_META: Record<string, { label: string; color: string }> = {
  '300': { label: '沪深300', color: '#2563eb' },
  '500': { label: '中证500', color: '#52c41a' },
  '800': { label: '中证800', color: '#fa8c16' },
  '1000': { label: '中证1000', color: '#722ed1' },
  '1800': { label: '中证1800', color: '#13c2c2' },
  'allA': { label: '全A', color: '#eb2f96' },
};
const universeLabel = (u: string | null): string => (u ? (UNIVERSE_META[u]?.label ?? `池${u}`) : '未知池');
const universeColor = (u: string | null): string => {
  if (u && UNIVERSE_META[u]) return UNIVERSE_META[u].color;
  // 未知池: 按数值稳定散列到调色板, 避免随渲染抖动
  const n = u ? parseInt(u, 10) || 0 : 0;
  return GROUP_PALETTE[n % GROUP_PALETTE.length];
};

const StrategyBacktest: React.FC<BacktestProps> = ({ strategyKey, initialRound }) => {
  const [searchParams, setSearchParams] = useSearchParams();
  const [selectedRound, setSelectedRound] = useState<string>(
    searchParams.get('round') || initialRound || '',
  );
  const [selectedStrategy, setSelectedStrategy] = useState<string>(
    searchParams.get('strategy') || '',
  );
  const [selectedRange, setSelectedRange] = useState<[number, number] | null>(null);
  const [holdingsDate, setHoldingsDate] = useState<string>('');
  const [reportCollapsed, setReportCollapsed] = useState(false);
  const prevRoundRef = useRef(selectedRound);

  const navChartRef = useRef<HighchartsReact.RefObject>(null);

  const strategyName = useMemo(() => {
    const parts = strategyKey.split('::');
    return parts[parts.length - 1] || strategyKey;
  }, [strategyKey]);

  const { data: roundsData, isLoading: roundsLoading } = useQuery({
    queryKey: ['backtest-rounds', strategyName],
    queryFn: () => apiFetch<{ rounds: RoundMeta[]; available_rounds: string[] }>(
      `/strategy/backtest-rounds/${encodeURIComponent(strategyName)}`
    ),
    enabled: !!strategyName,
  });

  useEffect(() => {
    if (!roundsData?.available_rounds.length) return;
    if (selectedRound && roundsData.available_rounds.includes(selectedRound)) return;
    setSelectedRound(roundsData.available_rounds[roundsData.available_rounds.length - 1]);
  }, [roundsData, selectedRound]);

  const currentRoundMeta = useMemo(
    () => roundsData?.rounds.find((r) => r.round === selectedRound)?.metadata,
    [roundsData, selectedRound],
  );

  const { data: strategiesData } = useQuery({
    queryKey: ['backtest-strategies', strategyName, selectedRound],
    queryFn: () => apiFetch<{ strategies: StrategySummary[]; metadata: RoundMeta['metadata'] }>(
      `/strategy/backtest-strategies/${encodeURIComponent(strategyName)}/${selectedRound}`
    ),
    enabled: !!selectedRound,
  });

  // 全页面只展示非等权策略 (隐藏 NSW 等权) — 散点/下拉/对比表/默认选中统一消费此列表
  const displayStrats = useMemo(
    () => (strategiesData?.strategies ?? []).filter((s) => !isEqualWeightHidden(s.strategy_code)),
    [strategiesData],
  );

  useEffect(() => {
    if (!displayStrats.length) return;
    // 已选中合法非等权策略 → 不动; 否则 (空 / URL 带入 NSW 等权 / 该码不存在) 一律重置,
    // 防止 ?strategy=...NSW... 绕过过滤让 nav/stats/因子/持仓渲染被隐藏的等权策略。
    if (selectedStrategy && displayStrats.some((s) => s.strategy_code === selectedStrategy)) return;
    const profiles = strategiesData?.metadata?.profiles;
    const recommendedCode = profiles?.recommended?.code;
    const next = (recommendedCode && displayStrats.some((s) => s.strategy_code === recommendedCode))
      ? recommendedCode
      : displayStrats[0].strategy_code;
    setSelectedStrategy(next);
  }, [strategiesData, displayStrats, selectedStrategy, selectedRound]);

  useEffect(() => {
    if (prevRoundRef.current === selectedRound) return;
    prevRoundRef.current = selectedRound;
    setSelectedStrategy(''); setSelectedRange(null); setHoldingsDate('');
  }, [selectedRound]);

  const syncUrl = useCallback((round: string, strategy: string) => {
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev);
      if (round) next.set('round', round); else next.delete('round');
      if (strategy) next.set('strategy', strategy); else next.delete('strategy');
      return next;
    }, { replace: true });
  }, [setSearchParams]);

  const { data: navData, isLoading: navLoading } = useQuery({
    queryKey: ['backtest-nav', strategyName, selectedRound, selectedStrategy],
    queryFn: () => apiFetch<NavData>(
      `/strategy/backtest-nav/${encodeURIComponent(strategyName)}/${selectedRound}/${selectedStrategy}`
    ),
    enabled: !!selectedStrategy,
  });

  const { data: statsData } = useQuery({
    queryKey: ['backtest-stats', strategyName, selectedRound, selectedStrategy],
    queryFn: () => apiFetch<StatsData>(
      `/strategy/backtest-stats/${encodeURIComponent(strategyName)}/${selectedRound}/${selectedStrategy}`
    ),
    enabled: !!selectedStrategy,
  });

  const { data: factorsData } = useQuery({
    queryKey: ['backtest-factors', strategyName, selectedRound, selectedStrategy],
    queryFn: () => apiFetch<FactorsAreaData>(
      `/strategy/backtest-factors/${encodeURIComponent(strategyName)}/${selectedRound}${selectedStrategy ? `?strategy_code=${encodeURIComponent(selectedStrategy)}` : ''}`
    ),
    enabled: !!selectedRound,
  });

  const { data: reportSummary } = useQuery({
    queryKey: ['backtest-report-summary', strategyName, selectedRound],
    queryFn: () => apiFetch<{ sections: { id: string; content: string }[] }>(
      `/strategy/backtest-report-summary/${encodeURIComponent(strategyName)}/${selectedRound}`
    ),
    enabled: !!selectedRound,
  });

  const { data: holdingsData } = useQuery({
    queryKey: ['backtest-holdings', strategyName, selectedRound, selectedStrategy, holdingsDate],
    queryFn: () => apiFetch<HoldingsData>(
      `/strategy/backtest-holdings/${encodeURIComponent(strategyName)}/${selectedRound}/${selectedStrategy}${holdingsDate ? `?date=${holdingsDate}` : ''}`
    ),
    enabled: !!selectedStrategy,
  });

  const handleNavSelection = useCallback((e: Highcharts.SelectEventObject) => {
    if (e.xAxis?.[0]) {
      setSelectedRange([e.xAxis[0].min, e.xAxis[0].max]);
    }
    return false;
  }, []);

  const handleChartClick = useCallback((e: Highcharts.ChartClickEventObject) => {
    if (e.xAxis?.[0]) {
      const clickDate = new Date(e.xAxis[0].value);
      setHoldingsDate(clickDate.toISOString().slice(0, 10));
    }
  }, []);

  // ── NAV Chart — compare mode (raw NAV → Highstock auto-normalizes) ──
  const navChartOptions = useMemo((): Highcharts.Options | null => {
    if (!navData) return null;
    const ts = navData.dates.map((d) => new Date(d).getTime());

    const navSeries: [number, number][] = ts.map((t, i) => [t, navData.nav[i]]);
    const bmkSeries: [number, number][] = [];
    const excSeries: [number, number][] = [];
    for (let i = 0; i < ts.length; i++) {
      if (navData.benchmark_nav[i] != null) bmkSeries.push([ts[i], navData.benchmark_nav[i]!]);
      if (navData.excess_nav?.[i] != null) excSeries.push([ts[i], navData.excess_nav![i]]);
    }
    const ddSeries: [number, number][] = ts.map((t, i) => [t, navData.drawdown[i] * 100]);
    const relDd: [number, number][] = (navData.relative_drawdown || []).map((v, i) => [ts[i], v * 100]);

    const cmpAxis = function (this: Highcharts.AxisLabelsFormatterContextObject) {
      const v = this.value as number;
      return (v > 0 ? '+' : '') + v.toFixed(0) + '%';
    };
    const pctAxis = function (this: Highcharts.AxisLabelsFormatterContextObject) {
      return (this.value as number).toFixed(0) + '%';
    };
    const cmpPt = function (this: Highcharts.Point) {
      const v = (this as unknown as { change?: number }).change;
      return `<span style="color:${this.color}">●</span> ${this.series.name}: <b>${v == null || !isFinite(v) ? '-' : (v > 0 ? '+' : '') + v.toFixed(2) + '%'}</b><br/>`;
    };
    const pctPt = function (this: Highcharts.Point) {
      const v = this.y ?? 0;
      return `<span style="color:${this.color}">●</span> ${this.series.name}: <b>${v.toFixed(2)}%</b><br/>`;
    };

    const ret = { compare: 'percent', compareStart: true, tooltip: { pointFormatter: cmpPt } };

    return mergeWithDefaults({
      chart: {
        type: 'line',
        events: {
          selection: handleNavSelection as unknown as Highcharts.ChartSelectionCallbackFunction,
          click: handleChartClick as unknown as Highcharts.ChartClickCallbackFunction,
        },
      },
      xAxis: {
        ...(selectedRange ? { plotBands: [{ from: selectedRange[0], to: selectedRange[1], color: 'rgba(37,99,235,0.08)' }] } : {}),
      },
      yAxis: [
        { title: { text: '累计收益' }, opposite: false, labels: { formatter: cmpAxis } },
        { title: { text: '回撤' }, opposite: true, labels: { formatter: pctAxis } },
      ],
      plotOptions: { area: { fillOpacity: 0.18, lineWidth: 1 } },
      series: [
        { type: 'line', name: `${selectedStrategy} 累计收益`, data: navSeries, yAxis: 0, ...ret },
        ...(bmkSeries.length ? [{ type: 'line' as const, name: '基准累计收益', data: bmkSeries, yAxis: 0, ...ret }] : []),
        ...(excSeries.length ? [{ type: 'line' as const, name: '相对基准累计收益', data: excSeries, yAxis: 0, ...ret }] : []),
        { type: 'area', name: '多头回撤', data: ddSeries, color: '#531dab', yAxis: 1, tooltip: { pointFormatter: pctPt } },
        ...(relDd.length ? [{ type: 'area' as const, name: '相对基准回撤', data: relDd, color: '#08979c', yAxis: 1, tooltip: { pointFormatter: pctPt } }] : []),
      ],
    } as Highcharts.Options, 'highstock');
  }, [navData, selectedStrategy, selectedRange, handleNavSelection, handleChartClick]);

  // ── Factor Category Area Chart ──
  const factorAreaOptions = useMemo((): Highcharts.Options | null => {
    if (!factorsData?.months.length || !factorsData?.categories.length) return null;

    const dates = factorsData.months.map((d) => new Date(d).getTime());
    const stackedMaxes = dates.map((_, i) =>
      factorsData.categories.reduce((sum, cat) => sum + (factorsData.series[cat]?.[i] || 0), 0)
    );
    const allValues = factorsData.categories.flatMap((cat) => factorsData.series[cat] || []);
    const yMax = Math.max(...stackedMaxes, ...allValues, 1);

    const series: Highcharts.SeriesOptionsType[] = factorsData.categories.map((cat) => ({
      type: 'area' as const,
      name: cat,
      data: dates.map((t, i) => [t, factorsData.series[cat]?.[i] || 0]),
      color: CATEGORY_COLORS[cat] || '#8c8c8c',
      fillOpacity: 0.6,
      lineWidth: 1,
    }));

    return {
      chart: { type: 'area', animation: false, height: 260, spacing: [4, 12, 4, 8] },
      title: { text: '因子类型分布', align: 'left', style: { fontSize: '13px', fontWeight: 'bold' } },
      credits: { enabled: false },
      legend: {
        enabled: true, layout: 'horizontal', align: 'left', verticalAlign: 'bottom',
        itemStyle: { fontSize: '10px' }, symbolWidth: 10, itemDistance: 8,
      },
      xAxis: { type: 'datetime', gridLineWidth: 1, gridLineDashStyle: 'Dash', gridLineColor: 'rgba(125,125,125,0.22)' },
      yAxis: {
        title: { text: '' }, gridLineWidth: 1, gridLineDashStyle: 'Dash',
        gridLineColor: 'rgba(125,125,125,0.22)', min: 0, max: yMax, allowDecimals: false,
      },
      tooltip: { shared: true, headerFormat: '<span style="font-size:11px">{point.x:%Y-%m}</span><br/>' },
      plotOptions: { area: { stacking: 'normal', marker: { enabled: false }, lineWidth: 1 } },
      series,
    };
  }, [factorsData]);
  void factorAreaOptions; // 预留图表当前按产品要求隐藏，保留已验证配置供后续恢复。

  // ── Excess Return vs Excess MDD Scatter ──
  const WAVE_MAP = useMemo(() => {
    const m: Record<string, typeof WAVE_DEFS[0]> = {};
    for (const w of WAVE_DEFS) for (const c of w.codes) m[c] = w;
    return m;
  }, []);

  const scatterOptions = useMemo((): Highcharts.Options | null => {
    const strats = displayStrats;
    if (!strats || strats.length < 2) return null;
    const valid = strats.filter(
      (s) => s.excess_annualized_return != null && s.excess_max_drawdown != null
        && isFinite(s.excess_annualized_return) && isFinite(s.excess_max_drawdown!),
    );
    if (valid.length < 2) return null;

    const toPoint = (s: StrategySummary): { x: number; y: number; code: string } => ({
      x: +(s.excess_annualized_return * 100).toFixed(2),
      y: +(s.excess_max_drawdown! * 100).toFixed(2),
      code: s.strategy_code,
    });

    const allPts = valid.map(toPoint);
    const allX = allPts.map((p) => p.x);
    const allY = allPts.map((p) => p.y);
    const xMin = Math.min(...allX, 10), xMax = Math.max(...allX, 25);
    const yMin = Math.min(...allY, -25), yMax = Math.max(...allY, 0);
    const xSpan = xMax - xMin || 10;
    const ySpan = yMax - yMin || 10;
    const xPad = xSpan * 0.12;
    const yPad = ySpan * 0.12;

    // ── 序列编码 ──
    // r12 起的多池方案 (码含 数字股票池 token + W/D 微调): 三维编码
    //   颜色=股票池(300/500/800) · 形状=因子动量算法 · 大小=微调方案(W 周度小 / D 日度大)
    //   series 按 (池×算法) 拆 → legend 同时呈现 颜色+形状; 大小另用两个 legend-only 占位说明。
    // 其他轮次: 沿用 r8 W 波次分组 / 场景 token 自动分组 (空组隐藏)。
    const schemes = allPts.map((p) => ({ p, s: parseScheme(p.code) }));
    // 触发条件只看 universe (多池方案的定义特征); 个别码缺 W/D 微调不否决整轮,
    // 缺微调的点按默认小点(周度档)兜底渲染, 避免一颗基线码让三维图无声退化。
    const isDimScheme = allPts.length > 0 && schemes.every((x) => x.s.universe);

    let finalSeries: Highcharts.SeriesOptionsType[];

    if (isDimScheme) {
      // 默认效果: 只按 universe 区分颜色, 统一形状(circle)与大小, 不区分算法/微调。
      const byUni: Record<string, typeof schemes> = {};
      for (const x of schemes) (byUni[x.s.universe!] ||= []).push(x);
      finalSeries = Object.keys(byUni)
        .sort((a, b) => a.localeCompare(b))
        .map((u) => ({
          type: 'scatter' as const,
          name: `${universeLabel(u)} (${byUni[u].length})`,
          color: universeColor(u),
          marker: { symbol: 'circle', radius: 5 },
          zIndex: 2,
          data: byUni[u].map(({ p }) => ({
            x: p.x, y: p.y, name: p.code,
            marker: p.code === selectedStrategy
              ? { radius: 8, lineColor: '#000', lineWidth: 2 }
              : undefined,
            dataLabels: { enabled: p.code === selectedStrategy },
          })),
          dataLabels: {
            format: '{point.name}  {point.x}%',
            style: { fontSize: '10px', fontWeight: '600', textOutline: '2px white', color: '#333' },
            y: -12,
          },
        }));
    } else {
      // 分组: 能匹配 r8 W 波次的用 W 分组; 匹配不上的轮次 (r10/r11…) 按场景 token 自动分组。
      // 两种模式都过滤掉 0 个点的组 (legend 不显示空组)。
      type Grp = { label: string; color: string; pts: typeof allPts };
      let groups: Grp[];
      const anyWaveMatch = allPts.some((p) => WAVE_MAP[p.code]);
      if (anyWaveMatch) {
        groups = WAVE_DEFS.map((w) => ({
          label: w.label, color: w.color,
          pts: allPts.filter((p) => WAVE_MAP[p.code]?.key === w.key),
        }));
        const unmatched = allPts.filter((p) => !WAVE_MAP[p.code]);
        if (unmatched.length) groups.push({ label: '其他', color: '#bfbfbf', pts: unmatched });
      } else {
        const byKey: Record<string, typeof allPts> = {};
        for (const p of allPts) (byKey[scenarioToken(p.code)] ||= []).push(p);
        groups = Object.keys(byKey).sort().map((k, i) => ({
          label: k, color: GROUP_PALETTE[i % GROUP_PALETTE.length], pts: byKey[k],
        }));
      }
      groups = groups.filter((g) => g.pts.length > 0);  // 0 个的组不显示

      finalSeries = groups.map((g) => ({
        type: 'scatter' as const,
        name: `${g.label} (${g.pts.length})`,
        color: g.color,
        marker: { symbol: 'circle', radius: 5 },
        zIndex: 2,
        data: g.pts.map((p) => ({
          x: p.x, y: p.y, name: p.code,
          marker: p.code === selectedStrategy
            ? { radius: 8, symbol: 'diamond', fillColor: g.color, lineColor: '#000', lineWidth: 2 }
            : undefined,
          dataLabels: { enabled: p.code === selectedStrategy },
        })),
        dataLabels: {
          format: '{point.name}  {point.x}%',
          style: { fontSize: '10px', fontWeight: '600', textOutline: '2px white', color: '#333' },
          y: -12,
        },
      }));
    }

    return {
      chart: { type: 'scatter', height: 400, spacing: [8, 16, 8, 12], animation: false,
        zooming: { type: 'xy' } },
      title: { text: `超额年化 vs 超额回撤 (${valid.length})`, align: 'left',
        style: { fontSize: '13px', fontWeight: 'bold' } },
      credits: { enabled: false },
      legend: {
        enabled: true, layout: 'horizontal', align: 'left', verticalAlign: 'top',
        floating: false, x: 0, y: 0, margin:0,
        // symbolHeight=18 → legend marker 半径上限 9, 使大小占位点(周度5/日度9)在图例可区分
        // (默认上限被钳到 symbolHeight/2=5, 大小两点会画成同样大); 真实组合点(半径6)不受影响
        symbolHeight: 18,
        itemStyle: { fontSize: '10px' }, symbolWidth: 10, itemDistance: 10,
      },
      xAxis: {
        title: { text: '超额年化 (%)' },
        gridLineWidth: 1, gridLineDashStyle: 'Dash', gridLineColor: 'rgba(125,125,125,0.22)',
        // min: xMin, max: xMax,
        startOnTick: false, endOnTick: false,
        plotLines: [
          { value: 0, color: 'rgba(125,125,125,0.4)', width: 1, dashStyle: 'Dash', zIndex: 1 },
          { value: 10, color: '#faad14', width: 1.5, dashStyle: 'ShortDash', zIndex: 3,
            label: { text: '稳健 10%', align: 'left', y: -4,
              style: { color: '#d48806', fontSize: '10px' } } },
          { value: 15, color: '#52c41a', width: 1.5, dashStyle: 'ShortDash', zIndex: 3,
            label: { text: '推荐 15%', align: 'left', y: -4,
              style: { color: '#389e0d', fontSize: '10px' } } },
          { value: 25, color: '#f5222d', width: 1.5, dashStyle: 'ShortDash', zIndex: 3,
            label: { text: '激进 25%', align: 'left', y: -4,
              style: { color: '#cf1322', fontSize: '10px' } } },
        ],
        plotBands: [
          { from: 10, to: 15, color: 'rgba(250,173,20,0.07)' },
          { from: 15, to: 25, color: 'rgba(82,196,26,0.07)' },
          { from: 25, to: xMax + xPad, color: 'rgba(245,34,45,0.07)' },
        ],
      },
      yAxis: {
        title: { text: '超额回撤 (%)' },
        gridLineWidth: 1, gridLineDashStyle: 'Dash', gridLineColor: 'rgba(125,125,125,0.22)',
        // min: yMin, max: yMax,
        startOnTick: false, endOnTick: false,
        plotLines: [
          { value: 0, color: 'rgba(125,125,125,0.4)', width: 1, dashStyle: 'Dash', zIndex: 1 },
          { value: -25, color: '#faad14', width: 1.5, dashStyle: 'ShortDash', zIndex: 3,
            label: { text: '稳健 -25%', align: 'right', x: -4,
              style: { color: '#d48806', fontSize: '10px' } } },
          { value: -15, color: '#52c41a', width: 1.5, dashStyle: 'ShortDash', zIndex: 3,
            label: { text: '推荐 -15%', align: 'right', x: -4,
              style: { color: '#389e0d', fontSize: '10px' } } },
          { value: 0, color: '#f5222d', width: 1.5, dashStyle: 'ShortDash', zIndex: 3,
            label: { text: '激进 0%', align: 'right', x: -4,
              style: { color: '#cf1322', fontSize: '10px' } } },
        ],
        plotBands: [
          { from: -25, to: -15, color: 'rgba(250,173,20,0.07)' },
          { from: -15, to: 0, color: 'rgba(82,196,26,0.07)' },
          { from: 0, to: yMax + yPad, color: 'rgba(245,34,45,0.07)' },
        ],
      },
      tooltip: {
        useHTML: true,
        headerFormat: '',
        pointFormat: '<b>{point.name}</b><br/>超额年化: {point.x:.2f}%<br/>超额回撤: {point.y:.2f}%',
      },
      plotOptions: {
        scatter: {
          cursor: 'pointer',
          point: {
            events: {
              click: function (this: Highcharts.Point) {
                const code = this.name;
                if (code) {
                  setSelectedStrategy(code);
                  setSelectedRange(null);
                  syncUrl(selectedRound, code);
                }
              },
            },
          },
        },
      },
      series: finalSeries,
    };
  }, [displayStrats, selectedStrategy, selectedRound, syncUrl, WAVE_MAP]);

  const statsColumns = useMemo(() => [
    { title: '年份', dataIndex: 'date', key: 'date', width: 60, render: (v: string) => v },
    { title: '年化收益', dataIndex: 'annual_return', key: 'ar', width: 90, render: pct },
    { title: '基准年化', dataIndex: 'benchmark_annual_return', key: 'bar', width: 90, render: pct },
    { title: '超额', dataIndex: 'excess_annual_return', key: 'ear', width: 80,
      render: (v: number) => <span style={{ color: v > 0 ? '#52c41a' : '#f5222d' }}>{pct(v)}</span> },
    { title: '波动率', dataIndex: 'volatility', key: 'vol', width: 80, render: pct },
    { title: 'Sharpe', dataIndex: 'sharpe', key: 'sharpe', width: 70, render: fmt2 },
    { title: '最大回撤', dataIndex: 'max_drawdown', key: 'mdd', width: 90, render: pct },
  ], []);

  // 回测区间实际年数 (用选中策略 nav 首尾, 同轮策略共用) — 把累计单边换手折算为单边年化
  const backtestYears = useMemo(() => {
    const ds = navData?.dates;
    if (!ds || ds.length < 2) return null;
    const y = (new Date(ds[ds.length - 1]).getTime() - new Date(ds[0]).getTime()) / (365.25 * 86400000);
    return y > 0.5 ? y : null;
  }, [navData]);
  // 入参兼容 number 与 StatsData.overall 的 string|number (内部归一), 避免散落 as number
  const annTO = (cum: number | string): number => {
    const n = typeof cum === 'string' ? parseFloat(cum) : cum;
    return backtestYears ? n / backtestYears : n;
  };

  if (roundsLoading) {
    return <div style={{ flex: 1, display: 'flex', justifyContent: 'center', alignItems: 'center' }}><Spin /></div>;
  }
  if (!roundsData?.rounds.length) {
    return <Empty description="暂无可用回测轮次" style={{ marginTop: 60 }} />;
  }

  const profiles = strategiesData?.metadata?.profiles || {};
  const isConsensus = currentRoundMeta?.data_format === 'consensus_nav';

  return (
    <div style={{ flex: 1, overflow: 'auto', padding: '12px 16px', display: 'flex', flexDirection: 'column', gap: 16 }}>
      {/* 控制栏 */}
      <div style={{ display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
          <Text type="secondary" style={{ fontSize: 12 }}>轮次</Text>
          <Select size="small" value={selectedRound} onChange={(v) => { setSelectedRound(v); syncUrl(v, ''); }} style={{ width: 80 }}
            options={roundsData.available_rounds.map((r) => ({ value: r, label: r }))} />
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
          <Text type="secondary" style={{ fontSize: 12 }}>策略</Text>
          <Select size="small" value={selectedStrategy}
            onChange={(v) => { setSelectedStrategy(v); setSelectedRange(null); syncUrl(selectedRound, v); }}
            style={{ width: 220 }} showSearch optionFilterProp="label"
            options={displayStrats.map((s) => {
              const profile = Object.entries(profiles).find(([, p]) => p.code === s.strategy_code);
              const tag = profile ? ` [${profile[1].label}]` : '';
              return { value: s.strategy_code, label: `${s.strategy_code}${tag}` };
            })} />
        </div>
        {currentRoundMeta?.universe && <Tag style={{ fontSize: 11 }}>股票池: {currentRoundMeta.universe}</Tag>}
        {isConsensus && <Tag color="geekblue" style={{ fontSize: 11 }}>月度共识</Tag>}
        {Object.entries(profiles)
          .filter(([, prof]) => displayStrats.some((s) => s.strategy_code === prof.code))
          .map(([key, prof]) => (
          <Tag key={key} color={PROFILE_COLORS[key]} style={{ cursor: 'pointer', fontSize: 11 }}
            onClick={() => { setSelectedStrategy(prof.code); setSelectedRange(null); syncUrl(selectedRound, prof.code); }}>
            {prof.label}: {prof.code}
          </Tag>
        ))}
      </div>

      {/* 轮次报告摘要 */}
      {reportSummary?.sections?.length ? (
        <div style={{ border: '1px solid var(--line)', borderRadius: 6, padding: '6px 12px' }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', cursor: 'pointer' }}
            onClick={() => setReportCollapsed((v) => !v)}>
            <Text strong style={{ fontSize: 13 }}>{selectedRound} 回测摘要</Text>
            <Button size="small" type="text" icon={reportCollapsed ? <DownOutlined /> : <UpOutlined />} />
          </div>
          {!reportCollapsed && (
            <div className="markdown-body" style={{ fontSize: 12, lineHeight: 1.6, marginTop: 4 }}>
              {reportSummary.sections.map((s) => (
                <Markdown key={s.id} remarkPlugins={[remarkGfm]}>{s.content}</Markdown>
              ))}
            </div>
          )}
        </div>
      ) : null}

      {/* 超额散点图 */}
      {scatterOptions && (
        <div style={{ border: '1px solid var(--line)', borderRadius: 6, padding: 4 }}>
          <HighchartsReact highcharts={Highcharts} options={scatterOptions} immutable />
        </div>
      )}

      {/* NAV 图 */}
      {navLoading ? (
        <div style={{ height: 400, display: 'flex', justifyContent: 'center', alignItems: 'center' }}><Spin /></div>
      ) : navChartOptions ? (
        <div style={{ border: '1px solid var(--line)', borderRadius: 6, padding: 4 }}>
          <HighchartsReact highcharts={Highcharts} constructorType="stockChart" options={navChartOptions} ref={navChartRef} />
        </div>
      ) : null}

      {/* 因子类型面积图 — 暂时隐藏 */}
      {/* {factorAreaOptions && (
        <div style={{ border: '1px solid var(--line)', borderRadius: 6, padding: 4 }}>
          <HighchartsReact highcharts={Highcharts} options={factorAreaOptions} />
        </div>
      )} */}

      {/* 持仓明细 & 因子权重 — 3:1 并排 */}
      {holdingsData && (holdingsData.stocks.length > 0 || holdingsData.factors.length > 0) && (
        <div style={{ border: '1px solid var(--line)', borderRadius: 6, padding: '8px 12px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
            <Text strong style={{ fontSize: 13 }}>持仓明细</Text>
            <DatePicker size="small"
              placeholder="调仓日(月末)"
              value={holdingsDate ? dayjs(holdingsDate) : (holdingsData.factor_date ? dayjs(holdingsData.factor_date) : (holdingsData.date ? dayjs(holdingsData.date) : undefined))}
              onChange={(d) => setHoldingsDate(d ? d.format('YYYY-MM-DD') : '')}
              disabledDate={holdingsData.rebal_dates && holdingsData.rebal_dates.length > 0
                ? (cur) => !holdingsData.rebal_dates!.includes(cur.format('YYYY-MM-DD'))
                : undefined}
              style={{ width: 140 }} />
            <Text type="secondary" style={{ fontSize: 11 }}>
              调仓日 {holdingsData.factor_date || holdingsData.date} · {holdingsData.stocks.length} 只个股 · {holdingsData.factors.length} 只因子
            </Text>
          </div>
          <div className="holdings-tables" style={{ display: 'flex', gap: 12 }}>
            {/* 个股持仓 3/4 */}
            <div style={{ flex: 3, minWidth: 0 }}>
              {holdingsData.stocks.length > 0 && (
                <Table
                  dataSource={holdingsData.stocks.map((s) => ({ ...s, key: s.obid }))}
                  columns={[
                    { title: '#', key: 'idx', width: 32, align: 'center' as const,
                      render: (_: unknown, __: unknown, i: number) => <Text type="secondary" style={{ fontSize: 10 }}>{i + 1}</Text> },
                    { title: '代码', dataIndex: 'obid', key: 'obid', width: 95,
                      render: (v: string) => <Text code style={{ fontSize: 11 }}>{v}</Text> },
                    { title: '名称', dataIndex: 'name', key: 'name', width: 60,
                      render: (v: string) => v || '-' },
                    { title: '权重', dataIndex: 'weight', key: 'w', width: 55, align: 'right' as const, render: pct,
                      sorter: (a: StockHolding, b: StockHolding) => a.weight - b.weight },
                    { title: '行业', dataIndex: 'industry', key: 'ind', width: 60,
                      render: (v: string) => <Text type="secondary" style={{ fontSize: 11 }}>{v || '-'}</Text>,
                      sorter: (a: StockHolding, b: StockHolding) => (a.industry || '').localeCompare(b.industry || ''),
                      filters: [...new Set(holdingsData.stocks.map((s) => s.industry).filter(Boolean))].map((ind) => ({ text: ind, value: ind })),
                      onFilter: (value: unknown, record: StockHolding) => record.industry === value,
                    },
                    { title: '收益', dataIndex: 'period_return', key: 'pr', width: 60, align: 'right' as const,
                      render: (v: number | null) => v == null ? '-' : (
                        <span style={{ color: v > 0 ? '#52c41a' : v < 0 ? '#f5222d' : undefined }}>{pct(v)}</span>
                      ),
                      sorter: (a: StockHolding, b: StockHolding) => (a.period_return ?? 0) - (b.period_return ?? 0),
                    },
                    { title: '状态', dataIndex: 'status', key: 'st', width: 50,
                      render: (v: string) => <Tag color={STATUS_COLORS[v] || 'default'} style={{ fontSize: 10, margin: 0 }}>{v}</Tag>,
                      filters: [
                        { text: '新增', value: '新增' }, { text: '持有', value: '持有' },
                        { text: '缓冲', value: '缓冲' }, { text: '未买入', value: '未买入' },
                      ],
                      onFilter: (value: unknown, record: StockHolding) => record.status === value,
                    },
                  ]}
                  size="small" pagination={false} scroll={{ x: 'max-content', y: 300 }}
                />
              )}
            </div>
            {/* 因子权重 1/4 */}
            <div style={{ flex: 1, minWidth: 0 }}>
              {holdingsData.factors.length > 0 && (
                <Table
                  dataSource={holdingsData.factors.map((f) => ({ ...f, key: f.name }))}
                  columns={[
                    { title: '#', key: 'idx', width: 28, align: 'center' as const,
                      render: (_: unknown, __: unknown, i: number) => <Text type="secondary" style={{ fontSize: 10 }}>{i + 1}</Text> },
                    { title: '因子', dataIndex: 'name', key: 'name', ellipsis: true,
                      render: (v: string, r: FactorHolding) => (
                        <div style={{ lineHeight: 1.3 }}>
                          <div style={{ display: 'flex', alignItems: 'center', gap: 3 }}>
                            <Text style={{ fontSize: 11 }}>{v}</Text>
                            {r.category && <Tag color={CATEGORY_COLORS[r.category]} style={{ fontSize: 9, padding: '0 3px', margin: 0 }}>{r.category}</Tag>}
                          </div>
                          {r.cn_name && <div style={{ fontSize: 10, color: 'var(--muted)' }}>{r.cn_name}</div>}
                        </div>
                      ),
                    },
                    { title: '权重', dataIndex: 'weight', key: 'w', width: 55, align: 'right' as const,
                      render: (v: number) => <span style={{ whiteSpace: 'nowrap' }}>{pct(v)}</span>,
                      sorter: (a: FactorHolding, b: FactorHolding) => a.weight - b.weight,
                    },
                    { title: '', dataIndex: 'status', key: 'st', width: 40,
                      render: (v: string | undefined) => v ? <Tag color={STATUS_COLORS[v] || 'default'} style={{ fontSize: 9, margin: 0, padding: '0 3px' }}>{v}</Tag> : null,
                    },
                  ]}
                  size="small" pagination={false} scroll={{ x: 'max-content', y: 300 }}
                />
              )}
            </div>
          </div>
        </div>
      )}

      {/* 区间统计 */}
      {statsData && (
        <div style={{ border: '1px solid var(--line)', borderRadius: 6, padding: '8px 12px' }}>
          <Text strong style={{ fontSize: 13, display: 'block', marginBottom: 8 }}>区间统计</Text>
          <div style={{
            display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(120px, 1fr))',
            gap: '4px 16px', marginBottom: 12, padding: '8px 0',
            borderBottom: '1px solid var(--line)',
          }}>
            <StatCell label="年化收益" value={pct(statsData.overall.annualized_return)} />
            <StatCell label="Sharpe" value={fmt2(statsData.overall.sharpe)} />
            <StatCell label="最大回撤" value={pct(statsData.overall.max_drawdown)} />
            <StatCell label="Calmar" value={fmt2(statsData.overall.calmar)} />
            <StatCell label="年化换手(单边)" value={fmt2(annTO(statsData.overall.turnover))} />
            <StatCell label="基准年化" value={pct(statsData.overall.benchmark_annualized_return)} />
            <StatCell label="超额年化" value={pct(statsData.overall.excess_annualized_return)} />
          </div>
          {statsData.by_year.length > 0 && (
            <Table
              dataSource={statsData.by_year.map((row, i) => ({ ...row, key: i }))}
              columns={statsColumns} size="small" pagination={false}
              scroll={{ y: 300 }} style={{ fontSize: 12 }}
            />
          )}
        </div>
      )}

      {/* 策略对比 */}
      {displayStrats.length > 1 && (
        <div style={{ border: '1px solid var(--line)', borderRadius: 6, padding: '8px 12px' }}>
          <Text strong style={{ fontSize: 13, display: 'block', marginBottom: 8 }}>策略对比</Text>
          <Table
            dataSource={displayStrats.map((s) => ({ ...s, key: s.strategy_code }))}
            rowClassName={(record) => record.strategy_code === selectedStrategy ? 'ant-table-row-selected' : ''}
            columns={[
              {
                title: '策略', dataIndex: 'strategy_code', key: 'code', width: 180,
                render: (v: string) => {
                  const prof = Object.entries(profiles).find(([, p]) => p.code === v);
                  return (
                    <span>
                      <a onClick={() => { setSelectedStrategy(v); setSelectedRange(null); syncUrl(selectedRound, v); }} style={{ cursor: 'pointer' }}>{v}</a>
                      {prof && <Tag color={PROFILE_COLORS[prof[0]]} style={{ fontSize: 10, marginLeft: 4 }}>{prof[1].label}</Tag>}
                    </span>
                  );
                },
              },
              { title: '年化', dataIndex: 'annualized_return', key: 'ar', width: 80, render: pct,
                sorter: (a: StrategySummary, b: StrategySummary) => (a.annualized_return as number) - (b.annualized_return as number) },
              { title: 'Sharpe', dataIndex: 'sharpe', key: 'sharpe', width: 70, render: fmt2,
                sorter: (a: StrategySummary, b: StrategySummary) => (a.sharpe as number) - (b.sharpe as number) },
              { title: '最大回撤', dataIndex: 'max_drawdown', key: 'mdd', width: 90, render: pct },
              { title: 'Calmar', dataIndex: 'calmar', key: 'calmar', width: 70, render: fmt2,
                sorter: (a: StrategySummary, b: StrategySummary) => (a.calmar as number) - (b.calmar as number) },
              { title: '超额年化', dataIndex: 'excess_annualized_return', key: 'ear', width: 90, render: pct,
                sorter: (a: StrategySummary, b: StrategySummary) => (a.excess_annualized_return as number) - (b.excess_annualized_return as number) },
              { title: '换手(单边年化)', dataIndex: 'turnover', key: 'to', width: 110,
                render: (v: number) => fmt2(annTO(v as number)),
                sorter: (a: StrategySummary, b: StrategySummary) => annTO(a.turnover as number) - annTO(b.turnover as number) },
            ]}
            size="small" pagination={false} scroll={{ y: 240 }}
          />
        </div>
      )}
    </div>
  );
};

const StatCell: React.FC<{ label: string; value: string }> = ({ label, value }) => (
  <div>
    <Text type="secondary" style={{ fontSize: 11 }}>{label}</Text>
    <div style={{ fontSize: 14, fontWeight: 600, fontFamily: 'var(--font-mono)' }}>{value}</div>
  </div>
);

export default StrategyBacktest;
