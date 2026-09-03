"""
Strategy classes for factor momentum tracking.

两段架构: exploration/precompute_*.py 预先产出
rounds/r{N}/results/panel/targets/{strategy_code}.parquet (exec_date, obid, weight, signal_date),
本文件 prepare() 查表, handle_bar 零计算。

V3 (r3): NN 16 因子池月度动量 top1 切换
V4 (r4+): 全量因子池多因子共识选股 (precompute_v2.py)
R6/R7 (r6-r7): IC-based panel 共识回测 (_consensus_engine.py)
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from rqalpha.apis import order_target_percent

from quant_core.strategy import StrategyBase

_STRATEGY_DIR = Path(__file__).resolve().parents[1]


def _find_targets(code: str) -> Path:
    """扫 rounds/r{N}/results/panel/targets, 取最新轮次的 targets 文件."""
    rounds = sorted(
        (d for d in (_STRATEGY_DIR / "rounds").glob("r[0-9]*")
         if d.is_dir() and d.name[1:].isdigit()),
        key=lambda d: int(d.name[1:]), reverse=True,
    )
    for rdir in rounds:
        p = rdir / "results" / "panel" / "targets" / f"{code}.parquet"
        if p.exists():
            return p
    raise FileNotFoundError(
        f"缺少预计算 targets: rounds/r*/results/panel/targets/{code}.parquet — "
        "先运行 exploration/precompute_r3.py"
    )


# ══════════════════════════════════════════════════════════════════════
#  r3: NN因子池 top1 切换 (FMT_NN_H3_TOP1_M1_V3)
# ══════════════════════════════════════════════════════════════════════

class Strategy(StrategyBase):
    strategy_code = "FMT_NN_H3_TOP1_M1_V3"
    strategy_name = "NN因子动量top1切换-沪深300"
    author = "panyue"
    version = "0.4.0"
    category = "rotation"
    market = "CN_STOCK"
    frequency = "1d"
    description = (
        "NN模型因子池(华源8+rnn5+东方2+广发1)月度动量切换: "
        "每月末按因子top30多头过去1月收益选top1, 持其top30股等权"
    )
    origin = "self_research"
    tags = {"horizon": "M", "asset": "stock", "turnover": "high",
            "universe": "hs300", "pool": "nn16", "momentum": "1m"}
    benchmark_code = "000300.SH"
    benchmark_field = "ricequant_cn_eq_index_quote_1d_close"
    benchmark_name = "沪深300"

    def prepare(self, context: dict) -> None:
        spec = context.get("spec_params") or {}
        start = pd.Timestamp(spec.get("start_date", "2020-01-01"))
        end = pd.Timestamp(spec.get("end_date", "2026-06-11"))

        tdf = pd.read_parquet(_find_targets(self.strategy_code))
        tdf["exec_date"] = pd.to_datetime(tdf["exec_date"])
        tdf = tdf[(tdf["exec_date"] >= start) & (tdf["exec_date"] <= end)]
        if tdf.empty:
            raise ValueError(
                f"{self.strategy_code} 在 {start.date()}~{end.date()} 内无调仓事件")

        self._target_map: dict[pd.Timestamp, dict[str, float]] = {
            pd.Timestamp(d).normalize(): dict(zip(g["obid"], g["weight"]))
            for d, g in tdf.groupby("exec_date")
        }
        self._universe_obids = sorted(tdf["obid"].unique())

    def init(self, context) -> None:
        context.last_rebalance_date = None

    def handle_bar(self, context, bar_dict) -> None:
        trade_date = pd.Timestamp(context.now).normalize()
        targets = self._target_map.get(trade_date)
        if targets is None or context.last_rebalance_date == trade_date:
            return
        context.last_rebalance_date = trade_date

        tradable = set(self.filter_tradable(list(targets)))
        valid = {
            obid: w for obid, w in targets.items()
            if obid in tradable and self._has_valid_price(obid, bar_dict)
        }
        if not valid:
            return

        for obid in set(context.portfolio.positions.keys()) - set(valid):
            if self._has_valid_price(obid, bar_dict):
                order_target_percent(obid, 0.0)
        for obid, w in valid.items():
            order_target_percent(obid, w)

    @staticmethod
    def _has_valid_price(obid: str, bar_dict) -> bool:
        bar = bar_dict[obid]
        price = getattr(bar, "close", np.nan)
        return pd.notna(price) and float(price) > 0.0


# ══════════════════════════════════════════════════════════════════════
#  共享工厂: _make_consensus_cls (r4/r5 共用)
# ══════════════════════════════════════════════════════════════════════

def _make_consensus_cls(
    code: str, name: str, desc: str, *,
    round_id: str | None = None,
    target_code: str | None = None,
    benchmark: tuple[str, str] = ("000300.SH", "沪深300"),
    universe_tag: str = "all",
):
    """工厂: 生成 ConsensusStrategy 变体, 只需不同 strategy_code.

    round_id: 固定 targets 查找到指定 round (r6/r7 用).
    target_code: targets 文件名 (默认同 code).
    """
    _target_code = target_code or code
    _bmk_code, _bmk_name = benchmark

    class _Cls(StrategyBase):
        strategy_code = code
        strategy_name = name
        author = "panyue"
        version = "1.0.0"
        category = "rotation"
        market = "CN_STOCK"
        frequency = "1d"
        description = desc
        origin = "self_research"
        tags = {"horizon": "M", "asset": "stock", "turnover": "medium",
                "universe": universe_tag, "pool": "all_factors", "momentum": "12m_sharpe"}
        benchmark_code = _bmk_code
        benchmark_field = "ricequant_cn_eq_index_quote_1d_close"
        benchmark_name = _bmk_name

        def prepare(self, context: dict) -> None:
            spec = context.get("spec_params") or {}
            start = pd.Timestamp(spec.get("start_date", "2015-01-01"))
            end = pd.Timestamp(spec.get("end_date", "2026-06-11"))
            if round_id:
                tgt_path = _STRATEGY_DIR / "rounds" / round_id / "results" / "panel" / "targets" / f"{_target_code}.parquet"
                if not tgt_path.exists():
                    raise FileNotFoundError(f"缺少 targets: {tgt_path}")
            else:
                tgt_path = _find_targets(_target_code)
            tdf = pd.read_parquet(tgt_path)
            tdf["exec_date"] = pd.to_datetime(tdf["exec_date"])
            tdf = tdf[(tdf["exec_date"] >= start) & (tdf["exec_date"] <= end)]
            if tdf.empty:
                raise ValueError(
                    f"{self.strategy_code} 在 {start.date()}~{end.date()} 内无调仓事件")
            self._target_map = {
                pd.Timestamp(d).normalize(): dict(zip(g["obid"], g["weight"]))
                for d, g in tdf.groupby("exec_date")
            }
            self._universe_obids = sorted(tdf["obid"].unique())

        def init(self, context) -> None:
            context.last_rebalance_date = None

        def handle_bar(self, context, bar_dict) -> None:
            trade_date = pd.Timestamp(context.now).normalize()
            targets = self._target_map.get(trade_date)
            if targets is None or context.last_rebalance_date == trade_date:
                return
            context.last_rebalance_date = trade_date
            tradable = set(self.filter_tradable(list(targets)))
            valid = {
                obid: w for obid, w in targets.items()
                if obid in tradable and self._has_valid_price(obid, bar_dict)
            }
            if not valid:
                return
            for obid in set(context.portfolio.positions.keys()) - set(valid):
                if self._has_valid_price(obid, bar_dict):
                    order_target_percent(obid, 0.0)
            for obid, w in valid.items():
                order_target_percent(obid, w)

        @staticmethod
        def _has_valid_price(obid, bar_dict):
            bar = bar_dict[obid]
            price = getattr(bar, "close", np.nan)
            return pd.notna(price) and float(price) > 0.0

    _Cls.__name__ = _Cls.__qualname__ = code
    return _Cls


# ══════════════════════════════════════════════════════════════════════
#  r4: 全量因子池共识选股 (precompute_v2.py → 31 策略)
#  宇宙: 全市场 / CSI300 / CSI800
#  基准: 沪深300
#  产物: rounds/r4/strategies/<code>/
# ══════════════════════════════════════════════════════════════════════

# ── 第一批: 基础共识变体 ──

CorrPenalty05 = _make_consensus_cls(
    "FMT_CORR_PENALTY_05", "相关性惩罚选因子-全市场top30",
    "12m Sharpe动量+相关性惩罚(λ=0.5)选top10因子, 因子rank加权聚合选top30股",
)

CorrPenalty03IVol = _make_consensus_cls(
    "FMT_CORR03_IVOL", "相关性惩罚+逆波动率-全市场top30",
    "相关性惩罚(λ=0.3)+逆波动率加权选top10因子, 聚合选top30股",
)

ResidualMom = _make_consensus_cls(
    "FMT_RESIDUAL_MOM", "残差动量-全市场top30",
    "因子收益剥离市场beta后做12m Sharpe动量, top10因子共识选top30股",
)

ResidualCorr = _make_consensus_cls(
    "FMT_RESID_CORR03", "残差动量+相关性惩罚-全市场top30",
    "残差动量+相关性惩罚(λ=0.3), 选top10因子共识选top30股",
)

AdaptiveK = _make_consensus_cls(
    "FMT_ADAPTIVE_K", "自适应因子数-全市场top30",
    "自适应因子数(信号强5/中10/弱20)+相关性惩罚, 选因子共识选top30股",
)

ResidIvolRM = _make_consensus_cls(
    "FMT_RESID_IVOL_RM", "残差+逆波动率+风险管理-top30",
    "残差动量+逆波动率加权+相关性惩罚+RM_MOM风险管理, 全因子池top30",
)

IvolRM = _make_consensus_cls(
    "FMT_IVOL_RM", "逆波动率+风险管理-全市场top30",
    "逆波动率加权+RM_MOM风险管理, 全因子池top10→top30",
)

IvolK20 = _make_consensus_cls(
    "FMT_IVOL_K20", "逆波动率+20因子-全市场top30",
    "逆波动率加权+20因子+相关性惩罚(0.3), 更分散的因子选择→top30",
)

IvolSizeNeutral = _make_consensus_cls(
    "FMT_IVOL_SZNEUTRAL", "逆波动率+市值中性-全市场top30",
    "逆波动率加权+市值中性(大中小盘各10只), 避免尺寸集中",
)

BestCombo = _make_consensus_cls(
    "FMT_BEST_COMBO", "最优组合-全市场top30",
    "残差动量+逆波动率+相关性惩罚+风险管理+市值中性, 全面防护",
)

TrendFilter = _make_consensus_cls(
    "FMT_TREND", "逆波动率+趋势过滤-全市场top30",
    "逆波动率加权+相关性惩罚+市场趋势过滤(10月MA下减仓50%)",
)

VolTrend = _make_consensus_cls(
    "FMT_VOL_TREND", "波动率缩放+趋势过滤-全市场top30",
    "逆波动率加权+组合波动率缩放(12%目标)+趋势过滤, Barroso&Santa-Clara 2015",
)

VolTarget = _make_consensus_cls(
    "FMT_VOL_TARGET", "组合波动率缩放-全市场top30",
    "逆波动率加权+组合波动率缩放(12%年化目标), 高波动期自动降仓",
)

SectorCap = _make_consensus_cls(
    "FMT_SECTOR_CAP", "行业约束+逆波动率-全市场top30",
    "逆波动率加权+相关性惩罚+行业约束(max5/sector)+收益率上限(±50%)",
)

SectorTrend = _make_consensus_cls(
    "FMT_SECTOR_TREND", "行业约束+趋势过滤-全市场top30",
    "逆波动率加权+行业约束+趋势过滤+收益率上限, 多层防护",
)

SectorDD = _make_consensus_cls(
    "FMT_SECTOR_DD", "行业约束+回撤缩仓-全市场top30",
    "逆波动率加权+行业约束+回撤缩仓(10%阈值)+趋势过滤+收益率上限",
)

# ── 第二批: EWM + 宇宙约束 ──

RelDD = _make_consensus_cls(
    "FMT_REL_DD", "相对回撤缩仓-全市场top30",
    "逆波动率加权+相关性惩罚+相对CSI300回撤>15%时缩仓+收益率上限",
)

EwmSector = _make_consensus_cls(
    "FMT_EWM_SECTOR", "指数衰减动量+行业约束-全市场top30",
    "EWM halflife=4月动量评分+逆波动率+相关性惩罚+行业约束+收益率上限",
)

SoftTrend6m = _make_consensus_cls(
    "FMT_SOFT_TREND_6M", "温和趋势过滤6月-全市场top30",
    "逆波动率加权+相关性惩罚+行业约束+6月回看线性缩放趋势过滤(floor=70%)+收益率上限",
)

SoftTrend3m = _make_consensus_cls(
    "FMT_SOFT_TREND_3M", "温和趋势过滤3月-全市场top30",
    "逆波动率加权+相关性惩罚+行业约束+3月回看线性缩放趋势过滤(floor=75%)+收益率上限",
)

Csi800Ewm = _make_consensus_cls(
    "FMT_CSI800_EWM", "CSI800约束+EWM动量-top30",
    "CSI800股票池约束+EWM halflife=4月+逆波动率+相关性惩罚+行业约束+收益率上限",
)

MultiSigCsi800 = _make_consensus_cls(
    "FMT_MSIG_CSI800", "多信号动量+CSI800约束-top30",
    "5维信号等权复合动量(12m/skip1m/6m/3m/trend)+CSI800约束+EWM+逆波动率+相关性惩罚+行业约束",
)

MultiSigAll = _make_consensus_cls(
    "FMT_MSIG_ALL", "多信号动量-全市场top30",
    "5维信号等权复合动量+EWM halflife=4月+逆波动率+相关性惩罚+行业约束+收益率上限",
)

Csi300Ewm = _make_consensus_cls(
    "FMT_CSI300_EWM", "CSI300约束+EWM动量-top30",
    "CSI300股票池约束+EWM halflife=4月+逆波动率+相关性惩罚+收益率上限",
)

EwmSectorTrend = _make_consensus_cls(
    "FMT_EWM_TREND", "EWM动量+行业约束+温和趋势-top30",
    "EWM halflife=4月+逆波动率+相关性惩罚+行业约束+6月温和趋势过滤(floor=70%)+收益率上限",
)

Csi800EwmFree = _make_consensus_cls(
    "FMT_CSI800_FREE", "CSI800+无行业约束+EWM-top30",
    "CSI800股票池+EWM halflife=4月+逆波动率+相关性惩罚(无行业约束, 让因子动量自由选择行业)",
)

Csi800EwmK20 = _make_consensus_cls(
    "FMT_CSI800_K20", "CSI800+20因子+EWM-top30",
    "CSI800股票池+20因子(更分散)+EWM halflife=4月+逆波动率+相关性惩罚+收益率上限",
)

Csi800EwmEntry10 = _make_consensus_cls(
    "FMT_CSI800_E10", "CSI800+紧凑进入+EWM-top30",
    "CSI800股票池+entry-rank=10+EWM halflife=4月+逆波动率+相关性惩罚+行业约束+收益率上限",
)

SectorNeutral = _make_consensus_cls(
    "FMT_SECNEUTRAL", "行业中性+EWM动量-top30",
    "按CSI300行业权重分配名额+行业内共识选股+EWM halflife=4+逆波动率+相关性惩罚+收益率上限",
)

MsigSecNeutral = _make_consensus_cls(
    "FMT_MSIG_SECN", "多信号+行业中性-top30",
    "5维信号等权复合+CSI300行业中性+EWM halflife=4+逆波动率+相关性惩罚+收益率上限",
)

# ── 第三批: hybrid + crash-protection + bmk-tilt 组合 ──

Hybrid15 = _make_consensus_cls(
    "FMT_HYBRID_15", "混合池15+15-top30",
    "CSI800锚定15只+全市场alpha15只+EWM4+逆波动率+相关性惩罚+行业cap5+收益率上限",
)
Hybrid20 = _make_consensus_cls(
    "FMT_HYBRID_20", "混合池20+10-top30",
    "CSI800锚定20只+全市场alpha10只+EWM4+逆波动率+相关性惩罚+行业cap5+收益率上限",
)
Csi800Crash = _make_consensus_cls(
    "FMT_CSI800_CRASH", "CSI800+崩溃保护-top30",
    "CSI800+EWM4+逆波动率+相关性惩罚+行业cap5+收益率上限+动量崩溃保护",
)
Csi800BmkTilt = _make_consensus_cls(
    "FMT_CSI800_BMKT", "CSI800+基准偏向-top30",
    "CSI800+EWM4+逆波动率+相关性惩罚+行业cap5+收益率上限+CSI300成分加成30%",
)
Csi800CrashBmk = _make_consensus_cls(
    "FMT_CSI800_CB", "CSI800+崩溃+基准-top30",
    "CSI800+EWM4+逆波动率+相关性惩罚+行业cap5+收益率上限+崩溃保护+CSI300加成30%",
)
EwmCrash = _make_consensus_cls(
    "FMT_EWM_CRASH", "全市场+崩溃保护-top30",
    "全市场+EWM4+逆波动率+相关性惩罚+行业cap5+收益率上限+动量崩溃保护",
)
EwmBmkTilt = _make_consensus_cls(
    "FMT_EWM_BMKT", "全市场+基准偏向-top30",
    "全市场+EWM4+逆波动率+相关性惩罚+行业cap5+收益率上限+CSI300成分加成30%",
)

# ── 第四批: benchmark-relative factor momentum ──

BmkExcess930 = _make_consensus_cls(
    "FMT_BMKEX_930", "基准超额动量(930950)-top30",
    "因子收益扣除930950基金指数+EWM4+逆波动率+相关性惩罚+行业cap5+收益率上限",
)
BmkExcess300 = _make_consensus_cls(
    "FMT_BMKEX_300", "基准超额动量(CSI300)-top30",
    "因子收益扣除CSI300指数+EWM4+逆波动率+相关性惩罚+行业cap5+收益率上限",
)
BmkEx930Crash = _make_consensus_cls(
    "FMT_BMKEX_CR", "基准超额+崩溃保护-top30",
    "因子收益扣除930950+EWM4+逆波动率+相关性惩罚+行业cap5+收益率上限+崩溃保护",
)
BmkEx930BmkTilt = _make_consensus_cls(
    "FMT_BMKEX_BT", "基准超额+成分加成-top30",
    "因子收益扣除930950+EWM4+逆波动率+相关性惩罚+行业cap5+收益率上限+CSI300加成30%",
)

# ── r4 独立类: ConsensusStrategy (FMT_CONSENSUS_K10_N30_LB12) ──

class ConsensusStrategy(StrategyBase):
    strategy_code = "FMT_CONSENSUS_K10_N30_LB12"
    strategy_name = "全因子共识动量-全市场top30"
    author = "panyue"
    version = "1.0.0"
    category = "rotation"
    market = "CN_STOCK"
    frequency = "1d"
    description = (
        "全量因子池(283+)月度动量共识选股: "
        "12m Sharpe动量选top10因子, 因子rank加权聚合选top30股等权, 缓冲带降换手"
    )
    origin = "self_research"
    tags = {"horizon": "M", "asset": "stock", "turnover": "medium",
            "universe": "all", "pool": "all_factors", "momentum": "12m_sharpe"}
    benchmark_code = "000300.SH"
    benchmark_field = "ricequant_cn_eq_index_quote_1d_close"
    benchmark_name = "沪深300"

    def prepare(self, context: dict) -> None:
        spec = context.get("spec_params") or {}
        start = pd.Timestamp(spec.get("start_date", "2015-01-01"))
        end = pd.Timestamp(spec.get("end_date", "2026-06-11"))

        tdf = pd.read_parquet(_find_targets(self.strategy_code))
        tdf["exec_date"] = pd.to_datetime(tdf["exec_date"])
        tdf = tdf[(tdf["exec_date"] >= start) & (tdf["exec_date"] <= end)]
        if tdf.empty:
            raise ValueError(
                f"{self.strategy_code} 在 {start.date()}~{end.date()} 内无调仓事件")

        self._target_map: dict[pd.Timestamp, dict[str, float]] = {
            pd.Timestamp(d).normalize(): dict(zip(g["obid"], g["weight"]))
            for d, g in tdf.groupby("exec_date")
        }
        self._universe_obids = sorted(tdf["obid"].unique())

    def init(self, context) -> None:
        context.last_rebalance_date = None

    def handle_bar(self, context, bar_dict) -> None:
        trade_date = pd.Timestamp(context.now).normalize()
        targets = self._target_map.get(trade_date)
        if targets is None or context.last_rebalance_date == trade_date:
            return
        context.last_rebalance_date = trade_date

        tradable = set(self.filter_tradable(list(targets)))
        valid = {
            obid: w for obid, w in targets.items()
            if obid in tradable and self._has_valid_price(obid, bar_dict)
        }
        if not valid:
            return

        for obid in set(context.portfolio.positions.keys()) - set(valid):
            if self._has_valid_price(obid, bar_dict):
                order_target_percent(obid, 0.0)
        for obid, w in valid.items():
            order_target_percent(obid, w)

    @staticmethod
    def _has_valid_price(obid: str, bar_dict) -> bool:
        bar = bar_dict[obid]
        price = getattr(bar, "close", np.nan)
        return pd.notna(price) and float(price) > 0.0


# ═══════════════════════════════════════════════════════════════════════
#  r4 end
# ═══════════════════════════════════════════════════════════════════════


# ══════════════════════════════════════════════════════════════════════
#  r6: CSI300 IC-based 共识回测 (15 CONFIGS_CORE_IC)
#  宇宙: CSI300
#  基准: 沪深300
#  引擎: _consensus_engine.py → targets/{name}.parquet
#  产物: rounds/r6/strategies/<code>/
# ══════════════════════════════════════════════════════════════════════

# IC均值选因子 (CSI300)
R6_IC_K25 = _make_consensus_cls(
    "R6_IC_K25_LB12", "CSI300 IC均值Top25因子共识-top30",
    "CSI300+IC均值12月回看+Top25因子+等权共识+Top30股+月度调仓",
    round_id="r6", target_code="IC_K25_LB12", universe_tag="csi300",
)
R6_IC_K30 = _make_consensus_cls(
    "R6_IC_K30_LB12", "CSI300 IC均值Top30因子共识-top30",
    "CSI300+IC均值12月回看+Top30因子+等权共识+Top30股+月度调仓",
    round_id="r6", target_code="IC_K30_LB12", universe_tag="csi300",
)
R6_IC_K40 = _make_consensus_cls(
    "R6_IC_K40_LB12", "CSI300 IC均值Top40因子共识-top30",
    "CSI300+IC均值12月回看+Top40因子+等权共识+Top30股+月度调仓",
    round_id="r6", target_code="IC_K40_LB12", universe_tag="csi300",
)
R6_IC_K50 = _make_consensus_cls(
    "R6_IC_K50_LB12", "CSI300 IC均值Top50因子共识-top30",
    "CSI300+IC均值12月回看+Top50因子+等权共识+Top30股+月度调仓",
    round_id="r6", target_code="IC_K50_LB12", universe_tag="csi300",
)
R6_IC_K2 = _make_consensus_cls(
    "R6_IC_K2_LB12", "CSI300 IC均值Top2因子共识-top30",
    "CSI300+IC均值12月回看+仅Top2因子+等权共识+Top30股+月度调仓",
    round_id="r6", target_code="IC_K2_LB12", universe_tag="csi300",
)
R6_IC_K3 = _make_consensus_cls(
    "R6_IC_K3_LB12", "CSI300 IC均值Top3因子共识-top30",
    "CSI300+IC均值12月回看+Top3因子+等权共识+Top30股+月度调仓",
    round_id="r6", target_code="IC_K3_LB12", universe_tag="csi300",
)

# ICIR选因子 (CSI300)
R6_ICIR_K25 = _make_consensus_cls(
    "R6_ICIR_K25_LB12", "CSI300 ICIR Top25因子共识-top30",
    "CSI300+ICIR(IC均值/标准差)12月回看+Top25因子+等权共识+Top30股+月度调仓",
    round_id="r6", target_code="ICIR_K25_LB12", universe_tag="csi300",
)
R6_ICIR_K30 = _make_consensus_cls(
    "R6_ICIR_K30_LB12", "CSI300 ICIR Top30因子共识-top30",
    "CSI300+ICIR12月回看+Top30因子+等权共识+Top30股+月度调仓",
    round_id="r6", target_code="ICIR_K30_LB12", universe_tag="csi300",
)
R6_ICIR_K40 = _make_consensus_cls(
    "R6_ICIR_K40_LB12", "CSI300 ICIR Top40因子共识-top30",
    "CSI300+ICIR12月回看+Top40因子+等权共识+Top30股+月度调仓",
    round_id="r6", target_code="ICIR_K40_LB12", universe_tag="csi300",
)
R6_ICIR_K50 = _make_consensus_cls(
    "R6_ICIR_K50_LB12", "CSI300 ICIR Top50因子共识-top30",
    "CSI300+ICIR12月回看+Top50因子+等权共识+Top30股+月度调仓",
    round_id="r6", target_code="ICIR_K50_LB12", universe_tag="csi300",
)
R6_ICIR_K2 = _make_consensus_cls(
    "R6_ICIR_K2_LB12", "CSI300 ICIR Top2因子共识-top30",
    "CSI300+ICIR12月回看+仅Top2因子+等权共识+Top30股+月度调仓",
    round_id="r6", target_code="ICIR_K2_LB12", universe_tag="csi300",
)
R6_ICIR_K3 = _make_consensus_cls(
    "R6_ICIR_K3_LB12", "CSI300 ICIR Top3因子共识-top30",
    "CSI300+ICIR12月回看+Top3因子+等权共识+Top30股+月度调仓",
    round_id="r6", target_code="ICIR_K3_LB12", universe_tag="csi300",
)
R6_ICIR_K5 = _make_consensus_cls(
    "R6_ICIR_K5_LB12", "CSI300 ICIR Top5因子共识-top30",
    "CSI300+ICIR12月回看+Top5因子+等权共识+Top30股+月度调仓",
    round_id="r6", target_code="ICIR_K5_LB12", universe_tag="csi300",
)

# 复合评分 (CSI300)
R6_COMP_WGT = _make_consensus_cls(
    "R6_COMP_K30_WGT", "CSI300 复合评分+加权共识-top30",
    "CSI300+EWM_Sharpe×0.7+cum_return×0.3+Top30因子+加权共识+Top30股+月度调仓",
    round_id="r6", target_code="COMP_K30_WGT", universe_tag="csi300",
)
R6_COMP_DIR = _make_consensus_cls(
    "R6_COMP_K30_DIR_v2", "CSI300 复合评分+方向过滤-top30",
    "CSI300+EWM_Sharpe×0.7+cum_return×0.3+方向过滤+Top30因子+等权共识+Top30股+月度调仓",
    round_id="r6", target_code="COMP_K30_DIR_v2", universe_tag="csi300",
)

# ═══════════════════════════════════════════════════════════════════════
#  r6 end
# ═══════════════════════════════════════════════════════════════════════


# ══════════════════════════════════════════════════════════════════════
#  r7: CSI800 IC-based 共识回测 (15 CONFIGS_CORE_IC)
#  宇宙: CSI800
#  基准: 中证800
#  引擎: _consensus_engine.py → targets/{name}.parquet
#  产物: rounds/r7/strategies/<code>/
# ══════════════════════════════════════════════════════════════════════

_R7_BMK = ("000906.XSHG", "中证800")

# IC均值选因子 (CSI800)
R7_IC_K25 = _make_consensus_cls(
    "R7_IC_K25_LB12", "CSI800 IC均值Top25因子共识-top30",
    "CSI800+IC均值12月回看+Top25因子+等权共识+Top30股+月度调仓",
    round_id="r7", target_code="IC_K25_LB12", benchmark=_R7_BMK, universe_tag="csi800",
)
R7_IC_K30 = _make_consensus_cls(
    "R7_IC_K30_LB12", "CSI800 IC均值Top30因子共识-top30",
    "CSI800+IC均值12月回看+Top30因子+等权共识+Top30股+月度调仓",
    round_id="r7", target_code="IC_K30_LB12", benchmark=_R7_BMK, universe_tag="csi800",
)
R7_IC_K40 = _make_consensus_cls(
    "R7_IC_K40_LB12", "CSI800 IC均值Top40因子共识-top30",
    "CSI800+IC均值12月回看+Top40因子+等权共识+Top30股+月度调仓",
    round_id="r7", target_code="IC_K40_LB12", benchmark=_R7_BMK, universe_tag="csi800",
)
R7_IC_K50 = _make_consensus_cls(
    "R7_IC_K50_LB12", "CSI800 IC均值Top50因子共识-top30",
    "CSI800+IC均值12月回看+Top50因子+等权共识+Top30股+月度调仓",
    round_id="r7", target_code="IC_K50_LB12", benchmark=_R7_BMK, universe_tag="csi800",
)
R7_IC_K2 = _make_consensus_cls(
    "R7_IC_K2_LB12", "CSI800 IC均值Top2因子共识-top30",
    "CSI800+IC均值12月回看+仅Top2因子+等权共识+Top30股+月度调仓",
    round_id="r7", target_code="IC_K2_LB12", benchmark=_R7_BMK, universe_tag="csi800",
)
R7_IC_K3 = _make_consensus_cls(
    "R7_IC_K3_LB12", "CSI800 IC均值Top3因子共识-top30",
    "CSI800+IC均值12月回看+Top3因子+等权共识+Top30股+月度调仓",
    round_id="r7", target_code="IC_K3_LB12", benchmark=_R7_BMK, universe_tag="csi800",
)

# ICIR选因子 (CSI800)
R7_ICIR_K25 = _make_consensus_cls(
    "R7_ICIR_K25_LB12", "CSI800 ICIR Top25因子共识-top30",
    "CSI800+ICIR12月回看+Top25因子+等权共识+Top30股+月度调仓",
    round_id="r7", target_code="ICIR_K25_LB12", benchmark=_R7_BMK, universe_tag="csi800",
)
R7_ICIR_K30 = _make_consensus_cls(
    "R7_ICIR_K30_LB12", "CSI800 ICIR Top30因子共识-top30",
    "CSI800+ICIR12月回看+Top30因子+等权共识+Top30股+月度调仓",
    round_id="r7", target_code="ICIR_K30_LB12", benchmark=_R7_BMK, universe_tag="csi800",
)
R7_ICIR_K40 = _make_consensus_cls(
    "R7_ICIR_K40_LB12", "CSI800 ICIR Top40因子共识-top30",
    "CSI800+ICIR12月回看+Top40因子+等权共识+Top30股+月度调仓",
    round_id="r7", target_code="ICIR_K40_LB12", benchmark=_R7_BMK, universe_tag="csi800",
)
R7_ICIR_K50 = _make_consensus_cls(
    "R7_ICIR_K50_LB12", "CSI800 ICIR Top50因子共识-top30",
    "CSI800+ICIR12月回看+Top50因子+等权共识+Top30股+月度调仓",
    round_id="r7", target_code="ICIR_K50_LB12", benchmark=_R7_BMK, universe_tag="csi800",
)
R7_ICIR_K2 = _make_consensus_cls(
    "R7_ICIR_K2_LB12", "CSI800 ICIR Top2因子共识-top30",
    "CSI800+ICIR12月回看+仅Top2因子+等权共识+Top30股+月度调仓",
    round_id="r7", target_code="ICIR_K2_LB12", benchmark=_R7_BMK, universe_tag="csi800",
)
R7_ICIR_K3 = _make_consensus_cls(
    "R7_ICIR_K3_LB12", "CSI800 ICIR Top3因子共识-top30",
    "CSI800+ICIR12月回看+Top3因子+等权共识+Top30股+月度调仓",
    round_id="r7", target_code="ICIR_K3_LB12", benchmark=_R7_BMK, universe_tag="csi800",
)
R7_ICIR_K5 = _make_consensus_cls(
    "R7_ICIR_K5_LB12", "CSI800 ICIR Top5因子共识-top30",
    "CSI800+ICIR12月回看+Top5因子+等权共识+Top30股+月度调仓",
    round_id="r7", target_code="ICIR_K5_LB12", benchmark=_R7_BMK, universe_tag="csi800",
)

# 复合评分 (CSI800)
R7_COMP_WGT = _make_consensus_cls(
    "R7_COMP_K30_WGT", "CSI800 复合评分+加权共识-top30",
    "CSI800+EWM_Sharpe×0.7+cum_return×0.3+Top30因子+加权共识+Top30股+月度调仓",
    round_id="r7", target_code="COMP_K30_WGT", benchmark=_R7_BMK, universe_tag="csi800",
)
R7_COMP_DIR = _make_consensus_cls(
    "R7_COMP_K30_DIR_v2", "CSI800 复合评分+方向过滤-top30",
    "CSI800+EWM_Sharpe×0.7+cum_return×0.3+方向过滤+Top30因子+等权共识+Top30股+月度调仓",
    round_id="r7", target_code="COMP_K30_DIR_v2", benchmark=_R7_BMK, universe_tag="csi800",
)

# ═══════════════════════════════════════════════════════════════════════
#  r7 end
# ═══════════════════════════════════════════════════════════════════════


# ══════════════════════════════════════════════════════════════════════
#  r8: CSI300 All-in-one Factor Momentum (严格反前视)
#  宇宙: CSI300     基准: 沪深300
#  核心变化: 不再 pre-compute targets, 全部 IC/scoring/selection 在
#           StrategyBase 内完成, handle_bar 控制时间边界
#  产物: rounds/r8/strategies/<code>/
# ══════════════════════════════════════════════════════════════════════

import json as _json

_R8_PANEL_DIR = _STRATEGY_DIR / "rounds" / "r8" / "results" / "panel"
_R8_WEEKLY_DIR = _STRATEGY_DIR / "rounds" / "r8" / "results" / "panel_weekly"
_R8_PROJECT = _STRATEGY_DIR.parents[3]
# round-aware caches: keyed by panel_round ("r8"/"r9"/...) so r8 and r9 (which
# reuse identical fkeys like other/internal_ai_scores_v4_public but back them
# with DIFFERENT data — internal vs remote source) never collide.
_r8_cache: dict[str, dict] = {}
_r8_ic_cache: dict[str, dict[str, dict[int, float]]] = {}
_r8_fret_cache: dict[str, dict[str, dict[int, float]]] = {}
_r8_mono_cache: dict[str, dict[str, dict[int, float]]] = {}
# W9 weekly fine-tune: lazy per-factor weekly panel cache (memory-bounded —
# only frozen factors actually used get loaded). Keyed by "<round>::<fkey>".
_r8_weekly_panel_cache: dict[str, "pd.DataFrame"] = {}


def _panel_dirs(panel_round: str = "r8"):
    """(monthly panel dir, weekly panel dir) for a research round."""
    base = _STRATEGY_DIR / "rounds" / panel_round / "results"
    return base / "panel", base / "panel_weekly"


def _get_weekly_factor(fkey: str, panel_round: str = "r8"):
    """Lazy-load a single factor's weekly cross-section panel (cached, per round)."""
    ck = f"{panel_round}::{fkey}"
    if ck in _r8_weekly_panel_cache:
        return _r8_weekly_panel_cache[ck]
    _, weekly_dir = _panel_dirs(panel_round)
    path = weekly_dir / "factors" / (fkey.replace("/", "__") + ".parquet")
    df = pd.read_parquet(path) if path.exists() else None
    _r8_weekly_panel_cache[ck] = df
    return df


