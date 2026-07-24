from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DEPLOYMENT = ROOT / "factor" / "panyue" / "abcm_research" / "rounds" / "r4" / "deployment"
H20 = DEPLOYMENT / "run_postprocess_h20.sh"
ECS = DEPLOYMENT / "run_postprocess_ecs.sh"
PROBE_LAUNCH = "r4-stage2-lock-probe-20260721"


def _probe_env(
    root: Path,
    *,
    hold: float = 0,
    host: str = "stage2-probe-host",
    boot_id: str = "stage2-probe-boot",
) -> dict[str, str]:
    return {
        **os.environ,
        "AQH_R4_LAUNCH_ID": PROBE_LAUNCH,
        "AQH_R4_STAGE2_LOCK_PROBE": "1",
        "AQH_R4_STAGE2_LOCK_PROBE_ROOT": str(root),
        "AQH_R4_STAGE2_LOCK_PROBE_HOLD_SECONDS": str(hold),
        "AQH_R4_STAGE2_PROBE_HOST": host,
        "AQH_R4_STAGE2_PROBE_BOOT_ID": boot_id,
        "AQH_R4_STAGE2_PROBE_PID_START": "d" * 64,
        "PY_BIN": sys.executable,
        "ECS_PY_BIN": sys.executable,
    }


