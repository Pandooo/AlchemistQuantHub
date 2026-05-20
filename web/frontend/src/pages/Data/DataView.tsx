import React from 'react';
import OverviewCards, { useOverviewQuery } from './_components/OverviewCards';
import DAGCanvas from './_components/DAGCanvas';

const DataView: React.FC = () => {
  const { data: overview } = useOverviewQuery();

  return (
    <div style={{ flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden', minHeight: 0 }}>
      <div style={{ padding: '16px 24px 0', flexShrink: 0 }}>
        <OverviewCards data={overview} />
      </div>
      <div style={{ flex: 1, minHeight: 0, display: 'flex', flexDirection: 'column', borderTop: '1px solid var(--line)' }}>
        <DAGCanvas />
      </div>
    </div>
  );
};

export default DataView;
