#!/usr/bin/env bash
# Verify the actual Compose entrypoint and resolve the announcement on loopback.
set -euo pipefail
cd "$(dirname "$0")"
export FERELIX_MDNS_ADDRESS=127.0.0.1 FERELIX_MDNS_PORT=18659
override=$(mktemp)
compose=(docker compose -p "ferelix-discovery-test-$$" -f compose.discovery.yml -f "$override")
cleanup() {
    if (( $? != 0 )); then "${compose[@]}" logs discovery; fi
    "${compose[@]}" down -v --timeout 1
    rm -f "$override"
}
trap cleanup EXIT
cat > "$override" <<'YAML'
services:
  discovery:
    network_mode: none
    restart: "no"
YAML

"${compose[@]}" up -d
"${compose[@]}" exec -T discovery /app/.venv/bin/python - <<'PY'
from queue import Queue

from zeroconf import IPVersion, ServiceBrowser, ServiceStateChange, Zeroconf

found = Queue()

def on_change(name, state_change, **kwargs):
    if state_change == ServiceStateChange.Added:
        found.put(name)

service = "_ferelix._tcp.local."
with Zeroconf(interfaces=["127.0.0.1"], ip_version=IPVersion.V4Only) as client:
    browser = ServiceBrowser(client, service, handlers=[on_change])
    info = client.get_service_info(service, found.get(timeout=10))
    assert info and info.parsed_addresses() == ["127.0.0.1"] and info.port == 18659, info
    print(info.name, info.parsed_addresses(), info.port)
PY
