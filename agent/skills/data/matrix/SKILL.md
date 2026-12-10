---
name: matrix
description: 源无关、独立自包含、可跨项目/跨人分发的标准矩阵化原子引擎 Skill。内置 9 个纯原子脚本（scripts/，零外部项目依赖、零数据源预设、包内全相对导入），可将任意来源数据（Excel/CSV/Parquet/JSON、任意数据库查询 DataFrame、API 响应或内存计算结果）一键转换为标准 PIT 矩阵并落盘至用户指定目录（阿里云环境落 /lakebase/<user>/private/matrix/），支持在 data/matrix/ 下编写零依赖 Class-Based 构建脚本并提供严格 PIT 只读读取方法。触发词：/auto-data:matrix、矩阵化、matrixify、构建/查询标准 matrix。插件：auto-data
argument-hint: [操作: ingest | run | scaffold | list | inspect | get | validate-name | catalog-scan | delete]
allowed-tools: [Read, Glob, Grep, Bash, Edit, AskUserQuestion]
phase: forward
produces:
  - "data/matrix/<name>.py (可选 Class-Based 构建脚本)"
  - "<target_matrix_root>/<name>/ (按年/日分块 parquet + _manifest.json + README.md)"
  - "<root>/CATALOG.json & CATALOG.md"
---

# Matrix — 源无关、独立自包含的标准矩阵化原子引擎 Skill

> **核心边界（公允、原子、开箱即用，零外部框架依赖）**：
> - **唯一职责**：把**任意来源**的数据转为标准 **PIT 矩阵（Matrix）**，原子写入用户指定的目标目录，并提供标准 PIT 只读读取方法。
> - **不绑定任何数据来源、不含宿主治理**：无论是本地 Excel / CSV / TSV / Parquet / JSON、任意数据库（PostgreSQL / PolarDB / ClickHouse / DuckDB / Oracle）查询出的 DataFrame、第三方 API 响应还是内存计算结果，均可直接矩阵化；本 skill 不依赖任何外部 `<project>` 平台代码或项目级注册表（数据治理交由用户自行维护）。
> - **工作约定（共享给同事可直接照用）**：
>   - **Class-Based 脚本存放位置**：`data/matrix/<name>.py`（继承本 skill 零依赖 `BaseMatrix`，可用 `cli.py scaffold` 一键生成、`cli.py run` 直接运行）；
>   - **数据写入目标位置**：由用户通过 `--root` 指定任意路径；**若在阿里云 Lakebase 环境下，默认落盘 `/lakebase/<user>/private/matrix/`**；
>   - **读取方法**：通过 `MatrixAdapter(root).get_matrix(name, T=...)` 或 `cli.py get` 严格 PIT 读取（支持单根或优先级多根，如公共目录优先 → 个人目录）。
> - **9 文件 + 随包参考文档开箱即用**：确定性引擎收口于本 skill 同级 `scripts/`（9 个 `.py` 文件，100% 相对导入），完整契约与云上写盘纪律内置于 [[matrix/references/schema_and_manifest.md|schema_and_manifest]] 与 [[matrix/references/storage_and_cloud_discipline.md|storage_and_cloud_discipline]]。拷贝整个 `matrix/` 目录即可在任意机器运行（依赖常规包：`numpy` / `pandas` / `pyarrow`，读 `.xlsx` 时需 `openpyxl`）。

---

## 一、内置 9 文件引擎结构 (`scripts/`)

