"""Voice-over for the demo video, generated offline with Kokoro (open-weights text-to-speech).

    python demo/tts.py

Numbers in script.json like {regression_tests} are filled from evidence/SUMMARY.json, so the voice
always says exactly what the pipeline measured.
"""
import json
from pathlib import Path

import numpy as np
import soundfile as sf
from kokoro import KPipeline
from misaki import espeak


class _NoEspeak:
    """The espeak-ng data bundled with espeakng-loader can abort the process on macOS. Every word in
    script.json is in Kokoro's dictionary (odd ones use the [word](/phonemes/) override), so the
    espeak fallback is not needed: Kokoro runs without it when this raises."""

    def __init__(self, *a, **k):
        raise RuntimeError("espeak fallback disabled")


espeak.EspeakFallback = _NoEspeak

HERE = Path(__file__).parent
WORK = HERE / "work"
VOICE = "af_heart"
SPEED = 1.08
SR = 24000


def spoken(n: int) -> str:
    """2434 -> 'two thousand four hundred and thirty four' (Kokoro reads digits well enough, but this is clearer)."""
    ones = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
    tens = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()

    def below100(x):
        return ones[x] if x < 20 else tens[x // 10] + ("" if x % 10 == 0 else " " + ones[x % 10])

    parts = []
    if n >= 1000:
        parts.append(below100(n // 1000) + " thousand")
        n %= 1000
    if n >= 100:
        parts.append(ones[n // 100] + " hundred")
        n %= 100
    if n:
        parts.append(("and " if parts else "") + below100(n))
    return " ".join(parts)


def main() -> None:
    summary = json.loads((HERE.parent / "evidence" / "SUMMARY.json").read_text())
    nums = {"regression_tests": spoken(summary["regression_tests"])}
    lines = {k: v.format(**nums) for k, v in json.loads((HERE / "script.json").read_text()).items()}
    (WORK / "voice").mkdir(parents=True, exist_ok=True)
    (WORK / "lines.json").write_text(json.dumps(lines, indent=1, ensure_ascii=False))
    pipe = KPipeline(lang_code="a", repo_id="hexgrad/Kokoro-82M")
    durations = {}
    for key, text in lines.items():
        audio = np.concatenate([chunk[2].numpy() for chunk in pipe(text, voice=VOICE, speed=SPEED)])
        idx = np.where(np.abs(audio) > 0.01)[0]
        audio = audio[max(idx[0] - 240, 0) : idx[-1] + 2400]
        sf.write(WORK / "voice" / f"{key}.wav", audio, SR)
        durations[key] = round(len(audio) / SR, 3)
        print(key, durations[key])
    (WORK / "durations.json").write_text(json.dumps(durations, indent=1))
    words = sum(len(t.split()) for t in lines.values())
    total = sum(durations.values())
    print("TOTAL speech", round(total, 1), "s,", words, "words,", round(words / total * 60), "wpm")


if __name__ == "__main__":
    main()
