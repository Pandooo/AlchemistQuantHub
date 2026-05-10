"""gild_cn_eq_stock_fininfo_wind Pipeline — 基于原 fininfo_x pipeline 修改路径。

依赖拓扑:
  gild MRQ ─rename→ wind MRQ ─┬─→ Q   ─→ Q_YOY
                               ├─→ TTM ─→ TTM_YOY
                               └─→ MRQ_YOY
"""
from __future__ import annotations

import logging
import uuid
from pathlib import Path
from typing import Any

import yaml

from .transformer import GildFininfoWindTransformer, CACHE_ROOT, GILD_MRQ_ROOT
from .storage import GildFininfoWindStorage

logger = logging.getLogger(__name__)


def _load_config() -> dict[str, Any]:
    cfg_path = Path(__file__).parent / "config.yaml"
    return yaml.safe_load(cfg_path.read_text(encoding="utf-8"))


class GildFininfoWindPipeline:

    source_name = "gild_cn_eq_stock_fininfo_wind"

    def __init__(self) -> None:
        self.cfg = _load_config()
        self.transformer = GildFininfoWindTransformer(config=self.cfg)
        self.storage = GildFininfoWindStorage(config=self.cfg)
        self.datasets_cfg: dict[str, Any] = self.cfg.get("datasets", {})

    def run(self, task_id: str | None = None, datasets: list[str] | None = None,
            years: list[int] | None = None, force: bool = False) -> dict[str, Any]:
        task_id = task_id or str(uuid.uuid4())[:8]
        logger.info(f"[{self.source_name}] Pipeline 开始 task_id={task_id}")

        self.transformer.check_all_upstream()

        enabled_datasets = self._resolve_run_order(datasets)
        total_saved = 0
        completed: set[str] = set()

        for dataset in enabled_datasets:
            ds_cfg = self.datasets_cfg[dataset]
            unmet = [d for d in ds_cfg.get("depends_on", [])
                     if d not in completed and not self._dep_files_exist(d)]
            if unmet:
                logger.error(f"跳过 {dataset}: 前置 {unmet} 未完成且缓存不存在")
                continue

            saved = self._run_dataset(dataset, years=years, force=force)
            total_saved += saved
            completed.add(dataset)

        logger.info(f"[{self.source_name}] Pipeline 完成 task_id={task_id} "
                    f"total_saved={total_saved}")
        return {"task_id": task_id, "records_saved": total_saved}

    def _run_dataset(self, dataset: str, years: list[int] | None, force: bool) -> int:
        to_process = self.transformer.plan_years(dataset, force=force, years_filter=years)
        if not to_process:
            logger.info(f"{dataset}: 全部数据已是最新, 跳过")
            return 0

        logger.info(f"{dataset}: 需处理 {len(to_process)} 年: "
                    f"{to_process[:5]}{'...' if len(to_process) > 5 else ''}")

        total = 0
        for year in to_process:
            if not self.transformer.check_upstream(dataset, year):
                logger.warning(f"{dataset}/{year}: 上游不存在, 跳过")
                continue
            try:
                records = self.transformer.transform(dataset, year)
                if records:
                    saved = self.storage.save(records)
                    total += saved
            except Exception as e:
                logger.error(f"{dataset}/{year} 失败: {e}", exc_info=True)

        return total

    def _dep_files_exist(self, dep_dataset: str) -> bool:
        ds_cfg = self.datasets_cfg.get(dep_dataset, {})
        if not ds_cfg:
            return False
        stmt = ds_cfg.get("statement", "is")
        out_freq = ds_cfg.get("output_frequency", "")
        cache_dir = CACHE_ROOT / stmt / out_freq
        return cache_dir.exists() and any(cache_dir.glob("*.parquet"))

    def _resolve_run_order(self, datasets_filter: list[str] | None) -> list[str]:
        all_enabled = [d for d, cfg in self.datasets_cfg.items()
                       if cfg.get("enabled", True)]
        if datasets_filter:
            all_enabled = [d for d in all_enabled if d in datasets_filter]

        ordered: list[str] = []
        remaining = list(all_enabled)
        for _ in range(len(remaining) + 1):
            if not remaining:
                break
            progress = False
            for d in list(remaining):
                deps = self.datasets_cfg[d].get("depends_on", [])
                relevant = [dep for dep in deps if dep in all_enabled]
                if all(dep in ordered for dep in relevant):
                    ordered.append(d)
                    remaining.remove(d)
                    progress = True
            if not progress:
                ordered.extend(remaining)
                break
        return ordered
