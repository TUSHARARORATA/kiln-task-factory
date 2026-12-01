"""Step 4: write a validated draft as a Harbor 0.25 task package.

tasks/<name>/
  instruction.md            what the agent sees
  task.toml                 metadata incl. the full 40-char base commit
  environment/Dockerfile    click at the pinned commit
  solution/solve.sh + solution.patch      the reference implementation (oracle)
  tests/test.sh             verifier entry point
  tests/grade.py            computes the reward (guide rule: any regression -> 0, else share of feature tests)
  tests/test_kiln_*.py      hidden tests
  tests/fail_to_pass.json   feature tests (fail before, pass after)
  tests/pass_to_pass.json   regression tests (pass before and after)
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

DOCKERFILE = """\
# Builds click starting at the pinned base commit (see BASE_COMMIT and task.toml).
FROM python:3.12-slim

# "less" is needed by click's own pager tests (tests/test_utils/test_echo_via_pager.py).
RUN apt-get update \\
 && apt-get install -y --no-install-recommends git ca-certificates less \\
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Clone click and check out exactly the pinned commit. The build fails if the hash does not exist.
RUN git clone --quiet https://github.com/pallets/click.git /app \\
 && cd /app \\
 && git checkout --quiet {commit} \\
 && test "$(git rev-parse HEAD)" = "{commit}" \\
 && pip install --quiet -e . pytest==9.2.0
"""

TEST_SH = """\
#!/bin/bash
# Verifier entry point. Harbor runs it in a fresh container (separate mode) where the agent's
# src/click changes have already been copied in. All grading logic lives in grade.py.
set -u
mkdir -p /logs/verifier
cd /app
python /tests/grade.py
"""

GRADE_PY = '''\
"""Computes the reward. Rule from the hackathon guide:
 - if any regression (pass_to_pass) test fails        -> 0.0
 - else, share of feature (fail_to_pass) tests passing -> 1.0 when all pass
Standard library only."""
import json
import os
import re
import shutil
import subprocess
import sys

TESTS = "/tests"
APP = "/app"
REWARD = "/logs/verifier/reward.txt"


def write(value):
    os.makedirs(os.path.dirname(REWARD), exist_ok=True)
    with open(REWARD, "w") as fh:
        fh.write(f"{value:g}\\n")


def main():
    f2p = json.load(open(os.path.join(TESTS, "fail_to_pass.json")))
    p2p = json.load(open(os.path.join(TESTS, "pass_to_pass.json")))
    for name in os.listdir(TESTS):
        if name.startswith("test_kiln_") and name.endswith(".py"):
            shutil.copy(os.path.join(TESTS, name), os.path.join(APP, "tests", name))
    res = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-rA", "-p", "no:cacheprovider", "tests"],
        cwd=APP, capture_output=True, text=True,
    )
    out = res.stdout + res.stderr
    passed = set()
    for line in out.splitlines():
        m = re.match(r"^PASSED (\\S.*)$", line)
        if m:
            passed.add(m.group(1).strip())
    broken = [t for t in p2p if t not in passed]
    done = [t for t in f2p if t in passed]
    print(f"feature tests passed: {len(done)}/{len(f2p)}; regression tests broken: {len(broken)}/{len(p2p)}")
    for t in broken[:20]:
        print("  REGRESSION", t)
    if broken:
        write(0)
    else:
        write(len(done) / len(f2p))
    print(f"reward written: {len(done) / len(f2p) if not broken else 0}")


if __name__ == "__main__":
    main()
'''

SOLVE_SH = """\
#!/bin/bash
# Reference solution (oracle): applies the reviewed patch to click at the pinned commit.
set -euo pipefail
cd /app
git apply /solution/solution.patch
echo "applied solution.patch"
"""


def _toml_str(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)


def task_toml(name: str, commit: str, description: str, keywords: list[str], meta: dict) -> str:
    extra = "\n".join(
        f"{k} = {json.dumps(v)}" if not isinstance(v, str) else f"{k} = {_toml_str(v)}" for k, v in meta.items()
    )
    return f"""\
schema_version = "1.4"
# The agent's code changes. Harbor copies these into the clean verifier container at the same
# paths before grading, so the grader uses the agent's library but the original tests.
artifacts = ["/app/src/click"]

[task]
name = "kiln/{name}"
version = "1.0.0"
description = {_toml_str(description)}
keywords = {json.dumps(keywords)}
[[task.authors]]
name = "Tushar Arora"

[metadata]
# Required by the hackathon guide. base_commit must match the BASE_COMMIT file.
base_commit = "{commit}"
repository = "https://github.com/pallets/click"
license = "BSD-3-Clause"
track = "Track 1: Coding Task Factory"
{extra}

[verifier]
timeout_sec = 900.0
# separate: grading runs in a fresh container, so the agent cannot change the tests it is graded with.
environment_mode = "separate"
collect = []

[verifier.env]

[agent]
timeout_sec = 900.0

[environment]
network_mode = "public"
build_timeout_sec = 900.0
os = "linux"
mcp_servers = []

[environment.env]

[solution.env]
"""


def write_task(
    out_dir: Path,
    *,
    name: str,
    commit: str,
    instruction: str,
    patch: str,
    tests: dict[str, str],
    f2p: list[str],
    p2p: list[str],
    description: str,
    keywords: list[str],
    meta: dict,
) -> Path:
    if out_dir.exists():
        shutil.rmtree(out_dir)
    (out_dir / "environment").mkdir(parents=True)
    (out_dir / "solution").mkdir()
    (out_dir / "tests").mkdir()
    (out_dir / "instruction.md").write_text(instruction, "utf-8")
    (out_dir / "task.toml").write_text(task_toml(name, commit, description, keywords, meta), "utf-8")
    (out_dir / "environment" / "Dockerfile").write_text(DOCKERFILE.format(commit=commit), "utf-8")
    (out_dir / "solution" / "solution.patch").write_text(patch, "utf-8")
    (out_dir / "solution" / "solve.sh").write_text(SOLVE_SH, "utf-8")
    (out_dir / "tests" / "test.sh").write_text(TEST_SH, "utf-8")
    (out_dir / "tests" / "grade.py").write_text(GRADE_PY, "utf-8")
    for fname, code in tests.items():
        (out_dir / "tests" / Path(fname).name).write_text(code, "utf-8")
    (out_dir / "tests" / "fail_to_pass.json").write_text(json.dumps(sorted(f2p), indent=1) + "\n", "utf-8")
    (out_dir / "tests" / "pass_to_pass.json").write_text(json.dumps(sorted(p2p), indent=1) + "\n", "utf-8")
    for sh in (out_dir / "solution" / "solve.sh", out_dir / "tests" / "test.sh"):
        sh.chmod(0o755)
    return out_dir
