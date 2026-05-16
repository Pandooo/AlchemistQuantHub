import React, { useMemo } from 'react';
import Highcharts from 'highcharts';
import HighchartsReact from 'highcharts-react-official';
import { getChartTokens } from '../charts/chart-tokens';
import { useThemeStore } from '../../stores/themeStore';

interface FactorMiniChartProps {
  icDates: string[];
  icValues: number[];
  navDates: string[];
  navValues: number[];
  width: number;
  height: number;
}

const FactorMiniChart: React.FC<FactorMiniChartProps> = ({
  icDates,
  icValues,
  navDates,
  navValues,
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
        { visible: false, categories: icDates },
        { visible: false, categories: navDates },
      ],
      yAxis: [
        { visible: false, height: halfH, top: 0 },
        { visible: false, height: halfH, top: halfH + 4 },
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
          name: 'IC累计',
          data: icValues,
          xAxis: 0,
          yAxis: 0,
          color: tokens.line,
          lineWidth: 1.5,
          marker: { enabled: false },
        },
        {
          type: 'line',
          name: '多空净值',
          data: navValues,
          xAxis: 1,
          yAxis: 1,
          color: tokens.accent,
          lineWidth: 1.5,
          marker: { enabled: false },
        },
      ],
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [icDates, icValues, navDates, navValues, width, height, theme]);

  return <HighchartsReact highcharts={Highcharts} options={options} immutable />;
};

export default FactorMiniChart;
