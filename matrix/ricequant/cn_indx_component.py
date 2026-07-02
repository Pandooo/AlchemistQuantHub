"""ricequant 指数成分 → 申万一级行业归属 matrix (source_normalized, class-base)。

考证源 (逻辑真搬进 build(), 不 import 原脚本):
``data/pipeline/sources/ricequant/cn_indx_component/build_component_matrices.py``
``build_sw1_industry_matrix`` / ``_sw1_industry_snapshots`` / ``_sw1_index_meta`` /
``_active_sw1_codes`` (契约 ricequant_industry_sw1_component_matrix)。

矢量化说明 (全量矢量铁律): 原脚本逐事件日 groupby 状态机 (current_members dict 逐日
累积 + 逐 code 覆盖赋值) 改写为 merge_asof (每 (事件日, 指数) → 最近成分快照日) +
成员长表 join + active 区间过滤 + 静态优先序 rank keep-last 覆盖 — 语义逐条等价:
- 快照更新 (含交集为空的"清空"快照) = snap_keys 存在性 + members inner join;
- active 判定 listed<=dt<delisted 与优先序 (listed_date fillna 1900, industry_code)
  均为静态 key, 子集排序 = 全集 rank 过滤;
- 同 (事件日, 股票) 多 active 行业按 rank keep-last = 原逐 code 升序覆盖写;
- "assignments 为空跳过该行" = pivot 后天然无该日期行。

parity 结论 (2026-07-02, 同当前 raw): 原 _sw1_industry_snapshots 逐日状态机 == 新类
矢量化 build, 逐字节一致 (shape 295×5546); 另有合成数据 edge-case 自测 (快照缺席日
as-of 保持 / 空交集清空 / 覆盖顺序 / 退市排除 / 非全集成员过滤 / 空 assignment 日
不落行) 双向验证。
"""

from __future__ import annotations

import pandas as pd

from quant_core.data.universe import normalize_index_order_book_id
from quant_core.matrix import BaseMatrix, MatrixDependency

SW1_INDEX_CODES = tuple(
    f"801{code:03d}.INDX"
    for code in list(range(10, 240, 10))
    + [710, 720, 730, 740, 750, 760, 770, 780, 790, 880, 890, 950, 960, 970, 980]
)


def _normalize_raw_index_ids(raw: pd.DataFrame, instruments: pd.DataFrame) -> pd.Series:
    mapping = {
        value: normalize_index_order_book_id(value, instrument_frame=instruments)
        for value in raw["index_id"].dropna().astype(str).unique()
    }
    return raw["index_id"].astype(str).map(mapping)


def _sw1_index_meta(instruments: pd.DataFrame) -> pd.DataFrame:
    required = {"order_book_id", "symbol", "listed_date", "de_listed_date"}
    missing = required - set(instruments.columns)
    if missing:
        raise ValueError(f"rq_cn_indx_instrument 缺字段: {sorted(missing)}")

    meta = instruments.loc[
        instruments["order_book_id"].isin(SW1_INDEX_CODES),
        ["order_book_id", "symbol", "listed_date", "de_listed_date"],
    ].copy()
    if len(meta) != len(SW1_INDEX_CODES):
        found = set(meta["order_book_id"].astype(str))
        missing_codes = sorted(set(SW1_INDEX_CODES) - found)
        raise ValueError(f"RQ 指数基础信息缺少申万一级指数: {missing_codes}")
    meta["listed_date"] = pd.to_datetime(meta["listed_date"], errors="coerce").dt.normalize()
    meta["de_listed_date"] = meta["de_listed_date"].replace("0000-00-00", pd.NA)
    meta["de_listed_date"] = pd.to_datetime(meta["de_listed_date"], errors="coerce").dt.normalize()
    meta["industry_code"] = meta["order_book_id"].astype(str).str.slice(0, 6).astype("int64")
    return meta.set_index("order_book_id").sort_index()


