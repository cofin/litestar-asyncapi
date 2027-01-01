import contextlib
import functools
import importlib
import inspect
import logging
import operator
import sys
import weakref
from collections.abc import Callable
from dataclasses import MISSING, dataclass, replace
from enum import Enum
from inspect import getclosurevars, unwrap
from random import Random
from types import ModuleType, SimpleNamespace, UnionType
from typing import TYPE_CHECKING, Any, ClassVar, Final, Union, cast, get_args, get_origin, get_type_hints

import msgspec
from litestar import Litestar
from litestar import plugins as litestar_plugins
from litestar._openapi.datastructures import SchemaRegistry
from litestar._openapi.schema_generation.schema import SchemaCreator
from litestar.channels.plugin import ChannelsPlugin
from litestar.dto import AbstractDTO
from litestar.enums import ParamType
from litestar.exceptions import ImproperlyConfiguredException, MissingDependencyException
from litestar.handlers.base import BaseRouteHandler
from litestar.handlers.websocket_handlers.listener import WebsocketListener, WebsocketListenerRouteHandler
from litestar.handlers.websocket_handlers.stream import WebSocketStreamHandler
from litestar.openapi.spec import Example, Reference, Schema
from litestar.openapi.spec.base import BaseSchemaObject
from litestar.openapi.spec.enums import OpenAPIType
from litestar.params import KwargDefinition
from litestar.plugins import OpenAPISchemaPlugin
from litestar.static_files import create_static_files_router
from litestar.types import Empty
from litestar.typing import FieldDefinition
from litestar.utils.sync import AsyncCallable

_StructSchemaPlugin: type[Any] | tuple[type[Any], ...]
try:
    from litestar._openapi.schema_generation.plugins.struct import StructSchemaPlugin as _StructSchemaPlugin
except ImportError:
    _StructSchemaPlugin = ()

if TYPE_CHECKING:
    from pathlib import Path

    from litestar.router import Router
    from litestar.types.internal_types import PathParameterDefinition

try:
    from litestar.plugins import ConfigurablePlugin, PluginConfig  # type: ignore[attr-defined]
except ImportError:
    from litestar_asyncapi._v2 import ConfigurablePlugin, PluginConfig  # type: ignore[assignment]

__all__ = (
    "IS_LITESTAR_V2",
    "ChannelsPluginTopics",
    "ConfigurablePlugin",
    "DTOPayload",
    "PluginConfig",
    "channels_plugin_topics",
    "create_schema_creator",
    "create_static_assets_router",
    "declared_schema_examples",
    "example_value",
    "finalize_component_schemas",
    "generated_channels_mode",
    "generated_channels_plugin",
    "generated_channels_topic",
    "handler_data_dto",
    "handler_path_parameters",
    "handler_return_dto",
    "handler_signature_namespace",
    "handler_type_encoders",
    "is_handler_registered",
    "is_undefined_default",
    "iter_channels_plugins",
    "kwarg_default",
    "make_app_ref",
    "missing_dependency",
    "normalize_schema",
    "resolve_annotation",
    "schema_creator_for_mode",
    "should_include_handler",
    "unwrap_optional_field",
    "websocket_content_type",
    "websocket_handler_callback",
    "websocket_handler_name",
    "websocket_payload",
    "websocket_signature",
)

logger = logging.getLogger(__name__)

IS_LITESTAR_V2: Final[bool] = hasattr(BaseRouteHandler, "ownership_layers")
_v2_module: ModuleType | None = None
if IS_LITESTAR_V2:
    from litestar_asyncapi import _v2 as _v2_module

