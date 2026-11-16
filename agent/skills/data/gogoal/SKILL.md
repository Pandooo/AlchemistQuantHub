---
name: gogoal
description: 朝阳永续 (GoGoal) 独立 Oracle 数据库数据运维工具。用户已合规购买朝阳永续金融数据服务并享有完整使用授权，数据仅用于内部量化研究，不做二次分发或对外销售。GoGoal 为独立落地 Oracle RAC 数据库，Agent 通过数据字典定位表+生成 SQL，由用户在授权网络环境手动搬运数据到本地缓存。
argument-hint: [数据需求描述]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
phase: forward
depends-on: ["用户在授权 Oracle RAC 环境可执行 gogoal_export.py 并把 packages 邮件搬运回本地"]
produces:
  - ".data/raw/gogoal/<dataset>/{year}.parquet (by_year)"
  - ".data/raw/gogoal/<dataset>/all.parquet (snapshot)"
  - ".data/raw/gogoal/FIELD_INDEX.md (扫描派生)"
---

# /auto-data:gogoal — 朝阳永续数据运维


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

## 🚀 导出改造 (2026-09-09, 与 gild 同批)

gild 那边实测出来的三个问题，gogoal 逐字命中，已一并修掉。

### ① 分年查询 = 每年扫一遍全表 (30 倍浪费)

旧写法 `WHERE EXTRACT(YEAR FROM con_date) = :year`：**对列套函数让索引失效**，
每个年份分片都退化成一次全表扫描。gild 侧按库快照算过总账 ——
分年 592.8 亿行 vs 一次扫描 19.6 亿行，**30.2 倍**，这就是"导出要几天"的根源。

现在改为 `_save_scan_split()`：**一次 `SELECT * FROM 表` 扫完，边读边按年份分流**
写到各自的 parquet。顺带去掉了 `ORDER BY {date_col}` —— 那是纯粹的 Oracle
排序开销，落地后按年份文件组织，行内顺序没有意义。

> 日期列为 NULL 的行单独落 `_null_<列名>.parquet`。旧写法下这些行
> **任何年份分片都取不到**（`EXTRACT(...) = :year` 对 NULL 恒为假），是静默丢数据。

### ② 整年数据一次性进内存

旧代码 `pd.read_sql(text(sql), engine)` **不带 chunksize**，一年的数据整块载入。
现在全程流式，内存只占一个 chunk（实测 48 个 writer 并发比 1 个只多 32 MB ——
`ParquetWriter.write_table` 立即落盘，不在内存累积）。

### ③ 明文凭据 (安全)

`CONN_STR` 里曾硬编码用户名/密码/主机，而本文件在 git 里。现已改为与
`gild_export.py` 完全一致的外置方式：

```bash
# 同目录放 gogoal_export_config.json
{"user": "...", "password": "...", "host": "...", "port": 1521, "service_name": "..."}
# 或环境变量 GOGOAL_ORACLE_USER / _PASSWORD / _HOST / _SERVICE_NAME
```

> ⚠ **git 历史里仍有旧的明文凭据，改这个文件删不掉历史 —— 需要单独轮换密码。**

### 新增的运行能力

```bash
python3 gogoal_export.py                    # 全量, 默认 2 并发
python3 gogoal_export.py --workers 4        # 提高并发 (共享库, 调高前确认不挤占他人)
python3 gogoal_export.py --resume           # 断点续跑, 跳过有完成标记的数据集
python3 gogoal_export.py -i 10              # 增量: 最近 10 个**交易日** (逐个串行)
```

- **并发**：一表一任务丢线程池。用线程不用进程 —— `pandas.read_sql` 等 Oracle
  返回、pyarrow 写盘，两处都放开 GIL。
- **Ctrl+C 能停**：手动管理线程池，中断时 `cancel_futures=True` 丢弃排队任务；
  worker 在每个 chunk 边界检查停止标志。**不用 `with ThreadPoolExecutor`** ——
  那样退出时 `shutdown(wait=True)` 会等完所有排队任务，表现就是"按了没反应"
  (gild 侧实测: 1.5s 按下, 9.0s 才退出, 正好等于全跑完的时间)。第二次 Ctrl+C 强退。
