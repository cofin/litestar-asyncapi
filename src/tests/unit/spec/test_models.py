"""Serialization tests for AsyncAPI specification models and protocol bindings."""

from litestar_asyncapi.spec import (
    AsyncAPI,
    Channel,
    Components,
    Contact,
    CorrelationId,
    ExternalDocumentation,
    Info,
    License,
    Message,
    Operation,
    OperationAction,
    Parameter,
    Reference,
    Schema,
    SchemaType,
    SecurityScheme,
    SecuritySchemeType,
    Server,
    ServerVariable,
    Tag,
)
from litestar_asyncapi.spec.bindings import (
    AMQPChannelBinding,
    KafkaChannelBinding,
    KafkaMessageBinding,
    WebSocketChannelBinding,
)


def test_asyncapi_root_serialization() -> None:
    message = Message(name="ChatMessage", payload=Schema(type=SchemaType.OBJECT))
    channel = Channel(address="/chat/{room}", messages={"chat": message})
    operation = Operation(action=OperationAction.RECEIVE, channel=Reference("#/channels/chat"))

    doc = AsyncAPI(
        info=Info(title="My API", version="1.0.0"),
        default_content_type="application/json",
        channels={"chat": channel},
        operations={"receiveChat": operation},
        components=Components(schemas={"ChatPayload": Schema(type=SchemaType.OBJECT)}),
    )

    schema = doc.to_schema()
    assert schema["asyncapi"] == "3.1.0"
    assert schema["info"]["title"] == "My API"
    assert schema["defaultContentType"] == "application/json"
    assert schema["channels"]["chat"]["address"] == "/chat/{room}"
    assert schema["channels"]["chat"]["messages"]["chat"]["name"] == "ChatMessage"
    assert schema["operations"]["receiveChat"]["action"] == "receive"


def test_info_serialization() -> None:
    info = Info(
        title="Test",
        version="1.0.0",
        description="Desc",
        contact=Contact(name="Dev", email="dev@example.com"),
        license=License(name="MIT", url="https://example.com/license"),
    )

    schema = info.to_schema()
    assert schema["title"] == "Test"
    assert schema["version"] == "1.0.0"
    assert schema["description"] == "Desc"
    assert schema["contact"]["email"] == "dev@example.com"
    assert schema["license"]["name"] == "MIT"


def test_server_serialization() -> None:
    server = Server(
        host="localhost:8000", protocol="ws", variables={"env": ServerVariable(default="dev", enum=["dev", "prod"])}
    )

    schema = server.to_schema()
    assert schema["host"] == "localhost:8000"
    assert schema["protocol"] == "ws"
    assert schema["variables"]["env"]["default"] == "dev"
    assert schema["variables"]["env"]["enum"] == ["dev", "prod"]


def test_channel_serialization_with_parameters_and_messages() -> None:
    channel = Channel(
        address="/chat/{room}",
        parameters={"room": Parameter(description="The chat room ID")},
        messages={"chat": Message(name="Chat", payload=Schema(type=SchemaType.OBJECT))},
    )
    schema = channel.to_schema()
    assert schema["address"] == "/chat/{room}"
    assert schema["parameters"]["room"]["description"] == "The chat room ID"
    assert schema["messages"]["chat"]["payload"]["type"] == "object"


def test_operation_serialization() -> None:
    operation = Operation(
        action=OperationAction.SEND,
        channel=Reference("#/channels/chat"),
        messages=[Reference("#/channels/chat/messages/Chat")],
    )

    schema = operation.to_schema()
    assert schema["action"] == "send"
    assert schema["channel"]["$ref"] == "#/channels/chat"
    assert "operationId" not in schema
    assert schema["messages"][0]["$ref"] == "#/channels/chat/messages/Chat"


