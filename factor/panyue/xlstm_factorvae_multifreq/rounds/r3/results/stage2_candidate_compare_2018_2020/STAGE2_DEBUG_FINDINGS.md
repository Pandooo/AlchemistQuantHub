# Stage-2 Debug Findings 2018-2020

## 口径

- 标准回测参数复用 `rounds/r3f/factors/XLSTM_FVAE_COMBINED/params.json`。
- 区间: 2018-01-01 至 2020-12-31。
- 调仓: T+1, fixed interval 20D, 20 组, high direction。
- 股票池: all_market, exclude ST/suspended/untradeable, min_listing_days=60。
- 候选均由 2018-2020 `stage1_serving/{dataset}/{year}/seed_*_score.parquet` 构造, 不影响远端训练。

## 核心结果

| candidate | IC | ICIR | long cumret | G19 cumret | G20 cumret | G20-G19 |
|---|---:|---:|---:|---:|---:|---:|
| hy_v3_bm | 0.188894 | 7.314253 | 0.604337 | 0.574012 | 0.604337 | 0.030325 |
| intraday_mean | 0.153047 | 5.717423 | 0.396208 | 0.302061 | 0.396208 | 0.094147 |
| rolling_rankic_weight | 0.164670 | 5.439996 | 0.293822 | 0.226556 | 0.293822 | 0.067266 |
| equal_rank3 | 0.164185 | 5.169999 | 0.259857 | 0.238885 | 0.259857 | 0.020972 |
| stage2_current | 0.149769 | 5.896023 | 0.018765 | 0.314815 | 0.018765 | -0.296050 |

## 判断

1. Stage-1 信号本身不是无效: `intraday_mean` 标准回测多头累计收益 39.62%, 明显高于当前 Stage-2 的 1.88%。
2. 当前 Stage-2 的主要问题不是 RankIC 完全失效, 而是排序顶端尾部被压坏: `stage2_current` 的 G19 累计收益 31.48%, G20 仅 1.88%。
3. `rolling_rankic_weight` 的 IC/ICIR 更稳, 但多头累计收益低于 `intraday_mean`；若目标优先是多头收益, 临时基准应以 `intraday_mean` 作为强 baseline。
4. 下一版 Stage-2 不能只优化全截面 RankIC/BCE/潜因子正交, 需要加入 top-quantile 目标或对最终 score 增加不破坏 Stage-1 tail rank 的约束。

## 下一步建议

- v-next Stage-2 本地先做三类小步实验:
  1. `score = alpha * stage2 + (1 - alpha) * intraday_rank`, alpha 用上一年度滚动选择。
  2. Stage-2 loss 增加 top20 long utility 或 top-minus-mid margin penalty。
  3. Stage-2 输出增加 monotonic/tail guard: 若 G20 训练窗口表现低于 G19, 降低聚合器自由度或回退到非负 rank blend。
- 远端 r3f 训练继续跑完 2022-2026；年度 eval 可同时输出当前 Stage-2 与 `intraday_mean` / `rolling_rankic_weight` baseline, 避免只看当前聚合器。

## 产物

- `stage2_candidate_compare_summary.csv`
- `long_nav_stage2_candidates_vs_v3.png`
- `g19_g20_cum_return_bar.png`
- `g20_nav_stage2_candidates_vs_v3.png`
