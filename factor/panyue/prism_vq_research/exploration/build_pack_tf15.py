"""PRISM-VQ r9 (SPEC.4.34): 候选一三种时间尺度 × 种子 0–4 共 15 个因子值替换 Alpha158, 接入 r2 模型做非线性合成。

两步:
  export (本机, 一级逐种子预测只在本机): 日线 / 30 分钟线 / 周线三版的完整轮次, 每个种子把模型年 2016–2026 的测试年
         拼成连续样本外序列 (预测文件 pred 列) → 对齐延伸日线包 r8x 的日期 × 股票 → 每日以当日成分 (有值者) 为尺子的
         截面百分位, (百分位 − 0.5) × 3.46 → 15 列共同末日之后全部置空
         → rounds/r9_tf15/inputs/feat_tf15.npz (共同区间切片 [首日, 末日] × S × 15, float32, 压缩, 供传云端)
           + feat_tf15.json (特征名 / 共同末日 / 训练首日 / 来源 / 校验值)
  build  (本机或云端 quant01, 只需 numpy): r8x 训练包的标签 / 成分 / 首日下标 / 先验 + 上一步的特征 → rounds/r9_tf15/cache/pack
  check  (本机): 抽查训练包特征与一级预测逐值一致 (由原始预测重算截面百分位)

用法 (AQH 根目录):
    .venv/bin/python3 factor/panyue/prism_vq_research/exploration/build_pack_tf15.py export            # 默认读延伸后的完整轮次
    .venv/bin/python3 factor/panyue/prism_vq_research/exploration/build_pack_tf15.py export --stale    # 冒烟: 读未延伸轮次 (到 08-17), 产物加 _stale 后缀
    .venv/bin/python3 factor/panyue/prism_vq_research/exploration/build_pack_tf15.py export --base-rounds  # 读未延伸轮次但按正式名输出 (先训模型年 ≤2025 用)
    ~/.venvs/aqh-cpu/bin/python factor/panyue/prism_vq_research/exploration/build_pack_tf15.py build [--stale]
    .venv/bin/python3 factor/panyue/prism_vq_research/exploration/build_pack_tf15.py check [--stale]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import time
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT = Path(__file__).resolve().parents[1]
ROUNDS = PROJECT / "rounds"
ROUND = "r9_tf15"
BASE_PACK = ROUNDS / "r8x" / "cache" / "pack"          # 延伸日线包 (SPEC.4.30 / 4.33): 2008-01-02 ~ 2026-12-01, 825 只
SP = ("preds", "h05_l20", "style6")
SEEDS = (0, 1, 2, 3, 4)
YEARS = tuple(range(2016, 2027))
L = 20                                                  # r2 回看 20 日 (h05_l20)
RANK_SCALE = 3.46
#: 三版完整轮次 (延伸后) 与冒烟用的未延伸轮次; 键 = 特征名前缀
SOURCES = {"D": ("r5_n_fd2_h20eq_e", "r5_n_fd2_h20eq"), "M": ("r7_m30_e", "r7_m30"), "W": ("r8_w5e", "r8_w5")}
LABELS = {"D": "日线候选一", "M": "30 分钟线", "W": "周线"}


def _log(msg: str) -> None:
    print(f"[tf15 {time.strftime('%m-%d %H:%M:%S')}] {msg}", flush=True)


def _paths(stale: bool) -> tuple[Path, Path, Path]:
    suf = "_stale" if stale else ""
    inp = ROUNDS / ROUND / "inputs"
    return inp / f"feat_tf15{suf}.npz", inp / f"feat_tf15{suf}.json", ROUNDS / (ROUND + suf) / "cache" / "pack"


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for blk in iter(lambda: fh.read(1 << 22), b""):
            h.update(blk)
    return h.hexdigest()


def load_seed(rnd: str, seed: int) -> pd.DataFrame:
    """一个种子的样本外序列: 模型年 y 的预测只取 y 年内的日期 (测试年), 各年拼接, (日期, 股票) 不重复。"""
    parts = []
    for y in YEARS:
        f = ROUNDS.joinpath(rnd, *SP, f"Y{y}", f"s{seed}.parquet")
        assert f.exists(), f"{rnd} 缺 {f.relative_to(PROJECT)}"
        df = pd.read_parquet(f, columns=["date", "symbol", "pred"])
        yr = df["date"].dt.year
        assert (yr == y).all(), f"{rnd} Y{y} s{seed} 含 {sorted(set(yr) - {y})} 年的日期 (应只有测试年)"
        parts.append(df)
    out = pd.concat(parts, ignore_index=True)
    assert not out.duplicated(["date", "symbol"]).any(), f"{rnd} s{seed} (日期, 股票) 重复"
    return out


def cs_rank(x: np.ndarray, ref_mask: np.ndarray) -> np.ndarray:
    """单日单特征的截面百分位: 以 ref_mask 内有值者的分布为尺子, 并列取中; 尺子少于 2 只时为缺失。同 build_pack_lib._rank_block。"""
    out = np.full(x.shape, np.nan, dtype=np.float32)
    ref = np.sort(x[ref_mask & ~np.isnan(x)])
    if len(ref) < 2:
        return out
    ok = ~np.isnan(x)
    q = x[ok]
    pct = (np.searchsorted(ref, q, "left") + np.searchsorted(ref, q, "right")) / (2.0 * len(ref))
    out[ok] = ((pct - 0.5) * RANK_SCALE).astype(np.float32)
    return out


def cmd_export(a) -> int:
    feat_path, meta_path, _ = _paths(a.stale)
    meta = json.loads((BASE_PACK / "meta.json").read_text(encoding="utf-8"))
    dates = pd.to_datetime(meta["dates"])
    symbols = meta["symbols"]
    d_pos = pd.Series(np.arange(len(dates)), index=dates)
    s_pos = pd.Series(np.arange(len(symbols)), index=symbols)
    member = np.load(BASE_PACK / "member.npy")
    D, S = len(dates), len(symbols)
    names, sources, lasts, firsts = [], [], [], []
    raw = np.full((D, S, len(SOURCES) * len(SEEDS)), np.nan, dtype=np.float32)
    t0 = time.time()
    j = 0
    for key, (full, stale_rnd) in SOURCES.items():
        rnd = stale_rnd if (a.stale or a.base_rounds) else full
        for k in SEEDS:
            df = load_seed(rnd, k)
            # 一级预测可比 r8x 日期轴多出末尾几天 (轴外无标签, 进不了训练包): 只截掉轴末日之后的, 轴内缺日照旧报错
            tail = df["date"] > dates[-1]
            if tail.any():
                _log(f"{rnd} s{k}: 截掉 r8x 轴末日 {dates[-1].date()} 之后的 {df.loc[tail, 'date'].nunique()} 天 ({int(tail.sum())} 行)")
                df = df[~tail]
            miss_d = set(df["date"]) - set(dates)
            miss_s = set(df["symbol"]) - set(symbols)
            assert not miss_d and not miss_s, f"{rnd} s{k}: 日期 {len(miss_d)} 个 / 股票 {len(miss_s)} 个不在 r8x 轴内 (例 {sorted(miss_d)[:3]} {sorted(miss_s)[:3]})"
            di, si = d_pos[df["date"]].to_numpy(), s_pos[df["symbol"]].to_numpy()
            raw[di, si, j] = df["pred"].to_numpy(dtype=np.float32)
            names.append(f"{key}_s{k}")
            sources.append({"feature": f"{key}_s{k}", "version": LABELS[key], "round": rnd, "seed": k,
                            "first": str(df["date"].min().date()), "last": str(df["date"].max().date()), "rows": int(len(df))})
            firsts.append(df["date"].min())
            lasts.append(df["date"].max())
            j += 1
        _log(f"{LABELS[key]} ({rnd}) 5 个种子载入, {sources[-1]['first']} ~ {sources[-1]['last']}")
    common_first, common_end = max(firsts), min(lasts)
    i0, i1 = int(d_pos[common_first]), int(d_pos[common_end])
    # 只在当日成分上有值 (一级打分只覆盖当日沪深300 成分); 非成分有值说明对齐错位
    off = (~np.isnan(raw)) & ~member[:, :, None]
    assert not off.any(), f"非成分股位置有一级打分 {int(off.sum())} 处"
    feat = np.full_like(raw, np.nan)
    for d in range(i0, i1 + 1):
        for f in range(raw.shape[2]):
            feat[d, :, f] = cs_rank(raw[d, :, f], member[d])
    # 覆盖检查: 共同区间内每日每列的有值只数应≈当日成分数
    cov = (~np.isnan(feat[i0:i1 + 1])).sum(axis=1) / np.maximum(member[i0:i1 + 1].sum(axis=1, keepdims=True), 1)
    train_start = dates[i0 + L - 1]
    vals = feat[~np.isnan(feat)]
    _log(f"15 列共同区间 {common_first.date()} ~ {common_end.date()} ({i1 - i0 + 1} 日); 训练首日 (满 {L} 日回看) {train_start.date()}; "
         f"当日成分覆盖率 中位 {np.median(cov):.4f} 最低 {cov.min():.4f}; 百分位均值 {vals.mean():+.4f} 范围 [{vals.min():.3f}, {vals.max():.3f}]; "
         f"{time.time() - t0:.0f}s")
    assert np.isnan(feat[:i0]).all() and np.isnan(feat[i1 + 1:]).all()
    feat_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = feat_path.with_name(feat_path.stem + ".tmp.npz")
    np.savez_compressed(tmp, feat=feat[i0:i1 + 1], i0=np.int64(i0), shape=np.array(feat.shape, dtype=np.int64))
    os.replace(tmp, feat_path)
    info = {"spec": "4.34", "feature_names": names, "sources": sources, "dates_from": "r8x", "D": D, "S": S,
            "common_first": str(common_first.date()), "common_end": str(common_end.date()), "train_start": str(train_start.date()),
            "transform": "cs_pct_vs_member_x3.46", "stale": a.stale, "base_rounds": a.base_rounds, "sha256": _sha(feat_path),
            "base_meta_sha256": hashlib.sha256((BASE_PACK / "meta.json").read_bytes()).hexdigest(),
            "built_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    meta_path.write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    _log(f"→ {feat_path.relative_to(PROJECT)} (压缩 {feat_path.stat().st_size / 2**20:.0f} MiB, 展开 {feat.nbytes / 2**20:.0f} MiB) + {meta_path.name}")
    return 0


def cmd_build(a) -> int:
    feat_path, meta_path, out = _paths(a.stale)
    info = json.loads(meta_path.read_text(encoding="utf-8"))
    assert _sha(feat_path) == info["sha256"], "特征文件校验值与 feat_tf15.json 不一致 (传输损坏?)"
    base = Path(a.base_pack) if a.base_pack else BASE_PACK
    meta = json.loads((base / "meta.json").read_text(encoding="utf-8"))
    assert hashlib.sha256((base / "meta.json").read_bytes()).hexdigest() == info["base_meta_sha256"], \
        "基础包 meta 与导出时不一致 (日期 / 股票轴可能变了)"
    z = np.load(feat_path)
    shape, i0, blk = tuple(int(x) for x in z["shape"]), int(z["i0"]), z["feat"]
    assert shape == (len(meta["dates"]), len(meta["symbols"]), len(info["feature_names"])), shape
    feat = np.full(shape, np.nan, dtype=np.float32)
    feat[i0:i0 + len(blk)] = blk
    out.mkdir(parents=True, exist_ok=True)
    np.save(out / "feat_raw.tmp.npy", feat)
    os.replace(out / "feat_raw.tmp.npy", out / "feat_raw.npy")
    for name in ("labels.npy", "member.npy", "first_idx.npy", *sorted(x.name for x in base.glob("prior_raw_*.npy"))):
        shutil.copyfile(base / name, out / name)
    m2 = dict(meta)
    m2.update(round=out.parents[1].name, raw=False, feature_names=info["feature_names"],
              feature_source="候选一三种时间尺度 × 种子 0–4 的样本外因子值 (SPEC.4.34)", feature_transform=info["transform"],
              feature_sources=info["sources"], common_first=info["common_first"], common_end=info["common_end"],
              train_start=info["train_start"], base_pack=str(base), built_at=time.strftime("%Y-%m-%dT%H:%M:%S"))
    (out / "meta.json.tmp").write_text(json.dumps(m2, ensure_ascii=False), encoding="utf-8")
    os.replace(out / "meta.json.tmp", out / "meta.json")
    _log(f"{m2['round']} 训练包完成 → {out}; 训练首日 {info['train_start']}, 共同末日 {info['common_end']}")
    return 0


def cmd_check(a) -> int:
    """抽查: 由一级原始预测重算若干 (日期, 特征) 的截面百分位, 与训练包逐值比对; 共同末日之后全空; 标签 / 成分与 r8x 逐字节相同。"""
    _, meta_path, out = _paths(a.stale)
    info = json.loads(meta_path.read_text(encoding="utf-8"))
    meta = json.loads((out / "meta.json").read_text(encoding="utf-8"))
    dates = pd.to_datetime(meta["dates"])
    feat = np.load(out / "feat_raw.npy", mmap_mode="r")
    member = np.load(out / "member.npy")
    for name in ("labels.npy", "member.npy", "first_idx.npy"):
        assert _sha(out / name) == _sha(BASE_PACK / name), f"{name} 与 r8x 不同"
    rng = np.random.default_rng(0)
    end = pd.Timestamp(info["common_end"])
    i_end = int(dates.searchsorted(end))
    assert np.isnan(np.asarray(feat[i_end + 1:])).all(), "共同末日之后仍有特征值"
    cand = np.nonzero((dates >= pd.Timestamp(info["common_first"])) & (dates <= end))[0]
    n_bad = 0
    for src in rng.choice(info["sources"], size=6, replace=False):
        df = pd.read_parquet(ROUNDS.joinpath(src["round"], *SP, f"Y{rng.choice(range(2016, 2027))}", f"s{src['seed']}.parquet"),
                             columns=["date", "symbol", "pred"])
        df = df[df["date"] <= end]
        j = info["feature_names"].index(src["feature"])
        for d in rng.choice(df["date"].unique(), size=3, replace=False):
            x = df[df["date"] == d]
            di = int(dates.get_loc(pd.Timestamp(d)))
            col = np.full(len(meta["symbols"]), np.nan, dtype=np.float32)
            col[pd.Index(meta["symbols"]).get_indexer(x["symbol"])] = x["pred"].to_numpy(dtype=np.float32)
            exp = cs_rank(col, member[di])
            got = np.asarray(feat[di, :, j])
            same = np.array_equal(np.isnan(exp), np.isnan(got)) and np.allclose(exp[~np.isnan(exp)], got[~np.isnan(got)])
            n_bad += not same
            print(f"  {src['feature']} {pd.Timestamp(d).date()}: {'一致' if same else '不一致'} (有值 {int((~np.isnan(got)).sum())} 只)")
    assert cand.size and n_bad == 0, f"{n_bad} 处不一致"
    _log("抽查通过: 18 个 (日期, 特征) 与一级预测重算一致; 共同末日之后全空; 标签 / 成分 / 首日下标与 r8x 相同")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for n in ("export", "build", "check"):
        q = sub.add_parser(n)
        q.add_argument("--stale", action="store_true", help="冒烟: 用未延伸轮次 (到 2026-08-17), 产物加 _stale")
        if n == "export":
            q.add_argument("--base-rounds", action="store_true", help="用未延伸轮次但按正式名输出 (先训模型年 ≤2025)")
        if n == "build":
            q.add_argument("--base-pack", default=None, help="r8x 训练包目录 (默认研究目录内)")
    a = ap.parse_args(argv)
    return {"export": cmd_export, "build": cmd_build, "check": cmd_check}[a.cmd](a)


if __name__ == "__main__":
    raise SystemExit(main())
