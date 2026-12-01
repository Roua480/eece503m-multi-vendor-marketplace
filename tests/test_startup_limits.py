"""Validate real Waitress settings, including pre-application upload bounds."""

from types import SimpleNamespace

import pytest
from waitress.adjustments import Adjustments
from waitress.parser import HTTPRequestParser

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
    assert settings.max_request_body_size == limit + start.BODY_FRAMING_ALLOWANCE + 1
    assert settings.inbuf_overflow > settings.max_request_body_size
    assert settings.max_request_header_size == 32768
    assert settings.connection_limit == 100 and settings.channel_timeout == 30
    assert settings.channel_request_lookahead == 0 and not settings.expose_tracebacks


def test_unknown_startup_service_never_starts_server(monkeypatch):
    monkeypatch.setattr(start.sys, "argv", ["start.py", "unknown"])
    monkeypatch.setattr("waitress.serve", lambda *args, **kwargs: pytest.fail("unexpected startup"))
    with pytest.raises(SystemExit, match="Choose marketplace or gateway"):
        start.main()


def parse_wire_body(limit, body, *, chunked=False, chunk_size=16384):
    """Exercise pinned Waitress with real wire bytes, including chunk overhead."""
    framing = (
        b"Transfer-Encoding: chunked" if chunked else b"Content-Length: " + str(len(body)).encode()
    )
    wire = b"PUT / HTTP/1.1\r\nHost: localhost\r\n" + framing + b"\r\n\r\n"
    if chunked:
        for offset in range(0, len(body), chunk_size):
            chunk = body[offset : offset + chunk_size]
            wire += f"{len(chunk):x}\r\n".encode() + chunk + b"\r\n"
        wire += b"0\r\n\r\n"
    else:
        wire += body
    parser = HTTPRequestParser(Adjustments(max_request_body_size=start.transport_body_limit(limit)))
    offset = 0
    while offset < len(wire) and not parser.completed:
        consumed = parser.received(wire[offset : offset + 65536])
        assert consumed > 0
        offset += consumed
    return parser


@pytest.mark.parametrize("limit", [65536, 3145728])
@pytest.mark.parametrize("chunked", [False, True])
def test_real_waitress_accepts_full_payload_with_declared_or_chunked_framing(limit, chunked):
    body = b"x" * limit
    parser = parse_wire_body(limit, body, chunked=chunked)
    assert parser.completed and parser.error is None
    assert parser.headers["CONTENT_LENGTH"] == str(limit)
    assert parser.get_body_stream().read() == body
    parser.close()


@pytest.mark.parametrize("limit", [65536, 3145728])
@pytest.mark.parametrize("chunked", [False, True])
def test_real_waitress_still_bounds_wire_body_and_framing(limit, chunked):
    parser = parse_wire_body(
        limit, b"x" * (limit + start.BODY_FRAMING_ALLOWANCE + 1), chunked=chunked
    )
    assert parser.error.code == 413
    parser.close()


def test_excessive_small_chunk_framing_is_rejected_even_with_small_payload():
    parser = parse_wire_body(65536, b"x" * 30000, chunked=True, chunk_size=1)
    assert parser.error.code == 413
    parser.close()
