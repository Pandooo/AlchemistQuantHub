"""buyback_cancel_intensity — 注销回购强度因子 12 变体网格 (r6, v0.6.0).

SPEC: factor/panyue/buyback_cancel_intensity/SPEC.md
网格: W12=250d × 口径{GILD★, FACT, INT✗, WIND◇} × 增强{RAW, DPB, (XFCF/XFD 限米筐)}

★ r6 口径状态 (2026-06-12 巨潮金标准对账 + Wind 断更, SPEC 0.6.0):
    GILD★ = 权威生产口径 (聚源 LC_Buyback, matrix v2: 人民币+实施完成严格过滤)
    FACT  = 米筐对照口径 (write_off_date 锚定, PIT 安全; 2026 回填滞后)
    INT✗  = **作废勿用** — 米筐完成行 date=方案首公告日且 procedure/金额为终态回填
            → 方案公告日使用终态金额 = 双重前视, IC 0.085 为前视假象
    WIND◇ = 存档对照 (落地库断更, 水位 2025-01-25, 不再采购)

因子值语义 (SPEC 4.1):
    base = 窗口内有效注销回购金额合计(元) / 总市值(元)    # 窗口 sum=0 → NaN (事件池外)
    RAW  = base
    DPB  = base / PB           (PB<=0 → NaN)
    XFCF = base × CFO_TTM/MV   (FCFY<0 → 因子为负, 现金流差减分 — 保留符号, SPEC 4.4)
    XFD  = base × FCFY / PB

★ CFO 消费修复 (0.3.0, r1/r2 含 CFO 因子结果作废的根因):
    双 index matrix 普通扁平化后每行只含"当天披露的公司" — Dependency(window=1)+iloc[-1]
    拿到的是披露日历切片而非"每家公司最新可见值"。必须 sparse_ffill=True
    (内部走 load_state_panel PIT as-of 展开, 每日每公司=最新可见 TTM)。

数据 (SPEC 5): 口径化宽表 (date×symbol 当日注销金额, 已密集化) + PB/MV 日频快照 + CFO PIT。
单位: 金额/CFO_TTM 元, s_val_mv 万元 → ×1e4。
后处理: 事件池内 MAD winsorize 3σ + rank 标准化。
"""

from __future__ import annotations

from quant_core.factor import (
    MAD_WINSORIZE_3SIGMA,
    STANDARDIZE_RANK,
    BaseFactor,
    Dependency,
)

_W12 = 250   # ≈12 个月交易日 (SPEC 3 window_months=12)

# ⚠ 上游 matrix 已删除 (2026-09-18): `whf_cn_eq_stock_profit_1d_cfo_ttm`, `wind_cn_eq_stock_buyback_1d_cancel_amount`, `wind_cn_eq_stock_valinfo_1d_s_val_mv`
#   原建自上一代 wind raw (wind_legacy), 该 raw 已退役删除, matrix 类与产物一并移除。
#   需要这些数据就基于新的 wind 原表镜像 (.data/raw/wind/, 90 张表) 重建 matrix ——
#   不要直接复用旧名字, 旧口径的列轴本身是错的 (旧 raw 导出时做过 WHERE 裁剪)。
_AMT_FACT = "ricequant_cn_eq_stock_buyback_1d_cancel_amount_fact"
_AMT_INT = "ricequant_cn_eq_stock_buyback_1d_cancel_amount_int"
_PB = "gild_cn_eq_stock_valuation_1d_pb"
_MV = "wind_cn_eq_stock_valinfo_1d_s_val_mv"
_CFO = "whf_cn_eq_stock_profit_1d_cfo_ttm"

_POST = (MAD_WINSORIZE_3SIGMA, STANDARDIZE_RANK)


def _base_intensity(data, amt_field):
    """窗口累计注销金额 / 总市值; 无事件 (sum=0) → NaN (SPEC 4.1 事件池语义)."""
    amt = data[amt_field].sum()                # skipna sum over window rows
    amt = amt.where(amt > 0)                   # 0 → NaN: 事件池外
    mv_yuan = data[_MV].iloc[-1] * 1e4         # 万元 → 元 (SPEC 5 单位陷阱)
    return amt / mv_yuan.where(mv_yuan > 0)


