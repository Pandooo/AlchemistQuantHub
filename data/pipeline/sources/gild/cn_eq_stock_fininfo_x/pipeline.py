"""
gild_cn_eq_stock_fininfo_x Pipeline

依赖拓扑（自动分层 + 同层并行）：
  Layer 0 (独立, 并行 max_workers 个): MRQ → Q / TTM / H / MRQ_YOY (仅 bs)
  Layer 1 (依赖 Layer 0): Q_YOY / TTM_YOY / H_YOY / MRQ_YOY (is, cf)

最大并行度: 3 statements (is/cf/bs) × 3 transforms (Q/TTM/H) = 9; 默认 max_workers=6.
"""

from __future__ import annotations

import logging
import uuid
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import yaml

from .transformer import GildFininfoXTransformer, CACHE_ROOT
from .storage import GildFininfoXStorage

logger = logging.getLogger(__name__)


def _load_config() -> dict[str, Any]:
    cfg_path = Path(__file__).parent / "config.yaml"
    return yaml.safe_load(cfg_path.read_text(encoding="utf-8"))


def _dataset_worker(
    dataset: str,
    years: list[int] | None,
    force: bool,
) -> tuple[str, int, str | None]:
    """子进程工作函数: 独立创建 Pipeline 跑一个 dataset 的所有年份.

    返回 (dataset_name, saved_rows, error_message_or_None).
    独立 Pipeline 实例避免跨进程 pickle 问题.
    """
    try:
        pipeline = GildFininfoXPipeline()
        saved = pipeline._run_dataset(dataset, years=years, force=force)
        return (dataset, saved, None)
    except Exception as e:  # 不让子进程异常终止整个 pool
        import traceback
        return (dataset, 0, f"{type(e).__name__}: {e}\n{traceback.format_exc()}")


class GildFininfoXPipeline:

    source_name = "gild_cn_eq_stock_fininfo_x"

    def __init__(self) -> None:
        self.cfg = _load_config()
        self.transformer = GildFininfoXTransformer(config=self.cfg)
        self.storage = GildFininfoXStorage(config=self.cfg)
        self.datasets_cfg: dict[str, Any] = self.cfg.get("datasets", {})

    def run(
        self,
        task_id: str | None = None,
        datasets: list[str] | None = None,
        years: list[int] | None = None,
        force: bool = False,
        max_workers: int = 6,
    ) -> dict[str, Any]:
        task_id = task_id or str(uuid.uuid4())[:8]
        logger.info(f"[{self.source_name}] Pipeline 开始 task_id={task_id} max_workers={max_workers}")

        self.transformer.check_all_upstream()

        enabled_datasets = self._resolve_run_order(datasets)
        layers = self._resolve_layers(enabled_datasets)
        logger.info(f"依赖分层 (共 {len(layers)} 层):")
        for i, layer in enumerate(layers):
            logger.info(f"  Layer {i}: {layer}")

        total_saved = 0
        completed: set[str] = set()

        for layer_idx, layer in enumerate(layers):
            # 层内预检前置依赖 (应已在上层完成, 但检查 on-disk 状态以允许 resume)
            runnable: list[str] = []
            for d in layer:
                deps = self.datasets_cfg[d].get("depends_on", [])
                unmet = [dep for dep in deps if dep not in completed and not self._dep_files_exist(dep)]
                if unmet:
                    logger.error(f"跳过 {d}: 前置 {unmet} 未完成")
                    continue
                runnable.append(d)

            if not runnable:
                continue

            # 并行执行 runnable
            workers = max(1, min(max_workers, len(runnable)))
            logger.info(f"Layer {layer_idx}: 并发 {workers} worker 处理 {len(runnable)} 个 dataset")

            if workers == 1:
                # 单 worker 退化为串行 (便于调试)
                for d in runnable:
                    _, saved, err = _dataset_worker(d, years, force)
                    if err:
                        logger.error(f"{d} 失败: {err.splitlines()[0]}")
                    else:
                        total_saved += saved
                        completed.add(d)
            else:
                with ProcessPoolExecutor(max_workers=workers) as ex:
                    futs = {ex.submit(_dataset_worker, d, years, force): d for d in runnable}
                    for fut in as_completed(futs):
                        d = futs[fut]
                        _, saved, err = fut.result()
                        if err:
                            logger.error(f"{d} 失败: {err.splitlines()[0]}")
                        else:
                            total_saved += saved
                            completed.add(d)
                            logger.info(f"  ✓ {d}: +{saved} 行")

        logger.info(
            f"[{self.source_name}] Pipeline 完成 task_id={task_id} "
            f"total_saved={total_saved} 完成 {len(completed)}/{len(enabled_datasets)}"
        )
        return {"task_id": task_id, "records_saved": total_saved}

    def _resolve_layers(self, ordered_datasets: list[str]) -> list[list[str]]:
        """把拓扑排序的 dataset 列表按依赖深度分层, 同层可并行."""
        depth: dict[str, int] = {}
        for d in ordered_datasets:
            deps = self.datasets_cfg[d].get("depends_on", [])
            relevant = [dep for dep in deps if dep in ordered_datasets]
            depth[d] = (max(depth[dep] for dep in relevant) + 1) if relevant else 0

        max_depth = max(depth.values()) if depth else 0
        return [[d for d in ordered_datasets if depth[d] == lvl] for lvl in range(max_depth + 1)]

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

    def _resolve_run_order(self, datasets_filter: list[str] | None) -> list[str]:
        all_enabled = [
            d for d, cfg in self.datasets_cfg.items()
            if cfg.get("enabled", True)
        ]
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
                relevant_deps = [dep for dep in deps if dep in all_enabled]
                if all(dep in ordered for dep in relevant_deps):
                    ordered.append(d)
                    remaining.remove(d)
                    progress = True
            if not progress:
                ordered.extend(remaining)
                break

        return ordered
