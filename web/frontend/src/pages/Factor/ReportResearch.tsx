import React, { useState } from 'react';
import { Input, Tag, Typography, Button, Drawer, Form, Select, Empty } from 'antd';
import { SearchOutlined, SendOutlined, CheckCircleOutlined, ClockCircleOutlined } from '@ant-design/icons';

const { Text, Title } = Typography;
const { TextArea } = Input;

interface LiteratureItem {
  id: string;
  title: string;
  tags: string[];
  date: string;
  source?: string;
  factorMatch?: string;
  strategyMatch?: string;
}

// 演示: 文献 research 池 left join factor/strategy research
const DEMO_LITERATURE: LiteratureItem[] = [
  {
    id: 'lit-001',
    title: '101 Formulaic Alphas',
    tags: ['因子', '公式化', '海外'],
    date: '2016-01-15',
    source: 'Kakushadze (2016)',
    factorMatch: 'alpha_101',
  },
  {
    id: 'lit-002',
    title: '华泰: 多因子模型体系详解',
    tags: ['因子', '研报', '国内'],
    date: '2023-08-20',
    source: '华泰金工',
    factorMatch: 'huatai_multifactor',
    strategyMatch: 'huatai_enhanced',
  },
  {
    id: 'lit-003',
    title: 'Barra Risk Model Handbook',
    tags: ['风险模型', 'Barra'],
    date: '2020-05-10',
    source: 'MSCI',
  },
  {
    id: 'lit-004',
    title: '国盛: 基于高频数据的因子挖掘',
    tags: ['因子', '高频', '研报'],
    date: '2024-03-15',
    source: '国盛金工',
    factorMatch: 'gs_hf_factor',
  },
  {
    id: 'lit-005',
    title: '中信: 动量反转因子深度研究',
    tags: ['因子', '动量', '反转'],
    date: '2024-06-20',
    source: '中信建投',
  },
  {
    id: 'lit-006',
    title: '兴业: 分析师一致预期因子',
    tags: ['因子', '分析师', '预期'],
    date: '2024-01-10',
    source: '兴业证券',
  },
  {
    id: 'lit-007',
    title: 'Fama-French Five Factor Model',
    tags: ['因子', '经典', '海外'],
    date: '2015-04-01',
    source: 'Fama & French (2015)',
    factorMatch: 'ff5_factors',
    strategyMatch: 'ff5_strategy',
  },
];

const PROMPT_TEMPLATES = [
  { value: 'factor_replication', label: '因子复现' },
  { value: 'strategy_replication', label: '策略复现' },
  { value: 'factor_exploration', label: '因子探索' },
];

const DEFAULT_PROMPT = `## 研究任务

请基于以下研报/论文进行因子复现研究。

### 报告信息
- 标题: {{title}}
- 来源: {{source}}

### 研究要求
1. 阅读报告原文，提取核心因子定义和构建逻辑
2. 按照 AQH 因子研究规范，执行 /auto-factor:factor 流程
3. 生成 SPEC.md → 构建 factor.py → 回测 → 对齐锚点

### 注意事项
- 严格遵循报告中的参数定义，不自行假设
- 如有歧义，在 SPEC 中标注并询问
`;

const ReportResearch: React.FC = () => {
  const [searchText, setSearchText] = useState('');
  const [selectedItem, setSelectedItem] = useState<LiteratureItem | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [promptTemplate, setPromptTemplate] = useState('factor_replication');
  const [promptContent, setPromptContent] = useState('');

  const filteredItems = DEMO_LITERATURE.filter((item) => {
    if (!searchText) return true;
    const q = searchText.toLowerCase();
    return (
      item.title.toLowerCase().includes(q) ||
      item.tags.some((t) => t.toLowerCase().includes(q)) ||
      item.source?.toLowerCase().includes(q)
    );
  });

  const handleSelectReport = (item: LiteratureItem) => {
    setSelectedItem(item);
    setPromptContent(
      DEFAULT_PROMPT
        .replace('{{title}}', item.title)
        .replace('{{source}}', item.source || '-'),
    );
    setDrawerOpen(true);
  };

  const handleSubmit = () => {
    if (!selectedItem) return;
    // TODO: POST /api/execution/research with prompt content
    // For now, just log
    console.log('Submit research:', { item: selectedItem, template: promptTemplate, prompt: promptContent });
  };

  const replicationStatus = (item: LiteratureItem) => {
    if (item.factorMatch && item.strategyMatch) {
      return <Tag icon={<CheckCircleOutlined />} color="success">因子+策略已复现</Tag>;
    }
    if (item.factorMatch) {
      return <Tag icon={<CheckCircleOutlined />} color="processing">因子已复现</Tag>;
    }
    if (item.strategyMatch) {
      return <Tag icon={<CheckCircleOutlined />} color="processing">策略已复现</Tag>;
    }
    return <Tag icon={<ClockCircleOutlined />} color="default">未复现</Tag>;
  };

  return (
    <div style={{ display: 'flex', flex: 1, overflow: 'hidden' }}>
      {/* 搜索结果列表 */}
      <div style={{ flex: 1, padding: '16px 24px', overflow: 'auto' }}>
        <Input
          prefix={<SearchOutlined />}
          placeholder="搜索文献 (标题、标签、来源)..."
          value={searchText}
          onChange={(e) => setSearchText(e.target.value)}
          style={{ marginBottom: 16, maxWidth: 500 }}
          size="large"
        />

        {filteredItems.length === 0 ? (
          <Empty description="无匹配文献" />
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
            {filteredItems.map((item) => (
              <div
                key={item.id}
                onClick={() => handleSelectReport(item)}
                style={{
                  padding: '14px 16px',
                  borderBottom: '1px solid var(--line)',
                  cursor: 'pointer',
                  background: selectedItem?.id === item.id ? 'var(--accent-soft)' : 'transparent',
                  borderRadius: 4,
                  transition: 'background 0.15s',
                }}
                onMouseEnter={(e) => {
                  if (selectedItem?.id !== item.id) e.currentTarget.style.background = 'var(--surface-hover)';
                }}
                onMouseLeave={(e) => {
                  if (selectedItem?.id !== item.id) e.currentTarget.style.background = 'transparent';
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
                  <div style={{ flex: 1 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6 }}>
                      <Text strong style={{ fontSize: 14 }}>{item.title}</Text>
                      {replicationStatus(item)}
                    </div>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                      {item.tags.map((t) => (
                        <Tag key={t} style={{ fontSize: 11, margin: 0 }}>{t}</Tag>
                      ))}
                      <Text type="secondary" style={{ fontSize: 12 }}>
                        {item.source} · {item.date}
                      </Text>
                    </div>
                    {(item.factorMatch || item.strategyMatch) && (
                      <div style={{ marginTop: 4, fontSize: 12, color: 'var(--muted)' }}>
                        {item.factorMatch && <span>因子: factor/research/*/{item.factorMatch}/</span>}
                        {item.factorMatch && item.strategyMatch && <span> · </span>}
                        {item.strategyMatch && <span>策略: strategy/research/*/{item.strategyMatch}/</span>}
                      </div>
                    )}
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* 右侧提交 Drawer */}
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
                  {selectedItem.source} · {selectedItem.date}
                </Text>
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
