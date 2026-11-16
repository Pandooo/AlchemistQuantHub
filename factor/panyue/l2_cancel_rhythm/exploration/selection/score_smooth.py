"""算一批因子类的 score (与 r55 同参数, 不做后处理), 分片以便并行。
默认 = 326 个平滑变体 → rounds/r68 (E16); E19 滚动 VWAP 120 个: --factor-py .../factor_rolling_vwap.py --round-dir .../rounds/r69"""
import pathlib, sys, argparse
sys.path.insert(0, ".")
from quant_core.factor import FactorRunner
from quant_core.factor.factor_class_registry import load_factor_classes
ap = argparse.ArgumentParser(); ap.add_argument("--shard", default="0/1")
ap.add_argument("--factor-py", default="factor/panyue/l2_cancel_rhythm/exploration/factor_smooth_variants.py")
ap.add_argument("--round-dir", default="factor/panyue/l2_cancel_rhythm/rounds/r68"); a = ap.parse_args()
i, n = (int(x) for x in a.shard.split("/"))
cs = sorted(load_factor_classes(a.factor_py), key=lambda c: c.factor_code)
out = pathlib.Path(a.round_dir) / "factors"; out.mkdir(parents=True, exist_ok=True)
todo = [c for k, c in enumerate(cs) if k % n == i and not (out / c.factor_code / "score.parquet").exists()]
print(f"分片 {a.shard}: 待算 {len(todo)} / 本片 {len([1 for k in range(len(cs)) if k % n == i])}", flush=True)
if todo:
    FactorRunner(user="panyue", factor_name="l2_cancel_rhythm").run_many(
        todo, score_dir=out, start="2020-01-02", end="2026-03-31", universe="all_market", skip_post=["*"], progress_every=400)
print(f"分片 {a.shard} 完成: {len(list(out.glob('*/score.parquet')))} 个 score", flush=True)
