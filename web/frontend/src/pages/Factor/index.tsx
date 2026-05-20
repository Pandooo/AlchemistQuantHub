import React from 'react';
import { Routes, Route, useLocation, useNavigate, Navigate } from 'react-router-dom';
import { Menu } from 'antd';
import {
  PlusCircleOutlined,
  SearchOutlined,
  ExperimentOutlined,
  FunctionOutlined,
  DatabaseOutlined,
} from '@ant-design/icons';
import Research from './Research';
import FactorResearch from './FactorResearch';
import FactorWorkbench from './FactorWorkbench';
import Operators from './Operators';
import Updates from './Updates';

const SIDEBAR_ITEMS = [
  { key: '/factor/init', label: '初始化', icon: <PlusCircleOutlined /> },
  { key: '/factor/research', label: '研究', icon: <SearchOutlined /> },
  { key: '/factor/workbench', label: '因子', icon: <ExperimentOutlined /> },
  { key: '/factor/operators', label: '算子', icon: <FunctionOutlined /> },
  { key: '/factor/data', label: '数据', icon: <DatabaseOutlined /> },
];

const FactorPage: React.FC = () => {
  const location = useLocation();
  const navigate = useNavigate();

  const selectedKey =
    SIDEBAR_ITEMS.find((it) => location.pathname.startsWith(it.key))?.key ?? '/factor/init';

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
          <Route path="research" element={<FactorResearch />} />
          <Route path="workbench" element={<FactorWorkbench />} />
          <Route path="operators" element={<Operators />} />
          <Route path="data" element={<Updates />} />
        </Routes>
      </div>
    </div>
  );
};

export default FactorPage;
