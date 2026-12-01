from __future__ import annotations

import click
from click.testing import CliRunner


def test_command_without_groups_has_unchanged_help_output():
    @click.command()
    @click.option("--name", help="Your name.")
    def cli(name):
        pass

    result = CliRunner().invoke(cli, ["--help"])
    assert result.output == (
        "Usage: cli [OPTIONS]\n"
        "\n"
        "Options:\n"
        "  --name TEXT  Your name.\n"
        "  --help       Show this message and exit.\n"
    )


def test_hidden_option_without_group_is_still_hidden():
    @click.command()
    @click.option("--shown")
    @click.option("--secret", hidden=True)
    def cli(shown, secret):
        pass

    output = CliRunner().invoke(cli, ["--help"]).output
    assert "--shown" in output
    assert "--secret" not in output


def test_plain_option_info_dict_keys_are_unchanged():
    info = click.Option(["--x"]).to_info_dict()
    assert {"name", "param_type_name", "opts", "hidden", "is_flag"} <= set(info)
    assert "help_group" not in info


def test_group_help_lists_commands_after_options():
    @click.group()
    @click.option("--debug")
    def cli(debug):
        pass

    @cli.command()
    def sub():
        pass

    output = CliRunner().invoke(cli, ["--help"]).output
    assert output.index("Options:") < output.index("Commands:")
