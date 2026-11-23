"""Contract base model (F §4.1)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

JsonScalar = str | int | float | bool | None


class ContractModel(BaseModel):
    """Immutable, strict base for every cross-module data shape (F §4.1)."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)


__all__ = ["ContractModel", "JsonScalar"]
