import React, { useState } from 'react';
import { Input, Typography, Tag, Table, Tooltip } from 'antd';
import { SearchOutlined } from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '../../api/client';
import type { ColumnsType } from 'antd/es/table';

const { Text } = Typography;

interface OperatorItem {
  name: string;
  category: string;
  description: string;
  formula: string;
}

const CAT_COLORS: Record<string, string> = {
  '截面': 'purple', '时序': 'orange', '滚动': 'green', '基础': 'blue',
};

const columns: ColumnsType<OperatorItem> = [
  {
    title: '算子',
    dataIndex: 'name',
    key: 'name',
    width: 180,
    render: (name: string) => <Text strong style={{ fontFamily: 'var(--font-mono)', fontSize: 13 }}>{name}</Text>,
  },
  {
    title: '分类',
    dataIndex: 'category',
    key: 'category',
    width: 80,
    render: (cat: string) => <Tag color={CAT_COLORS[cat] || 'default'} style={{ fontSize: 11, margin: 0 }}>{cat}</Tag>,
    filters: [
      { text: '截面', value: '截面' },
      { text: '时序', value: '时序' },
      { text: '滚动', value: '滚动' },
      { text: '基础', value: '基础' },
    ],
    onFilter: (value, record) => record.category === value,
  },
  {
    title: '描述',
    dataIndex: 'description',
    key: 'description',
    render: (desc: string) => <Text type="secondary" style={{ fontSize: 12 }}>{desc}</Text>,
  },
  {
    title: '公式',
    dataIndex: 'formula',
    key: 'formula',
    width: 360,
    render: (f: string) => f ? (
      <Tooltip title={f}>
        <code style={{
          fontSize: 11,
          fontFamily: 'var(--font-mono)',
          background: 'var(--surface-subtle)',
          padding: '2px 6px',
          borderRadius: 3,
          maxWidth: 340,
          display: 'inline-block',
          overflow: 'hidden',
          textOverflow: 'ellipsis',
          whiteSpace: 'nowrap',
        }}>{f}</code>
      </Tooltip>
    ) : '-',
  },
];

const Operators: React.FC = () => {
  const [search, setSearch] = useState('');

  const { data, isLoading } = useQuery({
    queryKey: ['operators'],
    queryFn: () => apiFetch<{ operators: OperatorItem[] }>('/factor/operators'),
  });

  const ops = data?.operators || [];
  const filtered = ops.filter((op) => {
    if (!search) return true;
    const q = search.toLowerCase();
    return op.name.toLowerCase().includes(q) || op.description.includes(q) || op.category.includes(q);
  });

  return (
    <div style={{ padding: '16px 24px', overflow: 'auto', flex: 1 }}>
      <Input
        prefix={<SearchOutlined />}
        placeholder="搜索算子..."
        value={search}
        onChange={(e) => setSearch(e.target.value)}
        style={{ marginBottom: 12, maxWidth: 300 }}
        size="small"
      />
      <Table
        columns={columns}
        dataSource={filtered.map((op) => ({ ...op, key: op.name }))}
        loading={isLoading}
        pagination={false}
        size="small"
        style={{ background: 'var(--bg-panel)', borderRadius: 8 }}
      />
    </div>
  );
};

export default Operators;
