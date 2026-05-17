import React from 'react';
import { Typography, Tag, Table, Card, Row, Col, Statistic, Empty } from 'antd';
import {
  DatabaseOutlined, HddOutlined, CloudServerOutlined,
  CheckCircleOutlined, CloseCircleOutlined,
} from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '../../api/client';

const { Text } = Typography;

interface CacheItem {
  name: string;
  category: string;
  parquet_count: number;
  size_mb: number;
  has_meta: boolean;
  mtime: string;
}

interface PipelineData {
  registry: {
    schema_version?: string;
    source_catalog?: string;
    strategies?: unknown[];
  };
  cache_items: CacheItem[];
  cache_total: number;
  tags_schema: {
    required?: string[];
    optional?: string[];
  };
}

const cacheColumns: ColumnsType<CacheItem> = [
  {
    title: '策略',
    dataIndex: 'name',
    key: 'name',
    render: (name: string) => <Text style={{ fontFamily: 'var(--font-mono)', fontSize: 12 }}>{name}</Text>,
    sorter: (a, b) => a.name.localeCompare(b.name),
  },
  {
    title: '类别',
    dataIndex: 'category',
    key: 'category',
    width: 100,
    render: (c: string) => <Tag style={{ fontSize: 11, margin: 0 }}>{c}</Tag>,
  },
  {
    title: '文件数',
    dataIndex: 'parquet_count',
    key: 'parquet_count',
    width: 80,
    sorter: (a, b) => a.parquet_count - b.parquet_count,
  },
  {
    title: '大小',
    dataIndex: 'size_mb',
    key: 'size_mb',
    width: 80,
    render: (v: number) => `${v}M`,
    sorter: (a, b) => a.size_mb - b.size_mb,
  },
  {
    title: 'meta.md',
    dataIndex: 'has_meta',
    key: 'has_meta',
    width: 70,
    render: (v: boolean) => v
      ? <CheckCircleOutlined style={{ color: 'var(--success)' }} />
      : <CloseCircleOutlined style={{ color: 'var(--muted)' }} />,
  },
  {
    title: '更新',
    dataIndex: 'mtime',
    key: 'mtime',
    width: 100,
  },
];

const Pipeline: React.FC = () => {
  const { data, isLoading } = useQuery({
    queryKey: ['strategy-pipeline'],
    queryFn: () => apiFetch<PipelineData>('/strategy/pipeline'),
  });

  const registry = data?.registry || {};
  const cacheItems = data?.cache_items || [];
  const tagsSchema = data?.tags_schema || {};
  const registeredCount = (registry.strategies as unknown[] || []).length;

  return (
    <div style={{ padding: '16px 24px', overflow: 'auto', flex: 1 }}>
      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col span={6}>
          <Card size="small" styles={{ body: { padding: '12px 16px' } }}>
            <Statistic
              title={<span><CloudServerOutlined /> Registry</span>}
              value={registeredCount}
              suffix="个策略"
              valueStyle={{ fontSize: 24 }}
            />
          </Card>
        </Col>
        <Col span={6}>
          <Card size="small" styles={{ body: { padding: '12px 16px' } }}>
            <Statistic
              title={<span><HddOutlined /> Cache</span>}
              value={data?.cache_total ?? 0}
              suffix="个策略"
              valueStyle={{ fontSize: 24 }}
            />
          </Card>
        </Col>
        <Col span={6}>
          <Card size="small" styles={{ body: { padding: '12px 16px' } }}>
            <Statistic
              title={<span><DatabaseOutlined /> Schema</span>}
              value={registry.schema_version || '-'}
              valueStyle={{ fontSize: 18, fontFamily: 'var(--font-mono)' }}
            />
          </Card>
        </Col>
        <Col span={6}>
          <Card size="small" styles={{ body: { padding: '12px 16px' } }}>
            <div>
              <Text type="secondary" style={{ fontSize: 12 }}>Tags Schema</Text>
              <div style={{ marginTop: 4, display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                {(tagsSchema.required || []).map((t: string) => (
                  <Tag key={t} color="blue" style={{ fontSize: 10, margin: 0 }}>{t}</Tag>
                ))}
                {(tagsSchema.optional || []).map((t: string) => (
                  <Tag key={t} style={{ fontSize: 10, margin: 0 }}>{t}</Tag>
                ))}
              </div>
            </div>
          </Card>
        </Col>
      </Row>

      <Text strong style={{ fontSize: 14, display: 'block', marginBottom: 12 }}>策略 Cache</Text>

      {cacheItems.length === 0 ? (
        <Empty
          description="暂无策略 Cache — 策略标准化后由 RQAlphaPlusRunner 自动写入"
          style={{ padding: '60px 0' }}
        />
      ) : (
        <Table
          columns={cacheColumns}
          dataSource={cacheItems}
          rowKey="name"
          loading={isLoading}
          pagination={false}
          size="small"
          style={{ background: 'var(--bg-panel)', borderRadius: 8 }}
        />
      )}

      <div style={{ marginTop: 24 }}>
        <Text strong style={{ fontSize: 14, display: 'block', marginBottom: 8 }}>Pipeline Registry</Text>
        <pre style={{
          background: 'var(--bg-panel)', border: '1px solid var(--line)',
          borderRadius: 8, padding: 12, fontSize: 11, lineHeight: 1.5,
          fontFamily: 'var(--font-mono)', whiteSpace: 'pre-wrap',
        }}>
          {JSON.stringify(registry, null, 2)}
        </pre>
      </div>
    </div>
  );
};

export default Pipeline;
