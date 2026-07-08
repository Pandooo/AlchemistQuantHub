---
name: align
description: 数据层对齐审计工具。matrix 三方对齐 (class↔md↔parquet) + raw 质检对齐 (README↔parquet)。在数据源 skill (ifind/gild/ricequant/wind/mysteel/gogoal) 或 matrix 构建执行完毕后，系统化校验三个事实层是否一致。触发词：/auto-data:align、数据对齐、管线检查。插件：auto-data
argument-hint: "[--deep]"
allowed-tools: [Read, Glob, Grep, Bash, AskUserQuestion]
phase: align
depends-on: ["任一数据源 skill 执行完毕 或 matrix 构建 (-m quant_core.matrix build)"]
produces: ["logs/dq_reports/align/align__{date}.json"]
---

# /auto-data:align — 数据层对齐审计

> **定位**: 数据层三事实层一致性关卡。在数据源 skill (raw 拉取) 或 matrix 构建执行后，
> 校验 **class ↔ .md ↔ .parquet** (matrix) 与 **README ↔ parquet** (raw) 是否对齐。
> **触发**: 数据源 skill / matrix 构建执行完毕后，由 `/data` 路由总控引导到本 skill。
> **输入**: 无参 (审计全池) 或 `--deep` (开启读 parquet 的深检)。

## 概述

matrix 层已从"依赖 data/ 数据管线 + registry.yaml 的 agent 隐形注册"改为
**独立 class-base 显式硬注册** —— `matrix/<source>/<dataset>.py` 的 `BaseMatrix` 子类是事实源,
`.data/matrix/<name>/` 是目录式单日存储 (`YYYY-MM-DD.parquet`) + 同名 `<name>.md`。

因此审计不再是"registry / raw / matrix.parquet / matrix.md / CATALOG.md"五方模型, 而是
**两个数据层各自的事实层一致性**:

| 层 | 事实层 | 对齐关系 |
|----|--------|---------|
| **matrix** | ① class (`matrix/<source>/*.py`) ② `.md` (`.data/matrix/<name>.md`) ③ `.parquet` (`.data/matrix/<name>/` 日文件) | **三方**: class 提供计算逻辑 + 注册属性, .md 继承类属性 + 提供数据状态 (时间范围), .parquet 是状态事实层 |
| **raw** | ① `README.md` (`.data/raw/<source>/<dataset>/README.md`) ② `.parquet` | **两方**: README 声明字段/口径, parquet 是数据事实层 |

> **class 抽取走 AST, 不执行代码**: `quant_core.matrix.meta_sync.extract_matrix_meta` 抽类字符串属性
> (matrix_name / matrix_source / frequency / scope + 多产出 output_names), 快且无副作用。
> **数据状态走 store, 不读全量**: `quant_core.matrix.store.watermark` O(1) 取水位。

---

## 前置条件

1. 用户刚通过某数据源 skill 完成 raw 拉取, 或通过 `-m quant_core.matrix build <name>` 构建 matrix
2. 无需指定 source —— 默认审计全池 (matrix + raw)

**ASK**: 无 (全池审计); 若审计发现大量 FAIL 需路由修复时, 按"后续行动"表逐项确认。

---

## 审计维度

### A. matrix 三方对齐 (class ↔ .md ↔ .parquet)

| code | 严重度 | 判定 | 修复 |
|------|--------|------|------|
| `matrix_not_built` | warning | class 声明 name X (主名或 output 名), 但 `.data/matrix/X` 无落地产物 | `-m quant_core.matrix build X` |
| `matrix_no_class` | warning | `.data/matrix/X` 有产物, 但无任何 class 声明 X (孤儿 / 仅契约 legacy 残留) | 补写 `matrix/<source>/*.py` class 或删除孤儿产物 |
| `missing_md` | **error** | 存储存在但缺 `<name>.md` | `-m quant_core.matrix build X` (重建即刷 .md) |
| `missing_parquet` | warning | `.md` 存在但无落地 parquet | `-m quant_core.matrix build X` 或删除孤儿 .md |
| `md_section_missing` | **error** | `.md` 缺 `## 1./## 2./## 3./## 4.` 任一节 | `-m quant_core.matrix build X` 重生 或手补 4 节 |
| `md_class_drift` | warning | class `matrix_source`/`frequency`/`scope` 与 `.md` 实际值不符 (md 相对代码事实源过期) | `-m quant_core.matrix build X` 从 class 重投影 .md |
| `md_time_stale` | info (`--deep`) | `.md` §3 时间范围末端 ≠ `store.watermark` 实际末日 (数据已推进, md 未刷) | `-m quant_core.matrix build X` 刷新时间范围 |
| `illegal_day_file_name` / `dual_layout_residue` / `building_dir_residue` / `temp_name_in_base_matrix` | (`--deep`) | 目录式布局异常 / 迁移残留 / temp 命名越界 (复用 `MatrixAuditor`) | 清理残留目录 / 收尾迁移 |

> **多产出类**: `matrix_source` 常被 per-output `md_overrides` 覆盖 (且 override 藏在 outputs 辅助函数内,
> AST 抽不到) → 多产出类跳过 `matrix_source` 漂移, 只比对 `frequency`/`scope`, 避免假阳性。

### B. raw 质检对齐 (README ↔ parquet)

