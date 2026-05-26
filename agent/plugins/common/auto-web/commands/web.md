---
name: web
description: "Web 可视化平台管理。图表/框架构建、图表执行测试、平台内容管理。触发词：/auto-web:web、web管理、图表构建、框架构建"
allowed-tools: [Read, Bash, Write, Edit]
---

# /auto-web — Web 可视化平台管理

## 用途

管理 AQH Web 平台的可视化产品：图表 (chart) 和框架 (framework)。图表是可配置的可视化记录 (source_code + visualization + controllers)，框架是多张图表的组合仪表盘。

## 触发

- `/auto-web:web` 或 `/web` — 平台总控
- `构建图表` / `新建图表` — 路由到 chart-build
- `构建框架` / `组装仪表盘` — 路由到 framework-build
- `测试图表` / `验证图表` — 执行图表并检查结果

## skill 路由表

| 用户意图 | 路由目标 | 入口 |
|---------|---------|------|
| 构建/新建图表 | `chart-build` | `agent/skills/web/chart-build/SKILL.md` |
| 构建/组装框架 | `framework-build` | `agent/skills/web/framework-build/SKILL.md` |
| 测试/验证图表 | 直接执行 (本 command) | 沙箱执行 source_code |
| 查看已有图表 | 直接执行 (本 command) | list_charts() |

## 执行步骤

### 1. 构建图表

```
用户意图 → chart-build skill
  1. 确认图表类型 (highcharts/highstock/anttable)
  2. 编写 source_code (Python 数据处理)
  3. 编写 visualization (JavaScript 渲染)
  4. 定义 controllers (选择器)
  5. 调用 create_chart() 创建
  6. 测试执行验证
```

### 2. 构建框架

```
用户意图 → framework-build skill
  1. 确认子图表 (chart_id 列表)
  2. 定义框架级 controllers
  3. 构建 TreeNode 树结构 (root → tab → area → comp)
  4. 配置 ctrl_links 映射
  5. 调用 create_content() 创建
```

### 3. 测试图表

```python
# 直接在 command 中执行
from web.backend.storage.charts import get_chart
from web.backend.executor.sandbox import execute_sse
import asyncio

chart = get_chart("chart_id")
filters = {"ctrl_factor": "EP_TTM", ...}

async def test():
    async for ev in execute_sse(chart.source_code, filters, {}):
        # 检查 result 数据完整性
        pass

asyncio.run(test())
```

## 图表平台架构

```
图表 = source_code (Python) + visualization (JS) + controllers (JSON)
  ↓ 用户选择 controller 值
  ↓ POST /api/execute/chart (SSE)
  ↓ 沙箱执行 source_code → result dict
  ↓ 前端 evalVizCode(visualization, result) → Highcharts options
  ↓ ChartRenderer 渲染

框架 = TreeNode 树 + 共享 controllers + ctrl_links
  ↓ FrameworkViewer 渲染树结构
  ↓ 每个 comp 的 ctrl_links 映射框架 ctrl → 图表 ctrl
  ↓ 自动执行各子图表
```

## 存储位置

```
.data/web_cache/
├── charts/{chart_id}/         # meta.json + source_code.py + visualization.js + controllers.json
├── frameworks/{fw_id}/        # meta.json + tree.json
└── factor_test_config.json    # 因子测试框架配置
```
