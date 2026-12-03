# ⑧ Frame 模块 (frame/) —— 研究的固定跟踪产物

> **状态: 设计稿 (2026-11-25); 研究跟踪类 frame 尚未实施。** 已落地的只有 §13 的全局研究过程看板 `research_evolution/` (2026-12-02)。研究跟踪类实施前须与用户确认「待定细节」一节的各项。  
> 已由用户定下的: ① 处理过程**抽成独立代码封板** (不引用研究目录); ② 推送**先只做本地**, 外部推送只留接口。

## 1. 定位

**Frame 是一个研究的固定跟踪产物**: 把某个 research 已经定版的确定性结论, 封成一组能随数据逐月更新、能独立打开的跟踪页面。

|      | Frame (`frame/`)             | Web (`web/`)         | standard (数据池 code 域) |
| ---- | ---------------------------- | -------------------- | --------------------- |
| 服务对象 | 单个研究的定版结论                    | 整个平台 (研究过程、数据、经验、治理) | 可复用的因子 / 策略代码         |
| 运行形态 | **每个 frame 一个独立微服务**, 不起整体服务 | FastAPI + React 整体服务 | 被 runner 调用           |
| 内容   | 只放最终确定性结果, 一眼看清现状            | 过程监控、配置、轻编辑          | 计算契约                  |
| 代码   | 封板的处理代码 (standalone) + 静态页面  | 平台代码                 | standalone 因子 / 策略包   |

- **不放**: 探索过程、被否定的方案、对照组、参数剖面 —— 这些留在研究目录的 rounds 报告里。
- **不维护基础数据**: 数据仍由 data 模块提供 (raw → matrix → cache / standard), 缺数据走 data 流程, frame 不自己拉数。
- **是处理过程的稳定版本**: 封板后, 研究目录怎么改、甚至删掉, frame 都照样能更新、能打开。

## 2. 目录与命名

研究跟踪类 frame 的路径与研究路径一一对齐 (在 `frame/` 下镜像研究的相对路径); 不对应单个研究的全局 frame (§13) 放 `frame/<name>/` 顶层:

| 研究                                | frame                                   |
| --------------------------------- | --------------------------------------- |
| `factor/<author>/<name>/`         | `frame/factor/<author>/<name>/`         |
| `strategy/<author>/<cat>/<name>/` | `frame/strategy/<author>/<cat>/<name>/` |

```
frame/
├── README.md                              本规范
├── research_evolution/                    全局研究过程看板 (§13, 已落地)
├── _kit/                                  (计划) 新建 frame 的模板: 服务 / 定时 / 推送脚本与前端公共件。只用于复制, 运行时不被任何 frame 引用
└── strategy/panyue/tool/macro_style_framework/      一个 frame (示例)
    ├── README.md        第一行是指向研究目录的 wiki link (见下); 之后写: 跟踪什么、封板信息、页面清单、怎么启动
    ├── frame.json       封板与运行配置 (§3)
    ├── package.json     命令入口 (§6)
    ├── index.html       总览: 每个跟踪页一行现状
    ├── <view>.html      跟踪页, 一页一个结论
    ├── pipeline/        封板的处理代码 (Python, standalone, §4)
    ├── dist/            页面与服务运行所需的脚本: 前端公共件、图表库的本地副本、服务 / 定时 / 推送脚本
    ├── assets/          静态文件 (样式、图标); assets/data/ 放 update 生成的小表 (JSON)
    └── .runtime/        运行区: 日志、锁、进程号
```

README 第一行固定格式 (相对项目根目录的 wiki link):

```markdown
> 研究: [[strategy/panyue/tool/macro_style_framework/README|macro_style_framework]]
```

## 3. 封板: 版本与 round 的明确指向 (frame.json)

```jsonc
{
  "frame": "macro_style_framework",
  "frame_version": "1.0.0",
  "research": {
    "path": "strategy/panyue/tool/macro_style_framework",
    "spec_version": "0.27.1",                 // 封板时研究 SPEC 的版本
    "commit": "<git sha>"                      // 封板时研究目录所在的提交
  },
  "views": [
    {"id": "index_enhance", "title": "指数增强", "page": "index_enhance.html",
     "rounds": ["r30", "r31"], "spec": ["4.57", "4.61"],
     "conclusion": "中证 1000 持仓法配比通过验收; 沪深 300 / 中证 800 约束优化未通过, 跟踪"}
  ],
  "seal": {
    "sealed_at": "2026-xx-xx",
    "pipeline_sha256": "<pipeline/ 目录的指纹>",
    "validated": {"cut": "2026-07-31", "against": "R30 / R31 报告的数字", "max_abs_diff": 0.0}
  },
  "data": {"inputs": ["matrix: ...", "cache: ...", "standard: ..."], "freq": "M", "cut": "auto"},
  "service": {"port": 8801},
  "schedule": {"update": "每月第 2 个交易日 20:00"},
  "push": {"targets": []}
}
```

