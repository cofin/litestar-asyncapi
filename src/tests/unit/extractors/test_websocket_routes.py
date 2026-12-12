from typing import TYPE_CHECKING

from litestar_asyncapi import asyncapi_message
from litestar_asyncapi.asyncapi.datastructures import DiscoverySource
from litestar_asyncapi.asyncapi.extractors import extract_websocket_channels

if TYPE_CHECKING:
    from litestar import WebSocket


def test_websocket_routes_are_discovered() -> None:
    from litestar import Litestar, websocket

    @asyncapi_message(action="receive", payload=str)
    @websocket("/ws/{room:int}")
    async def handler(socket: "WebSocket") -> None:
        return None

    app = Litestar(route_handlers=[handler])

    channels = extract_websocket_channels(app)
    assert [c.address for c in channels] == ["/ws/{room}"]
    assert channels[0].source is DiscoverySource.WEBSOCKET


def test_websocket_visibility_honors_ownership_layers_and_handler_opt() -> None:
    from litestar import Controller, Litestar, Router, WebSocket, websocket_listener

    class HiddenController(Controller):
        path = "/ctrl"
        include_in_schema = False

        @websocket_listener("/hidden")
        async def hidden_ctrl(self, data: str) -> None:
            return None

        @websocket_listener("/opt-in", opt={"include_in_schema": True})
        async def opted_in(self, data: str) -> None:
            return None

    @websocket_listener("/router-hidden")
    async def router_hidden(socket: WebSocket, data: str) -> None:
        return None

    @websocket_listener("/inner-visible")
    async def inner_visible(socket: WebSocket, data: str) -> None:
        return None

    @websocket_listener("/app-hidden")
    async def app_hidden(socket: WebSocket, data: str) -> None:
        return None

    hidden_router = Router("/r-hidden", include_in_schema=False, route_handlers=[router_hidden])
    inner_router = Router(
        "/r-outer",
        include_in_schema=False,
        route_handlers=[Router("/r-inner", include_in_schema=True, route_handlers=[inner_visible])],
    )
    hidden_app = Litestar([app_hidden], include_in_schema=False)
    assert extract_websocket_channels(hidden_app) == []

    app = Litestar([HiddenController, hidden_router, inner_router])
    addresses = {channel.address for channel in extract_websocket_channels(app)}
    assert addresses == {"/ctrl/opt-in", "/r-outer/r-inner/inner-visible"}
