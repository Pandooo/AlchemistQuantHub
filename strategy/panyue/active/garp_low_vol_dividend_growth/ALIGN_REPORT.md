# ALIGN REPORT — garp_low_vol_dividend_growth

> 生成日期: 2026-05-22
> 模式: spec-only
> 审计模式: 增强审计 (8 个章节 subagent + 主进程综合复审)
> Round: N/A (spec-only)
> SPEC 版本: 0.1.0
> 原始来源: 低波红利成长组合构建 (国信证券, 2022-11-29, doc_id=`manual_20260428_70772c`)

> spec-only 模式跳过 §3 结果差距审查 / §5 引擎合规 / §6 经验启示, 仅执行 §4 SPEC 审计 + 综合复审.

---

## §0 概览 (spec-only 摘要)

**审计章节**: 8 个 subagent + 主进程跨章节综合复审

| 章节 | 对齐率 | Critical | Major | Minor | 建议补充 |
|---|---|---|---|---|---|
| §0 来源 | 26/28 | 0 | 0 | 2 | 3 |
| §1 经济逻辑 | 核心对齐 (3/14 严格匹配 + 2/14 标注合理注入) | 0 | 1 (Bhattacharya 学术引用) | 4 (SPEC 自加叙事) | 3 |
| §2 参数词汇表 | 14/14 报告依据参数精确对齐 | 0 | 2 (ROE 增速 / consensus_horizon 口径假设) | 7 (实现层 [假设]) | 3 |
| §3 信号定义 | 7 步漏斗语义全对齐 | 0 | 2 (Step6 预期支付率/未分配利润简化) | 4 | 4 |
| §4 回测预期+锚点 | 锚点 98/98 单元格全对齐 | 0 | 0 | 1 (benchmark 口径待 align 阶段实证) | 0 |
| §5 数据合约 | 21/21 字段覆盖 | 0 | 0 | 2 (文档不对称) | 2 |
| §6 回测约束 | 8 子项语义对齐 | 0 | 1 (commission 数值精度) | 1 (ST 板理论漏判) | 0 |
| §7 rqalpha 集成 | 6 子节完整 | 0 | 2 (commission 路径自相矛盾 + universe=None 行为待验证) | 1 (selected 空 guard) | 0 |
| **合计** | **整体高度对齐** | **0** | **8** | **22** | **15** |

**关键结论**: SPEC 整体与原文高度对齐, 锚点表 (14 行 × 7 指标 = 98 单元格) 与报告 p4 业绩表 100% 一致。**无 Critical 偏差, 8 项 Major 需在 construct 前修复或在 construct 中注意**, 其中最关键 1 项是 SPEC §6.5 与 §7.5/§7.1 关于 commission 实现路径的自相矛盾 (主进程综合复审独立发现)。

---

## §4 SPEC 审计

### §4.1 跨策略一致性 (§4.1)

**触发判定**: SPEC header `策略族: —` (未声明), 跳过本节.

### §4.2 SPEC-报告参数对齐

#### §4.2.1 §0 来源章节 (subagent §0)

| # | 检查项 | SPEC 值 | 报告值 | 状态 | 影响 |
|---|---|---|---|---|---|
| 1 | 报告标题 / 作者 / 机构 / 文件路径 | 完整 | 完整 | ✅ | — |
| 2 | 复现起止 2010-01-01 ~ 2022-11-25 | 与报告业绩表起止精确一致 | p4 业绩表 13 行 | ✅ | — |
| 3 | 7 步漏斗 7 条原文摘录 | 6 步逐字 ✅ + Step3 缩写"现金"省略 (语义无损) | p3 | ✅ | — |
| 4 | 交易细则 (调仓频率 / 涨跌停 / 双边千三 = 30bps) | 3 条全对齐 | p3 | ✅ | — |
| 5 | 全样本业绩 7 指标 | 18.14/2.77/15.37/-16.93/1.57/9.13/0.91 全对齐 | p4 | ✅ | — |
| 6 | p5-7 缺陷案例 (贵州茅台 TTM 突变 / 中煤能源周期股) | ✅ 逐字一致 | p5-7 | ✅ | — |
| 7 | p8-10 预期股息分段公式 | ✅ 完整匹配 | p10 | ✅ | — |
| 8 | "第二象限"措辞 | SPEC 自加 | 报告图示无象限坐标语言 | ⚠️ | 低 |
| 9 | 缺独立 "发布日期" 字段 | 仅文件名隐含 20221129 | — | ❌ | 低 |

