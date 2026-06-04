---
matrix_schema:
  symbol_col: fundcode
  form: OOTV
  ann_date_col: accessiondate
  biz_date_col: accessiondate
  object1_col: fundcode
  object2_col: personalcode
  start_date_col: accessiondate
  end_date_col: dimissiondate
  visibility_semantics: effective_date_assumed_no_separate_announcement_date
  state_semantics: interval_role_state
  missing_semantics: explicit_absent_after_interval_expand
  field_roles:
    ann_date: accessiondate
    biz_date: accessiondate
    symbol: fundcode
    object1: fundcode
    object2: personalcode
    start_date: accessiondate
    end_date: dimissiondate
---

# cn_fund_manager — 公募基金经理任职记录

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

历任基金经理/基金经理助理的任职区间、任职天数、任期净值增长率, 事件型区间快照 (非每日状态表).

## 时间语义

- `ann_date`: `accessiondate`。raw 未导出独立公告/发布日期, 当前以区间生效日近似可见日。
- `biz_date`: `accessiondate`。该字段同时表示状态区间起点；区间终点为 `dimissiondate`。
- 下游 matrix metadata 必须保留 `visibility_semantics=effective_date_assumed_no_separate_announcement_date`; 如未来补到真实公告日, 需要重建对应 matrix。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | MF_FundManagerNew (table_id=1125) |
| 导出脚本 | gild_export.py (key=fund_manager) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股公募基金 (SecuCategory=8) |
| 时间 | accessiondate 2001-09 ~ 2026-05; dimissiondate 2002-03 ~ 2026-05 |
| 频率 | 事件型 (非定频, 基金公告驱动) |

## 3. 数据组织形式

**OOTV (Object x Object x Time x Value)** — 双对象 (基金 x 经理) x 任职区间 [accessiondate, dimissiondate]. 一行 = 一段任职区间.

## 4. 主键与唯一性

业务主键: `(fundcode, personalcode, accessiondate)` — 同一经理可多次任职同一基金.

## 5. 注意事项

1. 快照覆盖非时间序列, 需"某日在任经理"请用 accessiondate/dimissiondate 自行构造
2. incumbent 是导出时刻快照, 历史在任判断必须用日期区间
3. serialnumber 覆盖率仅 ~41%, 不可作可靠排序基准
4. dimissiondate 可超过导出日 (含未来计划离任日)
5. MF_PersonalInfo 未接入, 仅有 personalcode + name

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | 81,957 |
| 列数 | 12 |
| 唯一基金数 | 31,691 |
| 唯一经理数 | 7,032 |
| 在任记录数 | 36,192 |

## 字段定义

官方共 16 列, 本地导出 12 列 (跳过 `ID / InfoPublDate / InfoSource / UpdateTime / JSID`, `InnerCode` 已通过 JOIN 转换为 `fundcode / fundabbr`)。

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `ID` | — | number(19) | N | ID | 内部主键 | ✗ |
| `InnerCode` | — (JOIN) | number(10) | N | 基金内部编码 | [注 1] 关联 `SecuMain.InnerCode`, 本地 JOIN 后落 `fundcode / fundabbr`, 不直接导出 | ✗ |
| — | `fundcode` | str (派生) | N | 基金代码 | `SecuMain.SecuCode`, 6 位数字 (`SecuCategory=8` 公募基金) | ✓ |
| — | `fundabbr` | str (派生) | N | 基金简称 | `SecuMain.SecuAbbr` | ✓ |
| `InfoPublDate` | — | date | Y | 信息发布日期 | 公告披露日 (本地未导出) | ✗ |
| `InfoSource` | — | varchar2(100) | Y | 信息来源 | 公告来源描述 (本地未导出) | ✗ |
| `PersonalCode` | `personalcode` | number(19) | N | 所属人员代码 | [注 2] 关联 `MF_PersonalInfo.PersonalCode` 取经理基本资料 | ✓ |
| `Name` | `name` | varchar2(30) | Y | 姓名 | 经理姓名 | ✓ |
| `PostName` | `postname` | number(10) | Y | 职位名称 | [注 3] `CT_SystemConst.DM (LB=1209)`: `1=基金经理`, `2=基金经理助理`; 本地观测 1=77,319 / 2=4,638 | ✓ |
| `Incumbent` | `incumbent` | number(3) | Y | 在任与否 | [注 4] `1=在任`, `0=离任`; 截至导出时刻的状态快照 | ✓ |
| `AccessionDate` | `accessiondate` | date | N | 到任日期 | [注 5] 未成立基金 = 首次公告 `InfoPublDate`; 成立后更新为产品成立日 | ✓ |
| `DimissionDate` | `dimissiondate` | date | Y | 离职日期 | 离任日期, `NaT` 表示在任至今 (本地 `incumbent=1` 时约 44% 为 NaT) | ✓ |
| `SerialNumber` | `serialnumber` | float64 | Y | 序号 | 经理在该基金中的排序编号 (官方 value_rate=41.34%, 本地 `~58%` 缺失为 NaN, dtype float) | ✓ |
| `ManagementTime` | `managementtime` | float64 | Y | 任职天数 | 截至 `dimissiondate` 或当前的任职天数 (本地观测 0 ~ 8,028; 中位数 694) | ✓ |
| `Performance` | `performance` | float64 | Y | 任职期间基金净值增长率 | [注 6] 复权净值对数收益率, 小数表示 (e.g. `0.1355 = +13.55%`); 本地观测 −0.78 ~ +19.33 | ✓ |
| `Notes` | `notes` | str | Y | 备注说明 | 公告变动文本, 形如 "YYYY-MM-DD 公告: 不再任 / 转任 / 增聘…" 多事件用 `；` 分隔 | ✓ |
| `UpdateTime` | — | date | N | 更新日期 | 源端行更新时间 (本地未导出) | ✗ |
| `JSID` | — | number(19) | N | JSID | 内部序列 (本地未导出) | ✗ |

## 备注汇总

| 编号 | 字段 | 内容 |
|---|---|---|
| 注 1 | `InnerCode` | 基金内部编码 (InnerCode): 与"证券主表 (SecuMain)"中的"证券内部编码 (InnerCode)"关联, 得到基金的交易代码、简称等. |
| 注 2 | `PersonalCode` | 所属人员代码 (PersonalCode): 与"公募基金经理基本资料 (MF_PersonalInfo)"中的"所属人员编码 (PersonalCode)"关联, 得到基金经理的基本资料. |
| 注 3 | `PostName` | 职位名称 (PostName): 与 `CT_SystemConst.DM` 字段关联, 令 `LB=1209`, 得到职位名称的具体描述: `1=基金经理`, `2=基金经理助理`. |
| 注 4 | `Incumbent` | 在任与否 (Incumbent): 该字段固定以下常量: `1=在任`, `0=离任`. |
| 注 5 | `AccessionDate` | 到任日期 (AccessionDate): 未成立基金, 指首次公告的信息发布日期; 后续产品成立后, 会更新为产品成立日. |
| 注 6 | `Performance` | 任职期间基金净值增长率 (Performance): 计算公式 = 任职区间尾日基金复权净值 / 任职区间首日基金复权净值 − 1. 针对已经离任的基金经理, 任职区间尾日的复权净值指的是离任日期前 (不包含) 最大日期复权净值, 任职区间首日指的是任职起始日前 (不包含任职日) 最大日期复权净值. |

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是事件/区间型数据。转日频 matrix 时必须按业务生效日做 merge-asof 或区间展开，并保留显式退出/失效状态；禁止用普通 reindex().ffill() 改变事件语义。
