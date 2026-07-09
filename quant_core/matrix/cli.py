"""CLI for the stable matrix interface."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

import pandas as pd

from quant_core.matrix.auditor import MatrixAuditor
from quant_core.matrix.builder import MatrixBuilder
from quant_core.matrix.catalog_builder import rebuild, rebuild_temp
from quant_core.matrix.delete import MatrixDeleter
from quant_core.matrix.executor import MatrixBuildExecutor
from quant_core.matrix.matrix_catalog import MatrixCatalog, TempMatrixCatalog
from quant_core.matrix.matrix_query import MatrixAdapter


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    raw_argv = sys.argv[1:] if argv is None else list(argv)
    args = parser.parse_args(_normalize_global_args(raw_argv))
    payload = args.func(args)
    if payload is not None:
        _emit(payload, as_json=getattr(args, "json", False))
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m quant_core.matrix", description="AQH matrix CLI")
    parser.add_argument("--matrix-root", default=".data/matrix")
    parser.add_argument("--temp-matrix-root", default=None)
    parser.add_argument("--json", action="store_true", help="emit JSON")
    sub = parser.add_subparsers(dest="command", required=True)

    routes = sub.add_parser("routes", help="show matrix physical route")
    routes.add_argument("name")
    routes.set_defaults(func=_cmd_routes)

    list_p = sub.add_parser("list", help="list matrix names")
    list_p.add_argument("--temp", action="store_true")
    list_p.add_argument("--source")
    list_p.add_argument("--owner")
    list_p.set_defaults(func=_cmd_list)

    inspect = sub.add_parser("inspect", help="inspect a matrix parquet/md pair")
    inspect.add_argument("name")
    inspect.set_defaults(func=_cmd_inspect)

    get = sub.add_parser("get", help="load a matrix and print a shape/head summary")
    get.add_argument("name")
    get.add_argument("--T")
    get.add_argument("--start")
    get.add_argument("--end")
    get.add_argument("--columns", help="comma separated columns")
    get.add_argument("--head", type=int, default=5)
    get.set_defaults(func=_cmd_get)

    build = sub.add_parser("build", help="build matrix (class-first dispatch → registry fallback), or one raw parquet file")
    build.add_argument("registry_name", nargs="?", help="matrix name (class-first → registry contract)")
    build.add_argument("--from-registry", action="store_true", help="compat alias; `build <name>` already dispatches class-first → registry")
    build.add_argument("--registry-path")
    build.add_argument("--project-root")
    build.add_argument("--force", action="store_true")
    build.add_argument("--raw-parquet")
    build.add_argument("--name")
    build.add_argument("--form", choices=["OV", "OTV", "OOTV", "OTTV", "OTIV"])
    build.add_argument("--fields-spec-json")
    build.add_argument("--md-meta-json")
    build.add_argument("--user", default="agent")
    build.add_argument("--version", default="v1")
    build.set_defaults(func=_cmd_build)

    update = sub.add_parser(
        "update",
        help="incremental update (class-first): append new ann_date day files from watermark",
    )
    update.add_argument("name")
    update.add_argument("--since", default=None, help="override watermark (YYYY-MM-DD)")
    update.add_argument("--dry-run", action="store_true")
    update.add_argument("--registry-path", default=None)
    update.add_argument("--project-root", default=None)
    update.set_defaults(func=_cmd_update)

    stale = sub.add_parser("stale", help="check base matrix raw watermark consistency")
    stale.add_argument("name")
    stale.add_argument("--raw-path", action="append", default=[])
    stale.set_defaults(func=_cmd_stale)

    ensure = sub.add_parser(
        "ensure",
        help="deprecated alias; use build --from-registry <name>",
    )
    ensure.add_argument("name")
    ensure.add_argument("--registry-path")
    ensure.add_argument("--project-root")
    ensure.add_argument("--force", action="store_true")
    ensure.set_defaults(func=_cmd_ensure)

    delete = sub.add_parser("delete", help="protected matrix delete; dry-run unless --confirm")
    delete.add_argument("name")
    delete.add_argument("--confirm", action="store_true")
    delete.add_argument("--allow-active", action="store_true")
    delete.add_argument("--no-catalog", action="store_true")
    delete.set_defaults(func=_cmd_delete)

    audit = sub.add_parser("audit", help="audit matrix/temp_matrix roots")
    audit.add_argument("--access", action="store_true", help="also scan Python source for direct matrix paths")
    audit.add_argument("--repo-root", default=".")
    audit.set_defaults(func=_cmd_audit)

    catalog = sub.add_parser("catalog-rebuild", help="rebuild base or temp matrix catalog")
    catalog.add_argument("--temp", action="store_true")
    catalog.set_defaults(func=_cmd_catalog_rebuild)

    classes = sub.add_parser("classes", help="list registered class-base matrices (matrix/<source>/*.py)")
    classes.add_argument("--source", default=None, help="filter by data source")
    classes.set_defaults(func=_cmd_classes)
    return parser


def _cmd_classes(args: argparse.Namespace) -> dict[str, Any]:
    from quant_core.matrix.matrix_class_registry import MatrixClassRegistry

    reg = MatrixClassRegistry().discover(strict=False)
    entries = [
        e.to_catalog_dict()
        for e in reg.list_matrices()
        if not args.source or e.source == args.source
    ]
    return {"count": len(entries), "classes": entries}


def _cmd_routes(args: argparse.Namespace) -> dict[str, str]:
    return MatrixBuilder(args.matrix_root, temp_matrix_root=args.temp_matrix_root).route(args.name)


def _cmd_list(args: argparse.Namespace) -> dict[str, Any]:
    if args.temp:
        catalog = TempMatrixCatalog(args.temp_matrix_root or ".data/temp_matrix")
        names = catalog.list_by_owner(args.owner) if args.owner else catalog.list()
        layer = "temp_matrix"
    else:
        catalog = MatrixCatalog(args.matrix_root)
        names = catalog.list_by_source(args.source) if args.source else catalog.list()
        layer = "matrix"
    return {"layer": layer, "count": len(names), "names": names}


def _cmd_inspect(args: argparse.Namespace) -> dict[str, Any]:
    builder = MatrixBuilder(args.matrix_root, temp_matrix_root=args.temp_matrix_root)
    route = builder.route(args.name)
    catalog = TempMatrixCatalog(route["root"]) if route["layer"] == "temp_matrix" else MatrixCatalog(route["root"])
    return catalog.inspect(args.name)


def _cmd_get(args: argparse.Namespace) -> dict[str, Any]:
    columns = _split_csv(args.columns)
    adapter = MatrixAdapter(
        matrix_root=args.matrix_root,
        temp_matrix_root=args.temp_matrix_root,
        auto_update=False,
    )
    df = adapter.get_matrix(
        args.name,
        T=args.T,
        start=args.start,
        end=args.end,
        columns=columns,
        warn_stale=False,
    )
    return {
        "name": args.name,
        "shape": list(df.shape),
        "index_start": str(df.index[0]) if len(df.index) else None,
        "index_end": str(df.index[-1]) if len(df.index) else None,
        "columns_sample": [str(col) for col in list(df.columns[: min(5, len(df.columns))])],
        "head": df.head(args.head).to_dict(orient="split"),
    }


def _cmd_build(args: argparse.Namespace) -> dict[str, Any]:
    # 标准路径: `build <name>` → executor (class-first 分派, 未命中回退 registry 契约)。
    # --from-registry 保留为兼容别名 (行为相同); 传 --raw-parquet 时走手动 raw 模式。
    name = args.registry_name or args.name
    if args.from_registry and not name:
        raise SystemExit("build --from-registry 需要传 matrix name")
    if name and not args.raw_parquet:
        result = MatrixBuildExecutor(
            matrix_root=args.matrix_root,
            temp_matrix_root=args.temp_matrix_root,
            registry_path=args.registry_path,
            project_root=args.project_root,
        ).build(name, force=args.force)
        return result.to_dict()

    missing = [
        option
        for option, value in {
            "--raw-parquet": args.raw_parquet,
            "--name": args.name,
            "--form": args.form,
            "--fields-spec-json": args.fields_spec_json,
            "--md-meta-json": args.md_meta_json,
        }.items()
        if not value
    ]
    if missing:
        raise SystemExit(f"raw-parquet build 缺少参数: {', '.join(missing)}")
    raw_df = pd.read_parquet(args.raw_parquet)
    fields_spec = json.loads(args.fields_spec_json)
    md_meta = json.loads(args.md_meta_json)
    builder = MatrixBuilder(args.matrix_root, temp_matrix_root=args.temp_matrix_root)
    paths = builder.build_from_raw(
        raw_df=raw_df,
        matrix_name=args.name,
        form=args.form,
        fields_spec=fields_spec,
        md_meta=md_meta,
        user=args.user,
        version=args.version,
    )
    return {"name": args.name, "paths": [str(path) for path in paths]}


def _cmd_update(args: argparse.Namespace) -> dict[str, Any]:
    result = MatrixBuildExecutor(
        matrix_root=args.matrix_root,
        temp_matrix_root=args.temp_matrix_root,
        registry_path=args.registry_path,
        project_root=args.project_root,
    ).update(args.name, since=args.since, dry_run=args.dry_run)
    return result.to_dict()


def _cmd_stale(args: argparse.Namespace) -> dict[str, Any]:
    builder = MatrixBuilder(args.matrix_root, temp_matrix_root=args.temp_matrix_root)
    stale = builder.detect_stale(args.name, args.raw_path)
    return {"name": args.name, "stale": stale, "raw_paths": args.raw_path}


def _cmd_ensure(args: argparse.Namespace) -> dict[str, Any]:
    builder = MatrixBuilder(args.matrix_root, temp_matrix_root=args.temp_matrix_root)
    result = builder.ensure(
        args.name,
        registry_path=args.registry_path,
        project_root=args.project_root,
        force=args.force,
    )
    return result.to_dict()


def _cmd_delete(args: argparse.Namespace) -> dict[str, Any]:
    result = MatrixDeleter(
        args.matrix_root,
        temp_matrix_root=args.temp_matrix_root,
    ).delete(
        args.name,
        confirm=args.confirm,
        allow_active=args.allow_active,
        rebuild_catalog_after=not args.no_catalog,
    )
    return result.to_dict()


def _cmd_audit(args: argparse.Namespace) -> dict[str, Any]:
    auditor = MatrixAuditor(args.matrix_root, temp_matrix_root=args.temp_matrix_root)
    report = auditor.audit_roots().to_dict()
    if args.access:
        report["access_findings"] = [
            finding.to_dict() for finding in auditor.audit_access_patterns(args.repo_root)
        ]
    return report


def _cmd_catalog_rebuild(args: argparse.Namespace) -> dict[str, str]:
    if args.temp:
        path = rebuild_temp(args.temp_matrix_root or ".data/temp_matrix")
        return {"layer": "temp_matrix", "catalog_path": str(path)}
    path = rebuild(args.matrix_root)
    return {"layer": "matrix", "catalog_path": str(path)}


def _split_csv(value: str | None) -> list[str] | None:
    if not value:
        return None
    return [item.strip() for item in value.split(",") if item.strip()]


def _normalize_global_args(argv: list[str]) -> list[str]:
    """Allow global options before or after the subcommand."""
    flags = {"--json"}
    with_values = {"--matrix-root", "--temp-matrix-root"}
    global_args: list[str] = []
    rest: list[str] = []
    i = 0
    while i < len(argv):
        token = argv[i]
        if token in flags:
            global_args.append(token)
        elif token in with_values and i + 1 < len(argv):
            global_args.extend([token, argv[i + 1]])
            i += 1
        elif any(token.startswith(f"{opt}=") for opt in with_values):
            global_args.append(token)
        else:
            rest.append(token)
        i += 1
    return global_args + rest


def _emit(payload: Any, *, as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    else:
        if isinstance(payload, dict):
            print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
        else:
            print(payload)


if __name__ == "__main__":
    raise SystemExit(main())
