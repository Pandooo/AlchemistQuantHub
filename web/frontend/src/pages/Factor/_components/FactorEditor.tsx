/**
 * FactorEditor — FactorWorkbench 编辑 tab: standard 因子 factor.py Monaco 编辑 + 保存
 * 通用 Monaco/dirty/保存 UI 由 shared/CodeEditor 提供, 本组件仅负责拉取 + 保存 API.
 */
import React from 'react';
import { Typography, Tag } from 'antd';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { apiFetch } from '../../../api/client';
import CodeEditor from '../../../components/shared/CodeEditor';

const { Text } = Typography;

interface Props {
  factor: { code: string; name: string; path: string; style: string };
}

interface DetailResponse {
  code: string;
  factor_code: string;
  error?: string;
}

const FactorEditor: React.FC<Props> = ({ factor }) => {
  const queryClient = useQueryClient();
  const { data, isLoading } = useQuery({
    queryKey: ['factor-detail', factor.name],
    queryFn: () => apiFetch<DetailResponse>(`/factor/detail/${factor.name}`),
    enabled: !!factor.name,
  });

  const handleSave = async (code: string) => {
    const res = await apiFetch<{ ok?: boolean; path?: string; error?: string }>(
      `/factor/detail/${factor.name}/save`,
      { method: 'POST', body: JSON.stringify({ code }) },
    );
    if (!res.ok) throw new Error(res.error || '未知错误');
    await queryClient.invalidateQueries({ queryKey: ['factor-detail', factor.name] });
  };

  return (
    <CodeEditor
      code={data?.code ?? ''}
      editorKey={factor.name}
      loading={isLoading}
      title={
        <>
          <Text strong style={{ fontFamily: 'var(--font-mono)' }}>{factor.code}</Text>
          <Text type="secondary">{factor.path}/factor.py</Text>
        </>
      }
      rightExtra={<Tag style={{ fontSize: 11, margin: 0 }}>{factor.style}</Tag>}
      onSave={handleSave}
    />
  );
};

export default FactorEditor;
