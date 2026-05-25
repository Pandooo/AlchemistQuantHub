# shared/literature — 文献库共享代码

跨 skill 复用的文献库 Python 模块。被 `literature-screen` / `literature-review` 与 `auto-literature` 插件调用, 也可直接被 web/agent 入口 import。

## 内容

```
literature/
├── __init__.py             # 暴露 PoolManager / UnifiedCatalog / CatalogEntry
├── pool_manager.py         # 三池 (triage/research/discard) 管理 + 文献↔策略关联
└── catalog/
    ├── __init__.py
    ├── unified_view.py     # gangtise (parquet) + manual (CSV) 跨来源统一视图
    └── enrich.py           # manual/index.csv 字段批量补全 (PDF metadata + 规则分类)
```

## 数据位置

代码读写的目标在 `.data/literature/` (顶层数据目录, 与 raw/matrix/cache 平级):

```
.data/literature/
├── config.yaml             # 筛选规则
├── catalog/{gangtise,manual}/  # 上游清单
├── docs/                   # 文献正文 (gangtise/*.md + manual/*.pdf)
├── pools/{triage,research,discard}.parquet  # 三池快照
└── events/*.jsonl          # 事件日志 (append-only)
```

## 调用约定

```python
from agent.skills.literature.literature import PoolManager, UnifiedCatalog

pm = PoolManager()
pm.add_to_triage(doc_id="...", source="...", title="...")

cat = UnifiedCatalog()
entries = cat.list_all(source="gangtise", date_start="20260101")
```

## 设计要点

- **代码/数据分离**: 代码在 `agent/skills/literature/`, 数据在 `.data/literature/`
- **路径解析**: `pool_manager._PROJECT_ROOT = parents[4]` (skills/shared/literature → AQH 项目根)
- **`unified_view._PROJECT_ROOT = parents[5]` (因多了 catalog 一层)
- **零 OSS 依赖**: 与 AAQ 不同, AQH 当前未启用 OSS 同步, write 操作不再触发 sync_push (按 `feedback_oss_defer` 备忘)
- **research 池只存候选**: 不再含 `linked_research` / `worker_assigned` 状态字段, 也不再提供 `link_research` / `assign_worker` / `link_strategy` 等状态变更方法; 研究是否真正发生由 `factor/research/<n>` 或 `strategy/research/<n>` 目录的存在性反映, 不在池内冗余

## 运行 enrich (一次性)

```bash
.venv/bin/python3 -m agent.skills.literature.literature.catalog.enrich --dry-run
```

需要系统装好 `pdfinfo` / `pdftotext` (poppler)。

## 上游 / 下游

- 上游: 上游清单 (gangtise parquet / manual CSV) + 文献正文 (docs/)
- 下游: `auto-literature:literature-screen` / `auto-literature:literature-review` skill 调用; web 文献库页面 API; agent 自动判断
