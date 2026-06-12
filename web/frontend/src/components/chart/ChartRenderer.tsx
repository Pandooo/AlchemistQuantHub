import React, { Component, useState, useEffect, useRef, useImperativeHandle, forwardRef, type ReactNode } from "react";
import Highcharts from "highcharts/highstock";
import { HighchartsReact } from "highcharts-react-official";
import { mergeWithDefaults, highstockDefaults, type RenderType } from "./highstock-defaults";
import { Table } from "antd";
import type { ColumnsType } from "antd/es/table";

/* ── ErrorBoundary: 防止 Highcharts 渲染异常导致整个页面崩溃 ── */
class ChartErrorBoundary extends Component<
  { children: ReactNode },
  { error: Error | null }
> {
  state: { error: Error | null } = { error: null };
  static getDerivedStateFromError(error: Error) {
    return { error };
  }
  componentDidCatch(error: Error) {
    console.error("[ChartErrorBoundary]", error);
  }
  render() {
    if (this.state.error) {
      return (
        <div style={{
          width: "100%", height: "100%",
          display: "flex", alignItems: "center", justifyContent: "center",
          color: "var(--muted)", fontSize: 12, padding: 16, textAlign: "center",
        }}>
          图表渲染异常: {this.state.error.message}
        </div>
      );
    }
    return this.props.children;
  }
}

Highcharts.setOptions({
  ...highstockDefaults,
  accessibility: { enabled: false },
});

export interface ChartStyleOverrides {
  rangeSelector?: boolean;
  navigator?: boolean;
  hideInactiveLegends?: boolean;
}

export interface ChartRendererHandle {
  getChart: () => Highcharts.Chart | undefined;
  getContainer: () => HTMLElement | null;
}

interface Props {
  vizCode: string;
  renderType: RenderType;
  result: Record<string, unknown>;
  readonly?: boolean;
  styleOverrides?: ChartStyleOverrides;
}

function evalVizCode(code: string, result: Record<string, unknown>): unknown {
  if (!code.trim()) return null;
  try {
    // eslint-disable-next-line no-new-func
    return new Function("result", code)(result);
  } catch (e) {
    console.error("[viz] eval error:", e);
    return null;
  }
}

function AutoSize({ children }: { children: (w: number, h: number) => React.ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  const [dims, setDims] = useState<{ w: number; h: number } | null>(null);

  useEffect(() => {
    if (!ref.current) return;
    // 挂载时主动测量一次: 不依赖 ResizeObserver 的初始派发 (部分 headless/嵌入环境不触发)
    const rect = ref.current.getBoundingClientRect();
    if (rect.width > 0 && rect.height > 0) {
      setDims({ w: Math.floor(rect.width), h: Math.floor(rect.height) });
    }
    const ro = new ResizeObserver((entries) => {
      const { width, height } = entries[0].contentRect;
      if (width > 0 && height > 0) setDims({ w: Math.floor(width), h: Math.floor(height) });
    });
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);

  return (
    <div ref={ref} style={{ width: "100%", height: "100%" }}>
      {dims && children(dims.w, dims.h)}
    </div>
  );
}

function applyStyleOverrides(options: Highcharts.Options, overrides?: ChartStyleOverrides): Highcharts.Options {
  if (!overrides) return options;
  const o = { ...options };
  if (overrides.rangeSelector === false) {
    o.rangeSelector = { ...(o.rangeSelector as Highcharts.RangeSelectorOptions), enabled: false };
  }
  if (overrides.navigator === false) {
    o.navigator = { ...(o.navigator as Highcharts.NavigatorOptions), enabled: false };
  }
  return o;
}

export const ChartRenderer = forwardRef<ChartRendererHandle, Props>(
  function ChartRenderer({ vizCode, renderType, result, readonly, styleOverrides }, ref) {
    const hcRef = useRef<HighchartsReact.RefObject>(null);
    const containerRef = useRef<HTMLDivElement>(null);

    useImperativeHandle(ref, () => ({
      getChart: () => hcRef.current?.chart,
      getContainer: () => containerRef.current,
    }), []);

    const options = evalVizCode(vizCode, result);

    if (renderType === "anttable" || renderType === "table") {
      const cfg = (options as Record<string, unknown> | null) ?? {};
      const columns = (cfg.columns ?? []) as ColumnsType<Record<string, unknown>>;
      const dataSource = (cfg.dataSource ?? cfg.data_source ?? cfg.data ?? []) as Record<string, unknown>[];
      return (
        <ChartErrorBoundary>
          <div ref={containerRef} style={{ width: "100%", height: "100%", overflow: "auto" }}>
            <Table
              columns={columns}
              dataSource={dataSource.map((r, i) => ({ ...r, key: i }))}
              pagination={{ pageSize: 15 }}
              size="small"
            />
          </div>
        </ChartErrorBoundary>
      );
    }

    if (!options || typeof options !== "object") {
      return (
        <div style={{ width: "100%", height: "100%", display: "flex", alignItems: "center", justifyContent: "center", color: "var(--muted)" }}>
          {vizCode ? "可视化脚本执行错误" : "暂无可视化配置"}
        </div>
      );
    }

    const baseOptions = applyStyleOverrides(
      mergeWithDefaults(options as Highcharts.Options, renderType),
      styleOverrides,
    );

    return (
      <ChartErrorBoundary>
        <AutoSize>
          {(w, h) => {
            const hcOptions: Highcharts.Options = {
              ...baseOptions,
              chart: { ...baseOptions.chart, width: w, height: h, ...(readonly ? { animation: false } : {}) },
              ...(readonly ? { plotOptions: { ...baseOptions.plotOptions, series: { ...baseOptions.plotOptions?.series, animation: false } } } : {}),
            };
            return (
              <div
                style={{ width: "100%", height: "100%" }}
                data-hide-inactive-legends={styleOverrides?.hideInactiveLegends ? "" : undefined}
              >
                <HighchartsReact
                  highcharts={Highcharts}
                  constructorType={renderType === "highstock" ? "stockChart" : "chart"}
                  options={hcOptions}
                  ref={hcRef}
                />
              </div>
            );
          }}
        </AutoSize>
      </ChartErrorBoundary>
    );
  }
);
