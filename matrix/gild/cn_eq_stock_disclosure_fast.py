"""gild 业绩快报 3 字段事件 matrix (WHF FAST 因子复现上游, class-base 迁移, 单类多产出)。

迁移源 (逻辑真搬进 ``build()``, 不 import 原脚本):
``data/pipeline/sources/gild/cn_eq_stock_disclosure_fast/build_disclosure_fast_matrices.py``
的 EXPRESS_FIELDS 三字段段。同脚本的 ``gild_cn_eq_stock_forecast_object10_eprofitfloor``
(FORECAST_FIELDS) 不在本次孤儿迁移名单, 仍由原脚本维护。

原脚本结构 = 逐字段 ``_load_express_field()`` → ``build_from_raw(form="OTV")``;
三字段的行集与排序键 (symbol,enddate,infopubldate,ifnew,jsid) 与字段值无关,
故迁为**单类多产出**一次装载。每字段 pivot 复用 ``OTVHandler().fit`` +
``normalize_columns`` (与 ``raw_to_matrix.convert`` 同一批 quant_core 构建工具,
非复制实现) — 与旧脚本产物逐字节 parity。

口径注释 (原脚本语义, 逐条保留):
- symbol = secucode(zfill 6) + "." + 后缀; 后缀由 secumarket 判定 (83→SH, 90→SZ,
  其余按代码首位 6/9→SH 否则 SZ) — 旧 ``_stock_suffix_from_market`` 逐行判定的
  矢量化等价 (np.where 链, 输出逐字节一致)。
- OTV PIT event: ann=infopubldate, biz=enddate; 同 (ann,biz,symbol) 多条记录按
  (symbol,enddate,infopubldate,ifnew,jsid) 排序后的最后一条保留 (handler 内
  drop_duplicates keep="last")。
- symbols 显式传 raw 全量代码 (排序去重), 与旧 fields_spec["symbols"] 一致。

产物 (matrix_class=raw_direct, 对齐原产物 .md §1):
gild_cn_eq_stock_express_event_{npparentcompanyowners, operatingrevenue, operatingprofit}
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency, MatrixOutput
from quant_core.matrix.form_handlers.otv_handler import OTVHandler
from quant_core.matrix.symbol_normalize import normalize_columns, parse_asset_cat

_BASE_COLS = ("secucode", "secumarket", "infopubldate", "enddate", "ifnew", "jsid")


def _express_output(matrix_name: str, field: str) -> MatrixOutput:
    """单产出声明 — field 存 fields_spec 供 build 循环取用 (outputs 即名单唯一事实源)。"""
    return MatrixOutput(
        matrix_name=matrix_name,
        fields_spec={"field": field},
        md_overrides={
            "matrix_source": f"gild.cn_eq_stock_express — {field}",
            "raw_path": ".data/raw/gild/cn_eq_stock_express/",
            "raw_fields": [*_BASE_COLS, field],
            "extract_snippet": (
                "read all yearly partitions; convert secucode/secumarket to ticker suffix; "
                f"sort by symbol,enddate,infopubldate,ifnew,jsid; pivot field={field}"
            ),
            "update_reason": "enable legacy_whf_factors_daily FAST factor smoke replication",
        },
    )


class DisclosureFastExpressEventMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_express_event_npparentcompanyowners"
    matrix_class = "raw_direct"
    source = "gild"
    author = "panyue"
    form = "OTV"
    raw_cache_dir = "gild/cn_eq_stock_express"
    matrix_source = "gild.cn_eq_stock_express — 业绩快报 3 字段事件值"
    transform_desc = (
        "OTV PIT event: ann=infopubldate, biz=enddate, direct express disclosure field"
    )
    scope = "A 股全市场业绩快报披露股票"
    adjusted = "不复权"
    frequency = "event/PIT"
    known_limitations = (
        "业绩快报为自愿披露事件，非全市场完整截面",
        "不在 matrix 层与正式财报合并；消费端按复现公式决定报告期选择和缺失处理",
        "同一 ann_date/biz_date/symbol 多条记录按排序后的最后一条保留",
    )
    # ★ outputs 内联字面量调用 (AST 分派/投影按产出名命中的前提, 禁改回生成式)
    outputs = (
        _express_output("gild_cn_eq_stock_express_event_npparentcompanyowners", "npparentcompanyowners"),
        _express_output("gild_cn_eq_stock_express_event_operatingrevenue", "operatingrevenue"),
        _express_output("gild_cn_eq_stock_express_event_operatingprofit", "operatingprofit"),
    )
    dependencies = (
        MatrixDependency(
            ref=".data/raw/gild/cn_eq_stock_express",
            ref_type="raw",
            fields=_BASE_COLS + tuple(out.fields_spec["field"] for out in outputs),
        ),
    )

    def build(self, ctx):
        dep = self.dependencies[0]
        raw = ctx.load_raw(dep, loader={"select_columns": list(dep.fields)})
        raw["secucode"] = raw["secucode"].astype(str).str.strip().str.zfill(6)
        # 旧脚本 _stock_suffix_from_market 逐行判定的矢量化等价:
        # secumarket 83→SH, 90→SZ, 其余按代码首位 (6/9→SH 否则 SZ)
        market = raw["secumarket"].astype(str).str.strip()
        suffix = np.where(
            market.isin(("83", "83.0")),
            "SH",
            np.where(
                market.isin(("90", "90.0")),
                "SZ",
                np.where(raw["secucode"].str.startswith(("6", "9")), "SH", "SZ"),
            ),
        )
        raw["symbol"] = raw["secucode"] + "." + suffix
        raw["infopubldate"] = pd.to_datetime(raw["infopubldate"], errors="coerce").dt.normalize()
        raw["enddate"] = pd.to_datetime(raw["enddate"], errors="coerce").dt.normalize()
        raw["ifnew"] = pd.to_numeric(raw["ifnew"], errors="coerce")
        raw["jsid"] = pd.to_numeric(raw["jsid"], errors="coerce")
        for field in (out.fields_spec["field"] for out in self.outputs):
            raw[field] = pd.to_numeric(raw[field], errors="coerce")
        raw = raw.dropna(subset=["symbol", "infopubldate", "enddate"])
        raw = raw.sort_values(["symbol", "enddate", "infopubldate", "ifnew", "jsid"]).reset_index(drop=True)

        symbols = sorted(raw["symbol"].drop_duplicates().astype(str))
        handler = OTVHandler()
        asset_cat = parse_asset_cat(self.matrix_name)
        frames: dict[str, pd.DataFrame] = {}
        for name, field in ((out.matrix_name, out.fields_spec["field"]) for out in self.outputs):
            wide = handler.fit(
                raw,
                {
                    "date_col": "infopubldate",
                    "ann_date_col": "infopubldate",
                    "biz_date_col": "enddate",
                    "symbol_col": "symbol",
                    "field": field,
                    "symbols": symbols,
                },
            )
            frames[name] = normalize_columns(wide, asset_cat)
        return frames
