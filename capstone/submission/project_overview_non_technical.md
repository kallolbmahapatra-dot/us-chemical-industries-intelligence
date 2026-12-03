# Chemical Industries Intelligence (CII): project overview for non-technical readers

CII is a research assistant that answers questions about US chemical companies using only their official filings, and shows its work.

The formatted 7-page version, with diagrams and real screenshots, is `project_overview_non_technical.pdf`. Its source is `capstone/report/project_overview_non_technical.html`, and `node capstone/report/build_report.js project_overview_non_technical` rebuilds it.

---

## 1. What is this, in one minute?

Public companies in the United States must file detailed reports with the government regulator, the **SEC**. A company's annual report (called a **10-K**) can run to 200 pages. It describes what the company makes, the risks it faces and its financial results.

CII lets anyone ask a plain-English question about these reports and get a clear answer, where **every fact points to the exact page it came from**.

**A real example.** A student preparing a class presentation asks: *"Compare Dow and LyondellBasell on revenue, net income, operating margin and debt."* About 40 seconds later CII replies with:
* a short summary;
* a table of the figures: Dow's 2025 revenue was **$39,968 million** and LyondellBasell's **$30,153 million**;
* a plain statement of what it *could not* find (total debt);
* links that open the original reports on the SEC website.

Every number was calculated by the system from the companies' filed data, not guessed by an AI.

| Who it is for | Not financial advice |
|---|---|
| Students, analysts, researchers and anyone who needs trustworthy facts about chemical companies quickly. A person always stays in charge of the conclusions. | CII states facts from filings. It never says whether to buy or sell a share, predicts prices or gives personal financial advice. It politely refuses such requests. |

## 2. Before and after: the work CII saves

| The traditional way (by hand) | With CII |
|---|---|
| 1. Find each company's latest annual report on the SEC website | 1. Type the question once |
| 2. Scroll through 200+ pages to the financial statements | 2. CII has already read and organized the reports of 108 companies |
| 3. Copy the figures into a spreadsheet, checking the year and units | 3. Figures come from the SEC's own structured data, with year and units checked automatically |
| 4. Compute ratios (for example operating margin) with consistent formulas | 4. A calculator built into CII applies the same approved formulas every time |
| 5. Read the text sections for context (risks, strategy) | 5. CII finds the relevant passages in seconds |
| 6. Write down where every number came from | 6. Every sentence links to its source automatically |
| 7. Notice what is missing or inconsistent, which is easy to overlook | 7. CII says plainly what it could not find, and why |

**Time:** a few hours by hand, compared with under a minute for CII. CII's answer still needs a person's review, as any research would.

**Trust:** with CII, every answer comes with a **trace**, a step-by-step record of how it was produced.

**The journey of one question:** Ask a question → Find evidence → Analyse financial data → Verify calculations → Generate an answer → Inspect the trace.

This is a simplified view for readers. Inside, CII skips steps that are not needed: a refused question never reaches the later steps.

## 3. The technologies behind CII, explained simply

