#!/usr/bin/env bash
# deploy.sh [--stage S1|S2|S3|S4] [--only A11,B32] [--check-only] - build the apartment block on the EBO server,
# bound and running against the plant models.
#
#   --stage S1  site clock, substation (Sub + SubSim), building program, ONE apartment (the first of apartments.json)
#   --stage S2  .. S3: all apartments of apartments.json (S3 = S2: water and DHW are in the same programs)
#   --stage S4  (default) all apartments and the three extract fans
#
# First deploy (no folder <site> yet):
#   1. generate every program (make_*.py), the harness and logs (make_iot.py), the pages (make_hmi.py)
#   2. Fb-Check every .aut in the editor started alone (the compiler's own message); stop on the first failure
#   3. folder <site>: programs Site, Bldg, Substation/Sub, Substation/SubSim, Fan<x>/Fan, Fan<x>/FanSim, pages
#   4. ONE apartment made the normal way (Apt, Sim loaded and compiled, Popup, trend logs), exported as template
#   5. template copied for every apartment (clone.py), the whole site exported, every binding written into the file
#      (make_binds.py, ebox.py bind), site deleted and imported bound (nothing to lose yet)
#   6. MQTT harness (commands in, trace out)
# A later deploy (folder there, e.g. an apartment added to apartments.json):
#   - operator values saved first (Special export -> keep_values.py save), restored and read back at the end
#   - existing apartment folders are NOT touched (their trend logs keep their history); only the missing ones are
#     cloned from an existing one, bound and imported into Apts
#   - Bldg and SubSim (their inputs depend on the apartment list) are reloaded with Fb-Load and their bindings
#     written again (a reload drops a program's own input bindings): export, bind, delete, import of that program
# Env: EBO_SERVER_PATH (default from apartments.json). Needs the ebo-workstation driver and a logged-on WorkStation.
set -euo pipefail
H=$(cd "$(dirname "$0")" && pwd); S=$H/../../scripts; E=$S/ebo.sh
W='C:\agentwork\ebo\apt'; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
STAGE=S4; ONLY=""; CHECK=0
while [ $# -gt 0 ]; do case "$1" in
  --stage) STAGE=$2; shift 2;; --only) ONLY="--only $2"; shift 2;; --check-only) CHECK=1; shift;;
  *) echo "unknown $1"; exit 2;; esac; done
cd "$H"
cfg(){ python3 -c "import json;c=json.load(open('apartments.json'));print($1)"; }
SRV=${EBO_SERVER_PATH:-$(cfg 'c["server"]')}; SITE=$(cfg 'c["site"]'); AF=$(cfg 'c["apartments_folder"]')
APTS=$(python3 -c "
import sys; sys.argv=['x']+'--stage $STAGE $ONLY'.split()
from make_binds import apartments
o=sys.argv[sys.argv.index('--only')+1].split(',') if '--only' in sys.argv else None
print(' '.join(a['id'] for a in apartments(o, '$STAGE')))")
FIRST=${APTS%% *}
FANS=0; [ "$STAGE" = S4 ] && FANS=1
run(){ local o; o=$("$E" run "$1" "${2:-400}"); case "$o" in *EXC:*|*TIMEOUT*|*"not compile"*|*error*) printf '%s\n' "$o" | grep -v '^at ' | tail -12; echo "deploy: stopped at this step"; exit 1;; esac; printf '%s\n' "$o" | tail -2; }

# 1. generate ------------------------------------------------------------------------------------------------------
python3 make_apt.py; python3 make_substation.py --stage "$STAGE" $ONLY; python3 make_building.py --stage "$STAGE" $ONLY
python3 make_fan.py; python3 make_iot.py --stage "$STAGE" $ONLY; python3 make_hmi.py --stage "$STAGE" $ONLY
AUTS="Site.aut Sub.aut SubSim.aut Bldg.aut Apt.aut Sim.aut"; [ $FANS = 1 ] && AUTS="$AUTS Fan.aut FanSim.aut"
"$E" run "New-Item -ItemType Directory -Force '$W' | Out-Null; Log 'dir'" 30 >/dev/null
for f in $AUTS Block-iot.xml AptLogs.xml SiteLogs.xml Popup.tgml Overview.tgml Heating.tgml Water.tgml DHW.tgml; do
  [ -f "$f" ] && "$E" put "$f" "$W\\$f" >/dev/null
