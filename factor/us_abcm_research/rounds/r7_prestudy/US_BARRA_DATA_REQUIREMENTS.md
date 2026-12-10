# 美股 Barra CNE6 预研究：需要获取哪些数据（gild + FMP 双源）

> 2026-09-09 · 目标：先用 Barra 风格把收益中的 risk 剥离，再让神经网络从残余收益中学 alpha
> 参照：国泰君安《基于 Barra CNE6 的 A 股风险模型实践：风险因子篇》(2024-05-20) 附录 43 个描述变量定义
> + 已有 A 股复现 `AlchemistAutoQuant/research/tool/barra_cne6_guojun`（v1.7，P1–P5 已验证）
> FMP 结论为**实调验证**；gild 结论来自**数据字典** `agent/skills/data/gild/references/tables_us_stock.md`

## 〇、结论：gild 与 FMP 互补，两边都要用

| 维度 | 用哪个 | 理由 |
|---|---|---|
| **财务三大表** | **FMP** | 深度 40 期 vs gild「近 5 年」；横表 vs gild 竖表且科目字典**无授权**；FMP 带 `acceptedDate` |
| **行业分类** | **gild** | `US_ExgIndustry` 有 `InfoPublDate`/`EffectiveDate`/`CancelDate` → **真 PIT**，含 **SIC + FactSet** 两套；FMP 那份是非 PIT 当前快照 |
| **指数成分（域定义）** | **gild** | `US_ConceptComponent` 有 `InDate`/`OutDate` **进出历史完整**；FMP 反向回放已证实有整档期错位 bug |
| **分析师预期** | **gild** | `US_EX_DataStock` 有 **近 2 年历史快照** + `StdDev` + **`ForcastValueUpNum`/`DownNum`**；FMP 只有当前快照 |
| **自由流通股本** | **gild** | `US_ShareStru` 2011-05 起，口径明确；FMP `us_acs_float` 历史深度未验 |
| **日行情 / 市值 / 分红** | 两者皆可 | 已落地，够用 |

**修正上一版的两处错误**：① 曾判断「gild 美股没有财务报表」——错，有 7 张（只是深度与可读性不如 FMP）；
② 曾建议「行业分类去 SEC EDGAR 取 SIC」——不必，**gild `US_ExgIndustry` 的 Standard=36 就是 SIC 且带 PIT 字段**。
错因：只看了已落地的 `.data/raw/gild/FIELD_INDEX.md`，没查数据字典。

## 一、按描述变量的数据归属（43 个）

### A 类：日频行情 —— **已落地，可直接做**（14 个）

LNCAP / MIDCAP / HBETA / HALPHA / HSIGMA / DASTD / CMRA / RSTR / LTRSTR / LTHALPHA /
STREV / SEASON / STOM·STOQ·STOA·ATVR

数据：复权日行情 + 市值 + 成交量 + 市场指数。✅ 全部已有。

> ⚠️ LTRSTR/LTHALPHA 需 **1040 日窗 + 273 日滞后 ≈ 5.2 年前置**。要 2020 年起的因子值，行情须从 2014 年前开始。
> 换手率分母建议用 gild `US_ShareStru.CompFreeFloat`（自由流通），比总股本更贴 Barra 原意。

### B 类：财务报表 —— **走 FMP**（20 个）

| FMP 端点 | 实调结果 |
|---|---|
| `income-statement` | 39 列；**`filingDate` + `acceptedDate`（精确到秒）**；AAPL 年报回溯 **40 期** |
| `balance-sheet-statement` | totalAssets / totalLiabilities / totalStockholdersEquity / **preferredStock** / longTermDebt / totalDebt / cashAndCashEquivalents |
| `cash-flow-statement` | operatingCashFlow / netCashProvidedByInvestingActivities / depreciationAndAmortization / **capitalExpenditure** / commonDividendsPaid |
| `enterprise-values` | enterpriseValue / marketCapitalization / numberOfShares |

覆盖：BTOP / ABS / ACF / VSAL / VERN / VFLO / CETOP / ETOP / EM / EGRO / SGRO /
AGRO / IGRO / CXGRO / MLEV / BLEV / DTOA / ATO / GP / GPM / ROA。

**`acceptedDate` 是最关键的字段** —— 等价于 A 股复现里的 `f_ann_date`，使 FV-1（财务前视）可防。

