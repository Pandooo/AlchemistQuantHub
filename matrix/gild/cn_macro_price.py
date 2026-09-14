"""gild cn_macro_price dataset (CPI / PPI 宏观物价) 的 matrix 类。

- ``GildMacroCpiYoyMatrix`` → gild_cn_macro_price_cpi_yoy (CPI 当月同比, 双 index PIT)
- PPI 类待 raw 落地后追加 (ppi.parquet 未落地 — 导出 SQL 字段名 bug, 见 raw README §5.1)

raw 为 TV 列宽表, 主键 (enddate, reportperiod), reportperiod: 11=同比 / 12=累计同比 /
21=环比 — 需行过滤 reportperiod==11, 故覆盖 build() 预成形 (声明式 loader 无行过滤)。
ann_date=infopubldate (发布日, T+10~12), biz_date=enddate (数据月末), symbol 全国单列 "CN"。

消费方: strategy timepoint_momentum_rotation (宏观指标披露信号 S4, SPEC §4.1/§5.2) —
用 ann_date 层做发布日 PIT 锚定, 禁止用 biz_date 月份当作可见日。
"""

from __future__ import annotations

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency


class GildMacroCpiYoyMatrix(BaseMatrix):
    matrix_name = "gild_cn_macro_price_cpi_yoy"
    source = "gild"
    author = "panyue"
    matrix_source = "gild.cn_macro_price (ED_ConsumerPriceIndex) - CPI 当月同比 (全国)"
    transform_desc = (
        "TV 宽表行过滤 reportperiod==11 (当月同比) → 双 index PIT 单列宽表: "
        "ann_date=infopubldate (统计局发布日, T+10~12 可见), biz_date=enddate (数据月末), "
        "symbol 固定 'CN' (全国口径 ReportArea=1)。值为 CPI 同比指数 (上年同月=100, "
        "如 100.7 = 同比 +0.7%)。"
    )
    scope = "中国全国 CPI (单 symbol 'CN')"
    adjusted = "不复权 (宏观指数)"
    frequency = "1m"
    known_limitations = (
        "库存值为当前最新值, 若统计局事后修正则非首发值 — 用作发布日信号存在轻微修正前视风险 "
        "(CPI 同比历史修正极少, 换基年除外), 消费侧已在策略 SPEC §10 声明",
        "2015-03 起才有数据 (raw 覆盖起点)",
        "值口径为指数形态 (100=持平), 判定同比升降用 (值-100) 或直接相邻期比较",
    )
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gild_legacy/cn_macro_price",
            ref_type="raw",
            fields=("enddate", "infopubldate", "reportperiod", "cpi"),
        ),
    )

    def build(self, ctx):
        raw = pd.read_parquet(ctx.project_root / ".data/raw/gild_legacy/cn_macro_price/cpi.parquet")
        sel = raw[raw["reportperiod"] == 11][["enddate", "infopubldate", "cpi"]].dropna()
        sel = sel.drop_duplicates(subset=["enddate"], keep="last")
        frame = pd.DataFrame(
            {"CN": pd.to_numeric(sel["cpi"], errors="coerce").values},
            index=pd.MultiIndex.from_arrays(
                [
                    pd.to_datetime(sel["infopubldate"].values),
                    pd.to_datetime(sel["enddate"].values),
                ],
                names=["ann_date", "biz_date"],
            ),
        ).sort_index()
        return frame
