import React from 'react';
import { Outlet } from 'react-router-dom';
import Header from './Header';
import AgentChatPanel from './AgentChatPanel';

const HEADER_HEIGHT = 48;

const AppShell: React.FC = () => {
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
        <Outlet />
      </div>
      <AgentChatPanel />
    </div>
  );
};

export default AppShell;