done
"$E" logon | tail -1
# 2. compiler check, in load order -------------------------------------------------------------------------------
# seen: an empty answer once (Bldg) that compiled on the retry: only "compiles" counts
for f in $AUTS; do
  o=$(run "Log ('$f: ' + (Fb-Check '$W\\$f'))" 300); printf '%s\n' "$o"
  case "$o" in *compiles*) ;; *) o=$(run "Log ('$f: ' + (Fb-Check '$W\\$f'))" 300); printf '%s\n' "$o"
    case "$o" in *compiles*) ;; *) echo "deploy: stopped at this step ($f gave no 'compiles')"; exit 1;; esac;; esac
done
[ $CHECK = 1 ] && { echo "deploy: check only, done"; exit 0; }
"$E" logon | tail -1
EXISTS=$("$E" run "try { Log (Ws-Export '$SRV/$SITE' '$W\\before.xml' 'Special') } catch { Log 'none' }" 600 | tail -1)

if printf '%s' "$EXISTS" | grep -q none; then
  # 3. a new site ------------------------------------------------------------------------------------------------
  run "Log (Ws-New '$SRV' 'Folder' '$SITE'); Log (Ws-New '$SRV/$SITE' 'Folder' 'Substation'); Log (Ws-New '$SRV/$SITE' 'Folder' '$AF'); Log (Ws-New '$SRV/$SITE' 'Folder' 'Pages')" 200
  run "Fb-Load '$SRV/$SITE' 'Site' '$W\\Site.aut'" 400
  run "Fb-Load '$SRV/$SITE/Substation' 'Sub' '$W\\Sub.aut'" 600
  run "Fb-Load '$SRV/$SITE/Substation' 'SubSim' '$W\\SubSim.aut'" 600
  run "Fb-Load '$SRV/$SITE' 'Bldg' '$W\\Bldg.aut'" 900
  if [ $FANS = 1 ]; then for x in $(cfg '" ".join(c["stairs"])'); do
    run "Log (Ws-New '$SRV/$SITE' 'Folder' 'Fan$x'); Fb-Load '$SRV/$SITE/Fan$x' 'Fan' '$W\\Fan.aut'" 400
    run "Fb-Load '$SRV/$SITE/Fan$x' 'FanSim' '$W\\FanSim.aut'" 300
  done; fi
  # 4. one apartment, the template ------------------------------------------------------------------------------
  run "Log (Ws-New '$SRV/$SITE/$AF' 'Folder' '$FIRST'); Fb-Load '$SRV/$SITE/$AF/$FIRST' 'Apt' '$W\\Apt.aut'" 900
  run "Fb-Load '$SRV/$SITE/$AF/$FIRST' 'Sim' '$W\\Sim.aut'" 400
  [ -f Popup.tgml ] && run "Gfx-Load '$SRV/$SITE/$AF/$FIRST' 'Popup' '$W\\Popup.tgml'" 400
  run "Log (Ws-Import '$SRV/$SITE/$AF/$FIRST' '$W\\AptLogs.xml'); Log (Ws-Export '$SRV/$SITE/$AF/$FIRST' '$W\\template.xml' 'Special')" 300
  "$E" get "$W\\template.xml" "$T/template.xml" >/dev/null; cp "$T/template.xml" "$H/.template.xml"
  # 5. copies, then the whole site bound in one import -----------------------------------------------------------
  python3 clone.py "$T/template.xml" "$T/apts.xml" --stage "$STAGE" $ONLY
  "$E" put "$T/apts.xml" "$W\\apts.xml" >/dev/null
  run "Log (Ws-Delete '$SRV/$SITE/$AF/$FIRST'); Log (Ws-Import '$SRV/$SITE/$AF' '$W\\apts.xml')" 1200
  # seen: Gfx-Load once ended in "Invoke ... Unrecognized error" with the page loaded (DHW): try once more
  for g in Overview Heating Water DHW; do [ -f $g.tgml ] || continue
    "$E" run "Gfx-Load '$SRV/$SITE/Pages' '$g' '$W\\$g.tgml'" 400 | grep -q 'EXC:' && run "Gfx-Load '$SRV/$SITE/Pages' '$g' '$W\\$g.tgml'" 400
  done
  # site trend logs and the charts the page buttons open (before the export: the pages' Links bind to them)
  [ -f SiteLogs.xml ] && run "Log (Ws-Import '$SRV/$SITE' '$W\\SiteLogs.xml')" 300
  run "Log (Ws-Export '$SRV/$SITE' '$W\\site-all.xml' 'Special')" 1200
  "$E" get "$W\\site-all.xml" "$T/all.xml" >/dev/null
  python3 make_binds.py --stage "$STAGE" $ONLY > "$T/binds.json"
  python3 "$S/ebox.py" bind "$T/all.xml" "$T/bound.xml" "$T/binds.json" "$SRV"
  "$E" put "$T/bound.xml" "$W\\site-bound.xml" >/dev/null
  run "Log (Ws-Delete '$SRV/$SITE'); Log (Ws-Import '$SRV' '$W\\site-bound.xml')" 1800