_SCHEMA_CREATOR_PARAMS: Final[frozenset[str]] = frozenset(inspect.signature(SchemaCreator.__init__).parameters)
_STATIC_ROUTER_PARAMS: Final[frozenset[str]] = frozenset(inspect.signature(create_static_files_router).parameters)
_HAS_PROCESS_SCHEMA_RESULT: Final[bool] = hasattr(SchemaCreator, "process_schema_result")
_HAS_APPLY_USE_SITE_METADATA: Final[bool] = hasattr(SchemaCreator, "_apply_use_site_metadata")
_JSON_SCHEMA_SUBSCHEMA_MAPPINGS: Final[tuple[tuple[str, str], ...]] = (
    ("properties", "properties"),
    ("patternProperties", "pattern_properties"),
    ("dependentSchemas", "dependent_schemas"),
)
_JSON_SCHEMA_SUBSCHEMA_SEQUENCES: Final[tuple[tuple[str, str], ...]] = (
    ("allOf", "all_of"),
    ("anyOf", "any_of"),
    ("oneOf", "one_of"),
    ("prefixItems", "prefix_items"),
)
_JSON_SCHEMA_SUBSCHEMA_FIELDS: Final[tuple[tuple[str, str], ...]] = (
    ("items", "items"),
    ("additionalProperties", "additional_properties"),
    ("contains", "contains"),
    ("not", "schema_not"),
    ("if", "schema_if"),
    ("then", "then"),
    ("else", "schema_else"),
    ("propertyNames", "property_names"),
    ("unevaluatedItems", "unevaluated_items"),
    ("unevaluatedProperties", "unevaluated_properties"),
    ("contentSchema", "content_schema"),
)


class _AsyncAPIMissingDependencyException(MissingDependencyException):
    """Missing optional dependency exception pointing at ``litestar-asyncapi`` extras."""

    def __init__(self, package: str, *, extra: str) -> None:
        detail = (
            f"Package {package!r} is not installed but required. You can install it by running "
            f"`pip install 'litestar-asyncapi[{extra}]'` to install litestar-asyncapi with the required extra "
            f"or 'pip install {package}' to install the package separately"
        )
        super(MissingDependencyException, self).__init__(detail)


def missing_dependency(package: str, *, extra: str) -> MissingDependencyException:
    """Return a ``MissingDependencyException`` pointing at the matching ``litestar-asyncapi`` extra."""
    return _AsyncAPIMissingDependencyException(package, extra=extra)


def make_app_ref(app: Litestar) -> Callable[[], Litestar | None]:
    """Return a weak reference to ``app`` when supported, else a strong-reference fallback."""
    try:
        return weakref.ref(app)
    except TypeError:
        return lambda: app


def is_handler_registered(handler: Any) -> bool:
    """Return whether a route handler has already been registered on an application."""
    if _v2_module is not None:
        return cast("bool", _v2_module.is_handler_registered(handler))
    return hasattr(handler, "_injection_setup")


def create_static_assets_router(path: str, directory: "Path", *, name: str) -> "Router":
    """Create a static files router with explicit schema exclusion and safe symlink handling."""
    kwargs: dict[str, Any] = {"include_in_schema": False}
    if "allow_symlinks_outside_directory" in _STATIC_ROUTER_PARAMS:
        kwargs["allow_symlinks_outside_directory"] = False
    return create_static_files_router(path, directories=[directory], name=name, **kwargs)


def unwrap_optional_field(field: FieldDefinition) -> FieldDefinition:
    """Return the sole non-null inner field for a single-member ``Optional``, else ``field``."""
    if not field.is_optional:
        return field
    non_null = [inner for inner in field.inner_types if not inner.is_none_type]
    return non_null[0] if len(non_null) == 1 else field


def should_include_handler(handler: Any) -> bool:
    """Return whether a route handler should appear in the AsyncAPI document."""
    if _v2_module is not None:
        return cast("bool", _v2_module.should_include_handler(handler))
    from litestar_asyncapi.plugins.core import AsyncAPIRouteConfig

    for plugin_config in getattr(handler, "plugin_configs", ()):
        if isinstance(plugin_config, AsyncAPIRouteConfig) and plugin_config.include_in_schema is not None:
            return plugin_config.include_in_schema
    opt_flag = handler.opt.get("include_in_schema")
    if isinstance(opt_flag, bool):
        return opt_flag
    include_flag = getattr(handler, "include_in_schema", None)
    if isinstance(include_flag, bool):
        return include_flag
    return True


