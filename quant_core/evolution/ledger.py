"""quant_core.evolution.ledger — 研究试验记录的事实源: 每个研究目录一个只追加的事件日志.

文件: ``<研究目录>/EVOLUTION.jsonl`` (随 git, 与研究同命名空间)。每行一个事件:

    {"v": 1, "ts": "2026-12-02T10:00:00+08:00", "op": "node", "by": "agent", "data": {...}}

事件类型 (op):
    origin    初心: 研究问题 / 目标 / 目标指标 / 标杆 / 不变约束 / 核心指标定义 (第一条必须是它)
    node      登记一个试验 (节点), 必须指明从哪个节点出发 (parents, 根节点写 "origin")
    update    更新节点: 状态 / 判定 / 指标 / 结论 / 产物 (列表字段追加去重, 字典字段合并)
    goal      目标变更 (单独留痕, 看板据此显示「现在的目标与初心不同」)
    mainline  设定当前主线的末端节点 (主线 = 它与它的全部祖先)

写入只走 :func:`append_events` (文件锁 + 写前校验, 一批事件要么全写要么全不写),
多个会话同时跑同一研究时不会互相覆盖。状态由事件按顺序归约得到 (:func:`reduce_events`)。
"""

from __future__ import annotations

import copy
import fcntl
import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

_PROJECT_ROOT = Path(__file__).resolve().parents[2]

LEDGER_FILENAME = "EVOLUTION.jsonl"
SCHEMA_VERSION = 1
ORIGIN_ID = "origin"

# 枚举: 代码值 → 中文显示名
KINDS: dict[str, str] = {
    "replicate": "起点复现",
    "improve": "改进",
    "ablation": "消融",
    "control": "对照",
    "diagnosis": "诊断",
    "extend": "扩展",
    "merge": "合并",
}
STATUSES: dict[str, str] = {
    "planned": "已登记",
    "running": "进行中",
    "done": "完成",
    "aborted": "中止",
}
VERDICTS: dict[str, str] = {
    "adopted": "采纳",
    "rejected": "判负",
    "neutral": "无差别",
    "inconclusive": "待定",
    "info": "提供信息",
}
ACTORS: dict[str, str] = {"user": "用户", "agent": "agent"}
OPS: tuple[str, ...] = ("origin", "node", "update", "goal", "mainline")

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,79}$")

ORIGIN_FIELDS = frozenset({
    "question", "goal", "targets", "benchmarks", "constraints", "metrics",
    "primary_metric", "source", "started",
})
NODE_FIELDS = frozenset({
    "id", "title", "parents", "kind", "motive", "motive_from", "change", "caliber",
    "dirs", "spec", "batch", "status", "verdict", "metrics", "delta", "delta_ref",
    "conclusion", "artifacts", "decided_by", "date", "tags", "notes",
})
_LIST_FIELDS = frozenset({"parents", "motive_from", "dirs", "spec", "artifacts", "tags", "notes"})
_LIST_APPEND_ON_UPDATE = frozenset({"motive_from", "dirs", "spec", "artifacts", "tags", "notes"})
_DICT_MERGE_ON_UPDATE = frozenset({"metrics", "delta"})


class LedgerError(ValueError):
    """试验记录事件不合法 (写入前校验失败)。"""


@dataclass
class LedgerState:
    """事件归约后的研究试验状态。"""

    project: str
    origin: dict[str, Any] | None = None
    goals: list[dict[str, Any]] = field(default_factory=list)
    nodes: dict[str, dict[str, Any]] = field(default_factory=dict)
    mainline: list[dict[str, Any]] = field(default_factory=list)
    events: int = 0
    first_ts: str | None = None
    last_ts: str | None = None
    skipped_lines: int = 0

    @property
    def mainline_head(self) -> str | None:
        return self.mainline[-1]["id"] if self.mainline else None

    @property
    def current_goal(self) -> dict[str, Any] | None:
        return self.goals[-1] if self.goals else None

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "project": self.project,
            "origin": self.origin,
            "goals": self.goals,
            "nodes": list(self.nodes.values()),
            "mainline": self.mainline,
            "mainline_head": self.mainline_head,
            "events": self.events,
            "first_ts": self.first_ts,
            "last_ts": self.last_ts,
            "skipped_lines": self.skipped_lines,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "LedgerState":
        st = cls(project=data.get("project", ""))
        st.origin = data.get("origin")
        st.goals = list(data.get("goals") or [])
        st.nodes = {n["id"]: n for n in data.get("nodes") or []}
        st.mainline = list(data.get("mainline") or [])
        st.events = int(data.get("events") or 0)
        st.first_ts = data.get("first_ts")
        st.last_ts = data.get("last_ts")
        st.skipped_lines = int(data.get("skipped_lines") or 0)
        return st


