import React, { useState } from 'react';
import {
  Input, Tag, Typography, Button, Drawer, Form, Select, Empty, Spin,
  Pagination, Alert, Modal, message, Upload, Space,
} from 'antd';
import type { UploadProps } from 'antd';
import {
  SearchOutlined, SendOutlined, CheckCircleOutlined, FilterOutlined,
  ThunderboltOutlined, CopyOutlined, ReloadOutlined, UploadOutlined,
} from '@ant-design/icons';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from '../../api/client';
import AgentEngineSelect, { useAgentEngine } from './AgentEngineSelect';

const { Text } = Typography;
const { TextArea } = Input;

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

const CLASSIFICATION_LABEL: Record<string, string> = {
  factor: '因子复现',
  strategy: '策略复现',
  hybrid: '复合 (因子 + 策略)',
};

const CLASSIFICATION_COLOR: Record<string, string> = {
  factor: 'blue',
  strategy: 'purple',
  hybrid: 'magenta',
};

interface ClassifyResponse {
  doc_id: string;
  title: string;
  pdf_path: string;
  type: 'factor' | 'strategy' | 'hybrid';
  slug: string;
  rationale: string;
  default_prompt: string;
  llm_ok: boolean;
  model: string;
}

interface DispatchResponse {
  task_id: string;
  pid: number;
  session_id: string;
  worktree: string;
  branch: string;
  log_file: string;
  resume_command: string;
  resume_hint: string;
}

interface UploadResponse {
  doc_id: string;
  title: string;
  file_path: string;
  abs_path: string;
  added_at: string;
  duplicate: boolean;
}

const PAGE_SIZE = 30;

