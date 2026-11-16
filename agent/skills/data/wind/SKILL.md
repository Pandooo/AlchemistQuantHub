---
name: wind
description: Wind 金融终端数据运维工具。Wind 为落地数据库，非 API — 通过本地 PDF 数据字典定位表，人工搬运数据到本地缓存。触发词：/auto-data:wind
argument-hint: [数据需求描述]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
phase: forward
depends-on:
  - "用户在授权 Oracle 11.x 环境可执行 wind_export.py 并把 packages 邮件搬运回本地"
  - "Wind 数据字典已放入 tmp/：PDF/XLSX 原始版 `tmp/Wind数据字典/`，MD/CSV 转换版 `tmp/Wind数据字典md-csv/`"
produces:
  - ".data/raw/wind/<dataset>/{year}.parquet (by_year)"
  - ".data/raw/wind/<dataset>/all.parquet (snapshot)"
  - ".data/raw/wind/FIELD_INDEX.md (扫描派生)"
---

# /auto-data:wind — Wind 金融终端数据运维


## 🚀 wind_export 重建为原表镜像 (2026-09-15, 用户裁定)

**上一代 `wind_export.py` 已整体退役, 不要按它的心智模型工作。** 它按**需求**组织
raw: 目录名按业务取 (`cn_eq_index_mktinfo_1d`), SQL 按当时的用途裁列、过滤、JOIN。
代价在对账时集中暴露:

- `index_eod_wanda` = `AIndexWindIndustriesEOD` 过滤 881001.WI 再 JOIN 估值表 ——
  同一张原表被拆成两个数据集, 其中一个只有一个代码
- **885001.WI (偏股混合型基金指数) 在任何数据集里都是 0 行** —— 它在 `CMFIndexEOD`,
  而那张表"当时没人要"所以从没导过。需求变了就得重导, 这正是难维护的地方
- `strange_trade` 的 `LIKE '%.SH'` 把其它后缀一并挡了
- 9 个数据集导出时就裁了列 (`AShareEODPrices` 只取 22/25 列)
- `_post_process` 把列名小写并把 `S_INFO_WINDCODE` 改成 `wind_code`, 与字典对不上

现在的脚本只做一件事: **`SELECT * FROM <表>`** —— 没有 JOIN、没有列裁剪、没有行过滤。
原始表怎么长的就怎么落, 需要什么在**消费层**自己筛。

### 表清单 (90 张)

来自本地 Wind 数据字典 89 张 (`browse_winddict.py extract-all` 提取), 剔除债券 5 张
与 `AShareL2Indicators` (用户 2026-09-15 定), 另补 7 张字典未收录但实例确实存在的表
(期权三表 / 融资融券 / 龙虎榜 / 回购 / 滚动一致预期)。**清单以 `--list` 为准, 不在本文档手工维护**:

```bash
.venv/bin/python3 agent/skills/data/wind/scripts/wind_export.py --list   # 本机也能跑, 无需 oracledb
# 共 90 张表 (分年 53 / 整表 37)
```

### 运行

```bash
python3 wind_export.py --list                       # 清单 + 每张表的分片列
python3 wind_export.py                              # 全量, 默认 2 并发
python3 wind_export.py --workers 4                  # 共享库, 调高前确认不挤占他人
python3 wind_export.py --resume                     # 断点续跑
python3 wind_export.py --only AShareEODPrices CMFIndexEOD
python3 wind_export.py --years 2020-2024            # 只补某几年 (只对分年表生效)
python3 wind_export.py -i 10                        # 增量: 最近 10 个**交易日**
python3 wind_export.py --since 2026-08-01           # 增量: 直接指定起点
python3 wind_export.py --dry-run
```

**增量 `-i N` 的三条设计** (与聚源同一套, 口径按万得换):
- 窗口条件落在 **OPDATE** (更新时间) 而不是 `TRADE_DT`/`REPORT_PERIOD` ——
  否则今天新披露的旧报告期数据会漏。★ `OPDATE`/`OBJECT_ID` 这类内部列
  **数据字典不收录**, 只能向实例现问, 某张表没有就退到分片列并告警。
