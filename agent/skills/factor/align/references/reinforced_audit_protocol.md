# 标准增强审计协议 (Reinforced Audit Protocol)

> **单源定义**: 本文件是 align §4 SPEC 审计的标准增强审计协议。`spec-only` 与 `full` 都按本协议执行, 区别只在于 `full` 额外注入 §3 失败锚点和 round 产物。
>
> **设计理念**: API 成本不敏感，准确性优先。用隔离 subagent 专注审阅 SPEC 章节细节, 最后由主进程拿 SPEC、报告、依赖报告、subagent 结果与 full 模式 round 产物做完整复审。

---

## 1. 章节审计注册表

对 SPEC 的每个 `##` 级章节，注册审计焦点和是否需要 subagent。

| Section ID | Section Title | 审计焦点 | subagent 分组 |
|------------|--------------|---------|------|
| SPEC.1 | 来源 | 报告元数据、文献 ID、依赖报告表、页码摘录是否与报告原文一致 | **A** (轻量组) |
| SPEC.2 | 经济逻辑 | 核心假设、超额收益来源、失效条件是否与报告理论框架一致 | **A** |
| SPEC.9 | 前视偏差清单 | 每项检查是否覆盖报告时间声明, 是否遗漏前视风险 | **A** |
| SPEC.3 | 参数词汇表 | 每个参数名/值/单位/约束/来源页是否与报告一致 | **B** (核心组) |
| SPEC.4 | 因子定义 | 公式/伪代码/时间对齐声明是否与报告方法论一致 | **B** |
| SPEC.6 | 因子集声明 | factor_code / origin / matrix_derived 角色与拓扑是否与 SPEC 和代码一致 | **B** |
| SPEC.5 | 数据合约 | 输入输出 schema、matrix 字段映射、Mask 声明是否与报告数据描述一致 | **C** (数据组) |
| SPEC.7 | Backtest 参数表 | score/backtest/runtime 参数是否与原文口径和产物参数一致 | **C** |
| SPEC.8 | Backtest 预期 | 预期指标和中间锚点来源是否可追溯; full 模式重点追失败锚点 | **C** |
| §FIT | 参数拟合行为审计 | 反过拟合: SPEC 参数出处可追溯 / 代码与 SPEC 一致 / 扫描类 API 合规 / 拟合意图话术 | **C** |
| §DEP | **依赖报告链审计** | **追溯 SPEC 每个 [假设]/[借鉴]/[经验值] 标注, 检查是否在 SPEC §1 依赖报告链中其实有原文支撑 (页码/表格/消融实验)** | **D** (依赖组) |
| §P14 | **深度学习训练工程合规审计** | 当项目含 `train_*.py` (深度学习训练器) 时必须审计: (1) ep级中继保护 — `.resume.pt` 原子写入 + `start_epoch = state['epoch']+1`; (2) GPU全调度 — epoch_loss 累积为 GPU tensor + 训练循环无 `.cpu().numpy()`/`.item()` host 传输 | **主进程** (C 组补充) |
| 版本历史 | 版本记录 | — | **跳过** |

> **★ subagent 分组说明 (3 → 4 组, 2026-05-27 加 D 组)**:
> - **A 轻量组** (SPEC.1/2/9): 来源 + 经济逻辑 + 前视清单, 审计量小, 合并避免 stall
> - **B 核心组** (SPEC.3/4/6): 参数 + 公式 + 因子集, 是 align 核心审计, 上下文强关联 (公式引用参数)
> - **C 数据组** (SPEC.5/7/8/§FIT): 数据合约 + Backtest 参数 + 预期锚点 + 拟合行为, 上下文强关联 (数据支撑回测)
> - **D 依赖组** (§DEP): 依赖报告链追溯, 由专属 `dependency-report-auditor` subagent 处理 (非 quant-spec-auditor). 与 A/B/C 并行
>
> **★ D 组诞生背景 (2026-05-27)**:
> 用户发现 agent 复现某策略时, SPEC 把 `lambda_orth=1.0` 标 `[假设] 借鉴 [[rnn_multifreq_factor]]`, 但 rnn SPEC 第108行明确写: `📖 系列91 p12 表4 消融 λ=0.1/1/10/100 → λ=1 最优`. **即依赖报告其实有明确消融实验**, SPEC 错标 [假设] 是因为 agent 没追溯依赖链. 此类错标会:
> - 让后续审计者误以为参数可调
> - 导致后续 agent 重复无意义的消融
> - 复现忠诚度信任度降低
>
> D 组的存在是为了系统性避免此类漏报. 任何 `[假设]` / `[借鉴]` / `[经验值]` 标注都被强制穿透依赖报告链验证.

