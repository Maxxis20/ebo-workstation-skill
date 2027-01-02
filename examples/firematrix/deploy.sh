#!/usr/bin/env bash
# deploy.sh [--from N] [--to N] [--stage1] - put the fire matrix on the EBO server, bound and running against the
# plant model, with its pages, event log and MQTT test harness. Run on EBO 7.1 (see README "Deploy").
#
#    1  generate everything, offline tests green (test.py all), files to the server machine
#    2  Fb-Check every .aut in the editor started alone (the compiler's own message); stop on the first failure
#    3  folder Fire with Effects and Dampers (Fire and the harness Fire_IoT deleted first)
#    4  programs Cause, Plant, DTest
#    5  template effect: Effects/<first effect>/Effect
#    6  template damper: Dampers/<first damper>/Damper, Sim, Popup; template stair (stretch): Stairs/<first>/Stair, Sim
#       --stage1 stops here after loading Fire/Stim and binding the template damper to it (README "Deploy",
#       stage 1: ./set_trace.sh d; python3 test.py --live d), then go on with --from 7
#    7  pages Matrix, Overview, Tests, Firefighter as empty graphics (drawings filled in by clone.py in step 8)
#    8  Special export of Fire; clone.py copies the templates per effects.json / dampers.json with the values of
#       instances.json; ebox.py bind writes binds.json + hmi_binds.json into it (the file goes to the server machine)
#    9  Fire deleted, the bound file imported (nothing to lose yet: values and bindings are all in the file)
#   10  event log (Fire-logs.xml below Fire)
#   11  MQTT harness (Fire-iot.xml, trace for TRACE=..., default every T test)
#   12  read back: Special export of Fire, clone.py --check (programs, bindings, alarm objects, operator values)
#
# Resumable: every step first removes what it makes, so after a failure (or a command-channel timeout in the middle of
# a save: findings "Conference room floor") the script stops with "resume: ./deploy.sh --from N" and that step can
# simply be run again; stray editor processes (tam32) are stopped first. The script runs from a copy of itself, so
# an edit of this file while it runs does not change the run (bash reads a script as it goes).
# Env: EBO_SERVER_PATH (default from effects.json), TRACE (make_iot.py), FIRE_WORK (work folder as the server machine sees it, a share
# works too; also read by set_trace.sh and test.py --live). Needs the ebo-workstation driver (ebo.sh)
# and a WorkStation that can log on (`ebo.sh logon` before every WorkStation step).
set -euo pipefail
if [ -z "${FIRE_DEPLOY_COPY:-}" ]; then
  C=$(mktemp "${TMPDIR:-/tmp}/fire-deploy.XXXXXX"); cp "$0" "$C"
  FIRE_DEPLOY_COPY=$C FIRE_HERE=$(cd "$(dirname "$0")" && pwd) exec bash "$C" "$@"
fi
trap 'rm -f "$FIRE_DEPLOY_COPY"' EXIT
H=$FIRE_HERE; S=$H/../../scripts; E=$S/ebo.sh
W=${FIRE_WORK:-'C:\agentwork\ebo\fire'}; T=$H/.deploy; mkdir -p "$T"
FROM=1; TO=12; STAGE1=0
while [ $# -gt 0 ]; do case "$1" in
  --from) FROM=$2; shift 2;; --to) TO=$2; shift 2;; --stage1) STAGE1=1; TO=6; shift;;
  *) echo "unknown $1"; exit 2;; esac; done
cd "$H"
cfg(){ python3 -c "import json;c=json.load(open('effects.json'));print($1)"; }
SRV=${EBO_SERVER_PATH:-$(cfg 'c["site"]["server"]')}; F=$(cfg 'c["site"]["folder"]')
EF=$(cfg 'c["effects"][0]["id"]'); DF=$(python3 -c "import json;print(json.load(open('dampers.json'))['dampers'][0]['id'])")
STEP=0
fail(){ echo "deploy: stopped in step $STEP. resume: ./deploy.sh --from $STEP"; exit 1; }
run(){ local o; o=$("$E" run "$1" "${2:-400}") || { printf '%s\n' "$o" | tail -12; fail; }
  case "$o" in *EXC:*|*TIMEOUT*|*"not compile"*) printf '%s\n' "$o" | grep -v '^at ' | tail -12; fail;; esac
  printf '%s\n' "$o" | tail -2; }
