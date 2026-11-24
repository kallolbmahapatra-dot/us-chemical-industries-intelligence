"""Architecture and security boundaries (ADR-0004, M §3, K T-08) enforced by static checks."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from tests.conftest import REPO_ROOT

APP = REPO_ROOT / "app"
CII = REPO_ROOT / "cii"

# Network, database, vector-store and model client libraries never imported by the UI or the demo services.
FORBIDDEN_LIBS = {
    "requests",
    "httpx",
    "urllib3",
    "aiohttp",
    "psycopg",
    "psycopg2",
    "sqlalchemy",
    "qdrant_client",
    "openai",
    "anthropic",
    "boto3",
    "botocore",
    "langchain",
    "socket",
    "http.client",
    "urllib.request",
    "ftplib",
    "smtplib",
    "subprocess",
}


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module)
    return names


def _py(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*.py") if "__pycache__" not in p.parts)


@pytest.mark.parametrize("path", _py(APP), ids=lambda p: str(p.relative_to(REPO_ROOT)))
def test_ui_imports_only_app_services_and_contracts(path):
    for name in _imports(path):
        if name.startswith("cii"):
            assert name.startswith(("cii.app_services.api", "cii.app_services.bundle", "cii.contracts")), (
                f"{path.name} imports {name}: the UI may use only cii.app_services (api/bundle) and cii.contracts"
            )
            assert not name.startswith("cii.app_services.demo"), "UI must not depend on demo internals"


@pytest.mark.parametrize("path", _py(APP) + _py(CII), ids=lambda p: str(p.relative_to(REPO_ROOT)))
def test_no_network_database_or_model_clients(path):
    for name in _imports(path):
        root = name.split(".")[0]
        assert name not in FORBIDDEN_LIBS and root not in FORBIDDEN_LIBS, f"{path.name} imports {name}"


@pytest.mark.parametrize("path", _py(CII / "contracts"), ids=lambda p: p.name)
def test_contracts_import_nothing_else_from_cii(path):
    for name in _imports(path):
        if name.startswith("cii."):
            assert name.startswith("cii.contracts"), f"{path.name} imports {name}"


def test_no_unsafe_html_and_st_html_only_for_static_markup():
    for path in _py(APP):
        text = path.read_text(encoding="utf-8")
        assert "unsafe_allow_html=True" not in text, path
        assert "unsafe_allow_javascript" not in text, path
        if "st.html(" in text:
            assert path.name in {"theme.py", "shell.py"}, f"st.html used in {path.name}"
    shell = (APP / "components" / "shell.py").read_text(encoding="utf-8")
    assert re.findall(r"st\.html\(([^)]*)\)", shell) == ["BRAND_HTML"]  # a module-level constant
    theme = (APP / "components" / "theme.py").read_text(encoding="utf-8")
    assert re.findall(r"st\.html\(([^)]*)\)", theme) == ['f"<style>{css}</style>"']


def test_stylesheets_survive_html_sanitization_and_respect_reduced_motion():
    css = "".join(p.read_text(encoding="utf-8") for p in sorted((APP / "theme").glob("*.css")))
    # DOMPurify drops a <style> element whose text contains tag-like sequences (e.g. raw inline SVG).
    assert not re.search(r"<[/A-Za-z!]", css)
    assert "@media (prefers-reduced-motion: reduce)" in css
    for variant in ("glass-primary", "glass-secondary", "glass-elevated", "glass-accent"):
        assert f"st-key-cii-{variant}" in css
    assert "--cii-glass-input" in css
    tokens = (APP / "theme" / "tokens.css").read_text(encoding="utf-8")
    for token in ("#F7F5FA", "#5145CD", "#8065E8", "#A5B4FC", "#202033", "#72758A"):
        assert token in tokens


def test_streamlit_config_hardening():
    cfg = (REPO_ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8")
    for line in (
        "enableXsrfProtection = true",
        "gatherUsageStats = false",
        'showErrorDetails = "none"',
        "headless = true",
    ):
        assert line in cfg
    assert "file_uploader" not in "".join(p.read_text(encoding="utf-8") for p in _py(APP))


def test_no_secrets_or_credentials_in_sources():
    pattern = re.compile(r"(api[_-]?key|secret|password|token)\s*=\s*['\"][^'\"]{6,}", re.IGNORECASE)
    for path in _py(APP) + _py(CII):
        assert not pattern.search(path.read_text(encoding="utf-8")), path


def test_streamlit_pinned_exactly():
    pyproject = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert '"streamlit==1.66.1"' in pyproject
