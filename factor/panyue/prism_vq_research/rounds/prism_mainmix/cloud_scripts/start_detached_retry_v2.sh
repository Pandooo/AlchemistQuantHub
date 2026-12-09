#!/bin/bash
set -u
JOB=/lakebase/panyue/aqh/logs/jobs/prism-fix-allA-m30-2026-3
mkdir -p "$JOB"
nohup setsid --wait bash -c '/lakebase/panyue/aqh/logs/runs/prism_mainmix_20261203/start_retry_m30_v2.sh' \
  >/dev/null 2>&1 </dev/null &
echo $! >"$JOB/run.pid"
cat "$JOB/run.pid"
