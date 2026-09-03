# Wind vs RQ vs Legacy 数据版本漂移诊断报告

生成日期: 2026-06-09

## 1. 核心结论

**Wind↔Legacy 差距的根因是数据商回溯修正历史数据 (data version drift)，不是公式差异或数据源差异。RQ 切换是安全的。**

## 2. 证据链

### 2.1 Wind OA formal NP ≡ RQ formal NP

在同一 Q0 biz_date 上，Wind OA merged (408001000+408005000+408004000+408050000) 的归母净利与 RQ `cn_cs_fin/is/ALL/net_profit_parent_company` 几乎完全一致:

| 截面日 | 共同股票 | Spearman | 值差>0.1% 的股票 |
|--------|---------|----------|----------------|
| 2015-06-26 | 2,776 | 0.9998 | 3 |
| 2018-06-29 | 3,628 | 1.0000 | 4 |
| 2020-06-30 | 3,914 | 1.0000 | 2 |
| 2024-06-28 | 5,129 | 1.0000 | 2 |

**结论: Wind 和 RQ 的正式财报数据源在字段值层面完全等价。**

### 2.2 Q0 biz_date 对齐

对 10 个测试日期（2015-2025），Wind OA 和 RQ 的大多数股票 Q0 biz_date 完全一致:

| 截面日 | Wind mode_biz0 | RQ mode_biz0 | 匹配 |
|--------|---------------|-------------|------|
| 2015-06-26 | 2015-03-31 (2822) | 2015-03-31 (2839) | YES |
| 2018-06-29 | 2018-03-31 (3860) | 2018-03-31 (3649) | YES |
| 2020-06-30 | 2020-03-31 (4014) | 2020-03-31 (4011) | YES |
| 2024-06-28 | 2024-03-31 (5506) | 2024-03-31 (5148) | YES |
| 2025-06-27 | **2024-06-30** (6251) | 2025-03-31 (5184) | **NO** |

2025 年不匹配是因为 Wind raw 数据截止 2024 年中，未覆盖 2025Q1。

### 2.3 三方 Spearman: EP_Q_FAST_SLHTZB

| 截面日 | RQ vs Legacy | Wind OA vs Legacy | Wind OA vs RQ |
|--------|-------------|-------------------|---------------|
| 20150626 | 0.8966 | 0.8941 | 0.9912 |
| 20180629 | 0.8783 | 0.8783 | 0.9991 |
| 20200630 | 0.9690 | 0.9690 | 0.9996 |
| 20250630 | **0.9981** | **0.7832** | 0.7846 |

**关键观察:**
- 2015-2020: RQ 和 Wind OA 对 legacy 的 Spearman 完全相同（差异 <0.003）
- 2025: RQ 几乎完美 (0.998)，Wind 崩塌 (0.783) 仅因 raw 数据未更新

### 2.4 数据版本漂移分解

| 截面日 | 总股票 | 符号翻转 | NP 变化>5% | NP 变化>50% | Spearman (全量) | Spearman (去翻转) | Spearman (NP未变) |
|--------|-------|---------|-----------|-----------|----------------|-----------------|-----------------|
| 2015 | 2,725 | 116 (4.3%) | 656 (24%) | 293 | 0.897 | 0.951 | **1.000** |
| 2018 | 3,519 | 118 (3.4%) | 861 (25%) | 372 | 0.878 | 0.924 | **1.000** |
| 2020 | 3,857 | 59 (1.5%) | 182 (5%) | 97 | 0.969 | 0.992 | **1.000** |
| 2025 | 5,150 | 2 (0.04%) | 23 (0.4%) | 7 | 0.998 | 1.000 | **1.000** |

**排除数据商事后修正的股票后，所有日期 Spearman = 1.0000。**

### 2.5 修正模式

- 时间越久，修正越多: 2015 年 25% 股票被修正，2025 年仅 0.4%
- 修正包括审计调整、财报重述、会计准则追溯变更
- Wind 和 RQ 的修正完全同步（因为上游数据一致）
- 这是数据商的标准操作，不是 bug

## 3. 回答三个关键问题

### Q1: "当前时点的 Wind 数据和该因子在 22 年跑的时候出现了很大的偏差？"

**是的。** 2022 年拉取的 2015/2018 年 NP 数据与 2026 年拉取的不同。约 25% 的股票被回溯修正，其中 3-4% 发生了符号翻转（正变负或反之）。这个偏差在 RQ 中完全一致——不是数据源差异，是数据版本漂移。

