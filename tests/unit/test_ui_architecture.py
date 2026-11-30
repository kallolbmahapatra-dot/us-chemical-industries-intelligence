"""Boundaries and security rules for app/, enforced statically.

* The UI/backend boundary is the HTTP API: ``app`` imports nothing from ``cii`` and opens no connection itself
  except through ``app/api/http_backend.py``.
* Pages and components reach the backend only through ``CiiApiClient`` and the typed wire models of the shared
  ``api_contract`` package (never its route table).
* No ``unsafe_allow_html``; no credential names; no third-party hosts in the theme or Streamlit config.
"""

from __future__ import annotations

import ast
import re
import tomllib
from pathlib import Path

import pytest

from tests.ui_support import REPO_ROOT

APP = REPO_ROOT / "app"
CONTRACT = REPO_ROOT / "api_contract"
PY_FILES = sorted(p for p in APP.rglob("*.py"))
# The shared contract package ships with the UI, so the UI's source rules apply to it as well.
UI_AND_CONTRACT_FILES = PY_FILES + sorted(CONTRACT.rglob("*.py"))

NETWORK_LIBS = {
    "requests", "urllib3", "aiohttp", "psycopg", "psycopg2", "sqlalchemy", "qdrant_client", "openai", "anthropic",
    "boto3", "botocore", "socket", "http.client", "urllib.request", "ftplib", "smtplib", "subprocess", "websockets",
}
# Only these modules may be imported by pages and components from app.api / api_contract (the client's surface).
ALLOWED_API_IMPORTS = {"app.api.client", "api_contract.models", "app.api.errors"}


def imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module)
            found.update(f"{node.module}.{a.name}" for a in node.names)
    return found


def _is(module: str, name: str) -> bool:
    return module == name or module.startswith(name + ".")


def test_app_never_imports_the_backend_package():
    offenders = [str(p.relative_to(REPO_ROOT)) for p in PY_FILES if any(_is(m, "cii") for m in imports(p))]
    assert not offenders, offenders


def test_only_the_http_backend_opens_connections():
    allowed = {APP / "api" / "http_backend.py"}
    offenders = []
    for p in PY_FILES:
        mods = imports(p)
        if any(_is(m, lib) for m in mods for lib in NETWORK_LIBS):
            offenders.append(("network lib", str(p.relative_to(REPO_ROOT))))
        if any(_is(m, "httpx") for m in mods) and p not in allowed:
            offenders.append(("httpx", str(p.relative_to(REPO_ROOT))))
    assert not offenders, offenders


@pytest.mark.parametrize("folder", ["views", "components"])
def test_pages_and_components_use_only_the_client_surface(folder):
    offenders = []
    for p in sorted((APP / folder).glob("*.py")):
        for m in imports(p):
            surface = _is(m, "app.api") or _is(m, "api_contract")
            if surface and not any(_is(m, ok) or m in ("app.api", "api_contract") for ok in ALLOWED_API_IMPORTS):
                offenders.append((p.name, m))
    assert not offenders, offenders


def test_views_never_touch_runtime_or_config_directly():
    for p in sorted((APP / "views").glob("*.py")):
        mods = imports(p)
        assert not any(_is(m, "app.runtime") or _is(m, "app.config") for m in mods), p.name


def test_no_unsafe_html_and_no_page_config_outside_main():
    for p in UI_AND_CONTRACT_FILES:
        text = p.read_text(encoding="utf-8")
        assert "unsafe_allow_html" not in text, p
        if p.name != "main.py":
            assert "set_page_config" not in text, p


def test_no_credentials_or_provider_settings_in_app_source():
    # A secret-looking name assigned a string literal, or a provider credential variable read from the environment.
    assigned = re.compile(r"\b\w*(api_?key|secret|password|token|bearer)\w*\s*(:\s*\w+\s*)?=\s*[\"'][^\"']{6,}[\"']", re.IGNORECASE)
    provider_env = re.compile(r"CII_(IIT|QDRANT|DATABASE|SUPABASE)_\w*")
    for p in UI_AND_CONTRACT_FILES:
        text = p.read_text(encoding="utf-8")
        assert not assigned.search(text), (p.name, assigned.search(text).group(0)[:60])
        assert not provider_env.search(text), (p.name, provider_env.search(text).group(0))