#### §4.2.2 §2 参数词汇表 (subagent §2)

| # | 参数 | SPEC 值 | 报告值 | 状态 |
|---|---|---|---|---|
| 1-14 | 报告依据参数 (start/end/min_listed_months/st_lookback/liquidity_*/dividend_continuous/vol_*/dividend_yield_keep/final_size/rebal_period/commission/benchmark) | 全部 | 全部 | ✅ 14/14 精确对齐 |
| 15-21 | 实现层 [假设] (slippage/initial_cash/payout_lookback/data_source/handle_bar_freq/rebal_trigger/payout_min_profit) | 合理 | 报告未明示 | ✅ Minor |
| 22 | `roe_growth_lookback_quarters=4` (YoY) | 假设 | 报告"单季度ROE增速因子"未明示 YoY/QoQ/差分 | ⚠️ Major (已 §3.5 标注) |
| 23 | `consensus_horizon=t` (本年) | 假设 | 报告 p10 未明示一致预期窗口 (t/t+1/FTM) | ⚠️ Major (已 §3.5 标注) |
| 建议 | 补充 `universe`/`profit_ttm_lookback_year`/§3 step6 第三段 E_DVD=0 注释 | 缺 | — | 补充建议 |

#### §4.2.3 §3 信号定义 (subagent §3) — 关键发现

| # | 子节 | SPEC 实现 | 报告原文 | 状态 | 影响 |
|---|---|---|---|---|---|
| Step1-4 | 池子/流动性/分红/盈利过滤 | 全部对齐 | p3 | ✅ | — |
| Step5 低波 | rank ascending 升序取低波 50%, 严格 T-1y..T-1 不含 T | 对齐 | p3 step5 | ✅ | — |
| Step5 复权 | SPEC 用前复权 | 报告未明示 | ⚠️ | 低 (建议 §3.5 补声明) |
| **Step6 预期支付率** | SPEC 用"历史 3 年均值"替代"预期股息支付率" | 报告 p10 字面为"预期" 支付率, p9 仅说"历史比例是预测的重要参考" | **⚠️⚠️ Major** | 中 |
| **Step6 亏损分支** | SPEC 用 PIT 当前未分配利润替代"预期未分配利润" | 报告 p10 字面为"预期" 未分配利润 (应 = 年初 + 预期 NP - 预期分红) | **⚠️⚠️ Major** | 中 |
| Step6 第三段 (NP<=0 且未分配<=0) | E_DVD=0 (SPEC 补充) | 报告框架仅列两段 | ✅ 工程补全合理 | — |
| Step7 ROE 增速 | YoY 比率口径 | 报告未明示 | ⚠️ (已 §3.5 标注) | 低 |
| Step7 ROE 分子分母 | 单季归母 NP / 期末 sewithoutmi | 报告未明示 | ⚠️ (已 §3.5 标注) | 低 |
| §3.X 前视清单 10 条 | 完整覆盖 T+1 / PIT / 撮合时点 / 单季拆分 | 报告未明示 | ✅ 工程补全合理 | — |

#### §4.2.4 §4 回测预期 + 锚点 (subagent §4)

**§4.3 锚点表 14 行 × 7 列 = 98 单元格全部精确对齐报告 p4 业绩表**:

| 锚点 | 验证结果 |
|---|---|
| A1 (2010) | ✅ 3.18% / -13.28% / 16.46% / -3.91% / 2.33 / 7.79% / 4.21 |
| A2-A13 (2011-2022) | ✅ 全部精确匹配 |
| A14 (全样本) | ✅ 18.14% / 2.77% / 15.37% / -16.93% / 1.57 / 9.13% / 0.91 |

**benchmark 口径**: SPEC 用 000922.XSHG (价格指数). subagent 通过比较 2.77% 年化与 H30269 全收益版 (历史约 7-9%) 不一致, 间接确认报告用价格指数。**结论: 方向正确, align(full) 阶段用实际净值再图形目视比对一次。**

#### §4.2.5 §5 数据合约 (subagent §5)

