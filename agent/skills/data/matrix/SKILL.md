---
name: matrix
description: matrix 层唯一总入口 — class-base 注册 (matrix/<source>/*.py BaseMatrix 子类) + 定义 base (raw_direct/raw_state/source_normalized/factor) 边界, 调度 quant_core.matrix (MatrixRunner / MatrixClassRegistry / MatrixAdapter / MatrixBuilder / MatrixUpdater / MatrixAuditor / delete_matrix) / CLI。触发词：/auto-data:matrix、构建/查询/更新/删除/审计 matrix、写 matrix 脚本。插件：auto-data
argument-hint: [操作: routes | list | inspect | get | build | stale | delete | audit | catalog-rebuild]
allowed-tools: [Read, Glob, Grep, Bash, Edit, AskUserQuestion]
phase: forward
depends-on:
  - "quant_core.matrix (standard matrix tools)"
  - "quant_core.data.raw_layer (RawCatalog / ParquetPartitionLoader)"
  - ".data/matrix_registry/ (raw-to-matrix 回放契约, settings paths.matrix_registry 分片聚合)"
produces:
  - ".data/matrix/<name>.parquet + .md"
  - ".data/matrix/CATALOG.md"
---

# /auto-data:matrix — matrix 层构建规则总入口

> **权责边界（双向 wiki-link）**：
> - **本 skill（`auto-data`）**负责：matrix 的**精简命名规约（3 条硬底线 + `_manifest.json` 承载完整维度）、范围定位与组合消费最佳实践、class-base `BaseMatrix` 注册、双 index PIT 契约、4 节 `.md` 元数据规范与 `quant_core.matrix` 工具调度**。
> - **云上落盘位置与执行（`/lakebase/panyue/private/matrix/`、PolarDB / `public/data` 直连构建、PolarFS 写盘铁律）** → 见 [[agent/skills/aliyun/aliyun-data-build/SKILL.md|aliyun-data-build]]。
> - 配套标准化规则：[[agent/skills/data/pool/SKILL.md|pool]] · [[agent/skills/data/feature/SKILL.md|feature]] · [[agent/skills/data/align/SKILL.md|align]] · [[agent/skills/data/dq/SKILL.md|dq]]。

本 skill 只描述 matrix 系统的定义、约束、内部路由和 CLI 调度。实际增删改查由 `quant_core.matrix` 提供的确定性工具完成:

```python
from quant_core.matrix import (
    MatrixAdapter,
    MatrixBuilder,
    MatrixBuildRegistry,
    MatrixBuildExecutor,
    MatrixUpdater,
    MatrixAuditor,
    delete_matrix,
)
```

旧路径仍兼容 (shim re-export, 2026-07-02 起实现统一在 `quant_core.matrix`, 新代码请用新路径):

```python
from quant_core.data.matrix import MatrixAdapter, MatrixBuilder  # deprecated shim
```

CLI 统一入口 (旧命令 `python3 -m quant_core.data.matrix` 仍兼容):

```bash
.venv/bin/python3 -m quant_core.matrix <command> ...
```

## 0. class-base 构建 (matrix/ 子项目) — 首选路径

matrix 构建代码收敛到 git 层 `matrix/` 子项目 (按数据源组织, 与 factor/strategy 平级)。
每个 matrix 由一个 `class XXX(BaseMatrix)` 声明式注册, 写、用分离、可审计、git 去重。
**完整 harness 规范见 [`matrix/README.md`](../../../../matrix/README.md)** —— 动 matrix.py 前必读。

三块操作指引:

**(1) 写 matrix.py 脚本** (`matrix/<source>/<dataset>.py`, 一 dataset 一文件多类):
- `raw_direct`: 不覆盖 `build()`, 声明 `form` + `fields_spec` + `raw_dataset`/`raw_cache_dir` + `dependencies(raw)`。
- `raw_state` / `source_normalized` / `factor`: 覆盖 `build(self, ctx)` 返回预成形 frame
  (`ctx.load_raw(dep)` 装全量 raw / `ctx.load_matrix(name)` 读上游)。
  `source_normalized` 必填 `derivation`; `factor` 必填 `owner_code` + `rebuild_hint`, 依赖用 `ref_type="matrix"`。
- **禁止**在 `build()` 内 `df.to_parquet` —— return frame 交 `MatrixRunner` 落盘。
- **全量矢量计算**: build 一次拿全量 raw, pandas/numpy 面板操作一次成形; 禁止逐日/逐行循环
  (`iterrows`/`.apply(axis=1)`/`.map(lambda)`); 代码归一用 `normalize_symbol_series`。
  千万级事件/文本表允许用 `ctx.iter_raw_batches()` 按 parquet row-group 读取并返回
  `MatrixFrameStream`；每个 batch 仍须矢量处理，runner 负责全量原子落盘。该路径
  当前只支持全量 build，不支持增量 update。
  `matrix_name` 必须是字符串字面量 (AST 分派依赖)。
- 运行: `MatrixRunner().run(Cls)` 或 `.venv/bin/python3 -m quant_core.matrix build <matrix_name>`。

```python
from quant_core.matrix import BaseMatrix, MatrixDependency

class DividendEventMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_dividend_event"
    matrix_class = "raw_state"; source = "ricequant"; author = "<user>"
    matrix_source = "ricequant.cn_cs_dividend - 分红事件流"; transform_desc = "..."
    time_range_col = "ex_dividend_date"
    dependencies = (MatrixDependency(ref=".data/raw/ricequant/cn_cs_dividend",
                                     ref_type="raw", fields=("secu_code", "ex_dividend_date", ...)),)
    def build(self, ctx):
        raw = ctx.load_raw(self.dependencies[0]); ...; return df
```

**(2) *.md & *.parquet 探测** (消费/新建前先探):
- `-m quant_core.matrix classes [--source S]` 列已注册 class; `list` 列 .data/matrix 产物名。
- `inspect <name>` / `get <name> --T <date>` 查产物; **读 `.data/matrix/<name>.md` 4 节** 判断字段语义 / PIT / 局限 / 替代源。
- 判断某 matrix 是已存在 (查 list) 还是需新建 (查 classes + `MatrixClassRegistry`)。

**(3) quant_core.matrix 工具**:
- `MatrixRunner` (class 构建) / `MatrixClassRegistry` (类发现, 全局 matrix_name 唯一去重) / `md_meta_from_matrix_class`。
- `MatrixAdapter` (读) / `MatrixBuilder` (底层写) / `MatrixBuildExecutor` (registry 回放, `build` 已 class-first 分派) / `MatrixUpdater` / `MatrixAuditor` / `delete_matrix`。

> **class-first 分派**: `-m quant_core.matrix build <name>` 与 `MatrixBuildExecutor.build` 先查
> `MatrixClassRegistry` 命中走 class, 未命中回退 registry 契约 (共存迁移; 存量 matrix 触碰即迁)。
> 下面 §1-§8 是命名/范围规约与 registry 契约路径 (存量) 的定义与 CLI, 新 matrix 优先走本节 class-base。

## 1. Matrix 定义

`.data/matrix/`（云上为 `/lakebase/panyue/private/matrix/`）是原始数据与 factor/strategy 之间的稳定基础数据协议层，允许四类：

| class | 语义 | 允许处理 | 准入条件 |
|---|---|---|---|
| `raw_direct` | raw 字段机械转宽表 | 字段选择、日期/代码规范化、stack→pivot | — |
| `raw_state` | raw 区间/事件状态的 PIT 安全表达 | 完整事件日快照、区间状态还原 | — |
| `source_normalized` | 源内规范化或供应商/源内可审计派生 | 必须写 `derivation` | `derivation` 非空 |
| `factor` | 因子预计算基础指标 (如 ROE_Q/ROA_TTM/ROIC_Q) | 由 factor owner 维护, 非 raw 直转; 上游是其他 matrix | `owner_code` + `derivation`/`transform_desc` 非空 |

## 2. 命名规约、适用范围与组合消费最佳实践

### 2.1 精简命名原则（3 条硬底线 + `_manifest.json` 承载完整维度）

`matrix` 表数量最多，命名保留适度命名空间以防撞名，但**不再强制把所有维度拼进超长文件名**（建议 ≤ 64 字符）；完整维度（多源 `sources[]`、`region`、`asset_class`、`variant`、`constraints[]`）由目录内同位 `_manifest.json` 结构化承载：

- **3 条硬底线（代码自动校验）**：
  1. 严禁包含研究项目名或轮次号（如 `factorgcl` / `r5` / `r6`）；
  2. 涉及指数范围一律采用 **Wind `{code}`** 结构（如 `000300` / `000905` / `000852` / `881001.WI`），严禁 `hs300` / `zz500` 等非标别名；
  3. 字符集安全（无空格/路径分隔符）。
- **推荐精简命名示例**（按需去掉冗余 `eq_`/`fi_` 前缀，变种直接贴指标尾）：
  - `gild_cn_stock_close`、`gild_cn_stock_roe_ttm`、`gild_cn_stock_is_st`、`gild_cn_index_000300`、`barra_cn_style_size`、`mindata_cn_stock_30m_close`
- **完整七段参考模板（可选，跨市场区分或兼容存量时使用）**：`{供应商}_{地区}_{一二级资产分类}_{数据指标名}[_{变种}][_{约束}][_{其他注释}]`（地区枚举 `cn`/`hk`/`us`/`eu`/`gb`/`ea`，分类枚举 `eq_stock`/`eq_index`/`fund`/`fi_cb`/`fi_bond`/`edb`）。存量 matrix 保持原名兼容。

### 2.2 适用范围定位（相较 Feature 更宽松）

- Matrix 的整体命名与结构与 `feature` 保持一致，但在覆盖范围要求上**更加放松**：
  - **时间窗口允许缩短**：`matrix` 的短窗口可直接服务于具体研究场景，**不强制要求覆盖引用源全历史做最大化适用，只要满足当前项目需求即可**（当然若取数成本低，优先覆盖更长区间或后续按行 append 扩展）。
  - 资产维度仍保持原子语义完整，不把特定项目的组合过滤逻辑硬编码进 matrix。

### 2.3 组合过滤最佳实践与标准过滤原子基元

当策略或模型回测需要组合多个域与状态过滤条件时，**严禁生成一张专门预过滤好的专用 matrix**；应保持各底层数据表的原子性，在消费代码中经 `quant_core.matrix.load_universe_mask()` 动态取交集：

- **典型示例**：模型回测需要在沪深 300 域内同时满足「剔除 ST、剔除停牌、上市天数 > 500 天」：
  1. 在 `pools/` 读取基础指数股票池：`gild_cn_eq_index_universe_000300`；
  2. 在 `matrix/` 分别读取原子状态/基础信息矩阵（例如 ST 标记、停牌标记、上市天数等各自独立的原子 matrix，命名遵循 §2.1）；
  3. **在因子/回测代码中将指数池掩码与各原子矩阵条件动态取交集**生成最终可交易域，而不是预生成一张如 `..._000300_exst_exsusp_ipo500` 的专用行情/过滤 matrix。
- **推荐优先维护的标准过滤原子基元与布尔方向约定**（见 `quant_core.matrix.STANDARD_FILTER_ATOMS`）：
  - 异常/不可交易状态一律采用 **`is_* = True` 表示命中风险/需剔除**（如 `is_st`、`is_suspended`、`is_limit_up`、`is_limit_down`），配合 `exclude_true` 过滤，严禁混用 `not_st` 造成反选失误；
  - 数值型门槛基元（如 `ipo_days` 上市天数、20 日成交额、流通市值）保持原始数值与明确量纲，配合 `gt` / `ge` 在消费代码层灵活设阈值。

### 2.4 跨层统一契约：Wind 代码、数值语义与 `_manifest.json` 同位事实源

- **Wind 证券代码全局统一**：物理存储与 `MatrixAdapter` 全局默认出口统一为 **Wind 风格**（`000001.SZ` / `600519.SH` / `430047.BJ`，含北交所 `920xxx.BJ`，配置见 `config/settings.yaml#data.code_style: wind`），保障 `matrix` × `pools` × `features` 交集零格式转换；`rqalpha_bridge` 在引擎边界内部按需翻译为 `ricequant` obid。
- **数值语义红线**：
  - **禁存前复权（`adj_mode="forward"`）**：价格类 matrix 统一存「名义价 + 独立复权因子」或稳定后复权，避免因后续分红导致历史值漂移；
  - **禁预填 0 掩盖缺失（`missing_policy="zero_fill"`）**：缺失统一保持 `NaN`；分钟/高频 matrix 须声明 `tz` 与 `bar_anchor`。
- **同位 `_manifest.json` 唯一机器事实源与版本纪律**：
  - `MatrixBuilder` 在生成 4 节 `<name>.md` 的同时，自动在 `<matrix_dir>/_manifest.json` 原子写入统一格式机器事实源（含 `identity`/`contract`/`state`/`lineage`，不将状态主事实源放 PolarDB）；
  - 纯时间追加（历史值不变）允许按日分区 append-only 并推进水位；任何公式/口径修正须升版本号写新路径（防 PolarFS `stale dentry`），旧版标 `status="deprecated"` 留冷静期再清理；
  - 轻量 `CATALOG.json` / `CATALOG.md` 均由扫盘 `_manifest.json` 派生投影（`rebuild_asset_catalog()`），零双写负担。

## 3. 硬约束

- 任何消费 base matrix 的代码必须使用 `MatrixAdapter`。
- 任何构建 base matrix 的代码必须使用 `MatrixBuilder`。
- base matrix 禁止研究特征、策略公式、滚动统计、跨源融合、业务 universe 裁剪。
- **factor matrix** 必须通过 `MatrixBuilder.build_factor_frame()` 构建; 必须指定 `owner_code` (维护者因子/管线代码) + `derivation`/`transform_desc` (可审计公式); 上游是其他 matrix (写入 `upstream_matrices`), 不直接引用 raw。
- factor score cache 不属于 matrix, 不进入 `MatrixAdapter` / `MatrixBuilder`; 它由 cache/factor 层单独治理。
- raw 不可被 factor/strategy/web 直接消费; raw 只能作为 MatrixBuilder 的输入 (factor matrix 的输入是其他 base matrix, 间接依赖 raw)。
- 删除 base matrix 默认要求 metadata 标 deprecated; 否则必须显式 `--allow-active`。
- **★ 物理形态是目录, 不是单文件** (2026-07-07 目录式单日存储改造起, 全池 741/741 皆为目录形态): `.data/matrix/<name>/` 内是按年/日分块的 parquet, 同级另有 `<name>.md` 边车。**任何按 `<name>.parquet` 判存在性、拷贝或 rsync include 的代码都会静默失效** —— 判存在须同时接受 `(layer_dir / name).is_dir()`, 传输须显式 include `<name>/` 与 `<name>/**`。
  2026-09-03 实测同一家族三处 bug, 症状都是"看起来成功、实际什么都没做": ① `quant_core/factor/dep_scan.py` 的 AST 字符串常量分支要求 `<name>.parquet` 存在, 对每个 matrix 都判 False → **整条分支是死代码**, 只以模块级字符串常量出现的 matrix 完全进不了依赖集; ② 同文件 `resolve_data_deps` 同因无法解析目录形态, 使 `pack.py analyze` 报 "Matrix 数据依赖: 0 MB"; ③ featurize `sync.py data-align` 的存在性判定与 rsync include 均只给扁平名, 结果**只把 .md 边车传到远端却打印"对齐完成"**。

## 4. 内部路由

| 输入名 | 读入口 | 写入口 | 物理路径 | 更新入口 |
|---|---|---|---|---|
| raw 类 (raw_direct/raw_state/source_normalized) | `MatrixAdapter.get_matrix()` | `MatrixBuilder.build_base_matrix()` | `.data/matrix/` | `MatrixBuilder.update()` / `MatrixUpdater` |
| factor 类 | `MatrixAdapter.get_matrix()` | `MatrixBuilder.build_factor_frame()` | `.data/matrix/` | owner factor (一级即 research) 管线重建 |

`MatrixBuilder.route(name)` 和 CLI `routes` 是路由事实源。

## 5. CLI 状态机

| 状态 | 先用命令 | 允许动作 |
|---|---|---|
| 不确定 matrix 名是否存在 | `list`, `inspect`, `routes` | 只读检索 |
| 消费 matrix | `get` | 只读加载和切片预览 |
| 消费侧缺失 base matrix | `build --from-registry <name>` | 按 raw-to-matrix registry 单名显式重建; 只支持 auto_ready / derived_auto_ready |
| 旧调用兼容 | `ensure` | deprecated alias, 内部委托 `MatrixBuildExecutor` |
| raw 已确认且 registry 契约明确 | `build` | 从 raw parquet 构建 base matrix, 或按 registry 显式构建 |
| raw 更新后判断水位 | `stale` | 只判断是否 stale; 批量更新仍由血缘更新流程 (data-pipeline-update, `/auto-data` 内联) 规划 |
| matrix catalog 漂移 | `catalog-rebuild` | 重建 catalog |
| 退役或清理 matrix | `delete` | 默认 dry-run; 真删必须 `--confirm` |
| 治理审计 | `audit` | 扫根目录和可选源码直读引用 |

常用命令:

```bash
.venv/bin/python3 -m quant_core.matrix routes ricequant_cn_eq_stock_quote_1d_close --json
.venv/bin/python3 -m quant_core.matrix list --source ricequant --json
.venv/bin/python3 -m quant_core.matrix inspect ricequant_cn_eq_stock_quote_1d_close --json
.venv/bin/python3 -m quant_core.matrix get ricequant_cn_eq_stock_quote_1d_close --start 2024-01-01 --end 2024-01-31 --json
.venv/bin/python3 -m quant_core.matrix build --from-registry ricequant_cn_eq_stock_quote_1d_close --json
.venv/bin/python3 -m quant_core.matrix stale ricequant_cn_eq_stock_quote_1d_close --raw-path .data/raw/ricequant/cn_cs_quote_1d --json
.venv/bin/python3 -m quant_core.matrix audit --json
```

构建命令只接收已确认 raw parquet 和显式 JSON 契约:

```bash
.venv/bin/python3 -m quant_core.matrix build \
  --raw-parquet .data/raw/<source>/<dataset>/<part>.parquet \
  --name <matrix_name> \
  --form OTV \
  --fields-spec-json '{"date_col":"date","symbol_col":"secu_code","value_col":"close"}' \
  --md-meta-json '{"matrix_source":"...","transform_desc":"OTV pivot","raw_path":".data/raw/...","raw_fields":["date","secu_code","close"],"extract_snippet":"pivot","scope":"A 股","frequency":"1d"}'
```

registry 构建入口:

```bash
# 增量更新 (默认): 从水位前 3 交易日起只写新/重写近 3 交易日日文件, 历史零变动
.venv/bin/python3 -m quant_core.matrix build <matrix_name> --json
.venv/bin/python3 -m quant_core.matrix update <matrix_name> --json

# 全量重建 (仅 schema 损坏 / 迁移 / 显式重置时): 重写全部年块+日文件
.venv/bin/python3 -m quant_core.matrix build <matrix_name> --force --json
```

> **3 交易日 overload 窗口** (`store.OVERLOAD_WINDOW_DAYS=3`): 增量更新默认从水位前 3 个交易日起写,
> 最近 3 个交易日的日文件可覆写 (纠错数据商延迟修正), 更早的日文件物理不可变 (PIT 安全)。
> `--force` 绕过过载窗口强制全量重建, 仅用于 schema 损坏或数据重置场景。

factor matrix 构建入口 (Python API, 无 CLI 快捷命令):

```python
from quant_core.matrix import MatrixBuilder

builder = MatrixBuilder()
builder.build_factor_frame(
    matrix_df=df,                # MultiIndex(ann_date, biz_date) 宽表
    matrix_name="ricequant_cn_eq_stock_profit_1d_roe_q",
    md_meta={
        "matrix_source": "RiceQuant 财务数据",
        "transform_desc": "quarter(NP_parent - NONREC) / equity_parent",
        "scope": "A 股全市场",
        "frequency": "1d (报告期驱动)",
    },
    owner_code="legacy_single_factors_daily",
    rebuild_hint=".venv/bin/python3 build_temp_matrices.py --factors ROE_Q",
    upstream_matrices=["ricequant_cn_eq_stock_fininfo_is_q_...", "..."],
)
```

`build_factor_frame()` 自动设置 `matrix_class="factor"`, 校验 `owner_code` 非空, 将 `upstream_matrices` 填入 `.md` §2 的上游 wiki-links。

## 6. Agent 执行顺序

1. 先读 raw README / registry, 明确字段角色和 matrix form。
2. 用 `routes` 判断目标 matrix 类型。
3. **raw 类** base matrix 先做准入门控: `raw_direct/raw_state/source_normalized`。
4. **factor 类** base matrix 先确认: owner_code、derivation/transform_desc、upstream_matrices; 构建走 `build_factor_frame()`。
5. 消费侧遇到缺失 base matrix, 先用 CLI `build --from-registry <name>` 或 `MatrixBuildExecutor.build(name)` 按 registry 显式重建；`ensure` / `MatrixBuilder.ensure()` 仅作 deprecated 兼容。factor matrix 不走 registry, 由 owner 管线脚本重建。
6. 如果旧 matrix 名无法匹配 registry, 不硬塞旧名; 回到 raw 语义生成 canonical matrix 名, 然后修改消费侧 dependency。
7. 构建只调用 `MatrixBuilder` 或 CLI `build` / `ensure`；大型事件流也必须由
   `MatrixFrameStream` 交给 runner，禁止在 class 内自行写 parquet。
8. 消费只调用 `MatrixAdapter` 或 CLI `get`。
9. 更新只让血缘更新流程 (data-pipeline-update, `/auto-data` 内联) 产出 plan, 执行 matrix 节点时调用 `MatrixBuildExecutor`。factor matrix 更新由 owner 脚本驱动, 不走血缘更新流程。
10. 删除先 dry-run, base matrix 未 deprecated 不删。
11. 结束后跑 `audit` / `catalog-rebuild` / 相关单测。

## 7. 注册层与研究员自建 matrix (2026-06-10)

**注册层 = matrix 的回放能力载体**: 唯一事实源是**统一状态库** `matrix_contract` 表, 草稿统一走 `stage` 标记 (draft=本地草稿/published=正式, 文件草稿机制已退役); 平台契约头内置 `quant_core/matrix/registry_schema.yaml`:

```
matrix_contract 表 (统一状态库)
├── stage=published          正式契约 (池侧入库; registry-export 分发快照)
└── stage=draft              研究员本地草稿 (即写即用; push-registry 库导出上收, 管理员 import 转正)
契约头: quant_core/matrix/registry_schema.yaml (内置代码资产)
```

**研究员自建 matrix 流程** (工作区):

1. `aqh data pull --registry` 同步注册层; `aqh data pull --raw <dataset>` 拉所需 raw 只读镜像
2. 起草 contract yaml (字段见 `registry_schema.yaml#contract_required_fields`) → `python -m quant_core.state_index registry-import matrix <yaml> --stage draft` 入本地库
3. `python -m quant_core.matrix build --from-registry <matrix_name>` 本地构建 → 本地消费 (factor Dependency)
4. 研究成熟后 `aqh data push-registry` (本地库 draft → 池 inbox) — **matrix parquet 本身不上收**;
   管理员 `registry-import matrix <inbox文件>` 转正后凭 contract 即可在池上回放重建 (raw 更新时 factor 依赖链不断)

**回放与增量维护**: 上游数据更新后，经 `build --from-registry`（本地）或 `/auto-aliyun:aliyun-data-build`（云上）回放构建；已发布因子的水位与增量更新由用户显式路由 `/auto-aliyun:aliyun-submit`。

## 8. 禁止项

- 禁止为特定项目的组合过滤条件（如某指数域 + 剔 ST/停牌/IPO 天数）预生成专用裁剪 matrix（应从 `pools` 取基础域 + 从 `matrix` 取原子状态矩阵在消费代码中求交集，见 §2.3）。
- 禁止绕过注册层手写 matrix 构建脚本 (contract 缺失 → 先补 `.data/matrix_registry/` 分片, 否则池侧无法回放)

- 禁止以 `<name>.parquet` 是否存在作为 matrix 存在性判据 (见 §3 目录形态; 已致三处静默失效)。
- 禁止脚本直接 `pd.read_parquet(".data/matrix/...")` 作为消费路径。
- 禁止脚本直接 `df.to_parquet(".data/matrix/...")` 写基础 matrix。
- 禁止把 factor score cache 接到 MatrixAdapter/MatrixBuilder。
- 禁止在本 skill 中复制 raw_to_matrix 细节; 细节属于 `quant_core.matrix` 与 registry。
- 禁止 factor matrix 绕过 `build_factor_frame()` 直接调 `build_base_matrix()` — 后者不校验 factor 准入条件。
