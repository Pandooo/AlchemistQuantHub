import React from 'react';
import { Routes, Route, useLocation, useNavigate, Navigate } from 'react-router-dom';
import { Menu } from 'antd';
import {
  SearchOutlined,
  FundOutlined,
  DeploymentUnitOutlined,
  SyncOutlined,
} from '@ant-design/icons';
import Research from './Research';
import StrategyWorkbench from './StrategyWorkbench';
import Pipeline from './Pipeline';

const SIDEBAR_ITEMS = [
  { key: '/strategy/research', label: '研究', icon: <SearchOutlined /> },
  { key: '/strategy/workbench', label: '策略', icon: <FundOutlined /> },
  { key: '/strategy/pipeline', label: '管线', icon: <SyncOutlined /> },
];

const StrategyPage: React.FC = () => {
  const location = useLocation();
  const navigate = useNavigate();

  const selectedKey =
    SIDEBAR_ITEMS.find((it) => location.pathname.startsWith(it.key))?.key ?? '/strategy/research';

  return (
    <div style={{ display: 'flex', flex: 1, overflow: 'hidden' }}>
      <div
        style={{
          background: 'var(--bg-sidebar)',
          borderRight: '1px solid var(--line)',
        }}
      >
        <Menu
          mode="inline"
          inlineCollapsed
          selectedKeys={[selectedKey]}
          onClick={({ key }) => navigate(key as string)}
          items={SIDEBAR_ITEMS}
          style={{ height: '100%', borderRight: 0, background: 'transparent' }}
        />
      </div>

      <div style={{ flex: 1, overflow: 'hidden', display: 'flex', flexDirection: 'column', minHeight: 0 }}>
        <Routes>
          <Route index element={<Navigate to="research" replace />} />
          <Route path="research" element={<Research />} />
          <Route path="workbench" element={<StrategyWorkbench />} />
          <Route path="pipeline" element={<Pipeline />} />
        </Routes>
      </div>
    </div>
  );
};

export default StrategyPage;
