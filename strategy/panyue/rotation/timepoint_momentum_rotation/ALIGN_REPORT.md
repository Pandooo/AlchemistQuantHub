# ALIGN_REPORT — timepoint_momentum_rotation (spec-only)

> **审计模式**: 增强审计（8 个章节 quant-spec-auditor subagent + §DEP dependency-report-auditor subagent + 主进程综合复审）
> **审计日期**: 2026-07-07 | **SPEC 版本**: v0.1.0 (审计对象) → v0.2.0 (修正后)
> **主报告**: 东方证券《因子选股系列之九十二：基于时点动量的因子轮动》(2023-06-28, 26 页, doc_id `manual_20260331_9d9416`)
> **依赖链**: factor_momentum_tracking/SPEC.md (全部 [沿用系列值]/[对齐 R12] 标注的 transitive 来源)
> **预处理**: check_spec_params (31 参数结构化) / check_impl_details (6 维度基线) / check_fitting_behavior (0 findings, 无代码符合 spec-only 预期)

## 综合结论

**PASS (修正后放行 construct)** — 全部 📖 标注数值经逐页核对 **0 处数值转录错误**、锚点 A1-A4 全部精确、拟合行为审计 **0 违规**。审计产出 1 项实质数值修正（slippage_bps 与 R12 口径矛盾）、1 项 Major 引述完整性修正（D4）、6 项前视风险补充（F1-F6）与十余项标注/转录订正，已全部落入 SPEC v0.2.0。数值参数除 slippage 外零改动。

## §1 逐章审计发现汇总

| 章 | 审计对象 (SPEC 章节) | 对齐结果 | 关键发现 |
|---|---|---|---|
| §0 来源 | SPEC.1 | 14✅/4⚠️ (均 Minor) | 图8 实在 p8、图10 实在 p9 (页码各偏 1 页, 已订正); 建议补 p13 Group5 摘录 (已补) [§0 quant-spec-auditor] |
| §1 经济逻辑 | SPEC.2 | 4⚠️ (中/低, 均叙事层) | 顶部切换原文为"跑输延续"负向定义, SPEC 单一"领涨"框架遗漏对称性 (已补); "为何持续"为复现方推断未标注 (已标); p24 风险提示两处引用过度具体化 (已降格标 [引申]); p4 "1-3 个月"窗口未提及 (已补) [§1 quant-spec-auditor] |
| §2 参数词汇表 | SPEC.3 | **0 数值错误** (24 项全核) / 4 Minor citation | 250 交易日换算补 [假设-换算]、excess_benchmark 补 [类比推断]、momentum_long_n 补 p14、halflife 补 p13 (均已修) [§2 quant-spec-auditor] |
| §3 信号定义 | SPEC.4 | 22✅ / **1 Major** / 5 Minor | **D4 引述截断 p13 末句"加权方式同行业轮动"** — 原文自身存在 RANK vs 原始值张力, SPEC 选 (b) 大概率最自洽 (p16 负值归零需带符号原始值, RANK∈[0,1] 无负号) 但论证链未呈现 → 已补全句 + 论证 + [待消融] 闭环。次要: D3/D7 为类比 p9 (已标)、S1 状态机 [算法化补充] (已标)、S2 行业范围 [推断] (已标)、归一化 [假设-补充] (已标)。北向"次日收盘买入"特殊说明经核实因 B3 剔除而 moot [§3 quant-spec-auditor] |
| §4 回测预期 | SPEC.9 | 8✅/1 Minor | 锚点 A1-A4 全部精确 (26.17/40.33/71.62/1.52-1.18-1.19/48-24-20-30-48/26.54); 12.5/年 → 12.8/年 (已订正); 补 TOP50 maxdd -12.36% 量级参照 (已补) [§4 quant-spec-auditor] |
| §5 数据合约 | SPEC.5+6 | 0 Major / 2 Minor | 3 项 [缺] 缺口经实测**全部属实**且与 G1-G3 自洽; CPI reportperiod=11=同比语义核实准确; 2 处日期转录误差 (close 起点 1990-01-04、close_adj 终点 2026-06-12, 已订正); 000985.CSI 实际非空自 2004-12-31 (已注记); G2→G3-PPI 依赖顺序显式化 (已补) [§5 quant-spec-auditor] |
| §6 前视清单 | SPEC.10 | 8 项中 4 项欠具体 + **6 项遗漏 F1-F6** | **F1 状态机极值识别因果性** (find_peaks 类双侧确认算法 = 最高发前视陷阱) + **F3 复合窗口历史 M_f(s) 冻结语义** + F4 score 回填偏差入台账 (文档内部一致性) 为 construct 前必补; F2 宏观修正值 / F5 停牌测量 / F6 行业指数时效为次优先。全部 6 项 + universe PIT 截面日细化已补入 §10 (8→14 项) [§6 quant-spec-auditor] |
| §FIT 拟合行为 | 全文 | **0 违规** / 4 可疑 / 27 合法 | 无"原文有值却标假设"错标、无指标倒逼话术、无游离常量; 4 项可疑均为引用完整性: D3 跨章节类比、D4 截断 (与 §3 同源合并)、D5 [待消融] 未闭环 (已闭环: S2 频率 ±50% 触发)、top_i=30 佐证未披露原文主线 TOP50 且三档差距 ≤0.44pct 在噪声内 (已披露) [§FIT quant-spec-auditor] |
| §DEP 依赖链 | 全部 [假设]/[沿用]/[对齐] 标注 | 追溯 15 项: 支撑 13 (强 4/中 7/弱 2), 错标 1, **断言错误 1** | ① `stale_threshold_days=22` [假设]→[沿用系列值] (r15 确认记录→standalone `STALE_THRESHOLD_DAYS=22` 真实生产出处, 已升级); ② **`slippage_bps=0` 与 R12 实际 5.0 矛盾** — "与 R12 同口径"断言错误 [§DEP dependency-report-auditor] |

