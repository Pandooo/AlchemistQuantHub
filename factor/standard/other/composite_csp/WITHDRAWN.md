# COMPOSITE_CSP standard withdrawal

- withdrawn_at: 2026-06-01T14:24:20+08:00
- factor_code: COMPOSITE_CSP
- withdrawn_version: v1
- reason: 用户确认当前复现与研报原文差距巨大，原 standard 结果不再作为可消费标准因子。
- research_restart: factor/research/panyue/composite_csp/rounds/r3
- preserved_evidence:
  - factor/standard/other/composite_csp/v1/factor.py
  - .data/cache/factor/other/composite_csp/

## Action

`latest` no longer points to `v1`. The v1 package and cache are preserved only for audit and comparison while r3 restarts alignment from the source report.
