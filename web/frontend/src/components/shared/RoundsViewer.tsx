import React, { useState, useEffect } from 'react';
import { Select, Typography, Spin, Empty, Tag, Tree, Tooltip } from 'antd';
import type { DataNode } from 'antd/es/tree';
import {
  FolderOutlined, FileTextOutlined, FileOutlined,
  CodeOutlined, TableOutlined,
} from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '../../api/client';
import DocPreview from './DocPreview';

const { Text } = Typography;

interface FileNode {
  name: string;
  type: 'file' | 'dir';
  path: string;
  size_kb?: number;
  children?: FileNode[];
}

interface RoundInfo {
  round: string;
  is_latest?: boolean;
  files: FileNode[];
}

interface FilePreview {
  error?: string;
  name: string;
  path: string;
  size_kb: number;
  suffix: string;
  content_type: string;
  content: string;
  rows?: number;
  cols?: number;
  total_lines?: number;
}

interface RoundsViewerProps {
  itemName: string;
  apiPrefix: string; // "/factor" or "/strategy"
}

const FILE_ICONS: Record<string, React.ReactNode> = {
  '.md': <FileTextOutlined style={{ color: '#3b82f6' }} />,
  '.json': <CodeOutlined style={{ color: '#f59e0b' }} />,
  '.py': <CodeOutlined style={{ color: '#10b981' }} />,
  '.csv': <TableOutlined style={{ color: '#06b6d4' }} />,
  '.png': <FileOutlined style={{ color: '#ec4899' }} />,
};

function fileIcon(name: string): React.ReactNode {
  const ext = name.includes('.') ? '.' + name.split('.').pop()! : '';
  return FILE_ICONS[ext] || <FileOutlined />;
}

// Tree 节点内文本省略式: 节点宽度受 antd Tree + 容器约束, 长名字会自动换行导致行高暴涨;
// 用 flex 子元素 + min-width:0 + overflow:ellipsis 强制单行截断, hover Tooltip 还原全名.
const TREE_TITLE_STYLE: React.CSSProperties = {
  display: 'flex', alignItems: 'center', gap: 4,
  minWidth: 0, width: '100%',
};
const TREE_NAME_STYLE: React.CSSProperties = {
  flex: 1, minWidth: 0,
  overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
};

function toTreeData(nodes: FileNode[], roundPath: string): DataNode[] {
  return nodes.map((n) => {
    const fullPath = `rounds/${roundPath}/${n.path}`;
    if (n.type === 'dir') {
      return {
        key: fullPath,
        title: (
          <Tooltip title={n.name} mouseEnterDelay={0.4}>
            <div style={TREE_TITLE_STYLE}>
              <span style={TREE_NAME_STYLE}>{n.name}</span>
            </div>
          </Tooltip>
        ),
        icon: <FolderOutlined />,
        children: n.children ? toTreeData(n.children, roundPath) : [],
        selectable: false,
      };
    }
    return {
      key: fullPath,
      title: (
        <Tooltip title={n.name} mouseEnterDelay={0.4}>
          <div style={TREE_TITLE_STYLE}>
            <span style={TREE_NAME_STYLE}>{n.name}</span>
            {n.size_kb !== undefined && (
              <Text type="secondary" style={{ fontSize: 10, flexShrink: 0 }}>{n.size_kb}K</Text>
            )}
          </div>
        </Tooltip>
      ),
      icon: fileIcon(n.name),
      isLeaf: true,
    };
  });
}

