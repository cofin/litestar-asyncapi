from litestar import websocket, websocket_listener

from litestar_asyncapi.asyncapi.utils.docstrings import get_handler_docstring


def test_get_handler_docstring_reads_the_unwrapped_listener_callback() -> None:
    @websocket_listener("/ws")
    async def handler(data: str) -> None:
        """Summary line.

        Additional details.
        """

    assert get_handler_docstring(handler) == "Summary line.\n\nAdditional details."


def test_get_handler_docstring_returns_none_when_missing() -> None:
    @websocket("/raw")
    async def handler(socket: object) -> None:
        return None

    assert get_handler_docstring(handler) is None


def test_get_handler_docstring_falls_back_to_listener_class_without_leaking_base_docs() -> None:
    from litestar import Litestar
    from litestar.handlers import WebsocketListener

    class PlainListener(WebsocketListener):
        path = "/plain"

        async def on_receive(self, data: str) -> None:
            return None

    class ClassDocListener(WebsocketListener):
        """Class-level listener docstring."""

        path = "/class-doc"

        async def on_receive(self, data: str) -> None:
            return None

    class MethodDocListener(WebsocketListener):
        """Class-level docstring overridden by method."""

        path = "/method-doc"

        async def on_receive(self, data: str) -> None:
            """Method-level listener docstring."""
            return

    from litestar.routes.websocket import WebSocketRoute

    app = Litestar([PlainListener, ClassDocListener, MethodDocListener])
    handlers = {route.path: route.route_handler for route in app.routes if isinstance(route, WebSocketRoute)}
    assert get_handler_docstring(handlers["/plain"]) is None
    assert get_handler_docstring(handlers["/class-doc"]) == "Class-level listener docstring."
    assert get_handler_docstring(handlers["/method-doc"]) == "Method-level listener docstring."
