#!/usr/bin/env bash
# set_trace.sh <room|floor> - renew the MQTT harness with the trace for single-room tests of <room> (that room in
# full) or for the floor tests (every room, a short list). See make_iot.py (TRACE).
set -euo pipefail
H=$(cd "$(dirname "$0")" && pwd); E=$H/../../scripts/ebo.sh
SRV=${EBO_SERVER_PATH:-/Server 1}; W='C:\agentwork\ebo\cr'
cd "$H"; TRACE=$1 python3 make_iot.py
FL=$(python3 -c "import json;print(json.load(open('floor.json'))['cfg']['floor'])")
"$E" logon | tail -1
"$E" put "$FL-iot.xml" "$W\\$FL-iot.xml" >/dev/null
"$E" run "foreach (\$o in '$SRV/${FL}_IoT','$SRV/${FL}_IoT2','$SRV/${FL}_IoT3') { try { Log (Ws-Delete \$o) } catch { Log \"no \$o\" } }; Log (Ws-Import '$SRV' '$W\\$FL-iot.xml')" 300 | tail -2
