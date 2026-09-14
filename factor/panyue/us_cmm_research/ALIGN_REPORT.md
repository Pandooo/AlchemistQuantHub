# ALIGN REPORT — us_cmm_research (US_CMM_MKT)

> 生成日期：2026-09-11
> 模式：spec-only
> 审计模式：增强审计 — **1 个** `quant-spec-auditor` subagent 合并覆盖 A/B/C 三组 (用户 2026-09-11 纪律: 能不起就不起, 已在选项中告知只起 1 个) + **主进程执行 D 组** (依赖报告链) + 主进程综合复审
> Round：— (spec-only, 无 round 产物)
> SPEC 版本：0.1.0 → 审计后勘误为 0.1.1
> 原始来源：Beckmeyer & Wiedemann (2025), "All Days Are Not Created Equal: Understanding Momentum by Learning to Weight Past Returns", Journal of Banking and Finance 181, 107565; 文献ID manual_20260911_129136

> 章节编号与 `agent/skills/factor/align/SKILL.md` 一一对应; spec-only 只保留 §4, 跳过 §0 / §3 / §5 / §6。

---

## §4 SPEC 审计

### §4.0 增强审计分工

| 组 | 执行者 | 输入重点 | 本次结论 |
|---|---|---|---|
| A | `quant-spec-auditor` (合并调用) | `SPEC.1` / `SPEC.2` / `SPEC.9` + 主论文 PDF | SPEC.1 对齐 12/17: 3 处引用错误 (Table 15 数字错位、Table 10 α 跨列拼接 — 均**高影响**; 摘要引文判为误引 — 主进程复核为**误报**, 引文确在 p1 摘要); SPEC.2 对齐 8/11 (2 处页码/表号不精确, 低); SPEC.9 6/6 |
| B | 同上 | `SPEC.3` / `SPEC.4` / `SPEC.6` | SPEC.3 13/16 (Market CMM 定义句归属误引, 中; UNIVERSE 引 p4 但原文无筛选语, 低); SPEC.4 9/11 (伪代码 `iloc[-253:-22]` 经逐位推导**无 off-by-one**; §4.3 自引 §4.4 未兑现, 低); SPEC.6 2/2 |
| C | 同上 | `SPEC.5` / `SPEC.7` / `SPEC.8` | SPEC.5 5/6 (美元中性未显式记录, 低); SPEC.7 8/8; SPEC.8 8/12 — A1 / §8.1 沿用 Table 15 错误数字, A6 沿用 Table 10 错误, A2 口径存疑 (均**高影响**) |
| D | **主进程** (GKX 主文 RFS 版 PDF 文本层 + JKP Documentation.pdf 文本层 + `market_chars.sas` 摘要) | SPEC 全部 `[假设]` / `[借鉴值·待核]` / `[替代]` 标注 | 无"依赖报告有明确支撑却被标 [假设]"的漏报; 6 项 GKX 附录级超参确实无法在线核实, 标注正确; 2 项有意偏离依赖报告 ([替代] beta/age, L1=0) 已显式登记 |

**主进程综合复审** (亲自验证 subagent 关键结论):