- 交易日历取 `AShareCalendar.TRADE_DAYS` (限 SSE) → `AShareCalendarZL` →
  `AShareEODPrices.TRADE_DT` 反推。
- 产出 `_incremental/<表>.parquet`, 本地 `wind_import.py` 按主键 `OBJECT_ID`
  upsert 回各年份分片 —— 增量行可能落进任何一年, 所以不能"截窗口再追加"。

产出 `./wind_packages/` 下 ≤48MB 的 `wind_export_<时间戳>.partNNN.bin` 分片 + `manifest.json`。

### 这些坑已经踩过, 别再踩一遍

- **分片列是 VARCHAR2 的 `'YYYYMMDD'` 字符串**, 不是 Oracle DATE (字典实测 53 张分片表
  无一例外)。所以年份绑定值是**字符串** (`:y0='20200101'`), 与聚源那边不同 —— 见 `_year_binds`。
  取年份直接切前 4 位, 不走 `pd.to_datetime`。
- **半开区间 `col >= :y0 AND col < :y1`**, 不写 `SUBSTR(col,1,4) = :year` ——
  对列套函数索引直接失效, 每个年份分片退化成一次全表扫描。
- **`--resume` 认的是落地文件**, 不是"跑过一遍"。此前 resume 不生效的根因是
  起点探测每次重跑; 已修 (63e5c85e)。
- **包名带时间戳** (`wind_export_YYYYmmdd_HHMMSS.partNNN.bin`) —— 两轮导出同名会互相
  覆盖, gild 侧实测整包永久拼不起来。判据: 一个包里出现两个"末片尺寸"。
- **列名一律小写** (用户 2026-09-15 裁定, 适用全部 Oracle 导出源)。SQLAlchemy 的 Oracle
  方言本就把全大写标识符折成小写, 现在是显式统一, 不再往回还原。
- **Ctrl+C 能停**: 手动管理线程池, 中断时 `cancel_futures=True`; 不用
  `with ThreadPoolExecutor` (退出时 `shutdown(wait=True)` 会等完全部排队任务,
  表现就是"按了没反应")。第二次 Ctrl+C 强退。
- **失败自动抓 DDL**: 查 `ALL_TAB_COLUMNS` 把真实列结构写进 `_failures/`, 随包搬回。
- **`arraysize` 50000** (oracledb 原生默认才 100)。实测收益有限 (1.4 倍)。
- **`--scan` 默认关闭**: DBA 对全表扫描告警 (2026-09-10)。仅在 `probe_index.py`
  确认该表日期列无索引时才值得开。

### ⛔ 三张问题表 —— 不可用于 PIT (用户 2026-09-18 裁定)

| 表 | 是什么 |
|---|---|
| `AShareFinancialderivative` | 万得自算的 A 股财务衍生 (124 列); 代码轴是 `s_info_compcode` 公司ID |
| `AShareTTMAndMRQ` | 万得自算的 TTM / MRQ 指标 |
| `AIndexFinancialderivative` | 万得自算的**指数级**财务衍生 (5,498 个指数代码) |

三张都**没有公告日列** —— 表建的时候就不是给量化用的。拿报告期当可见日会引入未来函数
(2024Q1 的数据实际 4 月底才披露), 而自算口径本身也无从核对。

- **允许**: 数值比较 / 口径对账
- **禁止**: 作为因子或策略的 PIT 输入

要这些财务指标, 走「**原始 PIT 财报 + 指标逻辑**」自己重建 matrix
(`AShareIncome` / `AShareBalanceSheet` / `AShareCashFlow` 都带 `ann_dt`),
重建结果再拿这三张表做**数值对账** —— 这样既有公告日可做 PIT 切片, 口径也在自己手里。

> 2026-09-18 查过: 目前**没有任何 matrix 类依赖**这三张 (旧的 `cn_eq_stock_finderiv`
> 数据集也没有下游)。所以这条是前瞻约束, 不是待修复的存量问题。
> 聚源的 `FS_USDerivedData` (美股财务衍生) 是同类, 已一并标记。

