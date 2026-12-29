from dataclasses import replace
from typing import TYPE_CHECKING, Any

from litestar.channels import ChannelsPlugin
from litestar.exceptions import ImproperlyConfiguredException
from litestar.routes.websocket import WebSocketRoute

from litestar_asyncapi._compat import (
    ChannelsPluginTopics,
    channels_plugin_topics,
    generated_channels_mode,
    generated_channels_plugin,
    generated_channels_topic,
    iter_channels_plugins,
    should_include_handler,
)
from litestar_asyncapi.asyncapi.datastructures import (
    DiscoveredChannel,
    DiscoveredOperation,
    DiscoverySource,
    MessageDefinition,
)
from litestar_asyncapi.asyncapi.extractors.websocket import _path_parameters_to_parameters
from litestar_asyncapi.spec import OperationAction, Schema

if TYPE_CHECKING:
    from litestar import Litestar

    from litestar_asyncapi import AsyncAPIConfig

__all__ = ("extract_channels_plugin_channels",)

TOPIC_DESCRIPTION = "ChannelsPlugin broker topic"


def _topic_content_type(payload: Any) -> str:
    if payload is str:
        return "text/plain"
    if payload is bytes:
        return "application/octet-stream"
    return "application/json"


def extract_channels_plugin_channels(
    app: "Litestar", *, config: "AsyncAPIConfig | None" = None
) -> list[DiscoveredChannel]:
    """Describe ChannelsPlugin generated sockets and configured topics as send-only channels.

    Generated routes keep their path as channel key. Configured topics without a generated fixed-topic
    route become topic-only channels keyed by the topic name. Topics come from the snapshot the
    application's ``AsyncAPIPlugin`` takes at init. Without that snapshot, plugins that allow arbitrary
    channels contribute no topic-only channels, since runtime subscriptions share their topic mapping.

    Args:
        app: Litestar application.
        config: Optional AsyncAPI configuration controlling which channels are included.

    Returns:
        A list of discovered channels.

    Raises:
        ImproperlyConfiguredException: If two ChannelsPlugin instances configure the same topic, or a
            ``channel_payloads`` key names no configured topic while no plugin allows arbitrary channels.
    """
    from litestar_asyncapi import AsyncAPIConfig

    config = config or AsyncAPIConfig()
    payloads = dict(config.channel_payloads)
    configured = _declare_payload_topics(_configured_topics(app), payloads)
    if not config.include_channels_plugin:
        return []
    owners: dict[str, int] = {}
    for index, (_, snapshot) in enumerate(configured):
        for topic in snapshot.topics:
            if topic in owners:
                message = f"ChannelsPlugin topic {topic!r} is configured on both ChannelsPlugin[{owners[topic]}] and ChannelsPlugin[{index}]"
                raise ImproperlyConfiguredException(message)
            owners[topic] = index

    discovered: list[DiscoveredChannel] = []
    routed: set[tuple[int, str]] = set()
    for route in app.routes:
        if not isinstance(route, WebSocketRoute):
            continue
        plugin = generated_channels_plugin(route.route_handler, app)
        if plugin is None:
            continue
        index = next(i for i, item in enumerate(configured) if item[0] is plugin)
        route_topic = generated_channels_topic(route.route_handler)
        if route_topic is not None:
            routed.add((index, route_topic))
        if not should_include_handler(route.route_handler):
            continue
        mode = generated_channels_mode(route.route_handler, app)
        provenance = f"ChannelsPlugin route {route.path_format} handler {route.route_handler.handler_name}"
        discovered.append(
            DiscoveredChannel(
                route_identity=route,
                key=route.path_format,
                address=route.path_format,
                source=DiscoverySource.CHANNELS_PLUGIN,
                provenance=provenance,
                parameters=_path_parameters_to_parameters(route.path_parameters, handler=route.route_handler) or None,
                bindings=None,
                operations=[
                    DiscoveredOperation(
                        action=OperationAction.SEND,
                        provenance=provenance,
                        route_handler=route.route_handler,
                        messages=[
                            MessageDefinition(
                                payload=payloads[route_topic],
                                content_type=_topic_content_type(payloads[route_topic]),
                                extensions={"x-websocket-mode": mode},
                            )
                            if route_topic in payloads
                            else MessageDefinition(
                                payload=Schema(),
                                content_type="text/plain" if mode == "text" else "application/octet-stream",
                                extensions={"x-websocket-mode": mode},
                            )
                        ],
                    )
                ],
            )
        )

    if config.include_channels_plugin_topics:
        discovered.extend(
            _topic_channel(topic, payloads, provenance=f"ChannelsPlugin[{index}] topic {topic!r}")
            for index, (_, snapshot) in enumerate(configured)
            for topic in snapshot.topics
            if (index, topic) not in routed
        )
    return discovered


