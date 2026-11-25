"""H §2.1 chunkers C1-C3: determinism, verbatim text, headers, tables, sections, chunk sets."""

from __future__ import annotations

import itertools
import math
from dataclasses import replace
from datetime import date

import pytest

from cii.contracts.documents import DocumentSection
from cii.contracts.enums import ChunkContentType, ErrorCode, FormFamily
from cii.contracts.errors import StorageError
from cii.contracts.ids import chunk_id_for, sha256_hex
from cii.ingestion.chunking import (
    chunk_set_bytes,
    contextual_header,
    draft_chunks,
    issuer_names,
    materialize,
    parse_chunk_set,
    parse_chunking_config,
)
from cii.ingestion.chunking.chunk_set import MaterializedChunk
from cii.ingestion.chunking.splitting import estimate_tokens, recursive_split
from cii.ingestion.models import ChunkerConfig, DocumentRole, NormalizedDocument
from cii.ingestion.sectioners import sectionize
from tests.unit.ingestion.helpers import (
    CONTEXT,
    NORMALIZED_ID,
    chunking_config,
    normalize,
    section_rows,
    sectioned,
)

C1, C2, C3 = "c1_fixed_window_v1", "c2_section_recursive_v1", "c3_section_paragraph_table_v1"


def chunk(
    doc: NormalizedDocument,
    rows: list[DocumentSection],
    chunker_id: str,
    *,
    max_input_tokens: int | None = None,
) -> list[MaterializedChunk]:
    chunker = chunking_config().chunkers[chunker_id]
    drafts = draft_chunks(doc, rows, chunker, CONTEXT, max_input_tokens=max_input_tokens)
    return materialize(doc, drafts, rows, chunker, normalized_artifact_id=NORMALIZED_ID)


def big_table_document(rows: int = 100) -> tuple[NormalizedDocument, list[DocumentSection]]:
    table = (
        "<table><tr><th></th><th>2025</th><th>2024</th></tr>"
        + "".join(
            f"<tr><td>Product line {i:03d}</td><td>{1000 + i:,}</td><td>{2000 + i:,}</td></tr>"
            for i in range(rows)
        )
        + "</table>"
    )
    doc = normalize(
        "<html><body><p><b>Item 8. Financial Statements</b></p><p>Introductory text.</p>"
        f"{table}<p>Closing text after the table.</p></body></html>"
    )
    result = sectionize(doc, form_family=FormFamily.form_10k, role=DocumentRole.primary)
    return doc, section_rows(doc, result)


@pytest.mark.parametrize("chunker_id", [C1, C2, C3])
def test_chunks_are_deterministic_verbatim_trimmed_and_identified(chunker_id: str) -> None:
    doc, _result, rows = sectioned("synthetic_10k.htm", FormFamily.form_10k)
    first = chunk(doc, rows, chunker_id)
    assert first == chunk(doc, rows, chunker_id)
    assert first, "every non-empty document yields chunks"
    for item in first:
        assert item.text == doc.text[item.char_start : item.char_end]
        assert item.text == item.text.strip() and item.text
        assert item.embed_text.endswith(item.text)
        assert item.chunk_id == chunk_id_for(
            NORMALIZED_ID, chunker_id, item.char_start, item.char_end
        )
        row = item.to_chunk(NORMALIZED_ID, None)
        assert row.text_sha256 == sha256_hex(doc.text[row.char_start : row.char_end])
        assert row.embed_text_sha256 == sha256_hex(item.embed_text)
        assert row.token_estimate == math.ceil(len(item.embed_text) / 4)
        assert row.locator.char_start == item.char_start and row.locator.char_end == item.char_end
    ordinals: dict[str, list[int]] = {}
    for item in first:
        ordinals.setdefault(item.section.section_code, []).append(item.ordinal_in_section)
    assert all(values == list(range(len(values))) for values in ordinals.values())


