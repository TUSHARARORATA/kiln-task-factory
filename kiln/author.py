"""Step 2: turn one idea into a complete task draft (instruction + reference edits + tests).

The model answers in a plain tagged format (easier to get right than JSON for code):

    === INSTRUCTION ===
    markdown ...
    === EDIT src/click/types.py ===
    <<<<<<< SEARCH
    exact old text
    =======
    new text
    >>>>>>> REPLACE
    === TEST tests/test_kiln_<name>.py ===
    python ...
    === END ===

Code (not the model) parses the blocks, applies the edits and produces the git patch.
"""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import llm
from .ideas import Idea
from .repo import Edit

SYSTEM = (
    "You are a senior open-source maintainer and a meticulous benchmark author. You write feature requests, "
    "reference implementations and hidden tests for a benchmark that measures AI coding agents."
)

RULES = """\
Deliverables, all in the tagged format described at the end:

1. INSTRUCTION - a feature request written like a good GitHub issue (markdown, 150-450 words). It is the ONLY thing
   the AI engineer sees, so it must contain EVERY detail the tests check: exact function/class/parameter names,
   defaults, exact error message wording, exit codes and edge-case behaviour. Describe WHAT must happen, never HOW to
   implement it: no code from the solution, no hints about which function to edit. End with these three sentences:
   "Change only files under `src/click/`. Do not modify existing tests. Existing behaviour must not change when the
   new feature is not used."
2. EDIT blocks - the reference implementation as SEARCH/REPLACE edits on files under src/click/. Rules: SEARCH text
   must match the file exactly (copy it, keep indentation) and be unique in that file; keep the change small and in
   the style of the surrounding code; update docstrings; type annotations are expected; do not add dependencies;
   no network access, no randomness, no time dependence.
3. TEST blocks - two files:
   a) tests/test_kiln_{slug}.py : 7 to 12 FEATURE tests that all FAIL on the original code and PASS with your edits.
      Cover the main behaviour, defaults, each edge rule and exact error messages. Use only the interface that
      the INSTRUCTION specifies. Use pytest, click.testing.CliRunner and tmp_path. Tests must be deterministic and
      independent of each other and of the terminal width.
   b) tests/test_kiln_{slug}_guards.py : 2 to 4 GUARD tests that PASS both before and after the change and prove that
      existing behaviour is unchanged when the new feature is not used.

QUALITY RULES (automatic checks reject violations; read them carefully):
- Before answering, mentally EXECUTE every test against the code you are changing. Every assertion about EXISTING
  behaviour (error messages, help text, formats, exit codes) must be copied from the provided source files, never
  remembered. Prefer asserting on short stable substrings (for example the option name and the key words of an error
  message) over long sentences you cannot verify.
- If you add a keyword argument to a class, follow the whole inheritance chain: classes that forward **attrs or
  **kwargs to a parent (for example click.Option -> click.Parameter) will raise TypeError for names they do not
  consume, so consume the new argument before it reaches the parent.
- Keep the feature small and focused: one coherent behaviour change, implemented with real logic (conditions,
  validation, error paths) rather than a one-line alias.
- Tests use only public API plus CliRunner. `CliRunner().invoke(...)` returns a result whose `.output` holds stdout and
  stderr combined; a usage error exits with code 2.
- Every new function, class and keyword argument must be named in the INSTRUCTION.
"""

FORMAT = """\
Answer with ONLY these blocks, nothing before or after them, no markdown fences around code:

=== INSTRUCTION ===
(markdown)
=== EDIT src/click/<file>.py ===
<<<<<<< SEARCH
(exact existing text)
=======
(replacement text)
>>>>>>> REPLACE
(repeat EDIT blocks as needed; one SEARCH/REPLACE pair per block)
=== TEST tests/test_kiln_{slug}.py ===
(python)
=== TEST tests/test_kiln_{slug}_guards.py ===
(python)
=== END ===
"""


@dataclass
class Draft:
    instruction: str
    edits: list[Edit]
    tests: dict[str, str]
    raw: str = ""
    notes: list[str] = field(default_factory=list)


class ParseError(ValueError):
    pass


def _strip_fence(text: str) -> str:
    m = re.match(r"^\s*```[a-zA-Z]*\n(.*?)\n```\s*$", text, re.S)
    return (m.group(1) if m else text).strip("\n") + "\n"


