import type { Node, Edge } from '@xyflow/react';
import type { MatrixItem, CacheFactorItem, RawSourceItem, RawDataset } from './types';

export interface RawNodeData extends Record<string, unknown> {
  kind: 'raw_source' | 'raw_dataset';
  source: string;
  datasetName?: string;
  label: string;
  sublabel?: string;
  mtime?: string;
  raw?: RawSourceItem;
  rawDataset?: RawDataset;
  expanded?: boolean;
  datasetCount?: number;
}

export interface MatrixNodeData extends Record<string, unknown> {
  kind: 'matrix';
  label: string;
  source: string;
  frequency: string;
  size_mb: number;
  mtime: string;
  matrix: MatrixItem;
}

export interface CacheNodeData extends Record<string, unknown> {
  kind: 'cache';
  label: string;
  style: string;
  status: 'ok' | 'stale' | 'missing';
  last_date: string;
  display_name?: string;
  cache: CacheFactorItem;
  is_research?: boolean;
}

export interface MatrixGroupNodeData extends Record<string, unknown> {
  kind: 'matrix_group';
  label: string;       // source 名
  source: string;
  count: number;
  expanded: boolean;
}

export type GraphNode =
  | Node<RawNodeData>
  | Node<MatrixNodeData>
  | Node<CacheNodeData>
  | Node<MatrixGroupNodeData>;

export interface GraphFilter {
  rawSources: Set<string>;    // 保留的 raw source 名
  rawDatasets: Set<string>;   // 保留的 "source/dataset" 复合键
  matrices: Set<string>;      // 保留的 matrix name
  caches: Set<string>;        // 保留的 cache factor_name
}

export interface BuildGraphInput {
  raw: RawSourceItem[];
  matrices: MatrixItem[];
  cache: CacheFactorItem[];
  expandedSources: Set<string>;
  expandedMatrixGroups: Set<string>;   // 哪些 source 的 layer-0 matrix 已展开
  filter?: GraphFilter | null;  // null/undefined → 完整图; 否则只输出 filter 中的节点
}

// 布局常量 — 三栏轨道式
const RAW_X = 0;
const MATRIX_GAP = 120;        // raw → matrix 列间距 (1.5x)
const CACHE_GAP = 120;         // matrix → cache 列间距 (1.5x)
const MATRIX_LAYER_GAP = 60;   // matrix 内部 sub-column 间距 (不同层级)
const NODE_W = 220;
const Y_GAP_TIGHT = 8;
const Y_GAP_GROUP = 36;
const RAW_GROUP_H = 64;
const RAW_DATASET_H = 44;
const MATRIX_H = 64;
const CACHE_H = 56;

// 列背景 padding
const BG_PAD_X = 24;
const BG_PAD_Y = 24;

// 列背景配色 (浅色高透明)
const BG_COLORS = {
  raw: 'rgba(100, 116, 139, 0.06)',     // slate
  matrix: 'rgba(13, 148, 136, 0.06)',   // teal
  cache: 'rgba(16, 185, 129, 0.06)',    // emerald
};

// group 框内部 padding
const GROUP_PAD_X = 10;
const GROUP_PAD_TOP = 10;
const GROUP_PAD_BOTTOM = 10;
const GROUP_W_COLLAPSED = NODE_W + GROUP_PAD_X * 2;
const DATASET_X_OFFSET = NODE_W + 16;  // dataset 列相对 source 节点的 x 偏移

