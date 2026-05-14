import React, { lazy, Suspense, Component, type ReactNode } from 'react';
import { Spin, Typography, Tag, Alert } from 'antd';
import { useQuery } from '@tanstack/react-query';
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

const FactorEditor: React.FC<Props> = ({ factor }) => {
  const themeName = useThemeStore((s) => s.theme);
  const monacoTheme = MONACO_THEMES[themeName] || 'vs-dark';

  const { data, isLoading } = useQuery({
    queryKey: ['factor-detail', factor.name],
    queryFn: () => apiFetch<{ code: string; factor_code: string }>(`/factor/detail/${factor.name}`),
    enabled: !!factor.name,
  });

  const code = data?.code || `# 加载中: ${factor.name}`;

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
        <Tag style={{ marginLeft: 'auto', fontSize: 11 }}>{factor.style}</Tag>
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
                value={code}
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