# ── 路径 / 发现 ─────────────────────────────────────────────────────────────


def project_rel(project_dir: str | Path) -> str:
    p = Path(project_dir).resolve()
    try:
        return str(p.relative_to(_PROJECT_ROOT.resolve()))
    except ValueError:
        return str(p)


def ledger_path(project_dir: str | Path) -> Path:
    return Path(project_dir) / LEDGER_FILENAME


def _research_dirs(root: Path) -> list[Path]:
    """研究目录 = 含 manifest.json 的 factor/<author>/<name> 与 strategy/<author>/<cat>/<name>。"""
    out: list[Path] = []
    out.extend(p.parent for p in sorted((root / "factor").glob("*/*/manifest.json")))
    out.extend(p.parent for p in sorted((root / "strategy").glob("*/*/*/manifest.json")))
    return out


def resolve_project(ref: str | Path, root: Path | None = None) -> Path:
    """研究目录解析: 接受相对项目根的路径 (factor/panyue/x) 或研究名 (x)。"""
    root = root or _PROJECT_ROOT
    p = Path(ref)
    cand = p if p.is_absolute() else root / p
    if cand.is_dir() and ((cand / "manifest.json").exists() or ledger_path(cand).exists()):
        return cand
    name = p.name
    hits = [d for d in _research_dirs(root) if d.name == name]
    if len(hits) == 1:
        return hits[0]
    if not hits:
        raise LedgerError(f"找不到研究目录: {ref} (需为 factor/<author>/<name> 或 strategy/<author>/<cat>/<name>)")
    raise LedgerError(f"研究名 {ref} 有多个匹配, 请写全路径: " + ", ".join(project_rel(h) for h in hits))


def discover_ledgers(root: Path | None = None) -> list[Path]:
    """全部已有试验记录的研究目录。"""
    root = root or _PROJECT_ROOT
    out = [p.parent for p in sorted((root / "factor").glob(f"*/*/{LEDGER_FILENAME}"))]
    out += [p.parent for p in sorted((root / "strategy").glob(f"*/*/*/{LEDGER_FILENAME}"))]
    return out


