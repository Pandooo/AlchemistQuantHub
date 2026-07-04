"""test_aqh_init_steps — I2 init 状态机单测 (状态读写 / 跳过逻辑 / mounts / render / settings / machines)。

全部用 tmp_path 注入 ctx.root, 不碰真实仓库与数据池。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from AQH.init import _execute  # noqa: E402
from AQH.init.context import InitContext, InitError  # noqa: E402
from AQH.init.machines import AUTO_COMPUTE_HEADER, render_auto_compute  # noqa: E402
from AQH.init.mounts import apply_mounts, check_mounts, expand_placeholders, validate_dst  # noqa: E402
from AQH.init.render import GENERATED_HEADER, deep_merge, legacy_render, render_settings  # noqa: E402
from AQH.init.state import InitState  # noqa: E402
from AQH.init.steps import Step, _check_machines, _run_machines, _run_settings  # noqa: E402


def _args(**overrides) -> argparse.Namespace:
    base = dict(
        user="tester", pool=None, cloud_root=None, profile=None, answers=None,
        yes=True, force=False, fresh=False, no_cloud=False, no_plugins=True,
        probe=False, from_step=None, only_steps=None,
    )
    base.update(overrides)
    return argparse.Namespace(**base)


def _ctx(tmp_path: Path, **overrides) -> InitContext:
    state = InitState.load(tmp_path / ".aqh" / "init_state.json")
    ctx = InitContext(root=tmp_path, args=_args(**overrides), state=state)
    ctx.answers = {"user": "tester"}
    return ctx


# ---------------------------------------------------------------- InitState

def test_state_roundtrip(tmp_path):
    """mark_done / fingerprints / answers 持久化并可重载。"""
    p = tmp_path / ".aqh" / "init_state.json"
    st = InitState.load(p)
    assert not st.done("venv")
    st.answers["user"] = "tester"
    st.fingerprints["init_config"] = "abc123"
    st.mark_done("venv")
    st.save()

    reloaded = InitState.load(p)
    assert reloaded.done("venv")
    assert not reloaded.done("cloud")
    assert reloaded.answers["user"] == "tester"
    assert reloaded.fingerprints["init_config"] == "abc123"
    # schema 落盘正确
    data = json.loads(p.read_text(encoding="utf-8"))
    assert data["schema"] == 1
    assert data["steps"]["venv"]["status"] == "done"


def test_state_reset(tmp_path):
    p = tmp_path / ".aqh" / "init_state.json"
    st = InitState.load(p)
    st.mark_done("venv")
    st.save()
    assert p.exists()
    st.reset()
    assert not st.done("venv") and not st.answers and not st.fingerprints
    assert not p.exists()


def test_state_corrupt_file_is_fresh(tmp_path):
    p = tmp_path / ".aqh" / "init_state.json"
    p.parent.mkdir(parents=True)
    p.write_text("{broken json", encoding="utf-8")
    st = InitState.load(p)
    assert st.steps == {} and st.answers == {}


# ---------------------------------------------------------------- 步骤跳过逻辑 (done + check)

def test_step_done_and_check_skips_rerun(tmp_path):
    """done 且 check 过 → 第二轮不再执行 run。"""
    calls: list = []
    step = Step("s1", "测试步", ("workstation", "pool"), lambda ctx: calls.append("run"),
                check=lambda ctx: True)
    ctx = _ctx(tmp_path)
    _execute(ctx, [step], {"s1"})
    _execute(ctx, [step], {"s1"})
    assert calls == ["run"]
    assert ctx.state.done("s1")


def test_step_done_but_check_fail_reruns(tmp_path):
    """done 但 check 不过 (产物丢失) → 重跑 run。"""
    marker = tmp_path / "artifact.txt"
    step = Step("s1", "测试步", ("workstation", "pool"),
                lambda ctx: marker.write_text("x", encoding="utf-8"),
                check=lambda ctx: marker.exists())
    ctx = _ctx(tmp_path)
    _execute(ctx, [step], {"s1"})
    assert marker.exists()
    marker.unlink()  # 模拟产物丢失
    _execute(ctx, [step], {"s1"})
    assert marker.exists()


def test_step_check_none_always_reruns(tmp_path):
    """check=None (verify/done 语义) → 每轮都跑。"""
    calls: list = []
    step = Step("s1", "测试步", ("workstation", "pool"), lambda ctx: calls.append("run"), check=None)
    ctx = _ctx(tmp_path)
    _execute(ctx, [step], {"s1"})
    _execute(ctx, [step], {"s1"})
    assert calls == ["run", "run"]


def test_step_profile_filter_marks_done(tmp_path):
    """profile 不适用 → 跳过但标 done (e2e 全步 done 语义)。"""
    calls: list = []
    step = Step("s1", "测试步", ("workstation",), lambda ctx: calls.append("run"),
                check=lambda ctx: True)
    ctx = _ctx(tmp_path)
    ctx.profile = "pool"
    _execute(ctx, [step], {"s1"})
    assert calls == [] and ctx.state.done("s1")


def test_step_needs_cloud_skips_without_config(tmp_path):
    calls: list = []
    step = Step("s1", "测试步", ("workstation", "pool"), lambda ctx: calls.append("run"),
                check=lambda ctx: True, needs_cloud=True)
    ctx = _ctx(tmp_path)
    assert ctx.init_config is None
    _execute(ctx, [step], {"s1"})
    assert calls == [] and ctx.state.done("s1")


# ---------------------------------------------------------------- mounts

def _mount(src: str, dst: str = ".data/raw", optional: bool = False) -> dict:
    return {"src": src, "dst": dst, "mode": "symlink", "optional": optional}


def test_mounts_create_and_idempotent(tmp_path):
    src = tmp_path / "pool" / "raw"
    src.mkdir(parents=True)
    cfg = [_mount(str(src))]
    warnings = apply_mounts(tmp_path, cfg, {})
    dst = tmp_path / ".data" / "raw"
    assert dst.is_symlink() and Path(os.readlink(str(dst))) == src
    assert warnings == []
    assert check_mounts(tmp_path, cfg, {})
    # 幂等重跑: 无异常无新警告
    assert apply_mounts(tmp_path, cfg, {}) == []


def test_mounts_placeholder_expansion(tmp_path):
    pool = tmp_path / "pool"
    (pool / "raw").mkdir(parents=True)
    cfg = [_mount("{data_pool.remote}/raw")]
    values = {"data_pool.remote": str(pool)}
    apply_mounts(tmp_path, cfg, values)
    assert (tmp_path / ".data" / "raw").is_symlink()
    assert check_mounts(tmp_path, cfg, values)
    # 占位符缺值 → 报错
    with pytest.raises(InitError):
        expand_placeholders("{data_pool.remote}/raw", {})


def test_mounts_nonempty_dir_warn_no_delete(tmp_path):
    src = tmp_path / "pool" / "raw"
    src.mkdir(parents=True)
    dst = tmp_path / ".data" / "raw"
    dst.mkdir(parents=True)
    keep = dst / "keep.parquet"
    keep.write_text("data", encoding="utf-8")
    warnings = apply_mounts(tmp_path, [_mount(str(src))], {})
    assert len(warnings) == 1 and "非空实体目录" in warnings[0]
    assert keep.exists() and not dst.is_symlink()  # 数据一个不删


def test_mounts_optional_missing_src_warns_and_skips(tmp_path):
    cfg = [_mount(str(tmp_path / "pool" / "raw"), optional=True)]
    warnings = apply_mounts(tmp_path, cfg, {})
    assert len(warnings) == 1 and "可选挂载源不存在" in warnings[0]
    assert not (tmp_path / ".data" / "raw").exists()
    assert check_mounts(tmp_path, cfg, {})  # optional + src/dst 皆缺 → check 视为满足


def test_mounts_reject_bad_dst(tmp_path):
    # .data 本体 / 更深层 / 非 .data / 绝对路径 / .. 逃逸 一律拒绝
    for bad in (".data", ".data/raw/deep", "data/raw", "/abs/path", ".data/../etc"):
        with pytest.raises(InitError):
            validate_dst(bad)
    with pytest.raises(InitError):
        apply_mounts(tmp_path, [_mount(str(tmp_path / "pool"), dst=".data")], {})
    assert validate_dst(".data/raw") == Path(".data/raw")


# ---------------------------------------------------------------- render

def test_deep_merge_override_order():
    """覆盖顺序: example < project < profile < answers。"""
    example = {"a": 1, "nest": {"x": "example", "y": "example", "z": "example", "k": "example"}}
    project = {"nest": {"x": "project", "y": "project", "z": "project"}}
    profile = {"nest": {"y": "profile", "z": "profile"}}
    answers = {"nest": {"z": "answers"}, "b": 2}
    out = deep_merge(example, project, profile, answers)
    assert out["nest"] == {"x": "project", "y": "profile", "z": "answers", "k": "example"}
    assert out["a"] == 1 and out["b"] == 2
    # 不改入参
    assert example["nest"]["x"] == "example"


def test_render_settings_layers_and_header():
    import yaml

    example_text = (
        "project:\n  user: panyue\n"
        "data_pool:\n  remote: \"\"\n"
        "state_db:\n  url: \"pg://example\"\n"
        "oss:\n  enabled: false\n"
    )
    overlays = [{"oss": {"enabled": True}}, {"state_db": {"url": ""}}]
    answers = {"project": {"user": "alice"}, "data_pool": {"remote": "/pool"}}
    text = render_settings(example_text, overlays, answers)
    assert text.startswith(GENERATED_HEADER)
    cfg = yaml.safe_load(text)
    assert cfg["project"]["user"] == "alice"
    assert cfg["data_pool"]["remote"] == "/pool"
    assert cfg["oss"]["enabled"] is True
    assert cfg["state_db"]["url"] == ""


def test_legacy_render_text_replace():
    example_text = 'project:\n  user: panyue\ndata_pool:\n  remote: ""\n'
    out = legacy_render(example_text, "bob", "/mnt/pool")
    assert "user: bob" in out and 'remote: "/mnt/pool"' in out
    assert "panyue" not in out


# ---------------------------------------------------------------- settings 步

def _write_example(root: Path) -> None:
    (root / "config").mkdir(parents=True, exist_ok=True)
    (root / "config" / "settings.example.yaml").write_text(
        'project:\n  user: panyue\ndata_pool:\n  remote: ""\nstate_db:\n  url: ""\n',
        encoding="utf-8",
    )


def test_settings_existing_not_overwritten(tmp_path):
    """settings.yaml 已存在且无 --force → 绝不覆盖。"""
    _write_example(tmp_path)
    target = tmp_path / "config" / "settings.yaml"
    target.write_text("# 用户手工配置 sentinel\nproject:\n  user: manual\n", encoding="utf-8")
    ctx = _ctx(tmp_path, no_cloud=True)
    _run_settings(ctx)
    assert "sentinel" in target.read_text(encoding="utf-8")
    assert "manual" in target.read_text(encoding="utf-8")


def test_settings_legacy_render_no_cloud(tmp_path):
    _write_example(tmp_path)
    ctx = _ctx(tmp_path, no_cloud=True, pool="/mnt/pool")
    _run_settings(ctx)
    text = (tmp_path / "config" / "settings.yaml").read_text(encoding="utf-8")
    assert "user: tester" in text and 'remote: "/mnt/pool"' in text


# ---------------------------------------------------------------- machines

def test_machines_render_roundtrip():
    import yaml

    machines = {"featurize": {"remote_base": "/work/aqh",
                              "remotes": {"a": {"ssh": {"host": "h", "port": 22, "user": "u"}}}}}
    text = render_auto_compute(machines)
    assert text.startswith(AUTO_COMPUTE_HEADER)
    assert yaml.safe_load(text) == machines


def test_machines_write_and_existing_not_overwritten(tmp_path):
    (tmp_path / "config").mkdir(parents=True)
    machines = {"win26": {"remote_base": "D:/aqh", "ssh": {"host": "192.168.1.26", "port": 22, "user": "x"}}}

    # 首次: 写入 + 指纹 → check 过
    ctx = _ctx(tmp_path)
    ctx.init_config = {"machines": machines}
    _run_machines(ctx)
    target = tmp_path / "config" / "auto_compute.yaml"
    assert target.exists() and _check_machines(ctx)

    # 已存在且内容不同 + 无 --force → 不覆盖, 记警告, 指纹对齐现有文件 (幂等)
    target.write_text("# 用户手工机器配置\ncustom: true\n", encoding="utf-8")
    ctx2 = _ctx(tmp_path)
    ctx2.state = ctx.state
    ctx2.init_config = {"machines": machines}
    _run_machines(ctx2)
    assert "custom: true" in target.read_text(encoding="utf-8")
    assert any("不覆盖" in w for w in ctx2.warnings)
    assert _check_machines(ctx2)  # 指纹已对齐现有文件 → 后续轮次幂等跳过
