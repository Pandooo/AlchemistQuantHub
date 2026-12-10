<!-- AUTO-GENERATED from agent/harness/signposts.yaml; DO NOT EDIT MANUALLY -->
# 本地数据管线区路标 (`data/`)

## 1. 用途
保留用于本地 `.data/raw/` 接入与运维（主要承接 `ricequant` / `ifind` / `fmp` / `crsp` 等 API 或本地数据源）。云上已废弃 `private/raw/`。

## 2. 允许写入与命名规范
- 在 `data/pipeline/sources/<source>/` 维护 API 源拉取、断点续拉与 raw 元数据维护脚本
- 本地 `.data/raw/<source>/` 须配套 `README.md` 与 `FIELD_INDEX.md`

## 3. 禁止事项
- [硬] 禁止在 `data/pipeline/` 中编写 matrix 构建脚本（matrix 构建唯一落点是 `matrix/<source>/`）
- [硬] 禁止在云上写入 `/lakebase/panyue/private/raw/`（云上直连 PolarDB 或 `/lakebase/public/data/`）
- [硬] 禁止在 factor / strategy 代码中直接消费 `.data/raw/`

## 4. 必用 Skill
- 数据源字典与查询：`auto-data` 下对应数据源 skill（`gild` / `gogoal` / `ricequant` / `ifind` / `fmp` 等）
- 云上直连构建：`auto-aliyun:aliyun-data-build`

## 5. 校验命令
```bash
.venv/bin/python3 -m quant_core.state_index summary
```

## 6. 下一路口
API 数据落本地 raw 后走 `matrix/` 转为标准 matrix；云上数据直接走 `aliyun-data-build`。
