"""pack → unpack 端到端 roundtrip: 落位文件集与发送侧逐字节一致。"""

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

    target = root / "factor" / "alice" / "rt_factor"
    (target / "exploration").mkdir(parents=True)
    (target / "rounds" / "r1").mkdir(parents=True)
    (target / "SPEC.md").write_text(f"依赖 `{MATRIX}`\n", encoding="utf-8")
    (target / "manifest.json").write_text(json.dumps({"factor_code": "RT"}), encoding="utf-8")
    (target / "exploration" / "factor.py").write_text("# rt factor\n", encoding="utf-8")
    (target / "rounds" / "r1" / "BACKTEST_REPORT.md").write_text("# r1\n", encoding="utf-8")

    # result 域 research 产物 (--include-result)
    result_dir = bf.result_research_dir(root, "factor", "alice", "rt_factor")
    result_dir.mkdir(parents=True)
    (result_dir / "meta.md").write_text("# score meta\n", encoding="utf-8")
    return root


def test_roundtrip_byte_identical(sender_root: Path, tmp_path: Path):
    proc = subprocess.run(
        [sys.executable, str(PACK), "factor/alice/rt_factor",
         "--root", str(sender_root), "--data-mode", "bundle", "--include-result"],
        capture_output=True, text=True, cwd=str(REPO),
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout
    pkg = sorted((sender_root / "tmp" / "handoff_out").glob("*.tar.gz"))[-1]

    receiver_root = tmp_path / "receiver"
    (receiver_root / ".data" / "matrix").mkdir(parents=True)
    proc2 = subprocess.run(
        [sys.executable, str(UNPACK), str(pkg), "--root", str(receiver_root)],
        capture_output=True, text=True, cwd=str(REPO),
    )
    assert proc2.returncode == 0, proc2.stderr + proc2.stdout

    src_dir = sender_root / "factor" / "alice" / "rt_factor"
    dst_dir = receiver_root / "factor" / "alice" / "rt_factor"
    # 对比口径 = 包内镜像规则 (pack 过程 import factor.py 产生的 __pycache__ 不在交付集内)
    compared = 0
    for src in bf.iter_research_files(src_dir):
        rel = src.relative_to(src_dir)
        dst = dst_dir / rel
        assert dst.exists(), f"接收侧缺 {rel}"
        assert bf.sha256_file(src) == bf.sha256_file(dst), f"内容不一致: {rel}"
        compared += 1
    assert compared >= 4  # SPEC/manifest/factor.py/r1 报告

    # matrix 逐字节一致
    src_pq = sender_root / ".data" / "matrix" / f"{MATRIX}.parquet"
    dst_pq = receiver_root / ".data" / "matrix" / f"{MATRIX}.parquet"
    assert bf.sha256_file(src_pq) == bf.sha256_file(dst_pq)

    # result 域落位
    dst_result = bf.result_research_dir(receiver_root, "factor", "alice", "rt_factor")
    assert (dst_result / "meta.md").exists()

    # 接收侧再次 dry-load (双 index PIT 语义保留)
    df = pd.read_parquet(dst_pq)
    assert list(df.index.names) == ["ann_date", "biz_date"]
