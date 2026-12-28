from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, ClassVar, Literal, cast

from litestar.utils.path import normalize_path

from litestar_asyncapi._compat import PluginConfig
from litestar_asyncapi.asyncapi.datastructures import ChannelDefinition
from litestar_asyncapi.spec import (
    Components,
    Contact,
    ExternalDocumentation,
    License,
    MessageTrait,
    OperationTrait,
    Reference,
    Server,
)

if TYPE_CHECKING:
    from litestar.enums import MediaType
    from litestar.types import Dependencies, Guard

    from litestar_asyncapi.plugins import AsyncAPIRenderPlugin

__all__ = ("AsyncAPIConfig", "AsyncAPIRouteConfig", "DocsConfig")


def _default_render_plugins(
    renderer: Literal["asyncapi", "scalar"] = "asyncapi", interactive: bool = False
) -> list["AsyncAPIRenderPlugin"]:
    from litestar_asyncapi.plugins import AsyncAPIUIRenderPlugin, JsonRenderPlugin

    return [
        AsyncAPIUIRenderPlugin(renderer=renderer, interactive=interactive and renderer == "asyncapi"),
        JsonRenderPlugin(path="/asyncapi.json", media_type=cast("MediaType", "application/vnd.asyncapi+json")),
    ]


def _validate_create_examples(value: object) -> None:
    if not isinstance(value, bool):
        message = "create_examples must be a bool; provide explicit message examples instead of custom factories"
        raise TypeError(message)


def _validate_renderer(renderer: object) -> None:
    if renderer not in {"asyncapi", "scalar"}:
        message = f"Unsupported renderer {renderer!r}. Expected 'asyncapi' or 'scalar'."
        raise ValueError(message)


def _coerce_spec_mapping(entries: Mapping[str, Any], model_cls: type[Any]) -> dict[str, Any]:
    resolved: dict[str, Any] = {}
    for name, value in entries.items():
        if isinstance(value, (model_cls, Reference)):
            resolved[name] = value
        elif isinstance(value, Mapping) and "$ref" in value:
            ref = value["$ref"]
            if set(value) != {"$ref"} or not isinstance(ref, str):
                message = f"Invalid reference mapping for {name!r}: expected only '$ref' with a string target"
                raise ValueError(message)
            resolved[name] = Reference(ref=ref)
        else:
            resolved[name] = model_cls(**value)
    return resolved


@dataclass(slots=True, frozen=True)
class AsyncAPIRouteConfig(PluginConfig):
    """Route- and layer-scoped AsyncAPI configuration for Litestar 3 ``plugin_configs``."""

    plugin_class: ClassVar[type[Any]]
    include_in_schema: bool | None = None
    """Whether matching routes appear in the generated AsyncAPI document; ``None`` inherits outer layers."""

    def __post_init__(self) -> None:
        if not hasattr(type(self), "plugin_class"):
            from litestar_asyncapi.plugins.core import AsyncAPIPlugin

            type(self).plugin_class = AsyncAPIPlugin

    def merge(self, outer: Any) -> "AsyncAPIRouteConfig":
        """Merge an outer layer configuration with this layer, preferring explicit inner values."""
        if self.include_in_schema is not None or not isinstance(outer, AsyncAPIRouteConfig):
            return self
        return outer

    def alters_schema(self, mode: Any) -> bool:
        """Report that route visibility configuration never alters component payload schemas."""
        del mode
        return False


