/**
 * FactorEditor — FactorWorkbench 编辑 tab.
 *
 * 左右二分:
 *  - 左: standard factor.py Monaco 编辑 (CodeEditor)
 *  - 右: 基础信息表单 (factor_code/factor_name/category/origin/author/description)
 *
 * 两侧任一保存都会触发后端同步:
 *  factor.py (class Factor 属性) ↔ MANIFEST.json ↔ catalog.yaml ↔ registry.yaml ↔ cache _registry.json
 *
 * 安全机制:
 *  - factor_code 改名 → 后端先做跨 source 唯一性预检 (FactorRegistry); 同时弹窗确认
 *  - factor_code / category 变化 → 涉及 factor/standard + .data/cache 目录搬迁, 必须用户确认
 *  - 协议: 后端默认 confirm=false, 触发上述场景时返回 needs_confirmation + plan, 不落盘;
 *    用户在弹窗里确认 → 重发 confirm=true 才真正执行
 */
import React, { useEffect, useState } from 'react';
import { Typography, Tag, Form, Input, Select, Button, Spin, Modal, message } from 'antd';
import { SaveOutlined, ReloadOutlined, ExclamationCircleFilled } from '@ant-design/icons';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { apiFetch, ApiError } from '../../../api/client';
import CodeEditor from '../../../components/shared/CodeEditor';

const { Text } = Typography;
const { TextArea } = Input;

interface Props {
  factor: { code: string; name: string; path: string; style: string };
}

interface DetailResponse {
  code: string;
  factor_code: string;
  error?: string;
}

interface FactorMeta {
  factor_code: string;
  factor_name: string;
  category: string;
  origin: string;
  author: string;
  description: string;
}

interface RelocationPlan {
  rename_dir: boolean;
  move_category: boolean;
  old_standard_dir: string;
  new_standard_dir: string;
  old_cache_dir: string;
  new_cache_dir: string;
  old_standard_path: string;
  new_standard_path: string;
}

interface NeedsConfirmation {
  ok: false;
  needs_confirmation: true;
  rename: boolean;
  category_change: boolean;
  current_factor_code: string;
  current_category: string;
  new_factor_code: string;
  new_category: string;
  plan: RelocationPlan;
}

interface SyncReport {
  ok: true;
  meta?: FactorMeta;
  moved?: boolean;
  factor_py?: { path: string; changed: boolean; missing_attrs: string[] };
  manifest?: { path: string; updated: boolean };
  catalog?: { path: string; updated: boolean };
  registry?: { path?: string | null; updated: boolean };
  cache_registry?: { path?: string | null; updated: boolean };
  relocation?: { moved: boolean; from?: string; to?: string; cache_moved?: boolean };
}

type MetaResponse = (SyncReport & { meta: FactorMeta }) | NeedsConfirmation;

const ORIGIN_OPTIONS = [
  { value: 'research_replication', label: 'research_replication — 研报复现' },
  { value: 'matrix_derived', label: 'matrix_derived — matrix 加工' },
  { value: 'self_built', label: 'self_built — 自建' },
];

// 与 FactorWorkbench STYLE_COLORS 同步; 修改 category 会触发目录搬迁, 故限定为固定枚举
const CATEGORY_OPTIONS = [
  { value: 'value', label: 'value — 价值' },
  { value: 'momentum', label: 'momentum — 动量' },
  { value: 'reversal', label: 'reversal — 反转' },
  { value: 'volatility', label: 'volatility — 波动率' },
  { value: 'quality', label: 'quality — 质量' },
  { value: 'growth', label: 'growth — 成长' },
  { value: 'profit', label: 'profit — 盈利' },
  { value: 'liquidity', label: 'liquidity — 流动性' },
  { value: 'sentiment', label: 'sentiment — 情绪' },
  { value: 'size', label: 'size — 规模' },
  { value: 'beta', label: 'beta — beta' },
  { value: 'other', label: 'other — 其他' },
];

