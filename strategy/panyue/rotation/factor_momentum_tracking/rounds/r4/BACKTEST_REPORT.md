# Backtest Report — round r4

- 生成时间: 2026-06-15T13:53:50
- SPEC: `SPEC.md`
- 总体: **✅ PASS**

## §1 策略列表 (横向汇总)

| strategy_code | status | benchmark | annual_return | benchmark_ann | excess_ann | sharpe | max_drawdown | calmar | turnover | trades | suspect |
|---|---|---|---|---|---|---|---|---|---|---|---|
| FMT_BMKEX_930 | PASS | 000300.XSHG | 0.2239 | 0.0239 | 0.1954 | 0.8049 | -0.3972 | 0.5638 | 45.7701 | 5240.0000 | — |
| FMT_BMKEX_CR | PASS | 000300.XSHG | 0.2035 | 0.0239 | 0.1755 | 0.7500 | -0.3935 | 0.5173 | 47.2325 | 5252.0000 | — |
| FMT_CONSENSUS_K10_N30_LB12 | PASS | 000300.XSHG | 0.3271 | 0.0239 | 0.2962 | 1.1968 | -0.4275 | 0.7652 | 45.0429 | 5224.0000 | — |
| FMT_CORR03_IVOL | PASS | 000300.XSHG | 0.2902 | 0.0239 | 0.2601 | 1.0704 | -0.3799 | 0.7639 | 42.8054 | 5194.0000 | — |
| FMT_CORR_PENALTY_05 | PASS | 000300.XSHG | 0.3131 | 0.0239 | 0.2825 | 1.1338 | -0.4416 | 0.7091 | 43.6474 | 5200.0000 | — |
| FMT_CSI800_BMKT | PASS | 000300.XSHG | 0.1605 | 0.0239 | 0.1335 | 0.6979 | -0.3048 | 0.5267 | 29.1521 | 4759.0000 | — |
| FMT_CSI800_CB | PASS | 000300.XSHG | 0.1740 | 0.0239 | 0.1466 | 0.7780 | -0.3219 | 0.5404 | 30.2658 | 4774.0000 | — |
| FMT_CSI800_CRASH | PASS | 000300.XSHG | 0.1727 | 0.0239 | 0.1454 | 0.7718 | -0.3121 | 0.5535 | 30.3895 | 4771.0000 | — |
| FMT_CSI800_E10 | PASS | 000300.XSHG | 0.1547 | 0.0239 | 0.1278 | 0.6667 | -0.3563 | 0.4343 | 29.1280 | 4758.0000 | — |
| FMT_CSI800_EWM | PASS | 000300.XSHG | 0.1593 | 0.0239 | 0.1323 | 0.6915 | -0.3179 | 0.5013 | 28.7835 | 4752.0000 | — |
| FMT_CSI800_FREE | PASS | 000300.XSHG | 0.1276 | 0.0239 | 0.1013 | 0.5608 | -0.3897 | 0.3274 | 24.9535 | 4649.0000 | — |
| FMT_EWM_CRASH | PASS | 000300.XSHG | 0.3024 | 0.0239 | 0.2721 | 1.1779 | -0.3527 | 0.8574 | 48.8245 | 5302.0000 | — |
| FMT_EWM_SECTOR | PASS | 000300.XSHG | 0.3058 | 0.0239 | 0.2754 | 1.1454 | -0.3391 | 0.9019 | 44.4652 | 5241.0000 | — |
| FMT_EWM_TREND | PASS | 000300.XSHG | 0.2504 | 0.0239 | 0.2212 | 1.0419 | -0.3513 | 0.7127 | 49.1193 | 5326.0000 | — |
| FMT_HYBRID_15 | PASS | 000300.XSHG | 0.3333 | 0.0239 | 0.3022 | 1.2472 | -0.3608 | 0.9238 | 61.8594 | 5677.0000 | — |
| FMT_IVOL_K20 | PASS | 000300.XSHG | 0.2501 | 0.0239 | 0.2210 | 0.9081 | -0.4118 | 0.6073 | 38.0755 | 5043.0000 | — |
| FMT_IVOL_RM | PASS | 000300.XSHG | 0.2922 | 0.0239 | 0.2621 | 1.0831 | -0.3859 | 0.7571 | 43.0161 | 5190.0000 | — |
| FMT_IVOL_SZNEUTRAL | PASS | 000300.XSHG | 0.2910 | 0.0239 | 0.2609 | 1.0772 | -0.3958 | 0.7353 | 43.0387 | 5191.0000 | — |
| FMT_MSIG_ALL | PASS | 000300.XSHG | 0.2080 | 0.0239 | 0.1798 | 0.7891 | -0.3722 | 0.5588 | 43.2615 | 5196.0000 | — |
| FMT_MSIG_SECN | PASS | 000300.XSHG | 0.2189 | 0.0239 | 0.1905 | 0.8660 | -0.3508 | 0.6240 | 61.7389 | 5805.0000 | — |
| FMT_NN_H3_TOP1_M1_V3 | PASS | 000300.XSHG | 0.0644 | 0.0239 | 0.0396 | 0.4001 | -0.2960 | 0.2176 | 113.6890 | 4206.0000 | — |
| FMT_REL_DD | PASS | 000300.XSHG | 0.2689 | 0.0239 | 0.2394 | 0.9974 | -0.3395 | 0.7920 | 40.7894 | 5110.0000 | — |
| FMT_RESIDUAL_MOM | PASS | 000300.XSHG | 0.2975 | 0.0239 | 0.2672 | 1.0410 | -0.4350 | 0.6838 | 44.0356 | 5231.0000 | — |
| FMT_SECNEUTRAL | PASS | 000300.XSHG | 0.2411 | 0.0239 | 0.2122 | 0.9581 | -0.3979 | 0.6060 | 68.6109 | 5981.0000 | — |
| FMT_SECTOR_CAP | PASS | 000300.XSHG | 0.2825 | 0.0239 | 0.2527 | 1.0485 | -0.3354 | 0.8424 | 42.8705 | 5177.0000 | — |
| FMT_SECTOR_DD | PASS | 000300.XSHG | 0.1913 | 0.0239 | 0.1635 | 0.9040 | -0.3525 | 0.5427 | 47.6492 | 5208.0000 | — |
| FMT_SECTOR_TREND | PASS | 000300.XSHG | 0.1945 | 0.0239 | 0.1667 | 0.9237 | -0.3243 | 0.5998 | 47.6427 | 5208.0000 | — |
| FMT_SOFT_TREND_3M | PASS | 000300.XSHG | 0.2497 | 0.0239 | 0.2205 | 1.0062 | -0.3236 | 0.7717 | 43.9798 | 5209.0000 | — |
| FMT_SOFT_TREND_6M | PASS | 000300.XSHG | 0.2479 | 0.0239 | 0.2189 | 1.0128 | -0.3298 | 0.7517 | 44.0203 | 5216.0000 | — |
| FMT_TREND | PASS | 000300.XSHG | 0.2080 | 0.0239 | 0.1799 | 0.9715 | -0.3859 | 0.5390 | 47.9761 | 5220.0000 | — |
| FMT_VOL_TREND | PASS | 000300.XSHG | 0.1628 | 0.0239 | 0.1357 | 1.1434 | -0.2307 | 0.7058 | 51.5546 | 5219.0000 | — |