def handler_path_parameters(
    handler: Any, path_parameters: "dict[str, PathParameterDefinition]"
) -> dict[str, FieldDefinition]:
    """Return resolved path parameter field definitions for a route handler."""
    if _v2_module is not None:
        return cast("dict[str, FieldDefinition]", _v2_module.handler_path_parameters(handler, path_parameters))
    setup = getattr(handler, "_injection_setup", None)
    if setup is None:
        return {}
    return {
        definition.name: definition.field_definition
        for definition in setup.request_parameter_definitions.values()
        if definition.param_type is ParamType.PATH and definition.name in path_parameters
    }


def kwarg_default(kwarg: Any) -> Any:
    """Return the default value carried on a ``KwargDefinition``, or ``Empty`` on Litestar 3."""
    if _v2_module is not None:
        return _v2_module.kwarg_default(kwarg)
    return Empty


def handler_type_encoders(handler: Any) -> Any:
    """Return the resolved type encoders mapping for a route handler."""
    if _v2_module is not None:
        return _v2_module.handler_type_encoders(handler)
    return getattr(handler, "type_encoders", None)


def handler_signature_namespace(handler: Any) -> dict[str, Any]:
    """Return the resolved signature namespace mapping for a route handler."""
    if _v2_module is not None:
        return cast("dict[str, Any]", _v2_module.handler_signature_namespace(handler))
    namespace = getattr(handler, "signature_namespace", None)
    return dict(namespace) if isinstance(namespace, dict) else {}


def handler_data_dto(handler: Any) -> type[AbstractDTO[Any]] | None:
    """Return the resolved data DTO for a route handler."""
    if _v2_module is not None:
        return cast("type[AbstractDTO[Any]] | None", _v2_module.handler_data_dto(handler))
    return cast("type[AbstractDTO[Any]] | None", getattr(handler, "data_dto", None))


def handler_return_dto(handler: Any) -> type[AbstractDTO[Any]] | None:
    """Return the resolved return DTO for a route handler."""
    if _v2_module is not None:
        return cast("type[AbstractDTO[Any]] | None", _v2_module.handler_return_dto(handler))
    return cast("type[AbstractDTO[Any]] | None", getattr(handler, "return_dto", None))


def _record_json_schema_nulls(
    json_schema: Any, converted: Any, null_fields: dict[int, set[str]], null_schemas: dict[int, Schema]
) -> None:
    """Record explicit null ``default`` and ``const`` entries preserved from JSON Schema dicts."""
    if not isinstance(json_schema, dict) or not isinstance(converted, Schema):
        return
    for keyword in ("default", "const"):
        if keyword in json_schema and json_schema[keyword] is None:
            null_fields.setdefault(id(converted), set()).add(keyword)
            null_schemas[id(converted)] = converted
    for json_key, attr in _JSON_SCHEMA_SUBSCHEMA_MAPPINGS:
        raw_map = json_schema.get(json_key)
        converted_map = getattr(converted, attr, None)
        if isinstance(raw_map, dict) and isinstance(converted_map, dict):
            for name, raw_child in raw_map.items():
                if name in converted_map:
                    _record_json_schema_nulls(raw_child, converted_map[name], null_fields, null_schemas)
    for json_key, attr in _JSON_SCHEMA_SUBSCHEMA_SEQUENCES:
        raw_seq = json_schema.get(json_key)
        converted_seq = getattr(converted, attr, None)
        if isinstance(raw_seq, list) and isinstance(converted_seq, list):
            target_seq = (
                converted_seq[1:] if json_key == "allOf" and len(converted_seq) == len(raw_seq) + 1 else converted_seq
            )
            for raw_child, converted_child in zip(raw_seq, target_seq, strict=False):
                _record_json_schema_nulls(raw_child, converted_child, null_fields, null_schemas)
    for json_key, attr in _JSON_SCHEMA_SUBSCHEMA_FIELDS:
        if json_key not in json_schema:
            continue
        raw_child = json_schema[json_key]
        converted_child = getattr(converted, attr, None)
        if json_key == "items" and isinstance(raw_child, list):
            seq_target = (
                converted_child if isinstance(converted_child, list) else getattr(converted, "prefix_items", None)
            )
            if isinstance(seq_target, list):
                for raw_item, converted_item in zip(raw_child, seq_target, strict=False):
                    _record_json_schema_nulls(raw_item, converted_item, null_fields, null_schemas)
        else:
            _record_json_schema_nulls(raw_child, converted_child, null_fields, null_schemas)