/** 从 raw_path (".data/raw/gild/cn_eq_index_quote/") 抽 source */
function parseRawSource(rawPath: string): string | null {
  if (!rawPath) return null;
  const m = rawPath.match(/\.data\/raw\/([^/]+)\//);
  return m ? m[1] : null;
}

/** 从 raw_path 抽数据集名 */
function parseRawDataset(rawPath: string): string | null {
  if (!rawPath) return null;
  const m = rawPath.match(/\.data\/raw\/[^/]+\/([^/]+)/);
  return m ? m[1] : null;
}

/** 从 matrix/cache 名提取 source 前缀 (gild_cn_eq_xxx → gild) */
function parseSourcePrefix(name: string, validSources: Set<string>): string | null {
  for (const src of validSources) {
    if (name.startsWith(src + '_')) return src;
  }
  return null;
}

export function buildGraph(input: BuildGraphInput): { nodes: GraphNode[]; edges: Edge[] } {
  const { raw, matrices: matricesInput, cache: cacheInput, expandedSources, expandedMatrixGroups, filter } = input;

  // 按 filter 提前裁剪三层输入 (后续逻辑无需再判可见性)
  const matrices = filter ? matricesInput.filter((m) => filter.matrices.has(m.name)) : matricesInput;
  const cache = filter ? cacheInput.filter((c) => filter.caches.has(c.factor_name)) : cacheInput;
  // raw 整源保留 (后面会按 filter.rawSources 决定是否生成 group), dataset 按 filter.rawDatasets 决定是否生成

  const nodes: GraphNode[] = [];
  const edges: Edge[] = [];

  const sourceMap = new Map<string, RawSourceItem>();
  raw.forEach((src) => sourceMap.set(src.source, src));
  const validSources = new Set(sourceMap.keys());

  const matrixNameSet = new Set(matrices.map((m) => m.name));

  // 哪些 source 下的 dataset 被 matrix 引用过 (用于展开时只显示有下游的 dataset)
  const usedDatasetsBySource = new Map<string, Set<string>>();
  matrices.forEach((m) => {
    const src = parseRawSource(m.raw_path);
    const ds = parseRawDataset(m.raw_path);
    if (!src || !ds) return;
    if (!usedDatasetsBySource.has(src)) usedDatasetsBySource.set(src, new Set());
    usedDatasetsBySource.get(src)!.add(ds);
  });

  // ─────────────────────────────────────
  // RAW 栏 (左) — group 容器, dataset 往右展
  // ─────────────────────────────────────
  const rawSourceOrder = Array.from(sourceMap.keys())
    .filter((s) => !filter || filter.rawSources.has(s))
    .sort();
  let rawY = 0;
  let maxGroupRight = RAW_X + GROUP_W_COLLAPSED;  // 用于计算 matrix 栏起点
  rawSourceOrder.forEach((srcName) => {
    const src = sourceMap.get(srcName)!;
    const isExpanded = expandedSources.has(srcName) || (filter !== undefined && filter !== null && Array.from(filter.rawDatasets).some((k) => k.startsWith(srcName + '/')));
    const used = usedDatasetsBySource.get(srcName) || new Set();
    let datasets = isExpanded ? src.datasets.filter((ds) => used.has(ds.name)) : [];
    if (filter) {
      datasets = datasets.filter((ds) => filter.rawDatasets.has(`${srcName}/${ds.name}`));
    }

    // group 宽度: 折叠时只装 source 节点; 展开时右边加 dataset 列
    const groupW = datasets.length > 0
      ? GROUP_PAD_X * 2 + NODE_W + 16 + NODE_W
      : GROUP_W_COLLAPSED;

    // group 高度: source 节点高度 vs dataset 累加高度 取大者
    const datasetTotalH = datasets.length * RAW_DATASET_H + Math.max(0, datasets.length - 1) * Y_GAP_TIGHT;
    const innerH = Math.max(RAW_GROUP_H, datasetTotalH);
    const groupH = GROUP_PAD_TOP + innerH + GROUP_PAD_BOTTOM;

    // 1. group 容器 (虚线框) — width/height 显式声明, 否则 MiniMap 拿不到尺寸不渲染
    nodes.push({
      id: `rawgroup:${srcName}`,
      type: 'group',
      position: { x: RAW_X, y: rawY },
      data: {},
      width: groupW,
      height: groupH,
      style: {
        width: groupW,
        height: groupH,
        background: 'rgba(148, 163, 184, 0.05)',
        border: '1px dashed #94a3b8',
        borderRadius: 8,
        padding: 0,
      },
      draggable: false,
      selectable: false,
    } as GraphNode);

    // 2. raw source 节点 (group 内左侧)
    nodes.push({
      id: `raw:${srcName}`,
      type: 'raw',
      parentId: `rawgroup:${srcName}`,
      extent: 'parent',
      position: { x: GROUP_PAD_X, y: GROUP_PAD_TOP },
      width: NODE_W,
      height: RAW_GROUP_H,
      data: {
        kind: 'raw_source',
        source: srcName,
        label: srcName,
        sublabel: `${src.dataset_count} 数据集`,
        mtime: src.mtime,
        raw: src,
        expanded: isExpanded,
        datasetCount: src.dataset_count,
      },
    });

    // 3. dataset 子节点 (group 内右侧, 垂直排列)
    let dsLocalY = GROUP_PAD_TOP;
    datasets.forEach((ds) => {
      nodes.push({
        id: `raw_ds:${srcName}/${ds.name}`,
        type: 'raw',
        parentId: `rawgroup:${srcName}`,
        extent: 'parent',
        position: { x: GROUP_PAD_X + DATASET_X_OFFSET, y: dsLocalY },
        width: NODE_W,
        height: RAW_DATASET_H,
        data: {
          kind: 'raw_dataset',
          source: srcName,
          datasetName: ds.name,
          label: ds.name,
          sublabel: ds.title,
          mtime: ds.mtime,
          rawDataset: ds,
        },
      });
      edges.push({
        id: `e:raw:${srcName}-raw_ds:${srcName}/${ds.name}`,
        source: `raw:${srcName}`,
        target: `raw_ds:${srcName}/${ds.name}`,
        style: { strokeDasharray: '4 4', stroke: '#94a3b8', opacity: 0.5 },
      });
      dsLocalY += RAW_DATASET_H + Y_GAP_TIGHT;
    });

    maxGroupRight = Math.max(maxGroupRight, RAW_X + groupW);
    rawY += groupH + Y_GAP_GROUP;
  });

  // 动态 X: matrix 栏紧贴 raw 最宽 group 右侧
  const matrixX = maxGroupRight + MATRIX_GAP;

  // ─────────────────────────────────────
  // MATRIX 栏 (中) — 按拓扑深度分 sub-columns, 同 layer 内按 source 分组
  // ─────────────────────────────────────
  const matrixByName = new Map<string, MatrixItem>();
  matrices.forEach((m) => matrixByName.set(m.name, m));

  // 拓扑分层: layer = 1 + max(upstream layer); 无上游 = 0
  const matrixLayer = new Map<string, number>();
  function computeLayer(name: string, visiting: Set<string> = new Set()): number {
    if (matrixLayer.has(name)) return matrixLayer.get(name)!;
    if (visiting.has(name)) return 0;  // 环, 防御
    visiting.add(name);
    const m = matrixByName.get(name);
    if (!m) return 0;
    const ups = (m.matrix_upstream || []).filter((u) => matrixByName.has(u));
    const l = ups.length === 0 ? 0 : 1 + Math.max(...ups.map((u) => computeLayer(u, visiting)));
    matrixLayer.set(name, l);
    visiting.delete(name);
    return l;
  }
  matrices.forEach((m) => computeLayer(m.name));
  const maxMatrixLayer = matrices.length === 0 ? 0 : Math.max(0, ...Array.from(matrixLayer.values()));

  // 按 layer 收集
  const matrixByLayer = new Map<number, MatrixItem[]>();
  matrices.forEach((m) => {
    const l = matrixLayer.get(m.name) ?? 0;
    if (!matrixByLayer.has(l)) matrixByLayer.set(l, []);
    matrixByLayer.get(l)!.push(m);
  });

  // 获取 matrix 的归属 source
  const matrixSource = new Map<string, string>();
  matrices.forEach((m) => {
    const src = parseRawSource(m.raw_path) || parseSourcePrefix(m.name, validSources) || '_derived';
    matrixSource.set(m.name, src);
  });

  // 计算"有效展开 source"集: 用户手动展开 + 过滤模式下涉及的 source 自动展开
  const effectiveExpandedMGroups = new Set(expandedMatrixGroups);
  if (filter) {
    filter.matrices.forEach((mname) => {
      const src = matrixSource.get(mname);
      if (src) effectiveExpandedMGroups.add(src);
    });
  }

  // 收集 layer-0 中每个 source 的 matrix (count >= 2 才聚合, 单个就直接显示)
  const layer0BySource = new Map<string, MatrixItem[]>();
  (matrixByLayer.get(0) || []).forEach((m) => {
    const src = matrixSource.get(m.name) || '_derived';
    if (!layer0BySource.has(src)) layer0BySource.set(src, []);
    layer0BySource.get(src)!.push(m);
  });
  // mgroupedSources: 实际以 placeholder 形式展示的 source
  const mgroupedSources = new Set<string>();
  layer0BySource.forEach((items, src) => {
    if (items.length >= 2 && !effectiveExpandedMGroups.has(src)) {
      mgroupedSources.add(src);
    }
  });

  /** 将 matrix name 解析为图中实际目标 id (聚合时连 mgroup, 否则连 matrix) */
  function resolveMatrixTarget(name: string): string {
    const src = matrixSource.get(name);
    const l = matrixLayer.get(name) ?? 0;
    if (l === 0 && src && mgroupedSources.has(src)) return `mgroup:${src}`;
    return `matrix:${name}`;
  }

  let matrixColMaxY = 0;
  matrixByLayer.forEach((ms, layer) => {
    const layerX = matrixX + layer * (NODE_W + MATRIX_LAYER_GAP);
    // 同 layer 内按 source 分组
    const bySource = new Map<string, MatrixItem[]>();
    ms.forEach((m) => {
      const src = matrixSource.get(m.name) || '_derived';
      if (!bySource.has(src)) bySource.set(src, []);
      bySource.get(src)!.push(m);
    });
    const sourceOrder = [
      ...rawSourceOrder.filter((s) => bySource.has(s)),
      ...Array.from(bySource.keys()).filter((s) => !rawSourceOrder.includes(s)),
    ];

    let y = 0;
    sourceOrder.forEach((srcName) => {
      const items = bySource.get(srcName) || [];

      // layer-0 + 聚合 → 输出单个 placeholder
      if (layer === 0 && mgroupedSources.has(srcName)) {
        nodes.push({
          id: `mgroup:${srcName}`,
          type: 'matrix_group',
          position: { x: layerX, y },
          width: NODE_W,
          height: MATRIX_H,
          data: {
            kind: 'matrix_group',
            label: srcName,
            source: srcName,
            count: items.length,
            expanded: false,
          },
        });
        y += MATRIX_H + Y_GAP_TIGHT + Y_GAP_GROUP - Y_GAP_TIGHT;
        return;
      }

      // 正常: 列出所有 matrix
      items.sort((a, b) => a.name.localeCompare(b.name));
      items.forEach((m) => {
        nodes.push({
          id: `matrix:${m.name}`,
          type: 'matrix',
          position: { x: layerX, y },
          width: NODE_W,
          height: MATRIX_H,
          data: {
            kind: 'matrix',
            label: m.name,
            source: m.source || srcName,
            frequency: m.frequency,
            size_mb: m.size_mb,
            mtime: m.mtime,
            matrix: m,
          },
        });
        y += MATRIX_H + Y_GAP_TIGHT;
      });
      y += Y_GAP_GROUP - Y_GAP_TIGHT;
    });
    matrixColMaxY = Math.max(matrixColMaxY, y);
  });

  // cache 栏 X: 在 matrix 最右子列之后留 CACHE_GAP
  const matrixColRight = matrixX + (maxMatrixLayer + 1) * NODE_W + maxMatrixLayer * MATRIX_LAYER_GAP;
  const cacheX = matrixColRight + CACHE_GAP;

  // matrix → raw 边 — target 通过 resolveMatrixTarget 重定向 (聚合时连 mgroup)
  const addedRawMatrixEdges = new Set<string>();
  matrices.forEach((m) => {
    const src = parseRawSource(m.raw_path);
    const ds = parseRawDataset(m.raw_path);
    if (src && sourceMap.has(src)) {
      const dsNodeId = `raw_ds:${src}/${ds}`;
      const srcExpanded = expandedSources.has(src);
      const dsNodeExists = srcExpanded && (usedDatasetsBySource.get(src)?.has(ds || '') ?? false);
      const sourceNodeId = dsNodeExists ? dsNodeId : `raw:${src}`;
      const targetId = resolveMatrixTarget(m.name);
      const eid = `e:${sourceNodeId}->${targetId}`;
      if (!addedRawMatrixEdges.has(eid)) {
        addedRawMatrixEdges.add(eid);
        edges.push({ id: eid, source: sourceNodeId, target: targetId });
      }
    }
  });

  // matrix → matrix 边 (derived 等的 matrix_upstream)
  const addedMatrixMatrixEdges = new Set<string>();
  matrices.forEach((m) => {
    (m.matrix_upstream || []).forEach((up) => {
      if (matrixNameSet.has(up)) {
        const sourceId = resolveMatrixTarget(up);
        const targetId = resolveMatrixTarget(m.name);
        if (sourceId === targetId) return;  // 同 mgroup 内 self-loop, 跳过
        const eid = `e:${sourceId}->${targetId}`;
        if (addedMatrixMatrixEdges.has(eid)) return;
        addedMatrixMatrixEdges.add(eid);
        edges.push({
          id: eid,
          source: sourceId,
          target: targetId,
          style: { strokeDasharray: '6 3', stroke: '#60a5fa', opacity: 0.6 },
        });
      }
    });
  });

  // ─────────────────────────────────────
  // CACHE 栏 (右) — 按 style 分组
  // ─────────────────────────────────────
  const cacheByStyle = new Map<string, CacheFactorItem[]>();
  cache.forEach((c) => {
    const s = c.style || 'other';
    if (!cacheByStyle.has(s)) cacheByStyle.set(s, []);
    cacheByStyle.get(s)!.push(c);
  });
  const cacheStyleOrder = [
    'value', 'momentum', 'reversal', 'volatility', 'liquidity',
    'quality', 'growth', 'profit', 'sentiment', 'size', 'other',
  ].filter((s) => cacheByStyle.has(s));

  let cacheY = 0;
  cacheStyleOrder.forEach((style) => {
    const cs = cacheByStyle.get(style) || [];
    cs.sort((a, b) => a.factor_name.localeCompare(b.factor_name));
    cs.forEach((c) => {
      nodes.push({
        id: `cache:${c.factor_name}`,
        type: 'cache',
        position: { x: cacheX, y: cacheY },
        width: NODE_W,
        height: CACHE_H,
        data: {
          kind: 'cache',
          label: c.factor_name,
          style: c.style,
          status: c.status,
          last_date: c.last_date,
          display_name: c.display_name,
          cache: c,
          is_research: c.is_research,
        },
      });
      cacheY += CACHE_H + Y_GAP_TIGHT;
    });
    cacheY += Y_GAP_GROUP - Y_GAP_TIGHT;
  });

  // cache → matrix / cache → raw (fallback) 边
  const addedCacheEdges = new Set<string>();
  cache.forEach((c) => {
    c.deps.forEach((dep) => {
      const cleanDep = dep.replace(/\*/g, '').replace(/__+/g, '_');
      let matrixName: string | null = null;
      if (matrixNameSet.has(dep)) matrixName = dep;
      else if (matrixNameSet.has(cleanDep)) matrixName = cleanDep;

      if (matrixName) {
        const sourceId = resolveMatrixTarget(matrixName);
        const eid = `e:${sourceId}->cache:${c.factor_name}`;
        if (addedCacheEdges.has(eid)) return;
        addedCacheEdges.add(eid);
        edges.push({ id: eid, source: sourceId, target: `cache:${c.factor_name}` });
      } else {
        // fallback: 通配符或不在 matrix 列表 → 连到对应 raw source
        const srcPrefix = parseSourcePrefix(dep, validSources);
        if (srcPrefix) {
          const eid = `e:raw:${srcPrefix}->cache:${c.factor_name}`;
          if (addedCacheEdges.has(eid)) return;
          addedCacheEdges.add(eid);
          edges.push({
            id: eid,
            source: `raw:${srcPrefix}`,
            target: `cache:${c.factor_name}`,
            style: { strokeDasharray: '5 3', stroke: '#f59e0b', opacity: 0.55 },
          });
        }
      }
    });
  });

  // ─────────────────────────────────────
  // 列背景节点 (浅色高透明, 用于区分三层)
  // 必须在 nodes 数组**最前**, 否则会盖住业务节点
  // ─────────────────────────────────────
  const totalHeight = Math.max(rawY, matrixColMaxY, cacheY) + BG_PAD_Y;

  const bgRawW = (maxGroupRight - RAW_X) + BG_PAD_X * 2;
  const bgMatrixW = (matrixColRight - matrixX) + BG_PAD_X * 2;
  const bgCacheW = NODE_W + BG_PAD_X * 2;
  const bgH = totalHeight + BG_PAD_Y;

  const bgNodes: GraphNode[] = [
    {
      id: 'bg-raw',
      type: 'group',
      position: { x: RAW_X - BG_PAD_X, y: -BG_PAD_Y },
      data: {},
      width: bgRawW,
      height: bgH,
      style: {
        width: bgRawW,
        height: bgH,
        background: BG_COLORS.raw,
        border: 'none',
        borderRadius: 12,
        pointerEvents: 'none',
        zIndex: -10,
      },
      draggable: false,
      selectable: false,
      zIndex: -10,
    } as GraphNode,
    {
      id: 'bg-matrix',
      type: 'group',
      position: { x: matrixX - BG_PAD_X, y: -BG_PAD_Y },
      data: {},
      width: bgMatrixW,
      height: bgH,
      style: {
        width: bgMatrixW,
        height: bgH,
        background: BG_COLORS.matrix,
        border: 'none',
        borderRadius: 12,
        pointerEvents: 'none',
        zIndex: -10,
      },
      draggable: false,
      selectable: false,
      zIndex: -10,
    } as GraphNode,
    {
      id: 'bg-cache',
      type: 'group',
      position: { x: cacheX - BG_PAD_X, y: -BG_PAD_Y },
      data: {},
      width: bgCacheW,
      height: bgH,
      style: {
        width: bgCacheW,
        height: bgH,
        background: BG_COLORS.cache,
        border: 'none',
        borderRadius: 12,
        pointerEvents: 'none',
        zIndex: -10,
      },
      draggable: false,
      selectable: false,
      zIndex: -10,
    } as GraphNode,
  ];

  return { nodes: [...bgNodes, ...nodes], edges };
}

/** BFS 找节点的所有上游 + 下游 */
export function findRelatedNodes(
  nodeId: string,
  edges: Edge[],
): { related: Set<string>; relatedEdges: Set<string> } {
  const related = new Set<string>([nodeId]);
  const relatedEdges = new Set<string>();

  const upQueue = [nodeId];
  while (upQueue.length > 0) {
    const cur = upQueue.shift()!;
    edges.forEach((e) => {
      if (e.target === cur && !related.has(e.source)) {
        related.add(e.source);
        relatedEdges.add(e.id);
        upQueue.push(e.source);
      } else if (e.target === cur) {
        relatedEdges.add(e.id);
      }
    });
  }

  const downQueue = [nodeId];
  while (downQueue.length > 0) {
    const cur = downQueue.shift()!;
    edges.forEach((e) => {
      if (e.source === cur && !related.has(e.target)) {
        related.add(e.target);
        relatedEdges.add(e.id);
        downQueue.push(e.target);
      } else if (e.source === cur) {
        relatedEdges.add(e.id);
      }
    });
  }

  return { related, relatedEdges };
}
