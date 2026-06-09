---
matrix_schema:
  ann_date_col: infopubldate
  biz_date_col: enddate
  symbol_col: secucode
  form: OOTV
  object1_col: secucode
  object2_col: sn
  indicator_col: classification
  snapshot_date_col: enddate
  value_col: mainoperincome
  state_semantics: multi_object_disclosure_snapshot
  missing_semantics: absence_unknown_not_zero
  field_roles:
    ann_date: infopubldate
    biz_date: enddate
    symbol: secucode
    object1: secucode
    object2: sn
    indicator: classification
    value: mainoperincome
    snapshot_date: enddate
---

# cn_eq_stock_main_oper_income

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]]

## 数据来源

- **聚源表**:
  - `LC_MainOperIncome` (公司主营业务构成, table_id=361) — 主板/创业板/中小板/科创板 A 股核心数据
  - `LC_STIBMainOperIncome` (科创板主营业务构成, table_id=2502) — 字典层面专门为科创板拆出的平行表 (与主表 UNION 后入库, 字段对齐差异由 SQL 重命名修复)
- **官方文档**:
  - https://dd.gildata.com/#/tableShow/361/column
  - https://dd.gildata.com/#/tableShow/2502/column
- **接入方式**: 人工搬运 (`agent/plugins/auto-data/skills/gild/scripts/gild_export.py` → `gild_import.py`), key=`main_oper_income`
- **关联表**: `SecuMain` (`t.CompanyCode = sm.CompanyCode`, 仅取 `SecuCategory=1 AND SecuMarket IN (83, 90)` 即上交所/深交所 A 股) + `CT_SystemConst LB=1046` (派生 `classification_name`)

## 数据说明

本表记录上市公司**主营业务构成明细** —— 按行业 / 产品 / 地区**三种分类口径**披露的主营业务收入、成本、利润、毛利率, 以及与上年同期的同比对比。是研究"业务结构""海外收入占比""产品贡献度"等切片维度的核心数据源。

- **分类方式 (Classification)** 固定三类: `10 = 按行业`, `20 = 按产品`, `30 = 按地区` (字典 `LB=1046 AND DM IN (10,20,30)` 过滤后入库, 跳过缴费方式/销售模式/品牌/渠道等科创板独有维度)
- **口径** (与三张报表保持一致): `IfMerged = 1 (合并报表)`, `IfAdjusted = 2 (未调整)`. **STIB 表无 `IfAdjusted` 字段**, SQL 仅过滤 `IfMerged=1`
- **披露形式**: 同一报告期同一分类口径下, 多行记录 (一行一个细分项), 用 `SN (序号)` + `Level (层级)` + `ParentName (上级科目)` 表示树形结构 (`Level=0` 合计 / `Level=1` 一级明细 / `Level=2` 二级明细 / `Level=99` "其中项", 不参与求和)
- **PIT**: `InfoPublDate` 是信息发布日期 —— **同一 `(secucode, enddate, classification, sn)` 可能因公司更正/重新分类而出现多个 InfoPublDate** (见 §业务唯一性)
- **派生字段**: SQL 内 JOIN `CT_SystemConst LB=1046` 翻译 `classification` → `classification_name` ("按行业" / "按产品" / "按地区")
- **币种**: 99.99% 为人民币 (`currencyunit=1420`), 极少数为美元 (`1000`)

## 更新频率

- 官方: 季更新 (随年报/半年报/季报披露而更新, 信息源自定报、招股说明书、审计报告等)
- 本地: `gild_export.py` 按年分块导出 (`year_start=1998`, `chunksize=200000`, 按 `EXTRACT(YEAR FROM t.EndDate) = :year` 切片) + `incr.parquet` 增量 (按 `InfoPublDate >= ?` 拉取最新披露)

## 业务唯一性

| 业务唯一键 | 说明 |
|---|---|
| `(secucode, enddate, classification, sn, infopubldate)` | **物理唯一键** — 同一行明细的最新事实版本; 同一 `(secucode, enddate, classification, sn)` 可对应多次披露 (公司更正分类/补充明细), 由 `infopubldate` 区分版本 |
| `(secucode, enddate, classification, sn)` | **业务键** — PIT 消费时取 `infopubldate` 最大 (或 `≤ asof_date` 最近) 的版本 |

