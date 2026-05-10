"""cn_eq_fut_quote_1d CLI — 股指期货日行情数据管线。

此管线为 gild 半自动搬运模式。

用法:
    .venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_fut_quote_1d.cli status
    .venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_fut_quote_1d.cli sql --year 2024
    .venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_fut_quote_1d.cli validate

数据搬运流程:
    1. python3 gild_export.py --only eq_fut_quote_1d --year-start 2010
    2. 邮件搬运 gild_packages/
    3. .venv/bin/python3 skills/gild/scripts/gild_import.py /path/to/received/
"""
from __future__ import annotations

import logging

import click
import pandas as pd

from data.pipeline.sources.gild.cn_eq_fut_quote_1d.recognizer import (
    SQL_FUT_QUOTE_1D, UNDERLYING_MAP,
)
from data.pipeline.sources.gild.cn_eq_fut_quote_1d.structurer import (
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
    """股指期货日行情管线 (gild 半自动搬运)"""


@cli.command()
def status():
    """查看缓存状态。"""
    rows = get_cache_status()
    if not rows:
        click.echo(f"缓存为空: {CACHE_ROOT}")
        click.echo("\n预期覆盖品种:")
        for root, info in UNDERLYING_MAP.items():
            click.echo(f"  {root}: {info['name']} ({info['index']})")
        return

    click.echo(f"缓存目录: {CACHE_ROOT}")
    click.echo(f"{'年份':<6} {'行数':>8} {'大小':>7} {'最早日期':>12} {'最晚日期':>12} {'品种'}")
    click.echo("-" * 65)
    total_rows = 0
    for r in rows:
        if "error" in r:
            click.echo(f"{r['year']:<6} ERROR: {r['error']}")
        else:
            roots_str = "/".join(r.get("roots", []))
            click.echo(
                f"{r['year']:<6} {r['rows']:>8,} {r['size_mb']:>6}MB "
                f"{r['min_date']:>12} {r['max_date']:>12} {roots_str}"
            )
            total_rows += r["rows"]
    click.echo("-" * 65)
    click.echo(f"合计: {len(rows)} 年, {total_rows:,} 行")


@cli.command()
@click.option("--year", "-y", type=int, default=2024, show_default=True,
              help="示例年份")
def sql(year: int):
    """打印搬运 SQL。"""
    click.echo(f"\n-- 股指期货日行情 SQL (year={year})")
    click.echo("-- 数据源: Fut_TradingQuote (957) + Fut_ContractMain")
    click.echo("-- 过滤: ExchangeCode=20 (CFFEX), OptionCode IN (46,3145,4978,39144)")
    click.echo("-- 品种: IF(沪深300)/IH(上证50)/IC(中证500)/IM(中证1000)")
    click.echo()
    demo_sql = SQL_FUT_QUOTE_1D.replace(":year", str(year))
    click.echo(demo_sql)
    click.echo()
    click.echo("-- 搬运指令:")
    click.echo("-- python3 gild_export.py --only eq_fut_quote_1d --year-start 2010")


@cli.command()
def validate():
    """验证本地缓存数据完整性。"""
    if not CACHE_ROOT.exists():
        click.echo(f"缓存目录不存在: {CACHE_ROOT}")
        return

    ok_count = 0
    err_count = 0
    for f in sorted(CACHE_ROOT.glob("*.parquet")):
        try:
            df = pd.read_parquet(f)
            required = {"contract_code", "trade_date", "close", "settle",
                        "volume", "open_interest", "contract_root"}
            missing = required - set(df.columns)
            roots = sorted(df["contract_root"].dropna().unique().tolist()) if "contract_root" in df.columns else []
            if missing:
                click.echo(f"WARN {f.name}: 缺少字段 {missing}")
                err_count += 1
            else:
                click.echo(f"OK   {f.name}: {len(df):,} 行, 品种 {roots}")
                ok_count += 1
        except Exception as e:
            click.echo(f"ERR  {f.name}: {e}")
            err_count += 1

    click.echo(f"\n验证完成: {ok_count} OK, {err_count} ERR")


if __name__ == "__main__":
    main()
