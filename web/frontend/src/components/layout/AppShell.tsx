import React from 'react';
import { Outlet, useLocation } from 'react-router-dom';
import Header from './Header';
import AgentChatPanel from './AgentChatPanel';
import UiErrorBoundary from '../shared/UiErrorBoundary';

const HEADER_HEIGHT = 48;

const AppShell: React.FC = () => {
  const location = useLocation();
  return (
    <div style={{ height: '100vh', display: 'flex', flexDirection: 'column' }}>
      <Header />
      <div
        style={{
          marginTop: HEADER_HEIGHT,
          flex: 1,
          display: 'flex',
          overflow: 'hidden',
        }}
      >
        <UiErrorBoundary
          scope="当前页面"
          resetKey={`${location.pathname}${location.search}`}
        >
          <Outlet />
        </UiErrorBoundary>
      </div>
      <AgentChatPanel />
    </div>
  );
};

export default AppShell;
