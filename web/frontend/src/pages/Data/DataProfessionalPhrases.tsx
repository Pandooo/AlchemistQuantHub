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
  Tag,
  Typography,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import {
  BookOutlined,
  CheckCircleOutlined,
  FileSearchOutlined,
  TagsOutlined,
} from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '../../api/client';

const { Paragraph, Text, Title } = Typography;

type Decision = 'all' | 'accepted' | 'borderline' | 'rejected';
type PhraseType = 'all' | 'alias' | 'expression' | 'jargon' | 'reject';

interface PhraseSummary {
  extraction_status: string;
  asset_status: string;
  pipeline_version: string | null;
  model: string | null;
  fallback_model: string | null;
  selected_documents: number;
  missing_content: number;
  initial_batches: number;
  checkpoint_count: number;
  checkpoint_total_count: number;
  checkpoint_failed_count: number;
  checkpoint_unknown_count: number;
  checkpoint_provider_retry_batches: number;
  checkpoint_schema_retry_batches: number;
  candidate_occurrences: number;
  phrase_groups: number;
  phrase_assets: number;
  accepted: number;
  borderline: number;
  rejected: number;
  failed_batches: number;
  unresolved_saturated_batches: number;
  started_at: string | null;
  completed_at: string | null;
}

interface PhraseEvidence {
  occurrence_id: string;
  document_id: string;
  title: string;
  uploader: string;
  publish_ts: string;
  surface_text: string;
  context: string;
  pit_eligible: boolean;
}

interface PhraseItem {
  phrase_id: string;
  normalized_phrase: string;
  phrase_type: string;
  asset_decision: string;
  decision_family: string;
  support_state: string;
  document_count: number;
  author_count: number;
  occurrence_count: number;
  first_seen_ts: string;
  last_seen_ts: string;
  meaning_in_context: string;
  use_when: string;
  do_not_use_when: string;
  inference: string;
  evaluation_reason: string;
  surface_forms: string[];
  categories_predicted: string[];
  evidence: PhraseEvidence[];
}

interface PhraseListResponse {
  items: PhraseItem[];
  total: number;
  page: number;
  page_size: number;
  facets: { support_states: string[] };
}

const decisionTag = (item: PhraseItem) => {
  if (item.decision_family === 'accepted') {
    return <Tag color="success">{item.asset_decision}</Tag>;
  }
  if (item.decision_family === 'borderline') {
    return <Tag color="warning">{item.asset_decision}</Tag>;
  }
  return <Tag>{item.asset_decision || 'unknown'}</Tag>;
};

const typeLabel: Record<string, string> = {
  alias: '专名/简称',
  expression: '专业表达',
  jargon: '市场行话',
  reject: '拒绝',
};

