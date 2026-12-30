"""Unit tests for ChannelsPlugin route and broker topic extraction."""

import asyncio
from dataclasses import dataclass
from urllib.parse import unquote

import pytest
from litestar import Litestar, websocket_listener
from litestar.channels import ChannelsPlugin
from litestar.channels.backends.memory import MemoryChannelsBackend
from litestar.exceptions import ImproperlyConfiguredException
from litestar.utils.path import normalize_path

from litestar_asyncapi import AsyncAPIConfig, AsyncAPIPlugin, AsyncAPIRouteConfig, ChannelDefinition, DocsConfig
from litestar_asyncapi._compat import IS_LITESTAR_V2
from litestar_asyncapi.asyncapi.extractors import extract_channels_plugin_channels
from litestar_asyncapi.asyncapi.generator import AsyncAPIGenerator


@dataclass
class Headline:
    title: str


@pytest.mark.parametrize(("root", "topic"), [("ws", "news"), ("/", "/news"), ("/ws/", "news/")])
def test_generated_route_keeps_original_topic_identity(root: str, topic: str) -> None:
    channels = ChannelsPlugin(
        MemoryChannelsBackend(), channels=[topic], ws_handler_base_path=root, create_ws_route_handlers=True
    )
    document = AsyncAPIGenerator(
        Litestar([], plugins=[channels]), AsyncAPIConfig(channel_payloads={topic: int})
    ).build_document()
    key = normalize_path(root.rstrip("/") + "/" + topic)
    assert set(document["channels"]) == {key}
    message = next(iter(document["channels"][key]["messages"].values()))
    assert message["payload"]["type"] == "integer"
    assert message["contentType"] == "application/json"


def test_configured_topics_without_routes_become_topic_channels() -> None:
    plugin = ChannelsPlugin(MemoryChannelsBackend(), channels=["news", "alerts"], create_ws_route_handlers=False)
    app = Litestar(route_handlers=[], plugins=[plugin])
    document = AsyncAPIGenerator(app, AsyncAPIConfig()).build_document()

    assert set(document["channels"]) == {"news", "alerts"}
    assert document["channels"]["news"] == {
        "address": "news",
        "description": "ChannelsPlugin broker topic",
        "messages": {"news_send": {"payload": {}}},
        "x-litestar-source": "channels",
    }
    assert set(document["operations"]) == {"news_send", "alerts_send"}
    assert document["operations"]["news_send"]["action"] == "send"

    hidden = AsyncAPIGenerator(app, AsyncAPIConfig(include_channels_plugin_topics=False)).build_document()
    assert hidden["channels"] == {}


@pytest.mark.parametrize("snapshot", [True, False])
def test_runtime_subscriptions_never_reach_the_document(snapshot: bool) -> None:
    channels = ChannelsPlugin(MemoryChannelsBackend(), channels=["news"], arbitrary_channels_allowed=True)
    config = AsyncAPIConfig(docs=DocsConfig(enabled=False), use_cache=False)
    asyncapi = AsyncAPIPlugin(config)
    app = Litestar(route_handlers=[], plugins=[channels, asyncapi] if snapshot else [channels])

    async def subscribe() -> None:
        async with channels:
            await channels.subscribe("runtime")

    asyncio.run(subscribe())
    document = asyncapi.get_asyncapi_document(app) if snapshot else AsyncAPIGenerator(app, config).build_document()
    assert set(document["channels"]) == ({"news"} if snapshot else set())


def test_arbitrary_channels_without_snapshot_emit_no_topic_channels() -> None:
    arbitrary = ChannelsPlugin(MemoryChannelsBackend(), channels=["news"], arbitrary_channels_allowed=True)
    fixed = ChannelsPlugin(MemoryChannelsBackend(), channels=["alerts"])
    document = AsyncAPIGenerator(Litestar([], plugins=[arbitrary, fixed]), AsyncAPIConfig()).build_document()
    assert set(document["channels"]) == {"alerts"}


