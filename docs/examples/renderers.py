# /// script
# requires-python = ">=3.11"
# dependencies = ["litestar[standard]", "litestar-asyncapi"]
# [tool.uv.sources]
# litestar-asyncapi = { path = "../.." }
# ///
"""Configure native renderers explicitly for AsyncAPI paths and media types."""

from typing import TYPE_CHECKING, cast

from litestar import Litestar

from litestar_asyncapi import AsyncAPIConfig, AsyncAPIPlugin, DocsConfig
from litestar_asyncapi.plugins import AsyncAPIUIRenderPlugin, JsonRenderPlugin, YamlRenderPlugin

if TYPE_CHECKING:
    from litestar.enums import MediaType

__all__ = ("app",)

app = Litestar(
    plugins=[
        AsyncAPIPlugin(
            AsyncAPIConfig(
                docs=DocsConfig(
                    path="/events",
                    interactive=True,
                    render_plugins=[
                        AsyncAPIUIRenderPlugin(renderer="scalar"),
                        JsonRenderPlugin(
                            path="/contract.json", media_type=cast("MediaType", "application/vnd.asyncapi+json")
                        ),
                        YamlRenderPlugin(
                            path="/contract.yaml", media_type=cast("MediaType", "application/vnd.asyncapi+yaml")
                        ),
                    ],
                )
            )
        )
    ]
)
