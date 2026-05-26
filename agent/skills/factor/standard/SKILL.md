---
name: standard
description: 因子标准化入库工具 — 把研究产物按 factor/standard/<style>/<factor_name>/v{N}/ 当前标准包结构入库 (factor.py + MANIFEST.json), catalog.yaml 聚合索引 → registry.yaml 派生管线配置 → cache 第三层自动维护. 三来源 (research_replication / matrix_derived / self_built). 触发词：/auto-factor-replicate:standard、标准化、入库、定版
argument-hint: [factor_name] [--origin research_replication|matrix_derived|self_built] [--bump major|minor|patch]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
# ── 流程编排 (详见 /auto-factor-replicate:factor) ──
phase: 4
depends-on: ["align(full) 通过 (research_replication) | matrix 字段就绪 (matrix_derived)"]
produces:
  - "factor/standard/<style>/<factor_name>/v{N}/ (factor.py + MANIFEST.json)"
  - ".data/cache/factor/<style>/<factor_name>/artifacts/checkpoints/ (模型类因子可选权重资产)"
  - "factor/standard/catalog.yaml (唯一注册源, rebuild_catalog 派生)"
  - "data/pipeline/sources/factor_standard/registry.yaml (管线配置, 从 catalog 派生)"
  - "{paths.cache.factor}/<style>/<factor_name>/ (score / ic / groups / meta.md, 管线自动维护)"
next: /auto-factor-replicate:experience | /auto-factor-replicate:ops  # 旁路由 (并行触发)
skip-allowed: false
data_env:
  matrix_inputs: []                 # 由 factor.py.dependencies 解析得来
  cache_inputs: []                  # 复合因子可声明上游 cache
  cache_outputs:
    - "{paths.cache.factor}/{style}/{factor_name}/score.parquet"
    - "{paths.cache.factor}/{style}/{factor_name}/ic.parquet"
    - "{paths.cache.factor}/{style}/{factor_name}/groups.parquet"
    - "{paths.cache.factor}/{style}/{factor_name}/meta.md"
  prevent_self_loop: true
  origin: any                       # 三来源 (research_replication | matrix_derived | self_built)
---

# /auto-factor-replicate:standard — 因子标准化入库 (Phase 4)

> **核心定位**: 把已通过验证的因子冻结为不可变 standard 版本 + 接入数据维护管线 + 进入 cache 第三层 + 注册定时跑批. **不是简单归档**, 是把因子真正"上架"为持续生产数据的资产.
>
> **强约束**: 标准化作业**必须**通过 `scripts/standardize.py` 执行 (文字描述无强约束力). agent 看本 SKILL.md 是为了理解流程意图, 实际操作走脚本.

---

## §1 用途与适用

### §1.1 标准化的四个目的

| # | 目的 | 落地形态 |
|---|------|---------|
| 1 | **冻结代码 + 元信息** | `factor/standard/<cat>/<name>/v{N}/` 不可变包 (`factor.py + MANIFEST.json`) |
| 2 | **维护聚合索引** | `factor/standard/catalog.yaml` 从 MANIFEST 扫描派生 |
| 3 | **接入数据维护管线** | `data/pipeline/sources/factor_standard/registry.yaml` 从 catalog 派生 |
| 4 | **进入 cache 第三层 + 定时跑批** | `{paths.cache.factor}/{style}/{factor_name}/` 落库 + cron 注册 (gateway 待补) |

### §1.2 双路径适用性

| 路径 | 适用场景 | 上游 |
|------|---------|------|
| **research_replication** | 研报复现因子, 走完整 4 步流水线 | spec → construct → backtest → align (全 PASS) |
| **matrix_derived** | 基于 matrix 字段直接公式衍生, 无研报对齐需求 | matrix 字段就绪 (经 `auto-data:matrix-build`) |
| **self_built** | 自研因子, 无外部研报锚点 | spec → construct → backtest |

---

## §2 前置条件

### §2.1 通用前置 (双路径都需)

- ✅ `FactorRegistry().discover()` 能动态发现该因子 (research_replication/self_built) 或用户提供因子简短意图 (matrix_derived)
- ✅ `factor.py` 实现了 `quant_core.factor.BaseFactor` 子类 + `dependencies` 元组 + `calc(self, data)` 或 `calc(self, data, *, data_meta=None)` 方法 (base 导入兼容旧包)
- ✅ matrix 数据就绪 — 主 agent 调 `MatrixCatalog.get_by_field()` 验通过 (大批量需求可委派 auto-data-ops 做 read-only 盘点), 所有 `dependencies` 字段都能从 `MatrixAdapter` 加载
- ✅ 上游 matrix 构建链路已沉淀到 data pipeline — 允许 construct/backtest 阶段先在 research/exploration 放临时 raw→matrix 草稿, 但进入 standard 前必须迁移到 `data/pipeline/sources/<group>/<dataset>/`, 并在 SPEC.md 记录该 pipeline 入口; exploration 旧脚本只能作为 wrapper
- ✅ `quant_core.factor.dependency_graph.FactorDependencyGraph` 校验通过 (无自环 / 循环 / 输出冲突)

### §2.2 research_replication 额外前置

- ✅ `rounds/r{N}/BACKTEST_REPORT.md` 存在 + `_metadata.json.phases.backtest_factors = "done"`
- ✅ `rounds/r{N}/BACKTEST_REPORT.md` 因子结果无严重异常
- ✅ 每个 `rounds/r{N}/factors/<FACTOR_CODE>/` 必须有 `leakage_audit.json` 且 `status != FAIL`
- ✅ 每个 `factor_quick_check.json` 必须含 `standard_low_frequency` 与 `checks.leakage_audit_status`
- ✅ 模型类因子若存在 `rounds/r{N}/checkpoints/`, 必须有 `checkpoint_registry.json`, 且无 missing seed/year
- ✅ `rounds/r{N}/ALIGN_REPORT.md` 存在 (有研报来源时) + `phases.align_full = "done"` (差距 < 5%)

### §2.2.A 因子验证状态机

