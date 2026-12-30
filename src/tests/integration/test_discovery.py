"""Integration tests for end-to-end discovery across WebSockets, SSE, ChannelsPlugin, DTOs, and decorators."""

import json
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest
from litestar import Litestar, Router, WebSocket, get, post, websocket, websocket_listener
from litestar.channels import ChannelsPlugin
from litestar.channels.backends.memory import MemoryChannelsBackend
from litestar.dto import DataclassDTO, DTOConfig
from litestar.handlers.websocket_handlers.stream import websocket_stream
from litestar.params import FromPath
from litestar.response import ServerSentEvent
from litestar.testing import TestClient

from litestar_asyncapi import (
    AsyncAPIConfig,
    AsyncAPIPlugin,
    ChannelDefinition,
    MessageDefinition,
    OperationDefinition,
    asyncapi_message,
    asyncapi_operation,
)
from litestar_asyncapi.asyncapi.extractors import extract_websocket_channels
from litestar_asyncapi.asyncapi.generator import AsyncAPIGenerator
from litestar_asyncapi.spec import OperationAction


def test_full_document_schema_generation() -> None:
    @websocket_listener("/listen")
    async def listener(socket: object, data: str) -> str:
        raise RuntimeError

    schema = AsyncAPIGenerator(
        app=Litestar(route_handlers=[listener]), config=AsyncAPIConfig(title="My API", version="0.1.0")
    ).build_document()
    assert schema["asyncapi"] == "3.1.0"
    assert schema["info"]["title"] == "My API"
    assert schema.get("channels")
    assert schema.get("operations")


def test_plugin_generates_operations_from_decorator_only_plain_websocket() -> None:
    @dataclass
    class InPayload:
        value: int

    @asyncapi_operation(action="receive", operation_id="recv")
    @asyncapi_message(action="receive", payload=InPayload, name="Inbound")
    @websocket("/ws")
    async def handler(socket: WebSocket) -> None:
        return None

    plugin = AsyncAPIPlugin()
    app = Litestar(route_handlers=[handler], plugins=[plugin])
    schema = plugin.get_asyncapi_document(app)

    assert schema["asyncapi"] == "3.1.0"
    assert "/ws" in schema["channels"]
    assert {op["action"] for op in schema["operations"].values()} == {OperationAction.RECEIVE.value}


def test_websocket_extraction_across_handler_variants() -> None:
    @dataclass
    class Payload:
        value: int

    @websocket("/plain")
    async def plain(socket: WebSocket) -> None:
        return None

    @websocket_listener("/listen/{room:int}", signature_namespace={"Payload": Payload})
    async def listener(socket: WebSocket, data: Payload) -> Payload:
        raise RuntimeError

    @websocket_stream("/stream", signature_namespace={"Payload": Payload})
    async def stream() -> AsyncGenerator[Payload, None]:
        if TYPE_CHECKING:  # pragma: no cover
            yield Payload(value=1)

    app = Litestar(route_handlers=[plain, listener, stream])
    with pytest.warns(UserWarning, match="cannot infer the raw WebSocket"):
        channels = extract_websocket_channels(app, config=AsyncAPIConfig(include_raw_websocket_routes=True))
    by_address = {c.address: c for c in channels}
    assert set(by_address) == {"/plain", "/listen/{room}", "/stream"}
    assert {op.action for op in by_address["/plain"].operations} == {OperationAction.RECEIVE, OperationAction.SEND}
    assert {op.action for op in by_address["/listen/{room}"].operations} == {
        OperationAction.RECEIVE,
        OperationAction.SEND,
    }
    assert [op.action for op in by_address["/stream"].operations] == [OperationAction.SEND]
    assert by_address["/listen/{room}"].parameters is not None
    assert "room" in by_address["/listen/{room}"].parameters


def test_websocket_routes_discovered_from_nested_routers() -> None:
    @websocket("/nested")
    async def nested(socket: WebSocket) -> None:
        return None

    @websocket("/deep")
    async def deep(socket: WebSocket) -> None:
        return None

    shallow = Router(path="/api", route_handlers=[nested])
    outer = Router(path="/outer", route_handlers=[Router(path="/inner", route_handlers=[deep])])
    with pytest.warns(UserWarning, match="cannot infer the raw WebSocket"):
        channels = extract_websocket_channels(
            Litestar(route_handlers=[shallow, outer]), config=AsyncAPIConfig(include_raw_websocket_routes=True)
        )
    assert {c.address for c in channels} == {"/api/nested", "/outer/inner/deep"}


