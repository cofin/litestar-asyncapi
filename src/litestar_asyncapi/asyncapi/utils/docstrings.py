import inspect
from typing import Any

from litestar.handlers import WebsocketListener

from litestar_asyncapi._compat import websocket_handler_callback

__all__ = ("get_handler_docstring",)


def get_handler_docstring(route_handler: Any) -> str | None:
    """Return the normalized docstring of the user callback or ``WebsocketListener`` behind a handler.

    Args:
        route_handler: A Litestar WebSocket route handler.

    Returns:
        The normalized docstring, or ``None`` if neither the callback nor a listener subclass defines one.
    """
    callback = websocket_handler_callback(route_handler)
    raw = getattr(callback, "__doc__", None)
    if isinstance(raw, str) and (cleaned := inspect.cleandoc(raw).strip()):
        return cleaned
    if isinstance(owner := getattr(callback, "__self__", None), WebsocketListener):
        owner_doc = getattr(type(owner), "__doc__", None)
        if isinstance(owner_doc, str) and (cleaned := inspect.cleandoc(owner_doc).strip()):
            return cleaned
    return None
