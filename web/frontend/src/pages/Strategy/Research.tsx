import React, { useEffect, useMemo, useState } from 'react';
import {
  Alert,
  Button,
  Empty,
  Input,
  message,
  Modal,
  Pagination,
  Radio,
  Select,
  Space,
  Spin,
  Steps,
  Tag,
  Typography,
  Upload,
} from 'antd';
import type { UploadProps } from 'antd';
import {
  ArrowLeftOutlined,
  CheckCircleOutlined,
  CopyOutlined,
  EditOutlined,
  FileSearchOutlined,
  FilterOutlined,
  FundOutlined,
  ReloadOutlined,
  RightOutlined,
  SearchOutlined,
  SendOutlined,
  UploadOutlined,
} from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '../../api/client';
import AgentEngineSelect, { useAgentEngine } from '../../components/shared/AgentEngineSelect';

const { Text, Title } = Typography;
const { TextArea } = Input;
const { Dragger } = Upload;

type SourceType = 'pool' | 'upload' | 'text';

interface PluginItem {
  name: string;
  version?: string;
  tier?: string;
  research_domain?: string | null;
  workflow_kind?: string | null;
  description?: string | null;
  skills?: Array<string | { name?: string; description?: string }>;
  input_contracts?: unknown[];
  output_contracts?: unknown[];
}

interface PluginListResp {
  items: PluginItem[];
  total: number;
}

interface LiteratureItem {
  doc_id: string;
  title: string;
  author: string;
  institution: string;
  publish_date: string;
  tags: string[];
  category: string;
  strategy_type: string;
  linked_strategy: string;
  report_pages: number | null;
  review_summary: string;
  promoted_at: string;
  file_path: string;
  factor_match: boolean;
  strategy_match: boolean;
}

interface LiteratureResponse {
  items: LiteratureItem[];
  total: number;
}

interface FiltersResponse {
  institutions: string[];
  strategy_types: string[];
}

interface UploadResponse {
  doc_id: string;
  title: string;
  file_path: string;
  abs_path: string;
  added_at: string;
  duplicate: boolean;
}

interface ResearchInitDispatchResponse {
  task_id: string;
  pid: number;
  session_id: string;
  worktree: string;
  branch: string;
  log_file: string;
  resume_command: string;
  resume_hint: string;
}

interface ResearchPromptResponse {
  prompt: string;
  llm_ok: boolean;
  model: string;
  agent?: string;
  fallback_reason?: string;
}

const SOURCE_OPTIONS: Array<{ value: SourceType; label: string; icon: React.ReactNode; note: string }> = [
  {
    value: 'pool',
    label: '报告池',
    icon: <FileSearchOutlined />,
    note: '从已进入研究池的报告中选择素材',
  },
  {
    value: 'upload',
    label: '上传报告',
    icon: <UploadOutlined />,
    note: '多篇报告合并生成同一个策略任务',
  },
  {
    value: 'text',
    label: '文本描述',
    icon: <EditOutlined />,
    note: '仅用研究想法或策略描述启动',
  },
];

const SOURCE_LABEL: Record<SourceType, string> = {
  pool: '报告池',
  upload: '自主上传报告',
  text: '文本描述',
};

const STRATEGY_TYPE_LABELS: Record<string, string> = {
  factor: '因子',
  timing: '择时',
  rotation: '轮动',
  stock_selection: '选股',
  cta: 'CTA',
  fund: '基金',
  tool: '工具',
  hybrid: '混合',
};

const PAGE_SIZE = 20;

const pluginSkillName = (skill: string | { name?: string }) =>
  typeof skill === 'string' ? skill : (skill.name || 'unknown');