def _pb_valid(data):
    pb = data[_PB].iloc[-1]
    return pb.where(pb > 0)                    # PB<=0 资不抵债 → NaN (SPEC 4.4)


def _fcfy(data):
    cfo = data[_CFO].iloc[-1]                  # sparse_ffill 展开后: 每公司最新可见 TTM (元)
    mv_yuan = data[_MV].iloc[-1] * 1e4
    return cfo / mv_yuan.where(mv_yuan > 0)    # 保留负值 (SPEC 4.4 符号语义)


# ───────────────────────── FACT 事实口径 ─────────────────────────
class Factor(BaseFactor):
    """主因子: W12 事实口径 RAW (策略 persistent_buyback_cancel 排序键的因子形态)."""

    factor_code = "BBC_W12_FACT_RAW"
    factor_name = "注销回购强度因子"
    author = "panyue"
    version = "0.3.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "12月窗口已完成注销回购金额/总市值, 事件池内 NaN 评价"
    origin = "self_built"
    dependencies = (
        Dependency(_AMT_FACT, window=_W12),
        Dependency(_MV, window=1),
    )
    post_processing = _POST

    def calc(self, data):
        return _base_intensity(data, _AMT_FACT)


class FactorW12FactDpb(BaseFactor):
    factor_code = "BBC_W12_FACT_DPB"
    factor_name = "注销回购强度除PB"
    author = "panyue"
    version = "0.3.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "12月事实口径注销强度/PB, 低估值放大"
    origin = "self_built"
    dependencies = (
        Dependency(_AMT_FACT, window=_W12),
        Dependency(_MV, window=1),
        Dependency(_PB, window=1),
    )
    post_processing = _POST

    def calc(self, data):
        return _base_intensity(data, _AMT_FACT) / _pb_valid(data)


class FactorW12FactXfcf(BaseFactor):
    factor_code = "BBC_W12_FACT_XFCF"
    factor_name = "注销回购强度乘现金流收益率"
    author = "panyue"
    version = "0.3.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "12月事实口径注销强度*CFO_TTM/市值, 现金流验证 (sparse_ffill 修复版)"
    origin = "self_built"
    dependencies = (
        Dependency(_AMT_FACT, window=_W12),
        Dependency(_MV, window=1),
        Dependency(_CFO, window=1, sparse_ffill=True),
    )
    post_processing = _POST

    def calc(self, data):
        return _base_intensity(data, _AMT_FACT) * _fcfy(data)


class FactorW12FactXfd(BaseFactor):
    factor_code = "BBC_W12_FACT_XFD"
    factor_name = "注销回购强度乘现金流除PB"
    author = "panyue"
    version = "0.3.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "12月事实口径注销强度*FCFY/PB, 双重增强 (sparse_ffill 修复版)"
    origin = "self_built"
    dependencies = (
        Dependency(_AMT_FACT, window=_W12),
        Dependency(_MV, window=1),
        Dependency(_PB, window=1),
        Dependency(_CFO, window=1, sparse_ffill=True),
    )
    post_processing = _POST

    def calc(self, data):
        return _base_intensity(data, _AMT_FACT) * _fcfy(data) / _pb_valid(data)


# ──────────── INT 意图口径 (✗ r6 作废 — 双重前视, 仅留审计对照, 勿入池) ────────────
class FactorW12IntRaw(BaseFactor):
    factor_code = "BBC_W12_INT_RAW"
    factor_name = "注销回购强度意图口径"
    author = "panyue"
    version = "0.3.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "12月窗口公布注销回购金额/总市值 (完成公告日锚定)"
    origin = "self_built"
    dependencies = (
        Dependency(_AMT_INT, window=_W12),
        Dependency(_MV, window=1),
    )
    post_processing = _POST

    def calc(self, data):
        return _base_intensity(data, _AMT_INT)


class FactorW12IntDpb(BaseFactor):
    factor_code = "BBC_W12_INT_DPB"
    factor_name = "注销回购强度除PB意图口径"
    author = "panyue"
    version = "0.3.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "12月意图口径注销强度/PB"
    origin = "self_built"
    dependencies = (
        Dependency(_AMT_INT, window=_W12),
        Dependency(_MV, window=1),
        Dependency(_PB, window=1),
    )
    post_processing = _POST

    def calc(self, data):
        return _base_intensity(data, _AMT_INT) / _pb_valid(data)


