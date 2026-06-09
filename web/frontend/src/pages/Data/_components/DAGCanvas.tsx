/**
 * DAGCanvas — 数据·视图 顶层集成层
 *
 * 拉三个 API + 渲染共享的 DataTopologyCanvas + 业务弹框 (NodeDrawer / DataPreviewPanel).
 * 通用渲染/布局/搜索/过滤 全部在 shared/DataTopology/DataTopologyCanvas.
 *
 * 智能定位 (AI 辅助): 工具栏右侧"智能定位"按钮 → 弹 Modal 输入数据问题 →
 * POST /api/data/locate-hint (sonnet) → 拿到 (target_kind, target_name, column) →
 *   1. lockedAnchorIds 锁定该节点的 BFS 子图
 *   2. 自动打开 NodeDrawer (右侧详情)
 *   3. 自动打开 DataPreviewPanel (底部时序), 预选目标列
 * 通过 Modal 里"清除定位"回到全图。
 */
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Alert, Button, Form, Input, Modal, Space, Spin, Tag, Tooltip, Typography, message,
} from 'antd';
import { BulbOutlined, CloseCircleOutlined, ThunderboltOutlined } from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import { useSearchParams } from 'react-router-dom';
import type { Node } from '@xyflow/react';
import { apiFetch, ApiError } from '../../../api/client';
import AgentEngineSelect, { useAgentEngine } from '../../../components/shared/AgentEngineSelect';
import DataTopologyCanvas from '../../../components/shared/DataTopology/DataTopologyCanvas';
import type {
  MatrixItem, CacheFactorItem, RawSourceItem,
} from '../../../components/shared/DataTopology/types';
import NodeDrawer from '../../../components/shared/DataTopology/NodeDrawer';
import DataPreviewPanel from './DataPreviewPanel';

const { Text } = Typography;
const { TextArea } = Input;

type LocateKind = 'matrix' | 'raw_dataset' | 'cache';

interface LocateCandidate {
  kind: LocateKind;
  name: string;
}

interface LocateHintResponse {
  hint_id: string;
  problem: string;
  target_kind: LocateKind | null;
  target_name: string | null;
  column: string | null;
  asset_codes: string[];
  date_range: { from?: string; to?: string } | null;
  rationale: string;
  llm_ok: boolean;
  model: string;
}

/** 把 (kind, name) 还原成 ReactFlow Node 对象, 形态对齐 buildGraph 的 data 字段,
 *  供 NodeDrawer / DataPreviewPanel 直接消费, 避免再去 graph 里反查。 */
function buildSyntheticNode(
  kind: LocateKind,
  name: string,
  rawItems: RawSourceItem[],
  matrixItems: MatrixItem[],
  cacheItems: CacheFactorItem[],
): Node | null {
  if (kind === 'matrix') {
    const m = matrixItems.find((it) => it.name === name);
    if (!m) return null;
    return {
      id: `matrix:${m.name}`,
      type: 'matrix',
      position: { x: 0, y: 0 },
      data: {
        kind: 'matrix',
        label: m.name,
        source: m.source,
        frequency: m.frequency,
        size_mb: m.size_mb,
        mtime: m.mtime,
        matrix: m,
        matrixClass: m.matrix_class || 'raw_direct',
      },
    } as Node;
  }
  if (kind === 'raw_dataset') {
    // name 形如 "ricequant/cn_cs_adj_factor"
    const [srcName, ...rest] = name.split('/');
    const dsName = rest.join('/');
    const src = rawItems.find((s) => s.source === srcName);
    if (!src) return null;
    const ds = src.datasets.find((d) => d.name === dsName);
    if (!ds) return null;
    return {
      id: `raw_ds:${srcName}/${dsName}`,
      type: 'raw',
      position: { x: 0, y: 0 },
      data: {
        kind: 'raw_dataset',
        source: srcName,
        datasetName: dsName,
        label: dsName,
        sublabel: ds.title,
        mtime: ds.mtime,
        rawDataset: ds,
      },
    } as Node;
  }
  if (kind === 'cache') {
    const c = cacheItems.find((it) => it.factor_name === name);
    if (!c) return null;
    return {
      id: `cache:${c.factor_name}`,
      type: 'cache',
      position: { x: 0, y: 0 },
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
    } as Node;
  }
  return null;
}

