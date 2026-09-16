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
**不删登记条目** —— 权限开通后去掉 `UNAVAILABLE_TABLES` 标记即可恢复; 删了就丢失「我们要过这个数据」的记录。
(改造后登记表是 `TABLES`, 上一代叫 `DATASETS`。)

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
| 列名 | `end_date` (snake_case 改名) | `enddate` (字典原词形, 全小写) |
| JOIN 列 | 含 `secu_code` / `*_name` 解码列 | **全部丢弃**, 用时在 matrix 层 JOIN |
| 与字典 | 对不上 (一个数据集可能 UNION 两张表) | **1:1** |

理由: 字典即 schema 文档, 表名列名一致就能直接照着聚源官方文档写 SQL;
JOIN 列是导出时的便利产物, 存起来既冗余又让「这张表到底有哪些列」失去权威答案。
维表 (`SecuMain` / `CT_SystemConst` 等) 都已作为 `dim_*` 独立落地, JOIN 随时能做。

**列名一律小写** (用户 2026-09-15 裁定, 适用 raw 里全部 Oracle 导出源: gild / wind /
gogoal / mkt)。理由是 Oracle 经 SQLAlchemy 取回来本就是小写, 与其各源各自还原不如全局
统一。非 Oracle 来源 (fmp / ricequant / ifind 等) **保留各自的原始标签形式**, 不强转。

验收脚本 `verify_raw.py` (五道门; 只有①未落地②缺身份列判 FAIL)。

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

## 🚨 P0 — 科创板数据分表必读 (事实 2026-04-28; 处理方式 2026-09-09 已改)

聚源对"国内上市公司数据库" (product 103) 与"科创板数据库" (product 489) **物理分表**。

**所有 A 股数据查询默认只覆盖主板/创业板/中小板, 不含科创板 (688xxx/689xxx)**：
- `LC_BalanceSheetAll` / `LC_IncomeStatementAll` / `LC_CashFlowStatementAll` —— 数据字典明确标注"不含科创板"
- `LC_DIndicesForValuation` / `LC_MainSHListNew` / `LC_SHNumber` / `QT_DailyQuote` / `QT_PriceLimit` / `LC_Dividend` / `QT_StockAdjustFactor` / `LC_ShareStru` / `LC_ExecutivesHoldings` / `LC_RewardStat` / `LC_LeaderPosition` / `LC_ExgIndustry` 等同理
- 科创板对应独立表 **`LC_STIB*`** (LC_STIBBalanceSheet / LC_STIBDailyQuote / LC_STIBMainSHList / ...)

### 原表镜像下怎么处理 (2026-09-09 改造后, 取代 2026-04-28 的合并方案)

**STIB 表各自独立落地, export 不再做任何合并。** 上一代 `gild_export.py` 在导出时把
主板 SQL 与 `stib_sql_fn` 的结果 concat 进同一个 parquet —— 那套东西连同 `DATASETS`
字典已整体删除。现在 11 张 `LC_STIB*` 是 `TABLES` 里 11 个平等条目, 落到
`.data/raw/gild/LC_STIB*/` 各自的目录:

```
LC_STIBAdjustingFactor  LC_STIBBalanceSheetPS  LC_STIBDIndiForValue  LC_STIBDailyQuote
LC_STIBDividend  LC_STIBExgIndustry  LC_STIBIncomeStatePS  LC_STIBOpTradInfo
LC_STIBPerformForecast  LC_STIBPerformLetters  LC_STIBStockArchives
```

**合并是 matrix 层的事, 不是 raw 层的事。** 需要"A 股全口径"的下游, 在
`matrix/gild/<dataset>.py` 里把主板表与对应 STIB 表 concat —— 这样口径写在消费端、
看得见、可改; 而写在 export 里就意味着口径一变就要重新跑一轮导出加搬运。

**Agent 硬约束 (改造后)**:
1. **新增 A 股原表时**, 查字典看有没有对应的 `LC_STIB*`, 有就**一并登记进 `TABLES`** ——
   不是去写什么 `stib_sql_fn`, 那个参数已经不存在了
