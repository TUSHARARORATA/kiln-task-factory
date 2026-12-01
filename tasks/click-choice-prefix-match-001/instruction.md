# Add `prefix_match` to `click.Choice`

Command line users like to type short forms: `--mode dep` instead of `--mode deploy`. `click.Choice` only accepts
exact values, so authors have to list every abbreviation by hand. Add opt-in abbreviation matching.

Add a new keyword argument `prefix_match` to `click.Choice`, after `case_sensitive`, so the signature is
`Choice(choices, case_sensitive=True, prefix_match=False)`. The value is stored on the instance as the attribute
`prefix_match`. The default `False` keeps today's behaviour exactly.

## Behaviour

* `prefix_match` must be a `bool`. Any other value (including `None` and `1`) raises
  `TypeError("prefix_match must be a bool.")` when the `Choice` is created.
* With `prefix_match=True`, the value is converted as follows. "Normalized" means the result of
  `Choice.normalize_choice`, so `case_sensitive` and the context's `token_normalize_func` apply to both the typed
  value and the choices exactly as they do today.
  1. If the normalized value equals the normalized form of a choice, that choice is returned (an exact match
     always wins, even when it is also a prefix of another choice).
  2. Otherwise, the choices whose normalized form starts with the normalized value are collected, in the order
     of `choices`. If exactly one choice matches, that original choice object is returned. This works for
     non-string choices such as integers and enum members, which are compared through their normalized strings.
  3. If more than one choice matches, the conversion fails with a normal parameter error (`click.BadParameter`,
     exit code 2 on the command line) with the message `{value!r} is ambiguous, it could be {matches}.`
     where `value` is the value as the user typed it and `matches` are the normalized forms of the matching
     choices, each shown with `repr` and joined with `, ` (for example
     `'de' is ambiguous, it could be 'deploy', 'destroy'.`).
  4. If nothing matches, the existing invalid-choice message is used unchanged.
* An empty value never matches by prefix; it fails with the existing invalid-choice message.
* `Choice.to_info_dict()`, `repr()`, `get_metavar()` and `shell_complete()` do not change.
* Document `prefix_match` in the `Choice` docstring.

Change only files under `src/click/`. Do not modify existing tests. Existing behaviour must not change when the new feature is not used.
