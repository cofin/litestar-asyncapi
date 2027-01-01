"""Litestar 2.x compatibility helpers isolated for clean removal at Litestar 3.0 GA."""

import sys
from typing import TYPE_CHECKING, Any, ClassVar, Final, Generic, Self, TypeVar, cast

from litestar import constants as litestar_constants
from litestar import params as litestar_params
from litestar.types import Empty

if TYPE_CHECKING:
    from litestar._openapi.schema_generation.schema import SchemaCreator
    from litestar.dto import AbstractDTO
    from litestar.openapi.spec import Reference, Schema
    from litestar.types.internal_types import PathParameterDefinition
    from litestar.typing import FieldDefinition

__all__ = (
    "ConfigurablePlugin",
    "PluginConfig",
    "create_dto_schema",
    "handler_data_dto",
    "handler_path_parameters",
    "handler_return_dto",
    "handler_signature_namespace",
    "handler_type_encoders",
    "is_handler_registered",
    "kwarg_default",
    "pydantic_prefer_alias",
    "schema_creator_for_v2",
    "should_include_handler",
)

ConfigT = TypeVar("ConfigT", bound="PluginConfig | None")


class PluginConfig:
    """Fallback base for Litestar 2 where ``litestar.plugins.PluginConfig`` does not exist."""

    __slots__ = ()
    plugin_class: ClassVar[type[Any]]

    def merge(self, outer: Any) -> Self:
        """Return the closer layer configuration by default."""
        del outer
        return self


class ConfigurablePlugin(Generic[ConfigT]):
    """Fallback base for Litestar 2 where ``litestar.plugins.ConfigurablePlugin`` does not exist."""

    __slots__ = ()


def should_include_handler(handler: Any) -> bool:
    """Return whether a route handler is included via Litestar 2 ownership layers or ``opt``."""
    opt_flag = handler.opt.get("include_in_schema")
    if isinstance(opt_flag, bool):
        return opt_flag
    if hasattr(handler, "resolve_include_in_schema"):
        return bool(handler.resolve_include_in_schema())
    included = True
    for layer in handler.ownership_layers:
        layer_flag = getattr(layer, "include_in_schema", None)
        if isinstance(layer_flag, bool):
            included = layer_flag
    return included


_RESERVED_KWARGS: Final[tuple[str, ...]] = getattr(litestar_constants, "RESERVED_KWARGS", ())
_DEPENDENCY_KWARG: Final[type[Any] | tuple[type[Any], ...]] = getattr(litestar_params, "DependencyKwarg", ())
_RESERVED_PARAM_NAMES: Final[frozenset[str]] = frozenset((
    *_RESERVED_KWARGS,
    "receive",
    "send",
    "connection_lifespan_dependencies",
))


def handler_path_parameters(
    handler: Any, path_parameters: "dict[str, PathParameterDefinition]"
) -> "dict[str, FieldDefinition]":
    """Extract non-DI, non-reserved path parameter fields from a Litestar 2 route handler."""
    sig_params = handler.parsed_fn_signature.parameters
    dependencies = set(handler.resolve_dependencies())
    result: dict[str, FieldDefinition] = {}
    for name in path_parameters:
        field_def = sig_params.get(name)
        if (
            field_def is None
            or name in _RESERVED_PARAM_NAMES
            or name in dependencies
            or isinstance(field_def.kwarg_definition, _DEPENDENCY_KWARG)
        ):
            continue
        result[name] = field_def
    return result


def kwarg_default(kwarg: Any) -> Any:
    """Return a Litestar 2 ``KwargDefinition.default`` value or ``Empty``."""
    return getattr(kwarg, "default", Empty)


def handler_type_encoders(handler: Any) -> Any:
    """Resolve type encoders from a Litestar 2 route handler."""
    return handler.resolve_type_encoders()


def handler_signature_namespace(handler: Any) -> dict[str, Any]:
    """Resolve the signature namespace from a Litestar 2 route handler."""
    return cast("dict[str, Any]", handler.resolve_signature_namespace())


def handler_data_dto(handler: Any) -> "type[AbstractDTO[Any]] | None":
    """Resolve the data DTO from a Litestar 2 route handler."""
    return cast("type[AbstractDTO[Any]] | None", handler.resolve_data_dto())


def handler_return_dto(handler: Any) -> "type[AbstractDTO[Any]] | None":
    """Resolve the return DTO from a Litestar 2 route handler."""
    return cast("type[AbstractDTO[Any]] | None", handler.resolve_return_dto())


def is_handler_registered(handler: Any) -> bool:
    """Return whether a Litestar 2 route handler is already bound to an owner."""
    return getattr(handler, "owner", None) is not None


def pydantic_prefer_alias(app: Any) -> bool:
    """Return the configured ``prefer_alias`` flag from a Litestar 2 ``PydanticSchemaPlugin``."""
    module = sys.modules.get("litestar.plugins.pydantic")
    plugin_cls = getattr(module, "PydanticSchemaPlugin", None)
    if not isinstance(plugin_cls, type):
        return True
    return next(
        (getattr(plugin, "prefer_alias", True) for plugin in app.plugins.openapi if isinstance(plugin, plugin_cls)),
        True,
    )


def schema_creator_for_v2(
    creator: Any, *, creator_cls: type[Any], signature_namespace: dict[str, Any], params: frozenset[str]
) -> Any:
    """Build a Litestar 2 ``_SchemaCreator`` sharing ``creator.schema_registry`` with updated namespace."""
    v2_kwargs: dict[str, Any] = {
        "plugins": creator.plugins,
        "schema_registry": creator.schema_registry,
        "generate_examples": False,
        "signature_namespace": signature_namespace,
    }
    if "prefer_alias" in params:
        v2_kwargs["prefer_alias"] = getattr(creator, "prefer_alias", True)
    return creator_cls(**v2_kwargs)


def create_dto_schema(
    dto: "type[AbstractDTO[Any]]",
    *,
    field_definition: "FieldDefinition",
    route_handler: Any,
    schema_creator: "SchemaCreator",
) -> "Schema | Reference":
    """Generate an OpenAPI schema from a Litestar 2 DTO using ``handler_id``."""
    create_openapi_schema = cast("Any", dto.create_openapi_schema)
    return cast(
        "Schema | Reference",
        create_openapi_schema(
            field_definition=field_definition, handler_id=route_handler.handler_id, schema_creator=schema_creator
        ),
    )
