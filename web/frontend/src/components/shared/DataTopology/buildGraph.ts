import type { Node, Edge } from '@xyflow/react';
import type { MatrixItem, MatrixClass, CacheFactorItem, RawSourceItem, RawDataset } from './types';
import { MATRIX_CLASS_ORDER, MATRIX_CLASS_LABELS, MATRIX_CLASS_COLORS, RESEARCH_PROJECT_LABELS } from './types';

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
  matrixClass: MatrixClass;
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
  label: string;
  source: string;
  count: number;
  expanded: boolean;
  matrixClass: MatrixClass;
}

export interface MatrixClassHeaderData extends Record<string, unknown> {
  kind: 'matrix_class_header';
  label: string;
  matrixClass: MatrixClass;
  count: number;
  color: string;
}

export interface CacheGroupNodeData extends Record<string, unknown> {
  kind: 'cache_group';
  label: string;
  researchProject: string;
  count: number;
  expanded: boolean;
}

export type GraphNode =
  | Node<RawNodeData>
  | Node<MatrixNodeData>
  | Node<CacheNodeData>
  | Node<MatrixGroupNodeData>
  | Node<MatrixClassHeaderData>
  | Node<CacheGroupNodeData>;

export interface GraphFilter {
  rawSources: Set<string>;
  rawDatasets: Set<string>;
  matrices: Set<string>;
  caches: Set<string>;
}

export interface BuildGraphInput {
  raw: RawSourceItem[];
  matrices: MatrixItem[];
  cache: CacheFactorItem[];
  expandedSources: Set<string>;
  expandedMatrixGroups: Set<string>;   // "class:source" composite keys
  expandedCacheGroups: Set<string>;    // research_project keys
  filter?: GraphFilter | null;
}

// 布局常量
const RAW_X = 0;
const MATRIX_GAP = 120;
const CACHE_GAP = 120;
const MATRIX_ZONE_GAP = 80;      // 左区 (raw_direct/raw_state/source_normalized) 与右区 (factor/temp_matrix) 间距
const NODE_W = 220;
const Y_GAP_TIGHT = 8;
const Y_GAP_GROUP = 28;
const Y_GAP_CLASS = 40;          // class 分区之间的间隔
const RAW_GROUP_H = 64;
const RAW_DATASET_H = 44;
const MATRIX_H = 64;
const CACHE_H = 56;
const CLASS_HEADER_H = 32;

const BG_PAD_X = 24;
const BG_PAD_Y = 24;

const BG_COLORS = {
  raw: 'rgba(100, 116, 139, 0.06)',
  matrix: 'rgba(13, 148, 136, 0.06)',
  cache: 'rgba(16, 185, 129, 0.06)',
};

const GROUP_PAD_X = 10;
const GROUP_PAD_TOP = 10;
const GROUP_PAD_BOTTOM = 10;
const GROUP_W_COLLAPSED = NODE_W + GROUP_PAD_X * 2;
const DATASET_X_OFFSET = NODE_W + 16;