def test_message_serialization_with_payload_and_correlation_id() -> None:
    message = Message(
        name="Event",
        payload=Schema(type=SchemaType.OBJECT),
        correlation_id=CorrelationId(location="$message.header#/correlationId"),
        content_type="application/json",
    )

    schema = message.to_schema()
    assert schema["name"] == "Event"
    assert schema["payload"]["type"] == "object"
    assert schema["correlationId"]["location"] == "$message.header#/correlationId"
    assert schema["contentType"] == "application/json"


def test_components_serialization() -> None:
    components = Components(
        schemas={"Foo": Schema(type=SchemaType.OBJECT)},
        security_schemes={
            "ApiKeyAuth": SecurityScheme(type=SecuritySchemeType.API_KEY, name="X-API-Key", in_="header")
        },
    )

    data = components.to_schema()
    assert data["schemas"]["Foo"]["type"] == "object"
    assert data["securitySchemes"]["ApiKeyAuth"]["type"] == "apiKey"


def test_correlation_id_and_extensions() -> None:
    cid = CorrelationId(location="$message.header#/correlationId", description="Correlation ID")
    cid.extensions["x-provider"] = "aws"
    schema = cid.to_schema()
    assert schema["location"] == "$message.header#/correlationId"
    assert schema["description"] == "Correlation ID"
    assert schema["x-provider"] == "aws"


def test_tag_and_extensions() -> None:
    tag = Tag(
        name="user", description="User operations", external_docs=ExternalDocumentation(url="https://example.com")
    )
    tag.extensions["x-internal"] = True
    schema = tag.to_schema()
    assert schema["name"] == "user"
    assert schema["description"] == "User operations"
    assert schema["externalDocs"]["url"] == "https://example.com"
    assert schema["x-internal"] is True


def test_schema_serialization_aliases_and_subschemas() -> None:
    schema = Schema(
        type=SchemaType.OBJECT,
        not_=Schema(type=SchemaType.NULL),
        one_of=[Schema(type=SchemaType.STRING), Schema(type=SchemaType.INTEGER)],
    )
    data = schema.to_schema()
    assert data["type"] == "object"
    assert data["not"]["type"] == "null"
    assert data["oneOf"][0]["type"] == "string"

    boolean_schema = Schema(
        properties={"flag": True, "meta": {"type": "string"}},
        additional_properties=False,
        items={"type": "integer"},
        prefix_items=[True, Reference("#/components/schemas/Item")],
        all_of=[True, {"type": "object"}],
        any_of=[False],
        not_=False,
    )
    boolean_data = boolean_schema.to_schema()
    assert boolean_data["properties"] == {"flag": True, "meta": {"type": "string"}}
    assert boolean_data["additionalProperties"] is False
    assert boolean_data["not"] is False
    assert boolean_data["anyOf"] == [False]


def test_protocol_bindings_serialization() -> None:
    ws_versioned = WebSocketChannelBinding(binding_version="0.1.0", method="GET").to_schema()
    assert ws_versioned == {"bindingVersion": "0.1.0", "method": "GET"}

    ws_binding = WebSocketChannelBinding(
        query=Schema(type=SchemaType.OBJECT), headers=Reference("#/components/schemas/Headers")
    )
    assert ws_binding.to_schema() == {"query": {"type": "object"}, "headers": {"$ref": "#/components/schemas/Headers"}}

    assert KafkaMessageBinding(key=Schema(type=SchemaType.STRING)).to_schema() == {"key": {"type": "string"}}
    assert KafkaMessageBinding(key=Reference("#/components/schemas/Key")).to_schema() == {
        "key": {"$ref": "#/components/schemas/Key"}
    }

    kafka_channel = KafkaChannelBinding(binding_version="0.5.0", topic="events", partitions=3).to_schema()
    assert kafka_channel == {"bindingVersion": "0.5.0", "topic": "events", "partitions": 3}

    amqp_channel = AMQPChannelBinding(binding_version="0.3.0", is_="routingKey", queue={"name": "q"}).to_schema()
    assert amqp_channel == {"bindingVersion": "0.3.0", "is": "routingKey", "queue": {"name": "q"}}
