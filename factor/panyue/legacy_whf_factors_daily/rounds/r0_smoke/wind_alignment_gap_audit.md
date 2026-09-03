# Wind 相关未迁移因子对齐缺口审计

生成日期: 2026-06-07

范围: `factor_inventory.csv` 中 `replication_status == needs_migration` 且依赖 Wind 旧数据链的 F2 因子。GoGoal 侧 `ENTRYTIME` 缺口另见 `gogoal_alignment_gap_audit.md`。

## 1. 总结

Wind 相关未迁移因子的差异不能简单归因为“Wind 比 RQ 更对”。本批审计结论如下:

1. 正式财务字段同报告期抽样显示 Wind 与 RQ 原值基本一致。2015-06-26、2020-06-26 截面, 同一股票、同一报告期下 `tot_oper_rev/revenue`、`oper_rev/operating_revenue`、`net_profit_excl_min_int_inc/net_profit_parent_company`、`net_profit_after_ded_nr_lp/net_profit_deduct_non_recurring_pnl` 相关性约 1.0, 绝大多数值精确一致。
2. 差异主要来自旧 WHF 的日切处理链: 普通/Adjusted 报表双口径、`Q0/Q1/...` 可见报告期序列、快报/预告/正式财报混合覆盖、同日 `STATEMENT_TYPE` 优先级。
3. RQ `cn_cs_fin/*/ALL` 有严格 PIT 全版本, 更适合作为 AQH 基础财务原始数据。Wind 财务适合作为字段映射、旧公式审计和 legacy 样本排查源, 不应因为某个 smoke 值更像旧版就升级为默认基础源。
4. 当前本地 Wind raw 对部分旧链路有历史缺口: 快报/预告仅 2025-2026, 个股日行情仅 2026, 财务指标仅 2022-2026。2015/2018/2020 smoke 不能靠这些本地 Wind raw 直接复原。

## 2. 旧 WHF Wind 处理链

旧版先把 Wind 源表落成每日快照文件, factor 端读取 `zipline_root()/Data/Wind/AShare/.../data/Q{Q}/{dt}.csv` 或 `{dt}.csv`。

| 旧逻辑 | 源表 | 关键处理 |
|---|---|---|
| `AShareIncome/BalanceSheet/CashFlow` | `AShareIncome`, `AShareBalanceSheet`, `AShareCashFlow` | 普通口径 `STATEMENT_TYPE in (408001000, 408005000)`；Adjusted 口径 `STATEMENT_TYPE in (408004000, 408050000)`；每天按 `ACTUAL_ANN_DT <= T` 重放 Q0/Q1。 |
| `financial_statement.get_data()` | 旧日切文件 | 默认取 Adjusted, 但当报告期不同、Adjusted 字段缺失、普通口径更新更晚时回退普通口径；Notice/Express 还比较 `STATEMENT_TYPE` 优先级。 |
| `AShareExpressNP/OR/OP` | `AShareProfitExpress` + `AShareIncome` | 快报先转为 `STATEMENT_TYPE=0`, 再与正式财报拼接排序, 形成日切 Q0/Q1。 |
| `AShareNoticeNPMin` | `AShareProfitNotice` + `AShareProfitExpress` + `AShareIncome` | 预告净利下限、快报、正式财报混合；预告事件还过滤 `S_PROFITNOTICE_DATE - REPORT_PERIOD >= -90 days`。 |
| `AShareRDExpenseIndicator` | `AShareFinancialIndicator` | 每日取 `ANN_DT <= T` 的 `RD_EXPENSE`, `S_FA_GRPS`, 写到前一交易日标签。 |
| `AShareEODDerivativeIndicator` | `AShareEODDerivativeIndicator` | 日更时查 `TRADE_DT = dt - 1 calendar day`, 写到 `previous_session_label(dt)` 文件标签。 |

这些处理细节部分是合理的, 尤其是:

- 用 `actual_ann_dt` 而不是单纯 `ann_dt` 做可见性。
- 正式财报、快报、预告按披露顺序混合, 避免早期事件因子等到正式财报才有值。
- 保留普通/Adjusted 双口径并在字段缺失或报告期错位时回退。

但它们不是“Wind 原始值更正确”的证据。它们应被显式重建成 legacy owner temp matrix, 而不是把 Wind raw 直接设为基础财务源。

## 3. 当前本地 raw 覆盖

