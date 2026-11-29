"""Dense-unit planner (D06 configuration selected by the offline benchmark of 2026-11-30 under ADR-0019 §2:
budget 480, planner v2, serializer v1; ADR-0017 D-02, AMB-08 §5).

Dense units are the embedding inputs derived from canonical chunks. Canonical chunks stay the
citation and evaluation units; this module never truncates and never returns a partial plan.

Owner-approved defaults implemented (D-02 items 1-5 and 7):

1/2. Token lengths are measured offline with the injected ``TokenCounter`` (the pinned
     BAAI/bge-small-en-v1.5 tokenizer in production, ``cii.platform.models.tokenizer``). The
     budget is injected and has NO default: without one every plan is ``unprocessable`` with
     ``token_budget_not_approved``; without a counter, ``tokenizer_unavailable``. A budget at or
     above the documented 512-token service limit is rejected at construction.
3.   If the chunk's complete serialized input fits, the plan has exactly one unit spanning the
     whole chunk (its input is the chunk's ``embed_text``). Otherwise the chunk is split at
     paragraph boundaries, then sentence boundaries, deterministically and without overlap.
4.   A table that does not fit is split by row groups; every unit that starts after the table's
     header rows repeats them. A row that cannot fit with its header -> ``over_limit_table_row``.
7.   A paragraph without a sentence boundary, or a sentence, that cannot fit ->
     ``over_limit_no_safe_split``. In both cases the WHOLE plan is ``unprocessable``.
5.   Identity is deterministic: ``dense_unit_id_for(chunk_id, planner_version, ordinal)``;
     ``input_sha256`` is the SHA-256 of the exact serialized input; spans are contiguous
     half-open offsets into the chunk text covering ``[0, len(text))``.

Reason precedence: ``token_budget_not_approved``, ``tokenizer_unavailable``, ``empty_input``,
then the over-limit reasons. ``planner_version`` is an identity domain: changing the budget,
tokenizer or serializer requires a new planner version (the plan records all three).

Serializer ``dense_serializer_v1`` (deterministic; documented for the D06 gate):

    input(span) = C + H(span) + strip(text[span_start:span_end])

* ``C`` is the chunk's context prefix, verbatim: ``embed_text`` minus the trailing chunk text.
  For C1 it is empty; for C2/C3 it is the compact one-line contextual header (H §2.1) plus
  ``"\\n\\n"``, followed by the table header rows and ``"\\n"`` when the canonical chunk is itself
  a table continuation. ``embed_text`` must end with ``text``.
* ``H(span)`` is empty unless the span starts inside a table run of the chunk text (a paragraph
  whose lines are all pipe rows ``| ... |``) at or after the run's first data row and ``C`` does
  not already carry that run's header; then it is the run's header rows joined by ``"\\n"``
  plus ``"\\n"``. Header rows are the leading rows without an amount-like cell (at most three,
  at least one data row left); a table without any amount-like cell has no header rows here
  (``cii.ingestion.html_normalizer.detect_header_rows`` without cell markup).
* ``strip`` removes the whitespace separators that the contiguous span carries at its end.

The whole-chunk unit therefore has ``input = C + text = embed_text``.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from cii.contracts.documents import Chunk, ChunkText, DenseUnit, DenseUnitPlan
from cii.contracts.enums import DenseUnitReason, ErrorCode
from cii.contracts.errors import IndexingError
from cii.contracts.ids import dense_unit_id_for, sha256_hex
from cii.ingestion.api import ChunkTextReader
from cii.ingestion.chunking.splitting import Span, pieces, trim
from cii.ingestion.errors import storage_error
from cii.ingestion.html_normalizer import detect_header_rows
from cii.ingestion.models import DenseUnitPlanRecord, DenseUnitRecord
from cii.ingestion.repo import DenseUnitRepository
from cii.platform.models.tokenizer import SERVICE_MAX_MODEL_TOKENS, TokenCounter

# v2 (2026-11-28): over-long sentences and table rows are split further at clause, comma and word
# boundaries instead of failing the plan (see _fitting_atoms). A new planner version needs a new
# index generation: plans and manifests of v1 are never mixed with v2.
PLANNER_VERSION = "dense_unit_planner_v2"
SERIALIZER_VERSION = "dense_serializer_v1"

_PIPE_ROW = re.compile(r"^\| .* \|$")
_SENTENCE_END = re.compile(r"[.!?][\"'”’)\]]*\s+")
_SENTENCE_START = re.compile(r"[A-Z0-9\"“'‘(\[$]")


@dataclass(frozen=True, slots=True)
class _TableRun:
    span: Span
    rows: tuple[Span, ...]
    header: Span | None  # header rows inside the chunk text, if detected and not in C

    @property
    def data_start(self) -> int:
        return self.header[1] + 1 if self.header else self.span[0]


class DenseSerializerV1:
    """``dense_serializer_v1`` for one chunk (see the module docstring)."""

    def __init__(self, text: ChunkText) -> None:
        if not text.embed_text.endswith(text.text):
            raise IndexingError(
                ErrorCode.EMBED_FAILED,
                retryable=False,
                user_message="A chunk's embedded text does not end with its text.",
                details={"component": "ingestion", "reason": "embed_text_layout"},
            )
        self.text = text.text
        self.context = text.embed_text[: len(text.embed_text) - len(text.text)]
        context_tail = self.context.split("\n\n", 1)[1] if "\n\n" in self.context else ""
        self.paragraphs = pieces(self.text, 0, len(self.text), "\n\n")
        self.tables: dict[Span, _TableRun] = {}
        for paragraph in self.paragraphs:
            rows = pieces(self.text, paragraph[0], paragraph[1], "\n")
            if not rows or not all(_PIPE_ROW.match(self.text[s:e]) for s, e in rows):
                continue
            provided = bool(context_tail.strip()) and paragraph[0] == 0
            header: Span | None = None
            if not provided:
                cells = [
                    tuple(cell.strip() for cell in self.text[s + 2 : e - 2].split(" | "))
                    for s, e in rows
                ]
                count = detect_header_rows(cells)
                if count:
                    header = (rows[0][0], rows[count - 1][1])
            self.tables[paragraph] = _TableRun(paragraph, tuple(rows), header)

    def table_at(self, offset: int) -> _TableRun | None:
        for span, run in self.tables.items():
            if span[0] <= offset < span[1]:
                return run
        return None

    def serialize(self, start: int, end: int) -> str:
        run = self.table_at(start)
        repeat = ""
        if run is not None and run.header is not None and start >= run.data_start:
            repeat = self.text[run.header[0] : run.header[1]] + "\n"
        return self.context + repeat + self.text[start:end].strip()


def _sentences(text: str, start: int, end: int) -> list[Span]:
    """Sentence spans: a boundary is ``.``/``!``/``?`` (plus closing quotes or brackets) and
    whitespace followed by an upper-case letter, a digit, an opening quote/bracket or ``$``."""
    spans: list[Span] = []
    position = start
    for match in _SENTENCE_END.finditer(text, start, end):
        if not _SENTENCE_START.match(text, match.end()):
            continue
        span = trim(text, position, match.end())
        if span[1] > span[0]:
            spans.append(span)
        position = match.end()
    span = trim(text, position, end)
    if span[1] > span[0]:
        spans.append(span)
    return spans


_SENTENCE_LEVEL = "sentence"
# v2 fallback boundaries, coarsest first: a boundary sits AFTER the punctuation and its spaces.
_BOUNDARIES = {
    "clause": re.compile(r"[;:]\s+"),
    "comma": re.compile(r",\s+"),
    "word": re.compile(r"\s+"),
}
_FALLBACK_LEVELS = ("clause", "comma", "word")


def _boundary_spans(text: str, start: int, end: int, pattern: re.Pattern[str]) -> list[Span]:
    """Trimmed spans of ``text[start:end]`` cut after every match of ``pattern``."""
    spans: list[Span] = []
    position = start
    for match in pattern.finditer(text, start, end):
        span = trim(text, position, match.end())
        if span[1] > span[0]:
            spans.append(span)
        position = match.end()
    span = trim(text, position, end)
    if span[1] > span[0]:
        spans.append(span)
    return spans


@dataclass(frozen=True, slots=True)
class _Atom:
    span: Span
    kind: str  # paragraph | sentence | header | row | fragment (v2 split of an over-long atom)


class _OverLimit(Exception):
    def __init__(self, reason: DenseUnitReason) -> None:
        super().__init__(reason.value)
        self.reason = reason


class TokenBudgetDenseUnitPlanner:
    """``DenseUnitPlanner`` (D06 values selected 2026-11-30; see the module docstring).

    ``repository`` and ``chunk_texts`` are optional together: with them, ``plan`` stores its
    result and ``plans_for`` reads stored plans of this planner version back, re-serializing the
    inputs from the chunk-set texts and verifying every ``input_sha256``.
    """

    def __init__(
        self,
        token_counter: TokenCounter | None,
        token_budget: int | None,
        planner_version: str = PLANNER_VERSION,
        serializer_version: str = SERIALIZER_VERSION,
        *,
        repository: DenseUnitRepository | None = None,
        chunk_texts: ChunkTextReader | None = None,
    ) -> None:
        if token_budget is not None:
            if isinstance(token_budget, bool) or not isinstance(token_budget, int):
                raise ValueError("token_budget must be an integer or None")
            if token_budget < 1:
                raise ValueError("token_budget must be positive")
            if token_budget >= SERVICE_MAX_MODEL_TOKENS:
                raise ValueError(
                    f"token_budget must be below the {SERVICE_MAX_MODEL_TOKENS}-token service limit"
                )
        if not planner_version.strip() or not serializer_version.strip():
            raise ValueError("planner_version and serializer_version must not be empty")
        if serializer_version != SERIALIZER_VERSION:
            raise ValueError("only the dense_serializer_v1 serializer is implemented")
        if (repository is None) != (chunk_texts is None):
            raise ValueError("repository and chunk_texts are given together or not at all")
        self._counter = token_counter
        self._budget = token_budget
        self.planner_version = planner_version
        self.serializer_version = serializer_version
        self._repository = repository
        self._chunk_texts = chunk_texts

    # --- DenseUnitPlanner ------------------------------------------------------------------

    def plan(self, chunk: Chunk, text: ChunkText) -> DenseUnitPlan:
        _verify(chunk, text)
        plan = self._compute(chunk, text)
        if self._repository is not None:
            self._repository.save_plan(record_of(plan))
        return plan

    def plans_for(self, chunk_ids: Sequence[UUID]) -> list[DenseUnitPlan]:
        if self._repository is None or self._chunk_texts is None:
            return []
        records = {
            record.chunk_id: record
            for record in self._repository.plans_for(chunk_ids, self.planner_version)
        }
        planned = [chunk_id for chunk_id, r in records.items() if r.status == "planned"]
        texts = {text.chunk_id: text for text in self._chunk_texts.read(planned)} if planned else {}
        plans: list[DenseUnitPlan] = []
        for chunk_id in dict.fromkeys(chunk_ids):
            record = records.get(chunk_id)
            if record is None:
                continue
            if record.status == "planned" and chunk_id not in texts:
                continue  # the chunk text is gone (missing chunks are omitted)
            plans.append(rehydrate(record, texts.get(chunk_id)))
        return plans

    # --- planning ----------------------------------------------------------------------------

    def _unprocessable(self, chunk: Chunk, reason: DenseUnitReason) -> DenseUnitPlan:
        return DenseUnitPlan(
            chunk_id=chunk.chunk_id,
            planner_version=self.planner_version,
            serializer_version=self.serializer_version,
            tokenizer_id=self._counter.tokenizer_id if self._counter is not None else None,
            token_budget=self._budget,
            status="unprocessable",
            reason=reason,
            units=[],
        )

    def _compute(self, chunk: Chunk, text: ChunkText) -> DenseUnitPlan:
        if self._budget is None:
            return self._unprocessable(chunk, DenseUnitReason.token_budget_not_approved)
        if self._counter is None:
            return self._unprocessable(chunk, DenseUnitReason.tokenizer_unavailable)
        if not text.text.strip():
            return self._unprocessable(chunk, DenseUnitReason.empty_input)
        serializer = DenseSerializerV1(text)
        spans: list[Span] = []
        try:
            spans = self._split(serializer)
        except _OverLimit as over:
            return self._unprocessable(chunk, over.reason)
        units: list[DenseUnit] = []
        for ordinal, (start, end) in enumerate(spans):
            input_text = serializer.serialize(start, end)
            count = self._counter.count(input_text)
            if count < 1:
                raise IndexingError(
                    ErrorCode.EMBED_FAILED,
                    retryable=False,
                    user_message="The token counter returned no tokens for a non-empty input.",
                    details={"component": "ingestion", "reason": "token_count_not_positive"},
                )
            units.append(
                DenseUnit(
                    dense_unit_id=dense_unit_id_for(chunk.chunk_id, self.planner_version, ordinal),
                    chunk_id=chunk.chunk_id,
                    ordinal=ordinal,
                    planner_version=self.planner_version,
                    span_start=start,
                    span_end=end,
                    input_text=input_text,
                    input_sha256=sha256_hex(input_text),
                    token_count=count,
                )
            )
        return DenseUnitPlan(
            chunk_id=chunk.chunk_id,
            planner_version=self.planner_version,
            serializer_version=self.serializer_version,
            tokenizer_id=self._counter.tokenizer_id,
            token_budget=self._budget,
            status="planned",
            reason=DenseUnitReason.ok,
            units=units,
        )

    def _fits(self, serializer: DenseSerializerV1, start: int, end: int) -> bool:
        assert self._counter is not None and self._budget is not None
        return self._counter.count(serializer.serialize(start, end)) <= self._budget

    def _split(self, serializer: DenseSerializerV1) -> list[Span]:
        total = len(serializer.text)
        if self._fits(serializer, 0, total):
            return [(0, total)]
        atoms: list[_Atom] = []
        for paragraph in serializer.paragraphs:
            if self._fits(serializer, *paragraph):
                atoms.append(_Atom(paragraph, "paragraph"))
                continue
            run = serializer.tables.get(paragraph)
            if run is not None:
                if run.header is not None:
                    atoms.append(_Atom(run.header, "header"))
                atoms.extend(
                    _Atom(row, "row")
                    for row in run.rows
                    if run.header is None or row[0] > run.header[1]
                )
                continue
            atoms.extend(
                _Atom(sentence, "sentence")
                for sentence in _sentences(serializer.text, paragraph[0], paragraph[1])
            )
        starts: list[int] = []
        current: Span | None = None
        for atom in self._fitting_atoms(serializer, atoms):
            if current is not None and self._fits(serializer, current[0], atom.span[1]):
                current = (current[0], atom.span[1])
                continue
            starts.append(atom.span[0])
            current = atom.span
        if not starts:
            raise _OverLimit(DenseUnitReason.over_limit_no_safe_split)
        starts[0] = 0
        bounds = starts + [total]
        return [(bounds[i], bounds[i + 1]) for i in range(len(starts))]


    def _fitting_atoms(
        self, serializer: DenseSerializerV1, atoms: Sequence[_Atom]
    ) -> list[_Atom]:
        """Atoms that each fit the budget; v2 splits an over-long sentence or row further.

        v1 failed the whole plan when one sentence or table row exceeded the budget (D-02 item 7).
        On real 10-Ks that is a forward-looking-statements paragraph written as ONE ~2,500-character
        sentence of risk factors separated by semicolons (Dow, DuPont, RPM), or a bullet list the
        filer laid out inside one table cell (Albemarle). v2 splits such an atom at clause
        boundaries (``;``/``:``), then commas, then word boundaries -- rows first at sentence
        boundaries -- so the spans stay contiguous and nothing is truncated. Only a single
        "word" longer than the budget remains unprocessable.
        """
        out: list[_Atom] = []
        for atom in atoms:
            if self._fits(serializer, *atom.span):
                out.append(atom)
                continue
            row = atom.kind in ("row", "header")
            levels = (_SENTENCE_LEVEL, *_FALLBACK_LEVELS) if row else _FALLBACK_LEVELS
            pieces = self._split_further(serializer, atom.span, levels)
            if pieces is None:
                raise _OverLimit(
                    DenseUnitReason.over_limit_table_row
                    if row
                    else DenseUnitReason.over_limit_no_safe_split
                )
            out.extend(_Atom(piece, "fragment") for piece in pieces)
        return out

    def _split_further(
        self, serializer: DenseSerializerV1, span: Span, levels: Sequence[str]
    ) -> list[Span] | None:
        if not levels:
            return None
        text = serializer.text
        level, rest = levels[0], levels[1:]
        if level == _SENTENCE_LEVEL:
            parts = _sentences(text, span[0], span[1])
        else:
            parts = _boundary_spans(text, span[0], span[1], _BOUNDARIES[level])
        if len(parts) <= 1:
            return self._split_further(serializer, span, rest)
        out: list[Span] = []
        for part in parts:
            if self._fits(serializer, *part):
                out.append(part)
                continue
            deeper = self._split_further(serializer, part, rest)
            if deeper is None:
                return None
            out.extend(deeper)
        return out


def _verify(chunk: Chunk, text: ChunkText) -> None:
    if (
        text.chunk_id != chunk.chunk_id
        or sha256_hex(text.text) != chunk.text_sha256
        or sha256_hex(text.embed_text) != chunk.embed_text_sha256
    ):
        raise storage_error(
            ErrorCode.STORE_HASH_MISMATCH,
            "A chunk text does not match its registered hash.",
            reason="chunk_text_mismatch",
        )


def record_of(plan: DenseUnitPlan) -> DenseUnitPlanRecord:
    return DenseUnitPlanRecord(
        chunk_id=plan.chunk_id,
        planner_version=plan.planner_version,
        serializer_version=plan.serializer_version,
        tokenizer_id=plan.tokenizer_id,
        token_budget=plan.token_budget,
        status=plan.status,
        reason=plan.reason,
        units=tuple(
            DenseUnitRecord(
                dense_unit_id=unit.dense_unit_id,
                ordinal=unit.ordinal,
                span_start=unit.span_start,
                span_end=unit.span_end,
                input_sha256=unit.input_sha256,
                token_count=unit.token_count,
            )
            for unit in plan.units
        ),
    )


def rehydrate(record: DenseUnitPlanRecord, text: ChunkText | None) -> DenseUnitPlan:
    """A stored plan with its unit inputs re-serialized and checked against ``input_sha256``."""
    units: list[DenseUnit] = []
    if record.units:
        if text is None or record.serializer_version != SERIALIZER_VERSION:
            raise storage_error(
                ErrorCode.STORE_READ_FAILED,
                "A stored dense-unit plan cannot be re-serialized.",
                reason="dense_plan_not_rehydratable",
            )
        serializer = DenseSerializerV1(text)
        for unit in record.units:
            input_text = serializer.serialize(unit.span_start, unit.span_end)
            if sha256_hex(input_text) != unit.input_sha256:
                raise storage_error(
                    ErrorCode.STORE_HASH_MISMATCH,
                    "A dense-unit input does not match its stored hash.",
                    reason="dense_unit_input_mismatch",
                )
            units.append(
                DenseUnit(
                    dense_unit_id=unit.dense_unit_id,
                    chunk_id=record.chunk_id,
                    ordinal=unit.ordinal,
                    planner_version=record.planner_version,
                    span_start=unit.span_start,
                    span_end=unit.span_end,
                    input_text=input_text,
                    input_sha256=unit.input_sha256,
                    token_count=unit.token_count,
                )
            )
    return DenseUnitPlan(
        chunk_id=record.chunk_id,
        planner_version=record.planner_version,
        serializer_version=record.serializer_version,
        tokenizer_id=record.tokenizer_id,
        token_budget=record.token_budget,
        status=record.status,
        reason=record.reason,
        units=units,
    )


__all__ = [
    "PLANNER_VERSION",
    "SERIALIZER_VERSION",
    "DenseSerializerV1",
    "TokenBudgetDenseUnitPlanner",
    "record_of",
    "rehydrate",
]
