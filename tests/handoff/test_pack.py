"""handoff-pack 单测 (合成数据, registry 用文件加载路径, 不碰状态库)。

覆盖: hybrid 分流 / auto_ready 缺失自动降级 / custom-builder 契约 (无 build 节)
contract 交付与 synthetic 白名单外降级 / strategy 确认门 / manifest schema / 校验和 /
rounds 过滤 / temp_matrix 强制 bundle。
"""

from __future__ import annotations

import json
import subprocess
import sys
import tarfile
import textwrap
from pathlib import Path

import pandas as pd
import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
PACK = REPO / "agent/skills/handoff/handoff-pack/scripts/pack.py"

sys.path.insert(0, str(REPO))
from agent.skills.handoff.handoff import bundle_format as bf  # noqa: E402
from agent.skills.handoff.handoff import contract_subset as cs  # noqa: E402

BASE_MATRIX = "ricequant_cn_eq_stock_quote_1d_close"
NO_CONTRACT_MATRIX = "gild_cn_eq_stock_industry_zx1_code"
TEMP_MATRIX = "temp_alice_cn_eq_signal_1d_alpha"
# custom builder 路径 (契约无 build 节): 白名单内 → contract 交付; 白名单外 → 降级 bundle
CUSTOM_MATRIX = "ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member"
EVENT_STREAM_MATRIX = "ricequant_cn_eq_stock_buy_back_event"
UNSUPPORTED_CUSTOM_MATRIX = "ricequant_cn_eq_stock_unsupported_event"


def load_pack_module():
    import importlib.util

    spec = importlib.util.spec_from_file_location("handoff_pack", PACK)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["handoff_pack"] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def synth_root(tmp_path: Path) -> Path:
    """合成项目根: matrix×2 + temp_matrix×1 + factor research 目录 + contract registry。"""
    matrix_dir = tmp_path / ".data" / "matrix"
    temp_dir = tmp_path / ".data" / "temp_matrix"
    matrix_dir.mkdir(parents=True)
    temp_dir.mkdir(parents=True)
    idx = pd.MultiIndex.from_tuples(
        [(pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-02")),
         (pd.Timestamp("2024-12-31"), pd.Timestamp("2024-12-31"))],
        names=["ann_date", "biz_date"],
    )
    df = pd.DataFrame({"000001.XSHE": [1.0, 2.0]}, index=idx)
    for d, name in ((matrix_dir, BASE_MATRIX), (matrix_dir, NO_CONTRACT_MATRIX), (temp_dir, TEMP_MATRIX)):
        df.to_parquet(d / f"{name}.parquet")
        (d / f"{name}.md").write_text(f"# {name}\n", encoding="utf-8")

    target = tmp_path / "factor" / "alice" / "demo_factor"
    (target / "exploration").mkdir(parents=True)
    (target / "rounds" / "r1" / "results").mkdir(parents=True)
    (target / "SPEC.md").write_text(
        f"依赖 `{BASE_MATRIX}` 与 `{NO_CONTRACT_MATRIX}` 与 `{TEMP_MATRIX}`\n", encoding="utf-8"
    )
    (target / "manifest.json").write_text(json.dumps({"factor_code": "DEMO"}), encoding="utf-8")
    (target / "exploration" / "factor.py").write_text("# placeholder, 无 BaseFactor\n", encoding="utf-8")
    (target / "exploration" / "heavy.parquet").write_bytes(b"x" * 32)  # 应被排除
    (target / "rounds" / "r1" / "BACKTEST_REPORT.md").write_text("# report\n", encoding="utf-8")
    (target / "rounds" / "r1" / "results" / "score.parquet").write_bytes(b"y" * 32)  # 默认排除

    # contract registry (文件加载路径): BASE_MATRIX 标准 build 节契约 +
    # 两份无 build 节的 custom builder 契约 (白名单内/外, 镜像状态库真实形态)
    registry_file = tmp_path / "registry.yaml"
    registry_file.write_text(yaml.safe_dump({
        "contracts": [
            {
                "id": BASE_MATRIX,
                "status": "auto_ready",
                "matrix_class": "raw_direct",
                "matrix_regex": [BASE_MATRIX],
                "build": {"form": "OTV", "fields_spec": {}, "md_meta": {}},
            },
            {
                "id": "builtin_universe_membership",  # executor CUSTOM_BUILDER_CONTRACTS 白名单内
                "status": "auto_ready",
                "matrix_class": "raw_state",
                "matrix_regex": [r"^ricequant_cn_eq_stock_universe_1d_index_[0-9]{6}_[a-z0-9]+_member$"],
            },
            {
                "id": "ricequant_buy_back_event_stream",  # executor event-stream builder 白名单内
                "status": "auto_ready",
                "matrix_class": "raw_state",
                "matrix_regex": [r"^ricequant_cn_eq_stock_buy_back_event$"],
            },
            {
                "id": "synthetic_owner_event_stream",  # synthetic 白名单外: 保留降级覆盖
                "status": "auto_ready",
                "matrix_class": "raw_state",
                "matrix_regex": [r"^ricequant_cn_eq_stock_unsupported_event$"],
            },
        ],
    }, allow_unicode=True), encoding="utf-8")
    return tmp_path


def run_pack(synth_root: Path, *extra_args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(PACK), "factor/alice/demo_factor",
         "--root", str(synth_root), *extra_args],
        capture_output=True, text=True, cwd=str(REPO),
    )


