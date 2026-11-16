"""remote_factor 池 gf (广发证券) score matrix — 存量收束迁移 (class-base)。

迁移源 (逻辑真搬, 不 import 原脚本): ``data/pipeline/sources/remote_factor/fetcher.py``
``build_matrix()`` — raw score 宽表 (index=date str, columns=stock) 直转
``MultiIndex(ann_date, biz_date)`` 双 index (ann==biz), 值/列零改动。

★ 5 文件同构 (remote_gf / remote_zxjt / remote_hy / remote_df / remote_fz):
``_RemoteScoreBase`` 每文件自带同一份 (MatrixClassRegistry 逐文件独立动态 load,
跨文件 import 兄弟模块不可靠) — 改动基类须同步其余 4 份。

★ build() 直读 raw parquet 而非 ``ctx.load_raw``: remote raw 为宽表 (index=date),
load_raw 的长表装载链路末尾 ``reset_index(drop=True)`` 会丢失日期索引; 直读口径
与旧 fetcher.build_matrix 逐字节 parity。

raw 水位由 ``remote_factor.refresh_standard_seeds`` 维护 (增量拉取远端库 → raw);
本类只做本地 raw → matrix 直转, 不做远程 fetch。
"""

from __future__ import annotations

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency


class _RemoteScoreBase(BaseMatrix):
    """远端因子池 score 直转基类 (下划线开头 → 不被 registry 发现; 5 文件同构, 改一处须同步)。"""

    source = "remote_factor"
    author = "panyue"
    transform_desc = (
        "raw score 宽表 (index=date str, columns=stock) 直转双 index: "
        "index astype(str) → MultiIndex(ann_date=biz_date=date); 值/列零改动"
    )
    derivation = (
        "matrix = raw score.parquet (date × stock 宽表) 原值直转; "
        "ann_date == biz_date == date (第三方预计算因子, 无公告延迟); 无缩放/过滤/重排"
    )
    scope = "A 股 (远端因子池覆盖范围, 各因子起止日期不一)"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = (
        "远端因子池 raw score 直转; raw 水位由 remote_factor.refresh_standard_seeds 维护 (本类不做远程 fetch)",
        "第三方预计算因子值 (third_party_score), ann_date == biz_date (无公告延迟)",
        "股票代码为远端原生 Wind 格式 (XXXXXX.SZ/SH), 直转不重规范化",
    )

    _BROKERS = ("gf", "zxjt", "hy", "df", "fz")
    _BROKER_CN = {  # noqa: RUF012 — 类级只读常量
        "gf": "广发证券",
        "zxjt": "中信建投",
        "hy": "华源证券",
        "df": "东方证券",
        "fz": "方正证券",
    }
    _broker: str = ""
    _factor: str = ""

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        if cls.__name__.startswith("_") or not cls.matrix_name:
            return
        broker, _, factor = cls.matrix_name.removeprefix("remote_").partition("_")
        if broker not in cls._BROKERS or not factor:
            raise ValueError(
                f"{cls.__name__}.matrix_name 不符合 remote_<broker>_<factor> 规约: {cls.matrix_name!r}"
            )
        cls._broker, cls._factor = broker, factor
        cls.matrix_source = (
            f"remote_factor.{broker} ({cls._BROKER_CN[broker]} 远端因子池) - {factor} (第三方预计算 score)"
        )
        cls.dependencies = (
            MatrixDependency(
                ref=f".data/raw/remote_factor/{broker}/{factor}",
                ref_type="raw",
                fields=("<stock_code>",),  # 宽表: 列名=股票 Wind 代码, 值=因子 score
            ),
        )

    def build(self, ctx):
        raw_path = (
            ctx.project_root / ".data" / "raw" / "remote_factor" / self._broker / self._factor / "score.parquet"
        )
        if not raw_path.exists():
            raise FileNotFoundError(
                f"raw 不存在: {raw_path} (先跑 remote_factor fetch_to_raw / refresh_standard_seeds)"
            )
        wide = pd.read_parquet(raw_path)
        # raw 的 index 是 YYYYMMDD 字符串; PIT 契约要求 ann_date/biz_date 为 datetime64,
        # 直接拿字符串建 MultiIndex 会被 pit_contract 拒 (2026-09-16 修: 契约加严后这批类
        # 全部无法重建, 只因存量 matrix 是加严前落的才一直没暴露)。
        idx = pd.to_datetime(wide.index.astype(str), format="%Y%m%d", errors="coerce")
        if idx.isna().any():                      # 非 YYYYMMDD 的 broker 退回通用解析
            idx = pd.to_datetime(wide.index.astype(str))
        wide.index = pd.MultiIndex.from_arrays([idx, idx], names=["ann_date", "biz_date"])
        return wide


