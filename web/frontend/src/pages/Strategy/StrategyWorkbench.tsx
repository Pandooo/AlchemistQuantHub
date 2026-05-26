import React, { useState } from 'react';
import { Input, Tabs, Typography, Tag, Spin, Empty, Tooltip, Button } from 'antd';
import { SearchOutlined, PlusOutlined, CheckCircleOutlined, WarningOutlined, CloseCircleOutlined } from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { apiFetch } from '../../api/client';

const { Text } = Typography;

interface StrategyMeta {
  name: string;
  strategy_code: string;
  category: string;
  horizon: string;
  asset: string;
  turnover: string;
  standard_path?: string;
  version?: string;
}

const CATEGORY_COLORS: Record<string, string> = {
  active: 'blue', rotation: 'orange', timing: 'purple',
  enhancement: 'green', arbitrage: 'cyan', cta: 'red',
};

const StrategyWorkbench: React.FC = () => {
  const [search, setSearch] = useState('');
  const [selectedName, setSelectedName] = useState<string>('');
  const [activeTab, setActiveTab] = useState('spec');
  const navigate = useNavigate();

  const { data: catalogData, isLoading } = useQuery({
    queryKey: ['strategy-catalog'],
    queryFn: () => apiFetch<{ strategies: StrategyMeta[]; total: number }>('/strategy/catalog'),
  });

  const strategies = catalogData?.strategies || [];

  const filtered = strategies.filter((s) => {
    if (!search) return true;
    const q = search.toLowerCase();
    return s.name?.toLowerCase().includes(q)
      || (s.strategy_code || '').toLowerCase().includes(q)
      || (s.category || '').includes(q);
  });

  const byCategory = filtered.reduce<Record<string, StrategyMeta[]>>((acc, s) => {
    const c = s.category || 'other';
    (acc[c] ||= []).push(s);
    return acc;
  }, {});

  if (isLoading) {
    return <div style={{ flex: 1, display: 'flex', justifyContent: 'center', alignItems: 'center' }}><Spin /></div>;
  }

  if (strategies.length === 0) {
    return (
      <div style={{ flex: 1, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 16 }}>
        <Empty description="暂无标准化策略" />
        <Text type="secondary">策略通过 /auto-strategy-replicate:standard 标准化后出现在此处</Text>
        <Button type="link" onClick={() => navigate('/strategy/research')}>查看研究策略 →</Button>
      </div>
    );
  }

  return (
    <div style={{ flex: 1, display: 'flex', overflow: 'hidden' }}>
      <div style={{
        width: 260, minWidth: 260, background: 'var(--bg-sidebar)',
        borderRight: '1px solid var(--line)', display: 'flex', flexDirection: 'column',
      }}>
        <div style={{ padding: '12px 12px 8px', display: 'flex', alignItems: 'center', gap: 8, flexShrink: 0 }}>
          <Input prefix={<SearchOutlined />} placeholder="搜索策略..." value={search}
            onChange={(e) => setSearch(e.target.value)} size="small" style={{ flex: 1 }} />
        </div>
        <div style={{ flex: 1, overflow: 'auto', padding: '0 4px', minHeight: 0 }}>
          {Object.entries(byCategory).map(([cat, items]) => (
            <div key={cat}>
              <div style={{ padding: '8px 8px 4px', fontSize: 11, fontWeight: 600, color: 'var(--muted)', textTransform: 'uppercase' }}>
                {cat} ({items.length})
              </div>
              {items.map((s) => (
                <div key={s.name} onClick={() => setSelectedName(s.name)}
                  style={{
                    padding: '6px 8px', borderRadius: 4, cursor: 'pointer',
                    background: selectedName === s.name ? 'var(--accent-soft)' : 'transparent', marginBottom: 1,
                  }}>
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                    <Text strong style={{ fontSize: 12, fontFamily: 'var(--font-mono)' }} ellipsis>{s.name}</Text>
                    <Tag color={CATEGORY_COLORS[s.category] || 'default'} style={{ fontSize: 10, lineHeight: '16px', padding: '0 4px', margin: 0 }}>{s.category}</Tag>
                  </div>
                  <Text type="secondary" style={{ fontSize: 11 }}>{s.strategy_code} · {s.horizon} · {s.asset}</Text>
                </div>
              ))}
            </div>
          ))}
        </div>
      </div>

      <div style={{ flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden', minHeight: 0 }}>
        {!selectedName ? (
          <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
            <Text type="secondary">从左侧选择一个标准策略查看详情</Text>
          </div>
        ) : (
          <>
            <Tabs activeKey={activeTab} onChange={setActiveTab}
              style={{ padding: '0 16px', marginBottom: 0, flexShrink: 0 }}
              items={[{ key: 'spec', label: 'SPEC' }, { key: 'code', label: '代码' }, { key: 'data', label: '数据' }]} />
            <div style={{ flex: 1, overflow: 'auto', padding: 16, minHeight: 0 }}>
              <Text type="secondary">标准策略详情加载中...</Text>
            </div>
          </>
        )}
      </div>
    </div>
  );
};

export default StrategyWorkbench;