logon(){ "$E" logon | tail -1; }
put(){ "$E" put "$1" "$W\\$(basename "$1")" >/dev/null || fail; }
clean(){ run "Get-Process tam32 -ea 0 | Stop-Process -Force; Log 'editors closed'" 60 >/dev/null; }
del(){ printf "try { Log (Ws-Delete '%s') } catch { Log 'no %s' }; " "$1" "$1"; }
pairs(){ python3 -c "
import json,sys; p=json.loads(sys.argv[1])
print(('@(,' if len(p) == 1 else '@(') + ','.join(\"@('%s','%s')\" % (a, b) for a, b in p) + ')')" "$1"; }   # ONE pair: @(,@(..))
step(){ [ "$1" -ge "$FROM" ] && [ "$1" -le "$TO" ]; }
done_(){ echo "$STEP" > "$T/last_step"; echo "== step $STEP done"; }

STEP=1; if step 1; then
  python3 make_damper.py; python3 make_engine.py; python3 make_plant.py; python3 make_stair.py; python3 make_binds.py
  python3 make_iot.py; python3 make_hmi.py --no-preview
  python3 test.py all > "$T/offline.log" 2>&1 || { tail -25 "$T/offline.log"; echo "offline tests not green"; fail; }
  tail -1 "$T/offline.log"
  "$E" run "New-Item -ItemType Directory -Force '$W' | Out-Null; Log 'dir'" 30 >/dev/null || fail
  for f in DamperSim.aut Damper.aut DStim.aut Effect.aut DTest.aut Plant.aut Cause.aut StairSim.aut Stair.aut \
           Fire-iot.xml Fire-logs.xml \
           Matrix.tgml Overview.tgml Popup.tgml Tests.tgml Firefighter.tgml; do put "$f"; done
  # The copy can fail without an error and leave an OLD file on the server machine (seen: three programs of a
  # first deploy stayed through every redeploy, so a generator fix never reached the server). Compare SHA-256 of
  # every file on both sides, copy what differs once more, stop if anything still differs.
  sha(){ if command -v sha256sum >/dev/null; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d' ' -f1; }   # Git Bash: sha256sum
  verify(){ local bad="" f h srv
    srv=$("$E" sys "Get-ChildItem '$W' -File | % { \$_.Name + ' ' + (Get-FileHash \$_.FullName -Algorithm SHA256).Hash.ToLower() }")
    for f in "$@"; do h=$(sha "$f")
      printf '%s\n' "$srv" | tr -d '\r' | grep -qx "$f $h" || bad="$bad $f"; done; echo "$bad"; }
  FILES="DamperSim.aut Damper.aut DStim.aut Effect.aut DTest.aut Plant.aut Cause.aut StairSim.aut Stair.aut
         Fire-iot.xml Fire-logs.xml Matrix.tgml Overview.tgml Popup.tgml Tests.tgml Firefighter.tgml"
  bad=$(verify $FILES)
  if [ -n "${bad// /}" ]; then echo "differ on the server machine:$bad; copying again"
    for f in $bad; do put "$f"; done; bad=$(verify $bad)
    [ -z "${bad// /}" ] || { echo "still differ:$bad"; fail; }; fi
  echo "files on the server machine: SHA-256 equal ($(echo $FILES | wc -w | tr -d ' '))"
  done_; fi

STEP=2; if step 2; then
  for p in DamperSim Damper DStim Effect DTest Plant Cause StairSim Stair; do
    o=$("$E" run "Log ('$p: ' + (Fb-Check '$W\\$p.aut'))" 400) || fail
    printf '%s\n' "$o" | grep "$p:" | tail -1
    case "$o" in *"$p: compiles"*) ;; *) echo "Fb-Check $p: see the compiler's message above"; fail;; esac
  done
  done_; fi

STEP=3; if step 3; then
  logon; clean
  run "$(del "$SRV/${F}_IoT")$(del "$SRV/$F")Log (Ws-New '$SRV' 'Folder' '$F'); Log (Ws-New '$SRV/$F' 'Folder' 'Effects'); Log (Ws-New '$SRV/$F' 'Folder' 'Dampers')" 600
  done_; fi

STEP=4; if step 4; then
  logon; clean
  for p in Cause Plant DTest; do
    run "$(del "$SRV/$F/$p")Fb-Load '$SRV/$F' '$p' '$W\\$p.aut'" 600
  done
  # Cycle time: Damper, Sim and DTest want a 100 ms task. Not settled: the export shows a program's task as a
  # reference (PI Task -> ~/System/Tasks/Task <n>); see README "What only the server can decide".
  done_; fi

STEP=5; if step 5; then
  logon; clean
  run "$(del "$SRV/$F/Effects/$EF")Log (Ws-New '$SRV/$F/Effects' 'Folder' '$EF'); Fb-Load '$SRV/$F/Effects/$EF' 'Effect' '$W\\Effect.aut'" 600
  done_; fi