else
  # a site that is there: keep values, history and existing apartments ----------------------------------------------
  "$E" get "$W\\before.xml" "$T/before.xml" >/dev/null
  python3 keep_values.py save "$T/before.xml" "$H/.values_before.json"
  HAVE=$(python3 -c "
import xml.etree.ElementTree as ET
r=ET.parse('$T/before.xml').getroot().find('ExportedObjects')
site=r.find('OI'); af=[o for o in site.findall('OI') if o.get('NAME')=='$AF']
print(' '.join(o.get('NAME') for o in af[0].findall('OI')) if af else '')")
  NEW=""; for a in $APTS; do case " $HAVE " in *" $a "*) ;; *) NEW="$NEW,$a";; esac; done; NEW=${NEW#,}
  echo "deploy: apartments there: $HAVE; new: ${NEW:-none}"
  if [ -n "$NEW" ]; then
    TPL=${HAVE%% *}
    run "Log (Ws-Export '$SRV/$SITE/$AF/$TPL' '$W\\template.xml' 'Special')" 300
    "$E" get "$W\\template.xml" "$T/template.xml" >/dev/null
    python3 clone.py "$T/template.xml" "$T/new.xml" --only "$NEW"
    python3 make_binds.py --only "$NEW" --under "$SITE/$AF" > "$T/nb.json"
    python3 "$S/ebox.py" bind "$T/new.xml" "$T/new-bound.xml" "$T/nb.json" "$SRV/$SITE/$AF"
    "$E" put "$T/new-bound.xml" "$W\\new-bound.xml" >/dev/null
    run "Log (Ws-Import '$SRV/$SITE/$AF' '$W\\new-bound.xml')" 1200
  fi
  # programs whose inputs follow the apartment list: reload, then their own bindings again
  for P in "Bldg:$SITE/Bldg:Bldg.aut:$SRV/$SITE" "SubSim:$SITE/Substation/SubSim:SubSim.aut:$SRV/$SITE/Substation"; do
    IFS=: read -r name obj file parent <<< "$P"
    run "Fb-Load '$parent' '$name' '$W\\$file'" 900
    run "Log (Ws-Export '$SRV/$obj' '$W\\$name-x.xml' 'Special')" 300
    "$E" get "$W\\$name-x.xml" "$T/$name-x.xml" >/dev/null
    python3 make_binds.py --stage "$STAGE" $ONLY --objects "$obj" | python3 -c "
import json,sys; p='${obj%/*}/'; print(json.dumps([[o[len(p):],a,t] for o,a,t in json.load(sys.stdin)]))" > "$T/$name.json"
    python3 "$S/ebox.py" bind "$T/$name-x.xml" "$T/$name-b.xml" "$T/$name.json" "$parent"
    "$E" put "$T/$name-b.xml" "$W\\$name-b.xml" >/dev/null
    run "Log (Ws-Delete '$SRV/$obj'); Log (Ws-Import '$parent' '$W\\$name-b.xml')" 900
  done
fi
# real sensors over MQTT: the value folders come with the apartments (clone.py), here the clients that fill them
if [ -f Sensors-iot.xml ]; then
  "$E" put Sensors-iot.xml "$W\\Sensors-iot.xml" >/dev/null
  run "foreach (\$i in 1..3) { try { Log (Ws-Delete '$SRV/${SITE}_LoRa'+\$i) } catch { } }; Log (Ws-Import '$SRV' '$W\\Sensors-iot.xml')" 300
fi
# 6. harness ---------------------------------------------------------------------------------------------------------
# the harness has several IoT Interfaces (snapshot clients, make_iot.py): delete every one of them first
for i in "" $(seq 2 16); do
  run "try { Log (Ws-Delete '$SRV/${SITE}_IoT$i') } catch { Log 'no ${SITE}_IoT$i' }" 300 >/dev/null
done
run "Log (Ws-Import '$SRV' '$W\\Block-iot.xml')" 900
[ -f "$H/.values_before.json" ] && printf '%s' "$EXISTS" | grep -vq none && python3 keep_values.py restore "$H/.values_before.json"
echo "deploy: done. $SRV/$SITE, stage $STAGE, apartments: $APTS"
