# Workflow-Audit 14 维度审计清单

> agent 逐维度执行, 每维度按 检查项 → 判据 → 信息源 顺序操作.
> 判据等级: **PASS** (合格) / **WARN** (可接受但需改进) / **FAIL** (阻塞性缺陷).

---

## D1 — quant_core 耦合正确性

### 检查项
- [ ] 扫描目标 plugin 所有 skill scripts (`agent/skills/<domain>/<skill>/scripts/*.py`), 提取 `import` / `from` 语句, 分类为 quant_core / agent / stdlib / pip
- [ ] 对每个 script 内的核心计算逻辑, 判断是否存在 **inline 重实现**: 即 quant_core 已有等价能力但 script 自行编写
- [ ] 检查 inline 重实现的严重度: 简单工具函数 (LOW) vs 核心算法 (HIGH) vs 关键业务逻辑 (CRITICAL)

### 判据
| 等级 | 条件 |
|------|------|
| PASS | 所有核心计算均调用 quant_core, 无 CRITICAL/HIGH inline 重实现 |
| WARN | 存在 1-2 个 HIGH 级 inline 重实现, 有合理理由 (如 quant_core 接口不匹配) |
| FAIL | 存在 CRITICAL 级 inline 重实现 (如 scorer/runner/search 核心能力被绕过) |

### 信息源
- 读: `agent/skills/<domain>/<skill>/scripts/*.py`
- 查: `grep -rn "from quant_core\|import quant_core" agent/skills/<domain>/*/scripts/`
- 比: quant_core 公共 API (参见 `quant_core/__init__.py` 及各子模块 `__init__.py`)

### 典型发现 (参考)
- 训练/打分类 skill 中, `run_train.py` inline `score = sum(weights[c] * normalized[c])` 而非调 `LinearScorer.fit()` (CRITICAL); 内嵌 for-loop 搜索而非调 `SearchRunner` (CRITICAL); inline zscore/rank 而非调 `scorer.transform` (HIGH)

### 常见 inline 重实现模式 (agent 重点关注)
| 模式 | quant_core 等价 |
|------|----------------|
| `df.pct_change().shift(-N)` | `quant_core.factor.runner._compute_forward_returns()` |
| `sum(w * x)` / 手写线性组合 | `quant_core.scorer.LinearScorer.fit() + .predict()` |
| `for point in space: evaluate(point)` | `quant_core.search.runner.SearchRunner` |
| inline zscore / rank normalize | `quant_core.scorer.transform()` (若存在) 或应建议新增 |
| `os.makedirs(rounds/r{N})` 手动创建 | `quant_core.utils.round_manager` |

### 因子工作流硬检查 (auto-factor-* 必跑)

| 检查 | PASS 条件 | FAIL 条件 |
|---|---|---|
| score 计算入口 | backtest skill 通过 `FactorRunner.run_many(...)` 生成 `score.parquet` / `score_params.json` | skill / Web / pipeline 自写因子值循环或绕过 `FactorRunner` |
| score 后分析入口 | IC / 分组 / NAV / drawdown / charts 统一由 `run_score_backtest(...)` 或其标准产物提供 | 自写 forward return、IC、分组净值或 Web 请求线程实时计算 |
| 参数命名 | 公开执行面使用 `rebalance_period` | 公开执行面仍暴露旧 `horizons` / `available_horizons` / `--horizon` |
| 阶段命名 | 当前文档使用 `score 计算` / `标准回测产物` | 当前工作流文档仍用 `Phase A` 指代新版 backtest 产物 |
| Web 边界 | Web 只派发 `factor_standard` runner 或读取 `.data/cache/factor/.../analysis_*` 标准产物 | Web chart sandbox / router 自行生成因子值、IC、NAV 或旧格式兼容成为主路径 |

命中任一 FAIL 时, D1 直接判 FAIL, 并要求先跑 `/auto-scaffold:audit --check factor_core --strict` 定位公开执行面残留。

---

## D2 — 遗漏的 quant_core 集成

### 检查项
- [ ] 列出 quant_core 所有可用子模块及其公共类/函数
- [ ] 列出目标 plugin 每个 skill 实际调用的 quant_core 模块
- [ ] 对比: 哪些 quant_core 模块**在该 plugin 场景下应被调用**但未出现在任何 skill 的 import 中
- [ ] 区分: (a) 确实遗漏 vs (b) 该 plugin 场景不需要

