"""r4 Stage-2 LightGBM 树模型 (华源对齐) — 用 stage1 的 32 因子拟合完整因子。

华源范式 (tmp/树模型/train_stylenet.py): LightGBM 回归, 弱因子作特征, 每 seed 一棵树后平均。
r4 对齐: 特征 = stage1 的 16 alpha + 16 risk = 32 因子; 标签 = cs_zscore(fwd_ret20) 原始不中性化
(用户 2026-06-23 定 horizon=20 + r4 不中性化原则; 与华源唯一差异是华源用 10日中性化标签)。

结构 (每 dataset 独立, 每 serving_year):
  训练: oos(验证年 Y-1) 的 32 因子 + 标签 → LightGBM
  预测: serving(部署年 Y) 的 32 因子 → 因子分数; 5 seed 取平均 → 该年因子
  跨年拼接 → dataset 因子; daily/weekly 各 cs_zscore 后等权平均 → 完整因子

用法:
  python tree_r4.py fit --round r4 --datasets daily,weekly --years 2018,2019 --seeds 0,1,2,3,4
输出: rounds/r4/results/stage2_tree_subset/{daily,weekly,merged}_factor.parquet (wide: date x order_book_id)
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import factor_r5 as FM            # noqa: E402
import train_r6 as TR             # noqa: E402

FACTOR_COLS = [f"f{j:02d}" for j in range(FM.N_ALPHA + FM.N_RISK)]

# 华源 LightGBM 超参 (tmp/树模型/train_stylenet.py:24-34)
# num_threads 必须显式设小: 不设则 LGB 抢满核, 与 5090a 上 weekly 训练线程颠簸 → 7min/模型 (实测)
LGB_PARAMS = {
    "objective": "regression",
    "boosting_type": "gbdt",
    "num_leaves": 200,
    "min_data_in_leaf": 1000,
    "subsample": 0.5,
    "colsample_bytree": 0.8,
    "num_threads": 6,                # 限核避免与训练进程颠簸 (~64s/模型)
    "verbose": -1,
}
NUM_ESTIMATORS = 200


def _cs_zscore(s: pd.Series, *, clip: float = 5.0) -> pd.Series:
    """按 trade_date 截面 zscore + clip。index = [trade_date, order_book_id]。"""
    g = s.groupby(level="trade_date")
    z = (s - g.transform("mean")) / g.transform("std").replace(0, np.nan)
    return z.clip(-clip, clip)


def _neutralize_label(s: pd.Series) -> pd.Series:
    """fwd_ret20 标签按截面做 行业(SW1)+log市值 中性化 (残差), 复用 quant_core 回测同口径 (D3, 2026-06-29)。
    行业 PIT: industry matrix biz_date<=T ffill as-of; 市值: 日频。逐 trade_date 调 _neutralize_cross_section。"""
    from quant_core.data.adapter import MatrixAdapter
    from quant_core.factor.backtest import _neutralize_cross_section
    adp = MatrixAdapter()
    ind = adp.get_matrix("ricequant_cn_eq_stock_industry_sw1_firstindustrycode")
    cap = adp.get_matrix("ricequant_cn_eq_stock_valuation_1d_market_cap")
    ind.index = pd.to_datetime(ind.index); cap.index = pd.to_datetime(cap.index)
    ind = ind.sort_index(); cap = cap.sort_index()
    dates = pd.DatetimeIndex(sorted(s.index.get_level_values("trade_date").unique()))
    ind_d = ind.reindex(dates, method="ffill")        # PIT as-of 行业 (稀疏快照 ffill 到日频)
    cap_d = cap.reindex(dates, method="ffill")
    out = []
    for dt, grp in s.groupby(level="trade_date"):
        syms = grp.index.get_level_values("order_book_id")
        cs = pd.Series(grp.to_numpy(), index=syms)
        ind_cs = ind_d.loc[dt].reindex(syms) if dt in ind_d.index else None
        cap_cs = cap_d.loc[dt].reindex(syms) if dt in cap_d.index else None
        resid = _neutralize_cross_section(cs, industry=ind_cs, size=cap_cs)
        resid.index = pd.MultiIndex.from_arrays(
            [[dt] * len(resid), resid.index], names=["trade_date", "order_book_id"])
        out.append(resid)
    return pd.concat(out) if out else s


def _build_label(round_name: str, *, neutralize: bool = False, horizon: int = 20) -> pd.Series:
    """cs_zscore(fwd_ret{horizon}), index=[trade_date, order_book_id]。dataset 无关, 用 daily pack。
    neutralize=True: 先按截面对 行业(SW1)+log市值 中性化(残差), 再 zscore。
    horizon: 20=pack.ret_long (r4/r5 口径); 10=pack.ret_short (华源树标签 ret_10day_neutral 口径)。"""
    pack = TR.build_pack("daily")
    ret = (pack.ret_short if int(horizon) == 10 else pack.ret_long).astype(np.float32)   # [n_dates, n_sym]
    mask = np.asarray(pack.tradeable) & np.isfinite(ret)
    df = pd.DataFrame(np.where(mask, ret, np.nan), index=pack.dates, columns=pack.symbols)
    s = df.stack(dropna=True)
    s.index = s.index.set_names(["trade_date", "order_book_id"])
    s = s.astype(np.float32)
    if neutralize:
        s = _neutralize_label(s)
    return _cs_zscore(s.astype(np.float32)).dropna()


def _cs_normalize(df: pd.DataFrame) -> pd.DataFrame:
    """每个因子列按 trade_date 截面 rank_pct (中心化)。
    原华源口径是 rank_pct + robust-zscore(MAD); 但 rank_pct 已是均匀分布, 其 median≈0.5/MAD≈0.25 近常数,
    robust-zscore 只是对 rank_pct 的固定单调再缩放 —— **LightGBM 按 rank 分裂、对单调变换不变**, 故对树等价。
    省去 3 趟 groupby(median/mad/transform) → ~2x 快, 树结果不变 (用户 2026-06-24 改本地侧加速)。"""
    return (df.groupby(level="trade_date").rank(pct=True) - 0.5).fillna(0.0)


def _load_factors(round_name: str, dataset: str, year: int, seed: int, scope: str) -> pd.DataFrame:
    p = TR._round_dir(round_name) / "results" / f"stage1_{scope}" / dataset / str(year) / f"seed_{seed}_factors.parquet"
    if not p.exists():
        raise FileNotFoundError(p)
    df = pd.read_parquet(p)
    df["trade_date"] = pd.to_datetime(df["trade_date"])
    return df.set_index(["trade_date", "order_book_id"])


def _fit_one(round_name: str, dataset: str, serving_year: int, seed: int, label: pd.Series,
             *, overwrite: bool = False, feat_cols: list = FACTOR_COLS, cache_tag: str = ""):
    """单 (dataset, year, seed): oos 训练 → serving 预测, 返回 serving 因子 Series。

    feat_cols: 喂树的特征列 (默认全 32; alpha-only 传 FACTOR_COLS[:16] = 16 弱 alpha, 不含 risk)。
    cache_tag: 缓存/输出命名隔离 (alpha-only 与 all-32 树各自一份 _pred_cache, 不互撞)。
    增量缓存: 预测落 _pred_cache/{dataset}{_tag}_y{year}_s{seed}.parquet; 命中则跳过 LGB 重训。
    """
    cache_dir = TR._round_dir(round_name) / "results" / "stage2_tree_subset" / "_pred_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    tag = f"_{cache_tag}" if cache_tag else ""
    cpath = cache_dir / f"{dataset}{tag}_y{serving_year}_s{seed}.parquet"
    if cpath.exists() and not overwrite:
        pred = pd.read_parquet(cpath)["score"]
        return pred, -1, int(pred.index.get_level_values("trade_date").nunique())   # ntrain=-1 标记命中缓存
    import lightgbm as lgb
    # 华源对齐: 每个因子列截面 rank_pct + robust-zscore (raw 直喂 → 标准化)
    oos = _cs_normalize(_load_factors(round_name, dataset, serving_year, seed, "oos")[feat_cols])
    serv = _cs_normalize(_load_factors(round_name, dataset, serving_year, seed, "serving")[feat_cols])
    train = oos.join(label.rename("y"), how="inner").dropna()
    if train.empty:
        raise RuntimeError(f"{dataset} y{serving_year} s{seed} oos∩label 为空")
    params = dict(LGB_PARAMS, seed=seed)
    model = lgb.train(params, lgb.Dataset(train[feat_cols].to_numpy(np.float32),
                                          label=train["y"].to_numpy(np.float32)),
                      num_boost_round=NUM_ESTIMATORS)
    pred = pd.Series(model.predict(serv.to_numpy(np.float32)), index=serv.index, name="score")
    pred.to_frame().to_parquet(cpath)
    return pred, int(len(train)), int(serv.index.get_level_values("trade_date").nunique())


def cmd_fit(args: argparse.Namespace) -> int:
    datasets = [d.strip() for d in args.datasets.split(",") if d.strip()]
    years: list[int] = []
    for part in str(args.years).split(","):
        part = part.strip()
        if "-" in part:
            a, b = map(int, part.split("-")); years += list(range(a, b + 1))
        elif part:
            years.append(int(part))
    years = sorted(set(years))
    seeds = [int(s) for s in str(args.seeds).split(",") if str(s).strip()]
    out_dir = TR._round_dir(args.round) / "results" / "stage2_tree_subset"
    out_dir.mkdir(parents=True, exist_ok=True)
    # 喂树特征列按 dataset 真实头数 (DATASET_NHEAD) 解析, 修复原硬编码 f00-f31 对非16头(如 a6 6+6)越界 (D4, 2026-06-29)
    alpha_only = bool(getattr(args, "alpha_only", False))
    neutralize = bool(getattr(args, "neutralize_label", False))
    suffix = ("_alphatree" if alpha_only else "") + ("_neut" if neutralize else "")
    cache_tag = ("alpha" if alpha_only else "") + ("neut" if neutralize else "")
    TR._log(args.round, f"tree fit: {'alpha-only' if alpha_only else 'all-heads'} 特征 + label{'(行业市值中性化)' if neutralize else '(不中性化)'}, 后缀='{suffix}'")

    label = _build_label(args.round, neutralize=neutralize)
    TR._log(args.round, f"tree label: {len(label)} 行, {label.index.get_level_values('trade_date').nunique()} 日")

    dataset_factor: dict[str, pd.Series] = {}
    for dataset in datasets:
        na, nr = TR.DATASET_NHEAD.get(dataset, (FM.N_ALPHA, FM.N_RISK))
        feat_cols = [f"f{j:02d}" for j in range(na)] if alpha_only else [f"f{j:02d}" for j in range(na + nr)]
        TR._log(args.round, f"tree {dataset}: feat_cols={len(feat_cols)} ({'alpha %d' % na if alpha_only else 'alpha+risk %d+%d' % (na, nr)})")
        year_parts = []
        for year in years:
            # 预切 oos 年 (year-1) label, 避免每次 join 全量 14.5M 行
            label_y = label[label.index.get_level_values("trade_date").year == year - 1].sort_index()
            seed_preds = []
            for seed in seeds:
                try:
                    pred, ntr, nser = _fit_one(args.round, dataset, year, seed, label_y,
                                               overwrite=bool(getattr(args, "overwrite", False)),
                                               feat_cols=feat_cols, cache_tag=cache_tag)
                except FileNotFoundError:
                    TR._log(args.round, f"tree {dataset} y{year} s{seed}: 缺 oos/serving, 跳过")
                    continue                                          # 容忍缺 seed (如 daily 2025 仅4个)
                seed_preds.append(pred)
                tag = "cached" if ntr < 0 else f"train={ntr}"
                TR._log(args.round, f"tree {dataset} y{year} s{seed}: {tag} serve_dates={nser}")
            if not seed_preds:
                continue
            # 5 seed 平均 (华源 multiseeds)
            avg = pd.concat(seed_preds, axis=1).mean(axis=1)
            year_parts.append(avg)
        ds = pd.concat(year_parts).rename("score")
        dataset_factor[dataset] = ds
        wide = ds.unstack("order_book_id").sort_index()
        wide.to_parquet(out_dir / f"{dataset}{suffix}_factor.parquet")
        TR._log(args.round, f"tree {dataset}{suffix} 因子: {wide.shape[0]} 日 x {wide.shape[1]} 股 -> {dataset}{suffix}_factor.parquet")

    # 等权合并: 各 dataset 因子按截面 zscore 后等权平均
    if len(dataset_factor) >= 2:
        zs = [ _cs_zscore(s) for s in dataset_factor.values() ]
        merged = pd.concat(zs, axis=1).mean(axis=1).rename("score").dropna()
        wide = merged.unstack("order_book_id").sort_index()
        wide.to_parquet(out_dir / f"merged{suffix}_factor.parquet")
        TR._log(args.round, f"tree merged{suffix}(等权 {'+'.join(dataset_factor)}): {wide.shape[0]} 日 x {wide.shape[1]} 股 -> merged{suffix}_factor.parquet")
    print(f"完成: {out_dir}")
    return 0


def cmd_formal(args: argparse.Namespace) -> int:
    """formal 系: stage1 直接 alpha_mean (16 alpha 均值) seed 平均, 每 dataset + 等权合并 (无树)。"""
    datasets = [d.strip() for d in args.datasets.split(",") if d.strip()]
    years: list[int] = []
    for part in str(args.years).split(","):
        part = part.strip()
        if "-" in part:
            a, b = map(int, part.split("-")); years += list(range(a, b + 1))
        elif part:
            years.append(int(part))
    years = sorted(set(years))
    seeds = [int(s) for s in str(args.seeds).split(",") if str(s).strip()]
    out_dir = TR._round_dir(args.round) / "results" / "stage2_tree_subset"
    out_dir.mkdir(parents=True, exist_ok=True)

    dataset_factor: dict[str, pd.Series] = {}
    for dataset in datasets:
        na = TR.DATASET_NHEAD.get(dataset, (FM.N_ALPHA, FM.N_RISK))[0]   # 各 dataset 实际 alpha 数 (a5=5/a10=10/a24=24/默认16); 修复原硬编码 f00-f15 对非16头错配
        alpha_cols = [f"f{j:02d}" for j in range(na)]
        parts = []
        for year in years:
            seed_means = []
            for seed in seeds:
                try:
                    serv = _load_factors(args.round, dataset, year, seed, "serving")
                except FileNotFoundError:
                    continue                                          # 容忍缺 seed (如 intraday 2019 仅4个)
                seed_means.append(serv[alpha_cols].mean(axis=1))      # alpha_mean per (date,sym)
            if not seed_means:
                continue                                              # 该年无任何 seed -> 跳过
            parts.append(pd.concat(seed_means, axis=1).mean(axis=1))  # seed 平均 (可用 seed)
        if not parts:
            TR._log(args.round, f"formal {dataset}: 无可用 serving, 跳过"); continue
        ds = pd.concat(parts).rename("score")
        dataset_factor[dataset] = ds
        ds.unstack("order_book_id").sort_index().to_parquet(out_dir / f"formal_{dataset}_factor.parquet")
        TR._log(args.round, f"formal {dataset}: {ds.index.get_level_values('trade_date').nunique()} 日 -> formal_{dataset}_factor.parquet")
    if len(dataset_factor) >= 2:
        # stage-2 等权组合: 各 dataset 因子先截面 zscore (统一量纲) 再等权平均
        zs = [_cs_zscore(s) for s in dataset_factor.values()]
        merged = pd.concat(zs, axis=1).mean(axis=1).rename("score").dropna()
        mname = (getattr(args, "merge_name", "") or "").strip() or "merged"   # 默认 merged; a6+feat9 传 a6feat9_eqw 避免覆盖旧作废 merged
        merged.unstack("order_book_id").sort_index().to_parquet(out_dir / f"formal_{mname}_factor.parquet")
        TR._log(args.round, f"formal {mname}(stage-2 等权 {'+'.join(dataset_factor)}): {merged.index.get_level_values('trade_date').nunique()} 日 -> formal_{mname}_factor.parquet")
    print(f"formal 完成: {out_dir}")
    return 0


def cmd_fit_hy(args: argparse.Namespace) -> int:
    """华源式短树 (对齐 tmp/树模型/train_stylenet.py 机制; 依据 rounds/r5/HUAYUAN_LOGIC_AUDIT.md, 2026-07-01):
      · 逐月重训 LGBM: 预测月 M 只用 M 前 12 个月滚动窗训练 (train_stylenet.py:102-105)
      · embargo: 训练窗裁到倒数第 12 个交易日 (:109-111 `trade_date <= dates[-12]`, 防 10 日标签前视)
      · 标签: fwd_ret10 行业(SW1)+log市值中性化 + 日截面 zscore (对齐 ret_10day(s)_neutral 近似口径)
      · 特征: 全部 alpha+risk 弱因子 _cs_normalize (华源喂 16α+16β; a6=6+6=12 列, 按 DATASET_NHEAD)
      · 特征一致性: 预测年 Y 任意月的 12 月训练窗 ⊆ [Y-1,Y] = ckpt Y 的 oos+serving 拼接面板
        (= 华源"当期 checkpoint 推理特征"机制, 短树无需长窗重推)
      · per-seed 独立训树 → 树分数按日截面 zscore → 跨 seed 等权 (multiseeds_stylenet.py 机制)
    输出: hytree_short_{dataset}_factor.parquet; 缓存 per (dataset,year,seed) 于 _pred_cache_hy/。
    """
    import lightgbm as lgb
    datasets = [d.strip() for d in args.datasets.split(",") if d.strip()]
    years: list[int] = []
    for part in str(args.years).split(","):
        part = part.strip()
        if "-" in part:
            a, b = map(int, part.split("-")); years += list(range(a, b + 1))
        elif part:
            years.append(int(part))
    years = sorted(set(years))
    seeds = [int(s) for s in str(args.seeds).split(",") if str(s).strip()]
    out_dir = TR._round_dir(args.round) / "results" / "stage2_tree_subset"
    cache_dir = out_dir / "_pred_cache_hy"
    cache_dir.mkdir(parents=True, exist_ok=True)

    label = _build_label(args.round, neutralize=True, horizon=10)
    TR._log(args.round, f"hytree label: fwd_ret10 中性化+zscore, {len(label)} 行 "
                        f"{label.index.get_level_values('trade_date').nunique()} 日")

    for dataset in datasets:
        na, nr = TR.DATASET_NHEAD.get(dataset, (FM.N_ALPHA, FM.N_RISK))
        feat_cols = [f"f{j:02d}" for j in range(na + nr)]
        TR._log(args.round, f"hytree {dataset}: feat_cols={len(feat_cols)} (α{na}+risk{nr})")
        seed_scores: list[pd.Series] = []
        for seed in seeds:
            parts = []
            for year in years:
                cpath = cache_dir / f"{dataset}_hy_y{year}_s{seed}.parquet"
                if cpath.exists() and not bool(getattr(args, "overwrite", False)):
                    parts.append(pd.read_parquet(cpath)["score"])
                    TR._log(args.round, f"hytree {dataset} y{year} s{seed}: cached")
                    continue
                try:
                    oos = _load_factors(args.round, dataset, year, seed, "oos")[feat_cols]
                    serv = _load_factors(args.round, dataset, year, seed, "serving")[feat_cols]
                except FileNotFoundError:
                    TR._log(args.round, f"hytree {dataset} y{year} s{seed}: 缺 oos/serving 面板, 跳过")
                    continue
                panel = _cs_normalize(pd.concat([oos, serv]).sort_index())
                del oos
                pdates = panel.index.get_level_values("trade_date")
                sdates = pd.DatetimeIndex(sorted(serv.index.get_level_values("trade_date").unique()))
                del serv
                month_preds = []
                for period in sorted({(d.year, d.month) for d in sdates}):
                    mdays = sdates[(sdates.year == period[0]) & (sdates.month == period[1])]
                    mstart = mdays.min()
                    lo = mstart - pd.DateOffset(months=12)
                    win_mask = (pdates >= lo) & (pdates < mstart)
                    uniq = sorted(pdates[win_mask].unique())
                    if len(uniq) < 60:                                 # 窗内交易日不足, 无法可靠训练
                        TR._log(args.round, f"hytree {dataset} y{year} s{seed} {period[0]}-{period[1]:02d}: 窗仅{len(uniq)}日, 跳过")
                        continue
                    cutoff = uniq[-12]                                  # embargo: 对齐源码 `<= dates[-12]`
                    train = panel[win_mask & (pdates <= cutoff)].join(label.rename("y"), how="inner").dropna()
                    if len(train) < 5000:
                        TR._log(args.round, f"hytree {dataset} y{year} s{seed} {period[0]}-{period[1]:02d}: 训练样本仅{len(train)}, 跳过")
                        continue
                    params = dict(LGB_PARAMS, seed=seed)
                    model = lgb.train(params,
                                      lgb.Dataset(train[feat_cols].to_numpy(np.float32),
                                                  label=train["y"].to_numpy(np.float32)),
                                      num_boost_round=NUM_ESTIMATORS)
                    mrows = panel[pdates.isin(mdays)]
                    month_preds.append(pd.Series(model.predict(mrows[feat_cols].to_numpy(np.float32)),
                                                 index=mrows.index, name="score"))
                if not month_preds:
                    continue
                ypred = pd.concat(month_preds)
                ypred.to_frame().to_parquet(cpath)
                parts.append(ypred)
                TR._log(args.round, f"hytree {dataset} y{year} s{seed}: {len(month_preds)} 月 "
                                    f"{ypred.index.get_level_values('trade_date').nunique()} 日 -> cache")
            if not parts:
                TR._log(args.round, f"hytree {dataset} s{seed}: 无产出, 跳过")
                continue
            seed_scores.append(_cs_zscore(pd.concat(parts).sort_index()))   # per-seed 按日 zscore (multiseeds 量纲)
        if not seed_scores:
            TR._log(args.round, f"hytree {dataset}: 全 seed 无产出")
            continue
        avg = pd.concat(seed_scores, axis=1).mean(axis=1).rename("score").dropna()
        wide = avg.unstack("order_book_id").sort_index()
        wide.to_parquet(out_dir / f"hytree_short_{dataset}_factor.parquet")
        TR._log(args.round, f"hytree_short {dataset}: {wide.shape[0]} 日 x {wide.shape[1]} 股 "
                            f"({len(seed_scores)} seed 等权) -> hytree_short_{dataset}_factor.parquet")
    print(f"hytree 完成: {out_dir}")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description="r4 Stage-2 LightGBM 树 (华源对齐)")
    sub = p.add_subparsers(dest="cmd")
    c = sub.add_parser("fit")
    c.add_argument("--round", default="r6")
    c.add_argument("--datasets", default="daily,weekly")
    c.add_argument("--years", default="2018,2019")
    c.add_argument("--seeds", default="0,1,2,3,4")
    c.add_argument("--overwrite", action="store_true", help="强制重训 (默认增量: 命中 _pred_cache 则跳过 LGB)")
    c.add_argument("--alpha-only", action="store_true", help="只喂 alpha 头(不喂 risk); 输出 *_alphatree_factor.parquet")
    c.add_argument("--neutralize-label", action="store_true", help="标签 fwd_ret20 先做行业(SW1)+log市值截面中性化再 zscore (D3); 输出 *_neut_factor.parquet")
    c.set_defaults(func=cmd_fit)
    ch = sub.add_parser("fit-hy", help="华源式短树: 逐月重训+12月滚窗+embargo+fwd_ret10中性化标签+per-seed树后zscore等权")
    ch.add_argument("--round", default="r6")
    ch.add_argument("--datasets", default="weekly_r1_rgru_astgnn_a6")
    ch.add_argument("--years", default="2018-2026")
    ch.add_argument("--seeds", default="0,1,2,3,4")
    ch.add_argument("--overwrite", action="store_true", help="忽略 _pred_cache_hy 缓存强制重训")
    ch.set_defaults(func=cmd_fit_hy)
    cf = sub.add_parser("formal")
    cf.add_argument("--round", default="r6")
    cf.add_argument("--datasets", default="daily,weekly")
    cf.add_argument("--years", default="2018,2019,2020,2021")
    cf.add_argument("--seeds", default="0,1,2,3,4")
    cf.add_argument("--merge-name", default="", help="多 dataset stage-2 等权合并输出名 formal_{NAME}_factor.parquet (默认 merged; a6+feat9 组合传 a6feat9_eqw 避免覆盖旧作废 merged)")
    cf.set_defaults(func=cmd_formal)
    args = p.parse_args()
    if not getattr(args, "func", None):
        p.print_help(); return 1
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
