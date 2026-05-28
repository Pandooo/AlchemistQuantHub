---
name: align
description: 因子对齐与锚点审计。对比 SPEC / 代码 / backtest 标准产物 与原始研究报告的差距 — 结果差距审查 (锚点对齐 + per-anchor 偏差审计意见) + SPEC 审计 (因子参数/Backtest参数/实现/拟合) + 引擎合规 + 经验启示。触发词：/auto-factor-replicate:align、对齐对比、研报对比、锚点对齐
argument-hint: [factor_name] [--mode spec-only|full] [--round rN]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion, Agent]
phase: null                                # 非固定阶段, 条件触发
depends-on:
  - "原始研究报告 (SPEC 含 SPEC.1 来源章节)"
  - "full 模式额外: rounds/r{N}/factors/ 已由 backtest 产出 score + 标准回测 artifacts"
produces: ["ALIGN_REPORT.md (含锚点对账表 + Backtest 参数对齐 + per-anchor 审计意见)"]
next: /auto-factor-replicate:standard | /auto-factor-replicate:experience | /auto-factor-replicate:construct | /auto-factor-replicate:backtest
skip-allowed: true                          # 无原始报告时自动跳过
---

# /auto-factor-replicate:align — 对齐对比与锚点审计

> **定位**: 复现研报场景下, 把 SPEC / 代码 / backtest 标准产物与原研报做系统化对齐, 产 Backtest 参数对齐表 + per-anchor 偏差审计意见.
> **适用**: SPEC 来源类型 = `research_replication` (含 `SPEC.1 来源` 章节).
> **不适用**: 自研因子 / matrix_derived 因子 / 缺原始研究报告 (自动跳过).
> **执行顺序** (full 模式): 先做结果差距审查 (§3) → 再做 SPEC 审计 (§4) → 引擎合规 (§5) → 经验启示 (§6). 由实际偏差倒推审计方向, 比反过来更高效.

---

## §1 前置条件

1. `factor/research/{user}/{name}/SPEC.md` 存在, 含 `SPEC.1 来源` 章节 (报告标题 / 作者 / 地址 / 关键摘录)
2. 无来源引用 → 报告 "align 不适用", 终止
3. **full 模式额外要求**:
   - `rounds/r{N}/_metadata.json.phases.factor_scores = "done"` 且 `backtest_factors = "done"`
   - `rounds/r{N}/factors/{FACTOR_CODE}/score_params.json` 与 `params.json` 至少 1 组存在 (score/backtest 实际参数源)
   - `rounds/r{N}/factors/{FACTOR_CODE}/factor_quick_check.json` 至少 1 个存在 (锚点对齐源数据)
   - `rounds/r{N}/factors/{FACTOR_CODE}/summary.parquet` / `ic_series.parquet` / `group_nav.parquet` 等标准回测产物存在
   - `rounds/r{N}/BACKTEST_REPORT.md` 存在 (round 顶层汇总)

---

## §2 运行模式

| 模式 | 触发时机 | 执行范围 | 输出位置 |
|------|---------|---------|---------|
| `spec-only` | spec 之后 | §4 SPEC 审计 (跳过 §3 / §5 / §6) | `factor/research/{user}/{name}/ALIGN_REPORT.md` |
| `full` | backtest 之后 | §3 → §4 → §5 → §6 全链路 | `factor/research/{user}/{name}/rounds/r{N}/ALIGN_REPORT.md` |

**默认**: 存在标准 score/backtest 产物 → `full`; 否则 → `spec-only`. `full` 模式更新 `_metadata.json.phases.align_full`.

### §2.1 spec-only 增强审计

spec-only 模式按 SPEC.1-SPEC.9 拆分多个独立 `quant-spec-auditor` subagent (A/B/C 三组) + **`dependency-report-auditor` subagent (D 组)** **并行审计** (共 4 组), 主进程持主报告 + 全部依赖报告 + SPEC + subagent 结果做综合复审. 协议详情见 [[agent/skills/factor/align/references/reinforced_audit_protocol.md|reinforced_audit_protocol.md]]. full 模式不走 subagent 并行, 沿用线性工作流.

**★ D 组 (2026-05-27 新增) — dependency-report-auditor 专属职责**:
- 追溯 SPEC 每个因子参数/公式/Backtest 口径的依赖报告链, 检查是否在 SPEC.1 依赖报告中有原文支撑 (页码/表格/消融实验)
- 特别捕捉错标场景: SPEC 标 `[假设]` / `[借鉴]` / `[经验值]`, **但依赖报告实际有明确消融实验或字面声明** (历史事件: `lambda_orth=1` 错标 [假设], 实际系列91 p12 表4 有 λ=0.1/1/10/100 消融, λ=1 最优)
- 输出 §4.6 依赖报告链审计章节 (与 §4.5 拟合行为审计并列), 含参数依赖追溯表 + 漏报清单 + 高置信度依赖发现

