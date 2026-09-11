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


## 🚀 导出改造 (2026-09-09, 与 gild/gogoal 同批)

### ① 14 个数据集的分年查询让索引失效

`WHERE SUBSTR(REPORT_PERIOD, 1, 4) = :year` —— **对列套函数, 索引直接失效**,
每个年份分片退化成一次全表扫描。中招的 14 个:
`bs / is / cf / fin_indicator / fin_derivative / consensus / consensus_rolling /
profit_express / profit_notice / hk_bs / hk_is / hk_cf /
fund_stock_portfolio / fund_asset_portfolio`。

另外 11 个用 `TRADE_DT >= :y0 AND <= :y1`,虽然 sargable, 但取一整年往往仍走全表扫描
(gild 侧实测: 范围写法只比 EXTRACT 快 1.58 倍, 远不是索引生效该有的量级)。

现在统一走 `_save_scan_split()`: **一次 `SELECT * FROM 主表` 扫完, 边读边按年份分流**。
gild 侧按库快照算过总账 —— 分年 592.8 亿行 vs 一次扫描 19.6 亿行, **30.2 倍**。
想退回老模式用 `--per-year`。

### ② wind 的日期是字符串, 分流逻辑与 gild/gogoal 不同

`TRADE_DT` / `REPORT_PERIOD` / `END_DT` 都是 **VARCHAR8**(`'20240101'`), 不是 DATE。
所以取年份**直接切前 4 位**, 不走 `pd.to_datetime`(格式杂且慢)。
实测覆盖了 `None` 和空串 `''` 两种空值, 都会归进 `_null_<列名>.parquet` ——
旧写法下这些行在任何年份分片里都取不到, 是静默丢数据。

各数据集的日期列登记在 `DATE_COL`(25 个, 其中 23 个由 SQL 自动提取,
`index_eod_wanda` / `opt_valuation_1d` 因带表别名前缀而手工补)。

### ③ 明文凭据 (安全)

`CONN_STR` 里曾硬编码账号密码 + 主机 IP + 服务名, 而本文件在 git 里。现已改为与
`gild_export.py` 一致的外置方式:

```bash
# 同目录放 wind_export_config.json
{"user": "...", "password": "...", "host": "...", "port": 1521, "service_name": "..."}
# 或环境变量 WIND_ORACLE_USER / _PASSWORD / _HOST / _SERVICE_NAME
```

> ⚠ **git 历史里仍有旧的明文凭据, 改这个文件删不掉历史 —— 需要单独轮换。**

### 新增的运行能力

```bash
python3 wind_export.py                  # 全量, 默认 2 并发
python3 wind_export.py --workers 4      # 提高并发 (共享库, 调高前确认不挤占他人)
python3 wind_export.py --resume         # 断点续跑, 跳过有完成标记的数据集
python3 wind_export.py --no-package     # 只导不打包 (产物留 staging, 便于检查)
python3 wind_export.py --per-year       # 退回老的分年查询模式
```

- **Ctrl+C 能停**: 手动管理线程池, 中断时 `cancel_futures=True` 丢弃排队任务;
  worker 在每个 chunk 边界检查停止标志。**不用 `with ThreadPoolExecutor`** ——
  那样退出时 `shutdown(wait=True)` 会等完所有排队任务, 表现就是"按了没反应"
  (gild 侧实测: 1.5s 按下, 9.0s 才退出, 正好等于全跑完的时间)。第二次 Ctrl+C 强退。
- **`--resume` 只认完成标记** `_scan_done.json`, 不认"目录里有 parquet"——
  后者可能是导到一半的残留, 认它就会静默跳过缺失年份。
- **staging 的清理时机**: `--resume` 时不清 (否则"续跑"变成"从头再来");
  打包后只在**全部成功**时清理, 有失败则保留供续跑。
- **失败自动抓 DDL**: 查 `ALL_TAB_COLUMNS` 把真实列结构写进 `_failures/`, 随包搬回。
- **arraysize 50000**(原生默认才 100)。实测收益有限(1.4 倍), 真正瓶颈是 ①。

### 仍待处理

- **9 个数据集是显式列清单**(其余 29 个已是 `SELECT *`), 有缺列风险 ——
  gild 那边实测出 933 个字段当初没 SELECT。等 gild 导完后按同样方式对账确认。