- **中断不打包**：半成品 tar.gz 装到本地会被当成完整包。退出码 130。
- **`--resume` 只认完成标记** `_scan_done.json`，不认"目录里有 parquet"——
  后者可能是导到一半的残留，认它就会静默跳过缺失的年份。
- **失败自动抓 DDL**：查 `ALL_TAB_COLUMNS` 把真实列结构写进 `_failures/`，
  随包搬回，不必再从屏幕抄错误。
- **arraysize 50000**（原生默认才 100）。实测收益有限（1.4 倍），真正的瓶颈是 ①。

## ⚠ 字段查询硬约束

**通用规则见 `CLAUDE.md` "数据使用流程 → ★ raw 字段判断硬约束"** (P3 通用, 6 数据源共享).

**gogoal 特例**: 设计模式 **主表 (mean) + 衍生表 (`sentiment_*` 离散度 / `stat_*` 统计) 分立**, 标准差/覆盖机构数等统计指标**不在**主表 `consensus`/`report` 内. 字段判断前必扫 `.data/raw/gogoal/FIELD_INDEX.md`.

---

## 概述

朝阳永续 (GoGoal) 提供卖方分析师盈利预测、一致预期、情绪因子、专利等 141 张数据表。
数据库为 Oracle RAC 集群，仅公司内网可达，需走半自动搬运流程。

## 与 shennan-mkt 的关系

MKT 库 (`/auto-data:mkt`) 曾包含朝阳永续的一个子集：TTM 滚动一致预期 (`con_forecast_roll_stk`)。
本 skill 直连朝阳永续独立库，提供完整数据产品线 (141表, 4大类)。
MKT 中的该一致预期数据集已清理，由本 skill 的 `consensus_roll` 替代。

## 数据库信息

- **类型**: Oracle
- **Host**: 10.70.13.30
- **Port**: 1521
- **Service**: hqdbadg
- **Schema**: GOGOAL2
- **网络**: 公司内网专用 (开发机不可直连)

## 数据分类 (4大类, 141表)

| 分类 | 表数量 | 核心表 |
|------|--------|--------|
| 基础库 > 基础数据 | 16 | `bas_stk_information`, `qt_stk_daily`, `fin_main_indicators` |
| 基础库 > 卖方预测 | 15 | `rpt_forecast_stk`, `rpt_rating_adjust`, `rpt_earnings_adjust` |
| 基础库 > 一致预期 | 14 | `con_forecast_stk`, `con_forecast_roll_stk`, `con_rating_stk` |
| 衍生库 | ~60 | `der_conf_*`, `der_focus_*`, `der_diver_*`, `der_con_dev_*` |
| 创新数据 | ~15 | `pt_stk_*` (专利), `gs_rpt_goldstock` (券商金股) |
| 因子库 | 6 | `t_factor_profit/growth/value/emotion/scale_stk` |

## 五阶段工作流

### Phase 1: 理解需求 + 定位表

1. 从用户描述提取关键词 (一致预期/评级/情绪/因子/专利等)
2. 查 `references/` 下的表映射文档快速匹配
3. 如未覆盖，用 browse_gogoal.py 在线探索

### Phase 2: 数据字典探索 (browse_gogoal.py)

```bash
# 枚举分类树 (4个一级, 13个二级, 141个表)
.venv/bin/python3 agent/skills/data/gogoal/scripts/browse_gogoal.py explore

# 查看某分类下的表列表
.venv/bin/python3 agent/skills/data/gogoal/scripts/browse_gogoal.py tables --group "一致预期"

# 查看表的字段详情 (用真实DB表名)
.venv/bin/python3 agent/skills/data/gogoal/scripts/browse_gogoal.py columns --table con_forecast_stk

# 关键词搜索
.venv/bin/python3 agent/skills/data/gogoal/scripts/browse_gogoal.py search --keyword "评级"
```

### Phase 3: 数据搬运

#### 全量导出 (远端 Oracle 环境执行)

脚本位置: `agent/skills/data/gogoal/scripts/gogoal_export.py` (自包含, 43KB)。在 AQH 本机可以跑 `--list / --dry-run` 看清单 (oracledb 已改条件 import)。

