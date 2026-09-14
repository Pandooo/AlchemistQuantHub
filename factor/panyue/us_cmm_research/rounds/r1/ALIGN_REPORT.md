# ALIGN REPORT — us_cmm_research r1 (US_CMM_MKT + 对照 US_SM_12_2)

> 生成日期：2026-09-12
> 模式：full
> 审计模式：主进程独立执行 §3 / §5 / §6 (用户纪律"能不起就不起"; §4 SPEC 审计沿用 2026-09-11 spec-only 报告 `factor/panyue/us_cmm_research/ALIGN_REPORT.md`, 本轮只补三方参数对齐与 P14)
> Round：r1
> SPEC 版本：0.1.1
> 原始来源：Beckmeyer & Wiedemann (2025, JBF 181) "All Days Are Not Created Equal"; 文献ID manual_20260911_129136
> 本轮口径：Market CMM 变体 (26 个市场类特征), 论文字面目标 (κ=1, z-score 标签, MSE), 首窗 2000–2009 扩窗每 2 年重估; universe = is_active ∧ 上市≥365 天 ∧ 形成期 ≥208 有效日; 样本外 2009-12-31 信号 ~ 2026-08-25

---

## §0 概览

**锚点对账聚合** (来自 §3.1):

| 项 | 数 |
|---|---|
| 终态指标锚点总数 (§3.1.1) | 4 |
| 中间产物锚点总数 (§3.1.2) | 9 (A1–A9) |
| ✅ within | 3 终态 + 1 中间 (A8) |
| ⬆️ above | 0 |
| ⬇️ below | 1 终态 (多空 Sharpe) + 2 中间 (A2, A9) |
| ❌ flag (方向反/严重偏差) | 4 中间 (A1-VW, A3, A4, A6) |
| ⚠️ unmatched / partial | 2 中间 (A5 partial, A7 unmatched) |

**优化建议聚合** (来自 §3.6):

| 优先级 | 项 |
|---|---|
| [高] | 1 — 标签截面标准化读法 (M1) 改为 rank-normal 进入 r2 (原文 fn4 模糊, 消融证据单向) |
| [中] | 2 — 会计特征接入 (Hybrid/Acc. CMM, 论文 Table 15 主贡献); 交易所标志 matrix (NYSE 断点锚点) |
| [低/慎重] | 3 — κ / lr / 损失形式等训练超参 (消融已证 κ=50 有害, 其余无改善) |

---

## §3 结果差距审查

### §3.1 锚点对齐 (结果对账)

#### §3.1.1 终态指标锚点对账 (自动 `spec_diff.py` + 手工补 L/S)

> 平台标准产物 (等权 10 组, NET 千 1.5, month_end / entry_lag 1, engine=lightbacktest); `spec_diff_report.json` + `ALIGN_DIFF_US_CMM_MKT.md`

| 锚点 | SPEC 区间 | 实际 (US_CMM_MKT) | 对照 (US_SM_12_2) | 判定 |
|---|---|---|---|---|
| 月频 RankIC 均值 | [2%, 6%] | **4.49%** (胜率 63.8%) | 4.63% (65.8%) | ✅ within (但**不高于 SM**) |
| ICIR (年化, = 月频 × √12) | [1.0, 2.8] (0.1.1 勘定单位; spec_diff 用旧月频区间报 flag 系单位错配) | 1.26 (月频 0.36) | 1.27 | ✅ within |
| 多空年化 (G10−G1, NET) | [5%, 15%] | **7.8%** (L/S 净值 3.49) | −0.84% (0.87) | ✅ within |
| 多空 Sharpe (日频 L/S 收益年化) | [0.5, 1.2] | **0.43** (均值 12.1%, σ 28.0%) | 0.14 | ⬇️ below (小幅) |

#### §3.1.2 中间产物锚点对账 (手工, 论文口径复算见 `eval/anchors_r1.md` / `eval/analysis_r1.md` / `eval/domains_phase_r1.md`)

