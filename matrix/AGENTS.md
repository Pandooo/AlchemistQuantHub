<!-- AUTO-GENERATED from agent/harness/signposts.yaml; DO NOT EDIT MANUALLY -->
# Matrix 构建类区路标 (`matrix/`)

## 1. 用途
class-base 标准矩阵定义代码库（`matrix/<source>/<dataset>.py` 中声明 `BaseMatrix` 子类，类即事实源）。

## 2. 允许写入与命名规范
- 在 `matrix/<source>/` 定义或扩展 `BaseMatrix` 子类（含 `matrix_schema` 与双 index `MultiIndex(ann_date, biz_date)`）
- 短小清晰命名（3 条硬底线：禁项目/轮次号、指数用 Wind `{code}`、字符安全），完整维度写入目录内 `_manifest.json`；证券代码统一 Wind 风格（`.SH/.SZ/.BJ`）与双 index `MultiIndex(ann_date, biz_date)`
- 落盘同步生成目录内 `_manifest.json`（唯一机器事实源）与 4 节 `.md`；时间窗口允许按项目需求缩短

## 3. 禁止事项
- [硬] 命名严禁带项目名或轮次号（如 `factorgcl`/`r5`）
- [硬] 禁止为组合过滤条件预生成专用裁剪 matrix（应从 `pools` + 原子 `matrix` 经 `load_universe_mask` 代码层动态取交集）；禁存前复权与预填 0 掩盖缺失
- [硬] 改动或 `--force` 重建既有 matrix 前必须先算四笔账并优先行/列增量追加

## 4. 必用 Skill
- 构建规则：`auto-data:matrix`（互链 `auto-data:pool` / `auto-data:feature`）
- 云上落地执行：`auto-aliyun:aliyun-data-build`（落 `/lakebase/panyue/private/matrix/`）
- 质量校验：`auto-data:align` + `auto-data:dq`

## 5. 校验命令
```bash
.venv/bin/python3 -m quant_core.matrix audit
.venv/bin/pytest tests/test_p3_cloud_data_layer.py
```

## 6. 下一路口
云上标准数据构建完成后刷新 `inventory_cloud.py refresh`，供 `factor/` / `strategy/` 消费。
