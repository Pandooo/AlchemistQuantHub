from __future__ import annotations

from dataclasses import asdict, dataclass

import torch
from torch import nn
from torch.nn.utils.rnn import pack_padded_sequence

import config as CFG


@dataclass(frozen=True)
class CommodityGRUConfig:
    d_in: int = CFG.D_IN
    day_hidden_dim: int = 48
    seq_hidden_dim: int = 64
    seq_gru_layers: int = 2
    dropout: float = 0.1
    bidirectional: bool = True
    n_alpha_heads: int = CFG.ALPHA_HEADS
    n_risk_heads: int = CFG.RISK_HEADS

    def to_dict(self) -> dict:
        return asdict(self)


class ResidualTemporalBlock(nn.Module):
    def __init__(self, dim: int, dropout: float) -> None:
        super().__init__()
        self.net = nn.Sequential(
            nn.Conv1d(dim, dim, kernel_size=3, padding=1),
            nn.GELU(),
            nn.Dropout(dropout),
            nn.Conv1d(dim, dim, kernel_size=3, padding=1),
        )
        self.norm = nn.LayerNorm(dim)

    def forward(self, x: torch.Tensor, day_mask: torch.Tensor) -> torch.Tensor:
        # x: [N, D, H], day_mask: [N, D]
        residual = x
        y = self.net(x.transpose(1, 2)).transpose(1, 2)
        y = self.norm(residual + y)
        return y * day_mask.unsqueeze(-1).to(dtype=y.dtype)


class CommodityIntradayGRU(nn.Module):
    """Two-level masked GRU for [asset, day, dynamic_bar, feature] tensors."""

    def __init__(self, cfg: CommodityGRUConfig | None = None) -> None:
        super().__init__()
        self.cfg = cfg or CommodityGRUConfig()
        self.day_gru = nn.GRU(
            input_size=self.cfg.d_in,
            hidden_size=self.cfg.day_hidden_dim,
            num_layers=1,
            batch_first=True,
        )
        self.day_norm = nn.LayerNorm(self.cfg.day_hidden_dim)
        self.temporal_block = ResidualTemporalBlock(self.cfg.day_hidden_dim, self.cfg.dropout)
        self.seq_gru = nn.GRU(
            input_size=self.cfg.day_hidden_dim,
            hidden_size=self.cfg.seq_hidden_dim,
            num_layers=self.cfg.seq_gru_layers,
            dropout=self.cfg.dropout if self.cfg.seq_gru_layers > 1 else 0.0,
            bidirectional=self.cfg.bidirectional,
            batch_first=True,
        )
        seq_out = self.cfg.seq_hidden_dim * (2 if self.cfg.bidirectional else 1)
        self.factor_body = nn.Sequential(
            nn.LayerNorm(seq_out),
            nn.Linear(seq_out, seq_out),
            nn.GELU(),
            nn.Dropout(self.cfg.dropout),
        )
        self.alpha_head = nn.Linear(seq_out, self.cfg.n_alpha_heads)
        self.risk_head = nn.Linear(seq_out, self.cfg.n_risk_heads) if self.cfg.n_risk_heads > 0 else None

    def encode_assets(self, x: torch.Tensor, bar_mask: torch.Tensor) -> torch.Tensor:
        """Return one embedding per asset.

        Args:
            x: [N, D, B, F] normalized features.
            bar_mask: [N, D, B] true for real 15m bars.
        """

        if x.ndim != 4:
            raise ValueError(f"x must be [N,D,B,F], got {tuple(x.shape)}")
        if bar_mask.shape != x.shape[:3]:
            raise ValueError(f"bar_mask shape {tuple(bar_mask.shape)} does not match x {tuple(x.shape)}")

        n_assets, n_days, n_bars, n_feat = x.shape
        if n_feat != self.cfg.d_in:
            raise ValueError(f"feature dim={n_feat}, expected {self.cfg.d_in}")

        flat_x = x.reshape(n_assets * n_days, n_bars, n_feat)
        flat_mask = bar_mask.reshape(n_assets * n_days, n_bars).bool()
        lengths = flat_mask.sum(dim=1)
        nonempty = lengths > 0
        day_emb = flat_x.new_zeros((n_assets * n_days, self.cfg.day_hidden_dim))
        if bool(nonempty.any()):
            seq = flat_x[nonempty]
            seq_lengths = lengths[nonempty].clamp_min(1).to("cpu")
            packed = pack_padded_sequence(seq, seq_lengths, batch_first=True, enforce_sorted=False)
            _out, hidden = self.day_gru(packed)
            day_emb[nonempty] = hidden[-1]
        day_emb = self.day_norm(day_emb).reshape(n_assets, n_days, self.cfg.day_hidden_dim)

        day_mask = bar_mask.any(dim=2)
        day_emb = self.temporal_block(day_emb, day_mask)

        day_lengths = day_mask.sum(dim=1)
        nonempty_assets = day_lengths > 0
        asset_emb = x.new_zeros((n_assets, self.cfg.seq_hidden_dim * (2 if self.cfg.bidirectional else 1)))
        if bool(nonempty_assets.any()):
            seq = day_emb[nonempty_assets]
            seq_lengths = day_lengths[nonempty_assets].clamp_min(1).to("cpu")
            packed = pack_padded_sequence(seq, seq_lengths, batch_first=True, enforce_sorted=False)
            _out, hidden = self.seq_gru(packed)
            if self.cfg.bidirectional:
                last = torch.cat([hidden[-2], hidden[-1]], dim=-1)
            else:
                last = hidden[-1]
            asset_emb[nonempty_assets] = last

        return asset_emb

    def factor_outputs(self, x: torch.Tensor, bar_mask: torch.Tensor) -> dict[str, torch.Tensor]:
        """Return alpha/risk factors and the public score.

        The delivered factor score is alpha_factors.mean(dim=1). Risk factors are
        auxiliary training outputs used by reconstruction and orthogonality losses.
        """

        asset_emb = self.encode_assets(x, bar_mask)
        hidden = self.factor_body(asset_emb)
        alpha = self.alpha_head(hidden)
        if self.risk_head is None:
            risk = hidden.new_zeros((hidden.shape[0], 0))
        else:
            risk = self.risk_head(hidden)
        score = alpha.mean(dim=1)
        return {
            "score": score,
            "alpha": alpha,
            "risk": risk,
            "factors": torch.cat([alpha, risk], dim=1),
        }

    def forward(self, x: torch.Tensor, bar_mask: torch.Tensor) -> torch.Tensor:
        """Return one public alpha score per asset."""

        return self.factor_outputs(x, bar_mask)["score"]