const RoundsViewer: React.FC<RoundsViewerProps> = ({ itemName, apiPrefix }) => {
  const [selectedRound, setSelectedRound] = useState<string>('');
  const [selectedFile, setSelectedFile] = useState<string>('');
  const itemKey = encodeURIComponent(itemName);

  const { data: roundsData, isLoading } = useQuery({
    queryKey: [`${apiPrefix}-research-rounds`, itemName],
    queryFn: () => apiFetch<{ rounds: RoundInfo[]; total: number; latest_round?: string }>(`${apiPrefix}/research-rounds/${itemKey}`),
    enabled: !!itemName,
  });

  const rounds = roundsData?.rounds || [];

  useEffect(() => {
    if (rounds.length > 0 && !selectedRound) {
      setSelectedRound(rounds.find((r) => r.is_latest)?.round || rounds[rounds.length - 1].round);
    }
  }, [rounds, selectedRound]);

  const currentRound = rounds.find((r) => r.round === selectedRound);

  const { data: fileData, isLoading: fileLoading } = useQuery({
    queryKey: [`${apiPrefix}-research-file`, itemName, selectedFile],
    queryFn: () => apiFetch<FilePreview>(`${apiPrefix}/research-file/${itemKey}?path=${encodeURIComponent(selectedFile)}`),
    enabled: !!selectedFile && !!itemName,
  });

  if (isLoading) {
    return <div style={{ flex: 1, display: 'flex', justifyContent: 'center', alignItems: 'center' }}><Spin /></div>;
  }

  if (rounds.length === 0) {
    return <Empty description="暂无回测轮次" style={{ marginTop: 60 }} />;
  }

  const treeData = currentRound ? toTreeData(currentRound.files, selectedRound) : [];

  return (
    <div style={{ flex: 1, display: 'flex', overflow: 'hidden' }}>
      {/* 左侧: 轮次选择 + 目录树 */}
      <div style={{
        width: 280, minWidth: 280, display: 'flex', flexDirection: 'column',
        borderRight: '1px solid var(--line)', background: 'var(--bg-sidebar)',
      }}>
        <div style={{ padding: '12px', flexShrink: 0, borderBottom: '1px solid var(--line)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <Text style={{ fontSize: 12, fontWeight: 600, whiteSpace: 'nowrap' }}>轮次</Text>
            <Select
              value={selectedRound}
              onChange={(v) => { setSelectedRound(v); setSelectedFile(''); }}
              size="small"
              style={{ flex: 1 }}
              options={rounds.map((r) => ({
                value: r.round,
                label: (
                  <span>
                    {r.round}
                    {r.is_latest ? <Tag color="blue" style={{ marginLeft: 4 }}>latest</Tag> : null}
                    <Text type="secondary" style={{ fontSize: 10, marginLeft: 4 }}>
                      ({r.files.length} items)
                    </Text>
                  </span>
                ),
              }))}
            />
          </div>
        </div>

        <div style={{ flex: 1, overflow: 'auto', padding: '4px 8px' }}>
          <Tree
            treeData={treeData}
            showIcon
            blockNode
            defaultExpandAll
            onSelect={(keys) => {
              const key = keys[0] as string;
              if (key) setSelectedFile(key);
            }}
            selectedKeys={selectedFile ? [selectedFile] : []}
            className="rounds-tree-ellipsis"
            style={{ background: 'transparent', fontSize: 12 }}
          />
        </div>
      </div>

      {/* 右侧: 文件预览 */}
      <div style={{ flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden', minHeight: 0 }}>
        {!selectedFile ? (
          <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
            <Text type="secondary">从左侧目录树选择文件预览</Text>
          </div>
        ) : fileLoading ? (
          <div style={{ flex: 1, display: 'flex', justifyContent: 'center', alignItems: 'center' }}><Spin /></div>
        ) : fileData?.error ? (
          <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
            <Text type="secondary">无法加载文件</Text>
          </div>
        ) : fileData ? (
          <>
            <div style={{
              padding: '8px 16px', borderBottom: '1px solid var(--line)', flexShrink: 0,
              display: 'flex', alignItems: 'center', gap: 8,
            }}>
              {fileIcon(fileData.name)}
              <Text strong style={{ fontSize: 13 }}>{fileData.name}</Text>
              <Tag style={{ fontSize: 10, margin: 0 }}>{fileData.suffix}</Tag>
              <Text type="secondary" style={{ fontSize: 11 }}>{fileData.size_kb} KB</Text>
              {fileData.content_type === 'csv' && fileData.total_lines !== undefined && (
                <Tag color="cyan" style={{ fontSize: 10, margin: 0 }}>{fileData.total_lines} lines</Tag>
              )}
            </div>
            <div style={{ flex: 1, overflow: 'auto', padding: 16, minHeight: 0 }}>
              {fileData.content_type === 'image' ? (
                <div
                  style={{
                    display: 'flex',
                    justifyContent: 'center',
                    alignItems: 'flex-start',
                    background: 'var(--bg-panel)',
                    border: '1px solid var(--line)',
                    borderRadius: 8,
                    padding: 12,
                  }}
                >
                  <img
                    src={`/api${apiPrefix}/research-image/${itemKey}?path=${encodeURIComponent(selectedFile)}`}
                    alt={fileData.name}
                    style={{ maxWidth: '100%', height: 'auto', display: 'block' }}
                  />
                </div>
              ) : (
                <DocPreview
                  content={fileData.content}
                  filename={fileData.name}
                />
              )}
            </div>
          </>
        ) : null}
      </div>
    </div>
  );
};

export default RoundsViewer;
