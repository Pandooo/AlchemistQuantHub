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
- trade_count: 9655
- portfolio_rows: 1543
- rqalpha_summary: {'strategy_name': 'RNN_DAY_MULTI_RQALPHA_LONG_CHECK', 'start_date': '2017-01-17', 'end_date': '2023-05-25', 'strategy_file': 'strategy.py', 'run_type': 'BACKTEST', 'starting_cash': 'STOCK:100000000.0', 'STOCK': 100000000.0, 'alpha': np.float64(nan), 'beta': np.float64(nan), 'sharpe': np.float64(nan), 'excess_sharpe': np.float64(nan), 'information_ratio': np.float64(nan), 'downside_risk': np.float64(0.05512731705093458), 'tracking_error': nan, 'sortino': np.float64(nan), 'volatility': np.float64(0.08051572715579423), 'excess_volatility': np.float64(nan), 'max_drawdown': np.float64(0.1170622183851139), 'excess_max_drawdown': np.float64(nan), 'excess_returns': np.float64(nan), 'excess_annual_returns': np.float64(nan), 'var': np.float64(0.007654939767168059), 'win_rate': 0.43421905379131565, 'excess_win_rate': 0.0, 'excess_cum_returns': np.float64(nan), 'profit_loss_rate': np.float64(0.8479531577728163), 'total_value': np.float64(307631315.0738716), 'cash': np.float64(306976415.0654316), 'total_returns': np.float64(2.076313150738716), 'annualized_returns': np.float64(0.20144605345801603), 'unit_net_value': np.float64(3.076313150738716), 'units': 100000000.0, 'max_drawdown_duration': IndexRange(start=868, end=1084, start_date=datetime.date(2020, 8, 12), end_date=datetime.date(2021, 7, 5)), 'max_drawdown_duration_start_date': '2020-08-12', 'max_drawdown_duration_end_date': '2021-07-05', 'max_drawdown_duration_days': 327, 'turnover': np.float64(97.0800739098025), 'avg_daily_turnover': np.float64(0.07774498898653519), 'weekly_alpha': np.float64(nan), 'weekly_beta': np.float64(nan), 'weekly_sharpe': nan, 'weekly_sortino': np.float64(nan), 'weekly_information_ratio': np.float64(nan), 'weekly_tracking_error': nan, 'weekly_max_drawdown': np.float64(0.0961691395692935), 'weekly_win_rate': 0.4492307692307692, 'weekly_volatility': np.float64(0.09883452272907928), 'weekly_ulcer_index': np.float64(1.2988442569449392), 'weekly_ulcer_performance_index': np.float64(0.0), 'monthly_sharpe': nan, 'monthly_volatility': np.float64(0.1394928406342547), 'monthly_excess_win_rate': 0.0}
- nav_stats: {'start_nav': 0.999988, 'end_nav': 3.076313, 'total_return': 2.0763499161989944, 'annual_return': 0.19362307575397963, 'max_drawdown': -0.11706256461668596, 'daily_vol': 0.08054132790123546, 'sharpe_0rf': 2.3213293171844835}
- compare_to_existing_analysis: {'existing_nav_found': True, 'existing_long_nav_found': True, 'common_points': 153, 'rqalpha_end_rebased_on_analysis_dates': 2.803573007145832, 'analysis_end_rebased': 15.873855028724469, 'end_ratio_analysis_over_rqalpha': 5.662008796726429}
