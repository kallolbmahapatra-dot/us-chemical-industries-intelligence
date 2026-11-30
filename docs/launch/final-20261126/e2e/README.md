# Browser end-to-end user journey: CII Streamlit UI ↔ API ↔ backend (demo / synthetic)

**Date:** 2026-11-26 · **Result:** all 10 steps PASS (journey mechanics). Defects and claim mismatches are listed below and do not block the journey.

**Code under test:**
- The screenshots and `journey-result.json` come from a run at 20:17–20:21 UTC against commit `2f48b85`, the HEAD when both processes started.
- Merge `68ed705` landed at 20:22 UTC. It changed `cii/agents/api.py`, `cii/cli/eval.py` and `cii/evaluation/*`; nothing under `app/`, `api_contract/` or `tools/` changed.
- Both processes were then restarted on HEAD `dd5735a` and the identical journey was re-run at 20:27 UTC. All 10 steps PASS again, with the same checks and the same extracted observations. Only run IDs and timestamps differ, and console output and contacted hosts are the same.
- No source file was modified by this work.

> ## ⚠ DEMO JOURNEY: synthetic fixtures and a non-LLM chat model
>
> This run uses `tools/dev_synthetic_backend.py`. That is the **real** CII backend code (composition root, catalogue,
> eligibility, availability, ingestion, chunking, indexing, hybrid retrieval, finance engine, LangGraph agent with
> guardrails and critic, public API v1), but it runs over **synthetic offline providers**:
> - a scripted fake SEC EDGAR with two **invented** issuers: SYNTHETIC POLYMERS CORP (CIK 0009990001) and SYNTHETIC COATINGS INC (CIK 0009990003);
> - an in-process fake Qdrant and deterministic fake embeddings;
> - `SyntheticChatModel` (`model_id = synthetic-offline-no-model`). This is **not a language model**: it plans one
>   retrieval and answers with the first sentence of the top evidence passage.
>
> Every API response carried `provenance: demo_fixture`, and every page said *"Synthetic demo data: invented issuers and documents, not SEC filings."*
>
> **What this proves:** the UI ↔ API ↔ backend integration mechanics work in a real browser. That covers advisory gating,
> issuer scope and selection, retrieval, citations with verified excerpts, the critic and answer audit, deterministic
> finance calculations and comparison alignment, provenance labelling and status reporting.
> **What this does NOT prove:** anything about live SEC data, the quality of IIT/Qwen3-8B answers, real Qdrant or
> embedding behaviour, PostgreSQL persistence, or production readiness.

## Environment and versions

| Item | Value |
|---|---|
| Browser | Chromium 158.0.8127.36 (headless, pre-installed; `chromium.launch()` with no options) |
| Playwright | 1.63.0 (Node.js v22.23.5); Python Playwright is not installed in the uv env |
| Viewports | desktop 1440×900, deviceScaleFactor 1; phone 390×844 (`isMobile`, `hasTouch`) for step 10 |
| App stack | Python 3.12.3, uv 0.11.32, Streamlit 1.66.1, FastAPI 0.165.0, uvicorn 0.54.0, Altair 6.3.0; API version 1.1.0 |
| Network | Everything ran on 127.0.0.1. The browser requested only `127.0.0.1:8501`; the UI calls the API server-side. No outbound link was clicked. |

## Exact commands

From the repository root, `/home/user/us-chemical-industries-intelligence`:

