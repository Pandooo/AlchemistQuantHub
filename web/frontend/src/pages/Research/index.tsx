import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  Menu,
  Spin,
  Empty,
  Typography,
  Tag,
  Descriptions,
  Space,
  Button,
  Modal,
  Form,
  Input,
  Select,
  message,
  Progress,
  Alert,
} from 'antd';
import {
  FunctionOutlined,
  ExperimentOutlined,
  DeploymentUnitOutlined,
  RightOutlined,
  FileSearchOutlined,
  AuditOutlined,
  PlusOutlined,
  CopyOutlined,
  RocketOutlined,
  CloseCircleOutlined,
  CheckCircleOutlined,
  DownOutlined as ChevronDown,
  UpOutlined as ChevronUp,
  CloseOutlined,
  HistoryOutlined,
} from '@ant-design/icons';
import { apiFetch } from '../../api/client';
import AgentEngineSelect, { useAgentEngine } from '../../components/shared/AgentEngineSelect';

const { Title, Paragraph, Text } = Typography;

interface PluginItem {
  name: string;
  version?: string;
  tier?: string;
  research_domain?: string | null;
  workflow_kind?: string | null;
  description?: string | null;
  skills?: unknown[];
  input_contracts?: unknown[];
  output_contracts?: unknown[];
  web_monitor?: { domain?: string; menu?: string; route_id?: string; status?: string } | null;
}

interface PluginListResp {
  items: PluginItem[];
  total: number;
}

const DOMAIN_META = {
  factor: { label: '因子', icon: <FunctionOutlined />, prefix: 'auto-factor-' },
  strategy: { label: '策略', icon: <ExperimentOutlined />, prefix: 'auto-strategy-' },
} as const;

type DomainKey = keyof typeof DOMAIN_META;

const groupPlugins = (items: PluginItem[]) => {
  const groups: Record<DomainKey, PluginItem[]> = { factor: [], strategy: [] };
  items.forEach((p) => {
    // 名字前缀优先；研究域兜底
    if (p.name.startsWith(DOMAIN_META.factor.prefix) || p.research_domain === 'factor') {
      groups.factor.push(p);
    } else if (p.name.startsWith(DOMAIN_META.strategy.prefix) || p.research_domain === 'strategy') {
      groups.strategy.push(p);
    }
  });
  return groups;
};

type ResearchPanel =
  | {
      id: string;
      kind: 'static-report';
      plugin: string;
      action: SkillAction;
      collapsed: boolean;
    }
  | {
      id: string;
      kind: 'live-run';
      runId: string;
      action: SkillAction;
      plugin?: string;
      collapsed: boolean;
    };