**与 quant-spec-auditor 互补**: quant-spec-auditor 横向比对 SPEC 章节 vs 单一主报告; dependency-report-auditor 纵向穿透 SPEC 参数 → 依赖报告链 → transitive 来源.

### §2.2 full 模式 r{N>1} 上轮 ALIGN_REPORT 复制起步 (减重复写作)

**触发**: full 模式启动时, 检测 `rounds/r{N-1}/ALIGN_REPORT.md` 是否存在.

**协议**:
1. **存在** → 自动 `cp rounds/r{N-1}/ALIGN_REPORT.md rounds/r{N}/ALIGN_REPORT.md` 作为起点 (不修改 r{N-1})
2. 主 agent 进入"diff 模式" — 重点改写以下章节, 而非从零生成:
   - §3.1 锚点对照表: 在已有表后追加"r{N} vs r{N-1}" 增量列
   - §3.6 per-anchor 偏差审计: 对**变化的锚点**更新, 不变的保留
   - §7 综合结论: 重写"3 轮收敛轨迹" (如 r{N-1} 已写) 或加 r{N} 行
   - §8 下一步路由: 完全重写 (基于 r{N} 实际结果)
3. **不存在** (r1 或首次 full) → 走完整模板 `templates/align_report.md` 生成
4. **r{N-1} 是 spec-only 模式** (`factor/research/{user}/{name}/ALIGN_REPORT.md` 而非 rounds 内) → 仍走完整模板, spec-only 报告结构不同, 不复制

**理由**: align(full) 报告通常 70-80% 结构稳定 (§4 SPEC 审计 / §5 引擎合规 / §6 经验启示), 只有 §3 数值锚点 + §7 结论 + §8 路由是 round-specific. 复制保留上轮 agent 的"思考结构", 改写时自然聚焦增量差异, 避免每轮从零重写浪费上下文。

**警示**: 复制不是"懒人模式" — 主 agent 必须**逐章节通读**已复制的内容, 确认仍适用 r{N}; 不适用的章节明确删/改, 不能 silently 沿用。

`SPEC.6` 因子集声明含 matrix_derived 子段 (条件触发) 存在时, 派发额外 subagent 审计:
- SPEC.6 列出的 matrix_derived 因子是否在 factor.py 中存在 (factor_code 匹配)
- 公式与原文吻合 (如有原文支撑)
- 锚点值无录入错误 (如有锚点)

---

## §3 结果差距审查 (仅 full 模式)

先做硬数值锚点对账 (§3.1) → 沿数据 → 显性 → 隐含 → 代码链条逐层排查 (§3.2-3.5) → 输出 per-anchor 审计意见 (§3.6). 由实际偏差倒推 §4 SPEC 审计的关注重点.

### §3.1 锚点对齐 (硬数值对账)

**输入源**:

| 来源 | 内容 | 解析方式 |
|---|---|---|
| `SPEC.8` 预期区间 | 终态指标区间 (IC mean / ICIR / 多空年化 / Sharpe / max_dd / 多头超额) | `spec_diff.py` 正则提取 |
| `SPEC.8` 中间锚点 | 原文表格嵌入数值 (回归 β / R² / t 值 / 分组终端净值 / 累计 IC 关键点) | `spec_diff.py` 解析 markdown 表 |
| `score_params.json` + `params.json` | `FactorRunner.run_many` score 参数 + `FactorScoreBacktestParams` 实际回测参数 | 与 `SPEC.7` + 原文三方对齐 (§4.3) |
| `factor_quick_check.json` | 实际 8 字段产物 (summary / ic / returns / performance) | 直接读 JSON |
| `leakage_audit.json` | score / forward_returns / entry_lag 时序与前视审计 | 直接读 JSON; `FAIL` 先判 HARD, 不解释为 alpha 很强 |
| `group_nav.parquet` / `group_summary.parquet` | 实际分组净值序列与分组统计 | 直接读 parquet |

**判定枚举**: ✅ within / ⬆️ above / ⬇️ below / ❌ flag (方向反 / 严重偏差) / ⚠️ unmatched

#### §3.1.1 终态指标 (自动对账)

走 [[agent/skills/factor/align/scripts/spec_diff.py|spec_diff.py]] `--round r{N}`:

