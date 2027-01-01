"""Unit tests for the Litestar-3-first compatibility facade."""

import logging
import sys
from collections.abc import AsyncGenerator
from dataclasses import MISSING, dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, Literal

import attrs
import msgspec
import pytest
from litestar import Litestar, Router, WebSocket, websocket, websocket_listener
from litestar.dto import DataclassDTO, DTOConfig
from litestar.handlers.websocket_handlers.stream import websocket_stream
from litestar.openapi.spec import Reference, Schema
from litestar.params import FromPath, FromQuery, PathParameter
from litestar.plugins import pydantic as litestar_pydantic
from litestar.plugins.pydantic import PydanticPlugin
from litestar.routes.websocket import WebSocketRoute
from litestar.types import Empty
from litestar.typing import FieldDefinition
from pydantic import BaseModel, Field
from pydantic.fields import PydanticUndefined

from litestar_asyncapi import AsyncAPIConfig, AsyncAPIPlugin, AsyncAPIRouteConfig, asyncapi_message
from litestar_asyncapi import _compat as compat_module
from litestar_asyncapi import config as config_module
from litestar_asyncapi._compat import (
    IS_LITESTAR_V2,
    DTOPayload,
    create_schema_creator,
    create_static_assets_router,
    finalize_component_schemas,
    handler_data_dto,
    handler_return_dto,
    handler_type_encoders,
    is_handler_registered,
    is_undefined_default,
    make_app_ref,
    unwrap_optional_field,
    websocket_handler_callback,
    websocket_handler_name,
)
from litestar_asyncapi.asyncapi.extractors import extract_websocket_channels
from litestar_asyncapi.asyncapi.generator import AsyncAPIGenerator


def test_asyncapi_route_config_merge_and_schema_mode() -> None:
    outer_false = AsyncAPIRouteConfig(include_in_schema=False)
    inner_none = AsyncAPIRouteConfig(include_in_schema=None)
    inner_true = AsyncAPIRouteConfig(include_in_schema=True)

    assert inner_none.merge(outer_false) is outer_false
    assert inner_true.merge(outer_false) is inner_true
    assert outer_false.alters_schema("decode") is False
    assert outer_false.alters_schema("encode") is False
    assert AsyncAPIRouteConfig.plugin_class is AsyncAPIPlugin
    assert config_module.AsyncAPIRouteConfig is AsyncAPIRouteConfig
    with pytest.raises(AttributeError, match="nonexistent_attr"):
        _ = config_module.nonexistent_attr


def test_websocket_handler_callback_works_pre_and_post_registration() -> None:
    @websocket_listener("/echo")
    async def echo(data: str) -> str:
        return data

    assert websocket_handler_callback(echo).__name__ == "echo"
    app = Litestar([echo])
    registered = next(route.route_handler for route in app.routes if isinstance(route, WebSocketRoute))
    assert websocket_handler_callback(registered).__name__ == "echo"


def test_sync_websocket_listener_unwraps_async_callable_and_optional_content_types() -> None:
    @websocket_listener("/sync-text")
    def sync_text(data: str) -> str | None:
        """Echo optional plain text."""
        return data

    @websocket_listener("/sync-bytes")
    def sync_bytes(data: bytes) -> bytes | None:
        return data

    app = Litestar([sync_text, sync_bytes])
    handlers = {route.path_format: route.route_handler for route in app.routes if isinstance(route, WebSocketRoute)}
    assert websocket_handler_callback(handlers["/sync-text"]).__name__ == "sync_text"
    assert websocket_handler_name(handlers["/sync-text"]) == "sync_text"

    document = AsyncAPIGenerator(app, AsyncAPIConfig(use_handler_docstrings=True)).build_document()
    assert {"sync_text_receive", "sync_text_send", "sync_bytes_receive", "sync_bytes_send"} == set(
        document["operations"]
    )
    assert document["operations"]["sync_text_receive"]["description"] == "Echo optional plain text."
    assert document["operations"]["sync_text_send"]["description"] == "Echo optional plain text."
    assert document["channels"]["/sync-text"]["messages"]["sync_text_send"]["contentType"] == "text/plain"
    assert (
        document["channels"]["/sync-bytes"]["messages"]["sync_bytes_send"]["contentType"] == "application/octet-stream"
    )


