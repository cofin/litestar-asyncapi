"""Unit tests for WebSocket route, parameter, listener, and stream extraction."""

from collections.abc import AsyncGenerator
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Annotated, Any, ClassVar, Literal

import pytest
from litestar import Controller, Litestar, Router, WebSocket, websocket, websocket_listener
from litestar.di import NamedDependency
from litestar.handlers import WebsocketListener
from litestar.handlers.websocket_handlers.stream import websocket_stream
from litestar.openapi.spec import Example
from litestar.params import FromPath, PathParameter
from litestar.routes.websocket import WebSocketRoute
from litestar.types.internal_types import PathParameterDefinition

from litestar_asyncapi import AsyncAPIConfig, AsyncAPIPlugin, AsyncAPIRouteConfig, asyncapi_message
from litestar_asyncapi._compat import IS_LITESTAR_V2
from litestar_asyncapi.asyncapi.datastructures import DiscoverySource
from litestar_asyncapi.asyncapi.extractors import extract_websocket_channels
from litestar_asyncapi.asyncapi.extractors.websocket import _path_parameters_to_parameters
from litestar_asyncapi.asyncapi.generator import AsyncAPIGenerator
from litestar_asyncapi.asyncapi.schema_generation import AsyncAPISchemaGenerator
from litestar_asyncapi.spec import OperationAction
from tests.conftest import provide


def test_websocket_routes_are_discovered() -> None:
    @asyncapi_message(action="receive", payload=str)
    @websocket("/ws/{room:int}")
    async def handler(socket: WebSocket) -> None:
        return None

    channels = extract_websocket_channels(Litestar(route_handlers=[handler]))
    assert [c.address for c in channels] == ["/ws/{room}"]
    assert channels[0].source is DiscoverySource.WEBSOCKET


def test_websocket_visibility_honors_layered_opt() -> None:
    class HiddenController(Controller):
        path = "/ctrl"
        opt: ClassVar[dict[str, Any]] = {"include_in_schema": False}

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

    hidden_router = Router("/r-hidden", opt={"include_in_schema": False}, route_handlers=[router_hidden])
    inner_router = Router(
        "/r-outer",
        opt={"include_in_schema": False},
        route_handlers=[Router("/r-inner", opt={"include_in_schema": True}, route_handlers=[inner_visible])],
    )
    hidden_app = Litestar([app_hidden], opt={"include_in_schema": False})
    assert extract_websocket_channels(hidden_app) == []

    app = Litestar([HiddenController, hidden_router, inner_router])
    assert {channel.address for channel in extract_websocket_channels(app)} == {
        "/ctrl/opt-in",
        "/r-outer/r-inner/inner-visible",
    }


@pytest.mark.skipif(IS_LITESTAR_V2, reason="plugin_configs requires Litestar 3")
def test_websocket_visibility_honors_v3_plugin_configs() -> None:
    class HiddenController(Controller):
        path = "/ctrl"
        plugin_configs: ClassVar[list[AsyncAPIRouteConfig]] = [AsyncAPIRouteConfig(include_in_schema=False)]

        @websocket_listener("/hidden")
        async def hidden_ctrl(self, data: str) -> None:
            return None

        @websocket_listener("/opt-in", plugin_configs=[AsyncAPIRouteConfig(include_in_schema=True)])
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

    hidden_router = Router(
        "/r-hidden", plugin_configs=[AsyncAPIRouteConfig(include_in_schema=False)], route_handlers=[router_hidden]
    )
    inner_router = Router(
        "/r-outer",
        plugin_configs=[AsyncAPIRouteConfig(include_in_schema=False)],
        route_handlers=[
            Router(
                "/r-inner", plugin_configs=[AsyncAPIRouteConfig(include_in_schema=True)], route_handlers=[inner_visible]
            )
        ],
    )
    hidden_app = Litestar(
        [app_hidden], plugins=[AsyncAPIPlugin()], plugin_configs=[AsyncAPIRouteConfig(include_in_schema=False)]
    )
    assert extract_websocket_channels(hidden_app) == []

    app = Litestar([HiddenController, hidden_router, inner_router], plugins=[AsyncAPIPlugin()])
    assert {channel.address for channel in extract_websocket_channels(app)} == {
        "/ctrl/opt-in",
        "/r-outer/r-inner/inner-visible",
    }


def test_path_parameters_are_converted_to_asyncapi_parameters() -> None:
    @asyncapi_message(action="receive", payload=str)
    @websocket("/ws/{room:int}/{when:date}")
    async def handler(socket: WebSocket) -> None:
        return None

    channel = extract_websocket_channels(Litestar(route_handlers=[handler]))[0]
    assert channel.parameters is not None
    assert set(channel.parameters) == {"room", "when"}
    assert "int" in channel.parameters["room"].description.lower()
    assert "date" in channel.parameters["when"].description.lower()