@pytest.mark.parametrize("mode", ["text", "binary"])
@pytest.mark.parametrize("kind", ["text", "bytes", "json"])
def test_listener_contract_matches_actual_frames(mode: str, kind: str) -> None:
    payload_type = {"text": str, "bytes": bytes, "json": tuple[int, str]}[kind]

    @websocket_listener("/echo", receive_mode=mode, send_mode=mode)
    async def echo(data: payload_type) -> payload_type:
        return data

    app = Litestar([Router("/nested", route_handlers=[echo])])
    document = AsyncAPIGenerator(app, AsyncAPIConfig()).build_document()
    expected = {"text": "hello", "bytes": "hello", "json": '[7,"seven"]'}[kind]
    with TestClient(app) as client, client.websocket_connect("/nested/echo") as socket:
        if mode == "text":
            socket.send_text(expected)
            received = socket.receive_text()
        else:
            socket.send_bytes(expected.encode())
            received = socket.receive_bytes().decode()
    assert json.loads(received) == [7, "seven"] if kind == "json" else received == expected
    expected_content_type = {"text": "text/plain", "bytes": "application/octet-stream", "json": "application/json"}[
        kind
    ]
    assert all(
        message["x-websocket-mode"] == mode
        and message["contentType"] == expected_content_type
        and (kind != "json" or message["payload"]["minItems"] == message["payload"]["maxItems"] == 2)
        for message in document["channels"]["/nested/echo"]["messages"].values()
    )


@pytest.mark.parametrize("mode", ["text", "binary"])
def test_stream_contract_matches_native_serialization(mode: str) -> None:
    @websocket_stream("/values", mode=mode)
    async def values() -> AsyncGenerator[dict[str, int], None]:
        yield {"value": 1}

    app = Litestar([values])
    document = AsyncAPIGenerator(app, AsyncAPIConfig()).build_document()
    with TestClient(app) as client, client.websocket_connect("/values") as socket:
        assert socket.receive_json(mode=mode) == {"value": 1}
    message = next(iter(document["channels"]["/values"]["messages"].values()))
    assert message["contentType"] == "application/json"
    assert message["x-websocket-mode"] == mode


def test_explicit_frame_extension_and_layered_visibility_win() -> None:
    @asyncapi_message(action="receive", extensions={"x-websocket-mode": "custom"})
    @websocket_listener("/visible", opt={"include_in_schema": True}, receive_mode="binary")
    async def visible(data: str) -> None:
        return None

    @websocket_listener("/hidden")
    async def hidden(data: str) -> None:
        return None

    app = Litestar([Router("/outer", route_handlers=[visible, hidden], opt={"include_in_schema": False})])
    document = AsyncAPIGenerator(app, AsyncAPIConfig()).build_document()
    assert set(document["channels"]) == {"/outer/visible"}
    message = next(iter(document["channels"]["/outer/visible"]["messages"].values()))
    assert message["x-websocket-mode"] == "custom"


def test_native_return_dto_schema_matches_transferred_payload() -> None:
    @dataclass
    class Model:
        value: int
        secret: str

    class PublicDTO(DataclassDTO[Model]):
        config = DTOConfig(exclude={"secret"})

    @websocket_listener("/dto", return_dto=PublicDTO, signature_namespace={"Model": Model})
    async def handler(data: int) -> Model:
        return Model(value=data, secret="hidden")

    app = Litestar([handler], openapi_config=None)
    document = AsyncAPIGenerator(app, AsyncAPIConfig()).build_document()
    send = next(message for name, message in document["channels"]["/dto"]["messages"].items() if name.endswith("send"))
    component = document["components"]["schemas"][send["payload"]["$ref"].rsplit("/", 1)[-1]]
    assert set(component["properties"]) == {"value"}
    with pytest.warns(UserWarning, match="Omitting automatic AsyncAPI example for native DTO"):
        generated = AsyncAPIGenerator(app, AsyncAPIConfig(create_examples=True)).build_document()
    output = next(
        message for name, message in generated["channels"]["/dto"]["messages"].items() if name.endswith("send")
    )
    assert "examples" not in output
    with TestClient(app) as client, client.websocket_connect("/dto") as socket:
        socket.send_json(3)
        assert socket.receive_json() == {"value": 3}


