# SPEC — persistent_buyback_cancel

> **用途**: 人与助理在动代码之前对齐逻辑的"合约文件".
>
> **★ StrategyBase 注册字段 (必填, 与 strategy.py Strategy 类一一对应)**:
> - **strategy_code**: `PERSISTENT_BUYBACK_CANCEL_V1`
> - **strategy_name**: `持续注销回购质量选股`
> - **author**: `panyue`
> - **version**: `0.4.0` (0.3.2 → 0.4.0: D9 数据源切换 — Wind 断更, 三源巨潮金标准对账后聚源 LC_Buyback 确立为权威生产源, D1 升级 v4 结构化口径 (文本排除→目的码 + 新增币种/进程过滤), 用户拍板 2026-06-12; 0.3.1 → 0.3.2: D4 F4 口径改 CFO_TTM/市值 — NET_INCR_CASH 语义错配致池塌缩至 6-7 家, 实测 CFO 口径恢复 16-28 家, 用户拍板 2026-06-10; 0.3.0 → 0.3.1: D5 改 TTM 三时点; 0.2.0 → 0.3.0: D1 v3 事实口径; 0.1.0 → 0.2.0: D1 文本 v2 + D2 单位修正)
> - **category**: `active`
> - **horizon**: `M`
> - **asset**: `stock`
> - **turnover**: `mid`
> - **description**: `注销型回购事件池+四硬指标过滤+回购强度Top30等权月调, 3持续口径×3universe九子策略网格`
>
> **★ SPEC 独有字段 (StrategyBase 无)**:
> - **来源类型**: `self_designed`
> - **来源报告**: — (输入为 AI 检索资料汇编, 非正式研报, 无可对齐业绩锚点)
> - **文献ID**: —
> - **策略族**: —
> - **研究类型 (research_type)**: `exploration`

---

## 1 来源

- **来源性质**: 自研 (self_designed)。输入为用户提供的 AI 检索资料汇编《在A股投资持续做注销回购的公司，有没有性价比》(搜索 3 关键词 / 参考 18 篇资料, 引述中证网/证券日报观点), **非正式研报**: 无作者署名、无可复现的精确规则定义、无回测业绩锚点。
- **资料核心主张** (作为策略假设来源, 标注 `[资料]`):
  - 回购注销 = 缩股提价值: 总股本减少 → EPS 直接增厚 (注销 5% 股本 ≈ EPS +5%)、BVPS 上升 → PB 被动下降、流通筹码稀缺、替代分红且未卖出不缴税 `[资料]`
  - 长期收益主张: 每年回购注销 2%-5%, 3-5 年 EPS 累计 +10%-30%, 估值中枢上移; 龙头综合股息率常超 6%-7% `[资料]`
  - 反例警示: 高估值回购 (PE>25/PB>3) 财务增厚被抵消; 现金流弱/负债率>70% 回购不可持续; 主业下滑时回购是"遮羞布" (顺丰案例); "回购口号强落地弱"或变更用途为股权激励 `[资料]`
  - 四硬指标筛选: PE<20、PB<2、经营现金流连续 3 年为正且 FCF/市值>3%、资产负债率<60%、回购诚意足 (≥70% 用于注销 + 历史完成率>80%) `[资料]`
- **用户决策记录** (2026-06-10, 替代研报锚定):
  - 持续口径不二选一, 滚动窗口 × 次数作为超参数, 构建多个子策略回测比对 `[用户决策]`
  - universe 三池: 全A (基准万得全A)、中证800、沪深300 `[用户决策]`
  - 硬指标过滤 + 全部等权, top_n 作为超参数暂定 30 `[用户决策]`
  - 回测区间 2020 年至今 `[用户决策]` (解读: 2020-01-01 ~ 数据最新; 若用户本意为"近二十年"需纠正 — 确认门控显式列出)
  - FCF 口径学习 `factor/panyue/legacy_single_factors_daily` 的标准定义 `[用户决策]` → 该库 CFP 因子已裁决口径为 `NET_INCR_CASH_CASH_EQU_TTM / S_VAL_MV` (Wind valinfo, 见 4.5 语义决策表 D4)
  - 注销事件判定用**事实口径**: 用户指出 `write_off_date` 字段语义 (空=尚未完成注销 / 有值=已完成注销), 拍板以注销公告日锚定事件, 替代 purpose 文本意图匹配 `[用户决策 2026-06-10]` (4.5 D1 v3)
  - 完成率 (D6) 不直接放弃: 用户要求多源深扫回购预案/事实数据后再定 → 已盘点 (本地不可行, 聚源 LC_SharesRepurchase 为 r2 路径), 见 4.5 D6 `[用户决策]`
- **暂停推进**: 否
- **暂停原因**: —
- **是否废弃**: 否
- **废弃原因**: —

---

## 2 策略逻辑

**市场低效来源**: 注销式回购是 A 股最强的股东回报信号之一 — 总股本注销直接增厚 EPS/BVPS, 等效于免税分红 `[资料]`。但市场对回购公告存在两类系统性误判: (1) 不区分"注销式回购"与"股权激励式回购"(后者股份最终流回员工, 无缩股效应), 公告标签同质化导致注销式回购的含金量被平均化定价; (2) 不区分"有现金流支撑的持续回购"与"高估值/弱现金流的一次性面子回购", 后者反而损害股东价值。通过 (a) 注销语义过滤 + (b) 持续性计数 + (c) 低估值/强现金流/低负债硬指标, 可分离出"真金白银持续缩股 + 基本面有承接"的子集, 获取缩股增厚 + 高股息 + 估值修复的复合收益 `[资料]`。

**为何持续**:
1. **[资料]** 注销回购的 EPS 增厚是机械性的 (净利润不变, 股本减少), 不依赖盈利预测兑现; 持续注销 2%-5%/年在 3-5 年维度累积成显著的每股价值抬升, 而市场定价以单次公告事件为主, 对"持续性"的累积效应定价不足
2. **[SPEC 推断]** 能持续多年做注销回购的公司必然同时具备: 自由现金流充裕、负债可控、管理层重视股东回报 — 信号本身就是质量因子的代理; 硬指标过滤进一步剔除"借钱回购"的伪信号
3. **[SPEC 推断]** A 股回购制度 2018.10 公司法修订后才放开 (库存股制度), 2019-2025 处于回购文化形成期, 机构对注销式回购的系统性定价框架尚未饱和; 政策面 (市值管理指引、回购增持再贷款) 持续强化该信号的供给

**何时失效** (全部为 SPEC 推断, 资料仅有定性警示):
- [SPEC 推断] 极端成长/小盘风格主导期: 低估值+高现金流筛选天然偏向大盘价值 (类红利风格), 在 2019-2020 式成长牛中显著跑输
- [SPEC 推断] 信号拥挤: 若注销回购被指数化产品系统性吸纳 (回购指数 ETF 扩容), 超额被抢跑
- [SPEC 推断] 行业集中度风险: 四硬指标 + 回购池过滤后样本可能集中于家电/银行/煤炭/公用事业, 行业 beta 主导组合收益; 本 SPEC 不做行业中性化 (资料未要求), align 阶段需观察行业分布
- [资料] 公司层面: 估值抬升至 PE>25/PB>3 后回购增厚被稀释; 主业塌方时回购无法对冲基本面下行 (顺丰案例)

