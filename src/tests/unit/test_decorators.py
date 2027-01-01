from typing import Any

import pytest
from litestar import Controller, Litestar, Router, get, websocket_listener
from litestar.exceptions import ImproperlyConfiguredException

from litestar_asyncapi import AsyncAPIConfig, MessageDefinition, ReplyDefinition, asyncapi_message, asyncapi_operation
from litestar_asyncapi.asyncapi.generator import AsyncAPIGenerator
from litestar_asyncapi.decorators import ASYNCAPI_OPT_KEY, AsyncAPIMetadata
from litestar_asyncapi.spec import Components, OperationAction, SecurityScheme


def _plain_target() -> None:
    return None


class _ControllerTarget(Controller):
    path = "/ctrl"

    @get("/ping")
    async def ping(self) -> dict[str, str]:
        return {"ok": "yes"}


def test_decorators_attach_metadata_to_handler_opt() -> None:
    def fn(socket: Any, data: Any) -> Any:
        return None

    handler = websocket_listener("/ws")(fn)
    asyncapi_operation(action="receive", operation_id="recv", summary="in")(handler)
    asyncapi_message(action=OperationAction.RECEIVE, payload=int, name="Inbound")(handler)

    assert ASYNCAPI_OPT_KEY in handler.opt
    metadata = handler.opt[ASYNCAPI_OPT_KEY]
    assert isinstance(metadata, AsyncAPIMetadata)
    operation = metadata.operations[OperationAction.RECEIVE]
    assert operation.operation_id == "recv"
    assert operation.summary == "in"
    assert operation.messages[0] is not None
    assert operation.messages[0].name == "Inbound"
    assert operation.messages[0].payload is int


def test_named_messages_are_preserved_as_choices() -> None:
    @asyncapi_message(action="receive", name="Number", payload=int)
    @asyncapi_message(action="receive", name="Text", payload=str)
    @websocket_listener("/choices")
    async def handler(data: str) -> None:
        return None

    schema = AsyncAPIGenerator(Litestar([handler]), AsyncAPIConfig()).build_document()
    assert {message["name"] for message in schema["channels"]["/choices"]["messages"].values()} == {"Number", "Text"}


def test_repeated_message_name_and_unnamed_repeat_fail() -> None:
    async def fn(data: str) -> None:
        return None

    handler = websocket_listener("/names")(fn)
    asyncapi_message(action="receive", name="Value", payload=str)(handler)
    with pytest.raises(ValueError, match="Conflicting message declarations for 'Value'"):
        asyncapi_message(action="receive", name="Value", payload=int)(handler)
    messages = handler.opt[ASYNCAPI_OPT_KEY].operations[OperationAction.RECEIVE].messages
    assert [message.payload for message in messages] == [str]
    with pytest.raises(ImproperlyConfiguredException, match=r"Ambiguous unnamed.*/names.*handler fn:"):
        asyncapi_message(action="receive", payload=bool)(handler)


@pytest.mark.parametrize("message_first", [True, False])
def test_operation_and_message_decorators_merge_in_either_order(message_first: bool) -> None:
    async def fn(data: str) -> None:
        return None

    operation = asyncapi_operation(
        action="receive", summary="in", messages=[MessageDefinition(name="Text", payload=str)]
    )
    message = asyncapi_message(action="receive", name="Number", payload=int)
    first, second = (message, operation) if message_first else (operation, message)
    handler = second(first(websocket_listener("/merge")(fn)))

    schema = AsyncAPIGenerator(Litestar([handler]), AsyncAPIConfig()).build_document()
    assert {item["name"] for item in schema["channels"]["/merge"]["messages"].values()} == {"Number", "Text"}
    assert schema["operations"]["fn_receive"]["summary"] == "in"
    assert len(schema["operations"]["fn_receive"]["messages"]) == 2


@pytest.mark.parametrize("message_first", [True, False])
def test_conflicting_message_name_across_decorators_fails_in_either_order(message_first: bool) -> None:
    async def fn(data: str) -> None:
        return None

    operation = asyncapi_operation(action="receive", messages=[MessageDefinition(name="Value", payload=str)])
    message = asyncapi_message(action="receive", name="Value", payload=int)
    first, second = (message, operation) if message_first else (operation, message)
    handler = first(websocket_listener("/conflict")(fn))
    with pytest.raises(ValueError, match="Conflicting message declarations for 'Value' in operation 'receive'"):
        second(handler)