## §2 各策略详细结果

### ✅ FMT_BMKEX_930

详见 [strategies/FMT_BMKEX_930/BACKTEST_REPORT.md](strategies/FMT_BMKEX_930/BACKTEST_REPORT.md)

### ✅ FMT_BMKEX_CR

详见 [strategies/FMT_BMKEX_CR/BACKTEST_REPORT.md](strategies/FMT_BMKEX_CR/BACKTEST_REPORT.md)

### ✅ FMT_CONSENSUS_K10_N30_LB12

详见 [strategies/FMT_CONSENSUS_K10_N30_LB12/BACKTEST_REPORT.md](strategies/FMT_CONSENSUS_K10_N30_LB12/BACKTEST_REPORT.md)

### ✅ FMT_CORR03_IVOL

详见 [strategies/FMT_CORR03_IVOL/BACKTEST_REPORT.md](strategies/FMT_CORR03_IVOL/BACKTEST_REPORT.md)

### ✅ FMT_CORR_PENALTY_05

详见 [strategies/FMT_CORR_PENALTY_05/BACKTEST_REPORT.md](strategies/FMT_CORR_PENALTY_05/BACKTEST_REPORT.md)

### ✅ FMT_CSI800_BMKT

详见 [strategies/FMT_CSI800_BMKT/BACKTEST_REPORT.md](strategies/FMT_CSI800_BMKT/BACKTEST_REPORT.md)

### ✅ FMT_CSI800_CB

