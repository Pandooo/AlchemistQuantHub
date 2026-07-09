"""gild_cn_eq_stock_fininfo_x 管道 CLI。"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

import click

from data.pipeline.base.cache_path import GILD_CACHE

SOURCE_NAME = "gild_cn_eq_stock_fininfo_x"
ROOT = Path(__file__).resolve().parents[4]
CACHE_ROOT = GILD_CACHE / "cn_eq_stock_fininfo"

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
)

_ALL_DATASETS = [
    # IS
    "fininfo_is_q", "fininfo_is_ttm", "fininfo_is_h",
    "fininfo_is_q_yoy", "fininfo_is_mrq_yoy", "fininfo_is_ttm_yoy", "fininfo_is_h_yoy",
    # CF
    "fininfo_cf_q", "fininfo_cf_ttm", "fininfo_cf_h",
    "fininfo_cf_q_yoy", "fininfo_cf_mrq_yoy", "fininfo_cf_ttm_yoy", "fininfo_cf_h_yoy",
    # BS
    "fininfo_bs_mrq_yoy",
]

_STMT_DATASETS = {
    "is": [d for d in _ALL_DATASETS if d.startswith("fininfo_is_")],
    "cf": [d for d in _ALL_DATASETS if d.startswith("fininfo_cf_")],
    "bs": [d for d in _ALL_DATASETS if d.startswith("fininfo_bs_")],
}


@click.group()
def cli():
    """聚源 A股财务衍生数据管道 (Q/TTM/H/YOY)"""
    pass


@cli.command("run", help="执行衍生计算 (IS/CF/BS: MRQ → Q/TTM/H → YOY)")
@click.option(
    "--dataset", "-d",
    multiple=True,
    type=click.Choice(_ALL_DATASETS),
    help="指定 dataset（可多次），省略则全部",
)
@click.option(
    "--statement", "-s",
    type=click.Choice(["is", "cf", "bs"]),
    help="按报表类型过滤（is/cf/bs）",
)
@click.option("--year", "-y", multiple=True, type=int, help="指定年份（可多次），省略则增量")
@click.option("--force", is_flag=True, help="强制重算，忽略已有缓存")
@click.option(
    "--workers", "-j", type=int, default=6, show_default=True,
    help="并行 worker 数 (ProcessPoolExecutor). 最多 9 并行 (3 statements × 3 transforms). 设 1 退化为串行便于调试.",
)
@click.option("--task-id", default=None)
def run(
    dataset: tuple[str, ...],
    statement: str | None,
    year: tuple[int, ...],
    force: bool,
    workers: int,
    task_id: str | None,
) -> None:
    from data.pipeline.sources.gild.cn_eq_stock_fininfo_x.pipeline import GildFininfoXPipeline

    # 合并 --dataset 和 --statement 过滤
    ds_filter = list(dataset) if dataset else None
    if statement and not ds_filter:
        ds_filter = _STMT_DATASETS.get(statement)

    pipeline = GildFininfoXPipeline()
    result = pipeline.run(
        task_id=task_id,
        datasets=ds_filter,
        years=list(year) if year else None,
        force=force,
        max_workers=workers,
    )
    click.echo(f"\n完成: 已保存 {result['records_saved']} 个文件")


@cli.command("status", help="查看 Q/TTM/H/YOY 缓存状态")
@click.option(
    "--dataset", "-d",
    default=None,
    type=click.Choice(_ALL_DATASETS),
    help="指定 dataset，省略则全部",
)
@click.option(
    "--statement", "-s",
    type=click.Choice(["is", "cf", "bs"]),
    help="按报表类型过滤",
)
def status(dataset: str | None, statement: str | None) -> None:
    import yaml

    cfg_path = Path(__file__).parent / "config.yaml"
    cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    global_start = cfg.get("data_range", {}).get("start_year", 1991)
    end_year = cfg.get("data_range", {}).get("end_year", 2026)
    datasets_cfg = cfg.get("datasets", {})

    if dataset:
        datasets_to_check = [dataset]
    elif statement:
        datasets_to_check = _STMT_DATASETS.get(statement, [])
    else:
        datasets_to_check = _ALL_DATASETS

    for ds in datasets_to_check:
        ds_cfg = datasets_cfg.get(ds, {})
        stmt = ds_cfg.get("statement", "is")
        out_freq = ds_cfg.get("output_frequency", "")
        transform = ds_cfg.get("transform", "")
        start = global_start + (1 if transform in ("TTM_from_MRQ", "YOY") else 0)

        expected = set(range(start, end_year + 1))
        cache_dir = CACHE_ROOT / stmt / out_freq

        click.echo(f"\n{'=' * 55}")
        click.echo(f"Dataset : {ds}")
        click.echo(f"Cache   : {cache_dir}")

        if not cache_dir.exists():
            click.echo(click.style("  未初始化（缓存目录不存在）", fg="red"))
            continue

        existing: set[int] = set()
        latest_mtime: float = 0.0
        for fp in cache_dir.glob("*.parquet"):
            try:
                existing.add(int(fp.stem))
                latest_mtime = max(latest_mtime, fp.stat().st_mtime)
            except ValueError:
                pass

        missing = expected - existing
        coverage = len(existing)
        total = len(expected)

        click.echo(
            f"  年份覆盖: {coverage}/{total} "
            f"({min(existing) if existing else '?'}-{max(existing) if existing else '?'})"
        )
        if missing:
            shown = sorted(missing)[:10]
            click.echo(f"  缺失年份: {shown}" + ("..." if len(missing) > 10 else ""))
        if latest_mtime:
            mtime_str = datetime.fromtimestamp(latest_mtime).strftime("%Y-%m-%d %H:%M")
            click.echo(f"  最近更新: {mtime_str}")


if __name__ == "__main__":
    cli()
