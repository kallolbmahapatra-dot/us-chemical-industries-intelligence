"""Shared kernel: identifiers, enumerations and cross-module data shapes (F §4).

UI-01 implements the subset the research workspace needs, with field names and types copied from
`architecture-design/v0.9.3/F_MODULES_AND_CONTRACTS.md` §4. Types referenced by F but not defined there live
in `cii.contracts.app_views` and `cii.contracts.answers` and are marked PROVISIONAL.
"""

from typing import Final

# Package 0.9.3 contract version (F §4.1).
CONTRACT_VERSION: Final = "2.0.0"
