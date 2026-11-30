"""The canonical public CII API v1 contract (ADR-0018), shared by the UI and the backend.

* ``api_contract.models`` — the wire models (pydantic): the source of every schema in
  ``docs/api/cii-api-v1.yaml``.
* ``api_contract.routes`` — the route table: operation ids, methods, paths, request and response models.
* ``api_contract.openapi`` — renders the route table and models into the OpenAPI 3.1 document.

This package is neutral ground. It imports only pydantic and the standard library: never ``app``
(the Streamlit UI) and never ``cii`` (the backend). The UI's typed client and mock backend and the
backend's public router (``cii.api.public_v1``) both import it, so the client and the server
serialize the same models and the generated document cannot drift from either
(``tests/unit/test_api_contract_package.py``).
"""
