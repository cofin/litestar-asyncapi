"""Litestar 2.x-only compatibility tests isolated for clean removal at Litestar 3.0 GA."""

from typing import Annotated

import pytest
from litestar import Controller, Litestar, Router, WebSocket, websocket_listener
from litestar.channels import ChannelsPlugin
from litestar.channels.backends.memory import MemoryChannelsBackend

from litestar_asyncapi import AsyncAPIConfig
from litestar_asyncapi._compat import IS_LITESTAR_V2
from litestar_asyncapi.asyncapi.extractors import extract_websocket_channels
from litestar_asyncapi.asyncapi.generator import AsyncAPIGenerator

if not IS_LITESTAR_V2:
    pytest.skip("Litestar 2 compatibility only", allow_module_level=True)

from litestar.params import Parameter


def test_v2_websocket_visibility_honors_ownership_layers_and_handler_opt() -> None:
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
    assert extract_websocket_channels(Litestar([app_hidden], include_in_schema=False)) == []

    app = Litestar([HiddenController, hidden_router, inner_router])
    assert {channel.address for channel in extract_websocket_channels(app)} == {
        "/ctrl/opt-in",
        "/r-outer/r-inner/inner-visible",
    }


def test_v2_hidden_channels_plugin_routes_stay_routed_without_reappearing_as_topics() -> None:
    plugin = ChannelsPlugin(MemoryChannelsBackend(), channels=["news"], create_ws_route_handlers=True)
    app = Litestar([], plugins=[plugin], include_in_schema=False)
    assert AsyncAPIGenerator(app, AsyncAPIConfig()).build_document()["channels"] == {}


def test_v2_parameter_default_is_extracted_from_kwarg_definition() -> None:
    @websocket_listener("/ws/{room:str}")
    async def handler(room: Annotated[str, Parameter(default="lobby", description="Room name")], data: str) -> None:
        return None

    parameters = extract_websocket_channels(Litestar([handler]))[0].parameters
    assert parameters is not None
    assert parameters["room"].description == "Room name"
    assert parameters["room"].default == "lobby"
