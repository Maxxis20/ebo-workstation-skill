"""benchlib.py - drive the floor on the EBO server from the engineering computer, for test.py.

The EBO machine runs a Mosquitto broker that this computer cannot reach. Every action goes through the skill's command channel
(`ebo.sh sys`): a command is a JSON message published on `confroom/cmd` (the floor's MQTT client writes it to the
point named by its path), the read-back is a trace file that a `mosquitto_sub` on the EBO machine fills with every
value the floor's data groups publish (every 10 s). `snap()` gives the newest value per point.
"""
import json, os, re, subprocess, time

HERE = os.path.dirname(os.path.abspath(__file__))
E = os.path.join(HERE, "..", "..", "scripts", "ebo.sh")
W = r"C:\agentwork\ebo\cr"
MQ = r"C:\Program Files\mosquitto"
SRV = os.environ.get("EBO_SERVER_PATH", "/Server 1")
FLOOR = "Floor1"
TOPIC_ROOT = SRV.lstrip("/")                      # EBO publishes a point under its path without the leading slash


def sh(ps, timeout=180):
    r = subprocess.run([E, "sys", ps], capture_output=True, text=True, timeout=timeout + 60)
    return r.stdout


def to_num(v):
    v = v.strip()
    if v.lower() in ("true", "false"):
        return 1.0 if v.lower() == "true" else 0.0
    try:
        return float(v.replace(",", "."))
    except ValueError:
        return v


class Bench:
    def __init__(self, floor=FLOOR, log=None):
        self.floor, self.log = floor, log or (lambda s: print(s, flush=True))
        self.base = f"{SRV}/{floor}"
        self._n = 0

    # --- trace ----------------------------------------------------------------------------------------------
    def start_trace(self):
        ps = (f"Get-CimInstance Win32_Process -Filter \"Name='mosquitto_sub.exe'\" | ? {{ $_.CommandLine -like '*/{self.floor}/*' }} | "
              f"% {{ Stop-Process -Id $_.ProcessId -Force }}; Start-Sleep 1; "
              f"Remove-Item '{W}\\trace.txt' -ea 0; "
              f"Start-Process '{MQ}\\mosquitto_sub.exe' -ArgumentList '-h 127.0.0.1 -t \"{TOPIC_ROOT}/{self.floor}/#\" "
              f"-t \"{TOPIC_ROOT}/AHU01/#\" -F \"%t\t%p\"' -RedirectStandardOutput '{W}\\trace.txt' -WindowStyle Hidden; "
              f"Start-Sleep 2; (Get-Process mosquitto_sub).Count")
        return sh(ps).strip()

    def snap(self, tail=int(os.environ.get("TRACE_TAIL", 20000)), retry=True):
        """Newest value of every point seen in the last `tail` lines: {'CR103/Room/Ctrl/Mode': 1.0, ...};
        AHU points as 'AHU01/AHU/Inputs/TE2'. Default: the last 20000 lines (8000 missed two unchanged Set values once;
        a fresh trace per test keeps the file short anyway). Room run 6 read the whole file: 81 MB after 2 h, ~35 s per read, so a
        "3 s" sample was a 35 s one. 0 = the whole file."""
        tl = f"-Tail {tail}" if tail else ""
        ps = (f"$h=@{{}}; Get-Content '{W}\\trace.txt' {tl} | % {{ $p = $_.Split(\"`t\",2); "
              f"if ($p.Count -eq 2) {{ $h[$p[0]] = $p[1] }} }}; $h.GetEnumerator() | % {{ $_.Key + \"`t\" + $_.Value }}")
        out = {}
        pre = TOPIC_ROOT + "/"
        for line in sh(ps).splitlines():
            if "\t" not in line:
                continue
            k, v = line.split("\t", 1)
            if k.startswith(pre):
                k = k[len(pre):]
            if k.startswith(self.floor + "/"):
                k = k[len(self.floor) + 1:]
            out[k] = to_num(v)
        if self._n and len(out) < 0.8 * self._n and retry:      # a cut-short read (run 7: one snap without keys)
            return self.snap(tail, retry=False)
        self._n = max(self._n, len(out))
        return out

    # --- commands -------------------------------------------------------------------------------------------
    def set(self, values):
        """values: {'CR103/Room/Set/Offset': 1.5, 'Floor/Env/OT': 0, ...} (paths below the floor).
        Sent in pieces of at most 7000 characters, each answered with 'sent': one command of 53 000 characters
        (221 values, the restore of 8 rooms) came back empty and wrote NOTHING, without an error (floor run 11:
        every test started on the floor the test before had left)."""
        cmds = []
        for i, (p, v) in enumerate(values.items()):
            pid = p if p.startswith("/") else f"{self.base}/{p}"          # absolute = outside the floor (AHU01)
            msg = json.dumps({"pointId": pid, "value": v})
            cmds.append(f"[IO.File]::WriteAllText('{W}\\m{i % 40}.json', '{msg}'); "
                        f"& '{MQ}\\mosquitto_pub.exe' -h 127.0.0.1 -t confroom/cmd -f '{W}\\m{i % 40}.json'")
        part, n = [], 0
        for c in cmds + [None]:
            if c is None or n + len(c) > 7000:
                if part:
                    for attempt in (1, 2):
                        if "sent" in sh("; ".join(part) + "; 'sent'"):
                            break
                    else:
                        raise RuntimeError(f"set: the EBO machine did not confirm {len(part)} commands")
                part, n = [], 0
            if c is not None:
                part.append(c); n += len(c) + 2
        self.log(f"  set {values}")

    def ahu_reset(self):
        """AHU01's panel Reset (its model's button: 1, then 0): clears latches, e.g. those left by an import."""
        self.set({f"{SRV}/AHU01/SIM/TEST/Reset_Press": 1}); time.sleep(5)
        self.set({f"{SRV}/AHU01/SIM/TEST/Reset_Press": 0})

    def wait(self, cond, timeout, every=15, what=""):
        """Poll snap() until cond(s) is true; returns (True, s) or (False, last s)."""
        t0 = time.time(); s = {}
        while time.time() - t0 < timeout:
            s = self.snap()
            try:
                if cond(s):
                    return True, s
            except KeyError:
                pass
            time.sleep(every)
        return False, s

    def sample(self, seconds, every=10, keys=None):
        """Snapshots for `seconds`: list of (t, snap)."""
        t0 = time.time(); rows = []
        while time.time() - t0 < seconds:
            s = self.snap()
            rows.append((round(time.time() - t0), {k: s.get(k) for k in keys} if keys else s))
            time.sleep(every)
        return rows
