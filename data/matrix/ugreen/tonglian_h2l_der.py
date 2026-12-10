"""通联 DER 日频特征 · 分钟线类 (owner: TONGLIAN_H2L_DER; 研究项目 factor/panyue/tonglian_factors §13)。

上游 raw ``.data/raw/derived/cn_eq_stock_tonglian_der_min/<yyyymmdd>.parquet``
(管线 data/pipeline/sources/ugreen/tonglian_der, 本地米筐 1 分钟线 + 日线 + 流通 A 股 + 开盘集合竞价逐股逐日算出;
公式按通联 DER 真值反推, 见 formulas_min.py 与 SPEC §13.5)。

2026-11-22 起替换旧上游 cn_eq_stock_l2_minute_der (NAS 分钟成交均价, 对通联真值 14 列 < 0.95, 用户裁定按真值重破重建);
matrix 名不变 (ugreen_cn_eq_stock_h2lder_1d_<DER 列小写>), 原 29 个原地重建, 新增列同前缀。
按通联原表分 6 个类 (一次产出过多 matrix 会占满内存)。
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency, MatrixOutput

_RAW = ".data/raw/derived/cn_eq_stock_tonglian_der_min"
_PREFIX = "ugreen_cn_eq_stock_h2lder_1d_"

# 列 → 公式说明 (r = 单根 K 线 收盘/开盘−1; v = 分钟成交量; 首根含开盘集合竞价, 末根 = 收盘集合竞价; 「先 x 后 y」= 上一分钟 x 满足条件的样本上 corr(x_{t−1}, y_t))
DESC = {
    "INTRADAY_CORR": "corr(分钟收盘价, 分钟成交量)",
    "RV_CORR": "corr(r, 连续竞价分钟成交量)",
    "INTRADAY_BETA": "corr(r, 流通市值加权市场 r)",
    "DP_POS_P_CORR": "先价涨后价: 上一分钟价差 > 0 的样本上 corr(价差_{t−1}, 价_t)",
    "DP_NEG_P_CORR": "先价跌后价: 上一分钟价差 < 0 的样本上 corr(价差_{t−1}, 价_t)",
    "DP_POS_DP_POS_CORR": "价差同正: 价差_{t−1} > 0 且 价差_t > 0 的样本上 corr",
    "DP_NEG_DP_NEG_CORR": "价差同负: 价差_{t−1} < 0 且 价差_t < 0 的样本上 corr",
    "DV_POS_V_CORR": "先量增后量: 量差_{t−1} > 0 的样本上 corr(量差_{t−1}, 量_t)",
    "DV_NEG_V_CORR": "先量减后量: 量差_{t−1} < 0 的样本上 corr(量差_{t−1}, 量_t)",
    "DV_POS_DV_POS_CORR": "量差同正 corr (样本 ≥ 2)",
    "DV_POS_DV_NEG_CORR": "量差先正后负 corr",
    "DV_NEG_DV_NEG_CORR": "量差同负 corr",
    "DV_NEG_DV_POS_CORR": "量差先负后正 corr",
    "DV_POS_DP_POS_CORR": "先量增后价涨 corr(量差_{t−1}, 价差_t)",
    "DV_POS_DP_NEG_CORR": "先量增后价跌 corr",
    "DV_NEG_DP_POS_CORR": "先量减后价涨 corr",
    "DV_NEG_DP_NEG_CORR": "先量减后价跌 corr",
    "TR_INTRADAY": "(日成交量 − 开盘集合竞价量) / 流通 A 股",
    "TR_YESTERDAY": "昨日成交量 / 流通 A 股",
    "TRAJ_LIQ_1": "Σ 单根 K 线最短路径 (开→高→低→收 与 开→低→高→收 取短) / 日成交额 × 1e8",
    "TRAJ_LIQ": "Σ 单根最短路径 / 收盘价 / 日成交量 (近似, 量纲未对齐)",
    "TR_0H": "开盘集合竞价量 / 流通 A 股 × 1e4",
    "TR_1H": "09:30~10:30 连续竞价量 / 流通 A 股 × 1e4",
    "TR_2H": "10:31~11:30 成交量 / 流通 A 股 × 1e4",
    "TR_3H": "13:01~14:00 成交量 / 流通 A 股 × 1e4",
    "TR_4H": "14:01~15:00 成交量 (含收盘竞价) / 流通 A 股 × 1e4",
    "RET_INTRADAY": "收盘价 / 开盘价 − 1",
    "RET_AM": "11:30 收盘价 / 前收 − 1",
    "RET_PM": "15:00 收盘价 / 11:30 收盘价 − 1",
    "INTRADAY_MOMENTUM_0H": "开盘价 / 前收 − 1 (通联深市开盘价取 09:30 后最初成交, 有偏差)",
    "INTRADAY_MOMENTUM_1H": "10:30 收盘价 / 开盘价 − 1",
    "INTRADAY_MOMENTUM_2H": "11:30 收盘价 / 10:30 收盘价 − 1",
    "INTRADAY_MOMENTUM_3H": "14:00 收盘价 / 11:30 收盘价 − 1",
    "INTRADAY_MOMENTUM_4H": "15:00 收盘价 / 14:00 收盘价 − 1",
    "IMPROVED_REVERSE": "15:00 收盘价 / 10:00 收盘价 − 1",
    "OVP": "(开盘 / 前收 − 1) − (收盘 / 11:30 收盘 − 1)",
    "REVERSE_VOLUME": "Σ r × v / Σ v × 1e4",
    "OV_INTRADAY_REVERSE": "(收盘 / 10:00 收盘 − 1) + (开盘 / 前收 − 1) (近似)",
    "REVERSE_VOLUME_CUT": "成交量 ≥ 当日 80 分位的分钟收盘收益之和 (近似)",
    "INTRADAY_MOMENTUM": "−0.476·隔夜 −0.588·第 1 小时 +0.76·第 2 小时 +1.5·第 3 小时 +1.0·第 4 小时 收益 (权重为对通联真值拟合值, §13.12)",
    "APB_1D": "ln(分钟均价的等权均值 / 日均价) × 1e8",
    "VWAP_1D": "日成交额 / 日成交量",
    "ARPP_1D": "(分钟收盘价均值 − 日最低) / (日最高 − 日最低)",
    "RVOL": "std(r) × 1e8",
    "PROFIT_WAVE": "std(r)",
    "RSKEW": "r 的三阶中心矩 / 方差^1.5",
    "RKURT": "r 的四阶中心矩 / 方差 × 1e8 (非标准化峰度)",
    "UP_VOL_RATIO": "Σ r²(r>0) / Σ r²",
    "DOWN_VOL_RATIO": "Σ r²(r<0) / Σ r²",
    "RSJ_RATIO": "上行占比 − 下行占比",
    "IVOL_MIN": "std(对流通市值加权市场回归残差) × 1e4",
    "ISKEW_MIN": "残差三阶中心矩 / 方差^1.5",
    "IKURT_MIN": "残差四阶中心矩 / 方差 × 1e4",
    "VVOL": "std(分钟成交量)",
    "VSKEW": "分钟成交量三阶中心矩 / 方差^1.5",
    "VKURT": "分钟成交量四阶中心矩 / 方差",
    "TRVOL": "std(分钟成交量 / 流通 A 股) × 1e8",
    "TRSKEW": "分钟换手率偏度 (= 分钟成交量偏度)",
    "TRKURT": "分钟换手率四阶中心矩 / 方差 × 1e8",
    "AMP_VOLATILITY": "std((最高 − 最低) / 开盘) × 1e4",
    "VWCR": "成交量加权分钟收盘价 / 分钟收盘价均值 × 1e4",
    "VWCE": "分钟成交额占比的熵 −Σ p ln p",
    "VWTE": "分钟成交量占比的熵 × 1e4",
    "VOLUME_PEAK_COUNT": "成交量局部峰 (高于两侧) 且 > 均值 + 1 倍标准差 的分钟数",
    "VWCS": "分钟收盘价偏度 (近似)",
    "OCVP": "开盘集合竞价量 / 日成交量 × 1e4",
    "BCVP": "14:55~15:00 共 6 根成交量 / 日成交量 × 1e4",
    "BCVP15MIN": "14:42~15:00 共 19 根成交量 / 日成交量 × 1e4",
    "OPEN_VOLUME_RATE": "前 10 根 (含开盘竞价) 成交量 / 日成交量",
    "CLOSE_VOLUME_RATE": "14:31~15:00 成交量 / 日成交量",
    "ECV": "|收−开| ≤ 0.1 × (高−低) 的 K 线成交量 / 全天",
    "OBCVP_ORI": "开盘竞价量 × 尾盘 6 根量 / 日成交量² (近似)",
    "PCV": "收>开 且 收>上一根收 的 K 线成交量 / 全天 (近似)",
    "NCV": "收<开 且 收<上一根收 的 K 线成交量 / 全天 (近似)",
    "PCV_GE": "第 2~239 根中 (收−开)/(高−低) ≥ 0.95 的 K 线成交量 / 日成交量",
    "NCV_GE": "第 2~239 根中 (开−收)/(高−低) ≥ 0.95 的 K 线成交量 / 日成交量",
    "VOLUME_RATIO": "09:31~10:00 成交量 / 13:01~13:30 成交量 (上午 / 下午开盘半小时量比)",
    "NET_INFLOW_L_RATIO": "平均单笔成交额前 20% 的分钟: (上涨分钟成交额 − 下跌分钟成交额) / 日成交额 (米筐分钟笔数, 2020~2021 年空)",
    "MOM_L": "平均单笔成交额前 30% 的分钟的单根收益之和 (2020~2021 年空)",
    "D_AOVP5": "H2L 开盘后 5min 成交量占比的日值: 前 5 根 (含开盘竞价) 成交量 / 日成交量 (H2L 取 10 日均值)",
    "D_MTE": "H2L 主力交易情绪的日值: corr(分钟平均单笔成交额, 分钟收盘价) (2020~2021 年空)",
    "D_RVOLC": "H2L 成交量高频切割反转的日值: 成交量前 20% 分钟的单根收益之和",
    "D_UPP": "H2L 分钟加权上行波动率的日值: √(Σ 成交量 × 上涨分钟收益² / Σ 成交量)",
    "D_VOLL": "H2L 大成交量下波动率的日值: 成交量前 10% 分钟的单根收益标准差",
    "D_VR30": "H2L 不同期限成交量方差比的日值: Var(30 分钟成交量) / (30 × Var(1 分钟成交量))",
    "D_CORR_VPL": "H2L 大成交量下量价相关性的日值: 成交量前 50% 分钟上 corr(收盘价, 成交量)",
    "D_ISKEW_CO": "H2L 分钟特质收益偏度的近似日值: 单根收益三阶中心矩 / 方差",
    "D_TRP0": "H2L 隔夜纯净换手率的近似日值: 开盘竞价量 / 日成交量",
    "D_TRP2": "H2L 第 2 小时纯净换手率的近似日值: 10:31~11:30 成交量 / 日成交量",
    # ---- C 组 2026-11-23 (SPEC §13.12) ----
    "TCV": "1 − 第 2~239 根中 实体 ÷ 振幅 ≥ 95% 的 K 线成交量 ÷ 日成交量 (= 1 − PCV_GE − NCV_GE)",
    "TCV_L": "1 − 全部 240 根中 (实体 ÷ 振幅 ≥ 95% 或 一字 K 线) 的成交量 ÷ 日成交量",
    "VWPIN": "成交量加权的单根收益六次方均值 × 1e16 (近似, 结构未定)",
    "ACTIVE_SELL_OPEN": "开盘 30 根: −Σ 成交量 × 主动买比例 ÷ 同时段量; 主动买比例 = 0.5·Φ(r ÷ 全天 r 标准差) + 0.5·(实体 ÷ 振幅 × 0.5 + 0.5) (近似)",
    "D_N_SD": "H2L 成交笔数波动 (APD_STD) 的日值: 分钟成交笔数日内标准差 (H2L 取 20 日变异系数; 2020~2021 年空)",
    "D_MTS": "H2L 主力交易强度 (MINTVAL_MTS) 的日值: corr(分钟平均单笔成交额, 分钟成交量) (2020~2021 年空)",
    "D_R_MEAN": "H2L 短期跳价均值 (GMM_MEAN) 的日值: 单根收益日内均值",
    "D_APT_Q50_MEAN": "H2L 分钟平均交易额分位数 (MINTVAL_QUA) 的近似日值: 分钟平均单笔成交额 中位数 ÷ 均值 (2020~2021 年空)",
    "D_AMIHUD": "H2L 买 / 卖单非流动性的分钟线近似日值: |收盘 ÷ 开盘 − 1| ÷ 日成交额 (H2L 取 40 日均值)",
}

GROUPS = {
    "Corr": ["INTRADAY_CORR", "RV_CORR", "INTRADAY_BETA", "DP_POS_P_CORR", "DP_NEG_P_CORR", "DP_POS_DP_POS_CORR", "DP_NEG_DP_NEG_CORR",
             "DV_POS_V_CORR", "DV_NEG_V_CORR", "DV_POS_DV_POS_CORR", "DV_POS_DV_NEG_CORR", "DV_NEG_DV_NEG_CORR", "DV_NEG_DV_POS_CORR",
             "DV_POS_DP_POS_CORR", "DV_POS_DP_NEG_CORR", "DV_NEG_DP_POS_CORR", "DV_NEG_DP_NEG_CORR"],
    "Liq": ["TR_INTRADAY", "TR_YESTERDAY", "TRAJ_LIQ_1", "TRAJ_LIQ", "TR_0H", "TR_1H", "TR_2H", "TR_3H", "TR_4H"],
    "Mom": ["RET_INTRADAY", "RET_AM", "RET_PM", "INTRADAY_MOMENTUM_0H", "INTRADAY_MOMENTUM_1H", "INTRADAY_MOMENTUM_2H", "INTRADAY_MOMENTUM_3H",
            "INTRADAY_MOMENTUM_4H", "IMPROVED_REVERSE", "OVP", "REVERSE_VOLUME", "OV_INTRADAY_REVERSE", "REVERSE_VOLUME_CUT", "INTRADAY_MOMENTUM"],
    "Price": ["APB_1D", "VWAP_1D", "ARPP_1D"],
    "Vol": ["RVOL", "PROFIT_WAVE", "RSKEW", "RKURT", "UP_VOL_RATIO", "DOWN_VOL_RATIO", "RSJ_RATIO", "IVOL_MIN", "ISKEW_MIN", "IKURT_MIN",
            "VVOL", "VSKEW", "VKURT", "TRVOL", "TRSKEW", "TRKURT", "AMP_VOLATILITY", "VWCR", "VWCE", "VWTE", "VOLUME_PEAK_COUNT", "VWCS"],
    "VolRatio": ["OCVP", "BCVP", "BCVP15MIN", "OPEN_VOLUME_RATE", "CLOSE_VOLUME_RATE", "ECV", "OBCVP_ORI", "PCV", "NCV", "PCV_GE", "NCV_GE"],
    "Extra": ["VOLUME_RATIO", "NET_INFLOW_L_RATIO", "MOM_L"],
    "H2LDaily": ["D_AOVP5", "D_MTE", "D_RVOLC", "D_UPP", "D_VOLL", "D_VR30", "D_CORR_VPL", "D_ISKEW_CO", "D_TRP0", "D_TRP2"],
    "CGroup": ["TCV", "TCV_L", "VWPIN", "ACTIVE_SELL_OPEN", "D_N_SD", "D_MTS", "D_R_MEAN", "D_APT_Q50_MEAN", "D_AMIHUD"],
}

_KNOWN_LIMITS = (
    "2020-01-02 起; 分钟线 = 米筐 1 分钟线 (2022 年后与通联逐根一致, 2020~2021 年两者分钟线有差异, 这两年与通联的一致度较低)",
    "公式对通联 DER 真值反推 (6 个抽样日 + 2024-05 整月), 各列一致度见研究项目 rounds/r6/align/; 说明里标「近似」「未破」的列未达 0.95",
    "开盘集合竞价量取米筐 open_auction (2026-10-14 之后缺, 依赖它的列为空); 流通 A 股按时点向前沿用",
    "深市开盘价通联取 09:30 后最初成交 (非集合竞价价), 依赖开盘价的列深市有系统偏差",
)


def _out(col: str) -> MatrixOutput:
    return MatrixOutput(
        matrix_name=f"{_PREFIX}{col.lower()}",
        md_overrides={
            "transform_desc": f"OTV (ann==biz=交易日); 逐股逐日分钟线派生 → {col}",
            "derivation": DESC[col],
            "raw_path": _RAW,
            "extract_snippet": f"formulas_min.FORMULAS['{col}']; SPEC factor/panyue/tonglian_factors §13.5",
        },
    )


def _build(ctx, cols: list[str]) -> dict[str, pd.DataFrame]:
    import duckdb

    root = Path(ctx.project_root)
    con = duckdb.connect()
    con.execute("SET threads=8")
    sel = ", ".join(f'"{c}"' for c in cols)
    df = con.execute(f"""
        SELECT strptime(regexp_extract(filename, '(\\d{{8}})\\.parquet$', 1), '%Y%m%d')::DATE AS date, symbol, {sel}
        FROM read_parquet('{root / _RAW}/*.parquet', filename=true)""").df()
    con.close()
    if df.empty:
        raise ValueError(f"raw 为空: {root / _RAW}")
    df["date"] = pd.to_datetime(df["date"])
    if ctx.since is not None:
        df = df[df["date"] >= ctx.since]
    days = pd.DatetimeIndex(sorted(df["date"].unique()))
    frames = {}
    for c in cols:
        long = df[["date", "symbol", c]].rename(columns={c: "v"})
        long = long[np.isfinite(long["v"])]
        pit = ctx.to_pit(long, symbol="symbol", value="v", ann_date="date")
        full = pd.MultiIndex.from_arrays([days, days], names=pit.index.names)
        frames[f"{_PREFIX}{c.lower()}"] = pit.reindex(full)
    return frames


class _TonglianDerMinBase(BaseMatrix):
    """分钟线类 6 个组共用属性与构建逻辑 (下划线开头, 注册表不当作 matrix 类)。"""

    matrix_class = "source_normalized"
    source = "ugreen"
    author = "panyue"
    owner_code = "TONGLIAN_H2L_DER"
    matrix_source = "raw cn_eq_stock_tonglian_der_min (米筐 1 分钟线 / 日线 / 流通 A 股 / 开盘集合竞价派生)"
    scope = "A 股沪深, 2020-01-02 起"
    adjusted = "不复权 (日内量价统计)"
    frequency = "1d"
    known_limitations = _KNOWN_LIMITS
    _group = ""

    def build(self, ctx):
        return _build(ctx, GROUPS[self._group])


class TonglianDerMinCorrMatrix(_TonglianDerMinBase):
    """通联 DER 分钟线类 · Corr 组 17 列。"""

    matrix_name = "ugreen_cn_eq_stock_h2lder_1d_intraday_corr"
    _group = "Corr"
    rebuild_hint = (".venv/bin/python3 -m data.pipeline.sources.ugreen.tonglian_der.cli min-range <YYYY-MM> <YYYY-MM> "
                    "&& .venv/bin/python3 -m quant_core.matrix build ugreen_cn_eq_stock_h2lder_1d_intraday_corr --force")
    transform_desc = "OTV (ann==biz=交易日); 逐股逐日分钟线派生 → 通联 DER Corr 组"
    derivation = DESC["INTRADAY_CORR"]
    dependencies = (MatrixDependency(ref=_RAW, ref_type="raw", fields=("symbol", *GROUPS["Corr"])),)
    outputs = (
        _out("INTRADAY_CORR"),
        _out("RV_CORR"),
        _out("INTRADAY_BETA"),
        _out("DP_POS_P_CORR"),
        _out("DP_NEG_P_CORR"),
        _out("DP_POS_DP_POS_CORR"),
        _out("DP_NEG_DP_NEG_CORR"),
        _out("DV_POS_V_CORR"),
        _out("DV_NEG_V_CORR"),
        _out("DV_POS_DV_POS_CORR"),
        _out("DV_POS_DV_NEG_CORR"),
        _out("DV_NEG_DV_NEG_CORR"),
        _out("DV_NEG_DV_POS_CORR"),
        _out("DV_POS_DP_POS_CORR"),
        _out("DV_POS_DP_NEG_CORR"),
        _out("DV_NEG_DP_POS_CORR"),
        _out("DV_NEG_DP_NEG_CORR"),
    )


class TonglianDerMinLiqMatrix(_TonglianDerMinBase):
    """通联 DER 分钟线类 · Liq 组 9 列。"""

    matrix_name = "ugreen_cn_eq_stock_h2lder_1d_tr_intraday"
    _group = "Liq"
    rebuild_hint = (".venv/bin/python3 -m data.pipeline.sources.ugreen.tonglian_der.cli min-range <YYYY-MM> <YYYY-MM> "
                    "&& .venv/bin/python3 -m quant_core.matrix build ugreen_cn_eq_stock_h2lder_1d_tr_intraday --force")
    transform_desc = "OTV (ann==biz=交易日); 逐股逐日分钟线派生 → 通联 DER Liq 组"
    derivation = DESC["TR_INTRADAY"]
    dependencies = (MatrixDependency(ref=_RAW, ref_type="raw", fields=("symbol", *GROUPS["Liq"])),)
    outputs = (
        _out("TR_INTRADAY"),
        _out("TR_YESTERDAY"),
        _out("TRAJ_LIQ_1"),
        _out("TRAJ_LIQ"),
        _out("TR_0H"),
        _out("TR_1H"),
        _out("TR_2H"),
        _out("TR_3H"),
        _out("TR_4H"),
    )


class TonglianDerMinMomMatrix(_TonglianDerMinBase):
    """通联 DER 分钟线类 · Mom 组 14 列。"""

    matrix_name = "ugreen_cn_eq_stock_h2lder_1d_ret_intraday"
    _group = "Mom"
    rebuild_hint = (".venv/bin/python3 -m data.pipeline.sources.ugreen.tonglian_der.cli min-range <YYYY-MM> <YYYY-MM> "
                    "&& .venv/bin/python3 -m quant_core.matrix build ugreen_cn_eq_stock_h2lder_1d_ret_intraday --force")
    transform_desc = "OTV (ann==biz=交易日); 逐股逐日分钟线派生 → 通联 DER Mom 组"
    derivation = DESC["RET_INTRADAY"]
    dependencies = (MatrixDependency(ref=_RAW, ref_type="raw", fields=("symbol", *GROUPS["Mom"])),)
    outputs = (
        _out("RET_INTRADAY"),
        _out("RET_AM"),
        _out("RET_PM"),
        _out("INTRADAY_MOMENTUM_0H"),
        _out("INTRADAY_MOMENTUM_1H"),
        _out("INTRADAY_MOMENTUM_2H"),
        _out("INTRADAY_MOMENTUM_3H"),
        _out("INTRADAY_MOMENTUM_4H"),
        _out("IMPROVED_REVERSE"),
        _out("OVP"),
        _out("REVERSE_VOLUME"),
        _out("OV_INTRADAY_REVERSE"),
        _out("REVERSE_VOLUME_CUT"),
        _out("INTRADAY_MOMENTUM"),
    )


class TonglianDerMinPriceMatrix(_TonglianDerMinBase):
    """通联 DER 分钟线类 · Price 组 3 列。"""

    matrix_name = "ugreen_cn_eq_stock_h2lder_1d_apb_1d"
    _group = "Price"
    rebuild_hint = (".venv/bin/python3 -m data.pipeline.sources.ugreen.tonglian_der.cli min-range <YYYY-MM> <YYYY-MM> "
                    "&& .venv/bin/python3 -m quant_core.matrix build ugreen_cn_eq_stock_h2lder_1d_apb_1d --force")
    transform_desc = "OTV (ann==biz=交易日); 逐股逐日分钟线派生 → 通联 DER Price 组"
    derivation = DESC["APB_1D"]
    dependencies = (MatrixDependency(ref=_RAW, ref_type="raw", fields=("symbol", *GROUPS["Price"])),)
    outputs = (
        _out("APB_1D"),
        _out("VWAP_1D"),
        _out("ARPP_1D"),
    )


class TonglianDerMinVolMatrix(_TonglianDerMinBase):
    """通联 DER 分钟线类 · Vol 组 22 列。"""

    matrix_name = "ugreen_cn_eq_stock_h2lder_1d_rvol"
    _group = "Vol"
    rebuild_hint = (".venv/bin/python3 -m data.pipeline.sources.ugreen.tonglian_der.cli min-range <YYYY-MM> <YYYY-MM> "
                    "&& .venv/bin/python3 -m quant_core.matrix build ugreen_cn_eq_stock_h2lder_1d_rvol --force")
    transform_desc = "OTV (ann==biz=交易日); 逐股逐日分钟线派生 → 通联 DER Vol 组"
    derivation = DESC["RVOL"]
    dependencies = (MatrixDependency(ref=_RAW, ref_type="raw", fields=("symbol", *GROUPS["Vol"])),)
    outputs = (
        _out("RVOL"),
        _out("PROFIT_WAVE"),
        _out("RSKEW"),
        _out("RKURT"),
        _out("UP_VOL_RATIO"),
        _out("DOWN_VOL_RATIO"),
        _out("RSJ_RATIO"),
        _out("IVOL_MIN"),
        _out("ISKEW_MIN"),
        _out("IKURT_MIN"),
        _out("VVOL"),
        _out("VSKEW"),
        _out("VKURT"),
        _out("TRVOL"),
        _out("TRSKEW"),
        _out("TRKURT"),
        _out("AMP_VOLATILITY"),
        _out("VWCR"),
        _out("VWCE"),
        _out("VWTE"),
        _out("VOLUME_PEAK_COUNT"),
        _out("VWCS"),
    )


class TonglianDerMinVolRatioMatrix(_TonglianDerMinBase):
    """通联 DER 分钟线类 · VolRatio 组 11 列。"""

    matrix_name = "ugreen_cn_eq_stock_h2lder_1d_ocvp"
    _group = "VolRatio"
    rebuild_hint = (".venv/bin/python3 -m data.pipeline.sources.ugreen.tonglian_der.cli min-range <YYYY-MM> <YYYY-MM> "
                    "&& .venv/bin/python3 -m quant_core.matrix build ugreen_cn_eq_stock_h2lder_1d_ocvp --force")
    transform_desc = "OTV (ann==biz=交易日); 逐股逐日分钟线派生 → 通联 DER VolRatio 组"
    derivation = DESC["OCVP"]
    dependencies = (MatrixDependency(ref=_RAW, ref_type="raw", fields=("symbol", *GROUPS["VolRatio"])),)
    outputs = (
        _out("OCVP"),
        _out("BCVP"),
        _out("BCVP15MIN"),
        _out("OPEN_VOLUME_RATE"),
        _out("CLOSE_VOLUME_RATE"),
        _out("ECV"),
        _out("OBCVP_ORI"),
        _out("PCV"),
        _out("NCV"),
        _out("PCV_GE"),
        _out("NCV_GE"),
    )


class TonglianDerMinExtraMatrix(_TonglianDerMinBase):
    """通联 DER 分钟线类 · Extra 组 3 列。"""

    matrix_name = "ugreen_cn_eq_stock_h2lder_1d_volume_ratio"
    _group = "Extra"
    rebuild_hint = (".venv/bin/python3 -m data.pipeline.sources.ugreen.tonglian_der.cli min-range <YYYY-MM> <YYYY-MM> "
                    "&& .venv/bin/python3 -m quant_core.matrix build ugreen_cn_eq_stock_h2lder_1d_volume_ratio --force")
    transform_desc = "OTV (ann==biz=交易日); 逐股逐日分钟线派生 → 通联 DER Extra 组"
    derivation = DESC["VOLUME_RATIO"]
    dependencies = (MatrixDependency(ref=_RAW, ref_type="raw", fields=("symbol", *GROUPS["Extra"])),)
    outputs = (
        _out("VOLUME_RATIO"),
        _out("NET_INFLOW_L_RATIO"),
        _out("MOM_L"),
    )


class TonglianDerMinH2LDailyMatrix(_TonglianDerMinBase):
    """通联 DER 分钟线类 · H2LDaily 组 10 列。"""

    matrix_name = "ugreen_cn_eq_stock_h2lder_1d_d_aovp5"
    _group = "H2LDaily"
    rebuild_hint = (".venv/bin/python3 -m data.pipeline.sources.ugreen.tonglian_der.cli min-range <YYYY-MM> <YYYY-MM> "
                    "&& .venv/bin/python3 -m quant_core.matrix build ugreen_cn_eq_stock_h2lder_1d_d_aovp5 --force")
    transform_desc = "OTV (ann==biz=交易日); 逐股逐日分钟线派生 → 通联 DER H2LDaily 组"
    derivation = DESC["D_AOVP5"]
    dependencies = (MatrixDependency(ref=_RAW, ref_type="raw", fields=("symbol", *GROUPS["H2LDaily"])),)
    outputs = (
        _out("D_AOVP5"),
        _out("D_MTE"),
        _out("D_RVOLC"),
        _out("D_UPP"),
        _out("D_VOLL"),
        _out("D_VR30"),
        _out("D_CORR_VPL"),
        _out("D_ISKEW_CO"),
        _out("D_TRP0"),
        _out("D_TRP2"),
    )


class TonglianDerMinCGroupMatrix(_TonglianDerMinBase):
    """通联 DER 分钟线类 · C 组 (2026-11-23 原地扩列新增) 9 列。"""

    matrix_name = "ugreen_cn_eq_stock_h2lder_1d_tcv"
    _group = "CGroup"
    rebuild_hint = (".venv/bin/python3 -m data.pipeline.sources.ugreen.tonglian_der.cli min-extend <YYYY-MM> <YYYY-MM> "
                    "&& .venv/bin/python3 -m quant_core.matrix build ugreen_cn_eq_stock_h2lder_1d_tcv --force")
    transform_desc = "OTV (ann==biz=交易日); 逐股逐日分钟线派生 → 通联 DER C 组 (SPEC §13.12)"
    derivation = DESC["TCV"]
    dependencies = (MatrixDependency(ref=_RAW, ref_type="raw", fields=("symbol", *GROUPS["CGroup"])),)
    outputs = (
        _out("TCV"),
        _out("TCV_L"),
        _out("VWPIN"),
        _out("ACTIVE_SELL_OPEN"),
        _out("D_N_SD"),
        _out("D_MTS"),
        _out("D_R_MEAN"),
        _out("D_APT_Q50_MEAN"),
        _out("D_AMIHUD"),
    )
