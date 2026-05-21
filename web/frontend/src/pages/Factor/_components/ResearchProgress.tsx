/**
 * ResearchProgress — auto-factor 主线 + 旁路 8 阶段进度的可视化卡片.
 *
 * 用 antd Steps (无交互, 纯展示) 替代 auto-factor:factor 命令原有的 ASCII 表格.
 * 取数: GET /factor/research-progress/{factor_name} → 优先读 factor/research/catalog.yaml.
 *
 * 阶段排列 (与 auto-factor:factor 命令一致):
 *   spec → align_spec_only → construct → backtest_factors → backtest_strategies
 *   → align_full → standardize → experience
 *
 * 顶部右侧用 Tag 优雅展示 round 信息: latest_round / round_count / suspect_count.
 */
import React from 'react';
import { Steps, Tag, Typography, Tooltip, Spin, Alert } from 'antd';
import {
  FileTextOutlined, AimOutlined, CodeOutlined, ExperimentOutlined,
  BarChartOutlined, CheckCircleOutlined, AppstoreAddOutlined, BulbOutlined,
} from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '../../../api/client';

const { Text } = Typography;

interface Props {
  factorName: string;
}

interface ProgressResponse {
  factor_name: string;
  factor_code: string;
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

// 阶段元数据: label / 简短 hint / icon. 顺序由后端 phase_order 控制.
const PHASE_META: Record<string, { label: string; hint: string; icon: React.ReactNode }> = {
  spec:                  { label: 'SPEC',         hint: '规约',          icon: <FileTextOutlined /> },
  align_spec_only:       { label: '对齐(spec)',   hint: 'spec-only 审计', icon: <AimOutlined /> },
  construct:             { label: '构建',          hint: 'factor.py',      icon: <CodeOutlined /> },
  backtest_factors:      { label: '回测(factor)', hint: 'FactorRunner',   icon: <ExperimentOutlined /> },
  backtest_strategies:   { label: '回测(strategy)', hint: '策略复现 (可选)', icon: <BarChartOutlined /> },
  align_full:            { label: '对齐(full)',   hint: '七层差距审计',   icon: <CheckCircleOutlined /> },
  standardize:           { label: '标准化',        hint: 'standard 入库',   icon: <AppstoreAddOutlined /> },
  experience:            { label: '经验沉淀',      hint: '旁路, 写经验池',   icon: <BulbOutlined /> },
};

/** 后端字符串状态 → antd Steps status */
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

/** 中文状态短语 (副标题用) */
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

const ResearchProgress: React.FC<Props> = ({ factorName }) => {
  const { data, isLoading, error } = useQuery({
    queryKey: ['factor-research-progress', factorName],
    queryFn: () => apiFetch<ProgressResponse>(`/factor/research-progress/${factorName}`),
    enabled: !!factorName,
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
  // current = 第一个 process 或 wait (不算 skipped)
  let current = order.findIndex((k) => {
    const s = (data.phases[k] || '').toLowerCase();
    return s === 'in_progress' || s === 'partial' || s === 'pending';
  });
  if (current < 0) current = order.length;  // 全部完成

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

  return (
    <div style={{
      padding: '8px 16px 6px',
      borderBottom: '1px solid var(--line)',
      background: 'var(--bg-panel)',
    }}>
      {/* 顶部行: 进度概要 + round Tags */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6, fontSize: 11, flexWrap: 'wrap' }}>
        <Text strong style={{ fontSize: 12 }}>研究流程进度</Text>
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
        {data.factor_classes_declared != null && (
          <Tooltip title="SPEC 声明的 Factor 类数量">
            <Tag style={{ margin: 0, fontSize: 10 }}>{data.factor_classes_declared} cls</Tag>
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

      {/* Steps: 无交互 (size=small, type=default; 不传 onChange) */}
      <Steps
        size="small"
        current={current}
        items={stepItems}
        style={{ marginTop: 4 }}
      />

      {/* 若 scan-fallback, 提示用户跑 rebuild_catalog 拿更精确数据 */}
      {data.source === 'scan' && (
        <Alert
          type="info"
          showIcon
          style={{ marginTop: 6, padding: '2px 8px', fontSize: 11 }}
          message={
            <Text style={{ fontSize: 11 }}>
              进度由 factor.py / rounds/ 目录派生; 跑
              <Text code style={{ fontSize: 11 }}> agent/plugins/auto-factor/skills/factor/scripts/rebuild_catalog.py </Text>
              可拿 catalog.yaml 精确状态.
            </Text>
          }
        />
      )}
    </div>
  );
};

export default ResearchProgress;
