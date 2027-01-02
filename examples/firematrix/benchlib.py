"""benchlib.py - one interface, two benches, for test.py (same idea as ../apartments/benchlib.py).

    Offline(stage)  the generated .aut files on autsim.py (NOT EBO: an interpreter of the block types used here),
                    bound by binds.json and set up by instances.json, exactly as the server copies would be.
                    stage "damper": ONE damper (Damper + DamperSim) driven by DStim (stage 1, tests D1..D7);
                    stage "plant": everything (64 programs: Cause, Plant, DTest, 29 Effect, 16 Damper, 16 Sim).
                    Base tick 0.1 s; dampers and DStim run every tick (100 ms), the rest every second.
    Live()          the programs on the EBO server through the MQTT harness of make_iot.py (deploy first:
                    README "Deploy"; live results: README "Live on the server"). Commands as JSON on topic fire/cmd, values from a trace that a
                    mosquitto_sub on the EBO machine fills (data groups publish on change; whole seconds only).

Paths are below the server: 'Fire/Cause/Zones/K1', 'Fire/Effects/AH1/Effect/Out/Cmd'. Time is the bench time in
seconds (offline: ticks x 0.1 s; live: wall clock).
"""
import json, math, os, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "..", "scripts")
sys.path.insert(0, HERE)
EFF = json.load(open(os.path.join(HERE, "effects.json")))
SRV, FOLDER = EFF["site"]["server"], EFF["site"]["folder"]


TOUCHED = set()          # every path a test read or wrote (test.py --record-trace -> trace_sets.json -> make_iot.py)


