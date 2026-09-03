import json
import pandas as pd
from pathlib import Path
S=Path("factor/panyue/us_abcm_research/rounds/r3")
out={"epochs":{},"nav":{},"final":{}}
for c in ["h10_equal_r2","h10_logcap_r2"]:
    K=S/f"checkpoints/stage1_diagnostic/h10_early_stop_ab_v0332/{c}/us_abcm_daily_r3_ohlcv_ohlc4_ex_atri/2019"
    D=S/f"results/stage1_diagnostic/h10_early_stop_ab_v0332/{c}/us_abcm_daily_r3_ohlcv_ohlc4_ex_atri/2019"
    rs=[json.loads(l) for l in open(K/"seed_990203.epoch_metrics.jsonl")]
    R=lambda f:[round(f(r),5) for r in rs]
    out["epochs"][c]={"best":rs[-1]["early_stop"]["best_epoch"],
      "trL":R(lambda r:r["train"]["total"]),"vaL":R(lambda r:r["validation"]["total"]),
      "eq":R(lambda r:r["validation"]["faithful_r2_equal"]),"lc":R(lambda r:r["validation"]["faithful_r2_logcap"]),
      "ic":R(lambda r:r["validation"]["alpha_ic_long"]),"ric":R(lambda r:r["validation"]["alpha_rankic_long"])}
    for m in ["hold_short","hold_long"]:
        nav=pd.read_parquet(D/f"group_diagnostics/{m}/group_nav.parquet")
        ls=pd.read_parquet(D/f"group_diagnostics/{m}/long_short_nav.parquet")
        key=f"{c}|{m}"
        out["nav"][key]={"dates":[str(x)[:10] for x in nav.index],
          "G01":[round(v,4) for v in nav["G01"]],"G10":[round(v,4) for v in nav["G10"]],
          "G20":[round(v,4) for v in nav["G20"]],
          "LS":[round(v,4) for v in (ls["long_short"] if "long_short" in ls else ls.iloc[:,-1])]}
        out["final"][key]=[round(float(nav[f"G{i:02d}"].iloc[-1]),4) for i in range(1,21)]
print(json.dumps(out,separators=(",",":")))
