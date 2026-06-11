/**
 * FactorDataTopology — 因子"数据拓扑"子菜单 (FactorWorkbench / FactorResearch 共用)
 *
 * Standard 模式 (FactorWorkbench): cache:<name> 节点已在 /data/cache/factors 中,
 *   单点锚定 + BFS 过滤.
 *
 * Research 模式 (FactorResearch, research=true): 调用 /factor/research-factors 通过
 *   AST 解析 factor.py 得到所有 BaseFactor 子类 + 每类的 matrix 依赖. 每个 class 合成
 *   一个独立的虚 CacheFactorItem (is_research: true) 注入 cacheItems, buildGraph 按
 *   各自 deps 自动连边. 锁定锚点集合 = 所有虚节点 id, DataTopologyCanvas 做多点
 *   union BFS, 形成 "研究包 + 所有上游 matrix/raw + 共享 matrix 的兄弟 standard 因子"
 *   的完整子图.
 *
 * 兼容: research-factors 返回空 (factor.py 不存在 / 无 BaseFactor 子类) 时, 回退到
 *   原 matrixDeps fallback (单虚节点 + class 名 = 因子目录名).
 *
 * 隔离: 虚节点只在该因子的 tab 内存在; data/view 不传 research, 行为完全不变.
 */
import React, { useMemo, useState } from 'react';
import { Spin, Empty, Typography } from 'antd';
import { useQuery } from '@tanstack/react-query';
import type { Node } from '@xyflow/react';
import { apiFetch } from '../../../api/client';
import DataTopologyCanvas from '../../../components/shared/DataTopology/DataTopologyCanvas';
import NodeDrawer from '../../../components/shared/DataTopology/NodeDrawer';
import type { MatrixItem, CacheFactorItem, RawSourceItem } from '../../../components/shared/DataTopology/types';

const { Text } = Typography;

interface ResearchClassInfo {
  class_name: string;
  factor_code: string;
  factor_name: string;
  category: string;
  frequency: string;
  description: string;
  deps: string[];
}

interface Props {
  factorName: string;       // research: 因子目录名;  standard: cache 名 (= 目录名)
  factorCode: string;       // 大写 code, 仅展示 (header)
  lookupKey?: string;       // research: 稳定 research_key, 避免不同 author/plugin 同名冲突
  /** factor.py 文本里 Dependency(...) 字符串列表 — 仅作 research-factors 不可用时的 fallback */
  matrixDeps?: string[];
  /** 研究模式: 拉 research-factors endpoint 注入多虚节点; 默认 false (standard 模式) */
  research?: boolean;
  /** 研究模式 fallback 时上色 (research-factors 命中后用每个 class 的 category 上色) */
  style?: string;
}

