---
name: standard
description: 因子标准化入库工具 — 把研究产物按 factor/standard/<style>/<factor_name>/v{N}/ 当前标准包结构入库 (factor.py + MANIFEST.json), catalog.yaml 聚合索引 → registry.yaml 派生管线配置 → cache 第三层自动维护. 三来源 (research_replication / matrix_derived / self_built). 触发词：/auto-factor:standard、标准化、入库、定版
argument-hint: [factor_name] [--origin research_replication|matrix_derived|self_built] [--bump major|minor|patch]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
# ── 流程编排 (详见 /auto-factor:factor) ──
phase: 4
depends-on: ["align(full) 通过 (research_replication) | matrix 字段就绪 (matrix_derived)"]
produces:
  - "factor/standard/<style>/<factor_name>/v{N}/ (factor.py + MANIFEST.json)"
  - "factor/standard/catalog.yaml (唯一注册源, rebuild_catalog 派生)"
  - "data/pipeline/sources/factor_standard/registry.yaml (管线配置, 从 catalog 派生)"
  - "{paths.cache.factor}/<style>/<factor_name>/ (score / ic / groups / meta.md, 管线自动维护)"
next: /auto-factor:experience | /auto-factor:ops  # 旁路由 (并行触发)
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

# /auto-factor:standard — 因子标准化入库 (Phase 4)

> **核心定位**: 把已通过验证的因子冻结为不可变 standard 版本 + 接入数据维护管线 + 进入 cache 第三层 + 注册定时跑批. **不是简单归档**, 是把因子真正"上架"为持续生产数据的资产.
>
> **强约束**: 标准化作业**必须**通过 `scripts/standardize.py` 执行 (文字描述无强约束力). agent 看本 SKILL.md 是为了理解流程意图, 实际操作走脚本.

---

## §1 用途与适用

### 1.1 标准化的四个目的

| # | 目的 | 落地形态 |
|---|------|---------|
| 1 | **冻结代码 + 元信息** | `factor/standard/<cat>/<name>/v{N}/` 不可变包 (`factor.py + MANIFEST.json`) |
| 2 | **维护聚合索引** | `factor/standard/catalog.yaml` 从 MANIFEST 扫描派生 |
| 3 | **接入数据维护管线** | `data/pipeline/sources/factor_standard/registry.yaml` 从 catalog 派生 |
| 4 | **进入 cache 第三层 + 定时跑批** | `{paths.cache.factor}/{style}/{factor_name}/` 落库 + cron 注册 (gateway 待补) |

### 1.2 双路径适用性

| 路径 | 适用场景 | 上游 |
|------|---------|------|
| **research_replication** | 研报复现因子, 走完整 4 步流水线 | spec → construct → backtest (无 SUSPECT) → align (全 PASS) |
| **matrix_derived** | 基于 matrix 字段直接公式衍生, 无研报对齐需求 | matrix 字段就绪 (经 `auto-data:matrix-build`) |
| **self_built** | 自研因子, 无外部研报锚点 | spec → construct → backtest (无 SUSPECT) |

---

## §2 前置条件

### 2.1 通用前置 (双路径都需)

- ✅ `FactorRegistry().discover()` 能动态发现该因子 (research_replication/self_built) 或用户提供因子简短意图 (matrix_derived)
- ✅ `factor.py` 实现了 `quant_core.factor.BaseFactor` 子类 + `dependencies` 元组 + `calc(self, data)` 方法 (legacy 导入兼容旧包)
- ✅ matrix 数据就绪 — 主 agent 调 `MatrixCatalog.get_by_field()` 验通过 (大批量需求可委派 auto-data-ops 做 read-only 盘点), 所有 `dependencies` 字段都能从 `MatrixAdapter` 加载
- ✅ `quant_core.factor.dependency_graph.FactorDependencyGraph` 校验通过 (无自环 / 循环 / 输出冲突)

### 2.2 research_replication 额外前置

