---
matrix_schema:
  ann_date_col: caldate
  biz_date_col: enddate
  symbol_col: secucode
  form: OTV
  field_roles:
    ann_date: caldate
    biz_date: enddate
    symbol: secucode
---

# cn_eq_stock_analyst_rating — A 股个股评级 (90 日滚动)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

聚源 C_EX_Stock (table_id=1091), 各研究机构对个股的评级统计 (5 档标准分 + 上调/维持/下调家数)。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | C_EX_Stock (table_id=1091) |
| 导出脚本 | gild_export.py (key=analyst_rating), 固定 StatisPeriod=90 + StatisType='d' |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股 (SH/SZ, 含科创板, 不含北交所) |
| 时间 | 2005-2026 |
| 频率 | 日频 (自然日), 90 日滚动窗口 |

## 3. 数据组织形式

OTV — 每股票每自然日 1 行。按 enddate 年份分区 `{YYYY}.parquet`。
5 档评级数 (buynum/addnum/neutralnum/reducenum/sellnum) + 综合标准分 (standardscore, 1=强买~5=强卖) + 评级变动 (ratingadd/ratingretain/ratingreduce/ratingfirst)。

## 5. 主键与唯一性

业务主键: `(secucode, enddate)` — 已固定 statisperiod=90 + statistype='d'。

## 6. 注意事项

1. 本地仅 90 日窗口, 需要 30/60/180 日须扩展 SQL 重拉。
2. `standardscore` = `(买入x1 + 增持x2 + 中性x3 + 减持x4 + 卖出x5) / 评级总数`, 分越小越看好。
3. `ratingrenum` (研究员数) 缺失率约 13%, dtype 为 float64。
4. 1990-2004 年文件是空 schema 占位, 无业务数据。

## 7. 数据量速览

| 指标 | 值 |
|---|---|
| 列数 | 25 (官方 24 + 派生 exchange) |
| 总行数 | ~13,486,310 |

## 字段定义

