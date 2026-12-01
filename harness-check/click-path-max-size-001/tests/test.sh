#!/bin/bash
# Verifier. Runs in a fresh /app (separate mode). Harbor has already copied the agent's
# src/click changes into it, and the tests/ folder is uploaded from the original task.
# Writes 1 to /logs/verifier/reward.txt only if every feature test AND every regression test passes.
set -u
mkdir -p /logs/verifier
cd /app

# Put the hidden tests next to click's own tests, so click's pytest config applies.
cp /tests/test_path_max_size.py /tests/test_path_default_unchanged.py tests/

# 1. Feature tests: the new max_size behaviour.
python -m pytest -q -p no:cacheprovider tests/test_path_max_size.py
feature=$?

# 2. Regression tests: click's existing suites, plus the default-behaviour guard.
python -m pytest -q -p no:cacheprovider \
  tests/test_options.py tests/test_arguments.py tests/test_types tests/test_path_default_unchanged.py
regression=$?

if [ "$feature" -eq 0 ] && [ "$regression" -eq 0 ]; then
  echo 1 > /logs/verifier/reward.txt
else
  echo 0 > /logs/verifier/reward.txt
fi
echo "feature_exit=$feature regression_exit=$regression"
