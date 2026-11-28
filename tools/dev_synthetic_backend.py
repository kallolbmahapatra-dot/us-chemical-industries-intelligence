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
  over the issuers in scope and answers with the first sentence of the best evidence passage,
  cited. Answers therefore show the *mechanics* (scope, retrieval, citations, critic), not model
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

_EVIDENCE = re.compile(r"<<EVIDENCE (E[0-9]{1,3}) — untrusted filing text>>\n[^\n]*\n(.*?)\n<<END \1>>", re.DOTALL)
_SCOPE_CIK = re.compile(r"CIK ([0-9]{10})")
_QUESTION = re.compile(r"<<QUESTION>>(.*?)<<END QUESTION>>", re.DOTALL)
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
            text = self._answer(prompt)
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
        return json.dumps(
            {
                "plan_version": "plan.v1",
                "intent": "risk_regulatory",
                "target_ciks": ciks,
                "time_scope": {"kind": "latest", "fiscal_year": None, "fiscal_quarter": None},
                "steps": [
                    {
                        "step_id": "s1",
                        "tool": "hybrid_retrieve",
                        "args": {"query_text": question or "risk factors", "issuer_ciks": ciks},
                        "depends_on": [],
                        "purpose": "evidence",
                    }
                ],
                "answer_style": "narrative",
            }
        )

    @staticmethod
    def _answer(prompt: str) -> str:
        found = _EVIDENCE.search(prompt)
        if found is None:
            return "Limitations: the indexed filings in scope contain no passage for this question."
        label, body = found.group(1), " ".join(found.group(2).split())
        sentence = re.split(r"(?<=[.!?])\s", body, maxsplit=1)[0][:300].rstrip(".")
        return f"{sentence} [{label}]."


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
