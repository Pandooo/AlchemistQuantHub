"""试算样本清单 (SPEC §3 / §4.1): 上榜票-日 + 每日 100 只对照, 连同标签与当日状态。

从项目根运行:
    PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/sample.py
    PYTHONPATH=$PWD .venv/bin/python3 factor/panyue/lhb_l2_fingerprint/exploration/sample.py expand   # 未上榜对照扩到每市场每天 500 只 (§4.18), 原 100 只保留为子集
产出 (非持久, 不入 git): logs/runs/lhb_l2_trial/bags.parquet; expand → bags500.parquet (不改 bags.parquet)
"""

from __future__ import annotations

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.matrix import MatrixAdapter

warnings.filterwarnings("ignore")

# 全周期 (SPEC §4.9): L2 事实源里整月建好的月份。事实源往后补建时, 只改 LAST_MONTH 再跑一遍 —— 已在清单里的日期原样保留, 只追加新日期。
# 实际进入样本的交易日还受 NAS 上 L2 是否已建好限制, 由 extract.py 逐日核对。
FIRST_MONTH, LAST_MONTH = "2021-08", "2026-03"   # 2021-07-23 是沪市逐笔委托首日; 整月从 2021-08 起 (SPEC §4.15)
START, END = str(pd.Period(FIRST_MONTH, freq="M").start_time.date()), str(pd.Period(LAST_MONTH, freq="M").end_time.date())
E1_BAGS = Path("logs/runs/lhb_l2_trial/bags_e1.parquet")   # E1 用过的 37 天样本, 原样沿用 (不重抽对照)
SEED = 20261113
N_CONTROL = 100
N_EXPAND = 500      # §4.18: 第一层是全市场, 对照不再受取数限制
SZ_PREFIX = ("000", "001", "002", "003", "300", "301")
SH_PREFIX = ("600", "601", "603", "605", "688", "689")
# 市场 → (米筐后缀, 代码前缀, L2 代码后缀, 第二板块的首位, 抽样种子附加项)。深市的种子不带附加项, 与此前逐日抽样完全一致
MARKETS = {"SZ": (".XSHE", SZ_PREFIX, ".SZ", "3", None), "SH": (".XSHG", SH_PREFIX, ".SH", "68", 1)}
GROUPS = ("inst", "connect", "lasa", "other")
EXTRA = ("quant",)   # 量化通道 (中金上海分公司 + 华鑫上海分公司) 是其他营业部的子集, 不参与「是否上榜」的判定
SIDES = ("buy", "sell")
OUT = Path("logs/runs/lhb_l2_trial")

Q = "ricequant_cn_eq_stock_quote_1d_"
STATE = {
    "close": Q + "close", "prev_close": Q + "prev_close", "high": Q + "high", "low": Q + "low",
    "limit_up": Q + "limit_up", "limit_down": Q + "limit_down", "turnover_amt": Q + "total_turnover",
    "turnover_rate": "ricequant_cn_eq_stock_turnover_1d_today",
    "float_shares": "ricequant_cn_eq_stock_shares_1d_circulation_a",
}


def _wide(ad: MatrixAdapter, name: str, start: str, end: str) -> pd.DataFrame:
    """读 matrix 并压成 日期 × 股票 (行情类 ann == biz)。"""
    m = ad.get_matrix(name, start=start, end=end)
    m = m.copy()
    m.index = pd.to_datetime(m.index.get_level_values(0))
    return m[~m.index.duplicated(keep="last")]


def _read(ad: MatrixAdapter, start: str, end: str) -> tuple[dict, dict]:
    st = {k: _wide(ad, v, start, end) for k, v in STATE.items()}
    lab = {f"{g}_{s}": _wide(ad, f"ricequant_cn_eq_stock_abnormal_seat_1d_{g}_{s}_amount", start, end) for g in GROUPS + EXTRA for s in SIDES}
    return st, lab


def _day_frame(day: pd.Timestamp, mk: str, st: dict, lab: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """某 (交易日, 市场) 的全部有成交股票 (带标签与是否上榜) 与未上榜股票池 (带 板块 × 成交额五分位 的分层)。"""
    suffix, prefix, _, board2, _ = MARKETS[mk]
    row = {k: v.loc[day] if day in v.index else pd.Series(dtype=float) for k, v in st.items()}
    df = pd.DataFrame(row)
    df = df[df.index.str.endswith(suffix) & df.index.str[:3].isin(prefix)]
    df = df[df["turnover_amt"] > 0]
    for k, v in lab.items():
        df[k] = v.loc[day].reindex(df.index) if day in v.index else np.nan
    df["is_listed"] = df[[f"{g}_{s}" for g in GROUPS for s in SIDES]].notna().any(axis=1)
    pool = df[~df["is_listed"]].copy()
    pool["board"] = np.where(pool.index.str.startswith(board2), "second", "main")   # 深市创业板 / 沪市科创板
    pool["tq"] = pool.groupby("board")["turnover_amt"].transform(lambda x: pd.qcut(x.rank(method="first"), 5, labels=False))
    return df, pool


def _derive(bags: pd.DataFrame) -> pd.DataFrame:
    bags["thscode"] = bags["symbol"].str[:6] + "." + bags["market"]
    bags["month"] = bags["date"].dt.strftime("%Y-%m")
    bags["ret"] = bags["close"] / bags["prev_close"] - 1
    bags["amplitude"] = (bags["high"] - bags["low"]) / bags["prev_close"]
    bags["ln_float_cap"] = np.log(bags["float_shares"] * bags["close"])
    bags["hit_limit"] = ((bags["high"] >= bags["limit_up"] - 1e-6) | (bags["low"] <= bags["limit_down"] + 1e-6)).astype(int)
    bags["up_day"] = (bags["ret"] >= 0).astype(int)
    for g in GROUPS + EXTRA:
        for s in SIDES:
            bags[f"share_{g}_{s}"] = bags[f"{g}_{s}"] / bags["turnover_amt"]
    return bags


def expand(n: int = N_EXPAND) -> None:
    """未上榜对照扩到每市场每天 n 只: 分层与原来相同 (板块 × 成交额五分位, 每格等量), 原有对照原样保留, 只在各格里补足差额。"""
    old = pd.read_parquet(OUT / "bags.parquet")
    st, lab = _read(MatrixAdapter(), START, END)
    had = old[~old["is_listed"]].groupby(["date", "market"])["symbol"].agg(set)
    parts, gone = [], 0
    for day, mk in sorted(set(zip(old["date"], old["market"]))):
        salt = MARKETS[mk][4]
        rng = np.random.default_rng([SEED, int(day.strftime("%Y%m%d")), n] + ([salt] if salt is not None else []))
        df, pool = _day_frame(day, mk, st, lab)
        mine = had.get((day, mk), set())
        gone += len(mine - set(pool.index))
        pick = []
        for _, cell in pool.groupby(["board", "tq"]):
            idx = cell.index.to_numpy()
            rest = idx[~np.isin(idx, list(mine))]
            need = n // 10 - (len(idx) - len(rest))
            if need > 0:
                pick.extend(rng.choice(rest, size=min(need, len(rest)), replace=False).tolist())
        add = df[df.index.isin(pick)].copy()
        add["date"], add["market"] = day, mk
        add = add.reset_index()
        parts.append(add.rename(columns={add.columns[0]: "symbol"}))
    extra = _derive(pd.concat(parts, ignore_index=True))
    assert set(extra.columns) == set(old.columns), sorted(set(extra.columns) ^ set(old.columns))
    assert not extra["is_listed"].any()
    bags = pd.concat([old, extra[old.columns]], ignore_index=True).sort_values(["date", "symbol"], kind="stable", ignore_index=True)
    assert not bags.duplicated(["date", "thscode"]).any()
    bags.to_parquet(OUT / "bags500.parquet.tmp", index=False)
    (OUT / "bags500.parquet.tmp").replace(OUT / "bags500.parquet")
    per = bags[~bags["is_listed"]].groupby(["market", "date"]).size()
    print(f"原清单 {len(old)} 个票-日 (对照 {int((~old['is_listed']).sum())}); 新增对照 {len(extra)}; 合计 {len(bags)}")
    print("每市场每天的对照只数:", per.groupby(level=0).describe()[["min", "50%", "max"]].to_dict("index"))
    print(f"原有对照里按现在的 matrix 已不在未上榜股票池的 (标签或行情后来有修订): {gone} 个票-日, 原样保留")


def main() -> None:
    ad = MatrixAdapter()
    parts = []
    old = pd.read_parquet(OUT / "bags.parquet") if (OUT / "bags.parquet").exists() else None
    e1 = pd.read_parquet(E1_BAGS) if E1_BAGS.exists() and old is None else None   # 已有清单里本来就含 E1 的 37 天
    e1_days = set(e1["date"].unique()) if e1 is not None else set()
    done = set()
    if old is not None:
        if "market" not in old.columns:
            old["market"] = "SZ"                                                   # 此前只有深市
        done = set(zip(old["date"], old["market"]))                                # 已在清单里的 (日期, 市场) 不重抽
    # 整段一次读完 (每次读 matrix 约 20 秒, 按月读要几百次); 抽样逐日独立, 与怎么分批读无关
    for start, end in ((START, END),):
        st, lab = _read(ad, start, end)
        days = st["turnover_amt"].dropna(how="all").index
        print(f"matrix 读完: {len(days)} 个交易日 {days[0].date()} ~ {days[-1].date()}", flush=True)
        for day, (mk, (_, _, _, _, salt)) in ((d, m) for d in days for m in MARKETS.items()):
            if day.to_datetime64() in e1_days or (day, mk) in done:
                continue
            rng = np.random.default_rng([SEED, int(day.strftime("%Y%m%d"))] + ([salt] if salt is not None else []))   # 逐日、逐市场独立抽样
            df, pool = _day_frame(day, mk, st, lab)   # 对照: 未上榜, 按 板块 × 成交额五分位 分层, 每格等量
            per_cell = N_CONTROL // 10
            pick = []
            for _, cell in pool.groupby(["board", "tq"]):
                idx = cell.index.to_numpy()
                pick.extend(rng.choice(idx, size=min(per_cell, len(idx)), replace=False).tolist())
            keep = df[df["is_listed"] | df.index.isin(pick)].copy()
            keep["date"] = day
            keep["market"] = mk
            parts.append(keep.reset_index().rename(columns={"index": "symbol"}))
    if not parts:
        print("没有新日期, 清单不变"); return
    bags = pd.concat(parts, ignore_index=True)
    if e1 is not None:
        keep_cols = [x for x in bags.columns if x in e1.columns]
        bags = pd.concat([bags, e1[keep_cols]], ignore_index=True)
    bags = bags.rename(columns={bags.columns[0]: "symbol"}) if "symbol" not in bags.columns else bags
    bags = _derive(bags)
    if old is not None:
        assert set(bags.columns) == set(old.columns), (sorted(set(bags.columns) ^ set(old.columns)))
        print(f"追加 {bags['date'].nunique()} 个新交易日 {len(bags)} 个票-日; 原有 {old['date'].nunique()} 天 {len(old)} 个票-日原样保留")
        bags = pd.concat([old, bags[old.columns]], ignore_index=True).sort_values(["date", "symbol"], kind="stable", ignore_index=True)
    OUT.mkdir(parents=True, exist_ok=True)
    bags.to_parquet(OUT / "bags.parquet.tmp", index=False)
    (OUT / "bags.parquet.tmp").replace(OUT / "bags.parquet")

    g = bags.groupby(["month", "is_listed"]).agg(票日=("thscode", "size"), 交易日=("date", "nunique"), 股票数=("thscode", "nunique"))
    print(g.to_string())
    lst = bags[bags["is_listed"]]
    print("\n上榜票-日 各类席位占成交额 (买入榜 / 卖出榜) 的分位:")
    print(lst[[f"share_{g}_{s}" for g in GROUPS for s in SIDES]].describe(percentiles=[.5, .75, .9]).round(4).loc[["mean", "50%", "75%", "90%"]].to_string())
    print("\n该类席位进入前五的上榜票-日占比:", (lst[[f"share_{g}_{s}" for g in GROUPS for s in SIDES]] > 0).mean().round(3).to_dict())
    print("状态缺失:", bags[["ret", "amplitude", "turnover_rate", "ln_float_cap"]].isna().sum().to_dict(), "| 每日票数", bags.groupby("date").size().describe()[["min", "50%", "max"]].to_dict())


if __name__ == "__main__":
    expand() if sys.argv[1:] == ["expand"] else main()
