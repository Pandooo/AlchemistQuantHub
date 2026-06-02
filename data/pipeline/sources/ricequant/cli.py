"""米筐 RiceQuant 数据管线 CLI。

用法:
    python cli.py ricequant run cn_cs_quote_1d --years 2025
    python cli.py ricequant run "cn_cs_fin/cf/ALL" --force --replace
    python cli.py ricequant phase 1
    python cli.py ricequant update cn_cs_quote_1d
    python cli.py ricequant clean cn_cs_fin/cf/ALL -y 2020 2021
    python cli.py ricequant verify cn_cs_fin/cf/ALL
    python cli.py ricequant status --schema
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

import click

PROJECT_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT_ROOT))


def _setup_logging():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )


@click.group()
def cli():
    """米筐 RiceQuant 数据管线"""


@cli.command()
@click.argument("dataset")
@click.option("--years", "-y", multiple=True, type=int, help="限定年份")
@click.option("--force", is_flag=True, help="跳过进度检查，重新拉取")
@click.option("--replace", is_flag=True, help="覆写模式，不与已有数据 merge (字段扩展/schema 修正)")
def run(dataset: str, years: tuple[int, ...], force: bool, replace: bool):
    """运行单个数据集的管道。"""
    _setup_logging()
    from data.pipeline.sources.ricequant.pipeline import RqPipeline

    pipeline = RqPipeline()
    result = pipeline.run_dataset(dataset, years=list(years) or None, force=force, replace=replace)
    click.echo(f"完成: {result['dataset']} — {result['rows']:,} rows")


@cli.command()
@click.argument("phase_num")
@click.option("--force", is_flag=True, help="强制全量重跑")
@click.option("--replace", is_flag=True, help="覆写模式")
def phase(phase_num: str, force: bool, replace: bool):
    """运行指定 phase 的全部数据集。"""
    _setup_logging()
    from data.pipeline.sources.ricequant.pipeline import RqPipeline

    pipeline = RqPipeline()
    result = pipeline.run_phase(phase_num, force=force, replace=replace)
    total = sum(d["rows"] for d in result.get("datasets", []))
    click.echo(f"Phase {phase_num} 完成: {len(result.get('datasets', []))} 数据集, {total:,} rows")


@cli.command("run-all")
@click.option("--force", is_flag=True, help="强制全量重跑")
@click.option("--replace", is_flag=True, help="覆写模式")
@click.option("--cs-only", is_flag=True, help="仅 A 股 (Phase 1/1b/1c)")
def run_all(force: bool, replace: bool, cs_only: bool):
    """运行全部 phase。"""
    _setup_logging()
    from data.pipeline.sources.ricequant.pipeline import RqPipeline

    pipeline = RqPipeline()
    if cs_only:
        for p in ("1", "1b", "1c"):
            if pipeline.quota.should_stop():
                click.echo(f"配额耗尽，Phase {p} 中断")
                break
            pipeline.run_phase(p, force=force, replace=replace)
        click.echo("CS 数据完成!")
    else:
        pipeline.run_all(force=force, replace=replace)
        click.echo("全部 Phase 完成!")


@cli.command()
@click.argument("dataset", required=False)
@click.option("--replace", is_flag=True, help="schema 不一致时自动 replace 重拉")
@click.option("--exclude", multiple=True, help="全量增量更新时跳过指定数据集，可重复传入")
def update(dataset: str | None, replace: bool, exclude: tuple[str, ...]):
    """增量更新数据集 (检测缺失年份+刷新当年)。"""
    _setup_logging()
    from data.pipeline.sources.ricequant.pipeline import RqPipeline

    pipeline = RqPipeline()
    if dataset:
        if dataset in set(exclude):
            click.echo(f"跳过增量更新: {dataset}")
            return
        result = pipeline.update_dataset(dataset)
        click.echo(f"增量更新完成: {result}")
    else:
        result = pipeline.update_all(exclude=set(exclude))
        skipped_msg = f" 已跳过: {', '.join(exclude)}" if exclude else ""
        if result.get("quota_stopped"):
            click.echo(f"全量增量更新中断: 配额耗尽.{skipped_msg}")
            return
        if exclude:
            click.echo(f"全量增量更新完成!{skipped_msg}")
        else:
            click.echo("全量增量更新完成!")


@cli.command()
@click.argument("dataset")
@click.option("--years", "-y", multiple=True, type=int, help="限定年份")
@click.option("--progress-only", is_flag=True, help="仅清除进度标记，不删文件")
def clean(dataset: str, years: tuple[int, ...], progress_only: bool):
    """清除数据集的缓存文件和进度标记。"""
    _setup_logging()
    from data.pipeline.sources.ricequant.pipeline import RqPipeline

    pipeline = RqPipeline()
    result = pipeline.clean_dataset(dataset, years=list(years) or None, progress_only=progress_only)
    click.echo(f"清理完成: {result['cleaned_files']} files, progress={'cleared' if result['cleaned_progress'] else 'unchanged'}")


@cli.command()
@click.argument("dataset", required=False)
@click.option("--fix", is_flag=True, help="自动修复 (备份损坏文件)")
def verify(dataset: str | None, fix: bool):
    """检查数据集完整性 (损坏文件/schema 一致性)。"""
    from data.pipeline.sources.ricequant.pipeline import RqPipeline

    pipeline = RqPipeline()
    datasets = [dataset] if dataset else list(pipeline.cfg.get("datasets", {}).keys())

    issues = 0
    for ds in datasets:
        info = pipeline.storage.verify_dataset(ds)
        if not info.get("exists"):
            continue

        corrupt = info.get("corrupt", [])
        inconsistent = info.get("inconsistent", False)

        if corrupt:
            issues += len(corrupt)
            click.echo(f"  {ds}: {len(corrupt)} 个损坏文件")
            for c in corrupt:
                click.echo(f"    ✗ {c['file']}: {c['error']}")
                if fix:
                    p = pipeline.storage.cache_root / ds / c["file"]
                    backup = p.with_suffix(".corrupt")
                    if p.exists():
                        p.rename(backup)
                        click.echo(f"      → 备份为 {backup.name}")

        if inconsistent:
            issues += 1
            col_counts = info["col_counts"]
            click.echo(f"  {ds}: Schema 不一致 — {col_counts}")
            click.echo(f"    → 建议: python cli.py ricequant run \"{ds}\" --force --replace")

    if issues == 0:
        click.echo(f"检查 {len(datasets)} 个数据集: 全部正常")
    else:
        click.echo(f"\n共 {issues} 个问题")


@cli.command()
@click.argument("dataset", required=False)
@click.option("--schema", is_flag=True, help="显示各年 schema 信息")
def status(dataset: str | None, schema: bool):
    """查看数据集缓存状态。"""
    from data.pipeline.sources.ricequant.pipeline import RqPipeline

    pipeline = RqPipeline()
    if dataset:
        info = pipeline.storage.status(dataset)
        click.echo(f"{dataset}: {info}")
        if schema:
            years = pipeline.storage.get_cached_years(dataset)
            for y in years:
                si = pipeline.storage.get_schema_info(dataset, y)
                if si:
                    marker = ""
                    click.echo(f"  {y}: {si['col_count']} cols (hash={si['col_hash']}){marker}")
    else:
        datasets = pipeline.cfg.get("datasets", {})
        total_files = 0
        total_rows = 0
        total_mb = 0.0
        for name in sorted(datasets):
            info = pipeline.storage.status(name)
            if info.get("exists") and info.get("files", 0) > 0:
                click.echo(f"  {name:<40} {info['files']:>3} files  {info['rows']:>12,} rows  {info['size_mb']:>8.1f} MB")
                total_files += info["files"]
                total_rows += info["rows"]
                total_mb += info["size_mb"]
        click.echo(f"\n  合计: {total_files} files, {total_rows:,} rows, {total_mb:.1f} MB")


@cli.command()
def quota():
    """查看配额状态。"""
    from data.pipeline.sources.ricequant.quota import QuotaManager
    qm = QuotaManager()
    qm.print_status()


if __name__ == "__main__":
    cli()