> [历史经验] **[覆盖率陷阱]** — 多条件交集的覆盖率 ≈ 各条件覆盖率乘积, 3 个 80% 条件交集 ≈ 51%; 覆盖率断崖直接拖垮组合质量
> 来源: structural_model_coverage_trap | 类别: 失败经验
> 应用: 本策略 = 回购事件池 (本身稀疏) ∩ 4 硬指标, 断崖风险极高 — 4.1 信号流程强制输出每步剩余家数, 任一截面过滤后 < 2×top_n 记 WARN 入回测报告; 不足 top_n 全取不凑数

---

## 3 参数词汇表

| 参数 | 含义 | 单位 | 当前值 | 约束 | 来源 |
|---|---|---|---|---|---|
| `window` | 注销回购事件回看窗口 | 月 | {12, 24, 36} 超参数网格 | ∈ {12,24,36} | `[用户决策]` 滚动窗口作为超参数 |
| `min_events` | 窗口内最少有效注销回购完成事件数 | 次 | W12N1=1 / W24N2=2 / W36Y3=每滚动12月段≥1 (3段) | ≥1 | `[用户决策]` 次数作为超参数 |
| `universe_pool` | 选股池 | — | {ALLA, CSI800, CSI300} 超参数网格 | — | `[用户决策]` 三池 |
| `top_n` | 持仓数量上限 | 只 | 30 | >0; 过滤后不足则全取 | `[用户决策]` 暂定 30 |
| `min_bb_pct` | 单次回购占总股本比例下限 (过滤激励性小额注销) | % | 0.5 (字段为小数单位, 代码=0.005) | ≥0 | `[假设]` 资料未给; 激励注销中位数 0.00%, 注销事件中位数 ~1.0%; 4.5 D2 (海螺 0.42% 边界案例留消融) |
| `pe_max` | PE(TTM) 上限 | 倍 | 20 | >0 | `[资料]` 四硬指标 |
| `pb_max` | PB 上限 | 倍 | 2 | >0 | `[资料]` 四硬指标 |
| `cfo_years` | 经营现金流连续为正的年数 | 年 | 3 | ≥1 | `[资料]` 四硬指标 |
| `fcf_mv_min` | FCF代理/总市值 下限 | % | 3 | ≥0 | `[资料]` 四硬指标; 口径见 4.5 D4 |
| `debt_ratio_max` | 资产负债率上限 | % | 60 | (0,100) | `[资料]` 四硬指标 |
| `min_listed_days` | 上市最短自然日 | 天 | 180 | ≥0 | `[假设]` 剔除次新股, 沿用平台惯例 |
| `rebal_period` | 调仓周期 | — | 月末最后交易日 | — | `[假设]` 资料未给, 事件+财务月频惯例 |
| `universe_refresh` | 池成员刷新周期 | — | 与调仓同步 (T-1 成分) | — | `[假设]` |
| `cash_rebalance` | 资金再平衡 | — | 与调仓同步, 等权 1/N | — | `[用户决策]` 等权 |
| `handle_bar_frequency` | bar 频率 | — | 1d | MatrixDataSource 仅 1d | 平台约束 |
| `start_date` | 回测起始 | date | 2020-01-01 | — | `[用户决策]` "区间 20 年至今" |
| `end_date` | 回测截止 | date | 2026-06-08 | 数据最新水位 | `[用户决策]` |
| `initial_cash` | 初始资金 | 元 | 10,000,000 | >0 | `[假设]` 平台惯例 |
| `benchmark` | 基准 | — | ALLA→`000985.XSHG` / CSI800→`000906.XSHG` / CSI300→`000300.XSHG` | — | `[用户决策]` 全A池用户要求万得全A, 881001.WI 本地不可得 → 中证全指替代, 见 5.4 |
| `commission_multiplier` | 佣金乘数 | — | 1.0 | >0 | `[假设]` 资料无费率口径, rqalpha 默认万八/边 + 印花税 |

---

## 4 信号定义 + 调仓

### 4.1 信号流程 (月末截面 T, 数据截面 T-1)

记 T = 每月最后一个交易日, 信号一律使用 **T-1 日收盘后可见** 的数据 (PIT 截面 T-1)。

**Step 0 — universe 过滤**:
```
U0 = { s | member_pool(s, T-1)=1 }            # 池成员 (ALLA: 全市场; CSI800: 000300∪000905 并集; CSI300: 000300)
U1 = U0 ∩ { listed_date(s) <= T-1 - 180d }    # 上市满 180 自然日
U2 = U1 ∩ { st(s, T-1) ≠ 1 }                  # 非 ST
U3 = U2 ∩ { suspended(s, T-1) ≠ 1 }           # 非停牌
```

**Step 1 — 有效注销回购完成事件** (事件级定义, 作用于回购事件 matrix):
```
valid_cancel_event(e) :=                               # ★ v4 聚源结构化口径 (D9, 2026-06-12)
      e.write_off_publ_date 非空 AND e.write_off_publ_date <= S   # 注销完成公告坐实 + PIT
  AND e.buyback_purpose NOT IN {5, 9}      # 结构化目的码: 排除 5=未达激励条件注销 / 9=业绩补偿注销 (被动)
  AND e.event_procedure == 1022            # 实施完成 (防御 9 条带注销日期的'实施中/提前终止'脏行)
  AND e.percentage >= 0.005                # min_bb_pct=0.5%; 小数单位 (与米筐 buy_back_percent 同口径)
  AND e.buyback_money_cny > 0              # 人民币折算金额有效 (H/B 股外币事件纳入, 见补充裁决)

事件时点 = write_off_publ_date (注销完成公告日 ann, 持续性计数与强度窗口均按此锚定)
强度金额 = buyback_money_cny (实际回购总金额按注销公告日历史汇率折算人民币, 元;
           CNY 原值 002001 金标准精确到分验证; HKD 米筐中间价 / USD ifind EDB 中间价 as-of 折算)

> **D9 补充裁决 — H/B 股外币回购纳入** `[用户决策 2026-06-12]`: v4 初版曾按 currency_unit==1420 剔除
> 47 个外币事件 (中石化/中远海/广汽 H 股, 张裕/南玻 B 股), 致 CSI300 子策略超额 +24pp→+9pp (中石化
> 2022 H 股注销事件出池, 小池单票敏感放大)。用户裁决: 外币注销对 A 股股东的股本收缩增厚真实, **纳入
> 并按历史汇率折算** — 折算在 matrix builder 层统一完成 (`buyback_money_cny` 列), 信号层零汇率逻辑。
> 同时裁决 CSI300 子策略维持现状 (横评照实陈述小样本风险)。
```

