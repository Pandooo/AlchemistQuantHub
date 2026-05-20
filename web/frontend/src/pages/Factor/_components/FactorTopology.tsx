import React, { useMemo } from 'react';
import { Typography, Tag, Spin } from 'antd';
import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '../../../api/client';
import TopologyChart, { type TopoNode, type TopoEdge } from '../../../components/shared/TopologyChart';

const { Text } = Typography;

interface Props {
  factorCode: string;
  factorName: string;
}

const CATEGORY_COLORS: Record<string, string> = {
  selected: '#2563eb',
  sibling: '#6366f1',
  matrix: '#059669',
};

const FactorTopology: React.FC<Props> = ({ factorCode }) => {
  const { data: detailData, isLoading: detailLoading } = useQuery({
    queryKey: ['factor-detail', factorCode],
    queryFn: () => apiFetch<{ factor_code: string; matrices: { var: string; matrix: string }[] }>(`/factor/detail/${factorCode}`),
  });

  const { data: topoData } = useQuery({
    queryKey: ['factor-topology'],
    queryFn: () => apiFetch<{ factors: { factor_code: string; matrices: string[] }[] }>('/factor/topology'),
  });

  const matrices = useMemo(() => (detailData?.matrices || []).map((m) => m.matrix), [detailData]);
  const allFactors = topoData?.factors || [];

  const { nodes, edges, siblingCount } = useMemo(() => {
    const nodeList: TopoNode[] = [];
    const edgeList: TopoEdge[] = [];

    nodeList.push({ id: factorCode, name: factorCode, category: 'selected', size: 'lg', highlight: true });

    matrices.forEach((m) => {
      const short = m.replace(/^(ricequant|gild)_cn_eq_stock_/, '');
      nodeList.push({ id: m, name: short, category: 'matrix', size: 'md' });
      edgeList.push({ from: m, to: factorCode });
    });

    const siblings = allFactors.filter(
      (f) => f.factor_code !== factorCode && f.matrices.some((m) => matrices.includes(m)),
    );
    siblings.forEach((s) => {
      nodeList.push({ id: s.factor_code, name: s.factor_code, category: 'sibling', size: 'md' });
      s.matrices
        .filter((m) => matrices.includes(m))
        .forEach((m) => edgeList.push({ from: m, to: s.factor_code }));
    });

    return { nodes: nodeList, edges: edgeList, siblingCount: siblings.length };
  }, [factorCode, matrices, allFactors]);

  if (detailLoading) {
    return <div style={{ display: 'flex', justifyContent: 'center', paddingTop: 80 }}><Spin /></div>;
  }

  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column' }}>
      <div style={{ padding: '8px 16px', borderBottom: '1px solid var(--line)', display: 'flex', alignItems: 'center', gap: 12, flexShrink: 0 }}>
        <Text strong style={{ fontSize: 14 }}>因子拓扑: {factorCode}</Text>
        <Tag color="blue">单因子</Tag>
        <Text type="secondary" style={{ fontSize: 12, marginLeft: 'auto' }}>
          {matrices.length} matrix 依赖 · {siblingCount} 关联因子
        </Text>
      </div>
      <div style={{ flex: 1, minHeight: 0 }}>
        <TopologyChart
          nodes={nodes}
          edges={edges}
          categoryColors={CATEGORY_COLORS}
          edgeLength={100}
          repulsion={300}
          gravity={0.08}
          hint="拖拽节点 · 滚轮缩放 · 框选平移 · hover 高亮邻接"
        />
      </div>
    </div>
  );
};

export default FactorTopology;