### raw harness (README / FIELD_INDEX / matrix_schema)

装完 raw 必须跑一次, 否则 `align` 判 FAIL、转不了 matrix:

```bash
.venv/bin/python3 bin/build_raw_harness.py --source wind
```

一份脚本同时服务 gild 与 wind (2026-09-18 从 gild skill 下抽到仓库根): 扫描逻辑、
4 节模板、wiki-link 规则共用, 各源只差「字典长什么样 / 角色列叫什么 / 怎么分业务域」
三件事, 收在脚本里的 `SOURCES`。

**万得的角色列是从落地的 90 张表实际列名统计出来的**, 不是照搬聚源:
`ann` 取 `ACTUAL_ANN_DT > ANN_DT > EST_DT > TRADE_DT`, `biz` 取
`REPORT_PERIOD > EST_REPORT_DT > END_DT`, `symbol` 取 `S_INFO_WINDCODE` (69/90 张有)。
`OBJECT_ID / OPDATE / OPMODE / SEC_ID / CRNCY_CODE` 是落地库内部列, 已排除在角色候选之外。

> ★ 指数成分这类表 (`AIndexMembers` 等) 的代码轴到底是指数还是成分股, 取决于消费端
> 要什么 —— 脚本**刻意不猜**, 留在「待人工确认」里。当前 90 张表里 24 张待确认,
> 转 matrix 前要逐张填 `matrix_schema` 头。

### ★ 导出前先跑 inventory

别拿本地数据字典当表清单/列清单的事实源 —— gild 侧实测字典与实例不一致
(1 张表实例没有, 6 张表实例比字典少列), 而这只有在导完落地对账后才暴露。

```bash
python3 snapshot_wind_db.py --inventory            # 只读字典视图, 不扫业务表
python3 snapshot_wind_db.py --inventory --owner WIND
```
→ `wind_db_inventory.json`, 搬回本机, **表/列清单以它为准**。

### 明文凭据 (安全)

`CONN_STR` 里曾硬编码账号密码 + 主机 IP + 服务名, 而本文件在 git 里。现已外置:

```bash
# 同目录放 wind_export_config.json (已 gitignore)
{"user": "...", "password": "...", "host": "...", "port": 1521, "service_name": "..."}
# 或环境变量 WIND_ORACLE_USER / _PASSWORD / _HOST / _SERVICE_NAME
```

> ⚠ **git 历史里仍有旧的明文凭据, 改这个文件删不掉历史 —— 需要单独轮换。**

### 上一代 raw 的去向

`.data/raw/wind` 里那 34 个按需求组织的业务数据集, 2026-09-17 装新包前整体改名为
`wind_legacy`, 同日按用户裁定**从本地删除** (备份在绿联 NAS 的 `market/wind_legacy/`,
删除前实测 34 个数据集 / 1,211 文件 / 12.6 GiB)。

要拉回: `ugreen_nas.py pull wind_legacy .data/raw/wind_legacy` (需在 NAS 内网)。
仍指向它的 15 个 matrix 类见 `matrix/README.md` 的「wind_legacy 已删除」一节。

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

## ⚠ 字段查询硬约束

**通用规则见 `CLAUDE.md` "数据使用流程 → ★ raw 字段判断硬约束"**: 字段判断前必扫 `.data/raw/wind/FIELD_INDEX.md` 或等价数据字典, 不允许只读单表 README 外推. wind 特例: 数据字典在本地 PDF (非机读), 必须先建索引才能 grep — 详见下文搬运流程.

## 核心理念

**数据字典驱动 + 人工搬运，Agent 负责定位和验证。**

Wind 是落地数据库（Oracle 11.x，非 API），数据获取流程与 iFinD/Tushare 不同：
- Agent 无法直接调用 API 拉取数据
- Agent 的职责：定位**表** → 确认它在 `--list` 的 90 张里 → 告知用户搬运 → 验证导入

