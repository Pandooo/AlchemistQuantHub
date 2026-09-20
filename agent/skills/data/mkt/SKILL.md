---
name: mkt
description: 内部 MKT Oracle 库与独立 MAC 研究平台 Oracle 库的数据运维工具。两个库使用不同连接配置，分别由 mkt_export.py 与 mac_export.py 在授权网络环境人工搬运；MKT 落 .data/raw/mkt/，MAC 落独立 .data/raw/mac/。触发词：/auto-data:mkt
argument-hint: [数据需求描述 / -i N 增量(N=交易日)]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
phase: forward
depends-on:
  - "用户在相应授权网络环境可分别执行 mkt_export.py 或 mac_export.py，并把 packages 邮件搬运回本地"
  - "mkt_export.py 与 mac_export.py 均为自包含单文件 (依赖 oracledb / sqlalchemy / pandas / pyarrow)"
  - "MAC 连接通过独立 JSON 配置或 MAC_ORACLE_* 环境变量提供，不读取 MKT 连接串"
produces:
  - ".data/raw/mkt/<dataset>/<year>.parquet (by_year, zstd)"
  - ".data/raw/mac/<table>/{history/year=YYYY,recent/date=YYYY-MM-DD,undated}/data.parquet"
  - ".data/raw/mkt/manifest_<datasets>.json (manifest 溯源)"
  - ".data/cache/<user>_corpus_<name>/{article,report,report_replay_index,ppt_replay_audit,chart,image,static_asset_inventory,documents,blocks,edges,audit}.parquet (MAC组装语料)"
  - ".data/static/{software,http,inline,base64,mac_static_asset_index.parquet,manifests/{manifest,asset_records}快照} (MAC静态图片; ★ 2026-09-18 起 .data/static 是 symlink → 绿联 NAS market:shennan/static, 本地无副本 — 写入过 SMB 较慢, 且必须先 /auto-data:ugreen connect 挂上池才能读写)"
---

# /auto-data:mkt — MKT 内部 Oracle 库数据运维


## 🚀 导出改造 (2026-09-09, 与 gild/gogoal/wind 同批)

### 已做

- **凭据外置** —— `CONN_STR` 里曾硬编码账号密码 + 主机 IP + 服务名, 而本文件在 git 里。
  现改为同目录 `mkt_export_config.json` 或 `MKT_ORACLE_*` 环境变量, 与其他三个源一致。
- **arraysize 50000** (`--arraysize` 可调; oracledb 原生默认才 100)。
- **Ctrl+C 能停** —— 当前年份写完就停, 已完成分片保留。mkt 本来就是原子写入
  (`.tmp` 校验通过才 rename), 中断不会留半成品。第二次 Ctrl+C 强退。
- **失败自动抓 DDL** —— 查 `ALL_TAB_COLUMNS` 把真实列结构写进 `_failures/`, 随包搬回。

### 仍待处理: 分年查询的索引失效

`WHERE SUBSTR(V_DATE, 1, 4) = :year` **对列套函数, 索引直接失效**, 每个年份分片
退化成一次全表扫描。`edbdata` 从 1952 年起 —— 74 个年份 = 74 次全表扫描。
gild 侧实测这类改造是 **30 倍** 收益。

**但 mkt 暂不改**, 因为它比其他三个源多两层逻辑, 改成一次扫描会绕过去:

- **覆盖度校验** `min_days_per_year` / `min_month_span` —— 按年导完即校验该年数据是否够密
- **季度细分** `sql_fn_quarter` —— 大年份进一步切成季度导

这两个是 mkt 特有的质量门, 不能为了快而丢掉。等 gild 走完
`snapshot_gild_db.py` + `diff_gild_new.py` 的对账流程、这套方法被真实数据验证过之后,
再连同覆盖度校验一起重构。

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

**通用规则见 `CLAUDE.md` "数据使用流程 → ★ raw 字段判断硬约束"**: 字段判断前必扫 `.data/raw/mkt/FIELD_INDEX.md`, 不允许只读单表 README 外推. MKT 库表少, FIELD_INDEX 直接覆盖完整列定义.

## 核心理念

**MKT = 内部自建 Oracle 落地库；MAC = 独立的研究平台 Oracle 库。两者连接配置严格隔离，均通过授权网络人工搬运。**