- ✅ `rounds/r{N}/BACKTEST_REPORT.md` 存在 + `_metadata.json.phases.backtest_factors = "done"`
- ✅ `rounds/r{N}/BACKTEST_REPORT.md` 业务嗅探节无 SUSPECT (或用户授权覆盖, 标注 `audit_status: suspect_overridden`)
- ✅ `rounds/r{N}/ALIGN_REPORT.md` 存在 (有研报来源时) + `phases.align_full = "done"` (差距 < 5%)

### 2.3 matrix_derived 额外前置

- ✅ 用户提供因子公式描述 (一句话) + matrix 字段清单
- ✅ 主 agent 确认 matrix 字段全部就绪 (大批量需求可委派 auto-data-ops 做 read-only 盘点)
- ✅ 公式不含研报锚点 / 无外部对齐需求 (有则改走 research_replication)

### 2.4 前置不通过的处理

| 失败 | 路由 |
|------|------|
| matrix 字段缺失 | `/auto-data:matrix-build` 先转换 |
| backtest 未跑 (research_replication) | 拒绝标准化, 路由 `/auto-factor:backtest` |
| backtest_suspect 触发 (research_replication) | AskUserQuestion: 修代码 / 排查 quant_core 上游 / 显式覆盖 (标注 audit_status: suspect_overridden) |
| align 差距 > 5% (research_replication) | 拒绝, 路由 `/auto-factor:align(full)` 复审 |

**★ 字段缺失判断硬约束**: 通用规则见 `CLAUDE.md` "数据使用流程 → ★ raw 字段判断硬约束". 在判定 "matrix 无法构建" 前**必须**先扫 `.data/raw/<source>/FIELD_INDEX.md`, 单表无 ≠ 全库无 (主表 mean + 衍生表 std/dev 分立设计).

---

## §3 标准包结构 (factor/standard/&lt;style&gt;/&lt;factor_code_lower&gt;/v{N}/)

standard 因子保留当前版本化结构: `factor/standard/<style>/<factor_code_lower>/v{N}/`, **每个 factor_code 一个独立目录**, `latest` 指向当前活跃版本. 多因子项目入库时拆散为多个独立目录, 每个版本目录单类 factor.py.

**路径命名约定**:
- `<style>`: Barra 风格 (见 §3.0), 全小写
- `<factor_code_lower>`: factor_code 全小写 (避免 macOS APFS case-insensitive 冲突); factor_code 类属性仍是大写 (`ANALYST_FORECAST_BIAS`), 仅文件系统路径用小写 (`analyst_forecast_bias`)

### §3.0 ★ Barra 风格分类机制

standardize.py 自动调 `classify_by_barra.py` 计算因子在 10 个 Barra 风格上的暴露 (月度截面 rank IC), 综合 (a) 最强暴露 (b) 经济学语义关键词 (c) 用户确认, 给出分类决定:

| 步骤 | 操作 |
|---|---|
| 1 | 跑 FactorRunner 落 cache (`.data/cache/factor/<style>/<factor_code_lower>/score.parquet`) |
| 2 | 对 `_tags_schema.yaml` 中每个 Barra 风格的 reference 计算 IC |
| 3 | 主分类判定 (`primary_style_min_ic=0.15` 单一暴露; `multi_style_threshold=0.10` 多风格混合) |
| 4 | 单一显著 → 自动归类 (e.g. analyst_forecast_bias IC sentiment=0.51 → sentiment) |
| 5 | 多风格混合 / 无显著 → AskUser 结合经济学语义判断 |
| 6 | **禁止默认 other** — only 当所有 \|IC\| < 0.05 且语义不属任一风格时 |

工具: `agent/skills/factor/standard/scripts/classify_by_barra.py`

### §3.1 目录结构 (★ 极简)

