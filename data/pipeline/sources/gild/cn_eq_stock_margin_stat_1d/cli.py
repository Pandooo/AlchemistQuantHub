"""cn_eq_stock_margin_stat_1d CLI — 融资融券全市场日度汇总管线。

此管线为 gild 半自动搬运模式（Oracle 在授权环境，本地不直连）。

用法:
    .venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_stock_margin_stat_1d.cli status
    .venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_stock_margin_stat_1d.cli sql --year 2024
    .venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_stock_margin_stat_1d.cli validate

数据搬运流程:
    1. 在聚源授权环境: python3 gild_export.py --only margin_stat_1d --year-start 2010
    2. 邮件搬运 gild_packages/
    3. 本地: .venv/bin/python3 skills/gild/scripts/gild_import.py /path/to/received/
    4. 验证: .venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_stock_margin_stat_1d.cli validate

SPEC 用途:
    multidim_timing §2.3.2.2 dim2 融资买入额信号
    字段: finance_buy_value (元/日) — 等价 Wind S_MARGIN_PURCHWITHBORROWMONEY
"""
from __future__ import annotations

import logging

import click
import pandas as pd

from data.pipeline.sources.gild.cn_eq_stock_margin_stat_1d.recognizer import (
    SQL_MARGIN_STAT,
    DATASET_CONFIG,
)
from data.pipeline.sources.gild.cn_eq_stock_margin_stat_1d.structurer import (
    CACHE_ROOT,
    get_cache_status,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)


def main():
    cli()


@click.group()
def cli():
    """融资融券全市场日度汇总管线 (gild 半自动搬运)"""


@cli.command()
def status():
    """查看本地缓存状态。"""
    rows = get_cache_status()
    if not rows:
        click.echo(f"缓存为空: {CACHE_ROOT}")
        return

    click.echo(f"缓存目录: {CACHE_ROOT}")
    click.echo(
        f"{'年份':<6} {'总行数':>9} {'大小':>7} {'最早日期':>12} "
        f"{'最晚日期':>12} {'融资买入空值率':>14}"
    )
    click.echo("-" * 72)
    total_rows = 0
    for r in rows:
        if "error" in r:
            click.echo(f"{r['year']:<6} ERROR: {r['error']}")
        else:
            click.echo(
                f"{r['year']:<6} {r['rows']:>9,} {r['size_mb']:>6}MB "
                f"{r['min_date']:>12} {r['max_date']:>12} {r['null_pct']:>14}"
            )
            total_rows += r["rows"]
    click.echo("-" * 72)
    click.echo(f"合计: {len(rows)} 年, {total_rows:,} 行")


@cli.command()
@click.option("--year", "-y", type=int, default=2024, show_default=True,
              help="示例年份 (替换 SQL 中的 :year)")
def sql(year: int):
    """打印指定年份的搬运 SQL (可直接在聚源 Oracle 执行)。"""
    click.echo(f"\n-- 融资融券全市场汇总 SQL (year={year})")
    click.echo("-- 数据源: MT_TradingStat (tid=946, 分类217 融资融券数据库)")
    click.echo("-- 覆盖: 沪 (SecuMarket=83) + 深 (SecuMarket=90) + 北 (SecuMarket=18)")
    click.echo("-- 聚合: 按 TradingDay SUM 各金额字段, 取 2010-03-31 起")
    click.echo()
    demo_sql = SQL_MARGIN_STAT.replace(":year", str(year))
    click.echo(demo_sql)
    click.echo()
    click.echo("-- 搬运指令 (聚源授权环境):")
    click.echo("-- python3 gild_export.py --only margin_stat_1d --year-start 2010")


@cli.command()
def validate():
    """验证本地缓存数据完整性。"""
    if not CACHE_ROOT.exists():
        click.echo(f"缓存目录不存在: {CACHE_ROOT}")
        return

    required = {
        "trading_day",
        "finance_buy_value",
        "finance_value",
        "security_sell_volume",
        "trading_value",
    }

    ok_count = 0
    err_count = 0
    for f in sorted(CACHE_ROOT.glob("*.parquet")):
        try:
            df = pd.read_parquet(f)
            missing = required - set(df.columns)
            if missing:
                click.echo(f"WARN {f.name}: 缺少字段 {missing}")
                err_count += 1
            else:
                null_pct = df["finance_buy_value"].isna().sum() / len(df) * 100 if len(df) > 0 else 0
                max_val = df["finance_buy_value"].max()
                click.echo(
                    f"OK   {f.name}: {len(df):,} 行, "
                    f"融资买入额空值率={null_pct:.1f}%, "
                    f"max={max_val:.2e}"
                )
                ok_count += 1
        except Exception as e:
            click.echo(f"ERR  {f.name}: {e}")
            err_count += 1

    click.echo(f"\n验证完成: {ok_count} OK, {err_count} ERR")


if __name__ == "__main__":
    main()
