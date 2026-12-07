---
name: chart-build
description: 图表构建工具。通过 web 存储层 API 创建/更新图表产品 (source_code + visualization + controllers)。触发词：/auto-web:chart-build、构建图表、新建图表
argument-hint: "[chart_id | --new] [--source-code FILE] [--viz FILE] [--controllers FILE]"
allowed-tools: [Read, Bash, Write, Edit]
phase: forward
depends-on:
  - "Web 后端存储层可用 (web.backend.storage.charts)"
  - ".data/web_cache/ 目录存在"
produces: [".data/web_cache/charts/{chart_id}/"]
---

# /auto-web:chart-build — 图表构建

## 用途

创建或更新图表产品。图表 = 可配置的可视化记录，由三个变量组成：
- **source_code** (Python): 数据处理代码，在沙箱中执行，写入 `result` 字典
- **visualization** (JavaScript): 接收 `result`，返回 Highcharts options 或 Table 配置
- **controllers** (JSON): 交互式选择器定义 (select/dateRange/input 等)

## 前置条件

- Web 后端存储层可用 (`web.backend.storage.charts`)
- `.data/web_cache/` 目录存在

## 执行方式

通过 Python 调用存储层 API 创建图表，不通过 HTTP：

```python
from web.backend.storage.charts import create_chart, update_chart
from web.backend.models.chart import ChartCreate, Controller, ChartRenderType, ControllerFormType

chart = create_chart(ChartCreate(
    title="图表标题",
    render_type=ChartRenderType.highcharts,  # highcharts | highstock | anttable
    source_code="result['data'] = [1, 2, 3]",
    visualization="return { series: [{ data: result.data }] };",
    controllers=[
        Controller(id="ctrl_1", label="选择器", form_type=ControllerFormType.select,
                   options_code="result['options'] = ['A', 'B']", default_value="A"),
    ],
    tags=["分类"],
), author="system")
```

## 沙箱注入函数

source_code 中可使用的预注入函数：
- `run_factor(code, start, end, rebalance_period, n_groups)` — 读取 factor_standard 标准产物并按标准回测口径返回结果
- `read_matrix(name, start, end)` — 读取 .data/matrix/ parquet
- `read_cache(path)` — 读取 .data/cache/ 下文件
- `get_factor_catalog()` — 获取因子列表 (label/value)
- `pd`, `np`, `datetime` — 标准库

## visualization 代码规范

- 必须返回 Highcharts Options 对象 (highcharts/highstock) 或 Table 配置 (anttable)
- 通过 `result` 变量访问 source_code 的输出
- Highcharts: `return { title: {text: '...'}, series: [...] }`
- Table: `return { columns: [...], dataSource: [...] }`

## Controllers 规范

| form_type | 说明 | default_value 类型 |
|-----------|------|-------------------|
| select | 单选下拉 | string |
| multiSelect | 多选下拉 | string (逗号分隔) |
| treeSelect | 树形选择 | string |
| input | 文本输入 | string |
| datePicker | 单日期 | string "YYYY-MM-DD" |
| dateRange | 日期范围 | [string, string] |

## ASK 触发点

| 场景 | 行为 |
|------|------|
| 不确定 render_type | 询问用户：时序图(highstock)、普通图(highcharts)、表格(anttable) |
| 不确定 controller 选项 | 询问用户需要暴露哪些选择器 |
