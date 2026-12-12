"""Generate the CLI reference snippet from the registered Click commands.

The plugin adds its commands to the Litestar CLI through ``register_commands``. The tool registers
them on a fresh ``click.Group`` with a default ``AsyncAPIPlugin`` and writes reStructuredText to
``docs/_generated/cli.rst``, so ``docs/cli.rst`` always matches the installed options.
"""

import sys
from pathlib import Path

import click

from litestar_asyncapi import AsyncAPIPlugin
from litestar_asyncapi.cli import register_commands

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "docs" / "_generated" / "cli.rst"
ROOT_COMMAND = "litestar"
EXAMPLES = {
    "export": [
        "litestar --app app:app asyncapi export",
        "litestar --app app:app asyncapi export --format yaml --output asyncapi.yaml --overwrite",
    ]
}
"""Example invocations shown under each command, keyed by command name."""


def has_default(value: object) -> bool:
    """Return whether an option default should be shown, which excludes Click's unset sentinel."""
    if value is None or type(value).__name__ == "Sentinel":
        return False
    core_unset = getattr(click.core, "UNSET", None)
    utils_unset = getattr(getattr(click, "_utils", None), "UNSET", None)
    return not ((core_unset is not None and value is core_unset) or (utils_unset is not None and value is utils_unset))


def normalize_cell(text: str) -> str:
    """Collapse internal line breaks and trim surrounding whitespace for a list-table cell."""
    return " ".join(part.strip() for part in text.replace("\r\n", "\n").splitlines() if part.strip())


def describe_type(option: click.Option) -> str:
    """Return a readable value description for an option."""
    if option.is_flag:
        return "flag"
    if isinstance(option.type, click.Choice):
        return ", ".join(f"``{choice}``" for choice in option.type.choices)
    if isinstance(option.type, click.Path):
        return "file path"
    return option.type.name


def option_rows(command: click.Command) -> list[str]:
    """Return the reStructuredText ``list-table`` row lines for a command's options."""
    rows: list[str] = []
    for parameter in command.params:
        if not isinstance(parameter, click.Option) or "--help" in parameter.opts:
            continue
        default = (
            f"``{normalize_cell(str(parameter.default))}``"
            if has_default(parameter.default) and not parameter.is_flag
            else "—"
        )
        names = ", ".join(f"``{name}``" for name in parameter.opts)
        value_type = normalize_cell(describe_type(parameter))
        description = normalize_cell(parameter.help or "")
        rows.extend([f"   * - {names}", f"     - {value_type}", f"     - {default}", f"     - {description}"])
    return rows


def command_section(path: str, command: click.Command) -> list[str]:
    """Return the reStructuredText section for one command."""
    lines = [path, "-" * len(path), "", command.help or "", "", ".. code-block:: text", "", f"   {path} [OPTIONS]", ""]
    rows = option_rows(command)
    if rows:
        lines += [
            ".. list-table:: Options",
            "   :header-rows: 1",
            "   :widths: 22 18 14 46",
            "",
            "   * - Option",
            "     - Value",
            "     - Default",
            "     - Description",
            *rows,
            "",
        ]
    examples = EXAMPLES.get(command.name or "", [])
    if examples:
        lines += [".. code-block:: console", "", *[f"   $ {example}" for example in examples], ""]
    return lines


def render() -> str:
    """Return the generated CLI reference reStructuredText."""
    root = click.Group(ROOT_COMMAND)
    register_commands(root, AsyncAPIPlugin())
    lines: list[str] = []
    for group_name, group in sorted(root.commands.items()):
        if not isinstance(group, click.Group):
            continue
        if group.help:
            lines += [group.help, ""]
        for name, command in sorted(group.commands.items()):
            lines += command_section(f"{ROOT_COMMAND} {group_name} {name}", command)
    return "\n".join(lines).rstrip() + "\n"


def main() -> int:
    """Write the CLI reference reStructuredText snippet and return a process exit code."""
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(render(), encoding="utf-8")
    print(f"Wrote {OUTPUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
