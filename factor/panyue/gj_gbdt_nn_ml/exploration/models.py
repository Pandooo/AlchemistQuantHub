"""PyTorch model definitions for GJ_GBDT_NN_ML NN ensemble.

4 architectures: GRU, LSTM, TCN, Transformer.
All take input (N, step_len, n_features) and output (N, 1).
"""
from __future__ import annotations

import torch
import torch.nn as nn


class GRUModel(nn.Module):
    def __init__(self, n_features: int, hidden_size: int = 64, num_layers: int = 2, dropout: float = 0.1):
        super().__init__()
        self.gru = nn.GRU(n_features, hidden_size, num_layers, batch_first=True, dropout=dropout if num_layers > 1 else 0)
        self.fc = nn.Linear(hidden_size, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        out, _ = self.gru(x)
        return self.fc(out[:, -1, :])


class LSTMModel(nn.Module):
    def __init__(self, n_features: int, hidden_size: int = 64, num_layers: int = 2, dropout: float = 0.1):
        super().__init__()
        self.lstm = nn.LSTM(n_features, hidden_size, num_layers, batch_first=True, dropout=dropout if num_layers > 1 else 0)
        self.fc = nn.Linear(hidden_size, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        out, _ = self.lstm(x)
        return self.fc(out[:, -1, :])


class _TCNBlock(nn.Module):
    def __init__(self, n_in: int, n_out: int, kernel_size: int, dropout: float, dilation: int = 1):
        super().__init__()
        padding = (kernel_size - 1) * dilation
        self.conv = nn.Conv1d(n_in, n_out, kernel_size, padding=padding, dilation=dilation)
        self.chomp = padding
        self.relu = nn.ReLU()
        self.drop = nn.Dropout(dropout)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        out = self.conv(x)
        if self.chomp > 0:
            out = out[:, :, : -self.chomp]
        return self.drop(self.relu(out))


class TCNModel(nn.Module):
    def __init__(self, n_features: int, hidden_size: int = 64, kernel_size: int = 3, dropout: float = 0.1):
        super().__init__()
        layers = []
        chs = [n_features, hidden_size, hidden_size]
        for i in range(len(chs) - 1):
            layers.append(_TCNBlock(chs[i], chs[i + 1], kernel_size, dropout, dilation=2**i))
        self.net = nn.Sequential(*layers)
        self.fc = nn.Linear(hidden_size, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        out = self.net(x.transpose(1, 2))
        return self.fc(out[:, :, -1])


class TransformerModel(nn.Module):
    def __init__(self, n_features: int, d_model: int = 64, nhead: int = 4, num_layers: int = 2, dropout: float = 0.1):
        super().__init__()
        self.input_proj = nn.Linear(n_features, d_model)
        self.pos_enc = nn.Parameter(torch.zeros(1, 10, d_model))
        enc_layer = nn.TransformerEncoderLayer(d_model, nhead, d_model * 4, dropout, batch_first=True)
        self.encoder = nn.TransformerEncoder(enc_layer, num_layers)
        self.fc = nn.Linear(d_model, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        _, seq_len, _ = x.shape
        x = self.input_proj(x) + self.pos_enc[:, :seq_len, :]
        x = self.encoder(x)
        return self.fc(x[:, -1, :])


_DEFAULTS = {
    "gru": {"hidden_size": 64, "num_layers": 2, "dropout": 0.1},
    "lstm": {"hidden_size": 64, "num_layers": 2, "dropout": 0.1},
    "tcn": {"hidden_size": 64, "kernel_size": 3, "dropout": 0.1},
    "transformer": {"d_model": 64, "nhead": 4, "num_layers": 2, "dropout": 0.1},
}


def build_model(name: str, n_features: int, config: dict | None = None) -> nn.Module:
    cfg = {**_DEFAULTS.get(name, {}), **(config or {})}
    if name == "gru":
        return GRUModel(n_features, **cfg)
    if name == "lstm":
        return LSTMModel(n_features, **cfg)
    if name == "tcn":
        return TCNModel(n_features, **cfg)
    if name == "transformer":
        return TransformerModel(n_features, **cfg)
    raise ValueError(f"Unknown model: {name}")
