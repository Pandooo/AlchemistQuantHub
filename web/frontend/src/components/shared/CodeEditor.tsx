/**
 * CodeEditor — 通用 Monaco 编辑器封装 (受控 + dirty 保存)
 *
 * 用法: 父组件传 server 端 code, 内部托管 editing state + dirty 判断 + 保存按钮.
 * onSave(code) 回调返回 Promise; 父组件负责发 API + invalidate query, 成功后 code
 * prop 更新会自动 reset editing.
 */
import React, { lazy, Suspense, Component, useEffect, useState, type ReactNode } from 'react';
import { Spin, Tag, Alert, Button, Space, message } from 'antd';
import { SaveOutlined, UndoOutlined } from '@ant-design/icons';
import { useThemeStore } from '../../stores/themeStore';

const MonacoEditor = lazy(() =>
  import('@monaco-editor/react').then((mod) => ({ default: mod.default }))
);

const MONACO_THEMES: Record<string, string> = { light: 'light', dark: 'vs-dark', cyberpunk: 'vs-dark' };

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

export interface CodeEditorProps {
  /** server-side 当前内容 (持久化的真值); prop 变更时内部 editing state 同步重置 */
  code: string;
  /** 编辑器 monaco editorKey, 切换文件时变更触发 remount (避免 undo 栈跨文件污染) */
  editorKey?: string | number;
  language?: string;
  /** header 左侧 (文件名 / 路径 / tag) */
  title?: ReactNode;
  /** header 右侧 (额外 tag / 信息) */
  rightExtra?: ReactNode;
  /** 非空时显示保存/重置按钮; 返回 Promise (父组件发 API + invalidate query) */
  onSave?: (code: string) => Promise<void>;
  readOnly?: boolean;
  /** code 为空时的占位提示 (灰底) */
  emptyHint?: string;
  /** 整体加载态 (在 code 拉取期间, 父组件传 true 显示 Spin) */
  loading?: boolean;
  /** header 与 编辑框之间的额外插槽 (eg. Run 进度条); 非空时占一行 */
  progressSlot?: ReactNode;
}

const CodeEditor: React.FC<CodeEditorProps> = ({
  code, editorKey, language = 'python',
  title, rightExtra, onSave, readOnly = false, emptyHint, loading = false,
  progressSlot,
}) => {
  const themeName = useThemeStore((s) => s.theme);
  const monacoTheme = MONACO_THEMES[themeName] || 'vs-dark';

  const [editing, setEditing] = useState<string>(code);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setEditing(code);
  }, [code, editorKey]);

  const dirty = editing !== code;
  const saveable = !!onSave && !readOnly;

  const handleSave = async () => {
    if (!dirty || saving || !onSave) return;
    setSaving(true);
    try {
      await onSave(editing);
      message.success('已保存');
    } catch (err) {
      message.error(`保存失败: ${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setSaving(false);
    }
  };

  const handleReset = () => setEditing(code);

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
        {title}
        {dirty && saveable && <Tag color="orange" style={{ fontSize: 10, margin: 0 }}>未保存</Tag>}
        <div style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: 8 }}>
          {saveable && (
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
          )}
          {rightExtra}
        </div>
      </div>

      {progressSlot}

      <div style={{ flex: 1, minHeight: 0 }}>
        {loading ? (
          <div style={{ display: 'flex', justifyContent: 'center', paddingTop: 80 }}><Spin /></div>
        ) : (!editing && emptyHint) ? (
          <div style={{ padding: 24, color: 'var(--muted)', fontSize: 13 }}>{emptyHint}</div>
        ) : (
          <EditorErrorBoundary>
            <Suspense fallback={<div style={{ display: 'flex', justifyContent: 'center', paddingTop: 80 }}><Spin /></div>}>
              <MonacoEditor
                key={editorKey}
                defaultLanguage={language}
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
                  readOnly,
                }}
              />
            </Suspense>
          </EditorErrorBoundary>
        )}
      </div>

    </div>
  );
};

export default CodeEditor;
