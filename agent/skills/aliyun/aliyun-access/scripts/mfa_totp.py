#!/usr/bin/env python3
"""Generate and securely submit the aliyuncs RFC 6238 TOTP.

The Base32 seed is stored in the macOS login Keychain.  Normal operation reads
it with ``security find-generic-password`` and passes the six-digit result to
``bastion.py mfa --code-stdin``.  Neither the seed nor the generated code is
written to project files or placed in a process argument.
"""

from __future__ import annotations

import argparse
import base64
import ctypes
import getpass
import hashlib
import hmac
import os
import re
import struct
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
BASTION = HERE / "bastion.py"
KEYCHAIN_SERVICE = "com.alchemistquanthub.aliyuncs.totp"
DEFAULT_ACCOUNT = "aliyuncs"
DEFAULT_PERIOD = 30
DEFAULT_DIGITS = 6
ERR_SEC_ITEM_NOT_FOUND = -25300


class TotpError(ValueError):
    """Invalid or unavailable TOTP configuration."""


def normalize_secret(raw: str) -> str:
    """Return a validated, padding-free Base32 seed."""
    value = raw.strip()
    if value.lower().startswith("otpauth://"):
        parsed = urlparse(value)
        if parsed.scheme.lower() != "otpauth" or parsed.netloc.lower() != "totp":
            raise TotpError("only otpauth://totp URIs are supported")
        query = parse_qs(parsed.query)
        values = query.get("secret", [])
        if len(values) != 1:
            raise TotpError("otpauth URI must contain exactly one secret")
        algorithm = query.get("algorithm", ["SHA1"])[0].upper()
        digits = query.get("digits", [str(DEFAULT_DIGITS)])[0]
        period = query.get("period", [str(DEFAULT_PERIOD)])[0]
        if (algorithm, digits, period) != (
            "SHA1",
            str(DEFAULT_DIGITS),
            str(DEFAULT_PERIOD),
        ):
            raise TotpError(
                "aliyuncs requires SHA1, 6 digits, and a 30-second period"
            )
        value = values[0]
    value = re.sub(r"[\s-]+", "", value).upper().rstrip("=")
    if not value or not re.fullmatch(r"[A-Z2-7]+", value):
        raise TotpError("TOTP key must be a valid Base32 string")
    _decode_secret(value)
    return value


def _decode_secret(secret: str) -> bytes:
    padded = secret + "=" * ((8 - len(secret) % 8) % 8)
    try:
        decoded = base64.b32decode(padded, casefold=True)
    except (ValueError, base64.binascii.Error) as exc:
        raise TotpError("TOTP key is not valid Base32") from exc
    if not decoded:
        raise TotpError("TOTP key decodes to an empty value")
    return decoded


def hotp(secret: str, counter: int, *, digits: int = DEFAULT_DIGITS) -> str:
    if counter < 0:
        raise TotpError("HOTP counter must be non-negative")
    if not 6 <= digits <= 10:
        raise TotpError("digits must be between 6 and 10")
    digest = hmac.new(
        _decode_secret(normalize_secret(secret)),
        struct.pack(">Q", counter),
        hashlib.sha1,
    ).digest()
    offset = digest[-1] & 0x0F
    binary = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return f"{binary % (10**digits):0{digits}d}"


