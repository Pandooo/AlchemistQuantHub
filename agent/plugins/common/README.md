# Common plugins

## 用途

公共平台 plugin。这里的 plugin 提供跨研究范式复用的 AI 能力, 不表达某一种因子或策略研究方法论。

## 当前插件

- `auto-aliyun`
- `auto-data`
- `auto-compute`
- `auto-quant-core`
- `auto-literature`
- `auto-scaffold`

## 约束

- `marketplace.json#tier` 必须为 `common`
- `research_domain` 必须为 `null`
- 可服务 private plugin, 但不反向依赖 private plugin 的内部实现