class Offline:
    def __init__(self, stage="plant", base=HERE, damper="S1A"):
        import autsim
        self.b = autsim.Bench(tick=0.1)
        self.base, self._cache = base, {}
        a = lambda n: os.path.join(base, n)
        if stage == "damper":
            D = f"{FOLDER}/Dampers/{damper}"
            self.b.add(f"{SRV}/{D}/Damper", a("Damper.aut"), 0.1)
            self.b.add(f"{SRV}/{D}/Sim", a("DamperSim.aut"), 0.1)
            self.b.add(f"{SRV}/{FOLDER}/Stim", a("DStim.aut"), 0.1)
            from make_damper import STIM_BINDS
            binds = [[f"{D}/Damper/Inputs", pt, f"{SRV}/{FOLDER}/Stim/{src}"] for pt, src in STIM_BINDS]
            binds += [[f"{D}/Damper/Inputs", n, f"{SRV}/{D}/Sim/Model/{n}"] for n in ("Open_LS", "Closed_LS", "Power_OK")]
            binds += [[f"{D}/Sim/Inputs", "Cmd", f"{SRV}/{D}/Damper/Arb/Cmd_Out"]]
            dd = next(x for x in json.load(open(a("dampers.json")))["dampers"] if x["id"] == damper)
            values = {f"{D}/Damper": {"Set/Index": dd["index"], "Set/T_Open_C": dd["commissioning"]["t_open"],
                                      "Set/T_Close_C": dd["commissioning"]["t_close"]},
                      f"{D}/Sim": {"Set/T_Open": dd["model"]["t_open"], "Set/T_Close": dd["model"]["t_close"]}}
        else:
            inst = json.load(open(a("instances.json")))
            for path, aut, cyc in inst["programs"]:
                self.b.add(f"{SRV}/{path}", a(aut), cyc)
            binds = json.load(open(a("binds.json")))
            values = inst["values"]
        miss = self.b.bind(SRV, binds)
        if miss:
            raise SystemExit("bindings that do not resolve:\n  " + "\n  ".join(miss[:20]))
        self._setup = True                                  # the instance values are the deploy's, not the test's
        for prog, vals in values.items():
            for sig, v in vals.items():
                self.set({f"{prog}/{sig}": v})
        self._setup = False
        self.events, self.watch, self._last = [], [], {}

    # --- access ---------------------------------------------------------------------------------------------
    def _r(self, path):
        r = self._cache.get(path)
        if r is None:
            ins, sig = self.b.resolve(f"{SRV}/{path}")
            if sig not in ins.code.by_name:
                raise KeyError(f"{path}: no signal {sig}")
            r = self._cache[path] = (ins, ins.code.by_name[sig], sig)
        return r

    def get(self, path):
        TOUCHED.add(path)
        ins, i, _ = self._r(path)
        return ins.v[i]

    def set(self, values):
        for p, v in values.items():
            if not getattr(self, "_setup", False):
                TOUCHED.add(p)
            ins, i, sig = self._r(p)
            if i not in ins.code.params:
                raise KeyError(f"{p} is not an operator value")
            ins.st["p"][i] = float(v)

    def set_confirm(self, values):
        """Write, run until each value shows on its signal (the next cycle of its program). Returns misses."""
        self.set(values)
        self.run(1.0)
        return {k: self.get(k) for k in values if abs(self.get(k) - float(values[k])) > 1e-6}

    def snap(self, keys):
        return {k: self.get(k) for k in keys}

    @property
    def t(self):
        return round(self.b.t, 3)

    def clock(self, tod_s, wday=None, date=None):
        self.b.set_clock(tod_s, wday, date)

    # --- time ---------------------------------------------------------------------------------------------------
    def log_events(self, paths):
        """Watch signals: every change is an event (time 0.1 s, signal, from, to): the sequence of events."""
        self.watch = [(p, self._r(p)) for p in paths]
        self._last = {p: ins.v[i] for p, (ins, i, _) in self.watch}

    def _tick_events(self):
        for p, (ins, i, _) in self.watch:
            v = ins.v[i]
            if v != self._last[p]:
                self.events.append((self.t, p, self._last[p], v)); self._last[p] = v

    def run(self, seconds, keys=None, stop=None, every=0.1):
        """Advance by `seconds`; rows (t, snap) of `keys` every `every` s; stop(snap) ends early. Returns rows."""
        n = max(1, int(round(seconds / self.b.tick)))
        rows, nxt = [], 0.0
        for _ in range(n):
            self.b.step()
            if self.watch:
                self._tick_events()
            if keys is not None and self.t + 1e-9 >= nxt:
                s = self.snap(keys); rows.append((self.t, s)); nxt = self.t + every
                if stop and stop(s):
                    break
        return rows

    def until(self, cond, max_s, keys, every=0.1):
        """Run until cond(snap) holds (max_s at most). Returns (bench time when it held or None, rows)."""
        rows = self.run(max_s, keys, cond, every)
        hit = next((t for t, s in rows if cond(s)), None)
        return hit, rows


class NoAnswer(RuntimeError):
    """No answer with the number of the call came: nothing was read, so nothing can be judged."""


class Ask:
    """Calls into the EBO machine, every one with a number of its own that the answer must begin with. An answer without it belongs to an earlier call and is
    refused: an old reading would count as the present one. The refused call did run: only questions are asked again."""

    def __init__(self, call):
        self.call, self.n, self.refused = call, 0, 0

    def __call__(self, ps, tries=1):
        """The text of the answer (may be empty); None when no answer with the right number came."""
        for _ in range(tries):
            self.n += 1
            tag = f"#{os.getpid()}.{self.n}#"
            out = (self.call(f"'{tag}'; {ps}") or "").lstrip()
            if out.startswith(tag):
                return out[len(tag):].lstrip("\r\n")
            self.refused += bool(out)
        return None