⚠ **同键多版本极常见**: 例如平安电子 (000016) 在 2025-04-15 首披露 2024 年报"消费电子行业/半导体及存储芯片行业"分类, 2026-04-29 重新分类为"彩电/白电/PCB"四档. 两个版本 `(secucode='000016', enddate='2024-12-31', classification=10)` 下 `sn=1..N` 都对应不同的 `project` 值, 必须按 `infopubldate` 去重选最新. **下游消费一定要按 (secucode, enddate, classification, sn, infopubldate) 去重再做 PIT 切片**.

⚠ **incr.parquet 与年文件重叠**: `incr.parquet` (~10 万行) 覆盖最新披露窗口, 大概率与对应年文件存在 `(secucode, enddate, classification, sn, infopubldate)` 重复 (公司就同一披露事件再发一次更新), 消费侧需 `drop_duplicates(keep='last')`.

## 数据组织形式

**OOTV (Object × Object × Time × Variable)** —— 公司 × 报告期 × 分类项 × 数值变量

- **Object 1 (主体)**: `secucode` × `exchange` (A 股全市场, 含科创板 688/689; 不含北交所 8xxx)
- **Object 2 (分类项)**: `classification` × `sn` × `project` (即业务明细行, 树形结构由 `level` + `parentname` 描述; `classification ∈ {10, 20, 30}` 决定该行属于行业/产品/地区维度)
- **Time**: `enddate` (报告截止日, 季频) + `infopubldate` (披露日, PIT 锚点)
- **Variable**: 收入/成本/利润/毛利率 (`mainoperincome / mainopercost / mainoperprofit / grossprofit`) + 上年同期值 (`*formeryear`) + 同比 (`*growrateyoy`, `grossprofityoy`, `grossprofitincrease`)

> 这与 OTV (Object × Time × Variable) 的最大区别: 同一公司同一报告期下, 因有"分类项"维度, 会展开为多行 (≈30~50 行/公司/报告期), 总行数 ≈ N公司 × M报告期 × K分类项. 不能简单 `set_index([secucode, enddate])` 来 unstack —— 必须先按 `classification + project` 聚合或筛选.

## 时间覆盖与频率

| 维度 | 覆盖 |
|---|---|
| 起始 | 1998-12-31 (官方 `LC_MainOperIncome` 自 1998 年起, 1998-1999 仅 18~30 行覆盖 2 家公司) |
| 主体数据起点 | 2000+ (2000 年 1178 家公司, 2010 年 2815 家, 2024 年 6162 家) |
| 最新 (本地) | 2026-03-31 (报告期), 披露窗口至 2026-05-12 |
| 频率 | 季频 (Q1/Q2/Q3/Q4, 即 0331/0630/0930/1231) |
| DateType | 固定 `3 = 期末累计` (字典 `LB=1074`) |
| 总行数 | ≈ 3,679,169 (含 incr) |
| 科创板占比 | 2024 年约 10.4% (19,476 / 187,165) |

## 目录结构

```
cn_eq_stock_main_oper_income/
├── 1998.parquet ~ 2025.parquet   # 按 EndDate 年份分区 (有效数据)
├── 2026.parquet                  # 当年 (持续追加)
├── 2027.parquet                  # 跨年余量 (空 schema 占位)
├── incr.parquet                  # 增量 (按 InfoPublDate 拉取最近披露)
└── README.md
```

## 字段定义

**官方主表 (LC_MainOperIncome) 共 37 列**, SQL 显式 SELECT 26 列 + 派生 1 列, 落地 **27 列**.
**STIB 表 (LC_STIBMainOperIncome) 共 33 列**, SQL 重命名对齐主表 (`SerialNumber → SN`, `MainOperIncoFormerYear → MainOperIncomeFormerYear`, `MainOperProfFormerYear → MainOperProfitFormerYear`, 缺失字段补 NULL: `RegionAndBusiness`) 后 UNION ALL 落同一文件.

剔除字段: `ID / CompanyCode / InfoSource / InfoSourceCode / InsertTime / XGRQ / UpdateTime / JSID / Industry` (Industry 字段"暂不维护").

