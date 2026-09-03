# Stage-2 Formal XGB Search Plan

> Status: pending user review. Do not train from this plan until approved.
> Scope: use formal Stage-1 factors with the DFQ-XGB report data model. Weak factors and source-code LightGBM are diagnostic only.

## 1. Current Conclusion

The next Stage-2 tree branch should use formal Stage-1 scores as the main input.

| Candidate | Main input | Model family | 2018-2020 IC | 2018-2020 G20 cumulative | 2018-2020 Top30 cumulative | Decision |
|---|---|---|---:|---:|---:|---|
| `formal_xgb_score` | 15 formal scores | Report-style two-stage XGBoost | 0.1528 | 0.3832 | 0.5655 | primary |
| `weak_xgb_full` | 15 scores + 15 variance + 960 weak factors | Two-stage XGBoost | 0.1507 | 0.3370 | 0.4562 | diagnostic only |
| `weak_xgb_score_weak` | 15 scores + 960 weak factors | Two-stage XGBoost | pending | pending | pending | diagnostic; isolate variance impact |
| `hy_lgbm_seedwise` | per-seed weak factors | Source-code LightGBM seedwise average | 0.1543 | 0.1517 | -0.0094 | reject as main |
| `v3_21d` | Huayuan v3 score | benchmark | 0.1885 | 0.6569 | 0.4760 | benchmark |
| `v3_20d` | Huayuan v3 score | benchmark | 0.1889 | 0.6043 | 0.3154 | benchmark |

Interpretation:

- Formal score XGB has the best target-return profile among our own tree variants.
- Weak factors contain information but currently suppress the formal score's top-bucket signal.
- A no-variance weak diagnostic is required because Stage-1 variance may not improve the aggregated return profile.
- The local Huayuan source-code LightGBM is useful for understanding implementation details, but it is not the next main branch because its long-only performance is much worse.
- The report model is the correct branch to tune: XGBoost, robust cross-sectional preprocessing, two-stage self-feedback, Optuna around seven key parameters.

## 2. Report Model Contract

The report-aligned tree model has these fixed structural choices unless explicitly reviewed:

| Group | Parameter | Value | Review status | Reason |
|---|---|---|---|---|
| input | `feature_mode` | `score_only` | pending | formal factors are the main signal; weak factors are excluded from the main branch |
| input | `xgb1_input_dim` | 15 | pending | `3 datasets * 5 seeds` formal Stage-1 scores |
| preprocessing | `score_transform` | `rank_pct_then_robust_zscore_clip` | pending | current formal XGB uses row rank then robust zscore; report requires robust cross-sectional zscore and clip |
| preprocessing | `clip_range` | `[-5, 5]` | pending | DFQ-XGB report preprocessing |
| preprocessing | `fillna_value` | 0 | pending | DFQ-XGB report preprocessing |
| model | `base_model` | `xgboost` | pending | report selects XGBoost over LightGBM/CatBoost |
| model | `objective` | `reg:squarederror` | pending | report regression setting |
| model | `eval_metric_train` | `rmse` | pending | XGBoost built-in training metric; selection metric is separate |
| model | `early_stop_metric` | validation IC | pending | report monitors validation IC for early stopping; current code must support this before formal search |
| two_stage | `enabled` | true | pending | report 430 -> 437 feature two-stage design |
| two_stage | `feedback_features` | `xgb1_score`, `mean/std(5,10,20)` | pending | report adds seven self-feedback features |
| two_stage | `xgb1_oof_folds` | 3 | pending | prevent XGB-2 from seeing in-sample XGB-1 score |
| double_ensemble | `enabled` | false | pending | report found Double Ensemble costly and not useful for multi-head return |
| seed | `random_state` | 48 | pending | report final seed; seed sensitivity is small |
| local load | `n_jobs_local` | 3 max | pending | avoid local overload |
| local load | `backtest_workers_local` | 3 max | pending | avoid local overload |

## 3. Parameter Groups

### G0 Anchor: Current Evidence, No Search

Purpose: freeze known baselines and avoid re-running stale or mixed artifacts.

| Parameter | Value |
|---|---|
| `feature_mode` | `score_only` |
| `model` | `xgboost` |
| `two_stage` | true |
| `target_horizon_candidates` | current tested `20`, full tested `10` |
| `benchmark` | `remote_hy_scores_v3`, same-date and same-symbol intersection |

Required outputs:

- IC and ICIR.
- G20 absolute NAV and cumulative return.
- Top30, Top50, Top100 cumulative return.
- long relative NAV versus benchmark.
- 20-group cumulative return.
- yearly breakdown, especially 2024.

### G1 Report Exact Replay

Purpose: run the DFQ-XGB report parameter set on formal factors before broad search.

| Parameter | Value | Source |
|---|---:|---|
| `num_boost_round` | 2000 | report Figure 13 |
| `early_stopping_rounds` | 40 | report Figure 13 |
| `learning_rate` | 0.1 | report Figure 13 |
| `max_depth` | 9 | report Figure 13 |
| `min_child_weight` | 93 | report Figure 13 |
| `subsample` | 0.8 | report Figure 13 |
| `colsample_bytree` | 0.7 | report Figure 13 |
| `reg_alpha` | 0 | report Figure 13 |
| `reg_lambda` | 200 | report Figure 13 |
| `target_horizon` | 20 | report two-stage XGB uses future 20-day return |
| `train_history_policy` | `pit_cumulative_oos` | use available OOS training dates before the serving year |
| `valid_tail_dates` | 60 | current local implementation; search later |

### G2 Narrow Optuna Around Report

Purpose: search the seven report parameters with a bounded space focused on target return, not raw IC only.

