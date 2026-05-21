import React from 'react';
import { Handle, Position, type NodeProps } from '@xyflow/react';
import { Tag, Tooltip } from 'antd';
import {
  ExperimentOutlined, CheckCircleOutlined, WarningOutlined, CloseCircleOutlined,
  EditOutlined,
} from '@ant-design/icons';
import type { CacheNodeData } from '../buildGraph';
import { STYLE_COLORS } from '../types';

interface Props extends NodeProps {
  data: CacheNodeData;
}

const STATUS_ICON: Record<string, React.ReactNode> = {
  ok: <CheckCircleOutlined style={{ color: '#10b981' }} />,
  stale: <WarningOutlined style={{ color: '#d97706' }} />,
  missing: <CloseCircleOutlined style={{ color: '#dc2626' }} />,
};

const CacheNode: React.FC<Props> = ({ data, selected }) => {
  const accent = STYLE_COLORS[data.style] || STYLE_COLORS.other;
  const shortName = data.label.length > 26 ? data.label.slice(0, 24) + '…' : data.label;
  const isResearch = data.is_research === true;

  return (
    <div
      style={{
        background: 'var(--bg-panel)',
        border: `1px solid ${selected ? accent : 'var(--line)'}`,
        borderLeft: `4px solid ${accent}`,
        borderRadius: 4,
        boxShadow: selected ? `0 0 0 2px ${accent}55` : '0 1px 2px rgba(0,0,0,0.06)',
        // 研究因子: 虚线轮廓 + 半透明斜纹背景, 视觉明显区别于已入库 cache
        outline: isResearch ? `1.5px dashed ${accent}` : undefined,
        outlineOffset: isResearch ? 2 : undefined,
        backgroundImage: isResearch
          ? `repeating-linear-gradient(135deg, transparent 0 6px, ${accent}11 6px 7px)`
          : undefined,
        width: 220,
        minHeight: 56,
        display: 'flex',
        flexDirection: 'column',
      }}
    >
      <div
        style={{
          background: accent,
          color: '#fff',
          padding: '4px 8px',
          display: 'flex',
          alignItems: 'center',
          gap: 6,
          fontSize: 11,
          fontWeight: 600,
          borderRadius: '2px 2px 0 0',
        }}
      >
        {isResearch ? <EditOutlined style={{ fontSize: 11 }} /> : <ExperimentOutlined style={{ fontSize: 11 }} />}
        <span style={{ fontFamily: 'var(--font-mono)', fontSize: 10 }}>{shortName}</span>
        {isResearch ? (
          <Tooltip title="研究中 (未入库, 虚拟节点)">
            <span style={{ marginLeft: 'auto', fontSize: 9, opacity: 0.9 }}>研究</span>
          </Tooltip>
        ) : (
          <Tooltip title={data.status}>
            <span style={{ marginLeft: 'auto', fontSize: 10 }}>{STATUS_ICON[data.status]}</span>
          </Tooltip>
        )}
      </div>
      <div style={{ padding: '4px 8px', color: 'var(--muted)', fontSize: 10, display: 'flex', alignItems: 'center', gap: 4 }}>
        <Tag style={{ fontSize: 9, margin: 0 }}>{data.style}</Tag>
        <span style={{ marginLeft: 'auto', fontFamily: 'var(--font-mono)' }}>
          {isResearch ? 'research' : (data.last_date || '-')}
        </span>
      </div>
      <Handle type="target" position={Position.Left} style={{ background: accent, width: 6, height: 6 }} />
      <Handle type="source" position={Position.Right} style={{ background: accent, width: 6, height: 6 }} />
    </div>
  );
};

export default CacheNode;
