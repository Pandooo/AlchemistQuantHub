---
name: standard
description: 因子标准化入库工具 — 把研究产物按 factor/standard/<style>/<factor_name>/ 标准包结构入库 (2 层, factor.py + MANIFEST.json), catalog.yaml 唯一注册源 → registry.yaml 派生管线配置 → cache 第三层自动维护. 三来源 (research_replication / matrix_derived / manual). 触发词：/auto-factor:standard、标准化、入库、定版
argument-hint: [factor_name] [--origin research_replication|matrix_derived] [--bump major|minor|patch]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
# ── 流程编排 (详见 /auto-factor:factor) ──
phase: 5
depends-on: ["align(full) 通过 (research_replication) | matrix 字段就绪 (matrix_derived)"]
produces:
  - "factor/standard/<style>/<factor_name>/ (factor.py + MANIFEST.json)"
  - "factor/standard/catalog.yaml (唯一注册源, rebuild_catalog 派生)"
  - "data/pipeline/sources/factor_standard/registry.yaml (管线配置, 从 catalog 派生)"
  - ".data/cache/factor/<style>/<factor_name>/ (score / ic / groups / meta.md, 管线自动维护)"
next: /auto-factor:experience | /auto-factor:ops  # 旁路由 (并行触发)
skip-allowed: false
data_env:
  matrix_inputs: []                 # 由 factor.py.dependencies 解析得来
  cache_inputs: []                  # 复合因子可声明上游 cache
  cache_outputs:
    - "{user}_factor_{factor_name}/score.parquet"
    - "{user}_factor_{factor_name}/ic.parquet"
    - "{user}_factor_{factor_name}/groups.parquet"
    - "{user}_factor_{factor_name}/meta.md"
  prevent_self_loop: true
  origin: any                       # 三来源 (research_replication | matrix_derived | manual)
---

# /auto-factor:standard — 因子标准化入库 (Phase 5)

> **核心定位**: 把已通过验证的因子冻结为不可变 standard 版本 + 接入数据维护管线 + 进入 cache 第三层 + 注册定时跑批. **不是简单归档**, 是把因子真正"上架"为持续生产数据的资产.
>
> **强约束**: 标准化作业**必须**通过 `scripts/standardize.py` 执行 (文字描述无强约束力). agent 看本 SKILL.md 是为了理解流程意图, 实际操作走脚本.

---

## §1 用途与适用

### 1.1 标准化的四个目的

| # | 目的 | 落地形态 |
|---|------|---------|
| 1 | **冻结代码 + 规约** | `factor/standard/<cat>/<name>/v{N}/` 不可变包 (含 sha256 MANIFEST) |
| 2 | **沉淀核心指标** | `metrics.json` (IC / IR / 分组 / 容量 / 换手等) |
| 3 | **接入数据维护管线** | `data/pipeline/sources/factor_standard/registry.yaml` 注册因子, 后续增量管线维护 |
| 4 | **进入 cache 第三层 + 定时跑批** | `.data/cache/factor/{style}/{factor_name}/` 落库 + cron 注册 (gateway 待补) |

### 1.2 双路径适用性

| 路径 | 适用场景 | 上游 |
|------|---------|------|
| **research_replication** | 研报复现因子 / 自研因子, 走完整 4 步流水线 | spec → construct → backtest (无 SUSPECT) → align (全 PASS) |
| **matrix_derived** | 基于 matrix 字段直接公式衍生, 无研报对齐需求 | matrix 字段就绪 (经 `auto-data:matrix-build`) |

---

## §2 前置条件

### 2.1 通用前置 (双路径都需)