```
factor/standard/<style>/<factor_code_lower>/
├── v1/
│   ├── factor.py        # 单类 BaseFactor 子类
│   └── MANIFEST.json    # 当前 MANIFEST 结构 (origin / style / source_path / upstream_factor_codes / matrix_inputs / audit_status)
└── latest -> v1

# 配套 (由 factor_standard pipeline 落, 见 §6):
{paths.cache.factor}/<style>/<factor_code_lower>/      # cache 第三层 (根路径来自 config/settings.yaml)
data/pipeline/sources/factor_standard/registry.yaml  # 管线投影 (不保存 cache_dir)
factor/standard/catalog.yaml                    # 派生索引 (build_catalog.py 重建)
```

**精简原则**:
- factor.py = 定义 (公式 + Dependency + calc)
- MANIFEST.json = 当前元信息事实源 (不内嵌 metrics 摘要)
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
  "audit_status": "passed | suspect_overridden",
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

### 4.1 research_replication 路径 (主线)

**触发**: align(full) 通过 + 用户确认进入标准化.

**步骤** (全部由 `standardize.py --origin research_replication` 执行):

```
Step 1: 读 research/{user}/{name}/ + rounds/r{N}/ 主轮次产物
Step 2: 检 factor.py 内 Factor 类数量 (单因子 = 1 个; 多因子 = N 个) — N 个则验证每个 factor_code 全局唯一
Step 3: 分配 v{N+1} (扫 factor/standard/<cat>/<name>/ 取 max + 1)
Step 4: 复制代码:
        - exploration/factor.py → v{N+1}/factor.py
Step 5: 写 MANIFEST.json (当前结构; 不写 metrics.json / tags.yaml / tests)
Step 6: 重建 factor/standard/catalog.yaml
Step 7: 从 catalog 派生 data/pipeline/sources/factor_standard/registry.yaml
Step 8: 调 factor_standard pipeline 落 cache 第三层:
        - score.parquet
        - ic.parquet / groups.parquet
        - meta.md / _registry.json
Step 9: 校验 — verify_standard.py 跑契约检查 (详见 §8)
Step 10: 更新 latest -> v{N+1} symlink
Step 11: 输出标准化报告 + 路由旁路由 (experience / ops)
```

### 4.2 matrix_derived 路径 (简化分支)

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

### 4.3 双路径对比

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

### 6.0 ★ 派生链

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

cache 目录不是 registry 字段, 由 `config/settings.yaml` 的 `paths.cache.factor` + `{style}/{factor_name}` 派生。

**★ 触发时机** (rebuild 链何时跑):

| 触发场景 | 入口 | 动作 |
|---|---|---|
| standardize.py 入库最后一步 | 自动串联 | rebuild_catalog → rebuild_pipeline_registry → init_factor |
| CLI 手动重建 | `python -m data.pipeline.sources.factor_standard.cli rebuild` | rebuild_catalog → rebuild_pipeline_registry |
| FactorRegistry 修复 / 因子删除后 | `FactorRegistry().discover().rebuild_catalog()` + `rebuild_pipeline_registry()` | 同上 |

两个派生文件均可随时重建, 丢了不怕 — 事实源是 factor.py + MANIFEST.json.

### 6.1 关键接口 (供 agent 参考, 实际由 standardize.py 自动调)

| 操作 | 入口 | 何时调 |
|---|---|---|
| 重建 catalog.yaml | `FactorRegistry.rebuild_catalog()` | standardize 内部 / CLI rebuild |
| 派生 registry.yaml | `rebuild_pipeline_registry()` | catalog rebuild 后自动链式 |
| 初始化 cache (跑 FactorRunner) | `FactorStandardPipeline.init_factor` | standardize 内部 |
| 增量更新 cache | `cli.py update {factor_code}` | 用户手动 (M3+ 自动) |
| 查看 cache 状态 / 孤儿检测 | `cli.py status` | 用户手动 |

### 6.2 cache 第三层路径 (按 Barra 风格分层)

