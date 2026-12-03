"""MAPLE 模型、损失与原文口径评估 (SPEC.4.1 (三)–(五), SPEC.7.2.2)。

从论文正文、附录与 Algorithm 1 / 2 从零实现 (arXiv 2607.24131, 原文无公开代码)。
只依赖 torch, 不 import 任何其他研究目录代码。

张量约定: 一个批 = B 个交易日, 每日 S 只样本股 (不足的补齐, mask 标出有效位置), A = alpha 个数。
"""

from __future__ import annotations

import math

import torch
import torch.nn.functional as F
from torch import nn

#: SPEC.3 超参 (原文 p11 表5 / 表6; intra_hidden 按原文参数量反推取 384, SPEC.4.4)
CFG = dict(n_feat=8, seq_len=20, d_model=64, n_layers=2, n_heads=8, ffn=256, dropout=0.1,
           n_alpha=24, intra_hidden=384, qk_dim=384, attn_dropout=0.1)
EPS = 1e-8


# ---------------------------------------------------------------------------
# 模型
# ---------------------------------------------------------------------------
def _sinusoid(seq_len: int, d: int) -> torch.Tensor:
    pos = torch.arange(seq_len, dtype=torch.float32)[:, None]
    div = torch.exp(torch.arange(0, d, 2, dtype=torch.float32) * (-math.log(10000.0) / d))
    pe = torch.zeros(seq_len, d)
    pe[:, 0::2] = torch.sin(pos * div)
    pe[:, 1::2] = torch.cos(pos * div)
    return pe


class TemporalEncoder(nn.Module):
    """逐股独立的时间编码器: 线性升维 + 正弦位置编码 + 2 层因果 Transformer + 末层 LayerNorm, 取末步隐状态。"""

    def __init__(self, c: dict = CFG):
        super().__init__()
        d = c["d_model"]
        self.inp = nn.Linear(c["n_feat"], d)
        self.register_buffer("pe", _sinusoid(c["seq_len"], d), persistent=False)
        layer = nn.TransformerEncoderLayer(d, c["n_heads"], c["ffn"], c["dropout"], activation="relu",
                                           batch_first=True)          # PyTorch 默认后置归一化 [假设]
        self.enc = nn.TransformerEncoder(layer, c["n_layers"], norm=nn.LayerNorm(d), enable_nested_tensor=False)
        self.register_buffer("causal", nn.Transformer.generate_square_subsequent_mask(c["seq_len"]),
                             persistent=False)

    def forward(self, x: torch.Tensor) -> torch.Tensor:          # x [N, T, F] → [N, D]
        h = self.inp(x) + self.pe[: x.shape[1]]
        h = self.enc(h, mask=self.causal[: x.shape[1], : x.shape[1]], is_causal=True)
        return h[:, -1]


class MapleHead(nn.Module):
    """统一预测头 (原文 §3.1 式1–5): LayerNorm 后分两路, 个股内部 MLP 与每 alpha 一头的股票间注意力, 在预测空间相加。"""

    def __init__(self, c: dict = CFG):
        super().__init__()
        d, a = c["d_model"], c["n_alpha"]
        self.a, self.dk = a, c["qk_dim"] // a
        self.ln = nn.LayerNorm(d)
        self.intra = nn.Sequential(nn.Linear(d, c["intra_hidden"]), nn.ReLU(), nn.Linear(c["intra_hidden"], a))
        self.wq = nn.Linear(d, c["qk_dim"])
        self.wk = nn.Linear(d, c["qk_dim"])
        self.wv = nn.Linear(d, a)                                   # 每头输出一个标量打分
        self.drop = nn.Dropout(c["attn_dropout"])

    def forward(self, h: torch.Tensor, mask: torch.Tensor, return_paths: bool = False):
        """h [B, S, D], mask [B, S] → Ŷ [B, S, A]。"""
        b, s, _ = h.shape
        ht = self.ln(h)
        y_intra = self.intra(ht)
        q = self.wq(ht).view(b, s, self.a, self.dk).transpose(1, 2)          # [B, A, S, dk]
        k = self.wk(ht).view(b, s, self.a, self.dk).transpose(1, 2)
        v = self.wv(ht).transpose(1, 2).unsqueeze(-1)                         # [B, A, S, 1]
        att = (q @ k.transpose(-1, -2)) / math.sqrt(self.dk)                  # [B, A, S, S] 沿股票轴
        att = att.masked_fill(~mask[:, None, None, :], float("-inf"))
        att = self.drop(torch.softmax(att, dim=-1))
        y_inter = (att @ v).squeeze(-1).transpose(1, 2)                       # [B, S, A]
        y = y_intra + y_inter
        return (y, y_intra, y_inter) if return_paths else y


