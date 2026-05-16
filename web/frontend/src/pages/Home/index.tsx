import React, { useState, useRef } from 'react';
import { Input, Tag } from 'antd';
import { SearchOutlined } from '@ant-design/icons';
import { useSearchParams } from 'react-router-dom';
import CardGrid from '../../components/cards/CardGrid';
import { useCardGrid } from '../../hooks/useCardGrid';
import type { ProductItem, ProductType } from '../../types';

const TYPE_FILTERS: { label: string; value: ProductType | 'all' }[] = [
  { label: '全部', value: 'all' },
  { label: '图表', value: 'chart' },
  { label: '因子', value: 'factor' },
  { label: '策略', value: 'strategy' },
  { label: 'PPT', value: 'ppt' },
  { label: '报告', value: 'report' },
  { label: '框架', value: 'framework' },
];

// 演示数据
const DEMO_ITEMS: ProductItem[] = [
  {
    id: '1', type: 'chart', title: '行业轮动分析图',
    description: '基于动量因子的行业轮动信号可视化', author: '研究员A', date: '2026-05-10',
  },
  {
    id: '2', type: 'factor', title: 'EP_TTM 估值因子',
    description: '滚动12个月市盈率倒数', author: '研究员B', date: '2026-05-08',
    factorSeries: {
      icDates: ['2024-01', '2024-04', '2024-07', '2024-10', '2025-01', '2025-04', '2025-07', '2025-10'],
      icValues: [0.02, 0.05, 0.03, 0.08, 0.06, 0.11, 0.09, 0.14],
      navDates: ['2024-01', '2024-04', '2024-07', '2024-10', '2025-01', '2025-04', '2025-07', '2025-10'],
      navValues: [1.0, 1.02, 1.05, 1.03, 1.08, 1.12, 1.10, 1.15],
    },
  },
  {
    id: '3', type: 'strategy', title: '多因子增强策略 v2',
    description: '基于Barra风格因子的组合优化', author: '研究员A', date: '2026-05-05',
    strategySeries: {
      navDates: ['2024-01', '2024-04', '2024-07', '2024-10', '2025-01', '2025-04', '2025-07', '2025-10'],
      navValues: [1.0, 1.03, 1.08, 1.05, 1.12, 1.18, 1.15, 1.22],
      ddDates: ['2024-01', '2024-04', '2024-07', '2024-10', '2025-01', '2025-04', '2025-07', '2025-10'],
      ddValues: [0, 0.01, 0, 0.03, 0.01, 0, 0.03, 0.01],
    },
  },
  {
    id: '4', type: 'ppt', title: '2025Q1 策略回顾',
    description: '季度策略表现总结与下季展望', author: '研究员C', date: '2026-04-28',
  },
  {
    id: '5', type: 'report', title: '市场微观结构研究报告',
    description: '高频订单流数据分析', author: '研究员B', date: '2026-04-20',
  },
  {
    id: '6', type: 'framework', title: '多因子选股框架',
    description: '从因子挖掘到组合构建的完整框架', author: '研究员A', date: '2026-04-15',
  },
  {
    id: '7', type: 'factor', title: 'REVS_20D 反转因子',
    description: '20日收益率反转', author: '研究员D', date: '2026-04-10',
    factorSeries: {
      icDates: ['2024-01', '2024-04', '2024-07', '2024-10', '2025-01', '2025-04'],
      icValues: [0.01, -0.01, 0.03, 0.02, 0.05, 0.04],
      navDates: ['2024-01', '2024-04', '2024-07', '2024-10', '2025-01', '2025-04'],
      navValues: [1.0, 0.99, 1.01, 1.03, 1.06, 1.05],
    },
  },
  {
    id: '8', type: 'chart', title: '因子IC热力图',
    description: '全因子库月度IC矩阵', author: '研究员C', date: '2026-04-05',
  },
];

const HomePage: React.FC = () => {
  const [searchParams, setSearchParams] = useSearchParams();
  const query = searchParams.get('q') || '';
  const typeFilter = (searchParams.get('type') || 'all') as ProductType | 'all';
  const [inputValue, setInputValue] = useState(query);
  const containerRef = useRef<HTMLDivElement>(null);
  const { pageSize } = useCardGrid(containerRef);

  const hasSearched = query.length > 0 || typeFilter !== 'all';

  const filteredItems = DEMO_ITEMS.filter((item) => {
    if (typeFilter !== 'all' && item.type !== typeFilter) return false;
    if (query) {
      const q = query.toLowerCase();
      return (
        item.title.toLowerCase().includes(q) ||
        item.description?.toLowerCase().includes(q) ||
        item.author?.toLowerCase().includes(q)
      );
    }
    return true;
  }).slice(0, pageSize);

  const handleSearch = () => {
    const params: Record<string, string> = {};
    if (inputValue.trim()) params.q = inputValue.trim();
    if (typeFilter !== 'all') params.type = typeFilter;
    setSearchParams(params);
  };

  const handleTypeChange = (value: ProductType | 'all') => {
    const params: Record<string, string> = {};
    if (query) params.q = query;
    if (value !== 'all') params.type = value;
    setSearchParams(params);
  };

  return (
    <div
      style={{
        flex: 1,
        display: 'flex',
        flexDirection: 'column',
        alignItems: hasSearched ? 'stretch' : 'center',
        justifyContent: hasSearched ? 'flex-start' : 'center',
        padding: hasSearched ? '24px 32px' : '0 32px',
        overflow: 'auto',
        background: 'var(--bg)',
        transition: 'all 0.3s',
      }}
    >
      {/* 搜索区 */}
      <div
        style={{
          width: '100%',
          maxWidth: hasSearched ? '100%' : 600,
          marginBottom: hasSearched ? 16 : 0,
          transition: 'max-width 0.3s',
        }}
      >
        {!hasSearched && (
          <div style={{ textAlign: 'center', marginBottom: 32 }}>
            <h1
              style={{
                fontSize: 28,
                fontWeight: 700,
                color: 'var(--text)',
                marginBottom: 8,
              }}
            >
              炼金术师量化枢纽
            </h1>
            <p style={{ fontSize: 14, color: 'var(--muted)' }}>
              搜索平台内容、因子和策略
            </p>
          </div>
        )}

        <Input.Search
          size="large"
          placeholder="搜索标题、描述、作者..."
          value={inputValue}
          onChange={(e) => setInputValue(e.target.value)}
          onSearch={handleSearch}
          enterButton={<SearchOutlined />}
          style={{ marginBottom: 12 }}
        />

        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          {TYPE_FILTERS.map((f) => (
            <Tag.CheckableTag
              key={f.value}
              checked={typeFilter === f.value}
              onChange={() => handleTypeChange(f.value)}
              style={{ fontSize: 13, padding: '2px 12px' }}
            >
              {f.label}
            </Tag.CheckableTag>
          ))}
        </div>
      </div>

      {/* 搜索结果 */}
      {hasSearched && (
        <div ref={containerRef} style={{ flex: 1 }}>
          <CardGrid items={filteredItems} />
        </div>
      )}
    </div>
  );
};

export default HomePage;