class _SchemaRegistry(SchemaRegistry):
    """Preserve explicit null ``default`` and ``const`` values converted from JSON Schema dicts."""

    def __init__(self) -> None:
        super().__init__()
        self.null_fields: dict[int, set[str]] = {}
        self.null_schemas: dict[int, Schema] = {}

    def _convert_json_schema(self, json_schema: dict[str, Any], *args: Any, **kwargs: Any) -> Schema | Reference:
        converted = cast("Any", super())._convert_json_schema(json_schema, *args, **kwargs)
        _record_json_schema_nulls(json_schema, converted, self.null_fields, self.null_schemas)
        return cast("Schema | Reference", converted)


class _SchemaCreator(SchemaCreator):
    """Apply narrow wire-shape corrections around Litestar's native type engine."""

    __slots__ = ("_namespaces", "_null_schemas", "_signature_namespace", "null_fields")

    def __init__(self, *, signature_namespace: dict[str, Any] | None = None, **kwargs: Any) -> None:
        if "signature_namespace" in _SCHEMA_CREATOR_PARAMS:
            kwargs["signature_namespace"] = signature_namespace
        super().__init__(**kwargs)
        self._signature_namespace = signature_namespace or {}
        self._namespaces: list[dict[str, Any]] = []
        if isinstance(self.schema_registry, _SchemaRegistry):
            self.null_fields = self.schema_registry.null_fields
            self._null_schemas = self.schema_registry.null_schemas
        else:
            self.null_fields = {}
            self._null_schemas = {}

    @property
    def active_signature_namespace(self) -> dict[str, Any]:
        """Return the resolved signature namespace attached to this creator."""
        return self._signature_namespace

    def _record_field_metadata(self, field: FieldDefinition, schema: Schema) -> None:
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

    def _apply_use_site_metadata(self, field: FieldDefinition, schema: Schema) -> None:
        """Apply Litestar 3 use-site metadata while keeping zero bounds and explicit null defaults."""
        if _HAS_APPLY_USE_SITE_METADATA:
            cast("Any", super())._apply_use_site_metadata(field, schema)
        self._record_field_metadata(field, schema)

    def process_schema_result(self, field: FieldDefinition, schema: Schema) -> Schema | Reference:
        """Record explicit null defaults and zero bounds on Litestar versions using ``process_schema_result``."""
        self._record_field_metadata(field, schema)
        return cast("Schema | Reference", cast("Any", super()).process_schema_result(field, schema))

    def _finalize_field_schema(self, field: FieldDefinition, schema: Schema) -> Schema | Reference:
        if _HAS_PROCESS_SCHEMA_RESULT:
            return self.process_schema_result(field, schema)
        self._apply_use_site_metadata(field, schema)
        apply_examples = getattr(self, "_apply_generated_examples", None)
        if callable(apply_examples):
            apply_examples(field, schema)
        return schema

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
            return self._finalize_field_schema(field_definition, Schema(type=OpenAPIType.ARRAY, items=items))
        args = () if args == ((),) else args
        schema = Schema(
            type=OpenAPIType.ARRAY,
            prefix_items=[self.for_field_definition(FieldDefinition.from_annotation(arg)) for arg in args] or None,
        )
        result = self._finalize_field_schema(field_definition, schema)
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
            isinstance(plugin, _StructSchemaPlugin)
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


def _plugin_configs_number(
    plugin_configs: Any, registry: SchemaRegistry, type_plugins: tuple[Any, ...], mode: str
) -> int:
    get_number = getattr(registry, "get_plugin_configs_number", None)
    if not callable(get_number):
        return 0
    return cast(
        "int",
        get_number({
            plugin: config
            for config in plugin_configs
            for plugin in type_plugins
            if isinstance(plugin, config.plugin_class) and config.alters_schema(mode)
        }),
    )


def _merge_signature_namespace(app: Litestar, route_handler: Any = None) -> dict[str, Any]:
    if route_handler is None:
        return dict(app.signature_namespace)
    return {**app.signature_namespace, **handler_signature_namespace(route_handler)}


