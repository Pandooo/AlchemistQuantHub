"""r4 / r5 回测驱动 (SPEC.4.15–4.23): 复用 backtest_r3 的域内按月调仓回测 (口径 SPEC.7.6), 只扩展打分来源。
不依赖 torch。产物落 rounds/<root>/domains/<来源>[_from<日期>]/<域代号>/g<组数>/ (root 默认 r3, 即与历史产物同处)。

r5 起回测一律在本机跑 (SPEC.4.23: 云端沪深300 成分只到 2026-06, 之后空池不调仓), 用 `--root r5`:
产物落 rounds/r5/bt/domains/…, 域成分文件首次运行时从 rounds/r3/inputs 复制到 rounds/r5/bt/inputs。

打分来源 --src:
  <轮次名>              rounds/<轮次名>/preds/h05_l20/style6/oos_ensemble.parquet 的 pred 列 (r4 / r5 各版)
  <轮次名>_common/_comp 同文件的共性项 / α + 共性项 (r4c–r4e 诊断)
  r2neu_k<K>            主复现打分按 r4b 码本组做组内去均值 (SPEC.4.16)
  s5:<名字>             rounds/r5/scores/<名字>.parquet (date, symbol, pred; eval_r5.py 生成的合成打分)
  fac_<因子代码>        rounds/r2_lib/inputs/ai_factors/<因子代码>.parquet (训练包对齐的面板, 如 fac_REMOTE_HY_SCORES_V3)
  其余                  原样交给 backtest_r3 (r2 / r3 / r2_alpha …)

用法 (AQH 根目录, PYTHONPATH=项目根):
    python .../backtest_r4.py --src r4_csi500 [--start 2024-01-01]
    python .../backtest_r4.py --root r5 --src s5:ens_a158_lib --start 2018-01-01
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import backtest_r3 as B  # noqa: E402

ROUNDS_DIR = Path(__file__).resolve().parents[1] / "rounds"
R4_DOMAIN = {"r4_hs300": "沪深300", "r4_csi500": "中证500", "r4_tech": "科技"}   # 训练域不是沪深300 的轮次; 其余默认沪深300
SP = ("preds", "h05_l20", "style6")
_orig = B.load_score_round


def src_tag(src: str) -> str:
    """产物目录名 (s5:<名字> → s5_<名字>)。"""
    return src.replace(":", "_")


def load_score_round(src: str) -> pd.DataFrame:
    if src.startswith(("s5_", "s5:")):
        df = pd.read_parquet(ROUNDS_DIR / "r5" / "scores" / f"{src[3:]}.parquet", columns=["date", "symbol", "pred"])
        return df.pivot(index="date", columns="symbol", values="pred").sort_index()
    if src.startswith("fac_") and src != "fac_AI_EW":
        return pd.read_parquet(ROUNDS_DIR / "r2_lib" / "inputs" / "ai_factors" / f"{src[4:]}.parquet").dropna(how="all").sort_index()
    if src.startswith("r2neu_k"):
        df = pd.read_parquet(ROUNDS_DIR.joinpath(f"r4b_k{src.split('_k')[1]}", *SP) / "oos_r2neu.parquet", columns=["date", "symbol", "pred"])
        return df.pivot(index="date", columns="symbol", values="pred").sort_index()
    rnd, col = src, "pred"
    for suf in ("_common", "_comp"):                    # r4c–r4e 的诊断打分: 同一文件的另一列
        if src.endswith(suf) and not (ROUNDS_DIR.joinpath(src, *SP) / "oos_ensemble.parquet").exists():
            rnd, col = src[: -len(suf)], suf[1:]
    f = ROUNDS_DIR.joinpath(rnd, *SP) / "oos_ensemble.parquet"
    if f.exists():                                      # 任意轮次的集成打分 (含 r2 / r2_libcat 等), 不依赖 backtest_r3 的路径推导
        df = pd.read_parquet(f, columns=["date", "symbol", col]).rename(columns={col: "pred"})
        return df.pivot(index="date", columns="symbol", values="pred").sort_index()
    # 只有主对话 backtest_r3 明确认识的来源才交给它; 其余 (r4 / r5 / r6 … 各轮次) 找不到集成文件一律报错。
    # backtest_r3 对不认识的名字会静默回退成主复现的打分 (2026-12-02 两次因此把别的版本回测成了主复现)。
    if not (src in ("r2", "r3") or src.startswith(("r2_", "r3_", "fac_"))):
        raise FileNotFoundError(f"{src}: 没有集成打分 {f}")
    return _orig(src)


def run(src: str, domain: str | None = None, start: str | None = None, n_groups: tuple[int, ...] = (10,), root: str = "r3") -> Path:
    """跑一次域内回测, 返回产物目录 (已有结果则不重跑)。"""
    B.load_score_round = load_score_round
    if root != "r3":
        base = ROUNDS_DIR / root / "bt"
        (base / "inputs").mkdir(parents=True, exist_ok=True)
        if not (base / "inputs" / "domains_month_end.parquet").exists():
            shutil.copy2(ROUNDS_DIR / "r3" / "inputs" / "domains_month_end.parquet", base / "inputs" / "domains_month_end.parquet")
        B.R3 = base
    dom = domain or R4_DOMAIN.get(src, "沪深300")
    tag = src_tag(src)
    B._log(B._domain_one(dom, tuple(n_groups), tag, start))
    return B.R3 / "domains" / (f"{tag}_from{start.replace('-', '')}" if start else tag) / B.DOMAIN_SLUG[dom] / f"g{n_groups[0]}"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--domain", default=None, help="域中文名; 默认沪深300 (r4_hs300 / r4_csi500 / r4_tech 取其训练域)")
    ap.add_argument("--start", default=None, help="同窗口对照起点, 产物落 domains/<来源>_from<日期>/")
    ap.add_argument("--n-groups", type=int, nargs="+", default=[10])
    ap.add_argument("--root", default="r3", help="产物根: r3 (默认, rounds/r3/domains) 或 r5 (rounds/r5/bt/domains, 本机回测)")
    a = ap.parse_args(argv)
    print(run(a.src, a.domain, a.start, tuple(a.n_groups), a.root))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
