#!/bin/sh
# Run every test: cloud sync + 管家 memory, the pipeline (Python, no network) and the learning site in a real browser.
set -e
cd "$(dirname "$0")/.."
c=$(python3 tests/test_cloud.py 2>&1 | tail -1)
echo "$c"
case "$c" in "CLOUD OK "*) ;; *) exit 1 ;; esac
out=$(python3 tests/test_pipeline.py 2>&1 | tail -1)
echo "$out"
case "$out" in "ALL OK "*) ;; *) exit 1 ;; esac
tmp=${out#ALL OK }
node tests/test_site_ui.js "$tmp/vault/03_Output/site/index.html"
