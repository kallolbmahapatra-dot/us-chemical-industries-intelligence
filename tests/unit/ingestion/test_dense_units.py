"""D06 dense-unit planner (proposed; ADR-0017 D-02 items 1-7) and its stored-plan round trip."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from uuid import UUID

import pytest

from cii.contracts.documents import Chunk, ChunkText, DenseUnitPlan, Locator
from cii.contracts.enums import ChunkContentType, DenseUnitReason, ErrorCode
from cii.contracts.errors import IndexingError, StorageError
from cii.contracts.ids import chunk_id_for, dense_unit_id_for, sha256_hex
from cii.ingestion.api import DenseUnitPlanner
from cii.ingestion.dense_units import (
    PLANNER_VERSION,
    SERIALIZER_VERSION,
    TokenBudgetDenseUnitPlanner,
)
from cii.ingestion.models import DenseUnitPlanRecord
from cii.ingestion.repo import InMemoryDenseUnitRepository
from cii.platform.models.tokenizer import PinnedTokenizer
from tests.fakes.tokenizer import WhitespaceTokenCounter, build_wordpiece_tokenizer_json

NORMALIZED = UUID("00000000-0000-4000-8000-0000000000aa")
HEADER = "SYNTHETIC POLYMERS CORP | 10-K | period 2025-12-31 | filed 2026-02-20 | Item 7. MD&A"
_COUNT = 0


def make(text: str, prefix: str = HEADER + "\n\n") -> tuple[Chunk, ChunkText]:
    global _COUNT
    _COUNT += 1
    chunk_id = chunk_id_for(NORMALIZED, "c3_section_paragraph_table_v1", _COUNT, _COUNT + len(text))
    embed = prefix + text
    chunk = Chunk(
        chunk_id=chunk_id,
        section_id=UUID(int=1),
        filing_id=UUID(int=2),
        source_artifact_id=UUID(int=3),
        normalized_artifact_id=NORMALIZED,
        chunk_set_artifact_id=UUID(int=4),
        chunker_id="c3_section_paragraph_table_v1",
        ordinal_in_section=0,
        char_start=_COUNT,
        char_end=_COUNT + len(text),
        content_type=ChunkContentType.narrative,
        text_sha256=sha256_hex(text),
        embed_text_sha256=sha256_hex(embed),
        token_estimate=1,
        locator=Locator(
            section_code="10K.ITEM_7",
            section_title=None,
            heading_path=[],
            anchor_id=None,
            page_hint=None,
            table_index=None,
            char_start=_COUNT,
            char_end=_COUNT + len(text),
        ),
        duplicate_of_chunk_id=None,
    )
    return chunk, ChunkText(chunk_id=chunk_id, text=text, embed_text=embed)


def words(seed: str, count: int) -> str:
    return " ".join(f"{seed}{i}" for i in range(count))


def planner(
    budget: int | None = 60, counter: WhitespaceTokenCounter | None = None
) -> TokenBudgetDenseUnitPlanner:
    return TokenBudgetDenseUnitPlanner(counter or WhitespaceTokenCounter(), budget)


def assert_well_formed(plan: DenseUnitPlan, text: ChunkText, budget: int) -> None:
    assert plan.status == "planned" and plan.reason is DenseUnitReason.ok
    assert plan.units[0].span_start == 0 and plan.units[-1].span_end == len(text.text)
    for ordinal, unit in enumerate(plan.units):
        assert unit.ordinal == ordinal
        assert unit.dense_unit_id == dense_unit_id_for(plan.chunk_id, PLANNER_VERSION, ordinal)
        assert unit.input_sha256 == sha256_hex(unit.input_text)
        assert unit.token_count == WhitespaceTokenCounter().count(unit.input_text) <= budget
        assert unit.input_text.startswith(HEADER)
        assert text.text[unit.span_start : unit.span_end].strip() in unit.input_text


def test_the_planner_satisfies_the_protocol() -> None:
    assert isinstance(planner(), DenseUnitPlanner)


def test_no_approved_budget_or_no_tokenizer_is_reason_coded_never_planned() -> None:
    chunk, text = make(words("w", 10))
    plan = planner(None).plan(chunk, text)
    assert (plan.status, plan.reason, plan.units) == (
        "unprocessable",
        DenseUnitReason.token_budget_not_approved,
        [],
    )
    assert plan.tokenizer_id == WhitespaceTokenCounter.tokenizer_id and plan.token_budget is None
    both_missing = TokenBudgetDenseUnitPlanner(None, None).plan(chunk, text)
    assert both_missing.reason is DenseUnitReason.token_budget_not_approved
    no_counter = TokenBudgetDenseUnitPlanner(None, 100).plan(chunk, text)
    assert (no_counter.reason, no_counter.tokenizer_id, no_counter.token_budget) == (
        DenseUnitReason.tokenizer_unavailable,
        None,
        100,
    )


@pytest.mark.parametrize("budget", [512, 513, 4096, 0, -1])
def test_budget_must_be_positive_and_below_the_service_limit(budget: int) -> None:
    with pytest.raises(ValueError):
        TokenBudgetDenseUnitPlanner(WhitespaceTokenCounter(), budget)


def test_budget_type_and_versions_are_validated() -> None:
    with pytest.raises(ValueError):
        TokenBudgetDenseUnitPlanner(WhitespaceTokenCounter(), True)  # bool is not a budget
    with pytest.raises(ValueError):
        TokenBudgetDenseUnitPlanner(WhitespaceTokenCounter(), 100, serializer_version="other_v9")
    with pytest.raises(ValueError):
        TokenBudgetDenseUnitPlanner(WhitespaceTokenCounter(), 100, planner_version=" ")
    assert (
        TokenBudgetDenseUnitPlanner(WhitespaceTokenCounter(), 511).plan(*make("ok")).status
        == "planned"
    )


def test_empty_input_is_reason_coded() -> None:
    chunk, text = make("   ", prefix="")
    assert planner().plan(chunk, text).reason is DenseUnitReason.empty_input


def test_a_chunk_that_fits_yields_exactly_one_unit_whose_input_is_the_embed_text() -> None:
    chunk, text = make(words("w", 20) + "\n\n" + words("v", 10))
    plan = planner(200).plan(chunk, text)
    (unit,) = plan.units
    assert (unit.span_start, unit.span_end) == (0, len(text.text))
    assert unit.input_text == text.embed_text
    assert plan.serializer_version == SERIALIZER_VERSION and plan.token_budget == 200
    assert_well_formed(plan, text, 200)


def test_oversized_chunks_split_at_paragraph_boundaries_first() -> None:
    paragraphs = [words(p, 20) for p in ("a", "b", "c", "d")]
    chunk, text = make("\n\n".join(paragraphs))
    plan = planner(70).plan(
        chunk, text
    )  # header (14 words) + 2 specials leaves room for 2 paragraphs
    assert_well_formed(plan, text, 70)
    assert len(plan.units) == 2
    for unit in plan.units:
        span = text.text[unit.span_start : unit.span_end]
        assert span.strip() in ("\n\n".join(paragraphs[:2]), "\n\n".join(paragraphs[2:]))
    assert plan.units[0].span_end == plan.units[1].span_start  # contiguous, no overlap


def test_a_paragraph_that_does_not_fit_splits_at_sentence_boundaries() -> None:
    sentences = [f"Sentence {i} has " + words(f"s{i}x", 12) + "." for i in range(6)]
    chunk, text = make(" ".join(sentences))
    plan = planner(50).plan(chunk, text)
    assert_well_formed(plan, text, 50)
    assert len(plan.units) > 1
    for unit in plan.units:
        piece = text.text[unit.span_start : unit.span_end].strip()
        assert piece.endswith(".") and piece[0] == "S"  # every boundary is a sentence boundary


def test_tables_split_by_row_groups_with_the_header_repeated_in_every_later_unit() -> None:
    header = "| | 2025 | 2024 |"
    rows = [f"| Line {i} item | {1000 + i:,} | {900 + i:,} |" for i in range(30)]
    chunk, text = make("Intro paragraph text.\n\n" + "\n".join([header, *rows]))
    plan = planner(60).plan(chunk, text)
    assert_well_formed(plan, text, 60)
    assert len(plan.units) >= 3
    seen_rows: list[str] = []
    for unit in plan.units:
        span = text.text[unit.span_start : unit.span_end].strip()
        span_rows = [line for line in span.split("\n") if line.startswith("| Line")]
        seen_rows.extend(span_rows)
        if span_rows and header not in span:
            assert unit.input_text == HEADER + "\n\n" + header + "\n" + span
    assert seen_rows == rows  # every row exactly once, in order, never truncated


def test_a_continuation_chunk_already_carrying_its_table_header_does_not_repeat_it() -> None:
    header = "| | 2025 | 2024 |"
    rows = [f"| Line {i} item | {1000 + i:,} | {900 + i:,} |" for i in range(20)]
    chunk, text = make("\n".join(rows), prefix=HEADER + "\n\n" + header + "\n")
    plan = planner(50).plan(chunk, text)
    assert len(plan.units) > 1
    for unit in plan.units:
        assert unit.input_text.count(header) == 1


def test_an_unsplittable_sentence_makes_the_whole_plan_unprocessable() -> None:
    chunk, text = make(words("ok", 5) + ".\n\n" + words("long", 80) + ".")
    plan = planner(50).plan(chunk, text)
    assert (plan.status, plan.reason, plan.units) == (
        "unprocessable",
        DenseUnitReason.over_limit_no_safe_split,
        [],
    )


def test_an_oversized_table_row_makes_the_whole_plan_unprocessable() -> None:
    header = "| | 2025 | 2024 |"
    rows = ["| short | 1 | 2 |", "| " + words("wide", 70) + " | 3 | 4 |", "| short | 5 | 6 |"]
    chunk, text = make("\n".join([header, *rows]))
    plan = planner(50).plan(chunk, text)
    assert (plan.status, plan.reason, plan.units) == (
        "unprocessable",
        DenseUnitReason.over_limit_table_row,
        [],
    )


def test_planning_is_deterministic() -> None:
    chunk, text = make("\n\n".join(words(p, 25) for p in "abcdef"))
    assert planner(60).plan(chunk, text) == planner(60).plan(chunk, text)


def test_a_text_that_does_not_match_its_chunk_is_refused() -> None:
    chunk, text = make(words("w", 10))
    forged = ChunkText(
        chunk_id=chunk.chunk_id, text=text.text + " extra", embed_text=text.embed_text
    )
    with pytest.raises(StorageError) as excinfo:
        planner().plan(chunk, forged)
    assert excinfo.value.code is ErrorCode.STORE_HASH_MISMATCH


def test_an_embed_text_that_does_not_end_with_the_text_is_refused() -> None:
    text_value = words("w", 10)
    chunk, _ = make(text_value)
    odd = ChunkText(
        chunk_id=chunk.chunk_id, text=text_value, embed_text=HEADER + "\n\n" + text_value + "!"
    )
    chunk = chunk.model_copy(update={"embed_text_sha256": sha256_hex(odd.embed_text)})
    with pytest.raises(IndexingError):
        planner().plan(chunk, odd)


class _Texts:
    def __init__(self, texts: Sequence[ChunkText]) -> None:
        self._texts = {text.chunk_id: text for text in texts}

    def read(self, chunk_ids: Sequence[UUID]) -> list[ChunkText]:
        return [self._texts[c] for c in chunk_ids if c in self._texts]


def test_plans_are_stored_and_read_back_with_re_serialized_verified_inputs() -> None:
    planned = make("\n\n".join(words(p, 20) for p in "abcd"))
    unprocessable = make(words("long", 90) + ".")
    repository = InMemoryDenseUnitRepository()
    texts = _Texts([planned[1], unprocessable[1]])
    service = TokenBudgetDenseUnitPlanner(
        WhitespaceTokenCounter(), 70, repository=repository, chunk_texts=texts
    )
    first = service.plan(*planned)
    second = service.plan(*unprocessable)
    missing = UUID(int=99)
    stored = service.plans_for([unprocessable[0].chunk_id, missing, planned[0].chunk_id])
    assert stored == [second, first]  # request order; the unknown chunk is omitted
    other_version = TokenBudgetDenseUnitPlanner(
        WhitespaceTokenCounter(),
        70,
        "dense_unit_planner_v2",
        repository=repository,
        chunk_texts=texts,
    )
    assert other_version.plans_for([planned[0].chunk_id]) == []
    record = repository.plans_for([planned[0].chunk_id], PLANNER_VERSION)[0]
    tampered = replace(record.units[0], input_sha256="0" * 64)
    repository.save_plan(replace(record, units=(tampered, *record.units[1:])))
    with pytest.raises(StorageError) as excinfo:
        service.plans_for([planned[0].chunk_id])
    assert excinfo.value.code is ErrorCode.STORE_HASH_MISMATCH


def test_repository_and_texts_are_configured_together() -> None:
    with pytest.raises(ValueError):
        TokenBudgetDenseUnitPlanner(
            WhitespaceTokenCounter(), 100, repository=InMemoryDenseUnitRepository()
        )
    assert TokenBudgetDenseUnitPlanner(WhitespaceTokenCounter(), 100).plans_for([UUID(int=1)]) == []


def test_records_mirror_the_plan_constraints() -> None:
    chunk, _text = make(words("w", 5))
    record = DenseUnitPlanRecord(
        chunk_id=chunk.chunk_id,
        planner_version=PLANNER_VERSION,
        serializer_version=SERIALIZER_VERSION,
        tokenizer_id=None,
        token_budget=100,
        status="planned",
        reason=DenseUnitReason.ok,
        units=(),
    )
    with pytest.raises(StorageError) as excinfo:
        InMemoryDenseUnitRepository().save_plan(record)
    assert excinfo.value.details["sqlstate"] == "23514"


def test_works_with_a_real_pinned_wordpiece_tokenizer(tmp_path: Path) -> None:
    path = tmp_path / "tokenizer.json"
    digest = build_wordpiece_tokenizer_json(path)
    counter = PinnedTokenizer.load(path, expected_sha256=digest, revision="test")
    chunk, text = make("the company sells chemicals .\n\nnet sales were 2025 .", prefix="")
    plan = TokenBudgetDenseUnitPlanner(counter, 8).plan(chunk, text)
    assert plan.status == "planned" and len(plan.units) == 2
    assert plan.tokenizer_id == counter.tokenizer_id
    assert all(unit.token_count == counter.count(unit.input_text) <= 8 for unit in plan.units)
