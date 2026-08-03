from __future__ import annotations

import argparse
import importlib.util
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = ROOT / "agent" / "skills" / "compute" / "aliyuncs" / "scripts"
TOTP_SCRIPT = SCRIPT_DIR / "mfa_totp.py"
SMS_SCRIPT = SCRIPT_DIR / "mfa_sms_imsg.sh"
SKILL = SCRIPT_DIR.parent / "SKILL.md"


@pytest.fixture
def mfa_totp():
    spec = importlib.util.spec_from_file_location("aliyuncs_mfa_totp", TOTP_SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_totp_matches_rfc6238_sha1_vectors(mfa_totp):
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    vectors = {
        59: "94287082",
        1_111_111_109: "07081804",
        1_111_111_111: "14050471",
        1_234_567_890: "89005924",
        2_000_000_000: "69279037",
        20_000_000_000: "65353130",
    }

    assert {
        timestamp: mfa_totp.totp_at(secret, timestamp, digits=8)
        for timestamp in vectors
    } == vectors


def test_totp_accepts_base32_and_otpauth_input(mfa_totp):
    expected = "JBSWY3DPEHPK3PXP"
    assert mfa_totp.normalize_secret("jbsw-y3dp ehpk3pxp") == expected
    assert (
        mfa_totp.normalize_secret(
            "otpauth://totp/AQH:aliyuncs?secret=JBSWY3DPEHPK3PXP&issuer=AQH"
        )
        == expected
    )


def test_submit_keeps_secret_and_code_out_of_argv(monkeypatch, mfa_totp):
    secret = "JBSWY3DPEHPK3PXP"
    code = "123456"
    calls: list[tuple[list[str], dict]] = []
    monkeypatch.setattr(mfa_totp, "load_secret", lambda _account: secret)
    monkeypatch.setattr(
        mfa_totp,
        "_fresh_code",
        lambda actual_secret, _remaining: code
        if actual_secret == secret
        else pytest.fail("wrong secret"),
    )

    def fake_run(argv, **kwargs):
        calls.append((argv, kwargs))
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(mfa_totp.subprocess, "run", fake_run)
    args = argparse.Namespace(
        account="aliyuncs",
        remote="panyue",
        session="ecs",
        run="/tmp/aqh-run",
        line=1,
        min_remaining=20,
    )

    assert mfa_totp.cmd_submit(args) == 0
    assert len(calls) == 1
    argv, kwargs = calls[0]
    assert secret not in argv
    assert code not in argv
    assert argv[2:4] == ["mfa", "--code-stdin"]
    assert kwargs["input"] == code + "\n"
    assert kwargs["text"] is True


def test_keychain_store_uses_native_writer_not_subprocess(monkeypatch, mfa_totp):
    secret = "JBSWY3DPEHPK3PXP"
    writes: list[tuple[str, str]] = []
    monkeypatch.setattr(mfa_totp.sys, "platform", "darwin")
    monkeypatch.setattr(
        mfa_totp,
        "_write_keychain_secret",
        lambda value, account: writes.append((value, account)),
    )
    mfa_totp.store_secret(secret)

    assert writes == [(secret, "aliyuncs")]


def test_sms_helper_selftest_and_rowid_compensators():
    result = subprocess.run(
        [str(SMS_SCRIPT), "--selftest"],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    source = SMS_SCRIPT.read_text(encoding="utf-8")
    assert "sqlite_otp_since" in source
    assert "sqlite_candidate_chat_ids" in source
    assert "auth_started_epoch" in source
    assert "chat_message_join" in source
    assert "last_message_at //" not in source
    assert 'history --chat-id "$chat_id" --limit 5' in source
    assert '--start "$trigger_utc"' not in source


def test_skill_freezes_requested_mfa_priority_and_secret_boundary():
    text = SKILL.read_text(encoding="utf-8")
    ordered = [
        "**第一优先级：Bash + `imsg` 短信通道**",
        "**第二优先级：基于密钥本地计算 TOTP**",
        "**第三优先级：通过 Computer Use 查看“信息”App**",
        "**第四优先级：Chrome 页面验证码**",
    ]
    positions = [text.index(item) for item in ordered]
    assert positions == sorted(positions)
    assert "60 秒 / 120 秒 / 180 秒" in text
    assert "TOTP key 只允许存放在 macOS 钥匙串" in text