## §2 主进程综合复审 (Phase C)

- **C.1 跨章节一致性**: §4 引用参数在 §3 全有定义 (M_f_comp 为派生量); 事件驱动调仓 + 20 日持有 + 1d handle_bar + 日频数据四处周期兼容; §4 信号输入与 §5 合约对应 (S4 matrix 名残留旧名已订正); B8 区间替换已声明 — 无跨章节矛盾。[综合复审]
- **C.2 矛盾消解**: 9 个 subagent 无相互矛盾结论; §3 与 §FIT 独立命中同一 D4 截断问题, 结论一致, 合并为一条。
- **C.3 覆盖空白**: p19-20 指数增强、p21-23 风格轮动未纳入复现 — 与用户指令 (只复现因子轮动逻辑) 一致, 非遗漏; p13 Group5 定义此前未摘录 (已补 1.1)。
- **C.5 依赖链闭环 (亲验)**: §DEP 的 slippage 发现经主进程 grep factor_momentum_tracking SPEC L256/L302 亲自验证属实 (`slippage_bps: 5.0 [沿用系列值]` + run() 参数 5.0) → **修正 SPEC.6 为 5.0**, 使"与 R12 同口径"成为真命题。stale=22 的 r15 确认记录出处亦经此前读基线 SPEC 时直接见到, 属实。
- **C.6 拟合裁决**: §FIT 0 违规维持; top_i=30 判定维持 ⚠️→已按建议修订披露后闭环; 无 subagent 判定需要覆盖。

## §3 SPEC v0.2.0 修正清单 (全部已落地)

| # | 修正 | 级别 | 来源 |
|---|---|---|---|
| 1 | `slippage_bps` 0 → **5.0** [沿用系列值] | **实质数值** (可比性关键) | [§DEP] + [综合复审亲验] |
| 2 | D4 补全 p13 完整原句 + 排除 RANK 论证链 + [待消融] 闭环条件 | Major 引述完整性 | [§3][§FIT] (both) |
| 3 | §10 前视清单 8→14 项 (F1-F6 + universe 截面日细化 + 各项验证方式) | 高 (construct 门槛) | [§6] |
| 4 | stale=22 标注升级 [沿用系列值]; 250 交易日 [假设-换算]; D3/D7 [类比 p9]; S1 [算法化补充]; S2 [推断]; 归一化 [假设-补充] | 标注体系 | [§DEP][§2][§3] |
| 5 | top_i=30 披露原文主线 TOP50 + 噪声范围声明; D5 闭环 (S2 频率 ±50%) | 反拟合表述 | [§FIT] |
| 6 | §2 动量双向对称性 + [复现方推断] 标注 + p24 [引申] 降格 + 1-3 个月脚注 | 叙事忠诚度 | [§1] |
| 7 | 图8/p8、图10/p9、12.8/年、close 1990-01-04 (000985.CSI 自 2004-12-31)、close_adj 2026-06-12、maxdd 参照锚点、§1.1 补 p13 摘录、G 表状态落账 | 转录订正 | [§0][§4][§5] |

## §4 数据缺口落账 (审计并行完成)

| 缺口 | 状态 |
|---|---|
| G1 中证全指 high matrix | ✅ 已建 `wind_cn_eq_index_mktinfo_1d_s_dq_high` (matrix/wind/cn_eq_index_mktinfo_1d.py, 经 MatrixAdapter 验证 000985.CSI 在列) |
| G3-CPI matrix | ✅ 已建 `gild_cn_macro_price_cpi_yoy` (matrix/gild/cn_macro_price.py, 双 index ann=infopubldate, 135 月度点 2015-03~2026-05, 经 MatrixAdapter 验证) |
| G2 PPI raw | ⏳ 导出 SQL 已修 (gild_export.py `_sql_ppi` 已改用 InfoSource, 历史 ORA-00904 已解); **待用户在授权网络人工搬运** `ppi.parquet` → 之后建 `gild_cn_macro_price_ppi_yoy` (G3-PPI) |

## §5 残留 WARN 声明 (不阻塞)

- validate_spec: `stale_threshold_days` 行无 📖/[假设] 字样 (语义正确的 [沿用系列值] 优先于消 WARN, §DEP 建议即如此); `gild_cn_macro_price_ppi_yoy` 未入 catalog (待 G2, 预期状态)。
- post_spec_check: M_f_comp/策略 code 被误识为参数、Sharpe 区间误抓年份、A5 无原文页码 (R12 基线本无页码)、§5 执行层 matrix 不出现在 §4 — 均为脚本误报或设计使然。

## §6 下一步

1. **G2**: 用户在授权网络执行 gild PPI 搬运 (SQL 已就绪) → 建 `gild_cn_macro_price_ppi_yoy`。S4 宏观信号在 PPI 落地前无法预计算 — construct 可以先行 (信号层留接口), 但 backtest 需 G2 完成。
2. **construct**: 预计算 (`exploration/precompute.py`: 信号时间线 + M_f + 复合 + 双策略 targets) + `exploration/strategy.py` (TPM_300_TPWT 主类 + TPM_300_GRP5); §10 F1 扩展窗口不变性测试与 F3 冻结语义单测为 CP 门槛。
3. **backtest** → 与 R12_300_ICCALMAR_SW_K15_BM_W10 双口径比较 (全区间 + 仅信号覆盖日) → align(full)。