详见 [strategies/FMT_CSI800_CB/BACKTEST_REPORT.md](strategies/FMT_CSI800_CB/BACKTEST_REPORT.md)

### ✅ FMT_CSI800_CRASH

详见 [strategies/FMT_CSI800_CRASH/BACKTEST_REPORT.md](strategies/FMT_CSI800_CRASH/BACKTEST_REPORT.md)

### ✅ FMT_CSI800_E10

详见 [strategies/FMT_CSI800_E10/BACKTEST_REPORT.md](strategies/FMT_CSI800_E10/BACKTEST_REPORT.md)

### ✅ FMT_CSI800_EWM

详见 [strategies/FMT_CSI800_EWM/BACKTEST_REPORT.md](strategies/FMT_CSI800_EWM/BACKTEST_REPORT.md)

### ✅ FMT_CSI800_FREE

详见 [strategies/FMT_CSI800_FREE/BACKTEST_REPORT.md](strategies/FMT_CSI800_FREE/BACKTEST_REPORT.md)

### ✅ FMT_EWM_CRASH

详见 [strategies/FMT_EWM_CRASH/BACKTEST_REPORT.md](strategies/FMT_EWM_CRASH/BACKTEST_REPORT.md)

### ✅ FMT_EWM_SECTOR

详见 [strategies/FMT_EWM_SECTOR/BACKTEST_REPORT.md](strategies/FMT_EWM_SECTOR/BACKTEST_REPORT.md)

### ✅ FMT_EWM_TREND

详见 [strategies/FMT_EWM_TREND/BACKTEST_REPORT.md](strategies/FMT_EWM_TREND/BACKTEST_REPORT.md)

### ✅ FMT_HYBRID_15

详见 [strategies/FMT_HYBRID_15/BACKTEST_REPORT.md](strategies/FMT_HYBRID_15/BACKTEST_REPORT.md)

### ✅ FMT_IVOL_K20

详见 [strategies/FMT_IVOL_K20/BACKTEST_REPORT.md](strategies/FMT_IVOL_K20/BACKTEST_REPORT.md)

### ✅ FMT_IVOL_RM

详见 [strategies/FMT_IVOL_RM/BACKTEST_REPORT.md](strategies/FMT_IVOL_RM/BACKTEST_REPORT.md)

### ✅ FMT_IVOL_SZNEUTRAL

详见 [strategies/FMT_IVOL_SZNEUTRAL/BACKTEST_REPORT.md](strategies/FMT_IVOL_SZNEUTRAL/BACKTEST_REPORT.md)

### ✅ FMT_MSIG_ALL

详见 [strategies/FMT_MSIG_ALL/BACKTEST_REPORT.md](strategies/FMT_MSIG_ALL/BACKTEST_REPORT.md)

### ✅ FMT_MSIG_SECN

详见 [strategies/FMT_MSIG_SECN/BACKTEST_REPORT.md](strategies/FMT_MSIG_SECN/BACKTEST_REPORT.md)

### ✅ FMT_NN_H3_TOP1_M1_V3

详见 [strategies/FMT_NN_H3_TOP1_M1_V3/BACKTEST_REPORT.md](strategies/FMT_NN_H3_TOP1_M1_V3/BACKTEST_REPORT.md)

### ✅ FMT_REL_DD

详见 [strategies/FMT_REL_DD/BACKTEST_REPORT.md](strategies/FMT_REL_DD/BACKTEST_REPORT.md)

### ✅ FMT_RESIDUAL_MOM

详见 [strategies/FMT_RESIDUAL_MOM/BACKTEST_REPORT.md](strategies/FMT_RESIDUAL_MOM/BACKTEST_REPORT.md)

### ✅ FMT_SECNEUTRAL

详见 [strategies/FMT_SECNEUTRAL/BACKTEST_REPORT.md](strategies/FMT_SECNEUTRAL/BACKTEST_REPORT.md)

### ✅ FMT_SECTOR_CAP

详见 [strategies/FMT_SECTOR_CAP/BACKTEST_REPORT.md](strategies/FMT_SECTOR_CAP/BACKTEST_REPORT.md)

### ✅ FMT_SECTOR_DD

详见 [strategies/FMT_SECTOR_DD/BACKTEST_REPORT.md](strategies/FMT_SECTOR_DD/BACKTEST_REPORT.md)

### ✅ FMT_SECTOR_TREND

详见 [strategies/FMT_SECTOR_TREND/BACKTEST_REPORT.md](strategies/FMT_SECTOR_TREND/BACKTEST_REPORT.md)

