"""benchlib.py - one interface, two benches, for test.py.

    Offline()   the generated .aut files run on autsim.py (NOT EBO: an interpreter of the block types used here,
                README "Offline model check"), bound by the same list make_binds.py writes for the server.
    Live()      the programs on the EBO server, driven through the skill's driver (`ebo.sh sys`):
                commands go as JSON messages on the topic apartments/cmd (the block's MQTT client writes each to the
                point named by its path, make_iot.py), values come back from a trace file that a mosquitto_sub on
                the EBO machine fills with what the data groups publish (every group as a whole every 10 s, each value with
                the server's own time stamp). The file is read on from where the last read ended, and EVERY round is a row
                (trace_rows.py): the server sends late now and then, and a look at the newest value is blind in that time.
                run() goes on from the last row it gave, or from the round that first shows the last write, whichever is later:
                no round is passed over. A finished trace is kept as trace-<time>.txt.
    LiveSim()   the same code on a made-up server: Offline() behind it, with stalls and losses on order (test.py --live-sim).
                It proves the live test logic, not the server.

Paths are below the site folder: 'Apts/A11/Apt/Sensor/Stale', 'Site/Clock/Warp', 'Substation/Sub/TV1/TV1_Cmd'.
Time in tests is SIMULATED time, read from Site/Clock/Sim_S on both benches (the clock runs Warp x real time).
"""
import base64, json, math, os, subprocess, sys, tempfile, time, zlib
import trace_rows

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
    obs = 1.0          # real seconds (= cycles) between two observations: 1 offline, LIVE_S live-like, 10 live
    obs_offline = True
    run_t0 = 0.0       # Sim_S at the start of the last run() with keys: its rows count from there
    seen_span = 0.0    # and how much earlier it can have had it: live up to the round before that one; offline nothing
    seen = 0.0         # Sim_S when the program had the last write (live: the first round that shows it; offline: just before the write)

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
        put = self.set if self.obs_offline else self.set_confirm
        put({"Site/Clock/Set_Hour": hour, "Site/Clock/Set_WDay": wday, "Site/Clock/Set_MDay": mday,
             "Site/Clock/Set_Month": month, "Site/Clock/Real_Clock": 0, "Site/Clock/Set_Now": 0})
        self.run(2 * self.warp)
        put({"Site/Clock/Set_Now": 1}); self.run(2 * self.warp)
        put({"Site/Clock/Set_Now": 0}); self.run(self.warp)

    def mark(self):
        """From here on missed() counts."""

    def missed(self, keys):
        """Rows [(Sim_S, snap)] the program made between the last row given and the start of the next run: live, a write that a stall holds up
        passes over them. Offline there are none."""
        return []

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
        self.seen = self.sim_s()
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
        t0 = self.run_t0 = self.sim_s() if keys else 0
        for i in range(n):
            self.b.step()
            if keys:
                t = self.sim_s() - t0
                if t >= nxt or i == n - 1:
                    s = self.snap(keys); rows.append((t, s)); nxt = t + every
                    if stop and stop(s):
                        break
        return rows


ASK = trace_rows.Ask(None)


class Stalled(RuntimeError):
    """The trace gave nothing for LAG seconds."""


