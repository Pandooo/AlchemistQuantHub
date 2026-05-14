import React, { useState } from 'react';
import { Input, Typography, Tag, Empty } from 'antd';
import { SearchOutlined } from '@ant-design/icons';

const { Text } = Typography;

interface OperatorItem {
  name: string;
  category: string;
  description: string;
  formula?: string;
}

const DEMO_OPERATORS: OperatorItem[] = [
  { name: 'safe_divide', category: '基础运算', description: '安全除法, 分母为零时返回 fill_value', formula: 'x / y if y != 0 else fill_value' },
  { name: 'rolling_mean', category: '滚动窗口', description: '滚动均值', formula: 'mean(x[t-window:t])' },
  { name: 'rolling_std', category: '滚动窗口', description: '滚动标准差', formula: 'std(x[t-window:t])' },
  { name: 'zscore', category: '截面运算', description: '截面 Z-score 标准化', formula: '(x - mean(x)) / std(x)' },
  { name: 'rank', category: '截面运算', description: '截面排名百分位', formula: 'rank(x) / count(x)' },
  { name: 'ts_delta', category: '时序运算', description: '时序差分', formula: 'x[t] - x[t-period]' },
  { name: 'ts_pct_change', category: '时序运算', description: '时序变化率', formula: '(x[t] - x[t-period]) / x[t-period]' },
  { name: 'decay_linear', category: '衰减', description: '线性衰减加权均值', formula: 'sum(w_i * x_i) / sum(w_i), w_i = window - i' },
  { name: 'winsorize', category: '截面运算', description: '缩尾处理', formula: 'clip(x, quantile(x, lower), quantile(x, upper))' },
  { name: 'neutralize', category: '截面运算', description: '行业/市值中性化 (回归残差)', formula: 'x - X @ (X.T @ X)^{-1} @ X.T @ x' },
];

const CATEGORY_COLORS: Record<string, string> = {
  '基础运算': 'blue',
  '滚动窗口': 'green',
  '截面运算': 'purple',
  '时序运算': 'orange',
  '衰减': 'cyan',
};

const Operators: React.FC = () => {
  const [search, setSearch] = useState('');

  const filtered = DEMO_OPERATORS.filter((op) => {
    if (!search) return true;
    const q = search.toLowerCase();
    return op.name.toLowerCase().includes(q) || op.description.includes(q) || op.category.includes(q);
  });

  return (
    <div style={{ padding: '16px 24px', overflow: 'auto', flex: 1 }}>
      <Input
        prefix={<SearchOutlined />}
        placeholder="搜索算子 (名称、分类、描述)..."
        value={search}
        onChange={(e) => setSearch(e.target.value)}
        style={{ marginBottom: 16, maxWidth: 400 }}
      />

      {filtered.length === 0 ? (
        <Empty description="无匹配算子" />
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          {filtered.map((op) => (
            <div
              key={op.name}
              style={{
                padding: '12px 16px',
                border: '1px solid var(--line)',
                borderRadius: 8,
                background: 'var(--bg-panel)',
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6 }}>
                <Text strong style={{ fontSize: 14, fontFamily: 'var(--font-mono)' }}>{op.name}</Text>
                <Tag color={CATEGORY_COLORS[op.category] || 'default'} style={{ fontSize: 11 }}>
                  {op.category}
                </Tag>
              </div>
              <Text type="secondary" style={{ fontSize: 13 }}>{op.description}</Text>
              {op.formula && (
                <div
                  style={{
                    marginTop: 8,
                    padding: '6px 10px',
                    background: 'var(--surface-subtle)',
                    borderRadius: 4,
                    fontFamily: 'var(--font-mono)',
                    fontSize: 12,
                    color: 'var(--text)',
                  }}
                >
                  {op.formula}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
};

export default Operators;