```bash
# 1. Backend: the real composition root over synthetic offline providers (port 8000)
export CII_SESSION_HMAC_KEY=<generated>          # python3 -c 'import secrets; print(secrets.token_urlsafe(48))'
export CII_SEC_USER_AGENT_ORG="CII Local Demo" CII_SEC_USER_AGENT_EMAIL="demo@cii-test.dev" CII_ENVIRONMENT=local
uv run --locked python tools/dev_synthetic_backend.py --host 127.0.0.1 --port 8000      # background

# 2. UI in live mode against it (port 8501)
CII_ENVIRONMENT=local CII_UI_API_MODE=live CII_API_BASE_URL=http://127.0.0.1:8000 \
  uv run --locked streamlit run app/main.py --server.address 127.0.0.1 --server.port 8501 --server.headless true   # background

# 3. Journey (Node Playwright). The script is kept here as journey.js and writes PNGs plus journey-result.json
node journey.js docs/launch/final-20261126/e2e

# 4. Shrink the PNGs: lossless-looking 256-colour palette (Pillow ships with Streamlit)
uv run --locked python -c "from PIL import Image; import glob; [Image.open(f).convert('RGB').quantize(256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).save(f, optimize=True) for f in glob.glob('docs/launch/final-20261126/e2e/*.png')]"
```

Readiness was checked with `GET http://127.0.0.1:8000/api/v1/health`, which returned 200 with `provenance: demo_fixture`, and `GET http://127.0.0.1:8501/_stcore/health`.
Both processes were restarted fresh before the recorded run and stopped afterwards. Their logs showed no errors or warnings.

**Setup note: the env vars are effectively ignored.** The synthetic backend does not build its settings from the
process environment. `build()` calls `tests/e2e_offline/scenario.settings()`, which passes a fixed mapping to
`Settings.from_env(...)`. That mapping contains `tests/helpers.BASE_ENV` and the scenario's fixed test
`CII_SESSION_HMAC_KEY`. The script reads only `CII_ENVIRONMENT` (to refuse `production`) and `CII_API_REQUESTS_PER_MINUTE`
from the environment. As a result:
- the generated `CII_SESSION_HMAC_KEY` and the SEC identity vars above are not used;
- sessions are signed with a key that is public in the repository.

That is acceptable for a loopback-only demo. It is one more reason this backend must never be exposed beyond 127.0.0.1.

## Steps

Screenshots capture the whole scrollable main area at 1440 px wide: the viewport height is grown to the content height
only for the capture. Step 10 is the first phone viewport only. Full machine-readable observations are in `journey-result.json`.