@dataclass(slots=True)
class DocsConfig:
    """Documentation routes and optional interactive UI settings."""

    path: str = "/asyncapi"
    """Path that the documentation router is mounted under; it must not be the application root."""
    enabled: bool = True
    """Whether to mount the documentation routes. Plugin methods and the CLI export work either way."""
    guards: Sequence["Guard"] = ()
    """Litestar guards applied to every documentation route."""
    dependencies: "Dependencies | None" = None
    """Dependencies provided to the documentation router."""
    renderer: Literal["asyncapi", "scalar"] = "asyncapi"
    """UI served by the default render plugins: the AsyncAPI React component or Scalar."""
    interactive: bool = False
    """Whether to add the React WebSocket console at ``/playground``."""
    yaml: bool = False
    """Whether to also serve the document as YAML at ``/asyncapi.yaml`` and ``/asyncapi.yml``."""
    render_plugins: list["AsyncAPIRenderPlugin"] | None = None
    """Render plugins that replace the defaults.

    A JSON renderer at ``/asyncapi.json`` is added when the list has none, and the field holds the
    resolved list after initialization.
    """

    def __post_init__(self) -> None:
        from litestar_asyncapi.docs import renderer_name
        from litestar_asyncapi.plugins import AsyncAPIUIRenderPlugin, JsonRenderPlugin, YamlRenderPlugin

        _validate_renderer(self.renderer)
        if normalize_path(self.path) == "/":
            message = (
                f"Documentation path {self.path!r} must not be the application root; "
                "its fallback route would answer every unmatched request"
            )
            raise ValueError(message)
        plugins = (
            list(self.render_plugins)
            if self.render_plugins is not None
            else _default_render_plugins(self.renderer, self.interactive)
        )
        if not any(isinstance(plugin, JsonRenderPlugin) for plugin in plugins):
            plugins.append(
                JsonRenderPlugin(path="/asyncapi.json", media_type=cast("MediaType", "application/vnd.asyncapi+json"))
            )
        if self.yaml and not any(isinstance(plugin, YamlRenderPlugin) for plugin in plugins):
            plugins.append(
                YamlRenderPlugin(
                    path=("/asyncapi.yaml", "/asyncapi.yml"),
                    media_type=cast("MediaType", "application/vnd.asyncapi+yaml"),
                )
            )
        if self.interactive and not any(
            isinstance(plugin, AsyncAPIUIRenderPlugin) and plugin.role == "playground" for plugin in plugins
        ):
            plugins.append(AsyncAPIUIRenderPlugin(path="/playground", interactive=True, role="playground"))
        paths: set[str] = set()
        names: set[str] = set()
        for plugin in plugins:
            name = renderer_name(plugin)
            if name == "asyncapi:assets":
                message = "Documentation renderer name 'asyncapi:assets' is reserved for static documentation assets"
                raise ValueError(message)
            if name in names:
                message = f"Duplicate documentation renderer name: {name}"
                raise ValueError(message)
            names.add(name)
            for path in plugin.paths:
                normalized = normalize_path(path)
                if normalized == "/assets" or normalized.startswith("/assets/"):
                    message = f"Documentation route path {normalized!r} is reserved for static documentation assets"
                    raise ValueError(message)
                if normalized in paths:
                    message = f"Duplicate documentation route path: {normalized}"
                    raise ValueError(message)
                paths.add(normalized)
        self.render_plugins = plugins


