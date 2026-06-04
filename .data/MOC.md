# .data Map of Content

AQH 数据层的 Obsidian 导航入口。Vault 覆盖 `.data/` 全部文档。

## 数据三层

### Raw 数据源
- [[raw/gild/README|聚源 (Gild)]] — 指数成分/权重历史主源
- [[raw/gild/FIELD_INDEX|聚源字段索引]]
- [[raw/ricequant/README|米筐 (RiceQuant)]] — A 股行情/估值/财务/行业主源
- [[raw/gogoal/README|朝阳永续 (GoGoal)]] — 一致预期/分析师
- [[raw/wind/README|Wind]] — 一致预期
- [[raw/mysteel/README|钢联 (Mysteel)]] — 商品数据
- [[raw/ifind/README|同花顺 (iFinD)]]

### Matrix 宽表
- [[matrix/CATALOG|Matrix 目录]] — 按数据源分组的全量索引
- [[matrix_new/README|Matrix New staging]] — matrix 治理 staging, 审计通过后才可替换现有 matrix
- [[temp_matrix/README|Temp Matrix]] — factor/strategy/research owner 可重建中间产物

### Cache 因子缓存
- 由 FactorRunner / CacheWriter 自动管理

## 经验池
- [[experience/INDEX|经验总索引]]
- [[experience/factor/panyue/SUMMARY|panyue 因子经验概要]]

### 按类别浏览经验
使用 Obsidian 标签面板过滤:
- `#成功经验` — 验证有效的做法
- `#失败经验` — 踩坑记录和规避方法
- `#理论经验` — 数学直觉和理论推导

## 编辑指南

- 经验条目 **frontmatter 必保留**: `tag`, `category`, `contributor`, `sources`, `keywords`
- **自由添加**: 可在 body 中添加 `[[wiki-link]]`、笔记、Obsidian 标签
- **agent 可见**: 在 Obsidian 中做的任何编辑, agent 通过 `data-obsidian` MCP 即时可检索
