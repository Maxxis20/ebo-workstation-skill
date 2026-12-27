#!/usr/bin/env bash
# set_trace.sh <test>[,<test>] - renew the MQTT harness on the server with the trace for those tests (1 .. 16, s1 s2 s3
# the stages, all). One MQTT client per trace group, each group
# published whole every 10 s (make_iot.py); a small set per test keeps every group at 40 points at most. The point sets
# come from `python3 test.py all --record-trace` (trace_sets.json). Then: python3 test.py --live <test>
# Env: EBO_SERVER_PATH (default from heatpumps.json); EBO_DRIVER (default: the skill's ebo.sh).
set -euo pipefail
H=$(cd "$(dirname "$0")" && pwd); E=${EBO_DRIVER:-$H/../../scripts/ebo.sh}
W='C:\agentwork\ebo\hpp'
cd "$H"; TRACE=${1:?test number, s1, s2, s3 or all} python3 make_iot.py
SRV=${EBO_SERVER_PATH:-$(python3 -c "import json;print(json.load(open('heatpumps.json'))['site']['server'])")}
F=$(python3 -c "import json;print(json.load(open('heatpumps.json'))['site']['folder'])")
"$E" logon | tail -1
"$E" put "$F-iot.xml" "$W\\$F-iot.xml" >/dev/null
del(){ printf "try { Log (Ws-Delete '%s') } catch { Log 'no %s' }; " "$1" "$1"; }
"$E" run "$(del "$SRV/${F}_IoT")$(del "$SRV/${F}_IoT2")$(del "$SRV/${F}_IoT3")$(del "$SRV/${F}_IoT4")Log (Ws-Import '$SRV' '$W\\$F-iot.xml')" 600 | tail -2
