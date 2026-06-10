"""StateIndex CLI — 实体状态管理命令行工具.

用法:
    python -m quant_core.state_index list [--type TYPE] [--category CAT] [--json]
    python -m quant_core.state_index search KEYWORD [--json]
    python -m quant_core.state_index drift [--type TYPE] [--code CODE]
    python -m quant_core.state_index rebuild [--type TYPE]
    python -m quant_core.state_index summary
"""

from __future__ import annotations

import argparse
import json
import sys

ENTITY_TYPES = [
    "factor_standard", "factor_research",
    "strategy_standard", "strategy_research",
    "matrix", "raw_dataset",
]


def cmd_list(args: argparse.Namespace) -> int:
    from quant_core.state_index import query
    entities = query.list_entities(
        args.type,
        category=args.category,
        author=args.author,
        with_deps=args.deps,
        with_cache=args.cache,
    )
    if args.json:
        print(json.dumps(entities, ensure_ascii=False, indent=2))
        return 0
    if not entities:
        print("无实体。")
        return 0
    for e in entities:
        code = e.get("entity_code", "?")
        etype = e.get("entity_type", "?")
        cat = e.get("category", "")
        ver = e.get("version", "")
        path = e.get("source_path", "")
        deps = len(e.get("dependencies", []))
        line = f"  [{etype}] {code}"
        if cat:
            line += f" | {cat}"
        if ver:
            line += f" | {ver}"
        if path:
            line += f" | {path}"
        if args.deps and deps:
            line += f" | deps={deps}"
        print(line)
    print(f"\n共 {len(entities)} 个实体")
    return 0


def cmd_search(args: argparse.Namespace) -> int:
    from quant_core.state_index import query
    results = query.search(args.keyword)
    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
        return 0
    if not results:
        print(f"未找到匹配 '{args.keyword}' 的实体。")
        return 0
    for e in results:
        code = e.get("entity_code", "?")
        etype = e.get("entity_type", "?")
        print(f"  [{etype}] {code} | {e.get('source_path', '')}")
    print(f"\n共 {len(results)} 个匹配")
    return 0


def cmd_drift(args: argparse.Namespace) -> int:
    from quant_core.state_index import drift
    if args.type and args.code:
        events = drift.detect_entity(args.type, args.code)
    elif args.unresolved:
        events = drift.list_unresolved()
    else:
        events = drift.detect_all()
    if args.json:
        print(json.dumps(events, ensure_ascii=False, indent=2))
        return 0
    if not events:
        print("无漂移事件。")
        return 0
    for ev in events:
        status = "OPEN" if not ev.get("resolved_at") else "RESOLVED"
        print(f"  [{status}] {ev.get('drift_type', '?')} | {ev.get('entity_code', '?')} | {ev.get('artifact_path', '')}")
        if ev.get("detail"):
            print(f"         {ev['detail'][:120]}")
    print(f"\n共 {len(events)} 个事件")
    return 0


def cmd_rebuild(args: argparse.Namespace) -> int:
    from quant_core.state_index.scanner import (
        scan_all,
        scan_factor_standard,
        scan_strategy_standard,
        scan_factor_research,
        scan_strategy_research,
        scan_cache,
    )
    target = args.type
    if target and target not in ENTITY_TYPES:
        print(f"未知类型: {target}, 可选: {', '.join(ENTITY_TYPES)}", file=sys.stderr)
        return 1

    if target == "factor_standard":
        n = scan_factor_standard()
        scan_cache()
        print(f"factor_standard: {n} 实体已扫描 (含 cache)")
    elif target == "strategy_standard":
        n = scan_strategy_standard()
        print(f"strategy_standard: {n} 实体已扫描")
    elif target == "factor_research":
        n = scan_factor_research()
        print(f"factor_research: {n} 实体已扫描")
    elif target == "strategy_research":
        n = scan_strategy_research()
        print(f"strategy_research: {n} 实体已扫描")
    else:
        result = scan_all()
        for k, v in result.items():
            print(f"  {k}: {v}")
        print(f"\n全量扫描完成")

    from quant_core.state_index.path_index import rebuild_path_index
    n_paths = rebuild_path_index()
    try:
        from quant_core.state_index.registry_sync import registry_sync_all
        reg = registry_sync_all()
        print(f"registry-sync: raw {reg['raw_datasets']} / contracts {reg['matrix_contracts']}")
    except Exception as exc:  # noqa: BLE001 — 注册声明缺失不阻塞实体重建
        print(f"registry-sync 跳过: {exc}")
    print(f"path_index: {n_paths} 条映射")
    return 0


def cmd_registry_sync(args: argparse.Namespace) -> int:
    """注册声明文件 → 统一状态库 (raw_registry + matrix_contract)。"""
    from quant_core.state_index.registry_sync import registry_sync_all

    result = registry_sync_all()
    print(f"raw_registry: {result['raw_datasets']} datasets")
    print(f"matrix_contract: {result['matrix_contracts']} contracts")
    print("✅ registry-sync 完成 (状态库为运行时唯一读取口)")
    return 0


def cmd_summary(args: argparse.Namespace) -> int:
    from quant_core.state_index import query
    s = query.summary()
    if args.json:
        print(json.dumps(s, ensure_ascii=False, indent=2))
        return 0
    print(f"总实体数: {s.get('total_entities', 0)}")
    by_type = s.get("by_type", {})
    for t, info in sorted(by_type.items()):
        count = info.get("count", 0)
        scanned = info.get("last_scanned_at", "?")[:19]
        print(f"  {t}: {count} (scanned: {scanned})")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="python -m quant_core.state_index",
        description="StateIndex CLI — AQH 实体状态管理",
    )
    sub = parser.add_subparsers(dest="cmd")

    p_list = sub.add_parser("list", help="列出实体")
    p_list.add_argument("--type", "-t", choices=ENTITY_TYPES, help="实体类型")
    p_list.add_argument("--category", "-c", help="分类过滤")
    p_list.add_argument("--author", "-a", help="作者过滤")
    p_list.add_argument("--deps", action="store_true", help="包含依赖")
    p_list.add_argument("--cache", action="store_true", help="包含缓存快照")
    p_list.add_argument("--json", action="store_true", help="JSON 输出")
    p_list.set_defaults(func=cmd_list)

    p_search = sub.add_parser("search", help="搜索实体")
    p_search.add_argument("keyword", help="搜索关键词")
    p_search.add_argument("--json", action="store_true", help="JSON 输出")
    p_search.set_defaults(func=cmd_search)

    p_drift = sub.add_parser("drift", help="漂移检测")
    p_drift.add_argument("--type", "-t", choices=ENTITY_TYPES, help="实体类型")
    p_drift.add_argument("--code", help="实体代码")
    p_drift.add_argument("--unresolved", "-u", action="store_true", help="仅未解决")
    p_drift.add_argument("--json", action="store_true", help="JSON 输出")
    p_drift.set_defaults(func=cmd_drift)

    p_sync = sub.add_parser("registry-sync", help="注册声明文件 → 状态库 (raw registry + matrix contracts)")
    p_sync.set_defaults(func=cmd_registry_sync)

    p_rebuild = sub.add_parser("rebuild", help="重建索引")
    p_rebuild.add_argument("--type", "-t", choices=ENTITY_TYPES, help="仅重建指定类型 (默认全量)")
    p_rebuild.set_defaults(func=cmd_rebuild)

    p_summary = sub.add_parser("summary", help="显示汇总")
    p_summary.add_argument("--json", action="store_true", help="JSON 输出")
    p_summary.set_defaults(func=cmd_summary)

    args = parser.parse_args()
    if not args.cmd:
        parser.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