const PluginDetail: React.FC<{ plugin: PluginItem }> = ({ plugin }) => {
  const skills = (plugin.skills ?? []) as Array<string | { name?: string; description?: string }>;
  // 每个 plugin 独立的 panels — 切回该 plugin 仍能看到曾经打开的 run / 报告
  const [panelsByPlugin, setPanelsByPlugin] = useState<Record<string, ResearchPanel[]>>({});
  const [buildModalOpen, setBuildModalOpen] = useState(false);
  const { engine: agentEngine, setEngine: setAgentEngine, options: agentOptions } = useAgentEngine();

  const panels = panelsByPlugin[plugin.name] ?? [];

  const updatePanels = (updater: (prev: ResearchPanel[]) => ResearchPanel[]) =>
    setPanelsByPlugin((all) => ({ ...all, [plugin.name]: updater(all[plugin.name] ?? []) }));

  const togglePanel = (id: string) =>
    updatePanels((ps) => ps.map((p) => (p.id === id ? { ...p, collapsed: !p.collapsed } : p)));

  const closePanel = (id: string) => updatePanels((ps) => ps.filter((p) => p.id !== id));

  const openStaticReport = (action: SkillAction) => {
    const id = `static-report:${plugin.name}:${action}`;
    updatePanels((ps) => {
      if (ps.some((p) => p.id === id)) {
        // 已存在 → 展开 + 置顶
        const existing = ps.find((p) => p.id === id)!;
        return [...ps.filter((p) => p.id !== id), { ...existing, collapsed: false }];
      }
      return [
        ...ps,
        { id, kind: 'static-report', plugin: plugin.name, action, collapsed: false },
      ];
    });
  };

  const dispatchAndOpen = async (action: SkillAction) => {
    try {
      const resp = await apiFetch<{ run_id: string }>('/ops/scaffold/dispatch', {
        method: 'POST',
        body: JSON.stringify({ action, plugin: plugin.name, engine: agentEngine, model: 'sonnet' }),
      });
      message.success(`已启动 ${action} (${resp.run_id})`);
      updatePanels((ps) => [
        ...ps,
        {
          id: `live:${resp.run_id}`,
          kind: 'live-run',
          runId: resp.run_id,
          action,
          plugin: plugin.name,
          collapsed: false,
        },
      ]);
    } catch (e) {
      message.error(`启动失败: ${(e as Error).message}`);
    }
  };

  return (
    <div style={{ padding: 24, overflow: 'auto', height: '100%' }}>
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 16,
          marginBottom: 8,
          flexWrap: 'wrap',
        }}
      >
        <Space size="middle" wrap>
          <DeploymentUnitOutlined style={{ fontSize: 22, color: 'var(--accent)' }} />
          <Title level={3} style={{ margin: 0, color: 'var(--text)' }}>
            {plugin.name}
          </Title>
          {plugin.version ? <Tag color="blue">v{plugin.version}</Tag> : null}
          {plugin.tier ? <Tag>{plugin.tier}</Tag> : null}
          {plugin.research_domain ? <Tag color="purple">{plugin.research_domain}</Tag> : null}
          {plugin.workflow_kind ? <Tag color="geekblue">{plugin.workflow_kind}</Tag> : null}
        </Space>
        <Space size="small">
          <AgentEngineSelect
            value={agentEngine}
            onChange={setAgentEngine}
            options={agentOptions}
            width={150}
          />
          <Button
            icon={<FileSearchOutlined />}
            onClick={() => openStaticReport('workflow-audit')}
            title="读取并展示最新一份 workflow-audit 报告 (不实时跑)"
          >
            输出详情
          </Button>
          <Button
            icon={<AuditOutlined />}
            onClick={() => dispatchAndOpen('plugin-contract-audit')}
            title="启动 /auto-scaffold:plugin-contract-audit 实时审查, 完成后展示报告"
          >
            审查
          </Button>
          <Button
            type="primary"
            icon={<PlusOutlined />}
            onClick={() => setBuildModalOpen(true)}
          >
            新建
          </Button>
        </Space>
      </div>

      {plugin.description ? (
        <Paragraph type="secondary" style={{ marginTop: 8 }}>
          {plugin.description}
        </Paragraph>
      ) : null}

      <Descriptions
        bordered
        column={1}
        size="small"
        style={{ marginTop: 16 }}
        labelStyle={{ width: 140 }}
      >
        <Descriptions.Item label="Skill 数">{skills.length}</Descriptions.Item>
        <Descriptions.Item label="输入契约">
          {(plugin.input_contracts ?? []).length || '—'}
        </Descriptions.Item>
        <Descriptions.Item label="输出契约">
          {(plugin.output_contracts ?? []).length || '—'}
        </Descriptions.Item>
        <Descriptions.Item label="Web 监控">
          {plugin.web_monitor?.menu ? (
            <Space>
              <Tag color="cyan">{plugin.web_monitor.menu}</Tag>
              <Text type="secondary">{plugin.web_monitor.route_id}</Text>
              <Tag color={plugin.web_monitor.status === 'registered' ? 'green' : 'orange'}>
                {plugin.web_monitor.status ?? 'n/a'}
              </Tag>
            </Space>
          ) : (
            '—'
          )}
        </Descriptions.Item>
      </Descriptions>

      {skills.length > 0 ? (
        <div style={{ marginTop: 24 }}>
          <Title level={5} style={{ color: 'var(--text)' }}>
            Skills
          </Title>
          <Space size={[8, 8]} wrap>
            {skills.map((s, i) => {
              const name = typeof s === 'string' ? s : s.name ?? `skill-${i}`;
              return <Tag key={`${name}-${i}`}>{name}</Tag>;
            })}
          </Space>
        </div>
      ) : null}

      <PluginFlow pluginName={plugin.name} />

      {panels.map((p) =>
        p.kind === 'static-report' ? (
          <StaticReportPanel
            key={p.id}
            plugin={p.plugin}
            action={p.action}
            collapsed={p.collapsed}
            onToggle={() => togglePanel(p.id)}
            onClose={() => closePanel(p.id)}
          />
        ) : (
          <SkillRunPanel
            key={p.id}
            runId={p.runId}
            action={p.action}
            collapsed={p.collapsed}
            onToggle={() => togglePanel(p.id)}
            onClose={() => closePanel(p.id)}
          />
        ),
      )}

      <PluginBuildModal
        open={buildModalOpen}
        onClose={() => setBuildModalOpen(false)}
        onDispatched={(runId) => {
          setBuildModalOpen(false);
          updatePanels((ps) => [
            ...ps,
            {
              id: `live:${runId}`,
              kind: 'live-run',
              runId,
              action: 'plugin-build',
              plugin: plugin.name,
              collapsed: false,
            },
          ]);
        }}
        defaultDomain={
          plugin.research_domain === 'factor' || plugin.research_domain === 'strategy'
            ? plugin.research_domain
            : undefined
        }
      />
    </div>
  );
};

