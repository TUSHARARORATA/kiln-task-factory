"""Mutation testing: prove that a task's tests notice broken implementations.

We plant small bugs ("mutants") ONLY on the lines the reference solution added or changed, run the
task's own tests against each mutant, and count how many mutants the tests catch ("kill").
No model is involved: mutants come from Python's ast module, chosen with a fixed seed.
"""
from __future__ import annotations

import ast
import copy
import random
from dataclasses import dataclass, field
from pathlib import Path

from .repo import run_pytest, temp_copy, discard

SWAPS = {
    ast.Lt: ast.LtE, ast.LtE: ast.Lt, ast.Gt: ast.GtE, ast.GtE: ast.Gt,
    ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.Is: ast.IsNot, ast.IsNot: ast.Is,
    ast.In: ast.NotIn, ast.NotIn: ast.In,
}
ARITH = {ast.Add: ast.Sub, ast.Sub: ast.Add, ast.Mult: ast.FloorDiv, ast.FloorDiv: ast.Mult}


@dataclass
class Mutant:
    file: str
    line: int
    kind: str
    detail: str
    index: int  # position of the node in ast.walk order
    status: str = "pending"  # killed | survived | invalid


@dataclass
class MutationReport:
    killed: int = 0
    survived: int = 0
    invalid: int = 0
    mutants: list[Mutant] = field(default_factory=list)

    @property
    def valid(self) -> int:
        return self.killed + self.survived

    @property
    def score(self) -> float:
        return self.killed / self.valid if self.valid else 0.0

    def to_dict(self) -> dict:
        return {
            "killed": self.killed,
            "survived": self.survived,
            "invalid_mutants": self.invalid,
            "score": round(self.score, 3),
            "mutants": [m.__dict__ for m in self.mutants],
        }


def _sites(tree: ast.AST, lines: set[int], fname: str) -> list[Mutant]:
    out: list[Mutant] = []
    for idx, node in enumerate(ast.walk(tree)):
        ln = getattr(node, "lineno", None)
        if ln is None or ln not in lines:
            continue
        if isinstance(node, ast.Compare):
            for i, op in enumerate(node.ops):
                if type(op) in SWAPS:
                    out.append(Mutant(fname, ln, "compare", f"{type(op).__name__}->{SWAPS[type(op)].__name__} (op {i})", idx))
        elif isinstance(node, ast.BoolOp):
            out.append(Mutant(fname, ln, "boolop", "and<->or", idx))
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            out.append(Mutant(fname, ln, "not", "remove 'not'", idx))
        elif isinstance(node, ast.Constant):
            if isinstance(node.value, bool):
                out.append(Mutant(fname, ln, "constant", f"{node.value}->{not node.value}", idx))
            elif isinstance(node.value, int):
                out.append(Mutant(fname, ln, "constant", f"{node.value}->{node.value + 1}", idx))
        elif isinstance(node, ast.BinOp) and type(node.op) in ARITH:
            out.append(Mutant(fname, ln, "arith", f"{type(node.op).__name__}->{ARITH[type(node.op)].__name__}", idx))
        elif isinstance(node, ast.Return) and node.value is not None and not (
            isinstance(node.value, ast.Constant) and node.value.value is None
        ):
            out.append(Mutant(fname, ln, "return", "return None", idx))
        elif isinstance(node, ast.If):
            out.append(Mutant(fname, ln, "if", "negate condition", idx))
        elif isinstance(node, (ast.Raise, ast.Assign, ast.AugAssign)):
            out.append(Mutant(fname, ln, "delete", f"remove {type(node).__name__} statement", idx))
        elif (
            isinstance(node, ast.Expr)
            and not isinstance(node.value, ast.Constant)
        ):
            out.append(Mutant(fname, ln, "delete", "remove expression statement", idx))
    return out


