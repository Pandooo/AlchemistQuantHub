"""PRISM-VQ r4 阶段二: 对齐多因子模型 (SPEC.4.15) —— 在原作者框架上的扩展, 不是复现。

与原阶段二 (prism_vq_model.Stage2Predictor) 的差别只有三处, 其余模块原样复用:
1. 专家门控的输入改为 [LN(z_q), LN(过去 20 日六风格累计超额收益)] (原只看 LN(z_q));
2. 隐因子暴露维数 K (默认 8, 原 128), 不再有个股独有的隐因子值头 (隐因子收益改由训练器逐日截面回归得到);
3. 前向只输出 α 与两组暴露 (β_p 对六风格、β_l 对 K 个隐因子), 不再拼成预测 ŷ。

依赖: torch。不 import quant_core / 研究目录 / ops。
"""

from __future__ import annotations

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

from prism_vq_model import (DLinear, FactorGatedMoE, HyperFusion, RevIN, Stage2Predictor, TemporalTransformerEncoder,
                            VectorQuantiser, _ResBlock, _RMSNorm)


class GatedHyperFusion(HyperFusion):
    """HyperFusion + 门控额外输入 (过去先验)。结构与原模块相同, 只把门控输入维数从 d_z 扩到 d_z + gate_extra。"""

    def __init__(self, d_h: int, d_z: int, k_prior: int, k_latent: int, drop: float, num_experts: int,
                 moe_k: int, hidden_size: int, gate_extra: int):
        super().__init__(d_h, d_z, k_prior, k_latent, drop, num_experts, moe_k, hidden_size)
        self.moe = FactorGatedMoE(d_z + gate_extra, d_h, hidden_size, num_experts, moe_k)

    def forward(self, h, z, g):
        zn = self.norm_z(z)
        u = self.input_proj(torch.cat([self.norm_h(h), zn], dim=-1))
        m, moe_loss = self.moe(u, torch.cat([zn, g], dim=-1))
        gp, dp = self.film_prior_head(m).chunk(2, dim=-1)
        gl, dl = self.film_latent_head(m).chunk(2, dim=-1)
        beta_p = gp * self.base_beta_prior_head(h) + dp
        beta_l = gl * self.base_beta_latent_head(h) + dl
        alpha = self.alpha_head(m).squeeze(-1)
        reg = torch.norm(beta_p, p=2) + torch.norm(beta_l, p=2)
        return alpha, beta_p, beta_l, moe_loss + reg


class Stage2FactorModel(Stage2Predictor):
    """阶段一模块 (编码器 / 码本 / RevIN) 冻结载入, 其余阶段二模块同原结构; 输出 (α, β_p, β_l, aux, 码)。"""

    def __init__(self, n_feature: int, n_prior: int, k_latent: int = 8, seq_len: int = 20, pred_len: int = 20,
                 hidden: int = 128, d_model: int = 64, dropout: float = 0.1, n_expert: int = 2, top_k: int = 1,
                 moe_hidden: int = 64, **kw):
        super().__init__(n_feature, n_prior, seq_len=seq_len, pred_len=pred_len, hidden=hidden, d_model=d_model,
                         dropout=dropout, n_expert=n_expert, top_k=top_k, moe_hidden=moe_hidden, **kw)
        self.k_latent = k_latent
        self.fusion = GatedHyperFusion(d_model, hidden, n_prior, k_latent, dropout, n_expert, top_k, moe_hidden,
                                       gate_extra=n_prior)
        del self.latent_value_head                      # 隐因子收益由截面回归给出, 不再有个股独有的隐因子值

    def exposures(self, feature, prior_past):
        h = self.encoder(self.revin(feature, "norm"))
        zq, _, (_, _, idx) = self.quantizer(h)
        zq = zq.detach()
        t = self.dim_projection(self.dliner(feature))
        h_temp = self.temporal_transformer(t, zq)
        alpha, beta_p, beta_l, loss_imp = self.fusion(h_temp, zq, self.z_prior_norm(prior_past))
        c = self.aux_imp
        aux = c * torch.log1p(F.relu(loss_imp) / c)
        return alpha, beta_p, beta_l, aux.reshape(()), idx

    def forward(self, feature, prior_past):
        return self.exposures(feature, prior_past)


