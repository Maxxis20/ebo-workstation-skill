#!/usr/bin/env bash
# set_trace.sh <test>[,<test>] - renew the MQTT harness on the server with the trace for those tests (D1 .. T11, ST1, ST2, `d`
# every D test, `t` every T test, `s` the stair tests). A small trace per test: a data group with PublishAllOnCOV publishes ALL its points
# on any change, and with models that move every cycle big groups flood the client (make_iot.py, confroom lesson).
# The point sets come from `python3 test.py all --record-trace` (trace_sets.json). Then: python3 test.py --live <test>
set -euo pipefail
H=$(cd "$(dirname "$0")" && pwd); E=$H/../../scripts/ebo.sh
W=${FIRE_WORK:-'C:\agentwork\ebo\fire'}
cd "$H"; TRACE=${1:?test name, d or t} python3 make_iot.py
SRV=${EBO_SERVER_PATH:-$(python3 -c "import json;print(json.load(open('effects.json'))['site']['server'])")}
F=$(python3 -c "import json;print(json.load(open('effects.json'))['site']['folder'])")
"$E" logon | tail -1
# the file copy fails now and then (the import then finds no file): copy and import again, twice at most
for try in 1 2 3; do
  [ "$try" = 1 ] || "$E" logon | tail -1          # a failed try can leave WorkStation logged off or in a dialog
  "$E" put "$F-iot.xml" "$W\\$F-iot.xml" >/dev/null || true
  DEL=""; for i in "" 2 3 4 5; do DEL+="try { Log (Ws-Delete '$SRV/${F}_IoT$i') } catch { }; "; done
  out=$("$E" run "${DEL}Log (Ws-Import '$SRV' '$W\\$F-iot.xml')" 600 2>&1 | tail -4)
  echo "$out" | grep -q "imported " && { echo "$out" | tail -1; exit 0; }
  echo "set_trace: try $try failed: $(echo "$out" | head -1)"
done
exit 1
