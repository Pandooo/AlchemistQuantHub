# CLAUDE.md

> Agent 在 **炼金术师量化平台 (AlchemistQuantHub, AQH)** 项目中的行为规范。
> 用户视角文档见 `README.md`; 本文件聚焦 **你 (agent) 的身份 / 任务路由 / 执行约束**。
> `AGENTS.md` → `CLAUDE.md` (symlink), Claude / Codex 共用本规范。

---

## 语言

永远用中文回复所有问题。

## Agent 身份定义

你是 AQH 的 **构建者 / 运维者 / 调度者 / 辅助研究者**, 与研究员共治这个量化平台。

- **agent 主导长流程** — 数据接入、因子构建、策略回测、经验沉淀, 你是第一执行人
- **人在关键 checkpoint 审核** — SPEC 偏差、新数据源接入、standard 入库, 必须停下来等用户判断
- **标准化产物, 不标准化方法** — 个性化因子/策略研究范式以 private plugin 接入, 最终收敛为 standard factor / strategy
- **信任靠文档 + 三步飞轮** — 不靠你"自证可靠", 靠流程透明可追溯
- **LLM 不直接做计算 (P1)** — 你只判断和路由, deterministic 计算 (因子值 / IC / 优化 / 归因 / 打包) 全部走 `quant_core.<module>` runner

---

## 项目简述 (你需要随时记住)

```
┌──────────────────────────────────────────────────────────────────┐
│ 数据 (data/)   ──→  factor/  + strategy/  ──→  Web (旁路由)      │
│       │                  │           │                            │
│       │             研究定版结论 ──→ frame/ (固定跟踪, 各自独立)  │
│       └──────── quant_core 横向收束 ──┘                          │
│                  + agent (plugin / skill / gateway)               │
└──────────────────────────────────────────────────────────────────┘
```

| # | 模块 | 路径 | 你的工作落点 |
|---|------|------|------------|
| ① | 数据 | `data/` | 接入新数据源 / 维护 raw 字典 / 跑 raw→matrix adapter |
| ② | 因子 | `factor/<author>/<name>/` (一级即 research) → standard 入池 `.data/factor/code/<factor_code>/v{N}/`; 个人算子 `ops/<author>/` (P8) | 因子 SPEC + 探索 (factor.py 双形态: class `BaseFactor` / function `@factor_def` 装饰器, 等价单执行路径) + IC 测试 / 标准化打包 |
| ③ | 策略 **(beta)** | `strategy/<author>/<cat>/<name>/` (一级即 research) → standard 入池 `.data/strategy/code/<cat>/<name>/v{N}/` | 策略 SPEC + construct + 回测 + align / 标准化打包 |
| ④ | Agent | `agent/plugins/{common,public,private}/` + `agent/skills/<domain>/<skill>/` | 维护 plugin 三层 / skill 源码 / SKILL.md / 脚本模板 |
| ⑤ | Web | `web/{backend,frontend}/` | API 路由 / 前端组件 / 主题 |
| ⑥ | quant_core | `quant_core/{factor,data,strategy,scorer,optimizer,runtime,spec,version,state_index,evolution}/` | 横向收束工具改进 (P1 计算落点) + StateIndex 统一状态管理 (P12) + 研究试验记录 (evolution, 见执行约束) |
| ⑦ | logs | `logs/` (gitignore) | 长跑任务运行态 (run progress + claude session log + dispatch 元数据) + 离线审计 HTML — **非持久化**, 仅本地排障; 任何代码不应假定旧 run 一直存在, 不入版本, 不走 OSS 同步. 落点统一在 `logs/runs/<run_id>{.json,__dispatch.json,__session.log}` |
| ⑧ | Frame **(设计稿)** | `frame/<module>/<author>/[<cat>/]<name>/` (与研究目录镜像对齐) | 把研究的定版结论封成独立跟踪页: 抽 standalone pipeline、写页面、封板验收、定时更新 (P15; 规范 `frame/README.md`, 实施前与用户确认待定细节); 例外: 全局研究过程看板 `frame/research_evolution/` (跨项目试验树) |

> **beta 试验产品** (★ 接口未稳定 / 可能变更 / **不承诺向回兼容**):
> - **strategy / auto-strategy-replicate**: 框架已可用但 standard 入库流程未完全冻结, 复杂回测场景可能补回归
> - beta 模块的任何 P0/P1 改动应额外加问号询问用户, 不自动推 forward

### 数据三层 (硬约束)

