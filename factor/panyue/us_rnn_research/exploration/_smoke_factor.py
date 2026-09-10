#!/usr/bin/env python3
"""factor.py 执行链路 smoke —— construct CP1-2 的等价替代。

## 为什么不用 skill 的 run_checkpoints.py

`agent/skills/factor/construct/scripts/run_checkpoints.py` 的
`_load_construct_trading_calendar` 只支持 CN / HK 市场 (`ricequant_{cn,hk}_all_market_
trading_calendar_1d_is_open`), US_STOCK 两条路都堵:
  · 给 `--smoke-start/end` → "显式 smoke 暂不支持混合/未知市场交易日历: ['US_STOCK']"
  · 不给 → 默认窗口落到 1990 年 → "指定区间内没有可用交易日"
这是平台缺口, 不是本因子的问题 (CP0 validate_factor 已 PASS)。

## 本脚本验什么

用**随机初始化**的 checkpoint (写到临时目录, 经 `AQH_US_RNN_CKPT_ROOT` 注入) 跑
`execute_factor`, 验证的是**代码链路**而非结果:
  · Dependency 注入 → 7 个 matrix 都能取到窗口
  · `_build_window` / `_cap_channel` / `_day_sample` 的 shape 与 scaler 契约
  · 模型前向 + 跨 seed 聚合 + 输出 Series 的 index 对齐
  · checkpoint 缺失时的降级 (返回 NaN + warning) 而非崩溃
分数本身**无意义** (随机权重), 不做任何数值判断。
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
import torch

HERE = Path(__file__).resolve().parent
ROOT = Path(__file__).resolve().parents[4]
for path in (str(ROOT), str(HERE)):
    if path not in sys.path:
        sys.path.insert(0, path)


def main() -> int:
    import feature as FE
    import train as TR

    payload = torch.load(FE.PACK_PATH, map_location="cpu", weights_only=False)
    scaler = np.asarray(payload["scaler"], dtype=np.float32)
    dates = pd.DatetimeIndex(np.asarray(payload["dates"], dtype="datetime64[ns]"))
    symbols = [str(s) for s in np.asarray(payload["symbols"], dtype=str)]
    end = dates[-1]
    start = dates[-4]
    year = int(end.year)
    print(f"smoke 窗口: {start.date()} ~ {end.date()} ({year} 年), 股票轴 {len(symbols)}")

    checks: list[tuple[str, bool, str]] = []
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        torch.manual_seed(0)
        for seed in TR.SEEDS:
            model = TR.UsRnnModel(in_channels=len(FE.FIELDS))
            target = root / f"seed{seed}" / f"year{year}.pt"
            target.parent.mkdir(parents=True, exist_ok=True)
            torch.save(
                {
                    "schema_version": TR.CKPT_SCHEMA_VERSION,
                    "variant": FE.VARIANT,
                    "model_year": year,
                    "seed": seed,
                    "model": model.state_dict(),
                    "scaler": scaler,
                    "feature_names": list(FE.FIELDS),
                    "lookback": FE.LOOKBACK,
                    "sequence_steps": FE.SEQ_LEN,
                    "group_size": FE.GROUP_SIZE,
                    "pack_variant": FE.VARIANT,
                },
                target,
            )
        os.environ["AQH_US_RNN_CKPT_ROOT"] = str(root)

        # factor.py 必须在环境变量就位后才 import (checkpoint 根在 import 期解析)
        from quant_core.factor.factor_class_registry import load_factor_class
        from quant_core.factor.execute import execute_factor

        factor_cls = load_factor_class(str(HERE / "factor.py"))
        checks.append(("factor.py 可加载", factor_cls.factor_code == "US_RNN_WEEKLY",
                       factor_cls.factor_code))

        scores = execute_factor(
            factor_cls, ids=symbols,
            start=str(start.date()), end=str(end.date()),
        )
        checks.append(("execute_factor 返回 DataFrame",
                       isinstance(scores, pd.DataFrame), type(scores).__name__))
        if isinstance(scores, pd.DataFrame) and not scores.empty:
            values = scores.to_numpy(dtype="float64")
            finite = np.isfinite(values)
            per_day = finite.sum(axis=1)
            checks.append(("有交易日产出", len(scores) > 0, f"{len(scores)} 日"))
            checks.append(("逐日出分数达标", int(per_day.min()) >= FE.MIN_CROSS_SECTION,
                           f"逐日有分 min={int(per_day.min())} max={int(per_day.max())}"))
            checks.append(("score 全有限 (非全 NaN)", bool(finite.any()),
                           f"有限占比 {finite.mean():.1%}"))
            # 跨 seed 聚合后应已是截面 z-score 量级
            row = values[-1][finite[-1]]
            checks.append(("末日 score 量级合理 (|mean|<0.5, 0.1<std<5)",
                           abs(row.mean()) < 0.5 and 0.1 < row.std() < 5.0,
                           f"mean={row.mean():+.4f} std={row.std():.4f}"))
            checks.append(("列轴与输入一致", list(scores.columns) == symbols,
                           f"{len(scores.columns)} 列"))

        # ★ 三路采样一致性 —— 防住 abcm 踩过的坑 (其 SPEC 0.5.6 ⑭ 登记)
        # factor.py 因 P5 standalone **复制**了一份 _day_sample, 与 feature.py 的
        # build_day_sample / GpuPack.sample 是三份独立实现。abcm 的教训正是: 训练走 GPU 路径、
        # 而 standard 生产推理的 factor.py 走 CPU 路径, 两者在退化 scaler 位置不同源
        # (其 Top-20 名单重合最差只有 0.55)。此处逐位比对三路, 任何漂移立即暴露。
        import factor as FA_CHK
        pack_obj = FE.GpuPack(payload, device="cpu")
        t_chk = int(pack_obj.eligible_dates()[len(pack_obj.eligible_dates()) // 2])
        fields_all = np.asarray(payload["fields"])
        close_all = np.asarray(payload["close_adj"])
        x_gpu, _ = pack_obj.sample(t_chk, labelled=False)
        x_np, _ = FE.build_day_sample(
            fields_all, close_all, t_chk, scaler, None,
            np.asarray(payload["feature_eligibility"])[t_chk],
        )
        win_lo = t_chk - FE.LOOKBACK + 1
        x_fa, _ = FA_CHK._day_sample(
            fields_all[win_lo: t_chk + 1], close_all[win_lo: t_chk + 1], scaler
        )
        d_gpu_np = float(np.abs(x_gpu.numpy() - x_np).max())
        d_fa_np = float(np.abs(x_fa - x_np).max())
        checks.append(("GpuPack vs feature.build_day_sample", d_gpu_np == 0.0,
                       f"max_diff={d_gpu_np:.3g}"))
        checks.append(("factor._day_sample vs feature.build_day_sample", d_fa_np == 0.0,
                       f"max_diff={d_fa_np:.3g}"))
        # 末日 close 位置是退化 scaler 所在 (std=1e-8, 放大 5e7×), 单独点名
        S, C, G = FE.SEQ_LEN - 1, 3, FE.GROUP_SIZE - 1
        tail = [float(np.abs(a[:, S, C, G]).max())
                for a in (x_gpu.numpy(), x_np, x_fa)]
        checks.append(("退化位置 (末日 close) 三路均为 0", max(tail) < 1e-6,
                       f"max|z| = {max(tail):.3g}"))

    # checkpoint 缺失时的降级路径
    os.environ["AQH_US_RNN_CKPT_ROOT"] = str(Path(tempfile.gettempdir()) / "aqh_no_such_ckpt")
    import importlib
    import factor as FA
    importlib.reload(FA)
    empty = FA.Factor().calc({})
    checks.append(("空 data 降级为空 Series 而非崩溃",
                   isinstance(empty, pd.Series) and empty.empty, str(len(empty))))

    failed = 0
    print("\n=== factor.py 执行链路 smoke ===")
    for name, ok, detail in checks:
        print(f"  {'✅' if ok else '❌'} {name}: {detail}")
        failed += 0 if ok else 1
    print(f"\n{'PASS' if not failed else f'FAIL ({failed} 项)'}")
    print("★ 分数由随机权重产生, 无经济含义; 本脚本只验代码链路。")
    return 0 if not failed else 2


if __name__ == "__main__":
    raise SystemExit(main())
