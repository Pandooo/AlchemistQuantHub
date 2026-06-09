---
matrix_schema:
  form: INDEX
  raw_structure: source_index
  matrix_conversion: not_direct_dataset
  conversion_note: manual 数据源目录索引, 不代表单个 raw dataset。
---
# manual — 三方手动下载 / 无源数据

> 导航: [[MOC|← 数据总览]] · [[raw/manual/FIELD_INDEX|字段索引]]

manual 类目存放**无源数据** — 由用户从授权三方渠道一次性下载、人工搬入 raw 层、不通过任何 API/SDK 程序化获取也不可自动刷新的数据。

## Matrix 转换状态

- raw 结构标签: `source_index`
- 转换状态: `not_direct_dataset`
- 说明: manual 数据源目录索引, 不代表单个 raw dataset。

## 与其他数据源的差异

| 维度 | 有源 (gild / ricequant / ifind / wind / mysteel / gogoal) | internal | **manual** |
|------|------|------|------|
| 来源 | API / SDK / 落地数据库 | 项目内策略产物 | 三方手动下载 |
| 接入代码 | `data/pipeline/sources/<source>/` 完整 fetcher/recognizer/storage | `data/pipeline/sources/internal/` 计算管线 | **无 pipeline 代码** |
| 刷新方式 | skill 一键 run / 配额管控 | 内部计算依赖触发 | 用户手动重新下载 / 覆盖文件 |
| skill 入口 | `/auto-data:<source>` | `/auto-data:internal` (规划中) | **无专属 skill** |
| 治理位置 | registry.yaml 注册 + matrix 投影 | 同左 | 同左 (注册必做，但 fetcher/CLI 字段为空) |

## 数据集清单

| 数据集 | 频率 | 覆盖 | 大小 | 详细 README |
|--------|------|------|------|-----------|
| [[raw/manual/cn_eq_stock_mktinfo_1min/README|cn_eq_stock_mktinfo_1min]] | 1min | 2010-01-04 ~ 2026 | ~38 GB / 3930 parquet | [[raw/manual/cn_eq_stock_mktinfo_1min/README|README]] |

## 字段索引

详见 [[raw/manual/FIELD_INDEX|FIELD_INDEX]]。

## 维护约束

1. **不在 `data/pipeline/sources/` 下建目录** — manual 数据没有可程序化执行的 pipeline，建空目录会误导 align 检查
2. **registry.yaml 必须注册** — 即使 fetcher/CLI 字段为空，registry 仍需登记 `cache_dir / date_col / asset_col / unique_key / partition_pattern` 用于 matrix 投影与 align audit
3. **新增数据集流程**:
   - 用户在 `.data/raw/manual/<dataset_name>/` 下落入下载好的 parquet
   - agent 撰写 `<dataset_name>/README.md` (8 段: 来源 / 状态 / 目录结构 / 字段表 / 主键 / 使用示例 / 已知限制 / 更新方式)
   - agent 在本 README 数据集清单加一行
   - agent 在 `manual/FIELD_INDEX.md` 加字段索引段
   - agent 在 `data/registry.yaml` 加 `manual_<dataset_name>` 条目
   - agent 在 `.data/raw/README.md` 多源架构 / 数据源速查段更新 manual 计数
   - 跑 `/auto-data:align <dataset_name>` 验收
4. **不可作为 matrix 长期来源** — 因不可刷新，若数据被持续消费，必须计划替换为有源等价数据 (gild / ricequant / wind 等)
