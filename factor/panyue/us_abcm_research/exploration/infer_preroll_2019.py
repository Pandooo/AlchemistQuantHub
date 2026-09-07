#!/usr/bin/env python3
"""2019 预滚年出分 (SPEC 0.4.8, 用户 2026-09-06 授权 "租 5090 半小时补 2019")。

不改 train_r1.py (它参与 pack 的 code_sha256 指纹, 任何改动都会让既有 pack 被拒绝复用), 而是在外部:
  1. 复用 train_r1 的全部推理逻辑 (cmd_infer: checkpoint 校验 / 模型加载 / GPU pack / 原子写);
  2. 只把 serving 根目录改到 results/stage1_serving_preroll/<variant>/, 与 formal serving 物理隔离;
  3. 只对 2019 放行 _expected_serving_axes 的预滚年门禁 (2019 模型训至 2017、验证 2018, 对 2019 为样本外)。
产物: stage1_serving_preroll/<variant>/2019/seed_<s>_{score.parquet, weak.npz, meta.json}; 只供 Stage-2 比例历史 / raw96 / 2020 长树训练, 不进任何回测与 formal。

用法: python infer_preroll_2019.py --path daily|weekly [--device cuda|cpu]
"""
import argparse, sys, types
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import train_r1 as TR


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--path", choices=("daily", "weekly"), required=True)
    ap.add_argument("--round", dest="round_name", default="r4")   # 0.5.0: r4 流动性域
    ap.add_argument("--device", default=None)
    ap.add_argument("--trust-stored-pack-digest", action="store_true",
                    help="跨平台重算 pack canonical 摘要不一致时 (daily pack 在 macOS/arm 上重算 ≠ 存储), 以存储摘要为准; "
                         "前提: 存储摘要 == 该路径全部 2019 checkpoint manifest 记录的 pack sha (脚本内强制核验)。仅研究性 2019 出分使用。")
    a = ap.parse_args()
    TR.configure_runtime(path=a.path, round_name=a.round_name)
    if a.trust_stored_pack_digest:
        import torch
        pk = torch.load(TR.PACK_PATH, map_location="cpu", weights_only=False); stored = pk["pack_sha256"]
        for seed in TR.FM.SEEDS:
            ck = torch.load(TR._ckpt_path(TR.FIRST_MODEL_YEAR, seed), map_location="cpu", weights_only=False)
            man = ck.get("manifest", {}); ck_sha = man.get("pack_sha256") if isinstance(man, dict) else None
            if ck_sha != stored:
                raise SystemExit(f"拒绝信任: 2019 seed {seed} checkpoint 记录的 pack sha {str(ck_sha)[:12]} != pack 存储摘要 {stored[:12]}")
        recomputed = TR._pack_content_sha256({k: v for k, v in pk.items() if k != "pack_sha256"})
        TR._log(f"pack 摘要: 存储 {stored[:12]} / 本地重算 {recomputed[:12]} / 3 个 2019 checkpoint manifest 均 = 存储 → 以存储摘要为准 (跨平台重算差异, SPEC 0.4.8)")
        TR._pack_content_sha256 = lambda payload, _s=stored: _s
        del pk
    TR.SERVING_ROOT = TR.ROUND_DIR / "results" / "stage1_serving_preroll" / TR.VARIANT
    TR._expected_serving_axes = lambda pack, year: TR._expected_inference_axes(pack, year, allow_preroll_diagnostic=(year == TR.FIRST_MODEL_YEAR))
    TR._log(f"preroll infer: path={a.path} → {TR.SERVING_ROOT}")
    ns = types.SimpleNamespace(years=str(TR.FIRST_MODEL_YEAR), device=a.device, path=a.path, round_name=a.round_name, head_ablation=None)
    return TR.cmd_infer(ns)


if __name__ == "__main__":
    raise SystemExit(main())
