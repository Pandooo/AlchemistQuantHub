import React, { useState, useRef, useEffect } from 'react';
import { Input, Typography, Tag, Empty, Spin, Select } from 'antd';
import { SearchOutlined } from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '../../api/client';
import katex from 'katex';
import 'katex/dist/katex.min.css';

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

const FormulaBlock: React.FC<{ latex: string }> = ({ latex }) => {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!ref.current || !latex) return;
    try {
      katex.render(latex, ref.current, {
        throwOnError: false,
        displayMode: true,
        trust: true,
      });
    } catch {
      if (ref.current) ref.current.textContent = latex;
    }
  }, [latex]);

  if (!latex) return null;
  return (
    <div
      ref={ref}
      style={{
        marginTop: 8,
        padding: '8px 12px',
        background: 'var(--surface-subtle)',
        borderRadius: 6,
        overflowX: 'auto',
      }}
    />
  );
};

const Operators: React.FC = () => {
  const [search, setSearch] = useState('');
  const [catFilter, setCatFilter] = useState<string>('all');

  const { data, isLoading } = useQuery({
    queryKey: ['operators'],
    queryFn: () => apiFetch<{ operators: OperatorItem[] }>('/factor/operators'),
  });

  const ops = data?.operators || [];
  const categories = [...new Set(ops.map((o) => o.category))];

  const filtered = ops.filter((op) => {
    if (catFilter !== 'all' && op.category !== catFilter) return false;
    if (!search) return true;
    const q = search.toLowerCase();
    return op.name.toLowerCase().includes(q) || op.description.includes(q);
  });

  return (
    <div style={{ padding: '16px 24px', overflow: 'auto', flex: 1 }}>
      <div style={{ display: 'flex', gap: 12, marginBottom: 16, alignItems: 'center' }}>
        <Input
          prefix={<SearchOutlined />}
          placeholder="搜索算子..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          style={{ maxWidth: 260 }}
          size="small"
        />
        <Select
          value={catFilter}
          onChange={setCatFilter}
          size="small"
          style={{ width: 100 }}
          options={[
            { value: 'all', label: '全部' },
            ...categories.map((c) => ({ value: c, label: c })),
          ]}
        />
        <Text type="secondary" style={{ fontSize: 12 }}>{filtered.length} 个算子</Text>
      </div>

      {isLoading ? (
        <div style={{ display: 'flex', justifyContent: 'center', paddingTop: 60 }}><Spin /></div>
      ) : filtered.length === 0 ? (
        <Empty description="无匹配算子" />
      ) : (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(340px, 1fr))', gap: 12 }}>
          {filtered.map((op) => (
            <div
              key={op.name}
              style={{
                padding: '14px 16px',
                border: '1px solid var(--line)',
                borderRadius: 8,
                background: 'var(--bg-panel)',
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4 }}>
                <Text strong style={{ fontSize: 14, fontFamily: 'var(--font-mono)' }}>{op.name}</Text>
                <Tag color={CAT_COLORS[op.category] || 'default'} style={{ fontSize: 11, margin: 0 }}>
                  {op.category}
                </Tag>
              </div>
              <Text type="secondary" style={{ fontSize: 13 }}>{op.description}</Text>
              <FormulaBlock latex={op.formula} />
            </div>
          ))}
        </div>
      )}
    </div>
  );
};

export default Operators;