@dataclass(slots=True)
class AsyncAPIConfig:
    """Configuration for the AsyncAPI plugin.

    This configuration class defines the settings for generating AsyncAPI
    documentation for event-driven APIs.
    """

    title: str | None = None
    """Title of the document; inherited from the application's OpenAPI config when unset, else ``AsyncAPI``."""
    version: str | None = None
    """Version of the API; inherited from the application's OpenAPI config when unset, else ``1.0.0``."""
    description: str | None = None
    """Description of the API; inherited from the application's OpenAPI config when unset."""
    contact: Contact | None = None
    """Contact information; inherited from the application's OpenAPI config when unset."""
    license: License | None = None
    """License of the API; inherited from the application's OpenAPI config when unset."""
    terms_of_service: str | None = None
    """URL of the terms of service; inherited from the application's OpenAPI config when unset."""
    external_docs: ExternalDocumentation | None = None
    """Additional external documentation; inherited from the application's OpenAPI config when unset."""
    inherit_openapi: bool = True
    """Whether to fill unset metadata and security schemes from ``app.openapi_config``.

    Tags and security requirements are never inherited.
    """
    inherit_openapi_servers: bool = False
    """Whether absolute ``app.openapi_config`` server URLs become WebSocket servers.

    ``http`` becomes ``ws`` and ``https`` becomes ``wss``; relative URLs are skipped. Derived servers are
    named ``openapi``, ``openapi_2``, … and bound only to channels discovered from WebSocket routes,
    so other channels do not appear to be served by them. Other channels require an explicit nonempty
    ``servers`` list, since an omitted or empty list means all document servers. Requires ``inherit_openapi``.
    """
    default_content_type: str | None = None
    """Default content type for messages, if not otherwise specified."""
    use_handler_docstrings: bool = False
    """Whether to use handler docstrings for operation descriptions."""
    create_examples: bool = False
    """Whether to auto-generate examples for message payloads."""

    strict_uniqueness: bool = False
    """Whether to raise an exception on operationId collision instead of suffixing."""

    include_websocket_routes: bool = True
    """Whether to include websocket routes discovered from the application."""

    include_raw_websocket_routes: bool = False
    """Include uncertain raw socket contracts with a warning when no explicit metadata exists."""

    include_channels_plugin: bool = True
    """Whether to include ChannelsPlugin channels (best-effort)."""

    include_channels_plugin_topics: bool = True
    """Whether configured ChannelsPlugin topics without a generated route become topic-only channels.

    Applies only when ``include_channels_plugin`` is true.
    """

    channel_payloads: Mapping[str, Any] = field(default_factory=dict)
    """Payload types keyed by ChannelsPlugin topic name.

    A typed topic's generated route and topic-only channel use the generated schema with
    ``application/json``. Keys must name a configured topic unless a ChannelsPlugin allows arbitrary
    channels, in which case an unlisted key declares a topic. Keys are validated whatever the include
    flags say; the arbitrary-channel route stays untyped.
    """

    include_sse_routes: bool = True
    """Whether to include HTTP routes returning ``ServerSentEvent`` as send-only channels."""

    servers: dict[str, Server | Reference | dict[str, Any]] = field(default_factory=dict)
    """Server definitions for the AsyncAPI document."""

    use_cache: bool = True
    """Whether plugin methods should cache built documents for subsequent calls."""

    components: Components = field(default_factory=Components)
    """Reusable components merged into the generated ``components`` object."""

    spec_version: Literal["3.0.0", "3.1.0"] = "3.1.0"
    """AsyncAPI version of the generated document."""
    channels: list[ChannelDefinition] = field(default_factory=list)
    """Explicit channel contracts; a definition replaces a discovered channel with the same key."""
    docs: "DocsConfig" = field(default_factory=DocsConfig)
    """Documentation routes and UI settings."""

    operation_traits: dict[str, OperationTrait | Reference | dict[str, Any]] = field(default_factory=dict)
    """Reusable operation traits registered under `components.operationTraits`."""

    message_traits: dict[str, MessageTrait | Reference | dict[str, Any]] = field(default_factory=dict)
    """Reusable message traits registered under `components.messageTraits`."""

    def __post_init__(self) -> None:
        _validate_create_examples(self.create_examples)
        spec_version: object = self.spec_version
        if spec_version not in {"3.0.0", "3.1.0"}:
            message = f"Unsupported spec_version {self.spec_version!r}. Expected '3.0.0' or '3.1.0'."
            raise ValueError(message)
        if self.inherit_openapi_servers and not self.inherit_openapi:
            message = "inherit_openapi_servers=True requires inherit_openapi=True"
            raise ValueError(message)

    def to_servers(self) -> dict[str, Server | Reference]:
        """Return a mapping of server definitions.

        Returns:
            A mapping of server name to [Server][litestar_asyncapi.spec.Server].
        """
        return cast("dict[str, Server | Reference]", _coerce_spec_mapping(self.servers, Server))

    def to_operation_traits(self) -> dict[str, OperationTrait | Reference]:
        """Return a mapping of operation trait definitions.

        Returns:
            A mapping of trait name to [OperationTrait][litestar_asyncapi.spec.OperationTrait].
        """
        return cast(
            "dict[str, OperationTrait | Reference]", _coerce_spec_mapping(self.operation_traits, OperationTrait)
        )

    def to_message_traits(self) -> dict[str, MessageTrait | Reference]:
        """Return a mapping of message trait definitions.

        Returns:
            A mapping of trait name to [MessageTrait][litestar_asyncapi.spec.MessageTrait].
        """
        return cast("dict[str, MessageTrait | Reference]", _coerce_spec_mapping(self.message_traits, MessageTrait))
