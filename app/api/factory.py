"""Builds the API client for the configured mode. The only place that chooses between mock and live."""

from __future__ import annotations

from app.config import UiSettings

from .backend import Backend
from .client import CiiApiClient
from .http_backend import HttpBackend
from .mock import MockBackend


def build_backend(settings: UiSettings) -> Backend:
    if settings.is_mock:
        return MockBackend()
    return HttpBackend(
        settings.api_base_url,
        timeout_seconds=settings.api_timeout_seconds,
        ca_bundle_path=settings.ca_bundle_path,
    )


def build_client(settings: UiSettings) -> CiiApiClient:
    return CiiApiClient(build_backend(settings), settings)
