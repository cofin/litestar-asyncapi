"""Sphinx configuration for Litestar AsyncAPI.

Section auto-labels stay capped at ``autosectionlabel_maxdepth = 2`` (page titles
and top-level sections) so repeated changelog subsection headings such as ``Added``
and ``Changed`` never collide under ``sphinx-build -W``, and ``linkcheck_ignore``
skips local example URLs, Shield status badges, and self-hosted GitHub Pages links.
"""

from importlib import metadata
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sphinx.application import Sphinx

project = "Litestar AsyncAPI"
author = "Cody Fincher"
copyright = "2026, Litestar Organization"
version = metadata.version("litestar-asyncapi")
release = version

extensions = [
    "sphinx.ext.autodoc",
    "sphinx.ext.autosectionlabel",
    "sphinx.ext.githubpages",
    "sphinx.ext.napoleon",
    "sphinx.ext.viewcode",
    "sphinx_copybutton",
    "sphinx_design",
]

autoclass_content = "class"
autodoc_default_options = {"members": True, "show-inheritance": True, "special-members": "__init__"}
autodoc_member_order = "bysource"
autodoc_preserve_defaults = True
autodoc_typehints_format = "short"
autosectionlabel_prefix_document = True
autosectionlabel_maxdepth = 2
copybutton_prompt_text = "$ "
napoleon_google_docstring = True
napoleon_numpy_docstring = False
napoleon_use_ivar = True
python_display_short_literal_types = True
python_maximum_signature_line_length = 68
python_use_unqualified_type_names = True
viewcode_follow_imported_members = False

exclude_patterns = ["_build", "_generated", "examples", "Thumbs.db", ".DS_Store"]
linkcheck_ignore = [
    r"^https://discord\.gg/",
    r"^https://img\.shields\.io/",
    r"^https://cofin\.github\.io/litestar-asyncapi/",
    r"^http://localhost(?::\d+)?(?:/.*)?$",
    r"^ws://localhost(?::\d+)?(?:/.*)?$",
]

pygments_style = "default"
html_theme = "shibuya"
html_title = "Litestar AsyncAPI"
html_short_title = "AsyncAPI"
html_static_path = ["_static"]
html_css_files = ["custom.css", "syntax-highlighting.css"]
html_favicon = "_static/favicon.svg"
html_show_sourcelink = True
html_copy_source = True

html_context = {"source_type": "github", "source_user": "cofin", "source_repo": "litestar-asyncapi", "version": release}

html_theme_options = {
    "accent_color": "amber",
    "dark_logo": "_static/logo.svg",
    "discord_url": "https://discord.gg/litestar",
    "github_url": "https://github.com/cofin/litestar-asyncapi",
    "globaltoc_expand_depth": 1,
    "light_logo": "_static/logo.svg",
    "navigation_with_keys": True,
    "og_image_url": "https://raw.githubusercontent.com/litestar-org/branding/main/assets/projects/litestar-asyncapi/banners/banner-inline-dark.png",
    "nav_links": [
        {
            "title": "Learn",
            "children": [
                {
                    "title": "Getting Started",
                    "url": "getting-started",
                    "summary": "Install Litestar AsyncAPI and document your first WebSocket handler.",
                },
                {
                    "title": "Concepts & Lifecycle",
                    "url": "concepts",
                    "summary": "Directions, channels, discovery sources, and document caching.",
                },
                {
                    "title": "WebSocket & SSE Handlers",
                    "url": "websocket-handlers",
                    "summary": "Listeners, streams, raw sockets, and Server-Sent Event routes.",
                },
                {
                    "title": "Decorators & Contracts",
                    "url": "decorators",
                    "summary": "Explicit operations, message choices, replies, and route-free channels.",
                },
                {
                    "title": "Schema Generation",
                    "url": "schema-generation",
                    "summary": "Native schema generation, Draft07 tuples, examples, and custom plugins.",
                },
                {
                    "title": "Exporting Documents",
                    "url": "export",
                    "summary": "Write canonical JSON or YAML AsyncAPI files from the CLI or Python.",
                },
                {
                    "title": "Runnable Examples",
                    "url": "examples",
                    "summary": "Run and inspect every tested example application in the repository.",
                },
            ],
        },
        {
            "title": "Integrations",
            "children": [
                {
                    "title": "ChannelsPlugin",
                    "url": "channels-plugin",
                    "summary": "Document generated subscriber routes, topic payloads, and broker topics.",
                },
                {
                    "title": "Documentation UI & Console",
                    "url": "documentation-ui",
                    "summary": "Configure React, Scalar, custom renderers, and the WebSocket console.",
                },
                {
                    "title": "Security, Servers & Mounting",
                    "url": "security-and-servers",
                    "summary": "OpenAPI inheritance, server definitions, traits, and guarded mounts.",
                },
            ],
        },
        {
            "title": "Reference",
            "children": [
                {
                    "title": "API Reference",
                    "url": "reference",
                    "summary": "Plugin, configuration, contracts, generator, extractors, and renderers.",
                },
                {
                    "title": "Specification Models",
                    "url": "spec-reference",
                    "summary": "AsyncAPI 3.0 and 3.1 dataclasses, security schemes, and bindings.",
                },
                {
                    "title": "CLI Reference",
                    "url": "cli",
                    "summary": "Export commands and options registered on the Litestar CLI.",
                },
            ],
        },
        {
            "title": "Project",
            "children": [
                {
                    "title": "Migration Guide",
                    "url": "migration",
                    "summary": "Upgrade cleanly from legacy imports, flat config paths, and AsyncAPI defaults.",
                },
                {
                    "title": "Changelog",
                    "url": "changelog",
                    "summary": "Review released features, breaking changes, and fixes.",
                },
                {
                    "title": "Contributing",
                    "url": "contributing",
                    "summary": "Follow the local Python and frontend verification workflow.",
                },
                {
                    "title": "Litestar Organization",
                    "url": "https://litestar.dev/about/organization",
                    "summary": "Learn about the Litestar ecosystem and maintainers.",
                },
            ],
        },
    ],
}

__all__ = ("setup",)


def setup(app: "Sphinx") -> dict[str, bool]:
    """Initialize Shibuya's Sphinx extension."""
    app.setup_extension("shibuya")
    return {"parallel_read_safe": True, "parallel_write_safe": True}