def read_manifest(project_dir: str | Path) -> dict[str, Any]:
    mp = Path(project_dir) / "manifest.json"
    if not mp.exists():
        return {}
    try:
        return json.loads(mp.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


# ── 校验 + 归约 ─────────────────────────────────────────────────────────────


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _as_list(val: Any, fld: str) -> list[Any]:
    if val is None:
        return []
    if isinstance(val, (str, int, float)):
        return [val]
    if isinstance(val, (list, tuple)):
        return list(val)
    raise LedgerError(f"字段 {fld} 应为列表")


def _dedup_extend(base: list[Any], extra: Iterable[Any]) -> list[Any]:
    out = list(base)
    seen = {json.dumps(x, ensure_ascii=False, sort_keys=True) for x in out}
    for x in extra:
        k = json.dumps(x, ensure_ascii=False, sort_keys=True)
        if k not in seen:
            out.append(x)
            seen.add(k)
    return out


def _check_enum(val: Any, enum: dict[str, str], fld: str) -> None:
    if val is not None and val not in enum:
        raise LedgerError(f"字段 {fld}={val!r} 不合法, 可选: {', '.join(enum)}")


def _check_metrics(val: Any, fld: str) -> dict[str, Any]:
    if val is None:
        return {}
    if not isinstance(val, dict):
        raise LedgerError(f"字段 {fld} 应为 {{指标: 数值}} 字典")
    for k, v in val.items():
        if fld == "delta":
            if not isinstance(v, dict) or not set(v) <= {"diff", "t"}:
                raise LedgerError(f"delta.{k} 应为 {{diff, t}}")
            for sub in v.values():
                if sub is not None and not isinstance(sub, (int, float)):
                    raise LedgerError(f"delta.{k} 的 diff/t 应为数值")
        elif v is not None and not isinstance(v, (int, float, str)):
            raise LedgerError(f"metrics.{k} 应为数值")
    return dict(val)


def _normalize_node_fields(data: dict[str, Any], *, creating: bool) -> dict[str, Any]:
    unknown = set(data) - NODE_FIELDS
    if unknown:
        raise LedgerError(f"节点含未知字段: {sorted(unknown)}")
    out: dict[str, Any] = {}
    for k, v in data.items():
        if k in _LIST_FIELDS:
            out[k] = [str(x) if k != "notes" else x for x in _as_list(v, k)]
        elif k in ("metrics", "delta"):
            out[k] = _check_metrics(v, k)
        else:
            out[k] = v
    _check_enum(out.get("kind"), KINDS, "kind")
    _check_enum(out.get("status"), STATUSES, "status")
    _check_enum(out.get("verdict"), VERDICTS, "verdict")
    _check_enum(out.get("decided_by"), ACTORS, "decided_by")
    if creating:
        if not out.get("kind"):
            raise LedgerError("登记节点必须给出类型 kind")
        if not out.get("title"):
            raise LedgerError("登记节点必须给出标题 title")
    return out


def apply_event(state: LedgerState, ev: dict[str, Any]) -> None:
    """把一个事件应用到状态上 (原地修改); 不合法则抛 LedgerError 且不改状态。"""
    op = ev.get("op")
    if op not in OPS:
        raise LedgerError(f"未知事件类型 op={op!r}")
    by = ev.get("by")
    _check_enum(by, ACTORS, "by")
    data = ev.get("data")
    if not isinstance(data, dict):
        raise LedgerError("事件缺 data 字典")
    ts = ev.get("ts") or _now_iso()

    if op != "origin" and state.origin is None:
        raise LedgerError("第一条事件必须是 origin (初心)")

    if op == "origin":
        unknown = set(data) - ORIGIN_FIELDS
        if unknown:
            raise LedgerError(f"初心含未知字段: {sorted(unknown)}")
        if state.origin is None:
            if not data.get("question") or not data.get("goal"):
                raise LedgerError("初心必须写明研究问题 question 与目标 goal")
            state.origin = {**copy.deepcopy(data), "by": by, "ts": ts}
            state.goals.append({
                "goal": data.get("goal"), "targets": data.get("targets") or [],
                "reason": "初心", "by": by, "ts": ts,
            })
        else:
            if "goal" in data or "targets" in data:
                raise LedgerError("目标与目标指标的变更必须用 goal 事件单独留痕")
            state.origin.update(copy.deepcopy(data))
        pm = state.origin.get("primary_metric")
        defs = {m.get("key") for m in state.origin.get("metrics") or [] if isinstance(m, dict)}
        if pm and defs and pm not in defs:
            raise LedgerError(f"primary_metric={pm} 不在核心指标定义 metrics 中")

    elif op == "node":
        nd = _normalize_node_fields(data, creating=True)
        nid = nd.get("id")
        if not isinstance(nid, str) or not _ID_RE.match(nid) or nid == ORIGIN_ID:
            raise LedgerError(f"节点编号不合法: {nid!r} (字母数字开头, 可含 _ . -, 不可为 origin)")
        if nid in state.nodes:
            raise LedgerError(f"节点 {nid} 已存在 (更新请用 update)")
        parents = nd.get("parents") or [ORIGIN_ID]
        for p in parents:
            if p != ORIGIN_ID and p not in state.nodes:
                raise LedgerError(f"节点 {nid} 的出发节点 {p} 不存在 (须先登记)")
        for p in nd.get("motive_from") or []:
            if p != ORIGIN_ID and p not in state.nodes:
                raise LedgerError(f"节点 {nid} 的动机来源 {p} 不存在")
        nd["parents"] = parents
        nd.setdefault("status", "planned")
        nd.setdefault("decided_by", by or "agent")
        nd["created_ts"] = ts
        nd["updated_ts"] = ts
        nd["history"] = [{"ts": ts, "by": by, "op": "node"}]
        state.nodes[nid] = nd

    elif op == "update":
        nid = ev.get("id") or data.get("id")
        if nid not in state.nodes:
            raise LedgerError(f"更新的节点 {nid!r} 不存在")
        fields = {k: v for k, v in data.items() if k != "id"}
        if not fields:
            raise LedgerError("update 没有任何字段")
        nd_new = copy.deepcopy(state.nodes[nid])
        upd = _normalize_node_fields(fields, creating=False)
        if "parents" in upd:
            for p in upd["parents"]:
                if p == nid or (p != ORIGIN_ID and p not in state.nodes):
                    raise LedgerError(f"节点 {nid} 的出发节点 {p} 不合法")
                if p != ORIGIN_ID and _is_descendant(state, p, nid):
                    raise LedgerError(f"出发节点 {p} 是 {nid} 的后代, 会成环")
        for k, v in upd.items():
            if k in _LIST_APPEND_ON_UPDATE:
                nd_new[k] = _dedup_extend(nd_new.get(k) or [], v)
            elif k in _DICT_MERGE_ON_UPDATE:
                merged = dict(nd_new.get(k) or {})
                merged.update(v)
                nd_new[k] = merged
            else:
                nd_new[k] = v
        nd_new["updated_ts"] = ts
        nd_new.setdefault("history", []).append(
            {"ts": ts, "by": by, "op": "update", "fields": sorted(upd)}
        )
        state.nodes[nid] = nd_new

    elif op == "goal":
        if not data.get("goal") and not data.get("targets"):
            raise LedgerError("目标变更须给出新目标 goal 或新目标指标 targets")
        if not data.get("reason"):
            raise LedgerError("目标变更须写明原因 reason")
        prev = state.current_goal or {}
        state.goals.append({
            "goal": data.get("goal") or prev.get("goal"),
            "targets": data.get("targets") if data.get("targets") is not None else prev.get("targets", []),
            "reason": data["reason"], "by": by, "ts": ts,
            "at_node": data.get("at_node"),
        })

    elif op == "mainline":
        nid = data.get("id")
        if nid not in state.nodes:
            raise LedgerError(f"主线末端节点 {nid!r} 不存在")
        state.mainline.append({"id": nid, "reason": data.get("reason"), "by": by, "ts": ts})

    state.events += 1
    state.first_ts = state.first_ts or ts
    state.last_ts = ts


def _is_descendant(state: LedgerState, cand: str, ancestor: str) -> bool:
    """cand 是否是 ancestor 的后代 (沿 parents 回溯)。"""
    stack, seen = [cand], set()
    while stack:
        cur = stack.pop()
        if cur == ancestor:
            return True
        if cur in seen or cur == ORIGIN_ID:
            continue
        seen.add(cur)
        stack.extend(state.nodes.get(cur, {}).get("parents") or [])
    return False


def reduce_events(events: Iterable[dict[str, Any]], project: str = "") -> LedgerState:
    state = LedgerState(project=project)
    for ev in events:
        apply_event(state, ev)
    return state


def _parse_lines(text: str) -> tuple[list[dict[str, Any]], int]:
    """解析 jsonl; 只容忍最后一行不完整 (写入中途读到), 其余坏行报错。"""
    events: list[dict[str, Any]] = []
    lines = text.split("\n")
    skipped = 0
    for i, line in enumerate(lines):
        if not line.strip():
            continue
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError as exc:
            if i == len(lines) - 1:
                skipped += 1
                continue
            raise LedgerError(f"试验记录第 {i + 1} 行不是合法 JSON: {exc}") from exc
    return events, skipped


def load_ledger(project_dir: str | Path) -> LedgerState:
    """读取并归约一个研究的试验记录; 文件不存在返回空状态。"""
    project_dir = Path(project_dir)
    path = ledger_path(project_dir)
    rel = project_rel(project_dir)
    if not path.exists():
        return LedgerState(project=rel)
    events, skipped = _parse_lines(path.read_text(encoding="utf-8"))
    state = reduce_events(events, rel)
    state.skipped_lines = skipped
    return state


def read_events(project_dir: str | Path) -> list[dict[str, Any]]:
    path = ledger_path(project_dir)
    if not path.exists():
        return []
    return _parse_lines(path.read_text(encoding="utf-8"))[0]


def make_event(op: str, data: dict[str, Any], *, by: str = "agent",
               node_id: str | None = None, ts: str | None = None) -> dict[str, Any]:
    ev: dict[str, Any] = {"v": SCHEMA_VERSION, "ts": ts or _now_iso(), "op": op, "by": by}
    if node_id is not None:
        ev["id"] = node_id
    ev["data"] = data
    return ev


def append_events(project_dir: str | Path, events: list[dict[str, Any]]) -> LedgerState:
    """加文件锁 → 读全量归约 → 逐条校验 → 全部合法才追加写入。返回写入后的状态。"""
    project_dir = Path(project_dir)
    if not project_dir.is_dir():
        raise LedgerError(f"研究目录不存在: {project_dir}")
    if not events:
        raise LedgerError("没有要写入的事件")
    path = ledger_path(project_dir)
    rel = project_rel(project_dir)
    with open(path, "a+", encoding="utf-8") as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            fh.seek(0)
            text = fh.read()
            existing, _ = _parse_lines(text)
            state = reduce_events(existing, rel)
            stamped: list[dict[str, Any]] = []
            for ev in events:
                ev = dict(ev)
                ev.setdefault("v", SCHEMA_VERSION)
                ev.setdefault("ts", _now_iso())
                ev.setdefault("by", "agent")
                apply_event(state, ev)
                stamped.append(ev)
            fh.seek(0, os.SEEK_END)
            if text and not text.endswith("\n"):
                fh.write("\n")
            for ev in stamped:
                fh.write(json.dumps(ev, ensure_ascii=False) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    return state
