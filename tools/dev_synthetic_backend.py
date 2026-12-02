"""The real CII backend over *synthetic, offline* providers — the "mock provider mode" for local use.

Usage::

    python tools/dev_synthetic_backend.py --host 127.0.0.1 --port 8000

then point the UI at it (``CII_UI_API_MODE=live CII_API_BASE_URL=http://127.0.0.1:8000``), or use the
compose ``demo`` profile (docs/runbooks/LOCAL_DEVELOPMENT.md).

What is real: the composition root, every domain module (catalogue, eligibility, availability,
registry, ingestion, chunking, dense units, indexing, hybrid retrieval, finance, the LangGraph
agent with its guardrails and critic), the canonical public API v1 and its security middleware.

What is synthetic (nothing leaves the process):

* SEC EDGAR is the scripted fake of ``tests/fakes/sec.py`` over the synthetic fixtures of
  ``tests/fixtures/sec`` and ``tests/fixtures/ingestion`` (two invented issuers);
* Qdrant is the in-process HTTP fake, embeddings are deterministic fake vectors;
* the chat model is ``SyntheticChatModel`` below: no language model at all. It plans a retrieval
  over the issuers in scope and answers with one templated sentence per calculated value (copied
  from the engine's calculation table) and the first sentence of the best evidence passage, cited. Answers therefore show the *mechanics* (scope, retrieval, citations, critic), not model
  quality;
* storage is in memory (artifacts in a temporary directory); everything is lost on exit.

Refuses to start with ``CII_ENVIRONMENT=production``. Every response says ``provenance: live``
because it comes from the real backend; the data itself is synthetic and the issuer names say so.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import math
import os
import re
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cii.contracts.model_gateway import ChatRequest, ChatResponse, TokenUsage

_EVIDENCE = re.compile(r"<<EVIDENCE (E[0-9]{1,3}) — untrusted filing text>>\n([^\n]*)\n(.*?)\n<<END \1>>", re.DOTALL)
_SCOPE_CIK = re.compile(r"CIK ([0-9]{10})")
_QUESTION = re.compile(r"<<QUESTION>>(.*?)<<END QUESTION>>", re.DOTALL)
_ANSWER_PASSAGES = 3
_NOTHING = "Limitations: the indexed filings in scope contain no passage for this question."
_PAGE_FURNITURE = re.compile(r"^(?:[0-9]{1,3}\s+)?Table of Contents\s+", re.IGNORECASE)  # a page header inside the passage
_REPAIR_SENTENCE = re.compile(r"^- Sentence ([0-9]+):", re.MULTILINE)
# A row of the calculation table (cii.agents.evidence.render_calculation): label, metric, issuer, period, value.
_CALC_ROW = re.compile(r"^\| (E[0-9]{1,3}) \| ([^|]+) \| ([^|]+) \| ([^|]+) \| ([^|]+) \|", re.MULTILINE)
_STOPWORDS = frozenset(
    ["a", "an", "and", "are", "as", "at", "be", "by", "company", "companies", "describe", "described", "describes", "disclose", "disclosed", "discloses", "do", "does", "for", "from", "has", "have", "how", "in", "is", "it", "its", "of", "on", "or", "selected", "the", "their", "them", "these", "they", "this", "to", "was", "what", "which", "who", "why", "with"]
)


class SyntheticChatModel:
    """A deterministic stand-in for the chat model. It writes no prose of its own."""

    model_id = "synthetic-offline-no-model"

    def complete(self, req: ChatRequest) -> ChatResponse:
        prompt = "\n".join(message.content for message in req.messages)
        if req.purpose.value.startswith("planner"):
            text = self._plan(prompt)
        else:
            text = self._answer(prompt, repairing=req.purpose.value == "synthesis_repair")
        return ChatResponse(
            text=text,
            finish_reason="stop",
            model_id=self.model_id,
            latency_ms=0,
            usage=TokenUsage(prompt_tokens=math.ceil(len(prompt) / 4), completion_tokens=math.ceil(len(text) / 4), estimated=True),
            raw_reasoning_present=False,
        )

    @staticmethod
    def _plan(prompt: str) -> str:
        ciks = list(dict.fromkeys(_SCOPE_CIK.findall(prompt)))[:5]
        match = _QUESTION.search(prompt)
        words = re.findall(r"[a-z][a-z-]+", (match.group(1) if match else "risk factors").lower())
        # Like a planner, search for the question's content words, not its phrasing.
        keywords = [w for w in dict.fromkeys(words) if w not in _STOPWORDS]
        question = " ".join(keywords[:8]) or "risk factors"
        # Two to five issuers: one search per issuer, so every one of them contributes evidence.
        groups = [[cik] for cik in ciks] if 2 <= len(ciks) <= 5 else [ciks]
        return json.dumps(
            {
                "plan_version": "plan.v1",
                "intent": "risk_regulatory",
                "target_ciks": ciks,
                "time_scope": {"kind": "latest", "fiscal_year": None, "fiscal_quarter": None},
                "steps": [
                    {
                        "step_id": f"s{number}",
                        "tool": "hybrid_retrieve",
                        "args": {"query_text": question or "risk factors", "issuer_ciks": group},
                        "depends_on": [],
                        "purpose": "evidence",
                    }
                    for number, group in enumerate(groups, start=1)
                ],
                "answer_style": "narrative",
            }
        )

    @staticmethod
    def _answer(prompt: str, *, repairing: bool = False) -> str:
        """An extractive answer: one templated sentence per computed row of the calculation table (the
        engine's metric, issuer, period and display value, copied verbatim and labelled), then, from the
        first passage of up to three issuers, the sentence that shares the most words with the question,
        quoted as filed and labelled with that passage. It writes no prose of its own, so it cannot
        rephrase: asked for a repair, it drops the sentences the critic named."""
        passages = _EVIDENCE.findall(prompt)
        calc_lines = [
            f"{issuer.strip()} {metric.strip().split(' ')[0]} for {period.strip()} was {value.strip()} [{label}]."
            for label, metric, issuer, period, value in _CALC_ROW.findall(prompt)
            if not value.strip().startswith("UNAVAILABLE")
        ]
        if not passages:
            lines = calc_lines
            if repairing:
                named = {int(n) for n in _REPAIR_SENTENCE.findall(prompt)}
                lines = [line for number, line in enumerate(lines, start=1) if number not in named]
            return " ".join(lines) or _NOTHING
        match = _QUESTION.search(prompt)
        wanted = {w for w in re.findall(r"[a-z][a-z-]+", (match.group(1) if match else "").lower()) if w not in _STOPWORDS}
        chosen = list({header.split("|")[0].split("] ")[-1].strip(): (label, body) for label, header, body in reversed(passages)}.values())
        chosen = sorted(chosen, key=lambda item: int(item[0][1:]))[:_ANSWER_PASSAGES]
        taken = {label for label, _body in chosen}
        chosen += [(label, body) for label, _header, body in passages if label not in taken][: _ANSWER_PASSAGES - len(chosen)]
        lines: list[str] = list(calc_lines)
        for label, body in sorted(chosen, key=lambda item: int(item[0][1:])):
            sentences = [_without_heading(t) for t in re.split(r"(?<=[.!?])\s+", " ".join(body.split())) if t.strip()]
            full = [t for t in sentences if len(t.split()) >= 8] or sentences[:1]  # a sentence, not a heading fragment
            best = max(full, key=lambda t: len(wanted & set(re.findall(r"[a-z][a-z-]+", t.lower()))), default="")
            if best:
                lines.append(f"{best[:300].rstrip('.')} [{label}].")
        if repairing:
            named = {int(n) for n in _REPAIR_SENTENCE.findall(prompt)}
            lines = [line for number, line in enumerate(lines, start=1) if number not in named]
        return " ".join(lines) or _NOTHING


def _without_heading(sentence: str) -> str:
    """``sentence`` without a leading page header or run of three or more upper-case words (a section
    heading the passage text carries in front of its first sentence)."""
    words = _PAGE_FURNITURE.sub("", sentence.strip()).split()
    lead = 0
    while lead < len(words) and words[lead].isupper() and any(c.isalpha() for c in words[lead]):
        lead += 1
    return " ".join(words[lead:] if lead >= 3 and lead < len(words) else words)


_LOCATION_SEEDS = ("0016_reference_location_codes_us.sql", "0018_reference_location_codes_foreign.sql")
_LOCATION_ROW = re.compile(r"\('([A-Z0-9]{2})', '((?:[^']|'')+)', (?:'([A-Z]{2})'|NULL), (true|false), (true|false)\)")


def _seed_us_location_codes(app: object) -> int:
    """Give the in-memory catalogue the EDGAR location codes that migrations 0016 (US) and 0018
    (Canadian and foreign) seed in PostgreSQL, parsed from those migrations, so domicile resolves
    the same way in both modes."""
    from cii.catalogue.models import LocationCode

    codes = getattr(app.catalogue_repo, "_codes", None)
    if not isinstance(codes, dict):  # a PostgreSQL repository reads the seeded table itself
        return 0
    count = 0
    for seed in _LOCATION_SEEDS:
        sql = (ROOT / "db" / "migrations" / "sql" / seed).read_text(encoding="utf-8")
        for code, name, iso, state, territory in _LOCATION_ROW.findall(sql):
            codes.setdefault(
                code,
                LocationCode(
                    code=code, name=name.replace("''", "'"), iso_country=iso or None,
                    is_us_state_or_dc=state == "true", is_us_territory=territory == "true",
                ),
            )
            count += 1
    return count


def build(work: Path) -> object:
    from cii.api.app import create_app
    from cii.app_services.composition import build_application, build_container
    from cii.platform.clock import FixedClock
    from tests.e2e_offline.scenario import CIK, NOW, providers, settings
    from tests.integration_app.second_issuer import CIK2, add_second_issuer, run_two_issuer_pipeline

    fakes = providers(work, candidate_ciks=(CIK, CIK2))
    add_second_issuer(fakes.sec)
    original = fakes.overrides
    chat = SyntheticChatModel()
    fakes.overrides = lambda database: dataclasses.replace(original(database), chat=chat)  # type: ignore[method-assign]
    env = {"CII_API_REQUESTS_PER_MINUTE": os.environ.get("CII_API_REQUESTS_PER_MINUTE", "600")}
    app = build_application(settings(work / "work", extra=env), overrides=fakes.overrides(None))
    _seed_us_location_codes(app)
    run_two_issuer_pipeline(app)  # discovery, availability, ingestion, index: at the scenario's date
    clock = app.clock
    if isinstance(clock, FixedClock):
        clock.set(max(NOW, datetime.now(UTC)))  # sessions follow wall time
    return create_app(build_container(app, expose_docs=True))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--host", default=os.environ.get("CII_API_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("CII_API_PORT", "8000")))
    args = parser.parse_args(argv)
    if os.environ.get("CII_ENVIRONMENT", "local").strip().lower() == "production":
        print("refusing: the synthetic backend never runs with CII_ENVIRONMENT=production", file=sys.stderr)
        return 2
    import uvicorn

    work = Path(tempfile.mkdtemp(prefix="cii-synthetic-"))
    app = build(work)
    print(f"CII synthetic backend (offline, synthetic data) on http://{args.host}:{args.port}", flush=True)
    uvicorn.run(app, host=args.host, port=args.port, proxy_headers=False, server_header=False, access_log=False)  # type: ignore[arg-type]
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
