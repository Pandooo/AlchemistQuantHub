---
name: align
description: 策略对齐与锚点审计。对比 SPEC / 代码 / backtest 产物 与原始研究报告的差距 — 结果差距审查 (锚点对齐 + per-anchor 偏差审计意见) + SPEC 审计 (参数/实现/拟合) + 引擎合规 + 经验启示。触发词：/auto-strategy-replicate:align、对齐对比、研报对比、锚点对齐
argument-hint: [strategy_name] [--mode spec-only|full] [--round rN]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion, Agent]
phase: null                                # 非固定阶段, 条件触发
depends-on:
  - "原始研究报告 (SPEC 含 ## 来源 章节)"
  - "full 模式额外: rounds/r{N}/strategies/ 已由 backtest 产出"
produces: ["ALIGN_REPORT.md (含锚点对账表 + per-anchor 审计意见)"]
next: /auto-strategy-replicate:standard | /auto-strategy-replicate:experience | /auto-strategy-replicate:construct
skip-allowed: true                          # 无原始报告时自动跳过
---

# /auto-strategy-replicate:align — 对齐对比与锚点审计

> **定位**: 复现研报场景下, 把 SPEC / 代码 / backtest 产物与原研报做系统化对齐, 产 per-anchor 偏差审计意见.
> **适用**: SPEC 来源类型 = `research_replication` (含 `## 来源` 章节).
> **不适用**: 自研策略 (`self_designed` / `tool_framework`) / 缺原始研究报告 (自动跳过).
> **执行顺序** (full 模式): 先做结果差距审查 (§3) → 再做 SPEC 审计 (§4) → 引擎合规 (§5) → 经验启示 (§6). 由实际偏差倒推审计方向, 比反过来更高效.

---

## §1 前置条件

1. `strategy/research/{user}/{cat}/{name}/SPEC.md` 存在, 含 `## 来源` 章节 (报告标题 / 作者 / 地址 / 关键摘录)
2. 无来源引用 → 报告 "align 不适用", 终止
3. **full 模式额外要求**:
   - `rounds/r{N}/_metadata.json.phases.backtest = "done"` (backtest 已完成)
   - `rounds/r{N}/strategies/{STRATEGY_CODE}/summary.json` 至少 1 个存在 (锚点对齐源数据)
   - `rounds/r{N}/strategies/{STRATEGY_CODE}/statistic_all.csv` 至少 1 个存在 (核心指标源)
   - `rounds/r{N}/BACKTEST_REPORT.md` 存在 (round 顶层汇总)
   - 可选: `rounds/r{N}/strategies/{STRATEGY_CODE}/statistic_by_year.csv` (分年度锚点)

---

## §2 运行模式

| 模式 | 触发时机 | 执行范围 | 输出位置 |
|------|---------|---------|---------|
| `spec-only` | spec 之后 | §4 SPEC 审计 (跳过 §3 / §5 / §6) | `strategy/research/{user}/{cat}/{name}/ALIGN_REPORT.md` |
| `full` | backtest 之后 | §3 → §4 → §5 → §6 全链路 | `strategy/research/{user}/{cat}/{name}/rounds/r{N}/ALIGN_REPORT.md` |

**默认**: 存在 `rounds/r{N}/strategies/` 产物 → `full`; 否则 → `spec-only`. `full` 模式更新 `_metadata.json.phases.align`.

### §2.1 spec-only 增强审计

spec-only 模式按 SPEC 章节 §0-§7 + §FIT 拆分多个独立 `quant-spec-auditor` subagent + **`dependency-report-auditor` subagent (§DEP, 2026-05-27 加)** **并行审计**, 主进程持主报告 + 全部依赖报告 + SPEC + subagent 结果做综合复审. 协议详情见 [[agent/skills/strategy/align/references/reinforced_audit_protocol.md|reinforced_audit_protocol.md]]. full 模式不走 subagent 并行, 沿用线性工作流.

