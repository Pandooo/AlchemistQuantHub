# RNN_DAY_MULTI RQAlpha Long-Only Check

## Protocol
- Signal: RNN_DAY_MULTI score.parquet.
- Ranking: descending score, top 1 / n_groups long-only.
- Execution: signal date T maps to the next trading day; orders are sent in handle_bar with current_bar matching, i.e. T+1 close execution.
- Weighting: equal weight with a cash buffer target_gross.
- Engine: quant_core.strategy.RQAlphaPlusRunner with matrix data source.
- Constraints: derived price limits, matrix suspension/ST, matrix dividend/split, 5% volume limit, 2 bps slippage.

## Summary
- score_path: factor/research/panyue/rnn_multifreq_factor/rounds/r2/factors/RNN_DAY_MULTI/score.parquet
- start_date: 2017-01-17
- end_date: 2023-05-25
- n_groups: 20
- target_gross: 0.98
- rebalance_count: 154
- trade_count: 8304
- portfolio_rows: 1543
- rqalpha_summary: {'strategy_name': 'RNN_DAY_MULTI_RQALPHA_LONG_CHECK', 'start_date': '2017-01-17', 'end_date': '2023-05-25', 'strategy_file': 'strategy.py', 'run_type': 'BACKTEST', 'starting_cash': 'STOCK:100000000.0', 'STOCK': 100000000.0, 'alpha': np.float64(nan), 'beta': np.float64(nan), 'sharpe': np.float64(nan), 'excess_sharpe': np.float64(nan), 'information_ratio': np.float64(nan), 'downside_risk': np.float64(0.05570700933956897), 'tracking_error': nan, 'sortino': np.float64(nan), 'volatility': np.float64(0.07157447281463646), 'excess_volatility': np.float64(nan), 'max_drawdown': np.float64(0.19212590949555977), 'excess_max_drawdown': np.float64(nan), 'excess_returns': np.float64(nan), 'excess_annual_returns': np.float64(nan), 'var': np.float64(0.007476972954102219), 'win_rate': 0.2754374594944913, 'excess_win_rate': 0.0, 'excess_cum_returns': np.float64(nan), 'profit_loss_rate': np.float64(0.6073266265154404), 'total_value': np.float64(101016073.6086737), 'cash': np.float64(100886573.60700478), 'total_returns': np.float64(0.010160736086737066), 'annualized_returns': np.float64(0.001652423135571901), 'unit_net_value': np.float64(1.010160736086737), 'units': 100000000.0, 'max_drawdown_duration': IndexRange(start=37, end=1542, start_date=datetime.date(2017, 3, 16), end_date=datetime.date(2023, 5, 25)), 'max_drawdown_duration_start_date': '2017-03-16', 'max_drawdown_duration_end_date': '2023-05-25', 'max_drawdown_duration_days': 2261, 'turnover': np.float64(95.23857829144255), 'avg_daily_turnover': np.float64(0.04468413158054607), 'weekly_alpha': np.float64(nan), 'weekly_beta': np.float64(nan), 'weekly_sharpe': nan, 'weekly_sortino': np.float64(nan), 'weekly_information_ratio': np.float64(nan), 'weekly_tracking_error': nan, 'weekly_max_drawdown': np.float64(0.17901265632794322), 'weekly_win_rate': 0.29846153846153844, 'weekly_volatility': np.float64(0.07532549520861127), 'weekly_ulcer_index': np.float64(11.008763818075085), 'weekly_ulcer_performance_index': np.float64(0.0), 'monthly_sharpe': nan, 'monthly_volatility': np.float64(0.07553040370249385), 'monthly_excess_win_rate': 0.0}
- nav_stats: {'start_nav': 0.999189, 'end_nav': 1.010161, 'total_return': 0.010980905514372141, 'annual_return': 0.0017215814107134353, 'max_drawdown': -0.192126069026622, 'daily_vol': 0.071597036834186, 'sharpe_0rf': 0.06097049991637856}
- compare_to_existing_analysis: {'existing_nav_found': True, 'existing_long_nav_found': True, 'common_points': 153, 'rqalpha_end_rebased_on_analysis_dates': 0.9740970065273384, 'analysis_end_rebased': 15.873855028724469, 'end_ratio_analysis_over_rqalpha': 16.29596941819466}
