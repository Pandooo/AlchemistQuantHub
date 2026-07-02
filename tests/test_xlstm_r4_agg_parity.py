"""xlstm_factorvae_multifreq r4: numpy 与 torch 周K聚合逐元素一致性 (2026-06-28 审计后回归防护).

锁定两个已修 bug:
  - #1 feat9: _aggregate_weekly_kline_t (torch/GPU训练路径) 必须写满 6/7/8 通道 (此前 torch.empty 只写0-5 → feat9训练吃垃圾)。
  - train/serve skew: 全NaN块 high/low 两路径都返回 NaN (此前 torch 用 ±inf 哨兵, numpy 用 NaN → 训练/推理系统性反号)。
"""
import sys
from pathlib import Path

import numpy as np
import torch

EXP = Path(__file__).resolve().parents[1] / "factor/panyue/xlstm_factorvae_multifreq/exploration"
sys.path.insert(0, str(EXP))
import train_r4 as TR  # noqa: E402


def _synth(n_feat: int):
    rng = np.random.default_rng(0)
    win = (rng.random((150, 5, n_feat)).astype(np.float32) + 0.5)
    win[10:15, 0, 1] = np.nan   # 股0 block2 high 全NaN (测 all-NaN→NaN)
    win[10:15, 0, 2] = np.nan   # 股0 block2 low 全NaN
    win[20, 1, :] = np.nan      # 散点NaN
    return win


def _parity(n_feat: int):
    win = _synth(n_feat)
    a = TR._aggregate_weekly_kline(win)
    b = TR._aggregate_weekly_kline_t(torch.from_numpy(win)).numpy()
    assert a.shape == b.shape == (30, 5, n_feat)
    assert np.array_equal(np.isnan(a), np.isnan(b)), "NaN 位置不一致 (train/serve skew)"
    assert np.abs(np.nan_to_num(a) - np.nan_to_num(b)).max() < 1e-5, "非NaN处逐元素不一致"


def test_agg_parity_feat6():
    _parity(6)


def test_agg_parity_feat9():
    _parity(9)
    # feat9 通道 6/7/8 必须被 torch 版写入 (非未初始化垃圾)
    b = TR._aggregate_weekly_kline_t(torch.from_numpy(_synth(9))).numpy()
    assert np.nan_to_num(b[:, :, 6:9]).std() > 0, "feat9 通道6/7/8 未写入 (torch.empty 垃圾 bug)"


def test_losscfg_binding():
    # 定型口径绑定到变体名, 不依赖 launcher 传参
    for v in ("weekly_r1_rgru_astgnn", "weekly_r1_rgru_astgnn_feat9", "daily_r1_rgru_astgnn_a5"):
        lc = TR._losscfg_for(v)
        assert lc == {"rankic_weight": 0.0, "val_metric": "r2", "short_horizon": TR.LONG}, f"{v} 口径未绑定"
    assert TR._losscfg_for("weekly_r0")["short_horizon"] == TR.SHORT
    assert TR._losscfg_for("daily") == {}   # 未绑定变体回退 CLI
