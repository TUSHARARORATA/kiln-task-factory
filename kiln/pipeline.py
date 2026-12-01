"""The factory loop.

ideas -> (author -> gates -> repair)* -> diversity -> calibrate -> (harden once if too easy) -> package
Stops when `count` distinct tasks have shipped. Every rejected attempt is logged as evidence.
"""
from __future__ import annotations

import difflib
import json
import re
import subprocess
import tempfile
import time
from pathlib import Path

from . import author, calibrate, gates, ideas, llm, package, repo
from . import drafts as drafts_mod

HARDEN_NOTE = (
    "A weaker model solved the previous version of this task every time, so it is too easy. Make the feature "
    "meaningfully harder to get exactly right: add 2-3 additional non-obvious rules (for example interactions with "
    "existing options, defaults, environment or edge cases) and cover each of them in the tests. The INSTRUCTION must "
    "still state every rule explicitly and unambiguously."
)


def _say(msg: str) -> None:
    print(msg, flush=True)


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z_]{4,}", text.lower()))


def _distinct(accepted: list[dict], touched: list[str], instruction: str) -> str:
    """Task-level diversity gate: different code locations AND clearly different wording of the requirement."""
    for a in accepted:
        shared = set(a["touched"]) & set(touched)
        if shared:
            return f"touches the same code as task {a['name']}: {sorted(shared)[:3]}"
        wa, wb = _words(a["instruction"]), _words(instruction)
        jac = len(wa & wb) / max(1, len(wa | wb))
        ratio = difflib.SequenceMatcher(None, a["instruction"], instruction).quick_ratio()
        if jac > 0.5 and ratio > 0.8:
            return f"requirement text is too similar to task {a['name']} (jaccard {jac:.2f})"
    return ""


def prepare_upstream(clone: Path, pinned: str | None, log) -> tuple[Path | None, dict]:
    """Export the newest upstream click (or a pinned commit) for the novelty gate."""
    try:
        if pinned:
            sha = pinned
            repo.git("cat-file", "-e", f"{sha}^{{commit}}", cwd=clone)
        else:
            repo.git("fetch", "--quiet", "origin", "main", cwd=clone)
            sha = repo.git("rev-parse", "FETCH_HEAD", cwd=clone).strip()
        dest = Path(tempfile.mkdtemp(prefix="kiln-upstream-"))
        repo.export_commit(clone, sha, dest)
        log(f"[kiln] novelty reference: upstream click commit {sha[:12]}")
        return dest, {"commit": sha}
    except Exception as exc:  # noqa: BLE001 - novelty is skipped (and reported) when offline
        log(f"[kiln] WARNING: upstream not available, novelty gate skipped ({str(exc)[:120]})")
        return None, {"commit": None, "skipped": str(exc)[:200]}


def produce(
    base_dir: Path, idea: ideas.Idea, base_pass: list[str], upstream: Path | None, *,
    max_repair: int, harden_note: str, log, history: list[dict],
):
    """Author + gate one idea with up to `max_repair` repair rounds. Returns (draft, GateResult) or (None, last)."""
    previous = None
    feedback = ""
    last = gates.GateResult()
    tag = "hardened" if harden_note else "first"
    for round_no in range(max_repair + 1):
        salt = f"{tag}:r{round_no}"
        log(f"    [{tag}] author round {round_no} ...")
        try:
            d = author.draft(base_dir, idea, feedback=feedback, previous=previous, harden_note=harden_note, salt=salt)
        except author.ParseError as exc:
            msg = f"[G0-format] {exc}"
            history.append({"mode": tag, "round": round_no, "failed_gate": "G0-format", "feedback": msg})
            log(f"      rejected: {msg[:160]}")
            previous = author.Draft("", [], {}, raw=getattr(exc, "raw", ""))
            feedback = msg
            continue
        res = gates.evaluate(base_dir, d, idea.slug, base_pass, upstream, final=True, log=log)
        history.append({"mode": tag, "round": round_no, "failed_gate": res.failed_gate or None,
                        "feedback": res.feedback[:1500] if not res.ok else "all gates passed"})
        if res.ok:
            log("      all gates passed")
            return d, res
        errs = [l.strip() for l in res.feedback.splitlines() if l.strip().startswith("E ")][:2]
        log(f"      rejected: {res.feedback.splitlines()[0][:110]} {' | '.join(errs)[:200]}")
        previous, feedback, last = d, res.feedback, res
    return None, last