| # | Step | Result | Screenshot | What was observed (visible labels quoted) |
|---|---|---|---|---|
| a | Landing / research dashboard and demo notice | **PASS** | `01-landing.png` | Sidebar chip **"Demo mode · synthetic data"**. Page chip **"Demo fixture · synthetic"**. Banner **"Demo mode. Synthetic demo data: invented issuers and documents, not SEC filings. Do not rely on anything on this page."** KPIs: Discovered issuers 2 · Research-ready 2 · Partial (tier B) 0 · Unavailable (tier C) 0 · Review required 0. "Latest catalogue refresh — · never", "Latest ingestion activity — · never". Research activity: Questions/Answered/Abstained/Refused/Failed all "Unavailable". System health: CII API "Operational"; Database "Down" ("Database is not configured in this deployment."); Retrieval index, Artifact storage, Chat model service, SEC EDGAR ingestion and Embedding service "Not checked". Footer: "Source: synthetic demo fixtures, not SEC filings." No login or passcode. |
| b | Visitor advisory (gate) and acceptance | **PASS** | `02-advisory.png` | Gate **"Before your first question"**. Banner "Read this first. Your question is sent to an external inference service. Do not enter personal, confidential or sensitive information." Chips "Version advisory.v1" and **"Draft — retention not yet verified"**. Processors: IIT inference services (Qwen3-8B chat, bge-small-en-v1.5 embeddings), Qdrant retrieval service, hosting/database/storage providers. Caption "Logging and retention behaviour has not yet been independently verified." "Accept and continue" stays disabled until the box "I have read this notice and accept this handling of the information I submit." is ticked. After that: "You have accepted this version of the advisory for this session." The backend recorded the acceptance; the research page later showed "Visitor advisory accepted (version advisory.v1) — view". |
| c1 | Issuer explorer: select an eligible issuer | **PASS** | `03-explorer.png` | "2 issuers match · 2 research-ready · 0/5 selected" changed to **"1/5 selected"** after picking "SYNTHETIC POLYMERS CORP · SYNP · CIK 0009990001" in "Companies for research". Sidebar: "Selected companies · 1/5 — 01 SYNTHETIC POLYMERS CORP SYNP" and "A question would cover 1 research-ready issuer(s)." The selection cap of 5 comes from the backend (`max_selected_issuers`). |
| c2 | Issuer detail | **PASS** | `04-issuer-detail.png` | "SYNTHETIC POLYMERS CORP", "CIK 0009990001 · Plastic Materials, Synth Resins & Nonvulcan Elastomers (SIC 2821)". Chips "Demo fixture · synthetic", "as of 2026-06-15 16:00 UTC", "A · Ready", "Core", "Research-ready · Indexed", "US-domiciled · Delaware". Warning "Availability Stale. The last availability check is older than the refresh window." Eligibility: "Core · decided by rule · rules 1.1.0-proposed — The rule that classified this issuer recorded no rationale text. Reason codes: SIC_DEFAULT_CORE". "Company Facts: partial — 7 of 21 required concepts present". "Ingestion: partial — 1 of 5 tracked filings indexed · last ingestion —". Form availability shows 10-K "Unknown", although that 10-K (filed 2026-02-20) is complete and indexed. Source references: **three outbound SEC link buttons for the invented CIK** (see D1). |
| d | Filings & evidence (10-K lineage) | **PASS** | `05-filings.png` | Opened through "Inspect filing lineage" → "Open in Filings & evidence". "5 filing(s) match". "SYNTHETIC POLYMERS CORP · 10-K · filed 2026-02-20". Chips "Processing: complete", "Index ready", "Original filing". Accession 0009990001-26-000010, primary document syn-20251231.htm. Original artifacts listed with SHA-256. Seven processing stages, all "succeeded" (retrieved → indexed). "XBRL Available · 8 fact(s) · taxonomy us-gaap". "25 canonical chunk(s)". **SEC links: PRESENT, not suppressed for synthetic data.** Buttons "Open on SEC.gov" (`https://www.sec.gov/Archives/edgar/data/9990001/000999000126000010/syn-20251231.htm`) and "Filing index" are shown, and the registry table has an "SEC link" column (see D1). |
| e | Research workspace: question, cited answer, evidence panel | **PASS** (mechanics); see D2 on answer content | `06-research-answer.png`, `06b-research-second-answer.png` | Scope "Selected companies only", chip "1. SYNTHETIC POLYMERS CORP", "1 selected by you · 0 added by most recent filing · cap 12." Six suggested questions were shown, all from the backend. **Q1** (the suggested question "How do the selected companies describe feedstock and raw-material cost exposure?") reached "Done" in about 5 s. Answer: chip **"Answered"**, "Evidence classes in this answer: 1 filing fact(s)", block **"FILING FACT · supported by cited filing text"** with text **"Item 8. [E1]"**, banner "Stale Availability. The availability data for this issuer is stale.", plus a run id. Evidence panel: "1 citation(s)…", "[E1] SYNTHETIC POLYMERS CORP · 10-K · filed 2026-02-20", **"Excerpt verified"**, "Filing text", locator "Item 8. Financial Statements and Supplementary Data", excerpt "Item 8.", and "Open on SEC.gov" (`…#item8`) and "Filing index" buttons. **Q2** was asked 65 s later because of the 1-question-per-minute limit. It was the topic LOCAL_DEVELOPMENT.md calls answerable: "What environmental permits and emissions monitoring do the selected companies describe?" Result: "Answered", FILING FACT "Demand for recovered solvents depends on construction activity, regional inventory levels and the pricing of solvent feedstocks. [E1]", locator "Item 1A. Risk Factors", "Excerpt verified". The picker "Show evidence for" switched between Q1 and Q2. |
| f1 | Financial analysis (metrics) | **PASS** | `07-financials.png` | Company prefilled from the selection. Banners "Calculated Not Adjusted. Calculated from reported XBRL line items; this is not the issuer's adjusted (non-GAAP) figure." and "Periods Not Computed. 101 metric-period combinations have no result (for example Revenue growth, fiscal year over prior fiscal year, FY2021: CALC_MISSING_INPUT)." Tab "Profitability & margins": Gross margin FY2025 **25.0%**, Net profit margin **10.0%**, Gross profit (reported) **$1.1B**, Net income attributable to parent **$456.7M**. Operating margin, EBITDA and Operating income show "No computable values for these periods." with "FY2025: Not computable: a required reported value is missing (CALC_MISSING_INPUT)." Historical table: Gross margin 25.0%, Operating cash-flow margin 15.3%, the rest "—". Chip "Calculated by the backend finance engine; the UI only formats and draws". |
| f2 | Company comparison (both synthetic issuers) | **PASS** (data); see D3/D4 on charts | `08-comparison.png` | Second issuer added in "Companies to compare (2–5)". Chips "Periods aligned", "Units consistent", "Currency consistent", "Comparable". Banner "Alignment Note. Each issuer uses its own latest period…" plus nine notes of the form "operating_margin_fy: CIK 0009990001 is not_computable (reasons: CALC_MISSING_INPUT); shown as such, not filled in." Both issuers use period end 2025-12-31. Table: Gross margin 25.0% / 25.0%; Net profit margin 10.0% / 10.0%; Total assets $9.0B / $4.5B; Operating margin, Total debt, Capex, Debt-to-equity and Current ratio "—". "Sources and reasons" lists accession and us-gaap concept per value. |
| g | System & data status | **PASS** | `09-status.png` | Chip "Degraded", "Checked just now", banner **"Overall status: degraded. Some components are degraded or have not been checked; see below."** Components: **CII API** "Operational", "The API process is answering." **Database** "Down", "Database is not configured in this deployment." **Chat model service**, **Embedding service**, **Retrieval index**, **Artifact storage** and **SEC EDGAR ingestion** are each "Not checked" with "\<X\> is configured; reachability is not probed by the status page." Last successful refresh: Catalogue "Never", Availability "Never", Ingestion "Never", SEC probe "Never". Ingestion jobs: Running 0, Queued 0, Failed (24 h) 0. "No processing failures reported." Readiness: **Embeddings "Not ready"** ("Model bge-small-en-v1.5 · 384 dimensions", "Chunks embedded: Unavailable of Unavailable", "The embedding service is configured; its reachability is not verified by this deployment."). **Vector index "Ready"** ("Schema not reported · points Unavailable", "A verified index is recorded as serving; vector-store reachability is not probed by this page."). **Retrieval "Ready"** ("Hybrid retrieval is configured over the recorded serving index; not probed by this page.", "Limits: 1 questions/min per visitor · 1 at a time."). These match `GET /api/v1/system/status` exactly. |
| — | Landing at phone viewport 390×844 | **PASS** (renders, no horizontal overflow); see D5 | `10-landing-mobile.png` | `scrollWidth` = `clientWidth` = 390. On first load the sidebar is **expanded and overlays the dashboard** (281 px of 390 px). The left part of the demo banner is covered: `elementFromPoint` at its left edge hits the sidebar. The sidebar's own chip "Demo mode · synthetic data" stays visible. |

