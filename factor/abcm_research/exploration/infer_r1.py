"""r4 Stage-1 推理 — 导出 32 因子 (16 alpha + 16 risk) 供华源对齐的 LightGBM 树模型作特征。

r4 训练只落 checkpoint, 未存任何 score。本脚本对每个 (dataset, model_year, seed):
  · oos  : 模型在 *验证年* (model_year - 1) 全部交易日上的 32 因子 → 树模型训练特征 + 标签
  · serving: 模型在 *部署年* (model_year) 全部交易日上的 32 因子 → 树模型预测 → 完整因子

PIT 安全: 每个推理日特征窗口仅用 <= 当日数据 (_window_norm 切窗); 用 checkpoint 内嵌 scaler (训练同口径)。

用法 (5090a):
  python infer_r4.py cache --round r4 --datasets daily,weekly --years 2018,2019 \
      --seeds 0,1,2,3,4 --scopes oos,serving --device cuda
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import torch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import factor_r1 as FM           # noqa: E402
import train_r1 as TR            # noqa: E402

# pack 缓存可能由 `python train_r1.py` (=__main__) 构建 → Pack 被 pickle 为 __main__.Pack。
# 注入使 torch.load 能命中下载的共享盘 pack (否则反序列化失败 → 触发本地重建 pack 的大内存拟合)。
sys.modules["__main__"].Pack = TR.Pack   # noqa: E402

FACTOR_COLS = [f"f{j:02d}" for j in range(FM.N_ALPHA + FM.N_RISK)]   # f00..f31 (16 alpha + 16 risk)


def _load_model(round_name: str, dataset: str, year: int, seed: int, device: torch.device):
    """加载 checkpoint → 重建 Stage1ModelR4 + 返回内嵌 scaler。"""
    ckpt = TR._round_dir(round_name) / "checkpoints" / "stage1" / dataset / str(year) / f"seed_{seed}.pt"
    if not ckpt.exists():
        raise FileNotFoundError(f"checkpoint 缺失: {ckpt}")
    payload = torch.load(ckpt, map_location="cpu", weights_only=False)
    cfg = payload["config"]
    model = FM.Stage1ModelR4(
        d_in=cfg["d_in"], d_model=cfg["d_model"], n_heads=cfg["n_heads"],
        dropout=cfg.get("dropout", FM.DROPOUT), n_alpha=cfg["n_alpha"], n_risk=cfg["n_risk"],
        block_pattern=tuple(cfg["block_pattern"]),
        risk_head_type=cfg.get("risk_head_type", "linear"),   # 截面变体 (xattn/hgraph) 按存档架构重建; 旧 checkpoint 无此键->linear
        pos_enc=cfg.get("pos_enc", False),                    # base 消解 xl_pos: 旧 checkpoint 无此键->False
        encoder_type=cfg.get("encoder_type", "xlstm"),        # base 消解 xl_gru: 旧 checkpoint 无此键->xlstm
    ).to(device)
    model.load_state_dict(payload["state_dict"], strict=True)
    model.eval()
    return model, payload["scaler"]


def _year_indices(pack: TR.Pack, year: int, seq_len: int) -> list[int]:
    """某自然年全部可推理交易日 (窗口完整 + 当日有可交易标的)。"""
    idxs = []
    for idx in range(len(pack.dates)):
        if idx - seq_len + 1 < 0:
            continue
        if int(pack.dates[idx].year) != int(year):
            continue
        if not bool(np.asarray(pack.tradeable[idx]).any()):
            continue
        idxs.append(idx)
    return idxs


def _build_windows(pack: TR.Pack, idxs: list[int], weekly_agg: bool) -> list[tuple]:
    """窗口构建 (慢的 numpy 聚合, 与 seed/模型无关) → [(idx, sym_idx, x_raw)]。
    按 (年,scope) 算一次, 跨 seed 复用 (原先每 seed 重做 _window_norm, 5× 浪费)。"""
    seq_len = TR.LOOKBACK_DAYS[pack.dataset]
    out: list[tuple] = []
    for idx in idxs:
        seq = np.arange(idx - seq_len + 1, idx + 1)
        sym_idx = np.flatnonzero(np.asarray(pack.tradeable[idx]))
        if len(sym_idx) == 0:
            continue
        x = TR._window_norm(pack.raw, seq, weekly_agg=weekly_agg)[sym_idx]   # [n, model_seq, 6]
        out.append((idx, sym_idx, x))
    return out


@torch.no_grad()
def _infer(model, pack: TR.Pack, scaler: dict, windows: list[tuple], device: torch.device) -> pd.DataFrame:
    """对预构建窗口推理 32 因子 (仅 scaler+forward, 每 seed 独立), 返回 long 表。"""
    amp = (TR._base_of(pack.dataset) == "intraday" and device.type == "cuda")
    frames: list[pd.DataFrame] = []
    for idx, sym_idx, x_raw in windows:
        x = FM._apply_scaler(x_raw, scaler)
        xt = torch.from_numpy(x).to(device)
        if amp:
            with torch.autocast("cuda", dtype=torch.bfloat16):
                all_f, _alpha, _risk = model(xt)
            all_f = all_f.float()
        else:
            all_f, _alpha, _risk = model(xt)
        arr = all_f.detach().cpu().numpy().astype(np.float32)               # [n, n_alpha+n_risk]
        df = pd.DataFrame(arr, columns=[f"f{j:02d}" for j in range(arr.shape[1])])  # 按模型实际因子数 (a10=20/16头=32/a24=48)
        df.insert(0, "order_book_id", [pack.symbols[i] for i in sym_idx])
        df.insert(0, "trade_date", pd.Timestamp(pack.dates[idx]))
        frames.append(df)
        del xt, all_f, _alpha, _risk                         # 释放每日张量, 防大票年 (2022 ~4000股/日) 累积 OOM
        if device.type == "mps":
            torch.mps.empty_cache()                          # MPS 无自动回收: 242 日不清缓存会累积到 ~19GB OOM
    if not frames:
        _nf = int(getattr(model, "n_alpha", FM.N_ALPHA)) + int(getattr(model, "n_risk", FM.N_RISK))
        return pd.DataFrame(columns=["trade_date", "order_book_id", *[f"f{j:02d}" for j in range(_nf)]])
    return pd.concat(frames, ignore_index=True)


def _parse_list(s: str) -> list[int]:
    out: list[int] = []
    for part in str(s).split(","):
        part = part.strip()
        if "-" in part:
            a, b = map(int, part.split("-")); out += list(range(a, b + 1))
        elif part:
            out.append(int(part))
    return sorted(set(out))


def cmd_cache(args: argparse.Namespace) -> int:
    device = torch.device(args.device if args.device != "auto"
                          else ("cuda" if torch.cuda.is_available() else "cpu"))
    datasets = [d.strip() for d in args.datasets.split(",") if d.strip()]
    years = _parse_list(args.years)
    seeds = _parse_list(args.seeds)
    scopes = [s.strip() for s in args.scopes.split(",") if s.strip()]
    rows = []
    for dataset in datasets:
        _lc = TR._losscfg_for(dataset)   # 复用训练 pack (raw 与 horizon 无关, 但按训练 short/long 命中缓存 pack, 免重建)
        pack = TR.build_pack(dataset, short_horizon=_lc.get("short_horizon", TR.SHORT),
                             long_horizon=_lc.get("long_horizon", TR.LONG))
        seq_len = TR.LOOKBACK_DAYS[dataset]
        weekly_agg = (TR._base_of(dataset) == "weekly")
        TR._log(args.round, f"infer build_pack {dataset} dates={len(pack.dates)} symbols={len(pack.symbols)}")
        for model_year in years:
            scope_idx = {
                "oos": _year_indices(pack, model_year - 1, seq_len),      # 验证年 Y-1
                "serving": _year_indices(pack, model_year, seq_len),      # 部署年 Y
            }
            win_cache: dict = {}   # scope -> windows: 按 (年,scope) 构建一次, 跨 seed 复用 (避免 5× 重做聚合)
            for seed in seeds:
                try:
                    model, scaler = _load_model(args.round, dataset, model_year, seed, device)
                except FileNotFoundError as e:
                    TR._log(args.round, f"infer SKIP {dataset} y{model_year} s{seed}: {e}")
                    continue
                for scope in scopes:
                    out_dir = TR._round_dir(args.round) / "results" / f"stage1_{scope}" / dataset / str(model_year)
                    out_dir.mkdir(parents=True, exist_ok=True)
                    out = out_dir / f"seed_{seed}_factors.parquet"
                    if out.exists() and not args.overwrite:
                        rows.append({"dataset": dataset, "year": model_year, "seed": seed, "scope": scope, "status": "cached"})
                        continue
                    if scope not in win_cache:
                        win_cache[scope] = _build_windows(pack, scope_idx[scope], weekly_agg)
                        TR._log(args.round, f"infer windows {dataset} y{model_year} {scope}: n={len(win_cache[scope])} (跨seed复用)")
                    df = _infer(model, pack, scaler, win_cache[scope], device)
                    df.to_parquet(out, index=False)
                    rows.append({"dataset": dataset, "year": model_year, "seed": seed, "scope": scope,
                                 "status": "ok", "rows": len(df), "dates": df["trade_date"].nunique() if len(df) else 0})
                    TR._log(args.round, f"infer {dataset} y{model_year} s{seed} {scope}: rows={len(df)} -> {out.name}")
                del model
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
    print(pd.DataFrame(rows).to_string(index=False))
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description="r4 Stage-1 推理: 导出 32 因子 oos/serving 产物")
    sub = p.add_subparsers(dest="cmd")
    c = sub.add_parser("cache")
    c.add_argument("--round", default="r1")
    c.add_argument("--datasets", default="daily,weekly")
    c.add_argument("--years", default="2018,2019")
    c.add_argument("--seeds", default="0,1,2,3,4")
    c.add_argument("--scopes", default="oos,serving")
    c.add_argument("--device", default="auto")
    c.add_argument("--overwrite", action="store_true")
    c.set_defaults(func=cmd_cache)
    args = p.parse_args()
    if not getattr(args, "func", None):
        p.print_help(); return 1
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
