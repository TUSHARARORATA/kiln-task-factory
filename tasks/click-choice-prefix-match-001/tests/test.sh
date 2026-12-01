#!/bin/bash
# Verifier entry point. Harbor runs it in a fresh container (separate mode) where the agent's
# src/click changes have already been copied in. All grading logic lives in grade.py.
set -u
mkdir -p /logs/verifier
cd /app
python /tests/grade.py