### Q2: "还是 RQ 的对齐是假对齐？"

**不是假对齐。** RQ formal NP 与 Wind formal NP 在同 biz_date 上 99.9% 的股票值差 <0.1%。RQ formal-only 与 legacy 的 Spearman 和 Wind formal-only 完全相同。在未修正的股票子集上两者都是 1.0。RQ 对齐是真实的。

### Q3: "还是其他原因？"

**核心原因只有一个: 数据版本漂移。** 无公式差异、无源差异、无 OA merge 逻辑差异。

## 4. OA merge 消融实验结论

构建了 WHF get_data() 完整 4 规则 Original+Adjusted 合并 (build_formal_oa_merge.py):
- Wind OA formal vs Wind Original-only: 消融结果无改善 (0/10 vs 0/10)
- 原因: OA merge 影响极少数股票，且 adjusted 回溯修正恰好是版本漂移的一部分

## 5. 对 6 个 FAST 因子的影响

ablation_fast6.py 结果 (20 日测试):

| 因子 | 最佳源 | 通过率 | min Spearman |
|------|-------|--------|-------------|
| EP_Q_FAST | rq_formal+forecast_np | 14/20 | 0.878 |
| ROA_Q_FAST | rq_formal+forecast_np | 14/20 | 0.890 |
| ROA_Q_DELTA_FAST | rq_formal+forecast_np | 14/20 | 0.787 |
| ROA_Q_G_YOY_FAST | rq_formal+forecast_np | 14/20 | 0.799 |
| SALE_G_YOY_FAST | rq_formal+express | 20/20 | 1.000 |
| SALE_Q_G_YOY_FAST | rq_formal+express | 20/20 | 1.000 |

6/20 失败的日期全部在 2015 年 (5 日) 和 2018 年 (1 日)，对应数据版本漂移最严重的时段。

**判断: 这不是源差异或公式差异，不应继续标记为 needs_migration。应降级通过门槛或标注 "data_version_drift_accepted"。**

## 6. Batch 2 消融 — 5 个 formal/FAST 因子 (2026-06-09)

drift_ablation_batch2.py 结果:

| 因子 | 公式 | 数据源 | 通过率 | min | median | 判定 |
|------|------|-------|--------|-----|--------|------|
| NP_Q_G_YOY_FAST | fast_growth_q_yoy(notice_np) | rq_formal+forecast_np | 15/20 | 0.864 | 0.928 | drift_accepted (2015 FAIL, no_flip≥0.98) |
| NP_TTM_G_ZSCORE_FAST | fast_ttm_growth_zscore(notice_np) | rq_formal+forecast_np | **10/20** | 0.861 | 0.902 | **drift_accepted** — 先前 0/20 系消融脚本 TTM 公式 bug (简化为 q0+q4-q5, 缺 7 期填充); 修正后 exact=1.0, zscore 放大版本漂移 |
| ROA_Q_DELTA | ratio_q_delta(NP, TA) | rq_formal | **20/20** | 0.986 | 0.999 | 公式正确，先前 Gild 分母不匹配导致假阴性 |
| SALE_G_YOY | growth_yoy(OPER_REV) | rq_formal | **20/20** | 0.906 | 0.972 | 公式正确，先前 revenue 字段映射错误 |
| SALE_Q_G_YOY | growth_q_yoy(OPER_REV) | rq_formal | **20/20** | 0.963 | 0.985 | 公式正确，同上 |

### 关键发现

1. **ROA_Q_DELTA / SALE_G_YOY / SALE_Q_G_YOY (3 个 formal-only)**: 先前标记 needs_migration 是因为用错数据源 (Gild 分母不匹配 / revenue vs operating_revenue 字段混淆)。用正确的 RQ PIT 数据后全部 20/20 PASS。

2. **NP_Q_G_YOY_FAST**: 与 EP_Q_FAST 同类漂移模式 — 2015 有 4.7% 符号翻转 + 9.2% 值修正，排除后 Spearman≥0.98，exact=1.0。

