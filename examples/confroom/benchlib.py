"""benchlib.py - drive the floor on the EBO server from the engineering computer, for test.py.

The EBO machine runs a Mosquitto broker that this computer cannot reach. Every action goes through the skill's command channel
(`ebo.sh sys`): a command is a JSON message published on `confroom/cmd` (the floor's MQTT client writes it to the
point named by its path), the read-back is a trace file that a `mosquitto_sub` on the EBO machine fills with what the floor's data groups
publish: every group as a whole every 10 s, every value with the server's own time stamp (make_iot.py).

EVERY round of the trace is looked at, in order, with its own time (trace_rows.py). The server sends late now and then: nothing for 26 to 45 s, then
all of it. A look at the newest value is blind in that time and takes the end of a stall for the moment of the event.
    cur      up to here (stamp) the rounds were looked at; wait() and sample() go on from there
    at       stamp of the last round looked at
    event()  (before, seen): the last thing that happened, a write or the end of a wait: it came after the round `before` and is in the round `seen`.
             Delays are counted from there and never from the moment this computer meant to write.

    BenchSim   the same code on a made-up server: floor, room models and air handling unit in ../heatpump/autsim.py, stalls and losses on order
               (test.py --live-sim). It proves the logic of the tests, not the server.
"""
import base64, json, os, subprocess, sys, time, zlib
import trace_rows

HERE = os.path.dirname(os.path.abspath(__file__))
E = os.path.join(HERE, "..", "..", "scripts", "ebo.sh")
W = r"C:\agentwork\ebo\cr"
MQ = r"C:\Program Files\mosquitto"
SRV = os.environ.get("EBO_SERVER_PATH", "/Server 1")
FLOOR = "Floor1"
ROUND_S = trace_rows.ROUND_S                       # the harness publishes every group as a whole this often (make_iot.py)
TOPIC_ROOT = SRV.lstrip("/")                      # EBO publishes a point under its path without the leading slash


ASK = trace_rows.Ask(lambda ps: subprocess.run([E, "sys", ps], capture_output=True, text=True, timeout=240).stdout)


def sh(ps, tries=1):
    return ASK(ps, tries)


def key_of(path, floor=FLOOR):
    """'/Server 1/Floor1/CR103/Room/Ctrl/Mode' -> 'CR103/Room/Ctrl/Mode'; the unit's points -> 'AHU01/AHU/...'; a key stays a key."""
    if not path.startswith("/"):
        return path
    k = path[len(SRV) + 1:]
    return k[len(floor) + 1:] if k.startswith(floor + "/") else k


class Stalled(RuntimeError):
    """The trace gave nothing for LAG seconds."""


