from __future__ import annotations

import argparse
import importlib.util
import io
import re
import sys
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "agent/skills/compute/aliyuncs/scripts/bastion.py"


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


def _mock_successful_gpu_entry(monkeypatch, bastion, config):
    writes: list[bytes] = []
    monkeypatch.setattr(bastion, "load_gpu_k8s", lambda: config)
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
    monkeypatch.setattr(bastion, "_log_size", lambda _run: 0)
    monkeypatch.setattr(bastion, "_write_fifo", lambda _run, data: writes.append(data))
    monkeypatch.setattr(bastion, "_wait", lambda *_args, **_kwargs: None)

    assert bastion.cmd_gpu(_gpu_args(timeout=1)) == 1
    assert writes == [
        b"kubectl exec -it sample-test-deploy-test-7b4cd7d77c-sk92v -c demo -n nffund -- bash\r",
        b"\x03",
    ]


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
