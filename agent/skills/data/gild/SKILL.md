---
name: gild
description: 聚源数据库 (JYDB) 数据运维工具。用户已合规购买聚源金融数据服务并享有完整使用授权，数据仅用于内部量化研究，不做二次分发或对外销售。聚源为本地落地数据库（Oracle），Agent 通过数据字典定位表+生成 SQL，由用户在授权网络环境手动搬运数据到本地缓存。触发词：/auto-data:gild
argument-hint: [数据需求描述]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
phase: forward
depends-on: ["用户在授权 Oracle 环境可执行 gild_export.py 并把 packages 邮件搬运回本地"]
produces:
  - ".data/raw/gild/<dataset>/{year}.parquet (by_year)"
  - ".data/raw/gild/<dataset>/all.parquet (snapshot)"
  - ".data/raw/gild/FIELD_INDEX.md (扫描派生)"
  - "data/pipeline/registry.yaml (条目更新)"
---

# /auto-data:gild — 聚源数据库 (JYDB) 数据运维


## 🚨 P0 — 全表导出铁律 (2026-09-04 确立, 用户裁定)

**任何导出脚本的 SQL 一律全表导出, 禁止在库侧做业务维度裁剪** —— 无论用户的需求描述得多具体
("我只要 A 股" / "只要近五年" / "只要主板")。需求的具体性决定**导哪张表**, 不决定**导表的哪一部分**。

### 禁止 (会造成本地数据残缺)

| ❌ 反模式 | 后果 |
|---|---|
| `WHERE SecuCategory / SecuMarket / Exchange / ReportArea` 等业务维度过滤 | 整类证券/市场/地区从缓存中消失 |
| `WHERE 日期 >= '某年'` 下界截断 | 历史被砍, 且缓存里看不出砍了 |
| **`year_start` 配置项 / 全局 `YEAR_START` / CLI `--year-start`** | 同上, 只是换成引擎参数实现 —— **已整体移除**, 见下 |
| `WHERE SecuCode LIKE '前缀%'` | 整类标的消失 |
| **`JOIN` 证券主表** (SecuMain / US_SecuMain / HK_SecuMain) | 主表缺失的 innercode **静默丢行**, 无任何报错 |
| `CASE SecuMarket WHEN 83 ... WHEN 90 ... END` 只映射部分取值 | 未覆盖的市场变 NULL, 等于丢失标识 |
| `ROW_NUMBER` 去重子查询里用 `WHERE` 限定类别/市场 | 只有该类别/市场之外代码的主体被**整条丢弃** |

### 允许

| ✅ | 说明 |
|---|---|
| `WHERE EXTRACT(YEAR FROM x) = :year` | 分片机制, 不是裁剪 |
| `UpdateTime >= TRUNC(SYSDATE) - N` | 增量水位 |
| `LEFT JOIN` 证券主表 | 取展示列, 主表缺失时保留事实行 |
| `ROW_NUMBER` 去重 | 但选取偏好必须写成 **ORDER BY 优先级**, 不能是 WHERE 硬过滤 |
| 把判别列 SELECT 出来 | `SecuCategory` / `SecuMarket` / `Exchange` 必须出现在输出中, 供消费端过滤 |

### ⛔ 禁止 year_start —— 起点只能来自库实测 (2026-09-06 用户裁定)

`year_start` 是**通过引擎参数实现的范围截断**, 与 SQL 里的 `WHERE 日期 >= 'x'` 完全等效。
铁律最初只禁了 SQL 里的写法, 漏了这个入口, 结果照样出事:

| 事故 | 后果 |
|---|---|
| 美股财务表按数据字典"近 5 年"猜 `year_start=2010` | 实际有 **1980 年起**的数据 → **静默砍掉 30 年** |
| 50 个 by_year 数据集未声明, 静默继承全局 `YEAR_START=1990` | 港股行情字典 1980 起却实导 1990, 缺 10 年 |

**只要这个配置项存在, 就一定有人 (包括 agent) 按字典声明或直觉去填**, 而字典声明反复被证明不可信
(复权表"没有"、指数成分"不含美股"、财务"近5年" —— 全错)。所以不是"填对值", 而是**删掉这个概念**。

**现行机制**: 四个 export 脚本 (`gild` / `gogoal` / `mkt` / `wind`) 已全部移除:
- ❌ 全局 `YEAR_START` 常量
- ❌ DATASETS 里的 `"year_start": N`
- ❌ CLI `--year-start` 参数

起点由 `_probe_min_year()` 在导出前跑一次 `SELECT MIN(<日期列>) FROM <主表>` 得到。
**探测失败 (表不存在 / 解析不出日期列 / 无权限) 就跳过该数据集并报错, 绝不回退到任何默认年份** ——
宁可不导, 也不静默截断。

> 保留的不是配置项: SQL 里的 `:year` / `:year_start` / `:year_end` **绑定参数**是按年分片的
> 实现机制 (每年填入区间), 与"从哪年开始扫"无关, 必须保留。`--year-end` 是上界 (默认当前年+1),
> 不造成历史截断, 也保留。

**新增 by_year 数据集时**: 不要写 `year_start`, 写了会被审计判为违规。若该数据集的 SQL 形态特殊、
`_probe_min_year` 解析不出日期列, 应**改进探测函数**使其覆盖该形态, 而不是退回去填一个年份。

### 为什么是铁律

**库侧裁剪的后果在本地缓存里不可见** —— 缓存只显示"导出了什么", 不显示"被裁掉了什么"。
agent 看缓存推断源表覆盖, 会得出**系统性错误结论**, 且这种错误无法靠检查缓存发现。

> 2026-09-04 实例: `_sql_index_members` 的 `WHERE stk.SecuMarket IN (83, 90)` +
> `JOIN SecuMain`, 让 agent 查缓存见 `stockexchange` 只有 SH/SZ, 就断言"聚源
> `LC_IndexComponent` 不含美股指数成分" —— 这是循环论证, 被用户当场纠正。

### 主表也要全量

`SecuMain` / `US_SecuMain` / `HK_SecuMain` 等各市场证券主表**自身**同样按本铁律全量导出,
不按类别/市场/上市状态裁剪 —— 它们是所有关联的枢纽, 主表残缺会连带下游全部数据集。

### 例外流程

若确有必须裁剪的理由 (如全导会产生亿级行且明确无消费场景), **必须 AskUserQuestion 由用户裁定**,
并在数据集 README 与 raw_registry 的 description 中显式标注裁剪范围 —— 不允许 agent 自行决定。

### gild_export.py 改造记录 (2026-09-04)

一次性清理:

| 项 | 数量 |
|---|---|
| 业务维度裁剪 (市场/类别/地区/InnerCode 段) | **81** |
| 范围截断 (时间下界 / 交易所 / 代码前缀) | **7** |
| 口径裁剪 (财报 IfMerged·IfAdjusted / 统计周期 / 合约类型 / 席位排名 / 行业标准 等) | **32** |
| `INNER JOIN` 证券主表 → `LEFT JOIN` | **66** |
| 不完整 `CASE SecuMarket` 映射补全 (补 81=BJ / 89=IB / 18=NQ, ELSE 保留原值) | **35** |
| `ROW_NUMBER` 硬过滤 → 排序优先级 | **4** (含财报三大表共用的 `_sm_subquery_a_share`) |
| 补判别列 (`secucategory` / `secumarket` / `ifreal` / `ifadjusted` 等) | **62** |

> ⚠️ **影响面: 121 个数据集里 99 个的 SQL 发生变化**, 此前这些本地缓存**都是残缺的**。
> 其中 `_sm_subquery_a_share` 被 fininfo / derived / notes 全域复用, 其
> `SecuMarket IN (83, 90)` 导致**所有财报数据缺北交所**。
> 完整清单与重导方案见 [[REIMPORT_PLAN_20260904|重导计划]]。

### 🚨 事故: 删裁剪时把 WHERE 关键字一并删掉 → 年份过滤静默失效 (2026-09-05)

**删 WHERE 里的条件时, 绝不能整行删掉 `WHERE ...`** —— 若该 WHERE 还有后续 `AND` 行,
`WHERE` 关键字消失后那些 `AND` 会挂到**上一个 JOIN 的 ON 子句**上:

```sql
-- 原始
LEFT JOIN CT_SystemConst cst_src ON cst_src.DM = t.InfoSourceCode AND cst_src.LB = 2181
WHERE t.IfMerged = 1 AND t.IfAdjusted = 2        ← 删掉这一整行
  AND EXTRACT(YEAR FROM t.EndDate) = :year
-- 结果: AND EXTRACT(...) 成了 cst_src 那个 LEFT JOIN 的 ON 条件
```

**LEFT JOIN 的 ON 条件不过滤左表**, 所以年份过滤完全失效, **每年都在导出整张表**,
且不报任何错。实测 PIT `bs` 1990 年: 正常 **46 行** → 事故版 **1,323,102 行**。
`FROM x\n AND ...` 的形态更直接 —— 语法错误当场报错 (`yield_curve` 即此类)。

影响 **27 个数据集** (财报三大表全系 / 港股财报 / 期权期货 / 龙虎榜 / 资金流 / 一致预期…),
已全部修回 `WHERE`, 并逐个与改造前对比确认年份过滤列一致。

**正确姿势**: 按**条件级**解析 WHERE 子句 (按 `AND` 切分、逐条判定、再重建
`WHERE c1 AND c2`), 而不是对 `WHERE ...` 做整行字符串替换。若删完无条件剩余才整个去掉 WHERE。

