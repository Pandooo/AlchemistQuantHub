"""通联 DER 公式实验台 (§13): 抽样日原料缓存 + 候选公式对 DER 真值的截面秩相关。

用法 (交互 / 脚本):
    from der_lab import Lab
    lab = Lab()                       # 默认 6 个抽样日
    lab.prepare()                     # 一次性缓存米筐 1 分钟线 + 日线上下文到 .data/tmp/tonglian_lab/
    d = lab.day("2024-05-20")         # dict: o h l c v a n (标的 × 240, 09:31..15:00) + 日线上下文
    lab.score("RSJ_RATIO", fn)        # fn(d) -> pd.Series(index=symbol); 返回逐日 spearman / pearson / n

只做研究对照; 正式计算落 data/pipeline。
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
LAB = ROOT / ".data/tmp/tonglian_lab"
TRUTH = ROOT / ".data/tmp/tonglian_truth"
RQ1M = ROOT / ".data/raw/ricequant/cn_cs_quote_1m"
DAYS = ["2020-01-14", "2021-03-16", "2022-07-15", "2023-01-13", "2024-05-20", "2025-03-17"]
DAILY = ["open", "close", "high", "low", "prev_close", "volume", "total_turnover", "limit_up", "limit_down"]


def _sym(s: pd.Series) -> pd.Series:
    return s.str.replace(".SZ", ".XSHE", regex=False).str.replace(".SH", ".XSHG", regex=False)


class Lab:
    def __init__(self, days: list[str] | None = None):
        self.days = [pd.Timestamp(d) for d in (days or DAYS)]
        LAB.mkdir(parents=True, exist_ok=True)

    # ---------- 缓存 ----------
    def prepare(self) -> None:
        import pyarrow.dataset as ds

        from quant_core.matrix import MatrixAdapter

        ma = MatrixAdapter()
        for day in self.days:
            f = LAB / f"m1_{day:%Y%m%d}.parquet"
            if not f.exists():
                d = ds.dataset(RQ1M / f"{day.year}.parquet")
                t = d.to_table(filter=(ds.field("datetime") >= day) & (ds.field("datetime") < day + pd.Timedelta(days=1))).to_pandas()
                t["symbol"] = _sym(t["secu_code"])
                t = t[t["symbol"].str.contains(r"\.X")].drop(columns="secu_code")
                t.to_parquet(f, index=False)
            g = LAB / f"d1_{day:%Y%m%d}.parquet"
            if not g.exists():
                cols = {}
                for k in DAILY:
                    m = ma.get_matrix(f"ricequant_cn_eq_stock_quote_1d_{k}", start=day, end=day, warn_stale=False)
                    if isinstance(m.index, pd.MultiIndex):
                        m = m.droplevel(0)
                    cols[k] = m.iloc[-1]
                for k in ("circulation_a", "total"):
                    m = ma.get_matrix(f"ricequant_cn_eq_stock_shares_1d_{k}", start=day - pd.Timedelta(days=400), end=day, warn_stale=False)
                    if isinstance(m.index, pd.MultiIndex):
                        m = m.droplevel(0)
                    cols["shares_" + k] = m.ffill().iloc[-1]
                pd.DataFrame(cols).to_parquet(g)
            print("ok", day.date(), flush=True)

    # ---------- 读取 ----------
    @lru_cache(maxsize=8)
    def day(self, day: str) -> dict:
        day = pd.Timestamp(day)
        t = pd.read_parquet(LAB / f"m1_{day:%Y%m%d}.parquet")
        # 09:31→0 ... 11:30→119, 13:01→120 ... 15:00→239
        hm = t["datetime"].dt.hour * 60 + t["datetime"].dt.minute
        t["k"] = np.where(hm <= 690, hm - 571, hm - 661)
        t = t[(t["k"] >= 0) & (t["k"] < 240)]
        syms = np.sort(t["symbol"].unique())
        idx = pd.Index(syms)
        out = {"symbols": idx, "date": day}
        si = idx.get_indexer(t["symbol"])
        for src, key in (("open", "o"), ("high", "h"), ("low", "l"), ("close", "c"), ("volume", "v"), ("total_turnover", "a"), ("num_trades", "n")):
            arr = np.full((len(idx), 240), np.nan)
            arr[si, t["k"].to_numpy()] = t[src].to_numpy(float)
            out[key] = arr
        dd = pd.read_parquet(LAB / f"d1_{day:%Y%m%d}.parquet").reindex(idx)
        for c in dd.columns:
            out[c] = dd[c].to_numpy(float)
        au = self.auction(day)
        if au is not None:
            au = au.reindex(idx)
            for c in au.columns:
                out["l2_" + c if not c.startswith("l2_") else c] = au[c].to_numpy(float)
        ex = self.extra(day).reindex(idx)
        for c in ex.columns:
            out[c] = ex[c].to_numpy(float)
        return out

    def extra(self, day: pd.Timestamp) -> pd.DataFrame:
        """米筐开盘集合竞价量额 (oa_v / oa_a, 与生产口径一致) + 昨日成交量 / 成交额。"""
        f = LAB / f"ex_{day:%Y%m%d}.parquet"
        if not f.exists():
            import pyarrow.dataset as ds

            from quant_core.matrix import MatrixAdapter

            t = ds.dataset(ROOT / f".data/raw/ricequant/cn_cs_open_auction/{day.year}.parquet").to_table(
                filter=(ds.field("date") >= day) & (ds.field("date") < day + pd.Timedelta(days=1)),
                columns=["secu_code", "volume", "total_turnover"]).to_pandas()
            t["symbol"] = _sym(t["secu_code"])
            ex = t.set_index("symbol")[["volume", "total_turnover"]].rename(columns={"volume": "oa_v", "total_turnover": "oa_a"})
            ma = MatrixAdapter()
            for k, nm in (("volume", "prev_volume"), ("total_turnover", "prev_turnover")):
                m = ma.get_matrix(f"ricequant_cn_eq_stock_quote_1d_{k}", start=day - pd.Timedelta(days=20), end=day, warn_stale=False)
                if isinstance(m.index, pd.MultiIndex):
                    m = m.droplevel(0)
                m.index = pd.to_datetime(m.index)
                ex = ex.join(m[m.index < day].iloc[-1].rename(nm), how="outer")
            ex.to_parquet(f)
        return pd.read_parquet(f)

    def auction(self, day: pd.Timestamp) -> pd.DataFrame | None:
        """逐笔成交里的开盘 / 收盘集合竞价量额 (开盘 = 09:30 前成交; 收盘 = 14:57 起成交) + 09:30 前最后成交价。"""
        f = LAB / f"auc_{day:%Y%m%d}.parquet"
        src = LAB / "l2" / f"trade_pair_{day:%Y%m%d}.parquet"
        if not f.exists():
            if not src.exists():
                return None
            import duckdb

            con = duckdb.connect()
            df = con.execute(f"""
                SELECT thscode,
                       sum(CASE WHEN trade_time_ms < 34200000 THEN trade_quantity END) AS oa_v,
                       sum(CASE WHEN trade_time_ms < 34200000 THEN trade_quantity * trade_price END) AS oa_a,
                       arg_max(CASE WHEN trade_time_ms < 34200000 THEN trade_price END, CASE WHEN trade_time_ms < 34200000 THEN trade_seq END) AS oa_p,
                       sum(CASE WHEN trade_time_ms >= 53820000 THEN trade_quantity END) AS ca_v,
                       sum(CASE WHEN trade_time_ms >= 53820000 THEN trade_quantity * trade_price END) AS ca_a,
                       sum(trade_quantity) AS l2_v, sum(trade_quantity * trade_price) AS l2_a, count(*) AS l2_n
                FROM '{src}' GROUP BY 1""").df()
            con.close()
            df["symbol"] = df["thscode"].str[:6] + df["thscode"].str[-2:].map({"SZ": ".XSHE", "SH": ".XSHG"})
            df.drop(columns="thscode").set_index("symbol").to_parquet(f)
        return pd.read_parquet(f)

    @lru_cache(maxsize=512)
    def truth(self, col: str) -> pd.DataFrame:
        import pyarrow.parquet as pq

        # 只查 DER 9 表 + 竞价表 (H2L 表有同名列, 如 UP_VOL_RATIO / RSJ_RATIO / TCV, 不能混);
        # DER 表优先, 竞价表最后 (竞价表的 VOLUME_RATIO 与 T7 同名, 字典里叫 VOLUME_RATIO_AUCTION)
        tabs = sorted(TRUTH.glob("HF_DAILY_DER_TABLE_*.parquet")) + [TRUTH / "HF_DAILY_AUCTION_TABLE.parquet"]
        if col.endswith("_AUCTION") or col.startswith("AUC_"):
            tabs, col = [TRUTH / "HF_DAILY_AUCTION_TABLE.parquet"], col.removesuffix("_AUCTION").removeprefix("AUC_")
        for p in tabs:
            if col in pq.ParquetFile(p).schema_arrow.names:
                df = pd.read_parquet(p, columns=["date", "symbol", col])
                df = df[df["date"].isin(self.days)]
                return df.pivot_table(index="date", columns="symbol", values=col, aggfunc="last")
        raise KeyError(col)

    # ---------- 评分 ----------
    def score(self, col: str, fn, verbose: bool = True) -> pd.DataFrame:
        t = self.truth(col)
        rows = []
        for day in self.days:
            d = self.day(f"{day:%Y-%m-%d}")
            with np.errstate(all="ignore"):
                v = fn(d)
                x = v if isinstance(v, pd.Series) else pd.Series(np.asarray(v, dtype=float), index=d["symbols"])
            y = t.loc[day] if day in t.index else pd.Series(dtype=float)
            x = x.reindex(y.index)
            m = x.notna() & y.notna() & np.isfinite(x)
            n = int(m.sum())
            sp = x[m].rank().corr(y[m].rank()) if n > 50 else np.nan
            pe = x[m].corr(y[m]) if n > 50 else np.nan
            ratio = (y[m] / x[m]).replace([np.inf, -np.inf], np.nan).median() if n > 50 else np.nan
            rows.append({"day": f"{day:%Y-%m-%d}", "spearman": sp, "pearson": pe, "n": n,
                         "truth_n": int(y.notna().sum()), "scale_med": ratio})
        r = pd.DataFrame(rows)
        if verbose:
            print(f"{col}: spearman 中位 {r.spearman.median():.4f} 最小 {r.spearman.min():.4f} | pearson 中位 {r.pearson.median():.4f} "
                  f"| 覆盖 {r.n.sum()}/{r.truth_n.sum()} | 真值/本地 中位 {r.scale_med.median():.4g}")
        return r


if __name__ == "__main__":
    Lab().prepare()