type SkillAction = 'workflow-audit' | 'plugin-contract-audit' | 'plugin-build';
type EngineName = 'claude' | 'codex';

const ACTION_LABEL: Record<SkillAction, string> = {
  'workflow-audit': '工作流审计 (详情)',
  'plugin-contract-audit': '契约审计',
  'plugin-build': 'Plugin 构建',
};

interface ScaffoldRunStatus {
  run_id: string;
  state: {
    status: 'running' | 'done' | 'failed';
    label?: string;
    started_at?: string;
    finished_at?: string;
    last_message?: string;
    steps_done?: number;
    expected_steps?: number;
  };
  dispatch: {
    action?: SkillAction;
    plugin?: string;
    engine?: EngineName;
    pid?: number;
    started_at?: string;
  };
  log: {
    path?: string | null;
    size_bytes: number;
    total_lines: number;
    tail: string;
  };
  report: { kind: 'html' | 'json'; path: string } | null;
  report_content: string | null;
}

const PanelShell: React.FC<{
  header: React.ReactNode;
  collapsed: boolean;
  onToggle: () => void;
  onClose: () => void;
  children: React.ReactNode;
}> = ({ header, collapsed, onToggle, onClose, children }) => (
  <div
    style={{
      marginTop: 24,
      border: '1px solid var(--line)',
      borderRadius: 10,
      background: 'var(--bg-panel)',
      overflow: 'hidden',
    }}
  >
    <div
      style={{
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        padding: '10px 14px',
        borderBottom: collapsed ? 'none' : '1px solid var(--line)',
        background: 'var(--bg-sidebar)',
        gap: 8,
        cursor: 'pointer',
      }}
      onClick={onToggle}
    >
      <div style={{ flex: 1, minWidth: 0, overflow: 'hidden' }}>{header}</div>
      <Space size={2} onClick={(e) => e.stopPropagation()}>
        <Button
          type="text"
          size="small"
          icon={collapsed ? <ChevronDown /> : <ChevronUp />}
          onClick={onToggle}
          title={collapsed ? '展开' : '最小化'}
        />
        <Button
          type="text"
          size="small"
          icon={<CloseOutlined />}
          onClick={onClose}
          title="关闭"
        />
      </Space>
    </div>
    {collapsed ? null : children}
  </div>
);

interface ReportBlockProps {
  kind: 'html' | 'json';
  content: string;
  path: string;
}

const ReportBlock: React.FC<ReportBlockProps> = ({ kind, content, path }) => (
  <div style={{ marginTop: 12 }}>
    <Space size="small" style={{ marginBottom: 8 }} wrap>
      <Text strong style={{ color: 'var(--text)' }}>
        报告
      </Text>
      <Text type="secondary" style={{ fontSize: 11 }} code>
        {path}
      </Text>
      <Tag color={kind === 'html' ? 'blue' : 'purple'}>{kind.toUpperCase()}</Tag>
    </Space>
    {kind === 'html' ? (
      <iframe
        title="report"
        srcDoc={content}
        sandbox="allow-same-origin"
        style={{
          width: '100%',
          height: 680,
          border: '1px solid var(--line)',
          borderRadius: 6,
          background: '#fff',
        }}
      />
    ) : (
      <pre
        style={{
          background: 'var(--bg-panel)',
          border: '1px solid var(--line)',
          borderRadius: 6,
          padding: 12,
          fontSize: 12,
          maxHeight: 560,
          overflow: 'auto',
        }}
      >
        {(() => {
          try {
            return JSON.stringify(JSON.parse(content), null, 2);
          } catch {
            return content;
          }
        })()}
      </pre>
    )}
  </div>
);

