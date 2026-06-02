import React, { useEffect, useMemo, useState } from 'react';
import { Select, Typography, Spin, Empty, Button, Space, Tag, Tooltip } from 'antd';
import { CloseOutlined, ReloadOutlined, LineChartOutlined } from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import { apiFetch, ApiError } from '../../../api/client';
import { ChartRenderer } from '../../../components/chart/ChartRenderer';
import type { Node } from '@xyflow/react';

/** 从 ApiError.message (FastAPI 抛 {"detail": "..."} JSON 字符串) 中抓 detail.
 *  非 JSON 或非 ApiError 时回落到原 message. 用于 react-query error 友好渲染. */
function parseApiErrorDetail(err: unknown): string {
  if (!(err instanceof Error)) return '请求失败';
  if (err instanceof ApiError) {
    try {
      const obj = JSON.parse(err.message);
      if (obj && typeof obj.detail === 'string') return obj.detail;
    } catch { /* fallthrough */ }
  }
  return err.message || '请求失败';
}

const { Text } = Typography;

type Kind = 'raw_dataset' | 'matrix' | 'cache';

interface Props {
  node: Node | null;
  onClose: () => void;
  /** AI 智能定位命中后预选的列 (matrix) / 主筛选值 (raw_dataset O 值);
   *  由 caller 在 node 切换时一并设置, useEffect 注入到内部 state. */
  initialColumn?: string;
  /** raw_dataset 专用 — 主筛选列名 (O 列); 不传则保留 schema 默认 */
  initialOCol?: string;
  /** 节点切换识别 token — 同一 node 多次点击"应用"也要重新注入 initial 值 */
  initialToken?: string;
}

interface RawSchema {
  source: string;
  dataset: string;
  columns: { name: string; dtype: string; kind: 'time' | 'key' | 'value' | 'other' }[];
  time_candidates: string[];
  key_candidates: string[];
  value_candidates: string[];
  files: string[];
  sample_file: string;
}

interface DistinctResp { items: string[]; truncated: boolean }
interface SeriesResp {
  points: [number, number | null][];
  count: number;
  total?: number;
  col?: string;
  x_name?: string;
}
interface MatrixColumnItem { code: string; label: string }
interface MatrixColsResp { items: MatrixColumnItem[]; total: number; truncated: boolean; index_cols: string[]; label_kind: string }

/** A 股代码后缀风格归一: AI / 米筐 SDK 用 .XSHG/.XSHE, 标准化 / 聚源 / 万得用 .SH/.SZ,
 *  雅虎用 .SS. 同一只股票 6 位核心一致, 把所有常见变体都生成出来, 让 matrix 列匹配
 *  / raw distinct ensure 都能至少命中一种. 非 A 股代码 (6 位以外) 原样返回. */
function normalizeAssetCodeCandidates(code: string): string[] {
  if (!code) return [];
  const out = new Set<string>([code]);
  const m = code.match(/^(\d{6})(\..+)?$/);
  if (m) {
    const core = m[1];
    out.add(core);
    out.add(`${core}.SH`);
    out.add(`${core}.SZ`);
    out.add(`${core}.XSHG`);
    out.add(`${core}.XSHE`);
    out.add(`${core}.SS`);
  }
  return [...out];
}

/** 从代码中提取 6 位核心 (无后缀), 用于 matrix columns 接口的 q 搜索 (子串匹配),
 *  比传整个 '600603.XSHG' 更稳 (后端不会因后缀不一致 miss). */
function extractCoreCode(code: string): string {
  const m = code.match(/^(\d{6})(\..+)?$/);
  return m ? m[1] : code;
}

/** Select 下拉 / 浮层等 popup 元素的统一 zIndex — 必须高于 antd Drawer (默认 1000)
 *  + 预览面板自身 (1100), 否则会被遮挡 */
const POPUP_Z = 1500;