| 锚点 | 原文值 (来源页) | 实际值 | 判定 |
|---|---|---|---|
| A1 Market CMM 十分组 H−L (VW): 年化 / σ / SR / MDD | 13.7% / 16.2% / 0.844 / −62.6%; SM 13.2% / 26.9% / 0.490 / −80.3% (📖 p15 表15) | **VW**: CMM 10.3% / 27.1% / 0.38 / −49.4%; SM 16.5% / 29.9% / 0.55 / −61.8%。**EW**: CMM 13.4% / 20.8% / 0.64 / −35.8%; SM 5.8% / 23.3% / 0.25 / −77.4% | ❌ flag (VW 下 CMM 年化与 Sharpe **低于** SM, 与原文"CMM ≥ SM 且 σ/MDD 大幅更优"相反; 只有 σ、MDD 方向一致; EW 下 CMM 明显优于 SM) |
| A2 2003 后美股 (全特征): CMM 11.9% / SR 0.93 (表1) 或 14.5% / 1.03 (表7) vs SM ≈4.4% / 0.15 | 📖 p4 / p10 | 本地 SM 本身 VW 16.5% / 0.55 (2010–2026 动量在本地样本表现远好于论文 2003–2022 的 SM); CMM 未超 SM | ⬇️ below (相对关系未复现; 绝对水平不可比) |
| A3 权重稀疏性: 前 2 天 30%, 前 35 天 >50%, 前 15% 天 ≈50% | 📖 p5 / Fig.2 | 前 2 天 **0.9%** (等权 0.87%), 前 35 天 15.5%, 前 15% 天 15.5% — 权重≈等权; ẑ 截面 std 0.36, \|ẑ\| p95 0.84 (论文 Fig.5 ±50 量级) | ❌ flag (权重函数退化为等权) |
| A4 权重与 \|r\| 显著正相关 (反应不足) 公司占 63%–87%, 过度反应 <10% | 📖 p7 Fig.3 | 反应不足 21.7% vs 过度反应 20.6% (对称, 即噪声) | ❌ flag |
| A5 独立双重分组: SM 各组内 CMM H−L 0.8–1.7%/月显著; CMM 各组内 SM H−L 不显著 | 📖 p5 表2 | VW 5×5 (仅 79 个月 25 格齐): SM 各行内 CMM H−L 0.15–1.06%/月 (方向一致但小、未检验显著); CMM 各列内 SM H−L −1.17~+1.87 (混合) | ⚠️ partial |
| A6 生成回归: CMM~SM α 1.4%/月 (t 7.53), β 0.19; SM~CMM 截距不显著 | 📖 p12 表10 | CMM~SM: **α −0.05%/月 (t −0.16), β 0.66 (t 6.8)**; SM~CMM: α 0.69% (t 1.57), β 0.80 | ❌ flag (CMM 不包容 SM; VW H−L 视角下 CMM ≈ 被稀释的 SM) |
| A7 财报日权重 +115% / \|r\|>Q95 日 +542% | 📖 p6 表3 | 无财报/FOMC 日历 matrix; \|r\|>Q95 权重放大在等权退化下无意义 | ⚠️ unmatched |
| A8 相位稳健 (fixed_interval 21 × 21 个起点) | 平台纪律 | CMM 多头年化 min 8.7% / 中位 10.6% / max 13.3%, 全部为正, 21 起点中多数 ≥ SM (中位 9.6%); **月末相位 (16.7%) 明显高于固定间隔中位 (10.6%)** → 主档水平含约 6pp 月末日历效应 | ✅ within (方向稳健) + ⚠️ 水平提示 |
| A9 域检验 S&P 500 / NDX 100 | 平台纪律 ([历史经验] us_deep_alpha_smallcap_confined) | S&P 500 域: RankIC CMM 0.0043 / SM 0.0042 (胜率 ≈53%, 无信号), 多头 12.1% vs 12.7%, L/S −1.8% vs −0.7%; NDX 100: IC 0.021 / 0.020, 多头 22.1% vs 23.5% (相对 ^IXIC +5.6% / +6.9%), L/S 5.9% vs 8.0% | ⬇️ below (大盘域内 CMM ≈ SM 且 S&P 域两者均无预测力; 全域优势来自小盘段) |

