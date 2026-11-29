"""One-command local bootstrap. Standard library only; requires Docker Compose."""

import argparse
import secrets
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KEYS = (
    "MARKETPLACE_DB_PASSWORD",
    "GATEWAY_DB_PASSWORD",
    "SECRET_KEY",
    "GATEWAY_API_TOKEN",
    "PAYMENT_SIGNING_KEY",
)


def prepare():
    path = ROOT / ".env"
    if not path.exists():
        # Exclusive creation avoids replacing another invocation's credentials.
        with path.open("x", encoding="utf-8") as stream:
            stream.write("# Generated local development secrets. Do not commit.\n")
            for key in KEYS:
                stream.write(f"{key}={secrets.token_hex(32)}\n")
        try:
            path.chmod(0o600)
        except OSError:
            pass
        print("Created .env with independent local secrets (values hidden).", flush=True)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", action="store_true", help="Generate .env only")
    args = parser.parse_args()
    prepare()
    if not args.prepare:
        result = subprocess.run(
            ["docker", "compose", "up", "--build", "--wait", "--wait-timeout", "180"], cwd=ROOT
        )
        if result.returncode:
            raise SystemExit(result.returncode)
        print("Marketplace ready: http://127.0.0.1:5000 | Logs: docker compose logs -f")


if __name__ == "__main__":
    main()