---

## 2. Subagent 调用模板

A/B/C 三组使用 `quant-spec-auditor` subagent (单一主报告 vs SPEC 章节对齐);
**D 组使用 `dependency-report-auditor` subagent** (整条依赖报告链 vs SPEC 全部参数追溯).
两个 subagent 并行调用, 互补.

### 2.1 quant-spec-auditor 调用方式 (A/B/C 组)

```
Agent({
  description: "SPEC §${section_id} 审计 — ${section_title}",
  subagent_type: "quant-spec-auditor",
  prompt: `
    你是 SPEC 审计专家。你的唯一任务是对比 SPEC 的一个特定章节与原始研究报告，
    找出参数偏差、实现细节遗漏和语义不一致。

    ## 审计范围

    **仅审计 SPEC 的 §${section_id} ${section_title} 章节**。不要审计其他章节的内容。
    但你可以在报告全文中搜索与本章节相关的所有内容（报告内容与 SPEC 章节不是 1:1 映射）。

    ## SPEC 章节内容

    \`\`\`
    ${section_content}
    \`\`\`

    ## 原始报告内容

    ${report_content}

    ## 审计检查清单

    ${audit_checklist}

    ## 审计要求

    1. 逐项对比 SPEC 章节中的每个声明与原始报告
    2. 对每个参数/声明标注状态:
       - ✅ 一致 — SPEC 与报告完全匹配
       - ⚠️ 偏差 — SPEC 与报告有明确差异（标注差异内容）
       - ❓ 原文模糊 — 报告中表述不清晰，SPEC 做了合理推断（标注推断依据）
       - ❌ SPEC遗漏 — 报告中有但 SPEC 该章节未覆盖的内容
    3. 对 ⚠️ 和 ❌ 项评估影响等级:
       - 高: 直接影响策略收益/风险计算（如公式错误、参数值偏差、时间对齐错误）
       - 中: 可能影响结果精度（如费用假设、年化基数、阈值差异）
       - 低: 仅影响展示而非逻辑（如表头名称、格式差异）
    4. 特别关注:
       - 数值精度（20日 vs 20根K线 vs 20个交易日）
       - 单位一致性（% vs 小数、年化 vs 非年化）
       - 周期定义（更新频率、生效时点、T vs T-1 vs T+1）
       - 语义歧义（同名不同义的参数）
       - 隐含假设（报告未显式说明但从上下文可推断的设定）
    5. 如发现报告中有相关内容但 SPEC 该章节未覆盖，列为 "建议补充项"

    ## 输出格式 (严格 Markdown)

    ### §${section_id} ${section_title} — 审计结果

    #### 逐项对比

    | # | 检查项 | SPEC 值 | 报告值 | 报告位置 | 状态 | 影响 | 备注 |
    |---|--------|---------|--------|---------|------|------|------|
    | 1 | ... | ... | ... | 第X页/§Y | ✅/⚠️/❓/❌ | 高/中/低/— | ... |

    #### 建议补充项

    | # | 报告中的内容 | 报告位置 | 影响 | 建议补充到SPEC的位置 |
    |---|-------------|---------|------|-------------------|
    | 1 | ... | 第X页/§Y | 高/中/低 | §N 的哪个子节 |

    #### 章节小结

    - 对齐率: X/Y 项一致
    - 偏差项: N 项（M 项高影响）
    - 遗漏项: K 项
    - 整体评估: 一句话总结
  `
})
```

### 上下文变量说明

| 变量 | 来源 | 说明 |
|------|------|------|
| `section_id` | 章节审计注册表 | §0 / §1 / ... / §6 |
| `section_title` | SPEC.md 章节标题 | "来源" / "经济逻辑" / ... |
| `section_content` | SPEC.md 对应章节全文 | 从 `## N.` 到下一个 `## ` 之间的内容 |
| `report_content` | 原始研究报告 | 报告全文（PDF 提取文本或 SPEC 中嵌入的摘录） |
| `audit_checklist` | 下方 §3 章节审计清单 | 按 section_id 查表注入 |