```
.data/cache/factor/{style}/{factor_name}/
├── score.parquet         # date × symbol 因子值 (单 Factor) 或子目录 (多 Factor)
├── ic.parquet            # IC 时序 (默认 h=21d)
├── groups.parquet        # 分组净值 (默认 n_groups=10)
├── meta.md               # lineage (factor_code / dependencies / shape / coverage)
├── _registry.json        # cache 边界 + lineage 汇总
└── barra_exposure.json   # Barra 风格暴露矩阵 (classify_by_barra.py 落)
```

★ **目录命名按 Barra 风格分层** (`{style}/{factor_name}`), 而非旧的 `{user}_factor_{name}`. 这与 `factor/standard/{style}/{factor_name}/v{N}/` 路径对齐.

### 6.x incremental_ready 判定

`standardize.py` 强制检查 `factor.py` 是否支持增量:

| 条件 | 判定方式 | incremental_ready |
|------|---------|------------------|
| BaseFactor 子类 | FactorRunner.run(start, end) 接管时间范围 | ✅ true |
| 老 main() 范式含 `AQH_FACTOR_START_YEAR / AQH_FACTOR_END_YEAR / AQH_FACTOR_EVAL_START / AQH_FACTOR_EVAL_END` 环境变量读取 | grep 环境变量 | ✅ true |
| 既非 BaseFactor 子类又无环境变量 | grep 不到 | ❌ false (拒绝标准化) |

不通过 → AskUserQuestion: 自动改 `factor.py` 加环境变量 vs 用户手工修.

> **注意**: 老 main() 范式仅兼容已入库的存量因子。新因子 (construct 后入库) 严禁 main() 范式 (参见 construct §3.2 "废弃 main() 范式")。

### 6.3 cache 第三层

> **三层 cache 体系**:
> - **第一层** — 临时计算缓存 (research/exploration 内部, 不入库)
> - **第二层** — backtest round 级中间产物 (`rounds/r{N}/intermediates/`, 单轮一致性, 多因子各类的中间值各自归档)
> - **第三层** — 标准因子持续生产数据 (`.data/cache/factor/{style}/{factor_name}/`, 全局共享, 增量维护)

标准化后落 `.data/cache/factor/{style}/{factor_name}/`:

```
.data/cache/factor/value/bp_mrq/
├── score.parquet                # date × symbol 因子值 (最新 + 历史)
├── ic.parquet                   # IC 时序
├── groups.parquet               # 分组净值
├── meta.md                      # lineage (CacheWriter ↔ 结果对象 联动落)
└── _registry.json               # 标准化元数据 (factor_code / version / origin / 增量边界)
```

### 6.4 定时跑批 (gateway 待补)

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

### 6.5 跨 skill 协同变更

| skill | 变更 | 说明 |
|-------|------|------|
| **construct** | factor.py 模板含 `START_YEAR / END_YEAR / EVAL_START / EVAL_END` 环境变量 | 已有 (construct §3.2) |
| **standard** | build_catalog + rebuild_pipeline_registry + incremental_ready 校验 | 本文档 |
| **gateway** (M3+) | cron 触发 + 因子增量 + cache 累加 | 待补 |

---

## §7 standardize.py 强约束流程 (script-driven)

> **强约束铁律**: 标准化作业**不允许 agent 手工 cp/mv/Edit** 文件. 必须走 `standardize.py` 入口 — 文字描述无强约束力, 脚本才是唯一执行通道.

### 7.1 入口脚本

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

### 7.2 standardize.py 内部步骤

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

### 7.3 失败处理

任一步失败 → `standardize.py` 自动 rollback (删已写文件) + 输出失败原因 + 退出码 1.

不允许部分成功状态. 标准化是**原子事务**.

---

## §7.5 matrix 事实回写 (★ standard 阶段专属步骤)

### 7.5.1 为什么在 standard 时机做

因子复现过程 (r1 → r{N}) 会通过 SPEC §5 数据合约 / ALIGN_REPORT [DATA] 归因 / Task C subagent 验证, **沉淀出可上升为 matrix 级的"通用事实"**:

- 数据约定 (positive): bar 时间戳约定 / 字段单位 / 切片维度语义 (e.g. `con_year=base_year` 含义) / 复权口径
- 数据限制 (negative): 不能跨午休 rolling / NaN 不参与 / 衍生字段精度损失 / 历史回填限制 / sparse_ffill 边界

这些事实**在 r1 / r2 早期可能翻盘**, 但因子达 standard 时已被多轮 align 交叉验证, 适合此时上升为 matrix 元数据 (供后续因子复用)。

### 7.5.2 执行步骤

standardize.py 完稿、verify_standard.py PASS 后, 主 agent 显式做一次 **事实抽取 review** (脚本不自动做, 避免主观抽取错误):

1. **来源材料** (主 agent 通读):
   - `factor/research/{user}/{name}/SPEC.md` §5 数据合约 + §3.X 公式描述中的隐式语义
   - 所有轮次的 `rounds/r*/ALIGN_REPORT.md` §3.2 数据合约复审 + [DATA] 归因
   - 任何 Task C subagent 验证笔记 (如有)

2. **抽取**: 主 agent 把"事实"分两类:

   | 类型 | 抽取标准 | 沉淀目的 |
   |------|---------|---------|
   | **通用事实 (matrix-level)** | 不依赖本因子, 对该 matrix 任何消费者都成立 | 写入 matrix `.md` |
   | **因子特定假设 (factor-level)** | 仅在本因子 SPEC 语境下成立 (e.g. 容忍 ±X% / 仅做 m=60 窗口测试) | 留 SPEC, 不上升 |

3. **AskUser 确认**: 每条候选通用事实, 用 AskUserQuestion 询问是否上升为 matrix 级 (避免主观误判)。模板:

   > "[matrix={matrix_name}] 候选事实: {one_line_fact}; 来源: {SPEC §X / ALIGN_REPORT r{N} §Y / Task C}。建议 (a) 上升为 matrix `.md` 的「已知约定/已知限制」章节 / (b) 留在 SPEC / (c) 跳过 (不重要)"

4. **写入**: 用户选 (a) 后, Edit matrix `.md` (`.data/matrix/{matrix_name}.md`):
   - 章节: `## 已知约定` (positive 语义) + `## 已知限制` (negative 提醒)
   - 来源标注格式: `[来源: factor/standard/{cat}/{name}/v{N}, {date}]`
   - 多因子贡献时**追加而非覆盖** (同一事实多次贡献 → 合并 + 标注多源)

### 7.5.3 范围约束

- ★ **只回写有"复用价值"的事实**: 即"下一个消费该 matrix 的因子会受益"
- 不回写: 因子私有调参 / 单测假设 / 临时占位
- 不回写: SPEC §0 (来源摘录) / SPEC §3 (公式实现) — 这些是因子领域而非 matrix 领域

### 7.5.4 历史教训 (作为本步骤的反面验证)

- UMR2.0 r3 阶段 Task C 验证了 `manual_cn_eq_stock_quote_1m_*` 的 bar 时间戳=开始时刻 + 上下午分段聚合, 这两条是**通用 matrix 事实**, 应在 standard 阶段写入该 matrix `.md` 供后续 1min 因子复用 — 否则下一个因子开发者会从零重新验证

---

## §8 验证与编目 (verify_standard.py 契约检查)

```bash
.venv/bin/python3 agent/skills/factor/standard/scripts/verify_standard.py {standard_path}
```

