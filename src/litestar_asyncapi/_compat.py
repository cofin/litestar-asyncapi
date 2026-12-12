import contextlib
import functools
import importlib
import operator
import sys
from dataclasses import dataclass, replace
from enum import Enum
from inspect import getclosurevars, unwrap
from random import Random
from types import SimpleNamespace, UnionType
from typing import Any, ClassVar, Union, cast, get_args, get_origin, get_type_hints

import msgspec
from litestar import Litestar
from litestar._openapi.datastructures import SchemaRegistry
from litestar._openapi.schema_generation.plugins.struct import StructSchemaPlugin
from litestar._openapi.schema_generation.schema import SchemaCreator
from litestar.channels.plugin import ChannelsPlugin
from litestar.dto import AbstractDTO
from litestar.exceptions import MissingDependencyException
from litestar.handlers.websocket_handlers.listener import WebsocketListener, WebsocketListenerRouteHandler
from litestar.handlers.websocket_handlers.stream import WebSocketStreamHandler
from litestar.openapi.spec import Example, Reference, Schema
from litestar.openapi.spec.base import BaseSchemaObject
from litestar.openapi.spec.base import _normalize_key as _native_normalize_key
from litestar.openapi.spec.enums import OpenAPIType
from litestar.params import KwargDefinition
from litestar.plugins import OpenAPISchemaPlugin
from litestar.types import Empty
from litestar.typing import FieldDefinition

__all__ = (
    "ChannelsPluginTopics",
    "NativeDTOPayload",
    "channels_plugin_topics",
    "create_schema_creator",
    "declared_schema_examples",
    "finalize_component_schemas",
    "generated_channels_mode",
    "generated_channels_plugin",
    "generated_channels_topic",
    "is_undefined_default",
    "iter_channels_plugins",
    "native_example_value",
    "normalize_native_schema",
    "resolve_annotation",
    "websocket_content_type",
    "websocket_handler_callback",
    "websocket_handler_name",
    "websocket_payload",
    "websocket_signature",
)


