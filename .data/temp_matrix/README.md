# Temp Matrix

> 导航: [[MOC|← 数据总览]] · [[matrix_new/README|Matrix New staging]] · [[matrix/CATALOG|现有 Matrix]]

`temp_matrix` 存放 factor / strategy / research owner 管线可重建的中间产物。它不属于基础 raw→matrix 协议层, 不参与每日 raw 水位扫描, 缺失或 stale 时由 owner 管线重建。

## 准入规则

- 命名: `temp_<owner_code>_<indicator>_<freq>`。
- 物理落点: `.data/temp_matrix/`。
- metadata 必须写明 `owner_code`, `rebuild_hint`, `upstream_matrices`。
- `MatrixAdapter` 只有在名称以 `temp_` 开头时才查本目录。

## 与 matrix_new 的关系

[[matrix_new/README|matrix_new]] 只承载基础 matrix 治理 staging 结果。被分类为 `temp_matrix` 的旧基础 matrix 不进入 `matrix_new` base 集合; 只在分类报告里记录迁移目标, 实际构建仍由本目录和 owner 管线承担。
