# quant_core/experience — 经验管理公共工具箱

提供经验库的存储、检索、引用记录等核心 API。经验池按研究管线隔离, 而不是按 factor/strategy 这样的宽域隔离。

## 模块结构

| 文件 | 类 | 职责 |
|---|---|---|
| `store.py` | `ExperienceStore` | 经验库目录结构管理 + 读写封装 |
| `retriever.py` | `ExperienceRetriever` | main agent 直接检索 (替代旧版 subagent) |
| `citation.py` | `CitationLogger` | 引用记录 (append-only citations.jsonl) |

## 使用

```python
from quant_core.experience import ExperienceStore, ExperienceRetriever, CitationLogger

store = ExperienceStore(pipeline="auto-factor-replicate")
store.ensure_structure(user="panyue")

retriever = ExperienceRetriever(store)
matches = retriever.retrieve(user="panyue", phase="spec", concern="PIT 前视偏差 财务数据")

logger = CitationLogger(pipeline="auto-factor-replicate")
logger.cite(entry_file="pit_panel.md", tag="PIT面板", factor_name="my_factor", phase="spec", user="panyue")
```

## 数据路径

默认 `.data/experience/{pipeline}/{user}/`, 从项目根目录自动派生。

旧参数 `domain="factor"` / `domain="strategy"` 仍可用, 但只作为兼容映射:

| domain | pipeline |
|---|---|
| `factor` | `auto-factor-replicate` |
| `strategy` | `auto-strategy-replicate` |
| `model` | `auto-model` |
| `core` | `auto-quant-core` |

新 auto-factor-* / auto-strategy-* 管线必须显式传 `pipeline`。

## 上游调用方

- `agent/skills/factor/spec/` — §1.4 历史经验检索
- `agent/skills/factor/construct/` — §4.5 CP 失败经验辅助
- `agent/skills/factor/align/` — §6 经验启示检索
- `agent/skills/factor/experience/` — 经验沉淀与审计
