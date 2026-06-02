import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Alert, Empty, Segmented, Spin, Table, Tabs, Tag, Typography } from 'antd';
import type { TableColumnsType } from 'antd';
import {
  AreaChartOutlined,
  BarChartOutlined,
  MessageOutlined,
  RadarChartOutlined,
  SettingOutlined,
} from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '../../api/client';

const { Text, Paragraph } = Typography;

type PanelMode = 'config' | 'chat' | 'stats' | 'fullStats';
type ConfigTab = 'factors' | 'assets' | 'styles';
type ChatView = 'input' | 'output';
type StyleScope = 'current' | 'full_period';

interface TrackingPoint {
  date: string;
  strategy_nav: number;
  benchmark_nav: number;
  excess_nav: number;
  is_rebalance: boolean;
}

interface TrackingEventSummary {
  rebalance_date: string;
  asof_date: string;
  effective_start: string;
  effective_end: string;
  factor_count: number;
  holding_count: number;
  asset_allocation: Record<string, number>;
  record_kind?: string;
}

interface TrackingSummary {
  available: boolean;
  reason?: string;
  round: string;
  has_nav?: boolean;
  mode?: 'nav' | 'artifacts';
  series: TrackingPoint[];
  events: TrackingEventSummary[];
  latest_event_date: string;
  metrics: Record<string, number | string>;
  nav_policy: string;
  nav_scope?: 'full' | 'partial' | 'custom' | 'none';
  nav_path?: string;
  metrics_path?: string;
  artifact_summary?: Record<string, number | string | boolean | null>;
}

interface FactorRow {
  code: string;
  name: string;
  category?: string;
  weight: number;
  absolute_return_contribution: number;
  drawdown_contribution: number;
  latest_ic?: number;
}

interface AssetRow {
  symbol: string;
  name?: string;
  industry?: string;
  target_weight: number;
  analysis_weight: number;
  period_return: number;
  absolute_return_contribution: number;
  drawdown_contribution: number;
  factor_signal?: number;
}

interface ChatInputGroup {
  agents: string[];
  content: string;
  prompt_hash?: string;
  prompt_path?: string;
}

interface ChatOutput {
  agent: string;
  response: unknown;
  response_parse_status?: string;
  response_path?: string;
}

interface ChatStage {
  key: string;
  label: string;
  input_groups: ChatInputGroup[];
  outputs: ChatOutput[];
}

interface EventDetail {
  rebalance_date: string;
  asof_date: string;
  effective_start: string;
  effective_end: string;
  asset_allocation: Record<string, number>;
  factor_filter?: string;
  factor_config: FactorRow[];
  factor_totals: Partial<FactorRow>;
  asset_config: AssetRow[];
  asset_totals: Partial<AssetRow>;
  interval_stats: {
    start_date: string;
    end_date: string;
    strategy: Record<string, number>;
    benchmark: Record<string, number>;
    excess: Record<string, number>;
  };
  full_period_stats: {
    start_date: string;
    end_date: string;
    strategy: Record<string, number>;
    benchmark: Record<string, number>;
    excess: Record<string, number>;
  };
  style_tilts: Record<string, number>;
  style_profile?: StyleProfile;
  industry_profile?: IndustryProfile;
  portfolio_build: Record<string, number | string>;
  manager_summary: {
    confidence?: number;
    rationale?: string;
    selected_factors?: string[];
    rejected_factors?: { factor: string; reason: string }[];
  };
  model_chat: ChatStage[];
  paths: Record<string, string>;
}

interface StyleEntity {
  raw: Record<string, number>;
  ratio: Record<string, number>;
}

interface StylePair {
  strategy: StyleEntity;
  benchmark: StyleEntity;
}

interface StyleProfile {
  dimensions: string[];
  labels: Record<string, string>;
  method: string;
  current: StylePair;
  full_period: StylePair;
}

interface IndustrySlice {
  name: string;
  weight: number;
}

interface IndustryPair {
  strategy: IndustrySlice[];
  benchmark: IndustrySlice[];
}

interface IndustryProfile {
  method: string;
  current: IndustryPair;
  full_period: IndustryPair;
}

type PromptChunk =
  | { type: 'text'; content: string }
  | { type: 'json'; title: string; value: unknown; raw: string };

function pct(value?: number, digits = 2): string {
  if (value === undefined || Number.isNaN(value)) return '-';
  return `${(value * 100).toFixed(digits)}%`;
}

function num(value?: number, digits = 4): string {
  if (value === undefined || Number.isNaN(value)) return '-';
  return value.toFixed(digits);
}

function cssVar(name: string, fallback: string): string {
  if (typeof window === 'undefined') return fallback;
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return value || fallback;
}

function panelStyle(extra: React.CSSProperties = {}): React.CSSProperties {
  return {
    background: 'var(--bg-panel)',
    border: '1px solid var(--line)',
    borderRadius: 8,
    ...extra,
  };
}

const MIN_COLUMN_WIDTH = 64;

