"""Validate real Waitress settings, including pre-application upload bounds."""

from types import SimpleNamespace

import pytest
from waitress.adjustments import Adjustments

from scripts import start


@pytest.mark.parametrize(
    "service,limit,port", [("marketplace", 3 * 1024 * 1024, 5000), ("gateway", 64 * 1024, 5001)]
)
def test_startup_bounds_transport_before_application_and_keeps_bodies_below_spill_threshold(
    monkeypatch, service, limit, port
):
    app = object()
    seen = []
    monkeypatch.setattr(start.sys, "argv", ["start.py", service])
    monkeypatch.delenv("ALLOW_DEMO_SEED", raising=False)
    monkeypatch.setattr(
        start.subprocess, "run", lambda *args, **kwargs: SimpleNamespace(returncode=0)
    )
    monkeypatch.setattr(f"{service}.create_app", lambda: app)

    def serve(actual_app, **kwargs):
        assert actual_app is app
        settings = Adjustments(**kwargs)  # Validate names/types against real Waitress.
        seen.append(settings)

    monkeypatch.setattr("waitress.serve", serve)
    start.main()
    (settings,) = seen
    assert settings.port == port and settings.threads == 4
    assert settings.max_request_body_size == limit
    assert settings.inbuf_overflow > limit
    assert settings.max_request_header_size == 32768
    assert settings.connection_limit == 100 and settings.channel_timeout == 30
    assert settings.channel_request_lookahead == 0 and not settings.expose_tracebacks


def test_unknown_startup_service_never_starts_server(monkeypatch):
    monkeypatch.setattr(start.sys, "argv", ["start.py", "unknown"])
    monkeypatch.setattr("waitress.serve", lambda *args, **kwargs: pytest.fail("unexpected startup"))
    with pytest.raises(SystemExit, match="Choose marketplace or gateway"):
        start.main()
