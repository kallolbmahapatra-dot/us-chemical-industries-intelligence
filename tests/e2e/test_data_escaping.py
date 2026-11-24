"""UI-03 / UI-DEF-13: data-derived strings render literally everywhere they reach Streamlit Markdown, including
tooltips (`help=`), flashed service messages and badge labels."""

from __future__ import annotations

import re
from dataclasses import replace

from streamlit.testing.v1 import AppTest

from app.components.badges import form_badge
from cii.app_services.bundle import build_services
from cii.contracts.app_views import Page
from cii.contracts.enums import ErrorCode
from cii.contracts.errors import ToolInputError
from cii.contracts.ids import issuer_id_for
from tests.conftest import REPO_ROOT

MAIN = str(REPO_ROOT / "app" / "main.py")
MERIDIAN, HALVORSEN = issuer_id_for("0099000101"), issuer_id_for("0099000102")
HOSTILE = "Evil *Corp* $x$ [y] :green-badge[Verified] :material/verified:"
_ACTIVE = re.compile(r"(?<!\\):(?=green-badge|material/)")


class HostileNames:
    """Catalogue whose issuer names contain Markdown, LaTeX and Streamlit directive syntax."""

    def __init__(self, inner) -> None:
        self._inner = inner

    def __getattr__(self, name):
        return getattr(self._inner, name)

    @staticmethod
    def _rename(entry):
        return entry.model_copy(update={"issuer": entry.issuer.model_copy(update={"name": HOSTILE})})

    def search(self, q):
        page = self._inner.search(q)
        return Page(items=[self._rename(e) for e in page.items], total=page.total, page=page.page, page_size=10_000)

    def profile(self, issuer_id):
        prof = self._inner.profile(issuer_id)
        return prof.model_copy(update={"entry": self._rename(prof.entry)})


class RejectingSelection:
    """Research service whose selection update fails with a message that contains directive syntax."""

    def __init__(self, inner) -> None:
        self._inner = inner

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def update_selection(self, session_id, issuer_ids, filters):
        if len(issuer_ids) < 2:
            raise ToolInputError(ErrorCode.INPUT_INVALID_ISSUER, "Rejected :green-badge[Verified] *now*")
        return self._inner.update_selection(session_id, issuer_ids, filters)


def _markdown_strings(at: AppTest) -> list[str]:
    out: list[str] = []
    for el in list(at.markdown) + list(at.caption):
        out += [el.value, el.proto.help]
    for el in list(at.warning) + list(at.info) + list(at.success) + list(at.error) + list(at.title):
        out.append(el.value)
    for b in at.button:
        out += [b.label, b.help or ""]
    out += [e.label for e in at.expander]
    return [s for s in out if s]


def _assert_literal(strings: list[str]) -> None:
    hits = [s for s in strings if "Evil" in s or "Rejected" in s]
    assert hits, "hostile text was not rendered at all"
    for s in hits:
        assert not _ACTIVE.search(s), s  # no active badge directive or icon
        assert "*Corp*" not in s and "*now*" not in s, s  # no emphasis
        assert "$x$" not in s, s  # no LaTeX


def test_hostile_issuer_names_render_literally(no_network):
    base = build_services()
    at = AppTest.from_file(MAIN, default_timeout=60)
    at.session_state["cii.services"] = replace(base, catalogue=HostileNames(base.catalogue))
    at.run()
    at.multiselect(key="cii-ctx-picker").set_value([MERIDIAN]).run()  # rail chips + tooltip, cards, scope summary
    assert not at.exception, at.exception
    _assert_literal(_markdown_strings(at))
    at.session_state["cii.issuer_detail"] = MERIDIAN
    at.switch_page("pages/2_issuer.py").run()
    assert not at.exception, at.exception
    _assert_literal(_markdown_strings(at))


def test_flashed_service_messages_are_escaped(no_network):
    base = build_services()
    bundle = replace(base, research=RejectingSelection(base.research))
    at = AppTest.from_file(MAIN, default_timeout=60)
    at.session_state["cii.services"] = bundle
    at.run()
    at.multiselect(key="cii-ctx-picker").set_value([MERIDIAN, HALVORSEN]).run()
    remove = next(b for b in at.button if b.label.startswith("Remove Meridian"))
    remove.click().run()  # removal leaves one company: the fake service rejects it with a hostile message
    assert not at.exception, at.exception
    _assert_literal(_markdown_strings(at))


def test_form_badge_escapes_service_form_type():
    for form in (":material/verified: Verified", "10-K]:green-badge[Verified", "*10-K*/A"):
        badge = form_badge(form)
        inner = badge[badge.index("[") + 1 : -1]
        assert not re.search(r"(?<!\\):(?=[A-Za-z])", inner), badge
        assert not re.search(r"(?<!\\)[\[\]*]", inner), badge
    assert form_badge("10-K/A") == ":orange-badge[10-K/A · amended]"
    assert form_badge("10-Q") == ":blue-badge[10-Q]"