const NameCell: React.FC<{ primary?: string; secondary?: string }> = ({ primary, secondary }) => (
  <div style={{ minWidth: 0, lineHeight: 1.25 }}>
    <div style={{ fontSize: 12, fontWeight: 600, color: 'var(--text)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
      {primary || secondary || '-'}
    </div>
    {secondary && secondary !== primary ? (
      <div style={{ fontSize: 10, color: 'var(--muted)', fontFamily: 'var(--font-mono)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
        {secondary}
      </div>
    ) : null}
  </div>
);

const ResizableHeaderCell: React.FC<Record<string, any>> = ({
  width,
  onResize,
  children,
  style,
  ...restProps
}) => {
  const startX = useRef(0);
  const startWidth = useRef(0);

  const onMouseDown = (event: React.MouseEvent<HTMLSpanElement>) => {
    event.preventDefault();
    event.stopPropagation();
    startX.current = event.clientX;
    startWidth.current = Number(width) || MIN_COLUMN_WIDTH;

    const onMouseMove = (moveEvent: MouseEvent) => {
      const nextWidth = Math.max(MIN_COLUMN_WIDTH, startWidth.current + moveEvent.clientX - startX.current);
      onResize?.(nextWidth);
    };
    const onMouseUp = () => {
      document.removeEventListener('mousemove', onMouseMove);
      document.removeEventListener('mouseup', onMouseUp);
      document.body.style.cursor = '';
      document.body.style.userSelect = '';
    };
    document.body.style.cursor = 'col-resize';
    document.body.style.userSelect = 'none';
    document.addEventListener('mousemove', onMouseMove);
    document.addEventListener('mouseup', onMouseUp);
  };

  return (
    <th {...restProps} style={{ ...style, width, minWidth: width, position: 'relative' }}>
      {children}
      {width ? (
        <span
          onMouseDown={onMouseDown}
          style={{
            position: 'absolute',
            top: 0,
            right: -3,
            width: 7,
            height: '100%',
            cursor: 'col-resize',
            zIndex: 3,
          }}
        />
      ) : null}
    </th>
  );
};

function columnKey(column: Record<string, any>, fallback: number): string {
  const dataIndex = Array.isArray(column.dataIndex) ? column.dataIndex.join('.') : column.dataIndex;
  return String(column.key || dataIndex || column.title || fallback);
}

function sumColumnWidths(columns: TableColumnsType<any>): number {
  return columns.reduce((acc, column) => acc + Number(column.width || MIN_COLUMN_WIDTH), 0);
}

function clampPanelWidth(width: number, containerWidth: number): number {
  const minRight = 360;
  const minLeft = 460;
  if (!containerWidth) return Math.max(minRight, width);
  const maxRight = Math.max(minRight, containerWidth - minLeft);
  return Math.max(minRight, Math.min(maxRight, width));
}

function compactPieData(data: IndustrySlice[] = [], limit = 9): IndustrySlice[] {
  const sorted = [...data].sort((a, b) => b.weight - a.weight);
  if (sorted.length <= limit) return sorted;
  const head = sorted.slice(0, limit - 1);
  const other = sorted.slice(limit - 1).reduce((acc, item) => acc + item.weight, 0);
  return other > 0 ? [...head, { name: '其他', weight: other }] : head;
}

const JSON_KEY_LABELS: Record<string, string> = {
  agent_roster: '参会名单',
  agents: 'Agent',
  analysis_universe: '分析样本池',
  argument: '本轮主张',
  asof_date: '可见日',
  benchmark: '基准',
  benchmark_weight_matrix: '基准权重矩阵',
  candidate_factor_weights: '候选因子权重',
  candidate_factors: '候选因子',
  committee: '委员会',
  confidence: '置信度',
  continue_discussion: '继续讨论',
  counter_evidence: '反向证据',
  critiques: '互评意见',
  data_gaps: '数据缺口',
  decision_recording: '决策记录要求',
  decision_status: '决策状态',
  defense: '自我辩护',
  evidence: '证据',
  evidence_map: '证据地图',
  factor_count: '因子数量',
  factor_pool: '因子池',
  factor_weight_revision: '因子权重修订',
  factor_weight_suggestion: '因子权重建议',
  factor_weights: '最终因子权重',
  feature_pack_hash: 'Feature Pack Hash',
  feature_pack_path: 'Feature Pack 路径',
  fallback_policy: '失败处理',
  manager: '基金经理',
  manager_decision: '基金经理结论',
  manager_notes: '基金经理备注',
  market_state_keys: '市场状态字段',
  membership_matrix: '成分矩阵',
  mode: '调用模式',
  next_questions_for_manager: '给基金经理的问题',
  next_round_decision: '下一步决策',
  objective: '目标约束',
  point: '评价内容',
  portfolio_constraints: '组合约束',
  preferred_factors: '首选因子',
  provider: '模型提供方',
  rationale: '决策理由',
  rebalance: '调仓规则',
  rebalance_date: '调仓日',
  rejected_factors: '拒绝因子',
  research_dossiers: '研究员档案',
  research_dossiers_assessment: '研究员档案评估',
  research_plan: '研究计划',
  research_question: '研究问题',
  research_stage: '研究阶段',
  researchers: '研究员',
  resource_audit: '资源审计',
  resource_count: '资源数量',
  resource_count_by_type: '资源类型统计',
  resource_manifest_hash: '资源清单 Hash',
  resource_manifest_path: '资源清单路径',
  risk_budget: '风险预算',
  risk_notes: '风险提示',
  risks: '风险',
  round: '轮次',
  rounds: '讨论过程',
  rounds_default: '默认轮次',
  rounds_max: '最大轮次',
  sample_resource_names: '资源样例',
  selected_factors: '入选因子',
  stage: '会议阶段',
  strategy_boundary: '策略边界',
  strategy_code: '策略代码',
  strategy_name: '策略名称',
  strategy_type: '策略类型',
  style_state_assessment: '风格状态判断',
  style_model: '风格模型',
  style_state_keys: '风格状态字段',
  style_tilt_suggestion: '风格倾斜建议',
  style_tilts: '风格倾斜',
  target: '评价对象',
  universe: '样本池',
  view: '观点',
};

function labelForKey(key: string): string {
  return JSON_KEY_LABELS[key] || key.replaceAll('_', ' ');
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function asString(value: unknown): string | undefined {
  return typeof value === 'string' ? value : undefined;
}

function asList(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

function asTextList(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.map((item) => (typeof item === 'string' ? item : JSON.stringify(item))).filter(Boolean);
}

function firstString(...values: unknown[]): string | undefined {
  return values.find((value): value is string => typeof value === 'string' && value.trim().length > 0);
}

function firstPresent(...values: unknown[]): unknown {
  return values.find((value) => {
    if (value === null || value === undefined) return false;
    if (typeof value === 'string') return value.trim().length > 0;
    if (Array.isArray(value)) return value.length > 0;
    if (isRecord(value)) return Object.keys(value).length > 0;
    return true;
  });
}

function numberMap(value: unknown): Record<string, number> {
  if (!isRecord(value)) return {};
  return Object.fromEntries(
    Object.entries(value).filter((entry): entry is [string, number] => typeof entry[1] === 'number' && Number.isFinite(entry[1])),
  );
}

function formatJsonScalar(key: string, value: unknown): string {
  if (value === null || value === undefined) return '未提供';
  if (typeof value === 'boolean') return value ? '是' : '否';
  if (typeof value === 'number') {
    const looksLikeRatio = /(weight|return|drawdown|ratio|confidence|tilt|target|percentile|rate|yield|turnover|excess|tracking_error)/i.test(key);
    return looksLikeRatio && Math.abs(value) <= 1.5 ? pct(value) : num(value, Number.isInteger(value) ? 0 : 4);
  }
  if (typeof value === 'string') return value;
  if (Array.isArray(value)) return `${value.length} 项`;
  if (isRecord(value)) return `${Object.keys(value).length} 个字段`;
  return String(value);
}

function shortText(value?: string, length = 14): string {
  if (!value) return '-';
  return value.length > length ? `${value.slice(0, length)}...` : value;
}

function summarizeText(value?: string, length = 220): string {
  if (!value) return '-';
  return value.length > length ? `${value.slice(0, length)}...` : value;
}

function findBalancedJsonEnd(source: string, start: number): number {
  const first = source[start];
  if (first !== '{' && first !== '[') return -1;
  const stack = [first === '{' ? '}' : ']'];
  let inString = false;
  let escaped = false;
  for (let i = start + 1; i < source.length; i += 1) {
    const char = source[i];
    if (inString) {
      if (escaped) {
        escaped = false;
      } else if (char === '\\') {
        escaped = true;
      } else if (char === '"') {
        inString = false;
      }
      continue;
    }
    if (char === '"') {
      inString = true;
    } else if (char === '{') {
      stack.push('}');
    } else if (char === '[') {
      stack.push(']');
    } else if (char === stack[stack.length - 1]) {
      stack.pop();
      if (!stack.length) return i + 1;
    }
  }
  return -1;
}

function previousPromptLabel(source: string, start: number): { title: string; textEnd: number } | undefined {
  let cursor = start;
  while (cursor > 0 && /\s/.test(source[cursor - 1])) cursor -= 1;
  if (cursor <= 0) return undefined;
  const lineStart = source.lastIndexOf('\n', cursor - 1) + 1;
  const line = source.slice(lineStart, cursor).trim();
  const isLabel = line.length > 0 && line.length <= 160 && (/[：:]$/.test(line) || /JSON/i.test(line));
  if (!isLabel) return undefined;
  return {
    title: line.replace(/[：:]$/, '').trim(),
    textEnd: lineStart,
  };
}

function nextJsonStart(source: string, from: number): number {
  const objectStart = source.indexOf('{', from);
  const arrayStart = source.indexOf('[', from);
  if (objectStart < 0) return arrayStart;
  if (arrayStart < 0) return objectStart;
  return Math.min(objectStart, arrayStart);
}

function extractPromptChunks(content: string): PromptChunk[] {
  const chunks: PromptChunk[] = [];
  let cursor = 0;
  let searchFrom = 0;

  while (searchFrom < content.length) {
    const start = nextJsonStart(content, searchFrom);
    if (start < 0) break;
    const end = findBalancedJsonEnd(content, start);
    if (end < 0) break;
    const raw = content.slice(start, end);
    try {
      const value = JSON.parse(raw);
      const label = previousPromptLabel(content, start);
      const textEnd = label?.textEnd ?? start;
      const text = content.slice(cursor, textEnd).trim();
      if (text) chunks.push({ type: 'text', content: text });
      chunks.push({ type: 'json', title: label?.title || 'JSON 信息', value, raw });
      cursor = end;
      searchFrom = end;
    } catch {
      searchFrom = start + 1;
    }
  }

  const tail = content.slice(cursor).trim();
  if (tail) chunks.push({ type: 'text', content: tail });
  return chunks.length ? chunks : [{ type: 'text', content }];
}

function useElementHeight<T extends HTMLElement>() {
  const ref = useRef<T | null>(null);
  const [height, setHeight] = useState(0);

  useEffect(() => {
    const node = ref.current;
    if (!node) return undefined;
    const update = () => setHeight(node.clientHeight);
    update();
    const observer = new ResizeObserver(update);
    observer.observe(node);
    window.addEventListener('resize', update);
    return () => {
      observer.disconnect();
      window.removeEventListener('resize', update);
    };
  }, []);

  return [ref, height] as const;
}

const StrategyTracking: React.FC<{ strategyKey: string }> = ({ strategyKey }) => {
  const [selectedDate, setSelectedDate] = useState<string>('');
  const [mode, setMode] = useState<PanelMode>('config');
  const [configTab, setConfigTab] = useState<ConfigTab>('factors');
  const [selectedFactor, setSelectedFactor] = useState<string | undefined>();
  const [chatStage, setChatStage] = useState<string>('initial');
  const [chatView, setChatView] = useState<ChatView>('output');
  const trackingRef = useRef<TrackingSummary | undefined>(undefined);
  const lastAutoLatestRef = useRef<string>('');
  const splitRef = useRef<HTMLDivElement | null>(null);
  const chartInstanceRef = useRef<any>(null);
  const [rightPanelWidth, setRightPanelWidth] = useState(520);

  const encodedKey = encodeURIComponent(strategyKey);

  const { data, isLoading, error } = useQuery({
    queryKey: ['strategy-tracking', strategyKey],
    queryFn: () => apiFetch<TrackingSummary>(`/strategy/research-tracking/${encodedKey}`),
    enabled: !!strategyKey,
    refetchInterval: 15000,
  });

  useEffect(() => {
    if (!data?.latest_event_date) return;
    const shouldFollowLatest = !selectedDate || selectedDate === lastAutoLatestRef.current;
    if (shouldFollowLatest) {
      setSelectedDate(data.latest_event_date);
      lastAutoLatestRef.current = data.latest_event_date;
    }
  }, [data?.latest_event_date, selectedDate]);

  useEffect(() => {
    trackingRef.current = data;
  }, [data]);

  useEffect(() => {
    const onResize = () => {
      const width = splitRef.current?.clientWidth || 0;
      if (width) setRightPanelWidth((prev) => clampPanelWidth(prev, width));
      requestAnimationFrame(() => chartInstanceRef.current?.resize?.());
    };
    onResize();
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, []);

  useEffect(() => {
    const frame = requestAnimationFrame(() => chartInstanceRef.current?.resize?.());
    return () => cancelAnimationFrame(frame);
  }, [rightPanelWidth]);

  const { data: detail, isLoading: detailLoading } = useQuery({
    queryKey: ['strategy-tracking-event', strategyKey, selectedDate, selectedFactor],
    queryFn: () => {
      const qs = selectedFactor ? `?factor_code=${encodeURIComponent(selectedFactor)}` : '';
      return apiFetch<EventDetail>(`/strategy/research-tracking/${encodedKey}/event/${encodeURIComponent(selectedDate)}${qs}`);
    },
    enabled: !!strategyKey && !!selectedDate && data?.available !== false,
    refetchInterval: 15000,
  });

  useEffect(() => {
    if (detail?.model_chat?.length && !detail.model_chat.some((s) => s.key === chatStage)) {
      setChatStage(detail.model_chat[0].key);
    }
  }, [detail?.model_chat, chatStage]);

  const selectedEvent = useMemo(
    () => data?.events?.find((it) => it.rebalance_date === selectedDate),
    [data?.events, selectedDate],
  );

  const selectEventByChartDate = (date?: string, snapshot = trackingRef.current) => {
    if (!date || !snapshot?.events?.length) return;
    const events = snapshot.events;
    const exactRebalance = events.find((event) => date === event.rebalance_date);
    const hit = exactRebalance
      || events.find((event) => date >= event.effective_start && date <= event.effective_end)
      || [...events].reverse().find((event) => date >= event.effective_start)
      || events[0];
    if (!hit) return;
    setSelectedDate(hit.rebalance_date);
    setSelectedFactor(undefined);
    setConfigTab('factors');
  };

  const chartOption = useMemo(() => {
    if (!data?.series?.length) return {};
    const text = cssVar('--text', '#122033');
    const muted = cssVar('--muted', '#617289');
    const line = cssVar('--chart-split-line', '#d9d9d9');
    const strategyColor = '#2563eb';
    const benchmarkColor = '#dc2626';
    const excessColor = '#f59e0b';
    const rebalanceColor = '#7c3aed';
    const dates = data.series.map((p) => p.date);
    const markArea = selectedEvent ? [[
      { xAxis: selectedEvent.effective_start, itemStyle: { color: 'rgba(37, 99, 235, 0.08)' } },
      { xAxis: selectedEvent.effective_end },
    ]] : [];

    return {
      animation: false,
      color: [strategyColor, benchmarkColor, excessColor, rebalanceColor],
      tooltip: { trigger: 'axis' },
      legend: {
        top: 0,
        textStyle: { color: text },
        data: ['策略净值', '中证800', '超额净值', '调仓'],
      },
      grid: { left: 48, right: 24, top: 42, bottom: 36 },
      xAxis: {
        type: 'category',
        data: dates,
        boundaryGap: false,
        axisLabel: { color: muted },
        axisLine: { lineStyle: { color: line } },
      },
      yAxis: {
        type: 'value',
        scale: true,
        axisLabel: { color: muted },
        splitLine: { lineStyle: { color: line } },
      },
      series: [
        {
          name: '策略净值',
          type: 'line',
          showSymbol: false,
          data: data.series.map((p) => p.strategy_nav),
          lineStyle: { width: 2, color: strategyColor },
          z: 5,
          markArea: { silent: true, data: markArea },
        },
        {
          name: '中证800',
          type: 'line',
          showSymbol: false,
          data: data.series.map((p) => p.benchmark_nav),
          lineStyle: { width: 1.6, color: benchmarkColor },
          z: 4,
        },
        {
          name: '超额净值',
          type: 'line',
          showSymbol: false,
          data: data.series.map((p) => p.excess_nav),
          lineStyle: { width: 1.6, color: excessColor },
          z: 4,
        },
        {
          name: '调仓',
          type: 'scatter',
          symbolSize: 11,
          z: 20,
          zlevel: 1,
          itemStyle: { color: rebalanceColor, borderColor: '#ffffff', borderWidth: 1 },
          data: data.events.map((event) => {
            const point = data.series.find((p) => p.date === event.rebalance_date);
            return {
              name: event.rebalance_date,
              value: [event.rebalance_date, point?.strategy_nav ?? null],
              rebalance_date: event.rebalance_date,
            };
          }),
        },
      ],
    };
  }, [data?.events, data?.series, selectedEvent]);

  const handleChartReady = (chart: any) => {
    chartInstanceRef.current = chart;
    const zr = chart?.getZr?.();
    if (!zr) return;
    if (chart.__aqhTrackingClickHandler) {
      zr.off('click', chart.__aqhTrackingClickHandler);
    }
    const handler = (event: { offsetX: number; offsetY: number }) => {
      const snapshot = trackingRef.current;
      if (!snapshot?.series?.length) return;
      const point = chart.convertFromPixel({ gridIndex: 0 }, [event.offsetX, event.offsetY]);
      const rawIndex = Array.isArray(point) ? point[0] : point;
      const index = Math.max(0, Math.min(snapshot.series.length - 1, Math.round(Number(rawIndex))));
      const date = snapshot.series[index]?.date;
      selectEventByChartDate(date, snapshot);
    };
    chart.__aqhTrackingClickHandler = handler;
    zr.on('click', handler);
  };

  const handleSplitResizeStart = (event: React.MouseEvent<HTMLDivElement>) => {
    event.preventDefault();
    event.stopPropagation();
    const onMouseMove = (moveEvent: MouseEvent) => {
      const rect = splitRef.current?.getBoundingClientRect();
      if (!rect) return;
      const nextWidth = rect.right - moveEvent.clientX;
      setRightPanelWidth(clampPanelWidth(nextWidth, rect.width));
    };
    const onMouseUp = () => {
      document.removeEventListener('mousemove', onMouseMove);
      document.removeEventListener('mouseup', onMouseUp);
      document.body.style.cursor = '';
      document.body.style.userSelect = '';
    };
    document.body.style.cursor = 'col-resize';
    document.body.style.userSelect = 'none';
    document.addEventListener('mousemove', onMouseMove);
    document.addEventListener('mouseup', onMouseUp);
  };

  if (isLoading) {
    return <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center' }}><Spin /></div>;
  }

  if (error || data?.available === false) {
    return (
      <div style={{ padding: 16 }}>
        <Alert
          type="info"
          showIcon
          message="暂无跟踪适配"
          description={data?.reason || '该研究策略尚未产出可跟踪的净值、ledger 或事件过程。'}
        />
      </div>
    );
  }

  if (!data) return <Empty description="暂无跟踪数据" />;

  const eventInfo = detail || selectedEvent;

  return (
    <div style={{ flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden', minHeight: 0 }}>
      <div style={{ ...panelStyle({ margin: '8px 12px', padding: '8px 12px', flexShrink: 0 }) }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12, minHeight: 38 }}>
          <div style={{ minWidth: 210 }}>
            <Text strong>{eventInfo?.rebalance_date || selectedDate}</Text>
            <Tag color={data.has_nav === false ? 'gold' : 'blue'} style={{ marginLeft: 8 }}>{data.round}</Tag>
            {data.has_nav === false ? <Tag color="orange">仅产物跟踪</Tag> : null}
            {data.nav_scope === 'partial' ? <Tag color="cyan">阶段性 NAV</Tag> : null}
            <Text type="secondary" style={{ marginLeft: 8, fontSize: 12 }}>asof {eventInfo?.asof_date || '-'}</Text>
            <div style={{ color: 'var(--muted)', fontSize: 12, marginTop: 2 }}>
              {eventInfo?.effective_start || '-'} 至 {eventInfo?.effective_end || '-'}
            </div>
          </div>
          <Metric label="股票" value={pct(eventInfo?.asset_allocation?.stock)} />
          <Metric label="债券" value={pct(eventInfo?.asset_allocation?.bond)} />
          <Metric label="现金" value={pct(eventInfo?.asset_allocation?.cash)} />
          <Metric label="其他" value={pct(eventInfo?.asset_allocation?.other)} />
          <div style={{ flex: 1 }} />
          <Segmented
            size="small"
            value={mode}
            onChange={(v) => setMode(v as PanelMode)}
            options={[
              { label: '配置详情', value: 'config', icon: <SettingOutlined /> },
              { label: 'ModelChat', value: 'chat', icon: <MessageOutlined /> },
              { label: '区间统计', value: 'stats', icon: <BarChartOutlined /> },
              { label: '完整统计', value: 'fullStats', icon: <AreaChartOutlined /> },
            ]}
          />
        </div>
      </div>

      <div ref={splitRef} style={{ flex: 1, display: 'flex', padding: '0 12px 12px', overflow: 'hidden', minHeight: 0 }}>
        <div style={{ ...panelStyle({ flex: '1 1 auto', minWidth: 420, padding: 8, display: 'flex', flexDirection: 'column', gap: 8 }) }}>
          {data.has_nav === false ? (
            <Alert
              type="info"
              showIcon
              message="当前轮次尚未产出 NAV replay"
              description="图表使用调仓事件占位线；右侧仍跟踪最新轮次的 feature pack、prompt、committee report、ledger 等产物。"
            />
          ) : null}
          {data.nav_scope === 'partial' ? (
            <Alert
              type="info"
              showIcon
              message="当前显示阶段性 NAV replay"
              description={`已回放至 ${data.metrics?.end_date || data.latest_event_date || '-'}；后续调仓月完成后会继续刷新 ledger 与阶段性 NAV。`}
            />
          ) : null}
          <ReactECharts
            option={chartOption}
            style={{ flex: 1, height: '100%', minHeight: 420 }}
            onChartReady={handleChartReady}
            onEvents={{
              click: (params: { data?: { rebalance_date?: string }; name?: string; value?: unknown[] }) => {
                const date = params?.data?.rebalance_date || params?.name || String(params?.value?.[0] || '');
                selectEventByChartDate(date);
              },
            }}
          />
        </div>
        <div
          onMouseDown={handleSplitResizeStart}
          title="拖动调整图表和事件面板宽度"
          style={{
            flex: '0 0 14px',
            cursor: 'col-resize',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            minHeight: 0,
          }}
        >
          <span style={{ width: 2, height: 48, borderRadius: 2, background: 'var(--line)' }} />
        </div>
        <div style={{ ...panelStyle({ flex: `0 0 ${rightPanelWidth}px`, width: rightPanelWidth, minWidth: 360, display: 'flex', flexDirection: 'column', overflow: 'hidden' }) }}>
          {detailLoading || !detail ? (
            <div style={{ flex: 1, display: 'flex', justifyContent: 'center', alignItems: 'center' }}><Spin /></div>
          ) : (
            <>
              {mode === 'config' && (
                <ConfigPanel
                  detail={detail}
                  configTab={configTab}
                  setConfigTab={setConfigTab}
                  selectedFactor={selectedFactor}
                  setSelectedFactor={setSelectedFactor}
                />
              )}
              {mode === 'chat' && (
                <ModelChatPanel
                  stages={detail.model_chat}
                  chatStage={chatStage}
                  setChatStage={setChatStage}
                  chatView={chatView}
                  setChatView={setChatView}
                />
              )}
              {mode === 'stats' && <StatsPanel detail={detail} />}
              {mode === 'fullStats' && <FullStatsPanel detail={detail} />}
            </>
          )}
        </div>
      </div>
    </div>
  );
};

const Metric: React.FC<{ label: string; value: string }> = ({ label, value }) => (
  <div style={{ minWidth: 66 }}>
    <div style={{ color: 'var(--muted)', fontSize: 11 }}>{label}</div>
    <div style={{ color: 'var(--text)', fontWeight: 600, fontVariantNumeric: 'tabular-nums' }}>{value}</div>
  </div>
);

const ConfigPanel: React.FC<{
  detail: EventDetail;
  configTab: ConfigTab;
  setConfigTab: (tab: ConfigTab) => void;
  selectedFactor?: string;
  setSelectedFactor: (factor?: string) => void;
}> = ({ detail, configTab, setConfigTab, selectedFactor, setSelectedFactor }) => {
  const [factorWidths, setFactorWidths] = useState<Record<string, number>>({
    factor: 230,
    weight: 86,
    absolute_return_contribution: 108,
    drawdown_contribution: 108,
  });
  const [assetWidths, setAssetWidths] = useState<Record<string, number>>({
    asset: 170,
    industry: 110,
    active_weight: 92,
    period_return: 92,
    absolute_return_contribution: 108,
    drawdown_contribution: 108,
  });

  const makeResizable = <T extends object,>(
    columns: TableColumnsType<T>,
    widths: Record<string, number>,
    setWidths: React.Dispatch<React.SetStateAction<Record<string, number>>>,
  ): TableColumnsType<T> => columns.map((column, index) => {
    const key = columnKey(column as Record<string, any>, index);
    const width = widths[key] || Number(column.width) || 120;
    return {
      ...column,
      width,
      onHeaderCell: () => ({
        width,
        onResize: (nextWidth: number) => setWidths((prev) => ({ ...prev, [key]: nextWidth })),
      }),
    };
  }) as TableColumnsType<T>;

  const rawFactorColumns: TableColumnsType<FactorRow> = [
    {
      title: '因子',
      key: 'factor',
      width: factorWidths.factor,
      fixed: 'left',
      render: (_, row) => <NameCell primary={row.name || row.code} secondary={row.code} />,
    },
    { title: '比例', dataIndex: 'weight', key: 'weight', width: factorWidths.weight, sorter: (a, b) => a.weight - b.weight, render: (v) => pct(v) },
    { title: '收益贡献', dataIndex: 'absolute_return_contribution', key: 'absolute_return_contribution', width: factorWidths.absolute_return_contribution, sorter: (a, b) => a.absolute_return_contribution - b.absolute_return_contribution, render: (v) => pct(v) },
    { title: '回撤贡献', dataIndex: 'drawdown_contribution', key: 'drawdown_contribution', width: factorWidths.drawdown_contribution, sorter: (a, b) => a.drawdown_contribution - b.drawdown_contribution, render: (v) => pct(v) },
  ];

  const activeWeightKey = selectedFactor ? 'analysis_weight' : 'target_weight';
  const rawAssetColumns: TableColumnsType<AssetRow> = [
    {
      title: '标的',
      key: 'asset',
      width: assetWidths.asset,
      fixed: 'left',
      render: (_, row) => <NameCell primary={row.name || row.symbol} secondary={row.symbol} />,
    },
    { title: '中信一级', dataIndex: 'industry', key: 'industry', width: assetWidths.industry, sorter: (a, b) => String(a.industry || '').localeCompare(String(b.industry || '')), render: (v) => v || '-' },
    {
      title: selectedFactor ? '穿透权重' : '持仓',
      dataIndex: activeWeightKey,
      key: 'active_weight',
      width: assetWidths.active_weight,
      sorter: (a, b) => (selectedFactor ? a.analysis_weight - b.analysis_weight : a.target_weight - b.target_weight),
      render: (v) => pct(v),
    },
    { title: '区间收益', dataIndex: 'period_return', key: 'period_return', width: assetWidths.period_return, sorter: (a, b) => a.period_return - b.period_return, render: (v) => pct(v) },
    { title: '收益贡献', dataIndex: 'absolute_return_contribution', key: 'absolute_return_contribution', width: assetWidths.absolute_return_contribution, sorter: (a, b) => a.absolute_return_contribution - b.absolute_return_contribution, render: (v) => pct(v) },
    { title: '回撤贡献', dataIndex: 'drawdown_contribution', key: 'drawdown_contribution', width: assetWidths.drawdown_contribution, sorter: (a, b) => a.drawdown_contribution - b.drawdown_contribution, render: (v) => pct(v) },
  ];

  const factorColumns = makeResizable(rawFactorColumns, factorWidths, setFactorWidths);
  const assetColumns = makeResizable(rawAssetColumns, assetWidths, setAssetWidths);
  const factorScrollX = Math.max(620, sumColumnWidths(factorColumns));
  const assetScrollX = Math.max(740, sumColumnWidths(assetColumns));
  const [tableAreaRef, tableAreaHeight] = useElementHeight<HTMLDivElement>();
  const tableBodyY = Math.max(140, tableAreaHeight ? tableAreaHeight - 76 : 260);

  return (
    <>
      <div style={{ padding: '8px 10px 0', flexShrink: 0 }}>
        <Tabs
          size="small"
          activeKey={configTab}
          onChange={(v) => setConfigTab(v as ConfigTab)}
          items={[
            { key: 'factors', label: '因子配置' },
            { key: 'assets', label: '资产配置' },
            { key: 'styles', label: '风格和行业配置', icon: <RadarChartOutlined /> },
          ]}
        />
      </div>
      <div
        ref={tableAreaRef}
        style={{
          flex: 1,
          overflow: 'hidden',
          padding: '0 10px 4px',
          minHeight: 0,
          display: 'flex',
          flexDirection: 'column',
        }}
      >
        {configTab === 'styles' ? (
          <StyleConfigPanel detail={detail} />
        ) : configTab === 'factors' ? (
          <Table<FactorRow>
            rowKey="code"
            size="small"
            components={{ header: { cell: ResizableHeaderCell } }}
            tableLayout="fixed"
            style={{ flex: 1, minHeight: 0 }}
            columns={factorColumns}
            dataSource={detail.factor_config}
            pagination={false}
            scroll={{ x: factorScrollX, y: tableBodyY }}
            onRow={(row) => ({
              onClick: () => {
                setSelectedFactor(row.code);
                setConfigTab('assets');
              },
              style: { cursor: 'pointer' },
            })}
            summary={() => (
              <Table.Summary fixed>
                <Table.Summary.Row>
                  <Table.Summary.Cell index={0}>整体</Table.Summary.Cell>
                  <Table.Summary.Cell index={1}>{pct(detail.factor_totals.weight)}</Table.Summary.Cell>
                  <Table.Summary.Cell index={2}>{pct(detail.factor_totals.absolute_return_contribution)}</Table.Summary.Cell>
                  <Table.Summary.Cell index={3}>{pct(detail.factor_totals.drawdown_contribution)}</Table.Summary.Cell>
                </Table.Summary.Row>
              </Table.Summary>
            )}
          />
        ) : (
          <Table<AssetRow>
            rowKey="symbol"
            size="small"
            components={{ header: { cell: ResizableHeaderCell } }}
            tableLayout="fixed"
            style={{ flex: 1, minHeight: 0 }}
            columns={assetColumns}
            dataSource={detail.asset_config}
            pagination={false}
            scroll={{ x: assetScrollX, y: tableBodyY }}
            summary={() => (
              <Table.Summary fixed>
                <Table.Summary.Row>
                  <Table.Summary.Cell index={0}>整体</Table.Summary.Cell>
                  <Table.Summary.Cell index={1} />
                  <Table.Summary.Cell index={2}>{pct(selectedFactor ? detail.asset_totals.analysis_weight : detail.asset_totals.target_weight)}</Table.Summary.Cell>
                  <Table.Summary.Cell index={3}>{pct(detail.asset_totals.period_return)}</Table.Summary.Cell>
                  <Table.Summary.Cell index={4}>{pct(detail.asset_totals.absolute_return_contribution)}</Table.Summary.Cell>
                  <Table.Summary.Cell index={5}>{pct(detail.asset_totals.drawdown_contribution)}</Table.Summary.Cell>
                </Table.Summary.Row>
              </Table.Summary>
            )}
          />
        )}
      </div>
    </>
  );
};

const STYLE_KEYS = ['large_cap', 'small_cap', 'growth', 'value'];

const StyleConfigPanel: React.FC<{ detail: EventDetail }> = ({ detail }) => {
  const [scope, setScope] = useState<StyleScope>('current');
  const profile = detail.style_profile;
  const pair = profile?.[scope];
  const industryPair = detail.industry_profile?.[scope];

  if (!profile || !pair) {
    return <Empty description="暂无风格和行业配置" style={{ marginTop: 80 }} />;
  }

  return (
    <div style={{ flex: 1, overflow: 'auto', minHeight: 0, padding: '0 2px 6px' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, marginBottom: 8 }}>
        <Text type="secondary" style={{ fontSize: 12 }}>
          {scope === 'current' ? `${detail.asof_date || detail.rebalance_date} 截面` : `${detail.full_period_stats?.start_date || '-'} 至 ${detail.full_period_stats?.end_date || '-'}`}
        </Text>
        <Segmented
          size="small"
          value={scope}
          onChange={(v) => setScope(v as StyleScope)}
          options={[
            { label: '当期', value: 'current' },
            { label: '全周期', value: 'full_period' },
          ]}
        />
      </div>
      <StyleRadar pair={pair} labels={profile.labels} />
      <StyleRawGrid pair={pair} labels={profile.labels} />
      <Text type="secondary" style={{ display: 'block', fontSize: 11, marginTop: 8 }}>
        {profile.method}
      </Text>
      {industryPair ? (
        <div style={{ marginTop: 12 }}>
          <Text strong>中信行业分布</Text>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 8, marginTop: 8 }}>
            <IndustryPie title="策略" data={industryPair.strategy} />
            <IndustryPie title="基准" data={industryPair.benchmark} />
          </div>
          <Text type="secondary" style={{ display: 'block', fontSize: 11, marginTop: 8 }}>
            {detail.industry_profile?.method}
          </Text>
        </div>
      ) : null}
    </div>
  );
};

const StyleRadar: React.FC<{ pair: StylePair; labels: Record<string, string> }> = ({ pair, labels }) => {
  const text = cssVar('--text', '#122033');
  const muted = cssVar('--muted', '#617289');
  const line = cssVar('--chart-split-line', '#d9d9d9');
  const keys = STYLE_KEYS.filter((key) => labels[key]);
  const option = useMemo(() => ({
    animation: false,
    color: ['#2563eb', '#dc2626'],
    tooltip: {
      valueFormatter: (value: number) => pct(value),
    },
    legend: {
      bottom: 0,
      textStyle: { color: text, fontSize: 11 },
      data: ['策略', '基准'],
    },
    radar: {
      radius: '64%',
      center: ['50%', '46%'],
      splitNumber: 4,
      axisName: { color: muted, fontSize: 11 },
      axisLine: { lineStyle: { color: line } },
      splitLine: { lineStyle: { color: line } },
      splitArea: { areaStyle: { color: ['rgba(37, 99, 235, 0.03)', 'rgba(220, 38, 38, 0.02)'] } },
      indicator: keys.map((key) => ({ name: labels[key], max: 1 })),
    },
    series: [
      {
        type: 'radar',
        data: [
          {
            name: '策略',
            value: keys.map((key) => pair.strategy?.ratio?.[key] || 0),
            areaStyle: { color: 'rgba(37, 99, 235, 0.18)' },
            lineStyle: { width: 2 },
          },
          {
            name: '基准',
            value: keys.map((key) => pair.benchmark?.ratio?.[key] || 0),
            areaStyle: { color: 'rgba(220, 38, 38, 0.12)' },
            lineStyle: { width: 1.6 },
          },
        ],
      },
    ],
  }), [keys, labels, line, muted, pair.benchmark?.ratio, pair.strategy?.ratio, text]);

  return (
    <div style={{ ...panelStyle({ height: 232, padding: 4, marginBottom: 8, background: 'var(--bg-panel-2)' }) }}>
      <ReactECharts option={option} style={{ width: '100%', height: '100%' }} />
    </div>
  );
};

const StyleRawGrid: React.FC<{ pair: StylePair; labels: Record<string, string> }> = ({ pair, labels }) => (
  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, minmax(0, 1fr))', gap: 8 }}>
    {STYLE_KEYS.map((key) => (
      <div key={key} style={{ ...panelStyle({ padding: 8, background: 'var(--bg-panel-2)' }) }}>
        <Text strong style={{ fontSize: 12 }}>{labels[key] || key}</Text>
        <div style={{ marginTop: 6, display: 'grid', gap: 4 }}>
          <SmallStat label="策略比例" value={pct(pair.strategy?.ratio?.[key])} />
          <SmallStat label="基准比例" value={pct(pair.benchmark?.ratio?.[key])} />
          <SmallStat label="策略暴露" value={num(pair.strategy?.raw?.[key], 3)} />
          <SmallStat label="基准暴露" value={num(pair.benchmark?.raw?.[key], 3)} />
        </div>
      </div>
    ))}
  </div>
);

const IndustryPie: React.FC<{ title: string; data: IndustrySlice[] }> = ({ title, data }) => {
  const text = cssVar('--text', '#122033');
  const muted = cssVar('--muted', '#617289');
  const pieData = compactPieData(data);
  const option = useMemo(() => ({
    animation: false,
    title: {
      text: title,
      left: 8,
      top: 4,
      textStyle: { color: text, fontSize: 12, fontWeight: 600 },
    },
    tooltip: {
      trigger: 'item',
      formatter: (params: any) => `${params.name}: ${pct(Number(params.value || 0))}`,
    },
    series: [
      {
        name: title,
        type: 'pie',
        radius: ['34%', '68%'],
        center: ['50%', '54%'],
        minAngle: 3,
        avoidLabelOverlap: true,
        label: {
          color: muted,
          fontSize: 10,
          formatter: (params: any) => `${params.name}\n${pct(Number(params.value || 0), 1)}`,
        },
        labelLine: { length: 8, length2: 4 },
        data: pieData.map((item) => ({ name: item.name, value: item.weight })),
      },
    ],
  }), [muted, pieData, text, title]);

  if (!pieData.length) {
    return <div style={{ ...panelStyle({ height: 220, padding: 8, background: 'var(--bg-panel-2)' }) }}><Empty description={`${title}暂无行业分布`} /></div>;
  }
  return (
    <div style={{ ...panelStyle({ height: 220, padding: 4, background: 'var(--bg-panel-2)' }) }}>
      <ReactECharts option={option} style={{ width: '100%', height: '100%' }} />
    </div>
  );
};

const PromptTextBlock: React.FC<{ text: string }> = ({ text }) => (
  <div style={{ whiteSpace: 'pre-wrap', fontSize: 12, lineHeight: 1.6, color: 'var(--text)' }}>
    {text}
  </div>
);

const DetailSection: React.FC<{ title: string; children: React.ReactNode; extra?: React.ReactNode }> = ({ title, children, extra }) => (
  <div style={{ borderTop: '1px solid var(--line)', paddingTop: 9, marginTop: 9 }}>
    <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6 }}>
      <Text strong style={{ fontSize: 12 }}>{title}</Text>
      {extra}
    </div>
    {children}
  </div>
);

const FieldGrid: React.FC<{ items: Array<{ label: string; value: React.ReactNode }> }> = ({ items }) => (
  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: 6 }}>
    {items.map((item) => (
      <div key={item.label} style={{ minWidth: 0 }}>
        <div style={{ color: 'var(--muted)', fontSize: 11 }}>{item.label}</div>
        <div style={{ color: 'var(--text)', fontSize: 12, fontVariantNumeric: 'tabular-nums', overflowWrap: 'anywhere' }}>
          {item.value}
        </div>
      </div>
    ))}
  </div>
);

const TagList: React.FC<{ items: unknown; color?: string; limit?: number }> = ({ items, color, limit = 24 }) => {
  const list = Array.isArray(items) ? items : [];
  if (!list.length) return <Text type="secondary" style={{ fontSize: 12 }}>无</Text>;
  const shown = list.slice(0, limit);
  return (
    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5 }}>
      {shown.map((item, idx) => <Tag key={`${String(item)}-${idx}`} color={color}>{String(item)}</Tag>)}
      {list.length > shown.length ? <Tag>+{list.length - shown.length}</Tag> : null}
    </div>
  );
};

