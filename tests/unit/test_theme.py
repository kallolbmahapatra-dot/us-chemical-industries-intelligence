"""Theme injection: static CSS only, reduced-motion override applied on request."""

from __future__ import annotations

from app.components import theme


def test_inject_theme_emits_static_css_and_reduced_motion_override(monkeypatch):
    captured: list[str] = []
    monkeypatch.setattr(theme.st, "html", lambda body, **_: captured.append(body))
    theme.inject_theme(reduce_motion=False)
    theme.inject_theme(reduce_motion=True)
    plain, reduced = captured
    assert plain.startswith("<style>") and plain.endswith("</style>")
    assert "--cii-glass-primary" in plain and "prefers-reduced-motion" in plain
    assert theme.REDUCE_MOTION_CSS.strip() not in plain
    assert theme.REDUCE_MOTION_CSS.strip() in reduced
