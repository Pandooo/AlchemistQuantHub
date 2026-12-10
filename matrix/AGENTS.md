<!-- AUTO-GENERATED from agent/harness/signposts.yaml; DO NOT EDIT MANUALLY -->
# Matrix 构建类区路标 (`matrix/`)

## 1. 用途
class-base 标准矩阵定义代码库（`matrix/<source>/<dataset>.py` 中声明 `BaseMatrix` 子类，类即事实源）。

## 2. 允许写入与命名规范
- 在 `matrix/<source>/` 定义或扩展 `BaseMatrix` 子类（含 `matrix_schema` 与双 index `MultiIndex(ann_date, biz_date)`）
- 遵循 `<src>_<region>_<asset>_<cat>_<dt>_<ind>` 命名规范；云上直连构建支持 `PolarDBSource` / `LakebaseFileSource`
- 同步生成同名 4 节 `.md` 与 `CATALOG.md`

## 3. 禁止事项
- [硬] 命名严禁带项目名或轮次号（如 `factorgcl`/`r5`）
- [硬] 禁止绕过 `MatrixBuilder` / `quant_core.matrix` 直接 `df.to_parquet` 写 matrix 目录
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