const TextList: React.FC<{ items: unknown; limit?: number }> = ({ items, limit = 12 }) => {
  const list = asTextList(items);
  if (!list.length) return <Text type="secondary" style={{ fontSize: 12 }}>无</Text>;
  return (
    <ol style={{ margin: 0, paddingLeft: 18, display: 'grid', gap: 5 }}>
      {list.slice(0, limit).map((item, idx) => (
        <li key={`${item}-${idx}`} style={{ fontSize: 12, lineHeight: 1.5, color: 'var(--text)' }}>{item}</li>
      ))}
      {list.length > limit ? <li style={{ fontSize: 12, color: 'var(--muted)' }}>还有 {list.length - limit} 条未展开</li> : null}
    </ol>
  );
};

const WeightMapView: React.FC<{ title: string; weights: Record<string, number>; limit?: number; percent?: boolean }> = ({
  title,
  weights,
  limit = 30,
  percent = true,
}) => {
  const entries = Object.entries(weights).sort((a, b) => b[1] - a[1]).slice(0, limit);
  if (!entries.length) return null;
  const maxAbs = Math.max(...entries.map(([, value]) => Math.abs(value)), 0.000001);
  return (
    <DetailSection title={title} extra={<Tag>{entries.length} 项</Tag>}>
      <div style={{ display: 'grid', gap: 5 }}>
        {entries.map(([key, value]) => (
          <div key={key} style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) 64px', alignItems: 'center', gap: 8, fontSize: 12 }}>
            <div style={{ minWidth: 0 }}>
              <div style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', color: 'var(--text)', fontFamily: 'var(--font-mono)' }}>{key}</div>
              <div style={{ height: 3, marginTop: 3, background: 'var(--line)', borderRadius: 2, overflow: 'hidden' }}>
                <div style={{ height: '100%', width: `${Math.min(100, Math.abs(value) / maxAbs * 100)}%`, background: value >= 0 ? '#2563eb' : '#dc2626' }} />
              </div>
            </div>
            <Text style={{ textAlign: 'right', fontVariantNumeric: 'tabular-nums' }}>{percent ? pct(value) : num(value, 4)}</Text>
          </div>
        ))}
      </div>
    </DetailSection>
  );
};

