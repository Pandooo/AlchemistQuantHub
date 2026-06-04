---
matrix_schema:
  ann_date_col: infopubldate
  biz_date_col: specialtradetime
  symbol_col: secucode
  form: OTV
  field_roles:
    ann_date: infopubldate
    biz_date: specialtradetime
    symbol: secucode
---

# cn_eq_stock_st — A 股 ST/退市历史

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]
> 下游 matrix: [[matrix/gild_cn_eq_stock_st_specialtradetype|specialtradetype]]

A 股上市公司被特别处理 / 撤销特别处理 / 退市整理等事件流, 每行一只股票一次状态变更事件. 来源聚源 LC_SpecialTrade (Type B 跨市场表, 已含科创板 InnerCode).

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | LC_SpecialTrade (table_id=289, 证券特别处理) |
| 导出脚本 | gild_export.py (key=st_history, type=snapshot) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 沪深 A 股 (SecuCategory=1, SecuMarket IN 83/90), 含科创板 (实际 688* 行数=0, 科创板无 ST 制度) |
| 时间 | 1998-04-28 至今 |
| 频率 | 事件触发 (不定时, 随临时公告) |

## 3. 数据组织形式

OTV (Object x 变更日 x Value) — 事件流, 非状态快照. Object=secucode, Time=specialtradetime (实施日期), Value=事件类型 + 变更后简称 + 说明. 消费方需排序后按事件类型推导"任意时点是否处于 ST 状态".

## 4. 目录结构

    cn_eq_stock_st/
    ├── all.parquet         # 全量快照 (3,793 行, 10 列, 375 KB)
    └── README.md

## 5. 主键与唯一性

业务主键: `(secucode, specialtradetime, specialtradetype)`

全量 3,793 行 0 重复. 不可按 (secucode, specialtradetime) 去重, 同一日可能同时发生多个类型事件.

## 6. 注意事项

1. 事件流不是状态快照 — "X 股票在 T 日是否 ST" 需排序后取最近一次事件类型推导, 不能直接筛 special_trade_type_name=='ST'
2. specialtradereason 列全 NULL (官方 value_rate=0.0%), 原因只能依赖 specialtradeexplain
3. secuabbr (SecuMain 当前简称) 与 securityabbr (事件变更后简称) 语义不同, 注意区分
4. 北交所未覆盖 (SecuMarket IN 83/90 不含北交所=89)
5. 类型 7 ("撤消*ST并实行ST") / 类型 8 ("ST变为*ST") 是组合事件, 不能简单二分"进入/撤销"
6. PIT 因子应用 infopubldate (公告日), 非 specialtradetime (实施日)
7. PT 类型 (3/4) 共 37 条, 全部 1999-2001 早期数据, PT 制度 2002 年废止
8. SpecialTradeType 完整枚举 1-15, 详见 FIELD_INDEX.md
9. 同日多事件可能存在, 主键须含 specialtradetype 才唯一
10. 类型 10/11 (高风险警示) 仅各 2 条, 极稀疏

## 7. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | 3,793 |
| 列数 | 10 |
| 文件大小 | ~375 KB |
| 交易所分布 | SZ 2,084 / SH 1,709 |
| 年度峰值 | 2025 年 289 行, 4-5 月集中 |
| 类型分布 (top3) | *ST 942 / ST 557 / 撤销*ST 543 |

## 3. 字段表 (本地 vs 官方)

> 列顺序按本地 parquet, 备注引用 §10 [注 N]. 官方 11 列全部为业务/元数据列, 无分组占位.

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `SecuMain.SecuCode` | `secucode` | str (varchar2(10)) | FALSE | 证券代码 | JOIN SecuMain, 仅留 SecuCategory=1 (A股) + SecuMarket∈(83,90) | YES |
| `SecuMain.SecuAbbr` | `secuabbr` | str (varchar2(20)) | FALSE | 证券当前简称 | SecuMain 当前简称 (每只股票稳定一个值, 与事件无关; 区别于 `securityabbr`) | YES |
| `SecuMain.SecuMarket` (decoded) | `exchange` | str | FALSE | 交易所 | 83→SH / 90→SZ, 本地 CASE 翻译; 抽样: SZ=2084 / SH=1709 / 688\*=0 | YES |
| `InfoPublDate` | `infopubldate` | datetime64[us] | FALSE | 信息发布日期 | 公告日, PIT 切片必用 (≤ specialtradetime) | YES |
| `SecurityAbbr` | `securityabbr` | str (varchar2(100)) | TRUE | 证券简称 | 本次事件**变更后的简称** (如 ST 后变成 "ST 国农", 撤销后变成 "国农科技"); 与 `secuabbr` 字段语义不同 | YES |
| `SpecialTradeType` | `specialtradetype` | int64 (number(10)) | FALSE | 特别处理 (或撤销) 类别 | [注 1] LB=1185, 1\~15 完整枚举见 §10 注 1; 抽样全 NOT NULL | YES |
| `CT_SystemConst.MS` (LB=1185) | `special_trade_type_name` | str | TRUE | 类型名称 | LEFT JOIN 派生中文, 跟随 `specialtradetype`; 抽样全部解码成功 | YES |
| `SpecialTradeTime` | `specialtradetime` | datetime64[us] | TRUE | 特别处理 (或撤销) 实施日期 | 业务事件日, PK 组成; 抽样 1998-04-28 → 2026-05-14, NULL 率 0% | YES |
| `SpecialTradeExplain` | `specialtradeexplain` | str (varchar2(400)) | TRUE | 特别处理 (或撤销) 事项描述 | 长文本, 官方 value_rate=99.08%, 本地 NULL 率 0.42% (16/3793); 最长 258 字符 | YES |
| `SpecialTradeReason` | `specialtradereason` | str (varchar2(255)) | TRUE | 特别处理原因 | 官方 value_rate=0.0%, 本地 **全 NULL** — 与官方一致, 该列在主表实际未启用, 推荐忽略 | YES |
| `ID` | — | number(19) | FALSE | ID | 主键 ID, 业务无用 | NO |
| `InnerCode` | — | number(10) | FALSE | 证券内部编码 | [注 2] JOIN SecuMain, 转 SecuCode + exchange 后丢弃 | NO |
| `InsertTime` | — | date | TRUE | 发布时间 | 落地时间元数据, 不导出 | NO |
| `XGRQ` | — | date | FALSE | 更新时间 | 行更新时间元数据, 不导出 | NO |
| `JSID` | — | number(19) | FALSE | JSID | 聚源内部 ID, 不导出 | NO |

