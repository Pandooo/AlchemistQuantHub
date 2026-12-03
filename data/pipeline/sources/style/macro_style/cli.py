"""六风格得分与风格指数的数据更新管线 (raw 落地 ``.data/raw/style/macro_style/``)。

用法 (项目根目录)::

    # 全量重算并落地 (目标已存在时拒绝, 需显式 --force; 覆盖既有产物前请先与用户确认)
    .venv/bin/python3 -m data.pipeline.sources.style.macro_style.cli rebuild [--asof YYYY-MM-DD] [--force]
    # 月度增量: 只追加新的已走完月末 (得分/成分) 与新交易日 (指数收益); 上期成分走完后补期末
    .venv/bin/python3 -m data.pipeline.sources.style.macro_style.cli update [--asof YYYY-MM-DD] [--dry-run]
    # 核对: 全量重算一遍与已落地历史逐项比对, 只报告漂移, 不改写任何文件
    .venv/bin/python3 -m data.pipeline.sources.style.macro_style.cli check [--asof YYYY-MM-DD]
    # 生成 raw_registry 声明 yaml (再用 quant_core.state_index registry-import raw <yaml> 入库)
    .venv/bin/python3 -m data.pipeline.sources.style.macro_style.cli declare --out <path.yaml>

``--asof``: 数据截止日 (含), 用于复现某次运行; 缺省 = matrix 里的全部数据。
三个计算命令都是「全量重算」(特征的滚动窗口、PIT 财务表都依赖全部历史), 区别只在落盘方式。
"""

from __future__ import annotations

import argparse
import json
import resource
import sys
import time
import warnings
from pathlib import Path

import yaml

from . import constants as K
from . import store as ST


def compute(asof: str | None) -> tuple[dict, dict, dict]:
    """→ (三张表, 面板信息, 特征权重)。"""
    from .index import build_books
    from .panel import build_panel
    from .scores import style_scores

    t0 = time.time()
    P = build_panel(asof)
    t1 = time.time()
    S, W = style_scores(P)
    books = build_books(P, S)
    tables = ST.build_tables(P, S, books)
    info = {"data_last_day": str(P["days"][-1].date()), "sig_first": str(P["sig"][0].date()), "sig_last": str(P["sig"][-1].date()),
            "n_signals": len(P["sig"]), "last_period_complete": P["last_complete"], "last_exit": str(P["exit"][-1].date()),
            "n_symbols_axis": len(P["cols"]), "splice_log": P["splice_log"], "asof": asof,
            "code_sha256": ST.code_fingerprint(), "seconds_panel": round(t1 - t0, 1), "seconds_total": round(time.time() - t0, 1)}
    print(f"[compute] 数据截止 {info['data_last_day']}, 信号月末 {info['sig_first']} ~ {info['sig_last']} ({info['n_signals']} 期), "
          f"末期持有期{'已' if info['last_period_complete'] else '未'}走完; 面板 {info['seconds_panel']}s, 合计 {info['seconds_total']}s", flush=True)
    return tables, info, W


def _peak_mem_gb() -> float:
    r = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return r / 1e9 if sys.platform == "darwin" else r / 1e6


def _write_all(tables: dict, info: dict, years: dict | None, mode: str) -> None:
    for t in ST.TABLES:
        ys = None if years is None else years[t]
        if ys is not None and not ys:
            continue
        paths = ST.write_partitions(t, tables[t], ys)
        ST.write_manifest(t, tables[t], {**info, "mode": mode})
        print(f"[write] {t}: 写 {len(paths)} 个年分区 ({', '.join(p.stem for p in paths)}), 共 {len(tables[t])} 行", flush=True)


def cmd_rebuild(args) -> int:
    root = ST.dataset_root()
    exist = [t for t in ST.TABLES if any(ST.table_dir(t).glob("*.parquet"))] if root.exists() else []
    if exist and not args.force:
        print(f"✗ {root} 已有落地表 {exist}; 全量覆盖会改写既有历史分区, 确认后加 --force (增量请用 update)")
        return 2
    tables, info, _ = compute(args.asof)
    for t in ST.TABLES:                                     # 全量覆盖: 先确认不会留下本次未覆盖的旧分区
        keep = {f"{int(y)}.parquet" for y in tables[t][ST.DATE_COL[t]].dt.year.unique()}
        stale = sorted(p.name for p in ST.table_dir(t).glob("*.parquet") if p.name not in keep) if ST.table_dir(t).exists() else []
        if stale:
            print(f"✗ {t} 目录内有本次未覆盖的分区 {stale}, 拒绝静默保留")
            return 2
    _write_all(tables, info, None, "rebuild")
    print(f"[rebuild] 完成; 峰值内存 {_peak_mem_gb():.1f} GB")
    return 0