| 项 | 评估 |
|---|---|
| §5.2 字段映射 21 项 | 全部对应到 matrix unique_name, 10 HIT + 11 [缺] build |
| §5.3 字段语义交叉验证 6 项 | ST/总市值口径/累计NP/limit_hit/consensus/未分配 全验证 |
| §5.4 数据源切换对照 7 行 (gild vs rq) | 完整 |
| §5.5 数据缺口 11 个 build 任务 | 与 [缺] 字段一一对应, 优先级 P1 |
| 文档不对称 1 | §5.2 第 21 行 benchmark 字段缺 §4.2 口径警告复制 |
| 文档不对称 2 | §5.4 dividend_y_sum 一表两用 (Step3 + Step6) 未在切换表标注 |

#### §4.2.6 §6 回测约束 (subagent §6) — 关键发现

| 子项 | SPEC | 报告 | 状态 |
|---|---|---|---|
| §6.1 PriceLimitConfig | mode=matrix + limit_hit + close/prev_close 推方向 (阈值 0.099) | p3 涨停不买跌停不卖 | ✅ (ST ±5% 板理论漏判, 策略层已过滤 ST 无实际影响) |
| §6.2 SuspensionConfig | mode=matrix | 未明示 | ✅ |
| volume_limit_pct=0.10, slippage_bps=0 | 假设 | 未明示 | ✅ |
| §6.3 STConfig | mode=matrix (双重保险) | p3 step1 | ✅ |
| DelistConfig | mode=off | 未明示 | ✅ ([假设] 已标注偏差方向) |
| §6.4 DividendConfig | mode=matrix | 未明示 | ✅ |
| SplitConfig | mode=off | 未明示 | ✅ |
| **§6.5 commission_multiplier=2.0** | 实际双边 0.20% (印花税 0.1% 不随 multiplier 缩放) | 报告"双边千三"= 0.30% | **❌ Major** 数值低估 33% |

#### §4.2.7 §7 rqalpha 集成 (subagent §7) — 关键发现

| 子节 | 状态 |
|---|---|
| §7.1 Strategy 类元数据 + prepare hook + init/handle_bar/_rebalance 骨架 | ✅ 完整 |
| §7.2 frequency=1d, 不调 history_bars | ✅ |
| §7.3 调仓时点 (handle_bar 自判 + last_rebal_month 防重) | ✅ |
| §7.4 order_target_percent 序列 (先卖后买) | ✅ |
| **§7.5 commission_multiplier=2.0** | **❌ 与 §6.5 set_commission 修复方案自相矛盾** |
| §7.5 universe=None | ⚠️ Major (RQAlphaPlusRunner 行为未验证, construct 第一步必查) |
| §7.6 context 状态字段 | ✅ |
| §7.1 selected 为空 ZeroDivisionError | ⚠️ Minor (construct 加 guard) |

### §4.3 实现细节对比 (6 维度)

| 维度 | 覆盖 | 遗漏 / 关注点 |
|---|---|---|
| 数据预处理 | ✅ 5/6 已覆盖 (复权/过滤/PIT/单位换算/ST处理) | Step5 前复权未在 §3.5 显式声明 |
| 参数优化 | ✅ N/A (报告未做参数扫描, SPEC 无扫描 API, check_fitting 0 hits) | — |
| 标的筛选 | ✅ 完整 (7 步漏斗 / 上市门槛 / 流动性 / universe 更新) | — |
| 调仓与执行 | ✅ 完整 (月频 / T+1 撮合 / order_target_percent 序列 / 涨跌停约束) | — |
| 资金管理 | ✅ 完整 (等权 50 / 无杠杆 / 月度再平衡) | — |
| 评价方式 | ⚠️ commission 数值偏差 -10bps 双边, benchmark 口径待 align 实证 | commission_multiplier 修正 + benchmark 全收益 vs 价格指数确认 |

### §4.4 参数拟合行为审计

`check_fitting_behavior.py`: **0 hits** (无 strategy.py 代码, 仅 SPEC 阶段无可疑)

**参数闭环复审**:
- SPEC §2 参数表 25 项: 14 项 📖 报告依据 + 11 项 [假设] (实现层)
- 每个 [假设] 在 §3.5 语义决策表显式声明
- 无未授权的 GridSearchCV / optuna / itertools.product / 可疑扫描脚本

**版本轨迹**: 当前 version=0.1.0 (首次提交, 无版本漂移)

**结论**: ✅ Phase C.5 拟合行为审计通过, 无违规

---

## §综合复审 (主进程独立发现)

### C.1 跨章节一致性

