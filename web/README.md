# ⑤ Web 模块 (web/)

## 用途

Web 是**旁路由**, 不是工作平台。真正工作区是 IDE + cli.agent。Web 用于团队人员: 监控 / 查看 / 审计 / 判断。

> 与 frame 的分工 (2026-11-25): 单个研究的定版结论做成跟踪页时, 不进 Web, 放 `frame/` (每个 frame 独立微服务, 见 `frame/README.md`, 目前为设计稿)。Web 只管平台级的过程监控、数据与治理。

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

因子研究专项 `factor/panyue/agent_market_research_training` 额外提供 V3“训练监控”页签：

- 默认自动发现 V3 runtime；即使预正式 canary 只有 `calls/<window>/<stage>/*.attempts.json`、尚无 checkpoint，页面也可只读回放。V3 尚无资产时才回退 V2 历史 identity；
- V3 checkpoint 读取 `training.active.resume.json`、`annual_accepted.v3.json` 与 `inference_2022.active.resume.json`，并展示 `8 → Fusion → 4 → 1` Forward、`1 → 4 → 8` Backward 和 13 PromptPatch 原子门控；
- 页面包含运行态、滚动窗口、拓扑/Barrier、调用审计、RichLoss、四表征距离、反应/多样性、Alpha/Beta 产物、26 Agent Prompt 和状态机/门禁视图；
- 根据 checkpoint 与 ledger 的活动时钟识别 `ACTIVE`、`PREFORMAL_READY`、`BLOCKED`、`STALE_OR_INTERRUPTED` 等健康状态，只告警、不擅自重启训练；
- RichLoss 按 V3 等权口径展示 `L_total = L_alpha + L_reaction_residual + L_diversity`，并分别回放语义、逻辑、证据、文风距离；
- 反应/多样性视图展示 Alpha/Beta 原始与公共主题残差相关矩阵、Beta 边际改善、四矛盾责任分配及归一化责任熵，不再对八个 Workflow 原文做无业务意义的全局正交；
- 产物视图按窗口懒加载四篇匿名 Alpha 完整报告与 Beta 的四个动态核心矛盾；V2 历史 trace 仍兼容 H1–H4 α/β 原文回放，不把数 MB trace 塞入周期轮询；
- Prompt 视图按需展开 Forward 13（Workflow 8 + Alpha 4 + Beta 1）与 Backward 13（Beta 1 + Alpha 4 + Workflow 8）个 Agent 的完整系统 Prompt；相同模板仍按 Agent 逐项展示，并以 Ledger hash、checkpoint 原文或配置投影标明可复现身份，配置漂移后的投影不冒充历史运行事实；
- 状态机视图显式展示正式训练批准与 2022 后对齐两个人工 checkpoint，以及 V3 预正式接受检查；
- Web 使用共享 `UiErrorBoundary` 在路由、研究专项、训练菜单和单图表四层隔离渲染异常；错误组件可原地重试，Header、其他菜单和其他页面保持可用；
- 页面按 30 秒刷新，手动刷新也只重读状态，不触发训练、不修改 Prompt 或 checkpoint。

同一专项的 V4 Skill Bundle 网络（8 Workflow → 4 Beta → 4 Alpha）监控页在 V4 run 存在时默认展示，可一键切回 V3 历史视图：

- 数据来源为 `.data/cache/panyue_agent_market_research_training_v4/runs/<config_hash>/`：阶段 `latest.json`、成功 activation ledger（output 事实源）、`node_runtime` workspace 的 `input/request.json`（input 事实源，按 request_hash 匹配）、`quarantine/closure_log.jsonl`（闭合修复/隔离时间线）；
- 「调用 input/output」视图逐条展开每次成功 activation：左侧完整 request（含 contract_repair 反馈轮次），右侧按 schema 渲染 output（Workflow 逐 Topic 分析、Beta 核心矛盾、Alpha 公开报告全文 + claims）；
- 「节点矩阵」按 16 节点聚合调用数、物理 turns、tokens、TensorTool coverage 与覆盖 Topic；「隔离与修复」展示不合规 ledger 隔离与修复被拒事件；「阶段结果」展示 fixture / runtime-canary / real-canary 卡片；
- 调用详情按需懒加载，30 秒轮询只携带摘要；回放命中（无物理 workspace）的调用如实标注 input 不可回放，不伪造请求内容；
- 页面同样只读：不触发训练、不修复不合规 payload、不修改 ledger / checkpoint / quarantine。

策略研究专项 `strategy/panyue/tool/ai_factor_domain_monitor` 在研究详情的“轮次”后提供“多维结果”和“动量研究”页签：

