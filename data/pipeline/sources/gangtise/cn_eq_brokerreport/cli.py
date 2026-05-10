"""gangtise 券商研报 CLI。"""

from __future__ import annotations

import logging

import click

SOURCE_NAME = "cn_eq_brokerreport"


@click.group(name=SOURCE_NAME, help=f"数据源 [{SOURCE_NAME}] 的管线操作")
def cli() -> None:
    pass

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)


@cli.command("run", help="完整流程：拉取元数据 + 下载 Markdown 文档")
@click.option("--year", "-y", multiple=True, type=int, help="指定年份（可多次）")
@click.option("--no-docs", is_flag=True, default=False, help="只拉元数据，不下载文档")
@click.option("--max-docs", default=None, type=int, help="最多下载文档数（节省积分）")
@click.option("--force", is_flag=True, default=False, help="强制全量拉取，忽略增量缓存")
@click.option("--task-id", default=None, help="指定任务 ID")
def run(
    year: tuple[int, ...],
    no_docs: bool,
    max_docs: int | None,
    force: bool,
    task_id: str | None,
) -> None:
    from data.pipeline.sources.gangtise.cn_eq_brokerreport.pipeline import BrokerReportPipeline

    pipeline = BrokerReportPipeline()
    result = pipeline.run(
        task_id=task_id,
        years=list(year) if year else None,
        download_docs=not no_docs,
        max_docs=max_docs,
        incremental=not force,
    )
    suffix = ""
    if not no_docs:
        suffix = f"，文档下载 {result.get('docs_downloaded', 0)} 篇"
        if result.get("docs_stopped_by_points"):
            suffix += " [积分不足，已停止]"
    click.echo(f"\n完成: 元数据 {result['records_saved']} 条{suffix}")


@cli.command("fetch_metadata", help="仅拉取研报元数据（不下载文档）")
@click.option("--year", "-y", type=int, default=None, help="指定年份（默认按 config 范围）")
@click.option("--force", is_flag=True, default=False, help="全量拉取，忽略增量缓存")
def fetch_metadata(year: int | None, force: bool) -> None:
    from data.pipeline.sources.gangtise.cn_eq_brokerreport.pipeline import BrokerReportPipeline

    pipeline = BrokerReportPipeline()
    result = pipeline.run_metadata(
        years=[year] if year else None,
        incremental=not force,
    )
    click.echo(f"\n完成: 保存 {result['records_saved']} 条元数据")


@cli.command("download_docs", help="下载缺失的研报 Markdown（每篇消耗 3 积分）")
@click.option("--limit", default=None, type=int, help="最多下载数量（节省积分）")
def download_docs(limit: int | None) -> None:
    from data.pipeline.sources.gangtise.cn_eq_brokerreport.pipeline import BrokerReportPipeline

    pipeline = BrokerReportPipeline()
    result = pipeline.run_documents(max_download=limit)
    msg = f"\n完成: 已下载 {result['downloaded']} 篇，失败 {result['failed']} 篇"
    if result["stopped_by_points"]:
        msg += " [积分不足，已停止]"
    click.echo(msg)


@cli.command("status", help="查看本地缓存状态")
def status() -> None:
    from datetime import datetime
    from pathlib import Path

    import pandas as pd

    root = Path(__file__).resolve().parents[3]
    meta_root = root / "literature" / "catalog" / "gangtise"
    docs_root = meta_root / "docs"

    click.echo(f"\n{'=' * 55}")
    click.echo("cn_eq_brokerreport 缓存状态")
    click.echo(f"元数据: {meta_root}")

    if not meta_root.exists():
        click.echo(click.style("  未初始化", fg="red"))
        return

    parquets = sorted(meta_root.glob("*.parquet"))
    if not parquets:
        click.echo(click.style("  无元数据文件", fg="yellow"))
    else:
        click.echo(f"\n  元数据 ({len(parquets)} 个年份文件):")
        for fp in parquets:
            try:
                n = len(pd.read_parquet(fp))
                mtime = datetime.fromtimestamp(fp.stat().st_mtime)
                click.echo(f"    {fp.name}: {n} 条  更新于 {mtime:%Y-%m-%d %H:%M}")
            except Exception:
                click.echo(f"    {fp.name}: 读取失败")

    doc_count = len(list(docs_root.glob("*.md"))) if docs_root.exists() else 0
    click.echo(f"\n  已下载文档: {doc_count} 篇")
    click.echo(f"  文档目录: {docs_root}")
    click.echo("=" * 55)


if __name__ == "__main__":
    cli()
