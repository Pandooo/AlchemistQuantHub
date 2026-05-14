import React, { useMemo } from 'react';
import Highcharts from 'highcharts';
import HighchartsReact from 'highcharts-react-official';
import { getChartTokens } from '../charts/chart-tokens';
import { useThemeStore } from '../../stores/themeStore';

interface StrategyMiniChartProps {
  navDates: string[];
  navValues: number[];
  ddDates: string[];
  ddValues: number[];
  width: number;
  height: number;
}

const StrategyMiniChart: React.FC<StrategyMiniChartProps> = ({
  navDates,
  navValues,
  ddDates,
  ddValues,
  width,
  height,
}) => {
  const theme = useThemeStore((s) => s.theme);

  const options = useMemo((): Highcharts.Options => {
    const tokens = getChartTokens();
    const halfH = Math.floor(height / 2) - 2;

    return {
      chart: {
        width,
        height,
        margin: [4, 4, 4, 4],
        backgroundColor: 'transparent',
        animation: false,
      },
      credits: { enabled: false },
      title: { text: undefined },
      legend: { enabled: false },
      tooltip: { enabled: false },
      xAxis: [
        { visible: false, categories: navDates },
        { visible: false, categories: ddDates },
      ],
      yAxis: [
        { visible: false, height: halfH, top: 0 },
        { visible: false, height: halfH, top: halfH + 4, reversed: true },
      ],
      plotOptions: {
        series: {
          animation: false,
          enableMouseTracking: false,
          states: { hover: { enabled: false }, inactive: { enabled: false } },
        },
      },
      series: [
        {
          type: 'line',
          name: '多头净值',
          data: navValues,
          xAxis: 0,
          yAxis: 0,
          color: tokens.line,
          lineWidth: 1.5,
          marker: { enabled: false },
        },
        {
          type: 'area',
          name: '最大回撤',
          data: ddValues,
          xAxis: 1,
          yAxis: 1,
          color: tokens.barNegative,
          fillColor: tokens.area,
          lineWidth: 1,
          marker: { enabled: false },
        },
      ],
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [navDates, navValues, ddDates, ddValues, width, height, theme]);

  return <HighchartsReact highcharts={Highcharts} options={options} immutable />;
};

export default StrategyMiniChart;