2. **建 A 股 matrix 时**, 必须显式决定要不要并科创板; 并了要在 matrix `.md` 的使用限制里写明
3. **排查数据异常**时, 主板表里查不到 688*/689* 是**正常的**, 不是缺数据 —— 去看对应 STIB 表
4. **字段不对齐**: STIB 表与主板表列名列数并不一致 (如 `LC_STIBBalanceSheetPS` 25 列),
   concat 前要按列对齐并接受缺列为 NaN, 这件事在 matrix 层做
5. **永久缺失**: `LC_STIBSuppCustDetail` (科创板供应商/客户) 聚源未落表, 任何口径都拿不到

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

> ⚠️ **起点截断这件事已在 2026-09-09 改造中根除**: 全局 `YEAR_START` / `--year-start` /
> 每表 `year_start` 三者一并删除, 起点改为**开跑前向库实测**该表分片列的最小年份
> (`_probe_min_year`, 结果缓存在 staging 的 `_probe.json`)。上面那两个受默认值影响的
> 历史缺口 (港股行情缺 1980-1989、高管持股缺 1989) 已随重导消失。

### 语义陷阱

- `US_Dividend.DividendPS` 含义随 `BonusType` 切换：**490-股票股利时是"每 100 股送股股数"**，其余类型才是"每 1 股现金股息" —— 直接求和算股息率会把送股混进现金分红。
- `US_DailyQuote.TurnoverValue` 单位是**万**；`AvgPrice` = 成交额/成交量。
- 跨市场/板块迁移的证券，连续行情要用 `US_CodeRelationship.RelatedInnerCode` 拼接。
- `US_CapEvents` 复杂事件 (同日 ≥2 个资本事件) 明细在 `ComplexEvents*` / `CompEveO*` / `CompEveS*` 列，只读 `SharechangeRatioX/Y` 会漏。

### Agent 硬约束

- 美股表也是**原表镜像**: `SELECT * FROM US_*`, 不再 `LEFT JOIN US_SecuMain` 带 secucode ——
  代码轴的缝合 (innercode → chain_id) 在 matrix 层做, 见 `US_SecuMain` / `US_CodeRelationship` 两张表。
- 美股表**无 STIB 概念**。

---

## 补数 / 增量

### 增量 `-i N` —— 最近 N 个**交易日** (2026-09-16 用户定)

```bash
# 远端: 最近 10 个交易日 (不给 N 就是 10)
python3 gild_export.py -i 10
python3 gild_export.py -i 30 --only QT_DailyQuote LC_BalanceSheetPSCN
python3 gild_export.py --since 2026-08-01          # 直接指定起点, 不走日历回推
```

```bash
# 本地: 同一条 import 命令, 自动识别增量包并按主键 upsert 合并
.venv/bin/python3 agent/skills/data/gild/scripts/gild_import.py ~/Downloads/data/gild_packages
```

**三件事必须理解, 否则会以为增量"漏数据"**:

| 设计 | 为什么 |
|---|---|
| 窗口条件落在**更新时间列** (`UPDATETIME` / `XGRQ`), 不是分片列 | `LC_Dividend` 的 `enddate` 最大值是 2026-09-30 (未来的分红登记期) 而 `xgrq` 是导出当天。按 `enddate` 开窗既漏掉"今天新披露的 2015 年报", 又会捞进一堆没变过的行。落地 138 张表里 UPDATETIME 93 / XGRQ 45 **恰好互补**, 并集 = 138 |
| 增量行**可能落进任何一年**的分片 | 正因为条件是更新时间 —— 今天回改的 2015 年报, 它的 `enddate` 在 2015。合并按主键 `id` upsert 分发到各年份分片, **不是**"截掉窗口再追加" |
| 交易日由**实例自己的日历**回推 | `QT_TradingDayNew` → `QT_TradingDay` → 用 `QT_IndexQuote`/`QT_DailyQuote` 的行情日反推。一个都没有时按 `ceil(N*7/5)+5` 个自然日**向上放宽**并明说, 不静默当成 N 个自然日 (那会少覆盖约四成日历天数) |