def ols_resid(y: torch.Tensor, X: torch.Tensor, ridge: float = 1e-6) -> tuple[torch.Tensor, torch.Tensor]:
    """截面回归 y ~ X (X 已含截距列), 返回 (残差, 系数); 岭项按 X'X 对角均值的 ridge 倍, 只为数值稳定。float64 求解。"""
    X64, y64 = X.double(), y.double()
    xtx = X64.T @ X64
    lam = ridge * xtx.diagonal().mean().clamp_min(1e-12)
    coef = torch.linalg.solve(xtx + lam * torch.eye(X.shape[1], dtype=X64.dtype, device=X.device), X64.T @ y64)
    return (y64 - X64 @ coef).to(y.dtype), coef.to(y.dtype)


def offdiag_corr_sq(B: torch.Tensor) -> torch.Tensor:
    """B [n, K] 各列截面相关矩阵非对角元的平方均值 (K=1 时为 0)。"""
    k = B.shape[1]
    if k < 2:
        return B.new_zeros(())
    z = (B - B.mean(0)) / (B.std(0, unbiased=False) + 1e-8)
    c = z.T @ z / B.shape[0]
    off = c - torch.diag(torch.diagonal(c))
    return (off ** 2).sum() / (k * (k - 1))


def factor_terms(alpha, beta_p, beta_l, r, f_prior):
    """SPEC.4.15 的三项: 返回 (1−R², 投影后的 α̃, 残差 ε)。
    r [n] 原始未来收益; f_prior [P] 同期六风格收益 (全域同值); 回归 r − β_p·F_p ~ [1, β_l] 得隐因子收益。"""
    ones = torch.ones_like(r).unsqueeze(1)
    y1 = r - beta_p @ f_prior
    eps, _ = ols_resid(y1, torch.cat([ones, beta_l], dim=1))
    sst = ((r - r.mean()) ** 2).sum().clamp_min(1e-12)
    l_r2 = (eps ** 2).sum() / sst
    alpha_t, _ = ols_resid(alpha, torch.cat([ones, beta_p, beta_l], dim=1).detach())   # 硬投影, 暴露截断梯度
    return l_r2, alpha_t, eps


def project_alpha(alpha, beta_p, beta_l):
    """推理: α 对 [1, β_p, β_l] 截面回归取残差 (只用 t 日信息)。"""
    ones = torch.ones_like(alpha).unsqueeze(1)
    return ols_resid(alpha, torch.cat([ones, beta_p, beta_l], dim=1))[0]


# ---------------------------------------------------------------------------
# r4b (SPEC.4.16): 码本分组直接作公共风险因子, 无可训练隐因子暴露
# ---------------------------------------------------------------------------
def kmeans_groups(E: np.ndarray, k: int, seed: int = 0, iters: int = 100) -> np.ndarray:
    """把码本的原型向量 E [n_code, dim] 合并成 k 组 (k-means++ 初始化的 Lloyd 迭代), 返回每个原型的组号。
    只用码本向量, 不看收益; k = 1 时全部为 0 组 (不分组)。"""
    if k <= 1:
        return np.zeros(len(E), dtype=np.int64)
    X = np.asarray(E, dtype=np.float64)
    rng = np.random.default_rng(seed)
    C = [X[rng.integers(len(X))]]
    for _ in range(k - 1):
        d = np.min(((X[:, None, :] - np.array(C)[None]) ** 2).sum(-1), axis=1)
        C.append(X[rng.choice(len(X), p=d / d.sum())])
    C = np.array(C)
    lab = np.zeros(len(X), dtype=np.int64)
    for it in range(iters):
        new = ((X[:, None, :] - C[None]) ** 2).sum(-1).argmin(1)
        if it > 0 and (new == lab).all():
            break
        lab = new
        for j in range(k):
            if (lab == j).any():
                C[j] = X[lab == j].mean(0)
    return lab


