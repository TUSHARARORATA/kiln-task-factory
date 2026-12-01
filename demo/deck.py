"""Builds the solution deck (PDF) from REAL project data. (The main demo video is built by demo/build_video.py;
the slide-video option below is the older, simpler version and is no longer the submitted video.)

Everything shown on the slides comes from files in this repo:
  evidence/SUMMARY.json            per-task numbers (tests, mutation, student solve rate, difficulty)
  evidence/pipeline-run.log        the real log of the pipeline run
  evidence/harbor/<task>/*.txt     rewards of the official Harbor nop / oracle runs (from GitHub Actions)

usage:  python demo/deck.py [deck] [slidevideo]     (default: deck only)
needs:  Google Chrome (headless screenshots / PDF), ffmpeg, macOS `say`.
"""
import html
import json
import pathlib
import re
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "demo" / "out"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
VOICE = "Samantha"

S = json.loads((ROOT / "evidence" / "SUMMARY.json").read_text())
TASKS = S["tasks"]
short = lambda n: n.replace("click-", "").replace("-001", "")  # noqa: E731


def harbor_reward(task: str, mode: str) -> str:
    p = ROOT / "evidence" / "harbor" / task / f"{mode}-reward.txt"
    return f"{float(p.read_text().strip()):.1f}" if p.exists() else "?"


CSS = """
*{box-sizing:border-box;margin:0;padding:0}
body{width:1920px;height:1080px;background:#0f1419;color:#e6edf3;font-family:-apple-system,'SF Pro Display','Helvetica Neue',Arial,sans-serif;
 padding:70px 90px;position:relative;overflow:hidden}
h1{font-size:92px;letter-spacing:-2px;line-height:1.05}
h2{font-size:58px;margin-bottom:34px;letter-spacing:-1px}
.sub{font-size:36px;color:#9fb0c3;margin-top:26px;line-height:1.35}
.accent{color:#ff8a3d}.good{color:#3fb950}.bad{color:#f85149}.dim{color:#7d8b99}
.tag{position:absolute;right:90px;top:70px;font-size:26px;color:#7d8b99}
.foot{position:absolute;left:90px;bottom:44px;font-size:24px;color:#6b7785}
table{border-collapse:collapse;width:100%;font-size:30px}
th{text-align:left;color:#9fb0c3;font-weight:600;padding:12px 16px;border-bottom:2px solid #2b3540}
td{padding:14px 16px;border-bottom:1px solid #222b34}
code,.mono{font-family:Menlo,'SF Mono',monospace}
.term{background:#0a0d11;border:1px solid #2b3540;border-radius:14px;padding:26px 32px;font-family:Menlo,monospace;font-size:25px;
 line-height:1.42;white-space:pre-wrap;color:#c9d4df;height:830px;overflow:hidden}
.box{display:inline-block;border:2px solid #3b4a59;border-radius:14px;padding:22px 26px;font-size:30px;background:#141b22;text-align:center}
.arrow{display:inline-block;font-size:44px;color:#ff8a3d;margin:0 12px;vertical-align:middle}
.grid{display:grid;gap:22px}
.card{background:#141b22;border:1px solid #2b3540;border-radius:16px;padding:26px 30px;font-size:30px;line-height:1.35}
.bar{height:34px;border-radius:8px;background:#ff8a3d}
.pill{display:inline-block;padding:4px 16px;border-radius:99px;font-size:26px;background:#1d2833}
"""


def page(body: str, tag: str = "") -> str:
    return f"<!doctype html><meta charset=utf-8><style>{CSS}</style><body>{body}" \
           f"<div class=tag>{tag}</div><div class=foot>Kiln · Innodata AI Hackathon 2026 · Track 1</div></body>"


def term(lines: list[str]) -> str:
    out = []
    for ln in lines:
        e = html.escape(ln)
        e = re.sub(r"(SHIPPED[^\n]*)", r"<span class=good>\1</span>", e)
        e = re.sub(r"(student attempt \d: reward=[0-9.]+)", r"<span class=accent>\1</span>", e)
        e = re.sub(r"(all gates passed[^\n]*)", r"<span class=good>\1</span>", e)
        out.append(e)
    return "<div class=term>" + "\n".join(out) + "</div>"