**★ §DEP (2026-05-27 新增) — dependency-report-auditor 专属职责**:
- 追溯 SPEC 每个参数/公式的依赖报告链, 检查是否在 SPEC §1 依赖报告中有原文支撑 (页码/表格/消融实验)
- 特别捕捉错标场景: SPEC 标 `[假设]` / `[借鉴]` / `[经验值]`, **但依赖报告实际有明确消融实验或字面声明** (历史事件: `lambda_orth=1` 错标 [假设], 实际系列91 p12 表4 有 λ=0.1/1/10/100 消融, λ=1 最优)
- 输出 ALIGN_REPORT §4.5 依赖报告链审计章节, 含参数依赖追溯表 + 漏报清单 + 高置信度依赖发现
- 与 quant-spec-auditor 互补: 后者横向比对 SPEC 章节 vs 单一主报告; §DEP 纵向穿透 SPEC 参数 → 依赖报告链 → transitive 来源

---

## §3 结果差距审查 (仅 full 模式)

先做硬数值锚点对账 (§3.1) → 沿数据 → 显性 → 隐含 → 代码链条逐层排查 (§3.2-3.5) → 输出 per-anchor 审计意见 (§3.6). 由实际偏差倒推 §4 SPEC 审计的关注重点.

### §3.1 锚点对齐 (硬数值对账)

**输入源**:

| 来源 | 内容 | 解析方式 |
|---|---|---|
| SPEC.9 预期区间 | 终态指标区间 (sharpe / maxdd / turnover / cum_return / annualized_return) | `spec_diff.py` 正则提取 |
| SPEC.9 中间锚点 | 原文表格嵌入数值 (关键年份累计收益 / 分年度 sharpe / 单期 maxdd / 调仓换手率) | `spec_diff.py` 解析 markdown 表 |
| `rounds/r{N}/strategies/{STRATEGY_CODE}/summary.json` | rqalpha sys_analyser 全字段 (33 项, 含 sharpe / max_drawdown / annualized_returns / turnover ...) | 直接读 JSON |
| `rounds/r{N}/strategies/{STRATEGY_CODE}/statistic_all.csv` | NavFrame 派生 + 关键 summary 字段汇总 (cum_return / sharpe / calmar / annualized / maxdd / turnover / trades) | 直接读 CSV |
| `rounds/r{N}/strategies/{STRATEGY_CODE}/statistic_by_year.csv` (可选) | 分年度 annual_return / volatility / sharpe / max_drawdown | 直接读 CSV |

**判定枚举**: ✅ within / ⬆️ above / ⬇️ below / ❌ flag (方向反 / 严重偏差) / ⚠️ unmatched

#### §3.1.1 终态指标 (自动对账)

走 [[agent/skills/strategy/align/scripts/spec_diff.py|spec_diff.py]] `--round r{N}`:

1. 解析 SPEC.9 预期区间 + 中间锚点中能映射到标准 metric 的锚点
2. 读 `rounds/r{N}/strategies/{STRATEGY_CODE}/statistic_all.csv` + `summary.json`
3. 逐项判定 within / above / below / flag + 偏差幅度 %
4. 落 `rounds/r{N}/ALIGN_DIFF_{STRATEGY_CODE}.md` (可直接拼入 ALIGN_REPORT.md)

> **不 re-run RQAlphaPlusRunner** — 策略 NAV 由 backtest 一次性算清; `spec_diff.py` 缺产物时 fallback re-run.

#### §3.1.2 中间产物 (手工对账)

SPEC.9 中间锚点 列出的 "关键年份累计 / 分年度细分 / 特定调仓日仓位 / 月度峰值-谷值"等非标准 metric 锚点, 无法直接从 `statistic_all.csv` 抽取. agent 手工:

1. 读 SPEC.9 中间锚点 表格列出待对账锚点 + 原文值
2. 从 `nav.csv` / `portfolio.parquet` / `trades.csv` 提取对应实际值 (按日期切片 / 按 obid 过滤 / 按月度 resample)
3. 逐项填表

**未匹配锚点处理**: SPEC.9 中间锚点 列出但无对应实现产物 → 标 ⚠️ unmatched, 不阻塞主流程; 在 §3.6 审计意见中标"需手工补全数据".

**输出聚合**: total_anchors / n_within / n_above / n_below / n_flag / n_unmatched. 任一 `flag` → AskUser 中断让用户决策迭代方向.

### §3.2 数据合约复审

根据 §3.1 锚点偏差方向, 重审数据差异是否为根因:

| # | 检查项 | 说明 |
|---|--------|------|
| 1 | 数据源一致性 | SPEC 数据源 vs 原文数据源, 系统性口径差异 |
| 2 | 标的覆盖范围 | universe 数量 / 成分调整频率 / 退市处理 |
| 3 | 时间范围与频率 | 起止时间 / 频率 / 缺失天数 |
| 4 | 字段替代与映射 | 替代字段是否语义等价 (e.g. 复权方式 / OHLCV 选择 / benchmark 替代) |
| 5 | 数据质量差异 | 缺失率 / 异常值分布 / 停牌处理 |

从 §3.1 锚点偏差最大的 top-3 项逆向推理是否由数据口径差异引起. 判定: 数据可解释 / 数据不相关 (进入 §3.3) / 需重新盘点 (AskUser).

### §3.3 显性信息对比

检查 SPEC 显式记录的处理流程与原文定义是否**数学等价** (与 §4.3 (实现细节对比) 中"原文有但 SPEC 遗漏" 不同, 这里关注"SPEC 有但与原文不等价").

5 个等价性维度: 信号构造 (公式逐项核对) / 仓位管理 (权重计算 + 多空逻辑) / 调仓时点 (handle_bar 内自判 vs scheduler / 频率) / 撮合约束 (BacktestConstraints 子项 mode 选择) / 评价口径 (年化基数 + 费率 + 基准).

每个不等价项评估: 影响方向 (偏高/偏低) + 影响量级 (±Xpp) + 是否与 §3.2 偏差方向一致 (一致为强嫌疑).

### §3.4 隐含信息对比

审查依赖 `[假设]` / `[用户确认]` / `[经验值]` 等非原文逻辑的决策, 用原文间接线索重新评估合理性.

| 隐含信息源 | 识别方式 | 审查重点 |
|---|---|---|
| SPEC 假设标注 | Grep `[假设]` / `[PROVISIONAL]` / `[N/A]` | 假设前提是否仍成立 |
| 用户确认记录 | 版本历史中 `用户确认:` / `AskUser:` | 确认时信息是否完整 |
| 代码隐含决策 | `# assume` / `# default` / `# TODO` | 是否自行做了原文未明确的决策 |

**深度验证方法** (对每个隐含决策):
1. 原文上下文扩展 — 阅读前后段落 + 同章节其他小节 + 图表标注
2. 图表反推 — 从 NAV 曲线波动推断仓位 / 分年度收益推断阈值 / 回撤推断风控
3. 交叉引用 — 检查附录 / 脚注等间接说明
4. 语义推理 — 基于原文方法论框架判断假设自洽性

判定: ✅ 假设合理 / ⚠️ 存疑 (AskUser) / ❌ 错误 (修正 SPEC).

### §3.5 偏差判定与四类归因 (强制排查顺序)

基于 §3.2-3.4 标记为 ⚠️ / ❌ 的项, **定向审查**对应代码段 (不做全量审计):
- `strategy.py` (init / handle_bar / 自定义 _rebalance) 是否与 `SPEC.4` 信号定义 + 代码方向声明数学等价
- `strategy.py` 的元数据 + prepare() 参数是否与 `SPEC §6` 约束 + `SPEC §7` 集成一致 (StrategyRunner 自动从 SPEC 解析)
- 是否存在实现 bug (off-by-one / rank ascending 方向错 / order_target_percent 符号错 / context.now 月份判断 off-by-one)

**强制四类排查顺序** (禁止直接归因"数据源差异" — 必须先排除前两类才可标 `[DATA]`):

| 归因类 | 含义 | 排查优先级 | 策略域典型表现 (good practice: 抓量级断崖, 不固化形状) |
|--------|------|-----------|--------------|
| `[DATA_CONSUME]` | 数据消费方式错误 (PIT / ffill / 字段映射 / 单位) | **最先** | 双 index matrix 手动消费导致 universe 覆盖率灾难; 字段名相似但语义不同 |
| `[FACTOR_SPEC]` | 上游因子口径偏差 (差分 vs 比率 / TTM vs 单季 / 阈值) | **第二** | 比率公式分母接近 0 爆炸; 双分支 vs 直接除覆盖率差异 |
| `[PORTFOLIO_LOGIC]` | 组合构建逻辑偏差 (漏斗步骤 / 加权方式 / 持仓数) | **第三** | 步骤顺序错; 等权 vs 市值加权; top_n 取反 |
| `[EXEC_CONSTRAINT]` | 执行约束偏差 (涨跌停 / 滑点 / 基准 / 调仓频率) | **第四** | 基准选错; 涨跌停判定条件等价 |

