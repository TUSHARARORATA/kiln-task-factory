# Add a maximum file size to `click.Path`

`click.Path` is the parameter type that checks a file or directory path given to a
command-line option. Command authors want to refuse files that are too large, for
example a config file that must stay under a set size.

Add an optional `max_size` argument to `click.Path`.

## Requirements

1. `click.Path(..., max_size=N)` accepts a non-negative integer number of bytes.
2. The default is `None`, which means no size limit. Existing code must behave exactly as before.
3. If the path is a regular file whose size is **greater than** `N` bytes, validation fails
   with click's usual `BadParameter` error. The message must be:
   `{Name} '{path}' is larger than {N} bytes.`
   where `{Name}` is the same title-cased name the other `Path` messages use
   (`File` for a file-only path, `Path` otherwise).
4. A file of exactly `N` bytes is accepted.
5. Directories are not size-checked, even when `max_size` is set.
6. The existing checks keep their behaviour and messages. For example, a missing file with
   `exists=True` still reports "does not exist", and the size check is not reached.
7. On the command line, an oversized file gives a usage error with exit code `2`, and the
   command body does not run.
8. Document the new argument in the `Path` class docstring, in the same style as the others.

## Where to work

The project is click 8.5.1 at commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`, checked out
in `/app`. Change only the library code under `src/click/`. Do not edit or delete any tests.