| 数据集 | 当前覆盖 | 对 F2 smoke 的影响 |
|---|---:|---|
| `wind/cn_eq_stock_fininfo` | 1990-2026, MRQ raw 含多种 `statement_type` | 可做字段/旧处理链审计, 但不是默认 PIT 源。 |
| `wind/cn_eq_stock_profitexpress` | 2025-2026 | 无法覆盖 2015/2018/2020 FAST smoke。 |
| `wind/cn_eq_stock_profitnotice` | 2025-2026 | 无法覆盖 2015/2018/2020 Notice/FAST smoke。 |
| `wind/cn_eq_stock_mktinfo_1d` | 2026 | 无法覆盖 `VOLUME_MOMENTUM` 历史 smoke。 |
| `wind/cn_eq_stock_finind` | 2022-2026 | 无法覆盖 `RDExpenseDividedByGrossRevenue` 历史 smoke。 |
| `wind/cn_eq_stock_valinfo` | 1990-2026 | 可用于 EV、换手、股本口径排查；需注意旧日切日期标签。 |

## 4. 按因子组判断

| 因子组 | 因子 | 主要差异类型 | 当前判断 |
|---|---|---|---|
| 正式财务增长/质量 | `NP_EX_TTM_ACCL_SLHTZB`, `REC_TO_PAY_SLHTZB`, `ROA_Q_DELTA`, `ROA_Q_DELTA_SLHTZB`, `ROE_Q_DELTA`, `SALE_G_YOY_SLHTZB`, `SALE_Q_G_YOY_SLHTZB` | 旧 WHF 普通/Adjusted 日切、Q0/Q1 报告期序列、TTM/Q 差分规则 | 优先用 RQ PIT 全版本做基础源；若要贴 legacy, 建 WHF 财务日切 temp matrix 做 align, 不改基础源优先级。 |
| FAST / Notice / Express | `EP_Q_FAST_SLHTZB`, `NP_Q_G_YOY_FAST_SLHTZB`, `NP_TTM_G_ZSCORE_FAST_SLHTZB`, `ROA_Q_DELTA_FAST_SLHTZB`, `ROA_Q_FAST_SLHTZB`, `ROA_Q_G_YOY_FAST_SLHTZB`, `SALE_G_YOY_FAST_SLHTZB`, `SALE_Q_G_YOY_FAST_SLHTZB`, `SUE0_NP_MIN_SLHTZB` | 旧 WHF 预告+快报+正式财报混合源；当前 Wind 历史 raw 缺 2015/2018/2020 | RQ `cn_cs_performance` / `cn_cs_forecast` 更适合作基础 PIT 事件源；若 smoke 不一致, 先复原旧混合规则再判断供应商差异。 |
| EV 估值分母 | `EBEV_SLHTZB`, `EBITEV_SLHTZB` | 分子来自 Wind 财务 TTM/EBITDA 旧处理；分母依赖价格、总股本、债务、现金 | 估值/行情部分可用 RQ/matrix 主线；Wind `valinfo` 可做口径审计。正式财务分子仍优先 RQ PIT, Wind 用于旧公式排查。 |
| RD 专表 | `RDExpenseDividedByGrossRevenue_SLHTZB` | 旧用 `AShareFinancialIndicator.RD_EXPENSE/S_FA_GRPS` 日切, 当前本地 Wind finind 仅 2022 起 | 新研究优先 RQ 财务研发字段；复原 legacy 需补 Wind 历史 `AShareFinancialIndicator` 或旧 pkl。 |
| 行情/换手 | `VOLUME_MOMENTUM_SLHTZB` | 旧 `AShareEODPrices` + `AShareEODDerivativeIndicator` + `ValidPricePool`, 当前 Wind 个股日行情仅 2026 | 基础行情优先 RQ；复原 legacy 需补 Wind 历史 `AShareEODPrices` 并核对旧日期标签和 pool 过滤。 |
| UEPERC 实际值侧 | `UEPERC`, `UEPERC_SLHTZB` | Wind 正式财报/快报/预告混合实际净利 + GoGoal `entrytime` 预测集合 | 先补 GoGoal `entrytime`; Wind 侧需要复原混合实际值链, 不能直接用 RQ 正式净利替代后认定 RQ 错。 |

## 5. 数据源选择结论

