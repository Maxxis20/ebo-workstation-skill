"""benchlib.py - one interface, two benches, for test.py (same idea as ../firematrix/benchlib.py).

    Offline(copies)  the generated .aut files on autsim.py (NOT EBO: an interpreter of the block types used here),
                     bound by binds.json and set up by instances.json, exactly as the server copies would be.
                     copies: ("Main",) for stages 1-2, ("Main", "Base") for the stage-3 tests with the baseline.
                     Every program runs once per wall second (tick 1 s); the plant clock runs Warp plant seconds per
                     cycle (Site/Clock/Warp, set by the test: 10 for most tests, so dt = 10 s).
    Live()           the programs on the EBO server through the MQTT harness (make_iot.py; deployed by README
                     "Deploy checklist", run on the server: results/live/). Commands as JSON on topic hpp/cmd. Values
                     from a mosquitto_sub trace file on the EBO machine, of which every poll reads only the new part.
                     The trace is a list of BATCHES per group (one publish round of one Data Group: every point of
                     the group, one publish stamp, the plant clock Tp in it). A row is one batch of group J (all
                     signals the test compares) plus, for the other points, the batch of their group nearest in
                     time. No row mixes publish rounds of J, and no row is lost between two polls or two traces.
    LiveSim(name)    the Live code path on this machine (test.py --live-sim): the offline bench with BOTH copies
                     (as on the server) behind a stand-in for that trace: every group a batch per 10 s, each group at
                     its own phase, 2 s late; a poll costs 3 s, a write 3 s. All tests of one run share ONE bench,
                     as on the server, so what a test leaves behind meets the next one. It proves the live test
                     logic, not the server.

Paths are below the server: 'HPP/Main/Units/HP01/HP/Seq/Step'. Bench time `t` is wall seconds; `tp` plant seconds.
"""
import base64, json, os, signal, subprocess, sys, time, zlib

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "..", "scripts")
sys.path.insert(0, HERE)
CFG = json.load(open(os.path.join(HERE, "heatpumps.json")))
SRV, FOLDER = CFG["site"]["server"], CFG["site"]["folder"]
TOUCHED = set()


class Cut(RuntimeError):
    """The connection to the bench is gone (no batch, no answer): nothing was measured, so nothing can be judged."""


def call(cmd, timeout):
    """Run a command, output captured. When it hangs, the whole process group goes: a child that keeps the pipe open (ssh) would
    hold this program for good. Raises Cut."""
    try:
        p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                             start_new_session=True)
    except OSError as ex:
        raise Cut(f"{os.path.basename(cmd[0])}: {ex}")
    try:
        out, err = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        p.wait()
        raise Cut(f"{os.path.basename(cmd[0])}: no answer in {timeout:.0f} s")
    return subprocess.CompletedProcess(cmd, p.returncode, out, err)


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


ASK = Ask(lambda ps: call([os.environ.get("EBO_DRIVER") or os.path.join(SCRIPTS, "ebo.sh"), "sys", ps], 240).stdout)


