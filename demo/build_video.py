"""Kiln demo video: real recordings (terminal + GitHub) and animated scenes, rendered frame by frame.

    python demo/capture.py            # 1. record the real footage        -> demo/work/cap/
    python demo/tts.py                # 2. voice-over (Kokoro, offline)   -> demo/work/voice/
    python demo/build_video.py 12.5   # 3a. preview a frame at 12.5 s     -> demo/work/preview/
    python demo/build_video.py        # 3b. full render                   -> demo/kiln-walkthrough.mp4

Each frame is drawn with Pillow and piped into ffmpeg. Music and sound effects are synthesised here too,
so the video contains no third-party assets. All numbers on screen are read from evidence/ and tasks/.
"""
import json
import math
import re
import subprocess
import sys
from bisect import bisect_right
from functools import lru_cache
from pathlib import Path

import numpy as np
import soundfile as sf
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).parent
ROOT = HERE.parent
WORK = HERE / "work"
CAP = WORK / "cap"
OUT = HERE / "kiln-walkthrough.mp4"
SUMMARY = json.loads((ROOT / "evidence" / "SUMMARY.json").read_text())
URL = "github.com/TUSHARARORATA/kiln-task-factory"
REPO = URL
TASK = "click-int-range-step-001"

W, H, FPS = 1920, 1080, 30
BG = (12, 10, 14)
EMBER = (255, 122, 40)       # Kiln's main accent
GOLD = (255, 196, 87)
GREEN = (74, 222, 128)
RED = (248, 113, 113)
WHITE = (255, 255, 255)
GREY = (160, 160, 170)
DIM = (82, 82, 94)
CARD = (24, 20, 26)
HN = "/System/Library/Fonts/HelveticaNeue.ttc"
MONO = "/System/Library/Fonts/Menlo.ttc"
DEVANAGARI = HN
WEIGHTS = {"regular": 0, "bold": 1, "light": 7, "medium": 10, "thin": 12}

DUR = json.loads((WORK / "durations.json").read_text())
LINES = json.loads((WORK / "lines.json").read_text())
PREVIEW = [float(x) for x in sys.argv[1:]]


# ---------------------------------------------------------------- drawing helpers
@lru_cache(None)
def font(size, weight="bold"):
    if weight == "deva":
        return ImageFont.truetype(DEVANAGARI, size, index=2)
    return ImageFont.truetype(HN, size, index=WEIGHTS[weight])


def ease(p):
    p = min(max(p, 0.0), 1.0)
    return 1 - (1 - p) ** 3


def ease_back(p):
    p = min(max(p, 0.0), 1.0)
    c1, c3 = 1.70158, 2.70158
    return 1 + c3 * (p - 1) ** 3 + c1 * (p - 1) ** 2


def prog(t, start, dur=0.6):
    return ease((t - start) / dur)


