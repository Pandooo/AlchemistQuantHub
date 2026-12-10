#!/usr/bin/env python3
"""将纯聚源 + IPO365 构建产物按云上三层存储规范落盘至 /lakebase/panyue/private/{features,pools,matrix}/。

三层规范 (无项目名 / 无轮次号 / PolarFS 新版本目录 / 全套同名 .md 与 README.md):
  1. /lakebase/panyue/private/features/
     - gild_cn_eq_stock_1d_alpha158_v20261209/              (全A日线 Alpha158, 不区分 pool; 含 meta.json + README.md)
     - gild_cn_eq_stock_5d_alpha158_v20261209/              (全A 5日滑动周线 Alpha158, 不区分 pool; 含 meta.json + README.md)
     - gild_cn_eq_stock_1d_fwd_ret_close_1to20d_v20261209/  (全A前瞻1~20日收盘收益标签 + PIT SW1; 含 meta.json + README.md)
  2. /lakebase/panyue/private/pools/
     - ALL.parquet + ALL.md                (全A标准股票池: 非停牌 & 非ST & 上市满365自然日, MultiIndex(ann_date, biz_date))
     - 000300.SH.parquet + 000300.SH.md    (沪深300动态PIT成分, Wind指数代码)
     - 000905.SH.parquet + 000905.SH.md    (中证500动态PIT成分, Wind指数代码)
     - 000852.SH.parquet + 000852.SH.md    (中证1000动态PIT成分, Wind指数代码)
     - POOLS_META.json                     (池口径与覆盖统计)
  3. /lakebase/panyue/private/matrix/
     - 仅存放标准 parquet + 同名 4 节 .md + CATALOG.md (不放置裸 .npz 或 _bundles 杂项目录)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


def _log(msg: str) -> None:
    print(f"[publish-private {time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for blk in iter(lambda: fh.read(8 * 1024 * 1024), b""):
            h.update(blk)
    return h.hexdigest()


def _atomic_json(obj: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    os.replace(tmp, path)


def _write_otv_parquet(arr: np.ndarray, dates: pd.DatetimeIndex, symbols: list[str], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(arr, index=dates, columns=symbols)
    df.index = pd.MultiIndex.from_arrays([dates, dates], names=["ann_date", "biz_date"])
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    df.to_parquet(tmp)
    os.replace(tmp, path)


def _write_matrix_md(
    name: str,
    src_table: str,
    src_field: str,
    desc: str,
    start_dt: str,
    end_dt: str,
    adj_note: str,
    limits: str,
    md_path: Path,
) -> None:
    now = time.strftime("%Y-%m-%d")
    txt = f"""# {name}

## 1. 来源信息
- matrix 来源: {src_table} - {src_field}
- 数据变形描述: OTV dual index (ann_date == biz_date == trading_day); {desc}
- 初始化时间: {now}
- 更新时间: {now}
- 初始化用户: panyue
- 当前版本: v1 (纯阿里云聚源 PolarDB `gild_normal_quant` 只读直出, 无米筐依赖)

## 2. raw 使用描述
- 来源库: 阿里云 PolarDB `gild_normal_quant` ({src_table})
- 字段: `{src_field}`
- 提取方式: `factor/prism_vq_research/exploration/build_prism_gild_ipo365.py` + `publish_private_gild_assets.py` (纯只读事务)

## 3. 使用限制 + 数据局限
- 适用范围: A 股全市场 (沪深 A 股 + CDR, 不含北交所)
- 时间范围: {start_dt} - {end_dt}
- 复权方式: {adj_note}
- 频率: 1d
- 已知局限: {limits}

## 4. 数据替代方向
### 4.1 同类型 (不同源)
- `/lakebase/public/current/matrix/` (公共快照, 水位可能滞后)

