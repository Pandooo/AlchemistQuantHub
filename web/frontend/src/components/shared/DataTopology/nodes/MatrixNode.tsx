import React from 'react';
import { Handle, Position, type NodeProps } from '@xyflow/react';
import { Tag } from 'antd';
import { TableOutlined } from '@ant-design/icons';
import type { MatrixNodeData } from '../buildGraph';
import { MATRIX_CLASS_COLORS, MATRIX_CLASS_LABELS } from '../types';

interface Props extends NodeProps {
  data: MatrixNodeData;
}

const MatrixNode: React.FC<Props> = ({ data, selected }) => {
  const accent = MATRIX_CLASS_COLORS[data.matrixClass] || '#0d9488';
  const shortName = data.label.length > 28 ? data.label.slice(0, 26) + '…' : data.label;

  return (
    <div
      style={{
        background: 'var(--bg-panel)',
        border: `1px solid ${selected ? accent : 'var(--line)'}`,
        borderLeft: `4px solid ${accent}`,
        borderRadius: 4,
        boxShadow: selected ? `0 0 0 2px ${accent}55` : '0 1px 2px rgba(0,0,0,0.06)',
        width: 220,
        minHeight: 64,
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
        <TableOutlined style={{ fontSize: 11 }} />
        <span style={{ fontFamily: 'var(--font-mono)', fontSize: 10 }}>{shortName}</span>
      </div>
      <div style={{ padding: '6px 8px', color: 'var(--muted)', fontSize: 10, display: 'flex', gap: 4, alignItems: 'center' }}>
        <Tag color="blue" style={{ fontSize: 9, margin: 0 }}>{data.source}</Tag>
        {data.frequency && <Tag style={{ fontSize: 9, margin: 0 }}>{data.frequency}</Tag>}
        <span style={{ marginLeft: 'auto' }}>{data.size_mb}M</span>
      </div>
      <Handle type="target" position={Position.Left} style={{ background: accent, width: 6, height: 6 }} />
      <Handle type="source" position={Position.Right} style={{ background: accent, width: 6, height: 6 }} />
    </div>
  );
};

export default MatrixNode;
