#!/usr/bin/env python3
"""项目侧 MAC 语料构建入口。

本文件只编排 canonical data skill，不连接 Oracle、不直接读取 `.data/raw`。

流程:
1. 远端运行 mac_export.py，使用独立 MAC 连接配置导出 mac_* 源表。
2. 本地运行 mkt_import.py 原子安装到独立 `.data/raw/mac/`。
3. 运行本入口，由 data skill 组装并通过 CacheWriter 写入可消费语料。

用法:
    .venv/bin/python3 \
      factor/panyue/agent_market_research_training/exploration/build_mac_report_corpus.py \
      --validate-only
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
CANONICAL_BUILDER = (
    PROJECT_ROOT / "agent" / "skills" / "data" / "mkt" / "scripts" / "mac_report_corpus.py"
)
ARTICLE_ENRICHMENT_ROOT = Path(__file__).resolve().parent / "corpus_enrichments"


def main() -> int:
    if not CANONICAL_BUILDER.exists():
        raise FileNotFoundError(f"canonical MAC builder 不存在: {CANONICAL_BUILDER}")
    forwarded_args = list(sys.argv[1:])
    command = [sys.executable, str(CANONICAL_BUILDER)]
    if (
        ARTICLE_ENRICHMENT_ROOT.exists()
        and "--article-enrichment-root" not in forwarded_args
    ):
        command.extend(
            ["--article-enrichment-root", str(ARTICLE_ENRICHMENT_ROOT)]
        )
    command.extend(forwarded_args)
    return subprocess.run(command, cwd=PROJECT_ROOT, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
