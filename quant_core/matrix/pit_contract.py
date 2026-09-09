"""PIT matrix 的输出契约 —— 覆盖 build() 的自由实现最后必须过这道门。

## 为什么需要这个模块

matrix 有两条构建路径:

- **声明式**: 不覆盖 build(), runner 按 `form` + `fields_spec` 走 raw_to_matrix.convert,
  成形由管线保证。
- **自由实现**: 覆盖 build() 自己算, 返回 frame 直接落盘 —— `builder._build_frame`
  **不做任何格式转换**, 拿到什么写什么。

第二条路径上, 2026-09-09 之前**没有任何格式校验**: 只检查了「是不是 DataFrame」和
「非空」。这意味着一个 build() 完全可以返回长表、返回单 index、返回 ann_date 是字符串
的 frame, 照样落盘 —— 坏 matrix 要到消费端 `MatrixAdapter.get_matrix(T=...)` 切片
出空结果时才暴露, 而那时已经隔了好几层。

本模块把「PIT matrix 长什么样」写成可执行的契约, 在落盘前拦截。

## PIT matrix 的形状

    行索引: MultiIndex(ann_date, biz_date)   两层都是 datetime64
    列:     symbol (证券代码)
    值:     标量

`ann_date` 是**可见日** (公告日/交易日), `biz_date` 是**业务日** (报告期/交易日)。
行情类两者相同; 财报类 ann_date > biz_date (2024Q1 报表在 2024-04 才公告)。
消费端 `get_matrix(name, T=截面日期)` 按 `ann_date <= T` 切片再 `groupby(biz_date).last()`,
PIT 安全由这个结构保证 —— 结构错了, 防未来信息就无从谈起。
"""

from __future__ import annotations

from typing import Any, Iterable

import pandas as pd

#: PIT matrix 的行索引层名, 顺序固定
PIT_INDEX: tuple[str, str] = ("ann_date", "biz_date")


class PITContractError(ValueError):
    """frame 不满足 PIT 契约。信息里带 matrix 名和具体哪条不满足。"""


def validate_pit_frame(
    df: Any,
    matrix_name: str = "",
    *,
    allow_nat_ann: bool = False,
    check_ann_ge_biz: bool = True,
) -> None:
    """校验 frame 是否是合法 PIT matrix, 不合法抛 PITContractError。

    allow_nat_ann: ann_date 允许 NaT。默认不允许 —— NaT 行在
        `ann_date <= T` 下**恒为假**, 等于永远取不到, 是静默丢数据。
        store 有 NAT_DAY 哨兵能保真落盘, 所以确实需要保留时才打开这个开关。
    check_ann_ge_biz: 检查 ann_date >= biz_date。业务上"公告日早于报告期"
        意味着未来信息泄漏, 是硬伤; 但预告类数据可能合法违反, 故留开关。
    """
    who = f"{matrix_name}: " if matrix_name else ""

    if not isinstance(df, pd.DataFrame):
        raise PITContractError(f"{who}必须是 pandas.DataFrame, 收到 {type(df).__name__}")
    if df.empty:
        raise PITContractError(f"{who}frame 为空")

    idx = df.index
    if not isinstance(idx, pd.MultiIndex) or idx.nlevels != 2:
        raise PITContractError(
            f"{who}行索引必须是 2 层 MultiIndex{PIT_INDEX}, "
            f"收到 {type(idx).__name__}(nlevels={getattr(idx, 'nlevels', 1)})。"
            f"长表请先用 to_pit() 成形。")
    if tuple(idx.names) != PIT_INDEX:
        raise PITContractError(f"{who}索引层名必须是 {PIT_INDEX}, 收到 {tuple(idx.names)}")

    for lvl, name in enumerate(PIT_INDEX):
        values = idx.get_level_values(lvl)
        if not pd.api.types.is_datetime64_any_dtype(values):
            raise PITContractError(
                f"{who}{name} 必须是 datetime64, 收到 {values.dtype}。"
                f"字符串日期请先 pd.to_datetime()")

    ann = idx.get_level_values(0)
    biz = idx.get_level_values(1)
    if not allow_nat_ann and ann.isna().any():
        n = int(ann.isna().sum())
        raise PITContractError(
            f"{who}ann_date 含 {n} 个 NaT —— PIT 切片 (ann_date <= T) 对 NaT 恒为假, "
            f"这些行永远取不到。确需保留请传 allow_nat_ann=True")

    if idx.duplicated().any():
        n = int(idx.duplicated().sum())
        sample = idx[idx.duplicated()][:3].tolist()
        raise PITContractError(
            f"{who}(ann_date, biz_date) 有 {n} 处重复, 样例 {sample}。"
            f"同一可见日的同一业务日只能有一行 —— 多口径请拆成多个 matrix, "
            f"或先按业务规则去重")

    if check_ann_ge_biz:
        both = ~(ann.isna() | biz.isna())
        bad = both & (ann < biz)
        if bad.any():
            n = int(bad.sum())
            i = int(bad.argmax())
            raise PITContractError(
                f"{who}有 {n} 行 ann_date < biz_date (样例 ann={ann[i]} < biz={biz[i]})。"
                f"公告日早于报告期意味着未来信息。预告类数据确需如此请传 "
                f"check_ann_ge_biz=False")

    cols = df.columns
    if cols.duplicated().any():
        dup = cols[cols.duplicated()].unique().tolist()[:5]
        raise PITContractError(f"{who}列 (symbol) 有重复: {dup}")
    if any(c in PIT_INDEX for c in cols):
        raise PITContractError(
            f"{who}列名不能占用索引层名 {PIT_INDEX} —— 说明 reset_index 后没重新 set_index")


