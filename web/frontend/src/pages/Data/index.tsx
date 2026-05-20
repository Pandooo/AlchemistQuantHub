import React from 'react';
import { Routes, Route, useLocation, useNavigate, Navigate } from 'react-router-dom';
import { Menu } from 'antd';
import {
  PartitionOutlined, TableOutlined,
} from '@ant-design/icons';
import DataView from './DataView';
import DataPanel from './DataPanel';

const SIDEBAR_ITEMS = [
  { key: '/data/view', label: '视图', icon: <PartitionOutlined /> },
  { key: '/data/panel', label: '面板', icon: <TableOutlined /> },
];

const DataPage: React.FC = () => {
  const location = useLocation();
  const navigate = useNavigate();

  const selectedKey =
    SIDEBAR_ITEMS.find((it) => location.pathname.startsWith(it.key))?.key ?? '/data/view';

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
          <Route index element={<Navigate to="view" replace />} />
          <Route path="view" element={<DataView />} />
          <Route path="panel" element={<DataPanel />} />
        </Routes>
      </div>
    </div>
  );
};

export default DataPage;
