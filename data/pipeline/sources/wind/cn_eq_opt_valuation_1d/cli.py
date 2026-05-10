"""wind_cn_eq_opt_valuation_1d 管道 CLI.

数据来源: Wind WINDCHINAOPTIONVALUATION (中国期权衍生指标)
          JOIN CHINAOPTIONDESCRIPTION (合约静态信息)
分区策略: by_year (wind_export.py 已按年导出, structurer 直接写入分区)
用途: multidim_timing r7 dim4 — 一次性拿 IV + 5 希腊字母 + 理论价 + 合约静态,
     取代 BSM 反算路径 (dim4 F1-F24 期权因子的 IV 主源 / Greeks 精准源)

数据特点:
- 主键: (wind_code, trade_date)
- Wind code 形如 '510050C2508M02950.SH' (50ETF 2025 年 8 月 Call 行权价 2.95)
- IV 字段 W_ANAL_UNDERLYINGIMPLIEDVOL 单位待内网首次检查时确认 (小数 or 百分比)
- 覆盖: 2015-02-09+ (50ETF 期权上市首日)
"""

from __future__ import annotations

import logging
from pathlib import Path

import click

from common.cache_path import WIND_CACHE

SOURCE_NAME = "wind_cn_eq_opt_valuation_1d"
CACHE_DIR = WIND_CACHE / "cn_eq_opt_valuation_1d"

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
)
logger = logging.getLogger(SOURCE_NAME)


@click.group()
def cli():
    """Wind 中国期权每日估值数据管道 (WINDCHINAOPTIONVALUATION + CHINAOPTIONDESCRIPTION JOIN)"""
    pass


@cli.command("run", help="从已导入年度 parquet 执行 structurer 后处理 (校验 + 归档)")
@click.option("--src", required=True, type=click.Path(exists=True),
              help="wind_import.py 导入后的年度 parquet 路径")
@click.option("--year", required=True, type=int, help="数据年份 (用于输出文件名)")
@click.option("--force", is_flag=True, help="强制重写已有分区文件")
def run(src: str, year: int, force: bool) -> None:
    from data.pipeline.sources.wind.cn_eq_opt_valuation_1d.structurer import structure

    src_path = Path(src)
    result = structure(src_path, CACHE_DIR, year=year, force=force)
    if result.get("skipped"):
        click.echo(f"跳过: {CACHE_DIR}/{year}.parquet 已存在 (用 --force 覆写)")
        return
    click.echo(f"\n完成: 共写入 {result['total_rows']:,} 行, {result['size_mb']} MB")
    click.echo(f"年份分区: {year}")
    click.echo(f"主键重复行: {result['duplicate_pk_count']}")
    click.echo(f"iv 字段空值率: {result['iv_null_pct']:.1f}%")
    click.echo(f"callput 枚举: {result['callput_enum']}")
    click.echo(f"sccode 前 10 标的系列: {result['sccode_top10']}")
    click.echo(f"缓存路径: {CACHE_DIR}")


@cli.command("run-all", help="批量处理多年度导入 parquet (目录模式)")
@click.option("--src-dir", required=True, type=click.Path(exists=True),
              help="wind_import.py 导入后的目录, 包含 2015.parquet~2026.parquet")
@click.option("--force", is_flag=True, help="强制重写已有分区文件")
def run_all(src_dir: str, force: bool) -> None:
    from data.pipeline.sources.wind.cn_eq_opt_valuation_1d.structurer import structure

    src_path = Path(src_dir)
    files = sorted(src_path.glob("*.parquet"))
    if not files:
        click.echo(click.style(f"目录 {src_dir} 下无 parquet 文件", fg="red"))
        return

    total_rows = 0
    for f in files:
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
                       f"iv空值率: {result['iv_null_pct']:.1f}%")
            total_rows += result["total_rows"]

    click.echo(f"\n批量完成: 总写入 {total_rows:,} 行")
    click.echo(f"缓存路径: {CACHE_DIR}")


@cli.command("status", help="查看年度分区缓存状态")
def status() -> None:
    if not CACHE_DIR.exists():
        click.echo(click.style("未初始化 (缓存目录不存在)", fg="red"))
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
    from data.pipeline.sources.wind.cn_eq_opt_valuation_1d.recognizer import recognize as _recognize

    result = _recognize(Path(parquet_path))
    click.echo(f"\n行数    : {result['row_count']:,}")
    click.echo(f"列数    : {result['col_count']}")
    click.echo(f"合约数  : {result['contract_count']:,}")
    click.echo(f"\n日期范围 (trade_dt):")
    click.echo(f"  min: {result['trade_dt_min']}")
    click.echo(f"  max: {result['trade_dt_max']}")
    click.echo(f"\nSchema:")
    for col, dtype in result["schema"].items():
        click.echo(f"  {col}: {dtype}")
    if result["missing_core_cols"]:
        click.echo(click.style(
            f"\n缺少核心列: {result['missing_core_cols']}", fg="red"
        ))
    click.echo(f"\ncallput 枚举 (确认 1=Call 2=Put):")
    for v, cnt in result["callput_counts"].items():
        click.echo(f"  {v}: {cnt:,} 行")
    click.echo(f"\nsccode 前 20 标的系列:")
    for v, cnt in result["sccode_counts"].items():
        click.echo(f"  {v}: {cnt:,} 行")
    click.echo(f"\niv 统计: null={result['iv_stats']['null_pct']}%, "
               f"min={result['iv_stats']['min']}, "
               f"max={result['iv_stats']['max']}, "
               f"mean={result['iv_stats']['mean']}")
    click.echo(f"  (若 mean > 1.0 则为百分比, structurer 不自动 ÷100)")
    click.echo(f"\ndelta 统计: null={result['delta_stats']['null_pct']}%, "
               f"min={result['delta_stats']['min']}, "
               f"max={result['delta_stats']['max']}, "
               f"mean={result['delta_stats']['mean']}")
    click.echo(f"strike_price 统计: null={result['strike_stats']['null_pct']}%, "
               f"min={result['strike_stats']['min']}, "
               f"max={result['strike_stats']['max']}, "
               f"mean={result['strike_stats']['mean']}")


if __name__ == "__main__":
    cli()
