---
name: standard
description: 因子标准化入库工具 — 把研究产物按 factor/standard/<cat>/<name>/v{N}/ 标准包结构入库, 接入数据维护管线 (cache 第三层) + 注册定时跑批. 双路径 (research_replication / matrix_derived). 触发词：/auto-factor:standard、标准化、入库、定版
argument-hint: [factor_name] [--origin research_replication|matrix_derived] [--bump major|minor|patch]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
# ── 流程编排 (详见 /auto-factor:factor) ──
phase: 5
depends-on: ["align(full) 通过 (research_replication) | matrix 字段就绪 (matrix_derived)"]
produces:
  - "factor/standard/<cat>/<name>/v{N}/ (factor.py + SPEC.md + tags.yaml + metrics.json + MANIFEST.json + tests/)"
  - ".data/cache/<user>_factor_<name>/ (score / ic / groups / meta.md)"
  - "data/pipeline/sources/factor_standard/registry.yaml (注册到管线)"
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
  origin: any                       # 双路径 (research_replication | matrix_derived)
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
| 4 | **进入 cache 第三层 + 定时跑批** | `.data/cache/{user}_factor_{name}/` 落库 + cron 注册 (gateway 待补) |

### 1.2 双路径适用性

| 路径 | 适用场景 | 上游 |
|------|---------|------|
| **research_replication** | 研报复现因子 / 自研因子, 走完整 5 步流水线 | spec → construct → debug → backtest → align (全 PASS) |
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
- ✅ `rounds/r{N}/DEBUG_REPORT.md` 存在 + 7/7 PASS (或用户授权跳过, 标注 `audit_status: debug_skipped`)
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
| debug 未通过 (research_replication) | AskUserQuestion: 修复 vs 跳过 (标注 audit_status) |
| align 差距 > 5% (research_replication) | 拒绝, 路由 `/auto-factor:align(full)` 复审 |

---

## §3 标准包结构 (factor/standard/&lt;cat&gt;/&lt;name&gt;/v{N}/)

```
factor/standard/<category>/<name>/
├── latest -> v{N}                  # symlink 指向最新版本
└── v{N}/
    ├── factor.py                   # P11 BaseFactor 子类 + Dependency
    ├── SPEC.md                     # 规约 (research_replication 完整 / matrix_derived 简化)
    ├── tags.yaml                   # 元数据 (origin / category / style / horizon / capacity / freshness)
    ├── metrics.json                # IC / IR / 分组 / 容量 (CacheWriter ↔ RunRecord 算)
    ├── MANIFEST.json               # 文件清单 + sha256 + audit_status
    ├── sub_factors/                # ★ matrix 衍生子因子 (有则随主因子打包, 见 §5)
    │   └── <sub_name>/
    │       ├── factor.py
    │       └── SPEC.md
    └── tests/
        └── test_contract.py        # 契约测试 (verify_standard.py 自动生成)
```

### 3.1 各文件职责

| 文件 | 职责 | 生成方式 |
|------|------|---------|
| `factor.py` | BaseFactor 子类 + 计算逻辑 | 复制自 research/exploration/ 或 matrix_derived 直接生成 |
| `SPEC.md` | 公式 + 数据合约 + 锚点 + 局限 | research: 复制 research/SPEC.md; matrix_derived: 简化模板生成 |
| `tags.yaml` | origin + category + style + horizon + capacity + freshness | `standardize.py` 从 metrics + 用户输入生成 |
| `metrics.json` | 8 字段 (metadata/params/summary/statistics/ic/returns/performance/checks) | 复用 backtest 产物 / 重跑 quant_core.scorer |
| `MANIFEST.json` | factor_code / origin / source_path / files+sha256 / audit_status | `standardize.py` 自动 |
| `tests/test_contract.py` | 契约测试 (类签名 / dependencies / cache_outputs 不变) | `verify_standard.py` 模板生成 |

---

## §4 双路径分支

### 4.1 research_replication 路径 (主线)

**触发**: align(full) 通过 + 用户确认进入标准化.

