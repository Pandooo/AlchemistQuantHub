import React, { useState, useCallback, useEffect } from 'react';
import { Tabs, Spin, Empty, Typography, Row, Col } from 'antd';
import { useQuery } from '@tanstack/react-query';
import { apiFetch, apiSSE } from '../../api/client';
import { ChartRenderer } from '../chart/ChartRenderer';
import { ControllerInput, detectDependencies, type Controller } from '../shared/ControllerInput';
import type { RenderType } from '../chart/highstock-defaults';

const { Text } = Typography;

interface TreeNode {
  id: string;
  type: string;
  title: string;
  meta: Record<string, unknown>;
  content?: { content_type: string; chart_id?: string; text?: string };
  layout?: { columns: number; rows: number };
  children: TreeNode[];
}

interface ContentDetail {
  id: string;
  title: string;
  tree: TreeNode;
}

interface ChartDetail {
  id: string;
  title: string;
  render_type: RenderType;
  source_code: string;
  visualization: string;
  controllers: Controller[];
}

interface Props {
  frameworkId: string;
  overrides?: Record<string, unknown>;
}

const FrameworkViewer: React.FC<Props> = ({ frameworkId, overrides = {} }) => {
  const { data: fw, isLoading } = useQuery({
    queryKey: ['framework', frameworkId],
    queryFn: () => apiFetch<ContentDetail>(`/frameworks/${frameworkId}`),
    enabled: !!frameworkId,
  });

  const fwControllers = ((fw?.tree?.meta?.controllers ?? []) as Controller[]);
  const [fwFilters, setFwFilters] = useState<Record<string, unknown>>({});

  useEffect(() => {
    if (!fwControllers.length) return;
    const initial: Record<string, unknown> = {};
    for (const c of fwControllers) {
      initial[c.id] = overrides[c.id] ?? c.default_value ?? '';
    }
    setFwFilters(initial);
  }, [fwControllers, overrides]);

  const setFwFilter = useCallback((id: string, value: unknown) => {
    setFwFilters((prev) => ({ ...prev, [id]: value }));
  }, []);

  if (isLoading) return <div style={{ display: 'flex', justifyContent: 'center', paddingTop: 80 }}><Spin /></div>;
  if (!fw) return <Empty description="框架不存在" />;

  const tabs = fw.tree.children.filter((n) => n.type === 'tab');

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%', overflow: 'hidden' }}>
      {/* 框架级 controllers */}
      {fwControllers.length > 0 && (
        <div style={{ padding: '12px 16px', borderBottom: '1px solid var(--line)', display: 'flex', gap: 16, flexWrap: 'wrap', flexShrink: 0, background: 'var(--bg-panel)' }}>
          {fwControllers.map((ctrl) => (
            <div key={ctrl.id} style={{ minWidth: 140 }}>
              <ControllerInput
                ctrl={ctrl}
                value={fwFilters[ctrl.id]}
                onChange={(v) => setFwFilter(ctrl.id, v)}
                filters={fwFilters}
              />
            </div>
          ))}
        </div>
      )}

      {/* Tab 内容 */}
      <div style={{ flex: 1, overflow: 'auto', minHeight: 0 }}>
        {tabs.length > 1 ? (
          <Tabs
            style={{ padding: '0 16px' }}
            items={tabs.map((tab) => ({
              key: tab.id,
              label: tab.title || '未命名',
              children: <TabContent tab={tab} fwFilters={fwFilters} />,
            }))}
          />
        ) : tabs.length === 1 ? (
          <TabContent tab={tabs[0]} fwFilters={fwFilters} />
        ) : (
          <Empty description="框架无内容" style={{ marginTop: 80 }} />
        )}
      </div>
    </div>
  );
};

const TabContent: React.FC<{ tab: TreeNode; fwFilters: Record<string, unknown> }> = ({ tab, fwFilters }) => {
  const areas = tab.children.filter((n) => n.type === 'area');

  return (
    <div style={{ padding: '16px' }}>
      {areas.map((area) => {
        const cols = area.layout?.columns || 1;
        const comps = area.children.filter((n) => n.type === 'comp');

        return (
          <Row key={area.id} gutter={[16, 16]} style={{ marginBottom: 16 }}>
            {comps.map((comp) => (
              <Col key={comp.id} span={Math.floor(24 / cols)}>
                <CompRenderer comp={comp} fwFilters={fwFilters} />
              </Col>
            ))}
          </Row>
        );
      })}
    </div>
  );
};

const CompRenderer: React.FC<{ comp: TreeNode; fwFilters: Record<string, unknown> }> = ({ comp, fwFilters }) => {
  const chartId = comp.content?.chart_id;
  const ctrlLinks = (comp.meta?.ctrl_links ?? []) as Array<{ chart_ctrl_id: string; fw_ctrl_id?: string; fixed_value?: unknown }>;

  const { data: chart } = useQuery({
    queryKey: ['chart', chartId],
    queryFn: () => apiFetch<ChartDetail>(`/charts/${chartId}`),
    enabled: !!chartId,
  });

  const [result, setResult] = useState<Record<string, unknown> | null>(null);
  const [running, setRunning] = useState(false);

  // Build chart-level filters from fw_ctrl mapping
  const chartFilters = React.useMemo(() => {
    if (!chart) return {};
    const filters: Record<string, unknown> = {};
    for (const ctrl of chart.controllers) {
      const link = ctrlLinks.find((l) => l.chart_ctrl_id === ctrl.id);
      if (link?.fixed_value !== undefined) {
        filters[ctrl.id] = link.fixed_value;
      } else if (link?.fw_ctrl_id) {
        filters[ctrl.id] = fwFilters[link.fw_ctrl_id] ?? ctrl.default_value;
      } else {
        filters[ctrl.id] = ctrl.default_value;
      }
    }
    return filters;
  }, [chart, ctrlLinks, fwFilters]);

  // Auto-execute when filters change
  useEffect(() => {
    if (!chart || !chart.source_code.trim()) return;

    setRunning(true);
    setResult(null);
    const ctrl = apiSSE('/execute/chart', { code: chart.source_code, filters: chartFilters, extra: {} }, (data) => {
      try {
        const parsed = JSON.parse(data);
        if (parsed.type === 'result') setResult(parsed.data);
      } catch { /* ignore */ }
    }, () => setRunning(false));

    return () => ctrl.abort();
  }, [chart, chartFilters]);

  if (!chart) return <div style={{ height: 300, display: 'flex', alignItems: 'center', justifyContent: 'center' }}><Spin /></div>;

  const displayTitle = (comp.meta?.display_title as string) || chart.title;

  return (
    <div style={{ border: '1px solid var(--line)', borderRadius: 8, overflow: 'hidden', background: 'var(--bg-panel)' }}>
      <div style={{ padding: '6px 12px', borderBottom: '1px solid var(--line)', fontSize: 12, fontWeight: 500, color: 'var(--text)' }}>
        {displayTitle}
      </div>
      <div style={{ height: 320 }}>
        {running && !result ? (
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100%' }}><Spin /></div>
        ) : result ? (
          <ChartRenderer vizCode={chart.visualization} renderType={chart.render_type} result={result} readonly />
        ) : (
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100%', color: 'var(--muted)' }}>暂无数据</div>
        )}
      </div>
    </div>
  );
};

export default FrameworkViewer;