- ✅ `factor/research/_path_index.yaml` 中存在该因子 (research_replication) 或用户提供因子简短意图 (matrix_derived)
- ✅ `factor.py` 实现了 `quant_core.factor.legacy.BaseFactor` 子类 + `dependencies` 元组 + `calc(self, data)` 方法
- ✅ matrix 数据就绪 — 主 agent 调 `MatrixCatalog.get_by_field()` 验通过 (大批量需求可委派 auto-data-ops 做 read-only 盘点), 所有 `dependencies` 字段都能从 `MatrixAdapter` 加载
- ✅ `quant_core.factor.dependency_graph.FactorDependencyGraph` 校验通过 (无自环 / 循环 / 输出冲突)

### 2.2 research_replication 额外前置

- ✅ `rounds/r{N}/BACKTEST_REPORT.md` 存在 + `_metadata.json.phases.backtest = "passed"`
- ✅ `rounds/r{N}/BACKTEST_REPORT.md` 业务嗅探节无 SUSPECT (或用户授权覆盖, 标注 `audit_status: suspect_overridden`)
- ✅ `rounds/r{N}/ALIGN_REPORT.md` 存在 (有研报来源时) + `phases.align = "passed"` (差距 < 5%)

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

## §3 标准包结构 (factor/standard/&lt;style&gt;/&lt;factor_code_lower&gt;/)

standard 因子路径**两层深度**: `factor/standard/<style>/<factor_code_lower>/`, **每个 factor_code 一个独立目录**. 多因子项目入库时**拆散**为多个独立目录, 每个目录单类 factor.py.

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

工具: `agent/plugins/auto-factor/skills/standard/scripts/classify_by_barra.py`

### §3.1 目录结构 (★ 极简)

```
factor/standard/<style>/<factor_code_lower>/
├── factor.py            # 单类 BaseFactor 子类 (拆散后每个目录仅含该 factor_code 一个 Factor)
└── MANIFEST.json        # 元信息 (origin / style / source_research_path / upstream_factor_codes / matrix_inputs / metrics 摘要 / files+sha256 / audit_status)

# 配套 (由 factor_standard pipeline 落, 见 §6):
.data/cache/factor/<style>/<factor_code_lower>/        # cache 两层规范 (与 standard 路径对齐, 含 score/ic/groups/coverage/quick_check/meta)
data/pipeline/sources/factor_standard/registry.yaml  # 注册 entry (style + cache_dir 字段)
factor/standard/catalog.yaml                    # 派生索引 (build_catalog.py 重建)
```