interface LatestReportResp {
  plugin: string;
  action: SkillAction;
  path: string;
  kind: 'html' | 'json';
  mtime: string | null;
  content: string;
}

const StaticReportPanel: React.FC<{
  plugin: string;
  action: SkillAction;
  collapsed: boolean;
  onToggle: () => void;
  onClose: () => void;
}> = ({ plugin, action, collapsed, onToggle, onClose }) => {
  const { data, isLoading, isError, error } = useQuery<LatestReportResp>({
    queryKey: ['ops', 'latest-report', plugin, action],
    queryFn: () =>
      apiFetch<LatestReportResp>(
        `/ops/scaffold/latest-report?plugin=${encodeURIComponent(plugin)}&action=${action}`,
      ),
    retry: false,
  });

  const header = (
    <Space size="small" wrap>
      <Tag color="cyan" icon={<HistoryOutlined />}>
        最新报告 · {ACTION_LABEL[action]}
      </Tag>
      <Tag>{plugin}</Tag>
      {data?.mtime ? (
        <Text type="secondary" style={{ fontSize: 12 }}>
          生成于 {data.mtime}
        </Text>
      ) : null}
    </Space>
  );

  return (
    <PanelShell header={header} collapsed={collapsed} onToggle={onToggle} onClose={onClose}>
      <div style={{ padding: 12 }}>
        {isLoading ? (
          <div style={{ textAlign: 'center', padding: 24 }}>
            <Spin />
          </div>
        ) : isError ? (
          <Alert
            type="info"
            showIcon
            message="尚无报告"
            description={
              (error as Error)?.message ||
              '请先点「审查」实时跑一次, 或在终端运行 /auto-scaffold:workflow-audit 生成报告.'
            }
          />
        ) : data ? (
          <ReportBlock kind={data.kind} content={data.content} path={data.path} />
        ) : null}
      </div>
    </PanelShell>
  );
};

const SkillRunPanel: React.FC<{
  runId: string;
  action: SkillAction;
  collapsed: boolean;
  onToggle: () => void;
  onClose: () => void;
}> = ({ runId, action, collapsed, onToggle, onClose }) => {
  const [status, setStatus] = useState<ScaffoldRunStatus | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const timerRef = useRef<number | null>(null);

  useEffect(() => {
    let stopped = false;
    const tick = async () => {
      try {
        const resp = await apiFetch<ScaffoldRunStatus>(
          `/ops/scaffold/run-status/${runId}?tail=300`,
        );
        if (!stopped) setStatus(resp);
        if (!stopped && resp.state?.status === 'running') {
          timerRef.current = window.setTimeout(tick, 2000);
        }
      } catch (e) {
        if (!stopped) setErr((e as Error).message);
      }
    };
    tick();
    return () => {
      stopped = true;
      if (timerRef.current) window.clearTimeout(timerRef.current);
    };
  }, [runId]);

  const isRunning = status?.state?.status === 'running';
  const isDone = status?.state?.status === 'done';
  const isFailed = status?.state?.status === 'failed';

  const header = (
    <Space size="small" wrap>
      <Tag
        color={isDone ? 'green' : isFailed ? 'red' : 'processing'}
        icon={
          isDone ? (
            <CheckCircleOutlined />
          ) : isFailed ? (
            <CloseCircleOutlined />
          ) : (
            <RocketOutlined spin />
          )
        }
      >
        {ACTION_LABEL[action]}
      </Tag>
      <Text type="secondary" style={{ fontSize: 12 }} code>
        {runId}
      </Text>
      {status?.dispatch?.engine ? <Tag>{status.dispatch.engine}</Tag> : null}
      {status?.dispatch?.plugin ? <Tag>{status.dispatch.plugin}</Tag> : null}
      {status?.state?.last_message ? (
        <Text type="secondary" style={{ fontSize: 12 }}>
          {status.state.last_message}
        </Text>
      ) : null}
    </Space>
  );

  return (
    <PanelShell header={header} collapsed={collapsed} onToggle={onToggle} onClose={onClose}>
      <div style={{ padding: 12 }}>
        {err ? <Alert type="error" message={err} showIcon style={{ marginBottom: 12 }} /> : null}

        {isRunning ? (
          <Progress
            percent={
              status?.state?.expected_steps
                ? Math.round(
                    ((status.state.steps_done ?? 0) / status.state.expected_steps) * 100,
                  )
                : undefined
            }
            status="active"
            size="small"
          />
        ) : null}

        {status?.log?.tail ? (
          <details open={isRunning} style={{ marginTop: 8 }}>
            <summary style={{ cursor: 'pointer', fontSize: 12, color: 'var(--muted)' }}>
              Session 日志 ({status.log.total_lines} 行 / {status.log.size_bytes} bytes)
            </summary>
            <pre
              style={{
                marginTop: 6,
                maxHeight: 220,
                overflow: 'auto',
                background: '#0f172a',
                color: '#e2e8f0',
                padding: 10,
                borderRadius: 6,
                fontSize: 11,
                lineHeight: 1.5,
                whiteSpace: 'pre-wrap',
                wordBreak: 'break-word',
              }}
            >
              {status.log.tail}
            </pre>
          </details>
        ) : null}

        {status?.report && status?.report_content ? (
          <ReportBlock
            kind={status.report.kind}
            content={status.report_content}
            path={status.report.path}
          />
        ) : isDone ? (
          <Alert
            type="warning"
            style={{ marginTop: 12 }}
            message="run 已 done, 但未找到关联报告产物 — 请检查 logs/plugin_audit_report/ 或 .platform/scaffold_reports/"
            showIcon
          />
        ) : null}
      </div>
    </PanelShell>
  );
};

