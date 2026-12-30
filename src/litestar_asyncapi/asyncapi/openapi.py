"""Conversion of the application's Litestar OpenAPI configuration into AsyncAPI objects.

This module is the single place that reads ``app.openapi_config``. It reads the configuration when a
document is built, after auth backends have registered their components, and never mutates it or
asks Litestar to build the OpenAPI schema.
"""

import warnings
from typing import TYPE_CHECKING, Any, Final
from urllib.parse import urlsplit

from litestar.openapi.spec import Contact as OpenAPIContact
from litestar.openapi.spec import ExternalDocumentation as OpenAPIExternalDocumentation
from litestar.openapi.spec import License as OpenAPILicense
from litestar.openapi.spec import OAuthFlow, OAuthFlows
from litestar.openapi.spec import SecurityScheme as OpenAPISecurityScheme

from litestar_asyncapi.spec import (
    Contact,
    ExternalDocumentation,
    Info,
    License,
    SecurityScheme,
    SecuritySchemeType,
    Server,
    ServerVariable,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

    from litestar.openapi import OpenAPIConfig

    from litestar_asyncapi.config import AsyncAPIConfig

__all__ = (
    "OPENAPI_SERVERS_SOURCE",
    "OPENAPI_SOURCE",
    "inherited_info",
    "inherited_security_schemes",
    "inherited_servers",
)

OPENAPI_SOURCE: Final[str] = "OpenAPIConfig.components (inherited)"
"""Source named in errors about inherited components."""
OPENAPI_SERVERS_SOURCE: Final[str] = "OpenAPIConfig.servers (inherited)"
"""Source named in errors about inherited servers."""
WEBSOCKET_PROTOCOLS: Final[dict[str, str]] = {"http": "ws", "https": "wss"}

DEFAULT_TITLE: Final[str] = "AsyncAPI"
DEFAULT_VERSION: Final[str] = "1.0.0"

_OAUTH_FLOW_SPECS: Final[tuple[tuple[str, str, tuple[str, ...]], ...]] = (
    ("implicit", "implicit", ("authorizationUrl",)),
    ("password", "password", ("tokenUrl",)),
    ("client_credentials", "clientCredentials", ("tokenUrl",)),
    ("authorization_code", "authorizationCode", ("authorizationUrl", "tokenUrl")),
)


def inherited_info(config: "AsyncAPIConfig", openapi: "OpenAPIConfig | None") -> Info:
    """Return document metadata, filling unset fields from the OpenAPI config.

    Explicit ``AsyncAPIConfig`` values win. OpenAPI tags, ``summary`` and ``License.identifier`` have no
    AsyncAPI ``Info`` equivalent and are not carried over.

    Args:
        config: The AsyncAPI configuration.
        openapi: The application's OpenAPI configuration, or ``None`` when absent or not inherited.

    Returns:
        The document ``Info`` object.
    """
    inherited = (
        Info(
            title=openapi.title or DEFAULT_TITLE,
            version=openapi.version or DEFAULT_VERSION,
            description=openapi.description,
            terms_of_service=openapi.terms_of_service,
            contact=_contact(openapi.contact),
            license=_license(openapi.license),
            external_docs=_external_docs(openapi.external_docs),
        )
        if openapi is not None and config.inherit_openapi
        else Info(title=DEFAULT_TITLE, version=DEFAULT_VERSION)
    )
    return Info(
        title=config.title if config.title is not None else inherited.title,
        version=config.version if config.version is not None else inherited.version,
        description=config.description if config.description is not None else inherited.description,
        terms_of_service=(
            config.terms_of_service if config.terms_of_service is not None else inherited.terms_of_service
        ),
        contact=config.contact if config.contact is not None else inherited.contact,
        license=config.license if config.license is not None else inherited.license,
        external_docs=config.external_docs if config.external_docs is not None else inherited.external_docs,
    )


def _contact(value: OpenAPIContact | None) -> Contact | None:
    return Contact(name=value.name, url=value.url, email=value.email) if value is not None else None


def _license(value: OpenAPILicense | None) -> License | None:
    return License(name=value.name, url=value.url) if value is not None else None


def _external_docs(value: OpenAPIExternalDocumentation | None) -> ExternalDocumentation | None:
    return ExternalDocumentation(url=value.url, description=value.description) if value is not None else None


def inherited_security_schemes(
    openapi: "OpenAPIConfig | None", *, plugins: "Sequence[Any]" = ()
) -> dict[str, SecurityScheme]:
    """Return the OpenAPI security scheme definitions converted to AsyncAPI.

    Reads schemes from ``openapi.components`` (a single ``Components`` or list merged in order) and
    from any ``OpenAPIDocumentPlugin`` instances providing ``get_openapi_components()`` without
    mutating the config or invoking Litestar's OpenAPI generator. Security requirements are not
    converted. A scheme or OAuth flow that AsyncAPI cannot express is skipped with a ``UserWarning``:

    - ``http`` keeps its scheme in lowercase; bearer schemes keep ``bearerFormat`` and drop ``name``.
    - ``apiKey`` in a header, query or cookie becomes ``httpApiKey``.
    - ``oauth2`` keeps flows whose URLs are absolute, with ``availableScopes`` always present.
    - ``openIdConnect`` is kept and ``mutualTLS`` becomes ``X509``.

    Args:
        openapi: The application's OpenAPI configuration, or ``None``.
        plugins: Optional ``OpenAPIDocumentPlugin`` instances registered on the application.

    Returns:
        Converted schemes keyed by their OpenAPI name.
    """
    if openapi is None:
        return {}
    components: list[Any] = []
    if openapi.components is not None:
        components.extend(openapi.components if isinstance(openapi.components, list) else [openapi.components])
    for plugin in plugins:
        getter = getattr(plugin, "get_openapi_components", None)
        if callable(getter) and (contributed := getter()) is not None:
            components.extend(contributed if isinstance(contributed, list) else [contributed])
    schemes: dict[str, Any] = {}
    for component in components:
        if component is not None:
            schemes.update(component.security_schemes or {})
    converted = {name: _security_scheme(name, scheme) for name, scheme in schemes.items()}
    return {name: scheme for name, scheme in converted.items() if scheme is not None}


def _security_scheme(name: str, scheme: object) -> SecurityScheme | None:
    if isinstance(scheme, OpenAPISecurityScheme):
        fields, warned = _security_scheme_fields(name, scheme)
        if fields is not None:
            return SecurityScheme(description=scheme.description, **fields)
        if warned:
            return None
    warnings.warn(f"Skipping OpenAPI security scheme {name!r}: AsyncAPI cannot express it", UserWarning, stacklevel=2)
    return None


def _security_scheme_fields(name: str, scheme: OpenAPISecurityScheme) -> tuple[dict[str, Any] | None, bool]:
    fields: dict[str, Any] | None = None
    warned = False
    if scheme.type == "http" and scheme.scheme:
        http_scheme = scheme.scheme.lower()
        fields = {"type": SecuritySchemeType.HTTP, "scheme": http_scheme}
        if http_scheme == "bearer":
            fields["bearer_format"] = scheme.bearer_format
    elif scheme.type == "apiKey" and scheme.name and scheme.security_scheme_in in {"header", "query", "cookie"}:
        fields = {"type": SecuritySchemeType.HTTP_API_KEY, "name": scheme.name, "in_": scheme.security_scheme_in}
    elif scheme.type == "openIdConnect" and scheme.open_id_connect_url:
        fields = {"type": SecuritySchemeType.OPEN_ID_CONNECT, "open_id_connect_url": scheme.open_id_connect_url}
    elif scheme.type == "mutualTLS":
        fields = {"type": SecuritySchemeType.X509}
    elif scheme.type == "oauth2" and scheme.flows is not None:
        flows, warned = _oauth_flows(name, scheme.flows)
        fields = {"type": SecuritySchemeType.OAUTH2, "flows": flows} if flows else None
    return fields, warned


def _oauth_flows(name: str, flows: OAuthFlows) -> tuple[dict[str, Any], bool]:
    converted: dict[str, Any] = {}
    warned = False
    for attribute, key, required_urls in _OAUTH_FLOW_SPECS:
        flow: OAuthFlow | None = getattr(flows, attribute)
        if flow is None:
            continue
        urls = {"authorizationUrl": flow.authorization_url, "tokenUrl": flow.token_url, "refreshUrl": flow.refresh_url}
        missing = [field for field in required_urls if not urls[field]]
        if missing:
            warnings.warn(
                f"Skipping OpenAPI security scheme {name!r} OAuth flow {attribute!r}: "
                f"missing required {', '.join(missing)}",
                UserWarning,
                stacklevel=2,
            )
            warned = True
            continue
        if any(url is not None and not _is_absolute(url) for url in urls.values()):
            warnings.warn(
                f"Skipping OpenAPI security scheme {name!r} OAuth flow {attribute!r}: AsyncAPI requires absolute URLs, "
                "not relative ones",
                UserWarning,
                stacklevel=2,
            )
            warned = True
            continue
        converted[key] = {
            **{field: url for field, url in urls.items() if url is not None},
            "availableScopes": dict(flow.scopes or {}),
        }
    return converted, warned


def _is_absolute(url: str) -> bool:
    parts = urlsplit(url)
    return bool(parts.scheme and parts.netloc)


def inherited_servers(openapi: "OpenAPIConfig | None") -> dict[str, Server]:
    """Return WebSocket servers derived from absolute OpenAPI server URLs.

    ``http`` URLs become ``ws`` servers and ``https`` URLs ``wss`` servers, keeping the host, path,
    description and variables. Relative URLs and other schemes are skipped, so no host is invented.

    Args:
        openapi: The application's OpenAPI configuration, or ``None``.

    Returns:
        Servers named ``openapi``, ``openapi_2``, … in OpenAPI order.
    """
    servers: dict[str, Server] = {}
    for server in openapi.servers if openapi is not None else []:
        parts = urlsplit(server.url)
        protocol = WEBSOCKET_PROTOCOLS.get(parts.scheme)
        if protocol is None or not parts.netloc:
            continue
        name = "openapi" if not servers else f"openapi_{len(servers) + 1}"
        servers[name] = Server(
            host=parts.netloc,
            protocol=protocol,
            pathname=parts.path or None,
            description=server.description,
            variables={
                key: ServerVariable(default=variable.default, enum=variable.enum, description=variable.description)
                for key, variable in server.variables.items()
            }
            if server.variables
            else None,
        )
    return servers
