import React from 'react';
import { Link, useLocation } from 'react-router-dom';
import { useLayoutStore } from '../../stores/layoutStore';
import type { SidebarItem } from '../../types';

interface LeftSidebarProps {
  items?: SidebarItem[];
  title?: string;
}

const LeftSidebar: React.FC<LeftSidebarProps> = ({ items = [], title }) => {
  const collapsed = useLayoutStore((s) => s.leftCollapsed);
  const location = useLocation();

  if (collapsed || items.length === 0) return null;

  return (
    <aside
      style={{
        width: 'var(--sidebar-width)',
        minWidth: 'var(--sidebar-width)',
        background: 'var(--bg-sidebar)',
        borderRight: '1px solid var(--line)',
        padding: '16px 0',
        overflowY: 'auto',
        transition: 'background 0.2s, border-color 0.2s',
      }}
    >
      {title && (
        <div
          style={{
            padding: '0 16px 12px',
            fontSize: 12,
            fontWeight: 600,
            color: 'var(--muted)',
            textTransform: 'uppercase',
            letterSpacing: '0.5px',
          }}
        >
          {title}
        </div>
      )}
      <nav>
        {items.map((item) => {
          const active = item.path ? location.pathname === item.path : false;
          return (
            <Link
              key={item.key}
              to={item.path || '#'}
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
                transition: 'background 0.15s, color 0.15s',
              }}
              onMouseEnter={(e) => {
                if (!active) e.currentTarget.style.background = 'var(--surface-hover)';
              }}
              onMouseLeave={(e) => {
                if (!active) e.currentTarget.style.background = 'transparent';
              }}
            >
              {item.icon}
              <span>{item.label}</span>
            </Link>
          );
        })}
      </nav>
    </aside>
  );
};

export default LeftSidebar;