```
MKT需求 → 查 .data/raw/mkt/README.md + FIELD_INDEX.md → 远端导出 → 本地合并
MAC需求 → 查 .data/raw/mac/README.md + FIELD_INDEX.md → full/incremental包 → 主键合并+滚动分区 → 原子安装 → 关系组装
```

| 编码 | 说明 |
|------|------|
| **V_ZQDM** | Barra 表主键 (与 TRADE_CODE 同形), V_DATE 为 VARCHAR2(10) 'YYYY-MM-DD' 或 'YYYYMMDD' |
| **SIZE_** | Oracle 保留字规避命名, 导出后重命名为 `size` |
| **ESTU** | Barra estimation universe 标志, 主键之一 |

---

## 数据结构

| 数据集 | Oracle 表 | 主键 | 量级 | 状态 |
|--------|-----------|------|------|------|
| **rsk** | MKT.T_BARRA_CNE5S_LOCALID_RSK | V_ZQDM + V_DATE + ESTU | ~5000 只/日 × 28 列 → 100-200 MB/年 | 按需搬运, 2000~2027 |
| **dret** | MKT.T_BARRA_CNE5_LOCALID_DRET | V_ZQDM + V_DATE | ~5000 只/日 × 7 列 | ⚠️ 源端仅 2000~2001 已弃用 |
| **mac_*** | 独立 MAC Oracle 的 MAC.T_MAC_APP_* 14表 | 原生/逻辑复合 PK | Article/Report/Text/Chart/Topic/Image 关系图 | 独立连接；滚动年/日分区；Oracle raw 与静态图片使用两个独立包 |

---

## 工作流程 (5 Phase)

### Phase 1: 理解需求 + 定位表

