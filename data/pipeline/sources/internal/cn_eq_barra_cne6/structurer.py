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
from data.pipeline.sources.internal.cn_eq_barra_cne6.recognizer import (
    ComputePlan, DATASETS,
)
from data.pipeline.sources.internal.cn_eq_barra_cne6._algos import (
    data_loader as dl,
    fundamental_loader as fl,
    descriptors as desc,
    preprocessing as pp,
    regression as reg,
    factor_covariance as fc,
    specific_risk as sr,
)
from data.pipeline.sources.internal.cn_eq_barra_cne6._algos.algo_config import (
    H_F, VRA_WINDOW, MC_SIMULATIONS, STRUCTURAL_FACTORS,
)

warnings.filterwarnings("ignore", category=FutureWarning)
warnings.filterwarnings("ignore", category=UserWarning, module="qlib")

logger = logging.getLogger(__name__)

CACHE_BARRA = CACHE_ROOT / "internal" / "cn_eq_barra_cne6"

P1_P2_DATASETS = {"factor_exposure", "factor_returns", "residuals", "regression_stats"}
P3_P4_DATASETS = {"factor_covariance", "specific_risk"}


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

        logger.info(
            f"P1+P2 数据加载: {data_start}-{target_max}, "
            f"因子输出: {target_min}-{target_max}, "
            f"待算: {sorted(set(plan.datasets_to_run) & P1_P2_DATASETS)}"
        )

        logger.info("[1/6] 加载行情 / 估值 / 行业 / 财务 / 一致预期 数据...")
        ctx = self._load_raw_data(data_start, target_max)

        logger.info("[2/6] 计算市场类描述变量...")
        raw_descriptors = self._compute_market_descriptors(ctx)

        logger.info("[3/6] 计算基本面描述变量 (gild_wind)...")
        self._compute_fundamental_descriptors(raw_descriptors, ctx, data_start, target_max)

        logger.info("[4/6] 预处理 (去极值→标准化→缺失填充→合成→正交化)...")
        target_dates = ctx["stock_returns"].loc[
            f"{target_min}-01-01":f"{target_max}-12-31"
        ].index
        style_factors, _ = pp.run_preprocessing_pipeline(
            raw_descriptors, ctx["circ_mv"], ctx["industry_map_fn"],
            target_dates=target_dates,
        )
        logger.info(f"  风格因子数: {len(style_factors)}")
        for name, df in style_factors.items():
            valid_pct = df.notna().mean().mean() * 100
            logger.info(f"    {name}: 覆盖率 {valid_pct:.1f}%")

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
        for ds, years in plan.datasets_to_run.items():
            if ds not in P1_P2_DATASETS:
                continue
            if ds == "factor_exposure":
                self._records_factor_exposure(records, style_factors, years)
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
        from data.pipeline.sources.internal.cn_eq_barra_cne6._algos.algo_config import INDUSTRY_STANDARD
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

    def _compute_market_descriptors(self, ctx: dict[str, Any]) -> dict[str, pd.DataFrame]:
        stock_returns = ctx["stock_returns"]
        market_returns = ctx["market_returns"]
        total_mv = ctx["total_mv"]
        circ_mv = ctx["circ_mv"]
        turnover = ctx["turnover"]
        industry_map_fn = ctx["industry_map_fn"]

        rd: dict[str, pd.DataFrame] = {}
        rd["LNCAP"] = desc.calc_lncap(total_mv)
        hbeta, hsigma = desc.calc_hbeta_hsigma(stock_returns, market_returns)
        rd["HBETA"] = hbeta
        rd["HSIGMA"] = hsigma
        rd["HALPHA"] = desc.calc_halpha_from_beta(stock_returns, market_returns, hbeta)
        rd["DASTD"] = desc.calc_dastd(stock_returns)
        rd["CMRA"] = desc.calc_cmra(stock_returns)
        stom = desc.calc_stom(turnover)
        rd["STOM"] = stom
        rd["STOQ"] = desc.calc_stoq(stom)
        rd["STOA"] = desc.calc_stoa(stom)
        rd["ATVR"] = desc.calc_atvr(turnover)
        rd["RSTR"] = desc.calc_rstr(stock_returns)
        rd["STREV"] = desc.calc_strev(stock_returns)
        rd["MIDCAP"] = desc.calc_midcap(rd["LNCAP"], circ_mv)
        rd["LTRSTR"] = desc.calc_ltrstr(stock_returns)
        rd["LTHALPHA"] = desc.calc_lthalpha(stock_returns, market_returns)
        rd["INDMOM"] = desc.calc_indmom(stock_returns, circ_mv, industry_map_fn)
        rd["SEASON"] = desc.calc_season(stock_returns)
        return rd

    def _compute_fundamental_descriptors(
        self,
        rd: dict[str, pd.DataFrame],
        ctx: dict[str, Any],
        data_start: int,
        end_year: int,
    ) -> None:
        stock_returns = ctx["stock_returns"]
        all_stocks = ctx["all_stocks"]
        total_mv = ctx["total_mv"]
        close = ctx["close"]

        fin_panels = fl.load_fundamental_panels(
            stock_returns.index, start_year=data_start, end_year=end_year
        )

        try:
            consensus_panels = dl.build_consensus_panels(
                data_start, end_year, stock_returns.index, all_stocks
            )
        except Exception as e:
            logger.warning(f"Wind 一致预期加载失败: {e}, 跳过预期因子")
            consensus_panels = {}

        def _reindex(panel):
            return panel.reindex(index=stock_returns.index, columns=all_stocks)

        ta_mrq = _reindex(fin_panels["bs_mrq_tot_assets"])
        be_mrq = _reindex(fin_panels["bs_mrq_tot_shrhldr_eqy_incl_min_int"])
        tl_mrq = _reindex(fin_panels["bs_mrq_tot_liab"])
        ld_mrq = _reindex(fin_panels["bs_mrq_tot_non_cur_liab"])
        cash_mrq = _reindex(fin_panels["bs_mrq_monetary_cap"])
        # 📖原文附录p40 要求 LFY (上一财年) 的 BS 数据用于 MLEV/BLEV/DTOA/GP/EM
        ta_lfy = _reindex(fin_panels["bs_annual_tot_assets"])
        be_lfy = _reindex(fin_panels["bs_annual_tot_shrhldr_eqy_incl_min_int"])
        tl_lfy = _reindex(fin_panels["bs_annual_tot_liab"])
        ld_lfy = _reindex(fin_panels["bs_annual_tot_non_cur_liab"])
        cash_lfy = _reindex(fin_panels["bs_annual_monetary_cap"])
        ni_ttm = _reindex(fin_panels["is_ttm_net_profit_incl_min_int_inc"])
        rev_ttm = _reindex(fin_panels["is_ttm_oper_rev"])
        rev_annual = _reindex(fin_panels["is_annual_oper_rev"])
        cogs_annual = _reindex(fin_panels["is_annual_less_oper_cost"])
        op_annual = _reindex(fin_panels["is_annual_oper_profit"])
        finexp_annual = _reindex(fin_panels["is_annual_less_fin_exp"])
        ocf_ttm = _reindex(fin_panels["cf_ttm_net_cash_flows_oper_act"])
        cfi_ttm = _reindex(fin_panels["cf_ttm_net_cash_flows_inv_act"])
        da_annual = (
            _reindex(fin_panels["cf_annual_depr_fa_coga_dpba"]).fillna(0)
            + _reindex(fin_panels["cf_annual_amort_intang_assets"]).fillna(0)
        )
        ni_annual = _reindex(fin_panels["is_annual_net_profit_incl_min_int_inc"])
        ocf_annual = _reindex(fin_panels["cf_annual_net_cash_flows_oper_act"])

        rd["BTOP"] = desc.calc_btop(be_mrq, total_mv)     # BTOP 原文 "最近报告期", MRQ 正确
        rd["ETOP"] = desc.calc_etop(ni_ttm, total_mv)
        rd["CETOP"] = desc.calc_cetop(ocf_ttm, total_mv)
        ebit_annual = op_annual + finexp_annual.fillna(0)
        rd["EM"] = desc.calc_em(ebit_annual, total_mv, ld_lfy, cash_lfy)   # 📖 M6/S6: LFY
        if consensus_panels and "eps_fy1" in consensus_panels:
            rd["ETOPF"] = desc.calc_etopf(consensus_panels["eps_fy1"], close)

        dps_panel = _reindex(
            fl.load_dividend_panels(stock_returns.index,
                                    start_year=data_start, end_year=end_year)
        )
        price_month_end = close.resample("ME").last().reindex(close.index, method="ffill")
        rd["DTOP"] = desc.calc_dtop(dps_panel, price_month_end)
        if consensus_panels and "dps_fy1" in consensus_panels:
            rd["DTOPF"] = desc.calc_dtopf(consensus_panels["dps_fy1"], close)

        noa_t = (ta_mrq - cash_mrq.fillna(0)) - (tl_mrq - ld_mrq.fillna(0))
        noa_t1 = noa_t.shift(252)
        rd["ABS"] = desc.calc_abs(noa_t, noa_t1, da_annual, ta_mrq)
        rd["ACF"] = desc.calc_acf(ni_annual, ocf_annual, cfi_ttm, da_annual, ta_mrq)

        # 📖原文附录p40: Leverage (MLEV/BLEV/DTOA) 所有分母分子均 LFY (上一财年)
        rd["MLEV"] = desc.calc_mlev(total_mv, ld_lfy)
        rd["BLEV"] = desc.calc_blev(be_lfy, ld_lfy)
        rd["DTOA"] = desc.calc_dtoa(tl_lfy, ta_lfy)

        # 📖原文附录p40: ATO/ROA 的 TA 用"最近报告期" (MRQ); GP 的 TA 用 LFY
        rd["ATO"] = desc.calc_ato(rev_ttm, ta_mrq)
        rd["GP"] = desc.calc_gp(rev_annual, cogs_annual, ta_lfy)
        rd["GPM"] = desc.calc_gpm(rev_annual, cogs_annual)
        rd["ROA"] = desc.calc_roa(ni_ttm, ta_mrq)

        rev_yearly = [_reindex(p) for p in fl.build_yearly_panels(
            "is", "MRQ", "oper_rev", stock_returns.index,
            n_years=5, start_year=data_start, end_year=end_year)]
        ni_yearly = [_reindex(p) for p in fl.build_yearly_panels(
            "is", "MRQ", "net_profit_incl_min_int_inc", stock_returns.index,
            n_years=5, start_year=data_start, end_year=end_year)]
        ocf_yearly = [_reindex(p) for p in fl.build_yearly_panels(
            "cf", "MRQ", "net_cash_flows_oper_act", stock_returns.index,
            n_years=5, start_year=data_start, end_year=end_year)]
        rd["VSAL"] = desc.calc_variability(rev_yearly)
        rd["VERN"] = desc.calc_variability(ni_yearly)
        rd["VFLO"] = desc.calc_variability(ocf_yearly)
        if consensus_panels and "eps_std_fy1" in consensus_panels:
            rd["ETOPF_STD"] = desc.calc_etopf_std(
                consensus_panels["eps_std_fy1"], close)

        eps_yearly = [_reindex(p) for p in fl.build_yearly_panels(
            "is", "MRQ", "s_fa_eps_basic", stock_returns.index,
            n_years=5, start_year=data_start, end_year=end_year)]
        rd["EGRO"] = desc.calc_growth_slope(eps_yearly)
        rd["SGRO"] = desc.calc_growth_slope(rev_yearly)
        if consensus_panels and "eps_fy1" in consensus_panels and "eps_fy2" in consensus_panels:
            rd["EGRLF"] = desc.calc_egrlf(
                consensus_panels["eps_fy1"], consensus_panels["eps_fy2"])

        if consensus_panels and "upgrade_fy1" in consensus_panels:
            rd["RR"] = desc.calc_rr(
                consensus_panels["upgrade_fy1"],
                consensus_panels["downgrade_fy1"],
                consensus_panels["maintain_fy1"],
            )
            rd["ETOPF_C"] = desc.calc_etopf_c(consensus_panels["eps_fy1"], close)
            rd["EPSF_C"] = desc.calc_epsf_c(consensus_panels["eps_fy1"])

        # 📖原文附录p40: AGRO=总资产增长率, IGRO=股票发行量(流通股本)增长率, CXGRO=资本支出增长率.
        # S5 修复: IGRO 不再与 CXGRO 共用 CAPEX, 改用 cn_eq_stock_freefloat 的 adjfreefloats.
        ta_yearly = [_reindex(p) for p in fl.build_yearly_panels(
            "bs", "MRQ", "tot_assets", stock_returns.index,
            n_years=5, start_year=data_start, end_year=end_year)]
        capex_yearly = [_reindex(p) for p in fl.build_yearly_panels(
            "cf", "MRQ", "cash_pay_acq_const_fiolta", stock_returns.index,
            n_years=5, start_year=data_start, end_year=end_year)]
        freefloat_yearly = [_reindex(p) for p in dl.build_annual_freefloat_panels(
            stock_returns.index, n_years=5)]
        rd["AGRO"] = desc.calc_investment_quality_slope(ta_yearly)
        rd["IGRO"] = desc.calc_investment_quality_slope(freefloat_yearly)
        rd["CXGRO"] = desc.calc_investment_quality_slope(capex_yearly)

    def _records_factor_exposure(
        self,
        records: list[dict[str, Any]],
        style_factors: dict[str, pd.DataFrame],
        years: list[int],
    ) -> None:
        for factor_name, df in style_factors.items():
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
