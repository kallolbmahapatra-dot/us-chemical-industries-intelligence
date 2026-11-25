"""Serves the mock backend over the documented HTTP contract (``/api/v1``), as a pure request -> response function.

Two uses:

* ``tools/mock_api_server.py`` wraps it in a loopback ``http.server``, so the UI can run in ``live`` mode against a
  contract-conformant reference server before the real backend exists;
* tests bridge ``httpx.MockTransport`` to it, which exercises the real ``HttpBackend`` (URL building, query
  encoding, headers, status mapping, validation) against the same handlers without opening a socket.

Everything here follows ``docs/api/cii-api-v1.yaml``. It is a development aid, not part of the product backend.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from urllib.parse import parse_qs, urlsplit

from pydantic import BaseModel, ValidationError

from api_contract.models import ErrorBody, ErrorEnvelope
from api_contract.models.research import QueryStateResponse
from api_contract.routes import BASE_PATH, OPERATIONS, SESSION_HEADER, Operation
from app.api.errors import (
    ApiAdvisoryRequiredError,
    ApiError,
    ApiNotFoundError,
    ApiRateLimitedError,
    ApiSessionExpiredError,
    ApiValidationError,
)

from .backend import MockBackend

Response = tuple[int, dict[str, str], bytes]


def _compile(op: Operation) -> re.Pattern[str]:
    pattern = re.sub(r"\{(\w+)\}", r"(?P<\1>[^/]+)", re.escape(op.path).replace(r"\{", "{").replace(r"\}", "}"))
    return re.compile(f"^{re.escape(BASE_PATH)}{pattern}$")


# Literal paths win over parameterised ones (``/issuers/facets`` before ``/issuers/{cik}``).
_ROUTES = sorted(((op, _compile(op)) for op in OPERATIONS), key=lambda item: len(item[0].path_params))


def _json(status: int, model: BaseModel, extra: Mapping[str, str] | None = None) -> Response:
    headers = {"Content-Type": "application/json", **(extra or {})}
    return status, headers, model.model_dump_json().encode()


def _error(status: int, code: str, message: str, *, retry_after: int | None = None) -> Response:
    body = ErrorEnvelope(error=ErrorBody(code=code, message=message, retryable=status >= 500 or status == 429, retry_after_seconds=retry_after))
    return _json(status, body, {"Retry-After": str(retry_after)} if retry_after is not None else None)


def _status_for(exc: ApiError) -> int:
    if isinstance(exc, ApiRateLimitedError):
        return 429
    if isinstance(exc, ApiAdvisoryRequiredError):
        return 403
    if isinstance(exc, ApiSessionExpiredError):
        return 410
    if isinstance(exc, ApiNotFoundError):
        return 404
    if isinstance(exc, ApiValidationError):
        return exc.status if exc.status in (400, 413, 422) else 422
    return 500


def _query_model(op: Operation, query: dict[str, list[str]]) -> BaseModel | None:
    if op.query is None:
        return None
    fields = op.query.model_fields
    values: dict[str, object] = {}
    for key, items in query.items():
        if key not in fields:
            raise ValueError(f"unknown query parameter: {key}")
        is_list = "list" in str(fields[key].annotation).lower()
        values[key] = items if is_list else items[-1]
    return op.query.model_validate(values)


def handle_request(backend: MockBackend, method: str, target: str, headers: Mapping[str, str], body: bytes) -> Response:
    parts = urlsplit(target)
    for op, regex in _ROUTES:
        match = regex.match(parts.path)
        if match is None:
            continue
        if op.method != method.upper():
            return _error(405, "METHOD_NOT_ALLOWED", "That method is not allowed for this route.")
        try:
            query = _query_model(op, parse_qs(parts.query, keep_blank_values=False))
            request_body = op.body.model_validate_json(body or b"{}") if op.body is not None else None
        except (ValidationError, ValueError):
            return _error(422, "VALIDATION_ERROR", "The request was not valid.")
        session = {k.lower(): v for k, v in headers.items()}.get(SESSION_HEADER.lower())
        try:
            result = backend.execute(op, path_params=match.groupdict(), query=query, body=request_body, session_id=session)
        except ApiError as exc:
            status = _status_for(exc)
            return _error(status, exc.code, exc.message[:300], retry_after=exc.retry_after_seconds)
        status = 200 if isinstance(result, QueryStateResponse) and op.operation_id == "submitResearchQuery" else op.response_status
        return _json(status, result)
    return _error(404, "NOT_FOUND", "No such route.")