**检查脚本必须校验条件位置, 不能只查文本**: 年份/水位条件必须出现在 `WHERE` 之后;
`FROM`/`JOIN` 行后不得直接跟 `AND`。只查"空 AND"抓不到这类事故。

### 配套修复: 单年一次性载入导致内存/带宽打满 (2026-09-05)

改造放开口径维度后财报行数翻倍, 暴露出既有缺陷: `export_by_year` **分年循环没问题, 但单年内
`chunksize=None` 时走 `pd.read_sql(...)` 一次性把整年结果载入内存** (PIT 财报 224 列 × 单年数十万行),
且单条 SELECT 无节流会拉满带宽。`export_snapshot` 同样是一次性载入且**根本没有流式分支**。

修复: 按表宽度分级给 **92 个数据集**补 `chunksize` (≥150 列 → 5 万行 / ≥80 列 → 8 万 /
≥30 列 → 15 万 / 其余 → 30 万, 目标单 chunk 峰值 < ~300MB), 并为 `export_snapshot` 增加流式分支。
现仅 `stock_adj_factor` / `dividend` 两个走非流式 (需 STIB read-back concat, 各自 <4MB 无风险)。

**保留的条件** (逐条确认过不是裁剪): 年份分片 `:year` / 增量水位 `SYSDATE` /
`rn = 1` 去重 / **数据集定义域** (`d.IndicatorCode IN (...)` —— `usd_index` 就是美元指数,
删了它就变成全库宏观表) / **JOIN ON 条件** (`stib.TradingDay = t.TradingDay`) /
LEFT JOIN 后的 `COALESCE(...) IS NOT NULL` 保护。

### 🚨 事故: `alias.*` 让 UNION ALL 的正确性取决于远端物理表结构 (2026-09-08)

p4 批次 **63 个失败全部**出自这一类, 三个数据集: `notes_bs` × 31 年、`notes_is` × 31 年、`stock_basic`。
主板 + 科创板 (STIB) 用 `UNION ALL` 合并时, 主板侧写 `t.*`, STIB 侧写显式列清单 —— 这看似省事,
实则把两件事交给了本地看不见的远端表结构:

| 交给远端的东西 | 一变就炸 | 实际错误 |
|---|---|---|
| **列数** | 聚源给主板表加一列, STIB 没加 | ORA-01789 |
| **列序** | `t.*` 按物理列序展开, 与手写的 STIB 顺序对不上 | ORA-01790 |
| **列名** | `t.*` 给的是 `ENDDATE`, 不是 `end_date` | ORA-00904 |

三条实际都踩了:

1. **列序错位** — `LC_BalanceSheetPSCN` 物理序是 `InfoSource(5) InfoSourceCode(6) IfMerged(7)`,
   STIB 侧却按 `IfMerged / InfoSource / InfoSourceCode` 写 → 第 5 位 VARCHAR2 撞 NUMBER。
2. **外层 ORDER BY 用 snake_case** — `ORDER BY secu_code, end_date, item_code`, 但只有 `secu_code`
   有显式 `AS`; `end_date`/`item_code` 来自 `t.*`, 展开的是无下划线的 `ENDDATE`/`ITEMCODE`。
3. **只给一侧加列** — `stock_basic` 批量补判别列时锚点是 `CASE ... AS exchange,`, 主板分支命中,
   STIB 分支写的是硬编码 `'SH' AS exchange,` 没命中 → 单侧多两列。

**正确姿势**: `UNION ALL` 的**每一侧都必须是显式列清单 + snake_case 别名**, 顺序在代码里写死。
禁止在 UNION ALL 分支里用 `alias.*`。这样聚源日后加列也只是少导一列 (由列补拉流程发现),
而不是整个数据集连续 31 年全军覆没。

**顺带**: 改写时发现 STIB 独有的 `IfAdjusted` 被原 SQL 直接丢弃 —— 违反全表导出铁律, 已补回
(主板侧 `CAST(NULL AS NUMBER(10))`)。

**检查脚本已固化两条** (`check_export_sql.py` ⑦⑧, 反向注入四种破坏均能检出):
UNION ALL 两侧列数/列名逐位一致; 外层 `ORDER BY` 的列必须是显式别名。
注意两条都必须**按括号深度锚定**分支的 SELECT —— `stock_basic` 的 UNION 在 `WITH base AS (` 里
(深度 1)、`hk_index_basic` 的在子查询里, 取深度最小的 SELECT 会连外层最终 SELECT 一起算进来而误报。

### 🚨 事故: 只盘点了「目录形态」的包, 把单文件的 p3 整个漏掉 (2026-09-08)

搬运包有两种形态: `gild_packages_p{1,2,4}/` 是**目录**(内含 `gild_export.partNNN.bin` 分片),
而 p3 是单个 `gild_export_p3.tar.gz`。盘点脚本按 `gild_packages_p*` 遍历目录, p3 不匹配就被跳过,
而 `ls` 的输出里它明明是第一行。

**代价不是"少装了点数据"** —— p3 的数据(`margin_stat_1d` 17 文件)确实被 p4 原样覆盖(md5 逐文件相同)。
真正的损失是**诊断证据**:

| | p3 | p4 |
|---|---|---|
| 失败日志 | **242 个 / 15 个数据集** | 63 个 / 3 个数据集 |
| 远端表 DDL | **24 张(全部)** | 10 张(p3 的子集, p4-only 为空) |
| ORA 码可读 | 210/242 完整 | **0/63 全被截断** |

于是发生了两件本可避免的事:

1. **绕远路**: 我从 p4 日志里读不到 ORA 码(SQL 变长把码挤出了 3000 字截断), 于是花了很长时间做
   静态推断; 而 p3 的 `notes_bs` 日志尾部**白纸黑字写着 `ORA-00904`**, 31 份全都有。
2. **归因错误**: 我据 p4 的 SQL 断定"列序错位 → ORA-01790 是根因"。实际对比 p3/p4 两版 SQL:
   p3 版 STIB 分支是 `InfoSource, InfoSourceCode, IfMerged` —— 与主板物理序**完全一致**;
   p4 版才是 `IfMerged, InfoSource, InfoSourceCode`。**列序错位是 p3→p4 之间我自己改出来的回归**,
   不是原始故障。原始故障自始至终只有一个: 外层 `ORDER BY` 用 snake_case 而内层是 `t.*`。

**规矩**:
- 盘点搬运包一律按**文件系统实际清单**遍历(`ls ~/Downloads/data/`), 不按命名模式 glob;
  形态不同(目录/tar.gz/单分片)只影响读法, 不影响它是不是一个包。
- 失败日志是**第一手证据, 优先于任何静态推断**。动手推断前先把所有批次的 `_failures/` 找齐,
  按 ORA 码分类; 同一数据集在不同批次的日志要**交叉比对**(SQL 也存在 JSON 里, 能直接 diff 出回归)。
- 定位到根因后, 回头确认它是**原始故障**还是**自己后来引入的**, 两者的复盘结论完全不同。

### 🚨 「本实例没有」≠「聚源没有」(2026-09-08 再犯)

p3 日志实测 5 张表 `ALL_TABLES` + `ALL_VIEWS` 双查为 0 (ORA-00942):
`ED_ProducerPIForMP` / `ED_IndustryProduction` / `US_CompanyInfo` / `US_ADRRatioChange` / `US_ConceptComponent`。

我一度表述成"远端确认不存在"。但这 5 张表**在聚源官方数据字典里全都有完整列清单**
(table_id 560 / 577 / 895 / 2846 / 897)。所以正确表述是「**本实例缺失或未授权**」——
前者可以找聚源开权限, 后者只能换数据源, 处置方向完全相反。核实成本只是一条 grep。

> 这与 2026-09-04 那次「用被 `WHERE SecuMarket IN (83,90)` 裁剪过的缓存证明 LC_IndexComponent
> 不含美股」是同一类错误: **把自己观测面的边界当成了世界的边界**。

**连带影响必须全库扫**, 不能只看主表: 这 5 张表被 8 处引用, 其中
`us_company_changes` 只是 `LEFT JOIN US_CompanyInfo` 取一个 `EngName` 解码列 ——
主表 `US_CompanyChanges` 实际存在(18 列), **去掉这个 JOIN 就能正常导出**, 它是可修的 SQL 问题,
不是数据可用性问题。把它和 `ppi` 这类真·缺表并列, 会让下一轮继续白跑。

处置: `UNAVAILABLE_TABLES` 登记表 + 全量导出时自动跳过, `--only` 点名时仍尝试(用来复查权限)。
**不删 DATASETS 定义** —— 权限开通后去掉登记即可恢复; 删了就丢失「我们要过这个数据、SQL 长什么样」的记录。

### 🚨 事故: 失败日志的 ORA 码被 SQL 挤掉 (2026-09-08)

`capture_failure()` 原来存 `str(err)[:3000]`。pandas 的异常格式是
`Execution failed on sql '<整条 SQL>': <真实错误>` —— **SQL 在前, ORA 码在后**。
`notes_is` 的 SQL 长 2985 字, 错误码正好落在第 3013 字, 被截断切掉 **13 个字符**,
于是 62 个失败 JSON 里一个 ORA 码都没有, 只能靠静态推断。

