#!/usr/bin/env python3
from __future__ import annotations

import sys
import importlib.util
from pathlib import Path


def _load_main():
    path = Path(__file__).resolve().with_name("train_xlstm_factorvae.py")
    spec = importlib.util.spec_from_file_location("train_xlstm_factorvae", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载训练入口: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module.main


if __name__ == "__main__":
    if str(Path.cwd()).startswith("/home/featurize/work/aqh"):
        import os

        os.environ.setdefault("AQH_XLSTM_ALLOW_TRAINING", "1")
    if len(sys.argv) == 1:
        sys.argv.extend(["full", "--round", "r1"])
    main = _load_main()
    raise SystemExit(main())
