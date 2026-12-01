from __future__ import annotations

import click
from click.testing import CliRunner


def build(**kwargs):
    @click.group(**kwargs)
    def cli():
        click.echo("group")

    @cli.command()
    def one():
        click.echo("one")

    @cli.command()
    def two():
        click.echo("two")

    return cli


def test_group_without_default_shows_help_on_no_arguments():
    result = CliRunner().invoke(build(), [])
    assert "Usage:" in result.output
    assert "group" not in result.output.replace("Usage", "")


def test_unknown_command_still_fails_without_default():
    result = CliRunner().invoke(build(), ["bogus"])
    assert result.exit_code == 2
    assert "No such command 'bogus'." in result.output


def test_plain_group_metavar_is_unchanged():
    cli = build()
    assert cli.subcommand_metavar == "COMMAND [ARGS]..."
    assert cli.no_args_is_help is True


def test_invoke_without_command_still_runs_only_group_callback():
    result = CliRunner().invoke(build(invoke_without_command=True), [])
    assert result.exit_code == 0
    assert result.output == "group\n"


def test_chain_mode_still_runs_all_commands():
    result = CliRunner().invoke(build(chain=True), ["one", "two"])
    assert result.exit_code == 0
    assert result.output == "group\none\ntwo\n"
