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
# 只可重建、不属实体类型的汇总表 (研究试验记录, 事实源见 quant_core.evolution)
REBUILD_ONLY_TYPES = ["research_evolution"]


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
    if target and target not in ENTITY_TYPES + REBUILD_ONLY_TYPES:
        print(f"未知类型: {target}, 可选: {', '.join(ENTITY_TYPES + REBUILD_ONLY_TYPES)}", file=sys.stderr)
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
    elif target == "research_evolution":
        from quant_core.state_index.scanner import scan_research_evolution
        n = scan_research_evolution()
        print(f"research_evolution: {n} 个研究的试验记录已扫描")
        return 0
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


def cmd_registry_import(args: argparse.Namespace) -> int:
    """yaml 声明 (datasets:/contracts:) → 状态库增量 upsert。"""
    from pathlib import Path as _P

    from quant_core.state_index.registry_sync import import_matrix_contracts, import_raw_datasets

    path = _P(args.path)
    if not path.exists():
        print(f"✗ 文件/目录不存在: {path}")
        return 1
    if args.kind == "raw":
        n = import_raw_datasets(path)
    else:
        n = import_matrix_contracts(path, stage=args.stage)
    print(f"✅ registry-import ({args.kind}, stage={args.stage if args.kind == 'matrix' else '-'}): {n} 条 upsert 入库")
    if args.consume and path.is_file():
        path.unlink()
        # inbox/<user>/ 空目录顺手清, 保持 .data 整洁 (瞬时投稿介质语义)
        parent = path.parent
        while parent.name and not any(parent.iterdir()) and parent.name != ".data":
            parent.rmdir()
            parent = parent.parent
        print(f"  → 已消费源文件 (inbox 瞬时介质): {path}")
    return 0


def cmd_registry_export(args: argparse.Namespace) -> int:
    """状态库 → yaml 快照导出 (审计/灾备/迁移)。"""
    from pathlib import Path as _P

    from quant_core.state_index.registry_sync import export_registry

    result = export_registry(_P(args.out))
    print(f"✅ registry-export: raw {result['raw_datasets']} + contracts {result['matrix_contracts']} → {result['out']}")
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

    p_imp = sub.add_parser("registry-import", help="yaml 声明增量 upsert 入状态库 (编辑流)")
    p_imp.add_argument("kind", choices=["raw", "matrix"])
    p_imp.add_argument("path", help="yaml 文件或分片目录")
    p_imp.add_argument("--stage", choices=["published", "draft"], default="published",
                       help="matrix contract 阶段: draft=研究员本地草稿 (即写即用)")
    p_imp.add_argument("--consume", action="store_true",
                       help="import 成功后删除源文件 (inbox 投稿瞬时介质场景)")
    p_imp.set_defaults(func=cmd_registry_import)

    p_exp = sub.add_parser("registry-export", help="状态库 → yaml 快照 (审计/灾备)")
    p_exp.add_argument("--out", default=".data/_registry/export", help="导出目录 (PG 派生快照, 与 pg_dump 同收 _registry/)")
    p_exp.set_defaults(func=cmd_registry_export)

    p_rebuild = sub.add_parser("rebuild", help="重建索引")
    p_rebuild.add_argument("--type", "-t", choices=ENTITY_TYPES + REBUILD_ONLY_TYPES, help="仅重建指定类型 (默认全量)")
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
