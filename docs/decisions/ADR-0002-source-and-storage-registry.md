# ADR-0002: Source and Storage Registry

**Status:** Proposed baseline  
**Decision:** PostgreSQL/Supabase owns canonical metadata and provenance; object storage retains original and derived artifacts; Qdrant Cloud stores rebuildable retrieval indexes. SEC URLs and internal storage URIs are distinct fields.

**Rationale:** A vector database is not a document archive. The platform must be able to locate, validate, reprocess and cite every source artifact.

**Consequences:** Every filing and artifact needs stable IDs, accession numbers, source URL, storage URI, hash, parser/index version and lifecycle status.
