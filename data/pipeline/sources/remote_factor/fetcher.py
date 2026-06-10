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
