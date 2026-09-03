import React, { useMemo, useState } from 'react';
import {
  Alert,
  Button,
  Card,
  Col,
  Collapse,
  Descriptions,
  Empty,
  Row,
  Space,
  Spin,
  Statistic,
  Table,
  Tabs,
  Tag,
  Typography,
} from 'antd';
import { ReloadOutlined } from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import dayjs from 'dayjs';
import { apiFetch } from '../../../api/client';
import UiErrorBoundary from '../../../components/shared/UiErrorBoundary';

const { Paragraph, Text, Title } = Typography;

interface V4StageCard {
  stage: string;
  status: string;
  updated_at: string | null;
  highlights: Record<string, unknown>;
}

interface V4LedgerRow {
  scope: string;
  identity_hash: string;
  call_id: string;
  window_id: string | null;
  pass_kind: string | null;
  role: string;
  node_id: string;
  topic_code: string | null;
  payload_schema: string;
  payload_topics: string[];
  physical_turns: number;
  tool_calls: number;
  retry_attempts: number;
  topic_shards: number;
  input_tokens: number;
  output_tokens: number;
  coverage_event_count: number;
  coverage_returned_docs: number;
  coverage_content_docs: number;
  coverage_topic_codes: string[];
  request_hash: string;
  response_hash: string;
  logical_session_id: string;
  recorded_at: string;
}

interface V4QuarantineEntry {
  scope?: string;
  event: string;
  call_id?: string;
  node_id?: string;
  model_role?: string;
  round?: number;
  error?: string;
  recorded_at?: string;
  request_hash?: string;
  response_hash?: string;
  physical_turns?: number;
}

interface V4NodeRow {
  role: string;
  role_label: string;
  node_id: string;
  calls: number;
  physical_turns: number;
  input_tokens: number;
  output_tokens: number;
  windows: string[];
  topics: string[];
  coverage_events: number;
  coverage_content_docs: number;
  last_call_id: string;
  last_recorded_at: string;
}

interface V4MonitorSnapshot {
  monitor_schema_version: string;
  runtime_generation: string;
  snapshot_ts: string;
  config_hash: string;
  run_root: string;
  runtime_health: string;
  runtime_health_reason: string;
  last_activity_at: string | null;
  last_activity_age_seconds: number | null;
  stages: V4StageCard[];
  summary: {
    ledger_count: number;
    physical_turns: number;
    input_tokens: number;
    output_tokens: number;
    tool_calls: number;
    windows: string[];
    role_counts: Record<string, number>;
    quarantine_events: number;
    repair_rejected_rounds: number;
    quarantined_ledgers: number;
  };
  nodes: V4NodeRow[];
  scopes: Array<{
    scope: string;
    ledger_count: number;
    quarantine_count: number;
    quarantine: V4QuarantineEntry[];
  }>;
  ledgers: V4LedgerRow[];
}

interface V4Claim {
  claim: string;
  confidence?: number;
  evidence_hashes?: string[];
  evidence_provenance?: string;
}

interface V4CallDetail {
  schema_version: string;
  scope: string;
  identity_hash: string;
  ledger: {
    invocation?: {
      call_id?: string;
      payload?: Record<string, unknown>;
      physical_turns?: number;
      input_tokens?: number;
      output_tokens?: number;
    };
  };
  input: Record<string, unknown> | null;
  input_workspace: string | null;
  input_note: string | null;
  repair_history: V4QuarantineEntry[];
}

interface Props {
  researchKey: string;
  onShowLegacy: () => void;
}

const ROLE_COLORS: Record<string, string> = {
  workflow: 'blue',
  beta: 'purple',
  alpha: 'green',
  evaluator: 'orange',
  optimizer: 'cyan',
  target_pass: 'geekblue',
};

const shortHash = (value?: string | null) => (value ? `${value.slice(0, 10)}…` : '—');

const healthColor = (health: string): string => ({
  ACTIVE: 'processing',
  COMPLETED: 'success',
  ATTENTION: 'warning',
  STALE_OR_INTERRUPTED: 'error',
}[health] || 'default');

const stageStatusColor = (status: string): string => {
  if (status.includes('PASSED') || status.includes('READY')) return 'success';
  if (status === 'PENDING') return 'default';
  if (status.includes('RUNNING')) return 'processing';
  return 'warning';
};

const eventLabel = (event: string): string => ({
  noncompliant_ledger_quarantined: '不合规 ledger 隔离',
  repair_round_rejected: '修复轮次被拒绝',
}[event] || event);