def cmd_update(args) -> int:
    old = {t: ST.read_table(t) for t in ST.TABLES}
    if any(old[t].empty for t in ST.TABLES):
        print("✗ 尚未落地, 先跑 rebuild")
        return 2
    new, info, _ = compute(args.asof)
    drift = ST.compare(new, old)
    merged, years, note = ST.plan_update(new, old)
    print("[update] 计划:", json.dumps(note, ensure_ascii=False))
    print("[update] 与已落地历史的重叠部分:", "一致" if drift["clean"] else "有漂移 (不改写历史; 详见下方, 需要时跑 check / rebuild)")
    if not drift["clean"]:
        print(json.dumps(drift, ensure_ascii=False, indent=1, default=float))
    if args.dry_run:
        print("[update] --dry-run: 不写文件")
        return 0
    _write_all(merged, {**info, "update_note": note, "overlap_clean": drift["clean"]}, years, "update")
    print(f"[update] 完成; 峰值内存 {_peak_mem_gb():.1f} GB")
    return 0


def cmd_check(args) -> int:
    old = {t: ST.read_table(t) for t in ST.TABLES}
    if any(old[t].empty for t in ST.TABLES):
        print("✗ 尚未落地, 无可核对的历史")
        return 2
    new, info, _ = compute(args.asof)
    rep = ST.compare(new, old)
    rep["data_last_day"] = info["data_last_day"]
    print(json.dumps(rep, ensure_ascii=False, indent=1, default=float))
    print("[check]", "无漂移" if rep["clean"] else "有漂移 (未改写任何文件)", f"; 峰值内存 {_peak_mem_gb():.1f} GB")
    return 0 if rep["clean"] else 1


def declarations() -> dict:
    """三张表的 raw_registry 声明 (registry-import raw 的输入)。"""
    base = {"source": "style", "backend": "parquet", "partition_pattern": "{year}.parquet",
            "tags": ["style", "macro_style", "derived_by_platform"]}
    fields = {"score": ["signal_date", "order_book_id", *K.STYLES],
              "index_ret": ["date", "style", "ret_gross", "ret_net"],
              "constituent": ["signal_date", "entry_date", "exit_date", "style", "order_book_id", "weight_start", "weight_end"]}
    desc = {"score": "六风格得分 (月末 × 股票长表; 股票范围内等权标准化, float32)",
            "index_ret": "六条风格指数日收益 (不扣费 / 扣单边千 1.5 换手费)",
            "constituent": "六条风格指数每期成分与期初 / 期末漂移权重"}
    asset = {"score": "order_book_id", "index_ret": "style", "constituent": "order_book_id"}
    return {"datasets": {f"style_macro_style_{t}": {
        **base, "tags": list(base["tags"]), "cache_dir": f"style/macro_style/{t}", "table": f"style_macro_style_{t}", "date_col": ST.DATE_COL[t],
        "asset_col": asset[t], "unique_key": ST.KEYS[t], "fields": fields[t], "description": desc[t],
        "exchange": "CN"} for t in ST.TABLES}}


def cmd_declare(args) -> int:
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(yaml.safe_dump(declarations(), allow_unicode=True, sort_keys=False), encoding="utf-8")
    print(f"[declare] → {out}\n  入库: .venv/bin/python3 -m quant_core.state_index registry-import raw {out} --consume")
    return 0


def main(argv: list[str] | None = None) -> int:
    # 研究实现同款的除零 / 空切片 / 空表拼接提示 (结果按 NaN 处理, 已与研究逐位对账), 不刷屏
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    warnings.filterwarnings("ignore", category=FutureWarning)
    ap =argparse.ArgumentParser(description="六风格得分与风格指数数据管线")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("rebuild", help="全量重算并落地")
    p.add_argument("--asof", default=None)
    p.add_argument("--force", action="store_true", help="目标已有落地表时允许整体覆盖")
    p.set_defaults(func=cmd_rebuild)
    p = sub.add_parser("update", help="月度增量 (只追加)")
    p.add_argument("--asof", default=None)
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(func=cmd_update)
    p = sub.add_parser("check", help="全量重算并与已落地比对 (不改写)")
    p.add_argument("--asof", default=None)
    p.set_defaults(func=cmd_check)
    p = sub.add_parser("declare", help="生成 raw_registry 声明 yaml")
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_declare)
    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
