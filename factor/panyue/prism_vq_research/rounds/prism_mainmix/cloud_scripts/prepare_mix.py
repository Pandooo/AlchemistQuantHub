import argparse
import fcntl
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd

DOMAINS = {
    "csi500": "中证500", "csi800": "中证800", "chinext": "创业板",
    "dividend": "红利", "pharma": "医药", "consumer": "消费",
    "newenergy": "新能源", "manufacturing": "制造", "resource": "资源周期",
    "emerging": "新兴产业", "allA": None,
}


def atomic_json(path, value):
    tmp = path.with_suffix(".tmp.json")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def subset_array(source, target, columns):
    src = np.load(source, mmap_mode="r")
    if target.exists():
        out = np.load(target, mmap_mode="r")
        expected = (len(columns),) if src.ndim == 1 else (src.shape[0], len(columns), *src.shape[2:])
        assert out.shape == expected and out.dtype == src.dtype, target
        for i in (0, src.shape[0] // 2, src.shape[0] - 1) if src.ndim > 1 else ():
            np.testing.assert_array_equal(out[i], src[i, columns])
        return
    shape = (len(columns),) if src.ndim == 1 else (src.shape[0], len(columns), *src.shape[2:])
    tmp = target.with_suffix(".tmp.npy")
    dst = np.lib.format.open_memmap(tmp, mode="w+", dtype=src.dtype, shape=shape)
    if src.ndim == 1:
        dst[:] = src[columns]
    else:
        for start in range(0, src.shape[0], 256):
            stop = min(start + 256, src.shape[0])
            block = src[start:stop, columns]
            dst[start:stop] = block
            np.testing.assert_array_equal(dst[start:stop], block)
    dst.flush()
    del dst
    os.replace(tmp, target)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--kind", choices=("daily", "weekly", "m30"), required=True)
    args = parser.parse_args()
    rounds = args.project / "rounds"
    work = rounds / "prism_mainmix"
    work.mkdir(exist_ok=True)
    lock = (work / (args.kind + ".prepare.lock")).open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    base = rounds / "r3/cache/pack"
    meta = json.loads((base / "meta.json").read_text())
    domains = pd.read_parquet(rounds / "r3/inputs/domains_month_end.parquet")
    symbols = pd.Index(meta["symbols"])
    if args.kind != "daily":
        bar_root = "r8_bars" if args.kind == "weekly" else "r7_bars"
        scale = "w5" if args.kind == "weekly" else "m30"
        bar_source = rounds / bar_root / ("mainmix_allA_" + scale)
        bar_meta = json.loads((bar_source / "meta.json").read_text())
        assert bar_meta["dates"] == meta["dates"] and bar_meta["symbols"] == meta["symbols"]
    for key, domain in DOMAINS.items():
        ready = work / ("ready_" + key + "_" + args.kind + ".json")
        if ready.exists():
            print("READY", key, args.kind, flush=True)
            continue
        if domain is None:
            columns = np.arange(len(symbols))
        else:
            selected = set(domains.loc[domains.domain == domain, "symbol"])
            columns = np.flatnonzero(symbols.isin(selected))
            assert len(columns), domain
        target_symbols = symbols[columns].tolist()
        if args.kind == "daily":
            if domain is not None:
                pack = rounds / ("prism_px_" + key) / "cache/pack"
                pack.mkdir(parents=True, exist_ok=True)
                for source in base.glob("*.npy"):
                    target = pack / source.name
                    if source.name.startswith("prior_"):
                        if not target.exists():
                            target.symlink_to(os.path.relpath(source, pack))
                    else:
                        subset_array(source, target, columns)
                updated = dict(meta, symbols=target_symbols, subset_of="r3", subset_domain=domain)
                if "shape" in updated:
                    updated["shape"] = [len(meta["dates"]), len(columns), *updated["shape"][2:]]
                atomic_json(pack / "meta.json", updated)
                inputs = pack.parents[1] / "inputs"
                inputs.mkdir(exist_ok=True)
                subset_array(work / "inputs/industry_pack.npy", inputs / "industry_pack.npy", columns)
            scale = "d"
        else:
            if domain is not None:
                out = rounds / bar_root / ("mainmix_" + key + "_" + scale)
                out.mkdir(parents=True, exist_ok=True)
                subset_array(bar_source / "feat_bars.npy", out / "feat_bars.npy", columns)
                subset_array(bar_source / "first_idx_bar.npy", out / "first_idx_bar.npy", columns)
                updated = dict(bar_meta, symbols=target_symbols,
                               shape=[bar_meta["shape"][0], len(columns), bar_meta["shape"][2]],
                               subset_of=bar_source.name, subset_domain=domain)
                atomic_json(out / "meta.json", updated)
        atomic_json(ready, {"domain": domain, "key": key, "kind": args.kind, "symbols": len(columns),
                            "start": meta["dates"][0], "end": meta["dates"][-1], "source": "r3", "spec": "4.42"})
        print("BUILT", key, args.kind, len(columns), flush=True)


if __name__ == "__main__":
    main()
