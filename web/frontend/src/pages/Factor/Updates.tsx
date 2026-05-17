import React, { useState } from 'react';
import { Typography, Tag, Table, Tabs, Input, Statistic, Card, Row, Col, Tooltip, Space } from 'antd';
import {
  CheckCircleOutlined, WarningOutlined, SyncOutlined,
  DatabaseOutlined, HddOutlined, CloudServerOutlined,
  SearchOutlined, CloseCircleOutlined,
} from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '../../api/client';

const { Title, Text } = Typography;

/* ── Types ── */

interface DataOverview {
  matrix_count: number;
  raw_source_count: number;
  raw_total_datasets: number;
  cache_factor_count: number;
  cache_styles: Record<string, number>;
  pipeline_sources: string[];
}

interface MatrixItem {
  name: string;
  source: string;
  rows: number;
  cols: number;
  size_mb: number;
  mtime: string;
  time_range: string;
  frequency: string;
  scope: string;
  has_md: boolean;
  update_time: string;
}

interface CacheFactorItem {
  factor_name: string;
  style: string;
  factor_code: string;
  display_name: string;
  origin: string;
  status: 'ok' | 'stale' | 'missing';
  last_update: string;
  last_date: string;
  first_date: string;
  shape: string;
  gap_days: number;
  deps: string[];
  parquet_count: number;
  size_mb: number;
}

interface RawDataset {
  name: string;
  file_count: number;
  size_mb: number;
  mtime: string;
  has_readme: boolean;
  title: string;
}

interface RawSourceItem {
  source: string;
  dataset_count: number;
  has_readme: boolean;
  has_field_index: boolean;
  mtime: string;
  datasets: RawDataset[];
}

/* ── Helpers ── */

const statusTag = (status: string) => {
  if (status === 'ok') return <Tag icon={<CheckCircleOutlined />} color="success">正常</Tag>;
  if (status === 'stale') return <Tag icon={<WarningOutlined />} color="warning">滞后</Tag>;
  return <Tag icon={<CloseCircleOutlined />} color="error">缺失</Tag>;
};

const SOURCE_LABELS: Record<string, string> = {
  gild: '聚源 JYDB', ricequant: '米筐 RQData', ifind: '同花顺 iFinD',
  wind: 'Wind', mysteel: '钢联 Mysteel', gogoal: '朝阳永续',
  manual: '手动导入', internal: '自建计算', mkt: '市场数据', dq_reports: 'DQ 报告',
};

/* ── Sub-components ── */

const OverviewCards: React.FC<{ data?: DataOverview }> = ({ data }) => {
  if (!data) return null;
  return (
    <Row gutter={16} style={{ marginBottom: 16 }}>
      <Col span={6}>
        <Card size="small" styles={{ body: { padding: '12px 16px' } }}>
          <Statistic
            title={<span><DatabaseOutlined /> Matrix</span>}
            value={data.matrix_count}
            suffix="个"
            valueStyle={{ fontSize: 24 }}
          />
        </Card>
      </Col>
      <Col span={6}>
        <Card size="small" styles={{ body: { padding: '12px 16px' } }}>
          <Statistic
            title={<span><HddOutlined /> Raw 数据源</span>}
            value={data.raw_source_count}
            suffix={<Text type="secondary" style={{ fontSize: 12 }}> / {data.raw_total_datasets} 数据集</Text>}
            valueStyle={{ fontSize: 24 }}
          />
        </Card>
      </Col>
      <Col span={6}>
        <Card size="small" styles={{ body: { padding: '12px 16px' } }}>
          <Statistic
            title={<span><SyncOutlined /> Cache 因子</span>}
            value={data.cache_factor_count}
            suffix="个"
            valueStyle={{ fontSize: 24 }}
          />
        </Card>
      </Col>
      <Col span={6}>
        <Card size="small" styles={{ body: { padding: '12px 16px' } }}>
          <Statistic
            title={<span><CloudServerOutlined /> Pipeline</span>}
            value={data.pipeline_sources?.length || 0}
            suffix="个源"
            valueStyle={{ fontSize: 24 }}
          />
        </Card>
      </Col>
    </Row>
  );
};