class StyleFusion(GatedHyperFusion):
    """融合模块只留风格暴露头与 α 头; 返回 (α, β_p, 专家负载均衡项), 不含载荷范数惩罚。"""

    def __init__(self, d_h: int, d_z: int, k_prior: int, drop: float, num_experts: int, moe_k: int, hidden_size: int,
                 gate_extra: int):
        super().__init__(d_h, d_z, k_prior, 1, drop, num_experts, moe_k, hidden_size, gate_extra)
        del self.base_beta_latent_head, self.film_latent_head

    def forward(self, h, z, g):
        zn = self.norm_z(z)
        u = self.input_proj(torch.cat([self.norm_h(h), zn], dim=-1))
        m, moe_loss = self.moe(u, torch.cat([zn, g], dim=-1))
        gp, dp = self.film_prior_head(m).chunk(2, dim=-1)
        beta_p = gp * self.base_beta_prior_head(h) + dp
        return self.alpha_head(m).squeeze(-1), beta_p, moe_loss


class Stage2GroupModel(Stage2FactorModel):
    """输出 (α, β_p, aux, 原型编号); 原型编号 → 组别的映射在训练器里做 (kmeans_groups)。"""

    def __init__(self, n_feature: int, n_prior: int, seq_len: int = 20, pred_len: int = 20, hidden: int = 128,
                 d_model: int = 64, dropout: float = 0.1, n_expert: int = 2, top_k: int = 1, moe_hidden: int = 64, **kw):
        super().__init__(n_feature, n_prior, k_latent=1, seq_len=seq_len, pred_len=pred_len, hidden=hidden,
                         d_model=d_model, dropout=dropout, n_expert=n_expert, top_k=top_k, moe_hidden=moe_hidden, **kw)
        self.fusion = StyleFusion(d_model, hidden, n_prior, dropout, n_expert, top_k, moe_hidden, gate_extra=n_prior)

    def exposures(self, feature, prior_past):
        h = self.encoder(self.revin(feature, "norm"))
        zq, _, (_, _, idx) = self.quantizer(h)
        zq = zq.detach()
        t = self.dim_projection(self.dliner(feature))
        h_temp = self.temporal_transformer(t, zq)
        alpha, beta_p, moe_loss = self.fusion(h_temp, zq, self.z_prior_norm(prior_past))
        c = self.aux_imp
        aux = c * torch.log1p(F.relu(moe_loss) / c)
        return alpha, beta_p, aux.reshape(()), idx


def group_demean(v: torch.Tensor, g: torch.Tensor, k: int) -> torch.Tensor:
    """v [n] 或 [n, c] 减去所在组的均值; g [n] 为组号 (0..k−1)。"""
    cnt = torch.bincount(g, minlength=k).clamp_min(1).to(v.dtype)
    if v.dim() == 1:
        s = torch.zeros(k, dtype=v.dtype, device=v.device).index_add_(0, g, v)
        return v - (s / cnt)[g]
    s = torch.zeros(k, v.shape[1], dtype=v.dtype, device=v.device).index_add_(0, g, v)
    return v - (s / cnt.unsqueeze(1))[g]


def group_mask(g: torch.Tensor, k: int) -> torch.Tensor:
    """组内不少于 2 只的股票 (落单的没有组内可比对象, 不进损失与评估)。"""
    return torch.bincount(g, minlength=k)[g] >= 2


def project_alpha_group(alpha, beta_p, g, k):
    """α 对 [组别哑变量, β_p] 截面回归取残差: 先组内去均值, 再对组内去均值后的 β_p 回归 (β_p 截断梯度)。
    只用 t 日信息。返回 (α̃, mask); mask 外的 α̃ 无意义。"""
    m = group_mask(g, k)
    a_w = group_demean(alpha, g, k)
    B_w = group_demean(beta_p.detach(), g, k)
    X, y = B_w[m].double(), a_w[m].double()
    xtx = X.T @ X
    lam = 1e-6 * xtx.diagonal().mean() + 1e-8
    coef = torch.linalg.solve(xtx + lam * torch.eye(X.shape[1], dtype=X.dtype, device=X.device), X.T @ y)
    return a_w - (B_w.double() @ coef).to(alpha.dtype), m


