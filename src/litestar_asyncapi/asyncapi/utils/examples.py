import sys
import warnings
from typing import TYPE_CHECKING, Any, Final

from litestar import Litestar
from litestar.exceptions import MissingDependencyException, SerializationException
from litestar.params import KwargDefinition
from litestar.types import Empty
from litestar.typing import FieldDefinition

from litestar_asyncapi._compat import (
    default_app,
    example_value,
    handler_type_encoders,
    is_undefined_default,
    kwarg_default,
)
from litestar_asyncapi.asyncapi.serialization import normalize_json_value
from litestar_asyncapi.spec import MessageExample
from litestar_asyncapi.spec.base import UNSET

if TYPE_CHECKING:
    from litestar_asyncapi import AsyncAPIConfig

__all__ = ("generate_example", "normalize_examples")

_CONSTRAINT_ATTRS: Final[tuple[str, ...]] = (
    "min_length",
    "max_length",
    "pattern",
    "gt",
    "ge",
    "lt",
    "le",
    "multiple_of",
    "min_items",
    "max_items",
)


def _resolved_type_encoders(app: Litestar, route_handler: Any = None) -> Any:
    if route_handler is not None:
        encoders = handler_type_encoders(route_handler)
        if encoders is not None:
            return encoders
    return app.type_encoders


def normalize_examples(values: list[Any], *, app: Litestar, route_handler: Any = None) -> list[MessageExample]:
    """Normalize explicit values while preserving typed Message Example metadata."""
    type_encoders = _resolved_type_encoders(app, route_handler)
    result = []
    for value in values:
        if isinstance(value, MessageExample):
            result.append(
                MessageExample(
                    payload=normalize_json_value(value.payload, type_encoders) if value.payload is not UNSET else UNSET,
                    headers=normalize_json_value(value.headers, type_encoders) if value.headers is not None else None,
                    name=value.name,
                    summary=value.summary,
                )
            )
        else:
            result.append(MessageExample(payload=normalize_json_value(value, type_encoders)))
    return result


def _check_constraints(kwarg: Any) -> None:
    if isinstance(kwarg, KwargDefinition) and (
        any(getattr(kwarg, name, None) is not None for name in _CONSTRAINT_ATTRS) or kwarg.schema_extra
    ):
        message = "native example generation does not enforce direct Parameter constraints; supply an explicit example"
        raise ValueError(message)


def _polyfactory_parameter_exception() -> tuple[type[Exception], ...]:
    module = sys.modules.get("polyfactory.exceptions")
    parameter_exception = getattr(module, "ParameterException", None)
    if isinstance(parameter_exception, type) and issubclass(parameter_exception, Exception):
        return (parameter_exception,)
    return ()


def generate_example(
    field_definition: FieldDefinition,
    *,
    config: "AsyncAPIConfig",
    app: Litestar | None = None,
    route_handler: Any = None,
) -> Any:
    """Generate one wire value, or UNSET when automatic generation is disabled or fails."""
    if not config.create_examples:
        return UNSET
    app = app if app is not None else default_app()
    type_encoders = _resolved_type_encoders(app, route_handler)
    try:
        kwarg = field_definition.kwarg_definition
        default_from_kwarg = kwarg_default(kwarg) if isinstance(kwarg, KwargDefinition) else Empty
        if not is_undefined_default(default_from_kwarg, app):
            candidate = default_from_kwarg
        elif not is_undefined_default(field_definition.default, app):
            candidate = field_definition.default
        elif isinstance(kwarg, KwargDefinition) and kwarg.enum:
            candidate = kwarg.enum[0]
        else:
            _check_constraints(kwarg)
            candidate = example_value(field_definition, app=app)
        return normalize_json_value(candidate, type_encoders)
    except MissingDependencyException:
        raise
    except Exception as error:
        handled = (
            SerializationException,
            TypeError,
            ValueError,
            RecursionError,
            NameError,
            *_polyfactory_parameter_exception(),
        )
        if not isinstance(error, handled):
            raise
        warnings.warn(
            f"Omitting automatic AsyncAPI example for {field_definition.annotation!r}: {error}",
            UserWarning,
            stacklevel=2,
        )
        return UNSET