const PluginBuildModal: React.FC<{
  open: boolean;
  onClose: () => void;
  onDispatched: (runId: string) => void;
  defaultDomain?: string;
}> = ({ open, onClose, onDispatched, defaultDomain }) => {
  const [form] = Form.useForm();
  const [promptPreview, setPromptPreview] = useState('');
  const [previewLoading, setPreviewLoading] = useState(false);
  const { engine: agentEngine, setEngine: setAgentEngine, options: agentOptions } = useAgentEngine();

  useEffect(() => {
    if (!open) return;
    form.setFieldsValue({
      name: '',
      domain: defaultDomain ?? 'factor',
    });
    setPromptPreview('');
  }, [open, defaultDomain, form]);

  const refreshPrompt = async () => {
    const vals = await form.validateFields().catch(() => null);
    if (!vals) return;
    setPreviewLoading(true);
    try {
      const resp = await apiFetch<{ prompt: string }>(
        '/ops/scaffold/build-prompt',
        {
          method: 'POST',
          body: JSON.stringify({ build_args: vals }),
        },
      );
      setPromptPreview(resp.prompt);
    } catch (e) {
      message.error(`生成 prompt 失败: ${(e as Error).message}`);
    } finally {
      setPreviewLoading(false);
    }
  };

  const dispatchEngine = async () => {
    const vals = await form.validateFields().catch(() => null);
    if (!vals) return;
    try {
      const resp = await apiFetch<{ run_id: string }>(
        '/ops/scaffold/dispatch',
        {
          method: 'POST',
          body: JSON.stringify({
            action: 'plugin-build',
            build_args: vals,
            engine: agentEngine,
            model: 'sonnet',
          }),
        },
      );
      message.success(`已用 ${agentEngine} 启动 plugin-build (${resp.run_id})`);
      onDispatched(resp.run_id);
    } catch (e) {
      message.error(`启动失败: ${(e as Error).message}`);
    }
  };

  const copyPrompt = async () => {
    if (!promptPreview) {
      await refreshPrompt();
    }
    const text = promptPreview;
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      message.success('prompt 已复制到剪贴板');
    } catch {
      message.warning('复制失败, 请手动选中文本复制');
    }
  };

  return (
    <Modal
      open={open}
      onCancel={onClose}
      title="新建研究方法 plugin (/auto-scaffold:plugin-build)"
      width={720}
      footer={null}
      destroyOnClose
    >
      <Form
        form={form}
        layout="vertical"
        onValuesChange={() => setPromptPreview('')}
      >
        <Form.Item
          label="plugin 名"
          name="name"
          rules={[
            { required: true, message: '请填写 plugin 名' },
            { pattern: /^auto-[a-z][a-z0-9-]*$/, message: '必须形如 auto-factor-xxx / auto-strategy-xxx' },
          ]}
        >
          <Input placeholder="例如 auto-factor-myway / auto-strategy-myway" />
        </Form.Item>

        <Form.Item label="研究域 (domain)" name="domain" rules={[{ required: true, message: '请选择研究域' }]}>
          <Select
            placeholder="factor / strategy"
            options={[
              { value: 'factor', label: 'factor (因子研究范式)' },
              { value: 'strategy', label: 'strategy (策略研究范式)' },
            ]}
          />
        </Form.Item>

        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 12 }}
          message="tier 固定为 private (Web 入口只允许私域研究范式)"
        />

        <Space style={{ marginBottom: 12 }}>
          <Button onClick={refreshPrompt} loading={previewLoading}>
            预览 prompt
          </Button>
          <Button icon={<CopyOutlined />} onClick={copyPrompt}>
            复制 prompt
          </Button>
        </Space>

        {promptPreview ? (
          <pre
            style={{
              background: 'var(--bg-panel)',
              border: '1px solid var(--line)',
              borderRadius: 6,
              padding: 12,
              fontSize: 12,
              maxHeight: 220,
              overflow: 'auto',
              whiteSpace: 'pre-wrap',
            }}
          >
            {promptPreview}
          </pre>
        ) : null}

        <div style={{ marginTop: 16, textAlign: 'right' }}>
          <Space>
            <AgentEngineSelect
              value={agentEngine}
              onChange={setAgentEngine}
              options={agentOptions}
              width={150}
            />
            <Button type="primary" icon={<RocketOutlined />} onClick={dispatchEngine}>
              发起 agent
            </Button>
          </Space>
        </div>
      </Form>
    </Modal>
  );
};

