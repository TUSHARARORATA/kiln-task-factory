=== INSTRUCTION ===
# Add `help_group` to `click.Option`

A command with many options produces one long flat `Options:` list in `--help`. Authors want to split it into
titled sections such as `Network options:` and `Authentication options:` without overriding `format_options`.

Add a new keyword argument `help_group` to `click.Option` (and therefore to `@click.option`), placed after
`deprecated` and before `**attrs`. It is stored on the option as the attribute `help_group`; the default `None`
means "no group".

## Validation (when the option is created)

* A value that is neither `None` nor a `str` raises `TypeError("help_group must be a string.")`.
* A string that is empty or contains only whitespace raises `ValueError("help_group cannot be empty.")`.

## Help output

The help page is produced by `Command.format_options`. Change it so that:

* Options without a `help_group` are listed, in their current order, in the usual `Options` section. That section
  is written first, and exactly as before when no option has a group.
* After it, every distinct group name gets its own section whose title is the group name exactly as given
  (for example `Network options`), listing the options of that group in their declared order. Sections appear in
  the order in which each group name first appears among the command's parameters.
* Two options with the same `help_group` string share one section.
* Hidden options (and anything else that has no help record) are not listed, and a group whose options are all
  hidden produces no section at all.
* Arguments are never listed, as today.
* The automatically added `--help` option has no group, so it stays in the `Options` section.
* `Group` commands inherit this behaviour, and their `Commands` section still follows the option sections.
* `Option.to_info_dict()` does not change.
* Document `help_group` in the `Option` docstring.

Change only files under `src/click/`. Do not modify existing tests. Existing behaviour must not change when the new feature is not used.
=== EDIT src/click/core.py ===
<<<<<<< SEARCH
        show_envvar: bool = False,
        deprecated: bool | str = False,
        **attrs: t.Any,
=======
        show_envvar: bool = False,
        deprecated: bool | str = False,
        help_group: str | None = None,
        **attrs: t.Any,
>>>>>>> REPLACE
=== EDIT src/click/core.py ===
<<<<<<< SEARCH
        self.show_envvar = show_envvar

        # Phase 5: validate. Raises on illegal kwarg combinations.
=======
        self.show_envvar = show_envvar

        if help_group is not None:
            if not isinstance(help_group, str):
                raise TypeError("help_group must be a string.")

            if not help_group.strip():
                raise ValueError("help_group cannot be empty.")

        #: The title of the help section this option is listed in.
        self.help_group = help_group

        # Phase 5: validate. Raises on illegal kwarg combinations.
>>>>>>> REPLACE
=== EDIT src/click/core.py ===
<<<<<<< SEARCH
    :param hidden: hide this option from help outputs.
    :param attrs: Other command arguments described in :class:`Parameter`.
=======
    :param hidden: hide this option from help outputs.
    :param help_group: the title of the section of the help page this option
        is listed in. Options without a group are listed under ``Options``.
    :param attrs: Other command arguments described in :class:`Parameter`.
>>>>>>> REPLACE
=== EDIT src/click/core.py ===
<<<<<<< SEARCH
        opts = []
        for param in self.get_params(ctx):
            rv = param.get_help_record(ctx)
            if rv is not None and not isinstance(param, Argument):
                opts.append(rv)

        if opts:
            with formatter.section(_("Options")):
                formatter.write_dl(opts)
=======
        opts = []
        grouped: dict[str, list[tuple[str, str]]] = {}
        for param in self.get_params(ctx):
            rv = param.get_help_record(ctx)
            if rv is not None and not isinstance(param, Argument):
                group = getattr(param, "help_group", None)

                if group is None:
                    opts.append(rv)
                else:
                    grouped.setdefault(group, []).append(rv)

        if opts:
            with formatter.section(_("Options")):
                formatter.write_dl(opts)

        for group, records in grouped.items():
            with formatter.section(group):
                formatter.write_dl(records)
>>>>>>> REPLACE
=== TEST tests/test_kiln_option_help_group.py ===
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
=== TEST tests/test_kiln_option_help_group_guards.py ===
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
