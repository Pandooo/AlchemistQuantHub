---
matrix_schema:
  ann_date_col: indate
  biz_date_col: indate
  symbol_col: stockcode
  form: OOTV
  object1_col: indexcode
  object2_col: stockcode
  start_date_col: indate
  end_date_col: outdate
  visibility_semantics: effective_date_assumed_no_separate_announcement_date
  state_semantics: interval_membership_state
  missing_semantics: explicit_absent_after_interval_expand
  field_roles:
    ann_date: indate
    biz_date: indate
    symbol: stockcode
    object1: indexcode
    object2: stockcode
    start_date: indate
    end_date: outdate
---

# hk_eq_index_members — 港股指数成份进出

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

港股发布的主要指数 (恒生/恒生综指/恒生国企/恒生 AH 股等) 与其成分股的全部历史进出记录。支持港股 + A 股跨市场成分 (恒生 AH 股 A 指数等)。

## 时间语义

- `ann_date`: `indate`。raw 未导出独立公告/发布日期, 当前以区间生效日近似可见日。
- `biz_date`: `indate`。该字段同时表示状态区间起点；区间终点为 `outdate`。
- 下游 matrix metadata 必须保留 `visibility_semantics=effective_date_assumed_no_separate_announcement_date`; 如未来补到真实公告日, 需要重建对应 matrix。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | `HK_IndexComponent` (table_id=724) + `HK_SecuMain` + `SecuMain` (双 LEFT JOIN) |
| 导出脚本 | gild_export.py (key=hk_index_members) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 港股指数 772 个, 成分股含 HK/SH/SZ 三市场 |
| 时间 | indate 1964-07-31 ~ 2026-05-18 (区间式, 非时间序列) |
| 频率 | 区间式快照 (事件触发) |

## 3. 数据组织形式

**OOTV (区间式成员关系)** — 指数 (indexcode) × 成分股 (stockcode) × 时间区间 [indate, outdate)。outdate NULL 表示当前仍在指数。

## 4. 主键与唯一性

业务主键: `(indexcode, stockcode, indate)` — 无重复。

## 5. 注意事项

1. `flag` 取值为 {0, 1}, 与 A 股 `cn_eq_index_members` 的 {1, 2} 不同; 跨市场统一用 `outdate IS NULL` 判断当前成分
2. 约 43% 行为非港股成分 (SH/SZ/OTHER), 纯港股研究按 `stockexchange == 'HK'` 过滤
3. 不含权重, 权重需另接 `HK_IndexCPsWeight`
4. flag 与 outdate 存在少量边界不一致 (调仓窗口瞬时状态), 以 `outdate IS NULL` 为准

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | 161,148 |
| 列数 | 8 |
| 指数数 | 772 |
| 成分股数 | 3,767 |

## 字段定义

> 列: `列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出`
> 备注列保留官方 `[注N]` 编号 + 完整中文枚举映射 (单元格内换行用 `<br>`).
> 本地列名全部 lower-case, 由 pandas 读 Oracle 后转小写得到.

### Group: HK_SecuMain idx_hk / SecuMain idx_cn 列 (指数, COALESCE)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| SecuCode | indexcode | varchar2(10) | True | 证券代码 | `COALESCE(idx_hk.SecuCode, idx_cn.SecuCode)`; 港股指数主要来自 HK_SecuMain, 少量落在 SecuMain (如部分 A 股回流指数), 以"港股发布机构主指数"代码字面值出现 | ✅ |
| SecuAbbr | indexabbr | varchar2(20) | True | 证券简称 | `COALESCE(idx_hk.SecuAbbr, idx_cn.SecuAbbr)` | ✅ |

### Group: HK_SecuMain stk_hk / SecuMain stk_cn 列 (成分股, COALESCE)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| SecuCode | stockcode | varchar2(10) | True | 证券代码 | `COALESCE(stk_hk.SecuCode, stk_cn.SecuCode)`; 港股 5 位代码 (含前导 0) / A 股 6 位代码 | ✅ |
| SecuAbbr | stockabbr | varchar2(20) | True | 证券简称 | `COALESCE(stk_hk.SecuAbbr, stk_cn.SecuAbbr)` | ✅ |
| (派生) | stockexchange | varchar2(5) | False | 交易所 | SQL 派生: `CASE WHEN stk_hk.InnerCode IS NOT NULL THEN 'HK' WHEN stk_cn.SecuMarket=83 THEN 'SH' WHEN stk_cn.SecuMarket=90 THEN 'SZ' ELSE 'OTHER' END`; 本地分布: HK 91,327 / SH 37,570 / SZ 32,096 / OTHER 155 | ✅ |