def test_handler_attribute_helpers_and_dto_payload() -> None:
    @dataclass
    class Item:
        value: int
        secret: str

    class PublicDTO(DataclassDTO[Item]):
        config = DTOConfig(exclude={"secret"})

    class Custom:
        pass

    @websocket_listener(
        "/items",
        dto=PublicDTO,
        return_dto=PublicDTO,
        signature_namespace={"Item": Item},
        type_encoders={Custom: lambda _: "ok"},
    )
    async def items(data: Item) -> Item:
        return data

    app = Litestar([items])
    handler = next(route.route_handler for route in app.routes if isinstance(route, WebSocketRoute))
    assert handler_data_dto(handler) is PublicDTO
    assert handler_return_dto(handler) is PublicDTO
    assert Custom in handler_type_encoders(handler)

    creator = create_schema_creator(app)
    payload = DTOPayload(FieldDefinition.from_annotation(Item), PublicDTO, handler)
    schema = payload.create_schema(creator)
    components = finalize_component_schemas(creator)
    if isinstance(schema, Reference):
        component = components[schema.ref.split("/")[-1]]
    else:
        assert isinstance(schema, Schema)
        component = schema
    assert component.properties is not None
    assert set(component.properties) == {"value"}


@pytest.mark.skipif(IS_LITESTAR_V2, reason="Litestar 3 native request_parameter_definitions behavior")
def test_v3_path_parameters_ignore_from_query_collision_and_honor_router_parameters() -> None:
    @websocket_listener("/rooms/{room:str}/{topic:str}")
    async def room_handler(
        room: FromPath[Literal["lobby", "vip"]], topic: FromQuery[str] = "general", data: str = ""
    ) -> None:
        return None

    router = Router(
        "/chat",
        route_handlers=[room_handler],
        parameters=[PathParameter(name="room", description="Router room description", examples=["vip"])],
    )
    app = Litestar([router])
    parameters = extract_websocket_channels(app)[0].parameters
    assert parameters is not None

    assert parameters["room"].description == "Router room description"
    assert parameters["room"].examples == ["vip"]
    assert parameters["room"].enum == ["lobby", "vip"]
    assert parameters["topic"].default is None
    assert "Path parameter: topic" in (parameters["topic"].description or "")


@pytest.mark.skipif(IS_LITESTAR_V2, reason="v2 fallback module must stay unloaded on Litestar 3")
def test_v2_module_is_not_imported_on_litestar_v3() -> None:
    assert "litestar_asyncapi._v2" not in sys.modules


@pytest.mark.parametrize("has_type_plugins", [False, True])
def test_schema_creator_tolerates_removed_prefer_alias_and_type_plugins(
    monkeypatch: pytest.MonkeyPatch, has_type_plugins: bool
) -> None:
    captured: dict[str, object] = {}

    class StubCreatorWithoutTypePlugins:
        def __init__(
            self,
            *,
            plugins: object,
            schema_registry: object,
            generate_examples: bool = False,
            signature_namespace: object = None,
        ) -> None:
            captured.update(
                plugins=plugins,
                schema_registry=schema_registry,
                generate_examples=generate_examples,
                signature_namespace=signature_namespace,
            )

    class StubCreatorWithTypePlugins(StubCreatorWithoutTypePlugins):
        def __init__(
            self,
            *,
            plugins: object,
            schema_registry: object,
            type_plugins: tuple[object, ...] = (),
            generate_examples: bool = False,
            signature_namespace: object = None,
        ) -> None:
            super().__init__(
                plugins=plugins,
                schema_registry=schema_registry,
                generate_examples=generate_examples,
                signature_namespace=signature_namespace,
            )
            captured["type_plugins"] = type_plugins

    params = {"plugins", "schema_registry", "generate_examples", "signature_namespace"}
    stub_cls: type[object] = StubCreatorWithoutTypePlugins
    if has_type_plugins:
        params.add("type_plugins")
        stub_cls = StubCreatorWithTypePlugins

    monkeypatch.setattr(compat_module, "_SCHEMA_CREATOR_PARAMS", frozenset(params))
    monkeypatch.setattr(compat_module, "_SchemaCreator", stub_cls)
    create_schema_creator(Litestar([]))
    assert "prefer_alias" not in captured
    assert "schema_registry" in captured
    assert ("type_plugins" in captured) is has_type_plugins
    if has_type_plugins:
        assert isinstance(captured["type_plugins"], tuple)