**输出聚合**: total 13 / within 4 / above 0 / below 3 / flag 4 / partial+unmatched 2。

### §3.2 数据合约复审

| 检查项 | SPEC 数据源 | 原文数据源 | 口径差异 | 偏差影响方向 | 判定 |
|---|---|---|---|---|---|
| 特征集 | 26 个市场类 (JKP 市场类子集, 无 5 年窗特征) | 153 个 JKP (含会计 + 混合) | 缺会计/混合特征; 论文 Table 15: Acc. CMM 18.3% > Market 13.7% ≈ SM 13.2%, Ret. CMM 6.3% | 系统性压低 CMM 相对 SM 的优势 | **数据可解释** (A1/A6 差距的第一候选) |
| 样本期 / 池 | 2000 起训练, 样本外 2010–2026, 池 1,000–5,200 只, 复权因子早年缺 5–7% | CRSP 1973–2022, 样本外 1983–2022 | 首窗样本量约为论文的 1/3–1/2; SM 在本地样本外 (2010–2026) 表现强于论文 2003–2022 (VW 16.5% vs 4.3%) | 相对关系 CMM/SM 的基准不同 | 数据可解释 (部分) |
| 市值 (VW 锚点 / size 特征) | gild 市值 2000–2009 覆盖 77–84% | CRSP 全覆盖 | A1/A5/A6 的 VW 复算剔除无市值标的; size/turnover 特征早期 1/5 为中位填充 | VW 锚点样本偏向大盘 | 数据可解释 (小) |
| 交易所标志 | 无 | CRSP EXCHCD (NYSE 断点) | A1 用全池断点 (📖 fn5 称结论不变) | 小 | 不相关 |
| 复权链缺陷链剔除 (前视) / 无 DLRET | 继承 | CRSP 含退市收益 | 回测偏乐观 (空头端) | 小 | 不相关 (方向不足以解释 A6) |

**数据层结论**: 4 项差异中 2 项 (特征集缺会计、样本期/池) 可解释 A1/A2/A6 的"CMM 不超 SM"; 但**不能解释 A3/A4 (权重退化)** —— 论文 Market CMM 也有非等权权重 (否则不会出现 σ 16.2% vs 26.9%), 本地权重退化另有原因 (§3.4/§3.5)。

### §3.3 显性信息对比

| SPEC 环节 | SPEC 描述 | 原文描述 | 原文位置 | 等价性 | 影响方向 | 影响量级 |
|---|---|---|---|---|---|---|
| 形成期与权重公式 | d∈[22,252], softmax(ẑ·r), 有效日内归一 | 同 (全 231 天归一) | p3–4 Eq.1–9 | 等价 (缺失日 <10% 时数值差异可忽略) | — | ≈0 |
| 目标函数 | MSE(z-score 标签, CMM) | "squared distance ... cross-sectionally normalize the target" | p4 + fn4 | **读法等价但非唯一** (z-score vs rank-normal, 见 §3.4) | 见 §3.4 | 大 (消融: IC 4.8% → 6.3%) |
| 网络 | 32/16/8 + BN + GELU, 线性输出 | 三隐层 (GKX), GELU | p4 fn2 / GKX | 等价 | — | — |
| 训练日程 | 首窗 10 年, 末 30% 月验证, 每 2 年扩窗 | 同 | p4 | 等价 (起点 2000 vs 1973) | — | — |
| 组合构造 (锚点复算) | 全池断点 VW 十分组, 月末→月末 | NYSE 断点 VW 十分组 | p4 | 近似等价 (fn5) | 小 | ±1pp |
| 平台回测口径 | 等权 10/20 组, T+1 收盘, 千 1.5 | VW, T 收盘, 无费率 (表8 另计半价差) | p4 / p10 | 不等价 (平台铁律, SPEC.7.3 已登记) | 等权抬高小盘权重 → 放大 CMM 空头端优势 | 中 (EW L/S 7.8% vs VW H−L 10.3%−16.5%=负差) |

