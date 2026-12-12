from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest

from litestar_asyncapi.asyncapi.generator import AsyncAPIGenerator
from litestar_asyncapi.spec import AsyncAPI, OperationAction, Reference, Schema, SchemaType

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from litestar import WebSocket


def test_generator_builds_document_with_channels_and_operations() -> None:
    from litestar import Litestar, websocket_listener
    from litestar.handlers.websocket_handlers.stream import websocket_stream

    @dataclass
    class Payload:
        value: int

    @websocket_listener("/listen", signature_namespace={"Payload": Payload})
    async def listener(socket: "WebSocket", data: Payload) -> Payload:
        raise RuntimeError

    @websocket_stream("/stream", signature_namespace={"Payload": Payload})
    async def stream() -> "AsyncGenerator[Payload, None]":
        if TYPE_CHECKING:  # pragma: no cover
            yield Payload(value=1)

    app = Litestar(route_handlers=[listener, stream])

    from litestar_asyncapi import AsyncAPIConfig

    config = AsyncAPIConfig(title="Test", version="1.0.0", description="desc")
    document = AsyncAPIGenerator(app=app, config=config).build_asyncapi()

    assert isinstance(document, AsyncAPI)
    assert document.asyncapi == "3.1.0"
    assert document.info.title == "Test"
    assert document.default_content_type is None
    assert "/listen" in document.channels
    assert "/stream" in document.channels
    assert {op.action for op in document.operations.values()} == {OperationAction.RECEIVE, OperationAction.SEND}

    receive = next(op for op in document.operations.values() if op.action is OperationAction.RECEIVE)
    assert receive.messages is not None
    assert isinstance(receive.messages[0], Reference)
    channel = document.channels["/listen"]
    assert channel.messages is not None
    message_key = receive.messages[0].ref.split("/")[-1]
    assert message_key in channel.messages


def test_generator_ensures_unique_operation_ids_for_channels_plugin() -> None:
    from litestar import Litestar
    from litestar.channels.backends.memory import MemoryChannelsBackend
    from litestar.channels.plugin import ChannelsPlugin

    from litestar_asyncapi import AsyncAPIConfig

    plugin = ChannelsPlugin(MemoryChannelsBackend(), channels=["news", "alerts"], create_ws_route_handlers=False)
    app = Litestar(route_handlers=[], plugins=[plugin])
    config = AsyncAPIConfig(include_websocket_routes=False, include_channels_plugin=True)

    document = AsyncAPIGenerator(app=app, config=config).build_asyncapi()
    operation_ids = list(document.operations)

    assert all(operation_ids)
    assert len(operation_ids) == len(set(operation_ids))


def test_conflicting_discovered_channels_do_not_overwrite() -> None:
    from litestar import Litestar, websocket_listener
    from litestar.exceptions import ImproperlyConfiguredException

    from litestar_asyncapi import AsyncAPIConfig

    @websocket_listener("/same")
    async def first(data: str) -> None:
        return None

    @websocket_listener("/same")
    async def second(data: int) -> None:
        return None

    with pytest.raises(
        ImproperlyConfiguredException,
        match=r"Conflicting channel '/same': route /same handler first and route /same handler second",
    ):
        AsyncAPIGenerator(Litestar([second, first]), AsyncAPIConfig()).build_schema()


@pytest.mark.parametrize(
    ("payload", "content_type"),
    [
        (Reference(ref="#/components/schemas/User"), "application/json"),
        (Schema(type=SchemaType.OBJECT, properties={"id": Schema(type=SchemaType.INTEGER)}), "application/json"),
        (Schema(type=SchemaType.ARRAY), "application/json"),
        (Schema(), None),
    ],
)
def test_message_content_type_is_inferred_only_for_structured_payloads(
    payload: Schema | Reference, content_type: str | None
) -> None:
    from litestar import Litestar

    from litestar_asyncapi import AsyncAPIConfig, ChannelDefinition, MessageDefinition, OperationDefinition
    from litestar_asyncapi.spec import Components

    config = AsyncAPIConfig(
        components=Components(schemas={"User": Schema(type=SchemaType.OBJECT)}),
        channels=[
            ChannelDefinition(
                "events",
                "/events",
                [OperationDefinition(action="send", messages=[MessageDefinition(name="Event", payload=payload)])],
            )
        ],
    )
    message = AsyncAPIGenerator(Litestar([]), config).build_schema()["channels"]["events"]["messages"]["Event"]
    assert message.get("contentType") == content_type


def test_operation_id_case_insensitive_collision() -> None:
    from litestar import Litestar, websocket

    from litestar_asyncapi import AsyncAPIConfig

    @websocket("/op1", operation_id="myOp")
    async def handler1(socket: "WebSocket") -> None:
        return None

    @websocket("/op2", operation_id="MYOP")
    async def handler2(socket: "WebSocket") -> None:
        return None

    config = AsyncAPIConfig(include_raw_websocket_routes=True)
    with pytest.warns(UserWarning, match="cannot infer the raw WebSocket"):
        operations = AsyncAPIGenerator(Litestar([handler1, handler2]), config).build_asyncapi().operations

    assert len(operations) == 4
    assert len({key.casefold() for key in operations}) == 4


