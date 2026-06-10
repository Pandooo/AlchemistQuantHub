"""ricequant 事件流 matrix 专用 builder (raw_state 长表, 非 OTV pivot).

registry 契约 (matrix_registry/core.yaml) 中 dividend_event_stream /
ricequant_split_event_stream 的 runner 落点 — 事件长表不走 raw_to_matrix 5 形态
pivot handler, 由本脚本完成 required_transform + 落盘 + .md 4 节生成.

构建产物 (matrix_class=raw_state, 事件长表, 消费端自过滤):
- ricequant_cn_eq_stock_dividend_event   ← raw cn_cs_dividend
    rqalpha bridge DividendConfig(mode=matrix) 消费 (get_dividend 逐笔事件)
    列: order_book_id / announcement_date / ex_dividend_date / book_closure_date
        / payable_date / dividend_cash_before_tax / round_lot
    语义验证 (2026-06-10): dividend_cash_before_tax 为"每 round_lot(=10) 股"口径,
    与 rqalpha sys_accounts 入账公式 shares/round_lot*cash 配对, 原样传递即正确.
- ricequant_cn_eq_stock_split_event      ← raw cn_cs_split
    rqalpha bridge SplitConfig(mode=matrix) 消费 (get_split)
    列: order_book_id / ex_date / split_factor
    语义验证 (2026-06-10): raw cum_factor 实为单次比例 (000001.SZ 多次送转样本
    1.1/1.3/1.6 非连乘), 本脚本用 to/from 显式重算, 不依赖 cum_factor 命名.
- ricequant_cn_eq_stock_buy_back_event   ← raw cn_cs_buy_back
    策略 prepare() 经 MatrixAdapter.get_matrix 消费 (事件长表自过滤)
    列: symbol / date / procedure / purpose / buy_back_volume / buy_back_value
        / buy_back_percent / value_floor / value_ceiling / write_off_date
    保留全部 procedure 阶段行 (预案/实施/完成/终止) — matrix 为通用资产,
    不绑定单一策略的过滤逻辑.

用法:
    .venv/bin/python3 data/pipeline/sources/ricequant/build_event_stream_matrices.py \
        [--only dividend|split|buy_back] [--matrix-root .data/matrix]
"""

from __future__ import annotations

import argparse
import glob
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[4]

from quant_core.data.adapter.md_generator import (  # noqa: E402
    AlternativeRefs,
    Limits,
    MatrixMd,
    RawUsage,
    SourceInfo,
)
from quant_core.data.adapter.symbol_normalize import normalize_symbol  # noqa: E402


def _load_raw_all(dataset: str) -> pd.DataFrame:
    """全量加载 raw 年度分区 (全量铁律: 不切时间窗)."""
    raw_dir = PROJECT_ROOT / ".data" / "raw" / "ricequant" / dataset
    files = sorted(glob.glob(str(raw_dir / "*.parquet")))
    if not files:
        raise FileNotFoundError(f"raw 数据集为空: {raw_dir}")
    return pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)


def _write_event_matrix(
    df: pd.DataFrame,
    matrix_name: str,
    md: MatrixMd,
    matrix_root: Path,
) -> Path:
    md.validate_complete()
    matrix_root.mkdir(parents=True, exist_ok=True)
    pq_path = matrix_root / f"{matrix_name}.parquet"
    df.to_parquet(pq_path, index=False)
    md.write(root=matrix_root)
    print(f"[OK] {matrix_name}: {len(df)} 事件行 → {pq_path}")
    return pq_path


def _time_range(series: pd.Series) -> str:
    d = pd.to_datetime(series.dropna())
    return f"{d.min().date()} - {d.max().date()}"