**显性层结论**: 1 个环节 (目标函数的"截面标准化"读法) 存在实质性替代解释, 其余等价或已登记差异。

### §3.4 隐含信息对比

| 隐含决策 | 来源 | 当前假设 | 原文间接线索 / 消融证据 | 判定 |
|---|---|---|---|---|
| M1 标签截面标准化形式 | [假设] z-score | (a) z-score | fn4 只说 "cross-sectionally normalize"; **消融 M1b (rank-normal)**: OOS 月 RankIC **+0.0632 (胜率 71%, ICIR 0.53)** vs 主线 +0.0483 / SM +0.0496; 平台 10 组: IC 5.96%, 多头 15.9%, 空头 1.4%, L/S 7.1%; 论文口径 VW H−L **20.6% / SR 0.69 / MDD −49.6%** (> SM 16.5% / 0.55 / −61.8%), A6 回归 α **+0.76%/月 (t 1.69)** 且反向不显著 —— 方向与论文一致 | ⚠️ 存疑 → **建议 r2 改读法 (b)**; 两种读法都是原文允许的, 不属于逆向调参; 但选择依据含样本外结果, 需在 SPEC 明示并把 r1/r2 并列报告 |
| M2 预测是否截面标准化 | [假设] 否 (字面) | (a) | 消融 M2b (batch 内标准化预测): IC 4.55% ≈ 主线, 权重仍≈等权; 无改善 | ✅ 维持字面 |
| M3 缺失日处理 | [用户裁定] 有效日内归一 | (a) | 形成期缺失 <10%, 数值影响可忽略 | ✅ 合理 |
| M5 集成 | [假设] 5 seed 均值 | (b) | 5 seed ẑ 两两秩相关仅 0.34 (主线) / 0.41 (M1b): 单 seed 噪声大, 平均必要 | ✅ 合理 |
| M7 市场代理 | [假设] 域等权 | (a) | 无证据显示影响 | ✅ 合理 |
| M9 批次服务边界 | 推演 | label_cutoff ≤ T | leakage_audit PASS; 批次 manifest 校验通过 | ✅ |
| κ (输出尺度) | 工程 [假设] 1.0 | 1.0 | κ=50: 训练 MSE↓ 验证 MSE↑ (1.0035 > 1.0), OOS IC 崩到 0.97%; 大 ẑ 倾斜是样本内噪声 | ✅ 维持 (κ 不是问题) |
| lr / patience (GKX 附录待核) | [借鉴值·待核] 1e-3 / 5 | — | lr=1e-2 消融: IC 4.59% ≈ 主线, 权重略离散 (ẑ std 1.34) 无收益 | ✅ 维持; 附录仍待核 |

**隐含层结论**: 7 项中 6 项合理, **1 项 (M1) 存疑且有单向消融证据**。

### §3.5 偏差归因判定

leakage_audit: 两因子 **PASS** (无 `[EXEC_LEAKAGE]`); `preprocess_lineage.duplicate_check` PASS; params.json 与 SPEC.7 一致 (§4.3)。

