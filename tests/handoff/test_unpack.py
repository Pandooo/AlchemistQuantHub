"""handoff-unpack 单测 (合成数据, bundle 模式端到端; contract 流走库, 见 DESIGN R-说明)。

覆盖: L0 篡改检测 / research 冲突 (停 + --force) / matrix 冲突三分支 (skip、停、--prefer) /
落位保持原作者命名空间 / UNPACK_REPORT 生成。
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pandas as pd
import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
PACK = REPO / "agent/skills/handoff/handoff-pack/scripts/pack.py"
UNPACK = REPO / "agent/skills/handoff/handoff-unpack/scripts/unpack.py"

sys.path.insert(0, str(REPO))
from agent.skills.handoff.handoff import bundle_format as bf  # noqa: E402

BASE_MATRIX = "ricequant_cn_eq_stock_quote_1d_close"
TEMP_MATRIX = "temp_alice_cn_eq_signal_1d_alpha"


def _make_matrix(path: Path, *, periods: int = 2) -> None:
    dates = pd.date_range("2024-01-02", periods=periods, freq="B")
    idx = pd.MultiIndex.from_arrays([dates, dates], names=["ann_date", "biz_date"])
    pd.DataFrame({"000001.XSHE": range(1, periods + 1)}, index=idx).to_parquet(path)
    path.with_suffix(".md").write_text(f"# {path.stem}\n", encoding="utf-8")


@pytest.fixture
def sender_root(tmp_path: Path) -> Path:
    root = tmp_path / "sender"
    matrix_dir = root / ".data" / "matrix"
    temp_dir = root / ".data" / "temp_matrix"
    matrix_dir.mkdir(parents=True)
    temp_dir.mkdir(parents=True)
    _make_matrix(matrix_dir / f"{BASE_MATRIX}.parquet")
    _make_matrix(temp_dir / f"{TEMP_MATRIX}.parquet")

    target = root / "factor" / "alice" / "demo_factor"
    (target / "exploration").mkdir(parents=True)
    (target / "SPEC.md").write_text(
        f"依赖 `{BASE_MATRIX}` 与 `{TEMP_MATRIX}`\n", encoding="utf-8"
    )
    (target / "manifest.json").write_text(json.dumps({"factor_code": "DEMO"}), encoding="utf-8")
    (target / "exploration" / "factor.py").write_text("# placeholder\n", encoding="utf-8")
    return root


@pytest.fixture
def package(sender_root: Path) -> Path:
    proc = subprocess.run(
        [sys.executable, str(PACK), "factor/alice/demo_factor",
         "--root", str(sender_root), "--data-mode", "bundle"],
        capture_output=True, text=True, cwd=str(REPO),
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout
    return sorted((sender_root / "tmp" / "handoff_out").glob("*.tar.gz"))[-1]


@pytest.fixture
def receiver_root(tmp_path: Path) -> Path:
    root = tmp_path / "receiver"
    (root / ".data" / "matrix").mkdir(parents=True)
    return root


def run_unpack(receiver_root: Path, package: Path, *extra: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(UNPACK), str(package), "--root", str(receiver_root), *extra],
        capture_output=True, text=True, cwd=str(REPO),
    )


def test_unpack_end_to_end(receiver_root: Path, package: Path):
    proc = run_unpack(receiver_root, package)
    assert proc.returncode == 0, proc.stderr + proc.stdout

    # 落位保持发送方原作者命名空间 (审定 §11-4)
    dest = receiver_root / "factor" / "alice" / "demo_factor"
    assert (dest / "SPEC.md").exists()
    assert (dest / "exploration" / "factor.py").exists()
    # matrix + .md 成对落位
    assert (receiver_root / ".data" / "matrix" / f"{BASE_MATRIX}.parquet").exists()
    assert (receiver_root / ".data" / "matrix" / f"{BASE_MATRIX}.md").exists()
    assert (receiver_root / ".data" / "temp_matrix" / f"{TEMP_MATRIX}.parquet").exists()
    # 验收单含 L0-L4
    report = (dest / "UNPACK_REPORT.md").read_text(encoding="utf-8")
    for gate in ("L0 包完整性", "L2 落位", "L3 dry-load", "L4 smoke"):
        assert gate in report, f"验收单缺 {gate}\n{report}"


def test_research_conflict_stops_then_force(receiver_root: Path, package: Path):
    assert run_unpack(receiver_root, package).returncode == 0
    proc = run_unpack(receiver_root, package)
    assert proc.returncode == 4  # 同名 research 停下待人审

    proc2 = run_unpack(receiver_root, package, "--force")
    assert proc2.returncode == 0, proc2.stderr + proc2.stdout
    baks = list((receiver_root / "factor" / "alice").glob("demo_factor.bak_*"))
    assert baks, "旧目录应备份为 .bak"


def test_matrix_conflict_three_branches(receiver_root: Path, package: Path):
    # 接收侧预置同名不同内容 matrix
    local = receiver_root / ".data" / "matrix" / f"{BASE_MATRIX}.parquet"
    _make_matrix(local, periods=5)
    local_sha = bf.sha256_file(local)

    proc = run_unpack(receiver_root, package)
    assert proc.returncode == 5  # 默认: 报告差异并停
    assert "同名不同内容" in proc.stdout

    proc_local = run_unpack(receiver_root, package, "--prefer", "local")
    assert proc_local.returncode == 0, proc_local.stderr + proc_local.stdout
    assert bf.sha256_file(local) == local_sha  # 本地保留

    shutil.rmtree(receiver_root / "factor")  # 清掉已落位 research, 避免 4 冲突
    proc_bundle = run_unpack(receiver_root, package, "--prefer", "bundle")
    assert proc_bundle.returncode == 0, proc_bundle.stderr + proc_bundle.stdout
    assert bf.sha256_file(local) != local_sha  # 包内覆盖
    assert list((receiver_root / ".data" / "matrix").glob(f"{BASE_MATRIX}.bak_*.parquet"))


def test_tampered_package_fails_l0(receiver_root: Path, package: Path, tmp_path: Path):
    # 解包 → 篡改 SPEC → 重打包 (manifest 不变) → L0 必须 FAIL
    work = tmp_path / "tamper"
    with tarfile.open(package) as tar:
        tar.extractall(work, filter="data")
    spec = work / "research" / "SPEC.md"
    spec.write_text(spec.read_text(encoding="utf-8") + "tampered\n", encoding="utf-8")
    bad_pkg = tmp_path / "bad.tar.gz"
    with tarfile.open(bad_pkg, "w:gz") as tar:
        for f in sorted(work.rglob("*")):
            if f.is_file():
                tar.add(f, arcname=f.relative_to(work).as_posix())

    proc = run_unpack(receiver_root, bad_pkg)
    assert proc.returncode == 2
    assert "校验和不一致" in proc.stdout
    # L0 失败时不应有任何落位
    assert not (receiver_root / "factor").exists()


def test_missing_contracts_file_fails(receiver_root: Path, package: Path, tmp_path: Path):
    # manifest 声明 contract 依赖但包内缺 contracts yaml → 退出码 6
    work = tmp_path / "noc"
    with tarfile.open(package) as tar:
        tar.extractall(work, filter="data")
    manifest = json.loads((work / bf.MANIFEST_NAME).read_text(encoding="utf-8"))
    manifest["matrix_deps"][0]["delivery"] = "contract"
    manifest["matrix_deps"][0]["contract_id"] = "fake"
    # 同步修剪 files 清单中该 parquet (delivery 改 contract 后包内无对应文件也合法)
    (work / bf.MANIFEST_NAME).write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    bad_pkg = tmp_path / "noc.tar.gz"
    with tarfile.open(bad_pkg, "w:gz") as tar:
        for f in sorted(work.rglob("*")):
            if f.is_file():
                tar.add(f, arcname=f.relative_to(work).as_posix())

    proc = run_unpack(receiver_root, bad_pkg)
    assert proc.returncode == 6
    assert "matrix_contracts.yaml" in proc.stdout
