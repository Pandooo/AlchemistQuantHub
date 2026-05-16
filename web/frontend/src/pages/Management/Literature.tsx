import React from 'react';
import { Typography, List, Tag, Input, Empty, Select } from 'antd';
import { SearchOutlined } from '@ant-design/icons';

const { Title, Text } = Typography;

const DEMO_LITERATURE = [
  { id: 'l1', title: '101 Formulaic Alphas', pool: 'research', tags: ['因子', '公式化'], date: '2026-03-15' },
  { id: 'l2', title: 'Barra Risk Model Handbook', pool: 'research', tags: ['风险模型', 'Barra'], date: '2026-02-20' },
  { id: 'l3', title: '华泰: 多因子模型体系详解', pool: 'triage', tags: ['因子', '研报'], date: '2026-04-10' },
  { id: 'l4', title: '某低质量研报', pool: 'discard', tags: ['废弃'], date: '2026-01-05' },
];

const POOL_COLORS: Record<string, string> = { triage: 'blue', research: 'green', discard: 'default' };
const POOL_LABELS: Record<string, string> = { triage: '待筛选', research: '研究中', discard: '已废弃' };

const Literature: React.FC = () => (
  <div>
    <Title level={4} style={{ color: 'var(--text)', marginBottom: 24 }}>文献管理</Title>
    <div style={{ display: 'flex', gap: 12, marginBottom: 16 }}>
      <Input prefix={<SearchOutlined />} placeholder="搜索文献..." style={{ maxWidth: 300 }} />
      <Select defaultValue="all" style={{ width: 120 }} options={[
        { value: 'all', label: '全部池' },
        { value: 'triage', label: '待筛选' },
        { value: 'research', label: '研究中' },
        { value: 'discard', label: '已废弃' },
      ]} />
    </div>

    {DEMO_LITERATURE.length > 0 ? (
      <List
        dataSource={DEMO_LITERATURE}
        renderItem={(item) => (
          <List.Item style={{ borderBottom: '1px solid var(--line)', padding: '12px 0' }}>
            <div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <Text strong style={{ fontSize: 14 }}>{item.title}</Text>
                <Tag color={POOL_COLORS[item.pool]}>{POOL_LABELS[item.pool]}</Tag>
              </div>
              <div style={{ marginTop: 4 }}>
                {item.tags.map((t) => <Tag key={t} style={{ fontSize: 11 }}>{t}</Tag>)}
                <Text type="secondary" style={{ fontSize: 12, marginLeft: 8 }}>{item.date}</Text>
              </div>
            </div>
          </List.Item>
        )}
      />
    ) : (
      <Empty description="暂无文献" />
    )}
  </div>
);

export default Literature;
