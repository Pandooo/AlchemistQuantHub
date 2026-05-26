import React, { lazy, Suspense, useMemo } from 'react';
import { BrowserRouter, Routes, Route } from 'react-router-dom';
import { ConfigProvider, Spin, theme as antTheme } from 'antd';
import zhCN from 'antd/locale/zh_CN';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import AppShell from './components/layout/AppShell';
import { useThemeStore } from './stores/themeStore';

const HomePage = lazy(() => import('./pages/Home/index'));
const PlatformPage = lazy(() => import('./pages/Platform/index'));
const DataPage = lazy(() => import('./pages/Data/index'));
const FactorPage = lazy(() => import('./pages/Factor/index'));
const StrategyPage = lazy(() => import('./pages/Strategy/index'));
const ResearchPage = lazy(() => import('./pages/Research/index'));
const ManagementPage = lazy(() => import('./pages/Management/index'));
const ChartViewPage = lazy(() => import('./pages/Chart/ChartViewPage'));
const ChartEditPage = lazy(() => import('./pages/Chart/ChartEditPage'));
const FrameworkViewPage = lazy(() => import('./pages/Chart/FrameworkViewPage'));
const FrameworkEditPage = lazy(() => import('./pages/Chart/FrameworkEditPage'));

const queryClient = new QueryClient({ defaultOptions: { queries: { staleTime: 0 } } });

const Loading = () => (
  <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', height: '60vh' }}>
    <Spin size="large" />
  </div>
);

const App: React.FC = () => {
  const themeName = useThemeStore((s) => s.theme);

  const antThemeConfig = useMemo(() => ({
    algorithm: themeName === 'dark' || themeName === 'cyberpunk'
      ? antTheme.darkAlgorithm
      : antTheme.defaultAlgorithm,
    token: {
      colorPrimary: themeName === 'cyberpunk' ? '#be50ff' : themeName === 'dark' ? '#c7ccd4' : '#2563eb',
      borderRadius: 8,
      fontFamily: `-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif`,
    },
    components: {
      Table: {
        cellPaddingBlock: 8,
        cellPaddingBlockMD: 6,
        cellPaddingBlockSM: 4,
      },
    },
  }), [themeName]);

  return (
    <QueryClientProvider client={queryClient}>
      <ConfigProvider locale={zhCN} theme={antThemeConfig}>
        <BrowserRouter>
          <Suspense fallback={<Loading />}>
            <Routes>
              <Route element={<AppShell />}>
                <Route path="/" element={<HomePage />} />
                <Route path="/platform" element={<PlatformPage />} />
                <Route path="/data" element={<DataPage />} />
                <Route path="/data/*" element={<DataPage />} />
                <Route path="/factor" element={<FactorPage />} />
                <Route path="/factor/*" element={<FactorPage />} />
                <Route path="/strategy" element={<StrategyPage />} />
                <Route path="/strategy/*" element={<StrategyPage />} />
                <Route path="/research" element={<ResearchPage />} />
                <Route path="/research/*" element={<ResearchPage />} />
                <Route path="/management/*" element={<ManagementPage />} />
                <Route path="/chart/:id" element={<ChartViewPage />} />
                <Route path="/chart/:id/edit" element={<ChartEditPage />} />
                <Route path="/framework/:id" element={<FrameworkViewPage />} />
                <Route path="/framework/:id/edit" element={<FrameworkEditPage />} />
              </Route>
            </Routes>
          </Suspense>
        </BrowserRouter>
      </ConfigProvider>
    </QueryClientProvider>
  );
};

export default App;
