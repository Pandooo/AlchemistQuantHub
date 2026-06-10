---
name: matrix
description: matrix 层唯一总入口 — 定义 base (raw_direct/raw_state/source_normalized/factor) / temp matrix 边界, 调度 quant_core.data.matrix 的 MatrixAdapter / MatrixBuilder (含 build_factor_frame) / MatrixUpdater / MatrixAuditor / delete_matrix / CLI。触发词：/auto-data:matrix、构建/查询/更新/删除/审计 matrix。插件：auto-data
argument-hint: [操作: routes | list | inspect | get | build | stale | delete | audit | catalog-rebuild]
allowed-tools: [Read, Glob, Grep, Bash, Edit, AskUserQuestion]
phase: forward
depends-on:
  - "quant_core.data.matrix (standard matrix tools)"
  - "quant_core.data.raw_layer (RawCatalog / ParquetPartitionLoader)"
  - ".data/matrix_registry/ (raw-to-matrix 回放契约, settings paths.matrix_registry 分片聚合)"
produces:
  - ".data/matrix/<name>.parquet + .md"
  - ".data/temp_matrix/temp_<src>_<region>_<asset>_<category>_<freq>_<indicator>.parquet + .md"
  - ".data/matrix/CATALOG.md / .data/temp_matrix/CATALOG.md"
---

# /auto-data:matrix — matrix 层总入口

本 skill 只描述 matrix 系统的定义、约束、内部路由和 CLI 调度。实际增删改查由 `quant_core.data.matrix` 提供的确定性工具完成:

```python
from quant_core.data.matrix import (
    MatrixAdapter,
    MatrixBuilder,
    MatrixBuildRegistry,
    MatrixBuildExecutor,
    MatrixUpdater,
    MatrixAuditor,
    delete_matrix,
)
```

短入口也可用:

```python
from quant_core.matrix import MatrixAdapter, MatrixBuilder
```

CLI 统一入口:

```bash
.venv/bin/python3 -m quant_core.data.matrix <command> ...
.venv/bin/python3 -m quant_core.matrix <command> ...
```

## 1. Matrix 定义

`.data/matrix/` 是 raw 与 factor/strategy/web 之间的稳定基础数据协议层, 允许四类:

| class | 语义 | 允许处理 | 准入条件 |
|---|---|---|---|
| `raw_direct` | raw 字段机械转宽表 | 字段选择、日期/代码规范化、stack→pivot | — |
| `raw_state` | raw 区间/事件状态的 PIT 安全表达 | 完整事件日快照、区间状态还原 | — |
| `source_normalized` | 源内规范化或供应商/源内可审计派生 | 必须写 `derivation` | `derivation` 非空 |
| `factor` | 因子预计算基础指标 (如 ROE_Q/ROA_TTM/ROIC_Q) | 由 factor owner 维护, 非 raw 直转; 上游是其他 matrix | `owner_code` + `derivation`/`transform_desc` 非空 |

`.data/temp_matrix/` 是 owner 可重建中间产物层, 命名:

```text
temp_<src>_<region>_<asset>_<category>_<freq>_<indicator>
```

`owner_code`、研究项目名、rebuild command 只写入 `.md` frontmatter/metadata, 不进入文件名。temp matrix 不进 raw→matrix data pipeline, 缺失或 stale 时由 `MatrixAdapter` 抛出带 `rebuild_hint` 的错误, 不自动拉 raw 或重跑 data pipeline。

## 2. 硬约束

- 任何消费 base/temp matrix 的代码必须使用 `MatrixAdapter`。
- 任何构建 base/temp matrix 的代码必须使用 `MatrixBuilder`。
- base matrix 禁止研究特征、策略公式、滚动统计、跨源融合、业务 universe 裁剪。
- temp matrix 必须有 owner 和 rebuild hint; 可删除、可重建, 不作为稳定公共数据资产。
- **factor matrix** 必须通过 `MatrixBuilder.build_factor_frame()` 构建; 必须指定 `owner_code` (维护者因子/管线代码) + `derivation`/`transform_desc` (可审计公式); 上游是其他 matrix (写入 `upstream_matrices`), 不直接引用 raw。
- factor score cache 不属于 matrix, 不进入 `MatrixAdapter` / `MatrixBuilder`; 它由 cache/factor 层单独治理。
- raw 不可被 factor/strategy/web 直接消费; raw 只能作为 MatrixBuilder 的输入 (factor matrix 的输入是其他 base matrix, 间接依赖 raw)。
- 删除 base matrix 默认要求 metadata 标 deprecated; 否则必须显式 `--allow-active`。

