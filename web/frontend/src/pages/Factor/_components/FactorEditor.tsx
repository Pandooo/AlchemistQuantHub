import React, { lazy, Suspense, Component, type ReactNode, useMemo } from 'react';
import { Spin, Typography, Tag, Alert } from 'antd';
import { useThemeStore } from '../../../stores/themeStore';

const MonacoEditor = lazy(() =>
  import('@monaco-editor/react').then((mod) => ({ default: mod.default }))
);
const { Text } = Typography;

interface Props {
  factor: { code: string; name: string; path: string; style: string };
}

class EditorErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null };
  static getDerivedStateFromError(error: Error) { return { error }; }
  render() {
    if (this.state.error) {
      return <Alert type="warning" message="编辑器加载失败" description={this.state.error.message} style={{ margin: 16 }} />;
    }
    return this.props.children;
  }
}

const DEMO_CODE: Record<string, string> = {
  ep_ttm: `from quant_core.factor import BaseFactor, Dependency
import pandas as pd
from quant_core.factor.ops import safe_divide

class EpTtm(BaseFactor):
    """滚动 12 个月市盈率倒数 (E/P TTM)"""

    factor_code = "ep_ttm"
    factor_name = "EP_TTM"
    dependencies = (
        Dependency(field="net_profit_ttm", window=1),
        Dependency(field="total_market_cap", window=1),
    )

    def calc(self, data: dict) -> pd.Series:
        np_ttm = data["net_profit_ttm"]
        mkt_cap = data["total_market_cap"]
        return safe_divide(np_ttm, mkt_cap)
`,
  revs_20d: `from quant_core.factor import BaseFactor, Dependency
import pandas as pd

class Revs20d(BaseFactor):
    """20 日收益率反转因子"""

    factor_code = "revs_20d"
    factor_name = "REVS_20D"
    dependencies = (
        Dependency(field="close", window=21),
    )

    def calc(self, data: dict) -> pd.Series:
        close = data["close"]
        return close.iloc[-1] / close.iloc[0] - 1
`,
};

const DEFAULT_CODE = `from quant_core.factor import BaseFactor, Dependency
import pandas as pd

class MyFactor(BaseFactor):
    factor_code = "my_factor"
    factor_name = "My Factor"
    dependencies = (
        Dependency(field="close", window=1),
    )

    def calc(self, data: dict) -> pd.Series:
        return data["close"]
`;

const MONACO_THEMES: Record<string, string> = { light: 'light', dark: 'vs-dark', cyberpunk: 'vs-dark' };

const FactorEditor: React.FC<Props> = ({ factor }) => {
  const themeName = useThemeStore((s) => s.theme);
  const monacoTheme = MONACO_THEMES[themeName] || 'vs-dark';
  const code = DEMO_CODE[factor.code] || DEFAULT_CODE;

  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column' }}>
      <div
        style={{
          padding: '8px 16px',
          borderBottom: '1px solid var(--line)',
          display: 'flex',
          alignItems: 'center',
          gap: 12,
          background: 'var(--bg-panel)',
          fontSize: 12,
          flexShrink: 0,
        }}
      >
        <Text strong style={{ fontFamily: 'var(--font-mono)' }}>{factor.code}</Text>
        <Text type="secondary">{factor.path}/factor.py</Text>
        <Tag style={{ marginLeft: 'auto', fontSize: 11 }}>{factor.style}</Tag>
      </div>

      <div style={{ flex: 1, minHeight: 0 }}>
        <EditorErrorBoundary>
          <Suspense fallback={<div style={{ display: 'flex', justifyContent: 'center', paddingTop: 80 }}><Spin description="加载编辑器..." /></div>}>
            <MonacoEditor
              defaultLanguage="python"
              value={code}
              theme={monacoTheme}
              options={{
                minimap: { enabled: false },
                fontSize: 13,
                fontFamily: "'JetBrains Mono', 'Fira Code', monospace",
                lineNumbers: 'on',
                scrollBeyondLastLine: false,
                automaticLayout: true,
                tabSize: 4,
                wordWrap: 'on',
                readOnly: false,
              }}
            />
          </Suspense>
        </EditorErrorBoundary>
      </div>
    </div>
  );
};

export default FactorEditor;