| 锚点 | 关键证据 | 定向检查位置 | 归因标签 | 说明 |
|---|---|---|---|---|
| A3 / A4 权重退化 | ẑ std 0.36, 权重≈等权; κ=50 验证变差; M1b 后 ẑ std 0.55 且 IC 提升但稀疏性仍弱 | `train_r1.py` 早停曲线 (val 0.9995 首轮即最优), `eval_pack_r1.py` | `[FACTOR_SPEC]` (M1 读法) + `[DATA]` (缺会计特征: 论文称市场信息本身信息量有限) + `[UNKNOWN]` (GKX 附录级优化细节未核) | 不是实现 bug: selftest / SM 对拍 (max diff 0) / CMM pack-vs-runner 对拍 (max diff 2.6e-4, corr 1.0) 全通过 |
| A1-VW / A6 CMM 不包容 SM | VW H−L CMM 10.3% < SM 16.5%; α≈0 | `eval/anchors_r1.md` | 同上 (权重≈等权 ⇒ CMM≈SM 的稀释版) | M1b 下 VW 20.6% > 16.5%, α 0.76% (t 1.69) → 方向翻正 |
| 多空 Sharpe 0.43 (SPEC 0.5–1.2) | L/S 年化波动 28% | `long_short_returns.parquet` | `[EXEC_CONSTRAINT]` (等权 + 全域含微盘空头端) + `[DATA]` | 小幅 below; 大盘域内 L/S 为负 (A9) |
| A9 大盘域无信号 | S&P 域 IC 0.004 (CMM 与 SM 相同) | `eval/domains_phase_r1.md` | `[DATA]` (美股大盘动量 2010–2026 本身弱, SM 亦 0.004) | 与 [历史经验] us_deep_alpha_smallcap_confined 同型; 不是模型问题 |
| A8 月末相位溢价 | month_end 16.7% vs fixed 21 中位 10.6% | `eval/phase` | `[EXEC_CONSTRAINT]` (调仓相位) | 论文即月末; 但报告多头水平时必须并列相位中位数 |

**归因结论**: 6 个超界锚点完成归因; 主因是 **M1 读法 + 特征集缺会计信息** 两条, 无实现 bug, 无泄漏。

### §3.6 per-anchor 决策卡

#### 锚点 1: A3/A4/A6 (权重退化 ⇒ CMM 不包容 SM)
- **偏差**: 方向相反 (论文 CMM ⊃ SM; 本地 α≈0, 权重等权)
- **偏差幅度**: 方向相反
- **归因标签**: `[FACTOR_SPEC]` (M1) / `[DATA]` (特征集)
- **归因证据**: §3.4 M1b 消融 (IC +0.015, VW H−L +10pp, α 0.76% t 1.69); §3.2 论文 Table 15 会计信息主贡献
- **建议方向**: **修 SPEC** — r2 把 M1 选定方案改为 (b) rank-normal (原文 fn4 允许的第二读法), 其余不动; 会计特征作 r3
- **优先级**: [高] (合法: 原文模糊项二选一, 非逆向猜参; 但须在 SPEC 明示选择依据含样本外消融, 并把 r1 主线一并保留报告)

#### 锚点 2: A1-VW / A2 (Market CMM 年化 < SM)
- **偏差**: VW 下 −6pp 年化, Sharpe 0.38 vs 0.55
- **偏差幅度**: 大
- **归因标签**: `[DATA]` + 锚点 1 同源
- **建议方向**: 随锚点 1 复核; 仍低则**接受** (论文 Market 变体本身对 SM 的年化优势仅 0.5pp, 主要是 σ/MDD)
- **优先级**: [中]

#### 锚点 3: 多空 Sharpe 0.43 / A9 大盘域无信号
- **偏差**: 小幅 below / 域内无信号
- **归因标签**: `[EXEC_CONSTRAINT]` + `[DATA]`
- **建议方向**: **接受并如实报告** (等权全域口径下 alpha 来自小盘段; 大盘域 CMM ≈ SM ≈ 0); standard 入库前提须写明适用域
- **优先级**: [低/慎重]

#### 锚点 4: A8 月末相位溢价
- **建议方向**: 报告多头绝对水平时并列 fixed-interval 相位中位 (10.6%) 与月末 (16.7%); 不改 SPEC (论文即月末)
- **优先级**: [低]

#### 优化建议汇总

