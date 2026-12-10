#!/usr/bin/env python3
"""独立自包含 Matrix CLI — 零外部项目依赖，任意目录开箱即用。

典型用法::

    python3 scripts/cli.py ingest --input prices.xlsx --name cn_stock_close --root ./data/matrix
    python3 scripts/cli.py list --root ./data/matrix
    python3 scripts/cli.py inspect --name cn_stock_close --root ./data/matrix --json
    python3 scripts/cli.py get --name cn_stock_close --root ./data/matrix --T 2025-12-31 --head 5
    python3 scripts/cli.py validate-name my_000300 --layer pool --json
    python3 scripts/cli.py catalog-scan --root ./data --json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

# 自举支持: 允许脱离任何宿主仓库直接 `python3 <any_dir>/scripts/cli.py ...`
if __package__ in (None, ""):
    _scripts_dir = Path(__file__).resolve().parent
    _skill_root = _scripts_dir.parent
    if str(_skill_root) not in sys.path:
        sys.path.insert(0, str(_skill_root))
    __package__ = _scripts_dir.name

from .builder import (  # noqa: E402
    MatrixBuilder,
    ingest_file,
    run_matrix_script,
    scaffold_matrix_script,
)
from .manifest import rebuild_asset_catalog, validate_asset_name  # noqa: E402
from .query import MatrixAdapter  # noqa: E402


def _default_root() -> str:
    return os.environ.get("MATRIX_ROOT") or "./matrix_store"


def _emit(payload: Any, as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    elif isinstance(payload, str):
        print(payload)
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))


def _cmd_ingest(args: argparse.Namespace) -> int:
    sources = [s.strip() for s in args.sources.split(",") if s.strip()] if args.sources else None
    out_dir = ingest_file(
        args.input,
        name=args.name,
        root=args.root,
        sheet_name=int(args.sheet) if args.sheet.isdigit() else args.sheet,
        format=args.format,
        symbol_col=args.symbol_col,
        ann_date_col=args.ann_date_col,
        biz_date_col=args.biz_date_col,
        value_col=args.value_col,
        date_col=args.date_col,
        agg=args.agg,
        normalize_symbols=not args.no_normalize_symbols,
        asset_cat=args.asset_cat,
        dtype=args.dtype,
        check_ann_ge_biz=not args.allow_ann_before_biz,
        mode=args.mode,
        allow_overwrite=args.overwrite,
        sources=sources,
        region=args.region,
        asset_class=args.asset_class,
        variant=args.variant or "",
        version=args.version,
        description=args.description or "",
        strict_name=not args.no_strict_name,
    )
    adapter = MatrixAdapter(args.root)
    info = adapter.inspect(args.name)
    res = {
        "status": "ok",
        "name": args.name,
        "path": str(out_dir),
        "rows": info["rows"],
        "cols": info["cols"],
        "watermark": info["watermark"],
    }
    _emit(res, args.json)
    return 0


def _cmd_list(args: argparse.Namespace) -> int:
    adapter = MatrixAdapter(args.root)
    names = adapter.list(prefix=args.prefix)
    if args.json:
        _emit({"root": str(args.root), "count": len(names), "matrices": names}, True)
    else:
        for n in names:
            print(n)
    return 0


def _cmd_inspect(args: argparse.Namespace) -> int:
    adapter = MatrixAdapter(args.root)
    info = adapter.inspect(args.name)
    _emit(info, args.json)
    return 0


def _cmd_get(args: argparse.Namespace) -> int:
    adapter = MatrixAdapter(args.root, code_style=args.code_style)
    cols = [c.strip() for c in args.columns.split(",") if c.strip()] if args.columns else None
    df = adapter.get_matrix(
        args.name,
        T=args.T,
        start=args.start,
        end=args.end,
        columns=cols,
        keep_ann=args.keep_ann,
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
        _emit(
            {
                "name": args.name,
                "shape": list(df.shape),
                "columns": [str(c) for c in df.columns[:50]],
                "preview": json.loads(preview.to_json(date_format="iso")),
            },
            True,
        )
    else:
        print(preview.to_string())
    return 0


def _cmd_validate_name(args: argparse.Namespace) -> int:
    forbidden = (
        [t.strip() for t in args.forbidden.split(",") if t.strip()]
        if args.forbidden
        else None
    )
    issues = validate_asset_name(
        args.name,
        layer=args.layer,
        strict=False,
        forbidden_tokens=forbidden,
    )
    payload = {"name": args.name, "layer": args.layer, "valid": len(issues) == 0, "issues": issues}
    _emit(payload, args.json)
    return 0 if payload["valid"] else 1


def _cmd_catalog_scan(args: argparse.Namespace) -> int:
    root = Path(args.root)
    out_json = Path(args.out_json) if args.out_json else (root / "CATALOG.json")
    out_md = Path(args.out_md) if args.out_md else (root / "CATALOG.md")
    records = rebuild_asset_catalog(
        root,
        output_json=None if args.dry_run else out_json,
        output_md=None if args.dry_run else out_md,
    )
    payload = {
        "root": str(root),
        "count": len(records),
        "catalog_json": None if args.dry_run else str(out_json),
        "catalog_md": None if args.dry_run else str(out_md),
        "assets": records,
    }
    _emit(payload, args.json)
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    outputs = run_matrix_script(
        args.script,
        root=args.root,
        name=args.name,
        mode=args.mode,
        allow_overwrite=args.overwrite,
    )
    payload = {
        "status": "ok",
        "script": str(args.script),
        "root": str(args.root),
        "outputs": [str(p) for p in outputs],
    }
    _emit(payload, args.json)
    return 0


def _cmd_scaffold(args: argparse.Namespace) -> int:
    sources = [s.strip() for s in args.sources.split(",") if s.strip()] if args.sources else ()
    path = scaffold_matrix_script(
        args.name,
        output_dir=args.output_dir,
        sources=sources,
        description=args.description or "",
        overwrite=args.overwrite,
    )
    _emit({"status": "ok", "name": args.name, "script": str(path)}, args.json)
    return 0


def _cmd_delete(args: argparse.Namespace) -> int:
    builder = MatrixBuilder(args.root)
    removed = builder.delete(args.name, confirm=args.confirm)
    _emit({"name": args.name, "removed": removed}, args.json)
    return 0 if removed else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="matrix-cli",
        description="源无关标准 PIT 矩阵构建、查询与目录索引工具",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # ingest
    p_in = sub.add_parser("ingest", help="将任意本地文件 (Excel/CSV/TSV/Parquet/JSON) 转为标准 PIT 矩阵")
    p_in.add_argument("--input", "-i", required=True, help="输入文件路径")
    p_in.add_argument("--name", "-n", required=True, help="输出矩阵名")
    p_in.add_argument("--root", "-r", default=_default_root(), help="矩阵存储根目录")
    p_in.add_argument("--format", choices=("auto", "long", "wide"), default="auto")
    p_in.add_argument("--symbol-col", default=None, help="长表代码列")
    p_in.add_argument("--ann-date-col", default=None, help="长表公告日/可见日列")
    p_in.add_argument("--biz-date-col", default=None, help="长表业务日/报告期列（缺省等于 ann-date-col）")
    p_in.add_argument("--value-col", default=None, help="长表数值列")
    p_in.add_argument("--date-col", default=None, help="宽表日期列")
    p_in.add_argument("--sheet", default="0", help="Excel 工作表名或索引 (默认 0)")
    p_in.add_argument("--agg", default="last", help="长表重复键聚合方式 (默认 last)")
    p_in.add_argument("--asset-cat", default=None, help="资产子类别 (stock/index/fund)")
    p_in.add_argument("--dtype", default=None, help="目标数值类型，如 float32")
    p_in.add_argument("--mode", choices=("full", "append"), default="full")
    p_in.add_argument("--sources", default=None, help="逗号分隔数据源标签（写入 _manifest.json）")
    p_in.add_argument("--region", default=None, help="市场地区 (cn/hk/us/eu/gb/ea)")
    p_in.add_argument("--asset-class", default=None, help="资产分类 (eq_stock/eq_index/fund/fi_cb/fi_bond/edb)")
    p_in.add_argument("--variant", default="", help="变种标签 (TTM/QOQ/YOY)")
    p_in.add_argument("--version", default="v1", help="版本号 (默认 v1)")
    p_in.add_argument("--description", default="", help="资产描述")
    p_in.add_argument("--no-normalize-symbols", action="store_true", help="跳过 A 股代码 Wind 归一化")
    p_in.add_argument("--allow-ann-before-biz", action="store_true", help="允许 ann_date < biz_date（预告/预测类）")
    p_in.add_argument("--no-strict-name", action="store_true", help="关闭命名硬底线校验")
    p_in.add_argument("--overwrite", action="store_true", help="允许覆盖已存在的同名矩阵目录")
    p_in.add_argument("--json", action="store_true", help="输出 JSON")
    p_in.set_defaults(func=_cmd_ingest)

    # run
    p_run = sub.add_parser("run", help="执行 data/matrix/*.py 中的 BaseMatrix 类脚本并落盘至 --root")
    p_run.add_argument("script", help="Class-Based Matrix 脚本路径，如 data/matrix/my_close.py")
    p_run.add_argument("--root", "-r", default=_default_root(), help="目标输出根目录")
    p_run.add_argument("--name", "-n", default=None, help="仅执行脚本中指定 name 的类（缺省执行全部）")
    p_run.add_argument("--mode", choices=("full", "append"), default="full")
    p_run.add_argument("--overwrite", action="store_true", help="允许覆盖已有目录")
    p_run.add_argument("--json", action="store_true")
    p_run.set_defaults(func=_cmd_run)

    # scaffold
    p_scf = sub.add_parser("scaffold", help="在 data/matrix/ 下生成 Class-Based Matrix 脚本模板")
    p_scf.add_argument("--name", "-n", required=True, help="标准矩阵名")
    p_scf.add_argument("--output-dir", "-o", default="data/matrix", help="脚本保存目录（默认 data/matrix）")
    p_scf.add_argument("--sources", default=None, help="逗号分隔数据源标签")
    p_scf.add_argument("--description", default="", help="矩阵描述")
    p_scf.add_argument("--overwrite", action="store_true")
    p_scf.add_argument("--json", action="store_true")
    p_scf.set_defaults(func=_cmd_scaffold)

    # list
    p_ls = sub.add_parser("list", help="列举目录下的标准矩阵")
    p_ls.add_argument("--root", "-r", default=_default_root())
    p_ls.add_argument("--prefix", default=None)
    p_ls.add_argument("--json", action="store_true")
    p_ls.set_defaults(func=_cmd_list)

    # inspect
    p_ins = sub.add_parser("inspect", help="查看矩阵元数据、形状与水位")
    p_ins.add_argument("--name", "-n", required=True)
    p_ins.add_argument("--root", "-r", default=_default_root())
    p_ins.add_argument("--json", action="store_true")
    p_ins.set_defaults(func=_cmd_inspect)

    # get
    p_get = sub.add_parser("get", help="PIT 切片查询并预览或导出矩阵")
    p_get.add_argument("--name", "-n", required=True)
    p_get.add_argument("--root", "-r", default=_default_root())
    p_get.add_argument("--T", default=None, help="PIT 可见性截止日 (ann_date <= T)")
    p_get.add_argument("--start", default=None)
    p_get.add_argument("--end", default=None)
    p_get.add_argument("--columns", default=None, help="逗号分隔标的代码")
    p_get.add_argument("--code-style", choices=("wind", "ricequant", "secucode"), default=None)
    p_get.add_argument("--keep-ann", action="store_true")
    p_get.add_argument("--head", type=int, default=10)
    p_get.add_argument("--output", "-o", default=None, help="可选导出路径 (.parquet / .csv)")
    p_get.add_argument("--json", action="store_true")
    p_get.set_defaults(func=_cmd_get)

    # validate-name
    p_val = sub.add_parser("validate-name", help="校验标准数据资产命名 3 条硬底线")
    p_val.add_argument("name")
    p_val.add_argument("--layer", choices=("matrix", "pool", "feature"), default="matrix")
    p_val.add_argument("--forbidden", default=None, help="可选逗号分隔额外禁用词")
    p_val.add_argument("--json", action="store_true")
    p_val.set_defaults(func=_cmd_validate_name)

    # catalog-scan
    p_cat = sub.add_parser("catalog-scan", help="只读扫盘 _manifest.json 生成 CATALOG.json / CATALOG.md")
    p_cat.add_argument("--root", "-r", default=_default_root())
    p_cat.add_argument("--out-json", default=None)
    p_cat.add_argument("--out-md", default=None)
    p_cat.add_argument("--dry-run", action="store_true")
    p_cat.add_argument("--json", action="store_true")
    p_cat.set_defaults(func=_cmd_catalog_scan)

    # delete
    p_del = sub.add_parser("delete", help="删除指定矩阵目录（需 --confirm）")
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
