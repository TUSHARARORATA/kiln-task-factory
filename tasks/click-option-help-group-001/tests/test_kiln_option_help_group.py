from __future__ import annotations

import re

import click
import pytest
from click.testing import CliRunner


def sections(output: str) -> dict[str, list[str]]:
    """Map each section title to the option names listed under it."""
    result: dict[str, list[str]] = {}
    current = None
    for line in output.splitlines():
        header = re.fullmatch(r"(\S.*):", line)
        if header and not line.startswith("Usage"):
            current = header.group(1)
            result[current] = []
        elif current and line.startswith("  ") and line.strip():
            found = re.search(r"--[\w-]+", line)
            if found:
                result[current].append(found.group(0))
    return result


def help_of(command) -> str:
    return CliRunner().invoke(command, ["--help"]).output


def test_grouped_options_get_their_own_titled_sections():
    @click.command()
    @click.option("--verbose", is_flag=True, help="Chatty.")
    @click.option("--host", help="Host name.", help_group="Network options")
    @click.option("--port", type=int, help="Port.", help_group="Network options")
    @click.option("--user", help="User.", help_group="Authentication options")
    def cli(**kwargs):
        pass

    assert sections(help_of(cli)) == {
        "Options": ["--verbose", "--help"],
        "Network options": ["--host", "--port"],
        "Authentication options": ["--user"],
    }


def test_sections_follow_first_appearance_of_each_group():
    @click.command()
    @click.option("--user", help_group="Authentication")
    @click.option("--host", help_group="Network")
    @click.option("--pass", "password", help_group="Authentication")
    def cli(**kwargs):
        pass

    result = sections(help_of(cli))
    assert list(result) == ["Options", "Authentication", "Network"]
    assert result["Authentication"] == ["--user", "--pass"]


def test_options_section_is_written_before_all_groups():
    @click.command()
    @click.option("--a", help_group="Zebra")
    @click.option("--b")
    def cli(a, b):
        pass

    assert list(sections(help_of(cli))) == ["Options", "Zebra"]


def test_hidden_options_are_not_listed_and_empty_groups_vanish():
    @click.command()
    @click.option("--shown", help_group="Visible")
    @click.option("--secret", hidden=True, help_group="Visible")
    @click.option("--only-hidden", hidden=True, help_group="Ghost")
    def cli(**kwargs):
        pass

    result = sections(help_of(cli))
    assert result["Visible"] == ["--shown"]
    assert "Ghost" not in result
    assert "--secret" not in help_of(cli)


def test_group_title_is_used_exactly_as_given():
    @click.command()
    @click.option("--x", help_group="lower case title")
    def cli(x):
        pass

    assert "\nlower case title:\n  --x" in help_of(cli)


def test_arguments_are_never_listed_in_sections():
    @click.command()
    @click.argument("path")
    @click.option("--x", help_group="G")
    def cli(path, x):
        pass

    result = sections(help_of(cli))
    assert result["G"] == ["--x"]
    assert "PATH" not in help_of(cli).split("Options:")[1]


def test_when_every_option_is_grouped_help_option_still_has_options_section():
    @click.command()
    @click.option("--x", help_group="G")
    def cli(x):
        pass

    assert sections(help_of(cli)) == {"Options": ["--help"], "G": ["--x"]}


def test_group_command_keeps_commands_section_after_option_sections():
    @click.group()
    @click.option("--debug", help_group="Debugging")
    def cli(debug):
        pass

    @cli.command()
    def sub():
        pass

    result = sections(help_of(cli))
    assert list(result) == ["Options", "Debugging", "Commands"]
    assert result["Debugging"] == ["--debug"]


def test_help_group_attribute_defaults_to_none_and_is_stored():
    assert click.Option(["--x"]).help_group is None
    assert click.Option(["--x"], help_group="Net").help_group == "Net"


def test_non_string_help_group_raises_type_error():
    for bad in (5, ["a"], b"net"):
        with pytest.raises(TypeError, match=r"^help_group must be a string\.$"):
            click.Option(["--x"], help_group=bad)


def test_blank_help_group_raises_value_error():
    for bad in ("", "   ", "\t"):
        with pytest.raises(ValueError, match=r"^help_group cannot be empty\.$"):
            click.Option(["--x"], help_group=bad)


def test_info_dict_does_not_expose_help_group():
    info = click.Option(["--x"], help_group="Net").to_info_dict()
    assert "help_group" not in info