# W10 daily fine-tune: lazy per-factor DAILY cross-section, read straight from
# the source standard score.parquet (already daily) and restricted to the
# CSI300-ever universe to bound memory (~14MB/factor vs ~104MB unrestricted).
_R8_RESULT_DIR = _R8_PROJECT / ".data" / "factor" / "result"
_r8_daily_panel_cache: dict[str, "pd.DataFrame"] = {}

# r9 replacement map: slot key (without "other/" prefix) → actual source factor
_R9_DAILY_REPLACE: dict[str, str] = {
    "internal_ai_scores_v0_hy_public": "remote_hy_scores_v0",
    "internal_ai_scores_v2_hy_public": "remote_hy_scores_v2",
    "internal_ai_scores_v3_hy_public": "remote_hy_scores_v3",
    "internal_ai_scores_v4_public": "remote_hy_scores_v4",
    "internal_ai_scores_v4_hy_public": "remote_hy_scores_v4",
    "internal_ai_scores_v4_style_public": "remote_hy_scores_v4_style",
    "internal_ai_scores_v4_style_hy_public": "remote_hy_scores_v4_style",
    "internal_ai_factorgcl_public": "remote_df_factorgcl",
    "internal_ai_factorvae_public": "remote_df_factorvae",
    "internal_ai_factorvae_new_public": "remote_df_factorvae_new",
    "internal_ai_hist_public": "remote_df_hist",
    "internal_ai_tra_public": "remote_df_tra",
}


def _get_daily_factor(fkey: str, universe: "set | None" = None,
                      panel_round: str = "r8"):
    """Lazy-load a factor's daily cross-section from source score.parquet.
    For r9, resolves replacement mapping (12 slots → remote sources)."""
    ck = f"{panel_round}::{fkey}"
    if ck in _r8_daily_panel_cache:
        return _r8_daily_panel_cache[ck]
    resolved = fkey
    if panel_round == "r9":
        slug = fkey.rsplit("/", 1)[-1] if "/" in fkey else fkey
        if slug in _R9_DAILY_REPLACE:
            resolved = fkey.rsplit("/", 1)[0] + "/" + _R9_DAILY_REPLACE[slug]
    path = _R8_RESULT_DIR / resolved / "score.parquet"
    if not path.exists():
        _r8_daily_panel_cache[ck] = None
        return None
    df = pd.read_parquet(path)
    if isinstance(df.index, pd.MultiIndex):
        df = df.droplevel(0)
    df.index = pd.DatetimeIndex(df.index)
    if universe:
        cols = [c for c in df.columns if c in universe]
        df = df[cols]
    _r8_daily_panel_cache[ck] = df.astype(np.float32)
    return _r8_daily_panel_cache[ck]


def active_factors_at(date, factor_dates: dict, calendar, threshold_days: int) -> set:
    """[r15] PIT 活跃因子: 在 date 时点滞后 ≤ threshold_days 交易日的因子集。

    滞后 = calendar 中 (该因子 ≤date 最新 score 日, date] 的交易日数。仅用 ≤date 的
    因子日期 → 无 look-ahead: 历史任一调仓时点只见当时新鲜的因子, 某因子"现在"掉队
    不改变它在历史活跃时点的参与。对齐 standalone factor_momentum_r12.active_factors_at。"""
    date_pos = int(calendar.searchsorted(date, side="right"))
    active: set = set()
    for fkey, dates in factor_dates.items():
        prior = dates[dates <= date]
        if len(prior) == 0:
            continue
        last_pos = int(calendar.searchsorted(prior[-1], side="right"))
        if date_pos - last_pos <= threshold_days:
            active.add(fkey)
    return active


