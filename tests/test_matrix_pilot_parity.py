"""P1 pilot 真实 parity: class-base 产物 vs 既有构建路径 (同一 raw, 逐字节)。

数据/状态库就位才跑, 否则 skip (CI 无数据池时不失败)。隔离数据漂移: 对比"旧构建
路径 vs 新 class"在同一当前 raw 上的输出, 而非对比已陈旧的 .data/matrix 产物。
"""
from pathlib import Path

import pandas as pd
import pytest

PROJECT = Path(__file__).resolve().parents[1]
RAW = PROJECT / ".data" / "raw" / "ricequant"


@pytest.fixture(autouse=True)
def _no_sync(monkeypatch):
    monkeypatch.setattr("quant_core.data.matrix.builder.post_matrix_operation", lambda *a, **k: None)
    monkeypatch.setattr("quant_core.data.matrix.executor.post_matrix_operation", lambda *a, **k: None)


def _load_pilot_classes(rel):
    from quant_core.matrix import load_matrix_classes

    return {c.matrix_name: c for c in load_matrix_classes(PROJECT / rel)}


@pytest.mark.skipif(
    not (RAW / "cn_cs_dividend").exists() or not (RAW / "cn_cs_buy_back").exists(),
    reason="ricequant 事件流 raw 数据池不在本机",
)
@pytest.mark.parametrize(
    "matrix_name",
    [
        "ricequant_cn_eq_stock_dividend_event",
        "ricequant_cn_eq_stock_split_event",
        "ricequant_cn_eq_stock_buy_back_event",
    ],
)
def test_event_stream_class_build_smoke(tmp_path, matrix_name):
    """事件流 class 构建自洽冒烟 (原 vs 旧脚本 parity 已在迁移期逐字节验证,
    旧脚本 build_event_stream_matrices.py 于 2026-07-02 管线收束时删除)。"""
    from quant_core.matrix import MatrixRunner, resolve_matrix_class

    cls = resolve_matrix_class(matrix_name)
    assert cls is not None, f"{matrix_name} class 不可解析"
    new_root = tmp_path / "new" / ".data" / "matrix"
    new_root.mkdir(parents=True)
    MatrixRunner(matrix_root=new_root, project_root=PROJECT).run(cls)
    new_df = pd.read_parquet(new_root / f"{matrix_name}.parquet")
    assert len(new_df) > 1000  # 事件长表非空且规模合理
    md_text = (new_root / f"{matrix_name}.md").read_text(encoding="utf-8")
    assert "## 1. 来源信息" in md_text and "## 4. 数据替代方向" in md_text
    assert "raw_state" in md_text


def _registry_available():
    try:
        from quant_core.data.matrix.executor import MatrixBuildRegistry

        MatrixBuildRegistry(project_root=str(PROJECT)).match("ricequant_cn_eq_stock_quote_1d_close")
        return True
    except Exception:  # noqa: BLE001
        return False


@pytest.mark.skipif(
    not (RAW / "cn_cs_quote_1d").exists() or not _registry_available(),
    reason="ricequant quote raw / matrix_contract 状态库不在本机",
)
def test_raw_direct_code_parity(tmp_path):
    """raw_direct 声明式 class vs registry _build_raw_full, 同一当前 raw → 逐字节一致。"""
    from quant_core.data.matrix.executor import MatrixBuildExecutor, MatrixBuildRegistry
    from quant_core.matrix import MatrixRunner, load_matrix_classes

    name = "ricequant_cn_eq_stock_quote_1d_close"
    classes = {c.matrix_name: c for c in load_matrix_classes(PROJECT / "matrix/ricequant/cn_eq_stock_quote_1d.py")}

    class_root = tmp_path / "cls" / ".data" / "matrix"
    class_root.mkdir(parents=True)
    contract_root = tmp_path / "con" / ".data" / "matrix"
    contract_root.mkdir(parents=True)

    MatrixRunner(matrix_root=class_root, project_root=PROJECT).run(classes[name])

    bspec = MatrixBuildRegistry(project_root=str(PROJECT)).match(name).build_spec
    MatrixBuildExecutor(matrix_root=contract_root, project_root=PROJECT)._build_raw_full(
        name, bspec, seen=set(), contract_id="parity"
    )

    a = pd.read_parquet(class_root / f"{name}.parquet")
    b = pd.read_parquet(contract_root / f"{name}.parquet")
    pd.testing.assert_frame_equal(a, b, check_like=False)