1. 解析 `SPEC.8` 预期区间 + 其中能映射到标准 metric 的中间锚点
2. 读 `rounds/r{N}/factors/{FACTOR_CODE}/factor_quick_check.json` 的 summary / performance
3. 逐项判定 within / above / below / flag + 偏差幅度 %
4. 落 `rounds/r{N}/ALIGN_DIFF_{FACTOR_CODE}.md` (可直接拼入 ALIGN_REPORT.md)

> **不 re-run FactorRunner** — 因子值由 backtest 的 `run_factor.py` 一次性算清; `spec_diff.py` 缺产物时报错退出 (exit 2), 提示先跑 backtest. 显式 `--re-run` 时允许重算但不写 cache.

#### §3.1.2 中间产物 (手工对账)

`SPEC.8` 中间锚点列出的"单期回归 β / R² / t 值 / 因子构造中间量"等非标准 metric 锚点, 无法直接从 `factor_quick_check.json` 抽取. agent 手工:

1. 读 `SPEC.8` 中间锚点表格列出待对账锚点 + 原文值
2. 从 factor.py 内部逻辑反推, 提取对应中间计算产物 (在 factor.py 暴露中间值 / 单跑验证脚本 / 写入 round-local debug artifact)
3. 逐项填表

**未匹配锚点处理**: `SPEC.8` 中间锚点列出但无对应实现产物 → 标 ⚠️ unmatched, 不阻塞主流程; 在 §3.6 审计意见中标"需手工补全数据".

**输出聚合**: total_anchors / n_within / n_above / n_below / n_flag / n_unmatched. 任一 `flag` → AskUser 中断让用户决策迭代方向.

#### §3.1.3 matrix_derived 因子锚点 (SPEC.6 子段)

`SPEC.6` 因子集声明中的 matrix_derived 类若含锚点字段 (optional, 原文有则录) → 同时对账:

1. 读 `rounds/r{N}/factors/<FACTOR_CODE>/factor_quick_check.json` (与 research_replication 同路径)
2. 对照 `SPEC.6` matrix_derived 子段的锚点值, 标 ✅/⬆️/⬇️/❌
3. 写入 ALIGN_REPORT §3.1 与 research_replication 锚点并列展示

**容忍度差异化**:

| origin | 默认容忍 | 备注 |
|---|---|---|
| research_replication | IC ±0.5%, IR ±0.15, ls_ann ±2% (严格) | 终端因子, 需精确复现 |
| matrix_derived | IC ±2%, IR ±0.5 (宽松) | 中间产物, 通常不直接做策略 |

`SPEC.6` matrix_derived 子段的容忍度声明可显式覆盖默认 (e.g. 原文给出 matrix_derived 中间指标精确数值时).

**无锚点处理**: `SPEC.6` matrix_derived 子段未给锚点值 → 仅跑 backtest, 不做对账 (本因子不是终端目标, 由下游 research_replication 锚点间接验证).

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

### §3.5 偏差判定与四类归因 (强制排查顺序)

基于 §3.2-3.4 标记为 ⚠️ / ❌ 的项, **定向审查**对应代码段 (不做全量审计). 代码是否与 SPEC / 原文在数学上等价; 是否存在实现 bug (off-by-one / axis 错误 / 缺少对齐).

**强制排查顺序** (禁止直接归因"数据源差异" — 必须先排除前视/乱序与前两类才可标 `[DATA]`):

0. 先读每个 factor 的 `leakage_audit.json` 与 `factor_quick_check.checks.leakage_audit_status`。若 `FAIL`, 归因优先标 `[EXEC_LEAKAGE]`, 暂停锚点解释, 先修回测/推理时序。若指标异常强但 audit `PASS/WARN`, 再继续下表四类排查。

| 归因类 | 含义 | 排查优先级 | 因子域典型表现 (good practice: 抓量级断崖, 不固化形状) |
|--------|------|-----------|--------------|
| `[EXEC_LEAKAGE]` | 评价或推理时序泄露 (同日收益 / forward return 错位 / 推理输入乱序含未来) | **最高** | 结果异常强、回撤异常小、entry_lag=0、score 日期晚于可见数据 |
| `[DATA_CONSUME]` | 数据消费方式错误 (PIT / ffill / 字段映射 / 单位) | **最先** | 双 index matrix 手动 groupby 导致覆盖率灾难; 字段名相似但语义不同 |
| `[FACTOR_SPEC]` | 因子口径偏差 (公式差分 vs 比率 / TTM vs 单季 / 阈值) | **第二** | 比率公式分母接近 0 时爆炸; 双分支 vs 直接除覆盖率差异 |
| `[CALC_LOGIC]` | calc 计算逻辑偏差 (窗口 / 排序方向 / 缺值处理) | **第三** | window 遗漏 lookback; ascending/descending 反向; mask 顺序错 |
| `[EXEC_CONSTRAINT]` | 评价约束偏差 (回测区间 / 费率 / 基准口径) | **第四** | IC 区间与原文不一致; 分组数差异 |