| subagent 结论 | 复核方法 | 复核结果 |
|---|---|---|
| Table 15 列序与数值错位 (Market CMM r̄ 13.7% / MDD −62.6%; Acc. CMM 18.3%) | `pdftotext -layout` 提取 p15 表格文本行 + 算术校验 SR×σ (0.844×0.162 = 0.137; 0.965×0.189 = 0.182) | **成立**。原 SPEC 的 11.9% 实为 Table 1 "CMM Post-2003" 列, −53.2% 实为 Market CMM 的偏度行 |
| Table 10 α 跨列拼接 | 文本层: 列(1) const 0.014 (7.53) MOM 0.191 (2.99); 列(2) const 0.007 (4.97); 列(3) const 0.007 (5.07) MOM 0.085 (1.41); 列(5) const 0.001 (0.21) CMM 0.288 (2.41) | **成立**。SPEC 原写 "α 0.7% (t 4.97)" 把列(2)/(3) 拼到了 CMM~SM 上 |
| 摘要引文来自 p2 而非摘要 | 文本层 p1 第 23–31 行 | **不成立** (subagent 误报): "outperforms and subsumes the performance of traditional stock momentum" 与 "We find that the response to earnings announcements..." 均为 p1 摘要原文, SPEC 以省略号连接两句, 保留 |
| Market CMM 定义句 "constructed from market information" 系误引 | 文本层 p12 第 1010–1013 行 | **成立**: 原文只给 "limited to accounting / market / hybrid characteristics" 标签, "constructed from both accounting and market information" 是 Hybrid 的定义; Market = 仅市场信息为**推断**; 论文未列明 Market CMM 特征清单 |
| Table 7 US 列与 Table 1 Post-2003 口径不同 | 文本层 Table 7 注 + p14 Table 13 注 (附录 C: 用 2003 年初前全部数据估首个模型, 每两年扩窗; JKP 全球数据 + common/primary_sec/exch_main 过滤) | **成立**: 两个锚点数据集与首窗不同 (14.5% vs 11.9%), 应并列陈述而非互证 |
| `iloc[-253:-22]` 无 off-by-one | 主进程独立推导: 274 行窗 rows 0..273, T=273; `lr` 行 k = ln(P_k/P_{k−1}); r_{T−d} = 行 273−d; d=252→行 21, d=22→行 251; `iloc[-253:-22]` = 行 21..251 共 231 行, 首行需要 P_20 在窗内 | **成立** (0.1.1 把窗口由 273 改 274 后仍成立, 相对切片不变) |

### §4.1 跨因子 / 因子集一致性

| 项 | SPEC.6 声明 | 现状 | 判定 |
|---|---|---|---|
| 因子族 | 无 (首个 CMM 类因子) | `FactorClassRegistry` 中无同族; 兄弟项目 us_abcm / us_rnn 只共享 gild 数据底座与 universe 口径 | ✅ 无共享参数需对齐 |
| `Factor` → `US_CMM_MKT` (research_replication) | 主因子 | factor.py 尚未生成 (construct 阶段) | ⏳ 待 construct 后 CP0 校验 |
| `FactorSM` → `US_SM_12_2` (research_replication) | 对照因子, 同 universe / 同形成期 / 同缺失规则 | 同上 | ⏳ |

### §4.2 因子参数与公式对齐 (B 组 + 主进程)

| 参数 / 公式 | SPEC 值 | 原文值 | 原文位置 | 状态 | 处理 |
|---|---|---|---|---|---|
| 形成期 d ∈ [22, 252], 231 个日对数收益 | 同 | Eq.(1)–(3), Fig. 1 | p3 | ✅ | — |
| 权重 softmax(ẑ·r), Σw=1, w≥0 | 同, 但在有效日内归一 | Eq.(8)–(9) 对全部 231 天归一 | p4 | ⚠️ 有意偏差 (M3, 用户裁定) | 已登记消融表 |
| ẑ = FFN(z), 三隐层, 输出线性 | 同 | Eq.(6)–(7), "three hidden layers", 输出 "without adding a nonlinear activation" | p4 | ✅ | — |
| 激活 GELU | 同 | fn2 | p4 | ✅ | — |
| 隐层宽度 32/16/8 | 同 | 论文未给, 引 GKX NN3 | GKX p2244 | ✅ (依赖报告支撑) | — |
| 损失 MSE(标签, CMM) + Adam | 同 | "minimizing the squared distance... Adam" | p4 | ✅ | — |
| 标签截面标准化 = z-score | z-score | fn4 只说 "cross-sectionally normalize" | p4 | ❓ 原文模糊 | M1 已登记, A8 消融 |
| 首窗 10 年 / 验证末 30% 月 / 每 2 年扩窗 | 2000–2009 起 | 1973–1982 起, 同结构 | p4 | ✅ 结构一致 (起点为数据边界) | — |
| 批次服务边界 (label_cutoff ≤ T) | M9 | "use the fitted model in an out-of-sample test for all months in 1983 and 1984" | p4 | ❓ 推演一致 | 保留 |
| 集成 5 seed | [假设] | 论文未提; GKX 用多 seed 平均 (数量在附录) | GKX p2246 | ❓ | 保留 [假设] |
| 特征 rank→[−1,1] + 中位填充 | 同 | 论文未提; GKX fn29/fn30 | GKX p2246 | ✅ (依赖报告支撑) | — |
| Market CMM 特征清单 (26 个) | SPEC 自建 (JKP 市场类) | **论文未列明** | p12 / Table 15 | ⚠️ 引文归属错 → 已改为"推断 + 自建" | 0.1.1 已修 |
| seas_1_1an | 原 P_{T−231}/P_{T−252} | JKP "Return in month t−12" = 月 t−12 自身收益 | JKP Table 8 | ❌ 主进程自查发现月份错位 (原为月 t−11) | 0.1.1 改 P_{T−252}/P_{T−273}, 窗口 274 |
| SM 对照 = 等权均值 | 同 | Eq.(1), "ẑ of 0 collapses to equal weights" | p3–4 | ✅ | — |

