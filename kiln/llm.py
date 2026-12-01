"""Gemini client used by Kiln.

Design goals
- Zero third-party dependencies (stdlib only).
- The API key is read from the GEMINI_API_KEY environment variable and is never logged.
- Every response is cached on disk (cache/llm/<hash>.json). A cached run can be replayed with
  KILN_REPLAY=1 without any API key: this is what makes the pipeline repeatable for judges.
- Transient errors (429/500/503) are retried; if the preferred model stays overloaded the client falls
  back to the next model in a declared chain. The cache is keyed by the PREFERRED model so replays never
  depend on which fallback happened to answer; the model that really answered is recorded next to the answer.
- Token usage of every real call is appended to cache/usage.jsonl so cost can be reported.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

API_ROOT = "https://generativelanguage.googleapis.com/v1beta/models"
ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = Path(os.environ.get("KILN_CACHE_DIR", ROOT / "cache"))

# Models are declared in docs/TECHNICAL.md. Authoring uses a stronger model, the calibration
# "student" uses a lighter one so that solve rates are informative.
AUTHOR_MODEL = os.environ.get("KILN_AUTHOR_MODEL", "gemini-3-flash-preview")
SOLVER_MODEL = os.environ.get("KILN_SOLVER_MODEL", "gemini-3.5-flash-lite")
AUTHOR_FALLBACKS = [
    m for m in os.environ.get(
        "KILN_AUTHOR_FALLBACKS", "gemini-3.5-flash,gemini-3.1-pro-preview"
    ).split(",") if m
]
SOLVER_FALLBACKS = [m for m in os.environ.get("KILN_SOLVER_FALLBACKS", "gemini-3.1-flash-lite").split(",") if m]


class LLMError(RuntimeError):
    pass


class QuotaExhausted(LLMError):
    """Every model in the chain has used up its daily quota (free tier). Retrying will not help."""


_exhausted: set[str] = set()


def _replay() -> bool:
    return os.environ.get("KILN_REPLAY") == "1"


def _cache_key(model: str, system: str, prompt: str, temperature: float, salt: str) -> str:
    raw = json.dumps([model, system, prompt, temperature, salt], ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


# Thinking tokens count against the output budget, so unbounded "thinking" can truncate the real answer.
# Different Gemini generations expose different knobs; we try them in order and remember what works.
_BUDGETS = {"low": 4096, "high": 20000}
_think_choice: dict[tuple[str, str], int] = {}


def _variants(level: str) -> list[dict | None]:
    return [{"thinkingLevel": level}, {"thinkingBudget": _BUDGETS[level]}, None]


def _call(model: str, body: dict, api_key: str, tries: int, level: str) -> tuple[dict | None, str, bool]:
    """One model, up to `tries` attempts. Returns (payload, last_error, fatal)."""
    last = ""
    variants = _variants(level)
    for attempt in range(tries):
        vi = _think_choice.get((model, level), 0)
        b = json.loads(json.dumps(body))
        if variants[vi]:
            b["generationConfig"]["thinkingConfig"] = variants[vi]
        data = json.dumps(b).encode("utf-8")
        req = urllib.request.Request(
            f"{API_ROOT}/{model}:generateContent",
            data=data,
            headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        )
        try:
            with urllib.request.urlopen(req, timeout=420) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            msg = err.read().decode("utf-8", "replace")[:300]
            last = f"{model} HTTP {err.code}: {msg}"
            if err.code == 429 and ("per day" in msg.lower() or "perday" in msg.lower() or "limit: 0" in msg):
                _exhausted.add(model)  # daily quota gone: do not waste time retrying this model
                return None, last, False
            if err.code in (429, 500, 502, 503, 504):
                time.sleep(min(30, 3 * 2**attempt))
                continue
            if err.code == 404:  # model retired or unknown: try the next model in the chain
                return None, last, False
            if err.code == 400 and vi < len(variants) - 1 and "think" in msg.lower():
                _think_choice[(model, level)] = vi + 1  # this model does not accept that thinking knob
                continue
            return None, last, True
        except (urllib.error.URLError, TimeoutError, ConnectionError) as err:
            last = f"{model} network: {err}"
            time.sleep(min(30, 3 * 2**attempt))
            continue
        cands = payload.get("candidates") or []
        if not cands or "content" not in cands[0] or "parts" not in cands[0]["content"]:
            last = f"{model} empty answer"
            time.sleep(3)
            continue
        text = "".join(p.get("text", "") for p in cands[0]["content"]["parts"] if not p.get("thought"))
        if not text.strip():
            last = f"{model} blank text"
            time.sleep(3)
            continue
        return payload, "", False
    return None, last, False


def generate(
    prompt: str,
    *,
    model: str = AUTHOR_MODEL,
    system: str = "",
    temperature: float = 0.4,
    salt: str = "",
    label: str = "",
    max_output_tokens: int = 65536,
    cycles: int = 4,
    thinking: str = "low",
) -> str:
    """Return the model's text answer. `salt` lets callers force a fresh sample (e.g. attempt 2).
    `thinking` ("low" or "high") caps how long the model reasons before answering."""
    key = _cache_key(model, system + f"|think={thinking}", prompt, temperature, salt)
    path = CACHE_DIR / "llm" / f"{key}.json"
    if path.exists():
        return json.loads(path.read_text("utf-8"))["text"]
    if _replay():
        raise LLMError(f"replay mode: no cached response for {label or key[:12]}")

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise LLMError("GEMINI_API_KEY is not set (and no cached response exists for this prompt)")

    body: dict = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": temperature, "maxOutputTokens": max_output_tokens},
    }
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}

    chain = [model] + [m for m in (AUTHOR_FALLBACKS if model == AUTHOR_MODEL else SOLVER_FALLBACKS) if m != model]
    last = ""
    for cycle in range(cycles):
        live = [m for m in chain if m not in _exhausted]
        if not live:
            raise QuotaExhausted(f"daily quota exhausted for all models in {chain}; last error: {last}")
        for m in live:
            payload, err, fatal = _call(m, body, api_key, tries=3, level=thinking)
            if fatal:
                raise LLMError(err)
            if payload is None:
                last = err or last
                continue
            cands = payload["candidates"][0]["content"]["parts"]
            text = "".join(p.get("text", "") for p in cands if not p.get("thought"))
            usage = payload.get("usageMetadata", {})
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                json.dumps({"model": model, "served_by": m, "label": label, "text": text}, ensure_ascii=False), "utf-8"
            )
            with open(CACHE_DIR / "usage.jsonl", "a", encoding="utf-8") as fh:
                fh.write(
                    json.dumps(
                        {
                            "model": m,
                            "requested": model,
                            "label": label,
                            "prompt_tokens": usage.get("promptTokenCount", 0),
                            "output_tokens": usage.get("candidatesTokenCount", 0),
                            "thought_tokens": usage.get("thoughtsTokenCount", 0),
                        }
                    )
                    + "\n"
                )
            return text
        time.sleep(min(60, 10 * (cycle + 1)))
    raise LLMError(f"gave up after {cycles} cycles over {chain}: {last}")


def usage_summary() -> dict:
    """Total tokens per model that actually answered (from cache/usage.jsonl)."""
    out: dict = {}
    path = CACHE_DIR / "usage.jsonl"
    if not path.exists():
        return out
    for line in path.read_text("utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        agg = out.setdefault(row["model"], {"calls": 0, "prompt_tokens": 0, "output_tokens": 0, "thought_tokens": 0})
        agg["calls"] += 1
        for k in ("prompt_tokens", "output_tokens", "thought_tokens"):
            agg[k] += row.get(k, 0)
    return out
