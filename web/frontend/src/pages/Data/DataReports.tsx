import React, { useMemo, useState } from 'react';
import {
  Card,
  Descriptions,
  Empty,
  Image,
  Input,
  Segmented,
  Select,
  Space,
  Spin,
  Table,
  Tag,
  Typography,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { FileTextOutlined, SearchOutlined } from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '../../api/client';

const { Paragraph, Text, Title } = Typography;

type ReportType = 'all' | 'article' | 'report';
type ReportRootResolution =
  | 'all'
  | 'structure'
  | 'text_fallback'
  | 'orphan_children_fallback'
  | 'missing_structure_root_id'
  | 'missing_structure';
type RecoveryStatus =
  | 'all'
  | 'root_only'
  | 'support_augmented'
  | 'support_recovered'
  | 'missing';

interface ReportListItem {
  document_id: string;
  dataset_type: 'article' | 'report';
  source_root_id: string;
  structure_root_id: string;
  report_root_resolution:
    | ''
    | 'structure'
    | 'text_fallback'
    | 'orphan_children_fallback'
    | 'missing_structure_root_id'
    | 'missing_structure';
  title: string;
  source_title: string;
  title_source: 'root_title' | 'topic_version' | 'topic_without_version' | 'missing';
  subtitle: string;
  uploader: string;
  publish_ts: string;
  update_ts: string;
  block_count: number;
  text_block_count: number;
  chart_block_count: number;
  image_block_count: number;
  unresolved_ref_count: number;
  source_graph_status:
    | 'resolved'
    | 'partial'
    | 'unresolved'
    | 'missing_structure'
    | 'empty';
  replay_issue_types_json: string;
  content_char_count: number;
  content_preview: string;
  topic_ids_json: string;
  topic_titles_json: string;
  topic_relations_json: string;
  content_storage_versions_json: string;
  root_content_char_count: number;
  recovered_content_char_count: number;
  content_recovery_status: Exclude<RecoveryStatus, 'all'>;
  content_recovery_methods_json: string;
  support_record_ids_json: string;
  quality_status: 'ok' | 'warning' | 'visual' | 'empty';
}

interface ReportListResponse {
  items: ReportListItem[];
  total: number;
  page: number;
  page_size: number;
}

interface ReportDetail extends ReportListItem {
  document_type: 'word' | 'ppt';
  source_root_id: string;
  create_ts: string;
  content_text: string;
  body_html_source: 'none' | 'source_v_body_html' | 'visual_transcription';
  body_html_provenance_json: string;
  valid_id: string;
  level_id: string;
  version: string;
  topic_id: string;
  body_html_available: boolean;
  body_html_fallback_used: boolean;
  content_display_source:
    | 'canonical_content_text'
    | 'body_html_fallback'
    | 'canonical_images'
    | 'none';
  content_images: Array<{
    src: string;
    alt: string;
    title: string;
    source_html:
      | 'content_html'
      | 'body_html'
      | 'image_component'
      | 'report_img'
      | 'custom_chart_cover';
    source_image_id?: string;
    source_chart_id?: string;
    source_path?: string;
    transport_status?: string;
  }>;
  content_image_count: number;
  content_image_reference_count: number;
  content_image_unavailable_count: number;
}

const qualityTag = (
  status: ReportListItem['quality_status'],
  bodyHTMLFallbackUsed = false,
) => {
  if (status === 'empty') return <Tag color="error">空正文</Tag>;
  if (status === 'visual') return <Tag color="cyan">可回放图片·无文字</Tag>;
  if (bodyHTMLFallbackUsed) {
    return <Tag color="warning">正文待语料重建</Tag>;
  }
  if (status === 'warning') return <Tag color="warning">有未解析引用</Tag>;
  return <Tag color="success">正文完整</Tag>;
};

const sourceGraphTag = (status: ReportListItem['source_graph_status']) => {
  if (status === 'missing_structure') {
    return <Tag color="error">Structure根断链</Tag>;
  }
  if (status === 'unresolved') {
    return <Tag color="warning">组件未解析</Tag>;
  }
  if (status === 'partial') {
    return <Tag color="warning">关系部分回放</Tag>;
  }
  if (status === 'resolved') {
    return <Tag color="success">关系已回放</Tag>;
  }
  return <Tag>关系为空</Tag>;
};

const recoveryTag = (
  status: ReportListItem['content_recovery_status'],
  methodsJson = '[]',
) => {
  if (status === 'missing') return <Tag color="error">待复原</Tag>;
  if (methodsJson.includes('article_body_html_visual_transcription')) {
    return <Tag color="cyan">图片逐页复原</Tag>;
  }
  if (status === 'support_recovered') {
    return <Tag color="success">支持行复原</Tag>;
  }
  if (status === 'support_augmented') {
    return <Tag color="processing">支持行补全</Tag>;
  }
  return <Tag>根节点原文</Tag>;
};

const storageVersionTags = (value: string) => {
  let versions: string[] = [];
  try {
    const parsed = JSON.parse(value || '[]');
    if (Array.isArray(parsed)) versions = parsed;
  } catch {
    versions = [];
  }
  const labels: Record<string, string> = {
    v1_component_text: 'v1 Component→Text',
    v2_component_article: 'v2 Component→Article',
    v3_inline_text: 'v3 BodyID→Text',
  };
  return versions.map((version) => (
    <Tag color="geekblue" key={version}>
      {labels[version] || version}
    </Tag>
  ));
};

const topicTags = (value: string) => {
  let topics: string[] = [];
  try {
    const parsed = JSON.parse(value || '[]');
    if (Array.isArray(parsed)) topics = parsed.filter(
      (topic): topic is string => typeof topic === 'string' && Boolean(topic),
    );
  } catch {
    topics = [];
  }
  return topics.map((topic) => (
    <Tag color="magenta" key={topic}>专题：{topic}</Tag>
  ));
};

const titleSourceTag = (value: ReportListItem['title_source']) => {
  if (value === 'topic_version') {
    return <Tag color="cyan">Topic+版本生成标题</Tag>;
  }
  if (value === 'topic_without_version') {
    return <Tag color="warning">Topic生成标题·缺版本</Tag>;
  }
  if (value === 'missing') return <Tag color="error">标题待解析</Tag>;
  return null;
};

const rootIdLabel = (datasetType: ReportListItem['dataset_type']) => (
  datasetType === 'article' ? 'Article V_ID' : 'Report V_ID'
);

const bodyHTMLSourceLabel = (detail: ReportDetail) => {
  if (detail.body_html_fallback_used) return 'body_html 字段临时回放';
  if (detail.body_html_source === 'visual_transcription') {
    return '图片逐页视觉复原';
  }
  if (detail.body_html_source === 'source_v_body_html') {
    return 'Article.V_BODY_HTML';
  }
  return detail.body_html_available ? 'body_html（待补来源）' : '-';
};

const reportRootResolutionLabel = (
  value: ReportListItem['report_root_resolution'],
) => {
  const labels: Record<string, string> = {
    structure: 'Structure 根已命中',
    text_fallback: 'Text 根兼容回放',
    orphan_children_fallback: 'Structure 孤儿子树回放',
    missing_structure_root_id: '根字段为空',
    missing_structure: 'Structure 根断链',
  };
  return labels[value] || '-';
};

const imageSourceLabel = (
  value: ReportDetail['content_images'][number]['source_html'],
) => {
  const labels: Record<string, string> = {
    content_html: '正文 HTML',
    body_html: 'BodyHTML',
    image_component: 'Image 组件',
    report_img: 'Report 图片',
    custom_chart_cover: 'CustomChart 封面',
  };
  return labels[value] || value;
};

const DataReports: React.FC = () => {
  const [documentType, setDocumentType] = useState<ReportType>('all');
  const [uploader, setUploader] = useState('');
  const [recoveryStatus, setRecoveryStatus] = useState<RecoveryStatus>('all');
  const [reportRootResolution, setReportRootResolution] =
    useState<ReportRootResolution>('all');
  const [searchInput, setSearchInput] = useState('');
  const [query, setQuery] = useState('');
  const [page, setPage] = useState(1);
  const [selectedId, setSelectedId] = useState('');
  const pageSize = 30;

  const listQuery = useQuery({
    queryKey: [
      'mac-report-list',
      documentType,
      uploader,
      recoveryStatus,
      reportRootResolution,
      query,
      page,
    ],
    queryFn: () => {
      const params = new URLSearchParams({
        document_type: documentType,
        uploader,
        recovery_status: recoveryStatus,
        report_root_resolution: reportRootResolution,
        q: query,
        page: String(page),
        page_size: String(pageSize),
      });
      return apiFetch<ReportListResponse>(`/data/mac-reports?${params.toString()}`);
    },
  });

  const listItems = listQuery.data?.items || [];
  const effectiveSelectedId = listItems.some(
    (item) => item.document_id === selectedId,
  )
    ? selectedId
    : listItems[0]?.document_id || '';

  const detailQuery = useQuery({
    queryKey: ['mac-report-detail', effectiveSelectedId],
    queryFn: () => apiFetch<ReportDetail>(
      `/data/mac-reports/${encodeURIComponent(effectiveSelectedId)}`,
    ),
    enabled: Boolean(effectiveSelectedId),
  });

  const columns = useMemo<ColumnsType<ReportListItem>>(() => [
    {
      title: '报告',
      dataIndex: 'title',
      key: 'title',
      render: (_value, record) => (
        <div>
          <Space size={6}>
            <Tag color={record.dataset_type === 'article' ? 'blue' : 'purple'}>
              {record.dataset_type === 'article' ? 'Article' : 'Report'}
            </Tag>
            <Text strong>{record.title || '未命名报告'}</Text>
          </Space>
          <div style={{ marginTop: 4 }}>
            {recoveryTag(record.content_recovery_status)}
            {sourceGraphTag(record.source_graph_status)}
            {storageVersionTags(record.content_storage_versions_json)}
            {titleSourceTag(record.title_source)}
            {topicTags(record.topic_titles_json)}
          </div>
          {record.subtitle && (
            <div><Text type="secondary">{record.subtitle}</Text></div>
          )}
          <div style={{ marginTop: 4 }}>
            <Text type="secondary">
              {rootIdLabel(record.dataset_type)}：
            </Text>
            <Text
              code
              copyable={{ text: record.source_root_id }}
              style={{ whiteSpace: 'nowrap' }}
            >
              {record.source_root_id || '-'}
            </Text>
          </div>
          <Paragraph
            type="secondary"
            ellipsis={{ rows: 2 }}
            style={{ margin: '6px 0 0', fontSize: 12 }}
          >
            {record.content_preview || '暂无正文预览'}
          </Paragraph>
        </div>
      ),
    },
    {
      title: '日期',
      dataIndex: 'publish_ts',
      key: 'publish_ts',
      width: 150,
      render: (value: string, record) => (
        <div>
          <Text>{value || '-'}</Text>
          <div><Text type="secondary">{record.uploader || '-'}</Text></div>
        </div>
      ),
    },
  ], []);

  const detail = detailQuery.data;
  const switchType = (value: string | number) => {
    setDocumentType(value as ReportType);
    setPage(1);
    setSelectedId('');
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', flex: 1, minHeight: 0 }}>
      <div
        style={{
          padding: '16px 24px',
          borderBottom: '1px solid var(--line)',
          background: 'var(--bg-panel)',
        }}
      >
          <Space orientation="vertical" size={12} style={{ width: '100%' }}>
          <div>
            <Title level={4} style={{ margin: 0 }}>
              <FileTextOutlined /> MAC 报告回放
            </Title>
            <Text type="secondary">
              只读查看已组装的 Article 与 Report 正文，用于快速核对语料质量。
            </Text>
          </div>
          <Space wrap>
            <Segmented
              value={documentType}
              onChange={switchType}
              options={[
                { label: '全部', value: 'all' },
                { label: 'Article', value: 'article' },
                { label: 'Report', value: 'report' },
              ]}
            />
            <Select
              value={uploader}
              onChange={(value) => {
                setUploader(value);
                setPage(1);
                setSelectedId('');
              }}
              options={[
                { label: '全部作者', value: '' },
                { label: 'tangxiaodong', value: 'tangxiaodong' },
              ]}
              style={{ width: 180 }}
            />
            <Select
              value={recoveryStatus}
              onChange={(value) => {
                setRecoveryStatus(value);
                setPage(1);
                setSelectedId('');
              }}
              options={[
                { label: '全部复原状态', value: 'all' },
                { label: '根节点原文', value: 'root_only' },
                { label: '支持行补全', value: 'support_augmented' },
                { label: '支持行复原', value: 'support_recovered' },
                { label: '待复原', value: 'missing' },
              ]}
              style={{ width: 180 }}
            />
            <Select
              value={reportRootResolution}
              onChange={(value) => {
                setReportRootResolution(value);
                setPage(1);
                setSelectedId('');
              }}
              options={[
                { label: '全部PPT根解析', value: 'all' },
                { label: 'Structure根已命中', value: 'structure' },
                { label: 'Text根兼容回放', value: 'text_fallback' },
                {
                  label: 'Structure孤儿子树',
                  value: 'orphan_children_fallback',
                },
                { label: '根字段为空', value: 'missing_structure_root_id' },
                { label: 'Structure根断链', value: 'missing_structure' },
              ]}
              style={{ width: 190 }}
            />
            <Input.Search
              value={searchInput}
              onChange={(event) => setSearchInput(event.target.value)}
              onSearch={(value) => {
                setQuery(value.trim());
                setPage(1);
                setSelectedId('');
              }}
              allowClear
              enterButton={<SearchOutlined />}
              placeholder="搜索 V_ID、标题、作者或正文预览"
              style={{ width: 360 }}
            />
          </Space>
        </Space>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(420px, 42%) 1fr', flex: 1, minHeight: 0 }}>
        <div style={{ overflow: 'auto', borderRight: '1px solid var(--line)', padding: 12 }}>
          <Table<ReportListItem>
            columns={columns}
            dataSource={listItems}
            rowKey="document_id"
            loading={listQuery.isLoading}
            showHeader={false}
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
                  ? 'var(--accent-soft)'
                  : undefined,
              },
            })}
          />
        </div>

        <div style={{ overflow: 'auto', padding: 16 }}>
          {!effectiveSelectedId && <Empty description="选择一篇报告查看正文" />}
          {effectiveSelectedId && detailQuery.isLoading && (
            <div style={{ display: 'grid', placeItems: 'center', minHeight: 320 }}>
              <Spin size="large" />
            </div>
          )}
          {detail && (
            <Card
              variant="borderless"
              styles={{ body: { padding: 24 } }}
            >
              <Space size={8} wrap>
                <Tag color={detail.dataset_type === 'article' ? 'blue' : 'purple'}>
                  {detail.dataset_type === 'article' ? 'Article' : 'Report'}
                </Tag>
                {qualityTag(
                  detail.quality_status,
                  detail.body_html_fallback_used,
                )}
                {recoveryTag(
                  detail.content_recovery_status,
                  detail.content_recovery_methods_json,
                )}
                {sourceGraphTag(detail.source_graph_status)}
                {detail.body_html_fallback_used && (
                  <Tag color="cyan">BodyHTML 临时回放</Tag>
                )}
                {storageVersionTags(detail.content_storage_versions_json)}
                {titleSourceTag(detail.title_source)}
                {topicTags(detail.topic_titles_json)}
              </Space>
              <Title level={3} style={{ marginTop: 12, marginBottom: 4 }}>
                {detail.title || '未命名报告'}
              </Title>
              {detail.subtitle && (
                <Paragraph type="secondary">{detail.subtitle}</Paragraph>
              )}
              <Descriptions
                size="small"
                column={2}
                items={[
                  {
                    key: 'source-root-id',
                    label: rootIdLabel(detail.dataset_type),
                    children: (
                      <Text
                        code
                        copyable={{ text: detail.source_root_id }}
                        style={{ whiteSpace: 'nowrap' }}
                      >
                        {detail.source_root_id || '-'}
                      </Text>
                    ),
                  },
                  ...(detail.dataset_type === 'report'
                    ? [
                        {
                          key: 'structure-root-id',
                          label: 'Structure Root ID',
                          children: (
                            <Text
                              code
                              copyable={detail.structure_root_id
                                ? { text: detail.structure_root_id }
                                : false}
                              style={{ whiteSpace: 'nowrap' }}
                            >
                              {detail.structure_root_id || '-'}
                            </Text>
                          ),
                        },
                        {
                          key: 'report-root-resolution',
                          label: 'PPT根解析',
                          children: reportRootResolutionLabel(
                            detail.report_root_resolution,
                          ),
                        },
                      ]
                    : []),
                  { key: 'publish', label: '发布时间', children: detail.publish_ts || '-' },
                  { key: 'update', label: '更新时间', children: detail.update_ts || '-' },
                  { key: 'author', label: '作者', children: detail.uploader || '-' },
                  { key: 'title-source', label: '标题来源', children: detail.title_source || '-' },
                  { key: 'source-title', label: '根原始标题', children: detail.source_title || '（空）' },
                  {
                    key: 'body-html-source',
                    label: 'BodyHTML来源',
                    children: bodyHTMLSourceLabel(detail),
                  },
                  { key: 'chars', label: '正文字符', children: detail.content_char_count.toLocaleString() },
                  { key: 'root-chars', label: '根节点字符', children: detail.root_content_char_count.toLocaleString() },
                  { key: 'recovered-chars', label: '复原字符', children: detail.recovered_content_char_count.toLocaleString() },
                  { key: 'blocks', label: '内容块', children: detail.block_count },
                  { key: 'image-blocks', label: 'Image组件', children: detail.image_block_count || 0 },
                  {
                    key: 'images',
                    label: '图片可回放/引用',
                    children: `${detail.content_image_count || 0} / ${
                      detail.content_image_reference_count || 0
                    }`,
                  },
                  {
                    key: 'images-unavailable',
                    label: '图片待搬运',
                    children: detail.content_image_unavailable_count || 0,
                  },
                  { key: 'unresolved', label: '未解析引用', children: detail.unresolved_ref_count },
                  { key: 'graph-status', label: '关系回放', children: detail.source_graph_status },
                ]}
              />
              {detail.support_record_ids_json !== '[]' && (
                <Paragraph type="secondary" style={{ marginTop: 12 }}>
                  支持记录：{detail.support_record_ids_json}
                </Paragraph>
              )}
              {detail.body_html_fallback_used && (
                <Paragraph type="warning" style={{ marginTop: 12 }}>
                  当前正文来自 canonical body_html 的安全纯文本投影；语料状态仍为
                  “待复原”，重跑 canonical builder 后才可作为训练正文。
                </Paragraph>
              )}
              <div
                style={{
                  marginTop: 20,
                  paddingTop: 20,
                  borderTop: '1px solid var(--line)',
                  whiteSpace: 'pre-wrap',
                  wordBreak: 'break-word',
                  lineHeight: 1.85,
                  fontSize: 15,
                }}
              >
                {detail.content_text || (
                  detail.content_images?.length > 0 ? (
                    <Paragraph type="secondary">
                      该报告没有可训练文字正文，以下保留可勾稽的原始视觉内容。
                    </Paragraph>
                  ) : (
                    <Empty
                      image={Empty.PRESENTED_IMAGE_SIMPLE}
                      description={
                        detail.content_image_unavailable_count > 0
                          ? `该报告的 ${detail.content_image_unavailable_count} 张相关图片尚未搬运到静态白名单`
                          : '该报告没有可回放正文'
                      }
                    />
                  )
                )}
                {detail.content_image_unavailable_count > 0 && (
                  <Paragraph type="warning" style={{ marginTop: 12 }}>
                    另有 {detail.content_image_unavailable_count.toLocaleString()} 张
                    Report 相关图片已完成关系勾稽，但尚未回传到静态资产白名单；
                    页面不会直连内网地址。
                  </Paragraph>
                )}
                {detail.content_images?.length > 0 && (
                  <div
                    style={{
                      marginTop: 24,
                      paddingTop: 20,
                      borderTop: '1px dashed var(--line)',
                    }}
                  >
                    <Space align="baseline" style={{ marginBottom: 12 }}>
                      <Title level={5} style={{ margin: 0 }}>
                        Report 相关图片
                      </Title>
                      <Text type="secondary">
                        可回放 {detail.content_images.length.toLocaleString()} /
                        引用 {detail.content_image_reference_count.toLocaleString()} 张，
                        点击可放大
                      </Text>
                    </Space>
                    <Image.PreviewGroup>
                      <div
                        style={{
                          display: 'grid',
                          gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))',
                          gap: 16,
                        }}
                      >
                        {detail.content_images.map((image, index) => (
                          <figure
                            key={`${image.src}-${index}`}
                            style={{
                              margin: 0,
                              padding: 10,
                              border: '1px solid var(--line)',
                              borderRadius: 8,
                              background: 'var(--bg-panel)',
                              minWidth: 0,
                            }}
                          >
                            <Image
                              src={image.src}
                              alt={image.alt || `正文图片 ${index + 1}`}
                              title={image.title || undefined}
                              loading="lazy"
                              width="100%"
                              style={{
                                display: 'block',
                                maxHeight: 560,
                                objectFit: 'contain',
                              }}
                            />
                            {(image.title || image.alt) && (
                              <figcaption
                                style={{
                                  marginTop: 8,
                                  color: 'var(--text-secondary)',
                                  fontSize: 12,
                                  lineHeight: 1.5,
                                  wordBreak: 'break-word',
                                }}
                              >
                                {image.title || image.alt}
                              </figcaption>
                            )}
                            <Space size={4} wrap style={{ marginTop: 8 }}>
                              <Tag>{imageSourceLabel(image.source_html)}</Tag>
                              {image.source_chart_id && (
                                <Text type="secondary" code>
                                  {image.source_chart_id}
                                </Text>
                              )}
                            </Space>
                          </figure>
                        ))}
                      </div>
                    </Image.PreviewGroup>
                  </div>
                )}
              </div>
            </Card>
          )}
        </div>
      </div>
    </div>
  );
};

export default DataReports;