> 不在 SKILL 中固化具体案例细节 — 由 `.data/experience/` 沉淀实际遇到的失败案例.

### §3.6 per-anchor 偏差审计意见

综合 §3.1 + §3.2-3.5 四类归因, **对每个超界锚点** (§3.1 判定为 above / below / flag) 给出审计意见. 每项必含 6 字段:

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

**输出**: 逐锚点 6 字段卡片 + 优化建议汇总表 (按优先级聚合, 写入 ALIGN_REPORT.md §3.6). 完整格式见 [[agent/skills/factor/align/templates/align_report.md|align_report.md]].

> **与 §4.5 顺序耦合**: §3.6 初步审计意见在 §3 完成时给出; §4.5 拟合行为审计跑完后, 若命中拟合, 在 ALIGN_REPORT 写入前回头**下调**对应锚点优先级到 [低/慎重].

---

## §4 SPEC 审计 (spec-only + full 都执行)

> full 模式下由 §3 结果差距倒推审计方向 — 集中精力查偏差锚点对应的 SPEC 章节; spec-only 模式直接全量跑.

### §4.1 跨因子一致性 (条件触发: 因子族场景)

**触发**: SPEC 标注因子族 (e.g. `因子族: 国信选股`).

通过 `FactorClassRegistry().discover()` 遍历同族因子, 对每个共享组件 (中性化方法 / winsorize 阈值 / TTM 算法 / 行业映射) 检查:
- 是否使用 `quant_core.factor.ops` 公式
- 参数值是否一致 (或有显式覆盖声明)
- 命名是否一致

不一致 → AskUser 确认.

### §4.2 SPEC-报告因子参数对齐

逐项对比 `SPEC.3` 参数词汇表 + `SPEC.4` 因子定义与原文:

1. 每个因子参数的名称 / 数值 / 单位 / 语义精确匹配
2. 因子公式中所有窗口、滞后、排序方向、归一化和后处理参数均能追溯到原文或明确标 `[假设]`
3. 所有周期性操作 (数据窗口更新 / 品种筛选更新 / 波动率调整 / 资金再平衡) 的频率与生效时点, 若属于评价/执行口径则必须同时进入 §4.3
4. 依赖报告闭包: `SPEC.1` 的依赖报告表是否存在、是否已入文献池、是否已读、是否把相关参数/模型历史/消融结论传递到 `SPEC.3/4/7/8/9`
5. 输出对齐表: ✅ 一致 / ⚠️ 偏差 / ❓ 原文模糊

### §4.3 Backtest 参数与原文/产物对齐

`SPEC.7 Backtest 参数表` 是 score + backtest 的唯一参数事实源. align 必须把**原文口径、SPEC.7、实际产物参数**做三方对齐, 防止 SPEC 已改但 round 仍沿用旧参数, 或 backtest 用 CLI/默认值悄悄改变复现口径.

**输入源**:

| 来源 | 文件/章节 | 用途 |
|---|---|---|
| 原文/依赖报告 | 主报告 + `SPEC.1` 依赖报告链 | 持有期、调仓、样本区间、股票池、基准、分组数、执行时点、剔除规则 |
| SPEC | `SPEC.7.1` score 参数 + `SPEC.7.2` `FactorScoreBacktestParams` 参数 + `SPEC.7.4` runtime inputs | 声明应当如何运行 |
| 解析器 | `run_params_from_spec.py --require-valid` | 结构化展开 SPEC.7, 明确默认/假设/CLI 覆盖来源 |
| 产物 | `score_params.json` + `params.json` + `runtime_inputs.json` + `preprocess_lineage.json` + `warnings.json` | 实际运行参数、runtime artifact、处理阶段谱系与告警 |
| 报告 | `BACKTEST_REPORT.md` / `FACTOR_REPORT.md` | 人读摘要是否与参数文件一致 |

**执行步骤**:

1. 运行参数解析器:

   ```bash
   .venv/bin/python3 agent/skills/factor/backtest/scripts/run_params_from_spec.py \
       factor/research/{user}/{name}/SPEC.md \
       --require-valid
   ```

