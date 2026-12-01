=== INSTRUCTION ===
# Add `prefix_match` to `click.Choice`

Command line users like to type short forms: `--mode dep` instead of `--mode deploy`. `click.Choice` only accepts
exact values, so authors have to list every abbreviation by hand. Add opt-in abbreviation matching.

Add a new keyword argument `prefix_match` to `click.Choice`, after `case_sensitive`, so the signature is
`Choice(choices, case_sensitive=True, prefix_match=False)`. The value is stored on the instance as the attribute
`prefix_match`. The default `False` keeps today's behaviour exactly.

## Behaviour

* `prefix_match` must be a `bool`. Any other value (including `None` and `1`) raises
  `TypeError("prefix_match must be a bool.")` when the `Choice` is created.
* With `prefix_match=True`, the value is converted as follows. "Normalized" means the result of
  `Choice.normalize_choice`, so `case_sensitive` and the context's `token_normalize_func` apply to both the typed
  value and the choices exactly as they do today.
  1. If the normalized value equals the normalized form of a choice, that choice is returned (an exact match
     always wins, even when it is also a prefix of another choice).
  2. Otherwise, the choices whose normalized form starts with the normalized value are collected, in the order
     of `choices`. If exactly one choice matches, that original choice object is returned. This works for
     non-string choices such as integers and enum members, which are compared through their normalized strings.
  3. If more than one choice matches, the conversion fails with a normal parameter error (`click.BadParameter`,
     exit code 2 on the command line) with the message `{value!r} is ambiguous, it could be {matches}.`
     where `value` is the value as the user typed it and `matches` are the normalized forms of the matching
     choices, each shown with `repr` and joined with `, ` (for example
     `'de' is ambiguous, it could be 'deploy', 'destroy'.`).
  4. If nothing matches, the existing invalid-choice message is used unchanged.
* An empty value never matches by prefix; it fails with the existing invalid-choice message.
* `Choice.to_info_dict()`, `repr()`, `get_metavar()` and `shell_complete()` do not change.
* Document `prefix_match` in the `Choice` docstring.

Change only files under `src/click/`. Do not modify existing tests. Existing behaviour must not change when the new feature is not used.
=== EDIT src/click/types.py ===
<<<<<<< SEARCH
    :param case_sensitive: Set to false to make choices case
        insensitive. Defaults to true.

    .. versionchanged:: 8.4.0
=======
    :param case_sensitive: Set to false to make choices case
        insensitive. Defaults to true.
    :param prefix_match: Accept a value that is an unambiguous prefix of
        exactly one choice. An exact match always wins, and a prefix that
        matches several choices is an error. Defaults to false.

    .. versionchanged:: 8.4.0
>>>>>>> REPLACE
=== EDIT src/click/types.py ===
<<<<<<< SEARCH
    def __init__(
        self, choices: cabc.Iterable[_ValueT_co], case_sensitive: bool = True
    ) -> None:
        self.choices = tuple(choices)
        self.case_sensitive = case_sensitive
=======
    def __init__(
        self,
        choices: cabc.Iterable[_ValueT_co],
        case_sensitive: bool = True,
        prefix_match: bool = False,
    ) -> None:
        if not isinstance(prefix_match, bool):
            raise TypeError("prefix_match must be a bool.")

        self.choices = tuple(choices)
        self.case_sensitive = case_sensitive
        self.prefix_match = prefix_match
>>>>>>> REPLACE
=== EDIT src/click/types.py ===
<<<<<<< SEARCH
        try:
            return next(
                original
                for original, normalized in normalized_mapping.items()
                if normalized == normed_value
            )
        except StopIteration:
            self.fail(
                self.get_invalid_choice_message(value=value, ctx=ctx),
                param=param,
                ctx=ctx,
            )
=======
        try:
            return next(
                original
                for original, normalized in normalized_mapping.items()
                if normalized == normed_value
            )
        except StopIteration:
            pass

        if self.prefix_match and normed_value:
            matches = [
                (original, normalized)
                for original, normalized in normalized_mapping.items()
                if normalized.startswith(normed_value)
            ]

            if len(matches) == 1:
                return matches[0][0]

            if matches:
                self.fail(
                    _("{value!r} is ambiguous, it could be {matches}.").format(
                        value=value,
                        matches=", ".join(repr(normalized) for _, normalized in matches),
                    ),
                    param=param,
                    ctx=ctx,
                )

        self.fail(
            self.get_invalid_choice_message(value=value, ctx=ctx),
            param=param,
            ctx=ctx,
        )
>>>>>>> REPLACE
=== TEST tests/test_kiln_choice_prefix_match.py ===
from __future__ import annotations

import enum

import click
import pytest
from click.testing import CliRunner

CHOICES = ["build", "deploy", "destroy"]


def convert(choice: click.Choice, value, ctx=None):
    return choice.convert(value, None, ctx)


def message_of(choice: click.Choice, value, ctx=None) -> str:
    with pytest.raises(click.BadParameter) as exc:
        convert(choice, value, ctx)
    return exc.value.message


def test_unique_prefix_returns_the_full_choice():
    c = click.Choice(CHOICES, prefix_match=True)
    assert convert(c, "b") == "build"
    assert convert(c, "dep") == "deploy"
    assert convert(c, "des") == "destroy"


