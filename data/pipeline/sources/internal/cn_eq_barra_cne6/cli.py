"""cn_eq_barra_cne6 管道 CLI。

用法:
    .venv/bin/python3 -m data_pipeline.sources.internal.cn_eq_barra_cne6.cli run [-y YEAR] [-d DATASET] [--force]
    .venv/bin/python3 -m data_pipeline.sources.internal.cn_eq_barra_cne6.cli status
    .venv/bin/python3 -m data_pipeline.sources.internal.cn_eq_barra_cne6.cli clear [-d DATASET]
"""

from __future__ import annotations

import logging
from pathlib import Path

import click

from common.cache_path import CACHE_ROOT

SOURCE_NAME = "cn_eq_barra_cne6"
CACHE_BARRA = CACHE_ROOT / "internal" / "cn_eq_barra_cne6"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)


_AVAILABLE_DATASETS = [
    "factor_exposure",
    "factor_returns",
    "residuals",
    "regression_stats",
    "factor_covariance",
    "specific_risk",
]


@click.group("cn_eq_barra_cne6")
def cli() -> None:
    """BARRA CNE6 风险模型管线 (gild_wind + 日频)。"""


@cli.command("run")
@click.option("-y", "--year", type=int, multiple=True,
              help="目标年份 (可多选), 默认全量")
@click.option("-d", "--dataset", multiple=True,
              type=click.Choice(_AVAILABLE_DATASETS),
              help="目标数据集 (可多选), 默认全部")
@click.option("--force", is_flag=True, help="强制重算已存在年份")
def run(year, dataset, force):
    """执行管线 (fetch → recognize → structure → store)。"""
    from .pipeline import BarraPipeline

    pipe = BarraPipeline()
    years = list(year) or None
    datasets = list(dataset) or None

    result = pipe.run(years=years, datasets=datasets, force=force)
    click.echo(
        f"\n完成: task_id={result['task_id']}, "
        f"records_saved={result['records_saved']}"
    )


@cli.command("status")
def status():
    """查看缓存状态。"""
    import pandas as pd

    if not CACHE_BARRA.exists():
        click.echo(f"缓存目录不存在: {CACHE_BARRA}")
        return

    rows = []
    for ds in sorted(CACHE_BARRA.iterdir()):
        if not ds.is_dir():
            continue
        files = list(ds.rglob("*.parquet")) + list(ds.rglob("*.npz"))
        if not files:
            continue
        sizes = sum(f.stat().st_size for f in files)
        years = set()
        for f in files:
            stem = f.stem
            if stem.isdigit():
                years.add(int(stem))
        year_range = f"{min(years)}-{max(years)}" if years else "—"
        rows.append({
            "dataset": ds.name,
            "files": len(files),
            "years": year_range,
            "size_mb": f"{sizes / 1024 / 1024:.1f}",
        })

    if not rows:
        click.echo(f"缓存为空: {CACHE_BARRA}")
        return

    click.echo(f"缓存目录: {CACHE_BARRA}")
    df = pd.DataFrame(rows)
    click.echo(df.to_string(index=False))


@cli.command("clear")
@click.option("-d", "--dataset", default=None,
              help="仅清除指定数据集 (默认清除全部)")
@click.confirmation_option(prompt="确认清除缓存?")
def clear(dataset):
    """清除缓存。"""
    import shutil

    if dataset:
        target = CACHE_BARRA / dataset
        if target.exists():
            shutil.rmtree(target)
            click.echo(f"已清除: {target}")
        else:
            click.echo(f"目录不存在: {target}")
    else:
        if CACHE_BARRA.exists():
            shutil.rmtree(CACHE_BARRA)
            click.echo(f"已清除: {CACHE_BARRA}")


if __name__ == "__main__":
    cli()
