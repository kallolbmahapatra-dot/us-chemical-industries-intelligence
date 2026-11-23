"""Object storage port and content-addressing rules (F §3 ``ObjectStore``; ADR-0005; G §8).

No concrete provider adapter is included: the object storage provider decision D-34 (Supabase
Storage via its S3 API in production, local filesystem in development) is still open, so neither
``S3ObjectStore`` nor ``LocalObjectStore`` is implemented in PR #5. Unit tests use the in-memory
fake in ``tests/fakes/objectstore.py``.
"""
