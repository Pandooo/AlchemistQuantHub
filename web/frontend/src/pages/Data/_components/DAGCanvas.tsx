/**
 * DAGCanvas — 数据·视图 顶层集成层
 *
 * 拉三个 API + 渲染共享的 DataTopologyCanvas + 业务弹框 (NodeDrawer / DataPreviewPanel).
 * 通用渲染/布局/搜索/过滤 全部在 shared/DataTopology/DataTopologyCanvas.
 */
import React, { useState } from 'react';
import { Spin } from 'antd';
import { useQuery } from '@tanstack/react-query';
import type { Node } from '@xyflow/react';
import { apiFetch } from '../../../api/client';
import DataTopologyCanvas from '../../../components/shared/DataTopology/DataTopologyCanvas';
import type { MatrixItem, CacheFactorItem, RawSourceItem } from '../../../components/shared/DataTopology/types';
import NodeDrawer from '../../../components/shared/DataTopology/NodeDrawer';
import DataPreviewPanel from './DataPreviewPanel';

const DAGCanvas: React.FC = () => {
  const [drawerNode, setDrawerNode] = useState<Node | null>(null);
  const [previewNode, setPreviewNode] = useState<Node | null>(null);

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
        <Spin tip="加载数据拓扑..." size="large" />
      </div>
    );
  }

  return (
    <div style={{ flex: 1, display: 'flex', flexDirection: 'column', minHeight: 0, position: 'relative' }}>
      <DataTopologyCanvas
        rawItems={rawData?.items || []}
        matrixItems={matrixData?.items || []}
        cacheItems={cacheData?.items || []}
        loading={loading}
        onNodeAction={(n) => setDrawerNode(n)}
      />

      <NodeDrawer
        node={drawerNode}
        onClose={() => setDrawerNode(null)}
        onOpenPreview={(n) => setPreviewNode(n)}
        previewActive={!!previewNode && previewNode.id === drawerNode?.id}
      />

      <DataPreviewPanel
        node={previewNode}
        onClose={() => setPreviewNode(null)}
      />
    </div>
  );
};

export default DAGCanvas;