const DataProfessionalPhrases: React.FC = () => {
  const [decision, setDecision] = useState<Decision>('all');
  const [phraseType, setPhraseType] = useState<PhraseType>('all');
  const [supportState, setSupportState] = useState('');
  const [searchInput, setSearchInput] = useState('');
  const [query, setQuery] = useState('');
  const [page, setPage] = useState(1);
  const [selectedId, setSelectedId] = useState('');
  const pageSize = 30;

  const summaryQuery = useQuery({
    queryKey: ['professional-phrase-summary'],
    queryFn: () => apiFetch<PhraseSummary>('/data/professional-phrases/summary'),
    refetchInterval: (queryResult) => (
      queryResult.state.data?.asset_status === 'complete' ? false : 15_000
    ),
  });
  const assetsReady = summaryQuery.data?.asset_status === 'complete';
  const listQuery = useQuery({
    queryKey: [
      'professional-phrase-list',
      decision,
      phraseType,
      supportState,
      query,
      page,
    ],
    queryFn: () => {
      const params = new URLSearchParams({
        decision,
        phrase_type: phraseType,
        support_state: supportState,
        q: query,
        page: String(page),
        page_size: String(pageSize),
      });
      return apiFetch<PhraseListResponse>(
        `/data/professional-phrases?${params.toString()}`,
      );
    },
    enabled: assetsReady,
  });
  const listItems = listQuery.data?.items || [];
  const effectiveSelectedId = listItems.some(
    (item) => item.phrase_id === selectedId,
  )
    ? selectedId
    : listItems[0]?.phrase_id || '';
  const detailQuery = useQuery({
    queryKey: ['professional-phrase-detail', effectiveSelectedId],
    queryFn: () => apiFetch<PhraseItem>(
      `/data/professional-phrases/${encodeURIComponent(effectiveSelectedId)}`,
    ),
    enabled: assetsReady && Boolean(effectiveSelectedId),
  });

  const columns = useMemo<ColumnsType<PhraseItem>>(() => [
    {
      title: '表达资产',
      key: 'phrase',
      render: (_value, record) => (
        <div>
          <Space size={4} wrap>
            {decisionTag(record)}
            <Tag color="blue">{typeLabel[record.phrase_type] || record.phrase_type}</Tag>
          </Space>
          <div style={{ marginTop: 6 }}>
            <Text strong>{record.normalized_phrase}</Text>
          </div>
          <Paragraph
            type="secondary"
            ellipsis={{ rows: 2 }}
            style={{ margin: '4px 0 0', fontSize: 12 }}
          >
            {record.meaning_in_context || record.evaluation_reason}
          </Paragraph>
        </div>
      ),
    },
    {
      title: '证据',
      key: 'support',
      width: 150,
      render: (_value, record) => (
        <Text type="secondary">
          {record.document_count} 篇 · {record.author_count} 作者
          <br />
          {record.support_state}
        </Text>
      ),
    },
  ], []);

  const summary = summaryQuery.data;
  const progress = summary?.initial_batches
    ? Math.min(
      100,
      Math.round((summary.checkpoint_count / summary.initial_batches) * 100),
    )
    : 0;
  const detail = detailQuery.data;
  const resetList = () => {
    setPage(1);
    setSelectedId('');
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', flex: 1, minHeight: 0 }}>
      <div style={{ padding: '16px 24px', borderBottom: '1px solid var(--line)' }}>
        <Space orientation="vertical" size={12} style={{ width: '100%' }}>
          <div>
            <Title level={4} style={{ margin: 0 }}>
              <TagsOutlined /> 专业短语资产
            </Title>
            <Text type="secondary">
              查看全量报告的专名、市场行话和逻辑压缩表达，以及原文证据与使用边界。
            </Text>
          </div>
          <Row gutter={12}>
            <Col span={5}>
              <Card size="small">
                <Statistic title="纳入正文" value={summary?.selected_documents || 0} />
              </Card>
            </Col>
            <Col span={5}>
              <Card size="small">
                <Statistic title="候选 occurrence" value={summary?.candidate_occurrences || 0} />
              </Card>
            </Col>
            <Col span={4}>
              <Card size="small">
                <Statistic title="Accepted" value={summary?.accepted || 0} />
              </Card>
            </Col>
            <Col span={4}>
              <Card size="small">
                <Statistic title="Borderline" value={summary?.borderline || 0} />
              </Card>
            </Col>
            <Col span={6}>
              <Card size="small">
                <Space orientation="vertical" size={2} style={{ width: '100%' }}>
                  <Text>
                    有效抽取 {summary?.checkpoint_count || 0}/{summary?.initial_batches || 0}
                  </Text>
                  <Progress
                    percent={progress}
                    status={
                      summary?.failed_batches || summary?.checkpoint_failed_count
                        ? 'exception'
                        : 'active'
                    }
                    size="small"
                  />
                  {Boolean(summary?.checkpoint_failed_count) && (
                    <Text type="danger">
                      当前失败 {summary?.checkpoint_failed_count} 批，等待自动重跑
                    </Text>
                  )}
                  <Text type="secondary">
                    {summary?.model || '-'} → {summary?.fallback_model || '无 fallback'}
                  </Text>
                </Space>
              </Card>
            </Col>
          </Row>
          {!assetsReady && (
            <Alert
              showIcon
              type="info"
              title="全量词典尚在构建"
              description={`抽取状态：${summary?.extraction_status || 'not_started'}；资产状态：${summary?.asset_status || 'not_started'}。页面每15秒刷新进度，只有统一评价与说明完成后才展示词典。`}
            />
          )}
          <Space wrap>
            <Segmented
              value={decision}
              disabled={!assetsReady}
              onChange={(value) => {
                setDecision(value as Decision);
                resetList();
              }}
              options={[
                { label: '全部', value: 'all' },
                { label: 'Accepted', value: 'accepted' },
                { label: 'Borderline', value: 'borderline' },
                { label: 'Rejected', value: 'rejected' },
              ]}
            />
            <Select
              value={phraseType}
              disabled={!assetsReady}
              style={{ width: 150 }}
              onChange={(value) => {
                setPhraseType(value);
                resetList();
              }}
              options={[
                { label: '全部类型', value: 'all' },
                { label: '专名/简称', value: 'alias' },
                { label: '专业表达', value: 'expression' },
                { label: '市场行话', value: 'jargon' },
                { label: '拒绝', value: 'reject' },
              ]}
            />
            <Select
              allowClear
              disabled={!assetsReady}
              placeholder="支持强度"
              value={supportState || undefined}
              style={{ width: 210 }}
              onChange={(value) => {
                setSupportState(value || '');
                resetList();
              }}
              options={(listQuery.data?.facets.support_states || []).map((value) => ({
                label: value,
                value,
              }))}
            />
            <Input.Search
              value={searchInput}
              disabled={!assetsReady}
              onChange={(event) => setSearchInput(event.target.value)}
              onSearch={(value) => {
                setQuery(value.trim());
                resetList();
              }}
              allowClear
              placeholder="搜索短语、含义或使用边界"
              style={{ width: 320 }}
            />
          </Space>
        </Space>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(460px, 42%) 1fr', flex: 1, minHeight: 0 }}>
        <div style={{ overflow: 'auto', borderRight: '1px solid var(--line)', padding: 12 }}>
          <Table<PhraseItem>
            columns={columns}
            dataSource={listItems}
            rowKey="phrase_id"
            loading={listQuery.isLoading}
            size="small"
            locale={{ emptyText: assetsReady ? '没有匹配短语' : '等待全量词典完成' }}
            pagination={{
              current: page,
              pageSize,
              total: listQuery.data?.total || 0,
              showSizeChanger: false,
              showTotal: (total) => `共 ${total.toLocaleString()} 条`,
              onChange: (nextPage) => {
                setPage(nextPage);
                setSelectedId('');
              },
            }}
            onRow={(record) => ({
              onClick: () => setSelectedId(record.phrase_id),
              style: {
                cursor: 'pointer',
                background: record.phrase_id === effectiveSelectedId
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
            <Empty description={assetsReady ? '请选择专业短语' : '等待全量词典完成'} />
          ) : (
            <Space orientation="vertical" size={12} style={{ width: '100%' }}>
              <Card>
                <Space orientation="vertical" size={10} style={{ width: '100%' }}>
                  <Space wrap>
                    {decisionTag(detail)}
                    <Tag color="blue">{typeLabel[detail.phrase_type] || detail.phrase_type}</Tag>
                    <Tag>{detail.support_state}</Tag>
                  </Space>
                  <Title level={2} style={{ margin: 0 }}>
                    {detail.normalized_phrase}
                  </Title>
                  <Space wrap>
                    {(detail.surface_forms || []).map((value) => (
                      <Tag key={value}>{value}</Tag>
                    ))}
                  </Space>
                  <Paragraph style={{ margin: 0 }}>
                    <BookOutlined /> {detail.meaning_in_context || '-'}
                  </Paragraph>
                  <Alert
                    type="success"
                    showIcon
                    icon={<CheckCircleOutlined />}
                    title="适用语境"
                    description={detail.use_when || '-'}
                  />
                  <Alert
                    type="warning"
                    showIcon
                    title="禁止或失效语境"
                    description={detail.do_not_use_when || '-'}
                  />
                  {detail.inference && (
                    <Text type="secondary">编辑推断：{detail.inference}</Text>
                  )}
                  <Text type="secondary">
                    {detail.document_count} 篇报告 · {detail.author_count} 位作者 ·
                    首见 {detail.first_seen_ts || '-'} · 末见 {detail.last_seen_ts || '-'}
                  </Text>
                </Space>
              </Card>
              <Card title={<><FileSearchOutlined /> 原文证据</>}>
                <Space orientation="vertical" size={12} style={{ width: '100%' }}>
                  {(detail.evidence || []).map((evidence) => (
                    <Card key={evidence.occurrence_id} size="small">
                      <Space orientation="vertical" size={4} style={{ width: '100%' }}>
                        <Space wrap>
                          <Tag color={evidence.pit_eligible ? 'success' : 'error'}>
                            {evidence.pit_eligible ? 'PIT有效' : 'PIT阻断'}
                          </Tag>
                          <Text strong>{evidence.title || evidence.document_id}</Text>
                          <Text type="secondary">
                            {evidence.publish_ts} · {evidence.uploader}
                          </Text>
                        </Space>
                        <Text code>{evidence.surface_text}</Text>
                        <Paragraph style={{ margin: 0 }}>{evidence.context}</Paragraph>
                        <Text type="secondary">{evidence.document_id}</Text>
                      </Space>
                    </Card>
                  ))}
                </Space>
              </Card>
            </Space>
          )}
        </div>
      </div>
    </div>
  );
};

export default DataProfessionalPhrases;
