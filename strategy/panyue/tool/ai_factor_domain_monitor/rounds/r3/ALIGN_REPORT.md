# AI 因子多域监控框架 r3 ALIGN REPORT

- 日期：2026-08-17
- 对齐对象：`SPEC.md` v0.2.0、`exploration/strategy.py`、r3 全量回测与研究产物
- 回测区间：2020-01-02 至 2026-06-15
- 结论：**PASS（研究框架、时序、成本、域与基准口径一致）**
- 入库状态：**未 standardize；须用户 checkpoint**

## 1. 结论边界

本轮 PASS 表示 31 个 AI 因子与 5 个宽基域构成的 155 个 factor-domain cell 均完成确定性回测，且实现与 SPEC 一致。它不表示所有因子有效或盈利，也不表示当前 AI 池已具备持续实盘跟踪条件。

通用 `spec_diff.py` 将 A1–A9 全部标为 `unmatched`，原因是这些锚点是结构、集合、时序和成本断言，不是可从 `statistic_all.csv` 解析的收益率区间。下表使用注册快照、PIT 域矩阵、回测产物及独立复算完成对齐。

## 2. A1–A9 对齐

| 锚点 | 实际证据 | 结论 |
|---|---|---|
| A1 v1 factor snapshot | 31 个 active factor code；StateIndex 解析为 31 registered、0 non-registered；快照 ID `050cdc093a71cd1b` | PASS |
| A2 cell 数 | `_summary.csv` 155 行；5 域各 31；0 个 benchmark strategy cell | PASS |
| A3 csi800 | 2026-07-03：`|300∪500|=800`，300/500 交集为 0 | PASS |
| A4 csi1800 | 2026-07-03：`|300∪500∪1000|=1800`，三域两两交集均为 0 | PASS |
| A4b csi1800 基准 | 仅使用 `000906.XSHG` 与 `000852.XSHG`；T-1 自由流通市值权重。31 份基准净值完全一致，独立复算最大绝对误差 `2.22e-16`；首个有效日权重为 0.81265855 / 0.18734148 | PASS |
| A5 组数边界 | N=99/100/1000/1001 分别返回 5/10/10/20；全量 active 记录中 300/500/800/1000 为 10 组，1800 为 20 组 | PASS |
| A6 权重 | 179,063 个 active factor-domain-date 目标组均有持仓，缺失组 0、额外 inactive 组 0，目标权重和最大误差 0 | PASS |
| A7 时序 | 1,560 对 signal/execution 日期全部满足 execution>signal，且 execution 为下一交易日；首对 2020-01-02→2020-01-03，末对 2026-06-12→2026-06-15 | PASS |
| A8 成本 | 单边综合费率 0.0015，round-trip 0.003；另加每边 5bp 滑点；T+1 close 执行 | PASS |
| A9 NAV 一致性 | 抽样 `AIFDM_CSI300_FIMAGE_PUBLIC_V1`，2024–2025 共 484 个有效交易日；RQAlpha 实际持仓收益与 `close_adj` 独立复核相关系数 0.999637；绝对毛收益≥10bp 的 424 日方向一致率 99.292% | PASS |

## 3. 全量产物一致性

| 产物 | 实际规模 | 期望/说明 |
|---|---:|---|
| `strategies/_summary.csv` | 155 策略 | 155 PASS、0 FAIL、0 SUSPECT；每域 31 |
| `results/eligibility.parquet` | 241,800 行 | 155×1,560 |
| `results/sleeve_nav.parquet` | 241,955 行 | 155×1,561 |
| `results/sleeve_holdings.parquet` | 11,031,280 行 | active 目标持仓明细 |
| `results/metric_cube.parquet` | 19,356,400 行 | 155×1,561×5 horizon×16 metric |
| `results/data_coverage.json` | completed=155 / expected=155 | 因子可用性与 inactive 原因 |

metric cube 的 horizon 为 5/10/20/60/120 日，16 个指标完整注册，收益口径唯一为 `net_index_excess`。域基准映射为：沪深300 `000300.XSHG`、中证500 `000905.XSHG`、中证1000 `000852.XSHG`、中证800 `000906.XSHG`、中证1800 `COMPOSITE:csi1800`。

## 4. 覆盖门控审计

- 145/155 个 cell 至少有一个 active 日期；15 个 cell 在全部 1,560 个信号日均 active。
- 10 个零活跃 cell 中，5 个是 `SCORES_CITIC1_HY` 行业轴因子在 5 个股票域内明确失配；另 5 个是 RNNFUND 系列在中证1000内未达到 85% 截面覆盖门槛。
- 上述 cell 均被 eligibility 门控为现金，不把缺失值补齐为虚假因子值，也不把现金期零收益解释为有效低波表现。
- inactive 原因总计：`factor_axis_not_cn_stock` 7,800 条、`coverage_below_threshold` 23,162 条、`missing_exact_date` 31,775 条。

## 5. 引擎与拟合审计

- `check_fitting_behavior.py`：0 finding。本轮未按全样本 Sharpe/收益反向修改参数。
- 通用静态引擎检查命中 5 个 `read_parquet` 与 1 个 `cumprod`：
  - 2 个 factor score 读取发生在 `prepare()`，且只读 standard factor raw score；`handle_bar()` 不读 Parquet。
  - 3 个 Parquet 读取及 `excess_nav.cumprod()` 发生在回测结束后的 round artifact 汇总，仅构造派生研究产物，不替代 RQAlpha 账户净值。
  - 因而 6 项均判定为启发式误报，不构成回测引擎违规。
- RQAlpha 全量回测 exit=0，155 策略均通过业务嗅探，无 SUSPECT。

## 6. 保留风险

- v1 的 31 因子是 2026-08-16 存量 registered 快照，用于回看 2020–2026 存在 AI 池存活者偏差。
- 上游模型 score 缺真实生产到达时间，exact-date 防止了策略层前填，但不能消除模型训练区间与回测期重叠风险。
- 多个因子已停更；本轮只能用于动态动量框架的第一阶段研究，不能宣称 2026-08-17 后可持续跟踪。
- 300/800/1800 互相嵌套。阶段 2 allocator 必须单独处理重复股票、重复风险预算、多重检验和 purged walk-forward/embargo。
- 中证3800 仅冻结注册定义（800+1000+2000，T-1 自由流通市值合成），本轮未启用、未产生 cell。

## 7. 最终判定

`r3` 满足 forward→align 闭环，可作为阶段 2“动态多指标动量/allocator”研究的输入。阶段 2 策略逻辑、训练标签、优化目标与样本外切分仍需新 SPEC 和用户 checkpoint；本轮不自动 standard 入库。