class Live(Base):
    """The block on the EBO server. Needs deploy.sh done, the harness of make_iot.py, a logged-on WorkStation."""
    W = r"C:\agentwork\ebo\apt"
    MQ = r"C:\Program Files\mosquitto"
    ROUND = trace_rows.ROUND_S
    LAG = 240                                          # s without a new round: given up (stalls of 45 s and a backup of 112 s were seen)
    obs_offline = False

    def __init__(self, log=None):
        self.E = os.path.join(SCRIPTS, "ebo.sh")
        self.obs = float(self.ROUND)
        self.log = log or (lambda s: print(s, flush=True))
        self.root = SRV.lstrip("/") + "/" + SITE + "/"            # topic of a point = <group>/ + its path without the slash
        self.tr = trace_rows.Rounds(self.layout())
        self.off, self.rest, self.cur, self.skew, self.given = 0, b"", 0.0, 0.0, 0.0
        self.start_trace()
        self.fresh(self.stamp())
        self.cur = self.stamp() - self.ROUND
        self.warp = float(self.get("Site/Clock/Warp") or 60)

    def layout(self):
        d = json.load(open(os.path.join(HERE, "iot.json")))
        if "groups" not in d:
            raise SystemExit("iot.json has no groups: make_iot.py and import the harness again")
        return d["groups"]

    # --- the clocks: this computer's, the EBO machine's -------------------------------------------------------------
    def now(self):
        return time.time()

    def sleep(self, s):
        time.sleep(s)

    def stamp(self):
        return self.now() + self.skew

    # --- the EBO machine --------------------------------------------------------------------------------------------
    def sh(self, ps, tries=1):
        ASK.call = ASK.call or (lambda x: subprocess.run([self.E, "sys", x], capture_output=True, text=True, timeout=240).stdout)
        return ASK(ps, tries)

    def start_trace(self):
        # a running trace is kept and started again only when missing or over 40 MB. The old file is kept under its time: the raw trace is
        # the evidence of a test
        mine = f"Get-CimInstance Win32_Process -Filter \"Name='mosquitto_sub.exe'\" | ? {{ $_.CommandLine -like '*/{SITE}/#*' }}"   # other traces run on
        ok = self.sh(f"if (({mine}) -and (Test-Path '{self.W}\\trace.txt') -and "
                     f"((Get-Item '{self.W}\\trace.txt').Length -lt 40MB)) {{ 'keep' }} else {{ 'new' }}", 3)
        if not ok:
            raise RuntimeError("the EBO machine does not answer")
        if "keep" not in ok:
            self.sh(f"{mine} | % {{ Stop-Process -Id $_.ProcessId -Force }}; Start-Sleep 1; "
                    f"New-Item -ItemType Directory -Force '{self.W}' | Out-Null; if (Test-Path '{self.W}\\trace.txt') {{ Move-Item '{self.W}\\trace.txt' ('{self.W}\\trace-' + (Get-Date -Format yyyyMMdd-HHmmss) + '.txt') }}; "
                    f"Start-Process '{self.MQ}\\mosquitto_sub.exe' -ArgumentList '-h 127.0.0.1 -t \"+/{self.root}#\" "
                    f"-F \"%t\t%p\t%I\"' -RedirectStandardOutput '{self.W}\\trace.txt' -WindowStyle Hidden; Start-Sleep 2")
        n = self.sh(f"$f=[IO.File]::Open('{self.W}\\trace.txt','Open','Read','ReadWrite'); $f.Length; $f.Close()", 3).split()
        if not (n and n[-1].isdigit()):
            raise RuntimeError("no length of the trace file")
        self.off = int(n[-1])             # what is in the file already belongs to the test before
        best = None
        for _ in range(3):                                                # the clock of the EBO machine: the shortest call counts
            a = self.now(); v = self.sh("[DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()").strip(); b = self.now()
            if v.isdigit() and (best is None or b - a < best[0]):
                best = (b - a, int(v) / 1000 - (a + b) / 2)
        if best is None:
            raise RuntimeError("the EBO machine does not answer")
        self.skew = best[1]

    def read_new(self):
        """The bytes the trace file grew by since the last read (packed on the way). An empty answer: the next read goes on from the same place."""
        ps = (f"$f=[IO.File]::Open('{self.W}\\trace.txt','Open','Read','ReadWrite'); $n=[Math]::Min($f.Length-{self.off},4000000); "
              f"if($n -le 0){{'none'}}else{{[void]$f.Seek({self.off},0); $b=New-Object byte[] $n; $r=$f.Read($b,0,$n); "
              "$m=New-Object IO.MemoryStream; $z=New-Object IO.Compression.DeflateStream($m,[IO.Compression.CompressionMode]::Compress); "
              "$z.Write($b,0,$r); $z.Close(); [Convert]::ToBase64String($m.ToArray())}; $f.Close()")
        try:
            t = "".join(self.sh(ps).split())
            d = b"" if t in ("", "none") else zlib.decompress(base64.b64decode(t, validate=True), -15)
        except (ValueError, zlib.error, subprocess.TimeoutExpired):
            return b""
        self.off += len(d)
        return d

    def pump(self):
        *lines, self.rest = (self.rest + self.read_new()).split(b"\n")
        for ln in lines:
            p = ln.decode("utf-8", "replace").rstrip("\r").split("\t")
            if len(p) != 3:
                continue
            g, _, path = p[0].partition("/")
            if path.startswith(self.root):
                self.tr.feed(f"{g}/{path[len(self.root):]}", p[1])

    def fresh(self, st, groups=None):
        """Read on until every group has a round made at st or later: during a stall this waits, it never gives an old value for a new one."""
        end = self.now() + self.LAG
        while True:
            self.pump()
            if self.tr.reached(st, groups):
                return
            if self.now() > end:
                raise Stalled(f"no new round for {self.LAG} s")
            self.sleep(2)

    # --- values -----------------------------------------------------------------------------------------------------
    def traced(self, keys):
        """The keys the trace carries. With many apartments most operator values of the apartments are not traced (make_iot.py
        APT_READ_MANY): they are written twice and not read back."""
        return [k for k in keys if k in self.tr.where]

    def snap(self, keys):
        missing = [k for k in keys if k not in self.tr.where]
        if missing:
            raise KeyError(f"not in the trace (make_iot.py TRACE?): {missing[:5]}")
        self.fresh(self.stamp() - self.ROUND - 3, {self.tr.where[k] for k in keys})      # a round is made every 10 s and up to 2 s on its way
        return self.tr.newest(keys)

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

    def set_confirm(self, values, timeout=None):
        """Write, then wait until every traced value comes back in a round made after the write. `seen`: the simulated time of the first round that
        shows them all, from which a delay is judged; the write itself reached the program at most one round earlier. The next run() starts there."""
        tr = {k: float(v) for k, v in values.items() if k in self.tr.where}
        blind = {k: v for k, v in values.items() if k not in tr}
        since = self.stamp()
        self.set(values)
        end, again, hit = self.now() + (timeout or self.LAG), self.now() + 40, {}
        while len(hit) < len(tr):
            self.pump()
            for k, v in tr.items():
                if k not in hit:
                    hit.update({k: (st, x[SIM_S]) for st, x in reversed(self.tr.batches[self.tr.where[k]]) if st >= since and abs(x[k] - v) <= 1e-4})
            if len(hit) == len(tr) or self.now() > end:
                break
            if self.now() > again and self.tr.reached(since + 2 * self.ROUND):       # rounds came and it is not there: one of a burst can be lost
                self.set({k: values[k] for k in tr if k not in hit}); again = self.now() + 40
            self.sleep(2)
        if blind:                                           # the second write of the untraced ones
            self.set(blind)
        if hit:
            st, self.seen = max(hit.values()); self.cur = max(self.cur, st - 0.5)
            before = [x[SIM_S] for b, x in self.tr.batches[self.tr.where[SIM_S]] if b < st - 0.5 * self.ROUND][-1:]
            self.seen_span = self.seen - before[0] if before else 0.0
        return {k: (self.tr.newest([k])[k] if self.tr.batches[self.tr.where[k]] else None) for k in tr if k not in hit}

    def run(self, sim_seconds, every=None, keys=None, stop=None):
        """The next sim_seconds of simulated time: every round is a row, from where the last run ended or the last write was first seen."""
        pts = [*(keys or []), SIM_S]
        missing = [k for k in pts if k not in self.tr.where]
        if missing:
            raise KeyError(f"not in the trace (make_iot.py TRACE?): {missing[:5]}")
        groups = {self.tr.where[k] for k in keys} if keys else {self.tr.where[SIM_S]}
        rows, t0, last = [], None, self.now()
        while True:
            self.pump()
            ready = min((self.tr.batches[g][-1][0] if self.tr.batches[g] else 0 for g in groups))
            for st, v in self.tr.rows(pts, self.cur, ready):
                last = self.now()
                if t0 is None:
                    t0 = self.run_t0 = v[SIM_S]
                self.cur = st
                t = v[SIM_S] - t0
                rows.append((t, v))
                if (stop and stop(v)) or t >= sim_seconds:
                    if keys:
                        self.given = st
                    return rows if keys else []
            if self.now() - last > self.LAG:
                raise Stalled(f"no new row for {self.LAG} s")
            left = sim_seconds - (rows[-1][0] if rows else 0)
            self.sleep(max(2.0, min(8.0, left / self.warp)))

    def mark(self):
        self.given = self.cur

    def missed(self, keys):
        rows = [(v[SIM_S], v) for _, v in self.tr.rows([*keys, SIM_S], self.given, self.cur)]
        self.given = max(self.given, self.cur)
        return rows

    # --- the judged time ----------------------------------------------------------------------------------------------
    def verdict(self, start, end):
        """(whole?, line) for the trace from start to end; first waits for rounds that are still on their way."""
        try:
            self.fresh(end)
        except Stalled:
            pass                                             # the gap up to `end` is then the hole
        ok, line = trace_rows.verdict(self.tr, start, end)
        return ok, line + ASK.report()


