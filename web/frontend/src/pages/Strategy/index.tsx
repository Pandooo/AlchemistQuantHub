import React from 'react';
import { Typography } from 'antd';
import { FundOutlined } from '@ant-design/icons';

const { Title, Text } = Typography;

const StrategyPage: React.FC = () => (
  <div
    style={{
      flex: 1,
      display: 'flex',
      flexDirection: 'column',
      alignItems: 'center',
      justifyContent: 'center',
      background: 'var(--bg)',
      gap: 16,
    }}
  >
    <FundOutlined style={{ fontSize: 48, color: 'var(--muted)' }} />
    <Title level={4} style={{ color: 'var(--text)', margin: 0 }}>策略工作台</Title>
    <Text type="secondary">策略研究、构建、回测、标准化 — Phase 2 实现</Text>
  </div>
);

export default StrategyPage;