def log_frames() -> list[list[str]]:
    """Pick real lines from the pipeline log and reveal them progressively."""
    raw = (ROOT / "evidence" / "pipeline-run.log").read_text().splitlines()
    keep = [ln for ln in raw if ln.startswith(("[kiln]", "      mutation", "      repeat", "      all gates",
                                                  "      student attempt"))]
    short_src = lambda ln: (ln.replace("(Claude (Anthropic), written interactively in the Cursor IDE)", "(Claude draft)")  # noqa: E731
                            .replace("source=Claude (Anthropic), written interactively in the Cursor IDE (2026-12-01)",
                                     "source=Claude draft"))
    keep = [short_src(ln)[:150] for ln in keep if "SHIPPED" in ln or "student attempt" in ln or "checking pre-written" in ln
            or "regression set" in ln or "novelty reference" in ln or "mutation testing" in ln
            or "repeat runs" in ln or "all gates passed" in ln][:60]
    keep = [re.sub(r", verified by Kiln gates", "", ln) for ln in keep]
    # show at most ~26 lines at a time (scrolling window)
    frames = []
    for end in (10, 22, 34, 46, len(keep)):
        window = keep[:end][-21:]
        frames.append(window)
    return frames


def slides() -> list[dict]:
    tr = lambda t: harbor_reward(t["name"], "nop")  # noqa: E731
    rows_h = "".join(
        f"<tr><td class=mono>{short(t['name'])}</td><td class='good mono'>{harbor_reward(t['name'], 'nop')}</td>"
        f"<td class='good mono'>{harbor_reward(t['name'], 'oracle')}</td></tr>" for t in TASKS)
    rows_m = "".join(
        f"<tr><td class=mono>{short(t['name'])}</td><td>{t['f2p']} + {t['guards']}</td>"
        f"<td>{t['killed']} ({t['mutation']:.0%})</td><td class=good>0 / {t['f2p']}</td></tr>" for t in TASKS)
    bars = "".join(
        f"<div style='display:flex;align-items:center;gap:26px;margin:18px 0'><div class=mono style='width:520px;font-size:30px'>"
        f"{short(t['name'])}</div><div class=bar style='width:{int(float(t['solve_rate'].split('/')[0]) / 3 * 760) + 14}px'></div>"
        f"<div style='font-size:34px'>{t['solve_rate']} <span class='pill'>{t['difficulty']}</span></div></div>"
        for t in sorted(TASKS, key=lambda x: -float(x['solve_rate'].split('/')[0])))
    n_tests = S["regression_tests"]
    return [
        dict(name="title", frames=[page(
            "<h1>Kiln</h1><div class=sub style='font-size:52px;color:#e6edf3'>A task factory for AI coding agents</div>"
            "<div class=sub>Reads a real open-source repository and produces <span class=accent>verified feature-development tasks</span> "
            "in the Harbor 0.25 format.<br><br>Target: <b>pallets/click 8.5.1</b> &nbsp;·&nbsp; "
            "base commit <span class=mono>cf19179e8e2f</span></div>")],
            say="This is Kiln, a task factory for AI coding agents, built for Track 1 of the Innodata hackathon. "
                "Kiln reads a real open source repository, here pallets click at version eight point five point one, "
                "and produces new feature tasks in the Harbor format."),
        dict(name="idea", frames=[page(
            "<h2>Models propose. <span class=accent>Code decides.</span></h2>"
            "<div style='margin-top:40px;line-height:2.4'>"
            "<span class=box>Draft<br><span class=dim style='font-size:24px'>instruction + solution + tests</span></span><span class=arrow>→</span>"
            "<span class=box>10 automatic gates</span><span class=arrow>→</span>"
            "<span class=box>Student model<br><span class=dim style='font-size:24px'>solves it 3 times</span></span><span class=arrow>→</span>"
            "<span class=box>Harbor package<br><span class=dim style='font-size:24px'>+ evidence</span></span></div>"
            "<div class=sub style='margin-top:60px'>Whoever or whatever writes the draft, <b>only tasks that pass every check ship</b>. "
            "Each shipped task carries its own evidence: gate results, mutation report, solve rate.</div>",
            "the idea")],
            say="The key idea is simple. Models, or people, can propose a task, but only deterministic code decides whether it ships. "
                "Every task goes through the same pipeline. A draft with an instruction, a reference solution and tests. "
                "Then ten automatic gates. Then difficulty calibration with a small student model. And finally packaging, with evidence."),
        dict(name="gates", frames=[page(
            "<h2>The gates</h2><div class=grid style='grid-template-columns:1fr 1fr;font-size:30px'>"
            "<div class=card><b class=accent>nop</b> · new tests <b>fail</b> on the original code; guard tests pass</div>"
            "<div class=card><b class=accent>oracle</b> · reference solution passes <b>everything</b></div>"
            f"<div class=card><b class=accent>regression</b> · all {n_tests:,} existing click tests still pass</div>"
            "<div class=card><b class=accent>novelty</b> · feature tests fail on the <b>newest upstream</b> click</div>"
            "<div class=card><b class=accent>spec</b> · instruction names every new identifier, does not leak the patch</div>"
            "<div class=card><b class=accent>mutation</b> · bugs planted in the solution; tests must catch &ge; 60%</div>"
            "<div class=card><b class=accent>repeat</b> · 3 identical runs, no flaky tests</div>"
            "<div class=card><b class=accent>diversity</b> · tasks touch different code, different wording</div></div>",
            "validation")],
            say=f"These are the gates. The no-op gate proves the new tests fail on the original code. The oracle gate proves the reference solution passes everything. "
                f"The regression gate runs all {n_tests} existing click tests. The novelty gate checks that the feature does not already exist in the newest upstream click. "
                "The spec gate checks that the instruction names every new identifier and does not leak the patch. "
                "Mutation testing plants bugs in the solution and requires the tests to catch at least sixty percent. "
                "And three repeat runs must give identical results."),
        dict(name="log", frames=[page(term(f)) for f in log_frames()],
             say="Here is the real run log. Kiln checks each draft, runs mutation testing and the repeat runs, "
                 "then asks the student model, Gemini three point five flash lite, to attempt the task three times. "
                 "Some attempts pass every feature test, others only a few, and that spread is exactly what we want to measure. "
                 "The solve rate is stored in the task file."),
        dict(name="harbor", frames=[page(
            "<h2>Official Harbor checks, clean GitHub runner</h2>"
            "<table><tr><th>task</th><th>nop reward (expect 0.0)</th><th>oracle reward (expect 1.0)</th></tr>" + rows_h + "</table>"
            "<div class=sub>Run for every task by the <span class=mono>validate-tasks</span> workflow on every push, "
            "Docker, Harbor 0.25.</div>", "validation")],
            say="The official Harbor checks run on a clean GitHub runner for every task. "
                "No-op gives zero point zero, and oracle gives one point zero, for all five tasks."),
        dict(name="evidence", frames=[page(
            "<h2>Do the tests really test the feature?</h2>"
            "<table><tr><th>task</th><th>tests (feature + guard)</th><th>mutants killed</th><th>feature tests passing on newest upstream</th></tr>"
            + rows_m + "</table><div class=sub>Mutation testing plants bugs in <b>only the changed lines</b> of the reference solution.</div>",
            "evidence")],
            say="Mutation scores are between ninety seven and one hundred percent. "
                "And on the newest upstream click, none of the feature tests pass, so these are genuinely new features."),
        dict(name="difficulty", frames=[page(
            "<h2>Difficulty is measured, not guessed</h2>" + bars +
            "<div class=sub style='margin-top:36px'>Share of attempts by <span class=mono>gemini-3.5-flash-lite</span> that fully solve the task "
            "(3 attempts each). Stored in every <span class=mono>task.toml</span>.</div>", "calibration")],
            say="Difficulty is measured, not guessed. One task is solved three out of three, three tasks two out of three, "
                "and the prompt max attempts task zero out of three. Valid is not the same as hard, so Kiln stores the measured number in each task."),
        dict(name="honesty", frames=[page(
            "<h2>Full disclosure and reproducibility</h2><div class=grid style='font-size:31px'>"
            "<div class=card><b class=accent>Who wrote the five drafts:</b> Claude (Anthropic) in the Cursor IDE, because the free Gemini quota "
            "(20 requests a day) ran out. They went through <b>exactly the same gates</b>; provenance is stored next to every draft.</div>"
            "<div class=card><b class=accent>Automatic path exists:</b> idea proposal and authoring with Gemini, repair loop, and hardening are in the same pipeline.</div>"
            "<div class=card><b class=accent>Replayable:</b> every model answer is cached. A CI job regenerates all five tasks offline "
            "and compares them with the committed ones.</div></div>", "honesty")],
            say="Full disclosure. The five shipped drafts were written by Claude in the Cursor editor, because the free Gemini quota ran out. "
                "They went through exactly the same gates, and their provenance is stored next to each draft. "
                "The automatic Gemini authoring path is implemented in the same pipeline. "
                "And everything is replayable offline from cached model answers. A job in GitHub Actions regenerates the tasks and compares them with the committed ones."),
        dict(name="close", frames=[page(
            "<h1 style='font-size:72px'>github.com/TUSHARARORATA/<br>kiln-task-factory</h1>"
            "<div class=sub>Technical document: <span class=mono>docs/TECHNICAL.md</span><br>Evidence: "
            "<span class=mono>evidence/</span> · Tasks: <span class=mono>tasks/</span></div>")],
            say="The repository, the technical document, and all the evidence are on GitHub, under TUSHARARORATA slash kiln task factory. Thank you."),
    ]


