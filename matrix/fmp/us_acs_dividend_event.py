"""FMP 美股现金分红事件 → RQAlpha 事件长表。

股票价格已经 split-adjusted，因此现金额使用 provider ``adjDividend``；
不生成价格复权因子，也不启用 split event。
"""

from __future__ import annotations

import hashlib
import json

import numpy as np
import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.raw_loader import MatrixBuildError

_CALENDAR_MATRIX = "fmp_us_all_market_trading_calendar_1d_is_open"
_RAW_FIELDS = (
    "symbol",
    "date",
    "recordDate",
    "paymentDate",
    "declarationDate",
    "adjDividend",
    "dividend",
    "yield",
    "frequency",
)
_RAW_EVENT_KEY = (
    "symbol",
    "date",
    "recordDate",
    "paymentDate",
    "declarationDate",
    "adjDividend",
    "dividend",
)
_LOADER = {
    "type": "ParquetPartitionLoader",
    "mode": "incremental_with_overlap",
    "overlap_days": 180,
    "merge_policy": "keep_last",
    "select_columns": list(_RAW_FIELDS),
}


def _date_series(frame: pd.DataFrame, field: str, *, required: bool) -> pd.Series:
    source = frame[field]
    nonblank = source.notna() & source.astype("string").str.strip().ne("")
    parsed = pd.to_datetime(source.where(nonblank), errors="coerce").dt.normalize()
    if parsed.loc[nonblank].isna().any() or (required and parsed.isna().any()):
        raise MatrixBuildError(f"FMP dividend raw {field} 含无效日期")
    return parsed


