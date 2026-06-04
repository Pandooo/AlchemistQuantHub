---
matrix_schema:
  ann_date_col: infopubldate
  biz_date_col: enddate
  symbol_col: secucode
  form: OTV
  field_roles:
    ann_date: infopubldate
    biz_date: enddate
    symbol: secucode
---

# cn_eq_stock_reward_stat — A 股管理层报酬统计 (公司级, 年报为主)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

A 股上市公司按报告期披露的管理层薪酬汇总 (报酬总额、前三名董事/高管报酬、独立董事津贴、领薪人数)。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | LC_RewardStat (table_id=218) |
| 导出脚本 | gild_export.py (key=reward_stat) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股 (SH/SZ, 科创板通过主表 SecuMarket=83 自动覆盖) |
| 时间 | 1997 ~ 至今 (字典声明 2001 起) |
| 频率 | 年报为主 (96.73%), 含少量半年报/季报 |

## 3. 数据组织形式

OTV (公司 x 报告期 x 指标) — 全量 snapshot (all.parquet), 一行 = 一家公司一个报告期的薪酬汇总, 不是 per-person 个人薪酬流水。PIT 锚点: `infopubldate`。

## 4. 主键与唯一性

业务主键: `(secucode, exchange, enddate)` — 全量验证 100% 唯一。

## 5. 注意事项

1. 不是 per-person 流水 — per-person 持股+薪酬见 cn_eq_stock_exec_holdings
2. 独立董事津贴字段披露率仅 9%, 不可依赖做长时序研究
3. X 前缀代码 5,144 行 (历史退市/B 股), 实盘消费需过滤 `~secucode.str.startswith('X')`
4. PIT: 年报 enddate=12-31 实际 infopubldate 通常在次年 1-4 月, 严格 PIT 须按 infopubldate 过滤
5. 北交所完全缺失 (SQL 仅过滤 SecuMarket IN (83,90))

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 行数 | 79,278 |
| 列数 | 11 |

## 3. 字段表 (本地 vs 官方)

> 列顺序按本地 parquet, 备注引用 §10 [注 N]. 官方 14 列 (含 ID / XGRQ / JSID 元数据), 本地落盘 11 列 (9 来自 LC_RewardStat 业务字段 + 1 来自 SecuMain.SecuCode + 1 来自 SecuMarket CASE).

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `SecuMain.SecuCode` | `secucode` | str (varchar2(10)) | TRUE | 证券代码 | JOIN SecuMain, 仅留 SecuCategory=1 (A股) + SecuMarket∈(83,90); 本地 NULL 率 0%; **包含 5,144 行 X 前缀代码** (历史退市 / B 股 / 已合并主体, SecuMain 在退市后保留行并改写为 X 前缀), 消费方按需 `~secucode.str.startswith('X')` 过滤 | YES |
| `SecuMain.SecuMarket` (decoded) | `exchange` | str | TRUE | 交易所 | 83→SH (30,701 行) / 90→SZ (48,577 行), 本地 CASE 翻译; 北交所 (89) 因 SecuMarket 过滤被排除 | YES |
| `InfoPublDate` | `infopubldate` | datetime64[us] | TRUE | 信息发布日期 | 公告日 (年报通常次年 1-4 月披露); 官方 value_rate=100%, 本地 NULL 率 0%; 时间上界 2026-05-07 | YES |
| `EndDate` | `enddate` | datetime64[us] | FALSE | 报告期截止日 | 业务时间; 官方 NOT NULL + value_rate=100%, 本地 NULL 率 0%; 时间范围 1997-12-31 → 2025-12-31 (实际比字典声明的 2001 早 4 年); 月份分布: 12 月=76,683 (96.73%) / 6 月=2,415 (3.05%) / 3 月=113 / 9 月=65 / 8 月=1 / 1 月=1 | YES |
| `TotalYearPay` | `totalyearpay` | float64 (number(19,4)) | TRUE | 报酬总额(元) | [注 1] 单位元; 官方 value_rate=100%, 本地 NULL 率 0%; 2024 年报样本 (5,176 行) 均值 ≈ 885 万元 / 中位数 684 万元 / 最大 1.4 亿元 | YES |
| `NumPayManagers` | `numpaymanagers` | float64 (number(10)) | TRUE | 领取报酬的管理层人数 | [注 2] 官方 value_rate=91.59%, 本地 NULL 率 **6.65%** (5,272 行); **dtype float64 因 NULL** (非 int64), 消费方做 `.astype('Int64')` 或 `.dropna()` 后转 int; 2024 年报样本均值 14.66 人 / 中位 14 人 / 范围 3-39 人 | YES |
| `High3Directors` | `high3directors` | float64 (number(19,4)) | TRUE | 前三名董事报酬(元) | [注 3] 单位元; 官方 value_rate=88.4%, 本地 NULL 率 **9.53%** (7,558 行); 与 high3managers 口径平行 | YES |
| `High3Managers` | `high3managers` | float64 (number(19,4)) | TRUE | 前三名高管报酬(元) | [注 4] 单位元; 官方 value_rate=87.77%, 本地 NULL 率 **10.13%** (8,030 行); 因子映射 → `Salary_3_Executives` | YES |
| `TotalIndeSupeYearPay` | `totalindesupeyearpay` | float64 (number(19,4)) | TRUE | 独立董事津贴(元/人) | [注 5] **字段名歧义** — 官方中文名为"独立董事津贴(元/人)" 但变量名 `TotalIndeSupeYearPay` 暗示"独立董事/监事年报酬总额"; 单位以官方中文名为准 (元/人); 官方 value_rate=9.0% (披露率极低), 本地 NULL 率 **90.21%** (71,515 行); 非空数据 87% 集中在 2018-2025 年, 早期 (2006) 一次性披露 1,445 行后断档 | YES |
| `TotalIndeSubsidy` | `totalindesubsidy` | float64 (number(19,4)) | TRUE | 独立董事津贴总额(元) | [注 6] 单位元 (公司层级合计); 官方 value_rate=9.0%, 本地 NULL 率 **90.20%** (71,512 行); 与 totalindesupeyearpay 的 NULL 模式几乎完全同步 (差 3 行); 2024 年报披露率仍仅 980 / 5,070 ≈ 19% | YES |
| `Statement` | `statement` | str (varchar2(500)) | TRUE | 备注说明 | [注 7] 自由文本; 官方 value_rate=0.02%, 本地 NULL 率 **99.98%** (79,264 行); 仅 14 行有内容, 典型场景: 多币种薪酬 (港币 / 新币 / 欧元 / 美元) / 包含独立董事人数说明 / 离职高管未计入说明 等 | YES |
| `ID` | — | number(19) | FALSE | ID | 业务无用, 不导出 | NO |
| `CompanyCode` | — | number(10) | FALSE | 公司代码 | [注 0] JOIN SecuMain, 转 SecuCode 后丢弃 | NO |
| `XGRQ` | — | date | FALSE | 更新时间 | LC_RewardStat 用 XGRQ 而非 UpdateTime; gild_export 当前**未配 `since_col`** (snapshot 全量覆盖型), 故不参与增量过滤; 不导出 | NO |
| `JSID` | — | number(19) | FALSE | JSID | 聚源内部 ID, 不导出 | NO |