字段统计:
- 官方 `LC_SpecialTrade` 列: **11**
- 本地落盘列: **10** (8 来自 LC_SpecialTrade + 1 来自 SecuMain (SecuCode / SecuAbbr) + 1 来自 SecuMarket CASE + 1 来自 CT_SystemConst.MS LB=1185)
- 缺列 (官方有, 本地未导出): **5** (`ID, InnerCode, InsertTime, XGRQ, JSID`)
- 派生列 (本地有, 官方无, 来自 JOIN): **3** (`secucode, secuabbr, exchange, special_trade_type_name` — 实际 4 列, `secuabbr` 来自 SecuMain 当前简称)


## 10. 备注 (官方 [注 1] ~ [注 2])

| 编号 | 字段 | 说明 |
|---|---|---|
| 注 1 | `SpecialTradeType` | 特别处理 (或撤销) 类别, 关联 `CT_SystemConst.DM` (LB=1185) 取 MS 中文. **完整枚举 (1\~15) — 抽样 3,793 行全部命中**: <br/> • **1 = ST** (557 条) — 特别处理, 财务状况异常 (连续亏损/净资产低于面值等), 日涨跌幅 5% <br/> • **2 = 撤销 ST** (454 条) — 撤销特别处理, 恢复正常交易 <br/> • **3 = PT** (21 条, 已废止) — 特别转让 (Particular Transfer), 1999\~2001 期间针对暂停上市股票的过渡机制, 每周五交易, 2002 年废止 <br/> • **4 = 撤销 PT** (16 条, 已废止) — 撤销特别转让 <br/> • **5 = \*ST** (942 条) — 退市风险警示, 连续两年亏损或其他重大风险, 日涨跌幅 5% <br/> • **6 = 撤销 \*ST** (543 条) — 撤销退市风险警示, 恢复正常交易 <br/> • **7 = 撤消 \*ST 并实行 ST** (454 条) — 组合事件: 同日撤销退市风险但保留特别处理 (财务好转但未完全恢复) <br/> • **8 = 从 ST 变为 \*ST** (415 条) — 组合事件: 风险升级 (ST → \*ST) <br/> • **9 = 退市整理期** (137 条) — 进入 30 个交易日退市整理期, 摘牌前最后阶段, 日涨跌幅 10% (前 5 个交易日不限涨跌幅) <br/> • **10 = 高风险警示** (2 条, 极稀疏) — 风险警示板专属标识 (沪市 2013\~2020 间使用过) <br/> • **11 = 撤销高风险警示** (2 条, 极稀疏) — 与 10 配对 <br/> • **12 = 叠加 ST** (141 条) — 在现有 ST/\*ST 状态上叠加另一类型特别处理 (多重风险) <br/> • **13 = 撤销叠加 ST** (6 条) — 撤销 12 <br/> • **14 = 叠加 \*ST** (64 条) — 在现有特别处理上叠加退市风险 <br/> • **15 = 撤销叠加 \*ST** (39 条) — 撤销 14 |
| 注 2 | `InnerCode` | 证券内部编码, 关联 `SecuMain.InnerCode` 取 SecuCode/SecuAbbr/SecuMarket; 本地 JOIN 后丢弃, 仅留派生 secucode + secuabbr + exchange |

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是事件/区间型数据。转日频 matrix 时必须按业务生效日做 merge-asof 或区间展开，并保留显式退出/失效状态；禁止用普通 reindex().ffill() 改变事件语义。
