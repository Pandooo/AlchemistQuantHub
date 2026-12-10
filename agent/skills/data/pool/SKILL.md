---
name: pool
description: 源无关、独立自包含、可跨项目/跨人分发的标准股票池/研究域（Pool）原子构建与读取 Skill。内置 7 个纯原子脚本（scripts/，零外部项目依赖、零跨 skill 依赖、包内全相对导入），支持宽表掩码、长表成分及 PIT 进出区间 [entry_date, exit_date) 回放，脚本沉淀在 data/pool/，数据原子写入用户指定目标目录（阿里云环境落 /lakebase/<user>/private/pools/），并提供 PoolReader 与 load_universe_mask 动态交集读取方法。触发词：/auto-data:pool、股票池构建、建 pool、全 A 池、成分股池。插件：auto-data
argument-hint: [操作: ingest | run | scaffold | list | inspect | get | members-at | intersect | validate-name | catalog-scan | delete]
allowed-tools: [Read, Glob, Grep, Bash, Edit, AskUserQuestion]
phase: forward
produces:
  - "data/pool/<name>.py (可选 Class-Based 构建脚本)"
  - "<target_pool_root>/<name>/ (data.parquet + _manifest.json + README.md) 或 <name>.parquet"
---

# Pool — 源无关、独立自包含的标准股票池 / 研究域 Skill

> **核心边界（独立、自包含、零外部框架依赖）**：
> - **唯一职责**：把任意来源的成分/研究域数据（宽表布尔掩码、长表成分记录、或 PIT 进出区间表 `[entry_date, exit_date)`）转为标准 **Pool（股票池）**，两阶段原子写入用户指定目标目录，并提供 `PoolReader` 与 `load_universe_mask` 动态交集读取能力。
> - **零外部依赖、不含宿主治理**：全部代码内置于本 skill 同级 `scripts/`（7 个纯 `.py` 文件，100% 相对导入，不依赖外部 `<project>` 平台代码也不强依赖其他 skill），完整规约与写盘纪律随包置于 [[pool/references/schema_and_intersection.md|schema_and_intersection]] 与 [[pool/references/storage_and_cloud_discipline.md|storage_and_cloud_discipline]]。拷贝整个 `pool/` 目录给同事即可独立开箱即用，治理交由用户自行维护。
> - **工作约定（共享给同事可直接照用）**：
>   - **Class-Based 脚本存放位置**：`data/pool/<name>.py`（继承零依赖 `BasePool`，可用 `cli.py scaffold` 生成、`cli.py run` 运行）；
>   - **数据写入目标位置**：由用户通过 `--root` 指定任意目录；**若在阿里云 Lakebase 环境下，默认落盘 `/lakebase/<user>/private/pools/`**；
>   - **读取方法**：`PoolReader(root).load(name)` / `members_at(name, date)` / `load_universe_mask(pool, filters=[...])`。

---

## 一、内置 7 文件引擎结构 (`scripts/`)

| 文件 | 职责 |
|---|---|
| `symbols.py` | Wind 证券代码归一化（`.SH/.SZ/.BJ`，含北交所 `920xxx.BJ`）与出口风格翻译 |
| `manifest.py` | 3 条命名硬底线（Wind `{code}`、禁轮次号、字符安全）、`_manifest.json`、自动 `README.md`、Parquet Footer `b"matrix_manifest"` 与目录扫盘 |
| `builder.py` | 支持 3 种形态（`wide` / `long` / PIT `intervals` 进出区间回放 `intervals_to_pool_mask`）、两阶段原子落盘 `save_pool` / `ingest_pool` 与零依赖 `BasePool` / `run_pool_script` / `scaffold_pool_script` |
| `reader.py` | 单根/多根 `PoolReader`（`load` / `members_at` / `coverage_stats` / `inspect`）与跨层动态交集 `load_universe_mask` |
| `cli.py` | 自举独立 CLI（`ingest` / `run` / `scaffold` / `list` / `inspect` / `get` / `members-at` / `intersect` / `validate-name` / `catalog-scan` / `delete`） |
| `__init__.py` / `__main__.py` | 统一公开 API 导出与 `python -m` 入口 |

---

## 二、开箱即用指南

设 `<SKILL_DIR>` 为本 `SKILL.md` 所在目录，`<TARGET_ROOT>` 为目标股票池目录（本地如 `./data_store/pools`，阿里云如 `/lakebase/<user>/private/pools`）。

### 2.1 Class-Based 脚本工作流（脚本沉淀到 `data/pool/`）

```bash
# 1) 在 data/pool/ 生成 Class-Based Pool 构建脚本模板（支持 intervals / long / wide）
python3 <SKILL_DIR>/scripts/cli.py scaffold --name vendor_000300 --output-dir data/pool --format intervals

# 2) 编辑 data/pool/vendor_000300.py 实现 build() 后执行落盘至目标目录
python3 <SKILL_DIR>/scripts/cli.py run data/pool/vendor_000300.py --root <TARGET_ROOT>
```

### 2.2 常用 CLI 命令（含 PIT 区间直转、读取与动态交集）

