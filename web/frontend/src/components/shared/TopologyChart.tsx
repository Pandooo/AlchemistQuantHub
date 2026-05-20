import React, { useMemo } from 'react';
import ReactECharts from 'echarts-for-react';
import type { EChartsOption } from 'echarts';
import { useThemeStore } from '../../stores/themeStore';

export interface TopoNode {
  id: string;
  /** 显示标签, 缺省用 id */
  name?: string;
  /** 类别键 (例如 style 名 / 节点类型); 用于颜色映射 + legend */
  category: string;
  /** 节点大小档位 */
  size?: 'lg' | 'md' | 'sm';
  /** 是否高亮 (描边 + 放大) */
  highlight?: boolean;
}

export interface TopoEdge {
  from: string;
  to: string;
  /** 影响连线粗细; 缺省 1 */
  weight?: number;
}

interface TopologyChartProps {
  nodes: TopoNode[];
  edges: TopoEdge[];
  /** category -> hex color */
  categoryColors: Record<string, string>;
  /** 边的目标长度, 决定布局疏密 (越小越紧凑) */
  edgeLength?: number;
  /** 节点斥力 (越大越散) */
  repulsion?: number;
  /** 引力强度 (向中心聚拢) */
  gravity?: number;
  /** 右下角提示文案 */
  hint?: string;
  /** 节点点击回调 */
  onNodeClick?: (id: string) => void;
}

const SIZE_MAP: Record<NonNullable<TopoNode['size']>, number> = {
  lg: 36,
  md: 22,
  sm: 14,
};

const TopologyChart: React.FC<TopologyChartProps> = ({
  nodes,
  edges,
  categoryColors,
  edgeLength = 80,
  repulsion = 200,
  gravity = 0.1,
  hint,
  onNodeClick,
}) => {
  const theme = useThemeStore((s) => s.theme);
  const isDark = theme === 'dark' || theme === 'cyberpunk';
  const textColor = isDark ? '#e6e9ef' : '#122033';
  const lineColor = isDark ? 'rgba(148,163,184,0.35)' : 'rgba(148,163,184,0.55)';
  const bgColor = isDark ? (theme === 'cyberpunk' ? '#0a0810' : '#151b23') : '#ffffff';

  const option = useMemo<EChartsOption>(() => {
    // 收集出现过的 category, 按 categoryColors 中的顺序生成 legend 类别
    const presentCategories = Array.from(new Set(nodes.map((n) => n.category)));
    const categories = presentCategories.map((c) => ({
      name: c,
      itemStyle: { color: categoryColors[c] || (isDark ? '#94a3b8' : '#64748b') },
    }));
    const categoryIndex = new Map(presentCategories.map((c, i) => [c, i]));

    const chartNodes = nodes.map((n) => ({
      id: n.id,
      name: n.name || n.id,
      category: categoryIndex.get(n.category) ?? 0,
      symbolSize: SIZE_MAP[n.size || 'md'],
      itemStyle: n.highlight
        ? {
            borderColor: '#ffffff',
            borderWidth: 2,
            shadowBlur: 10,
            shadowColor: categoryColors[n.category] || '#fff',
          }
        : undefined,
      label: {
        show: !!n.highlight || (n.size === 'lg'),
      },
    }));

    const chartEdges = edges.map((e) => ({
      source: e.from,
      target: e.to,
      lineStyle: {
        width: Math.min(Math.max(e.weight ?? 1, 0.6), 4),
      },
    }));

    return {
      backgroundColor: bgColor,
      tooltip: {
        trigger: 'item',
        backgroundColor: bgColor,
        borderColor: lineColor,
        textStyle: { color: textColor, fontSize: 11 },
        formatter: (params) => {
          const p = params as { dataType?: string; data?: { name?: string; category?: number; source?: string; target?: string } };
          if (p.dataType === 'edge') {
            return `${p.data?.source} → ${p.data?.target}`;
          }
          const idx = p.data?.category;
          const catName = idx !== undefined ? presentCategories[idx] : '';
          return `<b>${p.data?.name || ''}</b><br/><span style="opacity:0.7">${catName}</span>`;
        },
      },
      legend: [
        {
          data: presentCategories,
          textStyle: { color: textColor, fontSize: 11 },
          top: 6,
          icon: 'circle',
          itemHeight: 8,
          itemGap: 12,
        },
      ],
      animationDurationUpdate: 800,
      animationEasingUpdate: 'quinticInOut',
      series: [
        {
          name: 'topology',
          type: 'graph',
          layout: 'force',
          legendHoverLink: true,
          roam: true,
          draggable: true,
          symbol: 'circle',
          edgeSymbol: ['none', 'none'],
          categories,
          data: chartNodes,
          edges: chartEdges,
          label: {
            position: 'bottom',
            distance: 4,
            color: textColor,
            fontSize: 10,
            formatter: '{b}',
          },
          labelLayout: { hideOverlap: true },
          lineStyle: {
            color: lineColor,
            curveness: 0.05,
            opacity: 0.7,
          },
          emphasis: {
            focus: 'adjacency',
            lineStyle: { width: 2, opacity: 1 },
            label: { show: true, color: textColor },
          },
          force: {
            repulsion,
            edgeLength,
            gravity,
            friction: 0.6,
            layoutAnimation: true,
          },
        },
      ],
    };
  }, [nodes, edges, categoryColors, edgeLength, repulsion, gravity, isDark, textColor, lineColor, bgColor]);

  const onEvents = useMemo(
    () => ({
      click: (params: { dataType?: string; data?: { id?: string } }) => {
        if (params.dataType === 'node' && params.data?.id && onNodeClick) {
          onNodeClick(params.data.id);
        }
      },
    }),
    [onNodeClick],
  );

  return (
    <div style={{ position: 'relative', height: '100%', width: '100%' }}>
      <ReactECharts
        option={option}
        notMerge
        lazyUpdate={false}
        style={{ height: '100%', width: '100%' }}
        onEvents={onEvents}
        opts={{ renderer: 'canvas' }}
      />
      {hint && (
        <div
          style={{
            position: 'absolute',
            right: 12,
            bottom: 8,
            fontSize: 11,
            color: isDark ? '#666' : '#999',
            pointerEvents: 'none',
          }}
        >
          {hint}
        </div>
      )}
    </div>
  );
};

export default TopologyChart;
