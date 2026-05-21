import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  ReactFlow, ReactFlowProvider, Background, Controls, MiniMap, useReactFlow,
  type Node, type Edge, type NodeMouseHandler, MarkerType,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { Spin, Empty, Typography, Input, Button, Tooltip } from 'antd';
import {
  SearchOutlined, LeftOutlined, RightOutlined,
  FilterOutlined, FilterFilled, ReloadOutlined, CloseOutlined,
} from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '../../../api/client';
import RawNode from './nodes/RawNode';
import MatrixNode from './nodes/MatrixNode';
import MatrixGroupNode from './nodes/MatrixGroupNode';
import CacheNode from './nodes/CacheNode';
import NodeDrawer from './NodeDrawer';
import DataPreviewPanel from './DataPreviewPanel';
import { buildGraph, findRelatedNodes } from './buildGraph';
import { useThemeStore } from '../../../stores/themeStore';
import type { MatrixItem, CacheFactorItem, RawSourceItem } from './types';
import type { GraphFilter } from './buildGraph';

const INITIAL_VIEWPORT = { x: 80, y: 40, zoom: 0.7 };

const { Text } = Typography;

const NODE_TYPES = {
  raw: RawNode,
  matrix: MatrixNode,
  matrix_group: MatrixGroupNode,
  cache: CacheNode,
};

interface NodeData {
  kind?: string;
  label?: string;
  source?: string;
  style?: string;
  display_name?: string;
  sublabel?: string;
}

function nodeMatchesQuery(node: Node, q: string): boolean {
  const d = node.data as NodeData;
  if (!d || !d.kind) return false;
  const fields = [d.label, d.source, d.style, d.display_name, d.sublabel];
  return fields.some((s) => s && String(s).toLowerCase().includes(q));
}

