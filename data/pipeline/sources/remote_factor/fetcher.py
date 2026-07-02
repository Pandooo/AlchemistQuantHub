"""远程三方因子拉取 (纯 raw 职责)。

将远程因子值拉取到 AQH raw 层:
  1. 从远程 MySQL 拉取 wide DataFrame (date × stock)
  2. 写入 .data/raw/remote_factor/<broker>/<factor>/score.parquet

matrix 构建 (2026-07-02 起) 不在本模块: remote_* matrix 由 matrix/derived/remote_<broker>.py
的 BaseMatrix 类构建 (executor class-first 分派), raw 更新后经 data-pipeline-update 血缘刷新。
"""

from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd

from data.pipeline.sources.remote_factor.client import RemoteFactorClient

logger = logging.getLogger(__name__)


def _get_data_root() -> Path:
    try:
        from quant_core.runtime import paths
        return Path(paths.get_data_root())
    except Exception:
        return Path(__file__).resolve().parents[4] / ".data"


def fetch_to_raw(
    broker: str,
    factor_code: str,
    start: str = "20100101",
    end: str = "20261231",
    overwrite: bool = False,
) -> Path:
    """拉取因子值到 raw 层。返回 raw parquet 路径。"""
    data_root = _get_data_root()
    raw_dir = data_root / "raw" / "remote_factor" / broker / factor_code.lower()
    raw_dir.mkdir(parents=True, exist_ok=True)
    raw_path = raw_dir / "score.parquet"

    if raw_path.exists() and not overwrite:
        logger.info("Raw 已存在: %s, 跳过 (overwrite=False)", raw_path)
        return raw_path

    with RemoteFactorClient(broker) as client:
        wide = client.fetch_factor(factor_code, start=start, end=end)

    if wide.empty:
        raise ValueError(f"因子 {broker}.{factor_code} 在 [{start}, {end}] 无数据")

    wide.to_parquet(raw_path)
    logger.info("Raw 写入: %s (%d dates × %d stocks)", raw_path, *wide.shape)
    return raw_path


def fetch_to_raw_incremental(
    broker: str,
    factor_code: str,
    *,
    lookback_days: int = 5,
    end: str | None = None,
) -> tuple[Path, int]:
    """增量拉取: 从现有 raw 末日期回看 lookback_days 起拉新数据, append 去重写回。

    回看窗口用于幂等 + 吸收远端对最近几日的修订 (keep='last' 新值覆盖)。
    raw 不存在时退化为全量 (start=20250101, 与既有 seed 口径一致)。
    返回 (raw_path, 新增行数)。
    """
    data_root = _get_data_root()
    raw_dir = data_root / "raw" / "remote_factor" / broker / factor_code.lower()
    raw_dir.mkdir(parents=True, exist_ok=True)
    raw_path = raw_dir / "score.parquet"
    safe_end = end or pd.Timestamp.today().strftime("%Y%m%d")

    if not raw_path.exists():
        return fetch_to_raw(broker, factor_code, start="20250101", end=safe_end, overwrite=False), -1

    old = pd.read_parquet(raw_path)
    old.index = old.index.astype(str)
    last = pd.Timestamp(str(old.index.max()))
    start = (last - pd.Timedelta(days=lookback_days)).strftime("%Y%m%d")

    with RemoteFactorClient(broker) as client:
        new = client.fetch_factor(factor_code, start=start, end=safe_end)

    if new.empty:
        logger.info("%s.%s 增量区间无数据 (start=%s)", broker, factor_code, start)
        return raw_path, 0

    new.index = new.index.astype(str)
    merged = pd.concat([old, new])
    merged = merged[~merged.index.duplicated(keep="last")].sort_index()
    added = len(merged) - len(old)
    merged.to_parquet(raw_path)
    logger.info("%s.%s 增量 +%d 行 → %s (末日期 %s)", broker, factor_code, added, raw_path, merged.index.max())
    return raw_path, added


def refresh_standard_seeds(
    brokers: list[str] | None = None,
    *,
    lookback_days: int = 5,
    end: str | None = None,
    run_backtest: bool = False,
) -> dict:
    """批量刷新 REMOTE_* 标准因子的外部 score seed (增量拉取 → seed 替换 → StateIndex 同步)。

    标准链路 (与 standard 包 external_score_policy.refresh 语义一致):
      1. fetch_to_raw_incremental: 远端库增量 → .data/raw/remote_factor/<broker>/<factor>/score.parquet
      2. FactorStandardPipeline.seed_factor_from_score(force=True): raw 整文件替换 result score
         (历史 = 本地 raw 既有内容, 仅尾部追加 + lookback 窗内修订, 无代际重写)

    brokers=None 刷全部五家。返回每因子状态 dict, 供维护链/cron 汇总。
    """
    from data.pipeline.sources.factor_standard.pipeline import FactorStandardPipeline

    pipeline = FactorStandardPipeline()
    entries = pipeline.list_factors()
    targets = []
    for e in entries:
        code = e["factor_code"]
        if not code.startswith("REMOTE_"):
            continue
        if str(e.get("lifecycle_state") or "").lower() in {"withdrawn", "retracted", "retired"}:
            continue  # 已退役 (如上游交付永久停更), 不再拉取
        parts = code.split("_", 2)  # REMOTE / <BROKER> / <FACTOR...>
        if len(parts) < 3:
            continue
        broker, factor = parts[1].lower(), parts[2].lower()
        if brokers and broker not in brokers:
            continue
        targets.append((code, broker, factor))

    results = {"done": [], "no_new": [], "failed": {}}
    for code, broker, factor in targets:
        try:
            # 每因子拉取超时兜底 (FZ SDK 无 socket 超时, 曾卡死 40min 阻塞整批)。
            # 不用 with: shutdown(wait=False) 避免退出时等卡死线程 (线程泄漏可接受,
            # 超时即跳过该因子, 整批不被单点拖死)。
            from concurrent.futures import ThreadPoolExecutor
            from concurrent.futures import TimeoutError as _Timeout
            _pool = ThreadPoolExecutor(max_workers=1)
            _fut = _pool.submit(fetch_to_raw_incremental, broker, factor, lookback_days=lookback_days, end=end)
            try:
                raw_path, added = _fut.result(timeout=300)
            except _Timeout:
                results["failed"][code] = "fetch timeout (300s) — 远端无响应, 跳过"
                continue
            finally:
                _pool.shutdown(wait=False, cancel_futures=True)
            if added == 0:
                results["no_new"].append(code)
                continue
            r = pipeline.seed_factor_from_score(
                code,
                source_score=raw_path,
                source_label=f"remote_factor:{broker}:{factor} (incremental refresh)",
                force=True,
                update_after=False,
                run_backtest=run_backtest,
            )
            if r.get("status") in ("done", "seeded"):
                results["done"].append(code)
            else:
                results["failed"][code] = f"{r.get('status')}: {str(r.get('error') or '')[:80]}"
        except Exception as e:  # noqa: BLE001
            results["failed"][code] = f"{type(e).__name__}: {str(e)[:80]}"
    return results