| Technology | What it is | Why CII uses it | Everyday analogy |
|---|---|---|---|
| SEC EDGAR | The US regulator's public library of company filings | The only source of facts | The official public records office |
| XBRL "Company Facts" | The SEC's machine-readable version of each company's reported figures | Exact figures with year and units | A barcode on every number |
| Financial calculator (CII's own engine) | Program code that computes margins and ratios with exact arithmetic and approved formulas | Numbers are never guessed | A calibrated calculator that refuses to divide apples by oranges |
| Qwen3-8B language model (hosted by IIT Kharagpur) | An AI model that reads text and writes fluent sentences | Plans the steps and words the answer | A fast writing assistant whose drafts are always fact-checked |
| BGE embeddings + Qdrant search | "Meaning fingerprints" of passages, plus keyword search | Finds the right passages in thousands of pages | A librarian who knows which page covers your topic |
| LangGraph | A framework for coordinating several AI "agents", each with one job | Keeps each step small, bounded and checkable | A project manager handing tasks to specialists |
| Safety checks (guardrails and critic) | Rules that block unsafe requests and remove sentences without proof | Trust and safety | An editor and a compliance officer reading every draft |
| Streamlit + FastAPI | The web page you use, and the service behind it | Works in any browser, also on a phone | The shop front and the back office |
| Supabase (PostgreSQL database + storage) | Where filings, figures and the record of every answer are kept | Nothing is lost; everything is traceable | A well-organized filing cabinet |
| Render (free hosting) | The internet service that runs the application | Available to anyone, at no cost | The building where the shop is open |

**The key design idea:** the AI model is good at language but can make things up. So in CII the AI **never** calculates a number and **never** has the last word. Calculations come from the financial calculator, and every sentence the AI writes is checked against the filings before you see it.

### Every morning: the daily SEC check

**Status:** built and tested. It starts running once the owner switches it on.

```text
06:00 every day: check the SEC → Anything new (filings or figures)?
    No  → note "checked" and do no extra work
    Yes → process only what is new (a new annual report or new figures)
          → check it and make it searchable
Problems are recorded and never shown as success.
```

It works like a librarian checking the new-arrivals shelf each morning:
* usually nothing is new, and the librarian notes "checked";
* when a new annual report or new figures arrive, only those are catalogued and shelved for readers;
* anything that went wrong goes in the logbook, not under the rug.

Until the daily check runs, CII shows when it last checked (section 6).

## 4. How the pieces fit together

The agents are **not** a fixed assembly line.

* **Safety gate** (policy gate) refuses unsafe or off-topic requests before the AI is used. A refused question goes straight to the answer.
* **Planner** decides what to look up.
* **Researcher** (executor) searches the filings and runs the financial calculator.
* **Writer** (synthesizer, the AI model) drafts the answer.
* **Checker** (critic) removes anything without proof, and can ask the writer for **one** rewrite.
* **Answer + record** (finalize) shows the answer and saves its trace.

Outside the application:
* the AI models are hosted by IIT Kharagpur;
* Qdrant holds 17,323 searchable passages from the companies' 10-K reports;
* the Supabase database holds the companies, their filings, 328,285 financial figures and the trace of every answer;
* SEC EDGAR is the source of all data. The operator refreshes the data from it; it is not fetched at every question.

## 5. A real worked example: Dow versus LyondellBasell, fiscal year 2025

This question was asked on the live system on 3 December 2026 (run `f7b6410d`).

| Measure (fiscal 2025) | Dow | LyondellBasell | What it means |
|---|---|---|---|
| Revenue (reported) | $39,968 m | $30,153 m | Total sales as filed with the SEC |
| Net income (reported) | −$2,444 m | −$738 m | Both companies made a loss in 2025 |
| Operating margin (operating income ÷ revenue) | *not available* | −1.4 % | Dow does not report the standard "operating income" figure, so CII does not invent one |
| Total debt | *not available* | *not available* | The required borrowing figures are not in the filed data |

**Checked against the SEC.** Each figure was compared with an independent table built directly from SEC data, without using CII's code. They all match.

**Careful with names.** "Operating margin" here uses the company's reported *operating income*, a standard (GAAP) accounting figure. It is **not** "EBIT" or any "adjusted" figure that companies publish themselves, and CII never relabels one as the other.

## 6. Why you can trust it, and where to be careful

**Built-in trust**
* Sources for every fact, with links to the SEC website.
* Numbers come from a calculator, not the AI.
* Proof-checking: sentences the filings do not support are removed, and quotations must appear word for word.
* Honest gaps: CII says "Not available, because…" instead of guessing.
* Tested against tricks. Twelve kinds of attack were tried, such as hidden instructions in a report, fake citations and mixed-up currencies, using an AI deliberately programmed to misbehave. All were stopped. One test exposed a weakness, which was fixed.

**Be careful**
* **Data freshness:** the last check for new filings was on 30 November 2026, more than 48 hours ago. Answers therefore show a notice that a newer filing might not be included yet.
* **Annual reports only:** quarterly reports are not yet searched.
* **Wording can vary:** the figures do not.
* **Speed:** 20–45 seconds per answer, and about a minute on the first visit after a quiet period.

**What a citation looks like.** The answer says: *"Dow's revenue in fiscal 2025 was USD 39,968.0 million (FY2025)." [E1]*. Clicking **[E1]** shows:
* **DOW INC. · Form 10-K · filed 2026-02-03**, accession 0001751788-26-000018;
* the calculation: *Revenues* as filed, USD 39,968,000,000, period 2025-01-01 to 2025-12-31;
* a sec.gov link to the original report.

**Glossary**

| Term | Meaning |
|---|---|
| SEC | U.S. Securities and Exchange Commission, the regulator that collects company filings |
| 10-K / 10-Q | A company's annual report and quarterly report |
| EDGAR | The SEC's online system where filings are published |
| XBRL | The computer-readable tags on the figures in a filing |
| Agent | An AI-assisted program with one specific job (plan, research, write, check) |
| Citation | A reference that shows where a statement came from |
| Trace | The step-by-step record of how one answer was produced |
| Operating margin | Operating income divided by revenue |
| GAAP / non-GAAP | Standard accounting figures, versus a company's own "adjusted" figures (CII uses only the standard ones) |

## 7. Where the project stands (3 December 2026)

| Item | Status |
|---|---|
| Live application | **Running**: cii-web.onrender.com, 108 chemical companies |
| Trace dashboard | **Running**: anyone can see how their own answers were produced |
| Accuracy of figures | **442 of 442** checked figures equal the SEC's data |
| Safety testing | **12 of 12** required attack types stopped, plus 7 extra; one weakness found and fixed |
| Automated tests | **6,809** tests pass |
| Data freshness | **Overdue** (last check 30 November): the first run of the daily SEC check refreshes it; a prepared, safe manual procedure also exists |
| Daily SEC check | **Built, tested and scheduled** for 06:00 India time every day (72 automated tests). It does its work once the owner adds the access keys; until then it stops safely and changes nothing. |
| Demo video | **Recorded**: 9 min 35 s of the live application, stored with the project files (`capstone/submission/demo/cii_capstone_demo.mp4`). The owner adds a Google Drive link. |

**Next steps**
1. Give the daily SEC check its access keys (owner), then confirm its first run.
2. Add quarterly and older annual reports.
3. Have people rate answer quality.

**Links (verified 3 December 2026)**
* Live application: https://cii-web.onrender.com
* Trace dashboard: https://cii-web.onrender.com/traces
* Source code: https://github.com/kallolbmahapatra-dot/us-chemical-industries-intelligence (private for now; the owner is making it public)
