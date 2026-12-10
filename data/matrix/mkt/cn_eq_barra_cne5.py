"""MSCI Barra CNE5 官方 A 股风险因子暴露 matrix (10 风格 + 行业)。

raw 来源: ``.data/raw/mkt/cn_eq_barra_cne5/rsk/{year}.parquet``
(MKT.T_BARRA_CNE5S_LOCALID_RSK, 主键 ``trade_code + trade_date + estu``)。

一次装载产生十一张同轴 matrix：十个连续风格暴露 + 一个 CNE5S 官方行业编号。
``ann_date == biz_date == trade_date``。

raw 三个已知不规范, 全部在 build() 内收敛并断言:

1. ``estu`` (Estimation Universe 标识) 是主键的一部分, 同一 ``(trade_code, trade_date)``
   常有 estu=0/1 两行。全 27 年逐组实测: 25 年两行**逐值完全相同**, 仅 2014/2015 共
   **11 个交易日** (2014-12-31 与 2015-01-12~16 各 596 组 + 2015-03-16~20 各 1 组,
   合计 3,581 / 17,532,522 组 = 0.020%) 供应商给出两套不同暴露。这 11 天取 ``estu=1``
   (Barra 估计域内的正式模型输出) 一行; build 内仍统计分歧组占比, 超 1% 即 raise,
   防未来 raw 回补引入大面积口径分裂。
2. ``trade_date`` 跨年份类型不一致 (早年 ``'20170103'`` 字符串, 2026 起 datetime),
   统一 ``format='mixed'`` 解析。
3. 少数日期 (如 2017-01-18) 的 ``trade_code`` 缺交易所后缀 (纯 6 位数字),
   由 ``normalize_symbol_series`` 按代码段规则补齐, 与同日带后缀行去重后合并。

``country`` 列恒为 1.0 (国家因子暴露), 等价回归截距, 不单独落 matrix。
``dret`` (日频因子收益) 源端仅 2000~2001 有数据, 已弃用, 不在本文件范围。
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency, MatrixOutput
from quant_core.matrix.raw_loader import MatrixBuildError
from quant_core.matrix.symbol_normalize import normalize_symbol_series

_RAW_REF = ".data/raw/mkt/cn_eq_barra_cne5/rsk"

# raw 列名 → matrix indicator 名 (indicator 名与 ricequant 十维风格 matrix 同义对齐)
_STYLE_FIELDS = {
    "beta": "beta",
    "momentum": "momentum",
    "size": "size",
    "earnyild": "earnings_yield",
    "resvol": "residual_volatility",
    "growth": "growth",
    "btop": "book_to_price",
    "leverage": "leverage",
    "liquidty": "liquidity",
    "sizenl": "non_linear_size",
    "ind": "industry",
    # 股息率: 非 CNE5 十风格之一, 是 rsk 表的附带列 (未参与 CNE5 因子正交化),
    # 作为「红利」维度的同源代理落 matrix, 供下游中性化设计阵使用。
    "yld": "dividend_yield",
}
_RAW_FIELDS = ("trade_code", "trade_date", "estu", *_STYLE_FIELDS)
# estu 双行分歧组占比上限 (实测 0.006%); 超过即视为 raw 口径分裂, 拒绝静默去重
_MAX_ESTU_CONFLICT_RATIO = 0.01
_LOADER = {
    "type": "ParquetPartitionLoader",
    "mode": "incremental_with_overlap",
    "overlap_days": 10,
    "merge_policy": "keep_last",
    "select_columns": list(_RAW_FIELDS),
}


def _cne5_output(raw_field: str, indicator: str) -> MatrixOutput:
    is_industry = raw_field == "ind"
    kind = "CNE5S 官方行业编号" if is_industry else "CNE5 风格暴露"
    return MatrixOutput(
        f"mkt_cn_eq_stock_barra_cne5_1d_{indicator}",
        fields_spec={
            "date_col": "trade_date",
            "ann_date_col": "trade_date",
            "biz_date_col": "trade_date",
            "symbol_col": "trade_code",
            "raw_field": raw_field,
            "field": indicator,
        },
        md_overrides={
            "matrix_source": f"mkt.cn_eq_barra_cne5.rsk - {raw_field}",
            "transform_desc": (
                f"MSCI Barra CNE5 {kind}: estu 双行去重 + 代码归一 + "
                f"OTV pivot (ann==biz=trade_date); raw {raw_field} -> "
                f"matrix {indicator}; 不缩放不插补"
            ),
            "raw_fields": list(_RAW_FIELDS),
            "extract_snippet": (
                f"class BarraCne5RskMatrix(BaseMatrix) — quant_core.matrix.MatrixRunner; "
                f"field={raw_field}"
            ),
        },
    )


class BarraCne5RskMatrix(BaseMatrix):
    """Barra CNE5 rsk 表一次扫描, 十风格 + 行业十一产出。"""

    matrix_name = "mkt_cn_eq_stock_barra_cne5_1d_beta"
    source = "mkt"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "mkt/cn_eq_barra_cne5/rsk"
    matrix_source = "MKT.T_BARRA_CNE5S_LOCALID_RSK (MSCI Barra CNE5 官方落地表)"
    transform_desc = (
        "MSCI Barra CNE5 官方风险因子暴露 OTV 双索引 (ann==biz=trade_date)；"
        "estu 双行去重 (分歧组取 estu=1, 占比设门限)、代码归一、不缩放不插补"
    )
    derivation = "source_normalized"
    owner_code = "data/matrix/mkt/cn_eq_barra_cne5.py"
    rebuild_hint = (
        "先更新 .data/raw/mkt/cn_eq_barra_cne5/rsk raw (mkt_barra_cne5_export.py --only rsk)，"
        "再 class-first build 任一声明产出名"
    )
    scope = "A 股全市场 MSCI Barra CNE5 官方十维风格暴露 + CNE5S 行业归属"
    adjusted = "不复权 (暴露值无复权语义)"
    frequency = "1d"
    known_limitations = (
        "暴露是 MSCI 供应商模型输出而非风格收益；用于日度传导时必须至少滞后一个交易日。",
        "行业为 CNE5S 官方 32 分类的数值编号 (非申万/中信)，消费端须自行展开哑变量；"
        "同期 indname 文本未落 matrix。",
        "国家因子 country 恒为 1.0 (等价回归截距)，未单独落 matrix；"
        "srisk/trisk/capitalization/estu 等风险项与辅助列未落。",
        "dividend_yield (股息率) 取自 rsk 表 yld 列，**不是** CNE5 十风格之一、未参与该模型的"
        "因子正交化；作为红利维度的同源代理提供，与十风格混用于回归设计阵时正交性不严格。",
        "dividend_yield 含供应商脏值: 全期 110 个点 (0.00063%) 超过 100，最大 10000 "
        "(2016)、3500 (2014)、2500 (2011)，均为不可能的股息率。本层按 matrix 纪律不改数值，"
        "消费端做回归/排序前必须自行截尾或置缺失，否则单点即可扭曲整日截面系数。"
        "2018 年起分布正常 (中位 0.52%、99 分位 6.85%、31% 为 0 即不分红)。",
        "同源 dret (日频个股因子收益) 表源端仅 2000~2001 有数据，已确认不可用，不在本组范围。",
        "estu=0/1 双行在 25/27 年逐值相同，2014-12-31 与 2015 共 11 个交易日 (3,581 组, 0.020%) "
        "供应商给出两套暴露，本 matrix 一律取 estu=1 (估计域内正式输出)；"
        "matrix 不保留 Barra Estimation Universe 成员标识。",
    )
    loader = _LOADER
    outputs = (
        _cne5_output("beta", "beta"),
        _cne5_output("momentum", "momentum"),
        _cne5_output("size", "size"),
        _cne5_output("earnyild", "earnings_yield"),
        _cne5_output("resvol", "residual_volatility"),
        _cne5_output("growth", "growth"),
        _cne5_output("btop", "book_to_price"),
        _cne5_output("leverage", "leverage"),
        _cne5_output("liquidty", "liquidity"),
        _cne5_output("sizenl", "non_linear_size"),
        _cne5_output("ind", "industry"),
        _cne5_output("yld", "dividend_yield"),
    )
    dependencies = (
        MatrixDependency(ref=_RAW_REF, ref_type="raw", fields=_RAW_FIELDS),
    )

    def build(self, ctx):
        raw = ctx.load_raw(
            self.dependencies[0],
            loader=_LOADER,
            date_col="trade_date",
            unique_key=("trade_date", "trade_code", "estu"),
            start=ctx.since,
        )
        missing = [column for column in _RAW_FIELDS if column not in raw.columns]
        if missing:
            raise MatrixBuildError(f"mkt barra_cne5 rsk raw 缺字段: {missing}")

        frame = raw[list(_RAW_FIELDS)].copy()
        frame["trade_date"] = pd.to_datetime(
            frame["trade_date"].astype("string").str.strip(),
            errors="coerce",
            format="mixed",
        ).dt.normalize()
        frame["trade_code"] = normalize_symbol_series(
            frame["trade_code"].astype("string").str.strip()
        )
        frame = frame[
            frame["trade_date"].notna()
            & frame["trade_code"].notna()
            & frame["trade_code"].ne("")
        ]
        if frame.empty:
            raise MatrixBuildError("mkt barra_cne5 rsk raw 归一后为空")
        for raw_field in _STYLE_FIELDS:
            frame[raw_field] = pd.to_numeric(
                frame[raw_field], errors="coerce"
            ).replace([np.inf, -np.inf], np.nan)

        # estu 双行 (以及少数无后缀代码归一后与带后缀行相遇) 去重: 绝大多数组逐值一致,
        # 少数分歧组取 estu=1 (Barra 估计域正式输出); 分歧规模超门限则拒绝构建。
        key = ["trade_date", "trade_code"]
        grouped = frame.groupby(key, sort=False)[list(_STYLE_FIELDS)]
        spread = (grouped.max() - grouped.min()).abs()
        conflict = spread.gt(0).any(axis=1)
        n_conflict, n_groups = int(conflict.sum()), int(len(spread))
        if n_groups and n_conflict / n_groups > _MAX_ESTU_CONFLICT_RATIO:
            raise MatrixBuildError(
                f"mkt barra_cne5 rsk estu 多行取值分歧 {n_conflict}/{n_groups} 组 "
                f"({n_conflict / n_groups:.3%}) 超过门限 {_MAX_ESTU_CONFLICT_RATIO:.1%} — "
                "estu=1 优先的去重前提失效, 须人工裁定"
            )
        if n_conflict:
            days = sorted(
                {d.date().isoformat() for d in conflict[conflict].index.get_level_values(0)}
            )
            print(
                f"[barra_cne5] estu 双行分歧 {n_conflict}/{n_groups} 组 "
                f"({n_conflict / n_groups:.4%}), 取 estu=1; 涉及 {len(days)} 个交易日: "
                f"{days[:12]}{' …' if len(days) > 12 else ''}"
            )
        frame = frame.sort_values([*key, "estu"], na_position="first")
        frame = frame.drop_duplicates(key, keep="last")

        dates = pd.DatetimeIndex(frame["trade_date"].unique()).sort_values()
        symbols = pd.Index(
            sorted(frame["trade_code"].astype(str).unique()), name="symbol"
        )
        target_index = pd.MultiIndex.from_arrays(
            [dates, dates], names=["ann_date", "biz_date"]
        )

        frames: dict[str, pd.DataFrame] = {}
        for output in self.outputs:
            raw_field = str(output.fields_spec["raw_field"])
            wide = frame.pivot(
                index="trade_date", columns="trade_code", values=raw_field
            )
            wide = wide.reindex(index=dates, columns=symbols)
            if not np.isfinite(wide.to_numpy(dtype="float64")).any():
                raise MatrixBuildError(
                    f"mkt barra_cne5 rsk 字段 {raw_field} 全无有限值"
                )
            wide.index = target_index
            frames[output.matrix_name] = wide.astype("float32")

        expected = {output.matrix_name for output in self.outputs}
        if set(frames) != expected:
            raise MatrixBuildError(
                f"mkt barra_cne5 产出集合漂移: {sorted(set(frames) ^ expected)}"
            )
        return frames
