"""Developer tool: run pre-written drafts through every Kiln gate WITHOUT any model call.

usage: python tools/check_drafts.py [slug ...]      (default: every folder in drafts/)
Uses the click clone in ../work/click, the commit in BASE_COMMIT and the newest upstream click for novelty.
"""
import json
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from kiln import drafts, gates, pipeline, repo  # noqa: E402

clone = ROOT.parent / "work" / "click"
commit = (ROOT / "BASE_COMMIT").read_text().strip()
wanted = set(sys.argv[1:])

base = pathlib.Path(tempfile.mkdtemp(prefix="kiln-check-"))
repo.export_commit(clone, commit, base)
upstream, info = pipeline.prepare_upstream(clone, None, print)
base_pass = gates.base_suite(base)
print(f"{len(base_pass)} stable existing tests")

ok_all = True
for idea, draft, prov in drafts.load(ROOT / "drafts"):
    if wanted and idea.slug not in wanted:
        continue
    print(f"\n=== {idea.slug}")
    res = gates.evaluate(base, draft, idea.slug, base_pass, upstream, final=True, log=print)
    if res.ok:
        m = res.data["mutation"]
        print(f"PASS  feature={len(res.f2p)} guards={len(res.guards)} added_lines={res.data['patch']['added_lines']} "
              f"mutation={m['killed']}/{m['killed'] + m['survived']} ({m['score']:.0%}) "
              f"novelty={res.data.get('novelty')} touched={res.touched}")
        for mu in m["mutants"]:
            if mu["status"] == "survived":
                print("   survived:", mu["file"], mu["line"], mu["detail"])
    else:
        ok_all = False
        print("FAIL ", res.feedback[:4500])
sys.exit(0 if ok_all else 1)