### 2.2 dependency-report-auditor 调用方式 (D 组)

D 组 subagent 与 A/B/C 平行调用, 但**输入完全不同**: 不是单一章节而是 SPEC §1 依赖报告链 + SPEC 全部参数.

```
Agent({
  description: "SPEC §DEP 依赖报告链审计 — 追溯所有 [假设]/[借鉴]/[经验值] 标注",
  subagent_type: "dependency-report-auditor",
  prompt: `
    你是依赖报告链审计专家. 唯一任务: 追溯 SPEC 的每个参数/公式/设计决策,
    检查是否在 SPEC §1 依赖报告链中有原文支撑 (页码/表格/消融实验),
    防止把"实际有明确支撑的值"误标为 [假设] / [经验值] / [借鉴].

    ## SPEC 全文 (含 §1 依赖报告表)

    \`\`\`
    ${spec_full_content}
    \`\`\`

    ## SPEC §1 依赖报告路径清单

    ${dep_reports_paths}

    ## 主报告路径 (作对照, 非主审计对象)

    ${main_report_path}

    ## 同族 SPEC (用于 transitive 追溯, 若 SPEC §1 标 [借鉴自 [[other_factor]]] 则需读)

    ${sibling_specs}

    ## 审计检查清单

    ${dep_audit_checklist}

    ## 输出格式

    严格按 dependency-report-auditor.md 中定义的 5 节输出 (5.1 参数依赖追溯表 / 5.2 漏报清单 / 5.3 高置信度依赖发现 / 5.4 章节小结).
  `
})
```

### D 组上下文变量说明

| 变量 | 来源 | 说明 |
|------|------|------|
| `spec_full_content` | SPEC.md 全文 | 含 §0/§1 来源 + §3 参数 + §4 信号定义所有参数标注 |
| `dep_reports_paths` | SPEC §1 依赖报告表 | 解析 doc_id → `.data/literature/docs/manual/{doc_id}.pdf` 路径列表 |
| `main_report_path` | `SPEC.1 来源` | 主报告 PDF 路径 (供对照, 非主审计对象) |
| `sibling_specs` | SPEC §1 transitive 引用 | 若 SPEC §3 标 `[借鉴自 [[rnn_multifreq_factor]]]`, 注入 rnn_multifreq_factor 的 SPEC.md 内容 |
| `dep_audit_checklist` | 下方 §3 章节 §DEP 审计清单 | 固定内容 |

---

## 3. 章节审计清单

每个章节类型的具体检查项，注入 subagent 模板的 `${audit_checklist}` 变量。

### §0 来源

```
- [ ] 报告标题与 PDF/原文标题完全匹配
- [ ] 作者/机构名称正确
- [ ] 日期格式为 YYYY-MM-DD 且与报告发布日期一致
- [ ] 文件路径/URL 存在且可访问
- [ ] "关键章节摘录" 中的页码/章节号与报告实际页码对应
- [ ] 复现起止时间 ≠ 报告发布时间（应为报告中的回测区间）
- [ ] 嵌入的原文引用与报告原文逐字比对无偏差
```

### §1 经济逻辑

```
- [ ] 核心假设与报告理论框架一致（用词和逻辑方向匹配）
- [ ] "超额收益来源" 的描述覆盖报告中所有收益归因解释
- [ ] "预期行为" 描述与报告结论/回测结果叙事一致
- [ ] "失效条件" 在报告中有提及或可从上下文合理推断
- [ ] 无报告未提及的经济假设被引入（无自创理论）
- [ ] 信号过滤逻辑（如有）与报告方法论一致
```

### §2 参数词汇表

```
- [ ] 每个参数名称与报告用词一致（或有明确的映射说明）
- [ ] 每个参数数值精确匹配报告（不是近似值）
- [ ] 单位列填写正确（日/交易日/bar/% 等）
- [ ] 约束列非空且与报告约束条件一致
- [ ] 来源页标注正确（页码/章节号指向报告中参数出处）
- [ ] 参数分组（2.1, 2.2, ...）逻辑合理，无遗漏参数
- [ ] 无报告中未提及的参数被引入（无自创参数）
- [ ] 周期类参数（更新频率、窗口长度）与报告描述一致
```

### §3 信号定义

```
- [ ] 每个公式与报告中对应公式完全一致（变量名、运算符、常数）
- [ ] 伪代码逻辑与报告方法论步骤顺序一致
- [ ] 时间对齐声明（T日计算/T+1执行）与报告一致
- [ ] 所有使用的变量在 §2 参数词汇表中有定义
- [ ] 数据输入（3.0 子节）与报告数据描述一致
- [ ] NaN/缺失值处理方式与报告一致（或报告未提及则标注 ❓）
- [ ] rolling/expanding 窗口的边界处理与报告一致
- [ ] 多步信号流水线的中间步骤无遗漏
- [ ] 截面操作（rank/zscore/winsorize）的范围和方式与报告一致
```

### §4 回测区间与预期

```
- [ ] 回测起止日期与报告评测周期一致
- [ ] 调仓频率与报告一致
- [ ] 预期指标（Sharpe/IC/Calmar 等）的值或范围与报告结果一致
- [ ] 费用假设与报告一致
- [ ] 基准选择与报告一致
- [ ] 如有分年度/分区间统计，区间划分与报告一致
```

### §5 数据合约

```
- [ ] 输入数据源（gild/wind/ifind/ricequant）与报告数据说明匹配
- [ ] 字段名映射正确（报告列名 → 本地列名）
- [ ] 数据频率（日度/月度/tick）与报告一致
- [ ] 输出产物 schema 能支撑 §3 中的信号计算
- [ ] 数据源替换（如用 gild 替代 Wind）有标注且影响已评估
- [ ] 数据缺口/限制有标注
```

### §6 前视偏差清单

```
- [ ] 每个已列风险点与报告时间声明交叉验证
- [ ] 报告方法论隐含的前视风险是否都已覆盖（如 walk-forward、样本划分）
- [ ] 风险等级（低/中/高）评估合理
- [ ] 缓解措施具体可执行（不是空泛描述）
- [ ] 无遗漏的前视偏差风险（对照 common_bugs.md 检查）
```

### §FIT 参数拟合行为审计

本章节没有固定的 SPEC 文本 ——subagent 的输入材料是：
- `section_content`: 由 `check_fitting_behavior.py --json` 输出的命中列表（findings 数组）
- 额外附带 SPEC 参数词汇表（`check_spec_params.py --json`）便于 cross-check
- `report_content`: 原文, 供判断每条命中在原文中是否有支撑

审计检查清单:

```
- [ ] A. 参数出处可追溯: SPEC 参数词汇表"来源页"列每一行都非空、非"自研/经验值/N/A/暂定"
- [ ] A. 无"代码有而 SPEC 无"的硬编码参数 (magic number); 若有, 必须要求补录到 SPEC 或回退
- [ ] B. 代码数值常量与 SPEC 参数词汇表一一对应, 精确一致 (含单位)
- [ ] C. `itertools.product` / `GridSearchCV` / `optuna` / `hyperopt` / `ray.tune` 等扫描 API 仅在原文明确声明"样本内优化"时允许
- [ ] C. `for x in np.linspace/np.arange/[列表]` 式枚举: 若是原文声明的多窗口特征族, 标 ✅ 并在报告中给出原文位置; 否则标 ⚠️ 或 ❌
- [ ] C. 文件名为 tune.py / sweep.py / grid_search.py / optimize.py / calibrate.py / hparam.py 的脚本, 除非 archive 前清理, 一律 ❌
- [ ] D. SPEC 版本历史中不得出现 "为匹配原文/基准/目标调整到 X"、"Sharpe 不够调大 lookback"、"调至达到 SR X" 等表述
- [ ] D. 代码注释中的"假设/暂用/试试/调参/tune/magic"是否为合法的 placeholder? 或属于拟合动作?
- [ ] D. BACKTEST_REPORT.md 的迭代记录中, 参数修改理由是否全部基于原文细节, 无基于统计差距的逆向调参
- [ ] 每条命中必须给出 ✅ 合法 / ⚠️ 可疑 / ❌ 违规 判定, 并附原文位置或"无支撑"声明
- [ ] 违规项给出明确回退建议 (原文值 + 原文位置)
```

特别提示:
- `check_fitting_behavior.py` 产出的是**候选信号**, 不是违规判决。subagent 的核心工作是对每条候选结合原文判定。
- 严禁默认把所有命中都标 ❌; 也严禁默认把所有命中都标 ✅。必须逐条在原文中找依据。

### §DEP 依赖报告链审计 (D 组)

由 `dependency-report-auditor` subagent 处理 (非 quant-spec-auditor). 审计清单:

```
- [ ] 提取 SPEC §1 全部依赖报告 (doc_id + 标题 + 路径)
- [ ] 对每个依赖报告 PDF 实际 Read (大 PDF 分页, 不可只看 SPEC 嵌入摘录)
- [ ] 提取 SPEC 全部参数 (§3 / §4 等), 标注其当前来源 (📖 p* / [假设] / [借鉴] / [经验值] / [设计])
- [ ] 对每个 [假设] / [借鉴 X] / [经验值] / [暂用] 标注的参数:
    - [ ] 在 SPEC §1 所有依赖报告中主动检索 (即使 SPEC 已经标 [假设])
    - [ ] 若标 [借鉴自 [[other_factor]]], 必须读 other_factor 的 SPEC 找其原始依赖, transitive 追溯
    - [ ] 检查依赖报告是否有: (a) 字面声明该参数值 (b) 消融实验表格 (c) 选择讨论章节
