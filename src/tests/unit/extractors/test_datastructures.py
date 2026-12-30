"""Unit tests for explicit contract definitions and discovered channel datastructures."""

import pytest
from litestar import Litestar, Router, websocket_listener
from litestar.exceptions import ImproperlyConfiguredException

from litestar_asyncapi import (
    AsyncAPIConfig,
    ChannelDefinition,
    MessageDefinition,
    OperationDefinition,
    asyncapi_operation,
)
from litestar_asyncapi.asyncapi.datastructures import DiscoveredChannel, DiscoverySource
from litestar_asyncapi.asyncapi.extractors import extract_websocket_channels
from litestar_asyncapi.asyncapi.generator import AsyncAPIGenerator, _discover_channels
from litestar_asyncapi.decorators import ASYNCAPI_OPT_KEY, AsyncAPIMetadata
from litestar_asyncapi.spec import (
    CorrelationId,
    MessageExample,
    OperationAction,
    Reference,
    Reply,
    Schema,
    SchemaType,
    SecurityScheme,
    Server,
    Tag,
)


def test_message_definition_retains_payload_contract() -> None:
    payload = Schema(type=SchemaType.OBJECT)
    message = MessageDefinition(name="UserCreated", payload=payload, content_type="application/json")
    assert message.name == "UserCreated"
    assert message.content_type == "application/json"
    assert isinstance(message.payload, Schema)
    assert message.payload.type == SchemaType.OBJECT


def test_explicit_message_examples_normalize_only_at_assembly() -> None:
    example = MessageExample(name="empty", payload=None, headers={"id": "1"})
    definition = MessageDefinition(payload=int | None, examples=[example])
    config = AsyncAPIConfig(
        channels=[ChannelDefinition("events", "events", [OperationDefinition(action="send", messages=[definition])])]
    )
    document = AsyncAPIGenerator(Litestar([]), config).build_document()
    message = next(iter(document["channels"]["events"]["messages"].values()))
    assert message["examples"] == [{"name": "empty", "payload": None, "headers": {"id": "1"}}]
    assert definition.examples[0] is example
    assert definition.payload == int | None


def test_discovered_channel_defaults() -> None:
    channel = DiscoveredChannel(
        route_identity=None, key="room", address="/ws/{room}", source=DiscoverySource.WEBSOCKET, provenance="test"
    )
    assert channel.parameters is None
    assert channel.operations == ()


def test_explicit_contracts_preserve_metadata_and_replace_only_matching_key() -> None:
    @websocket_listener("/same")
    async def handler(data: str) -> None:
        return None

    operation = OperationDefinition(
        action="send",
        operation_id="published",
        tags=[Tag(name="events")],
        security=[SecurityScheme(type="userPassword")],
        bindings={"ws": {}},
        reply=Reply(channel=Reference(ref="#/channels/other")),
        messages=[
            MessageDefinition(
                name="first",
                payload=int,
                headers=dict[str, str],
                correlation_id=CorrelationId(location="$message.header#/id"),
            )
        ],
    )
    config = AsyncAPIConfig(
        servers={"main": Server(host="localhost", protocol="ws")},
        channels=[
            ChannelDefinition(
                key="/same",
                address="different",
                operations=[operation],
                servers=[Reference(ref="#/servers/main")],
                bindings={"ws": {}},
            ),
            ChannelDefinition(key="other", address="/same"),
        ],
    )
    app = Litestar([handler])
    channels = _discover_channels(app, config)
    assert [(channel.key, channel.address) for channel in channels] == [("/same", "different"), ("other", "/same")]
    assert channels[0].operations[0].messages[0].payload is int
    assert channels[0].source is DiscoverySource.CONFIG
    assert "channels[0]" in channels[0].provenance
    assert "operations[0]" in channels[0].operations[0].provenance
    document = AsyncAPIGenerator(app, config).build_document()
    assert document["operations"]["published"]["action"] == OperationAction.SEND
    assert document["operations"]["published"]["security"] == [{"type": "userPassword"}]
    assert document["operations"]["published"]["reply"]["channel"] == {"$ref": "#/channels/other"}
    assert document["operations"]["published"]["tags"] == [{"name": "events"}]
    assert document["channels"]["/same"]["messages"]["first"]["correlationId"]["location"] == "$message.header#/id"
    assert operation.messages[0].payload is int


def test_explicit_channel_conflicts_identify_both_sources() -> None:
    config = AsyncAPIConfig(channels=[ChannelDefinition("same", "one"), ChannelDefinition("same", "two")])
    with pytest.raises(ImproperlyConfiguredException, match=r"channels\[0\].*channels\[1\]"):
        AsyncAPIGenerator(Litestar([]), config).build_document()


def test_layered_native_handler_options_supply_typed_definitions() -> None:
    @websocket_listener("/inherited")
    async def inherited(data: str) -> None:
        return None

    @asyncapi_operation(action="receive", summary="handler wins")
    @websocket_listener("/local")
    async def local(data: str) -> None:
        return None

    metadata = AsyncAPIMetadata(
        operations={
            OperationAction.RECEIVE: OperationDefinition(
                action="receive", summary="router", messages=[MessageDefinition(payload=int)]
            )
        }
    )
    app = Litestar([Router("/parent", route_handlers=[inherited, local], opt={ASYNCAPI_OPT_KEY: metadata})])
    by_path = {channel.address: channel for channel in extract_websocket_channels(app)}
    assert by_path["/parent/inherited"].operations[0].summary == "router"
    assert by_path["/parent/inherited"].operations[0].messages[0].payload is int
    assert by_path["/parent/local"].operations[0].summary == "handler wins"
    assert "inherited" in by_path["/parent/inherited"].operations[0].provenance


def test_operation_definition_normalizes_action_text() -> None:
    assert OperationDefinition(action=" Send ").action is OperationAction.SEND
    assert OperationDefinition(action="RECEIVE").action is OperationAction.RECEIVE
    with pytest.raises(ValueError, match=r"Invalid action 'publish'\. Expected 'send' or 'receive'\."):
        OperationDefinition(action="publish")
    with pytest.raises(ImproperlyConfiguredException, match="Ambiguous unnamed AsyncAPI message"):
        OperationDefinition(action="send", messages=[MessageDefinition(payload=str), MessageDefinition(payload=int)])
    with pytest.raises(ImproperlyConfiguredException, match="Ambiguous unnamed AsyncAPI message"):
        OperationDefinition(
            action="send", messages=[MessageDefinition(name="Named", payload=str), MessageDefinition(payload=int)]
        )
    with pytest.raises(TypeError, match="traits must be a list of names"):
        MessageDefinition(payload=str, traits="shared")  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="traits must be a list of names"):
        OperationDefinition(action="send", traits="common")  # type: ignore[arg-type]
