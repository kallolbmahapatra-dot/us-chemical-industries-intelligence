# P — Risks, Assumptions and Unresolved Decisions (summary)

Full registers:

* `registers/UNRESOLVED_DECISIONS_REGISTER.md` — 41 decisions (D-01 … D-41; D-39 … D-41 added in package 0.9.3), each with options, recommended default, consequence if left open, needed-by gate.
* `registers/RISK_REGISTER.md` — 33 risks (R-01 … R-33; R-31 … R-33 added in package 0.9.3) with likelihood, impact, indicator, mitigation, owner, gate.
* `registers/ASSUMPTIONS_REGISTER.md` — 29 assumptions (A-01 … A-29; A-23 closed as verified in package 0.9.1; A-28, A-29 added in package 0.9.3) with verification and fallback.
* `registers/REVIEW_DEFECT_LEDGER.md` — defects found in this package: R1-01 … R1-68 (internal review of the 0.9.0 draft), R2-01 … R2-10 (owner review of 0.9.0), X-01 (found during the 0.9.1 revision), C-06 … C-08 (owner review of 0.9.1, fixed in 0.9.2) and C-05 … C-13 (round 4, package 0.9.3: C-05 … C-08 corrected, C-09 … C-13 blocked — source text not located, D-40), each with location, fix and status.

## 1. Decisions that block work

| Gate | Decisions |
|---|---|
| M0 exit (not blocking M1 work, but required before sign-off is complete) | D-38 re-seal of the baseline checksum file |
| M1 (cannot start integration preflight) | D-01 approve package · D-14 Supabase plan · D-15 Qdrant tier · D-16 observability backend and data sharing · D-23 deployment host profile, container runtime and IIT network path (evaluate the Windows 11 + WSL 2 workstation first) · D-29 data-model refinements · D-30 Python/dependency policy · D-32 SEC User-Agent identity |
| M5 (cannot freeze the corpus) | D-11 corpus target range (500–2,000), corpus window and issuer set |

## 2. Highest risks (likelihood × impact)

| Risk | Why it is high | Primary mitigation |
|---|---|---|
| R-12 schedule overrun | very limited time, many components | gate discipline, MVP cut line, descoping order (O §5) |
| R-01 unknown IIT capabilities | small shared model; nothing documented in the baseline | least-capability design + preflight + deterministic fallbacks |
| R-10 gold annotation effort | 65 factual cases need source-grounded golds | bindings to a small issuer subset, annotation tooling, claim-level golds |
| R-02 quota | embeddings for three chunkers plus evaluation runs | sub-corpus experiments, budgets, ledger |
| R-05 / R-06 free-tier limits | RAM/DB caps and inactivity suspension | sizing checks, projection rules, keep-alive, rebuild runbooks, plan decisions |
| R-27 / R-28 Windows workstation host | sleep, VPN, endpoint security, Docker Desktop licensing | P-HOST checks before M1, H2/H3 fallbacks, runbook (ADR-0016 §9) |

## 3. Assumptions most likely to change the design if false

| Assumption | Impact if false |
|---|---|
| A-03 IIT reachability from a container on the chosen host | host profile changes (H1 → H2 → H3, D-23) |
| A-06 Qdrant ≥ 1.20 | lexical mode falls back to client-side sparse BM25 (already designed) |
| A-09 documents served from the verified archive directory | per-document fallback probe across header filer CIKs |
| A-21 filing-header page format | exhibit selection and archive resolution fall back to the HTML index table |
| A-27 / A-28 NT Part II evidence parseable; labels and layouts as on the official form | more notices go to manual review; no extension is ever assumed |
| A-29 target database supports the evaluation-freeze role model | evaluation data move to a self-managed PostgreSQL container with the same migrations |
| A-04 PostgreSQL ≥ 15 / roles | unique indexes and roles adjusted (documented fallback) |

## 4. Confirmed facts that shaped the design

SEC fair-access limit and User-Agent rule, submissions/Company Facts structure, Company Facts exclusion of custom and dimensional facts, SEC filing deadlines, Rule 12b-25 and Rule 0-3 with the SEC staff interpretations, federal holidays and SEC-announced EDGAR closures, SEC SIC list, accession semantics including filing-agent prefixes and multi-filer headers, post-acceptance corrections, filing-header content, Qdrant BM25/IDF capabilities, vendor free-tier limits, Docker Desktop/WSL 2 requirements, networking and licensing terms — all with sources in `00_SPECIFICATION_VALIDATION_REPORT.md` §4.
