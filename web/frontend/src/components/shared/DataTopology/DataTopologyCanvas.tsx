/**
 * DataTopologyCanvas — 通用三栏 raw/matrix/cache 拓扑画布
 *
 * 调用方负责提供三类数据 (rawItems / matrixItems / cacheItems) 与节点点击的副作用 (onNodeAction).
 * 画布内部托管: 展开/折叠 / 搜索定位 / BFS 过滤 / 选中淡化 / MiniMap / 工具栏.
 *
 * 典型用法:
 *   - 数据·视图 (Data/DAGCanvas): 不传 initialAnchorId, onNodeAction 打开 NodeDrawer/DataPreviewPanel
 *   - 因子研究·数据拓扑 (Factor/FactorDataTopology): initialAnchorId 锚到当前因子的 cache 节点,
 *     defaultFilterMode=true 仅显示 BFS 上下游, onNodeAction 留空 (只做选中淡化, 不弹框)
 */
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
import RawNode from './nodes/RawNode';
import MatrixNode from './nodes/MatrixNode';
import MatrixGroupNode from './nodes/MatrixGroupNode';
import MatrixClassHeaderNode from './nodes/MatrixClassHeaderNode';
import CacheNode from './nodes/CacheNode';
import CacheGroupNode from './nodes/CacheGroupNode';
import { buildGraph, findRelatedNodes } from './buildGraph';
import type { GraphFilter } from './buildGraph';
import type { MatrixItem, CacheFactorItem, RawSourceItem } from './types';
import { MATRIX_CLASS_COLORS } from './types';
import { useThemeStore } from '../../../stores/themeStore';

const { Text } = Typography;

const INITIAL_VIEWPORT = { x: 80, y: 40, zoom: 0.7 };

