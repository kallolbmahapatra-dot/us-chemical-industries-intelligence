"""Platform adapters and ports (F §1 ``cii.platform``, F §3).

Platform code contains no domain logic. Every adapter translates library exceptions into
``cii.contracts.errors`` subclasses and never lets credentials, headers or response bodies leak
into errors or logs.
"""
