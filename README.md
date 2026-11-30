# Kiln: a task factory for AI coding agents

Innodata AI Hackathon 2026, Track 1 (Coding Task Factory). Kiln reads a real open-source
repository and produces realistic feature-development tasks in the Harbor 0.25.x format.

Target repository: [pallets/click](https://github.com/pallets/click)

## Pinned base commit

`BASE_COMMIT` holds the full 40-character hash of the click release we build on (8.5.1).
Every task's `task.toml` must use this same value as `base_commit`.

- Base commit: `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`
- Release: click 8.5.1 (2026-11-05)

## Status

- [x] Base commit pinned, and click's suite verified to pass at that commit
- [x] Clean-room baseline workflow (`.github/workflows/baseline.yml`)
- [ ] Task pipeline (in progress)
- [ ] Validation gates: nop = 0.0, oracle = 1.0
- [ ] 5 distinct tasks + evidence

## Run the baseline check

Runs automatically on every push. To run it by hand: GitHub → Actions → `baseline` → **Run workflow**.
