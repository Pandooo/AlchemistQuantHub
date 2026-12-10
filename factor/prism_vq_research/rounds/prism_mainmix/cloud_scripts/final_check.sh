#!/bin/bash
# Read-only: live personal-account processes, GPU memory and inference status on both Pods.
W=/lakebase/panyue/aqh/factor/panyue/prism_vq_research/rounds/prism_mainmix
for p in 0 1; do
  echo "== pod$p"
  sudo -n kubectl exec -n nffund nffund-pod-$p -c openclip -- bash -c 'ps -eo pid,user,stat,etime,args | awk '"'"'$2 == 1002 && $3 !~ /Z/ && $6 !~ /awk/'"'"' | cut -c1-110; nvidia-smi --query-gpu=memory.used --format=csv,noheader | tr "\n" ";"'
  python3 - "$W/latest_pod$p.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
print("  dispatcher status: assembled", len(d["assembled"]), "failed", list(d["failed"])[:3])
PY
done
