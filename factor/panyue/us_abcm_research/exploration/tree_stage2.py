#!/usr/bin/env python3
"""Stage-2 短树: 用 Stage-1 的 3 seed × 32 弱因子做逐月重训的 LightGBM 选择器。

立项依据 SPEC §10.1 (2026-09-02 登记, 2026-09-05 启动)。Stage-1 在美股的实测是
**risk 块解释力主导、alpha 增量恒定在 0.0011-0.0022**, 且对 4 倍 w_mse / 20 倍 λ_orth /
3 倍头数 / 3 倍 lookback 均不敏感 —— 故 Stage-1 产出重新定位为**弱因子集**,
由 Stage-2 承担"在当前市场状态下选哪些弱因子"。

## 对齐 A 股已验证范式 (`factor/panyue/abcm_research/exploration/tree_r1.py` 的 cmd_fit_hy)

| 项 | 取值 | 依据 |
|---|---|---|
| 重训频率 | 逐月 | 短树范式; 时序性由参数时变承担, **不做 W 日 flatten** |
| 训练窗 | 预测月之前 12 个月滚动 | 同上 |
| embargo | 训练窗裁到窗内倒数 `HORIZON+2` 个交易日 | 防 N 日标签前视 (A 股 10 日标签裁 12 日) |
| 特征 | per-seed 32 列 (16α + 16risk), 逐列日截面 `rank_pct − 0.5` | LGB 按 rank 分裂, 对单调变换不变 |
| 聚合 | **默认 pooled: 3 seed × 32 头 = 96 特征合训一棵** (Stage-2 的职能是对每个标的的全部标签做截面融合, 不能按 seed 切开; 用户 2026-09-05 纠正) → 日截面 zscore。`--per-seed` 保留旧路径 (逐 seed 训 → zscore → 等权, 照搬 A 股 multiseeds, 已判为错) 仅供复现 | 用户裁定 |

## 标签口径

SPEC §10.1 已推出的约束: **Stage-1 的 alpha 与 risk 头输出都已做过截面 zscore**
(`AlphaHead.forward` 与 `_cs_zscore(risk_head)`), 特征横截面中性。若标签取 raw
(含市场共同成分), 树无法从中性特征预测市场方向, 只会转去拟合 beta 暴露 ——
而那正是 risk 头已在做的事。故默认 `cs_zscore(fwd_ret)`, 另留 `market_excess`
(减当日等权市场收益) 作消融。

## 判负诊断 (SPEC 强制内置)

`corr(delta, fwd)` 与升权名/降权名的实际收益 —— 其中 `delta` = 树分数 − Stage-1 基线分数
的截面排名变化。xlstm hytree 判负时该相关为 −0.021 (t=−11.69)、升权名 0.453% vs
降权名 0.750%。**两者为负即停, 不看 IC** —— IC 会因树拟合了 risk 暴露而虚高。

用法:
    python tree_stage2.py fit --output-dir <dir> [--label cs_zscore|market_excess] [--horizon 5]
"""

from __future__ import annotations

import os
import argparse
import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

RESEARCH = Path(__file__).resolve().parents[1]
ROOT = Path(__file__).resolve().parents[4]
_ROUND = os.environ.get("US_ABCM_ROUND", "r3")   # SPEC 0.5.0: r4 = 流动性域 (见 ensemble_group_backtest 头注)
_SUFFIX = {"r3": "r3_ohlcv_ohlc4_ex_atri", "r4": "r4_ohlcv_ohlc4_liq1m"}[_ROUND]
VARIANTS = {"daily": f"us_abcm_daily_{_SUFFIX}",
            "weekly": f"us_abcm_weekly_{_SUFFIX}"}
VARIANT = VARIANTS["weekly"]          # 兼容旧引用
SERVING_ROOT = RESEARCH / f"rounds/{_ROUND}/results/stage1_serving"
SERVING = SERVING_ROOT / VARIANT      # 兼容旧引用
SEEDS = (990203, 3407, 1729)
YEARS = tuple(range(2019, 2027))   # 2019 冷启动年 serving 若存在则一并装载 (SPEC 0.4.8: 供 2020 长树训练与比例历史); 不存在则跳过