修法: `_err_digest()` 三层保底 —— ① 正则单独抠出所有 `ORA-\d{5}` 及其后 200 字 (绝不丢)
② 头 1500 字 ③ 尾 800 字, 另存 `err.orig` (原始 DBAPI 异常)。
`SUMMARY.md` 里改为**先列 ORA 码**再列异常类型。

> 这次能定位, 靠的是 `capture_failure()` 抓回的 `ALL_TAB_COLUMNS` 真实列结构
> (主板 26 列 / STIB 25 列、逐列类型) —— 自动抓 DDL 的价值在此: 本地字典与远端实例
> 存在版本差异, **只有远端实测能定音**。

## 📦 raw 存储形态: 按聚源原表 (2026-09-09 用户裁定)

`.data/raw/gild/` 从「JOIN 后的业务宽表」改为「**聚源原表镜像**」:

| | 旧 | 新 |
|---|---|---|
| 目录 | `cn_eq_stock_fininfo/notes_bs/2024.parquet` | `LC_BalanceSheetPSCN/2024.parquet` |
| 列名 | `end_date` (snake_case) | `EndDate` (字典原名) |
| JOIN 列 | 含 `secu_code` / `*_name` 解码列 | **全部丢弃**, 用时在 DuckDB 里 JOIN |
| 与字典 | 对不上 (一个数据集可能 UNION 两张表) | **1:1** |

理由: 字典即 schema 文档, 表名列名一致就能直接照着聚源官方文档写 SQL;
JOIN 列是导出时的便利产物, 存起来既冗余又让「这张表到底有哪些列」失去权威答案。
维表 (`SecuMain` / `CT_SystemConst` 等) 都已作为 `dim_*` 独立落地, JOIN 随时能做。

转换脚本 `build_gild_new.py`, 验收脚本 `verify_gild_new.py` (四道门全绿才可替换)。

### 列归属怎么判 (三条依据, 按优先级)

**不能只看当前 SQL** —— parquet 是历史多个版本 SQL 累积的产物: `cn_eq_stock_dividinfo`
有 52 列, 当前 SQL 只 SELECT 了 35 个主表列, 多出的 `id`/`inserttime`/`jsid` 是旧版导的。
所以:

1. 归一化后命中主表字典列 → 保留, **用字典原名** (大小写按字典)
2. SQL 里追溯到 `<主表别名>.<X>` → 保留, 用 X (实例有、字典没收录, 如 `PIT_QIncomeState` 105 列)
3. 追溯到**其他**别名 / `CASE ... AS` 计算列 → 丢弃 (JOIN 产物)

### 🚨 UNION 拆行: 两个分支必须共用同一个判据列

主板 + 科创板 `UNION ALL` 的数据集 (notes_bs / notes_is), 拆回两张源表要靠判据列。
自动推导依据: **分支 i 把某列写成 `CAST(NULL AS ...)` 而分支 j 是真实列** →
`X IS NULL` 的行归 i, `X IS NOT NULL` 的归 j。互斥且完备, 行数必然守恒。

**第一版让两个分支各找各的判据, 结果不互补**: 主板选中 `if_adjusted IS NULL`,
STIB 却选中 `info_source IS NULL` (STIB 侧把它写成 CAST(NULL)) —— 而 `info_source`
在主板本身就有空值, 于是主板一部分行被**同时算进两张表**, notes_bs 拆完多出 16 行。
修法: 两分支共用同一列做二分。验收门 ① 就是防这个 —— 行数不守恒直接判失败。

> 残留误差: 若判据列在 j 侧本身也有空值, 那些行会被误分到 i (只错分, 不重复)。
> 所以优先选 j 侧当判别用的列 (如 `IfAdjusted`), 它们通常非空。

### 只以 JOIN 身份出现的表会整个丢失

按主表提取后, `LC_StockArchives` / `LC_STIBStockArchives` 没有任何数据集会产出它们本体
（只在 `stock_basic` 里被 JOIN），公司名称/法人/注册资本/行业等 40 多列全部拿不到。
已补成 `dim_lc_stockarchives` / `dim_lc_stibstockarchives` 直取原表。

**新增 JOIN 维表时必须同步登记 `dim_*`**, 否则那张表的数据在 raw 层就是黑洞。

### 导出前: 先把清单对齐到实例 (2026-09-15 起必做)

**别拿本地那份聚源字典当表清单/列清单的事实源。** 上一轮 gild 导出来回折腾了一周,
根因就在这里 —— 字典与实例不一致, 而不一致只有在导完、落地、对账之后才暴露:

- `ED_ProducerPIForMP` 字典里有, 本实例根本没部署 → 每轮导出都报一次错
- `Bond_Code` / `LC_ShareStru` 等 6 张表, 实例比字典少 1–6 列 → 重导也拿不到

`--inventory` 只读 `ALL_TABLES` / `ALL_VIEWS` / `ALL_TAB_COLUMNS` / 表列注释 / 主键 /
索引这些数据字典视图, **不扫任何业务表**, 几秒到几分钟就能拿到"这个实例真实长什么样":

```bash
python3 snapshot_gild_db.py --inventory              # 全部非系统 schema
python3 snapshot_gild_db.py --inventory --owner JYDB # 限定 schema
```
→ 产出 `gild_db_inventory.json`, 搬回本机。**表清单与列清单以它为准**;
它也给出索引首列 —— 决定某张表按年分片走不走 range scan, 直接决定导出是几小时还是几天。

### 与聚源库对账 (改造后必做)

本地转换出来的东西对不对, **不能自己证自己** —— 必须拿聚源库的真身来比。两个脚本:

**① 在聚源环境跑**, 抓库侧快照 (自包含, 只依赖 oracledb, 可单独拷过去):

```bash
python3 snapshot_gild_db.py              # 131 张表: 结构 + 行数 + 分年行数 + 数值校验和
python3 snapshot_gild_db.py --quick      # 只要结构和总行数 (大表 COUNT 慢时先跑这个)
python3 snapshot_gild_db.py --resume     # 断点续跑, 每 10 张落一次盘
```
→ 产出 `gild_db_snapshot.json`, 搬回本机。

**② 在本机对账**:

```bash
.venv/bin/python3 agent/skills/data/gild/scripts/diff_gild_new.py \
    --snapshot ~/Downloads/gild_db_snapshot.json [--checksums]
```

结论分三级, **处置方式完全不同**:

| 级别 | 含义 | 怎么办 |
|---|---|---|
| **FATAL** | 本地有库里没有的列 / 某年本地行数**多于**库 | 转换逻辑有 bug, 必须先修脚本重跑 |
| **GAP** | 缺表 / 缺列 / 缺年份 / 行数少于库 | 数据没搬全 → 列入补拉清单 |
| **DRIFT** | 行数一致但数值 SUM 对不上 | 精度或类型问题, 查类型映射 |

**分年行数是最有用的一项** —— 本地按年分片存, 库侧 `GROUP BY EXTRACT(YEAR FROM 日期列)`
一次全表扫描就能逐年比对, 能精确定位"缺的是哪一年"而不是只知道"总数少了"。

**数值校验和只做 SUM 不做逐行比对**: 一次扫描, 而任何一个值错了 SUM 就对不上 ——
用最小的代价覆盖"数值被静默改动"这一类问题。

## ⚠ 字段查询硬约束

**通用规则见 `CLAUDE.md` "数据使用流程 → ★ raw 字段判断硬约束"**: 字段判断前必扫 `.data/raw/gild/FIELD_INDEX.md`, 不允许只读单表 README 外推. gild 特例: 行业分类有 `standard` 字段标识不同版本 (e.g. standard=9 旧申万到 2019, standard=38 新申万 1990-至今), 选错版本会导致样本截止. 财报分 `Q/MRQ/TTM` 多种汇总形态, 选错会导致单季度 vs 累计数据混淆.

## 🚨 P0 — 科创板数据分表必读 (更新 2026-04-28)

聚源对"国内上市公司数据库" (product 103) 与"科创板数据库" (product 489) **物理分表**。

**所有 A 股数据查询默认只覆盖主板/创业板/中小板, 不含科创板 (688xxx/689xxx)**：
- `LC_BalanceSheetAll` / `LC_IncomeStatementAll` / `LC_CashFlowStatementAll` —— 数据字典明确标注"不含科创板"
- `LC_DIndicesForValuation` / `LC_MainSHListNew` / `LC_SHNumber` / `QT_DailyQuote` / `QT_PriceLimit` / `LC_Dividend` / `QT_StockAdjustFactor` / `LC_ShareStru` / `LC_ExecutivesHoldings` / `LC_RewardStat` / `LC_LeaderPosition` / `LC_ExgIndustry` 等同理
- 科创板对应独立表 **`LC_STIB*`** (LC_STIBBalanceSheet / LC_STIBDailyQuote / LC_STIBMainSHList / ...)

### ✅ 架构决策 (2026-04-28): STIB 已合并到 gild_export.py 主流程

**不再需要独立的科创板补拉脚本**（`gild_starboard_backfill.py` / `gild_starboard_merge.py` 已废弃设计）。`agent/skills/data/gild/scripts/gild_export.py` 在导出时同时查询主板表 + 对应 STIB 表，合并后写入同一 parquet。