def test_topic_keys_colliding_with_other_channels_raise() -> None:
    @websocket_listener("/live")
    async def live(data: str) -> str:
        return data

    app = Litestar([live], plugins=[ChannelsPlugin(MemoryChannelsBackend(), channels=["/live", "news"])])
    with pytest.raises(
        ImproperlyConfiguredException,
        match=r"Conflicting channel '/live': ChannelsPlugin\[0\] topic '/live' and route /live",
    ):
        AsyncAPIGenerator(app, AsyncAPIConfig()).build_document()

    config = AsyncAPIConfig(channels=[ChannelDefinition("news", "news")], include_websocket_routes=False)
    with pytest.raises(
        ImproperlyConfiguredException, match=r"ChannelsPlugin\[0\] topic 'news'.*AsyncAPIConfig.channels\[0\]"
    ):
        AsyncAPIGenerator(app, config).build_document()


def test_topic_shared_by_two_channels_plugins_raises() -> None:
    app = Litestar(
        [],
        plugins=[
            ChannelsPlugin(MemoryChannelsBackend(), channels=["news"]),
            ChannelsPlugin(MemoryChannelsBackend(), channels=["alerts", "news"]),
        ],
    )
    with pytest.raises(
        ImproperlyConfiguredException, match=r"ChannelsPlugin topic 'news'.*ChannelsPlugin\[0\].*ChannelsPlugin\[1\]"
    ):
        AsyncAPIGenerator(app, AsyncAPIConfig()).build_document()


def test_channels_plugin_extractor_returns_empty_without_plugin() -> None:
    assert extract_channels_plugin_channels(Litestar(route_handlers=[], plugins=[])) == []


def test_channels_plugin_extracts_actual_send_only_routes() -> None:
    plugin = ChannelsPlugin(MemoryChannelsBackend(), channels=["news"], create_ws_route_handlers=True)
    channels = extract_channels_plugin_channels(Litestar(route_handlers=[], plugins=[plugin]))
    assert [channel.key for channel in channels] == ["/news"]
    assert [operation.action.value for operation in channels[0].operations] == ["send"]


def test_internal_arbitrary_channels_do_not_create_socket_contracts() -> None:
    plugin = ChannelsPlugin(
        MemoryChannelsBackend(),
        arbitrary_channels_allowed=True,
        create_ws_route_handlers=False,
        ws_handler_base_path="/ws/",
    )
    assert extract_channels_plugin_channels(Litestar(route_handlers=[], plugins=[plugin])) == []


@pytest.mark.parametrize("arbitrary", [False, True])
def test_actual_channels_routes_are_deduplicated_by_native_identity(arbitrary: bool) -> None:
    @websocket_listener("/ws/user")
    async def user(data: str) -> str:
        return data

    plugin = ChannelsPlugin(
        MemoryChannelsBackend(),
        channels=["news"],
        arbitrary_channels_allowed=arbitrary,
        create_ws_route_handlers=True,
        ws_handler_base_path="/ws",
    )
    app = Litestar([user], plugins=[plugin])
    document = AsyncAPIGenerator(app, AsyncAPIConfig()).build_document()
    generated_path = "/ws/{channel_name}" if arbitrary else "/ws/news"
    assert set(document["channels"]) == {"/ws/user", generated_path}
    actions = [
        operation["action"]
        for operation in document["operations"].values()
        if unquote(operation["channel"]["$ref"]) == "#/channels/" + generated_path.replace("/", "~1")
    ]
    assert actions == ["send"]
    message = next(iter(document["channels"][generated_path]["messages"].values()))
    assert message["payload"] == {}
    assert message["contentType"] == "text/plain"
    assert message["x-websocket-mode"] == "text"
    hidden = AsyncAPIGenerator(app, AsyncAPIConfig(include_channels_plugin=False)).build_document()
    assert set(hidden["channels"]) == {"/ws/user"}


def test_channel_payloads_type_generated_routes_and_topic_channels() -> None:
    routes = ChannelsPlugin(
        MemoryChannelsBackend(), channels=["news"], create_ws_route_handlers=True, ws_handler_base_path="/ws/"
    )
    topics = ChannelsPlugin(MemoryChannelsBackend(), channels=["orders", "alerts"])
    config = AsyncAPIConfig(channel_payloads={"news": Headline, "orders": Headline})
    document = AsyncAPIGenerator(Litestar([], plugins=[routes, topics]), config).build_document()
    headline = {"$ref": "#/components/schemas/Headline"}

    assert document["channels"]["/ws/news"]["messages"] == {
        "ws_news_send": {"payload": headline, "contentType": "application/json", "x-websocket-mode": "text"}
    }
    assert document["channels"]["orders"]["messages"] == {
        "orders_send": {"payload": headline, "contentType": "application/json"}
    }
    assert document["channels"]["alerts"]["messages"] == {"alerts_send": {"payload": {}}}
    assert document["components"]["schemas"]["Headline"]["properties"] == {"title": {"type": "string"}}