def group_terms(alpha, beta_p, g, k, r_z, f_z):
    """SPEC.4.16: r̃ = α + β_p·F̃ + 组收益 + ε。返回 (1 − R², 只用组别的 1 − R², α̃, ε, mask)。
    r_z [n] 当日截面标准分; f_z [P] 标准化单位的同期风格收益; 残差只在 mask (组内 ≥ 2 只) 上计。"""
    alpha_t, m = project_alpha_group(alpha, beta_p, g, k)
    sst = ((r_z[m] - r_z[m].mean()) ** 2).sum().clamp_min(1e-12)
    eps = group_demean(r_z - beta_p @ f_z, g, k)
    eps0 = group_demean(r_z, g, k)
    return (eps[m] ** 2).sum() / sst, (eps0[m] ** 2).sum() / sst, alpha_t, eps, m


# ---------------------------------------------------------------------------
# r4c (SPEC.4.19): 单阶段端到端, ŷ = α + Σ β_k · zq_k (zq = 码本原型向量, 8 维), 模型内不做截面回归
# ---------------------------------------------------------------------------
class BiFeatureExtractor(nn.Module):
    """序列特征提取的双向版: 正向读到最后一天的末状态与反向读到第一天的末状态拼接, 线性映回 hidden 维。"""

    def __init__(self, n_feature: int, hidden_dim: int):
        super().__init__()
        self.normalize = nn.LayerNorm(n_feature)
        self.linear = nn.Linear(n_feature, n_feature)
        self.leakyrelu = nn.LeakyReLU()
        self.get_h = nn.GRU(n_feature, hidden_dim, batch_first=True, bidirectional=True)
        self.merge = nn.Linear(2 * hidden_dim, hidden_dim)

    def forward(self, x):
        x = self.leakyrelu(self.normalize(self.linear(x)))
        _, h_n = self.get_h(x)                                   # [2, N, hidden]
        return self.merge(torch.cat([h_n[0], h_n[1]], dim=-1))


class CrossAssetEncoder(nn.Module):
    """跨资产编码 (1 层, 前置 RMSNorm, GELU), 结构同原作者; 显式写出前向, 训练与推理走同一条计算路径
    (nn.TransformerEncoderLayer 在评估模式会改走按 LayerNorm 计算的快速路径)。输入为当日 [N, dim]。"""

    def __init__(self, dim: int, heads: int, d_out: int, dropout: float = 0.1):
        super().__init__()
        self.norm1, self.norm2 = _RMSNorm(dim), _RMSNorm(dim)
        self.attn = nn.MultiheadAttention(dim, heads, dropout=dropout, batch_first=True)
        self.ff = nn.Sequential(nn.Linear(dim, 4 * dim), nn.GELU(), nn.Dropout(dropout), nn.Linear(4 * dim, dim))
        self.drop = nn.Dropout(dropout)
        self.out_layer = nn.Sequential(nn.Linear(dim, dim * 4), nn.GELU(), nn.Linear(dim * 4, d_out))

    def forward(self, s):
        x = s.unsqueeze(0)
        h = self.norm1(x)
        x = x + self.drop(self.attn(h, h, h, need_weights=False)[0])
        x = x + self.drop(self.ff(self.norm2(x)))
        return self.out_layer(x.squeeze(0))