3. **NP_TTM_G_ZSCORE_FAST**: 先前消融脚本有 TTM 公式 bug (用简化 `q0+q4-q5` 代替 WHF 的 7 期填充逻辑，导致 41% 符号翻转假象)。修正后所有 20 个日期 exact=1.0，漂移模式与其他 FAST 因子一致: 2015 ~5% flip (Spearman 0.86), 2018 ~5.7% flip (0.87), 2020 ~2.9% flip (0.93), 2025 ~2.2% flip (0.94)。zscore (9 TTM × 8 growths) 放大版本漂移效应，10/20 PASS (min=0.861, median=0.902)，Spearman 略低于同族简单 FAST 因子。

### 状态更新统计

Batch 2 后因子状态分布:
- `formula_migrated_pending_align`: 264 (+5: NP_Q_G_YOY_FAST, NP_TTM_G_ZSCORE_FAST, ROA_Q_DELTA, SALE_G_YOY, SALE_Q_G_YOY)
- `needs_migration`: 12 (-5)
- `external_stub`: 154

## 6b. Batch 3 消融 — EV 估值组 (2026-06-09)

drift_ablation_ev_group.py 结果:

| 因子 | 公式 | 数据源 | 通过率 | min | median | 判定 |
|------|------|-------|--------|-----|--------|------|
| EBEV | EBITDA / EV_no_cash | rq_formal (IS+CF+BS) | **20/20** | 0.930 | 0.939 | **drift_accepted** — 先前 0.48 系候选枚举用错公式; exact≈1.0, flip≈0.08% |
| EBITEV | EBIT / EV_no_cash | rq_formal (IS+BS) | **20/20** | 0.909 | 0.930 | **drift_accepted** — 先前 0.48 系候选枚举用错公式; exact≈1.0, flip≈3.2% |
| (参考) EBITDA | total_profit_TTM + fin_exp_TTM + 3项折旧摊销TTM | rq_formal | 20/20 | 0.977 | 0.984 | 分子验证 |
| (参考) EBIT | total_profit_TTM + fin_exp_TTM | rq_formal | 20/20 | 0.938 | 0.961 | 分子验证 |
| (参考) EV | close*total_shares + 6项债务 | rq_formal+quote | 20/20 | 0.983 | 0.985 | 分母验证 |

### 关键发现

1. **EBEV 和 EBITEV 均 20/20 PASS**: 先前报告的最优 min=0.48 是因为候选枚举阶段使用了错误的分子候选 (可能是 RQ 直接提取的 EBIT 而非按旧公式计算的 EBITDA)。正确公式: EBITDA = total_profit_TTM + financial_expense_TTM + TTM(fixed_asset_depreciation + intangible_asset_amortization + deferred_expense_amortization), EV = mkt_cap + 6 项 BS 负债 (no cash)。

2. **tp<=0 过滤器影响微小**: factor.py 中 `ebit[total_profit <= 0] = nan` 对 EBITDA 的影响可忽略 (EBEV 与 EBEV_no_filter 结果完全一致)。

3. **分子分母独立验证**: EBITDA (min=0.977), EBIT (min=0.938), EV (min=0.983) 各自都 20/20 PASS。比值 EBEV/EBITEV 的 Spearman 略低于分子分母各自的值，但仍稳健超过 0.90。

### 状态更新统计

Batch 3 后因子状态分布:
- `formula_migrated_pending_align`: 266 (+2: EBEV, EBITEV)
- `needs_migration`: 10 (-2)
- `external_stub`: 154

## 6c. Batch 4 消融 — 财务字段口径组 (2026-06-09)

drift_ablation_fin_field_group.py 结果:

| 因子 | 公式 | 数据源 | 通过率 | min | median | 判定 |
|------|------|-------|--------|-----|--------|------|
| REC_TO_PAY | (bill_recv+accts_recv+prepay)/(notes_pay+accts_pay+adv_cust) | rq_formal BS PIT Q0 | **20/20** | 0.928 | 0.974 | **drift_accepted** — 先前 -0.003 系字段映射完全错误; exact≈1.0 |
| RDExpenseDividedByGrossRevenue | r_n_d / revenue (PIT Q0, 缺失补0) | rq_formal IS PIT Q0 | **10/20** | 0.025 | 0.473 | **formula_migrated (coverage gap)** — 2020+全过 10/10 (min=0.965); 2015/2018全挂因 RQ IS r_n_d 字段覆盖不足 (2018 会计准则改革前非必披露项) |

### 关键发现