const GenericJsonView: React.FC<{ value: unknown; depth?: number }> = ({ value, depth = 0 }) => {
  if (value === null || value === undefined || typeof value !== 'object') {
    return <Text style={{ fontSize: 12 }}>{formatJsonScalar('', value)}</Text>;
  }
  if (Array.isArray(value)) {
    if (value.every((item) => typeof item === 'string' || typeof item === 'number')) {
      return <TagList items={value} />;
    }
    return (
      <div style={{ display: 'grid', gap: 8 }}>
        {value.slice(0, 8).map((item, idx) => (
          <div key={idx} style={{ borderLeft: '2px solid var(--line)', paddingLeft: 8 }}>
            <GenericJsonView value={item} depth={depth + 1} />
          </div>
        ))}
        {value.length > 8 ? <Text type="secondary" style={{ fontSize: 12 }}>还有 {value.length - 8} 项未展开</Text> : null}
      </div>
    );
  }
  const entries = Object.entries(value);
  if (depth > 2) {
    return <Text type="secondary" style={{ fontSize: 12 }}>{entries.length} 个字段</Text>;
  }
  const scalarItems = entries
    .filter(([, item]) => item === null || item === undefined || typeof item !== 'object')
    .map(([key, item]) => ({ label: labelForKey(key), value: formatJsonScalar(key, item) }));
  const complexItems = entries.filter(([, item]) => item !== null && typeof item === 'object');
  return (
    <div style={{ display: 'grid', gap: 8 }}>
      {scalarItems.length ? <FieldGrid items={scalarItems} /> : null}
      {complexItems.map(([key, item]) => (
        <div key={key}>
          <Text strong style={{ fontSize: 12 }}>{labelForKey(key)}</Text>
          <div style={{ marginTop: 5 }}>
            <GenericJsonView value={item} depth={depth + 1} />
          </div>
        </div>
      ))}
    </div>
  );
};

