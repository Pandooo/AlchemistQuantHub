# matrix_new staging

> 导航: [[MOC|← 数据总览]] · [[matrix/CATALOG|现有 Matrix]] · [[temp_matrix/README|Temp Matrix]] · [[matrix_new/CLASSIFICATION|分类报告]]

`matrix_new` 是基础 matrix 治理 staging 区。它不作为消费入口, 不被 `MatrixAdapter` 默认读取, 不参与每日 raw→matrix update。

## 本轮规则

- `.data/matrix/` 暂不替换、不删除。
- base matrix 治理结果先写入 `.data/matrix_new/` 的审计文档和 manifest。
- `temp_matrix` 按正常方式构建到 `.data/temp_matrix/`, 不放在 `matrix_new`。
- 只有 `matrix_new` 审计通过、消费者依赖迁移完成、替换计划被确认后, 才能执行 `.data/matrix` 替换。

## 当前 staging 摘要

- 生成时间: `2026-06-04T08:14:32+00:00`
- 当前 matrix 总数: 365
- class_counts: `{"raw_direct": 202, "raw_state": 57, "source_normalized": 10, "temp_matrix": 96}`
- layer_counts: `{"matrix_new": 269, "temp_matrix": 96}`
- issue_counts: `{}`

## 替换前硬门槛

1. `CLASSIFICATION.md` 中 P0 temp 候选全部有 owner、目标 temp/cache、消费者迁移计划。
2. `source_normalized` 全部补齐 derivation 元数据。
3. `matrix_new` 中 base 候选不包含 `temp_matrix` 命名或研究/策略特征。
4. `plan_matrix_updates.py` 对新 base 集合 dry-run 无新增 metadata issue。
5. 用户确认替换窗口后, 才能执行备份与目录替换。
