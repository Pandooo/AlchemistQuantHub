#!/usr/bin/env python3
"""CC Hook: PreToolUse -> Read

消费 .data/raw/**/*.parquet 前, 强制 agent 先读对应文档。
直接 Read .data/matrix 或 .data/temp_matrix parquet 会被阻断, 必须走
MatrixAdapter / quant_core.data.matrix CLI。

机制: 维护 session 级状态文件记录已读文档, parquet Read 时检查。
未读 → block + 提示; 已读 → allow。

用法 (.claude/settings.local.json):
  PreToolUse matcher="Read"
  .venv/bin/python3 agent/gateway/cc_hooks/on_parquet_read_guard.py
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path

from matrix_access_guard import guard_read

STATE_DIR = Path(__file__).resolve().parent / ".state"
STATE_DIR.mkdir(parents=True, exist_ok=True)

ROOT = Path(__file__).resolve().parents[3]


def _state_file() -> Path:
    return STATE_DIR / f"md_reads_{os.getppid()}.json"


def _load_state() -> dict:
    sf = _state_file()
    if sf.exists():
        try:
            return json.loads(sf.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"pid": os.getppid(), "docs_read": {}}


def _save_state(state: dict) -> None:
    state["updated_at"] = datetime.now().isoformat(timespec="seconds")
    _state_file().write_text(
        json.dumps(state, ensure_ascii=False), encoding="utf-8"
    )


def _normalize(file_path: str) -> str:
    """将绝对路径转为相对于项目根的路径。"""
    try:
        return str(Path(file_path).resolve().relative_to(ROOT))
    except ValueError:
        return file_path


def _required_docs(rel_path: str) -> tuple[list[str], list[str]]:
    """给定 parquet 的相对路径, 返回 (必读文档, 建议文档)。

    matrix 层: 同名 .md (必读)
    raw 层: 由深至浅搜索父级目录 —
      必读: 最近的 FIELD_INDEX.md + 所在目录 README.md
      建议: 路径上游其余 README.md
    """
    parts = Path(rel_path).parts

    # .data/matrix/<name>.parquet (legacy 单文件) 与
    # .data/matrix/<name>/<YYYY-MM-DD>.parquet (目录式单日存储) → .data/matrix/<name>.md
    if len(parts) >= 3 and parts[0] == ".data" and parts[1] == "matrix":
        name = parts[2] if len(parts) >= 4 else Path(rel_path).stem
        return [f".data/matrix/{name}.md"], []

    # .data/raw/<source>/.../*.parquet → 由深至浅搜索
    # 必读: 最近的 FIELD_INDEX.md + parquet 所在目录的 README.md (最多 2 个)
    # 建议: 路径上游其余 README.md (不阻断, 仅附注)
    if len(parts) >= 4 and parts[0] == ".data" and parts[1] == "raw":
        required: list[str] = []
        recommended: list[str] = []
        field_index_found = False
        parquet_dir = Path(rel_path).parent

        cur = parquet_dir
        stop_at = Path(".data", "raw")
        while cur != stop_at and str(cur).startswith(".data/raw/"):
            readme = cur / "README.md"
            if (ROOT / readme).exists():
                if cur == parquet_dir:
                    required.append(str(readme))
                else:
                    recommended.append(str(readme))
            if not field_index_found:
                fi = cur / "FIELD_INDEX.md"
                if (ROOT / fi).exists():
                    required.insert(0, str(fi))
                    field_index_found = True
            cur = cur.parent

        return required, recommended

    return [], []

    return []


def _check_read(docs: list[str], state: dict) -> list[str]:
    """返回 docs 中尚未读过的文件列表。"""
    read_set = set(state.get("docs_read", {}).keys())
    return [d for d in docs if d not in read_set]


def main():
    try:
        if not sys.stdin.isatty():
            payload = json.load(sys.stdin)
        else:
            payload = {}
    except Exception:
        payload = {}

    file_path = payload.get("tool_input", {}).get("file_path", "")
    if not file_path:
        return

    # 快速路径: 与 .data 无关 → 放行
    if ".data" not in file_path and ".data" not in str(Path(file_path)):
        return

    rel = _normalize(file_path)

    # 读 .md → 记录到状态
    if rel.endswith(".md"):
        state = _load_state()
        state["docs_read"][rel] = datetime.now().isoformat(timespec="seconds")
        _save_state(state)
        return

    # 读 .parquet → matrix 直接阻断; raw 检查前置文档
    if not rel.endswith(".parquet"):
        return

    matrix_decision = guard_read(file_path, ROOT)
    if matrix_decision.block:
        print(json.dumps({"decision": "block", "reason": matrix_decision.reason}, ensure_ascii=False))
        return

    if not rel.startswith(".data/raw/"):
        return

    required, recommended = _required_docs(rel)
    if not required:
        return

    state = _load_state()
    missing = _check_read(required, state)

    if not missing:
        return

    # 构建 block 消息
    read_cmds = "\n".join(f"  Read {m}" for m in missing)
    hint = (
        f"[DATA DISCIPLINE] 消费 raw 数据前必须先读相关文档。\n"
        f"请先执行:\n{read_cmds}\n"
    )
    unrec_rec = _check_read(recommended, state)
    if unrec_rec:
        hint += "建议也读:\n" + "\n".join(f"  Read {m}" for m in unrec_rec) + "\n"
    hint += "(规则: CLAUDE.md §数据层消费纪律)"

    print(json.dumps({"decision": "block", "reason": hint}))


if __name__ == "__main__":
    main()