class RemoteGfAgruDailyquote(_RemoteScoreBase):
    matrix_name = "remote_gf_agru_dailyquote"


class RemoteGfAmihudIlliq(_RemoteScoreBase):
    matrix_name = "remote_gf_amihud_illiq"


class RemoteGfBigbuy(_RemoteScoreBase):
    matrix_name = "remote_gf_bigbuy"


class RemoteGfBigbuyBigsell(_RemoteScoreBase):
    matrix_name = "remote_gf_bigbuy_bigsell"


class RemoteGfBigbuyBigsellH1(_RemoteScoreBase):
    matrix_name = "remote_gf_bigbuy_bigsell_h1"


class RemoteGfBigbuyBigsellH8(_RemoteScoreBase):
    matrix_name = "remote_gf_bigbuy_bigsell_h8"


class RemoteGfBigbuyLongbuyBigsellLongsell(_RemoteScoreBase):
    matrix_name = "remote_gf_bigbuy_longbuy_bigsell_longsell"


class RemoteGfBigbuyLongbuyBigsellShortsell(_RemoteScoreBase):
    matrix_name = "remote_gf_bigbuy_longbuy_bigsell_shortsell"


class RemoteGfBigbuyShortbuyBigsellLongsell(_RemoteScoreBase):
    matrix_name = "remote_gf_bigbuy_shortbuy_bigsell_longsell"


class RemoteGfBigbuyShortbuyBigsellShortsell(_RemoteScoreBase):
    matrix_name = "remote_gf_bigbuy_shortbuy_bigsell_shortsell"


class RemoteGfBigbuyShortbuyBigsellShortsellH1(_RemoteScoreBase):
    matrix_name = "remote_gf_bigbuy_shortbuy_bigsell_shortsell_h1"


class RemoteGfBigsell(_RemoteScoreBase):
    matrix_name = "remote_gf_bigsell"


class RemoteGfCorrVp(_RemoteScoreBase):
    matrix_name = "remote_gf_corr_vp"


class RemoteGfCorrVph1(_RemoteScoreBase):
    matrix_name = "remote_gf_corr_vph1"


class RemoteGfCorrVph8(_RemoteScoreBase):
    matrix_name = "remote_gf_corr_vph8"


class RemoteGfCorrVplarge(_RemoteScoreBase):
    matrix_name = "remote_gf_corr_vplarge"


class RemoteGfCorrVr(_RemoteScoreBase):
    matrix_name = "remote_gf_corr_vr"


class RemoteGfCorrVrh1(_RemoteScoreBase):
    matrix_name = "remote_gf_corr_vrh1"


class RemoteGfCorrVrh8(_RemoteScoreBase):
    matrix_name = "remote_gf_corr_vrh8"


class RemoteGfCorrVrlag(_RemoteScoreBase):
    matrix_name = "remote_gf_corr_vrlag"


class RemoteGfCorrVrlagh1(_RemoteScoreBase):
    matrix_name = "remote_gf_corr_vrlagh1"


class RemoteGfCorrVrlagh8(_RemoteScoreBase):
    matrix_name = "remote_gf_corr_vrlagh8"


class RemoteGfCorrVrlaglarge(_RemoteScoreBase):
    matrix_name = "remote_gf_corr_vrlaglarge"


class RemoteGfCorrVrlarge(_RemoteScoreBase):
    matrix_name = "remote_gf_corr_vrlarge"


class RemoteGfCorrVrlead(_RemoteScoreBase):
    matrix_name = "remote_gf_corr_vrlead"


class RemoteGfCorrVrleadh1(_RemoteScoreBase):
    matrix_name = "remote_gf_corr_vrleadh1"


class RemoteGfCorrVrleadh8(_RemoteScoreBase):
    matrix_name = "remote_gf_corr_vrleadh8"


class RemoteGfCorrVrleadlarge(_RemoteScoreBase):
    matrix_name = "remote_gf_corr_vrleadlarge"


class RemoteGfDivergeA1(_RemoteScoreBase):
    matrix_name = "remote_gf_diverge_a1"


class RemoteGfDivergeA2(_RemoteScoreBase):
    matrix_name = "remote_gf_diverge_a2"


class RemoteGfDl1(_RemoteScoreBase):
    matrix_name = "remote_gf_dl_1"


class RemoteGfDpinBaseMiddleStd(_RemoteScoreBase):
    matrix_name = "remote_gf_dpin_base_middle_std"


class RemoteGfDpinBasePmStd(_RemoteScoreBase):
    matrix_name = "remote_gf_dpin_base_pm_std"


class RemoteGfDpinBaseTotalStd(_RemoteScoreBase):
    matrix_name = "remote_gf_dpin_base_total_std"


class RemoteGfDpinBigAmStable(_RemoteScoreBase):
    matrix_name = "remote_gf_dpin_big_am_stable"


class RemoteGfDpinBigAmStd(_RemoteScoreBase):
    matrix_name = "remote_gf_dpin_big_am_std"


class RemoteGfDpinSmallAmMean(_RemoteScoreBase):
    matrix_name = "remote_gf_dpin_small_am_mean"


class RemoteGfDpinSmallAmStable(_RemoteScoreBase):
    matrix_name = "remote_gf_dpin_small_am_stable"


class RemoteGfDpinSmallAmStd(_RemoteScoreBase):
    matrix_name = "remote_gf_dpin_small_am_std"


class RemoteGfF51(_RemoteScoreBase):
    matrix_name = "remote_gf_f51"


class RemoteGfFimage(_RemoteScoreBase):
    matrix_name = "remote_gf_fimage"


class RemoteGfFtrans9(_RemoteScoreBase):
    matrix_name = "remote_gf_ftrans9"


class RemoteGfIntegratedBigsmall(_RemoteScoreBase):
    matrix_name = "remote_gf_integrated_bigsmall"


class RemoteGfIntegratedBigsmallLongshort(_RemoteScoreBase):
    matrix_name = "remote_gf_integrated_bigsmall_longshort"


class RemoteGfIntegratedLongshort(_RemoteScoreBase):
    matrix_name = "remote_gf_integrated_longshort"


class RemoteGfIntradayMaxdrawdown(_RemoteScoreBase):
    matrix_name = "remote_gf_intraday_maxdrawdown"


class RemoteGfKeyperiodAmountLow50pct(_RemoteScoreBase):
    matrix_name = "remote_gf_keyperiod_amount_low50pct"


class RemoteGfKeyperiodAmountTop30pct(_RemoteScoreBase):
    matrix_name = "remote_gf_keyperiod_amount_top30pct"


class RemoteGfKeyperiodPriceLow5pct(_RemoteScoreBase):
    matrix_name = "remote_gf_keyperiod_price_low5pct"


class RemoteGfKeyperiodRetLow5pct(_RemoteScoreBase):
    matrix_name = "remote_gf_keyperiod_ret_low5pct"


class RemoteGfKeyperiodRetZero(_RemoteScoreBase):
    matrix_name = "remote_gf_keyperiod_ret_zero"


class RemoteGfKeyperiodSyncLow50pct(_RemoteScoreBase):
    matrix_name = "remote_gf_keyperiod_sync_low50pct"


class RemoteGfLongbuy(_RemoteScoreBase):
    matrix_name = "remote_gf_longbuy"


