"""Command line: python -m kiln run --repo ./click

  run     generate tasks from a local clone of pallets/click (needs GEMINI_API_KEY, or cache/ + KILN_REPLAY=1)
  verify  re-check already generated tasks with the same gates, no model needed
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="kiln")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="generate tasks")
    r.add_argument("--repo", required=True, help="path to a local clone of pallets/click")
    r.add_argument("--base-commit", default=None, help="full 40-char hash (default: contents of BASE_COMMIT)")
    r.add_argument("--count", type=int, default=5)
    r.add_argument("--tasks-dir", default=str(ROOT / "tasks"))
    r.add_argument("--evidence-dir", default=str(ROOT / "evidence"))
    r.add_argument("--max-repair", type=int, default=3)
    r.add_argument("--no-harden", action="store_true")
    r.add_argument("--drafts-dir", default=None, help="folder with pre-written drafts (see kiln/drafts.py)")
    r.add_argument("--upstream-commit", default=None, help="pin the upstream commit used by the novelty gate")

    v = sub.add_parser("verify", help="re-run the gates on existing task packages (no model)")
    v.add_argument("--repo", required=True)
    v.add_argument("--tasks-dir", default=str(ROOT / "tasks"))
    v.add_argument("--upstream-commit", default=None)

    args = p.parse_args(argv)
    if args.cmd == "run":
        from .pipeline import run

        commit = args.base_commit or (ROOT / "BASE_COMMIT").read_text().strip()
        summary = run(
            Path(args.repo), commit, Path(args.tasks_dir), Path(args.evidence_dir),
            count=args.count, max_repair=args.max_repair, harden=not args.no_harden,
            upstream_commit=args.upstream_commit,
            drafts_dir=Path(args.drafts_dir) if args.drafts_dir else None,
        )
        print(json.dumps({k: summary[k] for k in ("tasks_shipped", "tasks_requested", "wall_seconds")}))
        return 0 if summary["tasks_shipped"] >= args.count else 1
    from .verify import verify

    return verify(Path(args.repo), Path(args.tasks_dir), args.upstream_commit)


if __name__ == "__main__":
    sys.exit(main())
