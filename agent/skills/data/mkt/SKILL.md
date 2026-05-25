---
name: mkt
description: 内部 MKT Oracle 库 (10.70.13.71:1521/rsdb) 数据运维工具。汇集 Barra CNE5 官方因子 + 朝阳永续 TTM 滚动一致预期等内部落地数据。授权网络人工搬运, 落地到 .data/raw/mkt/. 触发词：/auto-data:mkt
argument-hint: [数据需求描述 / -i N 增量]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
phase: forward
depends-on:
  - "用户在授权网络环境 (能 reach 10.70.13.71:1521) 可执行 mkt_export.py 并把 packages 邮件搬运回本地"
  - "agent/skills/data/mkt/scripts/mkt_export.py 自包含单文件 (依赖 oracledb / sqlalchemy / pandas / pyarrow)"
produces:
  - ".data/raw/mkt/<dataset>/<year>.parquet (by_year, zstd)"
  - ".data/raw/mkt/manifest_<datasets>.json (manifest 溯源)"
---

# /auto-data:mkt — MKT 内部 Oracle 库数据运维

## ⚠ 字段查询硬约束

**通用规则见 `CLAUDE.md` "数据使用流程 → ★ raw 字段判断硬约束"**: 字段判断前必扫 `.data/raw/mkt/FIELD_INDEX.md`, 不允许只读单表 README 外推. MKT 库表少 (当前 3 个), FIELD_INDEX 直接覆盖完整列定义.

## 核心理念

**MKT = 内部自建 Oracle 落地库, 汇集多源数据, 授权网络人工搬运。**

```
用户需求 → 查 .data/raw/mkt/README.md + FIELD_INDEX.md → 已有 → 增量 -i N → 远端导出 + 本地合并
                                                       → 未覆盖 → 远端 ALL_TAB_COLUMNS 探索 → 增 DATASETS 注册
```

| 编码 | 说明 |
|------|------|
| **TRADE_CODE** | 朝阳永续表主键 (如 `000001.SZ`), DT 为 VARCHAR2(8) 'YYYYMMDD' |
| **V_ZQDM** | Barra 表主键 (与 TRADE_CODE 同形), V_DATE 为 VARCHAR2(10) 'YYYY-MM-DD' 或 'YYYYMMDD' |
| **SIZE_** | Oracle 保留字规避命名, 导出后重命名为 `size` |
| **ESTU** | Barra estimation universe 标志, 主键之一 |

---

## 数据结构

| 数据集 | Oracle 表 | 主键 | 量级 | 状态 |
|--------|-----------|------|------|------|
| **rsk** | MKT.T_BARRA_CNE5S_LOCALID_RSK | V_ZQDM + V_DATE + ESTU | ~5000 只/日 × 28 列 → 100-200 MB/年 | 按需搬运, 2000~2027 |
| **dret** | MKT.T_BARRA_CNE5_LOCALID_DRET | V_ZQDM + V_DATE | ~5000 只/日 × 7 列 | ⚠️ 源端仅 2000~2001 已弃用 |
| **forecast** | MKT.CN_EQ_STOCK_FORECAST | TRADE_CODE + DT | ~5000 只/日 × 15 列, 125 万行/年 | TTM 滚动一致预期 |

---

## 工作流程 (5 Phase)

### Phase 1: 理解需求 + 定位表

1. 提取维度: Barra 风险因子 / 因子收益 / 一致预期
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

**沉淀知识**: 发现新表后, 在 `mkt_export.py` 的 DATASETS 注册 + 补 `_sql_xxx` / `_sql_xxx_quarter` SQL 函数。

### Phase 3: 数据搬运 (一键导出 + 邮件传输 + 本地导入)

#### 脚本架构

```
agent/skills/data/mkt/scripts/
├── mkt_export.py        ★ 远端导出脚本 (自包含, cp 到 MKT Oracle 环境执行)
├── mkt_import.py            本地导入: 拼接分片→解压→MD5校验→归档到 .data/raw/mkt/
└── mkt_merge_incr.py        增量合并 (本地执行, 按日期切年合并 + 主键去重)
```

**关键原则**: `mkt_export.py` 是自包含单文件, **仅 docstring/SQL/DATASETS 注册修改在这里发生**。用户将此文件 cp 到 MKT Oracle 可达环境执行, 产出 tar.gz 分片后邮件搬回。AQH 本机可跑 `--list / --dry-run`。

