"""iFinD 宏观预测与经济意外指数 matrix (class-base)。

2026-11-24 新增, 消费方: strategy/panyue/tool/macro_style_framework (SPEC.4.56 第二十九轮: 宏观预期驱动的风格轮动)。
raw: ``data/pipeline/sources/ifind/edb`` 管线落的 ``.data/raw/ifind/edb_data/{china_macro,global_macro}.parquet``
(长表 code / name / date / value; 本批指标经 iFinD MCP 直连通道取得, 名称已逐项校验)。

产物:
- ifind_cn_macro_edb_forecast_1m_indicator  同花顺金融「宏观预测」月度: 每期发布前的机构预测中位 / 平均值
- ifind_cn_macro_edb_forecast_1q_indicator  同上, 季度 (GDP)
- ifind_cn_macro_edb_citi_surprise_1d_indicator  花旗经济意外指数 · 中国 (日频)

选码纪律同 mkt 宏观面板: 每列登记 (代码, 精确名称), 构建时核对 raw 里该代码的名称逐字相等, 不等即报错。
"""

from __future__ import annotations

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency

_CN = ".data/raw/ifind/edb_data/china_macro.parquet"
_GL = ".data/raw/ifind/edb_data/global_macro.parquet"


def _load(ctx, path: str, specs: tuple[tuple[str, str, str], ...]) -> pd.DataFrame:
    raw = pd.read_parquet(ctx.project_root / path, columns=["code", "name", "date", "value"],
                          filters=[("code", "in", [c for _, c, _ in specs])])
    for key, code, name in specs:
        got = raw.loc[raw["code"] == code, "name"].dropna().unique()
        if len(got) == 0:
            raise ValueError(f"iFinD raw 无数据: {key} ({code})")
        if list(got) != [name]:
            raise ValueError(f"iFinD 选码失败: {key} 代码 {code} 的名称为 {list(got)}, 登记为「{name}」 — 人工确认")
    raw = raw.dropna(subset=["date", "value"]).copy()
    raw["date"] = pd.to_datetime(raw["date"]).dt.normalize()
    raw["key"] = raw["code"].map({c: k for k, c, _ in specs})
    return raw


def _panel(raw: pd.DataFrame, keys: list[str], *, quarterly: bool, lag_days: int) -> pd.DataFrame:
    anchor = pd.offsets.QuarterEnd(0) if quarterly else pd.offsets.MonthEnd(0)
    raw = raw.assign(biz_date=(raw["date"] + anchor).dt.normalize())
    raw = raw[raw["biz_date"] <= pd.Timestamp.today().normalize()]            # 去掉快照里尚未到来的报告期
    wide = raw.sort_values("date").pivot_table(index="biz_date", columns="key", values="value", aggfunc="last").reindex(columns=keys).sort_index()
    ann = (wide.index + pd.Timedelta(days=lag_days)).normalize()
    wide.index = pd.MultiIndex.from_arrays([ann, wide.index], names=["ann_date", "biz_date"])
    wide.columns.name = None
    return wide.astype(float)


_DEPS_CN = (MatrixDependency(ref=_CN, ref_type="raw", fields=("code", "name", "date", "value")),)
_LIMITS = (
    "★ 每个报告期只存一个值 = 该期数据发布前的机构预测 (同花顺金融汇总), 没有历史版本",
    "可见日按报告期末 + 固定天数近似 (与 mkt 宏观面板同口径), 偏晚不前视",
    "本批经 iFinD MCP 直连取数 (正式 QuantAPI 缺令牌); 接口单次最多返回 60 行, 客户端已分段取全",
)

_FC_M_SPECS = (
    ("pmi_forecast", "M012370765", "预测中位值:PMI"),
    ("m1_yoy_forecast", "M012901248", "预测中位值:M1:同比"),
)