2. 对 score 参数做三方对齐: `start` / `end` / `universe` / `ids` / `skip_post` / `close_field` / `adj_factor_field`.
3. 对 backtest 参数做三方对齐: `rebalance_period` / `entry_lag` / `n_groups` / `benchmark` / `benchmark_field` / `direction` / `universe` / `fuzzy_rebalance_start` / `winsorize_sigma` / `standardize` / `neutralize_industry` / `industry_scheme|industry_field` / `min_listing_days` / `exclude_st` / `exclude_suspended` / `exclude_untradeable` / `tradeable_field` / `st_field` / `suspended_field` / `listed_date_field` / `autocorr_lags` / `require_universe_preprocess`.
4. 对 runtime / artifact 输入做三方对齐: `training_mode` / `runtime_env` / `artifact_inputs` / `required_env`; RNN/checkpoint 类因子若原文是 inference-only, `runtime_inputs.json` 必须能追溯到 SPEC.7.4 与权重清单。
5. 把原文旧口径映射到新参数名:
   - `horizon` / `holding_period` / `调仓周期` / `持有期` → `rebalance_period`
   - `T+1 建仓` → `entry_lag=1`; `T 日收盘后形成信号、次日交易` 也等价为 `entry_lag=1`
   - `十分组` / `decile` → `n_groups=10`
   - `等权多空` / `高因子做多` / `低因子做多` → `direction` + group long/short 方向
   - `剔除 ST/停牌/未上市满 N 日/不可交易` → mask 或 backtest universe preprocess 参数
6. 审计截面处理阶段:
   - 读 factor.py `BaseFactor.post_processing`, 提取 winsorize / neutralize / standardize / ts_standardize 步骤。
   - 读 `SPEC.7.2.1 截面处理阶段声明`, 确认每个操作属于 `factor_definition` 还是 `evaluation_only`。
   - 读 `preprocess_lineage.json`, 对照实际 factor_stage / backtest_stage；若 `duplicate_check != PASS`, 必须在 ALIGN_REPORT 中给出处理域解释或要求重跑。
   - 若 factor post_process 已做同类处理, backtest 端又启用同类 preprocess, 必须有"处理域不同"解释 (如全市场定义因子 vs hs300 池内分组排序); 否则标 `[EXEC_CONSTRAINT]` 或 `[FACTOR_SPEC]`。
   - 若原文未要求评价层标准化, `SPEC.7` 必须显式写 `standardize=none`; 缺失视为 hard fail, 不允许默认 `rank_pct`。
7. 判断:
   - 原文明确但 SPEC.7 缺失或不同 → `[EXEC_CONSTRAINT]` 或 `[FACTOR_SPEC]`, 先修 SPEC.7
   - SPEC.7 与 `params.json` / `score_params.json` 不一致, 且无用户显式 CLI 覆盖记录 → `[EXEC_CONSTRAINT]`, 必须回 backtest 重跑
   - `runtime_inputs.json` 与 SPEC.7.4 不一致, 或 inference-only 缺 artifact_inputs → `[EXEC_CONSTRAINT]`, 先补权重/manifest 后重跑
   - 参数来自 runner 默认值但影响复现口径 (如 `entry_lag`, `rebalance_period`, `n_groups`, `benchmark`, `direction`, `adj_factor_field`, `winsorize_sigma`, `standardize`, universe preprocess) → 要求补入 SPEC.7, 不允许仅依赖默认
   - 原文模糊 → 标 `[假设]` 或 `[用户确认]`, 进入 ASK

**输出表**:

| 参数组 | 参数 | 原文口径 | SPEC.7 值 | 实际产物值 | 来源标注 | 判定 | 处理 |
|---|---|---|---|---|---|---|---|
| score | start/end/universe | {paper} | {spec} | `score_params.json` | 📖/[假设]/CLI | ✅/⚠️/❌/❓ | 接受/修 SPEC/重跑 backtest |
| backtest | rebalance_period/entry_lag/... | {paper} | {spec} | `params.json` | 📖/[假设]/CLI | ✅/⚠️/❌/❓ | 接受/修 SPEC/重跑 backtest |
| runtime | training_mode/artifact_inputs | {paper} | `SPEC.7.4` | `runtime_inputs.json` | 📖/[假设]/CLI | ✅/⚠️/❌/❓ | 接受/补权重/重跑 backtest |
| preprocess stage | winsorize/standardize/neutralize | {paper} | `SPEC.7.2.1` | `preprocess_lineage.json` | 📖/[假设]/CLI | ✅/⚠️/❌/❓ | 接受/修 SPEC/重跑 backtest |

### §4.4 实现细节对比

检查原文中是否有 SPEC 遗漏的关键实现细节, 7 个维度:

| # | 维度 | 检查要点 |
|---|------|---------|
| 1 | 数据预处理 | 缺失值处理 / 异常值剔除 / 复权方式 / 清洗规则 |
| 2 | 参数优化 | 样本内/外划分 / 滚动窗口优化 / 网格搜索 / 过拟合防护 |
| 3 | 标的筛选 | 流动性过滤 / 行业分布 / 上市门槛 / 池构成与更新周期 |
| 4 | 调仓与执行 | 调仓频率 / 执行价格 / 滑点假设 / 再平衡周期 |
| 5 | 资金管理 | 杠杆上限 / 风险预算 / 波动率目标 / 仓位约束与更新 |
| 6 | 评价方式 | 年化基数 (252/365) / 费用假设 / 基准选择 / 统计区间 |
| 7 | **数据过滤 mask** | `SPEC.5` ↔ factor.py `BaseFactor.masks` ↔ `SPEC.7` universe preprocess 一致性: 字段集 / rule / value / applies_to 逐项对照; 原文若提"剔除 ST/停牌/一字板"但 `SPEC.5` 或 `SPEC.7` 缺声明 → 实现细节遗漏 (高影响) |

每个遗漏项评估影响: **高** (影响收益/风险) / **中** (影响精度) / **低** (仅影响展示).

> **§4.4 #7 静态对账方法**: Read `SPEC.5` mask 表格 + `SPEC.7` universe preprocess 参数 + Read factor.py 提取 `BaseFactor.masks` (AST 即可). 逐条 mask 比对 5 字段 (field / rule / value / applies_to / name), 再核对 `params.json` 中实际剔除参数. 不一致 → 偏差归类参 §3.5 四类归因 (`[FACTOR_SPEC]` SPEC 描述错 / `[CALC_LOGIC]` 代码错 / `[EXEC_CONSTRAINT]` 回测口径错 等). 修复路径同 §3.5 (SPEC 偏差先修 SPEC 再改代码; 仅产物参数错则回 backtest 重跑).

### §4.5 参数拟合行为审计

复现合规标准 = 因子参数与 Backtest 参数一一可追溯到原文. 审查"为达到目标指标而强行拟合参数"的痕迹, 四大审计面:

| # | 审计面 | 检查要点 | 高风险判定 |
|---|--------|---------|-----------|
| A | SPEC 参数来源可追溯性 | `SPEC.3` 因子参数 + `SPEC.7` Backtest 参数有原文"来源页"或 `[假设]` 标注 | 参数无出处 |
| B | 代码参数来源一致性 | 代码数值常量匹配 SPEC + 原文, 无魔数 | 未定义的硬编码常量 |
| C | 扫描/拟合 API | `GridSearchCV` / `optuna` / 参数枚举 / 可疑文件名 | 原文未声明却出现扫描 |
| D | 拟合意图话术 | 版本历史/注释中"调至 SR X" / "假设" / "暂用" | 指标导向调整话术 |

**步骤**:
1. agent 综合 Grep + Read 扫描 SPEC.md / factor.py / 版本历史, 获取命中候选 (四大审计面对照表格化)
2. 每条命中结合原文判定: ✅ 合法 (原文授权) / ⚠️ 可疑 (AskUser) / ❌ 违规 (回退原文值)
3. 交叉核对 `SPEC.3` 参数词汇表 × `SPEC.7` Backtest 参数表 × 代码数值常量 × `params.json`, 差集每项指向原文或用户确认记录
4. 系统性违规 → 记录经验库
5. **full 模式回填**: 命中拟合行为时, 回头下调 §3.6 对应锚点优先级到 [低/慎重]

> **与 §3 区别**: §4.5 关注过程合规 (事前防范), §3 关注结果归因 (事后分析).

### §4.6 依赖报告链审计 (2026-05-27 新增, 主要 spec-only 增强审计触发)

复现合规标准 = SPEC 每个 `[假设]` / `[借鉴]` / `[经验值]` 标注必须经依赖报告链验证. 由专属 `dependency-report-auditor` subagent 在 spec-only 增强审计 D 组**并行运行** (与 A/B/C 三组 quant-spec-auditor 平行).

**审计核心问题**: SPEC 中标 `[假设] λ=1` 等表面"无依据"的参数, 是否在 SPEC.1 依赖报告链中**实际有明确支撑** (页码 + 表格 + 消融实验). 历史事件:

> rnn_multifreq_factor SPEC line 108: `lambda_orth = 1` — 📖 系列91 p12 表4 消融: λ=0.1→RankIC 19.12%/相关0.55; **λ=1→19.14%/0.28**; λ=10→19.03%/0.32; λ=100→19.02%/0.33. λ=1 同时最高 RankIC 与最低相关性.
>
> 另一 agent 复现衍生策略时把 lambda_orth 标 [假设], 漏掉了系列91 p12 表4 的明确消融证据 — D 组就是为系统性捕捉此类漏报.