**通过项**:
- ✅ §2 参数表 ↔ §3 公式 全部能映射 (subagent §2 已识别 3 项补充建议)
- ✅ §2 周期参数 ↔ §3 调仓 ↔ §4 区间 ↔ §5 频率 一致 (月频信号 + 日频撮合)
- ✅ §3 数据需求 ↔ §5 字段映射 21 项一致, 无 magic field
- ✅ §4 回测区间 (2010-01-01 ~ 2022-11-25) ↔ §0 报告业绩表起止一致

**矛盾项**:
- ❌ **§6.5 commission 路径 ↔ §7.5/§7.1 commission_multiplier=2.0 自相矛盾** [综合复审独立发现]
  - §6.5 已正确识别 multiplier=2.0 实际双边只有 0.20% ≠ 报告 0.30%, 并提出 set_commission(rate=0.0015) 修复
  - 但 §7.1 init() 注释仍写 "由 RQAlphaPlusRunner commission_multiplier=2.0 实现"
  - §7.5 run() 参数清单仍写 `commission_multiplier=2.0,  # 配合默认 rate 实现双边 ~0.30%` — **注释数值错误**
  - **必须在 construct 前修复**: 修改 §7.5 删除 commission_multiplier=2.0, 在 §7.1 init() 内显式调用 `set_commission(StockCommission(rate=0.0015))`

### C.2 Subagent 矛盾消解

无 subagent 矛盾结论。

### C.3 覆盖空白

主进程通读报告 + SPEC 后未发现重大覆盖空白:
- 报告 p7 中煤能源案例 + p8 利润分配顺序: SPEC §0 已摘录 + §1 已概括 + §3.5 决策表已说明
- 报告 p2 GARP 二维矩阵图: SPEC §0 已摘录 (但有 "第二象限" 措辞偏移, subagent §0 已识别)
- 报告 p11 免责声明 + 团队联系: 工程价值零, 无需覆盖

### C.4 Layer 2 六维度综合检查

见 §4.3, 6 维度评估完成。最大关注: commission 数值偏差 + benchmark 口径待 align 实证。

### C.5 §FIT 参数拟合行为综合复审

- A. 参数出处可追溯: ✅ 14 项报告依据 + 11 项 [假设] 全部有标注
- B. 代码-SPEC 一致: N/A (无 strategy.py)
- C. 扫描类 API: ✅ 0 hits, 无任何参数扫描脚本
- D. 拟合意图话术: ✅ 版本历史无, SPEC 摘录纯报告原文

**整体**: ✅ PASS, 无拟合行为

---

## §修复优先级总表

### [高] 必须在 construct 前修复 (Major 偏差)

| # | 项 | 来源 | 修复动作 |
|---|---|---|---|
| H1 | **commission 路径统一** (§6.5 vs §7.5/§7.1 自相矛盾) | 综合复审 C.1 | 修改 SPEC: §7.5 run() 删除 `commission_multiplier=2.0`; §7.1 init() 内显式 `set_commission(StockCommission(rate=0.0015))` 实现双边 0.30% (买 0.15% + 卖 0.15%, 含/不含印花税需 construct 阶段验证 StockCommission 内部行为); §6.5 删除"配合默认 rate"误导性描述 |
| H2 | **Step6 预期支付率近似明示** | §3 subagent | SPEC §3.5 增一行: "预期支付率预测方式: 历史 3 年均值代理 — **与报告字面'预期'有差异, 属合理近似但非精确复现; 对周期股可能引入历史失真 (报告 p7 中煤能源案例同类问题)**" |
| H3 | **Step6 亏损分支"预期未分配利润"简化明示** | §3 subagent | SPEC §3.5 增一行: "亏损分支预期未分配利润简化: 用 PIT 当前未分配利润值替代 (= 上一财报期末值), 未建模本年净利润对未分配利润的累积影响. 月末调仓时点距年初已知部分变化, 误差可控但应留意" |
| H4 | **universe=None 行为验证** | §7 subagent | construct 第一步: 写最小 strategy 验证 RQAlphaPlusRunner(universe=None) 时 MatrixDataSource 实际返回的 secucode 全集 (是否含全 A 股动态退市股) |

### [中] 建议修复 (Major + Minor 文档/工程)

