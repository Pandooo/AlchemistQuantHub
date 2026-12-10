#!/bin/bash
set -u
JOB=/lakebase/panyue/aqh/logs/jobs/prism-fix-allA-m30-2026-3
LOG=/lakebase/panyue/aqh/logs/jobs/prism-fix-allA-m30-2026-3/resume.log
while [ ! -f "$JOB/run.exitcode" ]; do sleep 20; done
rc=$(cat "$JOB/run.exitcode" 2>/dev/null || echo missing)
kill -CONT 68490 68489 2>/dev/null || true
printf '%s resumed pod1 scheduler after retry rc=%s\n' "$(date -Is)" "$rc" >>"$LOG"
