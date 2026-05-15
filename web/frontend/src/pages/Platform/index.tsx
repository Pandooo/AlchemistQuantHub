import React, { useState } from 'react';
import { Input, Button, Tag, Empty } from 'antd';
import { PlusOutlined, SearchOutlined } from '@ant-design/icons';
import { useNavigate } from 'react-router-dom';
import LeftSidebar from '../../components/layout/LeftSidebar';
import CardGrid from '../../components/cards/CardGrid';
import type { ProductItem, ProductType, SidebarItem } from '../../types';

const TYPE_OPTIONS: { key: ProductType; label: string }[] = [
  { key: 'chart', label: '图表' },
  { key: 'report', label: '报告' },
  { key: 'ppt', label: 'PPT' },
  { key: 'framework', label: '框架' },
];

const SPACE_OPTIONS = [
  { key: 'mine', label: '我的' },
  { key: 'all', label: '全部' },
  { key: 'trash', label: '回收站' },
];

// 演示数据
const DEMO_ITEMS: ProductItem[] = [
  { id: 'p1', type: 'chart', title: '沪深300成分股权重分布', description: '按行业分组的权重饼图', author: '研究员A', date: '2026-05-12' },
  { id: 'p2', type: 'chart', title: '因子暴露雷达图', description: '组合在六大风格因子上的暴露', author: '研究员B', date: '2026-05-10' },
  { id: 'p3', type: 'report', title: '5月市场月报', description: '市场概况及策略表现总结', author: '研究员C', date: '2026-05-08' },
  { id: 'p4', type: 'ppt', title: '投资委员会 Q2 汇报', description: '组合业绩归因及下季展望', author: '研究员A', date: '2026-05-05' },
  { id: 'p5', type: 'framework', title: '风险预算框架', description: '基于风险平价的资产配置框架', author: '研究员D', date: '2026-04-28' },
  { id: 'p6', type: 'chart', title: '行业IC时序图', description: '各行业因子月度IC走势', author: '研究员B', date: '2026-04-25' },
];

const TYPE_ROUTE: Record<string, string> = {
  chart: '/chart',
  framework: '/framework',
  ppt: '/ppt',
  report: '/chart',
};

const PlatformPage: React.FC = () => {
  const navigate = useNavigate();
  const [selectedType, setSelectedType] = useState<ProductType | 'all'>('all');
  const [selectedSpace, setSelectedSpace] = useState('all');
  const [searchText, setSearchText] = useState('');

  const sidebarItems: SidebarItem[] = [
    ...TYPE_OPTIONS.map((t) => ({
      key: t.key,
      label: t.label,
    })),
  ];

  const filteredItems = DEMO_ITEMS.filter((item) => {
    if (selectedType !== 'all' && item.type !== selectedType) return false;
    if (searchText) {
      const q = searchText.toLowerCase();
      return item.title.toLowerCase().includes(q) || item.description?.toLowerCase().includes(q);
    }
    return true;
  });

  return (
    <div style={{ display: 'flex', flex: 1, overflow: 'hidden' }}>
      {/* 左侧栏 */}
      <div
        style={{
          width: 200,
          minWidth: 200,
          background: 'var(--bg-sidebar)',
          borderRight: '1px solid var(--line)',
          padding: '16px 0',
          overflowY: 'auto',
        }}
      >
        <div style={{ padding: '0 16px 12px', fontSize: 12, fontWeight: 600, color: 'var(--muted)' }}>
          内容类型
        </div>
        <div
          style={{
            padding: '4px 12px',
            cursor: 'pointer',
            fontSize: 13,
            color: selectedType === 'all' ? 'var(--accent)' : 'var(--text)',
            background: selectedType === 'all' ? 'var(--accent-soft)' : 'transparent',
          }}
          onClick={() => setSelectedType('all')}
        >
          全部
        </div>
        {TYPE_OPTIONS.map((t) => (
          <div
            key={t.key}
            style={{
              padding: '4px 12px',
              cursor: 'pointer',
              fontSize: 13,
              color: selectedType === t.key ? 'var(--accent)' : 'var(--text)',
              background: selectedType === t.key ? 'var(--accent-soft)' : 'transparent',
            }}
            onClick={() => setSelectedType(t.key)}
          >
            {t.label}
          </div>
        ))}

        <div style={{ padding: '16px 16px 12px', fontSize: 12, fontWeight: 600, color: 'var(--muted)' }}>
          空间
        </div>
        {SPACE_OPTIONS.map((s) => (
          <div
            key={s.key}
            style={{
              padding: '4px 12px',
              cursor: 'pointer',
              fontSize: 13,
              color: selectedSpace === s.key ? 'var(--accent)' : 'var(--text)',
              background: selectedSpace === s.key ? 'var(--accent-soft)' : 'transparent',
            }}
            onClick={() => setSelectedSpace(s.key)}
          >
            {s.label}
          </div>
        ))}
      </div>

      {/* 内容区 */}
      <div style={{ flex: 1, padding: '16px 24px', overflow: 'auto', background: 'var(--bg)' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
          <Input
            prefix={<SearchOutlined />}
            placeholder="搜索内容..."
            value={searchText}
            onChange={(e) => setSearchText(e.target.value)}
            style={{ width: 300 }}
          />
          <Button type="primary" icon={<PlusOutlined />}>
            新建
          </Button>
        </div>

        {filteredItems.length > 0 ? (
          <CardGrid
            items={filteredItems}
            onClick={(item) => {
              const base = TYPE_ROUTE[item.type] || '/chart';
              window.open(`${base}/${item.id}`, '_blank');
            }}
            onEdit={(item) => {
              const base = TYPE_ROUTE[item.type] || '/chart';
              window.open(`${base}/${item.id}/edit`, '_blank');
            }}
          />
        ) : (
          <Empty description="暂无内容" style={{ marginTop: 80 }} />
        )}
      </div>
    </div>
  );
};

export default PlatformPage;