**步骤** (全部由 `standardize.py --origin research_replication` 执行):

```
Step 1: 读 research/{user}/{name}/ + rounds/r{N}/ 主轮次产物
Step 2: 检子因子 (sub_factors/ 目录, 详见 §5) — 有则递归处理
Step 3: 分配 v{N+1} (扫 factor/standard/<cat>/<name>/ 取 max + 1)
Step 4: 复制代码:
        - exploration/factor.py → v{N+1}/factor.py
        - SPEC.md → v{N+1}/SPEC.md
        - 子因子 (有则): exploration/sub_factors/* → v{N+1}/sub_factors/*
Step 5: 抽 metrics:
        - 复用 rounds/r{N}/factor_quick_check.json 的 8 字段
        - 写入 v{N+1}/metrics.json
Step 6: 生成 tags.yaml:
        - origin: research_replication
        - category / style / horizon / capacity / freshness 由 metrics 推断 + 用户确认
Step 7: 算 sha256 + 写 MANIFEST.json
Step 8: 生成 tests/test_contract.py (verify_standard.py 模板)
Step 9: 落 .data/cache/{user}_factor_{name}/:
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

## §5 ★ matrix 衍生子因子的标准化 (单独章节)

> **触发**: 主因子的 `cache_inputs` 引用了 matrix 衍生的中间量 (即子因子). 详见 construct §5 "matrix 衍生子因子管理".

### 5.1 子因子识别 (强约束 — 必须脚本检测)

`standardize.py` **强制**扫描:

1. `factor/research/{user}/{name}/exploration/sub_factors/` 目录
2. `factor.py` 中的 `cache_inputs = (CacheRef(...), ...)` 声明
3. 二者必须**完全一致** — 不一致 raise SubFactorMismatchError, 拒绝标准化

```bash
.venv/bin/python3 agent/skills/factor/standard/scripts/standardize.py {factor_name} --check-sub-factors
```

### 5.2 子因子的标准化处理

**核心规则**: 子因子**不**独立成 standard 包, 随主因子一起入主包的 `sub_factors/` 子目录:

```
factor/standard/<cat>/<main_name>/v{N}/
├── factor.py                     # 主因子
├── SPEC.md                       # 主因子 SPEC (含 §3 子因子清单)
├── tags.yaml                     # 含 sub_factors: [name_1, name_2] 字段
├── metrics.json                  # 主因子 metrics
├── MANIFEST.json                 # 含 sub_factors 段, 每个子因子 sha256
└── sub_factors/                  # ★ 子因子整体复制 (无独立 v{N})
    ├── {sub_name_1}/
    │   ├── factor.py             # 子因子 BaseFactor
    │   └── SPEC.md               # 子因子轻量 SPEC (4 节: 用途 / 公式 / 数据合约 / 输出)
    └── {sub_name_2}/
        └── ...
```

### 5.3 标准化时的子因子专项提示

`standardize.py` 在 Step 2 (子因子检查) 后必须**主动提示** (AskUserQuestion):

```
本次标准化检测到 {N} 个 matrix 衍生子因子: [name_1, name_2, ...]

子因子标准化策略:
[1] 随主因子整体打包 (推荐) — 子因子作为主因子的内部组件, 升级时一起 v+1
[2] 跳过子因子, 仅入主因子 — 主因子代码必须保证可独立运行 (运行时即时算子因子)
[3] 取消标准化, 先回 construct 重检子因子设计

