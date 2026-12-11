"""Shared JSON and YAML document serialization helpers built on Litestar primitives."""

import importlib
from typing import TYPE_CHECKING, Any, cast

from litestar.exceptions import MissingDependencyException
from litestar.serialization import decode_json, encode_json, get_serializer

if TYPE_CHECKING:
    from litestar.types import TypeEncodersMap

__all__ = ("encode_document_json", "encode_document_yaml", "normalize_json_document", "normalize_json_value")


def encode_document_json(value: Any, type_encoders: "TypeEncodersMap | None" = None) -> bytes:
    """Encode a value to canonical UTF-8 JSON bytes using Litestar's serializer."""
    return encode_json(value, serializer=get_serializer(type_encoders))


def normalize_json_document(value: Any, type_encoders: "TypeEncodersMap | None" = None) -> tuple[bytes, Any]:
    """Encode once with Litestar type encoders and decode into JSON-native structures."""
    encoded = encode_document_json(value, type_encoders)
    return encoded, decode_json(encoded)


def normalize_json_value(value: Any, type_encoders: "TypeEncodersMap | None" = None) -> Any:
    """Return a JSON-native Python structure normalized with Litestar type encoders."""
    return decode_json(encode_document_json(value, type_encoders))


def encode_document_yaml(schema: dict[str, Any]) -> str:
    """Dump a JSON-native schema dict to sorted UTF-8 YAML, importing pyyaml lazily.

    Raises:
        MissingDependencyException: When ``pyyaml`` is not installed.
    """
    try:
        yaml_module = importlib.import_module("yaml")
    except ImportError as exc:
        package = "pyyaml"
        raise MissingDependencyException(package, extra="yaml") from exc
    return cast("str", yaml_module.safe_dump(schema, sort_keys=True, allow_unicode=True))