| 建议 | 优先级 | 涉及锚点 |
|---|---|---|
| 修 SPEC (M1 → rank-normal) → construct/backtest r2 (只改标签读法, 其余冻结) | [高] | A3, A4, A6, A1 |
| 会计特征接入 (gild 财报 raw 2010 起建 PIT matrix) → r3 Hybrid/Acc. CMM | [中] | A1, A2, A3 |
| 接受: 等权 L/S Sharpe 0.43、大盘域无信号、月末相位溢价 → 写入适用域说明 | [低/慎重] | Sharpe, A8, A9 |
| 不采纳: κ 放大 / lr 1e-2 / M2b 相关性损失 (消融无改善或有害) | — | — |

---

## §4 SPEC 审计 (增量; 全文见 spec-only 报告)

### §4.3 Backtest 参数与产物三方对齐

`run_params_from_spec.py --require-valid` PASS。`params.json` (US_CMM_MKT/single) 与 SPEC.7.2 逐项一致: `rebalance_mode=month_end` / `rebalance_period=21` / `entry_lag=1` / `n_groups=10` / `direction=high` / `benchmark=^IXIC` / `benchmark_field=fmp_global_benchmark_dividend_adjusted_eod_1d_close` / `winsorize_sigma=None` / `standardize=rank_pct` / `exclude_st=false` / `exclude_suspended=false` / `exclude_untradeable=true` / `tradeable_field=gild_us_eq_stock_1d_is_active` / `close/adj = gild` / `engine=lightbacktest` / `market_fields` 与 `lightbacktest_options` = SPEC.7.2.2 (经项目层 driver 注入, 来源已记 `run_params.sources`)。`universe=all_market` (解析器默认, SPEC 0.1.1 已改写为显式; 按地区取 gild is_active 成员表)。`st_field / suspended_field / listed_date_field` 落回 A 股默认名但对应开关为 false/None, 未被消费。20 组附加档仅 `n_groups=20` 不同 (CLI 显式覆盖, 产物在 `eval/n20`)。

**判定**: ✅ 原文/SPEC/产物一致 8 项; ⚠️ 已登记差异 5 项 (P13 铁律与数据边界); ❌ 0。无需重跑。

### §4.4 / §5 P14 训练工程合规 (主进程直读 `train_r1.py`)

| 项 | 结果 |
|---|---|
| ep 级中继: `_resume_path` / `_save_resume` (tmp→os.replace 原子写) / resume 优先于冷启动 / 正式 checkpoint 后 `unlink` | ✅ (selftest [3]: 中断后 epoch 序列 1,2,3,4 连续) |
| 设备全调度: `_GpuPack` 常驻设备 / `_batch_gpu` 全设备张量 / epoch 内 loss 设备累积、epoch 末一次 `.cpu()` / CPU 路径仅 selftest | ✅ (selftest [2]: 设备 vs numpy 路径 max diff 6e-10) |
| 训练可观测 | ✅ 每 5 ep 日志 + manifest.history |

## §5 引擎合规

| 检查项 | 结果 |
|---|---|
| 自写 NAV / 自定义引擎旁路 / qlib import | 否 — score 由 `run_factor.py` (FactorRunner) 产出, 回测由 `run_backtest.py` (经 `exploration/run_backtest_r1.py` 薄包装, 仅 `dataclasses.replace` 注入两个 dict 参数) 调 `run_score_backtest(engine=lightbacktest)`; 研究分析脚本 (`analysis_*.py`) 只读标准产物或 pack, 不产出替代净值 |
| 参数一致性 | `score_params.json` / `params.json` 可由 `run_params_from_spec.py` 还原 (§4.3) |
| `validate_artifacts.py --rebalance-period 21` | ✅ PASS 所有产物齐全 |
| Parity | pack 路径 vs FactorRunner 路径: SM 3,724 只逐位一致 (max diff 0); CMM 201 个月池规模全等, max\|diff\| 2.6e-4, 逐月 corr 1.0 (float32 pack vs float64 服务) |
| ★ 平台缺陷 (本轮修复, quant_core 1.3.0a0 提议, align 四项 PASS) | ① 执行器/回测标准日历只有 cn/hk → 新增 `gild_us_all_market_trading_calendar_1d_is_open` + `us` 登记; ② `Universe.all_market` 成员表按地区 (us → is_active); ③ 分组成员符号策略按地区 (us → 恒等)。修前美股因子: 窗口丢日/插空行、score 全 NaN、分组净值恒 1.0 |

