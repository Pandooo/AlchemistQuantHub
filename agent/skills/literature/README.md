# Agent skills: literature

## 用途

文献运维 domain — 跨 plugin 复用的文献池治理逻辑 + 两个具体 skill。所有"文献接入 / 筛选 / 粗读 / 入研究池"工作走本 domain。

挂载在 [auto-literature](../../plugins/common/auto-literature/) plugin 下；factor / strategy SPEC skill 也会调本 domain 的共享 lib 反查文献溯源。

## 内容清单

```
agent/skills/literature/
├── README.md                 本文档
├── literature/               共享 Python lib (不是 skill, 不含 SKILL.md)
│   ├── __init__.py           导出 PoolManager / UnifiedCatalog
│   ├── pool_manager.py       triage / research / discard 三池管理
│   ├── catalog/              清单聚合与字段补全
│   │   ├── enrich.py
│   │   └── unified_view.py
│   └── README.md             lib 使用说明
├── literature-screen/        skill: 清单筛选 (forward)
│   └── SKILL.md
├── literature-review/        skill: 粗读评估 (forward)
│   └── SKILL.md
└── literature-arxiv/         skill: arXiv 检索接入 (forward)
    ├── SKILL.md
    └── scripts/arxiv_client.py
```

## skill 清单

| skill | 阶段 | 用途 | 入口 |
|-------|------|------|------|
| `literature-screen` | forward | 从数据源拉清单，按规则筛选 → triage 池 / discard 池 | `/auto-literature:literature-screen` |
| `literature-review` | forward | 从 triage 池取报告，下载正文 + 粗读评估 → research 池 / discard 池 | `/auto-literature:literature-review` |
| `literature-arxiv` | forward | arXiv 检索/查看/下载，作为第三个清单来源 → catalog/arxiv + triage 池 | `/auto-literature:literature-arxiv` |

## 共享 Python lib

`agent/skills/literature/literature/` 是供 skill 内部 + 其他 plugin 复用的 Python 包，**不是 skill**（无 SKILL.md，目录含 `__init__.py`，audit `check_skills` 会自动跳过）。

主要导出（详见 [lib README](literature/README.md)）：

```python
from agent.skills.literature.literature import PoolManager, UnifiedCatalog
```

- `PoolManager`：triage / research / discard 三池状态机 + 文件落地
- `UnifiedCatalog`：跨数据源 (gangtise / manual / ...) 的清单聚合视图

## 数据与代码分离

- **代码**：本目录 (`agent/skills/literature/`)
- **数据**：`.data/literature/`（triage / research / discard 三池 + `config.yaml` + 索引）

## 三步飞轮归类

本 domain 只覆盖 forward 阶段（清单筛选 + 粗读评估）。下游 align / backward 落在 factor / strategy 模块（文献最终用于 factor/strategy 研究复现，由各自的 spec / align / experience 闭环承接）。

## domain 命名沿革

本 domain 在 M2 早期叫 `shared`，定位为"跨 skill 共享逻辑"。2026-05-25 重命名为 `literature` — 实际只放了 literature 相关内容，旧名误导。其他真正跨域共享代码已下沉到 `quant_core/` 或各业务 plugin 内部 `scripts/`。
