# Kiln technical explanation

Innodata AI Hackathon 2026, Track 1 (Coding Task Factory). Author: Tushar Arora (solo).
Target repository: [pallets/click](https://github.com/pallets/click), base commit
`cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` (the 8.5.1 release).

## 1. What Kiln is

Kiln turns a real open-source repository into **new-feature tasks** for AI coding agents, in the Harbor 0.25.x
package format. The core idea: **a model (or a person) may propose a task, but only deterministic code decides
whether it ships.** Every task that leaves Kiln has passed the same ten automatic checks and carries its own
evidence.

```
click @ base commit
   │  export + run click's own suite twice  → regression set (2434 stable tests)
   ▼
candidate task  ← (a) pre-written draft from drafts/    (b) model-authored (Gemini): ideas.py + author.py + repair loop
   │  one text file: instruction + reference edits + new tests
   ▼
GATES (gates.py, mutate.py)          G0 format   G1 patch   G2 nop   G3 oracle   G4 regression
   │                                 G5 novelty  G6 spec    G7 mutation   G8 repeat   + task-level diversity
   ▼
CALIBRATION (calibrate.py)           a small student model attempts the task 3×; solve rate → task.toml
   ▼
PACKAGE (package.py)                 instruction.md, task.toml, environment/, solution/, tests/ + evidence/
   ▼
CI (validate-tasks.yml)              official Harbor nop = 0.0 and oracle = 1.0 on a clean runner, plus offline replay
```

## 2. The gates (all in `kiln/`)

| Gate | Check | Why |
|---|---|---|
| G0 format | draft parses: instruction, edits, ≥1 test file | malformed model output never reaches the checks |
| G1 patch | edits apply exactly (SEARCH text occurs once), only under `src/click/`, ≤ 220 added lines | solution must be a clean, reviewable patch that cannot touch tests |
| G2 nop | with no solution: feature tests **fail**, guard tests **pass** | proves the tests test the new behaviour and the guards protect old behaviour |
| G3 oracle | with the reference patch: every feature and guard test passes (≥ 6 feature, ≥ 2 guard) | proves the task is solvable |
| G4 regression | the full existing click suite (2434 tests that pass on the base commit, run twice) still passes | any regression gives reward 0 |
| G5 novelty | the feature tests must **fail on the newest upstream click** (`08b803cf32ce`); rejected if ≥ 50 % pass | the feature must not already exist upstream |
| G6 spec | every new public name is named in the instruction; no solution lines copied verbatim (exact error-message strings are allowed because they are part of the contract); 100–700 words; points at `src/click` | the task must be solvable from the text and must not leak the patch |
| G7 mutation | AST mutants (comparison swaps, and/or, negation removal, constant ±1, return None, statement deletion) are planted in **only the changed lines** of the reference solution; ≥ 60 % must be killed by the tests, ≥ 6 valid mutants | proves the tests would catch a wrong implementation |
| G8 repeat | 3× nop and 3× oracle plus the full suite give identical results | no flaky tests |
| diversity | tasks must touch different functions and use clearly different wording | 5 substantively different tasks |

**Calibration.** `gemini-3.5-flash-lite` attempts every task three times (it first picks files to read, then
produces edits, with one repair round that sees test failures). The same grader as Harbor's verifier scores it. The
solve rate (0/3 … 3/3) and a difficulty label are written into `task.toml`. A task that a small model solves 3/3
would be sent back once for hardening (`--harden`, implemented, not triggered in this run because it needs the
author model; see section 5).

**Reward rule (as in the guide).** Any regression → 0.0; otherwise the share of feature tests that pass. Grading
runs in a fresh container (`environment_mode = "separate"`) where only the agent's `src/click` is copied in, so the
agent cannot edit the tests it is graded with.

## 3. The five tasks

| Task | Area | Feature | Feature / guard tests | Mutants killed | Student (Gemini lite) | Difficulty |
|---|---|---|---|---|---|---|
| `click-int-range-step-001` | types | `IntRange(step=…)`, values on a grid anchored at `min` | 12 / 4 | 30/30 (100 %) | 3/3 | easy |
| `click-choice-prefix-match-001` | types | `Choice(prefix_match=True)`, unambiguous abbreviations | 15 / 4 | 18/18 (100 %) | 2/3 | medium |
| `click-group-default-command-001` | core | `Group(default_command=…)` routing | 18 / 5 | 29/30 (97 %) | 2/3 | medium |
| `click-option-help-group-001` | core | `Option(help_group=…)` titled help sections | 12 / 4 | 15/15 (100 %) | 2/3 | medium |
| `click-prompt-max-attempts-001` | termui | `click.prompt(max_attempts=…)` | 14 / 4 | 19/19 (100 %) | 0/3 | hard |

The real numbers for a run are always in `evidence/SUMMARY.md` and `evidence/<task>/`.

**Variation strategy.** The five tasks touch three source files (`types.py`, `core.py`, `termui.py`) and six
different functions; no two tasks change the same function (this is enforced by the diversity gate; an earlier
candidate that also edited `Option.__init__` was replaced for exactly that reason). They exercise different skills:
type conversion and exact error messages, routing logic with several edge cases, help-page rendering, interactive
input with counters, and cross-cutting validation. Difficulty ranges from solved 3/3 to solved 0/3.

## 4. Models and tools (declared)

| Role | Tool / model |
|---|---|
| Pipeline code | written with the Cursor IDE and its AI assistant (Claude, Anthropic) |
| **Authoring of the 5 shipped tasks** (instruction, reference edits, tests) | **Claude (Anthropic), interactively in the Cursor IDE, 1 Dec 2026**. Stored in `drafts/<slug>/draft.md` with `provenance.json`. They went through exactly the same gates as model output. |
| Student / difficulty calibration | Gemini API, `gemini-3.5-flash-lite` (real calls, cached in `cache/llm/`) |
| Idea proposal and automatic authoring (code path) | Gemini API, `gemini-3-flash-preview` (fallbacks `gemini-3.5-flash`, `gemini-3.1-pro-preview`) via `kiln/ideas.py`, `kiln/author.py` |
| Task runner / validation | Harbor 0.25.x, Docker, pytest 9.2.0, GitHub Actions |

**Why the shipped drafts were not written by Gemini.** Kiln's automatic Gemini authoring path is fully implemented
and was run end to end during development (drafts were generated, repaired up to three times, and rejected by the
gates when the tests were wrong). The free Gemini tier allows only 20 requests per day per model, which ran out before a
generated task passed all gates. Rather than lower the bar, the drafting step was done by a coding assistant and
pushed through the identical gates. `kiln run --drafts-dir drafts` verifies drafts first and uses the model only
for what is missing. To use the fully automatic path, run `kiln run` without `--drafts-dir` and with an API key that
has quota; no code changes are needed.

## 5. Assumptions and honest limits

* **The student model is small.** `gemini-3.5-flash-lite` solves three of the five tasks at least twice. Solve rate
  from three attempts is a rough signal, not a benchmark. The labels are `easy` (3/3), `medium` (1–2/3), `hard` (0/3).
* **Hardening was not triggered.** The one 3/3 task (`int-range-step`) was kept as the "easy" end of the range
  instead of being hardened, because hardening asks the author model for a stricter variant (needs API quota).
* **Mutation testing is AST-based and simple.** It checks only the lines the solution changes, with eight mutation
  kinds. A surviving mutant is reported (one in `group-default-command`: an unused-argument statement removal).
* **Platform note.** Task images install `less` because click's own pager tests need it; this was found by the
  clean-room Harbor run (24 tests failed in the minimal image) and fixed in the Dockerfile template.
* **Determinism.** Model answers are cached by hash (`cache/llm/`). `KILN_REPLAY=1` re-runs the whole pipeline
  offline from the cache and reproduces `tasks/` byte for byte (checked in CI).
* All tasks are *feature additions* to a public library, written to be solved from the instruction alone; the
  instruction names every new public identifier and every exact message the tests check.

## 6. Reused components

click (BSD-3-Clause, tests and code are the task substrate), Harbor, Docker, pytest, the Gemini REST API (called
with the Python standard library only, no SDK). The pipeline's own code is original. No code from other hackathon
entries was used.

## 7. Reproduce

```bash
git clone https://github.com/pallets/click.git work/click && git -C work/click checkout $(cat BASE_COMMIT)
pip install -e work/click pytest==9.2.0 "harbor==0.25.*"   # click must be installed (one of its tests reads its installed version)

# Offline, no API key: regenerate every task from the cached model answers and compare
KILN_REPLAY=1 python -m kiln run --repo work/click --drafts-dir drafts --count 5 --no-harden \
    --tasks-dir /tmp/tasks --evidence-dir /tmp/evidence && diff -r tasks /tmp/tasks

# Re-check the committed tasks (nop = 0, oracle = 1.0 three times, mutation, novelty) without any model
python -m kiln verify --repo work/click --upstream-commit $(python -c "import json;print(json.load(open('evidence/SUMMARY.json'))['upstream']['commit'])")

# Official Harbor checks for one task
harbor run -p tasks/click-int-range-step-001 -a nop    -k 1 -o jobs/nop    --no-delete -y   # expect 0.0
harbor run -p tasks/click-int-range-step-001 -a oracle -k 1 -o jobs/oracle --no-delete -y   # expect 1.0

# Live run with a Gemini key (adds model-authored tasks and new student attempts)
export GEMINI_API_KEY=...   # never commit this
python -m kiln run --repo work/click --count 5 --drafts-dir drafts
```

The workflow `.github/workflows/validate-tasks.yml` does the Harbor checks for every task and the offline replay on a
clean GitHub-hosted runner on every push.
