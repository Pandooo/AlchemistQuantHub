import React from 'react';
import { Routes, Route, useLocation, useNavigate, Navigate } from 'react-router-dom';
import { Menu } from 'antd';
import {
  PlusCircleOutlined,
  SearchOutlined,
  FundOutlined,
  ToolOutlined,
  DatabaseOutlined,
} from '@ant-design/icons';
import Research from './Research';
import StrategyResearch from './StrategyResearch';
import StrategyWorkbench from './StrategyWorkbench';
import Pipeline from './Pipeline';

const SIDEBAR_ITEMS = [
  { key: '/strategy/init', label: '初始化', icon: <PlusCircleOutlined /> },
  { key: '/strategy/research', label: '研究', icon: <SearchOutlined /> },
  { key: '/strategy/workbench', label: '策略', icon: <FundOutlined /> },
  { key: '/strategy/engine', label: '引擎', icon: <ToolOutlined /> },
  { key: '/strategy/data', label: '数据', icon: <DatabaseOutlined /> },
];

const StrategyPage: React.FC = () => {
  const location = useLocation();
  const navigate = useNavigate();

  const selectedKey =
    SIDEBAR_ITEMS.find((it) => location.pathname.startsWith(it.key))?.key ?? '/strategy/init';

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
          <Route index element={<Navigate to="init" replace />} />
          <Route path="init" element={<Research />} />
          <Route path="research" element={<StrategyResearch />} />
          <Route path="workbench" element={<StrategyWorkbench />} />
          <Route path="engine" element={<EnginePlaceholder />} />
          <Route path="data" element={<Pipeline />} />
        </Routes>
      </div>
    </div>
  );
};

const EnginePlaceholder: React.FC = () => (
  <div style={{ flex: 1, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 12 }}>
    <ToolOutlined style={{ fontSize: 40, color: 'var(--muted)' }} />
    <span style={{ color: 'var(--text)', fontWeight: 600 }}>策略引擎</span>
    <span style={{ color: 'var(--muted)', fontSize: 13 }}>
      RQAlphaPlusRunner · StrategyBase · MatrixDataMod — 引擎配置与文档
    </span>
  </div>
);

export default StrategyPage;