const FeaturePackSummary: React.FC<{ value: unknown }> = ({ value }) => {
  const root = isRecord(value) ? value : {};
  const boundary = isRecord(root.strategy_boundary) ? root.strategy_boundary : {};
  const committee = isRecord(boundary.committee) ? boundary.committee : {};
  const objective = isRecord(boundary.objective) ? boundary.objective : {};
  const universe = isRecord(boundary.universe) ? boundary.universe : {};
  const factorPool = isRecord(boundary.factor_pool) ? boundary.factor_pool : {};
  const rebalance = isRecord(boundary.rebalance) ? boundary.rebalance : {};
  return (
    <div style={{ display: 'grid', gap: 8 }}>
      <FieldGrid
        items={[
          { label: '可见日', value: formatJsonScalar('asof_date', root.asof_date) },
          { label: '调仓日', value: formatJsonScalar('rebalance_date', root.rebalance_date) },
          { label: '因子数量', value: formatJsonScalar('factor_count', root.factor_count) },
          { label: 'Feature Pack Hash', value: shortText(asString(root.feature_pack_hash), 18) },
          { label: '策略', value: formatJsonScalar('strategy_name', boundary.strategy_name) },
          { label: '类型', value: formatJsonScalar('strategy_type', boundary.strategy_type) },
          { label: '样本池', value: formatJsonScalar('universe', universe.name) },
          { label: '基准', value: formatJsonScalar('benchmark', universe.benchmark) },
          { label: '年化超额目标', value: formatJsonScalar('target_excess_return_annual', objective.target_excess_return_annual) },
          { label: '最大回撤目标', value: formatJsonScalar('target_max_drawdown', objective.target_max_drawdown) },
          { label: '调仓频率', value: formatJsonScalar('frequency', rebalance.frequency) },
          { label: '分析口径', value: formatJsonScalar('analysis_variant', factorPool.analysis_variant) },
        ]}
      />
      <DetailSection title="委员会设置">
        <FieldGrid
          items={[
            { label: 'Provider', value: formatJsonScalar('provider', committee.provider) },
            { label: 'Mode', value: formatJsonScalar('mode', committee.mode) },
            { label: 'Manager', value: formatJsonScalar('manager', committee.manager) },
            { label: '默认/最大轮次', value: `${formatJsonScalar('rounds_default', committee.rounds_default)} / ${formatJsonScalar('rounds_max', committee.rounds_max)}` },
          ]}
        />
        <div style={{ marginTop: 7 }}><TagList items={committee.researchers} color="blue" /></div>
      </DetailSection>
      <DetailSection title="可见输入字段">
        <Text type="secondary" style={{ fontSize: 12 }}>市场状态</Text>
        <div style={{ marginTop: 4, marginBottom: 7 }}><TagList items={root.market_state_keys} /></div>
        <Text type="secondary" style={{ fontSize: 12 }}>风格状态</Text>
        <div style={{ marginTop: 4 }}><TagList items={root.style_state_keys} /></div>
      </DetailSection>
      <Text type="secondary" style={{ fontSize: 11, overflowWrap: 'anywhere' }}>
        {formatJsonScalar('feature_pack_path', root.feature_pack_path)}
      </Text>
    </div>
  );
};