- 页面跟随 `rounds/latest`，只读展示第一阶段 `factor × domain × rebalance_frequency × horizon × metric` 监控结果；
- 概览展示 28 个合法 A 股股票轴 AI 因子、5 个宽基域、周/月双频、560 个最高/最低组候选账户与 280 条保留多头序列；结束日按市场数据与各因子值水位动态推演，不写死日常更新日期；
- 支持按 AI 因子、域、周/月频率、指标、周期和横截面交易日筛选（日历选择，仅开放本轮交易日），展示保留多头/域指数/净超额净值、统一指标时序和因子横截面对比；
- 区间收益、夏普、卡玛、波动率、最大回撤、乖离率、趋势斜率、距新高、域内 IC 与因子间 Spearman 均值共用一个指标选择器和一张指标图；IC 不再单独占图，也不展示最高/最低组最终净值、保留方向、方向调整相关性或相关性胜率卡片；
- coverage 只作为诊断字段，不设固定比例硬门；Active 的数量条件仅要求有效分数足以形成互不重叠的最高组和最低组；
- 域基准只使用官方宽基指数或按 T-1 自由流通市值合成的官方子指数，不生成域等权基准；
- 后端只按筛选条件读取 research round 的 Parquet 切片，不在 Web 请求中重新运行策略或加载完整指标立方体。
- “动量研究”页固定研究沪深300、中证500、中证1000，分别展示周频与月频结果；每个因子指标按自身过去一年分位切成 0~3 四档，并以当期信号的下一调仓区间超额收益构建四条等权累计净值；详情右图为日频指标 IC：每个因子先把 T 日指标转换为自身过去一年历史分位，再与 T+1 收盘起未来 5 个交易日（周频）或 20 个交易日（月频）sleeve 净超额收益做截面 Spearman，不做额外横截面标准化。左一轴以普通数值显示累计 IC，左二轴以百分数显示截至当日 `IC>0` 的累计胜率，右轴以百分数显示原始 IC 的向后 5 个有效交易日简单移动平均和全区间原始 IC 均值，均值直接写入图例；
- “动量研究”支持按域、调仓频率、指标、截面周期任意多选聚合；纳入的细分研究在共同有效区间起点归一为 1 后等权合成四档净值，终点延伸到最长子序列，较早结束的子序列后续按现金保持净值。单个研究内四档同样独立延伸，空档按现金处理，最后未完成持有期按最新 sleeve 净值盯市；历史单调性和分类只使用四档齐全且持有期完整的日期。指标 IC 则先在各细分研究按日计算，再对同一信号日已有值的子研究等权，不向前填补。被聚合的维度不再展示细分选择器；剔除项同时从筛选候选、页面结果和聚合样本中移除；
- 页面同时展示四档累计净值、历史四档净值 Spearman、完全递增/递减时点和全部 276 个研究组合的连续统计；稳定动量/稳定反转标签只作诊断，当前保留多头方向含全样本选择，不直接冒充可交易 allocator。

策略研究专项 `strategy/panyue/tool/factor_domain_monitor` 在研究详情的“轮次”后提供独立“多维结果”和“动量研究”页签：

- 因子池为 281 个非 `other` standard 因子与 28 个 current AI 股票因子，共 309 个；所有 remote、退役 AI、其他 `other` 结果与行业轴 AI 均不进入；
- 页面只读取该专项自身 `rounds/latest`，复用多头净值、域指数、净超额、统一指标图和日期横截面交互，不读取 AI 专项 r6 冒充新结果；
- 新增因子类别多选过滤，因子选项与横截面表同步收窄；横截面表不分页，使用固定表头和纵向滚动，所有列支持排序，文字维度支持表内筛选；
- 后端 API 使用独立 `/api/strategy/factor-domain-monitor/*` 路由，仍只按筛选条件读取 Parquet 切片，不在 Web 请求线程内触发回测或指标重算。
- “动量研究”只读取该专项 r5：固定研究沪深300、中证500和中证1000，周/月双频，按各因子自身过去一年指标分位切成 0～9 十档，每 10% 为一档，并用下一调仓区间超额收益构建十档累计净值；详情右图同样以因子自身过去一年指标历史分位计算日频截面 IC（周频未来 5 个交易日、月频未来 20 个交易日；累计 IC 左一轴保留普通数值，累计 `IC>0` 胜率在左二轴按百分数显示，5 日平滑 IC 与全区间原始 IC 均值在右轴按百分数显示，均值写入图例），并支持与 AI 专项相同的维度聚合、剔除、排序、筛选和时序图交互，但 AI 专项仍按其自身 manifest 保留原四档。
- r5 共形成 276 套指标研究、13,006,524 条因子信号、471,840 条十档净值和 43,062 个十档齐全的完整可比周期，结果延伸至 2026-08-17；实际进入信号的 306 个因子中含 278 个传统因子和全部 28 个 current AI，页面不回读或聚合 AI 专项 r6。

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
