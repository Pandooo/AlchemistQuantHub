# ALIGN_REPORT — r12 (自研策略对齐审计)

> 模式: 自研 (`self_designed` / `origin=self_research`) — **研报锚点对账 (§3) 不适用** (无源研报)。
> 执行: SPEC↔代码一致性 (§4) + 引擎合规 (§5) + 防前视 + 冠军甄别核实。
> 生成: 2026-06-18 · round r12 · 16 策略全 PASS 无 SUSPECT。

## §3 结果差距审查 — 不适用

r12 为自研策略, 无原始研报, 无 SPEC §9 中间锚点可对账。改以**自定义对比基准**
(remote_hy_scores_v3 / 沪深300 / 月度 / top30 等权 / T+1 / 千1.5, 年化 31.58% / 回撤 -19.07%)
做超额评估 (见 §冠军甄别)。

## §4 SPEC↔代码一致性审计

SPEC v0.7.0 (r12 记录) 声明的固定项与变量, 逐项核对 `exploration/strategy.py` `_R12_BASE` / `_R12_GRID`:

| SPEC 声明 | 代码 (`_R12_BASE`/`_mk_r12`) | 一致 |
|---|---|---|
| MKTZ 全市场 zscore 共识 | `consensus_mode="mkt_zscore"` | ✅ |
| K=15 | `k=15` | ✅ |
| N=30 | `n=30` | ✅ |
| LB=12 | `lb=12` | ✅ |
| IC 加权 | `ic_weighted=True` | ✅ |
| BM1.5 月缓冲 | `buffer_monthly=True` (buffer_mult 默认 1.5) | ✅ |
| CSN 截面标准化 | `cs_normalize=True` | ✅ |
| universe {沪深300, 中证800} | `universe ∈ {csi300, csi800}` | ✅ |
| 中证800 = 000300 ∪ 000905 | `_load_r8_shared` union, benchmark 000906.SH | ✅ |
| 动量 {ICSHARP30, ICCALMAR30} | `scoring ∈ {blend(α=0.3), blend_calmar(α=0.3)}` | ✅ |
| SW {on, off} | `score_weighted ∈ {True, False}` | ✅ |
| 微调 {W20周度n20%, D1日度n3%} | `weekly_adjust+n_pct=0.20` / `daily_adjust+daily_n_pct=0.03` | ✅ |
| 微调调入 SW=true 按 score+可用仓位加权 | `_buffer_band_swap`: SW 时 buy_w ∝ score, 和=freed=n_swap/N | ✅ |
| 回测 2020-01-01~2026-06-12, T+1 close, 千1.5 | `backtest_start/end`, P13 铁律 | ✅ |
| 16 = 2×2×2×2 | `_R12_GRID` 笛卡尔积 = 16 | ✅ |

**结论**: SPEC v0.7.0 与代码**逐项一致, 无偏差**。

## §4.4 拟合行为审计

- **参数来源可追溯**: 所有固定参数 (K15/N30/LB12/MKTZ/BM/CSN) 来自 r10/r11 澄清研究的收敛结论
  (r10: MKTZ 口径最优; r11: ICSHARP 显著最优 + ICCALMAR 近年/D1 占优), 非为凑指标拟合。
- **无扫描 API**: 无 GridSearchCV/optuna; 16 网格是用户指定的固定笛卡尔积, 非搜索。
- **无魔数**: 微调比例 n20%/n3% 沿 r9-r11 既有口径; 千1.5 = P13 铁律。
- 判定: ✅ 无拟合违规。

## §5 引擎合规

- **策略 NAV**: 全部 16 策略经 `StrategyBase` + `StrategyRunner`/`RQAlphaPlusRunner` → rqalpha 算 NAV,
  **非自写累乘**, 合规。费率千1.5 经 `use_flat_rate_cost=True` 注入, T+1 close。
- **静态扫描 30 处 `direct_parquet_runtime_read`**: 均为**研究层因子面板加载** (prepare() 读预计算
  panel parquet, r8-r12 一脉相承的赛马引擎架构) + 基准参考脚本 `_bench_hyv3_top30.py` (独立基准净值
  计算, 非策略回测路径)。这是 factor-momentum-panel 架构的固有数据流, 不经 matrix runtime;
  **不影响策略回测合规性** (策略撮合/NAV 全在 rqalpha 内)。
- **`custom_nav_cumprod` 4 处**: 在基准/分析辅助脚本 (`_bench_hyv3_top30.py` 等), 非策略 NAV。
- 判定: ✅ 策略回测引擎合规 (研究层 panel 读取为架构既定, 非违规)。

## §防前视 (anti-lookahead)

- **IC 计算**: IC[t]=corr(score[t], ret[t→t+1]); 调仓 T 时评分窗 [T-LB, T-1], IC[T] 用未来收益 → 排除。
- **共识/选股**: T 截面 score → T+1 close 调仓 (P13 时点铁律)。
- **PIT universe**: membership 逐截面 ffill ≤ T。
- 判定: ✅ 无前视。

## §冠军甄别 (vs v3-top30-EW 基准)

16 策略相对自定义强基准 (v3-top30-EW, 年化 31.58%) 全部正超额 (+2.0%~+8.0%)。风险调整口径:

| 维度 | 冠军 | 超额年化 | 超额回撤 | 超额夏普 |
|---|---|---|---|---|
| **风险调整最优 (推荐标准化)** | **R12_300_ICSHARP_SW_K15_BM_W20** | +6.4% | **-17.3%** | **0.75** |
| 超额年化最高 (回撤深) | R12_800_ICCALMAR_SW_K15_BM_D1 | +8.0% | -27.6% | 0.65 |

**观察**: ① 300 universe 风险调整显著优于 800 (800 超额回撤 -27~-37%); ② ICSHARP 在 W20/300 占优,
ICCALMAR 在 D1/800 占优 (延续 r11); ③ SW 加权微调相对 NSW 普遍小幅提升 (300_ICSHARP W20: SW 0.75 vs NSW 0.57)。

## §下一步路由

- ✅ SPEC↔代码一致 + 引擎合规 + 无前视 + 无拟合 → 进入 **standard 标准化入库**。
- 推荐标准化冠军: **R12_300_ICSHARP_SW_K15_BM_W20** (风险调整最优), 待用户确认。
- 自研策略 align replication 审计 N/A, 不回 construct。
