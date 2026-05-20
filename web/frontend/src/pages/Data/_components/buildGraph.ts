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
}

export type GraphNode = Node<RawNodeData> | Node<MatrixNodeData> | Node<CacheNodeData>;

export interface BuildGraphInput {
  raw: RawSourceItem[];
  matrices: MatrixItem[];
  cache: CacheFactorItem[];
  expandedSources: Set<string>;
}

// 布局常量 — 三栏轨道式
const COL_X = { raw: 0, matrix: 440, cache: 820 };
const NODE_W = 220;
const Y_GAP_TIGHT = 8;
const Y_GAP_GROUP = 36;
const RAW_GROUP_H = 64;
const RAW_DATASET_H = 44;
const MATRIX_H = 64;
const CACHE_H = 56;

// group 框内部 padding
const GROUP_PAD_X = 10;
const GROUP_PAD_TOP = 10;
const GROUP_PAD_BOTTOM = 10;
const GROUP_W = NODE_W + GROUP_PAD_X * 2;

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
  const { raw, matrices, cache, expandedSources } = input;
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
  // RAW 栏 (左) — 每个 source + dataset 包在 group 框内
  // ─────────────────────────────────────
  const rawSourceOrder = Array.from(sourceMap.keys()).sort();
  let rawY = 0;
  rawSourceOrder.forEach((srcName) => {
    const src = sourceMap.get(srcName)!;
    const isExpanded = expandedSources.has(srcName);
    const used = usedDatasetsBySource.get(srcName) || new Set();
    const datasets = isExpanded ? src.datasets.filter((ds) => used.has(ds.name)) : [];

    // group 容器高度: header + (每个 dataset + gap) + padding
    const groupH =
      GROUP_PAD_TOP +
      RAW_GROUP_H +
      (datasets.length > 0 ? Y_GAP_TIGHT + datasets.length * (RAW_DATASET_H + Y_GAP_TIGHT) : 0) +
      GROUP_PAD_BOTTOM;

    // 1. group 容器 (虚线框)
    nodes.push({
      id: `rawgroup:${srcName}`,
      type: 'group',
      position: { x: COL_X.raw, y: rawY },
      data: {},
      style: {
        width: GROUP_W,
        height: groupH,
        background: 'rgba(148, 163, 184, 0.05)',
        border: '1px dashed #94a3b8',
        borderRadius: 8,
        padding: 0,
      },
      draggable: false,
      selectable: false,
    } as GraphNode);

    // 2. raw source 节点 (作为 group 的子节点)
    nodes.push({
      id: `raw:${srcName}`,
      type: 'raw',
      parentId: `rawgroup:${srcName}`,
      extent: 'parent',
      position: { x: GROUP_PAD_X, y: GROUP_PAD_TOP },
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

    // 3. dataset 子节点 (相对 group 坐标)
    let dsLocalY = GROUP_PAD_TOP + RAW_GROUP_H + Y_GAP_TIGHT;
    datasets.forEach((ds) => {
      nodes.push({
        id: `raw_ds:${srcName}/${ds.name}`,
        type: 'raw',
        parentId: `rawgroup:${srcName}`,
        extent: 'parent',
        position: { x: GROUP_PAD_X, y: dsLocalY },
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

    rawY += groupH + Y_GAP_GROUP;
  });

  // ─────────────────────────────────────
  // MATRIX 栏 (中) — 按 source 分组, 同源紧贴, 跨源留 gap
  // ─────────────────────────────────────
  const matrixBySource = new Map<string, MatrixItem[]>();
  matrices.forEach((m) => {
    const src = parseRawSource(m.raw_path) || parseSourcePrefix(m.name, validSources) || '_derived';
    if (!matrixBySource.has(src)) matrixBySource.set(src, []);
    matrixBySource.get(src)!.push(m);
  });
  // matrix 栏排序: 先按 raw 栏顺序, 再 derived/无源放最后
  const matrixSourceOrder = [
    ...rawSourceOrder.filter((s) => matrixBySource.has(s)),
    ...Array.from(matrixBySource.keys()).filter((s) => !rawSourceOrder.includes(s)),
  ];

  let matrixY = 0;
  matrixSourceOrder.forEach((srcName) => {
    const ms = matrixBySource.get(srcName) || [];
    ms.sort((a, b) => a.name.localeCompare(b.name));
    ms.forEach((m) => {
      nodes.push({
        id: `matrix:${m.name}`,
        type: 'matrix',
        position: { x: COL_X.matrix, y: matrixY },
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
      matrixY += MATRIX_H + Y_GAP_TIGHT;
    });
    matrixY += Y_GAP_GROUP - Y_GAP_TIGHT;
  });

  // matrix → raw 边 (有 raw_path 的)
  matrices.forEach((m) => {
    const src = parseRawSource(m.raw_path);
    const ds = parseRawDataset(m.raw_path);
    if (src && sourceMap.has(src)) {
      const dsNodeId = `raw_ds:${src}/${ds}`;
      const srcExpanded = expandedSources.has(src);
      const dsNodeExists = srcExpanded && (usedDatasetsBySource.get(src)?.has(ds || '') ?? false);
      const sourceNodeId = dsNodeExists ? dsNodeId : `raw:${src}`;
      edges.push({
        id: `e:${sourceNodeId}-matrix:${m.name}`,
        source: sourceNodeId,
        target: `matrix:${m.name}`,
      });
    }
  });

  // matrix → matrix 边 (derived 等的 matrix_upstream)
  matrices.forEach((m) => {
    (m.matrix_upstream || []).forEach((up) => {
      if (matrixNameSet.has(up)) {
        edges.push({
          id: `e:matrix:${up}-matrix:${m.name}`,
          source: `matrix:${up}`,
          target: `matrix:${m.name}`,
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
        position: { x: COL_X.cache, y: cacheY },
        data: {
          kind: 'cache',
          label: c.factor_name,
          style: c.style,
          status: c.status,
          last_date: c.last_date,
          display_name: c.display_name,
          cache: c,
        },
      });
      cacheY += CACHE_H + Y_GAP_TIGHT;
    });
    cacheY += Y_GAP_GROUP - Y_GAP_TIGHT;
  });

  // cache → matrix / cache → raw (fallback) 边
  cache.forEach((c) => {
    c.deps.forEach((dep) => {
      const cleanDep = dep.replace(/\*/g, '').replace(/__+/g, '_');
      if (matrixNameSet.has(dep)) {
        edges.push({
          id: `e:matrix:${dep}-cache:${c.factor_name}`,
          source: `matrix:${dep}`,
          target: `cache:${c.factor_name}`,
        });
      } else if (matrixNameSet.has(cleanDep)) {
        edges.push({
          id: `e:matrix:${cleanDep}-cache:${c.factor_name}`,
          source: `matrix:${cleanDep}`,
          target: `cache:${c.factor_name}`,
        });
      } else {
        // fallback: 通配符或不在 matrix 列表 → 连到对应 raw source
        const srcPrefix = parseSourcePrefix(dep, validSources);
        if (srcPrefix) {
          edges.push({
            id: `e:raw:${srcPrefix}-cache:${c.factor_name}-${dep}`,
            source: `raw:${srcPrefix}`,
            target: `cache:${c.factor_name}`,
            style: { strokeDasharray: '5 3', stroke: '#f59e0b', opacity: 0.55 },
          });
        }
      }
    });
  });

  return { nodes, edges };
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