const NODE_TYPES = {
  raw: RawNode,
  matrix: MatrixNode,
  matrix_group: MatrixGroupNode,
  matrix_class_header: MatrixClassHeaderNode,
  cache: CacheNode,
  cache_group: CacheGroupNode,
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

export interface DataTopologyCanvasProps {
  rawItems: RawSourceItem[];
  matrixItems: MatrixItem[];
  cacheItems: CacheFactorItem[];

  loading?: boolean;

  /**
   * 节点点击后的副作用 (raw_source / matrix_group 自带展开行为, 不触发此回调).
   * data/view 实现为打开 NodeDrawer; factor 研究页可不传, 此时只做选中淡化.
   */
  onNodeAction?: (node: Node) => void;

  /** 顶部搜索 / 过滤 / 重置工具栏 (default true) */
  showToolbar?: boolean;
  /** 左上图例 (default true) */
  showLegend?: boolean;
  /** MiniMap (default true) */
  showMiniMap?: boolean;

  /** 初始选中节点 id — 同时作为过滤锚点 */
  initialAnchorId?: string | null;
  /** 初始是否开启 BFS 过滤 (要求 initialAnchorId 非空) */
  defaultFilterMode?: boolean;
  /** 初始视口 (默认 {x:80,y:40,zoom:0.7}) */
  initialViewport?: { x: number; y: number; zoom: number };

  /**
   * 锁定锚点集合 + 过滤: 非空时强制 filterMode=true, BFS 过滤起点为这些 id 的
   * UNION (每个 id 各自上下游, 求并集); 任何用户交互 (节点选中 / pane 点击 /
   * 过滤按钮 / 重置按钮) 都不能改变锚点集合或 filterMode. 仅保留: raw_source /
   * matrix_group 展开 / 搜索定位高亮 / 拖拽缩放.
   *
   * 适用因子页 "数据拓扑" tab — 范围始终限定在该因子的上下游, 防误操作扩散到全图.
   * standard 因子: 单元素 [cache:<name>]; research 因子: 多元素 (每个 BaseFactor
   * 子类一个虚节点 id).
   */
  lockedAnchorIds?: string[];

  /** 工具栏末尾追加的自定义节点 (例如 data/view 的"智能定位"按钮) */
  toolbarExtra?: React.ReactNode;
}

const InnerCanvas: React.FC<DataTopologyCanvasProps> = ({
  rawItems, matrixItems, cacheItems, loading,
  onNodeAction,
  showToolbar = true, showLegend = true, showMiniMap = true,
  initialAnchorId = null, defaultFilterMode = false,
  initialViewport = INITIAL_VIEWPORT,
  lockedAnchorIds,
  toolbarExtra,
}) => {
  const theme = useThemeStore((s) => s.theme);
  const isDark = theme === 'dark' || theme === 'cyberpunk';
  const { setCenter, setViewport } = useReactFlow();

  const lockedIds = lockedAnchorIds ?? [];
  const isLocked = lockedIds.length > 0;
  // useEffect dep 用稳定 key (排序后逗号拼接) 避免每次 render 新数组引用导致 effect 无限重跑
  const lockedKey = isLocked ? [...lockedIds].sort().join(',') : '';

  const [expandedSources, setExpandedSources] = useState<Set<string>>(new Set());
  const [expandedMatrixGroups, setExpandedMatrixGroups] = useState<Set<string>>(new Set());
  const [expandedCacheGroups, setExpandedCacheGroups] = useState<Set<string>>(new Set());
  // 锁定模式下: selectedNodeId 不再预填 lockedIds[0], 留空表示"基线联合 BFS";
  // 用户点选业务节点后, 它将成为二级 anchor, 在锁定子图基础上进一步缩小
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(
    isLocked ? null : initialAnchorId,
  );
  const [searchQuery, setSearchQuery] = useState('');
  const [matchIdx, setMatchIdx] = useState(0);
  const [filterMode, setFilterMode] = useState(
    isLocked ? true : defaultFilterMode && !!initialAnchorId,
  );

  // 锁定模式: lockedAnchorIds 变化时回到基线 (切换因子)
  useEffect(() => {
    if (!isLocked) return;
    setSelectedNodeId(null);
    setFilterMode(true);
    setSearchQuery('');
    setMatchIdx(0);
    setExpandedSources(new Set());
    setExpandedMatrixGroups(new Set());
    setExpandedCacheGroups(new Set());
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lockedKey]);

  // 非锁定: initialAnchorId 变化时重置 (切换因子, 用户仍可手动改)
  useEffect(() => {
    if (isLocked) return;
    setSelectedNodeId(initialAnchorId);
    setFilterMode(defaultFilterMode && !!initialAnchorId);
    setSearchQuery('');
    setMatchIdx(0);
    setExpandedSources(new Set());
    setExpandedMatrixGroups(new Set());
    setExpandedCacheGroups(new Set());
  }, [initialAnchorId, defaultFilterMode, isLocked]);

  const ready = rawItems && matrixItems && cacheItems;

  // 所有 matrix group 复合键 "class:source" (用于 exhaustive 图全展开)
  const allMatrixGroupKeys = useMemo(() => {
    const keys = new Set<string>();
    matrixItems.forEach((m) => {
      const cls = m.matrix_class || 'raw_direct';
      const src = m.source || '_derived';
      keys.add(`${cls}:${src}`);
    });
    return keys;
  }, [matrixItems]);

  const allCacheGroupKeys = useMemo(() => {
    const keys = new Set<string>();
    cacheItems.forEach((c) => {
      keys.add(c.research_project || '_standalone');
    });
    return keys;
  }, [cacheItems]);

  // exhaustive 全展开图: matrix 全部独立呈现, 用于 BFS / 搜索 — 保证关联完整
  const exhaustiveGraph = useMemo(() => {
    if (!ready) return { nodes: [] as Node[], edges: [] as Edge[] };
    return buildGraph({
      raw: rawItems,
      matrices: matrixItems,
      cache: cacheItems,
      expandedSources,
      expandedMatrixGroups: allMatrixGroupKeys,
      expandedCacheGroups: allCacheGroupKeys,
    }) as { nodes: Node[]; edges: Edge[] };
  }, [ready, rawItems, matrixItems, cacheItems, expandedSources, allMatrixGroupKeys, allCacheGroupKeys]);

  // 视觉图: 按用户当前展开状态生成
  const fullGraph = useMemo(() => {
    if (!ready) return { nodes: [] as Node[], edges: [] as Edge[] };
    return buildGraph({
      raw: rawItems,
      matrices: matrixItems,
      cache: cacheItems,
      expandedSources,
      expandedMatrixGroups,
      expandedCacheGroups,
    }) as { nodes: Node[]; edges: Edge[] };
  }, [ready, rawItems, matrixItems, cacheItems, expandedSources, expandedMatrixGroups, expandedCacheGroups]);

  const matchedIds = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return [] as string[];
    return exhaustiveGraph.nodes
      .filter((n) => n.type !== 'group' && nodeMatchesQuery(n, q))
      .map((n) => n.id);
  }, [searchQuery, exhaustiveGraph.nodes]);

  useEffect(() => { setMatchIdx(0); }, [searchQuery]);

  const searchFocusId = matchedIds[matchIdx] || null;
  // 锁定模式: 基线锚点 = lockedIds (多点 union BFS); 用户点选业务节点后, selectedNodeId
  //   成为二级 anchor, 单点 BFS 在锁定子图基础上进一步缩小. 搜索焦点只做高亮+居中, 不改过滤集.
  // 非锁定: 单点锚点 (优先搜索焦点 > 用户选中).
  const filterAnchorIds: string[] = isLocked
    ? (selectedNodeId ? [selectedNodeId] : lockedIds)
    : (searchFocusId ? [searchFocusId] : (selectedNodeId ? [selectedNodeId] : []));
  const hasFilterAnchor = filterAnchorIds.length > 0;

  // 搜索焦点居中
  useEffect(() => {
    if (!searchFocusId) return;
    let node = fullGraph.nodes.find((n) => n.id === searchFocusId);
    if (!node && searchFocusId.startsWith('matrix:')) {
      const exNode = exhaustiveGraph.nodes.find((n) => n.id === searchFocusId);
      const exData = exNode?.data as { source?: string; matrixClass?: string } | undefined;
      const src = exData?.source;
      const cls = exData?.matrixClass || 'raw_direct';
      if (src) node = fullGraph.nodes.find((n) => n.id === `mgroup:${cls}:${src}`);
    }
    if (!node && searchFocusId.startsWith('cache:')) {
      const exNode = exhaustiveGraph.nodes.find((n) => n.id === searchFocusId);
      const exData = exNode?.data as { cache?: { research_project?: string } } | undefined;
      const proj = exData?.cache?.research_project || '_standalone';
      node = fullGraph.nodes.find((n) => n.id === `cgroup:${proj}`);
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

  const filterSets = useMemo<GraphFilter | null>(() => {
    if (!filterMode || !hasFilterAnchor) return null;
    // 多锚点 union: 每个 anchor 各自 BFS, related 集求并; 锁定模式下也保证每个虚节点
    // (即便它没有边连出) 自身始终在过滤集中, 避免孤岛锚点被过滤掉
    const related = new Set<string>();
    for (const anchorId of filterAnchorIds) {
      related.add(anchorId);
      const bfsAnchor = anchorId.startsWith('mgroup:')
        ? `raw:${anchorId.split(':').slice(2).join(':')}`
        : anchorId;
      const { related: r } = findRelatedNodes(bfsAnchor, exhaustiveGraph.edges);
      r.forEach((id) => related.add(id));
    }
    const rawSources = new Set<string>();
    const rawDatasets = new Set<string>();
    const matrices = new Set<string>();
    const caches = new Set<string>();
    related.forEach((id) => {
      if (id.startsWith('raw_ds:')) {
        const key = id.slice(7);
        rawDatasets.add(key);
        rawSources.add(key.split('/')[0]);
      } else if (id.startsWith('raw:')) rawSources.add(id.slice(4));
      else if (id.startsWith('matrix:')) matrices.add(id.slice(7));
      else if (id.startsWith('cache:')) caches.add(id.slice(6));
      else if (id.startsWith('cgroup:')) {
        const proj = id.slice(7);
        cacheItems.forEach((c) => {
          if ((c.research_project || '_standalone') === proj) caches.add(c.factor_name);
        });
      }
    });
    return { rawSources, rawDatasets, matrices, caches };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filterMode, hasFilterAnchor, filterAnchorIds.join(','), exhaustiveGraph.edges]);

  const compactGraph = useMemo(() => {
    if (!filterSets || !ready) return null;
    return buildGraph({
      raw: rawItems,
      matrices: matrixItems,
      cache: cacheItems,
      expandedSources,
      expandedMatrixGroups,
      expandedCacheGroups,
      filter: filterSets,
    }) as { nodes: Node[]; edges: Edge[] };
  }, [filterSets, ready, rawItems, matrixItems, cacheItems, expandedSources, expandedMatrixGroups, expandedCacheGroups]);

  const { nodes, edges } = (filterMode && compactGraph) ? compactGraph : fullGraph;

  const { displayNodes, displayEdges } = useMemo(() => {
    const matchedSet = new Set(matchedIds);

    // 锁定模式 + 无二级 anchor: 子图为联合 BFS, 没有"单一焦点"语义, 不淡化.
    // 锁定模式 + 二级 anchor (selectedNodeId 非空): 进一步聚焦该节点的相关子集.
    // 非锁定: 选中节点正常高亮+淡化.
    const focusSelectId = (isLocked && !selectedNodeId) ? null : selectedNodeId;

    let edgesActive: Set<string> | null = null;
    if (focusSelectId) {
      const { relatedEdges } = findRelatedNodes(focusSelectId, edges);
      edgesActive = relatedEdges;
    }
    const relatedFromSelect = focusSelectId
      ? findRelatedNodes(focusSelectId, edges).related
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
      return { ...n, style: extraStyle, selected: focusSelectId != null && n.id === focusSelectId };
    });

    const de = edges.map((e) => {
      const isActive = edgesActive ? edgesActive.has(e.id) : false;
      return {
        ...e,
        animated: isActive,
        style: {
          ...(e.style || {}),
          opacity: focusSelectId ? (isActive ? 1 : 0.08) : (e.style?.opacity ?? 0.85),
          strokeWidth: isActive ? 2 : 1,
        },
        markerEnd: { type: MarkerType.ArrowClosed, color: isActive ? '#0d9488' : '#94a3b8' },
      };
    });

    return { displayNodes: dn, displayEdges: de };
  }, [nodes, edges, matchedIds, searchFocusId, selectedNodeId, isLocked]);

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
    if (data.kind === 'matrix_group') {
      const groupData = node.data as { matrixClass?: string; source?: string };
      const key = `${groupData.matrixClass || 'raw_direct'}:${groupData.source || ''}`;
      setExpandedMatrixGroups((prev) => {
        const next = new Set(prev);
        if (next.has(key)) next.delete(key);
        else next.add(key);
        return next;
      });
      return;
    }
    if (data.kind === 'cache_group') {
      const groupData = node.data as { researchProject?: string };
      const key = groupData.researchProject || '_standalone';
      setExpandedCacheGroups((prev) => {
        const next = new Set(prev);
        if (next.has(key)) next.delete(key);
        else next.add(key);
        return next;
      });
      return;
    }
    // 锁定模式: 业务节点点击 -> 成为二级 anchor, 在锁定子图基础上进一步缩小过滤范围
    setSelectedNodeId(node.id);
    onNodeAction?.(node);
  }, [onNodeAction]);

  const handlePaneClick = useCallback(() => {
    // 锁定模式: 空白点击仅清二级 anchor (回到锁定基线), 不破坏 lockedIds
    setSelectedNodeId(null);
  }, []);

  const goPrev = useCallback(() => {
    if (matchedIds.length === 0) return;
    setMatchIdx((i) => (i - 1 + matchedIds.length) % matchedIds.length);
  }, [matchedIds.length]);
  const goNext = useCallback(() => {
    if (matchedIds.length === 0) return;
    setMatchIdx((i) => (i + 1) % matchedIds.length);
  }, [matchedIds.length]);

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
    // 锁定模式: 清二级 anchor (回到 lockedIds 联合 BFS 基线) + 清搜索 + 收起展开 + 复位视口;
    //   filterMode / lockedIds 不动, 永远停留在当前因子/研究的拓扑范围内.
    // 非锁定: 退出过滤 + 清选中 + 清搜索 + 收起展开 + 复位视口.
    setSelectedNodeId(null);
    if (!isLocked) {
      setFilterMode(false);
    }
    setSearchQuery('');
    setMatchIdx(0);
    setExpandedSources(new Set());
    setExpandedMatrixGroups(new Set());
    setExpandedCacheGroups(new Set());
    setViewport(initialViewport, { duration: 400 });
  }, [setViewport, initialViewport, isLocked]);

  if (loading && !ready) {
    return (
      <div style={{ flex: 1, height: '100%', minHeight: 0, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
        <Spin tip="加载数据拓扑..." size="large" />
      </div>
    );
  }

  if (!ready || nodes.length === 0) {
    return <div style={{ flex: 1, height: '100%', minHeight: 0, display: 'flex', alignItems: 'center', justifyContent: 'center' }}><Empty description="暂无数据" /></div>;
  }

  return (
    <div style={{ flex: 1, height: '100%', position: 'relative', minHeight: 0, overflow: 'hidden' }}>
      <ReactFlow
        nodes={displayNodes}
        edges={displayEdges}
        nodeTypes={NODE_TYPES}
        onNodeClick={handleNodeClick}
        onPaneClick={handlePaneClick}
        defaultViewport={initialViewport}
        minZoom={0.15}
        maxZoom={2}
        proOptions={{ hideAttribution: true }}
        nodesDraggable
        nodesConnectable={false}
        elementsSelectable
      >
        <Background gap={16} size={1} color={isDark ? '#1f2937' : '#e5e7eb'} />
        <Controls showInteractive={false} />
        {showMiniMap && (
          <MiniMap
            pannable
            zoomable
            nodeColor={(n) => {
              if (n.type === 'group') return 'transparent';
              const data = n.data as NodeData;
              if (data.kind === 'raw_source' || data.kind === 'raw_dataset') return '#64748b';
              if (data.kind === 'matrix' || data.kind === 'matrix_group') {
                const mc = (data as { matrixClass?: string }).matrixClass;
                return mc ? (MATRIX_CLASS_COLORS as Record<string, string>)[mc] || '#0d9488' : '#0d9488';
              }
              if (data.kind === 'matrix_class_header') return 'transparent';
              if (data.kind === 'cache') return '#10b981';
              if (data.kind === 'cache_group') return '#3b82f6';
              return 'transparent';
            }}
            nodeStrokeColor={(n) => {
              if (n.type === 'group') return 'transparent';
              const data = n.data as NodeData;
              if (data.kind === 'raw_source' || data.kind === 'raw_dataset') return '#475569';
              if (data.kind === 'matrix' || data.kind === 'matrix_group') return '#0f766e';
              if (data.kind === 'matrix_class_header') return 'transparent';
              if (data.kind === 'cache') return '#059669';
              return 'transparent';
            }}
            nodeStrokeWidth={2}
            maskColor={isDark ? 'rgba(0,0,0,0.6)' : 'rgba(255,255,255,0.55)'}
            style={{ background: isDark ? '#0f1722' : '#f8fafc', border: '1px solid var(--line)' }}
          />
        )}
      </ReactFlow>

      {showToolbar && (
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
            isLocked
              ? (selectedNodeId
                ? `二级筛选已开启 (聚焦节点 BFS), 锁定基线: ${lockedIds.length} 个锚点`
                : `当前拓扑已锁定 (${lockedIds.length} 个锚点), 点击节点可进一步筛选`)
              : filterMode ? '退出过滤'
              : hasFilterAnchor ? '仅显示该节点及上下游'
              : '先点击一个节点 / 搜索定位, 再过滤'
          }>
            <Button
              size="small"
              type={(isLocked || filterMode) ? 'primary' : 'default'}
              icon={(isLocked || filterMode) ? <FilterFilled /> : <FilterOutlined />}
              disabled={isLocked || !hasFilterAnchor}
              onClick={() => setFilterMode((v) => !v)}
            >
              {isLocked
                ? (selectedNodeId ? '二级筛选' : '已锁定')
                : filterMode ? '已过滤' : '过滤'}
            </Button>
          </Tooltip>
          <Tooltip title={
            isLocked
              ? '恢复 (清二级筛选 / 搜索 / 展开, 回到当前因子拓扑)'
              : '重置 (清搜索 + 退过滤 + 取消选中)'
          }>
            <Button size="small" icon={<ReloadOutlined />} onClick={resetFilter} />
          </Tooltip>
          {toolbarExtra && (
            <>
              <div style={{ width: 1, height: 18, background: 'var(--line)', margin: '0 4px' }} />
              {toolbarExtra}
            </>
          )}
        </div>
      )}

      {showLegend && (
        <div style={{
          position: 'absolute', left: 12, top: 12, zIndex: 10,
          background: 'var(--bg-panel)', border: '1px solid var(--line)',
          borderRadius: 6, padding: '6px 10px', fontSize: 11, color: 'var(--muted)',
          display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap', pointerEvents: 'none',
          maxWidth: 520,
        }}>
          <span><span style={{ display: 'inline-block', width: 8, height: 8, background: '#64748b', borderRadius: 2, marginRight: 4 }} />Raw</span>
          <span><span style={{ display: 'inline-block', width: 8, height: 8, background: '#0d9488', borderRadius: 2, marginRight: 4 }} />原始直转</span>
          <span><span style={{ display: 'inline-block', width: 8, height: 8, background: '#1f8f86', borderRadius: 2, marginRight: 4 }} />状态还原</span>
          <span><span style={{ display: 'inline-block', width: 8, height: 8, background: '#358a83', borderRadius: 2, marginRight: 4 }} />源内规范化</span>
          <span><span style={{ display: 'inline-block', width: 8, height: 8, background: '#4d8580', borderRadius: 2, marginRight: 4 }} />因子衍生</span>
          <span><span style={{ display: 'inline-block', width: 8, height: 8, background: '#66807d', borderRadius: 2, marginRight: 4 }} />临时 Matrix</span>
          <span><span style={{ display: 'inline-block', width: 8, height: 8, background: '#10b981', borderRadius: 2, marginRight: 4 }} />Cache 因子</span>
        </div>
      )}
    </div>
  );
};

const DataTopologyCanvas: React.FC<DataTopologyCanvasProps> = (props) => (
  <ReactFlowProvider>
    <InnerCanvas {...props} />
  </ReactFlowProvider>
);

export default DataTopologyCanvas;