class RemoteGfLongbuyLongsell(_RemoteScoreBase):
    matrix_name = "remote_gf_longbuy_longsell"


class RemoteGfLongbuyShortsell(_RemoteScoreBase):
    matrix_name = "remote_gf_longbuy_shortsell"


class RemoteGfLongsell(_RemoteScoreBase):
    matrix_name = "remote_gf_longsell"


class RemoteGfMarketbuyorderLimitbuyorderRatio(_RemoteScoreBase):
    matrix_name = "remote_gf_marketbuyorder_limitbuyorder_ratio"


class RemoteGfMarketbuyorderLimitsellorderRatio(_RemoteScoreBase):
    matrix_name = "remote_gf_marketbuyorder_limitsellorder_ratio"


class RemoteGfMarketorderRatio(_RemoteScoreBase):
    matrix_name = "remote_gf_marketorder_ratio"


class RemoteGfMarketsellorderLimitbuyorderRatio(_RemoteScoreBase):
    matrix_name = "remote_gf_marketsellorder_limitbuyorder_ratio"


class RemoteGfMarketsellorderLimitsellorderRatio(_RemoteScoreBase):
    matrix_name = "remote_gf_marketsellorder_limitsellorder_ratio"


class RemoteGfRatioRealdownvar(_RemoteScoreBase):
    matrix_name = "remote_gf_ratio_realdownvar"


class RemoteGfRatioRealupvar(_RemoteScoreBase):
    matrix_name = "remote_gf_ratio_realupvar"


class RemoteGfRatioRealvarlarge(_RemoteScoreBase):
    matrix_name = "remote_gf_ratio_realvarlarge"


class RemoteGfRatioVolumeh1(_RemoteScoreBase):
    matrix_name = "remote_gf_ratio_volumeh1"


class RemoteGfRatioVolumeh2(_RemoteScoreBase):
    matrix_name = "remote_gf_ratio_volumeh2"


class RemoteGfRatioVolumeh3(_RemoteScoreBase):
    matrix_name = "remote_gf_ratio_volumeh3"


class RemoteGfRatioVolumeh4(_RemoteScoreBase):
    matrix_name = "remote_gf_ratio_volumeh4"


class RemoteGfRatioVolumeh5(_RemoteScoreBase):
    matrix_name = "remote_gf_ratio_volumeh5"


class RemoteGfRatioVolumeh6(_RemoteScoreBase):
    matrix_name = "remote_gf_ratio_volumeh6"


class RemoteGfRatioVolumeh7(_RemoteScoreBase):
    matrix_name = "remote_gf_ratio_volumeh7"


class RemoteGfRatioVolumeh8(_RemoteScoreBase):
    matrix_name = "remote_gf_ratio_volumeh8"


class RemoteGfRealDownvar(_RemoteScoreBase):
    matrix_name = "remote_gf_real_downvar"


class RemoteGfRealKurtosis(_RemoteScoreBase):
    matrix_name = "remote_gf_real_kurtosis"


class RemoteGfRealKurtosish1(_RemoteScoreBase):
    matrix_name = "remote_gf_real_kurtosish1"


class RemoteGfRealKurtosish8(_RemoteScoreBase):
    matrix_name = "remote_gf_real_kurtosish8"


class RemoteGfRealKurtosislarge(_RemoteScoreBase):
    matrix_name = "remote_gf_real_kurtosislarge"


class RemoteGfRealSkew(_RemoteScoreBase):
    matrix_name = "remote_gf_real_skew"


class RemoteGfRealSkewh1(_RemoteScoreBase):
    matrix_name = "remote_gf_real_skewh1"


class RemoteGfRealSkewh8(_RemoteScoreBase):
    matrix_name = "remote_gf_real_skewh8"


class RemoteGfRealSkewlarge(_RemoteScoreBase):
    matrix_name = "remote_gf_real_skewlarge"


class RemoteGfRealUpvar(_RemoteScoreBase):
    matrix_name = "remote_gf_real_upvar"


class RemoteGfRealVar(_RemoteScoreBase):
    matrix_name = "remote_gf_real_var"