官方共 30 列, 本地导出 25 列（跳过 `ID / InnerCode / SecuAbbr / UpdateTime / JSID / InsertTime`），额外新增派生列 `exchange`。

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `ID` | — | number(19) | Y | ID | 主键 (内部 ID) | ✗ |
| `EndDate` | `enddate` | date | N | 截止日期 | [注 1] 小于当前日期的任意自然日; 每日计算一次 | ✓ |
| `InnerCode` | — (JOIN) | number(10) | N | 证券内码 | [注 2] 关联 `SecuMain.InnerCode` 取交易代码/简称; 本地已 JOIN 后落 `secucode` | ✗ |
| `StatisPeriod` | `statisperiod` | number(10) | N | 统计周期时间间隔 | 本地固定 `90` | ✓ |
| `StatisType` | `statistype` | varchar2(2) | Y | 统计周期类型 | [注 3] `d=日 / m=月 / y=年`; 仅支持 d 且间隔 30/60/90/180; 本地固定 `d` | ✓ |
| `SecuCode` | `secucode` | varchar2(10) | Y | 证券代码 | 6 位数字 | ✓ |
| `SecuAbbr` | — | varchar2(20) | Y | 证券简称 | 简称查询用 SecuMain | ✗ |
| `BuyNum` | `buynum` | number(10) | Y | 买入评级数量(次) | 90 日窗口内"买入"评级研究报告数 | ✓ |
| `AddNum` | `addnum` | number(10) | Y | 增持评级数量(次) | 90 日窗口内"增持"评级数 | ✓ |
| `NeutralNum` | `neutralnum` | number(10) | Y | 中性评级数量(次) | 90 日窗口内"中性/持有"评级数 | ✓ |
| `ReduceNum` | `reducenum` | number(10) | Y | 减持评级数量(次) | 90 日窗口内"减持"评级数 | ✓ |
| `SellNum` | `sellnum` | number(10) | Y | 卖出评级数量(次) | 90 日窗口内"卖出"评级数 | ✓ |
| `StandardScore` | `standardscore` | number(8,3) | Y | 评级标准分 | [注 4] 加权: `(Σ买入×1 + Σ增持×2 + Σ中性×3 + Σ减持×4 + Σ卖出×5) / Σ评级数`; 1=强买 ~ 5=强卖 | ✓ |
| `RatingNum` | `ratingnum` | number(10) | Y | 评级总数量(次) | 90 日窗口内所有评级报告总数 | ✓ |
| `OrgBuy` | `orgbuy` | number(10) | Y | 最新买入评级的机构数 | 当前给"买入"评级的机构数 (去重) | ✓ |
| `OrgAdd` | `orgadd` | number(10) | Y | 最新增持评级的机构数 | 当前给"增持"评级的机构数 | ✓ |
| `OrgNeutral` | `orgneutral` | number(10) | Y | 最新中性评级的机构数 | 当前给"中性"评级的机构数 | ✓ |
| `OrgReduce` | `orgreduce` | number(10) | Y | 最新减持评级的机构数 | 当前给"减持"评级的机构数 | ✓ |
| `OrgSell` | `orgsell` | number(10) | Y | 最新卖出评级的机构数 | 当前给"卖出"评级的机构数 | ✓ |
| `RatingOrgNum` | `ratingorgnum` | number(10) | Y | 评级机构总数 | 覆盖该股票的机构数 (去重) | ✓ |
| `RatingReNum` | `ratingrenum` | number(10) | Y | 评级研究员数 | 覆盖该股票的研究员数 (去重); 缺失率 ~13% (官方 value_rate=86.77%), 类型 float | ✓ |
| `RatingAdd` | `ratingadd` | number(10) | Y | 评级提高次数 | 上调评级次数 (相对窗口起点) | ✓ |
| `RatingRetain` | `ratingretain` | number(10) | Y | 评级维持次数 | 维持评级次数 | ✓ |
| `RatingReduce` | `ratingreduce` | number(10) | Y | 评级调低次数 | 下调评级次数 | ✓ |
| `RatingFirst` | `ratingfirst` | number(10) | Y | 区间首次评级次数 | 90 日窗口内首次覆盖评级次数 | ✓ |
| `LatestRatingDate` | `latestratingdate` | date | Y | 最近评级日期 | 窗口内最新一次评级日期 | ✓ |
| `CalDate` | `caldate` | date | N | 计算日期 | 本行的计算日 (一般等于 EndDate) | ✓ |
| `UpdateTime` | — | date | Y | 更新日期 | 源端行更新时间 | ✗ |
| `JSID` | — | number(19) | Y | JSID | 内部序列 | ✗ |
| `InsertTime` | — | date | Y | 发布时间 | 源端插入时间 | ✗ |
| — | `exchange` | str (派生) | N | 交易所 | 由 `SecuMain.SecuMarket` 派生: `83→SH / 90→SZ` | ✓ |

## 备注汇总

| 编号 | 字段 | 内容 |
|---|---|---|
| 注 1 | `EndDate` | 截止日期 (EndDate): 小于当前日期的任意自然日; 每日计算一次. |
| 注 2 | `InnerCode` | 证券内码 (InnerCode): 与"证券主表 (SecuMain)"中的"证券内部编码 (InnerCode)"关联, 得到证券的交易代码、简称等. |
| 注 3 | `StatisType` | 统计周期 (StatisType): `d-日`, `m-月`, `y-年`; 暂仅支持统计周期为 `d`, 且间隔为 `30 / 60 / 90 / 180` 的查询维度. |
| 注 4 | `StandardScore` | 评级标准分 (StandardScore): 所选周期内股票预测评级的标准得分（买入=1、增持=2、中性=3、减持=4、卖出=5）. 计算: `[Σ(买入)×1 + Σ(增持)×2 + Σ(中性)×3 + Σ(减持)×4 + Σ(卖出)×5] / Σ(所有评级研究报告)`. |