TRAIN_MONTHS = 12
HORIZON = 5                    # 与回测的 5 日调仓对齐
EMBARGO_EXTRA = 2              # 训练窗裁掉末尾 HORIZON + EMBARGO_EXTRA 个交易日
MIN_TRAIN_ROWS = 5_000
MIN_TRAIN_DAYS = 60

# 起点为 abcm LGB_PARAMS; 美股样本量更大 (2020-2026 约 840 万股票-日 vs A 股),
# 故 min_data_in_leaf 上调防过拟合, num_threads 放开到本机 14 核的一半。
# ★ 2026-09-05 第一轮实测后的容量修正: 200 叶子 / 200 轮对 **32 个特征** 是严重过参数化。
#   合成信号量级只有 IC 0.10-0.17 (符号校正后), 树的容量远超信息量 —— 第一轮在两个指数域
#   都比 Stage-1 更差, 正是过拟合的表现。改为可调, 默认收到 31 叶子 / 更强正则。
LGB_PARAMS = {
    "objective": "regression",
    "boosting_type": "gbdt",
    "num_leaves": 31,
    "min_data_in_leaf": 500,
    "learning_rate": 0.05,
    "subsample": 0.7,
    "subsample_freq": 1,
    "colsample_bytree": 0.7,
    "lambda_l2": 1.0,
    "num_threads": 7,
    "verbose": -1,
}
NUM_ESTIMATORS = 150


def _log(msg: str) -> None:
    print(f"[{pd.Timestamp.now():%H:%M:%S}] {msg}", flush=True)


def _alpha_dim(path: str) -> int:
    z = np.load(SERVING_ROOT / VARIANTS[path] / str(YEARS[0]) / f"seed_{SEEDS[0]}_weak.npz", allow_pickle=True)
    return int(z["alpha_dim"])


class _LazyAlphaDim(dict):
    def __missing__(self, key):
        self[key] = _alpha_dim(key); return self[key]


ALPHA_DIM = _LazyAlphaDim()


def load_weak(seed: int, path: str = "weekly") -> tuple[np.ndarray, pd.DatetimeIndex, np.ndarray]:
    """某 (path, seed) 的全期弱因子张量 (days, symbols, 32)。SPEC 0.4.3: daily/weekly 两路径 serving 物理隔离。"""
    blocks, dates = [], []
    symbols = None
    for year in YEARS:
        root = SERVING_ROOT if year >= 2020 else SERVING_ROOT.parent / "stage1_serving_preroll"   # SPEC 0.4.8: 2019 预滚年出分落独立目录
        f = root / VARIANTS[path] / str(year) / f"seed_{seed}_weak.npz"
        if not f.is_file():
            if year == YEARS[0]: continue          # 2019 可缺
            raise SystemExit(f"缺 serving weak: {f}")
        z = np.load(f, allow_pickle=True)
        if symbols is None:
            symbols = z["symbols"].astype(str)
        elif not np.array_equal(symbols, z["symbols"].astype(str)):
            raise SystemExit(f"symbol 轴在 {year}/{seed} 与前序不一致")
        blocks.append(z["weak"])
        dates.append(pd.to_datetime(z["dates"].astype(str)))
    return np.concatenate(blocks, 0), pd.DatetimeIndex(np.concatenate(dates)), symbols


def adjusted_close(dates: pd.DatetimeIndex, symbols: np.ndarray) -> np.ndarray:
    from quant_core.matrix import MatrixAdapter

    adapter = MatrixAdapter(ROOT / ".data" / "matrix")

    def wide(name: str) -> pd.DataFrame:
        frame = adapter.get_matrix(name)
        if isinstance(frame.index, pd.MultiIndex):
            frame.index = frame.index.get_level_values("biz_date")
        return frame.sort_index().reindex(index=dates, columns=symbols)

    return (wide("gild_us_eq_stock_1d_close").to_numpy(dtype="float64")
            * wide("gild_us_eq_stock_1d_adj_factor").to_numpy(dtype="float64"))


