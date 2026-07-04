"""handoff ops/<user> 个人算子携带 — F3 (pack 收集 + unpack 落位/冲突)。"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

REPO = Path(__file__).resolve().parents[2]
PACK = REPO / "agent/skills/handoff/handoff-pack/scripts/pack.py"
UNPACK = REPO / "agent/skills/handoff/handoff-unpack/scripts/unpack.py"

sys.path.insert(0, str(REPO))
from agent.skills.handoff.handoff import bundle_format as bf  # noqa: E402

MATRIX = "ricequant_cn_eq_stock_quote_1d_close"

OPS_TA = (
    '"""alice ta ops."""\n'
    "from ops.alice.base import safe_div\n\n\n"
    "def my_mom(close):\n"
    "    return safe_div(close.iloc[-1], close.iloc[0]) - 1.0\n"
)
OPS_BASE = "def safe_div(a, b):\n    return a / b\n"


@pytest.fixture
def sender_root(tmp_path: Path) -> Path:
    root = tmp_path / "sender"
    matrix_dir = root / ".data" / "matrix"
    matrix_dir.mkdir(parents=True)
    dates = pd.date_range("2024-01-02", periods=3, freq="B")
    idx = pd.MultiIndex.from_arrays([dates, dates], names=["ann_date", "biz_date"])
    pd.DataFrame({"000001.XSHE": [1.0, 2.0, 3.0]}, index=idx).to_parquet(
        matrix_dir / f"{MATRIX}.parquet"
    )
    (matrix_dir / f"{MATRIX}.md").write_text(f"# {MATRIX}\n", encoding="utf-8")

    # ops/<user> 个人算子 (含跨文件 import 闭包)
    ops_dir = root / "ops" / "alice"
    ops_dir.mkdir(parents=True)
    (root / "ops" / "__init__.py").write_text('"""ops ns."""\n', encoding="utf-8")
    (ops_dir / "__init__.py").write_text('"""alice ops."""\n', encoding="utf-8")
    (ops_dir / "ta.py").write_text(OPS_TA, encoding="utf-8")
    (ops_dir / "base.py").write_text(OPS_BASE, encoding="utf-8")

    target = root / "factor" / "alice" / "ops_factor"
    (target / "exploration").mkdir(parents=True)
    (target / "SPEC.md").write_text(f"依赖 `{MATRIX}`\n", encoding="utf-8")
    (target / "manifest.json").write_text(json.dumps({"factor_code": "OPS_RT"}), encoding="utf-8")
    (target / "exploration" / "factor.py").write_text(
        "from ops.alice.ta import my_mom\n# research factor using personal ops\n",
        encoding="utf-8",
    )
    return root


def _pack(sender_root: Path) -> Path:
    proc = subprocess.run(
        [sys.executable, str(PACK), "factor/alice/ops_factor",
         "--root", str(sender_root), "--data-mode", "bundle"],
        capture_output=True, text=True, cwd=str(REPO),
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout
    return sorted((sender_root / "tmp" / "handoff_out").glob("*.tar.gz"))[-1]


def _unpack(pkg: Path, receiver_root: Path, *extra: str) -> subprocess.CompletedProcess:
    (receiver_root / ".data" / "matrix").mkdir(parents=True, exist_ok=True)
    return subprocess.run(
        [sys.executable, str(UNPACK), str(pkg), "--root", str(receiver_root), *extra],
        capture_output=True, text=True, cwd=str(REPO),
    )


def test_pack_collects_ops_closure(sender_root: Path, tmp_path: Path):
    pkg = _pack(sender_root)
    import tarfile

    extract_dir = tmp_path / "peek"
    with tarfile.open(pkg) as tar:
        tar.extractall(extract_dir, filter="data")
    manifest = bf.load_manifest(extract_dir / bf.MANIFEST_NAME)
    paths = {m["path"] for m in manifest["ops_modules"]}
    assert "ops/alice/ta.py" in paths
    assert "ops/alice/base.py" in paths  # 跨文件闭包
    assert "ops/alice/__init__.py" in paths  # 命名空间
    for m in manifest["ops_modules"]:
        assert (extract_dir / m["path"]).exists()
        assert bf.sha256_file(extract_dir / m["path"]) == m["sha256"]


def test_unpack_places_ops_and_handles_conflict(sender_root: Path, tmp_path: Path):
    pkg = _pack(sender_root)

    # 场景 1: 干净接收侧 → 原命名空间落位
    receiver = tmp_path / "receiver_clean"
    proc = _unpack(pkg, receiver)
    assert proc.returncode == 0, proc.stderr + proc.stdout
    assert (receiver / "ops" / "alice" / "ta.py").read_text(encoding="utf-8") == OPS_TA
    assert (receiver / "ops" / "alice" / "base.py").exists()
    # 落位后 research factor.py 可解析 ops import (依赖已就位)
    assert (receiver / "factor" / "alice" / "ops_factor" / "exploration" / "factor.py").exists()

    # 场景 2: 接收侧已有同名不同内容 → 落 .incoming 不覆盖
    receiver2 = tmp_path / "receiver_conflict"
    local_ops = receiver2 / "ops" / "alice"
    local_ops.mkdir(parents=True)
    (local_ops / "ta.py").write_text("def my_mom(close):\n    return 0.0  # local ver\n",
                                     encoding="utf-8")
    proc2 = _unpack(pkg, receiver2)
    assert proc2.returncode == 0, proc2.stderr + proc2.stdout
    assert "local ver" in (local_ops / "ta.py").read_text(encoding="utf-8")  # 未覆盖
    assert (local_ops / "ta.py.incoming").read_text(encoding="utf-8") == OPS_TA
    # 无冲突文件正常落位
    assert (local_ops / "base.py").exists()

    # 场景 3: 重复解包 (research 已存在需 --force; ops 内容一致 → 幂等跳过不覆盖)
    proc3 = _unpack(pkg, receiver, "--force")
    assert proc3.returncode == 0, proc3.stderr + proc3.stdout
    assert (receiver / "ops" / "alice" / "ta.py").read_text(encoding="utf-8") == OPS_TA
    assert not (receiver / "ops" / "alice" / "ta.py.incoming").exists()
