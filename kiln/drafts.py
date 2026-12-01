"""Pre-written drafts: an alternative source of task drafts for the factory.

A draft is the same thing the Gemini author produces (instruction + reference edits + tests, in the tagged
format of kiln/author.py). The factory treats it exactly like a model answer: it goes through every gate
(nop, oracle, regression, novelty, spec, mutation, repeat runs) and the student calibration. The ONLY
difference is provenance, which is recorded in provenance.json and copied into task.toml and the evidence.

drafts/<slug>/draft.md          tagged blocks: INSTRUCTION, EDIT ..., TEST ...
drafts/<slug>/provenance.json   {"author": "...", "date": "...", "note": "...",
                                 "idea": {"slug", "title", "area", "symbols", "behaviour", "rules"}}
"""
from __future__ import annotations

import json
from pathlib import Path

from . import author
from .ideas import Idea


def load(drafts_dir: Path) -> list[tuple[Idea, author.Draft, dict]]:
    out = []
    if not drafts_dir.is_dir():
        return out
    for d in sorted(p for p in drafts_dir.iterdir() if (p / "draft.md").is_file()):
        prov = json.loads((d / "provenance.json").read_text("utf-8"))
        idea = Idea(**prov["idea"])
        draft = author.parse((d / "draft.md").read_text("utf-8"))
        out.append((idea, draft, {k: v for k, v in prov.items() if k != "idea"}))
    return out
