# ⑤ Web 模块 (web/)

## 用途

Web 是**旁路由**, 不是工作平台。真正工作区是 IDE + cli.agent。Web 用于团队人员: 监控 / 查看 / 审计 / 判断。

## 目录

```
web/
├── README.md                       本文档 (含操作规范 — 给人 + agent 共读)
├── backend/                        FastAPI
│   ├── main.py                     应用入口 (CORS + 7 router + search/notifications)
│   └── routers/
│       ├── execution.py            白名单 skill/runner 触发 (SSE)
│       ├── data.py                 数据看板
│       ├── factor.py               因子两层 + 收束 4 步
│       ├── strategy.py             策略两层 + 6 步
│       ├── runs.py                 结果对象 + lineage 血缘
│       ├── experience.py           经验池 RAG
│       └── ops.py                  脚手架 + 治理 + 池健康
├── frontend/                       React 19 + Vite 8 + Ant Design 6 + Tailwind 4
│   ├── src/
│   │   ├── App.tsx                 路由根 (5 主菜单)
│   │   ├── index.css               ★ 三主题 CSS 变量 (light/dark/cyberpunk)
│   │   ├── components/
│   │   │   ├── layout/             AppShell + Header + LeftSidebar + RightSidebar + AgentChatPanel
│   │   │   ├── cards/              ProductCard + CardGrid + FactorMiniChart + StrategyMiniChart
│   │   │   ├── charts/             chart-tokens (CSS变量→Highcharts桥接)
│   │   │   └── common/             MarkdownRenderer / KpiPanel
│   │   ├── pages/
│   │   │   ├── Home/               首页 (搜索 + 卡片网格)
│   │   │   ├── Platform/           平台 (图表/报告/PPT/框架)
│   │   │   ├── Factor/             因子工作台 (Phase 2)
│   │   │   ├── Strategy/           策略工作台 (Phase 2)
│   │   │   └── Management/         管理 (数据/经验/治理/文献)
│   │   ├── stores/                 Zustand: themeStore + layoutStore + chatStore
│   │   └── hooks/                  useCardGrid (响应式卡片网格)
│   └── themes/                     预留主题扩展
└── monaco_optional/                Monaco 仅作页面工具 (改 SPEC/YAML/因子代码)
```

## 顶部导航 (5 主菜单)

- **首页**: 全平台搜索, 卡片列表 (响应式网格, 200-350px 宽度)
- **平台**: 图表/报告/PPT/框架管理 (含 AI 封面生成)
- **因子**: 因子初始化、研究插件监控、标准因子库、算子 — Phase 2
- **策略**: 策略初始化、研究插件监控、标准策略库、引擎 — Phase 2
- **管理**: 数据管理 / 经验池 / 治理工具 / 文献管理

数据管理中的“专业短语”页面只读展示
`.data/cache/panyue_agent_market_research_training_phrases/`：

- 抽取期间展示纳入语料、初始批次、checkpoint 和失败批进度；
- 统一评价完成后分页展示 accepted / borderline / rejected、短语类型与支持强度；
- 详情展示含义、适用/禁用语境、首末出现时间和 canonical 原文证据；
- Web 不触发 Qoder、不修改裁决，也不把尚未完成的候选冒充正式词典。

## 三主题系统

移植 CQ 三主题, 通过 CSS 变量 + `data-theme` 属性切换:
- **light** (浅色, 默认) — 蓝色强调
- **dark** (深色) — 银灰强调
- **cyberpunk** (霓虹紫夜) — 紫色强调

三套 token 同时桥接: Ant Design (ConfigProvider) + Tailwind (@theme) + Highcharts (chart-tokens.ts)

## Agent Chat Panel

右侧悬浮 Drawer, 支持与 Agent 对话:
- Header 右侧 Robot 按钮触发
- 消息列表 + 输入框
- 后端 `POST /api/chat` SSE 流式响应

## Web 边界

**上收 (统一管理协作中心的核心能力)**:
- 模块导航 / 配置 / 白名单触发 / 监控 / 查看 / 轻编辑 (Monaco)
- 三主题 (CSS 变量: light / dark / cyberpunk)
- Agent 对话面板

**不上收 (留给原生工具)**:
- 所有 Agent 深度对话 (终端 Claude Code / Codex)
- 所有策略代码深度调试 (研究员自己 IDE 的断点/变量检查)
- 研究员本地 IDE 工作流 (jupyter / VS Code / 任意工具)
- 因子值计算 / score 回测 / 图表落库不在 Web 请求线程内执行; Web 只派发 `factor_standard` pipeline run, 并读取 `.data/factor/analysis/<cat>/<name>/<cell>/` 参数网格缓存 (cell 命名见 `quant_core.factor.analysis_store`; 兼容 result 域旧嵌套布局; 未生成时返回 404 + analysis_grid 补齐命令)

## 后端 router 路径约定

`web/backend/routers/<module>.py` 暴露:
- `GET /api/<module>/list` 列表
- `GET /api/<module>/<id>` 详情
- `POST /api/<module>/<id>/<action>` 触发动作 (路由到 skill)
- `GET /api/<module>/<id>/stream` SSE 流式 (任务日志)

## 前端 page 路径约定

`web/frontend/src/pages/<Module>/`:
- `index.tsx` 模块入口
- `_components/` 模块内私有组件

## 操作规范 (给 agent / 自己)

1. **Web 严格旁路由** (P6): 不替代 IDE, 不替代终端 Agent
2. **触发只走白名单** — `/api/execution/<skill_name>` 不开放任意 shell
3. **Web 无事实源**: 数据来自 `.data/`, 模块 `pool.yaml/catalog.yaml` 派生
4. **Monaco 是组件, 不是中心** — 仅嵌在页面内做轻编辑 (SPEC/YAML/因子代码)
5. **研究页按 plugin 组织** — factor / strategy research 详情使用 `research_key` 定位, 后续菜单按 `web_monitor.route_id → plugin → author → method → artifact` 派生, 避免多人/多方法同名冲突
6. **matrix 预览/读取只走标准入口** — 后端读取 base/temp matrix 值、列枚举和 metadata 必须通过 `quant_core.data.matrix.MatrixAdapter`; 不直接 `pd.read_parquet(".data/matrix/...")`

## 禁忌

- 禁止开放任意 shell 触发
- 禁止前端直接读 `.data/` 文件 (必须经 backend API)
- 禁止后端绕过 `MatrixAdapter` 直接读取 `.data/matrix/` parquet
- 禁止把业务逻辑写到 router 里 (router 只做参数解析 + 调 skill)
- 禁止 Web 平台引入大型 IDE 体验 (Monaco 也仅作组件)

## 路线图

- M0: 仅骨架 ✅
- M3-Phase1: 脚手架 + 三主题 + 首页 + 平台 + 管理 + Agent Chat ✅
- M3-Phase2: 因子工作台 + 策略工作台 (融合 AAQ + CQ)
- M4: 多主题完善, 协同优化