def chrome_png(html_path: pathlib.Path, png: pathlib.Path) -> None:
    subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--screenshot={png}",
                    "--window-size=1920,1080", "--force-device-scale-factor=1", f"file://{html_path}"],
                   check=True, capture_output=True, timeout=120)


def audio_seconds(path: pathlib.Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True, check=True)
    return float(r.stdout.strip())


def build_video() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    clips = []
    for i, sl in enumerate(slides()):
        aiff = OUT / f"{i:02d}.aiff"
        wav = OUT / f"{i:02d}.m4a"
        subprocess.run(["say", "-v", VOICE, "-r", "170", "-o", str(aiff), sl["say"]], check=True)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(aiff), "-c:a", "aac", "-b:a", "128k", str(wav)], check=True)
        dur = audio_seconds(wav) + 0.6
        frames = []
        for j, doc in enumerate(sl["frames"]):
            h = OUT / f"{i:02d}_{j}.html"
            h.write_text(doc, "utf-8")
            png = OUT / f"{i:02d}_{j}.png"
            chrome_png(h, png)
            frames.append(png)
        lst = OUT / f"{i:02d}.txt"
        per = dur / len(frames)
        lst.write_text("".join(f"file '{p}'\nduration {per:.3f}\n" for p in frames) + f"file '{frames[-1]}'\n")
        clip = OUT / f"{i:02d}.mp4"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(wav),
                        "-vf", "format=yuv420p,fps=25", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                        "-c:a", "aac", "-b:a", "128k", "-t", f"{dur:.3f}", str(clip)], check=True)
        clips.append(clip)
        print(f"slide {i} ({sl['name']}): {dur:.1f}s")
    cat = OUT / "all.txt"
    cat.write_text("".join(f"file '{c}'\n" for c in clips))
    final = ROOT / "demo" / "out" / "slides-video.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(cat), "-c", "copy", str(final)], check=True)
    print("video:", final, f"{audio_seconds(final):.0f}s", f"{final.stat().st_size / 1e6:.1f} MB")


def build_deck() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    pages = []
    for sl in slides():
        doc = sl["frames"][-1]
        body = re.search(r"<body>(.*)</body>", doc, re.S).group(1)
        pages.append(f"<section>{body}</section>")
    deck = (f"<!doctype html><meta charset=utf-8><style>{CSS}"
            "@page{size:1920px 1080px;margin:0}section{width:1920px;height:1080px;position:relative;overflow:hidden;"
            "page-break-after:always;background:#0f1419;padding:70px 90px}body{width:auto;height:auto;padding:0}"
            ".term{height:830px}</style><body>" + "".join(pages) + "</body>")
    h = OUT / "deck.html"
    h.write_text(deck, "utf-8")
    pdf = ROOT / "docs" / "Kiln-solution-deck.pdf"
    subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", f"--print-to-pdf={pdf}",
                    f"file://{h}"], check=True, capture_output=True, timeout=180)
    print("deck:", pdf, f"{pdf.stat().st_size / 1e6:.2f} MB")


if __name__ == "__main__":
    what = set(sys.argv[1:]) or {"deck"}
    if "deck" in what:
        build_deck()
    if "slidevideo" in what:
        build_video()