function describeChange(c: NeedsConfirmation): React.ReactNode {
  const items: React.ReactNode[] = [];
  if (c.rename) {
    items.push(
      <li key="rename">
        <Text>factor_code: </Text>
        <Text code>{c.current_factor_code}</Text>
        <Text> → </Text>
        <Text code>{c.new_factor_code}</Text>
      </li>,
    );
  }
  if (c.category_change) {
    items.push(
      <li key="cat">
        <Text>category: </Text>
        <Text code>{c.current_category}</Text>
        <Text> → </Text>
        <Text code>{c.new_category}</Text>
      </li>,
    );
  }
  return (
    <div style={{ fontSize: 13, lineHeight: 1.7 }}>
      <p style={{ marginBottom: 8 }}>
        本次修改涉及<Text strong>目录搬迁</Text>, 将影响:
      </p>
      <ul style={{ paddingLeft: 18, marginBottom: 12 }}>{items}</ul>
      <div style={{
        fontSize: 12, fontFamily: 'var(--font-mono)',
        background: 'var(--surface-subtle)', padding: 10, borderRadius: 6,
        whiteSpace: 'pre-wrap', wordBreak: 'break-all',
      }}>
        <div>standard: {c.plan.old_standard_dir}</div>
        <div>      → {c.plan.new_standard_dir}</div>
        <div style={{ marginTop: 4 }}>cache:    {c.plan.old_cache_dir}</div>
        <div>      → {c.plan.new_cache_dir}</div>
      </div>
      <Text type="secondary" style={{ fontSize: 11 }}>
        操作: 优先 git mv (保留历史), 失败 fallback shutil.move; cache 目录直接搬迁.
      </Text>
    </div>
  );
}

