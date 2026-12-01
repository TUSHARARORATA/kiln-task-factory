"""Helpers that touch the target repository (pallets/click) and run its test suite.

Everything happens in throw-away copies, so the user's clone is never modified.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

SRC_PREFIX = "src/click/"


class EditError(ValueError):
    """An edit proposed by the model could not be applied exactly."""


def git(*args: str, cwd: str | Path, check: bool = True) -> str:
    res = subprocess.run(
        ["git", "-c", "user.name=kiln", "-c", "user.email=kiln@example.invalid", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
    )
    if check and res.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {res.stderr.strip()[:500]}")
    return res.stdout


def export_commit(clone: str | Path, commit: str, dest: str | Path) -> None:
    """Write the exact tree of `commit` into dest (no .git). Fails if the hash is unknown."""
    full = git("rev-parse", "--verify", f"{commit}^{{commit}}", cwd=clone).strip()
    if full != commit:
        raise RuntimeError(f"commit mismatch: asked {commit}, repository resolved {full}")
    Path(dest).mkdir(parents=True, exist_ok=True)
    tar = subprocess.run(["git", "archive", commit], cwd=clone, capture_output=True, check=True)
    subprocess.run(["tar", "-x", "-C", str(dest)], input=tar.stdout, check=True)


def copy_tree(src: str | Path, dest: str | Path) -> Path:
    shutil.copytree(src, dest, symlinks=True, dirs_exist_ok=True)
    return Path(dest)


def temp_copy(src: str | Path) -> Path:
    d = Path(tempfile.mkdtemp(prefix="kiln-ws-"))
    copy_tree(src, d)
    return d


def discard(path: str | Path) -> None:
    shutil.rmtree(path, ignore_errors=True)


# --------------------------------------------------------------------------- edits and patches


@dataclass
class Edit:
    file: str      # repo-relative path, must live under src/click/
    search: str    # exact text to find (must occur exactly once)
    replace: str


def apply_edits(root: str | Path, edits: list[Edit]) -> None:
    """Apply search/replace edits. Raises EditError with a message the model can act on."""
    if not edits:
        raise EditError("no source edits were provided")
    for e in edits:
        if not e.file.startswith(SRC_PREFIX) or ".." in e.file:
            raise EditError(f"edits may only change files under {SRC_PREFIX}: got {e.file}")
        path = Path(root) / e.file
        if not path.is_file():
            raise EditError(f"file does not exist: {e.file}")
        text = path.read_text("utf-8")
        count = text.count(e.search)
        if count == 0:
            raise EditError(
                f"SEARCH text not found in {e.file}. It must match the file exactly, including indentation:\n"
                f"{e.search[:300]}"
            )
        if count > 1:
            raise EditError(
                f"SEARCH text occurs {count} times in {e.file}; include more surrounding lines so it is unique:\n"
                f"{e.search[:300]}"
            )
        path.write_text(text.replace(e.search, e.replace, 1), "utf-8")


def make_patch(base_dir: str | Path, edits: list[Edit]) -> tuple[str, Path]:
    """Return (unified git diff, patched working copy). Raises EditError if an edit does not apply."""
    work = temp_copy(base_dir)
    git("init", "-q", cwd=work)
    git("add", "-A", cwd=work)
    git("commit", "-q", "-m", "base", cwd=work)
    apply_edits(work, edits)
    patch = git("diff", cwd=work)
    if not patch.strip():
        raise EditError("edits produced an empty diff")
    return patch, work


def added_lines(patch: str) -> dict[str, set[int]]:
    """Map file -> set of line numbers (in the patched file) that the patch added or changed."""
    out: dict[str, set[int]] = {}
    current = None
    new_line = 0
    for line in patch.splitlines():
        if line.startswith("+++ b/"):
            current = line[6:]
            out.setdefault(current, set())
        elif line.startswith("@@"):
            m = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", line)
            new_line = int(m.group(1)) if m else 0
        elif current and line.startswith("+") and not line.startswith("+++"):
            out[current].add(new_line)
            new_line += 1
        elif current and line.startswith(" "):
            new_line += 1
    return out


def patch_added_text(patch: str) -> list[str]:
    return [l[1:] for l in patch.splitlines() if l.startswith("+") and not l.startswith("+++")]


# --------------------------------------------------------------------------- running pytest


@dataclass
class TestRun:
    statuses: dict[str, str]  # test id -> PASSED/FAILED/ERROR
    exit_code: int
    output: str

    def ids(self, status: str) -> set[str]:
        return {k for k, v in self.statuses.items() if v == status}


_RESULT = re.compile(r"^(PASSED|FAILED|ERROR) (\S.*)$")


def run_pytest(root: str | Path, args: list[str], timeout: int = 900, extra_env: dict | None = None) -> TestRun:
    """Run pytest inside `root` with the copy's own src/ on the import path."""
    env = dict(os.environ)
    env["PYTHONPATH"] = str(Path(root) / "src")
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("PYTEST_ADDOPTS", None)
    if extra_env:
        env.update(extra_env)
    try:
        res = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-rA", "--tb=short", "-p", "no:cacheprovider", *args],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
        )
        out, code = res.stdout + res.stderr, res.returncode
    except subprocess.TimeoutExpired as exc:
        out = (exc.stdout or b"").decode("utf-8", "replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        code = 124
    # Make the output reproducible: it is shown to the model as feedback, so it must not contain
    # temp-directory names or timings (otherwise cached model answers could never be replayed).
    root_s = str(Path(root))
    for variant in {root_s, str(Path(root).resolve()), "/private" + root_s}:
        out = out.replace(variant, "<repo>")
    out = re.sub(r"\bin \d+(\.\d+)?s( \(\d+:\d+:\d+\))?", "in Xs", out)
    out = re.sub(r"\b\d+(\.\d+)?s (call|setup|teardown)\b", "Xs \\2", out)
    out = re.sub(r"0x[0-9a-f]{6,}", "0xADDR", out)
    statuses: dict[str, str] = {}
    for line in out.splitlines():
        m = _RESULT.match(line)
        if not m:
            continue
        status, rest = m.groups()
        # FAILED/ERROR lines carry " - message"; PASSED lines never do.
        tid = rest.split(" - ", 1)[0] if status != "PASSED" else rest
        statuses[tid.strip()] = status
    return TestRun(statuses, code, out)