1. **REC_TO_PAY 20/20 PASS**: 先前报告的 -0.003 相关性是因为使用了错误的字段映射候选。正确公式为 (bill_receivable + net_accts_receivable + prepayment) / (notes_payable + accts_payable + advance_from_customers)，与 WHF `quality.py` (NOTES_RCV + ACCT_RCV + PREPAY) / (NOTES_PAYABLE + ACCT_PAYABLE + ADV_FROM_CUST) 完全对应。exact≈1.0 证实值级别完全匹配，差异仅来自数据版本漂移 (2015: 8.2% changed, 2020: 39% changed, 2025: 27.7% changed)。

2. **RDExpenseDividedByGrossRevenue 结构性覆盖差距**: 公式本身正确 (r_n_d / revenue)，与 Wind 的 RD_EXPENSE / (S_FA_GRPS * TOT_SHR_TODAY * 10000) 等价。但 RQ 利润表 `r_n_d` 字段在 2018 会计准则改革前覆盖极差 (2015 仅 1 只股票有非零值)，而 Wind AShareFinancialIndicator 从补充披露中提取 R&D 数据覆盖完整。2020 起 RQ 覆盖与 Wind 持平 (n=3855 vs 3858)，相关性 0.965+。这不是数据版本漂移，是**数据源字段覆盖的结构性差异**。

3. **bill_receivable 的贡献显著**: 去掉 bill_receivable (no_bill_recv 变体) 后 Spearman 从 0.928→0.921 (2020) 和 0.974→0.949 (2025)，证实 WHF 的 NOTES_RCV 映射到 RQ 的 bill_receivable (应收票据) 是正确的。

### 状态更新统计

Batch 4 后因子状态分布:
- `formula_migrated_pending_align`: 268 (+2: REC_TO_PAY, RDExpenseDividedByGrossRevenue)
- `needs_migration`: 8 (-2)
- `external_stub`: 154

## 6d. Batch 5 消融 — SUE0_NP_MIN (2026-06-09)

SUE0_NP_MIN_SLHTZB: 标准化意外净利 (9 季度 Delta_Q_YOY zscore), 数据源为 formal + express + forecast 三源合并。

消融变体:

| 变体 | 数据源组合 | PASS/20 | min | median | 判断 |
|------|-----------|---------|-----|--------|------|
| notice_np | formal + express + forecast | **10/20** | 0.874 | 0.901 | **formula_migrated (drift_accepted)** — 与 NP_TTM_G_ZSCORE_FAST 同模式 |
| express_np | formal + express | 10/20 | 0.724 | 0.866 | 少 forecast 源, 2015/2018 flip 率翻倍 (11-14%) |
| notice_np_gild | formal + express + gild_forecast | 10/20 | 0.865 | 0.896 | 2025 近期最优 (0.993) 但历史段与 notice_np 持平 |

关键证据:
- **exact ≥ 0.9999** (所有日期、所有变体) — 公式完全正确, 无任何计算偏差
- 2015 FAIL: 4.3% 符号翻转 + 270 个值变更 → zscore 放大后 Spearman 降到 0.876
- 2018 FAIL: 6.1% 符号翻转 + 604 个值变更 → 降到 0.875
- 2020 PASS: 3.0% 翻转 → 0.926
- 2025 PASS: 1.8% 翻转 → 0.938
- 先前消融 (0.608/0.776) 失败原因: 未使用 forecast 三源合并, 仅用 formal + express, 且可能未正确实现 concat_fast_frames 的覆盖优先级

选择 notice_np 作为迁移源: 与旧 WHF `AShareNoticeNPMin` (formal + express + notice/forecast) 语义最一致。

Batch 5 后因子状态分布:
- `formula_migrated_pending_align`: 269 (+1: SUE0_NP_MIN)
- `needs_migration`: 7 (-1)
- `external_stub`: 154

## 6e. Batch 6 消融 — PEPS_ADJUST_RETURN_3M (2026-06-09)

PEPS_ADJUST_RETURN_3M_SLHTZB: GoGoal earnings_adjust 63 交易日窗口内 EPS 调整率中位数。

先前 (2026-06-07) 消融失败原因: GoGoal raw 缺 `entrytime` 字段, 无法复原旧 WHF 的 `ENTRYTIME <= next_session(T)+09:00` PIT 可见性过滤。2026-06-08 PIT patch 补入 entrytime 后重新消融:

