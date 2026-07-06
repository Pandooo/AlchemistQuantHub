import sys
import types

from quant_core.strategy.rqalpha_runner import _reset_rqalpha_api_dispatch_cache


class _DummyClosure:
    pass


class _CallableWithNonTupleClosure:
    __closure__ = _DummyClosure()

    def __call__(self):
        return None


def test_reset_rqalpha_dispatch_cache_skips_non_function_closure(monkeypatch):
    fake_rqalpha = types.ModuleType("rqalpha")
    fake_apis = types.ModuleType("rqalpha.apis")
    fake_apis.rqdatac_like = _CallableWithNonTupleClosure()
    fake_rqalpha.apis = fake_apis

    monkeypatch.setitem(sys.modules, "rqalpha", fake_rqalpha)
    monkeypatch.setitem(sys.modules, "rqalpha.apis", fake_apis)

    assert _reset_rqalpha_api_dispatch_cache() == 0