def _event_sha256(group: pd.DataFrame) -> str:
    records = []
    for row in group.loc[:, _RAW_EVENT_KEY].itertuples(index=False, name=None):
        records.append(
            [
                value.strftime("%Y-%m-%d") if isinstance(value, pd.Timestamp) else value
                for value in row
            ]
        )
    payload = json.dumps(
        records,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


class FmpUsAcsDividendEventMatrix(BaseMatrix):
    """与 RQAlpha ``DividendConfig`` 直接兼容的 RangeIndex 事件表。"""

    matrix_name = "fmp_us_acs_dividend_event"
    source = "fmp"
    author = "panyue"
    raw_cache_dir = "fmp/us_acs_dividend_event"
    matrix_source = "fmp.us_acs_dividend_event - stable/dividends"
    transform_desc = (
        "事件长表；ex-date 前一官方 US session 作为 book_closure_date，"
        "paymentDate 向后对齐首个官方 session；同 symbol/ex-date 事件在同 payable "
        "前提下合并，cash=split-adjusted adjDividend，round_lot=1"
    )
    derivation = "source_normalized"
    owner_code = "matrix/fmp/us_acs_dividend_event.py"
    rebuild_hint = (
        "先更新 fmp/us_acs_dividend_event raw 与官方 US calendar matrix，"
        "再 class-first build fmp_us_acs_dividend_event"
    )
    scope = "NYSE/NASDAQ/AMEX US common-stock candidate universe"
    frequency = "event"
    adjusted = "gross cash dividend adjusted for stock splits (adjDividend)"
    time_range_col = "ex_dividend_date"
    known_limitations = (
        "当前 provider 历史事件快照只用于真实 ex-date/支付日现金账务，不可作提前信号。",
        "税前 gross dividend；不模拟预扣税或投资者账户税务。",
        "RQAlpha 单应收槽要求同证券分红应收不重叠；构建时 fail-closed。",
        "数据集首个官方 session 缺前置持仓确认日，对应边界事件不输出。",
    )
    loader = _LOADER
    dependencies = (
        MatrixDependency(
            ref=".data/raw/fmp/us_acs_dividend_event",
            ref_type="raw",
            fields=_RAW_FIELDS,
        ),
        MatrixDependency(
            ref=_CALENDAR_MATRIX,
            ref_type="matrix",
            fields=("us",),
        ),
    )

    def build(self, ctx):
        raw = ctx.load_raw(
            self.dependencies[0],
            loader=_LOADER,
            date_col="date",
            unique_key=_RAW_EVENT_KEY,
            start=ctx.since,
        )
        missing = [field for field in _RAW_FIELDS if field not in raw.columns]
        if missing:
            raise MatrixBuildError(f"FMP us_acs_dividend_event raw 缺字段: {missing}")
        if raw.empty:
            raise MatrixBuildError("FMP us_acs_dividend_event raw 为空")

        frame = raw.loc[:, _RAW_FIELDS].copy()
        frame["symbol"] = frame["symbol"].astype("string").str.strip().str.upper()
        if frame["symbol"].isna().any() or frame["symbol"].eq("").any():
            raise MatrixBuildError("FMP dividend raw 含空 symbol")
        frame["date"] = _date_series(frame, "date", required=True)
        for field in ("recordDate", "paymentDate", "declarationDate"):
            frame[field] = _date_series(frame, field, required=False)
        for field in ("adjDividend", "dividend", "yield"):
            frame[field] = pd.to_numeric(frame[field], errors="coerce")
        if not np.isfinite(frame["adjDividend"].to_numpy(dtype=float)).all():
            raise MatrixBuildError("FMP dividend raw adjDividend 含空/无穷")
        if (frame["adjDividend"] < 0).any():
            raise MatrixBuildError("FMP dividend raw adjDividend 含负值")
        frame = frame.loc[frame["adjDividend"] > 0].copy()
        if frame.empty:
            raise MatrixBuildError("FMP dividend raw 无正 adjDividend 事件")
        if frame.duplicated(list(_RAW_EVENT_KEY)).any():
            raise MatrixBuildError("FMP dividend raw 完整事件键重复")

        declared_after_ex = frame["declarationDate"].notna() & (
            frame["declarationDate"] > frame["date"]
        )
        paid_before_ex = frame["paymentDate"].notna() & (
            frame["paymentDate"] < frame["date"]
        )
        if declared_after_ex.any() or paid_before_ex.any():
            raise MatrixBuildError(
                "FMP dividend raw 日期逆序: "
                f"declared_after_ex={int(declared_after_ex.sum())} "
                f"paid_before_ex={int(paid_before_ex.sum())}"
            )

        calendar = ctx.load_matrix(_CALENDAR_MATRIX, keep_ann=True)
        if not isinstance(calendar.index, pd.MultiIndex) or calendar.index.nlevels != 2:
            raise MatrixBuildError(f"{_CALENDAR_MATRIX} 必须是双 index matrix")
        ann_dates = pd.DatetimeIndex(calendar.index.get_level_values("ann_date")).normalize()
        sessions = pd.DatetimeIndex(calendar.index.get_level_values("biz_date")).normalize()
        if not ann_dates.equals(sessions) or sessions.has_duplicates:
            raise MatrixBuildError(f"{_CALENDAR_MATRIX} 必须 ann_date==biz_date 且唯一")
        sessions = sessions.sort_values()
        if sessions.empty:
            raise MatrixBuildError(f"{_CALENDAR_MATRIX} 为空")
        session_values = sessions.to_numpy(dtype="datetime64[ns]")

        ex_values = frame["date"].to_numpy(dtype="datetime64[ns]")
        ex_positions = np.searchsorted(session_values, ex_values, side="left")
        exact_ex = (ex_positions < len(session_values)) & (
            session_values[np.minimum(ex_positions, len(session_values) - 1)] == ex_values
        )
        if not exact_ex.all():
            sample = frame.loc[~exact_ex, ["symbol", "date"]].head(20)
            raise MatrixBuildError(
                "FMP dividend ex-date 非官方 US session: "
                f"{sample.to_dict('records')}"
            )
        has_previous = ex_positions > 0
        frame = frame.loc[has_previous].copy()
        ex_positions = ex_positions[has_previous]
        if frame.empty:
            raise MatrixBuildError("FMP dividend 事件均落在 calendar 左边界")
        frame["book_closure_date"] = sessions.take(ex_positions - 1).to_numpy()

        requested_payable = frame["paymentDate"].fillna(frame["date"])
        payable_values = requested_payable.to_numpy(dtype="datetime64[ns]")
        payable_positions = np.searchsorted(session_values, payable_values, side="left")
        if (payable_positions >= len(session_values)).any():
            sample = frame.loc[
                payable_positions >= len(session_values),
                ["symbol", "date", "paymentDate"],
            ].head(20)
            raise MatrixBuildError(
                "FMP dividend payable_date 超出官方 calendar 水位: "
                f"{sample.to_dict('records')}"
            )
        frame["payable_date"] = sessions.take(payable_positions).to_numpy()

        grouped_rows: list[dict[str, object]] = []
        for (symbol, ex_date), group in frame.groupby(["symbol", "date"], sort=True):
            payable_unique = pd.DatetimeIndex(group["payable_date"].dropna().unique())
            if len(payable_unique) != 1:
                raise MatrixBuildError(
                    f"FMP dividend {symbol} {ex_date:%Y-%m-%d} 同 ex-date payable 不唯一"
                )
            declaration = group["declarationDate"].dropna().min()
            record_dates = sorted(
                pd.Timestamp(value).strftime("%Y-%m-%d")
                for value in group["recordDate"].dropna().unique()
            )
            payment_dates = sorted(
                pd.Timestamp(value).strftime("%Y-%m-%d")
                for value in group["paymentDate"].dropna().unique()
            )
            grouped_rows.append(
                {
                    "order_book_id": str(symbol),
                    "announcement_date": declaration,
                    "ex_dividend_date": pd.Timestamp(ex_date),
                    "book_closure_date": pd.Timestamp(group["book_closure_date"].iloc[0]),
                    "payable_date": pd.Timestamp(payable_unique[0]),
                    "dividend_cash_before_tax": float(group["adjDividend"].sum()),
                    "round_lot": 1,
                    "provider_record_dates": ";".join(record_dates),
                    "provider_payment_dates": ";".join(payment_dates),
                    "provider_dividend_sum": float(group["dividend"].sum(min_count=1)),
                    "raw_event_count": int(len(group)),
                    "raw_event_sha256": _event_sha256(group),
                }
            )
        events = pd.DataFrame(grouped_rows).sort_values(
            ["order_book_id", "ex_dividend_date"]
        ).reset_index(drop=True)

        for _, group in events.groupby("order_book_id", sort=False):
            if len(group) < 2:
                continue
            prior_payable = group["payable_date"].iloc[:-1].to_numpy(dtype="datetime64[ns]")
            next_ex = group["ex_dividend_date"].iloc[1:].to_numpy(dtype="datetime64[ns]")
            if (next_ex <= prior_payable).any():
                raise MatrixBuildError(
                    "FMP dividend 存在 RQAlpha 单应收槽无法表示的跨期重叠: "
                    f"symbol={group['order_book_id'].iloc[0]}"
                )
        if events.duplicated(["order_book_id", "book_closure_date"]).any():
            raise MatrixBuildError("FMP dividend 映射后 (order_book_id,book_closure_date) 重复")
        if not np.isfinite(events["dividend_cash_before_tax"]).all():
            raise MatrixBuildError("FMP dividend 输出现金额含非有限值")
        return events