def create_schema_creator(app: Litestar) -> _SchemaCreator:
    """Create an isolated native registry using the application's schema plugins."""
    registry = _SchemaRegistry()
    kwargs: dict[str, Any] = {
        "plugins": app.plugins.openapi,
        "schema_registry": registry,
        "generate_examples": False,
        "signature_namespace": app.signature_namespace,
    }
    if "prefer_alias" in _SCHEMA_CREATOR_PARAMS and _v2_module is not None:
        kwargs["prefer_alias"] = _v2_module.pydantic_prefer_alias(app)
    type_plugins: tuple[Any, ...] = ()
    if "type_plugins" in _SCHEMA_CREATOR_PARAMS:
        type_plugin_cls = getattr(litestar_plugins, "TypePlugin", None)
        get_configurable = getattr(app.plugins, "get_configurable", None)
        if type_plugin_cls is not None and callable(get_configurable):
            type_plugins = tuple(cast("Any", get_configurable(type_plugin_cls)))
        kwargs["type_plugins"] = type_plugins
    if "schema_mode" in _SCHEMA_CREATOR_PARAMS:
        kwargs["schema_mode"] = "decode"
    if "plugin_configs_number" in _SCHEMA_CREATOR_PARAMS:
        kwargs["plugin_configs_number"] = _plugin_configs_number(
            getattr(app, "plugin_configs", ()), registry, type_plugins, "decode"
        )
    if "handler_type_encoders" in _SCHEMA_CREATOR_PARAMS:
        kwargs["handler_type_encoders"] = app.type_encoders
    if "handler_type_decoders" in _SCHEMA_CREATOR_PARAMS:
        kwargs["handler_type_decoders"] = getattr(app, "type_decoders", None)
    return _SchemaCreator(**kwargs)


def schema_creator_for_mode(
    creator: _SchemaCreator, app: Litestar, mode: str, *, route_handler: Any = None
) -> _SchemaCreator:
    """Return a creator sharing ``creator.schema_registry`` configured for ``mode`` and ``route_handler``."""
    signature_namespace = _merge_signature_namespace(app, route_handler)
    if "schema_mode" not in _SCHEMA_CREATOR_PARAMS:
        if route_handler is None or signature_namespace == creator.active_signature_namespace:
            return creator
        if _v2_module is not None:
            return cast(
                "_SchemaCreator",
                _v2_module.schema_creator_for_v2(
                    creator,
                    creator_cls=_SchemaCreator,
                    signature_namespace=signature_namespace,
                    params=_SCHEMA_CREATOR_PARAMS,
                ),
            )
        return _SchemaCreator(
            plugins=creator.plugins,
            schema_registry=creator.schema_registry,
            generate_examples=False,
            signature_namespace=signature_namespace,
        )

    plugin_configs = (
        getattr(route_handler, "plugin_configs", ())
        if route_handler is not None
        else getattr(app, "plugin_configs", ())
    )
    type_plugins = tuple(getattr(creator, "type_plugins", ()))
    plugin_configs_number = _plugin_configs_number(plugin_configs, creator.schema_registry, type_plugins, mode)
    if (
        route_handler is None
        and getattr(creator, "schema_mode", None) == mode
        and getattr(creator, "plugin_configs_number", 0) == plugin_configs_number
    ):
        return creator

    encoders = handler_type_encoders(route_handler) if route_handler is not None else app.type_encoders
    if encoders is None:
        encoders = app.type_encoders
    decoders = (
        getattr(route_handler, "type_decoders", None)
        if route_handler is not None
        else getattr(app, "type_decoders", None)
    )
    changes: dict[str, Any] = {"schema_mode": mode, "plugin_configs_number": plugin_configs_number}
    if "signature_namespace" in _SCHEMA_CREATOR_PARAMS:
        changes["signature_namespace"] = signature_namespace
    if "handler_type_encoders" in _SCHEMA_CREATOR_PARAMS:
        changes["handler_type_encoders"] = encoders
    if "handler_type_decoders" in _SCHEMA_CREATOR_PARAMS:
        changes["handler_type_decoders"] = decoders

    replace_fn = getattr(creator, "replace", None)
    if callable(replace_fn):
        replaced = replace_fn(**changes)
        if isinstance(replaced, _SchemaCreator):
            return replaced

    fallback_kwargs: dict[str, Any] = {
        "plugins": creator.plugins,
        "schema_registry": creator.schema_registry,
        "generate_examples": False,
        "signature_namespace": signature_namespace,
        **changes,
    }
    if "type_plugins" in _SCHEMA_CREATOR_PARAMS:
        fallback_kwargs["type_plugins"] = type_plugins
    return _SchemaCreator(**fallback_kwargs)