**精简原则**:
- factor.py = 定义 (公式 + Dependency + calc)
- MANIFEST.json = 元信息 (含完整 metrics 摘要 + tags 信息)
- 所有产物分指标 (score / ic / groups / coverage 等) 落 `.data/cache/factor/<style>/<factor_code_lower>/`
- 不放 SPEC.md (research 侧唯一来源, 通过 `factor/research/catalog.yaml` 反查)
- 不放 tags.yaml / metrics.json (信息收编到 MANIFEST.json)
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
| `MANIFEST.json` | 完整元信息 + metrics 摘要 + sha256 + audit_status | `standardize.py` 自动 |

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
  "source_research_path": "factor/research/<user>/<name>/",
  "upstream_factor_codes": ["<UPSTREAM_FC>"],
  "matrix_inputs": ["<matrix_name>"],
  "metrics_summary": {
    "ic_mean": {...}, "icir": {...}, "ls_annual": ..., "ls_sharpe": ...,
    "max_dd": ..., "coverage": ...
  },
  "files": [{"path": "factor.py", "sha256": "..."}],
  "audit_status": "passed | suspect_overridden",
  "created_at": "<ISO datetime>"
}
```

### §3.3 多因子拆散入库

研究项目 `factor/research/<user>/<name>/exploration/factor.py` 含 N 个 Factor 类时, standard 入库**强制拆散**: 每个 Factor 类一个独立 `<style>/<factor_code_lower>/` 目录.

**拆散流程**:
1. 对每个 Factor 类 (按 factor_code):
   - 创建 `factor/standard/<style>/<factor_code_lower>/` 目录
   - **factor.py**: AST 提取该 Factor 类 + 共享 imports / module-level helpers, 主类重命名为 `Factor`
   - **MANIFEST.json**: 含 origin / source_research_path / upstream_factor_codes / matrix_inputs / version
   - **tags.yaml** / **metrics.json**: 由 standardize.py 生成
   - **cache**: `.data/cache/factor/<style>/<factor_code_lower>/` 含 score / ic / groups / coverage / quick_check / meta
2. 更新 `factor/research/catalog.yaml` 记录 standard_factors 列表
3. `FactorRegistry.rebuild_catalog()` 更新 standard catalog
4. 入库 gate (§8 verify_standard.py): 全局命名唯一 + factor_code↔matrix 无冲突 + 路径深度 2 层

**所有 origin 一视同仁** — research_replication / matrix_derived / self_built 走同一拆散流程, 用 `MANIFEST.origin` 区分.

工具: `.platform/scripts/migrate_standard_to_v2.py` (v1 → v2 路径迁移 + 拆散).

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
        - SPEC.md → v{N+1}/SPEC.md
        - factor.py 内多个 Factor 类整体保留 (零拆分, AQH 新合约: 多因子=同文件多类)
Step 5: 抽 metrics:
        - 复用 rounds/r{N}/factor_quick_check.json 的 8 字段
        - 写入 v{N+1}/metrics.json
Step 6: 生成 tags.yaml:
        - origin: research_replication
        - category / style / horizon / capacity / freshness 由 metrics 推断 + 用户确认
Step 7: 算 sha256 + 写 MANIFEST.json
Step 8: 生成 tests/test_contract.py (verify_standard.py 模板)
Step 9: 落 .data/cache/factor/{style}/{factor_name}/:
        - score.parquet (从 backtest 复用)
        - ic.parquet / groups.parquet (从 metrics.json 提取)
        - meta.md (lineage = data_sources + parent_factors + standard_version)
Step 10: 注册 data/pipeline/sources/factor_standard/registry.yaml
Step 11: 校验 — verify_standard.py 跑 7 项检查 (详见 §8)
Step 12: 更新 latest -> v{N+1} symlink
Step 13: 输出标准化报告 + 路由旁路由 (experience / ops)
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
Step 6: 跑因子值 (execute_factor) + 算 metrics (ic_score + grouping_test)
Step 7: 同 4.1 Step 6-13 (生成 tags / MANIFEST / cache / 注册管线 / 验证)
        - tags.origin = matrix_derived
        - SPEC.md 使用简化模板 (无回测区间锚点 / 无归因)
        - 跳过 backtest 8 字段中的 returns/performance (无回测), 只填 metadata/params/summary/statistics/ic/checks
```

### 4.3 双路径对比

| 维度 | research_replication | matrix_derived |
|------|---------------------|----------------|
| 入口 | rounds/r{N}/ 完整产物 | 用户简短意图 + matrix 字段 |
| SPEC 强度 | 完整 (含 §0-§7 + 锚点) | 简化 (5 节) |
| 是否走 align | ✅ (有研报时) | ✗ |
| metrics 来源 | backtest 产物复用 | 现场跑 scorer |
| 8 字段完整度 | 全 8 字段 | 6 字段 (无 returns/performance) |
| 标准包路径 | `factor/standard/<cat>/<name>/v{N}/` (扁平, 不分子目录) | 同 |
| tags.origin | research_replication | matrix_derived |

> **共用入库路径**: 双路径都进 `factor/standard/<cat>/<name>/v{N}/` (扁平 by category, 不再有 from_research/ from_matrix_derive/ 子目录). origin 仅作为 tags.yaml 标记, 不影响目录结构.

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
| `cache_dir` | 约定: `{paths.cache.factor}/{category}/{name}/` (从 settings.yaml 读基准) |
| `indicators` | 固定: `[score, ic, groups]` |
| `matrix_inputs` | MANIFEST.json 已有 → 直接取; 无 → introspect factor.py dependencies |
| `cache_inputs` | MANIFEST.json `upstream_factor_codes` |
| `schedule` | 默认 `0 21 * * *`; MANIFEST 可声明 override |
| `incremental_ready` | 默认 `true`; MANIFEST 可声明 override |
| `style` | = `category` |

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