class Maple(nn.Module):
    def __init__(self, c: dict = CFG):
        super().__init__()
        self.cfg = dict(c)
        self.encoder = TemporalEncoder(c)
        self.head = MapleHead(c)

    def forward(self, x: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
        """x [B, S, T, F] (补齐位置任意值), mask [B, S] → Ŷ [B, S, A]; 只有有效位置过编码器。"""
        b, s = mask.shape
        h = x.new_zeros(b, s, self.cfg["d_model"])
        h[mask] = self.encoder(x[mask])
        return self.head(h, mask)


def n_params(m: nn.Module) -> int:
    return sum(p.numel() for p in m.parameters())


# ---------------------------------------------------------------------------
# 损失 (原文 §3.2–3.3, Algorithm 1)
# ---------------------------------------------------------------------------
def _masked_mean_std(x: torch.Tensor, m: torch.Tensor):
    """沿股票轴 (dim=1) 的均值与样本标准差 (ddof=1, 同 torch.std 默认)。x [B, S, K], m [B, S, 1] float。"""
    n = m.sum(1, keepdim=True)
    mean = (x * m).sum(1, keepdim=True) / n.clamp(min=1)
    var = ((x - mean) ** 2 * m).sum(1, keepdim=True) / (n - 1).clamp(min=1)
    return mean, var.sqrt()


def rank_surrogate(x: torch.Tensor, m: torch.Tensor) -> torch.Tensor:
    """可微秩替代 φ(x) = sigmoid(1.83·(x − 均值)/(2·标准差 + ε)) (Algorithm 1 字面)。"""
    mean, std = _masked_mean_std(x, m)
    return torch.sigmoid(1.83 * (x - mean) / (2 * std + EPS))


def demean_l2(phi: torch.Tensor, m: torch.Tensor) -> torch.Tensor:
    """去均值并 ℓ2 归一 (只在有效位置); 补齐位置置 0, 不影响后续内积。"""
    mean, _ = _masked_mean_std(phi, m)
    phi = (phi - mean) * m
    return phi / (phi.norm(dim=1, keepdim=True) + EPS)


def true_rank(y: torch.Tensor, m: torch.Tensor) -> torch.Tensor:
    """真实收益降序名次 (最高者为 0, 稳定排序); 补齐位置排在最后。y, m [B, S] → long [B, S]。"""
    key = y.masked_fill(~m, float("-inf"))
    order = torch.argsort(key, dim=1, descending=True, stable=True)
    r = torch.empty_like(order)
    r.scatter_(1, order, torch.arange(y.shape[1], device=y.device).expand_as(order))
    return r


def _inv_softplus(v: float) -> float:
    return v + math.log(-math.expm1(-v))


class MapleLoss(nn.Module):
    """L = L_spr + L_ext + λ·L_div; 每个 alpha 的锐度 ξ>0 (softplus) 与尺度 γ∈(0,1) (sigmoid) 可学 [假设: 约束的实现方式]。"""

    def __init__(self, n_alpha: int = 24, xi0: float = 10.0, gamma0: float = 0.8, lam: float = 0.1):
        super().__init__()
        self.lam = lam
        self.xi_raw = nn.Parameter(torch.full((n_alpha,), _inv_softplus(xi0)))
        self.gamma_raw = nn.Parameter(torch.full((n_alpha,), math.log(gamma0 / (1 - gamma0))))

    @property
    def xi(self) -> torch.Tensor:
        return F.softplus(self.xi_raw)

    @property
    def gamma(self) -> torch.Tensor:
        return torch.sigmoid(self.gamma_raw)

    def forward(self, yhat: torch.Tensor, y: torch.Tensor, mask: torch.Tensor):
        """yhat [B, S, A], y [B, S], mask [B, S] (有效且标签有限) → (标量损失, 诊断)。每日先算再对交易日平均。"""
        m = mask & torch.isfinite(y)
        mf = m.float().unsqueeze(-1)
        yv = torch.where(m, y, torch.zeros_like(y))
        a = yhat.shape[-1]
        phi_y = demean_l2(rank_surrogate(yv.unsqueeze(-1), mf), mf)          # [B, S, 1]
        phi_h = demean_l2(rank_surrogate(yhat, mf), mf)                      # [B, S, A]
        rho = (phi_h * phi_y).sum(1)                                         # [B, A] 每日每 alpha 的秩相关
        l_spr = -rho.mean()

        n = m.sum(1).float()                                                 # [B]
        c = (n - 1) / 2
        d = (c[:, None] - true_rank(yv, m).float()).clamp(min=0)             # [B, S] 头部距中心的距离
        delta = self.gamma[None, :] * c[:, None]                             # [B, A]
        z = torch.sigmoid(self.xi[None, None, :] * (d.unsqueeze(-1) - delta[:, None, :])) * mf
        v = z / (z.amax(dim=1, keepdim=True) + EPS)                          # [B, S, A] 位置权重
        rho_ext = (phi_h * phi_y * v).sum(1)                                 # [B, A]
        cov = 1 + 2 * delta / n[:, None]                                     # 覆盖修正 C
        l_ext = -(cov * rho_ext).mean()

        g = phi_h.transpose(1, 2) @ phi_h                                    # [B, A, A] alpha 两两秩相关
        off = ~torch.eye(a, dtype=torch.bool, device=g.device)
        l_div = g.abs()[:, off].mean()
        loss = l_spr + l_ext + self.lam * l_div
        diag = {"spr": l_spr.detach(), "ext": l_ext.detach(), "div": l_div.detach(),
                "rho": rho.mean().detach(), "alpha_corr": g[:, off].mean().detach()}
        return loss, diag


# ---------------------------------------------------------------------------
# 原文口径组合评估 (附录 A.4, Algorithm 2) — 训练时选 checkpoint 用 (验证年, 不计费)
# ---------------------------------------------------------------------------
def paper_protocol(scores: torch.Tensor, mask: torch.Tensor, ret1: torch.Tensor, k: int = 5, w: int = 5,
                   cost_round_trip: float = 0.0) -> dict:
    """scores [B, S, A] 原始打分; mask [B, S]; ret1 [B, S] = 形成日 d 收盘到 d+1 收盘的收益 (缺失按 0)。

    每个形成日每个 alpha 选打分前 k 只、softmax(打分) 加权, 持有 w 日 (越过评估期截断); 各 alpha 子组合日收益等权平均;
    按 d mod w 分 w 个相位各成一条日收益序列, 分别算 AR/SR/MDD/CR 后对相位平均。
    cost_round_trip > 0 时在每次形成的第一天扣除 (原文 C.1 的 100% 换手上界)。
    """
    b, s, a = scores.shape
    k = min(k, int(mask.sum(1).min().item()))
    sc = scores.masked_fill(~mask.unsqueeze(-1), float("-inf"))
    top_v, top_i = sc.topk(k, dim=1)                                          # [B, k, A]
    wt = torch.softmax(top_v, dim=1)
    r = torch.nan_to_num(ret1, nan=0.0) * mask
    rpad = torch.cat([r, r.new_zeros(w, s)], 0)
    hold = torch.stack([rpad[t: t + b] for t in range(w)], 1)                 # [B, w, S]
    g = hold.gather(2, top_i.reshape(b, 1, k * a).expand(b, w, k * a)).view(b, w, k, a)
    port = (g * wt[:, None]).sum(2).mean(-1)                                  # [B, w] 形成日 d 在持有第 τ 天的收益
    if cost_round_trip:
        port[:, 0] -= cost_round_trip
    out = {"AR": [], "SR": [], "MDD": [], "CR": []}
    for ph in range(min(w, b - 1)):                                           # 每个相位至少 2 天才算指标
        t = torch.arange(ph, b, device=scores.device)
        form = ph + ((t - ph) // w) * w
        q = port[form, (t - ph) % w]
        ar = 252 * q.mean()
        sr = math.sqrt(252) * q.mean() / (q.std() + EPS)
        cum = q.cumsum(0)
        mdd = (torch.cummax(cum, 0).values - cum).max()
        out["AR"].append(ar)
        out["SR"].append(sr)
        out["MDD"].append(mdd)
        out["CR"].append(ar / (mdd + EPS))
    return {kk: float(torch.stack(v).mean()) for kk, v in out.items()}
