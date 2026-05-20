import React, { useCallback, useMemo, useState } from 'react';
import {
  ReactFlow, ReactFlowProvider, Background, Controls, MiniMap,
  type Node, type Edge, type NodeMouseHandler, MarkerType,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { Spin, Empty, Typography } from 'antd';
import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '../../../api/client';
import RawNode from './nodes/RawNode';
import MatrixNode from './nodes/MatrixNode';
import CacheNode from './nodes/CacheNode';
import NodeDrawer from './NodeDrawer';
import { buildGraph, findRelatedNodes } from './buildGraph';
import { useThemeStore } from '../../../stores/themeStore';
import type { MatrixItem, CacheFactorItem, RawSourceItem } from './types';

const { Text } = Typography;

const NODE_TYPES = {
  raw: RawNode,
  matrix: MatrixNode,
  cache: CacheNode,
};

const InnerCanvas: React.FC = () => {
  const theme = useThemeStore((s) => s.theme);
  const isDark = theme === 'dark' || theme === 'cyberpunk';
  const [expandedSources, setExpandedSources] = useState<Set<string>>(new Set());
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [drawerNode, setDrawerNode] = useState<Node | null>(null);

  const { data: rawData, isLoading: rawLoading } = useQuery({
    queryKey: ['data-raw'],
    queryFn: () => apiFetch<{ items: RawSourceItem[] }>('/data/raw'),
  });
  const { data: matrixData, isLoading: matrixLoading } = useQuery({
    queryKey: ['data-matrices-all'],
    queryFn: () => apiFetch<{ items: MatrixItem[] }>('/data/matrices'),
  });
  const { data: cacheData, isLoading: cacheLoading } = useQuery({
    queryKey: ['data-cache-factors'],
    queryFn: () => apiFetch<{ items: CacheFactorItem[] }>('/data/cache/factors'),
  });

  const loading = rawLoading || matrixLoading || cacheLoading;
  const ready = rawData && matrixData && cacheData;

  const { nodes, edges } = useMemo(() => {
    if (!ready) return { nodes: [] as Node[], edges: [] as Edge[] };
    return buildGraph({
      raw: rawData.items,
      matrices: matrixData.items,
      cache: cacheData.items,
      expandedSources,
    }) as { nodes: Node[]; edges: Edge[] };
  }, [ready, rawData, matrixData, cacheData, expandedSources]);

  // 选中高亮: 上下游路径加亮, 其他淡化
  const { displayNodes, displayEdges } = useMemo(() => {
    if (!selectedNodeId) {
      return {
        displayNodes: nodes,
        displayEdges: edges.map((e) => ({
          ...e,
          markerEnd: { type: MarkerType.ArrowClosed, color: '#94a3b8' },
        })),
      };
    }
    const { related, relatedEdges } = findRelatedNodes(selectedNodeId, edges);
    return {
      displayNodes: nodes.map((n) => ({
        ...n,
        style: { ...(n.style || {}), opacity: related.has(n.id) ? 1 : 0.15 },
        selected: n.id === selectedNodeId,
      })),
      displayEdges: edges.map((e) => ({
        ...e,
        animated: relatedEdges.has(e.id),
        style: {
          ...(e.style || {}),
          opacity: relatedEdges.has(e.id) ? 1 : 0.08,
          strokeWidth: relatedEdges.has(e.id) ? 2 : 1,
        },
        markerEnd: { type: MarkerType.ArrowClosed, color: relatedEdges.has(e.id) ? '#2563eb' : '#94a3b8' },
      })),
    };
  }, [nodes, edges, selectedNodeId]);

  const handleNodeClick: NodeMouseHandler = useCallback((_, node) => {
    const data = node.data as { kind?: string; source?: string };
    if (data.kind === 'raw_source' && data.source) {
      setExpandedSources((prev) => {
        const next = new Set(prev);
        if (next.has(data.source!)) next.delete(data.source!);
        else next.add(data.source!);
        return next;
      });
      return;
    }
    setSelectedNodeId(node.id);
    setDrawerNode(node);
  }, []);

  const handlePaneClick = useCallback(() => {
    setSelectedNodeId(null);
    setDrawerNode(null);
  }, []);

  if (loading && !ready) {
    return (
      <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
        <Spin tip="加载数据拓扑..." size="large" />
      </div>
    );
  }

  if (!ready || nodes.length === 0) {
    return <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center' }}><Empty description="暂无数据" /></div>;
  }

  return (
    <div style={{ flex: 1, position: 'relative', minHeight: 0 }}>
      <ReactFlow
        nodes={displayNodes}
        edges={displayEdges}
        nodeTypes={NODE_TYPES}
        onNodeClick={handleNodeClick}
        onPaneClick={handlePaneClick}
        defaultViewport={{ x: 80, y: 40, zoom: 0.7 }}
        minZoom={0.15}
        maxZoom={2}
        defaultEdgeOptions={{ type: 'smoothstep' }}
        proOptions={{ hideAttribution: true }}
        nodesDraggable
        nodesConnectable={false}
        elementsSelectable
      >
        <Background gap={16} size={1} color={isDark ? '#1f2937' : '#e5e7eb'} />
        <Controls showInteractive={false} />
        <MiniMap
          pannable
          zoomable
          nodeColor={(n) => {
            const data = n.data as { kind?: string; style?: string };
            if (data.kind === 'raw_source' || data.kind === 'raw_dataset') return '#64748b';
            if (data.kind === 'matrix') return '#2563eb';
            return '#10b981';
          }}
          maskColor={isDark ? 'rgba(0,0,0,0.6)' : 'rgba(255,255,255,0.6)'}
          style={{ background: isDark ? '#0f1722' : '#f8fafc', border: '1px solid var(--line)' }}
        />
      </ReactFlow>
      <div style={{
        position: 'absolute', left: 12, top: 12, zIndex: 10,
        background: 'var(--bg-panel)', border: '1px solid var(--line)',
        borderRadius: 6, padding: '6px 10px', fontSize: 11, color: 'var(--muted)',
        display: 'flex', alignItems: 'center', gap: 12, pointerEvents: 'none',
      }}>
        <span><span style={{ display: 'inline-block', width: 8, height: 8, background: '#64748b', borderRadius: 2, marginRight: 4 }} />Raw</span>
        <span><span style={{ display: 'inline-block', width: 8, height: 8, background: '#2563eb', borderRadius: 2, marginRight: 4 }} />Matrix</span>
        <span><span style={{ display: 'inline-block', width: 8, height: 8, background: '#10b981', borderRadius: 2, marginRight: 4 }} />Cache 因子</span>
        <Text type="secondary" style={{ fontSize: 10, marginLeft: 8 }}>
          点击 raw 节点展开数据集 · 点击其他节点查看详情 · 拖拽空白处平移 · 滚轮缩放
        </Text>
      </div>
      <NodeDrawer
        node={drawerNode}
        onClose={() => { setDrawerNode(null); setSelectedNodeId(null); }}
      />
    </div>
  );
};

const DAGCanvas: React.FC = () => (
  <ReactFlowProvider>
    <InnerCanvas />
  </ReactFlowProvider>
);

export default DAGCanvas;
