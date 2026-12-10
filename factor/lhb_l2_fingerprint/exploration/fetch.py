"""按 (日期, 市场) 从 NAS 取样本股票的成交配对与撤单对 (SPEC §4.15)。只取数, 不重建「每笔委托一行」的中间表。

NAS 侧只读筛选 (同 extract.py), 结果流回本地缓存 logs/runs/lhb_l2_trial/nas_cache/:
深市 trade_pair_<日>.parquet / cancel_pair_<日>.parquet (与已有文件同名, 已有的跳过); 沪市 trade_pair_sh_<日>.parquet / cancel_pair_sh_<日>.parquet。

从项目根运行 (可分片并行):
    .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/fetch.py 0/4
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import extract as X  # noqa: E402
import intraday as I  # noqa: E402


def fetch(table: str, date: str, cols: list[str], syms: list[str], dst: Path) -> None:
    remote = f"{X.NAS_PY} - {X.NAS_AL2}/{table}/{table}_{date}.parquet {','.join(cols)} {','.join(syms)}"
    tmp = dst.with_suffix(".tmp")
    with open(tmp, "wb") as fh:
        r = subprocess.run(["ssh", "-o", "BatchMode=yes", X.NAS, remote], input=X.REMOTE_FILTER.encode(), stdout=fh, stderr=subprocess.PIPE, timeout=1800)
    if r.returncode != 0 or tmp.stat().st_size == 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"NAS 取数失败 {table} {date}: {r.stderr.decode()[-200:] or '没有这些股票的行'}")
    tmp.replace(dst)


def main() -> None:
    k, n = (int(x) for x in sys.argv[1].split("/"))
    bags = pd.read_parquet(I.OUT / "bags.parquet", columns=["date", "market", "thscode"])
    pairs = sorted({(d.strftime("%Y%m%d"), m) for d, m in zip(bags["date"], bags["market"])}, key=lambda x: (x[0] < "20230701", x[0] if x[0] >= "20230701" else str(99999999 - int(x[0])), x[1]))
    todo = [p for p in pairs if not all(f.exists() for f in I.cache_files(*p))]
    print(json.dumps({"分片": f"{k}/{n}", "全部": len(pairs), "待取": len(todo), "本片": len(todo[k::n])}, ensure_ascii=False), flush=True)
    for date, mk in todo[k::n]:
        t0 = time.time()
        syms = sorted(bags.loc[(bags["date"] == pd.Timestamp(date)) & (bags["market"] == mk), "thscode"].unique())
        f_tp, f_cp = I.cache_files(date, mk)
        try:
            if not f_tp.exists():
                fetch("trade_pair", date, X.TP_COLS, syms, f_tp)
            if not f_cp.exists():
                fetch("cancel_pair", date, X.CP_COLS, syms, f_cp)
            rec = {"date": date, "market": mk, "status": "ok", "股票": len(syms), "MB": round((f_tp.stat().st_size + f_cp.stat().st_size) / 1e6, 1), "秒": round(time.time() - t0, 1)}
        except Exception as e:  # noqa: BLE001  (单日失败不影响其余日期, 原因记进日志)
            rec = {"date": date, "market": mk, "status": str(e)[:300]}
        print(json.dumps(rec, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