| 列名(官方) | 列名(本地) | 类型 | 可空 | 中文名 | 备注 | 是否导出 |
|---|---|---|---|---|---|---|
| `ID` | — | number(19) | N | ID | 主键 (内部 ID) | ✗ |
| `CompanyCode` | — (JOIN) | number(10) | N | 公司代码 | [注 1] 关联 `SecuMain.CompanyCode` 取交易代码; 本地已 JOIN 后落 `secucode` | ✗ |
| `SecuMarket` | `exchange` | number | N | 交易所 | 派生: `83→SH / 90→SZ` | ✓ |
| `SecuCode` | `secucode` | varchar2(10) | N | 证券代码 | 6 位数字 (含 688/689 科创板) | ✓ |
| `InfoPublDate` | `infopubldate` | date | Y | 信息发布日期 | **PIT 锚点**; STIB 表为 N (100% 有值), 主表官方 value_rate=99.82% 但本地实测无空 | ✓ |
| `EndDate` | `enddate` | date | N | 截止日期 | 报告期截止日 (0331/0630/0930/1231) | ✓ |
| `DateType` | `datetype` | number(10) | Y | 日期类型 | [注 2] 固定 `3 = 期末累计`; STIB 表字典限 `IN (2,3)` 但实测全为 3 | ✓ |
| `InfoSource` | — | varchar2(100) | Y | 信息来源 | 内部维护字段 | ✗ |
| `InfoSourceCode` | — | number(10) | Y | 信息来源编码 | 内部维护字段, 关联 `LB=2181` | ✗ |
| `IfMerged` | `ifmerged` | number(10) | Y | 合并标志 | [注 3] 已硬过滤 `=1` (合并报表) | ✓ |
| `IfAdjusted` | — | number(10) | Y | 调整标志 | [注 4] 已硬过滤 `=2` (未调整); STIB 表无此字段 | ✗ |
| `Classification` | `classification` | number(10) | Y | 分类方式 | [注 5] `10=按行业 / 20=按产品 / 30=按地区`; 硬过滤 `IN (10,20,30)` | ✓ |
| — (CT_SystemConst JOIN) | `classification_name` | str (派生) | Y | 分类方式名称 | 派生: `10→按行业 / 20→按产品 / 30→按地区` | ✓ |
| `CurrencyUnit` | `currencyunit` | number(10) | Y | 货币单位 | [注 6] 99.99% 为 `1420=人民币元`, 极少数 `1000=美元` | ✓ |
| `SN` / `SerialNumber` | `sn` | number(10) | Y | 序号 | 同一 EndDate + Classification 下的行序; STIB 源字段为 `SerialNumber`, SQL 重命名为 `SN` | ✓ |
| `Project` | `project` | varchar2(255/200) | Y/N | 经营项目名称 | **业务文本字段** (地区/产品/行业原文); 含"合计""其他业务""境内""境外""华东"等; 2024 年按地区维度共 ~3081 种取值; "其他业务"展示原文披露的其他业务收入/成本 (与主营业务区分列示) | ✓ |
| `Level` | `level` | number(10) | Y | 所属层级 | [注 7] `0=合计 / 1=一级明细 / 2=二级明细 / 3..N=更深层 / 99="其中项" 不参与求和` | ✓ |
| `ParentName` | `parentname` | varchar2(255) | Y | 上级科目名称 | 树形结构父节点 (`合计` 对应空, 一级明细对应"合计", 依次类推) | ✓ |
| `RegionAndBusiness` | `regionandbusiness` | number(10) | Y | 地区与业务性质 | **官方字典明确"暂不维护"**, 实测空率 63~65%, 保留备查; STIB 表无此字段, 本地补 NULL | ✓ |
| `MainOperIncome` | `mainoperincome` | number(19,4) | Y | 主营业务收入(元) | 该分类项当期主营业务收入 | ✓ |
| `MainOperCost` | `mainopercost` | number(19,4) | Y | 主营业务成本(元) | 该分类项当期主营业务成本 | ✓ |
| `MainOperProfit` | `mainoperprofit` | number(19,4) | Y | 主营业务利润(元) | [注 8] 优先原文披露值; 否则计算 `MainOperIncome - MainOperCost` (仅当 Income > 0) | ✓ |
| `GrossProfit` | `grossprofit` | number(14,8) | Y | 毛利率 | [注 9] 优先原文披露值; 否则 `(Income - Cost) / ABS(Income)` (仅当 Income > 0) | ✓ |
| `MainOperIncomeFormerYear` / `MainOperIncoFormerYear` | `mainoperincomeformeryear` | number(19,4) | Y | 上年同期主营业务收入(元) | STIB 源字段名截断为 `MainOperIncoFormerYear`, SQL 重命名 | ✓ |
| `MainOperCostFormerYear` | `mainopercostformeryear` | number(19,4) | Y | 上年同期主营业务成本(元) | — | ✓ |
| `MainOperProfitFormerYear` / `MainOperProfFormerYear` | `mainoperprofitformeryear` | number(19,4) | Y | 上年同期主营业务利润(元) | STIB 源字段名截断, SQL 重命名 | ✓ |
| `GrossProfitFormerYear` | `grossprofitformeryear` | number(14,8) | Y | 上年同期毛利率 | 优先原文值; 否则按上年值算 | ✓ |
| `MainIncomeGrowRateYOY` | `mainincomegrowrateyoy` | number(18,4) | Y | 主营业务收入同比 | `(Income - FormerIncome) / ABS(FormerIncome)` | ✓ |
| `MainICostGrowRateYOY` | `mainicostgrowrateyoy` | number(18,4) | Y | 主营业务成本同比 | `(Cost - FormerCost) / ABS(FormerCost)` | ✓ |
| `MainProfitGrowRateYOY` | `mainprofitgrowrateyoy` | number(18,4) | Y | 主营业务利润同比 | `(Profit - FormerProfit) / ABS(FormerProfit)` | ✓ |
| `GrossProfitYOY` | `grossprofityoy` | number(18,4) | Y | 毛利率同比 | `(Gross - FormerGross) / ABS(FormerGross)` | ✓ |
| `GrossProfitIncrease` | `grossprofitincrease` | number(14,8) | Y | 毛利率比上年同期增减 | `Gross - FormerGross` (绝对差, 非比例) | ✓ |
| `InsertTime` | — | date | Y | 发布时间 | 内部维护字段 | ✗ |
| `XGRQ` / `UpdateTime` | — | date | N | 修改日期 | 行级更新时间, 内部维护 | ✗ |
| `JSID` | — | number(19) | N | JSID | 内部序列 | ✗ |
| `Industry` | — | number(10) | Y | 所属行业 | 官方明确"暂不维护" | ✗ |