def _load_r8_shared(panel_round: str = "r8", universe: str = "csi300") -> dict:
    """Load heavy data once per (round, universe), cache at module level.

    universe: 'csi300' (000300 成分) / 'csi800' (000300 ∪ 000905 成分, r9 SPEC 口径)。
    panel (因子 score) 与 IC 全市场口径, universe 无关 → 仅 membership/benchmark 随 universe 变。"""
    _ck = f"{panel_round}::{universe}"
    if _ck in _r8_cache:
        return _r8_cache[_ck]

    _panel_root, _weekly_root = _panel_dirs(panel_round)
    panel_dir = _panel_root / "factors"
    meta = _json.load(open(_panel_root / "factor_list.json"))
    factor_keys: list[str] = meta["factors"]

    print(f"[{panel_round}] loading {len(factor_keys)} factor panels ...")
    factor_panel = {}
    for fkey in factor_keys:
        fname = fkey.replace("/", "__") + ".parquet"
        factor_panel[fkey] = pd.read_parquet(panel_dir / fname)

    sample = next(iter(factor_panel.values()))
    month_ends = sample.index

    # [r15] 每因子日频 score 日期序列 (供 active_factors_at PIT staleness 判定)。
    # 只读 index 不读数据列, 与 _build_r9_panel/_get_daily_factor 同口径 (droplevel(0)
    # → biz_date), 与 month_ends/calendar 对齐。R12 基线 (stale_threshold_days=None) 不消费。
    factor_dates: dict = {}
    for fkey in factor_keys:
        resolved = fkey
        if panel_round == "r9":
            slug = fkey.rsplit("/", 1)[-1] if "/" in fkey else fkey
            if slug in _R9_DAILY_REPLACE:
                resolved = fkey.rsplit("/", 1)[0] + "/" + _R9_DAILY_REPLACE[slug]
        spath = _R8_RESULT_DIR / resolved / "score.parquet"
        if not spath.exists():
            continue
        try:
            sidx = pd.read_parquet(spath, columns=[]).index
            if isinstance(sidx, pd.MultiIndex):
                sidx = sidx.droplevel(0)
            factor_dates[fkey] = pd.DatetimeIndex(sidx).sort_values()
        except Exception as e:
            print(f"[{panel_round}] WARN: factor_dates load failed for {fkey} ({e})")

    def _col_to_obid(c: str) -> str:
        return c.replace(".SZ", ".XSHE").replace(".SH", ".XSHG")

    close_path = _R8_PROJECT / ".data/matrix/ricequant_cn_eq_stock_quote_1d_close_adj.parquet"
    close = pd.read_parquet(close_path)
    if isinstance(close.index, pd.MultiIndex):
        close = close.droplevel(0)
    close.columns = [_col_to_obid(c) for c in close.columns]
    close_me = close.reindex(month_ends).dropna(how="all")
    monthly_returns = close_me.pct_change()

    # universe membership 定义:
    #   csi300 = 000300; csi800 = 000300 ∪ 000905; csi1800 = 000905 ∪ 000852 (中证500∪中证1000);
    #   allA    = 全市场 all_market member。bench: 宽基用 000985 中证全指。
    _base_mx = _R8_PROJECT / ".data/matrix"

    def _read_member(name: str):
        if name == "all_market":
            fname = "ricequant_cn_eq_stock_universe_1d_all_market_member.parquet"
        else:
            fname = f"ricequant_cn_eq_stock_universe_1d_index_{name}_xshg_member.parquet"
        m = pd.read_parquet(_base_mx / fname)
        if isinstance(m.index, pd.MultiIndex):
            m = m.droplevel(0)
        m.columns = [_col_to_obid(c) for c in m.columns]
        return m

    _UNIVERSE_DEF = {
        "csi300":  (["000300"], "000300.SH"),
        "csi800":  (["000300", "000905"], "000906.SH"),
        "csi1800": (["000905", "000852"], "000985.SH"),   # 中证500 ∪ 中证1000 (中小盘)
        "allA":    (["all_market"], "000985.SH"),
    }
    _names, bench_code = _UNIVERSE_DEF.get(universe, (["000300"], "000300.SH"))
    if len(_names) == 1:
        member = _read_member(_names[0])
    else:
        _ms = [_read_member(n) for n in _names]
        _cols = _ms[0].columns
        _idx = _ms[0].index
        for _m in _ms[1:]:
            _cols = _cols.union(_m.columns)
            _idx = _idx.union(_m.index)
        _acc = None
        for _m in _ms:
            _r = _m.reindex(index=_idx, columns=_cols).fillna(0.0)
            _acc = _r if _acc is None else _acc + _r
        member = (_acc > 0).astype(float)
    membership = member.reindex(month_ends, method="ffill")

    all_members: set[str] = set()
    for d in month_ends:
        if d in membership.index:
            row = membership.loc[d]
            all_members.update(row[row == 1.0].index)

    # Benchmark monthly returns for W8 regime_gate (zero new data; unused by r12 blend).
    bench_returns = None
    try:
        idx_path = _R8_PROJECT / ".data/matrix/ricequant_cn_eq_index_quote_1d_close.parquet"
        idx = pd.read_parquet(idx_path, columns=[bench_code])
        if isinstance(idx.index, pd.MultiIndex):
            idx = idx.droplevel(0)
        idx.index = pd.DatetimeIndex(idx.index)
        bench_me = idx[bench_code].reindex(month_ends, method="ffill")
        bench_returns = bench_me.pct_change()
    except Exception as e:
        print(f"[r8] WARN: bench returns load failed ({e}); regime_gate disabled")

    # ST matrix for filtering (date × secucode, 1.0 = ST)
    st_matrix = None
    try:
        st_path = _R8_PROJECT / ".data/matrix/ricequant_cn_cs_st.parquet"
        _st = pd.read_parquet(st_path)
        if isinstance(_st.index, pd.MultiIndex):
            _st = _st.droplevel(0)
        _st.index = pd.DatetimeIndex(_st.index)
        _st.columns = [_col_to_obid(c) for c in _st.columns]
        st_matrix = _st
        print(f"[{panel_round}] ST matrix loaded: {_st.shape}")
    except Exception as e:
        print(f"[{panel_round}] WARN: ST matrix load failed ({e}); ST filter disabled")

    # Weekly panel metadata for W9 weekly fine-tune (factors lazy-loaded on use).
    week_ends = None
    membership_weekly = None
    weekly_factor_set: set = set()
    try:
        wmeta_path = _weekly_root / "factor_list.json"
        if wmeta_path.exists():
            wmeta = _json.load(open(wmeta_path))
            weekly_factor_set = set(wmeta["factors"])
            sample_key = wmeta["factors"][0].replace("/", "__")
            sample_w = pd.read_parquet(_weekly_root / "factors" / f"{sample_key}.parquet")
            week_ends = pd.DatetimeIndex(sample_w.index)
            membership_weekly = member.reindex(week_ends, method="ffill")
    except Exception as e:
        print(f"[{panel_round}] WARN: weekly panel load failed ({e}); weekly_adjust disabled")

    print(f"[{panel_round}::{universe}] loaded: {len(factor_keys)} factors, {len(month_ends)} months, "
          f"{len(all_members)} unique {universe} members"
          + (f", {len(week_ends)} weeks" if week_ends is not None else ""))

    _r8_cache[_ck] = {
        "factor_panel": factor_panel,
        "factor_keys": factor_keys,
        "month_ends": month_ends,
        "monthly_returns": monthly_returns,
        "membership": membership,
        "all_members": sorted(all_members),
        "bench_returns": bench_returns,
        "week_ends": week_ends,
        "membership_weekly": membership_weekly,
        "weekly_factor_set": weekly_factor_set,
        "close": close,
        "st_matrix": st_matrix,
        "factor_dates": factor_dates,
    }
    return _r8_cache[_ck]


