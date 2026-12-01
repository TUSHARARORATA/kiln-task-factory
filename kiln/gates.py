"""Step 3: the gates. Plain deterministic code decides whether a draft becomes a task.

Gate list (a draft ships only if ALL pass)
  G1 patch      the reference edits apply exactly and only touch src/click/
  G2 nop        on the untouched repo every feature test fails (reward 0.0)
  G3 oracle     with the reference patch every feature + guard test passes (reward 1.0)
  G4 regression the whole existing click suite still passes with the patch
  G5 novelty    the feature tests also FAIL on the newest upstream click (feature is not already upstream)
  G6 spec       instruction names every new public identifier the solution adds, does not copy solution code
  G7 mutation   tests kill >= 60% of bugs planted in the solution
  G8 repeat     nop and oracle give identical results on 3 repeated runs
"""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import repo
from .author import Draft, file_slug
from .mutate import run_mutation
from .repo import Edit

MIN_FEATURE_TESTS = 6
MIN_GUARD_TESTS = 2
MUTATION_THRESHOLD = 0.60
MIN_VALID_MUTANTS = 6


@dataclass
class GateResult:
    ok: bool = False
    failed_gate: str = ""
    feedback: str = ""
    data: dict = field(default_factory=dict)
    # filled on success for packaging
    patch: str = ""
    f2p: list[str] = field(default_factory=list)
    guards: list[str] = field(default_factory=list)
    touched: list[str] = field(default_factory=list)


def _tail(text: str, n: int = 7000) -> str:
    """The part of pytest's output that explains failures (the FAILURES section), else the end of the output."""
    start = text.find(" FAILURES ")
    if start >= 0:
        end = text.find(" PASSES ", start)
        end = end if end > 0 else text.find("short test summary", start)
        section = text[start : end if end > 0 else len(text)]
        return section[:n]
    return text[-n:]


def _fail(res: GateResult, gate: str, feedback: str) -> GateResult:
    res.ok = False
    res.failed_gate = gate
    res.feedback = f"[{gate}] {feedback}"
    return res


# ------------------------------------------------------------------ helpers for the spec gate


def _defs(tree: ast.AST) -> dict[str, set[str]]:
    """qualified function/class name -> parameter names."""
    out: dict[str, set[str]] = {}

    def visit(node: ast.AST, prefix: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                q = f"{prefix}{child.name}"
                a = child.args
                out[q] = {x.arg for x in a.posonlyargs + a.args + a.kwonlyargs} | (
                    {a.vararg.arg} if a.vararg else set()
                ) | ({a.kwarg.arg} if a.kwarg else set())
                visit(child, q + ".")
            elif isinstance(child, ast.ClassDef):
                q = f"{prefix}{child.name}"
                out.setdefault(q, set())
                visit(child, q + ".")

    visit(tree, "")
    return out


def new_public_identifiers(base_dir: Path, patched_dir: Path, files: list[str]) -> list[str]:
    names: set[str] = set()
    for rel in files:
        if not rel.endswith(".py"):
            continue
        old = _defs(ast.parse((base_dir / rel).read_text("utf-8")))
        new = _defs(ast.parse((patched_dir / rel).read_text("utf-8")))
        for q, params in new.items():
            leaf = q.split(".")[-1]
            if q not in old:
                if not leaf.startswith("_"):
                    names.add(leaf)
                for p in params:
                    if not p.startswith("_") and p not in ("self", "cls"):
                        names.add(p)
            else:
                for p in params - old[q]:
                    if not p.startswith("_") and p not in ("self", "cls"):
                        names.add(p)
    # Only names that are genuinely NEW to the library need to be spelled out in the instruction: a solver
    # already knows words like "ctx" or "param" that appear all over the existing code base.
    existing = "\n".join(p.read_text("utf-8") for p in sorted((base_dir / "src" / "click").glob("*.py")))
    return sorted(n for n in names if not re.search(rf"\b{re.escape(n)}\b", existing))


def touched_symbols(patched_dir: Path, changed: dict[str, set[int]]) -> list[str]:
    """Enclosing function/class names of the changed lines, e.g. 'types.py:Path.convert'."""
    out: set[str] = set()
    for rel, lines in changed.items():
        if not rel.endswith(".py"):
            continue
        tree = ast.parse((patched_dir / rel).read_text("utf-8"))

        def visit(node: ast.AST, prefix: str) -> None:
            for child in ast.iter_child_nodes(node):
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    q = f"{prefix}{child.name}"
                    end = getattr(child, "end_lineno", child.lineno)
                    inner = any(isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef)) for c in child.body)
                    if not isinstance(child, ast.ClassDef) or not inner:
                        if any(child.lineno <= ln <= end for ln in lines):
                            out.add(f"{Path(rel).name}:{q}")
                    visit(child, q + ".")

        visit(tree, "")
    return sorted(out)


