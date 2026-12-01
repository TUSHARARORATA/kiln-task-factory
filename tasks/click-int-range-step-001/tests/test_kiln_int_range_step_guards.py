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