| 文件 | 职责 |
|---|---|
| `symbols.py` | 证券代码 Wind 归一化（`.SH/.SZ/.BJ`，含北交所 `920xxx.BJ`）与出口风格翻译（`wind` / `ricequant` / `secucode`）；非 A 股原样透传 |
| `pit.py` | 双轴 PIT 契约校验（`MultiIndex(ann_date, biz_date)`）、长表 `to_pit` / 宽表 `wide_to_pit`、事件区间状态快照与 backward as-of 重采样 |
| `store.py` | 年块（`YYYY.parquet`）+ 水位年逐日（`YYYY-MM-DD.parquet`）分区原子读写、增量 append、年块压缩与有界内存流式扫描 |
| `manifest.py` | 同位唯一机器事实源 `_manifest.json`、自动渲染 `README.md`、Parquet Footer `b"matrix_manifest"`、`save_pool` / `save_feature` / `rebuild_asset_catalog` / `load_universe_mask` |
| `query.py` | 源无关多根只读 `MatrixAdapter`（支持目录分区 / `data.parquet` / 单文件 `.parquet`，严格 PIT 切片 `ann_date <= T`） |
| `builder.py` | 任意文件/DataFrame 一键矩阵化（`ingest_file` / `matrixify` / `MatrixBuilder`）+ 零依赖 Class-Based 脚本引擎（`BaseMatrix` / `run_matrix_script` / `scaffold_matrix_script`） |
| `cli.py` | 自举独立 CLI（`ingest` / `run` / `scaffold` / `list` / `inspect` / `get` / `validate-name` / `catalog-scan` / `delete`） |
| `__init__.py` / `__main__.py` | 统一公开 API 导出与 `python -m` 入口 |

---

## 二、开箱即用指南

设 `<SKILL_DIR>` 为本 `SKILL.md` 所在目录，`<TARGET_ROOT>` 为目标数据目录（本地如 `./data_store/matrix`，阿里云如 `/lakebase/<user>/private/matrix`）。

### 2.1 Class-Based 脚本工作流（推荐，脚本沉淀到 `data/matrix/`）

```bash
# 1) 在 data/matrix/ 生成可复现的 Class-Based 构建脚本模板
python3 <SKILL_DIR>/scripts/cli.py scaffold --name vendor_cn_stock_close --output-dir data/matrix --sources vendor

# 2) 编辑 data/matrix/vendor_cn_stock_close.py 实现 build()，执行写入目标位置
python3 <SKILL_DIR>/scripts/cli.py run data/matrix/vendor_cn_stock_close.py --root <TARGET_ROOT>

# 3) 增量追加新交易日
python3 <SKILL_DIR>/scripts/cli.py run data/matrix/vendor_cn_stock_close.py --root <TARGET_ROOT> --mode append
```

### 2.2 常用 CLI 命令（含任意文件直转与读取）

| 场景 | 命令示例 |
|---|---|
| **任意本地文件一键矩阵化（Excel/CSV/Parquet/JSON）** | `python3 <SKILL_DIR>/scripts/cli.py ingest -i prices.xlsx -n cn_stock_close -r <TARGET_ROOT> --sources excel` |
| **长表文件（含公告日 + 报告期）** | `python3 <SKILL_DIR>/scripts/cli.py ingest -i fin.csv -n cn_stock_roe_ttm -r <TARGET_ROOT> --format long --symbol-col code --ann-date-col ann_date --biz-date-col report_date --value-col roe` |
| **列举 / 体检矩阵** | `python3 <SKILL_DIR>/scripts/cli.py list -r <TARGET_ROOT>` · `inspect -n cn_stock_close -r <TARGET_ROOT> --json` |
| **PIT 切片读取或导出** | `python3 <SKILL_DIR>/scripts/cli.py get -n cn_stock_close -r <TARGET_ROOT> --T 2025-12-31 --columns 000001.SZ,600519.SH --head 5` |
| **命名硬底线校验** | `python3 <SKILL_DIR>/scripts/cli.py validate-name my_000300 --layer matrix --json` |
| **只读扫盘生成目录索引** | `python3 <SKILL_DIR>/scripts/cli.py catalog-scan -r <TARGET_ROOT> --json` |
| **安全删除矩阵** | `python3 <SKILL_DIR>/scripts/cli.py delete -n cn_stock_close -r <TARGET_ROOT> --confirm` |

### 2.3 Python 写入与读取 API

