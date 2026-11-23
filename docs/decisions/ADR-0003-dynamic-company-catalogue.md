# ADR-0003: Dynamic Issuer Catalogue

**Status:** Accepted as project baseline  
**Decision:** Discover eligible issuers from SEC filer metadata and SIC observations; apply deterministic rules plus explicit human adjudication. The UI reads from the database and filters by current availability.

**Rationale:** Avoids a brittle hard-coded company list and makes new issuers discoverable without frontend code changes.

**Consequences:** Discovery runs are versioned; ticker is not a primary key; CIK is canonical SEC identity; aliases and domicile are preserved over time.
