"""Step 1 of the factory: look at the repository and propose realistic feature ideas.

The model only *proposes*. Plain code (this module) then keeps the candidates that are
well-formed and different from each other (diversity gate).
"""
from __future__ import annotations

import ast
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import llm

SYSTEM = (
    "You are a senior maintainer of the Python library 'click' (a toolkit for command line interfaces). "
    "You propose realistic, self-contained NEW FEATURES that a user might request in a GitHub issue."
)


@dataclass
class Idea:
    slug: str
    title: str
    area: str                      # source file stem the change mainly lives in, e.g. "types"
    symbols: list[str]             # existing public symbols the change touches
    behaviour: str                 # precise description of the new behaviour
    rules: list[str] = field(default_factory=list)  # edge rules the tests will check

    def to_dict(self) -> dict:
        return self.__dict__.copy()


def repo_digest(root: str | Path) -> str:
    """Compact map of the public API of src/click, built with the ast module (no model involved)."""
    lines: list[str] = []
    for path in sorted((Path(root) / "src" / "click").glob("*.py")):
        tree = ast.parse(path.read_text("utf-8"))
        doc = (ast.get_docstring(tree) or "").splitlines()[:1]
        lines.append(f"## {path.name} (area '{path.stem}') {doc[0] if doc else ''}")
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
                methods = [n.name for n in node.body if isinstance(n, ast.FunctionDef) and not n.name.startswith("__")]
                lines.append(f"class {node.name}: methods {', '.join(methods[:14])}")
            elif isinstance(node, ast.FunctionDef) and not node.name.startswith("_"):
                lines.append(f"def {node.name}({ast.unparse(node.args)[:110]})")
    return "\n".join(lines)


def _json_array(text: str) -> list:
    """Parse the first complete JSON array in the answer (ignores any text before or after it)."""
    decoder = json.JSONDecoder()
    pos = text.find("[")
    while pos >= 0:
        try:
            value, _ = decoder.raw_decode(text[pos:])
            if isinstance(value, list) and value and isinstance(value[0], dict):
                return value
        except ValueError:
            pass
        pos = text.find("[", pos + 1)
    raise ValueError("no JSON array of ideas in model answer")


def propose(root: str | Path, *, count: int, exclude: list[str], note: str = "", salt: str = "") -> list[Idea]:
    digest = repo_digest(root)
    prompt = f"""Below is a map of the public API of click 8.5.1 (generated from the source).

{digest}

Propose {count} DIFFERENT feature ideas. Each must be a NEW user-visible behaviour or a change to existing behaviour
(never a bug fix, refactor, typing change or documentation change), and must satisfy ALL of these rules:
1. Implementable by editing only files under src/click/ with roughly 15-80 changed lines.
2. Testable with pytest and click.testing.CliRunner alone: deterministic, no network, no real terminal, no sleeping,
   no randomness, no real credentials.
3. It must NOT already exist in click (check the map above and your own knowledge of click, including recent versions).
4. Ideas must differ in behaviour AND in the part of click they touch. Spread them over different areas
   (e.g. types, core Option/Argument/Command handling, parameter sources, help formatting, termui prompts/echo,
   shell completion, testing helpers, decorators, exceptions, parser). At most two ideas per area.
5. Each idea has several precise, checkable rules (exact error message wording, defaults, edge cases).
{('6. Extra guidance: ' + note) if note else ''}
Do NOT propose anything similar to these already-used or rejected slugs: {', '.join(exclude) if exclude else '(none)'}.

Answer with ONLY a JSON array (no markdown fences). Each element:
{{"slug": "kebab-case-max-40-chars", "title": "short title", "area": "source file stem such as types",
  "symbols": ["existing public symbols touched, e.g. click.Choice"],
  "behaviour": "3-6 sentences describing exactly what the feature does",
  "rules": ["5-8 short, checkable rules including exact error message wording and edge cases"]}}"""
    items: list = []
    for attempt in range(3):
        text = llm.generate(prompt, system=SYSTEM, temperature=0.9, salt=f"{salt}:a{attempt}", label="ideas")
        try:
            items = _json_array(text)
            break
        except ValueError:
            continue
    if not items:
        raise ValueError("the model did not return a usable list of ideas after 3 tries")
    out: list[Idea] = []
    for item in items:
        slug = re.sub(r"[^a-z0-9-]+", "-", str(item.get("slug", "")).lower()).strip("-")[:40]
        if not slug or not item.get("behaviour"):
            continue
        out.append(
            Idea(
                slug=slug,
                title=str(item.get("title", slug)),
                area=str(item.get("area", "")).replace(".py", ""),
                symbols=[str(s) for s in item.get("symbols", [])],
                behaviour=str(item["behaviour"]),
                rules=[str(r) for r in item.get("rules", [])],
            )
        )
    return out


def _symbol_set(idea: Idea) -> set[str]:
    return {s.lower().replace("click.", "") for s in idea.symbols}


def pick_diverse(candidates: list[Idea], accepted: list[Idea]) -> list[Idea]:
    """Diversity gate on ideas: order candidates so that new areas come first and no symbol is reused.

    A candidate is dropped when it shares a touched symbol with an accepted idea, or when more than
    two accepted ideas already live in its area. Remaining candidates are ordered by how rarely their
    area has been used so far.
    """
    used_symbols = set().union(*[_symbol_set(i) for i in accepted]) if accepted else set()
    area_count: dict[str, int] = {}
    for i in accepted:
        area_count[i.area] = area_count.get(i.area, 0) + 1
    seen: set[str] = {i.slug for i in accepted}
    kept: list[Idea] = []
    for c in candidates:
        if c.slug in seen or (_symbol_set(c) & used_symbols) or area_count.get(c.area, 0) >= 2:
            continue
        seen.add(c.slug)
        kept.append(c)
    kept.sort(key=lambda c: area_count.get(c.area, 0))
    return kept
