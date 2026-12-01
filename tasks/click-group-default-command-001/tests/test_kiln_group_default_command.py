from __future__ import annotations

import click
import pytest
from click.testing import CliRunner


def make_cli(log=None, **kwargs):
    log = [] if log is None else log

    @click.group(**kwargs)
    @click.option("--tag", default="none")
    def cli(tag):
        log.append(f"group:{tag}")

    @cli.command()
    def status():
        click.echo("status")
        return "status-result"

    @cli.command()
    @click.argument("name", required=False, default="world")
    @click.option("--loud", is_flag=True)
    def greet(name, loud):
        message = f"hello {name}"
        click.echo(message.upper() if loud else message)
        return "greet-result"

    return cli, log


def run(cli, args):
    return CliRunner().invoke(cli, args)


def test_no_arguments_runs_the_default_command():
    cli, _ = make_cli(default_command="greet")
    result = run(cli, [])
    assert result.exit_code == 0
    assert result.output == "hello world\n"


def test_registered_command_wins_over_default():
    cli, _ = make_cli(default_command="greet")
    result = run(cli, ["status"])
    assert result.exit_code == 0
    assert result.output == "status\n"


def test_unmatched_first_argument_goes_to_default_command():
    cli, _ = make_cli(default_command="greet")
    result = run(cli, ["bob"])
    assert result.exit_code == 0
    assert result.output == "hello bob\n"


def test_default_command_receives_its_own_options():
    cli, _ = make_cli(default_command="greet")
    result = run(cli, ["bob", "--loud"])
    assert result.exit_code == 0
    assert result.output == "HELLO BOB\n"


def test_group_callback_and_options_still_run_first():
    cli, log = make_cli(default_command="greet")
    result = run(cli, ["--tag", "x"])
    assert result.exit_code == 0
    assert log == ["group:x"]
    assert result.output == "hello world\n"


def test_invoked_subcommand_is_the_default_name():
    seen = []

    @click.group(default_command="leaf")
    @click.pass_context
    def cli(ctx):
        seen.append(ctx.invoked_subcommand)

    @cli.command()
    @click.argument("extra", required=False)
    def leaf(extra):
        click.echo("leaf")

    assert run(cli, []).output == "leaf\n"
    assert run(cli, ["whatever"]).output == "leaf\n"
    assert seen == ["leaf", "leaf"]


def test_result_callback_receives_default_command_value():
    cli, _ = make_cli(default_command="status")

    @cli.result_callback()
    def done(value, tag):
        click.echo(f"done:{value}:{tag}")

    result = run(cli, [])
    assert result.output == "status\ndone:status-result:none\n"


def test_option_like_argument_keeps_existing_error():
    cli, _ = make_cli(default_command="greet")
    result = run(cli, ["--bogus"])
    assert result.exit_code == 2
    assert "No such option '--bogus'." in result.output
    assert "Default command" not in result.output


def test_unregistered_default_command_is_a_usage_error():
    cli, _ = make_cli(default_command="nope")
    for args in ([], ["something"]):
        result = run(cli, args)
        assert result.exit_code == 2
        assert "Default command 'nope' is not registered." in result.output


def test_token_normalize_func_applies_before_the_default():
    cli, _ = make_cli(default_command="greet", context_settings={"token_normalize_func": str.lower})
    assert run(cli, ["STATUS"]).output == "status\n"
    assert run(cli, ["Bob"]).output == "hello Bob\n"


def test_no_args_is_help_defaults_to_false_with_default_command():
    cli, _ = make_cli(default_command="greet")
    assert cli.no_args_is_help is False
    assert cli.default_command == "greet"


def test_explicit_no_args_is_help_still_shows_help():
    cli, _ = make_cli(default_command="greet", no_args_is_help=True)
    result = run(cli, [])
    assert "Usage:" in result.output
    assert "hello world" not in result.output


def test_default_subcommand_metavar_is_optional_form():
    cli, _ = make_cli(default_command="greet")
    assert cli.subcommand_metavar == "[COMMAND] [ARGS]..."
    assert "Usage: cli [OPTIONS] [COMMAND] [ARGS]..." in run(cli, ["--help"]).output


def test_explicit_subcommand_metavar_is_kept():
    cli, _ = make_cli(default_command="greet", subcommand_metavar="CMD...")
    assert cli.subcommand_metavar == "CMD..."


def test_invalid_default_command_values_raise_type_error():
    for bad in ("", 5, b"x"):
        with pytest.raises(TypeError, match=r"^default_command must be a non-empty string\.$"):
            click.Group(default_command=bad)


def test_default_command_rejects_chain():
    with pytest.raises(TypeError, match=r"^default_command cannot be combined with chain\.$"):
        click.Group(chain=True, default_command="x")


def test_default_command_rejects_invoke_without_command():
    with pytest.raises(
        TypeError, match=r"^default_command cannot be combined with invoke_without_command\.$"
    ):
        click.Group(invoke_without_command=True, default_command="x")


def test_default_is_none_when_not_given():
    assert click.Group("g").default_command is None
