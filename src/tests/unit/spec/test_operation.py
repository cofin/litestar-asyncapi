from litestar_asyncapi.spec import Operation, OperationAction, Reference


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