MANIFEST.json 中 `validation_status` 字段标识因子的验证程度:

| 状态 | 含义 | 进入条件 |
|------|------|---------|
| `pending` | 代码合规但未验证 | construct 通过 |
| `provisional_pass` | 因子层 IC 方向正确, 但无原文单因子锚点 | backtest 通过量级检查 (§2.A 门控) |
| `strategy_validated` | 已被策略组合锚点间接验证 | strategy align 偏差 ≤ 5% |
| `accepted_with_residual` | 通过但存在已解释残差 | 残差已记录归因 (ALIGN_REPORT) |

**入库门控**:
- `strategy_validated` / `accepted_with_residual` → 直接入库
- `provisional_pass` → 需用户显式批准 (`AskUserQuestion`: "该因子无原文单因子锚点, IC 方向正确但精度未验证, 是否入库?")
- `pending` → 拒绝入库, 路由 `/auto-factor-replicate:backtest`

**MANIFEST.json 新增字段**:
```json
{
  "validation_status": "strategy_validated",
  "validation_scope": "strategy align r1 偏差 < 5%",
  "residual_explanation": null
}
```

### §2.3 matrix_derived 额外前置

- ✅ 用户提供因子公式描述 (一句话) + matrix 字段清单
- ✅ 主 agent 确认 matrix 字段全部就绪 (大批量需求可委派 auto-data-ops 做 read-only 盘点)
- ✅ 公式不含研报锚点 / 无外部对齐需求 (有则改走 research_replication)

### §2.4 前置不通过的处理

| 失败 | 路由 |
|------|------|
| matrix 字段缺失 | `/auto-data:matrix-build` 先转换 |
| matrix 字段由 research 私有脚本生成 | 先执行“research 草稿 → data pipeline”迁移, 迁移后再跑 `standardize.py`; 脚本会拒绝未迁移状态 |
| backtest 未跑 (research_replication) | 拒绝标准化, 路由 `/auto-factor-replicate:backtest` |
| backtest 结果异常 (research_replication) | AskUserQuestion: 修代码 / 排查数据上游 / 用户确认接受 |
| leakage_audit FAIL / 缺低频 T+1 标准产物 | 拒绝标准化, 路由 `/auto-factor-replicate:backtest` 重新补产物 |
| 模型权重 registry 缺失或 seed/year 不全 | 拒绝标准化, 先运行 [[agent/skills/factor/backtest/scripts/register_checkpoints.py\|register_checkpoints.py]] 或补回权重 |
| align 差距 > 5% (research_replication) | 拒绝, 路由 `/auto-factor-replicate:align(full)` 复审 |

**★ 字段缺失判断硬约束**: 通用规则见 `CLAUDE.md` "数据使用流程 → ★ raw 字段判断硬约束". 在判定 "matrix 无法构建" 前**必须**先扫 `.data/raw/<source>/FIELD_INDEX.md`, 单表无 ≠ 全库无 (主表 mean + 衍生表 std/dev 分立设计).

---

## §3 标准包结构 (factor/standard/&lt;style&gt;/&lt;factor_code_lower&gt;/v{N}/)

standard 因子保留当前版本化结构: `factor/standard/<style>/<factor_code_lower>/v{N}/`, **每个 factor_code 一个独立目录**, `latest` 指向当前活跃版本. 多因子项目入库时拆散为多个独立目录, 每个版本目录单类 factor.py.

**路径命名约定**:
- `<style>`: Barra 风格 (见 §3.0), 全小写
- `<factor_code_lower>`: factor_code 全小写 (避免 macOS APFS case-insensitive 冲突); factor_code 类属性仍是大写 (`MY_FACTOR`), 仅文件系统路径用小写 (`my_factor`)

### §3.0 ★ Barra 风格分类机制

standardize.py 自动调 `classify_by_barra.py` 计算因子在 10 个 Barra 风格上的暴露 (月度截面 rank IC), 综合 (a) 最强暴露 (b) 经济学语义关键词 (c) 用户确认, 给出分类决定:

| 步骤 | 操作 |
|---|---|
| 1 | 跑 FactorRunner 落 cache (`.data/cache/factor/<style>/<factor_code_lower>/score.parquet`) |
| 2 | 对 `_tags_schema.yaml` 中每个 Barra 风格的 reference 计算 IC |
| 3 | 主分类判定 (`primary_style_min_ic=0.15` 单一暴露; `multi_style_threshold=0.10` 多风格混合) |
| 4 | 单一显著 → 自动归类 (e.g. 某因子 IC sentiment=0.51 → sentiment) |
| 5 | 多风格混合 / 无显著 → AskUser 结合经济学语义判断 |
| 6 | **禁止默认 other** — only 当所有 \|IC\| < 0.05 且语义不属任一风格时 |

工具: [[agent/skills/factor/standard/scripts/classify_by_barra.py|classify_by_barra.py]]

### §3.1 目录结构 (★ 极简; 数据资产在 cache)

```
factor/standard/<style>/<factor_code_lower>/
├── v1/
│   ├── factor.py        # 单类 BaseFactor 子类
│   └── MANIFEST.json    # 当前 MANIFEST 结构 (origin / style / source_path / upstream_factor_codes / matrix_inputs / audit_status)
└── latest -> v1

# 配套 (由 factor_standard pipeline 落, 见 §6):
{paths.cache.factor}/<style>/<factor_code_lower>/      # cache 第三层 (根路径来自 config/settings.yaml)
├── score.parquet / ic.parquet / groups.parquet / meta.md / _registry.json
└── artifacts/        # 可选: 模型类因子的可复算资产
    ├── MODEL_ARTIFACTS.json
    └── checkpoints/
        ├── checkpoint_registry.json
        └── <dataset>/<mode>/year_<YYYY>_seed_<i>.pt
data/pipeline/sources/factor_standard/registry.yaml  # 管线投影 (不保存 cache_dir)
factor/standard/catalog.yaml                    # 派生索引 (build_catalog.py 重建)
```