**为什么不用 gild 财务**（`FS_USBalanceSheet` / `FS_USIncomeState` / `FS_USCashFlowState` 等 7 表，FactSet 源）：
1. 字典声明**近 5 年** —— 而 VSAL/VERN/EGRO/AGRO 等需要「过去 5 财年」，要算 2020 年因子就得有 2015–2019，深度不够；
2. **竖表结构**（ItemCode + DataValue），而科目字典 `US_ItemCode` 在字典里标注**授权 ✗** —— 没有它只能靠英文科目名硬解；
3. 需按 `ReportType`（3/5/30/31/32/34）显式过滤，且 `FiscalYear`/`CurrencyUnit` 跨公司对齐成本高。

> 但 gild 财务有一个 FMP 没有的东西：`FS_USDIndiForValue`（估值分析**日频**指标，2020 起）。
> 若只做 2020 年后，它可省掉自行拼估值的工作，可作补充。

### C 类：分析师预期 —— **走 gild，但受 2 年历史限制**（7 个）

`US_EX_DataStock`（盈利预测统计，FactSet，日更新，**近 2 年历史 + 未来 3 年预测**）四维口径全入主键：
`IndicatorType`（3=每股收益 / 6=营业收入）· `ForecastYearType`（6=年报）· `ForecastYear` · `TimeSpan`

统计值：`ForcastValueMean/Med/Min/Max` · **`StdDev`（分歧度）** · `ForcastNum`（机构数） ·
**`ForcastValueUpNum` / `DownNum`（上下修正数量）**

| 描述变量 | 能否做 | 依据 |
|---|---|---|
| **RR** 评级调整比率 | ✅ **可直接做** | `ForcastValueUpNum`/`DownNum` **就是 RR 定义里的"向上/向下调整次数"** |
| **ETOPF_STD** 预测 EP 标准差 | ✅ | `StdDev` 直接给 |
| **ETOPF** 预测 EP 比 | ✅ | `ForcastValueMean`（IndicatorType=3）÷ 股价 |
| **ETOPF_C / EPSF_C** 预测变化 | ✅ | 日更新历史快照 → 可算月度变化 |
| **EGRLF** 长期盈利增长预期 | 🟡 | 需用 ForecastYear 跨年预测值推算，非直接字段 |
| **DTOPF** 预测股息率 | 🟡 | `IndicatorType=2`（每股红利）可近似 |

> ⚠️ **致命限制：只有近 2 年历史**。做 2020–2025 六年回测时，2020–2024 段没有预期数据。
> **建议本轮跳过 Analyst Sentiment 大类**（与 A 股复现 v1.0 一致，风格因子 20→19，该版本已验证跑通），
> 待积累足够历史后再补。另两表 `US_EX_Stock`（评级各档机构数 + StandardScore）/
> `US_EX_TargetPrice`（目标价）同样是近 2 年。
> ⚠️ `StatPeriod` 固定 **100 天**（A 股是 90 天），两市场口径不可直接比较。

### D 类：行业分类 —— **走 gild，PIT 可保**

`US_ExgIndustry`（table_id 2861，日更新，**CompanyCode 维度**）：

- `Standard`：**35 = FactSet 行业分类 / 36 = 标准产业分类 (SIC)** —— 两套可选，SIC 更接近 Barra 惯例
- `InfoPublDate`（信息发布日，**PIT 锚点**）+ `EffectiveDate` / `CancelDate`（归属区间）+ `IfExecuted`
- 一二级行业：`FirstIndustryCode+Name` / `SecondIndustryCode+Name`，关联 `CT_IndustryType`

> ⚠️ 关联键是 **CompanyCode 不是 InnerCode** —— 一个公司常有多只证券（BRK.A/BRK.B、优先股、ADR），
> 直接 JOIN 会成倍膨胀。需用 `us_eq_stock_basicinfo` 的 companycode↔innercode 映射自行展开。

这同时解决 **INDMOM（行业动量）** 的行业归属问题。

### E 类：域定义（指数成分）—— **gild 可能修好我们已知的 bug**

`US_ConceptComponent`（table_id 897）的 `ConceptCode`（LB=1827）：
**101 = 标普500 / 102 = 纳斯达克100 / 103 = 道指 / 104 = 罗素1000**，
字段 `InDate`（生效日）+ `OutDate`（取消日）→ **成分进出历史完整**。

