"""Internal helpers for AsyncAPI schema generation."""

__all__ = ("escape_pointer_token", "unescape_pointer_token")


def escape_pointer_token(token: str) -> str:
    """Escape ``~`` and ``/`` in one RFC 6901 JSON Pointer reference token."""
    return token.replace("~", "~0").replace("/", "~1")


def unescape_pointer_token(token: str) -> str:
    """Unescape ``~1`` and ``~0`` in one RFC 6901 JSON Pointer reference token."""
    return token.replace("~1", "/").replace("~0", "~")