**导出 (远程 MKT Oracle 环境)**:

```bash
# 远端 (能 reach 10.70.13.71:1521 + 装好 oracledb / sqlalchemy / pandas / pyarrow):
python3 mkt_export.py --list                          # 列出可用数据集
python3 mkt_export.py --only rsk --year-start 2010   # 按年导出
python3 mkt_export.py -i 30 --only rsk               # 增量 30 天 (推荐日常维护)
python3 mkt_export.py --dry-run -i 30 --only rsk     # 验证 SQL 不连库
python3 mkt_export.py --only rsk --force-years 2017 2021  # 紧急重搬指定年

# 输出: ./mkt_packages/ 下的 ≤48MB 分片 (tar.gz + manifest.json)
```

**本地清单预览** (远端执行前先在 AQH 本机检查):
```bash
.venv/bin/python3 agent/skills/data/mkt/scripts/mkt_export.py --list
```

### ★ 汇报约定: 引导用户复制脚本到远端

任何会触发远端导出的工作流, 在汇报时**必须**给出一键复制脚本到 macOS 剪贴板的命令:

```bash
# mkt_export.py 文件本身 → macOS 剪贴板 (粘出文件而非文本)
osascript -e 'tell app "Finder" to set the clipboard to (POSIX file "/Users/panyue/Projects/AlchemistQuantHub/agent/skills/data/mkt/scripts/mkt_export.py")'
```

**汇报模板**:

```
需要在远端 MKT Oracle 服务器执行导出。请按以下步骤:

1. 复制脚本文件到剪贴板:
   osascript -e 'tell app "Finder" to set the clipboard to (POSIX file "/Users/panyue/Projects/AlchemistQuantHub/agent/skills/data/mkt/scripts/mkt_export.py")'

2. 切到 Finder / U盘 / 邮件附件框, Cmd+V 粘出 mkt_export.py (~32 KB)

3. 在远端环境跑:
   python3 mkt_export.py -i 30 --only rsk

4. 收件后告诉我接收路径, 我跑本地 mkt_merge_incr.py 合并增量
```

导出脚本自动处理:
- SQLAlchemy + oracledb 连接 MKT Oracle 11.x
- Oracle 查询 → parquet (zstd 压缩, 单年流式) → tar.gz → 按 48 MB 分片
- 按季度分块 (默认 `--quarterly`) 降低单次失败影响
- 完整性校验 (年天数 ≥ 200 / 跨度 ≥ 10 月), 失败移至 `.FAILED_coverage.parquet`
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
```

### Phase 4: 验证导入数据

导入后人工抽查:

```bash
# 检查最新文件覆盖
ls -la .data/raw/mkt/cn_eq_barra_cne5/rsk/
# 抽查最新年份覆盖
.venv/bin/python3 -c "import pandas as pd; df = pd.read_parquet('.data/raw/mkt/cn_eq_barra_cne5/rsk/2026.parquet'); print('rows:', len(df), 'date range:', df.trade_date.min(), '~', df.trade_date.max())"
```

### Phase 5: 收尾

1. 更新 `.data/raw/mkt/README.md` (数据集清单 + 最新状态)
2. 必要时更新 `.data/raw/mkt/FIELD_INDEX.md`
3. 跑 `/auto-data:align` 五方一致性审计

---

## 知识体系

```
agent/skills/data/mkt/
├── SKILL.md               (本文件)
├── __init__.py
├── references/            (按需扩展: 表字段映射 / 编码体系)
└── scripts/
    ├── mkt_export.py      (远端自包含)
    ├── mkt_import.py      (本地)
    └── mkt_merge_incr.py  (本地)
```

---

## ASK 触发点

| 场景 | 操作 |
|------|------|
| references/ 未覆盖目标表 | AskUserQuestion 确认是否需要远端 ALL_TAB_COLUMNS 探索 |
| 增量模式选择 (-i N) | 展示当前文件末日, 询问 lookback days |
| 收到邮件分片 | 询问接收路径, 跑本地 import + merge_incr |
| 覆盖率校验失败 | 展示 .FAILED_coverage 文件 + 建议 --force-years 重搬 |