增量产出 `_incremental/<表>.parquet` 独立目录 —— 混进 `<表>/` 会被本地当成整年分片
装进去, 静默截断一整年。目录名以 `_` 开头, 即便误装进 raw 也会被 StateIndex 跳过。

### 全量补某几张表 / 某几年

```bash
python3 gild_export.py --only QT_DailyQuote LC_Dividend        # 整表重导
python3 gild_export.py --only QT_DailyQuote --years 2025-2026  # 只补某几年 (只对分年表生效)
python3 gild_export.py --resume                                # 中断后续跑, 已落地分片跳过
```

全量包的导入是**按表整目录替换**, 不做行级合并 —— 重导什么就覆盖什么。
`gild_merge_incr.py` 只服务上一代 `incr.parquet` 产物, 新流程用不到。

### 装完必做

```bash
.venv/bin/python3 agent/skills/data/gild/scripts/verify_raw.py
```

五道门一次给出"到底还缺什么", 且**把性质分开**报 —— 只有①未落地和②缺身份列会判 FAIL,
③缺普通列 (实例比字典旧) 和④类型漂移⑤列名未小写都不需要重导:

| 门 | 含义 | 要不要重导 |
|---|---|---|
| ① 未落地 | 表没落地 | 要 (除非 `_provenance.json#instance_missing` 标了"实例没有") |
| ② 缺身份列 | 有数据但缺 ID/InnerCode, 无法定位到证券 | 要 |
| ③ 缺普通列 | 落地列 = 库里的列, 说明本地字典比实例新 | **不要, 重导也拿不到** |
| ④ 跨年类型漂移 | 同表各年份 parquet 类型打架 | 不要, 本地可修 |
| ⑤ 列名未小写 | 违反 raw 列名规范 | 不要, 本地可修 |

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

#### 字典未收录的表 — 以 DDL 为准 + 只读实测口径

**字典与库不同步是既成事实**（实例: `US_AdjustedDailyQuote` 美股复权日行情，2026-09-04 由用户提供 DDL 接入，
`browse_gildata.py` 完全搜不到）。遇到这类表:

1. **表结构以用户提供的建表 DDL 为准** — DDL 里的 `UNIQUE INDEX` 就是主键，不用像字典表那样实测校正
2. **字典缺失的语义不臆测** — 特别是指向 `CT_SystemConst` 的枚举列，LB 未知时**不做常量 JOIN**，原值落盘
3. **正式全量前先探一次** — `--probe` 已随上一代 export 删除 (它依附 `DATASETS` 的
   `probe_fn`)。同样的事现在由两个只读动作完成, 都不落 parquet、不分片、不占搬运:

```bash
python3 snapshot_gild_db.py --inventory            # 表在不在、有哪些列、索引首列
python3 snapshot_gild_db.py --quick --only <表名>  # 行数 + 逐年行数 (体积估算)
```

要问清的三件事没变: ① 枚举列取值域与含义 ② 时间覆盖与逐年行数 ③ 体积
(直接决定用户要发多少封邮件)。原表镜像下没有 JOIN, 所以上一代那条"孤儿行被 INNER JOIN
静默丢弃"的探测项已不适用。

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
├── gild_merge_incr.py          增量合并 (只服务上一代 incr.parquet 产物, 新流程用不到)
├── snapshot_gild_db.py   ★    远端快照 + --inventory 清单 (cp 到 Oracle 环境执行)
├── verify_raw.py         ★    本地验收: 五道门回答「还缺什么」
├── build_raw_harness.py       生成 raw README / FIELD_INDEX / matrix_schema
├── merge_adj_factor.py        adj_factor 特殊合并工具 (本地执行)
└── validate_import.py         导入验证 (本地执行)
```

**关键原则**: `gild_export.py` 是自包含单文件，**仅表登记/分片/打包逻辑修改在这里发生**。用户将此文件 cp 到聚源数据库可达的环境执行，产出分片后邮件搬回。**每次更新 gild_export.py 后必须把最新版同步到远端环境**，否则新登记的表或修复不会生效。在 AQH 本机可以跑 `--list / --dry-run` 看清单（无 oracledb 也能跑，因已做条件 import）。

**新增表要求**（两步都要做）:
1. 在 `gild_export.py` 的 `TABLES` 字典里登记表名 + `year_col` (整表落地写 `None`) + `chunksize`
2. 在 `references/tables_*.md` 记下这张表是什么、为什么要；若它有对应的 `LC_STIB*`，一并登记

**导出（远程 Oracle 环境）**:
```bash
# 在远端环境 (Oracle 可达, 已安装 oracledb / sqlalchemy / pandas / pyarrow):
cp <AQH>/agent/skills/data/gild/scripts/gild_export.py ~/gild_workspace/
cd ~/gild_workspace/

