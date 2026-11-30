"""Container entry point: migrate, optionally seed, then run a single WSGI process."""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    service = sys.argv[1]
    command = [sys.executable, "-m", "alembic"]
    if service == "gateway":
        command.extend(["-n", "gateway"])
    elif service != "marketplace":
        raise SystemExit("Choose marketplace or gateway")
    subprocess.run([*command, "upgrade", "head"], cwd=ROOT, check=True)
    if service == "gateway":
        from gateway import create_app

        app, port = create_app(), 5001
        body_limit = 64 * 1024
    else:
        from marketplace import create_app
        from marketplace.product_images import MAX_UPLOAD_BYTES

        app, port = create_app(), 5000
        body_limit = MAX_UPLOAD_BYTES
        if os.environ.get("ALLOW_DEMO_SEED") == "true":
            from marketplace.seed import seed

            with app.app_context():
                seed()
    from waitress import serve

    serve(
        app,
        host="0.0.0.0",
        port=port,
        threads=4,
        expose_tracebacks=False,
        # Reject oversized bodies at the transport layer, before Flask/CSRF or
        # decoder work. Keep accepted bodies below the private temp-file spill
        # threshold; the bounded number of connections also bounds input RAM.
        max_request_body_size=body_limit,
        inbuf_overflow=body_limit + 64 * 1024,
        max_request_header_size=32 * 1024,
        connection_limit=100,
        channel_timeout=30,
        channel_request_lookahead=0,
    )


if __name__ == "__main__":
    main()
