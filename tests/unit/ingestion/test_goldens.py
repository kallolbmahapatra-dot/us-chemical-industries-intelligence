"""ING-G-01..03 golden files on the SYNTHETIC fixtures (normalizer, sectioner, chunkers).

The goldens pin the full output so that any behaviour change is a reviewed diff. To regenerate
after an intended change, run with ``CII_UPDATE_INGESTION_GOLDENS=1`` and review the JSON diff.
"""

from __future__ import annotations

import json
import os
from dataclasses import replace
from typing import Any

import pytest

from cii.contracts.enums import FormFamily
from cii.contracts.ids import canonical_json, sha256_hex
from cii.ingestion.chunking import draft_chunks, materialize
from cii.ingestion.models import BlockType, DocumentRole
from cii.ingestion.sectioners import sectionize
from tests.unit.ingestion.helpers import (
    CONTEXT,
    GOLDEN,
    NORMALIZED_ID,
    chunking_config,
    fixture_bytes,
    normalize,
    section_rows,
)

CASES = {
    "synthetic_10k.htm": (FormFamily.form_10k, DocumentRole.primary, (), "10-K"),
    "synthetic_10q.htm": (FormFamily.form_10q, DocumentRole.primary, (), "10-Q"),
    "synthetic_8k.htm": (FormFamily.form_8k, DocumentRole.primary, ("2.02", "9.01"), "8-K"),
    "synthetic_ex99.htm": (FormFamily.form_8k, DocumentRole.exhibit_99, (), "8-K"),
    "synthetic_ex13.htm": (FormFamily.form_10k, DocumentRole.exhibit_13, (), "10-K"),
}


def summarize(name: str) -> dict[str, Any]:
    family, role, items, form = CASES[name]
    data = fixture_bytes(name)
    doc = normalize(data)
    result = sectionize(doc, form_family=family, role=role, expected_items=items)
    rows = section_rows(doc, result)
    chunks: dict[str, Any] = {}
    for chunker_id, chunker in chunking_config().chunkers.items():
        drafts = draft_chunks(doc, rows, chunker, replace(CONTEXT, form=form))
        built = materialize(doc, drafts, rows, chunker, normalized_artifact_id=NORMALIZED_ID)
        chunks[chunker_id] = {
            "count": len(built),
            "spans_sha256": sha256_hex(
                canonical_json(
                    [
                        [
                            c.char_start,
                            c.char_end,
                            c.content_type.value,
                            c.locator.table_index,
                            c.locator.crosses_section,
                            c.section.section_code,
                            c.ordinal_in_section,
                        ]
                        for c in built
                    ]
                )
            ),
            "embed_sha256": sha256_hex("".join(sha256_hex(c.embed_text) for c in built)),
            "locators_sha256": sha256_hex(canonical_json([c.locator for c in built])),
        }
    return {
        "fixture": name,
        "synthetic": True,
        "source_sha256": sha256_hex(data),
        "normalized": {
            "text_sha256": doc.text_sha256,
            "jsonl_sha256": sha256_hex(doc.to_jsonl()),
            "char_count": len(doc.text),
            "block_count": len(doc.blocks),
            "tables": sum(1 for b in doc.blocks if b.block_type is BlockType.table),
            "page_breaks": sum(1 for b in doc.blocks if b.block_type is BlockType.page_break),
            "decode": {"charset": doc.decode.charset, "source": doc.decode.source},
        },
        "sectioning": {
            "confidence": result.confidence.value,
            "method": result.extraction_method.value,
            "coverage": str(result.coverage),
            "items_found": list(result.items_found),
            "toc_blocks": list(result.toc_blocks),
            "duplicate_codes": list(result.duplicate_codes),
            "order_violation": result.order_violation,
            "sections": [
                {
                    "code": s.section_code,
                    "title": s.section_title,
                    "char_start": s.char_start,
                    "char_end": s.char_end,
                    "method": s.extraction_method.value,
                    "confidence": s.extraction_confidence.value,
                    "flags": list(s.flags),
                    "heading_path": list(s.heading_path),
                    "anchor_id": s.anchor_id,
                    "page_hint": s.page_hint,
                }
                for s in result.sections
            ],
        },
        "chunks": chunks,
    }


@pytest.mark.parametrize("name", sorted(CASES))
def test_output_matches_the_golden_file(name: str) -> None:
    path = GOLDEN / (name.removesuffix(".htm") + ".json")
    actual = summarize(name)
    if os.environ.get("CII_UPDATE_INGESTION_GOLDENS") == "1":
        path.write_text(json.dumps(actual, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    expected = json.loads(path.read_text(encoding="utf-8"))
    assert actual == expected


def test_golden_10k_pins_the_reviewed_structure() -> None:
    """The reviewed facts behind the 10-K golden, stated explicitly."""
    golden = json.loads((GOLDEN / "synthetic_10k.json").read_text(encoding="utf-8"))
    sectioning = golden["sectioning"]
    assert sectioning["confidence"] == "high"
    assert len(sectioning["toc_blocks"]) == 13  # the 13 TOC lines were suppressed
    codes = [s["code"] for s in sectioning["sections"]]
    assert codes[0] == "10K.COVER" and codes[-1] == "10K.SIGNATURES"
    for code in ("10K.ITEM_1", "10K.ITEM_1A", "10K.ITEM_7", "10K.ITEM_7A", "10K.ITEM_8"):
        assert code in codes
    by_code = {s["code"]: s for s in sectioning["sections"]}
    assert "incorporated_by_reference" in by_code["10K.ITEM_10"]["flags"]
    assert "duplicate_heading" in by_code["10K.ITEM_1A"]["flags"]
    assert "stub" in by_code["10K.ITEM_1B"]["flags"]
    assert by_code["10K.ITEM_1"]["method"] == "toc_anchor"
