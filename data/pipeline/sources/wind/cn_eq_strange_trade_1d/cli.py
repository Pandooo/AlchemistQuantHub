"""wind_cn_eq_strange_trade_1d 管道 CLI。

数据来源: Wind ASHARESTRANGETRADE (A股异动股票上榜)
分区策略: 按 S_STRANGE_ENDDATE 年度分区 (YYYYMMDD → 取年份)
用途: 作为 gild LC_7PercentChange 的独立交叉校验源 (SPEC v2.0.3 §5.1 第5b行)

数据特点:
- BGDATE+ENDDATE 为区间型 (多日异动区间), 非单日记录
- S_VARIANT_TYPE 为异动类型码 (枚举待整理, 见 known_limits.md)
- S_STRANGE_VOLUME 单位: 万股 (非手)
"""

from __future__ import annotations

import logging
from pathlib import Path

import click

from common.cache_path import WIND_CACHE

SOURCE_NAME = "wind_cn_eq_strange_trade_1d"
CACHE_DIR = WIND_CACHE / "cn_eq_strange_trade_1d"

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
)
logger = logging.getLogger(SOURCE_NAME)


@click.group()
def cli():
    """Wind A股异动股票上榜数据管道 (ASHARESTRANGETRADE)"""
    pass


@cli.command("run", help="从已导入 parquet 执行 structurer 后处理 (日期转换、分区归档)")
@click.option("--src", required=True, type=click.Path(exists=True),
              help="wind_import.py 导入后的原始 parquet 路径")
@click.option("--force", is_flag=True, help="强制重写已有分区文件")
@click.option("--task-id", default=None)
def run(src: str, force: bool, task_id: str | None) -> None:
    from data.pipeline.sources.wind.cn_eq_strange_trade_1d.structurer import structure

    src_path = Path(src)
    records = structure(src_path, CACHE_DIR, force=force)
    click.echo(f"\n完成: 共写入 {records['total_rows']} 行, {records['partitions']} 个年度分区")
    click.echo(f"分区范围: {records['year_min']} ~ {records['year_max']}")
    click.echo(f"缓存路径: {CACHE_DIR}")


@cli.command("status", help="查看年度分区缓存状态")
def status() -> None:
    if not CACHE_DIR.exists():
        click.echo(click.style("未初始化（缓存目录不存在）", fg="red"))
        return

    files = sorted(CACHE_DIR.glob("*.parquet"))
    if not files:
        click.echo(click.style("缓存目录存在但无 parquet 文件", fg="yellow"))
        return

    total_rows = 0
    click.echo(f"\n{'=' * 55}")
    click.echo(f"Dataset : {SOURCE_NAME}")
    click.echo(f"Cache   : {CACHE_DIR}")
    click.echo(f"分区数  : {len(files)}")

    import pyarrow.parquet as pq
    for f in files:
        meta = pq.read_metadata(f)
        rows = meta.num_rows
        total_rows += rows
        click.echo(f"  {f.name}: {rows:,} 行")

    click.echo(f"总行数  : {total_rows:,}")


@cli.command("recognize", help="打印导入 parquet 的 schema 和基本统计 (recognizer)")
@click.argument("parquet_path", type=click.Path(exists=True))
def recognize(parquet_path: str) -> None:
    from data.pipeline.sources.wind.cn_eq_strange_trade_1d.recognizer import recognize as _recognize

    result = _recognize(Path(parquet_path))
    click.echo(f"\n行数    : {result['row_count']:,}")
    click.echo(f"列数    : {result['col_count']}")
    click.echo(f"Schema  :")
    for col, dtype in result["schema"].items():
        click.echo(f"  {col}: {dtype}")
    click.echo(f"\n日期范围 (ENDDATE):")
    click.echo(f"  min: {result['enddate_min']}")
    click.echo(f"  max: {result['enddate_max']}")
    click.echo(f"\nS_VARIANT_TYPE 枚举 ({result['variant_type_count']} 种):")
    for vt in result["variant_types"]:
        click.echo(f"  {vt}")


if __name__ == "__main__":
    cli()
