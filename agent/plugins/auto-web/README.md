# auto-web — Web 可视化平台管理

## 用途

管理 AQH Web 平台的可视化产品生命周期。图表和框架是**可配置的产品记录**，不是硬编码组件。

## 结构

```
auto-web/
├── README.md           本文档
├── marketplace.json    插件注册
└── commands/
    └── web.md          总控路由 (图表/框架构建 + 测试)
```

## skill 清单 (2 个)

| skill | 路径 | 用途 |
|-------|------|------|
| chart-build | `agent/skills/web/chart-build/` | 创建/更新图表 (source_code + visualization + controllers) |
| framework-build | `agent/skills/web/framework-build/` | 组合多张图表为仪表盘框架 |

## 三步飞轮

| 阶段 | skill | 入口 |
|------|-------|------|
| forward | chart-build | 创建图表产品 |
| forward | framework-build | 组装框架 |
| align | web (command 内) | 执行图表验证数据正确性 |
| backward | — | 图表自动生成封面截图 |

## 与其他 plugin 的关系

- **auto-factor-replicate**: 因子测试框架 = 一个预置 framework 实例，通过 FrameworkViewer 嵌入因子工作台
- **auto-data**: 图表 source_code 通过 `read_matrix()` / `read_cache()` 访问数据
- **quant_core**: 图表通过 `run_factor()` 调用 FactorRunner 执行因子计算

## 与 quant_core 的依赖

- `quant_core.factor.runner.FactorRunner` — 因子计算 (通过沙箱 `run_factor()` 封装)
- `quant_core.data.adapter.MatrixAdapter` — 数据读取 (通过沙箱 `read_matrix()` 封装)

## 状态

✅ M3-Phase1 完成 (图表引擎 + CRUD + 沙箱 + 因子测试预置)
