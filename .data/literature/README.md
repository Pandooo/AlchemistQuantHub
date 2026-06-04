# .data/literature — 文献数据

> 导航: [[MOC|← 数据总览]]

文献库的数据目录, 与 `raw/` `matrix/` `cache/` `experience/` `web_cache/` 平级。代码包在 `agent/skills/shared/literature/` (跨 skill 复用), 由 `auto_literature` 插件 + `literature_screen` / `literature_review` skill 使用。

## 目录结构

```
.data/literature/
├── README.md               本文档
├── config.yaml             # 筛选规则 (类别白名单 / 页数阈值 / 关键词排除)
├── catalog/                # 上游清单数据
│   ├── gangtise/
│   │   └── 2026.parquet    # gangtise 报告元数据 (broker_name / security_codes / tags / category 等)
│   └── manual/
│       ├── index.csv       # 手动维护的报告清单 (含 strategy_type / data_tags / linked_strategy / status)
│       └── index.csv.bak   # enrich 自动备份
├── docs/                   # 文献全文缓存
│   ├── gangtise/{doc_id}.md    # gangtise 正文 (markdown, agent 下载)
│   └── manual/<file_path>.pdf  # manual 正文 (PDF, 用户手工放入)
├── pools/                  # 三池状态 (从事件日志可重建)
│   ├── triage.parquet      # 初检池 (status: pending/reading)
│   ├── research.parquet    # 研究池 (只存"是否值得研究"的候选, 不存研究状态)
│   └── discard.parquet     # 废弃池 (含 discard_phase: screen/review/manual)
└── events/                 # 事件日志 (append-only, 多人并发安全)
    └── {YYYYMMDD}_{user}_{action}.jsonl
```

## 事件日志格式

每个事件为一行 JSON:

```json
{"timestamp": "2026-04-05T12:00:00", "user": "panyue", "action": "screen", "doc_id": "xxx", "target_pool": "triage", "reason": "..."}
```

事件日志是 append-only 的, 支持多人并发写入。pools/ 下的 parquet 是从事件聚合的快照, 可随时重建。

## 来源约定

- **gangtise**: 上游 catalog 通过年份分文件 (例如 `2026.parquet`), agent 通过 client 自动下载 markdown 正文到 `docs/gangtise/`
- **manual**: 用户手工把 PDF 放在 `docs/manual/<相对路径>.pdf`, 同时在 `catalog/manual/index.csv` 登记元数据 (doc_id / title / institution / publish_date / tags 等); 可跑 `enrich.py` 一次性补全字段

## 与 skill 的关系

| 操作 | skill / 入口 | 触发命令 |
|---|---|---|
| 状态仪表盘 | plugin 入口 | `/literature` 或 `/literature status` |
| 拉新增清单 + 规则筛选 | `literature_screen` | `/literature screen` |
| 粗读 + 推荐入研究池 | `literature_review` | `/literature review` |
| 字段补全 | `enrich` (一次性脚本) | `.venv/bin/python3 -m agent.skills.shared.literature.catalog.enrich` |

## 路径解析约定

代码 `agent/skills/shared/literature/pool_manager.py` 通过 `Path(__file__).parents[4]` 定位项目根, 然后拼 `.data/literature/`。**改动 skill 目录层级时务必同步调整 parents 索引**。

## 与 P3 三层数据规范的关系

文献数据**不属于** P3 三层 (raw / matrix / cache):
- raw 必须经 adapter 转 matrix 才能消费
- 文献是文本 / PDF, 由 LLM 直接消费 (粗读评估), 没有 matrix 形态

因此独立成顶层目录, 与 `experience/` `web_cache/` 同级。

## OSS 同步

按 `feedback_oss_defer` 备忘, AQH 当前**未启用** OSS 同步 (推迟到完整本地交付后再做)。pool_manager 的写操作不会触发 sync_push。