def test_path_parameter_metadata_enum_literal_and_di_filtering() -> None:
    class Region(StrEnum):
        US = "us-east"
        EU = "eu-west"

    @websocket_listener("/ws/{region:str}/{mode:str}/{raw:int}")
    async def handler(
        socket: WebSocket,
        data: str,
        dep: NamedDependency[str],
        region: Annotated[
            Region,
            PathParameter(description="Target region", examples=[Example(value="us-east"), Example(value="eu-west")]),
        ] = Region.US,
        mode: FromPath[Literal["fast", "safe"]] = "safe",
    ) -> None:
        return None

    app = Litestar([handler], dependencies={"dep": provide("dep", lambda: "injected", sync_to_thread=False)})
    parameters = extract_websocket_channels(app)[0].parameters
    assert parameters is not None

    region_param = parameters["region"]
    assert region_param.description == "Target region"
    assert region_param.default == "us-east"
    assert region_param.examples == ["us-east", "eu-west"]
    assert region_param.enum == ["us-east", "eu-west"]

    mode_param = parameters["mode"]
    assert mode_param.default == "safe"
    assert mode_param.enum == ["fast", "safe"]
    assert "mode" in mode_param.description.lower()

    raw_param = parameters["raw"]
    assert "raw" in raw_param.description.lower()
    assert raw_param.default is None
    assert raw_param.examples is None

    ws_handler = next(r.route_handler for r in app.routes if isinstance(r, WebSocketRoute))
    filtered = _path_parameters_to_parameters(
        {"dep": PathParameterDefinition(name="dep", full="dep:str", type=str, parser=None)}, handler=ws_handler
    )
    assert "dep" in filtered and "Path parameter: dep" in (filtered["dep"].description or "")


def test_listener_infers_receive_and_send_operations() -> None:
    attrs = pytest.importorskip("attrs")

    @attrs.define
    class InPayload:
        user_id: int

    @attrs.define
    class OutPayload:
        ok: bool

    @websocket_listener("/listen", signature_namespace={"InPayload": InPayload, "OutPayload": OutPayload})
    async def handler(socket: WebSocket, data: InPayload) -> OutPayload:
        raise RuntimeError

    app = Litestar(route_handlers=[handler])
    gen = AsyncAPISchemaGenerator()

    channel = extract_websocket_channels(app)[0]
    assert {op.action for op in channel.operations} == {OperationAction.RECEIVE, OperationAction.SEND}

    receive = next(op for op in channel.operations if op.action is OperationAction.RECEIVE)
    send = next(op for op in channel.operations if op.action is OperationAction.SEND)
    assert receive.messages[0] is not None and receive.messages[0].payload.annotation is InPayload
    assert send.messages[0] is not None and send.messages[0].payload.annotation is OutPayload

    assert gen.components() == {}
    gen.generate(receive.messages[0].payload)
    gen.generate(send.messages[0].payload)
    components = gen.components()
    assert any(k.endswith("InPayload") for k in components)
    assert any(k.endswith("OutPayload") for k in components)


def test_listener_omits_send_operation_for_none_return() -> None:
    @websocket_listener("/listen-none")
    async def handler(socket: WebSocket, data: str) -> None:
        raise RuntimeError

    channel = extract_websocket_channels(Litestar(route_handlers=[handler]))[0]
    assert [op.action for op in channel.operations] == [OperationAction.RECEIVE]


def test_multiple_websocket_listener_subclasses_have_distinct_operation_ids() -> None:
    class ChatListener(WebsocketListener):
        path = "/chat"

        async def on_receive(self, data: str) -> str:
            return data

    class AlertsListener(WebsocketListener):
        path = "/alerts"

        async def on_receive(self, data: str) -> None:
            return None

    document = AsyncAPIGenerator(Litestar([ChatListener, AlertsListener]), AsyncAPIConfig()).build_document()
    assert {"ChatListener_receive", "ChatListener_send", "AlertsListener_receive"} == set(document["operations"])


def test_stream_infers_send_operation_from_item_type() -> None:
    @dataclass
    class StreamItem:
        value: int

    @websocket_stream("/stream", signature_namespace={"StreamItem": StreamItem})
    async def handler() -> AsyncGenerator[StreamItem, None]:
        if TYPE_CHECKING:  # pragma: no cover
            yield StreamItem(value=1)

    channel = extract_websocket_channels(Litestar(route_handlers=[handler]))[0]
    assert [op.action for op in channel.operations] == [OperationAction.SEND]
    operation = channel.operations[0]
    assert operation.messages[0] is not None
    assert operation.messages[0].payload.annotation is StreamItem


def test_plain_websocket_handler_produces_placeholder_operations() -> None:
    @websocket("/plain")
    async def handler(socket: WebSocket) -> None:
        return None

    app = Litestar(route_handlers=[handler])
    assert extract_websocket_channels(app) == []
    with pytest.warns(UserWarning, match="cannot infer the raw WebSocket"):
        channel = extract_websocket_channels(app, config=AsyncAPIConfig(include_raw_websocket_routes=True))[0]
    assert channel.address == "/plain"
    assert {op.action for op in channel.operations} == {OperationAction.RECEIVE, OperationAction.SEND}
    assert all(
        op.messages[0] is not None
        and op.messages[0].description is not None
        and "raw websocket" in op.messages[0].description.lower()
        for op in channel.operations
    )
