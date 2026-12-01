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