interface PluginDocResp {
  plugin: string;
  source: string | null;
  section_title: string | null;
  ascii: string;
  phases: Array<{ num: string; name: string }>;
}

const KEYWORD_PHASES = ['spec', 'construct', 'backtest', 'align', 'standard', 'experience', 'ops'];

const PHASE_COLORS: Record<string, { bg: string; border: string; text: string }> = {
  spec:       { bg: '#eef2ff', border: '#a5b4fc', text: '#3730a3' },
  construct:  { bg: '#ecfeff', border: '#67e8f9', text: '#155e75' },
  backtest:   { bg: '#fef3c7', border: '#fcd34d', text: '#92400e' },
  align:      { bg: '#fce7f3', border: '#f9a8d4', text: '#9d174d' },
  standard:   { bg: '#dcfce7', border: '#86efac', text: '#166534' },
  experience: { bg: '#ede9fe', border: '#c4b5fd', text: '#5b21b6' },
  ops:        { bg: '#f1f5f9', border: '#cbd5e1', text: '#334155' },
};

function escapeHtml(s: string): string {
  return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

function highlightLine(line: string): string {
  let s = escapeHtml(line);

  // [节点] — 入口/出口节点
  s = s.replace(/\[([^\]]+)\]/g, '<span class="flow-node">[$1]</span>');

  // Phase N / Step N
  s = s.replace(/(Phase\s*\d+|Step\s*\d+)/g, '<span class="flow-phase-tag">$1</span>');

  // CP0/CP1/CP2/CP1-3
  s = s.replace(/\bCP\d+(?:-\d+)?\b/g, '<span class="flow-cp">$&</span>');

  // 关键词 phase 名 (按 word boundary; 与上面 phase-tag 不冲突)
  for (const w of KEYWORD_PHASES) {
    const re = new RegExp(`(?<![\\w-])${w}(?![\\w-])`, 'g');
    s = s.replace(re, `<span class="flow-kw flow-kw-${w}">${w}</span>`);
  }

  // 树状连线 / 箭头淡化
  s = s.replace(/([│├└─▼←→])/g, '<span class="flow-line">$1</span>');

  // 行内代码 `xxx`
  s = s.replace(/`([^`]+)`/g, '<code class="flow-code">$1</code>');

  return s;
}

const FlowStyles: React.FC = () => (
  <style>{`
    .flow-chip-row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 16px; }
    .flow-chip { display: flex; flex-direction: column; align-items: center; padding: 8px 14px;
                 border-radius: 10px; border: 1px solid var(--c-border, #cbd5e1);
                 background: var(--c-bg, #f8fafc); min-width: 96px; box-shadow: 0 1px 2px rgba(0,0,0,0.04); }
    .flow-chip .chip-num { font-size: 11px; color: var(--c-text, #64748b); letter-spacing: 0.5px; }
    .flow-chip .chip-name { font-size: 14px; font-weight: 600; color: var(--c-text, #0f172a); margin-top: 2px;
                            font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
    .flow-arrow { color: var(--muted); font-size: 14px; }
    .flow-ascii-wrap { position: relative; border: 1px solid var(--line); border-radius: 10px;
                       background: var(--bg-panel); padding: 16px 20px; overflow: auto; max-height: 560px;
                       box-shadow: 0 1px 3px rgba(0,0,0,0.04); }
    .flow-ascii { font-family: ui-monospace, SFMono-Regular, Menlo, "Consolas", monospace;
                  font-size: 12.5px; line-height: 1.6; white-space: pre; color: var(--text); }
    .flow-node { display: inline; padding: 1px 8px; border-radius: 5px;
                 background: #1e293b; color: #f8fafc; font-weight: 600; font-size: 12px; }
    .flow-phase-tag { display: inline; padding: 0 6px; border-radius: 4px;
                      background: #fde68a; color: #78350f; font-weight: 600; }
    .flow-cp { display: inline; padding: 0 5px; border-radius: 3px;
               background: #fee2e2; color: #991b1b; font-weight: 600; font-size: 11px; }
    .flow-kw { padding: 0 4px; border-radius: 3px; font-weight: 600; }
    .flow-kw-spec       { background:#eef2ff; color:#3730a3; }
    .flow-kw-construct  { background:#ecfeff; color:#155e75; }
    .flow-kw-backtest   { background:#fef3c7; color:#92400e; }
    .flow-kw-align      { background:#fce7f3; color:#9d174d; }
    .flow-kw-standard   { background:#dcfce7; color:#166534; }
    .flow-kw-experience { background:#ede9fe; color:#5b21b6; }
    .flow-kw-ops        { background:#f1f5f9; color:#334155; }
    .flow-line { color: var(--muted); opacity: 0.55; }
    .flow-code { font-family: inherit; padding: 0 4px; border-radius: 3px;
                 background: rgba(148,163,184,0.18); font-size: 11.5px; }
    [data-theme="dark"] .flow-chip, [data-theme="cyberpunk"] .flow-chip {
      background: rgba(255,255,255,0.05); border-color: rgba(255,255,255,0.15);
    }
    [data-theme="dark"] .flow-node, [data-theme="cyberpunk"] .flow-node {
      background: #e2e8f0; color: #0f172a;
    }
  `}</style>
);

const PluginFlow: React.FC<{ pluginName: string }> = ({ pluginName }) => {
  const { data, isLoading, isError } = useQuery<PluginDocResp>({
    queryKey: ['ops', 'plugin-doc', pluginName],
    queryFn: () => apiFetch<PluginDocResp>(`/ops/plugin-doc/${pluginName}`),
  });

  if (isLoading) {
    return (
      <div style={{ marginTop: 24, textAlign: 'center', padding: 24 }}>
        <Spin />
      </div>
    );
  }
  if (isError || !data?.ascii) {
    return (
      <div style={{ marginTop: 24, padding: 16, border: '1px dashed var(--line)', borderRadius: 8 }}>
        <Text type="secondary">该 plugin 暂未在 `commands/*.md` §2 提供 ASCII 流程图。</Text>
      </div>
    );
  }

  const lines = data.ascii.split('\n');

  return (
    <div style={{ marginTop: 24 }}>
      <FlowStyles />

      <Space size="small" style={{ marginBottom: 8 }}>
        <Title level={5} style={{ margin: 0, color: 'var(--text)' }}>
          流水线
        </Title>
        {data.section_title ? (
          <Text type="secondary" style={{ fontSize: 12 }}>
            {data.section_title.replace(/^##\s*/, '')}
          </Text>
        ) : null}
        {data.source ? (
          <Text type="secondary" style={{ fontSize: 11 }} code>
            {data.source}
          </Text>
        ) : null}
      </Space>

      {data.phases.length > 0 ? (
        <div
          className="flow-chip-row"
          style={
            {
              '--c-bg': 'var(--bg-panel)',
              '--c-border': 'var(--line)',
              '--c-text': 'var(--text)',
            } as React.CSSProperties
          }
        >
          {data.phases.map((p, i) => {
            const palette = PHASE_COLORS[p.name?.toLowerCase()] ?? PHASE_COLORS.ops;
            return (
              <React.Fragment key={`${p.num}-${i}`}>
                {i > 0 ? (
                  <span className="flow-arrow">
                    <RightOutlined />
                  </span>
                ) : null}
                <div
                  className="flow-chip"
                  style={{
                    background: palette.bg,
                    borderColor: palette.border,
                    color: palette.text,
                  }}
                >
                  <span className="chip-num" style={{ color: palette.text, opacity: 0.7 }}>
                    Phase {p.num}
                  </span>
                  <span className="chip-name" style={{ color: palette.text }}>
                    {p.name || '—'}
                  </span>
                </div>
              </React.Fragment>
            );
          })}
        </div>
      ) : null}

      <div className="flow-ascii-wrap">
        <div className="flow-ascii">
          {lines.map((line, i) => (
            <div key={i} dangerouslySetInnerHTML={{ __html: highlightLine(line) || '&nbsp;' }} />
          ))}
        </div>
      </div>
    </div>
  );
};

const ResearchPage: React.FC = () => {
  const { data, isLoading, isError } = useQuery<PluginListResp>({
    queryKey: ['ops', 'plugins', 'research-paradigm'],
    queryFn: () => apiFetch<PluginListResp>('/ops/plugins?tier=public,private'),
  });

  const groups = useMemo(() => groupPlugins(data?.items ?? []), [data]);
  const allDomains: DomainKey[] = ['factor', 'strategy'];

  const firstPluginKey = useMemo(() => {
    for (const d of allDomains) {
      if (groups[d].length) return `${d}::${groups[d][0].name}`;
    }
    return undefined;
  }, [groups]);

  const [selectedKey, setSelectedKey] = useState<string | undefined>(undefined);
  const activeKey = selectedKey ?? firstPluginKey;

  const activePlugin = useMemo(() => {
    if (!activeKey) return undefined;
    const [domain, name] = activeKey.split('::') as [DomainKey, string];
    return groups[domain]?.find((p) => p.name === name);
  }, [activeKey, groups]);

  const menuItems = allDomains.map((d) => {
    const meta = DOMAIN_META[d];
    const children = groups[d].map((p) => ({
      key: `${d}::${p.name}`,
      label: p.name,
    }));
    return {
      key: d,
      icon: meta.icon,
      label: meta.label,
      children: children.length ? children : [{ key: `${d}::__empty`, label: '（暂无插件）', disabled: true }],
    };
  });

  const openKeys = allDomains.filter((d) => groups[d].length > 0);

  return (
    <div style={{ display: 'flex', flex: 1, overflow: 'hidden' }}>
      <div
        style={{
          width: 260,
          background: 'var(--bg-sidebar)',
          borderRight: '1px solid var(--line)',
          display: 'flex',
          flexDirection: 'column',
          minHeight: 0,
        }}
      >
        <div
          style={{
            padding: '12px 16px',
            borderBottom: '1px solid var(--line)',
            color: 'var(--text)',
            fontWeight: 600,
          }}
        >
          研究方法
        </div>
        <div style={{ flex: 1, overflow: 'auto' }}>
          {isLoading ? (
            <div style={{ padding: 24, textAlign: 'center' }}>
              <Spin />
            </div>
          ) : isError ? (
            <div style={{ padding: 16, color: 'var(--rd, #cc4444)' }}>plugin 列表加载失败</div>
          ) : (
            <Menu
              mode="inline"
              selectedKeys={activeKey ? [activeKey] : []}
              defaultOpenKeys={openKeys}
              onClick={({ key }) => {
                if (typeof key === 'string' && !key.endsWith('::__empty')) setSelectedKey(key);
              }}
              items={menuItems}
              style={{ borderRight: 0, background: 'transparent' }}
            />
          )}
        </div>
      </div>

      <div style={{ flex: 1, overflow: 'hidden', display: 'flex', flexDirection: 'column', minHeight: 0 }}>
        {activePlugin ? (
          <PluginDetail plugin={activePlugin} />
        ) : (
          <div
            style={{
              flex: 1,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              color: 'var(--muted)',
            }}
          >
            <Empty description="选择左侧研究方法插件查看详情" />
          </div>
        )}
      </div>
    </div>
  );
};

export default ResearchPage;
