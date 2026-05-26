/**
 * ResearchProgress — auto-factor-replicate / auto-strategy-replicate 主线 + 旁路 8 阶段进度的可视化卡片.
 *
 * 用 antd Steps (无交互, 纯展示) 替代命令行原有的 ASCII 表格.
 * 取数: GET {apiPrefix}/research-progress/{itemName} → 优先读 research/catalog.yaml (派生索引)
 *       兜底 _scan_research_<factor|strategy>s 实际目录派生.
 *
 * 阶段顺序由后端 phase_order 返回, 与 plugin 对应命令保持一致.
 */
import React from 'react';
import { Steps, Tag, Typography, Tooltip, Spin, Alert } from 'antd';
import {
  FileTextOutlined, AimOutlined, CodeOutlined, ExperimentOutlined,
  BarChartOutlined, CheckCircleOutlined, AppstoreAddOutlined, BulbOutlined,
} from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '../../api/client';

const { Text } = Typography;

interface Props {
  /** 因子 slug 或策略 slug, 由后端按目录扫描得出 */
  itemName: string;
  /** 后端路由前缀: '/factor' 或 '/strategy' */
  apiPrefix: '/factor' | '/strategy';
  /** 研究管线插件名, 用于标题显示 */
  pluginName?: string;
}

interface ProgressResponse {
  factor_name?: string;
  strategy_name?: string;
  factor_code?: string;
  strategy_code?: string;
  source: 'catalog' | 'scan';
  phases: Record<string, string>;
  phase_order: string[];
  latest_round: string;
  round_count: number;
  spec_version: string;
  source_report: string;
  doc_id: string;
  architecture: string;
  factor_classes_declared: number | null;
  backtest_suspect_latest: boolean | null;
  suspect_count: number | null;
}

type AntStepStatus = 'wait' | 'process' | 'finish' | 'error';

const PHASE_META: Record<string, { label: string; hint: string; icon: React.ReactNode }> = {
  spec:                  { label: 'SPEC',         hint: '规约',          icon: <FileTextOutlined /> },
  align_spec_only:       { label: '对齐(spec)',   hint: 'spec-only 审计', icon: <AimOutlined /> },
  construct:             { label: '构建',          hint: '<*>.py',         icon: <CodeOutlined /> },
  backtest_factors:      { label: '回测(factor)', hint: 'FactorRunner',   icon: <ExperimentOutlined /> },
  backtest_strategies:   { label: '回测(strategy)', hint: '策略复现 (可选)', icon: <BarChartOutlined /> },
  backtest:              { label: '回测',          hint: 'StrategyRunner', icon: <ExperimentOutlined /> },
  align_full:            { label: '对齐(full)',   hint: '差距审计',       icon: <CheckCircleOutlined /> },
  align:                 { label: '对齐',          hint: '差距审计',       icon: <CheckCircleOutlined /> },
  standardize:           { label: '标准化',        hint: 'standard 入库',   icon: <AppstoreAddOutlined /> },
  experience:            { label: '经验沉淀',      hint: '旁路, 写经验池',   icon: <BulbOutlined /> },
};

function mapStatus(raw: string | undefined): AntStepStatus {
  switch ((raw || '').toLowerCase()) {
    case 'completed':
      return 'finish';
    case 'in_progress':
    case 'partial':
      return 'process';
    case 'failed':
      return 'error';
    case 'skipped':
    case 'pending':
    default:
      return 'wait';
  }
}

function statusZh(raw: string | undefined): string {
  switch ((raw || '').toLowerCase()) {
    case 'completed': return '完成';
    case 'in_progress': return '进行中';
    case 'partial': return '部分';
    case 'failed': return '失败';
    case 'skipped': return '跳过';
    case 'pending': return '待办';
    default: return raw || '—';
  }
}

const REBUILD_HINT: Record<Props['apiPrefix'], string> = {
  '/factor': 'agent/plugins/private/auto-factor-replicate/scripts/rebuild_catalog.py',
  '/strategy': 'agent/plugins/private/auto-strategy-replicate/scripts/rebuild_catalog.py',
};