```python
import sys
sys.path.insert(0, "<SKILL_DIR>")  # 同事脱离宿主仓库独立使用时加此行
from scripts import BaseMatrix, MatrixAdapter, ingest_file, matrixify

# 写入方式 A：直接把任意 DataFrame（DB 查询 / API / 内存表）写入目标目录
matrixify(
    db_df,
    name="vendor_cn_stock_close",
    root="<TARGET_ROOT>",          # 阿里云环境填 "/lakebase/<user>/private/matrix"
    symbol_col="secucode",
    ann_date_col="tradingday",
    value_col="closeprice",
    sources=["vendor_db"],
)

# 写入方式 B：在 data/matrix/vendor_cn_stock_close.py 写 Class-Based 脚本
class VendorCloseMatrix(BaseMatrix):
    name = "vendor_cn_stock_close"
    sources = ("vendor_db",)
    def build(self):
        return db_df  # 支持宽表或长表

# 读取：支持单根或优先级多根（例如阿里云 public 只读优先 -> private 个人目录）
adapter = MatrixAdapter(["/lakebase/public/matrix", "<TARGET_ROOT>"], code_style="wind")
df = adapter.get_matrix("vendor_cn_stock_close", T="2025-12-31", start="2024-01-01")
snap = adapter.state_at("vendor_cn_stock_close", T="2025-12-31")
```

> *配套标准数据技能：股票池见 [[pool/SKILL.md|pool]]，特征集见 [[feature/SKILL.md|feature]]；云上数据落地规范另见 [[aliyun-data-build/SKILL.md|aliyun-data-build]]。详细规范见随包参考文档：[[matrix/references/schema_and_manifest.md|schema_and_manifest]] · [[matrix/references/storage_and_cloud_discipline.md|storage_and_cloud_discipline]]。*

---

## 三、标准矩阵核心规范

1. **短小命名（3 条硬底线）+ `_manifest.json` 承载完整维度**：
   - 字符安全（非空、无空格与路径分隔符）；
   - 禁研究轮次号（`r1`、`r5` 等；可按需传 `forbidden_tokens`）；
   - 涉及常见指数一律用 Wind `{code}`（如 `000300` / `000905` / `000852`，禁 `hs300` / `zz500`）。
   - Matrix 时间窗口允许按具体研究场景缩短（后续可 `mode="append"` 扩展）。
2. **Wind 代码、数值红线与双轴 PIT 硬门**：
   - 物理存储与默认出口均为 Wind 风格（`000001.SZ` / `600519.SH` / `920402.BJ`），非 A 股原样透传；
   - 禁存前复权（`adj_mode="forward"`）、禁预填 0 掩盖缺失（`missing_policy="zero_fill"`）；
   - 行索引强制为 2 层 `MultiIndex(ann_date, biz_date)`（`datetime64`、无 NaT、无重复键、默认 `ann_date >= biz_date`）。
3. **分区原子存储与防覆盖保护**：
   - `<root>/<name>/` 内非水位年写年块 `YYYY.parquet`、水位年写逐日 `YYYY-MM-DD.parquet`，同目录自动写入 `_manifest.json` 与 `README.md`；
   - 全量写入默认 `allow_overwrite=False` 防止共享文件系统并发读缓存失效；纯时间追加用 `mode="append"`，口径变更升版本号写新路径。
4. **组合过滤最佳实践**：
   - 严禁为组合条件（如指数域 + 剔 ST/停牌/IPO 天数）预烘专用裁剪 matrix；应保持底表原子性，消费时与 `pool` 动态求交集。

---

## 四、禁止项

- 禁止在 `scripts/` 内引入任何宿主 `<project>` 框架依赖、硬编码数据源或项目历史清单。
- 禁止存前复权价格、禁止预填 0 掩盖缺失、禁止命名带轮次号或非标指数别名。
- 禁止绕过本引擎裸写无 `_manifest.json` 的 matrix 目录，或手动拼接分区 parquet 文件绕过 `MatrixAdapter` 读取。
