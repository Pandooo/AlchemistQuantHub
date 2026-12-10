<!-- AUTO-GENERATED from agent/harness/signposts.yaml; DO NOT EDIT MANUALLY -->
# 数据构建脚本总区路标 (`data/`)

## 1. 用途
平台数据构建脚本总目录，统一收纳 `data/pipeline/`（保留的本地 raw 拉取）、`data/matrix/`（Class-Based Matrix）、`data/pool/`（Class-Based Pool）与 `data/feature/`（Class-Based Feature）。云上已废弃 `private/raw/`。

## 2. 允许写入与命名规范
- 本地 API raw 拉取放 `data/pipeline/sources/<source>/`（落 `.data/raw/<source>/`，配套 `README.md` 与 `FIELD_INDEX.md`）
- 三类标准数据构建脚本按类型归口：`data/matrix/`、`data/pool/`、`data/feature/`

## 3. 禁止事项
- [硬] 禁止在 `data/pipeline/` 中编写 matrix / pool / feature 构建脚本
- [硬] 禁止在云上写入 `/lakebase/<user>/private/raw/`（云上直连 PolarDB 或 `/lakebase/public/data/`）
- [硬] 禁止在 factor / strategy 代码中直接消费 `.data/raw/`

## 4. 必用 Skill
- 数据源字典与查询：`auto-data` 下对应数据源 skill（`gild` / `gogoal` / `ricequant` / `ifind` / `fmp` 等）
- 三类独立标准数据引擎：`auto-data:matrix` / `auto-data:pool` / `auto-data:feature`
- 云上直连构建：`auto-aliyun:aliyun-data-build`

## 5. 校验命令
```bash
.venv/bin/python3 -m quant_core.state_index summary
```

## 6. 下一路口
按数据类型进入 `data/{matrix,pool,feature}/` 编写脚本并落盘至目标目录（云上为 `/lakebase/<user>/private/{matrix,pools,features}/`）。
