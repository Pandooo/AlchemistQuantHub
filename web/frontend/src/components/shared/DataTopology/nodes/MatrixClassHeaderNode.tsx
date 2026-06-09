import React from 'react';
import type { NodeProps } from '@xyflow/react';
import type { MatrixClassHeaderData } from '../buildGraph';

interface Props extends NodeProps {
  data: MatrixClassHeaderData;
}

const MatrixClassHeaderNode: React.FC<Props> = ({ data }) => {
  return (
    <div
      style={{
        width: 220,
        height: 28,
        display: 'flex',
        alignItems: 'center',
        gap: 6,
        padding: '0 8px',
        borderBottom: `2px solid ${data.color}`,
        userSelect: 'none',
        pointerEvents: 'none',
      }}
    >
      <span
        style={{
          width: 8,
          height: 8,
          borderRadius: 2,
          background: data.color,
          flexShrink: 0,
        }}
      />
      <span style={{ fontSize: 11, fontWeight: 600, color: data.color }}>
        {data.label}
      </span>
      <span style={{ fontSize: 10, color: 'var(--muted)', marginLeft: 'auto' }}>
        ×{data.count}
      </span>
    </div>
  );
};

export default MatrixClassHeaderNode;