def test_c1_fixed_windows_ignore_sections_overlap_and_embed_text_only() -> None:
    doc, _result, rows = sectioned("synthetic_10k.htm", FormFamily.form_10k)
    chunks = chunk(doc, rows, C1)
    assert all(item.embed_text == item.text for item in chunks)
    assert all(len(item.text) <= 512 * 4 for item in chunks)
    for previous, item in itertools.pairwise(chunks):
        assert previous.char_start < item.char_start < previous.char_end  # 64-token overlap
    crossing = [item for item in chunks if item.locator.crosses_section]
    assert crossing, "fixed windows run across section boundaries"
    for item in chunks:
        section = item.section
        assert section.char_start <= item.char_start < section.char_end
        assert item.locator.crosses_section == (item.char_end > section.char_end)


@pytest.mark.parametrize("chunker_id", [C2, C3])
def test_c2_c3_never_cross_sections_and_never_quote_the_contextual_header(chunker_id: str) -> None:
    doc, _result, rows = sectioned("synthetic_10k.htm", FormFamily.form_10k)
    chunker = chunking_config().chunkers[chunker_id]
    for item in chunk(doc, rows, chunker_id):
        section = item.section
        assert section.char_start <= item.char_start and item.char_end <= section.char_end
        header = contextual_header(chunker, CONTEXT, section)
        assert item.embed_text.startswith(header + "\n\n")
        assert header not in item.text
        assert not item.locator.crosses_section
        assert len(item.embed_text) <= chunker.int_param("target_tokens") * 4


def test_contextual_header_follows_the_h21_template() -> None:
    _doc, _result, rows = sectioned("synthetic_10k.htm", FormFamily.form_10k)
    item7 = next(row for row in rows if row.section_code == "10K.ITEM_7")
    chunker = chunking_config().chunkers[C2]
    assert contextual_header(chunker, CONTEXT, item7) == (
        "SYNTHETIC POLYMERS CORP | 10-K | period 2025-12-31 | filed 2026-02-20 | "
        "Item 7. Management's Discussion and Analysis"
    )
    cover = rows[0]
    assert contextual_header(chunker, replace(CONTEXT, report_date=None), cover).endswith(
        "period n/a | filed 2026-02-20 | 10K.COVER"
    )
    assert (
        issuer_names(["Dow Inc.", "The Dow Chemical Company"])
        == "Dow Inc. / The Dow Chemical Company"
    )
    assert issuer_names(["A", "B", "C", "D"]) == "A / B +2"


def test_c3_tables_are_standalone_row_groups_with_repeated_header_rows() -> None:
    doc, rows = big_table_document(100)
    chunks = chunk(doc, rows, C3)
    tables = [item for item in chunks if item.content_type is ChunkContentType.table]
    narrative = [item for item in chunks if item.content_type is ChunkContentType.narrative]
    assert len(tables) >= 3 and narrative
    header_row = "| 2025 | 2024 |"
    data_rows_seen: list[str] = []
    for index, item in enumerate(tables):
        lines = item.text.split("\n")
        assert all(line.startswith("| ") and line.endswith(" |") for line in lines)  # whole rows
        data = [line for line in lines if line != header_row]
        assert len(data) <= 40
        data_rows_seen.extend(data)
        assert item.locator.table_index == 0
        if index == 0:
            assert lines[0] == header_row  # the first group quotes the header itself
        else:
            assert header_row not in item.text  # never quoted again ...
            assert item.embed_text.endswith("\n\n" + header_row + "\n" + item.text)  # ... embedded
    assert len(data_rows_seen) == 100 and len(set(data_rows_seen)) == 100  # no row lost or doubled


def test_c2_splits_an_oversized_table_only_at_row_boundaries() -> None:
    doc, rows = big_table_document(150)
    chunks = [c for c in chunk(doc, rows, C2) if c.content_type is ChunkContentType.table]
    assert len(chunks) >= 2
    for item in chunks:
        assert all(line.startswith("| ") and line.endswith(" |") for line in item.text.split("\n"))
    assert "| 2025 | 2024 |" in chunks[1].embed_text and "| 2025 | 2024 |" not in chunks[1].text