- **frame_version** (语义化版本): 主版本 = 换结论 / 换模型 (重新封板); 次版本 = 加页面、加展示; 修订号 = 展示修正。处理口径只能随主版本变。
- **封板对象** = 研究的某个 SPEC 版本 + 若干 round 的结论。每个跟踪页都写明它对应的 round 与 SPEC 条目。
- **重新封板**: 研究出了新的定版结论、要纳入 frame 时, 重新抽代码、重新验收、升主版本; 旧版本靠 git 历史追溯。

## 4. 处理过程: 抽成独立代码封板 (pipeline/)

用户 2026-11-25 选定: 把定版结论用到的处理逻辑整理成 frame 自己的代码, 与标准因子包一样 standalone。

- **只依赖平台与第三方包**: 可以 import `quant_core` 与 pip 包; **禁止** import 研究目录 (`factor/<author>/`、`strategy/<author>/`) 与个人算子 `ops/<user>/` (用到的要内联, 同 P5 / P8)。研究目录不存在时 frame 必须照样能跑。
- **输入只能是数据层**: matrix (经 `MatrixAdapter`, PIT 切片)、cache、standard 产物 (如标准因子的 raw score)。不读 raw, 不读研究目录的 rounds 结果。
- **参数写死, 截止日是参数**: 选因子窗口、持有只数、约束、费率、调仓时点等封板参数与封板时的 SPEC 一致, 写在代码里; 唯一的运行参数是截止日 (默认 = 最新完整月末)。
- **中间产物** 写 `.data/cache/<user>_frame_<name>/` (经 `CacheWriter`), 与研究自己的缓存隔离; **页面数据** 写 `assets/data/*.json` (只够画页面的小表) 与 `assets/data/_built.json` (构建时间、数据截止日、frame_version、各输入的数据水位)。
- **增量**: 逐月更新只追加新月份 (行追加); 历史月份不重算, 除非重新封板。
- **计算全部确定性** (P1), 不调用 LLM。
- **封板验收 (align)**: 在研究的截止日上用 pipeline 重算, 与研究报告的数字逐期比对 (如逐月净收益、年化超额、月胜率); 差异写进 `frame.json#seal.validated`, **对不上不封板**。

## 5. 页面 (*.html)

- **只展示确定性结果, 先结论后细节**: 每页顶部一句话现状 (当前状态、是否满足验收、数据截止日); 主体是时序图 (相对净值、指标走势); 统计表作补充。
- 总览页 `index.html` 每个跟踪页一行: 结论、当前状态、上次更新。
- 静态页: 浏览器读 `assets/data/*.json`; 外部库放在 `dist/` 的本地副本, 版本固定, 不依赖 CDN。
- 页脚注明封板信息: frame_version、研究 SPEC 版本、rounds、数据截止日、构建时间。
- 亮 / 暗两套主题。用语用中文业务含义, 不出现代码变量名。

## 6. 命令 (package.json)

| 命令                 | 作用                                                                                     |
| ------------------ | -------------------------------------------------------------------------------------- |
| `npm start`        | 起本 frame 的微服务 (`dist/server.mjs`), 只服务本目录, 端口取 `frame.json#service.port`               |
| `npm run update`   | 跑封板处理 (`.venv/bin/python3 frame/<…>/pipeline/update.py`, 在项目根目录执行) → 刷新 `assets/data/` |
| `npm run check`    | 检查: 输入数据的水位、封板指纹 (pipeline 指纹与 frame.json 一致)、页面引用的数据都在、端口不冲突                          |
| `npm run schedule` | 常驻定时: 按 `frame.json#schedule` 跑 update, 再跑 push                                        |
| `npm run push`     | 按 `frame.json#push.targets` 推送; 目前只本地, targets 为空即跳过                                   |

- 服务、定时、推送脚本只用 Node 内置模块 (http / fs / child_process), 不引第三方 npm 依赖, 不需要 `npm install`。
- Python 一律用项目的 `.venv/bin/python3`, 从项目根目录运行。

## 7. 微服务

- 每个 frame 一个进程、一个端口, 互不依赖; 不起整体服务, 不注册到 web。
- 服务只读: 提供页面与 `assets/`, 可选 `/api/meta` (frame.json + \_built.json)。页面上不触发计算, 计算只走 `npm run update` / `schedule`。
- 端口段 8800–8899, 写在各自的 frame.json, 由 `check` 查冲突。

## 8. 推送 (当前: 只本地)

- 现阶段不接任何外部目标: 本机定时更新后, 本地服务打开即最新。
- 预留 `frame.json#push.targets`, 计划支持目录拷贝、NAS 同步、群机器人; 具体目标与细节由用户定后再实施。

## 9. 入库规则

| 入 git                                                                              | 不入 git                             |
| ---------------------------------------------------------------------------------- | ---------------------------------- |
| README.md、frame.json、package.json、*.html、pipeline/、dist/ (含图表库本地副本)、assets/ 里的静态文件 | assets/data/ (update 生成)、.runtime/ |

## 10. 生命周期与分工