**Console:** 0 console errors and 0 page errors during the journey. There were 2 console warnings, both at step f2, from
Vega: `WARN Domains that should be unioned has conflicting sort properties. Sort will be set to true.` (tied to D3).
A separate probe opened deep links such as `http://127.0.0.1:8501/comparison` directly. Each produced two
`404 /<page>/_stcore/host-config` and `/<page>/_stcore/health` console errors. These are Streamlit's base-path probe,
which then falls back to `/`; the page works, so this is framework noise and not an app defect. The journey itself navigated through the sidebar.

## Defects found

| ID | Severity | Step | Defect and reproduction |
|---|---|---|---|
| D1 | Medium-High (demo honesty) | c2, d, e | **Outbound SEC links are rendered for invented issuers in demo mode.** Start both processes as above, then open Issuer explorer → open SYNTHETIC POLYMERS CORP → **Source references** shows three link buttons: `https://data.sec.gov/submissions/CIK0009990001.json`, `https://data.sec.gov/api/xbrl/companyfacts/CIK0009990001.json` and `https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0009990001…`. On Filings & evidence, inspect 10-K 0009990001-26-000010 → **"Open on SEC.gov"** and **"Filing index"** point to `https://www.sec.gov/Archives/edgar/data/9990001/000999000126000010/…`. Research citations [E1] carry the same buttons (`…#item8`, `…#item1a`). The filing tables add an "SEC link" column. The backend's demo responses contain these URLs: `GET /api/v1/filings` returns `sec_document_url`/`sec_index_url` for 4 of the 7 synthetic filings. The UI check (`app/components/sec_links.py`) is purely structural and ignores `provenance: demo_fixture`. A visitor who clicks lands on the real sec.gov for a fictional company, which contradicts the page banner "not SEC filings". Nothing was clicked in this run. |
| D2 | Medium (critic caveat; expected with the non-LLM stand-in) | e | **Non-responsive quotes are labelled "Answered" / "FILING FACT" / "Excerpt verified".** Q1 (feedstock / raw-material cost exposure) was answered with the single "fact" **"Item 8."**. Q2 (environmental permits and emissions monitoring) was answered with a sentence about recovered-solvent demand. In both cases the retrieved chunk does contain relevant text further on: the Item 8 chunk's Note 1 mentions "stored raw materials" and "additive feedstocks". `SyntheticChatModel` simply returns the chunk's first sentence. The critic and citation check confirm that the quoted text occurs in the cited chunk, but nothing checks that it answers the question, so the outcome is "Answered". The cause is the stand-in model, but the result shows the guardrails would not catch a real model that quotes verbatim but irrelevant text. It also qualifies LOCAL_DEVELOPMENT.md's "Questions the synthetic filings can answer: environmental permits and emissions monitoring…": a cited answer is produced, but the displayed sentence does not address the question. |
| D3 | Medium (UI) | f2 | **Comparison bar charts draw both issuers in one row.** On Company comparison, choose both synthetic issuers. In "Gross margin, fiscal year" and "Net profit margin…", the two y-axis labels are drawn on top of each other and the bars overlap (`08-comparison.png`, chart section). A side probe adding "Total assets (reported)" to Chart metrics showed the same overlap with distinct values ($9.0B vs $4.5B), so the problem is not caused by ties. Every render logs the Vega warning quoted above. Likely location: `ranked_bars` in `app/components/charts.py` (bars and text layered with `y` sorted by `-x`); the cause was not confirmed. |
| D4 | Low (UI) | f2 | **The tie caption names the same issuer as highest and lowest:** "Gross margin, fiscal year: highest SYNTHETIC POLYMERS CORP, lowest SYNTHETIC POLYMERS CORP." The same happens for net profit margin (10.0% / 10.0%). `app/views/comparison.py` builds the caption from `idxmax`/`idxmin`, and both return the first row on a tie. |
| D5 | Medium (mobile UX) | phone | **At 390×844 the sidebar opens expanded and covers the landing page**, including most of the demo banner. `app/main.py` sets `initial_sidebar_state="expanded"`, so it is not "auto". The visitor has to collapse the sidebar before reading any page. |
| D6 | Low (content) | b | **Internal statement IDs are shown to visitors** in the advisory: "(statement what_is_sent_to_models)", "(statement network_metadata)", "(statement what_cii_stores)", "(statement no_account)". The IDs are in the backend `GET /api/v1/advisory` text, and the UI renders them verbatim. |
| D7 | Low (cosmetic) | f1 | Financial analysis single-period charts show the y-axis tick **"25.000000"** for gross margin, although the point label correctly reads 25.0%. Long y-axis titles are clipped, for example "…er (net income attributable to paren" and "…tributable to parent (reported), fisca". |
| D8 | Low (cosmetic) | c1, c2, d, e | The "SEC link" table column is too narrow ("Open on SE"), and rows without a verified link show the literal text **"None"**. The explorer button label is truncated to "Add most recent research-ready show…" at 1440 px. Grammar: "Limits: 1 questions per minute" and "1 questions/min per visitor". |