class Bench:
    LAG = 240                                      # s without a new round: given up (stalls of 45 s and a backup of 112 s were seen)

    def __init__(self, floor=FLOOR, log=None):
        self.floor, self.log = floor, log or (lambda s: print(s, flush=True))
        self.base = f"{SRV}/{floor}"
        self.tr = trace_rows.Rounds(self.layout())
        self.rest, self.skew, self.off = b"", 0.0, 0
        self.pending, self.since, self.ev = {}, 0.0, (0.0, 0.0)
        self.sync()
        self.fresh(self.stamp())
        self.cur = self.at = self.stamp() - ROUND_S

    def layout(self):
        d = json.load(open(os.path.join(HERE, "iot.json")))
        if "groups" not in d:
            raise SystemExit("iot.json has no groups: set_trace.sh <room|floor>")
        return d["groups"]

    # --- clocks -----------------------------------------------------------------------------------------------
    def now(self):
        return time.time()

    def sleep(self, s):
        time.sleep(s)

    def stamp(self):
        """The clock of the EBO machine, which stamps the trace."""
        return self.now() + self.skew

    def sync(self):
        """What is in the trace file already belongs to the test before; the difference of the two clocks (the shortest call counts)."""
        n = sh(f"$f=[IO.File]::Open('{W}\\trace.txt','Open','Read','ReadWrite'); $f.Length; $f.Close()", 3).split()
        if not (n and n[-1].isdigit()):
            raise RuntimeError("no length of the trace file")
        self.off = int(n[-1])
        best = None
        for _ in range(3):
            a = self.now(); v = sh("[DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()").strip(); b = self.now()
            if v.isdigit() and (best is None or b - a < best[0]):
                best = (b - a, int(v) / 1000 - (a + b) / 2)
        if best is None:
            raise RuntimeError("the EBO machine does not answer")
        self.skew = best[1]

    # --- trace ----------------------------------------------------------------------------------------------
    @staticmethod
    def start_trace(floor=FLOOR):
        ps = (f"Get-CimInstance Win32_Process -Filter \"Name='mosquitto_sub.exe'\" | ? {{ $_.CommandLine -like '*/{floor}/*' }} | "
              f"% {{ Stop-Process -Id $_.ProcessId -Force }}; Start-Sleep 1; "
              f"if (Test-Path '{W}\\trace.txt') {{ New-Item -ItemType Directory -Force '{W}\\raw' | Out-Null; "      # the raw trace is the evidence: kept
              f"Move-Item '{W}\\trace.txt' ('{W}\\raw\\' + (Get-Date -Format yyyyMMdd-HHmmss) + '.txt') }}; "
              f"Start-Process '{MQ}\\mosquitto_sub.exe' -ArgumentList '-h 127.0.0.1 -t \"+/{TOPIC_ROOT}/{floor}/#\" "
              f"-t \"+/{TOPIC_ROOT}/AHU01/#\" -F \"%t\t%p\t%I\"' -RedirectStandardOutput '{W}\\trace.txt' -WindowStyle Hidden; "
              f"Start-Sleep 2; (Get-Process mosquitto_sub).Count")
        return sh(ps).strip()

    def read_new(self):
        """The bytes the trace file grew by since the last read (packed on the way). An empty answer: the next read goes on from the same place."""
        ps = (f"$f=[IO.File]::Open('{W}\\trace.txt','Open','Read','ReadWrite'); $n=[Math]::Min($f.Length-{self.off},4000000); "
              f"if($n -le 0){{'none'}}else{{[void]$f.Seek({self.off},0); $b=New-Object byte[] $n; $r=$f.Read($b,0,$n); "
              "$m=New-Object IO.MemoryStream; $z=New-Object IO.Compression.DeflateStream($m,[IO.Compression.CompressionMode]::Compress); "
              "$z.Write($b,0,$r); $z.Close(); [Convert]::ToBase64String($m.ToArray())}; $f.Close()")
        try:
            t = "".join(sh(ps).split())
            d = b"" if t in ("", "none") else zlib.decompress(base64.b64decode(t, validate=True), -15)
        except (ValueError, zlib.error, subprocess.TimeoutExpired):
            return b""
        self.off += len(d)
        return d

    def pump(self):
        *lines, self.rest = (self.rest + self.read_new()).split(b"\n")
        for ln in lines:
            p = ln.decode("utf-8", "replace").rstrip("\r").split("\t")
            if len(p) == 3:
                g, _, path = p[0].partition("/")
                self.tr.feed(f"{g}/{key_of('/' + path, self.floor)}", p[1])

    def fresh(self, st):
        """Read on until every group has a round made at st or later: during a stall this waits, it never gives an old value for a new one."""
        end = self.now() + self.LAG
        while True:
            self.pump()
            if self.tr.reached(st):
                return
            if self.now() > end:
                raise Stalled(f"no new round for {self.LAG} s")
            self.sleep(2)

    def snap(self):
        """Newest value of every traced point, made in the last round: {'CR103/Room/Ctrl/Mode': 1.0, ..., 'AHU01/AHU/Inputs/TE2': 17.9}."""
        self.fresh(self.stamp() - ROUND_S - 3)
        return self.tr.newest()

    def follow(self, seconds, keys=None):
        """Every round made in the next `seconds` after `cur`, as (stamp, {point: value}), as soon as it is here."""
        pts = list(keys or self.tr.where); end, last = self.cur + seconds, self.now()
        gs = {self.tr.where[k] for k in pts}
        while self.cur < end:
            self.pump()
            ready = min((self.tr.batches[g][-1][0] if self.tr.batches[g] else 0) for g in gs)
            for st, v in self.tr.rows(pts, self.cur, ready):
                last = self.now(); self.cur = self.at = st
                yield st, v
                if st >= end:
                    return
            if self.now() - last > self.LAG:
                raise Stalled(f"no new row for {self.LAG} s")
            self.sleep(2)

    def series(self, keys, since=0.0):
        """Every round so far (up to `at`) from the stamp `since` on, [(stamp, {point: value})]."""
        return self.tr.rows(list(keys), since - 0.5, self.at)

    # --- what happened, and when ----------------------------------------------------------------------------
    def event(self):
        """(before, seen) of the last write or of the last wait that came true. A write is looked for in the trace: it is there when every traced
        value shows it; not there after 40 s and two rounds: sent once more (one of a burst can be lost)."""
        want = {k: float(v) for k, v in self.pending.items() if k in self.tr.where}
        if not self.pending:
            return self.ev
        if not want:                                                    # nothing of it is in the trace: the moment of the write
            self.ev, self.pending = (self.since, self.since), {}
            return self.ev
        end, again, hit = self.now() + self.LAG, self.now() + 40, {}
        while True:
            self.pump()
            for k, v in want.items():
                if k not in hit:
                    b = self.tr.batches[self.tr.where[k]]
                    hit.update({k: (st, b[i - 1][0] if i else self.since) for i, (st, x) in reversed(list(enumerate(b))) if st >= self.since and abs(x[k] - v) <= 1e-3})
            if len(hit) == len(want):
                break
            if self.now() > end:
                raise RuntimeError(f"not read back: { {k: want[k] for k in want if k not in hit} }")
            if self.now() > again and self.tr.reached(self.since + 2 * ROUND_S):
                self.send({k: want[k] for k in want if k not in hit}); again = self.now() + 40
            self.sleep(2)
        seen, before = max(hit.values())
        self.ev, self.pending = (max(before, self.since), seen), {}
        self.cur = max(self.cur, seen - 0.5)
        return self.ev

    # --- commands -------------------------------------------------------------------------------------------
    def set(self, values):
        """Write. When the program had it is found in the trace (event()); the next wait() or sample() begins there."""
        if not self.pending:
            self.since = self.stamp()
        self.pending.update({key_of(k, self.floor): v for k, v in values.items()})
        self.send(values)

    def send(self, values):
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

    def pulse(self, path, seconds):
        """1 on a test input for `seconds`, timed on the EBO machine."""
        for f, v in (("s1", 1), ("s0", 0)):
            msg = json.dumps({"pointId": f"{self.base}/{path}", "value": v})
            sh(f"[IO.File]::WriteAllText('{W}\\{f}.json','{msg}')")
        pub = f"& '{MQ}\\mosquitto_pub.exe' -h 127.0.0.1 -t confroom/cmd -f '{W}\\"
        sh(f"{pub}s1.json'; Start-Sleep {seconds}; {pub}s0.json'; 'ok'")

    def ahu_reset(self):
        """AHU01's panel Reset (its model's button: 1, then 0): clears latches, e.g. those left by an import."""
        self.set({f"{SRV}/AHU01/SIM/TEST/Reset_Press": 1}); self.sleep(5)
        self.set({f"{SRV}/AHU01/SIM/TEST/Reset_Press": 0})

    def wait(self, cond, timeout):
        """Rounds in order until cond(round) is true: (True, round), or (False, last round) after `timeout` s of the server's clock."""
        self.event(); s = {}; before = self.cur
        for st, s in self.follow(timeout):
            if cond(s):
                self.ev = (before, st)
                return True, s
            before = st
        return False, s

    def sample(self, seconds, keys=None):
        """Every round of the next `seconds`: [(s, {point: value})]; s counts from `start`."""
        self.event(); self.start = self.cur
        return [(round(st - self.start, 1), v) for st, v in self.follow(seconds, keys)]

    def pass_time(self, seconds):
        self.sample(seconds, [next(iter(self.tr.where))])

    # --- the judged time ------------------------------------------------------------------------------------
    def verdict(self, start, end):
        """(whole?, line) for the trace from start to end; first waits for rounds that are still on their way."""
        try:
            self.fresh(end)
        except Stalled:
            pass                                             # the gap up to `end` is then the hole
        ok, line = trace_rows.verdict(self.tr, start, end)
        return ok, line + ASK.report()