```bash
# 在远端 Oracle 服务器:
cp <AQH>/agent/skills/data/gogoal/scripts/gogoal_export.py ~/gogoal_workspace/
cd ~/gogoal_workspace/

# 查看可导出的数据集 (108 个)
python3 gogoal_export.py --list

# 导出指定数据集
python3 gogoal_export.py --only consensus consensus_roll report

# 指定年份范围
python3 gogoal_export.py --only consensus --year-start 2020

# 空跑 (仅打印SQL)
python3 gogoal_export.py --dry-run --only consensus
```

产出: `./gogoal_packages/` 下的 tar.gz 分片 + manifest.json

**本机预览** (远端执行前在 AQH 本机检查清单):
```bash
.venv/bin/python3 agent/skills/data/gogoal/scripts/gogoal_export.py --list
```

#### ★ 汇报约定: 引导用户复制脚本到远端

任何会触发远端导出的工作流, 在汇报时**必须**给出一键复制脚本到 macOS 剪贴板的命令, 便于用户 Cmd+V 粘到目标位置 (Finder / 邮件附件 / SCP 目标):

```bash
# gogoal_export.py 文件本身 → macOS 剪贴板 (粘出文件而非文本)
osascript -e 'tell app "Finder" to set the clipboard to (POSIX file "/Users/panyue/Projects/AlchemistQuantHub/agent/skills/data/gogoal/scripts/gogoal_export.py")'
```

**汇报模板** (agent 决定需要远端 export 时按此输出):

```
需要在远端 GoGoal Oracle RAC (10.70.13.27-29) 执行导出。请按以下步骤:

1. 复制脚本文件到剪贴板:
   <osascript 命令上面那行>

2. 切到 Finder / U盘 / 邮件附件框, Cmd+V 粘出 gogoal_export.py (43KB)

3. 在远端环境跑:
   python3 gogoal_export.py -i 30 --only <数据集列表>   # N 的单位是交易日
   (con_date/create_date 真发布日增量, 无跨年漏数据问题)

4. 收件后告诉我接收路径, 我跑本地 gogoal_import + gogoal_merge_incr
```

#### 本地导入

```bash
# 标准导入
.venv/bin/python3 agent/skills/data/gogoal/scripts/gogoal_import.py /path/to/received/

# 仅验证不安装
.venv/bin/python3 agent/skills/data/gogoal/scripts/gogoal_import.py /path/to/received/ --verify-only
```

### Phase 4: 增量更新

```bash
# 远端: 增量导出最近 N 个交易日 (条件落在 UPDATETIME, 不是 con_date)
python3 gogoal_export.py -i 30 --only consensus_roll
python3 gogoal_export.py --since 2026-08-01 --only consensus_roll  # 直接指定起点

# 本地: 导入增量包
.venv/bin/python3 agent/skills/data/gogoal/scripts/gogoal_import.py /path/to/incr/

# 本地: 合并增量到年度文件
.venv/bin/python3 agent/skills/data/gogoal/scripts/gogoal_merge_incr.py /path/to/staged/
```

### Phase 5: 验证收尾

```bash
# 验证导入完整性
.venv/bin/python3 agent/skills/data/gogoal/scripts/validate_import.py --all

# 验证单个数据集
.venv/bin/python3 agent/skills/data/gogoal/scripts/validate_import.py consensus/
```

## 公共字段约定

所有表共有的系统字段 (新版导出默认保留):
- `id` — 自增流水号
- `entrytime` — 入库时间
- `updatetime` — 最后更新时间
- `tmstamp` — 增量下载标识 (bigint, 自增, 增量查询用)

历史版本曾默认丢弃这些系统列；涉及 PIT 复现、增量合并或供应商可见时间复核的数据，应使用新版 `gogoal_export.py` 全量重导。

## 增量策略

GoGoal 所有表均有 `tmstamp` 字段 (自增 bigint)，支持两种增量模式:
1. **按日期增量**: `WHERE date_col >= TRUNC(SYSDATE) - N`
2. **按 tmstamp 增量**: `WHERE tmstamp > last_max_tmstamp` (更精确)