class Offline:
    def __init__(self, copies=("Main",)):
        import autsim
        self.b = autsim.Bench(tick=1.0)
        self._cache = {}
        inst = json.load(open(os.path.join(HERE, "instances.json")))
        keep = lambda path, cp: cp == "" or cp in copies
        for path, aut, cyc, cp in inst["programs"]:
            if keep(path, cp):
                self.b.add(f"{SRV}/{path}", os.path.join(HERE, aut), cyc)
        binds = [b for b in json.load(open(os.path.join(HERE, "binds.json")))
                 if any(f"{SRV}/{b[0]}".startswith(p + "/") or f"{SRV}/{b[0]}" == p for p in self.b.inst)
                 and any(b[2].startswith(p + "/") for p in self.b.inst)]
        miss = self.b.bind(SRV, binds)
        if miss:
            raise SystemExit("bindings that do not resolve:\n  " + "\n  ".join(miss[:20]))
        self._setup = True
        for prog, vals in inst["values"].items():
            if f"{SRV}/{prog}" in self.b.inst:
                for sig, v in vals.items():
                    self.set({f"{prog}/{sig}": v})
        self._setup = False

    def _r(self, path):
        r = self._cache.get(path)
        if r is None:
            ins, sig = self.b.resolve(f"{SRV}/{path}")
            if sig not in ins.code.by_name:
                raise KeyError(f"{path}: no signal {sig}")
            r = self._cache[path] = (ins, ins.code.by_name[sig])
        return r

    def get(self, path):
        TOUCHED.add(path)
        ins, i = self._r(path)
        return ins.st["p"][i] if i in ins.code.params else ins.v[i]      # an operator value: as written

    def set(self, values):
        for p, v in values.items():
            if not self._setup:
                TOUCHED.add(p)
            ins, i = self._r(p)
            if i not in ins.code.params:
                raise KeyError(f"{p} is not an operator value")
            ins.st["p"][i] = float(v)

    def set_confirm(self, values):
        """Offline an operator value is in place at once (the next cycle reads it): no cycle runs here, so a test's
        trace has no unrecorded cycles. Live waits for the value to come back through the trace."""
        self.set(values)
        return {k: self.get(k) for k in values if abs(self.get(k) - float(values[k])) > 1e-6}

    def snap(self, keys):
        return {k: self.get(k) for k in keys}

    @property
    def t(self):
        return self.b.t

    def run(self, seconds, keys=None, stop=None, every=1.0):
        n = max(1, int(round(seconds / self.b.tick)))
        rows, nxt = [], 0.0
        for _ in range(n):
            self.b.step()
            if keys is not None and self.t + 1e-9 >= nxt:
                s = self.snap(keys); rows.append((self.t, s)); nxt = self.t + every
                if stop and stop(s):
                    break
        return rows


