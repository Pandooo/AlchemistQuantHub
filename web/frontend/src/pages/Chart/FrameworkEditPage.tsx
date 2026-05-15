import React, { useState, useCallback, lazy, Suspense } from 'react';
import { useParams } from 'react-router-dom';
import { Spin, Button, Input, Tabs, Typography, message, Select, Empty } from 'antd';
import { SaveOutlined, PlusOutlined, DeleteOutlined } from '@ant-design/icons';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from '../../api/client';
import FrameworkViewer from '../../components/tree/FrameworkViewer';
import type { Controller } from '../../components/shared/ControllerInput';

const MonacoEditor = lazy(() => import('@monaco-editor/react').then((mod) => ({ default: mod.default })));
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
  description: string;
  tags: string[];
  tree: TreeNode;
}

const FrameworkEditPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const queryClient = useQueryClient();

  const { data: fw, isLoading } = useQuery({
    queryKey: ['framework', id],
    queryFn: () => apiFetch<ContentDetail>(`/frameworks/${id}`),
    enabled: !!id,
  });

  const [title, setTitle] = useState('');
  const [treeJson, setTreeJson] = useState('');
  const [activeTab, setActiveTab] = useState('preview');
  const [initialized, setInitialized] = useState(false);

  React.useEffect(() => {
    if (fw && !initialized) {
      setTitle(fw.title);
      setTreeJson(JSON.stringify(fw.tree, null, 2));
      setInitialized(true);
    }
  }, [fw, initialized]);

  const saveMutation = useMutation({
    mutationFn: () => {
      let tree: TreeNode;
      try {
        tree = JSON.parse(treeJson);
      } catch {
        throw new Error('Tree JSON 格式错误');
      }
      return apiFetch(`/frameworks/${id}`, {
        method: 'PUT',
        body: JSON.stringify({ title, tree }),
      });
    },
    onSuccess: () => {
      message.success('已保存');
      queryClient.invalidateQueries({ queryKey: ['framework', id] });
    },
    onError: (e: Error) => message.error(e.message),
  });

  if (isLoading) return <div style={{ display: 'flex', justifyContent: 'center', paddingTop: 100 }}><Spin size="large" /></div>;
  if (!fw) return <Empty description="框架不存在" style={{ marginTop: 100 }} />;

  return (
    <div style={{ display: 'flex', flex: 1, overflow: 'hidden', background: 'var(--bg)' }}>
      {/* 左侧: 编辑器 / 预览 */}
      <div style={{ flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
        <div style={{ padding: '8px 16px', borderBottom: '1px solid var(--line)', display: 'flex', alignItems: 'center', gap: 8, flexShrink: 0 }}>
          <Input value={title} onChange={(e) => setTitle(e.target.value)} style={{ flex: 1, maxWidth: 400 }} size="small" />
          <Button icon={<SaveOutlined />} onClick={() => saveMutation.mutate()} loading={saveMutation.isPending} size="small">保存</Button>
        </div>

        <Tabs activeKey={activeTab} onChange={setActiveTab} size="small" style={{ padding: '0 16px', flexShrink: 0 }} items={[
          { key: 'preview', label: '预览' },
          { key: 'tree', label: 'Tree JSON' },
        ]} />

        <div style={{ flex: 1, minHeight: 0, overflow: 'hidden' }}>
          {activeTab === 'preview' ? (
            <FrameworkViewer frameworkId={id!} />
          ) : (
            <Suspense fallback={<div style={{ display: 'flex', justifyContent: 'center', paddingTop: 40 }}><Spin /></div>}>
              <MonacoEditor
                language="json"
                value={treeJson}
                onChange={(v) => setTreeJson(v ?? '')}
                theme="vs-dark"
                options={{ minimap: { enabled: false }, fontSize: 13, automaticLayout: true, tabSize: 2, wordWrap: 'on' }}
              />
            </Suspense>
          )}
        </div>
      </div>

      {/* 右侧: 框架信息 */}
      <div style={{ width: 260, minWidth: 260, borderLeft: '1px solid var(--line)', padding: '16px 12px', overflow: 'auto', background: 'var(--bg-sidebar)' }}>
        <Text strong style={{ fontSize: 12, color: 'var(--muted)', display: 'block', marginBottom: 12 }}>框架信息</Text>
        <div style={{ fontSize: 12, color: 'var(--muted)', marginBottom: 8 }}>ID: {id?.slice(0, 8)}...</div>

        <Text strong style={{ fontSize: 12, color: 'var(--muted)', display: 'block', marginBottom: 8, marginTop: 16 }}>Controllers</Text>
        {(() => {
          try {
            const tree = JSON.parse(treeJson);
            const ctrls = (tree?.meta?.controllers || []) as Controller[];
            return ctrls.map((c: Controller) => (
              <div key={c.id} style={{ padding: '6px 8px', border: '1px solid var(--line)', borderRadius: 4, marginBottom: 6, fontSize: 12 }}>
                <div style={{ fontWeight: 500 }}>{c.label}</div>
                <div style={{ color: 'var(--muted)', fontSize: 11 }}>{c.form_type} · {c.id.slice(0, 8)}</div>
              </div>
            ));
          } catch {
            return <Text type="secondary" style={{ fontSize: 12 }}>JSON 解析失败</Text>;
          }
        })()}

        <Text strong style={{ fontSize: 12, color: 'var(--muted)', display: 'block', marginBottom: 8, marginTop: 16 }}>子图表</Text>
        {(() => {
          try {
            const tree = JSON.parse(treeJson);
            const comps: { title: string; chartId: string }[] = [];
            const walk = (node: TreeNode) => {
              if (node.type === 'comp' && node.content?.chart_id) {
                comps.push({ title: (node.meta?.display_title as string) || node.title || '?', chartId: node.content.chart_id });
              }
              node.children?.forEach(walk);
            };
            walk(tree);
            return comps.map((c) => (
              <div key={c.chartId} style={{ padding: '4px 8px', border: '1px solid var(--line)', borderRadius: 4, marginBottom: 4, fontSize: 12 }}>
                {c.title} <span style={{ color: 'var(--muted)' }}>({c.chartId.slice(0, 8)})</span>
              </div>
            ));
          } catch {
            return null;
          }
        })()}
      </div>
    </div>
  );
};

export default FrameworkEditPage;
