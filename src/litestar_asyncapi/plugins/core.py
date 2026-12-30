import warnings
from copy import deepcopy
from typing import TYPE_CHECKING, Any, Final

from litestar import Request
from litestar.channels import ChannelsPlugin
from litestar.enums import MediaType
from litestar.exceptions import ImproperlyConfiguredException, NotFoundException
from litestar.handlers import get
from litestar.openapi.plugins import JsonRenderPlugin
from litestar.params import FromPath
from litestar.plugins import CLIPlugin, InitPlugin, ReceiveRoutePlugin
from litestar.response import Response
from litestar.router import Router
from litestar.static_files import create_static_files_router
from litestar.status_codes import HTTP_404_NOT_FOUND
from litestar.utils.path import normalize_path

from litestar_asyncapi._compat import (
    ChannelsPluginTopics,
    ConfigurablePlugin,  # pyright: ignore[reportAttributeAccessIssue]
    channels_plugin_topics,
    handler_type_encoders,
)
from litestar_asyncapi.asyncapi.serialization import normalize_json_document
from litestar_asyncapi.config import AsyncAPIConfig, AsyncAPIRouteConfig
from litestar_asyncapi.docs import asset_directory, renderer_name
from litestar_asyncapi.plugins.renderers import AsyncAPIUIRenderPlugin

if TYPE_CHECKING:
    from click import Group
    from litestar import Litestar
    from litestar.config.app import AppConfig
    from litestar.handlers import HTTPRouteHandler

    from litestar_asyncapi.plugins.renderers import AsyncAPIRenderPlugin
    from litestar_asyncapi.spec import AsyncAPI

__all__ = ("AsyncAPIPlugin",)

_NOT_FOUND_HTML: Final[bytes] = b"""
    <!DOCTYPE html>
    <html>
        <head>
            <title>404 Not found</title>
            <meta charset="utf-8"/>
            <meta name="viewport" content="width=device-width, initial-scale=1">
        </head>
        <body>
            <h1>Error 404</h1>
        </body>
    </html>
    """


def _handle_docs_root_not_found() -> Response[bytes]:
    """Return an HTML 404 response for an unconfigured documentation root path."""
    return Response(_NOT_FOUND_HTML, media_type=MediaType.HTML, status_code=HTTP_404_NOT_FOUND)


def _handle_docs_path_not_found(path: FromPath[str]) -> Response[bytes]:
    """Return an HTML 404 or raise ``NotFoundException`` for missing document extensions."""
    if path.endswith((".json", ".yaml", ".yml")):
        raise NotFoundException

    return Response(_NOT_FOUND_HTML, media_type=MediaType.HTML, status_code=HTTP_404_NOT_FOUND)


