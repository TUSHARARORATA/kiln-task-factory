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
        fh.write(f"{value:g}\n")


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
        m = re.match(r"^PASSED (\S.*)$", line)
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
