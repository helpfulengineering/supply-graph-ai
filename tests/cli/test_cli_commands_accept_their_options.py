"""Every option a command declares is accepted by the function behind it (#683).

`standard_cli_command` adds the LLM options (`--use-llm`, `--strict-mode`, ...) to
every command, even one that opts out with `add_llm_config=False`. A function
whose signature does not take them fails on *every* call with
`got an unexpected keyword argument 'strict_mode'`, before it sends a request.
Seven commands shipped that way, so none had ever run. This walks the whole CLI
tree, so the eighth is caught here and not by a user.
"""

import inspect

import click

from src.cli.main import cli


def _leaf_commands(group, path=()):
    for name, cmd in sorted(group.commands.items()):
        if isinstance(cmd, click.Group):
            yield from _leaf_commands(cmd, (*path, name))
        else:
            yield " ".join((*path, name)), cmd


def test_every_command_function_accepts_every_option_it_declares():
    refused = {}
    for path, cmd in _leaf_commands(cli):
        sig = inspect.signature(cmd.callback)
        if any(p.kind is p.VAR_KEYWORD for p in sig.parameters.values()):
            continue
        # An option with expose_value=False (click.confirmation_option's --yes)
        # is handled by click and never passed to the function.
        declared = {p.name for p in cmd.params if p.expose_value}
        missing = sorted(declared - set(sig.parameters))
        if missing:
            refused[path] = missing

    assert refused == {}, (
        "These commands declare options their function cannot take, so they "
        f"fail on every call: {refused}"
    )