def run(
    clone: Path, base_commit: str, tasks_dir: Path, evidence_dir: Path, *,
    count: int = 5, max_repair: int = 3, harden: bool = True, upstream_commit: str | None = None,
    drafts_dir: Path | None = None, log=_say,
) -> dict:
    t0 = time.time()
    if not re.fullmatch(r"[0-9a-f]{40}", base_commit):
        raise SystemExit("base commit must be the full 40-character hash")
    base_dir = Path(tempfile.mkdtemp(prefix="kiln-base-"))
    repo.export_commit(clone, base_commit, base_dir)
    log(f"[kiln] base commit {base_commit} exported")
    upstream, up_info = prepare_upstream(clone, upstream_commit, log)

    log("[kiln] running click's own test suite twice to find tests that always pass at the base commit ...")
    base_pass = gates.base_suite(base_dir)
    log(f"[kiln] {len(base_pass)} stable existing tests (regression set)")
    if len(base_pass) < 100:
        raise SystemExit(
            f"[kiln] ERROR: only {len(base_pass)} existing tests pass at the base commit, so the regression gate "
            "would be meaningless. The repository's own suite must run first. For click this usually means the "
            "package is not installed (one test reads its installed version): run `pip install -e <repo> pytest`."
        )

    accepted: list[dict] = []
    rejected: list[dict] = []
    all_ideas: list[ideas.Idea] = []
    tried: set[str] = set()
    tasks_dir.mkdir(parents=True, exist_ok=True)
    evidence_dir.mkdir(parents=True, exist_ok=True)

    def ship(idea, d, res, cal, history, *, hardened, easy_cal, source):
        """Write the validated task package and its evidence folder; record it as accepted."""
        name = f"click-{idea.slug}-001"
        m = res.data["mutation"]
        meta = {
            "generated_by": "kiln pipeline (all tasks pass the same automatic gates)",
            "draft_source": source,
            "student_model": llm.SOLVER_MODEL,
            "variation_group": f"pallets/click:{idea.area}",
            "difficulty": cal["difficulty"],
            "student_solve_rate": cal["solve_rate"],
            "mutation_score": m["score"],
            "mutants_killed": m["killed"],
            "mutants_valid": m["killed"] + m["survived"],
            "hardened": hardened,
        }
        package.write_task(
            tasks_dir / name, name=name, commit=base_commit, instruction=d.instruction, patch=res.patch,
            tests=d.tests, f2p=res.f2p, p2p=base_pass + res.guards,
            description=idea.title, keywords=["click", "python", "feature", idea.area], meta=meta,
        )
        ev = evidence_dir / name
        ev.mkdir(parents=True, exist_ok=True)
        (ev / "gates.json").write_text(json.dumps(res.data, indent=1, sort_keys=True) + "\n", "utf-8")
        (ev / "mutation.json").write_text(json.dumps(m, indent=1) + "\n", "utf-8")
        cal_out = {"final": cal, "before_hardening": easy_cal} if easy_cal else cal
        (ev / "calibration.json").write_text(json.dumps(cal_out, indent=1) + "\n", "utf-8")
        (ev / "authoring_history.json").write_text(json.dumps(history, indent=1) + "\n", "utf-8")
        accepted.append({
            "name": name, "idea": idea.to_dict(), "touched": res.touched, "instruction": d.instruction,
            "f2p": len(res.f2p), "guards": len(res.guards), "mutation": m["score"],
            "killed": f"{m['killed']}/{m['killed'] + m['survived']}", "solve_rate": cal["solve_rate"],
            "difficulty": cal["difficulty"], "hardened": hardened, "source": source,
            "patch_lines": res.data["patch"]["added_lines"], "authoring_rounds": len(history),
        })
        log(f"[kiln] SHIPPED {name}  mutation={m['score']:.0%}  student={cal['solve_rate']}  source={source}")

    quota_hit = ''
    try:
        # ---- Source 1: pre-written drafts (same gates, provenance recorded)
        if drafts_dir is not None:
            for idea, d, prov in drafts_mod.load(drafts_dir):
                if len(accepted) >= count:
                    break
                tried.add(idea.slug)
                source = f"{prov.get('author', 'unknown')} ({prov.get('date', '')}), verified by Kiln gates"
                log(f"[kiln] ({len(accepted) + 1}/{count}) checking pre-written draft '{idea.slug}' ({prov.get('author')})")
                res = gates.evaluate(base_dir, d, idea.slug, base_pass, upstream, final=True, log=log)
                history = [{"mode": "draft", "round": 0, "failed_gate": res.failed_gate or None,
                            "feedback": res.feedback[:1500] if not res.ok else "all gates passed",
                            "provenance": prov}]
                if not res.ok:
                    log(f"      rejected: {res.feedback.splitlines()[0][:200]}")
                    rejected.append({"idea": idea.to_dict(), "reason": res.feedback[:400], "history": history})
                    continue
                why = _distinct(accepted, res.touched, d.instruction)
                if why:
                    log(f"      rejected by diversity gate: {why}")
                    rejected.append({"idea": idea.to_dict(), "reason": f"[diversity] {why}", "history": history})
                    continue
                log("      all gates passed; calibrating with the student model ...")
                cal = calibrate.calibrate(base_dir, d.instruction, d.tests, res.f2p, base_pass, res.patch, idea.slug, log=log)
                ship(idea, d, res, cal, history, hardened=False, easy_cal=None, source=source)

        # ---- Source 2: Gemini proposes ideas and authors drafts, with repair rounds
        proposal_round = 0
        while len(accepted) < count and proposal_round < 4:
            note = ""
            if accepted:
                note = "Cover click areas not used yet by: " + ", ".join(f"{a['idea']['area']}" for a in accepted)
            proposed = ideas.propose(base_dir, count=10, exclude=sorted(tried), note=note, salt=f"round{proposal_round}")
            proposal_round += 1
            all_ideas += proposed
            log(f"[kiln] idea round {proposal_round}: {len(proposed)} candidates proposed")
            while len(accepted) < count:
                pool = ideas.pick_diverse([i for i in proposed if i.slug not in tried], [ideas.Idea(**a["idea"]) for a in accepted])
                if not pool:
                    break
                idea = pool[0]
                tried.add(idea.slug)
                log(f"[kiln] ({len(accepted) + 1}/{count}) trying idea '{idea.slug}' in area '{idea.area}'")
                history: list[dict] = []
                d, res = produce(base_dir, idea, base_pass, upstream, max_repair=max_repair, harden_note="", log=log, history=history)
                if d is None:
                    rejected.append({"idea": idea.to_dict(), "reason": res.feedback[:400] or "authoring failed", "history": history})
                    continue
                why = _distinct(accepted, res.touched, d.instruction)
                if why:
                    log(f"      rejected by diversity gate: {why}")
                    rejected.append({"idea": idea.to_dict(), "reason": f"[diversity] {why}", "history": history})
                    continue
                log("      calibrating with the student model ...")
                cal = calibrate.calibrate(base_dir, d.instruction, d.tests, res.f2p, base_pass, res.patch, idea.slug, log=log)
                easy_cal, hardened = None, False
                if harden and cal["solved"] == 3:
                    log("      student solved 3/3 -> too easy, asking the author for a harder version")
                    d2, res2 = produce(base_dir, idea, base_pass, upstream, max_repair=max_repair,
                                       harden_note=HARDEN_NOTE, log=log, history=history)
                    if d2 is not None and not _distinct(accepted, res2.touched, d2.instruction):
                        cal2 = calibrate.calibrate(base_dir, d2.instruction, d2.tests, res2.f2p, base_pass, res2.patch,
                                                   idea.slug + "-hard", log=log)
                        d, res, easy_cal, cal, hardened = d2, res2, cal, cal2, True
                    else:
                        log("      hardening did not pass the gates; keeping the first version")
                ship(idea, d, res, cal, history, hardened=hardened, easy_cal=easy_cal,
                     source=f"{llm.AUTHOR_MODEL} (Gemini, pipeline-authored)")

    except llm.QuotaExhausted as exc:
        quota_hit = str(exc)[:300]
        log(f'[kiln] STOPPED: {quota_hit}')

    repo.discard(base_dir)
    if upstream:
        repo.discard(upstream)
    summary = {
        "base_commit": base_commit,
        "upstream": up_info,
        "regression_tests": len(base_pass),
        "tasks_shipped": len(accepted),
        "tasks_requested": count,
        "ideas_proposed": len(all_ideas),
        "rejected": rejected,
        "tasks": [{k: v for k, v in a.items() if k != "instruction"} for a in accepted],
        "models": {"author": llm.AUTHOR_MODEL, "student": llm.SOLVER_MODEL},
        "token_usage": llm.usage_summary(),
        "wall_seconds": round(time.time() - t0),
        "stopped_early": quota_hit or None,
    }
    (evidence_dir / "SUMMARY.json").write_text(json.dumps(summary, indent=1) + "\n", "utf-8")
    write_summary_md(evidence_dir, summary)
    return summary