/** 图表 viz: legend 与 rangeSelector 共用顶部行, 图例左侧、日期选择右侧 */
const VIZ_CODE = `
return {
  title: { text: result.title || '', margin: 0, style: { fontSize: '12px' } },
  chart: { spacingTop: 4, marginTop: 32 },
  series: [{
    type: 'line',
    name: result.seriesName || 'value',
    data: result.points || [],
    tooltip: { valueDecimals: 4 },
  }],
  xAxis: { type: 'datetime' },
  yAxis: { title: { text: '' }, opposite: false },
  legend: {
    enabled: true,
    floating: true,
    align: 'left',
    verticalAlign: 'top',
    layout: 'horizontal',
    alignColumns: false,
    x: 0,
    y: 0,
    maxWidth: '58%',
    maxHeight: 24,
    itemStyle: { fontSize: '11px', textOverflow: 'ellipsis' },
    padding: 0,
    margin: 0,
    itemDistance: 8,
    symbolWidth: 12,
  },
  rangeSelector: {
    inputEnabled: false,
    buttonPosition: { align: 'right', y: 0 },
    y: 0,
  },
  navigator: { enabled: true, height: 22, margin: 2 },
  scrollbar: { enabled: false },
};
`;

// ─── Raw 预览 ───
const RawDatasetPreview: React.FC<{
  source: string;
  dataset: string;
  initialOCol?: string;
  initialOVal?: string;
  initialToken?: string;
}> = ({ source, dataset, initialOCol, initialOVal, initialToken }) => {
  const { data: schema, isLoading: schemaLoading } = useQuery({
    queryKey: ['data-raw-schema', source, dataset],
    queryFn: () => apiFetch<RawSchema>(`/data/raw/${source}/${encodeURIComponent(dataset)}/schema`),
  });

  const [tCol, setTCol] = useState<string>('');
  const [vCol, setVCol] = useState<string>('');
  const [oCol, setOCol] = useState<string>('');
  const [oVal, setOVal] = useState<string>('');
  const [iCol, setICol] = useState<string | undefined>(undefined);
  const [iVal, setIVal] = useState<string | undefined>(undefined);

  // 默认选择
  useEffect(() => {
    if (!schema) return;
    setTCol((prev) => prev || schema.time_candidates[0] || '');
    setVCol((prev) => prev || schema.value_candidates[0] || '');
    setOCol((prev) => prev || schema.key_candidates[0] || '');
    setOVal('');
    setICol(undefined);
    setIVal(undefined);
  }, [schema]);

  // initialOVal 的多变体清单 — 不同 raw 源 secu_code 用 .SH/.SZ, AI 可能返回
  // 米筐风格 .XSHG, 把所有变体作为 ensure 一起塞, 后端任一命中都会 prepend
  const initialOValVariants = useMemo(
    () => (initialOVal ? normalizeAssetCodeCandidates(initialOVal) : []),
    [initialOVal],
  );

  // O 列 distinct 候选 — ensure 穿透 limit, 避免 AI 推荐值不在前 500 时 Select 空白
  const { data: oOptions, isLoading: oLoading } = useQuery({
    queryKey: ['data-raw-distinct', source, dataset, oCol, initialOValVariants.join(',')],
    queryFn: () => {
      const p = new URLSearchParams({ col: oCol, limit: '500' });
      if (initialOValVariants.length) p.set('ensure', initialOValVariants.join(','));
      return apiFetch<DistinctResp>(
        `/data/raw/${source}/${encodeURIComponent(dataset)}/distinct?${p.toString()}`,
      );
    },
    enabled: !!oCol,
  });

  // AI 智能定位注入: schema 就绪后写 oCol; oVal 等 oOptions 到达后选第一个命中
  // 的多变体 (后缀风格 .XSHG / .SH / .SZ ... 取决于 raw 源), oOptions 都不含
  // 时回落到原始 initialOVal (Select 仍会通过 fallback prepend 显示)
  useEffect(() => {
    if (!schema) return;
    if (initialOCol && schema.key_candidates.includes(initialOCol)) {
      setOCol(initialOCol);
    }
    if (!initialOVal) return;
    const items = oOptions?.items || [];
    const hit = initialOValVariants.find((v) => items.includes(v)) ?? initialOVal;
    setOVal(hit);
  }, [schema, initialOCol, initialOVal, initialOValVariants, initialToken, oOptions]);

  // I 列 distinct (基于 O 选定后再筛, 避免笛卡尔)
  const { data: iOptions, isLoading: iLoading } = useQuery({
    queryKey: ['data-raw-distinct-i', source, dataset, iCol, oCol, oVal],
    queryFn: () => apiFetch<DistinctResp>(
      `/data/raw/${source}/${encodeURIComponent(dataset)}/distinct?col=${encodeURIComponent(iCol!)}`
      + (oCol && oVal ? `&filter_col=${encodeURIComponent(oCol)}&filter_val=${encodeURIComponent(oVal)}` : '')
      + '&limit=200',
    ),
    enabled: !!iCol,
  });

  const seriesEnabled = !!(tCol && vCol && oCol && oVal);
  const seriesUrl = useMemo(() => {
    if (!seriesEnabled) return '';
    const p = new URLSearchParams({ t_col: tCol, v_col: vCol, o_col: oCol, o_val: oVal, max_points: '5000' });
    if (iCol && iVal) { p.set('i_col', iCol); p.set('i_val', iVal); }
    return `/data/raw/${source}/${encodeURIComponent(dataset)}/series?${p.toString()}`;
  }, [source, dataset, tCol, vCol, oCol, oVal, iCol, iVal, seriesEnabled]);

  const { data: series, isFetching: seriesFetching, refetch, error: seriesError } = useQuery({
    queryKey: ['data-raw-series', seriesUrl],
    queryFn: () => apiFetch<SeriesResp>(seriesUrl),
    enabled: !!seriesUrl,
    retry: false,
  });

  const result = useMemo(() => {
    if (!series) return null;
    const title = `${dataset} · ${oCol}=${oVal}${iCol && iVal ? ` · ${iCol}=${iVal}` : ''}`;
    return { title, seriesName: vCol, points: series.points };
  }, [series, dataset, vCol, oCol, oVal, iCol, iVal]);

  if (schemaLoading) return <div style={{ padding: 24, textAlign: 'center' }}><Spin /></div>;
  if (!schema) return <Empty description="数据集 schema 读取失败" />;

  return (
    <div style={{ display: 'flex', height: '100%', overflow: 'hidden' }}>
      {/* 左：控件 */}
      <div style={{ width: 280, minWidth: 280, padding: 12, borderRight: '1px solid var(--line)', overflow: 'auto', background: 'var(--bg-sidebar)' }}>
        <Text strong style={{ fontSize: 12, color: 'var(--muted)' }}>字段选择</Text>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10, marginTop: 10 }}>
          <FieldRow label="T (时间轴)">
            <Select size="small" value={tCol} onChange={setTCol} style={{ width: '100%' }}
                    popupStyle={{ zIndex: POPUP_Z }}
                    options={[...schema.time_candidates, ...schema.key_candidates].map((c) => ({ value: c, label: c }))} />
          </FieldRow>
          <FieldRow label="V (数值列)">
            <Select size="small" value={vCol} onChange={setVCol} style={{ width: '100%' }}
                    popupStyle={{ zIndex: POPUP_Z }}
                    options={schema.value_candidates.map((c) => ({ value: c, label: c }))} />
          </FieldRow>
          <FieldRow label="O 列 (主筛选)">
            <Select size="small" value={oCol} onChange={(v) => { setOCol(v); setOVal(''); }} style={{ width: '100%' }}
                    popupStyle={{ zIndex: POPUP_Z }}
                    options={schema.key_candidates.map((c) => ({ value: c, label: c }))} />
          </FieldRow>
          <FieldRow label="O 值">
            <Select
              size="small"
              value={oVal || undefined}
              onChange={setOVal}
              showSearch
              placeholder={oLoading ? '加载...' : `选择 ${oCol}`}
              style={{ width: '100%' }}
              popupStyle={{ zIndex: POPUP_Z }}
              options={(() => {
                const items = oOptions?.items || [];
                // 若当前 oVal 不在 options 里 (AI 注入 + ensure 未命中), 头部插占位让 Select 可显示
                if (oVal && !items.includes(oVal)) {
                  return [{ value: oVal, label: `${oVal} (AI 推荐)` }, ...items.map((v) => ({ value: v, label: v }))];
                }
                return items.map((v) => ({ value: v, label: v }));
              })()}
              notFoundContent={oLoading ? <Spin size="small" /> : '无候选'}
              optionFilterProp="label"
            />
            {oOptions?.truncated && <Text type="warning" style={{ fontSize: 10 }}>candidates ≤500 截断</Text>}
          </FieldRow>
          <FieldRow label="I 列 (次筛选, 可选)">
            <Select
              size="small"
              allowClear
              value={iCol}
              onChange={(v) => { setICol(v); setIVal(undefined); }}
              style={{ width: '100%' }}
              popupStyle={{ zIndex: POPUP_Z }}
              placeholder="不限"
              options={schema.key_candidates.filter((c) => c !== oCol).map((c) => ({ value: c, label: c }))}
            />
          </FieldRow>
          {iCol && (
            <FieldRow label="I 值">
              <Select
                size="small"
                allowClear
                value={iVal}
                onChange={setIVal}
                showSearch
                placeholder={iLoading ? '加载...' : `选择 ${iCol}`}
                style={{ width: '100%' }}
                popupStyle={{ zIndex: POPUP_Z }}
                options={(iOptions?.items || []).map((v) => ({ value: v, label: v }))}
                optionFilterProp="label"
              />
            </FieldRow>
          )}
        </div>
        <div style={{ marginTop: 12, display: 'flex', gap: 6 }}>
          <Button size="small" icon={<ReloadOutlined />} onClick={() => refetch()} disabled={!seriesEnabled} loading={seriesFetching}>
            刷新
          </Button>
          {series && (
            <Tag style={{ fontSize: 10 }}>{series.count}/{series.total ?? series.count} pts</Tag>
          )}
        </div>
      </div>

      {/* 右：图表 */}
      <div style={{ flex: 1, minWidth: 0, padding: 4 }}>
        {!seriesEnabled ? (
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100%', color: 'var(--muted)', fontSize: 12 }}>
            选择 T / V / O / O 值 后自动加载
          </div>
        ) : seriesFetching && !series ? (
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100%' }}><Spin /></div>
        ) : seriesError ? (
          <Empty
            description={
              <span style={{ fontSize: 12, color: 'var(--muted)' }}>
                {parseApiErrorDetail(seriesError)}
              </span>
            }
            style={{ marginTop: 40 }}
          />
        ) : result ? (
          <ChartRenderer vizCode={VIZ_CODE} renderType="highstock" result={result as unknown as Record<string, unknown>} />
        ) : (
          <Empty description="无数据" style={{ marginTop: 40 }} />
        )}
      </div>
    </div>
  );
};