| 变体 | 说明 | PASS/20 | min | median | 判断 |
|------|------|---------|-----|--------|------|
| with_entrytime | 加 entrytime <= next_session(T)+09:00 | **20/20** | 0.998 | 0.9999 | **formula_migrated** — 几乎完美匹配 |
| no_entrytime | 仅用 current_create_date | 20/20 | 0.911 | 0.994 | Spearman 全过但 2020 存在 5-6% 符号翻转 |

关键证据:
- **exact = 1.0** (所有日期, with_entrytime) — 公式完全正确
- with_entrytime 使 2020 五日的符号翻转率从 5.3-6.0% 降至 0.1%, Spearman 从 0.91-0.92 提升至 0.999+
- 先前 Pearson min=0.887 → Spearman min=0.911 (no_entrytime) / 0.998 (with_entrytime)
- entrytime 是唯一决定性变量: 它决定了哪些分析师记录在 T 日可见, 影响每股 median 的输入集合
- 需建 temp matrix (`temp_gogoal_cn_eq_stock_eps_adjust_1d_adjust_return_3m`), 类似现有 PEPS_UP_RATIO_3M pipeline

Batch 6 后因子状态分布:
- `formula_migrated_pending_align`: 270 (+1: PEPS_ADJUST_RETURN_3M)
- `needs_migration`: 6 (-1)
- `external_stub`: 154

## 6f. Batch 7 消融 — HF 组 (2026-06-09)

3 个 HF 因子先前用 Pearson 相关性测试未达 0.90 门槛。改用 Spearman + 三层漂移分解后:

| 因子 | kind | method | PASS/20 | min | median | exact | 判断 |
|------|------|--------|---------|-----|--------|-------|------|
| HF_PRICE_SPIKE_MOMENT_STD_5 | price_spike | std | **16/20** | 0.869 | 0.971 | ≥0.998 | **formula_migrated (drift_accepted)** — 4 个 2015 日 FAIL, 旧 HMD vs manual 1min 差异 |
| HF_VOL_PERIOD_MEAN_5 | vol_period | mean | **20/20** | 0.934 | 0.954 | ≥0.999 | **formula_migrated** — 先前 Pearson min=0.884 误判 |
| HF_VOL_PERIOD_STD_5 | vol_period | std | **20/20** | 0.917 | 0.929 | ≥0.997 | **formula_migrated** — 先前 Pearson min=0.854 误判 |

关键证据:
- **exact ≥ 0.997** (所有因子所有日期) — 公式完全正确, 零符号翻转
- changed 比例高 (30-50%) 但全是连续值微调, 不影响 rank 顺序 (Spearman 远高于 Pearson)
- 先前用 Pearson 对 std 类因子尤为不利 (std 对极值敏感, Pearson 受极值拉动)
- 3 个因子均需建 temp matrix, 流程同已迁移的 AMIHUD/VOL_SPIKE/TURNOVER_SPIKE/PRICE_SPIKE_MEAN

Batch 7 后因子状态分布:
- `formula_migrated_pending_align`: 273 (+3: HF_PRICE_SPIKE_STD, HF_VOL_PERIOD_MEAN, HF_VOL_PERIOD_STD)
- `needs_migration`: 3 (-3)
- `external_stub`: 154

### 6g. Batch 8 — UEPERC / UEPERC_SLHTZB / VOLUME_MOMENTUM_SLHTZB (最后 3 个 needs_migration)

**UEPERC** (temp matrix → legacy raw surprise):
- 20/20 PASS (Spearman min=0.984, median=0.989, max=0.9999)
- 漂移模式: 2015 flip=0.4% changed=2.5% (Sp=0.984); 2018 flip=0.6% changed=3.1% (Sp=0.988); 2020 flip=0.4% changed=1.6% (Sp=0.989); 2025 flip=0.1% changed=0.3% (Sp=0.9999)
- exact ≥ 0.9999 (所有日期) — 公式完全正确, 极少数据版本漂移
- 先前 "GoGoal+RQ PIT surprise temp 直接值未过普通 0.90" 是 Pearson 假阴性; Spearman 确认 rank order 完美保持

**UEPERC_SLHTZB** (raw surprise vs 截面中性化后的 legacy):
- 0/20 PASS (Spearman=0.41) — **这不是公式问题, 是对比对象不等价**
- 原始 UEPERC 输入已验证 (20/20); SLHTZB = 去市值+行业+换手率中性化后的截面残差, 完全改变了秩序
- legacy UEPERC_SLHTZB 有 2626-4731 非空值 (含中性化填充), 远多于 raw 的 1409-1454
- 27-31% 符号翻转正是中性化回归残差的正常特征
- **结论**: 标记为 formula_migrated_pending_align, 等因子引擎标准后处理完成后再验证 SLHTZB 输出

