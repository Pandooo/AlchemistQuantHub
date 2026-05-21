/**
 * FactorDataTopology — 因子"数据拓扑"子菜单 (FactorWorkbench / FactorResearch 共用)
 *
 * Standard 模式 (FactorWorkbench): cache:<name> 节点已存在于 /data/cache/factors 返回中,
 *   直接以其为锚点 BFS 过滤.
 *
 * Research 模式 (FactorResearch, research=true): research 因子不在 cache 注册表中, 也不是
 *   matrix. 调用方传入 matrixDeps (factor.py 里 Dependency(...) 解析所得), 本组件在前端
 *   合成一个伪 CacheFactorItem (is_research: true) 注入到 cacheItems, 让 buildGraph 把
 *   研究因子绘成一个虚线轮廓的 cache 节点并与上游 matrix 自然连边. 锚点 cache:<name>,
 *   BFS 上溯到 matrix → raw + 下行到所有"共享 matrix"的 standard cache 因子 (兄弟),
 *   形成"以该研究因子为中心"的子图.
 *
 * 这种方案的好处:
 *   - 完全不需要后端改注册信息或新增 endpoint
 *   - data/view 不传 research 标志, 行为完全不变
 *   - 虚节点只在该研究因子的 tab 内存在, 不污染 standard cache 数据
 */
import React, { useMemo } from 'react';
import { Spin, Empty, Typography } from 'antd';
import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '../../../api/client';
import DataTopologyCanvas from '../../../components/shared/DataTopology/DataTopologyCanvas';
import type { MatrixItem, CacheFactorItem, RawSourceItem } from '../../../components/shared/DataTopology/types';

const { Text } = Typography;

interface Props {
  factorName: string;       // lower-case name (= cache 目录名 / 研究因子目录名)
  factorCode: string;       // 大写 code, 仅展示
  /** factor.py 里 Dependency(...) 解析出的 matrix 名列表 (research 模式必需) */
  matrixDeps?: string[];
  /** 研究模式: 把因子虚拟注入 cacheItems 作为锚点; 默认 false (standard 模式) */
  research?: boolean;
  /** 研究模式下用于上色 + 显示 (standard 模式忽略, 走 cache 真实数据) */
  style?: string;
}

const FactorDataTopology: React.FC<Props> = ({
  factorName, factorCode, matrixDeps = [], research = false, style = 'other',
}) => {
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

  // research 模式: 合成虚节点 + 注入 (仅当真 cache 里没同名才注入, 避免重复)
  const effectiveCacheItems = useMemo<CacheFactorItem[]>(() => {
    if (!ready) return [];
    const items = cacheData!.items;
    if (!research) return items;
    if (items.some((c) => c.factor_name === factorName)) return items;
    const matrixNameSet = new Set(matrixData!.items.map((m) => m.name));
    const validDeps = matrixDeps.filter((d) => matrixNameSet.has(d));
    if (validDeps.length === 0) return items;  // 无可连接的 matrix, 注入了也是孤岛
    const phantom: CacheFactorItem = {
      factor_name: factorName,
      style: style || 'other',
      factor_code: factorCode || factorName.toUpperCase(),
      display_name: factorCode || factorName,
      origin: 'research',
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
    return [phantom, ...items];
  }, [ready, cacheData, matrixData, research, factorName, factorCode, style, matrixDeps]);

  const { anchorId, anchorKind } = useMemo(() => {
    if (!ready) return { anchorId: null as string | null, anchorKind: '' };
    if (effectiveCacheItems.some((c) => c.factor_name === factorName)) {
      return { anchorId: `cache:${factorName}`, anchorKind: research ? 'research' : 'cache' };
    }
    const matrixNames = new Set(matrixData!.items.map((m) => m.name));
    const m = matrixDeps.find((n) => matrixNames.has(n));
    if (m) return { anchorId: `matrix:${m}`, anchorKind: 'matrix' };
    return { anchorId: null, anchorKind: 'none' };
  }, [ready, effectiveCacheItems, matrixData, factorName, matrixDeps, research]);

  if (loading && !ready) {
    return (
      <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
        <Spin tip="加载拓扑..." size="large" />
      </div>
    );
  }

  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column' }}>
      <div style={{
        padding: '8px 16px', borderBottom: '1px solid var(--line)',
        display: 'flex', alignItems: 'center', gap: 12, flexShrink: 0, fontSize: 12,
      }}>
        <Text strong>{factorCode}</Text>
        <Text type="secondary">数据拓扑 (raw → matrix → cache)</Text>
        {anchorKind === 'research' && (
          <Text type="secondary" style={{ marginLeft: 'auto', fontSize: 11 }}>
            研究因子: 虚节点已注入, 锚定到自身
          </Text>
        )}
        {anchorKind === 'matrix' && (
          <Text type="secondary" style={{ marginLeft: 'auto', fontSize: 11 }}>
            cache 未入库且无可连 matrix, 锚定到 matrix 依赖
          </Text>
        )}
        {anchorKind === 'none' && (
          <Text type="warning" style={{ marginLeft: 'auto', fontSize: 11 }}>
            未找到 cache / matrix 锚点, 展示全图
          </Text>
        )}
      </div>
      <div style={{ flex: 1, display: 'flex', flexDirection: 'column', minHeight: 0 }}>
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
            initialAnchorId={anchorId}
            defaultFilterMode={!!anchorId}
            lockedAnchorId={anchorId}
          />
        )}
      </div>
    </div>
  );
};

export default FactorDataTopology;
