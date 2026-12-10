"""支持 `python -m <pkg>` 入口。"""

from __future__ import annotations

from .cli import main

raise SystemExit(main())