def finalize_component_schemas(creator: _SchemaCreator) -> dict[str, Any]:
    """Finalize and return native component schemas from the creator's isolated registry."""
    return creator.schema_registry.generate_components_schemas()


def resolve_annotation(annotation: Any, app: Litestar, *, route_handler: Any = None) -> FieldDefinition:
    """Resolve direct annotation names through the handler and application signature namespaces."""
    if isinstance(annotation, str):
        namespace = _merge_signature_namespace(app, route_handler)
        annotation = namespace.get(annotation, annotation)
        if isinstance(annotation, str):
            message = f"Unresolved payload annotation {annotation!r} in application signature namespace"
            raise TypeError(message)
    return annotation if isinstance(annotation, FieldDefinition) else FieldDefinition.from_annotation(annotation)


def _normalize_openapi_key(key: str) -> str:
    if key.endswith("_in"):
        return "in"
    if key.startswith("schema_"):
        return key.removeprefix("schema_")
    if "_" in key:
        first, *rest = key.split("_")
        return first + "".join(component.title() for component in rest)
    return "$ref" if key == "ref" else key


def _normalize_field_key(field: Any) -> str:
    if "alias" in field.metadata:
        alias = field.metadata["alias"]
        if not isinstance(alias, str):
            msg = 'metadata["alias"] must be a str'
            raise TypeError(msg)
        return alias
    return _normalize_openapi_key(field.name)


