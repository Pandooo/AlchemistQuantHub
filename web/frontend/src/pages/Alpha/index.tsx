import React from 'react';
import { Typography, Tag } from 'antd';
import { ExperimentOutlined } from '@ant-design/icons';

const { Title, Text, Paragraph } = Typography;

const AlphaPage: React.FC = () => (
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
    <ExperimentOutlined style={{ fontSize: 48, color: 'var(--muted)' }} />
    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
      <Title level={4} style={{ color: 'var(--text)', margin: 0 }}>Alpha 模型工作台</Title>
      <Tag color="orange">beta</Tag>
    </div>
    <Paragraph type="secondary" style={{ textAlign: 'center', maxWidth: 480 }}>
      因子组合层 (model/) — 将多个因子组合为 asset score，支持参数空间搜索与模型评估。
    </Paragraph>
    <div style={{
      padding: '12px 20px', borderRadius: 8,
      border: '1px dashed var(--line)', background: 'var(--bg-panel)',
      display: 'flex', flexDirection: 'column', gap: 4, alignItems: 'center',
    }}>
      <Text type="secondary" style={{ fontSize: 12 }}>计划功能</Text>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', justifyContent: 'center' }}>
        <Tag>SPEC 规约</Tag>
        <Tag>因子集管理</Tag>
        <Tag>模型训练</Tag>
        <Tag>评估对比</Tag>
        <Tag>标准化入库</Tag>
      </div>
    </div>
  </div>
);

export default AlphaPage;
