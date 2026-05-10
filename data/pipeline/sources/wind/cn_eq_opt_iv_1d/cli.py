"""wind_cn_eq_opt_iv_1d 管道 CLI.

数据来源: Wind COPTIONIMPLIEDVOLATILITY (中国期权隐含波动率)
分区策略: by_year (wind_export.py 已按年导出, structurer 直接写入分区)
用途: multidim_timing r7 dim4 期权 IV 曲面因子
     (VIX_diff_abs, xzz 行权价偏斜, skew_surface 等 22 个期权因子)

数据特点:
- 主键: (trade_date, contract_id, vol_type, term)
- 同合约同日可能有多 VOLATILITY_TYPE × TERM 组合
- TERM 为字符串 (如 '30D' / '60D'), 下游自行解析
- W_ANAL_UNDERLYINGIMPLIEDVOL 单位待内网确认 (小数 or 百分比)
- 覆盖: 2015-02-09+ (50ETF 期权上市首日)
"""

from __future__ import annotations

import logging
from pathlib import Path

import click

from common.cache_path import WIND_CACHE

SOURCE_NAME = "wind_cn_eq_opt_iv_1d"
CACHE_DIR = WIND_CACHE / "cn_eq_opt_iv_1d"

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
)
logger = logging.getLogger(SOURCE_NAME)


@click.group()
def cli():
    """Wind 中国期权隐含波动率数据管道 (COPTIONIMPLIEDVOLATILITY)"""
    pass


@cli.command("run", help="从已导入年度 parquet 执行 structurer 后处理 (校验 + 归档)")
@click.option("--src", required=True, type=click.Path(exists=True),
              help="wind_import.py 导入后的年度 parquet 路径")
@click.option("--year", required=True, type=int,
              help="数据年份 (用于输出文件名)")
@click.option("--force", is_flag=True, help="强制重写已有分区文件")
@click.option("--task-id", default=None)
def run(src: str, year: int, force: bool, task_id: str | None) -> None:
    from data.pipeline.sources.wind.cn_eq_opt_iv_1d.structurer import structure

    src_path = Path(src)
    result = structure(src_path, CACHE_DIR, year=year, force=force)
    if result.get("skipped"):
        click.echo(f"跳过: {CACHE_DIR}/{year}.parquet 已存在 (用 --force 覆写)")
        return
    click.echo(f"\n完成: 共写入 {result['total_rows']:,} 行, {result['size_mb']} MB")
    click.echo(f"年份分区: {year}")
    click.echo(f"主键重复行: {result['duplicate_pk_count']}")
    click.echo(f"iv 字段空值率: {result['iv_null_pct']:.1f}%")
    click.echo(f"vol_type 枚举: {result['vol_type_values']}")
    click.echo(f"term 枚举: {result['term_values']}")
    click.echo(f"缓存路径: {CACHE_DIR}")


@cli.command("run-all", help="批量处理多年度导入 parquet (目录模式)")
@click.option("--src-dir", required=True, type=click.Path(exists=True),
              help="wind_import.py 导入后的目录, 包含 2015.parquet~2026.parquet")
@click.option("--force", is_flag=True, help="强制重写已有分区文件")
def run_all(src_dir: str, force: bool) -> None:
    from data.pipeline.sources.wind.cn_eq_opt_iv_1d.structurer import structure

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
    from data.pipeline.sources.wind.cn_eq_opt_iv_1d.recognizer import recognize as _recognize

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
    click.echo(f"\nVOLATILITY_TYPE 枚举 (待补 tables_option.md):")
    for v, cnt in result["vol_type_counts"].items():
        click.echo(f"  {v}: {cnt:,} 行")
    click.echo(f"\nTERM 枚举 (待补 tables_option.md):")
    for t, cnt in result["term_counts"].items():
        click.echo(f"  {t}: {cnt:,} 行")
    click.echo(f"\nAPPLY_MODEL 枚举 (待补 tables_option.md):")
    for m, cnt in result["apply_model_counts"].items():
        click.echo(f"  {m}: {cnt:,} 行")
    click.echo(f"\nSOURCE1 枚举 (待补 tables_option.md):")
    for s, cnt in result["source1_counts"].items():
        click.echo(f"  {s}: {cnt:,} 行")
    click.echo(f"\niv 字段空值率: {result['iv_null_pct']:.1f}%")
    click.echo(f"iv 值域: min={result['iv_min']}, max={result['iv_max']}, "
               f"mean={result['iv_mean']}")
    click.echo("  (若 mean > 1.0 则单位为百分比, 需在 structurer 中 ÷100)")


if __name__ == "__main__":
    cli()
