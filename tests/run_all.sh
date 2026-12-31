#!/bin/sh
# Run every test: cloud sync + 管家 memory, more than one X account, the pipeline (Python, no network) and the learning site in a real browser.
set -e
cd "$(dirname "$0")/.."
full=$(python3 tests/test_cloud.py 2>&1) || true
c=$(printf '%s\n' "$full" | tail -1)
case "$c" in "CLOUD OK "*) echo "$c" ;; *) printf '%s\n' "$full" | tail -30; exit 1 ;; esac
full=$(python3 tests/test_accounts.py 2>&1) || true
c=$(printf '%s\n' "$full" | tail -1)
case "$c" in "ACCOUNTS OK "*) echo "$c" ;; *) printf '%s\n' "$full" | tail -30; exit 1 ;; esac
acc=${c#ACCOUNTS OK }
full=$(python3 tests/test_pipeline.py 2>&1) || true
out=$(printf '%s\n' "$full" | tail -1)
case "$out" in "ALL OK "*) echo "$out" ;; *) printf '%s\n' "$full" | tail -30; exit 1 ;; esac
tmp=${out#ALL OK }
node tests/test_site_ui.js "$tmp/vault/03_Output/site/index.html"
node tests/test_site_ui.js "$acc/vault/03_Output/site/index.html"
node tests/test_capture.js
