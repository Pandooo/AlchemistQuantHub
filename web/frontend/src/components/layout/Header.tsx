import React from 'react';
import { Link, useLocation } from 'react-router-dom';
import { Tooltip } from 'antd';
import { BgColorsOutlined, RobotOutlined } from '@ant-design/icons';
import { useThemeStore } from '../../stores/themeStore';
import { useLayoutStore } from '../../stores/layoutStore';
import NotificationDropdown from './NotificationDropdown';

const HEADER_HEIGHT = 48;

const NAV_ITEMS = [
  { path: '/', label: '首页', exact: true },
  { path: '/platform', label: '平台' },
  { path: '/data', label: '数据' },
  { path: '/factor', label: '因子' },
  { path: '/strategy', label: '策略' },
  { path: '/research', label: '研究方法' },
  { path: '/management', label: '管理' },
];

const THEME_LABELS = { light: '浅色', dark: '深色', cyberpunk: '霓虹' } as const;

const Header: React.FC = () => {
  const location = useLocation();
  const { theme, cycleTheme } = useThemeStore();
  const toggleChat = useLayoutStore((s) => s.toggleChat);

  const isActive = (item: (typeof NAV_ITEMS)[0]) => {
    if (item.exact) return location.pathname === item.path;
    return location.pathname.startsWith(item.path);
  };

  return (
    <header
      style={{
        position: 'fixed',
        top: 0,
        left: 0,
        right: 0,
        zIndex: 100,
        height: HEADER_HEIGHT,
        lineHeight: `${HEADER_HEIGHT}px`,
        padding: '0 24px',
        background: 'var(--bg-header)',
        borderBottom: '1px solid var(--line)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        transition: 'background 0.2s, border-color 0.2s',
      }}
    >
      {/* 左侧: Logo + 标题 + 导航 */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 24 }}>
        <Link
          to="/"
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 10,
            textDecoration: 'none',
            color: 'var(--text)',
          }}
        >
          <div
            style={{
              width: 28,
              height: 28,
              borderRadius: 6,
              background: 'var(--accent)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              color: 'var(--accent-contrast)',
              fontSize: 14,
              fontWeight: 700,
            }}
          >
            A
          </div>
          <div style={{ lineHeight: 1.2 }}>
            <div style={{ fontWeight: 700, fontSize: 14, color: 'var(--text)' }}>
              炼金术师量化平台
            </div>
            <div style={{ fontSize: 10, color: 'var(--muted)', marginTop: -2 }}>
              AlchemistQuantHub
            </div>
          </div>
        </Link>

        <nav style={{ display: 'flex', gap: 16, marginLeft: 8 }}>
          {NAV_ITEMS.map((item) => (
            <Link
              key={item.path}
              to={item.path}
              style={{
                fontSize: 14,
                textDecoration: 'none',
                color: isActive(item) ? 'var(--accent)' : 'var(--muted)',
                fontWeight: isActive(item) ? 600 : 400,
                transition: 'color 0.2s',
              }}
            >
              {item.label}
            </Link>
          ))}
        </nav>
      </div>

      {/* 右侧: 主题 + 通知 + Agent Chat */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 16, overflow: 'visible', position: 'relative' }}>
        <Tooltip title={`主题: ${THEME_LABELS[theme]}`}>
          <BgColorsOutlined
            onClick={cycleTheme}
            style={{ fontSize: 18, cursor: 'pointer', color: 'var(--muted)' }}
          />
        </Tooltip>

        <NotificationDropdown />

        <Tooltip title="Agent 对话">
          <RobotOutlined
            onClick={toggleChat}
            style={{ fontSize: 18, cursor: 'pointer', color: 'var(--muted)' }}
          />
        </Tooltip>
      </div>
    </header>
  );
};

export default Header;