const ResourceManifestSummary: React.FC<{ value: unknown }> = ({ value }) => {
  const root = isRecord(value) ? value : {};
  const counts = isRecord(root.resource_count_by_type) ? root.resource_count_by_type : {};
  return (
    <div style={{ display: 'grid', gap: 8 }}>
      <FieldGrid
        items={[
          { label: '资源总数', value: formatJsonScalar('resource_count', root.resource_count) },
          { label: '资源清单 Hash', value: shortText(asString(root.resource_manifest_hash), 18) },
          ...Object.entries(counts).map(([key, value]) => ({ label: labelForKey(key), value: formatJsonScalar(key, value) })),
        ]}
      />
      <DetailSection title="资源样例">
        <TagList items={root.sample_resource_names} limit={28} />
      </DetailSection>
      <Text type="secondary" style={{ fontSize: 11, overflowWrap: 'anywhere' }}>
        {formatJsonScalar('resource_manifest_path', root.resource_manifest_path)}
      </Text>
    </div>
  );
};

const OutputSchemaSummary: React.FC<{ value: unknown }> = ({ value }) => {
  if (!isRecord(value)) return <GenericJsonView value={value} />;
  return (
    <div style={{ display: 'grid', gap: 6 }}>
      {Object.entries(value).map(([key, sample]) => (
        <div key={key} style={{ display: 'grid', gridTemplateColumns: '112px minmax(0, 1fr)', gap: 8, fontSize: 12 }}>
          <Text type="secondary">{labelForKey(key)}</Text>
          <Text style={{ overflowWrap: 'anywhere' }}>
            {Array.isArray(sample) ? `数组字段，示例: ${sample.length ? formatJsonScalar(key, sample[0]) : '空数组'}` : formatJsonScalar(key, sample)}
          </Text>
        </div>
      ))}
    </div>
  );
};