| # | 检查项 | PASS 标准 | FAIL 处理 |
|---|--------|----------|---------|
| 1 | 2 必需文件齐 | factor.py + MANIFEST.json | 拒绝标准化, 让 standardize.py 重跑 |
| 2 | factor.py P11 合规 | import 通过 `quant_core.factor` / legacy 兼容入口 | grep 外部业务仓库字眼, 命中 raise |
| 3 | MANIFEST 结构完整 | 必含 factor_code / origin / category / matrix_inputs / audit_status | jsonschema 校验 |
| 4 | MANIFEST sha256 (可选) | 当前 MANIFEST 无 files 时跳过; 若声明 files 则校验 sha256 | 修正 MANIFEST |
| 5 | incremental_ready | BaseFactor 范式或老环境变量范式 | 修 factor.py |
| 6 | FactorDependencyGraph | 无自环 / 循环 / 输出冲突 | 修依赖声明 |
| 7 | cache 第三层 | `{paths.cache.factor}/{style}/{factor_name}/` 存在并含必备产物 | 跑 factor_standard pipeline |
| 8 | catalog.yaml 编目 | catalog.yaml 含本因子 entry | rebuild 链重建 |

### 8.2 编目与派生 (catalog.yaml → registry.yaml)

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
| audit_status: suspect_overridden | 标注 + 提示 "业务嗅探 SUSPECT 已显式覆盖, 慎用" |
| FactorDependencyGraph 报循环 / 输出冲突 | 拒绝, 让用户重设计后重跑 |

---

## §9.5 matrix 事实回写 (★ standard 阶段专有, 强制评估)

### 9.5.1 时机

`verify_standard.py` PASS 后、§10 路由询问前, 必须评估本次因子是否产生**通用 matrix 事实** (matrix 元数据级别的新约定/限制), 上升回写到 `.data/matrix/<matrix_name>.md` 而不是只留在因子 SPEC 局部.

### 9.5.2 为什么 standard 阶段做 (而非 spec / construct / backtest)

- **事实已稳定**: 因子已达复现极限, 经历 r1→r{N} 多轮交叉验证, 不会再翻盘
- **agent 已综合**: 主 agent 已 review SPEC §5 数据合约 + 所有 ALIGN_REPORT [DATA] 归因 + Task C 验证结果, 能区分"通用事实 (matrix 语义)" 与 "因子特定假设 (留 SPEC)"
- **避免污染**: spec/construct/backtest 阶段事实仍可能修正, 回写过早会污染 matrix 元数据 (下个因子被误导)

### 9.5.3 候选事实抽取来源

| 来源 | 抽取重点 |
|---|---|
| **Task C 验证结果** (subagent 派出过的) | 任何"matrix 字段语义" 级别的验证 (e.g. 1min bar=开始时刻 / 上下午分段 / NaN 处理约定) — 必上升 |
| **SPEC §5 数据合约** 中的"切片字段"补充说明 (e.g. `con_year=base_year`) | 该字段语义是否多因子都会用到? 是 → 上升 |
| **ALIGN_REPORT [DATA] 归因** (r1~r{N} 累计) | 数据源口径差异 (e.g. gild 大单阈值 30-100w vs wind 20-100w / ricequant symbol 后缀) — 应作"已知限制"上升 |
| **factor.py 关键代码注释** | `# adj_factor 必复权 / # symbol strip suffix / # session split` 这种"踩坑后写的注释" — 应作"使用约束"上升 |

### 9.5.4 写入位置

修改 `.data/matrix/<matrix_name>.md` (4 节强制结构) 的第 4 节"使用限制"扩为两栏:

```markdown
## 4. 使用限制

### 已知约定 (positive — 字段语义/数据组织约定)
- [来源: factor/standard/other/umr_composite/v1, 2026-05-17] 1min bar 时间戳 = bar 开始时刻 (9:30 bar 覆盖 [9:30, 9:31))
- [来源: ...] 9:30 bar 已合并集合竞价成交量, 总 bar 数 241/日 (9:30-11:30 共 121 + 13:01-15:00 共 120)
- ...

### 已知限制 (negative — 消费时不能做的事)
- [来源: factor/standard/other/umr_composite/v1, 2026-05-17] 聚合 5min/10min 时不能直接 rolling 全天, 必须上下午分段 (午休 11:30-13:01 中断); 下午起算 13:01 (非 13:00)
- [来源: ...] 该 matrix 按年分块, 跨年读取需手动拼接 (FactorRunner Dependency intraday_1min=True 自动处理 glob)
- ...
```

