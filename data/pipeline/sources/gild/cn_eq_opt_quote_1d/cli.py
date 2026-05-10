"""cn_eq_opt_quote_1d CLI — ETF/股指期权日行情数据管线。

此管线为 gild 半自动搬运模式:
  Agent 提供 SQL + 存储路径 → 用户在授权环境执行 → 本地导入验证

用法 (本地验证/状态查看):
    .venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_opt_quote_1d.cli status
    .venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_opt_quote_1d.cli sql
    .venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_opt_quote_1d.cli validate

数据搬运流程:
    1. 将 scripts/gild_export.py 复制到聚源数据库可达的环境
    2. python3 gild_export.py --only eq_opt_quote_1d --year-start 2015
    3. 将 gild_packages/ 下文件邮件搬回
    4. .venv/bin/python3 skills/gild/scripts/gild_import.py /path/to/received/
"""
from __future__ import annotations

import logging
from pathlib import Path

import click

from common.cache_path import GILD_CACHE
from data.pipeline.sources.gild.cn_eq_opt_quote_1d.recognizer import SQL_OPT_QUOTE_1D
from data.pipeline.sources.gild.cn_eq_opt_quote_1d.structurer import (
    CACHE_ROOT, get_cache_status,
)

SOURCE_NAME = "cn_eq_opt_quote_1d"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)


def main():
    cli()


@click.group()
def cli():
    """ETF/股指期权日行情数据管线 (gild 半自动搬运)"""


@cli.command()
def status():
    """查看缓存状态。"""
    rows = get_cache_status()
    if not rows:
        click.echo(f"缓存为空: {CACHE_ROOT}")
        return
    click.echo(f"缓存目录: {CACHE_ROOT}")
    click.echo(f"{'年份':<6} {'行数':>10} {'大小':>8} {'最早日期':>12} {'最晚日期':>12}")
    click.echo("-" * 55)
    total_rows = 0
    for r in rows:
        if "error" in r:
            click.echo(f"{r['year']:<6} ERROR: {r['error']}")
        else:
            click.echo(
                f"{r['year']:<6} {r['rows']:>10,} {r['size_mb']:>7}MB "
                f"{r['min_date']:>12} {r['max_date']:>12}"
            )
            total_rows += r["rows"]
    click.echo("-" * 55)
    click.echo(f"合计: {len(rows)} 年, {total_rows:,} 行")


@cli.command()
@click.option("--year", "-y", type=int, default=2024, show_default=True,
              help="示例年份")
def sql(year: int):
    """打印搬运 SQL (供用户在聚源环境执行)。"""
    click.echo(f"\n-- ETF/股指期权日行情 SQL (year={year})")
    click.echo("-- 数据源: Opt_DailyQuote (891) JOIN Opt_OptionContract (887)")
    click.echo("-- 过滤: ULAType IN (2=ETF期权, 4=股指期权), IfReal=1")
    click.echo()
    # 替换 :year 参数为实际年份 (演示用)
    demo_sql = SQL_OPT_QUOTE_1D.replace(":year", str(year))
    click.echo(demo_sql)
    click.echo()
    click.echo("-- 搬运指令:")
    click.echo("-- python3 gild_export.py --only eq_opt_quote_1d --year-start 2015")


@cli.command()
def validate():
    """验证本地缓存数据完整性。"""
    import pandas as pd

    if not CACHE_ROOT.exists():
        click.echo(f"缓存目录不存在: {CACHE_ROOT}")
        return

    ok_count = 0
    err_count = 0
    for f in sorted(CACHE_ROOT.glob("*.parquet")):
        try:
            df = pd.read_parquet(f)
            required = {"trading_code", "trade_date", "close", "implied_volatility"}
            missing = required - set(df.columns)
            if missing:
                click.echo(f"WARN {f.name}: 缺少字段 {missing}")
                err_count += 1
            else:
                click.echo(f"OK   {f.name}: {len(df):,} 行, 字段 {len(df.columns)} 个")
                ok_count += 1
        except Exception as e:
            click.echo(f"ERR  {f.name}: {e}")
            err_count += 1

    click.echo(f"\n验证完成: {ok_count} OK, {err_count} ERR")


if __name__ == "__main__":
    main()
