"""cn_eq_stock_toplist_1d CLI — 全市场股票龙虎榜合并数据集 (v2.3)。

用法:
    .venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_stock_toplist_1d.cli status
    .venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_stock_toplist_1d.cli validate
    .venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_stock_toplist_1d.cli merge \\
        --main-src /tmp/toplist_main --stib-src /tmp/toplist_stib
    .venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_stock_toplist_1d.cli merge \\
        --main-src /tmp/toplist_main --stib-src /tmp/toplist_stib \\
        --year-start 2019 --year-end 2026

数据来源:
    本数据集是"合并产出层", 不直接查 Oracle。v2.3 清理了持久上游目录
    (原 cn_eq_toplist_1d / cn_eq_stib_toplist_1d 已删除), 重建合并表流程:

      1. 在远端 gild 环境: `gild_export.py --only toplist_1d --year-start 1997`
         同时: `gild_export.py --only stib_toplist_1d --year-start 2019`
      2. 本地 import 两批 parquet 到两个临时目录 (例如):
         /tmp/toplist_main/{year}.parquet  (对应 LC_7PercentChange)
         /tmp/toplist_stib/{year}.parquet  (对应 LC_STIBOpTradInfo+Atta)
      3. 运行本 cli 的 merge 命令, 显式传入 --main-src / --stib-src
"""
from __future__ import annotations

import logging
from pathlib import Path

import click
import pandas as pd

from data.pipeline.sources.gild.cn_eq_stock_toplist_1d.structurer import (
    CACHE_ROOT,
    UNIFIED_COLUMNS,
    get_cache_status,
    run_merge,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)


def main():
    cli()


@click.group()
def cli():
    """全市场股票龙虎榜合并数据集 (v2.3, board=main/stib)"""


@cli.command()
def status():
    """查看合并后缓存状态。"""
    rows = get_cache_status()
    if not rows:
        click.echo(f"缓存为空: {CACHE_ROOT}")
        return

    click.echo(f"缓存目录: {CACHE_ROOT}")
    click.echo(f"{'年份':<6} {'总行数':>9} {'大小':>8} {'最早日期':>12} {'最晚日期':>12} {'股票数':>7} {'主板行':>9} {'科创行':>9}")
    click.echo("-" * 84)
    total_rows = 0
    for r in rows:
        if "error" in r:
            click.echo(f"{r['year']:<6} ERROR: {r['error']}")
        else:
            click.echo(
                f"{r['year']:<6} {r['rows']:>9,} {r['size_mb']:>7}MB "
                f"{r['min_date']:>12} {r['max_date']:>12} {r['secu_count']:>7} "
                f"{r['main_rows']:>9,} {r['stib_rows']:>9,}"
            )
            total_rows += r["rows"]
    click.echo("-" * 84)
    click.echo(f"合计: {len(rows)} 年, {total_rows:,} 行")


@cli.command()
@click.option("--main-src", type=click.Path(path_type=Path), required=True,
              help="主板 LC_7PercentChange 原始 parquet 目录 (必填), 要求 {year}.parquet 布局")
@click.option("--stib-src", type=click.Path(path_type=Path), required=True,
              help="科创板 LC_STIBOpTradInfo 原始 parquet 目录 (必填), 要求 {year}.parquet 布局")
@click.option("--year-start", "-s", type=int, default=1997, show_default=True,
              help="合并起始年份")
@click.option("--year-end", "-e", type=int, default=None,
              help="合并终止年份 (默认当前年+1)")
def merge(main_src: Path, stib_src: Path, year_start: int, year_end: int | None):
    """从上游两个子数据集合并到 cn_eq_stock_toplist_1d。

    v2.3 不再持久化上游目录, 用户需在每次重建时显式传入 --main-src / --stib-src。
    """
    click.echo(f"开始合并: main_src={main_src}, stib_src={stib_src}")
    click.echo(f"         year_start={year_start}, year_end={year_end or '当前年+1'}")
    result = run_merge(
        main_src=main_src,
        stib_src=stib_src,
        year_start=year_start,
        year_end=year_end,
    )
    click.echo(
        f"完成: 写入 {result['years_written']} 年, {result['total_rows']:,} 行"
    )
    if result["skipped_years"]:
        skip_str = ", ".join(str(y) for y in result["skipped_years"][:10])
        if len(result["skipped_years"]) > 10:
            skip_str += f" ... (共 {len(result['skipped_years'])} 年)"
        click.echo(f"跳过 (两个源均无数据): {skip_str}")


@cli.command()
def validate():
    """验证合并后缓存数据完整性。"""
    if not CACHE_ROOT.exists():
        click.echo(f"缓存目录不存在: {CACHE_ROOT}")
        return

    ok_count = 0
    err_count = 0
    required = {"board", "secu_code", "trading_day", "serial_num", "stat_type",
                "buy_sum", "sale_sum"}

    for f in sorted(CACHE_ROOT.glob("*.parquet")):
        try:
            df = pd.read_parquet(f)
            missing = required - set(df.columns)
            if missing:
                click.echo(f"WARN {f.name}: 缺少字段 {missing}")
                err_count += 1
                continue

            board_counts = df["board"].value_counts().to_dict()
            main_n = board_counts.get("main", 0)
            stib_n = board_counts.get("stib", 0)
            year = int(f.stem)

            # 2019+ 才应有 stib 数据
            stib_note = ""
            if year >= 2019 and stib_n == 0:
                stib_note = " [WARN: 科创板数据缺失]"
            elif year < 2019 and stib_n > 0:
                stib_note = " [WARN: 2019 前不应有科创板数据]"

            click.echo(
                f"OK   {f.name}: {len(df):,} 行 "
                f"(main={main_n:,} stib={stib_n:,}) "
                f"股票数={df['secu_code'].nunique()}{stib_note}"
            )
            ok_count += 1
        except Exception as e:
            click.echo(f"ERR  {f.name}: {e}")
            err_count += 1

    click.echo(f"\n验证完成: {ok_count} OK, {err_count} ERR")


if __name__ == "__main__":
    main()