### 判据
| 等级 | 条件 |
|------|------|
| PASS | 所有场景相关的 quant_core 模块均已集成 |
| WARN | 1-3 个模块遗漏, 但有合理的阶段规划 (如"中期补") |
| FAIL | 关键模块遗漏导致 plugin 无法闭环 (如 standard skill 缺 registry 联动) |

### 信息源
- 读: `quant_core/` 各子模块 `__init__.py`
- 读: 目标 plugin 每个 skill 的 SKILL.md (§0 / §2 通常声明 quant_core 依赖)
- 查: `grep -rn "quant_core\." agent/skills/<domain>/*/scripts/`
- 比: 基线 plugin (auto-factor-replicate) 的 quant_core 联动矩阵

### 典型发现 (参考)
- 训练/打分类 skill: `quant_core.scorer.{LinearScorer/TreeScorer/...}` 全未调用; `quant_core.search.runner.SearchRunner` 已存在但未联动; `quant_core.experience.*` 三阶段全未接

### quant_core 关键模块清单 (审计时逐个确认)
| 模块 | 核心能力 | 常见消费方 |
|------|---------|-----------|
| `factor.base` | BaseFactor, Dependency, FieldMeta | factor construct |
| `factor.runner` | FactorRunner | backtest/evaluate |
| `factor.factor_class_registry` | FactorClassRegistry.discover() | spec/construct/standard |
| `factor.validators` | validate_factor() | construct CP0 |
| `factor.templates` | render_default_template() | construct |
| `factor.standard_register` | rebuild_pipeline_registry() | standard |
| `factor.ast_extractor` | extract_single_factor_class() | standard (多因子) |
| `data.adapter` | MatrixAdapter, MatrixCatalog | spec 数据盘点 |
| `data.adapter.raw_to_matrix` | convert() | data pipeline |
| `scorer.ic_scorer` | ic_score() | backtest/evaluate |
| `scorer.linear_scorer` | LinearScorer | 因子组合打分 |
| `scorer.grouping_scorer` | grouping_test() | backtest/evaluate |
| `search.runner` | SearchRunner | 参数搜索 |
| `strategy.rqalpha_runner` | RQAlphaPlusRunner | strategy sidecar backtest |
| `experience.retriever` | ExperienceRetriever | spec/construct/align |
| `experience.store` | ExperienceStore | experience skill |
| `experience.citation` | CitationLogger | spec/construct |
| `utils.round_manager` | round 目录管理 | construct |
| `runtime.runner_base` | Runner ABC | 所有 runner |
| `runtime.cache_dir` | factor/strategy_cache_dir() | standard/cache |

---

## D3 — 脚本/模板/参考扩展需求

### 检查项
- [ ] 统计目标 plugin 每个 skill 的: scripts 数量 / templates 数量 / references 数量 / SKILL.md 行数
- [ ] 统计基线 plugin (auto-factor-replicate) 对应功能 skill 的同类数据
- [ ] 计算覆盖率 = 目标 / 基线 (同类 skill 对比)
- [ ] 对覆盖率 < 30% 的 skill 标注 FAIL; 30%-70% 标注 WARN
- [ ] 列出具体缺失清单: 哪些 skill 应有但没有的 scripts / templates / references

### 判据
| 等级 | 条件 |
|------|------|
| PASS | 所有 skill 覆盖率 ≥ 70%, 且核心 skill (spec/construct/standard) 覆盖率 ≥ 50% |
| WARN | 核心 skill 覆盖率 30%-70%, 非核心 skill 允许更低 |
| FAIL | 任一核心 skill 覆盖率 < 30%, 或 plugin 总脚本数 < 基线 20% |

### 信息源
- 读: `ls agent/skills/<domain>/<skill>/scripts/ templates/ references/`
- 比: 基线 plugin 同类 skill 的文件清单

### 典型发现 (参考)
- 早期 private plugin: 总脚本 2/34 = 6%; 模板 0/10; 参考文档 0/6; spec 0 validate 脚本; construct 0 checkpoint; align 0 对账脚本; standard 完全缺失

---

## D4 — 语义矛盾/逻辑冲突

### 检查项
- [ ] 顺序阅读 plugin 所有 SKILL.md (按 phase 顺序: forward → align → backward)
- [ ] 检查 skill A 的 `produces` 是否被 skill B 的 `depends-on` 或执行逻辑消费
- [ ] 检查同一概念在不同 skill 中是否定义一致 (如 "peer_delta_ic_top3" 在 spec/evaluate/align 三处是否语义一致)
- [ ] 检查 SKILL.md 描述的工作流与实际 scripts 实现是否一致
- [ ] 检查是否存在 forward skill 做了 backward 的事 (如 construct 内含 experience 沉淀)

