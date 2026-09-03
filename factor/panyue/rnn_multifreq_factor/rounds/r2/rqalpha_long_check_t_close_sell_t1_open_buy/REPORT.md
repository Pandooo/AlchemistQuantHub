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
- execution_schedule: close_sell_open_buy
- rebalance_count: 306
- trade_count: 57788
- portfolio_rows: 1543
- rqalpha_summary: {'strategy_name': 'RNN_DAY_MULTI_RQALPHA_LONG_CHECK', 'start_date': '2017-01-17', 'end_date': '2023-05-25', 'strategy_file': 'strategy.py', 'run_type': 'BACKTEST', 'starting_cash': 'STOCK:100000000.0', 'STOCK': 100000000.0, 'alpha': np.float64(nan), 'beta': np.float64(nan), 'sharpe': np.float64(nan), 'excess_sharpe': np.float64(nan), 'information_ratio': np.float64(nan), 'downside_risk': np.float64(0.15390286086330235), 'tracking_error': nan, 'sortino': np.float64(nan), 'volatility': np.float64(0.20278485939083146), 'excess_volatility': np.float64(nan), 'max_drawdown': np.float64(0.21189501675950267), 'excess_max_drawdown': np.float64(nan), 'excess_returns': np.float64(nan), 'excess_annual_returns': np.float64(nan), 'var': np.float64(0.01956940061736503), 'win_rate': 0.6066104990278678, 'excess_win_rate': 0.0, 'excess_cum_returns': np.float64(nan), 'profit_loss_rate': np.float64(0.8446442473625776), 'total_value': np.float64(1375805473.5163822), 'cash': np.float64(291.02414989471436), 'total_returns': np.float64(12.758054735163823), 'annualized_returns': np.float64(0.5344300605938477), 'unit_net_value': np.float64(13.758054735163823), 'units': 100000000.0, 'max_drawdown_duration': IndexRange(start=325, end=504, start_date=datetime.date(2018, 5, 22), end_date=datetime.date(2019, 2, 15)), 'max_drawdown_duration_start_date': '2018-05-22', 'max_drawdown_duration_end_date': '2019-02-15', 'max_drawdown_duration_days': 269, 'turnover': np.float64(163.33974309506758), 'avg_daily_turnover': np.float64(6.780734552477589), 'weekly_alpha': np.float64(nan), 'weekly_beta': np.float64(nan), 'weekly_sharpe': nan, 'weekly_sortino': np.float64(nan), 'weekly_information_ratio': np.float64(nan), 'weekly_tracking_error': nan, 'weekly_max_drawdown': np.float64(0.19416548699759287), 'weekly_win_rate': 0.6246153846153846, 'weekly_volatility': np.float64(0.21077137714005517), 'weekly_ulcer_index': np.float64(5.06236474406765), 'weekly_ulcer_performance_index': np.float64(0.0), 'monthly_sharpe': nan, 'monthly_volatility': np.float64(0.2565367275943483), 'monthly_excess_win_rate': 0.0}
- nav_stats: {'start_nav': 1.0, 'end_nav': 13.758055, 'total_return': 12.758055, 'annual_return': 0.5112155589039025, 'max_drawdown': -0.21189512192267446, 'daily_vol': 0.20284934805463273, 'sharpe_0rf': 2.2157759829520103}
- compare_to_existing_analysis: {'existing_nav_found': True, 'existing_long_nav_found': True, 'common_points': 153, 'rqalpha_end_rebased_on_analysis_dates': 13.262244, 'analysis_end_rebased': 15.873855028724469, 'end_ratio_analysis_over_rqalpha': 1.1969207495145218}