**精简原则**:
- factor.py = 定义 (公式 + Dependency + calc)
- MANIFEST.json = 当前元信息事实源 (不内嵌 metrics 摘要)
- `.data/cache/factor/.../artifacts/checkpoints` = **仅模型类因子允许** 的标准化权重资产; 必须 cache 内相对路径, 禁止依赖 research/rounds 运行时路径. 未来增量计算当前年度 score 时优先加载该目录中的 checkpoint/scaler/symbol universe.
- **Git 范围内只落脚本/元信息**: 二进制权重、scaler、symbol universe、运行日志等非脚本运行态不得放入 `factor/standard/`; 统一随 score 放入 `.data/cache/factor/<style>/<factor_name>/`.
- 所有产物分指标 (score / ic / groups / coverage 等) 落 `.data/cache/factor/<style>/<factor_code_lower>/`
- 不放 SPEC.md (research 侧唯一来源, 通过 `factor/research/catalog.yaml` 反查)
- 不新增 tags.yaml / metrics.json (必要元信息只保留在 MANIFEST.json; 历史文件不主动迁移)
- 不放 tests/ (契约由 FactorRegistry 全局校验, 不需要 per-factor 测试)

**research → standard 关系**: `factor/research/catalog.yaml` 集中记录:

```yaml
factors:
  - research_project: hf_tech_factor
    research_path: factor/research/panyue/hf_tech_factor/
    spec_md: factor/research/panyue/hf_tech_factor/SPEC.md  # SPEC 唯一在 research 侧
    standard_factors:
      - HF_TECH_MONEY_FLOW_HF_DECAY
      - HF_AGGR_MONEY_FLOW_DAILY
      - NEUT_MONEY_FLOW_HF_DECAY
```

standard 用户查 SPEC: 通过 catalog.yaml → research_path → SPEC.md 反向查找.

### §3.2 各文件职责

| 文件 | 职责 | 生成方式 |
|---|---|---|
| `factor.py` | 单类 BaseFactor 子类 + 计算逻辑 | 多因子 research 项目入库时, 用 AST 拆散为单类 (§3.3) |
| `MANIFEST.json` | 当前元信息: factor_code / origin / category / style / version / source_path / audit_status / upstream_factor_codes / matrix_inputs | `standardize.py` 自动 |
| `.data/cache/factor/.../artifacts/checkpoints/` | 模型权重、scaler、symbol universe、ready_from、train/val span 等复算资产 | `standardize.py` 从 `rounds/r{N}/checkpoints/` 复制并改写为 cache 相对 registry |

**MANIFEST.json 结构**:

```json
{
  "factor_code": "<FC>",
  "origin": "research_replication | matrix_derived | self_built",
  "style": "sentiment | momentum | value | ...",
  "sub_style": "...",
  "category": "<cls.category>",
  "version": "<cls.version>",
  "horizon": "<freq>",
  "capacity": "<estimated>",
  "freshness": "<日延迟>",
  "source_path": "factor/research/<user>/<name>/",
  "upstream_factor_codes": ["<UPSTREAM_FC>"],
  "matrix_inputs": ["<matrix_name>"],
  "audit_status": "passed | below_anchor_overridden",
  "validation_status": "strategy_validated | accepted_with_residual | ...",
  "model_artifacts": {
    "type": "torch_checkpoints | composite_factor",
    "storage": "cache",
    "cache_relative_path": "artifacts/checkpoints",
    "registry": "artifacts/checkpoints/checkpoint_registry.json",
    "years": [2017, 2018],
    "seeds": [0, 1, 2]
  },
  "updated_at": "<ISO datetime>"
}
```

### §3.3 多因子拆散入库

研究项目 `factor/research/<user>/<name>/exploration/factor.py` 含 N 个 Factor 类时, standard 入库**强制拆散**: 每个 Factor 类一个独立 `<style>/<factor_code_lower>/` 目录.

**拆散流程**:
1. 对每个 Factor 类 (按 factor_code):
   - 创建 `factor/standard/<style>/<factor_code_lower>/v{N}/` 目录
   - **factor.py**: AST 提取该 Factor 类 + 共享 imports / module-level helpers, 主类重命名为 `Factor`
   - **MANIFEST.json**: 含 origin / source_research_path / upstream_factor_codes / matrix_inputs / version
   - **cache**: `.data/cache/factor/<style>/<factor_code_lower>/` 含 score / ic / groups / coverage / quick_check / meta
2. 更新 `factor/research/catalog.yaml` 记录 standard_factors 列表
3. `FactorRegistry.rebuild_catalog()` 更新 standard catalog
4. 入库 gate (§8 verify_standard.py): MANIFEST + import + dependency + cache/catalog 契约校验

**所有 origin 一视同仁** — research_replication / matrix_derived / self_built 走同一拆散流程, 用 `MANIFEST.origin` 区分.

---

## §4 双路径分支

### §4.1 research_replication 路径 (主线)

**触发**: align(full) 通过 + 用户确认进入标准化.

**步骤** (全部由 `standardize.py --origin research_replication` 执行):

```
Step 1: 读 research/{user}/{name}/ + rounds/r{N}/ 主轮次产物
Step 2: 检 factor.py 内 Factor 类数量 (单因子 = 1 个; 多因子 = N 个) — N 个则验证每个 factor_code 全局唯一
Step 3: 分配 v{N+1} (扫 factor/standard/<cat>/<name>/ 取 max + 1)
Step 4: 校验并固化上游 matrix 构建链路:
        - 路径 A: 已直接注册到 data/pipeline/sources/<group>/<dataset>/ → 检查 SPEC provenance 与文件存在
        - 路径 B: research/exploration 存在临时 build*matrix*.py → 先迁移实逻辑到 data pipeline, 原脚本改 wrapper
        - 若 exploration/build*matrix*.py 仍含 raw_to_matrix / .data/raw / .data/matrix 实逻辑, standardize.py 拒绝
Step 5: 复制代码:
        - exploration/factor.py → v{N+1}/factor.py
Step 6: 写 MANIFEST.json (当前结构; 不写 metrics.json / tags.yaml / tests)
Step 7: 重建 factor/standard/catalog.yaml
Step 8: 从 catalog 派生 data/pipeline/sources/factor_standard/registry.yaml
Step 9: 调 factor_standard pipeline 落 cache 第三层:
        - score.parquet
        - ic.parquet / groups.parquet
        - meta.md / _registry.json
Step 10: 校验 — verify_standard.py 跑契约检查 (详见 §8)
Step 11: 更新 latest -> v{N+1} symlink
Step 12: 输出标准化报告 + 路由旁路由 (experience / ops)
```

