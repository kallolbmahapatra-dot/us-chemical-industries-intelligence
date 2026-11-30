"""Application facades, job handlers and the composition root (F §2.10; M §1).

``cii.app_services`` is the only backend API used by the HTTP layer (``cii.api``), the CLI and an
in-process UI. It orchestrates and authorizes; it contains no domain logic. ``composition`` is the
single place where concrete implementations are chosen and wired.
"""
