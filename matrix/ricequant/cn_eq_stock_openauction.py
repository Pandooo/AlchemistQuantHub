"""ricequant cn_cs_open_auction 盘前集合竞价委比 matrix (source_normalized, class-base)。

产出: ricequant_cn_eq_stock_openauction_1d_weibi (xlstm_factorvae_multifreq r4 feat9
盘前委比消费, SPEC §5.1)。

考证源: 研究期一次性建库 (2026-06-27, xlstm r4 数据合约), 源脚本未留存; 本类按
``.data/matrix/ricequant_cn_eq_stock_openauction_1d_weibi.md`` §1/§2 记载配方重建:

- weibi = (b1_v+b2_v+b3_v+b4_v+b5_v - a1_v-a2_v-a3_v-a4_v-a5_v)
        / (b1_v+...+b5_v + a1_v+...+a5_v) — 直接链式加减 (任一档缺失 NaN 传播);
- raw ``date`` 列为集合竞价快照时间戳 (~09:25) → dt.normalize() 归一为交易日;
  ann==biz=date;
- OTVHandler.fit (dedup keep last / sort / float32) + normalize_columns
  (raw secu_code 已是 Wind 格式, 幂等)。

parity 结论 (2026-07-02): raw 在 matrix 建后有增量 (2026-06-29 刷新追加
2026-06-26/06-29 两日), 全量重建多 2 行 + 1 列 (新上市 001399.SZ, 现存窗口内
全 NaN) — 纯尾端 raw 漂移; 现存窗口 (2015-01-05 - 2026-06-25, 2787 x 5451)
切片逐字节一致 (assert_frame_equal check_exact) — 配方考证成立,
PASS(existing-window)。
"""

from __future__ import annotations

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.form_handlers.otv_handler import OTVHandler
from quant_core.matrix.symbol_normalize import normalize_columns, parse_asset_cat

_ASK_VOL_COLS = ("a1_v", "a2_v", "a3_v", "a4_v", "a5_v")
_BID_VOL_COLS = ("b1_v", "b2_v", "b3_v", "b4_v", "b5_v")


class OpenAuctionWeibiMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_openauction_1d_weibi"
    matrix_class = "source_normalized"
    source = "ricequant"
    author = "panyue"
    matrix_source = "RiceQuant cn_cs_open_auction 集合竞价五档"
    transform_desc = "盘前委比 (Σb1-5_v - Σa1-5_v)/(Σb1-5_v + Σa1-5_v); ann==biz=date"
    derivation = (
        "weibi = (b1_v+b2_v+b3_v+b4_v+b5_v - a1_v-a2_v-a3_v-a4_v-a5_v) "
        "/ (b1_v+...+b5_v + a1_v+...+a5_v)"
    )
    scope = "A股全市场 (2015起)"
    adjusted = "不复权"
    frequency = "1d"
    known_limitations = (
        "五档任一档量缺失 (NaN) 时委比 NaN (链式加减传播); 盘口全零 (分母=0) 为 0/0 "
        "-> NaN, 不产生 ±inf",
    )
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_open_auction",
            ref_type="raw",
            fields=("date", "secu_code", *_ASK_VOL_COLS, *_BID_VOL_COLS),
        ),
    )

    def build(self, ctx):
        dep = self.dependencies[0]
        raw = ctx.load_raw(dep, loader={"select_columns": list(dep.fields)})
        if raw.empty:
            raise ValueError(f"empty raw after load: {dep.ref}")
        df = raw.copy()
        bid = df["b1_v"] + df["b2_v"] + df["b3_v"] + df["b4_v"] + df["b5_v"]
        ask = df["a1_v"] + df["a2_v"] + df["a3_v"] + df["a4_v"] + df["a5_v"]
        df["weibi"] = (bid - ask) / (bid + ask)
        df["_trade_date"] = pd.to_datetime(df["date"]).dt.normalize()
        fitted = OTVHandler().fit(
            df,
            {
                "date_col": "_trade_date",
                "ann_date_col": "_trade_date",
                "biz_date_col": "_trade_date",
                "symbol_col": "secu_code",
                "field": "weibi",
            },
        )
        return normalize_columns(fitted, parse_asset_cat(self.matrix_name))
