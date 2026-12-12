from dataclasses import dataclass
from typing import TYPE_CHECKING

from litestar_asyncapi.asyncapi.extractors import extract_websocket_channels
from litestar_asyncapi.spec import OperationAction

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator


def test_stream_infers_send_operation_from_item_type() -> None:
    from litestar import Litestar
    from litestar.handlers.websocket_handlers.stream import websocket_stream

    @dataclass
    class StreamItem:
        value: int

    @websocket_stream("/stream", signature_namespace={"StreamItem": StreamItem})
    async def handler() -> "AsyncGenerator[StreamItem, None]":
        if TYPE_CHECKING:  # pragma: no cover
            yield StreamItem(value=1)

    app = Litestar(route_handlers=[handler])

    channel = extract_websocket_channels(app)[0]
    assert [op.action for op in channel.operations] == [OperationAction.SEND]
    operation = channel.operations[0]
    assert operation.messages[0] is not None
    assert operation.messages[0].payload.annotation is StreamItem
