"""Regression guard: click.Path without max_size must behave exactly as before.

These tests already pass on the original code, so they belong to the
pass_to_pass list (regression), not to the feature list.
"""

import click
from click.testing import CliRunner


def test_no_limit_by_default_accepts_large_file(tmp_path):
    f = tmp_path / "huge.bin"
    f.write_bytes(b"x" * 100_000)
    assert click.Path(exists=True).convert(str(f), None, None) == str(f)


def test_cli_path_without_max_size_still_accepts_any_size(tmp_path):
    @click.command()
    @click.option("--input", type=click.Path(exists=True))
    def cmd(input):
        click.echo("ok")

    f = tmp_path / "big.bin"
    f.write_bytes(b"x" * 50_000)
    result = CliRunner().invoke(cmd, ["--input", str(f)])
    assert result.exit_code == 0
    assert "ok" in result.output