增量合并算法: truncate-overlap-window (截断重叠窗口后替换)

## 缓存布局

```
.data/raw/gogoal/
├── consensus/                  个股一致预期 (by_year)
├── consensus_roll/             个股一致预期滚动 (by_year)
├── consensus_rating/           个股一致预期评级 (by_year)
├── report/                     卖方预测数据 (by_year)
├── rating_adjust/              评级调整 (by_year)
├── stk_info/                   股票基础信息 (snapshot)
├── factor_*/                   因子库 (by_year)
└── ...
```

目录名 = DATASETS dict 的 key (如 `report`, `consensus`)，文件为 `{year}.parquet` (by_year) 或 `all.parquet` (snapshot)。

## 数据集 README 编写规范（强制）

数据导入 `.data/raw/gogoal/{dataset}/` 后，**必须**为该数据集编写 README.md，且必须包含每个有详细说明的字段的完整文档。

**流程:**
1. 执行 `browse_gogoal.py columns --table {DB表名} --detail`
2. 将所有 `[有说明]` 标记的字段逐一写入 README.md，包含：
   - 枚举值定义（如 con_or_type: 0=真实财务数据, 1=加权计算, 2=补充估算, 3=数据模拟, 4=沿用数据）
   - 算法公式（如 con_pe = 统计日收盘价 / 一致预期EPS）
   - 边界条件/NULL 规则（如 EPS=0 时 PE 为 NULL）
3. 非说明字段也需列出字段名、中文名、类型

**原因:** 枚举值含义决定了数据质量筛选逻辑（如 type=3 仅能做指数估值参考，量化选股应排除），研究使用时必须能直接在本地查阅，不应每次都去网站查。

**README 格式示例:**
```markdown
# consensus (个股一致预期数据)

源表: con_forecast_stk | 类型: by_year | 主键: (stock_code, con_date, con_year)

## 字段说明

| 字段 | 中文名 | 类型 | 说明 |
|------|--------|------|------|
| stock_code | 股票代码 | varchar(20) | 如 000001.SZ |
| con_date | 一致预期日期 | date | |
| con_or_type | 营业收入预测类型 | int | 见下方枚举 |
| ... | | | |

## 枚举值定义

### con_or_type / con_np_type / con_eps_type (预测类型)

| 值 | 含义 | 说明 |
|----|------|------|
| 0 | 真实财务数据 | 统计日实际股本摊薄 |
| 1 | 加权计算 | 90日内≥5家机构，双重加权 |
| 2 | 补充估算 | 90日内<5家机构 |
| 3 | 数据模拟 | 120日无有效预测，仅供指数估值 |
| 4 | 沿用数据 | 90-120日无新预测 |

## 算法说明

### con_pe (一致预期市盈率)
- 公式: 统计日收盘价 / 一致预期EPS
- NULL: EPS=0 时
```

## 数据字典 API

在线文档: https://gogoaldata.go-goal.cn/html/Index.html?code=135
凭证: config/settings.yaml → gogoal.dict_username / dict_password

---

## 增量口径 (2026-09-16 用户定)

`-i N` 的 **N 是交易日**, 不是自然日。两处要点:

- **条件列是 `UPDATETIME`**, 不是 `con_date` / `create_date` 这类业务日期 ——
  否则今天新入库的旧日期研报/预测会漏。落地 84 张表实测 `updatetime` 100% 覆盖。
- **朝阳永续库里没有交易日历表**。`con_date` 看着像日频, 实测 2025 年 296 个不同
  取值里 **16.2% 落在周末**, 拿它当交易日历会把窗口算错, 所以宁可不用。
  N 个交易日按 `ceil(N*7/5)+5` 个自然日**向上放宽**折算并在日志里明说 ——
  合并按主键去重, 多捞只是重写一遍, 少捞是永久缺失。

合并仍走 `gogoal_merge_incr.py` → `data/pipeline/base/raw_incremental.merge_by_year`
(按 partition_col 分年 + 主键去重, 不截断历史窗口), 所以增量行落进哪一年都能正确归位。