const DAGCanvas: React.FC = () => {
  const [drawerNode, setDrawerNode] = useState<Node | null>(null);
  const [previewNode, setPreviewNode] = useState<Node | null>(null);

  // ─── AI 智能定位 state ───
  const [modalOpen, setModalOpen] = useState(false);
  const [problemText, setProblemText] = useState('');
  const [hintLoading, setHintLoading] = useState(false);
  const [hint, setHint] = useState<LocateHintResponse | null>(null);
  const [aiLockedAnchors, setAiLockedAnchors] = useState<string[] | undefined>(undefined);
  const [aiInitialCol, setAiInitialCol] = useState<string | undefined>(undefined);
  const [aiToken, setAiToken] = useState<string>('');
  const { engine: agentEngine, setEngine: setAgentEngine, options: agentOptions } = useAgentEngine();

  // URL ?hint=<md5_12> 持久化 — 刷新页面可恢复上次定位
  const [searchParams, setSearchParams] = useSearchParams();
  const urlHintId = searchParams.get('hint') || '';
  const restoredRef = useRef<string>('');  // 已恢复过的 hint_id, 避免重复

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

  const allCandidates = useMemo<LocateCandidate[]>(() => {
    const out: LocateCandidate[] = [];
    (matrixData?.items || []).forEach((m) => out.push({ kind: 'matrix', name: m.name }));
    (rawData?.items || []).forEach((s) =>
      s.datasets.forEach((d) => out.push({ kind: 'raw_dataset', name: `${s.source}/${d.name}` })),
    );
    (cacheData?.items || []).forEach((c) => out.push({ kind: 'cache', name: c.factor_name }));
    return out;
  }, [matrixData, rawData, cacheData]);

  // 把 hint 应用到画布: 锁 BFS + 开抽屉/预览 + 注入 initialCol; 可选写 URL.
  const applyHintObj = useCallback(
    (h: LocateHintResponse, syncUrl: boolean) => {
      if (!h.target_kind || !h.target_name || !ready) return false;
      const syntheticNode = buildSyntheticNode(
        h.target_kind,
        h.target_name,
        rawData!.items,
        matrixData!.items,
        cacheData!.items,
      );
      if (!syntheticNode) {
        message.error(`节点 ${h.target_name} 未在当前拓扑找到 (可能元数据已过期)`);
        return false;
      }
      setAiLockedAnchors([syntheticNode.id]);
      setDrawerNode(syntheticNode);
      setPreviewNode(syntheticNode);
      setAiInitialCol(h.column || undefined);
      setAiToken(h.hint_id || String(Date.now()));
      if (syncUrl && h.hint_id) {
        // 用 functional update + only-change-if-different, 避免 URL 抖动
        setSearchParams(
          (prev) => {
            if (prev.get('hint') === h.hint_id) return prev;
            const next = new URLSearchParams(prev);
            next.set('hint', h.hint_id);
            return next;
          },
          { replace: true },
        );
      }
      return true;
    },
    [ready, rawData, matrixData, cacheData, setSearchParams],
  );

  const submitLocate = async () => {
    if (!problemText.trim()) {
      message.warning('请填写数据问题描述');
      return;
    }
    setHintLoading(true);
    setHint(null);
    try {
      const resp = await apiFetch<LocateHintResponse>('/data/locate-hint', {
        method: 'POST',
        body: JSON.stringify({ problem: problemText, candidates: allCandidates, agent: agentEngine }),
      });
      setHint(resp);
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      message.error(`定位失败: ${msg}`);
    } finally {
      setHintLoading(false);
    }
  };

  const applyHint = () => {
    if (!hint) return;
    if (applyHintObj(hint, true)) {
      setModalOpen(false);
    }
  };

  const clearLocate = () => {
    setAiLockedAnchors(undefined);
    setAiInitialCol(undefined);
    setHint(null);
    setProblemText('');
    setDrawerNode(null);
    setPreviewNode(null);
    restoredRef.current = '';
    setSearchParams(
      (prev) => {
        if (!prev.get('hint')) return prev;
        const next = new URLSearchParams(prev);
        next.delete('hint');
        return next;
      },
      { replace: true },
    );
  };

  // URL 含 ?hint=<id> 且 graph 数据就绪 → 调 GET 取回 → 自动 apply
  // restoredRef 防同 id 重复触发; ready 变化后才尝试 (因 applyHintObj 依赖 graph items)
  useEffect(() => {
    if (!urlHintId || !ready) return;
    if (restoredRef.current === urlHintId) return;
    restoredRef.current = urlHintId;
    (async () => {
      try {
        const resp = await apiFetch<LocateHintResponse>(`/data/locate-hint/${urlHintId}`);
        setHint(resp);
        setProblemText(resp.problem || '');
        const ok = applyHintObj(resp, false);
        if (!ok) {
          message.warning(`已恢复 hint ${urlHintId} 但节点不在当前拓扑`);
        }
      } catch (err) {
        // 后端 LRU 已淘汰 / 重启: 静默清掉 URL param, 不打扰用户
        if (err instanceof ApiError && err.status === 404) {
          setSearchParams(
            (prev) => {
              const next = new URLSearchParams(prev);
              next.delete('hint');
              return next;
            },
            { replace: true },
          );
        } else {
          const msg = err instanceof Error ? err.message : String(err);
          message.error(`恢复 hint 失败: ${msg}`);
        }
      }
    })();
  }, [urlHintId, ready, applyHintObj, setSearchParams]);

  if (loading && !ready) {
    return (
      <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
        <Spin tip="加载数据拓扑..." size="large" />
      </div>
    );
  }

  const locateButton = (
    <Tooltip title={aiLockedAnchors?.length ? '当前已 AI 定位, 点击重新打开 Modal' : '智能定位: 用自然语言描述数据问题, AI 自动定位节点'}>
      <Button
        size="small"
        type={aiLockedAnchors?.length ? 'primary' : 'default'}
        icon={<BulbOutlined />}
        onClick={() => setModalOpen(true)}
      >
        智能定位
      </Button>
    </Tooltip>
  );

  return (
    <div style={{ flex: 1, display: 'flex', flexDirection: 'column', minHeight: 0, position: 'relative' }}>
      <DataTopologyCanvas
        rawItems={rawData?.items || []}
        matrixItems={matrixData?.items || []}
        cacheItems={cacheData?.items || []}
        loading={loading}
        onNodeAction={(n) => setDrawerNode(n)}
        lockedAnchorIds={aiLockedAnchors}
        toolbarExtra={locateButton}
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
        initialColumn={aiInitialCol}
        initialToken={aiToken}
      />

      <Modal
        title={
          <Space>
            <ThunderboltOutlined style={{ color: 'var(--accent)' }} />
            <span>智能定位</span>
            <Text type="secondary" style={{ fontSize: 12, fontWeight: 'normal' }}>
              (Agent 协助你从拓扑中定位异常数据节点)
            </Text>
            {hint?.hint_id && (
              <Tag color="cyan" style={{ fontFamily: 'var(--font-mono)', fontSize: 11 }}>
                #{hint.hint_id}
              </Tag>
            )}
          </Space>
        }
        open={modalOpen}
        onCancel={() => setModalOpen(false)}
        width={720}
        footer={null}
        destroyOnHidden={false}
      >
        <Form layout="vertical">
          <Form.Item
            label="数据问题描述"
            tooltip="把你遇到的异常、可疑现象贴进来, AI 会从候选节点中挑出最相关的一个"
          >
            <TextArea
              value={problemText}
              onChange={(e) => setProblemText(e.target.value)}
              autoSize={{ minRows: 6, maxRows: 16 }}
              placeholder={'例: 600603.SH 在 2017-09-27 的 ricequant 复权因子突变 +7522%, 怀疑 raw 拉取起点截断导致历史复权事件丢失 ...'}
              style={{ fontSize: 12 }}
            />
          </Form.Item>

          <Space style={{ marginBottom: 12 }}>
            <AgentEngineSelect
              value={agentEngine}
              onChange={setAgentEngine}
              options={agentOptions}
              disabled={hintLoading}
            />
            <Button type="primary" loading={hintLoading} onClick={submitLocate}>
              提交给 AI 定位
            </Button>
            {aiLockedAnchors?.length ? (
              <Button danger icon={<CloseCircleOutlined />} onClick={clearLocate}>
                清除当前定位
              </Button>
            ) : null}
            <Text type="secondary" style={{ fontSize: 11 }}>
              候选总数 {allCandidates.length}
            </Text>
          </Space>

          {hintLoading && (
            <div style={{ textAlign: 'center', padding: 24 }}>
              <Spin tip="sonnet 正在分析..." />
            </div>
          )}

          {hint && !hintLoading && (
            <div
              style={{
                border: '1px solid var(--line)',
                borderRadius: 6,
                padding: 12,
                background: 'var(--surface-subtle)',
              }}
            >
              {hint.target_kind && hint.target_name ? (
                <>
                  <div style={{ marginBottom: 8 }}>
                    <Tag color="blue">{hint.target_kind}</Tag>
                    <Text code style={{ fontSize: 12 }}>{hint.target_name}</Text>
                    {hint.column && (
                      <Tag color="purple" style={{ marginLeft: 8 }}>
                        列 / 资产: <Text code style={{ fontSize: 11 }}>{hint.column}</Text>
                      </Tag>
                    )}
                  </div>
                  {(hint.asset_codes?.length ?? 0) > 0 && (
                    <div style={{ marginBottom: 6 }}>
                      <Text type="secondary" style={{ fontSize: 11 }}>asset_codes:</Text>{' '}
                      {hint.asset_codes.map((a) => (
                        <Tag key={a} style={{ fontSize: 10 }}>{a}</Tag>
                      ))}
                    </div>
                  )}
                  {hint.date_range && (
                    <div style={{ marginBottom: 6 }}>
                      <Text type="secondary" style={{ fontSize: 11 }}>date_range:</Text>{' '}
                      <Text code style={{ fontSize: 11 }}>
                        {hint.date_range.from || '?'} ~ {hint.date_range.to || '?'}
                      </Text>
                    </div>
                  )}
                  <div style={{ marginTop: 6 }}>
                    <Text type="secondary" style={{ fontSize: 11 }}>
                      {hint.llm_ok ? `${hint.model}: ` : '(回退) '}{hint.rationale}
                    </Text>
                  </div>
                  {!hint.llm_ok && (
                    <Alert
                      type="warning"
                      showIcon
                      style={{ marginTop: 8, padding: '4px 8px' }}
                      message={<Text style={{ fontSize: 11 }}>sonnet 不可用, 已按关键词回退, 请人工核对节点名</Text>}
                    />
                  )}
                  <Space style={{ marginTop: 12 }}>
                    <Button type="primary" onClick={applyHint}>
                      应用 (锁定 BFS + 打开详情 + 时序图)
                    </Button>
                    <Button onClick={() => { setHint(null); }}>重新输入</Button>
                  </Space>
                </>
              ) : (
                <Alert
                  type="warning"
                  showIcon
                  message="AI 未能在候选节点中匹配到目标 — 请尝试在描述中加入具体的 matrix 名 / source 名 / 字段名"
                />
              )}
            </div>
          )}
        </Form>
      </Modal>
    </div>
  );
};

export default DAGCanvas;
