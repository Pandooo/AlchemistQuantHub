# RNN_DAY_MULTI RQAlpha Long-Only Check

## Protocol
- Signal: RNN_DAY_MULTI score.parquet.
- Ranking: descending score, top 1 / n_groups long-only.
- Execution: signal date T maps to the next trading day; orders are sent in handle_bar with current_bar matching, i.e. T+1 close execution.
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
- rebalance_count: 154
- trade_count: 44292
- portfolio_rows: 1543
- rqalpha_summary: {'strategy_name': 'RNN_DAY_MULTI_RQALPHA_LONG_CHECK', 'start_date': '2017-01-17', 'end_date': '2023-05-25', 'strategy_file': 'strategy.py', 'run_type': 'BACKTEST', 'starting_cash': 'STOCK:100000000.0', 'STOCK': 100000000.0, 'alpha': np.float64(nan), 'beta': np.float64(nan), 'sharpe': np.float64(nan), 'excess_sharpe': np.float64(nan), 'information_ratio': np.float64(nan), 'downside_risk': np.float64(0.15605020500882666), 'tracking_error': nan, 'sortino': np.float64(nan), 'volatility': np.float64(0.2060907097900528), 'excess_volatility': np.float64(nan), 'max_drawdown': np.float64(0.24042394928959826), 'excess_max_drawdown': np.float64(nan), 'excess_returns': np.float64(nan), 'excess_annual_returns': np.float64(nan), 'var': np.float64(0.019916202819751226), 'win_rate': 0.6085547634478289, 'excess_win_rate': 0.0, 'excess_cum_returns': np.float64(nan), 'profit_loss_rate': np.float64(0.8440442993476768), 'total_value': np.float64(1380601726.0973961), 'cash': np.float64(112246.50433373451), 'total_returns': np.float64(12.806017260973961), 'annualized_returns': np.float64(0.5353024175747003), 'unit_net_value': np.float64(13.806017260973961), 'units': 100000000.0, 'max_drawdown_duration': IndexRange(start=325, end=509, start_date=datetime.date(2018, 5, 22), end_date=datetime.date(2019, 2, 22)), 'max_drawdown_duration_start_date': '2018-05-22', 'max_drawdown_duration_end_date': '2019-02-22', 'max_drawdown_duration_days': 276, 'turnover': np.float64(77.75940663407594), 'avg_daily_turnover': np.float64(0.05420082446950231), 'weekly_alpha': np.float64(nan), 'weekly_beta': np.float64(nan), 'weekly_sharpe': nan, 'weekly_sortino': np.float64(nan), 'weekly_information_ratio': np.float64(nan), 'weekly_tracking_error': nan, 'weekly_max_drawdown': np.float64(0.22298504809184116), 'weekly_win_rate': 0.6123076923076923, 'weekly_volatility': np.float64(0.21865914393743552), 'weekly_ulcer_index': np.float64(5.777875005318073), 'weekly_ulcer_performance_index': np.float64(0.0), 'monthly_sharpe': nan, 'monthly_volatility': np.float64(0.2754839458834597), 'monthly_excess_win_rate': 0.0}
- nav_stats: {'start_nav': 0.999992, 'end_nav': 13.806017, 'total_return': 12.806127449019593, 'annual_return': 0.5120460151601465, 'max_drawdown': -0.24042403352953723, 'daily_vol': 0.2061563122645237, 'sharpe_0rf': 2.1862891001585836}
- compare_to_existing_analysis: {'existing_nav_found': True, 'existing_long_nav_found': True, 'common_points': 153, 'rqalpha_end_rebased_on_analysis_dates': 11.748279695319692, 'analysis_end_rebased': 15.873855028724469, 'end_ratio_analysis_over_rqalpha': 1.3511642079008668}
