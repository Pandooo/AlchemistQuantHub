"""quant_core.evolution.analysis — 试验树的确定性分析: 主线、层级、防偏离提示、文本渲染、看板数据.

防偏离只做软提示 (用户 2026-12-02 裁定): 提示写进命令行输出与看板, 不阻断推进。
提示规则 (阈值为模块常量, 改阈值属于本模块的行为变更):
    - 同一分支连续 STREAK_HINT 个已判定试验未被采纳 (中止且无判定的不计入)
    - 距最近一次用户拍板已隔 USER_GAP_HINT 层
    - 口径与出发节点不同 (指标不可直接比)
    - 已完成但未判定
    - 目标已变更 (项目级)
    - 轮次目录没有对应节点 (项目级)
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from quant_core.evolution.ledger import (
    KINDS, ORIGIN_ID, STATUSES, VERDICTS, LedgerState, read_manifest,
)

STREAK_HINT = 3
USER_GAP_HINT = 4
_NOT_ADOPTED = frozenset({"rejected", "neutral", "inconclusive"})
# rounds/ 下不是试验的目录
_ROUND_DIR_IGNORE = frozenset({"latest", "report", "reports", "_archive", "archive", "tmp", "inputs"})


def primary_parent(node: dict[str, Any]) -> str:
    ps = node.get("parents") or [ORIGIN_ID]
    return ps[0]


def path_to(state: LedgerState, node_id: str) -> list[str]:
    """沿第一出发节点回溯到初心的路径 (不含 origin), 从早到晚。"""
    out: list[str] = []
    cur = node_id
    seen: set[str] = set()
    while cur and cur != ORIGIN_ID and cur in state.nodes and cur not in seen:
        out.append(cur)
        seen.add(cur)
        cur = primary_parent(state.nodes[cur])
    return list(reversed(out))


def ancestors(state: LedgerState, node_id: str) -> set[str]:
    """全部祖先 (沿所有出发节点), 含自身。"""
    out: set[str] = set()
    stack = [node_id]
    while stack:
        cur = stack.pop()
        if cur == ORIGIN_ID or cur in out or cur not in state.nodes:
            continue
        out.add(cur)
        stack.extend(state.nodes[cur].get("parents") or [])
    return out


def rounds_dirs_without_nodes(project_dir: str | Path, state: LedgerState) -> list[str]:
    """rounds/ 下有目录但没有任何节点认领 (节点编号或 dirs 字段) 的试验目录。"""
    rd = Path(project_dir) / "rounds"
    if not rd.is_dir():
        return []
    claimed: set[str] = set(state.nodes)
    for n in state.nodes.values():
        for d in n.get("dirs") or []:
            claimed.add(Path(str(d)).parts[0] if str(d) else d)
    out = []
    for d in sorted(rd.iterdir(), key=lambda p: p.name):
        if not d.is_dir() or d.is_symlink() or d.name.startswith(".") or d.name in _ROUND_DIR_IGNORE:
            continue
        if d.name not in claimed:
            out.append(d.name)
    return out


def analyze(state: LedgerState, project_dir: str | Path | None = None) -> dict[str, Any]:
    """逐节点派生字段 + 项目级提示。返回 {"nodes": {id: {...}}, "project_hints": [...], ...}。"""
    head = state.mainline_head
    mainline_set = ancestors(state, head) if head else set()
    info: dict[str, dict[str, Any]] = {}
    children: dict[str, list[str]] = {ORIGIN_ID: []}
    for nid in state.nodes:
        children.setdefault(nid, [])

    for nid, nd in state.nodes.items():  # 登记顺序即拓扑序 (出发节点必须先登记)
        pp = primary_parent(nd)
        children.setdefault(pp, []).append(nid)
        pinfo = info.get(pp, {"depth": 0, "streak": 0, "user_gap": 0, "caliber": None})
        depth = pinfo["depth"] + 1
        verdict = nd.get("verdict")
        status = nd.get("status")
        if verdict == "adopted":
            streak = 0
        elif status in ("done", "aborted") and verdict in _NOT_ADOPTED:
            # 中止且无判定 (如用户改方案停掉) 没有结果, 不计入也不清零 (用户 2026-12-02 裁定);
            # 因效果差提前停的试验应带判定, 照常计入
            streak = pinfo["streak"] + 1
        else:
            streak = pinfo["streak"]
        user_gap = 0 if nd.get("decided_by") == "user" else pinfo["user_gap"] + 1
        hints: list[str] = []
        if streak >= STREAK_HINT:
            hints.append(f"同一分支已连续 {streak} 个试验未被采纳")
        if user_gap >= USER_GAP_HINT:
            hints.append(f"距最近一次用户拍板已隔 {user_gap} 层")
        cal, pcal = nd.get("caliber"), pinfo.get("caliber")
        if cal and pcal and cal != pcal:
            hints.append(f"口径与出发节点不同 ({pcal} → {cal}), 指标不可直接比")
        if status == "done" and not verdict:
            hints.append("已完成但未判定")
        info[nid] = {
            "depth": depth, "streak": streak, "user_gap": user_gap, "caliber": cal,
            "primary_parent": pp, "extra_parents": (nd.get("parents") or [])[1:],
            "on_mainline": nid in mainline_set, "is_mainline_head": nid == head,
            "hints": hints,
        }
    for nid, ch in children.items():
        if nid in info:
            info[nid]["children"] = ch

    project_hints: list[str] = []
    goal_changes = max(len(state.goals) - 1, 0)
    if goal_changes:
        project_hints.append(f"目标已变更 {goal_changes} 次, 现目标与初心不同")
    if state.nodes and not head:
        project_hints.append("尚未设定主线")
    missing: list[str] = []
    if project_dir is not None:
        missing = rounds_dirs_without_nodes(project_dir, state)
        if missing:
            project_hints.append(f"{len(missing)} 个轮次目录没有对应节点")
    if state.skipped_lines:
        project_hints.append(f"最后 {state.skipped_lines} 行不完整 (可能正在写入)")
    return {
        "nodes": info,
        "roots": children.get(ORIGIN_ID, []),
        "mainline_path": path_to(state, head) if head else [],
        "goal_changes": goal_changes,
        "dirs_without_nodes": missing,
        "project_hints": project_hints,
        "node_hint_count": sum(1 for v in info.values() if v["hints"]),
    }


# ── 文本渲染 ───────────────────────────────────────────────────────────────


def _short(text: Any, n: int = 60) -> str:
    s = " ".join(str(text or "").split())
    return s if len(s) <= n else s[: n - 1] + "…"


def _tag(nd: dict[str, Any]) -> str:
    parts = [KINDS.get(nd.get("kind"), nd.get("kind") or "?")]
    if nd.get("verdict"):
        parts.append(VERDICTS.get(nd["verdict"], nd["verdict"]))
    else:
        parts.append(STATUSES.get(nd.get("status"), nd.get("status") or "?"))
    return "·".join(parts)


def render_header(state: LedgerState, an: dict[str, Any]) -> list[str]:
    o = state.origin or {}
    lines = [f"研究: {state.project}"]
    lines.append(f"初心: {_short(o.get('question'), 120)}")
    g0 = state.goals[0] if state.goals else {}
    g = state.current_goal or {}
    lines.append(f"初始目标: {_short(g0.get('goal'), 120)}")
    if an["goal_changes"]:
        lines.append(f"现目标 (已变更 {an['goal_changes']} 次): {_short(g.get('goal'), 120)}")
    if an["mainline_path"]:
        lines.append("主线: " + " → ".join(an["mainline_path"]))
    for h in an["project_hints"]:
        lines.append(f"  ⚠ {h}")
    return lines


def render_tree(state: LedgerState, an: dict[str, Any], *, conclusions: bool = True) -> str:
    lines = render_header(state, an)
    lines.append("origin (初心)")
    info = an["nodes"]

    def walk(nid: str, prefix: str, last: bool) -> None:
        nd = state.nodes[nid]
        meta = info[nid]
        mark = "★" if meta["is_mainline_head"] else ("◆" if meta["on_mainline"] else "")
        extra = f" (另源自 {', '.join(meta['extra_parents'])})" if meta["extra_parents"] else ""
        txt = f"{nid}{mark} [{_tag(nd)}] {_short(nd.get('title'), 40)}{extra}"
        if conclusions and nd.get("conclusion"):
            txt += f" — {_short(nd['conclusion'], 70)}"
        if meta["hints"]:
            txt += "  ⚠ " + "; ".join(meta["hints"])
        lines.append(prefix + ("└─ " if last else "├─ ") + txt)
        ch = meta.get("children") or []
        for i, c in enumerate(ch):
            walk(c, prefix + ("   " if last else "│  "), i == len(ch) - 1)

    roots = an["roots"]
    for i, r in enumerate(roots):
        walk(r, "", i == len(roots) - 1)
    lines.append("")
    lines.append("★ 主线末端  ◆ 主线上  ⚠ 防偏离提示 (软提示, 不阻断)")
    return "\n".join(lines)


def render_path(state: LedgerState, an: dict[str, Any], node_id: str) -> str:
    """从初心到某节点的路径 (登记新试验时打印, 提醒初心与走过的路)。"""
    lines = render_header(state, an)
    lines.append("从初心到出发节点:")
    for nid in path_to(state, node_id):
        nd = state.nodes[nid]
        lines.append(f"  {nid} [{_tag(nd)}] {_short(nd.get('title'), 40)}"
                     + (f" — {_short(nd.get('conclusion'), 80)}" if nd.get("conclusion") else ""))
    return "\n".join(lines)


def render_node(state: LedgerState, an: dict[str, Any], node_id: str) -> str:
    nd = state.nodes[node_id]
    meta = an["nodes"][node_id]
    rows = [
        ("编号", node_id), ("标题", nd.get("title")), ("类型", _tag(nd)),
        ("出发节点", ", ".join(nd.get("parents") or [])),
        ("动机", nd.get("motive")), ("动机来源", ", ".join(nd.get("motive_from") or [])),
        ("改动", nd.get("change")), ("口径", nd.get("caliber")), ("批次", nd.get("batch")),
        ("指标", ", ".join(f"{k}={v}" for k, v in (nd.get("metrics") or {}).items())),
        ("相对" + (nd.get("delta_ref") or primary_parent(nd)),
         ", ".join(f"{k} {v.get('diff')}" + (f" (t={v['t']})" if v.get("t") is not None else "")
                   for k, v in (nd.get("delta") or {}).items())),
        ("结论", nd.get("conclusion")), ("SPEC", ", ".join(nd.get("spec") or [])),
        ("目录", ", ".join(nd.get("dirs") or [])), ("产物", ", ".join(nd.get("artifacts") or [])),
        ("拍板", nd.get("decided_by")), ("日期", nd.get("date")),
        ("层级", meta["depth"]), ("提示", "; ".join(meta["hints"])),
    ]
    return "\n".join(f"{k}: {v}" for k, v in rows if v not in (None, "", []))


# ── 看板数据 ───────────────────────────────────────────────────────────────


def project_summary(state: LedgerState, an: dict[str, Any], manifest: dict[str, Any] | None = None) -> dict[str, Any]:
    manifest = manifest or {}
    counts_v: dict[str, int] = {}
    counts_s: dict[str, int] = {}
    for nd in state.nodes.values():
        counts_s[nd.get("status") or "planned"] = counts_s.get(nd.get("status") or "planned", 0) + 1
        if nd.get("verdict"):
            counts_v[nd["verdict"]] = counts_v.get(nd["verdict"], 0) + 1
    from quant_core.runtime.paths import current_user
    parts = Path(state.project).parts
    return {
        "project": state.project,
        "domain": parts[0] if parts else "",
        "author": manifest.get("author") or manifest.get("user") or current_user() or "panyue",
        "name": parts[-1] if parts else "",
        "display_name": manifest.get("factor_name") or manifest.get("strategy_name") or manifest.get("name") or "",
        "entity_code": manifest.get("factor_code") or manifest.get("strategy_code") or "",
        "node_count": len(state.nodes),
        "open_count": counts_s.get("planned", 0) + counts_s.get("running", 0),
        "verdict_counts": counts_v,
        "status_counts": counts_s,
        "mainline_head": state.mainline_head,
        "goal_changes": an["goal_changes"],
        "hint_count": len(an["project_hints"]) + an["node_hint_count"],
        "last_event_at": state.last_ts,
    }


def board_payload(state: LedgerState, an: dict[str, Any], manifest: dict[str, Any] | None = None) -> dict[str, Any]:
    """单个研究的看板数据: 概要 + 初心/目标历史 + 节点 (含派生字段)。"""
    nodes = []
    for nid, nd in state.nodes.items():
        item = {k: v for k, v in nd.items() if k != "history"}
        item.update({f"_{k}": v for k, v in an["nodes"][nid].items()})
        nodes.append(item)
    return {
        "summary": project_summary(state, an, manifest),
        "origin": state.origin,
        "goals": state.goals,
        "mainline": state.mainline,
        "mainline_path": an["mainline_path"],
        "project_hints": an["project_hints"],
        "dirs_without_nodes": an["dirs_without_nodes"],
        "nodes": nodes,
    }


def analyze_project(project_dir: str | Path) -> tuple[LedgerState, dict[str, Any], dict[str, Any]]:
    from quant_core.evolution.ledger import load_ledger

    state = load_ledger(project_dir)
    return state, analyze(state, project_dir), read_manifest(project_dir)