def to_pit(
    df: pd.DataFrame,
    *,
    symbol: str,
    value: str,
    ann_date: str,
    biz_date: str | None = None,
    agg: str = "last",
) -> pd.DataFrame:
    """长表 → PIT matrix。DuckDB 查出来的是长表, 用这个成形。

        ctx.to_pit(long_df, symbol="SecuCode", value="ClosePrice", ann_date="TradingDay")

    biz_date 省略时取 ann_date (行情类 ann == biz)。
    同一 (ann, biz, symbol) 有多行时按 agg 归并 ("last"/"first"/"max"/"min"/"sum"/"mean") ——
    默认 last 对应「同一可见日的多次修订取最后一次」。
    """
    if not isinstance(df, pd.DataFrame):
        raise PITContractError(f"to_pit 需要 DataFrame, 收到 {type(df).__name__}")
    biz_date = biz_date or ann_date
    need = {symbol, value, ann_date, biz_date}
    missing = need - set(df.columns)
    if missing:
        raise PITContractError(f"to_pit: 列不存在 {sorted(missing)}; frame 有 {list(df.columns)[:12]}")

    out = df[[ann_date, biz_date, symbol, value]].copy() if biz_date != ann_date \
        else df[[ann_date, symbol, value]].copy()
    out["__ann"] = pd.to_datetime(out[ann_date], errors="coerce")
    out["__biz"] = pd.to_datetime(out[biz_date], errors="coerce") if biz_date != ann_date \
        else out["__ann"]

    pivoted = out.pivot_table(index=["__ann", "__biz"], columns=symbol,
                              values=value, aggfunc=agg)
    pivoted.index.names = list(PIT_INDEX)
    pivoted.columns.name = None
    return pivoted.sort_index()


def describe_pit(df: pd.DataFrame) -> dict[str, Any]:
    """给日志/报错用的一句话体检 —— 不抛异常。"""
    if not isinstance(df, pd.DataFrame) or df.empty:
        return {"ok": False, "why": "非 DataFrame 或空"}
    idx = df.index
    ok = isinstance(idx, pd.MultiIndex) and tuple(idx.names) == PIT_INDEX
    d: dict[str, Any] = {"ok": ok, "rows": len(df), "symbols": df.shape[1],
                         "index_names": tuple(idx.names)}
    if ok:
        ann = idx.get_level_values(0)
        d["ann_range"] = (str(ann.min()), str(ann.max()))
    return d
