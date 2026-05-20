import React from 'react';
import { Handle, Position, type NodeProps } from '@xyflow/react';
import { Tag } from 'antd';
import { DownOutlined, RightOutlined, HddOutlined } from '@ant-design/icons';
import type { RawNodeData } from '../buildGraph';
import { SOURCE_LABELS } from '../types';

interface Props extends NodeProps {
  data: RawNodeData;
}

const RawNode: React.FC<Props> = ({ data, selected }) => {
  const isSource = data.kind === 'raw_source';
  const bg = isSource ? '#475569' : '#64748b';
  const accent = isSource ? '#94a3b8' : '#cbd5e1';

  return (
    <div
      style={{
        background: 'var(--bg-panel)',
        border: `1px solid ${selected ? accent : 'var(--line)'}`,
        borderLeft: `4px solid ${bg}`,
        borderRadius: 4,
        boxShadow: selected ? `0 0 0 2px ${accent}66` : '0 1px 2px rgba(0,0,0,0.06)',
        width: 220,
        minHeight: isSource ? 64 : 44,
        fontSize: 11,
        display: 'flex',
        flexDirection: 'column',
      }}
    >
      <div
        style={{
          background: bg,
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
        {isSource ? (
          <>
            {data.expanded ? <DownOutlined style={{ fontSize: 10 }} /> : <RightOutlined style={{ fontSize: 10 }} />}
            <HddOutlined style={{ fontSize: 11 }} />
            <span>{data.label}</span>
            {SOURCE_LABELS[data.source] && (
              <span style={{ opacity: 0.8, fontWeight: 400, fontSize: 10, marginLeft: 'auto' }}>
                {SOURCE_LABELS[data.source]}
              </span>
            )}
          </>
        ) : (
          <>
            <span style={{ fontFamily: 'var(--font-mono)', fontSize: 10 }}>{data.label}</span>
          </>
        )}
      </div>
      {isSource ? (
        <div style={{ padding: '6px 8px', color: 'var(--muted)', fontSize: 10 }}>
          <Tag style={{ fontSize: 9, margin: 0, marginRight: 4 }}>{data.datasetCount}</Tag>
          数据集 · {data.mtime}
        </div>
      ) : (
        data.sublabel && (
          <div style={{ padding: '2px 8px 4px', color: 'var(--muted)', fontSize: 10, lineHeight: 1.3 }}>
            {data.sublabel}
          </div>
        )
      )}
      <Handle type="target" position={Position.Left} style={{ background: '#94a3b8', width: 6, height: 6 }} />
      <Handle type="source" position={Position.Right} style={{ background: '#94a3b8', width: 6, height: 6 }} />
    </div>
  );
};

export default RawNode;
