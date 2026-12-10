"""通联 DER 分钟线类公式记分表 (公式事实源在管线 data/pipeline/sources/ugreen/tonglian_der/formulas_min.py)。

用法: .venv/bin/python3 factor/panyue/tonglian_factors/exploration/der_min_formulas.py
      → rounds/r6/align/der_min_scorecard.csv (6 个抽样日逐列对 DER 真值)
"""
import sys
import warnings
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from data.pipeline.sources.ugreen.tonglian_der.formulas_min import FORMULAS  # noqa: E402
from der_lab import Lab  # noqa: E402

if __name__ == "__main__":
    warnings.filterwarnings("ignore")
    lab = Lab()
    rows = []
    for col, (status, ref, fn) in FORMULAS.items():
        if fn is None:
            rows.append({"col": col, "status": status, "ref": ref})
            continue
        r = lab.score(col, fn, verbose=False)
        rows.append({"col": col, "status": status, "ref": ref, "spearman_med": round(r.spearman.median(), 4),
                     "spearman_min": round(r.spearman.min(), 4), "pearson_med": round(r.pearson.median(), 4),
                     "scale_med": float(r.scale_med.median()), "cover": round(r.n.sum() / max(r.truth_n.sum(), 1), 4)})
        print(rows[-1], flush=True)
    out = Path(__file__).resolve().parents[1] / "rounds/r6/align/der_min_scorecard.csv"
    pd.DataFrame(rows).to_csv(out, index=False)
    print("写出", out)
