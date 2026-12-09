"""smoke — 最小可执行冒烟测试 (quant_core / 合成因子执行 / StateIndex / artifacts 路由自检)。"""
from __future__ import annotations

import argparse
import shutil

from AQH.workspace import ROOT, VENV_PY, _bad, _ok, _run

_SMOKE_PY = r"""
import numpy as np
import pandas as pd
import quant_core
from quant_core.factor import BaseFactor, Dependency
from quant_core.state_index import query

dates = pd.date_range("2025-01-02", periods=5, freq="B")
syms = ["000001.SZ", "000002.SZ", "600000.SH"]
panel = pd.DataFrame(
    np.arange(15, dtype=float).reshape(5, 3),
    index=dates,
    columns=syms,
)

class _SmokeFactor(BaseFactor):
    factor_code = "_SMOKE_DEMO"
    dependencies = (Dependency("close"),)
    def calc(self, data):
        return data["close"].pct_change().iloc[-1]

res = _SmokeFactor().calc({"close": panel})
assert res.shape == (3,) and res.notna().all(), f"unexpected smoke factor output: {res}"
summary = query.summary() if hasattr(query, "summary") else None
print(f"quant_core={quant_core.__version__} factor_shape={res.shape} state_ok={summary is not None}")
"""


def cmd_smoke(args: argparse.Namespace) -> int:
    print("🔥 aqh smoke — 核心底座与产物路由冒烟测试")
    failures = 0

    r = _run([str(VENV_PY), "-c", _SMOKE_PY], capture_output=True, text=True)
    if r.returncode == 0:
        _ok(f"quant_core + 合成因子 + StateIndex ({r.stdout.strip()})")
    else:
        _bad(f"quant_core 冒烟失败: {(r.stderr or r.stdout).strip()[:200]}")
        failures += 1

    router_js = ROOT / "artifacts" / "server.mjs"
    node_bin = shutil.which("node")
    if router_js.exists() and node_bin:
        r2 = _run([node_bin, str(router_js), "--check"], capture_output=True, text=True)
        if r2.returncode == 0:
            head = (r2.stdout.strip().splitlines() or ["OK"])[0].lstrip("✓ ").strip()
            _ok(f"artifacts 路由注册表 ({head})")
        else:
            _bad(f"artifacts 路由自检失败: {(r2.stderr or r2.stdout).strip()[:160]}")
            failures += 1
    else:
        print("  → 跳过 artifacts 路由检查 (未检测到 node 或 artifacts/server.mjs)")

    print("✅ smoke 通过" if failures == 0 else f"❌ smoke 失败 ({failures} 项)")
    return 0 if failures == 0 else 1
