#!/usr/bin/env bash
# Make the local Tapas twin (make up in a worktree of Tapas at powershift's commit) behave like powershift for Nova
# (docs/plans/nova-in-tapas.md, Phase 4I; docs/tapas-laptop.md). Safe to run again; run it after every `make up`.
#
#   scripts/tapas-twin.sh            settings, laptop data network, test accounts
#   NOVA_TWIN_NO_DATA_ALLOW=1 scripts/tapas-twin.sh
#                                    the same, but pods may NOT reach the laptop data services (the policy proof)
#
# What it does, over the twin's Helm release:
#   - path mode on an apps host, Keycloak the only sign-in (local sign-in off), idle stop may be Off, the container
#     template offered, sizes small 1/2Gi, medium 2/4Gi, large 4/16Gi, app card pictures on (what powershift shows a
#     signed-in person; its public /api/openapi.json lists the picture route);
#   - networkPolicy.egress.allowClusterCIDRs = exactly the laptop data services' addresses, each a /32;
#   - the twin's k3s container joined to the data network (the addresses pods reach);
#   - the test accounts in Keycloak, passwords in ~/.config/nova/twin/ (0600), never printed.
# Until powershift's own Helm values come (Phase 4G), these are the settings its API shows.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
PY=${NOVA_PY:-$here/../.venv/bin/python}
[ -x "$PY" ] || PY=$HOME/source/practice-hub/.venv/bin/python
TWIN=${NOVA_TWIN_DIR:-$HOME/source/tapas-twin}
PASSWORDS=${NOVA_TWIN_PASSWORDS:-$HOME/.config/nova/twin}
[ -f "$TWIN/.dev/kind.env" ] || { echo "no twin at $TWIN: run JAVO_KEYCLOAK=1 JAVO_HTTP_PORT=8090 JAVO_KEYCLOAK_PORT=8091 make up there" >&2; exit 1; }
# shellcheck disable=SC1091
. "$TWIN/.dev/kind.env"
export KUBECONFIG="$TWIN/.dev/kubeconfig"
case "$JAVO_HTTP_PORT" in 8080 | 9980 | 11434) echo "refusing port $JAVO_HTTP_PORT" >&2; exit 1 ;; esac

"$here/laptop-data.sh" attach

cidrs='[]'
if [ -z "${NOVA_TWIN_NO_DATA_ALLOW:-}" ]; then
  cidrs="[$(for a in $("$here/laptop-data.sh" addrs); do printf '"%s/32",' "$a"; done | sed 's/,$//')]"
fi

values=$(umask 077; mktemp)
trap 'rm -f "$values"' EXIT
cat >"$values" <<YAML
sizes:
  - {name: small, displayName: Small, cpu: "1", memory: 2Gi}
  - {name: medium, displayName: Medium, cpu: "2", memory: 4Gi}
  - {name: large, displayName: Large, cpu: "4", memory: 16Gi}
defaultSize: small
customSize:
  enabled: false
containerImages:
  enabled: true
  allowedRegistries: []
networkPolicy:
  egress:
    allowClusterCIDRs: $cidrs
config:
  auth:
    local:
      enabled: false
  urls:
    mode: path
  idleStop:
    defaultMinutes: 0
    minMinutes: 10
    maxMinutes: 10080
    allowOff: true
  api:
    docs:
      enabled: false
  thumbnails:
    enabled: true
YAML

helm upgrade javo "$TWIN/deploy/helm/javo" --namespace javo-system --reuse-values -f "$values" \
  --force-conflicts --wait --timeout 4m >/dev/null
echo "twin settings applied; pods may reach: $cidrs"

"$PY" "$here/tapas-twin-users.py" "$TWIN" "$JAVO_KEYCLOAK_PORT" "$PASSWORDS"
echo "twin: http://javo.localhost:$JAVO_HTTP_PORT (apps on http://apps.localhost:$JAVO_HTTP_PORT), API port $JAVO_API_PORT"