def normalize_schema(value: Any, null_fields: dict[int, set[str]] | None = None) -> Any:
    """Serialize native spec objects without pruning null entries from literal data."""
    if isinstance(value, BaseSchemaObject):
        exclude = value._exclude_fields
        nullable = (null_fields or {}).get(id(value), ())
        return {
            _normalize_field_key(field): normalize_schema(field_value, null_fields)
            for field in value._iter_fields()
            if field.name not in exclude
            and ((field_value := getattr(value, field.name)) is not None or field.name in nullable)
        }
    if isinstance(value, dict):
        return {key: normalize_schema(item, null_fields) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [normalize_schema(item, null_fields) for item in value]
    return value.value if isinstance(value, Enum) else value


def _resolve_schema_node(node: Schema | Reference, creator: _SchemaCreator) -> Schema | None:
    if isinstance(node, Schema):
        return node
    try:
        return creator.schema_registry.from_reference(node).schema
    except (ImproperlyConfiguredException, KeyError):
        logger.debug("Skipping unresolved schema reference %r during example lookup", node.ref, exc_info=True)
        return None


def declared_schema_examples(field: FieldDefinition, creator: _SchemaCreator) -> list[Any] | None:
    """Read declared examples without finalizing the native registry's reference names.

    A single-member ``Optional`` payload reads the examples declared on its non-null member.
    """
    native = _resolve_schema_node(creator.for_field_definition(field), creator)
    while (
        native is not None
        and native.examples is None
        and native.example is None
        and native.all_of
        and len(native.all_of) == 1
    ):
        native = _resolve_schema_node(native.all_of[0], creator)
    if native is not None:
        if native.examples is not None:
            return list(native.examples)
        if native.example is not None:
            return [native.example]
    unwrapped = unwrap_optional_field(field)
    if unwrapped is not field:
        return declared_schema_examples(unwrapped, creator)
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
    """Return ``True`` for ``Empty``, ``MISSING``, ``msgspec`` sentinels, ``PydanticUndefined``, ``attrs.NOTHING``, or plugin sentinels."""
    if value is Empty or value is MISSING or value is msgspec.UNSET or value is msgspec.NODEFAULT:
        return True
    pydantic_core = sys.modules.get("pydantic_core")
    if pydantic_core is not None:
        pydantic_undefined = getattr(pydantic_core, "PydanticUndefined", Empty)
        if pydantic_undefined is not Empty and value is pydantic_undefined:
            return True
    attrs_module = sys.modules.get("attrs")
    if attrs_module is not None:
        attrs_nothing = getattr(attrs_module, "NOTHING", Empty)
        if attrs_nothing is not Empty and value is attrs_nothing:
            return True
    return any(
        isinstance(plugin, OpenAPISchemaPlugin) and plugin.is_undefined_sentinel(value)
        for plugin in app.plugins.openapi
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


def example_value(field: FieldDefinition, *, app: Litestar | None = None) -> Any:
    """Generate one isolated example without importing private Litestar example modules or pydantic."""
    try:
        from faker import Faker
    except ImportError as exc:
        package = "faker"
        raise missing_dependency(package, extra="examples") from exc
    try:
        from polyfactory.exceptions import MissingDependencyException as PolyfactoryMissingDependencyException
        from polyfactory.factories.base import BaseFactory
        from polyfactory.factories.dataclass_factory import DataclassFactory
        from polyfactory.field_meta import FieldMeta, Null
    except ImportError as exc:
        package = "polyfactory"
        raise missing_dependency(package, extra="examples") from exc

    with contextlib.suppress(ImportError, PolyfactoryMissingDependencyException):
        importlib.import_module("polyfactory.factories.attrs_factory")

    faker = Faker()
    faker.seed_instance()

    class _ExampleFactory(DataclassFactory[Example]):
        __slots__ = ()
        __model__ = Example
        __check_model__ = False
        __random_seed__: ClassVar[Any] = None
        __random__ = Random()
        __faker__ = faker
        __max_collection_length__ = 1
        __min_collection_length__ = 1

        @classmethod
        def _get_or_create_factory(cls, model: type[Any], *args: Any, **kwargs: Any) -> Any:
            factory = cast("Any", BaseFactory._get_or_create_factory).__func__(cls, model, *args, **kwargs)
            return factory.create_factory(
                model,
                **{
                    **cls._get_config(),
                    "__random_seed__": None,
                    "__set_as_default_factory_for_type__": False,
                    "_get_or_create_factory": classmethod(cast("Any", _ExampleFactory._get_or_create_factory).__func__),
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
    return _ExampleFactory.get_field_value(field_meta)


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
        callback = getattr(callback, "_fn", callback)
    if isinstance(callback, AsyncCallable):
        callback = callback.func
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
    """Return registered ChannelsPlugin instances in registration order."""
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
    if (handler_return_dto(handler) if sending else handler_data_dto(handler)) is not None:
        return "application/json"
    target = unwrap_optional_field(field) if sending and isinstance(handler, WebsocketListenerRouteHandler) else field
    if target.annotation is str:
        return "text/plain"
    if target.annotation is bytes:
        return "application/octet-stream"
    if isinstance(handler, WebSocketStreamHandler) and (field.annotation is Any or field.is_union):
        return None
    return "application/json"


@dataclass(slots=True)
class DTOPayload:
    """Defer DTO schema production until document component assembly."""

    field: FieldDefinition
    dto: type[AbstractDTO[Any]]
    route_handler: Any

    def create_schema(self, creator: SchemaCreator) -> Schema | Reference:
        """Delegate transfer-model generation to the registered DTO."""
        if _v2_module is not None:
            return cast(
                "Schema | Reference",
                _v2_module.create_dto_schema(
                    self.dto, field_definition=self.field, route_handler=self.route_handler, schema_creator=creator
                ),
            )
        create_openapi_schema = cast("Any", self.dto.create_openapi_schema)
        return cast(
            "Schema | Reference",
            create_openapi_schema(
                field_definition=self.field, route_handler=self.route_handler, schema_creator=creator
            ),
        )


def websocket_payload(handler: Any, field: FieldDefinition, *, sending: bool) -> FieldDefinition | DTOPayload:
    """Retain a handler's DTO when it changes the transferred payload shape."""
    dto = handler_return_dto(handler) if sending else handler_data_dto(handler)
    return DTOPayload(field, dto, handler) if dto is not None else field
