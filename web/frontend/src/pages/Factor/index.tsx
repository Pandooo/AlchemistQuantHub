import React from 'react';
import { Link, Routes, Route, useLocation, Navigate } from 'react-router-dom';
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
  { key: 'research', label: '研究', icon: <SearchOutlined />, path: '/factor/research' },
  { key: 'workbench', label: '因子', icon: <ExperimentOutlined />, path: '/factor/workbench' },
  { key: 'operators', label: '算子', icon: <FunctionOutlined />, path: '/factor/operators' },
  { key: 'updates', label: '更新', icon: <SyncOutlined />, path: '/factor/updates' },
];

const FactorPage: React.FC = () => {
  const location = useLocation();

  return (
    <div style={{ display: 'flex', flex: 1, overflow: 'hidden' }}>
      {/* 左侧栏 */}
      <div
        style={{
          width: 200,
          minWidth: 200,
          background: 'var(--bg-sidebar)',
          borderRight: '1px solid var(--line)',
          padding: '16px 0',
        }}
      >
        <div style={{ padding: '0 16px 12px', fontSize: 12, fontWeight: 600, color: 'var(--muted)' }}>
          因子
        </div>
        {SIDEBAR_ITEMS.map((item) => {
          const active = location.pathname.startsWith(item.path);
          return (
            <Link
              key={item.key}
              to={item.path}
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 8,
                padding: '8px 16px',
                fontSize: 13,
                textDecoration: 'none',
                color: active ? 'var(--accent)' : 'var(--text)',
                background: active ? 'var(--accent-soft)' : 'transparent',
                fontWeight: active ? 500 : 400,
              }}
            >
              {item.icon}
              <span>{item.label}</span>
            </Link>
          );
        })}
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
