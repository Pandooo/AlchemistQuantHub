import React from 'react';
import { useLayoutStore } from '../../stores/layoutStore';

interface RightSidebarProps {
  children?: React.ReactNode;
}

const RightSidebar: React.FC<RightSidebarProps> = ({ children }) => {
  const collapsed = useLayoutStore((s) => s.rightCollapsed);

  if (collapsed || !children) return null;

  return (
    <aside
      style={{
        width: 'var(--sidebar-width)',
        minWidth: 'var(--sidebar-width)',
        background: 'var(--bg-sidebar)',
        borderLeft: '1px solid var(--line)',
        padding: '16px',
        overflowY: 'auto',
        transition: 'background 0.2s, border-color 0.2s',
      }}
    >
      {children}
    </aside>
  );
};

export default RightSidebar;
