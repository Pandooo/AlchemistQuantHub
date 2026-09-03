import { Component, type ErrorInfo, type Key, type ReactNode } from 'react';
import { Alert, Button } from 'antd';
import { ReloadOutlined } from '@ant-design/icons';

interface Props {
  children: ReactNode;
  scope?: string;
  resetKey?: Key;
  compact?: boolean;
}

interface State {
  error: Error | null;
}

/**
 * 通用 UI 错误隔离：保留上层导航，允许当前组件原地重试，并在切换上下文时自动复位。
 */
class UiErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error(`[UiErrorBoundary:${this.props.scope || 'component'}]`, error, info.componentStack);
  }

  componentDidUpdate(previousProps: Props) {
    if (
      this.state.error
      && previousProps.resetKey !== this.props.resetKey
    ) {
      this.setState({ error: null });
    }
  }

  private reset = () => {
    this.setState({ error: null });
  };

  render() {
    const { children, compact = false, scope = '组件' } = this.props;
    if (!this.state.error) return children;

    return (
      <div style={{ width: '100%', padding: compact ? 8 : 20 }}>
        <Alert
          type="error"
          showIcon
          title={`${scope}渲染失败，其他页面未受影响`}
          description={this.state.error.message || String(this.state.error)}
          action={(
            <Button size="small" icon={<ReloadOutlined />} onClick={this.reset}>
              重试当前组件
            </Button>
          )}
        />
      </div>
    );
  }
}

export default UiErrorBoundary;
