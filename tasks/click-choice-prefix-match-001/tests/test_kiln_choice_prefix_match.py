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
