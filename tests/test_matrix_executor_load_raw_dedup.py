"""回归: MatrixBuildExecutor._load_raw 截断 unique_key 去重防塌缩。

平台 bug (2026-06-17 修复): `build --from-registry` 走 _load_raw 时, 用 raw_registry
的 unique_key 去重。该 key 沿用 A 股口径 `secu_code`, 但期货等 matrix 实际按
`underlying_symbol` 分维, 且 loader.select_columns 只保留 [date, symbol, field] —— raw 中
没有 `secu_code` 列。原实现 `keys = [k for k in unique_key if k in df.columns]` 把缺失列
静默过滤, 残键退化成 `[date]` 单键, `drop_duplicates(subset=[date])` 把 symbol 维度塌缩
成每个截面日期仅 1 行。修复: 截断键 (含缺失列) 不去重, 交由 form handler 按
(date, symbol) grain 去重。
"""

import warnings

import pandas as pd

from quant_core.data.matrix.executor import MatrixBuildExecutor, supports_custom_build


def _write_raw(tmp_path, *, cache_dir: str, df: pd.DataFrame) -> None:
    dataset_dir = tmp_path / ".data" / "raw" / cache_dir
    dataset_dir.mkdir(parents=True, exist_ok=True)
    df.to_parquet(dataset_dir / "all.parquet")


def _executor(tmp_path) -> MatrixBuildExecutor:
    registry_path = tmp_path / "matrix_registry.yaml"
    registry_path.write_text(
        "contracts: []\n"
        "default:\n"
        "  status: blocked_contract_missing\n"
        "  action: blocked_ask_user\n",
        encoding="utf-8",
    )
    return MatrixBuildExecutor(
        matrix_root=str(tmp_path / ".data" / "matrix"),
        project_root=str(tmp_path),
        registry_path=registry_path,
    )


def test_custom_builder_whitelist_retired_and_classes_resolvable() -> None:
    """2026-07-02 收束: custom 白名单清空 (恒 False), 原白名单 matrix 全部 class 可解析。"""
    from quant_core.matrix import resolve_matrix_class

    assert not supports_custom_build("ricequant_split_event_stream")
    assert not supports_custom_build("ricequant_buy_back_event_stream")
    assert not supports_custom_build("ricequant_industry_change_matrix")
    for name in (
        "ricequant_cn_eq_stock_split_event",
        "ricequant_cn_eq_stock_buy_back_event",
        "ricequant_cn_eq_stock_industry_change_industry_code",
    ):
        assert resolve_matrix_class(name) is not None, name


def test_load_raw_truncated_unique_key_preserves_symbol_dimension(tmp_path):
    # 期货风格 raw: 仅 underlying_symbol (无 secu_code), 3 个品种 × 4 个交易日。
    dates = pd.to_datetime(["2020-01-02", "2020-01-03", "2020-01-06", "2020-01-07"])
    rows = []
    for sym in ("IF", "IC", "IH"):
        for i, d in enumerate(dates):
            rows.append({"date": d, "underlying_symbol": sym, "close": 100.0 + i})
    _write_raw(tmp_path, cache_dir="futtest", df=pd.DataFrame(rows))

    build_spec = {
        "raw_cache_dir": "futtest",
        "date_col": "date",
        # raw_registry 沿用 A 股口径; secu_code 在期货 raw 中不存在 → 触发截断。
        "unique_key": ["secu_code", "date"],
        "loader": {"select_columns": ["date", "underlying_symbol", "close"]},
    }

    ex = _executor(tmp_path)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        out = ex._load_raw(build_spec=build_spec, start=None, require_files=True)

    # symbol 维度必须完整保留, 不得塌缩成每个日期 1 行。
    assert out["underlying_symbol"].nunique() == 3
    assert len(out) == len(dates) * 3
    assert len(out) != out["date"].nunique()  # 未塌缩

    # 必须有显式告警提示 unique_key 与 symbol_col 不一致。
    msgs = [str(w.message) for w in caught if "_load_raw" in str(w.message)]
    assert msgs, "截断 unique_key 时应发出告警"
    assert "secu_code" in msgs[0]


def test_load_raw_full_unique_key_still_dedupes(tmp_path):
    # 对照: unique_key 全部命中时, 真重复行仍被去掉 (keep=last)。
    df = pd.DataFrame(
        {
            "date": pd.to_datetime(["2020-01-02", "2020-01-02", "2020-01-03"]),
            "underlying_symbol": ["IF", "IF", "IF"],
            "close": [100.0, 101.0, 102.0],
        }
    )
    _write_raw(tmp_path, cache_dir="futtest2", df=df)

    build_spec = {
        "raw_cache_dir": "futtest2",
        "date_col": "date",
        "unique_key": ["underlying_symbol", "date"],
        "loader": {"select_columns": ["date", "underlying_symbol", "close"]},
    }

    ex = _executor(tmp_path)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        out = ex._load_raw(build_spec=build_spec, start=None, require_files=True)

    # (IF, 2020-01-02) 重复行去重到 1 行, 保留 last (close=101.0)。
    assert len(out) == 2
    jan2 = out[out["date"] == pd.Timestamp("2020-01-02")]
    assert len(jan2) == 1
    assert jan2["close"].iloc[0] == 101.0