1. 研究得出定版结论 → 2. 写封板计划: 哪些结论、对应哪些 round 与 SPEC 条目 (**人审**) → 3. 抽 pipeline、写页面 → 4. 封板验收, 与研究数字对账 (**人审**) → 5. 提交, frame_version 1.0.0 → 6. 定时更新 → 7. 研究有新定版 → 重新封板, 升主版本。

agent 主导 3、5、6; 人在 2 与 4 两个 checkpoint 审核。三步飞轮: 抽代码与更新是 forward, 封板验收是 align, 把 frame 指向写回研究的 manifest 与经验池是 backward。

## 11. 待定细节 (实施前与用户确认)

- 推送的外部目标 (目录 / NAS / 群机器人) 与触发时机。
- 定时由 frame 自己的常驻进程负责, 还是交给系统定时任务 (launchd)。
- StateIndex 是否新增 frame 实体类型; 研究 `manifest.json` 是否加 `frames` 字段指回 frame。
- `_kit/` 模板的具体内容与前端图表库的选型。
- 多个 frame 共用的前端公共件: 各自复制一份 (完全独立), 还是允许引用 `_kit/` (省重复但有耦合)。本稿按「各自复制」写。

## 12. 首批计划: macro_style_framework (未实施)

路径 `frame/strategy/panyue/tool/macro_style_framework/`, 封板对象为研究 SPEC 0.27.1。

| 跟踪页           | 封板结论                                                         | round / SPEC                                            | 输入数据                                       |
| ------------- | ------------------------------------------------------------ | ------------------------------------------------------- | ------------------------------------------ |
| 五风格与宏观现状      | 五个风格现在的相对强弱与位置; 宏观只用于解释当下, 不用于择时                             | r1–r9 / SPEC.4.16–4.18; 风格子项目 style_index_monitor 1.6.0 | 行情、估值、Barra、宏观 matrix                      |
| 风格轮动          | 持有过去 12 个月最强的 2 个风格 (按登记成立, 但择时本身贡献不显著, 一半来自长期多配高波低流)        | r10 / SPEC.4.19–4.20                                    | 同上                                         |
| 域内增强现行模型与头部基金 | 18 个投资域的现行模型 (风格增强全 A 选因子、残差增强域内选、偏科域只做保留的风格); 与头部基金对比       | r26–r27 / SPEC.4.51–4.52                                | 加: 标准因子的 raw score (因子月末排序)、基金净值与持仓 matrix |
| 指数增强          | 中证 1000 持仓法配比通过验收; 沪深 300 / 中证 800 / 中证 500 的个股约束优化未通过, 持续跟踪 | r30–r31 / SPEC.4.57、4.61                                | 加: 指数官方成份权重、全收益指数                          |

需要抽成独立代码的处理 (现在散在研究的 `exploration/` 里): 风格面板与五风格打分 (`style_index_monitor` 的定版部分)、因子月末排序 (`r12a_factor_monthend_cache.py` / `live_factor_cache.py`)、选因子与合成 (`enh_lib.py` / `r17_sel.a7_pure`)、投资域与域内模型 (`domain_lib.build_domain_v2`)、组合回测 (`port_lib.Ctx.run`)、指数增强 (`r30_index_enhance.py` 的持仓法配比与约束优化)。预计要多个会话; 封板验收以 R30 / R31 报告与 SPEC.4.52 的数字为准。

## 13. 例外: 全局研究过程看板 (用户 2026-12-02 裁定)

研究跟踪类 frame (§1–§12) 只放单个研究的定版结论; **研究过程看板**是另一类 frame, 用来防止研究走远、偏离初心, 规则与 §1、§3、§4 有三处不同:

|    | 研究跟踪类 (§1–§12)                 | 研究过程看板 (本节)                                                                                     |           |
| -- | ------------------------------ | ----------------------------------------------------------------------------------------------- | --------- |
| 范围 | 一个研究                           | **跨全部研究** (factor + strategy)                                                                   |           |
| 内容 | 只放定版确定性结论                      | **专门展示探索过程**: 每次试验 (r\[N] 与 r\[N\]\[X]) 的出发点、改动、判定、结论, 包括被否定的方案                                 |           |
| 输入 | matrix / cache / standard 产物   | **统一状态库** (`research_ledger` 汇总表; 事实源是各研究的 `EVOLUTION.jsonl`, 规范见 [[quant_core/evolution/README | 研究试验记录]]) |
| 封板 | 对研究数字对账后封板, 升主版本               | 无封板验收 (实时视图); frame_version 只随页面与展示口径变                                                          |           |
| 路径 | `frame/<module>/<author>/…` 镜像 | `frame/<name>/` 顶层                                                                              |           |

不变的: 每个 frame 一个独立微服务 (自带 package.json / 页面 / dist / assets)、只读服务、计算只走 `npm run update` / `schedule`、不引 npm 依赖、不依赖 CDN、亮暗两套主题、用语用中文业务含义。

已落地: `frame/research_evolution/` (端口 8800)。本 frame 的选择 (只对本 frame 生效, 不替研究跟踪类 frame 决定 §11): 定时由自己的常驻进程负责 (`npm run schedule`, 每 10 分钟); 图表不引外部库, 用原生 SVG 自绘; 推送为空。
