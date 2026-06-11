"""quant_core.factor.analysis_store — cell 命名编解码与 canonical 网格单测."""

import pytest

from quant_core.factor.analysis_store import (
    AnalysisCell,
    CANONICAL_FORWARDS,
    CANONICAL_GROUPS,
    CANONICAL_TYPES,
    CANONICAL_UNIVERSES,
    canonical_grid,
    decode_cell,
    encode_cell,
    factor_cell_dir,
    is_cell_name,
)


def test_canonical_grid_size_and_uniqueness():
    grid = canonical_grid()
    expected = (
        len(CANONICAL_UNIVERSES) * len(CANONICAL_TYPES) * len(CANONICAL_FORWARDS) * len(CANONICAL_GROUPS)
    )
    assert len(grid) == expected == 36
    assert len({c.name for c in grid}) == expected


def test_encode_decode_roundtrip():
    for cell in canonical_grid():
        decoded = decode_cell(cell.name)
        assert encode_cell(decoded) == cell.name
        assert decoded["universe"] == cell.universe
        assert int(decoded["forward"]) == cell.forward
        assert int(decoded["groups"]) == cell.groups


def test_encode_key_order_canonicalization():
    a = encode_cell({"groups": 10, "universe": "all_market", "forward": 5, "type": "raw"})
    b = encode_cell({"universe": "all_market", "type": "raw", "forward": 5, "groups": 10})
    assert a == b == "universe-all_market__type-raw__forward-5__groups-10"


def test_encode_future_keys_sorted_after_known():
    name = encode_cell({"universe": "csi800", "type": "raw", "forward": 10, "groups": 20, "lag": 2})
    assert name == "universe-csi800__type-raw__forward-10__groups-20__lag-2"
    assert decode_cell(name)["lag"] == "2"


def test_single_underscore_value_safe():
    # all_market 含单下划线, 与 '__' kv 分隔符不冲突
    params = decode_cell("universe-all_market__type-raw__forward-5__groups-10")
    assert params["universe"] == "all_market"


def test_reserved_separator_rejected():
    with pytest.raises(ValueError):
        encode_cell({"universe": "a__b", "forward": 5})
    with pytest.raises(ValueError):
        encode_cell({"universe": "a/b", "forward": 5})


def test_is_cell_name():
    assert is_cell_name("universe-hs300__type-neutralized__forward-20__groups-10")
    assert not is_cell_name("all_market")          # 旧嵌套布局目录
    assert not is_cell_name("rebalance_10d")       # 旧 cell 目录
    assert not is_cell_name("analysis_10d_20g")    # legacy 布局


def test_factor_cell_dir_layout():
    cell = AnalysisCell(universe="hs300", type="raw", forward=5, groups=10)
    path = factor_cell_dir("Growth", "EPS_ACCELERATION", cell)
    assert path.parts[-3:] == ("growth", "eps_acceleration", cell.name)