class Live:
    """The programs on the EBO server (deploy first; README "Deploy checklist"). Same calls as Offline, plus until(),
    mark() and tp_now(). Time `t` is wall seconds; every batch also carries the EBO machine's own publish stamp."""
    W = r"C:\agentwork\ebo\hpp"
    MQ = r"C:\Program Files\mosquitto"
    DEAD = 300                                 # no row for so long: cut. A read that only stalls gets its rows later
    LAG = 60                                   # added to every wall-clock limit
    ROUND = 10.0                               # publish round of every group (make_iot.py)
    TOPIC = "hpp/cmd"
    TPK = f"{FOLDER}/Site/Clock/Tp"

    def __init__(self, copies=("Main",), name=None):
        self.E = os.environ.get("EBO_DRIVER") or os.path.join(SCRIPTS, "ebo.sh")
        self.root = SRV.lstrip("/") + "/"
        self.name = name
        self.groups = self.layout()
        self.where = {k: g for g, keys in self.groups.items() for k in keys if k != self.TPK}
        self.J = next(iter(self.groups))
        self.batches = {g: [] for g in self.groups}          # group -> [(publish stamp, Tp, {point: value})]
        self.open_ = {g: {} for g in self.groups}
        self.cursor, self.short, self.back, self.wrote = 0, 0, 0, {}
        self.off, self.rest = 0, b""
        self.t0 = self.now()
        self.start_trace()

    def layout(self):
        d = json.load(open(os.path.join(HERE, "iot.json")))
        if self.name not in d["trace_for"]:
            raise SystemExit(f"the harness on the server traces {d['trace_for']}, not {self.name}: ./set_trace.sh {self.name}")
        return d["trace"]

    # --- the clock of the bench (LiveSim runs its own) ---------------------------------------------------------
    def now(self):
        return time.time()

    def sleep(self, s):
        time.sleep(s)

    @property
    def t(self):
        return self.now() - self.t0

    def stamp(self):
        """The EBO machine's clock now (its publish stamps; that clock may be months off)."""
        return self.now() + self.skew

    # --- the EBO machine ----------------------------------------------------------------------------------------
    def sh(self, ps):
        return ASK(ps) or ""                                   # "": the answer was lost or belonged to another call; every caller reads on or asks again

    def start_trace(self):
        # through WMI: a process started from the command channel's own shell keeps that call open until its timeout
        self.sh(f"Get-Process mosquitto_sub -ea 0 | Stop-Process -Force; Start-Sleep 1; "
                f"New-Item -ItemType Directory -Force '{self.W}' | Out-Null; Remove-Item '{self.W}\\trace.txt' -ea 0; "
                f"[IO.File]::WriteAllText('{self.W}\\sub.cmd', '\"{self.MQ}\\mosquitto_sub.exe\" -h 127.0.0.1 "
                f"-t \"+/{self.root}{FOLDER}/#\" -F \"%%t|%%p\" > \"{self.W}\\trace.txt\"'); "
                f"Invoke-CimMethod Win32_Process -MethodName Create -Arguments @{{CommandLine='cmd /c {self.W}\\sub.cmd'}} "
                f"| Out-Null")
        best = None
        for _ in range(3):                                      # clock of the EBO machine: the shortest call counts
            a = self.now()
            v = self.sh("[DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()").strip()
            b = self.now()
            if v.isdigit() and (best is None or b - a < best[0]):
                best = (b - a, int(v) / 1000 - (a + b) / 2)
        if best is None:
            raise Cut("the EBO machine does not answer")
        self.skew = best[1]

    def read_new(self):
        """The bytes the trace file grew by since the last read (deflated on the way)."""
        ps = (f"$f=[IO.File]::Open('{self.W}\\trace.txt','Open','Read','ReadWrite'); $n=[Math]::Min($f.Length-{self.off},4000000); "
              f"if($n -le 0){{'none'}}else{{[void]$f.Seek({self.off},0); $b=New-Object byte[] $n; $r=$f.Read($b,0,$n); "
              "$m=New-Object IO.MemoryStream; $z=New-Object IO.Compression.DeflateStream($m,[IO.Compression.CompressionMode]::Compress); "
              "$z.Write($b,0,$r); $z.Close(); [Convert]::ToBase64String($m.ToArray())}; $f.Close()")
        try:
            s = "".join(self.sh(ps).split())
        except Cut:                                            # one read that hangs loses nothing: run() gives up after DEAD
            return b""
        if s in ("", "none"):                                  # an empty answer happens: the next poll reads on
            return b""
        try:
            d = zlib.decompress(base64.b64decode(s, validate=True), -15)
        except (ValueError, zlib.error):
            return b""
        self.off += len(d)
        return d

    def pump(self):
        """Read on in the trace and close every batch that is complete."""
        *lines, self.rest = (self.rest + self.read_new()).split(b"\n")
        for ln in lines:
            try:
                topic, v, st = ln.decode("utf-8", "replace").strip().split("|")
                g, k = topic.split("/", 1)
                k = k[len(self.root):]
                x = {"true": 1.0, "false": 0.0}.get(v.lower())
                x, st = float(v.replace(",", ".")) if x is None else x, float(st)
            except ValueError:
                continue
            if g not in self.groups:
                continue
            o = self.open_[g]
            if o and (k in o["v"] or abs(st - o["st"]) > self.ROUND / 2):      # the next round began: a point was lost
                self.short += 1; o = self.open_[g] = {}
            if not o:
                o.update(st=st, v={})
            o["v"][k] = x
            if len(o["v"]) == len(self.groups[g]):
                self.close(g, o["st"], o["v"]); self.open_[g] = {}

    def close(self, g, st, v):
        b = self.batches[g]
        if b and st < b[-1][0]:                                 # replayed values (a queue in the client): never a row
            self.back += 1; return
        b.append((st, v[self.TPK], v))

    def fresh(self, keys, st):
        """Wait until every group of keys has a batch published at or after st (EBO machine's clock)."""
        gs = {self.where.get(k, self.J) for k in keys}
        miss = [k for k in keys if k != self.TPK and k not in self.where]
        if miss:
            raise KeyError(f"not in the trace (set_trace.sh <test>?): {miss[:5]}")
        end = self.now() + self.LAG
        while True:
            self.pump()
            if all(self.batches[g] and self.batches[g][-1][0] >= st for g in gs):
                return
            if self.now() > end:
                raise Cut(f"no complete batch of {sorted(gs)} for {self.LAG} s (batches so far "
                                   f"{ {g: len(b) for g, b in self.batches.items()} }, incomplete {self.short})")
            self.sleep(2)

    def snap(self, keys):
        """The newest batch of every key's group, not older than the last row a trace gave."""
        b = self.batches[self.J]
        self.fresh(keys, b[self.cursor - 1][0] - self.ROUND / 2 if self.cursor else 0)
        return {k: self.batches[self.where.get(k, self.J)][-1][2][k] for k in keys}

    def get(self, path):
        return self.snap([path])[path]

    def echo(self, k, v, since):
        """(a batch published from `since` on shows k = v, stamp of the newest batch of its group)."""
        b = self.batches[self.J if k == self.TPK else self.where[k]]
        hit = False
        for st, _tp, x in reversed(b):
            if st < since:
                break
            hit |= abs(x[k] - v) < 1e-4
        return hit, b[-1][0] if b else 0.0

    def last(self, path):
        """The value a command point has now: as written, else as traced."""
        return self.wrote[path] if path in self.wrote else self.get(path)

    def tp_now(self, warp):
        """Plant time now: the newest batch of J, carried on at the warp to this moment."""
        if not self.batches[self.J]:
            self.fresh([self.TPK], 0)
        st, tp, _v = self.batches[self.J][-1]
        return tp + max(0.0, self.stamp() - st) * warp

    def set(self, values):
        # one mosquitto_pub reads the messages line by line: one process per value took 2 s each on the server machine
        msgs = [json.dumps({"pointId": f"{SRV}/{p}", "value": v}) for p, v in values.items()]
        for i in range(0, len(msgs), 40):
            ps = (f"[IO.File]::WriteAllText('{self.W}\\cmd.txt', '" + "`n".join(msgs[i:i + 40]).replace("`n", "'+[char]10+'") +
                  f"'+[char]10); cmd /c '\"{self.MQ}\\mosquitto_pub.exe\" -h 127.0.0.1 -t {self.TOPIC} -l < {self.W}\\cmd.txt'; "
                  f"if ($LASTEXITCODE -eq 0) {{ 'sent' }}")
            try:
                out = self.sh(ps)
            except Cut:
                out = ""
            if "sent" not in out:            # the command channel answers empty (or hangs) now and then: once more, safe because
                self.sleep(5)                # every command writes an absolute value
                out = self.sh(ps)
            if "sent" not in out:
                raise Cut(f"command batch not sent: {out[-200:]!r}")
        self.wrote.update(values)

    def set_confirm(self, values, timeout=None):
        """Write, then wait until every value comes back in a batch published after the write. Writes over MQTT get
        lost now and then (skill findings): the missing ones are sent again every 25 s. Returns what did not arrive."""
        end = self.now() + (timeout or self.LAG)
        self.set(values)
        st, again = self.stamp(), self.now() + 25
        while True:
            self.pump()
            bad = {}
            for k, v in values.items():
                b = self.batches[self.where[k]]
                x = b[-1][2][k] if b and b[-1][0] >= st else None
                if x is None or abs(x - float(v)) > 1e-4:
                    bad[k] = x
            if not bad or self.now() > end:
                return bad
            if self.now() > again:
                self.set({k: values[k] for k in bad}); again = self.now() + 25
            self.sleep(2)

    # --- rows -----------------------------------------------------------------------------------------------------
    def mark(self):
        """The next trace starts at the newest batch (a new plant clock: older rows belong to the time before)."""
        self.cursor = max(0, len(self.batches[self.J]) - 1)

    def rows(self, keys):
        """The rows since the last call: one per batch of J, as soon as the other groups are past it."""
        others = {g: [k for k in keys if self.where.get(k) == g] for g in self.groups if g != self.J}
        others = {g: ks for g, ks in others.items() if ks}
        mine = [k for k in keys if k == self.TPK or self.where.get(k) == self.J]
        out, half = [], self.ROUND / 2
        jb = self.batches[self.J]
        while self.cursor < len(jb):
            st, _tp, v = jb[self.cursor]
            if any(not self.batches[g] or self.batches[g][-1][0] < st + half for g in others) and \
                    self.stamp() < st + 3 * self.ROUND:
                break
            r = {k: v[k] for k in mine}
            for g, ks in others.items():
                near = min(self.batches[g][-400:], key=lambda b: abs(b[0] - st), default=None)
                if near is None:
                    raise Cut(f"no complete batch of group {g} in the trace")
                r.update({k: near[2][k] for k in ks})
            self.cursor += 1
            out.append((st, r))
        return out

    def run(self, seconds, keys=None, stop=None, every=8.0):
        """Wall seconds; the rows (publish stamp, values) of that time; stop(row) ends early, after that row."""
        end, out = self.now() + seconds, []
        seen = -1, self.now()
        while True:
            if keys:
                self.pump()
                new = self.rows(keys)
                if stop:
                    n = next((i for i, (_t, r) in enumerate(new) if stop(r)), None)
                    if n is not None:
                        self.cursor -= len(new) - n - 1
                        return out + new[:n + 1]
                out += new
            if self.now() >= end:
                return out
            if len(self.batches[self.J]) != seen[0]:
                seen = len(self.batches[self.J]), self.now()
            if keys and self.now() - seen[1] > self.DEAD:                  # do not wait for the end of a trace that is dead
                raise Cut(f"no trace row for {self.now() - seen[1]:.0f} s")
            self.sleep(min(every, max(0.5, end - self.now())))

    def until(self, cond, max_s, keys, every=2.0):
        """Run until cond(row) holds, at most max_s + LAG wall seconds. Returns (True or None, rows)."""
        rows = self.run(max_s + self.LAG, keys, cond, every)
        return (True if rows and cond(rows[-1][1]) else None), rows


