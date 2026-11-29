"""Download the selected 10-K primary documents and chunk them with the project's real pipeline.

normalize (``HtmlNormalizer``) -> ``sectionize`` (10-K, primary) -> section rows (as the pipeline
builds them) -> ``draft_chunks`` + ``materialize`` with ``c2_section_recursive_v1`` and the
production ``ChunkContext`` (issuer names, form, report date, filing date).

Writes ``$D06_CACHE/chunks.jsonl`` (one canonical chunk per line, verbatim ``text``/``embed_text``)
and ``corpus_manifest.json`` in the evidence directory (sha256 of every downloaded document).
"""

from __future__ import annotations

import json
import time
import uuid
from datetime import date

from common import CACHE, EVIDENCE, sec_get, write_json

from cii.contracts.enums import FormFamily
from cii.ingestion.chunking import draft_chunks, issuer_names, load_chunking_config, materialize
from cii.ingestion.html_normalizer import HtmlNormalizer
from cii.ingestion.models import ChunkContext, DocumentRole
from cii.ingestion.sectioners import sectionize

CHUNKER_ID = "c2_section_recursive_v1"
NAMESPACE = uuid.UUID("6d1d0b8e-2f1c-4c9b-9f0e-d06d06d06d06")


def section_rows(doc, result, normalized_id, filing_id, source_id):  # mirrors pipeline._section_rows
    from cii.contracts.documents import DocumentSection
    from cii.contracts.ids import section_id_for, sha256_hex
    from cii.ingestion.chunking.splitting import estimate_tokens

    rows = []
    for ordinal, draft in enumerate(result.sections):
        text = doc.text[draft.char_start : draft.char_end]
        rows.append(
            DocumentSection(
                section_id=section_id_for(normalized_id, ordinal),
                filing_id=filing_id,
                source_artifact_id=source_id,
                normalized_artifact_id=normalized_id,
                section_code=draft.section_code,
                section_title=draft.section_title,
                ordinal=ordinal,
                char_start=draft.char_start,
                char_end=draft.char_end,
                anchor_id=draft.anchor_id,
                page_hint=draft.page_hint,
                heading_path=list(draft.heading_path),
                text_sha256=sha256_hex(text),
                char_count=len(text),
                token_estimate=estimate_tokens(len(text)),
                extraction_method=draft.extraction_method,
                extraction_confidence=draft.extraction_confidence,
                flags=list(draft.flags),
                parser_name="cii.ingestion.sectioner",
                parser_version="1.0.0",
            )
        )
    return rows


def main() -> None:
    selection = json.loads((EVIDENCE / "corpus_selection.json").read_text(encoding="utf-8"))["filings"]
    chunker = load_chunking_config().chunkers[CHUNKER_ID]
    normalizer = HtmlNormalizer()
    manifest = []
    out = (CACHE / "chunks.jsonl").open("w", encoding="utf-8")
    total = 0
    for meta in selection:
        cik_int = int(meta["cik"])
        acc = meta["accession"].replace("-", "")
        url = f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc}/{meta['primary_document']}"
        started = time.monotonic()
        data = sec_get(url)
        import hashlib

        sha = hashlib.sha256(data).hexdigest()
        normalized_id = uuid.uuid5(NAMESPACE, f"normalized:{meta['accession']}")
        filing_id = uuid.uuid5(NAMESPACE, f"filing:{meta['accession']}")
        source_id = uuid.uuid5(NAMESPACE, f"source:{sha}")
        doc = normalizer.normalize(data, content_type="text/html")
        result = sectionize(doc, form_family=FormFamily.form_10k, role=DocumentRole.primary)
        rows = section_rows(doc, result, normalized_id, filing_id, source_id)
        names = meta.get("header_names") or [meta["name"]]
        context = ChunkContext(
            issuer_names(names),
            meta["form"],
            date.fromisoformat(meta["report_date"]),
            date.fromisoformat(meta["filing_date"]),
        )
        drafts = draft_chunks(doc, rows, chunker, context)
        built = materialize(doc, drafts, rows, chunker, normalized_artifact_id=normalized_id)
        for chunk in built:
            out.write(
                json.dumps(
                    {
                        "chunk_id": str(chunk.chunk_id),
                        "cik": meta["cik"],
                        "issuer": meta["name"],
                        "accession": meta["accession"],
                        "report_date": meta["report_date"],
                        "filing_date": meta["filing_date"],
                        "group": meta["group"],
                        "section_code": chunk.section.section_code,
                        "section_title": chunk.section.section_title,
                        "heading_path": list(chunk.locator.heading_path),
                        "ordinal_in_section": chunk.ordinal_in_section,
                        "char_start": chunk.char_start,
                        "char_end": chunk.char_end,
                        "content_type": chunk.content_type.value,
                        "text_sha256": chunk.text_sha256,
                        "text": chunk.text,
                        "embed_text": chunk.embed_text,
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
        total += len(built)
        manifest.append(
            {
                **{k: meta[k] for k in ("cik", "name", "accession", "form", "report_date", "filing_date", "group")},
                "url": url,
                "document_sha256": sha,
                "document_bytes": len(data),
                "normalized_chars": len(doc.text),
                "sections": len(rows),
                "sectioning_confidence": result.confidence.value,
                "chunks": len(built),
                "seconds": round(time.monotonic() - started, 2),
            }
        )
        print(json.dumps({"accession": meta["accession"], "chunks": len(built), "sections": len(rows)}), flush=True)
    out.close()
    write_json(
        EVIDENCE / "corpus_manifest.json",
        {"chunker_id": CHUNKER_ID, "filings": manifest, "chunks_total": total},
    )
    print(json.dumps({"filings": len(manifest), "chunks": total}))


if __name__ == "__main__":
    main()
