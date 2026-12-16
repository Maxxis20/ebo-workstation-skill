"""benchlib.py - one interface, two benches, for test.py.

    Offline()   the generated .aut files run on autsim.py (NOT EBO: an interpreter of the block types used here,
                README "Offline model check"), bound by the same list make_binds.py writes for the server.
    Live()      the programs on the EBO server, driven through the skill's driver (`ebo.sh sys`):
                commands go as JSON messages on the topic apartments/cmd (the block's MQTT client writes each to the
                point named by its path, make_iot.py), values come back from a trace file that a mosquitto_sub on
                the EBO machine fills with what the data groups publish (on change and every 10 s).

Paths are below the site folder: 'Apts/A11/Apt/Sensor/Stale', 'Site/Clock/Warp', 'Substation/Sub/TV1/TV1_Cmd'.
Time in tests is SIMULATED time, read from Site/Clock/Sim_S on both benches (the clock runs Warp x real time).
"""
import json, math, os, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "..", "scripts")
CFG = json.load(open(os.path.join(HERE, "apartments.json")))
SRV = os.environ.get("EBO_SERVER_PATH", CFG["server"])
SITE = CFG["site"]
SIM_S = "Site/Clock/Sim_S"


def sim_params(a):
    """Per-apartment values of the model program (Sim/Apt/...), from apartments.json; clone.py writes the same."""
    seed = (sum(ord(c) * (i + 3) for i, c in enumerate(a["id"])) % 89 + 5) / 101.0
    idx = [x["id"] for x in CFG["apartments"]].index(a["id"]) + 1
    return {"Apt/Index": idx, "Apt/Area": a["area_m2"], "Apt/Top_End": 1.3 if (a.get("top") or a.get("end")) else 1.0,
            "Apt/Balance": a["balance"], "Apt/Occupants": a["occupants"], "Apt/Occ_W": a["occupant_offset_w"],
            "Apt/South": 1 if a["side"] == "S" else 0, "Apt/Use_Shift": a["use_shift_h"],
            "Apt/Batt_Start": a["battery_start_pct"], "Apt/Seed": round(seed, 4)}


LIVE_S = float(os.environ.get("APT_LIVE_RES", "15"))   # real seconds between two observations of the live bench


class Base:
    warp = 60.0
    obs = 1.0          # real seconds (= cycles) between two observations: 1 offline, LIVE_S live or live-like

    @property
    def res(self):
        """Simulated seconds between two observations at the present warp: what a delay can be judged to."""
        return self.warp * self.obs

    def sim_s(self):
        return self.get(SIM_S)

    def set_confirm(self, values, timeout=120):
        """Write values and wait until every one reads back (live: the write goes through MQTT and lands later;
        a stimulus is timed from the moment it is really there). Returns the values that did not arrive."""
        self.set(values)
        t_end = time.time() + timeout; t_again = time.time() + 30
        while True:
            s = self.snap(list(values))
            bad = {k: s[k] for k in values if not isinstance(s[k], float) or abs(s[k] - float(values[k])) > 1e-4}
            if not bad or time.time() > t_end:
                return bad
            if time.time() > t_again:     # seen: one of 116 writes in a burst lost live: send those again
                self.set({k: values[k] for k in bad}); t_again = time.time() + 30
            time.sleep(3)

    def set_clock(self, hour, wday=1, mday=1, month=1):
        """Simulated clock to a given moment (Set_Now 0 -> 1 -> 0). wday 1 = Monday."""
        self.set({"Site/Clock/Set_Hour": hour, "Site/Clock/Set_WDay": wday, "Site/Clock/Set_MDay": mday,
                  "Site/Clock/Set_Month": month, "Site/Clock/Real_Clock": 0, "Site/Clock/Set_Now": 0})
        self.run(2 * self.warp)
        self.set({"Site/Clock/Set_Now": 1}); self.run(2 * self.warp)
        self.set({"Site/Clock/Set_Now": 0}); self.run(self.warp)

    def set_warp(self, w):
        self.set_confirm({"Site/Clock/Warp": w}); self.warp = float(w)
        self.run(2 * w)


