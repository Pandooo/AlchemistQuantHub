/**
 * ExperiencePool — 因子研究"经验池"子菜单组件
 *
 * 列表+详情布局:
 *   - 左侧: 文件列表 (.data/experience/auto-factor-replicate/<user>/entries/*.md, user 级平铺)
 *   - 右侧: Markdown 编辑器 + 改名输入 + 删除按钮
 *
 * 经验池按 user 平铺所有条目, 关联当前因子的 (frontmatter factor: / 文件名前缀) 会排在最前并打 ★.
 * 支持的操作: 新建 / 读 / 写 / 改名 / 删除. 经验目录不存在时支持惰性创建.
 */
import React, { useEffect, useState } from 'react';
import { Button, Input, Empty, Spin, Modal, Switch, Typography, Tooltip, Tag, message } from 'antd';
import {
  PlusOutlined, DeleteOutlined, SaveOutlined, EditOutlined,
  FileTextOutlined, CheckOutlined, CloseOutlined, StarFilled,
  ExclamationCircleOutlined,
} from '@ant-design/icons';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { apiFetch, ApiError } from '../../../api/client';

const { Text } = Typography;
const { TextArea } = Input;

interface Props {
  factorName: string;
  lookupKey?: string;
}

interface ExperienceFile {
  name: string;
  size_bytes: number;
  mtime: string;
  type?: string | null;
  phase?: string | null;
  factor?: string | null;
  strategy?: string | null;
  tags?: string[] | null;
  created?: string | null;
  related_to_factor: boolean;
  orphan: boolean;
}

const TYPE_COLOR: Record<string, string> = {
  失败经验: 'red',
  成功经验: 'green',
  方法经验: 'blue',
  理论经验: 'purple',
};

interface ListResponse {
  factor_name: string;
  user: string;
  dir: string;
  exists: boolean;
  show_all: boolean;
  files: ExperienceFile[];
}

interface FileContent {
  name: string;
  content: string;
  mtime: string;
}

