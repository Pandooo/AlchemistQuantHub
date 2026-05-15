import React, { useState } from 'react';
import { Tabs } from 'antd';
import ReportResearch from './ReportResearch';

const Research: React.FC = () => {
  const [activeTab, setActiveTab] = useState('report');

  return (
    <div style={{ flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
      <Tabs
        activeKey={activeTab}
        onChange={setActiveTab}
        style={{ padding: '0 24px' }}
        items={[
          { key: 'report', label: '报告' },
          { key: 'selfbuilt', label: '自建' },
        ]}
      />
      <div style={{ flex: 1, overflow: 'auto' }}>
        {activeTab === 'report' && <ReportResearch />}
        {activeTab === 'selfbuilt' && (
          <div style={{ padding: '80px 24px', textAlign: 'center', color: 'var(--muted)' }}>
            自建因子研究 — 待实现
          </div>
        )}
      </div>
    </div>
  );
};

export default Research;
