"""Object storage port, content-addressing rules and adapters (F §3; ADR-0005; G §8).

* ``base.py``: the provider-neutral ``ObjectStore`` port and its contract.
* ``keys.py``: content-addressed object keys.
* ``codec.py``: storage codecs (deterministic gzip, identity), bounded decompression and the
  content-address verification shared by the adapters.
* ``s3.py``: ``S3ObjectStore`` for Supabase Storage through its S3-compatible API (ADR-0017 D-07),
  signed with ``sigv4.py`` over CII's hardened httpx transport instead of boto3 (recorded in the
  ``s3.py`` module docstring and flagged for owner review).
* ``local.py``: ``LocalObjectStore`` on a directory tree for development and tests.

ADR-0017 D-07 selects the provider but does not authorize bucket creation, live configuration
changes or uploads: the adapters are exercised offline only, against the in-memory S3 double in
``tests/fakes/s3_http.py`` and a temporary directory. ``tests/fakes/objectstore.py`` remains the
in-memory reference implementation of the port.
"""