def build_dividend_event(matrix_root: Path) -> Path:
    raw = _load_raw_all("cn_cs_dividend")
    df = raw.rename(columns={"declaration_announcement_date": "announcement_date"})
    # 契约 required_transform: ex_dividend_date 非空且现金分红 > 0
    df = df[df["ex_dividend_date"].notna() & (df["dividend_cash_before_tax"] > 0)]
    df["order_book_id"] = df["secu_code"].map(lambda s: normalize_symbol(s, "stock"))
    cols = [
        "order_book_id", "announcement_date", "ex_dividend_date",
        "book_closure_date", "payable_date", "dividend_cash_before_tax", "round_lot",
    ]
    df = df[cols].sort_values(["order_book_id", "ex_dividend_date"]).reset_index(drop=True)
    md = MatrixMd(
        matrix_name="ricequant_cn_eq_stock_dividend_event",
        source_info=SourceInfo(
            matrix_source="ricequant.cn_cs_dividend - 分红事件流",
            transform_desc=(
                "事件长表 raw_state (非 OTV pivot): 过滤 ex_dividend_date 非空且 "
                "dividend_cash_before_tax>0, 列映射 declaration_announcement_date→"
                "announcement_date, symbol 归一 Wind 格式。dividend_cash_before_tax 为"
                "每 round_lot(=10) 股口径, 与 rqalpha 入账公式 shares/round_lot*cash 配对。"
            ),
            matrix_class="raw_state",
            rebuild_hint=(
                ".venv/bin/python3 data/pipeline/sources/ricequant/"
                "build_event_stream_matrices.py --only dividend"
            ),
        ),
        raw_usage=RawUsage(
            raw_path=".data/raw/ricequant/cn_cs_dividend",
            raw_fields=[
                "secu_code", "declaration_announcement_date", "ex_dividend_date",
                "book_closure_date", "payable_date", "dividend_cash_before_tax", "round_lot",
            ],
            extract_snippet="load all yearly parquet; filter ex_date notna & cash>0; rename + normalize",
        ),
        limits=Limits(
            scope="A 股全市场",
            time_range=_time_range(df["ex_dividend_date"]),
            adjusted="不复权 (事件流)",
            frequency="event",
            known_limitations=[
                "rqalpha get_dividend 消费, 事件粒度=每次除息",
                "round_lot=10 为派息基数 (每10股派 cash 元), 非送转比例 — raw README 字段注释有误",
            ],
        ),
        alternatives=AlternativeRefs(
            same_type_diff_source=[{
                "path": "matrix/ricequant_cn_eq_stock_dividend_event_cash_before_tax_per_share",
                "diff_desc": "OTV 宽表版 (ann=宣告日/biz=除权日, 每股口径), 信号端用; 本事件流为 rqalpha 入账用",
            }],
        ),
    )
    return _write_event_matrix(df, "ricequant_cn_eq_stock_dividend_event", md, matrix_root)


def build_split_event(matrix_root: Path) -> Path:
    raw = _load_raw_all("cn_cs_split")
    df = raw.copy()
    # 契约 required_transform: 有效送转事件; split_factor 用 to/from 显式重算
    df = df[
        df["ex_dividend_date"].notna()
        & (df["split_coefficient_from"] > 0)
        & (df["split_coefficient_to"] > 0)
    ]
    df["split_factor"] = df["split_coefficient_to"] / df["split_coefficient_from"]
    df = df[df["split_factor"] != 1.0]
    df["order_book_id"] = df["secu_code"].map(lambda s: normalize_symbol(s, "stock"))
    df = df.rename(columns={"ex_dividend_date": "ex_date"})
    df = df[["order_book_id", "ex_date", "split_factor"]].sort_values(
        ["order_book_id", "ex_date"]
    ).reset_index(drop=True)
    md = MatrixMd(
        matrix_name="ricequant_cn_eq_stock_split_event",
        source_info=SourceInfo(
            matrix_source="ricequant.cn_cs_split - 送转事件流",
            transform_desc=(
                "事件长表 raw_state: 过滤有效送转 (from/to>0, factor≠1), "
                "split_factor=to/from 显式重算 (raw cum_factor 实为单次比例, 不依赖其命名), "
                "ex_dividend_date→ex_date, symbol 归一 Wind 格式。"
            ),
            matrix_class="raw_state",
            rebuild_hint=(
                ".venv/bin/python3 data/pipeline/sources/ricequant/"
                "build_event_stream_matrices.py --only split"
            ),
        ),
        raw_usage=RawUsage(
            raw_path=".data/raw/ricequant/cn_cs_split",
            raw_fields=[
                "secu_code", "ex_dividend_date",
                "split_coefficient_from", "split_coefficient_to",
            ],
            extract_snippet="load all yearly parquet; split_factor=to/from; filter factor!=1",
        ),
        limits=Limits(
            scope="A 股全市场",
            time_range=_time_range(df["ex_date"]),
            adjusted="不复权 (事件流)",
            frequency="event",
            known_limitations=[
                "rqalpha get_split 消费, split_factor=单次拆股倍数 (持仓股数×factor)",
            ],
        ),
        alternatives=AlternativeRefs(),
    )
    return _write_event_matrix(df, "ricequant_cn_eq_stock_split_event", md, matrix_root)


