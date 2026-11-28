"""System status notices an index activated after start-up, and never contradicts the research gate."""

from __future__ import annotations

from cii.app_services.status import ProviderConfiguration, SystemStatusService
from cii.contracts.app_views import ServiceMode

PROVIDERS = ProviderConfiguration(
    chat_configured=True,
    embeddings_configured=True,
    vector_store_configured=True,
    object_store_configured=True,
    object_store_writes_authorized=False,
    sec_egress_authorized=False,
    serving_index_known=False,  # what was true when the process started
)


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_an_index_activated_after_start_up_turns_chat_on_after_the_cache_window() -> None:
    serving = {"known": False}
    clock = Clock()
    status = SystemStatusService(
        PROVIDERS,
        mode=ServiceMode.live,
        database=None,
        monotonic=clock,
        cache_s=30.0,
        serving_index=lambda: serving["known"],
    )
    assert status.system_status().chat_available is False
    serving["known"] = True  # the bootstrap activated the serving index
    clock.now = 10.0
    assert status.system_status().chat_available is False  # still cached
    clock.now = 31.0
    assert status.system_status().chat_available is True


def test_a_failing_probe_means_not_serving() -> None:
    def broken() -> bool:
        raise RuntimeError("database down")

    status = SystemStatusService(
        PROVIDERS, mode=ServiceMode.live, database=None, serving_index=broken
    )
    assert status.system_status().chat_available is False


def test_status_reports_the_research_gate_reason_when_everything_else_looks_ready() -> None:
    status = SystemStatusService(
        PROVIDERS,
        mode=ServiceMode.live,
        database=None,
        serving_index=lambda: True,
        research_unavailable=(
            "Research chat is unavailable: the chat model's context window is not measured "
            "(CII_IIT_CHAT_MAX_CONTEXT_TOKENS)."
        ),
    )
    result = status.system_status()
    assert result.chat_available is False
    assert result.chat_unavailable_reason is not None
    assert "CII_IIT_CHAT_MAX_CONTEXT_TOKENS" in result.chat_unavailable_reason
