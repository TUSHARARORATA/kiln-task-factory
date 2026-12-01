"""Developer tool: re-run the gates offline on a cached model answer and print why it was rejected.

usage: python tools/explain_draft.py <idea-slug> [n]   (n = which cached answer for that idea, default 0)
"""
import json
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from kiln import author, gates, repo  # noqa: E402

cache = ROOT / "cache" / "llm"
slug = sys.argv[1]
n = int(sys.argv[2]) if len(sys.argv) > 2 else 0
hits = [
    json.loads(f.read_text())
    for f in sorted(cache.glob("*.json"), key=lambda p: p.stat().st_mtime)
    if json.loads(f.read_text())["label"] == f"author:{slug}"
]
print(len(hits), "cached author answers for", slug)
entry = hits[n]
print("served by", entry["served_by"])
if len(sys.argv) > 3 and sys.argv[3] == "raw":
    print(entry["text"][:6000])
    sys.exit(0)
draft = author.parse(entry["text"])
base = pathlib.Path(tempfile.mkdtemp())
repo.export_commit(ROOT.parent / "work" / "click", (ROOT / "BASE_COMMIT").read_text().strip(), base)
result = gates.evaluate(base, draft, slug, [], None, final=False)
print("failed gate:", result.failed_gate or "none (passed)")
print(result.feedback[:4000])