## Where the UI claims something this backend does not do or support (demo mode)

1. **"Your question is sent to an external inference service"** (advisory gate, hard-coded in `app/components/advisory.py`) and **"Your question is processed by an external inference provider"** (research caption, `app/views/research.py`). The processors list from the backend names "IIT inference services — Generate answers (Qwen3-8B chat model)…" and "Qdrant retrieval service". In this backend the question never leaves the process: the chat model is `SyntheticChatModel` (`synthetic-offline-no-model`), embeddings are deterministic fakes and Qdrant is an in-process fake. The claim errs on the side of over-warning, but it is inaccurate for demo mode.
2. The **status page and dashboard health** say "Chat model service / Embedding service / Retrieval index / SEC EDGAR ingestion / Artifact storage **is configured**; reachability is not probed…" and show "Model bge-small-en-v1.5 · 384 dimensions". None of these is a configured external service here; all are synthetic in-process stand-ins (fake SEC, fake 384-dim vectors, temp-dir storage). Only the global demo banner signals this, not the component cards.
3. **Status contradicts itself and the rest of the app.**
   - Embeddings show **"Not ready"** while Vector index and Retrieval show "Ready", and research answered successfully.
   - **"Last successful refresh: Never"** appears for Catalogue, Availability, Ingestion and SEC probe, and the dashboard says "Latest catalogue refresh — · never". Yet the startup pipeline ran discovery, availability, ingestion and indexing: issuer detail shows "Last availability check: 2026-06-15 12:00 ET", and the filing shows all seven stages "succeeded".
   - **Database "Down"** is shown in red even though in-memory storage is the intended demo design. That one card is what drives "Overall status: degraded".