> 不在 SKILL 中固化具体案例细节 — 由 `.data/experience/` 沉淀实际遇到的失败案例.

### §3.6 per-anchor 偏差审计意见

综合 §3.1 + §3.2-3.5 四类归因, **对每个超界锚点** (§3.1 判定为 above / below / flag) 给出审计意见. 每项必含 6 字段:

| 字段 | 取值 |
|---|---|
| 锚点名 | 来自 §3.1.1 / §3.1.2 |
| 偏差幅度 | 小 (±10%) / 中 (±10-30%) / 大 (±30%+) / 方向相反 |
| 归因标签 | `[DATA_CONSUME]` / `[FACTOR_SPEC]` / `[PORTFOLIO_LOGIC]` / `[EXEC_CONSTRAINT]` / `[DATA]` 兜底 / `[UNKNOWN]` |
| 归因证据 | 引 §3.2-3.5 具体发现 (必填, 不能空) |
| 建议方向 | 修代码 / 修 SPEC / 修数据 / 接受 / 慎重优化 |
| 优先级 | [高] / [中] / [低/慎重] |

**建议方向推导矩阵**:

| 归因 + 偏差 | 建议 | 优先级 |
|---|---|---|
| `[DATA_CONSUME]` / `[PORTFOLIO_LOGIC]` + 原文有支撑 | 修代码 | [高] |
| `[FACTOR_SPEC]` + 原文有支撑 | 先修 SPEC, 再修代码 | [高] |
| `[DATA]` 系统性数据源差异 (中/大) | 评估数据源可替换性; 不可换 → 接受 | [中] |
| `[EXEC_CONSTRAINT]` 小偏差 | 接受 (原文模糊) 或修 SPEC 对齐 | [低] |
| `[UNKNOWN]` | 慎重优化 (过拟合风险, 不为凑指标调参) | [低/慎重] |
| §4.4 命中拟合行为 (回填) | 基于统计差距调参类**默认下调** | [低/慎重] |

**输出**: 逐锚点 6 字段卡片 + 优化建议汇总表 (按优先级聚合, 写入 ALIGN_REPORT.md §3.6). 完整格式见 [[agent/skills/strategy/align/templates/align_report.md|align_report.md]].

> **与 §4.4 顺序耦合**: §3.6 初步审计意见在 §3 完成时给出; §4.4 拟合行为审计跑完后, 若命中拟合, 在 ALIGN_REPORT 写入前回头**下调**对应锚点优先级到 [低/慎重].

---

## §4 SPEC 审计 (spec-only + full 都执行)

> full 模式下由 §3 结果差距倒推审计方向 — 集中精力查偏差锚点对应的 SPEC 章节; spec-only 模式直接全量跑.

### §4.1 跨策略一致性 (条件触发: 策略族场景)

**触发**: SPEC 标注策略族 (e.g. `策略族: 国信CTA`).

通过目录扫盘 (`strategy/research/*/*/*/SPEC.md` + `strategy/standard/*/*/v*/SPEC.md`) 遍历同族策略, 对每个共享组件 (ATR / 杠杆 / Vol 目标 / 品种筛选 / BacktestConstraints 子项 mode) 检查:
- 是否使用 `quant_core.factor.ops` 公式 (P8: 算子是公式不是代码)
- 参数值是否一致 (或有显式覆盖声明)
- 命名是否一致

不一致 → AskUser 确认.

### §4.2 SPEC-报告参数对齐

逐项对比 SPEC 参数词汇表与原文:

1. 回测区间三方一致性 (原文 vs SPEC §4 vs 实际 `summary.json`; StrategyRunner 自动从 SPEC 解析)
2. 每个参数的名称 / 数值 / 单位 / 语义精确匹配 (含 `initial_cash` / `benchmark` / `commission_multiplier`)
3. 所有周期性操作 (品种筛选更新 / 波动率调整 / 资金再平衡 / 调仓时点) 的频率与生效时点
4. 输出对齐表: ✅ 一致 / ⚠️ 偏差 / ❓ 原文模糊

