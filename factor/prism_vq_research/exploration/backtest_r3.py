"""r3 回测驱动 (SPEC.4.7): 月频用法检验, 云端多进程并行。

子命令:
  hs300-monthly  r2 的周度 / 双周 / 月度标签打分一律按月调仓 (月末出信号, 次月首个交易日收盘调仓),
                 沪深300 域内等权为基准 → rounds/r3/hs300_monthly/<config>/<variant>/g{10,20}/
  decay          月末打分对其后第 1–4 周收益与 5 / 10 / 20 日累计收益的秩相关 → rounds/r3/decay/
  domains        全 A 重训的周度打分 (rounds/r3/preds/h05_l20/style6) 在宏观风格研究的 18 个域内按月调仓,
                 域内等权为基准 → rounds/r3/domains/<域>/g{10,20}/ (域成分 = rounds/r3/inputs/domains_month_end.parquet)

股票池 = r2 训练包里逐日的沪深300 成分 (rounds/r2/cache/pack, 与打分同源);
行情走 MatrixAdapter, 每个进程内缓存复用 (逐位一致, 见经验 batch-score-backtest-data-loader-cache)。
"""

from __future__ import annotations

import argparse
import json
import os
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd

ROOT_R = Path(__file__).resolve().parents[1] / "rounds"
R2, R3 = ROOT_R / "r2", ROOT_R / "r3"
CONFIGS = ("h05_l20", "h10_l20", "h20_l20")
VARIANTS = ("jkp13", "rq10", "style6")
START = "2016-01-04"
CLOSE, ADJ = "ricequant_cn_eq_stock_quote_1d_close", "ricequant_cn_eq_stock_quote_1d_adj_factor"
_CACHE: dict[str, pd.DataFrame] = {}


def _log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _loader(name: str) -> pd.DataFrame:
    if name not in _CACHE:
        from quant_core.matrix import MatrixAdapter
        _CACHE[name] = MatrixAdapter().get_matrix(name, start="2015-06-01", end="2026-12-31", warn_stale=False)
    return _CACHE[name]


def hs300_member() -> pd.DataFrame:
    pack = R2 / "cache" / "pack"
    meta = json.loads((pack / "meta.json").read_text(encoding="utf-8"))
    return pd.DataFrame(np.load(pack / "member.npy"), index=pd.to_datetime(meta["dates"]), columns=meta["symbols"])


def load_score(c: str, v: str) -> pd.DataFrame:
    df = pd.read_parquet(R2 / "preds" / c / v / "oos_ensemble.parquet")
    return df.pivot(index="date", columns="symbol", values="pred").sort_index()


def monthly_params(end: str, n_groups: int, universe: str, start: str = START):
    from quant_core.factor.backtest import FactorScoreBacktestParams
    return FactorScoreBacktestParams(
        rebalance_mode="month_end", rebalance_period=21, entry_lag=1, n_groups=n_groups, direction="high",
        fuzzy_rebalance_start=False, universe=universe, benchmark="equal_weight", start=start, end=end,
        winsorize_sigma=None, standardize="rank_pct", neutralize_industry=False, exclude_st=True,
        exclude_suspended=True, exclude_untradeable=True, min_listing_days=None, constraints="optimistic",
        engine="lightbacktest", barra_fields=None, close_field=CLOSE, adj_factor_field=ADJ,
    )


def _bt_one(c: str, v: str, groups: tuple[int, ...]) -> str:
    os.environ.setdefault("OMP_NUM_THREADS", "2")
    from quant_core.factor.backtest import run_score_backtest
    score = load_score(c, v)
    uni = hs300_member().reindex(index=score.index, columns=score.columns).fillna(False).astype(bool)
    end = str(score.index.max().date())
    for g in groups:
        out = R3 / "hs300_monthly" / c / v / f"g{g}"
        if (out / "summary.parquet").exists():
            continue
        out.mkdir(parents=True, exist_ok=True)
        t0 = time.time()
        run_score_backtest(score, out, monthly_params(end, g, "hs300"), target_universe=uni,
                           data_loader=_loader, write_charts=False)
        _log(f"{c} {v} g{g} 完成 {time.time() - t0:.0f}s")
    return f"{c}/{v}"


