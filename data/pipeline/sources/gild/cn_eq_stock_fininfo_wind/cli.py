"""gild_cn_eq_stock_fininfo_wind 管道 CLI."""
from __future__ import annotations

import logging
from pathlib import Path

import click

from data.pipeline.base.cache_path import GILD_CACHE

SOURCE_NAME = "gild_cn_eq_stock_fininfo_wind"
CACHE_ROOT = GILD_CACHE / "cn_eq_stock_fininfo_wind"

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s")

_ALL_DATASETS = [
    "fininfo_wind_bs_mrq", "fininfo_wind_bs_mrq_yoy",
    "fininfo_wind_is_mrq", "fininfo_wind_is_q", "fininfo_wind_is_ttm",
    "fininfo_wind_is_q_yoy", "fininfo_wind_is_mrq_yoy", "fininfo_wind_is_ttm_yoy",
    "fininfo_wind_cf_mrq", "fininfo_wind_cf_q", "fininfo_wind_cf_ttm",
    "fininfo_wind_cf_q_yoy", "fininfo_wind_cf_mrq_yoy", "fininfo_wind_cf_ttm_yoy",
]

_STMT_DATASETS = {
    "bs": [d for d in _ALL_DATASETS if "_bs_" in d],
    "is": [d for d in _ALL_DATASETS if "_is_" in d],
    "cf": [d for d in _ALL_DATASETS if "_cf_" in d],
}


@click.group()
def cli():
    """gild → wind schema 衍生数据管道"""


@cli.command()
@click.option("-d", "--dataset", multiple=True, help="指定 dataset (可多选)")
@click.option("-s", "--stmt", type=click.Choice(["bs", "is", "cf"]), help="指定报表")
@click.option("-y", "--year", type=int, multiple=True, help="指定年份 (可多选)")
@click.option("--force", is_flag=True, help="强制重算")
def run(dataset, stmt, year, force):
    """运行管道"""
    from .pipeline import GildFininfoWindPipeline
    pipe = GildFininfoWindPipeline()

    datasets = list(dataset)
    if stmt:
        datasets = [d for d in _STMT_DATASETS[stmt] if (not datasets or d in datasets)]

    years = list(year) or None
    result = pipe.run(datasets=datasets or None, years=years, force=force)
    click.echo(f"\n完成: task_id={result['task_id']}, saved={result['records_saved']}")


@cli.command()
def status():
    """查看缓存状态"""
    import pandas as pd
    rows = []
    for stmt in ("bs", "is", "cf"):
        base = CACHE_ROOT / stmt
        if not base.exists():
            continue
        for freq_dir in sorted(base.iterdir()):
            if not freq_dir.is_dir():
                continue
            files = sorted(freq_dir.glob("*.parquet"))
            if not files:
                continue
            sizes = sum(f.stat().st_size for f in files)
            rows.append({
                "stmt": stmt, "freq": freq_dir.name,
                "files": len(files),
                "years": f"{files[0].stem}-{files[-1].stem}",
                "size_mb": f"{sizes / 1024 / 1024:.1f}",
            })
    if not rows:
        click.echo(f"缓存为空: {CACHE_ROOT}")
        return
    click.echo(f"缓存目录: {CACHE_ROOT}")
    df = pd.DataFrame(rows)
    click.echo(df.to_string(index=False))


if __name__ == "__main__":
    cli()