**统一导出流水线**:
```
远程 Oracle (主板 SQL + STIB SQL 同批) → 邮件搬运 → 本地导入 → (可选) 衍生刷新
```
- 远程: `python3 gild_export.py --only <keys>` → 主板 + STIB 自动合并, 输出 `gild_packages/*.bin`
- 本地 (全量): `agent/skills/data/gild/scripts/gild_import.py <收件目录>` → 直接归档到 `.data/raw/gild/`
- 本地 (增量): `agent/skills/data/gild/scripts/gild_merge_incr.py <收件目录>` → 将 `incr.parquet` 按年合并入缓存
- 本地 (衍生刷新): 若涉及 fininfo → 重跑 `data/pipeline/sources/gild/cn_eq_stock_fininfo_wind/`

**三类表处理策略** (在 gild_export.py 中的实现方式):

| 类型 | 主表 | 科创板数据 | gild_export.py 实现 |
|---|---|---|---|
| **A. 物理分表** | LC_BalanceSheetAll / QT_DailyQuote 等 | LC_STIBBalanceSheet / LC_STIBDailyQuote | DATASETS 条目同时含 `sql_fn` + `stib_sql_fn`; 导出引擎自动 concat 后写入同一文件 |
| **B. 跨市场表 + SecuCategory 过滤** | C_EX_Stock / C_EX_TargetPrice / LC_FreeFloat / LC_SpecialTrade | 与主板同表 | WHERE 去掉 `SecuCategory=1`; 无需 `stib_sql_fn` |
| **C. STIB 无 CompanyCode 的特殊表** | LC_LeaderPosition | LC_STIBLeaderPosition (无 CompanyCode) | `stib_sql_fn` 中 JOIN LC_STIBLeaderIntroduce 经 RID→ID 反查 CompanyCode |

**STIB 合并细节** (gild_export.py 内部逻辑):
1. **by_year 非分块**: STIB df 在内存中与主板 df concat → 写同一 parquet
2. **by_year 分块大表** (如 quote_1d): 主板分块写完后, 小批 STIB 数据 read-back concat → 覆写
3. **snapshot 快照**: 同内存 concat 方式
4. **增量 `-i N`**: `_sql_to_incremental()` 同样作用于 STIB SQL 模板, 产出含 STIB 的 `incr.parquet`
5. **年份守卫**: 科创板 2019-07-22 开板, `year < 2019` 时跳过 STIB 查询

**Agent 硬约束**:
1. **新增 A 股数据集时**, 在 `agent/skills/data/gild/scripts/gild_export.py` 的 DATASETS 条目中必须同时注册 `stib_sql_fn`（Type A）或修改 WHERE（Type B），禁止只导主板数据
2. **定位 A 股数据时**, 必须查 references/ 明确说明 STIB 对应关系
3. **排查 `.data/raw/gild/` 数据异常**时, 优先检查 688*/689* 覆盖率, 若为 0 且时间>2019-07 → 需用含 STIB 的新版 gild_export.py 重新导出该年份

**使用限制** (策略开发前必读):
1. 回测 2019-07-22 后, **必须**核验 `df[df.secu_code.str.startswith(('688','689'))]` 行数>0
2. 新增 A 股源表时, 必须同步在 `gild_export.py::DATASETS` 中登记 `stib_sql_fn`（或放宽 WHERE）
3. 定位已有 A 股数据时, **必须**查 references/tables_stock.md 的 STIB 对应关系
4. **字段差异遗留**: 合并后 bulletintype / accountingstandards / position (code) / sequencenumber 等字段科创板行为 NaN, 下游需处理
5. `cn_eq_stock_fininfo_wind/` 派生视图自动含科创板 (依赖 fininfo 已合并), 增量时需重跑衍生管道
6. **永久缺失**: `cn_eq_stock_suppcust` 科创板数据 (LC_STIBSuppCustDetail 聚源未落表)

**科创板独立库分组 (product 489)**:
- 基本资料 (490) / 行业板块 (491) / 分红融资 (492) / 股东股本 (493) / 公告资讯 (494) / 行情交易 (495)
- 财务报表 (496) / 报表附注 (497) / 财务指标 (498) / 财务衍生 (499) / 人力资源 (500) / 公司治理 (501)
- 产品供销 (504) / 核心技术 (505) / 重大事项 (507)

**详细数据集状态表 + 审计命令**: 见 `.data/raw/gild/README.md` "P0 — 科创板数据分表" 章节

---

## 🇺🇸 P0 — 美股口径必读 (2026-09-03 对接)

聚源美股库 (product 105) 已对接 **基本资料(157) 7 表 + 财务数据(158) 7 表 + 行情交易(159) 2 表 + 融资分红(160) 2 表 + 盈利预测(557) 3 表 + 行业板块(555) 2 表 + 公司行为(4065) 1 表 + 科目字典 1 表**，共 25 个数据集。完整表映射见 `references/tables_us_stock.md`。

### 三条硬约束

1. **secucode 不是主键** — 美股退市 ticker 会被新发行人复用 (主表实测 1,848 行重复)。所有美股表 unique_key 一律以 **`innercode`** 打头，跨表关联/拼历史行情必须用 innercode，secucode 只作展示。

2. **US_SecuMain 不等于美股** — 主表是"美国等境外市场"，含约 700 行非美交易所证券 (新加坡/台湾/澳洲等)，且 69,930 行中 OTC 占 48,053 行 (69%)。SQL **不在库侧裁剪市场**，保留 `secumarket` 列由消费端过滤：严格三大主板用 `secumarket IN (76, 77, 78)` (AMEX/NASDAQ/NYSE)，在市约 5,500 只。

3. **复权: 字典无因子表，但库内有未收录的复权行情表** (2026-09-04 实证) — `US_DailyQuote` 是未复权行情，数据字典里确实没有 `HK_AdjustingFactor` / `QT_StockAdjustFactor` 的对应物；但库里实际存在**字典未收录**的 **`US_AdjustedDailyQuote`** (复权后 OHLC × 复权类型，导出 key `us_stock_adj_quote_1d`)。probe 实测: **7024 万行 / 25,777 只 / 1980-07-28~2026-09-02**，比未复权行情早 10 年 —— **"2015 年前美股复权聚源做不了"的旧结论作废**，长历史复权不必再依赖 CRSP / FMP。复权类型 = `CT_SystemConst` LB=2311，实存只有 **1=前复权 (锚定最新日) / 2=后复权 (锚定上市首日)**，AAPL 2020-08-31 拆股窗口已证实。**列名是 `REHABILITYPE` 少一个 T**，按常规拼写会 ORA-00904。**7.3% 的行 innercode 不在 US_SecuMain，SQL 必须 LEFT JOIN**。复权语义已实证: `f(t)=∏(1-d/P_prev)×1/累计拆股比`，**含拆股 + 现金分红**（AAPL 24 次除息累乘与实测因子逐位相同），收益率意义上是税前全收益。**两条硬限制**: ① type=2 后复权因子逐日漂移 0.05~0.24% 且 open/close 不一致，**日频收益率一律用 type=1**；② type=1 前复权价的**绝对水平非 PIT 安全**（含未来分红，但收益率安全），用到价格水平的逻辑改用未复权价。三表自建链 (`US_Dividend` + `US_CapEvents` + `US_ADRRatioChange`) 转为交叉校验基准，现金分红金额等事件明细仍只能从那里拿。

4. **美股指数成分不在指数成分表里** (2026-09-04 查证) — 找标普500/纳指100/道指的历史成分，别去 `LC_IndexComponent` (key `index_members`)：实测那张表 2,568,237 行 `stockexchange` **只有 SZ/SH**；权重表里占 43.7% 的 `OTHER` 是**北交所** (920xxx) 不是美股；美股旗舰指数在指数主表有条目 (SPX/NDX/DJI/RUT/IXIC) 但**成分记录为 0**；美股库十大板块里根本没有"指数"分类。**正确位置是 `US_ConceptComponent`** (分类 555，key `us_stock_concept`)：`ConceptCode` (LB=1827) 的 **101=标普500 / 102=纳斯达克100 / 103=道琼斯工业 / 104=罗素1000**，带 `InDate`/`OutDate`，**含进出历史**。⚠️ 只有这 4 个，没有罗素2000/标普400/标普600。

5. **美股财务是 FactSet 体系, 与 A 股/港股不通用** (2026-09-05 接入) — 四张报表 + 估值指标都是**竖表** (`ItemCode` + `DataValue`)，科目中文释义要关联 `US_ItemCode`，**而该字典表数据字典标注「授权 ✗」**，导不出来就只能靠 `OriNameSubject` 英文原名。口径字段 `ReportType` (LB=1968: 3中期/5年度/30累计/31季度/32·34更正) 与 `Mark` 全表导出不裁剪且已入主键，**消费端必须显式过滤**否则同一报告期会拿到多版本。`FiscalYear`/`FiscalYearLength` 必看 —— **美股财年常不等于自然年**。一致预期的 `StatPeriod` 固定 **100 天**，而 A 股是 **90 天**，两者不可横向比较。

### 全类别口径

`us_stock_basic` 与 `us_stock_quote_1d` **不过滤 SecuCategory** (2026-09-03 口径变更)：普通股74 / ADR75 / 优先股55 / ETF62 / 临时证券78 / GDR101 / 其他DR 201-208 全收，消费端按 `secucategory` 列自行过滤。

> ⚠️ 旧缓存是 `SecuCategory=74` (行情) 与 `IN (74,75)` (主表) 的窄口径且缺 6 列，**口径变更后必须全量重导，不能只跑 `-i N` 增量**。

### 实测落地状态 (2026-09-03)