# 首次: 配置 Oracle 凭据 (脚本内不再硬编码; --list/--dry-run 不需要凭据)
cp <AQH>/agent/skills/data/gild/scripts/gild_export_config.example.json ./gild_export_config.json
vi gild_export_config.json && chmod 600 gild_export_config.json   # 填 user/password/host/service_name
# 或走环境变量: export GILD_ORACLE_USER=... GILD_ORACLE_PASSWORD=... GILD_ORACLE_HOST=... GILD_ORACLE_SERVICE_NAME=...
# 或单次指定:   python3 gild_export.py --conn-str 'oracle+oracledb://...' --only SecuMain

python3 snapshot_gild_db.py --inventory                # ① 先对齐清单 (只读字典视图)
python3 gild_export.py --list                          # ② 看要导哪些表
python3 gild_export.py                                 # ③ 全量
python3 gild_export.py --resume                        #    中断后原样再跑一次
python3 gild_export.py --only QT_DailyQuote SecuMain   # 单表补导 (参数是**表名**)
python3 gild_export.py --only QT_DailyQuote --years 2025-2026   # 只补某几年
python3 gild_export.py -i 10                           # 增量: 最近 10 个交易日
python3 gild_export.py --dry-run                       # 仅打印将要执行的 SQL
# 输出: ./gild_packages/ 下 ≤48MB 分片 gild_export_<时间戳>.partNNN.bin + manifest.json
```

**本地清单预览** (远端执行前先在 AQH 本机检查, 无 oracledb 也能跑):
```bash
.venv/bin/python3 agent/skills/data/gild/scripts/gild_export.py --list
```

> **`--only` 的参数是聚源表名, 不是上一代那种数据集 key** (`bs` / `stock_quote_1d` 已不存在)。
> 写错表名会硬报错并给出相近名提示, 不会静默跳过 —— 上一代整个数据集无声消失过。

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

2. 切到 Finder / U盘 / 邮件附件框, Cmd+V 粘出 gild_export.py
   (同时带上 snapshot_gild_db.py —— 导出前要先跑一次 --inventory)

2b. 远端首次运行前配好 Oracle 凭据 (脚本已不含明文凭据):
   同目录放 gild_export_config.json (模板 gild_export_config.example.json),
   或 export GILD_ORACLE_USER / GILD_ORACLE_PASSWORD / GILD_ORACLE_HOST / GILD_ORACLE_SERVICE_NAME

3. 在远端环境跑:
   python3 snapshot_gild_db.py --inventory     # 先对齐清单
   python3 gild_export.py --only <表名列表>    # 或不加 --only 跑全量
   (中断后 python3 gild_export.py --resume 续跑)

4. 收件后告诉我接收路径, 我跑本地 gild_import + verify_raw
```