- [ ] 区分证据等级: 强 (消融) / 中 (字面声明) / 弱 (隐含可推断) / 无
- [ ] 输出 5.1 参数依赖追溯表 (含 SPEC 数值 / 当前标注 / 找到的支撑 / 建议修正后标注)
- [ ] 输出 5.2 漏报清单 [已修正] — SPEC 错标 [假设] 但依赖报告实际有支撑的参数
- [ ] 输出 5.2 漏报清单 [需补全] — SPEC 有此参数但 §1 依赖报告列表缺对应报告
- [ ] 输出 5.3 高置信度依赖发现 — 依赖报告中发现的 SPEC 未引用的关键证据
- [ ] 章节小结: 追溯 X 项 / 找到支撑 Y 项 (强 A 中 B 弱 C) / 无支撑 Z 项 / 错标修正 N 项
```

特别提示 (与 §FIT 同):
- 任何 [假设] 都必须主动验证, 不能信任 SPEC 已有的标注
- 必须穿透 transitive 依赖 (借鉴自 X → X 又借鉴自 Y → 追到 Y 的原文)
- 必须实际 Read PDF 表格, 不能仅看 SPEC 中嵌入的简短摘录
- 输出仅是建议表 (不写 SPEC), 由主进程综合复审后决定是否采纳

### §P14 深度学习训练工程合规审计 (主进程执行, 非 subagent)

> **触发条件**: 项目目录 (含子目录) 存在 `train_*.py` 文件。无训练器 → 跳过本节。
>
> **执行方**: 主进程在 Phase C 综合复审中直接执行, 不派发 subagent。原因: 需要读取训练器源码做代码级审查, 不适合 SPEC-vs-报告 对比模式。
>
> **依据**: AGENTS.md P14 — "任何含 train_*.py 的深度模型研究项目, 其训练器**必须**实现两项工程能力, 不可降级为'实现细节'或'工程优化'"。

审计检查清单:

```
- [ ] 触发判定: glob `**/train_*.py` 在 research 目录下是否存在; 不存在 → 跳过本节, 标 "N/A (非深度学习项目)"
- [ ] **ep级中继保护**:
    - [ ] 训练循环内每个 epoch 末保存 `.resume.pt` (model + optimizer + early-stop 状态)
    - [ ] `.resume.pt` 使用原子写入: 写 `.tmp` → `os.replace` (不能直接 `torch.save` 覆盖)
    - [ ] 重启时 `start_epoch = state['epoch'] + 1` (不能用 `patience_counter + 1` — 后者在训练顺利时 patience=0 导致从 ep1 重跑)
    - [ ] 正式 checkpoint 保存后删除 `.resume.pt` (避免残留)
    - [ ] _atomic_save helper 或等价原子写入函数存在
