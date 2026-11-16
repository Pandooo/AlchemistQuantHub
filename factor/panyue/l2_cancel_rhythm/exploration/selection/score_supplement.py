"""补算 3 个基准格因子的 score (与 r55 同参数: 2020-01-02→2026-03-31, all_market, skip_post=*)。"""
import pathlib, sys
sys.path.insert(0, ".")
from quant_core.factor import FactorRunner
from quant_core.factor.factor_class_registry import load_factor_classes
CODES = ["L2C3_TINY_ALL_AVGAMT", "L2C3_TINY_ALL_CNT", "L2C3_TINY_ALL_AMT"]
cs = [c for c in load_factor_classes("factor/panyue/l2_cancel_rhythm/exploration/factor_grid_full.py") if c.factor_code in CODES]
print("待算:", [c.factor_code for c in cs])
out = pathlib.Path("factor/panyue/l2_cancel_rhythm/rounds/r67/factors"); out.mkdir(parents=True, exist_ok=True)
r = FactorRunner(user="panyue", factor_name="l2_cancel_rhythm")
res = r.run_many(cs, score_dir=out, start="2020-01-02", end="2026-03-31", universe="all_market", skip_post=["*"], progress_every=200)
for k, v in (res or {}).items(): print(" ", k, "→", v)
