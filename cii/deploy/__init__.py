"""Production hosting support: start-up checks, process supervision, health probes and validation.

Nothing in this package contacts a provider by itself. ``validate`` does so only when an operator
runs it, and every request it makes is read-only unless the operator passes an explicit
quota flag. See ``docs/deployment/``.
"""