def spec_check(instruction: str, new_ids: list[str], added_code: list[str]) -> str:
    problems = []
    words = len(instruction.split())
    if words < 100 or words > 700:
        problems.append(f"instruction has {words} words; write between 100 and 700")
    if "src/click" not in instruction:
        problems.append("instruction must tell the engineer to change only files under `src/click/`")
    missing = [n for n in new_ids if not re.search(rf"\b{re.escape(n)}\b", instruction)]
    if missing:
        problems.append(
            "the solution adds these public names but the instruction never mentions them, so a solver cannot know "
            f"them: {', '.join(missing)}. Name every new function, class and parameter in the instruction."
        )
    leaked = []
    norm = re.sub(r"\s+", " ", instruction)
    for line in added_code:
        s = line.strip()
        if s.startswith(('"', "'", "f\"", "f'")):
            continue  # a bare message string: exact messages are part of the public contract, so they may be quoted
        if len(s) >= 35 and not s.startswith(("#", '"""', "'''")) and re.sub(r"\s+", " ", s) in norm:
            leaked.append(s)
    if leaked:
        problems.append(f"instruction copies solution code verbatim ({leaked[0][:80]!r}); describe behaviour only")
    return "; ".join(problems)


# ------------------------------------------------------------------ evaluation


def evaluate(
    base_dir: Path,
    draft: Draft,
    slug: str,
    base_pass: list[str],
    upstream_dir: Path | None,
    *,
    final: bool = False,
    log=print,
) -> GateResult:
    """Run gates G1-G7 (and G8 when final=True). Returns a GateResult with actionable feedback on failure."""
    res = GateResult()
    fs = file_slug(slug)
    feature_file = f"tests/test_kiln_{fs}.py"
    guard_file = f"tests/test_kiln_{fs}_guards.py"
    for needed in (feature_file, guard_file):
        if needed not in draft.tests:
            return _fail(res, "G0-format", f"missing test file {needed}")
    extras = set(draft.tests) - {feature_file, guard_file}
    if extras:
        return _fail(res, "G0-format", f"unexpected extra test files: {sorted(extras)}")
    test_files = sorted(draft.tests)

    # ---- G1 patch
    try:
        patch, patched = repo.make_patch(base_dir, draft.edits)
    except repo.EditError as exc:
        return _fail(res, "G1-patch", str(exc))
    res.patch = patch
    changed = repo.added_lines(patch)
    n_added = sum(len(v) for v in changed.values())
    res.data["patch"] = {"files": sorted(changed), "added_lines": n_added}
    if n_added > 220:
        repo.discard(patched)
        return _fail(res, "G1-patch", f"patch adds {n_added} lines; keep the change small (<= 220)")
    try:
        for rel in changed:
            ast.parse((patched / rel).read_text("utf-8"))
    except SyntaxError as exc:
        repo.discard(patched)
        return _fail(res, "G1-patch", f"patched file has a syntax error: {exc}")
    res.touched = touched_symbols(patched, changed)

    nop_dir = repo.temp_copy(base_dir)
    try:
        for d in (nop_dir, patched):
            for fname, code in draft.tests.items():
                (d / fname).write_text(code, "utf-8")

        # ---- G2 nop / G3 oracle (only the new test files)
        nop = repo.run_pytest(nop_dir, test_files, timeout=300)
        orc = repo.run_pytest(patched, test_files, timeout=300)
        feat_ids = sorted(t for t in orc.ids("PASSED") if t.startswith(feature_file + "::"))
        guard_ids = sorted(t for t in orc.ids("PASSED") if t.startswith(guard_file + "::"))
        broken = sorted(t for t, s in orc.statuses.items() if s != "PASSED")
        if broken or orc.exit_code != 0:
            repo.discard(patched)
            return _fail(
                res, "G3-oracle",
                "with your reference edits these tests do not pass (every feature and guard test must pass):\n"
                f"{broken[:10]}\n--- pytest failures ---\n{_tail(orc.output)}\n"
                f"--- your edits as applied (git diff) ---\n{patch[:5000]}",
            )
        if len(feat_ids) < MIN_FEATURE_TESTS:
            repo.discard(patched)
            return _fail(res, "G3-oracle", f"only {len(feat_ids)} feature tests; need at least {MIN_FEATURE_TESTS}")
        if len(guard_ids) < MIN_GUARD_TESTS:
            repo.discard(patched)
            return _fail(res, "G3-oracle", f"only {len(guard_ids)} guard tests; need at least {MIN_GUARD_TESTS}")
        passing_at_base = sorted(set(feat_ids) & nop.ids("PASSED"))
        if passing_at_base:
            repo.discard(patched)
            return _fail(
                res, "G2-nop",
                "these feature tests already PASS on the original code, so they do not test the new feature; "
                f"rewrite them so they fail without the edits: {passing_at_base}",
            )
        guard_bad = sorted(set(guard_ids) - nop.ids("PASSED"))
        if guard_bad:
            repo.discard(patched)
            return _fail(
                res, "G2-nop",
                "guard tests must PASS on the original code too (they protect existing behaviour); these fail "
                f"there: {guard_bad}\n--- output tail ---\n{_tail(nop.output)}",
            )
        res.f2p, res.guards = feat_ids, guard_ids
        res.data["nop"] = {"feature_tests_failing": len(feat_ids), "guards_passing": len(guard_ids), "reward": 0.0}
        res.data["oracle"] = {"feature_tests_passing": len(feat_ids), "guards_passing": len(guard_ids), "reward": 1.0}

        # ---- G4 regression on the whole suite
        full = repo.run_pytest(patched, ["tests"], timeout=900)
        regress = sorted(t for t in base_pass if full.statuses.get(t) != "PASSED")
        if regress:
            repo.discard(patched)
            return _fail(
                res, "G4-regression",
                f"{len(regress)} existing tests break with your edits, e.g. {regress[:6]}\n"
                f"--- output tail ---\n{_tail(full.output)}",
            )
        res.data["regression"] = {"existing_tests_checked": len(base_pass), "broken": 0}

        # ---- G5 novelty vs newest upstream click
        if upstream_dir is not None:
            up = repo.temp_copy(upstream_dir)
            try:
                for fname, code in draft.tests.items():
                    (up / fname).write_text(code, "utf-8")
                upr = repo.run_pytest(up, [feature_file], timeout=300)
            finally:
                repo.discard(up)
            up_pass = sorted(set(feat_ids) & upr.ids("PASSED"))
            res.data["novelty"] = {"feature_tests_passing_on_upstream_main": len(up_pass), "of": len(feat_ids)}
            if len(up_pass) * 2 >= len(feat_ids):
                repo.discard(patched)
                return _fail(
                    res, "G5-novelty",
                    f"{len(up_pass)}/{len(feat_ids)} feature tests already pass on the newest upstream click, so "
                    "this feature seems to exist already. Choose a different behaviour.",
                )

        # ---- G6 spec / leak
        new_ids = new_public_identifiers(base_dir, patched, [f for f in changed if f.endswith(".py")])
        problem = spec_check(draft.instruction, new_ids, repo.patch_added_text(patch))
        res.data["spec"] = {"new_public_names": new_ids, "problems": problem}
        if problem:
            repo.discard(patched)
            return _fail(res, "G6-spec", problem)

        # ---- G7 mutation testing
        log("      mutation testing ...")
        mrep = run_mutation(patched, changed, test_files, seed=slug)
        res.data["mutation"] = mrep.to_dict()
        if mrep.invalid == -1:
            repo.discard(patched)
            return _fail(res, "G7-mutation", "internal: unparse baseline failed; adjust the edit formatting")
        if mrep.valid < MIN_VALID_MUTANTS:
            repo.discard(patched)
            return _fail(
                res, "G7-mutation",
                f"only {mrep.valid} mutable code sites in your change; make the solution contain more real logic",
            )
        if mrep.score < MUTATION_THRESHOLD:
            lines = []
            for m in mrep.mutants:
                if m.status == "survived":
                    src = (patched / m.file).read_text("utf-8").splitlines()[m.line - 1].strip()
                    lines.append(f"  line {m.line} `{src[:90]}` survived mutation: {m.detail}")
            repo.discard(patched)
            return _fail(
                res, "G7-mutation",
                f"tests killed only {mrep.killed}/{mrep.valid} planted bugs (need {int(MUTATION_THRESHOLD*100)}%). "
                "Add tests that fail when these changes are broken:\n" + "\n".join(lines[:12]),
            )

        # ---- G8 repeatability (3 identical runs)
        if final:
            log("      repeat runs (3x nop, 3x oracle, full suite) ...")
            sigs = set()
            for _ in range(3):
                n = repo.run_pytest(nop_dir, test_files, timeout=300)
                o = repo.run_pytest(patched, ["tests"], timeout=900)
                sigs.add(
                    (
                        tuple(sorted(t for t in n.ids("PASSED") if t in set(feat_ids))),
                        tuple(sorted(t for t in feat_ids + guard_ids if o.statuses.get(t) == "PASSED")),
                        tuple(sorted(t for t in base_pass if o.statuses.get(t) != "PASSED")),
                    )
                )
            res.data["repeat"] = {"runs": 3, "identical": len(sigs) == 1}
            if len(sigs) != 1:
                repo.discard(patched)
                return _fail(res, "G8-repeat", "results differ between repeated runs: the tests are flaky")

        res.ok = True
        return res
    finally:
        repo.discard(nop_dir)
        repo.discard(patched)


def base_suite(base_dir: Path, runs: int = 2) -> list[str]:
    """Existing tests that pass on the untouched commit in every one of `runs` runs (flaky ones are dropped)."""
    sets = []
    for _ in range(runs):
        d = repo.temp_copy(base_dir)
        try:
            r = repo.run_pytest(d, ["tests"], timeout=900)
        finally:
            repo.discard(d)
        sets.append(r.ids("PASSED"))
    stable = set.intersection(*sets)
    return sorted(stable)
