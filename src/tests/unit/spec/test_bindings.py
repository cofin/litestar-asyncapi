from litestar_asyncapi.spec import Reference, Schema, SchemaType
from litestar_asyncapi.spec.bindings import KafkaMessageBinding, WebSocketChannelBinding


def test_websocket_binding_serialization() -> None:
    binding = WebSocketChannelBinding(binding_version="0.1.0", method="GET")
    data = binding.to_schema()
    assert data["bindingVersion"] == "0.1.0"
    assert data["method"] == "GET"


def test_websocket_and_kafka_bindings_accept_schema_and_reference() -> None:
    ws_binding = WebSocketChannelBinding(
        query=Schema(type=SchemaType.OBJECT), headers=Reference("#/components/schemas/Headers")
    )
    assert ws_binding.to_schema() == {"query": {"type": "object"}, "headers": {"$ref": "#/components/schemas/Headers"}}
    kafka_binding = KafkaMessageBinding(key=Schema(type=SchemaType.STRING))
    assert kafka_binding.to_schema() == {"key": {"type": "string"}}
    assert KafkaMessageBinding(key=Reference("#/components/schemas/Key")).to_schema() == {
        "key": {"$ref": "#/components/schemas/Key"}
    }
