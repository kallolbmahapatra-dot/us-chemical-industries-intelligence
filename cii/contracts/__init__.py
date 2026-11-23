"""CII shared kernel: identifiers, enums, contract models and errors (F §4, §6).

Golden rule (F preamble): every identifier, enum and data shape that crosses a module boundary
lives here and nowhere else. This package imports nothing from other CII packages (M §3).

PR #5 scope: only the contracts needed by the integration and persistence foundation are
implemented. The domain models of F §4.2-§4.9 are deliberately not implemented yet.
"""

CONTRACT_VERSION = "2.0.0"  # F §4.1 (package 0.9.3)

__all__ = ["CONTRACT_VERSION"]
