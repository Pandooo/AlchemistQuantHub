"""MatrixAdapter — 按需查询接口 (主入口)。

任何模块取数都走这里。内部:
1. 找 .data/matrix/<name>.parquet
2. 调 time_consistency.check (传入 raw_paths 时)
3. 不一致 → 抛警告 (M1) / 自动 update (M2 接 raw loader 后)
4. 返回 matrix DataFrame (按 start/end/universe/columns 切片)
"""

from __future__ import annotations

import warnings
from pathlib import Path
from typing import Any, Iterable

import pandas as pd

from quant_core.data.adapter.matrix_updater import MatrixUpdater
from quant_core.data.adapter.raw_to_matrix import FormType, convert
from quant_core.data.adapter.symbol_normalize import normalize_symbol, parse_asset_cat
from quant_core.data.adapter.time_consistency import check


def _otv_sparse_ffill_to_calendar(
    df: pd.DataFrame, target_calendar: list[str] | pd.DatetimeIndex
) -> pd.DataFrame:
    """稀疏 OTV → 日历 dense ffill (不改列结构, 只 reindex+ffill).

    Args:
        df: 稀疏 OTV matrix, index=DatetimeIndex 或 int (OV 快照), columns=stock, value=numeric
        target_calendar: 目标日历

    Returns:
        dense OTV: index=DatetimeIndex (日频), columns 与原 df 一致, value ffill.
    """
    cal_idx = pd.DatetimeIndex(pd.to_datetime(target_calendar), name="date")

    # OV 静态快照 (int idx=[0]): broadcast 到全日历
    if not isinstance(df.index, pd.DatetimeIndex):
        try:
            df = df.copy()
            df.index = pd.DatetimeIndex(pd.to_datetime(df.index), name="date")
        except Exception:
            if len(df) == 1:
                return pd.DataFrame(
                    [df.iloc[0].values] * len(cal_idx),
                    index=cal_idx, columns=df.columns,
                )
            raise

    df_ff = df.ffill()
    df_daily = df_ff.reindex(cal_idx, method="ffill")
    df_daily.index.name = "date"
    return df_daily


def _otv_to_industry_dummy(
    df: pd.DataFrame, target_calendar: list[str] | pd.DatetimeIndex
) -> pd.DataFrame:
    """OTV industry membership → OOTV one-hot dummy.

    Args:
        df: OTV matrix, index=DatetimeIndex (调整日), columns=stock_code,
            value=industry_code. NaN 表示该 stock 当日无变更.
        target_calendar: 目标交易日历

    Returns:
        OOTV DataFrame, index=DatetimeIndex, columns=MultiIndex(industry, stock),
        value=1.0 表示 t 时刻 stock 属于 industry, NaN 表示不属于.
    """
    cal_idx = pd.DatetimeIndex(pd.to_datetime(target_calendar), name="date")

    if not isinstance(df.index, pd.DatetimeIndex):
        df = df.copy()
        df.index = pd.DatetimeIndex(pd.to_datetime(df.index), name="date")

    df_ff = df.ffill()
    df_daily = df_ff.reindex(cal_idx, method="ffill")
    long = df_daily.stack(future_stack=True).rename("industry").reset_index()
    long.columns = ["date", "stock", "industry"]
    long = long.dropna(subset=["industry"])
    if long.empty:
        return pd.DataFrame(index=cal_idx)
    long["dummy"] = 1.0
    ootv = long.pivot_table(
        index="date",
        columns=["industry", "stock"],
        values="dummy",
        aggfunc="first",
    )
    ootv.index.name = "date"
    ootv = ootv.reindex(cal_idx)
    ootv.columns.names = ["industry", "stock"]
    return ootv


