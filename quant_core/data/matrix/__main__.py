# shim (2026-07-02): 实现已迁 quant_core.matrix.cli; 保留旧命令 `python -m quant_core.data.matrix`。
from quant_core.matrix.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