def cmd_hs300_monthly(a) -> int:
    jobs = [(c, v) for c in a.configs for v in a.variants]
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        futs = {ex.submit(_bt_one, c, v, tuple(a.n_groups)): (c, v) for c, v in jobs}
        for f in as_completed(futs):
            _log(f"结束 {f.result()}")
    return 0


DOMAIN_SLUG = {"沪深300": "hs300", "中证500": "csi500", "中证1000": "csi1000", "中证800": "csi800", "中证2000": "csi2000",
               "全市场": "all_market", "创业板": "chinext", "科创板": "star", "科技": "tech", "医药": "pharma",
               "消费": "consumer", "新能源": "new_energy", "制造": "manufacturing", "资源周期": "resources",
               "军工": "defense", "金融地产": "finance_re", "新兴产业": "emerging", "红利": "dividend"}
DOMAIN_MIN = 30          # 域内有分数的股票不少于 30 只的第一个月末起评 (10 组每组至少 3 只)


def domain_frames(score: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """月末域成分 → 逐日 bool 面板 (下个月末之前沿用当月末成分; 月度调仓只在月末取用)。"""
    dm = pd.read_parquet(R3 / "inputs" / "domains_month_end.parquet")
    out = {}
    for name, g in dm.groupby("domain"):
        m = pd.crosstab(g["date"], g["symbol"]).astype(bool)
        m = m.reindex(columns=score.columns, fill_value=False)
        m = m.reindex(m.index.union(score.index)).ffill().reindex(score.index).fillna(False).astype(bool)
        out[name] = m & score.notna()
    return out


def _domain_one(name: str, groups: tuple[int, ...], src: str, start_from: str | None = None, suffix: str = "") -> str:
    """start_from: 只从该日之后的第一个合格月末起评 (同窗口对照, SPEC.4.9); 产物落 domains/<src>_from<日期>/。
    suffix: 产物目录名后缀 (SPEC.4.25: 本机重算的 "_local", 不覆盖以前的云端结果)。"""
    os.environ.setdefault("OMP_NUM_THREADS", "2")
    from quant_core.factor.backtest import run_score_backtest
    score = load_score_round(src)
    uni = domain_frames(score)[name]
    n = uni.sum(axis=1)
    month_end = score.index.to_series().groupby(score.index.to_period("M")).max()
    ok = n.reindex(month_end.values) >= DOMAIN_MIN
    if start_from:
        ok = ok[ok.index >= pd.Timestamp(start_from)]
    if not ok.any():
        return f"{name}: 无满足 {DOMAIN_MIN} 只的月末"
    start = str(ok[ok].index.min().date())
    end = str(score.index.max().date())
    for g in groups:
        tag = (f"{src}_from{start_from.replace('-', '')}" if start_from else src) + suffix
        out = R3 / "domains" / tag / DOMAIN_SLUG[name] / f"g{g}"
        if (out / "summary.parquet").exists():
            continue
        out.mkdir(parents=True, exist_ok=True)
        t0 = time.time()
        run_score_backtest(score, out, monthly_params(end, g, DOMAIN_SLUG[name], start),
                           target_universe=uni, data_loader=_loader, write_charts=False)
        (out / "domain.json").write_text(json.dumps({"domain": name, "start": start, "end": end, "min_names": DOMAIN_MIN,
                                                     "median_names": float(n[n > 0].median())}, ensure_ascii=False),
                                         encoding="utf-8")
        _log(f"{name} g{g} 完成 {time.time() - t0:.0f}s (起评 {start})")
    return name


DOMAIN_ROUNDS = ("r3_csi500", "r3_chinext", "r3_csi1000", "r3_tech", "r3_consumer")   # 分域冷启动训练轮次
LIB_ROUNDS = ("r2_librank", "r2_libraw", "r2_libcat", "r2_libai", "r2_a158ai", "r2_libai_reg",
              "r2_libcat_reg", "r2_libtl_reg", "r2_libtlai", "r2_libtlai_sup64", "r2_libtlai_ae64",
              "r2_libai_sup64", "r2_libai_ae64", "r2_libcat_sup64")   # 特征消融: 因子库 / 拼接 Alpha158 / 再加 AI 因子 / 再加通联因子 / 特征压缩前端, 沪深300 每年冷启动 (SPEC.4.17/4.18/4.20/4.25/4.26)
FAC_SRCS = ("fac_INTERNAL_AI_RNNCOMBHS300SZ50_PUBLIC", "fac_REMOTE_HY_SCORES_V3", "fac_REMOTE_GF_AGRU_DAILYQUOTE", "fac_AI_EW")
ITEM_SUFFIX = {"_alpha": "alpha", "_exprior": "ex_prior"}   # 打分来源后缀 → 分解列 (只取 α / α + 隐因子项)


def load_score_round(src: str) -> pd.DataFrame:
    """src = r3 (全 A 重训周度, 六风格) / r2 (沪深300 训练周度, 六风格, 对照用) /
    kronos_small / kronos_base (Kronos 冻结表征 + 岭回归, SPEC.4.8) /
    r3_cold (全 A 冷启动, 只有模型年 2024–2026, SPEC.4.9) / r3_csi500 / r3_chinext / r3_csi1000 / r3_tech / r3_consumer (分域冷启动, SPEC.4.10–4.12);
    以上 r2 / r3 / 分域轮次加后缀 _alpha = 只取 α 项 (SPEC.4.13), _exprior = α + 隐因子项 (剔除先验项, SPEC.4.14)。"""
    if src.startswith("fac_"):                 # SPEC.4.21: AI 因子直接当打分 (训练包对齐后的面板); AI_EW = 32 个截面秩等权
        adir = R3.parent / "r2_lib" / "inputs" / "ai_factors"
        if src == "fac_AI_EW":
            codes = pd.read_csv(adir.parent / "ai_factor_list.csv")["code"]
            ranks = [pd.read_parquet(adir / f"{c}.parquet").rank(axis=1, pct=True) for c in codes]
            num = sum(r.fillna(0) for r in ranks)
            den = sum(r.notna().astype(float) for r in ranks)
            return (num / den.where(den > 0)).sort_index()
        return pd.read_parquet(adir / f"{src[4:]}.parquet").sort_index()
    item, fname = "pred", "oos_ensemble.parquet"
    for suf, it in ITEM_SUFFIX.items():        # SPEC.4.13 / 4.14: 分解打分的某一项 (5 种子截面秩均值)
        if src.endswith(suf):
            src, item, fname = src[: -len(suf)], it, "oos_decomp_ensemble.parquet"
            break
    if src.startswith("kronos_"):
        df = pd.read_parquet(R3 / "preds" / src / "l120" / "oos.parquet")
    elif src in ("r3_cold", *DOMAIN_ROUNDS, *LIB_ROUNDS):
        df = pd.read_parquet(R3.parent / src / "preds" / "h05_l20" / "style6" / fname)
    else:
        base = R3 if src == "r3" else R2
        df = pd.read_parquet(base / "preds" / "h05_l20" / "style6" / fname)
    return df.pivot(index="date", columns="symbol", values=item).sort_index()


def cmd_domains(a) -> int:
    names = a.domains or list(DOMAIN_SLUG)
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        futs = [ex.submit(_domain_one, nm, tuple(a.n_groups), a.src, a.start, a.suffix) for nm in names]
        for f in as_completed(futs):
            _log(f"结束 {f.result()}")
    return 0


def _rank_ic(score: pd.DataFrame, fwd: pd.DataFrame, member: pd.DataFrame) -> pd.Series:
    s = score.where(member).where(fwd.notna())
    f = fwd.where(s.notna())
    return s.rank(axis=1).corrwith(f.rank(axis=1), axis=1, method="pearson")


def _decay_one(c: str, v: str) -> pd.DataFrame:
    score = load_score(c, v)
    member = hs300_member().reindex(index=score.index, columns=score.columns).fillna(False).astype(bool)
    px = (_loader(CLOSE) * _loader(ADJ)).reindex(columns=score.columns)
    px = px.loc[px.index >= score.index.min() - pd.Timedelta(days=10)]
    month_end = score.index.to_series().groupby(score.index.to_period("M")).max()
    rows = []
    for name, (a, b) in {"第1周": (1, 6), "第2周": (6, 11), "第3周": (11, 16), "第4周": (16, 21),
                         "5日": (1, 6), "10日": (1, 11), "20日": (1, 21)}.items():
        fwd = px.shift(-b) / px.shift(-a) - 1
        fwd = fwd.reindex(score.index)
        ic = _rank_ic(score, fwd, member)
        for sample, dates in (("月末", month_end.values), ("每日", score.index)):
            x = ic.reindex(dates).dropna()
            x = x[(x.index >= START) & (x.index <= "2025-12-31")]
            rows.append({"config": c, "variant": v, "window": name, "sample": sample, "n": len(x),
                         "rank_ic": x.mean(), "t": x.mean() / x.std(ddof=1) * np.sqrt(len(x)),
                         "win": (x > 0).mean()})
    return pd.DataFrame(rows)


def cmd_decay(a) -> int:
    out = R3 / "decay"
    out.mkdir(parents=True, exist_ok=True)
    jobs = [(c, v) for c in a.configs for v in a.variants]
    frames = []
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        for f in as_completed([ex.submit(_decay_one, c, v) for c, v in jobs]):
            frames.append(f.result())
    df = pd.concat(frames).sort_values(["sample", "config", "variant"])
    df.to_csv(out / "rank_ic_by_window.csv", index=False, encoding="utf-8")
    _log(f"写出 {out / 'rank_ic_by_window.csv'} ({len(df)} 行)")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("hs300-monthly", "decay"):
        p = sub.add_parser(name)
        p.add_argument("--configs", nargs="+", default=list(CONFIGS))
        p.add_argument("--variants", nargs="+", default=list(VARIANTS))
        p.add_argument("--workers", type=int, default=9)
        if name == "hs300-monthly":
            p.add_argument("--n-groups", type=int, nargs="+", default=[10, 20])
    p = sub.add_parser("domains")
    p.add_argument("--src", choices=("r3", "r2", "r3_cold", *DOMAIN_ROUNDS, *LIB_ROUNDS, *FAC_SRCS, "kronos_small", "kronos_base",
                                     *(f"{r}{x}" for x in ITEM_SUFFIX for r in ("r2", "r3", *DOMAIN_ROUNDS))), default="r3",
                   help="r2 = 沪深300 训练的周度打分 (只在沪深300 域有分数); kronos_* = Kronos 对照 (SPEC.4.8); "
                        "r3_cold = 全 A 冷启动 2024–2026 (SPEC.4.9)")
    p.add_argument("--start", default=None, help="同窗口对照起点 (如 2024-01-01), 产物落 domains/<src>_from<日期>/")
    p.add_argument("--domains", nargs="+", default=None, help="域中文名; 默认全部 18 个")
    p.add_argument("--n-groups", type=int, nargs="+", default=[10, 20])
    p.add_argument("--workers", type=int, default=9)
    p.add_argument("--suffix", default="", help="产物目录名后缀, 如 _local (本机重算, 不覆盖云端结果)")
    a = ap.parse_args(argv)
    return {"hs300-monthly": cmd_hs300_monthly, "decay": cmd_decay, "domains": cmd_domains}[a.cmd](a)


if __name__ == "__main__":
    raise SystemExit(main())
