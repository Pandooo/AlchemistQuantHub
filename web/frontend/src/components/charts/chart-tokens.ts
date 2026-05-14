function cssVar(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

export function getChartTokens() {
  return {
    axis: cssVar('--chart-axis'),
    axisLine: cssVar('--chart-axis-line'),
    splitLine: cssVar('--chart-split-line'),
    bar: cssVar('--chart-bar'),
    barNegative: cssVar('--chart-bar-negative'),
    line: cssVar('--chart-line'),
    area: cssVar('--chart-area'),
    accent: cssVar('--chart-accent'),
    text: cssVar('--text'),
    muted: cssVar('--muted'),
    bg: cssVar('--bg-panel'),
    groupPalette: cssVar('--chart-group-palette')
      .split(',')
      .map((c) => c.trim())
      .filter(Boolean),
  };
}

export type ChartTokens = ReturnType<typeof getChartTokens>;
