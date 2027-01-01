#!/usr/bin/env bash
# deploy_add.sh CR109 [...] - add rooms (no argument: reload the floor program, its bindings, the plan and the
# harness from the generators, e.g. after a point rename) to a deployed floor WITHOUT touching the others: their set values, override
# states and trend history stay. The new rooms are copied from an existing room (its folder exported as template),
# bound and imported; the floor program is regenerated for the new room count and reloaded with its operator values
# carried over (keep_values.py) and its bindings written again; the plan page and the MQTT harness are renewed.
# The rooms must be in rooms.json. Env: EBO_SERVER_PATH (default /Server 1).
set -euo pipefail
H=$(cd "$(dirname "$0")" && pwd); S=$H/../../scripts; E=$S/ebo.sh
SRV=${EBO_SERVER_PATH:-/Server 1}; W='C:\agentwork\ebo\cr'; T=$(mktemp -d); NEW=$(echo "$*" | tr ' ' ',')
run(){ local o; o=$("$E" run "$1" "${2:-400}"); case "$o" in *EXC:*|*TIMEOUT*) printf '%s\n' "$o" | grep -v '^at ' | tail -12; echo "deploy_add: stopped at this step"; exit 1;; esac; printf '%s\n' "$o" | tail -2; }
cd "$H"
OLD=$(python3 -c "import json;print(','.join(json.load(open('floor.json'))['rooms']))")
python3 make_room.py >/dev/null
python3 make_floor.py --only "$OLD${NEW:+,$NEW}"; python3 make_iot.py; [ -f make_hmi.py ] && python3 make_hmi.py >/dev/null
FL=$(python3 -c "import json;print(json.load(open('floor.json'))['cfg']['floor'])"); SRC=${OLD%%,*}
for f in Floor.aut "$FL-iot.xml" Plan.tgml; do [ -f "$f" ] && "$E" put "$f" "$W\\$f" >/dev/null; done
"$E" logon | tail -1
run "Log ('Floor: ' + (Fb-Check '$W\\Floor.aut'))" 300
"$E" logon | tail -1
# the new rooms from an existing one (none given: only the floor program, plan and harness are reloaded)
if [ -n "$NEW" ]; then
run "Log (Ws-Export '$SRV/$FL/$SRC' '$W\\template.xml' 'Special')" 300
"$E" get "$W\\template.xml" "$T/template.xml" >/dev/null
python3 clone.py "$T/template.xml" "$T/new.xml" "$NEW"
python3 - "$T/new.xml" "$T/newb.xml" <<PY
import json, subprocess, sys
fj = json.load(open("floor.json")); new = "$NEW".split(",")
pairs = [p for r in new for p in fj["binds"]["rooms"][r]]
pb = json.load(open("popup_binds.json")) if __import__("os").path.exists("popup_binds.json") else {}
base = f"{fj['cfg']['server']}/{fj['cfg']['floor']}"
for r in new:
    for n, t in pb.items():
        link = t.startswith("link:"); t = t[5:] if link else t
        pairs.append([f"{fj['cfg']['floor']}/{r}/Popup", n, f"{base}/{r}/{t}" + ("/" if link else "")])
