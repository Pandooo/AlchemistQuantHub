"""FMP 数据管线 CLI。

用法:
    python -m data.pipeline.sources.fmp.cli run us_acs_info
    python -m data.pipeline.sources.fmp.cli run us_acs_eod --force
    python -m data.pipeline.sources.fmp.cli update us_acs_eod
    python -m data.pipeline.sources.fmp.cli update
    python -m data.pipeline.sources.fmp.cli status
    python -m data.pipeline.sources.fmp.cli verify us_acs_eod
    python -m data.pipeline.sources.fmp.cli clean us_acs_eod
    python -m data.pipeline.sources.fmp.cli register-all
"""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

import click

PROJECT_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(PROJECT_ROOT))


def _setup_logging():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )


@click.group()
def cli():
    """FMP 数据管线"""
    pass


@cli.command()
@click.argument("dataset")
@click.option("--force", is_flag=True, help="跳过进度检查，重新拉取")
@click.option("--replace", is_flag=True, help="覆写模式，不与已有数据 merge")
def run(dataset: str, force: bool, replace: bool):
    """运行单个数据集的管道。"""
    _setup_logging()
    from data.pipeline.sources.fmp.pipeline import FmpPipeline

    pipeline = FmpPipeline()
    result = pipeline.run_dataset(dataset, force=force, replace=replace)
    click.echo(f"完成: {result['dataset']} — {result['rows']:,} rows, errors={result.get('errors', 0)}")


@cli.command()
@click.argument("dataset", required=False)
@click.option("--exclude", multiple=True, help="全量增量更新时跳过指定数据集，可重复传入")
def update(dataset: str | None, exclude: tuple[str, ...]):
    """增量更新数据集 (检测缺失数据+刷新当年)。"""
    _setup_logging()
    from data.pipeline.sources.fmp.pipeline import FmpPipeline

    pipeline = FmpPipeline()
    if dataset:
        if dataset in set(exclude):
            click.echo(f"跳过增量更新: {dataset}")
            return
        result = pipeline.update_dataset(dataset)
        click.echo(f"增量更新完成: {result}")
    else:
        result = pipeline.update_all(exclude=set(exclude))
        total_rows = sum(d.get("rows", 0) for d in result.get("datasets", []))
        click.echo(f"全量增量更新完成: {len(result['datasets'])} 数据集, {total_rows:,} rows")


@cli.command("register-all")
def register_all():
    """全量对账: config.yaml 全部 datasets 声明刷入统一状态库 raw_registry。"""
    _setup_logging()
    from data.pipeline.sources.fmp.pipeline import FmpPipeline

    result = FmpPipeline().register_all_declarations()
    click.echo(f"register-all: failed={len(result['failed'])}")
    for f in result["failed"]:
        click.echo(f"  ✗ {f}", err=True)
    sys.exit(1 if result["failed"] else 0)


@cli.command("review-lifecycle")
@click.option("--dataset", default="us_acs_lifecycle_event", show_default=True)
@click.option("--symbol", required=True)
@click.option("--source-accession", required=True)
@click.option(
    "--event-type",
    required=True,
    type=click.Choice(
        ["primary_listing_suspension", "security_classification"],
        case_sensitive=True,
    ),
)
@click.option("--source-sha256", required=True)
@click.option(
    "--decision",
    required=True,
    type=click.Choice(
        ["no_exit", "exit_candidate", "non_common"],
        case_sensitive=True,
    ),
)
@click.option("--reviewer", required=True)
@click.option("--reviewed-at-utc", required=True)
@click.option("--rationale", required=True)
@click.option("--effective-suspend-date")
@click.option("--security-title")
@click.option("--security-type")
def review_lifecycle(
    dataset: str,
    symbol: str,
    source_accession: str,
    event_type: str,
    source_sha256: str,
    decision: str,
    reviewer: str,
    reviewed_at_utc: str,
    rationale: str,
    effective_suspend_date: str | None,
    security_title: str | None,
    security_type: str | None,
):
    """追加一条人工 lifecycle 裁定；必须由 reviewer 显式给出业务决定。"""
    _setup_logging()
    from data.pipeline.sources.fmp.pipeline import FmpPipeline

    result = FmpPipeline().append_lifecycle_review(
        dataset=dataset,
        symbol=symbol,
        source_accession=source_accession,
        event_type=event_type,
        source_sha256=source_sha256,
        decision=decision,
        reviewer=reviewer,
        reviewed_at_utc=reviewed_at_utc,
        rationale=rationale,
        effective_suspend_date=effective_suspend_date,
        security_title=security_title,
        security_type=security_type,
    )
    click.echo(json.dumps(result, ensure_ascii=False, indent=2))


