"""SPEC.4.42: read-only r3/w5 -> incremental MAIN/MIX inference packs (2026-12-02).
CPU only; no training, raw access, matrix writes, normalization or automatic repair.
Run from AQH: python -B /ABS/extend_daily_weekly.py --project ABS --bundle ABS --kind daily|weekly
Budget: rawdaily ~1.6 GB + daily ~17 GB + weekly ~16 GB; original build time unknown,
all old features retained. Single process / 32 stocks; CPU/I/O runtime is host dependent.
A completed pack is immutable. Failures leave only unpublished ext staging files.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import importlib
import json
import os
from pathlib import Path
import shutil
import sys
import time

import numpy as np
import pandas as pd

FIELDS = ("open", "high", "low", "close", "adj_factor", "volume", "turnover", "suspended")
PRIOR = "prior_raw_style6_w20"
EXPECTED = (4526, 5443, 4597, 5467)
BP = BPW = None


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False).encode("utf-8")


def sha(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def bits(a, b, name):
    require(a.shape == b.shape and a.dtype == b.dtype and a.tobytes() == b.tobytes(),
            f"{name}: shape/dtype/bitwise mismatch")


def close(a, b, name, tol=1e-6, atol=1e-6):
    require(a.shape == b.shape, f"{name}: shape {a.shape} != {b.shape}")
    ok = (np.isnan(a) & np.isnan(b)) | np.isclose(a, b, rtol=tol, atol=atol)
    if not ok.all():
        ix = tuple(np.argwhere(~ok)[0])
        raise RuntimeError(f"{name}: {int((~ok).sum())} mismatches; first {ix}: {a[ix]} != {b[ix]} (NaN is not zero)")


def load_array(path, shape, dtype):
    a = np.load(path, mmap_mode="r", allow_pickle=False)
    require(a.shape == tuple(shape) and a.dtype == np.dtype(dtype), f"{path}: expected {shape}/{dtype}, got {a.shape}/{a.dtype}")
    return a


def axes(z, dates, symbols, name):
    require(z["dates"].tolist() == dates and z["symbols"].tolist() == symbols, f"{name}: date/symbol axis mismatch")


def describe(path):
    info = {"sha256": sha(path), "bytes": path.stat().st_size}
    if path.suffix == ".npy":
        a = np.load(path, mmap_mode="r", allow_pickle=False)
        info.update(shape=list(a.shape), dtype=str(a.dtype))
    else:
        with np.load(path, allow_pickle=False) as z:
            info["arrays"] = {k: {"shape": list(z[k].shape), "dtype": str(z[k].dtype)} for k in z.files}
    return info


def completed(out, files, inputhash=None):
    if not (out / "meta.json").exists():
        return None
    m = json.loads((out / "meta.json").read_text(encoding="utf-8"))
    checksum = m.pop("meta_sha256", None)
    require(checksum == hashlib.sha256(encoded(m)).hexdigest(), f"{out}: meta checksum mismatch")
    require(m.get("complete") is True and set(m.get("artifacts", {})) == set(files), f"{out}: incomplete artifact manifest")
    if inputhash is not None:
        require(m.get("inputhash") == inputhash, f"{out}: inputhash changed; refuse overwriting completed pack")
    for k, path in files.items():
        require(describe(path) == m["artifacts"][k], f"{path}: output shape/dtype/SHA mismatch")
    return m


def first_day(c):
    has = ~np.isnan(c)
    return np.where(has.any(0), has.argmax(0), len(c)).astype(np.int32)


def phase_features_from_first(o, h, l, c, v, vwap, n, first_phase, begin):
    D, S = c.shape
    out = np.full((D, S, len(BP.FEATURE_NAMES)), np.nan, dtype=np.float32)
    k0 = begin // n
    for p in range(n):
        rows = np.arange(p, D, n)
        if not len(rows):
            continue
        fi = np.clip(first_phase[p] - k0, 0, len(rows)).astype(np.int32)
        out[rows] = BP.alpha158_block(o[rows], h[rows], l[rows], c[rows], v[rows], vwap[rows], fi)
    return out


def feature_block(g, first, kind, start, phase_first=None):
    require(kind == "daily" or start % 5 == 0, "weekly start must preserve global phase modulo 5")
    x = {k: v[start:] for k, v in g.items()}
    o, h, l, c, v, amt, dead = BPW.daily_inputs(x)
    if kind == "weekly":
        require(phase_first is not None, "weekly extension needs full-history phase first indices")
        return phase_features_from_first(*BPW.aggregate(o, h, l, c, v, amt, 5), 5, phase_first, start)
    with np.errstate(invalid="ignore", divide="ignore"):
        vwap = x["turnover"] / x["volume"] * x["adj_factor"]  # preserve BP operation order
    vwap[dead] = np.nan
    return BP.alpha158_block(o, h, l, c, v, vwap, first - start)


def extend_features(path, old, raw, first, kind, phase_first=None):
    d0, s0, _ = old.shape
    D, S = raw["close"].shape
    start = max(0, d0 - 30 - (100 if kind == "daily" else 500))
    if kind == "weekly":
        start = start // 5 * 5
    out = np.lib.format.open_memmap(path, mode="w+", dtype="float32", shape=(D, S, 158))
    # Sequential date slabs, not a full in-memory cube; preserves NaN payloads too.
    for t in range(0, d0, 32):
        out[t:min(t + 32, d0), :s0] = old[t:t + 32]
    for lo, hi, begin in ((0, s0, start), (s0, S, 0)):
        for i in range(lo, hi, 32):
            j = min(i + 32, hi)
            arr = feature_block({k: v[:, i:j] for k, v in raw.items()}, first[i:j], kind, begin,
                                phase_first[:, i:j] if phase_first is not None else None)
            if i < s0:
                check = max(0, d0 - 30)
                close(old[check:d0, i:j], arr[check - begin:d0 - begin], f"{kind} overlap stocks {i}:{j}, dates {check}:{d0}")
                out[d0:, i:j] = arr[d0 - begin:]
            else:
                out[:, i:j] = arr
            print(f"{kind}: stocks {i}:{j}, warm-start={begin}", flush=True)
    for t in range(0, d0, 32):
        bits(out[t:min(t + 32, d0), :s0], old[t:t + 32], f"{kind} preserved rows {t}")
    out.flush()
    del out
    return start


def extend_labels(path, old, raw, dates):
    D, S = raw["close"].shape
    d0, s0, H = old.shape
    start = max(d0 - H, int(np.searchsorted(dates, "2026-01-01")))
    out = np.lib.format.open_memmap(path, mode="w+", dtype="float32", shape=(D, S, H))
    out[:] = np.nan
    for t in range(0, d0, 32):
        out[t:min(t + 32, d0), :s0] = old[t:t + 32]
    counts = {str(h): 0 for h in range(1, H + 1)}
    for lo, hi in ((0, s0), (s0, S)):
        for i in range(lo, hi, 32):
            j = min(i + 32, hi)
            c = BPW.daily_inputs({k: v[:, i:j] for k, v in raw.items()})[3]
            for h in range(1, H + 1):
                begin = start if i < s0 else 0
                with np.errstate(invalid="ignore", divide="ignore"):
                    y = (c[begin + h:] / c[begin + 1:D - h + 1] - 1).astype(np.float32)
                if i < s0:
                    n = d0 - begin
                    target = out[begin:d0, i:j, h - 1]
                    fill = np.isnan(target) & np.isfinite(y[:n]) & (np.arange(begin, d0)[:, None] + h >= d0)
                    target[fill] = y[:n][fill]
                    counts[str(h)] += int(fill.sum())
                    out[d0:D - h, i:j, h - 1] = y[n:]
                else:
                    out[:D - h, i:j, h - 1] = y
    for t in range(0, start, 32):
        end = min(t + 32, start)
        bits(out[t:end, :s0], old[t:end], f"labels preserved rows {t}")
    out.flush()
    del out
    return {"old_rows": [start, d0], "dates": [dates[start], dates[d0 - 1]], "old_symbols": s0,
            "rule": "only NaN -> finite, t+h >= old_D; no changes before 2026-01-01", "filled_by_horizon": counts}


def raw_daily(bundle, oldmeta, dates, symbols, member):
    d0, s0 = len(oldmeta["dates"]), len(oldmeta["symbols"])
    raw = {}
    ad = BP.MatrixAdapter(auto_update=False)
    with np.load(bundle / "daily_tail.npz", allow_pickle=False) as tail, np.load(bundle / "daily_new_symbols.npz", allow_pickle=False) as new:
        td = [d for d in dates if d >= "2026-08-03"]
        axes(tail, td, symbols, "daily_tail")
        axes(new, dates, symbols[s0:], "daily_new_symbols")
        ix = np.searchsorted(dates, td)
        overlap = ix < d0
        require(overlap.any() and np.array_equal(ix[~overlap], np.arange(d0, len(dates))), "tail overlap/extension is incomplete")
        for k in FIELDS:
            m = BP._flat(ad.get_matrix(BP.M[k], start=dates[0], end=dates[d0 - 1], columns=symbols[:s0], warn_stale=False))
            if k == "suspended":
                x = m.reindex(index=pd.to_datetime(dates[:d0]), columns=symbols[:s0]).to_numpy(dtype=np.float64)
            else:
                require(set(oldmeta["dates"]) <= set(m.index.strftime("%Y-%m-%d")) and set(symbols[:s0]) <= set(m.columns), f"{k}: old matrix axis missing; no fill/reindex repair")
                x = m.loc[pd.to_datetime(dates[:d0]), symbols[:s0]].to_numpy(dtype=np.float64)
            a, b = tail[k], new[k]
            require(a.shape == (len(td), len(symbols)) and b.shape == (len(dates), len(symbols) - s0) and a.dtype == b.dtype == np.dtype("float64"), f"{k}: NPZ shape/dtype mismatch")
            close(x[ix[overlap]], a[overlap, :s0], f"{k}: old matrix vs tail overlap", 1e-9, 0)
            close(b[ix], a[:, s0:], f"{k}: new-symbol vs tail", 1e-9, 0)
            g = np.empty(member.shape, dtype=np.float64)
            g[:d0, :s0], g[d0:, :s0], g[:, s0:] = x, a[~overlap, :s0], b
            raw[k] = g
    return raw


def run(project, bundle, kind):
    global BP, BPW
    root = project.parents[2]
    sys.path[:0] = [str(root), str(project / "exploration")]
    BP, BPW = importlib.import_module("build_pack"), importlib.import_module("build_pack_weekly")
    old = project / "rounds/r3/cache/pack"
    daily = project / "rounds/prism_px_allA_ext/cache/pack"
    rawpath = project / "rounds/prism_px_allA_ext/inputs/daily_full.npz"
    oldbar = project / "rounds/r8_bars/mainmix_allA_w5"
    out = daily if kind == "daily" else oldbar.with_name("mainmix_allA_w5_ext")
    dailyfiles = {n: daily / f"{n}.npy" for n in ("feat_raw", "labels", "member", "first_idx", PRIOR)}
    dailyfiles["daily_full"] = rawpath
    files = dailyfiles if kind == "daily" else {n: out / f"{n}.npy" for n in ("feat_bars", "first_idx_bar")}
    for p in [out, rawpath.parent]:
        require(not any(q.is_symlink() for q in [p, *p.parents] if q != project and q.is_relative_to(project)), f"{p}: symlink output forbidden")
    manifest = json.loads((bundle / "tail_manifest.json").read_text(encoding="utf-8"))
    sources = {"tail_manifest": bundle / "tail_manifest.json", "prior_ext": bundle / "prior_ext.npz",
               "implementation": Path(__file__).resolve(), "BP": Path(BP.__file__), "BPW": Path(BPW.__file__), "old_meta": old / "meta.json"}
    for name in ("member_ext.parquet", "daily_tail.npz", "daily_new_symbols.npz"):
        p, info = bundle / name, manifest["files"][name]
        require(p.stat().st_size == info["bytes"] and sha(p) == info["sha256"], f"{p}: tail_manifest SHA/size mismatch")
        sources[name] = p
    om = json.loads((old / "meta.json").read_text(encoding="utf-8"))
    frame = pd.read_parquet(bundle / "member_ext.parquet")
    dates, symbols = pd.DatetimeIndex(frame.index).strftime("%Y-%m-%d").tolist(), frame.columns.tolist()
    member = frame.to_numpy()
    d0, s0, D, S = len(om["dates"]), len(om["symbols"]), len(dates), len(symbols)
    require((d0, s0, D, S) == EXPECTED and dates[:d0] == om["dates"] and symbols[:s0] == om["symbols"], "r3/member_ext dimensions or historical axes mismatch")
    require(dates == sorted(set(dates)) and len(set(symbols)) == S and member.dtype == np.bool_, "invalid/duplicate axes or non-bool member")
    require((dates[0], dates[d0 - 1], dates[-1]) == ("2008-01-02", "2026-08-17", "2026-12-02"), "date coverage mismatch")
    require(manifest["new_symbols"] == symbols[s0:] and manifest["old_end"] == dates[d0 - 1] and manifest["end"] == dates[-1], "manifest axis mismatch")
    require(om["feature_names"] == list(BP.FEATURE_NAMES) and om["n_labels"] == 20 and om["raw"] is True, "old daily formula contract mismatch")
    oldarrays = {n: load_array(old / f"{n}.npy", shape, dtype) for n, shape, dtype in (
        ("feat_raw", (d0, s0, 158), "float32"), ("labels", (d0, s0, 20), "float32"),
        ("member", (d0, s0), "bool"), ("first_idx", (s0,), "int32"), (PRIOR, (d0, 6), "float32"))}
    bits(member[:d0, :s0], oldarrays["member"], "historical member")
    require(((oldarrays["first_idx"] >= 0) & (oldarrays["first_idx"] <= d0)).all(), "invalid old first_idx")
    sources.update({"old_" + n: old / f"{n}.npy" for n in oldarrays})
    with np.load(bundle / "prior_ext.npz", allow_pickle=False) as z:
        require(z["dates"].tolist() == dates, "prior_ext dates mismatch")
        prior, pm = z[PRIOR], json.loads(str(z["meta_style6"].item()))
    require(prior.shape == (D, 6) and prior.dtype == np.float32 and np.isfinite(prior[d0:]).all(), "prior extension shape/dtype/coverage invalid")
    bits(prior[:d0], oldarrays[PRIOR], "historical style6 prior")
    require(pm["columns"] == om["priors"]["style6"]["columns"] and pm["windows"]["20"] == om["priors"]["style6"]["windows"]["20"] and pm["last_daily_date"] >= "2026-12-01", "style6 metadata contract mismatch")
    if kind == "weekly":
        dm = completed(daily, dailyfiles)
        require(dm is not None and dm["dates"] == dates and dm["symbols"] == symbols, "daily ext must be complete and verified first")
        base = json.loads((oldbar / "meta.json").read_text(encoding="utf-8"))
        require(base["dates"] == om["dates"] and base["symbols"] == om["symbols"] and base["shape"] == [d0, s0, 158] and base["step_days"] == 5 and base["feature_names"] == om["feature_names"], "old weekly pack is incomplete or incompatible")
        ref = load_array(oldbar / "feat_bars.npy", (d0, s0, 158), "float32")
        oldfi = load_array(oldbar / "first_idx_bar.npy", (s0,), "int32")
        bits(oldfi, oldarrays["first_idx"], "weekly/daily first_idx")
        sources.update({"daily_meta": daily / "meta.json", **{"daily_" + k: v for k, v in dailyfiles.items()},
                        **{"oldbar_" + n: oldbar / n for n in ("meta.json", "feat_bars.npy", "first_idx_bar.npy")}})
        with np.load(rawpath, allow_pickle=False) as z:
            axes(z, dates, symbols, "daily_full")
            raw = {k: z[k] for k in FIELDS}
    else:
        base, ref, oldfi = om, oldarrays["feat_raw"], oldarrays["first_idx"]
        raw = raw_daily(bundle, om, dates, symbols, member)
    phase_first = None
    if kind == "weekly":
        o, h, l, c, v, amt, dead = BPW.daily_inputs(raw)
        cw = BPW.aggregate(o, h, l, c, v, amt, 5)[3]
        phase_first = np.zeros((5, len(symbols)), dtype=np.int32)
        for p in range(5):
            rows = np.arange(p, len(cw), 5)
            has = np.isfinite(cw[rows])
            phase_first[p] = np.where(has.any(0), has.argmax(0), len(rows))
        del o, h, l, c, v, amt, dead, cw
    fingerprints = {k: sha(p) for k, p in sources.items()}
    for name in ("member_ext.parquet", "daily_tail.npz", "daily_new_symbols.npz"):
        require(fingerprints[name] == manifest["files"][name]["sha256"], f"{name}: input changed while loading")
    if kind == "weekly":
        # 周线相位首根修复只改扩展脚本, 日线产物未受影响; 数据输入仍逐项严格一致
        require(all(dm["inputs"].get(k) == v for k, v in fingerprints.items()
                    if k in dm["inputs"] and k != "implementation"), "daily ext provenance differs from current sources; refuse mixing packs")
    fingerprints["matrix_values"] = {k: hashlib.sha256(memoryview(v).cast("B")).hexdigest() for k, v in raw.items()}
    inputhash = hashlib.sha256(encoded(fingerprints)).hexdigest()
    if completed(out, files, inputhash) is not None:
        print(f"SKIP verified complete {kind}: {out}", flush=True)
        return
    needed = D * S * (158 * 4 + (20 * 4 + 1 + 8 * 8 if kind == "daily" else 0)) + S * 4 + D * 6 * 4
    free = shutil.disk_usage(project).free
    print(f"Budget {kind}: new/staged {needed / 1e9:.2f} GB; free {free / 1e9:.2f} GB; 32-stock single CPU process; old production time unknown, old features NOT rebuilt", flush=True)
    require(needed * 1.05 <= free * .70, "insufficient disk safety margin (need <=70% free); no auto cleanup")
    stage = out / ".tmp"
    require(not stage.is_symlink(), f"{stage}: symlink staging forbidden")
    stage.mkdir(parents=True, exist_ok=True)
    require(not any(p.is_symlink() for p in stage.iterdir()), f"{stage}: symlink files forbidden")
    first = np.empty(S, dtype=np.int32)
    first[:s0] = oldfi
    first[s0:] = first_day(BPW.daily_inputs({k: v[:, s0:] for k, v in raw.items()})[3])
    featname, finame = ("feat_raw", "first_idx") if kind == "daily" else ("feat_bars", "first_idx_bar")
    start = extend_features(stage / f"{featname}.npy", ref, raw, first, kind, phase_first)
    np.save(stage / f"{finame}.npy", first)
    meta = dict(base)
    meta.update(dates=dates, symbols=symbols, D=D, S=S, shape=[D, S, 158], complete=True,
                built_at=time.strftime("%Y-%m-%dT%H:%M:%S"), inputhash=inputhash, inputs=fingerprints,
                extension={"kind": kind, "old_shape": [d0, s0, 158], "warm_start": start, "overlap_days": 30, "spec": "4.42"})
    if kind == "daily":
        meta["label_backfill"] = extend_labels(stage / "labels.npy", oldarrays["labels"], raw, dates)
        np.save(stage / "member.npy", member)
        np.save(stage / f"{PRIOR}.npy", prior)
        np.savez(stage / "daily_full.npz", dates=np.asarray(dates), symbols=np.asarray(symbols), **raw)
        meta.update(round="prism_px_allA_ext", priors={"style6": pm}, prior_windows=[20],
                    member_file=str(bundle / "member_ext.parquet"), member_from_inputs=True, prior_root=str(bundle))
    else:
        meta["base_round"] = "prism_px_allA_ext"
        # Old coverage summaries describe only the old axes; do not mislabel them as extended statistics.
        meta["old_coverage"] = {k: meta.pop(k) for k in ("dead_share", "member_mean_valid_days", "member_full_bar_share_by_year", "reconcile_daily") if k in meta}
    staged = {k: stage / p.name for k, p in files.items()}
    meta["artifacts"] = {k: describe(p) for k, p in staged.items()}
    require(all(sha(p) == fingerprints[k] for k, p in sources.items()), "input changed during build; refusing publication")
    meta["meta_sha256"] = hashlib.sha256(encoded(meta)).hexdigest()
    (stage / "meta.json").write_bytes(encoded(meta))
    for k, p in files.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        os.replace(staged[k], p)
    os.replace(stage / "meta.json", out / "meta.json")  # sole completion marker, published LAST
    print(f"DONE {kind}: {out}", flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--project", required=True, type=Path)
    ap.add_argument("--bundle", required=True, type=Path)
    ap.add_argument("--kind", required=True, choices=("daily", "weekly"))
    args = ap.parse_args()
    require(args.project.is_absolute() and args.bundle.is_absolute(), "--project and --bundle must be absolute")
    require(args.project.is_dir() and args.bundle.is_dir(), "project/bundle must already exist")
    with (args.bundle / "extend_daily_weekly.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)  # shared lock for daily + weekly
        run(args.project.resolve(), args.bundle.resolve(), args.kind)


if __name__ == "__main__":
    main()
