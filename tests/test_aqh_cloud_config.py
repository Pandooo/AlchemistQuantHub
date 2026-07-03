"""test_aqh_cloud_config — 云端配置三重门单测 (sha256 / schema_version / min_cli_version)
+ project_config 读取与 secrets_overlay 仅 pool 生效。

全部走 tmp_path fixture 云盘, 不碰真实云盘/数据池。
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from AQH import __version__  # noqa: E402
from AQH.init.cloud_config import (  # noqa: E402
    fetch_init_config,
    fetch_project_config,
    load_verified_yaml,
    sha256_bytes,
    validate_cloud_root,
)
from AQH.init.context import InitContext, InitError  # noqa: E402
from AQH.init.state import InitState  # noqa: E402
from AQH.init.steps import _run_settings  # noqa: E402


# ---------------------------------------------------------------- fixture 工具

def _write_with_sidecar(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    path.with_name(path.name + ".sha256").write_text(digest + "\n", encoding="utf-8")


def _init_cfg(**overrides) -> dict:
    cfg = {
        "schema_version": 1,
        "min_cli_version": "0.1.0",
        "team": "alchemist-test",
        "defaults": {"profile": "workstation"},
        "data_pool": {"remote": "/pool", "core_matrix": []},
        "mounts": [],
        "profiles": {
            "workstation": {"state_db_url": "", "settings_overlay": {}},
            "pool": {
                "state_db_url": "postgresql+psycopg://pool-host/aqh_state",
                "data_root": "/srv/aqh/.data",
                "settings_overlay": {},
            },
        },
        "project_config": {"path": "config/project_config.yaml"},
        "machines": {},
    }
    cfg.update(overrides)
    return cfg


def _cloud(tmp_path: Path, init_cfg: dict, project_cfg: dict) -> Path:
    cloud = tmp_path / "cloud"
    _write_with_sidecar(cloud / "aqh" / "bootstrap" / "init_config.yaml", init_cfg)
    _write_with_sidecar(cloud / "aqh" / "config" / "project_config.yaml", project_cfg)
    return cloud


def _project_cfg(**overrides) -> dict:
    cfg = {"schema_version": 1, "settings_overlay": {}, "secrets_overlay": {}}
    cfg.update(overrides)
    return cfg


# ---------------------------------------------------------------- sha256 门

def test_sha256_ok(tmp_path):
    cloud = _cloud(tmp_path, _init_cfg(), _project_cfg())
    data, digest = fetch_init_config(cloud, __version__)
    assert data["team"] == "alchemist-test"
    path = cloud / "aqh" / "bootstrap" / "init_config.yaml"
    assert digest == sha256_bytes(path.read_bytes())


def test_sha256_tampered_rejected(tmp_path):
    cloud = _cloud(tmp_path, _init_cfg(), _project_cfg())
    path = cloud / "aqh" / "bootstrap" / "init_config.yaml"
    path.write_text(path.read_text(encoding="utf-8") + "\ntampered: true\n", encoding="utf-8")
    with pytest.raises(InitError, match="sha256"):
        fetch_init_config(cloud, __version__)


def test_sha256_sidecar_missing_rejected(tmp_path):
    cloud = _cloud(tmp_path, _init_cfg(), _project_cfg())
    (cloud / "aqh" / "bootstrap" / "init_config.yaml.sha256").unlink()
    with pytest.raises(InitError, match="sidecar"):
        fetch_init_config(cloud, __version__)


def test_sha256_sidecar_two_field_format_ok(tmp_path):
    """允许 shasum 默认的 'digest  filename' 两段式。"""
    cloud = _cloud(tmp_path, _init_cfg(), _project_cfg())
    path = cloud / "aqh" / "bootstrap" / "init_config.yaml"
    digest = sha256_bytes(path.read_bytes())
    path.with_name(path.name + ".sha256").write_text(f"{digest}  init_config.yaml\n", encoding="utf-8")
    data, got = load_verified_yaml(path)
    assert got == digest and data["schema_version"] == 1


def test_config_file_missing_rejected(tmp_path):
    with pytest.raises(InitError, match="不存在"):
        fetch_init_config(tmp_path / "nonexistent_cloud", __version__)


# ---------------------------------------------------------------- schema / 版本门

def test_schema_version_mismatch_rejected(tmp_path):
    cloud = _cloud(tmp_path, _init_cfg(schema_version=2), _project_cfg())
    with pytest.raises(InitError, match="schema_version"):
        fetch_init_config(cloud, __version__)


def test_min_cli_version_gate(tmp_path):
    # 高于当前 CLI 版本 → 拒绝
    cloud = _cloud(tmp_path, _init_cfg(min_cli_version="99.0.0"), _project_cfg())
    with pytest.raises(InitError, match="版本过低"):
        fetch_init_config(cloud, __version__)
    # 等于当前 CLI 版本 → 放行
    cloud2 = _cloud(tmp_path / "eq", _init_cfg(min_cli_version=__version__), _project_cfg())
    data, _ = fetch_init_config(cloud2, __version__)
    assert data["schema_version"] == 1


def test_oss_prefix_rejected():
    with pytest.raises(InitError, match="oss://"):
        validate_cloud_root("oss://aqh-cloud/root")
    validate_cloud_root("/Volumes/AQH-CLOUD")  # 本地路径放行


# ---------------------------------------------------------------- project_config + secrets_overlay

def test_project_config_read(tmp_path):
    project = _project_cfg(settings_overlay={"data": {"code_style": "wind"}})
    cloud = _cloud(tmp_path, _init_cfg(), project)
    data, digest = fetch_project_config(cloud)
    assert data["settings_overlay"]["data"]["code_style"] == "wind"
    assert len(digest) == 64


def test_project_config_schema_gate(tmp_path):
    cloud = _cloud(tmp_path, _init_cfg(), _project_cfg(schema_version=9))
    with pytest.raises(InitError, match="schema_version"):
        fetch_project_config(cloud)


def _settings_ctx(tmp_path: Path, cloud: Path, init_cfg: dict, profile: str) -> InitContext:
    root = tmp_path / f"ws_{profile}"
    (root / "config").mkdir(parents=True, exist_ok=True)
    (root / "config" / "settings.example.yaml").write_text(
        "project:\n  user: panyue\n"
        "paths:\n  data_root: .data\n"
        "data_pool:\n  remote: \"\"\n  pull:\n    core_matrix: [m1]\n"
        "state_db:\n  url: \"\"\n"
        "oss:\n  enabled: false\n",
        encoding="utf-8",
    )
    args = argparse.Namespace(yes=True, force=False, no_cloud=False, no_plugins=True,
                              pool=None, probe=False)
    ctx = InitContext(root=root, args=args, state=InitState.load(root / ".aqh" / "init_state.json"))
    ctx.answers = {"user": "alice", "cloud_root": str(cloud)}
    ctx.init_config = init_cfg
    ctx.profile = profile
    return ctx


def test_secrets_overlay_only_pool_profile(tmp_path):
    """secrets_overlay 仅 pool profile 合并; workstation 不落 secret。"""
    init_cfg = _init_cfg()
    project = _project_cfg(
        settings_overlay={"data": {"code_style": "wind"}},
        secrets_overlay={"oss": {"enabled": True}},
    )
    cloud = _cloud(tmp_path, init_cfg, project)

    # workstation: settings_overlay 生效, secrets 不合并, state_db 走 profile (空 → sqlite)
    ctx_ws = _settings_ctx(tmp_path, cloud, init_cfg, "workstation")
    _run_settings(ctx_ws)
    cfg_ws = yaml.safe_load((ctx_ws.root / "config" / "settings.yaml").read_text(encoding="utf-8"))
    assert cfg_ws["project"]["user"] == "alice"
    assert cfg_ws["data"]["code_style"] == "wind"
    assert cfg_ws["oss"]["enabled"] is False          # secrets 未合并
    assert cfg_ws["state_db"]["url"] == ""
    assert cfg_ws["data_pool"]["remote"] == "/pool"   # init_config.data_pool.remote
    assert cfg_ws["paths"]["data_root"] == ".data"    # workstation 无 data_root 覆盖

    # pool: secrets 合并 + state_db/data_root 走 pool profile
    ctx_pool = _settings_ctx(tmp_path, cloud, init_cfg, "pool")
    _run_settings(ctx_pool)
    cfg_pool = yaml.safe_load((ctx_pool.root / "config" / "settings.yaml").read_text(encoding="utf-8"))
    assert cfg_pool["oss"]["enabled"] is True         # secrets 合并
    assert cfg_pool["state_db"]["url"].startswith("postgresql+psycopg://")
    assert cfg_pool["paths"]["data_root"] == "/srv/aqh/.data"


def test_core_matrix_override(tmp_path):
    """init_config.data_pool.core_matrix 非空 → 覆盖 example 清单; 空 → 沿用。"""
    init_cfg = _init_cfg(data_pool={"remote": "/pool", "core_matrix": ["mx_a", "mx_b"]})
    cloud = _cloud(tmp_path, init_cfg, _project_cfg())
    ctx = _settings_ctx(tmp_path, cloud, init_cfg, "workstation")
    _run_settings(ctx)
    cfg = yaml.safe_load((ctx.root / "config" / "settings.yaml").read_text(encoding="utf-8"))
    assert cfg["data_pool"]["pull"]["core_matrix"] == ["mx_a", "mx_b"]

    init_cfg2 = _init_cfg()  # core_matrix []
    cloud2 = _cloud(tmp_path / "c2", init_cfg2, _project_cfg())
    ctx2 = _settings_ctx(tmp_path / "c2", cloud2, init_cfg2, "workstation")
    _run_settings(ctx2)
    cfg2 = yaml.safe_load((ctx2.root / "config" / "settings.yaml").read_text(encoding="utf-8"))
    assert cfg2["data_pool"]["pull"]["core_matrix"] == ["m1"]  # 沿用 example