const InnerCanvas: React.FC = () => {
  const theme = useThemeStore((s) => s.theme);
  const isDark = theme === 'dark' || theme === 'cyberpunk';
  const { setCenter, setViewport } = useReactFlow();

  const [expandedSources, setExpandedSources] = useState<Set<string>>(new Set());
  const [expandedMatrixGroups, setExpandedMatrixGroups] = useState<Set<string>>(new Set());
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [drawerNode, setDrawerNode] = useState<Node | null>(null);
  const [previewNode, setPreviewNode] = useState<Node | null>(null);

  // 搜索 / 过滤状态
  const [searchQuery, setSearchQuery] = useState('');
  const [matchIdx, setMatchIdx] = useState(0);
  const [filterMode, setFilterMode] = useState(false);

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

  // 所有 source 名 (用于 exhaustive 图全展开)
  const allSourceNames = useMemo(() => {
    if (!rawData) return new Set<string>();
    return new Set(rawData.items.map((s) => s.source));
  }, [rawData]);

  // exhaustive 全展开图: matrix 全部独立呈现 (无 mgroup), 用于 BFS / 搜索 — 保证关联完整
  const exhaustiveGraph = useMemo(() => {
    if (!ready) return { nodes: [] as Node[], edges: [] as Edge[] };
    return buildGraph({
      raw: rawData.items,
      matrices: matrixData.items,
      cache: cacheData.items,
      expandedSources,
      expandedMatrixGroups: allSourceNames,
    }) as { nodes: Node[]; edges: Edge[] };
  }, [ready, rawData, matrixData, cacheData, expandedSources, allSourceNames]);

  // 视觉图: 按用户当前展开状态生成 (含 mgroup placeholder)
  const fullGraph = useMemo(() => {
    if (!ready) return { nodes: [] as Node[], edges: [] as Edge[] };
    return buildGraph({
      raw: rawData.items,
      matrices: matrixData.items,
      cache: cacheData.items,
      expandedSources,
      expandedMatrixGroups,
    }) as { nodes: Node[]; edges: Edge[] };
  }, [ready, rawData, matrixData, cacheData, expandedSources, expandedMatrixGroups]);

  // 搜索匹配 (基于 exhaustive 全展开图, 能命中被聚合的 matrix)
  const matchedIds = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return [] as string[];
    return exhaustiveGraph.nodes
      .filter((n) => n.type !== 'group' && nodeMatchesQuery(n, q))
      .map((n) => n.id);
  }, [searchQuery, exhaustiveGraph.nodes]);

  // 当匹配集变化, 重置 idx
  useEffect(() => {
    setMatchIdx(0);
  }, [searchQuery]);

  // 搜索焦点 (仅 setCenter + 搜索黄圈用) vs 过滤锚点 (= 搜索焦点 OR 用户点选)
  const searchFocusId = matchedIds[matchIdx] || null;
  const filterAnchorId = searchFocusId || selectedNodeId;

  // 搜索焦点居中 (节点若被 mgroup 聚合, fallback 定位到对应 mgroup)
  useEffect(() => {
    if (!searchFocusId) return;
    let node = fullGraph.nodes.find((n) => n.id === searchFocusId);
    if (!node && searchFocusId.startsWith('matrix:')) {
      // 该 matrix 被聚合, 找它对应的 mgroup placeholder
      const mname = searchFocusId.slice(7);
      const exNode = exhaustiveGraph.nodes.find((n) => n.id === searchFocusId);
      const src = (exNode?.data as { source?: string } | undefined)?.source;
      if (src) {
        node = fullGraph.nodes.find((n) => n.id === `mgroup:${src}`);
      }
      // 防 unused warning
      void mname;
    }
    if (!node) return;
    let absX = node.position.x;
    let absY = node.position.y;
    const parentId = (node as Node & { parentId?: string }).parentId;
    if (parentId) {
      const p = fullGraph.nodes.find((n) => n.id === parentId);
      if (p) { absX += p.position.x; absY += p.position.y; }
    }
    setCenter(absX + 110, absY + 30, { zoom: 1, duration: 400 });
  }, [searchFocusId, fullGraph.nodes, exhaustiveGraph.nodes, setCenter]);

  // 过滤: 锚点的 BFS 上下游集 (基于 exhaustive 边, 不丢失被聚合的 matrix)
  const filterSets = useMemo<GraphFilter | null>(() => {
    if (!filterMode || !filterAnchorId) return null;
    // anchor 若是 mgroup: 在 exhaustive 中不存在, 用 raw:<src> 作 BFS 起点等价覆盖该 source 全部 layer-0 下游
    const bfsAnchor = filterAnchorId.startsWith('mgroup:')
      ? `raw:${filterAnchorId.slice(7)}`
      : filterAnchorId;
    const { related } = findRelatedNodes(bfsAnchor, exhaustiveGraph.edges);
    const rawSources = new Set<string>();
    const rawDatasets = new Set<string>();
    const matrices = new Set<string>();
    const caches = new Set<string>();
    related.forEach((id) => {
      if (id.startsWith('raw_ds:')) {
        const key = id.slice(7);  // "source/dataset"
        rawDatasets.add(key);
        rawSources.add(key.split('/')[0]);
      } else if (id.startsWith('raw:')) {
        rawSources.add(id.slice(4));
      } else if (id.startsWith('matrix:')) {
        matrices.add(id.slice(7));
      } else if (id.startsWith('cache:')) {
        caches.add(id.slice(6));
      }
    });
    return { rawSources, rawDatasets, matrices, caches };
  }, [filterMode, filterAnchorId, exhaustiveGraph.edges]);

  // 过滤后紧凑重排图 (filterSets 存在时生成)
  const compactGraph = useMemo(() => {
    if (!filterSets || !ready) return null;
    return buildGraph({
      raw: rawData.items,
      matrices: matrixData.items,
      cache: cacheData.items,
      expandedSources,
      expandedMatrixGroups,
      filter: filterSets,
    }) as { nodes: Node[]; edges: Edge[] };
  }, [filterSets, ready, rawData, matrixData, cacheData, expandedSources, expandedMatrixGroups]);

  // 实际渲染用: 过滤模式 → 紧凑图; 否则 → 全图
  const { nodes, edges } = (filterMode && compactGraph) ? compactGraph : fullGraph;

  // 应用搜索高亮 + 选中淡化 (过滤可见性已通过 compactGraph 实现节点重排)
  const { displayNodes, displayEdges } = useMemo(() => {
    const matchedSet = new Set(matchedIds);

    let edgesActive: Set<string> | null = null;
    if (selectedNodeId) {
      const { relatedEdges } = findRelatedNodes(selectedNodeId, edges);
      edgesActive = relatedEdges;
    }
    const relatedFromSelect = selectedNodeId
      ? findRelatedNodes(selectedNodeId, edges).related
      : null;

    const dn = nodes.map((n) => {
      const isMatch = matchedSet.has(n.id);
      const isFocus = n.id === searchFocusId;
      const dimmedBySelect = relatedFromSelect ? !relatedFromSelect.has(n.id) : false;
      const extraStyle: React.CSSProperties = {
        ...(n.style || {}),
        opacity: dimmedBySelect ? 0.15 : 1,
      };
      if (isFocus) {
        extraStyle.outline = '3px solid #f59e0b';
        extraStyle.outlineOffset = '2px';
        extraStyle.borderRadius = '4px';
      } else if (isMatch) {
        extraStyle.outline = '2px solid #fbbf24';
        extraStyle.outlineOffset = '1px';
        extraStyle.borderRadius = '4px';
      }
      return { ...n, style: extraStyle, selected: n.id === selectedNodeId };
    });

    const de = edges.map((e) => {
      const isActive = edgesActive ? edgesActive.has(e.id) : false;
      return {
        ...e,
        animated: isActive,
        style: {
          ...(e.style || {}),
          opacity: selectedNodeId ? (isActive ? 1 : 0.08) : (e.style?.opacity ?? 0.85),
          strokeWidth: isActive ? 2 : 1,
        },
        markerEnd: { type: MarkerType.ArrowClosed, color: isActive ? '#0d9488' : '#94a3b8' },
      };
    });

    return { displayNodes: dn, displayEdges: de };
  }, [nodes, edges, matchedIds, searchFocusId, selectedNodeId]);

  const handleNodeClick: NodeMouseHandler = useCallback((_, node) => {
    const data = node.data as NodeData;
    if (data.kind === 'raw_source' && data.source) {
      setExpandedSources((prev) => {
        const next = new Set(prev);
        if (next.has(data.source!)) next.delete(data.source!);
        else next.add(data.source!);
        return next;
      });
      return;
    }
    if (data.kind === 'matrix_group' && data.source) {
      setExpandedMatrixGroups((prev) => {
        const next = new Set(prev);
        if (next.has(data.source!)) next.delete(data.source!);
        else next.add(data.source!);
        return next;
      });
      return;
    }
    setSelectedNodeId(node.id);
    setDrawerNode(node);
    // 不再自动开预览; 预览改由 NodeDrawer 操作区按钮显式触发
  }, []);

  const handlePaneClick = useCallback(() => {
    setSelectedNodeId(null);
    setDrawerNode(null);
    // 预览面板保留, 由其自身关闭按钮关闭
  }, []);

  const goPrev = useCallback(() => {
    if (matchedIds.length === 0) return;
    setMatchIdx((i) => (i - 1 + matchedIds.length) % matchedIds.length);
  }, [matchedIds.length]);
  const goNext = useCallback(() => {
    if (matchedIds.length === 0) return;
    setMatchIdx((i) => (i + 1) % matchedIds.length);
  }, [matchedIds.length]);

  // 键盘 ← / → 切换 (仅当搜索框非聚焦时, 即焦点在 canvas)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement;
      if (target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA')) return;
      if (matchedIds.length === 0) return;
      if (e.key === 'ArrowLeft') { e.preventDefault(); goPrev(); }
      else if (e.key === 'ArrowRight') { e.preventDefault(); goNext(); }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [matchedIds.length, goPrev, goNext]);

  const resetFilter = useCallback(() => {
    setFilterMode(false);
    setSelectedNodeId(null);
    setDrawerNode(null);
    setPreviewNode(null);
    setSearchQuery('');
    setMatchIdx(0);
    setExpandedSources(new Set());
    setExpandedMatrixGroups(new Set());
    setViewport(INITIAL_VIEWPORT, { duration: 400 });
  }, [setViewport]);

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
    <div style={{ flex: 1, display: 'flex', flexDirection: 'column', minHeight: 0, position: 'relative' }}>
      <div style={{ flex: 1, position: 'relative', minHeight: 0 }}>
      <ReactFlow
        nodes={displayNodes}
        edges={displayEdges}
        nodeTypes={NODE_TYPES}
        onNodeClick={handleNodeClick}
        onPaneClick={handlePaneClick}
        defaultViewport={INITIAL_VIEWPORT}
        minZoom={0.15}
        maxZoom={2}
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
          // bg / group 类容器节点 (横向三列背景 + rawgroup 虚线框) 体积巨大,
          // 不过滤会盖住所有业务节点导致缩略图变成一片纯色 / 空白
          nodeColor={(n) => {
            if (n.type === 'group') return 'transparent';
            const data = n.data as NodeData;
            if (data.kind === 'raw_source' || data.kind === 'raw_dataset') return '#64748b';
            if (data.kind === 'matrix') return '#0d9488';
            if (data.kind === 'matrix_group') return '#0d9488';
            if (data.kind === 'cache') return '#10b981';
            return 'transparent';
          }}
          nodeStrokeColor={(n) => {
            if (n.type === 'group') return 'transparent';
            const data = n.data as NodeData;
            if (data.kind === 'raw_source' || data.kind === 'raw_dataset') return '#475569';
            if (data.kind === 'matrix' || data.kind === 'matrix_group') return '#0f766e';
            if (data.kind === 'cache') return '#059669';
            return 'transparent';
          }}
          nodeStrokeWidth={2}
          maskColor={isDark ? 'rgba(0,0,0,0.6)' : 'rgba(255,255,255,0.55)'}
          style={{ background: isDark ? '#0f1722' : '#f8fafc', border: '1px solid var(--line)' }}
        />
      </ReactFlow>

      {/* 顶部搜索 + 过滤工具栏 */}
      <div style={{
        position: 'absolute', left: '50%', top: 12, transform: 'translateX(-50%)', zIndex: 20,
        display: 'flex', alignItems: 'center', gap: 6,
        background: 'var(--bg-panel)', border: '1px solid var(--line)',
        borderRadius: 6, padding: '6px 8px',
        boxShadow: '0 2px 8px rgba(0,0,0,0.08)',
      }}>
        <Input
          prefix={<SearchOutlined style={{ color: 'var(--muted)' }} />}
          suffix={searchQuery ? <CloseOutlined style={{ cursor: 'pointer', color: 'var(--muted)' }} onClick={() => setSearchQuery('')} /> : null}
          placeholder="搜索节点 (名称 / source / style)"
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          size="small"
          style={{ width: 260 }}
          allowClear={false}
        />
        <Text type="secondary" style={{ fontSize: 11, minWidth: 56, textAlign: 'center' }}>
          {matchedIds.length === 0 ? '—' : `${matchIdx + 1} / ${matchedIds.length}`}
        </Text>
        <Tooltip title="上一个 (←)">
          <Button size="small" icon={<LeftOutlined />} disabled={matchedIds.length === 0} onClick={goPrev} />
        </Tooltip>
        <Tooltip title="下一个 (→)">
          <Button size="small" icon={<RightOutlined />} disabled={matchedIds.length === 0} onClick={goNext} />
        </Tooltip>
        <div style={{ width: 1, height: 18, background: 'var(--line)', margin: '0 4px' }} />
        <Tooltip title={
          filterMode ? '退出过滤' :
          filterAnchorId ? '仅显示该节点及上下游' :
          '先点击一个节点 / 搜索定位, 再过滤'
        }>
          <Button
            size="small"
            type={filterMode ? 'primary' : 'default'}
            icon={filterMode ? <FilterFilled /> : <FilterOutlined />}
            disabled={!filterAnchorId}
            onClick={() => setFilterMode((v) => !v)}
          >
            {filterMode ? '已过滤' : '过滤'}
          </Button>
        </Tooltip>
        <Tooltip title="重置 (清搜索 + 退过滤 + 取消选中)">
          <Button size="small" icon={<ReloadOutlined />} onClick={resetFilter} />
        </Tooltip>
      </div>

      {/* 图例 */}
      <div style={{
        position: 'absolute', left: 12, top: 12, zIndex: 10,
        background: 'var(--bg-panel)', border: '1px solid var(--line)',
        borderRadius: 6, padding: '6px 10px', fontSize: 11, color: 'var(--muted)',
        display: 'flex', alignItems: 'center', gap: 12, pointerEvents: 'none',
      }}>
        <span><span style={{ display: 'inline-block', width: 8, height: 8, background: '#64748b', borderRadius: 2, marginRight: 4 }} />Raw</span>
        <span><span style={{ display: 'inline-block', width: 8, height: 8, background: '#0d9488', borderRadius: 2, marginRight: 4 }} />Matrix</span>
        <span><span style={{ display: 'inline-block', width: 8, height: 8, background: '#10b981', borderRadius: 2, marginRight: 4 }} />Cache 因子</span>
      </div>

      <NodeDrawer
        node={drawerNode}
        onClose={() => { setDrawerNode(null); setSelectedNodeId(null); }}
        onOpenPreview={(n) => setPreviewNode(n)}
        previewActive={!!previewNode && previewNode.id === drawerNode?.id}
      />
      </div>

      <DataPreviewPanel
        node={previewNode}
        onClose={() => setPreviewNode(null)}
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
