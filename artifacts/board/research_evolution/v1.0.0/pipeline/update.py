"""研究试验看板 — 页面数据生成 (npm run update, 在项目根目录执行).

只读统一状态库 (research_ledger 汇总表): 先从各研究的 EVOLUTION.jsonl 刷新汇总表,
再把看板数据写到 assets/data/board.json 与 _built.json (原子替换)。确定性, 不调用 LLM。
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path

ARTIFACT_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = ARTIFACT_DIR.parents[3]
if str(PROJECT_ROOT) not in sys.path:  # 项目内路径 (P11 允许)
    sys.path.insert(0, str(PROJECT_ROOT))

from quant_core.evolution import KINDS, STATUSES, VERDICTS  # noqa: E402
from quant_core.state_index import query  # noqa: E402
from quant_core.state_index.scanner import scan_research_evolution  # noqa: E402


def _write_json(path: Path, data: object) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def main() -> int:
    scanned = scan_research_evolution()
    ledgers = query.list_research_ledgers(with_board=True)
    meta = json.loads((ARTIFACT_DIR / "artifact.json").read_text(encoding="utf-8"))
    version = meta.get("version") or meta.get("frame_version")
    projects = [L["board"] for L in ledgers if L.get("board")]
    projects.sort(key=lambda b: (b.get("summary") or {}).get("last_event_at") or "", reverse=True)
    built_at = datetime.now().astimezone().isoformat(timespec="seconds")
    board = {
        "built_at": built_at,
        "frame_version": version,
        "labels": {"kind": KINDS, "status": STATUSES, "verdict": VERDICTS},
        "projects": projects,
    }
    data_dir = ARTIFACT_DIR / "assets" / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    _write_json(data_dir / "board.json", board)
    _write_json(data_dir / "_built.json", {
        "built_at": built_at,
        "frame_version": version,
        "projects": len(projects),
        "nodes": sum(len(p.get("nodes") or []) for p in projects),
        "ledgers_scanned": scanned,
    })
    print(f"看板数据已更新: {len(projects)} 个研究, "
          f"{sum(len(p.get('nodes') or []) for p in projects)} 个试验 ({built_at})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