4. **Answer labels:** "Answered" and "FILING FACT · supported by cited filing text" were shown for quotes that do not address the question (D2). The chip "Answers separate filing facts, calculations and model interpretation" holds structurally, but "supported" here only means the quote is present in the filing.

## Files

`01-landing.png`, `02-advisory.png`, `03-explorer.png`, `04-issuer-detail.png`, `05-filings.png`, `06-research-answer.png`,
`06b-research-second-answer.png`, `07-financials.png`, `08-comparison.png`, `09-status.png`, `10-landing-mobile.png`,
`journey.js` (the Playwright script as run), `journey-result.json` (per-step checks, extracted text, rendered outbound links, console output, hosts contacted).

## Follow-up in this session (after the journey)

| ID | Disposition |
|---|---|
| D1 | **Fixed** (`app/components/sec_links.py`, `app/main.py`): outbound SEC links are rendered only when the backend reports `service_mode = live`; demo data never links out. Tests: `tests/unit/test_ui_demo_links_and_captions.py`; `tests/e2e/test_hostile_content.py` now checks link validation with live data **and** that demo data renders no link at all. |
| D4 | **Fixed** (`app/components/charts.py` `extremes_caption`): a tie is reported as a tie; ranks name every issuer at the extreme. |
| D5 | **Fixed** (`app/main.py`): `initial_sidebar_state="auto"` (collapsed on phones). Not re-captured in a browser. |
| D8 (grammar) | **Fixed**: "1 question per minute" / "1 question/min". Column width, literal "None" and button truncation remain. |
| D2 | **Open — engineering finding.** The critic verifies that a quote exists in the cited chunk, not that it answers the question. A relevance check would need a semantic judgement (model or rubric); record for the M8 evaluation (factual correctness is human-graded under D-25). |
| D3, D6, D7, D8 (layout), D9 | **Open — UI backlog** (chart layering in `ranked_bars`, advisory statement ids from the backend text, chart tick format, column width, demo-mode wording of processors and status cards). None affects live data integrity. |
| Setup note (fixed public HMAC key in the synthetic backend) | By design for a loopback-only demo; the backend refuses `CII_ENVIRONMENT=production`. Must never be exposed beyond 127.0.0.1. |