### §4.3 实现细节对比

检查原文中是否有 SPEC 遗漏的关键实现细节, 6 个维度:

| # | 维度 | 检查要点 |
|---|------|---------|
| 1 | 数据预处理 | 缺失值处理 / 异常值剔除 / 复权方式 / 清洗规则 |
| 2 | 参数优化 | 样本内/外划分 / 滚动窗口优化 / 网格搜索 / 过拟合防护 |
| 3 | 标的筛选 | 流动性过滤 / 行业分布 / 上市门槛 / 池构成与更新周期 |
| 4 | 调仓与执行 | 调仓频率 / 执行价格 / 滑点假设 / 再平衡周期 (映射 SPEC.6 约束 + SPEC.7 集成) |
| 5 | 资金管理 | 杠杆上限 / 风险预算 / 波动率目标 / 仓位约束与更新 |
| 6 | 评价方式 | 年化基数 (252/365) / 费用假设 / 基准选择 / 统计区间 |

每个遗漏项评估影响: **高** (影响收益/风险) / **中** (影响精度) / **低** (仅影响展示).

### §4.4 参数拟合行为审计

复现合规标准 = 参数值一一可追溯到原文. 审查"为达到目标指标而强行拟合参数"的痕迹, 四大审计面:

| # | 审计面 | 检查要点 | 高风险判定 |
|---|--------|---------|-----------|
| A | SPEC 参数来源可追溯性 | 每个参数有原文"来源页"标注 | 参数无出处 |
| B | 代码参数来源一致性 | `strategy.py` 数值常量匹配 SPEC + 原文, 无魔数 | 未定义的硬编码常量 |
| C | 扫描/拟合 API | `GridSearchCV` / `optuna` / 参数枚举 / 可疑文件名 | 原文未声明却出现扫描 |
| D | 拟合意图话术 | 版本历史/注释中"调至 Sharpe X" / "假设" / "暂用" | 指标导向调整话术 |

**步骤**:
1. [[agent/skills/strategy/align/scripts/check_fitting_behavior.py|check_fitting_behavior.py]] 获取命中候选
2. 每条命中结合原文判定: ✅ 合法 (原文授权) / ⚠️ 可疑 (AskUser) / ❌ 违规 (回退原文值)
3. 交叉核对 SPEC 参数词汇表 × `strategy.py` 数值常量 (含 prepare() + handle_bar), 差集每项指向原文
4. 系统性违规 → 记录经验库
5. **full 模式回填**: 命中拟合行为时, 回头下调 §3.6 对应锚点优先级到 [低/慎重]

> **与 §3 区别**: §4.4 关注过程合规 (事前防范), §3 关注结果归因 (事后分析).

---

## §5 引擎合规

**触发**: full 必跑; spec-only 可选.

1. **静态扫描**: 扫 `exploration/strategy.py` + `rounds/r{N}/strategies/` 内代码, 检查是否走 `quant_core.strategy.StrategyBase` + `StrategyRunner`, 命中违规 (自写 NAV 累乘 / 自定义引擎旁路 / qlib import / 旧 rqalpha.api 路径) 报告路径/行/类型
2. **Parity Check** (可选): RQAlphaPlusRunner 重跑 vs round 内已存 `nav.csv`. PASS ≤ 1bp / WARN 1-100bp / FAIL > 100bp

> 由 align skill 主动校验, 不走 cc_hooks 拦截路线.

---

## §6 经验启示检索 (仅 full + 有中/大偏差)

从 §3-§5 提取差距关键词, 引用 [[agent/skills/strategy/experience/references/retrieval_protocol.md|retrieval_protocol.md]] 执行 haiku 检索 (`phase="align"`):

- **诊断经验**: 解释当前差距的已知原因 — 用于补强 §3.6 归因证据
- **方法经验**: 处理类似差距的已知方法 — 用于调整 §3.6 优化优先级

---

## §7 ASK 触发点