### §4.2 matrix_derived 路径 (简化分支)

**触发**: 用户意图明确, 公式简单 (单字段或 ≤ 3 字段加权), 无研报对齐需求.

**步骤** (`standardize.py --origin matrix_derived`):

```
Step 1: 用户提供因子简短意图 + 公式 + matrix 字段清单
Step 2: agent 检 data/registry.yaml + field_registry, 确认 matrix 就绪
        缺 → 主 agent 调 source skill 拉 raw + matrix-build skill 转 matrix (大批量盘点可先委派 auto-data-ops 做 read-only 盘点确认缺哪层, 但执行由主 agent 完成)
Step 3: agent 写 factor.py (BaseFactor 子类) + 简化 SPEC.md (5 节: 来源 / 公式 / 数据合约 / 输出 / 局限)
Step 4: FactorDependencyGraph 校验 (cache_outputs 不冲突, 不引用自己)
Step 5: 分配 v{N+1} 同 4.1
Step 6: 写 MANIFEST.json (origin = matrix_derived)
Step 7: 同 4.1 Step 6-11 (catalog → registry → cache → verify)
```

### §4.3 双路径对比

| 维度 | research_replication | matrix_derived |
|------|---------------------|----------------|
| 入口 | rounds/r{N}/ 完整产物 | 用户简短意图 + matrix 字段 |
| SPEC 强度 | 完整 (含 §0-§7 + 锚点) | 简化 (5 节) |
| 是否走 align | ✅ (有研报时) | ✗ |
| 标准包路径 | `factor/standard/<cat>/<name>/v{N}/` (扁平, 不分子目录) | 同 |
| origin 记录 | MANIFEST.origin = research_replication | MANIFEST.origin = matrix_derived |

> **共用入库路径**: 双路径都进 `factor/standard/<cat>/<name>/v{N}/` (扁平 by category, 不再有 from_research/ from_matrix_derive/ 子目录). origin 仅作为 MANIFEST 字段, 不影响目录结构.

---

## §6 注册与派生链 (★ catalog 唯一注册源)

> **架构 (2026-05-13 定稿)**: MANIFEST.json 是 per-factor 事实源, catalog.yaml 是唯一注册源 (聚合), registry.yaml 从 catalog 派生管线配置. cache 第三层由管线自动维护.

### §6.0 ★ 派生链

```
factor.py + MANIFEST.json (per-factor 事实源, 人写+tool写)
  ↓ FactorRegistry.rebuild_catalog()   扫 MANIFEST + factor.py → 聚合
catalog.yaml (唯一注册源, 身份+状态)
  ↓ rebuild_pipeline_registry()        读 catalog + MANIFEST.matrix_inputs → 管线配置
registry.yaml (管线投影, 派生)
  ↓ FactorStandardPipeline             读 registry → 跑 FactorRunner → 落 cache
.data/cache/factor/<style>/<factor_name>/     (自动维护)
```

**registry.yaml 独有字段的派生规则**:

| 字段 | 派生来源 |
|---|---|
| `indicators` | 固定: `[score, ic, groups]` |
| `matrix_inputs` | MANIFEST.json 已有 → 直接取; 无 → introspect factor.py dependencies |
| `cache_inputs` | MANIFEST.json `upstream_factor_codes` |
| `schedule` | 默认 `0 21 * * *`; MANIFEST 可声明 override |
| `incremental_ready` | 默认 `true`; MANIFEST 可声明 override |
| `style` | MANIFEST.style; 无则用标准包一级目录 |
| `model_artifacts` / `model_update_policy` | 模型类因子的 cache 权重资产与持续训练策略; 从 MANIFEST 原样投影 |

cache 目录不是 registry 字段, 由 `config/settings.yaml` 的 `paths.cache.factor` + `{style}/{factor_name}` 派生。

**★ 触发时机** (rebuild 链何时跑):

| 触发场景 | 入口 | 动作 |
|---|---|---|
| standardize.py 入库最后一步 | 自动串联 | rebuild_catalog → rebuild_pipeline_registry → init_factor |
| CLI 手动重建 | `python -m data.pipeline.sources.factor_standard.cli rebuild` | rebuild_catalog → rebuild_pipeline_registry |
| FactorRegistry 修复 / 因子删除后 | `FactorRegistry().discover().rebuild_catalog()` + `rebuild_pipeline_registry()` | 同上 |

两个派生文件均可随时重建, 丢了不怕 — 事实源是 factor.py + MANIFEST.json.

### §6.1 关键接口 (供 agent 参考, 实际由 standardize.py 自动调)

| 操作 | 入口 | 何时调 |
|---|---|---|
| 重建 catalog.yaml | `FactorRegistry.rebuild_catalog()` | standardize 内部 / CLI rebuild |
| 派生 registry.yaml | `rebuild_pipeline_registry()` | catalog rebuild 后自动链式 |
| 初始化 cache (跑 FactorRunner) | `FactorStandardPipeline.init_factor` | standardize 内部 |
| 增量更新 cache | `cli.py update {factor_code}` | 用户手动 (M3+ 自动) |
| 规划模型权重更新 | `cli.py plan-model {factor_code}` | 复杂模型因子增量前 |
| 查看 cache 状态 / 孤儿检测 | `cli.py status` | 用户手动 |

### §6.2 cache 第三层路径 (按 Barra 风格分层)