def _make_r8_cls(
    code: str,
    name: str,
    desc: str,
    *,
    scoring: str = "icir",
    k: int = 30,
    n: int = 30,
    lb: int = 12,
    ic_weighted: bool = False,
    ewm_hl: float = 4.0,
    min_icir: float = 0.3,
    score_weighted: bool = False,
    blend_alpha: float = 0.5,
    z_thresh: float = 1.5,
    min_hitrate: float = 0.6,
    trim_pct: float = 0.1,
    short_lb: int = 3,
    crowd_lambda: float = 0.5,
    crowd_vol_window: int = 6,
    reversal_window: int = 36,
    regime_theta: float = 1.0,
    k_strong: int = 10,
    beta_tilt_w: float = 0.0,
    base_scoring: str = "composite",
    cs_normalize: bool = False,
    dedup_corr: float = 0.0,
    weekly_adjust: bool = False,
    n_pct: float = 0.10,
    buffer_mult: float = 1.5,
    buffer_monthly: bool = False,
    daily_adjust: bool = False,
    daily_n_pct: float = 0.02,
    consensus_smooth: int = 0,
    universe_first: bool = False,
    ic_universe_first: bool = False,
    consensus_mode: str = "mkt_pct",
    universe: str = "csi300",
    panel_round: str = "r8",
    w_ic: float = 0.0,
    w_sharpe: float = 0.0,
    w_calmar: float = 0.0,
    w_mono: float = 0.0,
    stale_threshold_days: "int | None" = None,
):
    """Factory: r8 all-in-one factor momentum strategy.

    Anti-lookahead guarantee:
        IC[t] = corr(score[t], ret[t→t+1]).
        At rebalance T, scoring window = [T-lb, T-1].
        IC[T-1] uses ret[T-1→T] which is known at T.  ✓
        IC[T] uses ret[T→T+1] which is NOT known at T. ✗ → excluded.

    Scoring methods:
        ic_mean   — mean(IC) over lookback
        icir      — mean(IC) / std(IC)
        ewm_ic    — EWM-weighted mean(IC)
        ewm_icir  — EWM mean / EWM std
        composite — 0.4*ICIR + 0.3*EWM_Sharpe + 0.3*scaled_IC_mean
        adaptive  — all factors with ICIR > threshold (dynamic K)
        ret_sharpe — factor long-short return Sharpe (risk-return characteristic)
        blend     — alpha*ICIR + (1-alpha)*ret_sharpe (IC + return fusion)

    W6 trend & multi-metric methods:
        ic_slope    — OLS slope of IC time series (trend of factor predictability)
        ic_tstat    — t-statistic of IC slope (significance-weighted trend)
        slope_comp  — z(ICIR) + z(slope_tstat) fusion (level + trend)
        multi_z     — z-score ensemble of IC_mean, ICIR, EWM_IC, slope
        ic_momentum — short-term(3m) / long-term(lb) IC mean ratio (crossover)
        mdd_adj     — ICIR / (1 + |factor return MDD|) (drawdown penalty)

    W7 sharpness & concentration methods:
        z_threshold — ICIR z-score across factors; only factors with z > z_thresh (dynamic K)
        dual_mom    — geometric mean of short(3m) and long(lb) ICIR; both must be positive
        hitrate     — IC hit rate (% IC>0) × ICIR; only factors with hitrate > min_hitrate
        robust_icir — trimmed ICIR: remove top/bottom trim_pct of IC values for robustness
    """
    _scoring = scoring
    _k = k
    _n = n
    _lb = lb
    _ic_weighted = ic_weighted
    _ewm_hl = ewm_hl
    _min_icir = min_icir
    _score_weighted = score_weighted
    _blend_alpha = blend_alpha
    _z_thresh = z_thresh
    _min_hitrate = min_hitrate
    _trim_pct = trim_pct
    _short_lb = short_lb
    _crowd_lambda = crowd_lambda
    _crowd_vol_window = crowd_vol_window
    _reversal_window = reversal_window
    _regime_theta = regime_theta
    _k_strong = k_strong
    _beta_tilt_w = beta_tilt_w
    _base_scoring = base_scoring
    _cs_normalize = cs_normalize
    _dedup_corr = dedup_corr
    _weekly_adjust = weekly_adjust
    _n_pct = n_pct
    _buffer_mult = buffer_mult
    _buffer_monthly = buffer_monthly
    _daily_adjust = daily_adjust
    _daily_n_pct = daily_n_pct
    _consensus_smooth = consensus_smooth
    # 两条正交轴: A=IC/fret 是否池内算; B=共识标准化口径.
    # universe_first 为向后兼容别名 (= A 池内 + B 池内 zscore).
    _ic_uni = ic_universe_first or universe_first
    _consensus_mode = "pool_zscore" if universe_first else consensus_mode
    _panel_round = panel_round
    _universe_region = universe
    _w_ic = w_ic
    _w_sharpe = w_sharpe
    _w_calmar = w_calmar
    _w_mono = w_mono
    _stale_threshold_days = stale_threshold_days
    # benchmark 随 universe (宽基用 000985 中证全指)
    _bmk = {"csi300":  ("000300.SH", "沪深300"),
            "csi800":  ("000906.SH", "中证800"),
            "csi1800": ("000985.SH", "中证1800"),
            "allA":    ("000985.SH", "全A")}.get(universe, ("000300.SH", "沪深300"))

    class _Cls(StrategyBase):
        strategy_code = code
        strategy_name = name
        author = "panyue"
        version = "1.0.0"
        category = "rotation"
        market = "CN_STOCK"
        frequency = "1d"
        description = desc
        origin = "self_research"
        tags = {
            "round": "r8", "scoring": _scoring, "k": str(_k),
            "universe": _universe_region, "horizon": "M",
        }
        benchmark_code = _bmk[0]
        benchmark_field = "ricequant_cn_eq_index_quote_1d_close"
        benchmark_name = _bmk[1]
        _factor_log: list = []

        # ── prepare ──────────────────────────────────────────────
        def prepare(self, context: dict) -> None:
            data = _load_r8_shared(_panel_round, _universe_region)
            self._fp = data["factor_panel"]
            self._fkeys = data["factor_keys"]
            self._me = data["month_ends"]
            self._mr = data["monthly_returns"]
            self._mem = data["membership"]
            self._universe_obids = data["all_members"]
            self._bench = data.get("bench_returns")  # W8 regime_gate
            self._regime_strong = False
            self._close = data.get("close")
            self._st = data.get("st_matrix")
            # [r15] PIT staleness 数据: 因子日频日期序列 + 日频交易日历 (close.index)
            self._factor_dates = data.get("factor_dates") or {}
            self._calendar = self._close.index if self._close is not None else None

            spec = context.get("spec_params") or {}
            start = pd.Timestamp(spec.get("start_date", "2015-02-01"))
            end = pd.Timestamp(spec.get("end_date", "2026-06-11"))

            rebal = self._me[(self._me >= start) & (self._me <= end)]
            self._rebal_set = set(rebal.normalize())
            self._me_idx = {d.normalize(): i for i, d in enumerate(self._me)}
            # r10 A 轴: 池内口径的 IC/fret 与全市场口径不可混用, cache 命名空间
            # 按 _ic_uni 隔离 (否则先跑的全市场 IC 会污染池内版本).
            _cache_ns = f"{_panel_round}::icuni" if _ic_uni else _panel_round
            self._ic_cache = _r8_ic_cache.setdefault(_cache_ns, {})
            self._fret_cache = _r8_fret_cache.setdefault(_cache_ns, {})
            self._mono_cache = _r8_mono_cache.setdefault(_cache_ns, {})

            # W9 weekly fine-tune state (only when weekly_adjust=True)
            self._frozen_factors: dict[str, float] = {}
            self._cur_holdings: set[str] = set()
            self._week_set: set = set()
            # T+1 close execution: orders decided on signal bar T are deferred
            # and filled at T+1's close (current_bar). Realistic vs same-bar close.
            self._pending_target: "dict | None" = None   # monthly full rebalance
            self._pending_swap: "tuple | None" = None     # weekly incremental swap
            self._consensus_prev: "pd.Series | None" = None  # EMA smoothing state
            self._ema_last_date = None
            if _weekly_adjust:
                we = data.get("week_ends")
                self._mem_weekly = data.get("membership_weekly")
                if we is not None:
                    wk = we[(we >= start) & (we <= end)]
                    # weekly set = week-ends that are NOT month-ends (avoid double trigger)
                    self._week_set = set(wk.normalize()) - self._rebal_set

        # ── init ─────────────────────────────────────────────────
        def init(self, context) -> None:
            context.last_rebal = None

        # ── universe membership at a date (r10 universe_first) ────
        def _universe_at(self, date, mode: str = "monthly"):
            """CSI300 obid set as-of `date` (PIT, ffill). None if unavailable."""
            mem = getattr(self, "_mem_weekly", None) if mode == "weekly" else self._mem
            if mem is None:
                return None
            if date in mem.index:
                row = mem.loc[date]
            else:
                earlier = mem.index[mem.index <= date]
                if len(earlier) == 0:
                    return None
                row = mem.loc[earlier[-1]]
            return set(row[row == 1.0].index)

        # ── IC computation (with caching) ────────────────────────
        def _compute_ic(self, fkey: str, tidx: int) -> float:
            """IC at month tidx = corr(rank(score[tidx]), rank(ret[tidx+1]))."""
            cache = self._ic_cache.setdefault(fkey, {})
            if tidx in cache:
                return cache[tidx]

            if tidx + 1 >= len(self._me):
                cache[tidx] = np.nan
                return np.nan

            date_t = self._me[tidx]
            date_t1 = self._me[tidx + 1]
            fp = self._fp[fkey]

            if date_t not in fp.index or date_t1 not in self._mr.index:
                cache[tidx] = np.nan
                return np.nan

            scores = fp.loc[date_t]
            rets = self._mr.loc[date_t1]

            valid = scores.dropna().index.intersection(rets.dropna().index)
            if _ic_uni:
                uni = self._universe_at(date_t)
                if uni:
                    valid = valid.intersection(uni)
            if len(valid) < 50:
                cache[tidx] = np.nan
                return np.nan

            ic = float(scores.loc[valid].rank().corr(rets.loc[valid].rank()))
            cache[tidx] = ic
            return ic

        # ── factor return computation (with caching) ─────────────
        def _compute_factor_return(self, fkey: str, tidx: int) -> float:
            """Long-short return at month tidx = mean(top20%_ret) - mean(bot20%_ret).

            Same anti-lookahead as IC: uses score[tidx] and ret[tidx+1].
            """
            cache = self._fret_cache.setdefault(fkey, {})
            if tidx in cache:
                return cache[tidx]

            if tidx + 1 >= len(self._me):
                cache[tidx] = np.nan
                return np.nan

            date_t = self._me[tidx]
            date_t1 = self._me[tidx + 1]
            fp = self._fp[fkey]

            if date_t not in fp.index or date_t1 not in self._mr.index:
                cache[tidx] = np.nan
                return np.nan

            scores = fp.loc[date_t].dropna()
            rets = self._mr.loc[date_t1]
            valid = scores.index.intersection(rets.dropna().index)
            if _ic_uni:
                uni = self._universe_at(date_t)
                if uni:
                    valid = valid.intersection(uni)
            if len(valid) < 50:
                cache[tidx] = np.nan
                return np.nan

            s = scores.loc[valid]
            r = rets.loc[valid]
            q80 = s.quantile(0.8)
            q20 = s.quantile(0.2)
            top_ret = float(r[s >= q80].mean())
            bot_ret = float(r[s <= q20].mean())
            fret = top_ret - bot_ret
            cache[tidx] = fret
            return fret

        # ── monotonicity computation (with caching) ──────────────
        def _compute_monotonicity(self, fkey: str, tidx: int) -> float:
            """Quintile return monotonicity at month tidx.

            Split stocks into 5 groups by factor score[tidx],
            compute each group's mean return[tidx+1],
            return Spearman rho between group rank and group mean return.
            """
            cache = self._mono_cache.setdefault(fkey, {})
            if tidx in cache:
                return cache[tidx]

            if tidx + 1 >= len(self._me):
                cache[tidx] = np.nan
                return np.nan

            date_t = self._me[tidx]
            date_t1 = self._me[tidx + 1]
            fp = self._fp[fkey]

            if date_t not in fp.index or date_t1 not in self._mr.index:
                cache[tidx] = np.nan
                return np.nan

            scores = fp.loc[date_t].dropna()
            rets = self._mr.loc[date_t1]
            valid = scores.index.intersection(rets.dropna().index)
            if _ic_uni:
                uni = self._universe_at(date_t)
                if uni:
                    valid = valid.intersection(uni)
            if len(valid) < 50:
                cache[tidx] = np.nan
                return np.nan

            s = scores.loc[valid]
            r = rets.loc[valid]

            try:
                groups = pd.qcut(s.rank(method="first"), 5, labels=False)
            except ValueError:
                cache[tidx] = np.nan
                return np.nan

            n_groups = int(groups.max()) + 1
            if n_groups < 3:
                cache[tidx] = np.nan
                return np.nan

            group_means = np.array([
                float(r[groups == g].mean()) if (groups == g).sum() > 0 else np.nan
                for g in range(n_groups)
            ])
            vm = ~np.isnan(group_means)
            if vm.sum() < 3:
                cache[tidx] = np.nan
                return np.nan

            gm = group_means[vm]
            n = len(gm)
            rank_ret = pd.Series(gm).rank().values
            rank_idx = np.arange(1.0, n + 1.0)
            d = rank_ret - rank_idx
            rho = 1.0 - 6.0 * (d ** 2).sum() / (n * (n ** 2 - 1))
            cache[tidx] = float(rho)
            return float(rho)

        # ── factor scoring ───────────────────────────────────────
        def _score_factors(self, T_idx: int) -> dict[str, float]:
            """Score all factors using IC history [T_idx-lb, T_idx-1]."""
            if T_idx < _lb:
                return {}

            if _scoring == "multi_blend":
                return self._score_factors_multi_blend(T_idx)

            # [r15] PIT staleness: 调仓月末 T 只用滞后 ≤ 阈值的活跃因子参与打分。
            # None (R12 基线) → _active=None → 不过滤, 退回仅 IC 点数门口径。
            _active = None
            if (_stale_threshold_days is not None and self._factor_dates
                    and self._calendar is not None):
                _active = active_factors_at(
                    self._me[T_idx], self._factor_dates, self._calendar,
                    _stale_threshold_days)

            result: dict[str, float] = {}
            crowd_raw: dict[str, tuple] = {}  # W8 crowding_adj proxies
            for fkey in self._fkeys:
                if _active is not None and fkey not in _active:
                    continue
                ics_raw = [self._compute_ic(fkey, t)
                           for t in range(T_idx - _lb, T_idx)]
                ics = np.array([x for x in ics_raw if not np.isnan(x)])

                if len(ics) < max(3, _lb // 3):
                    continue

                if _scoring == "ic_mean":
                    result[fkey] = float(ics.mean())

                elif _scoring == "icir":
                    std = float(ics.std())
                    if std > 1e-10:
                        result[fkey] = float(ics.mean() / std)

                elif _scoring == "ewm_ic":
                    w = np.exp(
                        -np.arange(len(ics) - 1, -1, -1) * np.log(2) / _ewm_hl
                    )
                    w /= w.sum()
                    result[fkey] = float(np.dot(w, ics))

                elif _scoring == "ewm_icir":
                    w = np.exp(
                        -np.arange(len(ics) - 1, -1, -1) * np.log(2) / _ewm_hl
                    )
                    w /= w.sum()
                    ewm_mu = float(np.dot(w, ics))
                    ewm_std = float(np.sqrt(np.dot(w, (ics - ewm_mu) ** 2)))
                    if ewm_std > 1e-10:
                        result[fkey] = ewm_mu / ewm_std

                elif _scoring == "composite":
                    ic_mu = float(ics.mean())
                    ic_std = float(ics.std())
                    icir_v = ic_mu / ic_std if ic_std > 1e-10 else 0.0

                    w = np.exp(
                        -np.arange(len(ics) - 1, -1, -1) * np.log(2) / _ewm_hl
                    )
                    w /= w.sum()
                    ewm_mu = float(np.dot(w, ics))
                    ewm_var = float(np.dot(w, (ics - ewm_mu) ** 2))
                    ewm_std = max(np.sqrt(ewm_var), 1e-10)
                    ewm_sharpe = ewm_mu / ewm_std

                    result[fkey] = (
                        0.4 * icir_v + 0.3 * ewm_sharpe + 0.3 * ic_mu * 20
                    )

                elif _scoring == "adaptive":
                    std = float(ics.std())
                    if std > 1e-10:
                        icir_v = float(ics.mean() / std)
                        if icir_v > _min_icir:
                            result[fkey] = icir_v

                elif _scoring in ("ret_sharpe", "blend", "blend_calmar",
                                   "ic_calmar"):
                    frets_raw = [self._compute_factor_return(fkey, t)
                                 for t in range(T_idx - _lb, T_idx)]
                    frets = np.array([x for x in frets_raw if not np.isnan(x)])

                    if len(frets) < max(3, _lb // 3):
                        continue

                    fret_mu = float(frets.mean())
                    fret_std = float(frets.std())
                    ret_sharpe_v = fret_mu / fret_std if fret_std > 1e-10 else 0.0

                    if _scoring == "ret_sharpe":
                        result[fkey] = ret_sharpe_v
                    else:
                        ic_mu = float(ics.mean())
                        ic_std = float(ics.std())
                        icir_v = ic_mu / ic_std if ic_std > 1e-10 else 0.0
                        if _scoring == "ic_calmar":
                            cum = np.cumsum(frets)
                            running_max = np.maximum.accumulate(cum)
                            mdd = float(np.abs((cum - running_max).min()))
                            ret_metric = fret_mu / mdd if mdd > 1e-10 else 0.0
                            result[fkey] = (
                                _blend_alpha * ic_mu
                                + (1.0 - _blend_alpha) * ret_metric
                            )
                        elif _scoring == "blend_calmar":
                            cum = np.cumsum(frets)
                            running_max = np.maximum.accumulate(cum)
                            mdd = float(np.abs((cum - running_max).min()))
                            ret_metric = fret_mu / mdd if mdd > 1e-10 else 0.0
                            result[fkey] = (
                                _blend_alpha * icir_v
                                + (1.0 - _blend_alpha) * ret_metric
                            )
                        else:  # blend → ICSHARP (sharpe)
                            result[fkey] = (
                                _blend_alpha * icir_v
                                + (1.0 - _blend_alpha) * ret_sharpe_v
                            )

                elif _scoring in ("ic_slope", "ic_tstat"):
                    x = np.arange(len(ics), dtype=float)
                    x_mean = x.mean()
                    y_mean = ics.mean()
                    ss_xx = float(((x - x_mean) ** 2).sum())
                    if ss_xx < 1e-10:
                        continue
                    slope = float(((x - x_mean) * (ics - y_mean)).sum() / ss_xx)
                    if _scoring == "ic_slope":
                        result[fkey] = slope
                    else:
                        residuals = ics - (slope * x + (y_mean - slope * x_mean))
                        se = float(np.sqrt((residuals ** 2).sum() / max(1, len(ics) - 2) / ss_xx))
                        if se > 1e-10:
                            result[fkey] = slope / se

                elif _scoring == "ic_momentum":
                    short_window = min(3, len(ics))
                    short_mean = float(ics[-short_window:].mean())
                    long_mean = float(ics.mean())
                    if abs(long_mean) > 1e-10:
                        result[fkey] = short_mean / abs(long_mean)

                elif _scoring == "mdd_adj":
                    ic_std = float(ics.std())
                    if ic_std < 1e-10:
                        continue
                    icir_v = float(ics.mean() / ic_std)
                    frets_raw = [self._compute_factor_return(fkey, t)
                                 for t in range(T_idx - _lb, T_idx)]
                    frets = np.array([x for x in frets_raw if not np.isnan(x)])
                    if len(frets) < max(3, _lb // 3):
                        result[fkey] = icir_v
                        continue
                    cum = np.cumsum(frets)
                    running_max = np.maximum.accumulate(cum)
                    dd = cum - running_max
                    mdd = float(np.abs(dd.min())) if len(dd) > 0 else 0.0
                    result[fkey] = icir_v / (1.0 + mdd)

                elif _scoring == "hitrate":
                    hit = float((ics > 0).sum() / len(ics))
                    if hit < _min_hitrate:
                        continue
                    ic_std = float(ics.std())
                    icir_v = float(ics.mean() / ic_std) if ic_std > 1e-10 else 0.0
                    result[fkey] = hit * icir_v

                elif _scoring == "dual_mom":
                    short_w = min(3, len(ics))
                    short_ics = ics[-short_w:]
                    short_std = float(short_ics.std())
                    short_icir = float(short_ics.mean() / short_std) if short_std > 1e-10 else 0.0
                    long_std = float(ics.std())
                    long_icir = float(ics.mean() / long_std) if long_std > 1e-10 else 0.0
                    if short_icir > 0 and long_icir > 0:
                        result[fkey] = float(np.sqrt(short_icir * long_icir))

                elif _scoring == "robust_icir":
                    n_trim = max(1, int(len(ics) * _trim_pct))
                    if len(ics) <= 2 * n_trim + 2:
                        ic_std = float(ics.std())
                        if ic_std > 1e-10:
                            result[fkey] = float(ics.mean() / ic_std)
                        continue
                    sorted_ics = np.sort(ics)
                    trimmed = sorted_ics[n_trim:-n_trim]
                    t_std = float(trimmed.std())
                    if t_std > 1e-10:
                        result[fkey] = float(trimmed.mean() / t_std)

                elif _scoring == "asym_fast_slow":
                    # W8: short-window dominates ranking, long-window only as sign-gate.
                    # long_icir<=0 → factor in absolute decay → kicked from pool (dynamic K).
                    long_std = float(ics.std())
                    long_icir = float(ics.mean() / long_std) if long_std > 1e-10 else 0.0
                    if long_icir <= 0:
                        continue
                    sw = min(_short_lb, len(ics))
                    short_ics = ics[-sw:]
                    short_std = float(short_ics.std())
                    short_icir = (float(short_ics.mean() / short_std)
                                  if short_std > 1e-10 else 0.0)
                    if _min_hitrate > 0 and float((short_ics > 0).mean()) < 0.5:
                        continue
                    result[fkey] = short_icir

                elif _scoring == "crowding_adj":
                    # W8: ICIR penalized by panel-computable crowding proxy (zero new data).
                    ic_std = float(ics.std())
                    if ic_std < 1e-10:
                        continue
                    icir_v = float(ics.mean() / ic_std)
                    frets_raw = [self._compute_factor_return(fkey, t)
                                 for t in range(T_idx - _reversal_window, T_idx)]
                    frets = np.array([x for x in frets_raw if not np.isnan(x)])
                    if len(frets) >= max(3, _lb // 3):
                        vw = min(_crowd_vol_window, len(frets))
                        vol_proxy = float(frets[-vw:].std())
                        reversal = float(np.cumsum(frets)[-1])
                        if len(frets) > 3:
                            ac = np.corrcoef(frets[:-1], frets[1:])
                            ic_autocorr = float(ac[0, 1]) if np.isfinite(ac[0, 1]) else 0.0
                        else:
                            ic_autocorr = 0.0
                        crowd_raw[fkey] = (vol_proxy, reversal, ic_autocorr)
                    result[fkey] = icir_v  # crowd penalty applied after cross-factor z

            # ── W8 post-pass: crowding penalty (needs cross-factor z) ──
            if _scoring == "crowding_adj" and crowd_raw:
                keys = list(crowd_raw.keys())
                arr = np.array([crowd_raw[k] for k in keys])  # (n,3)
                mu, sd = arr.mean(axis=0), arr.std(axis=0)
                sd[sd < 1e-10] = 1.0
                z = (arr - mu) / sd
                crowd_z = z.mean(axis=1)  # equal-weight 3 proxies
                for k, cz in zip(keys, crowd_z):
                    if k in result:
                        result[k] = result[k] - _crowd_lambda * float(cz)

            if _scoring == "z_threshold":
                return self._score_factors_z_threshold(T_idx)

            if _scoring == "regime_gate":
                return self._score_factors_regime_gate(T_idx)

            if _scoring in ("slope_comp", "multi_z"):
                result = self._score_factors_ensemble(T_idx)

            # ── W8 flag: cross-factor normalization (post-process, any base) ──
            if _cs_normalize and result:
                vals = np.array(list(result.values()))
                m, s = float(vals.mean()), float(vals.std())
                if s > 1e-10:
                    result = {k: (v - m) / s for k, v in result.items()}

            return result

        # ── z-threshold scoring (W7: dynamic K via z-score cutoff) ──
        def _score_factors_z_threshold(self, T_idx: int) -> dict[str, float]:
            if T_idx < _lb:
                return {}
            raw_icir: dict[str, float] = {}
            for fkey in self._fkeys:
                ics_raw = [self._compute_ic(fkey, t)
                           for t in range(T_idx - _lb, T_idx)]
                ics = np.array([x for x in ics_raw if not np.isnan(x)])
                if len(ics) < max(3, _lb // 3):
                    continue
                ic_std = float(ics.std())
                if ic_std > 1e-10:
                    raw_icir[fkey] = float(ics.mean() / ic_std)
            if len(raw_icir) < 5:
                return raw_icir
            vals = np.array(list(raw_icir.values()))
            mu, std = float(vals.mean()), float(vals.std())
            if std < 1e-10:
                return raw_icir
            return {fk: v for fk, v in raw_icir.items()
                    if (v - mu) / std > _z_thresh}

        # ── regime-gated scoring (W8: benchmark-momentum conditional) ──
        def _compute_regime(self, T_idx: int) -> float:
            """Standardized benchmark momentum signal at rebalance T_idx.

            regime = z(bench 3m sum) + z(bench 6m sum), standardized by the
            historical distribution of rolling sums up to T (PIT-safe).
            Returns 0.0 (neutral) when bench data unavailable.
            """
            bench = getattr(self, "_bench", None)
            if bench is None:
                return 0.0
            date_t = self._me[T_idx]
            br = bench.reindex(self._me).loc[:date_t].dropna()
            if len(br) < 24:
                return 0.0
            r = br.values
            sum3_hist = np.array([r[i - 3:i].sum() for i in range(3, len(r) + 1)])
            sum6_hist = np.array([r[i - 6:i].sum() for i in range(6, len(r) + 1)])
            if len(sum3_hist) < 6 or len(sum6_hist) < 6:
                return 0.0
            s3, s6 = sum3_hist[-1], sum6_hist[-1]
            z3 = s3 / (sum3_hist.std() + 1e-12)
            z6 = s6 / (sum6_hist.std() + 1e-12)
            return float(z3 + z6)

        def _score_factors_regime_gate(self, T_idx: int) -> dict[str, float]:
            """W8: strong benchmark momentum → switch to short-window ICIR
            (fast style adaptation); else use composite base. Sets
            self._regime_strong for handle_bar K-tightening / beta-tilt."""
            if T_idx < _lb:
                return {}
            regime = self._compute_regime(T_idx)
            strong = regime > _regime_theta
            self._regime_strong = strong

            result: dict[str, float] = {}
            for fkey in self._fkeys:
                ics_raw = [self._compute_ic(fkey, t)
                           for t in range(T_idx - _lb, T_idx)]
                ics = np.array([x for x in ics_raw if not np.isnan(x)])
                if len(ics) < max(3, _lb // 3):
                    continue
                if strong:
                    # fast: short-window ICIR, long-window sign gate
                    long_std = float(ics.std())
                    long_icir = float(ics.mean() / long_std) if long_std > 1e-10 else 0.0
                    if long_icir <= 0:
                        continue
                    sw = min(_short_lb, len(ics))
                    sh = ics[-sw:]
                    sh_std = float(sh.std())
                    result[fkey] = float(sh.mean() / sh_std) if sh_std > 1e-10 else 0.0
                else:
                    # normal: composite (research base_scoring default)
                    ic_mu = float(ics.mean())
                    ic_std = float(ics.std())
                    icir_v = ic_mu / ic_std if ic_std > 1e-10 else 0.0
                    w = np.exp(-np.arange(len(ics) - 1, -1, -1) * np.log(2) / _ewm_hl)
                    w /= w.sum()
                    ewm_mu = float(np.dot(w, ics))
                    ewm_var = float(np.dot(w, (ics - ewm_mu) ** 2))
                    ewm_std = max(np.sqrt(ewm_var), 1e-10)
                    result[fkey] = 0.4 * icir_v + 0.3 * (ewm_mu / ewm_std) + 0.3 * ic_mu * 20
            return result

        def _stock_betas(self, T_idx: int, obids) -> "pd.Series | None":
            """Trailing 12-month beta of each stock vs benchmark (PIT-safe).

            beta = cov(stock_ret, bench_ret) / var(bench_ret) over [T-12, T-1].
            """
            if self._bench is None:
                return None
            lo = max(0, T_idx - 12)
            win = self._me[lo:T_idx]
            if len(win) < 6:
                return None
            bret = self._bench.reindex(win).dropna()
            if len(bret) < 6 or float(bret.var()) < 1e-12:
                return None
            sret = self._mr.reindex(win)
            cols = [c for c in obids if c in sret.columns]
            if not cols:
                return None
            sub = sret[cols].reindex(bret.index)
            bv = bret.values
            bvar = float(((bv - bv.mean()) ** 2).mean())
            betas = {}
            bc = bv - bv.mean()
            for c in cols:
                sv = sub[c].values
                mask = ~np.isnan(sv)
                if mask.sum() < 6:
                    continue
                sc = sv[mask] - np.nanmean(sv[mask])
                cov = float((sc * bc[mask]).mean())
                betas[c] = cov / (bvar + 1e-12)
            return pd.Series(betas) if betas else None

        # ── ensemble scoring (slope_comp / multi_z) ───────────────
        def _score_factors_ensemble(self, T_idx: int) -> dict[str, float]:
            if T_idx < _lb:
                return {}
            components: dict[str, dict[str, float]] = {}
            for fkey in self._fkeys:
                ics_raw = [self._compute_ic(fkey, t)
                           for t in range(T_idx - _lb, T_idx)]
                ics = np.array([x for x in ics_raw if not np.isnan(x)])
                if len(ics) < max(3, _lb // 3):
                    continue
                d: dict[str, float] = {}
                ic_mu = float(ics.mean())
                ic_std = float(ics.std())
                if ic_std > 1e-10:
                    d["icir"] = ic_mu / ic_std
                x = np.arange(len(ics), dtype=float)
                x_mean = x.mean()
                ss_xx = float(((x - x_mean) ** 2).sum())
                if ss_xx > 1e-10:
                    slope = float(((x - x_mean) * (ics - ic_mu)).sum() / ss_xx)
                    resid = ics - (slope * x + (ic_mu - slope * x_mean))
                    se = float(np.sqrt((resid ** 2).sum() / max(1, len(ics) - 2) / ss_xx))
                    if se > 1e-10:
                        d["slope_t"] = slope / se
                if _scoring == "multi_z":
                    d["ic_mean"] = ic_mu
                    w = np.exp(-np.arange(len(ics) - 1, -1, -1) * np.log(2) / _ewm_hl)
                    w /= w.sum()
                    d["ewm_ic"] = float(np.dot(w, ics))
                if len(d) >= (2 if _scoring == "slope_comp" else 3):
                    components[fkey] = d
            if not components:
                return {}
            metrics = set()
            for d in components.values():
                metrics.update(d.keys())
            z_scores: dict[str, dict[str, float]] = {fk: {} for fk in components}
            for m in metrics:
                vals = {fk: d[m] for fk, d in components.items() if m in d}
                if len(vals) < 3:
                    continue
                arr = np.array(list(vals.values()))
                mu, std = float(arr.mean()), float(arr.std())
                if std < 1e-10:
                    continue
                for fk, v in vals.items():
                    z_scores[fk][m] = (v - mu) / std
            result: dict[str, float] = {}
            for fk, zd in z_scores.items():
                if zd:
                    result[fk] = float(np.mean(list(zd.values())))
            return result

        # ── multi_blend scoring (r13: IC / Sharpe / Calmar / Mono) ────
        def _score_factors_multi_blend(self, T_idx: int) -> dict[str, float]:
            """Z-normalize each dimension across factors, then weighted sum."""
            raw: dict[str, dict[str, float]] = {}
            dims_needed = []
            if _w_ic > 0:
                dims_needed.append("ic")
            if _w_sharpe > 0:
                dims_needed.append("sharpe")
            if _w_calmar > 0:
                dims_needed.append("calmar")
            if _w_mono > 0:
                dims_needed.append("mono")
            need_fret = "sharpe" in dims_needed or "calmar" in dims_needed

            for fkey in self._fkeys:
                ics_raw = [self._compute_ic(fkey, t)
                           for t in range(T_idx - _lb, T_idx)]
                ics = np.array([x for x in ics_raw if not np.isnan(x)])
                if len(ics) < max(3, _lb // 3):
                    continue

                d: dict[str, float] = {}
                if "ic" in dims_needed:
                    d["ic"] = float(ics.mean())

                if need_fret:
                    frets_raw = [self._compute_factor_return(fkey, t)
                                 for t in range(T_idx - _lb, T_idx)]
                    frets = np.array([x for x in frets_raw
                                     if not np.isnan(x)])
                    if len(frets) < max(3, _lb // 3):
                        continue
                    fret_mu = float(frets.mean())
                    fret_std = float(frets.std())
                    if "sharpe" in dims_needed:
                        d["sharpe"] = (fret_mu / fret_std
                                       if fret_std > 1e-10 else 0.0)
                    if "calmar" in dims_needed:
                        cum = np.cumsum(frets)
                        running_max = np.maximum.accumulate(cum)
                        mdd = float(np.abs((cum - running_max).min()))
                        d["calmar"] = (fret_mu / mdd
                                       if mdd > 1e-10 else 0.0)

                if "mono" in dims_needed:
                    mono_vals = [self._compute_monotonicity(fkey, t)
                                 for t in range(T_idx - _lb, T_idx)]
                    mono_arr = np.array([x for x in mono_vals
                                        if not np.isnan(x)])
                    if len(mono_arr) < max(3, _lb // 3):
                        continue
                    d["mono"] = float(mono_arr.mean())

                if len(d) == len(dims_needed):
                    raw[fkey] = d

            if not raw:
                return {}

            z_scores: dict[str, dict[str, float]] = {
                fk: {} for fk in raw
            }
            for dim in dims_needed:
                vals = np.array([raw[fk][dim] for fk in raw])
                mu, std = float(vals.mean()), float(vals.std())
                if std < 1e-10:
                    for fk in raw:
                        z_scores[fk][dim] = 0.0
                else:
                    for fk in raw:
                        z_scores[fk][dim] = (raw[fk][dim] - mu) / std

            weights = {"ic": _w_ic, "sharpe": _w_sharpe,
                       "calmar": _w_calmar, "mono": _w_mono}
            result: dict[str, float] = {}
            for fk, zd in z_scores.items():
                score = sum(weights[dim] * zd[dim] for dim in dims_needed)
                result[fk] = score
            return result

        # ── factor scoring + top-K selection (shared: handle_bar + extract) ──
        def select_factors(self, T_idx: int) -> dict[str, float]:
            """Score all factors and apply top-K selection (incl. W8 regime
            K-tighten + orthogonal_dedup). Returns {fkey: month_score} of the
            selected factors, or {} if none. Single source of truth for both
            handle_bar trading and offline factor-holdings extraction."""
            fscores = self._score_factors(T_idx)
            if not fscores:
                return {}

            # W8 regime_gate: tighten K to k_strong in strong-beta regime.
            eff_k = _k
            if _scoring == "regime_gate" and getattr(self, "_regime_strong", False):
                eff_k = _k_strong

            if _scoring in ("adaptive", "z_threshold"):
                return fscores
            if _dedup_corr > 0:
                # W8 orthogonal_dedup: greedy pick by score, skip factors whose
                # IC-history correlation with an already-picked factor > rho.
                sorted_f = sorted(fscores.items(), key=lambda x: x[1], reverse=True)
                ic_vec: dict[str, np.ndarray] = {}

                def _icv(fk: str) -> "np.ndarray | None":
                    if fk in ic_vec:
                        return ic_vec[fk]
                    v = np.array([self._compute_ic(fk, t)
                                  for t in range(T_idx - _lb, T_idx)])
                    v = v[~np.isnan(v)]
                    ic_vec[fk] = v if len(v) >= 3 else None
                    return ic_vec[fk]

                picked: dict[str, float] = {}
                pvecs: list[np.ndarray] = []
                for fk, sc in sorted_f:
                    if len(picked) >= eff_k:
                        break
                    v = _icv(fk)
                    if v is None:
                        picked[fk] = sc
                        continue
                    ok = True
                    for pv in pvecs:
                        n = min(len(v), len(pv))
                        if n >= 3:
                            c = np.corrcoef(v[-n:], pv[-n:])[0, 1]
                            if np.isfinite(c) and abs(c) > _dedup_corr:
                                ok = False
                                break
                    if ok:
                        picked[fk] = sc
                        pvecs.append(v)
                return picked
            sorted_f = sorted(fscores.items(), key=lambda x: x[1], reverse=True)
            return dict(sorted_f[: eff_k])

        # ── consensus builder (shared: monthly / weekly / daily) ──
        def _build_consensus(self, date, factors: dict, mode: str = "monthly"):
            """Weighted consensus rank over `factors` at `date`, filtered to
            CSI300. mode: 'monthly' (month-end panel) / 'weekly' (lazy weekly
            panel) / 'daily' (lazy daily from source score.parquet).
            Returns a Series (stock → consensus rank) or None."""
            uni = set(self._universe_obids)
            # r10 B 轴 共识标准化口径 (2x2: 池内/全市场 × pct/zscore):
            #   mkt_pct (r9 原版) / mkt_zscore (全市场zscore, 只换rank→zscore保幅度) /
            #   pool_pct (池内rank) / pool_zscore (池内zscore = UF)。
            _pool_consensus = _consensus_mode in ("pool_pct", "pool_zscore")
            _use_zscore = _consensus_mode in ("mkt_zscore", "pool_zscore")
            uni_pit = self._universe_at(date, mode) if _pool_consensus else None
            ranks_dict, weights = {}, {}
            for fkey, mscore in factors.items():
                if mode == "weekly":
                    fp = _get_weekly_factor(fkey, _panel_round)
                elif mode == "daily":
                    fp = _get_daily_factor(fkey, uni, _panel_round)
                else:
                    fp = self._fp.get(fkey)
                if fp is None or date not in fp.index:
                    continue
                row = fp.loc[date]
                if _pool_consensus and uni_pit:
                    row = row.reindex(list(uni_pit))
                row = row.dropna()
                if _use_zscore:
                    sd = float(row.std())
                    ranks_dict[fkey] = (row - row.mean()) / sd if sd > 1e-12 else row * 0.0
                else:
                    ranks_dict[fkey] = row.rank(pct=True)
                weights[fkey] = abs(mscore) if _ic_weighted else 1.0
            if not ranks_dict:
                return None

            ranks_df = pd.DataFrame(ranks_dict)
            w_ser = pd.Series(weights)
            weighted_sum = ranks_df.mul(w_ser).sum(axis=1)
            weight_total = ranks_df.notna().astype(float).mul(w_ser).sum(axis=1)
            min_factors = max(3, len(factors) // 3)
            factor_count = ranks_df.notna().sum(axis=1)
            eligible = (weight_total > 0) & (factor_count >= min_factors)
            consensus = (weighted_sum / weight_total).where(eligible)

            # daily uses monthly membership (earlier-fallback, PIT — membership
            # is stable intra-month); weekly uses weekly membership.
            mem = self._mem_weekly if mode == "weekly" else self._mem
            if date in mem.index:
                mem_row = mem.loc[date]
            else:
                earlier = mem.index[mem.index <= date]
                if len(earlier) == 0:
                    return None
                mem_row = mem.loc[earlier[-1]]
            csi300 = set(mem_row[mem_row == 1.0].index)
            consensus_csi = consensus.reindex(
                consensus.index.intersection(csi300)).dropna()
            if consensus_csi.empty:
                return None
            # filter out ST and delisted stocks
            if self._st is not None:
                st_date = self._st.index[self._st.index <= date]
                if len(st_date):
                    st_row = self._st.loc[st_date[-1]]
                    st_stocks = set(st_row[st_row == 1.0].index)
                    consensus_csi = consensus_csi.drop(
                        consensus_csi.index.intersection(st_stocks))
            if self._close is not None and date in self._close.index:
                close_row = self._close.loc[date]
                delisted = set(close_row[close_row.isna()].index)
                consensus_csi = consensus_csi.drop(
                    consensus_csi.index.intersection(delisted))
            return consensus_csi if not consensus_csi.empty else None

        # ── order execution helpers (T+1 close) ──────────────────
        def _execute_target(self, context, bar_dict, target: dict) -> None:
            """Reconcile portfolio to `target` (full rebalance). Fills at the
            current bar's close (current_bar), i.e. T+1 close for a signal at T."""
            tset = set(target.keys())
            for obid in list(context.portfolio.positions.keys()):
                if obid not in tset:
                    order_target_percent(obid, 0.0)
            for obid, w in target.items():
                order_target_percent(obid, w)

        def _execute_swap(self, context, bar_dict, swap: tuple) -> None:
            """Execute a deferred swap (sell list, buy weight dict {obid: target_w})."""
            sell, buy_w = swap
            for obid in sell:
                order_target_percent(obid, 0.0)
            for obid, w in buy_w.items():
                order_target_percent(obid, w)

        # ── handle_bar ───────────────────────────────────────────
        def handle_bar(self, context, bar_dict) -> None:
            trade_date = pd.Timestamp(context.now).normalize()

            # T+1 close execution: orders decided on the PREVIOUS signal bar fill
            # at TODAY's close. (signal at T → fill at T+1 close, not same-bar.)
            if self._pending_target is not None:
                self._execute_target(context, bar_dict, self._pending_target)
                self._pending_target = None
            elif self._pending_swap is not None:
                self._execute_swap(context, bar_dict, self._pending_swap)
                self._pending_swap = None

            # Pre-gate: daily EMA accumulation for consensus smoothing
            if (_consensus_smooth > 0 and self._frozen_factors
                    and trade_date not in self._rebal_set
                    and (self._ema_last_date is None
                         or trade_date > self._ema_last_date)):
                raw_daily = self._build_consensus(
                    trade_date, self._frozen_factors, mode="daily")
                if raw_daily is not None:
                    self._ema_update(raw_daily)
                    self._ema_last_date = trade_date

            # Gate: month-end full rebalance / weekly or daily fine-tune / skip
            if trade_date in self._rebal_set:
                if context.last_rebal == trade_date:
                    return
                context.last_rebal = trade_date
            elif _weekly_adjust and trade_date in self._week_set and self._frozen_factors:
                if getattr(context, "last_weekly", None) == trade_date:
                    return
                context.last_weekly = trade_date
                self._weekly_adjust(context, bar_dict, trade_date)
                return
            elif _daily_adjust and self._frozen_factors:
                # W10 daily fine-tune: every non-month-end trading day
                self._daily_adjust(context, bar_dict, trade_date)
                return
            else:
                return

            T_idx = self._me_idx.get(trade_date)
            if T_idx is None:
                return

            # 1-2. Factor scoring + Top-K selection (shared with extract script)
            selected = self.select_factors(T_idx)
            if not selected:
                return

            # log factor selections for web factor-holdings chart
            _Cls._factor_log.append({
                "month_end": trade_date.strftime("%Y-%m-%d"),
                "top_k": _json.dumps(list(selected.keys())),
                "top_k_sharpe": _json.dumps(
                    {k: round(v, 4) for k, v in selected.items()}),
            })

            # 3-4. Consensus stock scores + CSI300 filter (shared helper)
            consensus_csi = self._build_consensus(self._me[T_idx], selected)
            if consensus_csi is None:
                return

            # W9: freeze this month's factors for weekly/daily fine-tuning
            self._frozen_factors = selected

            # W5-r9 daily consensus smoothing: re-compute consensus from NEW
            # factors' daily cross-section and EMA-update, so the smoothed
            # signal carries into intra-month fine-tuning.
            if _consensus_smooth > 0:
                raw_daily = self._build_consensus(
                    trade_date, selected, mode="daily")
                if raw_daily is not None:
                    consensus_csi = self._ema_update(raw_daily)
                    self._ema_last_date = trade_date

            # W8 regime_gate beta-tilt: in strong-beta regime, blend consensus
            # rank with stock beta rank (tilt toward high-beta names). Off by
            # default (beta_tilt_w=0) → strategy stays pure factor-momentum.
            if (_scoring == "regime_gate" and _beta_tilt_w > 0
                    and getattr(self, "_regime_strong", False)
                    and self._bench is not None):
                betas = self._stock_betas(T_idx, consensus_csi.index)
                if betas is not None and not betas.empty:
                    crank = consensus_csi.rank(pct=True)
                    brank = betas.reindex(consensus_csi.index).rank(pct=True)
                    blended = ((1 - _beta_tilt_w) * crank
                               + _beta_tilt_w * brank.fillna(crank))
                    consensus_csi = blended

            # 4.5 Pre-filter consensus for tradability so top-N always fills N slots
            tradable_pool = set(self.filter_tradable(consensus_csi.index.tolist()))
            consensus_csi = consensus_csi.loc[consensus_csi.index.isin(tradable_pool)]
            if consensus_csi.empty:
                return

            # 5. Top-N stocks
            #    W9 buffer_monthly: hysteresis at month-end too — keep held names
            #    still in the buffer zone (top-buffer_mult×N), only churn drop-outs.
            #    Reduces monthly turnover (vs full re-selection) for the降换手 goal.
            if _buffer_monthly and self._cur_holdings:
                entry = list(consensus_csi.nlargest(_n).index)
                keep_zone = set(consensus_csi.nlargest(int(_n * _buffer_mult)).index)
                kept = [s for s in entry if s in self._cur_holdings] \
                    + [s for s in self._cur_holdings
                       if s in keep_zone and s not in entry]
                fill = [s for s in entry if s not in kept]
                target = (kept + fill)[:_n]
                top_n = consensus_csi.reindex(target).dropna()
            else:
                top_n = consensus_csi.nlargest(_n)
            tradable = top_n.index.tolist()

            # 6. Rebalance
            if not tradable:
                return

            if _score_weighted and len(tradable) > 1:
                raw_w = {s: max(float(top_n[s]), 0.0) for s in tradable}
                total = sum(raw_w.values())
                if total > 0:
                    weights = {k: v / total for k, v in raw_w.items()}
                else:
                    weights = {k: 1.0 / len(tradable) for k in tradable}
            else:
                weights = {k: 1.0 / len(tradable) for k in tradable}

            # T+1 close: defer execution to next bar; record decided holdings now
            # (buffer/weekly logic keys off the DECIDED set, not the lagged fills).
            self._cur_holdings = set(tradable)
            self._pending_target = weights

        # ── EMA smoothing for daily consensus ─────────────────────
        def _ema_update(self, raw: "pd.Series") -> "pd.Series":
            """EMA step: alpha * raw + (1-alpha) * prev. Window = _consensus_smooth days."""
            alpha = 2.0 / (_consensus_smooth + 1)
            if self._consensus_prev is None:
                self._consensus_prev = raw.copy()
            else:
                idx = self._consensus_prev.index.union(raw.index)
                prev = self._consensus_prev.reindex(idx)
                cur = raw.reindex(idx)
                self._consensus_prev = (alpha * cur + (1 - alpha) * prev).dropna()
            return self._consensus_prev

        # ── buffer-band paired swap (shared: weekly + daily fine-tune) ──
        def _buffer_band_swap(self, consensus, cap_pct: float):
            """Held names that fell out of the buffer zone (top buffer_mult×N)
            are swapped for top entrants, capped at floor(N×cap_pct) paired
            swaps. Returns (sell, buy, weight) or None. PIT-safe: re-ranks held
            stocks vs CSI300 using the FROZEN factors' current cross-section
            (no factor re-scoring)."""
            held = self._cur_holdings
            if not held:
                return None
            entry = set(consensus.nlargest(_n).index)
            exit_keep = set(consensus.nlargest(int(_n * _buffer_mult)).index)
            drop_cand = [s for s in held if s in consensus.index and s not in exit_keep]
            drop_cand += [s for s in held if s not in consensus.index]
            add_cand = [s for s in entry if s not in held]
            if not drop_cand or not add_cand:
                return None
            k_max = max(1, int(_n * cap_pct))
            drop_rank = {s: consensus.get(s, -1.0) for s in drop_cand}
            drop = sorted(drop_cand, key=lambda s: drop_rank[s])[:k_max]
            add = sorted(add_cand, key=lambda s: consensus[s], reverse=True)[:len(drop)]
            if not add:
                return None
            sell = self.filter_tradable([s for s in drop if s in held]) if drop else []
            buy = self.filter_tradable(add) if add else []
            n_swap = min(len(sell), len(buy))
            if n_swap == 0:
                return None
            sell = sell[:n_swap]
            buy = buy[:n_swap]
            # 微调调入个股权重: SW=true 按 consensus score 加权分配腾出的仓位
            # (freed = n_swap × 1/N, ∝ score); SW=false 等权 1/N。
            freed = n_swap / _n
            if _score_weighted:
                raw = {b: max(float(consensus.get(b, 0.0)), 0.0) for b in buy}
                tot = sum(raw.values())
                if tot > 1e-12:
                    buy_w = {b: freed * raw[b] / tot for b in buy}
                else:
                    buy_w = {b: 1.0 / _n for b in buy}
            else:
                buy_w = {b: 1.0 / _n for b in buy}
            return sell, buy_w

        def _weekly_adjust(self, context, bar_dict, trade_date) -> None:
            """W9: weekly buffer-band swap (week-end cross-section, cap n_pct)."""
            if _consensus_smooth > 0 and self._consensus_prev is not None:
                consensus = self._consensus_prev
            else:
                consensus = self._build_consensus(
                    trade_date, self._frozen_factors, mode="weekly")
            if consensus is None:
                return
            swap = self._buffer_band_swap(consensus, _n_pct)
            if swap is None:
                return
            self._pending_swap = swap  # T+1 close: execute at next bar
            for obid in swap[0]:
                self._cur_holdings.discard(obid)
            for obid in swap[1]:
                self._cur_holdings.add(obid)

        def _daily_adjust(self, context, bar_dict, trade_date) -> None:
            """W10: daily buffer-band swap (daily cross-section, cap daily_n_pct).
            Higher frequency than weekly — tests if extra responsiveness beats
            the added daily-noise + turnover cost."""
            if _consensus_smooth > 0 and self._consensus_prev is not None:
                consensus = self._consensus_prev
            else:
                consensus = self._build_consensus(
                    trade_date, self._frozen_factors, mode="daily")
            if consensus is None:
                return
            swap = self._buffer_band_swap(consensus, _daily_n_pct)
            if swap is None:
                return
            self._pending_swap = swap  # T+1 close: execute at next bar
            for obid in swap[0]:
                self._cur_holdings.discard(obid)
            for obid in swap[1]:
                self._cur_holdings.add(obid)

    _Cls.__name__ = _Cls.__qualname__ = code
    return _Cls


# ── r8 策略实例 ──────────────────────────────────────────────────────

# Baselines (对标 r6)
R8_IC_K30 = _make_r8_cls(
    "R8_IC_K30", "CSI300 IC均值Top30-等权", "IC均值12月+K30+等权共识+Top30股",
    scoring="ic_mean", k=30, n=30,
)
R8_ICIR_K30 = _make_r8_cls(
    "R8_ICIR_K30", "CSI300 ICIR Top30-等权", "ICIR12月+K30+等权共识+Top30股",
    scoring="icir", k=30, n=30,
)

# Innovation 1: IC-weighted consensus
R8_ICIR_WGT_K30 = _make_r8_cls(
    "R8_ICIR_WGT_K30", "CSI300 ICIR+IC加权共识", "ICIR12月+K30+IC加权共识+Top30股",
    scoring="icir", k=30, n=30, ic_weighted=True,
)

# Innovation 2: EWM IC with IC-weighted consensus
R8_EWM_WGT_K30 = _make_r8_cls(
    "R8_EWM_WGT_K30", "CSI300 EWM-IC+IC加权共识", "EWM halflife=4月IC+K30+IC加权共识+Top30股",
    scoring="ewm_ic", k=30, n=30, ic_weighted=True, ewm_hl=4.0,
)

# Innovation 3: Composite scoring (r6 best extended with IC weighting)
R8_COMP_WGT_K30 = _make_r8_cls(
    "R8_COMP_WGT_K30", "CSI300 复合评分+IC加权共识", "复合(ICIR+EWM_Sharpe+IC)+K30+IC加权+Top30股",
    scoring="composite", k=30, n=30, ic_weighted=True,
)
R8_COMP_WGT_K50 = _make_r8_cls(
    "R8_COMP_WGT_K50", "CSI300 复合评分+IC加权K50", "复合+K50+IC加权+Top30股, 更分散因子",
    scoring="composite", k=50, n=30, ic_weighted=True,
)

# Innovation 4: EWM ICIR (recent stability matters more)
R8_EWMIR_WGT_K30 = _make_r8_cls(
    "R8_EWMIR_WGT_K30", "CSI300 EWM-ICIR+IC加权", "EWM halflife=4月ICIR+K30+IC加权+Top30股",
    scoring="ewm_icir", k=30, n=30, ic_weighted=True, ewm_hl=4.0,
)

# Innovation 5: Adaptive K (quality threshold, no fixed K)
R8_ADAPT_WGT = _make_r8_cls(
    "R8_ADAPT_WGT", "CSI300 自适应K+IC加权", "ICIR>0.3自适应因子数+IC加权+Top30股",
    scoring="adaptive", k=0, n=30, ic_weighted=True, min_icir=0.3,
)

# Wave 2: aggressive configs (targeting 25% excess)
R8_ICIR_WGT_K20 = _make_r8_cls(
    "R8_ICIR_WGT_K20", "CSI300 ICIR+IC加权K20", "ICIR12月+K20集中+IC加权+Top30股",
    scoring="icir", k=20, n=30, ic_weighted=True,
)
R8_ICIR_WGT_K15 = _make_r8_cls(
    "R8_ICIR_WGT_K15", "CSI300 ICIR+IC加权K15", "ICIR12月+K15高集中+IC加权+Top30股",
    scoring="icir", k=15, n=30, ic_weighted=True,
)
R8_ICIR_WGT_K40 = _make_r8_cls(
    "R8_ICIR_WGT_K40", "CSI300 ICIR+IC加权K40", "ICIR12月+K40分散+IC加权+Top30股",
    scoring="icir", k=40, n=30, ic_weighted=True,
)
R8_ICIR_WGT_K30_LB6 = _make_r8_cls(
    "R8_ICIR_WGT_K30_LB6", "CSI300 ICIR+IC加权6月回看", "ICIR6月回看+K30+IC加权+Top30股",
    scoring="icir", k=30, n=30, lb=6, ic_weighted=True,
)
R8_COMP_WGT_K20 = _make_r8_cls(
    "R8_COMP_WGT_K20", "CSI300 复合+IC加权K20", "复合+K20集中+IC加权+Top30股",
    scoring="composite", k=20, n=30, ic_weighted=True,
)
R8_ICIR_WGT_K30_N20 = _make_r8_cls(
    "R8_ICIR_WGT_K30_N20", "CSI300 ICIR+IC加权+持20股", "ICIR12月+K30+IC加权+Top20股集中",
    scoring="icir", k=30, n=20, ic_weighted=True,
)

# Wave 3: score-weighted + interpolation configs
R8_ICIR_SW_K30 = _make_r8_cls(
    "R8_ICIR_SW_K30", "CSI300 ICIR+IC加权+得分加权", "ICIR12月+K30+IC加权+得分加权持仓+Top30股",
    scoring="icir", k=30, n=30, ic_weighted=True, score_weighted=True,
)
R8_COMP_SW_K20 = _make_r8_cls(
    "R8_COMP_SW_K20", "CSI300 复合+IC加权+得分加权K20", "复合+K20+IC加权+得分加权+Top30股",
    scoring="composite", k=20, n=30, ic_weighted=True, score_weighted=True,
)
R8_COMP_WGT_K25 = _make_r8_cls(
    "R8_COMP_WGT_K25", "CSI300 复合+IC加权K25", "复合+K25+IC加权+Top30股",
    scoring="composite", k=25, n=30, ic_weighted=True,
)
R8_ICIR_WGT_K25 = _make_r8_cls(
    "R8_ICIR_WGT_K25", "CSI300 ICIR+IC加权K25", "ICIR12月+K25+IC加权+Top30股",
    scoring="icir", k=25, n=30, ic_weighted=True,
)
R8_ICIR_WGT_K30_LB18 = _make_r8_cls(
    "R8_ICIR_WGT_K30_LB18", "CSI300 ICIR+IC加权18月回看", "ICIR18月回看+K30+IC加权+Top30股",
    scoring="icir", k=30, n=30, lb=18, ic_weighted=True,
)
R8_ICIR_SW_K25 = _make_r8_cls(
    "R8_ICIR_SW_K25", "CSI300 ICIR+IC加权+得分加权K25", "ICIR12月+K25+IC加权+得分加权+Top30股",
    scoring="icir", k=25, n=30, ic_weighted=True, score_weighted=True,
)

# Wave 4: factor return + IC/ICIR blend scoring
R8_RETSH_WGT_K30 = _make_r8_cls(
    "R8_RETSH_WGT_K30", "CSI300 因子收益Sharpe+IC加权", "因子LS收益Sharpe+K30+IC加权+Top30股",
    scoring="ret_sharpe", k=30, n=30, ic_weighted=True,
)
R8_RETSH_SW_K30 = _make_r8_cls(
    "R8_RETSH_SW_K30", "CSI300 因子收益Sharpe+得分加权", "因子LS收益Sharpe+K30+IC加权+得分加权+Top30股",
    scoring="ret_sharpe", k=30, n=30, ic_weighted=True, score_weighted=True,
)
R8_BLEND50_SW_K30 = _make_r8_cls(
    "R8_BLEND50_SW_K30", "CSI300 ICIR+RetSharpe 50/50 blend", "50%ICIR+50%RetSharpe+K30+IC加权+得分加权",
    scoring="blend", k=30, n=30, ic_weighted=True, score_weighted=True, blend_alpha=0.5,
)
R8_BLEND70_SW_K30 = _make_r8_cls(
    "R8_BLEND70_SW_K30", "CSI300 ICIR+RetSharpe 70/30 blend", "70%ICIR+30%RetSharpe+K30+IC加权+得分加权",
    scoring="blend", k=30, n=30, ic_weighted=True, score_weighted=True, blend_alpha=0.7,
)
R8_BLEND30_SW_K30 = _make_r8_cls(
    "R8_BLEND30_SW_K30", "CSI300 ICIR+RetSharpe 30/70 blend", "30%ICIR+70%RetSharpe+K30+IC加权+得分加权",
    scoring="blend", k=30, n=30, ic_weighted=True, score_weighted=True, blend_alpha=0.3,
)
R8_BLEND50_SW_K20 = _make_r8_cls(
    "R8_BLEND50_SW_K20", "CSI300 ICIR+RetSharpe blend K20", "50%ICIR+50%RetSharpe+K20+IC加权+得分加权",
    scoring="blend", k=20, n=30, ic_weighted=True, score_weighted=True, blend_alpha=0.5,
)
R8_RETSH_SW_K20 = _make_r8_cls(
    "R8_RETSH_SW_K20", "CSI300 因子收益Sharpe K20+得分加权", "因子LS收益Sharpe+K20+IC加权+得分加权",
    scoring="ret_sharpe", k=20, n=30, ic_weighted=True, score_weighted=True,
)

# Wave 5: cross-pollination of best dimensions
# Goal: COMP(best robustness) × SW(+1-2%) × K15-25(sweet spot) × N/LB/EWM variants
R8_COMP_SW_K25 = _make_r8_cls(
    "R8_COMP_SW_K25", "CSI300 复合+得分加权K25", "复合+K25+IC加权+得分加权+Top30股",
    scoring="composite", k=25, n=30, ic_weighted=True, score_weighted=True,
)
R8_COMP_SW_K15 = _make_r8_cls(
    "R8_COMP_SW_K15", "CSI300 复合+得分加权K15", "复合+K15高集中+IC加权+得分加权+Top30股",
    scoring="composite", k=15, n=30, ic_weighted=True, score_weighted=True,
)
R8_ICIR_SW_K20 = _make_r8_cls(
    "R8_ICIR_SW_K20", "CSI300 ICIR+得分加权K20", "ICIR12月+K20+IC加权+得分加权+Top30股",
    scoring="icir", k=20, n=30, ic_weighted=True, score_weighted=True,
)
R8_COMP_SW_K20_N40 = _make_r8_cls(
    "R8_COMP_SW_K20_N40", "CSI300 复合+得分加权K20+持40股", "复合+K20+IC加权+得分加权+Top40股扩容",
    scoring="composite", k=20, n=40, ic_weighted=True, score_weighted=True,
)
R8_COMP_WGT_K20_N40 = _make_r8_cls(
    "R8_COMP_WGT_K20_N40", "CSI300 复合+IC加权K20+持40股", "复合+K20+IC加权+Top40股扩容",
    scoring="composite", k=20, n=40, ic_weighted=True,
)
R8_COMP_SW_K20_LB6 = _make_r8_cls(
    "R8_COMP_SW_K20_LB6", "CSI300 复合+得分加权K20+6月回看", "复合+K20+IC加权+得分加权+6月回看快适配",
    scoring="composite", k=20, n=30, lb=6, ic_weighted=True, score_weighted=True,
)
R8_BLEND30_SW_K25 = _make_r8_cls(
    "R8_BLEND30_SW_K25", "CSI300 blend30+得分加权K25", "30%ICIR+70%RetSharpe+K25+IC加权+得分加权",
    scoring="blend", k=25, n=30, ic_weighted=True, score_weighted=True, blend_alpha=0.3,
)
R8_COMP_SW_K20_EWM2 = _make_r8_cls(
    "R8_COMP_SW_K20_EWM2", "CSI300 复合+得分加权+EWM快衰减", "复合+K20+IC加权+得分加权+EWM半衰期2月",
    scoring="composite", k=20, n=30, ic_weighted=True, score_weighted=True, ewm_hl=2.0,
)

# Wave 6: trend algorithms + multi-metric fusion + extreme K
# Goal: break out of level-only scoring; check if K=15-25 is local optimum

# W6a: Pure trend methods
R8_SLOPE_SW_K20 = _make_r8_cls(
    "R8_SLOPE_SW_K20", "CSI300 IC斜率+得分加权K20", "IC回归斜率+K20+IC加权+得分加权+Top30股",
    scoring="ic_slope", k=20, n=30, ic_weighted=True, score_weighted=True,
)
R8_TSTAT_SW_K20 = _make_r8_cls(
    "R8_TSTAT_SW_K20", "CSI300 IC斜率t值+得分加权K20", "IC斜率t统计量+K20+IC加权+得分加权+Top30股",
    scoring="ic_tstat", k=20, n=30, ic_weighted=True, score_weighted=True,
)

# W6b: Level + Trend fusion (the key hypothesis: combining what works with what's new)
R8_SCOMP_SW_K20 = _make_r8_cls(
    "R8_SCOMP_SW_K20", "CSI300 水平+趋势融合K20", "z(ICIR)+z(斜率t)融合+K20+IC加权+得分加权",
    scoring="slope_comp", k=20, n=30, ic_weighted=True, score_weighted=True,
)
R8_SCOMP_SW_K20_EWM2 = _make_r8_cls(
    "R8_SCOMP_SW_K20_EWM2", "CSI300 水平+趋势融合+EWM2", "z(ICIR)+z(斜率t)+EWM2+K20+IC加权+得分加权",
    scoring="slope_comp", k=20, n=30, ic_weighted=True, score_weighted=True, ewm_hl=2.0,
)

# W6c: Multi-metric ensemble & IC momentum
R8_MULTIZ_SW_K20 = _make_r8_cls(
    "R8_MULTIZ_SW_K20", "CSI300 多指标z集成K20", "z(IC_mean+ICIR+EWM_IC+slope)均值+K20+IC加权+得分加权",
    scoring="multi_z", k=20, n=30, ic_weighted=True, score_weighted=True,
)
R8_ICMOM_SW_K20 = _make_r8_cls(
    "R8_ICMOM_SW_K20", "CSI300 IC动量交叉K20", "近3月/近12月IC均值比+K20+IC加权+得分加权",
    scoring="ic_momentum", k=20, n=30, ic_weighted=True, score_weighted=True,
)

# W6d: Extreme K exploration (is K=15-25 truly optimal or local?)
R8_COMP_SW_K10_EWM2 = _make_r8_cls(
    "R8_COMP_SW_K10_EWM2", "CSI300 复合+得分加权K10+EWM2", "复合+K10极集中+IC加权+得分加权+EWM2",
    scoring="composite", k=10, n=30, ic_weighted=True, score_weighted=True, ewm_hl=2.0,
)
R8_COMP_SW_K7_EWM2 = _make_r8_cls(
    "R8_COMP_SW_K7_EWM2", "CSI300 复合+得分加权K7+EWM2", "复合+K7极集中+IC加权+得分加权+EWM2",
    scoring="composite", k=7, n=30, ic_weighted=True, score_weighted=True, ewm_hl=2.0,
)
R8_COMP_SW_K5_EWM2 = _make_r8_cls(
    "R8_COMP_SW_K5_EWM2", "CSI300 复合+得分加权K5+EWM2", "复合+K5最集中+IC加权+得分加权+EWM2",
    scoring="composite", k=5, n=30, ic_weighted=True, score_weighted=True, ewm_hl=2.0,
)
R8_SCOMP_SW_K10_EWM2 = _make_r8_cls(
    "R8_SCOMP_SW_K10_EWM2", "CSI300 水平+趋势K10+EWM2", "z(ICIR)+z(斜率t)+K10+EWM2+IC加权+得分加权",
    scoring="slope_comp", k=10, n=30, ic_weighted=True, score_weighted=True, ewm_hl=2.0,
)
R8_SCOMP_SW_K5 = _make_r8_cls(
    "R8_SCOMP_SW_K5", "CSI300 水平+趋势K5", "z(ICIR)+z(斜率t)+K5最集中+IC加权+得分加权",
    scoring="slope_comp", k=5, n=30, ic_weighted=True, score_weighted=True,
)

# W6e: Drawdown-adjusted
R8_MDDADJ_SW_K20 = _make_r8_cls(
    "R8_MDDADJ_SW_K20", "CSI300 回撤惩罚ICIR K20", "ICIR/(1+|MDD|)+K20+IC加权+得分加权",
    scoring="mdd_adj", k=20, n=30, ic_weighted=True, score_weighted=True,
)

# Wave 7: sharpness & concentration (fewer factors, higher quality selection)
# Goal: natural K-reduction via quality gating; robust scoring; dual-timeframe filters

# W7a: Z-threshold dynamic K (only factors with ICIR z-score > threshold)
R8_ZTHRESH_SW = _make_r8_cls(
    "R8_ZTHRESH_SW", "CSI300 ICIR z阈值动态K", "ICIR z>1.5自适应+IC加权+得分加权",
    scoring="z_threshold", k=0, n=30, ic_weighted=True, score_weighted=True, z_thresh=1.5,
)
R8_ZTHRESH_TIGHT_SW = _make_r8_cls(
    "R8_ZTHRESH_TIGHT_SW", "CSI300 ICIR z阈值紧缩", "ICIR z>2.0超集中+IC加权+得分加权",
    scoring="z_threshold", k=0, n=30, ic_weighted=True, score_weighted=True, z_thresh=2.0,
)

# W7b: Dual momentum (short+long ICIR both positive, geometric mean)
R8_DUALMOM_SW_K15 = _make_r8_cls(
    "R8_DUALMOM_SW_K15", "CSI300 双动量K15", "3月+12月ICIR双正几何均值+K15+IC加权+得分加权",
    scoring="dual_mom", k=15, n=30, ic_weighted=True, score_weighted=True,
)
R8_DUALMOM_SW_K10 = _make_r8_cls(
    "R8_DUALMOM_SW_K10", "CSI300 双动量K10", "3月+12月ICIR双正几何均值+K10+IC加权+得分加权",
    scoring="dual_mom", k=10, n=30, ic_weighted=True, score_weighted=True,
)
R8_DUALMOM_SW_K7 = _make_r8_cls(
    "R8_DUALMOM_SW_K7", "CSI300 双动量K7", "3月+12月ICIR双正几何均值+K7极集中+IC加权+得分加权",
    scoring="dual_mom", k=7, n=30, ic_weighted=True, score_weighted=True,
)

# W7c: Hit rate gated (IC consistency × ICIR)
R8_HITRATE_SW_K15 = _make_r8_cls(
    "R8_HITRATE_SW_K15", "CSI300 IC命中率K15", "命中率>60%×ICIR+K15+IC加权+得分加权",
    scoring="hitrate", k=15, n=30, ic_weighted=True, score_weighted=True, min_hitrate=0.6,
)
R8_HITRATE_SW_K10 = _make_r8_cls(
    "R8_HITRATE_SW_K10", "CSI300 IC命中率K10", "命中率>60%×ICIR+K10+IC加权+得分加权",
    scoring="hitrate", k=10, n=30, ic_weighted=True, score_weighted=True, min_hitrate=0.6,
)
R8_HITRATE_TIGHT_SW_K10 = _make_r8_cls(
    "R8_HITRATE_TIGHT_SW_K10", "CSI300 IC命中率紧缩K10", "命中率>70%×ICIR+K10+IC加权+得分加权",
    scoring="hitrate", k=10, n=30, ic_weighted=True, score_weighted=True, min_hitrate=0.7,
)

# W7d: Robust ICIR (trimmed, outlier-resistant)
R8_ROBUST_SW_K15 = _make_r8_cls(
    "R8_ROBUST_SW_K15", "CSI300 稳健ICIR K15", "去极值10%ICIR+K15+IC加权+得分加权",
    scoring="robust_icir", k=15, n=30, ic_weighted=True, score_weighted=True,
)
R8_ROBUST_SW_K10 = _make_r8_cls(
    "R8_ROBUST_SW_K10", "CSI300 稳健ICIR K10", "去极值10%ICIR+K10+IC加权+得分加权",
    scoring="robust_icir", k=10, n=30, ic_weighted=True, score_weighted=True,
)

# W7e: Best W1-6 methods at extreme K (verify K=7 sharpness with new factor pool)
R8_COMP_SW_K7 = _make_r8_cls(
    "R8_COMP_SW_K7", "CSI300 复合+得分加权K7", "复合+K7极集中+IC加权+得分加权(无EWM覆盖)",
    scoring="composite", k=7, n=30, ic_weighted=True, score_weighted=True,
)
R8_MULTIZ_SW_K10 = _make_r8_cls(
    "R8_MULTIZ_SW_K10", "CSI300 多指标z集成K10", "z(IC_mean+ICIR+EWM_IC+slope)+K10+IC加权+得分加权",
    scoring="multi_z", k=10, n=30, ic_weighted=True, score_weighted=True,
)
R8_MULTIZ_SW_K7 = _make_r8_cls(
    "R8_MULTIZ_SW_K7", "CSI300 多指标z集成K7", "z(IC_mean+ICIR+EWM_IC+slope)+K7+IC加权+得分加权",
    scoring="multi_z", k=7, n=30, ic_weighted=True, score_weighted=True,
)

# Wave 8: structural levers beyond factor-selection layer (literature-driven)
# 国盛《因子择时三标尺》+ 内部审计: W1-7 纯选择层已触天花板, 2019 是结构缺陷.
# 三条正交杠杆 (全部零新数据管线): 非对称双时窗 / 拥挤度惩罚 / 体制门控.

# W8a: 非对称双时窗 — 短窗主导排序 + 长窗符号门 (修复因子动量~1年滞后)
R8_ASYM_SW_K20 = _make_r8_cls(
    "R8_ASYM_SW_K20", "CSI300 非对称双时窗K20", "短窗(3m)ICIR主导+长窗(12m)符号门+K20+IC加权+得分加权",
    scoring="asym_fast_slow", k=20, n=30, short_lb=3, min_hitrate=0.5,
    ic_weighted=True, score_weighted=True,
)
R8_ASYM_SW_K15 = _make_r8_cls(
    "R8_ASYM_SW_K15", "CSI300 非对称双时窗K15", "短窗(3m)ICIR主导+长窗符号门+K15集中+IC加权+得分加权",
    scoring="asym_fast_slow", k=15, n=30, short_lb=3, min_hitrate=0.5,
    ic_weighted=True, score_weighted=True,
)

# W8b: 拥挤度惩罚 ICIR — 用因子多空收益序列算拥挤代理 (波动放大/长期透支/IC自相关)
R8_CROWD_SW_K20 = _make_r8_cls(
    "R8_CROWD_SW_K20", "CSI300 拥挤度惩罚K20", "ICIR-0.5·拥挤z(波动/透支/自相关)+K20+IC加权+得分加权",
    scoring="crowding_adj", k=20, n=30, crowd_lambda=0.5,
    ic_weighted=True, score_weighted=True,
)
R8_CROWD_SW_K15 = _make_r8_cls(
    "R8_CROWD_SW_K15", "CSI300 拥挤度惩罚K15", "ICIR-0.5·拥挤z+K15集中+IC加权+得分加权",
    scoring="crowding_adj", k=15, n=30, crowd_lambda=0.5,
    ic_weighted=True, score_weighted=True,
)
R8_CROWD_HI_SW_K20 = _make_r8_cls(
    "R8_CROWD_HI_SW_K20", "CSI300 强拥挤惩罚K20", "ICIR-1.0·拥挤z(更偏新生因子)+K20+IC加权+得分加权",
    scoring="crowding_adj", k=20, n=30, crowd_lambda=1.0,
    ic_weighted=True, score_weighted=True,
)

# W8c: 体制门控 — benchmark动量强时收紧K+切短窗 (纯因子动量, 无beta择时)
R8_REGIME_SW_K20 = _make_r8_cls(
    "R8_REGIME_SW_K20", "CSI300 体制门控K20", "强beta市收紧K20→10+切短窗, 否则复合; 纯因子选择层",
    scoring="regime_gate", k=20, n=30, regime_theta=1.0, k_strong=10, short_lb=3,
    ic_weighted=True, score_weighted=True,
)
R8_REGIME_SW_K15 = _make_r8_cls(
    "R8_REGIME_SW_K15", "CSI300 体制门控K15", "强beta市收紧K15→7+切短窗, 否则复合; 纯因子选择层",
    scoring="regime_gate", k=15, n=30, regime_theta=1.0, k_strong=7, short_lb=3,
    ic_weighted=True, score_weighted=True,
)
# W8c-beta: 体制门控 + beta-tilt 选股 (★ 引入指数beta择时, 超出纯因子动量, 单独对比)
R8_REGIME_BETA_SW_K20 = _make_r8_cls(
    "R8_REGIME_BETA_SW_K20", "CSI300 体制门控+beta择时K20", "强beta市收紧K+切短窗+选股向高beta倾斜(w=0.4); ★含指数择时",
    scoring="regime_gate", k=20, n=30, regime_theta=1.0, k_strong=10, short_lb=3,
    beta_tilt_w=0.4, ic_weighted=True, score_weighted=True,
)

# W8d: 可叠加 flag — 横截面归一 (cs_normalize) + 正交去冗余 (orthogonal_dedup)
R8_COMP_CSN_SW_K20 = _make_r8_cls(
    "R8_COMP_CSN_SW_K20", "CSI300 复合+横截面归一K20", "复合打分+跨因子z归一+K20+IC加权+得分加权",
    scoring="composite", k=20, n=30, cs_normalize=True,
    ic_weighted=True, score_weighted=True,
)
R8_COMP_DEDUP_SW_K20 = _make_r8_cls(
    "R8_COMP_DEDUP_SW_K20", "CSI300 复合+正交去冗余K20", "复合打分+IC历史|corr|<0.7贪心去冗余选K20+IC加权+得分加权",
    scoring="composite", k=20, n=30, dedup_corr=0.7,
    ic_weighted=True, score_weighted=True,
)
R8_COMP_DEDUP_SW_K15 = _make_r8_cls(
    "R8_COMP_DEDUP_SW_K15", "CSI300 复合+正交去冗余K15", "复合打分+|corr|<0.7去冗余选K15集中+IC加权+得分加权",
    scoring="composite", k=15, n=30, dedup_corr=0.7,
    ic_weighted=True, score_weighted=True,
)

# Wave 9a: ultra-concentration (K=3/5) — fewer factors, higher sharpness
# 基于 W8 发现 COMP_SW_K10_EWM2 是唯一每年正超额 (K10极集中天然韧性);
# 用户方向1: 进一步收到 K=3/5 + 锐度增强器, 看能否提升收益强度.

# W9a-1: composite + EWM2 极致 (沿用唯一全正配方往 K3/5 推)
R8_COMP_SW_K3_EWM2 = _make_r8_cls(
    "R8_COMP_SW_K3_EWM2", "CSI300 复合+得分加权K3+EWM2", "复合+K3极致集中+IC加权+得分加权+EWM2",
    scoring="composite", k=3, n=30, ic_weighted=True, score_weighted=True, ewm_hl=2.0,
)
# (K5_EWM2 / K7_EWM2 / K10_EWM2 已在 W6 存在, 不重复)

# W9a-2: + cs_normalize 锐度增强 (W8 验证横截面归一温和有效)
R8_COMP_CSN_SW_K3_EWM2 = _make_r8_cls(
    "R8_COMP_CSN_SW_K3_EWM2", "CSI300 复合+横截面归一K3+EWM2", "复合+跨因子z归一+K3+IC加权+得分加权+EWM2",
    scoring="composite", k=3, n=30, ic_weighted=True, score_weighted=True, ewm_hl=2.0, cs_normalize=True,
)
R8_COMP_CSN_SW_K5_EWM2 = _make_r8_cls(
    "R8_COMP_CSN_SW_K5_EWM2", "CSI300 复合+横截面归一K5+EWM2", "复合+跨因子z归一+K5+IC加权+得分加权+EWM2",
    scoring="composite", k=5, n=30, ic_weighted=True, score_weighted=True, ewm_hl=2.0, cs_normalize=True,
)

# W9a-3: ICIR base 极致集中 (ICIR 梯队稳健)
R8_ICIR_SW_K3 = _make_r8_cls(
    "R8_ICIR_SW_K3", "CSI300 ICIR+得分加权K3", "ICIR12月+K3极致集中+IC加权+得分加权",
    scoring="icir", k=3, n=30, ic_weighted=True, score_weighted=True,
)
R8_ICIR_SW_K5 = _make_r8_cls(
    "R8_ICIR_SW_K5", "CSI300 ICIR+得分加权K5", "ICIR12月+K5集中+IC加权+得分加权",
    scoring="icir", k=5, n=30, ic_weighted=True, score_weighted=True,
)

# W9a-4: z_threshold 超紧 (动态K, z>2.5 → 自然收到 ~3-5 因子)
R8_ZTHRESH_U_SW = _make_r8_cls(
    "R8_ZTHRESH_U_SW", "CSI300 ICIR z超紧阈值", "ICIR z>2.5超极致动态K(~3-5因子)+IC加权+得分加权",
    scoring="z_threshold", k=0, n=30, ic_weighted=True, score_weighted=True, z_thresh=2.5,
)

# W9a-5: composite K3/K5 无EWM (对照 EWM2 的快衰减是否必要)
R8_COMP_SW_K3 = _make_r8_cls(
    "R8_COMP_SW_K3", "CSI300 复合+得分加权K3", "复合+K3极致集中+IC加权+得分加权(无EWM快衰减)",
    scoring="composite", k=3, n=30, ic_weighted=True, score_weighted=True,
)
R8_COMP_SW_K5 = _make_r8_cls(
    "R8_COMP_SW_K5", "CSI300 复合+得分加权K5", "复合+K5集中+IC加权+得分加权(无EWM快衰减)",
    scoring="composite", k=5, n=30, ic_weighted=True, score_weighted=True,
)

# Wave 9b: weekly turnover-budgeted fine-tuning (frozen-factor buffer-band swap)
# 月度全调之间加周度微调: 用冻结因子的当周截面重排, 缓冲带滞回(进N/出1.5N),
# 每周最多换 floor(N×n%) 只配对换仓 → 降换手 + 平滑超额曲线 (攻新通用目标).
# 基座选 2 个每年正超额 (COMP_SW_K10_EWM2 / COMP_CSN_SW_K5_EWM2) + 最高收益 (BLEND30_SW_K30).

# W9b-1: K10_EWM2 (唯一全正基座) × 三档 n%
R8_COMP_SW_K10_EWM2_W5 = _make_r8_cls(
    "R8_COMP_SW_K10_EWM2_W5", "CSI300 复合K10+周度微调5%", "复合+K10+EWM2+周度缓冲带微调(每周≤5%换手)",
    scoring="composite", k=10, n=30, ic_weighted=True, score_weighted=True, ewm_hl=2.0,
    weekly_adjust=True, n_pct=0.05,
)
R8_COMP_SW_K10_EWM2_W10 = _make_r8_cls(
    "R8_COMP_SW_K10_EWM2_W10", "CSI300 复合K10+周度微调10%", "复合+K10+EWM2+周度缓冲带微调(每周≤10%换手)",
    scoring="composite", k=10, n=30, ic_weighted=True, score_weighted=True, ewm_hl=2.0,
    weekly_adjust=True, n_pct=0.10,
)
R8_COMP_SW_K10_EWM2_W20 = _make_r8_cls(
    "R8_COMP_SW_K10_EWM2_W20", "CSI300 复合K10+周度微调20%", "复合+K10+EWM2+周度缓冲带微调(每周≤20%换手)",
    scoring="composite", k=10, n=30, ic_weighted=True, score_weighted=True, ewm_hl=2.0,
    weekly_adjust=True, n_pct=0.20,
)

# W9b-2: K5_CSN_EWM2 (第2个全正基座) × n=10
R8_COMP_CSN_SW_K5_EWM2_W10 = _make_r8_cls(
    "R8_COMP_CSN_SW_K5_EWM2_W10", "CSI300 复合归一K5+周度微调10%", "复合+横截面归一+K5+EWM2+周度缓冲带微调(≤10%)",
    scoring="composite", k=5, n=30, ic_weighted=True, score_weighted=True, ewm_hl=2.0,
    cs_normalize=True, weekly_adjust=True, n_pct=0.10,
)

# W9b-3: BLEND30_SW_K30 (最高收益 20.18% 但 2019负) × n=10 — 看周度能否平滑
R8_BLEND30_SW_K30_W10 = _make_r8_cls(
    "R8_BLEND30_SW_K30_W10", "CSI300 blend30 K30+周度微调10%", "30%ICIR+70%RetSharpe+K30+周度缓冲带微调(≤10%)",
    scoring="blend", k=30, n=30, ic_weighted=True, score_weighted=True, blend_alpha=0.3,
    weekly_adjust=True, n_pct=0.10,
)

# Wave 9c: buffer_monthly 降换手 — 月末也用缓冲带 (held 仍在1.5N区不卖)
# W9b 发现周度微调是收益增强器但换手上升; 用 buffer_monthly 把月度全调churn压下来,
# 看能否在保收益的同时真正降换手 (方向2 原意).

# W9c-1: 纯 buffer_monthly (无周度) — 隔离月度降churn效果
R8_COMP_SW_K10_EWM2_BM = _make_r8_cls(
    "R8_COMP_SW_K10_EWM2_BM", "CSI300 复合K10+月度缓冲带", "复合+K10+EWM2+月末缓冲带滞回降churn",
    scoring="composite", k=10, n=30, ic_weighted=True, score_weighted=True, ewm_hl=2.0,
    buffer_monthly=True,
)
R8_COMP_CSN_SW_K5_EWM2_BM = _make_r8_cls(
    "R8_COMP_CSN_SW_K5_EWM2_BM", "CSI300 复合归一K5+月度缓冲带", "复合+归一+K5+EWM2+月末缓冲带降churn",
    scoring="composite", k=5, n=30, ic_weighted=True, score_weighted=True, ewm_hl=2.0,
    cs_normalize=True, buffer_monthly=True,
)

# W9c-2: buffer_monthly + 周度微调 (组合: 低月度churn + 周度responsiveness)
R8_COMP_SW_K10_EWM2_BM_W10 = _make_r8_cls(
    "R8_COMP_SW_K10_EWM2_BM_W10", "CSI300 复合K10+月缓冲+周度10%", "复合+K10+EWM2+月末缓冲带+周度微调(≤10%)",
    scoring="composite", k=10, n=30, ic_weighted=True, score_weighted=True, ewm_hl=2.0,
    buffer_monthly=True, weekly_adjust=True, n_pct=0.10,
)
R8_COMP_CSN_SW_K5_EWM2_BM_W10 = _make_r8_cls(
    "R8_COMP_CSN_SW_K5_EWM2_BM_W10", "CSI300 复合归一K5+月缓冲+周度10%", "复合+归一+K5+EWM2+月末缓冲带+周度微调(≤10%)",
    scoring="composite", k=5, n=30, ic_weighted=True, score_weighted=True, ewm_hl=2.0,
    cs_normalize=True, buffer_monthly=True, weekly_adjust=True, n_pct=0.10,
)

# Wave 10: T+1 close 执行下的 n% 扫描 + 优秀策略增厚 (诚实执行口径)
# 所有 r8 现已 T+1 收盘成交 (信号T日 → T+1收盘填单); 本波验证周度增益在
# 现实执行下是否保留 + 找 n% 影响曲线 + 把微调推广到各波次冠军基座。

# W10a: n% 影响曲线 — 固定 COMP_SW_K10_EWM2_BM 基座, 扫 n%={3,5,10,15,20,30}%
#   (BM_W10 已存在 n=10; 这里补全曲线其余档位)
R8_COMP_SW_K10_EWM2_BM_W3 = _make_r8_cls(
    "R8_COMP_SW_K10_EWM2_BM_W3", "复合K10+月缓冲+周度3%", "复合+K10+EWM2+月缓冲+周度微调3%",
    scoring="composite", k=10, n=30, ic_weighted=True, score_weighted=True, ewm_hl=2.0,
    buffer_monthly=True, weekly_adjust=True, n_pct=0.03,
)
R8_COMP_SW_K10_EWM2_BM_W5 = _make_r8_cls(
    "R8_COMP_SW_K10_EWM2_BM_W5", "复合K10+月缓冲+周度5%", "复合+K10+EWM2+月缓冲+周度微调5%",
    scoring="composite", k=10, n=30, ic_weighted=True, score_weighted=True, ewm_hl=2.0,
    buffer_monthly=True, weekly_adjust=True, n_pct=0.05,
)
R8_COMP_SW_K10_EWM2_BM_W15 = _make_r8_cls(
    "R8_COMP_SW_K10_EWM2_BM_W15", "复合K10+月缓冲+周度15%", "复合+K10+EWM2+月缓冲+周度微调15%",
    scoring="composite", k=10, n=30, ic_weighted=True, score_weighted=True, ewm_hl=2.0,
    buffer_monthly=True, weekly_adjust=True, n_pct=0.15,
)
R8_COMP_SW_K10_EWM2_BM_W20 = _make_r8_cls(
    "R8_COMP_SW_K10_EWM2_BM_W20", "复合K10+月缓冲+周度20%", "复合+K10+EWM2+月缓冲+周度微调20%",
    scoring="composite", k=10, n=30, ic_weighted=True, score_weighted=True, ewm_hl=2.0,
    buffer_monthly=True, weekly_adjust=True, n_pct=0.20,
)
R8_COMP_SW_K10_EWM2_BM_W30 = _make_r8_cls(
    "R8_COMP_SW_K10_EWM2_BM_W30", "复合K10+月缓冲+周度30%", "复合+K10+EWM2+月缓冲+周度微调30%",
    scoring="composite", k=10, n=30, ic_weighted=True, score_weighted=True, ewm_hl=2.0,
    buffer_monthly=True, weekly_adjust=True, n_pct=0.30,
)
R8_COMP_SW_K10_EWM2_BM_W40 = _make_r8_cls(
    "R8_COMP_SW_K10_EWM2_BM_W40", "复合K10+月缓冲+周度40%", "复合+K10+EWM2+月缓冲+周度微调40%",
    scoring="composite", k=10, n=30, ic_weighted=True, score_weighted=True, ewm_hl=2.0,
    buffer_monthly=True, weekly_adjust=True, n_pct=0.40,
)
R8_COMP_SW_K10_EWM2_BM_W50 = _make_r8_cls(
    "R8_COMP_SW_K10_EWM2_BM_W50", "复合K10+月缓冲+周度50%", "复合+K10+EWM2+月缓冲+周度微调50%",
    scoring="composite", k=10, n=30, ic_weighted=True, score_weighted=True, ewm_hl=2.0,
    buffer_monthly=True, weekly_adjust=True, n_pct=0.50,
)

# W10b: 日频微调 — 同基座, 每日缓冲带换仓 (对比周度最优 n=30%=29.45%)
#   daily_n_pct=0.03→每日最多换1股; 0.07→2股. 日频比周度高频~5×.
R8_COMP_SW_K10_EWM2_BM_D1 = _make_r8_cls(
    "R8_COMP_SW_K10_EWM2_BM_D1", "复合K10+月缓冲+日频1股", "复合+K10+EWM2+月缓冲+日频微调(每日≤1股)",
    scoring="composite", k=10, n=30, ic_weighted=True, score_weighted=True, ewm_hl=2.0,
    buffer_monthly=True, daily_adjust=True, daily_n_pct=0.03,
)
R8_COMP_SW_K10_EWM2_BM_D2 = _make_r8_cls(
    "R8_COMP_SW_K10_EWM2_BM_D2", "复合K10+月缓冲+日频2股", "复合+K10+EWM2+月缓冲+日频微调(每日≤2股)",
    scoring="composite", k=10, n=30, ic_weighted=True, score_weighted=True, ewm_hl=2.0,
    buffer_monthly=True, daily_adjust=True, daily_n_pct=0.07,
)

# W10b: 优秀策略增厚 — 各波次冠军基座 + 月缓冲 + 周度10%, 对比基座(同T+1口径重跑)
R8_BLEND30_SW_K30_BM_W10 = _make_r8_cls(
    "R8_BLEND30_SW_K30_BM_W10", "blend30 K30+月缓冲+周度10%", "30%ICIR+70%收益夏普+K30+月缓冲+周度微调10%",
    scoring="blend", k=30, n=30, ic_weighted=True, score_weighted=True, blend_alpha=0.3,
    buffer_monthly=True, weekly_adjust=True, n_pct=0.10,
)
R8_ICIR_SW_K30_BM_W10 = _make_r8_cls(
    "R8_ICIR_SW_K30_BM_W10", "ICIR K30+月缓冲+周度10%", "ICIR12月+K30+月缓冲+周度微调10%",
    scoring="icir", k=30, n=30, ic_weighted=True, score_weighted=True,
    buffer_monthly=True, weekly_adjust=True, n_pct=0.10,
)
R8_COMP_SW_K15_BM_W10 = _make_r8_cls(
    "R8_COMP_SW_K15_BM_W10", "复合K15+月缓冲+周度10%", "复合+K15+月缓冲+周度微调10%",
    scoring="composite", k=15, n=30, ic_weighted=True, score_weighted=True,
    buffer_monthly=True, weekly_adjust=True, n_pct=0.10,
)

# ═══════════════════════════════════════════════════════════════════════
#  r8 end
# ═══════════════════════════════════════════════════════════════════════


# ═══════════════════════════════════════════════════════════════════════
#  r9 — 受限 AI 因子池 (43 槽位, panel_round="r9") 参数边界重探
#  基座 = r8 weekly 冠军 R8_COMP_SW_K10_EWM2_BM_W10 (composite/K10/N30/LB12/
#  EWM2/IC加权/得分加权/月缓冲/周度微调)。约束: hs300 / 月+周 T+1 close /
#  周度增量微调 n∈[10%,20%] / 窗口 2020-01~2026-06。
#  挑战: 池由 552→~40 全 AI 同质因子, K10 甜点/LB12 可能失效 → 重探边界。
# ═══════════════════════════════════════════════════════════════════════

def _mk_r9(code: str, desc: str, **kw):
    """r9 工厂封装: 固定 panel_round=r9 + 回测窗口 2020-01~2026-06。"""
    cls = _make_r8_cls(code, code, desc, panel_round="r9", **kw)
    cls.backtest_start_date = "2020-01-01"
    cls.backtest_end_date = "2026-06-12"
    cls.tags = {**getattr(cls, "tags", {}), "round": "r9", "pool": "ai43"}
    return cls


# 基座固定项 (composite + SW + BM + EWM2 + LB12 + N30 + IC加权)
_R9_BASE = dict(scoring="composite", n=30, lb=12, ic_weighted=True,
                score_weighted=True, ewm_hl=2.0, buffer_monthly=True)

# (code, 覆盖 kwargs) — 网格对 _R9_BASE 做差量覆盖
_R9_GRID = [
    # ── Wave 1: K 边界 (基座 + 周度 n=10%); 找 AI 池 K 甜点 ──
    ("R9_COMP_SW_K3_EWM2_BM_W10",  dict(k=3,  weekly_adjust=True, n_pct=0.10)),
    ("R9_COMP_SW_K5_EWM2_BM_W10",  dict(k=5,  weekly_adjust=True, n_pct=0.10)),
    ("R9_COMP_SW_K8_EWM2_BM_W10",  dict(k=8,  weekly_adjust=True, n_pct=0.10)),
    ("R9_COMP_SW_K10_EWM2_BM_W10", dict(k=10, weekly_adjust=True, n_pct=0.10)),  # = r8 冠军基座(r9池)
    ("R9_COMP_SW_K12_EWM2_BM_W10", dict(k=12, weekly_adjust=True, n_pct=0.10)),
    ("R9_COMP_SW_K15_EWM2_BM_W10", dict(k=15, weekly_adjust=True, n_pct=0.10)),
    ("R9_COMP_SW_K20_EWM2_BM_W10", dict(k=20, weekly_adjust=True, n_pct=0.10)),
    # 月度-only 基线 (隔离周度增益): K∈{5,10,15}
    ("R9_COMP_SW_K5_EWM2_BM",      dict(k=5)),
    ("R9_COMP_SW_K10_EWM2_BM",     dict(k=10)),
    ("R9_COMP_SW_K15_EWM2_BM",     dict(k=15)),
    # ── Wave 2: LB × EWM × scoring (K=8/10 邻域) ──
    ("R9_COMP_SW_K8_EWM2_BM_W10_LB6",  dict(k=8,  lb=6,  weekly_adjust=True, n_pct=0.10)),
    ("R9_COMP_SW_K10_EWM2_BM_W10_LB6", dict(k=10, lb=6,  weekly_adjust=True, n_pct=0.10)),
    ("R9_COMP_SW_K8_EWM2_BM_W10_LB9",  dict(k=8,  lb=9,  weekly_adjust=True, n_pct=0.10)),
    ("R9_COMP_SW_K10_EWM2_BM_W10_LB9", dict(k=10, lb=9,  weekly_adjust=True, n_pct=0.10)),
    ("R9_COMP_SW_K8_EWM4_BM_W10",  dict(k=8,  ewm_hl=4.0, weekly_adjust=True, n_pct=0.10)),
    ("R9_COMP_SW_K10_EWM4_BM_W10", dict(k=10, ewm_hl=4.0, weekly_adjust=True, n_pct=0.10)),
    ("R9_ICIR_SW_K10_BM_W10",      dict(k=10, scoring="icir", weekly_adjust=True, n_pct=0.10)),
    ("R9_BLEND30_SW_K10_BM_W10",   dict(k=10, scoring="blend", blend_alpha=0.3, weekly_adjust=True, n_pct=0.10)),
    # ── Wave 3: 周度 n%∈{15,20} + N∈{20,40} + dedup (AI 池高相关) ──
    ("R9_COMP_SW_K10_EWM2_BM_W15", dict(k=10, weekly_adjust=True, n_pct=0.15)),
    ("R9_COMP_SW_K10_EWM2_BM_W20", dict(k=10, weekly_adjust=True, n_pct=0.20)),
    ("R9_COMP_SW_K10_EWM2_BM_W10_N20", dict(k=10, n=20, weekly_adjust=True, n_pct=0.10)),
    ("R9_COMP_SW_K10_EWM2_BM_W10_N40", dict(k=10, n=40, weekly_adjust=True, n_pct=0.10)),
    ("R9_COMP_SW_K10_EWM2_BM_W10_DD9", dict(k=10, dedup_corr=0.9, weekly_adjust=True, n_pct=0.10)),
]

for _r9_code, _r9_kw in _R9_GRID:
    globals()[_r9_code] = _mk_r9(_r9_code, _r9_code, **{**_R9_BASE, **_r9_kw})

# ── Wave 4 (r9 精修): 组合"高K/去重 分散 + BLEND/n20 高收益"冲挑战档(30%)+base ──
# Wave1-3 发现: ① 同质 AI 池 K15-20 优于 r8 的 K10 (更多因子分散→streak↓ MDD↓);
# ② dedup_corr=0.9 是第二条分散路径 (K10+DD9 → 推荐+base); ③ BLEND30 达挑战收益
# (31.5%) 但 streak3; ④ n20 提收益降回撤但 streak3。Wave4 = 分散(高K/dedup) × 高收益
# (BLEND/n20/EWM4) 笛卡尔组合, 目标在保 streak≤2 下把超额年化推到 30%+。
_R9_GRID_W2 = [
    ("R9_BLEND30_SW_K10_BM_W10_DD9",     dict(scoring="blend", blend_alpha=0.3, k=10, dedup_corr=0.9, weekly_adjust=True, n_pct=0.10)),
    ("R9_BLEND30_SW_K15_BM_W10",         dict(scoring="blend", blend_alpha=0.3, k=15, weekly_adjust=True, n_pct=0.10)),
    ("R9_BLEND30_SW_K20_BM_W10",         dict(scoring="blend", blend_alpha=0.3, k=20, weekly_adjust=True, n_pct=0.10)),
    ("R9_BLEND30_SW_K20_BM_W10_DD9",     dict(scoring="blend", blend_alpha=0.3, k=20, dedup_corr=0.9, weekly_adjust=True, n_pct=0.10)),
    ("R9_BLEND30_SW_K15_BM_W20",         dict(scoring="blend", blend_alpha=0.3, k=15, weekly_adjust=True, n_pct=0.20)),
    ("R9_COMP_SW_K20_EWM2_BM_W10_DD9",   dict(k=20, dedup_corr=0.9, weekly_adjust=True, n_pct=0.10)),
    ("R9_COMP_SW_K15_EWM2_BM_W10_DD9",   dict(k=15, dedup_corr=0.9, weekly_adjust=True, n_pct=0.10)),
    ("R9_COMP_SW_K20_EWM2_BM_W20",       dict(k=20, weekly_adjust=True, n_pct=0.20)),
    ("R9_COMP_SW_K15_EWM2_BM_W20",       dict(k=15, weekly_adjust=True, n_pct=0.20)),
    ("R9_COMP_SW_K20_EWM2_BM_W20_DD9",   dict(k=20, dedup_corr=0.9, weekly_adjust=True, n_pct=0.20)),
    ("R9_COMP_SW_K10_EWM4_BM_W10_DD9",   dict(k=10, ewm_hl=4.0, dedup_corr=0.9, weekly_adjust=True, n_pct=0.10)),
    ("R9_BLEND30_SW_K15_BM_W10_DD9",     dict(scoring="blend", blend_alpha=0.3, k=15, dedup_corr=0.9, weekly_adjust=True, n_pct=0.10)),
]

for _r9_code, _r9_kw in _R9_GRID_W2:
    globals()[_r9_code] = _mk_r9(_r9_code, _r9_code, **{**_R9_BASE, **_r9_kw})

# ── Wave 5 (r9 增厚): 日度微调 D1/D2 + 日度共识平滑 CS ─────────────
# r8 在 594 新池发现日频 D2 反超周度 (AI 因子含日频信号), r9 纯 AI 池更强;
# 日度共识平滑: 月频选因子 → 日频聚合共识 → EMA(N日) 平滑 → 选股/微调;
# 基座: r9 挑战冠军 BLEND30_K15 + 推荐冠军 COMP_K15。
_R9_GRID_W5 = [
    # ── 日度微调 D1/D2 (替代周度; 月缓冲保留) ──
    ("R9_BLEND30_SW_K15_BM_D1",    dict(scoring="blend", blend_alpha=0.3, k=15,
                                        daily_adjust=True, daily_n_pct=0.03)),
    ("R9_BLEND30_SW_K15_BM_D2",    dict(scoring="blend", blend_alpha=0.3, k=15,
                                        daily_adjust=True, daily_n_pct=0.07)),
    ("R9_COMP_SW_K15_EWM2_BM_D1",  dict(k=15, daily_adjust=True, daily_n_pct=0.03)),
    ("R9_COMP_SW_K15_EWM2_BM_D2",  dict(k=15, daily_adjust=True, daily_n_pct=0.07)),
    # ── 日度共识平滑 CS3/5/10 (D2 基座 × EMA 3/5/10日窗口) ──
    ("R9_BLEND30_SW_K15_BM_D2_CS3",  dict(scoring="blend", blend_alpha=0.3, k=15,
                                           daily_adjust=True, daily_n_pct=0.07,
                                           consensus_smooth=3)),
    ("R9_BLEND30_SW_K15_BM_D2_CS5",  dict(scoring="blend", blend_alpha=0.3, k=15,
                                           daily_adjust=True, daily_n_pct=0.07,
                                           consensus_smooth=5)),
    ("R9_BLEND30_SW_K15_BM_D2_CS10", dict(scoring="blend", blend_alpha=0.3, k=15,
                                           daily_adjust=True, daily_n_pct=0.07,
                                           consensus_smooth=10)),
    ("R9_COMP_SW_K15_EWM2_BM_D2_CS3",  dict(k=15, daily_adjust=True, daily_n_pct=0.07,
                                             consensus_smooth=3)),
    ("R9_COMP_SW_K15_EWM2_BM_D2_CS5",  dict(k=15, daily_adjust=True, daily_n_pct=0.07,
                                             consensus_smooth=5)),
    ("R9_COMP_SW_K15_EWM2_BM_D2_CS10", dict(k=15, daily_adjust=True, daily_n_pct=0.07,
                                             consensus_smooth=10)),
]

for _r9_code, _r9_kw in _R9_GRID_W5:
    globals()[_r9_code] = _mk_r9(_r9_code, _r9_code, **{**_R9_BASE, **_r9_kw})

# ═══════════════════════════════════════════════════════════════════════
#  r9 end
# ═══════════════════════════════════════════════════════════════════════


# ═══════════════════════════════════════════════════════════════════════
#  r10: universe_first 澄清研究 — 逐调仓日开头约束 CSI300 + 池内 zscore
# ═══════════════════════════════════════════════════════════════════════
# 对照实验: r9 全市场口径 (因子动量 IC / 个股共识 rank 都算全 A 股, 选股末端才
# 取 300 子集) vs r10 池内口径 (universe_first=True: 逐调仓日开头就把截面约束到
# CSI300, 各因子在池内做 zscore 标准化替代全市场 rank pct → 因子动量 IC 与个股
# 共识都在 300 池内计算)。复用 r9 panel (全市场 score, 池内切片在消费端)。
# 基座: r9 两个对照策略 BLEND30_SW_K15 (W20 周度微调 / D1 日度微调), 参数对齐。

def _mk_r10_uf(code: str, desc: str, **kw):
    """r10 universe_first 工厂: 复用 r9 panel 数据 + universe_first=True。"""
    cls = _make_r8_cls(code, code, desc, panel_round="r9",
                       universe_first=True, **kw)
    cls.backtest_start_date = "2020-01-01"
    cls.backtest_end_date = "2026-06-12"
    cls.tags = {**getattr(cls, "tags", {}), "round": "r10",
                "pool": "ai43", "universe_first": "true"}
    return cls


# 基座固定项同 r9 (composite + SW + BM + EWM2 + LB12 + N30 + IC加权)
_R10_BASE = dict(scoring="composite", n=30, lb=12, ic_weighted=True,
                 score_weighted=True, ewm_hl=2.0, buffer_monthly=True)

# universe_first 对照: 参数严格对齐 R9_BLEND30_SW_K15_BM_W20 / _D1
_R10_UF_GRID = [
    ("R10_UF_BLEND30_SW_K15_BM_W20", dict(scoring="blend", blend_alpha=0.3, k=15,
                                          weekly_adjust=True, n_pct=0.20)),
    ("R10_UF_BLEND30_SW_K15_BM_D1",  dict(scoring="blend", blend_alpha=0.3, k=15,
                                          daily_adjust=True, daily_n_pct=0.03)),
]

for _r10_code, _r10_kw in _R10_UF_GRID:
    globals()[_r10_code] = _mk_r10_uf(_r10_code, _r10_code, **{**_R10_BASE, **_r10_kw})


# ── r10 解耦实验: 把 universe_first 拆成两条正交轴单独验证 ──────────────
# A 轴 (ic_universe_first): 因子动量 IC/fret 是否在 CSI300 池内计算;
# B 轴 (consensus_mode): mkt_pct (全市场rank) / pool_pct (池内rank) / pool_zscore.
# 网格: r9=A1B1(全市场IC+全市场pct), UF=A2B3(池内IC+池内zscore).
# 本组隔离单变量: ICPOOL=A2B1 / CONSPOOL=A1B2 / BOTHPOOL=A2B2 (纯净池内, 无zscore)。
def _mk_r10(code: str, desc: str, **kw):
    """r10 解耦工厂: 复用 r9 panel, A/B 轴由 kw 显式指定。"""
    cls = _make_r8_cls(code, code, desc, panel_round="r9", **kw)
    cls.backtest_start_date = "2020-01-01"
    cls.backtest_end_date = "2026-06-12"
    cls.tags = {**getattr(cls, "tags", {}), "round": "r10", "pool": "ai43"}
    return cls


_R10_DECOMP_GRID = [
    # A2B1: 仅 IC 池内 (隔离假设① — 300 策略用 300 池检验因子)
    ("R10_ICPOOL_BLEND30_SW_K15_BM_W20",  dict(ic_universe_first=True, consensus_mode="mkt_pct",
                                               scoring="blend", blend_alpha=0.3, k=15, weekly_adjust=True, n_pct=0.20)),
    ("R10_ICPOOL_BLEND30_SW_K15_BM_D1",   dict(ic_universe_first=True, consensus_mode="mkt_pct",
                                               scoring="blend", blend_alpha=0.3, k=15, daily_adjust=True, daily_n_pct=0.03)),
    # A1B2: 仅共识池内 rank pct (隔离假设② — 池内重排, 无 zscore)
    ("R10_CONSPOOL_BLEND30_SW_K15_BM_W20", dict(ic_universe_first=False, consensus_mode="pool_pct",
                                                scoring="blend", blend_alpha=0.3, k=15, weekly_adjust=True, n_pct=0.20)),
    ("R10_CONSPOOL_BLEND30_SW_K15_BM_D1",  dict(ic_universe_first=False, consensus_mode="pool_pct",
                                                scoring="blend", blend_alpha=0.3, k=15, daily_adjust=True, daily_n_pct=0.03)),
    # A2B2: 两者池内 + rank pct (纯净池内, 无 zscore 肥尾污染)
    ("R10_BOTHPOOL_BLEND30_SW_K15_BM_W20", dict(ic_universe_first=True, consensus_mode="pool_pct",
                                                scoring="blend", blend_alpha=0.3, k=15, weekly_adjust=True, n_pct=0.20)),
    ("R10_BOTHPOOL_BLEND30_SW_K15_BM_D1",  dict(ic_universe_first=True, consensus_mode="pool_pct",
                                                scoring="blend", blend_alpha=0.3, k=15, daily_adjust=True, daily_n_pct=0.03)),
]

for _r10_code, _r10_kw in _R10_DECOMP_GRID:
    globals()[_r10_code] = _mk_r10(_r10_code, _r10_code, **{**_R10_BASE, **_r10_kw})


# ── r10 关键小切口: 全市场 zscore (A1B'zscore) ─────────────────────────
# 解耦实验+对抗验证结论: 池内化(A2)无稳健增益, 但"rank→zscore 保留幅度信息"是
# 唯一有理论支撑的方向。本组隔离它: A 轴仍全市场IC(同r9), 仅把共识 B 轴从
# 全市场 rank pct 换成全市场 zscore — 检验"保幅度"假设是否独立于失败的池内化成立。
_R10_MKTZ_GRID = [
    ("R10_MKTZ_BLEND30_SW_K15_BM_W20", dict(ic_universe_first=False, consensus_mode="mkt_zscore",
                                            scoring="blend", blend_alpha=0.3, k=15, weekly_adjust=True, n_pct=0.20)),
    ("R10_MKTZ_BLEND30_SW_K15_BM_D1",  dict(ic_universe_first=False, consensus_mode="mkt_zscore",
                                            scoring="blend", blend_alpha=0.3, k=15, daily_adjust=True, daily_n_pct=0.03)),
]

for _r10_code, _r10_kw in _R10_MKTZ_GRID:
    globals()[_r10_code] = _mk_r10(_r10_code, _r10_code, **{**_R10_BASE, **_r10_kw})


# ═══════════════════════════════════════════════════════════════════════
#  r11: 因子动量算子对比 (MKTZ 口径 — 全市场 zscore 共识, 沿用 r10 最优口径)
# ═══════════════════════════════════════════════════════════════════════
# 固定 r10 MKTZ 口径 (mkt_zscore 共识) + K15 + BM + SW, 仅变因子动量打分算法,
# 对比三种动量算子对策略的影响:
#   ICIRSHARP (原 COMP/composite): 0.4·ICIR + 0.3·EWM夏普 + 0.3·IC均值×20
#   ICSHARP   (原 BLEND/blend):    0.3·ICIR + 0.7·因子多空Sharpe(mean/std)
#   ICCALMAR  (新 blend_calmar):   0.3·ICIR + 0.7·因子多空Calmar(mean/|MDD|)  ← 比例对齐 ICSHARP
# 注: R11_ICSHARP_*_W20/D1 配置上等同 R10_MKTZ_BLEND30_*, 复跑作一致性校验。
def _mk_r11(code: str, desc: str, **kw):
    """r11 工厂: 复用 r9 panel + MKTZ 口径, round=r11。"""
    cls = _make_r8_cls(code, code, desc, panel_round="r9", **kw)
    cls.backtest_start_date = "2020-01-01"
    cls.backtest_end_date = "2026-06-12"
    cls.tags = {**getattr(cls, "tags", {}), "round": "r11",
                "pool": "ai43", "consensus": "mkt_zscore"}
    return cls


# 固定项: K15 + N30 + LB12 + IC加权 + SW得分加权 + BM月缓冲 + MKTZ全市场zscore共识
_R11_BASE = dict(n=30, k=15, lb=12, ic_weighted=True, score_weighted=True,
                 buffer_monthly=True, consensus_mode="mkt_zscore")

_R11_GRID = [
    # ICIRSHARP (原 COMP)
    ("R11_ICIRSHARP_SW_K15_BM_W20", dict(scoring="composite", ewm_hl=2.0,
                                         weekly_adjust=True, n_pct=0.20)),
    ("R11_ICIRSHARP_SW_K15_BM_D1",  dict(scoring="composite", ewm_hl=2.0,
                                         daily_adjust=True, daily_n_pct=0.03)),
    # ICSHARP (原 BLEND α=0.3)
    ("R11_ICSHARP_SW_K15_BM_W20",   dict(scoring="blend", blend_alpha=0.3,
                                         weekly_adjust=True, n_pct=0.20)),
    ("R11_ICSHARP_SW_K15_BM_D1",    dict(scoring="blend", blend_alpha=0.3,
                                         daily_adjust=True, daily_n_pct=0.03)),
    # ICCALMAR (新 blend_calmar α=0.3, 对齐 ICSHARP 比例)
    ("R11_ICCALMAR_SW_K15_BM_W20",  dict(scoring="blend_calmar", blend_alpha=0.3,
                                         weekly_adjust=True, n_pct=0.20)),
    ("R11_ICCALMAR_SW_K15_BM_D1",   dict(scoring="blend_calmar", blend_alpha=0.3,
                                         daily_adjust=True, daily_n_pct=0.03)),
]

for _r11_code, _r11_kw in _R11_GRID:
    globals()[_r11_code] = _mk_r11(_r11_code, _r11_code, **{**_R11_BASE, **_r11_kw})


# ═══════════════════════════════════════════════════════════════════════
#  r12: 标准化网格 (16 = 2 universe × 2 动量 × 2 SW × 2 微调, 持续跟踪基线)
# ═══════════════════════════════════════════════════════════════════════
# 固定 r10/r11 收敛口径: MKTZ 全市场zscore共识 + K15 + N30 + LB12 + BM1.5月缓冲 +
# CSN截面标准化 + IC加权。变量: universe{沪深300, 中证800} × 动量{ICSHARP30, ICCALMAR30}
# × SW{得分加权 on/off} × 微调{W20周度, D1日度}。微调调入个股 SW=true 按 score+可用仓位加权。
# 中证800 = 000300 ∪ 000905 成分 (r9 SPEC 口径), benchmark 000906.SH。复用 r9 panel。
def _mk_r12(code: str, desc: str, **kw):
    """r12 工厂: 复用 r9 panel + 标准化口径, round=r12。"""
    cls = _make_r8_cls(code, code, desc, panel_round="r9", **kw)
    cls.backtest_start_date = "2020-01-01"
    cls.backtest_end_date = "2026-06-12"
    cls.tags = {**getattr(cls, "tags", {}), "round": "r12", "pool": "ai43"}
    return cls


# 固定项: ICCALMAR30 + SW + K15 + N30 + LB12 + MKTZ口径 + BM(buffer_monthly,1.5x) + CSN + IC加权
# 变量: universe{沪深300, 中证800, 中证1800, 全A} × 微调{W10周度, D1日度} = 8 策略。
# universe 宽度递增对比: 300→800→1800→全A, MKTZ 全市场zscore 共识在不同股池的表现。
# 1800/allA 股票池更宽, TOPN 放大到 100 (300/800 保持 30)。
_R12_BASE = dict(k=15, lb=12, ic_weighted=True, buffer_monthly=True,
                 cs_normalize=True, consensus_mode="mkt_zscore",
                 score_weighted=True, scoring="blend_calmar", blend_alpha=0.3)

_R12_UNIVERSE = [("300", "csi300", 30), ("800", "csi800", 30),
                 ("1800", "csi1800", 100), ("allA", "allA", 100)]
_R12_TUNE = [("W10", dict(weekly_adjust=True, n_pct=0.10)),
             ("D1", dict(daily_adjust=True, daily_n_pct=0.03))]

_R12_GRID = []
for _u_tag, _u_reg, _u_n in _R12_UNIVERSE:
    for _t_tag, _t_kw in _R12_TUNE:
        _code = f"R12_{_u_tag}_ICCALMAR_SW_K15_BM_{_t_tag}"
        _kw = {**_R12_BASE, "n": _u_n, "universe": _u_reg, **_t_kw}
        _R12_GRID.append((_code, _kw))

for _r12_code, _r12_kw in _R12_GRID:
    globals()[_r12_code] = _mk_r12(_r12_code, _r12_code, **_r12_kw)


# ══════════════════════════════════════════════════════════════════════
#  r13: 因子动量四维评分网格 (IC / Sharpe / Calmar / Monotonicity)
#  宇宙: CSI300     基准: 沪深300     微调: W10
#  评分方式: multi_blend — 各维度 z-normalize 后加权合成
#  网格:
#    Phase 1 — 4 solo (各维度独立贡献)
#    Phase 2 — 6 pairwise × 3 ratios (30/70, 50/50, 70/30)
#    Phase 3 — 4 triple (equal 1/3) + 1 quad (equal 1/4)
#  其余参数复用 R12 基准: K15, LB12, IC加权, BM, CSN, MKTZ, SW
#  产物: rounds/r13/strategies/<code>/
# ══════════════════════════════════════════════════════════════════════

def _mk_r13(code: str, desc: str, **kw):
    """r13 工厂: 复用 r9 panel, multi_blend scoring, round=r13。"""
    cls = _make_r8_cls(code, code, desc, panel_round="r9", **kw)
    cls.backtest_start_date = "2020-01-01"
    cls.backtest_end_date = "2026-06-18"
    cls.tags = {**getattr(cls, "tags", {}), "round": "r13", "pool": "ai43"}
    return cls


_R13_BASE = dict(k=15, lb=12, ic_weighted=True, buffer_monthly=True,
                 cs_normalize=True, consensus_mode="mkt_zscore",
                 score_weighted=True, scoring="multi_blend",
                 n=30, universe="csi300",
                 weekly_adjust=True, n_pct=0.10)

_R13_GRID = []

# Phase 1 — Solo (each dimension alone)
for _dim, _wkw in [
    ("IC",    dict(w_ic=1.0)),
    ("SH",    dict(w_sharpe=1.0)),
    ("CAL",   dict(w_calmar=1.0)),
    ("MO",    dict(w_mono=1.0)),
]:
    _code = f"R13_SOLO_{_dim}"
    _R13_GRID.append((_code, {**_R13_BASE, **_wkw}))

# Phase 2 — Pairwise at 30/70, 50/50, 70/30
_DIMS = [("IC", "w_ic"), ("SH", "w_sharpe"), ("CAL", "w_calmar"), ("MO", "w_mono")]
for _i in range(len(_DIMS)):
    for _j in range(_i + 1, len(_DIMS)):
        _na, _ka = _DIMS[_i]
        _nb, _kb = _DIMS[_j]
        for _pa, _pb in [(30, 70), (50, 50), (70, 30)]:
            _code = f"R13_{_na}{_pa}{_nb}{_pb}"
            _wkw = {_ka: _pa / 100.0, _kb: _pb / 100.0}
            _R13_GRID.append((_code, {**_R13_BASE, **_wkw}))

# Phase 3 — Triple (equal 1/3 each)
for _skip in range(4):
    _parts = [d for idx, d in enumerate(_DIMS) if idx != _skip]
    _code = "R13_" + "_".join(p[0] for p in _parts) + "_EQ"
    _wkw = {p[1]: 1.0 / 3.0 for p in _parts}
    _R13_GRID.append((_code, {**_R13_BASE, **_wkw}))

# Phase 4 — Quad (equal 1/4)
_R13_GRID.append(("R13_ALL4_EQ", {**_R13_BASE,
                                   "w_ic": 0.25, "w_sharpe": 0.25,
                                   "w_calmar": 0.25, "w_mono": 0.25}))

for _r13_code, _r13_kw in _R13_GRID:
    globals()[_r13_code] = _mk_r13(_r13_code, _r13_code, **_r13_kw)


# ══════════════════════════════════════════════════════════════════════
#  r14: IC-Sharpe vs Sharpe-Calmar 全 universe 对比
#  R13 结论: IC+Sharpe 50/50 (calmar 2.26) 和 Sharpe+Calmar 50/50 (calmar 2.14)
#  是四维网格中最优的两个组合, 现扩展到 R12 参数组做交叉验证:
#    universe: [csi300, csi800, csi1800, allA]
#    adjust:   [W10 (周度10%), D1 (日度3%)]
#    scoring:  [IC-Sharpe 50/50, Sharpe-Calmar 50/50]
#  共 4 × 2 × 2 = 16 个策略
#  其余参数复用 R12 基准: K15, LB12, IC加权, BM, CSN, MKTZ, SW
# ══════════════════════════════════════════════════════════════════════

def _mk_r14(code: str, desc: str, **kw):
    """r14 工厂: 复用 r9 panel, multi_blend scoring, round=r14。"""
    cls = _make_r8_cls(code, code, desc, panel_round="r9", **kw)
    cls.backtest_start_date = "2020-01-01"
    cls.backtest_end_date = "2026-06-18"
    cls.tags = {**getattr(cls, "tags", {}), "round": "r14", "pool": "ai43"}
    return cls


_R14_BASE = dict(k=15, lb=12, ic_weighted=True, buffer_monthly=True,
                 cs_normalize=True, consensus_mode="mkt_zscore",
                 score_weighted=True, scoring="multi_blend")

_R14_UNIVERSE = [("300", "csi300", 30), ("800", "csi800", 30),
                 ("1800", "csi1800", 100), ("allA", "allA", 100)]
_R14_TUNE = [("W10", dict(weekly_adjust=True, n_pct=0.10)),
             ("D1", dict(daily_adjust=True, daily_n_pct=0.03))]
_R14_SCORING = [("ICSH", dict(w_ic=0.5, w_sharpe=0.5)),
                ("SHCAL", dict(w_sharpe=0.5, w_calmar=0.5))]

_R14_GRID = []
for _u_tag, _u_reg, _u_n in _R14_UNIVERSE:
    for _t_tag, _t_kw in _R14_TUNE:
        for _s_tag, _s_kw in _R14_SCORING:
            _code = f"R14_{_u_tag}_{_s_tag}_{_t_tag}"
            _kw = {**_R14_BASE, "n": _u_n, "universe": _u_reg, **_t_kw, **_s_kw}
            _R14_GRID.append((_code, _kw))

for _r14_code, _r14_kw in _R14_GRID:
    globals()[_r14_code] = _mk_r14(_r14_code, _r14_code, **_r14_kw)


# ══════════════════════════════════════════════════════════════════════
#  r15: staleness 实盘对齐 (单配置受控对比, 见 SPEC §8 v0.8.0)
# ══════════════════════════════════════════════════════════════════════
# 基底 = R12_300_ICCALMAR_SW_K15_BM_W10 (ICCALMAR α0.3 / 沪深300 / W10 周度微调10% /
# K15 / N30 / LB12 / MKTZ / BM1.5 / CSN / SW / IC加权); 唯一变量 stale_threshold_days。
# STALE0 (None) = R12 基线复现 (仅 IC 点数门); STALE22 = 22 交易日 PIT 活跃因子门
# (对齐 standalone factor_momentum_r12)。两类同批回测对比 staleness 净影响。
def _mk_r15(code: str, desc: str, **kw):
    """r15 工厂: 复用 r9 panel + R12 标准化口径 + staleness 参数, round=r15。"""
    cls = _make_r8_cls(code, code, desc, panel_round="r9", **kw)
    cls.backtest_start_date = "2020-01-01"
    cls.backtest_end_date = "2026-06-12"
    cls.tags = {**getattr(cls, "tags", {}), "round": "r15", "pool": "ai43"}
    return cls


_R15_BASE = {**_R12_BASE, "n": 30, "universe": "csi300",
             "weekly_adjust": True, "n_pct": 0.10}

R15_300_ICCALMAR_SW_K15_BM_W10_STALE0 = _mk_r15(
    "R15_300_ICCALMAR_SW_K15_BM_W10_STALE0",
    "ICCALMAR/300/W10 staleness off (R12基线复现)",
    **_R15_BASE, stale_threshold_days=None)
R15_300_ICCALMAR_SW_K15_BM_W10_STALE22 = _mk_r15(
    "R15_300_ICCALMAR_SW_K15_BM_W10_STALE22",
    "ICCALMAR/300/W10 staleness 22交易日 (对齐 standalone)",
    **_R15_BASE, stale_threshold_days=22)
