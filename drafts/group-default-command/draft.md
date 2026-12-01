=== INSTRUCTION ===
# Add `default_command` to `click.Group`

Some command line tools want `tool` to behave like `tool run`, and `tool some-file` to behave like
`tool run some-file`. Today a `click.Group` can only fail with `Missing command.` or `No such command`, so authors
write a custom `Group` subclass to get this. Add built-in support.

Add a new keyword argument `default_command` to `click.Group`, placed after `result_callback`, so the signature is
`Group(name=None, commands=None, invoke_without_command=False, no_args_is_help=None, subcommand_metavar=None,
chain=False, result_callback=None, default_command=None, **kwargs)`. It is also available through
`@click.group(default_command=...)` because that decorator forwards keyword arguments. The value is stored on the
group as the attribute `default_command`; the default `None` keeps today's behaviour exactly.

## Behaviour

* `default_command` is the name of a registered subcommand (a `str`).
* Validation happens when the group is created and raises `TypeError`, checked in this order:
  1. a value that is not a non-empty `str`: `TypeError("default_command must be a non-empty string.")`
  2. combined with `chain=True`: `TypeError("default_command cannot be combined with chain.")`
  3. combined with `invoke_without_command=True`: `TypeError("default_command cannot be combined with invoke_without_command.")`
* When the group is invoked with no subcommand at all (for example `tool` or `tool --group-option value`), the
  default command is invoked with no arguments instead of failing with `Missing command.`. The group's own callback
  still runs first, `ctx.invoked_subcommand` is the default command's name, and the group's result callback
  receives the default command's return value as usual.
* When the first argument after the group's own options is not the name of a registered command (after
  `token_normalize_func` has been applied, as today) and does not look like an option, the default command is
  invoked and receives **all** of the remaining arguments, including that first one. A registered command name
  always wins over the default. An argument that looks like an option keeps today's behaviour (for example
  `--bogus` still fails with click's usual no-such-option error).
* If `default_command` names a command that is not registered when it is needed, fail with a usage error
  (exit code 2) whose message is `Default command 'NAME' is not registered.` where `NAME` is the configured name.
* `no_args_is_help` defaults to `False` whenever `default_command` is set (it still defaults to
  `not invoke_without_command` otherwise). Passing `no_args_is_help=True` explicitly still shows the help page.
* The `subcommand_metavar` default becomes `[COMMAND] [ARGS]...` when `default_command` is set, because the
  command name is optional. An explicitly passed `subcommand_metavar` is never overridden.
* `Group.to_info_dict()` does not change.
* Document the parameter in the `Group` docstring.

Change only files under `src/click/`. Do not modify existing tests. Existing behaviour must not change when the new feature is not used.
=== EDIT src/click/core.py ===
<<<<<<< SEARCH
    :param result_callback: A function to call after the group's and
=======
    :param default_command: The name of a subcommand to run when no
        subcommand is given, or when the first argument is not the name of a
        registered command. The default command then receives all remaining
        arguments. Cannot be combined with ``chain`` or
        ``invoke_without_command``.
    :param result_callback: A function to call after the group's and
>>>>>>> REPLACE
=== EDIT src/click/core.py ===
<<<<<<< SEARCH
        result_callback: t.Callable[..., t.Any] | None = None,
        **kwargs: t.Any,
    ) -> None:
        super().__init__(name, **kwargs)

        if commands is None:
=======
        result_callback: t.Callable[..., t.Any] | None = None,
        default_command: str | None = None,
        **kwargs: t.Any,
    ) -> None:
        super().__init__(name, **kwargs)

        if default_command is not None:
            if not isinstance(default_command, str) or not default_command:
                raise TypeError("default_command must be a non-empty string.")

            if chain:
                raise TypeError("default_command cannot be combined with chain.")

            if invoke_without_command:
                raise TypeError(
                    "default_command cannot be combined with invoke_without_command."
                )

        if commands is None:
>>>>>>> REPLACE
=== EDIT src/click/core.py ===
<<<<<<< SEARCH
        if no_args_is_help is None:
            no_args_is_help = not invoke_without_command

        self.no_args_is_help = no_args_is_help
        self.invoke_without_command = invoke_without_command
=======
        if no_args_is_help is None:
            no_args_is_help = not invoke_without_command and default_command is None

        self.no_args_is_help = no_args_is_help
        self.invoke_without_command = invoke_without_command
        #: The name of the subcommand used when none is given.
        self.default_command = default_command
>>>>>>> REPLACE
=== EDIT src/click/core.py ===
<<<<<<< SEARCH
            elif invoke_without_command:
                subcommand_metavar = "[COMMAND] [ARGS]..."
=======
            elif invoke_without_command or default_command is not None:
                subcommand_metavar = "[COMMAND] [ARGS]..."
>>>>>>> REPLACE
=== EDIT src/click/core.py ===
<<<<<<< SEARCH
            ctx.fail(_("Missing command."))
=======
            if self.default_command is None:
                ctx.fail(_("Missing command."))

            ctx._protected_args = [self.default_command]
>>>>>>> REPLACE
=== EDIT src/click/core.py ===
<<<<<<< SEARCH
        # If we don't find the command we want to show an error message
        # to the user that it was not provided.  However, there is
=======
        # Without a matching command, fall back to the default command and
        # hand it every argument, including the one that did not match.
        if (
            cmd is None
            and self.default_command is not None
            and not _split_opt(cmd_name)[0]
        ):
            default = self.get_command(ctx, self.default_command)

            if default is None:
                ctx.fail(
                    _("Default command {name!r} is not registered.").format(
                        name=self.default_command
                    )
                )

            return self.default_command, default, args

        # If we don't find the command we want to show an error message
        # to the user that it was not provided.  However, there is
>>>>>>> REPLACE
=== TEST tests/test_kiln_group_default_command.py ===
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
=== TEST tests/test_kiln_group_default_command_guards.py ===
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