- **2 个数据集含 JOIN**(`index_eod_wanda` / `opt_valuation_1d`), 有行数炸开风险 ——
  gild 侧 25 张表因 JOIN 炸开, 最高 67 倍。一次扫描取的是主表, JOIN 的对手表
  需要另行登记为独立数据集。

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
- Agent 的职责：定位所需的表和字段 → 生成 SQL → 告知用户搬运路径 → 验证导入数据

```
用户需求 → 查 references/ → [已有] → 生成 SQL + 存储路径 → 告知用户搬运
                           → [未知] → 查 MD 数据字典 → 定位表 → 生成 SQL
                                                        ↓
                                              沉淀到 references/
```

---

## ⚠️ Wind 编码体系

Wind 使用 **WindCode** 作为全局主键，格式 `{证券代码}.{交易所}`（如 `600519.SH`），已经是可读代码。

| 编码 | 字段 | 说明 |
|------|------|------|
| **S_INFO_WINDCODE** | Wind 代码 | 600519.SH，全局唯一，直接可读 |
| **S_INFO_COMPCODE** | 公司 ID | 公司级数据使用 |
| **SEC_ID** | 内部证券 ID | **不导出** |

**与聚源的关键区别**: Wind 表直接包含 WindCode，**无需 JOIN** 任何主表。所有 SQL 都是简单的 `SELECT ... FROM Table`。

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
# 把 wind_export.py 带过去 (脚本带过去后), 在远端跑:
python3 wind_export.py --list
python3 wind_export.py --only stock_basic eod_prices bs is cf consensus
python3 wind_export.py --only index_all --year-start 2000
python3 wind_export.py --dry-run --only stock_basic
python3 wind_export.py --incremental -i 30 --only eod_prices bs is cf
python3 wind_export.py -i 30 --only index_all

# 输出: ./wind_packages/ 下的 ≤48MB 分片文件 (tar.gz + manifest.json)
```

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

> 缓存路径遵循命名约定 `.data/raw/wind/{数据集名}/`，详见 `references/naming_conventions.md`。当前状态和完整配置见 `data/pipeline/registry.yaml`。

| 数据集 | Wind 表 |
|--------|---------|
| cn_eq_stock_basicinfo | AShareDescription |
| cn_eq_stock_mktinfo_1d | AShareEODPrices |
| cn_eq_stock_fininfo | AShareBalanceSheet / AShareIncome / AShareCashFlow |
| cn_eq_stock_finind | AShareFinancialIndicator |
| cn_eq_stock_valinfo | AShareEODDerivativeIndicator |
| cn_eq_stock_capitalization | AShareCapitalization |
| cn_eq_stock_freefloat | AShareFreeFloat |
| cn_eq_stock_dividinfo | AShareDividend |
| cn_eq_stock_industries | AShareIndustriesClass |
| cn_eq_stock_consensus | AShareConsensusData |
| cn_eq_stock_consensus_rolling | AShareConsensusRollingData |
| cn_eq_stock_profitexpress | AShareProfitExpress |
| cn_eq_stock_profitnotice | AShareProfitNotice |
| cn_eq_index_basicinfo | AIndexDescription |
| cn_eq_index_mktinfo_1d | AIndexEODPrices |
| cn_eq_index_members | AIndexMembers |
| cn_eq_index_valinfo | AIndexValuation |
| cn_eq_index_wind_industries_mktinfo_1d | AIndexWindIndustriesEOD ⟕ AIndexValuation |
| cn_eq_index_wind_members | AIndexMembersWIND |
| cn_eq_index_wanda | AIndexWindIndustriesEOD ⟕ AIndexValuation (LEGACY: 881001.WI 专用) |
| cn_fund_basicinfo | ChinaMutualFundDescription |
| cn_fund_nav | ChinaMutualFundNAV |
| cn_fund_stock_portfolio | ChinaMutualFundStockPortfolio |
| cn_fund_asset_portfolio | ChinaMutualFundAssetPortfolio |

---

## ASK 触发点

| 场景 | 操作 |
|------|------|
| references/ 未覆盖目标表 | AskUserQuestion 确认是否需要探索数据字典 |
| 数据结构/存储路径未确认 | 展示建议 + 请求确认 |
| SQL 生成完成 | 展示 SQL + 存储指令，请用户执行搬运 |
| 导入验证发现异常 | 展示问题 + 修复建议 |