/* ── Factor Cache Tab ── */

const cacheColumns: ColumnsType<CacheFactorItem> = [
  {
    title: '因子',
    dataIndex: 'factor_name',
    key: 'factor_name',
    width: 200,
    render: (name: string, r) => (
      <div>
        <Text strong style={{ fontFamily: 'var(--font-mono)', fontSize: 12 }}>{name}</Text>
        {r.display_name && <div><Text type="secondary" style={{ fontSize: 11 }}>{r.display_name}</Text></div>}
      </div>
    ),
    sorter: (a, b) => a.factor_name.localeCompare(b.factor_name),
  },
  {
    title: '风格',
    dataIndex: 'style',
    key: 'style',
    width: 80,
    render: (s: string) => <Tag style={{ fontSize: 11, margin: 0 }}>{s}</Tag>,
    filters: [
      { text: 'value', value: 'value' },
      { text: 'momentum', value: 'momentum' },
      { text: 'volatility', value: 'volatility' },
      { text: 'growth', value: 'growth' },
      { text: 'profit', value: 'profit' },
      { text: 'liquidity', value: 'liquidity' },
      { text: 'reversal', value: 'reversal' },
      { text: 'sentiment', value: 'sentiment' },
      { text: 'other', value: 'other' },
    ],
    onFilter: (v, r) => r.style === v,
  },
  {
    title: '状态',
    dataIndex: 'status',
    key: 'status',
    width: 80,
    render: statusTag,
    filters: [
      { text: '正常', value: 'ok' },
      { text: '滞后', value: 'stale' },
      { text: '缺失', value: 'missing' },
    ],
    onFilter: (v, r) => r.status === v,
  },
  {
    title: '数据截止',
    dataIndex: 'last_date',
    key: 'last_date',
    width: 110,
    sorter: (a, b) => a.last_date.localeCompare(b.last_date),
  },
  {
    title: '滞后天',
    dataIndex: 'gap_days',
    key: 'gap_days',
    width: 70,
    render: (d: number) => d < 0 ? '-' : d <= 2 ? <span style={{ color: 'var(--success)' }}>{d}</span> : <span style={{ color: '#d97706' }}>{d}</span>,
    sorter: (a, b) => a.gap_days - b.gap_days,
    defaultSortOrder: 'descend',
  },
  {
    title: '覆盖范围',
    key: 'range',
    width: 200,
    render: (_: unknown, r) => <Text type="secondary" style={{ fontSize: 11 }}>{r.first_date} ~ {r.last_date}</Text>,
  },
  {
    title: '依赖 Matrix',
    dataIndex: 'deps',
    key: 'deps',
    render: (deps: string[]) => (
      <Space size={4} wrap>
        {deps.map((d) => {
          const short = d.length > 30 ? '...' + d.slice(-28) : d;
          return <Tooltip key={d} title={d}><Tag style={{ fontSize: 10, margin: 0, cursor: 'default' }}>{short}</Tag></Tooltip>;
        })}
      </Space>
    ),
  },
  {
    title: '大小',
    dataIndex: 'size_mb',
    key: 'size_mb',
    width: 70,
    render: (v: number) => `${v}M`,
    sorter: (a, b) => a.size_mb - b.size_mb,
  },
];

/* ── Matrix Tab ── */

