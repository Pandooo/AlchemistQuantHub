#!/usr/bin/env python3
"""独立自包含 Pool CLI — 零外部框架依赖，任意目录开箱即用。

典型用法::

    python3 scripts/cli.py ingest -i hs300_changes.csv -n vendor_000300 -r ./data/pools --format intervals
    python3 scripts/cli.py scaffold -n vendor_000300 --output-dir data/pool
    python3 scripts/cli.py run data/pool/vendor_000300.py -r ./data/pools
    python3 scripts/cli.py members-at -n vendor_000300 -r ./data/pools --date 2025-06-30
    python3 scripts/cli.py intersect --pool ./data/pools/vendor_000300 --filter ./data/matrix/is_st:exclude_true
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    _scripts_dir = Path(__file__).resolve().parent
    _skill_root = _scripts_dir.parent
    if str(_skill_root) not in sys.path:
        sys.path.insert(0, str(_skill_root))
    __package__ = _scripts_dir.name

from .builder import ingest_pool, run_pool_script, scaffold_pool_script  # noqa: E402
from .manifest import rebuild_pool_catalog, validate_pool_name  # noqa: E402
from .reader import PoolReader, load_universe_mask  # noqa: E402


def _default_root() -> str:
    return os.environ.get("POOL_ROOT") or "./pool_store"


def _emit(payload: Any, as_json: bool) -> None:
    if as_json or not isinstance(payload, str):
        print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    else:
        print(payload)


def _cmd_ingest(args: argparse.Namespace) -> int:
    sources = [s.strip() for s in args.sources.split(",") if s.strip()] if args.sources else None
    constraints = [c.strip() for c in args.constraints.split(",") if c.strip()] if args.constraints else None
    out = ingest_pool(
        args.input,
        name=args.name,
        root=args.root,
        sheet_name=int(args.sheet) if args.sheet.isdigit() else args.sheet,
        calendar_file=args.calendar_file,
        calendar_col=args.calendar_col,
        format=args.format,
        date_col=args.date_col,
        symbol_col=args.symbol_col,
        value_col=args.value_col,
        entry_col=args.entry_col,
        exit_col=args.exit_col,
        normalize_symbols=not args.no_normalize_symbols,
        sources=sources,
        region=args.region,
        asset_class=args.asset_class,
        constraints=constraints,
        version=args.version,
        description=args.description or "",
        strict_name=not args.no_strict_name,
        allow_overwrite=args.overwrite,
        single_file=args.single_file,
    )
    info = PoolReader(args.root).inspect(args.name)
    _emit({"status": "ok", "name": args.name, "path": str(out), "coverage": info["coverage"]}, args.json)
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    outputs = run_pool_script(
        args.script,
        root=args.root,
        name=args.name,
        allow_overwrite=args.overwrite,
    )
    _emit(
        {"status": "ok", "script": str(args.script), "root": str(args.root), "outputs": [str(p) for p in outputs]},
        args.json,
    )
    return 0


def _cmd_scaffold(args: argparse.Namespace) -> int:
    sources = [s.strip() for s in args.sources.split(",") if s.strip()] if args.sources else ()
    path = scaffold_pool_script(
        args.name,
        output_dir=args.output_dir,
        sources=sources,
        description=args.description or "",
        format=args.format,
        overwrite=args.overwrite,
    )
    _emit({"status": "ok", "name": args.name, "script": str(path)}, args.json)
    return 0


def _cmd_list(args: argparse.Namespace) -> int:
    names = PoolReader(args.root).list(prefix=args.prefix)
    if args.json:
        _emit({"root": str(args.root), "count": len(names), "pools": names}, True)
    else:
        for n in names:
            print(n)
    return 0


def _cmd_inspect(args: argparse.Namespace) -> int:
    _emit(PoolReader(args.root).inspect(args.name), args.json)
    return 0


def _cmd_get(args: argparse.Namespace) -> int:
    syms = [s.strip() for s in args.symbols.split(",") if s.strip()] if args.symbols else None
    df = PoolReader(args.root, code_style=args.code_style).load(
        args.name,
        start=args.start,
        end=args.end,
        symbols=syms,
    )
    if args.output:
        out_p = Path(args.output)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        if out_p.suffix.lower() == ".csv":
            df.to_csv(out_p)
        else:
            df.to_parquet(out_p)
        _emit({"status": "ok", "output": str(out_p), "shape": list(df.shape)}, args.json)
        return 0
    preview = df.head(args.head) if args.head > 0 else df
    if args.json:
        _emit({"name": args.name, "shape": list(df.shape), "preview": json.loads(preview.to_json(date_format="iso"))}, True)
    else:
        print(preview.to_string())
    return 0


def _cmd_members_at(args: argparse.Namespace) -> int:
    members = PoolReader(args.root, code_style=args.code_style).members_at(args.name, args.date)
    if args.json:
        _emit({"name": args.name, "date": args.date, "count": len(members), "members": members}, True)
    else:
        print(f"# {args.name} @ {args.date}: {len(members)} members")
        for m in members:
            print(m)
    return 0


def _parse_filter_arg(raw: str) -> tuple[Any, ...]:
    parts = raw.split(":")
    if len(parts) == 2:
        return (parts[0], parts[1])
    if len(parts) == 3:
        return (parts[0], parts[1], float(parts[2]))
    raise ValueError(f"--filter 格式应为 <path_or_name>:<op>[:<threshold>]，收到: {raw!r}")


def _cmd_intersect(args: argparse.Namespace) -> int:
    filters = [_parse_filter_arg(f) for f in (args.filter or [])]
    mask = load_universe_mask(
        args.pool,
        filters=filters,
        start=args.start,
        end=args.end,
        pool_root=args.pool_root,
        matrix_root=args.matrix_root,
        code_style=args.code_style,
    )
    if args.output:
        out_p = Path(args.output)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        mask.to_parquet(out_p)
    counts = mask.sum(axis=1)
    _emit(
        {
            "shape": list(mask.shape),
            "daily_min": int(counts.min()) if len(counts) else 0,
            "daily_mean": round(float(counts.mean()), 2) if len(counts) else 0.0,
            "daily_max": int(counts.max()) if len(counts) else 0,
            "output": args.output,
        },
        args.json,
    )
    return 0


def _cmd_validate_name(args: argparse.Namespace) -> int:
    forbidden = [t.strip() for t in args.forbidden.split(",") if t.strip()] if args.forbidden else None
    issues = validate_pool_name(args.name, strict=False, forbidden_tokens=forbidden)
    payload = {"name": args.name, "valid": len(issues) == 0, "issues": issues}
    _emit(payload, args.json)
    return 0 if payload["valid"] else 1


def _cmd_catalog_scan(args: argparse.Namespace) -> int:
    root = Path(args.root)
    out_json = Path(args.out_json) if args.out_json else (root / "CATALOG.json")
    out_md = Path(args.out_md) if args.out_md else (root / "CATALOG.md")
    records = rebuild_pool_catalog(
        root,
        output_json=None if args.dry_run else out_json,
        output_md=None if args.dry_run else out_md,
    )
    _emit({"root": str(root), "count": len(records), "pools": records}, args.json)
    return 0


def _cmd_delete(args: argparse.Namespace) -> int:
    removed = PoolReader(args.root).delete(args.name, confirm=args.confirm)
    _emit({"name": args.name, "removed": removed}, args.json)
    return 0 if removed else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="pool-cli", description="源无关标准股票池构建、PIT 读取与动态交集工具")
    sub = parser.add_subparsers(dest="command", required=True)

    p_in = sub.add_parser("ingest", help="将宽表/长表/PIT 区间文件一键转为标准股票池")
    p_in.add_argument("--input", "-i", required=True)
    p_in.add_argument("--name", "-n", required=True)
    p_in.add_argument("--root", "-r", default=_default_root())
    p_in.add_argument("--format", choices=("auto", "wide", "long", "intervals"), default="auto")
    p_in.add_argument("--date-col", default=None)
    p_in.add_argument("--symbol-col", default=None)
    p_in.add_argument("--value-col", default=None)
    p_in.add_argument("--entry-col", default=None)
    p_in.add_argument("--exit-col", default=None)
    p_in.add_argument("--calendar-file", default=None, help="intervals 形态可选交易日历文件")
    p_in.add_argument("--calendar-col", default=None)
    p_in.add_argument("--sheet", default="0")
    p_in.add_argument("--sources", default=None)
    p_in.add_argument("--region", default="cn")
    p_in.add_argument("--asset-class", default="eq_stock")
    p_in.add_argument("--constraints", default=None)
    p_in.add_argument("--version", default="v1")
    p_in.add_argument("--description", default="")
    p_in.add_argument("--single-file", action="store_true", help="以 <name>.parquet 单文件落盘（如 ALL.parquet）")
    p_in.add_argument("--no-normalize-symbols", action="store_true")
    p_in.add_argument("--no-strict-name", action="store_true")
    p_in.add_argument("--overwrite", action="store_true")
    p_in.add_argument("--json", action="store_true")
    p_in.set_defaults(func=_cmd_ingest)

    p_run = sub.add_parser("run", help="执行 data/pool/*.py 中的 BasePool 类脚本并落盘至 --root")
    p_run.add_argument("script")
    p_run.add_argument("--root", "-r", default=_default_root())
    p_run.add_argument("--name", "-n", default=None)
    p_run.add_argument("--overwrite", action="store_true")
    p_run.add_argument("--json", action="store_true")
    p_run.set_defaults(func=_cmd_run)

    p_scf = sub.add_parser("scaffold", help="在 data/pool/ 下生成 Class-Based Pool 脚本模板")
    p_scf.add_argument("--name", "-n", required=True)
    p_scf.add_argument("--output-dir", "-o", default="data/pool")
    p_scf.add_argument("--sources", default=None)
    p_scf.add_argument("--description", default="")
    p_scf.add_argument("--format", choices=("auto", "wide", "long", "intervals"), default="intervals")
    p_scf.add_argument("--overwrite", action="store_true")
    p_scf.add_argument("--json", action="store_true")
    p_scf.set_defaults(func=_cmd_scaffold)

    p_ls = sub.add_parser("list", help="列举目录下的标准股票池")
    p_ls.add_argument("--root", "-r", default=_default_root())
    p_ls.add_argument("--prefix", default=None)
    p_ls.add_argument("--json", action="store_true")
    p_ls.set_defaults(func=_cmd_list)

    p_ins = sub.add_parser("inspect", help="查看股票池覆盖度、水位与元数据")
    p_ins.add_argument("--name", "-n", required=True)
    p_ins.add_argument("--root", "-r", default=_default_root())
    p_ins.add_argument("--json", action="store_true")
    p_ins.set_defaults(func=_cmd_inspect)

    p_get = sub.add_parser("get", help="读取股票池布尔宽表并预览或导出")
    p_get.add_argument("--name", "-n", required=True)
    p_get.add_argument("--root", "-r", default=_default_root())
    p_get.add_argument("--start", default=None)
    p_get.add_argument("--end", default=None)
    p_get.add_argument("--symbols", default=None)
    p_get.add_argument("--code-style", choices=("wind", "ricequant", "secucode"), default=None)
    p_get.add_argument("--head", type=int, default=10)
    p_get.add_argument("--output", "-o", default=None)
    p_get.add_argument("--json", action="store_true")
    p_get.set_defaults(func=_cmd_get)

    p_mem = sub.add_parser("members-at", help="查询某交易日 T 时刻的 PIT 成分股列表")
    p_mem.add_argument("--name", "-n", required=True)
    p_mem.add_argument("--root", "-r", default=_default_root())
    p_mem.add_argument("--date", "-d", required=True)
    p_mem.add_argument("--code-style", choices=("wind", "ricequant", "secucode"), default=None)
    p_mem.add_argument("--json", action="store_true")
    p_mem.set_defaults(func=_cmd_members_at)

    p_ix = sub.add_parser("intersect", help="将基础 pool 与原子过滤矩阵动态求交集")
    p_ix.add_argument("--pool", required=True, help="基础股票池路径或名称")
    p_ix.add_argument("--filter", action="append", help="<path_or_name>:<op>[:<threshold>]，可重复传多个")
    p_ix.add_argument("--pool-root", default=None)
    p_ix.add_argument("--matrix-root", default=None)
    p_ix.add_argument("--start", default=None)
    p_ix.add_argument("--end", default=None)
    p_ix.add_argument("--code-style", choices=("wind", "ricequant", "secucode"), default="wind")
    p_ix.add_argument("--output", "-o", default=None)
    p_ix.add_argument("--json", action="store_true")
    p_ix.set_defaults(func=_cmd_intersect)

    p_val = sub.add_parser("validate-name", help="校验股票池命名 3 条硬底线")
    p_val.add_argument("name")
    p_val.add_argument("--forbidden", default=None)
    p_val.add_argument("--json", action="store_true")
    p_val.set_defaults(func=_cmd_validate_name)

    p_cat = sub.add_parser("catalog-scan", help="扫盘 _manifest.json 生成 CATALOG.json / CATALOG.md")
    p_cat.add_argument("--root", "-r", default=_default_root())
    p_cat.add_argument("--out-json", default=None)
    p_cat.add_argument("--out-md", default=None)
    p_cat.add_argument("--dry-run", action="store_true")
    p_cat.add_argument("--json", action="store_true")
    p_cat.set_defaults(func=_cmd_catalog_scan)

    p_del = sub.add_parser("delete", help="删除股票池（需 --confirm）")
    p_del.add_argument("--name", "-n", required=True)
    p_del.add_argument("--root", "-r", default=_default_root())
    p_del.add_argument("--confirm", action="store_true")
    p_del.add_argument("--json", action="store_true")
    p_del.set_defaults(func=_cmd_delete)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
