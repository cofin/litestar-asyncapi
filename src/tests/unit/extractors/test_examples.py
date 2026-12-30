"""Unit tests for message example generation and precedence."""

import warnings
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from typing import Annotated, NewType

import pytest
from litestar import Litestar, WebSocket, websocket_listener
from litestar.handlers.websocket_handlers.stream import websocket_stream
from litestar.openapi.spec import Example
from litestar.params import KwargDefinition
from litestar.typing import FieldDefinition
from pydantic import BaseModel, ConfigDict

from litestar_asyncapi import (
    AsyncAPIConfig,
    ChannelDefinition,
    MessageDefinition,
    OperationDefinition,
    asyncapi_message,
)
from litestar_asyncapi.asyncapi.generator import AsyncAPIGenerator
from litestar_asyncapi.spec import MultiFormatSchema


def test_examples_generated_for_listener_and_stream_messages() -> None:
    @dataclass
    class Payload:
        value: int

    @websocket_listener("/ws", signature_namespace={"Payload": Payload})
    async def handler(data: Payload) -> Payload:
        raise RuntimeError

    @websocket_stream("/stream", signature_namespace={"Payload": Payload})
    async def stream() -> AsyncGenerator[Payload, None]:
        yield Payload(value=1)

    document = AsyncAPIGenerator(Litestar([handler, stream]), AsyncAPIConfig(create_examples=True)).build_document()
    ws_messages = document["channels"]["/ws"]["messages"]
    assert len(ws_messages) == 2
    assert all(isinstance(message["examples"][0]["payload"]["value"], int) for message in ws_messages.values())

    stream_message = next(iter(document["channels"]["/stream"]["messages"].values()))
    assert isinstance(stream_message["examples"][0]["payload"]["value"], int)


def test_decorator_examples_override_generated_examples() -> None:
    @dataclass
    class Payload:
        value: int

    @asyncapi_message(action="receive", payload=Payload, examples=[{"value": 123}])
    @websocket_listener("/ws", signature_namespace={"Payload": Payload})
    async def handler(socket: WebSocket, data: Payload) -> Payload:
        raise RuntimeError

    document = AsyncAPIGenerator(
        Litestar(route_handlers=[handler]), AsyncAPIConfig(create_examples=True)
    ).build_document()
    messages = document["channels"]["/ws"]["messages"]
    receive = next(message for key, message in messages.items() if "receive" in key)
    send = next(message for key, message in messages.items() if "send" in key)
    assert receive["examples"] == [{"payload": {"value": 123}}]
    assert isinstance(send["examples"][0]["payload"]["value"], int)


def test_explicit_empty_examples_prevent_generation(monkeypatch: pytest.MonkeyPatch) -> None:
    def unexpected(*args: object, **kwargs: object) -> None:
        pytest.fail("Explicit examples must prevent automatic generation")

    monkeypatch.setattr("litestar_asyncapi.asyncapi.utils.examples.example_value", unexpected)

    @asyncapi_message(action="receive", examples=[])
    @websocket_listener("/empty")
    async def handler(data: int) -> None:
        return None

    document = AsyncAPIGenerator(Litestar([handler]), AsyncAPIConfig(create_examples=True)).build_document()
    assert next(iter(document["channels"]["/empty"]["messages"].values()))["examples"] == []


def test_declared_model_examples_precede_generation(monkeypatch: pytest.MonkeyPatch) -> None:
    class Payload(BaseModel):
        model_config = ConfigDict(json_schema_extra={"examples": [{"value": None}]})
        value: int | None

    def unexpected(*args: object, **kwargs: object) -> None:
        pytest.fail("Declared examples must prevent automatic generation")

    monkeypatch.setattr("litestar_asyncapi.asyncapi.utils.examples.example_value", unexpected)

    @websocket_listener("/declared", signature_namespace={"Payload": Payload})
    async def handler(data: Payload) -> None:
        return None

    document = AsyncAPIGenerator(Litestar([handler]), AsyncAPIConfig(create_examples=True)).build_document()
    assert next(iter(document["channels"]["/declared"]["messages"].values()))["examples"] == [
        {"payload": {"value": None}}
    ]


def test_explicit_null_message_example_is_preserved() -> None:
    @asyncapi_message(action="receive", examples=[None])
    @websocket_listener("/null")
    async def handler(data: int | None) -> None:
        return None

    document = AsyncAPIGenerator(Litestar([handler]), AsyncAPIConfig()).build_document()
    assert next(iter(document["channels"]["/null"]["messages"].values()))["examples"] == [{"payload": None}]