const JsonBlock: React.FC<{ value: unknown }> = ({ value }) => (
  <Text code style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', display: 'block', fontSize: 11 }}>
    {JSON.stringify(value, null, 2)}
  </Text>
);

const ClaimsList: React.FC<{ claims: V4Claim[] }> = ({ claims }) => {
  if (!claims.length) return null;
  return (
    <div style={{ marginTop: 8 }}>
      <Text type="secondary" style={{ fontSize: 11 }}>claims {claims.length} 条</Text>
      <ul style={{ margin: '4px 0 0', paddingInlineStart: 18 }}>
        {claims.map((claim, index) => (
          <li key={index} style={{ fontSize: 12, lineHeight: 1.7 }}>
            {claim.claim}
            {typeof claim.confidence === 'number' && (
              <Text type="secondary" style={{ fontSize: 11 }}>（置信 {claim.confidence.toFixed(2)}）</Text>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
};

const OutputView: React.FC<{ payload: Record<string, unknown> }> = ({ payload }) => {
  const schema = String(payload.schema_version || '');
  if (schema === 'workflow_activation_output.v4') {
    const items = Array.isArray(payload.items) ? payload.items as Array<Record<string, unknown>> : [];
    return (
      <Collapse
        size="small"
        items={items.map((item) => ({
          key: String(item.topic_code),
          label: <Tag color="blue">{String(item.topic_code)}</Tag>,
          children: (
            <>
              <Paragraph style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', lineHeight: 1.75 }}>
                {String(item.analysis || '')}
              </Paragraph>
              <ClaimsList claims={(Array.isArray(item.claims) ? item.claims : []) as V4Claim[]} />
            </>
          ),
        }))}
      />
    );
  }
  if (schema === 'beta_activation_output.v4') {
    const items = Array.isArray(payload.items) ? payload.items as Array<Record<string, unknown>> : [];
    return (
      <Collapse
        size="small"
        items={items.map((item) => ({
          key: String(item.topic_code),
          label: <Tag color="purple">{String(item.topic_code)}</Tag>,
          children: (
            <Descriptions size="small" column={1} bordered>
              <Descriptions.Item label="核心矛盾">
                <Text style={{ whiteSpace: 'pre-wrap' }}>{String(item.conflict || '')}</Text>
              </Descriptions.Item>
              <Descriptions.Item label="对立力量">
                <Text style={{ whiteSpace: 'pre-wrap' }}>{JSON.stringify(item.opposing_forces ?? [])}</Text>
              </Descriptions.Item>
              <Descriptions.Item label="失效条件">
                <Text style={{ whiteSpace: 'pre-wrap' }}>{String(item.invalidation || '')}</Text>
              </Descriptions.Item>
            </Descriptions>
          ),
        }))}
      />
    );
  }
  if (schema === 'alpha_activation_output.v4') {
    return (
      <>
        <Alert
          type="success"
          showIcon
          message={<Text strong>{String(payload.title || '')}</Text>}
          description={<Tag color="green">{String(payload.topic_code || '')}</Tag>}
          style={{ marginBottom: 8 }}
        />
        <Paragraph style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', lineHeight: 1.75 }}>
          {String(payload.report || '')}
        </Paragraph>
        <ClaimsList claims={(Array.isArray(payload.claims) ? payload.claims : []) as V4Claim[]} />
      </>
    );
  }
  return <JsonBlock value={payload} />;
};

const InputView: React.FC<{ detail: V4CallDetail }> = ({ detail }) => {
  if (!detail.input) {
    return <Alert type="info" showIcon message={detail.input_note || 'input 不可回放'} />;
  }
  const input = detail.input;
  const contractRepair = input.contract_repair as Record<string, unknown> | undefined;
  return (
    <>
      <Descriptions size="small" column={2} bordered style={{ marginBottom: 8 }}>
        <Descriptions.Item label="请求 schema">{String(input.schema_version || '—')}</Descriptions.Item>
        <Descriptions.Item label="workspace"><Text code style={{ fontSize: 11 }}>{detail.input_workspace || '—'}</Text></Descriptions.Item>
        <Descriptions.Item label="窗口">{String(input.window_id || '—')}</Descriptions.Item>
        <Descriptions.Item label="Topic">{String(input.topic_code || '—')}</Descriptions.Item>
      </Descriptions>
      {contractRepair && (
        <Alert
          type="warning"
          showIcon
          style={{ marginBottom: 8 }}
          message={`闭合修复第 ${String(contractRepair.round ?? '?')} 轮`}
          description={<JsonBlock value={contractRepair.previous_errors ?? []} />}
        />
      )}
      <Collapse
        size="small"
        items={[{
          key: 'raw',
          label: '完整 request.json',
          children: <JsonBlock value={input} />,
        }]}
      />
    </>
  );
};

const CallDetail: React.FC<{ researchKey: string; row: V4LedgerRow }> = ({ researchKey, row }) => {
  const detailQuery = useQuery({
    queryKey: ['agent-market-research-training-v4-call', researchKey, row.scope, row.identity_hash],
    queryFn: () => {
      const query = new URLSearchParams({ scope: row.scope, identity_hash: row.identity_hash });
      return apiFetch<V4CallDetail>(
        `/factor/research-detail/${encodeURIComponent(researchKey)}/training-monitor-v4/call?${query}`,
      );
    },
    staleTime: 5 * 60_000,
  });
  if (detailQuery.isLoading) return <Spin size="small" />;
  if (detailQuery.error || !detailQuery.data) {
    return <Alert type="error" showIcon message="调用详情读取失败" description={String(detailQuery.error || '')} />;
  }
  const detail = detailQuery.data;
  const payload = detail.ledger.invocation?.payload || {};
  return (
    <Row gutter={[12, 12]}>
      {detail.repair_history.length > 0 && (
        <Col span={24}>
          <Alert
            type="warning"
            showIcon
            message={`该调用经历 ${detail.repair_history.length} 次闭合修复事件`}
            description={(
              <ul style={{ margin: 0, paddingInlineStart: 18 }}>
                {detail.repair_history.map((entry, index) => (
                  <li key={index} style={{ fontSize: 12 }}>
                    {eventLabel(entry.event)} · 第 {entry.round ?? '?'} 轮 · {entry.error || ''}
                  </li>
                ))}
              </ul>
            )}
          />
        </Col>
      )}
      <Col xs={24} xl={10}>
        <Card size="small" title="Input（请求）">
          <InputView detail={detail} />
        </Card>
      </Col>
      <Col xs={24} xl={14}>
        <Card size="small" title={`Output（${String(payload.schema_version || 'payload')}）`}>
          <OutputView payload={payload} />
        </Card>
      </Col>
    </Row>
  );
};

const AgentMarketResearchTrainingMonitorV4: React.FC<Props> = ({ researchKey, onShowLegacy }) => {
  const [activeView, setActiveView] = useState('calls');
  const { data, isLoading, isFetching, error, refetch, dataUpdatedAt } = useQuery({
    queryKey: ['agent-market-research-training-monitor-v4', researchKey],
    queryFn: () => apiFetch<V4MonitorSnapshot>(
      `/factor/research-detail/${encodeURIComponent(researchKey)}/training-monitor-v4`,
    ),
    refetchInterval: 30_000,
    refetchIntervalInBackground: true,
  });

  const ledgersDesc = useMemo(
    () => [...(data?.ledgers || [])].sort((a, b) => b.recorded_at.localeCompare(a.recorded_at)),
    [data],
  );

  if (isLoading) {
    return <div style={{ padding: 48, textAlign: 'center' }}><Spin /></div>;
  }
  if (error || !data) {
    return <Alert type="error" showIcon message="V4 监控快照读取失败" description={String(error || '')} />;
  }
  const summary = data.summary;

  const callsView = (
    <Table<V4LedgerRow>
      size="small"
      rowKey="identity_hash"
      dataSource={ledgersDesc}
      pagination={{ pageSize: 20, showSizeChanger: true }}
      expandable={{
        expandedRowRender: (row) => (
          <UiErrorBoundary scope="调用详情" resetKey={row.identity_hash}>
            <CallDetail researchKey={researchKey} row={row} />
          </UiErrorBoundary>
        ),
      }}
      columns={[
        { title: '时间', dataIndex: 'recorded_at', width: 150, render: (value: string) => dayjs(value).format('MM-DD HH:mm:ss') },
        { title: 'scope', dataIndex: 'scope', width: 110, render: (value: string) => <Text code style={{ fontSize: 11 }}>{value}</Text> },
        { title: '窗口', dataIndex: 'window_id', width: 150, render: (value: string | null) => value || '—' },
        { title: '角色', dataIndex: 'role', width: 100, render: (value: string) => <Tag color={ROLE_COLORS[value] || 'default'}>{value}</Tag> },
        { title: '节点', dataIndex: 'node_id', width: 190, render: (value: string) => <Text code style={{ fontSize: 11 }}>{value}</Text> },
        { title: 'Topic', dataIndex: 'topic_code', width: 170, render: (value: string | null, row) => value || (row.payload_topics.length ? `${row.payload_topics.length} topics` : '—') },
        { title: 'turns', dataIndex: 'physical_turns', width: 70, align: 'right' },
        { title: '工具', dataIndex: 'tool_calls', width: 60, align: 'right' },
        {
          title: 'coverage', key: 'coverage', width: 110, align: 'right',
          render: (_, row) => (row.coverage_event_count ? `${row.coverage_event_count} 事件 / ${row.coverage_content_docs} 文档` : '—'),
        },
        { title: '输出哈希', dataIndex: 'response_hash', width: 110, render: (value: string) => <Text code style={{ fontSize: 11 }}>{shortHash(value)}</Text> },
      ]}
    />
  );

  const nodesView = (
    <Table<V4NodeRow>
      size="small"
      rowKey={(row) => `${row.role}:${row.node_id}`}
      dataSource={data.nodes}
      pagination={false}
      columns={[
        { title: '角色', dataIndex: 'role_label', width: 100, render: (value: string, row) => <Tag color={ROLE_COLORS[row.role] || 'default'}>{value}</Tag> },
        { title: '节点', dataIndex: 'node_id', render: (value: string) => <Text code style={{ fontSize: 11 }}>{value}</Text> },
        { title: '成功调用', dataIndex: 'calls', width: 90, align: 'right' },
        { title: '物理 turns', dataIndex: 'physical_turns', width: 90, align: 'right' },
        { title: 'tokens (in/out)', key: 'tokens', width: 130, align: 'right', render: (_, row) => `${row.input_tokens} / ${row.output_tokens}` },
        { title: '覆盖 Topic', dataIndex: 'topics', width: 110, align: 'right', render: (value: string[]) => (value.length ? `${value.length} 个` : '—') },
        { title: 'TensorTool', key: 'coverage', width: 130, align: 'right', render: (_, row) => (row.coverage_events ? `${row.coverage_events} 事件 / ${row.coverage_content_docs} 文档` : '—') },
        { title: '窗口', dataIndex: 'windows', render: (value: string[]) => value.join(', ') || '—' },
        { title: '最近活动', dataIndex: 'last_recorded_at', width: 150, render: (value: string) => dayjs(value).format('MM-DD HH:mm:ss') },
      ]}
    />
  );

  const quarantineRows = useMemo(
    () => data.scopes.flatMap((scope) => scope.quarantine.map((entry) => ({ ...entry, scope: entry.scope || scope.scope }))),
    [data],
  );

  const quarantineView = (
    <Table<V4QuarantineEntry>
      size="small"
      rowKey={(row) => `${row.scope}:${row.event}:${row.recorded_at}:${row.request_hash || ''}`}
      dataSource={quarantineRows}
      pagination={{ pageSize: 20 }}
      locale={{ emptyText: <Empty description="无隔离 / 修复事件" /> }}
      columns={[
        { title: '时间', dataIndex: 'recorded_at', width: 160, render: (value?: string) => (value ? dayjs(value).format('MM-DD HH:mm:ss') : '—') },
        { title: 'scope', dataIndex: 'scope', width: 110, render: (value?: string) => <Text code style={{ fontSize: 11 }}>{value || '—'}</Text> },
        {
          title: '事件', dataIndex: 'event', width: 170,
          render: (value: string) => (
            <Tag color={value === 'noncompliant_ledger_quarantined' ? 'error' : 'warning'}>{eventLabel(value)}</Tag>
          ),
        },
        { title: '角色', dataIndex: 'model_role', width: 90, render: (value?: string) => (value ? <Tag color={ROLE_COLORS[value] || 'default'}>{value}</Tag> : '—') },
        { title: '节点', dataIndex: 'node_id', width: 170, render: (value?: string) => (value ? <Text code style={{ fontSize: 11 }}>{value}</Text> : '—') },
        { title: '轮次', dataIndex: 'round', width: 60, align: 'right', render: (value?: number) => value ?? '—' },
        { title: '调用', dataIndex: 'call_id', width: 220, render: (value?: string) => <Text code style={{ fontSize: 11 }}>{value || '—'}</Text> },
        { title: '原因', dataIndex: 'error', render: (value?: string) => <Text style={{ fontSize: 12, whiteSpace: 'pre-wrap' }}>{value || '—'}</Text> },
      ]}
    />
  );

  const stagesView = (
    <Row gutter={[12, 12]}>
      {data.stages.map((stage) => (
        <Col xs={24} md={8} key={stage.stage}>
          <Card
            size="small"
            title={<Space><Text code>{stage.stage}</Text><Tag color={stageStatusColor(stage.status)}>{stage.status}</Tag></Space>}
            extra={stage.updated_at ? <Text type="secondary" style={{ fontSize: 11 }}>{dayjs(stage.updated_at).format('MM-DD HH:mm:ss')}</Text> : null}
          >
            {Object.keys(stage.highlights).length ? <JsonBlock value={stage.highlights} /> : <Text type="secondary">尚无结果</Text>}
          </Card>
        </Col>
      ))}
    </Row>
  );

  const views: Record<string, React.ReactNode> = {
    calls: callsView,
    nodes: nodesView,
    quarantine: quarantineView,
    stages: stagesView,
  };

  return (
    <div style={{ flex: 1, minHeight: 0, overflow: 'auto', padding: 16 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 16, alignItems: 'flex-start', marginBottom: 14 }}>
        <div>
          <Title level={4} style={{ margin: 0 }}>市场研究 Agent · V4 Skill Bundle 网络训练监控</Title>
          <Text type="secondary">
            config <Text code style={{ fontSize: 11 }}>{shortHash(data.config_hash)}</Text>
            · 8 Workflow → 4 Beta → 4 Alpha · qodercli DeepSeek-V4-Flash
          </Text>
        </div>
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', justifyContent: 'flex-end' }}>
          <Tag color={healthColor(data.runtime_health)}>{data.runtime_health}</Tag>
          <Tag>{data.runtime_health_reason}</Tag>
          <Button size="small" icon={<ReloadOutlined spin={isFetching} />} onClick={() => void refetch()}>刷新</Button>
          <Button size="small" onClick={onShowLegacy}>查看 V3 历史</Button>
        </div>
      </div>

      <Row gutter={[12, 12]}>
        <Col xs={12} sm={8} xl={4}><Card size="small"><Statistic title="成功 activation" value={summary.ledger_count} /></Card></Col>
        <Col xs={12} sm={8} xl={4}><Card size="small"><Statistic title="物理 turns" value={summary.physical_turns} /></Card></Col>
        <Col xs={12} sm={8} xl={4}><Card size="small"><Statistic title="工具调用" value={summary.tool_calls} /></Card></Col>
        <Col xs={12} sm={8} xl={4}><Card size="small"><Statistic title="tokens (in/out)" value={`${summary.input_tokens} / ${summary.output_tokens}`} valueStyle={{ fontSize: 20 }} /></Card></Col>
        <Col xs={12} sm={8} xl={4}><Card size="small"><Statistic title="修复被拒轮次" value={summary.repair_rejected_rounds} valueStyle={summary.repair_rejected_rounds ? { color: '#d48806' } : undefined} /></Card></Col>
        <Col xs={12} sm={8} xl={4}><Card size="small"><Statistic title="隔离 ledger" value={summary.quarantined_ledgers} valueStyle={summary.quarantined_ledgers ? { color: '#cf1322' } : undefined} /></Card></Col>
      </Row>

      <div style={{ marginTop: 10, marginBottom: 4 }}>
        <Space wrap size={4}>
          {Object.entries(summary.role_counts).map(([role, count]) => (
            <Tag key={role} color={ROLE_COLORS[role] || 'default'}>{role} {count}</Tag>
          ))}
          {summary.windows.map((window) => <Tag key={window}>{window}</Tag>)}
        </Space>
      </div>

      <Tabs
        activeKey={activeView}
        onChange={setActiveView}
        style={{ marginTop: 6 }}
        items={[
          { key: 'calls', label: `调用 input/output (${summary.ledger_count})` },
          { key: 'nodes', label: `节点矩阵 (${data.nodes.length})` },
          { key: 'quarantine', label: `隔离与修复 (${summary.quarantine_events})` },
          { key: 'stages', label: '阶段结果' },
        ]}
      />
      <UiErrorBoundary scope={`v4 ${activeView} 菜单`} resetKey={activeView}>
        <div style={{ paddingBottom: 16 }}>{views[activeView] || callsView}</div>
      </UiErrorBoundary>
      <Text type="secondary" style={{ display: 'block', marginTop: 10, fontSize: 11 }}>
        快照 {dayjs(data.snapshot_ts).format('YYYY-MM-DD HH:mm:ss')} · 前端更新 {dayjs(dataUpdatedAt).format('HH:mm:ss')} · 每 30 秒只读刷新 · 不触发训练或修改 ledger / checkpoint
      </Text>
    </div>
  );
};

export default AgentMarketResearchTrainingMonitorV4;
