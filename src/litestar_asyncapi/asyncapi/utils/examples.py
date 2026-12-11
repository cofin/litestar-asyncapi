import sys
import warnings
from typing import TYPE_CHECKING, Any

from litestar import Litestar
from litestar.exceptions import MissingDependencyException, SerializationException
from litestar.params import KwargDefinition
from litestar.typing import FieldDefinition

from litestar_asyncapi._compat import is_undefined_default, native_example_value
from litestar_asyncapi.asyncapi.serialization import normalize_json_value
from litestar_asyncapi.spec import MessageExample
from litestar_asyncapi.spec.base import UNSET

if TYPE_CHECKING:
    from litestar_asyncapi import AsyncAPIConfig

__all__ = ("generate_example", "normalize_examples")


def normalize_examples(values: list[Any], *, app: Litestar) -> list[MessageExample]:
    """Normalize explicit values while preserving typed Message Example metadata."""
    result = []
    for value in values:
        if isinstance(value, MessageExample):
            result.append(
                MessageExample(
                    payload=normalize_json_value(value.payload, app.type_encoders)
                    if value.payload is not UNSET
                    else UNSET,
                    headers=normalize_json_value(value.headers, app.type_encoders)
                    if value.headers is not None
                    else None,
                    name=value.name,
                    summary=value.summary,
                )
            )
        else:
            result.append(MessageExample(payload=normalize_json_value(value, app.type_encoders)))
    return result


def _check_constraints(kwarg: Any) -> None:
    constraints = (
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
    if isinstance(kwarg, KwargDefinition) and (
        any(getattr(kwarg, name, None) is not None for name in constraints) or kwarg.schema_extra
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
    field_definition: FieldDefinition, *, config: "AsyncAPIConfig", app: Litestar | None = None
) -> Any:
    """Generate one wire value, or UNSET when automatic generation is disabled or fails."""
    if not config.create_examples:
        return UNSET
    app = app if app is not None else Litestar([])
    try:
        kwarg = field_definition.kwarg_definition
        if isinstance(kwarg, KwargDefinition) and not is_undefined_default(kwarg.default, app):
            candidate = kwarg.default
        elif not is_undefined_default(field_definition.default, app):
            candidate = field_definition.default
        elif isinstance(kwarg, KwargDefinition) and kwarg.enum:
            candidate = kwarg.enum[0]
        else:
            _check_constraints(kwarg)
            candidate = native_example_value(field_definition, app=app)
        return normalize_json_value(candidate, app.type_encoders)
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
        warnings.warn(f"Omitting automatic AsyncAPI example for {field_definition.annotation!r}: {error}", stacklevel=2)
        return UNSET
