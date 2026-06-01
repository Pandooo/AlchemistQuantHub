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
      { type: "year", count: 1, text: "1y" },
      { type: "year", count: 3, text: "3y" },
      { type: "all", text: "全部" },
    ],
    selected: 3,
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
  return applySeriesColors(merged);
}
