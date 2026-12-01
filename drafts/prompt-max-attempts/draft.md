=== INSTRUCTION ===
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
=== EDIT src/click/termui.py ===
<<<<<<< SEARCH
    show_choices: bool = True,
) -> str: ...
=======
    show_choices: bool = True,
    max_attempts: int | None = None,
) -> str: ...
>>>>>>> REPLACE
=== EDIT src/click/termui.py ===
<<<<<<< SEARCH
    show_choices: bool = True,
) -> V: ...
=======
    show_choices: bool = True,
    max_attempts: int | None = None,
) -> V: ...
>>>>>>> REPLACE
=== EDIT src/click/termui.py ===
<<<<<<< SEARCH
    show_choices: bool = True,
) -> V:
    """Prompts a user for input.  This is a convenience function that can
=======
    show_choices: bool = True,
    max_attempts: int | None = None,
) -> V:
    """Prompts a user for input.  This is a convenience function that can
>>>>>>> REPLACE
=== EDIT src/click/termui.py ===
<<<<<<< SEARCH
                         prompt will be "Group by (day, week): ".

    .. versionchanged:: 8.5.0
=======
                         prompt will be "Group by (day, week): ".
    :param max_attempts: Stop after this many failed attempts by raising
        :exc:`UsageError`. A failed attempt is a rejected value, a
        confirmation mismatch, or an empty answer when there is no default.
        ``None`` asks until a valid value is given.

    .. versionchanged:: 8.5.0
>>>>>>> REPLACE
=== EDIT src/click/termui.py ===
<<<<<<< SEARCH
    def prompt_func(text: str) -> str:
        f = hidden_prompt_func if hide_input else visible_prompt_func
=======
    if max_attempts is not None and (
        isinstance(max_attempts, bool)
        or not isinstance(max_attempts, int)
        or max_attempts <= 0
    ):
        raise ValueError("max_attempts must be a positive integer.")

    failures = 0

    def _register_failure() -> None:
        nonlocal failures
        failures += 1

        if max_attempts is not None and failures >= max_attempts:
            raise UsageError(
                _("Too many invalid attempts ({max_attempts}).").format(
                    max_attempts=max_attempts
                )
            )

    def prompt_func(text: str) -> str:
        f = hidden_prompt_func if hide_input else visible_prompt_func
>>>>>>> REPLACE
=== EDIT src/click/termui.py ===
<<<<<<< SEARCH
                value = t.cast("str", default)
                break
        try:
            result = value_proc(value)
        except UsageError as e:
            message = _mask_hidden_input(e.message, value) if hide_input else e.message
            echo(_("Error: {message}").format(message=message), err=err)
            continue
=======
                value = t.cast("str", default)
                break
            _register_failure()
        try:
            result = value_proc(value)
        except UsageError as e:
            message = _mask_hidden_input(e.message, value) if hide_input else e.message
            echo(_("Error: {message}").format(message=message), err=err)
            _register_failure()
            continue
>>>>>>> REPLACE
=== EDIT src/click/termui.py ===
<<<<<<< SEARCH
        echo(_("Error: The two entered values do not match."), err=err)
=======
        echo(_("Error: The two entered values do not match."), err=err)
        _register_failure()
>>>>>>> REPLACE
=== TEST tests/test_kiln_prompt_max_attempts.py ===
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
=== TEST tests/test_kiln_prompt_max_attempts_guards.py ===
from __future__ import annotations

import inspect

import click
from click.testing import CliRunner


def test_prompt_signature_keeps_existing_order_and_adds_max_attempts_last():
    names = list(inspect.signature(click.prompt).parameters)
    assert names[:10] == [
        "text", "default", "hide_input", "confirmation_prompt", "type",
        "value_proc", "prompt_suffix", "show_default", "err", "show_choices",
    ]


def test_retries_are_still_unlimited_by_default():
    @click.command()
    def cli():
        click.echo(click.prompt("N", type=int))

    result = CliRunner().invoke(cli, input="a\nb\nc\nd\n3\n")
    assert result.exit_code == 0
    assert result.output.endswith("3\n")


def test_default_is_still_used_on_empty_answer():
    @click.command()
    def cli():
        click.echo(click.prompt("Name", default="anon"))

    result = CliRunner().invoke(cli, input="\n")
    assert result.output == "Name [anon]: \nanon\n"


def test_confirmation_mismatch_message_is_unchanged():
    @click.command()
    def cli():
        click.echo(click.prompt("Pw", confirmation_prompt=True))

    result = CliRunner().invoke(cli, input="a\nb\nq\nq\n")
    assert "Error: The two entered values do not match." in result.output
    assert result.output.endswith("q\n")
