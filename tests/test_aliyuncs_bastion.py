from __future__ import annotations

import argparse
import errno
import importlib.util
import io
import re
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "agent/skills/compute/aliyuncs/scripts/bastion.py"
SKILL = ROOT / "agent/skills/compute/aliyuncs/SKILL.md"


def _load_bastion_module():
    scripts = str(SCRIPT.parent)
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    spec = importlib.util.spec_from_file_location("aqh_aliyuncs_bastion_test", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def bastion():
    return _load_bastion_module()


def _gpu_args(**overrides):
    values = {
        "remote": "panyue",
        "run": "/tmp/aqh-bastion-test",
        "pod": "",
        "discover": False,
        "timeout": 30.0,
    }
    values.update(overrides)
    return argparse.Namespace(**values)


def test_alive_treats_sandbox_eperm_as_existing_process(monkeypatch, bastion):
    os_module = bastion.alive.__globals__["os"]

    def deny_probe(_pid, _signal):
        raise PermissionError(errno.EPERM, "sandbox denied process probe")

    monkeypatch.setattr(os_module, "kill", deny_probe)
    assert bastion.alive(12345) is True


def _mock_successful_gpu_entry(monkeypatch, bastion, config):
    writes: list[bytes] = []
    monkeypatch.setattr(bastion, "load_gpu_k8s", lambda: config)
    monkeypatch.setattr(
        bastion,
        "_read_selected_asset",
        lambda _run: {"asset_key": "001", "role": "ecs_k8s_control"},
    )
    monkeypatch.setattr(bastion, "_log_size", lambda _run: 0)
    monkeypatch.setattr(bastion, "_write_fifo", lambda _run, data: writes.append(data))
    monkeypatch.setattr(bastion, "_wait", lambda *_args, **_kwargs: re.search("x", "x"))
    monkeypatch.setattr(
        bastion,
        "_read_new",
        lambda *_args, **_kwargs: "__AQH_GPU_READY__sample-test-deploy-test-7b4cd7d77c-sk92v\n",
    )
    return writes


def test_gpu_cli_pod_uses_exact_exec_without_discovery(monkeypatch, bastion):
    pod = "sample-test-deploy-test-7b4cd7d77c-sk92v"
    writes = _mock_successful_gpu_entry(
        monkeypatch,
        bastion,
        {"pod": "configured-other-pod", "namespace": "nffund", "container": "demo"},
    )
    monkeypatch.setattr(
        bastion,
        "_discover_gpu_pod",
        lambda *_args, **_kwargs: pytest.fail("known pod must not trigger discovery"),
    )

    assert bastion.cmd_gpu(_gpu_args(pod=pod)) == 0
    assert writes[0] == (
        b"kubectl exec -it sample-test-deploy-test-7b4cd7d77c-sk92v "
        b"-c demo -n nffund -- bash\r"
    )
    assert all(b"kubectl get" not in write for write in writes)


def test_gpu_configured_pod_skips_discovery(monkeypatch, bastion):
    pod = "sample-test-deploy-test-7b4cd7d77c-sk92v"
    writes = _mock_successful_gpu_entry(
        monkeypatch,
        bastion,
        {"pod": pod, "namespace": "nffund", "container": "demo"},
    )
    monkeypatch.setattr(
        bastion,
        "_discover_gpu_pod",
        lambda *_args, **_kwargs: pytest.fail("configured pod must not trigger discovery"),
    )

    assert bastion.cmd_gpu(_gpu_args()) == 0
    assert writes[0].decode().rstrip("\r") == (
        "kubectl exec -it sample-test-deploy-test-7b4cd7d77c-sk92v "
        "-c demo -n nffund -- bash"
    )


def test_gpu_discovery_is_only_fallback(monkeypatch, bastion):
    pod = "running-fallback-pod"
    writes = _mock_successful_gpu_entry(
        monkeypatch,
        bastion,
        {"pod": "", "namespace": "nffund", "container": "demo"},
    )
    calls: list[tuple[str, str, float]] = []

    def discover(run, namespace, timeout):
        calls.append((run, namespace, timeout))
        return pod

    monkeypatch.setattr(bastion, "_discover_gpu_pod", discover)
    monkeypatch.setattr(
        bastion,
        "_read_new",
        lambda *_args, **_kwargs: "__AQH_GPU_READY__running-fallback-pod\n",
    )

    assert bastion.cmd_gpu(_gpu_args()) == 0
    assert calls == [("/tmp/aqh-bastion-test", "nffund", 20.0)]
    assert writes[0] == b"kubectl exec -it running-fallback-pod -c demo -n nffund -- bash\r"


def test_gpu_discover_flag_overrides_configured_pod(monkeypatch, bastion):
    writes = _mock_successful_gpu_entry(
        monkeypatch,
        bastion,
        {"pod": "configured-pod", "namespace": "nffund", "container": "demo"},
    )
    monkeypatch.setattr(bastion, "_discover_gpu_pod", lambda *_args, **_kwargs: "discovered-pod")
    monkeypatch.setattr(
        bastion,
        "_read_new",
        lambda *_args, **_kwargs: "__AQH_GPU_READY__discovered-pod\n",
    )

    assert bastion.cmd_gpu(_gpu_args(discover=True)) == 0
    assert writes[0] == b"kubectl exec -it discovered-pod -c demo -n nffund -- bash\r"


def test_gpu_rejects_cloud_host_prompt_as_pod_success(monkeypatch, bastion):
    pod = "sample-test-deploy-test-7b4cd7d77c-sk92v"
    writes = _mock_successful_gpu_entry(
        monkeypatch,
        bastion,
        {"pod": pod, "namespace": "nffund", "container": "demo"},
    )
    monkeypatch.setattr(
        bastion,
        "_read_new",
        lambda *_args, **_kwargs: "__AQH_GPU_WRONG_SHELL__cloud-host\n",
    )

    assert bastion.cmd_gpu(_gpu_args()) == 1
    assert b"-d /lakebase" not in writes[1]


def test_gpu_timeout_interrupts_dangling_kubectl(monkeypatch, bastion):
    pod = "sample-test-deploy-test-7b4cd7d77c-sk92v"
    writes: list[bytes] = []
    monkeypatch.setattr(
        bastion,
        "load_gpu_k8s",
        lambda: {"pod": pod, "namespace": "nffund", "container": "demo"},
    )
    monkeypatch.setattr(
        bastion,
        "_read_selected_asset",
        lambda _run: {"asset_key": "001", "role": "ecs_k8s_control"},
    )
    monkeypatch.setattr(bastion, "_log_size", lambda _run: 0)
    monkeypatch.setattr(bastion, "_write_fifo", lambda _run, data: writes.append(data))
    monkeypatch.setattr(bastion, "_wait", lambda *_args, **_kwargs: None)

    assert bastion.cmd_gpu(_gpu_args(timeout=1)) == 1
    assert writes == [
        b"kubectl exec -it sample-test-deploy-test-7b4cd7d77c-sk92v -c demo -n nffund -- bash\r",
        b"\x03",
    ]


def test_gpu_refuses_rtx5000_physical_asset_before_any_kubectl(
    monkeypatch, bastion
):
    writes: list[bytes] = []
    monkeypatch.setattr(
        bastion,
        "_read_selected_asset",
        lambda _run: {"asset_key": "002", "role": "rtx5000_physical"},
    )
    monkeypatch.setattr(
        bastion, "_write_fifo", lambda _run, data: writes.append(data)
    )
    monkeypatch.setattr(
        bastion,
        "load_gpu_k8s",
        lambda: pytest.fail("asset 002 must be rejected before K8s config is used"),
    )
    monkeypatch.setattr(
        bastion,
        "_discover_gpu_pod",
        lambda *_args, **_kwargs: pytest.fail(
            "asset 002 must be rejected before pod discovery"
        ),
    )

    assert bastion.cmd_gpu(_gpu_args()) == 2
    assert writes == []


def test_discovery_refuses_ambiguous_running_pods(monkeypatch, bastion):
    writes: list[bytes] = []
    monkeypatch.setattr(bastion, "_log_size", lambda _run: 0)
    monkeypatch.setattr(bastion, "_write_fifo", lambda _run, data: writes.append(data))
    monkeypatch.setattr(bastion, "_wait", lambda *_args, **_kwargs: re.search("x", "x"))
    monkeypatch.setattr(
        bastion,
        "_read_new",
        lambda *_args, **_kwargs: "echoed command\nrunning-a\nrunning-b\n__AQH_EOC__0\n",
    )

    assert bastion._discover_gpu_pod("/tmp/aqh-bastion-test", "nffund", 5) == ""
    assert b"--field-selector=status.phase=Running" in writes[0]
    assert b".items[0]" not in writes[0]


def test_asset_selection_sends_human_timed_jump_then_confirm(monkeypatch, bastion):
    writes: list[bytes] = []
    sleeps: list[float] = []
    waits = iter([None, object(), object()])
    monkeypatch.setattr(bastion, "_log_size", lambda _run: 0)
    monkeypatch.setattr(bastion, "_write_fifo", lambda _run, data: writes.append(data))
    monkeypatch.setattr(bastion.time, "sleep", lambda seconds: sleeps.append(seconds))
    monkeypatch.setattr(bastion, "_wait", lambda *_args, **_kwargs: next(waits))

    assert bastion._select_asset("/tmp/aqh-bastion-test", 1) == 0
    assert writes == [b":", b"1", b"\r", b"\r"]
    assert sleeps == [0.2, 0.2, 0.5]


def test_asset_selection_does_not_confirm_again_after_connection_started(monkeypatch, bastion):
    writes: list[bytes] = []
    waits = iter([None, None])
    monkeypatch.setattr(bastion, "_log_size", lambda _run: 0)
    monkeypatch.setattr(bastion, "_write_fifo", lambda _run, data: writes.append(data))
    monkeypatch.setattr(bastion.time, "sleep", lambda _seconds: None)
    monkeypatch.setattr(bastion, "_wait", lambda *_args, **_kwargs: next(waits))
    monkeypatch.setattr(bastion, "_read_new", lambda *_args, **_kwargs: "Waiting for connection")

    assert bastion._select_asset("/tmp/aqh-bastion-test", 1) == 1
    assert writes == [b":", b"1", b"\r"]


def test_asset_banner_is_not_a_shell_prompt(bastion):
    assert re.search(bastion._SHELL_RE, "Welcome to Alibaba Cloud") is None
    assert re.search(bastion._SHELL_RE, "Last login: Fri Jul 10") is None
    assert re.search(bastion._SHELL_RE, "[root@cloud ~]#") is not None


def test_k8s_name_rejects_shell_syntax(bastion):
    with pytest.raises(SystemExit, match="invalid Kubernetes pod"):
        bastion._k8s_name("pod;whoami", "pod")


def test_run_timeout_interrupts_foreground_command(monkeypatch, bastion):
    writes: list[bytes] = []
    monkeypatch.setattr(bastion, "_log_size", lambda _run: 0)
    monkeypatch.setattr(bastion, "_write_fifo", lambda _run, data: writes.append(data))
    monkeypatch.setattr(bastion, "_wait", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(bastion, "_read_new", lambda *_args, **_kwargs: "partial output")
    args = argparse.Namespace(
        remote="panyue",
        run="/tmp/aqh-bastion-test",
        command="sleep 99",
        timeout=1,
    )

    assert bastion.cmd_run(args) == 124
    assert writes[-1] == b"\x03"


def test_login_replaces_registered_session_across_custom_rundirs(tmp_path, monkeypatch, bastion):
    monkeypatch.setattr(bastion, "ROOT", tmp_path)
    old_run = str(tmp_path / "logs" / "bastion" / "panyue-old")
    new_run = str(tmp_path / "logs" / "bastion" / "panyue-new")
    active_path, _lock_path = bastion._session_registry_paths("panyue")
    bastion._register_rundir(active_path, old_run)
    stopped: list[str] = []
    monkeypatch.setattr(bastion, "read_pid", lambda p: 123 if p["dir"] == old_run else None)
    monkeypatch.setattr(bastion, "alive", lambda pid: pid == 123)
    monkeypatch.setattr(bastion, "_stop_session", lambda run: stopped.append(run))

    bastion._replace_registered_session("panyue", new_run)

    assert stopped == [old_run, new_run]
    assert active_path.read_text(encoding="utf-8").strip() == new_run


def test_old_logout_cannot_clear_new_active_session(tmp_path, monkeypatch, bastion):
    monkeypatch.setattr(bastion, "ROOT", tmp_path)
    old_run = str(tmp_path / "logs" / "bastion" / "panyue-old")
    new_run = str(tmp_path / "logs" / "bastion" / "panyue-new")
    active_path, _lock_path = bastion._session_registry_paths("panyue")
    bastion._register_rundir(active_path, new_run)

    bastion._clear_registered_session("panyue", old_run)

    assert active_path.read_text(encoding="utf-8").strip() == new_run


def test_clear_registered_session_removes_exact_owner(tmp_path, monkeypatch, bastion):
    monkeypatch.setattr(bastion, "ROOT", tmp_path)
    run = str(tmp_path / "logs" / "bastion" / "panyue")
    active_path, _lock_path = bastion._session_registry_paths("panyue")
    bastion._register_rundir(active_path, run)

    bastion._clear_registered_session("panyue", run)

    assert not active_path.exists()


def test_named_sessions_have_isolated_rundirs_and_registries(tmp_path, monkeypatch, bastion):
    monkeypatch.setattr(bastion, "ROOT", tmp_path)

    assert bastion.default_rundir("panyue") == str(
        tmp_path / "logs" / "bastion" / "panyue"
    )
    assert bastion.default_rundir("panyue", "ecs") == str(
        tmp_path / "logs" / "bastion" / "panyue" / "ecs"
    )
    default_active, default_lock = bastion._session_registry_paths("panyue")
    ecs_active, ecs_lock = bastion._session_registry_paths("panyue", "ecs")
    rtx_active, rtx_lock = bastion._session_registry_paths("panyue", "rtx5000")

    assert len({default_active, ecs_active, rtx_active}) == 3
    assert len({default_lock, ecs_lock, rtx_lock}) == 3


def test_reconnect_one_named_session_does_not_replace_the_other(
    tmp_path, monkeypatch, bastion
):
    monkeypatch.setattr(bastion, "ROOT", tmp_path)
    old_ecs = str(tmp_path / "old-ecs")
    new_ecs = str(tmp_path / "new-ecs")
    live_rtx = str(tmp_path / "live-rtx5000")
    ecs_active, _ = bastion._session_registry_paths("panyue", "ecs")
    rtx_active, _ = bastion._session_registry_paths("panyue", "rtx5000")
    bastion._register_rundir(ecs_active, old_ecs)
    bastion._register_rundir(rtx_active, live_rtx)
    stopped: list[str] = []
    monkeypatch.setattr(
        bastion,
        "read_pid",
        lambda p: 123 if p["dir"] in {old_ecs, live_rtx} else None,
    )
    monkeypatch.setattr(bastion, "alive", lambda pid: pid == 123)
    monkeypatch.setattr(bastion, "_stop_session", lambda run: stopped.append(run))

    bastion._replace_registered_session("panyue", new_ecs, "ecs")

    assert stopped == [old_ecs, new_ecs]
    assert ecs_active.read_text(encoding="utf-8").strip() == new_ecs
    assert rtx_active.read_text(encoding="utf-8").strip() == live_rtx


def test_named_session_rejects_shell_syntax(bastion):
    with pytest.raises(SystemExit, match="invalid session key"):
        bastion.default_rundir("panyue", "ecs;rm")


@pytest.mark.parametrize("session", [".", ".."])
def test_named_session_rejects_path_aliases(session, bastion):
    with pytest.raises(SystemExit, match="invalid session key"):
        bastion.default_rundir("panyue", session)


def test_custom_rundir_cannot_be_claimed_by_two_sessions(
    tmp_path, monkeypatch, bastion
):
    monkeypatch.setattr(bastion, "ROOT", tmp_path)
    shared_run = str(tmp_path / "shared-custom-run")

    bastion._claim_rundir("panyue", "ecs", shared_run)

    with pytest.raises(SystemExit, match="rundir belongs to remote/session"):
        bastion._claim_rundir("panyue", "rtx5000", shared_run)
    assert bastion._read_rundir_owner(shared_run) == ("panyue", "ecs")


def test_wrong_session_logout_does_not_stop_other_slot(
    tmp_path, monkeypatch, bastion
):
    monkeypatch.setattr(bastion, "ROOT", tmp_path)
    rtx_run = str(tmp_path / "rtx5000-custom-run")
    bastion._claim_rundir("panyue", "rtx5000", rtx_run)
    rtx_active, _ = bastion._session_registry_paths("panyue", "rtx5000")
    bastion._register_rundir(rtx_active, rtx_run)
    stopped: list[str] = []
    monkeypatch.setattr(bastion, "_stop_session", lambda run: stopped.append(run))

    args = argparse.Namespace(remote="panyue", session="ecs", run=rtx_run)
    with pytest.raises(SystemExit, match="rundir belongs to remote/session"):
        bastion.cmd_logout(args)

    assert stopped == []
    assert rtx_active.read_text(encoding="utf-8").strip() == rtx_run


@pytest.mark.parametrize(
    "argv",
    [
        ["bastion.py", "--session", "ecs", "--run", "/tmp/ecs-run", "status"],
        ["bastion.py", "status", "--session", "ecs", "--run", "/tmp/ecs-run"],
    ],
)
def test_common_options_preserve_session_before_or_after_subcommand(
    argv, monkeypatch, bastion
):
    captured: list[argparse.Namespace] = []
    monkeypatch.setattr(
        bastion,
        "cmd_status",
        lambda args: captured.append(args) or 0,
    )
    monkeypatch.setattr(sys, "argv", argv)

    assert bastion.main() == 0
    assert len(captured) == 1
    assert captured[0].session == "ecs"
    assert captured[0].run == "/tmp/ecs-run"
    assert captured[0].remote == "panyue"


def test_login_ssh_command_has_explicit_keepalive_policy(
    monkeypatch, tmp_path, bastion, capsys
):
    monkeypatch.setattr(bastion, "ROOT", tmp_path)
    monkeypatch.setattr(
        bastion,
        "load_remote",
        lambda _remote: {"host": "bastion.example", "port": 60022, "user": "tester"},
    )
    monkeypatch.setattr(bastion, "_replace_registered_session_locked", lambda *_args: None)
    monkeypatch.setattr(bastion, "_wait", lambda *_args, **_kwargs: object())
    calls: list[tuple[list[str], dict]] = []

    def fake_run(argv, **kwargs):
        calls.append((argv, kwargs))
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(bastion.subprocess, "run", fake_run)
    monkeypatch.setattr(
        bastion.os,
        "system",
        lambda *_args, **_kwargs: pytest.fail("login must not invoke os.system"),
    )
    custom_run = str(tmp_path / "run dir;literal")
    args = argparse.Namespace(
        remote="panyue", session="rtx5000", run=custom_run
    )

    assert bastion.cmd_login(args) == 0
    assert len(calls) == 1
    argv, kwargs = calls[0]
    assert argv[:3] == [
        sys.executable,
        str(SCRIPT.parent / "bastion_session.py"),
        "--run",
    ]
    assert argv[3:5] == [custom_run, "start"]
    assert argv[5] == "--cmd"
    assert "ServerAliveInterval=30" in argv[6]
    assert "ServerAliveCountMax=3" in argv[6]
    assert "TCPKeepAlive=yes" in argv[6]
    assert kwargs == {"check": False}
    login_output = capsys.readouterr().out
    assert "--session rtx5000" in login_output
    assert f"--run {custom_run!r}" in login_output
    assert "mfa --code-stdin" in login_output
    assert "mfa <CODE>" not in login_output


def test_successful_mfa_records_selected_asset_role(
    monkeypatch, tmp_path, bastion
):
    monkeypatch.setattr(bastion, "ROOT", tmp_path)
    ssh = {
        "host": "bastion.example",
        "machines": {
            "001": {"name": "ecs", "role": "ecs_k8s_control"},
            "002": {"name": "rtx", "role": "rtx5000_physical"},
        },
    }
    monkeypatch.setattr(bastion, "load_remote", lambda _remote: ssh)
    monkeypatch.setattr(bastion, "_log_size", lambda _run: 0)
    monkeypatch.setattr(bastion, "_write_fifo", lambda *_args: None)
    monkeypatch.setattr(bastion, "_wait", lambda *_args, **_kwargs: object())
    monkeypatch.setattr(bastion, "_select_asset", lambda _run, _line: 0)
    monkeypatch.setattr(sys, "stdin", io.StringIO("123456\n"))
    rundir = str(tmp_path / "rtx-session")
    args = argparse.Namespace(
        remote="panyue",
        session="rtx5000",
        run=rundir,
        code=None,
        code_stdin=True,
        line=2,
    )

    assert bastion.cmd_mfa(args) == 0
    selected = bastion._read_selected_asset(rundir)
    assert selected["asset_key"] == "002"
    assert selected["line"] == 2
    assert selected["role"] == "rtx5000_physical"
    assert selected["remote"] == "panyue"


def test_upload_archive_preserves_project_relative_paths(tmp_path, monkeypatch, bastion):
    monkeypatch.setattr(bastion, "ROOT", tmp_path)
    first = tmp_path / "agent" / "skills" / "data" / "ricequant" / "SKILL.md"
    second = tmp_path / "agent" / "skills" / "compute" / "aliyuncs" / "SKILL.md"
    inventory = tmp_path / "logs" / "abcm_r3" / "repair_stock_days.csv"
    for path, content in (
        (first, "ricequant"),
        (second, "aliyuncs"),
        (inventory, "date,secu_code\n"),
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    archive, sources = bastion._build_upload_archive([
        str(first.relative_to(tmp_path)),
        str(second),
        str(inventory.relative_to(tmp_path)),
    ])

    assert [arcname for _source, arcname in sources] == [
        "agent/skills/data/ricequant/SKILL.md",
        "agent/skills/compute/aliyuncs/SKILL.md",
        "logs/abcm_r3/repair_stock_days.csv",
    ]
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        assert tar.getnames() == [arcname for _source, arcname in sources]


def test_upload_archive_rejects_missing_outside_and_root_paths(tmp_path, monkeypatch, bastion):
    monkeypatch.setattr(bastion, "ROOT", tmp_path)
    outside = tmp_path.parent / "outside-upload.txt"
    outside.write_text("outside", encoding="utf-8")

    with pytest.raises(FileNotFoundError, match="not found"):
        bastion._build_upload_archive(["missing.py"])
    with pytest.raises(ValueError, match="inside AQH root"):
        bastion._build_upload_archive([str(outside)])
    with pytest.raises(ValueError, match="entire AQH root"):
        bastion._build_upload_archive([str(tmp_path)])


def test_upload_archive_rejects_duplicate_members(tmp_path, monkeypatch, bastion):
    monkeypatch.setattr(bastion, "ROOT", tmp_path)
    file_path = tmp_path / "tests" / "sample.py"
    file_path.parent.mkdir(parents=True)
    file_path.write_text("pass\n", encoding="utf-8")

    with pytest.raises(ValueError, match="duplicate upload path"):
        bastion._build_upload_archive(["tests/sample.py", str(file_path)])


def test_upload_chunk_payload_stays_below_canonical_pty_limit(bastion):
    chunk = "A" * bastion._PTY_UPLOAD_CHUNK_SIZE

    payload = bastion._upload_chunk_payload(chunk)

    assert len(payload) < bastion._PTY_CANONICAL_LINE_LIMIT
    assert payload.endswith(b'echo "__AQH""_EOC__$?"\r')


def test_upload_refuses_large_archive_before_fifo(monkeypatch, bastion):
    too_large = b"x" * (bastion._PTY_UPLOAD_MAX_ARCHIVE_BYTES + 1)
    monkeypatch.setattr(
        bastion,
        "_build_upload_archive",
        lambda _paths: (too_large, [(Path("/tmp/source"), "source")]),
    )
    monkeypatch.setattr(
        bastion,
        "load_lakebase",
        lambda: {"cloud_host_mount": "/lakebase", "personal_ns": "panyue"},
    )
    monkeypatch.setattr(
        bastion,
        "_write_fifo",
        lambda *_args, **_kwargs: pytest.fail("oversized archive must not touch PTY"),
    )
    args = argparse.Namespace(
        remote="panyue",
        run="/tmp/aqh-bastion-test",
        paths=["source"],
        dest="",
    )

    assert bastion.cmd_upload(args) == 2


def test_skill_freezes_personal_overlay_with_public_raw_topology():
    text = SKILL.read_text(encoding="utf-8")
    assert "/lakebase/panyue/aqh-data/raw" in text
    assert "../../data/raw" in text
    assert "/lakebase/data/raw" in text
    assert "离线应用到个人 COW raw" not in text
    assert "用户对具体数据集的显式授权" in text
    assert "--session ecs" in text
    assert "--session rtx5000" in text
    assert "launch-advisor-20260720" in text
    assert "RTX PRO 5000 72GB Blackwell" in text
    assert "不得执行 `gpu`/kubectl exec" in text
    assert "mfa --code-stdin" in text
    assert re.search(r"\bmfa\s+(?:<[^>]*code[^>]*>|[0-9]{6})", text, re.I) is None