- [ ] **GPU全调度**:
    - [ ] 训练数据常驻 GPU (pack features/y → device, 不在循环内反复传输)
    - [ ] epoch_loss 累积为 GPU tensor (`epoch_loss + loss.detach()`), epoch 末 `.cpu().item()` 同步一次 (不能每 batch `loss.item()` 触发 CPU-GPU 同步)
    - [ ] 训练循环内无 `.cpu().numpy()` 调用 (样本构建/数据预处理全 torch 算子, CPU 路径仅作 selftest fallback)
    - [ ] 无 `np.isfinite(tensor.cpu().numpy())` 模式 (用 `torch.isfinite(tensor)` 替代)
    - [ ] CPU/GPU bifurcation: `device.type != "cuda"` 时走 numpy/CPU 路径 (selftest 场景), GPU 可用时全 GPU
- [ ] **selftest 覆盖**: selftest 命令包含训练循环验证 (不止模型前向传播), 验证 atomic save + resume 加载
```

判定:
- ❌ FAIL: 缺 ep 级中继保护 或 缺 GPU 全调度 → 阻塞上云训练, 必须回 construct 修复
- ⚠️ WARN: 有框架但实现有缺陷 (如 `start_epoch` 用 `patience_counter` 或非原子写入) → 阻塞上云, 回 construct 修复
- ✅ PASS: 两项均正确实现

> **历史教训** (2026-07-09): ht_fullfreq_chip 项目 construct 阶段写了 `resume_path` 和 `epoch_loss` 框架, 但 (1) `start_epoch = patience_counter + 1` 导致训练顺利时从 ep1 重跑 (2) `torch.save` 无原子写入 (3) `epoch_loss += loss.item()` 每 batch 同步. 三项在 align 被用户发现而非 agent 自查. 根因: construct 时未将 P14 当作硬约束逐条核验。

---

## 4. 执行流程

### 准备阶段

1. **Read SPEC.md 全文**，按 `## N.` 标题解析章节边界，提取每个章节的内容
2. **Read 原始报告内容**: 通过 `SPEC.1 来源` 的来源引用定位报告文件（PDF → Read 提取文本；或使用 SPEC 中嵌入的原文摘录）
3. **解析 `SPEC.1` 依赖报告链** — 提取所有 doc_id, 定位 `.data/literature/docs/manual/{doc_id}.pdf` 路径列表; 若 SPEC 标 `[借鉴自 [[other_factor]]]`, 同时收集 sibling SPEC 路径
4. **运行预处理脚本** (辅助结构化):
   - `python skills/align/scripts/check_spec_params.py SPEC.md --json` → 参数结构化 JSON
   - `python skills/align/scripts/check_impl_details.py SPEC.md --json` → 6 维度覆盖基线
   - `python skills/align/scripts/check_fitting_behavior.py research/{path} --json` → §FIT subagent 输入素材（spec-only 不带 `--round`; full 需补 `--round rN`）