const FactorDataTopology: React.FC<Props> = ({
  factorName, factorCode, lookupKey, matrixDeps = [], research = false, style = 'other',
}) => {
  const [drawerNode, setDrawerNode] = useState<Node | null>(null);
  const researchLookup = lookupKey || factorName;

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
  // Research 专属: AST 解析的多 class 列表 (standard 模式不拉)
  const { data: rfData, isLoading: rfLoading } = useQuery({
    queryKey: ['factor-research-factors', researchLookup],
    queryFn: () => apiFetch<{ factors: ResearchClassInfo[]; total: number }>(
      `/factor/research-factors/${encodeURIComponent(researchLookup)}`,
    ),
    enabled: research && !!researchLookup,
  });

  const loading = rawLoading || matrixLoading || cacheLoading || (research && rfLoading);
  const ready = rawData && matrixData && cacheData && (!research || rfData !== undefined);

  // 合成 effective cacheItems (含注入的研究虚节点) + 锚点集合
  const { effectiveCacheItems, lockedIds, mode } = useMemo(() => {
    if (!ready) return { effectiveCacheItems: [] as CacheFactorItem[], lockedIds: [] as string[], mode: 'loading' };
    const items = cacheData!.items;
    if (!research) {
      // Standard: 直接锚 cache:<name>
      if (items.some((c) => c.factor_name === factorName)) {
        return { effectiveCacheItems: items, lockedIds: [`cache:${factorName}`], mode: 'standard' };
      }
      return { effectiveCacheItems: items, lockedIds: [], mode: 'none' };
    }
    // Research: 优先用 AST 多 class
    const classes = rfData?.factors ?? [];
    const matrixNameSet = new Set(matrixData!.items.map((m) => m.name));
    const phantoms: CacheFactorItem[] = [];
    const anchorIds: string[] = [];
    const seen = new Set<string>(items.map((c) => c.factor_name));
    for (const cls of classes) {
      const validDeps = cls.deps.filter((d) => matrixNameSet.has(d));
      const name = cls.factor_code;  // 用 factor_code 做 cache_name, 避免与 standard cache 命名空间冲突
      if (seen.has(name)) continue;
      seen.add(name);
      phantoms.push({
        factor_name: name,
        style: cls.category || style || 'other',
        factor_code: cls.factor_code,
        display_name: cls.factor_name || cls.factor_code,
        origin: 'research',
        research_project: '',
        status: 'ok',
        last_update: '',
        last_date: '',
        first_date: '',
        shape: '',
        gap_days: 0,
        deps: validDeps,
        parquet_count: 0,
        size_mb: 0,
        is_research: true,
      });
      anchorIds.push(`cache:${name}`);
    }
    if (phantoms.length > 0) {
      return {
        effectiveCacheItems: [...phantoms, ...items],
        lockedIds: anchorIds,
        mode: 'research-multi',
      };
    }
    // Fallback: research-factors 空, 退到旧方案 (单虚节点用 factorName 命名)
    if (items.some((c) => c.factor_name === factorName)) {
      return { effectiveCacheItems: items, lockedIds: [`cache:${factorName}`], mode: 'cache' };
    }
    const validDeps = matrixDeps.filter((d) => matrixNameSet.has(d));
    if (validDeps.length === 0) {
      return { effectiveCacheItems: items, lockedIds: [], mode: 'none' };
    }
    const single: CacheFactorItem = {
      factor_name: factorName,
      style: style || 'other',
      factor_code: factorCode || factorName.toUpperCase(),
      display_name: factorCode || factorName,
      origin: 'research',
      research_project: '',
      status: 'ok',
      last_update: '',
      last_date: '',
      first_date: '',
      shape: '',
      gap_days: 0,
      deps: validDeps,
      parquet_count: 0,
      size_mb: 0,
      is_research: true,
    };
    return {
      effectiveCacheItems: [single, ...items],
      lockedIds: [`cache:${factorName}`],
      mode: 'research-single',
    };
  }, [ready, cacheData, matrixData, rfData, research, factorName, factorCode, style, matrixDeps]);

  if (loading && !ready) {
    return (
      <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
        <Spin tip="加载拓扑..." size="large" />
      </div>
    );
  }

  const summary = (() => {
    if (mode === 'research-multi') return `研究因子 (${lockedIds.length} 个 BaseFactor 子类, 多锚点联合 BFS)`;
    if (mode === 'research-single') return '研究因子: 单虚节点 (factor.py 未识别出 BaseFactor 子类)';
    if (mode === 'standard') return 'Standard 因子';
    if (mode === 'cache') return 'cache 命中';
    return '未找到锚点, 展示全图';
  })();

  return (
    <div style={{ height: '100%', minHeight: 0, display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
      <div style={{
        padding: '8px 16px', borderBottom: '1px solid var(--line)',
        display: 'flex', alignItems: 'center', gap: 12, flexShrink: 0, fontSize: 12,
      }}>
        <Text strong>{factorCode}</Text>
        <Text type="secondary">数据拓扑 (raw → matrix → cache)</Text>
        <Text type="secondary" style={{ marginLeft: 'auto', fontSize: 11 }}>
          {summary}
        </Text>
      </div>
      <div style={{ flex: 1, display: 'flex', flexDirection: 'column', minHeight: 0, overflow: 'hidden' }}>
        {ready && rawData!.items.length === 0 ? (
          <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
            <Empty description="无数据源" />
          </div>
        ) : (
          <DataTopologyCanvas
            rawItems={rawData?.items || []}
            matrixItems={matrixData?.items || []}
            cacheItems={effectiveCacheItems}
            loading={loading}
            initialAnchorId={lockedIds[0] ?? null}
            defaultFilterMode={lockedIds.length > 0}
            lockedAnchorIds={lockedIds}
            onNodeAction={(n) => setDrawerNode(n)}
          />
        )}
      </div>

      <NodeDrawer
        node={drawerNode}
        onClose={() => setDrawerNode(null)}
      />
    </div>
  );
};

export default FactorDataTopology;
