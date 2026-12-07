---
name: align
description: 因子对齐与锚点审计。对比 SPEC / 代码 / backtest 标准产物 与原始研究报告的差距 — 结果差距审查 (锚点对齐 + per-anchor 决策卡) + SPEC 审计 (因子参数/Backtest参数/实现/拟合) + 引擎合规 + 经验启示。触发词：/auto-factor-replicate:align、对齐对比、研报对比、锚点对齐
argument-hint: "[factor_name] [--mode spec-only|full] [--round rN]"
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion, Agent]
phase: null                                # 非固定阶段, 条件触发
depends-on:
  - "原始研究报告 (SPEC 含 SPEC.1 来源章节)"
  - "full 模式额外: rounds/r{N}/factors/ 已由 backtest 产出 score + 标准回测 artifacts"
produces: ["ALIGN_REPORT.md (含锚点对账表 + Backtest 参数对齐 + per-anchor 决策卡)"]
next: /auto-factor-replicate:standard | /auto-factor-replicate:experience | /auto-factor-replicate:construct | /auto-factor-replicate:backtest
skip-allowed: true                          # 无原始报告时自动跳过
---

# /auto-factor-replicate:align — 对齐对比与锚点审计

> **定位**: 复现研报场景下, 把 SPEC / 代码 / backtest 标准产物与原研报做系统化对齐, 产 Backtest 参数对齐表 + per-anchor 决策卡.
> **适用**: SPEC 来源类型 = `research_replication` (含 `SPEC.1 来源` 章节).
> **不适用**: 自研因子 / matrix_derived 因子 / 缺原始研究报告 (自动跳过).
> **执行顺序** (full 模式): 先做结果差距审查 (§3) → 再做 SPEC 审计 (§4) → 引擎合规 (§5) → 经验启示 (§6). 由实际偏差倒推审计方向, 比反过来更高效.

---

## §1 前置条件

1. `factor/{user}/{name}/SPEC.md` 存在, 含 `SPEC.1 来源` 章节 (报告标题 / 作者 / 地址 / 关键摘录)
2. 无来源引用 → 报告 "align 不适用", 终止
3. **full 模式额外要求**:
   - `rounds/r{N}/_metadata.json.phases.factor_scores = "done"` 且 `backtest_factors = "done"`
   - `rounds/r{N}/factors/{FACTOR_CODE}/score_params.json` 与 `params.json` 至少 1 组存在 (score/backtest 实际参数源)
   - `rounds/r{N}/factors/{FACTOR_CODE}/factor_quick_check.json` 至少 1 个存在 (锚点对齐源数据)
   - `rounds/r{N}/factors/{FACTOR_CODE}/summary.parquet` / `ic_series.parquet` / `group_nav.parquet` 等标准回测产物存在
   - `rounds/r{N}/BACKTEST_REPORT.md` 存在 (round 顶层汇总)

---

## §2 运行模式

两种模式只按**是否已有 backtest 标准产物**区分, 不按审计强度区分。`spec-only` 是 `full` 的子集: `full` 包含 §3 / §4 / §5 / §6, `spec-only` 只执行 §4。

| 模式 | 触发时机 | 执行范围 | 输出位置 |
|------|---------|---------|---------|
| `spec-only` | SPEC 完成、尚无 backtest 产物 | §4 SPEC 审计 | `factor/{user}/{name}/ALIGN_REPORT.md` |
| `full` | `rounds/r{N}` backtest 完成 | §3 结果差距审查 → §4 SPEC 审计 → §5 引擎合规 → §6 经验启示 | `factor/{user}/{name}/rounds/r{N}/ALIGN_REPORT.md` |

**默认**: 存在标准 score/backtest 产物 → `full`; 否则 → `spec-only`. `full` 模式更新 `_metadata.json.phases.align_full`.

**增强审计是 align 的标准动作**: §4 SPEC 审计在两种模式下都按多 subagent + 主进程综合复审执行, 不再区分"增强审计"和"标准审计"。具体分工写在 §4, 协议细节见 [[agent/skills/factor/align/references/reinforced_audit_protocol.md|reinforced_audit_protocol.md]]。

### §2.1 full round 隔离

`full` 模式每个 round 必须独立分析差距, 从零生成本轮 `ALIGN_REPORT.md`:

1. 禁止复制 `rounds/r{N-1}/ALIGN_REPORT.md` 作为起点, 禁止进入报告 diff 模式。
2. `rounds/r{N}/ALIGN_REPORT.md` 的 §3-§6 只以 r{N} 的 SPEC、代码和 backtest 产物为事实源。
3. 历史 round 可作为 §7 综合结论中的"收敛轨迹"输入, 但不能替代本轮 §3-§6 的逐项判断。
4. `ALIGN_DIFF_{FACTOR_CODE}.md` 只是本轮锚点对账中间产物, 不是跨 round diff。

---

## §3 结果差距审查 (仅 full 模式)

先做结果对账 (§3.1), 再沿数据 → 显性 → 隐含 → 归因链条排查 (§3.2-§3.5), 最后输出 per-anchor 决策卡 (§3.6)。§3 的目的不是复读报告原文, 而是先回答"本轮 backtest 结果与 SPEC 哪里不一致"; 差异出现后, §4 再拿相关 SPEC 章节与报告原文/依赖报告追细节.

### §3.1 锚点对齐 (结果对账)