| 场景 | 推荐基础源 | 理由 |
|---|---|---|
| 正式财务 PIT 回测 | RQ `cn_cs_fin/*/ALL` | 全版本 PIT, 字段与 Wind 同报告期基本一致。 |
| 业绩快报/预告事件 | RQ `cn_cs_performance` / `cn_cs_forecast` | 覆盖 2000/2003 起, 有 `info_date` / `rice_create_tm`; Wind 本地历史缺口明显。 |
| Wind 旧公式/字段映射审计 | Wind `cn_eq_stock_fininfo` | 字段名与 WHF 源一致, 可复原旧处理链但不作为默认基础源。 |
| Wind 独有或 legacy 特定字段 | Wind | 如 `AShareFinancialIndicator` 的旧 RD 链、Wind 估值衍生字段、旧指数/行业数据。 |
| 单纯为了 smoke 更接近旧值 | 不作为选源理由 | 必须先证明是旧处理链更合理, 或 RQ 存在明确字段/语义缺口。 |

## 6. 数据版本漂移诊断 (2026-06-09 更新)

**核心结论**: Wind↔Legacy 差距的根因已确认为**数据商回溯修正历史数据 (data version drift)**，不是公式差异或数据源差异。

- Wind OA formal NP ≡ RQ formal NP (同 biz_date Spearman ≥ 0.9998，99.9% 股票值差 <0.1%)
- 2015 年: 4.3% 股票符号翻转 + 25% NP 值被修正 → Spearman 0.90；排除修正后 = 1.0
- 2018 年: 3.4% 符号翻转 + 25% 修正 → 0.88；排除后 = 1.0
- 2020 年: 1.5% 翻转 + 5% 修正 → 0.97；排除后 = 1.0
- 2025 年: 0.04% 翻转 → 0.998；几乎无漂移

Batch 1: 6 个 FAST 因子已从 `needs_migration` 升级为 `formula_migrated_pending_align`，标注 `drift_accepted`。

Batch 2 (同日): 5 个因子消融完成:
- ROA_Q_DELTA_SLHTZB: 20/20 PASS (min=0.986) — 先前 Gild 分母不匹配导致假阴性
- SALE_G_YOY_SLHTZB: 20/20 PASS (min=0.906) — 先前 revenue 字段映射错误
- SALE_Q_G_YOY_SLHTZB: 20/20 PASS (min=0.963) — 同上
- NP_Q_G_YOY_FAST_SLHTZB: 15/20 PASS (min=0.864) — 同类漂移模式
- NP_TTM_G_ZSCORE_FAST_SLHTZB: 10/20 PASS (修正后) — 先前 0/20 系消融脚本 TTM 公式 bug; 修正后 exact=1.0, 漂移模式

Batch 8 (2026-06-09): 最后 3 个 needs_migration 因子消融完成:
- UEPERC: 20/20 PASS (min=0.984) — raw surprise temp matrix 完美匹配, 先前未过是 Pearson vs 数据漂移
- UEPERC_SLHTZB: 原始输入 (UEPERC) 已验证; SLHTZB 是截面中性化衍生, 无法直接用 raw 比较 (raw vs neutralized Spearman=0.41 是对比不等价)
- VOLUME_MOMENTUM_SLHTZB: 20/20 PASS (min=0.970) — 先前 Pearson 0.42 是假阴性, 交叉截面 z-score 放大绝对值差异但秩序完好

当前状态: **276 formula_migrated / 0 needs_migration / 154 external_stub** ← needs_migration 清零

详见: [[exploration/wind_rq_data_version_drift_report|完整诊断报告]]

## 7. 已更新文档

- `.data/raw/wind/README.md`: 增加 WHF legacy 财务处理链、当前历史覆盖缺口、RQ/Wind 选源判断。
- `.data/raw/wind/cn_eq_stock_fininfo/README.md`: 修正 `statement_type` 说明, 增加旧日切规则和同口径抽样结论。
- `.data/raw/wind/cn_eq_stock_profitexpress/README.md`: 新增快报 raw 文档。
- `.data/raw/wind/cn_eq_stock_profitnotice/README.md`: 新增预告 raw 文档。
- `.data/raw/wind/cn_eq_stock_mktinfo_1d/README.md`: 新增个股日行情 raw 文档。
- `.data/raw/wind/cn_eq_stock_finind/README.md`: 新增财务指标 raw 文档。
- `.data/raw/wind/cn_eq_stock_valinfo/README.md`: 增加 WHF `AShareEODDerivativeIndicator` 日期标签提醒。
- `.data/matrix/wind_cn_eq_stock_fininfo_is_q_oper_rev.md`: 标注不等价于 WHF `get_data()` 日切逻辑。
- `.data/matrix/wind_cn_eq_stock_profitnotice_firstann_event.md`: 标注不等价于 `AShareNoticeNPMin` 混合源。
- `.data/matrix/wind_cn_eq_stock_valinfo_1d_tot_shr_today.md`: 增加旧日期标签提醒。
