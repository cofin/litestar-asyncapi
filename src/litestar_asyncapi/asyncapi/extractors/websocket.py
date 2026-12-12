import warnings
from dataclasses import fields, replace
from enum import Enum
from typing import TYPE_CHECKING, Any, Literal

from litestar.constants import RESERVED_KWARGS
from litestar.openapi.spec import Example
from litestar.params import DependencyKwarg, KwargDefinition
from litestar.types import Empty

from litestar_asyncapi._compat import (
    generated_channels_mode,
    websocket_content_type,
    websocket_handler_name,
    websocket_payload,
    websocket_signature,
)
from litestar_asyncapi.asyncapi.datastructures import (
    DiscoveredChannel,
    DiscoveredOperation,
    DiscoverySource,
    MessageDefinition,
    OperationDefinition,
)
from litestar_asyncapi.spec import OperationAction, Parameter, Reference
from litestar_asyncapi.spec.bindings import WebSocketChannelBinding

if TYPE_CHECKING:
    from litestar import Litestar
    from litestar.handlers.base import BaseRouteHandler
    from litestar.handlers.websocket_handlers import WebsocketRouteHandler
    from litestar.types.internal_types import PathParameterDefinition

    from litestar_asyncapi import AsyncAPIConfig


__all__ = ("extract_websocket_channels",)

_RESERVED_HANDLER_KWARGS = frozenset((*RESERVED_KWARGS, "receive", "send", "connection_lifespan_dependencies"))


def extract_websocket_channels(app: "Litestar", *, config: "AsyncAPIConfig | None" = None) -> list[DiscoveredChannel]:
    """Extract websocket routes from a Litestar application.

    Args:
        app: Litestar application.
        config: Optional AsyncAPI configuration used to control route and docstring extraction.

    Returns:
        A list of discovered channels.
    """
    from litestar.routes.websocket import WebSocketRoute

    if config is None:
        from litestar_asyncapi import AsyncAPIConfig

        config = AsyncAPIConfig()

    if not config.include_websocket_routes:
        return []
    channels: list[DiscoveredChannel] = []
    for route in app.routes:
        if not isinstance(route, WebSocketRoute):
            continue

        if generated_channels_mode(route.route_handler, app) is not None or not _should_include_handler(
            route.route_handler
        ):
            continue

        parameters = _path_parameters_to_parameters(route.path_parameters, handler=route.route_handler)
        operations = _infer_operations_from_handler(route.route_handler, config=config)
        if not operations:
            continue
        for operation in operations:
            operation.provenance = f"route {route.path_format} handler {websocket_handler_name(route.route_handler)}"
        channels.append(
            DiscoveredChannel(
                route_identity=route,
                key=route.path_format,
                address=route.path_format,
                provenance=f"route {route.path_format} handler {websocket_handler_name(route.route_handler)}",
                source=DiscoverySource.WEBSOCKET,
                parameters=parameters or None,
                bindings={"ws": WebSocketChannelBinding()},
                operations=operations,
            )
        )

    return channels


def _should_include_handler(handler: "BaseRouteHandler") -> bool:
    """Honor ownership-layer and handler ``include_in_schema`` flags, defaulting to inclusion.

    Returns:
        ``False`` only when the effective ``include_in_schema`` flag is explicitly ``False``.
    """
    included = True
    for layer in handler.ownership_layers:
        layer_flag = getattr(layer, "include_in_schema", None)
        if isinstance(layer_flag, bool):
            included = layer_flag
    opt_flag = handler.opt.get("include_in_schema")
    if isinstance(opt_flag, bool):
        return opt_flag
    return included


def _stringify_parameter_value(value: Any) -> str:
    return str(value.value if isinstance(value, Enum) else value)