## 备注汇总

| 编号 | 字段 | 内容 |
|---|---|---|
| 注 1 | `CompanyCode` | 公司代码 (CompanyCode): 与"证券主表 (SecuMain)"中的"公司代码 (CompanyCode)"关联, 得到上市公司的交易代码、简称等. |
| 注 2 | `DateType` | 日期类型: 关联 `CT_SystemConst LB=1074`. 本表实测全部为 `3 = 期末累计`. STIB 表字典限 `DM IN (2,3)` (季度/期末累计), 实测亦全为 3. |
| 注 3 | `IfMerged` | 合并标志: 关联 `LB=1189`, `1=合并 / 2=母公司 / 3=合并调整 / 4=母公司调整 / 5=合并修正前 / 6=母公司修正前 / 7=专项合并`. **本地硬过滤 `=1`**. STIB 表字典固定 `1=合并报表 / 2=母公司报表`. |
| 注 4 | `IfAdjusted` | 调整标志: 关联 `LB=1188`, `1=是 / 2=否 / 3=前 (2010 后废弃)`. **本地硬过滤 `=2`**, 与三张报表保持一致. STIB 表无此字段. |
| 注 5 | `Classification` | 分类方式: 关联 `LB=1046`. 主表字典 `DM IN (10,20,30)`: `10=按行业 / 20=按产品 / 30=按地区`. STIB 表字典 `DM NOT IN (50)` 含 `40=按缴费方式 / 60=按销售模式 / 70=按品牌 / 80=按渠道模式`, **但 SQL 已通过 `cst_cls.DM = t.Classification AND cst_cls.LB = 1046` 自然过滤** (实测落地全部 ∈ {10, 20, 30}). |
| 注 6 | `CurrencyUnit` | 货币单位: 关联 `LB=1068`, 完整代码表见官方字典. 本表 99.99% 为 `1420=人民币元`. |
| 注 7 | `Level` | 所属层级: `0=合计`; `1=一级明细`; `2=二级明细`; `3..N=更深层细分`; `99="其中项"`, 该层级**不参与求和**, 下游聚合时需特殊处理 (排除). |
| 注 8 | `MainOperProfit` | 主营业务利润: 优先取原文披露值; 如未披露则计算 `主营业务收入 - 主营业务成本` (仅当主营业务收入 > 0). |
| 注 9 | `GrossProfit` | 毛利率: 优先取原文披露值; 如未披露则计算 `(主营业务收入 - 主营业务成本) / ABS(主营业务收入)` (仅当主营业务收入 > 0). |

## 已知限制

