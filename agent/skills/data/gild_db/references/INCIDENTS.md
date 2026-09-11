# gild_db 入库事故档案

> 导航: [[../SKILL.md|← gild_db skill]] · 上游 [[../../gild/SKILL.md|gild 导出 skill]]

## ⓪ 关系库方案本身被推翻 (2026-09-09 用户裁定)

先说结论: **下面 ①-⑤ 记录的坑，是在一条已经废弃的路上踩的。**
2026-09-08 建了 PostgreSQL 17 容器把 gild 全量入库，跑了 3 小时 20 分到 16.5 亿行时
被机器重启打断; 复查发现:

| | parquet | PostgreSQL |
|---|---|---|
| 同一批 gild 数据 | **50 GB** | **565 GB** (未跑完) |

**11 倍膨胀**。用户裁定放弃关系库，回到 parquet + DuckDB/pyarrow 直查 ——
SQL 能力一样有，存储零额外开销。容器、573 GB 数据卷、`build_schema.py`、
`load_parquet.py` 均已删除。

**教训**: 「要能 SQL 查询」不等于「要入关系库」。列式文件 + 向量化查询引擎
(DuckDB / pyarrow) 在只读分析场景下是更合适的形态 —— 这个选型问题本该在
建库**之前**用一次体积估算就排除掉，而不是跑到 565 GB 才发现。

保留 ①-⑤ 是因为它们记录的是**数据本身的性质**(类型推断、schema 漂移、
空文件、主键含 NULL)，换成任何引擎都还会遇到，不是 PG 特有的。

---

每条对应一次真实事故，写下来是为了让 `build_schema.py` / `load_parquet.py` 的
校验规则有据可查 —— 规则删掉之前先看这里为什么加。

---

## ① 字典类型不是无条件优先 (2026-09-08)

**现象**: `cn_eq_index_weight` 全部 25 个年份文件 COPY 失败:
`invalid input syntax for type bigint: "H11030"` / `"CCX11491"`。

**根因**: `build_schema.py` 的类型来源优先级写的是「字典 > parquet 兜底」，被实现成了
**无条件**优先。但字典描述的是**源表**列 —— `LC_IndexComponentsWeight.IndexCode`
确实是 NUMBER 型内部编码；而 parquet 是 **JOIN 后的宽表**，导出 SQL 把这列解码成了
指数代码字符串（`H11030` 是中证指数代码）。列语义一被 JOIN 换掉，字典类型就不再成立。

**修法**: `_reconcile()` —— 字典给方向，**parquet 的物理类型有一票否决权**:

| parquet 实际 | 字典说 | 结论 |
|---|---|---|
| string | 数值/时间 | → `text`（除非全是数字字面量，见 ②） |
| double | integer/bigint | → `numeric`（pandas 整数列含 NaN 会变 float，写出 `"7.0"`） |
| timestamp | 数值/文本 | → `timestamp` |
| int64 | 时间 | → `bigint`（日期被存成 `20240131` 这类整数） |

全库实测触发 **165 处**，其中 3 处是会直接让 COPY 失败的字符串错配
（`cn_eq_index_weight.indexcode` / `cn_eq_index_capflow_1d.index_code` /
`cn_fund_bond_portfolio_detail.bond_code`），其余 162 处是整数列含 NaN。

## ② 「数字的字符串」不算错配 (2026-09-08)

**现象**: 修完 ① 后，`cn_eq_stock_forecast` 的 `evaluefloor` 等 6 列被降级成 `text`。

**根因**: 该数据集 31 个文件里 **只有 2015 一个** 的这列是 string，值形如
`'15850000.0'` —— 纯数字的字符串形式；其余 19 个文件是 double、11 个是 null。
`dataset_schema()` 取「最宽类型」时 string 胜出，于是整列被判为字符串。

**修法**: `_all_numeric_strings()` 采样 —— 取值全是数字字面量的列**保留字典的数值类型**，
PG 的 `COPY` 会自己把 `'15850000.0'` 解析进 numeric 列。降级面从 9 处收敛到 3 处。

**性能坑**: 采样一开始对**所有**字符串列做，会把 `cn_eq_stock_consensus`（1.42 亿行）
整列读进内存，建 schema 从 12 秒变成跑不完。收窄为「字典说数值 **且** parquet 是字符串」
的歧义列后回到 **11.7 秒**。代码/名称类字符串列字典本就是 VARCHAR2，无歧义，不必采样。

## ③ 空 parquet 会污染 schema 推断 (2026-09-08)

**现象**: `secu_code` 被建成 `double precision`；`infer_pk.py` 误判 14 个主键失效。

**根因**: 四个脚本都取「最后一个文件」推断 schema，而那是 `{当前年+1}.parquet` ——
本地共 **423 个零行 parquet**。零行文件的列会被 pyarrow 推成 `null` 类型。

**修法**: 一律按 `num_rows` 取最大的文件；`dataset_schema()` 改为扫**全量**文件取列并集。

## ④ 跨年 schema 漂移是常态，不是异常 (2026-09-08)

`cn_eq_stock_fininfo/notes_bs` 跨年有 **28 / 29 / 30** 三种列数（`ifadjusted` 等只在部分年份存在）。
只读单个文件建表，其余年份会报 `UndefinedColumn` / `InvalidTextRepresentation` / `NotNullViolation`。
故 `dataset_schema()` 必须扫全量文件取**列并集 + 最宽类型**。

## ⑤ 主键含 NULL 就不要建 PK (2026-09-08)

`NotNullViolation` 失败源于按 `merge_key` 建了 PK，而该列实际含 NULL。
`build_schema.py` 用 parquet row-group statistics 的 `null_count` 预检，含 NULL 就跳过建 PK
并打印原因 —— 建了 COPY 会整表失败，不建只是少个约束。

> 这些重复是源表真实重复（`index_weight` 110 万行）还是维度没找全，属待查项，
> 不应靠「硬建 PK」掩盖。

---

## 本轮失败面收敛记录

首轮入库 1387 个文件，失败 **86 个**，全部落在 6 张表:

| 表 | 失败类型 | 由哪条规则修 |
|---|---|---|
| `cn_eq_index_weight` | InvalidTextRepresentation ×25 | ① |
| `cn_eq_stock_fininfo_notes_bs` | NotNull ×18 / Undefined ×7 / InvalidText ×1 | ④⑤ |
| `cn_fund_portfolio` | NotNullViolation ×12 | ⑤ |
| `cn_fund_bond_portfolio_detail` | InvalidTextRepresentation ×11 | ① |
| `cn_eq_stock_fininfo_notes_is` | Undefined ×7 / InvalidText ×1 | ④ |
| `cn_eq_stock_fininfo_notes_intangible_assets` | InvalidTextRepresentation ×4 | ① |

其余表零失败。重建流程: DROP → 按新 schema 重建 → 清 `gild._load_log` 对应记录 → `--only <key>` 重载。
注意 `--only` 认的是 **DATASETS key**（`notes_bs`），不是 PG 表名（`cn_eq_stock_fininfo_notes_bs`）。
