---
name: framework-build
description: 框架构建工具。组合多张图表为可交互仪表盘 (共享 controllers + ctrl_links 映射)。触发词：/auto-web:framework-build、构建框架、组装仪表盘
argument-hint: "[fw_id | --new] [--tree FILE] [--ctrl-links FILE]"
allowed-tools: [Read, Bash, Write, Edit]
phase: forward
depends-on: ["/auto-web:chart-build → .data/web_cache/charts/{id}/"]
produces: [".data/web_cache/frameworks/{fw_id}/"]
---

# /auto-web:framework-build — 框架构建

## 用途

将多张图表组合为一个可交互的仪表盘框架。框架通过 TreeNode 树结构定义布局，共享 controllers 通过 ctrl_links 映射到各子图表。

## 前置条件

- 子图表已创建 (通过 chart-build skill)
- Web 后端存储层可用

## 数据模型

```
TreeNode 树结构:
root (meta.controllers = 框架级 controllers)
└── tab "标题"
    ├── area (layout.columns = N)
    │   ├── comp (content.chart_id = "xxx", meta.ctrl_links = [...])
    │   └── comp ...
    ├── area ...
```

### ctrl_links 映射规则

```python
comp.meta["ctrl_links"] = [
    {"chart_ctrl_id": "图表内ctrl_id", "fw_ctrl_id": "框架ctrl_id"},  # 联动
    {"chart_ctrl_id": "图表内ctrl_id", "fixed_value": "固定值"},       # 固定
]
```

## 执行方式

```python
from web.backend.storage.content import create_content
from web.backend.models.tree import ContentCreate, TreeNode, NodeType, CompContent, ContentType, AreaLayout
from web.backend.models.chart import Controller, ControllerFormType

# 框架级 controllers
fw_ctrls = [
    Controller(id="fw_factor", label="因子", form_type=ControllerFormType.select,
               options_code="result['options'] = get_factor_catalog()", default_value="EP_TTM"),
]

# 构建树
tree = TreeNode(
    type=NodeType.root, title="我的框架",
    meta={"controllers": [c.model_dump() for c in fw_ctrls]},
    children=[
        TreeNode(type=NodeType.tab, title="概览", children=[
            TreeNode(type=NodeType.area, layout=AreaLayout(columns=2), children=[
                TreeNode(type=NodeType.comp,
                    content=CompContent(content_type=ContentType.chart, chart_id="已有图表ID"),
                    meta={"ctrl_links": [{"chart_ctrl_id": "ctrl_factor", "fw_ctrl_id": "fw_factor"}]}),
            ]),
        ]),
    ],
)

fw = create_content(ContentCreate(
    content_kind="framework", title="我的框架",
    tags=["标签"], tree=tree,
), author="system")
```

## 布局约定

| area.columns | 适用场景 |
|-------------|---------|
| 1 | 全宽图表 (IC 柱线图、分组净值) |
| 2 | 并排双图 (多空+覆盖率) |
| 3 | 三列小组件 |
| 4 | KPI 指标卡 |

## ASK 触发点

| 场景 | 行为 |
|------|------|
| 不确定布局 | 询问用户需要几行几列 |
| 不确定哪些 controllers 共享 | 询问用户哪些选择器需要联动 |
