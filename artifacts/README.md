# ⑤ Artifacts 模块 (`artifacts/`) —— 轻量微服务可视化产物中心

> 原 `frame/` 模块升级演进 (2026-12-09)：卸载重型 Web 平台后，所有可视化输出（全局看板、研究定版跟踪页、因子/策略评估报告、专题分析报告）统一收口到 `artifacts/`，按**门类 + 名称 + 版本**组织，并由根目录路由微服务 (`artifacts/server.mjs`) 统一提供检索与 redirect。

---

## 1. 定位

| 维度 | `artifacts/` | `standard` (数据池 code 域) |
|---|---|---|
| 服务对象 | 研究者与团队浏览的可视化输出（看板 / 跟踪页 / 评估报告） | 可复用的因子 / 策略计算代码 |
| 运行形态 | 根目录单进程路由微服务 (`:8800`, 纯 Node 内置模块，零 npm 依赖) + 可选独立子微服务 | 被 `quant_core` runner 调用 |
| 管理方式 | 按门类 (`category`) + 名称 (`name`) + 版本 (`version`) 目录隔离，每个版本自带 `artifact.json` | 语义化版本包 |
| 数据边界 | 只读数据层 (`matrix` / `cache` / `standard` / `state_index`)，不直接读 `raw`，不调用 LLM (P1/P3) | 同左 |

---

## 2. 目录结构与门类规范

```text
artifacts/
├── README.md                                  本规范
├── package.json                               路由微服务启动入口 (npm start)
├── server.mjs                                 根目录路由微服务 (默认 127.0.0.1:8800)
├── <category>/
│   └── <name>/
│       └── <version>/
│           ├── artifact.json                  必填元数据 (路由服务自动扫描发现)
│           ├── index.html (或 <entry>.html)   入口页面
│           ├── data/ / store/ / assets/       静态数据与资源 (可选)
│           ├── pipeline/                      (仅 service/tracking 型) standalone 更新脚本
│           └── dist/                          (仅 service 型) 子微服务运行脚本
```

### 标准门类 (`category`)

| 门类 | 含义 | 示例 |
|---|---|---|
| `board` | 全局过程看板 / 跨项目追踪视图 | `board/research_evolution/v1.0.0/` |
| `factor` | 因子研究看板、回测报告、诊断与审计页 | `factor/tonglian_factors/r6/`、`factor/prism_vq_research/v1/` |
| `strategy` | 策略研究看板、验证报告、跟踪页 | `strategy/macro_style_framework/dashboard/`、`strategy/lhb_branch_follow/r4/` |
| `report` | 专题综述、跨研究周报/评审报告、架构方案 | `report/dl_factor_review/v1/`、`report/aqh_xrq_fusion/v1/` |

### 版本命名约定 (`version`)

- 语义化版本：`v1.0.0`、`v1.1.0`（适用于定版看板、封板跟踪页）
- 研究轮次版本：`r3`、`r4`、`r5`、`r6`（适用于按研究轮次演进的报告/看板）
- 专题多视图/快照：`v1`、`v2` 或具名视图版本（如 `dashboard`、`fund_dashboard`、`report`、`c4`、`c5`）
- 路由默认按版本号排序选择**最新版**（可在 `artifact.json` 显式设 `"latest": true` 指定默认版本）。

---

## 3. 元数据契约 (`artifact.json`)

每个版本目录必须包含 `artifact.json`，路由微服务启动或收到请求时自动热扫描发现，无需手动注册：

```json
{
  "id": "tonglian_factors",
  "category": "factor",
  "name": "tonglian_factors",
  "version": "r6",
  "title": "通联因子研究看板 (R6)",
  "kind": "static",
  "entry": "index.html",
  "description": "通联因子 R6 轮次研究与回测结果看板",
  "source": "factor/panyue/tonglian_factors/rounds/r6/dashboard",
  "tags": ["factor", "dashboard", "tonglian"],
  "updated_at": "2026-11-28"
}
```

- `kind`:
  - `"static"`：静态 HTML 或带 `data/`/`store/` 的多文件静态看板，直接由根路由微服务在 `/a/<category>/<name>/<version>/<entry>` 托管。
  - `"service"`：自带独立 Node 微服务与 `pipeline/update.py` 的动态看板（如 `board/research_evolution/v1.0.0`），可配置 `"service": {"host": "127.0.0.1", "port": 8801}`；当子微服务在线时 `/go/...` 优先 redirect 到子微服务，子微服务未启动时自动降级到根路由静态托管 `/a/...`（保证始终可访问）。

---

## 4. 根目录路由微服务 (`artifacts/server.mjs`)

### 启动方式

```bash
bin/start.sh artifacts          # 推荐统一入口 (默认 http://127.0.0.1:8800)
# 或
cd artifacts && npm start
# 自定义端口
PORT=8800 node artifacts/server.mjs
```

### 路由端点

| 路由 | 方法 | 作用 |
|---|---|---|
| `/` | GET | 可视化索引门户：按门类分组展示全部 artifacts，支持关键词检索、门类筛选、版本切换与一键跳转 |
| `/api/artifacts` | GET | JSON 查询接口，支持 `?category=`、`?name=`、`?q=`、`?tag=` 过滤，返回全量或匹配列表（含分组与最新版本） |
| `/api/resolve` | GET | 解析目标 URL（`?category=&name=&version=` 或 `?q=`），返回 JSON 定位结果 |
| `/go/<category>/<name>` | GET | 302 Redirect 到该 artifact 的**最新版本**（支持 `?prefer=service\|static`） |
| `/go/<category>/<name>/<version>` | GET | 302 Redirect 到指定版本（支持 `?file=<subpage.html>`） |
| `/a/<category>/<name>/<version>/...` | GET | 静态资源托管（支持相对路径 `data/`、`assets/`、`dist/` 等完整加载） |
| `/health` | GET | 健康检查（返回已索引门类数、artifact 数与版本数） |

---

## 5. 入库与治理规则

1. **禁止入库临时草稿**：`_preview_*` 临时预览页、`*_template.html` 模板文件、原始抓取网页语料（如 `corpus_enrichments`）不得放进 `artifacts/`。
2. **动态看板数据不入 git**：`artifacts/**/assets/data/` 与 `artifacts/**/.runtime/` 已由 `.gitignore` 排除；`artifacts/**/dist/` 运行脚本与本地库副本随 git 保留。
3. **不依赖外网 CDN**：新建页面尽量使用原生 SVG 或本地静态库副本，保证离线可用。
4. **中文业务语言**：标题、描述与展示文本统一使用中文业务语义。
