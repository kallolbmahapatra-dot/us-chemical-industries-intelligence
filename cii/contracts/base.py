"""Contract base model (F §4.1)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

JsonScalar = str | int | float | bool | None


class ContractModel(BaseModel):
    """Immutable, strict base for every cross-module data shape (F §4.1)."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)


class VerbatimContractModel(ContractModel):
    """``ContractModel`` for shapes that carry hash-checked verbatim text.

    Deliberate deviation from the F §4.1 configuration, limited to its subclasses: strings are
    NOT stripped. Chunk text is quoted verbatim, addressed by character offsets and verified by
    SHA-256 (H §4.2, H §8.2 V5); stripping it on construction would silently break all three.
    """

    model_config = ConfigDict(str_strip_whitespace=False)


__all__ = ["ContractModel", "JsonScalar", "VerbatimContractModel"]