def build_label(close: np.ndarray, horizon: int, mode: str) -> np.ndarray:
    """out[t] = close[t+horizon]/close[t] - 1, 再按 mode 做截面处理。

    ★ 前视纪律: 标签只用于训练, 且训练窗末尾已裁掉 horizon+EMBARGO_EXTRA 个交易日,
      故任何进入训练的样本, 其标签窗完全落在训练窗内。
    """
    n = close.shape[0]
    fwd = np.full_like(close, np.nan)
    fwd[: n - horizon] = close[horizon:] / close[: n - horizon] - 1.0
    fwd[~np.isfinite(close)] = np.nan

    if mode == "market_excess":
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            fwd = fwd - np.nanmean(fwd, axis=1, keepdims=True)
    if mode == "cs_rank":
        # 用户 2026-09-06: 树目标改 IC —— 标签取逐日截面 rank_pct − 0.5, MSE 回归它 ≈ 最大化 Spearman IC
        out = np.full(fwd.shape, np.nan, dtype=np.float32)
        for t in range(fwd.shape[0]):
            v = np.isfinite(fwd[t]); k = int(v.sum())
            if k >= 2:
                out[t, v] = (np.argsort(np.argsort(fwd[t, v])) / (k - 1) - 0.5).astype(np.float32)
        return out
    # 逐日截面 zscore (clip 5σ) —— 两种 mode 都做, market_excess 只是先减了市场
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        mu = np.nanmean(fwd, axis=1, keepdims=True)
        sd = np.nanstd(fwd, axis=1, keepdims=True)
    out = (fwd - mu) / np.where(sd > 0, sd, np.nan)
    return np.clip(out, -5.0, 5.0)


def cs_rank_pct(block: np.ndarray, domain: np.ndarray | None = None) -> np.ndarray:
    """逐日、逐特征的截面 rank_pct − 0.5 (NaN 保持 NaN)。

    `domain` 给定时**在域内排名** —— 域内模型的截面就是该域, 若用全池排名, 特征表达的是
    "在全市场的位置"而标签是"在域内的位置", 两者口径不一致。域外元素置 NaN。
    """
    out = np.full(block.shape, np.nan, dtype=np.float32)
    for t in range(block.shape[0]):
        day = block[t]
        valid = np.isfinite(day)
        if domain is not None:
            valid &= domain[t][:, None]
        for j in range(day.shape[1]):
            col = valid[:, j]
            k = int(col.sum())
            if k < 2:
                continue
            order = np.argsort(np.argsort(day[col, j]))
            out[t, col, j] = (order / (k - 1)).astype(np.float32) - 0.5
    return out


def aggregate_seeds(blocks: list[np.ndarray], how: str, dates: pd.DatetimeIndex, path: str,
                    audit: dict | None = None) -> np.ndarray:
    """把同一路径 3 个 seed 的 (T, N, 32) rank 特征聚合成一个 (T, N, 32)。

    用户 2026-09-05: "同特征下多 seed 等权聚合形成 32 弱因子"。★ 实测 (2023 年 40 个抽样日) seed 间
    第 k 个头按下标的 |corr| 均值只有 0.12 (≥0.5 的头 0–1/32), 带符号匈牙利最优匹配后也只到 0.32–0.37:
    ABCM 的 16α/16risk 头没有跨 seed 的规范顺序, 不同 seed 学到的是同一子空间的不同基。因此
      mean    = 按下标等权 → 实为 96→32 的随机投影压缩 (用户原口径, 照做)
      matched = 逐年用该年特征 (无标签) 做带符号匈牙利匹配, 把 seed 2/3 的头重排 + 翻号到 seed 1 的基上再平均
                (特征侧同年匹配, 属轻微非 PIT, 写入 audit)
    """
    if how == "mean":
        return np.nanmean(np.stack(blocks, 0), axis=0).astype(blocks[0].dtype)
    from scipy.optimize import linear_sum_assignment
    ref = blocks[0]; out = [ref]; years = dates.to_period("Y"); perm_log = []
    for bi, b in enumerate(blocks[1:], start=1):
        aligned = np.empty_like(b)
        for y in sorted(years.unique()):
            idx = np.flatnonzero(years == y)
            sample = idx[np.linspace(0, len(idx) - 1, min(40, len(idx))).astype(int)]
            A = ref[sample].reshape(-1, ref.shape[2]); B = b[sample].reshape(-1, b.shape[2])
            ok = np.isfinite(A).all(1) & np.isfinite(B).all(1)
            C = np.corrcoef(A[ok].T.astype(np.float64), B[ok].T.astype(np.float64))[:ref.shape[2], ref.shape[2]:]
            C = np.nan_to_num(C)
            r, c = linear_sum_assignment(-np.abs(C))
            sign = np.sign(C[r, c]); sign[sign == 0] = 1.0
            aligned[idx] = b[idx][:, :, c] * sign.astype(b.dtype)
            perm_log.append({"path": path, "seed_pos": bi, "year": str(y), "mean_abs_corr_matched": float(np.abs(C[r, c]).mean()),
                             "kept_index": int((c == np.arange(len(c))).sum()), "flipped": int((sign < 0).sum())})
        out.append(aligned)
    if audit is not None:
        audit.setdefault("seed_align", []).extend(perm_log)
    return np.nanmean(np.stack(out, 0), axis=0).astype(blocks[0].dtype)