- [matrix-build 注意 2026-05-29] raw 是公司 x 报告期 x 分类项的 OOTV 主营构成。转 matrix 时必须保留分类项维度或先定义聚合口径；分类项缺失不能被旧分类 ffill。
- **市场范围仅 A 股 SH/SZ** — SQL 硬过滤 `SecuCategory=1 AND SecuMarket IN (83, 90)`. 北交所 (8xxx) 不在覆盖范围, B 股/H 股亦不在.
- **PIT 同键多版本极常见** — 同一 `(secucode, enddate, classification, sn)` 可对应多个 `infopubldate` (公司在不同披露事件里重新分类/更正/补充明细). 消费侧**必须按 (secucode, enddate, classification, sn, infopubldate) 去重 + 取最新版本**, 否则会重复求和.
- **`incr.parquet` 与年文件重叠** — 增量按 `InfoPublDate` 拉取最近披露窗口 (~ 10 万行), 与对应年文件存在重复, 合并时需 `drop_duplicates(subset=[...,'infopubldate'], keep='last')`.
- **Project 是自由文本** — 同一含义可能有多种写法 ("境内"/"国内"/"中国大陆"; "境外"/"国外"/"海外"; "华东"/"华东地区"), 海外收入/分地区统计因子需先做**文本规范化映射** (建议建一张 `region_alias.yaml` 由 strategy/factor 层维护).
- **`Level=99` "其中项" 不可求和** — 上游已用 `Level=0` 行做合计, 下游做汇总时**只能用 `Level=1`** (一级明细) 或 `Level=0` (合计) 之一, 否则会重复.
- **`RegionAndBusiness` 字段无效** — 官方字典明确"暂不维护", 实测空率 63~65%, 不能用于判断地区/业务性质, **必须从 `project` 文本判断**.
- **`Industry` 字段未导出** — 同样"暂不维护", 行业归属请走 `cn_eq_stock_industry/` (聚源 `LC_ExgIndustry` 等行业分类表).
- **`DateType` 实测全 3** — 字典上有月度/季度等多种取值, 但本表实际只有 `3=期末累计` (季报披露的累计值, Q3 = 前三季度累计, 而非单季). 下游需要单季值时要自行做差.
- **STIB 表字段差异已对齐** — SQL 内 `SerialNumber → SN`, `MainOperIncoFormerYear → MainOperIncomeFormerYear`, `MainOperProfFormerYear → MainOperProfitFormerYear`, `RegionAndBusiness` 补 NULL. 消费侧不需感知, 但若直连 Oracle 取 STIB 表需自行对齐.
- **早期年份数据稀疏** — 1998 仅 18 行 (2 家公司), 1999 仅 30 行, 1990~1997 不存在. 2000 年起才进入正常覆盖 (1178 家公司).

## 使用示例

```python
import pandas as pd
import glob

# 1) 读全量 (年份 + incr 合并, 按 PIT 业务键去重)
base = '.data/raw/gild/cn_eq_stock_main_oper_income'
years = [pd.read_parquet(p) for p in sorted(glob.glob(f'{base}/2*.parquet'))]
incr  = pd.read_parquet(f'{base}/incr.parquet')
df = pd.concat(years + [incr], ignore_index=True)
df = df.drop_duplicates(
    subset=['secucode','enddate','classification','sn','infopubldate'],
    keep='last'
)

# 2) PIT 切片 — 取 asof_date 之前最新披露
def pit_snapshot(df, asof: str):
    d = df[df['infopubldate'] <= asof].copy()
    # 同一业务键取 infopubldate 最大
    d = d.sort_values('infopubldate').drop_duplicates(
        subset=['secucode','enddate','classification','sn'], keep='last'
    )
    return d

snap = pit_snapshot(df, '2024-12-31')

# 3) 按地区维度 + 取一级明细 (不含 Level=99 其中项, 不含 Level=0 合计)
region_detail = snap[
    (snap['classification'] == 30) &
    (snap['level'] == 1)
]

# 4) 海外收入占比 — Project 文本归一化 (示例)
def is_overseas(p: str) -> bool:
    if not isinstance(p, str): return False
    return any(k in p for k in ['境外','国外','海外','外销','出口','overseas'])

region_detail['is_overseas'] = region_detail['project'].apply(is_overseas)
total_inc = region_detail.groupby(['secucode','enddate'])['mainoperincome'].sum()
overseas_inc = (region_detail[region_detail['is_overseas']]
                .groupby(['secucode','enddate'])['mainoperincome'].sum())
overseas_ratio = (overseas_inc / total_inc).rename('overseas_revenue_ratio').reset_index()

# 5) 按产品维度 — 取一级明细的合计行做主营拆分
product_split = snap[
    (snap['classification'] == 20) &
    (snap['level'] == 1)
][['secucode','enddate','project','mainoperincome','grossprofit']]
```

下游使用: `global_pricing_power_v2` 策略关注 **按地区** 维度 (Classification=30), 取 Project 含"境外/国外/海外/外销/出口"的明细行做海外收入占比因子.