class LiveSim(Live):
    """The Live calls on the offline bench (test.py --live-sim): see the module text. Bench seconds = wall seconds."""
    POLL, WRITE, LATE = 3.0, 3.0, 2.0
    lose = None                                                 # lose(values, sim): this write never arrives
    drop = None                                                 # drop(group, values, sim): this batch is lost on its way
    shared = None                                               # one bench for all tests of a run, as on the server

    def __init__(self, copies=("Main",), name=None):
        if LiveSim.shared is None:
            LiveSim.shared = Offline(tuple(CFG["site"]["copies"]))             # the server runs every copy
        self.o, self.skew = LiveSim.shared, 0.0
        super().__init__(copies, name)

    def layout(self):
        import make_iot
        return dict(make_iot.groups(*make_iot.trace_points(self.name)))

    def now(self):
        return self.o.t

    def sleep(self, s):
        for _ in range(max(1, int(round(s)))):
            self.o.b.step()
            for i, (g, keys) in enumerate(self.groups.items()):
                if int(self.o.t) % 10 == (3 * i) % 10:
                    v = {k: self.o.get(k) for k in keys}
                    if not (LiveSim.drop and LiveSim.drop(g, v, self)):
                        self.sent.append((self.o.t, g, v))

    def start_trace(self):
        self.sent = []
        self.sleep(5)

    def pump(self):
        self.sleep(self.POLL)
        while self.sent and self.sent[0][0] <= self.o.t - self.LATE:
            st, g, v = self.sent.pop(0)
            self.close(g, st, v)

    def set(self, values):
        self.sleep(self.WRITE)
        if not (LiveSim.lose and LiveSim.lose(values, self)):
            self.o.set(values)
        self.wrote.update(values)