const CandidateFactorsView: React.FC<{ value: unknown; limit?: number }> = ({ value, limit = 12 }) => {
  const items = asList(value);
  if (!items.length) return <Text type="secondary" style={{ fontSize: 12 }}>无</Text>;
  return (
    <div style={{ display: 'grid', gap: 8 }}>
      {items.slice(0, limit).map((item, idx) => {
        if (!isRecord(item)) {
          return <Tag key={`${String(item)}-${idx}`} color="blue">{String(item)}</Tag>;
        }
        const factor = formatJsonScalar('factor', item.factor);
        const reason = firstString(item.reason, item.role_in_style);
        const evidence = firstPresent(item.evidence, item.evidence_map);
        const risks = firstPresent(item.risks, item.risk_notes);
        return (
          <div key={`${factor}-${idx}`} style={{ borderLeft: '2px solid var(--line)', paddingLeft: 8, display: 'grid', gap: 5 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
              <Text style={{ fontFamily: 'var(--font-mono)', fontSize: 12 }}>{factor}</Text>
              {item.priority !== undefined ? <Tag>优先级 {formatJsonScalar('priority', item.priority)}</Tag> : null}
            </div>
            {reason ? <Text style={{ fontSize: 12, lineHeight: 1.5 }}>{reason}</Text> : null}
            {evidence ? (
              <div>
                <Text type="secondary" style={{ fontSize: 11 }}>证据</Text>
                <TextList items={evidence} limit={3} />
              </div>
            ) : null}
            {risks ? (
              <div>
                <Text type="secondary" style={{ fontSize: 11 }}>风险</Text>
                <TextList items={risks} limit={3} />
              </div>
            ) : null}
          </div>
        );
      })}
      {items.length > limit ? <Text type="secondary" style={{ fontSize: 12 }}>还有 {items.length - limit} 项未展开</Text> : null}
    </div>
  );
};

const EvidenceMapView: React.FC<{ value: unknown; limit?: number }> = ({ value, limit = 8 }) => {
  const items = asList(value);
  if (!items.length) return <Text type="secondary" style={{ fontSize: 12 }}>无</Text>;
  return (
    <div style={{ display: 'grid', gap: 8 }}>
      {items.slice(0, limit).map((item, idx) => {
        if (!isRecord(item)) {
          return <Text key={idx} style={{ fontSize: 12, lineHeight: 1.5 }}>{String(item)}</Text>;
        }
        return (
          <div key={idx} style={{ borderLeft: '2px solid var(--line)', paddingLeft: 8, display: 'grid', gap: 5 }}>
            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
              {item.strength ? <Tag color="blue">{formatJsonScalar('strength', item.strength)}</Tag> : null}
              <Text style={{ fontSize: 12, lineHeight: 1.5 }}>{formatJsonScalar('claim', item.claim)}</Text>
            </div>
            <TextList items={item.evidence} limit={4} />
            {asList(item.counter_evidence).length ? (
              <div>
                <Text type="secondary" style={{ fontSize: 11 }}>反向证据</Text>
                <TextList items={item.counter_evidence} limit={3} />
              </div>
            ) : null}
          </div>
        );
      })}
      {items.length > limit ? <Text type="secondary" style={{ fontSize: 12 }}>还有 {items.length - limit} 条未展开</Text> : null}
    </div>
  );
};

const ResourceAuditView: React.FC<{ value: unknown }> = ({ value }) => {
  if (!isRecord(value)) return <GenericJsonView value={value} />;
  return (
    <div style={{ display: 'grid', gap: 8 }}>
      <DetailSection title="数据缺口"><TextList items={value.data_gaps} limit={12} /></DetailSection>
      <DetailSection title="读取路径"><TextList items={value.read_paths} limit={10} /></DetailSection>
      <DetailSection title="工作区产物"><TextList items={value.workspace_artifacts} limit={10} /></DetailSection>
    </div>
  );
};

const AgentMiniSummary: React.FC<{ item: Record<string, unknown> }> = ({ item }) => {
  const response = isRecord(item.response) ? item.response : item;
  const managerDecision = isRecord(response.manager_decision) ? response.manager_decision : undefined;
  const nextRoundDecision = isRecord(response.next_round_decision) ? response.next_round_decision : undefined;
  const styleAssessment = isRecord(response.style_state_assessment) ? response.style_state_assessment : undefined;
  const resourceAudit = isRecord(response.resource_audit) ? response.resource_audit : undefined;
  const text = firstString(
    response.view,
    response.argument,
    response.defense,
    response.manager_notes,
    response.research_question,
    managerDecision?.rationale,
    nextRoundDecision?.reason,
    styleAssessment?.reason,
  );
  const weights = numberMap(response.factor_weight_suggestion || response.factor_weight_revision || response.factor_weights || response.candidate_factor_weights);
  const role = asString(item.role) || asString(response.researcher) || asString(item.agent) || 'agent';
  const stage = asString(item.stage);
  const evidenceCount = asList(response.evidence).length || asList(response.evidence_map).length;
  const riskCount = asList(response.risk_notes).length + asList(response.rejected_factors).length;
  const gapCount = asList(response.data_gaps).length || asList(resourceAudit?.data_gaps).length;
  return (
    <div style={{ borderLeft: '2px solid var(--line)', paddingLeft: 8, display: 'grid', gap: 5 }}>
      <div style={{ display: 'flex', gap: 5, flexWrap: 'wrap' }}>
        <Tag color="blue">{role}</Tag>
        {stage ? <Tag>{stage}</Tag> : null}
        {item.round !== undefined && item.round !== null ? <Tag>第{String(item.round)}轮</Tag> : null}
      </div>
      <Text style={{ fontSize: 12, lineHeight: 1.5 }}>{summarizeText(text, 260)}</Text>
      {Object.keys(weights).length ? (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
          {Object.entries(weights).sort((a, b) => b[1] - a[1]).slice(0, 8).map(([key, value]) => (
            <Tag key={key}>{key}: {pct(value)}</Tag>
          ))}
        </div>
      ) : null}
      <Text type="secondary" style={{ fontSize: 11 }}>
        证据 {evidenceCount} 条 · 风险/拒绝 {riskCount} 条 · 缺口 {gapCount} 条
      </Text>
    </div>
  );
};

const PromptHistoryView: React.FC<{ value: unknown }> = ({ value }) => {
  const items = asList(value).filter(isRecord);
  if (!items.length) return <GenericJsonView value={value} />;
  return (
    <div style={{ display: 'grid', gap: 9 }}>
      <Text type="secondary" style={{ fontSize: 12 }}>该 prompt 携带了 {items.length} 条历史意见/发言，供当前 agent 参考。</Text>
      {items.map((item, idx) => <AgentMiniSummary key={idx} item={item} />)}
    </div>
  );
};

const ReadableJsonBlock: React.FC<{ title: string; value: unknown }> = ({ title, value }) => {
  const normalized = title.toLowerCase();
  if (normalized.includes('feature_pack_identity')) return <FeaturePackSummary value={value} />;
  if (normalized.includes('resource_manifest_summary')) return <ResourceManifestSummary value={value} />;
  if (normalized.includes('输出 json') || normalized.includes('output json')) return <OutputSchemaSummary value={value} />;
  if (Array.isArray(value) && value.some((item) => isRecord(item) && 'response' in item)) return <PromptHistoryView value={value} />;
  return <GenericJsonView value={value} />;
};

const PromptJsonView: React.FC<{ chunk: Extract<PromptChunk, { type: 'json' }> }> = ({ chunk }) => (
  <DetailSection title={chunk.title}>
    <ReadableJsonBlock title={chunk.title} value={chunk.value} />
  </DetailSection>
);

const PromptView: React.FC<{ content: string }> = ({ content }) => {
  const chunks = useMemo(() => extractPromptChunks(content), [content]);
  return (
    <div style={{ display: 'grid', gap: 8 }}>
      {chunks.map((chunk, idx) => (
        chunk.type === 'text'
          ? <PromptTextBlock key={`text-${idx}`} text={chunk.content} />
          : <PromptJsonView key={`json-${idx}`} chunk={chunk} />
      ))}
    </div>
  );
};

const ResearcherOutputView: React.FC<{ response: Record<string, unknown> }> = ({ response }) => {
  const styleAssessment = isRecord(response.style_state_assessment) ? response.style_state_assessment : undefined;
  const resourceAudit = isRecord(response.resource_audit) ? response.resource_audit : undefined;
  const candidateFactors = firstPresent(response.preferred_factors, response.candidate_factors);
  const viewText = firstString(response.view, styleAssessment?.reason, response.research_question);
  const evidence = firstPresent(response.evidence, response.evidence_map);
  const dataGaps = firstPresent(response.data_gaps, resourceAudit?.data_gaps);
  return (
    <div>
      <FieldGrid
        items={[
          { label: '研究员', value: formatJsonScalar('researcher', response.researcher) },
          { label: '研究阶段', value: formatJsonScalar('research_stage', response.research_stage) },
          { label: '置信度', value: formatJsonScalar('confidence', response.confidence) },
          { label: '风格倾斜建议', value: formatJsonScalar('style_tilt_suggestion', response.style_tilt_suggestion) },
        ]}
      />
      {viewText ? (
        <DetailSection title={response.view ? '观点' : '研究问题/风格判断'}>
          <Paragraph style={{ margin: 0, fontSize: 12, lineHeight: 1.6 }}>{viewText}</Paragraph>
        </DetailSection>
      ) : null}
      {styleAssessment ? (
        <DetailSection title="风格状态判断">
          <GenericJsonView value={styleAssessment} />
        </DetailSection>
      ) : null}
      <DetailSection title="候选/首选因子">
        <CandidateFactorsView value={candidateFactors} />
      </DetailSection>
      <WeightMapView title="因子权重建议" weights={numberMap(response.factor_weight_suggestion)} />
      <DetailSection title="证据地图">
        {asList(response.evidence_map).length ? <EvidenceMapView value={response.evidence_map} /> : <TextList items={evidence} />}
      </DetailSection>
      <DetailSection title="研究计划"><TextList items={response.research_plan} /></DetailSection>
      <DetailSection title="拒绝因子"><RejectedFactorsView value={response.rejected_factors} /></DetailSection>
      <DetailSection title="风险提示"><TextList items={response.risk_notes} /></DetailSection>
      <DetailSection title="数据缺口"><TextList items={dataGaps} /></DetailSection>
      {resourceAudit ? (
        <DetailSection title="资源审计">
          <ResourceAuditView value={resourceAudit} />
        </DetailSection>
      ) : null}
      {asList(response.next_questions_for_manager).length ? (
        <DetailSection title="给基金经理的问题"><TextList items={response.next_questions_for_manager} /></DetailSection>
      ) : null}
    </div>
  );
};

const RoundOutputView: React.FC<{ response: Record<string, unknown> }> = ({ response }) => (
  <div>
    <FieldGrid
      items={[
        { label: '研究员', value: formatJsonScalar('researcher', response.researcher) },
        { label: '轮次', value: formatJsonScalar('round', response.round) },
      ]}
    />
    <DetailSection title="本轮主张">
      <Paragraph style={{ margin: 0, fontSize: 12, lineHeight: 1.6 }}>{formatJsonScalar('argument', response.argument)}</Paragraph>
    </DetailSection>
    <DetailSection title="自我辩护">
      <Paragraph style={{ margin: 0, fontSize: 12, lineHeight: 1.6 }}>{formatJsonScalar('defense', response.defense)}</Paragraph>
    </DetailSection>
    <WeightMapView title="因子权重修订" weights={numberMap(response.factor_weight_revision)} />
    <DetailSection title="互评意见">
      <div style={{ display: 'grid', gap: 7 }}>
        {asList(response.critiques).filter(isRecord).map((item, idx) => (
          <div key={idx} style={{ fontSize: 12, lineHeight: 1.5 }}>
            <Tag>{formatJsonScalar('target', item.target)}</Tag>
            <span>{formatJsonScalar('point', item.point)}</span>
          </div>
        ))}
        {!asList(response.critiques).length ? <Text type="secondary" style={{ fontSize: 12 }}>无</Text> : null}
      </div>
    </DetailSection>
    <DetailSection title="风险提示"><TextList items={response.risk_notes} /></DetailSection>
    <DetailSection title="数据缺口"><TextList items={response.data_gaps} /></DetailSection>
  </div>
);

const RejectedFactorsView: React.FC<{ value: unknown }> = ({ value }) => {
  const items = asList(value).filter(isRecord);
  if (!items.length) return <Text type="secondary" style={{ fontSize: 12 }}>无</Text>;
  return (
    <div style={{ display: 'grid', gap: 6 }}>
      {items.map((item, idx) => (
        <div key={idx} style={{ display: 'grid', gridTemplateColumns: '120px minmax(0, 1fr)', gap: 8, fontSize: 12, lineHeight: 1.45 }}>
          <Text style={{ fontFamily: 'var(--font-mono)' }}>{formatJsonScalar('factor', item.factor)}</Text>
          <Text>{formatJsonScalar('reason', item.reason)}</Text>
        </div>
      ))}
    </div>
  );
};

const ResearchDossierAssessmentView: React.FC<{ value: unknown }> = ({ value }) => {
  const items = asList(value).filter(isRecord);
  if (!items.length) return <Text type="secondary" style={{ fontSize: 12 }}>无</Text>;
  return (
    <div style={{ display: 'grid', gap: 8 }}>
      {items.map((item, idx) => (
        <div key={idx} style={{ borderLeft: '2px solid var(--line)', paddingLeft: 8, display: 'grid', gap: 5 }}>
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
            <Tag color="blue">{formatJsonScalar('researcher', item.researcher)}</Tag>
            {item.sufficient !== undefined ? <Tag color={item.sufficient ? 'green' : 'orange'}>{formatJsonScalar('sufficient', item.sufficient)}</Tag> : null}
          </div>
          <div>
            <Text type="secondary" style={{ fontSize: 11 }}>采纳因子</Text>
            <TagList items={item.accepted_factors} color="green" />
          </div>
          <div>
            <Text type="secondary" style={{ fontSize: 11 }}>关注点</Text>
            <TextList items={item.concerns} limit={6} />
          </div>
        </div>
      ))}
    </div>
  );
};

const ResearchDossierListView: React.FC<{ value: unknown }> = ({ value }) => {
  const items = asList(value).filter(isRecord);
  if (!items.length) return <Text type="secondary" style={{ fontSize: 12 }}>无</Text>;
  return (
    <div style={{ display: 'grid', gap: 10 }}>
      {items.map((item, idx) => (
        <div key={idx} style={{ borderLeft: '2px solid var(--line)', paddingLeft: 8 }}>
          <ResearcherOutputView response={item} />
        </div>
      ))}
    </div>
  );
};

const ManagerOutputView: React.FC<{ response: Record<string, unknown> }> = ({ response }) => {
  const decision = isRecord(response.manager_decision) ? response.manager_decision : response;
  const roster = isRecord(response.agent_roster) ? response.agent_roster : {};
  const nextRoundDecision = isRecord(response.next_round_decision) ? response.next_round_decision : undefined;
  const diagnosticsReview = firstPresent(decision.post_selection_diagnostics_review, response.post_selection_diagnostics_review);
  const selectedFactors = firstPresent(decision.selected_factors, response.selected_factors, response.candidate_factors);
  const rejectedFactors = firstPresent(decision.rejected_factors, response.rejected_factors);
  const dataGaps = firstPresent(decision.data_gaps, response.data_gaps);
  const rationale = firstString(decision.rationale, response.rationale, response.manager_notes, nextRoundDecision?.reason);
  const weights = numberMap(response.factor_weights || decision.factor_weights || response.candidate_factor_weights);
  const styleTilts = numberMap(response.style_tilts || decision.style_tilts);
  const constraints = isRecord(response.portfolio_constraints) ? response.portfolio_constraints : isRecord(decision.portfolio_constraints) ? decision.portfolio_constraints : {};
  const riskBudget = isRecord(response.risk_budget) ? response.risk_budget : isRecord(decision.risk_budget) ? decision.risk_budget : {};
  const initialOpinions = asList(response.initial_opinions).filter(isRecord);
  const rounds = asList(response.rounds).filter(isRecord);
  return (
    <div>
      <FieldGrid
        items={[
          { label: '可见日', value: formatJsonScalar('asof_date', response.asof_date || decision.asof_date) },
          { label: '调仓日', value: formatJsonScalar('rebalance_date', response.rebalance_date || decision.rebalance_date) },
          { label: '置信度', value: formatJsonScalar('confidence', decision.confidence) },
          { label: '决策状态', value: formatJsonScalar('decision_status', response.decision_status || decision.status) },
          { label: '继续讨论', value: formatJsonScalar('continue_discussion', response.continue_discussion) },
          { label: 'Feature Pack Hash', value: shortText(asString(response.feature_pack_hash), 18) },
        ]}
      />
      <DetailSection title="参会名单">
        <FieldGrid items={[{ label: '基金经理', value: formatJsonScalar('manager', roster.manager) }]} />
        <div style={{ marginTop: 6 }}><TagList items={roster.researchers} color="blue" /></div>
      </DetailSection>
      <DetailSection title="基金经理结论">
        <Paragraph style={{ margin: 0, fontSize: 12, lineHeight: 1.6 }}>{rationale || '未提供'}</Paragraph>
      </DetailSection>
      <DetailSection title={response.candidate_factors && !decision.selected_factors ? '候选因子' : '入选因子'}>
        <CandidateFactorsView value={selectedFactors} />
      </DetailSection>
      <WeightMapView title={response.candidate_factor_weights && !decision.factor_weights ? '候选因子权重' : '最终因子权重'} weights={weights} />
      <WeightMapView title="风格倾斜" weights={styleTilts} />
      <DetailSection title="风险预算">
        <GenericJsonView value={riskBudget} />
      </DetailSection>
      <DetailSection title="组合约束">
        <GenericJsonView value={constraints} />
      </DetailSection>
      {nextRoundDecision ? (
        <DetailSection title="下一步决策">
          <GenericJsonView value={nextRoundDecision} />
        </DetailSection>
      ) : null}
      {diagnosticsReview ? (
        <DetailSection title="诊断复核">
          <GenericJsonView value={diagnosticsReview} />
        </DetailSection>
      ) : null}
      <DetailSection title="拒绝因子">
        <RejectedFactorsView value={rejectedFactors} />
      </DetailSection>
      <DetailSection title="数据缺口">
        <TextList items={dataGaps} limit={20} />
      </DetailSection>
      {asList(response.research_dossiers_assessment).length ? (
        <DetailSection title="研究员档案评估" extra={<Tag>{asList(response.research_dossiers_assessment).length} 位研究员</Tag>}>
          <ResearchDossierAssessmentView value={response.research_dossiers_assessment} />
        </DetailSection>
      ) : null}
      {asList(response.research_dossiers).length ? (
        <DetailSection title="研究员档案" extra={<Tag>{asList(response.research_dossiers).length} 位研究员</Tag>}>
          <ResearchDossierListView value={response.research_dossiers} />
        </DetailSection>
      ) : null}
      {initialOpinions.length ? (
        <DetailSection title="初始意见摘要" extra={<Tag>{initialOpinions.length} 位研究员</Tag>}>
          <div style={{ display: 'grid', gap: 9 }}>
            {initialOpinions.map((item, idx) => <AgentMiniSummary key={idx} item={item} />)}
          </div>
        </DetailSection>
      ) : null}
      {rounds.length ? (
        <DetailSection title="讨论过程摘要" extra={<Tag>{rounds.length} 轮</Tag>}>
          <div style={{ display: 'grid', gap: 9 }}>
            {rounds.map((round, idx) => <GenericJsonView key={idx} value={round} />)}
          </div>
        </DetailSection>
      ) : null}
    </div>
  );
};

const AgentOutputView: React.FC<{ output: ChatOutput }> = ({ output }) => {
  if (!isRecord(output.response)) {
    return <Text style={{ fontSize: 12 }}>{formatJsonScalar('response', output.response)}</Text>;
  }
  const response = output.response;
  const isManagerOutput = output.agent === 'manager'
    || 'manager_decision' in response
    || 'manager_notes' in response
    || 'candidate_factor_weights' in response
    || 'decision_status' in response
    || 'next_round_decision' in response;
  const isResearcherOutput = 'researcher' in response
    || 'research_stage' in response
    || 'style_state_assessment' in response
    || ('candidate_factors' in response && 'factor_weight_suggestion' in response);
  if (isManagerOutput) {
    return <ManagerOutputView response={response} />;
  }
  if ('argument' in response || 'factor_weight_revision' in response || 'critiques' in response) {
    return <RoundOutputView response={response} />;
  }
  if (isResearcherOutput || 'view' in response || 'factor_weight_suggestion' in response || 'preferred_factors' in response) {
    return <ResearcherOutputView response={response} />;
  }
  return <ReadableJsonBlock title="输出 JSON" value={response} />;
};

const ModelChatPanel: React.FC<{
  stages: ChatStage[];
  chatStage: string;
  setChatStage: (stage: string) => void;
  chatView: ChatView;
  setChatView: (view: ChatView) => void;
}> = ({ stages, chatStage, setChatStage, chatView, setChatView }) => {
  const active = stages.find((s) => s.key === chatStage) || stages[0];
  if (!active) return <Empty description="暂无会议记录" style={{ marginTop: 80 }} />;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', minHeight: 0, flex: 1 }}>
      <div style={{ padding: '8px 10px 0', flexShrink: 0 }}>
        <Tabs
          size="small"
          activeKey={active.key}
          onChange={setChatStage}
          items={stages.map((s) => ({ key: s.key, label: s.label }))}
        />
        <Segmented
          size="small"
          value={chatView}
          onChange={(v) => setChatView(v as ChatView)}
          options={[
            { label: '输入', value: 'input' },
            { label: '输出', value: 'output' },
          ]}
        />
      </div>
      <div style={{ flex: 1, overflow: 'auto', padding: 10, minHeight: 0 }}>
        {chatView === 'input' ? (
          active.input_groups.map((group, idx) => (
            <div key={`${group.prompt_hash}-${idx}`} style={{ ...panelStyle({ padding: 10, marginBottom: 10, background: 'var(--bg-panel-2)' }) }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 8, flexWrap: 'wrap' }}>
                {group.agents.map((agent) => <Tag key={agent}>{agent}</Tag>)}
                <Text type="secondary" style={{ fontSize: 11 }}>{group.prompt_hash?.slice(0, 12)}</Text>
                {group.prompt_path ? <Text type="secondary" style={{ fontSize: 11, overflowWrap: 'anywhere' }}>{group.prompt_path}</Text> : null}
              </div>
              <PromptView content={group.content} />
            </div>
          ))
        ) : (
          active.outputs.map((output) => (
            <div key={`${active.key}-${output.agent}`} style={{ ...panelStyle({ padding: 10, marginBottom: 10, background: 'var(--bg-panel-2)' }) }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 8, flexWrap: 'wrap' }}>
                <Tag color="blue">{output.agent}</Tag>
                <Tag>{output.response_parse_status}</Tag>
                {output.response_path ? <Text type="secondary" style={{ fontSize: 11, overflowWrap: 'anywhere' }}>{output.response_path}</Text> : null}
              </div>
              <AgentOutputView output={output} />
            </div>
          ))
        )}
      </div>
    </div>
  );
};

