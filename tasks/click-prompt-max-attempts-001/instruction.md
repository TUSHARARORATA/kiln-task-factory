# Add `max_attempts` to `click.prompt`

`click.prompt` keeps asking until the user gives a valid answer. In scripts that are fed from a pipe, or when the
user is simply stuck, this can loop forever. Add a limit.

Add a new keyword argument `max_attempts` to `click.prompt`, placed at the very end of the signature (after
`show_choices`) so existing positional calls keep working. It must be added to both `@overload` signatures and to
the implementation, and documented in the docstring. The default `None` keeps today's behaviour: unlimited tries.

## What counts as a failed attempt

Each of these is one failed attempt:

1. The typed answer is rejected by the type conversion or `value_proc` (the existing `Error: ...` line is still
   printed).
2. The confirmation answer does not match the first answer when `confirmation_prompt` is used (the existing
   `Error: The two entered values do not match.` line is still printed).
3. The user submits an empty answer while no `default` is set. Nothing is printed for this one, exactly as today.

A successful answer ends the prompt. An empty answer when a `default` exists is accepted as before and is never a
failed attempt. The failed attempts are counted across the whole call to `click.prompt`, not per kind.

## Behaviour

* After the `max_attempts`-th failed attempt, `click.prompt` stops asking and raises
  `click.UsageError` with the message `Too many invalid attempts (N).` where `N` is the value of `max_attempts`.
  The error line of that last failed attempt, if any, has already been printed before the exception is raised, and
  no further input is read.
* With `max_attempts=3`, two failures followed by a valid answer succeed. Three failures raise. With
  `max_attempts=1` the first failure raises.
* `max_attempts` must be a positive `int`. Zero, negative numbers, floats, booleans and strings raise
  `ValueError("max_attempts must be a positive integer.")` as soon as `click.prompt` is called, before anything is
  displayed or read. `None` means unlimited.
* Nothing else about the prompt (text, default display, hidden input, choices) changes.

Change only files under `src/click/`. Do not modify existing tests. Existing behaviour must not change when the new feature is not used.
