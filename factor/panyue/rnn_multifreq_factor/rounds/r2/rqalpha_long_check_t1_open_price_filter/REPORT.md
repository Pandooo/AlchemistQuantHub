# RNN_DAY_MULTI RQAlpha Long-Only Check

## Protocol
- Signal: RNN_DAY_MULTI score.parquet.
- Ranking: descending score, top 1 / n_groups long-only.
- Execution: signal date T maps to the next trading day; execution_price=open.
- Weighting: equal weight with a cash buffer target_gross.
- Engine: quant_core.strategy.RQAlphaPlusRunner with matrix data source.
- Constraints: timing_only.

## Summary
- score_path: factor/research/panyue/rnn_multifreq_factor/rounds/r2/factors/RNN_DAY_MULTI/score.parquet
- start_date: 2017-01-17
- end_date: 2023-05-25
- n_groups: 20
- target_gross: 0.98
- constraint_mode: timing_only
- execution_price: open
- rebalance_count: 154
- trade_count: 44365
- portfolio_rows: 1543
- rqalpha_summary: {'strategy_name': 'RNN_DAY_MULTI_RQALPHA_LONG_CHECK', 'start_date': '2017-01-17', 'end_date': '2023-05-25', 'strategy_file': 'strategy.py', 'run_type': 'BACKTEST', 'starting_cash': 'STOCK:100000000.0', 'STOCK': 100000000.0, 'alpha': np.float64(nan), 'beta': np.float64(nan), 'sharpe': np.float64(nan), 'excess_sharpe': np.float64(nan), 'information_ratio': np.float64(nan), 'downside_risk': np.float64(0.15700003175899788), 'tracking_error': nan, 'sortino': np.float64(nan), 'volatility': np.float64(0.20731552192973665), 'excess_volatility': np.float64(nan), 'max_drawdown': np.float64(0.24442028742509275), 'excess_max_drawdown': np.float64(nan), 'excess_returns': np.float64(nan), 'excess_annual_returns': np.float64(nan), 'var': np.float64(0.01998759720982991), 'win_rate': 0.609850939727803, 'excess_win_rate': 0.0, 'excess_cum_returns': np.float64(nan), 'profit_loss_rate': np.float64(0.8413627254411239), 'total_value': 1510864355.2791634, 'cash': 1079.7939248085022, 'total_returns': 14.108643552791634, 'annualized_returns': 0.5580772822302345, 'unit_net_value': 15.108643552791634, 'units': 100000000.0, 'max_drawdown_duration': IndexRange(start=325, end=509, start_date=datetime.date(2018, 5, 22), end_date=datetime.date(2019, 2, 22)), 'max_drawdown_duration_start_date': '2018-05-22', 'max_drawdown_duration_end_date': '2019-02-22', 'max_drawdown_duration_days': 276, 'turnover': np.float64(77.39730944716008), 'avg_daily_turnover': np.float64(0.054013746453584845), 'weekly_alpha': np.float64(nan), 'weekly_beta': np.float64(nan), 'weekly_sharpe': nan, 'weekly_sortino': np.float64(nan), 'weekly_information_ratio': np.float64(nan), 'weekly_tracking_error': nan, 'weekly_max_drawdown': np.float64(0.22709356695199398), 'weekly_win_rate': 0.6338461538461538, 'weekly_volatility': np.float64(0.22010306250910738), 'weekly_ulcer_index': np.float64(5.771933911333475), 'weekly_ulcer_performance_index': np.float64(0.0), 'monthly_sharpe': nan, 'monthly_volatility': np.float64(0.2770624820498496), 'monthly_excess_win_rate': 0.0}
- nav_stats: {'start_nav': 1.03151, 'end_nav': 15.108644, 'total_return': 13.647113455031944, 'annual_return': 0.5261939140386982, 'max_drawdown': -0.2444203230677544, 'daily_vol': 0.2070353863733207, 'sharpe_0rf': 2.2246586437462885}
- compare_to_existing_analysis: {'existing_nav_found': True, 'existing_long_nav_found': True, 'common_points': 153, 'rqalpha_end_rebased_on_analysis_dates': 12.547168643790302, 'analysis_end_rebased': 15.873855028724469, 'end_ratio_analysis_over_rqalpha': 1.2651344282823975}
