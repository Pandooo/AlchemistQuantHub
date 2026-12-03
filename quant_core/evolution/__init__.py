"""quant_core.evolution — 研究试验记录 (研究进化树).

每个研究目录一个只追加的事件日志 ``EVOLUTION.jsonl`` 记录: 初心 → 每次试验 (节点) 的
出发点 / 动机 / 改动 / 口径 / 指标 / 判定 / 结论 → 目标变更 → 主线。
状态库 (StateIndex) 扫描汇总为跨项目总表, 研究过程看板 frame 读状态库展示。
规范见 quant_core/evolution/README.md。
"""

from quant_core.evolution.analysis import (
    STREAK_HINT, USER_GAP_HINT, analyze, analyze_project, ancestors, board_payload,
    path_to, project_summary, render_node, render_path, render_tree,
    rounds_dirs_without_nodes,
)
from quant_core.evolution.ledger import (
    ACTORS, KINDS, LEDGER_FILENAME, ORIGIN_ID, STATUSES, VERDICTS,
    LedgerError, LedgerState, append_events, apply_event, discover_ledgers,
    ledger_path, load_ledger, make_event, read_events, read_manifest, reduce_events,
    resolve_project,
)

__all__ = [
    "ACTORS", "KINDS", "LEDGER_FILENAME", "ORIGIN_ID", "STATUSES", "VERDICTS",
    "STREAK_HINT", "USER_GAP_HINT",
    "LedgerError", "LedgerState",
    "append_events", "apply_event", "discover_ledgers", "ledger_path", "load_ledger",
    "make_event", "read_events", "read_manifest", "reduce_events", "resolve_project",
    "analyze", "analyze_project", "ancestors", "board_payload", "path_to",
    "project_summary", "render_node", "render_path", "render_tree",
    "rounds_dirs_without_nodes",
]
