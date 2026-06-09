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

# cn_eq_index_members — 指数成分股进出记录

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

主指数与 A 股成分股的全部历史进出关系 (区间式), 覆盖 6,298 个指数 x 5,521 只 A 股。

## 时间语义

- `ann_date`: `indate`。raw 未导出独立公告/发布日期, 当前以区间生效日近似可见日。
- `biz_date`: `indate`。该字段同时表示状态区间起点；区间终点为 `outdate`。
- 下游 matrix metadata 必须保留 `visibility_semantics=effective_date_assumed_no_separate_announcement_date`; 如未来补到真实公告日, 需要重建对应 matrix。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | LC_IndexComponent (table_id=251) |
| 导出脚本 | gild_export.py (key=index_members) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股成分股 (SH/SZ), 指数侧不限 (含中证/上证/深证/国证/申万等全发布机构) |
| 时间 | 1989 ~ 至今 (区间式, 非时间序列) |
| 频率 | 区间快照 (行数随调仓事件累积) |

## 3. 数据组织形式

OOTV (指数 x 成分股 x [indate, outdate) 区间) — 半开区间, outdate=NULL 表示当前仍在指数。取任意日 t 的成分: indate <= t AND (outdate IS NULL OR outdate > t)。

## 5. 主键与唯一性

业务主键: `(indexcode, stockcode, indate)` — 2,480,446 行无重复。

## 6. 注意事项

1. flag: 1=当前成份, 0=已剔除 (旧文档 flag=2 为误写)
2. 仅 A 股成分股 — 港股通/北交所/债券成分不在本表
3. 不收录衍生指数 — 全收益/净收益指数需通过 LC_IndexBasicInfo.RelaMainCode 回溯主指数后查本表
4. 区间式, 非时点快照 — 不能简单 groupby 或 df[df.trade_date==t]

## 7. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | 2,480,446 |
| 列数 | 8 |

## 字段定义

> 列: `列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出`
> 备注列保留官方 `[注N]` 编号 + 完整中文枚举映射 (单元格内换行用 `<br>`).
> 本地列名全部 lower-case, 由 pandas 读 Oracle 后转小写得到.

### Group: SecuMain idx 列 (指数, idx.*)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| SecuCode | indexcode | varchar2(30) | True | 证券代码 | idx.SecuCode 直出, 指数 6 位代码 (含 0 / 3 / 8 / 9 / H 前缀的所有发布机构指数) | ✅ |
| SecuAbbr | indexabbr | varchar2(100) | True | 证券简称 | idx.SecuAbbr 直出 | ✅ |

### Group: SecuMain stk 列 (成分股, stk.*)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| SecuCode | stockcode | varchar2(30) | True | 证券代码 | stk.SecuCode 直出, A 股 6 位代码 | ✅ |
| SecuAbbr | stockabbr | varchar2(100) | True | 证券简称 | stk.SecuAbbr 直出 | ✅ |
| (派生) | stockexchange | varchar2(5) | False | 交易所 | SQL 派生: `CASE stk.SecuMarket WHEN 83 THEN 'SH' WHEN 90 THEN 'SZ' ELSE 'OTHER' END`; SQL WHERE 已限定 `stk.SecuMarket IN (83, 90)`, 因此实际取值仅 `SH` / `SZ` (无 OTHER) | ✅ |

### Group: LC_IndexComponent 列 (ic.*)

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| ID | — | number(19) | False | ID | 表主键, 不参与业务关联; SQL 未 SELECT | ❌ |
| IndexInnerCode | (内部) → indexcode | number(10) | False | 指数内部编码 | [注1] 与 SecuMain.InnerCode 关联得指数代码/简称; 本地通过 JOIN 解析为 `indexcode` / `indexabbr`, 原始 InnerCode 未保留 | ❌ (派生为 indexcode) |
| SecuInnerCode | (内部) → stockcode | number(10) | False | 证券内部编码 | [注2] 多分支关联: 0<SecuInnerCode<=1000000 → SecuMain.InnerCode; 1000000<…<=2000000 → HK_SecuMain.InnerCode; 7000000<…<=10000000 → US_SecuMain.InnerCode; 其余 → FM_AMACProduct.InnerCode. 本表 SQL 仅 JOIN SecuMain (A 股), 通过 `stk.SecuCategory=1 AND stk.SecuMarket IN (83,90)` 隐式只保留 A 股范围内的 InnerCode | ❌ (派生为 stockcode) |
| SecuMarket | (内部, 见 stockexchange) | number(10) | True | 成份股市场代码 | [注3] 与 CT_SystemConst (LB=201) 关联; 完整枚举见官方字典 251 (约 100+ 市场代码: 10-上海期货, 18-北交所, 72-港交所, 78-NYSE, 83-上交所, 90-深交所, ...). 本表 ic.SecuMarket 经 WHERE 过滤后等价于 `stk.SecuMarket`, SQL 派生为 `stockexchange` (SH/SZ); 原始数值未保留 | ❌ (派生为 stockexchange) |
| InDate | indate | date | True | 入选日期 | value_rate 100% | ✅ |
| OutDate | outdate | date | True | 剔除日期 | value_rate 67.56%, NULL 表示当前仍是成份股 | ✅ |
| Flag | flag | number(10) | False | 成份标志 | [注4] 该字段固定常量: **1-是 (即当前成份), 0-否 (即已剔除)**. 本地分布: flag=1 共 931,333 行 (37.55%, 与 outdate IS NULL 对应), flag=0 共 1,549,113 行 (62.45%, 与 outdate IS NOT NULL 对应) | ✅ |
| XGRQ | — | date | False | 更新时间 | ic.XGRQ 未 SELECT, 跑批刷新时间以 parquet 文件 mtime 为准 | ❌ |
| JSID | — | number(19) | False | JSID | 内部记录序列, SQL 未 SELECT | ❌ |

### 字段对齐汇总

- LC_IndexComponent 官方 9 列 → 本地导出 3 列 (`indate`, `outdate`, `flag`); ID / JSID / XGRQ 跳过 (运维信息), IndexInnerCode / SecuInnerCode / SecuMarket 通过 JOIN 派生为更可读的代码/简称/交易所
- SecuMain 官方 20 列 → 本表仅按需取 2×2 = 4 列 (`SecuCode`, `SecuAbbr` × 指数 / 股票) + 1 列派生 `stockexchange`
- 合计 8 列, 与 parquet `shape[1]` 完全一致

## 备注汇总

| 注号 | 字段 | 关联表/常量库 | 摘要 |
|---|---|---|---|
| 注1 | IndexInnerCode | SecuMain.InnerCode | 取指数代码、简称 (本地已 JOIN 为 indexcode / indexabbr) |
| 注2 | SecuInnerCode | SecuMain / HK_SecuMain / US_SecuMain / FM_AMACProduct .InnerCode | 按数值范围分流; 本表 SQL 锁 A 股 → 隐式走 SecuMain |
| 注3 | ic.SecuMarket | CT_SystemConst (LB=201) | 成份股市场代码枚举 (100+ 项); 本地经 WHERE 锁 SH/SZ 后派生为 stockexchange |
| 注4 | Flag | 固定常量 (无关联表) | 1-是 / 0-否 |

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是指数 x 成分股 x [indate,outdate) 的 OOTV 区间成员关系。转 matrix 时必须先还原事件日完整成员状态；每个退出事件要显式落成 0/NaN，禁止 sparse pivot 后列级 ffill。