**通用**:
- SPEC 参数与原文显著差异 / 原文有 SPEC 遗漏的处理细节 → AskUser 是否修正
- 结果差距多种可能解释 → 请用户判断优先级
- 建议修改影响核心逻辑 → 区分参数调整 vs 逻辑变更, 后者需授权
- 原文模糊无法判断 → 请用户提供上下文
- Subagent 矛盾结论 (spec-only 增强审计) → 请用户仲裁

**§3 专属**:
- §3.1 任一锚点 `flag` (方向反 / 严重偏差) → 立即中断, 列出锚点 + 原文/实际, 请用户决策迭代方向
- §3.1.2 中间产物锚点 unmatched → 询问: 补 strategy.py 中间产物输出 vs 接受未对账
- §3.2 数据合约存疑 → 是否重新数据盘点
- §3.4 隐含假设存疑 → 列出原文间接线索, 请重新决策
- §3.5 发现 SPEC 偏差 → 先修 SPEC 再改代码, 请确认方向
- §3.6 [高] 优先级建议 ≥ 3 项 → 询问优先迭代哪些

**§4 专属**:
- §4.4 ⚠️ 可疑拟合命中 → 请判定合法/违规; ❌ 违规 → 建议回退原文值
- §4.4 参数词汇表缺"来源页" → 补录原文位置 / 标注"原文授权样本内优化"

---

## §8 输出格式

严格按 [[agent/skills/strategy/align/templates/align_report.md|align_report.md]] 模板生成. ALIGN_REPORT.md 章节与本 SKILL 一一对应 (§3 结果差距审查 + per-anchor 审计意见 / §4 SPEC 审计 / §5 引擎合规 / §6 经验启示 / 下一步路由). spec-only 模式跳过 §3 / §5 / §6.

---

## §9 下一步路由 + 迭代原则

### §9.1 三路分流

| 路由 | 触发条件 | 说明 |
|------|---------|------|
| [[agent/skills/strategy/standard/SKILL.md\|standard]] | §3.1 锚点 within ≥ 80% + 偏差 < 5% + 无重大 SPEC 修订 | 策略达标进入标准化打包 |
| [[agent/skills/strategy/experience/SKILL.md\|experience]] | §3-§6 命中可复用经验/陷阱 | 落 `.data/experience/auto-strategy-replicate/` 教训库 |
| [[agent/skills/strategy/construct/SKILL.md\|construct]] | §3.1 锚点 below/flag + §3.6 [高] 优先级建议 | 回 construct 修代码/修 SPEC, 创建 r{N+1} |

多路可并行 (e.g. standard + experience 同时落).

### §9.2 迭代原则

回 [[agent/skills/strategy/construct/SKILL.md|construct]] 迭代时必须遵守 [[agent/skills/strategy/align/references/iteration_principles.md|iteration_principles.md]]:

- 迭代是为了**发现差异倒逼过程与原文对齐**, 不为凑指标
- 禁止在 align 后跑无 SPEC 授权的参数微调
- §4.4 已命中拟合行为时, "基于统计差距调参"类建议默认下调为 [低/慎重]

---

## §10 关联资源

> 本表是页脚汇总, 覆盖正文 wiki-link 引用的全部资源 + 上下游 skill + Python API + 输入/输出产物. 脚本类资源附 CLI 用法.

