# RECON_QUART_ROE standard withdrawal

- withdrawn_at: 2026-06-01T14:47:21+08:00
- factor_code: RECON_QUART_ROE
- withdrawn_version: v1
- reason: 用户确认 fundamental_factor_recon 当前复现与研报原文差距巨大，原 standard 结果不再作为可消费标准因子。
- research_restart: factor/research/panyue/fundamental_factor_recon/rounds/r3
- preserved_evidence:
  - factor/standard/profit/recon_quart_roe/v1/factor.py
  - .data/cache/factor/profit/recon_quart_roe/

## Action

`latest` no longer points to `v1`. The v1 package and cache are preserved only for audit and comparison while r3 restarts alignment from the source report.
