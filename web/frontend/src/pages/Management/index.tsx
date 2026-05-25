import React from 'react';
import { Link, Routes, Route, useLocation, Navigate } from 'react-router-dom';
import {
  BulbOutlined,
  SafetyCertificateOutlined,
} from '@ant-design/icons';
import ExperiencePool from './ExperiencePool';
import Governance from './Governance';

const SIDEBAR_ITEMS = [
  { key: 'experience', label: '经验池', icon: <BulbOutlined />, path: '/management/experience' },
  { key: 'governance', label: '治理工具', icon: <SafetyCertificateOutlined />, path: '/management/governance' },
];

const ManagementPage: React.FC = () => {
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
          管理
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
      <div style={{ flex: 1, padding: '24px 32px', overflow: 'auto', background: 'var(--bg)' }}>
        <Routes>
          <Route index element={<Navigate to="experience" replace />} />
          <Route path="experience" element={<ExperiencePool />} />
          <Route path="governance" element={<Governance />} />
        </Routes>
      </div>
    </div>
  );
};

export default ManagementPage;
