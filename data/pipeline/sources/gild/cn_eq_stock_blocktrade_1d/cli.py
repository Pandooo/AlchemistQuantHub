"""cn_eq_stock_blocktrade_1d CLI — 大宗交易成交明细管线。

此管线为 gild 半自动搬运模式。

用法:
    .venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_stock_blocktrade_1d.cli status
    .venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_stock_blocktrade_1d.cli sql --year 2024
    .venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_stock_blocktrade_1d.cli validate

数据搬运流程:
    1. python3 gild_export.py --only blocktrade_1d --year-start 2002
    2. 邮件搬运 gild_packages/
    3. .venv/bin/python3 skills/gild/scripts/gild_import.py /path/to/received/
"""
from __future__ import annotations

import logging

import click
import pandas as pd

from data.pipeline.sources.gild.cn_eq_stock_blocktrade_1d.recognizer import SQL_BLOCKTRADE_1D
from data.pipeline.sources.gild.cn_eq_stock_blocktrade_1d.structurer import (
    CACHE_ROOT, get_cache_status,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)


def main():
    cli()


@click.group()
def cli():
    """大宗交易成交明细管线 (gild 半自动搬运)"""


@cli.command()
def status():
    """查看缓存状态。"""
    rows = get_cache_status()
    if not rows:
        click.echo(f"缓存为空: {CACHE_ROOT}")
        return

    click.echo(f"缓存目录: {CACHE_ROOT}")
    click.echo(f"{'年份':<6} {'总行数':>9} {'大小':>8} {'最早日期':>12} {'最晚日期':>12} {'股票数':>7}")
    click.echo("-" * 66)
    total_rows = 0
    for r in rows:
        if "error" in r:
            click.echo(f"{r['year']:<6} ERROR: {r['error']}")
        else:
            click.echo(
                f"{r['year']:<6} {r['rows']:>9,} {r['size_mb']:>7}MB "
                f"{r['min_date']:>12} {r['max_date']:>12} {r['secu_count']:>7}"
            )
            total_rows += r["rows"]
    click.echo("-" * 66)
    click.echo(f"合计: {len(rows)} 年, {total_rows:,} 行")


@cli.command()
@click.option("--year", "-y", type=int, default=2024, show_default=True,
              help="示例年份")
def sql(year: int):
    """打印搬运 SQL。"""
    click.echo(f"\n-- 大宗交易成交明细 SQL (year={year})")
    click.echo("-- 数据源: LC_BlockTrading (tid=3655)")
    click.echo("-- 已内联解码: TradingType(LB=2258)")
    click.echo()
    demo_sql = SQL_BLOCKTRADE_1D.replace(":year", str(year))
    click.echo(demo_sql)
    click.echo()
    click.echo("-- 搬运指令:")
    click.echo("-- python3 gild_export.py --only blocktrade_1d --year-start 2002")


@cli.command()
def validate():
    """验证本地缓存数据完整性。"""
    if not CACHE_ROOT.exists():
        click.echo(f"缓存目录不存在: {CACHE_ROOT}")
        return

    ok_count = 0
    err_count = 0
    required = {"secu_code", "trading_day", "serial_number", "turnover_price", "turnover_value"}
    for f in sorted(CACHE_ROOT.glob("*.parquet")):
        try:
            df = pd.read_parquet(f)
            missing = required - set(df.columns)
            if missing:
                click.echo(f"WARN {f.name}: 缺少字段 {missing}")
                err_count += 1
            else:
                click.echo(
                    f"OK   {f.name}: {len(df):,} 行, 股票数={df['secu_code'].nunique()}"
                )
                ok_count += 1
        except Exception as e:
            click.echo(f"ERR  {f.name}: {e}")
            err_count += 1

    click.echo(f"\n验证完成: {ok_count} OK, {err_count} ERR")


if __name__ == "__main__":
    main()