def test_strict_uniqueness_raises_exception() -> None:
    from litestar import Litestar, websocket
    from litestar.exceptions import ImproperlyConfiguredException

    from litestar_asyncapi import AsyncAPIConfig

    @websocket("/op1", operation_id="myOp")
    async def handler1(socket: "WebSocket") -> None:
        return None

    @websocket("/op2", operation_id="myOp")
    async def handler2(socket: "WebSocket") -> None:
        return None

    config = AsyncAPIConfig(strict_uniqueness=True, include_raw_websocket_routes=True)
    with (
        pytest.warns(UserWarning, match="cannot infer the raw WebSocket"),
        pytest.raises(ImproperlyConfiguredException, match="Duplicate operationId found"),
    ):
        AsyncAPIGenerator(Litestar([handler1, handler2]), config).build_asyncapi()


def test_reversed_explicit_channels_have_stable_sanitized_casefold_keys() -> None:
    from litestar import Litestar

    from litestar_asyncapi import AsyncAPIConfig, ChannelDefinition, MessageDefinition, OperationDefinition

    channels = [
        ChannelDefinition(
            key,
            "/shared",
            [OperationDefinition(action="send", operation_id=operation_id, messages=[MessageDefinition(payload=int)])],
        )
        for key, operation_id in [("z", "A/B"), ("a", "a b"), ("c", "A_B")]
    ]
    app = Litestar([])
    first = AsyncAPIGenerator(app, AsyncAPIConfig(channels=channels)).build_schema()
    second = AsyncAPIGenerator(app, AsyncAPIConfig(channels=list(reversed(channels)))).build_schema()
    assert first == second
    assert set(first["channels"]) == {"a", "c", "z"}
    assert list(first["operations"]) == ["a_b", "A_B_2", "A_B_3"]


def test_channel_message_refs_uri_escape_literal_percent() -> None:
    from litestar import Litestar

    from litestar_asyncapi import AsyncAPIConfig, ChannelDefinition, MessageDefinition, OperationDefinition

    document = AsyncAPIGenerator(
        Litestar([]),
        AsyncAPIConfig(
            channels=[
                ChannelDefinition(
                    "literal%2F/#",
                    "/socket",
                    [OperationDefinition(action="send", messages=[MessageDefinition(name="m%/~", payload=int)])],
                )
            ]
        ),
    ).build_schema()
    operation = next(iter(document["operations"].values()))
    assert operation["channel"]["$ref"] == "#/channels/literal%252F~1%23"
    assert operation["messages"] == [{"$ref": "#/channels/literal%252F~1%23/messages/m%25~1~0"}]


@pytest.mark.parametrize("send_payload", [str, int])
def test_same_named_message_is_shared_or_rejected_across_operations(send_payload: type) -> None:
    from litestar import Litestar, websocket
    from litestar.exceptions import ImproperlyConfiguredException

    from litestar_asyncapi import AsyncAPIConfig, asyncapi_message

    @asyncapi_message(action="send", name="Value", payload=send_payload)
    @asyncapi_message(action="receive", name="Value", payload=str)
    @websocket("/values")
    async def values(socket: "WebSocket") -> None:
        return None

    generator = AsyncAPIGenerator(Litestar([values]), AsyncAPIConfig())
    if send_payload is int:
        with pytest.raises(ImproperlyConfiguredException, match="Conflicting message 'Value' on channel '/values'"):
            generator.build_schema()
        return
    document = generator.build_schema()
    assert set(document["channels"]["/values"]["messages"]) == {"Value"}
    assert {operation["messages"][0]["$ref"] for operation in document["operations"].values()} == {
        "#/channels/~1values/messages/Value"
    }


def test_build_schema_applies_app_type_encoders_identically_to_plugin() -> None:
    from decimal import Decimal
    from uuid import UUID

    from litestar import Litestar

    from litestar_asyncapi import AsyncAPIConfig, AsyncAPIPlugin
    from litestar_asyncapi.spec import Components, Schema

    class CustomToken:
        def __init__(self, value: str) -> None:
            self.value = value

    config = AsyncAPIConfig(
        components=Components(
            schemas={
                "Literal": Schema(
                    example={"token": CustomToken("x"), "amount": Decimal("2.50"), "id": UUID(int=2), "nil": None}
                )
            }
        )
    )
    app = Litestar([], openapi_config=None, type_encoders={CustomToken: lambda value: {"custom": value.value}})
    generated = AsyncAPIGenerator(app=app, config=config).build_schema()
    from_plugin = AsyncAPIPlugin(config).get_asyncapi_schema(app)
    assert generated == from_plugin
    assert generated["components"]["schemas"]["Literal"]["example"] == {
        "token": {"custom": "x"},
        "amount": "2.50",
        "id": "00000000-0000-0000-0000-000000000002",
        "nil": None,
    }


