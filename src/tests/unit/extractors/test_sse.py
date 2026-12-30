"""Unit tests for Server-Sent Event route extraction."""

from collections.abc import AsyncGenerator

import pytest
from litestar import Litestar, WebSocket, get, websocket, websocket_listener
from litestar.exceptions import ImproperlyConfiguredException
from litestar.response import ServerSentEvent, Stream

from litestar_asyncapi import AsyncAPIConfig, asyncapi_message, asyncapi_operation
from litestar_asyncapi.asyncapi.extractors import extract_sse_channels
from litestar_asyncapi.asyncapi.generator import AsyncAPIGenerator


async def _lines() -> AsyncGenerator[str, None]:
    yield "line"


def test_plain_stream_routes_are_not_server_sent_events() -> None:
    @get("/download")
    async def download() -> Stream:
        return Stream(_lines())

    assert extract_sse_channels(Litestar([download]), config=AsyncAPIConfig()) == []


def test_server_sent_event_operation_metadata_comes_from_decorators() -> None:
    @asyncapi_operation(action="send", operation_id="streamPrices", summary="Price stream")
    @get("/prices", summary="HTTP summary")
    async def prices() -> ServerSentEvent:
        return ServerSentEvent(_lines())

    document = AsyncAPIGenerator(Litestar([prices]), AsyncAPIConfig()).build_document()
    assert document["operations"]["streamPrices"]["summary"] == "Price stream"


def test_server_sent_event_route_rejects_receive_declarations() -> None:
    @asyncapi_message(action="receive", payload=str)
    @get("/upload")
    async def upload() -> ServerSentEvent:
        return ServerSentEvent(_lines())

    with pytest.raises(ImproperlyConfiguredException, match=r"Server-Sent Event route /upload .* only send"):
        AsyncAPIGenerator(Litestar([upload]), AsyncAPIConfig()).build_document()


def test_sse_suffix_only_applies_when_matching_websocket_channel_is_emitted() -> None:
    @websocket("/excluded", include_in_schema=False)
    async def excluded_ws(socket: WebSocket) -> None:
        return None

    @get("/excluded")
    async def excluded_sse() -> ServerSentEvent:
        return ServerSentEvent(_lines())

    @websocket("/raw")
    async def raw_ws(socket: WebSocket) -> None:
        return None

    @get("/raw")
    async def raw_sse() -> ServerSentEvent:
        return ServerSentEvent(_lines())

    @websocket_listener("/active")
    async def active_ws(data: str) -> str:
        return data

    @get("/active")
    async def active_sse() -> ServerSentEvent:
        return ServerSentEvent(_lines())

    app = Litestar([excluded_ws, excluded_sse, raw_ws, raw_sse, active_ws, active_sse])
    document = AsyncAPIGenerator(app, AsyncAPIConfig()).build_document()
    assert set(document["channels"]) == {"/excluded", "/raw", "/active", "/active:sse"}