def parse(raw: str) -> Draft:
    parts = re.split(r"^=== (.+?) ===\s*$", raw, flags=re.M)
    # parts = [preamble, header1, body1, header2, body2, ...]
    instruction = ""
    edits: list[Edit] = []
    tests: dict[str, str] = {}
    for header, body in zip(parts[1::2], parts[2::2]):
        header = header.strip()
        if header == "END":
            break
        if header == "INSTRUCTION":
            instruction = _strip_fence(body).strip() + "\n"
        elif header.startswith("EDIT "):
            fname = header[5:].strip()
            m = re.search(r"^<<<<<<< SEARCH\n(.*?)\n=======\n(.*?)\n?>>>>>>> REPLACE\s*$", body, re.S | re.M)
            if not m:
                raise ParseError(f"EDIT block for {fname} is not in SEARCH/REPLACE format")
            edits.append(Edit(file=fname, search=m.group(1) + "\n", replace=m.group(2) + "\n"))
        elif header.startswith("TEST "):
            fname = header[5:].strip()
            if not re.fullmatch(r"tests/test_kiln_[a-z0-9_]+\.py", fname):
                raise ParseError(f"test file name must look like tests/test_kiln_<name>.py, got {fname}")
            tests[fname] = _strip_fence(body)
    if not instruction.strip():
        raise ParseError("missing INSTRUCTION block")
    if not edits:
        raise ParseError("missing EDIT blocks")
    if not tests:
        raise ParseError("missing TEST blocks")
    for fname, code in tests.items():
        try:
            ast.parse(code)
        except SyntaxError as exc:
            raise ParseError(f"{fname} has a syntax error: {exc}") from None
    return Draft(instruction=instruction, edits=edits, tests=tests, raw=raw)


def _file_with_symbol(root: Path, symbol: str) -> str | None:
    name = symbol.split(".")[-1]
    for path in sorted((root / "src" / "click").glob("*.py")):
        try:
            tree = ast.parse(path.read_text("utf-8"))
        except SyntaxError:
            continue
        for node in tree.body:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef)) and node.name == name:
                return path.name
    return None


def source_context(root: str | Path, idea: Idea) -> str:
    """Full text of the files the model most likely has to edit (area file + files defining the symbols)."""
    root = Path(root)
    names: list[str] = []
    if (root / "src" / "click" / f"{idea.area}.py").is_file():
        names.append(f"{idea.area}.py")
    for sym in idea.symbols:
        f = _file_with_symbol(root, sym)
        if f and f not in names:
            names.append(f)
    blob = " ".join([idea.area, *idea.symbols, idea.behaviour]).lower()
    if any(k in blob for k in ("option", "argument", "parameter", "command", "group", "context")) and "core.py" not in names:
        names.append("core.py")  # Option/Argument/Parameter/Command/Context live here
    if "exceptions.py" not in names:
        names.append("exceptions.py")  # exact wording of click's error messages
    blocks = []
    total = 0
    for name in names:
        text = (root / "src" / "click" / name).read_text("utf-8")
        if total + len(text) > 330_000:
            continue
        total += len(text)
        blocks.append(f"----- BEGIN src/click/{name} -----\n{text}\n----- END src/click/{name} -----")
    return "\n\n".join(blocks)


def file_slug(slug: str) -> str:
    return slug.replace("-", "_")


def draft(
    root: str | Path,
    idea: Idea,
    *,
    feedback: str = "",
    previous: Draft | None = None,
    harden_note: str = "",
    salt: str = "",
) -> Draft:
    rules = "\n".join(f"- {r}" for r in idea.rules) or "(none given)"
    fs = file_slug(idea.slug)
    extra = f"EXTRA REQUIREMENT FOR DIFFICULTY: {harden_note}\n" if harden_note else ""
    prompt = (
        "Repository: pallets/click at release 8.5.1. Relevant source files:\n\n"
        f"{source_context(root, idea)}\n\n"
        "FEATURE IDEA\n"
        f"title: {idea.title}\narea: {idea.area}\ntouches: {', '.join(idea.symbols)}\n"
        f"behaviour: {idea.behaviour}\nrules to cover:\n{rules}\n{extra}\n"
        f"{RULES.replace('{slug}', fs)}\n{FORMAT.replace('{slug}', fs)}"
    )
    if previous is not None and feedback:
        prompt += (
            "\n\nYOUR PREVIOUS ANSWER WAS REJECTED BY AUTOMATIC CHECKS. Here it was:\n"
            f"{previous.raw}\n\nCHECK RESULTS TO FIX:\n{feedback}\n\n"
            "Return a COMPLETE new answer in the same tagged format (all blocks again), fixing every problem."
        )
    raw = llm.generate(
        prompt, system=SYSTEM, temperature=0.3, salt=salt, label=f"author:{idea.slug}", thinking="high"
    )
    try:
        return parse(raw)
    except ParseError as exc:
        exc.raw = raw  # type: ignore[attr-defined]  (so the caller can show it back to the model)
        raise
