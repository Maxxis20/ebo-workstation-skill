#!/usr/bin/env bash
# deploy.sh [--only CR103] - build the conference room floor and put it on the EBO server, bound and running
# against the room models, with AHU01 (examples/ahu01, deployed first) as the floor's air handling unit.
#
#   1. generate the programs (Room, RoomSim, Floor), the objects, the MQTT harness, the pages
#   2. folder <floor> with the schedules and the floor program
#   3. ONE room made the normal way (programs loaded and compiled, pop-up, trend logs), exported as the template
#   4. the template copied for every room of rooms.json (clone.py: name, airflow limits, area), imported
#   5. every binding written into one Special export of the floor (ebox.py bind), the floor imported again
#   6. AHU01's three inputs bound to the floor (schedule request, pressure reset value, reset enable)
#   7. the MQTT harness (commands in, trace out)
# Env: EBO_SERVER_PATH (default /Server 1). Needs the ebo-workstation skill driver and a logged-on WorkStation.
set -euo pipefail
H=$(cd "$(dirname "$0")" && pwd); S=$H/../../scripts; E=$S/ebo.sh
SRV=${EBO_SERVER_PATH:-/Server 1}; W='C:\agentwork\ebo\cr'; T=$(mktemp -d)
ONLY=""; [ "${1:-}" = "--only" ] && ONLY="--only $2"
run(){ local o; o=$("$E" run "$1" "${2:-400}"); case "$o" in *EXC:*|*TIMEOUT*) printf '%s\n' "$o" | grep -v '^at ' | tail -12; echo "deploy: stopped at this step"; exit 1;; esac; printf '%s\n' "$o" | tail -2; }
cd "$H"
python3 make_room.py; python3 make_floor.py $ONLY; python3 make_iot.py
[ -f make_hmi.py ] && python3 make_hmi.py
FL=$(python3 -c "import json;print(json.load(open('floor.json'))['cfg']['floor'])")
FIRST=$(python3 -c "import json;print(json.load(open('floor.json'))['rooms'][0])")
"$E" run "New-Item -ItemType Directory -Force '$W' | Out-Null; Log 'dir'" 30 >/dev/null
for f in Room.aut RoomSim.aut Floor.aut Floor-objs.xml RoomLogs.xml "$FL-iot.xml" Popup.tgml Plan.tgml; do
  [ -f "$f" ] && "$E" put "$f" "$W\\$f" >/dev/null
done
"$E" logon | tail -1
"$E" run "Get-Process msedge -ea 0 | ? { \$_.MainWindowTitle -match 'Building Operation' } | % { [void]\$_.CloseMainWindow() }; Log 'WebStation closed'" 40 >/dev/null
run "Log ('Room: ' + (Fb-Check '$W\\Room.aut')); Log ('Sim: ' + (Fb-Check '$W\\RoomSim.aut')); Log ('Floor: ' + (Fb-Check '$W\\Floor.aut'))" 300
"$E" logon | tail -1
if [ -z "${RESUME_ROOM:-}" ]; then        # RESUME_ROOM=1: the floor folder and program are there, start at the room
run "foreach (\$o in '$SRV/$FL','$SRV/${FL}_IoT','$SRV/${FL}_IoT2','$SRV/${FL}_IoT3') { try { Log (Ws-Delete \$o) } catch { Log \"no \$o\" } }; Log (Ws-New '$SRV' 'Folder' '$FL'); Log (Ws-Import '$SRV/$FL' '$W\\Floor-objs.xml')" 300
run "Fb-Load '$SRV/$FL' 'Floor' '$W\\Floor.aut'" 400
else
run "Get-Process tam32 -ea 0 | Stop-Process -Force; try { Log (Ws-Delete '$SRV/$FL/$FIRST') } catch { Log 'no room yet' }" 120
fi
run "Log (Ws-New '$SRV/$FL' 'Folder' '$FIRST'); Fb-Load '$SRV/$FL/$FIRST' 'Room' '$W\\Room.aut'" 400
run "Fb-Load '$SRV/$FL/$FIRST' 'Sim' '$W\\RoomSim.aut'" 400
[ -f Popup.tgml ] && run "Gfx-Load '$SRV/$FL/$FIRST' 'Popup' '$W\\Popup.tgml'" 400
run "Log (Ws-Import '$SRV/$FL/$FIRST' '$W\\RoomLogs.xml'); Log (Ws-Export '$SRV/$FL/$FIRST' '$W\\template.xml' 'Special')" 300
"$E" get "$W\\template.xml" "$T/template.xml" >/dev/null
cp "$T/template.xml" "$H/.template.xml"
python3 clone.py "$T/template.xml" "$T/rooms.xml"
"$E" put "$T/rooms.xml" "$W\\rooms.xml" >/dev/null
run "Log (Ws-Delete '$SRV/$FL/$FIRST'); Log (Ws-Import '$SRV/$FL' '$W\\rooms.xml')" 600
[ -f Plan.tgml ] && run "Gfx-Load '$SRV/$FL' 'Plan' '$W\\Plan.tgml'" 400
run "Log (Ws-Export '$SRV/$FL' '$W\\floor-all.xml' 'Special')" 600
"$E" get "$W\\floor-all.xml" "$T/all.xml" >/dev/null
python3 make_binds.py > "$T/binds.json"
python3 "$S/ebox.py" bind "$T/all.xml" "$T/bound.xml" "$T/binds.json" "$SRV"
"$E" put "$T/bound.xml" "$W\\floor-bound.xml" >/dev/null
run "Log (Ws-Delete '$SRV/$FL'); Log (Ws-Import '$SRV' '$W\\floor-bound.xml')" 900
AB=$(python3 -c "
import json; b=json.load(open('floor.json'))['binds']['AHU']
print((',' if len(b) == 1 else '') + ','.join(\"@('%s','%s')\" % (p, t) for p, t in b))")   # one pair: @(,@(..))
run "Log (Ws-Bind '$SRV/AHU01/AHU' @($AB))" 400
SB=$(python3 -c "
import json; b=json.load(open('floor.json'))['binds']['AHU_SIM']
print((',' if len(b) == 1 else '') + ','.join(\"@('%s','%s')\" % (p, t) for p, t in b))")   # one pair: @(,@(..))
run "Log (Ws-Bind '$SRV/AHU01/SIM' @($SB))" 300
run "Log (Ws-Import '$SRV' '$W\\$FL-iot.xml')" 300
rm -rf "$T"
echo "deploy: done. Floor $SRV/$FL, rooms: $(python3 -c "import json;print(' '.join(json.load(open('floor.json'))['rooms']))")"