def _extract(synth_root: Path, dest: Path) -> tuple[Path, dict]:
    pkgs = sorted((synth_root / "tmp" / "handoff_out").glob("*.tar.gz"))
    assert pkgs, "未生成包"
    with tarfile.open(pkgs[-1]) as tar:
        tar.extractall(dest, filter="data")
    manifest = bf.load_manifest(dest / bf.MANIFEST_NAME)
    return pkgs[-1], manifest


class TestHybridFlow:
    def test_classify_hybrid_contract_and_downgrade(self, synth_root: Path):
        mod = load_pack_module()
        deps = [
            {"name": BASE_MATRIX, "layer": "matrix", "path": f".data/matrix/{BASE_MATRIX}.parquet",
             "sources": ["spec"], "window": 1, "size_mb": 0.1},
            {"name": NO_CONTRACT_MATRIX, "layer": "matrix", "path": f".data/matrix/{NO_CONTRACT_MATRIX}.parquet",
             "sources": ["spec"], "window": 1, "size_mb": 0.1},
            {"name": TEMP_MATRIX, "layer": "temp_matrix", "path": f".data/temp_matrix/{TEMP_MATRIX}.parquet",
             "sources": ["spec"], "window": 1, "size_mb": 0.1},
        ]
        registry = cs.load_registry(synth_root / "registry.yaml", project_root=synth_root)
        out, contracts, warnings = mod.classify_deliveries(
            deps, data_mode="hybrid", registry_loader=lambda: registry
        )
        by_name = {d["name"]: d for d in out}
        assert by_name[BASE_MATRIX]["delivery"] == "contract"
        assert by_name[BASE_MATRIX]["contract_id"] == BASE_MATRIX
        # 无契约 → 自动降级 bundle + 原因
        assert by_name[NO_CONTRACT_MATRIX]["delivery"] == "bundle"
        assert by_name[NO_CONTRACT_MATRIX]["downgraded_reason"]
        # temp matrix 一律 bundle
        assert by_name[TEMP_MATRIX]["delivery"] == "bundle"
        assert [c["id"] for c in contracts] == [BASE_MATRIX]
        assert any(NO_CONTRACT_MATRIX in w for w in warnings)

    def test_classify_custom_builder_contract_delivery(self, synth_root: Path):
        """无 build 节的 custom builder 契约: 白名单内走 contract 交付, 白名单外降级 bundle。"""
        mod = load_pack_module()
        deps = [
            {"name": CUSTOM_MATRIX, "layer": "matrix",
             "path": f".data/matrix/{CUSTOM_MATRIX}.parquet",
             "sources": ["factor_class"], "window": 1, "size_mb": 0.1},
            {"name": EVENT_STREAM_MATRIX, "layer": "matrix",
             "path": f".data/matrix/{EVENT_STREAM_MATRIX}.parquet",
             "sources": ["factor_class"], "window": 1, "size_mb": 0.1},
            {"name": UNSUPPORTED_CUSTOM_MATRIX, "layer": "matrix",
             "path": f".data/matrix/{UNSUPPORTED_CUSTOM_MATRIX}.parquet",
             "sources": ["factor_class"], "window": 1, "size_mb": 0.1},
        ]
        registry = cs.load_registry(synth_root / "registry.yaml", project_root=synth_root)
        out, contracts, warnings = mod.classify_deliveries(
            deps, data_mode="hybrid", registry_loader=lambda: registry
        )
        by_name = {d["name"]: d for d in out}
        # 白名单内 (builtin_universe_membership): 不再因 build_spec=None 被降级
        assert by_name[CUSTOM_MATRIX]["delivery"] == "contract"
        assert by_name[CUSTOM_MATRIX]["contract_id"] == "builtin_universe_membership"
        assert by_name[CUSTOM_MATRIX]["downgraded_reason"] is None
        assert by_name[EVENT_STREAM_MATRIX]["delivery"] == "contract"
        assert by_name[EVENT_STREAM_MATRIX]["contract_id"] == "ricequant_buy_back_event_stream"
        assert by_name[EVENT_STREAM_MATRIX]["downgraded_reason"] is None
        assert [c["id"] for c in contracts] == [
            "builtin_universe_membership",
            "ricequant_buy_back_event_stream",
        ]
        # synthetic 白名单外: 必须降级
        assert by_name[UNSUPPORTED_CUSTOM_MATRIX]["delivery"] == "bundle"
        assert "blocked_custom_builder" in by_name[UNSUPPORTED_CUSTOM_MATRIX]["downgraded_reason"]
        assert any(UNSUPPORTED_CUSTOM_MATRIX in w for w in warnings)