**对齐结论**: 14 项中 9 项完全一致, 3 项原文模糊已标注, 2 项引用/公式错误已在 0.1.1 修正; 无未登记的实质偏差。

### §4.3 Backtest 参数与原文/产物对齐

`run_params_from_spec.py --require-valid` 解析 **PASS** (无 backtest 产物, 只做 原文 ↔ SPEC.7 两方对齐):

#### A. score 参数

| 参数 | 原文口径 | SPEC.7 值 | 来源标注 | 判定 |
|---|---|---|---|---|
| start / end | 样本外 1983-01 ~ 2022-12 | 2009-12-31 ~ 2026-08-31 | 派生 / 数据水位 | ⚠️ 数据边界差异, 已在 SPEC.1/5 说明 |
| universe | CRSP (未明示筛选) | 不传, calc 内 PIT 池 | 用户裁定 | ✅ |
| close_field / adj_factor_field | CRSP RET (全收益) | gild 名义价 × 全收益复权因子 | 平台 | ✅ 语义等价 (税前再投资) |

#### B. Backtest 参数

| 参数 | 原文口径 | SPEC.7 值 | 判定 | 备注 |
|---|---|---|---|---|
| rebalance_mode / rebalance_period | 月末信号, 持有下月 | month_end / 21 | ✅ | — |
| entry_lag | 论文隐含 T 收盘 | 1 (P13) | ⚠️ 铁律差异 | M11 登记 |
| n_groups / direction | 十分组 (NYSE 断点), 高减低 | 10 (+20 附加) / high | ⚠️ 断点与加权不同 | M10 登记, A1 由 eval 脚本按论文口径复算 |
| benchmark / benchmark_field | 无 (绝对收益 + 因子模型 α) | ^IXIC 全收益 (2010 起) | ✅ 平台附加 | — |
| winsorize_sigma / standardize / neutralize_* | 无中性化 | None / rank_pct / false | ✅ | 7.2.1 阶段声明无重复处理 |
| exclude_st / exclude_suspended / min_listing_days | 不适用 | false / false / None | ✅ | 池约束在 calc 内 |
| engine / constraints | — | lightbacktest / optimistic | ✅ 平台 | dict 型 `market_fields` / `lightbacktest_options` 需项目层 driver 传入 (解析器不支持, 已登记为 backtest 阶段待办) |
| 费率 | 半价差 (Table 8) | 千 1.5 单边 (P13) | ⚠️ 铁律差异 | 7.3 登记 |
| 解析器回退项 | — | `st_field` / `suspended_field` / `listed_date_field` 写 `none` 后解析器仍落回 A 股默认 matrix 名 | ✅ 无影响 | 对应 `exclude_*=false` / `min_listing_days=None`, 这些字段不被消费; construct/backtest 阶段复核 |

#### C. 截面处理阶段