`standardize.py` 强制检查 `factor.py` 是否支持增量 (沿用 construct §3.2 的环境变量约定):

| 条件 | 判定方式 | incremental_ready |
|------|---------|------------------|
| `factor.py` 含 `START_YEAR / END_YEAR / EVAL_START / EVAL_END` 环境变量读取 | grep `os.environ.get` | ✅ true |
| 无环境变量 (硬编码日期) | grep 不到 | ❌ false (拒绝标准化) |

不通过 → AskUserQuestion: 自动改 `factor.py` 加环境变量 vs 用户手工修.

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
  3. 调 factor.py main() (传入环境变量) 跑增量
  4. 增量结果 append 到 cache score.parquet
  5. 重算 IC / groups (基于完整时间序列)
  6. emit 结果对象 落 .data/cache/factor/<style>/<factor_name>/
  7. 失败 → notify 用户
```

**当前态 (M2)**:
- standardize.py 只注册 registry.yaml + schedule 字段
- cron 实际触发由 gateway 落地后接入 (M3+ web 模块)

### 6.5 跨 skill 协同变更

| skill | 变更 | 说明 |
|-------|------|------|
| **construct** | factor.py 模板含 `START_YEAR / END_YEAR / EVAL_START / EVAL_END` 环境变量 | 已有 (construct §3.2) |
| **standard** | register_pipeline.py 注册 + incremental_ready 校验 | 本文档 |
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
| 4 | `_extract_metrics()` | 抽 metrics (research_replication 复用 / matrix_derived 跑 scorer) |
| 5 | `classify_by_barra.py` | Barra 风格分类 → 确定目标 `<style>/` 目录 |
| 6 | `_gen_manifest()` | sha256 + MANIFEST.json (含 metrics_summary / matrix_inputs / audit_status) |
| 7 | `verify_standard.py` | §8 检查 |
| 8 | `build_catalog.py` | rebuild_catalog → catalog.yaml (唯一注册源) |
| 9 | `rebuild_pipeline_registry.py` | 从 catalog 派生 → registry.yaml (管线配置) |
| 10 | `FactorStandardPipeline.init_factor` | 读 registry → 跑 FactorRunner → 落 cache |
| 11 | `_emit_report()` | 输出标准化报告 + 路由旁路由 |

### 7.3 失败处理

任一步失败 → `standardize.py` 自动 rollback (删已写文件) + 输出失败原因 + 退出码 1.

不允许部分成功状态. 标准化是**原子事务**.

---

## §8 验证与编目 (verify_standard.py 7 项检查)

```bash
.venv/bin/python3 agent/skills/factor/standard/scripts/verify_standard.py {standard_path}
```

| # | 检查项 | PASS 标准 | FAIL 处理 |
|---|--------|----------|---------|
| 1 | 2 必需文件齐 | factor.py + MANIFEST.json | 拒绝标准化, 让 standardize.py 重跑 |
| 2 | factor.py P11 合规 | import 仅 `quant_core.factor.legacy` 等 quant_core 模块 | grep AAQ/CQ 字眼, 命中 raise |
| 3 | MANIFEST 结构完整 | 必含 factor_code / origin / category / matrix_inputs / audit_status | jsonschema 校验 |
| 4 | MANIFEST sha256 | files 清单 sha256 与实际一致 | 重算覆盖 |
| 5 | 路径深度 = 2 层 | `<style>/<factor_name>/` 不嵌套子目录 | raise, 要求迁移 |
| 6 | factor_code 全局唯一 | FactorRegistry.discover() 无同 source 内重复 | raise + 让用户重命名 |
| 7 | factor_code ↔ matrix 无冲突 | FactorRegistry.assert_no_matrix_collision() | raise |
| 8 | 派生文件一致 | catalog.yaml + registry.yaml 含本因子 entry | rebuild 链重建 |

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
    metrics_summary: { ... }
```