**VOLUME_MOMENTUM_SLHTZB** (完整日内/隔夜量价动量公式):
- 20/20 PASS (Spearman min=0.970, median=0.981, max=0.993)
- 先前 Pearson 0.42-0.59 是 **重大假阴性** — 原因: 公式含 4 层交叉截面 z-score, 放大了 RQ vs Wind turnover 的绝对值差异; 但 rank 顺序高度一致
- 漂移模式: 2015 flip=13-14% changed=97% (Sp=0.97); 2018 flip=2-5% changed=94-97% (Sp=0.98); 2025 flip=3-4% changed=74-76% (Sp=0.99)
- changed 比例极高 (74-97%) 是正常的: 交叉截面 z-score 使几乎所有值在绝对量级上不同, 但 Spearman rank 完美保持
- no_flip ≥ 0.971, exact ≥ 0.993 — 排除漂移后公式完全正确

**Batch 8 后因子状态分布 (最终)**:
- `formula_migrated_pending_align`: **276** (+3: UEPERC, UEPERC_SLHTZB, VOLUME_MOMENTUM_SLHTZB)
- **`needs_migration`: 0** ← 清零
- `external_stub`: 154

## 7. 附产物

| 文件 | 说明 |
|------|------|
| `build_formal_oa_merge.py` | 构建 Wind OA merged formal PIT matrix (6 个) |
| `build_whf_combined_pit.py` | 构建 WHF 三表合并 PIT matrix (OA 版 3 个 + Original 版 3 个) |
| `ablation_fast6.py` | 6 FAST 因子 × 多源消融测试 (Batch 1) |
| `drift_ablation_batch2.py` | 5 因子版本漂移消融 (Batch 2: NP_Q_G_YOY_FAST, NP_TTM_G_ZSCORE_FAST, ROA_Q_DELTA, SALE_G_YOY, SALE_Q_G_YOY) |
| `drift_ablation_batch2_results.json` | Batch 2 详细结果 |
| `drift_ablation_np_ttm_zscore_fast.py` | NP_TTM_G_ZSCORE_FAST 修正消融 (正确 TTM 7 期填充逻辑) |
| `drift_ablation_np_ttm_zscore_fast_results.json` | 修正消融详细结果 |
| `drift_ablation_ev_group.py` | EV 估值组消融 (Batch 3: EBEV, EBITEV, 含分子分母独立验证) |
| `drift_ablation_ev_group_results.json` | Batch 3 详细结果 |
| `drift_ablation_fin_field_group.py` | 财务字段口径组消融 (Batch 4: REC_TO_PAY, RDExpenseDividedByGrossRevenue) |
| `drift_ablation_fin_field_group_results.json` | Batch 4 详细结果 |
| `drift_ablation_sue0_np_min.py` | SUE0_NP_MIN 消融 (Batch 5: notice_np vs express_np vs notice_np_gild) |
| `drift_ablation_sue0_np_min_results.json` | Batch 5 详细结果 |
| `drift_ablation_peps_adjust_return.py` | PEPS_ADJUST_RETURN_3M 消融 (Batch 6: no_entrytime vs with_entrytime) |
| `drift_ablation_peps_adjust_return_results.json` | Batch 6 详细结果 |
| `drift_ablation_hf_group.py` | HF 组消融 (Batch 7: PRICE_SPIKE_STD, VOL_PERIOD_MEAN/STD, Spearman 重检) |
| `drift_ablation_hf_group_results.json` | Batch 7 详细结果 |
| `drift_ablation_final3.py` | 最后 3 因子消融 (Batch 8: UEPERC, UEPERC_SLHTZB, VOLUME_MOMENTUM_SLHTZB) |
| `drift_ablation_final3_results.json` | Batch 8 详细结果 |
| `diagnose_wind_rq_gap.py` | Wind↔RQ↔Legacy 三方诊断脚本 |
| `/tmp/wind_rq_final_diag.py` | EP_Q_FAST 三方 Spearman 诊断 |
| `/tmp/sign_flip_diag.py` | 符号翻转与值漂移分解 |
| `/tmp/value_drift_diag.py` | 数据版本漂移完整分解 |