class Live:
    """The programs on the EBO server (deploy first; README "Deploy"). Mirrors ../apartments/benchlib.Live:
    commands go as {"pointId": "<server>/<path>", "value": v} on topic fire/cmd through the harness client; values
    come from a mosquitto_sub trace on the EBO machine. The trace publishes on change only: a test waits for a value
    to arrive, it never takes one snapshot as the truth. Whole seconds only (mosquitto_sub %U is refused there)."""
    W = os.environ.get("FIRE_WORK", r"C:\agentwork\ebo\fire")          # a share works too
    MQ = r"C:\Program Files\mosquitto"

    def __init__(self):
        self.E = os.path.join(SCRIPTS, "ebo.sh")
        self.ask_ = Ask(lambda x: subprocess.run([self.E, "sys", x], capture_output=True, text=True, timeout=240).stdout)
        self.root = SRV.lstrip("/") + "/"
        self.t0 = time.time()
        self.events, self.watch = [], []
        self.start_trace()

    def sh(self, ps, tries=1):
        """A command: "" when its answer was lost (it ran)."""
        return self.ask_(ps, tries) or ""

    def ask(self, ps):
        """A question, asked up to 4 times; never "" for a lost answer: an empty text would read as "not seen", a missing line count as line 0."""
        out = self.ask_(ps, 4)
        if out is None:
            raise NoAnswer("4 calls without an answer of their own")
        return out

    def start_trace(self):
        # a fresh trace per test; it holds every point only after the first snapshot round (snap/, every 60 s)
        self.sh(f"Get-Process mosquitto_sub -ea 0 | Stop-Process -Force; Start-Sleep 1; "
                f"New-Item -ItemType Directory -Force '{self.W}' | Out-Null; "
                f"if (Test-Path '{self.W}\\trace.txt') {{ New-Item -ItemType Directory -Force '{self.W}\\raw' | Out-Null; "      # the raw trace is the evidence: kept
                f"Move-Item '{self.W}\\trace.txt' ('{self.W}\\raw\\' + (Get-Date -Format yyyyMMdd-HHmmss) + '.txt') }}; "
                f"Start-Process '{self.MQ}\\mosquitto_sub.exe' -ArgumentList '-h 127.0.0.1 -t \"{self.root}#\" "
                f"-t \"snap/{self.root}#\" -F \"%t\t%p\"' -RedirectStandardOutput '{self.W}\\trace.txt' "
                f"-WindowStyle Hidden; Start-Sleep 75")

    def snap_all(self, tail=40000):
        # the last value per topic in the file with its line number (_ps_last), event (topic) or minute snapshot
        # (snap/topic, make_iot.py): the later line wins. An event group can drop a change (a client sends ~88
        # points a round); the next snapshot then carries it.
        lines = self._ps_last(tail).splitlines()
        out, when = {}, {}
        for line in lines:
            if "\t" in line:
                k, v = line.split("\t", 1)
                n, v = v.split("|", 1) if "|" in v else ("0", v)
                if k.startswith("snap/"):
                    k = k[5:]
                if not k.startswith(self.root):
                    continue
                k = k[len(self.root):]
                if k in when and when[k] > int(n):
                    continue
                when[k] = int(n)
                v = v.strip().lower()
                try:
                    out[k] = 1.0 if v == "true" else 0.0 if v == "false" else float(v.replace(",", "."))
                except ValueError:
                    out[k] = v
        return out

    def mark(self):
        """Lines in the trace so far: seen() looks only after this."""
        out = self.ask(f"(Get-Content '{self.W}\\trace.txt' | Measure-Object -Line).Lines")
        return int(out.strip().splitlines()[-1])

    def history(self, path, since):
        """The values `path` took in the trace after line `since`, in order, repeats dropped (events and
        snapshots both: a short state is caught even between polls)."""
        out = self.ask(f"Get-Content '{self.W}\\trace.txt' | Select-Object -Skip {since} | "
                      f"Select-String -SimpleMatch '{self.root}{path}' | % {{ $_.Line }}")
        vals = []
        for line in out.splitlines():
            if "\t" in line and line.split("\t", 1)[0].endswith(path):
                v = line.split("\t", 1)[1].strip().lower()
                try:
                    v = 1.0 if v == "true" else 0.0 if v == "false" else float(v)
                except ValueError:
                    continue
                if not vals or vals[-1] != v:
                    vals.append(v)
        return vals

    def seen(self, path, value, since):
        """Did `path` (event or snapshot) take `value` in the trace after line `since`? For pulses shorter than a
        poll (Reset_Refused holds 10 s)."""
        out = self.ask(f"Get-Content '{self.W}\\trace.txt' | Select-Object -Skip {since} | "
                      f"Select-String -SimpleMatch '{self.root}{path}' | % {{ $_.Line }}")
        for line in out.splitlines():
            if "\t" in line:
                k, v = line.split("\t", 1)
                v = v.strip().lower()
                v = 1.0 if v == "true" else 0.0 if v == "false" else v
                try:
                    if k.endswith(path) and float(v) == float(value):
                        return True
                except ValueError:
                    pass
        return False

    def _ps_last(self, tail=40000):
        return self.ask(f"$h=@{{}}; $i=0; Get-Content '{self.W}\\trace.txt' -Tail {tail} | % {{ $p = $_.Split(\"`t\",2); "
                       f"if ($p.Count -eq 2) {{ $h[$p[0]] = '' + $i + '|' + $p[1] }}; $i++ }}; "
                       f"$h.GetEnumerator() | % {{ $_.Key + \"`t\" + $_.Value }}")

    def snap(self, keys):
        s = self.snap_all()
        miss = [k for k in keys if k not in s]
        if miss:                                  # not sent yet: one snapshot round (60 s) and a read again
            time.sleep(65)
            s = self.snap_all()
            miss = [k for k in keys if k not in s]
        if miss:
            raise KeyError(f"not in the trace yet (make_iot.py groups?): {miss[:5]}")
        return {k: s[k] for k in keys}

    def get(self, path):
        return self.snap([path])[path]

    def set(self, values):
        cmds = []
        for i, (p, v) in enumerate(values.items()):
            msg = json.dumps({"pointId": f"{SRV}/{p}", "value": v})
            cmds.append(f"[IO.File]::WriteAllText('{self.W}\\m{i}.json', '{msg}'); "
                        f"& '{self.MQ}\\mosquitto_pub.exe' -h 127.0.0.1 -t fire/cmd -f '{self.W}\\m{i}.json'")
        for i in range(0, len(cmds), 20):      # each sent twice: a write over MQTT gets lost now and then (findings),
            self.sh("; ".join(cmds[i:i + 20]) + "; Start-Sleep 2; " + "; ".join(cmds[i:i + 20]) + "; 'sent'")
            # a value, not a toggle: the second copy changes nothing

    def set_confirm(self, values, timeout=130):     # trace lag plus one snapshot round (60 s)
        self.set(values)
        end = time.time() + timeout
        while True:
            try:
                s = self.snap(list(values))
                bad = {k: s[k] for k in values if abs(float(s[k]) - float(values[k])) > 1e-4}
            except KeyError as e:
                bad = {"missing": str(e)}
            if not bad or time.time() > end:
                return bad
            time.sleep(2)

    @property
    def t(self):
        return time.time() - self.t0

    def log_events(self, paths):
        """The sequence of events live: every poll of the trace while a test waits (run / until) compares the watched
        signals with the poll before; a change is an event at the poll's time (5 s resolution plus the trace's lag,
        so live times are judged loosely, test.py LIVE_EARLY / LIVE_LATE)."""
        self.watch, self._last = list(paths), {}

    def _poll(self):
        s = self.snap_all()
        for p in self.watch:
            if p in s:
                v = s[p]
                if p in self._last and v != self._last[p]:
                    self.events.append((self.t, p, self._last[p], v))
                self._last[p] = v
        return s

    def run(self, seconds, keys=None, stop=None, every=5.0):
        end, rows = time.time() + seconds, []
        while True:
            if self.watch:
                self._poll()
            if keys:
                s = self.snap(keys); rows.append((self.t, s))
                if stop and stop(s):
                    break
            if time.time() >= end:
                break
            time.sleep(min(every, max(0.5, end - time.time())))
        return rows

    LAG = 60                                   # the trace lags its cause (skill findings): every wait gets this on top

    def until(self, cond, max_s, keys, every=5.0):
        rows = self.run(max_s + self.LAG, keys, cond, every)
        hit = next((t for t, s in rows if cond(s)), None)
        return hit, rows
