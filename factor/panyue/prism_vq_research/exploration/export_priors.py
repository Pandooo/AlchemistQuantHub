"""导出三套先验因子日收益到 cache (SPEC.4.1 (二) / SPEC.5.1)。

输出 (CacheWriter, `.data/cache/panyue_factor_prism_vq_priors/`), 每个都是 date × 因子 的
**日收益** (未累计、未标准化; 20 日累计与标准化在 build_pack.py 内按变体训练区间做):

- prior_jkp13         ← matrix `jkp_cn_eq_market_theme_return_1d_vw_cap`
- prior_rq10          ← matrix `ricequant_cn_eq_market_risk_factor_return_1d`
- prior_style6_excess ← 风格指数项目六风格日收益 − 中证全指全收益 (用户 2026-11-29 指定来源;
  风格项目尚未定版为 matrix, 这里读其 live 产物并在 meta.md 记录血缘)

在本地运行 (三个来源本地齐全), 产物很小 (< 2 MB), 随代码包上传到云端同名 cache 目录。
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pandas as pd

from quant_core.data.adapter.cache_writer import CacheWriter
from quant_core.matrix import MatrixAdapter

ROOT = Path(__file__).resolve().parents[4]
STYLE_CSV = ROOT / "strategy/panyue/tool/style_index_monitor/live/rounds/r13/results/style_index_ret_daily.csv"
STYLE_COLS = ("lvd", "micro", "valq", "growth", "nation", "big")
JKP = "jkp_cn_eq_market_theme_return_1d_vw_cap"
RQ = "ricequant_cn_eq_market_risk_factor_return_1d"
MEMBER = "gild_cn_eq_stock_universe_1d_hs300_member"   # 云端公共 raw 只有旧版 gild 布局, 成分随输入包携带


def _matrix_daily(name: str) -> pd.DataFrame:
    m = MatrixAdapter().get_matrix(name)
    if isinstance(m.index, pd.MultiIndex):
        m = m.droplevel([n for n in m.index.names if n != "biz_date"])
    m.index = pd.to_datetime(m.index).rename("date")
    m.columns = [str(c) for c in m.columns]
    return m.sort_index().astype("float64")


def main() -> int:
    jkp = _matrix_daily(JKP)
    rq = _matrix_daily(RQ)
    style = pd.read_csv(STYLE_CSV, parse_dates=["biz_date"]).set_index("biz_date").sort_index()
    excess = style.loc[:, list(STYLE_COLS)].sub(style["bench"], axis=0)
    excess.index = excess.index.rename("date")
    if excess.index.duplicated().any() or excess.isna().all(axis=1).any():
        raise RuntimeError("六风格日收益存在重复日期或整行缺失")

    cw = CacheWriter("panyue", "factor", "prism_vq_priors")
    member = _matrix_daily(MEMBER)
    member = member.loc["2007-01-01":]
    member = (member.fillna(0) > 0.5)
    member = member.loc[:, member.any(axis=0)].astype("int8")
    for key, frame in (("prior_jkp13", jkp), ("prior_rq10", rq), ("prior_style6_excess", excess),
                       ("hs300_member", member)):
        cw.write_indicator(key, frame)
        print(f"[priors] {key}: {frame.shape} {frame.index.min().date()} ~ {frame.index.max().date()}")
    sha = hashlib.sha256(STYLE_CSV.read_bytes()).hexdigest()
    cw.finalize(
        lineage={"data_sources": [JKP, RQ, MEMBER]},
        extra={
            "prior_style6_excess_source": f"{STYLE_CSV.relative_to(ROOT)} (sha256 {sha[:16]}), 列 {list(STYLE_COLS)} − bench(中证全指全收益)",
            "consumer": "factor/panyue/prism_vq_research/exploration/build_pack.py",
            "semantics": "日收益, 未累计未标准化",
        },
    )
    print(f"[priors] → {cw.root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