def _path_parameters_to_parameters(
    path_parameters: "dict[str, PathParameterDefinition]", handler: "BaseRouteHandler | None" = None
) -> dict[str, Parameter | Reference]:
    """Convert path parameters into AsyncAPI Parameter objects.

    AsyncAPI 3.0 parameters are simplified and always treated as strings.
    When ``handler`` is supplied, explicit ``Parameter(...)`` descriptions, defaults,
    examples, and ``Enum``/``Literal`` value sets are extracted while ignoring DI and reserved kwargs.
    """
    parameters: dict[str, Parameter | Reference] = {}
    sig_params = handler.parsed_fn_signature.parameters if handler is not None else {}
    dependencies = set(handler.resolve_dependencies()) if handler is not None else set()
    for name, param in path_parameters.items():
        type_name = param.type.__name__ if hasattr(param.type, "__name__") else str(param.type)
        fallback_description = f"Path parameter: {name} (type: {type_name})"
        field_def = sig_params.get(name)
        if (
            field_def is None
            or name in _RESERVED_HANDLER_KWARGS
            or name in dependencies
            or isinstance(field_def.kwarg_definition, DependencyKwarg)
        ):
            parameters[name] = Parameter(description=fallback_description)
            continue

        kwarg = field_def.kwarg_definition if isinstance(field_def.kwarg_definition, KwargDefinition) else None
        description = kwarg.description if kwarg is not None and kwarg.description else fallback_description

        raw_default = kwarg.default if kwarg is not None and kwarg.default is not Empty else field_def.default
        default = (
            _stringify_parameter_value(raw_default)
            if ((kwarg is not None and kwarg.default is not Empty) or field_def.has_default)
            and raw_default is not Empty
            and raw_default is not None
            else None
        )

        examples: list[str] | None = None
        if kwarg is not None and kwarg.examples:
            extracted_examples = [
                _stringify_parameter_value(raw)
                for item in kwarg.examples
                if (raw := item.value if isinstance(item, Example) else item) is not None
            ]
            examples = extracted_examples or None

        target_field = field_def
        if field_def.is_optional:
            non_null = [inner for inner in field_def.inner_types if not inner.is_none_type]
            if len(non_null) == 1:
                target_field = non_null[0]

        enum_values: list[str] | None = None
        if kwarg is not None and kwarg.enum is not None:
            enum_values = [_stringify_parameter_value(item) for item in kwarg.enum if item is not None] or None
        elif isinstance(target_field.type_, type) and issubclass(target_field.type_, Enum):
            enum_values = [_stringify_parameter_value(member) for member in target_field.type_] or None
        elif target_field.origin is Literal:
            enum_values = [_stringify_parameter_value(arg) for arg in target_field.args if arg is not None] or None

        parameters[name] = Parameter(description=description, enum=enum_values, default=default, examples=examples)
    return parameters


def _infer_operations_from_handler(
    route_handler: "WebsocketRouteHandler", *, config: "AsyncAPIConfig"
) -> list[DiscoveredOperation]:
    from litestar_asyncapi.decorators import ASYNCAPI_OPT_KEY, AsyncAPIMetadata

    signature = websocket_signature(route_handler)
    if signature is not None:
        receive, send, receive_mode, send_mode = signature
        operations = [
            DiscoveredOperation(
                action=action,
                provenance=websocket_handler_name(route_handler),
                operation_id=f"{websocket_handler_name(route_handler)}_{action.value}",
                messages=[
                    MessageDefinition(
                        payload=websocket_payload(route_handler, field, sending=action is OperationAction.SEND),
                        content_type=websocket_content_type(
                            route_handler, field, sending=action is OperationAction.SEND
                        ),
                        extensions={"x-websocket-mode": mode},
                    )
                ],
            )
            for action, field, mode in (
                (OperationAction.RECEIVE, receive, receive_mode),
                (OperationAction.SEND, send, send_mode),
            )
            if field is not None and not (action is OperationAction.SEND and field.is_none_type)
        ]
        operations = _apply_decorator_overrides(route_handler, operations)
    else:
        metadata = route_handler.opt.get(ASYNCAPI_OPT_KEY)
        explicit = isinstance(metadata, AsyncAPIMetadata) and bool(metadata.operations)
        if not explicit and not config.include_raw_websocket_routes:
            return []
        operations = _apply_decorator_overrides(
            route_handler, _infer_raw_websocket_operations(route_handler), replace_placeholders=True
        )
        if any(message.payload is None for operation in operations for message in operation.messages or []):
            warnings.warn(
                f"AsyncAPI cannot infer the raw WebSocket payload for {sorted(route_handler.paths)!r} handler {websocket_handler_name(route_handler)}; emitting an unconstrained message",
                stacklevel=2,
            )
    _apply_handler_metadata(route_handler, operations)
    _apply_docstring_descriptions(route_handler, operations, config=config)
    return operations