fl = fj["cfg"]["floor"] + "/"
json.dump([[o[len(fl):] if o.startswith(fl) else o, p, t] for o, p, t in pairs], open("$T/nb.json", "w"))
PY
python3 "$S/ebox.py" bind "$T/new.xml" "$T/newb.xml" "$T/nb.json" "$SRV/$FL"
"$E" put "$T/newb.xml" "$W\\new-rooms.xml" >/dev/null
run "Log (Ws-Import '$SRV/$FL' '$W\\new-rooms.xml')" 600
fi
# the floor program: values out, reload, values and bindings back
run "Log (Ws-Export '$SRV/$FL/Floor' '$W\\floor-old.xml' 'Special')" 300
"$E" get "$W\\floor-old.xml" "$T/floor-old.xml" >/dev/null
# FRESH=1: delete the old program before the load. Needed after a public signal was renamed in an export file
# (the program text kept the old name): a load into that object fails on Save with "Parameter pathEnd cannot be null".
[ "${FRESH:-0}" = 1 ] && run "Log (Ws-Delete '$SRV/$FL/Floor')" 300
run "Fb-Load '$SRV/$FL' 'Floor' '$W\\Floor.aut'" 400
run "Log (Ws-Export '$SRV/$FL/Floor' '$W\\floor-new.xml' 'Special')" 300
"$E" get "$W\\floor-new.xml" "$T/floor-new.xml" >/dev/null
python3 keep_values.py "$T/floor-old.xml" "$T/floor-new.xml" "$T/floor-kept.xml"
python3 -c "
import json; fj=json.load(open('floor.json')); fl=fj['cfg']['floor']
print(json.dumps([[o.replace(fl + '/', '', 1), p, t] for o, p, t in fj['binds']['Floor']]))" > "$T/fb.json"
python3 "$S/ebox.py" bind "$T/floor-kept.xml" "$T/floor-bound.xml" "$T/fb.json" "$SRV/$FL"
"$E" put "$T/floor-bound.xml" "$W\\floor-bound.xml" >/dev/null
run "Log (Ws-Delete '$SRV/$FL/Floor'); Log (Ws-Import '$SRV/$FL' '$W\\floor-bound.xml')" 400
# Deleting the floor program drops every binding that pointed INTO it (seen: the plan showed "--" for all floor
# values): the rooms' schedule and outdoor inputs and AHU01's three inputs are bound again; the plan and the harness
# are renewed below.
F="$SRV/$FL/Floor"
for r in $(echo "$OLD${NEW:+,$NEW}" | tr ',' ' '); do
  run "Log (Ws-Bind '$SRV/$FL/$r/Room' @(,@('Sched','$F/Sched/Sched_Eff')))" 300
  run "Log (Ws-Bind '$SRV/$FL/$r/Sim' @(@('OT','$F/Env/OT'),@('RH_Base','$F/Env/RH_Base'),@('CO2_Out','$F/Env/CO2_Out')))" 300
done
run "Log (Ws-Bind '$SRV/AHU01/AHU' @(@('Time_Schedule','$F/Sched/AHU_Request'),@('Supply_Pressure_Ext','$F/Reset/P_Reset_SP'),@('Pressure_Reset_En','$F/Reset/Reset_Active')))" 400
run "Log (Ws-Bind '$SRV/AHU01/SIM' @(,@('Floor_Damper','$F/Agg/Damper_Avg')))" 300
# the plan page (same bind names keep their bindings; the new rooms' names are bound) and the harness
if [ -f Plan.tgml ]; then
  # the Graphics Editor's first start of a session can outlast Gfx-Load's wait: close it and call once more
  o=$("$E" run "Gfx-Load '$SRV/$FL' 'Plan' '$W\\Plan.tgml'" 400)
  case "$o" in *EXC:*|*TIMEOUT*) "$E" run 'Get-Process SE.Graphics.Editor -ea 0 | Stop-Process -Force' 60 >/dev/null
    run "Gfx-Load '$SRV/$FL' 'Plan' '$W\\Plan.tgml'" 400;; *) printf '%s\n' "$o" | tail -2;; esac
  run "Log (Ws-Export '$SRV/$FL/Plan' '$W\\plan.xml' 'Special')" 300
  "$E" get "$W\\plan.xml" "$T/plan.xml" >/dev/null
  python3 make_binds.py | python3 -c "
import json,sys; fl=json.load(open('floor.json'))['cfg']['floor']
print(json.dumps([[o.replace(fl + '/', '', 1), p, t] for o, p, t in json.load(sys.stdin) if o == fl + '/Plan']))" > "$T/pb.json"
  python3 "$S/ebox.py" bind "$T/plan.xml" "$T/planb.xml" "$T/pb.json" "$SRV/$FL"
  "$E" put "$T/planb.xml" "$W\\plan-bound.xml" >/dev/null
  run "Log (Ws-Delete '$SRV/$FL/Plan'); Log (Ws-Import '$SRV/$FL' '$W\\plan-bound.xml')" 400
fi
run "foreach (\$o in '$SRV/${FL}_IoT','$SRV/${FL}_IoT2','$SRV/${FL}_IoT3') { try { Log (Ws-Delete \$o) } catch { Log \"no \$o\" } }; Log (Ws-Import '$SRV' '$W\\$FL-iot.xml')" 300
rm -rf "$T"
echo "deploy_add: added $NEW; floor now $(python3 -c "import json;print(' '.join(json.load(open('floor.json'))['rooms']))")"
