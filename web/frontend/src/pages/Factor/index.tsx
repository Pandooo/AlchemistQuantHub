import React from 'react';
import { Routes, Route, useLocation, useNavigate, Navigate } from 'react-router-dom';
import { Menu } from 'antd';
import {
  SearchOutlined,
  ExperimentOutlined,
  FunctionOutlined,
  SyncOutlined,
} from '@ant-design/icons';
import Research from './Research';
import FactorWorkbench from './FactorWorkbench';
import Operators from './Operators';
import Updates from './Updates';

const SIDEBAR_ITEMS = [
  { key: '/factor/research', label: '研究', icon: <SearchOutlined /> },
  { key: '/factor/workbench', label: '因子', icon: <ExperimentOutlined /> },
  { key: '/factor/operators', label: '算子', icon: <FunctionOutlined /> },
  { key: '/factor/updates', label: '更新', icon: <SyncOutlined /> },
];

const FactorPage: React.FC = () => {
  const location = useLocation();
  const navigate = useNavigate();

  const selectedKey =
    SIDEBAR_ITEMS.find((it) => location.pathname.startsWith(it.key))?.key ?? '/factor/research';

  return (
    <div style={{ display: 'flex', flex: 1, overflow: 'hidden' }}>
      {/* 左侧栏 — antd Menu inlineCollapsed */}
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

      {/* 内容区 */}
      <div style={{ flex: 1, overflow: 'hidden', display: 'flex', flexDirection: 'column', minHeight: 0 }}>
        <Routes>
          <Route index element={<Navigate to="research" replace />} />
          <Route path="research" element={<Research />} />
          <Route path="workbench" element={<FactorWorkbench />} />
          <Route path="operators" element={<Operators />} />
          <Route path="updates" element={<Updates />} />
        </Routes>
      </div>
    </div>
  );
};

export default FactorPage;
