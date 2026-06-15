"""远程三方因子拉取 + matrix 写入。

将远程因子值拉取到 AQH 数据层:
  1. 从远程 MySQL 拉取 wide DataFrame (date × stock)
  2. 写入 .data/raw/remote_factor/<broker>/<factor>/score.parquet
  3. 构建 matrix parquet + .md (MultiIndex(ann_date, biz_date))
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


def build_matrix(
    broker: str,
    factor_code: str,
    raw_path: Path | None = None,
    overwrite: bool = False,
) -> Path:
    """从 raw 构建 matrix (MultiIndex(ann_date, biz_date))。返回 matrix parquet 路径。"""
    data_root = _get_data_root()
    matrix_name = f"remote_{broker}_{factor_code.lower()}"
    matrix_path = data_root / "matrix" / f"{matrix_name}.parquet"

    if matrix_path.exists() and not overwrite:
        logger.info("Matrix 已存在: %s, 跳过", matrix_path)
        return matrix_path

    if raw_path is None:
        raw_path = data_root / "raw" / "remote_factor" / broker / factor_code.lower() / "score.parquet"
    if not raw_path.exists():
        raise FileNotFoundError(f"Raw 不存在: {raw_path}")

    wide = pd.read_parquet(raw_path)
    wide.index = wide.index.astype(str)

    mi = pd.MultiIndex.from_arrays(
        [wide.index, wide.index],
        names=["ann_date", "biz_date"],
    )
    wide.index = mi

    matrix_path.parent.mkdir(parents=True, exist_ok=True)
    wide.to_parquet(matrix_path)
    logger.info("Matrix 写入: %s (%d dates × %d stocks)", matrix_path, *wide.shape)

    _write_matrix_md(matrix_name, broker, factor_code, wide, data_root)
    return matrix_path


def _write_matrix_md(
    matrix_name: str,
    broker: str,
    factor_code: str,
    wide: pd.DataFrame,
    data_root: Path,
) -> None:
    """写 matrix 的 .md 元数据文档 (4 节强制)。"""
    md_path = data_root / "matrix" / f"{matrix_name}.md"
    dates = wide.index.get_level_values("ann_date")
    n_stocks = wide.shape[1]

    broker_names = {"gf": "广发证券", "zxjt": "中信建投", "hy": "华源证券", "df": "东方证券", "fz": "方正证券"}
    broker_cn = broker_names.get(broker, broker)

    content = f"""---
matrix_name: {matrix_name}
source: remote_factor/{broker}
category: third_party_score
frequency: D
market: cn
asset: eq_stock
---

> 上游: [[remote_factor/{broker}/{factor_code.lower()}/README|raw 数据]]

## 1. 概要

| 属性 | 值 |
|------|-----|
| 名称 | `{matrix_name}` |
| 数据源 | {broker_cn} 远程因子池 |
| 因子代码 | `{factor_code}` |
| 频率 | 日频 |
| 分区 | 无 (单文件) |
| Index | `MultiIndex(ann_date, biz_date)` (ann==biz, 因子无公告延迟) |

## 2. 字段

| 列 | 类型 | 说明 |
|-----|------|------|
| `<stock_code>` | float64 | 股票 Wind 代码作列名, 值为因子值 |

## 3. 时间覆盖

| 指标 | 值 |
|------|-----|
| 起始日期 | {dates.min()} |
| 结束日期 | {dates.max()} |
| 交易日数 | {len(dates)} |
| 股票数 | {n_stocks} |

## 4. 使用限制

- 第三方预计算因子值, origin=`third_party_score`
- ann_date == biz_date (无公告延迟, 因子值当日可用)
- 股票代码为 Wind 格式 (XXXXXX.SZ/SH)
"""
    md_path.write_text(content, encoding="utf-8")
    logger.info("Matrix .md 写入: %s", md_path)


def fetch_and_build(
    broker: str,
    factor_code: str,
    start: str = "20100101",
    end: str = "20261231",
    overwrite: bool = False,
) -> Path:
    """一步完成: 拉取 → raw → matrix。返回 matrix 路径。"""
    raw_path = fetch_to_raw(broker, factor_code, start=start, end=end, overwrite=overwrite)
    return build_matrix(broker, factor_code, raw_path=raw_path, overwrite=overwrite)


def batch_fetch_and_build(
    broker: str,
    factor_codes: list[str],
    start: str = "20100101",
    end: str = "20261231",
    overwrite: bool = False,
) -> dict[str, Path]:
    """批量拉取多个因子。"""
    results = {}
    for fc in factor_codes:
        try:
            path = fetch_and_build(broker, fc, start=start, end=end, overwrite=overwrite)
            results[fc] = path
            logger.info("✅ %s.%s → %s", broker, fc, path)
        except Exception as e:
            logger.error("❌ %s.%s 失败: %s", broker, fc, e)
            results[fc] = None
    return results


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
            from concurrent.futures import ThreadPoolExecutor, TimeoutError as _Timeout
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