def test_mixed_stream_does_not_claim_json_for_raw_text() -> None:
    @websocket_stream("/mixed")
    async def mixed() -> AsyncGenerator[str | int, None]:
        yield "unquoted text"
        yield 12

    app = Litestar([mixed])
    document = AsyncAPIGenerator(app, AsyncAPIConfig()).build_document()
    assert "defaultContentType" not in document
    message = next(iter(document["channels"]["/mixed"]["messages"].values()))
    assert "contentType" not in message
    with TestClient(app) as client, client.websocket_connect("/mixed") as socket:
        assert socket.receive_text() == "unquoted text"
        assert socket.receive_text() == "12"
    assert (
        AsyncAPIGenerator(app, AsyncAPIConfig(default_content_type="application/custom")).build_document()[
            "defaultContentType"
        ]
        == "application/custom"
    )


@pytest.mark.parametrize("reverse", [False, True])
def test_listener_operations_are_named_after_their_callbacks(reverse: bool) -> None:
    @websocket_listener("/chat")
    async def chat(data: str) -> None:
        return None

    @websocket_listener("/feed")
    async def feed(data: int) -> None:
        return None

    handlers = [feed, chat] if reverse else [chat, feed]
    document = AsyncAPIGenerator(Litestar(handlers), AsyncAPIConfig(strict_uniqueness=True)).build_document()
    assert set(document["operations"]) == {"chat_receive", "feed_receive"}
    assert document["operations"]["chat_receive"]["channel"] == {"$ref": "#/channels/~1chat"}


def test_factory_listener_name_has_no_local_qualifier() -> None:
    def make_handler() -> object:
        @websocket_listener("/chat")
        async def chat(data: str) -> str:
            return data

        return chat

    document = AsyncAPIGenerator(Litestar([make_handler()]), AsyncAPIConfig()).build_document()
    assert set(document["operations"]) == {"chat_receive", "chat_send"}
    assert "<locals>" not in str(document)


def test_every_discovery_source_yields_one_channel_per_key() -> None:
    @websocket_listener("/chat/{room:int}")
    async def chat(data: str) -> str:
        return data

    @websocket_stream("/ticks")
    async def ticks() -> AsyncGenerator[int, None]:
        yield 1

    @websocket("/raw")
    async def raw(socket: WebSocket) -> None:
        return None

    @websocket_listener("/replaced")
    async def replaced(data: int) -> None:
        return None

    plugin = ChannelsPlugin(MemoryChannelsBackend(), channels=["news"], create_ws_route_handlers=True)
    app = Litestar([Router("/api", route_handlers=[chat, ticks, raw, replaced])], plugins=[plugin])
    config = AsyncAPIConfig(
        include_raw_websocket_routes=True,
        strict_uniqueness=True,
        channels=[
            ChannelDefinition(
                "/api/replaced",
                "/api/replaced",
                [OperationDefinition(action="send", messages=[MessageDefinition(name="Explicit", payload=str)])],
            )
        ],
    )
    with pytest.warns(UserWarning, match="cannot infer the raw WebSocket"):
        document = AsyncAPIGenerator(app, config).build_document()
    assert set(document["channels"]) == {"/api/chat/{room}", "/api/ticks", "/api/raw", "/api/replaced", "/news"}
    assert set(document["channels"]["/api/replaced"]["messages"]) == {"Explicit"}


def test_handler_include_in_schema_false_excludes_raw_socket() -> None:
    @asyncapi_message(action="receive", payload=str)
    @websocket("/included")
    async def included_handler(socket: WebSocket) -> None:
        return None

    @asyncapi_message(action="receive", payload=str)
    @websocket("/excluded", include_in_schema=False)
    async def excluded_handler(socket: WebSocket) -> None:
        return None

    channels = extract_websocket_channels(Litestar(route_handlers=[included_handler, excluded_handler]))
    assert {channel.address for channel in channels} == {"/included"}