## §6 经验启示

| 匹配经验 | 类别 | 与本次差距的关联 | 建议行动 |
|---|---|---|---|
| us_deep_alpha_smallcap_confined | 诊断 | A9: S&P 域 IC 0.004 (CMM 与 SM 相同) — 美股量价信号集中在小盘段, 第 4 次同型 | 适用域写进 standard 元信息; 不以全域 IC 论优劣 |
| us_backtest_tooling_traps | 诊断 | "净值恒 1.0 而 IC 正常" 再次出现 (符号策略), 本轮已在 quant_core 根治 | 见 §5 |
| us_domain_check_before_training | 方法 | 域检验本轮已作为 A9 前置 | — |
| style_channels_into_nn_judged_negative | 诊断 | 26 个市场特征经 FFN 只学到近等权 ẑ; 与"风格喂网络不如线性用"同向 | r2/r3 对照: 线性 FM 回归 (26 特征) 的多头收益作参照 |
| rebalance-phase-sensitivity (memory) | 方法 | A8: 月末相位 +6pp | 报告并列相位中位数 |
| single-seed-lottery-risk (memory) | 方法 | 5 seed ẑ 秩相关仅 0.34 | 保持 5 seed 均值 |

**经验覆盖率**: 6/6 差距项有经验库匹配。

---

## §7 综合结论

- **过程还原度**: 公式 / 网络 / 训练日程 / 评价口径均按原文实现, 无泄漏、无实现 bug (双路径对拍通过), 平台三处美股缺陷已修。
- **结果**: 论文字面读法 (z-score 标签) 下, 权重函数退化为等权 (A3/A4 ❌), CMM 在等权全域回测中优于 SM (多头 16.7% vs 13.6%, L/S 7.8% vs −0.8%) 但在论文口径 (VW 十分组) 下**不包容 SM** (A6 α≈0, A1-VW 低于 SM); 大盘域两者均无信号 (A9)。**r1 主线不满足 standard 入库的锚点条件** (within 4/13)。
- **单向证据**: 原文 fn4 "cross-sectionally normalize" 的另一读法 (rank-normal, M1b) 使 IC 4.8% → 6.3%、VW H−L 20.6% > SM 16.5%、A6 方向翻正 (α 0.76%/月 t 1.69); κ / lr / M2b 消融均无改善或有害。这是"原文模糊项二选一", 属 iteration_principles 允许的合法修改, 但选择依据含样本外消融, 须在 SPEC 明示。
- **拟合行为风险**: 低 (消融只在 [假设]/[待消融] 项上进行, 主线参数未动; 但 r2 若采纳 M1b, r1 主线结果必须并列保留, 不得删改)。

## §8 下一步路由

| 路由 | 触发条件 | 本次判定 |
|---|---|---|
| `standard` | 锚点 within ≥ 80% | ❌ 不满足 (4/13) — r1 主线不入库 |
| `construct` (r2) | §3.6 [高] 建议 | **推荐**: SPEC 0.2.0 把 M1 选定 (b) rank-normal (其余冻结), 重训 (本地 ~2 min) + backtest + align full; 通过后再决定 standard |
| `experience` | 命中可复用陷阱 | 随 r2 结论一并沉淀 (平台三处美股缺陷 / 权重退化机制 / 标签读法) |
| 数据支线 | 会计特征 (r3) | 用户裁定的 r2 计划 ("先 Market, r2 再加会计") 建议顺延为 r3, 因 M1b 是零数据成本的对齐修正 |
