"""Named documentation links and filesystem-backed package assets."""

import html
import logging
from functools import lru_cache
from importlib.resources import files
from pathlib import Path
from typing import TYPE_CHECKING, Any

from litestar.exceptions import ImproperlyConfiguredException
from litestar.openapi.plugins import JsonRenderPlugin, YamlRenderPlugin
from litestar.serialization import decode_json

from litestar_asyncapi._compat import handler_type_encoders
from litestar_asyncapi.asyncapi.serialization import encode_document_json

if TYPE_CHECKING:
    from litestar import Request
    from litestar.openapi.plugins import OpenAPIRenderPlugin

__all__ = ("asset_directory", "bootstrap_html", "renderer_name")

logger = logging.getLogger(__name__)


def renderer_name(plugin: "OpenAPIRenderPlugin") -> str:
    """Return the stable documentation route name for a renderer."""
    if getattr(plugin, "role", None) == "playground":
        return "asyncapi:playground"
    if isinstance(plugin, JsonRenderPlugin):
        return "asyncapi:json"
    if isinstance(plugin, YamlRenderPlugin):
        return "asyncapi:yaml"
    if getattr(plugin, "role", None) == "documentation" and (ui_renderer := getattr(plugin, "renderer", None)) in {
        "asyncapi",
        "scalar",
    }:
        return "asyncapi:scalar" if ui_renderer == "scalar" else "asyncapi:ui"
    return f"asyncapi:{type(plugin).__name__}"


def asset_directory() -> Path:
    """Use installed filesystem resources whose lifetime matches the package.

    Wheels and editable installs expose stable paths. Zip imports are unsupported;
    a short-lived extracted directory cannot safely back a static router.
    """
    directory = files("litestar_asyncapi").joinpath("assets")
    if not isinstance(directory, Path):
        message = "AsyncAPI assets require a filesystem installation, not a zip import"
        raise ImproperlyConfiguredException(message)
    return directory


@lru_cache(maxsize=4)
def _read_manifest(path: Path) -> Any:
    return decode_json(path.read_bytes())


def bootstrap_html(request: "Request[Any, Any, Any]", *, entry: str, options: dict[str, Any]) -> str:
    """Create escaped links and inert configuration for the external bootstrap."""
    names = request.route_handler.opt["asyncapi_routes"]
    links = {key: request.url_for(name) for key, name in names.items() if key != "assets"}
    config = {"schemaUrl": links["json"], "entry": entry, "options": options}
    styles = ""
    if entry in {"react", "scalar"}:
        manifest_path = asset_directory() / "ui" / "manifest.json"
        try:
            manifest = _read_manifest(manifest_path)
            selected = manifest[f"tools/frontend/{entry}.ts"]
            config["entryUrl"] = request.url_for(names["assets"], file_path="ui/" + selected["file"])
            pending = [selected]
            visited: set[str] = set()
            css: set[str] = set()
            while pending:
                item = pending.pop()
                if item["file"] in visited:
                    continue
                visited.add(item["file"])
                css.update(item.get("css", []))
                pending.extend(manifest[key] for key in item.get("imports", []))
            styles = "".join(
                f'<link rel="stylesheet" href="{html.escape(request.url_for(names["assets"], file_path="ui/" + name), quote=True)}">'
                for name in sorted(css)
            )
        except (OSError, KeyError, ValueError):
            logger.warning("Failed to read AsyncAPI documentation manifest at %s", manifest_path, exc_info=True)
            styles = '<p role="alert">Packaged documentation assets are missing. Use the JSON download.</p>'
    encoded = (
        encode_document_json(config, handler_type_encoders(request.route_handler))
        .decode("utf-8")
        .replace("<", "\\u003c")
    )
    source = html.escape(request.url_for(names["assets"], file_path="bootstrap.js"), quote=True)
    navigation = " ".join(
        f'<a href="{html.escape(url, quote=True)}">{html.escape(label.upper())}</a>' for label, url in links.items()
    )
    return (
        styles + f'<nav aria-label="Documentation">{navigation}</nav>'
        '<p id="asyncapi-status" role="status" aria-live="polite">Loading documentation… If it does not appear, use the JSON download and check your browser content security settings.</p>'
        f'<script id="asyncapi-config" type="application/json">{encoded}</script>'
        f'<script src="{source}" defer></script>'
    )