def test_heading_path_carries_notes_and_sub_headings() -> None:
    doc, _result, rows = sectioned("synthetic_10k.htm", FormFamily.form_10k)
    paths = [item.locator.heading_path for item in chunk(doc, rows, C3)]
    assert ["Item 8. Financial Statements and Supplementary Data", "Note 12 — Debt"] in paths
    assert ["Item 7. Management's Discussion and Analysis", "Results of Operations"] in paths


def test_known_embedding_capability_clamps_chunks_below_the_hard_cap() -> None:
    doc, _result, rows = sectioned("synthetic_10q.htm", FormFamily.form_10q)
    for chunker_id in (C1, C2, C3):
        cap = math.floor(chunking_config().chunkers[chunker_id].embedding_input_cap_factor * 256)
        for item in chunk(doc, rows, chunker_id, max_input_tokens=256):
            assert estimate_tokens(len(item.embed_text)) <= cap


def test_recursive_split_falls_back_to_sentences_and_words() -> None:
    text = "First sentence here. Second sentence here. " * 3 + "x" * 50
    spans = recursive_split(text, 0, len(text), ["\n\n", "\n", ". ", " "], 40, 0)
    pieces = [text[s:e] for s, e in spans]
    assert pieces[0] == "First sentence here."
    assert pieces[-1] == "x" * 50  # one unsplittable word is kept whole
    assert all(len(piece) <= 40 or " " not in piece for piece in pieces)


def test_chunk_set_jsonl_round_trips_and_rejects_malformed_lines() -> None:
    doc, _result, rows = sectioned(
        "synthetic_ex99.htm", FormFamily.form_8k, DocumentRole.exhibit_99
    )
    chunks = chunk(doc, rows, C3)
    data = chunk_set_bytes(chunks)
    parsed = parse_chunk_set(data)
    assert list(parsed) == [item.chunk_id for item in chunks]
    assert all(parsed[item.chunk_id].embed_text == item.embed_text for item in chunks)
    with pytest.raises(StorageError) as excinfo:
        parse_chunk_set(data + b'{"chunk_id": "nope"}\n')
    assert excinfo.value.code is ErrorCode.STORE_READ_FAILED


def test_config_loader_validates_the_file() -> None:
    config = chunking_config()
    assert set(config.chunkers) == {C1, C2, C3}
    c3 = config.chunkers[C3]
    assert isinstance(c3, ChunkerConfig) and c3.int_param("table_rows_per_chunk") == 40
    assert len({c.config_hash for c in config.chunkers.values()}) == 3
    base = {
        "version": "1.0.0",
        "token_estimate": "ceil(chars / 4)",
        "embedding_input_cap_factor": 0.8,
        "contextual_header_template": "{form} | {section_title}",
        "chunkers": [
            {
                "chunker_id": "c9_x",
                "strategy": "fixed_window",
                "version": "1",
                "params": {"target_tokens": 10, "overlap_tokens": 1},
            }
        ],
    }
    assert parse_chunking_config(base).chunkers["c9_x"].int_param("target_tokens") == 10
    for change in (
        {"token_estimate": "len(tokens)"},
        {"contextual_header_template": "{secret}"},
        {"embedding_input_cap_factor": 1.5},
        {"chunkers": [{**base["chunkers"][0], "chunker_id": "Bad-Id"}]},  # type: ignore[index]
        {"chunkers": [{**base["chunkers"][0], "strategy": "magic"}]},  # type: ignore[index]
    ):
        with pytest.raises(ValueError):
            parse_chunking_config({**base, **change})
    with pytest.raises(TypeError):
        parse_chunking_config(["not", "a", "mapping"])


def test_chunk_context_dates_render_iso() -> None:
    doc, _result, rows = sectioned("synthetic_8k.htm", FormFamily.form_8k, items=("2.02",))
    context = replace(
        CONTEXT, form="8-K", report_date=date(2025, 10, 30), filing_date=date(2025, 10, 30)
    )
    chunker = chunking_config().chunkers[C3]
    drafts = draft_chunks(doc, rows, chunker, context)
    assert all("| 8-K | period 2025-10-30 | filed 2025-10-30 |" in d.embed_prefix for d in drafts)
