import React, { useMemo, useState } from 'react';
import {
  Alert,
  Card,
  Col,
  Empty,
  Input,
  Progress,
  Row,
  Segmented,
  Select,
  Space,
  Spin,
  Statistic,
  Table,
  Tabs,
  Tag,
  Typography,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import {
  BranchesOutlined,
  DatabaseOutlined,
  ExperimentOutlined,
  SearchOutlined,
} from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '../../api/client';

const { Paragraph, Text, Title } = Typography;

type LabelStatus = 'all' | 'valid' | 'failed' | 'pending';
type Selection = 'all' | 'selected' | 'unselected';
type FeatureRow = Record<string, unknown>;

interface FeatureSummary {
  generated_at: string;
  documents: number;
  source_spans: number;
  retrieval_chunks: number;
  label_sample_selected: number;
  feature_pack_valid: number;
  feature_pack_failed: number;
  feature_pack_pending: number;
  selected_valid: number;
  selected_failed: number;
  selected_pending: number;
  evidence_items: number;
  causal_edges: number;
  causal_chains: number;
  conflict_cards: number;
  conclusions: number;
  audit_warnings: number;
  audit_errors: number;
  publish_year_min: number;
  publish_year_max: number;
}

interface FeatureListItem {
  document_id: string;
  title: string;
  publish_ts: string;
  publish_year: number | null;
  document_type: string;
  primary_report_type: string;
  report_types: string[];
  quality_status: string;
  quality_flags: string[];
  token_count: number;
  status: 'valid' | 'failed' | 'pending';
  selected: boolean;
  sample_rank: number | null;
  density_profile: string;
  summary: string;
  topics: string[];
  regime_tags: string[];
  evidence_count: number;
  causal_edge_count: number;
  causal_chain_count: number;
  conflict_count: number;
  conclusion_count: number;
  warning_count: number;
  error_count: number;
  label_error: string;
}

interface FeatureListResponse {
  items: FeatureListItem[];
  total: number;
  page: number;
  page_size: number;
  facets: {
    publish_years: number[];
    report_types: string[];
  };
}

interface FeatureDetail {
  index: FeatureListItem;
  label: Record<string, unknown>;
  feature_pack: {
    sections?: Record<string, FeatureRow>;
  };
  meta: FeatureRow[];
  evidence_items: FeatureRow[];
  causal_edges: FeatureRow[];
  causal_chains: FeatureRow[];
  conflict_cards: FeatureRow[];
  conclusions: FeatureRow[];
  audit: FeatureRow[];
}

const statusTag = (status: FeatureListItem['status']) => {
  if (status === 'valid') return <Tag color="success">Valid</Tag>;
  if (status === 'failed') return <Tag color="error">Failed</Tag>;
  return <Tag>Pending</Tag>;
};

const jsonText = (value: unknown) => {
  if (value === null || value === undefined || value === '') return '-';
  if (typeof value === 'string') return value;
  return JSON.stringify(value, null, 2);
};

const JsonBlock: React.FC<{ value: unknown }> = ({ value }) => (
  <pre
    style={{
      whiteSpace: 'pre-wrap',
      wordBreak: 'break-word',
      margin: 0,
      padding: 16,
      borderRadius: 8,
      background: 'var(--bg-layout)',
      fontSize: 12,
      lineHeight: 1.65,
    }}
  >
    {jsonText(value)}
  </pre>
);

const DataTrainingFeatures: React.FC = () => {
  const [status, setStatus] = useState<LabelStatus>('all');
  const [selection, setSelection] = useState<Selection>('selected');
  const [publishYear, setPublishYear] = useState<number>();
  const [reportType, setReportType] = useState('');
  const [searchInput, setSearchInput] = useState('');
  const [query, setQuery] = useState('');
  const [page, setPage] = useState(1);
  const [selectedId, setSelectedId] = useState('');
  const pageSize = 30;

  const summaryQuery = useQuery({
    queryKey: ['training-feature-summary'],
    queryFn: () => apiFetch<FeatureSummary>('/data/training-features/summary'),
  });
  const listQuery = useQuery({
    queryKey: [
      'training-feature-list',
      status,
      selection,
      publishYear,
      reportType,
      query,
      page,
    ],
    queryFn: () => {
      const params = new URLSearchParams({
        status,
        selected: selection,
        report_type: reportType,
        q: query,
        page: String(page),
        page_size: String(pageSize),
      });
      if (publishYear) params.set('publish_year', String(publishYear));
      return apiFetch<FeatureListResponse>(
        `/data/training-features?${params.toString()}`,
      );
    },
  });

  const listItems = listQuery.data?.items || [];
  const effectiveSelectedId = listItems.some(
    (item) => item.document_id === selectedId,
  )
    ? selectedId
    : listItems[0]?.document_id || '';
  const detailQuery = useQuery({
    queryKey: ['training-feature-detail', effectiveSelectedId],
    queryFn: () => apiFetch<FeatureDetail>(
      `/data/training-features/${encodeURIComponent(effectiveSelectedId)}`,
    ),
    enabled: Boolean(effectiveSelectedId),
  });

  const columns = useMemo<ColumnsType<FeatureListItem>>(() => [
    {
      title: '样本',
      key: 'sample',
      render: (_value, record) => (
        <div>
          <Space size={4} wrap>
            {statusTag(record.status)}
            {record.selected && <Tag color="processing">#{record.sample_rank}</Tag>}
            <Tag>{record.publish_year || '无日期'}</Tag>
            <Tag>{record.primary_report_type}</Tag>
          </Space>
          <div style={{ marginTop: 6 }}>
            <Text strong>{record.title || '未命名报告'}</Text>
          </div>
          <Paragraph
            type="secondary"
            ellipsis={{ rows: 2 }}
            style={{ margin: '4px 0 0', fontSize: 12 }}
          >
            {record.summary || record.label_error || record.quality_flags.join(' · ') || '等待机器预标'}
          </Paragraph>
        </div>
      ),
    },
    {
      title: '特征',
      key: 'features',
      width: 150,
      render: (_value, record) => (
        <Text type="secondary">
          证据 {record.evidence_count} · 边 {record.causal_edge_count}
          <br />
          矛盾 {record.conflict_count} · 结论 {record.conclusion_count}
        </Text>
      ),
    },
  ], []);

  const summary = summaryQuery.data;
  const completed = (summary?.selected_valid || 0) + (summary?.selected_failed || 0);
  const progress = summary?.label_sample_selected
    ? Math.round((completed / summary.label_sample_selected) * 100)
    : 0;
  const detail = detailQuery.data;
  const resetList = () => {
    setPage(1);
    setSelectedId('');
  };

  const evidenceColumns: ColumnsType<FeatureRow> = [
    { title: '概念', dataIndex: 'standardized_concept', width: 180 },
    { title: '指标', dataIndex: 'indicator', width: 150 },
    { title: '证据', dataIndex: 'surface_text' },
    { title: '方向/数值', dataIndex: 'value_or_direction_json', width: 180 },
  ];
  const edgeColumns: ColumnsType<FeatureRow> = [
    { title: '原因', dataIndex: 'source_node' },
    { title: '关系', dataIndex: 'relation', width: 100 },
    { title: '结果', dataIndex: 'target_node' },
    { title: '条件', dataIndex: 'conditions_json' },
  ];
  const conflictColumns: ColumnsType<FeatureRow> = [
    { title: '力量 A', dataIndex: 'force_a' },
    { title: '力量 B', dataIndex: 'force_b' },
    { title: '约束', dataIndex: 'binding_constraint' },
    { title: '主导力量', dataIndex: 'dominant_force' },
  ];
  const conclusionColumns: ColumnsType<FeatureRow> = [
    { title: '结论', dataIndex: 'claim' },
    { title: '期限', dataIndex: 'horizon', width: 100 },
    { title: '置信度', dataIndex: 'confidence', width: 100 },
  ];
  const auditColumns: ColumnsType<FeatureRow> = [
    { title: '级别', dataIndex: 'severity', width: 90 },
    { title: '阶段', dataIndex: 'stage', width: 100 },
    { title: '事件', dataIndex: 'event_type', width: 180 },
    { title: '说明', dataIndex: 'detail' },
  ];

  const tabItems = [
    {
      key: 'pack',
      label: '八段压缩',
      children: detail?.index.status === 'valid'
        ? <JsonBlock value={detail.feature_pack.sections || {}} />
        : <Empty description="当前文档尚无合法 FeaturePack" />,
    },
    {
      key: 'evidence',
      label: `证据 ${detail?.evidence_items.length || 0}`,
      children: (
        <Table
          rowKey={(record) => String(record.evidence_id)}
          columns={evidenceColumns}
          dataSource={detail?.evidence_items || []}
          pagination={false}
          size="small"
        />
      ),
    },
    {
      key: 'logic',
      label: `因果 ${detail?.causal_edges.length || 0}`,
      children: (
        <Space orientation="vertical" style={{ width: '100%' }}>
          <Table
            rowKey={(record) => String(record.edge_id)}
            columns={edgeColumns}
            dataSource={detail?.causal_edges || []}
            pagination={false}
            size="small"
          />
          <JsonBlock value={detail?.causal_chains || []} />
        </Space>
      ),
    },
    {
      key: 'conflict',
      label: `核心矛盾 ${detail?.conflict_cards.length || 0}`,
      children: (
        <Table
          rowKey={(record) => String(record.conflict_id)}
          columns={conflictColumns}
          dataSource={detail?.conflict_cards || []}
          pagination={false}
          size="small"
        />
      ),
    },
    {
      key: 'conclusion',
      label: `结论 ${detail?.conclusions.length || 0}`,
      children: (
        <Table
          rowKey={(record) => String(record.conclusion_id)}
          columns={conclusionColumns}
          dataSource={detail?.conclusions || []}
          pagination={false}
          size="small"
        />
      ),
    },
    {
      key: 'audit',
      label: `审计 ${detail?.audit.length || 0}`,
      children: (
        <Table
          rowKey={(_record, index) => String(index)}
          columns={auditColumns}
          dataSource={detail?.audit || []}
          pagination={false}
          size="small"
        />
      ),
    },
  ];

  return (
    <div style={{ display: 'flex', flexDirection: 'column', flex: 1, minHeight: 0 }}>
      <div style={{ padding: '16px 24px', borderBottom: '1px solid var(--line)' }}>
        <Space orientation="vertical" size={12} style={{ width: '100%' }}>
          <div>
            <Title level={4} style={{ margin: 0 }}>
              <ExperimentOutlined /> 训练标签与特征集
            </Title>
            <Text type="secondary">
              查看全量 prepare、100 篇分层 Qoder 机器预标及八段扁平特征；页面只读。
            </Text>
          </div>
          <Row gutter={12}>
            <Col span={5}>
              <Card size="small"><Statistic title="原始文档" value={summary?.documents || 0} /></Card>
            </Col>
            <Col span={5}>
              <Card size="small"><Statistic title="原子 Span" value={summary?.source_spans || 0} /></Card>
            </Col>
            <Col span={5}>
              <Card size="small"><Statistic title="结构 Chunk" value={summary?.retrieval_chunks || 0} /></Card>
            </Col>
            <Col span={9}>
              <Card size="small">
                <Space orientation="vertical" size={2} style={{ width: '100%' }}>
                  <Text>机器预标 {completed}/{summary?.label_sample_selected || 0}</Text>
                  <Progress
                    percent={progress}
                    status={summary?.selected_failed ? 'exception' : 'active'}
                    size="small"
                  />
                  <Text type="secondary">
                    Valid {summary?.selected_valid || 0} · Failed {summary?.selected_failed || 0}
                    {' '}· Pending {summary?.selected_pending || 0}
                  </Text>
                </Space>
              </Card>
            </Col>
          </Row>
          <Space wrap>
            <Segmented
              value={selection}
              onChange={(value) => {
                setSelection(value as Selection);
                resetList();
              }}
              options={[
                { label: '首轮样本', value: 'selected' },
                { label: '全部文档', value: 'all' },
                { label: '未入选', value: 'unselected' },
              ]}
            />
            <Select
              value={status}
              style={{ width: 120 }}
              onChange={(value) => {
                setStatus(value);
                resetList();
              }}
              options={[
                { label: '全部状态', value: 'all' },
                { label: 'Valid', value: 'valid' },
                { label: 'Failed', value: 'failed' },
                { label: 'Pending', value: 'pending' },
              ]}
            />
            <Select
              allowClear
              placeholder="年份"
              value={publishYear}
              style={{ width: 110 }}
              onChange={(value) => {
                setPublishYear(value);
                resetList();
              }}
              options={(listQuery.data?.facets.publish_years || []).map((year) => ({
                label: year,
                value: year,
              }))}
            />
            <Select
              allowClear
              placeholder="报告类型"
              value={reportType || undefined}
              style={{ width: 170 }}
              onChange={(value) => {
                setReportType(value || '');
                resetList();
              }}
              options={(listQuery.data?.facets.report_types || []).map((value) => ({
                label: value,
                value,
              }))}
            />
            <Input.Search
              value={searchInput}
              onChange={(event) => setSearchInput(event.target.value)}
              onSearch={(value) => {
                setQuery(value.trim());
                resetList();
              }}
              allowClear
              enterButton={<SearchOutlined />}
              placeholder="搜索标题、主题、regime、矛盾或错误"
              style={{ width: 360 }}
            />
          </Space>
        </Space>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(460px, 42%) 1fr', flex: 1, minHeight: 0 }}>
        <div style={{ overflow: 'auto', borderRight: '1px solid var(--line)', padding: 12 }}>
          <Table<FeatureListItem>
            columns={columns}
            dataSource={listItems}
            rowKey="document_id"
            loading={listQuery.isLoading}
            size="small"
            pagination={{
              current: page,
              pageSize,
              total: listQuery.data?.total || 0,
              showSizeChanger: false,
              showTotal: (total) => `共 ${total.toLocaleString()} 篇`,
              onChange: (nextPage) => {
                setPage(nextPage);
                setSelectedId('');
              },
            }}
            onRow={(record) => ({
              onClick: () => setSelectedId(record.document_id),
              style: {
                cursor: 'pointer',
                background: record.document_id === effectiveSelectedId
                  ? 'var(--bg-selected)'
                  : undefined,
              },
            })}
          />
        </div>

        <div style={{ overflow: 'auto', padding: 16, background: 'var(--bg-layout)' }}>
          {detailQuery.isLoading ? (
            <div style={{ textAlign: 'center', padding: 80 }}><Spin /></div>
          ) : !detail ? (
            <Empty description="请选择文档" />
          ) : (
            <Card>
              <Space orientation="vertical" size={12} style={{ width: '100%' }}>
                <div>
                  <Space wrap>
                    {statusTag(detail.index.status)}
                    {detail.index.selected && (
                      <Tag color="processing">样本 #{detail.index.sample_rank}</Tag>
                    )}
                    <Tag>{detail.index.publish_year}</Tag>
                    <Tag>{detail.index.density_profile}</Tag>
                  </Space>
                  <Title level={3} style={{ margin: '8px 0 4px' }}>
                    {detail.index.title || '未命名报告'}
                  </Title>
                  <Text type="secondary">
                    {detail.index.document_id} · {detail.index.token_count.toLocaleString()} tokens
                  </Text>
                </div>
                {detail.index.status === 'failed' && (
                  <Alert type="error" showIcon title="标签失败" description={detail.index.label_error} />
                )}
                {detail.index.status === 'pending' && (
                  <Alert type="info" showIcon title="等待 Qoder 机器预标" />
                )}
                <Space wrap>
                  <Tag icon={<DatabaseOutlined />}>证据 {detail.index.evidence_count}</Tag>
                  <Tag icon={<BranchesOutlined />}>因果边 {detail.index.causal_edge_count}</Tag>
                  <Tag>因果链 {detail.index.causal_chain_count}</Tag>
                  <Tag>核心矛盾 {detail.index.conflict_count}</Tag>
                  <Tag>结论 {detail.index.conclusion_count}</Tag>
                </Space>
                <Tabs items={tabItems} destroyOnHidden />
              </Space>
            </Card>
          )}
        </div>
      </div>
    </div>
  );
};

export default DataTrainingFeatures;