```
用户需求 → 查 FIELD_INDEX / references → [已落地] → 直接指到 .data/raw/wind/<表名>/
                                       → [没落地] → 查数据字典定位表 → 登记进 wind_export
                                                                         ↓
                                                              沉淀到 references/
```

> **不要"生成 SQL"** —— 原表镜像下 SQL 只有 `SELECT * FROM <表>` 一种形态, 需求的具体性
> 决定**导哪张表**, 不决定导表的哪一部分 (见下方 P0 铁律)。

---

## ⚠️ Wind 编码体系

Wind 使用 **WindCode** 作为全局主键，格式 `{证券代码}.{交易所}`（如 `600519.SH`），已经是可读代码。

| 编码 | 字段 | 说明 |
|------|------|------|
| **S_INFO_WINDCODE** | Wind 代码 | 600519.SH，全局唯一，直接可读 |
| **S_INFO_COMPCODE** | 公司 ID | 公司级数据使用 |
| **SEC_ID** | 内部证券 ID | **不导出** |

**与聚源的关键区别**: Wind 表直接包含 WindCode，**无需 JOIN** 任何主表 —— 聚源那边要靠
`InnerCode` 关联 `SecuMain` 才知道是哪只证券, wind 不用。所有 SQL 都是 `SELECT * FROM <表>`。

---

## 数据结构类型

| 结构 | 主键 | 典型场景 | Wind 特点 |
|------|------|---------|---------|
| **OV** | S_INFO_WINDCODE | 基本信息、股本 | 直接导出快照 |
| **OTV** | S_INFO_WINDCODE + TRADE_DT 或 REPORT_PERIOD | 日行情、财务报表 | 按年分 parquet |
| **OOTV** | WindCode + 子 WindCode + 日期 | 指数成分、基金持仓 | 两个 WindCode 都已可读 |

---

## 工作流程（5 Phase）

### Phase 1: 理解需求 + 定位表

