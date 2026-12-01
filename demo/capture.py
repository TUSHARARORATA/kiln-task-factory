"""Record the REAL footage for the Kiln demo video (nothing here is a mock-up).

    python demo/capture.py            # records everything  -> demo/work/cap/<clip>/
    ONLY=gates python demo/capture.py # re-record one clip

Clips
  gates     real terminal session: run the new tests on the original click code (nop), apply the reference
            patch (oracle), then run click's whole existing test suite. Output is captured as it happens.
  pipeline  the real `kiln run` log of the GitHub Actions replay job (evidence/pipeline-run-timed.log),
            replayed with its real timestamps (long waits are shortened).
  repo      the public GitHub repo in a real browser: README, tasks, an instruction.md, the evidence summary.
  actions   the real GitHub Actions run page (green checks).

Browser clips use Chrome's screencast (JPEG frames + timestamps). Terminal clips are stored as a list of
(time, text) events that build_video.py draws as a terminal window.
"""
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parent
OUT = HERE / "work" / "cap"
WORK_CLICK = ROOT.parent / "work" / "click"      # clone of pallets/click used by the pipeline
PY = ROOT.parent / "work" / ".venv" / "bin" / "python"
BASE_COMMIT = "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1"
REPO_URL = "https://github.com/TUSHARARORATA/kiln-task-factory"
RUN_URL = REPO_URL + "/actions/runs/46609918412"
TASK = "click-int-range-step-001"
ONLY = set(filter(None, os.getenv("ONLY", "").split(",")))


def want(c):
    return not ONLY or c in ONLY


# ------------------------------------------------------------------ terminal clips
class Term:
    """Collects (virtual time, text) events. Typing is simulated at human speed; command output keeps its
    real arrival order and (shortened) real gaps."""

    def __init__(self, title):
        self.title, self.t, self.events, self.markers = title, 0.0, [], {}

    def emit(self, text, dt=0.0):
        self.t += dt
        self.events.append([round(self.t, 3), text])

    def mark(self, name):
        self.markers[name] = round(self.t, 3)

    def wait(self, s):
        self.t += s

    def type_cmd(self, cmd, comment=""):
        self.emit("$ ", 0.15)
        for ch in cmd:
            self.emit(ch, 0.011)
        if comment:
            for ch in "   # " + comment:
                self.emit(ch, 0.006)
        self.emit("\n", 0.25)

    def save(self, name):
        d = OUT / name
        d.mkdir(parents=True, exist_ok=True)
        (d / "term.json").write_text(json.dumps({"title": self.title, "events": self.events, "markers": self.markers}))
        print(f"  saved {name}: {len(self.events)} events, {self.t:.1f}s")


