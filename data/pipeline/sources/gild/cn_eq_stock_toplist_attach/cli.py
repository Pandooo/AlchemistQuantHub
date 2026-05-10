"""cn_eq_stock_toplist_attach CLI — 境内股票交易公开营业部信息 (从表) 管线.

状态: PENDING — 需在聚源授权环境执行 ALL_TAB_COMMENTS 查询定位实际表名和字段。

定位步骤 (在聚源 Oracle 环境执行):
  SELECT table_name, comments
  FROM all_tab_comments
  WHERE table_name LIKE 'CS_STOCK%FLUCT%'
     OR table_name LIKE 'CS_%FLUCTU%ATTACH%'
     OR comments LIKE '%%境内股票交易公开营业部%%'
  ORDER BY table_name;
"""
from __future__ import annotations

import logging

import click

from data.pipeline.sources.gild.cn_eq_stock_toplist_attach.structurer import (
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
    """境内股票交易公开营业部信息 (从表) 管线 [PENDING]"""


@cli.command()
def status():
    """查看缓存状态。"""
    rows = get_cache_status()
    if not rows:
        click.echo(f"缓存为空 (或管线尚未就绪): {CACHE_ROOT}")
        click.echo("\n当前状态: PENDING")
        click.echo("需要: 在聚源环境执行 ALL_TAB_COMMENTS 查询定位 CS_StockFluctuAttach 表")
        return

    for r in rows:
        if "error" in r:
            click.echo(f"{r['year']}: ERROR {r['error']}")
        else:
            click.echo(f"{r['year']}: {r['rows']:,} 行, {r['size_mb']}MB, 字段={r['cols']}")


@cli.command()
def info():
    """显示管线状态和定位步骤。"""
    click.echo("=== cn_eq_stock_toplist_attach — 管线状态: PENDING ===")
    click.echo()
    click.echo("背景:")
    click.echo("  LC_7PercentChange (tid=337) 备注: '获取完整异动类型需关联从表使用'")
    click.echo("  该从表在 gild 字典 API 中未找到 (表名 CS_StockFluctuAttach 字典搜索无结果)")
    click.echo("  科创板对应表: LC_STIBOpTradInfoAtta (tid=2469)")
    click.echo()
    click.echo("定位步骤 (在聚源 Oracle 授权环境执行):")
    click.echo("""
  SELECT table_name, comments
  FROM all_tab_comments
  WHERE table_name LIKE 'CS_STOCK%FLUCT%'
     OR table_name LIKE 'CS_%FLUCTU%ATTACH%'
     OR comments LIKE '%境内股票交易公开营业部%'
  ORDER BY table_name;

  -- 若无结果，扩展搜索:
  SELECT table_name, comments
  FROM all_tab_comments
  WHERE table_name LIKE 'LC_7PERCENT%'
    AND table_name != 'LC_7PercentChange'
  ORDER BY table_name;
""")
    click.echo("找到后: 更新 recognizer.py 中的 ACTUAL_TABLE_NAME 和 SQL_TOPLIST_ATTACH")
    click.echo("         更新 structurer.py 中的 PRIMARY_KEYS 和 clean_df")
    click.echo("         在 gild_export.py DATASETS 中注册 toplist_attach")


if __name__ == "__main__":
    main()
