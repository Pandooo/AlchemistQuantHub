"""通联真值样本 (15 个月) 对照工具。

子命令:
  convert <样本目录>   把 14 张表的 CSV 转成 .data/tmp/tonglian_truth/<表>.parquet (date, symbol, 各列; 只做格式转换)
  der                  本地 DER matrix vs 通联 DER 真值: 逐日截面 Spearman / Pearson, 按列汇总
  h2l                  本地 H2L score (r2/r4) vs 通联 H2L 真值: 逐日截面 Spearman, 按因子汇总

真值只用于对照 (align), 不进因子计算。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
PROJ = Path(__file__).resolve().parents[1]
TRUTH = ROOT / ".data/tmp/tonglian_truth"
OUT = PROJ / "rounds/r6/align"
TABLES = [f"EQU_H2L_FACTOR_T{i}" for i in range(1, 5)] + [f"HF_DAILY_DER_TABLE_{i}" for i in range(1, 10)] + ["HF_DAILY_AUCTION_TABLE"]
DROP = {"ID", "TICKER_SYMBOL", "TRADE_DATE", "UPDATE_TIME", "EXCHANGE_CD"}


def _symbol(code: pd.Series) -> pd.Series:
    c = code.astype(str).str.zfill(6)
    suf = np.where(c.str[0] == "6", ".XSHG", np.where(c.str[0].isin(["0", "3"]), ".XSHE", ""))
    return c + suf


def convert(src: str) -> None:
    TRUTH.mkdir(parents=True, exist_ok=True)
    src = Path(src)
    for t in TABLES:
        parts = []
        for f in sorted((src / t).glob(f"{t}_*.csv")):
            df = pd.read_csv(f, encoding="utf-8-sig", dtype={"TICKER_SYMBOL": str})
            df["date"] = pd.to_datetime(df["TRADE_DATE"])
            df["symbol"] = _symbol(df["TICKER_SYMBOL"])
            df = df[df["symbol"].str.contains(r"\.X")]
            cols = [c for c in df.columns if c not in DROP and c not in ("date", "symbol")]
            parts.append(df[["date", "symbol"] + cols])
        out = pd.concat(parts, ignore_index=True)
        out.to_parquet(TRUTH / f"{t}.parquet", index=False)
        print(t, out.shape, out["date"].min().date(), out["date"].max().date(), flush=True)
    info = {
        "h2l": pd.read_csv(src / "EQU_H2L_FACTOR_INFO.csv", encoding="utf-8-sig").to_dict("records"),
        "der": pd.read_csv(src / "HF_DAILY_DER_INFO.csv", encoding="utf-8-sig").to_dict("records"),
    }
    (TRUTH / "info.json").write_text(json.dumps(info, ensure_ascii=False, default=str), encoding="utf-8")


def truth_col(col: str, kind: str) -> pd.DataFrame:
    """单列真值宽表 (date × symbol)。kind = h2l | der。"""
    tabs = TABLES[:4] if kind == "h2l" else TABLES[4:]
    for t in tabs:
        p = TRUTH / f"{t}.parquet"
        import pyarrow.parquet as pq

        if col in pq.ParquetFile(p).schema_arrow.names:
            df = pd.read_parquet(p, columns=["date", "symbol", col])
            return df.pivot_table(index="date", columns="symbol", values=col, aggfunc="last")
    raise KeyError(col)


def xs_corr(a: pd.DataFrame, b: pd.DataFrame, min_n: int = 100) -> pd.DataFrame:
    """逐日截面相关 (a 本地, b 真值): spearman / pearson / 共同样本数 / 真值有值而本地缺的比例。"""
    days = a.index.intersection(b.index)
    cols = a.columns.intersection(b.columns)
    rows = []
    for d in days:
        x, y = a.loc[d, cols], b.loc[d, cols]
        m = x.notna() & y.notna() & np.isfinite(x) & np.isfinite(y)
        n = int(m.sum())
        miss = float((y.notna() & x.isna()).sum() / max(int(y.notna().sum()), 1))
        if n < min_n:
            rows.append((d, np.nan, np.nan, n, miss))
            continue
        rows.append((d, x[m].rank().corr(y[m].rank()), x[m].corr(y[m]), n, miss))
    return pd.DataFrame(rows, columns=["date", "spearman", "pearson", "n", "miss_local"]).set_index("date")


def _local_matrix(name: str) -> pd.DataFrame:
    from quant_core.matrix import MatrixAdapter

    df = MatrixAdapter().get_matrix(name, start="2020-01-01", end="2026-12-31", warn_stale=False)
    if isinstance(df.index, pd.MultiIndex):
        df = df.droplevel(0)
    df.index = pd.to_datetime(df.index)
    return df


def _summ(code: str, r: pd.DataFrame, **kw) -> dict:
    return {"code": code, **kw, "days": int(r["spearman"].notna().sum()), "spearman_med": r["spearman"].median(),
            "spearman_min": r["spearman"].min(), "pearson_med": r["pearson"].median(), "n_med": r["n"].median(),
            "miss_local_med": r["miss_local"].median()}


def der() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    names = sorted({p.name.removesuffix(".md") for p in (ROOT / ".data/matrix").glob("ugreen_cn_eq_stock_h2lder_1d_*")})
    rows = []
    for name in names:
        col = name.split("_1d_", 1)[1].upper()
        try:
            t = truth_col(col, "der")
        except KeyError:
            print("真值无此列", col)
            continue
        r = xs_corr(_local_matrix(name), t)
        rows.append(_summ(col, r))
        print(rows[-1], flush=True)
    pd.DataFrame(rows).sort_values("spearman_med").to_csv(OUT / "der_local_vs_truth.csv", index=False)


def h2l() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for rd in ("r4", "r2"):
        for sp in sorted((PROJ / f"rounds/{rd}/factors").glob("*/score.parquet")):
            code = sp.parent.name
            if any(r["code"] == code for r in rows):
                continue
            s = pd.read_parquet(sp)
            if isinstance(s.index, pd.MultiIndex):
                s = s.droplevel(0)
            s.index = pd.to_datetime(s.index)
            tcode = code.removeprefix("L2_TAIL_")
            try:
                t = truth_col(tcode, "h2l")
                kind = "h2l"
            except KeyError:
                t = truth_col(tcode, "der")
                kind = "der"
            r = xs_corr(s, t)
            rows.append(_summ(code, r, round=rd, truth_kind=kind))
            print(rows[-1], flush=True)
    pd.DataFrame(rows).sort_values("spearman_med").to_csv(OUT / "h2l_local_vs_truth.csv", index=False)


if __name__ == "__main__":
    {"convert": lambda: convert(sys.argv[2]), "der": der, "h2l": h2l}[sys.argv[1]]()
