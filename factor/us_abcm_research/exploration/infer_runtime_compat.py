#!/usr/bin/env python3
"""只用于既有 r2 checkpoint 的 serving/formal I/O 兼容启动。

训练完成后首次推理依次暴露 ``_atomic_npz(path, **arrays)`` 与业务元数据
``path=...`` 的 Python 参数冲突，以及 Pandas 日期 ``object`` 数组不能在
``allow_pickle=False`` 下读取。训练 pack/checkpoint 已绑定修复前脚本 SHA，
因此这里不改写任何训练产物，而是严格证明当前 ``train_r1.py`` 只包含这两处
已知 serving 序列化修复，再以训练时身份执行 infer/verify-serving/formal，
并额外记录真实运行时代码 SHA 与本启动器 SHA。任何训练命令都 fail-closed。
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import torch

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import train_r1 as runtime  # noqa: E402


PATCH_ID = "serving_io_compat_v2"
ALLOWED_COMMANDS = frozenset({"infer", "verify-serving", "formal"})

_ORIGINAL_ATOMIC_NPZ = b'''def _atomic_npz(path: Path, **arrays) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    try:
        with tmp.open("wb") as handle:
            np.savez_compressed(handle, **arrays)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
'''

_PATCHED_ATOMIC_NPZ = b'''def _atomic_npz(output_path: Path, **arrays) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = output_path.with_name(f"{output_path.name}.tmp.{os.getpid()}")
    try:
        with tmp.open("wb") as handle:
            np.savez_compressed(handle, **arrays)
        os.replace(tmp, output_path)
    finally:
        tmp.unlink(missing_ok=True)
'''

_ORIGINAL_DATES_WRITE = (
    b'                dates=expected_index.strftime("%Y%m%d").to_numpy(),\n'
)
_PATCHED_DATES_WRITE = (
    b'                dates=expected_index.strftime("%Y%m%d").to_numpy(dtype="U8"),\n'
)


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_compatibility() -> tuple[dict[str, str], dict[str, str]]:
    """证明当前运行时仅含已批准 I/O 补丁，返回训练/运行时双身份。"""
    # 只读一个小型 checkpoint manifest 取得训练身份；正式命令随后仍由
    # runtime.load_pack() 对完整 pack 做一次且仅一次的内容/身份校验。
    reference_checkpoint = runtime._ckpt_path(
        runtime.FIRST_MODEL_YEAR, runtime.FM.SEEDS[0]
    )
    checkpoint = torch.load(
        reference_checkpoint, map_location="cpu", weights_only=False
    )
    manifest = checkpoint.get("manifest") if isinstance(checkpoint, dict) else None
    training_code = manifest.get("code_sha256") if isinstance(manifest, dict) else None
    if not isinstance(training_code, dict):
        raise RuntimeError(
            f"参考 checkpoint 缺合法 code_sha256: {reference_checkpoint}"
        )

    runtime_code = runtime._code_sha256()
    for name in ("factor_r1.py", "factor.py"):
        if runtime_code.get(name) != training_code.get(name):
            raise RuntimeError(f"{name} 训练/运行时代码漂移，拒绝 compatibility runtime")

    trainer_path = Path(runtime.__file__).resolve()
    source = trainer_path.read_bytes()
    if source.count(_PATCHED_ATOMIC_NPZ) != 1:
        raise RuntimeError("train_r1.py 未精确包含唯一 atomic_npz 已批准补丁")
    if _ORIGINAL_ATOMIC_NPZ in source:
        raise RuntimeError("train_r1.py 同时包含新旧 atomic_npz，拒绝运行")
    if source.count(_PATCHED_DATES_WRITE) != 1:
        raise RuntimeError("train_r1.py 未精确包含唯一 dates U8 已批准补丁")
    if _ORIGINAL_DATES_WRITE in source:
        raise RuntimeError("train_r1.py 同时包含新旧 dates 写法，拒绝运行")
    normalized = source.replace(_PATCHED_ATOMIC_NPZ, _ORIGINAL_ATOMIC_NPZ, 1)
    normalized = normalized.replace(_PATCHED_DATES_WRITE, _ORIGINAL_DATES_WRITE, 1)
    if _sha256_bytes(normalized) != training_code.get("train_r1.py"):
        raise RuntimeError("train_r1.py 除 atomic_npz 补丁外仍有漂移，拒绝运行")
    return dict(training_code), dict(runtime_code)


def _install_runtime_audit(
        training_code: dict[str, str], runtime_code: dict[str, str]) -> None:
    """保留训练身份门禁，同时给新产物追加真实 runtime 审计字段。"""
    patch_sha256 = _sha256_file(Path(__file__).resolve())
    runtime_code_json = json.dumps(runtime_code, sort_keys=True)

    def training_identity() -> dict[str, str]:
        return dict(training_code)

    original_npz = runtime._atomic_npz

    def audited_npz(output_path: Path, **arrays) -> None:
        arrays = dict(arrays)
        arrays["runtime_patch"] = np.asarray(PATCH_ID)
        arrays["runtime_patch_sha256"] = np.asarray(patch_sha256)
        arrays["runtime_code_sha256_json"] = np.asarray(runtime_code_json)
        original_npz(output_path, **arrays)

    original_json = runtime._atomic_json_dump

    def audited_json_dump(payload: dict, output_path: Path) -> None:
        # 原函数在 formal 写后会把读回 JSON 与同一个 manifest 对象精确比较；
        # 因此这里显式更新该对象，再交给原子 writer，而不是只写一个副本。
        payload["runtime_patch"] = PATCH_ID
        payload["runtime_patch_sha256"] = patch_sha256
        payload["runtime_code_sha256"] = runtime_code
        original_json(payload, output_path)

    runtime._code_sha256 = training_identity
    runtime._atomic_npz = audited_npz
    runtime._atomic_json_dump = audited_json_dump


def main() -> int:
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command not in ALLOWED_COMMANDS:
        raise SystemExit(
            f"compatibility runtime 仅允许 {sorted(ALLOWED_COMMANDS)}，收到 {command!r}"
        )
    training_code, runtime_code = _validate_compatibility()
    _install_runtime_audit(training_code, runtime_code)
    return runtime.main()


if __name__ == "__main__":
    raise SystemExit(main())
