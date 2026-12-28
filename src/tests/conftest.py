"""Shared pytest configuration and dual-version Litestar test helpers."""

import logging
from collections.abc import Callable, Generator
from typing import Any

import pytest
from litestar import di as litestar_di

from litestar_asyncapi import docs as docs_module

_LoggingConfig: Any
try:
    from litestar.logging.config import LoggingConfig as _LoggingConfig
except ImportError:
    _LoggingConfig = None

__all__ = ("anyio_backend", "disable_litestar_logging", "provide", "reset_manifest_cache")


def pytest_configure(config: pytest.Config) -> None:
    """Disable Litestar's default QueueListener logging before test collection."""
    if _LoggingConfig is None:
        return
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(_LoggingConfig, "configure", lambda _self: logging.getLogger)
    config.add_cleanup(monkeypatch.undo)


@pytest.fixture(autouse=True)
def disable_litestar_logging(monkeypatch: pytest.MonkeyPatch) -> None:
    """Prevent Litestar from installing root logging handlers or QueueListener threads per test."""
    if _LoggingConfig is not None:
        monkeypatch.setattr(_LoggingConfig, "configure", lambda _self: logging.getLogger)


@pytest.fixture(scope="session")
def anyio_backend() -> str:
    """Pin the session AnyIO backend to asyncio."""
    return "asyncio"


@pytest.fixture
def reset_manifest_cache() -> Generator[None, None, None]:
    """Clear the cached documentation asset manifest before and after a test."""
    docs_module._read_manifest.cache_clear()
    yield
    docs_module._read_manifest.cache_clear()


def provide(
    key: str, dependency: Callable[..., Any], *, use_cache: bool = False, sync_to_thread: bool | None = None
) -> Any:
    """Build a Litestar 3 ``Provider`` or Litestar 2 ``Provide`` without deprecation warnings."""
    provider_cls = getattr(litestar_di, "Provider", None)
    if provider_cls is not None:
        return provider_cls(dependency, key=key, scope="app" if use_cache else "handler", sync_to_thread=sync_to_thread)
    return litestar_di.Provide(dependency, use_cache=use_cache, sync_to_thread=sync_to_thread)
