import React, { useMemo, useState } from 'react';
import {
  Alert,
  Button,
  Card,
  Col,
  Collapse,
  Descriptions,
  Empty,
  Progress,
  Row,
  Select,
  Space,
  Spin,
  Statistic,
  Table,
  Tabs,
  Tag,
  Typography,
} from 'antd';
import { ReloadOutlined } from '@ant-design/icons';
import Highcharts from 'highcharts';
import { HighchartsReact } from 'highcharts-react-official';
import { useQuery } from '@tanstack/react-query';
import dayjs from 'dayjs';
import { apiFetch } from '../../../api/client';
import { getChartTokens } from '../../../components/charts/chart-tokens';
import { useThemeStore } from '../../../stores/themeStore';
import UiErrorBoundary from '../../../components/shared/UiErrorBoundary';
import AgentMarketResearchTrainingMonitorV4 from './AgentMarketResearchTrainingMonitorV4';

const { Paragraph, Text, Title } = Typography;

interface MonitorMeta {
  monitor_schema_version?: string;
  runtime_generation?: 'v3' | 'v2';
  snapshot_ts: string;
  last_activity_at: string;
  last_activity_age_seconds: number;
  runtime_health: string;
  runtime_health_reason: string;
  runtime_timeout_seconds: number;
  checkpoint_kind: string;
  checkpoint_schema: string;
  identity_hash: string;
  config_hash: string | null;
  dataset_hash: string | null;
  saved_at: string | null;
  model: string;
  models?: Record<string, { model: string; reasoning_effort: string }>;
  embedding_model: string;
  embedding_dimension: number;
  spec_version: string | null;
  topology: string;
  run_mode?: string;
}

interface MonitorProgress {
  status: string;
  epoch: number;
  phase: string;
  train_completed: number;
  train_total: number;
  validation_completed: number;
  validation_total: number;
  inference_completed: number;
  inference_total: number;
  nominal_epoch_calls: number;
  successful_nodes: number;
  active_nodes: number;
  actual_attempts: number;
  settled_attempts: number;
  attempt_success_rate: number | null;
  prompt_patches: number;
  attempted_prompt_patches: number;
  activation_recoveries: number;
  best_epoch: number | null;
  best_validation_score: number | null;
  patience: number;
  current_window: string | null;
  current_barrier: string;
  current_barrier_stage?: string;
  current_barrier_direction?: string;
  current_barrier_done: number;
  current_barrier_total: number;
  loss_ready_windows: number;
}

interface MonitorWindow {
  id: string;
  group: string;
  status: string;
  progress: number;
  detail: string;
}

interface MonitorNode {
  id: string;
  operator: string;
  stage?: string;
  status: string;
  attempts: number;
  contract_errors: number;
  timeouts: number;
  success_seconds: number | null;
  last_started_at: string | null;
}

interface MonitorRole {
  role: string;
  ledgers: number;
  attempts: number;
  success: number;
  contract_errors: number;
  timeouts: number;
  started: number;
}

interface MonitorOutcome {
  label: string;
  count: number;
  kind: string;
}

interface MonitorError {
  label: string;
  count: number;
}

interface MonitorWindowAttempts {
  window: string;
  status: string;
  semantic_attempts: number;
  generation_attempts: number;
  backward_attempts: number;
  actual_attempts: number;
  nominal_nodes: number;
  stage_attempts?: Record<string, number>;
}

interface TrainingLossPoint {
  phase: 'train' | 'validation';
  window_id: string;
  target_month: string;
  total: number | null;
  semantic_mse: number | null;
  semantic_distance: number | null;
  semantic_cosine: number | null;
  residual: number | null;
  correlation: number | null;
  l_alpha?: number | null;
  l_reaction?: number | null;
  l_diversity?: number | null;
  logic_distance?: number | null;
  evidence_distance?: number | null;
  style_distance?: number | null;
  representation_distances?: Record<string, number | null>;
  beta_marginal_improvement?: number | null;
  beta_responsibility_entropy?: number | null;
  beta_responsibility?: number[];
  matrices?: {
    alpha_original?: number[][];
    alpha_residual?: number[][];
    beta_original?: number[][];
    beta_residual?: number[][];
  };
  residual_count: number;
  alpha_matrix: number[][];
  beta_matrix: number[][];
  alpha_mean: number | null;
  beta_mean: number | null;
  prompt_start_hash: string | null;
  prompt_end_hash: string | null;
  applied_patch_count: number;
}

interface TrainingLossEpoch {
  epoch: number;
  verdict: string | null;
  validation_score: number | null;
  patience_after: number | null;
  train: TrainingLossPoint[];
  validation: TrainingLossPoint[];
  train_mean_total: number | null;
  validation_mean_total: number | null;
}

interface PromptCheckpoint {
  label: string;
  epoch: number;
  window: string | null;
  hash: string | null;
  applied_patch_count: number;
}

interface PromptRecovery {
  epoch: number;
  phase: string;
  window_id: string;
  reason: string;
  removed_rules: number;
  nodes: string[];
  context_hash_before: string | null;
  context_hash_after: string | null;
}

interface MonitorPrompt {
  initial_hash: string | null;
  current_hash: string | null;
  current_hash_source?: string | null;
  runtime_context_hash?: string | null;
  runtime_context_hash_source?: string | null;
  projection_context_hash?: string | null;
  context_identity?: string;
  nodes_source?: string;
  checkpoints: PromptCheckpoint[];
  recoveries: PromptRecovery[];
  effective_patch_count: number;
  attempted_patch_count: number;
  expected_node_count?: number;
  deferred_patch_count?: number;
  rejected_patch_count?: number;
  nodes?: Array<{
    node_id: string;
    node_kind: string;
    operator_id: string | null;
    prompt_hash: string | null;
    learned_rule_count: number;
  }>;
  gate?: {
    operation: string;
    min_support_atoms: number;
    min_support_documents: number;
    cross_topic_policy: string;
    validation_mode: string;
  };
}

interface HeadText {
  head_index: number;
  head_label: string;
  node_id: string;
  alpha_text: string;
  beta_text: string;
  semantic_node_ids: string[];
  evidence_refs: string[];
  invalidation_conditions: string[];
  unresolved_residual: string[];
  output_hash: string | null;
}

interface LedgerCallAttempt {
  attempt: number | null;
  status: string | null;
  started_at: string | null;
  ended_at: string | null;
  wall_time_ms: number | null;
  activation_hash: string | null;
  response_hash: string | null;
  stdout_hash: string | null;
  event_ledger_hash: string | null;
  event_ledger_path: string | null;
  sandbox_audit_hash: string | null;
  usage: Record<string, number>;
  command_event_count: number;
  mcp_event_count: number;
}

interface LedgerCallCommand {
  attempt: number | null;
  event_id: string | null;
  cwd: string | null;
  exit_code: number | null;
  command: string;
  stdout_hash: string | null;
}

interface LedgerCallDataAccess {
  logical_table: string | null;
  input_path: string | null;
  access_mode: string | null;
  pit_upper_bound: string | null;
  row_count: number | null;
  payload_hash: string | null;
}

interface LedgerCall {
  stage: string;
  stage_label: string;
  direction: 'forward' | 'backward';
  node_id: string;
  call_id: string | null;
  model: string | null;
  model_role: string | null;
  reasoning_effort: string | null;
  cli_version: string | null;
  expected_schema: string | null;
  last_status: string;
  has_success: boolean;
  attempt_count: number;
  ledger_relpath: string;
  hashes: Record<string, string | null>;
  terminal_error: Record<string, unknown> | null;
  attempts: LedgerCallAttempt[];
  commands: LedgerCallCommand[];
  data_access: LedgerCallDataAccess[];
  sandbox_audit: Record<string, unknown>;
  usage_total: Record<string, number>;
}

interface LedgerStageSummary {
  stage: string;
  stage_label: string;
  calls: number;
  attempts: number;
  success: number;
}

interface ReplayWindow {
  key: string;
  epoch: number;
  phase: string;
  window_id: string;
  target_month: string;
  label: string;
  payload_persisted: boolean;
  output_kind: string;
  ledger_count: number;
  attempt_count: number;
  success_count: number;
}

interface HeadTextSnapshot {
  output_kind?: 'v2_heads' | 'v3_alpha_beta' | 'v3_ledger_only';
  payload_persisted?: boolean;
  payload_absence_reason?: string;
  run_identity?: string;
  ledger_calls?: LedgerCall[];
  stage_summary?: LedgerStageSummary[];
  usage_total?: Record<string, number>;
  epoch: number;
  phase: string;
  window_id: string;
  trace_hash: string | null;
  prompt_start_hash: string | null;
  prompt_end_hash: string | null;
  alpha_correlation_matrix: number[][];
  beta_correlation_matrix: number[][];
  heads: HeadText[];
  alpha_reports?: AlphaReport[];
  beta_conflicts?: BetaConflict[];
  beta_node_id?: string | null;
  beta_output_hash?: string | null;
  fusion?: {
    source_block_count: number | null;
    duplicate_count: number | null;
    retained_count: number | null;
    truncated_count: number | null;
    visible_payload_hash: string | null;
    sidecar_hash: string | null;
  };
  matrices?: Record<string, number[][]>;
  reaction?: {
    beta_marginal_improvement: number | null;
    beta_responsibility_entropy: number | null;
    beta_responsibility: number[];
  } | null;
}

interface AlphaReport {
  report_index: number;
  report_label: string;
  node_id: string;
  report_text: string;
  evidence_refs: string[];
  causal_refs: string[];
  conflict_refs: string[];
  anonymous_block_refs: string[];
  claim_attribution: Array<Record<string, unknown>>;
  invalidation_conditions: string[];
  unresolved_questions: string[];
  output_hash: string | null;
}

interface BetaConflict {
  conflict_index: number;
  conflict_label: string;
  conflict_id: string | null;
  conflict_text: string | null;
  force_a: string | null;
  force_b: string | null;
  binding_constraint: string | null;
  transmission_path: string | null;
  horizon: string | null;
  invalidation_conditions: string[];
  uncertainty: string | null;
  alpha_claim_refs: string[];
}

interface SemanticWindowOption {
  key: string;
  label: string;
  epoch: number;
  phase: string;
  windowId: string;
  payloadPersisted: boolean;
  outputKind: string;
  ledgerCount: number;
  point: TrainingLossPoint | null;
}

interface TrainingMonitorSnapshot {
  meta: MonitorMeta;
  progress: MonitorProgress;
  windows: MonitorWindow[];
  replay_windows?: ReplayWindow[];
  current_nodes: MonitorNode[];
  roles: MonitorRole[];
  outcomes: MonitorOutcome[];
  errors: MonitorError[];
  window_attempts: MonitorWindowAttempts[];
  epochs: TrainingLossEpoch[];
  prompt: MonitorPrompt;
  semantic_mse?: {
    unit: string;
    assignment: string;
    formula: string;
    cosine_relation: string;
  };
  error_classes?: Array<{ kind: string; count: number }>;
  topology?: {
    forward: TopologyStage[];
    backward: TopologyStage[];
    forward_calls: number;
    backward_calls: number;
    train_window_calls: number;
    inference_window_calls: number;
  };
  state_machine?: {
    current: string;
    human_gate: string;
    steps: Array<{ status: string; state: string }>;
    acceptance_checks?: Array<{ name: string; status: string }>;
  };
  loss_contract?: {
    formula: string;
    weights: Record<string, number>;
    alpha_views?: string[];
    reaction?: string;
    diversity?: string;
  };
}

interface TopologyStage {
  key: string;
  label: string;
  count: number;
  barrier: string;
  deterministic: boolean;
}

interface PromptCatalogAgent {
  agent_index: number;
  direction: 'forward' | 'backward';
  stage: string;
  node_id: string;
  node_kind: string;
  operator_id: string | null;
  template_id: string;
  prompt_hash: string;
  declared_prompt_hash: string;
  actual_system_prompt_hash: string | null;
  identity_status: string;
  identity_reason?: string;
  source: string;
  learned_rule_count: number;
  shared_template_group: string;
}

