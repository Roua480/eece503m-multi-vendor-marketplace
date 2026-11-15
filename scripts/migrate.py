"""Generate a revision using running Compose DBs and a writable source bind mount."""

import argparse
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("service", choices=("marketplace", "gateway"))
    parser.add_argument("message", help="Human-readable migration description")
    args = parser.parse_args()
    command = ["docker", "compose", "run", "--rm", "--no-deps", "--volume", f"{ROOT}:/app"]
    # On Linux, preserve the invoking developer's file ownership. Windows bind
    # mounts do not use POSIX IDs and the unprivileged image user can write them.
    if hasattr(os, "getuid"):
        command.extend(["--user", f"{os.getuid()}:{os.getgid()}"])
    command.extend(["--entrypoint", "python", args.service, "-m", "alembic"])
    if args.service == "gateway":
        command.extend(["-n", "gateway"])
    command.extend(["revision", "--autogenerate", "-m", args.message])
    subprocess.run(command, cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
