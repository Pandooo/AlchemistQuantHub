import React from 'react';
import { Typography, List, Tag, Input, Empty } from 'antd';
import { SearchOutlined } from '@ant-design/icons';

const { Title, Text } = Typography;

const DEMO_EXPERIENCES = [
  { id: 'e1', title: '高频因子在小盘股上失效', tags: ['因子', '小盘'], date: '2026-05-10' },
  { id: 'e2', title: 'IC 时间窗口选择对反转因子影响显著', tags: ['因子', 'IC'], date: '2026-05-05' },
  { id: 'e3', title: '调仓频率与换手率的权衡', tags: ['策略', '交易成本'], date: '2026-04-28' },
  { id: 'e4', title: '复权方式对日频因子值的影响', tags: ['数据', '复权'], date: '2026-04-20' },
];

const ExperiencePool: React.FC = () => (
  <div>
    <Title level={4} style={{ color: 'var(--text)', marginBottom: 24 }}>经验池</Title>
    <Input prefix={<SearchOutlined />} placeholder="搜索经验条目..." style={{ marginBottom: 16, maxWidth: 400 }} />

    {DEMO_EXPERIENCES.length > 0 ? (
      <List
        dataSource={DEMO_EXPERIENCES}
        renderItem={(item) => (
          <List.Item style={{ borderBottom: '1px solid var(--line)', padding: '12px 0' }}>
            <div>
              <Text strong style={{ fontSize: 14 }}>{item.title}</Text>
              <div style={{ marginTop: 4 }}>
                {item.tags.map((t) => <Tag key={t} style={{ fontSize: 11 }}>{t}</Tag>)}
                <Text type="secondary" style={{ fontSize: 12, marginLeft: 8 }}>{item.date}</Text>
              </div>
            </div>
          </List.Item>
        )}
      />
    ) : (
      <Empty description="暂无经验条目" />
    )}
  </div>
);

export default ExperiencePool;