class E2EFactorModel(nn.Module):
    """单阶段: 编码器 (双向 GRU + 跨资产编码) → 码本 (512 × 8) → 时间支路 → 专家融合 → (α, β)。
    beta_from = "stock": β = γ(m) ⊙ Linear(h) + δ(m), 读个股摘要 h (用户原图, A 版);
    beta_from = "state": β 只由状态 zq 决定 (另一组专家只看 zq), 同一原型的股票 β 相同 (B 版)。
    detach_common (r4e, 仅 B 版): 共性项用的 zq 与 β 的输入都截断梯度 —— 共性项的损失只训练生成 β 的网络,
    不回传到编码器与码本。
    forward 返回 (α [N], β [N, 8], 共性项用的 zq [N, 8], 量化损失, 专家负载项, 原型编号 [N], 当日原型困惑度)。"""

    def __init__(self, n_feature: int, seq_len: int = 20, pred_len: int = 20, hidden: int = 128, num_embed: int = 512,
                 zdim: int = 8, d_model: int = 64, enc_heads: int = 2, t_heads: int = 2, t_ffn: int = 128,
                 dropout: float = 0.1, kernel_size: int = 3, n_expert: int = 2, top_k: int = 1, moe_hidden: int = 64,
                 commit_weight: float = 0.25, aux_imp: float = 3.0, beta_from: str = "stock", detach_common: bool = False,
                 feature_dropout: float = 0.0, n_aux: int = 0, wide_from: int = 0, wide_dim: int = 0, wide_dropout: float = 0.2,
                 split_at: int = 0, temporal_all: bool = False):
        super().__init__()
        assert beta_from in ("stock", "state") and not (detach_common and beta_from == "stock")
        assert not (split_at and wide_dim) and 0 <= split_at < n_feature and (split_at or not temporal_all)
        self.beta_from, self.aux_imp, self.zdim, self.detach_common = beta_from, aux_imp, zdim, detach_common
        self.feature_dropout = feature_dropout      # r5: 训练时每个样本随机整列置零一部分特征 (20 日一致)
        # r6 输入瓶颈 (SPEC.4.27): 第 wide_from 列起的特征 (因子库) 先经 "丢弃 → 一层线性" 压到 wide_dim 维, 再与前面的特征拼接;
        # 各时间步共用同一组权重, 随模型端到端训练。wide_dim = 0 时不启用。
        self.wide_from, self.wide_dim = wide_from, wide_dim
        if wide_dim:
            assert 0 < wide_from < n_feature
            self.wide_proj = nn.Sequential(nn.Dropout(wide_dropout), nn.Linear(n_feature - wide_from, wide_dim))
            n_feature = wide_from + wide_dim
        self.aux_heads = nn.Linear(moe_hidden, n_aux) if n_aux else None   # r5: 其他周期的 α 辅助头 (多周期目标)
        self.alpha_aux = None                       # 最近一次前向的辅助头输出 [N, n_aux] (无辅助头时为 None)
        # r6 分两路 (SPEC.4.27): 输入 = [前 split_at 列 (Alpha158) | 其后的列 (压缩弱因子)]; 码本一路只读后一段,
        # 时间序列一路只读前一段 (temporal_all = True 时两段都读); 特征随机置零只作用在前一段。split_at = 0 时两路同读全部输入。
        self.split_at, self.temporal_all = split_at, temporal_all
        n_code = n_feature - split_at
        n_time = n_feature if (temporal_all or not split_at) else split_at
        self.revin = RevIN(n_code)
        self.extract = BiFeatureExtractor(n_code, hidden)
        self.cross = CrossAssetEncoder(hidden, enc_heads, zdim, dropout)
        self.quantizer = VectorQuantiser(num_embed, zdim, commit_weight)
        self.dliner = DLinear(seq_len, pred_len, kernel_size)
        self.dim_projection = nn.Sequential(nn.Linear(n_time, d_model), nn.GELU())
        self.temporal_transformer = TemporalTransformerEncoder(d_model, t_heads, t_ffn, dropout, 1, zdim)
        self.norm_h, self.norm_z = nn.LayerNorm(d_model), nn.LayerNorm(zdim)
        self.input_proj = nn.Sequential(nn.Linear(d_model + zdim, d_model), _ResBlock(d_model, d_model * 2, dropout),
                                        nn.Linear(d_model, d_model))
        self.moe = FactorGatedMoE(zdim, d_model, moe_hidden, n_expert, top_k)
        self.alpha_head = nn.Linear(moe_hidden, 1)
        self.base_beta = nn.Linear(d_model, zdim)
        self.film_beta = nn.Linear(moe_hidden, 2 * zdim)
        if beta_from == "state":
            self.state_proj = nn.Sequential(nn.Linear(zdim, d_model), nn.GELU())
            self.moe_state = FactorGatedMoE(zdim, d_model, moe_hidden, n_expert, top_k)

    def forward(self, feature, prior=None):
        sp = self.split_at
        if self.training and self.feature_dropout > 0:
            keep = torch.rand(feature.shape[0], 1, sp or feature.shape[2], device=feature.device) >= self.feature_dropout
            keep = keep.to(feature.dtype) / (1.0 - self.feature_dropout)
            feature = torch.cat([feature[..., :sp] * keep, feature[..., sp:]], dim=-1) if sp else feature * keep
        if self.wide_dim:
            feature = torch.cat([feature[..., : self.wide_from], self.wide_proj(feature[..., self.wide_from:])], dim=-1)
        code_in = feature[..., sp:]                                    # sp = 0 时即全部输入
        time_in = feature if (self.temporal_all or not sp) else feature[..., :sp]
        z = self.cross(self.extract(self.revin(code_in, "norm")))
        _, vq_loss, (perp, _, idx) = self.quantizer(z)
        zq = self.quantizer.embedding(idx) + (z - z.detach())      # 值 = 原型向量; 梯度同时进码本向量与编码器输出
        h = self.temporal_transformer(self.dim_projection(self.dliner(time_in)), zq)
        zn = self.norm_z(zq)
        m, moe_loss = self.moe(self.input_proj(torch.cat([self.norm_h(h), zn], dim=-1)), zn)
        alpha = self.alpha_head(m).squeeze(-1)
        self.alpha_aux = self.aux_heads(m) if self.aux_heads is not None else None
        if self.beta_from == "stock":
            base, mod = self.base_beta(h), m
        else:
            if self.detach_common:
                zq = zq.detach()
                zn = self.norm_z(zq)
            st = self.state_proj(zn)
            mod, moe2 = self.moe_state(st, zn)
            base, moe_loss = self.base_beta(st), moe_loss + moe2
        g, d = self.film_beta(mod).chunk(2, dim=-1)
        beta = g * base + d
        c = self.aux_imp
        aux = c * torch.log1p(F.relu(moe_loss) / c)
        return alpha, beta, zq, vq_loss, aux.reshape(()), idx, perp


