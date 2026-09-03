# RNN_DAY_MULTI RQAlpha Long-Only Check

## Protocol
- Signal: RNN_DAY_MULTI score.parquet.
- Ranking: descending score, top 1 / n_groups long-only.
- Execution: signal date T maps to the next trading day; execution_price=open.
- Weighting: equal weight with a cash buffer target_gross.
- Engine: quant_core.strategy.RQAlphaPlusRunner with matrix data source.
- Constraints: strict.

## Summary
- score_path: factor/research/panyue/rnn_multifreq_factor/rounds/r2/factors/RNN_DAY_MULTI/score.parquet
- start_date: 2017-01-17
- end_date: 2023-05-25
- n_groups: 20
- target_gross: 0.98
- constraint_mode: strict
- execution_price: open
- execution_schedule: close_sell_open_buy
- rebalance_count: 306
- trade_count: 51603
- portfolio_rows: 1543
- rqalpha_summary: {'strategy_name': 'RNN_DAY_MULTI_RQALPHA_LONG_CHECK', 'start_date': '2017-01-17', 'end_date': '2023-05-25', 'strategy_file': 'strategy.py', 'run_type': 'BACKTEST', 'starting_cash': 'STOCK:100000000.0', 'STOCK': 100000000.0, 'alpha': np.float64(nan), 'beta': np.float64(nan), 'sharpe': np.float64(nan), 'excess_sharpe': np.float64(nan), 'information_ratio': np.float64(nan), 'downside_risk': np.float64(0.12861149003352024), 'tracking_error': nan, 'sortino': np.float64(nan), 'volatility': np.float64(0.17050851216926508), 'excess_volatility': np.float64(nan), 'max_drawdown': np.float64(0.2069423809752697), 'excess_max_drawdown': np.float64(nan), 'excess_returns': np.float64(nan), 'excess_annual_returns': np.float64(nan), 'var': np.float64(0.01743743513385406), 'win_rate': 0.5638366817887233, 'excess_win_rate': 0.0, 'excess_cum_returns': np.float64(nan), 'profit_loss_rate': np.float64(0.859830204137112), 'total_value': np.float64(197330167.07990903), 'cash': np.float64(45707714.39099569), 'total_returns': np.float64(0.9733016707990902), 'annualized_returns': np.float64(0.11740464333425038), 'unit_net_value': np.float64(1.9733016707990902), 'units': 100000000.0, 'max_drawdown_duration': IndexRange(start=44, end=505, start_date=datetime.date(2017, 3, 27), end_date=datetime.date(2019, 2, 18)), 'max_drawdown_duration_start_date': '2017-03-27', 'max_drawdown_duration_end_date': '2019-02-18', 'max_drawdown_duration_days': 693, 'turnover': np.float64(159.1860722890792), 'avg_daily_turnover': np.float64(1.223269132474965), 'weekly_alpha': np.float64(nan), 'weekly_beta': np.float64(nan), 'weekly_sharpe': nan, 'weekly_sortino': np.float64(nan), 'weekly_information_ratio': np.float64(nan), 'weekly_tracking_error': nan, 'weekly_max_drawdown': np.float64(0.1812452340575669), 'weekly_win_rate': 0.56, 'weekly_volatility': np.float64(0.16489557861627566), 'weekly_ulcer_index': np.float64(6.854472721219217), 'weekly_ulcer_performance_index': np.float64(0.0), 'monthly_sharpe': nan, 'monthly_volatility': np.float64(0.17479049705967445), 'monthly_excess_win_rate': 0.0}
- nav_stats: {'start_nav': 1.0, 'end_nav': 1.973302, 'total_return': 0.9733019999999999, 'annual_return': 0.1129968617432835, 'max_drawdown': -0.20694226432570106, 'daily_vol': 0.17056372793264352, 'sharpe_0rf': 0.7370573343849672}
- compare_to_existing_analysis: {'existing_nav_found': True, 'existing_long_nav_found': True, 'common_points': 153, 'rqalpha_end_rebased_on_analysis_dates': 1.91966, 'analysis_end_rebased': 15.93345672595595, 'end_ratio_analysis_over_rqalpha': 8.300145195480424}
