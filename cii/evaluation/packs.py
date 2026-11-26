"""Evidence packs frozen under the retrieval freeze (L §1, §3.2; E §3.11 ``evidence_pack``).

An evidence pack is the exact evidence a prompting-baseline case is synthesized from: the
retrieval result of the case's binding, run with the **frozen** retrieval configuration, plus the
deterministic calculations of financial cases. It is built once and reused across P1, P2 and P3,
so the comparison isolates synthesis (L §3.2).

``build_pack`` (pure) labels the items ``E1 …`` in rank order (calculations after chunks), and
serializes the full ``EvidenceItem`` models into a canonical JSON document. The
``PostgresEvidencePackWriter`` stores that document as an ``evidence_pack`` derived artifact
(content-addressed, through the artifact registry) and inserts the ``evidence_pack`` row as
``cii_eval``. Packs are insert-only (``trg_eval_pack_guard``); writing the same pack twice returns
the existing row. A held-out case needs a retrieval freeze whose ``config_hash`` equals the pack's
``retrieval_config_hash`` and whose ``binding_version`` is the binding's: the writer pre-checks
this and the database guard enforces it (``CIE01`` / ``CIE02``).

``load_pack`` reads a pack back, verifying the artifact's SHA-256 on read.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final
from uuid import UUID

from sqlalchemy import text

from cii.contracts.calc import CalculationResult
from cii.contracts.enums import ArtifactType, ErrorCode, EvaluationFreezeKind, EvidenceKind
from cii.contracts.filing import ProducerProvenance
from cii.contracts.ids import canonical_json
from cii.contracts.retrieval import EvidenceItem, RetrievalResult
from cii.evaluation.errors import EvaluationError
from cii.evaluation.store import eval_transaction, read_freeze
from cii.platform.db import TransactionalDatabase
from cii.registry.artifacts import ArtifactRegistryService

PACK_SCHEMA: Final = "evidence_pack.v1"
PRODUCER_NAME: Final = "cii.evaluation.packs"
PRODUCER_VERSION: Final = "1.0.0"
MAX_PACK_ITEMS: Final = 999  # labels are E1 … E999 (answer_evidence CHECK)


@dataclass(frozen=True, slots=True)
class EvidencePackDraft:
    case_id: str
    binding_id: UUID
    index_id: str
    retrieval_config_hash: str
    items: tuple[dict[str, Any], ...]  # evidence_pack.items: label, kind, ids, rank, scores
    evidence: tuple[EvidenceItem, ...]
    freeze_id: UUID | None

    def content(self) -> bytes:
        """The canonical JSON document stored as the pack artifact (the frozen texts)."""
        document = {
            "schema": PACK_SCHEMA,
            "case_id": self.case_id,
            "binding_id": str(self.binding_id),
            "index_id": self.index_id,
            "retrieval_config_hash": self.retrieval_config_hash,
            "freeze_id": str(self.freeze_id) if self.freeze_id else None,
            "evidence": [item.model_dump(mode="json") for item in self.evidence],
        }
        return canonical_json(document).encode("utf-8")


def build_pack(
    *,
    case_id: str,
    binding_id: UUID,
    retrieval: RetrievalResult,
    retrieval_config_hash: str,
    calculations: Sequence[CalculationResult] = (),
    freeze_id: UUID | None = None,
) -> EvidencePackDraft:
    """Label and serialize the evidence of one case (pure)."""
    ordered = sorted(retrieval.items, key=lambda chunk: chunk.scores.final_rank)
    if len(ordered) + len(calculations) > MAX_PACK_ITEMS:
        raise ValueError("an evidence pack holds at most 999 items")
    evidence: list[EvidenceItem] = []
    items: list[dict[str, Any]] = []
    for position, chunk in enumerate(ordered, start=1):
        label = f"E{position}"
        evidence.append(EvidenceItem(label=label, kind=EvidenceKind.chunk, chunk=chunk))
        items.append(
            {
                "label": label,
                "kind": EvidenceKind.chunk.value,
                "chunk_id": str(chunk.chunk_id),
                "rank": chunk.scores.final_rank,
                "scores": chunk.scores.model_dump(mode="json"),
            }
        )
    for offset, calculation in enumerate(calculations, start=len(ordered) + 1):
        label = f"E{offset}"
        evidence.append(
            EvidenceItem(label=label, kind=EvidenceKind.calculation, calculation=calculation)
        )
        items.append(
            {
                "label": label,
                "kind": EvidenceKind.calculation.value,
                "calc_key": calculation.calc_key,
                "rank": None,
                "scores": None,
            }
        )
    return EvidencePackDraft(
        case_id=case_id,
        binding_id=binding_id,
        index_id=retrieval.index_id,
        retrieval_config_hash=retrieval_config_hash,
        items=tuple(items),
        evidence=tuple(evidence),
        freeze_id=freeze_id,
    )


@dataclass(frozen=True, slots=True)
class LoadedPack:
    pack_id: UUID
    case_id: str
    binding_id: UUID
    index_id: str
    retrieval_config_hash: str
    freeze_id: UUID | None
    evidence: tuple[EvidenceItem, ...]

    @property
    def calculations(self) -> tuple[CalculationResult, ...]:
        return tuple(item.calculation for item in self.evidence if item.calculation is not None)


_INSERT_PACK: Final = text(
    "INSERT INTO cii.evidence_pack (case_id, binding_id, index_id, retrieval_config_hash, items, "
    "pack_artifact_id, freeze_id) VALUES (:case_id, :binding_id, :index_id, "
    ":retrieval_config_hash, CAST(:items AS jsonb), :pack_artifact_id, :freeze_id) "
    "ON CONFLICT (case_id, binding_id, index_id, retrieval_config_hash) DO NOTHING "
    "RETURNING pack_id"
)
_SELECT_PACK_ID: Final = text(
    "SELECT pack_id, pack_artifact_id FROM cii.evidence_pack WHERE case_id = :case_id "
    "AND binding_id = :binding_id AND index_id = :index_id "
    "AND retrieval_config_hash = :retrieval_config_hash"
)


class PostgresEvidencePackWriter:
    """Writes and reads evidence packs as ``cii_eval``.

    ``artifacts`` must be an artifact registry built on the ``cii_eval`` database with writes
    authorized for the evaluation artifacts (the pack is a derived, rebuildable artifact).
    """

    def __init__(self, database: TransactionalDatabase, artifacts: ArtifactRegistryService) -> None:
        self._db = database
        self._artifacts = artifacts

    def _precheck(self, draft: EvidencePackDraft) -> None:
        with eval_transaction(self._db) as connection:
            row = connection.execute(
                text("SELECT is_dev_subset FROM cii.evaluation_case WHERE case_id = :c"),
                {"c": draft.case_id},
            ).first()
            if row is None:
                raise EvaluationError(
                    ErrorCode.EVAL_SELECTION_INVALID, {"failure": "unknown_case"}
                )
            binding = connection.execute(
                text(
                    "SELECT case_id, binding_version FROM cii.evaluation_binding "
                    "WHERE binding_id = :b"
                ),
                {"b": draft.binding_id},
            ).first()
            if binding is None or binding[0] != draft.case_id:
                raise EvaluationError(
                    ErrorCode.EVAL_SELECTION_INVALID, {"failure": "binding_of_another_case"}
                )
            if draft.freeze_id is None:
                if not row[0]:
                    raise EvaluationError(
                        ErrorCode.EVAL_HELDOUT_LOCKED, {"failure": "heldout_pack_without_freeze"}
                    )
                return
            freeze = read_freeze(connection, draft.freeze_id)
        if freeze is None or freeze.freeze_kind is not EvaluationFreezeKind.retrieval:
            raise EvaluationError(ErrorCode.EVAL_FREEZE_MISMATCH, {"failure": "freeze_kind"})
        if freeze.binding_version != binding[1]:
            raise EvaluationError(ErrorCode.EVAL_FREEZE_MISMATCH, {"failure": "binding_version"})
        if freeze.config_hash != draft.retrieval_config_hash:
            raise EvaluationError(
                ErrorCode.EVAL_FREEZE_MISMATCH, {"failure": "retrieval_config_hash"}
            )

    def write(self, draft: EvidencePackDraft) -> UUID:
        """Store the pack (idempotent); return its ``pack_id``."""
        self._precheck(draft)
        artifact = self._artifacts.register_derived(
            draft.content(),
            artifact_type=ArtifactType.evidence_pack,
            derived_from=None,
            producer=ProducerProvenance(
                producer_name=PRODUCER_NAME,
                producer_version=PRODUCER_VERSION,
                producer_config_hash=draft.retrieval_config_hash,
            ),
            mime_type="application/json",
        )
        params = {
            "case_id": draft.case_id,
            "binding_id": draft.binding_id,
            "index_id": draft.index_id,
            "retrieval_config_hash": draft.retrieval_config_hash,
            "items": json.dumps(list(draft.items)),
            "pack_artifact_id": artifact.artifact_id,
            "freeze_id": draft.freeze_id,
        }
        keys = {key: params[key] for key in ("case_id", "binding_id", "index_id", "retrieval_config_hash")}
        with eval_transaction(self._db) as connection:
            inserted = connection.execute(_INSERT_PACK, params).scalar_one_or_none()
            if inserted is not None:
                return UUID(str(inserted))
            existing = connection.execute(_SELECT_PACK_ID, keys).first()
        assert existing is not None
        if existing[1] != artifact.artifact_id:
            # Same case, binding, index and configuration but other evidence: never overwritten.
            raise EvaluationError(ErrorCode.EVAL_IMMUTABLE, {"failure": "pack_content_differs"})
        return UUID(str(existing[0]))

    def load(self, pack_id: UUID) -> LoadedPack:
        with eval_transaction(self._db) as connection:
            row = connection.execute(
                text(
                    "SELECT case_id, binding_id, index_id, retrieval_config_hash, "
                    "pack_artifact_id, freeze_id FROM cii.evidence_pack WHERE pack_id = :p"
                ),
                {"p": pack_id},
            ).first()
        if row is None:
            raise EvaluationError(ErrorCode.EVAL_SELECTION_INVALID, {"failure": "unknown_pack"})
        stream = self._artifacts.open_bytes(row[4], verify=True)
        try:
            document: Mapping[str, Any] = json.loads(stream.read())
        finally:
            stream.close()
        if document.get("schema") != PACK_SCHEMA or document.get("case_id") != row[0]:
            raise EvaluationError(ErrorCode.EVAL_FREEZE_TAMPERED, {"failure": "pack_document"})
        return LoadedPack(
            pack_id=pack_id,
            case_id=row[0],
            binding_id=row[1],
            index_id=row[2],
            retrieval_config_hash=str(row[3]).strip(),
            freeze_id=row[5],
            evidence=tuple(EvidenceItem.model_validate(item) for item in document["evidence"]),
        )


__all__ = [
    "MAX_PACK_ITEMS",
    "PACK_SCHEMA",
    "EvidencePackDraft",
    "LoadedPack",
    "PostgresEvidencePackWriter",
    "build_pack",
]
