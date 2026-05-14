import React, { useState } from 'react';
import { Input, Tabs, Button, Typography, Tooltip, Tag, Spin } from 'antd';
import { PlusOutlined, SearchOutlined } from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '../../api/client';
import FactorEditor from './_components/FactorEditor';
import FactorQuickCheck from './_components/FactorQuickCheck';
import FactorTopology from './_components/FactorTopology';
import GlobalTopology from './_components/GlobalTopology';

const { Text } = Typography;

export interface FactorMeta {
  factor_code: string;
  name: string;
  category: string;
  style: string;
  version?: string;
  package_version?: string;
  standard_path?: string;
  origin?: string;
  matrices?: string[];
}

const STYLE_COLORS: Record<string, string> = {
  value: 'blue', momentum: 'orange', volatility: 'red', quality: 'green',
  growth: 'purple', liquidity: 'cyan', profit: 'green', sentiment: 'magenta',
  size: 'geekblue', reversal: 'volcano', other: 'default',
};

const FactorWorkbench: React.FC = () => {
  const [search, setSearch] = useState('');
  const [selectedCode, setSelectedCode] = useState<string>('');
  const [activeTab, setActiveTab] = useState('editor');

  const { data: catalogData, isLoading: catalogLoading } = useQuery({
    queryKey: ['factor-catalog'],
    queryFn: () => apiFetch<{ factors: FactorMeta[] }>('/factor/catalog'),
  });

  const { data: topoData } = useQuery({
    queryKey: ['factor-topology'],
    queryFn: () => apiFetch<{ factors: FactorMeta[] }>('/factor/topology'),
  });

  const factors = catalogData?.factors || [];
  const topoFactors = topoData?.factors || [];
  const selected = factors.find((f) => f.factor_code === selectedCode) || factors[0];

  const filtered = factors.filter((f) => {
    if (!search) return true;
    const q = search.toLowerCase();
    return f.factor_code.toLowerCase().includes(q) || f.name.includes(q) || f.style.includes(q);
  });

  const byStyle = filtered.reduce<Record<string, FactorMeta[]>>((acc, f) => {
    const s = f.style || 'other';
    (acc[s] ||= []).push(f);
    return acc;
  }, {});

  if (catalogLoading) {
    return <div style={{ flex: 1, display: 'flex', justifyContent: 'center', alignItems: 'center' }}><Spin /></div>;
  }

  return (
    <div style={{ flex: 1, display: 'flex', overflow: 'hidden' }}>
      {/* 因子列表 */}
      <div
        style={{
          width: 240,
          minWidth: 240,
          background: 'var(--bg-sidebar)',
          borderRight: '1px solid var(--line)',
          display: 'flex',
          flexDirection: 'column',
        }}
      >
        <div style={{ padding: '12px 12px 8px', display: 'flex', alignItems: 'center', gap: 8, flexShrink: 0 }}>
          <Input
            prefix={<SearchOutlined />}
            placeholder="搜索因子..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            size="small"
            style={{ flex: 1 }}
          />
          <Tooltip title="新建因子">
            <Button type="text" size="small" icon={<PlusOutlined />} />
          </Tooltip>
        </div>

        <div style={{ flex: 1, overflow: 'auto', padding: '0 4px', minHeight: 0 }}>
          {Object.entries(byStyle).map(([style, items]) => (
            <div key={style}>
              <div style={{ padding: '8px 8px 4px', fontSize: 11, fontWeight: 600, color: 'var(--muted)', textTransform: 'uppercase' }}>
                {style} ({items.length})
              </div>
              {items.map((f) => (
                <div
                  key={f.factor_code}
                  onClick={() => setSelectedCode(f.factor_code)}
                  style={{
                    padding: '6px 8px',
                    borderRadius: 4,
                    cursor: 'pointer',
                    background: selected?.factor_code === f.factor_code ? 'var(--accent-soft)' : 'transparent',
                    marginBottom: 1,
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                    <Text strong style={{ fontSize: 12, fontFamily: 'var(--font-mono)' }}>{f.name}</Text>
                    <Tag color={STYLE_COLORS[f.style] || 'default'} style={{ fontSize: 10, lineHeight: '16px', padding: '0 4px', margin: 0 }}>
                      {f.style}
                    </Tag>
                  </div>
                  <Text type="secondary" style={{ fontSize: 11 }}>{f.factor_code} · {f.package_version || 'v1'}</Text>
                </div>
              ))}
            </div>
          ))}
        </div>
      </div>

      {/* 工作区 */}
      <div style={{ flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden', minHeight: 0 }}>
        <Tabs
          activeKey={activeTab}
          onChange={setActiveTab}
          style={{ padding: '0 16px', marginBottom: 0, flexShrink: 0 }}
          items={[
            { key: 'editor', label: '编辑' },
            { key: 'quickcheck', label: '测试' },
            { key: 'topology', label: '拓扑' },
            { key: 'global', label: '全局拓扑' },
          ]}
        />
        <div style={{ flex: 1, overflow: 'hidden', minHeight: 0, position: 'relative' }}>
          {selected && activeTab === 'editor' && (
            <FactorEditor factor={{ code: selected.name, name: selected.factor_code, path: selected.standard_path || '', style: selected.style }} />
          )}
          {selected && activeTab === 'quickcheck' && (
            <FactorQuickCheck factor={{ code: selected.name, name: selected.factor_code, style: selected.style }} />
          )}
          {selected && activeTab === 'topology' && (
            <FactorTopology factorCode={selected.factor_code} factorName={selected.name} />
          )}
          {activeTab === 'global' && (
            <GlobalTopology factors={topoFactors} selectedCode={selected?.factor_code || ''} />
          )}
        </div>
      </div>
    </div>
  );
};

export default FactorWorkbench;
