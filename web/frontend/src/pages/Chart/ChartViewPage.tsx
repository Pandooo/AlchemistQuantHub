import React, { useState, useEffect, useCallback, useRef } from 'react';
import { useParams, useSearchParams } from 'react-router-dom';
import { Spin, Button, Empty, Typography } from 'antd';
import { PlayCircleOutlined } from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import { apiFetch, apiSSE } from '../../api/client';
import { ChartRenderer } from '../../components/chart/ChartRenderer';
import { ControllerInput, type Controller } from '../../components/shared/ControllerInput';
import type { RenderType } from '../../components/chart/highstock-defaults';

const { Text } = Typography;

interface ChartDetail {
  id: string;
  title: string;
  render_type: RenderType;
  source_code: string;
  visualization: string;
  controllers: Controller[];
}

const ChartViewPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const [searchParams, setSearchParams] = useSearchParams();

  const { data: chart, isLoading } = useQuery({
    queryKey: ['chart', id],
    queryFn: () => apiFetch<ChartDetail>(`/charts/${id}`),
    enabled: !!id,
  });

  const [filters, setFilters] = useState<Record<string, unknown>>({});
  const [result, setResult] = useState<Record<string, unknown> | null>(null);
  const [running, setRunning] = useState(false);
  const [logs, setLogs] = useState<string[]>([]);

  // Initialize filters from URL params + controller defaults
  useEffect(() => {
    if (!chart) return;
    const initial: Record<string, unknown> = {};
    for (const ctrl of chart.controllers) {
      const urlVal = searchParams.get(ctrl.id);
      initial[ctrl.id] = urlVal ?? ctrl.default_value ?? '';
    }
    setFilters(initial);
  }, [chart, searchParams]);

  const setFilterValue = useCallback((ctrlId: string, value: unknown) => {
    setFilters((prev) => ({ ...prev, [ctrlId]: value }));
    const params = new URLSearchParams(searchParams.toString());
    const strVal = Array.isArray(value) ? value.join(',') : String(value ?? '');
    if (strVal) params.set(ctrlId, strVal);
    else params.delete(ctrlId);
    setSearchParams(params, { replace: true });
  }, [searchParams, setSearchParams]);

  const handleRun = useCallback(() => {
    if (!chart) return;
    setRunning(true);
    setLogs([]);
    setResult(null);

    apiSSE(
      '/execute/chart',
      { code: chart.source_code, filters, extra: {} },
      (data) => {
        try {
          const parsed = JSON.parse(data);
          if (parsed.type === 'result') setResult(parsed.data);
          else if (parsed.type === 'log') setLogs((prev) => [...prev, parsed.data]);
          else if (parsed.type === 'error') setLogs((prev) => [...prev, `[ERROR] ${parsed.data}`]);
        } catch { /* ignore */ }
      },
      () => setRunning(false),
    );
  }, [chart, filters]);

  // Auto-run on first load
  const autoRan = useRef(false);
  useEffect(() => {
    if (chart && !autoRan.current && Object.keys(filters).length > 0) {
      autoRan.current = true;
      handleRun();
    }
  }, [chart, filters, handleRun]);

  if (isLoading) return <div style={{ display: 'flex', justifyContent: 'center', paddingTop: 100 }}><Spin size="large" /></div>;
  if (!chart) return <Empty description="图表不存在" style={{ marginTop: 100 }} />;

  return (
    <div style={{ display: 'flex', flex: 1, overflow: 'hidden', background: 'var(--bg)' }}>
      {/* 主图表区 */}
      <div style={{ flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
        <div style={{ padding: '12px 16px', borderBottom: '1px solid var(--line)', display: 'flex', alignItems: 'center', gap: 12, flexShrink: 0 }}>
          <Text strong style={{ fontSize: 16 }}>{chart.title}</Text>
          <Button type="primary" icon={<PlayCircleOutlined />} loading={running} onClick={handleRun} size="small" style={{ marginLeft: 'auto' }}>
            运行
          </Button>
        </div>
        <div style={{ flex: 1, minHeight: 0, padding: 8 }}>
          {result ? (
            <ChartRenderer vizCode={chart.visualization} renderType={chart.render_type} result={result} />
          ) : (
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100%', color: 'var(--muted)' }}>
              {running ? <Spin /> : '点击运行查看图表'}
            </div>
          )}
        </div>
      </div>

      {/* 右侧选择项面板 */}
      {chart.controllers.length > 0 && (
        <div style={{ width: 260, minWidth: 260, borderLeft: '1px solid var(--line)', padding: '16px 12px', overflow: 'auto', background: 'var(--bg-sidebar)' }}>
          <Text strong style={{ fontSize: 12, color: 'var(--muted)', display: 'block', marginBottom: 12 }}>选择项</Text>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            {chart.controllers.map((ctrl) => (
              <ControllerInput
                key={ctrl.id}
                ctrl={ctrl}
                value={filters[ctrl.id]}
                onChange={(v) => setFilterValue(ctrl.id, v)}
                filters={filters}
              />
            ))}
          </div>
        </div>
      )}
    </div>
  );
};

export default ChartViewPage;
