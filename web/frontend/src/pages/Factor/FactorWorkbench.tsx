import React, { useState } from 'react';
import { Input, Tabs, Button, Typography, Tooltip, Tag } from 'antd';
import { PlusOutlined, SearchOutlined } from '@ant-design/icons';
import FactorEditor from './_components/FactorEditor';
import FactorQuickCheck from './_components/FactorQuickCheck';
import FactorTopology from './_components/FactorTopology';
import GlobalTopology from './_components/GlobalTopology';

const { Text } = Typography;

interface FactorMeta {
  path: string;
  name: string;
  code: string;
  category: string;
  style: string;
  version: string;
  status: 'research' | 'standard';
}

const DEMO_FACTORS: FactorMeta[] = [
  { path: 'factor/standard/value/ep_ttm/v1', name: 'EP_TTM', code: 'ep_ttm', category: 'value', style: 'VALUE', version: 'v1', status: 'standard' },
  { path: 'factor/standard/value/bp_lf/v1', name: 'BP_LF', code: 'bp_lf', category: 'value', style: 'VALUE', version: 'v1', status: 'standard' },
  { path: 'factor/standard/momentum/revs_20d/v1', name: 'REVS_20D', code: 'revs_20d', category: 'momentum', style: 'MOMENTUM', version: 'v1', status: 'standard' },
  { path: 'factor/standard/volatility/vol_20d/v1', name: 'VOL_20D', code: 'vol_20d', category: 'volatility', style: 'VOLATILITY', version: 'v1', status: 'standard' },
  { path: 'factor/standard/quality/roe_ttm/v1', name: 'ROE_TTM', code: 'roe_ttm', category: 'quality', style: 'QUALITY', version: 'v1', status: 'standard' },
  { path: 'factor/standard/growth/np_ttm_yoy/v1', name: 'NP_TTM_YOY', code: 'np_ttm_yoy', category: 'growth', style: 'GROWTH', version: 'v1', status: 'standard' },
  { path: 'factor/research/panyue/alpha_101', name: 'Alpha_101', code: 'alpha_101', category: 'momentum', style: 'MOMENTUM', version: 'r1', status: 'research' },
  { path: 'factor/research/panyue/hf_reversal', name: 'HF_Reversal', code: 'hf_reversal', category: 'reversal', style: 'MOMENTUM', version: 'r2', status: 'research' },
];

const STYLE_COLORS: Record<string, string> = {
  VALUE: 'blue', MOMENTUM: 'orange', VOLATILITY: 'red', QUALITY: 'green',
  GROWTH: 'purple', LIQUIDITY: 'cyan',
};

const FactorWorkbench: React.FC = () => {
  const [search, setSearch] = useState('');
  const [selectedFactor, setSelectedFactor] = useState<FactorMeta>(DEMO_FACTORS[0]);
  const [activeTab, setActiveTab] = useState('editor');

  const filtered = DEMO_FACTORS.filter((f) => {
    if (!search) return true;
    const q = search.toLowerCase();
    return f.name.toLowerCase().includes(q) || f.code.includes(q) || f.style.toLowerCase().includes(q);
  });

  const standardFactors = filtered.filter((f) => f.status === 'standard');
  const researchFactors = filtered.filter((f) => f.status === 'research');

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
        <div style={{ padding: '12px 12px 8px', display: 'flex', alignItems: 'center', gap: 8 }}>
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

        <div style={{ flex: 1, overflow: 'auto', padding: '0 4px' }}>
          {/* Standard */}
          <div style={{ padding: '8px 8px 4px', fontSize: 11, fontWeight: 600, color: 'var(--muted)', textTransform: 'uppercase' }}>
            Standard ({standardFactors.length})
          </div>
          {standardFactors.map((f) => (
            <div
              key={f.path}
              onClick={() => setSelectedFactor(f)}
              style={{
                padding: '6px 8px',
                borderRadius: 4,
                cursor: 'pointer',
                background: selectedFactor.path === f.path ? 'var(--accent-soft)' : 'transparent',
                marginBottom: 1,
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                <Text strong style={{ fontSize: 12, fontFamily: 'var(--font-mono)' }}>{f.code}</Text>
                <Tag color={STYLE_COLORS[f.style]} style={{ fontSize: 10, lineHeight: '16px', padding: '0 4px', margin: 0 }}>
                  {f.style}
                </Tag>
              </div>
              <Text type="secondary" style={{ fontSize: 11 }}>{f.name} · {f.version}</Text>
            </div>
          ))}

          {/* Research */}
          <div style={{ padding: '12px 8px 4px', fontSize: 11, fontWeight: 600, color: 'var(--muted)', textTransform: 'uppercase' }}>
            Research ({researchFactors.length})
          </div>
          {researchFactors.map((f) => (
            <div
              key={f.path}
              onClick={() => setSelectedFactor(f)}
              style={{
                padding: '6px 8px',
                borderRadius: 4,
                cursor: 'pointer',
                background: selectedFactor.path === f.path ? 'var(--accent-soft)' : 'transparent',
                marginBottom: 1,
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                <Text strong style={{ fontSize: 12, fontFamily: 'var(--font-mono)' }}>{f.code}</Text>
                <Tag color="default" style={{ fontSize: 10, lineHeight: '16px', padding: '0 4px', margin: 0 }}>
                  {f.version}
                </Tag>
              </div>
              <Text type="secondary" style={{ fontSize: 11 }}>{f.name}</Text>
            </div>
          ))}
        </div>
      </div>

      {/* 工作区 */}
      <div style={{ flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
        <Tabs
          activeKey={activeTab}
          onChange={setActiveTab}
          style={{ padding: '0 16px', marginBottom: 0 }}
          items={[
            { key: 'editor', label: '编辑' },
            { key: 'quickcheck', label: '测试' },
            { key: 'topology', label: '拓扑' },
            { key: 'global', label: '全局拓扑' },
          ]}
        />
        <div style={{ flex: 1, overflow: 'hidden', minHeight: 0, position: 'relative' }}>
          {activeTab === 'editor' && <FactorEditor factor={selectedFactor} />}
          {activeTab === 'quickcheck' && <FactorQuickCheck factor={selectedFactor} />}
          {activeTab === 'topology' && <FactorTopology factor={selectedFactor} />}
          {activeTab === 'global' && <GlobalTopology factors={DEMO_FACTORS} selectedFactor={selectedFactor} />}
        </div>
      </div>
    </div>
  );
};

export default FactorWorkbench;
