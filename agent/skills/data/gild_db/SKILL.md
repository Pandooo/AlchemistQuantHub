---
name: gild_db
description: 聚源数据字典与缺口补拉规划 — 查询 .data/raw/gild/ parquet 字典与字段映射，规划缺失表补拉。
---

# gild_db — 聚源数据字典 + 缺口补拉规划

> 上游: [[../gild/SKILL.md|gild 导出搬运 skill]] · 事故档案: [[references/INCIDENTS.md|INCIDENTS.md]]

## 这个 skill 现在是什么

**字典与缺口分析，不是数据库。**

2026-09-08 曾建过一套 PostgreSQL 17 容器把 gild 全量入库（跑到 16.5 亿行 / 565 GB），
2026-09-09 用户裁定放弃 —— **同一批数据 parquet 只要 50 GB，PG 要 565 GB，11 倍**，
不值得。容器、数据卷、`build_schema.py`、`load_parquet.py` 均已删除。

**gild 原始表的唯一落点是 `.data/raw/gild/` 下的 parquet。**

## 怎么查这些 parquet

### 默认: pyarrow.dataset (零依赖, 环境里已有)

```python
import glob, datetime
import pyarrow.dataset as ds, pyarrow.compute as pc

# ★ 必须传**文件列表**, 不能传目录 —— 数据集目录下有 README.md,
#   ds.dataset("<目录>") 会把它当 parquet 读, 报 "Parquet magic bytes not found"
fs = sorted(glob.glob(".data/raw/gild/cn_eq_stock_fininfo/notes_bs/*.parquet"))
t = ds.dataset(fs, format="parquet").to_table(
    columns=["secu_code", "secu_market", "end_date", "item_name", "ending_balance"],
    filter=(pc.field("secu_market") == 81)              # 81=北交所 83=上交所 90=深交所
           & (pc.field("end_date") >= datetime.datetime(2024, 1, 1)))
print(t.num_rows, "行")          # 实测 278,252 行
df = t.to_pandas()
```

谓词下推到 parquet row-group 级, 不会把整个数据集读进内存。维表在
`.data/raw/gild/dim/<表名>/all.parquet`, 需要 JOIN 时各自 `to_table()` 后用 pandas merge。

### 要写 SQL: DuckDB (**当前未安装**, 需 `uv add duckdb`)

```python
import duckdb
duckdb.sql("""
    SELECT secu_code, end_date, item_name, ending_balance
    FROM read_parquet('.data/raw/gild/cn_eq_stock_fininfo/notes_bs/*.parquet',
                      union_by_name = true)     -- 跨年列不一致时必须加
    WHERE secu_market = 81 AND end_date >= DATE '2024-01-01'
""").df()
```

DuckDB 直接扫 parquet, **不落任何副本**, 跨数据集 JOIN 只需写多个 `read_parquet(...)`。
`*.parquet` 通配不会匹配 README.md, 所以这里可以用通配。

### 两个都要注意的坑

- 每个数据集目录下有 `{当前年+1}.parquet` 的**零行空文件**。查询无碍, 但自己写脚本
  推断 schema 时务必按 `num_rows` 取最大的文件 —— 取"最后一个文件"会读到空壳,
  把列类型推成 null/double (见 [[references/INCIDENTS.md|INCIDENTS ③]])。
- **跨年 schema 漂移是常态**: `notes_bs` 历史上出现过 28/29/30 三种列数。
  pyarrow 的 `ds.dataset(文件列表)` 会自动合并 schema; DuckDB 要显式 `union_by_name=true`。

## 目录

```
references/
├── INCIDENTS.md          入库/建表踩过的坑 (类型推断、schema 漂移、主键含 NULL)
├── _raw/dict/tables/     聚源官方数据字典 1583 张表 (23 MB, 离线可查)
│   └── <table_id>.json   {meta: {tableName, tableChiName, ...}, columns: [...]}
├── backfill_plan.json    四类缺口补拉计划 (缺失表 / 维表 / 缺失历史 / 缺失列)
└── readme/               各数据集数据说明
scripts/
├── fetch_dict.py         抓 dd.gildata.com 全库字典 → _raw/dict/
├── column_gap.py         字典字段 × parquet 实际列 → 缺列比对
├── infer_pk.py           主键实测推断 (按 parquet 实际值验唯一性)
├── make_backfill_plan.py 汇总四类缺口 → backfill_plan.json
└── merge_columns.py      列补拉产物按键 JOIN 回原 parquet (只加列不覆盖)
```

## 字典的可信度边界 (重要)

本地字典抓自 dd.gildata.com，**与用户实际连的 Oracle 实例存在版本差异**。已实证:

- 字典说 `LC_BalanceSheetPSCN` 与 `LC_STIBBalanceSheetPS` 列数一致，远端实测 **26 vs 25**
- 15 张表字典里有完整列清单，远端 `ALL_TABLES`+`ALL_VIEWS` 双查为 0（ORA-00942）

所以:
- 字典判出的问题**只作预警**，不作定论
- 字典说没问题**也不代表**远端没问题
- 唯一能定音的是远端 `ALL_TAB_COLUMNS` 实测 —— 由 `gild_export.py` 的 `capture_failure()`
  在失败时自动抓取，汇总在 [[../gild/references/remote_ddl.json|remote_ddl.json]]，
  给 [[../gild/scripts/check_column_refs.py|check_column_refs.py]] 做列引用校验。
  **远端证据越攒越多，攒到哪就能校验到哪。**

## 当前数据状态 (2026-09-09)

| | |
|---|---|
| DATASETS | 154 个 |
| 有数据 | **139 个** — 2,012 个非空 parquet / **28.9 亿行** / 50 GB |
| 无数据 | 15 个，**全部有 ORA-00942 实证**，已登记在 `gild_export.py` 的 `UNAVAILABLE_TABLES` |
| 原因不明 | **0 个** |

那 15 张表在聚源官方字典里都有完整列清单，属「**本实例缺失或未授权**」而非「聚源没有」——
可以找聚源开权限，开通后去掉 `UNAVAILABLE_TABLES` 里的登记即可恢复。