class AsyncAPIPlugin(InitPlugin, CLIPlugin, ReceiveRoutePlugin, ConfigurablePlugin[AsyncAPIRouteConfig]):
    """Generate the application's AsyncAPI document and serve its documentation routes.

    One instance belongs to one application, and an application accepts one instance.

    Args:
        config: Plugin configuration; defaults to ``AsyncAPIConfig()``.
    """

    __slots__ = ("_app", "_cached_asyncapi", "_cached_document", "_cached_json", "_channels_topics", "_config")

    def __init__(self, config: AsyncAPIConfig | None = None) -> None:
        self._config = config or AsyncAPIConfig()
        self._app: Litestar | None = None
        self._cached_json: bytes | None = None
        self._cached_asyncapi: AsyncAPI | None = None
        self._cached_document: dict[str, Any] | None = None
        self._channels_topics: tuple[tuple[ChannelsPlugin, ChannelsPluginTopics], ...] = ()

    @property
    def config(self) -> AsyncAPIConfig:
        """Return the plugin configuration.

        Returns:
            The AsyncAPI configuration instance.
        """
        return self._config

    @property
    def channels_topics(self) -> tuple[tuple[ChannelsPlugin, ChannelsPluginTopics], ...]:
        """Return the init-time snapshot of configured ``ChannelsPlugin`` topics."""
        return self._channels_topics

    def clear_cache(self) -> None:
        """Clear generated values while retaining ownership of the bound application."""
        self._cached_asyncapi = None
        self._cached_document = None
        self._cached_json = None

    def receive_route(self, route: Any) -> None:
        """Invalidate cached documents when routes are dynamically registered."""
        del route
        self.clear_cache()

    def _get_document(self, app: "Litestar") -> tuple["AsyncAPI", dict[str, Any], bytes]:
        if self._app is None:
            self._app = app
        elif self._app is not app:
            message = (
                "An AsyncAPIPlugin instance belongs to one application; create a separate plugin for each application"
            )
            raise ImproperlyConfiguredException(message)
        if (
            self.config.use_cache
            and self._cached_asyncapi is not None
            and self._cached_document is not None
            and self._cached_json is not None
        ):
            return self._cached_asyncapi, self._cached_document, self._cached_json

        from litestar_asyncapi.asyncapi.generator import AsyncAPIGenerator

        generator = AsyncAPIGenerator(app=app, config=self.config)
        document = generator.build_asyncapi()
        cached_raw = getattr(generator, "last_raw_document", None)
        raw_document = cached_raw if cached_raw is not None else document.to_schema()
        if self.config.use_cache:
            document = deepcopy(document)
        encoded, normalized = normalize_json_document(raw_document, app.type_encoders)
        if self.config.use_cache:
            self._cached_asyncapi, self._cached_document, self._cached_json = document, normalized, encoded
        return document, normalized, encoded

    def get_asyncapi(self, app: "Litestar") -> "AsyncAPI":
        """Return a defensive copy of the application document."""
        return deepcopy(self._get_document(app)[0])

    def get_asyncapi_document(self, app: "Litestar") -> dict[str, Any]:
        """Return a defensive copy of the canonical JSON-compatible document."""
        document = self._get_document(app)[1]
        return deepcopy(document) if self.config.use_cache else document

    def get_asyncapi_schema(self, app: "Litestar") -> dict[str, Any]:
        """Return a defensive copy of the canonical JSON-compatible document.

        .. deprecated:: 0.5.0
            Use :meth:`get_asyncapi_document` instead.
        """
        warnings.warn(
            "AsyncAPIPlugin.get_asyncapi_schema() is deprecated; use get_asyncapi_document() instead.",
            DeprecationWarning,
            stacklevel=2,
        )
        return self.get_asyncapi_document(app)

    def get_asyncapi_json(self, app: "Litestar") -> bytes:
        """Return immutable canonical JSON bytes for the bound application."""
        return self._get_document(app)[2]

    def create_docs_router(self) -> Router:
        """Create a router for serving AsyncAPI documentation and document files.

        Returns:
            A Litestar router that serves all configured render plugin paths.
        """
        router = Router(
            self.config.docs.path,
            route_handlers=[],
            include_in_schema=False,
            dto=None,
            return_dto=None,
            guards=list(self.config.docs.guards),
            dependencies=self.config.docs.dependencies,
        )
        plugins = self.config.docs.render_plugins or []
        names = {"assets": "asyncapi:assets"}
        for plugin in plugins:
            name = renderer_name(plugin)
            key = name.removeprefix("asyncapi:")
            names[key] = name
        router.register(create_static_files_router("/assets", directories=[asset_directory()], name=names["assets"]))

        def create_handler(plugin: "AsyncAPIRenderPlugin") -> "HTTPRouteHandler":
            paths = list(plugin.paths)

            @get(
                paths,
                name=renderer_name(plugin),
                opt={"asyncapi_routes": names},
                media_type=plugin.media_type,
                sync_to_thread=False,
            )
            def _handler(request: Request[Any, Any, Any]) -> bytes:
                if (
                    type(plugin) is JsonRenderPlugin
                    and handler_type_encoders(request.route_handler) == request.app.type_encoders
                ):
                    return self.get_asyncapi_json(request.app)
                if type(plugin) is AsyncAPIUIRenderPlugin:
                    return plugin.render(request, self._get_document(request.app)[1])
                return plugin.render(request, self.get_asyncapi_document(request.app))

            return _handler

        for render_plugin in plugins:
            router.register(create_handler(render_plugin))

        root_configured = any(normalize_path(path) == "/" for plugin in plugins for path in plugin.paths)
        if not root_configured:
            router.register(get("/", media_type=MediaType.HTML, sync_to_thread=False)(_handle_docs_root_not_found))
        router.register(
            get("/{path:str}", media_type=MediaType.HTML, sync_to_thread=False)(_handle_docs_path_not_found)
        )

        for render_plugin in plugins:
            render_plugin.receive_router(router)

        return router

    def on_cli_init(self, cli: "Group") -> None:
        """Extend Litestar's CLI with headless AsyncAPI export."""
        from litestar_asyncapi.cli import register_commands

        register_commands(cli, self)

    def on_app_init(self, app_config: "AppConfig") -> "AppConfig":
        """Handle application initialization.

        This method is called during Litestar application initialization.
        Snapshots the topics configured on every ``ChannelsPlugin`` so runtime subscriptions never
        reach the document, and registers docs routes when enabled. Documentation route names are
        fixed, so an application accepts exactly one AsyncAPIPlugin.

        Args:
            app_config: The Litestar application configuration.

        Returns:
            The updated application configuration.

        Raises:
            ImproperlyConfiguredException: If the application has another AsyncAPIPlugin.
        """
        other = next(
            (plugin for plugin in app_config.plugins if isinstance(plugin, AsyncAPIPlugin) and plugin is not self), None
        )
        if other is not None:
            message = (
                "An application accepts one AsyncAPIPlugin; found plugins with docs paths "
                f"{self.config.docs.path!r} and {other.config.docs.path!r}"
            )
            raise ImproperlyConfiguredException(message)
        self._channels_topics = tuple(
            (plugin, channels_plugin_topics(plugin, at_init=True))
            for plugin in app_config.plugins
            if isinstance(plugin, ChannelsPlugin)
        )
        if self.config.docs.enabled:
            app_config.route_handlers.append(self.create_docs_router())
        return app_config


AsyncAPIRouteConfig.plugin_class = AsyncAPIPlugin