class IndustrySw1FirstIndustryCodeMatrix(BaseMatrix):
    matrix_name = "ricequant_cn_eq_stock_industry_sw1_firstindustrycode"
    matrix_class = "source_normalized"
    source = "ricequant"
    author = "panyue"
    matrix_source = "ricequant.index_components — 申万一级行业指数 801xxx.INDX"
    transform_desc = (
        "event_state_snapshot: SW1 industry-index component snapshots "
        "-> event-date stock firstindustrycode state"
    )
    derivation = (
        "source_normalized: filter RiceQuant cn_indx_component to SW1 first-level "
        "industry indices; maintain each industry index complete component state; "
        "combine active SW1 indices by event date into stock -> 801xxx industry code."
    )
    scope = "A股全市场申万一级行业归属；列为 RiceQuant A 股股票全集"
    adjusted = "not applicable"
    frequency = "event_state_snapshot"
    known_limitations = (
        "ann_date=biz_date=RiceQuant index_components 快照日期；供应商未提供独立公告日。",
        "只使用 801010-801230、801710-801790、801880、801890、801950-801980 等申万一级行业指数。",
        "同一股票若在同一事件日落入多个 active 一级行业，按较新发布行业指数代码覆盖。",
        "matrix 值为申万一级行业指数数字代码，如 801010.0；NaN 表示该事件日无 active 行业状态。",
        "消费端应使用 MatrixAdapter.load_state_panel/state_at 做 row-level as-of 展开。",
    )
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_indx_component",
            ref_type="raw",
            fields=("index_id", "secu_code", "date"),
        ),
        MatrixDependency(
            ref=".data/raw/ricequant/cn_indx_instrument",
            ref_type="raw",
            fields=("order_book_id", "symbol", "listed_date", "de_listed_date"),
        ),
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_instrument",
            ref_type="raw",
            fields=("order_book_id", "secu_code"),
        ),
    )

    def build(self, ctx):
        raw = ctx.load_raw(self.dependencies[0], unique_key=("secu_code", "index_id", "date"))
        instruments = ctx.load_raw(self.dependencies[1], unique_key=("order_book_id",))
        cs_instruments = ctx.load_raw(self.dependencies[2], unique_key=("order_book_id",))

        required = {"index_id", "secu_code", "date"}
        missing = required - set(raw.columns)
        if missing:
            raise ValueError(f"rq_cn_indx_component 缺字段: {sorted(missing)}")
        if "secu_code" not in cs_instruments.columns:
            raise ValueError("rq_cn_cs_instrument 缺字段: secu_code")

        symbols = sorted(str(v) for v in cs_instruments["secu_code"].dropna().unique())
        symbol_index = pd.Index(symbols, name="symbol")
        meta = _sw1_index_meta(instruments)

        frame = raw.loc[:, ["index_id", "secu_code", "date"]].copy()
        frame["_index_obid"] = _normalize_raw_index_ids(frame, instruments)
        frame = frame[frame["_index_obid"].isin(SW1_INDEX_CODES)]
        frame["date"] = pd.to_datetime(frame["date"], errors="coerce").dt.normalize()
        frame["secu_code"] = frame["secu_code"].astype(str)
        frame = frame.dropna(subset=["date", "secu_code", "_index_obid"])
        if frame.empty:
            raise ValueError("rq_cn_indx_component 中没有申万一级 801xxx.INDX 成分记录")

        # ── (1) 快照存在集 (event_date, code) — 交集为空的快照也会"清空"该指数状态 ──
        snap_keys = (
            frame[["date", "_index_obid"]]
            .drop_duplicates()
            .rename(columns={"date": "snap_date"})
            .sort_values("snap_date", kind="mergesort")
        )
        # ── (2) 成员长表 (snap_date, code, symbol ∈ A股全集) ─────────────────────
        members = (
            frame[frame["secu_code"].isin(set(symbol_index))]
            .loc[:, ["date", "_index_obid", "secu_code"]]
            .drop_duplicates()
            .rename(columns={"date": "snap_date"})
        )
        # ── (3) 每 (事件日, 指数) → 最近成分快照日 (backward as-of, 含当日) ────────
        event_dates = pd.DatetimeIndex(frame["date"].unique()).sort_values()
        codes = sorted(frame["_index_obid"].unique())
        grid = pd.DataFrame(
            {
                "date": event_dates.repeat(len(codes)),
                "_index_obid": list(codes) * len(event_dates),
            }
        )
        asof = pd.merge_asof(
            grid,
            snap_keys,
            left_on="date",
            right_on="snap_date",
            by="_index_obid",
            direction="backward",
        ).dropna(subset=["snap_date"])
        # ── (4) join 成员 → (事件日, 指数, 股票); 空快照/无状态指数天然无行 ─────────
        joined = asof.merge(members, on=["_index_obid", "snap_date"], how="inner")
        # ── (5) active 区间过滤 + 静态优先序 (listed_date fillna 1900, industry_code) ─
        meta_rank = meta.reset_index()
        meta_rank["_priority_date"] = meta_rank["listed_date"].fillna(pd.Timestamp("1900-01-01"))
        meta_rank = meta_rank.sort_values(["_priority_date", "industry_code"]).reset_index(drop=True)
        meta_rank["_rank"] = meta_rank.index
        joined = joined.merge(
            meta_rank[["order_book_id", "listed_date", "de_listed_date", "industry_code", "_rank"]],
            left_on="_index_obid",
            right_on="order_book_id",
            how="left",
        )
        active = (joined["listed_date"].isna() | (joined["listed_date"] <= joined["date"])) & (
            joined["de_listed_date"].isna() | (joined["date"] < joined["de_listed_date"])
        )
        joined = joined[active]
        # ── (6) 同 (事件日, 股票) 多 active 行业 → rank keep-last 覆盖 (原逐 code 升序覆盖写) ─
        joined = joined.sort_values(["date", "secu_code", "_rank"], kind="mergesort").drop_duplicates(
            ["date", "secu_code"], keep="last"
        )
        if joined.empty:
            raise ValueError("申万一级行业成分未生成任何有效状态快照")
        # ── (7) pivot → 全 symbol 列 → MultiIndex(ann=biz=事件日) float32 宽表 ────
        snapshots = joined.pivot(index="date", columns="secu_code", values="industry_code")
        snapshots = snapshots.reindex(columns=symbol_index)
        snapshots.index = pd.DatetimeIndex(snapshots.index, name="date")
        snapshots = snapshots.sort_index().astype("float32")
        matrix = snapshots.copy()
        matrix.index = pd.MultiIndex.from_arrays(
            [matrix.index, matrix.index],
            names=["ann_date", "biz_date"],
        )
        return matrix
