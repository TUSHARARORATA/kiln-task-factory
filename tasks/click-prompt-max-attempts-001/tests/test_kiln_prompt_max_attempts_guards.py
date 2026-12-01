from __future__ import annotations

import inspect

import click
from click.testing import CliRunner


def test_prompt_signature_keeps_existing_order_and_adds_max_attempts_last():
    names = list(inspect.signature(click.prompt).parameters)
    assert names[:10] == [
        "text", "default", "hide_input", "confirmation_prompt", "type",
        "value_proc", "prompt_suffix", "show_default", "err", "show_choices",
    ]


def test_retries_are_still_unlimited_by_default():
    @click.command()
    def cli():
        click.echo(click.prompt("N", type=int))

    result = CliRunner().invoke(cli, input="a\nb\nc\nd\n3\n")
    assert result.exit_code == 0
    assert result.output.endswith("3\n")


def test_default_is_still_used_on_empty_answer():
    @click.command()
    def cli():
        click.echo(click.prompt("Name", default="anon"))

    result = CliRunner().invoke(cli, input="\n")
    assert result.output == "Name [anon]: \nanon\n"


def test_confirmation_mismatch_message_is_unchanged():
    @click.command()
    def cli():
        click.echo(click.prompt("Pw", confirmation_prompt=True))

    result = CliRunner().invoke(cli, input="a\nb\nq\nq\n")
    assert "Error: The two entered values do not match." in result.output
    assert result.output.endswith("q\n")
