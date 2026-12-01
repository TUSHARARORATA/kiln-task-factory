"""Feature tests for the new click.Path(max_size=...) option.

These tests describe the behaviour the instruction asks for. They run
through the public API (click.Path and a click command), not internal code.
"""

import click
import pytest
from click.testing import CliRunner


def write_bytes(path, size):
    path.write_bytes(b"x" * size)
    return path


def test_file_under_limit_is_accepted(tmp_path):
    f = write_bytes(tmp_path / "small.txt", 5)
    assert click.Path(exists=True, max_size=10).convert(str(f), None, None) == str(f)


def test_file_exactly_at_limit_is_accepted(tmp_path):
    f = write_bytes(tmp_path / "exact.txt", 10)
    assert click.Path(exists=True, max_size=10).convert(str(f), None, None) == str(f)


def test_file_one_byte_over_limit_is_rejected(tmp_path):
    f = write_bytes(tmp_path / "big.txt", 11)
    with pytest.raises(click.BadParameter) as exc:
        click.Path(exists=True, max_size=10).convert(str(f), None, None)
    assert "larger than 10 bytes" in exc.value.format_message()


def test_zero_limit_accepts_empty_file_and_rejects_any_content(tmp_path):
    empty = write_bytes(tmp_path / "empty.txt", 0)
    one_byte = write_bytes(tmp_path / "one.txt", 1)
    p = click.Path(exists=True, max_size=0)
    assert p.convert(str(empty), None, None) == str(empty)
    with pytest.raises(click.BadParameter):
        p.convert(str(one_byte), None, None)


def test_directories_are_not_size_checked(tmp_path):
    d = tmp_path / "folder"
    d.mkdir()
    for i in range(20):
        write_bytes(d / f"f{i}.txt", 100)
    result = click.Path(exists=True, file_okay=False, max_size=10).convert(
        str(d), None, None
    )
    assert result == str(d)


def test_limit_is_checked_on_the_resolved_size_not_the_name(tmp_path):
    f = write_bytes(tmp_path / "name_is_short.txt", 50)
    with pytest.raises(click.BadParameter):
        click.Path(exists=True, max_size=49).convert(str(f), None, None)


def test_cli_option_rejects_oversized_file_with_usage_error(tmp_path):
    @click.command()
    @click.option("--input", type=click.Path(exists=True, max_size=8))
    def cmd(input):
        click.echo(f"read {input}")

    f = write_bytes(tmp_path / "in.txt", 9)
    result = CliRunner().invoke(cmd, ["--input", str(f)])
    assert result.exit_code == 2
    assert "larger than 8 bytes" in result.output
    assert "read " not in result.output


def test_cli_option_accepts_file_within_limit(tmp_path):
    @click.command()
    @click.option("--input", type=click.Path(exists=True, max_size=8))
    def cmd(input):
        click.echo(f"read {input}")

    f = write_bytes(tmp_path / "in.txt", 8)
    result = CliRunner().invoke(cmd, ["--input", str(f)])
    assert result.exit_code == 0
    assert "read " in result.output


def test_max_size_does_not_hide_missing_file_error(tmp_path):
    with pytest.raises(click.BadParameter) as exc:
        click.Path(exists=True, max_size=10).convert(
            str(tmp_path / "nope.txt"), None, None
        )
    assert "does not exist" in exc.value.format_message()
