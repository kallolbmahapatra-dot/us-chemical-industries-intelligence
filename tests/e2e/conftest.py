from __future__ import annotations

from types import SimpleNamespace

import pytest

from tests.ui_support import all_text, make_client, new_app  # noqa: F401  (all_text re-exported for tests)


@pytest.fixture
def env() -> SimpleNamespace:
    client, mock, clock = make_client()
    return SimpleNamespace(client=client, mock=mock, clock=clock)


@pytest.fixture
def app(env):
    at = new_app(env.client)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at