| 类型 | 资源 | 用途 (对应章节) | CLI / 用法 |
|------|------|----------------|------------|
| 脚本 (本 skill) | [[agent/skills/strategy/align/scripts/spec_diff.py\|spec_diff.py]] | 终态指标锚点对账 — 优先读 backtest `strategies/{STRATEGY_CODE}/{summary.json, statistic_all.csv}` (§3.1.1) | `python agent/skills/strategy/align/scripts/spec_diff.py strategy/research/{user}/{cat}/{name} --round rN` |
| 脚本 (本 skill) | [[agent/skills/strategy/align/scripts/check_result_gaps.py\|check_result_gaps.py]] | BACKTEST_REPORT 指标偏差提取 + per-anchor 审计草稿 (§3.6) | `python agent/skills/strategy/align/scripts/check_result_gaps.py rounds/r{N}/BACKTEST_REPORT.md` |
| 脚本 (本 skill) | [[agent/skills/strategy/align/scripts/check_family_consistency.py\|check_family_consistency.py]] | 跨策略族一致性检查 (§4.1) | `python agent/skills/strategy/align/scripts/check_family_consistency.py strategy/research/{user}/{cat}/{name}` |
| 脚本 (本 skill) | [[agent/skills/strategy/align/scripts/check_spec_params.py\|check_spec_params.py]] | SPEC 参数词汇表结构化 (§4.2) | `python agent/skills/strategy/align/scripts/check_spec_params.py {SPEC.md} [--json]` |
| 脚本 (本 skill) | [[agent/skills/strategy/align/scripts/check_impl_details.py\|check_impl_details.py]] | 6 维度实现细节扫描 (§4.3) | `python agent/skills/strategy/align/scripts/check_impl_details.py {SPEC.md} [--json]` |
| 脚本 (本 skill) | [[agent/skills/strategy/align/scripts/check_fitting_behavior.py\|check_fitting_behavior.py]] | 拟合行为审计 4 类扫描 (§4.4) | `python agent/skills/strategy/align/scripts/check_fitting_behavior.py {research_dir} [--round rN] [--json]` |
| 脚本 (本 skill) | [[agent/skills/strategy/align/scripts/check_backtest_engine_compliance.py\|check_backtest_engine_compliance.py]] | 引擎合规扫描 + parity check (§5) | `python agent/skills/strategy/align/scripts/check_backtest_engine_compliance.py --strategy-dir ... --round-dir ...` |
| 模板 | [[agent/skills/strategy/align/templates/align_report.md\|align_report.md]] | ALIGN_REPORT.md 模板, full + spec-only 共用 (§8) | Read-only |
| reference (本 skill) | [[agent/skills/strategy/align/references/reinforced_audit_protocol.md\|reinforced_audit_protocol.md]] | spec-only 增强审计协议 — quant-spec-auditor (§0-§7+§FIT) + dependency-report-auditor (§DEP) 并行调用 + 综合复审 (§2.1 / §4.5) | Read-only |
| reference (本 skill) | [[agent/skills/strategy/align/references/iteration_principles.md\|iteration_principles.md]] | r2+ 迭代核心理念 (§9.2) | Read-only |
| skill (上游) | [[agent/skills/strategy/spec/SKILL.md\|spec]] | spec-only 模式触发源 + SPEC 输入 (§1 / §9.1) | — |
| skill (上游) | [[agent/skills/strategy/backtest/SKILL.md\|backtest]] | full 模式产物输入 (§1 / §3.1) | — |
| skill (下游) | [[agent/skills/strategy/construct/SKILL.md\|construct]] | 迭代修复 (§9.1) | — |
| skill (下游) | [[agent/skills/strategy/standard/SKILL.md\|standard]] | 入库 (§9.1) | — |
| skill (下游) | [[agent/skills/strategy/experience/SKILL.md\|experience]] | 经验沉淀 (§9.1) | — |
| Subagent | `quant-spec-auditor` | spec-only 并行审计 — SPEC 章节 vs 单一主报告 (§2.1) | Agent tool + `subagent_type="quant-spec-auditor"` |
| Subagent | **`dependency-report-auditor`** (2026-05-27 加) | spec-only 并行审计 §DEP — SPEC 全部 [假设]/[借鉴]/[经验值] 标注 vs 依赖报告链 + transitive 追溯 (§2.1) | Agent tool + `subagent_type="dependency-report-auditor"` |
| Python API | `quant_core.experience.ExperienceRetriever.retrieve(phase="align", ...)` | 经验启示检索 (§6) | — |
| 输入产物 | `rounds/r{N}/strategies/{STRATEGY_CODE}/{summary.json, statistic_all.csv, statistic_by_year.csv}` | 锚点对账数据源 (§3.1) | — |
| 输出产物 | `rounds/r{N}/ALIGN_REPORT.md` (full) 或 `strategy/research/{user}/{cat}/{name}/ALIGN_REPORT.md` (spec-only) | 本 skill 主输出 (§2 / §8) | — |
| 输出产物 | `rounds/r{N}/ALIGN_DIFF_{STRATEGY_CODE}.md` | spec_diff.py 中间产物 (§3.1.1) | — |

> 策略路径优先走 StateIndex 发现, 必要时退化目录扫盘. §3.2-§3.5 数据/显性/隐含/代码差距 由 agent 综合 Read / Grep / Bash 现场判定, 无独立脚本.
