# Kiln: a task factory for AI coding agents

Innodata AI Hackathon 2026, **Track 1 (Coding Task Factory)**. Kiln reads a real open-source repository and
produces realistic **feature-development tasks** as Harbor 0.25.x packages. A model or a person may propose a
task; **only deterministic checks decide whether it ships**, and every shipped task carries its own evidence.

Target repository: [pallets/click](https://github.com/pallets/click) at the 8.5.1 release,
base commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` (also in `BASE_COMMIT`).

**Links:** [3.5-minute demo video + solution deck (release v1.0)](https://github.com/TUSHARARORATA/kiln-task-factory/releases/tag/v1.0) · [technical explanation](docs/TECHNICAL.md) · CI: `validate-tasks` workflow (Harbor nop/oracle for all five tasks, offline replay) is green.

**Demo video:** real recordings (a terminal running the nop / oracle / regression checks on a task, the CI replay log, the live GitHub repo and Actions page) plus animated scenes drawn from the evidence files, with an offline Kokoro voice-over and synthesised music. Rebuild it with `python demo/capture.py`, `python demo/tts.py`, `python demo/build_video.py` (needs the packages in `demo/requirements.txt`, ffmpeg and Playwright Chromium).

## The five tasks (`tasks/`)

| Task | Feature | Feature / guard tests | Mutants killed | Student (Gemini lite) solve rate | Difficulty |
|---|---|---|---|---|---|
| `click-int-range-step-001` | `IntRange(step=...)` | 12 / 4 | 30/30 | 3/3 | easy |
| `click-choice-prefix-match-001` | `Choice(prefix_match=True)` | 15 / 4 | 18/18 | 2/3 | medium |
| `click-group-default-command-001` | `Group(default_command=...)` | 18 / 5 | 29/30 | 2/3 | medium |
| `click-option-help-group-001` | `Option(help_group=...)` | 12 / 4 | 15/15 | 2/3 | medium |
| `click-prompt-max-attempts-001` | `click.prompt(max_attempts=...)` | 14 / 4 | 19/19 | 0/3 | hard |

Every task: **nop = 0.0**, **oracle = 1.0** (official Harbor runs, see the `validate-tasks` workflow), identical
across 3 repeats, no regressions in click's 2434 existing tests, tests fail on the newest upstream click (the feature
does not already exist), mutation score at least 60 %. Details: [`docs/TECHNICAL.md`](docs/TECHNICAL.md) and
`evidence/`.

## Who wrote what (full disclosure)

* The pipeline code is original (Python standard library only).
* The five shipped tasks were **drafted by Claude (Anthropic) in the Cursor IDE** and pushed through the same gates
  as model output (`drafts/<slug>/provenance.json`). The automatic Gemini authoring path is implemented too, but the
  free Gemini quota (20 requests/day/model) ran out before a generated task passed all gates; see section 4 of the
  technical document.
* The student attempts that measure difficulty are real calls to `gemini-3.5-flash-lite`, cached in `cache/llm/`.

## How a task is checked

`G0` format, `G1` patch applies and only touches `src/click/`, `G2` nop (feature tests fail, guards pass), `G3` oracle
(everything passes), `G4` full existing suite, `G5` novelty versus newest upstream, `G6` spec (instruction names every
new identifier, does not copy the patch), `G7` mutation testing on the changed lines, `G8` three identical repeat
runs, plus a task-level diversity gate and student calibration.

## Reproduce

```bash
git clone https://github.com/pallets/click.git work/click && git -C work/click checkout "$(cat BASE_COMMIT)"
python -m venv .venv && . .venv/bin/activate
pip install -e work/click pytest==9.2.0 "harbor==0.25.*"    # click must be installed

# 1. offline, no API key: regenerate everything from the cached model answers and compare
KILN_REPLAY=1 python -m kiln run --repo work/click --drafts-dir drafts --count 5 --no-harden \
    --tasks-dir /tmp/tasks --evidence-dir /tmp/evidence && diff -r tasks /tmp/tasks

# 2. re-check the committed tasks (nop, oracle x3, mutation, novelty), no model
python -m kiln verify --repo work/click --upstream-commit "$(python -c "import json;print(json.load(open('evidence/SUMMARY.json'))['upstream']['commit'])")"

# 3. official Harbor checks (needs Docker)
harbor run -p tasks/click-int-range-step-001 -a nop    -k 1 -o jobs/nop    --no-delete -y   # 0.0
harbor run -p tasks/click-int-range-step-001 -a oracle -k 1 -o jobs/oracle --no-delete -y   # 1.0

# 4. live run with a Gemini key (never commit the key)
export GEMINI_API_KEY=...
python -m kiln run --repo work/click --count 5 --drafts-dir drafts
```

GitHub Actions does steps 1 to 3 for every task on a clean runner on each push
(`.github/workflows/validate-tasks.yml`); `baseline.yml` checks that click's own suite passes at the base commit.

## Layout

```
kiln/        the pipeline (llm, repo, ideas, author, gates, mutate, calibrate, package, pipeline, verify)
drafts/      pre-written task drafts + provenance
tasks/       the five Harbor task packages
evidence/    SUMMARY.md/json and one folder per task (gate results, mutation report, calibration, history)
cache/       recorded model answers (replayable) and usage log
harness-check/  hand-written seed task used once to prove the Harbor setup
docs/        technical explanation
```
