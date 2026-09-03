"""RQAlpha 状态检查点 mod。

只负责把引擎 ``Persistable`` 对象的原始字节按交易日原子落盘，并在指定日期恢复
白名单对象。策略状态和历史结果由上层 ``relay`` 模块管理。
"""

from __future__ import annotations

import hashlib
import os
import re
from collections.abc import Iterable
from datetime import date
from pathlib import Path

from rqalpha.interface import AbstractMod, AbstractPersistProvider

_SAFE_KEY = re.compile(r"^[A-Za-z0-9_.-]+$")


class DirectoryPersistProvider(AbstractPersistProvider):
    """按 ``state_versions/<key>/<date>.bin`` 保存 RQAlpha 原生状态。"""

    def __init__(
        self,
        *,
        env,
        root: str | Path,
        load_date: date | None = None,
        save_keys: Iterable[str] = ("portfolio", "broker"),
        restore_keys: Iterable[str] = ("portfolio", "broker"),
    ) -> None:
        self._env = env
        self.root = Path(root)
        self.load_date = load_date
        self.save_keys = frozenset(str(key) for key in save_keys)
        self.restore_keys = frozenset(str(key) for key in restore_keys)
        self.state_root = self.root / "state_versions"
        self.state_root.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _validate_key(key: str) -> str:
        key = str(key)
        if not _SAFE_KEY.fullmatch(key):
            raise ValueError(f"非法检查点状态键: {key!r}")
        return key

    def _current_date(self) -> date | None:
        trading_dt = getattr(self._env, "trading_dt", None)
        if trading_dt is None:
            return None
        return trading_dt.date()

    def store(self, key, value) -> None:
        key = self._validate_key(key)
        if key not in self.save_keys:
            return
        trading_date = self._current_date()
        if trading_date is None:
            return
        target_dir = self.state_root / key
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / f"{trading_date.isoformat()}.bin"
        temporary = target.with_name(f".{target.name}.{os.getpid()}.tmp")
        temporary.write_bytes(value)
        os.replace(temporary, target)
        checksum = target.with_suffix(f"{target.suffix}.sha256")
        checksum_tmp = checksum.with_name(f".{checksum.name}.{os.getpid()}.tmp")
        checksum_tmp.write_text(hashlib.sha256(value).hexdigest(), encoding="ascii")
        os.replace(checksum_tmp, checksum)

    def load(self, key):
        key = self._validate_key(key)
        if key not in self.restore_keys or self.load_date is None:
            return None
        key_dir = self.state_root / key
        if not key_dir.is_dir():
            return None
        candidates = [path for path in key_dir.glob("*.bin") if path.stem <= self.load_date.isoformat()]
        if not candidates:
            return None
        selected = max(candidates, key=lambda path: path.stem)
        value = selected.read_bytes()
        checksum = selected.with_suffix(f"{selected.suffix}.sha256")
        if not checksum.is_file():
            raise RuntimeError(f"检查点缺少校验文件: {selected}")
        expected = checksum.read_text(encoding="ascii").strip()
        actual = hashlib.sha256(value).hexdigest()
        if expected != actual:
            raise RuntimeError(f"检查点校验失败: {selected}")
        return value

    def should_resume(self):
        return self.load_date is not None

    def should_run_init(self):
        return True


class RelayPersistMod(AbstractMod):
    """将目录型 provider 注入 RQAlpha 环境。"""

    def start_up(self, env, mod_config) -> None:
        raw_load_date = getattr(mod_config, "load_date", None)
        load_date = date.fromisoformat(raw_load_date) if raw_load_date else None
        provider = DirectoryPersistProvider(
            env=env,
            root=mod_config.root,
            load_date=load_date,
            save_keys=getattr(mod_config, "save_keys", ("portfolio", "broker")),
            restore_keys=getattr(
                mod_config,
                "restore_keys",
                ("portfolio", "broker"),
            ),
        )
        env.set_persist_provider(provider)
        self.provider = provider

    def tear_down(self, code, exception=None) -> None:  # noqa: ARG002
        return None


def load_mod():
    """RQAlpha 加载 mod 的约定入口。"""

    return RelayPersistMod()


__all__ = ["DirectoryPersistProvider", "RelayPersistMod", "load_mod"]
