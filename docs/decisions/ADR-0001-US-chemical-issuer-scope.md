# ADR-0001: US Chemical Issuer Scope

**Status:** Accepted as project baseline  
**Decision:** CII covers US SEC-reporting chemical-industry issuers discovered dynamically. Indian chemical industry is removed. Pharmaceutical SIC 2833–2836 are excluded. SEC SIC is a discovery signal, not the sole eligibility criterion. Issuers are classified core, adjacent, excluded or review-required. Legal domicile is separate from US exchange listing.

**Rationale:** Preserves the SEC-centric capstone direction while allowing the company universe to grow beyond a fixed handpicked list.

**Consequences:** Requires reproducible discovery, identity resolution, SIC history, eligibility rationale and manual review for borderline issuers. A static ticker array is not the authoritative catalogue.