def test_empty_operation_messages_override_inference() -> None:
    @asyncapi_operation(action="receive", messages=[])
    @websocket_listener("/no-messages")
    async def handler(data: int) -> None:
        return None

    document = AsyncAPIGenerator(Litestar([handler]), AsyncAPIConfig()).build_document()
    assert next(iter(document["operations"].values()))["messages"] == []
    assert not document["channels"]["/no-messages"].get("messages")


def test_decorators_normalize_action_through_operation_definition() -> None:
    async def fn(data: str) -> None:
        return None

    handler = asyncapi_message(action=" Receive ", name="Text", payload=str)(websocket_listener("/actions")(fn))
    assert list(handler.opt[ASYNCAPI_OPT_KEY].operations) == [OperationAction.RECEIVE]
    with pytest.raises(ValueError, match="Invalid action 'publish'"):
        asyncapi_operation(action="publish")


@pytest.mark.parametrize("target", [_plain_target, _ControllerTarget, Router("/r", route_handlers=[])])
def test_decorators_require_route_handler_instance(target: Any) -> None:
    with pytest.raises(ImproperlyConfiguredException, match="must wrap a Litestar route handler"):
        asyncapi_operation(action="send", summary="x")(target)
    with pytest.raises(ImproperlyConfiguredException, match="must wrap a Litestar route handler"):
        asyncapi_message(action="send", payload=str)(target)


def test_bottom_up_unnamed_then_named_message_decorator_and_operation_messages_fail() -> None:
    async def fn(data: str) -> None:
        return None

    unnamed = asyncapi_message(action="receive", payload=str)(websocket_listener("/bottom-up")(fn))
    with pytest.raises(ImproperlyConfiguredException, match=r"Ambiguous unnamed.*/bottom-up.*handler fn:"):
        asyncapi_message(action="receive", name="Named", payload=int)(unnamed)

    with pytest.raises(ImproperlyConfiguredException, match="Ambiguous unnamed AsyncAPI message"):
        asyncapi_operation(
            action="receive", messages=[MessageDefinition(payload=str), MessageDefinition(name="Second", payload=int)]
        )(websocket_listener("/op-unnamed")(fn))


def test_operation_decorator_accepts_security_and_reply_names() -> None:
    @asyncapi_operation(action="receive", security=["token"], reply=ReplyDefinition("/ask", messages=["answer"]))
    @asyncapi_message(action="send", name="answer", payload=str)
    @websocket_listener("/ask")
    async def ask(data: str) -> str:
        return data

    config = AsyncAPIConfig(
        components=Components(security_schemes={"token": SecurityScheme(type="httpApiKey", name="t", in_="query")})
    )
    operation = AsyncAPIGenerator(Litestar([ask]), config).build_document()["operations"]["ask_receive"]

    assert operation["security"] == [{"$ref": "#/components/securitySchemes/token"}]
    assert operation["reply"] == {
        "channel": {"$ref": "#/channels/~1ask"},
        "messages": [{"$ref": "#/channels/~1ask/messages/answer"}],
    }
    with pytest.raises(TypeError, match="security must be a list of names"):
        asyncapi_operation(action="receive", security="token")  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="traits must be a list of names"):
        asyncapi_operation(action="receive", traits="common")  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="traits must be a list of names"):
        asyncapi_message(action="receive", traits="common")  # type: ignore[arg-type]


def test_decorators_reject_registered_handler_and_opt_collision() -> None:
    @websocket_listener("/registered")
    async def registered(data: str) -> str:
        return data

    app = Litestar([registered])
    bound = next(route.route_handler for route in app.routes if route.path_format == "/registered")
    with pytest.raises(ImproperlyConfiguredException, match="before registering"):
        asyncapi_operation(action="receive", summary="late")(bound)
    with pytest.raises(ImproperlyConfiguredException, match="before registering"):
        asyncapi_message(action="receive", name="Late", payload=str)(bound)

    @websocket_listener("/collision", opt={ASYNCAPI_OPT_KEY: "custom"})
    async def colliding(data: str) -> str:
        return data

    with pytest.raises(ImproperlyConfiguredException, match="non-AsyncAPI value"):
        asyncapi_operation(action="receive", summary="clash")(colliding)
