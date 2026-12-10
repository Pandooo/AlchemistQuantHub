# AI committee direct -p runbook

Preferred runner (injects prior speeches into each round and preserves the exact sent prompt):

.venv/bin/python3 agent/skills/strategy/ai-committee-committee-run/scripts/run_direct_p_committee.py --prompt-dir strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-02-28 --execution-dir strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-02-28/executed --provider codex --rounds 2

Manual fallback: run each prompt and save stdout as JSON.

codex exec "$(cat strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-02-28/00_initial_growth.md)" > strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-02-28/00_initial_growth.json
codex exec "$(cat strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-02-28/00_initial_value.md)" > strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-02-28/00_initial_value.json
codex exec "$(cat strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-02-28/00_initial_large_cap.md)" > strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-02-28/00_initial_large_cap.json
codex exec "$(cat strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-02-28/00_initial_small_cap.md)" > strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-02-28/00_initial_small_cap.json
codex exec "$(cat strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-02-28/01_round_1_growth.md)" > strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-02-28/01_round_1_growth.json
codex exec "$(cat strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-02-28/01_round_1_value.md)" > strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-02-28/01_round_1_value.json
codex exec "$(cat strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-02-28/01_round_1_large_cap.md)" > strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-02-28/01_round_1_large_cap.json
codex exec "$(cat strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-02-28/01_round_1_small_cap.md)" > strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-02-28/01_round_1_small_cap.json
codex exec "$(cat strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-02-28/02_round_2_growth.md)" > strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-02-28/02_round_2_growth.json
codex exec "$(cat strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-02-28/02_round_2_value.md)" > strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-02-28/02_round_2_value.json
codex exec "$(cat strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-02-28/02_round_2_large_cap.md)" > strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-02-28/02_round_2_large_cap.json
codex exec "$(cat strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-02-28/02_round_2_small_cap.md)" > strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-02-28/02_round_2_small_cap.json
codex exec "$(cat strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-02-28/99_manager_final.md)" > strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-02-28/99_manager_final.json

After manager JSON is produced, normalize it:

.venv/bin/python3 agent/skills/strategy/ai-committee-committee-run/scripts/committee_run.py --feature-pack /Users/panyue/Projects/AlchemistQuantHub/strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/feature_packs/2025-02-28.json --raw-response strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-02-28/executed/99_manager_final.json --provider codex --model direct-p --prompt-hash <copy prompt_bundle_hash from strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-02-28/executed/execution_manifest.json> --output strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-02-28/committee_report.json

After committee report and ledger are produced, record the full decision process:

.venv/bin/python3 agent/skills/strategy/ai-committee-committee-run/scripts/record_decision_process.py --feature-pack /Users/panyue/Projects/AlchemistQuantHub/strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/feature_packs/2025-02-28.json --prompt-dir strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-02-28/executed --resource-manifest /Users/panyue/Projects/AlchemistQuantHub/strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/resource_manifests/2025-02-28.json --committee-report strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-02-28/committee_report.json --output strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r3/prompts/2025-02-28/decision_process.json