// ─── Matrix 预览 ───
const MatrixPreview: React.FC<{
  name: string;
  initialCol?: string;
  initialToken?: string;
}> = ({ name, initialCol, initialToken }) => {
  const [col, setCol] = useState<string>('');
  const [searchQ, setSearchQ] = useState<string>('');

  const { data: cols, isLoading: colsLoading } = useQuery({
    queryKey: ['data-matrix-cols', name, searchQ],
    queryFn: () => apiFetch<MatrixColsResp>(
      `/data/matrix/${encodeURIComponent(name)}/columns?limit=500${searchQ ? `&q=${encodeURIComponent(searchQ)}` : ''}`,
    ),
  });

  // 默认选首列 — 仅在无 initialCol (即非 AI 注入场景) 时生效, 避免抢跑导致
  // 用户先看到首列被选一帧再切到 AI 目标列
  useEffect(() => {
    if (initialCol) return;
    if (cols && cols.items.length > 0 && !col) {
      setCol(cols.items[0].code);
    }
  }, [cols, col, initialCol]);

  // AI 智能定位注入: 把 initialCol 按 A 股代码后缀风格生成多变体, 任一命中即切.
  // 后缀风格 (.XSHG vs .SH) 在数据源间不一致, 直接相等匹配会漏.
  // 未命中时用核心代码 (6 位无后缀) 触发后端 q 子串搜索, 比传完整带后缀 ID 更稳.
  useEffect(() => {
    if (!initialCol) return;
    const variants = normalizeAssetCodeCandidates(initialCol);
    const variantSet = new Set(variants);
    const hit = cols?.items.find((it) => variantSet.has(it.code));
    if (hit) {
      setCol(hit.code);
      return;
    }
    const core = extractCoreCode(initialCol);
    if (searchQ !== core) setSearchQ(core);
    // initialToken 变化即使 initialCol 不变也强制再走一次 (用户重复 apply)
  }, [initialCol, initialToken, cols, searchQ]);

  const { data: series, isFetching, refetch, error: seriesError } = useQuery({
    queryKey: ['data-matrix-series', name, col],
    queryFn: () => apiFetch<SeriesResp>(
      `/data/matrix/${encodeURIComponent(name)}/series?col=${encodeURIComponent(col)}&max_points=5000`,
    ),
    enabled: !!col,
    retry: false,  // 404 (列不存在) / 400 (读取失败) 都是确定性错误, 重试无意义
  });

  // 当前选中列的中文 label (如果存在)
  const colLabel = useMemo(() => {
    const hit = cols?.items.find((it) => it.code === col);
    return hit?.label && hit.label !== hit.code ? hit.label : '';
  }, [cols, col]);

  const result = useMemo(() => {
    if (!series) return null;
    const display = colLabel ? `${col} ${colLabel}` : col;
    return { title: `${name} · ${display}`, seriesName: display, points: series.points };
  }, [series, name, col, colLabel]);

  return (
    <div style={{ display: 'flex', height: '100%', overflow: 'hidden' }}>
      {/* 左：控件 */}
      <div style={{ width: 280, minWidth: 280, padding: 12, borderRight: '1px solid var(--line)', overflow: 'auto', background: 'var(--bg-sidebar)' }}>
        <Text strong style={{ fontSize: 12, color: 'var(--muted)' }}>
          列选择 {cols?.label_kind && <Tag style={{ fontSize: 9, marginLeft: 4 }} color="cyan">{cols.label_kind}</Tag>}
        </Text>
        <div style={{ marginTop: 10 }}>
          <Select
            size="small"
            showSearch
            value={col || undefined}
            onChange={setCol}
            onSearch={setSearchQ}
            filterOption={false}
            style={{ width: '100%' }}
            popupStyle={{ zIndex: POPUP_Z }}
            placeholder={colsLoading ? '加载...' : '搜索代码 / 中文名'}
            options={(() => {
              const items = cols?.items || [];
              const base = items.map((it) => ({
                value: it.code,
                label: (
                  <span>
                    <span style={{ fontFamily: 'var(--font-mono)' }}>{it.code}</span>
                    {it.label && it.label !== it.code && (
                      <span style={{ marginLeft: 6, color: 'var(--muted)' }}>{it.label}</span>
                    )}
                  </span>
                ),
              }));
              // cols query 切换 / 加载中时, options 短暂为空, 给 col 加 fallback 显示
              if (col && !items.find((it) => it.code === col)) {
                return [
                  {
                    value: col,
                    label: <span style={{ fontFamily: 'var(--font-mono)' }}>{col}{colsLoading ? ' …' : ''}</span>,
                  },
                  ...base,
                ];
              }
              return base;
            })()}
            notFoundContent={colsLoading ? <Spin size="small" /> : '无匹配'}
          />
          {cols?.truncated && (
            <Text type="warning" style={{ fontSize: 10, display: 'block', marginTop: 4 }}>
              candidates ≤500 截断, 用搜索精确定位
            </Text>
          )}
        </div>
        <div style={{ marginTop: 12, display: 'flex', gap: 6, flexWrap: 'wrap' }}>
          <Button size="small" icon={<ReloadOutlined />} onClick={() => refetch()} disabled={!col} loading={isFetching}>
            刷新
          </Button>
          {series && <Tag style={{ fontSize: 10 }}>{series.count}/{series.total ?? series.count} pts</Tag>}
          {series?.x_name && <Tag style={{ fontSize: 10 }} color="blue">x={series.x_name}</Tag>}
          {colLabel && <Tag style={{ fontSize: 10 }} color="purple">{colLabel}</Tag>}
        </div>
        <Tooltip title="matrix 时序读取使用 biz_date 作为 x 轴 (若为 MultiIndex)">
          <Text type="secondary" style={{ fontSize: 10, marginTop: 8, display: 'block' }}>
            提示：双 index matrix 默认取 biz_date
          </Text>
        </Tooltip>
      </div>

      {/* 右：图表 */}
      <div style={{ flex: 1, minWidth: 0, padding: 4 }}>
        {!col ? (
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100%', color: 'var(--muted)', fontSize: 12 }}>
            选择列后自动加载
          </div>
        ) : isFetching && !series ? (
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100%' }}><Spin /></div>
        ) : seriesError ? (
          <Empty
            description={
              <span style={{ fontSize: 12, color: 'var(--muted)' }}>
                {parseApiErrorDetail(seriesError)}
              </span>
            }
            style={{ marginTop: 40 }}
          />
        ) : result ? (
          <ChartRenderer vizCode={VIZ_CODE} renderType="highstock" result={result as unknown as Record<string, unknown>} />
        ) : (
          <Empty description="无数据" style={{ marginTop: 40 }} />
        )}
      </div>
    </div>
  );
};