| # | 项 | 修复动作 |
|---|---|---|
| M1 | §1 Bhattacharya 1979 学术引用 | 删除或加 `[SPEC 自加, 报告未引用]` 标注 |
| M2 | §1 价值陷阱 / 低风险异象 / 景气拐点 / 财报真空期 等 SPEC 自加叙事 | 加 `[SPEC 推断, 报告未明示]` 标注, 与报告主线叙事 (历史口径缺陷 → 预测框架) 显式区分 |
| M3 | §3.5 Step5 前复权声明 | 加一行: "日收益率复权方式: 前复权 (除权后收益率序列连续, 反映真实持有收益)" |
| M4 | §3.5 Step3 连续分红窗口 | 当前选 year(T)-3 ~ year(T)-1 (不含当年), 加注: "与解读 B (含当年) 在 6-12 月份调仓时点的判定结果可能不同, 选保守一致版" |
| M5 | §2 补充 `universe` / `profit_ttm_lookback_year` / Step6 第三段 E_DVD=0 注释 | 与 §3.1 公式完全对应 |
| M6 | §5.2 第 21 行 benchmark 口径警告复制 §4.2 | 元数据要点列补充 "口径风险: 需确认 000922 是价格指数还是 H30269 全收益" |
| M7 | §5.4 dividend_y_sum 一表两用标注 | Step3 + Step6 双路消费, 切换数据源时需联动评估 |
| M8 | §6.1 ST ±5% 板理论漏判 | (轻微, 策略层已过滤 ST, 实际无影响) 可在 §6.1 加注: "ST 板 ±5% 阈值低于 0.099, 但 §3.1 step1 已剔除 ST, 双重保险" |
| M9 | §7.1 selected 空 guard | construct 实现时 `_rebalance` 内首行 `if not selected: return` |

### [低/慎重] 可接受 (主要为措辞 / 表述)

| # | 项 |
|---|---|
| L1 | §0 "第二象限" 措辞 (与报告图示对应象限不一致, 但实际无歧义) |
| L2 | §0 缺独立"发布日期: 2022-11-29"字段 (文件名隐含, 不阻塞) |
| L3 | §2 / §3.5 已标注的 [假设] 参数 (roe_growth_lookback / consensus_horizon / payout 等) — 标注已合规 |

---

## §下一步路由

按 §10.1 三路分流:

**routing**: **`/auto-strategy-replicate:construct`** (修复 [高] 优先级 H1-H4 后启动)

- ❌ 不路由 `/auto-strategy-replicate:standard` — 还未做 backtest, 无锚点对账数据
- 🟡 可并行 `/auto-strategy-replicate:experience` — 本次 align 发现 1 条可沉淀经验 ("commission_multiplier 在 rqalpha 中只缩放佣金不缩放印花税, 用 set_commission 显式 rate 更精确"), 待 construct 完成后回头沉淀

**修复方案**:

1. 在 construct skill 启动前, 主 agent 先做 SPEC 局部修订 (H1-H4 + M1-M9 中文档类), 不需要重新跑 spec skill
2. SPEC 修订完成 → 调 `/auto-strategy-replicate:construct` 生成 strategy.py
3. construct 阶段第一步: 验证 H4 universe=None 行为, 若不符合预期则切换为显式 universe 列表
4. 11 项 matrix-build 任务 (§5.5) 由 construct skill 自动路由到 `/auto-data:matrix-build` 或在 prepare() 内现场调 `raw_to_matrix.convert()`

---

## §经验启示 (待 full 模式补全)

spec-only 模式跳过 §6 经验检索 + §3 结果差距归因, 待 backtest 完成后在 ALIGN_REPORT (full) 模式补全:
- 锚点 14 行年度对账结果
- 4 类归因 ([DATA_CONSUME] / [FACTOR_SPEC] / [PORTFOLIO_LOGIC] / [EXEC_CONSTRAINT]) per-anchor 审计意见
- haiku 经验检索结果 (phase="align" + 差距关键词)

---

## §审计模式说明

本报告由 spec-only 增强审计生成:
- Phase A: check_spec_params + check_impl_details + check_fitting_behavior 三脚本预处理
- Phase B: 8 个 quant-spec-auditor subagent 并行 (§0 / §1 / §2 / §3 / §4 / §5 / §6 / §7)
- Phase C: 主进程综合复审 (跨章节一致性 / subagent 矛盾消解 / 覆盖空白 / Layer 2 六维度 / Layer 3 拟合行为)
- Phase D: 本报告生成

**subagent 调用记录**: 8 个 (§0/§1/§2/§3/§4/§5/§6/§7), 全部返回有效审计结果
**主进程独立发现**: 1 项 (commission 路径自相矛盾)
**总审计要点**: 30 项 (8 Major + 22 Minor)
