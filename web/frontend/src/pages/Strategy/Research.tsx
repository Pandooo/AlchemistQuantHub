import React, { useState } from 'react';
import { Tabs } from 'antd';
import ReportResearch from '../../components/shared/ReportResearch';
import SelfBuiltResearch from './SelfBuiltResearch';

const Research: React.FC = () => {
  const [activeTab, setActiveTab] = useState('selfbuilt');

  return (
    <div style={{ flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
      <Tabs
        activeKey={activeTab}
        onChange={setActiveTab}
        style={{ padding: '0 24px' }}
        items={[
          { key: 'selfbuilt', label: '自建' },
          { key: 'report', label: '报告' },
        ]}
      />
      <div style={{ flex: 1, overflow: 'auto' }}>
        {activeTab === 'selfbuilt' && <SelfBuiltResearch />}
        {activeTab === 'report' && <ReportResearch />}
      </div>
    </div>
  );
};

export default Research;
