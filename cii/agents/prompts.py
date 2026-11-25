"""Prompt files and refusal templates (I §12).

Every prompt file starts with a YAML front matter block holding ``id``, ``version`` and
``purpose``; the body follows. ``PromptTemplate.ref`` is ``{id}@{version}#{sha256}`` where the hash
is the SHA-256 of the file bytes, recorded in ``query_run.prompt_versions`` (I §12).

Rendering replaces ``{{name}}`` placeholders only (never ``str.format``: prompt bodies contain JSON
braces). A missing or unexpected placeholder value is an error, so a template change cannot
silently drop the evidence or the question. Rendered values are inserted verbatim; untrusted text
reaches a prompt only through the evidence renderer, which wraps it in delimiters.

``RefusalTemplates`` loads ``prompts/refusal/templates.v1.yaml`` (texts aligned with
``docs/evaluation/gold_answers_policy.json``); messages and suggestions are bounded to 300
characters so that they fit ``ErrorPayload.user_message`` and ``RefusalInfo``.

Everything is loaded eagerly at construction, so a missing or malformed file fails at composition
time, not in the middle of a run.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import yaml

DEFAULT_PROMPT_ROOT: Final = Path(__file__).resolve().parents[2] / "prompts"

PROMPT_FILES: Final[dict[str, str]] = {
    "system.base": "system/base.v1.md",
    "policy.scope_classifier": "policy/scope_classifier.v1.md",
    "planner.planner": "planner/planner.v1.md",
    "planner.planner_repair": "planner/planner_repair.v1.md",
    "synthesis.P1": "synthesis/P1.v1.md",
    "synthesis.P2": "synthesis/P2.v1.md",
    "synthesis.P3": "synthesis/P3.v1.md",
    "synthesis.repair": "synthesis/repair.v1.md",
}
REFUSAL_FILE: Final = "refusal/templates.v1.yaml"
TEMPLATE_TEXT_MAX: Final = 300

_PLACEHOLDER = re.compile(r"\{\{([a-z_][a-z0-9_]*)\}\}")
_FRONT_MATTER = re.compile(r"\A---\n(?P<meta>.*?)\n---\n(?P<body>.*)\Z", re.DOTALL)


class PromptError(ValueError):
    """A prompt file is missing, malformed, or rendered with the wrong values."""


@dataclass(frozen=True, slots=True)
class PromptTemplate:
    id: str
    version: str
    purpose: str
    body: str
    sha256: str

    @property
    def ref(self) -> str:
        return f"{self.id}@{self.version}#{self.sha256}"

    @property
    def placeholders(self) -> frozenset[str]:
        return frozenset(_PLACEHOLDER.findall(self.body))

    def render(self, **values: str) -> str:
        expected = self.placeholders
        missing = expected - values.keys()
        extra = values.keys() - expected
        if missing or extra:
            raise PromptError(
                f"prompt {self.id}: missing {sorted(missing)}, unexpected {sorted(extra)}"
            )
        return _PLACEHOLDER.sub(lambda match: values[match.group(1)], self.body).strip()


def _parse(raw: bytes, expected_id: str, source: str) -> tuple[dict[str, object], str]:
    text = raw.decode("utf-8").replace("\r\n", "\n")
    match = _FRONT_MATTER.match(text)
    if match is None:
        raise PromptError(f"{source}: missing front matter")
    meta = yaml.safe_load(match.group("meta"))
    if not isinstance(meta, dict):
        raise PromptError(f"{source}: front matter is not a mapping")
    for key in ("id", "version", "purpose"):
        if not isinstance(meta.get(key), str) or not meta[key]:
            raise PromptError(f"{source}: front matter needs a non-empty {key}")
    if meta["id"] != expected_id:
        raise PromptError(f"{source}: front matter id does not match {expected_id}")
    return meta, match.group("body")


def load_prompt(path: Path, expected_id: str) -> PromptTemplate:
    try:
        raw = path.read_bytes()
    except OSError:
        raw = None
    if raw is None:
        raise PromptError(f"prompt file for {expected_id} is not readable")
    meta, body = _parse(raw, expected_id, path.name)
    return PromptTemplate(
        id=str(meta["id"]),
        version=str(meta["version"]),
        purpose=str(meta["purpose"]),
        body=body,
        sha256=hashlib.sha256(raw).hexdigest(),
    )


class PromptLibrary:
    """The I §12 prompt files, loaded and hashed once."""

    def __init__(self, root: Path = DEFAULT_PROMPT_ROOT) -> None:
        self._prompts = {
            prompt_id: load_prompt(root / relative, prompt_id)
            for prompt_id, relative in PROMPT_FILES.items()
        }

    def get(self, prompt_id: str) -> PromptTemplate:
        try:
            return self._prompts[prompt_id]
        except KeyError:
            error = PromptError(f"unknown prompt {prompt_id}")
        raise error


@dataclass(frozen=True, slots=True)
class RefusalTemplate:
    key: str
    message: str
    suggestion: str | None


class RefusalTemplates:
    """Deterministic refusal, clarification and abstention texts (I §12)."""

    def __init__(self, root: Path = DEFAULT_PROMPT_ROOT) -> None:
        path = root / REFUSAL_FILE
        try:
            raw = path.read_bytes()
        except OSError:
            raw = None
        if raw is None:
            raise PromptError("refusal templates are not readable")
        document = yaml.safe_load(raw.decode("utf-8"))
        if not isinstance(document, dict) or document.get("id") != "refusal.templates":
            raise PromptError("refusal templates: id must be refusal.templates")
        version = document.get("version")
        templates = document.get("templates")
        if not isinstance(version, str) or not isinstance(templates, dict) or not templates:
            raise PromptError("refusal templates: version and templates are required")
        self.id = "refusal.templates"
        self.version = version
        self.sha256 = hashlib.sha256(raw).hexdigest()
        self._templates: dict[str, RefusalTemplate] = {}
        for key, entry in templates.items():
            if not isinstance(entry, dict) or not isinstance(entry.get("message"), str):
                raise PromptError(f"refusal template {key}: message is required")
            message = " ".join(entry["message"].split())
            suggestion = entry.get("suggestion")
            if suggestion is not None:
                if not isinstance(suggestion, str):
                    raise PromptError(f"refusal template {key}: suggestion must be text")
                suggestion = " ".join(suggestion.split())
            if len(message) > TEMPLATE_TEXT_MAX or (suggestion and len(suggestion) > TEMPLATE_TEXT_MAX):
                raise PromptError(f"refusal template {key}: text longer than {TEMPLATE_TEXT_MAX}")
            self._templates[str(key)] = RefusalTemplate(str(key), message, suggestion)

    @property
    def ref(self) -> str:
        return f"{self.id}@{self.version}#{self.sha256}"

    def keys(self) -> list[str]:
        return sorted(self._templates)

    def get(self, key: str) -> RefusalTemplate:
        template = self._templates.get(key)
        if template is None:
            raise PromptError(f"unknown refusal template {key}")
        return template


__all__ = [
    "DEFAULT_PROMPT_ROOT",
    "PROMPT_FILES",
    "PromptError",
    "PromptLibrary",
    "PromptTemplate",
    "RefusalTemplate",
    "RefusalTemplates",
    "load_prompt",
]
