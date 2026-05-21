import React, { lazy, Suspense, Component, useEffect, useState, type ReactNode } from 'react';
import { Spin, Typography, Tag, Alert, Button, Space, message } from 'antd';
import { SaveOutlined, UndoOutlined } from '@ant-design/icons';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from '../../../api/client';
import { useThemeStore } from '../../../stores/themeStore';

const MonacoEditor = lazy(() =>
  import('@monaco-editor/react').then((mod) => ({ default: mod.default }))
);
const { Text } = Typography;

interface Props {
  factor: { code: string; name: string; path: string; style: string };
}

class EditorErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null };
  static getDerivedStateFromError(error: Error) { return { error }; }
  render() {
    if (this.state.error) {
      return <Alert type="warning" message="编辑器加载失败" description={this.state.error.message} style={{ margin: 16 }} />;
    }
    return this.props.children;
  }
}

const MONACO_THEMES: Record<string, string> = { light: 'light', dark: 'vs-dark', cyberpunk: 'vs-dark' };

interface DetailResponse {
  code: string;
  factor_code: string;
  error?: string;
}

const FactorEditor: React.FC<Props> = ({ factor }) => {
  const themeName = useThemeStore((s) => s.theme);
  const monacoTheme = MONACO_THEMES[themeName] || 'vs-dark';
  const queryClient = useQueryClient();

  const { data, isLoading } = useQuery({
    queryKey: ['factor-detail', factor.name],
    queryFn: () => apiFetch<DetailResponse>(`/factor/detail/${factor.name}`),
    enabled: !!factor.name,
  });

  const serverCode = data?.code ?? '';
  const [editing, setEditing] = useState<string>('');
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setEditing(serverCode);
  }, [serverCode, factor.name]);

  const dirty = editing !== serverCode;

  const handleSave = async () => {
    if (!dirty || saving) return;
    setSaving(true);
    try {
      const res = await apiFetch<{ ok?: boolean; path?: string; bytes?: number; error?: string }>(
        `/factor/detail/${factor.name}/save`,
        { method: 'POST', body: JSON.stringify({ code: editing }) },
      );
      if (res.ok) {
        message.success(`已保存 → ${res.path}`);
        await queryClient.invalidateQueries({ queryKey: ['factor-detail', factor.name] });
      } else {
        message.error(`保存失败: ${res.error || '未知错误'}`);
      }
    } catch (err) {
      message.error(`保存失败: ${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setSaving(false);
    }
  };

  const handleReset = () => {
    setEditing(serverCode);
  };

  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column' }}>
      <div
        style={{
          padding: '8px 16px',
          borderBottom: '1px solid var(--line)',
          display: 'flex',
          alignItems: 'center',
          gap: 12,
          background: 'var(--bg-panel)',
          fontSize: 12,
          flexShrink: 0,
        }}
      >
        <Text strong style={{ fontFamily: 'var(--font-mono)' }}>{factor.code}</Text>
        <Text type="secondary">{factor.path}/factor.py</Text>
        {dirty && <Tag color="orange" style={{ fontSize: 10, margin: 0 }}>未保存</Tag>}
        <div style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: 8 }}>
          <Space.Compact size="small">
            <Button
              icon={<UndoOutlined />}
              disabled={!dirty || saving}
              onClick={handleReset}
            >
              重置
            </Button>
            <Button
              type="primary"
              icon={<SaveOutlined />}
              loading={saving}
              disabled={!dirty}
              onClick={handleSave}
            >
              保存
            </Button>
          </Space.Compact>
          <Tag style={{ fontSize: 11, margin: 0 }}>{factor.style}</Tag>
        </div>
      </div>

      <div style={{ flex: 1, minHeight: 0 }}>
        {isLoading ? (
          <div style={{ display: 'flex', justifyContent: 'center', paddingTop: 80 }}><Spin /></div>
        ) : (
          <EditorErrorBoundary>
            <Suspense fallback={<div style={{ display: 'flex', justifyContent: 'center', paddingTop: 80 }}><Spin /></div>}>
              <MonacoEditor
                key={factor.name}
                defaultLanguage="python"
                value={editing}
                onChange={(v) => setEditing(v ?? '')}
                theme={monacoTheme}
                options={{
                  minimap: { enabled: false },
                  fontSize: 13,
                  fontFamily: "'JetBrains Mono', 'Fira Code', monospace",
                  lineNumbers: 'on',
                  scrollBeyondLastLine: false,
                  automaticLayout: true,
                  tabSize: 4,
                  wordWrap: 'on',
                  readOnly: false,
                }}
              />
            </Suspense>
          </EditorErrorBoundary>
        )}
      </div>
    </div>
  );
};

export default FactorEditor;
