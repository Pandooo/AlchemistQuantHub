"""cn_eq_fut_member_rank CLI — 股指期货席位持仓排名管线。

此管线为 gild 半自动搬运模式。

用法:
    .venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_fut_member_rank.cli status
    .venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_fut_member_rank.cli sql --year 2024
    .venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_fut_member_rank.cli validate
    .venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_fut_member_rank.cli agg --year 2024

数据搬运流程:
    1. python3 gild_export.py --only eq_fut_member_rank --year-start 2010
    2. 邮件搬运 gild_packages/
    3. .venv/bin/python3 skills/gild/scripts/gild_import.py /path/to/received/
"""
from __future__ import annotations

import logging

import click
import pandas as pd

from data.pipeline.sources.gild.cn_eq_fut_member_rank.recognizer import SQL_FUT_MEMBER_RANK
from data.pipeline.sources.gild.cn_eq_fut_member_rank.structurer import (
    CACHE_ROOT, get_cache_status, compute_long_short_agg,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)


def main():
    cli()


@click.group()
def cli():
    """股指期货席位持仓排名管线 (gild 半自动搬运)"""


@cli.command()
def status():
    """查看缓存状态。"""
    rows = get_cache_status()
    if not rows:
        click.echo(f"缓存为空: {CACHE_ROOT}")
        return

    click.echo(f"缓存目录: {CACHE_ROOT}")
    click.echo(f"{'年份':<6} {'总行数':>9} {'大小':>7} {'最早日期':>12} {'最晚日期':>12} {'多头行':>8} {'空头行':>8}")
    click.echo("-" * 72)
    total_rows = 0
    for r in rows:
        if "error" in r:
            click.echo(f"{r['year']:<6} ERROR: {r['error']}")
        else:
            click.echo(
                f"{r['year']:<6} {r['rows']:>9,} {r['size_mb']:>6}MB "
                f"{r['min_date']:>12} {r['max_date']:>12} "
                f"{r['long_rows']:>8,} {r['short_rows']:>8,}"
            )
            total_rows += r["rows"]
    click.echo("-" * 72)
    click.echo(f"合计: {len(rows)} 年, {total_rows:,} 行 (含多头/空头各席次明细)")


@cli.command()
@click.option("--year", "-y", type=int, default=2024, show_default=True,
              help="示例年份")
def sql(year: int):
    """打印搬运 SQL。"""
    click.echo(f"\n-- 股指期货席位持仓排名 SQL (year={year})")
    click.echo("-- 数据源: Fut_MemberRankByContract (959)")
    click.echo("-- 过滤: ExchangeCode=20 (CFFEX), IndicatorCode IN (3=多, 4=空), 前20席")
    click.echo()
    demo_sql = SQL_FUT_MEMBER_RANK.replace(":year", str(year))
    click.echo(demo_sql)
    click.echo()
    click.echo("-- 搬运指令:")
    click.echo("-- python3 gild_export.py --only eq_fut_member_rank --year-start 2010")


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
            required = {"contract_code", "trade_date", "indicator_code",
                        "member_name", "rank", "volume"}
            missing = required - set(df.columns)
            has_long = 3 in df["indicator_code"].unique() if "indicator_code" in df.columns else False
            has_short = 4 in df["indicator_code"].unique() if "indicator_code" in df.columns else False
            if missing:
                click.echo(f"WARN {f.name}: 缺少字段 {missing}")
                err_count += 1
            else:
                click.echo(
                    f"OK   {f.name}: {len(df):,} 行, 多头={'Y' if has_long else 'N'}, 空头={'Y' if has_short else 'N'}"
                )
                ok_count += 1
        except Exception as e:
            click.echo(f"ERR  {f.name}: {e}")
            err_count += 1

    click.echo(f"\n验证完成: {ok_count} OK, {err_count} ERR")


@cli.command()
@click.option("--year", "-y", type=int, required=True, help="年份")
@click.option("--contract", "-c", default=None, help="合约代码过滤 (如 IF2410)")
def agg(year: int, contract: str | None):
    """计算并展示多空聚合结果 (long_short_ratio 等)。"""
    path = CACHE_ROOT / f"{year}.parquet"
    if not path.exists():
        click.echo(f"缓存文件不存在: {path}")
        return

    df = pd.read_parquet(path)
    if contract:
        df = df[df["contract_code"] == contract]

    agg_df = compute_long_short_agg(df)
    if agg_df.empty:
        click.echo("聚合结果为空")
        return

    click.echo(f"多空聚合结果 (year={year}, contract={contract or 'ALL'}):")
    click.echo(agg_df.head(20).to_string(index=False))
    click.echo(f"\n总计 {len(agg_df):,} 条 (合约×日期)")


if __name__ == "__main__":
    main()
