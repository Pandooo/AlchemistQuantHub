import React, { useState } from 'react';
import { Input, Tag, Typography, Button, Drawer, Form, Select, Empty, Spin, Space, Pagination } from 'antd';
import { SearchOutlined, SendOutlined, CheckCircleOutlined, ClockCircleOutlined, FilterOutlined } from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '../../api/client';

const { Text, Title } = Typography;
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

const PROMPT_TEMPLATES = [
  { value: 'factor_replication', label: '因子复现' },
  { value: 'strategy_replication', label: '策略复现' },
  { value: 'factor_exploration', label: '因子探索' },
];

const DEFAULT_PROMPT = `## 研究任务

请基于以下研报/论文进行因子复现研究。

### 报告信息
- 标题: {{title}}
- 来源: {{institution}}
- 作者: {{author}}

### 研究要求
1. 阅读报告原文，提取核心因子定义和构建逻辑
2. 按照 AQH 因子研究规范，执行 /auto-factor:factor 流程
3. 生成 SPEC.md → 构建 factor.py → 回测 → 对齐锚点

### 注意事项
- 严格遵循报告中的参数定义，不自行假设
- 如有歧义，在 SPEC 中标注并询问
`;

const PAGE_SIZE = 30;

const ReportResearch: React.FC = () => {
  const [searchText, setSearchText] = useState('');
  const [strategyType, setStrategyType] = useState('');
  const [institution, setInstitution] = useState('');
  const [selectedItem, setSelectedItem] = useState<LiteratureItem | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [promptTemplate, setPromptTemplate] = useState('factor_replication');
  const [promptContent, setPromptContent] = useState('');
  const [currentPage, setCurrentPage] = useState(1);
  const [showFilters, setShowFilters] = useState(false);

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

  const handleSelectReport = (item: LiteratureItem) => {
    setSelectedItem(item);
    setPromptContent(
      DEFAULT_PROMPT
        .replace('{{title}}', item.title)
        .replace('{{institution}}', item.institution || '-')
        .replace('{{author}}', item.author || '-'),
    );
    setDrawerOpen(true);
  };

  const handleSubmit = () => {
    if (!selectedItem) return;
    console.log('Submit research:', { item: selectedItem, template: promptTemplate, prompt: promptContent });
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
        title="提交研究任务"
        placement="right"
        width={520}
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        extra={
          <Button type="primary" icon={<SendOutlined />} onClick={handleSubmit}>
            提交到 Claude Code
          </Button>
        }
        styles={{
          body: { display: 'flex', flexDirection: 'column', gap: 16 },
        }}
      >
        {selectedItem && (
          <Form layout="vertical" style={{ flex: 1 }}>
            <Form.Item label="报告">
              <div style={{ padding: '8px 12px', background: 'var(--surface-subtle)', borderRadius: 6 }}>
                <Text strong>{selectedItem.title}</Text>
                <br />
                <Text type="secondary" style={{ fontSize: 12 }}>
                  {selectedItem.institution} · {selectedItem.author} · {selectedItem.publish_date}
                </Text>
                {selectedItem.review_summary && (
                  <>
                    <br />
                    <Text type="secondary" style={{ fontSize: 12, fontStyle: 'italic' }}>
                      {selectedItem.review_summary}
                    </Text>
                  </>
                )}
              </div>
            </Form.Item>

            <Form.Item label="Prompt 模板">
              <Select
                value={promptTemplate}
                onChange={(v) => setPromptTemplate(v)}
                options={PROMPT_TEMPLATES}
                style={{ width: '100%' }}
              />
            </Form.Item>

            <Form.Item label="研究 Prompt" style={{ flex: 1 }}>
              <TextArea
                value={promptContent}
                onChange={(e) => setPromptContent(e.target.value)}
                autoSize={{ minRows: 12, maxRows: 24 }}
                style={{ fontFamily: 'var(--font-mono)', fontSize: 12 }}
              />
            </Form.Item>

            <Form.Item label="目标模块">
              <Select
                defaultValue="factor"
                options={[
                  { value: 'factor', label: '因子研究 (factor/research/)' },
                  { value: 'strategy', label: '策略研究 (strategy/research/)' },
                  { value: 'both', label: '因子 + 策略' },
                ]}
                style={{ width: '100%' }}
              />
            </Form.Item>
          </Form>
        )}
      </Drawer>
    </div>
  );
};

export default ReportResearch;