1. 提取维度: Barra 风险因子 / 因子收益 / 其他 MKT 表
2. **查 references/**: `agent/skills/data/mkt/references/` (按需补充表字段映射)
3. 已有 → Phase 3; 未覆盖 → Phase 2

### Phase 2: 远端字典探索

当 references/ 未覆盖目标表时, 在远端 Oracle 环境直查:

```sql
-- 查找 MKT.*  表
SELECT TABLE_NAME FROM ALL_TABLES WHERE OWNER='MKT' ORDER BY TABLE_NAME;
-- 查看表结构
SELECT COLUMN_NAME, DATA_TYPE FROM ALL_TAB_COLUMNS WHERE OWNER='MKT' AND TABLE_NAME = 'XXX';
```

**沉淀知识**: MKT 新表只在 `mkt_export.py` 注册；MAC 新表只在 `mac_export.py` 注册。两个 exporter 不共享连接常量或 DATASETS。

### Phase 3: 数据搬运 (一键导出 + 邮件传输 + 本地导入)

#### 脚本架构

```
agent/skills/data/mkt/scripts/
├── mkt_export.py            ★ MKT 远端导出脚本 (自包含)
├── mac_export.py            ★ MAC 远端导出脚本 (自包含、独立连接)
├── mac_static_export.py     ★ Article/CustomChart 静态图片清单与内网导出器
├── mac_export_config.example.json  MAC 连接配置模板（不含真实凭据）
├── mkt_import.py            本地导入: 按 package_kind 归档 MKT 或原子安装 MAC
├── mkt_merge_incr.py        增量合并 (本地执行, 按日期切年合并 + 主键去重)
├── mac_raw_catalog.py       MAC raw 表级 README/FIELD_INDEX 自动投影
├── mac_raw_partition.py     MAC 滚动年/日分区 + 主键 upsert + 原子压实
├── mac_topic_from_md.py     从项目关系文档全量 Topic 表生成标准单表 full 包
└── mac_report_corpus.py     MAC article/report/chart/image 关系组装 + CacheWriter
```

**关键原则**:

- `mkt_export.py` 只访问 MKT，继续使用 MKT 自身连接配置。
- `mac_export.py` 只访问 MAC，必须通过 `--config`、`MAC_EXPORT_CONFIG` 或 `MAC_ORACLE_*` 提供独立连接；真实凭据不得提交仓库。
- MAC Article/ArticleBody/ItemStructure/Topic/TopicItem 必须导出完整源表；正式发布根过滤在本地
  `mac_report_corpus.py` 执行。这样 raw 保留旧版内容子记录和孤立 Structure 子树，
  可沿显式血缘复原历史正文。raw 逻辑目录继续命名为 `structure`，但 Oracle
  事实源是 `MAC.T_MAC_APP_ITEM_STRUCTURE`；废弃的
  `MAC.T_MAC_APP_STRUCTURE` 只允许作为已有本地快照的兼容输入。
- `mac_export.py` 只导出 Oracle 原始表，不下载图片；静态图片由 canonical
  语料生成 `static_asset_inventory.parquet` 后交给 `mac_static_export.py`。
- 三类脚本分别产出 `mkt_export.*`、`mac_export.*` 与
  `mac_static_export.*`，本地统一由
  `mkt_import.py` 识别；MAC 必须通过 manifest/MD5、主键与发布过滤校验，
  再按 source 根目录原子切换到 `.data/raw/mac/`。
- AQH 本机可在不连接数据库时运行两个脚本的 `--list` / `--dry-run`。

**导出 (远程 MKT Oracle 环境)**:

```bash
# 远端 (能 reach 10.70.13.71:1521 + 装好 oracledb / sqlalchemy / pandas / pyarrow):
python3 mkt_export.py --list                          # 列出可用数据集
python3 mkt_export.py --only rsk --year-start 2010   # 按年导出
python3 mkt_export.py -i 30 --only rsk               # 增量 30 个**交易日** (推荐日常维护)
python3 mkt_export.py --dry-run -i 30 --only rsk     # 验证 SQL 不连库
python3 mkt_export.py --only rsk --force-years 2017 2021  # 紧急重搬指定年

# 输出: ./mkt_packages/ 下的 ≤48MB 分片 (tar.gz + manifest.json)
```

**导出（远程 MAC Oracle 环境）**:

```bash
# 复制模板后仅在远端填写实际连接信息；不要把 mac_export_config.json 提交仓库
cp mac_export_config.example.json mac_export_config.json
python3 mac_export.py --list
python3 mac_export.py --config ./mac_export_config.json --dry-run

# 默认原子导出 14 表；Image raw 只保持 Oracle 原字段
python3 mac_export.py --config ./mac_export_config.json

# 已有13表 raw base 时可只补 Image 全量表
python3 mac_export.py --config ./mac_export_config.json --only mac_image

# 日常增量使用半开更新时间窗口
python3 mac_export.py --config ./mac_export_config.json \
  --mode incremental \
  --since 2026-07-25T00:00:00 --until 2026-07-26T00:00:00

# 输出: ./mac_packages/ 下的 mac_export.tar.gz 或 ≤48MB 分片
```

连接配置也可用环境变量提供：`MAC_ORACLE_CONN_STR`，或
`MAC_ORACLE_USER`、`MAC_ORACLE_PASSWORD`、`MAC_ORACLE_HOST`、
`MAC_ORACLE_PORT` 与 `MAC_ORACLE_SERVICE_NAME`（或 `MAC_ORACLE_SID`）。

**静态图片导出（本地生成清单，内网下载）**:

```bash
# 本地 canonical builder 同步生成去重清单
.venv/bin/python3 \
  factor/panyue/agent_market_research_training/exploration/build_mac_report_corpus.py

# 把脚本和 static_asset_inventory.parquet 放到内网同一工作目录后执行
python3 mac_static_export.py export \
  --inventory ./static_asset_inventory.parquet \
  --work-dir ./mac_static_work \
  --output-dir ./mac_static_packages

# 已有旧清单任务正在运行时，把新脚本和清单另存为 v2，不动旧任务文件
# 先预览新清单减旧清单的确定性集合差，新旧任务必须使用不同 work-dir
python3 mac_static_export_v2.py export \
  --inventory ./static_asset_inventory_v2.parquet \
  --exclude-inventory ./static_asset_inventory.parquet \
  --work-dir ./mac_static_work_v2_delta \
  --output-dir ./mac_static_packages_v2_delta \
  --source-scope internal \
  --plan-only

# plan 的“净新增”核对无误后，删除 --plan-only 才执行差量下载
python3 mac_static_export_v2.py export \
  --inventory ./static_asset_inventory_v2.parquet \
  --exclude-inventory ./static_asset_inventory.parquet \
  --work-dir ./mac_static_work_v2_delta \
  --output-dir ./mac_static_packages_v2_delta \
  --source-scope internal

# 仅当交接流程明确需要 Base64 时使用兼容开关
python3 mac_static_export.py export \
  --inventory ./static_asset_inventory.parquet \
  --work-dir ./mac_static_work \
  --output-dir ./mac_static_packages \
  --include-base64

# 仅下载公网图片，不探测任何内网 locator
python3 mac_static_export.py export \
  --inventory ./static_asset_inventory.parquet \
  --work-dir ./mac_external_static_work \
  --output-dir ./mac_external_static_packages \
  --source-scope external \
  --include-external \
  --include-base64
```

清单覆盖 canonical Article/Report 的 `content_html/body_html` 中全部相对和
绝对 `img src`、被 canonical 文档引用的 CustomChart 派生封面
`software/static/image/chart/cover/cover_chart_{int(V_ID)}_0.png`，以及被
canonical 文档引用的 `Image.V_PATH`。未关联的历史封面和 Image/Office/PDF
附件保留在 raw/canonical 数据集，不进入日常静态搬运。下载前按 canonical
locator 去重，下载后用 SHA256 做完整性与重复审计；`.png` 优先探测同键
`.svg`。SQLite 状态库支持失败重试与断点续跑。
直接 HTTP URL 在发请求前会把中文和空格确定性 percent-encode，同时保留
inventory 中的原始 URL alias，避免 `urllib` 的 ASCII 编码错误。
下载调度只维持至多 `workers` 个在途任务，不会预先向线程池提交整份清单；
启动时立即打印任务参数，每 10 秒打印在途/待处理心跳，每完成 25 项打印
进度。按 `Ctrl+C` 时会取消未启动任务、把本次 `running` 状态重置为
`pending`，CLI 随即退出；下次使用同一个 `work-dir` 即可断点续跑。
`--source-scope` 可重复传入并按 inventory 的确定性网络分类独立处理。Base64
载荷经 importer 与二进制逐字节校验后保存在 `.data/static/base64/`；Web
仍通过 `.data/static/http/` 等二进制对象和 allowlist index 回放。
`--exclude-inventory` 可重复传入任意含 `request_id` 的旧 parquet 清单；
筛选在下载和状态库初始化之前按 canonical `request_id` 做并集排除，不依赖
URL 原文或 inventory schema 版本。命令会输出原始数、scope 筛选数、旧清单
重叠数和净新增数，并把同样的审计写入新工作目录
`selection_audit.json`。正在运行的旧任务不得与差量任务共用 `work-dir`，
也不得覆盖其 inventory 文件。

**本地清单预览** (远端执行前先在 AQH 本机检查):
```bash
.venv/bin/python3 agent/skills/data/mkt/scripts/mkt_export.py --list
.venv/bin/python3 agent/skills/data/mkt/scripts/mac_export.py --list
```

### ★ 汇报约定: 引导用户复制脚本到远端

任何会触发远端导出的工作流, 在汇报时**必须**给出一键复制脚本到 macOS 剪贴板的命令:

```bash
# MKT exporter 文件本身 → macOS 剪贴板 (粘出文件而非文本)
osascript -e 'tell app "Finder" to set the clipboard to (POSIX file "/Users/panyue/Projects/AlchemistQuantHub/agent/skills/data/mkt/scripts/mkt_export.py")'

# MAC exporter 与无凭据配置模板分别复制
osascript -e 'tell app "Finder" to set the clipboard to (POSIX file "/Users/panyue/Projects/AlchemistQuantHub/agent/skills/data/mkt/scripts/mac_export.py")'
osascript -e 'tell app "Finder" to set the clipboard to (POSIX file "/Users/panyue/Projects/AlchemistQuantHub/agent/skills/data/mkt/scripts/mac_export_config.example.json")'

# MAC 静态 exporter 与清单分别复制
osascript -e 'tell app "Finder" to set the clipboard to (POSIX file "/Volumes/panyue_ssd/Projects/AlchemistQuantHub/agent/skills/data/mkt/scripts/mac_static_export.py")'
osascript -e 'tell app "Finder" to set the clipboard to (POSIX file "/Volumes/panyue_ssd/Projects/AlchemistQuantHub/.data/cache/panyue_corpus_agent_market_research_training_mac/static_asset_inventory.parquet")'
```

**汇报模板**:

```
需要在远端 MKT Oracle 服务器执行导出。请按以下步骤:

1. 复制脚本文件到剪贴板:
   osascript -e 'tell app "Finder" to set the clipboard to (POSIX file "/Users/panyue/Projects/AlchemistQuantHub/agent/skills/data/mkt/scripts/mkt_export.py")'

2. 切到 Finder / U盘 / 邮件附件框, Cmd+V 粘出 mkt_export.py (~32 KB)

3. 在远端环境跑:
   python3 mkt_export.py -i 30 --only rsk   # N 的单位是交易日

4. 收件后告诉我接收路径, 我跑本地 mkt_merge_incr.py 合并增量
```

MAC 流程使用同样的 Finder 复制方式。full 与 incremental 包都由
`mkt_import.py /path/to/received --prefix mac_export` 导入；MAC 不经过
MKT 的 `mkt_merge_incr.py`，而由 `mac_raw_partition.py` 按原生主键 upsert、
滚动压实并原子切换。独立静态包使用
`mkt_import.py /path/to/received --prefix mac_static_export` 校验并安装。

导出脚本自动处理:
- SQLAlchemy + oracledb 分别连接 MKT / MAC Oracle
- Oracle 查询 → parquet (zstd 压缩, 单年流式) → tar.gz → 按 48 MB 分片
- MKT 按季度分块降低单次失败影响，并执行年度覆盖校验
- MAC full 按行分片生成 14 表一致快照；incremental 按
  `V_UPDATE_TIME ∈ [since, until)` 拉取变化行
- Image raw 只保留原始 `V_PATH` 等 Oracle 字段；静态 exporter 独立读取
  canonical 清单，开发环境默认通过 `10.71.10.43:9000` 访问 MinIO；
  MinIO 二进制按 bucket/object key 镜像打包，其他内网 URL 使用 request ID
  命名空间；本地 importer 校验 manifest、对象及可选 Base64 后安装到
  `.data/static/` 并更新 alias 索引，同时把全量 locator 成功/失败审计保存到
  `.data/static/manifests/asset_records__<export_time>.parquet`
- 已有 raw base 时允许单表/部分表 full 包分批到达；包内目标表完整替换，
  未导出表保持 base 事实，整个 source 通过审计后原子切换
- ArticleBody 按所属任意 Article（含非正式内容支持行）更新时间增量拉取；
  FilterControl 按
  Filter/Control 两端更新时间拉取，且必须定期 full 对账删除
- 增量模式: `REPLACE(V_DATE, '-', '') >= TO_CHAR(SYSDATE - N, 'YYYYMMDD')` 兼容两种日期格式

**传输**: 将 `mkt_packages/` 下的文件逐个邮件发送。

**导入 (本地)**:

```bash
# 全量导入 (覆盖式, 备份 .bak):
.venv/bin/python3 agent/skills/data/mkt/scripts/mkt_import.py /path/to/received/

# 增量合并 (按年合并到现有 parquet, 截断重叠 + PK 去重):
.venv/bin/python3 agent/skills/data/mkt/scripts/mkt_merge_incr.py /path/to/received/

# 仅校验不安装:
.venv/bin/python3 agent/skills/data/mkt/scripts/mkt_import.py /path/to/received/ --verify-only

# MAC 包可显式限定前缀:
.venv/bin/python3 agent/skills/data/mkt/scripts/mkt_import.py /path/to/received/ --prefix mac_export --verify-only
.venv/bin/python3 agent/skills/data/mkt/scripts/mkt_import.py /path/to/received/ --prefix mac_export

# MAC 静态图片包:
.venv/bin/python3 agent/skills/data/mkt/scripts/mkt_import.py /path/to/received/ --prefix mac_static_export --verify-only
.venv/bin/python3 agent/skills/data/mkt/scripts/mkt_import.py /path/to/received/ --prefix mac_static_export

# 若项目 MAC 关系文档已保存完整 Topic 文本表：
# 先校验固定字段、主键、来源区段 hash 和 staging package
.venv/bin/python3 agent/skills/data/mkt/scripts/mac_topic_from_md.py --validate-only
# 再复用 mkt_import 的 partial-full 分区与原子 source 切换
.venv/bin/python3 agent/skills/data/mkt/scripts/mac_topic_from_md.py
```

`mac_topic_from_md.py` 只接受
`factor/panyue/agent_market_research_training/MAC库核心数据表以及其相应关系.md`
中 `### Topic` 到 `#### Topic_Item` 之间唯一的 `text` 数据块。脚本把源文档、
区段和 SHA256 写入 manifest，并在临时 staging 中生成 parquet；禁止把该脚本
改成绕过 importer 直接写 `.data/raw/mac/topic/`。

**MAC 跨表组装（导入后，本地执行）**:

```bash
# 只验证关系图和数据质量，不写 cache
.venv/bin/python3 agent/skills/data/mkt/scripts/mac_report_corpus.py --validate-only

# 输出 article/report/report_replay_index/ppt_replay_audit
# + chart/image/static_asset_inventory/documents/blocks/edges/audit
.venv/bin/python3 agent/skills/data/mkt/scripts/mac_report_corpus.py
```

MAC 关系规则：

- Word v1: `Article → ArticleBody → Component(APP_ID=8) → Text`
- Word v2:
  `Article → ArticleBody → Component(APP_ID=3) → Article → ... → Text`，
  nested Article 递归展开并执行 cycle gate
- Word v3: `Article.V_BODY_ID → Text`
- Component 的 APP_ID 协议统一按本节末尾的 2/3/7/8/9 映射分派，不使用
  跨表主键命中猜类型
- Word 历史补充: `正式根 Article → Article(parent_id=root_id)`，仅在 uploader、
  标题和 PIT 时点校验通过后展开支持行正文
- Word PIT: `publish_ts` 与报告排序只使用正式根 `Article.V_PUBLISH_TIME`；
  nested Article、Component、Text 的 create/update time 不得改变根报告时点
- Topic:
  `Article/Report.V_TOPIC_ID → Topic.V_ID` 与
  `Topic → TopicItem → Article(APP_ID=3)/Report(APP_ID=6)` 合并去重并分别保留
  血缘；根标题为空时按直接 Topic 优先、TopicItem priority 稳定排序选择首个
  非空 `Topic.V_TITLE`，生成 `Topic.title_第[root.version]期`
- 训练语料噪音只在 canonical 层排除，raw 永久保留：`linyaheng` 全部文档；
  Article 371；`panyue/zuoyafei/fengdong/yanghaiquan` 的周度工作报告；以及三代
  协议回放后正文仍为 `missing` 的任意周度工作报告。每条规则必须写独立 audit。
- PPT:
  `Report → ItemStructure递归树`，每个 Structure 节点按自身
  `V_APP_ID=2/3/7/8/9/14/22` 与 `V_ITEM_ID` 显式分派
  `Chart(_Custom)/Article/Component/Text/Image`。`APP_ID=2` 没有
  `V_IS_CUSTOM`，必须要求 `V_ITEM_ID` 在 Chart/CustomChart 中唯一命中；
  其余类型不得跨表猜接。Structure 缺失但根精确命中 Text 时
  使用可审计的 Text fallback；根行缺失但完整 Structure 中存在
  `parent_id=root_id` 的直接子树时使用可审计的 orphan-child fallback。
  `report.structure_root_id` 保存源根字段；
  `report_root_resolution=structure/text_fallback/orphan_children_fallback/
  missing_structure_root_id/missing_structure` 区分字段为空与关系断链。
  `ppt_replay_audit.parquet` 逐篇保存互斥 `blank_reason`；`image_only` 只依据
  显式 Image block，不得把跨表同值当作 Image 血缘
- Image:
  `ItemStructure(APP_ID=9/14/22) → Image`，或
  `ItemStructure(APP_ID=7) → Component(APP_ID=9) → Image`
  按显式协议命中；
  Text HTML 的 `img src` 使用静态清单 alias 对齐。Web 只读取
  `mac_static_asset_index.parquet` 白名单，并通过受限接口返回 hash 复核通过的
  `.data/static` 文件，不访问原内网 URL。Report 画廊同时合并 HTML 图片、
  显式 Image block 和 `static_asset_inventory` 中该 Report 引用的
  CustomChart cover；未进入白名单的 internal 资源只返回待搬运计数
- 公共扩展: `Text.data-card → Chart`、`CustomChart.parent_id → Chart`、
  `Chart.filter_id → Filter → FilterControl → Control`
- Component 严格按协议分派：
  `APP_ID=2 → Chart/CustomChart(V_IS_CUSTOM)`、
  `APP_ID=3 → Article`、`APP_ID=7 → Component`、
  `APP_ID=8 → Text`、`APP_ID=9 → Image`；ItemStructure 另有历史图片协议
  `APP_ID=14/22 → Image`。未知 APP_ID 与缺失目标进入 audit，
  不做跨表主键猜测。
- 同标题、近时间或跨表 ID 碰撞不得自动接正文，只能进入 recovery audit。

### Phase 4: 验证导入数据

导入后人工抽查:

```bash
# 检查最新文件覆盖
ls -la .data/raw/mkt/cn_eq_barra_cne5/rsk/
# 抽查最新年份覆盖
.venv/bin/python3 -c "import pandas as pd; df = pd.read_parquet('.data/raw/mkt/cn_eq_barra_cne5/rsk/2026.parquet'); print('rows:', len(df), 'date range:', df.trade_date.min(), '~', df.trade_date.max())"
```

### Phase 5: 收尾

1. MKT 更新 `.data/raw/mkt/README.md`；MAC importer 自动重建
   `.data/raw/mac/README.md + FIELD_INDEX.md + 各表 README`
2. 检查 manifest 历史与关系组装 audit
3. 跑 `/auto-data:align` 三方对齐审计

---

## 知识体系

```
agent/skills/data/mkt/
├── SKILL.md               (本文件)
├── __init__.py
├── references/            (按需扩展: 表字段映射 / 编码体系)
└── scripts/
    ├── mkt_export.py      (MKT 远端自包含)
    ├── mac_export.py      (MAC 远端自包含、独立连接)
    ├── mac_static_export.py (静态清单 + 内网图片导出)
    ├── mac_export_config.example.json (MAC 无凭据配置模板)
    ├── mac_raw_catalog.py (MAC raw 数据字典投影)
    ├── mkt_import.py      (本地)
    ├── mkt_merge_incr.py  (本地)
    └── mac_report_corpus.py (本地关系组装 + CacheWriter)
```

---

## ASK 触发点

| 场景 | 操作 |
|------|------|
| references/ 未覆盖目标表 | AskUserQuestion 确认是否需要远端 ALL_TAB_COLUMNS 探索 |
| 增量模式选择 (-i N) | 展示当前文件末日, 询问回看多少个**交易日** |
| 收到邮件分片 | 询问接收路径, 跑本地 import + merge_incr |
| 覆盖率校验失败 | 展示 .FAILED_coverage 文件 + 建议 --force-years 重搬 |
| MAC `V_ITEM_ID` 零命中/多命中 | 保留 unresolved audit，不猜 V_APP_ID 类型 |

---

## 增量口径 (2026-09-16 用户定)

`-i N` 的 **N 是交易日**, 不是自然日。交易日历直接取
`MKT.T_BARRA_CNE5S_LOCALID_RSK.V_DATE` 的取值集合 —— Barra 风险因子逐交易日一版,
它的日期集合就是交易日历本身。

增量条件 = **业务日期窗口 ∪ 更新时间窗口**:
前者保证当日新增一定进来 (即便该表 `UPDATETIME` 没维护), 后者保证回改的旧日期数据
一定进来; 多捞的行合并时按 `merge_key` 去重, 无害。

> 🚨 **此前 `-i` 整块失效且退出码是 0** (2026-09-16 修复): `_sql_to_incremental`
> 的正则找的是 `SUBSTR(V_DATE,1,4) = :year`, 而 2026-09 起 SQL 已整体换成
> sargable 半开区间 `col >= :y0 AND col < :y1`。实测三个 `sql_fn` 对旧正则**全部
> 不匹配** → 每个数据集都走 "WARNING: SQL 未匹配, 跳过" → 产出空包。
> 现在"匹配不上"是**硬报错**, 不再静默跳过。