@pytest.mark.skipif(
    "schema_mode" not in compat_module._SCHEMA_CREATOR_PARAMS, reason="Litestar 3 schema_mode decode/encode separation"
)
def test_v3_receive_and_send_use_decode_and_encode_schema_modes() -> None:
    class Event(BaseModel):
        user_name: str = Field(alias="userName")

    @websocket_listener("/events", signature_namespace={"Event": Event})
    async def events(data: Event) -> Event:
        return data

    app = Litestar([events], plugins=[PydanticPlugin(prefer_alias=False)])
    document = AsyncAPIGenerator(app, AsyncAPIConfig()).build_document()
    schemas = document["components"]["schemas"]
    messages = document["channels"]["/events"]["messages"]

    receive_ref = messages["events_receive"]["payload"]["$ref"].split("/")[-1]
    send_ref = messages["events_send"]["payload"]["$ref"].split("/")[-1]
    assert receive_ref != send_ref
    assert "userName" in schemas[receive_ref]["properties"]
    assert "user_name" not in schemas[receive_ref]["properties"]
    assert "user_name" in schemas[send_ref]["properties"]
    assert "userName" not in schemas[send_ref]["properties"]


@pytest.mark.skipif(
    "schema_mode" not in compat_module._SCHEMA_CREATOR_PARAMS, reason="Litestar 3 schema_mode decode/encode separation"
)
def test_v3_send_only_does_not_leak_ghost_input_schema() -> None:
    class OutboundEvent(BaseModel):
        user_name: str = Field(alias="userName")

    @websocket_stream("/events-out", signature_namespace={"OutboundEvent": OutboundEvent})
    async def stream_events() -> AsyncGenerator[OutboundEvent, None]:
        if TYPE_CHECKING:  # pragma: no cover
            yield OutboundEvent(userName="ada")

    app = Litestar([stream_events], plugins=[PydanticPlugin(prefer_alias=False)])
    document = AsyncAPIGenerator(app, AsyncAPIConfig()).build_document()
    schemas = document["components"]["schemas"]
    send_ref = document["channels"]["/events-out"]["messages"]["stream_events_send"]["payload"]["$ref"].split("/")[-1]

    assert list(schemas) == [send_ref]
    assert not any(name.endswith("-Input") for name in schemas)
    assert "user_name" in schemas[send_ref]["properties"]
    assert "userName" not in schemas[send_ref]["properties"]


def test_handler_scoped_signature_namespace_and_type_encoders() -> None:
    class ScopedToken:
        def __init__(self, raw: str) -> None:
            self.raw = raw

    @dataclass
    class ScopedPayload:
        token: str

    @asyncapi_message(action="send", payload="ScopedPayload", examples=[ScopedToken("abc")])
    @websocket("/scoped")
    async def scoped_ws(socket: WebSocket) -> None:
        return None

    router = Router(
        "/api",
        route_handlers=[scoped_ws],
        signature_namespace={"ScopedPayload": ScopedPayload},
        type_encoders={ScopedToken: lambda value: f"tok:{value.raw}"},
    )
    document = AsyncAPIGenerator(Litestar([router]), AsyncAPIConfig()).build_document()
    message = next(iter(document["channels"]["/api/scoped"]["messages"].values()))
    schema_key = message["payload"]["$ref"].split("/")[-1]
    assert document["components"]["schemas"][schema_key]["properties"]["token"]["type"] == "string"
    assert message["examples"] == [{"payload": "tok:abc"}]


@pytest.mark.skipif(
    "schema_mode" not in compat_module._SCHEMA_CREATOR_PARAMS or not hasattr(litestar_pydantic, "PydanticConfig"),
    reason="Litestar 3 handler-scoped PydanticConfig support",
)
def test_v3_handler_scoped_pydantic_config_alters_send_schema() -> None:
    pydantic_config_cls: Any = litestar_pydantic.PydanticConfig

    class ScopedModel(BaseModel):
        user_name: str = Field(alias="userName")

    @websocket_stream("/plain", signature_namespace={"ScopedModel": ScopedModel})
    async def plain_stream() -> AsyncGenerator[ScopedModel, None]:
        if TYPE_CHECKING:  # pragma: no cover
            yield ScopedModel(userName="ada")

    @websocket_stream(
        "/aliased",
        signature_namespace={"ScopedModel": ScopedModel},
        plugin_configs=[pydantic_config_cls(by_alias=True)],
    )
    async def aliased_stream() -> AsyncGenerator[ScopedModel, None]:
        if TYPE_CHECKING:  # pragma: no cover
            yield ScopedModel(userName="ada")

    app = Litestar([plain_stream, aliased_stream], plugins=[PydanticPlugin(prefer_alias=False)])
    document = AsyncAPIGenerator(app, AsyncAPIConfig()).build_document()
    schemas = document["components"]["schemas"]
    plain_ref = document["channels"]["/plain"]["messages"]["plain_stream_send"]["payload"]["$ref"].split("/")[-1]
    aliased_ref = document["channels"]["/aliased"]["messages"]["aliased_stream_send"]["payload"]["$ref"].split("/")[-1]

    assert "user_name" in schemas[plain_ref]["properties"]
    assert "userName" not in schemas[plain_ref]["properties"]
    assert "userName" in schemas[aliased_ref]["properties"]
    assert "user_name" not in schemas[aliased_ref]["properties"]