class Offline(Base):
    """apts: list of apartment entries; fans: build the three fans too."""

    def __init__(self, apts, fans=False, log=None, live_like=False):
        """live_like: observe only every LIVE_S cycles, like the live bench (proves the tests' timing offline)."""
        self.obs = LIVE_S if live_like else 1.0
        sys.path.insert(0, HERE)
        import autsim, make_apt, make_substation, make_building, make_fan, make_binds
        self.log = log or (lambda s: print(s, flush=True))
        d = tempfile.mkdtemp(prefix="aptbench")
        files = {}
        for name, prog in (("Apt", make_apt.apt()), ("Sim", make_apt.sim()), ("Site", make_substation.site()),
                           ("Sub", make_substation.substation()), ("SubSim", make_substation.subsim(apts)),
                           ("Bldg", make_building.building(apts)), ("Fan", make_fan.fan()),
                           ("FanSim", make_fan.fansim())):
            files[name] = prog.save(os.path.join(d, name + ".aut"))
        b = self.b = autsim.Bench()
        B = f"{SRV}/{SITE}"
        b.add(f"{B}/Site", files["Site"]); b.add(f"{B}/Bldg", files["Bldg"])
        b.add(f"{B}/Substation/Sub", files["Sub"]); b.add(f"{B}/Substation/SubSim", files["SubSim"])
        for a in apts:
            A = f"{B}/{CFG['apartments_folder']}/{a['id']}"
            b.add(f"{A}/Apt", files["Apt"]); b.add(f"{A}/Sim", files["Sim"])
        if fans:
            for st in CFG["stairs"]:
                b.add(f"{B}/Fan{st}/Fan", files["Fan"]); b.add(f"{B}/Fan{st}/FanSim", files["FanSim"])
        miss = b.bind(SRV, make_binds.binds(apts, with_fans=fans))
        if miss:
            raise SystemExit("bindings that do not resolve:\n  " + "\n  ".join(miss))
        for a in apts:
            self.set({f"Apts/{a['id']}/Sim/{k}": v for k, v in sim_params(a).items()})
        self.apts = apts

    def _p(self, path):
        return f"{SRV}/{SITE}/{path}"

    def set_confirm(self, values, timeout=0):
        """Offline a written value shows on its signal after the next cycle: one cycle, then read back."""
        self.set(values); self.b.step()
        s = self.snap(list(values))
        return {k: s[k] for k in values if abs(s[k] - float(values[k])) > 1e-4}

    def set(self, values):
        for p, v in values.items():
            self.b.set(self._p(p), v)

    def get(self, path):
        return self.b.get(self._p(path))

    def snap(self, keys):
        return {k: self.get(k) for k in keys}

    def run(self, sim_seconds, every=None, keys=None, stop=None):
        """Advance by sim_seconds of simulated time (one cycle = Warp s). keys: list of (sim time, snap) rows
        sampled each `every` simulated seconds (default every cycle); stop(snap) ends early. Returns rows."""
        n = max(1, int(math.ceil(sim_seconds / self.warp)))
        rows, every = [], max(every or self.warp, self.res)
        nxt = 0
        t0 = self.sim_s() if keys else 0
        for i in range(n):
            self.b.step()
            if keys:
                t = self.sim_s() - t0
                if t >= nxt or i == n - 1:
                    s = self.snap(keys); rows.append((t, s)); nxt = t + every
                    if stop and stop(s):
                        break
        return rows