const FactorEditor: React.FC<Props> = ({ factor }) => {
  const qc = useQueryClient();

  const { data: detail, isLoading: detailLoading } = useQuery({
    queryKey: ['factor-detail', factor.name],
    queryFn: () => apiFetch<DetailResponse>(`/factor/detail/${factor.name}`),
    enabled: !!factor.name,
  });

  const { data: serverMeta, isLoading: metaLoading } = useQuery({
    queryKey: ['factor-meta', factor.name],
    queryFn: () => apiFetch<FactorMeta>(`/factor/detail/${factor.name}/meta`),
    enabled: !!factor.name,
  });

  const [form] = Form.useForm<FactorMeta>();
  const [formDirty, setFormDirty] = useState(false);
  const [savingMeta, setSavingMeta] = useState(false);

  useEffect(() => {
    if (serverMeta) {
      form.setFieldsValue(serverMeta);
      setFormDirty(false);
    }
  }, [serverMeta, form]);

  const invalidateAll = () => {
    qc.invalidateQueries({ queryKey: ['factor-detail', factor.name] });
    qc.invalidateQueries({ queryKey: ['factor-meta', factor.name] });
    qc.invalidateQueries({ queryKey: ['factor-catalog'] });
  };

  /**
   * 两步提交: 先 confirm=false 探测; 若 needs_confirmation 弹窗 → 二次 confirm=true 执行.
   * 后端任意错误 (含 409 factor_code 冲突) 走 throw 链, 由 caller 提示.
   */
  const submitWithConfirm = async <T,>(
    url: string,
    body: object,
    successMsg: string,
  ): Promise<T | null> => {
    const first = await apiFetch<MetaResponse>(url, {
      method: 'POST',
      body: JSON.stringify({ ...body, confirm: false }),
    });
    if (!first.ok && first.needs_confirmation) {
      const confirmed = await new Promise<boolean>((resolve) => {
        Modal.confirm({
          title: '确认目录搬迁',
          icon: <ExclamationCircleFilled style={{ color: '#d97706' }} />,
          width: 600,
          content: describeChange(first),
          okText: '确认搬迁并保存',
          cancelText: '取消',
          okButtonProps: { danger: true },
          onOk: () => resolve(true),
          onCancel: () => resolve(false),
        });
      });
      if (!confirmed) return null;
      const second = await apiFetch<MetaResponse>(url, {
        method: 'POST',
        body: JSON.stringify({ ...body, confirm: true }),
      });
      message.success(successMsg);
      return second as T;
    }
    message.success(successMsg);
    return first as T;
  };

  const handleSaveCode = async (code: string) => {
    try {
      const r = await submitWithConfirm(
        `/factor/detail/${factor.name}/save`,
        { code },
        '脚本已保存, 元数据反向同步完成',
      );
      if (r) invalidateAll();
    } catch (e) {
      const msg = e instanceof ApiError ? e.message : e instanceof Error ? e.message : String(e);
      throw new Error(msg);
    }
  };

  const handleSaveMeta = async () => {
    let values: FactorMeta;
    try {
      values = await form.validateFields();
    } catch {
      return; // 字段错误已由 antd 高亮
    }
    setSavingMeta(true);
    try {
      const r = await submitWithConfirm(
        `/factor/detail/${factor.name}/meta`,
        values,
        '基础信息已保存, 5 处注册同步完成',
      );
      if (r) {
        invalidateAll();
        setFormDirty(false);
      }
    } catch (e) {
      const msg = e instanceof ApiError ? e.message : e instanceof Error ? e.message : String(e);
      message.error(`保存失败: ${msg}`);
    } finally {
      setSavingMeta(false);
    }
  };

  const handleResetMeta = () => {
    if (serverMeta) form.setFieldsValue(serverMeta);
    setFormDirty(false);
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'row', height: '100%', minHeight: 0 }}>
      {/* 左: 脚本编辑 */}
      <div style={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column' }}>
        <CodeEditor
          code={detail?.code ?? ''}
          editorKey={factor.name}
          loading={detailLoading}
          title={
            <>
              <Text strong style={{ fontFamily: 'var(--font-mono)' }}>{factor.code}</Text>
              <Text type="secondary">{factor.path}/factor.py</Text>
            </>
          }
          rightExtra={<Tag style={{ fontSize: 11, margin: 0 }}>{factor.style}</Tag>}
          onSave={handleSaveCode}
        />
      </div>

      {/* 右: 基础信息表单 */}
      <div style={{
        width: 360, minWidth: 320, borderLeft: '1px solid var(--line)',
        display: 'flex', flexDirection: 'column', background: 'var(--bg-panel)',
        overflow: 'hidden',
      }}>
        <div style={{
          padding: '8px 16px', borderBottom: '1px solid var(--line)',
          display: 'flex', flexDirection: 'column', gap: 2, flexShrink: 0,
        }}>
          <Text strong style={{ fontSize: 13 }}>基础信息</Text>
          <Text type="secondary" style={{ fontSize: 11 }}>
            同步 factor.py · MANIFEST · catalog · registry · cache
          </Text>
        </div>

        <div style={{ flex: 1, overflow: 'auto', padding: 16, minHeight: 0 }}>
          {metaLoading ? (
            <div style={{ textAlign: 'center', padding: 32 }}><Spin /></div>
          ) : (
            <Form
              form={form}
              layout="vertical"
              size="small"
              onValuesChange={() => setFormDirty(true)}
            >
              <Form.Item
                name="factor_code"
                label={<>factor_code <Text type="warning" style={{ fontSize: 10 }}>(改名会触发目录搬迁 + 唯一性校验)</Text></>}
                rules={[{ required: true, message: 'factor_code 不能为空' }]}
              >
                <Input style={{ fontFamily: 'var(--font-mono)' }} />
              </Form.Item>

              <Form.Item
                name="factor_name"
                label="factor_name"
                rules={[{ required: true, message: 'factor_name 不能为空' }]}
              >
                <Input placeholder="中文标签, 例: 净利润TTM同比" />
              </Form.Item>

              <Form.Item
                name="category"
                label={<>category <Text type="warning" style={{ fontSize: 10 }}>(变动会触发目录搬迁)</Text></>}
                rules={[{ required: true, message: 'category 不能为空' }]}
                tooltip="表单使用小写枚举; 保存到 factor.py class 时会自动转大写"
              >
                <Select options={CATEGORY_OPTIONS} placeholder="选择因子风格" showSearch optionFilterProp="value" />
              </Form.Item>

              <Form.Item name="origin" label="origin">
                <Select options={ORIGIN_OPTIONS} allowClear />
              </Form.Item>

              <Form.Item name="author" label="author">
                <Input />
              </Form.Item>

              <Form.Item name="description" label="description">
                <TextArea autoSize={{ minRows: 3, maxRows: 8 }} />
              </Form.Item>
            </Form>
          )}
        </div>

        <div style={{
          padding: '8px 16px', borderTop: '1px solid var(--line)',
          display: 'flex', justifyContent: 'flex-end', gap: 8, flexShrink: 0,
        }}>
          <Button
            size="small"
            icon={<ReloadOutlined />}
            disabled={!formDirty || metaLoading}
            onClick={handleResetMeta}
          >
            重置
          </Button>
          <Button
            size="small"
            type="primary"
            icon={<SaveOutlined />}
            loading={savingMeta}
            disabled={!formDirty || metaLoading}
            onClick={handleSaveMeta}
          >
            保存
          </Button>
        </div>
      </div>
    </div>
  );
};

export default FactorEditor;