| 场景 | 命令示例 |
|---|---|
| **PIT 进出区间文件一键回放为股票池** | `python3 <SKILL_DIR>/scripts/cli.py ingest -i idx_changes.csv -n vendor_000300 -r <TARGET_ROOT> --format intervals --symbol-col code --entry-col in_date --exit-col out_date --calendar-file cal.csv` |
| **宽表/单文件落盘（如全 A `ALL.parquet`）** | `python3 <SKILL_DIR>/scripts/cli.py ingest -i all_mask.parquet -n ALL -r <TARGET_ROOT> --single-file` |
| **列举 / 查看覆盖度与水位** | `python3 <SKILL_DIR>/scripts/cli.py list -r <TARGET_ROOT>` · `inspect -n vendor_000300 -r <TARGET_ROOT> --json` |
| **查询 T 日 PIT 成分股列表** | `python3 <SKILL_DIR>/scripts/cli.py members-at -n vendor_000300 -r <TARGET_ROOT> --date 2025-12-31 --json` |
| **基础池 + 原子过滤矩阵动态求交集** | `python3 <SKILL_DIR>/scripts/cli.py intersect --pool <TARGET_ROOT>/vendor_000300 --filter <MATRIX_ROOT>/is_st:exclude_true --filter <MATRIX_ROOT>/ipo_days:gt:500 --json` |
| **命名校验 / 扫盘目录索引** | `python3 <SKILL_DIR>/scripts/cli.py validate-name vendor_000300 --json` · `catalog-scan -r <TARGET_ROOT> --json` |

### 2.3 Python 写入与读取 API

```python
import sys
sys.path.insert(0, "<SKILL_DIR>")  # 同事脱离宿主仓库独立使用时加此行
from scripts import BasePool, PoolReader, load_universe_mask, save_pool

# 写入：支持 wide / long / intervals 三种形态自动成形并两阶段原子落盘
save_pool(
    intervals_df,
    name="vendor_000300",
    root="<TARGET_ROOT>",          # 阿里云环境填 "/lakebase/<user>/private/pools"
    format="intervals",
    symbol_col="secucode",
    entry_col="indate",
    exit_col="outdate",
    calendar=trading_calendar,
    sources=["vendor"],
)

# 读取：支持多根优先级（如公共池优先 -> 个人池）
reader = PoolReader(["/lakebase/public/pools", "<TARGET_ROOT>"], code_style="wind")
mask_df = reader.load("vendor_000300", start="2020-01-01", end="2025-12-31")
members = reader.members_at("vendor_000300", "2025-12-31")

# 最佳实践：基础池 + 原子过滤矩阵动态求交集（自动统一 Wind 代码，内置空交集/骤降告警）
tradable = load_universe_mask(
    mask_df,
    filters=[
        ("<MATRIX_ROOT>/cn_stock_is_st", "exclude_true"),
        ("<MATRIX_ROOT>/cn_stock_is_suspended", "exclude_true"),
        ("<MATRIX_ROOT>/cn_stock_ipo_days", "gt", 500),
    ],
)
```

> *配套标准数据技能：矩阵见 [[matrix/SKILL.md|matrix]]，特征集见 [[feature/SKILL.md|feature]]；云上落地路径另见 [[aliyun-data-build/SKILL.md|aliyun-data-build]]。详细规范见随包参考文档：[[pool/references/schema_and_intersection.md|schema_and_intersection]] · [[pool/references/storage_and_cloud_discipline.md|storage_and_cloud_discipline]]。*

---

## 三、Pool 专属核心规范

1. **短小命名（3 条硬底线）+ `_manifest.json` 承载完整维度**：
   - 字符安全、禁研究轮次号、**涉及指数一律采用 Wind `{code}`**（如 `ALL`、`000300`、`vendor_000300`、`000300_clean`，严禁 `hs300`/`zz500`/`csi1000`）；
   - 完整来源与过滤条件写入同目录 `_manifest.json`。
2. **时间最大化原则 + 严格 PIT**：
   - 池在资产维度收窄范围，但**时间维度必须尽可能覆盖引用源全历史**，保证不同区间的研究复用同一份股票池；
   - 成分变动严格按 `[entry_date, exit_date)` 回放，**严禁用最新成分反推历史**；所有 ST/停牌/退市过滤须使用 T 日已知状态。
3. **Wind 代码统一 + 两阶段原子写盘**：
   - 物理存储为 `DatetimeIndex × Wind symbol (bool)`（`True` = 在池内），同位写入 `_manifest.json` + 自动渲染 `README.md` + Parquet Footer `b"matrix_manifest"`；
   - 默认 `allow_overwrite=False`（口径修正升版本号写新路径，防止共享文件系统并发读缓存失效）。
4. **动态交集优先**：
   - 优先维护稳定基础池（如 `ALL`、`000300`、`000905`），临时多条件过滤通过 `load_universe_mask()` 在代码层动态求交集，避免为每种组合生成大量一次性派生池。

---

## 四、质量检查与禁止项

- 落盘后查看 `cli.py inspect` 中的 `coverage`：核对每日有效成分数平滑合理（无断崖或全零日 `zero_days == 0`）、交易日历无缺失、Wind 代码无重复列。
- 禁止在 `scripts/` 内引入任何宿主 `<project>` 框架依赖；禁止用最新成分反推历史；禁止非标指数别名或原地覆盖旧目录。
