---
matrix_schema:
  ann_date_col: reportdate
  biz_date_col: reportdate
  symbol_col: fundcode
  form: OTTV
  field_roles:
    ann_date: reportdate
    biz_date: reportdate
    symbol: fundcode
    indicator: assettypecode
    value: ratioinnv
    snapshot_date: reportdate
  indicator_col: assettypecode
  value_col: ratioinnv
  snapshot_date_col: reportdate
  state_semantics: allocation_snapshot
  missing_semantics: absence_unknown_not_zero
---

# cn_fund_asset_allocation — 公募基金资产配置 (季度)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

基金大类资产 (股票/债券/现金/衍生品等) 的市值与占比 (竖表), 一行 = 一只基金 x 一个报告期 x 一种资产类型.

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | MF_AssetAllocation (table_id=486) |
| 导出脚本 | gild_export.py (key=fund_asset_alloc) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股公募基金 (SecuCategory=8) |
| 时间 | reportdate 2001-12 ~ 2026-05 |
| 频率 | 季度 (3/6/9/12 月末为主, 含 <0.5% 非标准披露月) |

## 3. 数据组织形式

**OTTV (Object x Time x Type x Value)** — 竖表. assettypecode 含 52 类枚举 (含合计行与明细行混排), 消费时必须按 code 过滤, 不可对全表 sum.

## 4. 主键与唯一性

业务主键: `(fundcode, reportdate, assettypecode)` — 实测零重复.

## 5. 注意事项

1. 合计行 (10099=资产总计, 11001=资产净值) 与明细行混排, sum 全表会重复计
2. InfoPublDate 未导出, 严格 PIT 需用法定披露窗口保守估计 (季报+45日等)
3. ratiointotalasset 在 2001-2003 全空, 2004+ 才可用; ratioinnv 全量非空
4. 非季末报告期约 25,000 行, 截面对齐需筛 month IN (3,6,9,12)
5. 早期年份 (2001-2003) 数据极稀疏 (千行级)

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | 5,170,054 |
| 列数 | 8 |
| 唯一基金数 | 16,495 |
| 资产类型枚举数 | 52 |

## 4. 字段表 (官方 14 列, 本地导出 8 列, 含 SQL 注入 2 列 + 主表 6 列)

> 列名(本地): parquet 列实际名 (Oracle → pandas 后小写化); `—` 表示该官方列未导出本地.
> 备注列 `[注N]` 对应 §11 备注集, `[注α]` 为 gild_export 通过 JOIN 注入的衍生列.

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `SecuCode` | `fundcode` | varchar2(10) | 否 | 基金代码 | [注α] SQL JOIN `SecuMain` 注入 (`sm.SecuCode AS FundCode`), 过滤 `SecuCategory=8` (公募基金); 6 位为主, 含少量 7–8 位带字母代码 | 是 |
| `SecuAbbr` | `fundabbr` | varchar2(50) | 否 | 基金简称 | [注α] SQL JOIN `SecuMain` 注入 (`sm.SecuAbbr AS FundAbbr`) | 是 |
| `ID` | — | number(19) | 否 | ID | 聚源内部行 ID, 未导出 | 否 |
| `InnerCode` | — | number(10) | 否 | 基金内部编码 | [注1] 已通过 JOIN 解析为 `fundcode`, 不再保留原始 InnerCode | 否 |
| `TransCode` | — | number(10) | 是 | 基金转型统一编码 | [注2] 未导出; 跨转型对齐需另查 `MF_CodeRelationshipNew` | 否 |
| `InfoPublDate` | — | date | 是 | 信息发布日期 | 未导出 — 本表的 PIT 切分粒度只有报告期 (`reportdate`), 公告时滞需从其他披露表 (e.g. `cn_fund_basicinfo` 定期报告披露表) 推断 | 否 |
| `InfoSource` | — | varchar2(100) | 是 | 信息来源 | 未导出 (披露公告类型文本) | 否 |
| `ReportDate` | `reportdate` | date | 否 | 报告期 | 季末 (3/6/9/12 月末)为主; 含少量非季末月份 (年报半年报披露中的特殊调整) | 是 |
| `AssetTypeCode` | `assettypecode` | number(10) | 是 | 资产种类代码 | [注3] 52 类枚举 (含 10/30/40/50 大类 + 10010/10015/10020 合计 + 100xxxxx 明细); 与 `CT_SystemConst.DM` 关联 (`LB=302`); **消费时必须按 code 过滤, 不可对全表 sum 否则与"资产总计"重复计入** | 是 |
| `AssetType` | `assettype` | varchar2(50) | 否 | 资产种类 | 与 `assettypecode` 一一对应的文本描述, 字典未单列, 实际来源为 `CT_SystemConst.MS` | 是 |
| `MarketValue` | `marketvalue` | number(19,4) | 是 | 资产市值(元) | 该资产类型在报告期末的市值 | 是 |
| `RatioInTotalAsset` | `ratiointotalasset` | number(18,6) | 是 | 占资产总值比例 | 占基金总资产比例 (0–1 小数); 2001–2002 早期数据 100% 缺失, 2003 仍缺 99%, 2004 起逐步可用 (10% 缺失), 2005+ 基本完整 | 是 |
| `RatioInNV` | `ratioinnv` | number(18,6) | 否 | 占资产净值比例 | 占基金净值比例 (0–1 小数); 本地全字段非空 (含值字段实测 0% NaN) | 是 |
| `InsertTime` | — | date | 是 | 发布时间 | 未导出 (聚源入库时间) | 否 |
| `XGRQ` | — | date | 否 | 更新时间 | 未导出 (聚源更新时间) | 否 |
| `JSID` | — | number(19) | 否 | JSID | 未导出 (聚源内部主键) | 否 |

**字段覆盖审计**:
- 官方主表 14 列 → 本地仅导出 6 列 (`reportdate / assettypecode / assettype / marketvalue / ratiointotalasset / ratioinnv`)
- 通过 JOIN 注入 2 列 (`fundcode / fundabbr`), 本地共 8 列
- 未导出: `ID`, `InnerCode` (已解析), `TransCode`, `InfoPublDate`, `InfoSource`, `InsertTime`, `XGRQ`, `JSID` — 其中 `InfoPublDate` 缺失对 PIT 因子有影响 (见 §6)
