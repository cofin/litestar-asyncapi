from dataclasses import dataclass
from typing import cast

from litestar import Litestar, WebSocket, websocket

from litestar_asyncapi import AsyncAPIConfig, asyncapi_message, asyncapi_operation
from litestar_asyncapi.asyncapi.generator import AsyncAPIGenerator
from litestar_asyncapi.spec import Message, MessageTrait, OperationAction, OperationTrait, Reference


@dataclass
class Payload:
    value: int


def test_traits_are_emitted_and_referenced() -> None:
    config = AsyncAPIConfig(
        title="T",
        version="1",
        operation_traits={"common": OperationTrait(summary="s")},
        message_traits={"commonMsg": MessageTrait(summary="m")},
    )

    @asyncapi_operation(action=OperationAction.RECEIVE, traits=["common"])
    @asyncapi_message(action="receive", payload=Payload, traits=["commonMsg"])
    @websocket("/ws")
    async def handler(socket: WebSocket) -> None:
        return None

    app = Litestar(route_handlers=[handler])
    document = AsyncAPIGenerator(app=app, config=config).build_asyncapi()

    assert "common" in document.components.operation_traits
    assert "commonMsg" in document.components.message_traits

    receive = next(op for op in document.operations.values() if op.action is OperationAction.RECEIVE)
    assert receive.traits is not None
    assert isinstance(receive.traits[0], Reference)
    assert receive.traits[0].ref == "#/components/operationTraits/common"

    assert receive.messages is not None
    msg_ref = receive.messages[0]
    assert isinstance(msg_ref, Reference)
    assert msg_ref.ref.startswith("#/channels/")

    channel = document.channels["/ws"]
    assert channel.messages is not None
    message_key = msg_ref.ref.split("/")[-1]
    msg = cast("Message", channel.messages[message_key])
    assert msg.traits is not None
    assert isinstance(msg.traits[0], Reference)
    assert msg.traits[0].ref == "#/components/messageTraits/commonMsg"


def test_empty_trait_lists_preserved_and_unknown_trait_lists_valid_names() -> None:
    import pytest
    from litestar.exceptions import ImproperlyConfiguredException

    from litestar_asyncapi import ChannelDefinition, MessageDefinition, OperationDefinition

    explicit_empty = AsyncAPIConfig(
        channels=[
            ChannelDefinition(
                key="events",
                address="events",
                operations=[
                    OperationDefinition(
                        action="send", traits=[], messages=[MessageDefinition(name="item", payload=int, traits=[])]
                    )
                ],
            )
        ]
    )
    schema = AsyncAPIGenerator(Litestar([]), explicit_empty).build_schema()
    assert schema["operations"]["events_send"]["traits"] == []
    assert schema["channels"]["events"]["messages"]["item"]["traits"] == []

    unknown_op = AsyncAPIConfig(
        operation_traits={"validOp": OperationTrait(summary="ok")},
        channels=[
            ChannelDefinition(
                key="events",
                address="events",
                operations=[
                    OperationDefinition(action="send", traits=["missingOp"], messages=[MessageDefinition(payload=int)])
                ],
            )
        ],
    )
    with pytest.raises(ImproperlyConfiguredException, match=r"Unknown operation trait 'missingOp'.*validOp"):
        AsyncAPIGenerator(Litestar([]), unknown_op).build_schema()

    unknown_msg = AsyncAPIConfig(
        message_traits={"validMsg": MessageTrait(summary="ok")},
        channels=[
            ChannelDefinition(
                key="events",
                address="events",
                operations=[
                    OperationDefinition(action="send", messages=[MessageDefinition(payload=int, traits=["missingMsg"])])
                ],
            )
        ],
    )
    with pytest.raises(ImproperlyConfiguredException, match=r"Unknown message trait 'missingMsg'.*validMsg"):
        AsyncAPIGenerator(Litestar([]), unknown_msg).build_schema()