> **三层 cache 体系**:
> - **第一层** — 临时计算缓存 (research/exploration 内部, 不入库)
> - **第二层** — backtest round 级中间产物 (`rounds/r{N}/intermediates/`, 单轮一致性, 多因子各类的中间值各自归档)
> - **第三层** — 标准因子持续生产数据 (`.data/cache/factor/{style}/{factor_name}/`, 全局共享, 增量维护)

标准化后落第三层:

```
.data/cache/factor/{style}/{factor_name}/        # 示例: .data/cache/factor/value/bp_mrq/
├── score.parquet         # date × symbol 因子值 (单 Factor) 或子目录 (多 Factor); 增量 append
├── ic.parquet            # IC 时序 (默认 h=21d)
├── groups.parquet        # 分组净值 (默认 n_groups=10)
├── meta.md               # lineage (factor_code / dependencies / shape / coverage, CacheWriter ↔ 结果对象 联动落)
├── _registry.json        # 标准化元数据 (factor_code / version / origin / 增量边界 / lineage 汇总)
├── artifacts/            # 模型类因子可选: checkpoints / plans / logs / status
└── barra_exposure.json   # Barra 风格暴露矩阵 (classify_by_barra.py 落)
```

★ **目录命名按 Barra 风格分层** (`{style}/{factor_name}`), 而非旧的 `{user}_factor_{name}`. 这与 `factor/standard/{style}/{factor_name}/v{N}/` 路径对齐.

### §6.2.1 incremental_ready 判定

`standardize.py` 强制检查 `factor.py` 是否支持增量:

| 条件 | 判定方式 | incremental_ready |
|------|---------|------------------|
| BaseFactor 子类 | FactorRunner.run(start, end) 接管时间范围 | ✅ true |
| 老 main() 范式含 `AQH_FACTOR_START_YEAR / AQH_FACTOR_END_YEAR / AQH_FACTOR_EVAL_START / AQH_FACTOR_EVAL_END` 环境变量读取 | grep 环境变量 | ✅ true |
| 既非 BaseFactor 子类又无环境变量 | grep 不到 | ❌ false (拒绝标准化) |

不通过 → AskUserQuestion: 自动改 `factor.py` 加环境变量 vs 用户手工修.

> **注意**: 老 main() 范式仅兼容已入库的存量因子。新因子 (construct 后入库) 严禁 main() 范式 (参见 construct §3.2 "废弃 main() 范式")。

### §6.2.2 复杂模型因子的增量训练调度

复杂模型因子 = score 依赖可增量训练的模型权重, 且训练可能需要非本地计算资源。此类因子必须在 MANIFEST 中声明 `model_update_policy`; 由 `quant_core.runtime.ModelUpdatePlanner` 决定下一步是直接推理还是先训练, pipeline 不允许静默冷启动训练。

标准语义:
- `factor/standard/<style>/<factor>/vN/` 只放 `factor.py` / `MANIFEST.json` / 可选 `train.py` 这类脚本。
- `.data/cache/factor/<style>/<factor>/artifacts/checkpoints/` 放权重、scaler、symbol universe、checkpoint registry。
- `.data/cache/factor/<style>/<factor>/artifacts/plans/` 放 `model_update_plan_*.json`, 供 Featurize/gateway 消费。
- `FactorStandardPipeline.update_factor()` 若发现缺年度权重, 返回 `requires_training` 并写 plan; 不直接训练、不产出 NaN score。
- 单因子 `train.py` 若存在, 必须接受 `--plan`, 并只把 checkpoint/status/log 写入 `.data/cache`.

`model_update_policy` 最小结构:

```json
{
  "kind": "annual_checkpoint",
  "inference_policy": "exact_year",
  "retrain_start_year": null,
  "train_entrypoint": "train.py",
  "execution": {"gpu_required": true, "preferred_backend": "featurize", "local_allowed": false},
  "resource_profile": {"parallel_axes": ["dataset", "mode", "seed"], "expected_seed_count": 3}
}
```

**年度 checkpoint 围栏 (硬约束)**:
- 研报复现 / self_built 的年度滚动模型默认必须 `inference_policy="exact_year"`: score 年份 Y 只能使用 year=Y 的 checkpoint；year=Y 的 checkpoint 内部可按报告语义使用 Y-1 作为验证期, 但文件命名仍以“服务/打分年份”记录。
- `latest_available_until_retrain_start` 只允许用于明确支持“模型跨年沿用”的生产因子, 且 MANIFEST 必须显式写 `allow_year_alias: true` 并在 SPEC/README 说明依据。否则 `ModelUpdatePlanner` 会把 alias 转为缺失年份训练任务或 blocked, 不得继续 update。
- 每次 `cli.py plan-model {factor_code}` / `update {factor_code}` 后, agent 必须检查并汇报 `training_tasks`、`blocked_ranges`、`model_year_aliases`。`model_year_aliases` 非空不是普通 warning: 没有 `allow_year_alias: true` 时必须停止；即便允许, 也要在报告中说明 `score_year -> model_year` 的业务依据。
- 不允许为了省 GPU 时间把缺失年份 checkpoint 静默映射到上一年; 如缺年, 正确动作是生成 plan、上云训练、回收 artifacts 后再推理。
- 起始时间不套用普通因子的“近 10 年”默认值: cache 已存在时从 `_registry.json.last_date + 1` 增量补齐; cache 未初始化时从 matrix 可执行起点与最早完整 checkpoint `ready_from` 二者较晚者开始. 若模型训练资产更晚, 以模型可服务水位为准。

### §6.3 定时跑批 (gateway 待补)

> ⚠️ **当前状态**: gateway 调度功能尚未建好, 本节描述的是**目标态** — 标准化时仅在 registry.yaml 中注册 schedule 字段, 实际 cron 触发等 gateway 落地后启用.

**目标态执行链路**:

```
gateway cron (每日 21:00)
  ↓
读 data/pipeline/sources/factor_standard/registry.yaml
  ↓
对每个 incremental_ready=true 的因子:
  1. 检 cache 已有边界 (score.parquet 最新日期)
  2. 设置 EVAL_START = (last_date + 1), EVAL_END = T
  3. 调 FactorStandardPipeline.update_factor()/FactorRunner.run() 跑增量
  4. 增量结果 append 到 cache score.parquet
  5. 重算 IC / groups (基于完整时间序列)
  6. emit 结果对象 落 .data/cache/factor/<style>/<factor_name>/
  7. 失败 → notify 用户
```

**当前态**:
- standardize.py 已串联 build_catalog → rebuild_pipeline_registry → init_factor
- cron 实际触发由 gateway 落地后接入 (待 web 模块就绪)

### §6.4 跨 skill 协同变更

| skill | 变更 | 说明 |
|-------|------|------|
| **construct** | factor.py 模板含 `START_YEAR / END_YEAR / EVAL_START / EVAL_END` 环境变量 | 已有 (construct §3.2) |
| **standard** | build_catalog + rebuild_pipeline_registry + incremental_ready 校验 | 本文档 |
| **gateway** (M3+) | cron 触发 + 因子增量 + cache 累加 | 待补 |

---

## §7 standardize.py 强约束流程 (script-driven)

> **强约束铁律**: 标准化作业**不允许 agent 手工 cp/mv/Edit** 文件. 必须走 `standardize.py` 入口 — 文字描述无强约束力, 脚本才是唯一执行通道.

### §7.1 入口脚本

```bash
# research_replication 路径
.venv/bin/python3 agent/skills/factor/standard/scripts/standardize.py {factor_name} \
    --origin research_replication \
    --user $(git config user.name) \
    [--bump major|minor|patch]   # 默认 minor

# matrix_derived 路径
.venv/bin/python3 agent/skills/factor/standard/scripts/standardize.py {factor_name} \
    --origin matrix_derived \
    --user $(git config user.name) \
    --formula "<公式描述>" \
    --matrix-fields "bp_mrq,close" \
    [--category value|profit|...]

# dry-run 模式 (仅校验, 不写)
... --dry-run

# 校验已存在的标准包
.venv/bin/python3 agent/skills/factor/standard/scripts/verify_standard.py factor/standard/value/bp_mrq/v1/
```

### §7.2 standardize.py 内部步骤

| 步骤 | 调用脚本 / 函数 | 职责 |
|------|---------------|------|
| 1 | `_check_preconditions()` | §2 前置校验 |
| 2 | `_check_multi_factor_classes()` | 扫 factor.py 内 Factor 类数量, 拆散验证 factor_code 全局唯一 |
| 3 | `_copy_code()` | 复制 factor.py (多因子 AST 拆散为单类) |
| 4 | `classify_by_barra.py` | Barra 风格分类 → 确定目标 `<style>/` 目录 |
| 5 | `_gen_manifest()` | 写 MANIFEST.json (当前结构: matrix_inputs / audit_status / origin 等) |
| 6 | `build_catalog.py` | 扫 MANIFEST → catalog.yaml |
| 7 | `rebuild_pipeline_registry.py` | 从 catalog 派生 → registry.yaml (管线配置) |
| 8 | `FactorStandardPipeline.init_factor` | 读 registry → 跑 FactorRunner → 落 cache |
| 9 | `verify_standard.py` | §8 检查 |
| 10 | `_emit_report()` | 输出标准化报告 + 路由旁路由 |

### §7.3 失败处理

任一步失败 → `standardize.py` 自动 rollback (删已写文件) + 输出失败原因 + 退出码 1.

不允许部分成功状态. 标准化是**原子事务**.

---

## §8 验证与编目 (verify_standard.py 契约检查)

```bash
.venv/bin/python3 agent/skills/factor/standard/scripts/verify_standard.py {standard_path}
```

| # | 检查项 | PASS 标准 | FAIL 处理 |
|---|--------|----------|---------|
| 1 | 2 必需文件齐 | factor.py + MANIFEST.json | 拒绝标准化, 让 standardize.py 重跑 |
| 2 | factor.py P11 合规 | import 通过 `quant_core.factor` / `quant_core.factor.base` 兼容入口 | grep 外部业务仓库字眼, 命中 raise |
| 3 | MANIFEST 结构完整 | 必含 factor_code / origin / category / matrix_inputs / audit_status | jsonschema 校验 |
| 4 | MANIFEST sha256 (可选) | 当前 MANIFEST 无 files 时跳过; 若声明 files 则校验 sha256 | 修正 MANIFEST |
| 5 | model_artifacts (可选) | 若 MANIFEST 声明 torch_checkpoints, `.data/cache/factor/.../artifacts/checkpoints` 下 registry/seed/year 文件完整且路径全为 cache 相对路径 | 补齐/重建 checkpoints registry |
| 6 | incremental_ready | BaseFactor 范式或老环境变量范式 | 修 factor.py |
| 7 | FactorDependencyGraph | 无自环 / 循环 / 输出冲突 | 修依赖声明 |
| 8 | cache 第三层 | `{paths.cache.factor}/{style}/{factor_name}/` 存在并含必备产物 | 跑 factor_standard pipeline |
| 9 | catalog.yaml 编目 | catalog.yaml 含本因子 entry | rebuild 链重建 |

### §8.2 编目与派生 (catalog.yaml → registry.yaml)

`standardize.py` 完成后自动执行 rebuild 链:

1. `FactorRegistry.rebuild_catalog()` → 扫全部 MANIFEST.json + factor.py → 重写 `factor/standard/catalog.yaml`
2. `rebuild_pipeline_registry(catalog_path)` → 读 catalog + MANIFEST.matrix_inputs → 重写 `data/pipeline/sources/factor_standard/registry.yaml`

**catalog.yaml 是唯一注册源** — 聚合身份 + 审计状态:

```yaml
factors:
  - factor_code: "BP_MRQ"
    name: "bp_mrq"
    category: value
    standard_path: "factor/standard/value/bp_mrq/"
    origin: matrix_derived
    user: "lty"
    audit_status: pending
```