const ExperiencePool: React.FC<Props> = ({ factorName, lookupKey }) => {
  const qc = useQueryClient();
  const factorKey = lookupKey || factorName;
  const encodedFactorKey = encodeURIComponent(factorKey);
  const [selectedFile, setSelectedFile] = useState<string>('');
  const [draftContent, setDraftContent] = useState<string>('');
  const [renameMode, setRenameMode] = useState(false);
  const [renameValue, setRenameValue] = useState('');
  const [saving, setSaving] = useState(false);
  const [showAll, setShowAll] = useState(false);

  const { data: listData, isLoading: listLoading } = useQuery({
    queryKey: ['factor-experience-list', factorKey, showAll],
    queryFn: () =>
      apiFetch<ListResponse>(
        `/factor/research-experience/${encodedFactorKey}${showAll ? '?show_all=true' : ''}`,
      ),
    enabled: !!factorKey,
  });

  const { data: fileData, isLoading: fileLoading } = useQuery({
    queryKey: ['factor-experience-file', factorKey, selectedFile],
    queryFn: () => apiFetch<FileContent>(
      `/factor/research-experience/${encodedFactorKey}/file/${encodeURIComponent(selectedFile)}`,
    ),
    enabled: !!factorKey && !!selectedFile,
  });

  // 自动选中首个文件
  useEffect(() => {
    if (listData?.files.length && !selectedFile) {
      setSelectedFile(listData.files[0].name);
    }
  }, [listData, selectedFile]);

  // 服务器内容到达后填进 draft
  useEffect(() => {
    if (fileData) {
      setDraftContent(fileData.content);
      setRenameMode(false);
      setRenameValue(fileData.name);
    }
  }, [fileData]);

  const dirty = fileData ? fileData.content !== draftContent : false;

  const invalidateList = () => qc.invalidateQueries({ queryKey: ['factor-experience-list', factorKey, showAll] });
  const invalidateFile = () => qc.invalidateQueries({ queryKey: ['factor-experience-file', factorKey, selectedFile] });

  const handleSave = async () => {
    if (!selectedFile) return;
    setSaving(true);
    try {
      await apiFetch(
        `/factor/research-experience/${encodedFactorKey}/file/${encodeURIComponent(selectedFile)}`,
        { method: 'POST', body: JSON.stringify({ content: draftContent }) },
      );
      message.success(`已保存 ${selectedFile}`);
      invalidateFile();
      invalidateList();
    } catch (e) {
      const msg = e instanceof ApiError ? e.message : e instanceof Error ? e.message : String(e);
      message.error(`保存失败: ${msg}`);
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = () => {
    if (!selectedFile) return;
    Modal.confirm({
      title: `删除经验文件 ${selectedFile}?`,
      content: <Text type="secondary">此操作直接从磁盘删除, 不可恢复.</Text>,
      okText: '删除', okButtonProps: { danger: true }, cancelText: '取消',
      onOk: async () => {
        try {
          await apiFetch(
            `/factor/research-experience/${encodedFactorKey}/file/${encodeURIComponent(selectedFile)}`,
            { method: 'DELETE' },
          );
          message.success(`已删除 ${selectedFile}`);
          setSelectedFile('');
          setDraftContent('');
          invalidateList();
        } catch (e) {
          const msg = e instanceof ApiError ? e.message : e instanceof Error ? e.message : String(e);
          message.error(`删除失败: ${msg}`);
        }
      },
    });
  };

  const handleRename = async () => {
    if (!selectedFile || !renameValue.trim()) return;
    const newName = renameValue.trim().endsWith('.md') ? renameValue.trim() : `${renameValue.trim()}.md`;
    if (newName === selectedFile) {
      setRenameMode(false);
      return;
    }
    try {
      await apiFetch(
        `/factor/research-experience/${encodedFactorKey}/file/${encodeURIComponent(selectedFile)}/rename`,
        { method: 'POST', body: JSON.stringify({ new_name: newName }) },
      );
      message.success(`改名 ${selectedFile} → ${newName}`);
      setSelectedFile(newName);
      setRenameMode(false);
      invalidateList();
    } catch (e) {
      const msg = e instanceof ApiError ? e.message : e instanceof Error ? e.message : String(e);
      message.error(`改名失败: ${msg}`);
    }
  };

  const handleCreate = () => {
    let n = '';
    Modal.confirm({
      title: '新建经验文件',
      content: (
        <Input
          placeholder="例: trap_unaligned_pit_anchor.md"
          autoFocus
          onChange={(e) => { n = e.target.value; }}
        />
      ),
      okText: '创建', cancelText: '取消',
      onOk: async () => {
        const fname = n.trim().endsWith('.md') ? n.trim() : `${n.trim()}.md`;
        if (!fname || fname === '.md') {
          message.error('文件名不能为空');
          return;
        }
        const initialContent = `# ${fname.replace(/\.md$/, '')}\n\n> 经验类型: \n> 触发场景: \n> 因子: ${factorName}\n\n## 现象\n\n## 根因\n\n## 处置\n\n## 教训\n`;
        try {
          await apiFetch(
            `/factor/research-experience/${encodedFactorKey}/file/${encodeURIComponent(fname)}`,
            { method: 'POST', body: JSON.stringify({ content: initialContent }) },
          );
          message.success(`已创建 ${fname}`);
          setSelectedFile(fname);
          invalidateList();
        } catch (e) {
          const msg = e instanceof ApiError ? e.message : e instanceof Error ? e.message : String(e);
          message.error(`创建失败: ${msg}`);
        }
      },
    });
  };

  return (
    <div style={{ flex: 1, display: 'flex', minHeight: 0, overflow: 'hidden' }}>
      {/* 左: 文件列表 */}
      <div style={{
        width: 220, minWidth: 200, borderRight: '1px solid var(--line)',
        display: 'flex', flexDirection: 'column', background: 'var(--bg-sidebar)',
      }}>
        <div style={{
          padding: '8px 12px', borderBottom: '1px solid var(--line)',
          display: 'flex', alignItems: 'center', gap: 6, flexShrink: 0,
        }}>
          <Text strong style={{ fontSize: 12, flex: 1 }}>
            经验文件 {listData ? `(${listData.files.length})` : ''}
          </Text>
          <Tooltip title={showAll ? '当前显示 user 下全部经验 (含其它因子/策略)' : '当前仅显示与本因子相关的经验'}>
            <Switch
              size="small"
              checked={showAll}
              onChange={(v) => setShowAll(v)}
              checkedChildren="全部"
              unCheckedChildren="本因子"
            />
          </Tooltip>
          <Tooltip title="新建">
            <Button size="small" type="text" icon={<PlusOutlined />} onClick={handleCreate} />
          </Tooltip>
        </div>
        <div style={{ flex: 1, overflow: 'auto', padding: '4px 0' }}>
          {listLoading ? (
            <div style={{ textAlign: 'center', padding: 16 }}><Spin size="small" /></div>
          ) : !listData?.files.length ? (
            <div style={{ padding: '12px 8px', textAlign: 'center' }}>
              <Text type="secondary" style={{ fontSize: 11 }}>
                {listData?.exists ? '暂无经验文件' : '经验目录尚未创建, 新建即可'}
              </Text>
            </div>
          ) : (
            listData.files.map((f) => (
              <div
                key={f.name}
                onClick={() => setSelectedFile(f.name)}
                style={{
                  padding: '6px 12px',
                  cursor: 'pointer',
                  background: selectedFile === f.name ? 'var(--accent-soft)' : 'transparent',
                  borderLeft: selectedFile === f.name ? '2px solid var(--accent)' : '2px solid transparent',
                  fontSize: 11,
                  opacity: f.orphan ? 0.5 : f.related_to_factor ? 1 : 0.7,
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
                  {f.orphan ? (
                    <Tooltip title={`孤儿经验: frontmatter 引用的 ${f.factor ? `factor:${f.factor}` : `strategy:${f.strategy}`} 在 research 目录已不存在`}>
                      <ExclamationCircleOutlined style={{ fontSize: 10, color: '#d4380d' }} />
                    </Tooltip>
                  ) : f.related_to_factor ? (
                    <Tooltip title="关联本因子">
                      <StarFilled style={{ fontSize: 9, color: 'var(--accent, #faad14)' }} />
                    </Tooltip>
                  ) : (
                    <FileTextOutlined style={{ fontSize: 10, color: 'var(--muted)' }} />
                  )}
                  <Text
                    delete={f.orphan}
                    style={{ fontSize: 11, fontFamily: 'var(--font-mono)', flex: 1, minWidth: 0 }}
                    ellipsis
                  >
                    {f.name}
                  </Text>
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 4, marginTop: 2, flexWrap: 'wrap' }}>
                  {f.orphan ? (
                    <Tag color="volcano" style={{ fontSize: 9, lineHeight: '14px', margin: 0, padding: '0 4px' }}>
                      孤儿
                    </Tag>
                  ) : null}
                  {f.type ? (
                    <Tag color={TYPE_COLOR[f.type] ?? 'default'} style={{ fontSize: 9, lineHeight: '14px', margin: 0, padding: '0 4px' }}>
                      {f.type}
                    </Tag>
                  ) : null}
                  {f.phase ? (
                    <Tag style={{ fontSize: 9, lineHeight: '14px', margin: 0, padding: '0 4px' }}>{f.phase}</Tag>
                  ) : null}
                  {f.strategy && !f.factor ? (
                    <Tag color="geekblue" style={{ fontSize: 9, lineHeight: '14px', margin: 0, padding: '0 4px' }}>
                      strategy:{f.strategy}
                    </Tag>
                  ) : null}
                </div>
                <Text type="secondary" style={{ fontSize: 10 }}>
                  {(f.size_bytes / 1024).toFixed(1)}K · {f.mtime.slice(5, 16).replace('T', ' ')}
                </Text>
              </div>
            ))
          )}
        </div>
        {listData && (
          <div style={{
            padding: '6px 12px', borderTop: '1px solid var(--line)',
            fontSize: 10, color: 'var(--muted)',
            fontFamily: 'var(--font-mono)', wordBreak: 'break-all',
          }}>
            {listData.dir}
          </div>
        )}
      </div>

      {/* 右: Markdown 编辑器 */}
      <div style={{ flex: 1, display: 'flex', flexDirection: 'column', minWidth: 0, overflow: 'hidden' }}>
        {!selectedFile ? (
          <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
            <Empty description="左侧选择或新建一个经验文件" />
          </div>
        ) : fileLoading ? (
          <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
            <Spin />
          </div>
        ) : (
          <>
            {/* Header: 文件名 + 改名 + 删除 + 保存 */}
            <div style={{
              padding: '8px 16px', borderBottom: '1px solid var(--line)',
              display: 'flex', alignItems: 'center', gap: 8, flexShrink: 0,
              background: 'var(--bg-panel)',
            }}>
              {renameMode ? (
                <>
                  <Input
                    size="small"
                    value={renameValue}
                    autoFocus
                    onChange={(e) => setRenameValue(e.target.value)}
                    onPressEnter={handleRename}
                    style={{ flex: 1, maxWidth: 320, fontFamily: 'var(--font-mono)' }}
                  />
                  <Tooltip title="确认改名">
                    <Button size="small" type="primary" icon={<CheckOutlined />} onClick={handleRename} />
                  </Tooltip>
                  <Tooltip title="取消">
                    <Button size="small" icon={<CloseOutlined />} onClick={() => { setRenameMode(false); setRenameValue(selectedFile); }} />
                  </Tooltip>
                </>
              ) : (
                <>
                  <FileTextOutlined style={{ color: 'var(--muted)' }} />
                  <Text strong style={{ fontFamily: 'var(--font-mono)', fontSize: 13 }}>{selectedFile}</Text>
                  {fileData?.mtime && (
                    <Text type="secondary" style={{ fontSize: 11 }}>
                      mtime: {fileData.mtime.replace('T', ' ')}
                    </Text>
                  )}
                  {dirty && <Text type="warning" style={{ fontSize: 11 }}>● 未保存</Text>}
                </>
              )}
              <div style={{ marginLeft: 'auto', display: 'flex', gap: 6 }}>
                {!renameMode && (
                  <>
                    <Tooltip title="改名">
                      <Button size="small" icon={<EditOutlined />} onClick={() => { setRenameMode(true); setRenameValue(selectedFile); }} />
                    </Tooltip>
                    <Tooltip title="删除">
                      <Button size="small" danger icon={<DeleteOutlined />} onClick={handleDelete} />
                    </Tooltip>
                    <Button
                      size="small" type="primary" icon={<SaveOutlined />}
                      loading={saving} disabled={!dirty} onClick={handleSave}
                    >保存</Button>
                  </>
                )}
              </div>
            </div>

            {/* 编辑区 */}
            <div style={{ flex: 1, padding: 12, minHeight: 0, overflow: 'hidden' }}>
              <TextArea
                value={draftContent}
                onChange={(e) => setDraftContent(e.target.value)}
                style={{
                  height: '100%', resize: 'none',
                  fontFamily: 'var(--font-mono)', fontSize: 12, lineHeight: 1.6,
                }}
              />
            </div>
          </>
        )}
      </div>
    </div>
  );
};

export default ExperiencePool;
