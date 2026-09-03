"""按域×调仓频率并行构建 factor_domain_monitor 指标动量研究。"""

from __future__ import annotations

import json
import os
import tempfile
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import pandas as pd
import pyarrow.parquet as pq


def _strategy_module():
    from strategy.panyue.tool.factor_domain_monitor.exploration import strategy

    return strategy


def _source_paths(round_path: Path) -> dict[str, Path]:
    results_dir = round_path / "results"
    return {
        "metric_cube": results_dir / "metric_cube.parquet",
        "holding_metric_cube": results_dir / "holding_market_metric_cube.parquet",
        "sleeve_nav": results_dir / "sleeve_nav.parquet",
        "ic_series": results_dir / "ic_series.parquet",
        "score_spearman": results_dir / "score_spearman.parquet",
    }


def _build_shard(
    round_text: str,
    output_text: str,
    domain_code: str,
    frequency: str,
) -> dict[str, Any]:
    strategy = _strategy_module()
    round_path = Path(round_text)
    output_dir = Path(output_text)
    output_dir.mkdir(parents=True, exist_ok=True)
    sources = _source_paths(round_path)
    streams = {
        "signals": strategy._ParquetStream(output_dir / "signals.parquet"),
        "bucket_nav": strategy._ParquetStream(output_dir / "bucket_nav.parquet"),
        "monotonicity": strategy._ParquetStream(output_dir / "monotonicity.parquet"),
        "indicator_ic": strategy._ParquetStream(output_dir / "indicator_ic.parquet"),
    }
    daily_codes = tuple(
        code for code in strategy.metrics.keys() if strategy.metrics.get(code).scope == "daily_nav"
    )
    holding_codes = tuple(
        code
        for code in strategy.metrics.keys()
        if strategy.metrics.get(code).scope == "daily_holdings"
    )
    horizons = tuple(
        int(value)
        for value in strategy.parameter_sets.resolve(strategy.PARAMETER_SET_ID)["metric_horizons"]
    )
    expected = (len(daily_codes) + len(holding_codes)) * len(horizons) + len(horizons) + 1
    summaries: list[dict[str, Any]] = []
    completed = False
    processed = 0
    try:
        iterator = strategy._iter_timing_study_inputs(
            sources,
            daily_metric_codes=daily_codes,
            holding_metric_codes=holding_codes,
            horizons=horizons,
            domain_codes=(domain_code,),
            frequencies=(frequency,),
        )
        for actual_domain, actual_frequency, sleeve, daily_forward, study_specs in iterator:
            for metric_code, horizon, metric_scope, values in study_specs:
                signals, bucket_nav, monotonicity, summary = strategy.build_metric_timing_study(
                    values,
                    sleeve,
                    domain_code=actual_domain,
                    rebalance_frequency=actual_frequency,
                    metric_code=metric_code,
                    horizon=horizon,
                    metric_scope=metric_scope,
                )
                indicator_ic = strategy.build_timing_indicator_ic(
                    values,
                    daily_forward,
                    domain_code=actual_domain,
                    rebalance_frequency=actual_frequency,
                    metric_code=metric_code,
                    horizon=horizon,
                    metric_scope=metric_scope,
                )
                streams["signals"].append(signals)
                streams["bucket_nav"].append(bucket_nav)
                streams["monotonicity"].append(monotonicity)
                streams["indicator_ic"].append(indicator_ic)
                summaries.append(summary)
                processed += 1
                if processed % 10 == 0 or processed == expected:
                    print(
                        f"[timing-shard {domain_code}/{frequency}] {processed}/{expected} "
                        f"metric={metric_code} horizon={horizon}",
                        flush=True,
                    )
        completed = True
    finally:
        if completed:
            for stream in streams.values():
                stream.close()
        else:
            for stream in streams.values():
                if stream.writer is not None:
                    stream.writer.close()
                stream.tmp_path.unlink(missing_ok=True)

    summary = pd.DataFrame(summaries)
    summary["horizon"] = pd.array(summary["horizon"], dtype="Int64")
    if len(summary) != expected or summary["study_id"].nunique() != expected:
        raise AssertionError(
            f"shard 研究笛卡尔积异常: {domain_code}/{frequency} "
            f"rows={len(summary)} unique={summary['study_id'].nunique()} expected={expected}"
        )
    summary.to_parquet(output_dir / "summary.parquet", index=False)
    payload = {
        "domain": domain_code,
        "frequency": frequency,
        "study_count": len(summary),
        "row_counts": {
            name: int(pq.ParquetFile(output_dir / f"{name}.parquet").metadata.num_rows)
            for name in streams
        },
    }
    (output_dir / "shard.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return payload


def _merge_parquets_to_temp(paths: list[Path], output_path: Path) -> tuple[Path, int]:
    temp_path = output_path.with_suffix(output_path.suffix + ".parallel.tmp")
    temp_path.unlink(missing_ok=True)
    writer: pq.ParquetWriter | None = None
    rows = 0
    try:
        for path in paths:
            parquet = pq.ParquetFile(path)
            for row_group in range(parquet.metadata.num_row_groups):
                table = parquet.read_row_group(row_group)
                if writer is None:
                    writer = pq.ParquetWriter(
                        temp_path,
                        table.schema,
                        compression="zstd",
                        use_dictionary=True,
                    )
                writer.write_table(table, row_group_size=len(table))
                rows += len(table)
    finally:
        if writer is not None:
            writer.close()
    if writer is None:
        raise RuntimeError(f"并行 timing 合并源为空: {output_path.name}")
    return temp_path, rows


def build_momentum_timing_parallel(
    round_dir: str | Path,
    *,
    max_workers: int = 6,
) -> dict[str, Any]:
    """六分片并行计算，全部成功后再原子替换正式 timing 产物。"""
    strategy = _strategy_module()
    round_path = Path(round_dir).resolve()
    sources = _source_paths(round_path)
    missing = [str(path) for path in sources.values() if not path.exists()]
    if missing:
        raise FileNotFoundError(f"parallel timing 缺少源产物: {missing}")
    output_dir = round_path / "results" / "momentum_timing"
    output_dir.mkdir(parents=True, exist_ok=True)
    combinations = [
        (domain, frequency)
        for domain in strategy.TIMING_STUDY_DOMAIN_CODES
        for frequency in strategy.REBALANCE_FREQUENCIES
    ]
    workers = max(1, min(int(max_workers), len(combinations), os.cpu_count() or 1))

    with tempfile.TemporaryDirectory(
        prefix=".momentum_timing_shards_",
        dir=round_path / "results",
    ) as temporary:
        temporary_path = Path(temporary)
        futures = {}
        with ProcessPoolExecutor(max_workers=workers) as executor:
            for domain, frequency in combinations:
                shard_dir = temporary_path / f"{domain}__{frequency}"
                future = executor.submit(
                    _build_shard,
                    str(round_path),
                    str(shard_dir),
                    domain,
                    frequency,
                )
                futures[future] = (domain, frequency, shard_dir)
            for future in as_completed(futures):
                domain, frequency, _ = futures[future]
                payload = future.result()
                print(
                    f"[timing-parallel] shard complete {domain}/{frequency} "
                    f"studies={payload['study_count']}",
                    flush=True,
                )

        shard_dirs = [
            temporary_path / f"{domain}__{frequency}" for domain, frequency in combinations
        ]
        summaries = pd.concat(
            [pd.read_parquet(path / "summary.parquet") for path in shard_dirs],
            ignore_index=True,
        )
        daily_metric_count = sum(
            strategy.metrics.get(code).scope in {"daily_nav", "daily_holdings"}
            for code in strategy.metrics.keys()
        )
        horizon_count = len(
            strategy.parameter_sets.resolve(strategy.PARAMETER_SET_ID)["metric_horizons"]
        )
        expected_studies = len(combinations) * (
            daily_metric_count * horizon_count + horizon_count + 1
        )
        if len(summaries) != expected_studies or summaries["study_id"].nunique() != expected_studies:
            raise AssertionError(
                f"parallel timing 合并研究数异常: rows={len(summaries)} "
                f"unique={summaries['study_id'].nunique()} expected={expected_studies}"
            )

        pending: dict[str, tuple[Path, Path]] = {}
        row_counts: dict[str, int] = {}
        for name in ("signals", "bucket_nav", "monotonicity", "indicator_ic"):
            target = output_dir / f"{name}.parquet"
            temp_path, rows = _merge_parquets_to_temp(
                [path / f"{name}.parquet" for path in shard_dirs],
                target,
            )
            pending[name] = (temp_path, target)
            row_counts[name] = rows

        summary_target = output_dir / "summary.parquet"
        summary_temp = summary_target.with_suffix(summary_target.suffix + ".parallel.tmp")
        summaries.to_parquet(summary_temp, index=False)
        pending["summary"] = (summary_temp, summary_target)
        row_counts["summary"] = len(summaries)

        report_target = output_dir / "MOMENTUM_TIMING_REPORT.md"
        report_temp = report_target.with_suffix(report_target.suffix + ".parallel.tmp")
        strategy._write_momentum_timing_report(summaries, report_temp)

        manifest = {
            "schema_version": "1.4.0",
            "strategy_version": strategy.Strategy.version,
            "factor_pool_id": strategy.FACTOR_POOL_ID,
            "factor_count": len(strategy.FACTOR_POOL_CODES),
            "source_round": round_path.name,
            "domains": list(strategy.TIMING_STUDY_DOMAIN_CODES),
            "rebalance_frequencies": list(strategy.REBALANCE_FREQUENCIES),
            "lookback": "1_calendar_year_including_current",
            "percentile_method": "self_time_series_average_rank_pct",
            "signal_bins": list(strategy.TIMING_SIGNAL_BINS),
            "signal_labels": list(strategy.TIMING_SIGNAL_LABELS),
            "forward_return": "completed_next_execution_or_latest_mark_to_market_excess",
            "bucket_weighting": "equal_weight_all_valid_factors",
            "bucket_missing_policy": "independent_cash_zero_return",
            "monotonicity_sample": "complete_period_and_all_ten_buckets_active",
            "minimum_classification_periods": strategy.TIMING_MIN_CLASSIFICATION_PERIODS,
            "indicator_ic": strategy._timing_indicator_ic_manifest(),
            "execution_mode": f"domain_frequency_process_pool_{workers}",
            "expected_studies": expected_studies,
            "actual_studies": len(summaries),
            "source_sha256": {
                name: strategy._sha256_file(path) for name, path in sources.items()
            },
            "row_counts": row_counts,
            "classification_counts": {
                str(key): int(value)
                for key, value in summaries["classification"].value_counts().sort_index().items()
            },
            "result_start": (
                str(pd.to_datetime(summaries["first_exit_date"]).min().date())
                if summaries["first_exit_date"].notna().any()
                else None
            ),
            "result_end": (
                str(pd.to_datetime(summaries["last_exit_date"]).max().date())
                if summaries["last_exit_date"].notna().any()
                else None
            ),
        }
        manifest_target = output_dir / "manifest.json"
        manifest_temp = manifest_target.with_suffix(manifest_target.suffix + ".parallel.tmp")
        manifest_temp.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        for temp_path, target in pending.values():
            temp_path.replace(target)
        report_temp.replace(report_target)
        manifest_temp.replace(manifest_target)
        return manifest


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--round-dir", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=6)
    arguments = parser.parse_args()
    result = build_momentum_timing_parallel(arguments.round_dir, max_workers=arguments.workers)
    print(json.dumps(result, ensure_ascii=False, indent=2))