## 3. 内部路由

| 输入名 | 读入口 | 写入口 | 物理路径 | 更新入口 |
|---|---|---|---|---|
| 非 `temp_` (raw 类) | `MatrixAdapter.get_matrix()` | `MatrixBuilder.build_base_matrix()` | `.data/matrix/` | `MatrixBuilder.update()` / `MatrixUpdater` |
| 非 `temp_` (factor 类) | `MatrixAdapter.get_matrix()` | `MatrixBuilder.build_factor_frame()` | `.data/matrix/` | owner factor (一级即 research) 管线重建 |
| `temp_...` | `MatrixAdapter.get_matrix()` | `MatrixBuilder.build_temp_matrix()` | `.data/temp_matrix/` | owner factor/strategy (一级即 research) 管线 |

`MatrixBuilder.route(name)` 和 CLI `routes` 是路由事实源。

## 4. CLI 状态机

| 状态 | 先用命令 | 允许动作 |
|---|---|---|
| 不确定 matrix 名是否存在 | `list`, `inspect`, `routes` | 只读检索 |
| 消费 matrix | `get` | 只读加载和切片预览 |
| 消费侧缺失 base matrix | `build --from-registry <name>` | 按 raw-to-matrix registry 单名显式重建; 只支持 auto_ready / derived_auto_ready |
| 旧调用兼容 | `ensure` | deprecated alias, 内部委托 `MatrixBuildExecutor` |
| raw 已确认且 registry 契约明确 | `build` | 从 raw parquet 构建 base/temp matrix, 或按 registry 显式构建 |
| raw 更新后判断水位 | `stale` | 只判断是否 stale; 批量更新仍由 data-pipeline-update 规划 |
| matrix catalog 漂移 | `catalog-rebuild` | 重建 base/temp catalog |
| 退役或清理 temp | `delete` | 默认 dry-run; 真删必须 `--confirm` |
| 治理审计 | `audit` | 扫 base/temp 根目录和可选源码直读引用 |

常用命令:

```bash
.venv/bin/python3 -m quant_core.data.matrix routes ricequant_cn_eq_stock_quote_1d_close --json
.venv/bin/python3 -m quant_core.data.matrix list --source ricequant --json
.venv/bin/python3 -m quant_core.data.matrix list --temp --owner alpha --json
.venv/bin/python3 -m quant_core.data.matrix inspect ricequant_cn_eq_stock_quote_1d_close --json
.venv/bin/python3 -m quant_core.data.matrix get ricequant_cn_eq_stock_quote_1d_close --start 2024-01-01 --end 2024-01-31 --json
.venv/bin/python3 -m quant_core.data.matrix build --from-registry ricequant_cn_eq_stock_quote_1d_close --json
.venv/bin/python3 -m quant_core.data.matrix stale ricequant_cn_eq_stock_quote_1d_close --raw-path .data/raw/ricequant/cn_cs_quote_1d --json
.venv/bin/python3 -m quant_core.data.matrix delete temp_unit_cn_eq_signal_1d_alpha --json
.venv/bin/python3 -m quant_core.data.matrix delete temp_unit_cn_eq_signal_1d_alpha --confirm --json
.venv/bin/python3 -m quant_core.data.matrix audit --json
```

构建命令只接收已确认 raw parquet 和显式 JSON 契约:

```bash
.venv/bin/python3 -m quant_core.data.matrix build \
  --raw-parquet .data/raw/<source>/<dataset>/<part>.parquet \
  --name <matrix_name> \
  --form OTV \
  --fields-spec-json '{"date_col":"date","symbol_col":"secu_code","value_col":"close"}' \
  --md-meta-json '{"matrix_source":"...","transform_desc":"OTV pivot","raw_path":".data/raw/...","raw_fields":["date","secu_code","close"],"extract_snippet":"pivot","scope":"A 股","frequency":"1d"}'
```

registry 构建入口:

```bash
.venv/bin/python3 -m quant_core.data.matrix build --from-registry <matrix_name> --json
.venv/bin/python3 -m quant_core.data.matrix build --from-registry <matrix_name> --force --json
```