| 操作 | factor post_process | backtest preprocess | 判定 |
|---|---|---|---|
| winsorize / standardize / neutralize | 无 | None / rank_pct / false | ✅ 仅评价排序, 无重复 |

#### D. 参数一致性结论

| 项 | 数量 |
|---|---|
| ✅ 原文/SPEC 一致或语义等价 | 8 |
| ⚠️ 原文与平台铁律/数据边界的已登记差异 | 5 |
| ❌ SPEC.7 与原文冲突 (未登记) | 0 |

**处理结论**: 无需修 SPEC.7; 差异均已在 SPEC.4.4 / 5.3 / 7.3 登记。

### §4.4 数据合约与实现细节

| 维度 | 原文描述 | SPEC 覆盖 | 遗漏影响 |
|---|---|---|---|
| 数据预处理 | CRSP 日对数收益; JKP 特征; 无收益 winsorize 说明 | 已覆盖 (复权口径、缺失日规则、特征 rank/中位填充) | 低 |
| 参数优化 | 扩窗 + 末 30% 月验证 + 早停 (Adam) | 已覆盖 (SPEC.3.3/3.4); GKX 附录级超参标 [借鉴值·待核] | 中 (待核值影响训练稳定性, 不影响口径) |
| 标的筛选 | 论文未明示; 国际样本 common/primary/exch_main | 已覆盖 (0.1.1 改为"未明示 + 推断") | 低 |
| 调仓与执行 | 月末排序、持有一月、VW 十分组、美元中性 | 已覆盖 (M10/M11, 7.3; 0.1.1 补美元中性) | 低 |
| 资金管理 | 无杠杆/波动率目标 | 不适用 | — |
| 评价方式 | 年化均值/σ/SR/MDD/CE; 因子模型 α (Table 14); 生成回归 (Table 10) | 已覆盖 (A1/A2/A6; 0.1.1 修数字) | — |
| 数据过滤 mask | 无 | SPEC.5.2 未触发, 池约束在 calc 内 | — |
| P14 训练工程 | — | SPEC.3.5 已声明 resume + 全调度; train_r1.py 尚未生成 | ⏳ construct 后审 |

**补充建议**: 已全部落入 0.1.1 (无遗留)。

### §4.5 参数拟合行为审计

`check_fitting_behavior.py factor/panyue/us_cmm_research` → 发现 0 条; SPEC 版本历史无指标导向话术; 无 factor.py / 训练脚本 (construct 前)。

| 项 | 结果 |
|---|---|
| A. 参数来源可追溯 | 全部参数有 📖 / [借鉴值·待核] / [假设] / [用户裁定] 标注 (validate_spec PASS) |
| B. 代码常量 | 无代码 (spec-only) |
| C. 扫描/拟合 API | 无 |
| D. 拟合意图话术 | 无 |

**统计**: 命中 0 / 合法 0 / 可疑 0 / 违规 0。

### §4.6 依赖报告链审计 (主进程执行 D 组)

依赖链: GKX 2020 (RFS 主文, 在线 PDF 文本层已核; 互联网附录未取到) · JKP 2023 Global Factor Data Documentation (在线 PDF 文本层 §7–§8 已核) · `market_chars.sas` (GitHub, 摘要核对)。