def _apply_decorator_overrides(
    route_handler: Any, operations: list[DiscoveredOperation], *, replace_placeholders: bool = False
) -> list[DiscoveredOperation]:
    from litestar_asyncapi.decorators import ASYNCAPI_OPT_KEY, AsyncAPIMetadata

    raw_metadata = route_handler.opt.get(ASYNCAPI_OPT_KEY)
    if not isinstance(raw_metadata, AsyncAPIMetadata) or not raw_metadata.operations:
        return operations
    if replace_placeholders:
        operations = []
    by_action = {op.action: op for op in operations}
    for action, override in raw_metadata.operations.items():
        operation = by_action.get(action)
        if operation is None:
            operation = DiscoveredOperation(action=action, provenance=str(route_handler))
            operations.append(operation)
        for item in fields(OperationDefinition):
            value = getattr(override, item.name)
            if item.name != "messages" and value is not None:
                setattr(operation, item.name, value)
        if override.messages is not None:
            inferred = operation.messages[0] if operation.messages else MessageDefinition()
            operation.messages = [
                replace(
                    message,
                    payload=message.payload if message.payload is not None else inferred.payload,
                    content_type=message.content_type if message.content_type is not None else inferred.content_type,
                    extensions={**inferred.extensions, **message.extensions},
                )
                for message in override.messages
            ]
    return operations


def _infer_raw_websocket_operations(route_handler: Any) -> list[DiscoveredOperation]:
    """Create minimal placeholder operations for raw @websocket handlers.

    Raw websocket handlers don't have typed data parameters, so we create
    placeholder operations that indicate bidirectional communication is possible.

    Args:
        route_handler: The websocket route handler.

    Returns:
        A list containing receive and send operations with generic schemas.
    """
    handler_name = getattr(route_handler, "handler_name", "websocket")
    return [
        DiscoveredOperation(
            provenance=str(route_handler),
            action=OperationAction.RECEIVE,
            operation_id=f"{handler_name}_receive",
            summary="Receive message",
            messages=[
                MessageDefinition(
                    name="RawMessage",
                    summary="Raw WebSocket message",
                    description="This endpoint uses raw WebSocket handling. Message format depends on implementation.",
                )
            ],
        ),
        DiscoveredOperation(
            provenance=str(route_handler),
            action=OperationAction.SEND,
            operation_id=f"{handler_name}_send",
            summary="Send message",
            messages=[
                MessageDefinition(
                    name="RawResponse",
                    summary="Raw WebSocket response",
                    description="This endpoint uses raw WebSocket handling. Response format depends on implementation.",
                )
            ],
        ),
    ]


def _apply_handler_metadata(route_handler: Any, operations: list[DiscoveredOperation]) -> None:
    """Fill operation fields the decorators left empty from the handler's own metadata.

    The handler ``operation_id`` replaces the inferred id of every operation without a decorator
    ``operation_id`` and is suffixed with the action when the handler documents several operations.
    """
    from litestar_asyncapi.decorators import ASYNCAPI_OPT_KEY, AsyncAPIMetadata

    summary = _get_handler_string_attribute(route_handler, "summary")
    description = _get_handler_string_attribute(route_handler, "description")
    operation_id = _get_handler_string_attribute(route_handler, "operation_id")
    metadata = route_handler.opt.get(ASYNCAPI_OPT_KEY)
    decorated_ids = (
        {action for action, override in metadata.operations.items() if override.operation_id is not None}
        if isinstance(metadata, AsyncAPIMetadata)
        else set()
    )

    for operation in operations:
        if summary is not None and operation.summary is None:
            operation.summary = summary
        if description is not None and operation.description is None:
            operation.description = description
        if operation_id is not None and operation.action not in decorated_ids:
            operation.operation_id = (
                f"{operation_id}_{OperationAction(operation.action).value}" if len(operations) > 1 else operation_id
            )


def _apply_docstring_descriptions(
    route_handler: Any, operations: list[DiscoveredOperation], *, config: "AsyncAPIConfig"
) -> None:
    if not config.use_handler_docstrings or not operations:
        return

    from litestar_asyncapi.asyncapi.utils.docstrings import get_handler_docstring

    docstring = get_handler_docstring(route_handler)
    if not docstring:
        return

    for operation in operations:
        if operation.description is None:
            operation.description = docstring


def _get_handler_string_attribute(route_handler: Any, name: str) -> str | None:
    value = getattr(route_handler, name, None)
    if isinstance(value, str):
        stripped = value.strip()
        return stripped or None
    if hasattr(route_handler, "opt") and isinstance(route_handler.opt, dict):
        opt_value = route_handler.opt.get(name)
        if isinstance(opt_value, str):
            stripped = opt_value.strip()
            return stripped or None
    return None
