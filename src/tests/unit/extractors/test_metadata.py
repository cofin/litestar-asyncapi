"""Unit tests for handler metadata, decorator overrides, and docstring descriptions."""

from collections.abc import AsyncGenerator
from dataclasses import dataclass
from typing import TYPE_CHECKING

from litestar import Litestar, WebSocket, websocket, websocket_listener
from litestar.handlers import WebsocketListener
from litestar.handlers.websocket_handlers.stream import websocket_stream

from litestar_asyncapi import AsyncAPIConfig, MessageDefinition, asyncapi_message, asyncapi_operation
from litestar_asyncapi.asyncapi.extractors import extract_websocket_channels
from litestar_asyncapi.asyncapi.generator import AsyncAPIGenerator
from litestar_asyncapi.spec import OperationAction


@dataclass
class InPayload:
    value: int


@dataclass
class OutPayload:
    ok: bool


def test_decorator_only_plain_websocket_creates_operations() -> None:
    @asyncapi_operation(action="receive", operation_id="recv", summary="inbound")
    @asyncapi_message(action="receive", payload=InPayload, name="Inbound")
    @asyncapi_operation(action="send", operation_id="send", summary="outbound")
    @asyncapi_message(action="send", payload=OutPayload, name="Outbound")
    @websocket("/ws")
    async def handler(socket: WebSocket) -> None:
        return None

    channels = extract_websocket_channels(Litestar(route_handlers=[handler]))
    assert len(channels) == 1
    assert channels[0].address == "/ws"

    by_action = {op.action: op for op in channels[0].operations}
    assert set(by_action) == {OperationAction.RECEIVE, OperationAction.SEND}
    receive = by_action[OperationAction.RECEIVE]
    assert receive.operation_id == "recv"
    assert receive.summary == "inbound"
    assert receive.messages[0] is not None
    assert receive.messages[0].name == "Inbound"

    send = by_action[OperationAction.SEND]
    assert send.operation_id == "send"
    assert send.summary == "outbound"
    assert send.messages[0] is not None
    assert send.messages[0].name == "Outbound"


def test_listener_handler_metadata_applied() -> None:
    @dataclass
    class Payload:
        value: int

    @websocket_listener(
        "/ws",
        summary="Listener Summary",
        description="Listener Description",
        operation_id="listener",
        signature_namespace={"Payload": Payload},
    )
    async def handler(socket: WebSocket, data: Payload) -> Payload:
        raise RuntimeError

    operations = {op.action: op for op in extract_websocket_channels(Litestar(route_handlers=[handler]))[0].operations}
    receive = operations[OperationAction.RECEIVE]
    send = operations[OperationAction.SEND]
    assert receive.summary == "Listener Summary"
    assert send.description == "Listener Description"
    assert receive.operation_id == "listener_receive"
    assert send.operation_id == "listener_send"


def test_stream_handler_metadata_applied() -> None:
    @dataclass
    class Payload:
        value: int

    @websocket_stream(
        "/stream",
        summary="Stream Summary",
        description="Stream Description",
        operation_id="stream",
        signature_namespace={"Payload": Payload},
    )
    async def stream() -> AsyncGenerator[Payload, None]:
        if TYPE_CHECKING:  # pragma: no cover
            yield Payload(value=1)

    operation = extract_websocket_channels(Litestar(route_handlers=[stream]))[0].operations[0]
    assert operation.summary == "Stream Summary"
    assert operation.description == "Stream Description"
    assert operation.operation_id == "stream"


def test_decorator_added_operation_receives_handler_metadata_and_docstring() -> None:
    @asyncapi_operation(action="receive", messages=[MessageDefinition(name="Ping", payload=str)])
    @websocket_stream("/stream", summary="Stream Summary", operation_id="stream")
    async def stream() -> AsyncGenerator[int, None]:
        """Stream documentation."""
        yield 1

    config = AsyncAPIConfig(use_handler_docstrings=True)
    operations = AsyncAPIGenerator(Litestar([stream]), config).build_document()["operations"]
    assert set(operations) == {"stream_receive", "stream_send"}
    assert all(
        operation["summary"] == "Stream Summary" and operation["description"] == "Stream documentation."
        for operation in operations.values()
    )