**registry.yaml 是管线投影** — 从 catalog 派生, 补充 cache_dir / schedule / indicators 等运维字段 (派生规则见 §6.0)。不手改 — rebuild 会覆盖。

---

## §9 ASK 触发点

| 触发条件 | 行为 |
|---------|------|
| factor.py 含多 Factor 类 | AskUser: 全部入库 (推荐) / 拆为 N 个独立因子目录 / 取消 |
| `incremental_ready=false` (§6.2) | AskUser: 自动改 factor.py 加环境变量 vs 用户手工修 |
| metrics 缺字段 | AskUser: 跑 scorer 补 vs 标注缺失继续 |
| 已有同 factor_code 的 v{N} (升级场景) | AskUser: bump major (重大改动) / minor (公式微调) / patch (修 bug) |
| tags.yaml category / style 推断不确定 | AskUser: 列候选让用户选 |
| audit_status: suspect_overridden | 标注 + 提示 "业务嗅探 SUSPECT 已显式覆盖, 慎用" |
| FactorDependencyGraph 报循环 / 输出冲突 | 拒绝, 让用户重设计后重跑 |

---

## §10 下一步路由 (旁路由并行触发)

标准化完成 (`verify_standard.py` 7/7 PASS) 后, 立即用 AskUserQuestion 询问:

```
标准化完成. v{N} 已落 factor/standard/<cat>/<name>/.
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

> **禁止**: standardize.py 完成后直接结束对话. 必须引导用户走两条旁路由.

---

## §11 配套脚本 (强约束入口)

| 脚本 | 入口 | 职责 |
|------|------|------|
| `scripts/standardize.py` | 主入口 | §7.1 三来源执行 |
| `scripts/verify_standard.py` | 独立 + standardize 调 | §8 检查 |
| `scripts/build_catalog.py` | standardize 内部 / CLI rebuild | §8.2 重建 catalog.yaml (唯一注册源) |
| `scripts/rebuild_pipeline_registry.py` | build_catalog 后自动链式 / CLI rebuild | §6.0 从 catalog 派生 registry.yaml |
| `scripts/classify_by_barra.py` | standardize 内部 | §3.0 Barra 风格分类 |

所有脚本路径前缀: `agent/plugins/auto-factor/skills/standard/scripts/`.

> 旧 `scripts/register_pipeline.py` 已被 `rebuild_pipeline_registry.py` 替代 — 不再单独注册, 改为从 catalog 整体派生。

---

## §12 禁忌

- ❌ **手工 cp / mv / Edit 文件** 完成标准化 (必须走 standardize.py)
- ❌ **跳过 verify_standard.py** 直接发布 (7 项检查不通过禁止入库)
- ❌ **standard 路径深度 ≠ 2** (必须 `<style>/<factor_code_lower>/`, 不嵌套 v{N} 子目录)
- ❌ **多 Factor 类项目不拆散** (必须拆为多个 `<style>/<factor_code_lower>/` 独立目录)
- ❌ **factor_code 与 matrix 名冲突** (FactorRegistry.assert_no_matrix_collision 校验)
- ❌ **同 source 内 factor_code 重复** (FactorRegistry.discover 校验)
- ❌ **standard 目录放 SPEC.md / tags.yaml / metrics.json / tests/** (元信息统一收编到 MANIFEST.json, 详细产物落 cache)
- ❌ **backtest_suspect 触发 + research_replication 路径强行标准化** (必须用户授权 audit_status: suspect_overridden)
- ❌ **incremental_ready=false 因子无人工授权直接入管线** (会被 cron 反复跑空)
- ❌ **跳过两条旁路由** (experience / ops 必须 AskUserQuestion 引导)

