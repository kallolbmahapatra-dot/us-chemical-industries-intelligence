"""HTTP API layer (FastAPI) over ``cii.app_services``.

The sealed architecture (F §2.10) defines ``cii.app_services`` as the only API of the backend and
lets the Streamlit UI call it in process. The backend phase adds this versioned HTTP layer on top
of the same facades so that a separately deployed UI can use the backend too. It contains no
domain logic: request validation, the public-access controls of ADR-0017 D-01 (visitor advisory
and explicit data-handling acceptance, rate limits, request-size limits, abuse controls), the
error envelope and response serialization only. It imports ``cii.app_services`` and the shared
modules, nothing else (``tests/unit/test_architecture.py``).
"""

API_VERSION = "v1"
API_PREFIX = f"/api/{API_VERSION}"

__all__ = ["API_PREFIX", "API_VERSION"]
