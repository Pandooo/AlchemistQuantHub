import Highcharts from "highcharts/highstock";

export const CHART_COLORS = [
  "#0958d9", "#cf1322", "#d48806", "#531dab",
  "#08979c", "#c41d7f", "#8c8c8c", "#1d39c4",
];

export const GROUP_COLORS = [
  '#1e3a5f', '#2563eb', '#3b82f6', '#60a5fa', '#93c5fd',
  '#fbbf24', '#f59e0b', '#f97316', '#ef4444', '#b91c1c',
];

const DASH_STYLES: Highcharts.DashStyleValue[] = [
  "Dash", "DashDot", "LongDash", "LongDashDot", "ShortDash", "ShortDashDot",
];

/** 时序图 x/y 轴统一 dash 引导线 (用户口径: x 轴与 y 轴都要有引导线, 且都是虚线) */
const AXIS_GRID_DEFAULTS: Partial<Highcharts.XAxisOptions & Highcharts.YAxisOptions> = {
  gridLineWidth: 1,
  gridLineDashStyle: "Dash",
  gridLineColor: "rgba(125, 125, 125, 0.22)",
  endOnTick: false,
  startOnTick: false,
};

function applyAxisGridDefaults<T extends Highcharts.XAxisOptions | Highcharts.YAxisOptions>(
  axes: T | T[] | undefined,
): T | T[] {
  const defaults = AXIS_GRID_DEFAULTS as Partial<T>;
  if (!axes) return { ...defaults } as T;
  if (Array.isArray(axes)) return axes.map((a) => ({ ...defaults, ...a } as T));
  return { ...defaults, ...axes } as T;
}

export function applySeriesColors(options: Highcharts.Options): Highcharts.Options {
  const series = options.series;
  if (!series?.length) return options;
  return {
    ...options,
    series: series.map((s, i) => {
      const colorIndex = i % CHART_COLORS.length;
      const cycleRound = Math.floor(i / CHART_COLORS.length);
      const base: Record<string, unknown> = {
        ...(s as Record<string, unknown>),
        color: (s as Record<string, unknown>).color ?? CHART_COLORS[colorIndex],
      };
      if (cycleRound > 0) {
        base.dashStyle = (s as Record<string, unknown>).dashStyle ?? DASH_STYLES[(cycleRound - 1) % DASH_STYLES.length];
      }
      return base as unknown as Highcharts.SeriesOptionsType;
    }),
  };
}

export const highstockDefaults: Highcharts.Options = {
  colors: CHART_COLORS,
  lang: {
    numericSymbols: ["k", "M", "B", "T", "P", "E"],
    thousandsSep: ",",
    loading: "...",
    noData: "暂无数据",
    resetZoom: "重置",
    rangeSelectorZoom: "",
  },
  time: { useUTC: false } as Highcharts.TimeOptions,
  chart: {
    animation: false,
    type: "line",
    spacing: [0, 12, 4, 8],
    marginTop: 24,
    zooming: { type: "xy" },
  },
  title: { text: "", margin: 0, align: "left", style: { fontSize: "14px", fontWeight: "bold" } },
  credits: { enabled: false },
  plotOptions: {
    series: {
      animation: false,
      states: { hover: { lineWidthPlus: 0 }, inactive: { opacity: 0.5 } },
    },
  },
  tooltip: { shared: true, split: false, headerFormat: '<span style="font-size:11px">{point.x:%Y-%m-%d}</span><br/>' },
  legend: {
    enabled: true,
    floating: true,
    layout: "horizontal",
    alignColumns: false,
    align: "left",
    verticalAlign: "top",
    x: 0,
    y: -2,
    maxWidth: "58%",
    maxHeight: 24,
    padding: 0,
    margin: 0,
    itemDistance: 8,
    itemMarginTop: 0,
    itemMarginBottom: 0,
    symbolWidth: 12,
    itemStyle: { fontSize: "11px", textOverflow: "ellipsis" },
  },
  rangeSelector: {
    buttons: [
      { type: "month", count: 6, text: "6m" },
      { type: "ytd", text: "YTD" },
      { type: "year", count: 1, text: "1y" },
      { type: "year", count: 3, text: "3y" },
      { type: "all", text: "全部" },
    ],
    selected: 4,
    inputEnabled: false,
    buttonPosition: { align: "right", y: -2 },
    y: -2,
  },
  navigator: { enabled: true, height: 22, margin: 2 },
  scrollbar: { enabled: false },
};

function deepMerge(target: Record<string, unknown>, source: Record<string, unknown>): Record<string, unknown> {
  const result = { ...target };
  for (const key of Object.keys(source)) {
    if (source[key] && typeof source[key] === "object" && !Array.isArray(source[key]) && target[key] && typeof target[key] === "object" && !Array.isArray(target[key])) {
      result[key] = deepMerge(target[key] as Record<string, unknown>, source[key] as Record<string, unknown>);
    } else {
      result[key] = source[key];
    }
  }
  return result;
}

export type RenderType = "highcharts" | "highstock" | "anttable" | "table";

export function mergeWithDefaults(userOptions: Highcharts.Options, renderType: RenderType): Highcharts.Options {
  if (renderType === "anttable" || renderType === "table") return userOptions;
  const base = renderType === "highstock" ? highstockDefaults : {
    ...highstockDefaults,
    rangeSelector: { enabled: false },
    navigator: { enabled: false },
    scrollbar: { enabled: false },
  };
  const merged = deepMerge(base as Record<string, unknown>, userOptions as Record<string, unknown>) as Highcharts.Options;
  // 轴默认 (dash 引导线) 单独浅合并: deepMerge 对数组轴 (双 y 轴等) 直接覆盖, 不能携带默认值
  merged.xAxis = applyAxisGridDefaults(merged.xAxis as Highcharts.XAxisOptions | Highcharts.XAxisOptions[] | undefined);
  merged.yAxis = applyAxisGridDefaults(merged.yAxis as Highcharts.YAxisOptions | Highcharts.YAxisOptions[] | undefined);
  return applySeriesColors(merged);
}