def test_decorator_metadata_wins_over_handler_metadata() -> None:
    @asyncapi_operation(
        action="send",
        operation_id="outbound",
        summary="Decorator Summary",
        messages=[MessageDefinition(name="Pong", payload=int)],
    )
    @asyncapi_operation(action="receive", messages=[MessageDefinition(name="Ping", payload=str)])
    @websocket("/raw", summary="Raw Summary", description="Raw Description", operation_id="raw")
    async def raw(socket: WebSocket) -> None:
        """Raw documentation."""

    config = AsyncAPIConfig(use_handler_docstrings=True)
    operations = AsyncAPIGenerator(Litestar([raw]), config).build_document()["operations"]
    assert set(operations) == {"outbound", "raw_receive"}
    assert operations["outbound"]["summary"] == "Decorator Summary"
    assert operations["outbound"]["description"] == "Raw Description"
    assert operations["raw_receive"]["summary"] == "Raw Summary"


def test_docstrings_applied_to_listener_and_stream_operations() -> None:
    @dataclass
    class Payload:
        value: int

    @websocket_listener("/ws", signature_namespace={"Payload": Payload})
    async def handler(socket: WebSocket, data: Payload) -> Payload:
        """Listener documentation.

        Raises:
            RuntimeError: Always raised.
        """
        raise RuntimeError

    @websocket_stream("/stream", signature_namespace={"Payload": Payload})
    async def stream() -> AsyncGenerator[Payload, None]:
        """Stream documentation.

        Yields:
            Payload: The example payload.
        """
        if TYPE_CHECKING:  # pragma: no cover
            yield Payload(value=1)

    channels = {
        channel.address: channel
        for channel in extract_websocket_channels(
            Litestar(route_handlers=[handler, stream]), config=AsyncAPIConfig(use_handler_docstrings=True)
        )
    }
    assert all(
        op.description is not None and "Listener documentation." in op.description and "Raises:" in op.description
        for op in channels["/ws"].operations
    )
    stream_desc = channels["/stream"].operations[0].description
    assert stream_desc is not None and "Stream documentation." in stream_desc and "Yields:" in stream_desc


def test_docstring_does_not_override_decorators() -> None:
    @dataclass
    class Payload:
        value: int

    @asyncapi_operation(action="receive", description="Decorator Description")
    @websocket_listener("/ws", signature_namespace={"Payload": Payload})
    async def handler(socket: WebSocket, data: Payload) -> Payload:
        """Handler documentation.

        Raises:
            RuntimeError: Always raised.
        """
        raise RuntimeError

    channels = extract_websocket_channels(
        Litestar(route_handlers=[handler]), config=AsyncAPIConfig(use_handler_docstrings=True)
    )
    by_action = {op.action: op for op in channels[0].operations}
    assert by_action[OperationAction.RECEIVE].description == "Decorator Description"
    send_description = by_action[OperationAction.SEND].description
    assert send_description is not None
    assert "Handler documentation." in send_description
    assert "Raises:" in send_description


def test_websocket_listener_class_docstring_fallback_and_missing_doc_isolation() -> None:
    class SilentListener(WebsocketListener):
        path = "/silent"

        async def on_receive(self, data: str) -> None:
            return None

    class DescribedListener(WebsocketListener):
        """Described at class level."""

        path = "/described"

        async def on_receive(self, data: str) -> None:
            return None

    app = Litestar(route_handlers=[SilentListener, DescribedListener])
    channels = {
        channel.address: channel
        for channel in extract_websocket_channels(app, config=AsyncAPIConfig(use_handler_docstrings=True))
    }
    assert channels["/silent"].operations[0].description is None
    assert channels["/described"].operations[0].description == "Described at class level."
