"""``PostgresIndexRepository`` against the shared conformance suite, as ``cii_worker``.

Parent rows the foreign keys need (chunker configuration, filing, artifacts, sections, chunks,
issuer, corpus) are seeded as the superuser of the disposable database; the repository under test
connects as the pipeline role that owns ``index_manifest`` / ``chunk_index_entry`` writes, so
privileges and row-level security are exercised. All data is synthetic.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from uuid import UUID, uuid4, uuid5

import pytest
from sqlalchemy import text

from cii.contracts.ids import NS_CII, sha256_hex
from cii.indexing.repo import IndexRepository, PostgresIndexRepository
from tests.integration.pg import PgDatabase
from tests.unit.indexing.builders import CHUNKER_ID, START
from tests.unit.indexing.repo_conformance import IndexRepositoryConformance, manifest

ACCESSION = "0000012345-25-000001"
CIK = "0000012345"
FILING_ID = uuid5(NS_CII, "filing:" + ACCESSION)
ISSUER_ID = uuid5(NS_CII, "issuer:" + CIK)


def _seed_base(connection: object) -> None:
    execute = connection.execute  # type: ignore[attr-defined]
    execute(
        text(
            "INSERT INTO cii.chunker_config (chunker_id, strategy, params, version, config_hash, status) "
            "VALUES (:id, 'section_recursive', '{}'::jsonb, '1', :hash, 'experimental')"
        ),
        {"id": CHUNKER_ID, "hash": sha256_hex(CHUNKER_ID)},
    )
    execute(
        text(
            "INSERT INTO cii.issuer (issuer_id, cik, current_name, first_seen_at, last_seen_at) "
            "VALUES (:id, :cik, 'Acme Chemical Corp', :at, :at)"
        ),
        {"id": ISSUER_ID, "cik": CIK, "at": START},
    )
    execute(
        text(
            "INSERT INTO cii.filing (filing_id, accession_number, form, form_family, is_amendment, "
            "filing_date, first_seen_at, last_seen_at) "
            "VALUES (:id, :accession, '10-K', '10-K', false, '2025-02-20', :at, :at)"
        ),
        {"id": FILING_ID, "accession": ACCESSION, "at": START},
    )


class TestPostgresIndexRepository(IndexRepositoryConformance):
    @pytest.fixture(autouse=True)
    def _database(self, pg_db: PgDatabase) -> Iterator[None]:
        self._admin = pg_db.engine()
        with self._admin.begin() as connection:
            _seed_base(connection)
        self._db = pg_db.database("cii_worker")
        self._counter = 0
        yield
        self._db.dispose()
        self._admin.dispose()

    def make_repo(self) -> IndexRepository:
        return PostgresIndexRepository(self._db)

    def _artifact(self, connection: object, *, kind: str, parent: UUID | None) -> UUID:
        self._counter += 1
        artifact_id = uuid4()
        digest = sha256_hex(f"{artifact_id}")
        if kind == "primary_document":
            sql = (
                "INSERT INTO cii.source_artifact (artifact_id, artifact_class, artifact_type, "
                "filing_id, document_name, sec_source_url, retrieved_at, http_status, mime_type, "
                "byte_size, sha256, status) VALUES (:id, 'original', 'primary_document', :filing, "
                ":name, :url, :at, 200, 'text/html', 10, :sha, 'stored')"
            )
            params = {
                "url": f"https://www.sec.gov/Archives/edgar/data/12345/000001234525000001/d{self._counter}.htm",
                "name": f"d{self._counter}.htm",
            }
        else:
            sql = (
                "INSERT INTO cii.source_artifact (artifact_id, artifact_class, artifact_type, "
                "filing_id, derived_from_artifact_id, producer_name, producer_version, "
                "producer_config_hash, mime_type, byte_size, sha256, status) VALUES (:id, "
                "'derived', :kind, :filing, :parent, 'synthetic', '1', :sha, 'application/json', "
                "10, :sha, 'stored')"
            )
            params = {"kind": kind, "parent": parent}
        connection.execute(  # type: ignore[attr-defined]
            text(sql), {"id": artifact_id, "filing": FILING_ID, "at": START, "sha": digest, **params}
        )
        return artifact_id

    def seed_documents(self, spec: dict[str, int]) -> dict[str, tuple[UUID, list[UUID]]]:
        seeded: dict[str, tuple[UUID, list[UUID]]] = {}
        with self._admin.begin() as connection:
            for key, count in spec.items():
                original = self._artifact(connection, kind="primary_document", parent=None)
                normalized = self._artifact(connection, kind="normalized_document", parent=original)
                chunk_set = self._artifact(connection, kind="chunk_set", parent=normalized)
                section_id = uuid4()
                connection.execute(
                    text(
                        "INSERT INTO cii.document_section (section_id, filing_id, source_artifact_id, "
                        "normalized_artifact_id, section_code, ordinal, char_start, char_end, "
                        "text_sha256, char_count, token_estimate, extraction_method, "
                        "extraction_confidence, parser_name, parser_version) VALUES (:id, :filing, "
                        ":original, :normalized, '10K.ITEM_7', 0, 0, 1000, :sha, 1000, 250, "
                        "'item_heading_regex', 'high', 'synthetic', '1')"
                    ),
                    {
                        "id": section_id,
                        "filing": FILING_ID,
                        "original": original,
                        "normalized": normalized,
                        "sha": sha256_hex(str(section_id)),
                    },
                )
                chunk_ids = []
                for ordinal in range(count):
                    chunk_id = uuid4()
                    connection.execute(
                        text(
                            "INSERT INTO cii.document_chunk (chunk_id, section_id, filing_id, "
                            "source_artifact_id, normalized_artifact_id, chunk_set_artifact_id, "
                            "chunker_id, ordinal_in_section, char_start, char_end, content_type, "
                            "text_sha256, embed_text_sha256, token_estimate, locator) VALUES (:id, "
                            ":section, :filing, :original, :normalized, :chunk_set, :chunker, "
                            ":ordinal, :start, :end, 'narrative', :sha, :sha, 10, "
                            "CAST(:locator AS jsonb))"
                        ),
                        {
                            "id": chunk_id,
                            "section": section_id,
                            "filing": FILING_ID,
                            "original": original,
                            "normalized": normalized,
                            "chunk_set": chunk_set,
                            "chunker": CHUNKER_ID,
                            "ordinal": ordinal,
                            "start": ordinal * 10,
                            "end": ordinal * 10 + 10,
                            "sha": sha256_hex(str(chunk_id)),
                            "locator": json.dumps({"section_code": "10K.ITEM_7"}),
                        },
                    )
                    chunk_ids.append(chunk_id)
                seeded[key] = (original, chunk_ids)
        return seeded

    def seed_corpus(self, corpus_manifest_id: UUID, artifact_ids: list[UUID]) -> None:
        with self._admin.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO cii.corpus_manifest (corpus_manifest_id, name, version, status, "
                    "selection_rules) VALUES (:id, :name, '1', 'draft', '{}'::jsonb)"
                ),
                {"id": corpus_manifest_id, "name": f"synthetic-{corpus_manifest_id}"},
            )
            for artifact_id in artifact_ids:
                connection.execute(
                    text(
                        "INSERT INTO cii.corpus_document (corpus_manifest_id, artifact_id, filing_id, "
                        "issuer_id, document_role, sha256, counted) VALUES (:corpus, :artifact, "
                        ":filing, :issuer, 'primary_document', :sha, true)"
                    ),
                    {
                        "corpus": corpus_manifest_id,
                        "artifact": artifact_id,
                        "filing": FILING_ID,
                        "issuer": ISSUER_ID,
                        "sha": sha256_hex(str(artifact_id)),
                    },
                )


def test_the_ui_role_cannot_write_index_manifests(pg_db: PgDatabase) -> None:
    """E §3.13: only the pipeline role writes indexing tables; the UI role reads."""
    admin = pg_db.engine()
    with admin.begin() as connection:
        _seed_base(connection)
    admin.dispose()
    app = pg_db.database("cii_app")
    try:
        from cii.contracts.errors import StorageError

        with pytest.raises(StorageError) as excinfo:
            PostgresIndexRepository(app).insert_manifest(manifest())
        assert excinfo.value.details["sqlstate"] == "42501"
    finally:
        app.dispose()