**字段说明**:
- 每条事实标 `[来源: factor/standard/<cat>/<name>/v{N}, YYYY-MM-DD]` — 可追溯
- 多个因子贡献同一事实 → 追加来源不覆盖 (累加历史贡献者)
- 后续因子若**否定**老事实 → 在该行追加 `[修正 by ...: 实际为 X]` 而非删除老条目

### 9.5.5 执行协议

主 agent 在 §9.5 评估时:

1. **抽取候选事实清单** (从 4 个来源 grep + 综合, 输出 markdown 待选项列表)
2. **AskUserQuestion 逐条裁决**: "本条事实是否上升为 matrix `<name>` 级? 是/否/降级到 SPEC"
   - 是 → Edit 对应 matrix .md
   - 否 → 留在 SPEC, 不动 matrix
   - 降级 → 已在 SPEC, 无需操作
3. **批量评估**: 若候选 ≥ 5 条, 走"一次性 AskUser 多选"减少打断
4. **0 候选**: 跳过, 直接进 §10

### 9.5.6 边界 (不做事)

- 不写"因子特定假设" (e.g. UMR_COMPOSITE 自己用 d=10 / m=60) — 这只对本因子有意义
- 不重写 matrix 的现有 1-3 节 (来源/字段表/分区方式) — 那是 matrix-build skill 维护的
- 不主动修 matrix .md 的其他字段 — 仅 append 第 4 节"使用限制"两栏

---

## §10 下一步路由 (旁路由并行触发)

标准化完成 (`verify_standard.py` PASS) + §9.5 matrix 事实回写评估完后, 立即用 AskUserQuestion 询问:

```
标准化完成. v{N} 已落 factor/standard/<cat>/<name>/.
matrix 事实回写 (§9.5): N 条候选 → M 条已 append 到 matrix .md
后续两条旁路由可并行进行:

[1] 经验沉淀 — 把本次研究/标准化的成功/失败/理论经验写入 .data/experience/factor/{user}/
    → /auto-factor:experience

[2] ops 算子提取 (可选) — 若标准化扫描发现可沉淀的公式/算子
    → /auto-factor:ops --action build / merge
    {如已检测到候选: "（检测到 N 个候选, 已列于报告末尾）"}
    {如无候选: "（无候选, 可跳过）"}

请选择:
A) 依次执行全部 (推荐)
B) 只做经验沉淀
C) 选择性执行 (请指定)
D) 全部跳过
```

> **禁止**: standardize.py 完成后跳过 §9.5 matrix 事实回写直接路由 §10 旁路由. 必须评估并打印结果 (无候选也要打印 "§9.5: 0 候选, 跳过").

---

## §11 配套脚本 (强约束入口)

| 脚本 | 入口 | 职责 |
|------|------|------|
| `scripts/standardize.py` | 主入口 | §7.1 三来源执行 |
| `scripts/verify_standard.py` | 独立 + standardize 调 | §8 检查 |
| `scripts/build_catalog.py` | standardize 内部 / CLI rebuild | §8.2 重建 catalog.yaml (唯一注册源) |
| `scripts/rebuild_pipeline_registry.py` | build_catalog 后自动链式 / CLI rebuild | §6.0 从 catalog 派生 registry.yaml |
| `scripts/classify_by_barra.py` | standardize 内部 | §3.0 Barra 风格分类 |

所有脚本路径前缀: `agent/skills/factor/standard/scripts/`.

> 旧 `scripts/register_pipeline.py` 已被 `rebuild_pipeline_registry.py` 替代 — 不再单独注册, 改为从 catalog 整体派生。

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
- ❌ **backtest_suspect 触发 + research_replication 路径强行标准化** (必须用户授权 audit_status: suspect_overridden)
- ❌ **incremental_ready=false 因子无人工授权直接入管线** (会被 cron 反复跑空)
- ❌ **跳过两条旁路由** (experience / ops 必须 AskUserQuestion 引导)