class _SchemaCreator(SchemaCreator):
    """Apply narrow wire-shape corrections around Litestar's native type engine."""

    __slots__ = ("_namespaces", "_null_schemas", "_signature_namespace", "null_fields")

    def __init__(self, *, signature_namespace: dict[str, Any] | None = None, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._signature_namespace = signature_namespace or {}
        self._namespaces: list[dict[str, Any]] = []
        self.null_fields: dict[int, set[str]] = {}
        self._null_schemas: dict[int, Schema] = {}

    def process_schema_result(self, field: FieldDefinition, schema: Schema) -> Schema | Reference:
        """Record explicit null defaults and keep zero-valued bounds that native truthiness checks drop."""
        if isinstance(field.kwarg_definition, KwargDefinition):
            for kwarg_name, schema_name in (
                ("min_items", "min_items"),
                ("max_items", "max_items"),
                ("min_length", "min_length"),
                ("max_length", "max_length"),
                ("ge", "minimum"),
                ("gt", "exclusive_minimum"),
                ("le", "maximum"),
                ("lt", "exclusive_maximum"),
            ):
                bound = getattr(field.kwarg_definition, kwarg_name, None)
                if (
                    isinstance(bound, (int, float))
                    and not isinstance(bound, bool)
                    and bound == 0
                    and getattr(schema, schema_name) is None
                ):
                    setattr(schema, schema_name, 0)
        if field.default is None:
            self.null_fields.setdefault(id(schema), set()).add("default")
            if field.is_const:
                self.null_fields[id(schema)].add("const")
        if isinstance(field.kwarg_definition, KwargDefinition):
            extra = field.kwarg_definition.schema_extra or {}
            for name in ("const", "default"):
                if name in extra and extra[name] is None:
                    self.null_fields.setdefault(id(schema), set()).add(name)
        if id(schema) in self.null_fields:
            self._null_schemas[id(schema)] = schema
        return super().process_schema_result(field, schema)

    def for_field_definition(self, field_definition: FieldDefinition) -> Schema | Reference:
        """Preserve tuple item types and cardinality from the Python annotation, including empty tuples."""
        if field_definition.is_forward_ref:
            namespace = self._namespaces[-1] if self._namespaces else {}
            carrier = SimpleNamespace(__annotations__={"payload": field_definition.raw})
            resolved = get_type_hints(
                carrier, globalns=namespace, localns=self._signature_namespace, include_extras=True
            )["payload"]
            field_definition = FieldDefinition.from_annotation(
                resolved,
                name=field_definition.name,
                default=field_definition.default,
                extra=field_definition.extra,
                kwarg_definition=field_definition.kwarg_definition,
            )
        annotation = field_definition.annotation
        args = get_args(annotation)
        if (
            get_origin(annotation) is not tuple
            or not hasattr(annotation, "__args__")
            or self.get_plugin_for(field_definition) is not None
        ):
            return super().for_field_definition(field_definition)
        if args and args[-1] is Ellipsis:
            items = self.for_field_definition(FieldDefinition.from_annotation(args[0]))
            return self.process_schema_result(field_definition, Schema(type=OpenAPIType.ARRAY, items=items))
        args = () if args == ((),) else args
        schema = Schema(
            type=OpenAPIType.ARRAY,
            prefix_items=[self.for_field_definition(FieldDefinition.from_annotation(arg)) for arg in args] or None,
        )
        result = self.process_schema_result(field_definition, schema)
        schema.min_items = max(len(args), schema.min_items if schema.min_items is not None else len(args))
        schema.max_items = min(len(args), schema.max_items if schema.max_items is not None else len(args))
        return result

    def for_optional_field(self, field_definition: FieldDefinition) -> Schema:
        """Keep an explicit null default on the optional field itself, not on its non-null members."""
        if field_definition.default is None:
            field_definition = replace(field_definition, default=Empty)
        return super().for_optional_field(field_definition)

    def for_plugin(self, field_definition: FieldDefinition, plugin: Any) -> Schema | Reference:
        """Reuse native field schemas while correcting msgspec's array wire layout."""
        annotation = field_definition.type_
        module = sys.modules.get(getattr(annotation, "__module__", ""))
        self._namespaces.append(vars(module) if module is not None else {})
        try:
            result = super().for_plugin(field_definition, plugin)
        finally:
            self._namespaces.pop()
        if (
            isinstance(plugin, StructSchemaPlugin)
            and isinstance(annotation, type)
            and issubclass(annotation, msgspec.Struct)
            and annotation.__struct_config__.array_like
        ):
            if isinstance(result, Reference):
                return result
            schema = self.schema_registry.get_schema_for_field_definition(field_definition)
            if schema.properties is not None:
                info = cast("msgspec.inspect.StructType", msgspec.inspect.type_info(annotation))
                properties = schema.properties
                names = [field.encode_name for field in info.fields]
                if info.tag_field:
                    names.insert(0, info.tag_field)
                schema.type = OpenAPIType.ARRAY
                schema.prefix_items = [properties[name] for name in names] or None
                schema.min_items = max(
                    (index + 1 for index, field in enumerate(info.fields) if field.required), default=0
                ) + bool(info.tag_field)
                if annotation.__struct_config__.forbid_unknown_fields:
                    schema.max_items = len(names)
                schema.properties = None
                schema.required = None
            return self.schema_registry.get_reference_for_field_definition(field_definition) or result
        return result


def create_schema_creator(app: Litestar) -> _SchemaCreator:
    """Create an isolated native registry using the application's schema plugins."""
    prefer_alias = True
    try:
        from litestar.plugins.pydantic import PydanticSchemaPlugin
    except MissingDependencyException:
        pass
    else:
        prefer_alias = next(
            (plugin.prefer_alias for plugin in app.plugins.openapi if isinstance(plugin, PydanticSchemaPlugin)), True
        )
    return _SchemaCreator(
        plugins=app.plugins.openapi,
        prefer_alias=prefer_alias,
        schema_registry=SchemaRegistry(),
        generate_examples=False,
        signature_namespace=app.signature_namespace,
    )


def finalize_component_schemas(creator: _SchemaCreator) -> dict[str, Any]:
    """Finalize and return native component schemas from the creator's isolated registry."""
    return creator.schema_registry.generate_components_schemas()


def resolve_annotation(annotation: Any, app: Litestar) -> FieldDefinition:
    """Resolve direct annotation names through the application's signature namespace."""
    if isinstance(annotation, str):
        annotation = app.signature_namespace.get(annotation, annotation)
        if isinstance(annotation, str):
            message = f"Unresolved payload annotation {annotation!r} in application signature namespace"
            raise TypeError(message)
    return annotation if isinstance(annotation, FieldDefinition) else FieldDefinition.from_annotation(annotation)


def _normalize_native_field_key(field: Any) -> str:
    if "alias" in field.metadata:
        alias = field.metadata["alias"]
        if not isinstance(alias, str):
            msg = 'metadata["alias"] must be a str'
            raise TypeError(msg)
        return alias
    return str(_native_normalize_key(field.name))


def normalize_native_schema(value: Any, null_fields: dict[int, set[str]] | None = None) -> Any:
    """Serialize native spec objects without pruning null entries from literal data."""
    if isinstance(value, BaseSchemaObject):
        exclude = value._exclude_fields
        nullable = (null_fields or {}).get(id(value), ())
        return {
            _normalize_native_field_key(field): normalize_native_schema(field_value, null_fields)
            for field in value._iter_fields()
            if field.name not in exclude
            and ((field_value := getattr(value, field.name)) is not None or field.name in nullable)
        }
    if isinstance(value, dict):
        return {key: normalize_native_schema(item, null_fields) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [normalize_native_schema(item, null_fields) for item in value]
    return value.value if isinstance(value, Enum) else value


def declared_schema_examples(field: FieldDefinition, creator: _SchemaCreator) -> list[Any] | None:
    """Read declared examples without finalizing the native registry's reference names.

    A single-member ``Optional`` payload reads the examples declared on its non-null member.
    """
    native: Schema | Reference = creator.for_field_definition(field)
    if isinstance(native, Reference):
        native = creator.schema_registry.from_reference(native).schema
    while native.examples is None and native.example is None and native.all_of and len(native.all_of) == 1:
        inner = native.all_of[0]
        native = creator.schema_registry.from_reference(inner).schema if isinstance(inner, Reference) else inner
    if native.examples is not None:
        return list(native.examples)
    if native.example is not None:
        return [native.example]
    members = [inner for inner in field.inner_types if not inner.is_none_type] if field.is_optional else []
    if len(members) == 1:
        return declared_schema_examples(members[0], creator)
    target = field.annotation
    while True:
        if hasattr(target, "__supertype__"):
            target = target.__supertype__
        elif hasattr(target, "__value__"):
            target = target.__value__
        else:
            break
    model_config = getattr(target, "model_config", None) or getattr(field.type_, "model_config", {})
    extra = model_config.get("json_schema_extra") if isinstance(model_config, dict) else None
    if isinstance(extra, dict):
        if "examples" in extra:
            return list(extra["examples"])
        if "example" in extra:
            return [extra["example"]]
    return None


def is_undefined_default(value: Any, app: Litestar) -> bool:
    """Return ``True`` for ``Empty``, ``msgspec.UNSET``, or any plugin undefined sentinel."""
    return (
        value is Empty
        or value is msgspec.UNSET
        or any(
            isinstance(plugin, OpenAPISchemaPlugin) and plugin.is_undefined_sentinel(value)
            for plugin in app.plugins.openapi
        )
    )


def _strip_unset_union(annotation: Any) -> Any:
    if get_origin(annotation) not in {Union, UnionType}:
        return annotation
    args = get_args(annotation)
    if msgspec.UnsetType not in args:
        return annotation
    remaining = tuple(arg for arg in args if arg is not msgspec.UnsetType)
    if not remaining:
        return annotation
    if len(remaining) == 1:
        return remaining[0]
    return functools.reduce(operator.or_, remaining)


def native_example_value(field: FieldDefinition, *, app: Litestar | None = None) -> Any:
    """Generate one isolated example without importing private Litestar example modules or pydantic."""
    try:
        from faker import Faker
    except ImportError as exc:
        package = "faker"
        raise MissingDependencyException(package, extra="faker") from exc
    try:
        from polyfactory.exceptions import MissingDependencyException as PolyfactoryMissingDependencyException
        from polyfactory.factories.base import BaseFactory
        from polyfactory.factories.dataclass_factory import DataclassFactory
        from polyfactory.field_meta import FieldMeta, Null
    except ImportError as exc:
        package = "polyfactory"
        raise MissingDependencyException(package, extra="polyfactory") from exc

    with contextlib.suppress(ImportError, PolyfactoryMissingDependencyException):
        importlib.import_module("polyfactory.factories.attrs_factory")

    faker = Faker()
    faker.seed_instance()

    class IsolatedExampleFactory(DataclassFactory[Example]):
        __slots__ = ()
        __model__ = Example
        __check_model__ = False
        __random_seed__: ClassVar[Any] = None
        __random__ = Random()
        __faker__ = faker
        __max_collection_length__ = 1
        __min_collection_length__ = 1

        @classmethod
        def _get_or_create_factory(cls, model: type[Any]) -> Any:
            factory = cast("Any", BaseFactory._get_or_create_factory).__func__(cls, model)
            return factory.create_factory(
                model,
                **{
                    **cls._get_config(),
                    "__random_seed__": None,
                    "__set_as_default_factory_for_type__": False,
                    "_get_or_create_factory": classmethod(
                        cast("Any", IsolatedExampleFactory._get_or_create_factory).__func__
                    ),
                },
            )

    default = (
        Null
        if (
            field.default is Empty
            or field.default is msgspec.UNSET
            or (app is not None and is_undefined_default(field.default, app))
        )
        else field.default
    )
    field_meta = FieldMeta.from_type(annotation=_strip_unset_union(field.annotation), default=default, name=field.name)
    return IsolatedExampleFactory.get_field_value(field_meta)


def websocket_signature(handler: Any) -> tuple[FieldDefinition | None, FieldDefinition | None, str, str] | None:
    """Read finalized native listener/stream fields and their frame carrier modes."""
    if isinstance(handler, WebsocketListenerRouteHandler):
        return handler.parsed_data_field, handler.parsed_return_field, handler._receive_mode, handler._send_mode
    if isinstance(handler, WebSocketStreamHandler):
        return None, handler.parsed_return_field, "text", handler._ws_stream_options.send_mode
    return None


def websocket_handler_callback(handler: Any) -> Any:
    """Return the user callback behind native listener and stream wrappers."""
    callback = handler.fn
    if isinstance(handler, WebsocketListenerRouteHandler):
        callback = callback._fn
    return unwrap(callback)


def websocket_handler_name(handler: Any) -> str:
    """Return the user callback ``__name__`` or listener class name behind native handler wrappers."""
    callback = websocket_handler_callback(handler)
    if isinstance(owner := getattr(callback, "__self__", None), WebsocketListener):
        return type(owner).__name__
    return str(getattr(callback, "__name__", handler.handler_name))


@dataclass(slots=True, frozen=True)
class ChannelsPluginTopics:
    """Topics a ``ChannelsPlugin`` was constructed with, and its arbitrary-channel setting."""

    topics: tuple[str, ...]
    arbitrary_channels_allowed: bool


def channels_plugin_topics(plugin: ChannelsPlugin, *, at_init: bool = False) -> ChannelsPluginTopics:
    """Read a plugin's configured topics and arbitrary-channel setting.

    With ``arbitrary_channels_allowed``, ``ChannelsPlugin.subscribe`` adds runtime topic names to the
    same private mapping as the configured ones. Those names are returned only during application
    init (``at_init=True``), before any subscription; afterwards an arbitrary-channel plugin reports no
    topics. Without arbitrary channels the mapping cannot grow, so it is always read.

    Args:
        plugin: The ChannelsPlugin to read.
        at_init: Whether the application is still initializing.

    Returns:
        The plugin's topic snapshot.
    """
    arbitrary = plugin._arbitrary_channels_allowed
    return ChannelsPluginTopics(
        topics=tuple(plugin._channels) if at_init or not arbitrary else (), arbitrary_channels_allowed=arbitrary
    )


def iter_channels_plugins(app: Litestar) -> tuple[ChannelsPlugin, ...]:
    """Return registered ChannelsPlugin instances in deterministic registration order."""
    return tuple(plugin for plugin in app.plugins.init if isinstance(plugin, ChannelsPlugin))


def generated_channels_plugin(handler: Any, app: Litestar) -> ChannelsPlugin | None:
    """Return the application ``ChannelsPlugin`` that generated a WebSocket handler, if any.

    Native Channels callbacks are recognized by owner and generated function identity.
    """
    callback = handler.fn
    plugins = iter_channels_plugins(app)
    owner = getattr(callback, "__self__", None)
    if owner in plugins and getattr(callback, "__func__", None) is ChannelsPlugin._ws_handler_func:
        return cast("ChannelsPlugin", owner)
    code = getattr(callback, "__code__", None)
    if code is None or code not in ChannelsPlugin._create_ws_handler_func.__code__.co_consts:
        return None
    owner = getclosurevars(callback).nonlocals.get("self")
    return cast("ChannelsPlugin", owner) if owner in plugins else None


def generated_channels_mode(handler: Any, app: Litestar) -> str | None:
    """Return the frame send mode of a ChannelsPlugin-generated handler, or ``None`` for other handlers."""
    plugin = generated_channels_plugin(handler, app)
    return plugin._socket_send_mode if plugin is not None else None


def generated_channels_topic(handler: Any) -> str | None:
    """Read the fixed topic captured by an identified native ChannelsPlugin callback."""
    callback = handler.fn
    if getattr(callback, "__closure__", None) is None:
        return None
    return cast("str | None", getclosurevars(callback).nonlocals.get("channel_name"))


def websocket_content_type(handler: Any, field: FieldDefinition, *, sending: bool) -> str | None:
    """Describe native logical serialization separately from text/binary frame carriage."""
    if (handler.resolve_return_dto() if sending else handler.resolve_data_dto()) is not None:
        return "application/json"
    if field.annotation is str:
        return "text/plain"
    if field.annotation is bytes:
        return "application/octet-stream"
    if isinstance(handler, WebSocketStreamHandler) and (field.annotation is Any or field.is_union):
        return None
    return "application/json"


@dataclass(slots=True)
class NativeDTOPayload:
    """Defer native DTO schema production until document component assembly."""

    field: FieldDefinition
    dto: type[AbstractDTO[Any]]
    handler_id: str

    def create_schema(self, creator: SchemaCreator) -> Schema | Reference:
        """Delegate transfer-model generation to the registered native DTO."""
        return self.dto.create_openapi_schema(
            field_definition=self.field, handler_id=self.handler_id, schema_creator=creator
        )


def websocket_payload(handler: Any, field: FieldDefinition, *, sending: bool) -> FieldDefinition | NativeDTOPayload:
    """Retain a handler's native DTO when it changes the transferred payload shape."""
    dto = handler.resolve_return_dto() if sending else handler.resolve_data_dto()
    return NativeDTOPayload(field, dto, handler.handler_id) if dto is not None else field