@cli.command("refilter-us-acs")
@click.option("--plan", "plan_path", required=True, type=click.Path(path_type=Path))
@click.option("--apply", "apply_changes", is_flag=True, help="按已锁定 plan 发布；默认仅生成 plan")
@click.option("--cache-root", type=click.Path(path_type=Path), default=PROJECT_ROOT / ".data/raw/fmp", show_default=True)
@click.option("--source-archive", required=True, type=click.Path(path_type=Path))
@click.option("--expected-archive-sha256", required=True)
@click.option("--journal-root", type=click.Path(path_type=Path), default=PROJECT_ROOT / "logs/fmp/refilter", show_default=True)
def refilter_us_acs(
    plan_path: Path,
    apply_changes: bool,
    cache_root: Path,
    source_archive: Path,
    expected_archive_sha256: str,
    journal_root: Path,
):
    """重筛 us_acs_info/EOD/mkt_cap；不调用 clean/delete，不改原始归档。"""
    _setup_logging()
    from data.pipeline.sources.fmp.refilter import (
        apply_us_acs_refilter_plan,
        build_us_acs_refilter_plan,
        sha256_file,
        write_us_acs_refilter_plan,
    )

    expected_sha = expected_archive_sha256.strip().lower()
    if apply_changes:
        result = apply_us_acs_refilter_plan(
            plan_path=plan_path,
            cache_root=cache_root,
            source_archive=source_archive,
            expected_archive_sha256=expected_sha,
            journal_root=journal_root,
        )
        click.echo(json.dumps(result, ensure_ascii=False, indent=2))
        return

    if not source_archive.is_file():
        raise click.ClickException(f"原始归档不存在: {source_archive}")
    actual_sha = sha256_file(source_archive)
    if actual_sha != expected_sha:
        raise click.ClickException(
            f"原始归档 SHA 不匹配: expected={expected_sha} actual={actual_sha}"
        )

    from data.pipeline.sources.fmp.fetcher import fetch_fmp_etf_reference

    reference = fetch_fmp_etf_reference()
    plan = build_us_acs_refilter_plan(
        cache_root=cache_root,
        etf_reference=reference,
        backup_archive_name=source_archive.name,
        backup_archive_sha256=expected_sha,
    )
    write_us_acs_refilter_plan(plan_path, plan)
    click.echo(
        json.dumps(
            {
                "plan": str(plan_path),
                "plan_sha256": plan["plan_sha256"],
                "before_symbols": plan["universe"]["before_symbols"],
                "after_symbols": plan["universe"]["after_symbols"],
                "removed_symbols": plan["universe"]["removed_symbols"],
                "blockers": plan["blockers"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


@cli.command()
@click.argument("dataset", required=False)
@click.option("--fix", is_flag=True, help="自动修复 (备份损坏文件)")
def verify(dataset: str | None, fix: bool):
    """检查数据集完整性 (损坏文件/schema 一致性)。"""
    from data.pipeline.sources.fmp.pipeline import FmpPipeline

    pipeline = FmpPipeline()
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
            click.echo(f"  {ds}: Schema 不一致 — {info['col_counts']}")
            click.echo(f"    → 建议: python -m data.pipeline.sources.fmp.cli run {ds} --force --replace")

    if issues == 0:
        click.echo(f"检查 {len(datasets)} 个数据集: 全部正常")
    else:
        click.echo(f"\n共 {issues} 个问题")


@cli.command()
@click.argument("dataset", required=False)
@click.option("--schema", is_flag=True, help="显示各年 schema 信息")
def status(dataset: str | None, schema: bool):
    """查看数据集缓存状态。"""
    from data.pipeline.sources.fmp.pipeline import FmpPipeline

    pipeline = FmpPipeline()
    if dataset:
        info = pipeline.storage.status(dataset)
        click.echo(f"{dataset}: {info}")
        if schema:
            years = pipeline.storage.get_cached_years(dataset)
            for y in years:
                si = pipeline.storage.get_schema_info(dataset, y)
                if si:
                    click.echo(f"  {y}: {si['col_count']} cols (hash={si['col_hash']})")
    else:
        datasets = pipeline.cfg.get("datasets", {})
        total_files = 0
        total_rows = 0
        total_mb = 0.0
        for name in sorted(datasets):
            info = pipeline.storage.status(name)
            if info.get("exists") and info.get("files", 0) > 0:
                click.echo(f"  {name:<20} {info['files']:>3} files  {info['rows']:>12,} rows  {info['size_mb']:>8.1f} MB")
                total_files += info["files"]
                total_rows += info["rows"]
                total_mb += info["size_mb"]
        click.echo(f"\n  合计: {total_files} files, {total_rows:,} rows, {total_mb:.1f} MB")


@cli.command()
@click.argument("dataset")
@click.option("--years", "-y", multiple=True, type=int, help="限定年份")
@click.option("--progress-only", is_flag=True, help="仅清除进度标记，不删文件")
def clean(dataset: str, years: tuple[int, ...], progress_only: bool):
    """清除数据集的缓存文件和进度标记。"""
    _setup_logging()
    from data.pipeline.sources.fmp.pipeline import FmpPipeline

    pipeline = FmpPipeline()
    result = pipeline.clean_dataset(dataset, years=list(years) or None, progress_only=progress_only)
    click.echo(f"清理完成: {result['cleaned_files']} files, progress={'cleared' if result['cleaned_progress'] else 'unchanged'}")


if __name__ == "__main__":
    cli()