**registry.yaml 是管线投影** — 从 catalog 派生, 补充 schedule / indicators / matrix_inputs 等运维字段 (派生规则见 §6.0)。cache_dir 从 settings 派生, 不写入 registry。不手改 — rebuild 会覆盖。

---

## §9 ASK 触发点

| 触发条件 | 行为 |
|---------|------|
| factor.py 含多 Factor 类 | AskUser: 全部入库 (推荐) / 拆为 N 个独立因子目录 / 取消 |
| `incremental_ready=false` (§6.2) | AskUser: 自动改 factor.py 加环境变量 vs 用户手工修 |
| 已有同 factor_code 的 v{N} (升级场景) | AskUser: bump major (重大改动) / minor (公式微调) / patch (修 bug) |
| category / style 推断不确定 | AskUser: 列候选让用户选 |
| audit_status: below_anchor_overridden | 标注 + 提示 "锚点偏差已用户确认接受" |
| FactorDependencyGraph 报循环 / 输出冲突 | 拒绝, 让用户重设计后重跑 |

---

## §10 matrix 事实回写 (★ standard 阶段专有, 强制评估)

### §10.1 时机

`verify_standard.py` PASS 后、§11 路由询问前, 必须评估本次因子是否产生**通用 matrix 事实** (matrix 元数据级别的新约定/限制), 上升回写到 `.data/matrix/<matrix_name>.md` 而不是只留在因子 SPEC 局部.

### §10.2 为什么 standard 阶段做 (而非 spec / construct / backtest)

- **事实已稳定**: 因子已达复现极限, 经历 r1→r{N} 多轮交叉验证, 不会再翻盘
- **agent 已综合**: 主 agent 已 review `SPEC.5` 数据合约 + 所有 ALIGN_REPORT [DATA_CONSUME] 归因 + Task C 验证结果, 能区分"通用事实 (matrix 语义)" 与 "因子特定假设 (留 SPEC)"
- **避免污染**: spec/construct/backtest 阶段事实仍可能修正, 回写过早会污染 matrix 元数据 (下个因子被误导)

### §10.3 候选事实抽取来源

| 来源 | 抽取重点 |
|---|---|
| **Task C 验证结果** (subagent 派出过的) | 任何"matrix 字段语义"级别的验证 — 必上升 |
| **`SPEC.5` 数据合约**中的切片字段补充说明 | 该字段语义是否多因子都会用到? 是 → 上升 |
| **ALIGN_REPORT [DATA_CONSUME] 归因** (r1~r{N} 累计) | 数据源口径差异 — 应作"已知限制"上升 |
| **factor.py 关键代码注释** | "踩坑后写的注释" (复权 / symbol 后缀 / session 切分等) — 应作"使用约束"上升 |

### §10.4 写入位置

修改 `.data/matrix/<matrix_name>.md` (4 节强制结构) 的第 4 节"使用限制"扩为两栏:

```markdown
## 4. 使用限制

### 已知约定 (positive — 字段语义/数据组织约定)
- [来源: factor/standard/<cat>/<name>/v{N}, YYYY-MM-DD] {一行约定}

### 已知限制 (negative — 消费时不能做的事)
- [来源: factor/standard/<cat>/<name>/v{N}, YYYY-MM-DD] {一行限制}
```

**字段说明**:
- 每条事实标 `[来源: factor/standard/<cat>/<name>/v{N}, YYYY-MM-DD]` — 可追溯
- 多个因子贡献同一事实 → 追加来源不覆盖 (累加历史贡献者)
- 后续因子若**否定**老事实 → 在该行追加 `[修正 by ...: 实际为 X]` 而非删除老条目
- 具体案例由 `.data/experience/` 沉淀, SKILL 不固化

### §10.5 执行协议

主 agent 在 §10 评估时:

1. **抽取候选事实清单** (从 4 个来源 grep + 综合, 输出 markdown 待选项列表)
2. **AskUserQuestion 逐条裁决**: "本条事实是否上升为 matrix `<name>` 级? 是/否/降级到 SPEC"
   - 是 → Edit 对应 matrix .md
   - 否 → 留在 SPEC, 不动 matrix
   - 降级 → 已在 SPEC, 无需操作
3. **批量评估**: 若候选 ≥ 5 条, 走"一次性 AskUser 多选"减少打断
4. **0 候选**: 跳过, 直接进 §11

### §10.6 边界 (不做事)

- 不写"因子特定假设" (本因子私有调参 / 单测假设 / 临时占位) — 这只对本因子有意义
- 不写 `SPEC.1` (来源摘录) / `SPEC.4` (公式实现) — 这些是因子领域而非 matrix 领域
- 不重写 matrix 的现有 1-3 节 (来源/字段表/分区方式) — 那是 matrix-build skill 维护的
- 不主动修 matrix .md 的其他字段 — 仅 append 第 4 节"使用限制"两栏

---

## §11 下一步路由 (旁路由并行触发)

标准化完成 (`verify_standard.py` PASS) + §10 matrix 事实回写评估完后, 立即用 AskUserQuestion 询问:

```
标准化完成. v{N} 已落 factor/standard/<cat>/<name>/.
matrix 事实回写 (§10): N 条候选 → M 条已 append 到 matrix .md
后续两条旁路由可并行进行:

[1] 经验沉淀 — 把本次研究/标准化的成功/失败/理论经验写入 .data/experience/auto-factor-replicate/{user}/
    → /auto-factor-replicate:experience

[2] ops 算子提取 (可选) — 若标准化扫描发现可沉淀的公式/算子
    → /auto-factor-replicate:ops --action build / merge
    {如已检测到候选: "（检测到 N 个候选, 已列于报告末尾）"}
    {如无候选: "（无候选, 可跳过）"}

请选择:
A) 依次执行全部 (推荐)
B) 只做经验沉淀
C) 选择性执行 (请指定)
D) 全部跳过
```

> **禁止**: standardize.py 完成后跳过 §10 matrix 事实回写直接路由 §11 旁路由. 必须评估并打印结果 (无候选也要打印 "§10: 0 候选, 跳过").

---

## §12 禁忌