5. 确认章节列表与注册表匹配，跳过 "版本历史"；§FIT 章节的 `section_content` 直接注入上一步 JSON 输出

### Phase B: 逐组 Subagent 派发 (4 组并行)

1. **A/B/C 组** (quant-spec-auditor): 对注册表中 A/B/C 组 SPEC 章节 + §FIT, 填充模板 (`section_id`, `section_title`, `section_content`, `report_content`, `audit_checklist`), 调用 Agent tool 派发 quant-spec-auditor
2. **★ D 组 (dependency-report-auditor)**: 填充 §2.2 模板 (`spec_full_content`, `dep_reports_paths`, `main_report_path`, `sibling_specs`, `dep_audit_checklist`), 调用 Agent tool 派发 **dependency-report-auditor**
3. **并行说明**: A/B/C 组各自独立, D 组也完全独立 (输入材料不同). 在单条消息中同时发出 A+B+C+D 四个 Agent 调用以实现并行
4. **收集结果**:
   - A/B/C 组各返回章节审计结果 (Markdown 逐项对比表 + 建议补充项 + 章节小结)
   - D 组返回 §5.1 参数依赖追溯表 + §5.2 漏报清单 + §5.3 高置信度依赖发现 + §5.4 章节小结

### Phase C: 主进程综合复审

**手持三份材料**: (a) 原始报告全文, (b) SPEC 全文, (c) 全部 subagent 审计结果

**这不是摘要汇总，而是一次完整的重新审计**，重点执行三件 subagent 做不到的事:

#### C.1 跨章节一致性检查

