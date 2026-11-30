"""CII shared kernel: identifiers, enums, contract models and errors (F §4, §6).

Golden rule (F preamble): every identifier, enum and data shape that crosses a module boundary
lives here and nowhere else. This package imports nothing from other CII packages (M §3): only
the standard library, pydantic and itself.

Version 2.2.0 adds ``CalculationTrace.reasons`` / ``CalculationResult.reasons`` (optional)
to 2.1.0. Version 2.1.0 adds, on top of the 2.0.0 integration foundation (base, ids, enums, errors,
model_gateway, storage), every enumeration of conventions §3 and the domain contracts of F
§4.2-§4.9: ``sec_payloads``, ``issuer``, ``filing``, ``availability``, ``facts``, ``calc``,
``documents``, ``retrieval``, ``citations``, ``agent``, ``tools``, ``jobs``, ``payload``,
``indexing``, ``evaluation``, ``app_views``, the leaf ``data_warning``, and the pure helpers
``warning_texts`` and ``sec_links``. Nothing that existed in 2.0.0 changed, so the bump is minor
(F §7).

Import the names from their modules (``from cii.contracts.filing import Filing``); this package
re-exports only ``CONTRACT_VERSION`` so that importing it stays cheap.
"""

CONTRACT_VERSION = "2.2.0"  # F §4.1 / §7: additive over 2.0.0 (package 0.9.3)

__all__ = ["CONTRACT_VERSION"]