def domain_mask(domain: str, dates: pd.DatetimeIndex, symbols: np.ndarray) -> np.ndarray:
    """域成分掩码; all_market 返回全 True。

    ★ 域内训练的动机 (2026-09-05 实测): 全池训练的树在全市场把最大回撤从 -60.2% 砍到
    -37.5%, 但在 S&P 500 / NASDAQ-100 域内反而比 Stage-1 更差 (-5.48% / -8.66% vs 指数)。
    原因是训练样本与标签截面都被 7,335 只里的小盘主导, 学到的规律不向大盘迁移。
    域内训练把样本与标签截面同时限制在成分股内, 让树学"大盘股之间怎么分"。
    """
    if domain == "all_market":
        return np.ones((len(dates), len(symbols)), dtype=bool)
    import index_domain_backtest as IDB

    builders = {"sp500": IDB.sp500_snapshots, "ndx100": IDB.ndx100_snapshots}
    if domain not in builders:
        # SPEC 0.4.8: 七池 (r1000 / tmt / value / growth / highdiv) 掩码复用 multi_universe_backtest.build_masks
        import multi_universe_backtest as MU
        mask, audit = MU.build_masks(dates, symbols)[domain]
        _log(f"域 {domain}: 成分中位 {audit.get('median_members_per_day', '?')} / 日 (multi_universe 池定义)")
        return mask
    mask, audit = IDB.membership_mask(builders[domain](), dates, symbols)
    _log(f"域 {domain}: 成分中位 {audit['median_members_per_day']} / 日, "
         f"未匹配 ticker {audit['unmatched_tickers']}")
    return mask