| 参数/口径 | SPEC 标注 | 依赖报告证据 | 判定 | 修复 |
|---|---|---|---|---|
| FFN 32/16/8 | 📖 GKX p2244 | GKX 主文: "NN3 has three hidden layers with 32, 16, and 8 neurons" | ✅ | — |
| 批归一化 | 📖 GKX p2246 | 主文明确 | ✅ | — |
| 早停机制 | 📖 GKX p2245 | 主文明确 (验证集误差回升即停) | ✅ | — |
| 集成多 seed 平均预测 | [假设] 5 个 | 主文 "multiple random seeds... averaging forecasts" (数量在 fn25/附录, 未取到) | ✅ 标注恰当 (机制有支撑, 数量无) | 保留 |
| 特征 rank→[−1,1]; 缺失填截面中位 | 📖 GKX fn29/fn30 | 主文脚注明确 | ✅ | — |
| LR 1e-3 / batch 4096 / epochs 100 / patience 5 | [借鉴值·待核] / [假设] | 主文只讲机制 (学习率收缩 = Adam), 数值在互联网附录 (OUP 站点, 未取到) | ✅ 标注恰当 | 用户提供附录后升级为 📖 |
| L1 = 0 | [假设] | GKX 主文明确使用 L1 惩罚 ("In addition to l1 penalization of the weight parameters") | ⚠️ **有意偏离依赖报告** (论文本身未提 L1) | 已登记 A8 消融; 建议 construct 时把 λ1 做成开关, 默认 0 |
| 训练/验证/测试划分 | 📖 论文 p4 | GKX 用 18/12/30 年 + 年度扩窗, 与论文不同; SPEC 正确跟随主论文 | ✅ | — |
| JKP 市场特征公式 (rvol/ivol/beta/skew/coskew/zero_trades/turnover/dolvol/ami/bidaskhl/rmax/prc_highprc/ret_x_y/seas/age) | 📖 JKP Table 7–8, §8 | 文档逐项核对一致; `seas_1_1an` 月份错位为 SPEC 自身错误 (已修) | ✅ (1 处已修) | — |
| beta_60m → beta_252d; age 封顶 60 月 | [替代] | JKP 定义为 60 月月频 beta / 无封顶的月龄 | ⚠️ 有意偏离 (窗口约束) | 已显式登记, 保留 |
| 最小观测数 15/60/120 | [借鉴值·待核] + [假设] | SAS 以 `&__min` 宏控制, 文档未给数值 | ✅ 标注恰当 | 保留 |
| 市场代理 = 域等权 | [假设] | JKP 用国家市场超额收益 (CRSP VW) | ✅ 标注恰当 (数据边界) | 保留 |
| 超额收益 vs 原始收益 | [假设] | JKP rvol/ivol/skew 用 ret_exc | ✅ 标注恰当, 影响可忽略 | 保留 |

**漏报清单**: 0 项"有支撑却标假设"; 2 项有意偏离依赖报告 (L1、beta/age) 已显式标注; 6 项附录级数值待用户提供 GKX 互联网附录后升级。

---

## §7 综合结论

- **SPEC 对原文的忠实度**: 公式、参数结构、训练日程、锚点框架与原文一致; 审计发现的实质问题集中在**数字引用** (Table 15 列错位、Table 10 跨列拼接) 与 1 处**特征月份错位** (seas_1_1an), 全部已在 SPEC 0.1.1 修正并经 PDF 文本层复核。
- **对 r1 的影响**: Market CMM 变体的原文锚点由 "11.9% / MDD −53.2%" 更正为 **"13.7% / MDD −62.6%"** — 意味着该变体相对 SM 的优势主要在波动率 (16.2% vs 26.9%) 与回撤, 年化水平与 SM 相近; SPEC.8.1 的硬预期 (SR 与 MDD 相对关系) 不变, 但对"年化显著高于 SM"不应有期待。
- **依赖报告链**: 无漏报; GKX 附录级 6 项超参维持 [借鉴值·待核]; L1=0 为有意偏离, 进 A8 消融。
- **subagent 误报 1 项** (摘要引文) 已由主进程用文本层否决, 不改 SPEC。
- **拟合行为风险**: 无。

## §8 下一步路由

| 路由 | 触发条件 | 本次判定 |
|---|---|---|
| `/auto-factor-replicate:spec` (更新 SPEC) | 有高优先级补充 | **已在本轮内完成** (0.1.1 勘误, validate_spec PASS / post_spec_check PASS_WITH_WARN) |
| `/auto-factor-replicate:construct` | 无重大遗漏 | **→ 进入 construct** (三文件骨架 + CP0-2 冒烟) |
| `/auto-factor-replicate:experience` | 命中可复用陷阱 | 候选: "多变体表列错位 / 分组回归跨列拼接 / 枚举句定义误归属" 三条审计模式 (subagent 已写 agent memory), 待 standard 后随 experience 一并沉淀 |