### 4.2 同源其他可替代
- 阿里云 PolarDB `gild_normal_quant` 实时只读查询
"""
    md_path.write_text(txt, encoding="utf-8")


def _write_pool_md(code: str, info: dict[str, Any], pool_root: Path) -> None:
    now = time.strftime("%Y-%m-%d")
    if code == "ALL":
        rule_block = (
            "- **停牌过滤**: 剔除当日停牌、无有效 OHLC 或成交量为 0 标的 (`~dead`)\n"
            "- **ST 过滤**: 按聚源 `lc_specialtrade` PIT 特别处理状态机实时剔除 ST/*ST (`~is_st`)\n"
            "- **次新股过滤**: 严格剔除上市不满 365 自然日新股 (`(biz_date - listed_date).days >= 365`, 上市日缺失以首有效交易日兜底)\n"
            f"- **历史实测**: 有效截面中位数 `{info.get('member_median', 'N/A')}` 只; 次新股剔除占比 `{info.get('ipo_lt_365d_excluded_ratio', 'N/A')}`"
        )
        upstream = "PolarDB `gild_normal_quant`: `secumain`, `qt_dailyquote ∪ lc_stibdailyquote`, `lc_specialtrade`"
    else:
        rule_block = (
            f"- **成分回放**: 严格按聚源 `lc_indexcomponent` (`indexinnercode={info.get('indexinnercode')}`) 的 `indate` / `outdate` 逐日 PIT 回放\n"
            "- **禁止反推**: 不使用最新一期成分反推历史\n"
            "- **与标准可交易约束组合**: 训练/回测消费时应与 `ALL.parquet`（非停牌 & 非 ST & 上市满 365 自然日）取交集"
        )
        upstream = f"PolarDB `gild_normal_quant`: `lc_indexcomponent` (`indexinnercode={info.get('indexinnercode')}`), `secumain`"
    txt = f"""# Pool: {code} ({info.get('name', code)})

## 1. 基本信息
- **Pool 代码**: `{code}` (Wind 指数代码规范; 全 A 统一使用 `ALL`)
- **数据文件**: `{info.get('file', f'{code}.parquet')}`
- **结构**: 宽表 `MultiIndex(ann_date, biz_date)` × `columns=symbol` (`000001.XSHE` / `600000.XSHG`), `values=bool`
- **时间覆盖**: `{info.get('start')}` ~ `{info.get('end')}`
- **更新日期**: {now}

## 2. 数据源与上游表
- {upstream}

## 3. 过滤与 PIT 规则
{rule_block}

## 4. 构建脚本与消费方式
- 构建与发布脚本: `factor/prism_vq_research/exploration/build_prism_gild_ipo365.py` + `publish_private_gild_assets.py`
- 消费方式: 与 `/lakebase/panyue/private/features/` 下的全 A 特征集解耦，训练/评估/回测加载时按需叠加本掩码。
"""
    (pool_root / f"{code}.md").write_text(txt, encoding="utf-8")


def _write_feature_readme(fdir: Path) -> None:
    meta = json.loads((fdir / "meta.json").read_text(encoding="utf-8"))
    now = time.strftime("%Y-%m-%d")
    ds = meta.get("dataset", fdir.name)
    dates = meta.get("dates", [])
    syms = meta.get("symbols", [])
    start_dt = dates[0] if dates else "N/A"
    end_dt = dates[-1] if dates else "N/A"
    files_sha = meta.get("files_sha256", {})
    sha_lines = "\n".join(f"- `{k}`: `{v}`" for k, v in files_sha.items()) or "- 见 `meta.json`"
    if "fwd_ret" in ds:
        kind_desc = (
            f"- **类型**: 全 A 前瞻收盘收益标签 + PIT 申万一级行业编码 (`sw1_code.npy`)\n"
            f"- **公式**: `{meta.get('formula', 'C_adj[t+h+1] / C_adj[t+1] - 1')}`\n"
            f"- **标准股票池隔离**: `labels[~ALL_IPO365] = NaN` (`universe_rules={json.dumps(meta.get('universe_rules', {}), ensure_ascii=False)}`)\n"
            f"- **缺失值编码**: 不可交易、ST、上市不满 365 自然日及窗口越界格统一为 `NaN`"
        )
    else:
        kind_desc = (
            f"- **类型**: 全 A 统一构建特征张量包（**不区分 pool**，训练/回测消费时叠加 `/lakebase/panyue/private/pools/<pool>.parquet`）\n"
            f"- **频率与步长**: `freq={meta.get('freq')}`, `bars_per_day={meta.get('bars_per_day', 1)}`, `step_days={meta.get('step_days', 1)}`\n"
            f"- **特征体系**: Qlib Alpha158 (`{len(meta.get('feature_names', []))} 维`, 未做样本内标准化, 保留原始 float32, 防跨期泄露)\n"
            f"- **缺失值编码**: 上市前与停牌/零量格为 `NaN`（训练器内按训练期稳健统计量标准化并填 `0.0`）"
        )
    txt = f"""# Feature Dataset: {ds}