def _replace_stmt(tree: ast.AST, target: ast.AST) -> bool:
    for parent in ast.walk(tree):
        for fld in ("body", "orelse", "finalbody"):
            seq = getattr(parent, fld, None)
            if isinstance(seq, list) and target in seq:
                pos = seq.index(target)
                seq[pos] = ast.copy_location(ast.Pass(), target)
                return True
    return False


def _apply(tree: ast.AST, m: Mutant) -> ast.AST | None:
    tree = copy.deepcopy(tree)
    node = list(ast.walk(tree))[m.index]
    if m.kind == "compare":
        i = int(m.detail.rsplit("op ", 1)[1].rstrip(")"))
        node.ops[i] = SWAPS[type(node.ops[i])]()
    elif m.kind == "boolop":
        node.op = ast.Or() if isinstance(node.op, ast.And) else ast.And()
    elif m.kind == "not":
        # replace the UnaryOp by its operand: mutate in place by copying fields
        operand = node.operand
        node.__class__ = operand.__class__
        node.__dict__.clear()
        node.__dict__.update(operand.__dict__)
    elif m.kind == "constant":
        node.value = (not node.value) if isinstance(node.value, bool) else node.value + 1
    elif m.kind == "arith":
        node.op = ARITH[type(node.op)]()
    elif m.kind == "return":
        node.value = ast.Constant(value=None)
    elif m.kind == "if":
        node.test = ast.UnaryOp(op=ast.Not(), operand=node.test)
    elif m.kind == "delete":
        if not _replace_stmt(tree, node):
            return None
    ast.fix_missing_locations(tree)
    return tree


def run_mutation(
    patched_root: str | Path,
    changed: dict[str, set[int]],
    test_files: list[str],
    *,
    seed: str,
    max_mutants: int = 30,
) -> MutationReport:
    """`patched_root` = click with the reference solution and the task's tests in place."""
    report = MutationReport()
    work = temp_copy(patched_root)
    try:
        # Sanity: unparsing a file must not change test results (otherwise mutants would be meaningless).
        candidates: list[Mutant] = []
        trees: dict[str, ast.AST] = {}
        originals: dict[str, str] = {}
        for rel, lines in changed.items():
            if not rel.startswith("src/click/") or not rel.endswith(".py"):
                continue
            text = (work / rel).read_text("utf-8")
            originals[rel] = text
            trees[rel] = ast.parse(text)
            candidates += _sites(trees[rel], lines, rel)
        rng = random.Random(seed)
        rng.shuffle(candidates)
        # Keep a spread of kinds: round-robin by kind, then truncate.
        by_kind: dict[str, list[Mutant]] = {}
        for c in candidates:
            by_kind.setdefault(c.kind, []).append(c)
        chosen: list[Mutant] = []
        while len(chosen) < max_mutants and any(by_kind.values()):
            for kind in sorted(by_kind):
                if by_kind[kind] and len(chosen) < max_mutants:
                    chosen.append(by_kind[kind].pop())
        chosen.sort(key=lambda m: (m.file, m.line, m.index))

        for rel, text in originals.items():
            (work / rel).write_text(ast.unparse(trees[rel]) + "\n", "utf-8")
        base = run_pytest(work, test_files, timeout=300)
        for rel, text in originals.items():
            (work / rel).write_text(text, "utf-8")
        if base.exit_code != 0:
            report.mutants = []
            report.invalid = -1  # signals "baseline unparse run failed"
            return report

        for m in chosen:
            tree = _apply(trees[m.file], m)
            if tree is None:
                m.status = "invalid"
                report.invalid += 1
                report.mutants.append(m)
                continue
            try:
                (work / m.file).write_text(ast.unparse(tree) + "\n", "utf-8")
                res = run_pytest(work, test_files, timeout=120)
            finally:
                (work / m.file).write_text(originals[m.file], "utf-8")
            if res.exit_code == 0:
                m.status = "survived"
                report.survived += 1
            elif res.exit_code in (1, 124):
                m.status = "killed"
                report.killed += 1
            else:
                m.status = "invalid"
                report.invalid += 1
            report.mutants.append(m)
        return report
    finally:
        discard(work)