class Live(Base):
    """The block on the EBO server. Needs deploy.sh done, the harness of make_iot.py, a logged-on WorkStation."""
    W = r"C:\agentwork\ebo\apt"
    MQ = r"C:\Program Files\mosquitto"

    def __init__(self, log=None):
        self.E = os.path.join(SCRIPTS, "ebo.sh")
        self.obs = LIVE_S
        self.log = log or (lambda s: print(s, flush=True))
        self.root = SRV.lstrip("/") + "/" + SITE + "/"            # topic of a point = its path without the slash
        self.start_trace()
        try:
            self.warp = float(self.snap_all().get("Site/Clock/Warp", 60) or 60)
        except (TypeError, ValueError):
            self.warp = 60.0

    def sh(self, ps, timeout=180):
        return subprocess.run([self.E, "sys", ps], capture_output=True, text=True, timeout=timeout + 60).stdout

    def start_trace(self):
        # a fresh trace holds every point only after ~60 s (the groups send their points over several intervals,
        # seen live), so a running trace is kept; it is started again only when missing or over 40 MB
        ok = self.sh(f"if ((Get-Process mosquitto_sub -ea 0) -and (Test-Path '{self.W}\\trace.txt') -and "
                     f"((Get-Item '{self.W}\\trace.txt').Length -lt 40MB)) {{ 'keep' }} else {{ 'new' }}")
        if "keep" in ok:
            return
        self.sh(f"Get-Process mosquitto_sub -ea 0 | Stop-Process -Force; Start-Sleep 1; "
                f"New-Item -ItemType Directory -Force '{self.W}' | Out-Null; Remove-Item '{self.W}\\trace.txt' -ea 0; "
                f"Start-Process '{self.MQ}\\mosquitto_sub.exe' -ArgumentList '-h 127.0.0.1 -t \"{self.root}#\" -t \"snap/{self.root}#\" "
                f"-F \"%t\t%p\"' -RedirectStandardOutput '{self.W}\\trace.txt' -WindowStyle Hidden; Start-Sleep 75")

    def snap_all(self, tail=30000):
        ps = (f"$h=@{{}}; Get-Content '{self.W}\\trace.txt' -Tail {tail} | % {{ $p = $_.Split(\"`t\",2); "
              f"if ($p.Count -eq 2) {{ $h[$p[0]] = $p[1] }} }}; $h.GetEnumerator() | % {{ $_.Key + \"`t\" + $_.Value }}")
        out, snap = {}, {}             # snap/: the minute snapshots (make_iot.py), only for points with no event
        for line in self.sh(ps).splitlines():
            if "\t" in line:
                k, v = line.split("\t", 1)
                d = out
                if k.startswith("snap/"):
                    d, k = snap, k[5:]
                if k.startswith(self.root):
                    v = v.strip()
                    try:
                        d[k[len(self.root):]] = 1.0 if v.lower() == "true" else 0.0 if v.lower() == "false" \
                            else float(v.replace(",", "."))
                    except ValueError:
                        d[k[len(self.root):]] = v
        snap.update(out)
        # the simulated clock never runs back; a read that says so is a bad read (seen: 18098 after 205581 with the
        # program running on): read again, believe it only if it stays (a reload of Site)
        t, last = snap.get(SIM_S), getattr(self, "_last_sim", None)
        if t is not None and last is not None and t < last and not getattr(self, "_in_reread", False):
            self._in_reread = True
            try:
                for _ in range(3):
                    time.sleep(3); again = self.snap_all(tail)
                    if again.get(SIM_S, -1) >= last:
                        return again
                snap = again
            finally:
                self._in_reread = False
        if snap.get(SIM_S) is not None:
            self._last_sim = snap[SIM_S]
        if len(snap) > 10:
            self._known = getattr(self, "_known", set()) | set(snap)
        return snap

    def traced(self, keys):
        """The keys the trace carries (seen at least once). With many apartments most operator values of the
        apartments are not traced (make_iot.py APT_READ_MANY): they are written twice and not read back."""
        if not getattr(self, "_known", None):
            self._known = set(self.snap_all())
        return [k for k in keys if k in self._known]

    def set_confirm(self, values, timeout=120):
        tr = set(self.traced(list(values)))
        blind = {k: v for k, v in values.items() if k not in tr}
        if blind:
            self.set(blind)
        bad = Base.set_confirm(self, {k: v for k, v in values.items() if k in tr}, timeout) if tr else {}
        if blind:                                           # the second write of the untraced ones
            self.set(blind)
        return bad

    def snap(self, keys):
        s = self.snap_all()
        missing = [k for k in keys if k not in s]
        t_end = time.time() + 90   # a read can come back short, and a fresh trace holds a group only after its
        while missing and time.time() < t_end:   # first 10 s interval (seen live): read again
            time.sleep(5); s = self.snap_all(); missing = [k for k in keys if k not in s]
        if missing:
            raise KeyError(f"not in the trace (make_iot.py TRACE?): {missing[:5]}")
        return {k: s[k] for k in keys}

    def get(self, path):
        return self.snap([path])[path]

    def set(self, values):
        cmds = []
        for i, (p, v) in enumerate(values.items()):
            msg = json.dumps({"pointId": f"{SRV}/{SITE}/{p}", "value": v})
            cmds.append(f"[IO.File]::WriteAllText('{self.W}\\m{i}.json', '{msg}'); "
                        f"& '{self.MQ}\\mosquitto_pub.exe' -h 127.0.0.1 -t apartments/cmd -f '{self.W}\\m{i}.json'")
        for i in range(0, len(cmds), 20):
            self.sh("; ".join(cmds[i:i + 20]) + "; 'sent'")

    def run(self, sim_seconds, every=None, keys=None, stop=None):
        """Wait sim_seconds of simulated time (read on Sim_S), sampling `keys` about every 10 s real."""
        t0 = self.sim_s(); rows = []
        while True:
            s = self.snap_all()
            t_end = time.time() + 90       # a short read (seen: all of one group gone at once): again
            while time.time() < t_end and (SIM_S not in s or any(k not in s for k in (keys or []))):
                time.sleep(5); s = self.snap_all()
            t = s.get(SIM_S, t0) - t0
            if keys:
                row = {k: s.get(k) for k in keys}; rows.append((t, row))
                if any(v is None for v in row.values()):
                    raise KeyError(f"not in the trace: {[k for k, v in row.items() if v is None][:5]}")
                if stop and stop(row):
                    break
            if t >= sim_seconds:
                break
            time.sleep(max(5.0, min(10.0, (sim_seconds - t) / self.warp)))
        return rows
