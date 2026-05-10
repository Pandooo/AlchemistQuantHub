"""cn_eq_stock_capflow_1d CLI — 个股资金流向日频管线。

此管线为 gild 半自动搬运模式（Oracle 在授权环境，本地不直连）。

用法:
    .venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_stock_capflow_1d.cli status
    .venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_stock_capflow_1d.cli sql --year 2015
    .venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_stock_capflow_1d.cli validate

数据搬运流程:
    1. 在聚源授权环境: python3 gild_export.py --only stock_capflow_1d --year-start 2009
    2. 邮件搬运 gild_packages/
    3. 本地: .venv/bin/python3 skills/gild/scripts/gild_import.py /path/to/received/
    4. 验证: .venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_stock_capflow_1d.cli validate
"""
from __future__ import annotations

import logging

import click
import pandas as pd

from data.pipeline.sources.gild.cn_eq_stock_capflow_1d.recognizer import (
    SQL_STOCK_CAPFLOW,
    DATASET_CONFIG,
)
from data.pipeline.sources.gild.cn_eq_stock_capflow_1d.structurer import (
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
    """个股资金流向日频管线 (gild 半自动搬运)"""


@cli.command()
def status():
    """查看本地缓存状态。"""
    rows = get_cache_status()
    if not rows:
        click.echo(f"缓存为空: {CACHE_ROOT}")
        return

    click.echo(f"缓存目录: {CACHE_ROOT}")
    click.echo(
        f"{'年份':<6} {'总行数':>10} {'大小':>7} {'最早日期':>12} "
        f"{'最晚日期':>12} {'股票数':>7}"
    )
    click.echo("-" * 68)
    total_rows = 0
    for r in rows:
        if "error" in r:
            click.echo(f"{r['year']:<6} ERROR: {r['error']}")
        else:
            click.echo(
                f"{r['year']:<6} {r['rows']:>10,} {r['size_mb']:>6}MB "
                f"{r['min_date']:>12} {r['max_date']:>12} {r['stock_count']:>7}"
            )
            total_rows += r["rows"]
    click.echo("-" * 68)
    click.echo(f"合计: {len(rows)} 年, {total_rows:,} 行")


@cli.command()
@click.option("--year", "-y", type=int, default=2015, show_default=True,
              help="示例年份 (替换 SQL 中的 :year)")
def sql(year: int):
    """打印指定年份的搬运 SQL (可直接在聚源 Oracle 执行)。"""
    click.echo(f"\n-- 个股资金流向 SQL (year={year})")
    click.echo("-- 数据源: QT_TradingCapitalFlow (tid=21)")
    click.echo("-- 覆盖: A 股全市场 (沪深京)")
    click.echo("-- 注意: PIVOT 展宽 ValueRange 1/2/3/4 → S/M/L/XL 四档")
    click.echo()
    demo_sql = SQL_STOCK_CAPFLOW.replace(":year", str(year))
    click.echo(demo_sql)
    click.echo()
    click.echo("-- 搬运指令 (聚源授权环境):")
    click.echo(f"-- python3 gild_export.py --only stock_capflow_1d --year-start 2009")


@cli.command()
def validate():
    """验证本地缓存数据完整性。"""
    if not CACHE_ROOT.exists():
        click.echo(f"缓存目录不存在: {CACHE_ROOT}")
        return

    required = {
        "secu_code", "trading_day",
        "buy_value_xl", "sell_value_xl",
        "buy_value_l", "sell_value_l",
        "buy_value_m", "sell_value_m",
        "buy_value_s", "sell_value_s",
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
                # 基本统计
                null_xl = df["buy_value_xl"].isna().sum()
                null_pct = null_xl / len(df) * 100 if len(df) > 0 else 0
                click.echo(
                    f"OK   {f.name}: {len(df):,} 行, "
                    f"股票数={df['secu_code'].nunique()}, "
                    f"超大单空值率={null_pct:.1f}%"
                )
                ok_count += 1
        except Exception as e:
            click.echo(f"ERR  {f.name}: {e}")
            err_count += 1

    click.echo(f"\n验证完成: {ok_count} OK, {err_count} ERR")


if __name__ == "__main__":
    main()