def run_stream(term, args, cwd, env=None, cap=0.7):
    """Run a command; add each output line with its real gap (capped so the clip stays short)."""
    p = subprocess.Popen(args, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    last = time.time()
    for line in p.stdout:
        now = time.time()
        term.emit(line, min(now - last, cap))
        last = now
    p.wait()
    return p.returncode


def record_gates():
    print("gates (real pytest runs)")
    tmp = Path(tempfile.mkdtemp(prefix="kiln-demo-"))
    subprocess.run(f"git -C {WORK_CLICK} archive {BASE_COMMIT} | tar -x -C {tmp}", shell=True, check=True)
    task = ROOT / "tasks" / TASK
    (tmp / "tests").mkdir(exist_ok=True)
    tests = sorted(p.name for p in (task / "tests").glob("test_kiln_*.py"))
    for n in tests:
        shutil.copy(task / "tests" / n, tmp / "tests" / n)
    shutil.copy(task / "solution" / "solution.patch", tmp / "solution.patch")
    env = dict(os.environ, PYTHONPATH=str(tmp / "src"), PYTHONDONTWRITEBYTECODE="1", COLUMNS="100")
    pt = [str(PY), "-m", "pytest", "-q", "--tb=no", "-rf", "-p", "no:cacheprovider"]
    short = " ".join(f"tests/{n}" for n in tests)

    tm = Term("kiln - task click-int-range-step-001")
    tm.emit("click @ cf19179 (pinned base commit)   task: click-int-range-step-001\n\n", 0.4)
    tm.mark("nop_start")
    tm.type_cmd(f"pytest -q -rf {short}", "NOP: original code, no solution")
    tm.mark("nop_run")
    run_stream(tm, pt + [f"tests/{n}" for n in tests], tmp, env)
    tm.mark("nop_end")
    tm.wait(0.5)
    tm.emit("\n", 0)
    tm.mark("oracle_start")
    tm.type_cmd("git apply solution/solution.patch", "ORACLE: apply the reference solution")
    subprocess.run(["git", "apply", "solution.patch"], cwd=tmp, check=True)
    tm.wait(0.4)
    tm.type_cmd(f"pytest -q -rf {short}")
    tm.mark("oracle_run")
    run_stream(tm, pt + [f"tests/{n}" for n in tests], tmp, env)
    tm.mark("oracle_end")
    tm.wait(0.5)
    tm.emit("\n", 0)
    tm.mark("reg_start")
    tm.type_cmd("pytest -q --tb=no tests", "REGRESSION: all of click's own tests, with the solution applied")
    tm.mark("reg_run")
    run_stream(tm, [str(PY), "-m", "pytest", "-q", "--tb=no", "-p", "no:cacheprovider", "tests"], tmp, env)
    tm.mark("reg_end")
    tm.wait(1.4)
    tm.save("gates")
    shutil.rmtree(tmp, ignore_errors=True)


def record_pipeline():
    print("pipeline (real CI log)")
    rows = []
    for ln in (ROOT / "evidence" / "pipeline-run-timed.log").read_text().splitlines():
        m = re.match(r"(\d{4}-\d\d-\d\dT[\d:]+)\.(\d+)Z (.*)$", ln)
        ts = datetime.fromisoformat(m.group(1)).timestamp() + float("0." + m.group(2))
        rows.append((ts, m.group(3)))
    tm = Term("GitHub Actions runner - kiln run (offline replay)")
    tm.type_cmd("KILN_REPLAY=1 kiln run --repo click --drafts-dir drafts --count 5", "replay job of the CI run")
    tm.mark("start")
    last = rows[0][0]
    shipped = 0
    for ts, text in rows:
        tm.emit(text + "\n", min(ts - last, 1.0) if ts - last > 0.3 else ts - last)
        last = ts
        if "SHIPPED" in text:
            shipped += 1
            tm.mark(f"shipped{shipped}")
        if "stable existing tests" in text:
            tm.mark("regset")
    tm.wait(1.2)
    tm.mark("end")
    tm.save("pipeline")


# ------------------------------------------------------------------ browser clips
def record_web():
    from playwright.sync_api import sync_playwright

    class Recorder:
        def __init__(self, page, mw, mh):
            self.page, self.mw, self.mh = page, mw, mh
            self.cdp = page.context.new_cdp_session(page)
            self.cdp.on("Page.screencastFrame", self._frame)
            self.clip = None

        def _frame(self, ev):
            self.cdp.send("Page.screencastFrameAck", {"sessionId": ev["sessionId"]})
            if not self.clip:
                return
            name = f"{len(self.index):05d}.jpg"
            (self.clip / name).write_bytes(base64.b64decode(ev["data"]))
            self.index.append([time.time(), name])

        def start(self, clip):
            self.clip = OUT / clip
            self.clip.mkdir(parents=True, exist_ok=True)
            for f in self.clip.glob("*.jpg"):
                f.unlink()
            self.index, self.markers = [], {}
            self.cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 88, "maxWidth": self.mw, "maxHeight": self.mh, "everyNthFrame": 1})
            self.page.wait_for_timeout(300)
            self.mark("start")

        def mark(self, n):
            self.markers[n] = time.time()

        def stop(self):
            self.page.wait_for_timeout(200)
            self.mark("end")
            self.cdp.send("Page.stopScreencast")
            (self.clip / "index.json").write_text(json.dumps({"frames": self.index, "markers": self.markers}))
            print(f"  saved {self.clip.name}: {len(self.index)} frames, {self.markers['end'] - self.markers['start']:.1f}s")
            self.clip = None

    def scroll(page, dy, steps=40, pause=25):
        for _ in range(steps):
            page.mouse.wheel(0, dy / steps)
            page.wait_for_timeout(pause)

    def open_page(page, url):
        page.goto(url, wait_until="domcontentloaded")
        page.wait_for_load_state("networkidle", timeout=20000)
        page.wait_for_timeout(700)

    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1.5, color_scheme="dark")
        page = ctx.new_page()
        rec = Recorder(page, 1920, 1200)

        if want("repo"):
            print("repo")
            open_page(page, REPO_URL)
            rec.start("repo")
            page.wait_for_timeout(1800)
            rec.mark("readme")
            scroll(page, 700, 45)
            page.wait_for_timeout(900)
            rec.mark("table")
            scroll(page, 600, 40)
            page.wait_for_timeout(500)
            open_page(page, f"{REPO_URL}/tree/main/tasks/{TASK}")
            rec.mark("task")
            page.wait_for_timeout(1700)
            open_page(page, f"{REPO_URL}/blob/main/tasks/{TASK}/instruction.md")
            rec.mark("instruction")
            page.wait_for_timeout(1500)
            scroll(page, 500, 45)
            page.wait_for_timeout(700)
            open_page(page, f"{REPO_URL}/blob/main/evidence/SUMMARY.md")
            rec.mark("summary")
            page.wait_for_timeout(1500)
            scroll(page, 500, 45)
            page.wait_for_timeout(900)
            rec.stop()

        if want("actions"):
            print("actions")
            open_page(page, RUN_URL)
            rec.start("actions")
            page.wait_for_timeout(3600)
            rec.mark("graph")
            page.wait_for_timeout(1400)
            rec.mark("scroll")
            scroll(page, 1120, 70)
            page.wait_for_timeout(2600)
            rec.stop()
        browser.close()


if __name__ == "__main__":
    if want("gates"):
        record_gates()
    if want("pipeline"):
        record_pipeline()
    if want("repo") or want("actions"):
        record_web()
