from typing import TYPE_CHECKING

from litestar.exceptions import ImproperlyConfiguredException
from litestar.response import ServerSentEvent
from litestar.routes import HTTPRoute

from litestar_asyncapi._compat import should_include_handler
from litestar_asyncapi.asyncapi.datastructures import (
    DiscoveredChannel,
    DiscoveredOperation,
    DiscoverySource,
    MessageDefinition,
)
from litestar_asyncapi.asyncapi.extractors.channels import extract_channels_plugin_channels
from litestar_asyncapi.asyncapi.extractors.websocket import (
    _apply_decorator_overrides,
    _path_parameters_to_parameters,
    extract_websocket_channels,
)
from litestar_asyncapi.spec import OperationAction, Schema

if TYPE_CHECKING:
    from collections.abc import Collection

    from litestar import Litestar
    from litestar.handlers import HTTPRouteHandler

    from litestar_asyncapi import AsyncAPIConfig

__all__ = ("extract_sse_channels",)

SSE_CONTENT_TYPE = "text/event-stream"


def extract_sse_channels(
    app: "Litestar", *, config: "AsyncAPIConfig | None" = None, websocket_paths: "Collection[str] | None" = None
) -> list[DiscoveredChannel]:
    """Describe HTTP routes that return ``ServerSentEvent`` as send-only channels.

    A route keeps its path as channel key unless an emitted WebSocket route shares the path (``{path}:sse``) or
    several methods stream events (``{path}:sse:{method}``); the address is always the path. Only
    AsyncAPI decorator metadata is read, since HTTP ``summary``, ``description`` and ``operation_id``
    describe the HTTP operation.

    Args:
        app: Litestar application.
        config: Optional AsyncAPI configuration; ``include_sse_routes=False`` disables discovery.
        websocket_paths: Optional collection of emitted WebSocket channel keys used for ``:sse`` suffixing.

    Returns:
        A list of discovered channels.

    Raises:
        ImproperlyConfiguredException: If a decorator declares a ``receive`` operation on an SSE route.
    """
    from litestar_asyncapi import AsyncAPIConfig
    from litestar_asyncapi.decorators import ASYNCAPI_OPT_KEY, AsyncAPIMetadata

    config = config or AsyncAPIConfig()
    if not config.include_sse_routes:
        return []
    if websocket_paths is None:
        socket_paths = {
            channel.key
            for channel in (
                *extract_websocket_channels(app, config=config),
                *(ch for ch in extract_channels_plugin_channels(app, config=config) if ch.route_identity is not None),
            )
        }
    else:
        socket_paths = set(websocket_paths)
    channels: list[DiscoveredChannel] = []
    for route in app.routes:
        if not isinstance(route, HTTPRoute):
            continue
        streams = sorted(
            (
                (method.lower(), handler)
                for handler in route.route_handlers
                if _is_server_sent_event_handler(handler)
                for method in handler.http_methods
            ),
            key=lambda pair: pair[0],
        )
        for method, handler in streams:
            if len(streams) > 1:
                key = f"{route.path_format}:sse:{method}"
            elif route.path_format in socket_paths:
                key = f"{route.path_format}:sse"
            else:
                key = route.path_format
            provenance = f"Server-Sent Event route {route.path_format} {method.upper()} handler {handler.handler_name}"
            metadata = handler.opt.get(ASYNCAPI_OPT_KEY)
            if isinstance(metadata, AsyncAPIMetadata) and OperationAction.RECEIVE in metadata.operations:
                detail = (
                    f"Server-Sent Event route {route.path_format} handler {handler.handler_name} declares a "
                    "receive operation; Server-Sent Event routes only send"
                )
                raise ImproperlyConfiguredException(detail)
            operations = _apply_decorator_overrides(
                handler,
                [
                    DiscoveredOperation(
                        action=OperationAction.SEND,
                        provenance=provenance,
                        route_handler=handler,
                        messages=[MessageDefinition(payload=Schema(), content_type=SSE_CONTENT_TYPE)],
                    )
                ],
            )
            for operation in operations:
                operation.provenance = provenance
                operation.route_handler = handler
                for message in operation.messages or []:
                    message.content_type = SSE_CONTENT_TYPE
            channels.append(
                DiscoveredChannel(
                    route_identity=route,
                    key=key,
                    address=route.path_format,
                    source=DiscoverySource.SSE,
                    provenance=provenance,
                    parameters=_path_parameters_to_parameters(route.path_parameters, handler=handler) or None,
                    bindings={"http": {}},
                    operations=operations,
                )
            )
    return channels


def _is_server_sent_event_handler(handler: "HTTPRouteHandler") -> bool:
    """Select handlers whose resolved return annotation is ``ServerSentEvent`` and that stay in the schema.

    Returns:
        ``True`` for documented Server-Sent Event handlers.
    """
    return handler.parsed_fn_signature.return_type.is_subclass_of(ServerSentEvent) and should_include_handler(handler)
