import React from 'react';
import { Typography, Card, Row, Col, Tag } from 'antd';
import { CheckCircleOutlined, CloseCircleOutlined, SyncOutlined } from '@ant-design/icons';

const { Title, Text } = Typography;

const DEMO_SOURCES = [
  { name: 'ricequant', status: 'ok', matrices: 42, lastSync: '2026-05-14 08:00' },
  { name: 'gogoal', status: 'ok', matrices: 18, lastSync: '2026-05-13 22:00' },
  { name: 'wind', status: 'error', matrices: 0, lastSync: '-' },
];

const statusTag = (status: string) => {
  if (status === 'ok') return <Tag icon={<CheckCircleOutlined />} color="success">正常</Tag>;
  if (status === 'syncing') return <Tag icon={<SyncOutlined spin />} color="processing">同步中</Tag>;
  return <Tag icon={<CloseCircleOutlined />} color="error">异常</Tag>;
};

const DataDashboard: React.FC = () => (
  <div>
    <Title level={4} style={{ color: 'var(--text)', marginBottom: 24 }}>数据管理</Title>

    <Row gutter={16} style={{ marginBottom: 24 }}>
      <Col span={8}>
        <Card style={{ background: 'var(--bg-panel)', borderColor: 'var(--line)' }}>
          <Text type="secondary" style={{ fontSize: 12 }}>Matrix 总数</Text>
          <div style={{ fontSize: 28, fontWeight: 700, color: 'var(--text)' }}>60</div>
        </Card>
      </Col>
      <Col span={8}>
        <Card style={{ background: 'var(--bg-panel)', borderColor: 'var(--line)' }}>
          <Text type="secondary" style={{ fontSize: 12 }}>Raw 数据源</Text>
          <div style={{ fontSize: 28, fontWeight: 700, color: 'var(--text)' }}>3</div>
        </Card>
      </Col>
      <Col span={8}>
        <Card style={{ background: 'var(--bg-panel)', borderColor: 'var(--line)' }}>
          <Text type="secondary" style={{ fontSize: 12 }}>数据质量</Text>
          <div style={{ fontSize: 28, fontWeight: 700, color: 'var(--success)' }}>98%</div>
        </Card>
      </Col>
    </Row>

    <Title level={5} style={{ color: 'var(--text)', marginBottom: 12 }}>数据源状态</Title>
    {DEMO_SOURCES.map((src) => (
      <div
        key={src.name}
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          padding: '12px 16px',
          borderBottom: '1px solid var(--line)',
        }}
      >
        <div>
          <Text strong style={{ fontSize: 14 }}>{src.name}</Text>
          <Text type="secondary" style={{ marginLeft: 12, fontSize: 12 }}>
            {src.matrices} matrices
          </Text>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
          <Text type="secondary" style={{ fontSize: 12 }}>上次同步: {src.lastSync}</Text>
          {statusTag(src.status)}
        </div>
      </div>
    ))}
  </div>
);

export default DataDashboard;
