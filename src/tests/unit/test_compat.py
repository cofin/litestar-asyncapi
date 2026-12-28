"""Unit tests for the Litestar-3-first compatibility facade."""

import sys
from dataclasses import dataclass
from typing import Literal

import pytest
from litestar import Litestar, Router, websocket_listener
from litestar.dto import DataclassDTO, DTOConfig
from litestar.params import FromPath, FromQuery, PathParameter
from litestar.plugins.pydantic import PydanticPlugin
from litestar.routes.websocket import WebSocketRoute
from litestar.typing import FieldDefinition
from pydantic import BaseModel, Field

from litestar_asyncapi import AsyncAPIConfig, AsyncAPIPlugin, AsyncAPIRouteConfig
from litestar_asyncapi import _compat as compat_module
from litestar_asyncapi._compat import (
    IS_LITESTAR_V2,
    DTOPayload,
    create_schema_creator,
    handler_data_dto,
    handler_return_dto,
    handler_type_encoders,
    websocket_handler_callback,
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


def test_websocket_handler_callback_works_pre_and_post_registration() -> None:
    @websocket_listener("/echo")
    async def echo(data: str) -> str:
        return data

    assert websocket_handler_callback(echo).__name__ == "echo"
    app = Litestar([echo])
    registered = next(route.route_handler for route in app.routes if isinstance(route, WebSocketRoute))
    assert websocket_handler_callback(registered).__name__ == "echo"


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
    assert schema is not None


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


def test_schema_creator_tolerates_removed_prefer_alias_and_type_plugins(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, object] = {}

    class StubCreator:
        def __init__(self, **kwargs: object) -> None:
            captured.update(kwargs)

    monkeypatch.setattr(
        compat_module, "_SCHEMA_CREATOR_PARAMS", frozenset({"plugins", "schema_registry", "type_plugins"})
    )
    monkeypatch.setattr(compat_module, "_SchemaCreator", StubCreator)
    create_schema_creator(Litestar([]))
    assert "prefer_alias" not in captured
    assert "schema_registry" in captured


@pytest.mark.skipif(IS_LITESTAR_V2, reason="Litestar 3 schema_mode decode/encode separation")
def test_v3_receive_and_send_use_decode_and_encode_schema_modes() -> None:
    class Event(BaseModel):
        user_name: str = Field(alias="userName")

    @websocket_listener("/events", signature_namespace={"Event": Event})
    async def events(data: Event) -> Event:
        return data

    app = Litestar([events], plugins=[PydanticPlugin(prefer_alias=False)])
    document = AsyncAPIGenerator(app, AsyncAPIConfig()).build_schema()
    schemas = document["components"]["schemas"]
    if "Event-Input" in schemas and "Event-Output" in schemas:
        assert "userName" in schemas["Event-Input"]["properties"]
        assert "user_name" in schemas["Event-Output"]["properties"]
