"""Step 5: calibration. A lighter "student" model tries each task using ONLY instruction.md.

For every attempt the student (1) picks which source files to read, (2) writes SEARCH/REPLACE edits,
and gets one repair round if its edits do not apply or break existing tests. Hidden tests then grade it
with the same reward rule as Harbor (any regression -> 0, else share of feature tests passing).

Outputs per task: attempts, solve rate (reward == 1), and whether an independent solution differed from
the reference patch (alternate-solution check). The solve rate goes into task.toml.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import llm, repo
from .ideas import repo_digest
from .repo import Edit

SYSTEM = "You are an AI software engineer working in a checkout of the Python library click."

EDIT_FORMAT = """\
Answer with ONLY edit blocks, no explanations, no markdown fences:

=== EDIT src/click/<file>.py ===
<<<<<<< SEARCH
(exact existing text, unique in the file, indentation preserved)
=======
(replacement text)
>>>>>>> REPLACE
=== END ===
(repeat EDIT blocks as needed; one SEARCH/REPLACE pair per block)
"""


def _parse_edits(raw: str) -> list[Edit]:
    parts = re.split(r"^=== (.+?) ===\s*$", raw, flags=re.M)
    edits = []
    for header, body in zip(parts[1::2], parts[2::2]):
        header = header.strip()
        if header == "END":
            break
        if header.startswith("EDIT "):
            m = re.search(r"^<<<<<<< SEARCH\n(.*?)\n=======\n(.*?)\n?>>>>>>> REPLACE\s*$", body, re.S | re.M)
            if m:
                edits.append(Edit(header[5:].strip(), m.group(1) + "\n", m.group(2) + "\n"))
    return edits


def _files_to_read(base_dir: Path, instruction: str, salt: str) -> list[str]:
    prompt = (
        f"{instruction}\n\n---\nAPI map of the repository:\n{repo_digest(base_dir)}\n\n"
        "Which source files under src/click/ must you read to implement this? "
        'Answer with ONLY a JSON array of at most 3 file names, e.g. ["types.py"].'
    )
    text = llm.generate(prompt, model=llm.SOLVER_MODEL, system=SYSTEM, temperature=0.4, salt=salt, label="solver:files")
    try:
        names = json.loads(text[text.find("[") : text.rfind("]") + 1])
    except ValueError:
        names = []
    out = [n for n in names if isinstance(n, str) and (base_dir / "src" / "click" / n).is_file()]
    return out[:3] or ["core.py"]


def attempt(
    base_dir: Path,
    instruction: str,
    tests: dict[str, str],
    f2p: list[str],
    p2p: list[str],
    oracle_patch: str,
    attempt_no: int,
    slug: str,
) -> dict:
    salt = f"{slug}:attempt{attempt_no}"
    info: dict = {"attempt": attempt_no, "reward": 0.0, "feature_tests_passed": 0, "error": ""}
    try:
        files = _files_to_read(base_dir, instruction, salt)
        info["files_read"] = files
        sources = "\n\n".join(
            f"----- BEGIN src/click/{n} -----\n{(base_dir / 'src' / 'click' / n).read_text('utf-8')}\n"
            f"----- END src/click/{n} -----"
            for n in files
        )
        prompt = f"{instruction}\n\n---\nSource files:\n\n{sources}\n\nImplement the feature.\n{EDIT_FORMAT}"
        raw = llm.generate(prompt, model=llm.SOLVER_MODEL, system=SYSTEM, temperature=0.7, salt=salt, label="solver:edit")
        for repair in range(2):  # first answer + at most one repair round
            edits = _parse_edits(raw)
            problem = ""
            patch = ""
            work = None
            try:
                patch, work = repo.make_patch(base_dir, edits)
                for fname, code in tests.items():
                    (work / fname).write_text(code, "utf-8")
                full = repo.run_pytest(work, ["tests"], timeout=900)
                broken = [t for t in p2p if full.statuses.get(t) != "PASSED"]
                done = [t for t in f2p if full.statuses.get(t) == "PASSED"]
                info["feature_tests_passed"] = len(done)
                info["regressions"] = len(broken)
                info["reward"] = 0.0 if broken else len(done) / len(f2p)
                if broken:
                    problem = f"{len(broken)} existing click tests now fail, e.g. {broken[:3]}"
            except repo.EditError as exc:
                problem = f"your edits could not be applied: {exc}"
            finally:
                if work is not None:
                    repo.discard(work)
            info["edits_applied"] = bool(patch)
            if patch:
                info["same_as_reference"] = re.sub(r"\s+", "", patch) == re.sub(r"\s+", "", oracle_patch)
                info["patch_added_lines"] = len(repo.patch_added_text(patch))
            if not problem or repair == 1 or (info["reward"] == 1.0):
                break
            raw = llm.generate(
                f"{prompt}\n\nYour previous answer:\n{raw}\n\nProblem found when applying/running it: {problem}\n"
                f"Fix it.\n{EDIT_FORMAT}",
                model=llm.SOLVER_MODEL, system=SYSTEM, temperature=0.4, salt=salt + ":repair", label="solver:repair",
            )
    except llm.LLMError as exc:
        info["error"] = str(exc)[:200]
    return info


def calibrate(
    base_dir: Path, instruction: str, tests: dict[str, str], f2p: list[str], p2p: list[str],
    oracle_patch: str, slug: str, attempts: int = 3, log=print,
) -> dict:
    runs = []
    for i in range(1, attempts + 1):
        r = attempt(base_dir, instruction, tests, f2p, p2p, oracle_patch, i, slug)
        log(f"      student attempt {i}: reward={r['reward']:.2f} ({r['feature_tests_passed']}/{len(f2p)} feature tests)")
        runs.append(r)
    solved = sum(1 for r in runs if r["reward"] == 1.0)
    differing = sum(1 for r in runs if r["reward"] == 1.0 and not r.get("same_as_reference"))
    rate = f"{solved}/{attempts}"
    difficulty = "hard" if solved == 0 else "medium" if solved < attempts else "easy"
    return {
        "model": llm.SOLVER_MODEL,
        "attempts": runs,
        "solve_rate": rate,
        "solved": solved,
        "alternate_solutions_passing": differing,
        "difficulty": difficulty,
    }
