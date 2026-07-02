"""ricequant 行业变更 event-state matrix (raw_state, class-base)。

考证源 (逻辑真搬进 build(), 不 import 原脚本):
``data/pipeline/sources/ricequant/cn_cs_industry_change/build_industry_matrix.py``
(契约 ricequant_industry_change_matrix)。

原脚本链路 = ``_load_raw`` (全列 dedup / 行业名→稳定 code / 2200 开放哨兵→NaT) →
``build_event_state_snapshots`` (区间 [start,cancel) → 事件日全量状态快照) →
``event_state_snapshots_to_otv`` → ``build_from_raw(form="OTV")`` pivot。
class 版把 convert 的 OTV pivot 段显式内联 (``OTVHandler.fit`` + ``normalize_columns``
同一实现), 产物与旧路径逐字节一致。

parity 结论 (2026-07-02, 同当前 raw): 原 pipeline 脚本 == 新类, 逐字节一致
(shape 2991×5526)。
"""

from __future__ import annotations

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.event_state import (
    build_event_state_snapshots,
    event_state_snapshots_to_otv,
)
from quant_core.matrix.form_handlers import OTVHandler
from quant_core.matrix.symbol_normalize import normalize_columns, parse_asset_cat

# Stable codes for the current RiceQuant industry-name universe. Keep explicit
# so a future new industry name cannot silently shift historical codes.
INDUSTRY_CODE_MAP = {
    "交通运输": 1,
    "传媒": 2,
    "公用事业": 3,
    "农林牧渔": 4,
    "医药生物": 5,
    "商贸零售": 6,
    "国防军工": 7,
    "基础化工": 8,
    "家用电器": 9,
    "建筑材料": 10,
    "建筑装饰": 11,
    "房地产": 12,
    "有色金属": 13,
    "机械设备": 14,
    "汽车": 15,
    "煤炭": 16,
    "环保": 17,
    "电力设备": 18,
    "电子": 19,
    "石油石化": 20,
    "社会服务": 21,
    "纺织服饰": 22,
    "综合": 23,
    "美容护理": 24,
    "计算机": 25,
    "轻工制造": 26,
    "通信": 27,
    "钢铁": 28,
    "银行": 29,
    "非银金融": 30,
    "食品饮料": 31,
}


class IndustryChangeIndustryCodeMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_industry_change_industry_code"
    matrix_class = "raw_state"
    source = "ricequant"
    author = "panyue"
    matrix_source = "ricequant.get_industry_change()"
    transform_desc = (
        "event_state_snapshot: RiceQuant industry intervals -> "
        "event-date complete industry-code state"
    )
    scope = "A 股全市场"
    adjusted = "不复权"
    frequency = "event_state_snapshot"
    known_limitations = (
        "RiceQuant raw 未声明申万/中信标准, 行业名称与申万一级基本吻合但不保证完全一致",
        "matrix 值为 matrix/ricequant/cn_cs_industry_change.py 内 INDUSTRY_CODE_MAP 的稳定数值 code",
        "index 为行业事件发生日期, 不是日频交易日",
        "NaN 表示该事件日无 active 行业状态, 消费端不得列级 ffill 覆盖",
        "cancel_date>=2100-01-01 视为 open-ended, 不生成 2200 年退出事件",
    )
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_industry_change",
            ref_type="raw",
            fields=("secu_code", "start_date", "cancel_date", "industry"),
        ),
    )

    def build(self, ctx):
        raw = ctx.load_raw(self.dependencies[0])
        required = ["secu_code", "start_date", "cancel_date", "industry"]
        missing = set(required) - set(raw.columns)
        if missing:
            raise ValueError(f"cn_cs_industry_change raw 缺列: {sorted(missing)}")

        df = raw[required].drop_duplicates().copy()
        df["secu_code"] = df["secu_code"].astype(str)
        df["start_date"] = pd.to_datetime(df["start_date"], errors="coerce").dt.normalize()
        df["cancel_date"] = pd.to_datetime(df["cancel_date"], errors="coerce").dt.normalize()
        df["industry"] = df["industry"].astype(str)
        df = df.dropna(subset=["secu_code", "start_date", "industry"])

        unknown = sorted(set(df["industry"]) - set(INDUSTRY_CODE_MAP))
        if unknown:
            raise ValueError(
                "unknown RiceQuant industry names; audit and extend INDUSTRY_CODE_MAP: "
                f"{unknown}"
            )
        df["industry_code"] = df["industry"].map(INDUSTRY_CODE_MAP).astype("float32")

        # 2200-12-31 is the RiceQuant open-ended sentinel. Treat it as no exit
        # event, otherwise the shared matrix would misleadingly extend to year 2200.
        df.loc[df["cancel_date"] >= pd.Timestamp("2100-01-01"), "cancel_date"] = pd.NaT
        df = df.sort_values(["start_date", "secu_code", "industry_code"])

        snapshots = build_event_state_snapshots(
            df,
            symbol_col="secu_code",
            start_col="start_date",
            end_col="cancel_date",
            value_col="industry_code",
            dtype="float32",
        )
        long_df = event_state_snapshots_to_otv(
            snapshots,
            date_col="start_date",
            symbol_col="secu_code",
            value_col="industry_code",
        )
        fitted = OTVHandler().fit(
            long_df,
            {
                "date_col": "start_date",
                "ann_date_col": "start_date",
                "biz_date_col": "start_date",
                "symbol_col": "secu_code",
                "field": "industry_code",
                "symbols": list(snapshots.columns),
            },
        )
        return normalize_columns(fitted, parse_asset_cat(self.matrix_name))