> **v3 事实口径依据** (实测 2026-06-10, 米筐版): `write_off_date` 语义 = 回购注销公告日 (空=尚未完成注销, 有值=已完成注销)。注销事实 > 注销意图: (a) 免除 purpose 文本匹配脆弱性 — v2 文本规则漏杀美的 100 亿额度回购等案例 (purpose 未明示"注销"但实际已注销), 事实口径下美的 3→6 次/京东方 3→5 次; (b) 剔除 496 条"宣称注销但未坐实/字段缺失"样本; (c) PIT 严格 — 注意快照中 `notna()` 含未来信息, 必须用 `write_off_date <= S`。代价: 信号滞后中位 94 天 / 90 分位 448 天 (减资法定程序), 对月频 + 12~36 月窗口可接受。最终 **1375 条有效事件** (vs 文本 v2 1331 条, 交集 835)。v2 文本规则降级为 align 阶段消融对照项。
>
> **v4 聚源结构化口径依据** (D7, 2026-06-12): v3 的事实锚定逻辑不变, 数据源自米筐切换至聚源 LC_Buyback (`gild_cn_eq_stock_buyback_event`)。动因: (a) Wind 落地库断更 (水位 2025-01-25, 不再采购), 三源对账后聚源确立为权威生产源; (b) 文本排除 → 结构化目的码排除 (米筐 purpose 自由文本匹配脆弱, 聚源 buybackpurpose 枚举码消除规则歧义); (c) 字段语义经巨潮金标准全生命周期对账 (002001 新和成/000925 众合科技): WriteOffPublDate=注销完成公告日 (真 ann, 消除米筐 write_off_date≈登记日的 1-2 天边缘可见性歧义, 见 §10 #1), ChangeRegDate=注销登记日 (真 biz), buyback_money=实际回购金额 (精确到分); (d) 新增 H/B 股外币回购剔除 (65 计划, 此前米筐口径无币种字段不可判别); (e) 米筐 write_off_date 2026 年回填滞后 (徐工案例缺失), 聚源回填更及时。两源匹配事件时点同日率 96.3% / 金额 ±20% 一致率 94.6% — 切换不改变信号语义, 仅提升判定严谨性与数据时效。米筐口径降级为 align 对照源。

**Step 2 — 持续性计数** (按子策略口径):
```
events(s) = { e | e.secu_code = s AND valid_cancel_event(e) AND e.date ∈ (T-1 - window, T-1] }

W12N1: |events(s)| >= 1     (window=12月)
W24N2: |events(s)| >= 2     (window=24月)
W36Y3: 将 (T-1-36月, T-1] 切为 3 个连续 12 月段, 每段内 |events| >= 1   (window=36月, "每年都做")
U4 = U3 ∩ { s | 持续性条件成立 }
```

**Step 3 — 四硬指标过滤** (全部 T-1 PIT):
```
F1: 0 < PE_TTM(s, T-1) < pe_max(20)                       # PE>0 隐含剔除亏损股, 见 4.5 D3
F2: 0 < PB(s, T-1) < pb_max(2)
F3: CFO_TTM(s, S) > 0 AND CFO_TTM(s, S-12M) > 0 AND CFO_TTM(s, S-24M) > 0   # TTM 三时点 (36个月滚动连续为正), 见 4.5 D5
F4: CFO_TTM(s, S) / S_VAL_MV(s, S) > fcf_mv_min(3%)        # 经营现金流口径 FCF 代理, 见 4.5 D4 (0.3.2)
F5: total_liabilities(s, latest_rpt) / total_assets(s, latest_rpt) < debt_ratio_max(60%)  # 最新已披露报告期, ann<=T-1
U5 = U4 ∩ F1 ∩ F2 ∩ F3 ∩ F4 ∩ F5
```

**Step 4 — 回购强度排序 + 等权**:
```
intensity(s) = Σ_{e ∈ events(s)} e.buy_back_value / S_VAL_MV(s, T-1)    # 窗口内累计注销回购实际金额 / 当前总市值
portfolio = top_n_by(U5, intensity, n=30)        # 降序; |U5| < 30 时全取
weight(s) = 1 / |portfolio|                       # 等权
|U5| = 0 → 全仓现金 (空仓月)
```

**Step 5 — 覆盖率监控** (structural_model_coverage_trap 经验, 强制):
每个截面记录 |U0|→|U1|→|U2|→|U3|→|U4|→|U5| 漏斗家数; |U5| < 2×top_n 记 WARN, |U5| < top_n 记 SHORTFALL, 汇总进 BACKTEST_REPORT。

### 4.2 时间对齐声明 (PIT 安全)

| 数据 | 截面 | PIT 机制 |
|---|---|---|
| 回购事件 | 公告日 `date` <= T-1 | 事件 matrix ann_date=公告日; `write_off_date`/`buy_back_end_date` 不用作信号时点 (滞后且部分缺失) |
| 财务 (CFO/资产/负债) | ann_date <= T-1 | ricequant fin **ALL 表** matrix, MultiIndex(ann_date, biz_date), MatrixAdapter T 切片自动 (ann<=T-1 + groupby biz last) |
| 估值 (PE/PB) / 市值 / FCF代理 | T-1 日值 | 日频快照 matrix, ann==biz=tradingday |
| universe 成员 / ST / 停牌 / 上市日 | T-1 日值 | 日频 flag matrix |
| 撮合价格 | T 日 close | rqalpha event loop 物理隔离, 信号不触碰 T 日数据 |

### 4.3 调仓时点 + 买卖方向

- **调仓日判定**: handle_bar(T) 内自判 — 交易日历中 T 的下一交易日月份 ≠ T 月份 ⇒ T 为月末调仓日 (不依赖 mod_scheduler)
- **执行**: T 日 close 撮合 (rqalpha 默认 current bar close)。月频低换手, 执行时序敏感性低 (经验池 execution_timing_sensitivity: 时序敏感是高频薄利策略的命门, 月频策略不在此列)
- **买卖方向**: 纯多头, 无做空。先清仓不在 portfolio 中的旧持仓 (order_target_percent(obid, 0)), 再对 portfolio 内按等权目标买入/调整 (order_target_percent(obid, 1/N))
- **涨跌停**: 涨停不买入、跌停不卖出由 BacktestConstraints price_limit 强制 (见 SPEC.6), 信号层不重复处理

### 4.4 代码方向声明 (强制)

| 场景 | SPEC 语义 | 默认行为 | 显式声明 |
|---|---|---|---|
| 回购强度排序 | 强度最大者入选 | pandas rank/sort 升序 | `code: intensity.sort_values(ascending=False).head(top_n)` |
| 持续性计数 | 窗口左开右闭 (T-1-window, T-1] | — | `code: (events['date'] > left) & (events['date'] <= right)` |
| W36Y3 分段 | 3 个连续 12 月段每段≥1 | — | `code: 按 (T-1 回溯 12/24/36 月切段), 每段 count>=1 全部成立` |
| 信号正方向 | 入选即满仓等权 | — | `order_target_percent(obid, 1.0/len(portfolio))`; 未入选 → `order_target_percent(obid, 0)` |
| PE/PB 下界 | 0 < x < 上限 (剔除负值) | 直接 < 上限会放进亏损股 | `code: (pe > 0) & (pe < pe_max)` |
| CFO 年度提取 | Q4 累计值=全年 | 累计值误当单季/TTM | `code: biz_date.month==12 的行即全年 CFO` (cumulative_np_single_quarter_diff 经验) |

### 4.5 语义决策表 (self_designed 关键口径裁决)

| # | 决策点 | 候选方案 | 选定 + 理由 | 标注 |
|---|---|---|---|---|
| D1 | 注销事件判定 (purpose 为自由文本非枚举) | (a) purpose 含"注销"即算; (b) v2 文本强表述规则 (意图层面, date 锚定, 1331 条); (c) **v3 事实口径**: write_off_date≤S 锚定 (注销公告日坐实) + 排除激励对象/限制性股票/业绩承诺 (1375 条); (d) 双确认交集 (835 条, 覆盖过窄); (e) 宽并集 (1871 条, 纯度低) | **(c) v3 事实口径** — write_off_date 语义 = 注销公告日 (空=未完成注销); 注销事实优于意图: 免文本匹配脆弱性 (v2 漏杀美的百亿回购案例, 事实口径美的 3→6 次/京东方 3→5 次), 剔 496 条未坐实样本; 滞后中位 94 天对月频+长窗口可接受 | `[用户决策 2026-06-10]` 年度公司数 (按注销公告年) 2019:95/2020:42/2021:74/2022:136/2023:103/2024:268/2025:307; v2 文本规则留 align 消融对照 |
| D2 | 激励注销二次防线 | (a) 仅语义排除; (b) 语义排除 + buy_back_percent >= 0.5% | **(b)** — 语义排除靠关键词有漏网, 占股本比例门槛是稳健兜底 (激励注销中位数 0.00%, 注销语义事件中位数 ~1.0%)。**★单位陷阱**: 字段存储为小数 (0.0176=1.76%), raw README 注释"(%)"误导, 0.5% 门槛 ⇒ 代码 `>= 0.005` | `[假设]` min_bb_pct=0.5% 可消融 (0.3%/0.5%/1%); **已知边界**: 海螺水泥 2023-11 注销回购 5.0 亿 percent=0.42% 卡门槛下方 → 资料点名案例脱靶, 0.4% 档留消融 |
| D3 | PE 筛选对亏损股的处理 | (a) PE < 20 (负 PE 数学上通过); (b) 0 < PE < 20 | **(b)** — 资料语义是"低估值盈利公司", 负 PE (亏损) 不属于"低估值"; 0<PB<2 同理 (PB<0 为资不抵债) | `[资料]` 引申 |
| D4 | "自由现金流/市值>3%" 数据口径 | (a) 严格 FCF=CFO-Capex (gild fcff, 需建 matrix); (b) **CFO_TTM / S_VAL_MV**; (c) NET_INCR_CASH_CASH_EQU_TTM / S_VAL_MV (legacy 裁决口径) | **(b) CFO_TTM 口径** (0.3.2 翻转) — (c) 实测语义错配: NET_INCR=三表合计, 分红/还债/回购自身均扣减现金净增额, 把大额分红优质公司反向筛除 (W12N1 全A 通过率 15%, 池塌缩至 6-7 家); (b) 贴资料"经营现金流稳健"叙事, 池恢复 16-28 家, 复用 F3 已加载 whf_cfo_ttm 零额外数据 | `[用户决策 2026-06-10]` legacy (c) 口径适用其原场景 (估值残差因子), 不适用现金流充沛性门槛 — 经验记录; 阈值仍 3% |
| D5 | "经营现金流连续3年为正"口径 | (a) CFO_TTM 在 S/S-12M/S-24M 三时点 >0 (whf_cfo_ttm); (b) 最近 3 个已披露完整财年年报 CFO >0 (ricequant ALL 表) | **(a) TTM 三时点** (0.3.1 翻转) — (b) 年报口径撞平台性能墙: 双 index matrix 保留 ann_date 的唯一合规入口 get_matrix(T) 逐截面 14.7s×78≈19min 且 CP/backtest 各付一次; (a) load_state_panel 秒级, 语义更严 (36 个月滚动连续为正 ⊇ 3 财年为正); whf last-revision 口径修订案例可见性滞后 — 方向保守 (滞后非前视), CFO 修订率 <5% 可接受 | `[用户决策 2026-06-10]` 平台改进项: get_matrix 缺 keep_ann 批量读, 留 experience 记录 |
| D6 | "历史回购完成率>80%" (资料硬指标之一) | (a) 计划级完成率 (完成金额/预案下限); (b) 公司级聚合完成率; (c) r1 不实现 + r2 接入聚源 | **(c)** — 多源深度盘点 (2026-06-10): 本地唯一回购源 ricequant 预案行仅 341/15585 条且无计划 ID, 计划级关联不可行; gild/wind/ifind/gogoal/mkt 本地均无回购专题表。**源端可行路径**: 聚源 LC_SharesRepurchase 专题表 (源端推断存在, 聚源事件类表预案+实施双行设计) — 需 `/auto-data:gild` browse 确认 + 用户授权网络人工搬运 (1-2 天)。r1 信号源已限定"实施完成+实际金额"内生体现落地诚意; r2 接入聚源后可补 F6 完成率过滤 | `[数据限制+r2路径]` 回测汇报时由用户决策是否启动 gild 接入 |
| D7 | 回购强度分母 | (a) 事件时点市值; (b) T-1 当前市值 | **(b)** — 排序语义是"当前每单位市值对应的历史注销力度", 与 F4 同用 S_VAL_MV(T-1) 总市值口径 (stock_hot_market_denominator 经验: 分母 universe/口径必须显式审计 — 此处为全市场总市值快照, 非流通市值, 非裁剪池) | `[假设]` |
| D8 | 全A池基准 | (a) 万得全A 881001.WI (用户提名); (b) 中证全指 000985.XSHG | **(b)** — 881001.WI 本地 ricequant 指数行情 matrix 不含 (wind 私有指数); 000985 覆盖沪深全部满足"全市场基准"语义, 编制思路同类 | `[数据源替代]` 见 5.4, 确认门控待用户裁决 |
| D9 | 回购事件权威数据源 (三源对账后) | (a) 米筐 cn_cs_buy_back (v3 现状); (b) Wind ASHARESTOCKREPO (事件流结构最优); (c) **聚源 LC_Buyback** | **(c) 聚源** — (b) Wind 落地库断更 (水位 2025-01-25, 不再采购) 出局; 巨潮金标准全生命周期对账 (002001/000925): 聚源 WriteOffPublDate=注销完成公告日 (真 ann, 消除米筐 write_off_date≈登记日 1-2 天可见性歧义), ChangeRegDate=注销登记日 (真 biz, 三源唯一), buyback_money=实际金额 (精确到分), 结构化目的码替代文本匹配; 两源匹配事件同日率 96.3%/金额一致率 94.6%, 切换不变信号语义; 米筐 2026 回填滞后 (徐工案例) | `[用户决策 2026-06-12]` D1 升级 v4; 米筐口径降级 align 对照; matrix=gild_cn_eq_stock_buyback_event |
| D9b | H/B 股外币回购处理 (D9 补充) | (a) 剔除 (纯 A 股人民币口径); (b) 计数纳入+金额不计; (c) **全纳入+历史汇率折算** | **(c)** — 外币注销 (中石化/中远海 H 股, 张裕/南玻 B 股, 47 事件) 对 A 股股东的股本收缩增厚真实; 剔除曾致 CSI300 超额 +24pp→+9pp (中石化 2022 事件出池); 折算在 builder 层统一完成 (buyback_money_cny: HKD 米筐 get_exchange_rate 中间价 2014 起 / USD ifind EDB 2011 起, as-of 注销公告日), 信号层零汇率逻辑; 2014 前 6 笔用最早可得汇率 (均在回测窗口外) | `[用户决策 2026-06-12]` 新增 raw 数据集 ricequant cn_fx_exchange_rate; CSI300 子策略横评维持现状, 照实陈述小样本风险 |

### 4.X 前视清单 (≥3 条)

1. **回购事件可见性**: 事件按公告日 `date` <= T-1 计入; 禁止用 `write_off_date` (注销完成日, 滞后数月且部分缺失) 或 `buy_back_end_date` 作为信号时点; `announcement_dt` 与 `date` 有细微差异, 统一用 `date` (matrix ann_date)
2. **财务 ALL 表 PIT**: CFO/资产/负债用 ricequant fin **ALL 表** matrix (保留全部历史发布版本, ann_date=实际发布日); 严禁改用 MRQ 口径 (mrq_vs_all_ann_date 经验: MRQ 的 info_date 是最终修订日, 可见性系统性滞后 1-2 年)
3. **信号/撮合隔离**: 信号一律 T-1 截面, T 日仅撮合; 月末 T close 调仓时不读取 T 日估值/财务/事件数据
4. **universe 成员 PIT**: 池成员/ST/停牌取 T-1 日 flag; CSI800 派生 = 逐日 member 并集 (000300 ∪ 000905), 不使用最新成分回溯
5. **CFO 年度判断**: 仅用 ann_date <= T-1 已披露的年报; 不足 3 个已披露财年 → 不通过 F3 (不前借未披露年报)
6. **子策略隔离**: 9 个子策略信号互不依赖, 无共享状态 → 无跨策略信息泄露

---

## 9 回测区间与预期

### 9.1 区间

- 起止时间: 2020-01-01 ~ 2026-06-08
- 初始资金: 10,000,000 元
- 基准: 000985.XSHG (主策略 W24N2_ALLA; 子策略各自覆盖, backtest 阶段显式传 run(benchmark=...))
- **start_date**: 2020-01-01 `[用户决策]` ("区间可以是20年至今" 解读为 2020 年起; 回购注销事件 2018 年末才放量, 2020 起样本充分; 已与用户二次确认)
- **end_date**: 2026-06-08 (数据最新水位)
- **initial_cash**: 10,000,000 元 `[假设]`
- **benchmark**: 按子策略 universe — ALLA→`000985.XSHG` (替代万得全A, D8, 用户已确认) / CSI800→`000906.XSHG` / CSI300→`000300.XSHG`

### 9.2 预期 (合理性区间, 自研无锚点 — 异常检测基线)

| 指标 | 合理区间 | 异常线 (触发 align full 4 层归因) |
|---|---|---|
| 年化收益 | 0% ~ 25% | > 40% 或 < -15% → 查前视/方向反转 |
| 相对基准年化超额 | -5pp ~ +15pp | > +25pp → 查前视 |
| Sharpe | 0.2 ~ 1.5 | > 2.5 → 查前视/数据泄露 |
| 最大回撤 | -15% ~ -45% | < -60% → 查信号失效/空仓逻辑 bug |
| 单边年换手 | 50% ~ 400% | > 600% → 查信号抖动 (事件池应是慢变量) |
| 平均持仓数 | 10 ~ 30 | 长期 < 5 → 覆盖率断崖, 查 Step5 漏斗 |
| 空仓月占比 | 0% ~ 15% (2020-2021 早期可偏高) | > 30% → 持续口径过严 |

**预期排序假设** (供 align 比对, 非硬锚点): 资料叙事下 W24N2/W36Y3 (持续性强) 风险调整后收益应优于 W12N1 (单次事件); 全A 池超额空间大于 CSI300 池 (小票回购信号弹性更大, 但波动也更大)。

### 9.3 中间锚点

自研策略无研报锚点 — 锚点对账不适用 (来源类型 self_designed)。替代验证: (1) 子策略间排序与 9.2 预期排序假设的一致性; (2) 信号漏斗家数时序与 A 股回购放量节奏 (2020 低→2024-2025 高) 的业务一致性; (3) 知名案例 spot check — 美的集团 (000333.XSHE)、格力电器 (000651.XSHE)、海螺水泥 (600585.XSHG) 在 2024-2026 截面应出现在全A池候选中 (资料点名案例, 若全程缺席需排查 D1 语义过滤误杀)。

---

## 5 数据合约

### 5.1 universe + 数据源

- **universe**: 全A (all_market_member) / CSI800 (000300∪000905 member 并集派生) / CSI300 (000300 member); 信号层自管 universe, run() 不传 universe 参数 (策略覆盖全市场行情, 持仓仅 top 30)
- **数据源**: gild (回购事件 — D9 权威生产源 + 估值 PE/PB) + ricequant (财务/行情/universe) + wind (市值/FCF代理 — s_val_mv 同步正常至今; ★仅 ASHARESTOCKREPO 回购专题表断更 2025-01, 已由 D9 切聚源) 混合; 全部经 `.data/matrix/` 消费, 无 raw 直读

### 5.2 字段映射 (matrix → 信号计算 / rqalpha 字段)


> ⚠ **上游 matrix 已删除 (2026-09-18)**: `whf_cn_eq_stock_profit_1d_cfo_ttm`, `wind_cn_eq_stock_valinfo_1d_net_incr_cash_cash_equ_ttm`, `wind_cn_eq_stock_valinfo_1d_s_val_mv`
> 这些 matrix 原本建自上一代 wind raw (`wind_legacy`), 那份 raw 已退役删除, matrix 类与产物
> 一并移除。**需要这些数据就基于新的 wind 原表镜像 (`.data/raw/wind/`, 90 张表) 重建 matrix**
> —— 不要直接复用旧名字, 旧口径的列轴本身是错的 (旧 raw 在导出时做过 WHERE 裁剪)。
> 重建方法见 `matrix/README.md` 与 `agent/skills/data/wind/SKILL.md`。
| 信号用途 | matrix unique_name | 字段语义 | 状态 |
|---|---|---|---|
| 回购事件 (D9 聚源权威源) | `gild_cn_eq_stock_buyback_event` | 计划级长表 (快照渐进补全); write_off_publ_date=注销完成公告日(ann 锚点) / buyback_purpose 结构化码 / buyback_money 实际金额(元) / percentage 小数 / currency_unit / event_procedure | ✓ 在位 (1999~2026, 16364 行) |
| ~~回购事件 (米筐, v3 旧源)~~ | `ricequant_cn_eq_stock_buy_back_event` | 文本 purpose 无结构化码; write_off_date 2026 回填滞后 | 降级 align 对照 (D9) |
| PE (TTM) | `gild_cn_eq_stock_valuation_1d_pe` | 聚源 LC_DIndicesForValuation.PE, 滚动市盈率, 日频 ann==biz | ✓ 在位 (1991~2026) |
| PB | `gild_cn_eq_stock_valuation_1d_pb` | 聚源滚动市净率, 日频 | ✓ 在位 (1991~2026) |
| CFO TTM (F3 三时点) | `whf_cn_eq_stock_profit_1d_cfo_ttm` | factor-derived TTM (上游 ricequant ALL 表), PIT MultiIndex; last-revision 口径 (修订滞后保守); load_state_panel 三时点截面 | ✓ 在位 (2005~2026) |
| 总负债 / 总资产 | `ricequant_cn_eq_stock_fin_bs_all_total_liabilities` + `..._total_assets` | ALL 表 PIT, 比率 prepare 内派生 | ✓ 在位 (2005~2026) |
| FCF 代理 (F4, 0.3.2 起) | `whf_cn_eq_stock_profit_1d_cfo_ttm` (复用 F3) / 分母 `wind_cn_eq_stock_valinfo_1d_s_val_mv` | CFO_TTM/总市值; 原 NET_INCR_CASH 口径弃用 (D4 错配证据) | ✓ 在位 |
| 总市值 | `wind_cn_eq_stock_valinfo_1d_s_val_mv` | Wind S_VAL_MV 总市值 (万元口径, prepare 内与 FCF 代理同源相除, 比率无单位问题; 强度分母换算见 construct) | ✓ 在位 |
| 全A成员 | `ricequant_cn_eq_stock_universe_1d_all_market_member` | 日频 flag | ✓ 在位 |
| 沪深300成员 | `ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member` | 日频 flag | ✓ 在位 |
| 中证500成员 | `ricequant_cn_eq_stock_universe_1d_index_000905_xshg_member` | 日频 flag (CSI800 = 300∪500 并集) | ✓ 在位 |
| ST | `ricequant_cn_cs_st` | 稀疏 flag, 1=ST | ✓ 在位 (2005~) |
| 停牌 | `ricequant_cn_eq_stock_quote_1d_suspended` | 稀疏 flag, 1=停牌 | ✓ 在位 (2000~) |
| 上市日期 | `ricequant_cn_cs_basicinfo_listed_date` | 静态快照 (仅用于"上市满180天"过滤, 历史截面过滤靠 member matrix 兜底) | ✓ 在位 |
| rqalpha 行情 (open/close/high/low/volume/...) | `ricequant_cn_eq_stock_quote_1d_*` (MatrixDataSource stock_fields 默认映射) | 不复权 OHLCV + prev_close, 分红送转由约束事件流处理 | ✓ 在位 (2000~) |
| 基准指数行情 | `ricequant_cn_eq_index_quote_1d_close` | 指数收盘点位 (000985/000906/000300 已验证在列) | ✓ 在位 (watermark 滞后 1 日, 回测前 update) |
| 涨跌停价 | `ricequant_cn_eq_stock_quote_1d_limit_up` + `..._limit_down` | 价格约束 matrix | ✓ 在位 |
| 分红事件流 | `ricequant_cn_eq_stock_dividend_event` | rqalpha get_dividend 逐笔事件 (除息日现金入账) | **[缺]** → 缺口表 5.5 (registry 已有契约, 回放重建) |
| 送转事件流 | `ricequant_cn_eq_stock_split_event` | rqalpha 拆股日持仓调整 | **[缺]** → 缺口表 5.5 (registry 已有契约, 回放重建) |

### 5.3 字段语义交叉验证记录

- `cn_cs_buy_back` raw README 已读: 主键 (secu_code, date, procedure), date=公告日, purpose 自由文本, 预案行 buy_back_value 为 NaN — 信号仅用"实施完成"行, 金额字段已填充 ✓
- raw 实测枚举: procedure 8 值 (实施完成 14546 / 决案 358 / 预案 341 / 实施中 249 / 未实施终止 42 / 否决 22 / 意向 19 / 提前终止 8); purpose 为公告原文长文本, 含激励注销/业绩承诺回购/市值管理多语义 → D1v2/D2 双重过滤 ✓
- **事件 matrix 实测验证 (Task C 等效, 2026-06-10)**: `ricequant_cn_eq_stock_buy_back_event` 建成 (15585 行); **D1v3 事实口径** (write_off_date 坐实 + 非激励 + 非业绩承诺 + percent≥0.5%) 过滤后 **1375 条**有效注销事件; spot check — 美的 000333.SZ 6 次 (2019-01~2025-12, 含 2025 百亿注销) ✓ / 格力 4 次 ✓ / 京东方 5 次 ✓ / 顺丰 2 次 ✓ (资料反例公司, 将由四硬指标剔除) / 海螺 0 次 (2023-11 注销 5.0 亿 percent=0.42% 卡 D2 门槛, 边界案例留消融) ⚠; `write_off_date` 滞后 `date` 中位 94 天 / 90 分位 448 天, 无负滞后 (时序一致 ✓)
- **buy_back_percent 单位陷阱**: 字段为小数 (0.0176=1.76%), raw README "(%)"注释有误 → 代码门槛 `>= 0.005`; 已回写 raw 已知限制
- **wind valinfo 同表异单位陷阱 (实测 2026-06-10)**: `s_val_mv` 为**万元**口径 (茅台 1.853e8), `net_incr_cash_cash_equ_ttm` 为**元**口径 (茅台 1.778e10) → FCF 比率 = `ni / (mv × 1e4)`; 回购强度 = `buy_back_value(元) / (s_val_mv × 1e4)`
- **symbol 格式双轨 (实测)**: 宽表 panel 列名为 rqalpha 格式 (`.XSHE/.XSHG`), 事件长表 symbol 为 Wind 格式 (`.SZ/.SH`) → 信号层 join 前做后缀映射 (SZ→XSHE / SH→XSHG)
- `gild_cn_eq_stock_valuation_1d_pe` .md 已读: TTM 滚动口径, ann==biz=tradingday ✓ (盘点 subagent 复核)
- `ricequant_cn_eq_stock_fin_cf_all_*` .md 已读: ALL 表, ann=info_date, biz=季末, 季度累计口径 ✓
- `wind_cn_eq_stock_valinfo_1d_net_incr_cash_cash_equ_ttm` 为 legacy 库裁决同款字段 ✓
- `ricequant_cn_eq_index_quote_1d_close` .md 已读: 2005~2026, 实测含 000985/000906/000300 列 ✓
- 回购事件 matrix 建成后需补 Task C 样本验证: 美的 000333.XSHE 2024-2026 应有"注销减资"完成事件; 任一激励注销案例应被 D1/D2 排除

### 5.4 数据源切换对照表

| 信号 | 用户/资料预期源 | 实际源 | 语义差异 | 影响评估 |
|---|---|---|---|---|
| 全A基准 | 万得全A (881001.WI) | 中证全指 `000985.XSHG` | 881001 含 ST/次新全样本, 000985 剔除 ST 且新股满 3 个月入样 | 基准略偏强 (剔 ST), 超额口径保守 — 可接受, 待用户确认 D8 |
| FCF | 严格 FCF (CFO-Capex) | Wind NET_INCR_CASH_CASH_EQU_TTM | 含投资+筹资现金流净额 (借款增加现金也计入) | 筛选偏宽, 沿 legacy 库裁决口径 `[用户决策]`; 若 align 发现 F4 失真可消融严格口径 |
| 完成率>80% | 资料硬指标 | 不实现 (D6) | 预案-完成无法关联 | "实施完成+实际金额"内生体现落地诚意 |

### 5.5 数据缺口表 (路由 /auto-data:matrix)

| matrix | 缺口类型 | 补齐路径 | 阻塞 |
|---|---|---|---|
| `ricequant_cn_eq_stock_buy_back_event` | 全新构建 | raw `cn_cs_buy_back` 已在位 (2005~2026) → `raw_to_matrix.convert()` OTV 事件流, ann_date=date, 保留 procedure/purpose/buy_back_value/buy_back_percent/value_floor/value_ceiling 列 | construct 前必须完成 |
| `ricequant_cn_eq_stock_dividend_event` | 重建 (registry 契约 `dividend_event_stream` 在位) | `python -m quant_core.data.matrix build --from-registry ricequant_cn_eq_stock_dividend_event` | backtest 前必须完成 |
| `ricequant_cn_eq_stock_split_event` | 重建 (registry 契约 `ricequant_split_event_stream` 在位) | 同上 `--from-registry ricequant_cn_eq_stock_split_event` | backtest 前必须完成 |
| `ricequant_cn_eq_index_quote_1d_close` | watermark 滞后 1 日 | `python -m quant_core.data.matrix build --from-registry ricequant_cn_eq_index_quote_1d_close --force` | backtest 前刷新 |

---

## 6 回测约束声明

**目标模式**: `realistic` (生产推荐), 各子项如下。

### 6.1 价格约束 (PriceLimitConfig)

- mode: `matrix`
- limit_up_field: `ricequant_cn_eq_stock_quote_1d_limit_up`
- limit_down_field: `ricequant_cn_eq_stock_quote_1d_limit_down`
- 语义: 涨停禁买 / 跌停禁卖 `[资料]` 风格策略通用纪律
- 不开启偏差: 月末调仓撞涨跌停的成交假设失真, 小票影响大 (全A池含小票), 估计 ±1-2pp/年

### 6.2 撮合约束 (SuspensionConfig + volume_limit_pct + slippage_bps)

- suspension.mode: `matrix`, field: `ricequant_cn_eq_stock_quote_1d_suspended` (停牌禁交易; 信号层 Step0 已剔停牌, 双保险)
- volume_limit_pct: `0.10` `[假设]` (单笔不超当日成交量 10%, 千万级资金对中大盘影响小)
- slippage_bps: `0` `[假设]` (月频低换手, 滑点留给 commission 口径吸收)
- 不开启偏差: 停牌股虚假成交 → NAV 虚高; 体量限制不开对小票回测乐观偏差 <1pp/年 (30 只等权单票仓位 3.3%)

### 6.3 universe 过滤 (STConfig + DelistConfig)

- st.mode: `matrix`, field: `ricequant_cn_cs_st` (信号层 Step0 已剔, 引擎层双保险)
- delist.mode: `off` — 退市股处理依赖信号层: 持仓股若停牌/ST 化将在次月调仓被剔除; 残余风险: 持仓期内突发退市的清算价偏差
- 不开启 delist 偏差: 2020+ 退市常态化, 持仓 30 只低估值现金流过滤后退市概率低, 估计 <0.5pp/年

### 6.4 分红 / 拆股 (DividendConfig + SplitConfig)

- dividend.mode: `matrix`, matrix_name: `ricequant_cn_eq_stock_dividend_event`
- split.mode: `matrix`, matrix_name: `ricequant_cn_eq_stock_split_event`
- **强制开启**: 本策略标的池为高分红特征 (低估值+高现金流+回购替代分红叙事), rqalpha NAV 基于不复权价×股数, 关闭将系统性低估 NAV

> [历史经验] **[分红送转 NAV 偏差]** — DividendConfig/SplitConfig=off 对高分红组合年化 -4.57pp (分红 -2.24pp + 送转 -2.33pp, garp 实测)
> 来源: rqalpha_dividend_split_nav_bias | 类别: 失败经验
> 应用: 本策略 dividend/split 均 matrix 模式, 6.4 不可降级

### 6.5 commission 设置

- commission_multiplier: `1.0` `[假设]`
- 口径: rqalpha 基础佣金 0.08%/side + 印花税 (卖出); 资料无费率要求, 取交易所默认口径
- 偏差方向: 若实际佣金更低 (机构万二), 回测成本偏保守 → 收益偏低估, 可接受

### 6.6 extra_mods (rqalpha mod 覆盖)

```python
extra_mods = {}
```

- 无 — 印花税 PIT 政策时变 (2023-08 减半) 暂不启用 `pit_tax`, 全程现行税率, 偏差 <0.3pp/年, 标注备查 `[假设]`

---

## 7 rqalpha 集成细节

### 7.1 策略类骨架 (StrategyBase 子类)

```python
from quant_core.strategy.strategy_base import StrategyBase

class Strategy(StrategyBase):
    """主策略 W24N2_ALLA: 24月窗口≥2次注销回购 / 全A池 / Top30 等权月调"""
    strategy_code = "PERSISTENT_BUYBACK_CANCEL_V1"
    strategy_name = "持续注销回购质量选股"
    author = "panyue"
    version = "0.1.0"
    description = "注销型回购事件池+四硬指标过滤+回购强度Top30等权月调"
    tags = {"category": "active", "horizon": "M", "asset": "stock", "turnover": "mid"}

    # 子策略超参 (子类覆盖)
    WINDOW_MONTHS = 24
    MIN_EVENTS = 2          # int 或 "Y3" (36月三段各≥1)
    UNIVERSE_POOL = "ALLA"  # ALLA / CSI800 / CSI300

    def prepare(self):
        # 一次性预载全部信号 matrix (MatrixAdapter), 预计算 {月末调仓日 T: 目标持仓列表} 查找表
        # 每个 T 的信号仅用 ann_date <= T-1 数据 (PIT), 见 SPEC.4.1 Step0-5
        # 同时落每截面漏斗家数 → self._funnel_log (backtest 报告用)
        ...

    def init(self, context):
        context.target_map = self._target_map      # prepare 产物
        context.rebal_dates = self._rebal_dates
        ...

    def handle_bar(self, context, bar_dict):
        # 月末判定: 当日 ∈ rebal_dates → 先清仓未入选旧持仓, 再 order_target_percent 等权
        ...
```

### 7.2 handle_bar 频率

- `1d` (MatrixDataSource 仅支持 1d); 不用 history_bars (信号在 prepare 内预计算, handle_bar 零数据拉取)

### 7.3 调仓时点

- 方案 B (推荐): handle_bar 内自判月末 — prepare 阶段用交易日历预生成 rebal_dates 集合, handle_bar 查集合; 不依赖 mod_scheduler

### 7.4 下单方式

- `order_target_percent(obid, weight)` — 等权目标仓位语义直配; 先对移出股票 order_target_percent(obid, 0), 再对入选股票 order_target_percent(obid, 1/N); 空仓月全部清零
- 现金缓冲: 等权权重合计 ≤ 0.98, 预留 2% 现金应对费用 `[假设]`

### 7.5 RQAlphaPlusRunner.run() 参数清单

| 参数 | 值 |
|---|---|
| strategy | Strategy() (9 子策略各自实例) |
| start_date | 2020-01-01 |
| end_date | 2026-06-08 |
| initial_cash | 10,000,000 |
| benchmark | 子策略对应: 000985.XSHG / 000906.XSHG / 000300.XSHG |
| frequency | 1d |
| universe | None (信号自管, 行情走全市场 bundle) |
| stock_fields | MatrixDataSource 默认映射 (open/close/high/low/volume/total_turnover/prev_close + limit_up/limit_down) |
| index_fields | close (基准 NAV 用) |
| constraints | BacktestConstraints(price_limit=matrix, suspension=matrix, st=matrix, delist=off, dividend=matrix, split=matrix, volume_limit_pct=0.10, slippage_bps=0) — 见 SPEC.6 |
| commission_multiplier | 1.0 |
| extra_mods | {} |
| log_level | warning |
| plot | False |

### 7.6 context 状态字段

- rqalpha 注入: `context.portfolio` (持仓/现金) / `context.now` (当前 bar 时间) / `context.run_info`
- 自定义 (init 写入): `context.target_map` (dict[date, list[obid]]) / `context.rebal_dates` (set[date]) / `context.funnel_log` (漏斗家数记录)

---

## 8 策略集声明 (9 子策略网格)

单 strategy.py 内 9 个 Strategy 类 (持续口径 × universe 网格), 主类 `Strategy` = W24N2_ALLA:

| 标识符 | 类名 | strategy_code | window | min_events | universe | benchmark | 备注 |
|---|---|---|---|---|---|---|---|
| w24n2_alla | `Strategy` | PERSISTENT_BUYBACK_CANCEL_V1 | 24 | 2 | ALLA | 000985.XSHG | **主策略** |
| w12n1_alla | `StrategyW12N1ALLA` | PBC_W12N1_ALLA_V1 | 12 | 1 | ALLA | 000985.XSHG | |
| w36y3_alla | `StrategyW36Y3ALLA` | PBC_W36Y3_ALLA_V1 | 36 | Y3 | ALLA | 000985.XSHG | |
| w24n2_csi800 | `StrategyW24N2CSI800` | PBC_W24N2_CSI800_V1 | 24 | 2 | CSI800 | 000906.XSHG | |
| w12n1_csi800 | `StrategyW12N1CSI800` | PBC_W12N1_CSI800_V1 | 12 | 1 | CSI800 | 000906.XSHG | |
| w36y3_csi800 | `StrategyW36Y3CSI800` | PBC_W36Y3_CSI800_V1 | 36 | Y3 | CSI800 | 000906.XSHG | |
| w24n2_csi300 | `StrategyW24N2CSI300` | PBC_W24N2_CSI300_V1 | 24 | 2 | CSI300 | 000300.XSHG | |
| w12n1_csi300 | `StrategyW12N1CSI300` | PBC_W12N1_CSI300_V1 | 12 | 1 | CSI300 | 000300.XSHG | |
| w36y3_csi300 | `StrategyW36Y3CSI300` | PBC_W36Y3_CSI300_V1 | 36 | Y3 | CSI300 | 000300.XSHG | |

- 共享: author / 信号管线 / 硬指标参数 / top_n=30 / 回测区间 / 约束配置; 仅 window / min_events / universe / benchmark 不同
- 各 strategy_code 全局唯一; 回测产物落 `rounds/r{N}/strategies/{STRATEGY_CODE}/`
- CSI300 池预期覆盖率最紧 (300 只 ∩ 回购池 ∩ 4 硬指标), |U5| 常态 < 30 — 全取不凑数, Step5 SHORTFALL 记录

---

## 10 前视偏差清单

- [x] **调仓时点 / 信号日定义**: 信号日 = T-1 (月末调仓日 T 的前一交易日), 信号仅用 ann_date <= T-1 的数据; T 日仅撮合 (close 价), 不读取 T 日估值/财务/事件数据 — 信号/撮合物理隔离
- [x] **回购事件可见性 (v4 聚源口径, D9)**: 事件按 `write_off_publ_date` <= S 计入; ★巨潮金标准对账 (2026-06-12, 002001/000925): WriteOffPublDate = **注销完成公告日** (真 ann), ChangeRegDate = 注销登记日 (真 biz, 中位早公告 0~4 天) — v3 米筐口径 1-2 天边缘可见性歧义在聚源下消除 (公告日锚定天然可见); ★禁止用快照 `notna()` 判断当时点状态 (快照含未来回填, 必须 `<= S`); ★快照表终态字段纪律: buyback_purpose/event_procedure/buyback_money 为终态值, 仅在 write_off_publ_date 锚定下 PIT 安全, 以 first_publ_date 锚定+终态字段过滤=结构性前视 (米筐 INT 双重前视教训, 见因子 SPEC r5 审计); 金额 buyback_money 在更早的回购完毕公告 (中位早 ~52 天) 已公开, 无金额前视
- [x] **财务 ALL 表 PIT**: CFO/资产/负债用 ricequant fin **ALL 表** matrix (保留全部历史发布版本, ann_date=实际发布日); 严禁改用 MRQ/last-revision 口径 (mrq_vs_all_ann_date 经验: 可见性系统性滞后 1-2 年)
- [x] **T+1 持仓时序**: rqalpha 股票默认 T+1 (当日买入次日才可卖出); 月频调仓两次调仓间隔 ≥ 15 交易日, T+1 约束不构成实际限制, 但禁止在同一 handle_bar 内对同一标的先买后卖
- [x] **universe 成员 PIT**: 池成员/ST/停牌取 T-1 日 flag; CSI800 派生 = 逐日 member 并集 (000300 ∪ 000905), 不使用最新成分回溯历史
- [x] **CFO TTM 三时点 PIT**: F3 用 load_state_panel 在 S/S-12M/S-24M 三截面取"当时可见"的 CFO_TTM (ann<=各截面); 任一时点缺值 → 不通过 F3, 不前借未披露数据; whf matrix last-revision 滞后为保守方向 (漏看非偷看)
- [x] **未来收益对齐**: 本策略无预测标签训练环节, 不存在 returns.shift 类对齐风险; 回购强度仅用历史已完成事件金额
- [x] **子策略隔离**: 9 个子策略信号互不依赖, 无共享状态 → 无跨策略信息泄露; prepare 预计算查表模式下 handle_bar 零实时数据拉取

---

## 历史经验

| 标签 | 类别 | 注入位置 | 应用 |
|---|---|---|---|
| mrq_vs_all_ann_date | 失败经验 (critical) | 4.X 前视清单 #2 / 5.2 | 财务一律 ALL 表 matrix, 禁 MRQ/last-revision 口径 |
| rqalpha_dividend_split_nav_bias | 失败经验 (high) | 6.4 | dividend/split 强制 matrix 模式 (高分红池 -4.57pp 教训) |
| structural_model_coverage_trap | 失败经验 (high) | 2 / 4.1 Step5 / 8 | 漏斗家数逐截面监控, 交集断崖预警 |
| cumulative_np_single_quarter_diff | 失败经验 (medium) | 4.4 / 4.5 D5 | CFO 季度累计值取 Q4 行=全年, 不误当单季/TTM |
| stock_hot_market_denominator | 失败经验 (high) | 4.5 D7 | 强度/FCF 分母统一 S_VAL_MV 全市场总市值快照, 显式审计口径 |
| execution_timing_sensitivity | 失败经验 | 4.3 | 月频低换手不在执行时序敏感域, current bar close 撮合可接受 |
| growth_rate_ambiguity_diff_vs_ratio | 理论经验 | — (未注入) | 本策略无增速类指标, 不适用 |
| diagnosis_priority_chain | 理论经验 | — (留 align 阶段) | 回测偏差归因时先排大 (数据/方向) 后排小 (参数) |

> 检索记录: ExperienceStore(pipeline=auto-strategy-replicate) phase=spec, 命中 8 条, 注入 6 条, 排除 2 条 (弱相关)。