class LiveSim(Live):
    """The live bench on a made-up server: Offline() with the harness's groups, one cycle per second. A poll costs 2 s, a write 3 s.
    stall(t) -> True: nothing is sent in this second, it all comes when the stall ends. lose(t) -> True: the round made then never comes."""
    stall = staticmethod(lambda t: False)
    lose = staticmethod(lambda t: False)
    change = None                                                # change(offline bench): a fault planted in the program

    def __init__(self, apts, log=None):
        import make_iot
        self.o = Offline(apts, log=log)
        if LiveSim.change:
            LiveSim.change(self.o)
        self.names = make_iot.group_points(apts, False)
        self.clk, self.wait_, self.out = 1_700_000_000.0, [], []
        super().__init__(log)

    def layout(self):
        return self.names

    def now(self):
        return self.clk

    def sleep(self, s):
        for _ in range(max(1, int(round(s)))):
            self.o.b.step(); self.clk += 1
            for i, (g, keys) in enumerate(self.names.items()):
                if int(self.clk) % 10 == (3 * i) % 10 and not LiveSim.lose(self.clk - 1_700_000_000):
                    self.wait_.append((g, self.clk, {k: self.o.get(k) for k in keys}))
            if not LiveSim.stall(self.clk - 1_700_000_000):
                self.out += self.wait_; self.wait_ = []

    def start_trace(self):
        pass

    def pump(self):
        self.sleep(2)
        for g, st, v in self.out:
            for k, x in v.items():
                self.tr.feed(f"{g}/{k}", f"{float(x)}|{st}")
        self.out = []

    def set(self, values):
        self.sleep(3); self.o.set(values)
