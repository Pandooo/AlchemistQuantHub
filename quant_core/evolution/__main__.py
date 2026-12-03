"""python -m quant_core.evolution — 研究试验记录命令行.

    list                                   全部有试验记录的研究
    init   <研究> --question .. --goal ..   写初心 (或 --json-file 给完整初心)
    add    <研究> --id r6 --title .. --kind improve --parent r5 --motive .. --change ..
    update <研究> --id r6 --status done --verdict adopted --metric ic=0.08 --conclusion ..
    goal   <研究> --goal .. --reason ..      目标变更 (单独留痕)
    mainline <研究> --id r5b --reason ..     设定主线末端
    import <研究> --events-file x.jsonl      批量写入 (回填用; 全部合法才写)
    tree   <研究>                           试验树 (★主线末端 ◆主线 ⚠提示)
    path   <研究> --id r6                   从初心到该节点的路径
    show   <研究> [--id r6]                 节点详情
    check  [<研究> ...]                     防偏离提示与一致性检查 (软提示, 退出码恒 0; --strict 时坏记录返回 1)
    export <研究>                           看板数据 JSON

<研究> 可写相对项目根的路径 (factor/panyue/prism_vq_research) 或研究名 (prism_vq_research)。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from quant_core.evolution.analysis import (
    analyze, board_payload, render_node, render_path, render_tree,
)
from quant_core.evolution.ledger import (
    LedgerError, append_events, discover_ledgers, load_ledger, make_event,
    project_rel, read_manifest, resolve_project,
)


def _num(s: str) -> Any:
    try:
        return float(s) if any(c in s for c in ".eE") else int(s)
    except ValueError:
        return s


def _kv(items: list[str] | None, what: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for it in items or []:
        if "=" not in it:
            raise LedgerError(f"{what} 应写成 键=值: {it}")
        k, v = it.split("=", 1)
        out[k.strip()] = _num(v.strip())
    return out


def _delta(items: list[str] | None) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for it in items or []:
        if "=" not in it:
            raise LedgerError(f"--delta 应写成 指标=差值[:t值]: {it}")
        k, v = it.split("=", 1)
        diff, _, t = v.partition(":")
        out[k.strip()] = {"diff": float(diff), "t": float(t) if t else None}
    return out


def _json_file(path: str | None) -> dict[str, Any]:
    if not path:
        return {}
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise LedgerError("--json-file 内容应为 JSON 对象")
    return data


def _put(d: dict[str, Any], key: str, val: Any) -> None:
    if val is not None and val != [] and val != {}:
        d[key] = val


def _print_after_write(project: Path, node_id: str | None) -> None:
    state = load_ledger(project)
    an = analyze(state, project)
    if node_id and node_id in state.nodes:
        print(render_path(state, an, node_id))
        hints = an["nodes"][node_id]["hints"]
        if hints:
            print("防偏离提示 (软提示, 不阻断): " + "; ".join(hints))


def cmd_list(args: argparse.Namespace) -> int:
    from quant_core.evolution.analysis import project_summary

    for p in discover_ledgers():
        st = load_ledger(p)
        an = analyze(st, p)
        s = project_summary(st, an, read_manifest(p))
        print(f"{s['project']}: {s['node_count']} 个试验, 进行中 {s['open_count']}, "
              f"主线末端 {s['mainline_head'] or '-'}, 目标变更 {s['goal_changes']} 次, "
              f"提示 {s['hint_count']} 条, 最近 {s['last_event_at']}")
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    project = resolve_project(args.project)
    data = _json_file(args.json_file)
    _put(data, "question", args.question)
    _put(data, "goal", args.goal)
    _put(data, "source", args.source)
    _put(data, "primary_metric", args.primary_metric)
    st = append_events(project, [make_event("origin", data, by=args.by)])
    print(f"已写初心: {project_rel(project)} (事件 {st.events} 条)")
    return 0


def cmd_add(args: argparse.Namespace) -> int:
    project = resolve_project(args.project)
    data = _json_file(args.json_file)
    for key, val in (("id", args.id), ("title", args.title), ("kind", args.kind),
                     ("parents", args.parent), ("motive", args.motive),
                     ("motive_from", args.motive_from), ("change", args.change),
                     ("caliber", args.caliber), ("dirs", args.dir), ("spec", args.spec),
                     ("batch", args.batch), ("status", args.status), ("date", args.date),
                     ("decided_by", args.decided_by)):
        _put(data, key, val)
    append_events(project, [make_event("node", data, by=args.by)])
    print(f"已登记试验 {data.get('id')}")
    _print_after_write(project, data.get("id"))
    return 0


def cmd_update(args: argparse.Namespace) -> int:
    project = resolve_project(args.project)
    data = _json_file(args.json_file)
    for key, val in (("status", args.status), ("verdict", args.verdict),
                     ("metrics", _kv(args.metric, "--metric")), ("delta", _delta(args.delta)),
                     ("delta_ref", args.delta_ref), ("conclusion", args.conclusion),
                     ("artifacts", args.artifact), ("spec", args.spec), ("dirs", args.dir),
                     ("title", args.title), ("change", args.change), ("motive", args.motive),
                     ("caliber", args.caliber), ("notes", args.note), ("decided_by", args.decided_by),
                     ("date", args.date)):
        _put(data, key, val)
    append_events(project, [make_event("update", data, by=args.by, node_id=args.id)])
    print(f"已更新试验 {args.id}: {', '.join(sorted(data))}")
    _print_after_write(project, args.id)
    return 0


def cmd_goal(args: argparse.Namespace) -> int:
    project = resolve_project(args.project)
    data = _json_file(args.json_file)
    _put(data, "goal", args.goal)
    _put(data, "reason", args.reason)
    _put(data, "at_node", args.at_node)
    append_events(project, [make_event("goal", data, by=args.by)])
    print("已记录目标变更")
    return 0


def cmd_mainline(args: argparse.Namespace) -> int:
    project = resolve_project(args.project)
    data: dict[str, Any] = {"id": args.id}
    _put(data, "reason", args.reason)
    append_events(project, [make_event("mainline", data, by=args.by)])
    print(f"主线末端设为 {args.id}")
    return 0


def cmd_import(args: argparse.Namespace) -> int:
    project = resolve_project(args.project)
    events = []
    for i, line in enumerate(Path(args.events_file).read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise LedgerError(f"{args.events_file} 第 {i} 行不是合法 JSON: {exc}") from exc
    st = append_events(project, events)
    print(f"已写入 {len(events)} 条事件; 现有 {len(st.nodes)} 个试验")
    return 0


def cmd_tree(args: argparse.Namespace) -> int:
    project = resolve_project(args.project)
    st = load_ledger(project)
    if st.origin is None:
        print(f"{project_rel(project)} 还没有试验记录 (先 init 写初心)")
        return 0
    print(render_tree(st, analyze(st, project), conclusions=not args.no_conclusion))
    return 0


def cmd_path(args: argparse.Namespace) -> int:
    project = resolve_project(args.project)
    st = load_ledger(project)
    if args.id not in st.nodes:
        raise LedgerError(f"节点 {args.id} 不存在")
    print(render_path(st, analyze(st, project), args.id))
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    project = resolve_project(args.project)
    st = load_ledger(project)
    an = analyze(st, project)
    if args.id:
        if args.id not in st.nodes:
            raise LedgerError(f"节点 {args.id} 不存在")
        print(render_node(st, an, args.id))
    else:
        print(json.dumps(board_payload(st, an, read_manifest(project))["summary"], ensure_ascii=False, indent=2))
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    projects = [resolve_project(p) for p in args.project] if args.project else discover_ledgers()
    bad = 0
    for p in projects:
        try:
            st = load_ledger(p)
        except LedgerError as exc:
            bad += 1
            print(f"✗ {project_rel(p)}: 记录损坏 — {exc}")
            continue
        an = analyze(st, p)
        print(f"{project_rel(p)}: {len(st.nodes)} 个试验")
        for h in an["project_hints"]:
            print(f"  ⚠ {h}")
        if an["dirs_without_nodes"] and args.verbose:
            print("    无节点的轮次目录: " + ", ".join(an["dirs_without_nodes"]))
        for nid, meta in an["nodes"].items():
            if meta["hints"]:
                print(f"  ⚠ {nid}: " + "; ".join(meta["hints"]))
    return 1 if (bad and args.strict) else 0


def cmd_export(args: argparse.Namespace) -> int:
    project = resolve_project(args.project)
    st = load_ledger(project)
    print(json.dumps(board_payload(st, analyze(st, project), read_manifest(project)),
                     ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="python -m quant_core.evolution", description="研究试验记录")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def proj(p: argparse.ArgumentParser) -> None:
        p.add_argument("project", help="研究路径或研究名")

    def by(p: argparse.ArgumentParser) -> None:
        p.add_argument("--by", choices=("agent", "user"), default="agent", help="谁写的这条记录")

    sub.add_parser("list", help="全部有试验记录的研究").set_defaults(fn=cmd_list)

    p = sub.add_parser("init", help="写初心")
    proj(p); by(p)
    p.add_argument("--question"); p.add_argument("--goal"); p.add_argument("--source")
    p.add_argument("--primary-metric", dest="primary_metric")
    p.add_argument("--json-file", dest="json_file", help="完整初心 JSON (含 targets/benchmarks/constraints/metrics)")
    p.set_defaults(fn=cmd_init)

    p = sub.add_parser("add", help="登记试验")
    proj(p); by(p)
    p.add_argument("--id"); p.add_argument("--title"); p.add_argument("--kind")
    p.add_argument("--parent", action="append", help="出发节点, 可多次; 根节点写 origin")
    p.add_argument("--motive"); p.add_argument("--motive-from", dest="motive_from", action="append")
    p.add_argument("--change"); p.add_argument("--caliber")
    p.add_argument("--dir", action="append"); p.add_argument("--spec", action="append")
    p.add_argument("--batch"); p.add_argument("--status"); p.add_argument("--date")
    p.add_argument("--decided-by", dest="decided_by", choices=("agent", "user"))
    p.add_argument("--json-file", dest="json_file")
    p.set_defaults(fn=cmd_add)

    p = sub.add_parser("update", help="更新试验")
    proj(p); by(p)
    p.add_argument("--id", required=True)
    p.add_argument("--status"); p.add_argument("--verdict")
    p.add_argument("--metric", action="append", help="指标=数值, 可多次")
    p.add_argument("--delta", action="append", help="指标=差值[:t值], 可多次")
    p.add_argument("--delta-ref", dest="delta_ref"); p.add_argument("--conclusion")
    p.add_argument("--artifact", action="append"); p.add_argument("--spec", action="append")
    p.add_argument("--dir", action="append"); p.add_argument("--title"); p.add_argument("--change")
    p.add_argument("--motive"); p.add_argument("--caliber"); p.add_argument("--note", action="append")
    p.add_argument("--date")
    p.add_argument("--decided-by", dest="decided_by", choices=("agent", "user"))
    p.add_argument("--json-file", dest="json_file")
    p.set_defaults(fn=cmd_update)

    p = sub.add_parser("goal", help="目标变更")
    proj(p); by(p)
    p.add_argument("--goal"); p.add_argument("--reason"); p.add_argument("--at-node", dest="at_node")
    p.add_argument("--json-file", dest="json_file", help="可含 targets")
    p.set_defaults(fn=cmd_goal)

    p = sub.add_parser("mainline", help="设定主线末端")
    proj(p); by(p)
    p.add_argument("--id", required=True); p.add_argument("--reason")
    p.set_defaults(fn=cmd_mainline)

    p = sub.add_parser("import", help="批量写入事件")
    proj(p)
    p.add_argument("--events-file", dest="events_file", required=True)
    p.set_defaults(fn=cmd_import)

    p = sub.add_parser("tree", help="试验树")
    proj(p)
    p.add_argument("--no-conclusion", dest="no_conclusion", action="store_true")
    p.set_defaults(fn=cmd_tree)

    p = sub.add_parser("path", help="从初心到某节点")
    proj(p); p.add_argument("--id", required=True)
    p.set_defaults(fn=cmd_path)

    p = sub.add_parser("show", help="节点详情 / 项目概要")
    proj(p); p.add_argument("--id")
    p.set_defaults(fn=cmd_show)

    p = sub.add_parser("check", help="防偏离提示与一致性检查")
    p.add_argument("project", nargs="*")
    p.add_argument("--strict", action="store_true"); p.add_argument("-v", "--verbose", action="store_true")
    p.set_defaults(fn=cmd_check)

    p = sub.add_parser("export", help="看板数据 JSON")
    proj(p)
    p.set_defaults(fn=cmd_export)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.fn(args)
    except LedgerError as exc:
        print(f"✗ {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
