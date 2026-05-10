"""wind_cn_eq_stock_moneyflow_1d 管道 CLI.

数据来源: Wind AShareMoneyFlow (A股资金流向)
分区策略: by_year (wind_export.py 已按年导出, structurer 直接写入分区)
用途: multidim_timing dim2 inst_full_ratio 因子口径 C 对比实验
     (主动大单 + 主动超大单 = buy_value_large_order_act + buy_value_exlarge_order_act)

数据特点:
- 全字段约 92 列, 含基础 8 档买卖 + 量差 + 净流入 + 主动 8 档
- *_ACT 量字段 (buy/sell_volume_*_order_act) 单位为万股, 非手
- *_ACT 值字段 (buy/sell_value_*_order_act) 单位为万元
- 有值率约 95% (Wind 字典), 早期年份可能全空 — recognizer 会报告空值率
"""

from __future__ import annotations

import logging
from pathlib import Path

import click

from common.cache_path import WIND_CACHE

SOURCE_NAME = "wind_cn_eq_stock_moneyflow_1d"
CACHE_DIR = WIND_CACHE / "cn_eq_stock_moneyflow_1d"

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
)
logger = logging.getLogger(SOURCE_NAME)


@click.group()
def cli():
    """Wind A股资金流向数据管道 (AShareMoneyFlow)"""
    pass


@cli.command("run", help="从已导入年度 parquet 执行 structurer 后处理 (校验 + 归档)")
@click.option("--src", required=True, type=click.Path(exists=True),
              help="wind_import.py 导入后的年度 parquet 路径")
@click.option("--year", required=True, type=int,
              help="数据年份 (用于输出文件名)")
@click.option("--force", is_flag=True, help="强制重写已有分区文件")
@click.option("--task-id", default=None)
def run(src: str, year: int, force: bool, task_id: str | None) -> None:
    from data.pipeline.sources.wind.cn_eq_stock_moneyflow_1d.structurer import structure

    src_path = Path(src)
    result = structure(src_path, CACHE_DIR, year=year, force=force)
    if result.get("skipped"):
        click.echo(f"跳过: {CACHE_DIR}/{year}.parquet 已存在 (用 --force 覆写)")
        return
    click.echo(f"\n完成: 共写入 {result['total_rows']:,} 行, {result['size_mb']} MB")
    click.echo(f"年份分区: {year}")
    click.echo(f"主键重复行: {result['duplicate_pk_count']}")
    click.echo(f"*_ACT 字段平均空值率: {result['act_null_pct_avg']:.1f}%")
    click.echo(f"缓存路径: {CACHE_DIR}")


@cli.command("run-all", help="批量处理多年度导入 parquet (目录模式)")
@click.option("--src-dir", required=True, type=click.Path(exists=True),
              help="wind_import.py 导入后的目录, 包含 2005.parquet~2026.parquet")
@click.option("--force", is_flag=True, help="强制重写已有分区文件")
def run_all(src_dir: str, force: bool) -> None:
    from data.pipeline.sources.wind.cn_eq_stock_moneyflow_1d.structurer import structure

    src_path = Path(src_dir)
    files = sorted(src_path.glob("*.parquet"))
    if not files:
        click.echo(click.style(f"目录 {src_dir} 下无 parquet 文件", fg="red"))
        return

    total_rows = 0
    for f in files:
        # 从文件名提取年份 (如 2025.parquet → 2025)
        stem = f.stem
        if not stem.isdigit():
            click.echo(f"跳过非年份文件: {f.name}")
            continue
        year = int(stem)
        click.echo(f"\n处理: {f.name}")
        result = structure(f, CACHE_DIR, year=year, force=force)
        if result.get("skipped"):
            click.echo(f"  跳过 (已存在)")
        else:
            click.echo(f"  {result['total_rows']:,} 行, {result['size_mb']} MB, "
                       f"ACT空值率: {result['act_null_pct_avg']:.1f}%")
            total_rows += result["total_rows"]

    click.echo(f"\n批量完成: 总写入 {total_rows:,} 行")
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
    click.echo(f"\n{'=' * 60}")
    click.echo(f"Dataset : {SOURCE_NAME}")
    click.echo(f"Cache   : {CACHE_DIR}")
    click.echo(f"分区数  : {len(files)}")

    import pyarrow.parquet as pq
    for f in files:
        meta = pq.read_metadata(f)
        rows = meta.num_rows
        total_rows += rows
        size_mb = f.stat().st_size / 1024 / 1024
        click.echo(f"  {f.name}: {rows:,} 行, {size_mb:.1f} MB")

    click.echo(f"总行数  : {total_rows:,}")


@cli.command("recognize", help="打印导入 parquet 的 schema 和基本统计 (recognizer)")
@click.argument("parquet_path", type=click.Path(exists=True))
def recognize(parquet_path: str) -> None:
    from data.pipeline.sources.wind.cn_eq_stock_moneyflow_1d.recognizer import recognize as _recognize

    result = _recognize(Path(parquet_path))
    click.echo(f"\n行数    : {result['row_count']:,}")
    click.echo(f"列数    : {result['col_count']}")
    click.echo(f"股票数  : {result['wind_code_count']:,}")
    click.echo(f"\n日期范围 (trade_dt):")
    click.echo(f"  min: {result['trade_dt_min']}")
    click.echo(f"  max: {result['trade_dt_max']}")
    click.echo(f"\nSchema (前30列):")
    for i, (col, dtype) in enumerate(result["schema"].items()):
        if i >= 30:
            click.echo(f"  ... 共 {len(result['schema'])} 列")
            break
        click.echo(f"  {col}: {dtype}")
    if result["missing_core_cols"]:
        click.echo(click.style(
            f"\n缺少核心列: {result['missing_core_cols']}", fg="red"
        ))
    click.echo(f"\n*_ACT 字段空值率 (口径 C 关键检查):")
    for col, pct in result["act_null_pct"].items():
        flag = " !" if pct > 50 else ""
        click.echo(f"  {col}: {pct:.1f}%{flag}")


if __name__ == "__main__":
    cli()