def abs_offdiag_corr(X: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
    """X [n, c] 各列截面相关矩阵; 返回 (非对角元绝对值的均值, 相关矩阵)。方差为 0 的列相关记 0。"""
    z = (X - X.mean(0)) / (X.std(0, unbiased=False) + 1e-6)
    c = z.T @ z / X.shape[0]
    k = X.shape[1]
    off = c - torch.diag(torch.diagonal(c))
    return off.abs().sum() / (k * (k - 1)), c


def e2e_terms(alpha, beta, zq, r_z):
    """SPEC.4.19: 共性分量 c_k = β_k · zq_k, 共性项 C = Σ c_k。
    返回 (1 − R² = Σ(r̃ − C)² / Σ r̃², [α, c_1..c_8] 两两相关绝对值均值, C, α 与 C 的截面相关)。"""
    comp = beta * zq
    common = comp.sum(dim=1)
    l_r2 = ((r_z - common) ** 2).sum() / (r_z ** 2).sum().clamp_min(1e-12)
    l_corr, _ = abs_offdiag_corr(torch.cat([alpha.unsqueeze(1), comp], dim=1))
    ac = abs_offdiag_corr(torch.stack([alpha, common], dim=1))[1][0, 1]
    return l_r2, l_corr, common, ac


def alpha_loss(alpha: torch.Tensor, y: torch.Tensor, kind: str = "mse", gamma: float = 2.0) -> torch.Tensor:
    """α 对截面排序标签 y (= (秩/个数 − 0.5) × 3.46) 的损失 (r5, SPEC.4.23)。
    mse: 均方误差 (原设定); ic: 1 − 截面线性相关 (不约束幅度);
    topw / tailw: 加权均方误差, 权重随标签百分位 u 增大 —— topw = 1 + γ·u² (偏重真实头部), tailw = 1 + γ·(2u − 1)² (偏重两端), 权重均值归一。"""
    if kind == "mse":
        return F.mse_loss(alpha, y)
    if kind == "ic":
        a, b = alpha - alpha.mean(), y - y.mean()
        return 1.0 - (a * b).sum() / (a.norm() * b.norm()).clamp_min(1e-8)
    u = (y / 3.46 + 0.5).clamp(0, 1)
    if kind == "topw":
        w = 1.0 + gamma * u ** 2
    elif kind == "tailw":
        w = 1.0 + gamma * (2 * u - 1) ** 2
    else:
        raise ValueError(kind)
    return ((w / w.mean()) * (alpha - y) ** 2).mean()