class RemoteGfRealVarh1(_RemoteScoreBase):
    matrix_name = "remote_gf_real_varh1"


class RemoteGfRealVarh8(_RemoteScoreBase):
    matrix_name = "remote_gf_real_varh8"


class RemoteGfRealVarlarge(_RemoteScoreBase):
    matrix_name = "remote_gf_real_varlarge"


class RemoteGfRetClose2h1(_RemoteScoreBase):
    matrix_name = "remote_gf_ret_close2h1"


class RemoteGfRetH1(_RemoteScoreBase):
    matrix_name = "remote_gf_ret_h1"


class RemoteGfRetH8(_RemoteScoreBase):
    matrix_name = "remote_gf_ret_h8"


class RemoteGfRetIntraday(_RemoteScoreBase):
    matrix_name = "remote_gf_ret_intraday"


class RemoteGfRetOpen2ah1(_RemoteScoreBase):
    matrix_name = "remote_gf_ret_open2ah1"


class RemoteGfRetOpen2ah2(_RemoteScoreBase):
    matrix_name = "remote_gf_ret_open2ah2"


class RemoteGfRetOpen2al1(_RemoteScoreBase):
    matrix_name = "remote_gf_ret_open2al1"


class RemoteGfRetOpen2al2(_RemoteScoreBase):
    matrix_name = "remote_gf_ret_open2al2"


class RemoteGfRetOvernight(_RemoteScoreBase):
    matrix_name = "remote_gf_ret_overnight"


class RemoteGfSelltransactionSellorderRatioCa(_RemoteScoreBase):
    matrix_name = "remote_gf_selltransaction_sellorder_ratio_ca"


class RemoteGfShortbuyLongsell(_RemoteScoreBase):
    matrix_name = "remote_gf_shortbuy_longsell"


class RemoteGfShortbuyShortsell(_RemoteScoreBase):
    matrix_name = "remote_gf_shortbuy_shortsell"


class RemoteGfSimCorr(_RemoteScoreBase):
    matrix_name = "remote_gf_sim_corr"


class RemoteGfStt2(_RemoteScoreBase):
    matrix_name = "remote_gf_stt2"


class RemoteGfStv(_RemoteScoreBase):
    matrix_name = "remote_gf_stv"


class RemoteGfTransactionOrderRatioOa(_RemoteScoreBase):
    matrix_name = "remote_gf_transaction_order_ratio_oa"


class RemoteGfTransactionOrderRatioOa1(_RemoteScoreBase):
    matrix_name = "remote_gf_transaction_order_ratio_oa1"


class RemoteGfTransactionOrderRatioOa2(_RemoteScoreBase):
    matrix_name = "remote_gf_transaction_order_ratio_oa2"


class RemoteGfTrendratio(_RemoteScoreBase):
    matrix_name = "remote_gf_trendratio"


class RemoteGfVpinVol(_RemoteScoreBase):
    matrix_name = "remote_gf_vpin_vol"


class RemoteGfSpecShareWithinNormalCount(_RemoteScoreBase):
    """★ 元表 gf_factor_info 外的撤单表 (无 instruction / 无 factor_direction), 定义由逆向消融确定。"""

    matrix_name = "remote_gf_spec_share_within_normal_count"


class RemoteGfBuyCancelAlgoRatio(_RemoteScoreBase):
    """★ 同上, 元表外撤单表。"""

    matrix_name = "remote_gf_buy_cancel_algo_ratio"


class RemoteGfRelCountPerActiveMinute(_RemoteScoreBase):
    """★ 同上, 元表外撤单表。"""

    matrix_name = "remote_gf_rel_count_per_active_minute"


class RemoteGfTimeCloseMinusOpenCountShare(_RemoteScoreBase):
    """★ 同上, 元表外撤单表; 已由 factor/panyue/gf_cancel_time_share 复现。"""

    matrix_name = "remote_gf_time_close_minus_open_count_share"


class RemoteGfWithdrewOrderRatioOa1(_RemoteScoreBase):
    matrix_name = "remote_gf_withdrew_order_ratio_oa1"