- **参数一致性**: `SPEC.4` 因子定义中引用的每个参数, 在 `SPEC.3` 参数词汇表中有对应定义, 且值一致
- **周期一致性**: `SPEC.3` 的更新频率参数、`SPEC.4` 的计算时序、`SPEC.7` 的调仓频率、`SPEC.5` 的数据频率必须互相兼容
- **数据一致性**: `SPEC.4` 的数据输入引用与 `SPEC.5` 的数据合约 schema 对应
- **时间一致性**: `SPEC.7/8` 的回测区间与 `SPEC.1` 报告评测周期一致

#### C.2 Subagent 矛盾消解

- 扫描所有 subagent 结果，检查是否有两个 subagent 对同一报告内容给出矛盾结论
- 如有矛盾: 用 AskUserQuestion 列出矛盾点，请用户仲裁

#### C.3 覆盖空白检测

- 对比报告内容与所有 subagent 的 "报告位置" 引用，识别报告中被所有 subagent 忽略的段落
- 对遗漏段落评估: 是否包含与 SPEC 相关的实质性内容
- 如有实质性遗漏: 标注为 "覆盖空白"，建议补充到 SPEC 的哪个章节

#### C.4 数据合约与实现细节综合检查

以 subagent 发现为基础，做完整的 6 维度实现细节对比（数据预处理 / 参数优化 / 标的筛选 / 调仓与执行 / 资金管理 / 评价方式）。这些维度跨越多个 SPEC 章节，只有主进程持有全文时才能完整评估。

#### C.5 ★ D 组依赖报告链综合复审 (2026-05-27 加)

dependency-report-auditor subagent 已对每个 [假设]/[借鉴]/[经验值] 参数追溯依赖报告链, 主进程**进一步**:

- **依赖链闭环**: 对 D 组列出的 "已修正" 漏报项 (SPEC 错标 [假设] 但依赖报告有支撑), 主进程亲自验证 — Read 对应依赖报告 PDF 的具体页码/表号, 确认 D 组发现属实
- **transitive 完整性**: 若 SPEC 标 `[借鉴自 [[other_factor]]]`, 主进程检查 D 组是否真的追溯到 other_factor 的原始依赖 (不止于"借鉴 X 即可")
- **SPEC §1 依赖报告列表完整性**: 若 D 组发现"应补的依赖报告", 主进程评估是否合理, 列入 §8 下一步路由 (建议补 SPEC §1)
- **修正建议优先级**: 把 D 组 §5.2 [已修正] 项按"修正后对复现忠诚度影响"排序, 高优先级在 ALIGN_REPORT 中突出
- **跨章节交叉**: 若 D 组发现的某参数在 §FIT subagent 也命中 "[假设] 但代码硬编码", 应合并为同一条 (避免重复)

复审输出写入 ALIGN_REPORT **§4.6 依赖报告链审计**。

#### C.6 参数拟合行为综合复审

§FIT subagent 对脚本命中做了逐条判定，但**拟合是一种跨章节、跨产物的系统性偏离**，必须由主进程在持有 SPEC 全文 + 原文 + 代码树 + 版本历史的情况下再过一遍:

- **参数闭环**: 取 `check_spec_params.py` 输出的参数集合 × 代码 grep 到的数值常量集合, 做对称差集。差集中的每一项都要能指向原文位置, 否则升级为违规。
- **版本轨迹**: 读 SPEC `## 版本历史` 章节 + `git log --oneline -- research/{path}/SPEC.md`, 审查参数值随版本变化的轨迹是否与原文细节调整对应 (而非指标导向); 特别关注"第二版把 lookback 从 20 改到 22"这种没有原文依据的轻微漂移。
- **轮次轨迹** (仅 full 模式): 读 `rounds/r*/BACKTEST_REPORT.md` 的 *迭代记录 / 改动项*, 要求每个改动都有原文位置引用; 若某轮之间仅改参数值却无原文依据, 标记为违规。
- **策略族偏移** (若存在族): 跨策略比较同类参数, 同族内无故的参数漂移视为违规征兆。
- **裁决**: 基于以上四点, 把 §FIT subagent 的判定结果**校准**:
  - subagent 标 ✅ 但主进程发现跨章节不闭环 → 降级为 ⚠️ 或 ❌
  - subagent 标 ❌ 但主进程在原文中找到明确支撑 → 升级为 ✅ 并在 "[综合复审覆盖]" 中说明

复审输出写入 ALIGN_REPORT **§4.5 参数拟合行为审计**。