const Research: React.FC = () => {
  const [currentStep, setCurrentStep] = useState(0);
  const [selectedPluginName, setSelectedPluginName] = useState('');
  const [sourceType, setSourceType] = useState<SourceType>('pool');
  const [selectedDocIds, setSelectedDocIds] = useState<string[]>([]);
  const [selectedDocsById, setSelectedDocsById] = useState<Record<string, LiteratureItem>>({});
  const [uploadedDocs, setUploadedDocs] = useState<UploadResponse[]>([]);
  const [uploadingCount, setUploadingCount] = useState(0);
  const [searchText, setSearchText] = useState('');
  const [strategyType, setStrategyType] = useState('');
  const [institution, setInstitution] = useState('');
  const [showFilters, setShowFilters] = useState(false);
  const [currentPage, setCurrentPage] = useState(1);
  const [reportDescription, setReportDescription] = useState('');
  const [textDescription, setTextDescription] = useState('');
  const [promptContent, setPromptContent] = useState('');
  const [promptMeta, setPromptMeta] = useState<ResearchPromptResponse | null>(null);
  const [generatingPrompt, setGeneratingPrompt] = useState(false);
  const [dispatching, setDispatching] = useState(false);
  const { engine: agentEngine, setEngine: setAgentEngine, options: agentOptions } = useAgentEngine();

  const { data: pluginData, isLoading: loadingPlugins } = useQuery({
    queryKey: ['strategy-init-plugins'],
    queryFn: () => apiFetch<PluginListResp>('/ops/plugins?tier=public,private'),
  });

  const { data: literatureData, isLoading: loadingLiterature } = useQuery({
    queryKey: ['strategy-init-literature', searchText, strategyType, institution],
    queryFn: () => {
      const params = new URLSearchParams();
      if (searchText) params.set('q', searchText);
      if (strategyType) params.set('strategy_type', strategyType);
      if (institution) params.set('institution', institution);
      const qs = params.toString();
      return apiFetch<LiteratureResponse>(`/literature/research${qs ? `?${qs}` : ''}`);
    },
  });

  const { data: filtersData } = useQuery({
    queryKey: ['literature-filters'],
    queryFn: () => apiFetch<FiltersResponse>('/literature/filters'),
  });

  const strategyPlugins = useMemo(
    () => (pluginData?.items || []).filter((plugin) =>
      !plugin.name.includes('alias')
      && (plugin.name.startsWith('auto-strategy') || plugin.research_domain === 'strategy')),
    [pluginData],
  );

  useEffect(() => {
    if (!selectedPluginName && strategyPlugins.length > 0) {
      setSelectedPluginName(strategyPlugins[0].name);
    }
  }, [strategyPlugins, selectedPluginName]);

  const selectedPlugin = useMemo(
    () => strategyPlugins.find((plugin) => plugin.name === selectedPluginName) || null,
    [strategyPlugins, selectedPluginName],
  );

  const literatureItems = literatureData?.items || [];
  const literatureTotal = literatureData?.total || 0;
  const pagedLiteratureItems = literatureItems.slice((currentPage - 1) * PAGE_SIZE, currentPage * PAGE_SIZE);
  const selectedPoolDocs = useMemo(
    () => selectedDocIds.map((docId) => selectedDocsById[docId]).filter(Boolean),
    [selectedDocIds, selectedDocsById],
  );

  const uploading = uploadingCount > 0;
  const sourceDocIds = sourceType === 'pool'
    ? selectedDocIds
    : uploadedDocs.map((doc) => doc.doc_id);

  const canProceedMethod = !!selectedPlugin;
  const canProceedSource =
    sourceType === 'pool'
      ? selectedDocIds.length > 0
      : sourceType === 'upload'
        ? uploadedDocs.length > 0
        : textDescription.trim().length > 0;

  const handleUpload: UploadProps['customRequest'] = async ({ file, onSuccess, onError }) => {
    const f = file as File;
    setUploadingCount((count) => count + 1);
    try {
      const formData = new FormData();
      formData.append('file', f);
      const res = await fetch('/api/literature/upload', { method: 'POST', body: formData });
      if (!res.ok) {
        const text = await res.text().catch(() => res.statusText);
        throw new Error(text || `上传失败 (HTTP ${res.status})`);
      }
      const resp: UploadResponse = await res.json();
      setUploadedDocs((prev) => {
        if (prev.some((doc) => doc.doc_id === resp.doc_id)) return prev;
        return [...prev, resp];
      });
      if (resp.duplicate) {
        message.info(`同名文件已存在, 复用 ${resp.doc_id}`);
      } else {
        message.success(`上传成功: ${resp.title}`);
      }
      onSuccess?.(resp);
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      message.error(msg);
      onError?.(err as Error);
    } finally {
      setUploadingCount((count) => Math.max(0, count - 1));
    }
  };

  const generatePrompt = async () => {
    if (!selectedPlugin) return;
    setGeneratingPrompt(true);
    try {
      const resp = await apiFetch<ResearchPromptResponse>('/strategy/research-init/build-prompt', {
        method: 'POST',
        body: JSON.stringify({
          plugin: selectedPlugin.name,
          source_type: sourceType,
          doc_ids: sourceDocIds,
          report_description: reportDescription,
          text_description: textDescription,
          agent: agentEngine,
        }),
      });
      setPromptContent(resp.prompt);
      setPromptMeta(resp);
      if (resp.llm_ok) {
        message.success(`${resp.model || 'agent'} 已生成 Prompt`);
      } else {
        message.warning(resp.fallback_reason || 'agent 生成失败, 已回退到保底 Prompt');
      }
      setCurrentStep(2);
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      Modal.error({ title: 'Prompt 生成失败', content: msg });
    } finally {
      setGeneratingPrompt(false);
    }
  };

  const nextDisabled =
    currentStep === 0 ? !canProceedMethod
      : currentStep === 1 ? !canProceedSource
        : !promptContent.trim();

  const handleNext = async () => {
    if (currentStep === 0) {
      setCurrentStep(1);
      return;
    }
    if (currentStep === 1) {
      await generatePrompt();
    }
  };

  const handleBack = () => {
    if (currentStep > 0) setCurrentStep(currentStep - 1);
  };

  const handleDispatch = async () => {
    if (!selectedPlugin) return;
    if (!promptContent.trim()) {
      message.warning('Prompt 不能为空');
      return;
    }
    setDispatching(true);
    try {
      const resp = await apiFetch<ResearchInitDispatchResponse>('/strategy/research-init/dispatch', {
        method: 'POST',
        body: JSON.stringify({
          plugin: selectedPlugin.name,
          source_type: sourceType,
          doc_ids: sourceDocIds,
          prompt: promptContent,
          agent: agentEngine,
        }),
      });
      Modal.success({
        title: '策略研究任务已提交',
        width: 680,
        content: (
          <div style={{ fontSize: 13, lineHeight: 1.7 }}>
            <p style={{ marginBottom: 12 }}>
              Agent 已在独立 worktree 中启动, 可通过下方提示接管或查看执行过程。
            </p>
            <div style={{ fontFamily: 'var(--font-mono)', fontSize: 12, background: 'var(--surface-subtle)', padding: 12, borderRadius: 6 }}>
              <div><Text type="secondary">task_id:</Text> {resp.task_id}</div>
              <div><Text type="secondary">session_id:</Text> {resp.session_id}</div>
              <div><Text type="secondary">branch:</Text> {resp.branch}</div>
              <div style={{ wordBreak: 'break-all' }}><Text type="secondary">worktree:</Text> {resp.worktree}</div>
              <div style={{ wordBreak: 'break-all' }}><Text type="secondary">log:</Text> {resp.log_file}</div>
            </div>
            <div style={{ marginTop: 12, display: 'flex', gap: 8, alignItems: 'center' }}>
              <code style={{ flex: 1, padding: '6px 10px', background: 'var(--surface-subtle)', borderRadius: 4, fontSize: 12, wordBreak: 'break-all' }}>
                cd {resp.worktree} &amp;&amp; {resp.resume_command}
              </code>
              <Button
                size="small"
                icon={<CopyOutlined />}
                onClick={() => {
                  void navigator.clipboard.writeText(`cd ${resp.worktree} && ${resp.resume_command}`);
                  message.success('已复制');
                }}
              >
                复制
              </Button>
            </div>
            <Text type="secondary" style={{ fontSize: 12 }}>
              {resp.resume_hint}
            </Text>
          </div>
        ),
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      Modal.error({ title: '提交失败', content: msg });
    } finally {
      setDispatching(false);
    }
  };

  const renderMethodStep = () => (
    <div style={{ maxWidth: 920 }}>
      <div style={{ marginBottom: 16 }}>
        <Title level={4} style={{ margin: 0 }}>选择研究方法</Title>
        <Text type="secondary">研究方法来自研究范式插件 (public 团队标准 + private 个人自留), 当前仅展示策略方向的 auto-strategy* 管线。</Text>
      </div>

      {loadingPlugins ? (
        <div style={{ padding: 48, textAlign: 'center' }}><Spin /></div>
      ) : strategyPlugins.length === 0 ? (
        <Alert type="warning" showIcon message="未发现可用的 auto-strategy* 研究插件" />
      ) : (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: 12 }}>
          {strategyPlugins.map((plugin) => {
            const selected = plugin.name === selectedPluginName;
            const skills = (plugin.skills || []).map(pluginSkillName);
            return (
              <button
                key={plugin.name}
                type="button"
                onClick={() => setSelectedPluginName(plugin.name)}
                style={{
                  minHeight: 156,
                  padding: 16,
                  textAlign: 'left',
                  border: selected ? '1px solid var(--accent)' : '1px solid var(--line)',
                  borderRadius: 8,
                  background: selected ? 'var(--accent-soft)' : 'var(--bg-panel)',
                  cursor: 'pointer',
                  boxShadow: selected ? '0 0 0 2px rgba(22, 119, 255, 0.08)' : 'none',
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 10 }}>
                  <FundOutlined style={{ color: 'var(--accent)', fontSize: 18 }} />
                  <Text strong style={{ fontSize: 15 }}>{plugin.name}</Text>
                  {selected && <CheckCircleOutlined style={{ marginLeft: 'auto', color: 'var(--accent)' }} />}
                </div>
                <Space size={4} wrap style={{ marginBottom: 10 }}>
                  {plugin.version && <Tag color="blue">v{plugin.version}</Tag>}
                  {plugin.workflow_kind && <Tag>{plugin.workflow_kind}</Tag>}
                  {plugin.research_domain && <Tag color="purple">{plugin.research_domain}</Tag>}
                </Space>
                <div style={{ minHeight: 42 }}>
                  <Text type="secondary" style={{ fontSize: 12 }}>
                    {plugin.description || '私域策略研究管线'}
                  </Text>
                </div>
                {skills.length > 0 && (
                  <div style={{ marginTop: 10, display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                    {skills.slice(0, 6).map((skill) => (
                      <Tag key={skill} style={{ margin: 0, fontSize: 11 }}>{skill}</Tag>
                    ))}
                  </div>
                )}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );

  const togglePoolDoc = (item: LiteratureItem) => {
    const selected = selectedDocIds.includes(item.doc_id);
    if (selected) {
      setSelectedDocIds((prev) => prev.filter((docId) => docId !== item.doc_id));
      return;
    }
    setSelectedDocsById((prev) => ({ ...prev, [item.doc_id]: item }));
    setSelectedDocIds((prev) => [...prev, item.doc_id]);
  };

  const renderSourceStep = () => (
    <div style={{ maxWidth: 920 }}>
      <div style={{ marginBottom: 16 }}>
        <Title level={4} style={{ margin: 0 }}>构建策略方法</Title>
        <Text type="secondary">选择策略想法的来源材料, 多篇报告会被合并成一个策略研究任务。</Text>
      </div>

      <div style={{ marginBottom: 16 }}>
        <Radio.Group
          value={sourceType}
          onChange={(event) => setSourceType(event.target.value)}
          optionType="button"
          buttonStyle="solid"
        >
          {SOURCE_OPTIONS.map((option) => (
            <Radio.Button key={option.value} value={option.value}>
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                {option.icon}
                {option.label}
              </span>
            </Radio.Button>
          ))}
        </Radio.Group>
      </div>

      <div style={{ border: '1px solid var(--line)', borderRadius: 8, background: 'var(--bg-panel)', padding: 16 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 12 }}>
          {SOURCE_OPTIONS.find((option) => option.value === sourceType)?.icon}
          <Text strong>{SOURCE_LABEL[sourceType]}</Text>
          <Text type="secondary" style={{ fontSize: 12 }}>
            {SOURCE_OPTIONS.find((option) => option.value === sourceType)?.note}
          </Text>
        </div>

        {sourceType === 'pool' && (
          <>
            <div style={{ display: 'flex', gap: 8, marginBottom: 12, alignItems: 'center', flexWrap: 'wrap' }}>
              <Input
                prefix={<SearchOutlined />}
                placeholder="搜索文献 (标题、标签、机构、摘要)..."
                value={searchText}
                onChange={(event) => {
                  setSearchText(event.target.value);
                  setCurrentPage(1);
                }}
                style={{ flex: '1 1 320px', maxWidth: 520 }}
                allowClear
              />
              <Button
                icon={<FilterOutlined />}
                onClick={() => setShowFilters(!showFilters)}
                type={showFilters || strategyType || institution ? 'primary' : 'default'}
                ghost={!!(strategyType || institution)}
              >
                筛选
              </Button>
              <Text type="secondary" style={{ fontSize: 12 }}>
                {literatureTotal} 篇 · 已选 {selectedDocIds.length} 篇
              </Text>
              {selectedDocIds.length > 0 && (
                <Button
                  size="small"
                  type="link"
                  onClick={() => setSelectedDocIds([])}
                >
                  清空选择
                </Button>
              )}
            </div>

            {showFilters && (
              <div style={{ display: 'flex', gap: 12, marginBottom: 12, flexWrap: 'wrap' }}>
                <Select
                  placeholder="研究类型"
                  value={strategyType || undefined}
                  onChange={(value) => {
                    setStrategyType(value || '');
                    setCurrentPage(1);
                  }}
                  allowClear
                  style={{ minWidth: 120 }}
                  options={(filtersData?.strategy_types || []).map((type) => ({
                    value: type,
                    label: STRATEGY_TYPE_LABELS[type] || type,
                  }))}
                />
                <Select
                  placeholder="机构"
                  value={institution || undefined}
                  onChange={(value) => {
                    setInstitution(value || '');
                    setCurrentPage(1);
                  }}
                  allowClear
                  showSearch
                  style={{ minWidth: 160 }}
                  options={(filtersData?.institutions || []).map((item) => ({
                    value: item,
                    label: item,
                  }))}
                />
                {(strategyType || institution) && (
                  <Button
                    type="link"
                    size="small"
                    onClick={() => {
                      setStrategyType('');
                      setInstitution('');
                      setCurrentPage(1);
                    }}
                  >
                    清除筛选
                  </Button>
                )}
              </div>
            )}

            {loadingLiterature ? (
              <div style={{ padding: 32, textAlign: 'center' }}><Spin size="small" /></div>
            ) : pagedLiteratureItems.length === 0 ? (
              <div style={{ padding: '28px 0' }}>
                <Empty description="无匹配文献" image={Empty.PRESENTED_IMAGE_SIMPLE} />
              </div>
            ) : (
              <>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
                  {pagedLiteratureItems.map((doc) => {
                    const selected = selectedDocIds.includes(doc.doc_id);
                    return (
                      <button
                        key={doc.doc_id}
                        type="button"
                        onClick={() => togglePoolDoc(doc)}
                        style={{
                          width: '100%',
                          padding: '12px 14px',
                          border: 0,
                          borderBottom: '1px solid var(--line)',
                          borderRadius: 4,
                          textAlign: 'left',
                          background: selected ? 'var(--accent-soft)' : 'transparent',
                          cursor: 'pointer',
                        }}
                      >
                        <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12 }}>
                          <div style={{ flex: 1, minWidth: 0 }}>
                            <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4 }}>
                              {selected && <CheckCircleOutlined style={{ color: 'var(--accent)' }} />}
                              <Text strong style={{ fontSize: 14 }} ellipsis>{doc.title}</Text>
                            </div>
                            <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                              {doc.strategy_type && (
                                <Tag color="blue" style={{ fontSize: 11, margin: 0 }}>
                                  {STRATEGY_TYPE_LABELS[doc.strategy_type] || doc.strategy_type}
                                </Tag>
                              )}
                              {doc.tags.slice(0, 4).map((tag) => (
                                <Tag key={tag} style={{ fontSize: 11, margin: 0 }}>{tag}</Tag>
                              ))}
                              <Text type="secondary" style={{ fontSize: 12 }}>
                                {doc.institution || '-'}{doc.author ? ` · ${doc.author}` : ''}{doc.publish_date ? ` · ${doc.publish_date}` : ''}
                              </Text>
                              {doc.report_pages && (
                                <Text type="secondary" style={{ fontSize: 11 }}>{doc.report_pages}p</Text>
                              )}
                            </div>
                            {doc.review_summary && (
                              <div style={{ marginTop: 4 }}>
                                <Text type="secondary" style={{ fontSize: 12 }} ellipsis>
                                  {doc.review_summary}
                                </Text>
                              </div>
                            )}
                          </div>
                          <Tag color={selected ? 'processing' : 'default'} style={{ margin: 0, alignSelf: 'flex-start' }}>
                            {selected ? '已选' : '选择'}
                          </Tag>
                        </div>
                      </button>
                    );
                  })}
                </div>
                {literatureTotal > PAGE_SIZE && (
                  <div style={{ display: 'flex', justifyContent: 'center', padding: '14px 0 0' }}>
                    <Pagination
                      current={currentPage}
                      total={literatureTotal}
                      pageSize={PAGE_SIZE}
                      onChange={setCurrentPage}
                      showSizeChanger={false}
                      size="small"
                    />
                  </div>
                )}
                {selectedPoolDocs.length > 0 && (
                  <div style={{ marginTop: 12, display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                    {selectedPoolDocs.map((doc) => (
                      <Tag
                        key={doc.doc_id}
                        closable
                        onClose={(event) => {
                          event.preventDefault();
                          setSelectedDocIds((prev) => prev.filter((docId) => docId !== doc.doc_id));
                        }}
                      >
                        {doc.title}
                      </Tag>
                    ))}
                  </div>
                )}
              </>
            )}
          </>
        )}

        {sourceType === 'upload' && (
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: 16 }}>
            <div style={{ display: 'flex', flexDirection: 'column' }}>
              <Text strong style={{ display: 'block', height: 28 }}>上传文件</Text>
              <Dragger
                multiple
                accept=".pdf,.md,.txt,.docx"
                customRequest={handleUpload}
                disabled={uploading}
                style={{ height: 240, padding: 12 }}
              >
                <p style={{ margin: 0, fontSize: 24, color: 'var(--accent)' }}><UploadOutlined /></p>
                <p style={{ margin: '8px 0 4px' }}>点击或拖拽上传报告</p>
                <p style={{ margin: 0, color: 'var(--muted)', fontSize: 12 }}>
                  支持多文件, 上传后自动登记到文献池
                </p>
              </Dragger>
            </div>
            <div style={{ display: 'flex', flexDirection: 'column' }}>
              <Text strong style={{ display: 'block', height: 28 }}>报告描述</Text>
              <TextArea
                value={reportDescription}
                onChange={(event) => setReportDescription(event.target.value)}
                placeholder="描述这些报告共同指向的策略、你希望复现的章节、需要合并或取舍的线索..."
                style={{ height: 240, resize: 'vertical' }}
              />
            </div>
            <div style={{ gridColumn: '1 / -1' }}>
              {uploadedDocs.length === 0 ? (
                <Alert type="info" showIcon message="至少上传一篇报告后才能进入 Prompt 确认。" />
              ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                  {uploadedDocs.map((doc) => (
                    <div key={doc.doc_id} style={{ padding: 10, border: '1px solid var(--line)', borderRadius: 6 }}>
                      <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                        <Text strong>{doc.title}</Text>
                        <Tag color={doc.duplicate ? 'default' : 'success'} style={{ margin: 0 }}>
                          {doc.duplicate ? '复用' : '已上传'}
                        </Tag>
                        <Tag style={{ margin: 0 }}>{doc.doc_id}</Tag>
                      </div>
                      <Text type="secondary" style={{ fontSize: 12, wordBreak: 'break-all' }}>
                        {doc.abs_path}
                      </Text>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}

        {sourceType === 'text' && (
          <TextArea
            value={textDescription}
            onChange={(event) => setTextDescription(event.target.value)}
            placeholder="写下策略逻辑、交易规则、组合构建、调仓频率、样本范围、评价指标或任何研究约束..."
            autoSize={{ minRows: 12, maxRows: 24 }}
          />
        )}
      </div>
    </div>
  );

  const renderPromptStep = () => (
    <div style={{ maxWidth: 960 }}>
      <div style={{ marginBottom: 16, display: 'flex', alignItems: 'flex-start', gap: 12 }}>
        <div style={{ flex: 1 }}>
          <Title level={4} style={{ margin: 0 }}>生成提示词</Title>
          <Text type="secondary">系统已按研究方法和来源材料生成 Prompt, 你可以在提交前人工修改。</Text>
        </div>
        <Button icon={<ReloadOutlined />} loading={generatingPrompt} onClick={() => void generatePrompt()}>
          重新生成
        </Button>
      </div>
      {promptMeta && (
        <Alert
          type={promptMeta.llm_ok ? 'success' : 'warning'}
          showIcon
          style={{ marginBottom: 12 }}
          message={
            promptMeta.llm_ok
              ? `${promptMeta.model || 'agent'} 动态生成, 可继续人工修改`
              : (promptMeta.fallback_reason || 'agent 生成失败, 当前为保底 Prompt')
          }
        />
      )}
      <TextArea
        value={promptContent}
        onChange={(event) => setPromptContent(event.target.value)}
        autoSize={{ minRows: 22, maxRows: 36 }}
        style={{ fontFamily: 'var(--font-mono)', fontSize: 12, lineHeight: 1.6 }}
      />
      <Alert
        type="info"
        showIcon
        style={{ marginTop: 12 }}
        message="提交后会创建独立 worktree 并启动所选 Agent, Web 端保留 worktree 与日志路径。"
      />
    </div>
  );

  return (
    <div style={{ flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden', minHeight: 0 }}>
      <div style={{ padding: '18px 24px 12px', borderBottom: '1px solid var(--line)', background: 'var(--bg-panel)' }}>
        <Steps
          current={currentStep}
          size="small"
          style={{ maxWidth: 720 }}
          items={[
            { title: '研究方法' },
            { title: '策略来源' },
            { title: '确认 Prompt' },
          ]}
        />
      </div>

      <div style={{ flex: 1, overflow: 'auto', padding: '20px 24px 88px' }}>
        {currentStep === 0 && renderMethodStep()}
        {currentStep === 1 && renderSourceStep()}
        {currentStep === 2 && renderPromptStep()}
      </div>

      <div style={{
        position: 'sticky',
        bottom: 0,
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'center',
        gap: 12,
        padding: '12px 24px',
        borderTop: '1px solid var(--line)',
        background: 'var(--bg-panel)',
      }}>
        <div>
          {selectedPlugin && (
            <Space size={6} wrap>
              <Tag color="blue" style={{ margin: 0 }}>{selectedPlugin.name}</Tag>
              <Tag style={{ margin: 0 }}>{SOURCE_LABEL[sourceType]}</Tag>
              {sourceDocIds.length > 0 && <Tag style={{ margin: 0 }}>{sourceDocIds.length} 份材料</Tag>}
            </Space>
          )}
        </div>
        <Space>
          <AgentEngineSelect
            value={agentEngine}
            onChange={setAgentEngine}
            options={agentOptions}
            disabled={generatingPrompt || dispatching}
          />
          <Button disabled={currentStep === 0 || dispatching} icon={<ArrowLeftOutlined />} onClick={handleBack}>
            上一步
          </Button>
          {currentStep < 2 ? (
            <Button
              type="primary"
              icon={<RightOutlined />}
              loading={currentStep === 1 && generatingPrompt}
              disabled={nextDisabled}
              onClick={() => void handleNext()}
            >
              {currentStep === 1 ? '生成提示词' : '下一步'}
            </Button>
          ) : (
            <Button
              type="primary"
              icon={<SendOutlined />}
              loading={dispatching}
              disabled={nextDisabled}
              onClick={handleDispatch}
            >
              提交到 Agent
            </Button>
          )}
        </Space>
      </div>
    </div>
  );
};

export default Research;