def totp_at(
    secret: str,
    timestamp: float,
    *,
    period: int = DEFAULT_PERIOD,
    digits: int = DEFAULT_DIGITS,
) -> str:
    if period <= 0:
        raise TotpError("period must be positive")
    return hotp(secret, int(timestamp) // period, digits=digits)


def seconds_remaining(timestamp: float, *, period: int = DEFAULT_PERIOD) -> int:
    if period <= 0:
        raise TotpError("period must be positive")
    remainder = period - (int(timestamp) % period)
    return period if remainder == 0 else remainder


def _keychain_libraries():
    try:
        security = ctypes.CDLL(
            "/System/Library/Frameworks/Security.framework/Security"
        )
        core_foundation = ctypes.CDLL(
            "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation"
        )
    except OSError as exc:
        raise TotpError("macOS Security.framework is unavailable") from exc

    uint32 = ctypes.c_uint32
    void_p = ctypes.c_void_p
    void_pp = ctypes.POINTER(void_p)
    security.SecKeychainFindGenericPassword.argtypes = [
        void_p,
        uint32,
        ctypes.c_char_p,
        uint32,
        ctypes.c_char_p,
        ctypes.POINTER(uint32),
        void_pp,
        void_pp,
    ]
    security.SecKeychainFindGenericPassword.restype = ctypes.c_int32
    security.SecKeychainAddGenericPassword.argtypes = [
        void_p,
        uint32,
        ctypes.c_char_p,
        uint32,
        ctypes.c_char_p,
        uint32,
        void_p,
        void_pp,
    ]
    security.SecKeychainAddGenericPassword.restype = ctypes.c_int32
    security.SecKeychainItemModifyAttributesAndData.argtypes = [
        void_p,
        void_p,
        uint32,
        void_p,
    ]
    security.SecKeychainItemModifyAttributesAndData.restype = ctypes.c_int32
    security.SecKeychainItemFreeContent.argtypes = [void_p, void_p]
    security.SecKeychainItemFreeContent.restype = ctypes.c_int32
    core_foundation.CFRelease.argtypes = [void_p]
    core_foundation.CFRelease.restype = None
    return security, core_foundation


def _keychain_identity(account: str) -> tuple[bytes, bytes]:
    return KEYCHAIN_SERVICE.encode("utf-8"), account.encode("utf-8")


def _read_keychain_secret(account: str) -> str:
    security, _core_foundation = _keychain_libraries()
    service, encoded_account = _keychain_identity(account)
    password_length = ctypes.c_uint32()
    password_data = ctypes.c_void_p()
    status = security.SecKeychainFindGenericPassword(
        None,
        len(service),
        service,
        len(encoded_account),
        encoded_account,
        ctypes.byref(password_length),
        ctypes.byref(password_data),
        None,
    )
    if status == ERR_SEC_ITEM_NOT_FOUND:
        raise TotpError(
            "aliyuncs TOTP key is not enrolled in macOS Keychain; "
            "run `mfa_totp.py enroll`"
        )
    if status != 0:
        raise TotpError(f"unable to read aliyuncs TOTP key (OSStatus {status})")
    try:
        raw = ctypes.string_at(password_data, password_length.value)
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise TotpError("Keychain TOTP key is not UTF-8 text") from exc
    finally:
        security.SecKeychainItemFreeContent(None, password_data)


def _write_keychain_secret(secret: str, account: str) -> None:
    security, core_foundation = _keychain_libraries()
    service, encoded_account = _keychain_identity(account)
    encoded_secret = secret.encode("utf-8")
    secret_buffer = ctypes.create_string_buffer(encoded_secret)
    item_ref = ctypes.c_void_p()
    status = security.SecKeychainFindGenericPassword(
        None,
        len(service),
        service,
        len(encoded_account),
        encoded_account,
        None,
        None,
        ctypes.byref(item_ref),
    )
    try:
        if status == 0:
            status = security.SecKeychainItemModifyAttributesAndData(
                item_ref,
                None,
                len(encoded_secret),
                ctypes.cast(secret_buffer, ctypes.c_void_p),
            )
        elif status == ERR_SEC_ITEM_NOT_FOUND:
            status = security.SecKeychainAddGenericPassword(
                None,
                len(service),
                service,
                len(encoded_account),
                encoded_account,
                len(encoded_secret),
                ctypes.cast(secret_buffer, ctypes.c_void_p),
                ctypes.byref(item_ref),
            )
        if status != 0:
            raise TotpError(f"unable to store aliyuncs TOTP key (OSStatus {status})")
    finally:
        if item_ref.value:
            core_foundation.CFRelease(item_ref)


def load_secret(account: str = DEFAULT_ACCOUNT) -> str:
    if sys.platform != "darwin":
        raise TotpError("macOS Keychain is required for the aliyuncs TOTP key")
    return normalize_secret(_read_keychain_secret(account))


def store_secret(secret: str, account: str = DEFAULT_ACCOUNT) -> None:
    """Store a seed through Security.framework without argv or temp files."""
    if sys.platform != "darwin":
        raise TotpError("macOS Keychain is required for the aliyuncs TOTP key")
    normalized = normalize_secret(secret)
    _write_keychain_secret(normalized, account)


def cmd_enroll(args: argparse.Namespace) -> int:
    if args.secret_stdin:
        raw = sys.stdin.readline()
    else:
        raw = getpass.getpass("aliyuncs Base32/otpauth key: ")
    store_secret(raw, args.account)
    # Read the item back and validate the exact retrieval path used by submit.
    load_secret(args.account)
    print("[mfa-totp] key enrolled in macOS Keychain; no project file was written")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    load_secret(args.account)
    remaining = seconds_remaining(time.time())
    print(
        "[mfa-totp] Keychain entry is valid "
        f"(SHA1, {DEFAULT_DIGITS} digits, {DEFAULT_PERIOD}s period, "
        f"current window remaining={remaining}s)"
    )
    return 0


def _resolve_state_dir() -> Path:
    explicit = (os.environ.get("AQH_BASTION_STATE_DIR") or "").strip()
    if explicit:
        return Path(explicit).expanduser().resolve()
    for base in (Path.cwd().resolve(), HERE):
        for cand in (base, *base.parents):
            if (cand / "config" / "auto_compute.yaml").is_file() or (cand / ".git").exists():
                return cand / "logs" / "bastion" / ".sessions"
    return Path.home() / ".cache" / "aliyun-access" / "sessions"


_STATE_DIR = _resolve_state_dir()


def claim_code(
    account: str = DEFAULT_ACCOUNT, min_remaining: int = 20
) -> str:
    """Return a TOTP code whose 30 s window has never been submitted before.

    The bastion may reject a code that was already consumed by a concurrent
    login (another agent, the keeper, or a retry).  The last claimed *counter*
    (time // 30, not the code) is persisted under an flock so every login uses a
    fresh window; a back-to-back login waits at most one period.
    """
    import fcntl

    if not 1 <= min_remaining < DEFAULT_PERIOD:
        raise TotpError(f"min_remaining must be between 1 and {DEFAULT_PERIOD - 1}")
    secret = load_secret(account)
    _STATE_DIR.mkdir(parents=True, exist_ok=True)
    state = _STATE_DIR / "totp.last_counter"
    with open(_STATE_DIR / "totp.lock", "a+", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        try:
            last = int(state.read_text(encoding="utf-8").strip() or -1)
        except (FileNotFoundError, ValueError):
            last = -1
        while True:
            now = time.time()
            counter = int(now) // DEFAULT_PERIOD
            if counter <= last:
                time.sleep(seconds_remaining(now) + 0.2)
                continue
            if seconds_remaining(now) < min_remaining:
                time.sleep(seconds_remaining(now) + 0.2)
                continue
            break
        state.write_text(f"{counter}\n", encoding="utf-8")
        return hotp(secret, counter)


def cmd_submit(args: argparse.Namespace) -> int:
    if args.line < 1:
        raise TotpError("asset line must be a positive integer")
    code = claim_code(args.account, args.min_remaining)
    command = [
        sys.executable,
        str(BASTION),
        "mfa",
        "--code-stdin",
        "--line",
        str(args.line),
        "--session",
        args.session,
    ]
    if args.remote:
        command.extend(["--remote", args.remote])
    if args.run:
        command.extend(["--run", args.run])
    try:
        result = subprocess.run(
            command,
            input=code + "\n",
            check=False,
            text=True,
        )
    finally:
        code = ""
    return result.returncode


def cmd_selftest(_args: argparse.Namespace) -> int:
    # RFC 6238 Appendix B, SHA-1 test seed and 8-digit expected values.
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    vectors = {
        59: "94287082",
        1_111_111_109: "07081804",
        1_111_111_111: "14050471",
        1_234_567_890: "89005924",
        2_000_000_000: "69279037",
        20_000_000_000: "65353130",
    }
    for timestamp, expected in vectors.items():
        actual = totp_at(secret, timestamp, digits=8)
        if actual != expected:
            raise TotpError(
                f"RFC 6238 vector failed at {timestamp}: {actual} != {expected}"
            )
    if normalize_secret("jbsw-y3dp ehpk3pxp") != "JBSWY3DPEHPK3PXP":
        raise TotpError("Base32 normalization selftest failed")
    print("mfa_totp selftest: PASS")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--account", default=DEFAULT_ACCOUNT)
    subparsers = parser.add_subparsers(dest="action", required=True)

    enroll = subparsers.add_parser("enroll")
    enroll.add_argument(
        "--secret-stdin",
        action="store_true",
        help="read the seed from stdin instead of a no-echo prompt",
    )
    enroll.set_defaults(fn=cmd_enroll)

    status = subparsers.add_parser("status")
    status.set_defaults(fn=cmd_status)

    submit = subparsers.add_parser("submit")
    submit.add_argument("--remote", default="", help="default: the sole configured remote")
    submit.add_argument("--session", default="default")
    submit.add_argument("--run", default="")
    submit.add_argument("--line", type=int, default=1)
    submit.add_argument("--min-remaining", type=int, default=20)
    submit.set_defaults(fn=cmd_submit)

    selftest = subparsers.add_parser("selftest")
    selftest.set_defaults(fn=cmd_selftest)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        return args.fn(args)
    except TotpError as exc:
        print(f"[mfa-totp] {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