字段统计:
- 官方 `LC_RewardStat` 列: **14** (含 ID / XGRQ / JSID 元数据 4 个)
- 本地落盘列: **11** (9 来自 LC_RewardStat + 1 SecuMain.SecuCode + 1 SecuMarket CASE)
- 缺列 (官方有, 本地未导出): **4** (`ID, CompanyCode, XGRQ, JSID`) — 元数据 / JOIN 中间字段
- 派生列 (本地有, 官方无, 来自 JOIN): **2** (`secucode, exchange`)


## 10. 备注 (官方 [注 0] ~ [注 7])

> 官方字典对 `LC_RewardStat` **未挂任何 remark_no [注 N]**, 所有 `remark_no` 字段为空; 字段说明全部来自 `comments` 列, 但实测 comments 也全部为空. 下表 [注 0] ~ [注 7] 为本地基于字段语义 + 数据分布的补充释义, 用于消费方理解字段口径.

| 编号 | 字段 | 说明 |
|---|---|---|
| 注 0 | `CompanyCode` | 公司代码, 关联 `SecuMain.CompanyCode` 取上市公司 SecuCode / SecuMarket / SecuCategory, 本地 SQL 已 JOIN 转换为 secucode + exchange 后丢弃; 官方字典声明对应 STIB 时附加约束 `ListedSector=7` (科创板) |
| 注 1 | `TotalYearPay` | 报酬总额 — 单位元, 公司本期 (年度或半年度) 管理层薪酬合计; 含/不含股权激励、税前/税后口径因公司而异, 跨公司比较前查 `statement` 备注 (但 99.98% NULL); 多币种披露时通常已按公告日汇率折算为人民币, 极少数公司分币种披露 (见 600329 / 605138 / 601038 statement 样本) |
| 注 2 | `NumPayManagers` | 领取报酬的管理层人数 — 单位人, 可能包含已离任但当年领薪的人员; 2024 年报样本范围 3-39 人, 均值 14.66 人; 含 NULL 6.65% (主要为早期或退市公司未填); dtype float64 |
| 注 3 | `High3Directors` | 前三名董事报酬 — 单位元, 公司本期董事会前三名 (按薪酬倒序) 合计; 因子映射 → `Salary_3_Director`; NULL 9.53% |
| 注 4 | `High3Managers` | 前三名高管报酬 — 单位元, 公司本期经营层前三名 (按薪酬倒序) 合计; 因子映射 → `Salary_3_Executives`; NULL 10.13% |
| 注 5 | `TotalIndeSupeYearPay` | 独立董事津贴(元/人) — **字段名歧义**: 官方中文名为"独立董事津贴(元/人)" 但英文变量名 `TotalIndeSupeYearPay` 字面意为"独立董事/监事年报酬总额"; 以官方中文名为准 (人均), 单位元/人; 披露率 9.0% (主要 2018-2025), 与 `totalindesubsidy` (总额) 口径不同 |
| 注 6 | `TotalIndeSubsidy` | 独立董事津贴总额 — 单位元 (公司层级合计); 披露率 9.0% (与 totalindesupeyearpay 的 NULL 模式几乎同步, 差 3 行); 与人均字段配合可反推独董人数 |
| 注 7 | `Statement` | 备注说明 — 自由文本 varchar2(500), 99.98% NULL, 仅 14 行有内容; 典型场景: 多币种薪酬折算说明 / 含特定核心技术人员薪酬说明 / 不含某高管薪酬说明 / 含独立董事人数说明 |
