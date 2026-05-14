import React from 'react';
import { Typography, Card, Row, Col, Tag, Button } from 'antd';
import { CheckCircleOutlined, WarningOutlined, SyncOutlined } from '@ant-design/icons';

const { Title, Text } = Typography;

const HEALTH_CHECKS = [
  { name: '因子池完整性', status: 'ok', detail: '12/12 标准因子通过' },
  { name: '策略池完整性', status: 'warning', detail: '3/5 标准策略通过, 2 缺少 MANIFEST' },
  { name: 'Matrix 时效性', status: 'ok', detail: '所有 matrix 数据在 7 天内更新' },
  { name: 'Cache 一致性', status: 'ok', detail: '无孤儿 cache 条目' },
];

const statusIcon = (s: string) => {
  if (s === 'ok') return <CheckCircleOutlined style={{ color: 'var(--success)' }} />;
  if (s === 'warning') return <WarningOutlined style={{ color: '#d97706' }} />;
  return <SyncOutlined spin />;
};

const Governance: React.FC = () => (
  <div>
    <Title level={4} style={{ color: 'var(--text)', marginBottom: 24 }}>治理工具</Title>

    <Row gutter={[16, 16]}>
      {HEALTH_CHECKS.map((check) => (
        <Col span={12} key={check.name}>
          <Card style={{ background: 'var(--bg-panel)', borderColor: 'var(--line)' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
              {statusIcon(check.status)}
              <Text strong style={{ fontSize: 14 }}>{check.name}</Text>
            </div>
            <Text type="secondary" style={{ fontSize: 12 }}>{check.detail}</Text>
          </Card>
        </Col>
      ))}
    </Row>

    <div style={{ marginTop: 24 }}>
      <Title level={5} style={{ color: 'var(--text)', marginBottom: 12 }}>脚手架工具</Title>
      <div style={{ display: 'flex', gap: 12 }}>
        <Button>重建 Catalog 索引</Button>
        <Button>扫描孤儿 Cache</Button>
        <Button>校验 SPEC 一致性</Button>
      </div>
    </div>
  </div>
);

export default Governance;