const ResearchProgress: React.FC<Props> = ({ itemName, apiPrefix, pluginName }) => {
  const { data, isLoading, error } = useQuery({
    queryKey: [`${apiPrefix.slice(1)}-research-progress`, itemName],
    queryFn: () => apiFetch<ProgressResponse>(`${apiPrefix}/research-progress/${encodeURIComponent(itemName)}`),
    enabled: !!itemName,
  });

  if (isLoading) {
    return (
      <div style={{ padding: '6px 16px', display: 'flex', justifyContent: 'center' }}>
        <Spin size="small" />
      </div>
    );
  }
  if (error || !data) {
    return null;
  }

  const order = data.phase_order || Object.keys(PHASE_META);
  const completedCount = order.filter((k) => data.phases[k] === 'completed').length;
  let current = order.findIndex((k) => {
    const s = (data.phases[k] || '').toLowerCase();
    return s === 'in_progress' || s === 'partial' || s === 'pending';
  });
  if (current < 0) current = order.length;

  const stepItems = order.map((key) => {
    const meta = PHASE_META[key] || { label: key, hint: '', icon: null };
    const rawStatus = data.phases[key];
    const status = mapStatus(rawStatus);
    return {
      title: (
        <Tooltip title={`${meta.hint} — ${statusZh(rawStatus)}`}>
          <span style={{ fontSize: 12 }}>{meta.label}</span>
        </Tooltip>
      ),
      status,
      icon: meta.icon,
    };
  });

  const declaredCls = data.factor_classes_declared;

  return (
    <div style={{
      padding: '8px 16px 6px',
      borderBottom: '1px solid var(--line)',
      background: 'var(--bg-panel)',
    }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6, fontSize: 11, flexWrap: 'wrap' }}>
        <Text strong style={{ fontSize: 12 }}>{pluginName || '研究流程进度'}</Text>
        <Tag color="blue" style={{ margin: 0, fontSize: 10 }}>
          {completedCount}/{order.length} 阶段
        </Tag>
        {data.latest_round && (
          <Tag color="orange" style={{ margin: 0, fontSize: 10 }}>
            {data.latest_round}{data.round_count > 1 ? ` / 共${data.round_count}轮` : ''}
          </Tag>
        )}
        {data.architecture && (
          <Tag style={{ margin: 0, fontSize: 10 }}>{data.architecture}</Tag>
        )}
        {declaredCls != null && (
          <Tooltip title="SPEC 声明的类数量">
            <Tag style={{ margin: 0, fontSize: 10 }}>{declaredCls} cls</Tag>
          </Tooltip>
        )}
        {data.spec_version && (
          <Tag style={{ margin: 0, fontSize: 10 }}>SPEC v{data.spec_version}</Tag>
        )}
        {data.suspect_count != null && data.suspect_count > 0 && (
          <Tooltip title="最近回测含可疑因子数 (业务嗅探)">
            <Tag color="red" style={{ margin: 0, fontSize: 10 }}>
              ⚠ {data.suspect_count} suspect
            </Tag>
          </Tooltip>
        )}
        <Tag
          style={{ margin: 0, fontSize: 10, marginLeft: 'auto' }}
          color={data.source === 'catalog' ? 'green' : 'default'}
        >
          数据源: {data.source === 'catalog' ? 'catalog.yaml' : 'scan-fallback'}
        </Tag>
      </div>

      <Steps
        size="small"
        current={current}
        items={stepItems}
        style={{ marginTop: 4 }}
      />

      {data.source === 'scan' && (
        <Alert
          type="info"
          showIcon
          style={{ marginTop: 6, padding: '2px 8px', fontSize: 11 }}
          message={
            <Text style={{ fontSize: 11 }}>
              进度由实际目录扫描派生; 跑
              <Text code style={{ fontSize: 11 }}> {REBUILD_HINT[apiPrefix]} </Text>
              可拿 catalog.yaml 精确状态.
            </Text>
          }
        />
      )}
    </div>
  );
};

export default ResearchProgress;