class IfindMacroForecastMonthlyMatrix(BaseMatrix):
    matrix_name = "ifind_cn_macro_edb_forecast_1m_indicator"
    source = "ifind"
    author = "panyue"
    scope = "中国全国宏观 (列 = 指标键)"
    adjusted = "不复权 (宏观指标)"
    frequency = "1m"
    matrix_source = "iFinD EDB 宏观预测 (同花顺金融): PMI / M1 的发布前预测中位值"
    transform_desc = "raw 长表按 (代码, 名称) 双重核对选列 → 报告期月末 → 双 index: ann=报告期月末+20 天, biz=报告期月末; 去掉未来报告期"
    known_limitations = _LIMITS + (
        "单位: PMI 为指数, M1 同比为 %",
        "起点: PMI、M1 预测 2012-06 起; 工业增加值 / 固投 / 社融 / 新增贷款的预测经 MCP 按名称取数时稳定地命中实际值序列, 未收录 (待正式 QuantAPI 令牌)",
        "对应实际值在 mkt_cn_macro_edb_activity_1m_indicator / _credit_1m_indicator",
    )
    dependencies = _DEPS_CN

    def build(self, ctx):
        return _panel(_load(ctx, _CN, _FC_M_SPECS), [k for k, _, _ in _FC_M_SPECS], quarterly=False, lag_days=20)


_FC_Q_SPECS = (("real_gdp_yoy_forecast", "M005682251", "预测平均值:GDP:当季同比"),)


class IfindMacroForecastQuarterlyMatrix(BaseMatrix):
    matrix_name = "ifind_cn_macro_edb_forecast_1q_indicator"
    source = "ifind"
    author = "panyue"
    scope = "中国全国宏观 (列 = 指标键)"
    adjusted = "不复权 (宏观指标)"
    frequency = "1q"
    matrix_source = "iFinD EDB 宏观预测 (同花顺金融): GDP 当季同比的发布前预测均值"
    transform_desc = "raw 长表按 (代码, 名称) 双重核对选列 → 报告期季末 → 双 index: ann=报告期季末+25 天, biz=报告期季末; 去掉未来报告期"
    known_limitations = _LIMITS + ("单位: %; 实际值在 mkt_cn_macro_edb_gdp_1q_indicator.real_gdp_yoy",)
    dependencies = _DEPS_CN

    def build(self, ctx):
        return _panel(_load(ctx, _CN, _FC_Q_SPECS), [k for k, _, _ in _FC_Q_SPECS], quarterly=True, lag_days=25)


_CITI_SPECS = (("citi_surprise_cn", "G005432431", "花旗经济意外指数:中国"),)


class IfindCitiSurpriseMatrix(BaseMatrix):
    matrix_name = "ifind_cn_macro_edb_citi_surprise_1d_indicator"
    source = "ifind"
    author = "panyue"
    scope = "中国 (列 = 指标键)"
    adjusted = "不复权 (指数)"
    frequency = "1d"
    matrix_source = "iFinD EDB 全球综合数据: 花旗经济意外指数 · 中国 (日频)"
    transform_desc = "raw 长表按 (代码, 名称) 双重核对选列 → ann = biz = 数据日期 (指数当日收盘可得)"
    known_limitations = (
        "花旗经济意外指数 = 实际公布值相对彭博调查预期的标准化偏离的加权滚动和, 正值为整体超预期; 编制方法与权重不公开",
        "本批经 iFinD MCP 直连取数 (正式 QuantAPI 缺令牌), 已分段取全",
        "2004-01 起",
    )
    dependencies = (MatrixDependency(ref=_GL, ref_type="raw", fields=("code", "name", "date", "value")),)

    def build(self, ctx):
        raw = _load(ctx, _GL, _CITI_SPECS)
        wide = raw.pivot_table(index="date", columns="key", values="value", aggfunc="last").sort_index()
        wide.index = pd.MultiIndex.from_arrays([wide.index, wide.index], names=["ann_date", "biz_date"])
        wide.columns.name = None
        return wide.astype(float)
