#!/usr/bin/env python3
"""独立自包含 Feature CLI — 零外部框架依赖，任意目录开箱即用。

典型用法::

    python3 scripts/cli.py ingest -i alpha158.parquet -n vendor_alpha158_1d_v1 -r ./data/features
    python3 scripts/cli.py scaffold -n vendor_alpha158_1d_v1 --output-dir data/feature --storage-mode tensor
    python3 scripts/cli.py run data/feature/vendor_alpha158_1d_v1.py -r ./data/features
    python3 scripts/cli.py inspect -n vendor_alpha158_1d_v1 -r ./data/features --json
    python3 scripts/cli.py get -n vendor_alpha158_1d_v1 -r ./data/features --pool-mask ./data/pools/vendor_000300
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

from .builder import (  # noqa: E402
    ingest_feature,
    run_feature_script,
    scaffold_feature_script,
)
from .manifest import (  # noqa: E402
    FeatureContract,
    rebuild_feature_catalog,
    validate_feature_name,
)
from .reader import FeatureReader, TensorPack  # noqa: E402


def _default_root() -> str:
    return os.environ.get("FEATURE_ROOT") or "./feature_store"


def _emit(payload: Any, as_json: bool) -> None:
    if as_json or not isinstance(payload, str):
        print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    else:
        print(payload)


def _cmd_ingest(args: argparse.Namespace) -> int:
    sources = [s.strip() for s in args.sources.split(",") if s.strip()] if args.sources else None
    constraints = [c.strip() for c in args.constraints.split(",") if c.strip()] if args.constraints else []
    contract = FeatureContract(
        adj_mode=args.adj_mode,
        unit=args.unit,
        missing_policy=args.missing_policy,
        dtype=args.dtype,
        constraints=constraints,
        narrowed_reason=args.narrowed_reason or "",
    )
    out = ingest_feature(
        args.input,
        name=args.name,
        root=args.root,
        sheet_name=int(args.sheet) if args.sheet.isdigit() else args.sheet,
        sources=sources,
        region=args.region,
        asset_class=args.asset_class,
        variant=args.variant or "",
        contract=contract,
        version=args.version,
        description=args.description or "",
        panel_layout=args.panel_layout,
        date_col=args.date_col,
        symbol_col=args.symbol_col,
        normalize_symbols=not args.no_normalize_symbols,
        strict_name=not args.no_strict_name,
        allow_overwrite=args.overwrite,
    )
    info = FeatureReader(args.root).inspect(args.name)
    _emit(
        {
            "status": "ok",
            "name": args.name,
            "path": str(out),
            "storage_format": info["storage_format"],
            "state": info["state"],
        },
        args.json,
    )
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    outputs = run_feature_script(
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
    path = scaffold_feature_script(
        args.name,
        output_dir=args.output_dir,
        sources=sources,
        description=args.description or "",
        storage_mode=args.storage_mode,
        overwrite=args.overwrite,
    )
    _emit({"status": "ok", "name": args.name, "script": str(path)}, args.json)
    return 0


def _cmd_list(args: argparse.Namespace) -> int:
    names = FeatureReader(args.root).list(prefix=args.prefix)
    if args.json:
        _emit({"root": str(args.root), "count": len(names), "features": names}, True)
    else:
        for n in names:
            print(n)
    return 0


def _cmd_inspect(args: argparse.Namespace) -> int:
    _emit(FeatureReader(args.root).inspect(args.name), args.json)
    return 0


def _cmd_get(args: argparse.Namespace) -> int:
    reader = FeatureReader(args.root, code_style=args.code_style)
    syms = [s.strip() for s in args.symbols.split(",") if s.strip()] if args.symbols else None
    feats = [f.strip() for f in args.features.split(",") if f.strip()] if args.features else None
    info = reader.inspect(args.name)
    if info["storage_format"] == "numpy_tensor_pack":
        pack = reader.load_tensor_pack(
            args.name,
            start=args.start,
            end=args.end,
            symbols=syms,
            pool_mask=args.pool_mask,
        )
        assert isinstance(pack, TensorPack)
        summary = {
            "name": pack.name,
            "storage_format": "numpy_tensor_pack",
            "n_dates": len(pack.dates),
            "date_range": [pack.dates[0], pack.dates[-1]] if pack.dates else [],
            "n_symbols": len(pack.symbols),
            "feature_names": pack.feature_names,
            "arrays": {k: {"shape": list(v.shape), "dtype": str(v.dtype)} for k, v in pack.arrays.items()},
            "pool_mask_active": int(pack.pool_mask.sum()) if pack.pool_mask is not None else None,
        }
        _emit(summary, True)
        return 0

    df = reader.load_panel(
        args.name,
        start=args.start,
        end=args.end,
        symbols=syms,
        features=feats,
        pool_mask=args.pool_mask,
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


def _cmd_validate_name(args: argparse.Namespace) -> int:
    forbidden = [t.strip() for t in args.forbidden.split(",") if t.strip()] if args.forbidden else None
    issues = validate_feature_name(args.name, strict=False, forbidden_tokens=forbidden)
    payload = {"name": args.name, "valid": len(issues) == 0, "issues": issues}
    _emit(payload, args.json)
    return 0 if payload["valid"] else 1


def _cmd_catalog_scan(args: argparse.Namespace) -> int:
    root = Path(args.root)
    out_json = Path(args.out_json) if args.out_json else (root / "CATALOG.json")
    out_md = Path(args.out_md) if args.out_md else (root / "CATALOG.md")
    records = rebuild_feature_catalog(
        root,
        output_json=None if args.dry_run else out_json,
        output_md=None if args.dry_run else out_md,
    )
    _emit({"root": str(root), "count": len(records), "features": records}, args.json)
    return 0


def _cmd_delete(args: argparse.Namespace) -> int:
    removed = FeatureReader(args.root).delete(args.name, confirm=args.confirm)
    _emit({"name": args.name, "removed": removed}, args.json)
    return 0 if removed else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="feature-cli", description="源无关标准特征集/离线张量包构建与读取工具")
    sub = parser.add_subparsers(dest="command", required=True)

    p_in = sub.add_parser("ingest", help="将表格文件 (.parquet/.csv/.xlsx) 或 .npz 张量归档落盘为标准特征集")
    p_in.add_argument("--input", "-i", required=True)
    p_in.add_argument("--name", "-n", required=True)
    p_in.add_argument("--root", "-r", default=_default_root())
    p_in.add_argument("--panel-layout", choices=("auto", "wide", "multiindex"), default="auto")
    p_in.add_argument("--date-col", default=None)
    p_in.add_argument("--symbol-col", default=None)
    p_in.add_argument("--sheet", default="0")
    p_in.add_argument("--sources", default=None)
    p_in.add_argument("--region", default="cn")
    p_in.add_argument("--asset-class", default="eq_stock")
    p_in.add_argument("--variant", default="")
    p_in.add_argument("--adj-mode", default="backward")
    p_in.add_argument("--unit", default="n/a")
    p_in.add_argument("--missing-policy", default="nan")
    p_in.add_argument("--dtype", default="float32")
    p_in.add_argument("--constraints", default=None)
    p_in.add_argument("--narrowed-reason", default="")
    p_in.add_argument("--version", default="v1")
    p_in.add_argument("--description", default="")
    p_in.add_argument("--no-normalize-symbols", action="store_true")
    p_in.add_argument("--no-strict-name", action="store_true")
    p_in.add_argument("--overwrite", action="store_true")
    p_in.add_argument("--json", action="store_true")
    p_in.set_defaults(func=_cmd_ingest)

    p_run = sub.add_parser("run", help="执行 data/feature/*.py 中的 BaseFeature 类脚本并落盘至 --root")
    p_run.add_argument("script")
    p_run.add_argument("--root", "-r", default=_default_root())
    p_run.add_argument("--name", "-n", default=None)
    p_run.add_argument("--overwrite", action="store_true")
    p_run.add_argument("--json", action="store_true")
    p_run.set_defaults(func=_cmd_run)

    p_scf = sub.add_parser("scaffold", help="在 data/feature/ 下生成 Class-Based Feature 脚本模板")
    p_scf.add_argument("--name", "-n", required=True)
    p_scf.add_argument("--output-dir", "-o", default="data/feature")
    p_scf.add_argument("--sources", default=None)
    p_scf.add_argument("--description", default="")
    p_scf.add_argument("--storage-mode", choices=("panel", "tensor"), default="panel")
    p_scf.add_argument("--overwrite", action="store_true")
    p_scf.add_argument("--json", action="store_true")
    p_scf.set_defaults(func=_cmd_scaffold)

    p_ls = sub.add_parser("list", help="列举目录下的标准特征集")
    p_ls.add_argument("--root", "-r", default=_default_root())
    p_ls.add_argument("--prefix", default=None)
    p_ls.add_argument("--json", action="store_true")
    p_ls.set_defaults(func=_cmd_list)

    p_ins = sub.add_parser("inspect", help="查看特征集存储形态、形状、特征名与水位")
    p_ins.add_argument("--name", "-n", required=True)
    p_ins.add_argument("--root", "-r", default=_default_root())
    p_ins.add_argument("--json", action="store_true")
    p_ins.set_defaults(func=_cmd_inspect)

    p_get = sub.add_parser("get", help="读取特征面板或查看张量包切片（支持 --pool-mask 动态叠加）")
    p_get.add_argument("--name", "-n", required=True)
    p_get.add_argument("--root", "-r", default=_default_root())
    p_get.add_argument("--start", default=None)
    p_get.add_argument("--end", default=None)
    p_get.add_argument("--symbols", default=None)
    p_get.add_argument("--features", default=None)
    p_get.add_argument("--pool-mask", default=None, help="可选股票池目录或 parquet 路径，消费时动态叠加")
    p_get.add_argument("--code-style", choices=("wind", "ricequant", "secucode"), default=None)
    p_get.add_argument("--head", type=int, default=10)
    p_get.add_argument("--output", "-o", default=None)
    p_get.add_argument("--json", action="store_true")
    p_get.set_defaults(func=_cmd_get)

    p_val = sub.add_parser("validate-name", help="校验特征集命名 3 条硬底线")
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

    p_del = sub.add_parser("delete", help="删除特征集（需 --confirm）")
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