选择 [1] 时:
- 子因子 SPEC.md 确认轻量化 (无回测 / 无锚点)
- 子因子 dependencies 仅依赖 matrix 字段 (不依赖其他 cache, 否则形成跨主因子依赖)
- 主因子 SPEC.md §3 子因子清单已完整列出
```

### 5.4 子因子升级语义

子因子**不独立分配 v{N}**:
- 子因子代码改动 → 主因子 v{N} → v{N+1} (整体打包升级)
- 子因子无独立的 `factor/standard/<cat>/<sub_name>/` 路径 (避免被其他因子误引用)
- 多个主因子共用同一逻辑的子因子 → 把该逻辑沉淀到 `quant_core/factor/ops/` 公式 markdown (走 `/auto-factor:ops`)

### 5.5 backtest 阶段的子因子处理 (回顾)

backtest 阶段子因子结果落 `rounds/r{N}/sub_factors/{sub_name}/score.parquet` (round 级中间产物, 不进全局 cache). 详见 backtest §2 + construct §5.6.

---

## §6 接入数据维护管线 (cache 第三层 + 定时跑批)

> **目标**: 标准化的因子不只是冻结资产, 还要持续生产新数据 (每日因子值更新). 接入数据管线后, 因子值自动随 matrix 增量扩展, 落 cache 第三层供下游消费.

### 6.1 数据管线注册

`standardize.py` 在 Step 10 调用 `register_pipeline.py` 完成注册:

```yaml
# data/pipeline/sources/factor_standard/registry.yaml
factors:
  - factor_code: "BP_MRQ"
    standard_path: "factor/standard/value/bp_mrq/v1/"
    user: "lty"
    cache_dir: ".data/cache/lty_factor_bp_mrq/"
    indicators: ["score", "ic", "groups"]
    matrix_inputs:
      - field: "bp_mrq"
        matrix_name: "gild_cn_eq_misc_1d_bp_mrq"
    cache_inputs: []                   # 子因子 / 上游因子依赖
    incremental_ready: true            # 是否支持增量 (factor.py 是否参数化时间)
    schedule: "0 21 * * *"             # cron 表达式 (每日 21:00 跑批, gateway 待补)
    origin: matrix_derived
    registered_at: "2026-05-10"
```

### 6.2 incremental_ready 判定

`standardize.py` 强制检查 `factor.py` 是否支持增量 (沿用 construct §3.2 的环境变量约定):

| 条件 | 判定方式 | incremental_ready |
|------|---------|------------------|
| `factor.py` 含 `START_YEAR / END_YEAR / EVAL_START / EVAL_END` 环境变量读取 | grep `os.environ.get` | ✅ true |
| 无环境变量 (硬编码日期) | grep 不到 | ❌ false (拒绝标准化) |

不通过 → AskUserQuestion: 自动改 `factor.py` 加环境变量 vs 用户手工修.

### 6.3 cache 第三层

> **三层 cache 体系**:
> - **第一层** — 临时计算缓存 (research/exploration 内部, 不入库)
> - **第二层** — backtest round 级中间产物 (`rounds/r{N}/sub_factors/`, 单轮一致性)
> - **第三层** — 标准因子持续生产数据 (`.data/cache/{user}_factor_{name}/`, 全局共享, 增量维护)

标准化后落 `.data/cache/{user}_factor_{name}/`:

```
.data/cache/lty_factor_bp_mrq/
├── score.parquet                # date × symbol 因子值 (最新 + 历史)
├── ic.parquet                   # IC 时序
├── groups.parquet               # 分组净值
├── meta.md                      # lineage (CacheWriter ↔ RunRecord 联动落)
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
  6. emit RunRecord 落 .platform/run_records/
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
| 2 | `_check_sub_factors()` | §5 子因子识别 + 提示 |
| 3 | `_alloc_version()` | 分配 v{N+1} |
| 4 | `_copy_code()` | 复制 factor.py + SPEC.md (+ 子因子) |
| 5 | `_extract_metrics()` | 抽 8 字段 metrics (research_replication 复用 / matrix_derived 跑 scorer) |
| 6 | `_gen_tags()` | 生成 tags.yaml |
| 7 | `_gen_manifest()` | sha256 + MANIFEST.json |
| 8 | `_gen_tests()` | 生成 tests/test_contract.py |
| 9 | `_write_cache()` | 落 .data/cache/ (CacheWriter ↔ RunRecord) |
| 10 | `register_pipeline.py` | 注册 data/pipeline/sources/factor_standard/registry.yaml |
| 11 | `verify_standard.py` | §8 7 项验证 |
| 12 | `_bump_latest_symlink()` | 更新 latest -> v{N+1} |
| 13 | `_emit_report()` | 输出标准化报告 + 路由旁路由 |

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
| 1 | 5 必需文件齐 | factor.py / SPEC.md / tags.yaml / metrics.json / MANIFEST.json | 拒绝标准化, 让 standardize.py 重跑 |
| 2 | factor.py P11 合规 | import 仅 `quant_core.factor.legacy` 等 quant_core 模块 | grep AAQ/CQ 字眼, 命中 raise |
| 3 | tags.yaml schema | 5 必需字段 (category/style/horizon/capacity/freshness) + origin | jsonschema 校验 |
| 4 | MANIFEST sha256 | 文件清单 sha256 与实际一致 | 重算覆盖 |
| 5 | metrics 8 字段完整度 | research_replication: 8 字段全 / matrix_derived: 6 字段 | 缺则跑 scorer 补 |
| 6 | incremental_ready | factor.py 含环境变量读取 | AskUser 修复 |
| 7 | FactorDependencyGraph | 不自环 / 不循环 / 无输出冲突 | raise + 让用户重设计 |