interface PromptCatalogTemplate {
  template_id: string;
  prompt_hash: string;
  prompt_text: string;
  prompt_chars: number;
  source: string;
}

interface PromptCatalogSnapshot {
  schema_version: string;
  runtime_generation: 'v3';
  run_identity: string;
  checkpoint_kind: string;
  checkpoint_path_available: boolean;
  runtime_config_hash: string | null;
  projection_config_hash: string;
  config_identity: string;
  runtime_agents_profile_hash: string | null;
  projection_agents_profile_hash: string;
  profile_identity: string;
  runtime_prompt_context_hash?: string | null;
  runtime_prompt_context_hash_source?: string | null;
  projection_prompt_context_hash?: string;
  prompt_context_identity?: string;
  identity_summary?: Record<string, number>;
  ledger_verified_count?: number;
  ledger_mismatch_count?: number;
  drift_attribution?: string;
  drift_attribution_reason?: string;
  projection_source: string;
  forward_count: number;
  backward_count: number;
  agent_count: number;
  unique_template_count: number;
  agents: PromptCatalogAgent[];
  templates: PromptCatalogTemplate[];
}

interface Props {
  researchKey: string;
  onShowV4?: () => void;
}

type MetricKey = keyof Pick<
  TrainingLossPoint,
  | 'total'
  | 'residual'
  | 'correlation'
  | 'semantic_distance'
  | 'l_alpha'
  | 'l_reaction'
  | 'l_diversity'
  | 'logic_distance'
  | 'evidence_distance'
  | 'style_distance'
>;

interface MetricSpec {
  key: MetricKey;
  label: string;
  description: string;
}

const V2_METRICS: MetricSpec[] = [
  { key: 'total', label: 'Total Loss', description: 'Semantic + Residual + Correlation（权重均为 1）' },
  { key: 'residual', label: 'Residual', description: 'atom 到最近生成头的平均 cosine distance' },
  { key: 'correlation', label: 'Correlation', description: 'α / β 头语义相关性的正交惩罚' },
  { key: 'semantic_distance', label: 'Semantic distance（1−cos）', description: '等于 embedding_dimension / 2 × raw Semantic MSE' },
];

const V3_LOSS_METRICS: MetricSpec[] = [
  { key: 'total', label: 'L_total', description: 'L_alpha + L_r + L_div，三项等权' },
  { key: 'l_alpha', label: 'L_alpha', description: '四表征距离的等权精度损失' },
  { key: 'l_reaction', label: 'L_r', description: '非负 simplex Alpha/Beta 联合反应残差' },
  { key: 'l_diversity', label: 'L_div', description: '残差化低相关 + Beta 责任熵防坍缩' },
];

const V3_REPRESENTATION_METRICS: MetricSpec[] = [
  { key: 'semantic_distance', label: '语义距离', description: '完整报告语义逼近' },
  { key: 'logic_distance', label: '逻辑距离', description: '因果边、完整链与失效条件' },
  { key: 'evidence_distance', label: '证据距离', description: '参考数据与证据覆盖' },
  { key: 'style_distance', label: '文风距离', description: '确定性风格向量逼近' },
];

const metricValue = (point: TrainingLossPoint, metric: MetricKey): number | null => {
  const value = point[metric];
  return typeof value === 'number' ? value : null;
};

const average = (values: Array<number | null | undefined>) => {
  const finite = values.filter((value): value is number => typeof value === 'number' && Number.isFinite(value));
  return finite.length ? finite.reduce((sum, value) => sum + value, 0) / finite.length : null;
};

const percent = (value: number, total: number) => (total ? 100 * value / total : 0);

const shortHash = (value?: string | null) => (
  value ? `${value.slice(0, 10)}…${value.slice(-8)}` : '—'
);

// 窗口下拉直接标注正文是否落盘, 避免选中 ledger-only 窗口后误以为产物丢失。
const windowSelectOptions = (windows: SemanticWindowOption[]) => windows.map((item) => ({
  value: item.key,
  label: (
    <Space size={4}>
      <span>{item.label}</span>
      {!item.payloadPersisted && <Tag style={{ margin: 0 }}>仅账本 {item.ledgerCount}</Tag>}
    </Space>
  ),
}));

const statusColor = (status: string): string => {
  if (['COMPLETE', 'SUCCESS', 'PASS', 'ACCEPTED', 'ACTIVE', 'MEASURED', 'WORKING', 'PREFORMAL_READY', 'LEDGER_VERIFIED', 'CHECKPOINT_EXACT', 'DETERMINISTIC_PROJECTION', 'MATCH', 'NONE'].includes(status)) return 'success';
  if (['RUNNING', 'RETRYING', 'CHECKPOINTING', 'PRELIMINARY', 'CURRENT'].includes(status)) return 'processing';
  if (['STALE', 'EXHAUSTED', 'BLOCKED', 'STALE_OR_INTERRUPTED', 'IDLE_OR_INTERRUPTED', 'CHECKPOINT_HASH_MISMATCH', 'PROFILE_DRIFT'].includes(status)) return 'error';
  if (['SKIPPED', 'PENDING', 'UNMEASURED', 'UNVERIFIED', 'PROJECTED_UNVERIFIED'].includes(status)) return 'default';
  return 'warning';
};

const promptIdentityLabel = (status: string): string => ({
  LEDGER_VERIFIED: 'Ledger 已验证',
  CHECKPOINT_EXACT: 'Checkpoint 精确恢复',
  DETERMINISTIC_PROJECTION: '配置一致的确定性投影',
  PROJECTED_CONFIG_DRIFT: '当前配置投影（存在漂移）',
  PROJECTED_UNVERIFIED: '未验证投影',
  RUNTIME_HASH_MISMATCH: 'Prompt 已变更（账本 hash 不一致）',
  CHECKPOINT_HASH_MISMATCH: 'Checkpoint Hash 不一致',
}[status] || status);

const driftAttributionLabel = (value?: string): string => ({
  NONE: '无漂移',
  CONFIG_DRIFT: '配置漂移',
  CAPABILITY_PROFILE_DRIFT: '能力画像漂移',
  NODE_TEMPLATE_DRIFT: '节点模板漂移',
  PROMPT_SOURCE_DRIFT: 'Prompt 渲染源整体漂移',
  UNVERIFIED: '不可判定',
}[value || ''] || value || '—');

const contextIdentityLabel = (value?: string): string => ({
  MATCH: '与运行一致',
  PROMPT_CONTEXT_DRIFT: '与运行不一致',
  UNVERIFIED: '不可判定',
}[value || ''] || value || '—');

// nodes / hash 的事实来源: checkpoint 才是训练态原文, 其余为当前配置的确定性投影。
const promptSourceLabel = (value?: string | null): string => ({
  checkpoint_prompt_state: 'checkpoint 训练态',
  runtime_resolved_config: 'manifest 固化配置投影',
  current_config_v3: '当前 config_v3.yaml 投影',
  unavailable: '不可确证',
}[value || ''] || value || '—');

const latestEpochWithLoss = (epochs: TrainingLossEpoch[]) => (
  [...epochs].reverse().find((epoch) => epoch.train.length > 0) || null
);

const sortedMonths = (epochs: TrainingLossEpoch[]) => Array.from(new Set(
  epochs.flatMap((epoch) => epoch.train.map((point) => point.target_month)),
)).sort();

const chartBase = (tokens: ReturnType<typeof getChartTokens>): Highcharts.Options => ({
  chart: { height: 260, backgroundColor: 'transparent', animation: false, spacing: [12, 12, 8, 8] },
  credits: { enabled: false },
  title: { text: undefined },
  xAxis: {
    lineColor: tokens.axisLine,
    tickColor: tokens.axisLine,
    labels: { style: { color: tokens.muted, fontSize: '10px' } },
  },
  yAxis: {
    title: { text: undefined },
    gridLineColor: tokens.splitLine,
    labels: { style: { color: tokens.muted, fontSize: '10px' } },
  },
  legend: {
    itemStyle: { color: tokens.text, fontWeight: 'normal' },
    itemHoverStyle: { color: tokens.text },
  },
  tooltip: {
    shared: true,
    valueDecimals: 6,
    backgroundColor: tokens.bg,
    borderColor: tokens.axisLine,
    style: { color: tokens.text },
  },
  plotOptions: {
    series: {
      animation: false,
      connectNulls: false,
      lineWidth: 2,
      marker: { enabled: true, radius: 3 },
      states: { inactive: { opacity: 1 } },
    },
  },
});

