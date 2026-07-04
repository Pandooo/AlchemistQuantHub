"""state — `.aqh/init_state.json` 读写 (断点续跑状态载体)。

schema:1 — answers 只存无 secret 应答 (user/pool/cloud_root/profile),
steps{name:{status,at}} 记录步骤完成态, fingerprints{} 记录云端配置指纹。
仅标准库 (venv 前即可用)。
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

SCHEMA = 1


@dataclass
class InitState:
    path: Path
    answers: dict = field(default_factory=dict)
    steps: dict = field(default_factory=dict)
    fingerprints: dict = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path) -> "InitState":
        """读状态文件; 缺失/损坏/schema 不符 → 全新状态 (不报错, 可重建)。"""
        st = cls(path=Path(path))
        try:
            data = json.loads(st.path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and int(data.get("schema", 0)) == SCHEMA:
                st.answers = dict(data.get("answers") or {})
                st.steps = dict(data.get("steps") or {})
                st.fingerprints = dict(data.get("fingerprints") or {})
        except FileNotFoundError:
            pass
        except (json.JSONDecodeError, OSError, ValueError, TypeError):
            pass  # 损坏视为全新 (doctor 会给出 warn)
        return st

    def save(self) -> None:
        """原子落盘 (tmp + rename), 中文不转义。"""
        payload = {
            "schema": SCHEMA,
            "answers": self.answers,
            "steps": self.steps,
            "fingerprints": self.fingerprints,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(self.path)

    def mark_done(self, name: str) -> None:
        self.steps[name] = {"status": "done", "at": datetime.now().isoformat(timespec="seconds")}

    def done(self, name: str) -> bool:
        return (self.steps.get(name) or {}).get("status") == "done"

    def reset(self) -> None:
        """--fresh: 清空内存状态并删除状态文件。"""
        self.answers.clear()
        self.steps.clear()
        self.fingerprints.clear()
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass
