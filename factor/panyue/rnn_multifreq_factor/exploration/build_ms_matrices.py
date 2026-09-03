"""Compatibility wrapper for the ms matrix-build pipeline.

The implementation now lives in
data.pipeline.sources.internal.cn_eq_stock_ms_1d.build_ms_matrices so it can
survive factor standardization and be reused outside this research directory.
"""

from __future__ import annotations

from data.pipeline.sources.internal.cn_eq_stock_ms_1d.build_ms_matrices import main


if __name__ == "__main__":
    raise SystemExit(main())