const CorrelationMatrix: React.FC<{ matrix: number[][]; label: string; prefix?: string }> = ({
  matrix,
  label,
  prefix = 'H',
}) => {
  if (!matrix.length) return <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={`${label} 暂无矩阵`} />;
  return (
    <div style={{ overflowX: 'auto' }}>
      <Text type="secondary">{label}</Text>
      <table style={{ width: '100%', marginTop: 8, borderCollapse: 'collapse', textAlign: 'center' }}>
        <thead>
          <tr><th />{matrix.map((_, index) => <th key={index}>{prefix}{index + 1}</th>)}</tr>
        </thead>
        <tbody>
          {matrix.map((row, rowIndex) => (
            <tr key={rowIndex}>
              <th>{prefix}{rowIndex + 1}</th>
              {row.map((value, columnIndex) => (
                <td
                  key={columnIndex}
                  style={{
                    padding: '9px 6px',
                    border: '1px solid var(--line)',
                    background: rowIndex === columnIndex
                      ? 'var(--surface-subtle)'
                      : `color-mix(in srgb, ${value < 0 ? 'var(--danger)' : 'var(--accent)'} ${Math.min(42, Math.round(Math.abs(value) * 42))}%, transparent)`,
                    fontVariantNumeric: 'tabular-nums',
                  }}
                >
                  {value.toFixed(3)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
};

const HeadTextAudit: React.FC<{
  snapshot: HeadTextSnapshot;
  kind: 'alpha' | 'beta';
  matrix: number[][];
}> = ({ snapshot, kind, matrix }) => {
  const textKey = kind === 'alpha' ? 'alpha_text' : 'beta_text';
  return (
    <Collapse
      size="small"
      defaultActiveKey={snapshot.heads[0] ? [snapshot.heads[0].node_id] : []}
      items={snapshot.heads.map((head, index) => {
        const peerValues = (matrix[index] || []).filter((_, column) => column !== index);
        const peerMean = average(peerValues);
        return {
          key: head.node_id,
          label: (
            <Space size={[6, 4]} wrap>
              <Tag color="blue" style={{ margin: 0 }}>{head.head_label}</Tag>
              <Text code>{head.node_id}</Text>
              <Text type="secondary">
                与其他头平均相关性 {peerMean == null ? '—' : peerMean.toFixed(4)}
              </Text>
            </Space>
          ),
          children: (
            <div>
              <Paragraph
                style={{
                  whiteSpace: 'pre-wrap',
                  overflowWrap: 'anywhere',
                  lineHeight: 1.75,
                  marginBottom: 14,
                }}
              >
                {head[textKey]}
              </Paragraph>
              <Descriptions size="small" column={1} bordered>
                <Descriptions.Item label="语义节点">
                  <Space size={[4, 4]} wrap>
                    {head.semantic_node_ids.map((node) => <Tag key={node}>{node}</Tag>)}
                  </Space>
                </Descriptions.Item>
                <Descriptions.Item label="输出哈希">
                  <Text code copyable>{head.output_hash || '—'}</Text>
                </Descriptions.Item>
              </Descriptions>
              <details style={{ marginTop: 12 }}>
                <summary style={{ cursor: 'pointer' }}>证据引用（{head.evidence_refs.length}）</summary>
                <ul style={{ paddingLeft: 22, overflowWrap: 'anywhere' }}>
                  {head.evidence_refs.map((item, itemIndex) => <li key={`${itemIndex}-${item}`}>{item}</li>)}
                </ul>
              </details>
              <details style={{ marginTop: 8 }}>
                <summary style={{ cursor: 'pointer' }}>失效条件（{head.invalidation_conditions.length}）</summary>
                <ul style={{ paddingLeft: 22, overflowWrap: 'anywhere' }}>
                  {head.invalidation_conditions.map((item, itemIndex) => <li key={`${itemIndex}-${item}`}>{item}</li>)}
                </ul>
              </details>
              <details style={{ marginTop: 8 }}>
                <summary style={{ cursor: 'pointer' }}>未解决残差（{head.unresolved_residual.length}）</summary>
                <ul style={{ paddingLeft: 22, overflowWrap: 'anywhere' }}>
                  {head.unresolved_residual.map((item, itemIndex) => <li key={`${itemIndex}-${item}`}>{item}</li>)}
                </ul>
              </details>
            </div>
          ),
        };
      })}
    />
  );
};

const ReferenceTags: React.FC<{ label: string; values: string[] }> = ({ label, values }) => (
  <Descriptions.Item label={`${label}（${values.length}）`}>
    <Space size={[4, 4]} wrap>
      {values.length ? values.map((value) => <Tag key={value}>{value}</Tag>) : <Text type="secondary">—</Text>}
    </Space>
  </Descriptions.Item>
);

const PromptAgentCatalog: React.FC<{ snapshot: PromptCatalogSnapshot }> = ({ snapshot }) => {
  const templateById = new Map(snapshot.templates.map((item) => [item.template_id, item]));
  const verifiedCount = snapshot.agents.filter((agent) => (
    ['LEDGER_VERIFIED', 'CHECKPOINT_EXACT', 'DETERMINISTIC_PROJECTION'].includes(agent.identity_status)
  )).length;

  const directionCard = (direction: 'forward' | 'backward', title: string) => {
    const agents = snapshot.agents.filter((agent) => agent.direction === direction);
    return (
      <Card
        size="small"
        title={`${title}（${agents.length}/13）`}
        extra={<Tag color={direction === 'forward' ? 'blue' : 'purple'}>{direction.toUpperCase()}</Tag>}
      >
        <Collapse
          size="small"
          items={agents.map((agent) => {
            const template = templateById.get(agent.template_id);
            return {
              key: `${agent.direction}-${agent.agent_index}-${agent.node_id}`,
              label: (
                <Space size={[6, 4]} wrap>
                  <Tag color={direction === 'forward' ? 'blue' : 'purple'} style={{ margin: 0 }}>
                    Agent {String(agent.agent_index).padStart(2, '0')}
                  </Tag>
                  <Text code>{agent.node_id}</Text>
                  <Tag>{agent.stage}</Tag>
                  {agent.operator_id && <Tag color="cyan">{agent.operator_id}</Tag>}
                  <Tag color={statusColor(agent.identity_status)}>
                    {promptIdentityLabel(agent.identity_status)}
                  </Tag>
                </Space>
              ),
              children: template ? (
                <div>
                  {agent.identity_reason && (
                    <Alert
                      type={['LEDGER_VERIFIED', 'CHECKPOINT_EXACT', 'DETERMINISTIC_PROJECTION'].includes(agent.identity_status) ? 'info' : 'warning'}
                      showIcon
                      style={{ marginBottom: 12 }}
                      message={promptIdentityLabel(agent.identity_status)}
                      description={agent.identity_reason}
                    />
                  )}
                  <Descriptions size="small" bordered column={{ xs: 1, md: 2 }}>
                    <Descriptions.Item label="节点类型">{agent.node_kind}</Descriptions.Item>
                    <Descriptions.Item label="Prompt 来源"><Text code>{agent.source}</Text></Descriptions.Item>
                    <Descriptions.Item label="共享模板组"><Text code>{agent.shared_template_group}</Text></Descriptions.Item>
                    <Descriptions.Item label="已学习规则">{agent.learned_rule_count}</Descriptions.Item>
                    <Descriptions.Item label="计算 Prompt Hash">
                      <Text code copyable>{agent.prompt_hash}</Text>
                    </Descriptions.Item>
                    <Descriptions.Item label="声明 Prompt Hash">
                      <Text code copyable>{agent.declared_prompt_hash}</Text>
                    </Descriptions.Item>
                    <Descriptions.Item label="运行 Ledger Hash" span={2}>
                      {agent.actual_system_prompt_hash
                        ? <Text code copyable>{agent.actual_system_prompt_hash}</Text>
                        : <Text type="secondary">未持久化；不能据此声称历史运行时精确一致</Text>}
                    </Descriptions.Item>
                    <Descriptions.Item label="模板">
                      <Text code>{template.template_id}</Text>
                    </Descriptions.Item>
                    <Descriptions.Item label="长度">{template.prompt_chars.toLocaleString()} chars</Descriptions.Item>
                  </Descriptions>
                  <Paragraph
                    copyable={{ text: template.prompt_text }}
                    style={{
                      whiteSpace: 'pre-wrap',
                      overflowWrap: 'anywhere',
                      fontFamily: 'var(--font-mono)',
                      lineHeight: 1.65,
                      margin: '14px 0 0',
                      padding: 14,
                      maxHeight: 560,
                      overflow: 'auto',
                      border: '1px solid var(--line)',
                      borderRadius: 6,
                      background: 'var(--surface-subtle)',
                    }}
                  >
                    {template.prompt_text}
                  </Paragraph>
                </div>
              ) : (
                <Alert type="error" showIcon message={`模板 ${agent.template_id} 不存在`} />
              ),
            };
          })}
        />
      </Card>
    );
  };

  const drift = snapshot.drift_attribution || 'UNVERIFIED';
  const hasDrift = drift !== 'NONE';
  const identitySummary = snapshot.identity_summary || {};
  return (
    <div>
      <Alert
        type={hasDrift ? 'warning' : 'success'}
        showIcon
        message={hasDrift
          ? `Prompt 身份漂移归因：${driftAttributionLabel(drift)}`
          : '26 个 Agent 系统 Prompt 与运行账本一致'}
        description={hasDrift
          ? (
            <div>
              <Paragraph style={{ marginBottom: 6 }}>
                {snapshot.drift_attribution_reason
                  || '页面展示的 Prompt 由当前配置投影得到，与本次运行使用的 Prompt 不完全相同。'}
              </Paragraph>
              <Paragraph type="secondary" style={{ marginBottom: 0 }}>
                这不是页面故障，也不代表训练失败：hash 不一致只说明「当前渲染 ≠ 运行时渲染」。
                逐节点以身份标签为准，只有 Ledger 已验证、Checkpoint 精确恢复或配置一致的确定性投影可当作可复现事实。
              </Paragraph>
            </div>
          )
          : 'Forward 13 个节点与 Backward 13 个节点逐项展示。Backward 的当窗数据、loss 和节点状态属于调用输入，不重复写入这里展示的系统 Prompt。'}
      />
      <Row gutter={[12, 12]} style={{ marginTop: 12, marginBottom: 16 }}>
        <Col xs={12} md={6}><Card size="small"><Statistic title="Agent" value={snapshot.agent_count} suffix="/ 26" /></Card></Col>
        <Col xs={12} md={6}><Card size="small"><Statistic title="Forward / Backward" value={`${snapshot.forward_count} / ${snapshot.backward_count}`} /></Card></Col>
        <Col xs={12} md={6}><Card size="small"><Statistic title="唯一 Prompt 模板" value={snapshot.unique_template_count} /></Card></Col>
        <Col xs={12} md={6}><Card size="small"><Statistic title="精确或可复现" value={verifiedCount} suffix={`/ ${snapshot.agent_count}`} /></Card></Col>
      </Row>
      {Object.keys(identitySummary).length > 0 && (
        <Space size={[6, 6]} wrap style={{ marginBottom: 16 }}>
          {Object.entries(identitySummary)
            .sort((left, right) => right[1] - left[1])
            .map(([status, count]) => (
              <Tag key={status} color={statusColor(status)}>{promptIdentityLabel(status)} × {count}</Tag>
            ))}
        </Space>
      )}
      <Descriptions size="small" bordered column={{ xs: 1, md: 2 }} style={{ marginBottom: 16 }}>
        <Descriptions.Item label="Checkpoint">{snapshot.checkpoint_kind}</Descriptions.Item>
        <Descriptions.Item label="投影来源"><Text code>{snapshot.projection_source}</Text></Descriptions.Item>
        <Descriptions.Item label="配置身份">
          <Tag color={statusColor(snapshot.config_identity)}>{snapshot.config_identity}</Tag>
          <Text code title={snapshot.runtime_config_hash || ''}>{shortHash(snapshot.runtime_config_hash)}</Text>
          <Text type="secondary"> → </Text>
          <Text code title={snapshot.projection_config_hash}>{shortHash(snapshot.projection_config_hash)}</Text>
        </Descriptions.Item>
        <Descriptions.Item label="Agent Profile 身份">
          <Tag color={statusColor(snapshot.profile_identity)}>{snapshot.profile_identity}</Tag>
        </Descriptions.Item>
        <Descriptions.Item label="Prompt Context 身份" span={2}>
          <Space size={[6, 4]} wrap>
            <Tag color={statusColor(snapshot.prompt_context_identity || 'UNVERIFIED')}>
              {contextIdentityLabel(snapshot.prompt_context_identity)}
            </Tag>
            <Text type="secondary">运行</Text>
            <Text code title={snapshot.runtime_prompt_context_hash || ''}>{shortHash(snapshot.runtime_prompt_context_hash)}</Text>
            <Text type="secondary">→ 当前投影</Text>
            <Text code title={snapshot.projection_prompt_context_hash || ''}>{shortHash(snapshot.projection_prompt_context_hash)}</Text>
          </Space>
        </Descriptions.Item>
        <Descriptions.Item label="运行侧 Context 来源" span={2}>
          {snapshot.runtime_prompt_context_hash_source
            ? <Text code>{snapshot.runtime_prompt_context_hash_source}</Text>
            : <Text type="secondary">本次运行没有落盘 prompt context hash，无法与投影对照</Text>}
        </Descriptions.Item>
        <Descriptions.Item label="账本可确证 / 不一致">
          {snapshot.ledger_verified_count ?? 0} / {snapshot.ledger_mismatch_count ?? 0}
        </Descriptions.Item>
        <Descriptions.Item label="漂移归因">
          <Tag color={statusColor(drift)}>{driftAttributionLabel(drift)}</Tag>
        </Descriptions.Item>
      </Descriptions>
      <Row gutter={[16, 16]}>
        <Col xs={24} xl={12}>{directionCard('forward', 'Forward Agent Prompt')}</Col>
        <Col xs={24} xl={12}>{directionCard('backward', 'Backward Agent Prompt')}</Col>
      </Row>
    </div>
  );
};

const LedgerOnlyOutputAudit: React.FC<{ snapshot: HeadTextSnapshot }> = ({ snapshot }) => {
  const calls = snapshot.ledger_calls || [];
  const stages = snapshot.stage_summary || [];
  const usage = snapshot.usage_total || {};
  return (
    <div>
      <Alert
        type="warning"
        showIcon
        message="该窗口正文未持久化，只能回放调用账本"
        description={snapshot.payload_absence_reason
          || '当前 runner 只落盘 hash-only 调用账本；下方内容全部来自账本与 sandbox 审计，不含模型输出正文。'}
      />
      <Row gutter={[12, 12]} style={{ marginTop: 12 }}>
        <Col xs={12} md={6}><Card size="small"><Statistic title="调用账本" value={calls.length} /></Card></Col>
        <Col xs={12} md={6}><Card size="small"><Statistic title="成功调用" value={calls.filter((call) => call.has_success).length} suffix={`/ ${calls.length}`} /></Card></Col>
        <Col xs={12} md={6}><Card size="small"><Statistic title="输入 token" value={usage.input_tokens ?? 0} /></Card></Col>
        <Col xs={12} md={6}><Card size="small"><Statistic title="输出 token" value={usage.output_tokens ?? 0} /></Card></Col>
      </Row>
      {stages.length > 0 && (
        <Card size="small" title="阶段进度（按账本统计）" style={{ marginTop: 12 }}>
          <Table
            size="small"
            rowKey="stage"
            pagination={false}
            dataSource={stages}
            columns={[
              { title: '阶段', dataIndex: 'stage_label' },
              { title: '调用', dataIndex: 'calls', align: 'right' },
              { title: '尝试', dataIndex: 'attempts', align: 'right' },
              {
                title: '成功',
                dataIndex: 'success',
                align: 'right',
                render: (value: number, row: LedgerStageSummary) => (
                  <Tag color={value === row.calls ? 'success' : 'processing'}>{value} / {row.calls}</Tag>
                ),
              },
            ]}
          />
        </Card>
      )}
      <Title level={5} style={{ marginTop: 18 }}>逐调用账本事实（{calls.length}）</Title>
      <Collapse
        size="small"
        items={calls.map((call) => ({
          key: `${call.stage}-${call.node_id}`,
          label: (
            <Space size={[6, 4]} wrap>
              <Tag color={call.direction === 'forward' ? 'blue' : 'purple'} style={{ margin: 0 }}>{call.stage_label}</Tag>
              <Text code>{call.node_id}</Text>
              <Tag color={statusColor(call.last_status.toUpperCase())}>{call.last_status}</Tag>
              <Text type="secondary">尝试 {call.attempt_count} · 命令 {call.commands.length} · 取数 {call.data_access.length}</Text>
            </Space>
          ),
          children: (
            <div>
              {call.terminal_error && (
                <Alert
                  type="error"
                  showIcon
                  style={{ marginBottom: 12 }}
                  message="该调用以 fail-closed 终态结束"
                  description={<Text code style={{ whiteSpace: 'pre-wrap' }}>{JSON.stringify(call.terminal_error, null, 2)}</Text>}
                />
              )}
              <Descriptions size="small" bordered column={{ xs: 1, md: 2 }}>
                <Descriptions.Item label="模型">{call.model || '—'}</Descriptions.Item>
                <Descriptions.Item label="角色 / 强度">{call.model_role || '—'} / {call.reasoning_effort || '—'}</Descriptions.Item>
                <Descriptions.Item label="期望 schema"><Text code>{call.expected_schema || '—'}</Text></Descriptions.Item>
                <Descriptions.Item label="CLI 版本">{call.cli_version || '—'}</Descriptions.Item>
                <Descriptions.Item label="账本路径" span={2}><Text code copyable>{call.ledger_relpath}</Text></Descriptions.Item>
              </Descriptions>
              <Card size="small" title="契约哈希" style={{ marginTop: 12 }}>
                <Descriptions size="small" column={1}>
                  {Object.entries(call.hashes).map(([key, value]) => (
                    <Descriptions.Item key={key} label={key}>
                      {value ? <Text code copyable title={value}>{shortHash(value)}</Text> : <Text type="secondary">—</Text>}
                    </Descriptions.Item>
                  ))}
                </Descriptions>
              </Card>
              {call.attempts.length > 0 && (
                <Card size="small" title={`尝试记录（${call.attempts.length}）`} style={{ marginTop: 12 }}>
                  <Table
                    size="small"
                    rowKey={(row) => `${row.attempt}-${row.started_at}`}
                    pagination={false}
                    dataSource={call.attempts}
                    columns={[
                      { title: '#', dataIndex: 'attempt', width: 46 },
                      { title: '状态', dataIndex: 'status', render: (value: string | null) => <Tag color={statusColor(String(value || '').toUpperCase())}>{value || '—'}</Tag> },
                      { title: '耗时', dataIndex: 'wall_time_ms', align: 'right', render: (value: number | null) => (value == null ? '—' : `${(value / 1000).toFixed(1)}s`) },
                      { title: '开始', dataIndex: 'started_at', render: (value: string | null) => (value ? dayjs(value).format('MM-DD HH:mm:ss') : '—') },
                      { title: '响应哈希', dataIndex: 'response_hash', render: (value: string | null) => <Text code>{shortHash(value)}</Text> },
                      { title: '命令 / MCP', render: (_: unknown, row: LedgerCallAttempt) => `${row.command_event_count} / ${row.mcp_event_count}` },
                    ]}
                  />
                </Card>
              )}
              {call.data_access.length > 0 && (
                <Card size="small" title={`PIT 取数审计（${call.data_access.length}）`} style={{ marginTop: 12 }}>
                  <Table
                    size="small"
                    rowKey={(row) => `${row.logical_table}-${row.input_path}-${row.payload_hash}`}
                    pagination={{ pageSize: 8, size: 'small' }}
                    dataSource={call.data_access}
                    columns={[
                      { title: '逻辑表', dataIndex: 'logical_table' },
                      { title: 'PIT 上界', dataIndex: 'pit_upper_bound' },
                      { title: '行数', dataIndex: 'row_count', align: 'right' },
                      { title: '路径', dataIndex: 'input_path', render: (value: string | null) => <Text code>{value || '—'}</Text> },
                    ]}
                  />
                </Card>
              )}
              {call.commands.length > 0 && (
                <Card size="small" title={`沙箱命令（${call.commands.length}）`} style={{ marginTop: 12 }}>
                  <Table
                    size="small"
                    rowKey={(row) => `${row.attempt}-${row.event_id}`}
                    pagination={{ pageSize: 6, size: 'small' }}
                    dataSource={call.commands}
                    columns={[
                      { title: '#', dataIndex: 'attempt', width: 46 },
                      { title: 'exit', dataIndex: 'exit_code', width: 60, align: 'right' },
                      {
                        title: '命令',
                        dataIndex: 'command',
                        render: (value: string) => (
                          <Text code style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{value}</Text>
                        ),
                      },
                    ]}
                  />
                </Card>
              )}
              {Object.keys(call.sandbox_audit).length > 0 && (
                <Card size="small" title="Sandbox 审计" style={{ marginTop: 12 }}>
                  <Descriptions size="small" column={{ xs: 1, md: 2 }}>
                    {Object.entries(call.sandbox_audit).map(([key, value]) => (
                      <Descriptions.Item key={key} label={key}>
                        <Text code style={{ overflowWrap: 'anywhere' }}>
                          {typeof value === 'string' && value.length > 24 ? shortHash(value) : String(value)}
                        </Text>
                      </Descriptions.Item>
                    ))}
                  </Descriptions>
                </Card>
              )}
            </div>
          ),
        }))}
      />
    </div>
  );
};

const V3OutputAudit: React.FC<{ snapshot: HeadTextSnapshot }> = ({ snapshot }) => {
  const reports = snapshot.alpha_reports || [];
  const conflicts = snapshot.beta_conflicts || [];
  return (
    <div>
      <Alert
        type="info"
        showIcon
        message="V3 不再预定义四个 Alpha 角色"
        description="A1–A4 只是当窗匿名完整报告的审计顺序；Beta 读取全部四篇报告并动态抽象恰好四个核心矛盾。"
      />
      {snapshot.fusion && (
        <Row gutter={[12, 12]} style={{ marginTop: 12 }}>
          <Col xs={12} md={6}><Card size="small"><Statistic title="Fusion 输入块" value={snapshot.fusion.source_block_count ?? 0} /></Card></Col>
          <Col xs={12} md={6}><Card size="small"><Statistic title="去重" value={snapshot.fusion.duplicate_count ?? 0} /></Card></Col>
          <Col xs={12} md={6}><Card size="small"><Statistic title="保留" value={snapshot.fusion.retained_count ?? 0} /></Card></Col>
          <Col xs={12} md={6}><Card size="small"><Statistic title="截断" value={snapshot.fusion.truncated_count ?? 0} /></Card></Col>
        </Row>
      )}
      <Title level={5} style={{ marginTop: 18 }}>四篇 Alpha 完整报告</Title>
      <Collapse
        size="small"
        defaultActiveKey={reports[0] ? [reports[0].node_id] : []}
        items={reports.map((report) => ({
          key: report.node_id,
          label: <Space wrap><Tag color="blue">{report.report_label}</Tag><Text code>{report.node_id}</Text><Text type="secondary">claims {report.claim_attribution.length}</Text></Space>,
          children: (
            <div>
              <Paragraph style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', lineHeight: 1.75 }}>{report.report_text}</Paragraph>
              <Descriptions size="small" column={1} bordered>
                <ReferenceTags label="证据" values={report.evidence_refs} />
                <ReferenceTags label="因果" values={report.causal_refs} />
                <ReferenceTags label="矛盾" values={report.conflict_refs} />
                <ReferenceTags label="匿名融合块" values={report.anonymous_block_refs} />
                <ReferenceTags label="失效条件" values={report.invalidation_conditions} />
                <ReferenceTags label="未决问题" values={report.unresolved_questions} />
                <Descriptions.Item label="输出哈希"><Text code copyable>{report.output_hash || '—'}</Text></Descriptions.Item>
              </Descriptions>
            </div>
          ),
        }))}
      />
      <Title level={5} style={{ marginTop: 18 }}>Beta 动态核心矛盾（{conflicts.length}/4）</Title>
      <Row gutter={[12, 12]}>
        {conflicts.map((conflict) => (
          <Col xs={24} xl={12} key={conflict.conflict_id || conflict.conflict_label}>
            <Card size="small" title={<Space><Tag color="purple">{conflict.conflict_label}</Tag>{conflict.conflict_text}</Space>}>
              <Descriptions size="small" column={1}>
                <Descriptions.Item label="力量 A">{conflict.force_a || '—'}</Descriptions.Item>
                <Descriptions.Item label="力量 B">{conflict.force_b || '—'}</Descriptions.Item>
                <Descriptions.Item label="约束">{conflict.binding_constraint || '—'}</Descriptions.Item>
                <Descriptions.Item label="传导">{conflict.transmission_path || '—'}</Descriptions.Item>
                <Descriptions.Item label="期限">{conflict.horizon || '—'}</Descriptions.Item>
                <Descriptions.Item label="不确定性">{conflict.uncertainty || '—'}</Descriptions.Item>
                <ReferenceTags label="失效条件" values={conflict.invalidation_conditions} />
                <ReferenceTags label="Alpha claim" values={conflict.alpha_claim_refs} />
              </Descriptions>
            </Card>
          </Col>
        ))}
      </Row>
    </div>
  );
};

const LegacyTrainingMonitor: React.FC<Props> = ({ researchKey, onShowV4 }) => {
  const [activeView, setActiveView] = useState('state');
  const [semanticWindowKey, setSemanticWindowKey] = useState<string>();
  const theme = useThemeStore((state) => state.theme);
  const { data, isLoading, isFetching, error, refetch, dataUpdatedAt } = useQuery({
    queryKey: ['agent-market-research-training-monitor', researchKey],
    queryFn: () => apiFetch<TrainingMonitorSnapshot>(
      `/factor/research-detail/${encodeURIComponent(researchKey)}/training-monitor`,
    ),
    refetchInterval: 30_000,
    refetchIntervalInBackground: true,
  });

  const semanticWindows = useMemo<SemanticWindowOption[]>(() => {
    if (!data) return [];
    const pointByKey = new Map<string, TrainingLossPoint>();
    data.epochs.forEach((epoch) => {
      [...epoch.train, ...epoch.validation].forEach((point) => {
        pointByKey.set(`${epoch.epoch}:${point.phase}:${point.window_id}`, point);
      });
    });
    const replay = data.replay_windows;
    if (replay?.length) {
      return replay.map((row) => ({
        key: row.key,
        label: row.label,
        epoch: row.epoch,
        phase: row.phase,
        windowId: row.window_id,
        payloadPersisted: row.payload_persisted,
        outputKind: row.output_kind,
        ledgerCount: row.ledger_count,
        point: pointByKey.get(row.key) ?? null,
      }));
    }
    return Array.from(pointByKey.entries()).map(([key, point]) => ({
      key,
      label: `E${key.split(':')[0]} · ${point.phase} · ${point.target_month}`,
      epoch: Number(key.split(':')[0]),
      phase: point.phase,
      windowId: point.window_id,
      payloadPersisted: true,
      outputKind: 'v3_alpha_beta',
      ledgerCount: 0,
      point,
    }));
  }, [data]);
  // 默认落在有正文的窗口, 保证 loss / 相关矩阵视图开箱可用; 全为 ledger-only 时才回落到账本窗口。
  const selectedSemanticWindow = (
    semanticWindows.find((item) => item.key === semanticWindowKey)
    || [...semanticWindows].reverse().find((item) => item.payloadPersisted)
    || semanticWindows[semanticWindows.length - 1]
    || null
  );
  const headTextQuery = useQuery({
    queryKey: [
      'agent-market-research-training-head-texts',
      researchKey,
      selectedSemanticWindow?.key,
    ],
    queryFn: () => {
      if (!selectedSemanticWindow) throw new Error('没有可读取的语义窗口');
      const query = new URLSearchParams({
        epoch: String(selectedSemanticWindow.epoch),
        phase: selectedSemanticWindow.phase,
        window_id: selectedSemanticWindow.windowId,
      });
      return apiFetch<HeadTextSnapshot>(
        `/factor/research-detail/${encodeURIComponent(researchKey)}/training-monitor/head-texts?${query}`,
      );
    },
    enabled: Boolean(selectedSemanticWindow),
    staleTime: 5 * 60_000,
  });
  const promptCatalogQuery = useQuery({
    queryKey: ['agent-market-research-training-prompts', researchKey],
    queryFn: () => apiFetch<PromptCatalogSnapshot>(
      `/factor/research-detail/${encodeURIComponent(researchKey)}/training-monitor/prompts`,
    ),
    enabled: data?.meta.runtime_generation === 'v3' && activeView === 'prompt',
    staleTime: 60_000,
  });

  const charts = useMemo(() => {
    if (!data || data.epochs.length === 0) return null;
    const tokens = getChartTokens();
    const palette = tokens.groupPalette.length
      ? tokens.groupPalette
      : [tokens.line, tokens.accent, tokens.bar, tokens.barNegative];
    const months = sortedMonths(data.epochs);
    const epochLabels = data.epochs.map((epoch) => `E${epoch.epoch}`);
    const build = (metrics: MetricSpec[]) => ({
      intra: metrics.map((metric) => {
        const base = chartBase(tokens);
        const series: Highcharts.SeriesOptionsType[] = data.epochs.map((epoch, index) => {
          const points = new Map(epoch.train.map((point) => [point.target_month, point]));
          return {
            type: 'line',
            name: `Epoch ${epoch.epoch}`,
            color: palette[index % palette.length],
            data: months.map((month) => {
              const point = points.get(month);
              return point ? metricValue(point, metric.key) : null;
            }),
          };
        });
        return {
          metric,
          options: {
            ...base,
            xAxis: { ...(base.xAxis as Highcharts.XAxisOptions), categories: months.map((month) => month.slice(2)) },
            legend: { ...base.legend, enabled: data.epochs.length > 1 },
            series,
          } satisfies Highcharts.Options,
        };
      }),
      inter: metrics.map((metric) => {
        const base = chartBase(tokens);
        const series: Highcharts.SeriesOptionsType[] = [
          {
            type: 'line',
            name: 'Train mean',
            color: tokens.line,
            data: data.epochs.map((epoch) => average(epoch.train.map((point) => metricValue(point, metric.key)))),
          },
          {
            type: 'line',
            name: 'Validation mean',
            color: tokens.accent,
            dashStyle: 'ShortDash',
            data: data.epochs.map((epoch) => average(epoch.validation.map((point) => metricValue(point, metric.key)))),
          },
        ];
        return {
          metric,
          options: {
            ...base,
            xAxis: { ...(base.xAxis as Highcharts.XAxisOptions), categories: epochLabels },
            legend: { ...base.legend, enabled: true },
            series,
          } satisfies Highcharts.Options,
        };
      }),
    });
    const isV3 = data.meta.runtime_generation === 'v3';
    return {
      loss: build(isV3 ? V3_LOSS_METRICS : V2_METRICS),
      representations: isV3 ? build(V3_REPRESENTATION_METRICS) : null,
    };
    // theme 变化时重读 CSS chart tokens。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data, theme]);

  if (isLoading) {
    return <div style={{ minHeight: 360, display: 'grid', placeItems: 'center' }}><Spin /></div>;
  }
  if (error) {
    return <div style={{ padding: 16 }}><Alert type="error" showIcon message="训练监控读取失败" description={String(error)} /></div>;
  }
  if (!data) return <Empty description="尚未产生训练运行状态" style={{ marginTop: 72 }} />;

  const isV3 = data.meta.runtime_generation === 'v3';
  const p = data.progress;
  const settledSuccess = p.attempt_success_rate == null ? 0 : 100 * p.attempt_success_rate;
  const latestEpoch = latestEpochWithLoss(data.epochs);
  const firstLoss = latestEpoch?.train[0] || null;
  const latestLoss = latestEpoch?.train[latestEpoch.train.length - 1] || null;
  const delta = (first: number | null | undefined, latest: number | null | undefined) => (
    first != null && latest != null && first !== 0 ? 100 * (latest / first - 1) : null
  );

  const stateView = (
    <div>
      {['STALE_OR_INTERRUPTED', 'IDLE_OR_INTERRUPTED', 'BLOCKED'].includes(data.meta.runtime_health) && (
        <Alert
          type="error"
          showIcon
          style={{ marginBottom: 14 }}
          message={`运行健康状态：${data.meta.runtime_health}`}
          description={`${data.meta.runtime_health_reason}。该判断来自 checkpoint 与调用账本时钟，不会擅自重启训练。`}
        />
      )}
      <Row gutter={[16, 16]}>
        <Col xs={24} lg={12}>
          <Card size="small" title="运行位置">
            <Descriptions size="small" column={1}>
              <Descriptions.Item label="Checkpoint"><Tag color={statusColor(p.status)}>{p.status}</Tag> {data.meta.checkpoint_kind}</Descriptions.Item>
              <Descriptions.Item label="运行健康"><Tag color={statusColor(data.meta.runtime_health)}>{data.meta.runtime_health}</Tag></Descriptions.Item>
              {isV3 && <Descriptions.Item label="运行代际"><Tag color="purple">V3</Tag> {data.meta.run_mode}</Descriptions.Item>}
              <Descriptions.Item label="拓扑">{data.meta.topology}</Descriptions.Item>
              <Descriptions.Item label="当前窗口">{p.current_window || '—'}</Descriptions.Item>
              <Descriptions.Item label="当前 barrier">{p.current_barrier}</Descriptions.Item>
            </Descriptions>
            <Progress percent={percent(p.current_barrier_done, p.current_barrier_total)} size="small" />
          </Card>
        </Col>
        <Col xs={24} lg={12}>
          <Card size="small" title={isV3 ? '模型、门禁与身份' : '年度门禁与身份'}>
            <Descriptions size="small" column={1}>
              <Descriptions.Item label="模型">{data.meta.model} · {data.meta.embedding_model}</Descriptions.Item>
              {isV3 && data.state_machine && (
                <Descriptions.Item label="人工门控">
                  <Tag color={data.state_machine.human_gate === 'NONE' ? 'success' : 'warning'}>{data.state_machine.human_gate}</Tag>
                </Descriptions.Item>
              )}
              <Descriptions.Item label="验证">{p.validation_completed}/{p.validation_total} · best epoch {p.best_epoch ?? '未产生'} · patience {p.patience}</Descriptions.Item>
              <Descriptions.Item label="封版推理">{p.inference_completed}/{p.inference_total}</Descriptions.Item>
              <Descriptions.Item label="最后活动">{dayjs(data.meta.last_activity_at).format('YYYY-MM-DD HH:mm:ss')}（{Math.round(data.meta.last_activity_age_seconds / 60)} 分钟前）</Descriptions.Item>
              <Descriptions.Item label="Identity"><Text code copyable>{data.meta.identity_hash}</Text></Descriptions.Item>
            </Descriptions>
          </Card>
        </Col>
      </Row>
    </div>
  );

  const windowsView = (
    <Table
      size="small"
      rowKey="id"
      pagination={false}
      scroll={{ x: 760 }}
      dataSource={data.windows}
      columns={[
        { title: '窗口', dataIndex: 'id', render: (value: string) => <Text code>{value}</Text> },
        { title: '阶段', dataIndex: 'group', width: 100 },
        { title: '状态', dataIndex: 'status', width: 120, render: (value: string) => <Tag color={statusColor(value)}>{value}</Tag> },
        { title: '进度', dataIndex: 'progress', width: 190, render: (value: number) => <Progress percent={value} size="small" /> },
        { title: '详情', dataIndex: 'detail' },
      ]}
    />
  );

  const topologyLane = (title: string, stages: TopologyStage[]) => (
    <Card size="small" title={title}>
      <Space size={[8, 8]} wrap>
        {stages.map((stage, index) => (
          <React.Fragment key={stage.key}>
            {index > 0 && <Text type="secondary">→</Text>}
            <Card size="small" styles={{ body: { padding: '8px 12px' } }}>
              <Space direction="vertical" size={0}>
                <Text strong>{stage.label}</Text>
                <Text type="secondary">{stage.count} · {stage.barrier}</Text>
                {stage.deterministic && <Tag style={{ marginTop: 4 }}>deterministic</Tag>}
              </Space>
            </Card>
          </React.Fragment>
        ))}
      </Space>
    </Card>
  );

  const nodesView = (
    <>
      {isV3 && data.topology && (
        <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
          <Col xs={24} xl={12}>{topologyLane('Forward · 8 → Fusion → 4 → 1', data.topology.forward)}</Col>
          <Col xs={24} xl={12}>{topologyLane('Backward · 1 → 4 → 8 → Gate', data.topology.backward)}</Col>
        </Row>
      )}
      {data.current_nodes.length ? (
        <>
          <Table
            size="small"
            rowKey="id"
            pagination={false}
            scroll={{ x: 900 }}
            dataSource={data.current_nodes}
            columns={[
              { title: '当前节点', dataIndex: 'id', render: (value: string) => <Text code>{value}</Text> },
              ...(isV3 ? [{ title: 'Barrier', dataIndex: 'stage' }] : []),
              { title: '角色 / 算子', dataIndex: 'operator' },
              { title: '状态', dataIndex: 'status', width: 110, render: (value: string) => <Tag color={statusColor(value)}>{value}</Tag> },
              { title: '尝试', dataIndex: 'attempts', width: 72, align: 'right' as const },
              { title: '合同拒绝', dataIndex: 'contract_errors', width: 90, align: 'right' as const },
              { title: '超时', dataIndex: 'timeouts', width: 72, align: 'right' as const },
              { title: '成功耗时', dataIndex: 'success_seconds', width: 110, align: 'right' as const, render: (value: number | null) => value == null ? '—' : `${value.toFixed(1)} s` },
            ]}
          />
          <Text type="secondary" style={{ display: 'block', marginTop: 10 }}>
            当前 {p.current_window || '窗口'} · {p.current_barrier}；barrier 不完整时不会降级进入下一层。
          </Text>
        </>
      ) : <Empty description="当前没有活动节点 barrier" />}
    </>
  );

  const stabilityView = (
    <div>
      <Row gutter={[12, 12]}>
        {data.outcomes.map((item) => (
          <Col xs={12} md={isV3 ? 4 : 6} key={item.label}>
            <Card size="small"><Statistic title={item.label} value={item.count} /></Card>
          </Col>
        ))}
      </Row>
      {isV3 && Boolean(data.error_classes?.length) && (
        <Row gutter={[12, 12]} style={{ marginTop: 12 }}>
          {data.error_classes?.map((item) => (
            <Col xs={12} md={4} key={item.kind}>
              <Card size="small"><Statistic title={`${item.kind} error`} value={item.count} /></Card>
            </Col>
          ))}
        </Row>
      )}
      <Alert
        style={{ marginTop: 12 }}
        type={settledSuccess >= 80 ? 'success' : 'warning'}
        showIcon
        message={`已结算尝试成功率 ${settledSuccess.toFixed(2)}%`}
        description={`${p.actual_attempts} 次尝试；${p.active_nodes} 条 started 记录。调用重试不等于逻辑节点失败。`}
      />
      <Title level={5} style={{ marginTop: 18 }}>{isV3 ? '分 Barrier 调用效率' : '分角色效率'}</Title>
      <Table
        size="small"
        rowKey="role"
        pagination={false}
        dataSource={data.roles}
        columns={[
          { title: '角色', dataIndex: 'role' },
          { title: 'Ledgers', dataIndex: 'ledgers', align: 'right' },
          { title: 'Attempts', dataIndex: 'attempts', align: 'right' },
          { title: 'Success', dataIndex: 'success', align: 'right' },
          { title: '合同拒绝', dataIndex: 'contract_errors', align: 'right' },
          { title: '超时', dataIndex: 'timeouts', align: 'right' },
          { title: 'Started', dataIndex: 'started', align: 'right' },
        ]}
      />
      <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
        <Col xs={24} xl={10}>
          <Card size="small" title="合同拒绝构成">
            <Table size="small" rowKey="label" pagination={false} dataSource={data.errors} columns={[
              { title: '原因', dataIndex: 'label' },
              { title: '次数', dataIndex: 'count', width: 72, align: 'right' },
            ]} />
          </Card>
        </Col>
        <Col xs={24} xl={14}>
          <Card size="small" title="窗口尝试">
            <Table size="small" rowKey="window" pagination={false} scroll={{ x: 720 }} dataSource={data.window_attempts} columns={[
              { title: '窗口', dataIndex: 'window', render: (value: string) => <Text code>{value}</Text> },
              { title: '状态', dataIndex: 'status', render: (value: string) => <Tag color={statusColor(value)}>{value}</Tag> },
              ...(!isV3 ? [{ title: 'Semantic', dataIndex: 'semantic_attempts', align: 'right' as const }] : []),
              { title: isV3 ? 'Forward' : 'Generation', dataIndex: 'generation_attempts', align: 'right' as const },
              { title: 'Backward', dataIndex: 'backward_attempts', align: 'right' as const },
              { title: '实际 / 名义', align: 'right', render: (_: unknown, row: MonitorWindowAttempts) => `${row.actual_attempts} / ${row.nominal_nodes}` },
            ]} />
          </Card>
        </Col>
      </Row>
    </div>
  );

  const chartGrid = (
    chartSet: { intra: Array<{ metric: MetricSpec; options: Highcharts.Options }>; inter: Array<{ metric: MetricSpec; options: Highcharts.Options }> },
    scope: string,
  ) => (
    <>
      <Title level={5} style={{ marginTop: 18, marginBottom: 2 }}>Epoch 内变化</Title>
      <Text type="secondary">按滚动训练窗口；每项使用独立 Y 轴。</Text>
      <Row gutter={[16, 16]} style={{ marginTop: 8 }}>
        {chartSet.intra.map(({ metric, options }) => (
          <Col xs={24} xl={12} key={`${scope}-intra-${metric.key}`}>
            <Card size="small" title={metric.label} extra={<Text type="secondary" style={{ fontSize: 11 }}>{metric.description}</Text>}>
              <UiErrorBoundary scope={`${metric.label} Epoch 内图表`} resetKey={`${metric.key}:${data.epochs.length}:${latestLoss?.window_id || ''}`} compact>
                <HighchartsReact highcharts={Highcharts} options={options} immutable />
              </UiErrorBoundary>
            </Card>
          </Col>
        ))}
      </Row>
      <Title level={5} style={{ marginTop: 18, marginBottom: 2 }}>跨 Epoch 变化</Title>
      <Text type="secondary">Train 与固定 Validation 分别按 Epoch 求均值。</Text>
      {data.epochs.length < 2 && <Alert type="info" showIcon style={{ marginTop: 8 }} message="当前只有一个 Epoch，跨 Epoch 图只显示真实 marker。" />}
      <Row gutter={[16, 16]} style={{ marginTop: 8 }}>
        {chartSet.inter.map(({ metric, options }) => (
          <Col xs={24} xl={12} key={`${scope}-inter-${metric.key}`}>
            <Card size="small" title={metric.label} extra={<Text type="secondary" style={{ fontSize: 11 }}>{metric.description}</Text>}>
              <UiErrorBoundary scope={`${metric.label} 跨 Epoch 图表`} resetKey={`${metric.key}:${data.epochs.length}`} compact>
                <HighchartsReact highcharts={Highcharts} options={options} immutable />
              </UiErrorBoundary>
            </Card>
          </Col>
        ))}
      </Row>
    </>
  );

  const lossView = !latestEpoch || !charts ? <Empty description="尚未产生 Loss" /> : (
    <div>
      <Row gutter={[12, 12]}>
        {isV3 ? (
          <>
            <Col xs={12} xl={6}><Card size="small"><Statistic title="L_total" value={latestLoss?.total ?? 0} precision={6} /></Card></Col>
            <Col xs={12} xl={6}><Card size="small"><Statistic title="L_alpha" value={latestLoss?.l_alpha ?? 0} precision={6} /></Card></Col>
            <Col xs={12} xl={6}><Card size="small"><Statistic title="L_r" value={latestLoss?.l_reaction ?? 0} precision={6} /></Card></Col>
            <Col xs={12} xl={6}><Card size="small"><Statistic title="L_div" value={latestLoss?.l_diversity ?? 0} precision={6} /></Card></Col>
          </>
        ) : (
          <>
            <Col xs={24} sm={12} xl={6}><Card size="small"><Statistic title="Loss-ready" value={latestEpoch.train.length} suffix={`/ ${p.train_total}`} /></Card></Col>
            <Col xs={24} sm={12} xl={6}><Card size="small"><Statistic title="Latest Total" value={latestLoss?.total ?? 0} precision={6} /></Card></Col>
            <Col xs={24} sm={12} xl={6}><Card size="small"><Statistic title="Latest Semantic MSE" value={latestLoss?.semantic_mse ?? 0} precision={7} /></Card></Col>
            <Col xs={24} sm={12} xl={6}><Card size="small"><Statistic title="Equivalent cosine" value={latestLoss?.semantic_cosine ?? 0} precision={4} /></Card></Col>
          </>
        )}
      </Row>
      <Card size="small" style={{ marginTop: 14 }}>
        {isV3 ? (
          <Paragraph style={{ margin: 0 }}>
            <Text strong code>{data.loss_contract?.formula || 'L_total = L_alpha + L_r + L_div'}</Text><br />
            三项权重全部为 1；<Text code>L_alpha</Text> 内部的语义、逻辑、证据、文风四表征同样等权。Loss 由 deterministic runner 计算，不由 LLM 自评分。
          </Paragraph>
        ) : (
          <Paragraph style={{ margin: 0 }}>
            <Text strong code>MSE = mean_report min_head mean_dimension (teacher − head)²</Text><br />
            单位向量下 <Text code>1−cosine = {data.meta.embedding_dimension / 2}×MSE</Text>。
          </Paragraph>
        )}
      </Card>
      {chartGrid(charts.loss, 'loss')}
    </div>
  );

  const representationView = !isV3 || !latestLoss || !charts?.representations ? (
    <Empty description="尚未产生 V3 四表征距离" />
  ) : (
    <div>
      <Row gutter={[12, 12]}>
        {V3_REPRESENTATION_METRICS.map((metric) => (
          <Col xs={12} xl={6} key={metric.key}>
            <Card size="small"><Statistic title={metric.label} value={metricValue(latestLoss, metric.key) ?? 0} precision={6} /></Card>
          </Col>
        ))}
      </Row>
      <Alert style={{ marginTop: 14 }} type="info" showIcon message="四表征共同决定 L_alpha" description="语义看完整结论逼近；逻辑看因果边、链与失效机制；证据看参考数据覆盖；文风使用确定性风格向量。这里不把某一表征单独当成总质量。" />
      {chartGrid(charts.representations, 'representation')}
    </div>
  );

  const correlationView = (kind: 'alpha' | 'beta') => {
    const windowPoint = selectedSemanticWindow?.point || null;
    if (!firstLoss || !latestLoss || !selectedSemanticWindow || !windowPoint) {
      return (
        <Empty description={selectedSemanticWindow && !windowPoint
          ? `${selectedSemanticWindow.label} 只有调用账本，没有 embedding 相关矩阵；请到「Alpha / Beta 产物」查看账本事实`
          : `尚未产生 ${kind} 相关矩阵`}
        />
      );
    }
    const meanKey = kind === 'alpha' ? 'alpha_mean' : 'beta_mean';
    const matrixKey = kind === 'alpha' ? 'alpha_matrix' : 'beta_matrix';
    const firstMean = firstLoss[meanKey];
    const latestMean = latestLoss[meanKey];
    const change = delta(firstMean, latestMean);
    const traceMatrix = kind === 'alpha'
      ? headTextQuery.data?.alpha_correlation_matrix
      : headTextQuery.data?.beta_correlation_matrix;
    const selectedMatrix = traceMatrix?.length
      ? traceMatrix
      : windowPoint[matrixKey];
    return (
      <div>
        <Card
          size="small"
          title={`${kind === 'alpha' ? 'α 研究结论' : 'β 研究能力'} · 人工语义校验`}
          extra={(
            <Select
              size="small"
              style={{ width: 230 }}
              value={selectedSemanticWindow.key}
              onChange={setSemanticWindowKey}
              options={windowSelectOptions(semanticWindows)}
              popupMatchSelectWidth={280}
            />
          )}
        >
          <Alert
            type="info"
            showIcon
            style={{ marginBottom: 14 }}
            message="H1–H4 的编号与相关矩阵行列严格同序"
            description="数值低相关只说明 embedding 方向分化；请展开各头原文，人工检查是否形成真实的研究视角差异，而不是措辞差异。"
          />
          <Row gutter={[16, 16]}>
            <Col xs={24} xl={8}>
              <CorrelationMatrix
                matrix={selectedMatrix}
                label={`${selectedSemanticWindow.label} · ${kind}`}
              />
            </Col>
            <Col xs={24} xl={16}>
              {headTextQuery.isLoading ? (
                <div style={{ minHeight: 240, display: 'grid', placeItems: 'center' }}><Spin /></div>
              ) : headTextQuery.error ? (
                <Alert
                  type="error"
                  showIcon
                  message="头文本读取失败"
                  description={String(headTextQuery.error)}
                />
              ) : headTextQuery.data ? (
                <HeadTextAudit snapshot={headTextQuery.data} kind={kind} matrix={selectedMatrix} />
              ) : (
                <Empty description="该窗口没有可回放的头文本" />
              )}
            </Col>
          </Row>
        </Card>
        <Row gutter={[12, 12]}>
          <Col xs={24} md={8}><Card size="small" style={{ marginTop: 16 }}><Statistic title={`${firstLoss.target_month} 非对角均值`} value={firstMean ?? 0} precision={4} /></Card></Col>
          <Col xs={24} md={8}><Card size="small" style={{ marginTop: 16 }}><Statistic title={`${latestLoss.target_month} 非对角均值`} value={latestMean ?? 0} precision={4} /></Card></Col>
          <Col xs={24} md={8}><Card size="small" style={{ marginTop: 16 }}><Statistic title="首至最新变化" value={change ?? 0} precision={2} suffix="%" valueStyle={{ color: (change ?? 0) <= 0 ? 'var(--success)' : 'var(--danger)' }} /></Card></Col>
        </Row>
        <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
          <Col xs={24} xl={12}><Card size="small"><CorrelationMatrix matrix={firstLoss[matrixKey]} label={`${firstLoss.target_month} ${kind}`} /></Card></Col>
          <Col xs={24} xl={12}><Card size="small"><CorrelationMatrix matrix={latestLoss[matrixKey]} label={`${latestLoss.target_month} ${kind}`} /></Card></Col>
        </Row>
        <Alert style={{ marginTop: 14 }} type="info" showIcon message="相关性下降表示生成头视角更分化；最终是否泛化仍必须由固定验证窗口跨 Epoch 确认。" />
      </div>
    );
  };

  const v3DiversityView = (() => {
    if (!selectedSemanticWindow) return <Empty description="尚未产生 V3 反应函数与多样性结果" />;
    const point = selectedSemanticWindow.point;
    if (!point) {
      return (
        <Empty description={`${selectedSemanticWindow.label} 只有调用账本，尚未落盘 RichLoss 与相关矩阵；请到「Alpha / Beta 产物」查看账本事实`} />
      );
    }
    const traceMatrices = headTextQuery.data?.matrices || {};
    const matrices = {
      alphaOriginal: traceMatrices.alpha_original || point.matrices?.alpha_original || [],
      alphaResidual: traceMatrices.alpha_residual || point.matrices?.alpha_residual || [],
      betaOriginal: traceMatrices.beta_original || point.matrices?.beta_original || [],
      betaResidual: traceMatrices.beta_residual || point.matrices?.beta_residual || [],
    };
    const responsibility = headTextQuery.data?.reaction?.beta_responsibility || point.beta_responsibility || [];
    const entropy = headTextQuery.data?.reaction?.beta_responsibility_entropy ?? point.beta_responsibility_entropy;
    const marginal = headTextQuery.data?.reaction?.beta_marginal_improvement ?? point.beta_marginal_improvement;
    return (
      <div>
        <Card
          size="small"
          title="窗口选择"
          extra={(
            <Select
              size="small"
              style={{ width: 250 }}
              value={selectedSemanticWindow.key}
              onChange={setSemanticWindowKey}
              options={windowSelectOptions(semanticWindows)}
            />
          )}
        >
          <Row gutter={[16, 16]}>
            <Col xs={24} md={8}><Statistic title="Beta 边际改善" value={marginal ?? 0} precision={6} /></Col>
            <Col xs={24} md={8}><Statistic title="责任归一化熵" value={entropy ?? 0} precision={6} /></Col>
            <Col xs={24} md={8}>
              <Text type="secondary">Beta 责任防坍缩</Text>
              <Progress percent={Math.max(0, Math.min(100, 100 * (entropy ?? 0)))} status={(entropy ?? 0) < 0.25 ? 'exception' : 'normal'} />
            </Col>
          </Row>
          {responsibility.length > 0 && (
            <div style={{ marginTop: 12 }}>
              <Text type="secondary">四个动态 Beta 矛盾的责任分配</Text>
              {responsibility.map((value, index) => (
                <div key={index} style={{ display: 'grid', gridTemplateColumns: '38px 1fr 70px', gap: 8, alignItems: 'center', marginTop: 6 }}>
                  <Text>C{index + 1}</Text><Progress percent={100 * value} showInfo={false} size="small" /><Text>{(100 * value).toFixed(2)}%</Text>
                </div>
              ))}
            </div>
          )}
        </Card>
        <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
          <Col xs={24} xl={12}><Card size="small"><CorrelationMatrix matrix={matrices.alphaOriginal} label="Alpha 原始相关" prefix="A" /></Card></Col>
          <Col xs={24} xl={12}><Card size="small"><CorrelationMatrix matrix={matrices.alphaResidual} label="Alpha 公共主题残差相关" prefix="A" /></Card></Col>
          <Col xs={24} xl={12}><Card size="small"><CorrelationMatrix matrix={matrices.betaOriginal} label="Beta 原始相关" prefix="C" /></Card></Col>
          <Col xs={24} xl={12}><Card size="small"><CorrelationMatrix matrix={matrices.betaResidual} label="Beta 公共主题残差相关" prefix="C" /></Card></Col>
        </Row>
        <Alert style={{ marginTop: 14 }} type="info" showIcon message="V3 只惩罚可解释头的残差冗余" description="八个 Workflow 原始文本不做全局正交；Alpha 与 Beta 先扣除教师公共主题，再评价两两低相关，同时用责任熵阻止四个 Beta 矛盾失去分工。" />
      </div>
    );
  })();

  const v3OutputsView = !selectedSemanticWindow ? <Empty description="尚无可回放的 V3 输出窗口" /> : (
    <Card
      size="small"
      title={(
        <Space size={8} wrap>
          <span>Alpha 报告 / Beta 核心矛盾回放</span>
          <Tag color={selectedSemanticWindow.payloadPersisted ? 'blue' : 'default'}>
            {selectedSemanticWindow.payloadPersisted ? '正文已落盘' : '仅调用账本'}
          </Tag>
        </Space>
      )}
      extra={(
        <Select
          size="small"
          style={{ width: 260 }}
          value={selectedSemanticWindow.key}
          onChange={setSemanticWindowKey}
          options={windowSelectOptions(semanticWindows)}
          popupMatchSelectWidth={320}
        />
      )}
    >
      {headTextQuery.isLoading ? (
        <div style={{ minHeight: 280, display: 'grid', placeItems: 'center' }}><Spin /></div>
      ) : headTextQuery.error ? (
        <Alert type="error" showIcon message="V3 输出回放失败" description={String(headTextQuery.error)} />
      ) : headTextQuery.data?.output_kind === 'v3_alpha_beta' ? (
        <V3OutputAudit snapshot={headTextQuery.data} />
      ) : headTextQuery.data?.output_kind === 'v3_ledger_only' ? (
        <LedgerOnlyOutputAudit snapshot={headTextQuery.data} />
      ) : (
        <Empty description="该窗口尚未持久化 Alpha/Beta 输出，也没有调用账本" />
      )}
    </Card>
  );

  const promptView = (
    <div>
      {isV3 && (
        <Card size="small" title="Forward + Backward · 26 Agent Prompt" style={{ marginBottom: 16 }}>
          {promptCatalogQuery.isLoading ? (
            <div style={{ minHeight: 260, display: 'grid', placeItems: 'center' }}><Spin /></div>
          ) : promptCatalogQuery.error ? (
            <Alert
              type="error"
              showIcon
              message="26 Agent Prompt 读取失败"
              description={String(promptCatalogQuery.error)}
              action={<Button size="small" onClick={() => void promptCatalogQuery.refetch()}>重试</Button>}
            />
          ) : promptCatalogQuery.data ? (
            <PromptAgentCatalog snapshot={promptCatalogQuery.data} />
          ) : (
            <Empty description="尚无可审计的 V3 Prompt" />
          )}
        </Card>
      )}
      <Row gutter={[16, 16]}>
        <Col xs={24} xl={14}>
          <Card size="small" title="Prompt checkpoint 链">
            <Table size="small" rowKey={(row) => `${row.label}-${row.hash}`} pagination={false} dataSource={data.prompt.checkpoints} columns={[
              { title: 'Checkpoint', dataIndex: 'label' },
              { title: 'Context hash', dataIndex: 'hash', render: (value: string | null) => <Text code title={value || ''}>{shortHash(value)}</Text> },
              { title: '当窗 patch', dataIndex: 'applied_patch_count', align: 'right' },
            ]} />
          </Card>
        </Col>
        <Col xs={24} xl={10}>
          <Card size="small" title="Optimizer 事实">
            <Descriptions size="small" column={1}>
              <Descriptions.Item label="zero_grad"><Tag color="success">DONE</Tag> 每窗口清空瞬时方向缓冲</Descriptions.Item>
              <Descriptions.Item label="loss.backward"><Tag color="success">CONTRACT</Tag> {isV3 ? '1→4→8，共 13 个 backward 节点' : '12 个 backward agent 产生语义方向'}</Descriptions.Item>
              <Descriptions.Item label="optimizer.step"><Tag color="success">CONTRACT</Tag> {isV3 ? '13 个 PromptPatch 经统一原子门控' : '每节点最多写一条原子规则'}</Descriptions.Item>
              <Descriptions.Item label="当前 hash">
                <Space size={4} wrap>
                  <Text code copyable>{data.prompt.current_hash || '—'}</Text>
                  {isV3 && <Tag style={{ margin: 0 }}>{promptSourceLabel(data.prompt.current_hash_source)}</Tag>}
                </Space>
              </Descriptions.Item>
              {isV3 && (
                <Descriptions.Item label="Context 身份">
                  <Space size={4} wrap>
                    <Tag color={statusColor(data.prompt.context_identity || 'UNVERIFIED')} style={{ margin: 0 }}>
                      {contextIdentityLabel(data.prompt.context_identity)}
                    </Tag>
                    <Text code title={data.prompt.runtime_context_hash || ''}>{shortHash(data.prompt.runtime_context_hash)}</Text>
                    <Text type="secondary">→</Text>
                    <Text code title={data.prompt.projection_context_hash || ''}>{shortHash(data.prompt.projection_context_hash)}</Text>
                  </Space>
                </Descriptions.Item>
              )}
              {isV3 && data.prompt.runtime_context_hash_source && (
                <Descriptions.Item label="运行侧来源"><Text code>{data.prompt.runtime_context_hash_source}</Text></Descriptions.Item>
              )}
              <Descriptions.Item label="有效 / 尝试 patch">{data.prompt.effective_patch_count} / {data.prompt.attempted_patch_count}</Descriptions.Item>
              {isV3 && <Descriptions.Item label="延后 / 拒绝">{data.prompt.deferred_patch_count ?? 0} / {data.prompt.rejected_patch_count ?? 0}</Descriptions.Item>}
            </Descriptions>
            {isV3 && data.prompt.context_identity === 'PROMPT_CONTEXT_DRIFT' && (
              <Alert
                type="warning"
                showIcon
                style={{ marginTop: 8 }}
                message="运行侧 context hash 与当前投影不一致"
                description="运行开始后 config_v3.yaml 或 AGENTS.md 已变更，本页 prompt 原文是当前配置的投影，不等于历史运行原文。"
              />
            )}
          </Card>
        </Col>
      </Row>
      {isV3 && data.prompt.gate && (
        <Card size="small" title="Generic Method Rule Gate" style={{ marginTop: 16 }}>
          <Descriptions size="small" column={{ xs: 1, md: 2 }}>
            <Descriptions.Item label="原子操作">{data.prompt.gate.operation}</Descriptions.Item>
            <Descriptions.Item label="Validation">{data.prompt.gate.validation_mode}</Descriptions.Item>
            <Descriptions.Item label="最少支持">{data.prompt.gate.min_support_atoms} atoms / {data.prompt.gate.min_support_documents} documents</Descriptions.Item>
            <Descriptions.Item label="跨 Topic 不足">{data.prompt.gate.cross_topic_policy}</Descriptions.Item>
          </Descriptions>
          <Alert type="info" showIcon message="Validation backward 只诊断，不写 Prompt" description="日期、资产代码、命名实体、历史原句、固定 Topic/角色等样本记忆会被 fail-closed；任一 patch 失败则整窗不 step。" />
        </Card>
      )}
      {isV3 && Boolean(data.prompt.nodes?.length) && (
        <Card
          size="small"
          title={(
            <Space size={6}>
              <span>{`13 Prompt 权重节点（${data.prompt.nodes?.length}/${data.prompt.expected_node_count || 13}）`}</span>
              <Tag color={data.prompt.nodes_source === 'checkpoint_prompt_state' ? 'blue' : 'default'} style={{ margin: 0 }}>
                {promptSourceLabel(data.prompt.nodes_source)}
              </Tag>
            </Space>
          )}
          style={{ marginTop: 16 }}
        >
          {data.prompt.nodes_source !== 'checkpoint_prompt_state' && (
            <Alert
              type="info"
              showIcon
              style={{ marginBottom: 8 }}
              message="节点来自配置投影，不是 checkpoint 训练态"
              description="本次运行尚未落盘 prompt_state（预正式 canary 只写 hash-only 账本），下表节点与 hash 由当前配置确定性重算得到。"
            />
          )}
          <Table size="small" rowKey="node_id" pagination={false} dataSource={data.prompt.nodes} columns={[
            { title: '节点', dataIndex: 'node_id', render: (value: string) => <Text code>{value}</Text> },
            { title: '类型', dataIndex: 'node_kind' },
            { title: '算子', dataIndex: 'operator_id' },
            { title: '规则', dataIndex: 'learned_rule_count', align: 'right' },
            { title: 'Prompt hash', dataIndex: 'prompt_hash', render: (value: string | null) => <Text code>{shortHash(value)}</Text> },
          ]} />
        </Card>
      )}
      {!isV3 && <Card size="small" title="Activation recovery" style={{ marginTop: 16 }}>
        {data.prompt.recoveries.length ? (
          <Table size="small" rowKey={(row) => `${row.epoch}-${row.window_id}-${row.nodes.join(',')}`} pagination={false} dataSource={data.prompt.recoveries} columns={[
            { title: 'Epoch / 窗口', render: (_: unknown, row: PromptRecovery) => `E${row.epoch} · ${row.window_id}` },
            { title: '回滚节点', dataIndex: 'nodes', render: (value: string[]) => value.map((node) => <Tag key={node}>{node}</Tag>) },
            { title: '规则', dataIndex: 'removed_rules', align: 'right' },
            { title: '原因', dataIndex: 'reason' },
          ]} />
        ) : <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="尚未触发 recovery" />}
      </Card>}
    </div>
  );

  const optimizationDelta = delta(firstLoss?.total, latestLoss?.total);
  const hasValidation = data.epochs.some((epoch) => epoch.validation.length > 0);
  const verdictRows = [
    {
      label: '运行健康',
      status: data.meta.runtime_health,
      detail: data.meta.runtime_health_reason,
    },
    {
      label: '训练链完整性',
      status: p.train_completed > 0 ? 'PASS' : 'PENDING',
      detail: `当前 Epoch 已闭环 ${p.train_completed}/${p.train_total} 个训练窗口；barrier ${p.current_barrier}。`,
    },
    {
      label: '优化信号',
      status: optimizationDelta == null ? 'UNMEASURED' : 'PRELIMINARY',
      detail: optimizationDelta == null ? '尚无可比较 Loss。' : `首至最新 Total Loss ${optimizationDelta >= 0 ? '+' : ''}${optimizationDelta.toFixed(2)}%；跨窗口 teacher pack 不同，不能直接等价为学习收益。`,
    },
    {
      label: '泛化能力',
      status: hasValidation ? 'MEASURED' : 'UNMEASURED',
      detail: hasValidation ? '已有固定 Validation，可在跨 Epoch 图中比较。' : '固定 Validation 尚未完成，不能确认 Prompt 学习的泛化效果。',
    },
    {
      label: '运行效率',
      status: settledSuccess >= 80 ? 'PASS' : 'BOTTLENECK',
      detail: `已结算尝试成功率 ${settledSuccess.toFixed(2)}%；主要合同拒绝为 ${data.errors[0]?.label || '暂无'}。`,
    },
    {
      label: '恢复机制',
      status: data.prompt.recoveries.length ? 'WORKING' : 'PENDING',
      detail: `累计 ${data.prompt.recoveries.length} 次 activation recovery，回滚 ${data.prompt.recoveries.reduce((sum, row) => sum + row.removed_rules, 0)} 条未验证规则。`,
    },
    {
      label: '年度 checkpoint',
      status: p.best_epoch ? 'ACCEPTED' : 'PENDING',
      detail: p.best_epoch ? `best epoch ${p.best_epoch} · validation ${p.best_validation_score}` : '尚未产生 best validation score 或 annual accepted checkpoint。',
    },
  ];
  const verdictView = (
    <Table
      size="small"
      rowKey="label"
      pagination={false}
      dataSource={verdictRows}
      columns={[
        { title: '审计项', dataIndex: 'label', width: 150 },
        { title: '状态', dataIndex: 'status', width: 190, render: (value: string) => <Tag color={statusColor(value)}>{value}</Tag> },
        { title: '判断', dataIndex: 'detail' },
      ]}
    />
  );

  const stateMachineView = data.state_machine ? (
    <div>
      <Alert
        type={data.state_machine.human_gate === 'NONE' ? 'success' : 'warning'}
        showIcon
        message={`当前状态：${data.state_machine.current}`}
        description={`人工门控：${data.state_machine.human_gate}。页面只读展示状态，不会代替研究员批准正式训练或放行 2022 后续。`}
      />
      <Card size="small" title="V3 状态机" style={{ marginTop: 16 }}>
        <Table size="small" rowKey="status" pagination={false} dataSource={data.state_machine.steps} columns={[
          { title: '顺序', render: (_: unknown, __: unknown, index: number) => index + 1, width: 70 },
          { title: '状态', dataIndex: 'status', render: (value: string) => <Text code>{value}</Text> },
          { title: '进度', dataIndex: 'state', width: 120, render: (value: string) => <Tag color={statusColor(value)}>{value}</Tag> },
        ]} />
      </Card>
      <Card size="small" title={`预正式接受检查（${data.state_machine.acceptance_checks?.length || 0}）`} style={{ marginTop: 16 }}>
        <Table
          size="small"
          rowKey="name"
          pagination={false}
          dataSource={data.state_machine.acceptance_checks || []}
          columns={[
            { title: '检查项', dataIndex: 'name', render: (value: string) => <Text code>{value}</Text> },
            { title: '状态', dataIndex: 'status', width: 130, render: (value: string) => <Tag color={statusColor(value)}>{value}</Tag> },
          ]}
        />
      </Card>
    </div>
  ) : verdictView;

  const views: Record<string, React.ReactNode> = isV3 ? {
    state: stateView,
    windows: windowsView,
    nodes: nodesView,
    stability: stabilityView,
    loss: lossView,
    representations: representationView,
    diversity: v3DiversityView,
    outputs: v3OutputsView,
    prompt: promptView,
    stateMachine: stateMachineView,
  } : {
    state: stateView,
    windows: windowsView,
    nodes: nodesView,
    stability: stabilityView,
    loss: lossView,
    alpha: correlationView('alpha'),
    beta: correlationView('beta'),
    prompt: promptView,
    verdict: verdictView,
  };

  return (
    <div style={{ flex: 1, minHeight: 0, overflow: 'auto', padding: 16 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 16, alignItems: 'flex-start', marginBottom: 14 }}>
        <div>
          <Title level={4} style={{ margin: 0 }}>市场研究 Agent · {isV3 ? 'V3 Prompt Network' : 'V2 兼容'}训练监控</Title>
          <Text type="secondary">{data.meta.model} · {data.meta.embedding_model} · SPEC {data.meta.spec_version || '—'}</Text>
        </div>
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', justifyContent: 'flex-end' }}>
          <Tag color={statusColor(data.meta.runtime_health)}>{data.meta.runtime_health}</Tag>
          <Tag color="processing">Epoch {p.epoch}</Tag>
          <Tag>{p.phase}</Tag>
          <Button size="small" icon={<ReloadOutlined spin={isFetching} />} onClick={() => void refetch()}>刷新</Button>
          {onShowV4 && <Button size="small" type="primary" onClick={onShowV4}>切换到 V4 监控</Button>}
        </div>
      </div>

      <Row gutter={[12, 12]}>
        <Col xs={24} sm={12} xl={6}><Card size="small"><Statistic title="运行位置" value={`${p.epoch > 0 ? `E${p.epoch} · ` : ''}${p.current_window || p.phase}`} suffix={<Text type="secondary" style={{ fontSize: 11 }}>{p.current_barrier}</Text>} /></Card></Col>
        <Col xs={24} sm={12} xl={6}><Card size="small"><Statistic title="训练窗口" value={p.train_completed} suffix={`/ ${p.train_total}`} /></Card></Col>
        <Col xs={24} sm={12} xl={6}><Card size="small"><Statistic title={isV3 ? '成功逻辑调用' : '名义节点'} value={p.successful_nodes} suffix={isV3 ? `/ ${p.actual_attempts} attempts` : `/ ${p.nominal_epoch_calls}`} /></Card></Col>
        <Col xs={24} sm={12} xl={6}><Card size="small"><Statistic title="尝试成功率" value={settledSuccess} precision={2} suffix="%" /></Card></Col>
      </Row>

      <Tabs
        activeKey={activeView}
        onChange={setActiveView}
        style={{ marginTop: 14 }}
        items={isV3 ? [
          { key: 'state', label: '运行态' },
          { key: 'windows', label: '滚动窗口' },
          { key: 'nodes', label: '拓扑 / Barrier' },
          { key: 'stability', label: '调用审计' },
          { key: 'loss', label: 'RichLoss' },
          { key: 'representations', label: '四表征距离' },
          { key: 'diversity', label: '反应 / 多样性' },
          { key: 'outputs', label: 'Alpha / Beta 产物' },
          { key: 'prompt', label: '26 Agent Prompt' },
          { key: 'stateMachine', label: '状态机 / 门禁' },
        ] : [
          { key: 'state', label: '运行态' },
          { key: 'windows', label: '滚动窗口' },
          { key: 'nodes', label: '当前节点' },
          { key: 'stability', label: '调用稳定性' },
          { key: 'loss', label: 'Loss' },
          { key: 'alpha', label: 'α 相关性' },
          { key: 'beta', label: 'β 相关性' },
          { key: 'prompt', label: 'Prompt 更新' },
          { key: 'verdict', label: '阶段判定' },
        ]}
      />
      <UiErrorBoundary scope={`${activeView} 菜单`} resetKey={activeView}>
        <div style={{ paddingBottom: 16 }}>{views[activeView] || stateView}</div>
      </UiErrorBoundary>
      <Text type="secondary" style={{ display: 'block', marginTop: 10, fontSize: 11 }}>
        快照 {dayjs(data.meta.snapshot_ts).format('YYYY-MM-DD HH:mm:ss')} · 前端更新 {dayjs(dataUpdatedAt).format('HH:mm:ss')} · 每 30 秒只读刷新 · 不触发训练或修改 checkpoint
      </Text>
    </div>
  );
};

const AgentMarketResearchTrainingMonitor: React.FC<Props> = ({ researchKey }) => {
  const [showLegacy, setShowLegacy] = useState(false);
  const v4Query = useQuery({
    queryKey: ['agent-market-research-training-monitor-v4', researchKey],
    queryFn: () => apiFetch<{ runtime_generation: string }>(
      `/factor/research-detail/${encodeURIComponent(researchKey)}/training-monitor-v4`,
    ),
    retry: false,
    refetchInterval: 60_000,
  });
  if (v4Query.data && !showLegacy) {
    return (
      <AgentMarketResearchTrainingMonitorV4
        researchKey={researchKey}
        onShowLegacy={() => setShowLegacy(true)}
      />
    );
  }
  return (
    <LegacyTrainingMonitor
      researchKey={researchKey}
      onShowV4={v4Query.data ? () => setShowLegacy(false) : undefined}
    />
  );
};

export default AgentMarketResearchTrainingMonitor;