| code | 严重度 | 判定 | 修复 |
|------|--------|------|------|
| `raw_readme_missing` | **error** | dataset 目录含 `*.parquet` 但无 `README.md` | 调对应源 skill 补 README (ifind/gild/ricequant/wind/mysteel/gogoal) |
| `raw_parquet_missing` | info | 有 `README.md` 但无 parquet (声明未拉取) | 调对应源 skill 拉数据 |
| `raw_parquet_empty` | error (`--deep`) | parquet 行数为 0 | 重新拉取 |
| `raw_parquet_unreadable` | error (`--deep`) | parquet 读取失败 | 重新拉取 / 排查损坏 |
| `raw_field_drift` | warning (`--deep`) | README 字段表声明"已导出(✅)的本地列名"在 parquet schema 缺失 (best-effort) | 修 README 字段表 或重拉补字段 |

> raw dataset 由 `README.md` 锚定 (depth 2-3 `<source>/<dataset>` 或 `<source>/<组>/<dataset>`);
> 分区目录 (year/symbol) 不算独立 dataset。

---

## 执行步骤

### Step 1: 跑审计

```python
from quant_core.data.align import audit, audit_md_4_sections, regenerate_md_alternatives, write_report

# 全池三方 + raw 质检 (默认结构级, 秒级返回)
report = audit(matrix_root=".data/matrix", raw_root=".data/raw")

# 深检 (读 parquet: 布局逐日文件扫描 / 数据状态 / raw 字段漂移 / 空表), 慢
report = audit(matrix_root=".data/matrix", raw_root=".data/raw", deep=True)

# 仅校验 matrix .md 4 节齐 (轻量)
issues = audit_md_4_sections(matrix_root=".data/matrix")

# 反向回填 .md 第 4 节 4.1/4.2 cross-link (修复发散的替代方向)
n_updated = regenerate_md_alternatives(matrix_root=".data/matrix")

# 落地 align 报告 → logs/dq_reports/align/align__{date}.json (不落 .data, 避免污染数据源)
write_report(report, root="logs/dq_reports/align")
```

**AlignReport 字段**: `matrix_root / raw_root / deep / n_matrix_classes / n_matrix_data / n_matrix_md /
n_raw_datasets / n_raw_readme / issues[] / passed`。`passed = 无 error`。

### Step 2: 汇总报告

`write_report` 落地 JSON。若需人读 Markdown, 按 issue code 分组呈现 (error 优先于 warning 优先于 info)。

### Step 3: 后续行动

| 结论 | 行动 |
|------|------|
| `passed=True` (无 error) | 提示"数据层对齐通过", 可继续 `/auto-data:dq` 数据质检 |
| 有 `missing_md`/`md_section_missing` | matrix .md 缺失/残缺 → `-m quant_core.matrix build <name>` 重建 |
| 有 `matrix_no_class` | 孤儿产物 → 补 class 或删产物 (触碰即迁: 优先补 `matrix/<source>/*.py`) |
| 有 `md_class_drift` | md 相对 class 过期 → `-m quant_core.matrix build <name>` 从 class 重投影 |
| 有 `raw_readme_missing` | raw 缺文档 → 路由对应源 skill 补 README |
| warning/info | 逐项展示, 询问用户是否修复 (不阻塞) |

---

## ASK 触发点

| 场景 | 操作 |
|------|------|
| `matrix_no_class` 大量出现 | 展示孤儿清单, 询问补 class 还是清理产物 (不擅自删数据) |
| `raw_field_drift` (`--deep`) | 展示 README 声明 vs parquet 实际列的 diff, 询问以哪个为准 |
| `md_class_drift` 涉及口径字段 (matrix_source) | 展示 class vs md diff, 确认是 md 过期 (重建) 还是 class 误改 |

---

## 与其他 skill 的关系

```
数据源 skill (raw)  ──┐
matrix 构建         ──┼──→ /auto-data:align ──→ /auto-data:dq
(-m quant_core.matrix)         (三方对齐)         (数据质检)
```

- **上游**: 数据源 skill (raw 拉取) 或 matrix 构建 (`-m quant_core.matrix build`) 完成后触发
- **下游**: align 通过后, 建议执行 `dq` 做数据质量检测
- **区别于 dq**: dq 检查"数据本身的质量"(日历缺失/重复/趋势); align 检查"三个事实层是否一致"
  (class↔md↔parquet 注册状态对齐 + raw README↔parquet 文档对齐)
- **区别于 scaffold check_matrix**: scaffold 全局审计只取 matrix 三方的 error 级 (不含 raw); 本 skill 全覆盖

---

## 实现指引

本 skill **优先调 quant_core 模块**:

- 三方对齐 + raw 质检: `quant_core.data.align.{audit, audit_md_4_sections, regenerate_md_alternatives, write_report}`
- class 抽取 (AST): `quant_core.matrix.meta_sync.extract_matrix_meta`
- 数据状态 (水位/列): `quant_core.matrix.store.{watermark, list_matrices, matrix_dir}`
- 目录式布局/temp 元数据 (deep): `quant_core.matrix.MatrixAuditor.audit_roots`
- class → .md 重投影 (修复 drift): `-m quant_core.matrix build <name>` (走 `meta_sync.md_meta_from_matrix_class` + `md_generator.MatrixMd`)

**不要**手写 raw/matrix 目录遍历或 .md 解析 —— 上述工具已处理目录式存储、多产出 override、
文档 stem 跳过、有界深度 raw 遍历 (避免超大分区树退化) 等边界。