@pytest.mark.parametrize("enabled", [False, True])
def test_explicit_multiformat_payload_does_not_generate_examples(enabled: bool) -> None:
    @asyncapi_message(
        action="receive", payload=MultiFormatSchema("application/schema+json;version=draft-07", {"type": "string"})
    )
    @websocket_listener("/explicit-schema")
    async def handler(data: str) -> None:
        return None

    document = AsyncAPIGenerator(Litestar([handler]), AsyncAPIConfig(create_examples=enabled)).build_document()
    assert "examples" not in next(iter(document["channels"]["/explicit-schema"]["messages"].values()))


def test_declared_model_examples_precede_generation_behind_optional(monkeypatch: pytest.MonkeyPatch) -> None:
    class Payload(BaseModel):
        model_config = ConfigDict(json_schema_extra={"examples": [{"value": 7}]})
        value: int

    def unexpected(*args: object, **kwargs: object) -> None:
        pytest.fail("Declared examples must prevent automatic generation")

    monkeypatch.setattr("litestar_asyncapi.asyncapi.utils.examples.example_value", unexpected)

    @asyncapi_message(action="receive", payload=Payload | None)
    @websocket_listener("/optional")
    async def handler(data: int) -> None:
        return None

    document = AsyncAPIGenerator(Litestar([handler]), AsyncAPIConfig(create_examples=True)).build_document()
    assert next(iter(document["channels"]["/optional"]["messages"].values()))["examples"] == [{"payload": {"value": 7}}]


def test_named_payload_annotation_generates_example() -> None:
    @dataclass
    class Named:
        value: int

    @asyncapi_message(action="receive", payload="Named")
    @websocket_listener("/named")
    async def handler(data: int) -> None:
        return None

    app = Litestar([handler], signature_namespace={"Named": Named})
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        document = AsyncAPIGenerator(app, AsyncAPIConfig(create_examples=True)).build_document()
    examples = next(iter(document["channels"]["/named"]["messages"].values()))["examples"]
    assert isinstance(examples[0]["payload"]["value"], int)


@pytest.mark.parametrize("enabled", [False, True])
def test_optional_field_examples_precede_member_and_generated_examples(enabled: bool) -> None:
    payload = FieldDefinition.from_annotation(int | None, kwarg_definition=KwargDefinition(examples=[Example(value=7)]))
    config = AsyncAPIConfig(
        create_examples=enabled,
        channels=[
            ChannelDefinition(
                "events",
                "events",
                operations=[
                    OperationDefinition(action="send", messages=[MessageDefinition(name="Event", payload=payload)])
                ],
            )
        ],
    )
    document = AsyncAPIGenerator(Litestar([]), config).build_document()
    assert document["channels"]["events"]["messages"]["Event"]["examples"] == [{"payload": 7}]


def test_newtype_and_all_of_wrapper_and_singular_example_without_ghost_components() -> None:
    class PlainEvent(BaseModel):
        value: int

    class SingularEvent(BaseModel):
        model_config = ConfigDict(json_schema_extra={"example": {"count": 4}})
        count: int

    PlainAlias = NewType("PlainAlias", PlainEvent)
    SingularAlias = NewType("SingularAlias", SingularEvent)

    config = AsyncAPIConfig(
        channels=[
            ChannelDefinition(
                "events",
                "events",
                operations=[
                    OperationDefinition(
                        action="send",
                        messages=[
                            MessageDefinition(name="Plain", payload=PlainAlias),
                            MessageDefinition(name="Singular", payload=SingularAlias),
                            MessageDefinition(
                                name="Wrapped",
                                payload=Annotated[SingularEvent, KwargDefinition(description="wrapped singular")],
                            ),
                        ],
                    )
                ],
            )
        ]
    )
    document = AsyncAPIGenerator(Litestar([]), config).build_document()
    messages = document["channels"]["events"]["messages"]
    assert "examples" not in messages["Plain"]
    assert messages["Singular"]["examples"] == [{"payload": {"count": 4}}]
    assert messages["Wrapped"]["examples"] == [{"payload": {"count": 4}}]
    assert not any(
        schema == {} or "PlainAlias" in name or "SingularAlias" in name
        for name, schema in document["components"]["schemas"].items()
    )