def build_buy_back_event(matrix_root: Path) -> Path:
    raw = _load_raw_all("cn_cs_buy_back")
    df = raw.copy()
    df = df[df["date"].notna() & df["secu_code"].notna()]
    df["symbol"] = df["secu_code"].map(lambda s: normalize_symbol(s, "stock"))
    cols = [
        "symbol", "date", "procedure", "purpose", "share_type", "buy_back_mode",
        "buy_back_volume", "buy_back_value", "buy_back_percent",
        "volume_floor", "volume_ceiling", "value_floor", "value_ceiling",
        "buy_back_start_date", "buy_back_end_date", "write_off_date",
    ]
    df = df[cols].sort_values(["symbol", "date"]).reset_index(drop=True)
    md = MatrixMd(
        matrix_name="ricequant_cn_eq_stock_buy_back_event",
        source_info=SourceInfo(
            matrix_source="ricequant.cn_cs_buy_back (rqdatac.get_buy_back) - A股股份回购事件流",
            transform_desc=(
                "事件长表 raw_state (非 OTV pivot): 保留全部 procedure 阶段行 "
                "(预案/决案/实施中/实施完成/终止 — 通用资产不绑定单一策略过滤), "
                "symbol 归一 Wind 格式, 按 (symbol, date) 排序。ann 语义列=date (公告日)。"
                "消费端按 procedure/purpose/date 自过滤 (如注销型回购: procedure=='实施完成' "
                "且 purpose 含注销语义且 date<=T)。"
            ),
            matrix_class="raw_state",
            rebuild_hint=(
                ".venv/bin/python3 data/pipeline/sources/ricequant/"
                "build_event_stream_matrices.py --only buy_back"
            ),
        ),
        raw_usage=RawUsage(
            raw_path=".data/raw/ricequant/cn_cs_buy_back",
            raw_fields=[
                "secu_code", "date", "procedure", "purpose", "buy_back_volume",
                "buy_back_value", "buy_back_percent", "value_floor", "value_ceiling",
                "write_off_date",
            ],
            extract_snippet="load all yearly parquet; keep all procedure rows; normalize symbol",
        ),
        limits=Limits(
            scope="A 股全市场",
            time_range=_time_range(df["date"]),
            adjusted="不复权 (事件流)",
            frequency="event",
            known_limitations=[
                "预案行仅 ~341 条 vs 实施完成 ~14546 条, 无计划 ID — 预案↔完成无法关联, 不支持计划级完成率",
                "purpose 为公告原文自由文本 (非枚举), 注销语义需关键词匹配 + 激励注销排除",
                "buy_back_value/volume/percent 在预案阶段为 NaN, 实施完成后填充",
                "PIT 消费: 按 date (公告日) <= T 过滤; write_off_date 滞后且部分缺失, 不可作信号时点",
            ],
        ),
        alternatives=AlternativeRefs(
            same_type_diff_source=[{
                "path": "raw/gild/README",
                "diff_desc": "聚源 LC_SharesRepurchase 专题表 (源端存在未落地, 预案+实施双行可支持计划级完成率, 待接入)",
            }],
        ),
    )
    return _write_event_matrix(df, "ricequant_cn_eq_stock_buy_back_event", md, matrix_root)


BUILDERS = {
    "dividend": build_dividend_event,
    "split": build_split_event,
    "buy_back": build_buy_back_event,
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", choices=list(BUILDERS), default=None, help="只构建指定事件流")
    parser.add_argument("--matrix-root", default=str(PROJECT_ROOT / ".data" / "matrix"))
    args = parser.parse_args()

    targets = [args.only] if args.only else list(BUILDERS)
    root = Path(args.matrix_root)
    for name in targets:
        BUILDERS[name](root)


if __name__ == "__main__":
    main()