class BenchSim(Bench):
    """The bench on a made-up server. A poll costs 2 s, a write 3 s. stall(t) -> True: nothing is sent in this second, all of it comes when the stall
    ends. lose(t) -> True: the round made then never comes. plant(sim): a fault in a program. The bindings between the programs carry new values
    in every cycle, as measured on the server."""
    stall = staticmethod(lambda t: False)
    lose = staticmethod(lambda t: False)
    plant = None
    T0 = 1_700_000_000.0
    BIND_S = 1                                              # a binding between two programs on one server carries every cycle (measured, whatever its TransferRate)

    def __init__(self, floor=FLOOR, log=None, room=None):
        sys.path.append(os.path.join(HERE, "..", "heatpump"))                          # after this folder: it has a make_iot.py too
        import autsim, make_iot
        fj = json.load(open(os.path.join(HERE, "floor.json"))); cfg, rooms, b = fj["cfg"], fj["rooms"], fj["binds"]
        self.o = o = autsim.Bench(tick=1.0)
        U = os.path.join(HERE, "..", "ahu01")
        for r in cfg["rooms"]:
            p = f"{SRV}/{floor}/{r['name']}"
            o.add(p + "/Room", os.path.join(HERE, "Room.aut")); o.add(p + "/Sim", os.path.join(HERE, "RoomSim.aut"))
        o.add(f"{SRV}/{floor}/Floor", os.path.join(HERE, "Floor.aut"))
        o.add(f"{SRV}/AHU01/AHU", os.path.join(U, "AHU01.aut")); o.add(f"{SRV}/AHU01/SIM", os.path.join(U, "AHU01-SIM.aut"))
        pairs = [list(x) for x in b["Floor"]] + [list(x) for r in rooms for x in b["rooms"][r]]
        for prog, own in (("AHU", b["AHU"]), ("SIM", b["AHU_SIM"])):                    # the unit's inputs that the floor feeds: by name alone, the module is looked up
            code = o.inst[f"{SRV}/AHU01/{prog}"].code
            for name, target in own:
                sig = next(code.name[i] for i in code.inputs if code.name[i].split("/")[-1] == name)
                pairs.append(["/".join([f"AHU01/{prog}", *sig.split("/")[:-1]]), name, target])
        own = {(p[0], p[1]) for p in pairs}
        unit = [p for p in json.load(open(os.path.join(U, "binds.json"))) if p[0].split("/")[1] in ("AHU", "SIM") and "/Schedules/" not in p[2]]
        # the interpreter reads no input block of another program: such a point is bound to what that input is bound to. The calendar object stands at 1
        src = {f"{SRV}/{p[0]}/{p[1]}": p[2] for p in unit}
        cal = [p for p in pairs if "/Schedules/" in p[2]]
        pairs = [[p[0], p[1], src.get(p[2], p[2])] for p in pairs if p not in cal]
        missing = o.bind(SRV, pairs + [p for p in unit if (p[0], p[1]) not in own])
        for obj, name, _t in cal:
            i, sig = o.resolve(f"{SRV}/{obj}/{name}"); i.ext[i.code.by_name[sig]] = 1.0
        if missing:
            raise SystemExit("bindings that do not resolve:\n  " + "\n  ".join(missing))
        self.links = {i: i.links for i in o.inst.values()}
        for r in cfg["rooms"]:
            for k, v in (("Sim/Room/Area", r["area"]), ("Sim/Room/Q_Max", r["q_max"]), ("Room/Set/Q_Max", r["q_max"]), ("Room/Set/Q_Occ", r["q_occ"]),
                         ("Room/Set/Q_Stby", r["q_stby"]), ("Room/Set/Q_Unocc", r["q_unocc"]), ("Room/Set/Change_Wait", r["change_wait"])):
                o.set(f"{SRV}/{floor}/{r['name']}/{k}", v)
        self.get = lambda k: self.o.get(f"{SRV}/{k}" if k.startswith("AHU01/") else f"{SRV}/{floor}/{k}")
        self.put = lambda k, v: self.o.set(f"{SRV}/{k}" if k.startswith("AHU01/") else f"{SRV}/{floor}/{k}", v)
        if BenchSim.plant:
            BenchSim.plant(self)
        self.names = make_iot.group_points(cfg, rooms, room or "floor")
        self.clk, self.wait_, self.out = self.T0 - 1800, [], []
        hold, BenchSim.stall, lose, BenchSim.lose = BenchSim.stall, staticmethod(lambda t: False), BenchSim.lose, staticmethod(lambda t: True)
        self.sleep(1800)                                              # a server that has been running for half an hour
        BenchSim.stall, BenchSim.lose = staticmethod(hold), staticmethod(lose)
        super().__init__(floor, log)

    def layout(self):
        return self.names

    def sync(self):
        pass

    def now(self):
        return self.clk

    def sleep(self, s):
        for _ in range(max(1, int(round(s)))):
            for i, ln in self.links.items():
                i.links = ln if int(self.clk) % self.BIND_S == 0 else []
            self.o.step(); self.clk += 1
            for i, (g, keys) in enumerate(self.names.items()):
                if int(self.clk) % ROUND_S == (3 * i) % ROUND_S and not BenchSim.lose(self.clk - self.T0):
                    self.wait_.append((g, self.clk, {k: self.get(k) for k in keys}))
            if not BenchSim.stall(self.clk - self.T0):
                self.out += self.wait_; self.wait_ = []

    def pump(self):
        self.sleep(2)
        for g, st, v in self.out:
            for k, x in v.items():
                self.tr.feed(f"{g}/{k}", f"{float(x)}|{st}")
        self.out = []

    def send(self, values):
        self.sleep(3)
        for k, v in values.items():
            self.put(key_of(k, self.floor), v)
        self.log(f"  set {values}")

    def pulse(self, path, seconds):
        self.put(path, 1); self.sleep(seconds); self.put(path, 0)