def _wait_for_path(path: Path, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists():
            return
        time.sleep(0.02)
    raise AssertionError(f"timed out waiting for {path}")


def _residue_owner(*, host: str, boot_id: str, token: str = "a" * 48) -> dict[str, object]:
    return {
        "schema": "aqh.abcm.r4.stage2_owner.v1",
        "token": token,
        "launch_id": PROBE_LAUNCH,
        "phase": "h20",
        "hostname": host,
        "boot_id": boot_id,
        "pid": 999_999_999,
        "pid_start": "b" * 64,
        "started_at": "2026-07-21T00:00:00+00:00",
    }


@pytest.mark.parametrize("script", [H20, ECS])
def test_r4_stage2_wrappers_are_valid_bash(script: Path):
    subprocess.run(["bash", "-n", str(script)], check=True)


def test_h20_wrapper_has_exact_disjoint_long_ownership():
    source = H20.read_text(encoding="utf-8")
    rows = re.findall(
        r'^\s+"(gpu[01]_worker[01]\|[01]\|'
        r'(?:weekly|daily|intraday)\|[0-9,]+)"$',
        source,
        flags=re.MULTILINE,
    )
    owners: dict[tuple[str, int], tuple[str, int]] = {}
    for row in rows:
        worker, gpu, path, seed_csv = row.split("|")
        assert (worker.startswith("gpu0_"), gpu) in {
            (True, "0"),
            (False, "1"),
        }
        for value in seed_csv.split(","):
            key = (path, int(value))
            assert key not in owners
            owners[key] = (worker, int(gpu))

    expected = {(path, seed) for path in ("weekly", "daily", "intraday") for seed in (990203, 3407, 1729, 1447, 42)}
    assert set(owners) == expected
    assert set(owners.values()) == {
        ("gpu0_worker0", 0),
        ("gpu0_worker1", 0),
        ("gpu1_worker0", 1),
        ("gpu1_worker1", 1),
    }
    assert "AQH_R4_LAUNCH_ID=$LAUNCH_ID \\" in source
    assert 'AQH_R4_STAGE2_LONG_OWNER="$requested_worker|$path|$seed_csv" \\' in source


def test_h20_wrapper_commits_success_only_after_strict_long_completion_gate():
    source = H20.read_text(encoding="utf-8")
    worker_wait = source.index('wait "$pid"')
    worker_failure_gate = source.index("if (( ${#WORKER_FAILURES[@]} > 0 ))", worker_wait)
    strict_gate = source.index('"$POST" verify-long-completion --round r4', worker_failure_gate)
    manifest_count = source.index("ACTUAL_LONG_COUNT=$(find", strict_gate)
    final_pass = source.index("PASS: Stage-1 exact gate", manifest_count)

    assert worker_wait < worker_failure_gate < strict_gate < manifest_count < final_pass
    assert '--paths weekly,daily,intraday --model-years "$INTERNAL_YEARS"' in source
    assert "--seeds 990203,3407,1729,1447,42" in source
    assert 'tee "$LOG/verify_long_completion.log"' in source


def test_h20_wrapper_rechecks_stage1_and_keeps_r3_labels_read_only():
    source = H20.read_text(encoding="utf-8")
    assert "AQH_R4_LAUNCH_ID" in source
    assert "stage1-gate" in source
    assert "results/stage1_gate.json" in source
    assert "gpu_benchmark/$LAUNCH_ID" in source
    assert "DAILY_PLAN=$BENCHMARK_ROOT/daily/plan.json" in source
    assert "INTRADAY_PLAN=$BENCHMARK_ROOT/intraday/plan.json" in source
    assert "consolidate-stage1 --round r4" in source
    assert "build-label-cache --round r4" in source
    assert "--reuse-from-round r3 --device cuda:0" in source
    assert "r3_label_tree.before.json" in source
    assert "r3_label_tree.after.json" in source
    assert "cmp -s" in source
    assert "long-infer" in source and "--round r4" in source
    assert 'EXPECTED_LONG_COUNT" == 1800' in source
    assert 'TARGET_LONG_COUNT" == 150' in source
    assert "run_r4_postprocess_h20.lock" in source
    assert "run_r4_postprocess_h20.pid" in source
    assert "run_r4_postprocess_h20.exitcode" in source
    assert "fit-server" not in source
    assert "fit-huayuan" not in source
    assert "backtest_r3.py" not in source
    assert "rounds/r3/deployment" not in source


def test_h20_wrapper_has_cross_host_persistent_handoff_before_any_state_write():
    source = H20.read_text(encoding="utf-8")
    shared_claim = source.index("\nacquire_shared_phase_lock\n", source.index("flock -n 9"))
    idempotent_candidate = source.index("IDEMPOTENT_CANDIDATE=1", shared_claim)
    write_running = source.index('atomic_scalar 255 "$H20_EXITCODE"', idempotent_candidate)
    stage1_recheck = source.index('"$COORD" stage1-gate --round-dir "$ROUND"', shared_claim)
    idempotent = source.index(
        '"$(cat "$H20_EXITCODE" 2>/dev/null || true)" == 0',
        stage1_recheck,
    )
    strict_long = source.index('"$POST" verify-long-completion --round r4', idempotent)
    current_code_verify = source.index("verify_h20_completion", strict_long)
    verified_return = source.index("current Stage-1/H20/full-final gates passed", current_code_verify)
    repair_chain = source.index("entering owner repair chain", verified_return)
    ecs_handoff = source.index('"$ecs_state" == 255 || "$ecs_state" == 0', repair_chain)
    consolidation = source.index('"$POST" consolidate-stage1 --round r4', ecs_handoff)
    long_infer = source.index('"$POST" long-infer', consolidation)

    assert shared_claim < idempotent_candidate < write_running < stage1_recheck
    assert stage1_recheck < idempotent < strict_long < current_code_verify
    assert current_code_verify < verified_return < repair_chain < ecs_handoff
    assert ecs_handoff < consolidation < long_infer
    assert "PYTHONDONTWRITEBYTECODE=1" in source
    assert "ECS for launch $LAUNCH_ID already started" in source
    assert "refusing H20 writes" in source
    assert "quarantine_stale_r4_derived_root" in source
    assert "SHARED_LOCK=$SHARED_ROOT/.r4_stage2_phase.lock" in source
    assert 'SHARED_PHASE=h20' in source
    assert "_validate_stage1_consolidation" in source
    assert "_validate_label_reference" in source
    assert "_validate_long_chunks" in source
    assert '"$FINAL_GATE" verify --round-dir "$ROUND"' in source


def test_ecs_wrapper_runs_only_long_then_short_and_one_final_gate():
    source = ECS.read_text(encoding="utf-8")
    begin_gate = source.index('"$FINAL_GATE" begin --round-dir "$ROUND"')
    fit_long = source.index("run_year_phase fit_long fit-huayuan")
    aggregate_long = source.index(
        '"$POST" aggregate-huayuan --round r4',
        fit_long,
    )
    fit_short = source.index(
        "run_year_phase fit_short fit-huayuan-short",
        aggregate_long,
    )
    aggregate_short = source.index(
        '"$POST" aggregate-huayuan-short --round r4',
        fit_short,
    )
    final_gate = source.index('verify_final_gate --output "$FINAL_GATE_OUTPUT"', aggregate_short)
    assert begin_gate < fit_long < aggregate_long < fit_short < aggregate_short < final_gate

    assert "run_r4_postprocess_h20.exitcode" in source
    assert "run_r4_postprocess_h20.launch_id" in source
    assert 'EXPECTED_LONG_COUNT" == 1800' in source
    assert 'TARGET_LONG_COUNT" == 150' in source
    assert "AQH_R4_STAGE2_YEAR_WORKERS:-9" in source
    assert "AQH_R4_STAGE2_TREE_THREADS:-6" in source
    assert "YEAR_WORKERS * TREE_THREADS <= CPU_COUNT" in source
    assert "r4_stage2_gate.py" in source
    assert "FINAL_GATE_OUTPUT=$ROUND/results/stage2_gate.json" in source
    assert source.count('--launch-id "$LAUNCH_ID"') >= 3
    assert source.count('--h20-exitcode "$H20_EXITCODE"') == 2
    assert source.count('"$FINAL_GATE" begin') == 1
    assert source.count('"$FINAL_GATE" verify') == 1
    assert "run_r4_postprocess_ecs.lock" in source
    assert "run_r4_postprocess_ecs.pid" in source
    assert "run_r4_postprocess_ecs.exitcode" in source
    assert "fit-server" not in source
    assert "backtest_r3.py" not in source
    assert "rounds/r3/deployment" not in source


def test_ecs_rechecks_upstream_then_preserves_same_launch_pass_idempotently():
    source = ECS.read_text(encoding="utf-8")
    shared_claim = source.index("\nacquire_shared_phase_lock\n", source.index("flock -n 9"))
    idempotent_candidate = source.index("IDEMPOTENT_CANDIDATE=1", shared_claim)
    write_running = source.index('atomic_scalar 255 "$ECS_EXITCODE"', idempotent_candidate)
    h20_identity = source.index("H20_LAUNCH_FILE=", write_running)
    begin_gate = source.index('"$FINAL_GATE" begin --round-dir "$ROUND"', h20_identity)
    stage1_recheck = source.index('"$COORD" stage1-gate --round-dir "$ROUND"', h20_identity)
    long_recheck = source.index('"$POST" verify-long-completion --round r4', stage1_recheck)
    idempotent = source.index('"$(cat "$ECS_EXITCODE" 2>/dev/null || true)" == 0', long_recheck)
    idempotent_verify = source.index('verify_final_gate > "$LOG/idempotent_final_gate.log"', idempotent)
    fit_long = source.index("run_year_phase fit_long fit-huayuan", begin_gate)

    assert shared_claim < idempotent_candidate < write_running < h20_identity < begin_gate
    assert begin_gate < stage1_recheck < long_recheck < idempotent < idempotent_verify < fit_long
    assert "IDEMPOTENT_CONFIRMED=1" in source
    assert "write_failed_gate_report ecs-current-code-validation" in source


@pytest.mark.parametrize("script", [H20, ECS])
def test_stage2_wrappers_use_resolved_python_bounded_traps_and_ignore_explicit_tmp(script: Path):
    source = script.read_text(encoding="utf-8")
    assert "PY=$(command -v python3 || true)" in source
    assert '[[ -n "$PY" && -x "$PY" ]]' in source
    assert "bounded_terminate_children" in source
    assert 'kill -TERM -- "-$pgid"' in source
    assert 'kill -KILL -- "-$pgid"' in source
    assert "pgid_has_live_members" in source
    assert "reap_registered_leaders" in source
    assert "remove_active_pid" in source
    assert "pid_start_identity" in source
    assert "setsid bash -c 'kill -STOP" in source
    assert 'ACTIVE_RECORDS+=("$pid|$pgid|$start|$label")' in source
    assert "(( rc == 255 )) && rc=70" in source
    assert "! -path '*/*.tmp.*/*'" in source
    assert "rm -rf" not in source


def test_ecs_wrapper_uses_capacity_gated_node_local_scratch_and_signed_parent_attestation():
    source = ECS.read_text(encoding="utf-8")
    prepare = source.index('"$POST" prepare-stage2-inputs --round r4')
    capacity = source.index("SHM_AVAILABLE_BYTES=$(df -PB1", prepare)
    fit_long = source.index("run_year_phase fit_long fit-huayuan", capacity)

    assert "SHM_LAUNCH_ROOT=/dev/shm/aqh-r4-stage2-${LAUNCH_ID}" in source
    assert "WORK_ROOT=$SHM_LAUNCH_ROOT/work" in source
    assert "aqh.abcm.r4.stage2_scratch_owner.v1" in source
    assert '"hostname": sys.argv[5]' in source or '"hostname": sys.argv[4]' in source
    assert '"boot_id": sys.argv[6]' in source or '"boot_id": sys.argv[5]' in source
    assert '"pid_start"' in source
    assert "ambiguous legacy scratch roots lack strong owner proof" in source
    assert '"$(stat -f -c %T "$WORK_ROOT")" == tmpfs' in source
    assert "required_bytes_with_25pct_margin_and_1g_reserve" in source
    assert "SHM_AVAILABLE_BYTES >= REQUIRED_SHM_BYTES" in source
    assert "refusing Lakebase fallback" in source
    assert prepare < capacity < fit_long
    assert "AQH_R4_STAGE2_INPUT_ATTESTATION" in source
    assert "AQH_R4_STAGE2_ATTESTATION_KEY" in source
    assert "AQH_R4_STAGE2_MASTER_PID=$$" in source
    assert '"$(stat -c %a "$ATTESTATION")" == 400' in source
    assert "rollback_new_scratch_claim" in source
    assert "(( rc != 0 )) || SHM_HELD=0" in source
    assert '"$SHM_OWNER" "$CURRENT_HOST" "$CURRENT_BOOT_ID" "$LAUNCH_ID"' in source
    assert 'if payload["launch_id"] != sys.argv[4]:' in source
    assert '"$quarantine" "$stale_token" "$LAUNCH_ID"' in source
    assert 'owner.get("launch_id") != sys.argv[3]' in source
    assert "shutil.rmtree(root)" in source
    assert "rm -rf" not in source


def test_ecs_scratch_owner_with_different_launch_is_never_stale_reclaimed(
    tmp_path: Path,
):
    source = ECS.read_text(encoding="utf-8")
    match = re.search(
        r'inspect_scratch_owner\(\) \{\n  "\$PY" .*? <<\'PY\'\n'
        r"(?P<program>.*?)\nPY\n\}",
        source,
        flags=re.DOTALL,
    )
    assert match is not None
    owner = {
        "schema": "aqh.abcm.r4.stage2_scratch_owner.v1",
        "token": "e" * 48,
        "launch_id": "different-r4-stage2-launch",
        "hostname": "scratch-test-host",
        "boot_id": "scratch-test-boot",
        "pid": 999_999_999,
        "pid_start": "f" * 64,
        "started_at": "2026-07-21T00:00:00+00:00",
    }
    owner_path = tmp_path / "owner.json"
    owner_path.write_text(json.dumps(owner), encoding="utf-8")
    result = subprocess.run(
        [
            sys.executable,
            "-",
            str(owner_path),
            "scratch-test-host",
            "scratch-test-boot",
            PROBE_LAUNCH,
        ],
        input=match.group("program"),
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 45
    assert result.stdout == ""
    assert "launch identity differs; refusing cleanup" in result.stderr


@pytest.mark.parametrize("script", [H20, ECS])
def test_shared_phase_lock_contract_is_persistent_and_fail_closed(script: Path):
    source = script.read_text(encoding="utf-8")
    assert "mkdir \"$SHARED_LOCK\"" in source
    assert "aqh.abcm.r4.stage2_owner.v1" in source
    assert "CURRENT_HOST=$(runtime_hostname)" in source
    assert "CURRENT_BOOT_ID=$(runtime_boot_id)" in source
    assert 'CURRENT_PID_START=$(pid_start_identity "$$")' in source
    assert "cross-host shared owner; refusing stale inference" in source
    assert "different boot identity; refusing cleanup" in source
    assert "quarantined strongly-proven same-host stale lock" in source
    assert "rollback_new_shared_claim" in source
    assert 'if {path.name for path in lock.iterdir()} != {"owner.json"}' in source
    assert "(( rc != 0 )) || SHARED_HELD=0" in source
    assert 'return "$rc"' in source


def test_cross_plane_probe_is_mutually_exclusive_and_sigterm_releases(tmp_path: Path):
    lock = tmp_path / ".r4_stage2_phase.lock"
    holder = subprocess.Popen(
        ["bash", str(H20)],
        env=_probe_env(tmp_path, hold=30),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        _wait_for_path(lock / "owner.json")
        before = json.loads((lock / "owner.json").read_text(encoding="utf-8"))
        contender = subprocess.run(
            ["bash", str(ECS)],
            env=_probe_env(tmp_path),
            capture_output=True,
            text=True,
            timeout=10,
        )
        assert contender.returncode == 3
        assert json.loads((lock / "owner.json").read_text(encoding="utf-8")) == before
        holder.terminate()
        assert holder.wait(timeout=10) == 143
        assert not lock.exists()
    finally:
        if holder.poll() is None:
            holder.kill()
            holder.wait(timeout=5)


def test_cross_host_or_ambiguous_residue_is_never_removed(tmp_path: Path):
    lock = tmp_path / ".r4_stage2_phase.lock"
    lock.mkdir()
    foreign = _residue_owner(host="other-host", boot_id="other-boot")
    (lock / "owner.json").write_text(json.dumps(foreign), encoding="utf-8")
    result = subprocess.run(
        ["bash", str(ECS)],
        env=_probe_env(tmp_path),
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 3
    assert json.loads((lock / "owner.json").read_text(encoding="utf-8")) == foreign


def test_same_host_stale_residue_is_quarantined_not_deleted(tmp_path: Path):
    lock = tmp_path / ".r4_stage2_phase.lock"
    lock.mkdir()
    stale = _residue_owner(
        host="stage2-probe-host",
        boot_id="stage2-probe-boot",
        token="c" * 48,
    )
    (lock / "owner.json").write_text(json.dumps(stale), encoding="utf-8")
    result = subprocess.run(
        ["bash", str(H20)],
        env=_probe_env(tmp_path),
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
    assert not lock.exists()
    quarantines = list(tmp_path.glob(".r4_stage2_phase.lock.stale.*"))
    assert len(quarantines) == 1
    assert json.loads((quarantines[0] / "owner.json").read_text(encoding="utf-8")) == stale


def test_sigkill_residue_requires_strong_same_host_proof_before_reclaim(tmp_path: Path):
    lock = tmp_path / ".r4_stage2_phase.lock"
    holder = subprocess.Popen(
        ["bash", str(ECS)],
        env=_probe_env(tmp_path, hold=30),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    _wait_for_path(lock / "owner.json")
    holder.kill()
    assert holder.wait(timeout=5) < 0
    assert lock.exists()

    reclaim = subprocess.run(
        ["bash", str(H20)],
        env=_probe_env(tmp_path),
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert reclaim.returncode == 0, reclaim.stderr
    assert not lock.exists()
    assert len(list(tmp_path.glob(".r4_stage2_phase.lock.stale.*"))) == 1


@pytest.mark.parametrize("script", [H20, ECS])
def test_owned_incomplete_claim_is_rolled_back_after_injected_owner_write_failure(
    tmp_path: Path,
    script: Path,
):
    env = _probe_env(tmp_path)
    env["AQH_R4_STAGE2_LOCK_PROBE_FAIL_OWNER_WRITE"] = "1"
    result = subprocess.run(
        ["bash", str(script)],
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 3
    assert not (tmp_path / ".r4_stage2_phase.lock").exists()
    assert not list(tmp_path.glob(".r4_stage2_phase.lock.stale.*"))


@pytest.mark.parametrize("script", [H20, ECS])
def test_ambiguous_release_failure_retains_owner_lock_and_returns_nonzero(
    tmp_path: Path,
    script: Path,
):
    env = _probe_env(tmp_path)
    env["AQH_R4_STAGE2_LOCK_PROBE_FAIL_OWNER_RELEASE"] = "1"
    result = subprocess.run(
        ["bash", str(script)],
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
    )
    lock = tmp_path / ".r4_stage2_phase.lock"
    assert result.returncode == 73
    assert (lock / "owner.json").is_file()
    assert (lock / "injected.foreign").is_file()


@pytest.mark.parametrize("script", [H20, ECS])
def test_pgid_inspection_failure_retains_shared_lock_and_returns_nonzero(
    tmp_path: Path,
    script: Path,
):
    env = _probe_env(tmp_path)
    env["AQH_R4_STAGE2_LOCK_PROBE_FAIL_PGID_INSPECTION"] = "1"
    result = subprocess.run(
        ["bash", str(script)],
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
    )
    lock = tmp_path / ".r4_stage2_phase.lock"
    assert result.returncode == 71
    assert (lock / "owner.json").is_file()
    assert "cannot prove PGID 999999999 empty" in result.stderr
    assert "retaining shared lock" in result.stderr


@pytest.mark.parametrize(
    ("script", "exit_name", "wrapper"),
    [
        (H20, "run_r4_postprocess_h20.exitcode", "h20"),
        (ECS, "run_r4_postprocess_ecs.exitcode", "ecs"),
    ],
)
def test_failed_idempotent_revalidation_invalidates_old_success(
    tmp_path: Path,
    script: Path,
    exit_name: str,
    wrapper: str,
):
    old_pass = {
        "schema": "aqh.abcm.r4.stage2_gate.v3",
        "status": "PASS",
        "round": "r4",
        "launch": {"launch_id": PROBE_LAUNCH},
    }
    gate = tmp_path / "stage2_gate.json"
    gate.write_text(json.dumps(old_pass), encoding="utf-8")
    env = _probe_env(tmp_path)
    env["AQH_R4_STAGE2_LOCK_PROBE_FAIL_STALE_SUCCESS"] = "1"
    result = subprocess.run(
        ["bash", str(script)],
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 67
    assert (tmp_path / exit_name).read_text(encoding="utf-8").strip() == "67"
    failed = json.loads(gate.read_text(encoding="utf-8"))
    assert failed["schema"] == "aqh.abcm.r4.stage2_gate.v3"
    assert failed["status"] == "FAILED"
    assert failed["launch"]["launch_id"] == PROBE_LAUNCH
    assert failed["failure"]["wrapper"] == wrapper
    assert failed["failure"]["exit_code"] == 67
    assert not (tmp_path / ".r4_stage2_phase.lock").exists()
