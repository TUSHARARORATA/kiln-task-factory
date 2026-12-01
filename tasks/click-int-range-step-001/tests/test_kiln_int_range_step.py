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
