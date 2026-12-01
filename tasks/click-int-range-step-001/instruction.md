# Add a `step` option to `click.IntRange`

`click.IntRange` limits an integer option to a range, but there is no way to say that the value must also be a
multiple of some unit. CLI authors often need this: a port that is a multiple of 10, a percentage in steps of 5,
a buffer size aligned to 4. Today they have to write a custom callback.

Add a new keyword argument `step` to `click.IntRange`.

## Behaviour

* `click.IntRange(min=None, max=None, min_open=False, max_open=False, clamp=False, step=None)`. The default
  `step=None` keeps today's behaviour exactly. The value is stored on the instance as the attribute `step`.
* `step` must be an `int` greater than zero. `bool` values are not accepted. Anything else (zero, negative numbers,
  floats, booleans, strings) raises `TypeError("step must be a positive integer.")` when the `IntRange` is created.
* `step` cannot be combined with `clamp=True`. Creating such an `IntRange` raises
  `TypeError("Clamping is not supported together with step.")`.
* With a `step`, an accepted value must lie on the grid `base + n * step` for any integer `n` (negative `n` allowed).
  `base` is `min` when `min` is set, otherwise `0`. The grid is anchored at `min` even when `min_open=True`.
* The existing range check runs first. A value outside the range still fails with the existing message
  `"{value} is not in the range {range}."`, never with a step message.
* A value inside the range but off the grid fails with a normal parameter error (`click.BadParameter`, exit code 2
  on the command line) using one of two messages:
  * when `base` is `0`: `"{value} is not a multiple of {step}."`
  * otherwise: `"{value} is not {base} plus a multiple of {step}."`

  For example `IntRange(min=3, step=4)` accepts 3, 7, 11 and rejects 8 with `"8 is not 3 plus a multiple of 4."`.
* `IntRange.to_info_dict()` and `repr()` do not change, and `click.FloatRange` is not affected.
* Document `step` in the `IntRange` docstring.

Change only files under `src/click/`. Do not modify existing tests. Existing behaviour must not change when the new feature is not used.
