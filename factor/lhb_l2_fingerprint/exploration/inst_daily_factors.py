"""机构买卖差 · 三种训练方式 × 三档平滑的因子值 (SPEC §4.31 / §6.3, E30b)。

训练方式 (强度来源, 都在 research 结果域):
    YR   按年滚动 (§4.27, 过去 2 年训练 → 应用下一年)          strength_inst_{buy,sell}.parquet
    HTD  逐日重训, 全历史到前一交易日                          inst_daily_htd/strength_inst_{buy,sell}.parquet
    Y1   逐日重训, 前 365 自然日                               inst_daily_y1/strength_inst_{buy,sell}.parquet
因子值 = ln(机构买入强度) − ln(机构卖出强度) 在过去 N 个交易日的均值 (N = 1 / 5 / 20; 窗口内任一日缺失则为空), 同 §6。

从项目根运行:
    PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/inst_daily_factors.py
产出: rounds/r19/factors/LHBFP_INST_NET_<方式>_N<n>/score.parquet (沪深300 回测轮);
      rounds/r20/factors/... 为指向 r19 的链接 (中证500 回测轮); 两轮的 sweep_config.json
之后:
    sweep_bt.py --round-dir factor/panyue/lhb_l2_fingerprint/rounds/r19 --universe hs300  --rebalance-mode fixed_interval --rebalance-period 20 --n-groups 20 --prefix LHBFP_INST_NET_
    sweep_bt.py --round-dir factor/panyue/lhb_l2_fingerprint/rounds/r20 --universe csi500 --rebalance-mode fixed_interval --rebalance-period 20 --n-groups 20 --prefix LHBFP_INST_NET_
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
RES = ROOT / ".data/factor/result/research/panyue/lhb_l2_fingerprint"
RDS = ROOT / "factor/panyue/lhb_l2_fingerprint/rounds"
SRC = {"YR": RES, "HTD": RES / "inst_daily_htd", "Y1": RES / "inst_daily_y1"}
NS = (1, 5, 20)
ROUNDS = {"r19": "hs300", "r20": "csi500"}


def main(tags: list[str]) -> None:
    for tag, d in SRC.items():
        if tags and tag not in tags:
            continue
        b, s = pd.read_parquet(d / "strength_inst_buy.parquet"), pd.read_parquet(d / "strength_inst_sell.parquet")
        b.index, s.index = pd.to_datetime(b.index), pd.to_datetime(s.index)
        net = np.log(b.where(b > 0)) - np.log(s.where(s > 0)).reindex(index=b.index, columns=b.columns)
        for n in NS:
            sc = net.rolling(n, min_periods=n).mean() if n > 1 else net
            sc = sc.where(net.notna().rolling(n, min_periods=n).sum() == n).astype(np.float32)
            sc.index.name, sc.columns.name = "date", "symbol"
            code = f"LHBFP_INST_NET_{tag}_N{n}"
            fd = RDS / "r19" / "factors" / code
            fd.mkdir(parents=True, exist_ok=True)
            sc.to_parquet(fd / "score.parquet")
            ld = RDS / "r20" / "factors" / code
            ld.mkdir(parents=True, exist_ok=True)
            if not (ld / "score.parquet").exists():
                (ld / "score.parquet").symlink_to(fd / "score.parquet")
            print(f"{code}: {sc.shape}, 有值 {float(sc.notna().values.mean()):.3f}", flush=True)
    for r, u in ROUNDS.items():
        (RDS / r / "sweep_config.json").write_text(json.dumps({"round": r, "universe": u, "rebalance_mode": "fixed_interval", "rebalance_period": 20, "n_groups": 20,
                                                               "engine": "lightbacktest", "spec": "SPEC.md §6.3 / §7.2", "scores": "rounds/r19"}, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1:])                                       # 可只算部分训练方式, 例如 `... YR`