class FactorW12IntXfcf(BaseFactor):
    factor_code = "BBC_W12_INT_XFCF"
    factor_name = "注销回购强度乘现金流意图口径"
    author = "panyue"
    version = "0.3.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "12月意图口径注销强度*CFO_TTM/市值 (sparse_ffill 修复版)"
    origin = "self_built"
    dependencies = (
        Dependency(_AMT_INT, window=_W12),
        Dependency(_MV, window=1),
        Dependency(_CFO, window=1, sparse_ffill=True),
    )
    post_processing = _POST

    def calc(self, data):
        return _base_intensity(data, _AMT_INT) * _fcfy(data)


class FactorW12IntXfd(BaseFactor):
    factor_code = "BBC_W12_INT_XFD"
    factor_name = "注销回购强度乘现金流除PB意图口径"
    author = "panyue"
    version = "0.3.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "12月意图口径注销强度*FCFY/PB (sparse_ffill 修复版)"
    origin = "self_built"
    dependencies = (
        Dependency(_AMT_INT, window=_W12),
        Dependency(_MV, window=1),
        Dependency(_PB, window=1),
        Dependency(_CFO, window=1, sparse_ffill=True),
    )
    post_processing = _POST

    def calc(self, data):
        return _base_intensity(data, _AMT_INT) * _fcfy(data) / _pb_valid(data)


# ───── GILD 聚源权威生产口径 (★ r6 定版; matrix v2 人民币+实施完成严格过滤) ─────
_AMT_GILD = "gild_cn_eq_stock_buyback_1d_cancel_amount"


class FactorW12GildRaw(BaseFactor):
    factor_code = "BBC_W12_GILD_RAW"
    factor_name = "注销回购强度聚源口径"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "12月窗口聚源口径注销回购金额/总市值 (注销公告书发布日锚定+结构化目的码)"
    origin = "self_built"
    dependencies = (
        Dependency(_AMT_GILD, window=_W12),
        Dependency(_MV, window=1),
    )
    post_processing = _POST

    def calc(self, data):
        return _base_intensity(data, _AMT_GILD)


class FactorW12GildDpb(BaseFactor):
    factor_code = "BBC_W12_GILD_DPB"
    factor_name = "注销回购强度除PB聚源口径"
    author = "panyue"
    version = "0.4.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "12月聚源口径注销强度/PB (权威口径×最优增强)"
    origin = "self_built"
    dependencies = (
        Dependency(_AMT_GILD, window=_W12),
        Dependency(_MV, window=1),
        Dependency(_PB, window=1),
    )
    post_processing = _POST

    def calc(self, data):
        return _base_intensity(data, _AMT_GILD) / _pb_valid(data)


# ───── WIND 口径 (◇ r6 存档对照 — 落地库断更水位 2025-01-25, 不再采购) ─────
_AMT_WIND = "wind_cn_eq_stock_buyback_1d_cancel_amount"


class FactorW12WindRaw(BaseFactor):
    factor_code = "BBC_W12_WIND_RAW"
    factor_name = "注销回购强度Wind口径"
    author = "panyue"
    version = "0.5.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "12月Wind口径注销回购金额/总市值 (结构化目的码×完成公告日锚定; 数据止2025-01)"
    origin = "self_built"
    dependencies = (
        Dependency(_AMT_WIND, window=_W12),
        Dependency(_MV, window=1),
    )
    post_processing = _POST

    def calc(self, data):
        return _base_intensity(data, _AMT_WIND)


class FactorW12WindDpb(BaseFactor):
    factor_code = "BBC_W12_WIND_DPB"
    factor_name = "注销回购强度除PBWind口径"
    author = "panyue"
    version = "0.5.0"
    category = "other"
    market = "CN_STOCK"
    frequency = "D"
    description = "12月Wind口径注销强度/PB (杂交口径×最优增强; 数据止2025-01)"
    origin = "self_built"
    dependencies = (
        Dependency(_AMT_WIND, window=_W12),
        Dependency(_MV, window=1),
        Dependency(_PB, window=1),
    )
    post_processing = _POST

    def calc(self, data):
        return _base_intensity(data, _AMT_WIND) / _pb_valid(data)
