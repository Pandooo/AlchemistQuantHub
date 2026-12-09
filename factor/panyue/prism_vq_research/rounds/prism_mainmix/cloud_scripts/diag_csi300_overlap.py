"""Read-only: run the CSI300 weekly inference path for seed 0 on CPU and show which keys differ."""
import json
import os
import sys
from pathlib import Path
import numpy as np
import pandas as pd
import torch
here = Path(__file__).resolve().parent
sys.path.insert(0, str(here))
project, code_dir = Path(sys.argv[1]), Path(sys.argv[2])
os.environ["PRISM_R2_PROJECT"] = str(project)
sys.path.insert(0, str(code_dir))
import infer_latest_v3 as IL
import train_r2 as R2
import train_r4 as R4
rounds = project / "rounds"
pack, bars = rounds / "prism_px_allA_ext/cache/pack", rounds / "r8_bars/mainmix_allA_w5_ext"
ckdir, olddir = rounds / "r8_w5/checkpoints/h05_l20/style6/Y2026", rounds / "r8_w5/preds/h05_l20/style6/Y2026"
with np.load(here / "csi300_member_ext.npz") as z:
    override = z["member"]
torch.set_num_threads(8)
device = torch.device("cpu")
st = torch.load(ckdir / "stage2_s0.pt", map_location="cpu", weights_only=False)
gp = IL.LatestPack(pack, bars, st["norm"], None, R2, device, member_override=override)
R2.T1.seed_all(0)
length = 20 * max(1, gp.bars_per_day)
model = R4.E2EFactorModel(158, seq_len=length, pred_len=length, beta_from=st["beta_from"], split_at=st.get("split_at", 0),
                         detach_common=st.get("detach_common", False), n_aux=2, **st.get("model_opts", {}))
model.load_state_dict(st["model"], strict=True)
with torch.no_grad():
    result = R4.predict_e2e(model, gp)
old = pd.read_parquet(olddir / "s0.parquet").set_index(["date", "symbol"]).sort_index()
end = old.index.get_level_values("date").max()
new = result[result.date <= end].set_index(["date", "symbol"]).sort_index()
print("result rows", len(result), "days", result.date.nunique(), "first", str(result.date.min().date()), "last", str(result.date.max().date()))
print("old", len(old), "new<=end", len(new), "only_old", len(old.index.difference(new.index)), "only_new", len(new.index.difference(old.index)))
d = new.index.difference(old.index)
if len(d):
    print(pd.Series(d.get_level_values("date")).value_counts().sort_index().head(10))
print("new dtype", new.index.levels[0].dtype, new.index.levels[1].dtype, "old", old.index.levels[0].dtype, old.index.levels[1].dtype)