def masked_mse(pred: torch.Tensor, target: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
    mask_f = mask.to(dtype=pred.dtype)
    denom = mask_f.sum().clamp_min(1.0)
    return (((pred - target) ** 2) * mask_f).sum() / denom


def masked_zscore_target(target: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
    valid = mask.bool() & torch.isfinite(target)
    out = target.new_zeros(target.shape)
    if int(valid.sum()) < 2:
        return out
    y = target[valid]
    out[valid] = (y - y.mean()) / y.std(unbiased=False).clamp_min(1e-8)
    return out


def masked_r2(pred: torch.Tensor, target: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
    mask = mask.bool() & torch.isfinite(pred) & torch.isfinite(target)
    if int(mask.sum()) < 2:
        return pred.new_tensor(float("nan"))
    y = target[mask]
    p = pred[mask]
    ss_res = torch.sum((y - p) ** 2)
    ss_tot = torch.sum((y - torch.mean(y)) ** 2).clamp_min(1e-12)
    return 1.0 - ss_res / ss_tot


def rank_ic(pred: torch.Tensor, target: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
    mask = mask.bool() & torch.isfinite(pred) & torch.isfinite(target)
    if int(mask.sum()) < 3:
        return pred.new_tensor(float("nan"))
    pr = torch.argsort(torch.argsort(pred[mask])).to(dtype=pred.dtype)
    tr = torch.argsort(torch.argsort(target[mask])).to(dtype=target.dtype)
    pr = (pr - pr.mean()) / pr.std(unbiased=False).clamp_min(1e-12)
    tr = (tr - tr.mean()) / tr.std(unbiased=False).clamp_min(1e-12)
    return torch.mean(pr * tr)


def soft_rank_ic(pred: torch.Tensor, target: torch.Tensor, mask: torch.Tensor, *, tau: float = 0.1) -> torch.Tensor:
    valid = mask.bool() & torch.isfinite(pred) & torch.isfinite(target)
    if int(valid.sum()) < 3:
        return pred.new_zeros(())
    p = pred[valid].float()
    t = target[valid].float()
    p = (p - p.mean()) / p.std(unbiased=False).clamp_min(1e-8)
    diff = (p.unsqueeze(1) - p.unsqueeze(0)) / max(float(tau), 1e-4)
    soft_rank = 0.5 + torch.sigmoid(diff).sum(dim=1)
    with torch.no_grad():
        target_rank = torch.argsort(torch.argsort(t)).to(dtype=pred.dtype)
    return _corr(soft_rank, target_rank)


def _corr(a: torch.Tensor, b: torch.Tensor) -> torch.Tensor:
    a = a.float()
    b = b.float()
    aa = a - a.mean()
    bb = b - b.mean()
    denom = torch.sqrt((aa.pow(2).sum() + 1e-8) * (bb.pow(2).sum() + 1e-8))
    return (aa * bb).sum() / denom


def _factor_orth_loss(factors: torch.Tensor) -> torch.Tensor:
    if factors.ndim != 2 or factors.shape[0] < 3 or factors.shape[1] < 2:
        return factors.new_zeros(())
    finite_rows = torch.isfinite(factors).all(dim=1)
    x = factors[finite_rows]
    if x.shape[0] < 3:
        return factors.new_zeros(())
    centered = x - x.mean(dim=0, keepdim=True)
    normed = centered / x.std(dim=0, unbiased=False, keepdim=True).clamp_min(1e-8)
    corr = normed.t() @ normed / max(int(normed.shape[0]), 1)
    return (corr * corr).mean()


def _risk_reconstruction_loss(score: torch.Tensor, risk: torch.Tensor, target_z: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
    if risk.shape[1] == 0:
        return score.new_zeros(())
    valid = mask.bool() & torch.isfinite(score) & torch.isfinite(target_z) & torch.isfinite(risk).all(dim=1)
    if int(valid.sum()) < risk.shape[1] + 2:
        return score.new_zeros(())
    s = score[valid].reshape(-1, 1)
    r = risk[valid]
    y = target_z[valid].reshape(-1, 1)
    design = torch.cat([torch.ones_like(s), s, r], dim=1)
    try:
        beta = torch.linalg.pinv(design) @ y
    except RuntimeError:
        beta = torch.linalg.lstsq(design, y).solution
    y_hat = design @ beta
    return torch.sum(torch.abs(y - y_hat)) / torch.sum(torch.abs(y)).clamp_min(1e-8)


def alpha_risk_loss(
    outputs: dict[str, torch.Tensor],
    target: torch.Tensor,
    mask: torch.Tensor,
    *,
    risk_r2_weight: float,
    orth_weight: float,
    rankic_weight: float,
    soft_rank_tau: float,
) -> tuple[torch.Tensor, dict[str, torch.Tensor]]:
    score = outputs["score"]
    alpha = outputs["alpha"]
    risk = outputs["risk"]
    factors = outputs["factors"]
    target_z = masked_zscore_target(target, mask)

    alpha_mse = masked_mse(score, target_z, mask)
    risk_r2 = _risk_reconstruction_loss(score, risk, target_z, mask)
    orth = _factor_orth_loss(factors[mask.bool() & torch.isfinite(target)])
    rankic = soft_rank_ic(score, target, mask, tau=soft_rank_tau)
    total = alpha_mse + float(risk_r2_weight) * risk_r2 + float(orth_weight) * orth - float(rankic_weight) * rankic
    return total, {
        "alpha_mse": alpha_mse.detach(),
        "risk_r2": risk_r2.detach(),
        "orth": orth.detach(),
        "rankic": rankic.detach(),
        "n_alpha": alpha.new_tensor(float(alpha.shape[1])),
        "n_risk": risk.new_tensor(float(risk.shape[1])),
    }
