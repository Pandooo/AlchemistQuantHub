# ⑤ Web 模块 (web/)

## 用途

Web 是**旁路由**, 不是工作平台。真正工作区是 IDE + cli.agent。Web 用于团队人员: 监控 / 查看 / 审计 / 判断。

## 目录

```
web/
├── README.md                       本文档 (含操作规范 — 给人 + agent 共读)
├── backend/                        FastAPI
│   └── routers/
│       ├── execution.py            白名单 skill/runner 触发 (SSE)
│       ├── data.py                 数据看板
│       ├── factor.py               因子两层 + 收束 4 步
│       ├── strategy.py             策略两层 + 6 步
│       ├── runs.py                 RunRecord + lineage 血缘
│       ├── experience.py           经验池 RAG
│       └── ops.py                  脚手架 + 治理 + 池健康
├── frontend/                       React + Ant Design
│   ├── pages/{Data,Factor,Strategy,Runs,Experience,Ops}/
│   ├── components/Layout/          ★ 三级菜单 (顶+侧+右, 参考 AAQ.web)
│   ├── components/{Charts,Tables,Forms}/
│   └── themes/                     ★ 多主题 (参考 CQ 三主题: 浅色/深色/紧凑)
└── monaco_optional/                Monaco 仅作页面工具 (改 SPEC/YAML/因子代码)
```

## 三级菜单 (参考 AAQ.web)

- **顶部**: 6 模块切换 (数据 / 因子 / 策略 / 运行 / 经验 / 运维)
- **侧边**: 当前模块下子功能
- **右侧**: 当前功能子菜单 / 详情面板

## Web 边界

**上收 (统一管理协作中心的核心能力)**:
- 模块导航 / 配置 / 白名单触发 / 监控 / 查看 / 轻编辑 (Monaco)
- 多主题 (Ant Design token: 浅色 / 深色 / 紧凑)

**不上收 (留给原生工具)**:
- 所有 Agent 深度对话 (终端 Claude Code / Codex)
- 所有策略代码深度调试 (研究员自己 IDE 的断点/变量检查)
- 研究员本地 IDE 工作流 (jupyter / VS Code / 任意工具)

## 后端 router 路径约定

`web/backend/routers/<module>.py` 暴露:
- `GET /api/<module>/list` 列表
- `GET /api/<module>/<id>` 详情
- `POST /api/<module>/<id>/<action>` 触发动作 (路由到 skill)
- `GET /api/<module>/<id>/stream` SSE 流式 (任务日志)

## 前端 page 路径约定

`web/frontend/pages/<Module>/`:
- `index.tsx` 模块入口 (含三级菜单)
- `<sub_function>.tsx` 子功能页面
- `_components/` 模块内私有组件

## 主题切换

参考 CQ 三主题, 用 Ant Design token: 浅色 (light) / 深色 (dark) / 紧凑 (compact)

## 操作规范 (给 agent / 自己)

1. **Web 严格旁路由** (P6): 不替代 IDE, 不替代终端 Agent
2. **触发只走白名单** — `/api/execution/<skill_name>` 不开放任意 shell
3. **Web 无事实源**: 数据来自 `.data/`, `.platform/`, 模块 `pool.yaml/catalog.yaml` 派生
4. **Monaco 是组件, 不是中心** — 仅嵌在页面内做轻编辑 (SPEC/YAML/因子代码)

## 禁忌

- 禁止开放任意 shell 触发
- 禁止前端直接读 `.data/` 文件 (必须经 backend API)
- 禁止把业务逻辑写到 router 里 (router 只做参数解析 + 调 skill)
- 禁止 Web 平台引入大型 IDE 体验 (Monaco 也仅作组件)

## 路线图

- M0: 仅骨架 ✅
- M3: 6 模块全可用, 三级菜单 + 多主题, SSE 触发
- M4: 多主题完整, 协同优化