> 这直接关系到 2026-09-08 修过的那个 bug：`fmp_us_eq_index_1d_ndx100_member` 是从**当前名单反向回放**
> 构建的，曾整档期错位（AMD 整个 2019 只有 27 天在域内）。gild 这张表是**事件区间制**，
> 若数据质量达标，应作为域定义的首选源替换掉反向回放。

### F 类：自由流通股本 —— gild `US_ShareStru`

2011-05-13 起、日更新；`CompTotalShare` / `CompInsidHldShare` / **`CompFreeFloat`** / `SecuTotalShare`。
用于 IGRO（股票发行量增长率，A 股复现 v1.5 明确 **IGRO 应用流通股本而非 CAPEX**）与换手率分母。

> ⚠️ 公司维度 vs 证券维度：`CompFreeFloat` 是公司级，只对单一普通股类别的公司严格成立。
> 2011-05 之前无自由流通数据，只能退回总股本。

## 二、获取动作清单

**gild 侧（11 个数据集代码与注册就绪、数据未搬运；gild 是本地 Oracle，需用户在授权网络环境导出）**

| 优先级 | 导出 key | 表 | 用途 | 必须先 probe 的点 |
|---|---|---|---|---|
| **P0** | `us_stock_industry` | US_ExgIndustry | 行业因子 + INDMOM | SIC 与 FactSet 的覆盖差异、主键唯一性 |
| **P0** | `us_stock_concept` | US_ConceptComponent | 域定义（替换 FMP 反向回放） | **ConceptCode 101–104 是否真有数据**（字典有表但实例 0 行的先例） |
| **P1** | `us_share_stru` | US_ShareStru | IGRO + 换手率分母 | 逐年覆盖、自由流通比例越界、AAPL 样本 |
| **P2** | `us_forecast_stat` 等 3 表 | US_EX_* | 分析师大类（本轮可跳过） | 预测口径分布、历史实际深度是否真有 2 年 |
| **P3** | `us_fin_*` 7 表 | FS_US* | 备用/交叉校验 | **`US_ItemCode` 授权是否开通**（决定竖表能否解读） |

```bash
python3 agent/skills/data/gild/scripts/gild_export.py --probe --only us_stock_concept us_stock_industry
```

**FMP 侧（走 `auto-data:fmp` + `auto-data:matrix`）**

| 优先级 | 端点 | 说明 |
|---|---|---|
| **P0** | `income-statement-bulk` / `balance-sheet-statement-bulk` / `cash-flow-statement-bulk` | 全市场按年批量，不必逐票循环 |
| **P1** | `enterprise-values` | EM 因子 |

数据量估计：可建模池约 5,000–7,300 只 × 季频 × 20 年 ≈ 每张表 40 万行。

## 三、建议路径

1. **P0 先行**：FMP 三大表 + gild 行业。做完这两项，43 个描述变量中 **36 个可无前视构造**。
2. **风格因子降为 19 个**（跳过 Analyst Sentiment 大类），与 A 股复现 v1.0 一致——该版本已验证全流程跑通。
3. **可以更省**：先只做「国家 + 风格」两层、暂不做行业维度，**先验证残差剥离对 us_abcm 到底有没有增益**，
   成立了再补行业与分析师。
4. 顺带收益：gild `US_ConceptComponent` 若质量达标，可一并修好 NDX100 域定义。

**为什么值得做**：r6 已证明「标签对 log 市值取残差」显著提升排序质量
（IC 胜率 0.506→0.600、S&P500 分组单调性 ρ 0.475→0.744、宽域多空六年全正）。
Barra 是把这个思路从**单一维度（市值）扩展到完整风险维度**，方向一致且有实证基础。

## 四、待验证（本次未做）

- gild 那 11 个数据集的**实际行数与时间覆盖**（字典声明 ≠ 实例有数据，`us_stock_ipo` 有过先例）
- `US_ItemCode` 授权状态 —— 决定 gild 财务竖表可读性
- `US_EX_DataStock` 的历史实际是否真有 2 年
- FMP `us_acs_float` 历史深度（若 gild `US_ShareStru` 拿到则不重要）