def test_ambiguous_prefix_lists_the_matches_in_choice_order():
    c = click.Choice(CHOICES, prefix_match=True)
    assert message_of(c, "de") == "'de' is ambiguous, it could be 'deploy', 'destroy'."
    assert message_of(c, "d") == "'d' is ambiguous, it could be 'deploy', 'destroy'."


def test_exact_match_beats_longer_choices_with_the_same_prefix():
    c = click.Choice(["test", "testing"], prefix_match=True)
    assert convert(c, "test") == "test"
    assert convert(c, "testi") == "testing"


def test_no_match_keeps_the_invalid_choice_message():
    c = click.Choice(CHOICES, prefix_match=True)
    assert message_of(c, "x") == "'x' is not one of 'build', 'deploy', 'destroy'."


def test_prefix_longer_than_the_choice_does_not_match():
    c = click.Choice(CHOICES, prefix_match=True)
    assert message_of(c, "builds") == "'builds' is not one of 'build', 'deploy', 'destroy'."


def test_empty_value_never_matches_by_prefix():
    c = click.Choice(["a"], prefix_match=True)
    assert message_of(c, "") == "'' is not 'a'."
    d = click.Choice(CHOICES, prefix_match=True)
    assert message_of(d, "") == "'' is not one of 'build', 'deploy', 'destroy'."


def test_case_insensitive_prefix_matching():
    c = click.Choice(CHOICES, case_sensitive=False, prefix_match=True)
    assert convert(c, "DEP") == "deploy"
    assert message_of(c, "DE") == "'DE' is ambiguous, it could be 'deploy', 'destroy'."


def test_case_sensitive_prefix_matching_respects_case():
    c = click.Choice(CHOICES, prefix_match=True)
    assert message_of(c, "DEP") == "'DEP' is not one of 'build', 'deploy', 'destroy'."


def test_token_normalize_func_applies_to_value_and_choices():
    ctx = click.Context(click.Command("x"), token_normalize_func=str.lower)
    c = click.Choice(["Build", "Deploy"], prefix_match=True)
    assert convert(c, "DEP", ctx) == "Deploy"


def test_integer_choices_are_matched_through_their_strings():
    c = click.Choice([10, 20, 21], prefix_match=True)
    assert convert(c, "1") == 10
    assert convert(c, "21") == 21
    assert message_of(c, "2") == "'2' is ambiguous, it could be '20', '21'."


def test_enum_choices_return_the_member():
    class Color(enum.Enum):
        RED = 1
        GREEN = 2
        GREY = 3

    c = click.Choice(Color, prefix_match=True)
    assert convert(c, "R") is Color.RED
    assert convert(c, "GREE") is Color.GREEN
    assert message_of(c, "GR") == "'GR' is ambiguous, it could be 'GREEN', 'GREY'."


def test_command_line_accepts_abbreviation_and_reports_ambiguity():
    @click.command()
    @click.option("--mode", type=click.Choice(CHOICES, prefix_match=True))
    def cli(mode):
        click.echo(mode)

    runner = CliRunner()
    ok = runner.invoke(cli, ["--mode", "dep"])
    assert ok.exit_code == 0
    assert ok.output == "deploy\n"

    bad = runner.invoke(cli, ["--mode", "de"])
    assert bad.exit_code == 2
    assert "Invalid value for '--mode': 'de' is ambiguous, it could be 'deploy', 'destroy'." in bad.output


def test_prefix_match_attribute_defaults_to_false_and_is_stored():
    assert click.Choice(CHOICES).prefix_match is False
    assert click.Choice(CHOICES, prefix_match=True).prefix_match is True


def test_non_bool_prefix_match_raises_type_error():
    for bad in ("yes", 1, None, 0.0):
        with pytest.raises(TypeError, match=r"^prefix_match must be a bool\.$"):
            click.Choice(CHOICES, prefix_match=bad)


def test_info_dict_and_repr_do_not_change():
    c = click.Choice(CHOICES, prefix_match=True)
    assert set(c.to_info_dict()) == {"param_type", "name", "choices", "case_sensitive"}
    assert repr(c) == "Choice(['build', 'deploy', 'destroy'])"
=== TEST tests/test_kiln_choice_prefix_match_guards.py ===
from __future__ import annotations

import click
import pytest
from click.testing import CliRunner

CHOICES = ["build", "deploy", "destroy"]


def test_abbreviations_are_rejected_without_prefix_match():
    c = click.Choice(CHOICES)
    with pytest.raises(click.BadParameter) as exc:
        c.convert("dep", None, None)
    assert exc.value.message == "'dep' is not one of 'build', 'deploy', 'destroy'."


def test_exact_values_still_convert():
    c = click.Choice(CHOICES)
    assert [c.convert(v, None, None) for v in CHOICES] == CHOICES


def test_case_insensitive_exact_match_still_works():
    c = click.Choice(CHOICES, case_sensitive=False)
    assert c.convert("DEPLOY", None, None) == "deploy"


def test_info_dict_metavar_and_completion_are_unchanged():
    c = click.Choice(CHOICES)
    assert set(c.to_info_dict()) == {"param_type", "name", "choices", "case_sensitive"}
    assert repr(c) == "Choice(['build', 'deploy', 'destroy'])"

    @click.command()
    @click.option("--mode", type=c)
    def cli(mode):
        pass

    result = CliRunner().invoke(cli, ["--help"])
    assert "--mode [build|deploy|destroy]" in result.output
    assert [i.value for i in c.shell_complete(click.Context(cli), cli.params[0], "de")] == [
        "deploy",
        "destroy",
    ]