**5 步审计**:
1. 解析 SPEC.1 依赖报告链 (doc_id + 路径)
2. 实际 Read 依赖报告 PDF (大 PDF 分页, 不可仅看 SPEC 嵌入摘录)
3. 提取 SPEC 全部 `[假设]/[借鉴]/[经验值]` 参数标注
4. **transitive 追溯** — 若 SPEC 标 `[借鉴自 [[other_factor]]]`, 同时读 other_factor SPEC 找原始依赖
5. 输出 4 节: 4.6.1 参数依赖追溯表 / 4.6.2 漏报清单 [已修正][需补全] / 4.6.3 高置信度依赖发现 / 4.6.4 章节小结

**修复建议优先级**:
| 发现 | 建议 SPEC 修正 | 优先级 |
|------|--------------|--------|
| `[假设]` → 依赖报告有消融实验 | `📖 dep p* 表 N` (强证据) | [高] |
| `[借鉴自 [[X]]]` → X 的 SPEC 有 `📖 系列 p*` | `📖 X dep p*` (透传依据) | [高] |
| `[假设]` → 所有依赖报告均无支撑 | 保留 `[设计]` 或 `[无依据]` (诚实标注) | [中] |
| SPEC.1 缺某依赖报告 | 补录到 SPEC.1 依赖报告表 | [中] |

**与 §4.5 区别**: §4.5 是"参数有出处吗 (横向)"; §4.6 是"依赖报告链的纵向追溯 — SPEC 自己声称的 [假设] 其实有没有支撑". 互补.

---

## §5 引擎合规

**触发**: full 必跑; spec-only 可选.

1. **静态扫描**: 扫 `rounds/r{N}/factors/*` 与 backtest 脚本调用记录, 检查是否走 `FactorRunner.run_many` + `run_score_backtest`, 命中违规 (自写 NAV 累乘 / 自定义引擎旁路 / qlib import / 手写 forward return) 报告路径/行/类型
2. **参数一致性**: `score_params.json` / `params.json` 必须能由 `run_params_from_spec.py --require-valid` 还原; 不一致先归 §4.3, 不解释锚点
3. **Parity Check** (可选): 用 `run_score_backtest` 在临时目录按 `params.json` 重跑标准 DataFrame 产物, 与 round 内 `summary.parquet` / `ic_series.parquet` / `group_nav.parquet` 摘要级对比. PASS ≤ 1bp / WARN 1-100bp / FAIL > 100bp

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
- Subagent 矛盾结论 (spec-only 增强审计) → 请用户仲裁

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

---

## §8 输出格式