导出脚本自动处理:
- SQLAlchemy + oracledb 连接 Oracle (thin 连不上老服务端时自动切 thick)
- 每张表 `SELECT * FROM <表>`, 分片表按年份半开区间 `col >= :y0 AND col < :y1`
- 起点向库实测 (`_probe_min_year`), 不用任何写死的起始年
- Oracle 查询 → parquet (zstd, 列名一律小写) → tar.gz → 按 48MB 分片
- 大表自动降级拆分: 年→半年→行分块
- 异常捕获: 单表失败不阻断其余; 失败时查 ALL_TAB_COLUMNS 把真实列结构写进 `_failures/` 随包搬回
- 包名带时间戳 `gild_export_<时间戳>.partNNN.bin` —— 两轮导出不会互相覆盖
- 输出 manifest.json: MD5 校验 + 行数统计

**传输**: 将 `gild_packages/` 下的文件逐个邮件发送。

**导入（本地）**:
```bash
# 导入（按表整目录替换）
.venv/bin/python3 agent/skills/data/gild/scripts/gild_import.py /path/to/received/
# 自动: 拼接分片 → 解压 → MD5 校验 → 归档到 .data/raw/gild/
# 目录里有多批导出包时会直接报错并列出, 用 --package <时间戳> 指定装哪一批

# 装完验收
.venv/bin/python3 agent/skills/data/gild/scripts/verify_raw.py
```

**SQL 规则** (原表镜像, 2026-09-09 起):
```sql
-- 只有一种形态: SELECT * FROM <表>
-- 分片表加半开区间:  WHERE <year_col> >= :y0 AND <year_col> < :y1
--
-- 以下全部禁止 (都是上一代的东西, 已从脚本删除):
--   ✗ JOIN SecuMain 换可读代码   → InnerCode 原样落地, 缝合在 matrix 层做
--   ✗ WHERE SecuCategory/SecuMarket 过滤
--   ✗ 列裁剪 / CASE 映射 / UNION 合并
--   ✗ CamelCase → snake_case 改名 → 列名只做小写, 不改词形
```

> 为什么: JOIN SecuMain 曾让 25 张表行数炸开 (最高 67 倍), 因为一个 CompanyCode
> 对应多个证券 (A/B/H 股)。详见本文顶部「raw 存储形态」章节。
> 代码轴缝合关系仍记在 `references/join_dependencies.md`, 但那是 matrix 层的参考, 不是 export 的。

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

1. 重建 raw 文档 (README / FIELD_INDEX / matrix_schema 头, 别手写):
   `.venv/bin/python3 agent/skills/data/gild/scripts/build_raw_harness.py`
2. 刷新 StateIndex: `.venv/bin/python3 -m quant_core.state_index rebuild`
3. 推 NAS —— **推送期间不要并发改写本地文件**, 否则 NAS 会留旧内容而文件数完全一致,
   查不出来 (2026-09-15 实测 1878 个文件中招)。推完按逐文件字节数复核。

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

## 已落地的表

**原表镜像下不再有"数据集"这一层** —— raw 目录名就是聚源表名, 一张表一个目录:
`.data/raw/gild/<表名>/{YYYY.parquet | data.parquet}`。当前 138 张。

清单不在本文档手工维护 (维护不动, 也必然过期), 以这几处为准:

```bash
.venv/bin/python3 agent/skills/data/gild/scripts/gild_export.py --list   # 该导什么 (登记表)
.venv/bin/python3 agent/skills/data/gild/scripts/verify_raw.py           # 已落地什么 + 还缺什么
grep -n "关键词" .data/raw/gild/FIELD_INDEX.md                            # 哪张表有这个字段
```

已知的两类"缺", 都**不是**重导能解决的 (见 `_provenance.json`):

- `ED_ProducerPIForMP` —— 聚源字典有, **本实例没有部署**
- `Bond_Code` / `LC_7PercentChange` / `LC_Buyback` / `LC_STIBDividend` /
  `LC_STIBPerformForecast` / `LC_ShareStru` —— 实例比本地字典少 1–6 列

> 上一代那张"数据集 → 聚源表 → export key"映射表 (含 `bs` / `stock_quote_1d` 等 key 与
> STIB ✅/⚠️ 列) 已随上一代 export 一并退役。旧 raw 归档在 `.data/raw/gild_legacy/`,
> 23 个 matrix 类仍指向它, 迁移是另一条线的事。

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
