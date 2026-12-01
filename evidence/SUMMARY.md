# Kiln run summary

- base commit: `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` (click 8.5.1)
- upstream commit used by the novelty gate: `08b803cf32ceb2ae6a772c62d5da42757a897d44`
- existing tests used as regression set: 2433
- tasks shipped: **5 / 5**, ideas proposed: 0, ideas rejected: 0
- authoring of the shipped tasks: pre-written drafts (Claude (Anthropic), written interactively in the Cursor IDE (2026-12-01))
- student (difficulty calibration) model: `gemini-3.5-flash-lite`

| task | area | source | feature tests | guards | mutants killed | student solve rate | difficulty | hardened |
|---|---|---|---|---|---|---|---|---|
| `click-choice-prefix-match-001` | types | Claude (Anthropic), written interactively in the Cursor IDE (2026-12-01), verified by Kiln gates | 15 | 4 | 18/18 (100%) | 2/3 | medium | False |
| `click-group-default-command-001` | core | Claude (Anthropic), written interactively in the Cursor IDE (2026-12-01), verified by Kiln gates | 18 | 5 | 29/30 (97%) | 2/3 | medium | False |
| `click-int-range-step-001` | types | Claude (Anthropic), written interactively in the Cursor IDE (2026-12-01), verified by Kiln gates | 12 | 4 | 30/30 (100%) | 3/3 | easy | False |
| `click-option-help-group-001` | core | Claude (Anthropic), written interactively in the Cursor IDE (2026-12-01), verified by Kiln gates | 12 | 4 | 15/15 (100%) | 2/3 | medium | False |
| `click-prompt-max-attempts-001` | termui | Claude (Anthropic), written interactively in the Cursor IDE (2026-12-01), verified by Kiln gates | 14 | 4 | 19/19 (100%) | 0/3 | hard | False |

## Token usage (every real API call since the log started, including early failed experiments; see cache/usage.jsonl)

- `gemini-3-flash-preview`: 19 calls, 479,546 prompt tokens, 49,379 output tokens, 311 thinking tokens
- `gemini-3.5-flash-lite`: 67 calls, 2,068,683 prompt tokens, 121,309 output tokens, 228,343 thinking tokens
- `gemini-3.5-flash`: 1 calls, 51,108 prompt tokens, 2,112 output tokens, 10,469 thinking tokens
