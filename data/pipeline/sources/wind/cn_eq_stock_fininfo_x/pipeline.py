"""
wind_cn_eq_stock_fininfo_x Pipeline — 并行执行版本

依赖拓扑（按层级并行）：
  Level 0 (并行): Q, TTM, H, MRQ_YOY — 均仅依赖 MRQ
  Level 1 (并行): Q_YOY, TTM_YOY, H_YOY — 依赖 Level 0 产出

三张报表 (IS/CF/BS) 之间无依赖，跨报表的同层数据集也可并行。
"""

from __future__ import annotations

import logging
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import yaml

from .transformer import WindFininfoXTransformer, CACHE_ROOT
from .storage import WindFininfoXStorage

logger = logging.getLogger(__name__)


def _load_config() -> dict[str, Any]:
    cfg_path = Path(__file__).parent / "config.yaml"
    return yaml.safe_load(cfg_path.read_text(encoding="utf-8"))


class WindFininfoXPipeline:

    source_name = "wind_cn_eq_stock_fininfo_x"

    def __init__(self) -> None:
        self.cfg = _load_config()
        self.transformer = WindFininfoXTransformer(config=self.cfg)
        self.storage = WindFininfoXStorage(config=self.cfg)
        self.datasets_cfg: dict[str, Any] = self.cfg.get("datasets", {})
        self.max_workers: int = self.cfg.get("parallel", {}).get("max_workers", 6)

    def run(
        self,
        task_id: str | None = None,
        datasets: list[str] | None = None,
        years: list[int] | None = None,
        force: bool = False,
    ) -> dict[str, Any]:
        task_id = task_id or str(uuid.uuid4())[:8]
        logger.info(f"[{self.source_name}] Pipeline 开始 task_id={task_id}")

        self.transformer.check_all_upstream()

        enabled_datasets = self._filter_enabled(datasets)
        levels = self._resolve_run_levels(enabled_datasets)

        total_saved = 0
        completed: set[str] = set()

        for level_idx, level_datasets in enumerate(levels):
            level_label = f"Level {level_idx}"
            logger.info(
                f"[{level_label}] 并行执行 {len(level_datasets)} 个数据集: "
                f"{[d for d in level_datasets]}"
            )

            # 检查前置依赖是否满足
            runnable = []
            for dataset in level_datasets:
                ds_cfg = self.datasets_cfg[dataset]
                unmet = [
                    d for d in ds_cfg.get("depends_on", [])
                    if d not in completed and not self._dep_files_exist(d)
                ]
                if unmet:
                    logger.error(
                        f"跳过 {dataset}：前置 dataset {unmet} 未完成且缓存不存在"
                    )
                else:
                    runnable.append(dataset)

            if not runnable:
                continue

            # 并行执行同层所有数据集
            workers = min(self.max_workers, len(runnable))
            with ThreadPoolExecutor(max_workers=workers) as executor:
                futures = {
                    executor.submit(self._run_dataset, ds, years, force): ds
                    for ds in runnable
                }
                for future in as_completed(futures):
                    ds = futures[future]
                    try:
                        saved = future.result()
                        total_saved += saved
                        completed.add(ds)
                        logger.info(f"  {ds}: 完成 ({saved} 个文件)")
                    except Exception as e:
                        logger.error(f"  {ds}: 失败 — {e}", exc_info=True)

        logger.info(
            f"[{self.source_name}] Pipeline 完成 task_id={task_id} "
            f"total_saved={total_saved}"
        )
        return {"task_id": task_id, "records_saved": total_saved}

    def _run_dataset(self, dataset: str, years: list[int] | None, force: bool) -> int:
        to_process = self.transformer.plan_years(dataset, force=force, years_filter=years)
        if not to_process:
            logger.info(f"{dataset}: 全部数据已是最新，跳过")
            return 0

        logger.info(
            f"{dataset}: 需处理 {len(to_process)} 个年份: "
            f"{to_process[:5]}{'...' if len(to_process) > 5 else ''}"
        )

        total = 0
        for year in to_process:
            if not self.transformer.check_upstream(dataset, year):
                logger.warning(f"{dataset}/{year}: 上游文件不存在，跳过")
                continue
            try:
                records = self.transformer.transform(dataset, year)
                if records:
                    saved = self.storage.save(records)
                    total += saved
            except Exception as e:
                logger.error(f"{dataset}/{year} 计算失败: {e}", exc_info=True)

        return total

    def _dep_files_exist(self, dep_dataset: str) -> bool:
        ds_cfg = self.datasets_cfg.get(dep_dataset, {})
        if not ds_cfg:
            return False
        stmt = ds_cfg.get("statement", "is")
        out_freq = ds_cfg.get("output_frequency", "")
        cache_dir = CACHE_ROOT / stmt / out_freq
        return cache_dir.exists() and any(cache_dir.glob("*.parquet"))

    def _filter_enabled(self, datasets_filter: list[str] | None) -> list[str]:
        all_enabled = [
            d for d, cfg in self.datasets_cfg.items()
            if cfg.get("enabled", True)
        ]
        if datasets_filter:
            all_enabled = [d for d in all_enabled if d in datasets_filter]
        return all_enabled

    def _resolve_run_levels(self, datasets: list[str]) -> list[list[str]]:
        """将数据集按依赖层级分组，同层可并行执行。

        Level 0: 无依赖或依赖不在本次运行范围内的数据集
        Level 1: 依赖 Level 0 的数据集
        Level N: 依赖 Level N-1 的数据集
        """
        levels: list[list[str]] = []
        placed: set[str] = set()
        remaining = list(datasets)

        for _ in range(len(remaining) + 1):
            if not remaining:
                break

            current_level = []
            for d in list(remaining):
                deps = self.datasets_cfg[d].get("depends_on", [])
                relevant_deps = [dep for dep in deps if dep in datasets]
                if all(dep in placed for dep in relevant_deps):
                    current_level.append(d)

            if not current_level:
                # 防止死循环（循环依赖）
                current_level = list(remaining)

            levels.append(current_level)
            placed.update(current_level)
            remaining = [d for d in remaining if d not in placed]

        return levels
