"""The canonical public API v1 (ADR-0018): ``docs/api/cii-api-v1.yaml`` served over ``cii.app_services``.

``router`` holds the route handlers; ``mapping`` the pure translations from backend views to the
wire models of the shared ``api_contract`` package. The backend's original routes stay available
under ``/api/internal/v1`` while ADR-0018's transition lasts (``cii.api.app``).
"""
