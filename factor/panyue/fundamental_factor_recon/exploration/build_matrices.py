"""Wrapper for fundamental_factor_recon upstream matrix builders.

The real raw-to-matrix logic lives under data.pipeline.sources.* so standard
packages do not depend on research-local builder code.
"""

from __future__ import annotations

import argparse

from data.pipeline.sources.ricequant.cn_cs_factor_financial_1d import (
    build_financial_factor_matrices,
)
from data.pipeline.sources.ricequant.cn_cs_industry_change import build_industry_matrix


def main() -> None:
    parser = argparse.ArgumentParser(description="Run canonical RiceQuant matrix builders.")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--skip-industry", action="store_true")
    parser.add_argument("--fields", nargs="*", default=list(build_financial_factor_matrices.FIELDS))
    args = parser.parse_args()

    build_financial_factor_matrices.build_matrices(tuple(args.fields), dry_run=args.dry_run)
    if not args.skip_industry and not args.dry_run:
        build_industry_matrix.main()


if __name__ == "__main__":
    main()
