---
name: align
description: 数据管线对齐检查工具。在数据源 skill (ifind/gild/ricequant/wind/mysteel/gogoal) 执行完毕后，系统化校验 pipeline 代码、缓存产物、文档注册是否满足 skill 规范。触发词：/auto-data:align、数据对齐、管线检查。插件：auto-data
argument-hint: [source_name]
allowed-tools: [Read, Glob, Grep, Bash, AskUserQuestion]
phase: align
depends-on: ["任一数据源 skill (ifind/gild/ricequant/wind/mysteel/gogoal) 执行完毕"]
produces: [".data/dq_reports/align_{source}_{timestamp}.md"]
---

# /auto-data:align — 数据管线对齐检查

> **定位**: 数据源 skill 的验收关卡。在 ifind/gild/ricequant/wind/mysteel/gogoal skill 执行完毕后，逐项核验产物是否满足 skill 规范。
> **触发**: **强制** — 任何数据源 skill 执行完毕后，由 `/data` 路由总控自动引导到本 skill。
> **输入**: 刚完成的数据源名称（如 `cn_eq_stock`）

## 概述

数据源 skill 定义了从代码生成到文档注册的完整规范。但执行过程中可能遗漏步骤、文档不完整、产物不合规。本 skill 作为"验收层"，逐一核对执行结果与 skill 规范的差距。

> **落地数据库类源 (gild/wind/gogoal/mysteel) 特殊说明**: 这类源为本地落地数据库 / Client API 模式，pipeline 代码层 (维度 A) 仅做轻量校验，重点在缓存产物 (B)、文档 (C/D) 与数据完整性。
> **API 类源 (ifind/ricequant)**: 走完整 pipeline 框架 (`data/pipeline/sources/<source>/`)，维度 A 全套校验。

检查分为 **5 个维度**，每个维度包含若干检查项：

| 维度 | 检查内容 | 对应 skill 规范 |
|------|---------|----------------|
| A. Pipeline 代码完整性 | 文件结构、基类继承、CLI 命令 | 各 skill 代码规范 |
| B. 缓存产物完整性 | parquet 文件、目录结构、命名约定 | 各 skill 缓存规范 |
| C. 缓存文档完整性 | .data/raw/{dir}/README.md 各段落 | 各 skill 文档规范 |
| D. 注册与全局文档 | CATALOG.md、registry.yaml、.data/raw/README.md、FIELD_INDEX.md | 各 skill 注册规范 |
| E. 执行过程合规性 | 用户确认点、测试执行、增量逻辑 | 各 skill 的 ASK 触发点 + 强制规则 |

---

## 前置条件

1. 用户刚通过 `/auto-data:ifind` / `/auto-data:gild` / `/auto-data:ricequant` / `/auto-data:wind` / `/auto-data:mysteel` / `/auto-data:gogoal` 完成了一个数据源的搭建
2. 需要提供数据源名称（pipeline 目录名，如 `cn_eq_stock`、`cn_fund`）

**ASK**: 如果用户未指定 source_name → 扫描 `data/pipeline/sources/` (或源 skill 对应 raw 子目录) 找到最近修改的目录，向用户确认

---

## 执行步骤

### Step 0: 收集上下文

1. **确定数据源 skill 类型**: 检查 `data/pipeline/sources/{source_name}/config.yaml` (API 类) 或 `.data/raw/{source}/README.md` (落地数据库类), 判断使用的数据源 skill (ifind/gild/ricequant/wind/mysteel/gogoal)
2. **读取对应 skill 规范**: Read 对应 skill 的 SKILL.md
3. **读取 pipeline 配置**: Read `data/pipeline/sources/{source_name}/config.yaml` (若适用)
4. **读取 registry**: Read `data/pipeline/registry.yaml`

### Step 1: 检查维度 A — Pipeline 代码完整性

逐项检查 `data/pipeline/sources/{source_name}/` 下的文件：

