"""米筐 RiceQuant 数据管线 CLI。

用法:
    python cli.py ricequant run cn_cs_quote_1d --years 2025
    python cli.py ricequant run "cn_cs_fin/cf/ALL" --force --replace
    python cli.py ricequant phase 1
    python cli.py ricequant update cn_cs_quote_1d
    python cli.py ricequant backfill-fields cn_cs_fin/bs/ALL --fields new_field_a,new_field_b
    python cli.py ricequant backfill-wide-columns cn_risk_specific_return_1d --dry-run
    python cli.py ricequant run-all-factors --start-year 2010 --end-year 2026 --category eod_indicator
    python cli.py ricequant clean cn_cs_fin/cf/ALL -y 2020 2021
    python cli.py ricequant verify cn_cs_fin/cf/ALL
    python cli.py ricequant status --schema
    python cli.py ricequant register-all   # config → raw_registry 全量对账
    python cli.py ricequant smartag-import --input-dir /path/to/delivery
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


def _resolve_legacy_factor_workers(
    *,
    scheduler: str,
    layout: str,
    workers: int | None,
    category_workers: int | None,
) -> tuple[int, int]:
    """旧并行参数兼容: subtask 调度下显式传入 --workers/--category-workers 打印弃用告警并忽略。

    chunk 布局不走 subtask 调度 (沿用旧路径), workers 仍生效, 不告警。
    """
    if scheduler == "subtask" and layout != "chunk" and (workers is not None or category_workers is not None):
        click.echo(
            "⚠️ deprecation: --workers/--category-workers 仅 --scheduler category (或 chunk 布局) 生效, "
            "subtask 调度下已忽略, 请改用 --pool-workers",
            err=True,
        )
        workers = None
        category_workers = None
    return (1 if workers is None else workers, 4 if category_workers is None else category_workers)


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


@cli.command("register-all")
def register_all():
    """全量对账: config.yaml 全部 datasets 声明刷入统一状态库 raw_registry。"""
    _setup_logging()
    from data.pipeline.sources.ricequant.pipeline import RqPipeline

    result = RqPipeline().register_all_declarations()
    click.echo(f"✅ register-all: created={result['created']} updated={result['updated']}")
    for f in result["failed"]:
        click.echo(f"  ✗ {f}", err=True)
    sys.exit(1 if result["failed"] else 0)


@cli.command("smartag-import")
@click.option(
    "--input-dir",
    type=click.Path(path_type=Path, exists=True, file_okay=False),
    required=True,
    help="Smartag CSV 下载目录；可递归扫描",
)
@click.option("--tables", help="仅导入逗号分隔的指定表")
@click.option("--capture-ts", help="本批接收时间；默认当前 UTC 时间")
@click.option("--chunk-size", type=int, default=100_000, show_default=True)
@click.option("--dry-run", is_flag=True, help="只读全量文件并校验，不建目录、不写数据")
@click.option("--force", is_flag=True, help="重新处理已成功导入的同哈希文件；raw 仍幂等")
@click.option("--strict-unknown", is_flag=True, help="发现未识别 CSV 时失败")
def smartag_import(
    input_dir: Path,
    tables: str | None,
    capture_ts: str | None,
    chunk_size: int,
    dry_run: bool,
    force: bool,
    strict_unknown: bool,
):
    """导入 Smartag 新闻舆情 A/U/D 文件交付。"""
    _setup_logging()
    from data.pipeline.sources.ricequant.smartag_import import (
        import_smartag,
        load_smartag_config,
    )

    table_set = {item.strip() for item in tables.split(",") if item.strip()} if tables else None
    result = import_smartag(
        load_smartag_config(),
        input_dir=input_dir,
        chunk_size=chunk_size,
        tables=table_set,
        capture_ts=capture_ts,
        dry_run=dry_run,
        force=force,
        strict_unknown=strict_unknown,
    )
    for item in result["results"]:
        click.echo(
            f"{item['table']}: {item['status']} rows={item['rows']:,} "
            f"partitions={item.get('partitions', [])}"
        )
    if result["unknown_files"]:
        click.echo(
            f"未识别 CSV {len(result['unknown_files'])} 个: "
            + ", ".join(result["unknown_files"]),
            err=True,
        )
    counts = result["data_counts"]
    click.echo(
        f"Smartag {'校验' if dry_run else '导入'}完成: "
        f"files={result['recognized_files']} "
        f"news_info={counts['news_info_files']} files/{counts['news_info_rows']:,} rows, "
        f"labels={counts['label_files']} files/{counts['label_rows']:,} rows, "
        f"dictionaries={counts['dictionary_files']} files/"
        f"{counts['dictionary_rows']:,} rows, "
        f"news_payload_ready={counts['news_payload_ready']}"
    )


@cli.command("smartag-tar-import")
@click.option(
    "--input-dir",
    type=click.Path(path_type=Path, exists=True, file_okay=False),
    required=True,
    help="Smartag 月度 TAR 下载目录；递归扫描 .tar/.tar.gz/.tgz",
)
@click.option("--tables", help="仅导入逗号分隔的指定表")
@click.option("--capture-ts", help="本批接收时间；默认当前 UTC 时间")
@click.option("--chunk-size", type=int, default=100_000, show_default=True)
@click.option("--dry-run", is_flag=True, help="逐月解包并全量校验，但不写 raw")
@click.option("--force", is_flag=True, help="重新处理已成功导入的同哈希文件")
@click.option("--strict-unknown", is_flag=True, help="TAR 内出现未知 ZIP 时失败")
def smartag_tar_import(
    input_dir: Path,
    tables: str | None,
    capture_ts: str | None,
    chunk_size: int,
    dry_run: bool,
    force: bool,
    strict_unknown: bool,
):
    """低内存导入 Smartag 月度 TAR；每次仅临时展开一个月。"""
    _setup_logging()
    from data.pipeline.sources.ricequant.smartag_import import (
        import_smartag_tars,
        load_smartag_config,
    )

    table_set = (
        {item.strip() for item in tables.split(",") if item.strip()}
        if tables
        else None
    )
    result = import_smartag_tars(
        load_smartag_config(),
        input_dir=input_dir,
        chunk_size=chunk_size,
        tables=table_set,
        capture_ts=capture_ts,
        dry_run=dry_run,
        force=force,
        strict_unknown=strict_unknown,
    )
    for item in result["results"]:
        click.echo(
            f"{item['file']}: {item['table']} {item['status']} "
            f"rows={item['rows']:,} partitions={item.get('partitions', [])}"
        )
    counts = result["data_counts"]
    click.echo(
        f"Smartag TAR {'校验' if dry_run else '导入'}完成: "
        f"archives={result['recognized_archives']}/{len(result['archives'])} "
        f"files={result['recognized_files']} "
        f"news_info={counts['news_info_files']} files/"
        f"{counts['news_info_rows']:,} rows, "
        f"labels={counts['label_files']} files/{counts['label_rows']:,} rows, "
        f"news_payload_ready={counts['news_payload_ready']}"
    )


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
        skipped = result.get("skipped", [])
        errors = result.get("errors", [])
        skipped_msg = f" 已跳过: {', '.join(skipped)}" if skipped else ""
        errors_msg = f" 失败: {len(errors)} 个" if errors else ""
        if result.get("quota_stopped"):
            click.echo(f"全量增量更新中断: 配额耗尽.{skipped_msg}{errors_msg}")
            return
        if skipped:
            click.echo(f"全量增量更新完成!{skipped_msg}{errors_msg}")
        else:
            click.echo(f"全量增量更新完成!{errors_msg}")


@cli.command("backfill-fields")
@click.argument("dataset")
@click.option("--fields", required=True, help="逗号分隔字段列表；字段必须已在 config.yaml 注册")
@click.option("--years", "-y", multiple=True, type=int, help="限定年份；不传则覆盖数据集 start_year 至当前年")
@click.option("--force", is_flag=True, help="即使年度分区已包含这些字段也重新拉取")
@click.option("--overwrite-fields", is_flag=True, help="字段已存在时用新拉数据覆盖非空值")
def backfill_fields(
    dataset: str,
    fields: str,
    years: tuple[int, ...],
    force: bool,
    overwrite_fields: bool,
):
    """字段侧历史补全，只请求指定字段并并回已有年度分区。"""
    _setup_logging()
    from data.pipeline.sources.ricequant.pipeline import RqPipeline

    field_list = [field.strip() for field in fields.split(",") if field.strip()]
    pipeline = RqPipeline()
    result = pipeline.backfill_fields(
        dataset,
        field_list,
        years=list(years) or None,
        force=force,
        overwrite_fields=overwrite_fields,
    )
    click.echo(
        f"字段补全完成: {result['dataset']} fields={','.join(result['fields'])} "
        f"years={len(result['years'])} rows={result['rows']:,}"
    )


@cli.command("backfill-wide-columns")
@click.argument("dataset")
@click.option("--years", "-y", multiple=True, type=int, help="限定年份；不传则覆盖已有年度分区")
@click.option("--target-year", type=int, help="用指定年份的 schema 作为目标；默认用所有年份列名并集")
@click.option("--columns", help="逗号分隔目标列集合；优先级高于 --target-year")
@click.option("--batch-size", type=int, help="覆盖 config.yaml 的批量代码数")
@click.option("--overwrite", is_flag=True, help="已有列也用新拉数据覆盖非空值")
@click.option("--dry-run", is_flag=True, help="只计算缺列，不请求 API、不写 parquet")
def backfill_wide_columns(
    dataset: str,
    years: tuple[int, ...],
    target_year: int | None,
    columns: str | None,
    batch_size: int | None,
    overwrite: bool,
    dry_run: bool,
):
    """宽表 schema 补齐，只请求年度缺失列并按 date 并回。"""
    _setup_logging()
    from data.pipeline.sources.ricequant.pipeline import RqPipeline

    column_list = None
    if columns:
        column_list = [col.strip() for col in columns.split(",") if col.strip()]
    pipeline = RqPipeline()
    result = pipeline.backfill_wide_columns(
        dataset,
        years=list(years) or None,
        target_year=target_year,
        columns=column_list,
        batch_size=batch_size,
        overwrite=overwrite,
        dry_run=dry_run,
    )
    action = "宽表缺列盘点" if dry_run else "宽表缺列补全"
    click.echo(
        f"{action}完成: {result['dataset']} target_cols={result['target_columns']} "
        f"requested_cols={result['requested_columns']} rows={result['rows']:,}"
    )


@cli.command("run-all-factors")
@click.option("--years", "-y", multiple=True, type=int, help="限定年份；多值时仍按倒序执行")
@click.option("--start-year", type=int, default=2010, show_default=True, help="不传 --years 时的起始年份")
@click.option("--end-year", type=int, default=None, help="不传 --years 时的结束年份，默认当前年")
@click.option("--field-chunk-size", type=int, default=1000, show_default=True, help="每次 API 请求的因子字段数")
@click.option("--code-batch-size", type=int, default=200, show_default=True, help="每次请求的股票代码数")
@click.option("--dataset-root", default="cn_cs_factor_1d", show_default=True, help="raw 落盘根目录")
@click.option("--layout", type=click.Choice(["auto", "category", "chunk"]), default="auto", show_default=True, help="all-factor 物理布局")
@click.option("--category", "categories", multiple=True, help="仅运行指定因子分类；可重复传入或逗号分隔")
@click.option("--limit-categories", type=int, default=None, help="仅运行前 N 个因子分类，用于 smoke/续跑")
@click.option("--limit-chunks", type=int, default=None, help="chunk 布局下仅运行前 N 个字段 chunk")
@click.option("--scheduler", type=click.Choice(["subtask", "category"]), default="subtask", show_default=True,
              help="调度方式: subtask=子任务池动态分派 (默认); category=旧路径整分类分进程 (回退开关)")
@click.option("--pool-workers", type=int, default=0, show_default=True,
              help="subtask 调度进程池大小; 0=按 settings ricequant.parallel 自动 (账号数×2)")
@click.option("--workers", type=int, default=None, help="[category/chunk 调度] 同一分类内股票 batch 并行进程数 (默认 1)")
@click.option("--category-workers", type=int, default=None, help="[category 调度] 并行下载的分类进程数 (默认 4)")
@click.option("--force", is_flag=True, help="忽略已有 schema，强制重拉")
def run_all_factors(
    years: tuple[int, ...],
    start_year: int,
    end_year: int | None,
    field_chunk_size: int,
    code_batch_size: int,
    dataset_root: str,
    layout: str,
    categories: tuple[str, ...],
    limit_categories: int | None,
    limit_chunks: int | None,
    scheduler: str,
    pool_workers: int,
    workers: int | None,
    category_workers: int | None,
    force: bool,
):
    """按因子分类维护 RQData get_factor 全量 A 股日频因子。"""
    _setup_logging()
    from data.pipeline.sources.ricequant.pipeline import RqPipeline

    workers, category_workers = _resolve_legacy_factor_workers(
        scheduler=scheduler, layout=layout, workers=workers, category_workers=category_workers,
    )
    pipeline = RqPipeline()
    result = pipeline.run_all_factors(
        years=list(years) or None,
        start_year=start_year,
        end_year=end_year,
        field_chunk_size=field_chunk_size,
        code_batch_size=code_batch_size,
        dataset_root=dataset_root,
        layout=layout,
        categories=list(categories) or None,
        limit_categories=limit_categories,
        limit_chunks=limit_chunks,
        workers=workers,
        category_workers=category_workers,
        scheduler=scheduler,
        pool_workers=pool_workers,
        force=force,
    )
    click.echo(
        f"全量因子下载结束: factors={result['factor_count']:,} "
        f"pipelines={result.get('pipeline_count', result['chunk_count'])} "
        f"scheduler={result.get('scheduler', scheduler)} "
        f"pool_workers={result.get('pool_workers', pool_workers)} "
        f"completed={len(result['completed'])} "
        f"skipped={len(result['skipped'])} empty={len(result['empty'])} "
        f"quota_stopped={result['quota_stopped']}"
    )


@cli.command("update-all-factors")
@click.option("--years", "-y", multiple=True, type=int, help="限定年份；默认当前年")
@click.option("--field-chunk-size", type=int, default=1000, show_default=True, help="每次 API 请求的因子字段数")
@click.option("--code-batch-size", type=int, default=200, show_default=True, help="每次请求的股票代码数")
@click.option("--dataset-root", default="cn_cs_factor_1d", show_default=True, help="raw 落盘根目录")
@click.option("--layout", type=click.Choice(["auto", "category", "chunk"]), default="auto", show_default=True, help="all-factor 物理布局")
@click.option("--category", "categories", multiple=True, help="仅更新指定因子分类；可重复传入或逗号分隔")
@click.option("--limit-categories", type=int, default=None, help="仅更新前 N 个因子分类，用于 smoke/续跑")
@click.option("--limit-chunks", type=int, default=None, help="chunk 布局下仅运行前 N 个字段 chunk")
@click.option("--scheduler", type=click.Choice(["subtask", "category"]), default="subtask", show_default=True,
              help="调度方式: subtask=子任务池动态分派 (默认); category=旧路径整分类分进程 (回退开关)")
@click.option("--pool-workers", type=int, default=0, show_default=True,
              help="subtask 调度进程池大小; 0=按 settings ricequant.parallel 自动 (账号数×2)")
@click.option("--workers", type=int, default=None, help="[category/chunk 调度] 同一分类内股票 batch 并行进程数 (默认 1)")
@click.option("--category-workers", type=int, default=None, help="[category 调度] 并行下载的分类进程数 (默认 4)")
def update_all_factors(
    years: tuple[int, ...],
    field_chunk_size: int,
    code_batch_size: int,
    dataset_root: str,
    layout: str,
    categories: tuple[str, ...],
    limit_categories: int | None,
    limit_chunks: int | None,
    scheduler: str,
    pool_workers: int,
    workers: int | None,
    category_workers: int | None,
):
    """按因子分类增量刷新 RQData get_factor 全量 A 股日频因子。"""
    _setup_logging()
    from data.pipeline.sources.ricequant.pipeline import RqPipeline

    workers, category_workers = _resolve_legacy_factor_workers(
        scheduler=scheduler, layout=layout, workers=workers, category_workers=category_workers,
    )
    pipeline = RqPipeline()
    result = pipeline.update_all_factors(
        years=list(years) or None,
        field_chunk_size=field_chunk_size,
        code_batch_size=code_batch_size,
        dataset_root=dataset_root,
        layout=layout,
        categories=list(categories) or None,
        limit_categories=limit_categories,
        limit_chunks=limit_chunks,
        workers=workers,
        category_workers=category_workers,
        scheduler=scheduler,
        pool_workers=pool_workers,
    )
    click.echo(
        f"全量因子增量刷新结束: factors={result['factor_count']:,} "
        f"pipelines={result.get('pipeline_count', result['chunk_count'])} "
        f"scheduler={result.get('scheduler', scheduler)} "
        f"pool_workers={result.get('pool_workers', pool_workers)} "
        f"completed={len(result['completed'])} "
        f"skipped={len(result['skipped'])} empty={len(result['empty'])} "
        f"quota_stopped={result['quota_stopped']}"
    )


@cli.command("split-factor-years")
@click.option("--years", "-y", multiple=True, type=int, help="限定年份；默认拆分所有已有年度 parquet")
@click.option("--field-chunk-size", type=int, default=1000, show_default=True, help="每个 chunk 的因子字段数")
@click.option("--dataset-root", default="cn_cs_factor_all_1d_chunk1000", show_default=True, help="raw 落盘根目录")
@click.option("--limit-chunks", type=int, default=None, help="仅处理前 N 个字段 chunk")
@click.option("--code-batch-size", type=int, default=200, show_default=True, help="每个 stockpart 的股票代码数")
@click.option("--keep-year-files", is_flag=True, help="拆分成功后保留年度 parquet/json")
def split_factor_years(
    years: tuple[int, ...],
    field_chunk_size: int,
    dataset_root: str,
    limit_chunks: int | None,
    code_batch_size: int,
    keep_year_files: bool,
):
    """把 chunk_XXXX/YYYY.parquet 拆回 year=YYYY/batch_*.parquet。"""
    _setup_logging()
    from data.pipeline.sources.ricequant.pipeline import RqPipeline

    pipeline = RqPipeline()
    result = pipeline.split_all_factor_years(
        years=list(years) or None,
        field_chunk_size=field_chunk_size,
        dataset_root=dataset_root,
        limit_chunks=limit_chunks,
        code_batch_size=code_batch_size,
        drop_year_files=not keep_year_files,
    )
    click.echo(
        f"因子年度文件拆分结束: split={len(result['split'])} "
        f"skipped={len(result['skipped'])} errors={len(result['errors'])}"
    )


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
        ds_cfg = pipeline.resolve_dataset_config(ds)
        info = pipeline.storage.verify_dataset(
            ds,
            allow_schema_drift=bool(ds_cfg.get("allow_schema_drift", False)),
        )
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