**9/12 有数据**: **adj_quote_1d (7024万行, 1980-2026, 前后复权各半, 2026-09-04 落地)** / quote_1d (3435万行, 1990-2026 连续) / dividend (19.4万) / basicinfo (11.6万) / marking (4.9万) / secu_changes (1.7万) / cap_events (7,909) / **ipo (3,774, 2026-09-04 从 0 行回灌)** / code_rel (649)。
**3/12 本聚源实例无数据** (导出 0 行, 代码与注册均保留待回灌): `us_company_info` / `us_company_changes` / `us_stock_adr_ratio`。

> ⚠️ **"实例无数据"是可变状态, 不是永久结论** —— `us_stock_ipo` 2026-09-03 导出 0 行, 09-04 再导得 3,774 行 (供应商回灌)。剩下 3 个量都很小, 值得定期复测: `--only us_company_info us_company_changes us_stock_adr_ratio`。

> 两处主键实测校正 (窄键把真实数据误判为重复): `dividend` 需加 `dirdecipubldate+dividendps+dividendpayabledate`
> (同一除息日多笔派息); `cap_events` 需加 `pubdate+eventtype` (同一事件多次公告修订, 消费取最新 pubdate)。
> 详见 `references/tables_us_stock.md`。

### 全量口径 (无主观日期截断)

10 个 snapshot 表 SQL **零 WHERE**, 库里有多少导多少; 按年切片的两个: `us_stock_quote_1d` 区间 `[1960, 当前年+1]`; `us_stock_adj_quote_1d` 为 `[1980, 当前年+1]` (probe 实测最早 1980-07-28；其源表按 TradingDay 过滤走不了索引，每年一次全表扫描约 15 秒，故起点贴实测值不留空扫)。

> ⚠️ 全局 `YEAR_START = 1990` 是 **A 股导向的默认值**, 原调用点 `ys = max(args.year_start, ds.year_start)`
> 使它成为所有 by_year 数据集的硬下界 —— 数据集声明的更早起点会被静默抬高。2026-09-03 已修复为
> "用户未显式传 `--year-start` 时以 dataset 声明为准"。**新增 by_year 数据集时务必显式声明 `year_start`,
> 不要默认继承 1990。**
>
> 仍受此默认影响、尚未处理的数据集: `hk_stock_quote_1d` (字典 1980 起, 实导 1990, 缺 10 年)、
> `exec_holdings` (字典 1989 起, 实导 1990, 缺 1 年) —— 补齐需重导对应数据集, 待用户决策。

### 语义陷阱

- `US_Dividend.DividendPS` 含义随 `BonusType` 切换：**490-股票股利时是"每 100 股送股股数"**，其余类型才是"每 1 股现金股息" —— 直接求和算股息率会把送股混进现金分红。
- `US_DailyQuote.TurnoverValue` 单位是**万**；`AvgPrice` = 成交额/成交量。
- 跨市场/板块迁移的证券，连续行情要用 `US_CodeRelationship.RelatedInnerCode` 拼接。
- `US_CapEvents` 复杂事件 (同日 ≥2 个资本事件) 明细在 `ComplexEvents*` / `CompEveO*` / `CompEveS*` 列，只读 `SharechangeRatioX/Y` 会漏。

### Agent 硬约束

- 新增美股数据集时，SQL 一律 `LEFT JOIN US_SecuMain` 带出 innercode + secucode + secumarket，并在 DATASETS 声明 `since_col` (UpdateTime) 与 `merge_key` (innercode 打头)。
- 美股表**无 STIB 概念**，不要套用 `stib_sql_fn`。

---

## 增量更新模式 (-i N)

`gild_export.py` 支持增量模式，只导出最近 N 天的数据，用于日常/定期维护（无需全量重出大包）。

### 增量导出（远端）

```bash
# 过去 30 天增量，指定数据集
python3 gild_export.py -i 30 --only stock_quote_1d valuation_1d fin_derived

# 过去 7 天，全量数据集
python3 gild_export.py -i 7
```

**增量模式工作原理**:
- `_sql_to_incremental()` 自动将 `WHERE EXTRACT(YEAR ...) = :year` 改写为日期范围过滤（`trading_day >= SYSDATE - N` 等）
- snapshot 类型数据集无法改写 SQL，仍做全量导出（量小，无妨）
- 产出文件写入 `{dataset}/incr.parquet`（不覆盖年度 `{year}.parquet`，由本地合并脚本处理）
- STIB 数据同样走增量过滤，与主板数据写入同一 `incr.parquet`

### 增量导入 + 合并（本地，两步）

```bash
# Step 1: 解包（同全量流程，写到临时目录）
.venv/bin/python3 agent/skills/data/gild/scripts/gild_import.py /path/to/received/ --dest /tmp/gild_incr

# Step 2: 增量合并（将 incr.parquet 写回年度文件）
.venv/bin/python3 agent/skills/data/gild/scripts/gild_merge_incr.py /tmp/gild_incr

# 或：直接传分片目录，gild_merge_incr.py 自动解包
.venv/bin/python3 agent/skills/data/gild/scripts/gild_merge_incr.py /path/to/received/
```

**`gild_merge_incr.py` 合并逻辑**:
- `snapshot` 数据集: 直接覆盖 `.data/raw/gild/` 中对应文件 + 全行去重
- `by_year` 数据集 (`incr.parquet`):
  1. 按日期列将增量数据拆分到各年份
  2. 截断缓存年度文件中与增量重叠的日期区间（防止重复）
  3. Concat + 按主键去重 → 写回对应年度 parquet

### 增量更新后必须执行

```bash
# 去重验证（以 stock_quote_1d 为例）
.venv/bin/python3 -c "
import pandas as pd
df = pd.read_parquet('.data/raw/gild/cn_eq_stock_quote_1d/2026.parquet')
dup = df.duplicated(subset=['secucode','tradingday'], keep=False)
print(f'重复行: {dup.sum()} / {len(df)}')
stib = df['secucode'].astype(str).str.startswith(('688','689'))
print(f'STIB 行: {stib.sum()} / {len(df)}')
"
# 衍生管道刷新（若 fininfo 有更新）
.venv/bin/python3 data/pipeline/sources/gild/cn_eq_stock_fininfo_wind/cli.py run
```

---

## 授权声明（首次进入必读）

- **数据来源合规**：用户已向恒生聚源正式购买 JYDB 金融数据服务，享有该数据库的完整使用授权。
- **使用边界**：所获取数据仅用于本团队内部量化研究、策略回测与报告撰写，**不对外销售、不二次分发、不用于任何商业转售**。
- **为何要"半自动搬运"**：聚源数据库部署在授权内网（Oracle 实例），当前开发机网络环境无法直连该数据库。为了让 AI Agent 仍能高效推进研究，我们构建了"AI 定位表+生成 SQL → 用户在授权环境执行并搬运 parquet → AI 验证"的半自动流水线。整个流程**不涉及任何绕过授权、破解鉴权或抓取未授权数据的行为**，仅是在合法授权范围内做人机协作。

## 核心理念

**数据字典驱动 + 人工搬运，Agent 负责定位和验证。**

聚源是落地数据库（Oracle 11.x，非 API），数据获取流程与 iFinD 等 API 数据源不同：
- Agent 无法直接调用 API 拉取数据
- Agent 的职责：定位所需的表和字段 → 生成 SQL → 告知用户搬运路径 → 验证导入数据

```
用户需求 → 查 references/ → [已有] → 生成 SQL + 存储路径 → 告知用户搬运
                           → [未知] → 查数据字典网站 → 定位表 → 生成 SQL
                                                        ↓
                                              沉淀到 references/
```

---

## ⚠️ 聚源编码体系

聚源不使用市场通用代码（如 600519.SH），而是使用内部编码系统：

| 编码 | 含义 | 说明 |
|------|------|------|
| **InnerCode** | 证券内部代码 | 同一公司的不同证券品种有不同 InnerCode |
| **CompanyCode** | 公司内部代码 | 同一公司所有证券共享一个 CompanyCode |
| **SecuCode** | 证券代码 | 如 "600519"（纯数字，不含交易所后缀） |
| **SecuMarket** | 证券市场 | 83=上交所, 90=深交所（常量表 CT_SystemConst LB=201） |

**SecuMain 是所有表的关联枢纽**：
- 股票/基金表通过 `InnerCode` 或 `CompanyCode` 关联到 SecuMain
- SecuMain 提供 `SecuCode`（证券代码）+ `SecuMarket`（交易所）的映射
- 导出数据时**必须 JOIN SecuMain** 添加可读的证券代码

---

## 数据结构类型

| 结构 | 主键 | 典型场景 | 聚源特点 |
|------|------|---------|---------|
| **OV** | InnerCode | 基本信息、公司概况 | 直接导出快照 |
| **OTV** | CompanyCode + EndDate | 财务报表、宏观指标 | 按报告期分 parquet |
| **OOTV** | 父码 + 子码 + 日期 | 基金持仓、指数成分 | 关联两个 InnerCode |

---

## 工作流程（5 Phase）

### Phase 1: 理解需求 + 定位表