// ─── Cache 占位 ───
const CachePreview: React.FC<{ factorName: string }> = ({ factorName }) => (
  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100%', flexDirection: 'column', gap: 8, color: 'var(--muted)' }}>
    <LineChartOutlined style={{ fontSize: 32 }} />
    <Text type="secondary">Cache 因子 <Tag>{factorName}</Tag> 高级图表 — TBD</Text>
    <Text type="secondary" style={{ fontSize: 11 }}>
      (后续接入分层净值 / IC / 覆盖率 / 多空 多 panel 联动)
    </Text>
  </div>
);

// 简洁的字段-控件行
const FieldRow: React.FC<{ label: string; children: React.ReactNode }> = ({ label, children }) => (
  <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
    <Text type="secondary" style={{ fontSize: 11 }}>{label}</Text>
    {children}
  </div>
);

const DataPreviewPanel: React.FC<Props> = ({
  node, onClose, initialColumn, initialOCol, initialToken,
}) => {
  if (!node) return null;
  const data = node.data as { kind?: string; label?: string; source?: string; datasetName?: string; cache?: { factor_name: string } };
  const kind = data.kind as Kind | undefined;

  const supported = kind === 'raw_dataset' || kind === 'matrix' || kind === 'cache';
  if (!supported) return null;

  return (
    <div style={{
      // 绝对定位浮在 DataView 底部, z-index 高于 antd Drawer (默认 1000), 遮挡 Drawer 下边
      position: 'absolute', left: 0, right: 0, bottom: 0,
      borderTop: '2px solid var(--accent, #0958d9)',
      background: 'var(--bg-panel)',
      display: 'flex', flexDirection: 'column',
      height: 380, minHeight: 380, maxHeight: '60%',
      boxShadow: '0 -6px 24px rgba(0,0,0,0.15)',
      zIndex: 1100,
    }}>
      <div style={{
        padding: '6px 12px', borderBottom: '1px solid var(--line)',
        display: 'flex', alignItems: 'center', gap: 10, flexShrink: 0,
      }}>
        <LineChartOutlined style={{ color: 'var(--muted)' }} />
        <Text strong style={{ fontSize: 13 }}>数据预览</Text>
        <Tag style={{ fontSize: 10 }}>{kind}</Tag>
        <Text style={{ fontSize: 12, fontFamily: 'var(--font-mono)' }}>{data.label}</Text>
        <Space style={{ marginLeft: 'auto' }}>
          <Button size="small" type="text" icon={<CloseOutlined />} onClick={onClose} />
        </Space>
      </div>
      <div style={{ flex: 1, minHeight: 0 }}>
        {kind === 'raw_dataset' && data.source && data.datasetName && (
          <RawDatasetPreview
            source={data.source}
            dataset={data.datasetName}
            initialOCol={initialOCol}
            initialOVal={initialColumn}
            initialToken={initialToken}
          />
        )}
        {kind === 'matrix' && data.label && (
          <MatrixPreview
            name={data.label}
            initialCol={initialColumn}
            initialToken={initialToken}
          />
        )}
        {kind === 'cache' && data.cache && <CachePreview factorName={data.cache.factor_name} />}
      </div>
    </div>
  );
};

export default DataPreviewPanel;