本节只做 backtest 实际结果 ↔ SPEC 锚点/预期的对账, 不做差异归因。原文只用于校验 SPEC.8 的来源页是否可追溯; 具体原文差异细节进入 §4。

| SPEC 章节 | 对账对象 | 工具 / 产物 | 输出 |
|---|---|---|---|
| `SPEC.8` 终态指标区间 | IC mean / ICIR / 多空年化 / Sharpe / max_dd / 多头超额等 | [[agent/skills/factor/align/scripts/spec_diff.py\|spec_diff.py]] + `factor_quick_check.json` / `summary.parquet` / `group_nav.parquet` | `ALIGN_DIFF_{FACTOR_CODE}.md` + §3.1 表 |
| `SPEC.8` 中间锚点 | 回归 beta / R2 / t 值 / 构造中间量 / 原文表格关键点 | [[agent/skills/factor/align/templates/intermediate_anchors.md\|intermediate_anchors.md]] + round-local debug artifact / 手工抽样 | §3.1 表, 未产出则标 `unmatched` |
| `SPEC.7` score/backtest 参数 | 影响结果的实际运行口径 | `run_params_from_spec.py` + `score_params.json` / `params.json` | 不在 §3.1 判定, 进入 §4.3 三方对齐 |
| `SPEC.9` 前视清单 | 结果是否可解释前先排除时序泄露 | `leakage_audit.json` + `factor_quick_check.checks.leakage_audit_status` | `FAIL` 时 §3.5 优先归因 `[EXEC_LEAKAGE]` |
| `SPEC.6` 因子集声明 | 多因子 / matrix_derived 是否存在与是否可追溯 | factor.py + SPEC.6 + 原文 | 不设独立结果对账小节, 进入 §4.1 / §4.2 |

**判定枚举**: ✅ within / ⬆️ above / ⬇️ below / ❌ flag (方向反 / 严重偏差) / ⚠️ unmatched

#### §3.1.1 终态指标自动对账

走 [[agent/skills/factor/align/scripts/spec_diff.py|spec_diff.py]] `--round r{N}`:

1. 解析 `SPEC.8` 预期区间 + 其中能映射到标准 metric 的中间锚点
2. 读 `rounds/r{N}/factors/{FACTOR_CODE}/factor_quick_check.json` 的 summary / performance
3. 逐项判定 within / above / below / flag + 偏差幅度 %
4. 落 `rounds/r{N}/ALIGN_DIFF_{FACTOR_CODE}.md` (可直接拼入 ALIGN_REPORT.md)

> **不 re-run FactorRunner** — 因子值由 backtest 的 `run_factor.py` 一次性算清; `spec_diff.py` 缺产物时报错退出 (exit 2), 提示先跑 backtest. 显式 `--re-run` 时允许重算但不写 cache.

#### §3.1.2 中间锚点对账

`SPEC.8` 中间锚点列出的"单期回归 β / R² / t 值 / 因子构造中间量"等非标准 metric 锚点, 无法直接从 `factor_quick_check.json` 抽取. agent 手工:

1. 读 `SPEC.8` 中间锚点表格列出待对账锚点 + 原文值
2. 从 factor.py 内部逻辑反推, 提取对应中间计算产物 (在 factor.py 暴露中间值 / 单跑验证脚本 / 写入 round-local debug artifact)
3. 逐项填表

**未匹配锚点处理**: `SPEC.8` 中间锚点列出但无对应实现产物 → 标 ⚠️ unmatched, 不阻塞主流程; 在 §3.6 审计意见中标"需手工补全数据".

**输出聚合**: total_anchors / n_within / n_above / n_below / n_flag / n_unmatched. 任一 `flag` → AskUser 中断让用户决策迭代方向.

#### §3.1.3 人工验收例外

当新版实现严格按当前 PIT raw 与已确认公式计算, 但旧样本存在明确 legacy 数据异常、历史可见性异常或供应商 PIT 版本差异时, 允许在 align 验收层登记 `manual_accept_exceptions`。该机制只影响验收状态, 不得改因子公式、score 产物或后处理结果。

财务因子特殊规则: 若公式已由旧脚本/R 脚本语义确认, 且正式输入按 RiceQuant PIT raw 计算；即使与旧版样本相关性低于阈值, 只要 RQ/Gild/Wind 三源 PIT debug 证明偏差来自供应商历史版本或 legacy 样本可见性差异, 也可登记人工破格。Wind 在这里仅用于旧版公式/样本验证, 不得反向替代 RQ 成为正式财务输入。

每条例外必须包含:

| 字段 | 含义 |
|---|---|
| `scope` | 受影响口径, 如 `n_raw` |
| `dates` | 受影响切片日期 |
| `symbols` | 受影响资产 |
| `reason` | 人工破格原因 |
| `evidence` | 可复查证据, 至少包含旧值/新值或交叉验证结果 |
| `accept_type` | 例外类型, 如 `legacy_data_artifact` / `legacy_visibility_artifact` |

验收报告必须同时保留 `raw_min_pearson` 与 `adjusted_min_pearson`; 若 raw 未过阈值但剔除登记例外后过线, 状态记为 `ACCEPTED_EXCEPTION`, 并记录 `exception_count`。破格条件必须收紧为:

1. 新版公式更符合 SPEC、旧脚本或会计语义。
2. 差异集中在少数 symbol/date, 不是全截面系统偏差。
3. 至少一个独立数据源或原始脚本证据能证明不是新版公式胡算。
4. 破格只影响 align pass/fail, 不改 score 产物。
5. 每条破格都可由 `reason/evidence` 审计复查。

#### §3.1.4 财务指标三源 PIT Debug

完全依靠财务 raw 再加工的因子若与旧版低相关, 禁止先按相关性倒推替代源或改公式。必须先做数据层对齐:

1. 从失败口径中定位一个代表异常值, 记录 `factor/scope/date/symbol/current/legacy/diff`。
2. 沿公式拆到最小财务指标, 明确 `symbol/indicator/report_period`。
3. 通过 `MatrixAdapter` 分别拉取 RQ、Wind、Gild 三源在同一 `T` 的完整 PIT 可见版本, 保留 `ann_date/biz_date/value/statement_type` 等版本字段。
4. 判断三源分歧属于字段口径、报告期选择、公告日/实际公告日语义、修正版本, 还是旧样本异常。
5. 只有三源 PIT 证据支持时才修改 SPEC/代码; 若新版严格 PIT 更合理而旧样本异常集中, 或公式正确但 RQ PIT 与旧样本存在供应商版本差异, 只登记 `manual_accept_exceptions`。

对 Wind 财务 raw, 若同时存在 `ann_dt` 与 `actual_ann_dt`, 必须核查哪一个才是修正版本的实际可见日。发现 `ann_dt` 保留原报告公告日、`actual_ann_dt` 暴露修正公告日时, 不得把该 Wind matrix 当作严格 PIT 证据源。

### §3.2 数据合约复审

根据 §3.1 锚点偏差方向, 重审数据差异是否为根因:

| # | 检查项 | 说明 |
|---|--------|------|
| 1 | 数据源一致性 | SPEC 数据源 vs 原文数据源, 系统性口径差异 |
| 2 | 标的覆盖范围 | 股票池数量 / 成分调整频率 / 退市处理 |
| 3 | 时间范围与频率 | 起止时间 / 频率 / 缺失天数 |
| 4 | 字段替代与映射 | 替代字段是否语义等价 (e.g. 总市值 vs 流通市值) |
| 5 | 数据质量差异 | 缺失率 / 异常值分布 / 停牌处理 (若原文要求剔除而 `BaseFactor.masks` 未声明 → §4.4 #7) |
| 6 | matrix 抽样审计 | 对 §3.1 偏差最大 top-3 锚点的上游 matrix, 各抽 1 个代表资产 (市值最大), 验证: (a) 实际值域 vs matrix .md 声明一致 (b) PIT 延迟天数 (ann_date - biz_date) 是否合理 (< 180 天财报 / = 0 行情) (c) 与官方数据字典字段语义一致 (检查单位 / 口径 / 累计 vs TTM) |

> **设计理由**: 历史复现中归因易停在"数据源差异"表面层 (实际多有具体字段口径 bug). 本审计将"数据语义穿透"内置到 align 流程, 避免归因浮于表面. 具体案例见 `.data/experience/`.

从 §3.1 锚点偏差最大的 top-3 项逆向推理是否由数据口径差异引起. 判定: 数据可解释 / 数据不相关 (进入 §3.3) / 需重新盘点 (AskUser).

### §3.3 显性信息对比

检查 SPEC 显式记录的处理流程与原文定义是否**数学等价** (与 §4.4 "原文有但 SPEC 遗漏" 不同, 这里关注"SPEC 有但与原文不等价").

5 个等价性维度: 预处理流程 / 信号构造 (公式逐项核对) / 模型拟合 (回归方法+归一化) / 组合构建 (分组+多空逻辑) / 评价口径 (年化+费率+基准).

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
2. 图表反推 — 从收益曲线波动推断杠杆 / 分组收益推断阈值 / 回撤推断风控
3. 交叉引用 — 检查附录 / 脚注等间接说明
4. 语义推理 — 基于原文方法论框架判断假设自洽性

判定: ✅ 假设合理 / ⚠️ 存疑 (AskUser) / ❌ 错误 (修正 SPEC).

### §3.5 偏差归因判定 (把证据变成原因标签)

**本节意义**: §3.2-§3.4 只是收集证据; §3.5 负责把这些证据裁决成一个可行动的原因标签。它不是全量代码审计, 只对已出现偏差的锚点做定向归因: 数据口径错、SPEC 口径错、计算实现错、执行约束错, 还是时序泄露。

基于 §3.2-§3.4 标记为 ⚠️ / ❌ 的项, **定向审查**对应代码段 (不做全量审计). 代码是否与 SPEC / 原文在数学上等价; 是否存在实现 bug (off-by-one / axis 错误 / 缺少对齐).

**强制排查顺序** (禁止直接归因"数据源差异" — 必须先排除前视/乱序与前两类才可标 `[DATA]`):

0. 先读每个 factor 的 `leakage_audit.json` 与 `factor_quick_check.checks.leakage_audit_status`。若 `FAIL`, 归因优先标 `[EXEC_LEAKAGE]`, 暂停锚点解释, 先修回测/推理时序。若指标异常强但 audit `PASS/WARN`, 再继续下表四类排查。

| 归因类 | 含义 | 排查优先级 | 因子域典型表现 (good practice: 抓量级断崖, 不固化形状) |
|--------|------|-----------|--------------|
| `[EXEC_LEAKAGE]` | 评价或推理时序泄露 (同日收益 / forward return 错位 / 推理输入乱序含未来) | **最高** | 结果异常强、回撤异常小、entry_lag=0、score 日期晚于可见数据 |
| `[DATA_CONSUME]` | 数据消费方式错误 (PIT / ffill / 字段映射 / 单位) | **最先** | 双 index matrix 手动 groupby 导致覆盖率灾难; 字段名相似但语义不同 |
| `[FACTOR_SPEC]` | 因子口径偏差 (公式差分 vs 比率 / TTM vs 单季 / 阈值) | **第二** | 比率公式分母接近 0 时爆炸; 双分支 vs 直接除覆盖率差异 |
| `[CALC_LOGIC]` | calc 计算逻辑偏差 (窗口 / 排序方向 / 缺值处理) | **第三** | window 遗漏 lookback; ascending/descending 反向; mask 顺序错 |
| `[EXEC_CONSTRAINT]` | 评价约束偏差 (回测区间 / 费率 / 基准口径) | **第四** | IC 区间与原文不一致; 分组数差异 |
| `[DATA]` | SPEC 与实现均对齐, 但数据源/样本与原文不可消除地不同 | **兜底** | 换源导致系统性覆盖或口径差异 |
| `[UNKNOWN]` | 当前证据不足, 不能自信归因 | **兜底** | 多项小差异叠加、缺原文细节或缺中间产物 |

> 不在 SKILL 中固化具体案例细节 — 由 `.data/experience/` 沉淀实际遇到的失败案例.

### §3.6 per-anchor 决策卡 (把归因变成行动)

**本节意义**: §3.5 给出"为什么偏"; §3.6 给出"下一步做什么"。它是 full 模式对外最重要的 round-local 结论, 按锚点逐项记录偏差、归因证据、修复方向和优先级, 供下一轮 construct/backtest/standard 路由使用。

综合 §3.1 + §3.2-§3.5 的归因, **对每个超界锚点** (§3.1 判定为 above / below / flag) 给出审计意见. 每项必含 6 字段:

| 字段 | 取值 |
|---|---|
| 锚点名 | 来自 §3.1.1 / §3.1.2 |
| 偏差幅度 | 小 (±10%) / 中 (±10-30%) / 大 (±30%+) / 方向相反 |
| 归因标签 | `[EXEC_LEAKAGE]` / `[DATA_CONSUME]` / `[FACTOR_SPEC]` / `[CALC_LOGIC]` / `[EXEC_CONSTRAINT]` / `[DATA]` 兜底 / `[UNKNOWN]` |
| 归因证据 | 引 §3.2-3.5 具体发现 (必填, 不能空) |
| 建议方向 | 修代码 / 修 SPEC / 修数据 / 接受 / 慎重优化 |
| 优先级 | [高] / [中] / [低/慎重] |

**建议方向推导矩阵**:

| 归因 + 偏差 | 建议 | 优先级 |
|---|---|---|
| `[EXEC_LEAKAGE]` 任意偏差 | 修回测/推理时序, 重跑因子与全部图表 | [高] |
| `[DATA_CONSUME]` / `[CALC_LOGIC]` + 原文有支撑 | 修代码 | [高] |
| `[FACTOR_SPEC]` + 原文有支撑 | 先修 SPEC, 再修代码 | [高] |
| `[DATA]` 系统性数据源差异 (中/大) | 评估数据源可替换性; 不可换 → 接受 | [中] |
| `[EXEC_CONSTRAINT]` 小偏差 | 接受 (原文模糊) 或修 SPEC 对齐 | [低] |
| `[UNKNOWN]` | 慎重优化 (过拟合风险, 不为凑指标调参) | [低/慎重] |
| §4.5 命中拟合行为 (回填) | 基于统计差距调参类**默认下调** | [低/慎重] |

**输出**: 逐锚点 6 字段卡片 + 建议汇总表 (按优先级聚合, 写入 ALIGN_REPORT.md §3.6). 完整格式见 [[agent/skills/factor/align/templates/align_report.md|align_report.md]].

> **与 §4.5 顺序耦合**: §3.6 初步审计意见在 §3 完成时给出; §4.5 拟合行为审计跑完后, 若命中拟合, 在 ALIGN_REPORT 写入前回头**下调**对应锚点优先级到 [低/慎重].

---

## §4 SPEC 审计 (spec-only + full 都执行)

> **目标**: 检查 SPEC 是否忠实承载报告原文与依赖报告。`full` 模式先用 §3 的失败锚点定位相关 SPEC 章节, 再追查 SPEC ↔ 原文/依赖报告的差异细节; `spec-only` 没有结果锚点, 默认全量审计 §4。

### §4.0 标准增强审计分工

增强审计是 align 的标准动作。主进程先读 SPEC 全文、主报告、`SPEC.1` 依赖报告表; `full` 模式额外读 §3.1 对账结果与失败锚点。随后并行派发 A/B/C/D 四组 subagent, 最后由主进程综合复审。

| 组 | subagent | 输入重点 | 具体工作 | 写入 |
|---|---|---|---|---|
| A | `quant-spec-auditor` | `SPEC.1` / `SPEC.2` / `SPEC.9` + 主报告 | 核对来源、页码摘录、经济逻辑、前视风险是否与原文一致 | §4.2 / §4.4 |
| B | `quant-spec-auditor` | `SPEC.3` / `SPEC.4` / `SPEC.6` + factor.py | 核对参数、公式、时序、因子集声明、matrix_derived 角色与 factor_code 是否有原文或 SPEC 支撑 | §4.1 / §4.2 |
| C | `quant-spec-auditor` | `SPEC.5` / `SPEC.7` / `SPEC.8` + backtest 产物 | 核对数据合约、回测口径、预期锚点来源; `full` 模式重点追查 §3 失败锚点对应的原文细节 | §4.3 / §4.4 |
| D | `dependency-report-auditor` | `SPEC.1` 依赖报告链 + SPEC 全文 | 穿透 `[假设]` / `[借鉴]` / `[经验值]` 标注, 检查依赖报告是否已有明确支撑或消融证据 | §4.6 |

主进程综合复审不是摘要汇总, 必须亲自验证 subagent 的关键结论, 消解矛盾, 补跨章节遗漏, 并把 `full` 模式的失败锚点映射到具体 SPEC 修订点。

### §4.1 跨因子 / 因子集一致性

**触发**: SPEC 标注因子族, 或存在 `SPEC.6 因子集声明` / matrix_derived 子段。

检查:
- `FactorClassRegistry().discover()` 中同族因子的共享参数、命名、后处理口径是否一致; 不一致且无显式覆盖 → AskUser。
- `SPEC.6` 列出的 factor_code / origin / 拓扑顺序是否与 factor.py 中的 Factor 类一致。
- matrix_derived 若只是中间因子, 不单独走结果对账小节; 其公式、角色、可追溯性和可选锚点在本节与 §4.2 审计。

### §4.2 因子参数与公式对齐

对比 `SPEC.3` 参数词汇表、`SPEC.4` 因子定义与原文/依赖报告:

1. 参数名称、数值、单位、窗口、滞后、排序方向、归一化和后处理参数必须能追溯到原文, 或明确标 `[假设]` / `[用户确认]`。
2. `SPEC.4` 公式 / 伪代码 / 时间对齐声明必须与原文数学等价; 用 [[agent/skills/factor/align/scripts/formula_diff.py|formula_diff.py]] 辅助核对 factor.py calc AST。
3. 周期性操作若影响评价或执行口径, 同时进入 §4.3。
4. 依赖报告给出的参数、模型结构或消融结论必须传递到 `SPEC.3/4/7/8/9`; 未传递进入 §4.6。

输出: 参数 / 公式 / 来源位置 / 判定 / 修复动作。

### §4.3 Backtest 参数与原文/产物对齐

`SPEC.7` 是 score + backtest 的唯一参数事实源。align 必须做三方对齐: 原文/依赖报告 ↔ `SPEC.7` ↔ 实际产物参数。

先运行:

```bash
.venv/bin/python3 agent/skills/factor/backtest/scripts/run_params_from_spec.py \
    factor/{user}/{name}/SPEC.md \
    --require-valid
```

检查范围:
- score 参数: `start` / `end` / `universe` / `ids` / `close_field` / `adj_factor_field`
- backtest 参数: `rebalance_period` / `entry_lag` / `n_groups` / `benchmark` / `direction` / universe preprocess / 截面处理
- runtime 参数: `training_mode` / `runtime_env` / `artifact_inputs` / `required_env`
- 实际产物: `score_params.json` / `params.json` / `runtime_inputs.json` / `preprocess_lineage.json` / `warnings.json`

原文旧口径统一映射到当前参数名: `holding_period` → `rebalance_period`, `T+1 建仓` → `entry_lag=1`, `decile` → `n_groups=10`, 多空方向 → `direction`, 剔除规则 → mask 或 universe preprocess。

判定:
- 原文明确但 SPEC.7 缺失或不同 → 先修 SPEC.7。
- 产物参数与 SPEC.7 不一致且无显式 CLI 覆盖 → 停止解释锚点, 回 backtest 重跑。
- 关键参数来自 runner 默认值但影响复现口径 → 补入 SPEC.7。
- 原文模糊 → 标 `[假设]` / `[用户确认]`, 进入 ASK。

### §4.4 数据合约与实现细节

检查 `SPEC.5` / `SPEC.7` / factor.py / 原文是否一致, 重点覆盖 7 类高影响细节:

| 维度 | 检查要点 |
|---|---|
| 数据预处理 | 缺失值、异常值、复权、清洗规则 |
| 参数优化 | 样本内/外、滚动优化、网格搜索、过拟合防护 |
| 标的筛选 | 流动性、行业分布、上市门槛、池构成与更新 |
| 调仓与执行 | 调仓频率、执行价格、滑点、再平衡 |
| 资金管理 | 杠杆、风险预算、波动率目标、仓位约束 |
| 评价方式 | 年化基数、费用、基准、统计区间 |
| 数据过滤 mask | `SPEC.5` Mask ↔ factor.py `BaseFactor.masks` ↔ `SPEC.7` universe preprocess |
| **训练工程合规 (P14)** | **触发条件**: 项目含 `train_*.py` 文件. 审计: (1) ep级中继保护 (`.resume.pt` 原子写入 + `start_epoch = state['epoch']+1`) (2) GPU全调度 (epoch_loss GPU tensor + 训练循环无 `.item()`/`.cpu().numpy()`). FAIL/WARN → 阻塞上云训练, 回 construct. 见 [[agent/skills/factor/align/references/reinforced_audit_protocol.md\|reinforced_audit_protocol.md]] §P14 |

mask 静态对账: 逐条比对 `field / rule / value / applies_to / name`, 再核对 `params.json` 中实际剔除参数。不一致时按 §3.5 标签归因: `[FACTOR_SPEC]` / `[CALC_LOGIC]` / `[EXEC_CONSTRAINT]`。

### §4.5 参数拟合行为审计

复现合规标准 = 因子参数与 Backtest 参数可追溯到原文或用户确认, 不允许为贴近指标而逆向调参。

步骤:
1. 用 [[agent/skills/factor/align/scripts/check_fitting_behavior.py|check_fitting_behavior.py]] 扫 SPEC.md / factor.py / 版本历史 / 可疑脚本。
2. 核对四类信号: 参数出处、代码硬编码、扫描/拟合 API、指标导向话术。
3. 每条命中结合原文判定: ✅ 合法 / ⚠️ 可疑 / ❌ 违规。
4. `full` 模式若命中拟合行为, 回填 §3.6, 把"基于统计差距调参"类建议下调到 [低/慎重]。

### §4.6 依赖报告链审计

D 组专职检查 SPEC 标注是否低估了依赖报告证据。审计对象是 SPEC 全文中的 `[假设]` / `[借鉴]` / `[经验值]` / `[设计]` 参数、公式和 Backtest 口径。

步骤:
1. 解析 `SPEC.1` 依赖报告链 (doc_id + 路径), 实际读取依赖报告。
2. 提取 SPEC 全部非主报告来源标注。
3. 对 `[借鉴自 [[other_factor]]]` 做 transitive 追溯, 读被借鉴因子的 SPEC 和原始依赖。
4. 输出参数依赖追溯表、漏报清单、高置信度依赖发现和修复建议。

修复优先级:

| 发现 | 建议 |
|---|---|
| `[假设]` 但依赖报告有消融/字面声明 | 改为 `📖 dep p* 表 N`, 优先修 SPEC |
| `[借鉴]` 可追溯到其他 SPEC 的原始依赖 | 补透传来源页 |
| 所有依赖报告均无支撑 | 保留 `[设计]` / `[无依据]`, 不伪造出处 |
| `SPEC.1` 缺关键依赖报告 | 补依赖报告表后重审相关参数 |

---

## §5 引擎合规

**触发**: full 必跑; spec-only 跳过.

1. **静态扫描**: 扫 `rounds/r{N}/factors/*` 与 backtest 脚本调用记录, 检查是否走 `FactorRunner.run_many` + `run_score_backtest`, 命中违规 (自写 NAV 累乘 / 自定义引擎旁路 / qlib import / 手写 forward return) 报告路径/行/类型
2. **参数一致性**: `score_params.json` / `params.json` 必须能由 `run_params_from_spec.py --require-valid` 还原; 不一致先归 §4.3, 不解释锚点
3. **Parity Check** (可选): 用 `run_score_backtest` 在临时目录按 `params.json` 重跑标准 DataFrame 产物, 与 round 内 `summary.parquet` / `ic_series.parquet` / `group_nav.parquet` 摘要级对比. PASS ≤ 1bp / WARN 1-100bp / FAIL > 100bp
4. **★ P14 深度学习训练工程合规** (条件触发): `glob **/train_*.py` 命中时, 主进程直接 Read 训练器源码, 逐条核验: (a) ep级中继保护 (`.resume.pt` 原子写入 + `start_epoch = state['epoch']+1` + 正式 ckpt 后清理) (b) GPU全调度 (epoch_loss GPU tensor + 训练循环无 `.item()`/`.cpu().numpy()` + CPU 路径仅 selftest fallback). 审计清单与执行步骤见 [[agent/skills/factor/align/references/reinforced_audit_protocol.md\|reinforced_audit_protocol.md]] §P14 + Phase C C.7. **FAIL/WARN → 阻塞上云训练, 路由回 construct 修复**

> 由 align skill 主动校验, 不走 cc_hooks 拦截路线.

---

## §6 经验启示检索 (仅 full + 有中/大偏差)

从 §3-§5 提取差距关键词, 调 `quant_core.experience.ExperienceRetriever.retrieve(phase="align", concern=...)` 检索经验库, 无匹配时 silently skip 不阻塞主流程:

- **诊断经验**: 解释当前差距的已知原因 — 用于补强 §3.6 归因证据
- **方法经验**: 处理类似差距的已知方法 — 用于调整 §3.6 优化优先级

---

## §7 ASK 触发点

**通用**:
- SPEC 参数与原文显著差异 / 原文有 SPEC 遗漏的处理细节 → AskUser 是否修正
- SPEC.7 Backtest 参数与原文或实际产物显著差异 → AskUser 是否修 SPEC.7 并重跑 backtest
- 结果差距多种可能解释 → 请用户判断优先级
- 建议修改影响核心逻辑 → 区分参数调整 vs 逻辑变更, 后者需授权
- 原文模糊无法判断 → 请用户提供上下文
- Subagent 矛盾结论 → 请用户仲裁

**§3 专属**:
- §3.1 任一锚点 `flag` (方向反 / 严重偏差) → 立即中断, 列出锚点 + 原文/实际, 请用户决策迭代方向
- §3.1.2 中间产物锚点 unmatched → 询问: 补 factor.py 中间产物输出 vs 接受未对账
- §3.2 数据合约存疑 → 是否重新数据盘点
- §3.4 隐含假设存疑 → 列出原文间接线索, 请重新决策
- §3.5 发现 SPEC 偏差 → 先修 SPEC 再改代码, 请确认方向
- §3.6 [高] 优先级建议 ≥ 3 项 → 询问优先迭代哪些

**§4 专属**:
- §4.3 `params.json` / `score_params.json` 与 SPEC.7 不一致且无显式 CLI 覆盖 → 停止解释锚点, 询问修 SPEC 还是重跑 backtest
- §4.3 原文持有期/调仓频率/执行滞后与 `rebalance_period` / `entry_lag` 映射存疑 → 请用户确认
- §4.5 ⚠️ 可疑拟合命中 → 请判定合法/违规; ❌ 违规 → 建议回退原文值
- §4.5 参数词汇表或 Backtest 参数表缺"来源页" → 补录原文位置 / 标注"原文授权样本内优化"
- **§4.6 [已修正] 漏报项 ≥ 3 项** → 请用户决定是否批量修 SPEC ([假设] → 📖 dep p*); 单项也可逐一确认
- **§4.6 [需补全] 依赖报告** → SPEC.1 缺关键依赖报告 (e.g. 系列91), 请用户决定是否补 SPEC.1 表 + 重新标该参数来源
- **§4.4/§5 P14 训练工程合规 FAIL/WARN** → 列出具体缺陷项 (缺 ep 保护 / 缺 GPU 全调度 / 实现错误), 阻塞上云训练, 请确认回 construct 修复

---

## §8 输出格式

严格按 [[agent/skills/factor/align/templates/align_report.md|align_report.md]] 模板生成. ALIGN_REPORT.md 章节与本 SKILL 一一对应 (§3 结果差距审查 + per-anchor 决策卡 / §4 SPEC 审计含 Backtest 参数对齐 / §5 引擎合规 / §6 经验启示 / 下一步路由). spec-only 模式跳过 §3 / §5 / §6.

**full 模式 r{N>1} 追加**: §7 综合结论必须包含 **轮次收敛轨迹表** — 逐 anchor 展示 r1 → r{N} 的 IC / ICIR / LS 变化 + ΔIC 列, 让改善趋势一目了然. 格式:

| anchor | factor | r1 IC | r2 IC | ... | r{N} IC | Δ(r{N} vs r1) | SPEC 容忍 | 判定 |

---

## §9 下一步路由 + 迭代原则

### §9.1 三路分流

| 路由 | 触发条件 | 说明 |
|------|---------|------|
| [[agent/skills/factor/standard/SKILL.md\|standard]] | §3.1 锚点 within ≥ 80% + 偏差 < 5% + 无重大 SPEC 修订 | 因子达标进入标准化打包 |
| [[agent/skills/factor/experience/SKILL.md\|experience]] | §3-§6 命中可复用经验/陷阱 | 落 `.data/experience/` 教训库 |
| [[agent/skills/factor/backtest/SKILL.md\|backtest]] | §4.3 发现实际产物参数与 SPEC.7 不一致, 或 SPEC.7 修正后需重跑 | 不改 factor.py, 仅重算 score/backtest 或标准回测 |
| [[agent/skills/factor/construct/SKILL.md\|construct]] | §3.1 锚点 below/flag + §3.6 [高] 优先级建议 | 回 construct 修代码/修 SPEC, 创建 r{N+1} |

多路可并行 (e.g. standard + experience 同时落).

### §9.2 迭代原则

回 [[agent/skills/factor/construct/SKILL.md|construct]] 迭代时必须遵守 [[agent/skills/factor/align/references/iteration_principles.md|iteration_principles.md]]:

- 迭代是为了**发现差异倒逼过程与原文对齐**, 不为凑指标
- 禁止在 align 后跑无 SPEC 授权的参数微调
- §4.5 已命中拟合行为时, "基于统计差距调参"类建议默认下调为 [低/慎重]

---

## §10 关联资源

> 本表是页脚汇总, 覆盖正文 wiki-link 引用的全部资源 + 上下游 skill + Python API + 派生产物. 脚本类资源附 CLI 用法.

| 类型 | 资源 | 用途 (对应章节) | CLI / 用法 |
|------|------|----------------|------------|
| 脚本 (本 skill) | [[agent/skills/factor/align/scripts/spec_diff.py\|spec_diff.py]] | 终态指标锚点对账 — 优先读 backtest `factor_quick_check.json` (不 re-run FactorRunner); 解析 `SPEC.8` 区间 + 中间锚点; 输出 ALIGN_DIFF_*.md (§3.1.1) | `python agent/skills/factor/align/scripts/spec_diff.py factor/{user}/{name} --round rN` |
| 脚本 (本 skill) | [[agent/skills/factor/align/scripts/check_spec_params.py\|check_spec_params.py]] | SPEC 参数词汇表结构化 JSON 输出 + 来源信息 (§4.2) | `python agent/skills/factor/align/scripts/check_spec_params.py {SPEC.md} [--json]` |
| 脚本 (本 skill) | [[agent/skills/factor/align/scripts/check_impl_details.py\|check_impl_details.py]] | 6 维度实现细节关键词扫描 (数据预处理/参数优化/标的筛选/调仓/资金/评价) (§4.4) | `python agent/skills/factor/align/scripts/check_impl_details.py {SPEC.md} [--json]` |
| 脚本 (本 skill) | [[agent/skills/factor/align/scripts/check_fitting_behavior.py\|check_fitting_behavior.py]] | 拟合行为审计 4 类扫描 (SPEC 参数源/版本话术/扫描类 API/可疑文件名) (§4.5) | `python agent/skills/factor/align/scripts/check_fitting_behavior.py {research_dir} [--round rN] [--json]` |
| 脚本 (本 skill) | [[agent/skills/factor/align/scripts/formula_diff.py\|formula_diff.py]] | SPEC.4 公式 vs factor.py calc AST 对比 → MATCH / PARAM_MISMATCH (§4) | `python agent/skills/factor/align/scripts/formula_diff.py {SPEC.md} {factor.py} [--json]` |
| 脚本 (上游 backtest) | [[agent/skills/factor/backtest/scripts/run_params_from_spec.py\|run_params_from_spec.py]] | 解析 SPEC.7 score/backtest 参数, 供 §4.3 与 `score_params.json` / `params.json` 对齐 | `.venv/bin/python3 agent/skills/factor/backtest/scripts/run_params_from_spec.py {SPEC.md} --require-valid` |
| 模板 | [[agent/skills/factor/align/templates/align_report.md\|align_report.md]] | ALIGN_REPORT.md 模板, full + spec-only 共用 (§8) | Read-only |
| reference (本 skill) | [[agent/skills/factor/align/references/reinforced_audit_protocol.md\|reinforced_audit_protocol.md]] | 标准增强审计协议 — quant-spec-auditor (A/B/C 组) + dependency-report-auditor (D 组) 并行调用 + 综合复审 (§4) | Read-only |
| reference (本 skill) | [[agent/skills/factor/align/references/iteration_principles.md\|iteration_principles.md]] | r2+ 回 construct 迭代时禁止凑指标的硬约束 (§9.2) | Read-only |
| skill (上游) | [[agent/skills/factor/spec/SKILL.md\|spec]] | spec-only 模式触发源 + SPEC 输入 (§1 / §9.1) | — |
| skill (上游/返工) | [[agent/skills/factor/backtest/SKILL.md\|backtest]] | full 模式 score/backtest 标准产物输入; §4.3 参数不一致时返回重跑 (§1 / §3.1 / §4.3) | — |
| skill (下游) | [[agent/skills/factor/construct/SKILL.md\|construct]] | 迭代修复 (§9.1) | — |
| skill (下游) | [[agent/skills/factor/standard/SKILL.md\|standard]] | 入库 (§9.1) | — |
| skill (下游) | [[agent/skills/factor/experience/SKILL.md\|experience]] | 经验沉淀 (§9.1) | — |
| Subagent | `quant-spec-auditor` | 标准增强审计 A/B/C 组 — SPEC 章节 vs 单一主报告 (§4.0) | Agent tool + `subagent_type="quant-spec-auditor"` |
| Subagent | `dependency-report-auditor` | 标准增强审计 D 组 — SPEC 全部 [假设]/[借鉴]/[经验值] 标注 vs 依赖报告链 + transitive 追溯 (§4.0 / §4.6) | Agent tool + `subagent_type="dependency-report-auditor"` |
| Python API | `quant_core.factor.FactorClassRegistry().discover()` | 因子族遍历 / 路径动态发现 (§4.1) | — |
| Python API | `quant_core.factor.backtest.FactorScoreBacktestParams` | SPEC.7 标准 Backtest 参数对象, §4.3 对齐目标 | — |
| Python API | `quant_core.factor.backtest.run_score_backtest` | 标准回测产物生成入口, §4.3 / §5 引擎合规目标 | — |
| Python API | `quant_core.experience.ExperienceRetriever.retrieve(phase="align", ...)` | 经验启示检索 (§6) | — |
| 输入产物 | `rounds/r{N}/factors/{FACTOR_CODE}/score_params.json` | FactorRunner 实际 score 参数 (§4.3) | — |
| 输入产物 | `rounds/r{N}/factors/{FACTOR_CODE}/params.json` | `FactorScoreBacktestParams` 实际回测参数 (§4.3) | — |
| 输入产物 | `rounds/r{N}/factors/{FACTOR_CODE}/factor_quick_check.json` | 锚点对账数据源 (§3.1) | — |
| 输入产物 | `rounds/r{N}/factors/{FACTOR_CODE}/leakage_audit.json` | EXEC_LEAKAGE 排查 (§3.1 / §3.5) | — |
| 输出产物 | `rounds/r{N}/ALIGN_REPORT.md` (full) 或 `factor/{user}/{name}/ALIGN_REPORT.md` (spec-only) | 本 skill 主输出 (§2 / §8) | — |
| 输出产物 | `rounds/r{N}/ALIGN_DIFF_{FACTOR_CODE}.md` | spec_diff.py 中间产物 (§3.1.1) | — |

> §3.2-§3.5 数据/显性/隐含/代码差距, §4 SPEC 审计部分跨章节, §5 引擎合规, §6 经验启示 **由 agent 综合 Read / Grep / Bash + quant_core API 现场判定**, 无独立脚本.