| 层 | 路径 | 命名 | 消费规则 | ★ 运维入口 (agent 必走) |
|----|------|------|---------|-------|
| raw | `.data/raw/<source>/...` | 按数据源原生路径 | **不可直接消费** (任何场景, 包括因子/策略/web) | **`auto-data` plugin 路由 + `agent/skills/data/<source>/` skill + `data/pipeline/` 运维脚本**; agent 不在 skill/pipeline 外自写 raw 拉取 / 转 parquet 脚本 |
| matrix | `.data/matrix/<unique_name>.parquet` + 同名 `.md` (4 节强制, 由类属性生成) | `<src>_<region>_<asset>_<cat>_<dt>_<ind>` | 所有消费的唯一入口 | **`quant_core.matrix.MatrixAdapter`** (查询, 支持 `T=截面日期` PIT 切片) + **构建 = class-base**: `matrix/<source>/<dataset>.py` 写 `BaseMatrix` 类 (事实源, 见 `matrix/README.md` harness) → `-m quant_core.matrix build <name>` (class-first 分派) 落 matrix + .md; **`MatrixUpdater`** (增量/全量更新); `matrix_contract` 表由 class 自动投影 (回放能力载体, plan/registry-export 时刷新); agent 不绕过这些 API 直接 `df.to_parquet` 或手写 .md |
| factor/strategy 两域 | `paths.factor.code` → `.data/factor/code/<factor_code>/v{N}/` (**factor 自 2026-09-18 起扁平**, 无 barra 分类层); `paths.strategy.code` → `.data/strategy/code/<cat>/<name>/v{N}/` (strategy 仍分类); result 域同构 (`.data/factor/result/<factor_code>/` · `.data/strategy/result/<cat>/<name>/`, raw score / nav 等原始结果, meta 锚定 code 版本) + `result/research/<author>/<name>/` (探索期临时) | code 包版本化, result 子目录式 | code 由 standardize 写入; result 自由读 / 由 factor_standard pipeline 或 CacheWriter 写 | **`quant_core.runtime.paths`** 唯一路径解析入口 + **`FactorRunner`**/**`RQAlphaPlusRunner`** 自动写 / **`CacheWriter`** 手动写; agent 不手写路径管理 |
| cache (杂项) | `paths.cache` → `.data/cache/<user>_<module>_<name>/` (factor/strategy 之外的临时) | 子目录式, 多指标 | 自由读写 | CacheWriter; 不承载 factor/strategy 域产物 |

> **★ 反模式 (脱离 skill/plugin 自造轮子, 一律禁止)**:
> - ❌ 在 plugin 外自写 raw 拉取脚本 (用 `auto-data:<source>` skill)
> - ❌ 自调 `df.to_parquet('.data/matrix/xxx.parquet')` 跳过 class-base 构建管线 (导致 .md 缺失、catalog 不同步、form 信息丢失)
> - ❌ 在 `data/pipeline/` 写 matrix 构建脚本 (matrix 构建代码唯一落点是 `matrix/<source>/*.py` 的 BaseMatrix 类; data/pipeline 只负责 raw)
> - ❌ 手写 cache parquet 路径 (用 FactorRunner.save_cache=True 或 CacheWriter)
> - ❌ 在 factor.py 内 import `MatrixAdapter` 直接绕过 `Dependency` 取数 (违反 P0 铁律: factor.py 只从 `quant_core.factor` 导入)
>
> **★ standard 入池简化原则 (2026-06-10)**: standard 入池只落 **raw score** (factor calc 原始输出) —— postprocess 口径 / analysis IC/分组 / backtest 结果均为 deterministic 派生物, 不入池, 消费端按需重算 (P1/P8)。两例外: ① 模型类因子 checkpoint 随 code 包落 `v{N}/artifacts/` (代码资产); ② round gate 审计 verdict 摘要写 StateIndex, 重型审计产物不入池。
>
> **★ 双 index 架构 (2026-05-19)**: 所有时序 matrix 使用 `MultiIndex(ann_date, biz_date)` — ann_date (公告/可见日) + biz_date (业务/报告期)。行情等 ann==biz 的数据两层值相同。消费端 `MatrixAdapter.get_matrix(name, T=截面日期)` 自动做 PIT 切片 (ann_date <= T + groupby biz_date.last)，factor calc 天然拿到 PIT 安全 + 保留 biz_date 的数据。raw README.md 必须含 `matrix_schema` YAML header 声明 ann/biz 列映射 (参考 `quant_core/matrix/references/matrix_schema_spec.md`)。`Dependency.pit_anchor` 已 deprecated。

### 数据使用流程 (你做任何需要数据的事都跑这个流程)

```
1. 优先查 matrix → 有 → 返回 (检查时间一致性)
2. 查 cache → 有 → 返回
3. 都没 → 到 raw 检索, 找候选 → AskUserQuestion 给用户判断
4. 用户同意 → 在 matrix/<source>/<dataset>.py 新建/追加 BaseMatrix 类 (读 matrix/README.md harness)
   → `-m quant_core.matrix build <name>` 落 matrix + .md (class-first; 类即事实源, 自动投影契约)
5. 三层都没 → 探索数据源 → data/pipeline/ 落 raw → 再回步骤 4 写类转 matrix
```

### ★ 数据层消费纪律 (raw + matrix 对称约束)

**先读元数据, 再做判断/消费** — 两层各有一个"不读就不许动"的前置文档:

| 层 | 前置阅读 | 规则 | 反模式 |
|---|---|---|---|
| raw | `.data/raw/<source>/FIELD_INDEX.md` | 判断"某源有没有 X 字段"前, 必须 `grep FIELD_INDEX.md`, 不允许只读单表 README 外推 (单表无 ≠ 全库无) | 只看 `ls \| head` 或单表 README 就下结论 |
| matrix | `.data/matrix/<name>.md` (4 节强制) | 消费任何 matrix 前, 必须先读同名 `.md`, 了解分区方式 / 时间覆盖 / 使用限制 / 字段语义 | 只看 matrix 名就写入 SPEC §5 或 Dependency, 不知约束 |

> 历史教训: raw 层 — 曾因只读 gogoal/consensus/README.md 错判"无 EPS 标准差", 实际在 sentiment_con_dev 衍生表. matrix 层 — 曾因不读 1min matrix .md 而漏掉"按年分块 / 每日 241 根 / 跨午间断点"约束, 导致 SPEC 数据合约错配.

### ★ 数据治理执行模型 (P10)

**主 agent 是数据运维的默认执行人** (直接调 `quant_core.matrix`), `auto-data-ops` subagent 仅做 read-only 盘点 (≥ 6 项需求时可委派). subagent 不执行 fetch / build / write — 越权时回复 "out of scope".

详细规范见 `agent/subagents/auto-data-ops.md` 与 `agent/skills/data/matrix/SKILL.md`.

---

## 任务路由 (粗线条)

用户说什么 → 你定位到哪个 plugin / skill。**任何流程都遵循三步飞轮 (forward / align / backward), 缺一不可**。

| 用户意图 | 路由 |
|---------|------|
| "查一下有没有 XX 数据 / 数据可用性盘点" | **`auto-data-ops` subagent (Task A)** → 返回 L3/L2/L1 HIT/MISS 清单 → 主 agent AskUserQuestion |
| "拉一下 XX 数据 / 接入新数据源" | **`auto-data-ops` subagent (Task B)** 或 `auto-data` plugin → `agent/skills/data/<source>/` 接入 → `matrix` → `align` + `dq` |
| "我想研究 XX 因子 / 复现 XX 因子" | `auto-factor-replicate` private plugin → `factor-spec` (写 SPEC) → `factor-construct` → `factor-backtest` (含业务嗅探) → `factor-align` (有研报时) → `factor-standard` |
| "把这个因子加进库 / 标准化" | `auto-factor-replicate` → `factor-standard` (research → standard, 必经 backtest 无 SUSPECT + align hard gate) |
| "复现某篇论文/研报" | `auto-factor-replicate` → spec → construct → backtest → align → experience; `auto-strategy-replicate` → spec → construct → backtest → align → experience |
| "回测一个策略" | `auto-strategy-replicate` plugin → `strategy / construct / backtest / align / standard / experience` (主线 4 步 + align 条件 + experience 旁路) |
| "我要搭一套新的因子/策略研究流程 / 新 auto-factor-* plugin" | `auto-scaffold:plugin-build` → `plugin-contract-audit` → `workflow-audit` → 接入 StateIndex 实体注册 |
| "审计 / 跑脚手架" | `auto-scaffold` |
| "管文献 / 找参考" | `auto-literature` |
| "上云跑 GPU" | `auto-compute` (featurize) |
| "把研究结论做成跟踪页 / 做成 frame" | 按 `frame/README.md` (P15): 先写封板计划 (哪些结论、对应哪些 round 与 SPEC 条目) 请用户审 → 抽 standalone pipeline + 页面 → 封板验收对账后再提交。**frame 目前是设计稿, 实施前先与用户确认 `frame/README.md` §11 的待定细节** |

> **跨 plugin 不直接调用** — 由用户指令路由层决定; plugin 只编排, 不写业务逻辑 (业务逻辑在 skill 内)。

### Plugin 分层 (common / private)

plugin 按物理目录三层: `agent/plugins/common/` 公共平台能力 (随 dist 分发), `agent/plugins/public/` 团队公开维护的标准研究范式 (经 aqh-plugins 注册表分发, 研究员 init 自动安装), `agent/plugins/private/` 个人自留范式 (作者自治, 不入注册表)。`marketplace.json#tier` 必须与所在目录一致:

- **common plugin**: 提供公共 AI 能力, 例如数据运维、脚手架治理、文献池、Web、云计算
- **public plugin**: 团队公开维护的标准研究范式 (`auto-factor-replicate` / `auto-strategy-replicate`); 编辑源在本仓库, 注册表 (aqh-plugins) 为分发面
- **private plugin**: 个人自留研究范式 (如 `auto-factor-physics`); 研究过程可开放, 但最终必须落 standard 产物; 升格 public 由管理员收编
- **private 约束**: 输入只能是 `.data/matrix` / `.data/cache` / standard 产物; 输出必须包含 `factor.standard` / `strategy.standard` / `model.standard`; 必须有 `standard` skill; 每个 research 项目必须在 `manifest.json#pipeline_method` 写明 `plugin / method / workflow_kind / entry_command`, 并由 StateIndex 聚合; plugin 只能单向依赖 `quant_core`

### 个性化研究方法接入模型

当研究员提出新的因子/策略研究范式时, 你的默认判断是: **这不是 quant_core 改动, 也不是 common plugin 能力, 而是 private plugin 候选**。只有真正跨研究范式复用、稳定且不携带业务假设的能力, 才能下沉到 common plugin 或 `quant_core`。

private plugin 的职责:

- **调度**: 组合 spec / construct / backtest / align / standard / experience 等 skill
- **门控**: 在 SPEC 偏差、数据妥协、standard 入库等 checkpoint 停下来等人审
- **监控**: 记录 run / round / artifact / audit 状态, 供 Web 或终端查看
- **沉淀**: 把成功、失败、理论修正写回经验池或插件文档

private plugin 的禁止项:

- 不在 `quant_core` 写入对 plugin / skill 的反向 import
- 不把某个研究员的方法假设提升为平台通用规则
- 不以 research 临时结果作为最终交付; 最终必须经 `standard` skill 入库
- 不绕过 `.data/matrix` / `.data/cache` / standard 产物直接消费 raw

research 项目必须显式声明流水线方法:

- factor: `factor/<author>/<factor_name>/manifest.json#pipeline_method`
- strategy: `strategy/<author>/<cat>/<strategy_name>/manifest.json#pipeline_method`
- 必填语义: `plugin` 表示由哪个 private plugin 驱动; `method` 表示插件内哪套方法; `workflow_kind` 表示复现 / 自研 / 变体等工作流; `entry_command` 表示用户入口; `skills` 表示关键步骤
- research 项目状态由 StateIndex 聚合 (`scanner.scan_research()`), 出错时 `python -m quant_core.state_index rebuild` 重建

### 多人多方案治理

平台用 **author 命名空间 + pipeline_method + standard 版本** 管理不同人、不同研究方案:

- **人隔离**: `<author>` 是 research 第一层边界; 不同研究员的 SPEC、rounds、align 报告和经验记录互不覆盖
- **方法隔离**: 同一研究主题可以有多个 `pipeline_method.plugin/method`, 例如 `auto-factor-replicate` 与未来 `auto-factor-*` 并存
- **成熟度隔离**: research 是探索事实源, 可以失败和分叉; standard 是审计后的稳定产物, 必须 standalone、版本不可变
- **复用边界**: 跨研究员、跨策略、跨 Web 的复用只引用 standard 包、matrix 或 cache, 不引用他人的 research 内部细节
- **治理入口**: `auto-scaffold:audit` 查目录 / manifest / StateIndex 一致性; `plugin-contract-audit` 查 private plugin 契约; `workflow-audit` 查研究流程语义
- **Web 映射**: factor / strategy 的研究页按 plugin / author / method / artifact 组织监控; 深度代码执行仍走终端 plugin command + skill

### 三步飞轮自检

| 我在做什么 | 属于 |
|----------|------|
| 写代码 / 跑回测 / 转换数据 | forward |
| 对照 SPEC / 锚点验证 / 一致性检查 | align |
| 沉淀经验 / 更新池索引 / 数据飞轮迭代 | backward |

任何 forward 必须有对应 align — 跳过 align 直接 backward 是禁忌。

---

## 核心架构原则 (P1-P15)

**P1 — Agent / Runner 严格分离**: LLM 只判断和路由, deterministic 计算 (因子值/IC/优化/归因/打包) 由 `quant_core` runner 执行。

**P2 — 两个事实源**: 代码文件 (factor.py / strategy.py) = "怎么算" (代码事实源; standard 包物理落点在数据池 code 域 `.data/<mod>/code/`, 仍是代码事实源); **统一状态库** (settings `state_db.url`: 主仓库/池侧 PostgreSQL `aqh_state`, 工作区 fallback sqlite) = "有什么、状态如何、产物在哪" (状态事实源 — 因子/策略/raw/matrix 四类快照 + raw_registry/matrix_contracts 注册声明统一收口, 由 `quant_core.state_index.scanner` 扫描 + `registry-import` 导入; 实体快照可从文件系统重建, 注册声明靠 pg_dump/registry-export 灾备)。`.data/raw/ matrix/ cache/ experience/` 是数据事实源。读取实体状态统一走 `quant_core.state_index.query`。

**P3 — 数据使用三规范**:
- raw 不可直接消费 (任何场景包括因子/策略/web)
- 消费必经 matrix 层 (统一格式 + 时间切分防未来信息)
- 结果消费走两域 result (standard) 与杂项 cache (临时), 结构统一可自由读; 写入走 runner/pipeline/CacheWriter

**P4 — 模块内闭环, 模块间引用**: 跨模块只通过 standard 包 + matrix 引用, 不串内部细节。

**P5 — research / standard 两层分离 + standalone 铁律**: research 服务 agent 探索 (git 层 `factor|strategy/<author>/`, 一级目录即 research), 不达标也无所谓, 可承载不同研究员和 private plugin 的方法差异; standard 是不可变成熟产物库 (数据池 code|result 两域), 严格审核才能入。**★ standard factor.py 必须 standalone** — 禁止 import 任何 research 目录代码 / 任何对 `factor/<author>/` 的运行时依赖。standard 在 research 目录不存在时仍必须能独立 import + 运行 (这也使其可作为数据资产分发)。违反此条的 standard 包视为无效, 必须用 `quant_core.factor.ast_extractor` 重新拆散。

**P6 — Web 是协作中心, 不替代 IDE/终端**: Web 上收 配置/触发/监控/查看/轻编辑; 深度对话 / 代码深度调试 / 本地 IDE 工作流不上 Web。单个研究定版结论的跟踪展示不进 Web, 走 frame (P15)。

**P7 — 三步飞轮**: 任何流程 forward / align / backward 三步闭环, 包括 quant_core 自身的迭代。

**P8 — 算子分层 (公共=公式文档, 个人=ops/<user> 自治)**: **公共级算子** `quant_core/factor/ops/operators/*.md` 是 markdown 公式参考, 不做代码封装; agent 看公式自己写 pandas/numpy 代码; 提升为平台级公式库须作为独立 `quant_core` 改动评审。**个人级算子**放根目录 `ops/<user>/` (author 直隔离, gitignore 不入主仓库; 研究员自编自管 — 正确性/合理性/效率全部个人负责, 平台不评审不统一管理); factor.py 内 `from ops.<user> import <fn>` 显式名引用; 平台只在三个边界介入: ① standard 入库由 `quant_core.factor.ops_inline` 自动内联进 factor.py (P5 standalone, 复杂形态报错要求手工处理) ② handoff-pack 随包携带 ③ dist 只分发骨架。编写约束见 `ops/README.md` (纯函数 / 禁 I/O / 禁 import quant_core 与 research)。不引入平台级表达式/DAG 层。

**P9 — 信任靠文档**: 每模块 `<module>/README.md` 含操作规范, 给人 + agent 共读; 每 skill 必须有 `SKILL.md`。

**P10 — 数据由 agent 驱动, 人监督**: agent 完成接入/转换/缓存, 人监督质量与边界 case。

**P11 — 项目独立性 (零外部仓库依赖)**: AQH 是独立项目, 运行时**零依赖外部仓库**。

**P12 — StateIndex 统一状态管理**: 实体状态与注册声明的唯一读写入口是 `quant_core/state_index/` (统一状态库 — settings `state_db.url`: 主仓库/池侧 PostgreSQL `aqh_state`, 工作区留空 fallback `.data/state_index.sqlite`; 可重建)。注册声明的**唯一事实源是状态库** (raw_registry / matrix_contract 表, 注册 yaml 文件已退役): 新增/修改走 `registry-import {raw|matrix} <yaml>` (临时声明文件 upsert 入库); 审计/灾备走 `registry-export` + 每日 `bin/backup_state_db.sh` (pg_dump); 研究员草稿统一走库 stage 标记 (`registry-import matrix <yaml> --stage draft` 即写即用; `aqh data push-registry` 库导出上收, 管理员 import 转正)。
- **读取**: 统一用 `query.list_entities()` / `query.get_entity()` 获取实体列表或状态
- **写入**: 不直接改 SQLite, 状态变更走 `scanner.scan_*()` (从文件系统扫描) 或 `actions.*()` (程序化操作)
- **漂移检测**: `drift.detect_all()` 比对 SQLite 与文件系统, 发现代码/产物变更自动记录 drift_event
- **CLI**: `python -m quant_core.state_index {list,search,drift,rebuild,summary,registry-import,registry-export}`
- **Web**: `/api/state/summary` + `/api/state/entities` + `/api/state/types` + `/api/state/drift`
- **钩子**: on_write.py (Write/Edit) + on_bash_entity_check.py (Bash) 自动提醒实体文件变更

绝对禁止:
- ❌ 任何 Python `import` / `from` 引用项目根目录之外的业务模块
- ❌ 任何 `sys.path` 添加项目外路径
- ❌ 任何 YAML / JSON / SH 配置含项目外绝对路径作为运行依赖
- ❌ 任何 symlink 指向项目外文件或目录
- ❌ 任何"软引用" — 即使 jupyter notebook 测试也不允许跨项目 import

允许:
- ✅ pip 安装的第三方包 (rqalpha / pandas / cvxpy 等)

运维测试:
- 始终在 AQH 工作目录运行 (`cd ~/Projects/AlchemistQuantHub`)
- 必要时显式 `PYTHONPATH=/Users/panyue/Projects/AlchemistQuantHub`

**P13 — 回测口径铁律 (时点 + 费率)**: 任何回测的调仓时点与交易费率口径统一固定, 不接受"实现细节"绕过; 偏离须先 `AskUserQuestion` 并在 SPEC 标注 (等同"数据问题不得绕道改策略参数"), 不得 agent 自行决定。

**① 时点** — 一律 **T0 出信号, T+1 收盘 (close) 调仓**: 信号生成日的下一交易日收盘成交执行调仓, **禁止信号日当日成交 / 当日收盘成交** (杜绝未来信息)。默认调仓频率时点 (均按**交易日历**对齐, 节假日/停牌顺延, 不按自然日):
- **月度调仓**: 月末最后一个交易日计算信号, **次月第一个交易日**收盘调仓
- **周度调仓**: 每周最后一个交易日 (一般周五, 遇节假日往前推) 出信号, **下周第一个交易日** (一般周一, 遇节假日顺延) 收盘调仓

**② 费率** — 单边综合费率 **千 1.5 (0.0015)**: 买卖**对称**、**含印花税** (不再单列)、**纯比例** (无最低佣金); 一次完整调仓 round-trip = 0.003。**策略回测与因子分层回测统一适用** (因子分层不再零费率); IC 等相关系数口径无费率维度, 不受影响。落地源 `quant_core.data.rqalpha_bridge.cost.SINGLE_SIDE_COST`, 经 `RQAlphaPlusRunner(use_flat_rate_cost=True)` 统一注入 (禁用 rqalpha 乘数费率模型); SPEC 不再声明 `commission_multiplier` (仅 `use_flat_rate_cost=False` 逃生口生效, 限特殊兼容场景)。

**P14 — 深度学习训练工程标准**: 任何含 `train_*.py` 的深度模型研究项目 (factor/strategy), 其训练器**必须**实现两项工程能力, 不可降级为"实现细节"或"工程优化":

1. **ep 级中继保护**: 每个 epoch 末保存 `.resume.pt` (model + optimizer + early-stop 状态, 原子写入 `tmp → os.replace`), 新 ep 覆盖旧文件; 进程中断后重启自动检测 resume 并从断点续训 (优先于 warm-start), 正式 checkpoint 保存后删除 resume。**无此保护的训练器不得上云** — 长跑被杀即从 ep=1 重跑, 浪费 GPU 时长。

2. **GPU 全调度**: 训练数据常驻 GPU (`_GpuPack` 模式: fields/close/labels/scaler 一次性 `to(device)`), per-step 采样/前处理全 torch 算子在 GPU 完成, 消除 host→device 传输和 CPU/GPU 交替空转; epoch 内 loss/metric 累积为 GPU tensor, epoch 末 `.cpu()` 同步一次。CPU 路径仅作 selftest fallback (`device.type != "cuda"` 时走旧 numpy 路径)。

> 详细模式规范 (代码结构/检查清单/参考实现) 见各 compute skill 的「深度学习训练工程标准」章节; construct skill 的「深度学习模型构建指引」章节。参考实现: `factor/panyue/abcm_research/exploration/train_r2.py`。

**P15 — Frame: 研究的固定跟踪产物 (用户 2026-11-25 提出; 设计稿, 未实施)**: 研究的定版确定性结论封成 `frame/` 下的跟踪页面组, 路径与研究目录镜像对齐 (`frame/factor/<author>/<name>/`、`frame/strategy/<author>/<cat>/<name>/`)。规范见 `frame/README.md`, 要点:
- **每个 frame 一个独立微服务**: 自带 `package.json` (start / update / check / schedule / push)、`*.html` 跟踪页、`dist/` (运行脚本与前端库本地副本)、`assets/` (静态文件 + update 生成的数据); 不起整体服务, 不依赖 Web。
- **封板指向明确**: `frame.json` 记 frame_version、研究路径、SPEC 版本、各跟踪页对应的 round 与 SPEC 条目、提交号; README 第一行用 wiki link 指向研究目录。研究出新的定版结论 → 重新封板、升主版本。
- **处理过程抽成独立代码封板** (用户选定): `pipeline/` 与 standard 包一样 standalone, 只依赖 quant_core 与第三方包, 禁止 import 研究目录与 `ops/<user>/`; 输入只能是 matrix / cache / standard 产物, frame 不维护基础数据; 中间产物写 `.data/cache/<user>_frame_<name>/`; 截止日是唯一运行参数, 逐月只追加新月份。
- **封板验收**: 在研究的截止日上重算, 与研究报告的数字对账, 对不上不封板。
- **只展示确定性结果**: 不放探索过程、被否定的方案与参数剖面; 每页先一句话现状, 主体是时序图。
- **推送当前只做本地**, 外部目标只留接口, 细节待用户定。

---

## 执行约束

### 目录纪律 (任何文件操作的最高前置)

任何 Read / Write / Edit 项目内文件前, **无例外**:

1. **先读同级 README.md** — 了解目录用途、命名规范、自动化产物禁改清单
2. **同级无说明文档时向上追溯** — 沿目录树读最近一级 README.md
3. **冲突时局部 README 优先** — 同级 README 的约束优先于本文件的通用规则
4. **同 session 已读不重复读, 跨 session 必须重读**

目的: 避免文件放错位置、违反目录纪律、误触自动化管理的产物 (如派生索引 / catalog)。

### 主动询问原则

- **绝不自行假设**: SPEC / 用户指令未提及的策略逻辑参数 → 必须 `AskUserQuestion`
- **判断标准**: 做错了用户会说"这不是我要的" → 必须问; 用户不会注意到 → 直接处理
- **提问方式**: (1) 发现什么问题 (2) 影响哪个环节 (3) 给 2-3 个可选方案。问业务决策, 不问技术细节
- **不重复提问**: 用户说过的、SPEC 写明的、代码里有的, 不再问

### ★ Agent 规模闸门 (硬约束, 用户 2026-09-08 裁定)

**任何会启动超过 5 个 agent 的任务, 必须先 `AskUserQuestion` 征得同意, 不得自行发起。**

适用范围 (按"本次操作总共会跑起多少个 agent"计, 不按单次调用计):
- `Task` / `Agent` 工具批量并发 subagent
- `Workflow` 工具的脚本 (`parallel` / `pipeline` 的 fan-out 总量, **含验证/评审等二级 agent**)
- 任何形式的多 agent 编排 (审计、对抗验证、judge panel、loop-until-dry 等)

提问时必须给出: (1) 预计 agent 总数 (含二级) (2) 目的与产出 (3) 不做的话有什么风险
(4) 有没有更省的替代方案 (单 agent / 主 agent 自查 / 只查关键维度)。

> **历史教训 (2026-09-08)**: 用户已明确说"快训练", agent 仍自行发起七维审计 ×
> 三视角对抗验证的 Workflow (数十个 agent), **10 分钟内耗尽用户全部额度**, 导致
> 云 GPU 训练被迫中断关机。审计本身查出了真问题 (中性化拟合域错配), 但**规模与
> 时机都未经用户同意** —— 有价值不等于可以先斩后奏。额度是用户的资源, 不是
> agent 可以自行支配的成本。

配套纪律:
- 用户催促推进时 (如"快点""别管 X""直接做"), **不得**用"质量把关"为由自行加码 agent 规模;
  确有必须先解决的阻断性问题, 用**主 agent 自己查**并用一两句话说明, 而不是起一队 agent。
- ultracode 等"尽量彻底"的会话设定, **不覆盖**本闸门。

### ★ 研究试验记录 (用户 2026-12-02 提出)

每个 factor / strategy 研究的**每次试验** (r[N] 与 r[N][X], 含没有独立目录的消融 / 对照 / 诊断) 都记进该研究目录的 `EVOLUTION.jsonl` (只追加), **只经 `python -m quant_core.evolution` 写入**, 规范见 `quant_core/evolution/README.md`:

- **新研究**写 SPEC 时 `init` 初心 (研究问题 / 目标 / 目标指标 / 标杆 / 不变约束 / 核心指标定义)
- **开试验前** `add` 登记: 从哪个版本改起 (出发节点, 不按编号)、动机及依据哪个节点的结论、改动、口径; 读一遍命令打印的「初心 → 现目标 → 从初心到出发节点」
- **跑完** `update` 补: 指标、相对出发节点的差与 t、判定 (采纳 / 判负 / 无差别 / 待定 / 提供信息)、一句话结论、SPEC 条目号、产物路径
- 用户拍板的节点写 `--decided-by user`; 改目标用 `goal` 单独留痕; 定版用 `mainline`
- 规划下一步前先看 `tree` / `check`; 防偏离提示是**软提示** (用户裁定不阻断), 但有提示时要在给用户的方案里说明
- manifest 的 review_gates 不再追加结论 (写进节点); 节点不复制 SPEC 正文, 只写摘要 + SPEC 条目号
- 跨项目汇总在状态库 (research_ledger / research_node, `rebuild --type research_evolution` 刷新), 看板 `frame/research_evolution/`

### SPEC 强制对齐 (因子/策略代码专项, 最高优先级)

任何 `factor/<author>/<factor_name>/` 或 `strategy/<author>/<cat>/<strategy_name>/` 代码修改前, **无例外**:

1. **Read SPEC.md 全文** — 每次动代码前重新读
2. **逐条比对** — 公式、参数值、流程顺序与 SPEC 对照
3. **发现偏差 → 停止** — `AskUserQuestion` 说明: SPEC 定义 / 修改意图 / 差异
4. **确认后先改 SPEC** — 先更新 SPEC (含版本记录), 再动代码

禁止: 以"实现细节"绕过检查 / 自行解释歧义 / 先改代码后补 SPEC。

### ★ 变更既有产物前必须先算账 + 增量优先 (硬约束, 用户 2026-09-18 裁定)

**时间永远是最值钱的要素。** 任何会改动、覆盖、重算、删除**已经产出的产物**的计划 —— raw 数据集、matrix、
score、回测轮次、缓存 —— 动手前必须先把账算清楚并写给用户看, 四个角度缺一不可:

| 角度 | 要回答的问题 |
|---|---|
| **存储空间** | 峰值占用多少? 剩余空间够不够? 是否需要边建边删? |
| **计算资源** | 要跑多久? 与当前在跑的作业抢不抢 CPU / 内存 / I/O? |
| **已有产物的历史产出时长** | 这份产物当初花了多久建出来? 推倒重来等于烧掉多少机时? |
| **破坏性** | 是否会让既有产物进入不可用/半新半旧状态? 失败了能不能回退? 下游会不会读到坏数据? |

#### 增量优先级 (从上到下依次尝试, 不到万不得已不降级)

| 优先级 | 做法 | 适用 | 要求 |
|---|---|---|---|
| **1. 行 append** | 在原产物追加新分区 (新日期 / 新标的) | 时间或标的范围扩展 | 历史分区**一个字节都不动**; 永不为了扩范围重建历史 |
| **2. 列 append** | 在原产物**原地扩列**: 逐分区 读现有 + 只算新增列 + 横向拼 + `.tmp` 原子替换 | 同一键值 (如 date × symbol) 上增加字段 / 指标 | 必须**幂等可续跑** (已含新列的分区跳过); 旧列原样保留, 下游照常可读; 中途停机只是部分分区有新列, 不是数据损坏 |
| **3. 另起新产物** | 建新数据集 | **仅当键值或粒度不同** (主键不同 / 频率不同 / 实体不同) | 同键值另起新表 = 制造重复键值数据, **禁止**; 本地维护太多同键表会让血缘、同步、质检成本翻倍 |
| **4. 推倒重建** | `--force` 全量重算 | **仅当既有产物本身是错的** | **必须先问用户**, 不得自行决定 |

**判据**: 新数据的主键与既有某张表相同 (例如都是 `date × symbol` 日频面板) → 走第 2 档原地扩列,
不要建第二张表。只有主键/粒度真的不同 (例如分钟粒度 vs 日频, 或实体从股票换成基金) 才走第 3 档。

**必须停下来问用户的情形** (不得自行决定):
- 任何 `--force` / 覆盖式重算, 且目标产物的建成耗时超过 10 分钟
- 同键值下要新建一张表 (先说明为什么不能原地扩列)
- 峰值占用超过剩余磁盘 70% 的重建
- 与正在跑的长作业抢同一资源, 可能拖慢或拖垮它

**历史教训 (2026-09-18)**: 给撤单网格表加「撤单金额」指标时, agent 直接 `--force` 全量重建 1511 天,
抹掉刚建好一小时的产物, 中途表处于 602 列 / 402 列混合状态 (停不得、只能跑完)。
正确做法是**原地扩列**: 逐日读现有 402 列 + 从上游只算新增的 200 列 + 横向拼 + 原子替换 ——
幂等、可续跑、失败不污染、下游不受影响。
而"另起一张小表"同样是错的 —— 那是在同一个 `date × symbol` 键上多养一张表。
**有更省的做法却选了推倒重来, 等同于烧用户的时间。**

### 数据问题不得绕道改策略参数 (硬约束, 与 SPEC 强制对齐同级)

任何因**数据缺失 / 起点截断 / 字段缺失 / matrix 越界**而产生的"妥协方案"——降参数 / 缩窗口 / 改频率 / 改字段 / 改区间——**一律禁止 agent 自行决定**, 无例外。

**正确流程** (任何场景, 包括 cloud 训练越界 / smoke 报错 / dry-load FAIL):

1. **立即停下**, 不动 SPEC 数值, 不动 factor.py 数值, 不动训练超参
2. **AskUserQuestion** 必须包含:
   - 数据问题的**具体范围** (matrix 名 / 起止日期 / 截断点 / 影响哪些 symbol)
   - **对 SPEC 哪个参数有影响** (引用 SPEC §N 参数名)
   - 至少 3 个可选方案:
     - **(a) 修数据** — 路由到 `/auto-data:<source>` 重拉 + `/auto-data:matrix` 重建 (默认推荐)
     - **(b) 改区间** — 缩 backtest_start, 不动训练超参
     - **(c) 改参数** — 标 [数据妥协, 待修复]
3. 用户选 (c) 才能改, 改完必须:
   - bump SPEC version
   - 在 `SPEC.3` 参数表对应行标 `[数据妥协]` + 注明"原 SPEC 值 X, 因 Y 数据问题改 Z, 待数据修复后改回"
   - 在 `SPEC.1` 暂停推进字段或 ALIGN_REPORT 中显式记录 agent 妥协事件

**历史教训**:

- **abcm r1 上云时** (2026-05-25), vwap matrix 起点 2010 导致 `HISTORY_WINDOW=3000` 越界 (回溯到 2005 越界), agent **擅自** 把 HISTORY_WINDOW 改成 1700 (训练窗口 12 年→6.6 年, SPEC §3.2 训练 10 年口径被悄悄砍半), 改完没询问也没在 SPEC 标注。这与 r3 把"原始收益率"擅自中性化 (违背原文 p7-8) 是**同类错误** — 为工程便利篡改复现忠诚度。

**判断信号** (任何一条命中 → 触发此流程):
- 报错信息含 "matrix ... 不存在" / "...在 ... 的窗口 ... 内存在缺失日期"
- dry-load FAIL / data-align 缺失
- 远端训练越界 / panel shape 不足
- 看到自己在写 "降 window / 缩 seq_len / 改 backtest_start / 跳过 NN 走 fallback" 类型的代码

这条与 "SPEC 强制对齐" 同级硬约束, 违反即视为引入复现偏差 bug, 等同于 r3 C1 中性化错误。

### 代码纪律

- 慎重创建新文件 (先确认无可复用实现, 优先扩展现有代码)
- 慎重添加新方法 (先检查是否已有功能相近的方法)
- 删除不用的代码 (重构后立即清理, 不留注释残留)
- 施工遵循 plan (有活跃 plan 时, 变更必须对应 plan 中的任务)
- standard 包入库前必须按各模块当前结构审计完整性: factor standard 为 `factor.py` (类属性 + StateIndex); strategy standard 仍按 strategy skill 契约检查 `strategy.py + SPEC.md + tags.yaml + metrics.json`

### 测试脚本目录纪律

- **所有测试脚本只允许放在项目根目录 `tests/` 下** (用户口径的根目录 test 目录; 当前仓库目录名为 `tests/`)
- **★ 测试不入 git (用户 2026-09-10 裁定)**: `.gitignore` 的 `tests/` 无中间斜杠, **匹配任意层级**的 tests 目录 (根目录与 `quant_core/factor/tests/` 等模块子目录一并覆盖); 测试脚本只是**本地临时验证产物** — 随用随写、用完即弃, 不做版本维护、不随仓库分发、不进 handoff 包; 不要为了"保留测试"去 `git add -f`
- **禁止在模块子目录新增测试脚本或测试目录**: 不在 `quant_core/**/tests/`、`factor/**/tests/`、`strategy/**/tests/`、`web/**/tests/` 等子目录落 `test_*.py` / `*_test.py` / 测试辅助脚本
- 历史遗留的子目录测试 (`quant_core/factor/tests/test_trading_calendar.py`) 已于 2026-09-10 一并移出 git, 本地文件保留; 如需实质改动, 先迁到根目录 `tests/` 再改
- 运行测试统一从根目录执行, 例如 `.venv/bin/pytest tests/`

### Skill / Plugin 工程纪律

- **每个 skill 必须有 SKILL.md** — 含: 用途、入口指令、参数、输出、上下游
- **跨 skill 共享逻辑** → 真正跨域复用的工具下沉到 `quant_core/<sub>/`；某个业务域内部共享 (如 literature 的 PoolManager) 放在该 domain 根目录的 Python lib 子包 (如 `agent/skills/literature/literature/`), 不在多处重复
- **plugin 只编排不实现** — 实现在 skill 内, plugin 只组合
- **跨 plugin 不直接调用** — 走用户指令路由层

### 中文编码规范

- **Python JSON 序列化**: 必须 `json.dumps(data, ensure_ascii=False).encode('utf-8')`, 否则中文被转义为 `\uXXXX`, 在 shell heredoc / 多层传递场景可能乱码 (U+FFFD)
- **HTTP 请求头**: 含中文 JSON 时, `Content-Type: application/json; charset=utf-8`
- **Bash heredoc 中的中文**: 避免在 Bash heredoc 直接拼接中文字符串, 改用 Python 脚本发送 API 请求
- **图表 / 内容创建**: 通过 API 创建含中文标题的图表时, 用 Python `urllib.request` 而非 `curl`, 确保编码正确

### OSS 数据同步

`.data/` 与 OSS 的数据同步一律走 `bin/oss_sync.sh`, 不直接手写 `rclone sync/copy/check/bisync` 命令。

- **入口脚本**: `bin/oss_sync.sh {push|pull|bisync|status|dry-push|dry-pull}`
- **项目级默认过滤**: `config/oss_sync.rclone-filter` — 所有默认 include / exclude 规则集中维护
- **额外参数**: 限速 / dry-run / stats 等 rclone 运行参数通过脚本透传, 例如 `bin/oss_sync.sh push --bwlimit 5M`
- **禁止绕过**: 不在 `.data/` 内维护 rclone ignore/filter 配置, 不在临时命令里复制一份排除清单

### 数据文档 Obsidian (Always Available)

`.data/` 整体作为 Obsidian vault, 通过 MCP server `data-obsidian` 在所有对话中始终可用。
覆盖: 经验池 (`experience/`)、raw 数据字典 (`raw/`)、matrix 元数据 (`matrix/`)、文献 (`literature/`) 等全部 `.md` 文档。
Obsidian 已过滤 `.parquet`/`.jsonl`/`.json`/`.csv` 等数据文件, 只暴露文档。

**文档 wiki-link 规范 (硬约束)** — `.data/` 下任何 `.md` 文档的生成 / 修改, 必须遵循 Obsidian 关联关系格式:
- **跨文档引用一律用 `[[wiki-link]]`**: 引用同 vault 内其他文档时使用 `[[path/to/file|显示文本]]`, 不用 markdown `[text](url)` 链接
- **新文档不做孤岛**: 每个新建 `.md` 至少包含 1 个 `[[上游链接]]` (指向父级 README / 数据源 / MOC) + 1 个 `[[下游链接]]` (指向子集 / 衍生 matrix / 相关经验), 使其在 Obsidian graph view 中可达
- **导航行**: raw 数据集 README 顶部需有 `> 导航: [[source-README|← 数据源]] · [[FIELD_INDEX|字段索引]]`; matrix `.md` 需有 `> 上游: [[raw-README|raw 数据集]]`
- **FIELD_INDEX 章节标题**: 各数据集章节标题中数据集名用 `[[dataset-README|name]]` 链接
- **禁止纯文本引用其他 .data/ 文档路径** — 写了路径就要做成 `[[link]]`

**工具选择纪律 (grep 优先, MCP 补位)** — 数据字段查找 / 单文档读取场景, `grep` + `Read` 完胜 MCP (更快、更精准、无噪音、不依赖 Obsidian 运行):
- **字段查找**: `grep -r "关键词" .data/raw/*/FIELD_INDEX.md` — 直接定位字段名 + 中文释义, 0.x 秒出结果
- **matrix 元数据**: `Read .data/matrix/<name>.md` 或 `grep -r "关键词" .data/matrix/*.md`
- **经验检索**: `grep -r "关键词" .data/experience/`

**仅在以下场景使用 `data-obsidian` MCP** (需要 Obsidian 图谱 / 跨文档关联能力时):
- wiki-link 图谱遍历 (查某文档的上下游关联网络)
- tag 聚合检索 (`tag_list` + `search_query`)
- 模糊探索性搜索 (不确定关键词、需要 Obsidian 排序打分时)

> 历史教训: MCP `search_simple("净利润")` 返回 6700+ 行噪音, 需 subagent 48 秒过滤; 同等任务 `grep FIELD_INDEX.md` 一步到位

---

## 环境 / 启动

- **Python ≥ 3.13** (≥ 3.14 暂不支持, rqalpha 依赖 versioneer 与 pkg_resources 冲突)
- **venv**: `.venv/` at project root — 始终使用 `.venv/bin/python3` 跑脚本
- **依赖管理**: `uv sync` (核心) / `uv sync --all-extras` (全量) / `uv add <pkg>` (新增)
- **配置加载优先级**: 环境变量 `AQH__SECTION__KEY` > `config/settings.yaml` > `config/settings.example.yaml`
- **统一启动**: `bin/start.sh init | web | claude | codex`
- **No test suite enforced globally**; 单测统一在根目录 `tests/` (合成数据), 跑 `.venv/bin/pytest tests/`; 不在子目录新增测试脚本

---

## 文档跳转

- 顶层架构 / 用户视角: `README.md`
- 模块规范 (操作 / 禁忌 / 上下游): `<module>/README.md` (data / factor / strategy / agent / web / quant_core / frame)
- 数据源机读元数据: 统一状态库 `raw_registry` 表 (registry yaml 已退役; 新增数据集 `registry-import raw <声明yaml>`)
- raw 数据字典 (人读): `.data/raw/<source>/README.md` (随数据池维护, 不入 git)
- matrix 元数据: `.data/matrix/<name>.md` (4 节强制) + `.data/matrix/CATALOG.md` (派生)
- skill 入口: `agent/skills/<domain>/<skill>/SKILL.md`
- subagent 规范: `agent/subagents/<name>.md` (含 `auto-data-ops` 三层数据盘点 / 获取统一入口)
- 插件清单: Claude 用 `.claude-plugin/marketplace.json`; Codex 用 `.agents/plugins/marketplace.json` + `agent/plugins/{common,public,private}/*/.codex-plugin/plugin.json`; Antigravity 用 `.agents/{plugins,skills}.json`
- **本机个人共享知识库**: `agent/knowledge/INDEX.md` (仅本机跨 Claude / Codex / Antigravity 共享, 已 gitignore; 查经验先看索引或 `grep -rni`, 新经验按 `knowledge` skill 写入 `agent/knowledge/inbox/<agent>/`)
