import React from 'react';
import { Handle, Position, type NodeProps } from '@xyflow/react';
import { Tag } from 'antd';
import { ExperimentOutlined, AppstoreOutlined, DownOutlined } from '@ant-design/icons';
import { RESEARCH_PROJECT_LABELS } from '../types';
import type { CacheGroupNodeData } from '../buildGraph';

interface Props extends NodeProps {
  data: CacheGroupNodeData;
}

const NODE_W = 220;
const STACK_OFFSET = 5;
const STACK_LAYERS = 3;
const ACCENT = '#3b82f6';

const CacheGroupNode: React.FC<Props> = ({ data, selected }) => {
  const projectLabel = RESEARCH_PROJECT_LABELS[data.researchProject] || data.researchProject || '独立因子';

  return (
    <div
      style={{
        position: 'relative',
        width: NODE_W + STACK_OFFSET * (STACK_LAYERS - 1) + 6,
        height: 76 + STACK_OFFSET * (STACK_LAYERS - 1),
        cursor: 'pointer',
      }}
    >
      {Array.from({ length: STACK_LAYERS - 1 }).map((_, i) => {
        const depth = STACK_LAYERS - 1 - i;
        const offset = STACK_OFFSET * depth;
        return (
          <div
            key={i}
            style={{
              position: 'absolute',
              top: offset,
              left: offset,
              width: NODE_W,
              height: 70,
              background: 'var(--bg-panel)',
              border: `1px solid #94a3b8`,
              borderLeft: `4px solid ${ACCENT}aa`,
              borderRadius: 4,
              opacity: 0.55 - 0.18 * (depth - 1),
              boxShadow: '0 1px 2px rgba(0,0,0,0.04)',
              zIndex: 0,
            }}
          />
        );
      })}

      <div
        style={{
          position: 'absolute',
          top: 0,
          left: 0,
          width: NODE_W,
          height: 70,
          background: 'var(--bg-panel)',
          border: `1.5px solid ${selected ? ACCENT : ACCENT}`,
          borderLeft: `4px solid ${ACCENT}`,
          borderRadius: 4,
          boxShadow: selected
            ? `0 0 0 2px ${ACCENT}55, 0 4px 10px rgba(0,0,0,0.12)`
            : `0 3px 8px ${ACCENT}22`,
          display: 'flex',
          flexDirection: 'column',
          overflow: 'hidden',
          zIndex: 2,
        }}
      >
        <div
          style={{
            background: ACCENT,
            color: '#fff',
            padding: '5px 8px',
            display: 'flex',
            alignItems: 'center',
            gap: 6,
            fontSize: 11,
            fontWeight: 600,
            borderRadius: '2px 2px 0 0',
          }}
        >
          <AppstoreOutlined style={{ fontSize: 12 }} />
          <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
            {projectLabel}
          </span>
        </div>
        <div style={{
          padding: '8px 8px', color: 'var(--muted)', fontSize: 10,
          display: 'flex', alignItems: 'center', gap: 6, flex: 1,
        }}>
          <ExperimentOutlined style={{ color: ACCENT, fontSize: 13 }} />
          <Tag color="blue" style={{ fontSize: 10, margin: 0 }}>×{data.count}</Tag>
          <span style={{ marginLeft: 'auto', fontSize: 10, color: ACCENT, fontWeight: 500 }}>
            <DownOutlined style={{ fontSize: 9, marginRight: 2 }} />展开
          </span>
        </div>
      </div>

      <Handle type="target" position={Position.Left} style={{ background: ACCENT, width: 7, height: 7, top: 35 }} />
      <Handle type="source" position={Position.Right} style={{ background: ACCENT, width: 7, height: 7, top: 35, left: NODE_W }} />
    </div>
  );
};

export default CacheGroupNode;
