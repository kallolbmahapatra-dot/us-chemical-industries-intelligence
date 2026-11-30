"""Sectioners (H §1.2-§1.3): dispatch by form family and document role.

``sectionize`` returns a ``SectioningResult`` whose sections tile the normalized document's
content blocks. Unsupported forms (anything that is not a 10-K, 10-Q or 8-K primary document, an
EX-99 or an EX-13) raise ``PARSE_UNSUPPORTED_FORMAT``.
"""

from __future__ import annotations

from collections.abc import Sequence

from cii.contracts.enums import ErrorCode, FormFamily
from cii.ingestion.errors import parse_error
from cii.ingestion.models import DocumentRole, NormalizedDocument, SectioningResult
from cii.ingestion.sectioners.common import SECTIONER_NAME, SECTIONER_VERSION
from cii.ingestion.sectioners.current import sectionize_current
from cii.ingestion.sectioners.exhibits import sectionize_ex13, sectionize_ex99
from cii.ingestion.sectioners.periodic import sectionize_periodic


def sectionize(
    doc: NormalizedDocument,
    *,
    form_family: FormFamily,
    role: DocumentRole,
    expected_items: Sequence[str] = (),
) -> SectioningResult:
    if not doc.content_blocks:
        raise parse_error(
            ErrorCode.PARSE_EMPTY_DOCUMENT,
            "The document contains no text after normalization.",
            reason="no_content_blocks",
        )
    if role is DocumentRole.exhibit_99:
        return sectionize_ex99(doc)
    if role is DocumentRole.exhibit_13:
        return sectionize_ex13(doc)
    if form_family is FormFamily.form_10k:
        return sectionize_periodic(doc, quarterly=False)
    if form_family is FormFamily.form_10q:
        return sectionize_periodic(doc, quarterly=True)
    if form_family is FormFamily.form_8k:
        return sectionize_current(doc, expected_items=expected_items)
    raise parse_error(
        ErrorCode.PARSE_UNSUPPORTED_FORMAT,
        "No sectioner exists for this form.",
        reason="unsupported_form_family",
        form_family=form_family.value,
    )


__all__ = ["SECTIONER_NAME", "SECTIONER_VERSION", "sectionize"]
