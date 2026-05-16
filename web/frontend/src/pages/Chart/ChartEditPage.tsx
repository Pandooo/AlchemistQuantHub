import React, { useState, useCallback, lazy, Suspense } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { Spin, Button, Input, Select, Tabs, Typography, message } from 'antd';
import { SaveOutlined, PlayCircleOutlined, PlusOutlined, DeleteOutlined } from '@ant-design/icons';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { apiFetch, apiSSE } from '../../api/client';
import { ChartRenderer } from '../../components/chart/ChartRenderer';
import type { Controller } from '../../components/shared/ControllerInput';
import type { RenderType } from '../../components/chart/highstock-defaults';

const MonacoEditor = lazy(() => import('@monaco-editor/react').then((mod) => ({ default: mod.default })));
const { Text } = Typography;

interface ChartDetail {
  id: string;
  title: string;
  description: string;
  render_type: RenderType;
  source_code: string;
  visualization: string;
  controllers: Controller[];
  tags: string[];
}

const ChartEditPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const { data: chart, isLoading } = useQuery({
    queryKey: ['chart', id],
    queryFn: () => apiFetch<ChartDetail>(`/charts/${id}`),
    enabled: !!id,
  });

  const [title, setTitle] = useState('');
  const [sourceCode, setSourceCode] = useState('');
  const [visualization, setVisualization] = useState('');
  const [renderType, setRenderType] = useState<RenderType>('highcharts');
  const [controllers, setControllers] = useState<Controller[]>([]);
  const [result, setResult] = useState<Record<string, unknown> | null>(null);
  const [running, setRunning] = useState(false);
  const [editorTab, setEditorTab] = useState('source');
  const [initialized, setInitialized] = useState(false);

  // Initialize from loaded chart
  React.useEffect(() => {
    if (chart && !initialized) {
      setTitle(chart.title);
      setSourceCode(chart.source_code);
      setVisualization(chart.visualization);
      setRenderType(chart.render_type);
      setControllers(chart.controllers);
      setInitialized(true);
    }
  }, [chart, initialized]);

  const saveMutation = useMutation({
    mutationFn: () => apiFetch(`/charts/${id}`, {
      method: 'PUT',
      body: JSON.stringify({ title, source_code: sourceCode, visualization, render_type: renderType, controllers }),
    }),
    onSuccess: () => {
      message.success('已保存');
      queryClient.invalidateQueries({ queryKey: ['chart', id] });
    },
  });

  const handleRun = useCallback(() => {
    setRunning(true);
    setResult(null);
    const filters: Record<string, unknown> = {};
    for (const c of controllers) filters[c.id] = c.default_value ?? '';

    apiSSE('/execute/chart', { code: sourceCode, filters, extra: {} }, (data) => {
      try {
        const parsed = JSON.parse(data);
        if (parsed.type === 'result') setResult(parsed.data);
      } catch { /* ignore */ }
    }, () => setRunning(false));
  }, [sourceCode, controllers]);

  const addController = () => {
    setControllers([...controllers, {
      id: crypto.randomUUID(),
      label: `选择项 ${controllers.length + 1}`,
      form_type: 'select',
      options_code: "result['options'] = ['选项A', '选项B']",
      default_value: null,
    }]);
  };

  const removeController = (idx: number) => {
    setControllers(controllers.filter((_, i) => i !== idx));
  };

  if (isLoading) return <div style={{ display: 'flex', justifyContent: 'center', paddingTop: 100 }}><Spin size="large" /></div>;

  return (
    <div style={{ display: 'flex', flex: 1, overflow: 'hidden', background: 'var(--bg)' }}>
      {/* 左侧: 代码编辑器 */}
      <div style={{ flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
        <div style={{ padding: '8px 16px', borderBottom: '1px solid var(--line)', display: 'flex', alignItems: 'center', gap: 8, flexShrink: 0 }}>
          <Input value={title} onChange={(e) => setTitle(e.target.value)} style={{ flex: 1, maxWidth: 400 }} size="small" />
          <Select value={renderType} onChange={setRenderType} size="small" style={{ width: 120 }} options={[
            { value: 'highcharts', label: 'Highcharts' },
            { value: 'highstock', label: 'Highstock' },
            { value: 'anttable', label: '表格' },
          ]} />
          <Button icon={<SaveOutlined />} onClick={() => saveMutation.mutate()} loading={saveMutation.isPending} size="small">保存</Button>
          <Button type="primary" icon={<PlayCircleOutlined />} loading={running} onClick={handleRun} size="small">运行</Button>
        </div>

        <Tabs activeKey={editorTab} onChange={setEditorTab} size="small" style={{ padding: '0 16px', flexShrink: 0 }} items={[
          { key: 'source', label: '数据代码 (Python)' },
          { key: 'viz', label: '可视化 (JavaScript)' },
        ]} />

        <div style={{ flex: 1, minHeight: 0 }}>
          <Suspense fallback={<div style={{ display: 'flex', justifyContent: 'center', paddingTop: 40 }}><Spin /></div>}>
            {editorTab === 'source' ? (
              <MonacoEditor
                key="source"
                language="python"
                value={sourceCode}
                onChange={(v) => setSourceCode(v ?? '')}
                theme="vs-dark"
                options={{ minimap: { enabled: false }, fontSize: 13, automaticLayout: true, tabSize: 4 }}
              />
            ) : (
              <MonacoEditor
                key="viz"
                language="javascript"
                value={visualization}
                onChange={(v) => setVisualization(v ?? '')}
                theme="vs-dark"
                options={{ minimap: { enabled: false }, fontSize: 13, automaticLayout: true, tabSize: 2 }}
              />
            )}
          </Suspense>
        </div>

        {/* 预览区 */}
        {result && (
          <div style={{ height: 300, borderTop: '1px solid var(--line)', flexShrink: 0 }}>
            <ChartRenderer vizCode={visualization} renderType={renderType} result={result} readonly />
          </div>
        )}
      </div>

      {/* 右侧: Controllers */}
      <div style={{ width: 280, minWidth: 280, borderLeft: '1px solid var(--line)', padding: '12px', overflow: 'auto', background: 'var(--bg-sidebar)' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
          <Text strong style={{ fontSize: 12, color: 'var(--muted)' }}>选择项</Text>
          <Button type="text" size="small" icon={<PlusOutlined />} onClick={addController} />
        </div>
        {controllers.map((ctrl, i) => (
          <div key={ctrl.id} style={{ marginBottom: 12, padding: '8px', border: '1px solid var(--line)', borderRadius: 6 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4 }}>
              <Input value={ctrl.label} onChange={(e) => {
                const updated = [...controllers];
                updated[i] = { ...ctrl, label: e.target.value };
                setControllers(updated);
              }} size="small" style={{ flex: 1, marginRight: 4 }} />
              <Button type="text" size="small" icon={<DeleteOutlined />} danger onClick={() => removeController(i)} />
            </div>
            <Select value={ctrl.form_type} onChange={(v) => {
              const updated = [...controllers];
              updated[i] = { ...ctrl, form_type: v };
              setControllers(updated);
            }} size="small" style={{ width: '100%', marginBottom: 4 }} options={[
              { value: 'select', label: '下拉选择' },
              { value: 'multiSelect', label: '多选' },
              { value: 'input', label: '文本输入' },
              { value: 'datePicker', label: '日期' },
              { value: 'dateRange', label: '日期范围' },
              { value: 'treeSelect', label: '树形选择' },
            ]} />
            <Text type="secondary" style={{ fontSize: 11 }}>ID: {ctrl.id.slice(0, 8)}...</Text>
          </div>
        ))}
      </div>
    </div>
  );
};

export default ChartEditPage;