const ReportResearch: React.FC = () => {
  const [searchText, setSearchText] = useState('');
  const [strategyType, setStrategyType] = useState('');
  const [institution, setInstitution] = useState('');
  const [selectedItem, setSelectedItem] = useState<LiteratureItem | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [promptContent, setPromptContent] = useState('');
  const [classifyState, setClassifyState] = useState<'idle' | 'loading' | 'ok' | 'error'>('idle');
  const [classification, setClassification] = useState<ClassifyResponse | null>(null);
  const [classifyError, setClassifyError] = useState<string>('');
  const [dispatching, setDispatching] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [currentPage, setCurrentPage] = useState(1);
  const [showFilters, setShowFilters] = useState(false);
  const [pendingUploadDocId, setPendingUploadDocId] = useState<string>('');
  const { engine: agentEngine, setEngine: setAgentEngine, options: agentOptions } = useAgentEngine();
  const queryClient = useQueryClient();

  const { data: litData, isLoading } = useQuery({
    queryKey: ['literature-research', searchText, strategyType, institution],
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

  const items = litData?.items || [];
  const total = litData?.total || 0;
  const pagedItems = items.slice((currentPage - 1) * PAGE_SIZE, currentPage * PAGE_SIZE);

  const runClassify = async (item: LiteratureItem) => {
    setClassifyState('loading');
    setClassifyError('');
    setClassification(null);
    try {
      const resp = await apiFetch<ClassifyResponse>('/literature/research-classify', {
        method: 'POST',
        body: JSON.stringify({ doc_id: item.doc_id, agent: agentEngine }),
      });
      setClassification(resp);
      setPromptContent(resp.default_prompt);
      setClassifyState('ok');
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      setClassifyError(msg);
      setClassifyState('error');
    }
  };

  const handleSelectReport = (item: LiteratureItem) => {
    setSelectedItem(item);
    setDrawerOpen(true);
    setPromptContent('');
    void runClassify(item);
  };

  // 本地上传 → POST /literature/upload (multipart) → 落 .data/literature/docs/manual/
  // 上传成功: 刷新列表, 自动选中新条目并打开 drawer 走 classify+dispatch
  const handleUpload: UploadProps['customRequest'] = async ({ file, onSuccess, onError }) => {
    const f = file as File;
    setUploading(true);
    try {
      const formData = new FormData();
      formData.append('file', f);
      const res = await fetch('/api/literature/upload', { method: 'POST', body: formData });
      if (!res.ok) {
        const text = await res.text().catch(() => res.statusText);
        throw new Error(text || `上传失败 (HTTP ${res.status})`);
      }
      const resp: UploadResponse = await res.json();
      if (resp.duplicate) {
        message.info(`同名文件已存在, 复用 doc_id: ${resp.doc_id}`);
      } else {
        message.success(`上传成功: ${resp.file_path}`);
      }
      // 触发列表刷新, 列表回填后 useEffect 会接管 (见下方 pendingUploadDocId)
      setPendingUploadDocId(resp.doc_id);
      await queryClient.invalidateQueries({ queryKey: ['literature-research'] });
      await queryClient.invalidateQueries({ queryKey: ['literature-filters'] });
      onSuccess?.(resp);
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      message.error(`上传失败: ${msg}`);
      onError?.(err as Error);
    } finally {
      setUploading(false);
    }
  };

  // 上传完后等列表 invalidate → refetch → items 含新 doc_id → 自动选中并走 classify
  React.useEffect(() => {
    if (!pendingUploadDocId) return;
    const hit = items.find((it) => it.doc_id === pendingUploadDocId);
    if (hit) {
      setPendingUploadDocId('');
      handleSelectReport(hit);
    }
    // 若列表已加载但未命中 (例如反过滤误伤), 1 秒后清旁路
    // (这种 case 罕见; 不阻塞 UI)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [items, pendingUploadDocId]);

  const handleDispatch = async () => {
    if (!selectedItem || !classification) return;
    if (!promptContent.trim()) {
      message.warning('Prompt 不能为空');
      return;
    }
    setDispatching(true);
    try {
      const resp = await apiFetch<DispatchResponse>('/literature/research-dispatch', {
        method: 'POST',
        body: JSON.stringify({
          doc_id: selectedItem.doc_id,
          prompt: promptContent,
          slug: classification.slug,
          agent: agentEngine,
        }),
      });
      setDrawerOpen(false);
      Modal.success({
        title: '研究任务已派发',
        width: 640,
        content: (
          <div style={{ fontSize: 13, lineHeight: 1.7 }}>
            <p style={{ marginBottom: 12 }}>
              Agent 已在独立 worktree 中开始执行, 后续按下方提示监控或接管.
              <br />
              <Text type="secondary" style={{ fontSize: 12 }}>
                Web 端不再承载中间交互, 仅在子菜单收集最终产物.
              </Text>
            </p>
            <div style={{ fontFamily: 'var(--font-mono)', fontSize: 12, background: 'var(--surface-subtle)', padding: 12, borderRadius: 6 }}>
              <div><Text type="secondary">task_id:</Text> {resp.task_id}</div>
              <div><Text type="secondary">session_id:</Text> {resp.session_id}</div>
              <div><Text type="secondary">branch:</Text> {resp.branch}</div>
              <div style={{ wordBreak: 'break-all' }}><Text type="secondary">worktree:</Text> {resp.worktree}</div>
              <div style={{ wordBreak: 'break-all' }}><Text type="secondary">log:</Text> {resp.log_file}</div>
            </div>
            <div style={{ marginTop: 12 }}>
              <Text strong style={{ fontSize: 12 }}>接管命令</Text>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginTop: 4 }}>
                <code style={{ flex: 1, padding: '6px 10px', background: 'var(--surface-subtle)', borderRadius: 4, fontSize: 12 }}>
                  cd {resp.worktree} &amp;&amp; {resp.resume_command}
                </code>
                <Button
                  size="small"
                  icon={<CopyOutlined />}
                  onClick={() => {
                    navigator.clipboard.writeText(`cd ${resp.worktree} && ${resp.resume_command}`);
                    message.success('已复制到剪贴板');
                  }}
                >复制</Button>
              </div>
              <Text type="secondary" style={{ fontSize: 11 }}>
                也可直接在 app 中 /resume 后挑选匹配的 session.
              </Text>
            </div>
          </div>
        ),
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      Modal.error({ title: '派发失败', content: msg });
    } finally {
      setDispatching(false);
    }
  };

  const replicationStatus = (item: LiteratureItem) => {
    if (item.factor_match && item.strategy_match) {
      return <Tag icon={<CheckCircleOutlined />} color="success">因子+策略已复现</Tag>;
    }
    if (item.factor_match) {
      return <Tag icon={<CheckCircleOutlined />} color="processing">因子已复现</Tag>;
    }
    if (item.strategy_match) {
      return <Tag icon={<CheckCircleOutlined />} color="processing">策略已复现</Tag>;
    }
    return null;
  };

  return (
    <div style={{ display: 'flex', flex: 1, overflow: 'hidden' }}>
      <div style={{ flex: 1, padding: '16px 24px', overflow: 'auto' }}>
        {/* Search + Filter bar */}
        <div style={{ display: 'flex', gap: 8, marginBottom: 12, alignItems: 'center' }}>
          <Input
            prefix={<SearchOutlined />}
            placeholder="搜索文献 (标题、标签、机构、摘要)..."
            value={searchText}
            onChange={(e) => { setSearchText(e.target.value); setCurrentPage(1); }}
            style={{ flex: 1, maxWidth: 500 }}
            size="large"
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
          <Upload
            customRequest={handleUpload}
            showUploadList={false}
            accept=".pdf,.md,.txt,.docx"
            multiple={false}
            disabled={uploading}
          >
            <Button icon={<UploadOutlined />} loading={uploading}>
              上传报告
            </Button>
          </Upload>
          <Text type="secondary" style={{ fontSize: 12, whiteSpace: 'nowrap' }}>
            {total} 篇
          </Text>
        </div>

        {/* Filter row */}
        {showFilters && (
          <div style={{ display: 'flex', gap: 12, marginBottom: 12, flexWrap: 'wrap' }}>
            <Select
              placeholder="研究类型"
              value={strategyType || undefined}
              onChange={(v) => { setStrategyType(v || ''); setCurrentPage(1); }}
              allowClear
              style={{ minWidth: 120 }}
              options={
                (filtersData?.strategy_types || []).map((t) => ({
                  value: t,
                  label: STRATEGY_TYPE_LABELS[t] || t,
                }))
              }
            />
            <Select
              placeholder="机构"
              value={institution || undefined}
              onChange={(v) => { setInstitution(v || ''); setCurrentPage(1); }}
              allowClear
              style={{ minWidth: 140 }}
              showSearch
              options={
                (filtersData?.institutions || []).map((i) => ({ value: i, label: i }))
              }
            />
            {(strategyType || institution) && (
              <Button type="link" size="small" onClick={() => {
                setStrategyType('');
                setInstitution('');
                setCurrentPage(1);
              }}>
                清除筛选
              </Button>
            )}
          </div>
        )}

        {/* List */}
        {isLoading ? (
          <div style={{ display: 'flex', justifyContent: 'center', padding: 80 }}>
            <Spin />
          </div>
        ) : pagedItems.length === 0 ? (
          <Empty description="无匹配文献" />
        ) : (
          <>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
              {pagedItems.map((item) => (
                <div
                  key={item.doc_id}
                  onClick={() => handleSelectReport(item)}
                  style={{
                    padding: '12px 16px',
                    borderBottom: '1px solid var(--line)',
                    cursor: 'pointer',
                    background: selectedItem?.doc_id === item.doc_id ? 'var(--accent-soft)' : 'transparent',
                    borderRadius: 4,
                    transition: 'background 0.15s',
                  }}
                  onMouseEnter={(e) => {
                    if (selectedItem?.doc_id !== item.doc_id) e.currentTarget.style.background = 'var(--surface-hover)';
                  }}
                  onMouseLeave={(e) => {
                    if (selectedItem?.doc_id !== item.doc_id) e.currentTarget.style.background = 'transparent';
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4 }}>
                        <Text strong style={{ fontSize: 14 }} ellipsis>{item.title}</Text>
                        {replicationStatus(item)}
                      </div>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                        {item.strategy_type && (
                          <Tag color="blue" style={{ fontSize: 11, margin: 0 }}>
                            {STRATEGY_TYPE_LABELS[item.strategy_type] || item.strategy_type}
                          </Tag>
                        )}
                        {item.tags.slice(0, 4).map((t) => (
                          <Tag key={t} style={{ fontSize: 11, margin: 0 }}>{t}</Tag>
                        ))}
                        {item.tags.length > 4 && (
                          <Text type="secondary" style={{ fontSize: 11 }}>+{item.tags.length - 4}</Text>
                        )}
                        <Text type="secondary" style={{ fontSize: 12 }}>
                          {item.institution}{item.author ? ` · ${item.author}` : ''} · {item.publish_date}
                        </Text>
                        {item.report_pages && (
                          <Text type="secondary" style={{ fontSize: 11 }}>{item.report_pages}p</Text>
                        )}
                      </div>
                      {item.review_summary && (
                        <div style={{ marginTop: 4 }}>
                          <Text type="secondary" style={{ fontSize: 12 }} ellipsis>
                            {item.review_summary}
                          </Text>
                        </div>
                      )}
                      {item.linked_strategy && (
                        <div style={{ marginTop: 2, fontSize: 11, color: 'var(--muted)' }}>
                          {item.linked_strategy}
                          {item.factor_match && <Tag color="green" style={{ fontSize: 10, marginLeft: 4, padding: '0 3px' }}>F</Tag>}
                          {item.strategy_match && <Tag color="green" style={{ fontSize: 10, marginLeft: 2, padding: '0 3px' }}>S</Tag>}
                        </div>
                      )}
                    </div>
                  </div>
                </div>
              ))}
            </div>

            {total > PAGE_SIZE && (
              <div style={{ display: 'flex', justifyContent: 'center', padding: '16px 0' }}>
                <Pagination
                  current={currentPage}
                  total={total}
                  pageSize={PAGE_SIZE}
                  onChange={(p) => setCurrentPage(p)}
                  showSizeChanger={false}
                  size="small"
                />
              </div>
            )}
          </>
        )}
      </div>

      {/* Drawer */}
      <Drawer
        title="派发研究任务"
        placement="right"
        width={560}
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        extra={
          <Space>
            <AgentEngineSelect
              value={agentEngine}
              onChange={setAgentEngine}
              options={agentOptions}
              disabled={classifyState === 'loading' || dispatching}
            />
            <Button
              type="primary"
              icon={<SendOutlined />}
              loading={dispatching}
              disabled={classifyState !== 'ok' || !promptContent.trim()}
              onClick={handleDispatch}
            >
              派发到 Agent
            </Button>
          </Space>
        }
        styles={{ body: { display: 'flex', flexDirection: 'column', gap: 12 } }}
      >
        {selectedItem && (
          <>
            {/* 顶部: 报告信息 */}
            <div style={{ padding: '10px 12px', background: 'var(--surface-subtle)', borderRadius: 6 }}>
              <Text strong style={{ fontSize: 13 }}>{selectedItem.title}</Text>
              <div style={{ marginTop: 4 }}>
                <Text type="secondary" style={{ fontSize: 12 }}>
                  {selectedItem.institution} · {selectedItem.author || '-'} · {selectedItem.publish_date}
                  {selectedItem.report_pages ? ` · ${selectedItem.report_pages}p` : ''}
                </Text>
              </div>
              {selectedItem.review_summary && (
                <div style={{ marginTop: 4 }}>
                  <Text type="secondary" style={{ fontSize: 12, fontStyle: 'italic' }}>
                    {selectedItem.review_summary}
                  </Text>
                </div>
              )}
              {(selectedItem.factor_match || selectedItem.strategy_match) && (
                <div style={{ marginTop: 6, display: 'flex', gap: 4 }}>
                  {selectedItem.factor_match && <Tag icon={<CheckCircleOutlined />} color="success" style={{ fontSize: 11 }}>因子已复现</Tag>}
                  {selectedItem.strategy_match && <Tag icon={<CheckCircleOutlined />} color="success" style={{ fontSize: 11 }}>策略已复现</Tag>}
                </div>
              )}
            </div>

            {/* 中部: 初始化状态 (haiku 分类 + 路径建议) */}
            <div style={{
              border: '1px solid var(--line)', borderRadius: 6, padding: '10px 12px',
              background: 'var(--bg-panel)',
            }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6 }}>
                <ThunderboltOutlined style={{ color: 'var(--accent)' }} />
                <Text strong style={{ fontSize: 12 }}>初始化状态</Text>
                <div style={{ marginLeft: 'auto' }}>
                  {classifyState === 'loading' && <Tag color="processing">分析中…</Tag>}
                  {classifyState === 'ok' && classification && (
                    <Tag color={CLASSIFICATION_COLOR[classification.type]}>
                      {CLASSIFICATION_LABEL[classification.type] || classification.type}
                    </Tag>
                  )}
                  {classifyState === 'error' && <Tag color="error">失败</Tag>}
                </div>
              </div>

              {classifyState === 'loading' && (
                <div style={{ padding: '12px 0', textAlign: 'center' }}>
                  <Spin size="small" />
                  <Text type="secondary" style={{ marginLeft: 8, fontSize: 12 }}>
                    sonnet 正在判断类型与建议复现路径...
                  </Text>
                </div>
              )}

              {classifyState === 'ok' && classification && (
                <div style={{ fontSize: 12, lineHeight: 1.6 }}>
                  <div>
                    <Text type="secondary">slug:</Text>{' '}
                    <Text code style={{ fontSize: 11 }}>{classification.slug}</Text>
                  </div>
                  <div style={{ marginTop: 2 }}>
                    <Text type="secondary">复现路径:</Text>{' '}
                    <Text code style={{ fontSize: 11 }}>
                      {classification.type === 'factor' && `factor/research/panyue/${classification.slug}/`}
                      {classification.type === 'strategy' && `strategy/research/panyue/<cat>/${classification.slug}/`}
                      {classification.type === 'hybrid' && `factor + strategy 双目录`}
                    </Text>
                  </div>
                  {classification.pdf_path && (
                    <div style={{ marginTop: 2 }}>
                      <Text type="secondary">本地 PDF:</Text>{' '}
                      <Text style={{ fontSize: 11, fontFamily: 'var(--font-mono)', wordBreak: 'break-all' }}>
                        {classification.pdf_path}
                      </Text>
                    </div>
                  )}
                  {classification.rationale && (
                    <div style={{ marginTop: 4 }}>
                      <Text type="secondary" style={{ fontSize: 11 }}>
                        {classification.llm_ok ? `${classification.model || 'sonnet'}: ` : '(回退) '}{classification.rationale}
                      </Text>
                    </div>
                  )}
                  {!classification.llm_ok && (
                    <Alert
                      type="warning"
                      showIcon
                      style={{ marginTop: 6, padding: '4px 8px' }}
                      message={<Text style={{ fontSize: 11 }}>sonnet 不可用, 已按关键词回退分类, 请人工核对</Text>}
                    />
                  )}
                  <div style={{ marginTop: 6 }}>
                    <Button size="small" icon={<ReloadOutlined />} onClick={() => runClassify(selectedItem)}>
                      重新分析
                    </Button>
                  </div>
                </div>
              )}

              {classifyState === 'error' && (
                <div style={{ fontSize: 12 }}>
                  <Alert type="error" showIcon message={classifyError || '调用失败'} style={{ marginBottom: 6 }} />
                  <Button size="small" icon={<ReloadOutlined />} onClick={() => runClassify(selectedItem)}>
                    重试
                  </Button>
                </div>
              )}
            </div>

            {/* 下部: prompt 编辑框 */}
            <Form layout="vertical" style={{ flex: 1, display: 'flex', flexDirection: 'column' }}>
              <Form.Item
                label={
                  <span style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    研究 Prompt
                    <Text type="secondary" style={{ fontSize: 11, fontWeight: 'normal' }}>
                      (可在派发前自由编辑)
                    </Text>
                  </span>
                }
                style={{ flex: 1, marginBottom: 0 }}
              >
                <TextArea
                  value={promptContent}
                  onChange={(e) => setPromptContent(e.target.value)}
                  disabled={classifyState !== 'ok'}
                  autoSize={{ minRows: 14, maxRows: 28 }}
                  placeholder={classifyState === 'loading' ? '等待初始化分析...' : '初始化失败 — 请重试'}
                  style={{ fontFamily: 'var(--font-mono)', fontSize: 12 }}
                />
              </Form.Item>
            </Form>

            <Alert
              type="info"
              showIcon
              style={{ padding: '6px 10px' }}
              message={
                <Text style={{ fontSize: 11 }}>
                  派发后任务在独立 worktree 中后台执行, 按派发成功提示接管或查看日志.
                  Web 端不参与中间交互, 仅在子菜单回收结果.
                </Text>
              }
            />
          </>
        )}
      </Drawer>
    </div>
  );
};

export default ReportResearch;
