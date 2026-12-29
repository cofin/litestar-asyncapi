import html
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, Literal

from litestar.enums import MediaType
from litestar.openapi.plugins import JsonRenderPlugin, OpenAPIRenderPlugin, YamlRenderPlugin

from litestar_asyncapi.docs import bootstrap_html

if TYPE_CHECKING:
    from litestar.connection import Request

__all__ = ("AsyncAPIRenderPlugin", "AsyncAPIUIRenderPlugin", "JsonRenderPlugin", "YamlRenderPlugin")

AsyncAPIRenderPlugin = OpenAPIRenderPlugin


class AsyncAPIUIRenderPlugin(AsyncAPIRenderPlugin):
    """Serve the packaged documentation UI as an HTML page.

    Args:
        path: Route path or paths relative to ``DocsConfig.path``.
        renderer: UI to load: the AsyncAPI React component or Scalar.
        interactive: Whether the React view offers the WebSocket console; Scalar does not support it.
        role: ``playground`` marks the console page that ``DocsConfig.interactive`` adds.
        config: Options passed to the UI component.
        **kwargs: Other ``OpenAPIRenderPlugin`` arguments, such as ``favicon`` or ``style``.

    Raises:
        ValueError: If ``renderer`` is unsupported or ``scalar`` is combined with ``interactive=True``.
    """

    __slots__ = ("_config", "interactive", "renderer", "role")

    def __init__(
        self,
        *,
        path: str | Sequence[str] = "/",
        renderer: Literal["asyncapi", "scalar"] = "asyncapi",
        interactive: bool = False,
        role: Literal["documentation", "playground"] = "documentation",
        config: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        renderer_value: object = renderer
        if renderer_value not in {"asyncapi", "scalar"}:
            message = f"Unsupported renderer {renderer!r}. Expected 'asyncapi' or 'scalar'."
            raise ValueError(message)
        if renderer == "scalar" and interactive:
            message = "Scalar does not support interactive WebSockets; use the React console"
            raise ValueError(message)
        kwargs.setdefault("favicon", "")
        super().__init__(path=path, media_type=MediaType.HTML, **kwargs)
        self.interactive = interactive
        self.role = role
        self.renderer = renderer
        self._config = config or {}

    def render(self, request: "Request[Any, Any, Any]", openapi_schema: dict[str, Any]) -> bytes:
        title = "AsyncAPI"
        if isinstance(openapi_schema.get("info"), dict) and isinstance(openapi_schema["info"].get("title"), str):
            title = openapi_schema["info"]["title"]

        bootstrap = bootstrap_html(
            request,
            entry="react" if self.renderer == "asyncapi" else "scalar",
            options={**self._config, "interactive": self.interactive},
        )
        escaped_title = html.escape(title, quote=True)
        limitation = (
            '<p role="note">Scalar displays positional tuples as indexed item variants rather than fixed-order arrays. '
            "Use the JSON download for the complete contract.</p>"
            if self.renderer == "scalar"
            else ""
        )

        notice = (
            '<p role="note">Validation is advisory. Send transmits the entered text even when invalid. '
            "The server must enforce its own contract. Configure an explicit ws/wss server and parameter values to connect. "
            "Browser WebSockets cannot send arbitrary authentication headers.</p>"
            if self.interactive
            else ""
        )

        html_content = f"""
        <!DOCTYPE html>
        <html>
          <head>
            <title>{escaped_title}</title>
            {self.favicon}
            <meta charset="utf-8"/>
            <meta name="viewport" content="width=device-width, initial-scale=1">
            {self.style}
          </head>
          <body>
            {limitation}
            {notice}
            <div id="asyncapi"></div>
            {bootstrap}
          </body>
        </html>
        """
        return html_content.strip().encode("utf-8")