### 判据
| 等级 | 条件 |
|------|------|
| PASS | 无语义矛盾, 工作流前后一致 |
| WARN | 1-2 处轻微不一致 (如命名差异但语义等价) |
| FAIL | 存在影响正确性的矛盾 (如 spec 定义的字段在 standard 入库时被忽略) |

### 信息源
- 读: 所有 SKILL.md 全文 (按 phase 顺序)
- 读: 关键 scripts 源码 (如 validate_*.py, standardize.py)
- 查: 同一术语在多个 SKILL.md 中的定义

### 典型发现 (参考)
- 早期 private plugin: SKILL.md spec 定义了某锚点期望 (如 `peer_delta_ic_top3`), 但下游 evaluate/align 产出中的判定语义模糊 (无 ≤0 SUSPECT 强标注)

---

## D5 — Skill 权责边界清晰度

### 检查项
- [ ] 对每个 skill, 回答: (a) 唯一输入是什么? (b) 唯一输出是什么? (c) 是否有其他 skill 也产出同类内容?
- [ ] 检查是否存在"灰区": 两个 skill 都声称对同一产物有写权限
- [ ] 检查是否存在"真空": 某类必要操作不在任何 skill 的职责范围内
- [ ] 每个 skill 的交付物是否可验证 (有 validate 脚本 / 有 checkpoint)

### 判据
| 等级 | 条件 |
|------|------|
| PASS | 每个 skill I/O 清晰, 无灰区, 无真空, 交付物可验证 |
| WARN | 1-2 处灰区但实际不冲突, 或个别交付物缺验证手段 |
| FAIL | 存在严重灰区 (两个 skill 都写同一文件) 或严重真空 (关键操作无人负责) |

### 信息源
- 读: 每个 SKILL.md 的 `produces` 和 `depends-on` 字段
- 读: SKILL.md §2/§3 执行流程段

### 典型发现 (参考)
- 训练/评估拆分的 plugin: train 和 evaluate 都做 IC 计算 (训练窗 IC vs 评估窗 IC, 非灰区但需区分); standard skill 描述很全但脚本缺失 = 真空

---

## D6 — Plugin I/O 结构

### 检查项
- [ ] 列出 plugin 所有 skill 涉及的文件路径 (读+写)
- [ ] 将每个路径映射到目录语义表 (参见 `references/directory_semantics.md`)
- [ ] 检查: 是否有写入 quant_core/ 的操作? (禁止, quant_core 需人审)
- [ ] 检查: 重数据是否落入 .data/ ? (不应落入 git 追踪目录)
- [ ] 检查: 研究产物是否在 research/ 而非 standard/ ? (P5 两层分离)
- [ ] 检查: plugin 输出是否到达了消费方期望的路径?

### 判据
| 等级 | 条件 |
|------|------|
| PASS | 所有 I/O 路径符合目录语义, 无越界 |
| WARN | 个别路径未在语义表中明确归类, 但合理 |
| FAIL | 写入 quant_core/ / 重数据落入 git 目录 / research-standard 混淆 |

### 信息源
- 读: 每个 SKILL.md 的 `produces` + 执行流程
- 读: 关键 scripts 中的文件写入路径
- 参考: `references/directory_semantics.md`

---

## D7 — 三步飞轮 (P7) 覆盖度

### 检查项
- [ ] 将 plugin 所有 skill 按 SKILL.md frontmatter `phase` 分类为 forward / align / backward / null
- [ ] 检查三阶段是否全覆盖:
  - forward 至少 1 个 (创建/生成/计算)
  - align 至少 1 个 (验证/审计/对齐)
  - backward 至少 1 个 (沉淀/归档/经验)
- [ ] 对 null phase 的 skill, 判断其实际角色是否归属三阶段之一
- [ ] 检查 forward → align 是否有显式路由 (forward 完成后是否自动触发 align)

### 判据
| 等级 | 条件 |
|------|------|
| PASS | forward/align/backward 三阶段均有 skill 且显式路由 |
| WARN | backward 缺失 (经验沉淀未接) 但 forward + align 完整 |
| FAIL | align 缺失 (有 forward 无验证), 或 forward 缺失 |