def fit(args) -> int:
    import lightgbm as lgb

    warnings.filterwarnings("ignore")
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    horizon = int(args.horizon)
    embargo = horizon + EMBARGO_EXTRA

    seed_scores: list[pd.DataFrame] = []
    audit: dict[str, object] = {
        "label_mode": args.label, "domain": args.domain,
        "horizon": horizon, "embargo_days": embargo,
        "mode": args.mode, "train_years": args.train_years,
        "train_months": args.train_months, "lgb_params": LGB_PARAMS,
        "num_leaves": args.num_leaves, "min_leaf": args.min_leaf,
        "lr": args.lr, "rounds": args.rounds, "objective": args.objective, "colsample": args.colsample,
        "subsample": args.subsample, "lambda_l2": args.lambda_l2,
        "seeds": list(SEEDS), "feature_mode": "per_seed" if args.per_seed else "pooled",
        "n_features": None, "models": [],
    }

    dmask = None
    # ★ 特征装载 (2026-09-05 用户纠正): Stage-2 的职能是对每个标的的**全部**标签做截面融合,
    #   3 seed × 32 头必须作为 96 个特征进同一棵树, 让树看到跨 seed 的一致性与交互。
    #   逐 seed 训三棵再等权 (旧默认, 照搬 A 股 multiseeds) 把这层信息切掉了, 已判为错。
    #   pooled 张量 (T, N, 96) float32 ≈ 4.7 GB; 预分配后逐 seed 填入, 峰值 ≈ 4.7 + 2×1.6 GB。
    # SPEC 0.4.3: --paths daily,weekly → 3 seed × 32 头 × 2 路径 = 192 特征合训 (跨路径融合);
    #   --paths weekly (默认) 保持 0.4.2 的 96 特征口径。特征单元 = (path, seed)。
    paths = tuple(args.paths.split(","))
    units = [(pth, seed) for pth in paths for seed in SEEDS]
    if args.per_seed:
        runs = [(seed, [(pth, seed) for pth in paths]) for seed in SEEDS]
    else:
        runs = [(SEEDS[0], units)]
    audit["paths"] = list(paths); audit["seed_agg"] = args.seed_agg; audit["heads"] = args.heads
    fdt = np.float16 if args.feat_dtype == "float16" else np.float32
    for lgb_seed, seed_group in runs:
        feats = None
        # seed-agg: 每路径先收齐 3 seed 的 rank 块 → aggregate_seeds → 一个 32 块 (用户 2026-09-05)
        n_blocks = len(seed_group) if args.seed_agg == "none" else len(paths)
        col = 0; pending: dict[str, list[np.ndarray]] = {}
        for i, (pth, seed) in enumerate(seed_group):
            weak, dates, symbols_full = load_weak(seed, pth)
            if args.heads != "all":
                # 用户 2026-09-05: "取 2 特征集 × 3 seeds 的 alpha 弱因子 96 个单独进长短树"。
                # weak 张量布局 = [alpha × alpha_dim | risk × risk_dim] (由 score≈mean(alpha 头) 实证判定), alpha_dim 读自 npz。
                ad = ALPHA_DIM[pth]
                weak = np.ascontiguousarray(weak[:, :, :ad] if args.heads == "alpha" else weak[:, :, ad:])
            _log(f"{pth} seed {seed}: 弱因子 {weak.shape} ({weak.nbytes/1e9:.2f} GB) heads={args.heads}")
            if dmask is None:
                close = adjusted_close(dates, symbols_full)
                dmask_full = domain_mask(args.domain, dates, symbols_full)
                # ★ 标签的截面处理必须在**域内**做 —— 若用全池 zscore 再取子集,
                #   分数含全池分布信息, 等于把域外信息泄漏进域内训练。
                label_full = build_label(np.where(dmask_full, close, np.nan), horizon, args.label)
                # SPEC 0.4.8: 域内训练只保留**曾进过该域**的股票列 —— 192 特征 × 7,335 只 = 4.7 GB,
                #   S&P 曾成分 ~1,000 只只需 0.6 GB; 域外列本来就全 NaN, 去掉不改变任何数值。
                col_keep = np.flatnonzero(dmask_full.any(axis=0))
                all_symbols = symbols_full; symbols = symbols_full[col_keep]
                dmask = dmask_full[:, col_keep]; label = label_full[:, col_keep]
                valid_label = np.isfinite(label)
                _log(f"标签 {args.label} (域 {args.domain}): 有效 {valid_label.sum():,} / "
                     f"{label.size:,} ({valid_label.mean():.1%}); 保留曾进域股票 {len(col_keep):,} / {len(all_symbols):,} 列")
            weak = weak[:, col_keep]
            w = weak.shape[2]
            if feats is None:
                # SPEC 0.4.3: 192 特征 float32 = 9.4 GB, 本机放不下; LightGBM 只按 max_bin=255 分箱,
                # rank_pct 存 float16 (分辨率 ~2e-4) 对树无损, lgb 内部再转 float32。
                feats = np.empty((weak.shape[0], weak.shape[1], w * n_blocks), dtype=fdt)
            ranked = cs_rank_pct(weak, None if args.domain == 'all_market' else dmask)
            del weak
            if args.seed_agg == "none":
                feats[:, :, col:col + w] = ranked; col += w
            else:
                pending.setdefault(pth, []).append(ranked.astype(fdt))
                if len(pending[pth]) == len(SEEDS):
                    feats[:, :, col:col + w] = aggregate_seeds(pending.pop(pth), args.seed_agg, dates, pth, audit)
                    col += w
                    _log(f"{pth}: {len(SEEDS)} seed → {args.seed_agg} 聚合为 {w} 特征")
        seed = lgb_seed
        _log(f"{'per-seed' if args.per_seed else 'pooled'} 特征 {feats.shape} ({feats.nbytes/1e9:.2f} GB), lgb seed {seed}")
        audit["n_features"] = int(feats.shape[2])

        # ★ 两种重训粒度 (SPEC §10.1 的短树 / 长树):
        #   monthly: 预测月 M 用其前 train_months 个月滚动窗 (华源短树)
        #   annual : 预测年 Y 用其前 train_years 个整年 (A 股 cmd_fit 长树, SPEC 取 Y-1)
        # 两者末尾都裁 embargo —— SPEC 写长树"无 embargo (年度粒度天然隔离)", 但 20 日前瞻
        # 标签在 Y-1 的最后 20 天会读到 Y 年价格, 那是对预测年的前视, 故一律裁掉。
        if args.mode == "annual":
            months = dates.to_period("Y")
        else:
            months = dates.to_period("M")
        uniq = sorted(months.unique())
        lookback = args.train_years if args.mode == "annual" else args.train_months
        min_hist = 1 if args.mode == "annual" else 3
        preds = np.full((len(dates), len(symbols)), np.nan, dtype=np.float32)
        fitted = 0
        for m in uniq:
            train_months = [p for p in uniq if p < m][-lookback:]
            if len(train_months) < min_hist:
                continue
            tr_mask = months.isin(train_months)
            tr_idx = np.flatnonzero(tr_mask)
            if len(tr_idx) < MIN_TRAIN_DAYS:
                continue
            tr_idx = tr_idx[:-embargo] if len(tr_idx) > embargo else tr_idx[:0]
            if len(tr_idx) < MIN_TRAIN_DAYS:
                continue
            te_idx = np.flatnonzero(months == m)

            X = feats[tr_idx].reshape(-1, feats.shape[2])
            y = label[tr_idx].reshape(-1)
            ok = np.isfinite(y) & np.isfinite(X).all(axis=1)
            if int(ok.sum()) < MIN_TRAIN_ROWS:
                continue
            params = dict(LGB_PARAMS, seed=seed, num_leaves=args.num_leaves,
                          min_data_in_leaf=args.min_leaf, learning_rate=args.lr,
                          colsample_bytree=args.colsample, subsample=args.subsample,
                          lambda_l2=args.lambda_l2)
            if args.objective in ("lambdarank", "rank_xendcg"):
                # 用户 2026-09-06: 排序目标 —— query = 交易日, relevance = 该日收益十分位 (0–9, 需 --label cs_rank),
                # label_gain 取线性 (与 IC 同向, 不用默认指数增益过度偏重顶部)。
                rel = np.clip(np.floor((y + 0.5) * 10.0), 0, 9).astype(np.int32)
                grp = ok.reshape(len(tr_idx), -1).sum(axis=1); grp = grp[grp > 0]
                params.update(objective=args.objective, label_gain=list(range(10)), metric="None",
                              lambdarank_truncation_level=args.rank_truncation)
                params.pop("num_threads", None); params["num_threads"] = LGB_PARAMS["num_threads"]
                model = lgb.train(params, lgb.Dataset(X[ok], label=rel[ok], group=grp),
                                  num_boost_round=args.rounds)
            else:
                model = lgb.train(params, lgb.Dataset(X[ok], label=y[ok]),
                                  num_boost_round=args.rounds)
            Xt = feats[te_idx].reshape(-1, feats.shape[2])
            okt = np.isfinite(Xt).all(axis=1)
            flat = np.full(Xt.shape[0], np.nan, dtype=np.float32)
            if okt.any():
                flat[okt] = model.predict(Xt[okt]).astype(np.float32)
            preds[te_idx] = flat.reshape(len(te_idx), -1)
            fitted += 1
            audit["models"].append({"lgb_seed": seed, "units": [f"{p_}:{s_}" for p_, s_ in seed_group], "month": str(m),
                                    "train_rows": int(ok.sum()),
                                    "train_days": int(len(tr_idx))})
        _log(f"{'seed '+str(seed) if args.per_seed else 'pooled'}: 训了 {fitted} 个{'年度' if args.mode == 'annual' else '月度'}模型")
        del feats

        # 日截面 zscore 后再跨 seed 等权
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            mu = np.nanmean(preds, axis=1, keepdims=True)
            sd = np.nanstd(preds, axis=1, keepdims=True)
        z = (preds - mu) / np.where(sd > 0, sd, np.nan)
        seed_scores.append(pd.DataFrame(z, index=dates, columns=symbols))

    tree = sum(seed_scores) / len(seed_scores)
    if len(symbols) != len(all_symbols):            # 域内列子集 → 写回全宽 (域外 NaN)
        tree = tree.reindex(columns=all_symbols)
    suffix = f"_{args.tag}" if args.tag else ""
    target = out_dir / f"tree_score_{args.domain}_{args.label}_h{horizon}{suffix}.parquet"
    tree.to_parquet(target)
    (out_dir / f"tree_audit_{args.domain}_{args.label}_h{horizon}{suffix}.json").write_bytes(
        json.dumps(audit, ensure_ascii=False, indent=2).encode("utf-8"))
    finite = np.isfinite(tree.to_numpy())
    _log(f"树分数: {tree.shape} 有效 {finite.mean():.1%} "
         f"逐日中位 {int(np.median(finite.sum(1))):,} → {target}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fit")
    f.add_argument("--output-dir", required=True)
    f.add_argument("--label", default="cs_zscore", choices=["cs_zscore", "market_excess", "cs_rank"])
    f.add_argument("--objective", default="regression", choices=["regression", "lambdarank", "rank_xendcg"],
                   help="排序目标需配 --label cs_rank (relevance = 收益十分位)")
    f.add_argument("--rank-truncation", type=int, default=200, help="lambdarank 截断层级 (每 query 只对前 k 个文档算 lambda)")
    f.add_argument("--horizon", type=int, default=HORIZON)
    f.add_argument("--domain", default="all_market",
                   choices=["all_market", "sp500", "ndx100", "r1000", "tmt", "value", "growth", "highdiv"],
                   help="训练与标签的截面域; 非 all_market 时样本限制在成分股内")
    f.add_argument("--num-leaves", type=int, default=31)
    f.add_argument("--min-leaf", type=int, default=500)
    f.add_argument("--lr", type=float, default=0.05)
    f.add_argument("--rounds", type=int, default=150)
    f.add_argument("--train-months", type=int, default=TRAIN_MONTHS)
    f.add_argument("--colsample", type=float, default=LGB_PARAMS["colsample_bytree"])
    f.add_argument("--subsample", type=float, default=LGB_PARAMS["subsample"])
    f.add_argument("--lambda-l2", type=float, default=LGB_PARAMS["lambda_l2"])
    f.add_argument("--heads", default="all", choices=["all", "alpha", "risk"],
                   help="all=32 头; alpha=只取 alpha 头 (alpha_dim 读自 npz); risk=只取 risk 头")
    f.add_argument("--seed-agg", default="none", choices=["none", "mean", "matched"],
                   help="none=每 seed 32 头各为特征 (3 seed=96/路径); mean=按下标跨 seed 等权→32/路径 (用户 2026-09-05); "
                        "matched=带符号匈牙利匹配对齐后再平均→32/路径")
    f.add_argument("--paths", default="weekly",
                   help="逗号分隔的 Stage-1 路径; 'daily,weekly' = 192 特征跨路径融合 (SPEC 0.4.3), 'daily' = daily 单路 96")
    f.add_argument("--feat-dtype", default="float32", choices=["float32", "float16"],
                   help="pooled 特征张量精度; 192 特征 (daily,weekly) 用 float16 省一半内存, 对 255-bin 树无损")
    f.add_argument("--per-seed", action="store_true",
                   help="旧路径: 逐 seed 各训一棵 (32 特征) 再 zscore 等权; 仅供复现 2026-09-04 记录的结果")
    f.add_argument("--mode", default="monthly", choices=["monthly", "annual"],
                   help="monthly=短树逐月重训; annual=长树逐年重训 (SPEC §10.1)")
    f.add_argument("--train-years", type=int, default=1,
                   help="annual 模式的训练窗年数 (SPEC 长树取 Y-1 即 1)")
    f.add_argument("--tag", default="")
    f.set_defaults(fn=fit)
    args = parser.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