| Parameter | Search space | Notes |
|---|---|---|
| `learning_rate` | `{0.05, 0.075, 0.10, 0.15, 0.20}` | report says most important |
| `max_depth` | `{5, 7, 9, 11}` | control overfit and top-bucket stability |
| `min_child_weight` | `{30, 60, 93, 150, 250}` | higher values may improve top portfolio robustness |
| `subsample` | `{0.7, 0.8, 0.9, 1.0}` | report search range |
| `colsample_bytree` | `{0.6, 0.7, 0.8, 0.9, 1.0}` | allow slightly below report lower bound because formal input has only 15 columns |
| `reg_alpha` | `{0, 25, 50, 100, 200, 500}` | report search range, narrowed |
| `reg_lambda` | `{50, 100, 200, 400, 800}` | report search range, narrowed |
| `num_boost_round` | 2000 fixed | report setting |
| `early_stopping_rounds` | 40 fixed in G2 | report setting |
| `random_state` | 48 fixed | report setting |

Search budget:

| Phase | Trials | Parallelism | Stop rule |
|---|---:|---:|---|
| local smoke | 12 | 2 | fail if no trial beats current formal G20 or Top30 |
| local full 2018-2020 | 48 | 3 max | select top 5 by return-focused metric |
| confirmation 2021-2023 | top 5 only | 3 max | select top 2 |
| final holdout 2024-2026 | top 2 only | 3 max | no tuning after this point |

### G3 Data-Model Search

Purpose: tune data-model choices after G2 finds a stable XGB region.

| Parameter | Search space | Reason |
|---|---|---|
| `target_horizon` | `{20, 15, 10}` | report uses 20; source uses 10; 15 is compromise for turnover and decay |
| `train_history_policy` | `{pit_1y_oos, pit_3y_oos, pit_cumulative_oos}` | current 18-20 report-style result used short training; full result used cumulative; both need clean comparison |
| `valid_tail_dates` | `{40, 60, 80}` | validation stability versus train sample size |
| `score_transform` | `{rank_pct_then_robust_zscore_clip, raw_score_robust_zscore_clip}` | rank improves IC stability; raw score may preserve confidence for top portfolio |
| `xgb1_oof_folds` | `{3, 5}` | more folds reduce OOF bias but increase cost |
| `formal_score_rolling_features` | `{off, windows_5_10_20}` | report stresses time-dependence; formal scores already encode sequences, so this is secondary |

If `formal_score_rolling_features=windows_5_10_20`, XGB-1 input becomes:

```text
15 raw formal score features
+ 15 * 2 * 3 score rolling mean/std features
= 105 XGB-1 features
```

XGB-2 then adds seven self-feedback features, so total XGB-2 dimension is `112`.

## 4. Selection Metric

The user objective is to improve target return, so parameter selection must not optimize IC alone.

For each candidate, compare with the same-period v3 benchmark and current formal baseline:

```text
ic_ratio = IC(candidate) / IC(v3)
g20_ratio = G20_cum(candidate) / G20_cum(v3)
top30_ratio = Top30_cum(candidate) / Top30_cum(v3)
relative_ratio = long_relative_return(candidate) / long_relative_return(v3)
year_min_ratio = min_year_long_relative_return(candidate) / min_year_long_relative_return(v3)
```

Proposed scalar selection metric:

```text
J = 0.30 * top30_ratio
  + 0.25 * g20_ratio
  + 0.20 * relative_ratio
  + 0.15 * ic_ratio
  + 0.10 * year_min_ratio
  - 0.10 * drawdown_excess_penalty
```

Review notes:

- `Top30` gets the largest weight because current formal XGB already shows strong Top30 improvement versus v3 on 2018-2020.
- `IC` remains a gate but not the dominant optimization objective.
- 2024 must be included in final holdout because current formal full result is weakest there.

## 5. Hard Gates

A candidate is rejected even if `J` is high when any condition holds:

| Gate | Rule |
|---|---|
| benchmark compare | every result must include v3 same-date same-symbol comparison |
| leakage | XGB-2 feedback uses OOF score in training and PIT known score in serving |
| stale artifact | yearly manifest must match feature mode, target horizon, train policy, feature count, and code hash |
| IC floor | IC cannot be worse than current formal baseline by more than 0.005 on the selection window |
| target return floor | either G20 or Top30 cumulative return must beat current formal baseline |
| 2024 robustness | 2024 long relative return cannot be worse than current formal full by more than 5 percentage points |
| local load | local search cannot exceed `n_jobs=3` and `backtest_workers=3` |

## 6. Parameters Not In The First Search

These are intentionally excluded from the first search:

| Parameter | Decision | Reason |
|---|---|---|
| weak factors | exclude from main | weak XGB underperformed formal XGB on target return |
| source LightGBM seedwise model | exclude from main | local HY-style LGBM improved neither long return nor Top30 |
| Double Ensemble | exclude | report found high cost and no useful multi-head gain |
| multi-seed XGB average | exclude | report says seed sensitivity is small; current cost is not justified |
| neutralized label | exclude | project target principle is original return; neutralization needs separate user review |
| FactorVAE-pro | exclude | separate branch, not part of this XGB search |

## 7. Next Implementation After Approval

1. Add a formal-score-only search script that does not touch weak factors.
2. Add validation-IC early stopping, separate from final return-focused selection metric.
3. Add yearly manifest fields: `search_group`, `target_horizon`, `train_history_policy`, `score_transform`, `formal_score_rolling_features`, `xgb_params`, `selection_metric`.
4. Run G1 exact replay first.
5. Run G2 local 2018-2020 search with `n_jobs <= 3`.
6. Confirm top candidates on 2021-2023.
7. Freeze top 2 candidates before evaluating 2024-2026.
8. Generate charts: long absolute NAV, long relative NAV, group cumulative return, cumulative IC, and yearly target-return table versus v3.
