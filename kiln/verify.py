"""`python -m kiln verify`: re-check shipped task packages without any model.

For every task: nop reward must be 0.0, oracle reward must be 1.0 on 3 repeated runs, the tests must kill
>= 60% of mutants of the reference solution, and the feature must be absent from the newest upstream click.
This mirrors what the judges' Harbor runs check, but runs directly on the host for fast feedback.
"""
from __future__ import annotations

import json
import re
import subprocess
import tempfile
from pathlib import Path

from . import pipeline, repo
from .mutate import run_mutation


def _reward(run: repo.TestRun, f2p: list[str], p2p: list[str]) -> float:
    passed = run.ids("PASSED")
    if any(t not in passed for t in p2p):
        return 0.0
    return sum(1 for t in f2p if t in passed) / len(f2p)


def verify(clone: Path, tasks_dir: Path, upstream_commit: str | None = None) -> int:
    root = Path(__file__).resolve().parent.parent
    commit = (root / "BASE_COMMIT").read_text().strip()
    base = Path(tempfile.mkdtemp(prefix="kiln-verify-"))
    repo.export_commit(clone, commit, base)
    upstream, up_info = pipeline.prepare_upstream(clone, upstream_commit, print)
    tasks = sorted(p for p in tasks_dir.iterdir() if (p / "task.toml").is_file())
    results = []
    failures = 0
    for t in tasks:
        f2p = json.loads((t / "tests" / "fail_to_pass.json").read_text())
        p2p = json.loads((t / "tests" / "pass_to_pass.json").read_text())
        patch = (t / "solution" / "solution.patch").read_text()
        toml = (t / "task.toml").read_text()
        recorded = re.search(r'base_commit = "([0-9a-f]{40})"', toml)
        problems = []
        if not recorded or recorded.group(1) != commit:
            problems.append("task.toml base_commit does not match BASE_COMMIT")
        test_files = sorted(f.name for f in (t / "tests").glob("test_kiln_*.py"))

        def stage(apply_patch: bool) -> Path:
            d = repo.temp_copy(base)
            if apply_patch:
                subprocess.run(["git", "apply", "-"], input=patch, text=True, cwd=d, check=True)
            for name in test_files:
                (d / "tests" / name).write_text((t / "tests" / name).read_text(), "utf-8")
            return d

        nop_d, orc_d = stage(False), stage(True)
        try:
            nop = _reward(repo.run_pytest(nop_d, ["tests"]), f2p, p2p)
            orc = [_reward(repo.run_pytest(orc_d, ["tests"]), f2p, p2p) for _ in range(3)]
            if nop != 0.0:
                problems.append(f"nop reward {nop} != 0.0")
            if orc != [1.0, 1.0, 1.0]:
                problems.append(f"oracle rewards {orc} != [1.0, 1.0, 1.0]")
            changed = repo.added_lines(patch)
            mrep = run_mutation(orc_d, changed, [f"tests/{n}" for n in test_files], seed=t.name.removeprefix("click-").removesuffix("-001"))
            if mrep.score < 0.6:
                problems.append(f"mutation score {mrep.score:.0%} < 60%")
            novelty = "skipped"
            if upstream is not None:
                up = repo.temp_copy(upstream)
                try:
                    for name in test_files:
                        (up / "tests" / name).write_text((t / "tests" / name).read_text(), "utf-8")
                    upr = repo.run_pytest(up, [f"tests/{n}" for n in test_files])
                finally:
                    repo.discard(up)
                n_pass = sum(1 for x in f2p if x in upr.ids("PASSED"))
                novelty = f"{n_pass}/{len(f2p)} feature tests pass on upstream"
                if n_pass * 2 >= len(f2p):
                    problems.append("feature appears to exist upstream")
        finally:
            repo.discard(nop_d)
            repo.discard(orc_d)
        row = {"task": t.name, "nop": nop, "oracle": orc, "mutation": round(mrep.score, 3),
               "mutants": f"{mrep.killed}/{mrep.valid}", "novelty": novelty, "problems": problems}
        results.append(row)
        failures += bool(problems)
        print(f"{'OK  ' if not problems else 'FAIL'} {t.name}: nop={nop} oracle={orc} mutation={mrep.score:.0%} "
              f"({mrep.killed}/{mrep.valid}) novelty: {novelty} {problems or ''}", flush=True)
    repo.discard(base)
    if upstream:
        repo.discard(upstream)
    out = root / "evidence" / "verify.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"upstream": up_info, "results": results}, indent=1) + "\n", "utf-8")
    print(f"verified {len(results)} tasks, {failures} with problems")
    return 1 if failures else 0
