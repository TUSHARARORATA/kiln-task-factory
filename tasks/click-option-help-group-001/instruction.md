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
