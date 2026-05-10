"""BARRA CNE6 Structurer — 编排核心计算 (P1+P2: descriptors→preprocessing→WLS;
P3: 因子协方差; P4: 特质风险)。

复刻自 research/tool/barra_cne6_guojun/exploration/run_p{1,3,4}_*.py,
适配 gild_wind 字段命名 + 日频输出 + 按年切片存储。

工作流程:
  - 仅 P1+P2: 加载原始数据 → descriptors → preprocessing → WLS → 按年切片
  - 仅 P3/P4: 跳过 P1+P2, 直接从 .cache 加载已有产物 → 估计 → 按年切片
  - 同时全部: P1+P2 计算后保留内存对象, P3+P4 复用
"""

from __future__ import annotations

import logging
import warnings
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from common.cache_path import CACHE_ROOT
from data.pipeline.base.structurer import BaseStructurer
from data.pipeline.sources.internal.cn_eq_barra_cne6_jianghai.recognizer import (
    ComputePlan, DATASETS,
)
from data.pipeline.sources.internal.cn_eq_barra_cne6_jianghai._algos import (
    data_loader as dl,
    fundamental_loader as fl,
    descriptors as desc,
    preprocessing as pp,
    regression as reg,
    factor_covariance as fc,
    specific_risk as sr,
)
from data.pipeline.sources.internal.cn_eq_barra_cne6_jianghai._algos.algo_config import (
    H_F, VRA_WINDOW, MC_SIMULATIONS, STRUCTURAL_FACTORS,
    STYLE_DESCRIPTORS, CATEGORY_WEIGHTS,
)

warnings.filterwarnings("ignore", category=FutureWarning)
warnings.filterwarnings("ignore", category=UserWarning, module="qlib")

logger = logging.getLogger(__name__)

CACHE_BARRA = CACHE_ROOT / "internal" / "cn_eq_barra_cne6_jianghai"

P1_P2_DATASETS = {"factor_exposure", "factor_returns", "residuals", "regression_stats"}
P3_P4_DATASETS = {"factor_covariance", "specific_risk"}


def _resolve_needed_descriptors(target_factors: set[str]) -> set[str]:
    """反查目标风格因子所需的三级描述变量集合."""
    descs: set[str] = set()
    for f in target_factors:
        if f in STYLE_DESCRIPTORS:
            descs.update(STYLE_DESCRIPTORS[f])
    return descs


def _resolve_dependent_categories(target_factors: set[str]) -> set[str]:
    """反查目标风格因子所属的一级大类 (用 CATEGORY_WEIGHTS.keys 名).

    仅在单因子模式下用于决定哪些 category_factors parquet 需要重写.
    """
    cats: set[str] = set()
    for cat_name, weights in CATEGORY_WEIGHTS.items():
        if set(weights.keys()) & target_factors:
            cats.add(cat_name)
    return cats


class BarraStructurer(BaseStructurer):

    def structure(self, recognized_data: Any, **kwargs: Any) -> list[dict[str, Any]]:
        plan: ComputePlan = recognized_data

        if not plan.datasets_to_run:
            logger.info("所有数据集均已最新, 无需计算")
            return []

        records: list[dict[str, Any]] = []
        target_years = plan.target_years
        ds_to_run = set(plan.datasets_to_run.keys())
        need_p1_p2 = bool(ds_to_run & P1_P2_DATASETS)
        need_p3 = "factor_covariance" in ds_to_run
        need_p4 = "specific_risk" in ds_to_run

        # 内存缓存 (跨 P1+P2 → P3+P4 复用, 仅当同时计算时填充)
        cache = {
            "style_factors": None,
            "factor_returns": None,
            "residuals": None,
            "ctx": None,
        }

        # ── P1+P2: descriptors → preprocessing → WLS ───────────────────
        if need_p1_p2:
            self._run_p1_p2(plan, records, cache)

        # ── P3: 因子协方差 ──────────────────────────────────────────────
        if need_p3:
            self._run_p3(plan, records, cache)

        # ── P4: 特质风险 ───────────────────────────────────────────────
        if need_p4:
            self._run_p4(plan, records, cache)

        logger.info(f"  共生成 {len(records)} 条 records")
        return records

    # ──────────────────────────────────────────────────────────────────
    # P1+P2: 原 5 步流程
    # ──────────────────────────────────────────────────────────────────

    def _run_p1_p2(
        self, plan: ComputePlan, records: list[dict[str, Any]], cache: dict[str, Any]
    ) -> None:
        target_years = plan.target_years
        target_min = min(target_years)
        target_max = max(target_years)
        data_start = plan.data_load_min_year

        # 单因子模式: 反查需要重算的描述符, 并准备 cache 读回计划
        target_factors = plan.target_factors
        needed_descs: set[str] | None = None
        kept_factors: set[str] = set()
        kept_categories: set[str] = set()
        if target_factors:
            needed_descs = _resolve_needed_descriptors(target_factors)
            # kept = cache 里实际存在的因子 - target (cache 可能缺 Analyst Sentiment 等)
            fe_dir = CACHE_BARRA / "factor_exposure"
            cache_factors = {
                d.name for d in fe_dir.iterdir() if d.is_dir()
            } if fe_dir.exists() else set()
            kept_factors = cache_factors - target_factors
            affected_cats = _resolve_dependent_categories(target_factors)
            fel1_dir = CACHE_BARRA / "factor_exposure_l1"
            cache_cats = {
                d.name for d in fel1_dir.iterdir() if d.is_dir()
            } if fel1_dir.exists() else set()
            kept_categories = cache_cats - affected_cats
            logger.info(
                f"  [单因子模式] target_factors={sorted(target_factors)}, "
                f"needed_descs={sorted(needed_descs)}, "
                f"kept_factors({len(kept_factors)}): {sorted(kept_factors)}, "
                f"affected_cats={sorted(affected_cats)}, "
                f"kept_categories({len(kept_categories)}): {sorted(kept_categories)}"
            )

        logger.info(
            f"P1+P2 数据加载: {data_start}-{target_max}, "
            f"因子输出: {target_min}-{target_max}, "
            f"待算: {sorted(set(plan.datasets_to_run) & P1_P2_DATASETS)}"
        )

        logger.info("[1/6] 加载行情 / 估值 / 行业 / 财务 / 一致预期 数据...")
        ctx = self._load_raw_data(data_start, target_max)

        logger.info("[2/6] 计算市场类描述变量...")
        raw_descriptors = self._compute_market_descriptors(ctx, needed_descs=needed_descs)

        logger.info("[3/6] 计算基本面描述变量 (gild_wind)...")
        self._compute_fundamental_descriptors(
            raw_descriptors, ctx, data_start, target_max,
            needed_descs=needed_descs,
        )

        logger.info("[4/6] 预处理 (去极值→标准化→缺失填充→合成→正交化)...")
        target_dates = ctx["stock_returns"].loc[
            f"{target_min}-01-01":f"{target_max}-12-31"
        ].index
        style_factors, category_factors = pp.run_preprocessing_pipeline(
            raw_descriptors, ctx["circ_mv"], ctx["industry_map_fn"],
            target_dates=target_dates,
            universe_mask=ctx["universe_mask"],  # v3: 仅活跃股填充中位数
        )

        # 单因子模式: 从 .cache 读回其他风格因子 + 非受影响大类, 合并进 style_factors
        # 以便 WLS 用完整 20 风格 + 30 行业截面.
        if target_factors:
            logger.info(
                f"  [单因子模式] 从 cache 读回 {len(kept_factors)} 个非目标风格因子 "
                f"+ {len(kept_categories)} 个非受影响 L1 大类..."
            )
            cached_style, cached_category = self._load_kept_factors_from_cache(
                kept_factors, kept_categories,
                year_range=range(data_start, target_max + 1),
                target_dates=target_dates,
                columns_ref=ctx["stock_returns"].columns,
            )
            # 校验: 新算的 target_factors 必须都存在
            missing_targets = target_factors - set(style_factors.keys())
            if missing_targets:
                raise RuntimeError(
                    f"单因子模式: 目标因子未被 preprocessing 合成成功: {missing_targets}. "
                    f"检查 needed_descs 是否完整覆盖 STYLE_DESCRIPTORS[{missing_targets}]"
                )
            # 校验: cache 读回的因子必须齐全
            missing_cached = kept_factors - set(cached_style.keys())
            if missing_cached:
                raise RuntimeError(
                    f"单因子模式: cache 缺失以下因子的 parquet, 无法合并: {missing_cached}. "
                    f"请先跑一次全量计算产生完整 factor_exposure."
                )
            style_factors = {**cached_style, **style_factors}
            category_factors = {**cached_category, **category_factors}

        logger.info(f"  二级风格因子数: {len(style_factors)}, 一级大类因子数: {len(category_factors)}")
        for name, df in style_factors.items():
            valid_pct = df.notna().mean().mean() * 100
            logger.info(f"    [二级] {name}: 覆盖率 {valid_pct:.1f}%")
        for name, df in category_factors.items():
            valid_pct = df.notna().mean().mean() * 100
            logger.info(f"    [一级] {name}: 覆盖率 {valid_pct:.1f}%")

        # WLS 回归
        if any(ds in plan.datasets_to_run for ds in ("factor_returns", "residuals", "regression_stats")):
            logger.info("[5/6] 执行 WLS 日频回归...")
            date_mask = (ctx["stock_returns"].index >= pd.Timestamp(f"{target_min}-01-01")) & \
                        (ctx["stock_returns"].index <= pd.Timestamp(f"{target_max}-12-31"))
            stock_returns_target = ctx["stock_returns"].loc[date_mask]
            factor_returns, residuals, r2 = reg.run_daily_regression(
                stock_returns_target, style_factors,
                ctx["circ_mv"], ctx["industry_map_fn"], ctx["universe_mask"],
            )
            logger.info(
                f"  回归天数: {len(factor_returns)}, 平均 R²_UC: {r2.mean():.4f} (预期 ~0.39)"
            )
        else:
            factor_returns = pd.DataFrame()
            residuals = pd.DataFrame()
            r2 = pd.Series(dtype=float)

        # 缓存以供 P3+P4 复用
        cache["style_factors"] = style_factors
        cache["factor_returns"] = factor_returns
        cache["residuals"] = residuals
        cache["ctx"] = ctx

        # 2026-04-22 对齐 Barra CNE5 官方: factor_exposure 保留全 universe 有值,
        # IPO 0 天起即有因子暴露 (依赖描述变量动态窗口, 见 descriptors.py).
        # universe_mask 仅在 WLS 回归层面过滤 (避免新股首日噪音污染截面权重),
        # 不再反向作用于 factor_exposure (撤销 M4 旧逻辑).
        # ST/退市股的过滤通过 build_stock_universe 返回的 mask 影响 WLS 即可,
        # factor_exposure 保留真实暴露值给下游自行筛选.

        # 切片产出
        logger.info("[6/6] P1+P2 按年切片...")
        # 单因子模式下, factor_exposure / factor_exposure_l1 只重写目标+受影响 L1;
        # factor_returns / residuals / regression_stats 仍全量重写 (WLS 结果已变).
        fe_filter: set[str] | None = target_factors if target_factors else None
        cat_filter: set[str] | None = (
            _resolve_dependent_categories(target_factors) if target_factors else None
        )
        for ds, years in plan.datasets_to_run.items():
            if ds not in P1_P2_DATASETS:
                continue
            if ds == "factor_exposure":
                self._records_factor_exposure(
                    records, style_factors, years, factor_filter=fe_filter,
                )
                # 📖 M-5 修复: SPEC §5.2 要求一级大类因子 (T, N, 8) 落盘
                self._records_category_exposure(
                    records, category_factors, years, factor_filter=cat_filter,
                )
            elif ds == "factor_returns":
                self._records_yearly_df(records, ds, factor_returns, years)
            elif ds == "residuals":
                self._records_yearly_df(records, ds, residuals, years)
            elif ds == "regression_stats":
                self._records_yearly_df(
                    records, ds, r2.to_frame("R2_UC"), years,
                    relative_subdir="regression_stats/r2_uc",
                )

    # ──────────────────────────────────────────────────────────────────
    # P3: 因子协方差矩阵估计
    # ──────────────────────────────────────────────────────────────────

    def _run_p3(
        self, plan: ComputePlan, records: list[dict[str, Any]], cache: dict[str, Any]
    ) -> None:
        target_years = plan.datasets_to_run["factor_covariance"]
        logger.info(f"P3 因子协方差: target_years={target_years}")

        # 加载 factor_returns: 优先内存, 但需覆盖足够回溯窗口 (H_F+VRA_WINDOW)
        fr_df = cache.get("factor_returns")
        min_lookback = H_F + VRA_WINDOW
        if fr_df is not None and not fr_df.empty:
            first_target = pd.Timestamp(f"{min(target_years)}-01-01")
            pre_target = fr_df.loc[:first_target]
            if len(pre_target) < min_lookback:
                logger.info(
                    f"  P3: 内存 factor_returns 仅 {len(pre_target)} 天回溯 "
                    f"(需 {min_lookback}), 从磁盘扩充"
                )
                fr_df = None
        if fr_df is None or fr_df.empty:
            lookback_years = max(5, (min_lookback // 240) + 2)
            fr_df = self._load_concat_yearly(
                CACHE_BARRA / "factor_returns",
                year_range=range(min(target_years) - lookback_years,
                                 max(target_years) + 1),
            )
        if fr_df is None or fr_df.empty:
            logger.error("P3 跳过: factor_returns 缓存不存在 (请先跑 P1+P2)")
            return

        # 清理 NaN 列 + 填 0 (与 research run_p3 一致)
        nan_cols = fr_df.columns[fr_df.isna().all()]
        if len(nan_cols) > 0:
            logger.info(f"  P3: 移除全 NaN 列 {len(nan_cols)} 个: {list(nan_cols)[:3]}...")
            fr_df = fr_df.drop(columns=nan_cols)
        n_nan = fr_df.isna().sum().sum()
        if n_nan > 0:
            logger.info(f"  P3: 填充 {n_nan} 个 NaN 为 0")
            fr_df = fr_df.fillna(0.0)

        # 限定 target_dates 为 target_years 中的交易日
        target_mask = fr_df.index.year.isin(target_years)
        target_dates = fr_df.index[target_mask]

        # 数据量校验
        min_required = H_F + VRA_WINDOW
        first_target_idx = fr_df.index.get_loc(target_dates[0])
        if first_target_idx < min_required:
            logger.warning(
                f"P3: 首个 target 日期 {target_dates[0].date()} 前有 {first_target_idx} 天历史, "
                f"少于所需 {min_required} 天 ({H_F}+{VRA_WINDOW})。前期日期会自动跳过。"
            )

        logger.info(
            f"  P3: factor_returns 全期 {len(fr_df)} 天 × {fr_df.shape[1]} 因子, "
            f"目标 {len(target_dates)} 天 ({target_dates[0].date()}~{target_dates[-1].date()})"
        )

        cov_dict, vol_df, vra_series = fc.run_daily_factor_covariance(
            fr_df, target_dates=target_dates, mc_sims=MC_SIMULATIONS,
        )
        logger.info(
            f"  P3 完成: {len(cov_dict)} 天 cov 矩阵, λ_F mean={vra_series.mean():.4f}"
        )

        # 按年切片产出
        factor_names = fr_df.columns.tolist()
        valid_dates = sorted(cov_dict.keys())
        cov_3d_full = np.stack([cov_dict[d] for d in valid_dates])

        # vol_df + vra_series 转 DatetimeIndex (run_daily_factor_covariance 已是)
        for year in target_years:
            year_mask = pd.DatetimeIndex(valid_dates).year == year
            year_indices = np.where(year_mask)[0]
            if len(year_indices) == 0:
                continue
            year_dates = [valid_dates[i] for i in year_indices]

            # cov_matrices npz
            year_cov = cov_3d_full[year_indices]
            records.append({
                "relative_path": f"factor_covariance/cov_matrices/{year}.npz",
                "data": {
                    "dates": np.array([d.strftime("%Y-%m-%d") for d in year_dates]),
                    "factor_names": np.array(factor_names),
                    "cov": year_cov,
                },
                "format": "npz",
                "dataset": "factor_covariance",
                "year": year,
            })

            # factor_vol parquet
            year_vol = vol_df.loc[year_dates]
            records.append({
                "relative_path": f"factor_covariance/factor_vol/{year}.parquet",
                "data": year_vol,
                "format": "parquet",
                "dataset": "factor_covariance",
                "year": year,
            })

            # vra_lambda parquet
            year_vra = vra_series.loc[year_dates].to_frame("VRA_lambda")
            records.append({
                "relative_path": f"factor_covariance/vra_lambda/{year}.parquet",
                "data": year_vra,
                "format": "parquet",
                "dataset": "factor_covariance",
                "year": year,
            })

    # ──────────────────────────────────────────────────────────────────
    # P4: 特质风险矩阵估计
    # ──────────────────────────────────────────────────────────────────

    def _run_p4(
        self, plan: ComputePlan, records: list[dict[str, Any]], cache: dict[str, Any]
    ) -> None:
        target_years = plan.datasets_to_run["specific_risk"]
        logger.info(f"P4 特质风险: target_years={target_years}")

        # 加载 residuals (需足够回溯以估计特质波动率)
        residuals_df = cache.get("residuals")
        min_hist_days = 120
        if residuals_df is not None and not residuals_df.empty:
            first_target = pd.Timestamp(f"{min(target_years)}-01-01")
            pre_target = residuals_df.loc[:first_target]
            if len(pre_target) < min_hist_days:
                logger.info(
                    f"  P4: 内存 residuals 仅 {len(pre_target)} 天回溯 "
                    f"(需 {min_hist_days}), 从磁盘扩充"
                )
                residuals_df = None
        if residuals_df is None or residuals_df.empty:
            residuals_df = self._load_concat_yearly(
                CACHE_BARRA / "residuals",
                year_range=range(min(target_years) - 1, max(target_years) + 1),
            )
        if residuals_df is None or residuals_df.empty:
            logger.error("P4 跳过: residuals 缓存不存在 (请先跑 P1+P2)")
            return

        # 加载 style exposures (factor_exposure/{factor}/{year}.parquet)
        style_factors = cache.get("style_factors")
        if style_factors is not None:
            first_factor_df = next(iter(style_factors.values()))
            pre_target = first_factor_df.loc[:pd.Timestamp(f"{min(target_years)}-01-01")]
            if len(pre_target) < min_hist_days:
                logger.info("  P4: 内存 style_factors 回溯不足, 从磁盘扩充")
                style_factors = None
        if style_factors is None:
            style_factors = self._load_factor_exposure_from_cache(
                year_range=range(min(target_years) - 1, max(target_years) + 1),
            )
        if not style_factors:
            logger.error("P4 跳过: factor_exposure 缓存不存在 (请先跑 P1)")
            return

        # 加载 circ_mv (P4 特有, 不依赖 P1+P2 cache)
        ctx = cache.get("ctx")
        if ctx is not None:
            circ_mv_df = ctx["circ_mv"]
            industry_map_fn = ctx["industry_map_fn"]
        else:
            data_start = min(target_years) - 1
            data_end = max(target_years)
            circ_mv_df = dl.load_circ_mv(data_start, data_end)
            industry_df = dl.load_industry_map()
            stocks = residuals_df.columns.tolist()
            def industry_map_fn(date):
                return dl.get_industry_at_date(industry_df, date, stocks)

        stocks = residuals_df.columns.tolist()

        # 构建 exposure_loader (含 STRUCTURAL_FACTORS + 行业 one-hot)
        target_mask = residuals_df.index.year.isin(target_years)
        target_dates = residuals_df.index[target_mask]
        if len(target_dates) == 0:
            logger.warning("P4 跳过: target_years 在 residuals 中无数据")
            return

        exposure_loader, K_str, style_names, all_industries = self._build_exposure_loader(
            style_factors, industry_map_fn, stocks, target_dates,
        )
        logger.info(
            f"  P4: 结构化因子 K_str={K_str} ({len(style_names)} 风格 + {len(all_industries)} 行业), "
            f"目标 {len(target_dates)} 天"
        )

        sigma_df, vra_series = sr.run_daily_specific_risk(
            residuals_df, exposure_loader, circ_mv_df, target_dates,
        )
        logger.info(
            f"  P4 完成: {len(sigma_df)} 天 specific_vol, λ_S mean={vra_series.mean():.4f}"
        )

        # 按年切片产出
        sigma_df.index = pd.to_datetime(sigma_df.index)
        vra_series.index = pd.to_datetime(vra_series.index)
        for year in target_years:
            year_sigma = sigma_df[sigma_df.index.year == year]
            if year_sigma.empty:
                continue
            records.append({
                "relative_path": f"specific_risk/specific_vol/{year}.parquet",
                "data": year_sigma,
                "format": "parquet",
                "dataset": "specific_risk",
                "year": year,
            })
            year_vra = vra_series[vra_series.index.year == year].to_frame("VRA_lambda_S")
            records.append({
                "relative_path": f"specific_risk/vra_lambda_s/{year}.parquet",
                "data": year_vra,
                "format": "parquet",
                "dataset": "specific_risk",
                "year": year,
            })

    # ──────────────────────────────────────────────────────────────────
    # 缓存加载工具
    # ──────────────────────────────────────────────────────────────────

    def _load_concat_yearly(
        self, base_dir: Path, year_range,
    ) -> pd.DataFrame | None:
        """加载 base_dir/{year}.parquet 并按年合并 (DatetimeIndex)。"""
        if not base_dir.exists():
            return None
        frames = []
        for y in year_range:
            fp = base_dir / f"{y}.parquet"
            if not fp.exists():
                continue
            df = pd.read_parquet(fp)
            if "trade_date" in df.columns:
                df = df.set_index("trade_date")
            df.index = pd.to_datetime(df.index)
            frames.append(df)
        if not frames:
            return None
        out = pd.concat(frames).sort_index()
        return out[~out.index.duplicated(keep="last")]

    def _load_factor_exposure_from_cache(self, year_range) -> dict[str, pd.DataFrame]:
        """从 factor_exposure/{factor}/{year}.parquet 加载所有因子。"""
        base = CACHE_BARRA / "factor_exposure"
        if not base.exists():
            return {}
        result = {}
        for factor_dir in sorted(base.iterdir()):
            if not factor_dir.is_dir():
                continue
            df = self._load_concat_yearly(factor_dir, year_range)
            if df is not None:
                result[factor_dir.name] = df
        return result

    def _load_kept_factors_from_cache(
        self,
        kept_factors: set[str],
        kept_categories: set[str],
        year_range,
        target_dates: pd.DatetimeIndex,
        columns_ref: pd.Index,
    ) -> tuple[dict[str, pd.DataFrame], dict[str, pd.DataFrame]]:
        """单因子模式专用: 从 .cache 读回非重算的二级风格因子 + 非受影响 L1 大类.

        返回的 DataFrame 按 target_dates / columns_ref 对齐, 方便直接喂入 WLS 或切片.
        """
        style_out: dict[str, pd.DataFrame] = {}
        for name in sorted(kept_factors):
            f_dir = CACHE_BARRA / "factor_exposure" / name
            df = self._load_concat_yearly(f_dir, year_range)
            if df is None:
                continue
            style_out[name] = df.reindex(index=target_dates, columns=columns_ref)

        cat_out: dict[str, pd.DataFrame] = {}
        for name in sorted(kept_categories):
            c_dir = CACHE_BARRA / "factor_exposure_l1" / name
            df = self._load_concat_yearly(c_dir, year_range)
            if df is None:
                continue
            cat_out[name] = df.reindex(index=target_dates, columns=columns_ref)

        return style_out, cat_out

    def _build_exposure_loader(
        self,
        style_factors: dict[str, pd.DataFrame],
        industry_map_fn,
        stocks: list[str],
        target_dates: pd.DatetimeIndex,
    ):
        """构建 P4 结构化回归用的 exposure_loader。

        K_str = STRUCTURAL_FACTORS 中可用的风格因子数 + 全部行业数
        """
        # 风格因子: 仅取 STRUCTURAL_FACTORS 中可用的, ffill 到 target_dates
        style_daily = {}
        for name in STRUCTURAL_FACTORS:
            if name not in style_factors:
                continue
            df = style_factors[name].reindex(columns=stocks)
            style_daily[name] = df.reindex(target_dates, method="ffill")

        # 行业映射缓存 (与 _algos/preprocessing.build_industry_panel 一致逻辑)
        industry_panel = pp.build_industry_panel(target_dates, stocks, industry_map_fn)

        all_industries = sorted(set(
            v for v in industry_panel.values.ravel() if isinstance(v, str)
        ))
        ind_to_idx = {name: i for i, name in enumerate(all_industries)}
        n_ind = len(all_industries)
        n_style = len(style_daily)
        K_str = n_style + n_ind
        style_names = sorted(style_daily.keys())

        def loader(date: pd.Timestamp) -> np.ndarray:
            N = len(stocks)
            X = np.zeros((N, K_str), dtype=np.float64)
            for j, sname in enumerate(style_names):
                df = style_daily[sname]
                if date in df.index:
                    X[:, j] = df.loc[date].reindex(stocks).fillna(0).values
            if date in industry_panel.index:
                ind_row = industry_panel.loc[date].reindex(stocks)
                ind_codes = ind_row.map(ind_to_idx)
                valid_mask = ind_codes.notna()
                if valid_mask.any():
                    rows = np.where(valid_mask.values)[0]
                    cols = n_style + ind_codes[valid_mask].values.astype(int)
                    X[rows, cols] = 1.0
            return X

        return loader, K_str, style_names, all_industries

    # ──────────────────────────────────────────────────────────────────
    # P1+P2 内部 (沿用之前的实现)
    # ──────────────────────────────────────────────────────────────────

    def _load_raw_data(self, data_start: int, end_year: int) -> dict[str, Any]:
        stock_returns = dl.load_stock_returns(data_start, end_year)
        market_returns = dl.load_market_returns(data_start, end_year)
        total_mv = dl.load_total_mv(data_start, end_year)
        circ_mv = dl.load_circ_mv(data_start, end_year)
        turnover = dl.load_turnover(data_start, end_year)

        all_stocks = sorted(
            set(stock_returns.columns) & set(total_mv.columns) & set(circ_mv.columns)
        )
        stock_returns = stock_returns[all_stocks]
        total_mv = total_mv.reindex(columns=all_stocks)
        circ_mv = circ_mv.reindex(columns=all_stocks)
        turnover = turnover.reindex(columns=all_stocks)
        close = dl.load_stock_close(data_start, end_year).reindex(
            index=stock_returns.index, columns=all_stocks
        )

        logger.info(
            f"  股票: {len(all_stocks)}, 交易日: {len(stock_returns)}, "
            f"日期: {stock_returns.index[0].date()} ~ {stock_returns.index[-1].date()}"
        )

        industry_df = dl.load_industry_map()

        def industry_map_fn(date):
            return dl.get_industry_at_date(industry_df, date, all_stocks)

        universe_mask = dl.build_stock_universe(
            stock_returns.index, all_stocks, stock_returns=stock_returns
        )
        # 行业覆盖率统计 (S4 修复: 从 standard=3 旧中信 29 换到 standard=37 新中信 33, 含综合金融)
        from data.pipeline.sources.internal.cn_eq_barra_cne6_jianghai._algos.algo_config import INDUSTRY_STANDARD
        ind_names = sorted(industry_df["firstindustryname"].dropna().unique())
        logger.info(
            f"  行业体系: standard={INDUSTRY_STANDARD} (中信一级新版), "
            f"{len(ind_names)} 个行业. 含综合金融: {'是' if '综合金融' in ind_names else '否'}"
        )

        return {
            "stock_returns": stock_returns, "market_returns": market_returns,
            "total_mv": total_mv, "circ_mv": circ_mv, "turnover": turnover,
            "close": close, "all_stocks": all_stocks,
            "industry_df": industry_df, "industry_map_fn": industry_map_fn,
            "universe_mask": universe_mask,
        }

    def _compute_market_descriptors(
        self,
        ctx: dict[str, Any],
        needed_descs: set[str] | None = None,
    ) -> dict[str, pd.DataFrame]:
        """Par-1: L1 因子级并行. 使用 joblib threading backend, 依赖 numpy
        释放 GIL 的特性. 独立因子并行计算, 有依赖的因子顺序执行.

        独立 (阶段 A): LNCAP, HBETA+HSIGMA, DASTD, CMRA, STOM, ATVR, RSTR,
            STREV, LTRSTR, LTHALPHA, INDMOM, SEASON
        依赖 (阶段 B): HALPHA (需 HBETA), STOQ/STOA (需 STOM), MIDCAP (需 LNCAP)

        :param needed_descs: 若指定, 仅计算这些描述符 (自动加入依赖).
            None = 全量计算 (默认, 向后兼容).
        """
        from joblib import Parallel, delayed

        stock_returns = ctx["stock_returns"]
        market_returns = ctx["market_returns"]
        circ_mv = ctx["circ_mv"]
        turnover = ctx["turnover"]
        industry_map_fn = ctx["industry_map_fn"]

        # ── 补齐依赖: HALPHA→HBETA, MIDCAP→LNCAP, STOQ/STOA→STOM ──
        descs = None if needed_descs is None else set(needed_descs)
        if descs is not None:
            if "HALPHA" in descs:
                descs.add("HBETA")
            if "MIDCAP" in descs:
                descs.add("LNCAP")
            if {"STOQ", "STOA"} & descs:
                descs.add("STOM")

        def _need(name: str) -> bool:
            return descs is None or name in descs

        # ── 阶段 A: 独立因子并行计算 ──────────────────────
        def _calc_hbeta_hsigma_pack():
            hbeta, hsigma = desc.calc_hbeta_hsigma(stock_returns, market_returns)
            return [("HBETA", hbeta), ("HSIGMA", hsigma)]

        all_stage_a_tasks = {
            "LNCAP": (desc.calc_lncap, (circ_mv,)),
            "DASTD": (desc.calc_dastd, (stock_returns,)),
            "CMRA": (desc.calc_cmra, (stock_returns,)),
            "STOM": (desc.calc_stom, (turnover,)),
            "ATVR": (desc.calc_atvr, (turnover,)),
            "RSTR": (desc.calc_rstr, (stock_returns,)),
            "STREV": (desc.calc_strev, (stock_returns,)),
            "LTRSTR": (desc.calc_ltrstr, (stock_returns,)),
            "LTHALPHA": (desc.calc_lthalpha, (stock_returns, market_returns)),
            "INDMOM": (desc.calc_indmom, (stock_returns, circ_mv, industry_map_fn)),
            "SEASON": (desc.calc_season, (stock_returns,)),
        }
        stage_a_tasks = {k: v for k, v in all_stage_a_tasks.items() if _need(k)}
        need_hbeta_or_hsigma = _need("HBETA") or _need("HSIGMA")

        rd: dict[str, pd.DataFrame] = {}
        if not stage_a_tasks and not need_hbeta_or_hsigma:
            logger.info("  [Par-1] 单因子模式: 无市场类 descriptor 需计算, 跳过")
            return rd

        logger.info(
            f"  [Par-1 阶段 A] 并行计算 {len(stage_a_tasks) + (1 if need_hbeta_or_hsigma else 0)} 个独立因子..."
        )
        tasks = [delayed(fn)(*args) for fn, args in stage_a_tasks.values()]
        if need_hbeta_or_hsigma:
            tasks.append(delayed(_calc_hbeta_hsigma_pack)())
        results = Parallel(n_jobs=-1, prefer="threads")(tasks)

        stage_a_results = results[: len(stage_a_tasks)]
        for name, r in zip(stage_a_tasks.keys(), stage_a_results):
            rd[name] = r
        if need_hbeta_or_hsigma:
            for name, df in results[-1]:
                if _need(name):
                    rd[name] = df

        # ── 阶段 B: 依赖阶段并行 ──────────────────────────
        stage_b_tasks: list[tuple[str, Any]] = []
        if _need("HALPHA"):
            stage_b_tasks.append((
                "HALPHA",
                delayed(desc.calc_halpha_from_beta)(stock_returns, market_returns, rd["HBETA"]),
            ))
        if _need("MIDCAP"):
            stage_b_tasks.append((
                "MIDCAP", delayed(desc.calc_midcap)(rd["LNCAP"], circ_mv),
            ))
        if _need("STOQ"):
            stage_b_tasks.append(("STOQ", delayed(desc.calc_stoq)(rd["STOM"])))
        if _need("STOA"):
            stage_b_tasks.append(("STOA", delayed(desc.calc_stoa)(rd["STOM"])))

        if stage_b_tasks:
            logger.info(f"  [Par-1 阶段 B] 并行 {[n for n,_ in stage_b_tasks]} (依赖阶段 A)...")
            dep_results = Parallel(n_jobs=-1, prefer="threads")(
                [t for _, t in stage_b_tasks]
            )
            for (name, _), r in zip(stage_b_tasks, dep_results):
                rd[name] = r
        return rd

    def _compute_fundamental_descriptors(
        self,
        rd: dict[str, pd.DataFrame],
        ctx: dict[str, Any],
        data_start: int,
        end_year: int,
        needed_descs: set[str] | None = None,
    ) -> None:
        """基本面描述变量计算.

        :param needed_descs: 若指定, 仅计算这些描述符 (按 block 过滤).
            None = 全量计算 (默认, 向后兼容).
        """
        def _need(*names: str) -> bool:
            return needed_descs is None or bool(set(names) & needed_descs)

        stock_returns = ctx["stock_returns"]
        all_stocks = ctx["all_stocks"]
        total_mv = ctx["total_mv"]
        close = ctx["close"]

        def _reindex(panel):
            return panel.reindex(index=stock_returns.index, columns=all_stocks)

        # ── 按 block 聚合需要的字段集 (lazy load 基础面板) ──
        # 各 block 负责声明自己是否要跑 + 依赖哪些 fin_panel 字段.
        need_value = _need("BTOP", "EPFWD", "CETOP", "EBITDA_EV")
        need_divyield = _need("DTOP")
        need_earnqual = _need("ABS", "ACF")
        need_leverage = _need("MLEV", "BLEV", "DTOA")
        need_profit = _need("ATO", "GP", "GPM", "ROA")
        need_earnvar = _need("VSAL", "VERN", "VFLO")
        need_growth = _need("EGRLF", "SGRLF")
        need_sent_fcast = _need("ETOPF", "ETOPF_C", "EPSF_C")
        need_sent_consensus = _need("ETOPF_STD", "DTOPF", "RR")
        need_invest = _need("TAGR", "ISSGR", "CAPEXGR")

        need_fin_panels = any([
            need_value, need_divyield, need_earnqual, need_leverage,
            need_profit, need_earnvar, need_invest,
        ])
        need_consensus = need_sent_consensus
        need_forecast = need_growth or need_sent_fcast
        # fallback path for growth (朝阳永续缺失时) 也需要 fin_panels 的 MRQ 字段
        if need_growth:
            need_fin_panels = True

        fin_panels: dict[str, pd.DataFrame] = {}
        if need_fin_panels:
            fin_panels = fl.load_fundamental_panels(
                stock_returns.index, start_year=data_start, end_year=end_year
            )

        consensus_panels: dict[str, pd.DataFrame] = {}
        if need_consensus:
            try:
                consensus_panels = dl.build_consensus_panels(
                    data_start, end_year, stock_returns.index, all_stocks
                )
            except Exception as e:
                logger.warning(f"Wind 一致预期加载失败: {e}, 跳过预期因子")
                consensus_panels = {}

        # ── 按 block 提取基础面板 (仅按需) ──
        ta_mrq = _reindex(fin_panels["bs_mrq_tot_assets"]) if (
            need_earnqual or need_profit) else None
        be_mrq = _reindex(fin_panels["bs_mrq_tot_shrhldr_eqy_incl_min_int"]) if (
            need_value) else None
        tl_mrq = _reindex(fin_panels["bs_mrq_tot_liab"]) if need_earnqual else None
        ld_mrq = _reindex(fin_panels["bs_mrq_tot_non_cur_liab"]) if need_earnqual else None
        cash_mrq = _reindex(fin_panels["bs_mrq_monetary_cap"]) if need_earnqual else None
        ta_lfy = _reindex(fin_panels["bs_annual_tot_assets"]) if (
            need_leverage or need_profit) else None
        be_lfy = _reindex(fin_panels["bs_annual_tot_shrhldr_eqy_incl_min_int"]) if (
            need_leverage) else None
        tl_lfy = _reindex(fin_panels["bs_annual_tot_liab"]) if need_leverage else None
        ld_lfy = _reindex(fin_panels["bs_annual_tot_non_cur_liab"]) if (
            need_value or need_leverage) else None
        cash_lfy = _reindex(fin_panels["bs_annual_monetary_cap"]) if need_value else None
        ni_ttm = _reindex(fin_panels["is_ttm_net_profit_incl_min_int_inc"]) if (
            need_value or need_profit) else None
        rev_ttm = _reindex(fin_panels["is_ttm_oper_rev"]) if need_profit else None
        rev_annual = _reindex(fin_panels["is_annual_oper_rev"]) if need_profit else None
        cogs_annual = _reindex(fin_panels["is_annual_less_oper_cost"]) if (
            need_profit) else None
        op_annual = _reindex(fin_panels["is_annual_oper_profit"]) if need_value else None
        finexp_annual = _reindex(fin_panels["is_annual_less_fin_exp"]) if (
            need_value) else None
        ocf_ttm = _reindex(fin_panels["cf_ttm_net_cash_flows_oper_act"]) if (
            need_value) else None
        cfi_ttm = _reindex(fin_panels["cf_ttm_net_cash_flows_inv_act"]) if (
            need_earnqual) else None
        da_annual = (
            (_reindex(fin_panels["cf_annual_depr_fa_coga_dpba"]).fillna(0)
             + _reindex(fin_panels["cf_annual_amort_intang_assets"]).fillna(0))
            if need_earnqual else None
        )
        ni_annual = _reindex(fin_panels["is_annual_net_profit_incl_min_int_inc"]) if (
            need_earnqual) else None
        ocf_annual = _reindex(fin_panels["cf_annual_net_cash_flows_oper_act"]) if (
            need_earnqual) else None

        # 📖江海 p24 附录: 31 三级因子, 无 Sentiment 系列.
        # 相对国君, 使用江海命名: EPFWD=ETOP, EBITDA_EV=EM, EGRLF=EGRO, SGRLF=SGRO,
        # TAGR=AGRO, ISSGR=IGRO, CAPEXGR=CXGRO.

        # Value — BTOP / Earnings Yield (3 个)
        if need_value:
            rd["BTOP"] = desc.calc_btop(be_mrq, total_mv)
            rd["EPFWD"] = desc.calc_etop(ni_ttm, total_mv)      # 📖 p24 EPFWD = TTM NI / ME
            rd["CETOP"] = desc.calc_cetop(ocf_ttm, total_mv)
            ebit_annual = op_annual + finexp_annual.fillna(0)
            rd["EBITDA_EV"] = desc.calc_em(ebit_annual, total_mv, ld_lfy, cash_lfy)

        # Dividend Yield (1 个, 无分析师预期)
        if need_divyield:
            dps_panel = _reindex(
                fl.load_dividend_panels(stock_returns.index,
                                        start_year=data_start, end_year=end_year)
            )
            price_month_end = close.resample("ME").last().reindex(close.index, method="ffill")
            rd["DTOP"] = desc.calc_dtop(dps_panel, price_month_end)

        # Earnings Quality
        if need_earnqual:
            noa_t = (ta_mrq - cash_mrq.fillna(0)) - (tl_mrq - ld_mrq.fillna(0))
            noa_t1 = noa_t.shift(252)
            rd["ABS"] = desc.calc_abs(noa_t, noa_t1, da_annual, ta_mrq)
            rd["ACF"] = desc.calc_acf(ni_annual, ocf_annual, cfi_ttm, da_annual, ta_mrq)

        # Leverage — 📖 p24 要求 LFY (上一财年)
        if need_leverage:
            rd["MLEV"] = desc.calc_mlev(total_mv, ld_lfy)
            rd["BLEV"] = desc.calc_blev(be_lfy, ld_lfy)
            rd["DTOA"] = desc.calc_dtoa(tl_lfy, ta_lfy)

        # Profitability — 📖 p24 ATO/ROA 用 MRQ-TA, GP/GPM 用 LFY
        if need_profit:
            rd["ATO"] = desc.calc_ato(rev_ttm, ta_mrq)
            rd["GP"] = desc.calc_gp(rev_annual, cogs_annual, ta_lfy)
            rd["GPM"] = desc.calc_gpm(rev_annual, cogs_annual)
            rd["ROA"] = desc.calc_roa(ni_ttm, ta_mrq)

        # Earnings Variability + Growth 共用 rev_yearly (fallback 路径)
        rev_yearly = None
        if need_earnvar:
            rev_yearly = [_reindex(p) for p in fl.build_yearly_panels(
                "is", "MRQ", "oper_rev", stock_returns.index,
                n_years=5, start_year=data_start, end_year=end_year)]
            ni_yearly = [_reindex(p) for p in fl.build_yearly_panels(
                "is", "MRQ", "net_profit_incl_min_int_inc", stock_returns.index,
                n_years=5, start_year=data_start, end_year=end_year)]
            # 📖 M-3 修复: VFLO 用 "现金及现金等价物净增加额" (= CFO+CFI+CFF)
            # 对齐 SPEC §B.6 "过去 5 财年年现金及现金等价物净增加额标准差/均值"
            # 字段: cf/MRQ.net_incr_cash_cash_equ (直接给出净增加额, 非 CFO)
            cash_incr_yearly = [_reindex(p) for p in fl.build_yearly_panels(
                "cf", "MRQ", "net_incr_cash_cash_equ", stock_returns.index,
                n_years=5, start_year=data_start, end_year=end_year)]
            rd["VSAL"] = desc.calc_variability(rev_yearly)
            rd["VERN"] = desc.calc_variability(ni_yearly)
            rd["VFLO"] = desc.calc_variability(cash_incr_yearly)

        # Growth + Sentiment (朝阳永续)
        forecast_panels: dict[str, pd.DataFrame] = {}
        if need_forecast:
            forecast_panels = dl.load_forecast_panels(
                stock_returns.index,
                start_year=max(2006, data_start), end_year=end_year,
            )

        # Growth (2 个, 朝阳永续 TTM 滚动一致预期 — v3 升级)
        # 📖江海 §B.13: EGRLF/SGRLF = 分析师预测的盈利/营收增长率.
        # v3 改用朝阳永续 `con_np_yoy_roll` / `con_or_yoy_roll` (TTM 日频滚动),
        # 2024 覆盖 6470 股票 (vs Wind FY1 3214), 覆盖更广且 TTM 滚动更稳定.
        if need_growth:
            if "con_np_yoy_roll" in forecast_panels:
                # 朝阳永续原始是 % 单位, 除以 100 转成小数
                rd["EGRLF"] = _reindex(forecast_panels["con_np_yoy_roll"]) / 100.0
            else:
                # fallback: 历史 OLS EPS
                eps_yearly = [_reindex(p) for p in fl.build_yearly_panels(
                    "is", "MRQ", "s_fa_eps_basic", stock_returns.index,
                    n_years=5, start_year=data_start, end_year=end_year)]
                rd["EGRLF"] = desc.calc_growth_slope(eps_yearly)

            if "con_or_yoy_roll" in forecast_panels:
                rd["SGRLF"] = _reindex(forecast_panels["con_or_yoy_roll"]) / 100.0
            else:
                # SGRLF fallback 依赖 rev_yearly. 若 EarnVar block 未跑, 在此补加载.
                if rev_yearly is None:
                    rev_yearly = [_reindex(p) for p in fl.build_yearly_panels(
                        "is", "MRQ", "oper_rev", stock_returns.index,
                        n_years=5, start_year=data_start, end_year=end_year)]
                total_shares_yearly = [_reindex(p) for p in dl.build_annual_total_shares_panels(
                    stock_returns.index, n_years=5)]
                revps_yearly = [
                    (rev / shares.replace(0, np.nan))
                    for rev, shares in zip(rev_yearly, total_shares_yearly)
                ]
                rd["SGRLF"] = desc.calc_growth_slope(revps_yearly)

        # 🆕 v3 新增: Sentiment 三级因子 (混合源: 朝阳永续 + Wind)
        # SPEC §B.15 原文说"数据不可得"是错误判断, 实际两家数据完全覆盖.
        # 方案: ETOPF/ETOPF_C/EPSF_C 用朝阳永续 (TTM 广覆盖),
        #       ETOPF_STD/DTOPF/RR 用 Wind (独占字段)
        if need_sent_fcast:
            try:
                if "con_eps_roll" in forecast_panels:
                    eps_fcast = _reindex(forecast_panels["con_eps_roll"])
                    # ETOPF = 预期 EPS (TTM) / 当前股价
                    rd["ETOPF"] = eps_fcast / close.replace(0, np.nan)
                    # ETOPF_C: EP 月度变化的 4 月平均
                    rd["ETOPF_C"] = desc.calc_etopf_c(eps_fcast, close)
                    # EPSF_C: 预期 EPS 月度变化的 4 月平均
                    rd["EPSF_C"] = desc.calc_epsf_c(eps_fcast)
            except Exception as e:
                logger.warning(f"朝阳永续 Sentiment 计算失败: {e}, 跳过 ETOPF/ETOPF_C/EPSF_C")

        if need_sent_consensus:
            try:
                if consensus_panels:
                    if "eps_std_fy1" in consensus_panels:
                        rd["ETOPF_STD"] = desc.calc_etopf_std(
                            consensus_panels["eps_std_fy1"], close)
                    if "dps_fy1" in consensus_panels:
                        rd["DTOPF"] = desc.calc_dtopf(consensus_panels["dps_fy1"], close)
                    if "upgrade_fy1" in consensus_panels:
                        rd["RR"] = desc.calc_rr(
                            consensus_panels["upgrade_fy1"],
                            consensus_panels["downgrade_fy1"],
                            consensus_panels["maintain_fy1"],
                        )
            except Exception as e:
                logger.warning(f"Wind consensus Sentiment 计算失败: {e}")

        # Investment Quality (3 个, 江海命名)
        if need_invest:
            ta_yearly = [_reindex(p) for p in fl.build_yearly_panels(
                "bs", "MRQ", "tot_assets", stock_returns.index,
                n_years=5, start_year=data_start, end_year=end_year)]
            capex_yearly = [_reindex(p) for p in fl.build_yearly_panels(
                "cf", "MRQ", "cash_pay_acq_const_fiolta", stock_returns.index,
                n_years=5, start_year=data_start, end_year=end_year)]
            freefloat_yearly = [_reindex(p) for p in dl.build_annual_freefloat_panels(
                stock_returns.index, n_years=5)]
            rd["TAGR"] = desc.calc_investment_quality_slope(ta_yearly)
            rd["ISSGR"] = desc.calc_investment_quality_slope(freefloat_yearly)
            rd["CAPEXGR"] = desc.calc_investment_quality_slope(capex_yearly)

    def _records_factor_exposure(
        self,
        records: list[dict[str, Any]],
        style_factors: dict[str, pd.DataFrame],
        years: list[int],
        factor_filter: set[str] | None = None,
    ) -> None:
        for factor_name, df in style_factors.items():
            if factor_filter is not None and factor_name not in factor_filter:
                continue
            for year in years:
                yearly = df.loc[f"{year}-01-01":f"{year}-12-31"]
                if yearly.empty:
                    continue
                records.append({
                    "relative_path": f"factor_exposure/{factor_name}/{year}.parquet",
                    "data": yearly,
                    "format": "parquet",
                    "dataset": "factor_exposure",
                    "factor_name": factor_name,
                    "year": year,
                })

    def _records_category_exposure(
        self,
        records: list[dict[str, Any]],
        category_factors: dict[str, pd.DataFrame],
        years: list[int],
        factor_filter: set[str] | None = None,
    ) -> None:
        """📖 M-5 修复: SPEC §5.2 要求一级因子 (T, N, 8) 落盘.

        输出路径: factor_exposure_l1/{Size_L1,Volatility_L1,...}/{year}.parquet
        (与二级因子 factor_exposure/ 目录并列)

        :param factor_filter: 若指定, 仅写这些 L1 大类名 (单因子粒度模式).
        """
        for factor_name, df in category_factors.items():
            if factor_filter is not None and factor_name not in factor_filter:
                continue
            for year in years:
                yearly = df.loc[f"{year}-01-01":f"{year}-12-31"]
                if yearly.empty:
                    continue
                records.append({
                    "relative_path": f"factor_exposure_l1/{factor_name}/{year}.parquet",
                    "data": yearly,
                    "format": "parquet",
                    "dataset": "factor_exposure_l1",
                    "factor_name": factor_name,
                    "year": year,
                })

    def _records_yearly_df(
        self,
        records: list[dict[str, Any]],
        dataset: str,
        df: pd.DataFrame,
        years: list[int],
        relative_subdir: str | None = None,
    ) -> None:
        if df is None or df.empty:
            logger.warning(f"  {dataset}: 数据为空, 跳过")
            return
        subdir = relative_subdir or DATASETS[dataset]["subdir"]
        for year in years:
            yearly = df.loc[f"{year}-01-01":f"{year}-12-31"]
            if yearly.empty:
                continue
            records.append({
                "relative_path": f"{subdir}/{year}.parquet",
                "data": yearly,
                "format": "parquet",
                "dataset": dataset,
                "year": year,
            })
