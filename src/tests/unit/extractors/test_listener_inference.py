from typing import TYPE_CHECKING

import pytest

from litestar_asyncapi.asyncapi.extractors import extract_websocket_channels
from litestar_asyncapi.asyncapi.schema_generation import AsyncAPISchemaGenerator
from litestar_asyncapi.spec import OperationAction

if TYPE_CHECKING:
    from litestar import WebSocket


def test_listener_infers_receive_and_send_operations() -> None:
    attrs = pytest.importorskip("attrs")
    from litestar import Litestar, websocket_listener

    @attrs.define
    class InPayload:
        user_id: int

    @attrs.define
    class OutPayload:
        ok: bool

    @websocket_listener("/listen", signature_namespace={"InPayload": InPayload, "OutPayload": OutPayload})
    async def handler(socket: "WebSocket", data: InPayload) -> OutPayload:
        raise RuntimeError

    app = Litestar(route_handlers=[handler])
    gen = AsyncAPISchemaGenerator()

    channel = extract_websocket_channels(app)[0]
    actions = {op.action for op in channel.operations}
    assert actions == {OperationAction.RECEIVE, OperationAction.SEND}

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
    from litestar import Litestar, websocket_listener

    @websocket_listener("/listen-none")
    async def handler(socket: "WebSocket", data: str) -> None:
        raise RuntimeError

    app = Litestar(route_handlers=[handler])

    channel = extract_websocket_channels(app)[0]
    assert [op.action for op in channel.operations] == [OperationAction.RECEIVE]


def test_multiple_websocket_listener_subclasses_have_distinct_operation_ids() -> None:
    from litestar import Litestar
    from litestar.handlers import WebsocketListener

    from litestar_asyncapi import AsyncAPIConfig
    from litestar_asyncapi.asyncapi.generator import AsyncAPIGenerator

    class ChatListener(WebsocketListener):
        path = "/chat"

        async def on_receive(self, data: str) -> str:
            return data

    class AlertsListener(WebsocketListener):
        path = "/alerts"

        async def on_receive(self, data: str) -> None:
            return None

    document = AsyncAPIGenerator(Litestar([ChatListener, AlertsListener]), AsyncAPIConfig()).build_schema()
    assert {"ChatListener_receive", "ChatListener_send", "AlertsListener_receive"} == set(document["operations"])