### 信息源
- 读: 每个 SKILL.md frontmatter `phase` 字段
- 读: plugin commands/*.md 路由表

### 典型发现 (参考)
- 早期 private plugin: ALIGN/STANDARD/EXPERIENCE 三个 skill 仅文档态 (脚本全缺), backward 断裂

---

## D8 — 经验闭环 (P9) 集成度

### 检查项
- [ ] 检查 plugin 是否有 experience skill (或等价的经验沉淀机制)
- [ ] 检查 forward 阶段 skill (spec/construct) 是否调用 `ExperienceRetriever.retrieve()` 做前视检索
- [ ] 检查 align 阶段 skill 是否调用 `ExperienceRetriever.retrieve()` 做后视检索
- [ ] 检查 backward 阶段是否调用 `ExperienceStore` + `CitationLogger` 做写入
- [ ] 经验读写是否形成闭环 (写入的经验是否可被后续检索命中)

### 判据
| 等级 | 条件 |
|------|------|
| PASS | 读 (≥2 阶段) + 写 (≥1 阶段) 闭环, 且 domain 参数正确 |
| WARN | 有 experience skill 但 forward/align 未接读取 |
| FAIL | 完全未接入 quant_core.experience (无读无写) |

### 信息源
- 查: `grep -rn "ExperienceRetriever\|ExperienceStore\|CitationLogger" agent/skills/<domain>/*/`
- 读: experience skill 的 SKILL.md (如有)

### 典型发现 (参考)
- 早期 private plugin: quant_core.experience 三阶段全未调, experience skill SKILL.md 提到但无脚本

---

## D9 — CheckPoint/门控协议

### 检查项
- [ ] 列出 plugin 中 construct 类 skill (生成代码/模型的 skill)
- [ ] 检查是否有 CheckPoint 协议:
  - CP0: AST 静态校验 (代码结构)
  - CP1: dry-load (数据可加载)
  - CP2: smoke test (5-bar 冒烟, 输出非空)
- [ ] 检查各阶段的 hard gate (不通过则阻塞) 和 soft gate (不通过则询问)
- [ ] 检查 gate 失败时的处理路径 (是否有 AskUser / 是否有经验辅助)

### 判据
| 等级 | 条件 |
|------|------|
| PASS | construct 类 skill 有 ≥2 个 CP, 且 gate 失败路径明确 |
| WARN | 有 CP 但不完整 (如只有 CP0 没有 CP2), 或 gate 失败路径模糊 |
| FAIL | construct 类 skill 零 CP, 脏代码可直接流入下一阶段 |

### 信息源
- 读: construct 类 SKILL.md 中关于 checkpoint 的描述
- 读: `scripts/run_checkpoints.py` (如存在)
- 查: `grep -rn "validate_\|checkpoint\|CP0\|CP1\|CP2" agent/skills/<domain>/*/`

### 典型发现 (参考)
- 早期 private plugin construct: 零 CheckPoint, 即使模板 render 函数存在但 CP0/1/2 全缺
- auto-factor-replicate construct: CP0 (validate_factor AST) + CP1 (make_loader dry-load) + CP2 (execute_factor 5-bar smoke) + run_checkpoints.py

---

## D10 — 产物链完整性

### 检查项
- [ ] 识别 plugin 的事实源 (不可自动重建的核心产物): SPEC.md / factor.py / model.py 等
- [ ] 识别 StateIndex 实体 (scanner 可重建): 通过 `python -m quant_core.state_index summary` 查看
- [ ] 识别 cache 产物: .data/cache/ 下的对应目录
- [ ] 检查链路完整性: 事实源 → StateIndex 是否有 scanner; StateIndex → cache 是否有 pipeline
- [ ] 检查 standard skill 是否包含: StateIndex scanner + cache init pipeline

### 判据
| 等级 | 条件 |
|------|------|
| PASS | 事实源 → StateIndex → cache 三层均有 scanner/pipeline 覆盖 |
| WARN | StateIndex scanner 有但 cache pipeline 缺 (或反之) |
| FAIL | StateIndex 和 cache 均无覆盖, 仅有事实源文件 |

### 信息源
- 读: standard skill SKILL.md + scripts/
- 查: `python -m quant_core.state_index drift` + `grep -rn "scanner\|pipeline" agent/skills/<domain>/standard/`
- 比: auto-factor-replicate standard: StateIndex scanner + FactorStandardPipeline + cache 第三层

### 典型发现 (参考)
- 早期 private plugin: 仅事实源, StateIndex + cache 均空; 缺 StandardPipeline

---

## D11 — 跨 plugin 边界正确性

### 检查项
- [ ] 扫描 plugin SKILL.md 中对其他 plugin 的引用 (如 `/auto-data:matrix-build`)
- [ ] 检查引用是否通过标准接口 (skill 调用 / quant_core API), 而非直接读写其他 plugin 的内部文件
- [ ] 检查 marketplace.json 的 `depends_on_quant_core` 是否覆盖所有实际跨模块依赖
- [ ] 检查是否有 skill 直接 import 其他 plugin 域的 script (违反 P4)

### 判据
| 等级 | 条件 |
|------|------|
| PASS | 所有跨 plugin 交互走标准接口, depends_on 声明完整 |
| WARN | 个别跨域引用未在 depends_on 声明, 但实际通过 quant_core API |
| FAIL | 直接 import 其他 plugin 域的 script / 直接读写其他 plugin 内部文件 |

### 信息源
- 查: `grep -rn "/auto-\|from agent.skills" agent/skills/<domain>/*/`
- 读: marketplace.json `depends_on_quant_core`
- 比: 实际 import vs 声明

---

## D12 — SKILL.md 交叉引用自洽性

### 检查项
- [ ] 提取所有 SKILL.md 的 `depends-on` 列表, 检查每个引用是否指向存在的 skill
- [ ] 提取所有 SKILL.md 的 `next` 字段, 检查是否指向存在的 skill
- [ ] 检查 `produces` 和下游 `depends-on` 的匹配: skill A produces X, 下游 skill B 是否消费 X
- [ ] 检查 commands/*.md 路由表与 SKILL.md frontmatter 的一致性

### 判据
| 等级 | 条件 |
|------|------|
| PASS | 所有 depends-on / next 引用有效, produces-consumes 链完整 |
| WARN | 1-2 个 soft 引用未精确匹配 (如 depends-on 写自然语言而非 skill 名) |
| FAIL | 存在死链 (引用不存在的 skill) 或严重脱节 (produces 无人消费) |

### 信息源
- 读: 所有 SKILL.md frontmatter
- 读: commands/*.md 路由表

---

## D13 — 脚本成熟度指标

### 检查项
- [ ] 统计目标 plugin 总量: skills / scripts / templates / references / SKILL.md 总行数
- [ ] 统计基线 plugin (auto-factor-replicate) 同类总量
- [ ] 计算覆盖率百分比: 总量 / 基线总量
- [ ] 逐 skill 对比 (按功能映射): 如 model.spec vs factor.spec, model.evaluate vs factor.backtest
- [ ] 标注成熟度等级: Alpha (<20%) / Beta (20%-60%) / RC (60%-90%) / GA (>90%)

### 判据
| 等级 | 条件 |
|------|------|
| PASS | 总体覆盖率 ≥ 60% (RC+), 核心 skill ≥ 40% |
| WARN | 总体 20%-60% (Beta), 有明确的 roadmap |
| FAIL | 总体 < 20% (Alpha), 且无 roadmap / 关键 skill 为空 |

### 信息源
- 同 D3 的文件统计
- 比: auto-factor-replicate 基线数据 (7 skills, 34 scripts, 10 templates, 6 references)

---

## D14 — subagent 职责边界

### 检查项
- [ ] 检查 plugin 是否使用 subagent (查 marketplace.json `subagents` 字段 + SKILL.md 中 Agent 工具调用)
- [ ] 如有 subagent, 读 `agent/subagents/<name>.md` 了解其定义
- [ ] 检查 subagent 的工具边界: read-only (仅 Read/Glob/Grep/Bash) vs full (含 Write/Edit)
- [ ] 检查 subagent 是否只做声称的事 (如 auto-data-ops 只做 read-only 盘点, 不做 build/fetch)
- [ ] 检查主 agent 是否正确消费 subagent 输出 (subagent 给建议, 主 agent 决策+执行)

### 判据
| 等级 | 条件 |
|------|------|
| PASS | subagent 定义清晰, 工具边界明确, 职责不越权, 主 agent 正确消费 |
| WARN | subagent 定义存在但工具边界描述不够精确 |
| FAIL | subagent 越权 (read-only subagent 做了 write) / 主 agent 过度依赖 subagent |
| N/A | plugin 未使用 subagent |

### 信息源
- 读: `agent/subagents/*.md`
- 读: marketplace.json `subagents` 字段
- 查: `grep -rn "Agent(" agent/skills/<domain>/*/SKILL.md`
