from __future__ import annotations

import click
import pytest
from click.testing import CliRunner


def run_prompt(text_input, **kwargs):
    kwargs.setdefault("type", int)

    @click.command()
    def cli():
        value = click.prompt("Age", **kwargs)
        click.echo(f"got {value}")

    return CliRunner().invoke(cli, input=text_input)


def test_valid_answer_before_the_limit_succeeds():
    result = run_prompt("a\nb\n7\n", max_attempts=3)
    assert result.exit_code == 0
    assert result.output.endswith("got 7\n")
    assert result.output.count("is not a valid integer") == 2


def test_limit_reached_raises_usage_error():
    result = run_prompt("a\nb\nc\n7\n", max_attempts=3)
    assert result.exit_code == 2
    assert "Too many invalid attempts (3)." in result.output
    assert "got" not in result.output


def test_last_error_line_is_printed_and_no_more_input_is_read():
    result = run_prompt("a\nb\nc\n7\n", max_attempts=3)
    assert result.output.count("is not a valid integer") == 3
    assert result.output.count("Age: ") == 3


def test_max_attempts_one_fails_on_first_rejected_value():
    result = run_prompt("x\n5\n", max_attempts=1)
    assert result.exit_code == 2
    assert "Too many invalid attempts (1)." in result.output


def test_max_attempts_one_allows_a_valid_first_answer():
    result = run_prompt("5\n", max_attempts=1)
    assert result.exit_code == 0
    assert result.output.endswith("got 5\n")


def test_confirmation_mismatch_counts_as_failed_attempt():
    result = run_prompt("a\nb\na\nc\nz\nz\n", type=str, confirmation_prompt=True, max_attempts=2)
    assert result.exit_code == 2
    assert result.output.count("The two entered values do not match.") == 2
    assert "Too many invalid attempts (2)." in result.output


def test_confirmation_success_within_limit():
    result = run_prompt("a\nb\nx\nx\n", type=str, confirmation_prompt=True, max_attempts=2)
    assert result.exit_code == 0
    assert result.output.endswith("got x\n")


def test_validation_failures_and_mismatches_share_one_counter():
    result = run_prompt("a\n5\n6\n7\n7\n", confirmation_prompt=True, max_attempts=2)
    assert result.exit_code == 2
    assert "Too many invalid attempts (2)." in result.output
    assert "got" not in result.output


def test_empty_answers_without_default_count_as_failed_attempts():
    result = run_prompt("\n\nbob\n", type=str, max_attempts=2)
    assert result.exit_code == 2
    assert "Too many invalid attempts (2)." in result.output


def test_one_empty_answer_without_default_is_survivable():
    result = run_prompt("\nbob\n", type=str, max_attempts=2)
    assert result.exit_code == 0
    assert result.output.endswith("got bob\n")


def test_empty_answer_with_default_is_never_a_failed_attempt():
    result = run_prompt("\n", type=int, default=4, max_attempts=1)
    assert result.exit_code == 0
    assert result.output.endswith("got 4\n")


def test_max_attempts_is_the_last_parameter_and_defaults_to_none():
    import inspect

    params = inspect.signature(click.prompt).parameters
    assert list(params)[-1] == "max_attempts"
    assert params["max_attempts"].default is None


def test_none_means_unlimited():
    result = run_prompt("a\nb\nc\nd\ne\nf\n9\n", max_attempts=None)
    assert result.exit_code == 0
    assert result.output.endswith("got 9\n")


def test_invalid_max_attempts_values_raise_value_error_immediately():
    for bad in (0, -2, 1.5, True, "3"):
        with pytest.raises(ValueError, match=r"^max_attempts must be a positive integer\.$"):
            click.prompt("x", max_attempts=bad)
