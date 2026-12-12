from enum import StrEnum
from typing import TYPE_CHECKING, Annotated, Literal

from litestar_asyncapi import asyncapi_message
from litestar_asyncapi.asyncapi.extractors import extract_websocket_channels

if TYPE_CHECKING:
    from litestar import WebSocket


def test_path_parameters_are_converted_to_asyncapi_parameters() -> None:
    from litestar import Litestar, websocket

    @asyncapi_message(action="receive", payload=str)
    @websocket("/ws/{room:int}/{when:date}")
    async def handler(socket: "WebSocket") -> None:
        return None

    app = Litestar(route_handlers=[handler])

    channel = extract_websocket_channels(app)[0]
    assert channel.parameters is not None
    assert set(channel.parameters) == {"room", "when"}

    room_param = channel.parameters["room"]
    assert "int" in room_param.description.lower()

    when_param = channel.parameters["when"]
    assert "date" in when_param.description.lower()


def test_path_parameter_metadata_enum_literal_and_di_filtering() -> None:
    from litestar import Litestar, websocket_listener
    from litestar.di import NamedDependency, Provide
    from litestar.openapi.spec import Example
    from litestar.params import FromPath, PathParameter
    from litestar.routes.websocket import WebSocketRoute
    from litestar.types.internal_types import PathParameterDefinition

    from litestar_asyncapi.asyncapi.extractors.websocket import _path_parameters_to_parameters

    class Region(StrEnum):
        US = "us-east"
        EU = "eu-west"

    @websocket_listener("/ws/{region:str}/{mode:str}/{raw:int}")
    async def handler(
        socket: "WebSocket",
        data: str,
        dep: NamedDependency[str],
        region: Annotated[
            Region,
            PathParameter(description="Target region", examples=[Example(value="us-east"), Example(value="eu-west")]),
        ] = Region.US,
        mode: FromPath[Literal["fast", "safe"]] = "safe",
    ) -> None:
        return None

    app = Litestar([handler], dependencies={"dep": Provide(lambda: "injected", sync_to_thread=False)})
    parameters = extract_websocket_channels(app)[0].parameters
    assert parameters is not None

    region_param = parameters["region"]
    assert region_param.description == "Target region"
    assert region_param.default == "us-east"
    assert region_param.examples == ["us-east", "eu-west"]
    assert region_param.enum == ["us-east", "eu-west"]

    mode_param = parameters["mode"]
    assert mode_param.default == "safe"
    assert mode_param.enum == ["fast", "safe"]
    assert "mode" in mode_param.description.lower()

    raw_param = parameters["raw"]
    assert "raw" in raw_param.description.lower()
    assert raw_param.default is None
    assert raw_param.examples is None

    ws_handler = next(r.route_handler for r in app.routes if isinstance(r, WebSocketRoute))
    filtered = _path_parameters_to_parameters(
        {"dep": PathParameterDefinition(name="dep", full="dep:str", type=str, parser=None)}, handler=ws_handler
    )
    assert "dep" in filtered and "Path parameter: dep" in (filtered["dep"].description or "")