| ID | 检查项 | 方法 | 判定 |
|----|--------|------|------|
| A1 | 必需文件存在 | Glob 检查 10 个文件: config.yaml, fetcher.py, recognizer.py, structurer.py, storage.py, pipeline.py, cli.py, \_\_init\_\_.py, adapters/base.py, adapters/*.py | 缺文件 → FAIL |
| A2 | 基类继承正确 | Grep 检查 fetcher 继承 BaseFetcher, recognizer 继承 BaseRecognizer, structurer 继承 BaseStructurer, pipeline 继承 BasePipeline | 未继承 → FAIL |
| A3 | CLI 注册 run/status 命令 | Grep `cli.py` 中包含 `run` 和 `status` 子命令定义 | 缺命令 → FAIL |
| A4 | 共享 Client 使用 | 检查有合理的 client 导入（如 ifind/gild/ricequant 对应 SDK） | 未使用共享 client → WARN |
| A5 | 增量更新逻辑 | Read `recognizer.py`，确认包含: 缓存扫描、缺失检测、当前年份刷新判断、force 参数支持 | 缺少增量逻辑 → FAIL |
| A6 | 错误容忍机制 | Grep fetcher/pipeline 中的 try-except 或错误处理逻辑，确认单品种失败不终止全流程 | 无容错 → WARN |

### Step 2: 检查维度 B — 缓存产物完整性

检查 `.data/raw/` 下的数据产物：

| ID | 检查项 | 方法 | 判定 |
|----|--------|------|------|
| B1 | 缓存目录存在 | Glob `.data/raw/{cache_dir}/` 是否存在 | 不存在 → FAIL |
| B2 | 命名约定合规 | 检查目录名是否符合 `{地区}_{大类}_{资产}_{类型}_{频率}` 格式 | 不合规 → WARN |
| B3 | parquet 文件存在 | Glob `.data/raw/{cache_dir}/**/*.parquet`，确认有数据文件 | 无文件 → FAIL |
| B4 | 分区结构合理 | 对照 config.yaml 中定义的分区方式（按年/按代码/快照），检查实际目录层级 | 结构不一致 → WARN |
| B5 | parquet 可读性 | 用 python 抽样读取一个 parquet 文件，检查: 非空、列名存在、行数 > 0 | 读取失败或空文件 → FAIL |
| B6 | 字段名规范 | 抽样读取 parquet，检查列名是否全部为英文小写+下划线（符合项目惯例） | 含中文或大写 → WARN |

### Step 3: 检查维度 C — 缓存文档完整性

**C0: 数据源根目录 README**

检查 `.data/raw/{source}/README.md`（如 `.data/raw/gild/README.md`）：

| ID | 检查项 | 方法 | 判定 |
|----|--------|------|------|
| C0a | 数据源 README 存在 | 检查 `.data/raw/{source}/README.md` 是否存在 | 不存在 → FAIL |
| C0b | 数据源说明 | Grep README 中包含数据源来源、接入方式说明 | 缺失 → FAIL |
| C0c | 数据集清单 | Grep README 中包含该数据源下所有数据集的列表及链接 | 缺失 → WARN |

**C1-C8: 数据集目录 README**

检查 `.data/raw/{cache_dir}/README.md`：

> **深层目录扫描规则**: `{cache_dir}` 必须从 **registry.yaml 的所有条目**遍历，而非仅扫描 `.data/raw/{source}/` 的一级子目录。registry 中的 `cache_dir` 可能指向多级路径（如 `gild/cn_eq_stock_fininfo/notes_bs`），这些深层目录同样需要 README。
>
> **正确做法**: 遍历 registry 中所有匹配当前数据源的条目，取每个条目的 `cache_dir`，去重后逐个检查 README 存在性。
> **错误做法**: 仅 `os.listdir('.data/raw/{source}/')` 扫描一级子目录 — 会遗漏所有嵌套路径。

| ID | 检查项 | 方法 | 判定 |
|----|--------|------|------|
| C1 | README 存在 | 遍历 registry 中当前数据源的所有 `cache_dir`，检查 `.data/raw/{cache_dir}/README.md` 是否存在 | 不存在 → FAIL |
| C2 | 数据说明段落 | Grep README 中包含数据来源、用途描述 | 缺失 → FAIL |
| C3 | 目录结构段落 | Grep README 中包含目录结构说明（分区方式） | 缺失 → WARN |
| C4 | 字段定义表 | Grep README 中包含字段定义表（列名 + 类型 + 说明） | 缺失 → FAIL |
| C5 | 主键说明 | Grep README 中包含主键/唯一键说明 | 缺失 → WARN |
| C6 | 已知限制段落 | Grep README 中包含"已知限制"段落 | 缺失 → WARN |
| C7 | 使用示例 | Grep README 中包含 python/pandas 使用示例代码 | 缺失 → WARN |
| C8 | 字段与实际数据一致 | 对比 README 中定义的字段列表与 parquet 实际列名，检查是否一致 | 不一致 → FAIL |

### Step 4: 检查维度 D — 注册与全局文档

| ID | 检查项 | 方法 | 判定 |
|----|--------|------|------|
| D1 | CATALOG.md 已更新 | Grep `data/pipeline/CATALOG.md` 中包含 {source_name} 或 {cache_dir} | 未注册 → FAIL |
| D2 | registry.yaml 已注册 | Grep `data/pipeline/registry.yaml` 中包含 {cache_dir} 条目 | 未注册 → FAIL |
| D3 | registry 字段完整 | Read registry.yaml 对应条目，检查包含 backend, cache_dir, date_col, asset_col, unique_key | 缺字段 → FAIL |
| D4 | .data/raw/README.md 能力矩阵 | Grep `.data/raw/README.md` 中包含新数据集条目 | 未更新 → WARN |
| D5 | FIELD_INDEX.md 已更新 | Grep `.data/raw/FIELD_INDEX.md` 中包含新数据集的字段条目 | 未更新 → WARN |

### Step 5: 检查维度 E — 执行过程合规性

> 本维度基于对产物的间接推断，检查 skill 流程中的关键约束是否被遵守。

| ID | 检查项 | 方法 | 判定 |
|----|--------|------|------|
| E1 | 数据结构经用户确认 | 缓存目录名与 config.yaml 中定义一致（间接证明经过协商） | 不一致 → WARN |
| E2 | 小范围测试已执行 | 检查缓存中是否存在多个分区的数据（若只有一个分区可能未全量执行） | 仅 1 个分区 → INFO |
| E3 | 探索产物 | 检查 `skills/{source}/references/*_api_catalog.md` 是否存在 | 不存在 → WARN |
| E4 | 多缓存目录覆盖 | 对照 config.yaml 中定义的 datasets，检查每个 dataset 在 .data/raw/ 下是否都有对应目录 | 有 dataset 缺目录 → FAIL |

### Step 6: 汇总报告

将所有检查结果汇总为对齐报告，保存到 `.data/raw/dq_reports/align_{source}_{timestamp}.md`。

报告格式：

```markdown
# 数据管线对齐报告: {source_name}

**检查时间**: {timestamp}
**数据源 skill**: ifind / gild / ricequant
**Pipeline 路径**: data/pipeline/sources/{source_name}/
**缓存目录**: .data/raw/{cache_dir}/

## 检查总览

| 维度 | 总项数 | PASS | WARN | FAIL | INFO |
|------|--------|------|------|------|------|
| A. Pipeline 代码 | 6 | ... | ... | ... | ... |
| B. 缓存产物 | 6 | ... | ... | ... | ... |
| C. 缓存文档 | 8 | ... | ... | ... | ... |
| D. 注册文档 | 5 | ... | ... | ... | ... |
| E. 执行合规 | 4 | ... | ... | ... | ... |
| **合计** | **29** | ... | ... | ... | ... |

## 检查明细

### A. Pipeline 代码完整性

| ID | 检查项 | 状态 | 说明 |
|----|--------|------|------|
| A1 | 必需文件存在 | ✅ PASS | 10/10 文件齐全 |
| ... | ... | ... | ... |

### B. 缓存产物完整性
...

### C. 缓存文档完整性
...

### D. 注册与全局文档
...

### E. 执行过程合规性
...

## 待修复项

> 按优先级排列，FAIL 优先于 WARN

1. **[FAIL] C1**: .data/raw/{dir}/README.md 不存在 → 需创建
2. **[WARN] B2**: 目录名 xxx 不符合命名约定 → 建议重命名为 yyy
...

## 结论

- **PASS**: 所有检查通过，管线验收合格
- **WARN**: 存在 N 项警告，建议修复但不阻塞使用
- **FAIL**: 存在 N 项失败，必须修复后方可视为完成
```

### Step 7: 后续行动

根据报告结论引导用户：

| 结论 | 行动 |
|------|------|
| 全部 PASS | 提示"管线验收通过"，建议运行 `/auto-data:dq full --source {source}` 做数据质量检测 |
| 有 WARN 无 FAIL | 逐项展示 WARN，询问用户是否需要修复 |
| 有 FAIL | 逐项展示 FAIL，**必须修复**。修复完成后重新执行 `/auto-data:align {source}` 复检 |

---

## ASK 触发点

| 场景 | 操作 |
|------|------|
| 未指定 source_name | 扫描最近修改的 pipeline，展示候选列表让用户选 |
| FAIL 项涉及结构性问题（命名/分区） | 展示问题 + 修复方案，确认后再改 |
| 字段不一致（C8）| 展示 README 定义 vs parquet 实际列名的 diff，询问以哪个为准 |
| config 中定义了多个 dataset 但部分未建缓存（E4）| 询问是否为有意为之（分批接入）还是遗漏 |

---

## 与其他 skill 的关系

```
/auto-data:ifind     ──┐
/auto-data:gild      ──┤
/auto-data:ricequant ──┼──→ /auto-data:align ──→ /auto-data:dq
/auto-data:wind      ──┤        (验收)            (质检)
/auto-data:mysteel   ──┤
/auto-data:gogoal    ──┘
```

- **上游**: 任一数据源 skill (ifind/gild/ricequant/wind/mysteel/gogoal) 完成后触发
- **下游**: align 通过后，建议执行 dq 做数据质量检测
- **区别于 dq**: dq 检查的是"数据本身的质量"（日历缺失、重复、趋势），align 检查的是"管线搭建是否合规"（代码/产物/文档是否满足 skill 规范）

---

## ★ AQH 实现指引 (M1.5b 后)

本 skill 在 AQH 中**优先调 quant_core 模块**, 不再用旧 AAQ 内部脚本:

```python
from quant_core.data.align import audit, audit_md_4_sections, regenerate_md_alternatives, write_report

# 1. 五方一致性审计 (registry / raw / matrix.parquet / matrix.md / CATALOG.md)
report = audit(matrix_root=".data/matrix",
               raw_root=".data/raw",
               registry_path="data/registry.yaml")

# 2. 仅校验 matrix .md 4 节齐
issues = audit_md_4_sections(matrix_root=".data/matrix")

# 3. 反向回填 4.1/4.2 cross-link (修复发散的 .md)
n_updated = regenerate_md_alternatives(matrix_root=".data/matrix")

# 4. 落地 align 报告
write_report(report, root=".data/dq_reports")
```

**审计维度** (M1.5a 已实现):

1. data/registry.yaml 声明 vs .data/raw/<cache_dir>/ 实际落地 (raw_dir_missing / raw_dir_unregistered)
2. matrix.parquet vs .md 一一对应 (missing_md / orphan_md)
3. matrix .md 4 节齐 (md_section_missing)
4. matrix 命名第 1 段 vs registry sources (matrix_unknown_source)
5. CATALOG.md 派生与现实一致 (catalog_outdated)

**修复方式**:
- raw_dir_missing → 调对应源 skill 拉数据 (ifind/gild/ricequant 等)
- missing_md → 调 matrix-build skill 重生 .md
- md_section_missing → 修对应 .md 4 节内容
- catalog_outdated → 调 quant_core.data.adapter.rebuild_catalog
- 4.1/4.2 cross-link 散乱 → 调 regenerate_md_alternatives

不再用 AAQ 旧逻辑 (本地脚本扫 pipeline 代码), align 完全由 quant_core 提供。
