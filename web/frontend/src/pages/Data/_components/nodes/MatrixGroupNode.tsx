import React from 'react';
import { Handle, Position, type NodeProps } from '@xyflow/react';
import { Tag } from 'antd';
import { TableOutlined, AppstoreOutlined, DownOutlined } from '@ant-design/icons';
import { SOURCE_LABELS } from '../types';
import type { MatrixGroupNodeData } from '../buildGraph';

interface Props extends NodeProps {
  data: MatrixGroupNodeData;
}

const ACCENT = '#0d9488';
const NODE_W = 220;
const STACK_OFFSET = 5;     // 每层后移像素
const STACK_LAYERS = 3;     // 视觉堆叠层数 (最底色最浅)

const MatrixGroupNode: React.FC<Props> = ({ data, selected }) => {
  return (
    <div
      style={{
        position: 'relative',
        width: NODE_W + STACK_OFFSET * (STACK_LAYERS - 1) + 6,
        height: 76 + STACK_OFFSET * (STACK_LAYERS - 1),
        cursor: 'pointer',
      }}
    >
      {/* 底部堆叠装饰层 (从远到近) */}
      {Array.from({ length: STACK_LAYERS - 1 }).map((_, i) => {
        const depth = STACK_LAYERS - 1 - i; // 2, 1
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

      {/* 主卡片 (前景) */}
      <div
        style={{
          position: 'absolute',
          top: 0,
          left: 0,
          width: NODE_W,
          height: 70,
          background: 'var(--bg-panel)',
          border: `1.5px solid ${selected ? ACCENT : '#0d9488'}`,
          borderLeft: `4px solid ${ACCENT}`,
          borderRadius: 4,
          boxShadow: selected
            ? `0 0 0 2px ${ACCENT}55, 0 4px 10px rgba(13,148,136,0.18)`
            : '0 3px 8px rgba(13,148,136,0.12)',
          display: 'flex',
          flexDirection: 'column',
          overflow: 'hidden',
          zIndex: 2,
        }}
      >
        <div
          style={{
            background: `linear-gradient(90deg, ${ACCENT}, #14b8a6)`,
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
          <span>{data.label} 数据组</span>
          {SOURCE_LABELS[data.source] && (
            <span style={{ opacity: 0.85, fontWeight: 400, fontSize: 10, marginLeft: 'auto' }}>
              {SOURCE_LABELS[data.source]}
            </span>
          )}
        </div>
        <div style={{
          padding: '8px 8px', color: 'var(--muted)', fontSize: 10,
          display: 'flex', alignItems: 'center', gap: 6, flex: 1,
        }}>
          <TableOutlined style={{ color: ACCENT, fontSize: 13 }} />
          <Tag color="cyan" style={{ fontSize: 10, margin: 0 }}>×{data.count}</Tag>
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

export default MatrixGroupNode;