const StatsPanel: React.FC<{ detail: EventDetail }> = ({ detail }) => (
  <div style={{ flex: 1, overflow: 'auto', padding: 12 }}>
    <Text type="secondary" style={{ display: 'block', fontSize: 12, marginBottom: 8 }}>
      {detail.interval_stats.start_date} 至 {detail.interval_stats.end_date}
    </Text>
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, minmax(0, 1fr))', gap: 8, marginBottom: 12 }}>
      <StatsBlock title="策略" stats={detail.interval_stats.strategy} />
      <StatsBlock title="基准" stats={detail.interval_stats.benchmark} />
      <StatsBlock title="超额" stats={detail.interval_stats.excess} />
    </div>
    <div style={{ ...panelStyle({ padding: 10 }) }}>
      <Text strong>Manager</Text>
      <Paragraph style={{ marginTop: 8, fontSize: 12 }}>{detail.manager_summary.rationale || '-'}</Paragraph>
      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
        {(detail.manager_summary.selected_factors || []).map((factor) => <Tag key={factor}>{factor}</Tag>)}
      </div>
    </div>
  </div>
);

const FullStatsPanel: React.FC<{ detail: EventDetail }> = ({ detail }) => {
  const fullPair = detail.style_profile?.full_period;
  return (
    <div style={{ flex: 1, overflow: 'auto', padding: 12 }}>
      <Text type="secondary" style={{ display: 'block', fontSize: 12, marginBottom: 8 }}>
        {detail.full_period_stats.start_date} 至 {detail.full_period_stats.end_date}
      </Text>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, minmax(0, 1fr))', gap: 8, marginBottom: 12 }}>
        <StatsBlock title="策略" stats={detail.full_period_stats.strategy} />
        <StatsBlock title="基准" stats={detail.full_period_stats.benchmark} />
        <StatsBlock title="超额" stats={detail.full_period_stats.excess} />
      </div>
      {fullPair && detail.style_profile ? (
        <div style={{ marginBottom: 12 }}>
          <Text strong>全周期风格</Text>
          <div style={{ marginTop: 8 }}>
            <StyleRadar pair={fullPair} labels={detail.style_profile.labels} />
          </div>
        </div>
      ) : null}
      <div style={{ ...panelStyle({ padding: 10 }) }}>
        <Text strong>组合约束</Text>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginTop: 8 }}>
          {Object.entries(detail.portfolio_build || {}).map(([key, value]) => (
            <Tag key={key}>{key}: {typeof value === 'number' ? num(value, 4) : String(value)}</Tag>
          ))}
        </div>
      </div>
    </div>
  );
};

const StatsBlock: React.FC<{ title: string; stats: Record<string, number> }> = ({ title, stats }) => (
  <div style={{ ...panelStyle({ padding: 10, background: 'var(--bg-panel-2)' }) }}>
    <Text strong>{title}</Text>
    <div style={{ marginTop: 8, display: 'grid', gap: 5 }}>
      <SmallStat label="收益" value={pct(stats.period_return)} />
      <SmallStat label="回撤" value={pct(stats.max_drawdown)} />
      <SmallStat label="波动" value={pct(stats.annual_vol)} />
      <SmallStat label="交易日" value={String(stats.n_days ?? '-')} />
    </div>
  </div>
);

const SmallStat: React.FC<{ label: string; value: string }> = ({ label, value }) => (
  <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, fontSize: 12 }}>
    <Text type="secondary">{label}</Text>
    <Text style={{ fontVariantNumeric: 'tabular-nums' }}>{value}</Text>
  </div>
);

export default StrategyTracking;