### ✅ FMT_SOFT_TREND_3M

详见 [strategies/FMT_SOFT_TREND_3M/BACKTEST_REPORT.md](strategies/FMT_SOFT_TREND_3M/BACKTEST_REPORT.md)

### ✅ FMT_SOFT_TREND_6M

详见 [strategies/FMT_SOFT_TREND_6M/BACKTEST_REPORT.md](strategies/FMT_SOFT_TREND_6M/BACKTEST_REPORT.md)

### ✅ FMT_TREND

详见 [strategies/FMT_TREND/BACKTEST_REPORT.md](strategies/FMT_TREND/BACKTEST_REPORT.md)

### ✅ FMT_VOL_TREND

详见 [strategies/FMT_VOL_TREND/BACKTEST_REPORT.md](strategies/FMT_VOL_TREND/BACKTEST_REPORT.md)

## §3 轮次回顾

r4 是因子动量策略的**探索性实验轮**, 共 31 个配置覆盖了 6 大类因子筛选方法: 基础IC/ICIR排序、EWM加权、波动率过滤、行业中性、相关性惩罚、混合策略。所有配置均通过 rqalpha 标准回测, 基准为沪深300 (000300.XSHG), 区间 2015-02 至 2026-05。

**核心发现**:

1. **因子数量K的影响**: r4 覆盖了多种K值, 但各策略的命名方式更偏实验性 (FMT_前缀), 不如 r6/r7 的统一 K 值网格清晰。全部 31 个配置超额均为正, 说明因子动量策略在 CSI300 宇宙下具备稳健的alpha来源。
2. **最高收益**: FMT_HYBRID_15 年化33.33%, 超额30.22%, Sharpe 1.247 — 混合策略的优势在于结合了不同因子筛选维度。
3. **最低回撤**: FMT_VOL_TREND MDD 仅-23.07%, 同时 Sharpe 达1.143, 是全场最具防御性的配置。
4. **EWM系列表现亮眼**: EWM_CRASH (Sharpe 1.178), EWM_SECTOR (Calmar 0.902), EWM_TREND (Sharpe 1.042) 均位于第一梯队, 指数加权对因子筛选有稳定增益。
5. **CSI800系列收益偏低**: 以中证800为目标池的配置 (FMT_CSI800_*) 在 CSI300 基准下收益偏低 (12.76%-17.40%), 但回撤也更温和, 适合作为跨市场参考。
6. **NN策略表现最弱**: FMT_NN_H3_TOP1_M1_V3 年化仅6.44%, Sharpe 0.400, 神经网络方法在因子动量场景未体现优势。

## §4 推荐配置

| 档位 | 策略代码 | 年化收益 | 超额收益 | Sharpe | 最大回撤 | Calmar | 特点 |
|------|---------|---------|---------|--------|---------|--------|------|
| 激进 | FMT_HYBRID_15 | 33.33% | 30.22% | 1.247 | -36.08% | 0.924 | 全场最优收益+Sharpe |
| 推荐 | FMT_EWM_SECTOR | 30.58% | 27.54% | 1.145 | -33.91% | 0.902 | 高收益+行业中性回撤可控 |
| 稳健 | FMT_VOL_TREND | 16.28% | 13.57% | 1.143 | -23.07% | 0.706 | 全场最低回撤+高Sharpe |

## §5 策略构建方式

本轮策略基于**因子动量 (Factor Momentum)** 框架构建:

1. **因子池**: 401个standard因子, 覆盖价值/成长/质量/动量/波动/流动性等维度
2. **因子筛选**: 每月末回看过去12个月各因子表现, 按 scoring 方法排序选 Top-K 因子
3. **截面打分**: 以入选因子的截面分数做等权或加权共识, 对全部股票打分排名
4. **持仓构建**: 等权持有排名前30的股票
5. **调仓频率**: 月度调仓 (每月最后一个交易日)
6. **前视偏差修复**: 2026-06-15修复scoring窗口前视偏差, 窗口从 `[T-LB+1:T+1]` 改为 `[T-LB:T]`, 排除当期前瞻收益/IC

**r4特有**: 31个配置覆盖了 6 大类因子筛选维度 (基础IC/ICIR、EWM、波动率、行业中性、相关性惩罚、混合), 属于探索性网格搜索, r6/r7 进一步收敛为 15 个统一 K 值网格配置。

## §6 下一步

- ✅ 无 SUSPECT — 可询问用户进入 standard