"""The one seam between the UI and the CII backend.

A ``Backend`` executes one documented ``Operation`` and returns the validated response model. Two
implementations exist: ``HttpBackend`` (real) and ``MockBackend`` (synthetic fixtures). Pages never see either —
they use ``CiiApiClient``, which is identical in both modes, so switching mode is a configuration change.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol

from pydantic import BaseModel

from api_contract.routes import Operation


class Backend(Protocol):
    mode: str  # "live" | "mock"

    def execute(
        self,
        op: Operation,
        *,
        path_params: Mapping[str, str] | None = None,
        query: BaseModel | None = None,
        body: BaseModel | None = None,
        session_id: str | None = None,
    ) -> BaseModel:
        """Run ``op`` and return an instance of ``op.response`` (or, for submitResearchQuery, a
        ``QueryStateResponse`` when the backend completed synchronously). Raises ``ApiError`` subclasses only."""
        ...

    def close(self) -> None: ...