const matrixColumns: ColumnsType<MatrixItem> = [
  {
    title: 'Matrix',
    dataIndex: 'name',
    key: 'name',
    width: 360,
    render: (name: string) => <Text style={{ fontFamily: 'var(--font-mono)', fontSize: 11 }}>{name}</Text>,
    sorter: (a, b) => a.name.localeCompare(b.name),
  },
  {
    title: '源',
    dataIndex: 'source',
    key: 'source',
    width: 80,
    render: (s: string) => <Tag style={{ fontSize: 10, margin: 0 }}>{s}</Tag>,
    filters: [
      { text: 'gild', value: 'gild' },
      { text: 'ricequant', value: 'ricequant' },
      { text: 'manual', value: 'manual' },
      { text: 'ifind', value: 'ifind' },
    ],
    onFilter: (v, r) => r.source === v,
  },
  {
    title: '行×列',
    key: 'shape',
    width: 120,
    render: (_: unknown, r) => <Text type="secondary" style={{ fontSize: 11 }}>{r.rows.toLocaleString()}×{r.cols.toLocaleString()}</Text>,
  },
  {
    title: '频率',
    dataIndex: 'frequency',
    key: 'frequency',
    width: 60,
    render: (f: string) => f || '-',
  },
  {
    title: '大小',
    dataIndex: 'size_mb',
    key: 'size_mb',
    width: 70,
    render: (v: number) => `${v}M`,
    sorter: (a, b) => a.size_mb - b.size_mb,
  },
  {
    title: '更新',
    dataIndex: 'mtime',
    key: 'mtime',
    width: 100,
    sorter: (a, b) => a.mtime.localeCompare(b.mtime),
  },
  {
    title: '时间范围',
    dataIndex: 'time_range',
    key: 'time_range',
    render: (v: string) => <Text type="secondary" style={{ fontSize: 11 }}>{v || '-'}</Text>,
  },
  {
    title: '.md',
    dataIndex: 'has_md',
    key: 'has_md',
    width: 40,
    render: (v: boolean) => v ? <CheckCircleOutlined style={{ color: 'var(--success)' }} /> : <CloseCircleOutlined style={{ color: 'var(--muted)' }} />,
  },
];

/* ── Raw Sources Tab ── */

const datasetColumns: ColumnsType<RawDataset> = [
  {
    title: '数据集',
    dataIndex: 'name',
    key: 'name',
    render: (name: string, r) => (
      <div>
        <Text style={{ fontFamily: 'var(--font-mono)', fontSize: 11 }}>{name}</Text>
        {r.title && <Text type="secondary" style={{ fontSize: 11, marginLeft: 6 }}>{r.title}</Text>}
      </div>
    ),
  },
  {
    title: '文件',
    dataIndex: 'file_count',
    key: 'file_count',
    width: 60,
    sorter: (a, b) => a.file_count - b.file_count,
  },
  {
    title: '大小',
    dataIndex: 'size_mb',
    key: 'size_mb',
    width: 70,
    render: (v: number) => v > 0 ? `${v}M` : '-',
    sorter: (a, b) => a.size_mb - b.size_mb,
  },
  {
    title: '更新',
    dataIndex: 'mtime',
    key: 'mtime',
    width: 100,
  },
  {
    title: 'README',
    dataIndex: 'has_readme',
    key: 'has_readme',
    width: 60,
    render: (v: boolean) => v
      ? <CheckCircleOutlined style={{ color: 'var(--success)' }} />
      : <CloseCircleOutlined style={{ color: 'var(--muted)' }} />,
    filters: [{ text: '有', value: true }, { text: '无', value: false }],
    onFilter: (v, r) => r.has_readme === v,
  },
];

const rawColumns: ColumnsType<RawSourceItem> = [
  {
    title: '数据源',
    dataIndex: 'source',
    key: 'source',
    render: (s: string) => (
      <div>
        <Text strong>{s}</Text>
        {SOURCE_LABELS[s] && <Text type="secondary" style={{ fontSize: 11, marginLeft: 8 }}>{SOURCE_LABELS[s]}</Text>}
      </div>
    ),
  },
  {
    title: '数据集',
    dataIndex: 'dataset_count',
    key: 'dataset_count',
    width: 80,
    sorter: (a, b) => a.dataset_count - b.dataset_count,
  },
  {
    title: 'README',
    dataIndex: 'has_readme',
    key: 'has_readme',
    width: 60,
    render: (v: boolean) => v
      ? <CheckCircleOutlined style={{ color: 'var(--success)' }} />
      : <CloseCircleOutlined style={{ color: 'var(--muted)' }} />,
  },
  {
    title: 'FIELD_INDEX',
    dataIndex: 'has_field_index',
    key: 'has_field_index',
    width: 80,
    render: (v: boolean) => v
      ? <CheckCircleOutlined style={{ color: 'var(--success)' }} />
      : <CloseCircleOutlined style={{ color: 'var(--muted)' }} />,
  },
  {
    title: '最后更新',
    dataIndex: 'mtime',
    key: 'mtime',
    width: 100,
  },
];