严格按 [[agent/skills/factor/align/templates/align_report.md|align_report.md]] 模板生成. ALIGN_REPORT.md 章节与本 SKILL 一一对应 (§3 结果差距审查 + per-anchor 审计意见 / §4 SPEC 审计含 Backtest 参数对齐 / §5 引擎合规 / §6 经验启示 / 下一步路由). spec-only 模式跳过 §3 / §5 / §6.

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
| 脚本 (本 skill) | [[agent/skills/factor/align/scripts/spec_diff.py\|spec_diff.py]] | 终态指标锚点对账 — 优先读 backtest `factor_quick_check.json` (不 re-run FactorRunner); 解析 `SPEC.8` 区间 + 中间锚点; 输出 ALIGN_DIFF_*.md (§3.1.1) | `python agent/skills/factor/align/scripts/spec_diff.py factor/research/{user}/{name} --round rN` |
| 脚本 (本 skill) | [[agent/skills/factor/align/scripts/check_spec_params.py\|check_spec_params.py]] | SPEC 参数词汇表结构化 JSON 输出 + 来源信息 (§4.2) | `python agent/skills/factor/align/scripts/check_spec_params.py {SPEC.md} [--json]` |
| 脚本 (本 skill) | [[agent/skills/factor/align/scripts/check_impl_details.py\|check_impl_details.py]] | 6 维度实现细节关键词扫描 (数据预处理/参数优化/标的筛选/调仓/资金/评价) (§4.4) | `python agent/skills/factor/align/scripts/check_impl_details.py {SPEC.md} [--json]` |
| 脚本 (本 skill) | [[agent/skills/factor/align/scripts/check_fitting_behavior.py\|check_fitting_behavior.py]] | 拟合行为审计 4 类扫描 (SPEC 参数源/版本话术/扫描类 API/可疑文件名) (§4.5) | `python agent/skills/factor/align/scripts/check_fitting_behavior.py {research_dir} [--round rN] [--json]` |
| 脚本 (本 skill) | [[agent/skills/factor/align/scripts/formula_diff.py\|formula_diff.py]] | SPEC.4 公式 vs factor.py calc AST 对比 → MATCH / PARAM_MISMATCH (§4) | `python agent/skills/factor/align/scripts/formula_diff.py {SPEC.md} {factor.py} [--json]` |
| 脚本 (上游 backtest) | [[agent/skills/factor/backtest/scripts/run_params_from_spec.py\|run_params_from_spec.py]] | 解析 SPEC.7 score/backtest 参数, 供 §4.3 与 `score_params.json` / `params.json` 对齐 | `.venv/bin/python3 agent/skills/factor/backtest/scripts/run_params_from_spec.py {SPEC.md} --require-valid` |
| 模板 | [[agent/skills/factor/align/templates/align_report.md\|align_report.md]] | ALIGN_REPORT.md 模板, full + spec-only 共用 (§8) | Read-only |
| reference (本 skill) | [[agent/skills/factor/align/references/reinforced_audit_protocol.md\|reinforced_audit_protocol.md]] | spec-only 增强审计协议 — quant-spec-auditor (A/B/C 组) + dependency-report-auditor (D 组) 并行调用 + 综合复审 (§2.1 / §4.6) | Read-only |
| reference (本 skill) | [[agent/skills/factor/align/references/iteration_principles.md\|iteration_principles.md]] | r2+ 回 construct 迭代时禁止凑指标的硬约束 (§9.2) | Read-only |
| skill (上游) | [[agent/skills/factor/spec/SKILL.md\|spec]] | spec-only 模式触发源 + SPEC 输入 (§1 / §9.1) | — |
| skill (上游/返工) | [[agent/skills/factor/backtest/SKILL.md\|backtest]] | full 模式 score/backtest 标准产物输入; §4.3 参数不一致时返回重跑 (§1 / §3.1 / §4.3) | — |
| skill (下游) | [[agent/skills/factor/construct/SKILL.md\|construct]] | 迭代修复 (§9.1) | — |
| skill (下游) | [[agent/skills/factor/standard/SKILL.md\|standard]] | 入库 (§9.1) | — |
| skill (下游) | [[agent/skills/factor/experience/SKILL.md\|experience]] | 经验沉淀 (§9.1) | — |
| Subagent | `quant-spec-auditor` | spec-only 并行审计 A/B/C 组 — SPEC 章节 vs 单一主报告 (§2.1) | Agent tool + `subagent_type="quant-spec-auditor"` |
| Subagent | **`dependency-report-auditor`** (2026-05-27 加) | spec-only 并行审计 D 组 — SPEC 全部 [假设]/[借鉴]/[经验值] 标注 vs 依赖报告链 + transitive 追溯 (§2.1 / §4.6) | Agent tool + `subagent_type="dependency-report-auditor"` |
| Python API | `quant_core.factor.FactorClassRegistry().discover()` | 因子族遍历 / 路径动态发现 (§4.1) | — |
| Python API | `quant_core.factor.backtest.FactorScoreBacktestParams` | SPEC.7 标准 Backtest 参数对象, §4.3 对齐目标 | — |
| Python API | `quant_core.factor.backtest.run_score_backtest` | 标准回测产物生成入口, §4.3 / §5 引擎合规目标 | — |
| Python API | `quant_core.experience.ExperienceRetriever.retrieve(phase="align", ...)` | 经验启示检索 (§6) | — |
| 输入产物 | `rounds/r{N}/factors/{FACTOR_CODE}/score_params.json` | FactorRunner 实际 score 参数 (§4.3) | — |
| 输入产物 | `rounds/r{N}/factors/{FACTOR_CODE}/params.json` | `FactorScoreBacktestParams` 实际回测参数 (§4.3) | — |
| 输入产物 | `rounds/r{N}/factors/{FACTOR_CODE}/factor_quick_check.json` | 锚点对账数据源 (§3.1) | — |
| 输入产物 | `rounds/r{N}/factors/{FACTOR_CODE}/leakage_audit.json` | EXEC_LEAKAGE 排查 (§3.1 / §3.5) | — |
| 输出产物 | `rounds/r{N}/ALIGN_REPORT.md` (full) 或 `factor/research/{user}/{name}/ALIGN_REPORT.md` (spec-only) | 本 skill 主输出 (§2 / §8) | — |
| 输出产物 | `rounds/r{N}/ALIGN_DIFF_{FACTOR_CODE}.md` | spec_diff.py 中间产物 (§3.1.1) | — |

> §3.2-§3.5 数据/显性/隐含/代码差距, §4 SPEC 审计部分跨章节, §5 引擎合规, §6 经验启示 **由 agent 综合 Read / Grep / Bash + quant_core API 现场判定**, 无独立脚本.