function parseRawSource(rawPath: string): string | null {
  if (!rawPath) return null;
  const m = rawPath.match(/\.data\/raw\/([^/]+)\//);
  return m ? m[1] : null;
}

function parseRawDataset(rawPath: string): string | null {
  if (!rawPath) return null;
  const m = rawPath.match(/\.data\/raw\/[^/]+\/([^/]+)/);
  return m ? m[1] : null;
}

function parseSourcePrefix(name: string, validSources: Set<string>): string | null {
  for (const src of validSources) {
    if (name.startsWith(src + '_')) return src;
  }
  return null;
}

// 左区 class (直接来自 raw, 拓扑靠左)
const LEFT_CLASSES: MatrixClass[] = ['raw_direct', 'raw_state', 'source_normalized'];
// 右区 class (依赖其他 matrix / factor, 拓扑靠右)
const RIGHT_CLASSES: MatrixClass[] = ['factor', 'temp_matrix'];

export function buildGraph(input: BuildGraphInput): { nodes: GraphNode[]; edges: Edge[] } {
  const { raw, matrices: matricesInput, cache: cacheInput, expandedSources, expandedMatrixGroups, expandedCacheGroups, filter } = input;

  const matrices = filter ? matricesInput.filter((m) => filter.matrices.has(m.name)) : matricesInput;
  const cache = filter ? cacheInput.filter((c) => filter.caches.has(c.factor_name)) : cacheInput;

  const nodes: GraphNode[] = [];
  const edges: Edge[] = [];

  const sourceMap = new Map<string, RawSourceItem>();
  raw.forEach((src) => sourceMap.set(src.source, src));
  const validSources = new Set(sourceMap.keys());
  const matrixNameSet = new Set(matrices.map((m) => m.name));

  const usedDatasetsBySource = new Map<string, Set<string>>();
  matrices.forEach((m) => {
    const src = parseRawSource(m.raw_path);
    const ds = parseRawDataset(m.raw_path);
    if (!src || !ds) return;
    if (!usedDatasetsBySource.has(src)) usedDatasetsBySource.set(src, new Set());
    usedDatasetsBySource.get(src)!.add(ds);
  });

  // ─── RAW 栏 (左) ───
  const rawSourceOrder = Array.from(sourceMap.keys())
    .filter((s) => !filter || filter.rawSources.has(s))
    .sort();
  let rawY = 0;
  let maxGroupRight = RAW_X + GROUP_W_COLLAPSED;

  rawSourceOrder.forEach((srcName) => {
    const src = sourceMap.get(srcName)!;
    const isExpanded = expandedSources.has(srcName) || (filter !== undefined && filter !== null && Array.from(filter.rawDatasets).some((k) => k.startsWith(srcName + '/')));
    const used = usedDatasetsBySource.get(srcName) || new Set();
    let datasets = isExpanded ? src.datasets.filter((ds) => used.has(ds.name)) : [];
    if (filter) {
      datasets = datasets.filter((ds) => filter.rawDatasets.has(`${srcName}/${ds.name}`));
    }

    const groupW = datasets.length > 0
      ? GROUP_PAD_X * 2 + NODE_W + 16 + NODE_W
      : GROUP_W_COLLAPSED;
    const datasetTotalH = datasets.length * RAW_DATASET_H + Math.max(0, datasets.length - 1) * Y_GAP_TIGHT;
    const innerH = Math.max(RAW_GROUP_H, datasetTotalH);
    const groupH = GROUP_PAD_TOP + innerH + GROUP_PAD_BOTTOM;

    nodes.push({
      id: `rawgroup:${srcName}`,
      type: 'group',
      position: { x: RAW_X, y: rawY },
      data: {},
      width: groupW,
      height: groupH,
      style: {
        width: groupW, height: groupH,
        background: 'rgba(148, 163, 184, 0.05)',
        border: '1px dashed #94a3b8', borderRadius: 8, padding: 0,
      },
      draggable: false,
      selectable: false,
    } as GraphNode);

    nodes.push({
      id: `raw:${srcName}`,
      type: 'raw',
      parentId: `rawgroup:${srcName}`,
      extent: 'parent',
      position: { x: GROUP_PAD_X, y: GROUP_PAD_TOP },
      width: NODE_W,
      height: RAW_GROUP_H,
      data: {
        kind: 'raw_source', source: srcName, label: srcName,
        sublabel: `${src.dataset_count} 数据集`, mtime: src.mtime,
        raw: src, expanded: isExpanded, datasetCount: src.dataset_count,
      },
    });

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
          kind: 'raw_dataset', source: srcName, datasetName: ds.name,
          label: ds.name, sublabel: ds.title, mtime: ds.mtime, rawDataset: ds,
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

  // ─── MATRIX 栏 (中) — 按 class → source 二级分组, 左/右两区 ───
  const matrixSource = new Map<string, string>();
  matrices.forEach((m) => {
    const src = parseRawSource(m.raw_path) || parseSourcePrefix(m.name, validSources) || '_derived';
    matrixSource.set(m.name, src);
  });

  // 按 matrix_class → source → items 三级归集
  const matrixByClassSource = new Map<MatrixClass, Map<string, MatrixItem[]>>();
  matrices.forEach((m) => {
    const cls = m.matrix_class || 'raw_direct';
    const src = matrixSource.get(m.name) || '_derived';
    if (!matrixByClassSource.has(cls)) matrixByClassSource.set(cls, new Map());
    const srcMap = matrixByClassSource.get(cls)!;
    if (!srcMap.has(src)) srcMap.set(src, []);
    srcMap.get(src)!.push(m);
  });

  // 有效展开集: "class:source" 复合键
  const effectiveExpanded = new Set(expandedMatrixGroups);
  if (filter) {
    filter.matrices.forEach((mname) => {
      const m = matrices.find((x) => x.name === mname);
      if (!m) return;
      const cls = m.matrix_class || 'raw_direct';
      const src = matrixSource.get(mname);
      if (src) effectiveExpanded.add(`${cls}:${src}`);
    });
  }

  // 哪些 source group 被聚合为 placeholder
  const mgroupedKeys = new Set<string>();
  matrixByClassSource.forEach((srcMap, cls) => {
    srcMap.forEach((items, src) => {
      const key = `${cls}:${src}`;
      if (items.length >= 2 && !effectiveExpanded.has(key)) {
        mgroupedKeys.add(key);
      }
    });
  });

  function resolveMatrixTarget(name: string): string {
    const m = matrices.find((x) => x.name === name);
    const cls = m?.matrix_class || 'raw_direct';
    const src = matrixSource.get(name) || '_derived';
    const key = `${cls}:${src}`;
    if (mgroupedKeys.has(key)) return `mgroup:${key}`;
    return `matrix:${name}`;
  }

  // 渲染一个 zone (左区 or 右区) 的所有 class sections
  function renderMatrixZone(
    classes: MatrixClass[],
    baseX: number,
    startY: number,
  ): { maxY: number; rightEdge: number } {
    let y = startY;
    let rightEdge = baseX + NODE_W;

    const activeClasses = classes.filter((cls) => matrixByClassSource.has(cls));

    activeClasses.forEach((cls, classIdx) => {
      const srcMap = matrixByClassSource.get(cls)!;
      const totalCount = Array.from(srcMap.values()).reduce((s, a) => s + a.length, 0);
      const color = MATRIX_CLASS_COLORS[cls];

      // class 分区头
      nodes.push({
        id: `mclass:${cls}`,
        type: 'matrix_class_header',
        position: { x: baseX, y },
        width: NODE_W,
        height: CLASS_HEADER_H,
        data: {
          kind: 'matrix_class_header',
          label: MATRIX_CLASS_LABELS[cls],
          matrixClass: cls,
          count: totalCount,
          color,
        },
      });
      y += CLASS_HEADER_H + Y_GAP_TIGHT;

      // 按 source 分组渲染
      const sourceOrder = [
        ...rawSourceOrder.filter((s) => srcMap.has(s)),
        ...Array.from(srcMap.keys()).filter((s) => !rawSourceOrder.includes(s)),
      ];

      sourceOrder.forEach((srcName) => {
        const items = srcMap.get(srcName) || [];
        const key = `${cls}:${srcName}`;

        if (mgroupedKeys.has(key)) {
          nodes.push({
            id: `mgroup:${key}`,
            type: 'matrix_group',
            position: { x: baseX, y },
            width: NODE_W,
            height: MATRIX_H,
            data: {
              kind: 'matrix_group',
              label: srcName,
              source: srcName,
              count: items.length,
              expanded: false,
              matrixClass: cls,
            },
          });
          y += MATRIX_H + Y_GAP_GROUP;
          return;
        }

        items.sort((a, b) => a.name.localeCompare(b.name));
        items.forEach((m) => {
          nodes.push({
            id: `matrix:${m.name}`,
            type: 'matrix',
            position: { x: baseX, y },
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
              matrixClass: cls,
            },
          });
          y += MATRIX_H + Y_GAP_TIGHT;
        });
        y += Y_GAP_GROUP - Y_GAP_TIGHT;
      });

      if (classIdx < activeClasses.length - 1) {
        y += Y_GAP_CLASS - Y_GAP_GROUP;
      }
    });

    return { maxY: y, rightEdge };
  }

  const leftMatrixX = maxGroupRight + MATRIX_GAP;
  const { maxY: leftMaxY } = renderMatrixZone(LEFT_CLASSES, leftMatrixX, 0);

  // 右区仅在有 factor / temp_matrix 时渲染
  const hasRightClasses = RIGHT_CLASSES.some((cls) => matrixByClassSource.has(cls));
  const rightMatrixX = hasRightClasses ? leftMatrixX + NODE_W + MATRIX_ZONE_GAP : leftMatrixX;
  let rightMaxY = 0;
  if (hasRightClasses) {
    const result = renderMatrixZone(RIGHT_CLASSES, rightMatrixX, 0);
    rightMaxY = result.maxY;
  }

  const matrixColMaxY = Math.max(leftMaxY, rightMaxY);
  const matrixColRight = hasRightClasses ? rightMatrixX + NODE_W : leftMatrixX + NODE_W;
  const cacheX = matrixColRight + CACHE_GAP;

  // ─── 边: raw → matrix ───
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

  // ─── 边: matrix → matrix ───
  const addedMatrixMatrixEdges = new Set<string>();
  matrices.forEach((m) => {
    (m.matrix_upstream || []).forEach((up) => {
      if (matrixNameSet.has(up)) {
        const sourceId = resolveMatrixTarget(up);
        const targetId = resolveMatrixTarget(m.name);
        if (sourceId === targetId) return;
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

  // ─── CACHE 栏 (右) — 按 research_project 分组 ───
  const cacheByProject = new Map<string, CacheFactorItem[]>();
  cache.forEach((c) => {
    const proj = c.research_project || '_standalone';
    if (!cacheByProject.has(proj)) cacheByProject.set(proj, []);
    cacheByProject.get(proj)!.push(c);
  });

  // 有效展开集
  const effectiveCacheExpanded = new Set(expandedCacheGroups);
  if (filter) {
    filter.caches.forEach((fname) => {
      const c = cache.find((x) => x.factor_name === fname);
      if (!c) return;
      const proj = c.research_project || '_standalone';
      effectiveCacheExpanded.add(proj);
    });
  }

  // 哪些 project group 被聚合为 placeholder
  const cgroupedKeys = new Set<string>();
  cacheByProject.forEach((items, proj) => {
    if (items.length >= 2 && !effectiveCacheExpanded.has(proj)) {
      cgroupedKeys.add(proj);
    }
  });

  function resolveCacheTarget(factorName: string): string {
    const c = cache.find((x) => x.factor_name === factorName);
    const proj = c?.research_project || '_standalone';
    if (cgroupedKeys.has(proj)) return `cgroup:${proj}`;
    return `cache:${factorName}`;
  }

  // 项目排序: 有名称的按名称排, _standalone 放最后
  const projectOrder = Array.from(cacheByProject.keys()).sort((a, b) => {
    if (a === '_standalone') return 1;
    if (b === '_standalone') return -1;
    const la = RESEARCH_PROJECT_LABELS[a] || a;
    const lb = RESEARCH_PROJECT_LABELS[b] || b;
    return la.localeCompare(lb);
  });

  let cacheY = 0;
  const CACHE_GROUP_H = 80;

  projectOrder.forEach((proj) => {
    const items = cacheByProject.get(proj) || [];

    if (cgroupedKeys.has(proj)) {
      nodes.push({
        id: `cgroup:${proj}`,
        type: 'cache_group',
        position: { x: cacheX, y: cacheY },
        width: NODE_W,
        height: CACHE_GROUP_H,
        data: {
          kind: 'cache_group',
          label: RESEARCH_PROJECT_LABELS[proj] || proj,
          researchProject: proj,
          count: items.length,
          expanded: false,
        },
      });
      cacheY += CACHE_GROUP_H + Y_GAP_GROUP;
      return;
    }

    items.sort((a, b) => a.factor_name.localeCompare(b.factor_name));
    items.forEach((c) => {
      nodes.push({
        id: `cache:${c.factor_name}`,
        type: 'cache',
        position: { x: cacheX, y: cacheY },
        width: NODE_W,
        height: CACHE_H,
        data: {
          kind: 'cache', label: c.factor_name, style: c.style,
          status: c.status, last_date: c.last_date,
          display_name: c.display_name, cache: c, is_research: c.is_research,
        },
      });
      cacheY += CACHE_H + Y_GAP_TIGHT;
    });
    cacheY += Y_GAP_GROUP - Y_GAP_TIGHT;
  });

  // ─── 边: cache → matrix / cache → raw ───
  const addedCacheEdges = new Set<string>();
  cache.forEach((c) => {
    const targetId = resolveCacheTarget(c.factor_name);
    c.deps.forEach((dep) => {
      const cleanDep = dep.replace(/\*/g, '').replace(/__+/g, '_');
      let matrixName: string | null = null;
      if (matrixNameSet.has(dep)) matrixName = dep;
      else if (matrixNameSet.has(cleanDep)) matrixName = cleanDep;

      if (matrixName) {
        const sourceId = resolveMatrixTarget(matrixName);
        const eid = `e:${sourceId}->${targetId}`;
        if (addedCacheEdges.has(eid)) return;
        addedCacheEdges.add(eid);
        edges.push({ id: eid, source: sourceId, target: targetId });
      } else {
        const srcPrefix = parseSourcePrefix(dep, validSources);
        if (srcPrefix) {
          const eid = `e:raw:${srcPrefix}->${targetId}`;
          if (addedCacheEdges.has(eid)) return;
          addedCacheEdges.add(eid);
          edges.push({
            id: eid,
            source: `raw:${srcPrefix}`,
            target: targetId,
            style: { strokeDasharray: '5 3', stroke: '#f59e0b', opacity: 0.55 },
          });
        }
      }
    });
  });

  // ─── 列背景 ───
  const totalHeight = Math.max(rawY, matrixColMaxY, cacheY) + BG_PAD_Y;
  const bgRawW = (maxGroupRight - RAW_X) + BG_PAD_X * 2;
  const bgMatrixW = (matrixColRight - leftMatrixX) + BG_PAD_X * 2;
  const bgCacheW = NODE_W + BG_PAD_X * 2;
  const bgH = totalHeight + BG_PAD_Y;

  const bgNodes: GraphNode[] = [
    {
      id: 'bg-raw', type: 'group',
      position: { x: RAW_X - BG_PAD_X, y: -BG_PAD_Y },
      data: {}, width: bgRawW, height: bgH,
      style: { width: bgRawW, height: bgH, background: BG_COLORS.raw, border: 'none', borderRadius: 12, pointerEvents: 'none', zIndex: -10 },
      draggable: false, selectable: false, zIndex: -10,
    } as GraphNode,
    {
      id: 'bg-matrix', type: 'group',
      position: { x: leftMatrixX - BG_PAD_X, y: -BG_PAD_Y },
      data: {}, width: bgMatrixW, height: bgH,
      style: { width: bgMatrixW, height: bgH, background: BG_COLORS.matrix, border: 'none', borderRadius: 12, pointerEvents: 'none', zIndex: -10 },
      draggable: false, selectable: false, zIndex: -10,
    } as GraphNode,
    {
      id: 'bg-cache', type: 'group',
      position: { x: cacheX - BG_PAD_X, y: -BG_PAD_Y },
      data: {}, width: bgCacheW, height: bgH,
      style: { width: bgCacheW, height: bgH, background: BG_COLORS.cache, border: 'none', borderRadius: 12, pointerEvents: 'none', zIndex: -10 },
      draggable: false, selectable: false, zIndex: -10,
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