/* ── Main Component ── */

const Updates: React.FC = () => {
  const [search, setSearch] = useState('');
  const [activeTab, setActiveTab] = useState('cache');

  const { data: overview } = useQuery({
    queryKey: ['data-overview'],
    queryFn: () => apiFetch<DataOverview>('/data/overview'),
  });

  const { data: cacheData, isLoading: cacheLoading } = useQuery({
    queryKey: ['data-cache-factors'],
    queryFn: () => apiFetch<{ items: CacheFactorItem[] }>('/data/cache/factors'),
  });

  const { data: matrixData, isLoading: matrixLoading } = useQuery({
    queryKey: ['data-matrices', search],
    queryFn: () => {
      const qs = search ? `?q=${encodeURIComponent(search)}` : '';
      return apiFetch<{ items: MatrixItem[] }>(`/data/matrices${qs}`);
    },
    enabled: activeTab === 'matrix',
  });

  const { data: rawData } = useQuery({
    queryKey: ['data-raw'],
    queryFn: () => apiFetch<{ items: RawSourceItem[] }>('/data/raw'),
    enabled: activeTab === 'raw',
  });

  return (
    <div style={{ padding: '16px 24px', overflow: 'auto', flex: 1 }}>
      <OverviewCards data={overview} />

      <Tabs
        activeKey={activeTab}
        onChange={(k) => { setActiveTab(k); setSearch(''); }}
        items={[
          { key: 'cache', label: `因子 Cache (${overview?.cache_factor_count ?? '...'})` },
          { key: 'matrix', label: `Matrix (${overview?.matrix_count ?? '...'})` },
          { key: 'raw', label: `Raw 数据源 (${overview?.raw_source_count ?? '...'})` },
        ]}
        tabBarExtraContent={
          activeTab === 'matrix' ? (
            <Input
              prefix={<SearchOutlined />}
              placeholder="搜索 matrix..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              size="small"
              style={{ width: 240 }}
              allowClear
            />
          ) : null
        }
      />

      {activeTab === 'cache' && (
        <Table
          columns={cacheColumns}
          dataSource={cacheData?.items || []}
          rowKey="factor_name"
          loading={cacheLoading}
          pagination={{ pageSize: 50, showSizeChanger: false, size: 'small' }}
          size="small"
          scroll={{ x: 1000 }}
          style={{ background: 'var(--bg-panel)', borderRadius: 8 }}
        />
      )}

      {activeTab === 'matrix' && (
        <Table
          columns={matrixColumns}
          dataSource={matrixData?.items || []}
          rowKey="name"
          loading={matrixLoading}
          pagination={{ pageSize: 50, showSizeChanger: false, size: 'small' }}
          size="small"
          scroll={{ x: 900 }}
          style={{ background: 'var(--bg-panel)', borderRadius: 8 }}
        />
      )}

      {activeTab === 'raw' && (
        <Table
          columns={rawColumns}
          dataSource={rawData?.items || []}
          rowKey="source"
          pagination={false}
          size="small"
          style={{ background: 'var(--bg-panel)', borderRadius: 8 }}
          expandable={{
            expandedRowRender: (record) => (
              <Table
                columns={datasetColumns}
                dataSource={record.datasets}
                rowKey="name"
                pagination={record.datasets.length > 20 ? { pageSize: 20, size: 'small', showSizeChanger: false } : false}
                size="small"
                style={{ margin: 0 }}
              />
            ),
            rowExpandable: (record) => record.datasets.length > 0,
          }}
        />
      )}
    </div>
  );
};

export default Updates;