1. 提取维度：资产类别 / 数据类型 / 频率 / 地区
2. 判定数据结构类型 (OV / OTV / OOTV)
3. **查 references/**：
   - `references/tables_stock.md` — A股基础信息
   - `references/tables_stock_market.md` — A股行情数据
   - `references/tables_stock_fininfo.md` — A股财务数据
   - `references/tables_stock_consensus.md` — A股一致预测
   - `references/tables_fund.md` — 基金相关表
   - `references/tables_index.md` — 指数相关表
4. 已有映射 → Phase 3；未覆盖 → Phase 2
5. **确认表在 `wind_export.py --list` 的 90 张里** —— 不在就要先登记进脚本, 否则导不出来

### Phase 2: 数据字典探索

当 references/ 未覆盖目标数据时，通过 MD 数据字典查找。

```bash
# 列出所有可用表
.venv/bin/python3 agent/skills/data/wind/scripts/browse_winddict.py list

# 查看表概要
.venv/bin/python3 agent/skills/data/wind/scripts/browse_winddict.py overview --table AShareEODPrices

# 查看表全部字段
.venv/bin/python3 agent/skills/data/wind/scripts/browse_winddict.py columns --table AShareBalanceSheet

# 搜索字段
.venv/bin/python3 agent/skills/data/wind/scripts/browse_winddict.py search --keyword 净利润
```

数据字典位置:
- PDF/XLSX 原始版: `tmp/Wind数据字典/` — 覆盖更全, browse 工具优先使用
- MD/CSV 转换版: `tmp/Wind数据字典md-csv/` — 覆盖较少, 作为 PDF 缺失/解析失败时的回退

**当 PDF 未覆盖**（如某些特殊表）时，可直接查 Oracle 库探索：
```sql
-- 查找表名
SELECT TABLE_NAME FROM ALL_TABLES WHERE TABLE_NAME LIKE '%CONSENSUS%';
-- 查看表结构
SELECT COLUMN_NAME, DATA_TYPE FROM ALL_TAB_COLUMNS WHERE TABLE_NAME = 'ASHAREXXXXX';
```

**沉淀知识**: 发现新表后，更新对应的 `references/tables_*.md`。

### Phase 3: 数据搬运（一键导出 + 邮件传输 + 本地导入）

Wind 在封闭网络中，数据通过邮件附件搬运（≤50MB/封）。

#### 脚本架构

```
agent/skills/data/wind/scripts/
├── browse_winddict.py          数据字典探索 (PDF 优先, MD 回退; 本地执行)
├── pdf_to_md.py                PDF → Markdown 转换到 tmp/Wind数据字典md-csv (本地执行)
├── convert_all.py              批量转换 (本地执行)
├── xlsx_samples_to_csv.py      样本格式标准化 (本地执行)
├── wind_export.py        ★    远端导出脚本 (自包含, cp 到 Oracle 环境执行)
├── wind_import.py              本地导入: 拼接分片→解压→校验→归档
├── wind_merge_incr.py          增量合并 (本地执行)
└── validate_import.py          导入验证 (本地执行)
```

**关键原则**: `wind_export.py` 是自包含单文件，**仅 docstring/SQL/打包逻辑修改在这里发生**。用户将此文件 cp 到 Wind 数据库可达的环境执行，产出 tar.gz 分片后邮件搬回。在 AQH 本机只能跑 `--list / --dry-run` 看清单 (无 oracledb 也能跑)。

**新增数据需求时**: Agent 基于 `references/` 知识和 SKILL.md 方法论，直接修改 `wind_export.py` 的 SQL 和 DATASETS 注册。

**导出（远程 Oracle 环境）**:
```bash
# 在远端环境 (Oracle 可达, 已安装 oracledb / sqlalchemy / pandas / pyarrow):
# 把 wind_export.py + snapshot_wind_db.py 带过去, 在远端跑:
python3 snapshot_wind_db.py --inventory     # ① 先对齐清单 (不扫业务表, 几分钟)
python3 wind_export.py --list               # ② 看要导哪 90 张
python3 wind_export.py                      # ③ 全量
python3 wind_export.py --resume             #    中断后原样再跑一次即可
python3 wind_export.py --only AShareEODPrices CMFIndexEOD   # 单表补导
python3 wind_export.py --years 2020-2024 --only AShareEODPrices

# 输出: ./wind_packages/ 下 ≤48MB 分片 wind_export_<时间戳>.partNNN.bin + manifest.json
```

> **`--only` 的参数是表名, 不是数据集名** —— 原表镜像下两者已经是同一个东西。
> 写错表名会硬报错并给出相近名提示, 不会静默跳过。

**本地清单预览** (远端执行前先在 AQH 本机检查):
```bash
.venv/bin/python3 agent/skills/data/wind/scripts/wind_export.py --list
```

### ★ 汇报约定: 引导用户复制脚本到远端

任何会触发远端导出的工作流, 在汇报时**必须**给出一键复制脚本到 macOS 剪贴板的命令, 便于用户 Cmd+V 粘到目标位置 (Finder / 邮件附件 / SCP 目标):

```bash
# wind_export.py 文件本身 → macOS 剪贴板 (粘出文件而非文本)
osascript -e 'tell app "Finder" to set the clipboard to (POSIX file "/Users/panyue/Projects/AlchemistQuantHub/agent/skills/data/wind/scripts/wind_export.py")'
```

**汇报模板** (agent 决定需要远端 export 时按此输出):

```
需要在远端 Wind Oracle 服务器执行导出。请按以下步骤:

1. 复制脚本文件到剪贴板:
   <osascript 命令上面那行>

2. 切到 Finder / U盘 / 邮件附件框, Cmd+V 粘出 wind_export.py (47KB)

3. 在远端环境跑:
   python3 wind_export.py -i 30 --only <数据集列表>

4. 收件后告诉我接收路径, 我跑本地 import
```

导出脚本自动处理:
- SQLAlchemy + oracledb 连接 Oracle 11.x
- Oracle 查询 → parquet (zstd 压缩) → tar.gz → 按 48MB 分片
- 大表自动降级拆分: 年→半年→行分块
- 异常捕获: 单数据集失败不阻断其余导出
- 输出 manifest.json: MD5 校验 + 行数统计

**传输**: 将 `wind_packages/` 下的文件逐个邮件发送。

**导入（本地）**:
```bash
# 将收到的所有分片放在同一目录下
.venv/bin/python3 agent/skills/data/wind/scripts/wind_import.py /path/to/received/
# 自动: 拼接分片 → 解压 → MD5 校验 → 归档到 .data/raw/wind/

# 增量场景: 旧+新两批分别导入后合并
.venv/bin/python3 agent/skills/data/wind/scripts/wind_merge_incr.py
```

**SQL 模板通用规则**:
```sql
-- 1. 无需 JOIN — Wind 表直接包含 S_INFO_WINDCODE
-- 2. 日期过滤: SUBSTR(TRADE_DT, 1, 4) = '{year}' 或范围过滤
-- 3. 财务表: 保留 STATEMENT_TYPE 用于区分报表类型
-- 4. 命名: UPPER_SNAKE_CASE 自动转 lower_snake_case
-- 5. 导出时排除: OBJECT_ID, OPDATE, OPMODE, SEC_ID
```

### Phase 4: 验证导入数据

导入完成后运行验证:

```bash
.venv/bin/python3 agent/skills/data/wind/scripts/validate_import.py --all
```

验证项：
- 文件存在性 + parquet 可读性
- 列名按 `raw_registry` + parquet schema + README/FIELD_INDEX 别名解析，不在脚本中硬编码表级列名
- 主键唯一性按 `raw_registry.unique_key` 解析后的实际列检查
- 行数和日期范围合理性

### Phase 5: 收尾

1. 更新 `.data/raw/wind/FIELD_INDEX.md`
2. 更新 `data/pipeline/CATALOG.md`
3. 更新 `data/pipeline/registry.yaml`

---

## 知识体系

```
agent/skills/data/wind/references/
├── data_dictionary_overview.md    # Wind 编码体系、字段前缀、枚举约定
├── tables_stock.md                # A股: 基本信息 + 日历 + 行业 + 股本 + 分红
├── tables_stock_market.md         # A股: 日行情 + 衍生指标 + 资金流
├── tables_stock_fininfo.md        # A股: BS/IS/CF + 财务指标 + TTM + 业绩快报/预告
├── tables_stock_consensus.md      # A股: 一致预测汇总 (AShareConsensusData)
├── tables_fund.md                 # 基金: 基本信息 + NAV + 持仓 + 资产配置
├── tables_index.md                # 指数: 基本信息 + 行情 + 成分 + 估值
├── naming_conventions.md          # .data/raw/wind/ 命名约定 + 列名转换
└── _raw/                          # PDF 提取 JSON 缓存 (gitignore)
```

---

## 已对接数据集

**原表镜像下不再有"数据集"这一层** —— raw 目录名就是 Wind 表名, 一张表一个目录:
`.data/raw/wind/<表名>/{YYYY.parquet | data.parquet}`。

清单不在本文档手工维护 (维护不动, 也必然过期), 以两处为准:

```bash
.venv/bin/python3 agent/skills/data/wind/scripts/wind_export.py --list   # 该导什么
grep -n "关键词" .data/raw/wind/FIELD_INDEX.md                            # 已落地什么字段
```

> 上一代那张"数据集 → Wind 表"映射表 (`cn_eq_stock_basicinfo` → `AShareDescription` 等
> 24 行) 已随上一代 export 一并退役。旧 raw `.data/raw/wind/` 若还留着旧目录, 属于待清理项。

---

## ASK 触发点

| 场景 | 操作 |
|------|------|
| references/ 未覆盖目标表 | AskUserQuestion 确认是否需要探索数据字典 |
| 数据结构/存储路径未确认 | 展示建议 + 请求确认 |
| SQL 生成完成 | 展示 SQL + 存储指令，请用户执行搬运 |
| 导入验证发现异常 | 展示问题 + 修复建议 |