@pytest.mark.parametrize("flags", [{}, {"include_channels_plugin": False}, {"include_channels_plugin_topics": False}])
def test_channel_payloads_reject_unknown_topics_whatever_the_flags(flags: dict[str, bool]) -> None:
    config = AsyncAPIConfig(channel_payloads={"missing": Headline}, **flags)
    app = Litestar([], plugins=[ChannelsPlugin(MemoryChannelsBackend(), channels=["news"])])
    with pytest.raises(ImproperlyConfiguredException, match=r"channel_payloads key 'missing' names no configured"):
        AsyncAPIGenerator(app, config).build_document()
    with pytest.raises(ImproperlyConfiguredException, match=r"channel_payloads key 'missing' names no configured"):
        AsyncAPIGenerator(Litestar([]), config).build_document()


def test_arbitrary_channels_declare_payload_topics_and_keep_their_route_untyped() -> None:
    plugin = ChannelsPlugin(
        MemoryChannelsBackend(),
        arbitrary_channels_allowed=True,
        create_ws_route_handlers=True,
        ws_handler_base_path="/ws/",
    )
    config = AsyncAPIConfig(channel_payloads={"prices": Headline})
    document = AsyncAPIGenerator(Litestar([], plugins=[plugin]), config).build_document()

    assert set(document["channels"]) == {"/ws/{channel_name}", "prices"}
    assert next(iter(document["channels"]["/ws/{channel_name}"]["messages"].values()))["payload"] == {}
    assert document["channels"]["prices"]["messages"]["prices_send"]["payload"] == {
        "$ref": "#/components/schemas/Headline"
    }


def test_channel_payloads_use_scalar_content_types_and_omit_empty_bindings() -> None:
    routes = ChannelsPlugin(
        MemoryChannelsBackend(), channels=["chat", "bin"], create_ws_route_handlers=True, ws_handler_base_path="/ws/"
    )
    topics = ChannelsPlugin(MemoryChannelsBackend(), channels=["topic_str", "topic_bytes"])
    config = AsyncAPIConfig(channel_payloads={"chat": str, "bin": bytes, "topic_str": str, "topic_bytes": bytes})
    document = AsyncAPIGenerator(Litestar([], plugins=[routes, topics]), config).build_document()

    assert document["channels"]["/ws/chat"]["messages"]["ws_chat_send"]["contentType"] == "text/plain"
    assert document["channels"]["/ws/bin"]["messages"]["ws_bin_send"]["contentType"] == "application/octet-stream"
    assert document["channels"]["topic_str"]["messages"]["topic_str_send"]["contentType"] == "text/plain"
    assert (
        document["channels"]["topic_bytes"]["messages"]["topic_bytes_send"]["contentType"] == "application/octet-stream"
    )
    assert all("bindings" not in channel for channel in document["channels"].values())


def test_hidden_channels_plugin_routes_stay_routed_without_reappearing_as_topics() -> None:
    plugin = ChannelsPlugin(MemoryChannelsBackend(), channels=["news"], create_ws_route_handlers=True)
    app = Litestar([], plugins=[plugin], opt={"include_in_schema": False})
    assert AsyncAPIGenerator(app, AsyncAPIConfig()).build_document()["channels"] == {}

    if not IS_LITESTAR_V2:
        v3_plugin = ChannelsPlugin(MemoryChannelsBackend(), channels=["news"], create_ws_route_handlers=True)
        v3_app = Litestar(
            [], plugins=[v3_plugin, AsyncAPIPlugin()], plugin_configs=[AsyncAPIRouteConfig(include_in_schema=False)]
        )
        assert AsyncAPIGenerator(v3_app, AsyncAPIConfig()).build_document()["channels"] == {}