#### C.7 ★ 深度学习训练工程合规审计 (§P14, 2026-07-09 加)

> **触发条件**: `glob **/train_*.py` 在 `factor/{user}/{name}/` 下命中任何文件。非深度学习项目跳过本节。

主进程直接 Read 每个 `train_*.py` 文件, 逐条核对 §P14 审计清单:

1. **ep级中继保护**:
   - Grep `resume_path` / `.resume.pt` — 确认存在
   - Grep `torch.save` — 检查是否直接写 `.resume.pt` (应通过 `_atomic_save` 写 tmp→os.replace)
   - Grep `start_epoch` / `start_ep` — 确认用 `state['epoch'] + 1` 而非 `patience_counter + 1`
   - Grep `resume_path.unlink()` — 确认正式 checkpoint 后清理

2. **GPU全调度**:
   - Grep `\.item\(\)` — 训练循环内不应出现 (仅 epoch 末 val_ic 或 logging 允许)
   - Grep `\.cpu\(\)\.numpy\(\)` — 训练循环和样本构建函数内不应出现
   - Grep `epoch_loss` — 确认初始化为 `torch.tensor(0.0, device=device)` 而非 `0.0`
   - Grep `np\.isfinite.*\.cpu` — 不应出现 (应用 `torch.isfinite`)

3. **selftest 覆盖**:
   - 确认 selftest 函数包含训练循环验证 (不止模型前向传播)
   - 确认 selftest 验证 atomic save + resume 加载

判定:
- 任一项 ❌ FAIL → ALIGN_REPORT §4.4 标 FAIL, 路由建议回 construct 修复, **阻塞上云训练**
- 有框架但实现缺陷 → ⚠️ WARN, 同样阻塞上云
- 全部 ✅ → 标 PASS

复审输出写入 ALIGN_REPORT **§4.4 数据合约与实现细节** 的训练工程合规行。

### Phase D: 报告生成

1. 合并 subagent 逐项对比结果 + 主进程发现，生成 ALIGN_REPORT.md
2. 使用现有模板格式 (`templates/align_report.md`)，兼容 spec-only 与 full 模式输出
3. 额外元数据:
   - Header 加: `> 审计模式：标准增强审计（A/B/C/D subagents + 主进程综合复审）`
   - 每条发现标注来源: `[§N quant-spec-auditor]` / `[§DEP dependency-report-auditor]` / `[综合复审]` / `[both]`
4. `§4.5 参数拟合行为审计` 写入 §FIT 发现 + 主进程综合复审 C.6 结论; `§4.6 依赖报告链审计` 写入 D 组发现 + 主进程综合复审 C.5 结论
5. 输出到: spec-only 写 `research/{path}/ALIGN_REPORT.md`; full 写 `research/{path}/rounds/r{N}/ALIGN_REPORT.md`

---

## 5. 主进程综合复审规范

### 复审 ≠ 摘要

主进程的角色不是汇总 subagent 结果，而是:

1. **重新阅读**报告和 SPEC 全文（即使 subagent 已经读过）
2. 带着 subagent 发现**再过一遍**，验证 subagent 结论是否正确
3. 补充 subagent 因隔离而**无法发现**的跨章节问题
4. 对齐率计算以**主进程判断为准**（subagent 判断仅供参考）

### 复审输出

复审结果直接写入 ALIGN_REPORT.md 的对应章节:

- **§4.2 因子参数与公式对齐**: 合并 B 组结果 + 主进程跨章节参数核查
- **§4.4 数据合约与实现细节**: 基于 A/B/C 组发现 + 主进程 6 维度检查
- **§4.5 参数拟合行为审计**: 合并 §FIT 结果 + 主进程参数闭环复查
- **§4.6 依赖报告链审计**: 合并 D 组结果 + 主进程依赖链复查
- **综合结论**: 主进程独立给出，不简单聚合 subagent 小结

### 冲突处理

| 情况 | 处理 |
|------|------|
| subagent 标 ✅ 但主进程发现偏差 | 以主进程为准，标注 `[综合复审覆盖]` |
| subagent 标 ⚠️ 但主进程认为可接受 | 以主进程为准，说明理由 |
| 两个 subagent 矛盾 | AskUserQuestion 仲裁 |
| subagent 遗漏但主进程发现 | 补充到报告，标注 `[综合复审补充]` |