STEP=6; if step 6; then
  logon; clean
  D="$SRV/$F/Dampers/$DF"
  run "$(del "$D")Log (Ws-New '$SRV/$F/Dampers' 'Folder' '$DF'); Fb-Load '$D' 'Damper' '$W\\Damper.aut'" 600
  run "Fb-Load '$D' 'Sim' '$W\\DamperSim.aut'" 400
  run "Gfx-Load '$D' 'Popup' '$W\\Popup.tgml'" 400
  if [ -f stairs.json ]; then           # stretch: the stair template (copied per stairs.json in step 8)
    SF=$(python3 -c "import json;print(json.load(open('stairs.json'))['stairs'][0]['id'])")
    run "$(del "$SRV/$F/Stairs")Log (Ws-New '$SRV/$F' 'Folder' 'Stairs'); Log (Ws-New '$SRV/$F/Stairs' 'Folder' '$SF'); Fb-Load '$SRV/$F/Stairs/$SF' 'Stair' '$W\\Stair.aut'" 600
    run "Fb-Load '$SRV/$F/Stairs/$SF' 'Sim' '$W\\StairSim.aut'" 400
  fi
  if [ $STAGE1 = 1 ]; then              # stage 1: the template damper alone, driven by the stand-in DStim
    run "$(del "$SRV/$F/Stim")Fb-Load '$SRV/$F' 'Stim' '$W\\DStim.aut'" 400
    SP=$(python3 -c "
import json; from make_damper import STIM_BINDS
p = [[pt, '$SRV/$F/Stim/' + src] for pt, src in STIM_BINDS]
p += [[n, '$D/Sim/Model/' + n] for n in ('Open_LS', 'Closed_LS', 'Power_OK')]
print(json.dumps(p))")
    run "Log (Ws-Bind '$D/Damper' $(pairs "$SP"))" 600
    run "Log (Ws-Bind '$D/Sim' $(pairs "[[\"Cmd\", \"$D/Damper/Arb/Cmd_Out\"]]"))" 300
    echo "stage 1 ready: ./set_trace.sh d; python3 test.py --live d. Then ./deploy.sh --from 7"
  fi
  done_; fi

STEP=7; if step 7; then
  # Pages as empty graphic objects; their drawings go into the import file in step 8 (clone.py fill_graphics):
  # the Graphics Editor came up blank for every page after the first on the bench. Popup (step 6) is the filled one.
  logon; clean
  for p in Matrix Overview Tests Firefighter; do
    run "$(del "$SRV/$F/$p")Log (Ws-New '$SRV/$F' 'Graphic' '$p')" 300
  done
  done_; fi

STEP=8; if step 8; then
  logon; clean
  run "$(del "$SRV/$F/Stim")Log (Ws-Export '$SRV/$F' '$W\\fire-tpl.xml' 'Special')" 600
  "$E" get "$W\\fire-tpl.xml" "$T/fire-tpl.xml" >/dev/null || fail
  python3 clone.py "$T/fire-tpl.xml" "$T/fire-all.xml" || fail
  python3 -c "import json; print(json.dumps(json.load(open('binds.json')) + json.load(open('hmi_binds.json'))))" > "$T/binds.json"
  python3 "$S/ebox.py" bind "$T/fire-all.xml" "$T/fire-bound.xml" "$T/binds.json" "$SRV" || fail
  "$E" put "$T/fire-bound.xml" "$W\\fire-bound.xml" >/dev/null || fail
  done_; fi

STEP=9; if step 9; then
  logon; clean
  run "$(del "$SRV/$F")Log (Ws-Import '$SRV' '$W\\fire-bound.xml')" 1800
  done_; fi

STEP=10; if step 10; then
  logon
  run "$(del "$SRV/$F/Log")Log (Ws-Import '$SRV/$F' '$W\\Fire-logs.xml')" 900
  done_; fi

STEP=11; if step 11; then
  logon
  run "$(del "$SRV/${F}_IoT")Log (Ws-Import '$SRV' '$W\\Fire-iot.xml')" 600
  done_; fi

STEP=12; if step 12; then
  logon
  run "Log (Ws-Export '$SRV/$F' '$W\\fire-readback.xml' 'Special')" 900
  "$E" get "$W\\fire-readback.xml" "$T/fire-readback.xml" >/dev/null || fail
  python3 clone.py --check "$T/fire-readback.xml" || { echo "read-back differs (above)"; fail; }
  done_; fi
echo "deploy: steps $FROM..$TO done ($SRV/$F)"