### 8.2 编目 (catalog.yaml)

`standardize.py` 完成后追加到 `factor/standard/catalog.yaml` (派生索引, 由 `agent/skills/factor/standard/scripts/build_catalog.py` 重建):

```yaml
factors:
  - factor_code: "BP_MRQ"
    name: "bp_mrq"
    category: value
    standard_path: "factor/standard/value/bp_mrq/v1/"
    origin: matrix_derived
    user: "lty"
    audited_at: "2026-05-10"
    metrics_summary:
      avg_window_ic: 0.045
      annualized_icir: 1.2
      long_short_total_return: 0.18
```

---

## §9 ASK 触发点

| 触发条件 | 行为 |
|---------|------|
| 子因子识别命中 (§5.3) | AskUser: 整体打包 / 跳过 / 取消标准化 |
| `incremental_ready=false` (§6.2) | AskUser: 自动改 factor.py 加环境变量 vs 用户手工修 |
| metrics 缺字段 | AskUser: 跑 scorer 补 vs 标注缺失继续 |
| 已有同 factor_code 的 v{N} (升级场景) | AskUser: bump major (重大改动) / minor (公式微调) / patch (修 bug) |
| tags.yaml category / style 推断不确定 | AskUser: 列候选让用户选 |
| audit_status: debug_skipped | 标注 + 提示 "未经 debug 验证, 慎用" |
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
| `scripts/standardize.py` | 主入口 | §7.1 双路径执行 |
| `scripts/register_pipeline.py` | standardize 内部调用 | §6.1 注册 registry.yaml |
| `scripts/verify_standard.py` | 独立 + standardize 调 | §8 7 项检查 |
| `scripts/build_catalog.py` | 标准化后 / 手动 | §8.2 重建 catalog.yaml |
| `scripts/check_incremental_ready.py` | standardize 内部 | §6.2 校验环境变量 |

所有脚本路径前缀: `agent/skills/factor/standard/scripts/`.

---

## §12 禁忌

- ❌ **手工 cp / mv / Edit 文件** 完成标准化 (必须走 standardize.py)
- ❌ **跳过 verify_standard.py** 直接发布 (7 项检查不通过禁止 latest symlink)
- ❌ **factor/standard/&lt;cat&gt;/&lt;name&gt;/v{N}/ 命名不规范** (必须 v + 整数, 由 standardize.py 分配)
- ❌ **debug 未通过 + research_replication 路径强行标准化** (必须用户授权 audit_status: debug_skipped)
- ❌ **子因子独立成 standard 包** (必须随主因子打包到 sub_factors/)
- ❌ **incremental_ready=false 因子无人工授权直接入管线** (会被 cron 反复跑空)
- ❌ **修改已发布 v{N}** (必须 bump v{N+1}, 历史版本不可变)
- ❌ **跳过两条旁路由** (experience / ops 必须 AskUserQuestion 引导)
