#!/usr/bin/env bash
set -euo pipefail
release=${1:?Missing commit SHA}
digest=${2:?Missing archive checksum}
[[ "$release" =~ ^[0-9a-f]{40}$ && "$digest" =~ ^[0-9a-f]{64}$ ]]

umask 077
home=/home/ec2-user/souq
state=/var/lib/souq-deploy
install -d -m 0700 "$state"
exec 9>"$state/deploy.lock"
flock -x 9
if [[ -f "$state/current" && "$(cat "$state/current")" == "$release" ]]; then
  curl --fail --silent --show-error --max-time 10 --resolve 16.16.214.26.sslip.io:443:127.0.0.1 https://16.16.214.26.sslip.io/healthz
  exit 0
fi

stage="$(mktemp -d "$state/release.XXXXXX")"
trap 'rm -rf -- "$stage"' EXIT
aws s3 cp "s3://souq-demo-releases-698448791613/releases/$release.tar.gz" \
  "$stage/release.tar.gz" --region eu-north-1 --only-show-errors
printf '%s  %s\n' "$digest" "$stage/release.tar.gz" | sha256sum --check
tar -xzf "$stage/release.tar.gz" -C "$stage"
rm "$stage/release.tar.gz"

# Preserve production proxy trust within the dedicated Compose bridge.
python3 - "$stage/scripts/start.py" <<'PY'
from pathlib import Path
import sys

path = Path(sys.argv[1])
source = path.read_text()
marker = "        expose_tracebacks=False,"
if source.count(marker) != 1 or "trusted_proxy=" in source:
    raise SystemExit("Review the upstream server settings before deploying")
proxy_settings = (
    '\n        trusted_proxy="172.29.77.1" if service == "marketplace" else None,'
    '\n        trusted_proxy_headers={"x-forwarded-for", "x-forwarded-proto"}'
    ' if service == "marketplace" else set(),'
)
path.write_text(source.replace(marker, marker + proxy_settings))
PY

compose=(docker compose --project-name eece503m-marketplace --project-directory "$stage"
  --env-file "$home/.env" -f "$stage/compose.yaml" -f "$home/hosting.yaml")
cd "$stage"
"${compose[@]}" build marketplace gateway
for name in marketplace gateway; do
  "${compose[@]}" exec -T "$name-db" pg_dump -Fc -U "$name" "$name" > "$stage/$name.dump"
done
# Keep the last pre-deploy backups outside the source tree.
for name in marketplace gateway; do
  mv "$stage/$name.dump" "$state/$name.before-deploy.dump"
done
"${compose[@]}" up -d --no-build --wait --wait-timeout 150
curl --fail --silent --show-error --max-time 10 --resolve 16.16.214.26.sslip.io:443:127.0.0.1 https://16.16.214.26.sslip.io/healthz
printf '%s\n' "$release" > "$state/current.tmp"
mv "$state/current.tmp" "$state/current"

previous="$(readlink "$state/active" || true)"
ln -sfn "$stage" "$state/active"
trap - EXIT
if [[ "$previous" =~ ^/var/lib/souq-deploy/release\.[[:alnum:]]{6}$ && "$previous" != "$stage" ]]; then
  rm -rf -- "$previous"
fi