def test_definition_key_distinguishes_enums_structs_models_attrs_and_patterns() -> None:
    import re
    from enum import Enum

    import msgspec

    from litestar_asyncapi.asyncapi.generator import _definition_key

    class Color(Enum):
        RED = 1
        BLUE = 2

    class ItemStruct(msgspec.Struct):
        a: int
        b: int | msgspec.UnsetType = msgspec.UNSET

    assert _definition_key(Color.RED) != _definition_key(Color.BLUE)
    assert _definition_key(Color.RED) != _definition_key(1)
    assert _definition_key(ItemStruct(a=1)) != _definition_key(ItemStruct(a=2))
    assert _definition_key(ItemStruct(a=1, b=msgspec.UNSET)) != _definition_key(ItemStruct(a=1, b=1))
    assert _definition_key(re.compile("abc")) != _definition_key(re.compile("xyz", re.IGNORECASE))

    attrs = pytest.importorskip("attrs")

    @attrs.define
    class AttrItem:
        x: int

    assert _definition_key(AttrItem(1)) != _definition_key(AttrItem(2))

    pydantic = pytest.importorskip("pydantic")

    class PyModel(pydantic.BaseModel):
        x: int

    assert _definition_key(PyModel(x=1)) != _definition_key(PyModel(x=2))


def test_at_prefixed_named_message_does_not_collide_with_unnamed_message() -> None:
    from litestar import Litestar

    from litestar_asyncapi import AsyncAPIConfig, ChannelDefinition, MessageDefinition, OperationDefinition

    config = AsyncAPIConfig(
        channels=[
            ChannelDefinition(
                key="ch",
                address="ch",
                operations=[
                    OperationDefinition(
                        action="send", operation_id="op_send", messages=[MessageDefinition(payload=str)]
                    ),
                    OperationDefinition(
                        action="receive",
                        operation_id="op_recv",
                        messages=[MessageDefinition(name="@op_send", payload=int)],
                    ),
                ],
            )
        ]
    )
    document = AsyncAPIGenerator(Litestar([]), config).build_schema()
    assert {"op_send", "@op_send"} == set(document["channels"]["ch"]["messages"])


def test_reply_resolves_case_fold_suffixed_message_name() -> None:
    from litestar import Litestar

    from litestar_asyncapi import (
        AsyncAPIConfig,
        ChannelDefinition,
        MessageDefinition,
        OperationDefinition,
        ReplyDefinition,
    )

    config = AsyncAPIConfig(
        channels=[
            ChannelDefinition(
                key="resp",
                address="resp",
                operations=[
                    OperationDefinition(
                        action="send", operation_id="emit_a", messages=[MessageDefinition(name="Ping", payload=str)]
                    ),
                    OperationDefinition(
                        action="send", operation_id="emit_b", messages=[MessageDefinition(name="ping", payload=int)]
                    ),
                ],
            ),
            ChannelDefinition(
                key="req",
                address="req",
                operations=[
                    OperationDefinition(
                        action="receive",
                        operation_id="request",
                        reply=ReplyDefinition("resp", messages=["ping"]),
                        messages=[MessageDefinition(name="ask", payload=bool)],
                    )
                ],
            ),
        ]
    )
    document = AsyncAPIGenerator(Litestar([]), config).build_schema()
    assert {"Ping", "ping_2"} == set(document["channels"]["resp"]["messages"])
    assert document["operations"]["request"]["reply"]["messages"] == [{"$ref": "#/channels/resp/messages/ping_2"}]


def test_infer_content_type_checks_combinator_branches_and_multiformat() -> None:
    from litestar_asyncapi.asyncapi.generator import _infer_content_type
    from litestar_asyncapi.spec import MultiFormatSchema, Reference, Schema

    assert _infer_content_type(None) is None
    assert (
        _infer_content_type(
            MultiFormatSchema(schema_format="application/vnd.oai.openapi;version=3.1.0", schema={"type": "object"})
        )
        is None
    )
    assert _infer_content_type(Schema(one_of=[Reference(ref="#/components/schemas/Item"), Schema(type="null")])) == (
        "application/json"
    )
    assert _infer_content_type({"anyOf": [{"type": "string"}, {"properties": {"x": {"type": "integer"}}}]}) == (
        "application/json"
    )
    assert _infer_content_type({"allOf": [{"$ref": "#/components/schemas/Base"}, {"description": "ext"}]}) == (
        "application/json"
    )
    assert _infer_content_type({"oneOf": [{"type": "string"}, {"type": "null"}]}) is None
