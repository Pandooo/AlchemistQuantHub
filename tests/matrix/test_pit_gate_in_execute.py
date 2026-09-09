"""落盘前的 PIT 拦截 — 坏 frame 必须在 execute_matrix 里被挡住, 不能写进 .data/matrix。"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from quant_core.matrix.base import BaseMatrix
from quant_core.matrix.execute import MatrixBuildContext, execute_matrix
from quant_core.matrix.pit_contract import PIT_INDEX, PITContractError


def _ctx(tmp_path: Path) -> MatrixBuildContext:
    return MatrixBuildContext(matrix_root=tmp_path / "matrix", project_root=tmp_path)


def _good_frame():
    ann = pd.date_range("2024-01-01", periods=3)
    idx = pd.MultiIndex.from_arrays([ann, ann], names=list(PIT_INDEX))
    return pd.DataFrame({"000001": [1.0, 2.0, 3.0]}, index=idx)


class _Base(BaseMatrix):
    source = "test"
    author = "test"
    matrix_source = "synthetic"
    transform_desc = "test"


class LongTableMatrix(_Base):
    """典型错误: DuckDB 查出长表直接返回, 忘了 to_pit()。"""
    matrix_name = "test_long_table"

    def build(self, ctx):
        return pd.DataFrame({"d": pd.date_range("2024-01-01", periods=2),
                             "s": ["000001", "000002"], "v": [1.0, 2.0]})


class SingleIndexMatrix(_Base):
    matrix_name = "test_single_index"

    def build(self, ctx):
        return pd.DataFrame({"000001": [1.0, 2.0]},
                            index=pd.date_range("2024-01-01", periods=2, name="ann_date"))


class FutureLeakMatrix(_Base):
    """公告日早于报告期 = 未来信息。"""
    matrix_name = "test_future_leak"

    def build(self, ctx):
        idx = pd.MultiIndex.from_arrays(
            [pd.to_datetime(["2024-01-01"]), pd.to_datetime(["2024-06-30"])],
            names=list(PIT_INDEX))
        return pd.DataFrame({"000001": [1.0]}, index=idx)


class OptedOutMatrix(_Base):
    """显式关掉严格校验的存量类 —— 不该被拦。"""
    matrix_name = "test_opted_out"
    pit_strict = False

    def build(self, ctx):
        return pd.DataFrame({"a": [1, 2]})


@pytest.mark.parametrize(("cls", "msg"), [
    (LongTableMatrix, "2 层 MultiIndex"),
    (SingleIndexMatrix, "2 层 MultiIndex"),
    (FutureLeakMatrix, "ann_date < biz_date"),
])
def test_坏帧被拦在落盘之前(cls, msg, tmp_path):
    with pytest.raises(PITContractError, match=msg):
        execute_matrix(cls, ctx=_ctx(tmp_path))
    assert not (tmp_path / "matrix" / cls.matrix_name).exists(), "被拦住就不该留下任何产物"


def test_关掉严格校验的类不被拦(tmp_path):
    # 不该抛 PITContractError; 后续 builder 可能因别的原因失败, 那不是本测试关心的
    try:
        execute_matrix(OptedOutMatrix, ctx=_ctx(tmp_path))
    except PITContractError:
        pytest.fail("pit_strict=False 时不应触发 PIT 校验")
    except Exception:
        pass


def test_合法帧能通过校验(tmp_path):
    class GoodMatrix(_Base):
        matrix_name = "test_good"

        def build(self, ctx):
            return _good_frame()

    try:
        execute_matrix(GoodMatrix, ctx=_ctx(tmp_path))
    except PITContractError as e:
        pytest.fail(f"合法 PIT frame 不该被拦: {e}")
    except Exception:
        pass