- ❌ **★ standard factor.py 引用 research 代码 (P0 铁律, 违反即废包)** — standard 必须是 standalone 的, factor.py 内禁止 `from factor.research...import` / `import factor.research` / 任何对 `factor/research/` 路径的运行时依赖. standard 删掉 research 目录后仍必须能独立 import + 运行. 违反此条的 standard 包视为无效, 必须用 `ast_extractor` 重新拆散为完整独立代码
- ❌ **手工 cp / mv / Edit 文件** 完成标准化 (必须走 standardize.py)
- ❌ **跳过 verify_standard.py** 直接发布 (契约检查不通过禁止入库)
- ❌ **新增 standard 包不走当前版本化结构** (必须 `<style>/<factor_code_lower>/v{N}/`; 不主动迁移历史包)
- ❌ **多 Factor 类项目不拆散** (必须拆为多个 `<style>/<factor_code_lower>/` 独立目录)
- ❌ **factor_code 与 matrix 名冲突** (FactorRegistry.assert_no_matrix_collision 校验)
- ❌ **同 source 内 factor_code 重复** (FactorRegistry.discover 校验)
- ❌ **standard 目录放 SPEC.md / tags.yaml / metrics.json / tests/** (元信息统一收编到 MANIFEST.json, 详细产物落 cache)
- ❌ **backtest 结果严重异常 + research_replication 路径强行标准化** (必须用户确认 audit_status: below_anchor_overridden)
- ❌ **incremental_ready=false 因子无人工授权直接入管线** (会被 cron 反复跑空)
- ❌ **跳过两条旁路由** (experience / ops 必须 AskUserQuestion 引导)

---

## §13 关联资源

> 本表是页脚汇总, 覆盖正文 wiki-link 引用的全部资源 + 上下游 skill + Python API + 派生产物. 脚本类资源附调用入口 (script-driven 强约束: 标准化必须走脚本, 详见 §7).

| 类型 | 资源 | 用途 (对应章节) | 调用入口 |
|------|------|----------------|----------|
| 脚本 (本 skill) | [[agent/skills/factor/standard/scripts/standardize.py\|standardize.py]] | 标准化主入口 — 三来源执行 (§7) | 主入口 (CLI) |
| 脚本 (本 skill) | [[agent/skills/factor/standard/scripts/verify_standard.py\|verify_standard.py]] | 8 项契约检查 (§8) | 独立 CLI + standardize 内部调 |
| 脚本 (本 skill) | [[agent/skills/factor/standard/scripts/build_catalog.py\|build_catalog.py]] | 扫 MANIFEST 重建 catalog.yaml — 唯一注册源 (§8.2) | standardize 内部 / CLI rebuild |
| 脚本 (本 skill) | [[agent/skills/factor/standard/scripts/rebuild_pipeline_registry.py\|rebuild_pipeline_registry.py]] | 从 catalog 派生 registry.yaml (§6.0) | build_catalog 后自动链式 / CLI rebuild |
| 脚本 (本 skill) | [[agent/skills/factor/standard/scripts/classify_by_barra.py\|classify_by_barra.py]] | Barra 风格分类 (§3.0) | standardize 内部 |
| 脚本 (跨 skill) | [[agent/skills/factor/backtest/scripts/register_checkpoints.py\|register_checkpoints.py]] | 模型类因子权重清单 (§2.4 / §2.2) | CLI (回迁前) |
| skill (上游) | [[agent/skills/factor/backtest/SKILL.md\|backtest]] | research_replication 路径 Phase A 产物 (§2.2) | — |
| skill (上游) | [[agent/skills/factor/align/SKILL.md\|align]] | research_replication 路径 align(full) 通过 (§2.2) | — |
| skill (上游) | [[agent/skills/data/matrix-build/SKILL.md\|matrix-build]] | matrix_derived 路径 matrix 就绪 (§2.3 / §2.4) | — |
| skill (下游) | [[agent/skills/factor/experience/SKILL.md\|experience]] | 旁路由经验沉淀 (§11) | — |
| skill (下游) | [[agent/skills/factor/ops/SKILL.md\|ops]] | 旁路由算子提取 (§11) | — |
| Python API | `quant_core.factor.BaseFactor` / `Dependency` / `Mask` / `PostProcess` | standard factor.py 唯一允许的导入面 (§2.1 / §12) | — |
| Python API | `quant_core.factor.FactorRegistry.rebuild_catalog()` | catalog.yaml 唯一注册源重建 (§6.0 / §8.2) | — |
| Python API | `quant_core.factor.dependency_graph.FactorDependencyGraph` | 自环/循环/输出冲突校验 (§2.1) | — |
| Python API | `quant_core.factor.ast_extractor` | 多因子 AST 拆散为单类 (§3.3 / §12) | — |
| Python API | `FactorStandardPipeline.init_factor` / `update_factor` | cache 第三层落库 + 增量维护 (§6.1 / §6.3) | — |
| 派生产物 | `factor/standard/<style>/<factor_code_lower>/v{N}/factor.py + MANIFEST.json` | 标准包 (§3.1) | — |
| 派生产物 | `factor/standard/catalog.yaml` | 唯一注册源 (§6 / §8.2) | — |
| 派生产物 | `data/pipeline/sources/factor_standard/registry.yaml` | 管线投影 (§6.0 / §8.2) | — |
| 派生产物 | `.data/cache/factor/<style>/<factor_name>/` (score / ic / groups / meta.md / _registry.json / barra_exposure.json) | cache 第三层 (§6.2) | — |
| 派生产物 | `factor/research/catalog.yaml` | research ↔ standard 反查 (§3.1) | — |
| 派生产物 (matrix 回写) | `.data/matrix/<matrix_name>.md` 第 4 节 "使用限制" 两栏 | matrix 事实回写 (§10) | — |

> 所有本 skill 脚本路径前缀: `agent/skills/factor/standard/scripts/`. 旧 `scripts/register_pipeline.py` 已被 `rebuild_pipeline_registry.py` 替代 — 不再单独注册, 改为从 catalog 整体派生.