def test_pack_bundle_mode_end_to_end(synth_root: Path, tmp_path: Path):
    """--data-mode bundle 不碰契约库, 适合子进程端到端。"""
    proc = run_pack(synth_root, "--data-mode", "bundle")
    assert proc.returncode == 0, proc.stderr + proc.stdout

    dest = tmp_path / "unpacked"
    pkg, manifest = _extract(synth_root, dest)

    assert manifest["target_type"] == "factor"
    assert manifest["author"] == "alice"
    assert manifest["research_relpath"] == "factor/alice/demo_factor"
    assert manifest["pack_options"]["data_mode"] == "bundle"

    deps = {d["name"]: d for d in manifest["matrix_deps"]}
    assert set(deps) == {BASE_MATRIX, NO_CONTRACT_MATRIX, TEMP_MATRIX}
    assert all(d["delivery"] == "bundle" for d in deps.values())
    assert deps[BASE_MATRIX]["date_range"] == ["2024-01-02", "2024-12-31"]

    # research 镜像: SPEC/manifest/factor.py 在, 重产物不在
    assert (dest / "research" / "SPEC.md").exists()
    assert (dest / "research" / "exploration" / "factor.py").exists()
    assert not (dest / "research" / "exploration" / "heavy.parquet").exists()
    # rounds 默认只带 md
    assert (dest / "research" / "rounds" / "r1" / "BACKTEST_REPORT.md").exists()
    assert not (dest / "research" / "rounds" / "r1" / "results" / "score.parquet").exists()
    # data 层 parquet + md 成对
    assert (dest / "data" / "matrix" / f"{BASE_MATRIX}.parquet").exists()
    assert (dest / "data" / "matrix" / f"{BASE_MATRIX}.md").exists()
    assert (dest / "data" / "temp_matrix" / f"{TEMP_MATRIX}.parquet").exists()
    # L0 校验和全部一致
    assert bf.verify_checksums(dest, manifest) == []


def test_pack_include_rounds(synth_root: Path, tmp_path: Path):
    proc = run_pack(synth_root, "--data-mode", "bundle", "--include-rounds")
    assert proc.returncode == 0, proc.stderr + proc.stdout
    dest = tmp_path / "unpacked"
    _extract(synth_root, dest)
    assert (dest / "research" / "rounds" / "r1" / "results" / "score.parquet").exists()


def test_strategy_gate_blocks_without_confirm(synth_root: Path):
    target = synth_root / "strategy" / "alice" / "active" / "demo_strat"
    target.mkdir(parents=True)
    (target / "SPEC.md").write_text(f"依赖 `{BASE_MATRIX}`\n", encoding="utf-8")
    (target / "strategy.py").write_text("# strategy\n", encoding="utf-8")

    proc = subprocess.run(
        [sys.executable, str(PACK), "strategy/alice/active/demo_strat",
         "--root", str(synth_root), "--data-mode", "bundle"],
        capture_output=True, text=True, cwd=str(REPO),
    )
    assert proc.returncode == 3
    assert "GATE" in proc.stdout

    proc2 = subprocess.run(
        [sys.executable, str(PACK), "strategy/alice/active/demo_strat",
         "--root", str(synth_root), "--data-mode", "bundle", "--deps-confirmed"],
        capture_output=True, text=True, cwd=str(REPO),
    )
    assert proc2.returncode == 0, proc2.stderr + proc2.stdout