@lru_cache(None)
def text(txt, size, weight="bold", fill=WHITE, tracking=0):
    f = font(size, weight)
    asc, desc = f.getmetrics()
    width = int(sum(f.getlength(c) + tracking for c in txt) if tracking else f.getlength(txt)) + 8
    im = Image.new("RGBA", (max(width, 1), asc + desc + 4), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if tracking:
        x = 2
        for c in txt:
            d.text((x, 0), c, font=f, fill=fill)
            x += f.getlength(c) + tracking
    else:
        d.text((2, 0), txt, font=f, fill=fill)
    return im


def wrap(txt, size, weight, maxw):
    f = font(size, weight)
    words, lines, cur = txt.split(), [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if f.getlength(trial) <= maxw or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return lines


@lru_cache(None)
def para(txt, size, weight="bold", fill=WHITE, maxw=800, lh=1.18, center=False):
    lines = wrap(txt, size, weight, maxw)
    sprites = [text(ln, size, weight, fill) for ln in lines]
    step = int(size * lh)
    wmax = max(s.width for s in sprites)
    im = Image.new("RGBA", (wmax, step * (len(lines) - 1) + sprites[-1].height), (0, 0, 0, 0))
    for i, s in enumerate(sprites):
        im.alpha_composite(s, ((wmax - s.width) // 2 if center else 0, i * step))
    return im


def put(canvas, spr, x, y, a=1.0):
    if a <= 0.004 or spr is None:
        return
    x, y = int(round(x)), int(round(y))
    left, top = max(0, -x), max(0, -y)
    r, b = min(spr.width, W - x), min(spr.height, H - y)
    if r <= left or b <= top:
        return
    if (left, top, r, b) != (0, 0, spr.width, spr.height):
        spr = spr.crop((left, top, r, b))
    if a < 0.996:
        spr = spr.copy()
        spr.putalpha(spr.getchannel("A").point(lambda v, a=a: int(v * a)))
    canvas.alpha_composite(spr, (x + left, y + top))


class BlendDraw:
    """ImageDraw that alpha-blends onto an RGBA canvas (plain ImageDraw overwrites alpha)."""

    def __init__(self, canvas):
        self.c = canvas

    def _do(self, pts, pad, fn):
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        x0, y0 = int(math.floor(min(xs))) - pad, int(math.floor(min(ys))) - pad
        x1, y1 = int(math.ceil(max(xs))) + pad, int(math.ceil(max(ys))) + pad
        layer = Image.new("RGBA", (max(1, x1 - x0), max(1, y1 - y0)), (0, 0, 0, 0))
        fn(ImageDraw.Draw(layer), x0, y0)
        put(self.c, layer, x0, y0)

    def _box(self, name, box, **kw):
        a, b, c, d = box
        pad = kw.get("width", 1) + 2
        self._do([(a, b), (c, d)], pad, lambda dr, x0, y0: getattr(dr, name)((a - x0, b - y0, c - x0, d - y0), **kw))

    def rounded_rectangle(self, box, **kw):
        self._box("rounded_rectangle", box, **kw)

    def rectangle(self, box, **kw):
        self._box("rectangle", box, **kw)

    def ellipse(self, box, **kw):
        self._box("ellipse", box, **kw)

    def line(self, xy, **kw):
        pts = [(xy[i], xy[i + 1]) for i in range(0, len(xy), 2)]
        self._do(pts, kw.get("width", 1) + 2, lambda dr, x0, y0: dr.line([(p[0] - x0, p[1] - y0) for p in pts], **kw))

    def polygon(self, pts, **kw):
        self._do(pts, kw.get("width", 1) + 2, lambda dr, x0, y0: dr.polygon([(p[0] - x0, p[1] - y0) for p in pts], **kw))


def rise(canvas, spr, x, y, t, start, dur=0.6, dist=36, a_mul=1.0):
    p = prog(t, start, dur)
    put(canvas, spr, x, y + (1 - p) * dist, p * a_mul)


def radial_glow(size, color, peak):
    yy, xx = np.mgrid[0:size, 0:size]
    d = np.hypot(xx - size / 2, yy - size / 2) / (size / 2)
    a = (peak * np.exp(-d * d * 3.2)).clip(0, 255).astype(np.uint8)
    arr = np.zeros((size, size, 4), np.uint8)
    arr[..., 0], arr[..., 1], arr[..., 2], arr[..., 3] = color[0], color[1], color[2], a
    return Image.fromarray(arr, "RGBA")


GLOW = radial_glow(1300, EMBER, 40)
GLOW_GOLD = radial_glow(1000, GOLD, 22)


@lru_cache(None)
def base(kind):
    im = Image.new("RGBA", (W, H), BG + (255,))
    if kind == "right":
        im.alpha_composite(GLOW, (W - 1060, -160))
    elif kind == "center":
        im.alpha_composite(GLOW, ((W - 1300) // 2, (H - 1300) // 2 + 60))
    elif kind == "left":
        im.alpha_composite(GLOW, (-560, -240))
        im.alpha_composite(GLOW_GOLD, (W - 700, H - 600))
    elif kind == "intro":
        im.alpha_composite(GLOW, (W - 1180, -160))
        im.alpha_composite(GLOW_GOLD, (-400, H - 520))
    return im


# ---------------------------------------------------------------- logo (drawn: a kiln with a fire inside)
@lru_cache(None)
def logo(size, flame=True):
    s = size / 512
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.pieslice((40 * s, 50 * s, 472 * s, 482 * s), 180, 360, fill=EMBER + (255,))
    d.rectangle((40 * s, 266 * s, 472 * s, 460 * s), fill=EMBER + (255,), width=0)
    d.rounded_rectangle((20 * s, 430 * s, 492 * s, 470 * s), radius=int(14 * s), fill=(200, 80, 20, 255))
    d.pieslice((166 * s, 250 * s, 346 * s, 430 * s), 180, 360, fill=BG + (255,))
    d.rectangle((166 * s, 340 * s, 346 * s, 432 * s), fill=BG + (255,))
    if flame:
        pts = [(256, 270), (292, 330), (302, 380), (284, 420), (228, 420), (210, 380), (222, 336), (242, 362)]
        d.polygon([(x * s, y * s) for x, y in pts], fill=GOLD + (255,))
        pts2 = [(256, 340), (276, 380), (270, 418), (242, 418), (236, 384)]
        d.polygon([(x * s, y * s) for x, y in pts2], fill=WHITE + (255,))
    return im


# ---------------------------------------------------------------- recorded clips
class Clip:
    """A browser recording: JPEG frames with timestamps and named markers."""

    def __init__(self, name, label=URL):
        d = json.loads((CAP / name / "index.json").read_text())
        self.dir = CAP / name
        self.ts = [f[0] for f in d["frames"]]
        self.files = [f[1] for f in d["frames"]]
        self.m = d["markers"]
        self.label = label
        self.size = Image.open(self.dir / self.files[0]).size

    def t(self, marker, off=0.0):
        return self.m[marker] + off

    def frame(self, abs_t, w, h):
        i = max(0, bisect_right(self.ts, abs_t) - 1)
        return _load(str(self.dir / self.files[i]), w, h)


@lru_cache(maxsize=64)
def _load(path, w, h):
    return Image.open(path).convert("RGB").resize((w, h), Image.Resampling.LANCZOS)


@lru_cache(None)
def mono(size, bold=False):
    return ImageFont.truetype(MONO, size, index=1 if bold else 0)


TERMS = {}
TERM_BG = (13, 14, 18)
DOTS = {".": GREEN, "F": RED, "s": GOLD, "x": GOLD, "E": RED}


class TermClip:
    """A terminal recording: a list of (time, text) events drawn as a terminal window."""

    def __init__(self, name):
        d = json.loads((CAP / name / "term.json").read_text())
        self.name, self.label = name, d["title"]
        self.ts = [e[0] for e in d["events"]]
        acc, self.cum = "", []
        for e in d["events"]:
            acc += e[1]
            self.cum.append(acc)
        self.m = d["markers"]
        self.size = (1440, 900)
        TERMS[name] = self

    def t(self, marker, off=0.0):
        return self.m[marker] + off

    def frame(self, abs_t, w, h):
        return _term(self.name, bisect_right(self.ts, abs_t), w, h)


def _wrap_term(raw, cols):
    if len(raw) <= cols:
        return [raw]
    out = [raw[:cols]]
    rest = raw[cols:]
    while rest:
        out.append("  " + rest[: cols - 2])
        rest = rest[cols - 2 :]
    return out


@lru_cache(maxsize=512)
def _term(name, n, w, h):
    tc = TERMS[name]
    content = tc.cum[n - 1] if n else ""
    fs = int(w / 104 / 0.602)
    f, fb = mono(fs), mono(fs, True)
    cw, lh = f.getlength("M"), int(fs * 1.34)
    cols = int((w - 44) / cw)
    rows = (h - 28) // lh
    img = Image.new("RGB", (w, h), TERM_BG)
    d = ImageDraw.Draw(img)
    lines = []
    for raw in content.split("\n"):
        lines.extend(_wrap_term(raw, cols))
    shown = lines[-rows:]
    y = 16
    for ln in shown:
        x = 22
        if ln.startswith("$ "):
            d.text((x, y), "$", font=fb, fill=EMBER)
            body = ln[2:]
            cmd, _, com = body.partition("   # ")
            d.text((x + cw * 2, y), cmd, font=f, fill=WHITE)
            if com or "   # " in body:
                d.text((x + cw * (2 + len(cmd)), y), "   # " + com, font=f, fill=(120, 190, 140))
        elif re.match(r"^[.FsxE]+\s+\[\s*\d+%\]$", ln):
            k, m = 0, re.match(r"^([.FsxE]+)(\s+\[\s*\d+%\])$", ln)
            for ch, grp in __import__("itertools").groupby(m.group(1)):
                run = "".join(grp)
                d.text((x + cw * k, y), run, font=f, fill=DOTS[ch])
                k += len(run)
            d.text((x + cw * k, y), m.group(2), font=f, fill=DIM)
        elif ln.startswith("FAILED"):
            d.text((x, y), ln, font=f, fill=RED)
        elif ln.startswith("="):
            d.text((x, y), ln, font=f, fill=GREY)
        elif re.search(r"\d+ failed", ln):
            d.text((x, y), ln, font=fb, fill=RED)
        elif re.search(r"\d+ passed", ln):
            d.text((x, y), ln, font=fb, fill=GREEN)
        elif "SHIPPED" in ln:
            d.text((x, y), ln, font=fb, fill=GREEN)
        elif ln.startswith("[kiln]"):
            d.text((x, y), "[kiln]", font=fb, fill=EMBER)
            d.text((x + cw * 6, y), ln[6:], font=f, fill=WHITE)
        elif "student attempt" in ln:
            m = re.search(r"reward=([\d.]+)", ln)
            r = float(m.group(1)) if m else 0
            d.text((x, y), ln, font=f, fill=GREEN if r >= 0.995 else (GOLD if r > 0 else RED))
        elif "all gates passed" in ln:
            d.text((x, y), ln, font=f, fill=GREEN)
        else:
            d.text((x, y), ln, font=f, fill=(200, 200, 208))
        y += lh
    # cursor on the last line
    last = shown[-1] if shown else ""
    cx = 22 + cw * len(last)
    cy = 16 + lh * (len(shown) - 1)
    d.rectangle((cx + 2, cy + 2, cx + cw - 2, cy + lh - 4), fill=(210, 210, 216))
    return img


CLIPS = {
    "repo": Clip("repo"),
    "actions": Clip("actions"),
    "gates": TermClip("gates"),
    "pipeline": TermClip("pipeline"),
}


@lru_cache(None)
def rounded_mask(w, h, r, top=True, bottom=True):
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w - 1, h - 1), radius=r, fill=255, corners=(top, top, bottom, bottom))
    return m


@lru_cache(None)
def laptop_shell(w, h, bar, label):
    m = 50
    im = Image.new("RGBA", (w + 2 * m, h + bar + 2 * m), (0, 0, 0, 0))
    g = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(g).rounded_rectangle((m - 6, m - 6, m + w + 6, m + h + bar + 6), radius=22, fill=EMBER + (70,))
    im.alpha_composite(g.filter(ImageFilter.GaussianBlur(30)))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((m - 2, m - 2, m + w + 2, m + h + bar + 2), radius=16, fill=(26, 22, 28, 255), outline=(70, 62, 72, 255), width=2)
    for i, col in enumerate([(248, 113, 113), (251, 191, 36), (74, 222, 128)]):
        cx, cy = m + 22 + i * 22, m + bar // 2
        d.ellipse((cx - 6, cy - 6, cx + 6, cy + 6), fill=col + (255,))
    pill_w = min(620, w - 200)
    px = m + (w - pill_w) // 2
    d.rounded_rectangle((px, m + 7, px + pill_w, m + bar - 7), radius=10, fill=(44, 38, 46, 255))
    lab = text(label, 15, "medium", GREY)
    im.alpha_composite(lab, (px + (pill_w - lab.width) // 2, m + (bar - lab.height) // 2 + 1))
    return im, m


def draw_laptop(c, clip, abs_t, x, y, w, a=1.0):
    h, bar = int(w * 0.625), 34
    shell, m = laptop_shell(w, h, bar, clip.label)
    fr = clip.frame(abs_t, w, h)
    if a >= 0.996:
        put(c, shell, x - m, y - m)
        c.paste(fr, (int(x), int(y + bar)), rounded_mask(w, h, 14, top=False))
    else:
        layer = shell.copy()
        layer.paste(fr, (m, m + bar), rounded_mask(w, h, 14, top=False))
        put(c, layer, x - m, y - m, a)
    return h + bar


# ---------------------------------------------------------------- timeline
GAP = 0.18
scenes = []


def add_scene(kind, lines, lead=0.3, tail=0.5, **kw):
    starts, t = {}, lead
    for key in lines:
        starts[key] = t
        t += DUR[key] + GAP
    scenes.append(dict(kind=kind, voice=starts, dur=t - GAP + tail, **kw))


def add_demo(clip, chapter, segs, lead=0.3, tail=0.6):
    """segs: (voice, (marker, off), (marker, off), title, caption, rate). The clip plays A->B over the voice
    line; rate=None stretches it, a number plays it at that speed and then holds the last frame."""
    out, t, prev_b = [], lead, None
    main = CLIPS[clip]
    for vkey, a, b, title, cap, rate in segs:
        ta, tb = main.t(*a), main.t(*b)
        if prev_b is not None:
            ta = max(ta, prev_b)
        tb = max(tb, ta + 0.05)
        dur = DUR[vkey] + GAP
        out.append(dict(voice=vkey, ta=ta, tb=tb, start=t, dur=dur, title=title, cap=cap, rate=rate))
        t += dur
        prev_b = tb
    out[-1]["dur"] += tail
    scenes.append(dict(kind="demo", clip=clip, chapter=chapter, segs=out, dur=t + tail, voice={s["voice"]: s["start"] for s in out}))


CHAPTERS = ["The problem", "The gates", "Pipeline", "Mutation", "The task", "Proof", "Difficulty", "Honesty"]

add_scene("intro", ["intro1", "intro2"], lead=0.6, tail=0.4)
add_scene("problem", ["prob1", "prob2", "prob3"], tail=0.5, chapter=0)
add_scene("solution", ["sol1"], tail=0.5, chapter=1)
add_demo("gates", 1, [
    ("g0", ("nop_start", -0.3), ("nop_end", 0.0), "NOP check", "Original code, no solution: the new tests must fail", 0.6),
    ("g1", ("oracle_start", 0.0), ("oracle_end", 0.0), "Oracle check", "Reference patch applied: every test passes", None),
    ("g2", ("reg_start", 0.0), ("reg_end", 1.2), "Regression check", "Click's own tests still pass", None),
])
add_demo("pipeline", 2, [
    ("pipe1", ("start", -0.2), ("shipped2", 0.3), "The whole pipeline", "Replayed offline on a GitHub runner", None),
    ("pipe2", ("shipped2", 0.3), ("end", 0.0), "Five tasks ship", "Each one with its evidence", None),
])
add_scene("mutation", ["mut1", "mut2"], tail=0.5, chapter=3)
add_scene("package", ["pkg1", "pkg2"], tail=0.5, chapter=4)
add_demo("repo", 4, [
    ("pkg3", ("task", -0.3), ("summary", 2.6), "All public", "Tasks, instructions and evidence", None),
])
add_demo("actions", 5, [
    ("ci1", ("start", 0.2), ("scroll", 0.0), "Harbor on CI", "No-op = 0, oracle = 1, for every task", None),
    ("ci2", ("scroll", 0.0), ("end", -0.1), "Replay matches", "Rebuilt tasks equal the committed ones", None),
])
add_scene("difficulty", ["dif1", "dif2"], tail=0.5, chapter=6)
add_scene("honesty", ["hon1", "hon2", "hon3"], tail=0.6, chapter=7)
add_scene("outro", ["out1"], lead=0.5, tail=2.6)

t = 0.0
for s in scenes:
    s["start"] = t
    t += s["dur"]
TOTAL = t
print(f"TOTAL {TOTAL:.2f}s, {len(scenes)} scenes")
for s in scenes:
    print(f"  {s['kind']:<10} {s.get('clip', ''):<9} start {s['start']:6.1f}  dur {s['dur']:5.1f}")


def vstart(s, key):
    return s["voice"][key]


def clean(line):
    return re.sub(r"\[([^\]]+)\]\(/[^)]*\)", r"\1", line)


# ---------------------------------------------------------------- shared chrome
def chrome(c, chapter, a=1.0):
    put(c, logo(40), 70, 34, a)
    put(c, text("Kiln", 26, "bold", WHITE), 120, 40, a)
    if chapter is None:
        return
    sprites = [text(n.upper(), 15, "bold", EMBER if i == chapter else (DIM if i > chapter else (150, 150, 150)), tracking=2) for i, n in enumerate(CHAPTERS)]
    x = W - 70 - sum(s.width + 24 for s in sprites) + 24
    d = BlendDraw(c)
    for i, spr in enumerate(sprites):
        put(c, spr, x, 46, a)
        if i == chapter:
            d.rectangle((x + 2, 72, x + spr.width - 8, 75), fill=EMBER + (int(255 * a),))
        x += spr.width + 24


def progress_bar(c, frac):
    BlendDraw(c).rectangle((0, H - 5, int(W * frac), H), fill=EMBER + (255,))


def captions(c, s, t):
    for key, st in s["voice"].items():
        if st - 0.05 <= t <= st + DUR[key] + 0.1:
            p = min(1, (t - st + 0.05) / 0.25, (st + DUR[key] + 0.1 - t) / 0.25)
            body = para(clean(LINES[key]), 30, "medium", WHITE, 1500, center=True)
            bw, bh = body.width + 56, body.height + 26
            x0, y0 = (W - bw) / 2, H - 30 - bh
            BlendDraw(c).rounded_rectangle((x0, y0, x0 + bw, y0 + bh), radius=18, fill=(0, 0, 0, int(175 * p)))
            put(c, body, x0 + 28, y0 + 11, p)
            return


def tick(d, x, y, size, col, a=255):
    d.line((x, y + size * 0.5, x + size * 0.38, y + size * 0.88, x + size, y), fill=col + (a,), width=max(3, int(size * 0.18)), joint="curve")


def pill(c, d, x, y, label, col, p=1.0, size=22):
    spr = text(label, size, "bold", col)
    w, h = spr.width + 30, spr.height + 8
    d.rounded_rectangle((x, y, x + w, y + h), radius=h // 2, fill=col + (int(40 * p),), outline=col + (int(255 * p),), width=2)
    put(c, spr, x + 15, y + 3, p)
    return w


# ---------------------------------------------------------------- scene renderers
def r_intro(c, s, t):
    c.alpha_composite(base("intro"))
    x = 130
    lp = ease_back((t - 0.2) / 0.9)
    if t > 0.2:
        lg = logo(max(8, int(150 * lp)))
        put(c, lg, x + (150 - lg.width) / 2, 230 + (150 - lg.height) / 2)
    rise(c, text("INTRODUCING", 32, "bold", EMBER, tracking=8), x, 410, t, 0.5)
    rise(c, text("Kiln", 130, "bold", WHITE), x - 6, 450, t, 0.8, 0.7, 50)
    rise(c, para("A task factory for AI coding agents", 46, "light", WHITE, 760), x, 610, t, 1.6, 0.7)
    rise(c, text("Built with Gemini  ·  Harbor  ·  pallets/click", 26, "medium", GREY, tracking=2), x, 740, t, 2.1, 0.7)
    sp = ease((t - 1.4) / 1.1)
    if sp > 0:
        rp = CLIPS["repo"]
        draw_laptop(c, rp, rp.t("start", 0.4 + max(0, t - 1.4) * 1.1), 960, 270 + (1 - sp) * 700, 880, sp)


def stat_card(c, d, x, y, w, h, big, small, p, accent=EMBER):
    if p <= 0:
        return
    xo = (1 - p) * -40
    d.rounded_rectangle((x + xo, y, x + w + xo, y + h), radius=20, fill=CARD + (int(255 * p),))
    d.rectangle((x + xo, y, x + 8 + xo, y + h), fill=accent + (int(255 * p),))
    put(c, text(big, 64, "bold", accent), x + 44 + xo, y + 26, p)
    put(c, para(small, 30, "medium", GREY, w - 80), x + 46 + xo, y + 118, p)


def r_problem(c, s, t):
    c.alpha_composite(base("left"))
    rise(c, text("THE PROBLEM", 30, "bold", GOLD, tracking=6), 130, 150, t, 0.2)
    rise(c, para("A task can look right and be broken.", 76, "bold", WHITE, 1650), 130, 200, t, 0.35, 0.7, 40)
    d = BlendDraw(c)
    p1, p2, p3 = vstart(s, "prob1"), vstart(s, "prob2"), vstart(s, "prob3")
    stat_card(c, d, 130, 380, 520, 250, "By hand", "Writing good tasks is slow, and quality varies from person to person", prog(t, p1 + 0.8, 0.6), GOLD)
    stat_card(c, d, 700, 380, 520, 250, "Looks valid", "Tests that already pass, or an instruction that gives the answer away", prog(t, p2 + 0.8, 0.6), RED)
    stat_card(c, d, 1270, 380, 520, 250, "Too easy?", "A valid task can still be solved by every model, so difficulty must be measured", prog(t, p3 + 0.2, 0.6), GOLD)
    pp = prog(t, p3 + 3.6, 0.6)
    if pp > 0:
        d.rounded_rectangle((130, 690, 1790, 830), radius=20, fill=(48, 24, 8, int(235 * pp)), outline=EMBER + (int(255 * pp),), width=2)
        put(c, para("Anyone may propose a task. Only deterministic checks decide what ships.", 42, "medium", WHITE, 1560), 170, 725, pp)


def r_solution(c, s, t):
    c.alpha_composite(base("center"))
    rise(c, text("THE IDEA", 30, "bold", EMBER, tracking=6), 130, 160, t, 0.2)
    rise(c, para("Models propose. Code decides.", 88, "bold", WHITE, 1600), 128, 210, t, 0.35, 0.7, 40)
    v0, vd = vstart(s, "sol1"), DUR["sol1"]
    chips = [("Draft", "a person or a model proposes a task"), ("Gates", "ten automatic checks"), ("Student", "Gemini tries it three times"), ("Package", "Harbor task + evidence")]
    d = BlendDraw(c)
    cw, ch, y = 360, 230, 470
    for i, (a, b) in enumerate(chips):
        st = v0 + vd * (0.1 + 0.2 * i)
        if t < st:
            continue
        p = ease_back((t - st) / 0.6)
        al = min(1, p)
        x = 130 + i * (cw + 70)
        cx, cy = x + cw / 2, y + ch / 2
        sc = 0.85 + 0.15 * p
        fill = EMBER if i == 1 else CARD
        d.rounded_rectangle((cx - cw / 2 * sc, cy - ch / 2 * sc, cx + cw / 2 * sc, cy + ch / 2 * sc), radius=26, fill=fill + (int(255 * al),), outline=EMBER + (int(255 * al),), width=3)
        put(c, text(f"0{i + 1}", 28, "bold", BG if i == 1 else EMBER), x + 32, y + 28, al)
        put(c, text(a, 50, "bold", BG if i == 1 else WHITE), x + 32, y + 92, al)
        put(c, para(b, 28, "regular", BG if i == 1 else GREY, cw - 60), x + 32, y + 156, al)
        if i < 3:
            ap = prog(t, st + 0.3, 0.4)
            ax = x + cw + 12
            d.line((ax, cy, ax + 44 * ap, cy), fill=EMBER + (int(255 * ap),), width=5)
            if ap > 0.9:
                d.polygon([(ax + 48, cy), (ax + 32, cy - 11), (ax + 32, cy + 11)], fill=EMBER + (255,))


def seg_at(s, t):
    for sg in s["segs"]:
        if t < sg["start"] + sg["dur"]:
            return sg
    return s["segs"][-1]


# (segment it belongs to, label, value, colour, clip marker when it appears (None = shortly after the segment starts))
GATE_CHIPS = {
    "gates": [(0, "New tests, original code", "12 fail · 4 pass", RED, "nop_end"), (1, "With the reference patch", "16 pass", GREEN, "oracle_end"), (2, "Click's own test suite", "2,449 pass", GREEN, "reg_end")],
    "pipeline": [(0, "Existing tests found", f"{SUMMARY['regression_tests']:,}", GOLD, "regset"), (1, "Tasks shipped", f"{len(SUMMARY['tasks'])} / {len(SUMMARY['tasks'])}", GREEN, "shipped5"), (1, "Student model", "gemini-3.5-flash-lite", GOLD, "shipped5")],
    "actions": [(0, "No-op reward", "0.0  x5", RED, None), (0, "Oracle reward", "1.0  x5", GREEN, None), (1, "Offline replay", "identical", GREEN, None)],
    "repo": [],
}


def r_demo(c, s, t):
    c.alpha_composite(base("right"))
    sg = seg_at(s, t)
    lt = t - sg["start"]
    if t < s["segs"][0]["start"]:
        abs_t = s["segs"][0]["ta"]
    elif sg["rate"]:
        abs_t = sg["ta"] + min(sg["tb"] - sg["ta"], lt * sg["rate"])
    else:
        abs_t = sg["ta"] + (sg["tb"] - sg["ta"]) * min(1.0, lt / sg["dur"])
    slide = ease(t / 0.7)
    p = prog(lt, 0.0, 0.45)
    idx = s["segs"].index(sg)
    draw_laptop(c, CLIPS[s["clip"]], abs_t, 90, 150 + (1 - slide) * 600, 1240, slide)
    x = 1420
    put(c, text(f"STEP {idx + 1} OF {len(s['segs'])}" if len(s["segs"]) > 1 else CHAPTERS[s["chapter"]].upper(), 22, "bold", EMBER, tracking=4), x, 270 + (1 - p) * 20, p)
    title = para(sg["title"], 56, "bold", WHITE, 440)
    put(c, title, x - 2, 315 + (1 - p) * 26, p)
    cap = para(sg["cap"], 30, "regular", GREY, 430)
    put(c, cap, x, 315 + title.height + 24 + (1 - p) * 26, prog(lt, 0.15, 0.45))
    d = BlendDraw(c)
    yy = 315 + title.height + cap.height + 70
    for ci, (at, label, val, col, mk) in enumerate(GATE_CHIPS.get(s["clip"], [])):
        if mk:
            q = prog(abs_t, CLIPS[s["clip"]].t(mk, 0.1), 0.35)
        else:
            q = prog(t, s["segs"][at]["start"] + 1.0 + 0.5 * (ci % 2), 0.5) if at <= idx else 0
        if q <= 0:
            continue
        d.rounded_rectangle((x - 10 + (1 - q) * 30, yy, x + 450, yy + 108), radius=16, fill=CARD + (int(255 * q),), outline=col + (int(200 * q),), width=2)
        put(c, text(label, 22, "medium", GREY), x + 12, yy + 12, q)
        put(c, text(val, 40 if len(val) < 14 else 30, "bold", col), x + 12, yy + 48, q)
        yy += 124


# ---- mutation scene (real mutants, real code) ----------------------------------------------------
@lru_cache(None)
def patch_lines():
    """The real reference patch: (new line number or None, kind, text)."""
    out, new = [], None
    for ln in (ROOT / "tasks" / TASK / "solution" / "solution.patch").read_text().splitlines():
        m = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)", ln)
        if m:
            new = int(m.group(1))
            continue
        if new is None or ln.startswith(("diff", "index", "---", "+++")):
            continue
        if ln.startswith("+"):
            out.append((new, "+", ln[1:]))
            new += 1
        elif ln.startswith("-"):
            continue
        else:
            out.append((new, " ", ln[1:]))
            new += 1
    return out


KW = {"def", "if", "else", "elif", "return", "raise", "not", "and", "or", "is", "in", "None", "True", "False", "class", "self", "isinstance", "int", "bool"}


@lru_cache(None)
def code_sprite(w):
    lines = patch_lines()
    fs, lh = 19, 30
    im = Image.new("RGBA", (w, lh * len(lines) + 20), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    f = mono(fs)
    cw = f.getlength("M")
    for i, (no, kind, txt) in enumerate(lines):
        y = 10 + i * lh
        if kind == "+":
            d.rectangle((0, y - 2, w, y + lh - 3), fill=(30, 70, 42, 120))
        d.text((16, y), f"{no:>4}", font=f, fill=DIM)
        d.text((16 + cw * 5, y), "+" if kind == "+" else " ", font=f, fill=GREEN)
        x = 16 + cw * 7
        for tok in re.findall(r"\s+|\w+|\W", txt):
            col = EMBER if tok in KW else ((130, 200, 150) if tok.startswith(('"', "'")) else (225, 225, 232))
            d.text((x, y), tok, font=f, fill=col)
            x += cw * len(tok)
    return im


MUTANTS = json.loads((ROOT / "evidence" / TASK / "mutation.json").read_text())["mutants"]


def r_mutation(c, s, t):
    c.alpha_composite(base("left"))
    rise(c, text("MUTATION TESTING", 28, "bold", GOLD, tracking=6), 130, 130, t, 0.2)
    rise(c, text("Plant a bug. Do the tests notice?", 60, "bold", WHITE), 128, 172, t, 0.35, 0.7, 40)
    d = BlendDraw(c)
    # reveal schedule
    ta = vstart(s, "mut1") + 4.6
    tb = vstart(s, "mut2") + 1.0
    n = len(MUTANTS)
    k = int(min(1.0, max(0.0, (t - ta) / (tb - ta))) * n)
    k = min(n, k)
    cur = MUTANTS[k - 1] if k else None
    # code panel
    px, py, pw, ph = 130, 270, 960, 640
    d.rounded_rectangle((px, py, px + pw, py + ph), radius=20, fill=(16, 14, 18, 255), outline=(60, 54, 62, 255), width=2)
    put(c, text("src/click/types.py   (the reference solution)", 20, "medium", GREY), px + 24, py + 12, prog(t, 0.5))
    lines = patch_lines()
    lh = 30

    def line_idx(m):
        return next((i for i, (no, _, _) in enumerate(lines) if no == m["line"]), 0)

    def top_for(m):
        return max(0, min(line_idx(m) - 8, len(lines) - 18)) if m else 0

    idx = line_idx(cur) if cur else 0
    frac = min(1.0, max(0.0, (t - ta) / (tb - ta))) * n - (k - 1) if cur else 0
    prev_top = top_for(MUTANTS[k - 2]) if k >= 2 else 0
    sc = prev_top + (top_for(cur) - prev_top) * ease(frac * 2.5)
    spr = code_sprite(pw - 4)
    view = spr.crop((0, int(sc * lh), pw - 4, int(sc * lh) + ph - 62))
    layer = Image.new("RGBA", (pw - 4, ph - 62), (0, 0, 0, 0))
    layer.alpha_composite(view)
    if cur:
        hy = 10 + (idx - sc) * lh
        band = Image.new("RGBA", (pw - 4, lh), RED + (70,))
        layer.alpha_composite(band, (0, int(hy - 2)))
    put(c, layer, px + 2, py + 52, prog(t, 0.6))
    # right: counter + list
    rx = 1160
    killed = sum(1 for m in MUTANTS[:k] if m["status"] == "killed")
    put(c, text(f"{killed}", 150, "bold", GREEN), rx, 255, prog(t, 0.8))
    put(c, text(f"/ {n}", 60, "light", GREY), rx + text(f"{killed}", 150, "bold").width + 12, 335, prog(t, 0.8))
    put(c, text("planted bugs caught by the tests", 28, "medium", GREY), rx, 430, prog(t, 0.9))
    d.rounded_rectangle((rx, 480, rx + 630, 494), radius=7, fill=(40, 36, 44, 255))
    if k:
        d.rounded_rectangle((rx, 480, rx + max(14, int(630 * killed / n)), 494), radius=7, fill=GREEN + (255,))
    row_h = 42
    for j in range(min(k, 9)):
        m = MUTANTS[k - 1 - j]
        y = 520 + j * row_h
        a = max(0.15, 1 - j * 0.1)
        put(c, text(f"line {m['line']}", 22, "medium", GREY), rx, y + 4, a)
        put(c, text(m["detail"][:30], 22, "medium", WHITE), rx + 130, y + 4, a)
        w2 = pill(c, d, rx + 520, y, "KILLED", GREEN, a, 17) if m["status"] == "killed" else 0


# ---- package scene -----------------------------------------------------------------------------
TREE = [
    ("click-int-range-step-001/", 0, True),
    ("instruction.md", 1, False), ("task.toml", 1, False),
    ("environment/Dockerfile", 1, False),
    ("solution/", 1, True), ("solution.patch", 2, False), ("solve.sh", 2, False),
    ("tests/", 1, True), ("test.sh  grade.py", 2, False),
    ("test_kiln_int_range_step.py", 2, False), ("test_kiln_int_range_step_guards.py", 2, False),
    ("fail_to_pass.json", 2, False), ("pass_to_pass.json", 2, False),
]
INSTR = (ROOT / "tasks" / TASK / "instruction.md").read_text()
INSTR_SHOW = [
    ("h", "Add a step option to click.IntRange"),
    ("p", "CLI authors often need a value that is a multiple of some unit: a port that is a multiple of 10, a percentage in steps of 5."),
    ("p", "step must be an int greater than zero. Anything else raises TypeError(\"step must be a positive integer.\")"),
    ("p", "A value off the grid fails with: \"8 is not 3 plus a multiple of 4.\""),
]


def r_package(c, s, t):
    c.alpha_composite(base("left"))
    rise(c, text("THE TASK PACKAGE", 28, "bold", GOLD, tracking=6), 130, 130, t, 0.2)
    rise(c, text("Everything a benchmark needs.", 60, "bold", WHITE), 128, 172, t, 0.35, 0.7, 40)
    d = BlendDraw(c)
    v1, d1 = vstart(s, "pkg1"), DUR["pkg1"]
    v2, d2 = vstart(s, "pkg2"), DUR["pkg2"]
    # file tree
    px, py, pw, ph = 130, 280, 760, 640
    p0 = prog(t, 0.5)
    d.rounded_rectangle((px, py, px + pw, py + ph), radius=20, fill=(16, 14, 18, int(255 * p0)), outline=(60, 54, 62, int(255 * p0)), width=2)
    f, fb = mono(24), mono(24, True)
    for i, (name, lvl, isdir) in enumerate(TREE):
        st = v1 + d1 * (0.04 + 0.075 * i)
        q = prog(t, st, 0.35)
        if q <= 0:
            continue
        y = py + 28 + i * 44
        x = px + 36 + lvl * 38
        put(c, text(name if isdir else "· " + name, 26, "bold" if isdir else "medium", EMBER if isdir else WHITE), x + (1 - q) * 20, y, q)
    # instruction card
    ix, iy, iw, ih = 950, 280, 840, 640
    ip = prog(t, v1 + d1 * 0.45, 0.6)
    d.rounded_rectangle((ix, iy, ix + iw, iy + ih), radius=20, fill=(16, 14, 18, int(255 * ip)), outline=EMBER + (int(255 * ip),), width=2)
    put(c, text("instruction.md  (excerpt of the real file)", 20, "medium", GREY), ix + 28, iy + 16, ip)
    y = iy + 62
    for kind, txt in INSTR_SHOW:
        if kind == "h":
            spr = para(txt, 38, "bold", WHITE, iw - 70)
        else:
            spr = para(txt, 27, "regular", (205, 205, 214), iw - 70, lh=1.3)
        put(c, spr, ix + 30, y, ip)
        y += spr.height + 22
    # spec check
    cp = prog(t, v2 + 0.2, 0.6)
    if cp > 0:
        by = iy + 440
        d.rounded_rectangle((ix + 24, by, ix + iw - 24, by + 180), radius=16, fill=(24, 40, 28, int(255 * cp)), outline=GREEN + (int(255 * cp),), width=2)
        put(c, text("SPEC GATE", 20, "bold", GREEN, tracking=3), ix + 50, by + 14, cp)
        for i, label in enumerate(["names every new identifier", "quotes the exact error messages", "copies no part of the solution"]):
            q = prog(t, v2 + 0.8 + i * 1.1, 0.4)
            if q > 0:
                tick(d, ix + 54, by + 60 + i * 40, 22, GREEN, int(255 * q))
                put(c, text(label, 28, "medium", WHITE), ix + 96, by + 54 + i * 40, q)


# ---- difficulty scene (real student attempts) ----------------------------------------------------
ORDER = ["click-int-range-step-001", "click-choice-prefix-match-001", "click-group-default-command-001", "click-option-help-group-001", "click-prompt-max-attempts-001"]
CAL = {n: json.loads((ROOT / "evidence" / n / "calibration.json").read_text()) for n in ORDER}
DIFF_COL = {"easy": GREEN, "medium": GOLD, "hard": RED}


def r_difficulty(c, s, t):
    c.alpha_composite(base("left"))
    rise(c, text("CALIBRATION", 28, "bold", GOLD, tracking=6), 130, 130, t, 0.2)
    rise(c, text("Valid is not the same as hard.", 60, "bold", WHITE), 128, 172, t, 0.35, 0.7, 40)
    d = BlendDraw(c)
    v1, d1 = vstart(s, "dif1"), DUR["dif1"]
    hp = prog(t, 0.8)
    for xx, lab in ((130, "TASK"), (700, "STUDENT ATTEMPTS  (reward 0 to 1)"), (1400, "SOLVED"), (1590, "DIFFICULTY")):
        put(c, text(lab, 18, "bold", DIM, tracking=3), xx, 285, hp)
    d.line((130, 318, 1790, 318), fill=(60, 54, 62, int(255 * hp)), width=2)
    for i, n in enumerate(ORDER):
        cal = CAL[n]
        st = v1 + d1 * (0.18 + 0.15 * i)
        q = prog(t, st, 0.5)
        if q <= 0:
            continue
        y = 345 + i * 108
        put(c, text(n.replace("click-", "").replace("-001", ""), 32, "bold", WHITE), 130 + (1 - q) * -30, y + 22, q)
        for j, a in enumerate(cal["attempts"]):
            cq = prog(t, st + 0.5 + j * 0.28, 0.4)
            if cq <= 0:
                continue
            r = a["reward"]
            col = GREEN if r >= 0.995 else (GOLD if r > 0 else RED)
            bx = 700 + j * 215
            d.rounded_rectangle((bx, y + 6, bx + 190, y + 80), radius=14, fill=col + (int(50 * cq),), outline=col + (int(255 * cq),), width=2)
            lab = text(f"{r:.2f}", 36, "bold", col)
            put(c, lab, bx + (190 - lab.width) / 2, y + 19, cq)
        put(c, text(cal["solve_rate"], 40, "bold", WHITE), 1400, y + 18, prog(t, st + 1.4, 0.4))
        pill(c, d, 1590, y + 20, cal["difficulty"].upper(), DIFF_COL[cal["difficulty"]], prog(t, st + 1.6, 0.4), 22)
    sp = prog(t, vstart(s, "dif2") + 0.4, 0.6)
    if sp > 0:
        put(c, text("Saved in every task.toml:   student_solve_rate     difficulty", 28, "medium", GREY), 130, 905, sp)


# ---- honesty scene ------------------------------------------------------------------------------
REJECTS = [
    ("G1", "patch", "the reference patch did not apply"),
    ("G2", "no-op", "a guard test failed on the original code"),
    ("G3", "oracle", "tests failed on the reference solution"),
    ("G6", "spec", "a helper name the instruction never mentioned"),
]


def r_honesty(c, s, t):
    c.alpha_composite(base("center"))
    rise(c, text("FULL HONESTY", 28, "bold", GOLD, tracking=6), 130, 130, t, 0.2)
    rise(c, text("Who wrote the drafts?", 60, "bold", WHITE), 128, 172, t, 0.35, 0.7, 40)
    d = BlendDraw(c)
    h1, h2, h3 = vstart(s, "hon1"), vstart(s, "hon2"), vstart(s, "hon3")
    # left card
    p1 = prog(t, h1 + 0.6, 0.6)
    d.rounded_rectangle((130, 290, 880, 790), radius=22, fill=CARD + (int(255 * p1),), outline=EMBER + (int(255 * p1),), width=2)
    put(c, text("The five shipped drafts", 34, "bold", EMBER), 170, 320, p1)
    rows = [("Written by", "Claude, in the Cursor editor"), ("Why", "free Gemini quota ran out"), ("Checked by", "the same ten gates as any draft"), ("Student", "gemini-3.5-flash-lite")]
    for i, (a, b) in enumerate(rows):
        q = prog(t, h1 + 1.4 + i * 1.2, 0.5)
        put(c, text(a.upper(), 18, "bold", DIM, tracking=3), 170, 395 + i * 92, q)
        put(c, para(b, 32, "medium", WHITE, 660), 170, 422 + i * 92, q)
    # right card
    p2 = prog(t, h2 - 0.2, 0.6)
    d.rounded_rectangle((940, 290, 1790, 790), radius=22, fill=CARD + (int(255 * p2),), outline=RED + (int(255 * p2),), width=2)
    put(c, text("The gates rejected 4 of my first drafts", 34, "bold", RED), 980, 320, p2)
    for i, (g, name, why) in enumerate(REJECTS):
        q = prog(t, h2 + 1.6 + i * 2.0, 0.5)
        if q <= 0:
            continue
        y = 410 + i * 88
        d.rounded_rectangle((980, y, 1070, y + 52), radius=12, fill=RED + (int(50 * q),), outline=RED + (int(255 * q),), width=2)
        gl = text(g, 28, "bold", RED)
        put(c, gl, 980 + (90 - gl.width) / 2, y + 7, q)
        put(c, para(why, 28, "medium", WHITE, 640), 1096, y + 8, q)
    p3 = prog(t, h3 + 0.2, 0.6)
    if p3 > 0:
        d.rounded_rectangle((130, 830, 1790, 920), radius=18, fill=(48, 24, 8, int(235 * p3)), outline=EMBER + (int(255 * p3),), width=2)
        put(c, text("The Gemini authoring path is built into the same pipeline, ready for a key with quota.", 32, "medium", WHITE), 170, 855, p3)


def r_outro(c, s, t):
    c.alpha_composite(base("center"))
    p = ease_back((t - 0.2) / 1.0)
    lg = logo(max(8, int(190 * p)))
    put(c, lg, (W - lg.width) / 2, 230 + (190 - lg.height) / 2, min(1, t / 0.4))
    l1 = text("Kiln", 130, "bold", WHITE)
    rise(c, l1, (W - l1.width) / 2, 440, t, 0.4, 0.7, 40)
    l2 = text("Models propose. Code decides.", 56, "light", EMBER)
    rise(c, l2, (W - l2.width) / 2, 600, t, vstart(s, "out1") + DUR["out1"] * 0.2, 0.7)
    l3 = text(f"Code, tasks and evidence: {URL}", 30, "medium", WHITE)
    rise(c, l3, (W - l3.width) / 2, 730, t, vstart(s, "out1") + DUR["out1"] + 0.2, 0.7)
    l4 = text("Innodata AI Hackathon  ·  Track 1: Coding Task Factory  ·  five tasks on pallets/click 8.5.1", 26, "regular", GREY)
    rise(c, l4, (W - l4.width) / 2, 785, t, vstart(s, "out1") + DUR["out1"] + 0.5, 0.7)


RENDER = {"intro": r_intro, "problem": r_problem, "solution": r_solution, "demo": r_demo, "mutation": r_mutation,
          "package": r_package, "difficulty": r_difficulty, "honesty": r_honesty, "outro": r_outro}


def render(tg):
    c = Image.new("RGBA", (W, H), BG + (255,))
    for s in scenes:
        if s["start"] <= tg < s["start"] + s["dur"]:
            break
    t = tg - s["start"]
    RENDER[s["kind"]](c, s, t)
    if s["kind"] not in ("intro", "outro"):
        chrome(c, s.get("chapter"), ease(t / 0.5))
        progress_bar(c, tg / TOTAL)
    captions(c, s, t)
    arr = np.asarray(c.convert("RGB"))
    k = 1.0
    if s is not scenes[0] and t < 0.3:
        k = t / 0.3
    if t > s["dur"] - 0.3:
        k = min(k, max(0.0, (s["dur"] - t) / 0.3))
    if s is scenes[0]:
        k = min(k, t / 0.6)
    if k < 0.999:
        arr = (arr.astype(np.float32) * k).astype(np.uint8)
    return arr


# ---------------------------------------------------------------- audio (voice + synthesised music + sfx)
SR = 48000


def build_voice():
    track = np.zeros(int((TOTAL + 1) * 24000), np.float32)
    for s in scenes:
        for key, st in s["voice"].items():
            a, _ = sf.read(WORK / "voice" / f"{key}.wav", dtype="float32")
            i = int((s["start"] + st) * 24000)
            track[i : i + len(a)] += a[: len(track) - i]
    track /= max(1e-6, np.abs(track).max()) / 0.92
    sf.write(WORK / "voice_track.wav", track, 24000)


def note(name):
    names = {"C": 0, "C#": 1, "D": 2, "D#": 3, "E": 4, "F": 5, "F#": 6, "G": 7, "G#": 8, "A": 9, "A#": 10, "B": 11}
    n, o = name[:-1], int(name[-1])
    return 440.0 * 2 ** ((names[n] + 12 * (o + 1) - 69) / 12)


def lowpass(x, fc):
    X = np.fft.rfft(x)
    fr = np.fft.rfftfreq(len(x), 1 / SR)
    X *= 1 / np.sqrt(1 + (fr / fc) ** 4)
    return np.fft.irfft(X, len(x)).astype(np.float32)


def build_music():
    n = int((TOTAL + 1) * SR)
    tt = np.arange(n) / SR
    beat = 60 / 88
    bar = 4 * beat
    chords = [
        (["D3", "A3", "D4", "F#4"], "D2", ["D5", "A5", "F#5", "A5", "D6", "A5", "F#5", "A5"]),
        (["B2", "F#3", "B3", "D4"], "B1", ["D5", "F#5", "B5", "F#5", "D6", "F#5", "B5", "F#5"]),
        (["G2", "D3", "G3", "B3"], "G1", ["B4", "D5", "G5", "D5", "B5", "D5", "G5", "D5"]),
        (["A2", "E3", "A3", "C#4"], "A1", ["C#5", "E5", "A5", "E5", "C#6", "E5", "A5", "E5"]),
    ]
    pad, arp_l, bass = np.zeros(n, np.float32), np.zeros(n, np.float32), np.zeros(n, np.float32)
    xf = 1.2
    for b in range(int(math.ceil(TOTAL / bar)) + 1):
        chord, root, arp = chords[b % 4]
        s0, s1 = b * bar - xf / 2, (b + 1) * bar + xf / 2
        i0, i1 = max(0, int(s0 * SR)), min(n, int(s1 * SR))
        if i0 >= n:
            break
        seg = tt[i0:i1]
        env = np.sin(np.clip((seg - s0) / xf, 0, 1) * np.clip((s1 - seg) / xf, 0, 1) * np.pi / 2) ** 2
        for nm in chord:
            f = note(nm)
            v = np.zeros_like(seg)
            for det in (-0.0035, 0.0, 0.0035):
                for k in range(1, 5):
                    v += np.sin(2 * np.pi * f * (1 + det) * k * seg + k * 0.7 + det * 900) / (k**1.6)
            pad[i0:i1] += (v * env * 0.02).astype(np.float32)
        benv = np.clip((seg - s0) / 0.4, 0, 1) * np.clip((s1 - seg) / 0.8, 0, 1)
        bass[i0:i1] += (np.sin(2 * np.pi * note(root) * seg) * benv * 0.085).astype(np.float32)
        for j, nm in enumerate(arp):
            st = b * bar + j * beat / 2
            if st >= TOTAL:
                break
            a0 = int(st * SR)
            a1 = min(n, a0 + int(0.9 * SR))
            q = np.arange(a1 - a0) / SR
            f = note(nm)
            v = (np.sin(2 * np.pi * f * q) + 0.25 * np.sin(4 * np.pi * f * q)) * np.exp(-q / 0.28) * np.clip(q / 0.006, 0, 1)
            arp_l[a0:a1] += (v * 0.028 * (0.85 if j % 2 else 1.0)).astype(np.float32)
    pad, arp_l = lowpass(pad, 1500), lowpass(arp_l, 4200)
    d = int(beat * 0.75 * SR)
    arp_r = np.zeros_like(arp_l)
    arp_r[d:] = arp_l[:-d] * 0.55
    left, right = pad + bass + arp_l, pad + bass + arp_r
    ir_len = int(2.6 * SR)
    q = np.arange(ir_len) / SR
    out = []
    for ch, seed in ((left, 1), (right, 2)):
        ir = lowpass(np.random.default_rng(seed).standard_normal(ir_len).astype(np.float32) * np.exp(-q / 0.55), 5000)
        nfft = 1 << (len(ch) + ir_len - 1).bit_length()
        wet = np.fft.irfft(np.fft.rfft(ch, nfft) * np.fft.rfft(ir, nfft), nfft)[: len(ch)].astype(np.float32)
        out.append(ch / (np.abs(ch).max() + 1e-9) * 0.7 + wet / (np.abs(wet).max() + 1e-9) * 0.45)
    mus = np.stack(out, 1)
    fade = np.ones(n, np.float32)
    fi, fo, end = int(2.0 * SR), int(4.0 * SR), int(TOTAL * SR)
    fade[:fi] = np.linspace(0, 1, fi)
    fade[end - fo : end] = np.linspace(1, 0, fo)
    fade[end:] = 0
    mus *= fade[:, None]
    mus /= np.abs(mus).max() / 0.6
    sf.write(WORK / "music.wav", mus, SR)


def build_sfx():
    n = int((TOTAL + 1) * SR)
    fx = np.zeros((n, 2), np.float32)
    rng = np.random.default_rng(3)

    def add(at, sig, gain):
        i = int(at * SR)
        j = min(n, i + len(sig))
        if 0 <= i < n:
            fx[i:j] += sig[: j - i, None] * gain

    def whoosh(dur=0.7):
        m = int(dur * SR)
        X = np.fft.rfft(rng.standard_normal(m).astype(np.float32))
        X *= np.exp(-((np.fft.rfftfreq(m, 1 / SR) - 1800) / 1500) ** 2)
        s = np.fft.irfft(X, m).astype(np.float32) * np.sin(np.pi * np.linspace(0, 1, m)) ** 2
        return s / (np.abs(s).max() + 1e-9)

    def impact():
        q = np.arange(int(1.6 * SR)) / SR
        boom = np.sin(2 * np.pi * (48 + 40 * np.exp(-q / 0.08)) * q) * np.exp(-q / 0.45)
        return (boom + sum(np.sin(2 * np.pi * f * q) for f in (587.3, 880.0, 1174.7)) * np.exp(-q / 0.6) * 0.12).astype(np.float32)

    def chime(freqs=(880.0, 1318.5)):
        q = np.arange(int(1.1 * SR)) / SR
        return (sum(np.sin(2 * np.pi * f * q) * np.exp(-q / 0.35) for f in freqs) * 0.35).astype(np.float32)

    def buzz():
        q = np.arange(int(0.45 * SR)) / SR
        return (np.sign(np.sin(2 * np.pi * 110 * q)) * np.exp(-q / 0.18) * 0.25).astype(np.float32)

    def tick():
        q = np.arange(int(0.05 * SR)) / SR
        return (np.sin(2 * np.pi * 1900 * q) * np.exp(-q / 0.012)).astype(np.float32)

    add(0.4, impact(), 0.4)
    for s in scenes[1:]:
        add(s["start"] - 0.35, whoosh(), 0.09)
    for s in scenes:
        if s["kind"] == "demo" and s["clip"] == "gates":
            for sg in s["segs"]:
                if sg["voice"] == "g0":
                    add(s["start"] + sg["start"] + 4.2, buzz(), 0.5)
                else:
                    add(s["start"] + sg["start"] + 2.0, chime(), 0.35)
        if s["kind"] == "mutation":
            ta = s["voice"]["mut1"] + 4.6
            tb = s["voice"]["mut2"] + 1.0
            for i in range(len(MUTANTS)):
                add(s["start"] + ta + (tb - ta) * i / len(MUTANTS), tick(), 0.06)
            add(s["start"] + tb + 0.1, chime((1046.5, 1568.0)), 0.3)
        if s["kind"] == "difficulty":
            for i in range(5):
                add(s["start"] + s["voice"]["dif1"] + DUR["dif1"] * (0.18 + 0.15 * i) + 1.5, tick(), 0.12)
        if s["kind"] == "outro":
            add(s["start"] + 0.5, chime((659.3, 987.8, 1318.5)), 0.4)
    sf.write(WORK / "sfx.wav", fx, SR)


def mix_audio():
    fc = ("[0:a]aresample=48000,pan=stereo|c0=c0|c1=c0,asplit=2[v][vk];[1:a]volume=0.28[m];"
          "[m][vk]sidechaincompress=threshold=0.04:ratio=4:attack=60:release=700:makeup=1[md];[2:a]volume=1.0[s];"
          "[v][md][s]amix=inputs=3:normalize=0:duration=first,loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000[a]")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(WORK / "voice_track.wav"), "-i", str(WORK / "music.wav"), "-i", str(WORK / "sfx.wav"),
                    "-filter_complex", fc, "-map", "[a]", "-t", f"{TOTAL:.3f}", str(WORK / "mix.wav")], check=True)


def main():
    if PREVIEW:
        pdir = WORK / "preview"
        pdir.mkdir(parents=True, exist_ok=True)
        for tg in PREVIEW:
            Image.fromarray(render(tg)).save(pdir / f"p_{tg:06.2f}.png")
        print("PREVIEW_DIR", pdir)
        return
    build_voice()
    build_music()
    build_sfx()
    mix_audio()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    enc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                            "-i", str(WORK / "mix.wav"), "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p",
                            "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(OUT)], stdin=subprocess.PIPE)
    nframes = int(TOTAL * FPS)
    for i in range(nframes):
        enc.stdin.write(render(i / FPS).tobytes())
        if i % 300 == 0:
            print(f"frame {i}/{nframes}", flush=True)
    enc.stdin.close()
    enc.wait()
    print("WROTE", OUT, f"{TOTAL:.1f}s")


if __name__ == "__main__":
    main()