def test_discovered_channels_carry_transport_markers() -> None:
    @websocket_listener("/live/metrics")
    async def metrics(data: str) -> str:
        return data

    plugin = ChannelsPlugin(
        MemoryChannelsBackend(), channels=["news"], create_ws_route_handlers=True, ws_handler_base_path="/ws/"
    )
    config = AsyncAPIConfig(
        channels=[
            ChannelDefinition(
                "audit",
                "audit",
                [OperationDefinition(action="send", messages=[MessageDefinition(name="Entry", payload=str)])],
                description="Audit trail",
                extensions={"x-retention": "7d"},
            )
        ]
    )
    channels = AsyncAPIGenerator(Litestar([metrics], plugins=[plugin]), config).build_document()["channels"]

    assert channels["/live/metrics"]["x-litestar-source"] == "websocket"
    assert channels["/live/metrics"]["bindings"] == {"ws": {}}
    assert channels["/ws/news"]["x-litestar-source"] == "channels"
    assert "bindings" not in channels["/ws/news"]
    assert channels["audit"]["description"] == "Audit trail"
    assert channels["audit"]["x-retention"] == "7d"
    assert "x-litestar-source" not in channels["audit"]
    assert "bindings" not in channels["audit"]


def test_server_sent_event_routes_become_send_channels() -> None:
    @dataclass
    class Tick:
        symbol: str
        price: float

    @get("/events")
    async def events() -> ServerSentEvent:
        return ServerSentEvent(iter(["ping"]))

    @asyncapi_message(action="send", payload=Tick, name="tick", content_type="application/json")
    @get("/ticks/{symbol:str}", summary="HTTP summary", description="HTTP description", operation_id="httpTicks")
    async def ticks(symbol: FromPath[str]) -> ServerSentEvent:
        return ServerSentEvent(iter([symbol]))

    @get("/feed")
    async def feed_events() -> ServerSentEvent:
        return ServerSentEvent(iter(["ping"]))

    @websocket_listener("/feed")
    async def feed_socket(data: str) -> str:
        return data

    app = Litestar([Router("/api", route_handlers=[events, ticks]), feed_events, feed_socket])
    document = AsyncAPIGenerator(app, AsyncAPIConfig()).build_document()
    channels = document["channels"]

    assert set(channels) == {"/api/events", "/api/ticks/{symbol}", "/feed", "/feed:sse"}
    events_channel = channels["/api/events"]
    assert events_channel["address"] == "/api/events"
    assert events_channel["bindings"] == {"http": {}}
    assert events_channel["x-litestar-source"] == "sse"
    assert list(events_channel["messages"].values()) == [{"payload": {}, "contentType": "text/event-stream"}]
    assert document["operations"]["api_events_send"]["action"] == "send"

    ticks_channel = channels["/api/ticks/{symbol}"]
    assert set(ticks_channel["parameters"]) == {"symbol"}
    assert ticks_channel["messages"]["tick"]["contentType"] == "text/event-stream"
    tick_ref = ticks_channel["messages"]["tick"]["payload"]["$ref"]
    tick_schema = document["components"]["schemas"][tick_ref.removeprefix("#/components/schemas/")]
    assert set(tick_schema["properties"]) == {"symbol", "price"}
    ticks_operations = [
        (key, value)
        for key, value in document["operations"].items()
        if value["channel"]["$ref"] == "#/channels/~1api~1ticks~1%7Bsymbol%7D"
    ]
    assert [key for key, _ in ticks_operations] == ["api_ticks_symbol__send"]
    assert {"summary", "description"}.isdisjoint(ticks_operations[0][1])

    assert channels["/feed"]["x-litestar-source"] == "websocket"
    assert channels["/feed:sse"]["address"] == "/feed"
    assert channels["/feed:sse"]["x-litestar-source"] == "sse"


def test_server_sent_event_routes_honor_schema_visibility_and_flag() -> None:
    @get("/multi")
    async def multi_get() -> ServerSentEvent:
        return ServerSentEvent(iter(["get"]))

    @post("/multi")
    async def multi_post() -> ServerSentEvent:
        return ServerSentEvent(iter(["post"]))

    @get("/hidden", include_in_schema=False)
    async def hidden() -> ServerSentEvent:
        return ServerSentEvent(iter(["hidden"]))

    @get("/internal")
    async def internal() -> ServerSentEvent:
        return ServerSentEvent(iter(["internal"]))

    app = Litestar([
        multi_get,
        multi_post,
        hidden,
        Router("/private", route_handlers=[internal], include_in_schema=False),
    ])
    channels = AsyncAPIGenerator(app, AsyncAPIConfig()).build_document()["channels"]
    assert set(channels) == {"/multi:sse:get", "/multi:sse:post"}
    assert {channel["address"] for channel in channels.values()} == {"/multi"}

    disabled = AsyncAPIGenerator(app, AsyncAPIConfig(include_sse_routes=False)).build_document()
    assert disabled["channels"] == {}
