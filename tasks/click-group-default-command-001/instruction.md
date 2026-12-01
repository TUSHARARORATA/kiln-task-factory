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
