<!-- AUTO-GENERATED from agent/harness/signposts.yaml; DO NOT EDIT MANUALLY -->
# Matrix 声明类区路标 (`data/matrix/`)

## 1. 用途
Class-Based Matrix 构建脚本目录（原根目录 `matrix/` 已迁入 `data/matrix/`）。<project> 仓内 `data/matrix/<source>/*.py` 由 `quant_core/matrix/` 承担项目级注册表与历史 raw/云库治理；独立可分发的 9 文件源无关矩阵化原子引擎位于 `agent/skills/data/matrix/scripts/`（零数据源预设、不依赖 `quant_core`）。

## 2. 允许写入与命名规范
- 通用源无关矩阵化原语（`symbols`/`pit`/`store`/`manifest`/`query`/`builder`/`cli`）维护在 `agent/skills/data/matrix/scripts/`（9 文件，全相对导入，零项目历史）
- <project> 项目 `BaseMatrix` 声明类写在 `data/matrix/<source>/`（`from quant_core.matrix import BaseMatrix`）；同事独立使用 skill 时可经 `cli.py scaffold` 生成零依赖 `BaseMatrix` 脚本落 `data/matrix/<name>.py`
- 落盘同步生成目录内 `_manifest.json`（唯一机器事实源）与 `README.md`/`.md`；时间窗口允许按项目需求缩短

## 3. 禁止事项
- [硬] 禁止在 `agent/skills/data/matrix/scripts/` 写入 <project> 项目历史矩阵、`.data/raw` 绑定、`quant_core` 导入或硬编码数据源
- [硬] 命名严禁带项目名或轮次号（如 `factorgcl`/`r5`）或模糊指数别名（`hs300`/`zz500`）
- [硬] 禁止为组合过滤条件预生成专用裁剪 matrix（应从 `pools` + 原子 `matrix` 经 `load_universe_mask` 代码层动态取交集）；禁存前复权与预填 0 掩盖缺失
- [硬] 改动或 `--force` 重建既有 matrix 前必须先算四笔账并优先行/列增量追加

## 4. 必用 Skill
- 源无关原子引擎 Skill：`auto-data:matrix`（内置 9 文件 `scripts/`，互链 `auto-data:pool` / `auto-data:feature`）
- 云上落地执行：`auto-aliyun:aliyun-data-build`（落 `/lakebase/<user>/private/matrix/`）
- 质量校验：`auto-data:align` + `auto-data:dq`

## 5. 校验命令
```bash
.venv/bin/python3 -m quant_core.matrix audit
.venv/bin/pytest tests/matrix/ tests/test_asset_manifest_and_wind_style.py tests/test_p3_cloud_data_layer.py
```

## 6. 下一路口
云上标准数据构建完成后刷新 `inventory_cloud.py refresh`，供 `factor/` / `strategy/` 消费。