factor matrix 构建入口 (Python API, 无 CLI 快捷命令):

```python
from quant_core.data.matrix import MatrixBuilder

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

## 5. Agent 执行顺序

1. 先读 raw README / registry, 明确字段角色和 matrix form。
2. 用 `routes` 判断目标是 base matrix 还是 temp matrix。
3. **raw 类** base matrix 先做准入门控: `raw_direct/raw_state/source_normalized`。
4. **factor 类** base matrix 先确认: owner_code、derivation/transform_desc、upstream_matrices; 构建走 `build_factor_frame()`。
5. temp matrix 先确认 owner、rebuild hint、upstream matrix。
6. 消费侧遇到缺失 base matrix, 先用 CLI `build --from-registry <name>` 或 `MatrixBuildExecutor.build(name)` 按 registry 显式重建；`ensure` / `MatrixBuilder.ensure()` 仅作 deprecated 兼容。factor matrix 不走 registry, 由 owner 管线脚本重建。
7. 如果旧 matrix 名无法匹配 registry, 不硬塞旧名; 回到 raw 语义生成 canonical matrix 名, 然后修改消费侧 dependency。
8. 构建只调用 `MatrixBuilder` 或 CLI `build` / `ensure`。
9. 消费只调用 `MatrixAdapter` 或 CLI `get`。
10. 更新只让 data-pipeline-update 产出 plan, 执行 matrix 节点时调用 `MatrixBuildExecutor`。factor matrix 更新由 owner 脚本驱动, 不走 data-pipeline-update。
11. 删除先 dry-run, base matrix 未 deprecated 不删。
12. 结束后跑 `audit` / `catalog-rebuild` / 相关单测。

## 6. 注册层与研究员自建 matrix (2026-06-10)

**注册层 = matrix 的回放能力载体**: 唯一事实源是**统一状态库** `matrix_contract` 表 (常驻注册文件已退役); `.data/matrix_registry/<author>__*.yaml` 仅作研究员草稿/投稿分片 (读取层自动叠加, 上收后管理员 `registry-import matrix` 入库); 平台契约头内置 `quant_core/data/matrix/registry_schema.yaml`:

```
.data/matrix_registry/
├── _schema.yaml             平台契约头 (status_levels / matrix_classes / contract_required_fields / raw_alignment)
├── core.yaml                管理员维护的存量 contracts + default
└── <author>__<topic>.yaml   研究员自建 matrix 的上收分片 (仅 contracts 列表; id 跨分片重复直接报错)
```

**研究员自建 matrix 流程** (工作区):

1. `aqh data pull --registry` 同步注册层; `aqh data pull --raw <dataset>` 拉所需 raw 只读镜像
2. 写 contract 分片 `.data/matrix_registry/<我>__<topic>.yaml` (字段见 `_schema.yaml#contract_required_fields`)
3. `python -m quant_core.data.matrix build --from-registry <matrix_name>` 本地构建 → 本地消费 (factor Dependency)
4. 研究成熟后 `aqh data push-registry` 把 contract 分片上收数据池 — **matrix parquet 本身不上收**;
   管理员 `registry-import matrix <分片>` 入库后凭 contract 即可在池上回放重建 (raw 更新时 factor 依赖链不断)

**管理员侧回放**: raw 更新 → `affected-by-matrix` 反查受影响 factor → 对其依赖的研究员自建 matrix
直接 `build --from-registry` 回放 (contract 已在池中) → factor-standard 增量照常。

## 7. 禁止项

- 禁止绕过注册层手写 matrix 构建脚本 (contract 缺失 → 先补 `.data/matrix_registry/` 分片, 否则池侧无法回放)

- 禁止脚本直接 `pd.read_parquet(".data/matrix/...")` 作为消费路径。
- 禁止脚本直接 `df.to_parquet(".data/matrix/...")` 写基础 matrix。
- 禁止把 `temp_*` 写入 `.data/matrix/`。
- 禁止把 factor score cache 接到 MatrixAdapter/MatrixBuilder。
- 禁止在本 skill 中复制 raw_to_matrix 细节; 细节属于 `quant_core.data.matrix` 与 registry。
- 禁止 factor matrix 绕过 `build_factor_frame()` 直接调 `build_base_matrix()` — 后者不校验 factor 准入条件。