1. 提取维度：资产类别 / 数据类型 / 频率 / 地区
2. 判定数据结构类型 (OV / OTV / OOTV)
3. **查 references/**：
   - `references/tables_stock.md` — A股相关表
   - `references/tables_fund.md` — 基金相关表
   - `references/tables_index.md` — 指数相关表
   - `references/tables_macro.md` — 宏观/利率相关表
   - `references/tables_hk_stock.md` — 港股相关表 (基本信息/行情/财务)
   - `references/tables_us_stock.md` — 美股相关表 (基本资料/行情/融资分红/公司行为)
4. 已有映射 → Phase 3；未覆盖 → Phase 2

### Phase 2: 数据字典探索

当 references/ 未覆盖目标数据时，**必须**通过数据字典枚举完整分类树定位目标表。

#### 标准探索流程（必须按此顺序，不可仅依赖本地 grep）

```bash
# Step 1: 枚举分类树 (32个一级, 数百个二级分组)
.venv/bin/python3 agent/skills/data/gild/scripts/browse_gildata.py explore

# Step 2: 根据数据需求语义匹配分类名, 钻取目标分组
.venv/bin/python3 agent/skills/data/gild/scripts/browse_gildata.py tables --group {group_id}

# Step 3: 查看表结构 (字段、类型、备注)
.venv/bin/python3 agent/skills/data/gild/scripts/browse_gildata.py columns --table-id {table_id}

# Step 4: (可选) 关键词搜索 — 优先搜索本地缓存, 未命中时会尝试在线
.venv/bin/python3 agent/skills/data/gild/scripts/browse_gildata.py search --keyword "关键词"
```

数据字典网站: https://dd.gildata.com/ — **凭据不入 git**, 首次使用需在 `config/settings.yaml` (已被 .gitignore 排除) 配置:

```yaml
data_sources:
  gild:
    dict_username: "<数据字典用户名>"
    dict_password: "<数据字典密码>"
```

模板见 `config/settings.example.yaml` 的 `data_sources.gild` 段; 也可用环境变量
`AQH__DATA_SOURCES__GILD__DICT_USERNAME` / `AQH__DATA_SOURCES__GILD__DICT_PASSWORD` 覆盖。
未配置时 `browse_gildata.py` 会直接报错并打印配置指引。

#### ⚠️ 探索注意事项

- **不要仅搜索 `complete_table_schema.json` 或 `product_8_tree.json`** — 这些只包含已导出表的 schema，非完整 JYDB 目录
- **`search --keyword` 覆盖有限** — 优先搜索本地缓存，如未命中应手动检查在线分类树
- **推荐方式**: 先 `explore` 全览分类 → 按分类 ID 钻取，而非仅关键词搜索

#### 字典未收录的表 — 以 DDL 为准 + `--probe` 实测口径

**字典与库不同步是既成事实**（实例: `US_AdjustedDailyQuote` 美股复权日行情，2026-09-04 由用户提供 DDL 接入，
`browse_gildata.py` 完全搜不到）。遇到这类表:

1. **表结构以用户提供的建表 DDL 为准** — DDL 里的 `UNIQUE INDEX` 就是主键，不用像字典表那样实测校正
2. **字典缺失的语义不臆测** — 特别是指向 `CT_SystemConst` 的枚举列，LB 未知时**不做常量 JOIN**，原值落盘
3. **正式全量前先 probe** — 在 DATASETS 条目加 `probe_fn`（返回 `[(标题, SQL), ...]`），然后:

```bash
python3 gild_export.py --probe --only <key>        # 远端执行，结果直接打印终端
python3 gild_export.py --probe --dry-run --only <key>   # 本机预览探测 SQL
```

`--probe` 只读查询、不落 parquet、不分片，输出几十行文本用户直接从终端复制回来 —— **省掉一整轮邮件搬运**。
探测该问的三件事: ① 枚举列取值域与含义 ② 时间覆盖与逐年行数 ③ JOIN 主表的孤儿行数
（正式 SQL 用 INNER JOIN，孤儿会被静默丢弃）。体积估算直接决定用户要发多少封邮件，务必先问清楚再全量导。

#### 常见数据需求 → 分类/表快速索引

| 数据需求 | 分类 ID | 分类名 | 主表 | 导出状态 |
|---------|--------|--------|------|---------|
| 主营业务构成(按地区/产品/行业) | 137 | 上市公司财务报表 | LC_MainOperIncome (361) | main_oper_income |
| 前五大客户/供应商 | 520 | 上市公司产品供销 | LC_SuppCustDetail | supp_cust |
| 大股东持股+质押 | 134 | 上市公司股东与股本 | LC_MainSHListNew | top10_shareholders |
| 股东户数 | 134 | 上市公司股东与股本 | LC_SHNumber | holder_num |
| 分析师评级统计 (90d) | — | 一致预期 | C_EX_Stock (1091) | analyst_rating |
| 分析师目标价统计 (90d) | — | 一致预期 | C_EX_TargetPrice (1081) | analyst_target_price |
| ST/退市历史 | 132 | 基本资料 | LC_SpecialTrade | st_history |
| 行业分类变动 | 133 | 行业板块 | LC_ExgIndustry | industry_class |
| 财务报表附注 | 138 | 财务报表附注 | LC_BSItemPSCN / LC_ISItemPSCN | notes_bs / notes_is |
| 管理层持股 | 147 | 公司治理 | LC_ExecutivesHoldings | exec_holdings |
| 指数估值+股息率 | 238 | 指数衍生指标 | LC_IndexDerivative (2487) | index_valuation |
| 日线估值 | 136 | 股票行情 | LC_DIndicesForValuation | valuation_1d |
| 分析师预测 | 140 | 财务衍生指标 | LC_ConsensusForecast | consensus |
| 管理层报酬 | 147 | 公司治理 | LC_RewardStat | reward_stat |
| 领导人任职 | 147 | 公司治理 | LC_LeaderPosition | leader_position |
| 基金净值 | 191 | 公募基金净值 | MF_NetValue + MF_AdjustingFactor | fund_nav |
| 基金份额变动 | 196 | 公募基金持有人及份额变动 | MF_SharesChange | fund_share |
| 基金经理变更 | 188 | 公募基金主体信息 | MF_FundManagerNew | fund_manager |
| 基金分红明细（除息日+派现金额）| 190 | 公募基金收益分配 | MF_Dividend (table_id=450) | fund_dividend |
| 个股日行情+复权 | 136 | 上市公司股票行情 | QT_DailyQuote + QT_StockAdjustFactor | stock_quote_1d |
| 股票涨跌停价 | 136 | 上市公司股票行情 | QT_PriceLimit | price_limit |
| 分红送股转增拆股 | 135 | 上市公司融资与分红 | LC_Dividend | dividend |
| 港股基本信息 | 149 | 港股基本资料 | HK_SecuMain + HK_StockArchives | hk_stock_basic |
| 港股日行情 | 155 | 港股行情 | QT_HKDailyQuote | hk_stock_quote_1d |
| 港股复权因子 | 155 | 港股行情 | HK_AdjustingFactor | hk_adj_factor |
| 港股行情指标 | 155 | 港股行情 | QT_HKDailyQuoteIndex | hk_valuation_1d |
| 港股财务指标 | 154 | 港股业绩与财务 | HK_FinancialIndex | hk_fin_index |
| 港股BS/IS/CF竖表 | 154 | 港股业绩与财务 | HK_BalanceSheet / HK_IncomeStatement / HK_CashFlowStatement | hk_bs / hk_is / hk_cf |
| 港股BS/IS/CF简表 | 154 | 港股业绩与财务 | HK_BalanceSheetGEST / HK_IncomeStatementGEST / HK_CashFlowStatementST | hk_bs_gest / hk_is_gest / hk_cf_st |
| 港股指数成分进出 | 152 | 港股指数 | HK_IndexComponent | hk_index_members |
| 港股指数成分权重 | 152 | 港股指数 | HK_IndexCPsWeight | — (未对接, SQL 已备) |
| 可转债基本信息+到期日+转股期 | 167 | 可转债信息 | Bond_ConBDBasicInfo (757) + Bond_Code (802) | bond_convert_basic (待落地) |
| 美股证券主表 (全类别) | 157 | 美股基本资料 | US_SecuMain (896) | us_stock_basic |
| 美股公司概况 | 157 | 美股基本资料 | US_CompanyInfo (895) | us_company_info |
| 美股证券标识 (币种/ADR比例) | 157 | 美股基本资料 | US_SecuMarking (2838) | us_stock_marking |
| 美股ADR比例变更 | 157 | 美股基本资料 | US_ADRRatioChange (2846) | us_stock_adr_ratio |
| 美股证券事项变更 (代码/上市状态) | 157 | 美股基本资料 | US_SecuChanges (2171) | us_stock_secu_changes |
| 美股公司事项变更 (名称/地址) | 157 | 美股基本资料 | US_CompanyChanges (2172) | us_company_changes |
| 美股代码关联 (跨市场迁移) | 157 | 美股基本资料 | US_CodeRelationship (2174) | us_stock_code_rel |
| 美股日行情 | 159 | 美股行情交易 | US_DailyQuote (903) | us_stock_quote_1d |
| 美股复权日行情 | 159 | 美股行情交易 | US_AdjustedDailyQuote (**字典未收录**) | us_stock_adj_quote_1d |
| 美股概念板块 + **指数历史成分** | 555 | 美股行业板块 | US_ConceptComponent (897) | us_stock_concept |
| 美股行业分类 (FactSet/SIC) | 555 | 美股行业板块 | US_ExgIndustry (2861) | us_stock_industry |
| 美股财报三大表 (竖表) | 158 | 美股财务数据 | FS_USBalanceSheet(2848) / FS_USIncomeState(2851) / FS_USCashFlowState(2852) | us_fin_bs / us_fin_is / us_fin_cf |
| 美股主要会计数据 / 衍生 | 158 | 美股财务数据 | FS_USMainData(2849) / FS_USDerivedData(2850) | us_fin_main / us_fin_derived |
| 美股估值日指标 (PE/PB/PS) | 158 | 美股财务数据 | FS_USDIndiForValue (2853) | us_valuation_1d |
| 美股主营构成 | 158 | 美股财务数据 | FS_USSectionInfo (2854) | us_section_info |
| **美股财务科目中文字典** | — | — | US_ItemCode (3268, **未授权**) | us_item_code |
| 美股盈利预测 (EPS/营收/分歧度) | 557 | 美股盈利预测 | US_EX_DataStock (2835) | us_forecast_stat |
| 美股分析师评级 | 557 | 美股盈利预测 | US_EX_Stock (2834) | us_analyst_rating |
| 美股目标价 | 557 | 美股盈利预测 | US_EX_TargetPrice (2833) | us_target_price |
| 美股分红 (除息日/每股股息) | 160 | 美股融资分红 | US_Dividend (2994) | us_stock_dividend |
| 美股IPO发行与上市 | 160 | 美股融资分红 | US_IPOIssue (2839) | us_stock_ipo |
| 美股资本事件 (拆并股/送红股) | 4065 | 美股公司行为 | US_CapEvents (2995) | us_stock_cap_events |

**沉淀知识**: 发现新表后，更新对应的 `references/tables_*.md` 和上方快速索引。

### Phase 3: 数据搬运（一键导出 + 邮件传输 + 本地导入）

聚源在封闭网络中，数据通过邮件附件搬运（≤50MB/封）。

#### 脚本架构

```
agent/skills/data/gild/scripts/
├── browse_gildata.py          数据字典探索 (本地执行)
├── gild_export.py        ★    远端导出脚本 (自包含, cp 到 Oracle 环境执行)
├── gild_export_config.example.json  Oracle 凭据模板 (实配 gild_export_config.json 不入 git)
├── gild_import.py              本地导入: 拼接分片→解压→校验→归档
├── gild_merge_incr.py          增量合并 (incr.parquet → 年度 parquet)
├── merge_adj_factor.py        adj_factor 特殊合并工具 (本地执行)
└── validate_import.py         导入验证 (本地执行)
```

**关键原则**: `gild_export.py` 是自包含单文件，**仅 SQL/STIB/打包逻辑修改在这里发生**。用户将此文件 cp 到聚源数据库可达的环境执行，产出 tar.gz 分片后邮件搬回。**每次更新 gild_export.py 后必须将最新版本同步到远端环境**，否则新加的 STIB SQL 或修复不会生效。在 AQH 本机可以跑 `--list / --dry-run` 看清单（无 oracledb 也能跑，因已做条件 import）。

**新增数据集要求**（必须同时完成以下两步）:
1. 在 `agent/skills/data/gild/scripts/gild_export.py` 的 DATASETS 字典中注册新条目（含 `stib_sql_fn` 或修改 WHERE）
2. 在 `references/tables_*.md` 中更新对应表的 STIB 对应关系说明

**导出（远程 Oracle 环境）**:
```bash
# 在远端环境 (Oracle 可达, 已安装 oracledb / sqlalchemy / pandas / pyarrow):
cp <AQH>/agent/skills/data/gild/scripts/gild_export.py ~/gild_workspace/
cd ~/gild_workspace/

# 首次: 配置 Oracle 凭据 (脚本内不再硬编码; --list/--dry-run 不需要凭据)
cp <AQH>/agent/skills/data/gild/scripts/gild_export_config.example.json ./gild_export_config.json
vi gild_export_config.json && chmod 600 gild_export_config.json   # 填 user/password/host/service_name
# 或走环境变量: export GILD_ORACLE_USER=... GILD_ORACLE_PASSWORD=... GILD_ORACLE_HOST=... GILD_ORACLE_SERVICE_NAME=...
# 或单次指定:   python3 gild_export.py --conn-str 'oracle+oracledb://...' --only bs

python3 gild_export.py --list                                     # 查看所有数据集
python3 gild_export.py --only bs is cf valuation_1d stock_quote_1d  # 全量指定集合
python3 gild_export.py --only stock_quote_1d --year-start 2026    # 指定年份
python3 gild_export.py -i 30 --only stock_quote_1d valuation_1d   # 增量最近30天
python3 gild_export.py --dry-run --only bs                        # 仅打印 SQL
python3 gild_export.py --probe --only us_stock_adj_quote_1d       # 口径探测: 结果直接打印终端
# 输出: ./gild_packages/ 下的 ≤48MB 分片文件（含主板+STIB合并数据）
```

**本地清单预览** (远端执行前先在 AQH 本机检查):
```bash
.venv/bin/python3 agent/skills/data/gild/scripts/gild_export.py --list
```

### ★ 汇报约定: 引导用户复制脚本到远端

任何会触发远端导出的工作流, 在汇报时**必须**给出一键复制脚本到 macOS 剪贴板的命令, 便于用户 Cmd+V 粘到目标位置 (Finder / 邮件附件 / SCP 目标):

```bash
# gild_export.py 文件本身 → macOS 剪贴板 (粘出文件而非文本)
osascript -e 'tell app "Finder" to set the clipboard to (POSIX file "/Volumes/panyue_ssd/Projects/AlchemistQuantHub/agent/skills/data/gild/scripts/gild_export.py")'
```

**汇报模板** (agent 决定需要远端 export 时按此输出):

```
需要在远端聚源 Oracle 服务器执行导出。请按以下步骤:

1. 复制脚本文件到剪贴板:
   <osascript 命令上面那行>

2. 切到 Finder / U盘 / 邮件附件框, Cmd+V 粘出 gild_export.py (177KB, 含 STIB 合并)

2b. 远端首次运行前配好 Oracle 凭据 (脚本已不含明文凭据):
   同目录放 gild_export_config.json (模板 gild_export_config.example.json),
   或 export GILD_ORACLE_USER / GILD_ORACLE_PASSWORD / GILD_ORACLE_HOST / GILD_ORACLE_SERVICE_NAME

3. 在远端环境跑:
   python3 gild_export.py -i 30 --only <数据集列表>
   (财报已按 InfoPublDate 真增量, 含跨年披露)

4. 收件后告诉我接收路径, 我跑本地 gild_import + gild_merge_incr
```

导出脚本自动处理:
- SQLAlchemy + oracledb 连接 Oracle
- 主板 SQL + STIB SQL 同批执行，concat 后写入同一 parquet
- Oracle 查询 → parquet (zstd 压缩) → tar.gz → 按 48MB 分片
- 大表自动降级拆分: 年→半年→行分块（STIB 量小，不分块直接 concat）
- 异常捕获: 单数据集失败不阻断其余导出；STIB 查询失败降级为仅主板数据
- 输出 manifest.json: MD5 校验 + 行数统计

**传输**: 将 `gild_packages/` 下的文件逐个邮件发送。

**导入（本地）**:
```bash
# 全量导入（直接覆盖对应年度 parquet）
.venv/bin/python3 agent/skills/data/gild/scripts/gild_import.py /path/to/received/
# 自动: 拼接分片 → 解压 → MD5 校验 → 归档到 .data/raw/gild/

# 增量导入（先解包，再合并 incr.parquet 到年度文件）
.venv/bin/python3 agent/skills/data/gild/scripts/gild_import.py /path/to/received/ --dest /tmp/gild_incr
.venv/bin/python3 agent/skills/data/gild/scripts/gild_merge_incr.py /tmp/gild_incr
```

**SQL 模板通用规则**（定义在 `gild_datasets.py` 中）:
```sql
-- 1. 必须 JOIN SecuMain 获取可读代码（除宏观/收益率表外）
-- 2. 双 JOIN 场景: 基金持仓(基金+股票)、指数成分(指数+股票) 需 alias
-- 3. WHERE 过滤: SecuCategory (证券类别) + SecuMarket (市场)
-- 4. 常量字段: IfMerged 等用 WHERE 筛选；EnterpriseType 等导出原值
-- 5. 命名: CamelCase 自动转 snake_case（与 ifind 风格一致）
```

> 详细关联依赖: `references/join_dependencies.md`

### Phase 4: 验证导入数据

导入完成后运行验证:

```bash
.venv/bin/python3 agent/skills/data/gild/scripts/validate_import.py --all
```

验证项：
- 文件存在性 + parquet 可读性
- 列名按 `raw_registry` + parquet schema + README/FIELD_INDEX 别名解析，不在脚本中硬编码表级列名
- 主键唯一性按 `raw_registry.unique_key` 解析后的实际列检查
- 行数和日期范围合理性

### Phase 5: 收尾

1. 更新 `.data/raw/gild/FIELD_INDEX.md`
2. 更新 `data/pipeline/CATALOG.md`
3. 更新 `data/pipeline/registry.yaml`

---

## 知识体系

```
agent/skills/data/gild/references/
├── data_dictionary_overview.md    # 聚源数据库总览（编码体系、分类、常量表）
├── join_dependencies.md           # 全表关联依赖汇总（remark 字段系统提取）
├── tables_stock.md                # A股: 基本信息 + 财务报表 + 附注
├── tables_fund.md                 # 基金: 基本信息 + 重仓持仓
├── tables_index.md                # 指数: 基本信息 + 成分进出 + 权重
├── tables_macro.md                # 宏观: CPI/PPI + 债券收益率
├── tables_hk_stock.md             # 港股: 基本信息 + 行情 + 财务报表
├── tables_us_stock.md             # 美股: 基本资料 + 行情 + 融资分红 + 公司行为 (含复权自建指引)
├── naming_conventions.md          # gild 命名约定（复用 ifind 规范）
└── _raw/                          # 获取原始数据（JSON，gitignore）
```

---

## 已对接数据集

> 缓存路径遵循命名约定 `.data/raw/gild/{数据集名}/`，详见 `references/naming_conventions.md`。当前状态和完整配置见 `data/pipeline/registry.yaml`。
>
> **STIB 列说明**: ✅ = gild_export.py 已含 STIB SQL（新导出自动含科创板）；⚠️ = 历史缓存可能仍缺 2026 年 STIB 数据，需重新导出；— = 非 A 股数据集或无 STIB 对应。

| 数据集 | 聚源表 | STIB | gild_export.py key |
|--------|--------|------|--------------------|
| cn_eq_stock_basicinfo | SecuMain + LC_StockArchives | — | basicinfo |
| cn_fund_basicinfo | SecuMain + MF_FundArchives | — | fund_basicinfo |
| cn_eq_index_basicinfo | SecuMain + LC_IndexBasicInfo | — | index_basicinfo |
| cn_eq_stock_fininfo/bs | LC_BalanceSheetAll | ✅ LC_STIBBalanceSheet | bs |
| cn_eq_stock_fininfo/is | LC_IncomeStatementAll | ✅ LC_STIBIncomeState | is |
| cn_eq_stock_fininfo/cf | LC_CashFlowStatementAll | ✅ LC_STIBCashFlowState | cf |
| cn_eq_stock_fininfo/fin_derived | LC_FinancialIndex (财务衍生) | ✅ LC_STIBFinancialIndex | fin_derived |
| cn_eq_stock_fininfo_notes | LC_BalanceSheetPSCN / LC_IncomeStatementPSCN | — | notes_bs / notes_is |
| cn_fund_portfolio | MF_KeyStockPortfolio | — | fund_portfolio |
| cn_eq_index_members | LC_IndexComponent | — | index_members |
| cn_eq_index_weight | LC_IndexComponentsWeight | — | index_weight |
| cn_eq_index_valuation | LC_IndexDerivative | — | index_valuation |
| cn_macro_price | ED_ConsumerPriceIndex / ED_ProducerPIForMP | — | macro_price |
| cn_fi_rate | Bond_SAPYieldCurve | — | fi_rate |
| cn_fund_nav | MF_NetValue + MF_AdjustingFactor | — | fund_nav |
| cn_fund_share | MF_SharesChange | — | fund_share |
| cn_fund_manager | MF_FundManagerNew | — | fund_manager |
| cn_eq_stock_quote_1d | QT_DailyQuote | ✅ LC_STIBDailyQuote | stock_quote_1d |
| cn_eq_stock_adj_factor | QT_StockAdjustFactor | ✅ LC_STIBAdjustingFactor (快照) | stock_adj_factor |
| cn_eq_stock_price_limit | QT_PriceLimit | ✅ LC_STIBPriceLimit | price_limit |
| cn_eq_stock_dividinfo | LC_Dividend | ✅ LC_STIBDividend (快照) | dividend |
| cn_eq_stock_valuation_1d | LC_DIndicesForValuation | ✅ LC_STIBDIndiForValue | valuation_1d |
| cn_eq_stock_holdnum | LC_SHNumber (按 EndDate 年分区) | ✅ LC_STIBSHNumber | holder_num |
| cn_eq_stock_top10holders | LC_MainSHListNew | ✅ LC_STIBMainSHList | top10_shareholders |
| cn_eq_stock_express | LC_FSPerformedLetters (业绩快报) | ✅ LC_STIBPerformLetters | express |
| cn_eq_stock_forecast | LC_PerformanceForecast (业绩预告) | ✅ LC_STIBPerformForecast | forecast |
| cn_eq_stock_analyst_rating | C_EX_Stock (90d 评级统计, Type B) | ✅ 同表含科创板 | analyst_rating |
| cn_eq_stock_analyst_target_price | C_EX_TargetPrice (90d 目标价, Type B) | ✅ 同表含科创板 | analyst_target_price |
| hk_eq_stock_basicinfo | HK_SecuMain + HK_StockArchives | — | hk_stock_basic |
| hk_eq_stock_quote_1d | QT_HKDailyQuote | — | hk_stock_quote_1d |
| hk_eq_stock_adj_factor | HK_AdjustingFactor | — | hk_adj_factor |
| hk_eq_stock_valuation_1d | QT_HKDailyQuoteIndex | — | hk_valuation_1d |
| hk_eq_stock_fininfo/fin_index | HK_FinancialIndex | — | hk_fin_index |
| hk_eq_stock_fininfo/bs | HK_BalanceSheet (竖表) | — | hk_bs |
| hk_eq_stock_fininfo/is | HK_IncomeStatement (竖表) | — | hk_is |
| hk_eq_stock_fininfo/cf | HK_CashFlowStatement (竖表) | — | hk_cf |
| hk_eq_stock_fininfo/bs_gest | HK_BalanceSheetGEST (简表) | — | hk_bs_gest |
| hk_eq_stock_fininfo/is_gest | HK_IncomeStatementGEST (简表) | — | hk_is_gest |
| hk_eq_stock_fininfo/cf_st | HK_CashFlowStatementST (简表) | — | hk_cf_st |
| hk_eq_index_members | HK_IndexComponent | — | hk_index_members |
| us_eq_stock_basicinfo | US_SecuMain (全证券类别) | — | us_stock_basic |
| us_eq_company_info | US_CompanyInfo | — | us_company_info |
| us_eq_stock_marking | US_SecuMarking | — | us_stock_marking |
| us_eq_stock_adr_ratio | US_ADRRatioChange | — | us_stock_adr_ratio |
| us_eq_stock_secu_changes | US_SecuChanges | — | us_stock_secu_changes |
| us_eq_company_changes | US_CompanyChanges | — | us_company_changes |
| us_eq_stock_code_rel | US_CodeRelationship | — | us_stock_code_rel |
| us_eq_stock_quote_1d | US_DailyQuote (全证券类别) | — | us_stock_quote_1d |
| us_eq_stock_adj_quote_1d | US_AdjustedDailyQuote (复权OHLC×前/后复权, 字典未收录, 1980起, 7024万行) | — | us_stock_adj_quote_1d |
| us_eq_stock_concept | US_ConceptComponent (概念板块 + 标普500/纳指100/道指/罗素1000 历史成分) | — | us_stock_concept |
| us_eq_stock_industry | US_ExgIndustry (FactSet/SIC 两级行业, 公司维度) | — | us_stock_industry |
| us_eq_stock_share_stru | US_ShareStru (股本结构: 公司总股本/内部人持股/自由流通股本 + 证券股本, 2011-05 起; **注册就绪, 数据未搬运**) | — | us_share_stru |
| us_eq_stock_fininfo/bs·is·cf | FS_USBalanceSheet / IncomeState / CashFlowState (竖表, FactSet 近5年) | — | us_fin_bs / us_fin_is / us_fin_cf |
| us_eq_stock_fininfo/main·derived | FS_USMainData / FS_USDerivedData (竖表) | — | us_fin_main / us_fin_derived |
| us_eq_stock_valuation_1d | FS_USDIndiForValue (估值日指标竖表, 2020起) | — | us_valuation_1d |
| us_eq_stock_section_info | FS_USSectionInfo (主营构成, 近5年年报) | — | us_section_info |
| us_eq_item_code | US_ItemCode (财务科目中文字典, **未授权待确认**) | — | us_item_code |
| us_eq_stock_forecast_stat | US_EX_DataStock (盈利预测统计, FactSet) | — | us_forecast_stat |
| us_eq_stock_analyst_rating | US_EX_Stock (评级统计, 100日窗) | — | us_analyst_rating |
| us_eq_stock_analyst_target_price | US_EX_TargetPrice (目标价统计, 100日窗) | — | us_target_price |
| us_eq_stock_dividend | US_Dividend | — | us_stock_dividend |
| us_eq_stock_ipo | US_IPOIssue | — | us_stock_ipo |
| us_eq_stock_cap_events | US_CapEvents | — | us_stock_cap_events |
| cn_bond_convert (**待落地**) | Bond_ConBDBasicInfo (757) + Bond_Code (802) | — | — |
| cn_eq_stock_main_oper_income | LC_MainOperIncome (361) 主营业务构成 | — (无 STIB 对应表) | main_oper_income |

---

## ASK 触发点

| 场景 | 操作 |
|------|------|
| references/ 未覆盖目标表 | AskUserQuestion 确认是否需要探索数据字典 |
| 数据结构/存储路径未确认 | 展示建议 + 请求确认 |
| SQL 生成完成 | 展示 SQL + 存储指令，请用户执行搬运 |
| 导入验证发现异常 | 展示问题 + 修复建议 |
| 新增 A 股数据集时无 STIB 对应表 | 说明 STIB 空缺原因（永久缺失 vs 未对接）+ 确认处理策略 |
| 增量合并后发现重复行 | 展示重复主键 + 建议全量重导该年度 |
| 历史数据中 688/689 行数为 0 (时间>2019-07) | 提示缓存为旧版导出（无 STIB），给出重新导出命令 |