def _authors_text(s: dict) -> str:
    sources = sorted({t["source"] for t in s["tasks"]})
    drafts = [x for x in sources if "verified by Kiln gates" in x]
    model_made = [t for t in s["tasks"] if "verified by Kiln gates" not in t["source"]]
    parts = []
    if drafts:
        parts.append("pre-written drafts (" + "; ".join(d.replace(", verified by Kiln gates", "") for d in drafts) + ")")
    if model_made:
        parts.append(f"{len(model_made)} generated by `{s['models']['author']}`")
    return " + ".join(parts) or "none"


def write_summary_md(evidence_dir: Path, s: dict) -> None:
    lines = [
        "# Kiln run summary",
        "",
        f"- base commit: `{s['base_commit']}` (click 8.5.1)",
        f"- upstream commit used by the novelty gate: `{(s['upstream'].get('commit') or 'skipped')}`",
        f"- existing tests used as regression set: {s['regression_tests']}",
        f"- tasks shipped: **{s['tasks_shipped']} / {s['tasks_requested']}**, ideas proposed: {s['ideas_proposed']}, "
        f"ideas rejected: {len(s['rejected'])}",
        f"- authoring of the shipped tasks: {_authors_text(s)}",
        f"- student (difficulty calibration) model: `{s['models']['student']}`",
        "",
        "| task | area | source | feature tests | guards | mutants killed | student solve rate | difficulty | hardened |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for t in s["tasks"]:
        lines.append(
            f"| `{t['name']}` | {t['idea']['area']} | {t['source']} | {t['f2p']} | {t['guards']} | {t['killed']} "
            f"({t['mutation']:.0%}) | {t['solve_rate']} | {t['difficulty']} | {t['hardened']} |"
        )
    if s["rejected"]:
        lines += ["", "## Rejected ideas (failure cases)", ""]
        for r in s["rejected"]:
            lines.append(f"- `{r['idea']['slug']}`: {r['reason'].splitlines()[0][:200]}")
    lines += ["", "## Token usage (every real API call since the log started, including early failed experiments; see cache/usage.jsonl)", ""]
    for model, u in s["token_usage"].items():
        lines.append(f"- `{model}`: {u['calls']} calls, {u['prompt_tokens']:,} prompt tokens, "
                     f"{u['output_tokens']:,} output tokens, {u['thought_tokens']:,} thinking tokens")
    (evidence_dir / "SUMMARY.md").write_text("\n".join(lines) + "\n", "utf-8")