### Group: HK_IndexComponent 列 (ic.*)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| ID | — | number(19) | False | ID | 表主键, 不参与业务关联; SQL 未 SELECT | ❌ |
| IndexInnerCode | (内部) → indexcode | number(10) | False | 指数内部编码 | [注1] 与 SecuMain.InnerCode 关联得指数代码/简称; 本地通过双 LEFT JOIN + COALESCE (HK_SecuMain / SecuMain) 解析为 `indexcode` / `indexabbr`, 原始 InnerCode 未保留 | ❌ (派生为 indexcode) |
| SecuInnerCode | (内部) → stockcode | number(10) | False | 证券内部编码 | [注2] 按值域分流: `0 < SecuInnerCode <= 1000000` → SecuMain.InnerCode (A 股); `1000000 < … <= 2000000` → HK_SecuMain.InnerCode (港股); `7000000 < … <= 10000000` → US_SecuMain.InnerCode (美股, 本表未 JOIN, 落 OTHER). 本地通过双 LEFT JOIN + COALESCE 解析为 `stockcode` / `stockabbr` / `stockexchange` | ❌ (派生为 stockcode) |
| InDate | indate | date | True | 入选日期 | 官方 value_rate 100%; 本地全列非空 | ✅ |
| OutDate | outdate | date | True | 剔除日期 | 官方 value_rate 42.21%; 本地 92,695 行 NULL (57.52%, 表示当前仍是成份股) | ✅ |
| Flag | flag | number(10) | False | 成份标志 | [注3] 该字段固定常量: **1-是 (即当前成份), 0-否 (即已剔除)**. 本地分布: flag=1 共 92,695 行 (57.52%), flag=0 共 68,453 行 (42.48%) | ✅ |
| UpdateTime | — | date | False | 更新时间 | ic.UpdateTime 未 SELECT, 跑批刷新时间以 parquet 文件 mtime 为准 | ❌ |
| JSID | — | number(19) | False | JSID | 内部记录序列, SQL 未 SELECT | ❌ |

### 字段对齐汇总

- HK_IndexComponent 官方 8 列 → 本地导出 3 列 (`indate`, `outdate`, `flag`); ID / JSID / UpdateTime 跳过 (运维信息), IndexInnerCode / SecuInnerCode 通过 JOIN 派生为更可读的代码/简称/交易所
- HK_SecuMain 官方 23 列 + SecuMain 官方 20 列 → 本表仅按需各取 2×2 = 4 列 (`SecuCode`, `SecuAbbr` × 指数 / 股票, 经 COALESCE 合并) + 1 列派生 `stockexchange`
- 合计 8 列, 与 parquet `shape[1]` 完全一致

## 备注汇总

| 注号 | 字段 | 关联表/常量库 | 摘要 |
|---|---|---|---|
| 注1 | IndexInnerCode | SecuMain.InnerCode (官方) / 实操 HK_SecuMain.InnerCode COALESCE SecuMain.InnerCode | 取指数代码、简称 (本地已 COALESCE JOIN 为 indexcode / indexabbr) |
| 注2 | SecuInnerCode | SecuMain (<=1000000) / HK_SecuMain (1000000~2000000) / US_SecuMain (7000000~10000000) .InnerCode | 按数值范围分流; 本表 SQL JOIN 前两类 (A 股 + 港股) 主表; 美股 InnerCode 不 JOIN 时 COALESCE 会得 NULL 被 WHERE 过滤掉 |
| 注3 | Flag | 固定常量 (无关联表) | 1-是 / 0-否 |

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是指数 x 成分股 x [indate,outdate) 的 OOTV 区间成员关系。转 matrix 时必须先还原事件日完整成员状态；每个退出事件要显式落成 0/NaN，禁止 sparse pivot 后列级 ffill。