## 1. 概述与口径
{kind_desc}

## 2. 上游数据与覆盖范围
- **上游数据源**: 阿里云 PolarDB `{meta.get('source', 'gild_normal_quant_polardb')}`（零米筐依赖）
- **日期范围**: `{start_dt}` ~ `{end_dt}`（`{len(dates)}` 个交易日）
- **股票全集**: `{len(syms)}` 只 A 股/CDR（`000001.XSHE` / `600000.XSHG`）
- **张量形状**: `{meta.get('shape', '见 meta.json')}`，顺序 `np.save` 落盘（遵循 PolarFS 新版本目录规范）
- **文档更新**: {now}

## 3. 构建脚本与校验摘要
- 构建与发布脚本: `factor/prism_vq_research/exploration/build_prism_gild_ipo365.py` + `publish_private_gild_assets.py`
- 文件 SHA-256:
{sha_lines}
"""
    (fdir / "README.md").write_text(txt, encoding="utf-8")


def _rebuild_catalog(matrix_dir: Path) -> None:
    entries: list[tuple[str, str]] = []
    for p in sorted(matrix_dir.iterdir()):
        if p.name in ("CATALOG.md", "AGENTS.md") or p.name.startswith("."):
            continue
        if p.suffix == ".md":
            stem = p.stem
            if (matrix_dir / stem).is_dir() or (matrix_dir / f"{stem}.parquet").is_file():
                src = stem.split("_", 1)[0]
                entries.append((src, stem))
    lines = [
        "<!-- AUTO-GENERATED — 由 publish_private_gild_assets.py 更新 -->",
        "",
        "# Matrix CATALOG",
        "",
        f"共 {len(entries)} 个 matrix 文件; 按数据源分组:",
        "",
    ]
    by_src: dict[str, list[str]] = {}
    for src, stem in entries:
        by_src.setdefault(src, []).append(stem)
    for src in sorted(by_src):
        lines.append(f"## {src}")
        lines.append("")
        lines.append("| matrix 名 | .md 链接 |")
        lines.append("|---|---|")
        for stem in sorted(by_src[src]):
            lines.append(f"| `{stem}` | [{stem}.md](./{stem}.md) |")
        lines.append("")
    tmp = matrix_dir / f".CATALOG.md.{os.getpid()}.tmp"
    tmp.write_text("\n".join(lines), encoding="utf-8")
    os.replace(tmp, matrix_dir / "CATALOG.md")


def backfill_docs(private_root: Path, version_tag: str) -> int:
    """对已发布的三层资产补齐 pools/*.md、features/*/README.md、清理 matrix/_bundles 并重建 CATALOG.md。"""
    feat_root = private_root / "features"
    pool_root = private_root / "pools"
    mat_root = private_root / "matrix"

    for name in (
        f"gild_cn_eq_stock_1d_alpha158_{version_tag}",
        f"gild_cn_eq_stock_5d_alpha158_{version_tag}",
        f"gild_cn_eq_stock_1d_fwd_ret_close_1to20d_{version_tag}",
    ):
        fdir = feat_root / name
        if (fdir / "meta.json").is_file():
            _write_feature_readme(fdir)
            _log(f"已补齐 {fdir / 'README.md'}")

    pm = json.loads((pool_root / "POOLS_META.json").read_text(encoding="utf-8"))
    for code, info in pm.get("pools", {}).items():
        if (pool_root / info["file"]).is_file():
            _write_pool_md(code, info, pool_root)
            _log(f"已补齐 {pool_root / f'{code}.md'}")

    # 清理 matrix/_bundles (不放非标准裸 .npz 至 matrix/; 若有 1min 对账报告先归档至 workspace/aqh/tmp/)
    bundles_dir = mat_root / "_bundles"
    if bundles_dir.exists():
        rec_json = bundles_dir / f"lakebase_1min_reconcile_{version_tag}.json"
        if rec_json.is_file():
            tmp_dst = Path("/lakebase/panyue/workspace/aqh/tmp")
            tmp_dst.mkdir(parents=True, exist_ok=True)
            shutil.copy2(rec_json, tmp_dst / rec_json.name)
            _log(f"已将 1min 对账报告归档至 {tmp_dst / rec_json.name}")
        shutil.rmtree(bundles_dir)
        _log(f"已移除非标准目录 {bundles_dir}")

    # 刷新 matrix 目录下 v20261209 的 .md 构建脚本路径引用 (去 panyue/ 层)
    for md in mat_root.glob(f"*_{version_tag}.md"):
        txt = md.read_text(encoding="utf-8")
        if "build_prism_gild_ipo365.py" in txt and "factor/prism_vq_research/" not in txt:
            txt = txt.replace(
                "`build_prism_gild_ipo365.py`",
                "`factor/prism_vq_research/exploration/build_prism_gild_ipo365.py`",
            )
            md.write_text(txt, encoding="utf-8")

    _rebuild_catalog(mat_root)
    _log("✅ 三层元数据补齐与 matrix 净化完成!")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="将纯聚源 + IPO365 数据规范发布到 /lakebase/panyue/private/{features,pools,matrix}")
    ap.add_argument(
        "--src-pack",
        type=Path,
        default=Path("/lakebase/panyue/workspace/aqh/tmp/gild_ipo365_staging"),
    )
    ap.add_argument("--private-root", type=Path, default=Path("/lakebase/panyue/private"))
    ap.add_argument("--version-tag", default="v20261209")
    ap.add_argument("--clean-src", action="store_true", help="发布校验通过后删除临时 staging 目录")
    ap.add_argument("--backfill-docs", action="store_true", help="仅补齐已发布三层资产的 .md/README.md 并清理 matrix/_bundles")
    args = ap.parse_args()

    if args.backfill_docs:
        return backfill_docs(args.private_root, args.version_tag)

    t0 = time.time()
    src = args.src_pack
    d1_meta = json.loads((src / "d1" / "meta.json").read_text(encoding="utf-8"))
    w5_meta = json.loads((src / "w5" / "meta.json").read_text(encoding="utf-8"))
    assert d1_meta.get("complete") is True and w5_meta.get("complete") is True

    dates_all = pd.DatetimeIndex(pd.to_datetime(d1_meta["dates"]))
    syms_all = list(d1_meta["symbols"])
    ver = args.version_tag
    feat_root = args.private_root / "features"
    pool_root = args.private_root / "pools"
    mat_root = args.private_root / "matrix"
    for d in (feat_root, pool_root, mat_root):
        d.mkdir(parents=True, exist_ok=True)

    f_d1 = feat_root / f"gild_cn_eq_stock_1d_alpha158_{ver}"
    f_w5 = feat_root / f"gild_cn_eq_stock_5d_alpha158_{ver}"
    f_lab = feat_root / f"gild_cn_eq_stock_1d_fwd_ret_close_1to20d_{ver}"
    for d in (f_d1, f_w5, f_lab):
        d.mkdir(parents=True, exist_ok=True)

    _log("1/3 迁移全A特征与标签数据集至 /lakebase/panyue/private/features/ (不区分 pool)...")
    if (src / "d1" / "feat_raw.npy").exists() and not (f_d1 / "feat_raw.npy").exists():
        shutil.move(str(src / "d1" / "feat_raw.npy"), str(f_d1 / "feat_raw.npy"))
    if (src / "d1" / "first_idx.npy").exists() and not (f_d1 / "first_idx.npy").exists():
        shutil.copy2(src / "d1" / "first_idx.npy", f_d1 / "first_idx.npy")
    _atomic_json(
        {
            "dataset": f"gild_cn_eq_stock_1d_alpha158_{ver}",
            "source": "gild_normal_quant_polardb",
            "freq": "1d",
            "bars_per_day": 1,
            "step_days": 1,
            "pool_agnostic": True,
            "dates": d1_meta["dates"],
            "symbols": syms_all,
            "feature_names": d1_meta["feature_names"],
            "shape": [len(dates_all), len(syms_all), len(d1_meta["feature_names"])],
            "files_sha256": {
                "feat_raw.npy": d1_meta["files_sha256"]["feat_raw.npy"],
                "first_idx.npy": d1_meta["files_sha256"]["first_idx.npy"],
            },
            "built_at": d1_meta["built_at"],
            "complete": True,
        },
        f_d1 / "meta.json",
    )
    _write_feature_readme(f_d1)

    if (src / "w5" / "feat_bars.npy").exists() and not (f_w5 / "feat_bars.npy").exists():
        shutil.move(str(src / "w5" / "feat_bars.npy"), str(f_w5 / "feat_bars.npy"))
    if (src / "w5" / "first_idx_bar.npy").exists() and not (f_w5 / "first_idx_bar.npy").exists():
        shutil.copy2(src / "w5" / "first_idx_bar.npy", f_w5 / "first_idx_bar.npy")
    _atomic_json(
        {
            "dataset": f"gild_cn_eq_stock_5d_alpha158_{ver}",
            "source": "gild_normal_quant_polardb",
            "freq": "5d_sliding",
            "bars_per_day": 1,
            "step_days": 5,
            "pool_agnostic": True,
            "dates": w5_meta["dates"],
            "symbols": syms_all,
            "feature_names": w5_meta["feature_names"],
            "shape": w5_meta["shape"],
            "files_sha256": w5_meta["files_sha256"],
            "built_at": w5_meta["built_at"],
            "complete": True,
        },
        f_w5 / "meta.json",
    )
    _write_feature_readme(f_w5)

    if (src / "d1" / "labels.npy").exists() and not (f_lab / "labels.npy").exists():
        shutil.move(str(src / "d1" / "labels.npy"), str(f_lab / "labels.npy"))
    if (src / "d1" / "sw1_code.npy").exists() and not (f_lab / "sw1_code.npy").exists():
        shutil.copy2(src / "d1" / "sw1_code.npy", f_lab / "sw1_code.npy")
    _atomic_json(
        {
            "dataset": f"gild_cn_eq_stock_1d_fwd_ret_close_1to20d_{ver}",
            "source": "gild_normal_quant_polardb",
            "formula": "C_adj[t+h+1] / C_adj[t+1] - 1, h=0..19 (h=4->5d, 9->10d, 19->20d)",
            "universe_matrix": d1_meta["universe_matrix"],
            "universe_rules": d1_meta["universe_rules"],
            "dates": d1_meta["dates"],
            "symbols": syms_all,
            "n_labels": d1_meta["n_labels"],
            "sw1_vocab": d1_meta["sw1_vocab"],
            "data_stats": d1_meta["data_stats"],
            "files_sha256": {
                "labels.npy": d1_meta["files_sha256"]["labels.npy"],
                "sw1_code.npy": d1_meta["files_sha256"]["sw1_code.npy"],
            },
            "built_at": d1_meta["built_at"],
            "complete": True,
        },
        f_lab / "meta.json",
    )
    _write_feature_readme(f_lab)

    _log("2/3 发布股票池至 /lakebase/panyue/private/pools/ (ALL + 000300.SH/000905.SH/000852.SH + 同名 .md)...")
    member_all = np.load(src / "d1" / "member.npy").astype(bool)
    _write_otv_parquet(member_all, dates_all, syms_all, pool_root / "ALL.parquet")

    bt = np.load(src / "gild_bt_bundle.npz")
    bt_dates = pd.DatetimeIndex(pd.to_datetime([str(d) for d in bt["dates"]]))
    bt_syms = [str(s) for s in bt["symbols"]]
    for code_u, key_bt in (("000300.SH", "hs300"), ("000905.SH", "csi500"), ("000852.SH", "csi1000")):
        _write_otv_parquet(bt[key_bt].astype(bool), bt_dates, bt_syms, pool_root / f"{code_u}.parquet")

    pools_meta = {
        "version": ver,
        "source": "gild_normal_quant_polardb",
        "naming_convention": "Wind index code (e.g. 000300.SH, 000905.SH, 000852.SH); ALL for full A-share standard pool",
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "pools": {
            "ALL": {
                "name": "全A标准股票池 (IPO365)",
                "file": "ALL.parquet",
                "universe_matrix": d1_meta["universe_matrix"],
                "universe_rules": d1_meta["universe_rules"],
                "start": d1_meta["start"],
                "end": d1_meta["end"],
                "n_days": len(dates_all),
                "n_symbols": len(syms_all),
                "member_median": d1_meta["data_stats"]["member_median"],
                "ipo_lt_365d_excluded_ratio": d1_meta["data_stats"]["ipo_lt_365d_excluded_ratio"],
            },
            "000300.SH": {"name": "沪深300", "file": "000300.SH.parquet", "indexinnercode": 3145, "start": str(bt_dates[0].date()), "end": str(bt_dates[-1].date())},
            "000905.SH": {"name": "中证500", "file": "000905.SH.parquet", "indexinnercode": 4978, "start": str(bt_dates[0].date()), "end": str(bt_dates[-1].date())},
            "000852.SH": {"name": "中证1000", "file": "000852.SH.parquet", "indexinnercode": 39144, "start": str(bt_dates[0].date()), "end": str(bt_dates[-1].date())},
        },
    }
    _atomic_json(pools_meta, pool_root / "POOLS_META.json")
    for code, info in pools_meta["pools"].items():
        _write_pool_md(code, info, pool_root)

    _log("3/3 发布纯聚源基础矩阵至 /lakebase/panyue/private/matrix/ 并刷新 CATALOG.md...")
    ref = np.load(src / "gild_daily_for_m30.npz")
    sw1_code = np.load(f_lab / "sw1_code.npy")
    s0, s1 = str(dates_all[0].date()), str(dates_all[-1].date())
    bs0, bs1 = str(bt_dates[0].date()), str(bt_dates[-1].date())

    mat_specs = [
        (f"gild_cn_eq_stock_quote_1d_close_{ver}", ref["close_raw"], dates_all, syms_all, "qt_dailyquote ∪ lc_stibdailyquote", "closeprice", "日线收盘价 (不复权)", s0, s1, "不复权", "停牌日为 NaN"),
        (f"gild_cn_eq_stock_quote_1d_prev_close_{ver}", bt["prev_close_raw"], bt_dates, bt_syms, "qt_dailyquote ∪ lc_stibdailyquote", "prevcloseprice", "日线前收盘价 (不复权)", bs0, bs1, "不复权", "停牌日为 NaN"),
        (f"gild_cn_eq_stock_quote_1d_high_{ver}", ref["high_raw"], dates_all, syms_all, "qt_dailyquote ∪ lc_stibdailyquote", "highprice", "日线最高价 (不复权)", s0, s1, "不复权", "停牌日为 NaN"),
        (f"gild_cn_eq_stock_quote_1d_low_{ver}", ref["low_raw"], dates_all, syms_all, "qt_dailyquote ∪ lc_stibdailyquote", "lowprice", "日线最低价 (不复权)", s0, s1, "不复权", "停牌日为 NaN"),
        (f"gild_cn_eq_stock_quote_1d_volume_{ver}", ref["vol_raw"], dates_all, syms_all, "qt_dailyquote ∪ lc_stibdailyquote", "turnovervolume", "日线成交量 (股)", s0, s1, "不复权", "停牌日为 NaN/0"),
        (f"gild_cn_eq_stock_quote_1d_adj_factor_{ver}", ref["adj_factor"], dates_all, syms_all, "qt_adjustingfactor ∪ lc_stibadjustingfactor", "ratioadjustingfactor", "比例后复权因子", s0, s1, "比例后复权因子本身", "无除权记录默认 1.0"),
        (f"gild_cn_eq_stock_quote_1d_suspended_{ver}", ref["dead"], dates_all, syms_all, "qt_dailyquote ∪ lc_stibdailyquote", "closeprice/turnovervolume", "停牌或零成交/无效OHLC布尔标志", s0, s1, "不适用 (bool)", "True 表示当日不可交易"),
        (f"gild_cn_eq_stock_special_1d_is_st_{ver}", bt["is_st"], bt_dates, bt_syms, "lc_specialtrade", "specialtradetype", "PIT ST/*ST 状态机布尔标志", bs0, bs1, "不适用 (bool)", "按特别处理生效/撤销日状态机还原"),
        (f"gild_cn_eq_stock_industry_sw1_1d_code_{ver}", sw1_code, dates_all, syms_all, "lc_exgindustry ∪ lc_stibexgindustry ∪ lc_exgindchange", "firstindustrycode", "PIT 申万一级行业内部枚举编码 (-1 表示无归属)", s0, s1, "不适用 (int16)", "映射字典见 features/gild_cn_eq_stock_1d_fwd_ret_close_1to20d_*/meta.json"),
        (f"gild_cn_eq_stock_universe_1d_tradable_ipo365_member_{ver}", member_all, dates_all, syms_all, "secumain + qt_dailyquote + lc_specialtrade", "listeddate/dead/is_st", "标准股票池 (非停牌 & 非ST & 上市满365自然日)", s0, s1, "不适用 (bool)", "与 pools/ALL.parquet 完全一致"),
    ]
    for mname, arr, dt_idx, sym_list, tbl, fld, desc, ds0, ds1, adj_n, lim in mat_specs:
        _write_otv_parquet(arr, dt_idx, sym_list, mat_root / f"{mname}.parquet")
        _write_matrix_md(mname, tbl, fld, desc, ds0, ds1, adj_n, lim, mat_root / f"{mname}.md")

    ld_df = pd.DataFrame([[str(x) for x in bt["listed_date"]]], index=pd.DatetimeIndex([dates_all[0]]), columns=bt_syms)
    ld_df.index = pd.MultiIndex.from_arrays([ld_df.index, ld_df.index], names=["ann_date", "biz_date"])
    ld_name = f"gild_cn_eq_stock_basic_static_listed_date_{ver}"
    ld_df.to_parquet(mat_root / f"{ld_name}.parquet")
    _write_matrix_md(ld_name, "secumain", "listeddate", "A 股上市日期静态表 (YYYY-MM-DD)", s0, s1, "不适用 (str)", "空串表示缺失", mat_root / f"{ld_name}.md")

    _rebuild_catalog(mat_root)

    if args.clean_src:
        shutil.rmtree(src, ignore_errors=True)
        _log(f"已清理临时 staging 目录: {src}")

    _log(f"✅ 云上三层资产发布完成 ({time.time() - t0:.1f}s)!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
