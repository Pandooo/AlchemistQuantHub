import React, { useMemo, useState } from 'react';
import { Typography, Tag, Select } from 'antd';
import TopologyChart, { type TopoNode, type TopoEdge } from '../../../components/shared/TopologyChart';
import type { FactorMeta } from '../FactorWorkbench';

const { Text } = Typography;

interface Props {
  factors: FactorMeta[];
  selectedCode: string;
}

const STYLE_COLORS: Record<string, string> = {
  value: '#2563eb',
  momentum: '#d97706',
  volatility: '#dc2626',
  quality: '#059669',
  growth: '#7c3aed',
  liquidity: '#0891b2',
  profit: '#10b981',
  sentiment: '#e11d48',
  size: '#3b82f6',
  reversal: '#ea580c',
  other: '#6b7280',
};

const MATRIX_COLOR = '#94a3b8';

function buildGraph(
  factors: FactorMeta[],
  mode: string,
  selectedCode: string,
): { nodes: TopoNode[]; edges: TopoEdge[]; categoryColors: Record<string, string> } {
  const nodes: TopoNode[] = [];
  const edges: TopoEdge[] = [];
  const categoryColors: Record<string, string> = { ...STYLE_COLORS };

  factors.forEach((f) => {
    const style = f.style || 'other';
    nodes.push({
      id: f.factor_code,
      name: f.name || f.factor_code,
      category: style,
      size: f.factor_code === selectedCode ? 'lg' : 'md',
      highlight: f.factor_code === selectedCode,
    });
  });

  if (mode === 'dependency') {
    categoryColors.matrix = MATRIX_COLOR;
    const allMats = new Set<string>();
    for (const f of factors) (f.matrices || []).forEach((m) => allMats.add(m));
    allMats.forEach((m) => {
      const short = m.replace(/^(ricequant|gild)_cn_eq_stock_/, '');
      nodes.push({ id: m, name: short, category: 'matrix', size: 'sm' });
    });
    for (const f of factors) {
      for (const m of f.matrices || []) {
        edges.push({ from: m, to: f.factor_code });
      }
    }
  } else {
    for (let i = 0; i < factors.length; i++) {
      for (let j = i + 1; j < factors.length; j++) {
        const mi = factors[i].matrices || [];
        const mj = factors[j].matrices || [];
        const shared = mi.filter((m) => mj.includes(m)).length;
        if (shared > 0) {
          edges.push({ from: factors[i].factor_code, to: factors[j].factor_code, weight: shared });
        }
      }
    }
  }

  return { nodes, edges, categoryColors };
}

const GlobalTopology: React.FC<Props> = ({ factors, selectedCode }) => {
  const [mode, setMode] = useState<string>('correlation');

  const { nodes, edges, categoryColors } = useMemo(
    () => buildGraph(factors, mode, selectedCode),
    [factors, mode, selectedCode],
  );

  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column' }}>
      <div style={{ padding: '8px 16px', borderBottom: '1px solid var(--line)', display: 'flex', alignItems: 'center', gap: 12, flexShrink: 0 }}>
        <Text strong style={{ fontSize: 14 }}>全局因子拓扑</Text>
        <Tag color="purple">全局</Tag>
        <Select
          value={mode}
          onChange={setMode}
          size="small"
          style={{ width: 120 }}
          options={[
            { value: 'correlation', label: '关联视图' },
            { value: 'dependency', label: '依赖视图' },
          ]}
        />
        <Text type="secondary" style={{ fontSize: 12, marginLeft: 'auto' }}>
          {factors.length} 因子 · {mode === 'correlation' ? '连线=共享 matrix' : '因子←matrix 依赖'}
        </Text>
      </div>
      <div style={{ flex: 1, minHeight: 0 }}>
        <TopologyChart
          nodes={nodes}
          edges={edges}
          categoryColors={categoryColors}
          edgeLength={mode === 'dependency' ? 40 : 70}
          repulsion={mode === 'dependency' ? 100 : 250}
          gravity={mode === 'dependency' ? 0.15 : 0.1}
          hint="拖拽节点 · 滚轮缩放 · hover 高亮邻接 · 点击 legend 隐藏类别"
        />
      </div>
    </div>
  );
};

export default GlobalTopology;
