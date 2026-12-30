from pathlib import Path
from typing import TYPE_CHECKING

import msgspec.json
from litestar import Litestar
from litestar.exceptions import MissingDependencyException

from litestar_asyncapi._compat import missing_dependency
from litestar_asyncapi.asyncapi.serialization import encode_document_yaml

try:
    import rich_click as click
except ImportError:
    try:
        import click  # type: ignore[no-redef]
    except ImportError as exc:
        package = "click"
        raise missing_dependency(package, extra="cli") from exc

if TYPE_CHECKING:
    from litestar_asyncapi.plugins import AsyncAPIPlugin

__all__ = ("register_commands",)


def register_commands(cli: click.Group, plugin: "AsyncAPIPlugin") -> None:
    """Register export commands using the native CLI group's application injection."""

    @cli.group(name="asyncapi")
    def asyncapi_group() -> None:
        """Export AsyncAPI documents without starting a server."""

    @asyncapi_group.command(name="export")
    @click.option(
        "--format",
        "format_",
        type=click.Choice(["json", "yaml"]),
        default="json",
        show_default=True,
        help="Serialization of the written document.",
    )
    @click.option(
        "--output",
        type=click.Path(path_type=Path, dir_okay=False),
        help="File to write the document to; the document goes to stdout when omitted.",
    )
    @click.option("--overwrite", is_flag=True, help="Replace an existing output file.")
    def export(app: Litestar, format_: str, output: Path | None, overwrite: bool) -> None:
        """Write the canonical application document to a file or stdout."""
        try:
            content = (
                encode_document_yaml(plugin.get_asyncapi_document(app))
                if format_ == "yaml"
                else msgspec.json.format(plugin.get_asyncapi_json(app), indent=2).decode("utf-8") + "\n"
            )
            if output is None:
                click.echo(content, nl=False)
            else:
                with output.open("w" if overwrite else "x", encoding="utf-8") as file:
                    file.write(content)
        except MissingDependencyException:
            raise
        except FileExistsError as exc:
            message = f"Output already exists: {output}. Use --overwrite to replace it."
            raise click.ClickException(message) from exc
        except Exception as exc:
            message = f"AsyncAPI export failed: {exc}"
            raise click.ClickException(message) from exc