def test_streamlit_config_is_hardened_and_loads_no_third_party_resources():
    cfg = tomllib.loads((REPO_ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
    assert cfg["server"]["enableXsrfProtection"] is True and cfg["server"]["headless"] is True
    assert cfg["browser"]["gatherUsageStats"] is False and cfg["client"]["showErrorDetails"] == "none"
    assert cfg["server"]["maxUploadSize"] <= 1 and cfg["runner"]["magicEnabled"] is False
    for face in cfg["theme"]["fontFaces"]:
        assert face["url"].startswith("app/static/fonts/"), face
    raw = (REPO_ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8")
    assert "googleapis" not in raw and "http://" not in raw and "https://" not in raw


def test_static_directory_contains_only_self_hosted_fonts_and_their_licences():
    files = [p for p in (APP / "static").rglob("*") if p.is_file()]
    assert files and all(p.suffix in (".woff2", ".txt") for p in files)
    assert all(p.stat().st_size < 100_000 for p in files)


def test_stylesheets_have_no_external_resources_and_no_tag_like_text():
    for css in sorted((APP / "theme").glob("*.css")):
        text = css.read_text(encoding="utf-8")
        assert "@import" not in text and not re.search(r"url\(\s*[\"']?(https?:)?//", text), css.name
        # st.html drops a <style> element containing tag-like text, which silently removes the whole theme (UI-03)
        assert "<" not in text, css.name


def test_ui_has_no_file_upload_widget_and_no_unbounded_polling_in_pages():
    for p in sorted((APP / "views").glob("*.py")) + sorted((APP / "components").glob("*.py")):
        text = p.read_text(encoding="utf-8")
        assert "file_uploader" not in text and "while True" not in text, p.name
        assert "time.sleep" not in text, p.name


def test_entry_point_documents_the_boundary():
    text = (APP / "main.py").read_text(encoding="utf-8")
    assert "imports nothing from ``cii``" in text


def test_navigation_is_streamlits_own_sidebar_navigation():
    # Hand-drawn st.page_link entries leave the drawer open over the page after a tap on a phone; only Streamlit's
    # own sidebar navigation closes it. The sidebar also starts closed on a phone ("auto"), never forced open.
    text = (APP / "main.py").read_text(encoding="utf-8")
    assert 'position="sidebar"' in text and 'position="hidden"' not in text
    assert 'initial_sidebar_state="auto"' in text and "st.page_link(" not in text


def test_brand_assets_are_local_inert_svg_outside_the_public_static_directory():
    # st.logo serves these through Streamlit's media endpoint; app/static stays fonts-only (see the test above).
    files = sorted((APP / "theme" / "brand").glob("*"))
    assert [p.name for p in files] == ["cii-wordmark-dark.svg", "cii-wordmark-light.svg"]
    for p in files:
        # The SVG namespace declaration is an identifier, not a fetched resource; nothing else may name a host.
        text = p.read_text(encoding="utf-8").lower().replace('xmlns="http://www.w3.org/2000/svg"', "")
        assert "<script" not in text and "href" not in text and "http://" not in text and "https://" not in text, p.name
        assert "foreignobject" not in text and not re.search(r"\son\w+\s*=", text), p.name
        assert p.stat().st_size < 4_000


def test_the_composer_is_pinned_and_the_chat_is_the_default_page():
    # st.chat_input pins to the bottom of the viewport only when it is called outside every container, i.e. at
    # module level of the page. Inside a column or container it renders inline and scrolls away.
    research = (APP / "views" / "research.py").read_text(encoding="utf-8")
    assert re.search(r"^typed = st\.chat_input\(", research, flags=re.MULTILINE)
    main = (APP / "main.py").read_text(encoding="utf-8")
    assert re.search(r'st\.Page\("views/research\.py"[^)]*default=True', main)
    assert not re.search(r'st\.Page\("views/dashboard\.py"[^)]*default=True', main)
