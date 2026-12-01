=== INSTRUCTION ===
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
=== EDIT src/click/types.py ===
<<<<<<< SEARCH
    If ``clamp`` is enabled, a value outside the range is clamped to the
    boundary instead of failing.

    .. versionchanged:: 8.0
        Added the ``min_open`` and ``max_open`` parameters.
    """

    name = "integer range"
=======
    If ``clamp`` is enabled, a value outside the range is clamped to the
    boundary instead of failing.

    If ``step`` is given, the value must also lie on the grid
    ``base + n * step``, where ``base`` is ``min`` or ``0`` when ``min`` is
    not set. ``step`` must be a positive integer and cannot be combined with
    ``clamp``.

    .. versionchanged:: 8.0
        Added the ``min_open`` and ``max_open`` parameters.
    """

    name = "integer range"

    def __init__(
        self,
        min: int | None = None,
        max: int | None = None,
        min_open: bool = False,
        max_open: bool = False,
        clamp: bool = False,
        step: int | None = None,
    ) -> None:
        if step is not None:
            if isinstance(step, bool) or not isinstance(step, int) or step <= 0:
                raise TypeError("step must be a positive integer.")

            if clamp:
                raise TypeError("Clamping is not supported together with step.")

        super().__init__(
            min=min, max=max, min_open=min_open, max_open=max_open, clamp=clamp
        )
        self.step = step

    def convert(self, value: int, param: Parameter | None, ctx: Context | None) -> int:
        rv = super().convert(value, param, ctx)

        if self.step is not None:
            base = 0 if self.min is None else self.min

            if (rv - base) % self.step != 0:
                if base == 0:
                    message = _("{value} is not a multiple of {step}.").format(
                        value=rv, step=self.step
                    )
                else:
                    message = _(
                        "{value} is not {base} plus a multiple of {step}."
                    ).format(value=rv, base=base, step=self.step)

                self.fail(message, param, ctx)

        return rv
>>>>>>> REPLACE
=== TEST tests/test_kiln_int_range_step.py ===
from __future__ import annotations

import click
import pytest
from click.testing import CliRunner


def convert(rng: click.IntRange, value):
    return rng.convert(value, None, None)


def message_of(rng: click.IntRange, value) -> str:
    with pytest.raises(click.BadParameter) as exc:
        convert(rng, value)
    return exc.value.message


def test_step_accepts_multiples_of_step():
    rng = click.IntRange(step=5)
    assert convert(rng, "0") == 0
    assert convert(rng, "10") == 10
    assert convert(rng, "-15") == -15
    assert convert(rng, 25) == 25


def test_step_rejects_values_off_the_grid_with_multiple_message():
    rng = click.IntRange(step=5)
    assert message_of(rng, "12") == "12 is not a multiple of 5."
    assert message_of(rng, "-3") == "-3 is not a multiple of 5."


def test_grid_is_anchored_at_min():
    rng = click.IntRange(min=3, step=4)
    assert [convert(rng, v) for v in ("3", "7", "11")] == [3, 7, 11]
    assert message_of(rng, "8") == "8 is not 3 plus a multiple of 4."
    assert message_of(rng, "4") == "4 is not 3 plus a multiple of 4."


def test_negative_base_and_negative_grid_points():
    rng = click.IntRange(min=-10, max=10, step=5)
    assert [convert(rng, v) for v in ("-10", "-5", "0", "5", "10")] == [-10, -5, 0, 5, 10]
    assert message_of(rng, "-7") == "-7 is not -10 plus a multiple of 5."


def test_min_zero_uses_the_multiple_message():
    rng = click.IntRange(min=0, step=10)
    assert convert(rng, "30") == 30
    assert message_of(rng, "25") == "25 is not a multiple of 10."


def test_grid_stays_anchored_at_min_when_min_is_open():
    rng = click.IntRange(min=0, min_open=True, max=20, step=5)
    assert convert(rng, "5") == 5
    assert message_of(rng, "6") == "6 is not a multiple of 5."


def test_range_error_wins_over_step_error():
    rng = click.IntRange(min=0, max=10, step=5)
    assert message_of(rng, "12") == "12 is not in the range 0<=x<=10."
    assert message_of(rng, "-5") == "-5 is not in the range 0<=x<=10."


def test_invalid_step_values_raise_type_error():
    for bad in (0, -3, 2.5, True, "5"):
        with pytest.raises(TypeError, match=r"^step must be a positive integer\.$"):
            click.IntRange(step=bad)


def test_step_cannot_be_combined_with_clamp():
    with pytest.raises(TypeError, match=r"^Clamping is not supported together with step\.$"):
        click.IntRange(min=0, max=10, clamp=True, step=2)


def test_step_attribute_and_default():
    assert click.IntRange(step=7).step == 7
    assert click.IntRange(1, 9).step is None


def test_step_one_accepts_every_integer_in_range():
    rng = click.IntRange(min=1, max=5, step=1)
    assert [convert(rng, str(v)) for v in range(1, 6)] == [1, 2, 3, 4, 5]


def test_command_line_reports_step_error_with_exit_code_2():
    @click.command()
    @click.option("--n", type=click.IntRange(min=0, step=10))
    def cli(n):
        click.echo(f"n={n}")

    runner = CliRunner()
    ok = runner.invoke(cli, ["--n", "20"])
    assert ok.exit_code == 0
    assert ok.output.strip() == "n=20"

    bad = runner.invoke(cli, ["--n", "25"])
    assert bad.exit_code == 2
    assert "Invalid value for '--n': 25 is not a multiple of 10." in bad.output
=== TEST tests/test_kiln_int_range_step_guards.py ===
from __future__ import annotations

import click
import pytest
from click.testing import CliRunner


def test_int_range_without_step_is_unchanged():
    rng = click.IntRange(min=1, max=10)
    assert rng.convert("7", None, None) == 7
    with pytest.raises(click.BadParameter) as exc:
        rng.convert("11", None, None)
    assert exc.value.message == "11 is not in the range 1<=x<=10."


def test_int_range_info_dict_and_repr_unchanged():
    rng = click.IntRange(min=1, max=10, clamp=True)
    assert set(rng.to_info_dict()) == {
        "param_type", "name", "min", "max", "min_open", "max_open", "clamp",
    }
    assert repr(rng) == "<IntRange 1<=x<=10 clamped>"


def test_clamping_still_works_without_step():
    rng = click.IntRange(min=0, max=10, clamp=True)
    assert rng.convert("99", None, None) == 10
    assert rng.convert("-4", None, None) == 0


def test_command_line_range_error_is_unchanged():
    @click.command()
    @click.option("--n", type=click.IntRange(0, 5))
    def cli(n):
        click.echo(n)

    result = CliRunner().invoke(cli, ["--n", "9"])
    assert result.exit_code == 2
    assert "9 is not in the range 0<=x<=5." in result.output
