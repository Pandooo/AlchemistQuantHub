/**
 * FactorDataTopology — 因子页"数据拓扑"子菜单
 *
 * 复用 shared/DataTopology/DataTopologyCanvas (与 data·视图 同款), 默认锚定到当前因子的 cache 节点
 * 并自动开启 BFS 过滤, 只显示与该因子有依赖关系的 raw / matrix / cache 节点. 不接 NodeDrawer —
 * 节点只做选中淡化, 不弹框 (按用户预期: 因子页只看上下游关系, 不需要在画布上做数据预览).
 */
import React from 'react';
import { Spin, Empty, Typography } from 'antd';
import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '../../../api/client';
import DataTopologyCanvas from '../../../components/shared/DataTopology/DataTopologyCanvas';
import type { MatrixItem, CacheFactorItem, RawSourceItem } from '../../../components/shared/DataTopology/types';

const { Text } = Typography;

interface Props {
  factorName: string;  // catalog 中的 lower-case name (= cache 目录名)
  factorCode: string;  // 大写 code, 仅展示
}

const FactorDataTopology: React.FC<Props> = ({ factorName, factorCode }) => {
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

  if (loading && !ready) {
    return (
      <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
        <Spin tip="加载拓扑..." size="large" />
      </div>
    );
  }

  const cacheHit = cacheData?.items.some((c) => c.factor_name === factorName);
  const anchorId = cacheHit ? `cache:${factorName}` : null;

  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column' }}>
      <div style={{
        padding: '8px 16px', borderBottom: '1px solid var(--line)',
        display: 'flex', alignItems: 'center', gap: 12, flexShrink: 0, fontSize: 12,
      }}>
        <Text strong>{factorCode}</Text>
        <Text type="secondary">数据拓扑 (raw → matrix → cache)</Text>
        {!anchorId && (
          <Text type="warning" style={{ marginLeft: 'auto', fontSize: 11 }}>
            未找到 cache:{factorName}, 展示全图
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
            cacheItems={cacheData?.items || []}
            loading={loading}
            initialAnchorId={anchorId}
            defaultFilterMode={!!anchorId}
          />
        )}
      </div>
    </div>
  );
};

export default FactorDataTopology;