class MatrixAdapter:
    """统一查询接口。"""

    def __init__(self, matrix_root: str | Path = ".data/matrix") -> None:
        self.matrix_root = Path(matrix_root)
        self.updater = MatrixUpdater(self.matrix_root)

    def get_matrix(
        self,
        name: str,
        *,
        T: str | pd.Timestamp | None = None,
        start: str | None = None,
        end: str | None = None,
        universe: list[str] | None = None,
        columns: list[str] | None = None,
        raw_paths: Iterable[str | Path] | None = None,
        warn_stale: bool = True,
        # ★ PIT 重采样 (季度/年度 → 日频) — deprecated, 双 index 架构下用 T 参数替代
        pit_anchor_matrix: str | None = None,
        target_calendar: list[str] | pd.DatetimeIndex | None = None,
        # ★ industry membership 转换 (sparse OTV → dense OOTV one-hot dummy)
        as_industry_dummy: bool = False,
    ) -> pd.DataFrame:
        """加载 matrix; PIT 重采样 / industry dummy 转换可选.

        Args:
            name: matrix 名 (无 .parquet 后缀)
            start/end: ★ **消费端切片**时间窗 (按 index 字符串比较, e.g. '2018-01-01').
                **使用限制 (硬约束)**:
                - 仅用于日频/小时频/分钟频/tick 级数据的消费切片 (短期回测需要少加载数据加速)
                - 季度/年度 matrix (财报类) 不要用 start/end — 全量加载, 用 PIT 重采样按需切到日频
                - matrix 自身已经是全量存储 (build 时不切, 见 raw_to_matrix.convert), 此参数只是
                  让消费方按需读子区间, 不影响 matrix 文件本身
                - **禁止**用 start/end 模拟"build 一个短区间 matrix" — matrix 必须全量, 短区间走切片读
            universe/columns: 列筛选
            raw_paths: 时间一致性检查 (可选)
            warn_stale: 是否在 raw 不一致时 warn
            pit_anchor_matrix: 配套 PIT matrix 名 (e.g. infopubldate_days_q).
                非空时把本 matrix (enddate 索引) 按 anchor 重采样到 target_calendar 日频.
                走 quant_core.data.adapter.pit_resampler.asof_resample_to_daily.
            target_calendar: PIT 重采样 / industry dummy 转换的目标交易日历;
                pit_anchor_matrix 或 as_industry_dummy 非空时必填.
            as_industry_dummy: True 时把 industry membership OTV (index=调整日,
                columns=stock, value=industry_code) 转 OOTV one-hot dummy
                (index=日历日, columns=MultiIndex(industry, stock), value=1.0).
                内部走: (1) ffill 在原 index 内传播初始 industry; (2) reindex 到
                target_calendar + ffill; (3) pivot 成 (date × (industry, stock)) → 1.0.
                适用: gild zx1/sw1 行业 OTV, gild HS300/ZZ500 成分股 OTV 等
                "调整事件 + 状态在调整间稳定" 的 membership 类数据.

        PIT 行为: backward merge_asof — 每个 target_date t 取 anndate ≤ t 的最近一期 value,
        不引入 t+1 之后信息.
        Industry dummy 行为: ffill — t 时刻 industry 取 ≤ t 的最近一次调整, 不引入 t+1 调整.
        """
        path = self.matrix_root / f"{name}.parquet"
        if not path.exists():
            raise FileNotFoundError(f"matrix {path} 不存在; 调用 raw_to_matrix() 先转换")
        if raw_paths is not None and warn_stale:
            report = check(name, self.matrix_root, raw_paths)
            if not report.is_consistent:
                warnings.warn(
                    f"[matrix_query] {name} 时间一致性警告: {report.issues}; 调用 update_matrix() 修复",
                    stacklevel=2,
                )
        df = pd.read_parquet(path)

        # ★ 双 index 架构: MultiIndex(ann_date, biz_date) → PIT 视图
        if isinstance(df.index, pd.MultiIndex) and df.index.nlevels == 2:
            if T is not None:
                T_ts = pd.Timestamp(T)
                ann_dates = df.index.get_level_values("ann_date")
                df = df[ann_dates <= T_ts]
            if not df.empty:
                df = df.reset_index(level="ann_date", drop=True)
                # 每个 biz_date 可能有多行 (不同 stock 在不同 ann_date 公告)
                # 需要 per-column 取最新非空值, 而非 row-level last
                df = df.groupby(level=0).apply(
                    lambda g: g.ffill().iloc[-1] if len(g) > 1 else g.iloc[0]
                )
            # df 现在 index=biz_date, columns=symbol

        # OV 快照: index=[0] → 替换为 parquet 文件 mtime 的日期 Timestamp
        if len(df) == 1 and not isinstance(df.index, (pd.DatetimeIndex, pd.MultiIndex)):
            mtime = pd.Timestamp.fromtimestamp(path.stat().st_mtime).normalize()
            df.index = pd.DatetimeIndex([mtime], name="date")

        # ★ PIT 重采样分支 (deprecated — 双 index 下用 T 参数; 保留兼容旧单 index matrix)
        if pit_anchor_matrix is not None:
            if target_calendar is None:
                raise ValueError(
                    f"get_matrix({name!r}) 启用 pit_anchor_matrix 需要传 target_calendar"
                )
            anchor_path = self.matrix_root / f"{pit_anchor_matrix}.parquet"
            if not anchor_path.exists():
                raise FileNotFoundError(
                    f"PIT anchor matrix {anchor_path} 不存在; 无法重采样"
                )
            from quant_core.data.adapter.pit_resampler import asof_resample_to_daily
            anchor_df = pd.read_parquet(anchor_path)
            df = asof_resample_to_daily(df, anchor_df, target_calendar)

        # ★ industry dummy 转换分支 (在 start/end 切之前做, 与 PIT 分支互斥)
        if as_industry_dummy:
            if pit_anchor_matrix is not None:
                raise ValueError(
                    f"get_matrix({name!r}) as_industry_dummy 与 pit_anchor_matrix 互斥"
                )
            if target_calendar is None:
                raise ValueError(
                    f"get_matrix({name!r}) 启用 as_industry_dummy 需要传 target_calendar"
                )
            df = _otv_to_industry_dummy(df, target_calendar)

        if start is not None:
            df = df.loc[df.index >= start]
        if end is not None:
            df = df.loc[df.index <= end]
        cols = columns or universe
        if cols:
            asset_cat = parse_asset_cat(name)
            cols = [normalize_symbol(c, asset_cat) for c in cols]
            df = df.reindex(columns=cols)
        return df

    def raw_to_matrix(
        self,
        *,
        raw_df: pd.DataFrame,
        matrix_name: str,
        form: FormType,
        fields_spec: dict[str, Any],
        md_meta: dict[str, Any],
        user: str = "agent",
        version: str = "v1",
    ) -> list[Path]:
        return convert(
            raw_df=raw_df,
            matrix_name=matrix_name,
            form=form,
            fields_spec=fields_spec,
            md_meta=md_meta,
            matrix_root=self.matrix_root,
            user=user,
            version=version,
        )

    def update_matrix(self, name: str, *, rebuild_callback=None):
        return self.updater.update(name, mode="rebuild", rebuild_callback=rebuild_callback)

    def list(self, *, source_prefix: str | None = None) -> list[str]:
        names = sorted(p.stem for p in self.matrix_root.glob("*.parquet"))
        if source_prefix:
            names = [n for n in names if n.startswith(f"{source_prefix}_")]
        return names
