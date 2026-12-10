"""gild 指数成份股权重 matrix (class-base)。

2026-11-24 新增, 消费方: strategy/panyue/tool/macro_style_framework (第三十轮指数增强:
基准权重、指数风格暴露、个股约束优化的偏离基准)。此前该研究用「成分流通市值占比」近似指数权重,
近似组合对全收益指数的跟踪误差 2.5%–4.2% (沪深 300 相对回撤 −10.6%), 不足以做指数增强的基准。

raw: 聚源原表镜像 ``LC_IndexComponentsWeight`` (中证指数公司等发布的主指数成份权重, 只收主指数,
不收全收益 / 币种等衍生指数) + ``SecuMain`` (指数轴与股票轴)。

产物 (每个指数一张, ann = biz = 权重截止日 enddate, 值 = 权重 %):
- gild_cn_eq_stock_universe_1d_hs300_weight    ← 000300 沪深300
- gild_cn_eq_stock_universe_1d_csi500_weight   ← 000905 中证500
- gild_cn_eq_stock_universe_1d_csi1000_weight  ← 000852 中证1000
- gild_cn_eq_stock_universe_1d_csi800_weight   ← 000906 中证800
"""

from __future__ import annotations

import pandas as pd

from data.matrix.gild.cn_identity import a_share_code_map, index_symbol_map
from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.symbol_normalize import normalize_columns

_WEIGHT_DEP = MatrixDependency(
    ref=".data/raw/gild/LC_IndexComponentsWeight",
    ref_type="raw",
    fields=("indexcode", "innercode", "enddate", "weight"),
)
_SECU_DEP = MatrixDependency(
    ref=".data/raw/gild/SecuMain",
    ref_type="raw",
    fields=("innercode", "secucode", "secumarket", "secucategory"),
)


class _GildIndexWeightBase(BaseMatrix):
    """共享配方: 按指数内部编码筛权重表 → 贴股票代码轴 → ann = biz = enddate 成形。"""

    source = "gild"
    author = "panyue"
    adjusted = "不复权"
    frequency = "1d"
    transform_desc = (
        "LC_IndexComponentsWeight filter indexcode ∈ 目标指数 InnerCode (SecuMain 指数轴按代码匹配) "
        "→ 成份股 InnerCode 映射 A 股代码 → ann = biz = enddate → date × symbol 权重 (%)"
    )
    known_limitations = (
        "权重单位是百分比 (%), 每个截止日成分权重之和约为 100。",
        "截止日密度不均: 多数年份每月末有值, 部分时期为更密的日期; 消费端按需取月末或 as-of。",
        "权重是截止日收盘的权重; 用作次日调仓的基准时, 截止日即信号日, 不含未来信息。",
        "只收主指数 (价格指数) 的权重; 全收益指数与价格指数成分、权重相同。",
    )
    dependencies = (_WEIGHT_DEP, _SECU_DEP)

    # 子类覆盖
    _index_code: str = ""

    def build(self, ctx):
        _, secu_dep = self.dependencies
        secu = ctx.load_raw(secu_dep, loader={"select_columns": list(secu_dep.fields)})
        code = self._index_code.split(".", 1)[0].zfill(6)
        inner = sorted({int(ic) for ic, sym in index_symbol_map(secu).items() if sym.split(".")[0] == code})
        if not inner:
            raise ValueError(f"指数 {self._index_code} 不在 SecuMain 的指数轴里")
        df = ctx.sql(
            f"SELECT indexcode, innercode, enddate, weight FROM w WHERE indexcode IN ({','.join(map(str, inner))})",
            w="gild/LC_IndexComponentsWeight",
        )
        if df.empty:
            raise ValueError(f"指数 {self._index_code} 在 LC_IndexComponentsWeight 中无权重记录")
        n_idx = df["indexcode"].nunique()
        if n_idx > 1:
            raise ValueError(f"指数 {self._index_code} 匹配到 {n_idx} 个有权重的 InnerCode {sorted(df['indexcode'].unique())}, 需人工确认")
        codes = a_share_code_map(secu)
        df["secu_code"] = df["innercode"].map(codes)
        df = df[df["secu_code"].notna()].copy()
        df["d"] = pd.to_datetime(df["enddate"], errors="coerce").dt.normalize()
        df["weight"] = pd.to_numeric(df["weight"], errors="coerce")
        df = df.dropna(subset=["d", "weight"])
        wide = ctx.to_pit(df, symbol="secu_code", value="weight", ann_date="d")
        return normalize_columns(wide, "stock")


class GildHs300WeightMatrix(_GildIndexWeightBase):
    matrix_name = "gild_cn_eq_stock_universe_1d_hs300_weight"
    matrix_source = "gild.LC_IndexComponentsWeight — 沪深300 000300"
    scope = "A股 沪深300 (000300) 历史成分权重"
    _index_code = "000300.XSHG"


class GildCsi500WeightMatrix(_GildIndexWeightBase):
    matrix_name = "gild_cn_eq_stock_universe_1d_csi500_weight"
    matrix_source = "gild.LC_IndexComponentsWeight — 中证500 000905"
    scope = "A股 中证500 (000905) 历史成分权重"
    _index_code = "000905.XSHG"


class GildCsi1000WeightMatrix(_GildIndexWeightBase):
    matrix_name = "gild_cn_eq_stock_universe_1d_csi1000_weight"
    matrix_source = "gild.LC_IndexComponentsWeight — 中证1000 000852"
    scope = "A股 中证1000 (000852) 历史成分权重"
    _index_code = "000852.XSHG"


class GildCsi800WeightMatrix(_GildIndexWeightBase):
    matrix_name = "gild_cn_eq_stock_universe_1d_csi800_weight"
    matrix_source = "gild.LC_IndexComponentsWeight — 中证800 000906"
    scope = "A股 中证800 (000906) 历史成分权重"
    _index_code = "000906.XSHG"