@pytest.mark.parametrize(
    "sentinel", [Empty, MISSING, msgspec.UNSET, msgspec.NODEFAULT, PydanticUndefined, attrs.NOTHING]
)
def test_is_undefined_default_recognizes_sentinels(sentinel: object) -> None:
    app = Litestar([], plugins=[PydanticPlugin()])
    assert is_undefined_default(sentinel, app) is True


def test_is_undefined_default_never_treats_none_as_undefined(monkeypatch: pytest.MonkeyPatch) -> None:
    app = Litestar([], plugins=[PydanticPlugin()])
    assert is_undefined_default(None, app) is False
    monkeypatch.setitem(sys.modules, "pydantic_core", SimpleNamespace())
    monkeypatch.setitem(sys.modules, "attrs", SimpleNamespace())
    assert is_undefined_default(None, app) is False


@pytest.mark.parametrize(
    ("raw_key", "expected"),
    [
        ("ref", "$ref"),
        ("param_in", "in"),
        ("schema_not", "not"),
        ("schema_if", "if"),
        ("schema_else", "else"),
        ("min_length", "minLength"),
        ("type", "type"),
    ],
)
def test_normalize_openapi_key(raw_key: str, expected: str) -> None:
    assert compat_module._normalize_openapi_key(raw_key) == expected


def test_unwrap_optional_field_handles_single_union_and_plain() -> None:
    optional_str = FieldDefinition.from_annotation(str | None)
    assert unwrap_optional_field(optional_str).annotation is str

    multi_union = FieldDefinition.from_annotation(str | int | None)
    assert unwrap_optional_field(multi_union) is multi_union

    plain_int = FieldDefinition.from_annotation(int)
    assert unwrap_optional_field(plain_int) is plain_int


def test_make_app_ref_and_is_handler_registered() -> None:
    @websocket_listener("/reg")
    async def reg(data: str) -> str:
        return data

    assert is_handler_registered(reg) is False
    app = Litestar([reg])
    registered = next(route.route_handler for route in app.routes if isinstance(route, WebSocketRoute))
    assert is_handler_registered(registered) is True
    assert make_app_ref(app)() is app


def test_create_static_assets_router_passes_expected_flags(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    captured: dict[str, Any] = {}

    def fake_create(path: str, *, directories: list[Path], name: str, **kwargs: Any) -> object:
        captured.update(path=path, directories=directories, name=name, kwargs=kwargs)
        return object()

    monkeypatch.setattr(compat_module, "create_static_files_router", fake_create)
    monkeypatch.setattr(compat_module, "_STATIC_ROUTER_PARAMS", frozenset({"allow_symlinks_outside_directory"}))
    create_static_assets_router("/assets", tmp_path, name="asyncapi:assets")
    assert captured["kwargs"] == {"include_in_schema": False, "allow_symlinks_outside_directory": False}

    monkeypatch.setattr(compat_module, "_STATIC_ROUTER_PARAMS", frozenset({"resolve_symlinks"}))
    create_static_assets_router("/assets", tmp_path, name="asyncapi:assets")
    assert captured["kwargs"] == {"include_in_schema": False}


def test_resolve_schema_node_logs_debug_on_missing_reference(caplog: pytest.LogCaptureFixture) -> None:
    creator = create_schema_creator(Litestar([]))
    with caplog.at_level(logging.DEBUG, logger="litestar_asyncapi._compat"):
        assert compat_module._resolve_schema_node(Reference(ref="#/components/schemas/Missing"), creator) is None
    assert "Missing" in caplog.text