def _configured_topics(app: "Litestar") -> list[tuple[ChannelsPlugin, ChannelsPluginTopics]]:
    """Pair every application ChannelsPlugin with its init-time topic snapshot, in plugin order.

    Returns:
        The plugins and their configured topics.
    """
    from litestar_asyncapi.plugins.core import AsyncAPIPlugin

    owner: AsyncAPIPlugin | None
    try:
        owner = app.plugins.get(AsyncAPIPlugin)
    except KeyError:
        owner = next((plugin for plugin in app.plugins.init if isinstance(plugin, AsyncAPIPlugin)), None)
    snapshots = owner._channels_topics if owner is not None else ()
    configured = []
    for plugin in iter_channels_plugins(app):
        snapshot = next((item for source, item in snapshots if source is plugin), None)
        configured.append((plugin, snapshot or channels_plugin_topics(plugin)))
    return configured


def _declare_payload_topics(
    configured: list[tuple[ChannelsPlugin, ChannelsPluginTopics]], payloads: dict[str, Any]
) -> list[tuple[ChannelsPlugin, ChannelsPluginTopics]]:
    """Validate ``channel_payloads`` keys and add unlisted keys to the first arbitrary-channel plugin.

    Returns:
        The configured plugins, with declared topics appended to the arbitrary-channel plugin.

    Raises:
        ImproperlyConfiguredException: If a key names no configured topic and no plugin allows arbitrary channels.
    """
    known = {topic for _, snapshot in configured for topic in snapshot.topics}
    declared = tuple(key for key in payloads if key not in known)
    if not declared:
        return configured
    arbitrary = next((index for index, (_, item) in enumerate(configured) if item.arbitrary_channels_allowed), None)
    if arbitrary is None:
        message = (
            f"AsyncAPIConfig.channel_payloads key {declared[0]!r} names no configured ChannelsPlugin topic; "
            "add it to a ChannelsPlugin's channels or allow arbitrary channels"
        )
        raise ImproperlyConfiguredException(message)
    plugin, snapshot = configured[arbitrary]
    configured = list(configured)
    configured[arbitrary] = (plugin, replace(snapshot, topics=(*snapshot.topics, *declared)))
    return configured


def _topic_channel(topic: str, payloads: dict[str, Any], *, provenance: str) -> DiscoveredChannel:
    """Describe a configured topic without a generated route as a broker channel keyed by its name.

    Returns:
        A topic-only channel with one ``send`` operation.
    """
    return DiscoveredChannel(
        route_identity=None,
        key=topic,
        address=topic,
        description=TOPIC_DESCRIPTION,
        source=DiscoverySource.CHANNELS_PLUGIN,
        provenance=provenance,
        bindings=None,
        operations=[
            DiscoveredOperation(
                action=OperationAction.SEND,
                provenance=provenance,
                messages=[
                    MessageDefinition(payload=payloads[topic], content_type=_topic_content_type(payloads[topic]))
                    if topic in payloads
                    else MessageDefinition(payload=Schema())
                ],
            )
        ],
    )
