# EBO WorkStation by script: findings

Notes taken while getting Schneider EcoStruxure Building Operation to accept programs without hand clicking.
Each fact carries the date it was seen, on EBO 7.1.1.132. Nothing here comes from Schneider documentation of an
interface: it is what the WorkStation user interface did when driven from outside, so expect differences on other
versions.

## The machine

- A Windows machine with EBO 7.1.1 installed and a valid licence: Enterprise Server (service
  `Building Operation 7.1 Enterprise Server`, ports 80 / 443 / 4444) and WorkStation, both on that machine. No
  automation server hardware: programs are created directly under `/Server 1`.
- The driver runs on the same machine, in your own desktop session, and works WorkStation's windows: it takes the
  keyboard and the mouse while a command runs. Hands off until it is done.
- Program files: `C:\Program Files (x86)\Schneider Electric EcoStruxure\Building Operation 7.1\`.
  Data: `C:\ProgramData\Schneider Electric EcoStruxure\Building Operation 7.1\`.
- **Block catalogue**: `scripts/aut.py` checks block names and parameter counts against the editor's own catalogue,
  which is Schneider's file and not part of this skill. Copy it once from your installation into `reference/`:
  `...\Building Operation 7.1\WorkStation\MentaBlocks.xml`
- A test installation, not a production server: the driver creates and deletes objects under `/Server 1` and
  types into whatever window is in front.

## Ways in

| Lane | How | Use for |
|---|---|---|
| Plain PowerShell | `scripts/ebo.sh sys '<powershell>'` | files, services, reading exports |
| Screen | `scripts/ebo.sh shot <png>` | seeing the desktop |
| EBO driver | `scripts/ebo.sh run '<powershell>'`: PowerShell with `win/lib.ps1` and `win/ebo.ps1` loaded | everything in WorkStation and the editor: by UI Automation names and menu command ids |

- Screen: the driver finds WorkStation's elements by name and clicks where they are, so no fixed screen size is
  needed. A few clicks are placed a fixed number of pixels from an element or a window corner (graphics editor
  menu, the pencil beside "Show Classic Mode", some property fields); those offsets were measured at 100 %
  display scaling. Everything here was worked out at 1600x1200, 100 %. 1024x768 is too small for the editor.
  Other sizes and other scaling are not tested: if a click lands beside its target, take a screenshot and look.
- `Show Classic Mode` on (it stays on across log-ons; the driver switches it on when it finds it off).
- Working folder: `C:\agentwork\ebo` (`ebo.sh setup` makes it; `ebo.sh put` copies a file there).

## What does not work

- **WorkStation automation API** (`SE.WorkStation.Automation.Interface.dll`,
  `AutomationClient(licenseKey)`, interfaces `IProgram`, `IScript`, `IAdvanced`, `IInterchange` ...):
  `Open` returns `Failed to open AutomationServer. License was not found.` with an empty key. It needs an SDK
  licence key. Not to be worked around. With a key, this API would replace the whole GUI lane (program text in
  and out as strings).

## Server log-on

- WorkStation log-on: user `admin`, server `localhost`. **`scripts/ebo.sh logon`** does it: starts
  WorkStation if it is not running, types user and password, and answers the certificate question. The password
  is typed by the user into a Windows credential box that `ebo.sh logon` opens (or comes from
  `EBO_ADMIN_PASSWORD` in the environment of one child process, see the head of `ebo.sh`) and goes
  into `C:\agentwork\ebo\.pw`, which `Ws-Logon` reads and deletes; it is never printed and never on a command
  line. Safe to call when already logged on. Logging on by hand works just as well.
- Log-on to `localhost` raises `Security Certificate Risk` ("issued for a different server's address"). The
  script presses `Trust certificate` for that log-on only, never ticks "Always trust this certificate", and
  does nothing for a server address other than the one asked for. Unanswered, the log-on ends with "Logon has
  timed out".
- Another server: `EBO_SERVER=<address> ebo.sh logon`; a new server: `ebo.sh firstlogon` (section "Servers in
  containers").
- Log off: `Shift+F4`.

## WorkStation by keyboard and mouse (1600x1200 coordinates unless said)

- New object: select the parent in the System Tree, `Ctrl+N`, type into the quick filter
  (`Function Block` leaves `Program > Function Block Program`), click the type, fill Name, Create.
- Export: right-click the object, `Export...`, dialog `Export preview` (binding mode `Export`),
  button Export, `Save As` dialog takes a typed full path and Enter, then `Close`.
- `File > Import...` exists (not yet used).
- **Context menus open up or down depending on room**, so menu item coordinates from one
  resolution or tree position are wrong at another. Screenshot the open menu before clicking in it,
  and check `fg` after each step: typed text that lands in the wrong window is the risk.
- Dialog chain of an export answers to the keyboard: `Export preview` Enter, `Save As` typed
  path + Enter, `Export` (result) Enter.
- Open a program for editing: select it, `Ctrl+E`. 7.1 opens the new embedded editor (block
  library on the left, canvas, Variables / Constants / Bindings / Validation / Simulation tabs).
  The `Show Classic Mode` switch (top right, 1411,212) shows the Variables view and a pencil
  button (1317,212) that starts the classic editor (`tam32.exe`, window
  `<name> - Building Operation Function Block Editor`, about 12 s to appear).

## Classic Function Block editor: program text in from a file (works, 2026-11-21)

- Menu `File`: Save, Import..., Export..., Print, Exit. `Alt+F` opened the Import dialog directly
  on one occasion; click the menu and screenshot rather than trust the accelerator.
- `File > Import...` takes `*.aut;*.mta`: type the full path in File name, Enter. A file not saved
  by this EBO generation gets the question "The selected program is not a StruxureWare Menta
  Program ... Do you want to continue?" Answer `y`.
- `File > Save` writes to the server and compiles. After `File > Exit` the WorkStation Variables
  view lists the program's modules and `Compilation valid` reads True.
- Proven with the sample program `STR350Config_C.AUT` that ships in the WorkStation folder.
- A Function Block program object is made in WorkStation (it owns task, bindings, values); its
  logic is the diagram held by this editor. What was seen:
  the imported diagram became the program's own content and compiled.

## First program of our own, end to end (2026-11-21)

`examples/blink.aut`, written by hand, loaded into `/Server 1/FB_Blink`:

1. WorkStation: select `Server 1`, `Ctrl+N`, filter `Function Block`, pick
   `Function Block Program`, name, Create.
2. Select the program in the tree, `Ctrl+E` (same as right-click > Edit). With Classic Mode left
   on from before, this goes straight to the classic editor.
3. Editor: `File > Import...`, path of the `.aut`, Enter, `y`. The diagram draws itself.
4. `File > Save`, `File > Exit`.
5. WorkStation, program tab: `F5`. `Compilation valid` True, `Status` Running, `Number of cycles`
   counting. Expand the program row, then `Outputs`: public outputs with live values.

Result: `Above20Out` True (PVR 21.5 through HYST 20/19), `BlinkOut` alternating True / False
between screenshots one second apart (OSC cycle 4 s, pulse 2 s). So the Enterprise Server runs
Function Block programs itself and the Variables view is the read-back.

What the hand-written file needed, and no more:

```
[Aut]
#1,8,7
{41,27
#1 "Blink" [8,6,0,0] '','' = OSC (4,2)
#2 "BlinkOut" [34,6,0,0] '','' = BO ()
#3 "SP" [8,22,0,6] '','' = PVR (21.5)
#4 "Above20" [34,22,0,0] '','' = HYST (20,19)
#5 "Above20Out" [60,22,0,0] '','' = BO ()
>1:0 = {{2,0}}
>3:0 = {{4,0}}
>4:0 = {{5,0}}
}
[Const]
{
}
[Fin]
```

- CRLF line ends. The generator writes Latin-1, which the import takes; what EBO itself stores is UTF-8
  (2026-11-22, production exports). Header lines `#1,8,7` and `{41,27` copied from the shipped sample; their
  meaning is not known, and saved programs carry other numbers there.
- Block line: `#id "name" [x,y,0,flag] 'unit','description' = TYPE (parameters)`. Parameters in
  the order `MentaBlocks.xml` lists them. x,y are grid cells (a block about 26 apart in x and 16
  in y does not overlap). The flag is the three check boxes of the block dialog, see "The .aut format,
  second round".
- Connection: `>srcId:outPin = {{dstId,inPin}}`, pins counted from 0. The editor adds routing
  points and its own extra sections (`[InitialBindings]`, `[Ral]`, `[Entr]`, `[Dev]`, `[Print]`)
  on save; export a saved program to see them.
- BO / RO blocks become the program's public Outputs in WorkStation.
- All of these were tried later and work: expressions, RI / BI, constants, bindings, ALARM, PIDP (sections
  below). Still not generated: HFB (the format is known, see "What production programs showed").

## Loading a program a second time (2026-11-21)

- `Fb-Load` on a program that already has logic works: the import replaces the diagram without a question.
  `Ctrl+E` may then stop at the program's tab instead of starting the editor; `Fbe-Open` presses the pencil left of
  "Show Classic Mode" (automation id `ShowClassicMode`) when the editor has not come up after 14 s.
- **A re-import drops the program's own input bindings**: the RI / BI blocks get new GUIDs and read 0 until bound
  again. Bindings held by other objects that point at the program by path (another program's inputs, a graphic)
  survive. So after every reload: `Ws-Bind` the program's inputs again, then check.
- A failed `Ctrl+E` can leave an `SE.Graphics.Editor` process without a window; `Fbe-Open` removes it.

## File formats

- **Export file** (`.xml`): `<ObjectSet>` with `<MetaInformation>`, `<Types>` and
  `<ExportedObjects>`. An empty Function Block program exports as an `<ObjectType>` with
  `Base="menta.Program"` and a generated `udt.*` name, plus one `<OI NAME=.. TYPE=udt..>` holding
  `Task` (reference to `~/System/Tasks/Task 3`) and `Enabled`.
- A program with logic: its `menta.Program` type carries parameters `Complete`,
  `RequiredFBPEngine` (3.0), **`AutFile`**, `BinFile`, `MappingFile`. Each file parameter is
  `<InitValue><FileContents Size="n"><![CDATA[base64]]>`, and the bytes are **gzip**. `AutFile`
  gunzips to the program text, `BinFile` to the compiled code (starts with `COD3AA2` a few bytes
  in). Each module (HFB) is a second `<ObjectType Base="menta.Module">` with one `<Variable>` per
  public signal, and a nested `<OI ... declared="1">` with the values. The type name changes on
  every save (`udt.<a>.<b>`).
- So there are two routes for logic: (1) classic editor import of a `.aut`, which compiles;
  (2) an export xml with a new `AutFile`. Route 2 has no compiler in the loop (`BinFile`,
  `MappingFile` and the `Variable` list would have to match), so route 1 is the one to build on.
- Saved by EBO, the `.aut` text differs from the old sample: units are codes (`'0x10001'`), and
  public blocks carry a GUID as a third quoted field.
- **Menta program text** (`.AUT`): `[Aut]`, header lines, one line per block
  (`#n "name" [x,y,..] 'unit','' = TYPE (parameters)`), connections (`>src:pin = {{dst,pin}}`),
  `[Const]`, `[Fin]`. Samples: `WorkStation\STR350Config_*.AUT`.
- **Block catalogue**: `WorkStation\MentaBlocks.xml` (block names, input / output pins with types,
  parameters). Script language word lists: `WorkStation\AS*Intellisense.xml`.
  Help: `WorkStation\TAMenta.chm`, `WorkStation\Guide\SE.StruxureWare.Guide.pdf`.

## Bindings (2026-11-21)

- Bindings view of an object: select it, `Ctrl+B`. Every binding point has a box "Drop or type here to bind";
  a typed absolute path (`/Server 1/DH-ex2/TC1_DHW/TE1`) is accepted and stored relative (`../DH-ex2/...`).
  The path is object path + property: program / module / signal name; a program constant is program / name.
- Reach a point by typing its name in the quick filter. **A pending entry is dropped when the filter changes**,
  so `Ws-Bind` saves (toolbar Save, `ButtonSave`) after every point; about 5 s per point.
- **A program output block (RO / BO) cannot be read as a source**: binding an input to `.../TV1_OUT` is stored
  but flagged with a red mark and no value arrives. Bind inputs to public signals instead (the PIDA output
  `TV1`, a public expression, a public parameter). Program inputs (RI) take such a binding and follow it.
- An export in Standard mode carries only the bindings that stay inside the exported objects (and absolute ones
  to other servers); a binding to a neighbour object is left out. **Special mode keeps every binding**
  (`Ws-Export path file 'Special'`), Library mode only the inside ones (2026-11-22). The values in an export are
  live ones. What an export holds (2026-11-21): parameter blocks (PVR / PVB / PVI), constants,
  `FILT` outputs and the I/O blocks (RI / BI / RO / BO, under GUID names). **Public outputs of XPR / XPB / PIDA /
  LIMIT / SR / DELAY / CURVE are not in it.** To read a computed signal back, bind an RI of another program (or a
  graphic, or an MQTT data point) to it and read that.
- Binding points of a program's RI / BI blocks are listed by the bare block name (`TE1_IN`), also when the block
  sits in a module.
- The Bindings view of a program with many signals needs well over 5 s to open and is paged; `Ws-Bind` waits up to
  40 s and makes sure its tab is closed afterwards.
- Two BI blocks written as `BI ()` do not compile on the server ("I/O terminal reused in I/O block: ..."); the
  message comes from the editor started alone, the server-side editor only says compilation failed. **With the
  parameter list the editor itself writes, any number of BI blocks compile** (2026-11-22):
  `BI (4,,0,0,.5,0,,,0,0,100,0,0,0,0,0)`, and for RI `RI (0,3,,0,0.5,60,0,,0,0,100,0,0,0,0,0,40,0,)`. `aut.py`
  writes these by itself. (DH-ex2 was built before that and takes its binary commands as RI compared with 0.5.)
- **A public constant cannot be used inside an expression block** (compile fails; the editor help says the
  same). A private one can: fourth field of its `[Const]` line 0 instead of 1, `p.const(name, value,
  public=False)`. A private constant is not a property of the program object, so it cannot be changed from
  WorkStation.
- **Bindings by file** (2026-11-22), instead of about 5 s of typing per point: export the object in Special mode,
  write the bindings into the file (`ebox.py bind in.xml out.xml binds.json`), delete the object, `Ws-Import` the
  file: about 7 s for a compiled program with all its bindings, and the inputs follow at once. Works for a
  program and for anything else that exports its binding points. An import never replaces: with the old object
  still there the new one arrives as `Name_2`.

## Graphics (TGML) (2026-11-21)

- A Graphic object is type `tgml.TGML`; the drawing is a gzip + base64 `FILE` parameter in the export, each
  `Bind` name becomes a binding point (`PropertyReference`) of the object.
- Graphics Editor = `SE.Graphics.Editor.exe` (WinForms), opened with `Ctrl+E` on the graphic, window title
  `Graphic: <name> - Building Operation Graphics Editor`. Its toolbar is not reachable through UI Automation,
  so positions inside the editor window are used: File +36,+44 (New, Open, Save, Save As, Import..., Export...,
  Print, Properties, Settings, Close, Exit), Design +370,+44, Source +433,+44 (F7). `Ctrl+S` saves to the
  server, `Alt+F4` closes.
- `File > Import...` reads a `.tgml` but adds it as a new layer and keeps the page of the empty graphic
  (about 800 x 600), which crops a larger drawing. The **Source view** takes the whole document: `Ctrl+A`,
  paste, back to Design. `Gfx-Load` does that (root element with `Width`, `Height`, `Background`,
  `Stretch="Uniform"`; without the two `<?xml?>` / `<?tgml?>` lines).
- Elements used: `Rectangle`, `Line`, `Ellipse`, `Polygon`, `Text`, `Component` (takes attributes of our
  own, e.g. `Step`, `Val`). Colour by state: `<Bind Attribute="Fill" Name="X"><ConvertValue
  AttributeValue="#.." SignalLessOrEqualTo="0"/><ConvertValue ... SignalMoreOrEqualTo="1"/></Bind>`.
  Number in a text: `<Bind Name="X"><Script OnSignalChange="f"><![CDATA[function f(evt){ var t =
  evt.getTarget().getParentNode(); t.setAttribute("Content", new Number(evt.getValue()).toFixed(1)); }]]>
  </Script></Bind>`. Write a value: `setValue(bind.getFullBindName(), v)` from an `OnMouseClick` script
  (`evt.preventDefault()` first); `invoke(name, "EditProperties")` opens the object's dialog. Clicking a bound
  element without a script of its own opens WorkStation's change dialog.
- 205 shipped components and snippets were the source for these forms
  (`C:\ProgramData\...\Graphics Editor\Components`, `Snippets`): value displays, pumps, valves, exchangers.
- View a graphic: double-click it in the System Tree (`Ws-Open`).
- Generator: `scripts/tgml.py` (`Graphic.text/value/state/lamp/pump/valve/bar/step_button/pipe/rect`).

## MQTT (works, 2026-11-21): EBO -> Mosquitto -> FUXA, all on one machine

Nothing leaves the machine: the broker listens on loopback, and FUXA is kept to loopback by a Windows firewall rule
that blocks inbound 1881 (FUXA 1.3.5 ignores `uiHost`).

- **Broker**: Mosquitto 2.0.22, native Windows, service `mosquitto`, `127.0.0.1:1883`, anonymous. Silent install `/S`. Config `C:\Program Files\mosquitto\mosquitto.conf`
  ends with an "agent block" (listener, log); log `C:\agentwork\mqtt\log\mosquitto.log` shows every client and
  publish. Listening: **`ebo.sh mqtt [seconds]`** prints every "topic payload" the broker receives in that time.
  `mosquitto_pub.exe` is beside it.
- **EBO side**, three objects:
  `/Server 1/IoT` (New > `IoT Interface`) > `Broker` (New > `MQTT client`, at most 4 per interface) > `DH`
  (New > `Data Group`, at most 10 per client). Type definitions: `Enterprise Server\definitions\iot\*.xml`.
  - MQTT client, Properties > Connection: Host `127.0.0.1`, Enable TLS `No` (default Yes), Enabled `Yes`.
    Properties > Basic > Value format: `@(Value)`. **With an empty value format the client connects and
    publishes nothing.** Keywords offered by the "..." editor: `@(Value)`, `@(PropertyPath)`, `@(UnitText)`,
    `@(TimeNowIso)`, `@(TimeNowUnix)`, `@(Status)`, `@(Quality)`, `@(PointId)`, `@(ServerName)` and more, so a JSON
    payload is a matter of writing it around them. Paste the text; typed through SendKeys the `@(` came out as a GUID.
  - Data Group: Event driven `Yes` (delta 0.5), Enable interval `Yes`, Interval 10 s, Data points = list of
    object + property picked in "Select Object and Property". Topic empty = EBO path: `Server 1/DH-ex2/TC1_DHW/TE1`.
    Payload with `@(Value)` is the plain number (`59.266933441162109`).
  - The Status field of the client kept showing Offline in the open property page while the broker log showed it
    connected; trust the broker log.
  - The other direction (broker -> EBO) works: section "MQTT subscription: values from a broker into EBO".
    Not tried: retained messages, last will, JSON payloads on publish.
- **Driver**: `Mq-Client parent name [host] [format]`, `Mq-Group client name points [seconds]` with points =
  `@(@(@('Prog','MODULE'),'Signal'), ...)`, `Mq-Points points` (adds to the group page on screen), `Mq-Listed`
  (paths in its Data points list), `Dp-Pick` (one row of the picker), `Prop-*` helpers. Both functions reuse an
  object that already exists. Any public signal can be a data point, computed ones included. Property page labels and picker rows carry no UI Automation names:
  fields are taken by kind and order, and a picker row is identified by clicking it and reading the Path box.
  The Path box of the picker cannot be typed into. The "+" of Data points has automation id `AddButton`.
- **A property page that opens into a fresh work area tab is drawn but not exposed to UI Automation** (no combo
  boxes, no `PropertyGridContainer`); seen after a WorkStation start and after creating an object. Selecting
  another object and the first one again in the same tab exposes it. `Prop-Grid` does that by itself.
- **FUXA 1.3.5**, as it was set up without internet access (with internet, `npm install -g @frangoteam/fuxa` and
  `fuxa` do the same): portable Node.js 22 (`C:\agentwork\node`) and `@frangoteam/fuxa` with its
  `node_modules` packed on another machine for Windows (`npm_config_platform=win32 npm_config_arch=x64 npm install
  @frangoteam/fuxa --os=win32 --cpu=x64`, then delete `@serialport/bindings-cpp/build`, which holds that machine's binary
  that would be preferred over the Windows prebuild). App `C:\agentwork\fuxa\app`, data
  `C:\agentwork\fuxa\data` (`--userDir`), started at boot, log
  `C:\agentwork\fuxa\fuxa.log`, `uiHost: "127.0.0.1"` in `data\_appdata\settings.js`, page
  `http://127.0.0.1:1881/`. A project is loaded with `POST /api/project` (json body, no log-on in this set-up).
  MQTT device = type `MQTTclient`, `property.address` `mqtt://127.0.0.1:1883`; a tag per topic: type `raw`,
  `address` = `memaddress` = topic, `options.subs` = [topic].
- **FUXA generator: `scripts/fuxa.py`** (`Fuxa.tag / text / box / line / value / lamp / save`), load with
  **`ebo.sh fuxa <project.json>`**, show with `Web-Top 'http://127.0.0.1:1881/' 'FUXA' x y w h`. View item forms
  (read from the client bundle `...\@frangoteam\fuxa\dist\main.*.js`): a live number is `<g type="svg-ext-value">`
  with one `<text>`, a lamp is `<g type="svg-ext-gauge_semaphore">` with one `<ellipse>` and colour ranges.
  `fractionDigits` 1 and up is applied, 0 is ignored, a unit in `ranges[0].text` is not drawn: put units in labels.
  The view is centred in the window; a window narrower than view width + 40 or lower than view height + 90 clips it.
- **Stopwatch** over the taskbar clock: `Timer-Start [seconds already run]`, `Timer-Stop` (freezes, turns white),
  `Timer-Close` (`win/timer.ps1`, topmost, never takes focus). `Ws-Close` leaves the bare desktop; `Web-Top` opens a
  page in its own Edge window kept above WorkStation (call it again to bring an existing one back), `Web-Back`
  takes such windows out of the way. A window kept on top lies over the log-on form, so `Ws-Ensure` (`ebo.sh
  logon`) calls `Web-Back` first: after a log-on, call `Web-Top` again.
- WorkStation logs off after **5 idle minutes**: `System/Domains/Local/Groups/Administrators`, Policies tab,
  "Automatic logoff". The field is locked for this built-in group (type default would be 10 minutes; choices 1
  minute ... 2 hours, Never). Not changed. `ebo.sh logon` before a block of work costs nothing when already on.

## MQTT data groups from a file, and a delete that hit the parent (2026-11-22)

- A Data Group is `iot.DataGroup` with `<PI Name="DataPoints">` holding one `<Reference Object= Property=
  DeltaFilter="0" Retransmit="0" TransferRate="10"/>` per point (Object relative to the group), and the values
  EnableInterval, EventDriven, Interval. `objects.py` `mqtt_group()` writes it; import below the MQTT client
  (`ObjectSet(parent='/Server 1/IoT/Broker')`). 92 points in three groups came in in 40 s. That all 92 topics
  arrived is not proven (one unprotected call, no record kept). The MQTT client itself (`iot.StandardMQTT`: URL, EnableTLS, ValueFormat) comes back from its own
  Special export the same way.
- Picking data points in the dialog (`Mq-Group` / `Mq-Points`) is only safe for small modules: on modules with 60
  to 70 signals it picked neighbouring rows (32 of 92 right, 26 wrong ones added).
- **`Ws-Delete` deleted the parent twice**: three deletes in a row under one node, the tree still refreshing, the
  click that gives the tree focus landed on the parent row, and DEL removed the whole MQTT client. Since then
  `Ws-Delete` presses DEL only when the wanted item is the selected one, retries when the item is not found for a
  moment, and refuses a path that ends in a slash. Six deletes in a row under one folder then left the parent alone.
  Before deleting several children of an object that cannot be rebuilt from a generator, export it first.

## MQTT subscription: values from a broker into EBO (works, 2026-11-23)

Seen on EBO 7.1.1.132 Enterprise Server, Mosquitto on the same machine, all objects made from import files.

- **Where it lives**: on the MQTT client (`iot.StandardMQTT`), tab Subscription: `SubscriptionTopic`, `SubQoS`, and
  JSON pointers `JsonPtrPointID` (default `/pointId`), `JsonPtrValue` (default `/value`), `JsonPtrCommandRoot`
  (an object or an array of command objects), `JsonPtrCustomData1/2`, `JsonPtrCommandData1/2`. Response settings
  (`SendResponse`, `ResponseTopic`, `ResponseFormat`) not tried. The Data Group (`iot.DataGroup`) has
  `AllowSubscription` (**must be Yes**), its own `SubscriptionTopic`, `MaxAllowedUpdateRate`, `MinAllowedValue`,
  `MaxAllowedValue` (those four not tried).
- A subscribed message is a "command": the point id pointer names a data point of a group with Allow subscription
  = Yes, the value pointer gives the value, and the value is written to that data point (a server analog value
  `server.point.AV` in the tests). **Both pointers hold for the whole client**, not per group or per point.
- Point ids EBO accepts (each seen to write the value):
  - the id the keyword `@(PointId)` publishes, form `nspg:<22 chars>.<22 chars>//Value`;
  - the full property path with leading slash, `/Server 1/Folder/name/Value`. **Without the leading slash the
    message is ignored**;
  - the target object's Foreign address (`ForeignAddress`, a property every object has; in an import file
    `<PI Name="ForeignAddress" Value="..."/>` on the value; the keyword `@(ForeignAddress)` publishes it).
- Not working:
  - empty `JsonPtrPointID` with a single data point: the client connects and never sends SUBSCRIBE;
  - topic only on the group, the client's topic empty: no SUBSCRIBE either;
  - an `iot.point.AV` ("Analog MQTT Value") below the client with a foreign address: imports, took no value.
- The client subscribes without any publishing group; the SUBSCRIBE shows in the broker log a few seconds after the
  import. Trust the broker log, as for publishing.
- **A message with several values and no point id per value** (ChirpStack v4 uplink event from a LoRaWAN network
  server, topic `application/<app>/device/<devEui>/event/up`, values under `/object/<key>`, device under
  `/deviceInfo/devEui`): point id pointer `/deviceInfo/devEui`, every target value gets the devEui as Foreign
  address, and since the value pointer is per client, **one MQTT client per value** (`JsonPtrValue`
  `/object/temperature`, `/object/humidity`, ...), each with one Data Group (Allow subscription Yes, EventDriven 0,
  EnableInterval 0, so it publishes nothing) holding its one target. Three clients on one topic, three values with
  the same foreign address: each client wrote only its own group's point (27 / 23 / 3678 from one message).
  Limit: 4 MQTT clients per IoT Interface; a second IoT Interface on the same server was accepted, so 4 more values
  per extra interface. `objects.py` `mqtt_subscriber()` writes client and group; generator
  `examples/lora-mqtt/make.py` (values file + IoT file, both imported below `/Server 1` with `Ws-Import`).
- **Import trap: IoT Interface and folder with the same name in one server.** The second import is renamed
  `<name>_2`, and the data point references of its groups (relative, `../../../<name>/x`) resolve inside the
  imported set, to the client itself (export shows `Object=".."`): clients connect, nothing subscribes, nothing
  publishes. Give the interface and the value folder different names.
- Testing without waiting for a device: `mosquitto_pub.exe -h 127.0.0.1 -t <topic> -f <file>` on the EBO machine,
  payload in a file (no JSON quoting on the command line).
- Reading the values in WorkStation: right-click the column header row of a folder's list view > `Add/Remove
  columns` > tick `Value` (and `Foreign address`); live values then show in the list. The star button in the list
  toolbar saves the layout (not tried by script). At 1600x1200 with default panes: header right-click at about
  x 600 y 237, menu item 690,251, dialog check boxes `Value` 649,634, `Foreign address` 649,482, OK 841,759.
- **Column layout is per folder**: the Value column has to be added again in each folder. Where the dialog has
  many column choices (a BACnet device's Application folder: `Value` is below the visible part of the list), type
  `Value` into the dialog's quick filter (click it at about 800,419 at 1600x1200); the one remaining check box is
  then at 649,464, OK 841,759.
- **Proven against a real network server broker (2026-11-23)**: a LoRaWAN network server with a ChirpStack-format
  broker, anonymous, plain TCP 1883, QoS 0, nothing retained, one uplink per 10 minutes. The three clients opened
  three TCP connections within about 20 s of the import and stayed up. The next uplink (`object` humidity 27,
  temperature 22.9, vdd 3684) arrived in the three values as 27,00 / 22,90 / 3 684,00; the same sensor read over
  BACnet/IP from the same network server showed 27,00 % Rh / 22,90 °C / 3 684,00 mV at the same moment: the two
  ways agree.
- Nothing is retained on such a broker, so after an import or a server restart the values stay at their initial
  0 until the next uplink. A value gets a unit only if the import file gives it one (next bullets; BACnet values
  bring theirs).
- **Units from the file (2026-11-24)**: attribute on the Value property, `<PI Name="Value" Unit="0x280001"
  Value="0"/>`; the export gives it back the same way. Codes: section "What production programs showed", Unit
  codes. `objects.py` `value(..., unit=, foreign=)` and its `UNIT` map write unit and Foreign address.
- **Trap: a subscribed number into a value whose unit has a prefix is taken as the base unit** (2026-11-24): 3678
  into a mV value showed 3 678 000 mV. Client property `ScaleToBaseSIUnit` = 0 (default 1) stops it: 3660 then
  arrived as 3 660 mV. °C and % Rh values were the same either way. `mqtt_subscriber()` always writes
  `ScaleToBaseSIUnit` 0. `ConvertValuesToSI` left at its default, not tried.
- **Many values from one message with one client: a list of command objects** (works, 2026-11-27). Client
  property `JsonPtrCommandRoot` points to a JSON array (`""` = the message itself is the array, `/c` = the array
  under key `c`); `JsonPtrPointID` and `JsonPtrValue` are then read inside each item. Payload
  `[{"id":"t.a","v":1.5},{"id":"t.b","v":-2.25}]` with `JsonPtrPointID` `/id`, `JsonPtrValue` `/v` wrote both
  values (targets found by Foreign address, both in the client's group with Allow subscription Yes). An item whose
  id matches nothing is skipped, the others are still written. One client took 235 items (about 6 kB) into 219 values
  (spot price example, `examples/spot-price`). This lifts the "one client per value" limit whenever the
  publisher can send such a list.
- **Trap: a Special export does not carry Foreign addresses**, so the bind round trip (Special export, `ebox.py
  bind`, delete, import) gives back values **without** them, and a subscribing client that finds its targets by
  Foreign address writes nothing, without any message. Put them back into the bound file before the import
  (`examples/spot-price/add_foreign.py`), or import such values after the round trip.
- Pointers outside `object` work the same (2026-11-24): `/rxInfo/0/rssi` (array index in a JSON pointer) gave the
  first gateway's radio level (-87), `/fCnt` the uplink counter. Five signals = four clients on one IoT Interface
  plus a fifth on a second interface; `make.py --signals name=/json/pointer[@unit],...` (default temperature,
  humidity, vdd, rssi, fcnt) starts `<iot>_2`, `<iot>_3` after every four. All five arrived from one message, on
  a local Mosquitto and from the real network server broker (22,3 °C, 26 % Rh, 3 678 mV, -87, 7163).
- **Reading the values by script** (2026-11-24): a Special export of the folder of values (`Ws-Export '<folder>'
  file 'Special'`, then `ebo.sh get`) holds the live `Value` (and `Unit`) of each `server.point.AV` at the moment
  of the export, about 20 s per read. That is the scripted read-back, instead of screenshots. The Foreign address
  is not in that export.
- The Value column added to a list view was gone after the next log-on: the layout is not kept unless saved (star
  button, not tried).
- **Staleness** (2026-11-24): the uplink counter changes with every uplink, also when no reading does, so it is
  the input for "is the sensor still reporting". The room-sensor age program (`examples/room-sensor/make_age.py`
  -> `SensorAge.aut`, inputs V1..V3, outputs `Age_Min`, `Stale` after 30 min) loaded with `Fb-Load '/Server 1'
  '<name>_Age' ...` and bound with `Ws-Bind '<program>' @(@('V1','<folder>/fcnt/Value'),
  @('V2','<folder>/temperature/Value'),@('V3','<folder>/humidity/Value'))`: 2,4 min after an uplink `Age_Min`
  showed 2,43 and `Stale` False. With V1 on the counter the program's "last change, not last report" limit does
  not apply. An alarm on `Stale` from a file (`alarm_state(None, 'Stale_Alarm', '<program>/Stale', text=...)`,
  `ObjectSet(parent=<value folder>)`; `examples/lora-mqtt/make_alarm.py`) imported. **It trips and
  resets** (2026-11-24, copy of the set on a broker of our own with the limit at 1 minute: one uplink, 80 s later
  Alarm state `Alarm`; next uplink, within seconds `Reset`). Alarm state by script or eye: in the list view of the
  folder holding the alarm, Add/Remove columns > `Alarm state` (check box at 649,558 at 1600x1200).
- A program's own values in WorkStation: select the program, tab Variables, click the "+" of the first row (about
  286,332 at 1600x1200): Inputs and Public Signals with live values.
- Deleting and importing the clients and values again is harmless: the values come back with the next uplink.
- The EBO machine needs outbound TCP 1883 to the broker only; no inbound rule (unlike BACnet/IP, where answers
  arrive as new flows).
- A network server of this kind may forbid outside clients to publish on its uplink topic and feed its own
  Modbus/BACnet side from that topic: do not test by publishing there. Rehearse on a broker of your own with a
  copied uplink payload, then point the clients at the real one.

## WebStation in the Brave browser (2026-11-22)

- A graphic shows live values in WebStation, but **clicks on it do nothing** (buttons, values) while Brave Shields
  has "Block fingerprinting" on, which is the default. Seen with a button of `tgml.py` and reported the same from a
  production system. Fix per site: lion icon in the address bar > Advanced options > Block fingerprinting off;
  Shields itself can stay up. Tested three ways on one graphic: default, no click; Shields down, click works;
  Shields up with fingerprint blocking off, click works. Edge and Chrome do not have the problem.
- Cause not proven; the likely one is that WebStation finds the clicked element by reading canvas pixels back,
  which that protection disturbs on purpose.

## Open

- Read computed public signals of a program back by script (the Variables view through UI Automation). A server
  value (`server.point.AV`) bound to a program signal can be made from a file, but its value was absent from the
  export; a server value written by MQTT is present in a Special export (section "MQTT subscription", read by
  script), so plain server values can be read by script now.
- Real field devices: download to a connected MP-C / RP-C, live I/O. (Points, terminals and bindings are made.)
- Clicks on the graphic by script use fixed screen positions (1600x1200, default panes).
- Script program round trip.
- TSCH blocks, schedules from a file.
- Alarms made from a file: a change of state alarm trips and resets (section "MQTT subscription", stale alarm);
  range and deviation alarms not yet seen tripping.
- Navigation between graphics (`Link`), status colours (`ConvertStatus`): seen in production graphics, not
  generated.
- A component file written by `save_component` was not yet opened from the Graphics Editor's Components pane.
- Dashboard widgets not tried: point table, pie, heat map, period over period, consumption, Sankey, group.
- MQTT subscription (section "MQTT subscription"): response messages (`SendResponse`, `ResponseTopic`),
  the group's update-rate and min/max filters, string and binary targets, `ConvertValuesToSI`, a command root with
  an array.

## The driver (scripts/ebo.sh, win/lib.ps1, win/ebo.ps1), 2026-11-21

`ebo.sh` never reads standard input, so it can be called inside a `while read` loop. One call at a time: two
drivers on one desktop type into each other's windows.

`ebo.sh setup` makes the work folder `C:\agentwork\ebo`. `ebo.sh run '<powershell>' [seconds]` prints what the commands write. An error shows as `EXC:`
with the stack, and the output before it is kept.

| Function | Does |
|---|---|
| `Ws-LoggedOn`, `Ws-Server`, `Ws-Ensure [user] [server] [-First]`, `Ws-Logon [user] [server] [-First]` | log-on state; address of the connected server; start WorkStation and log on (used by `ebo.sh logon` / `firstlogon`, which supply the password file). `Ws-Ensure` logs off first when another server is connected |
| `Ws-Select '/Server 1/X'`, `Ws-Refresh` | select a System Tree item (expands parents), `F5` |
| `Ws-New parent 'Function Block Program' name` | New Object dialog: filter, pick type, name, Create (about 6 s) |
| `Ws-Delete path` | Delete key, answers `Confirm Delete` |
| `Ws-Export path file [mode]` | context menu `Export...`, preview, Save As, result (about 15 s). mode `Standard` (default), `Special` (keeps every binding) or `Library` |
| `Web-Station [path]`, `Web-Logon` | WebStation in an Edge window of its own, logged on |
| `Ws-Import parent file` | `File > Import...`, file dialog, preview, Import, Close (about 7 s). Throws the preview's messages when it counts an error |
| `Fbe-Open path` | `Ctrl+E` and wait for the editor window (about 17 s) |
| `Fbe-Import $p file`, `Fbe-Save $p`, `Fbe-Exit $p` | editor File menu by command id; Save waits out "Generating application..." (about 5 s) and throws the editor's message on a compile error |
| `Fb-Load parent name file [type]` | create if missing, open, import, save, exit. type `SpaceLogic Function Block Program` for a program in an MP-C / RP-C |
| `Fb-Check file` | compiler message for a program file from the editor started alone, or `compiles` |
| `Menu-List hwnd`, `Menu-Do hwnd menu item` | any menu command of the editor, e.g. `Menu-Do $p.MainWindowHandle 'Zoom' 'Zoom Out 200%'` |

What was learned building it:

- WorkStation is WPF and exposes nearly everything to UI Automation: tree items are named `/` + object name
  (not the full path), dialogs have automation ids (`FilterInfoTextBox`, `TextBox`, `LogOnButton`), the address
  bar is an edit box `PART_PathText`.
- The Function Block editor is a classic Win32 program: its menu can be read with `GetMenu` and a command sent
  with `WM_COMMAND`, which needs neither focus nor coordinates. File menu when started from WorkStation: Save
  (13), Import, Export, Print, Exit (16). Started alone it has New, Open, Save, Save As instead.
- **Started alone** (`tam32.exe` with the WorkStation folder as working directory) the editor needs no server
  log-on: `File > Open` reads a `.aut`, `Options > Simulate` compiles it and shows live values. That is the
  quick syntax and compile check for a generated file.
- Bringing a window to the front: `SetForegroundWindow` is refused unless the caller has just produced input.
  A tap of F24 lifts that. Alt also does, but leaves the target's menu bar in keyboard mode. Clicking the
  taskbar button of a window that is already in front minimises it.
- `Process.MainWindowTitle` of WorkStation goes empty after a dialog; windows are found by listing the desktop.
- The file dialog's File name box takes no UI Automation value; `Alt+N`, typed path, Enter works.
- The question after an import of a foreign file and the file dialog are both titled `Import`. The file dialog
  has an element with automation id `1148`, the question has not.
- Saving an empty diagram gives a box titled `Tam32`: "Error: Compilation of program failed."
- WorkStation logs itself off after some idle minutes. Classic Mode stays on across log-ons.

## The .aut format, second round (2026-11-21)

Sources: 256 files of the shipped macro library
(`C:\ProgramData\...\WorkStation\Function Block Editor\Macro Block Library`), the editor help
(`TAMenta.chm`), and a calibration sheet.

- Expression blocks take braces: `XPB {A<-45|A>50}`, `XPR {f?B:A}`, `XPI {e?1:3}`. Capital letter = analog
  input, lower case = binary. Inputs are pins in alphabetical order. Operators: `! * / % + - << >> < > <= >= =
  != & ^ |`, `a ? b : c`, functions `LN LOG EXP COS SIN TAN ACOS ASIN ATAN SQRT ABS INT`, `x**y`.
- Flag (last number in the brackets) = the three check boxes of the block dialog (2026-11-22, editor help
  "Configure a Function Block" and production programs): **1 Public, 2 R/W, 4 Backup**. So PVR 7 = public,
  writable, kept over a power failure; 3 = the same without backup; 6 = private. SR 4 / 5, ALARM 5, DELAY 0 / 1
  / 5, SHR 4 / 5, ACCUM 6, PIDA 3 / 6 / 7, PIDP 3. `aut.py`: `block(..., public=, rw=, backup=)`.
- A name with a backslash, `MODULE\Signal`, puts the block in a module; modules show as groups in WorkStation.
- Constants: `[Const]` lines `Name~value~'unit'~public~1~''` (public 1 or 0; the fifth field is 1 or 17,
  meaning not known). A constant name can stand where a block parameter
  goes: `DELAY (DHW_ALM_DLY,0)`, `FILT (TOUT_FILT_T)`, `LIMIT (TS_MIN,TS_MAX)`, `CURVE (1,-20,CRV_N20, 0,CRV_0)`.
  In WorkStation they come out as properties of the program object, so they can be changed there.
- `CURVE (limit, x1,y1, x2,y2, ...)`. `PIDA (ControlInt,UMin,UMax,StrokeTime)`. `ALARM`, `TSCH`, `AI`, `AO`,
  operators (`Op?:`, `OpR @ (0.5)`, `OpW (1)`) have examples in the macro library.
- **Pin numbers are not always the order drawn.** PIDA: MV 0, SP 1, Mode 2, TSg 3, G 4, Ti 5, Td 6, DZ 7, drawn
  as MV, SP, Mod, G, Ti, Td, DZ, TSg (from `Heating/Control/HOTWATER.AUT`). Wiring by drawn order compiles and
  runs with gain, integral time and tracking signal on the wrong inputs; crossed wires at the block are the tell.
- PIDA mode: 0 off (output follows TSg), 1 normal, 2 forced to UMax, 3 forced to UMin. e = SP - MV, positive
  gain = heating. Gain = 100 / proportional band.
- **PIDA: wire the block's own output back to TSg** (2026-11-21). The block adds each cycle's step to the tracking
  signal; with TSg left at a constant 0 the output sits at one step (a few percent) and never integrates. With the
  output fed back it behaves as a PI controller. A controller that must give 0 % while disabled: mode 3 (forced to
  UMin = 0), not mode 0, since TSg now carries the output. `aut.py` routes the self-wire.
- **Never enable a controller or set a latch from ONE sample of a sensor check or a feedback** (2026-12-27 offline, 2026-12-28
  on the server). A bare range check into the mode of a PIDA forces 0 % for one cycle, and the output, which is also its
  memory, starts again from there: DH-ex2, one cycle out of range, hot water 40 to 60 % off, more than 1 % for 83 to 110 s;
  heating 24 to 76 %, 184 to 310 s. A raw value into a latched limit is worse: apartments, one supply reading of 90 or
  150 degC shuts the heating valve until a reset. The loops that hold the last good value from the first bad sample and
  declare the fault after 5 s (conference room, apartments hot water and fan) do not move at all for 1 or 2 bad samples.
  All three examples (DH-ex2, apartments, AHU01) are repaired that way and measured on the server: 1 or 2 bad cycles move nothing. The latched limit
  judges only a value inside the sensor range that has stood for 5 s; out of range is a sensor fault, not a high temperature.
  Price: a real over-temperature of up to 4 s no longer trips, a longer one trips 4 s later (apartments model: peak +0.36 K, 5 s longer above the limit), and a reading above 120 degC counts as a sensor fault, not as a trip.
  A reading that dithers across the limit starts the 5 s again with every good sample: calculated for 0.01 K per s, the trip comes 10 s after the true crossing with +-0.1 K, 19 s with +-0.3 K.
  Write the range check as `!((A>=lo)&(A<=hi))`: the new checks of DH-ex2 and AHU01 are in the form `A<lo|A>hi`, which takes not-a-number as good (that form was measured on a server; both are repaired since).
  The apartments supply loop also has the fault of the conference room's valve loops: one reading of 74 degC, below the limit,
  leaves its valve 22 to 34 % too far open, more than 1 % off for 263 to 323 s; since the repair of the limit 90 degC did the same.
  All three PI loops of that example (supply, hot water, fan) are now repaired, also measured on the server: an integral of their own that follows the final
  command only for a named cause and is not moved further into a limit; it equals a plain PI in 69 cases (`loop_check.py`), the form before failed 29.
  Open: its integral is bounded at 0, not at the output's own lower limit. A fan with a minimum of 20 % therefore comes up slower after a restart than with the form before (up to 17.5 % less, more than 1 % for 132 s,
  offline). Bound the integral so that the output starts at its lower limit, and judge a restart from its first second, not only when it has settled.
  Two traps on the way: a limit on the opening speed keeps a FAST loop off after every wrong reading (hot water 64 % too far shut), so make the start
  bump-free with an integral that begins below 0; and that offset must never be lower than what puts the output at its lower limit, or a
  sensor that comes alive after the start holds the valve shut for minutes.
  PIDA does NOT behave as if it took MV into its memory while it is forced (mode 3): one or two cycles with MV = 150 and mode 3 are not followed by an
  opening on the server, in two loops; with that memory the valve would open by 40 to 64 % more (2026-12-28).
- **`DELAY` with 5 s at a cycle of 1 s passes a condition in its 6th cycle**, not in the 5th (AHU01, server, 2026-12-28). A timer in expressions that adds TCYC passes in the 5th.
- **A loop that starts without a bump starts from ONE reading** (2026-12-27, offline in the interpreter, not on a server).
  Where the P step of the release cycle is skipped it is the first reading after the release, else the last one before it.
  That one reading 10 K wrong: conference room heating (form before 2026-12-28) 69 % off, more than 1 % for 89 to 115 s; apartments supply 20 %, 248 to
  255 s. Built 2027-01-01 (conference room, apartments, AHU01, stair fan; offline 0 % after one wrong reading): the median of three good readings IN A ROW; a held, replaced or out-of-range value sets
  the count back, and the loop stays in hold until three good ones have come. Nothing read before the fault may be one of the three: it is the OLD value when the plant has moved meanwhile. Same for a filter: it begins at the first such median, and is their running mean until its own time is over. The same for what is HELD through a
  fault: the last value before a sensor leaves its range is often wild, so hold the median of the last three values or
  outputs, not the last one (stair fan: 15 to 18 % off for as long as a door is open). `examples/confroom/wrong_start.py`.
- **Guard what divides, and begin every memory at a value that was measured** (2027-01-01, offline in the interpreter; the rule `X/0` = `X` was measured on a server).
  An integral time of 0 in `dt/Ti` gives the fastest integral, not none: write `T>0?D/T:0`, which also stops it for a negative time and for no number (six loops in `examples/`, `examples/confroom/ti_zero.py`).
  A filter memory that starts at 0 drives the heating curve for hours (2 h filter, -20 degC outside: 18 K too low): begin at the first middle value once the inputs are live and take the running mean until the filter time is over (`examples/apartments/outdoor_start.py`).
  A timer for "the value does not move" must stand still while no report comes, or a sensor that returns with the same value counts as stuck (`examples/apartments/silence.py`).
  The price of waiting for three good readings is two cycles at every start: 6 % on a fast fan loop for 43 s, nothing on a slow one (`examples/apartments/fan_start.py`).
- **PIDA with TSg = the FINAL valve command of the cycle before** (through a DELR, so an interlock / manual /
  release that zeroes the valve is tracked) did not work (2026-12-10, conference room floor): in a no-demand state
  the output flickered between 0 and ~78 % from one published value to the next, and a 3 s sensor spike (the
  measurement itself held, never seen by the block) moved it from 43 to 78 % although the trace showed its MV (the held last good value) unchanged. Cause not found. The expression form below replaced it and is proven on the bench (conference room
  runs 6-7: `seq`, `spike`, `condensation`, `override_interlock`, `status` pass on it). For a loop that must track an
  external final value, write the velocity-form PI as expressions: `u = prev_final + G*(e - e_prev) +
  G*e*dt/Ti`, clamped 0..100, `e_prev` through a DELR (see `examples/confroom/make_room.py`, now `u = G*e + I` with an integral of its own, since in the velocity
  form a limit that acts for one cycle overwrites the integral; section "Conference room floor").
- SR toggles each cycle when set and reset are both true.
- Wires: `>src:0 = {{dst,pin}}` direct; `{{x,y;x,y;dst,pin}}` with corner points; fan-out
  `{{jx,jy{branch}{branch}}}` where each branch is points and a destination. A wire point is drawn one cell
  above its y: to meet a pin at block y + 5 the point needs y + 6.
- Grid: 5 px per cell at 100 %. Sizes in cells (w x h, input pins from the top, output): standard block 10 x 10
  (1 pin at 5; 2 at 2, 8; 3 at 1, 5, 9; output 5); expression with n >= 4 inputs 3n - 1 high, pins at 1 + 3k;
  expression width max(10, ceil(1.5 * length + 2.5)); two-parameter blocks (DELAY, LIMIT, HYST, OSC, CURVE)
  10 x 14, pin and output at 7; PIDA 15 x 27, pins at 3 + 3k, output 14; SR 12 x 10; RO / BO 10 x 6 plus an
  output stub; RI / BI have 8 cells of input stub left of the body; AND / OR 6 x 6; constant operators 9 x 3
  with the output at the top.
- RI / BI / RO / BO are accepted in a program on the Enterprise Server (the help says Xenta 700 only). In an
  export their values appear under GUID names.

## Generator (scripts/aut.py)

`Program.hfb(name, module)` (hierarchical block with its own diagram: `inp`, `out`, `o`, and the same calls
inside), `Program.check()` (open inputs and binary / analog mix-ups, HFBs included: run it before every load,
the server only says "compilation failed"), `Program.block(type, name, params, unit, public, module, rw, backup)`, `Program.const(name, value, unit, public,
bind)`, `Program.alarm(name, src, text, delay_on, delay_off, priority, module)`, `Program.wire(src, dst, pin)`
with pin a number, a PIDA / PIDP / SR / SHR / ACCUM pin name or an expression letter. A unit given as `°C`, `%`,
`Pa`, `s` or `ppm` is written as EBO's unit code; RI and BI get the parameter list the editor writes. Block
sizes and pin rows come from the catalogue (shape and offsets in pixels, 5 per cell), which agreed with every
hand measurement and with the wire end points of 1900 production blocks; only expressions, I/O blocks, PIDA and
the constant operators are worked out in the code. `save()` lays out
and routes: columns by signal depth shared by all modules, one band per module, set values one column before
their first reader, every wire in right angles through a channel between columns and, when it skips columns or
changes band, a lane above the destination band. Block and parameter counts are checked against
`reference/MentaBlocks.xml`. An expression whose pin order would depend on how capitals sort against lower case
is refused. `expected()` gives what an export must show.

## What production programs showed (2026-11-22)

Source: exports of a running EBO 3.2 site (14 Function Block programs, 15 to 490 blocks each, two Script
programs, 15 graphics, about 150 alarms, 230 trend logs). Read with `scripts/ebox.py`. Everything marked
"tried" was loaded into EBO 7.1 afterwards.

- **PIDA and PIDP both have their own output wired to TSg**, in every loop (17 + 4), and the mode comes from
  `XPI {a?1:3}`: the two traps found the hard way are simply how it is done. PIDP numbers its pins in the order
  drawn: MV 0, SP 1, Mode 2, G 3, Ti 4, Td 5, DZ 6, TSg 7 (tried).
- **ALARM block**: `ALARM (DelayOn,DelayOff,Priority,'guid','','alarm text','reset text')`, one binary input,
  flag 5. On the server it becomes an `alarm.ChangeOfStateAlarm` object below the block's module, named as the
  block, with message, priority and delay taken from the parameters and the monitored signal bound (tried, with
  the fourth field left empty). So a program brings its own alarms: no clicking, and they survive a reload.
- **Constant bindings travel in the file**: section `[InitialBindings]` after `[Const]`, one line
  `ConstantName;../Folder/Object/Property` per public constant. Tried: the constant took the value of the
  other program's signal right after the load, and the binding shows in a Special export. A line naming an RI
  block is kept by the editor but has no effect. `p.const(name, value, bind='../X/M/Signal')`.
- **HFB** (hierarchical block): the line `#n "Name" [x,y,0,0] '0x10001','' = HFB {}` is followed by `{`, the
  inner diagram (block lines and wires, **ids starting again at 1**, further HFBs nested the same way) and `}`.
  Inside, `HFAI` / `HFDI` are the analog / binary inputs and `HFAO` / `HFDO` the outputs, named; outside, the
  HFB's input pins and outputs are numbered `0, 1, ...` (`>2:1 = ...` is the second output). Modules are a
  separate thing: a block inside an HFB still carries `Module\Name`. **Generated by `aut.py` since 2026-11-22**
  (`p.hfb(name, module)`, `inp`, `out`, `o`): a nested HFB used twice compiled and ran on EBO 7.1, and the
  editor draws the wires onto the pins. How the editor draws an HFB: 12 cells wide; height 3 N + 7 cells for
  N = the larger pin count, made even; the pins of one side floor((H - 2) / (n - 1)) cells apart, centred
  (seen right for 4, 10, 12 and 16 pins; **a side with exactly two pins has them at rows 2 and H - 2**, seen on
  heights 14 and 20 on 2026-11-22: until then every wire to such a pin ended in a short slanted piece; three pins
  on a side not seen);
  HFAI / HFDI / HFAO / HFDO are 8 x 4 with the pin at row 2.
- **Expression pins are sorted alphabetically without regard to case** (`a, B, C, D, e`), seen on a 446-block
  program where only that order gives every pin a source of the right kind. `aut.py` follows it.
- **HFB pins outside follow the block ids of the inner HFAI / HFDI (inputs) and HFAO / HFDO (outputs)**, not
  their position on the sheet.
- **Expressions**: inputs need not be consecutive letters (`XPB {(A>=Z)&(A<=X)?1:0}` has pins A, X, Z); private
  constants by name (`XPB {A<MinTemp|@A>MaxTemp}`); an `@` inside the text is only where the editor breaks the
  line on the block.
- **Wires**, complete grammar: `>src:out = {group group ...}`. A group is `{points;dst,pin}`; a fan-out is
  `{points{branch}{branch}}` with branches nested as deep as needed; several groups side by side all start at
  the output. A path ending in `x,y.` is an open end (a stub drawn to nowhere). `>0 = x,y,N {{x,y;...}}` lines
  are frames drawn around a group of blocks, no signal.
- **Other blocks met**, all in the catalogue and now laid out from it: `PRCNT (v0,v100)` (0 ... 100 % between two
  values), `SHR (init)` sample and hold (pins D, c), `TRIG (mode)` one-cycle pulse (0 / 1 rising, 2 falling,
  3 both), `RAMP (rate)`, `ACCUM (init)`, `DELB / DELI (init)` one cycle delay, `MAX ()`, `MIN ()`, `NOT ()`,
  clock blocks `HOUR () SECOND () MONTH () WDAY ()` for time conditions, operators `Op?:` and `Op:?`
  (multiplexers), `Op+ Op- Op/ Op> Op< Op= Op<= Op&& Op!!`. An RO can be read inside its own program (it has
  an output).
- **Unit codes** seen: `0x10001` none, `0x280001` °C, `0x200001` %, `0x200002` ppm, `0x230002` Pa, `0x2e0007` s;
  `0xf0001` on air flows and `0x170001` on humidity (exact unit not checked). Tried: the import takes the codes.
  Structure (2026-11-24): code = prefix << 24 | category id << 16 | unit id, ids from `Enterprise
  Server\definitions\system\units\*.xml` (120 categories): Temperature 40 (°C 1, K 2, °F 3), Percentage 32 (% 1,
  ppm 2), Humidity 23 (% Rh 1, so `0x170001` is % Rh), Voltage 50 (V 1, `0x320001`); prefix `0xfd` = milli, so mV
  = `0xfd320001`, ms = `0xfd2e0007` (used in the type definitions). No dBm unit. On a server value: `Unit` attribute
  of the Value PI (hex digits upper case in the export).
- After a save the file also has `[Ral]` (ends with `1,1000`: cycle time in ms), `[Entr]` (one `@"name",...`
  line per RI, `$"name",...` per BI), `[Dev]`, `[Print]`. None of them is needed in a file to import.
- Habits worth copying: modules named `Inputs`, `Outputs`, `Alarms`, `SP`, then one per loop; every setpoint a
  public PVR; sensor fault alarm = `XPB {A<MinTemp|@A>MaxTemp}` into an ALARM block per sensor.

## Objects from a file (works, 2026-11-22)

Objects of built-in types need no type definition in the file, only `<OI NAME= TYPE=>` with `<PI Name= Value=>`
values and `<PI><Reference Object= Property=/></PI>` bindings. A file written by `scripts/objects.py` and loaded
with `Ws-Import` gave, in 7 s: a folder, an interval trend log, a change-of-value trend log, a trend chart of
both, a change-of-state alarm, an out-of-range alarm, a deviation alarm against a setpoint signal, and analog /
binary / string server values, all bound to signals of a program. Read back with a Special export: values and
bindings as written.

- File frame: `<ObjectSet ExportMode="Special" Note="TypesFirst" Version="7.1.1.132">`, `<MetaInformation>`
  (ExportMode, RuntimeVersion, SourceVersion, ServerFullPath), `<ExportedObjects>`. A `<Types>` block is needed
  only for objects with generated types (programs, graphics, menus).
- A `Reference` is relative to the object that holds it: `Object="../../Program/MODULE" Property="Signal"`; a
  reference to an object as such (a log shown in a chart) has no `Property`.
- Types and properties (from the production exports):
  `trend.TLog` Interval (ms), LogSize, Enabled, LogPoint -> signal;
  `trend.TLogChangeOfValue` DeltaValue, LogSize, Enabled, LogPoint;
  `trend.view.GraphicalTrendView` with one hidden child `trend.view.TrendLogSeriesProperties` per curve
  (DisplayLog -> the log, Color);
  `alarm.ChangeOfStateAlarm` MonitoredVariable, AlarmMessage, ResetMessage, AlarmPriority, ResetPriority,
  TimeDelayToOffNormal (s);
  `alarm.OutOfRangeAlarm` HighLimit, LowLimit, HighLimitMessage, LowLimitMessage, ResetMessage, priorities,
  TimeDelayToOffNormal, Deadband;
  `alarm.OutOfReferenceRangeAlarm` HighDiffLimit, LowDiffLimit, SetpointReference -> signal;
  alarms also take Category -> `~/System/Alarm Control Panel/Alarm Handling/Categories/<name>` (the category
  itself travels in a `<SupportingObjects Container=...>` block after the objects) and ShuntPoint -> signal;
  `server.point.AV / BV / SV` Value (a number, or a binding);
  `schedule.NSPDigitalSchedule`: hidden children `WS00001` ... `WS00007` (`DailySchedule`, DayOfWeek) each with
  `TVP0000n` time-value pairs (Hour, Minute, Value; `Null="1"` ends an entry). Written by
  `objects.py` `schedule(where, name, {"mon-fri": [("06:30", "18:30")], "sat-sun": [("09:00", "15:00")]})`
  (2026-11-22): imports in 7 s, a Special export gives the same children back, and opening the schedule in
  WorkStation shows the week as written (On blocks on the right days and hours). A minute of 0 is left out, as in
  the production exports. Bind a program input to the schedule's `Value`.
  `webservice.genericconsume.SimpleXml` (URL, PollingInterval) with child points (XPath) reads values from a
  web service. **Its URL holds the service's access key in plain text**, and so does every export of it.
- WorkStation's File menu also has `Import from xlsx...` (not looked into).
- A whole program or graphic comes in the same way from its own export, compiled code included, so a program
  built once can be put on another server without the editor.

## Reading an export (scripts/ebox.py), 2026-11-22

`ebox.py tree | binds | unpack | aut | bind`. `unpack` writes each program's text (`.aut`, with a summary:
blocks by type, modules, HFBs, alarm blocks, bound constants), each graphic (`.tgml`), each Script program's
source (`.txt`) and attached documents.

- A **Script program** is type `script.Program`; parameter `File` holds an XML text `<PEObject ...>` with
  `<Code>` (base64 of the source), `<ByteCode>` and `<BindingVars>` (name, line, kind). Inputs and outputs are
  `<Variable>` entries of the type and bind like any other point.
- The export of a program in a module-structured site shows RI / BI values under the block name in the module
  that holds them (`Inputs`), with their bindings in Special mode.
- A server backup (`.xbk`) is a zip: `Configuration/configuration.db` and `Historical/*.db` (SQLite), licence
  and domain files, and the server version in a file name (`3.2.2.61.serverrevision`). A backup holds the user
  database, so treat it as a secret. **Programs and graphics come out with `ebox.py xbk backup.xbk outdir
  [name]`**: the text is not in the database but in zip members `UDT/pu/udt/<a>/<b>___AutFile.cdata` (plain
  gzip of the `.aut`; graphics `___FILE.cdata`), named after the object's type `udt.<a>.<b>`; the object path
  for a type comes from table `ObjectInstance (Id, ParentId, TypeName, NAME)`. Further tables, read by hand
  once: `ConfiguredVariableValue` (current values per module object: the setpoints as the operators left
  them, which differ from the start values in the text), `ForcedVariables`, `BindingEntry` (SubjectId,
  SubjectPropertyId, TargetId, TargetProperty: the subject reads from the target). A program of another
  server shows in a database only as a `system.placeholder.NetworkObject`.
- Trend log data exported from a chart is CSV: `"Time stamp","Value","Events","Comment","User"`, time and decimal
  comma in the locale of the WorkStation that wrote it.

## Graphics seen in production (2026-11-22), not yet in tgml.py

- Root attributes `UseGlobalScripts="True"`, `DisablePanAndZoom="True"`; content in `<Layer>` elements.
- Navigation: a `<Link Name="..."/>` inside a component is a binding point for an object (another graphic, a
  trend chart). A click on the component opens it; scripts do the same with
  `invoke(link.getFullBindName(), "ViewObject")`. Other commands used with `invoke`: `OpenInNewWindow`,
  `OpenInSelf`, `EditProperties`.
- Status of a value, not only the value: `<ConvertStatus Error="#FF6000" Forced="#FFD100" Stored="#42B4E6"/>`
  inside a `Bind` sets a colour by state; in a script `evt.getStatus()`, `evt.getUnit()`.
- `<TargetArea>` gives a component an invisible click area (plus / minus boxes of a setpoint stepper),
  `<Animate>` runs colour and size transitions on mouse over, `<TextBox>` is text with a frame and alignment in
  both directions, `<Expose ExposedAttribute= Name=/>` makes an attribute of an inner element a property of the
  component. Events used: OnDocumentLoad, OnSignalChange, OnMouseClick / Over / Out / Down / Up / Move.

## Dashboards from a file (works, 2026-11-22)

A dashboard is shown by WebStation only; WorkStation lists its settings. Everything below was written by
`objects.py`, loaded with `Ws-Import` and seen live in WebStation.

- `client.dashboard.Dashboard` (ShowTime, BackgroundColor, MinColumnSize 250, Margin, Gap) holds one hidden
  child `client.dashboard.DashboardWidget` per tile: InitialAddress -> the object shown, ColumnSpan, RowSpan,
  Order. **A tile shows any object that has a view**: a widget, a graphic, a trend chart. So a tile of one's
  own design is simply a graphic from `tgml.py`; there is no way to add a new widget type.
- Widgets are ordinary objects beside the dashboard (type `client.dashboard.widgets.<X>`), each usable on
  several dashboards:
  `PointGaugeWidget` DisplaySignal -> signal, Min, Max, UseNeedle, hidden children `GuideProperties` (Value,
  Color) for marks on the scale;
  `PointValueWidget` with hidden children `PointGuideSeriesProperties` (DisplaySignal, WidgetIcon 0 none,
  1 CO2, 2 cooling, 3 electricity, 4 heating, 5 temperature, 6 water, 7 lights, 8 blinds);
  `PeriodChartWidget` Period, with children `ChartSeriesProperties` (DisplayLog -> trend log, ChartType 0 bar,
  1 area, 2 curve, 3 line, CalculationMethod 1 max, 2 min, 3 average, 4 sum, 5 delta, 6 meter consumption);
  `LogGaugeWidget` DisplayLog, Period, CalculationMethod, Min, Max;
  `AlarmCountWidget` (needs nothing).
  Period: 0 today, 1 this week, 2 this month, 3 this year, 17 last hour, 7 last 24 hours, 8 last 7 days,
  9 last 30 days, 10 last 12 months. A colour is a signed 32-bit ARGB number (`-65536` = red).
- `objects.py`: `gauge`, `point_values`, `period_chart`, `log_gauge`, `alarm_count`, `dashboard(where, name,
  [(widget or path, columns, rows), ...])`.
- **Every object type with its properties is described in the server's own files**:
  `...\Enterprise Server\definitions\<area>\...\<Type>.xml` (`ObjectType Name=, Base=`, then `Parameter`,
  `ObjectReference`, `PropertyReference` and `Table` entries with type, default and the enumerations). A
  `Table` of type T means hidden child objects of type T. That is the way to find what a type not listed here
  takes; the guess made from these files was accepted at the first import. Areas there include alarm, trend,
  schedule, client (dashboards, panels), notification, report, modbus, bacnet, opcua, webservice, iot.

## WebStation by script (2026-11-22)

- `Web-Station '/Server 1/Folder/Object'` opens `https://localhost/#/Server%201/...` in an Edge window of its
  own (`msedge --app=`: no tabs, no address bar). The server's certificate is not issued for `localhost`, so
  Edge shows "Your connection isn't private": for localhost only, the function goes on through
  Advanced > Continue.
- `Web-Logon` (this copy has no verb for it: log on to WebStation by hand in the window `Web-Station` opens) fills the log-on form (`txtUserID`, `txtPassWord`, button `login`,
  all reachable through UI Automation) with the password set straight into the field, and answers Edge's
  offer to keep the password with "Not now".
- Seen 2026-11-22: `Web-Station '<path>'` straight after `weblogon` came up as an empty dark page (dashboard and
  graphic alike, also after a minute), and a stale Edge gave the same for the root. What worked: stop every
  `msedge` process, `Web-Station ''`, `ebo.sh weblogon`, then click through the list in the page (`Click` on
  the folder row, then on the object). Why the deep link fails in a new window is not known.
- The WebStation window is set topmost by `Web-Station`: while it is open the WorkStation driver fails (seen
  2026-11-22: `Ws-Delete` reports "not there", `Ws-New` "New Object dialog did not open"). Close it before any
  WorkStation step: `Get-Process msedge | ? { $_.MainWindowTitle -match 'Building Operation' } | % {
  [void]$_.CloseMainWindow() }`. `examples/ahu01/deploy.sh` does.
- In PowerShell a variable `$a` is the same as `$A`: a script line that assigns `$a` destroys the driver's
  `$A` (AutomationElement) for the rest of that call. Do not use `$a`, `$ct`, `$ts` as names in `ebo.sh run`.

## Movement and components of one's own (works, 2026-11-22)

Read from the 846 components and 31 snippets shipped with the Graphics Editor
(`C:\ProgramData\Schneider Electric EcoStruxure\Building Operation 7.1\Graphics Editor\Components` and
`Snippets`), then tried with `tgml.py` in a graphic bound to a running pump signal.

- **A component is TGML, not SVG**: a file `Name.tgmlcomponent` whose root is `<Component ContentWidth=
  ContentHeight= Width= Height= Name=>` holding the same elements as a graphic, `<Expose ExposedAttribute=
  Name=/>` for what the user of the component may set, `<Metadata Name="Name" Value=/>` and `Description`. A
  `.png` of the same name beside it is the picture in the Components pane. A component placed in a graphic is
  the same `<Component>` element with `Left` and `Top`; Width / Height against ContentWidth / ContentHeight
  scale it. A snippet (`.tgmlsnippet`, root `<Snippet>`) is a piece of behaviour to drop on an element.
- **`<Path PathData="M.. L.. C.. Z">` takes the same path letters as an SVG path**, so a drawing made as SVG
  carries over shape by shape: `Graphic.from_svg(file)` reads path, rect, circle, ellipse, line, polygon and
  polyline with their fill and stroke (no transforms, gradients or text), and `place()` puts the result into
  a graphic, `save_component()` writes it as a component file.
- **Movement = an `<Animate>` inside the thing that moves**, started and stopped by a bind on its `Animation`
  attribute:
  `<Animate Animation="Stop" Attribute=.. From=.. To=.. Duration="seconds" CalcMode="Linear"><Bind
  Attribute="Animation" Name="X"><ConvertValue AttributeValue="Stop" SignalLessOrEqualTo="0"/><ConvertValue
  AttributeValue="Start" SignalMoreOrEqualTo="1"/></Bind></Animate>`. It repeats while started.
  - turning: wrap it in `<Rotate>` (Attribute `Angle`, 0 to 360) as a child of a Component; it turns around the
    component's middle (`fan()`, `place(..., spin=)`). A static `<Rotate Angle= Center=/>` just tilts.
  - running marks on a pipe: `<Translate>` with Attribute `X` or `Y` on a group of marks, inside a
    `<Component Clip="True">` as long as the pipe; moving by one mark spacing and repeating looks endless
    (`flow()`).
  - blinking: Attribute `Visibility`, `CalcMode="Discrete"`, From `Visible` To `Hidden`, Duration 1
    (`alarm_lamp()`).
  - also in the library: `<Sequence Interval=..>` on a group shows its members one after another as frames;
    Attribute `Fill` / `Stroke` / `ScaleX` / `Opacity` for colour and size transitions; a script can start any
    animation with `setAttribute("Animation", "Start")`.
- **Info box on click** (`info(x, y, title, text)`): a component holding the mark and a hidden `<Group
  Name="pop" Visibility="Hidden">`; its script toggles the group
  (`evt.getCurrentTarget().getChild("pop").setAttribute("Visibility", ...)`). With `Clip="False"` the box may
  reach outside the component; it must come last in the file to lie on top (`tgml.py` keeps such items in
  `Graphic.top`). Tried in WorkStation.
- The shipped components keep their logic in shared functions (`_setAnalogueFans(evt)` ...) that a graphic gets
  with `UseGlobalScripts="True"` and the snippet "GlobalScripts"; what `tgml.py` writes needs none of that.

## More compiler and import rules (2026-11-22, from building a 360-block program)

- **A public constant may be written in one place only** ("Public constant used more than once: X"). The same
  constant as parameter of two blocks, or twice in one block, fails. `aut.py` writes such a constant as
  private (value kept, no longer a property of the program) and says so at `save()`.
- **A public constant is refused in `OpR` too** ("Public constant not supported in constant operator: X", 2027-01-01), as in an expression. To use its value
  in an expression and keep it a property of the program: `LIMIT (0,X)` with a big number at its input (the DH-ex2 example, `TOUT_FILT_T`). `check()` reports both.
- **The real compiler message comes from the editor started alone**: `Fb-Check 'C:\...\X.aut'` (driver) opens the
  file there, runs `Options > Simulate` and returns the message, or `compiles`. A save to the server only says
  "Compilation of program failed". Run it before every `Fb-Load` of a new program.
- **"Failed to parse Menta application. Code error. Row .. Col .." at a save** came from a stale editor: a load
  that failed had left its editor open, and the next load of a program with the same name (after the object
  had been deleted and made again) attached to that window. `Fb-Load` now closes any editor with the
  program's name before it starts and after a failure. The file was never at fault.
- Things that turned out to compile and run: constant names as parameters of PIDA, PIDP, PRCNT, HYST, RAMP;
  feedback loops through several blocks; ACCUM, SHR, DELI, the clock blocks; HFBs with 16 pins; a pin named
  like a block inside.
- **An export rewritten by a program must keep the embedded files in CDATA sections**: without them the import
  ends with "Import failed to commit changeset ... Function_Block_Plugin ... Empty binary file" (the preview
  shows 0 errors). `ebox.py bind` puts them back. The details of a failed import are behind "Copy to
  clipboard" in the result dialog.
- The public signal of an ALARM block is the alarm object's state, not a 0 / 1: 0 normal, 1 alarm, 2
  acknowledged, 3 reset (cause gone, not acknowledged), 4 disabled, 5 fault (`alarm\pt\AlarmState.xml`). A lamp
  bound to it with "1 or more = on" stays lit after the cause is gone: `tgml.py alarm_state()` shows the states.
- Programs start with every input at 0 until its binding delivers: latches for "contact open = alarm" trip in
  that moment (fire, stop, pump feedback) and need one reset after the first load.

## A controller without the hardware: SpaceLogic MP-C / RP-C (works, 2026-11-22)

- An automation server (AS-P, AS-B) cannot be added without a connection: `Servers > New > Server` is a link
  to a running server and asks for its address and log-on.
- **A BACnet/IP controller can**: New `BACnet Interface` on the server, then under its `IP Network` New >
  `SpaceLogic Series` > `MP-C-15A / 18A / 18B / 24A / 36A`, `MP-V-7A / 9A`, `RP-C-12A/B/C`, `RP-C-16A/B/C`,
  `RP-V-4A / 5A`, `IP-IO-DI10 / UIO10 / UIO5DOFA4` (`Ws-New '<...>/IP Network' 'MP-C-36A' 'Name'`). The device
  is created with `Application`, `IO Resources/Onboard IO` (MP-C-36A: `Ub 1` ... `Ub 20` universal inputs,
  `Uc 1` ... `Uc 8` universal inputs / outputs, `DO 1` ... `DO 8`), `Modbus`, `Sensor Bus`.
- **Its program is a `SpaceLogic Function Block Program`** in the Application, edited by the same editor:
  `Fb-Load '<device>/Application' 'AHU' file.aut 'SpaceLogic Function Block Program'`. The full 360-block
  program with HFBs and 33 ALARM blocks was accepted. On save the editor reports "Save successful.
  Downloading to device... Download failed, device is offline": the program is stored on the server and goes
  to the device when it is connected. Type in an export: `bacnet.mpx.program.fb.Program`, modules
  `bacnet.mpx.program.fb.Module`, alarm blocks `bacnet.mpx.program.fb.Alarm`.
- **I/O points are plain objects, so they come from a file** (`objects.py obj()`), imported below
  `<device>/Application`: `bacnet.mpx.point.TemperatureInput`, `VoltageInput`, `CurrentInput`,
  `ResistiveInput`, `DigitalInput`, `CounterInput`, `VoltageOutput`, `CurrentOutput`, `DigitalOutput`,
  `DigitalPulsedOutput`, `TristateOutput`, `PulseWidthOutput` (definitions in `definitions\bacnet\mpx\point`).
  Properties: `Terminal` -> the terminal object (`../../IO Resources/Onboard IO/Ub 3`, a reference without
  property), scaling `ElecBottomOfScale / ElecTopOfScale / EngBottomOfScale / EngTopOfScale`, `Polarity`,
  `ThermistorType`, `DigitalFilter`, `Offset`. The BACnet object number (`ForeignAddress`,
  `<analog-input, 10>`) is given by the server when the file leaves it out. Values that arrive over the
  network are `server.point.AV / BV` in the same Application.
- **Bindings**: a program input reads the point (`AHU/Inputs . TE1 <- ../../TE1 . Value`, written with `ebox.py
  bind` on an export of the program, then delete and import). An output point takes its value from the
  program's output block, and only from an output block; a private RO / BO is addressed by the GUID the
  editor gave it at the save: `TV1_Ctrl . Value <- ../AHU/Outputs . 48551C47-...`. The GUIDs are in the program
  text of an export and survive delete-and-import of the program, not a new save. A reference from an output
  point to a computed public signal is dropped at import without a message.
- Worked through for a whole unit, by script: `examples/ahu01/deploy_mpc.sh` (device, program, 39 points, 73
  bindings, read back from an export; about 5 minutes).
- Not possible to check without the device: download, the live values, the alarms.

## Step chain (start / stop sequence) in a Function Block program (works, 2026-11-26)

Worked example: `examples/fan-sequence` (fan + shut-off damper, 5 steps, supervision, sequence alarm, trip,
a steps list on the graphic, four tests by MQTT). Enterprise Server only, field simulated in the program.

- **The chain is expressions closed through one-cycle delays.** `DELI` holds last cycle's step, `DELR` the timers,
  `DELB` the latches; every cycle computes the new step, step time, settle time and check pointer from those. One
  XPI does the step: `t?0:(A=0?(p&!q?1:0):(r?4:(s?(A=5?0:A+1):A)))` (t trip, A step, p demand, q alarm held, r jump
  to the first stop step, s step finished). The timers restart when the step changes (`Step <> Prev_Step`,
  `Prev_Step` being the `DELI`). A step's requirement count, settle and supervision time come from one nested
  expression per quantity on the step (`N_Req`, `T_Settle`, `T_Max`).
- **Requirement pointer (`RQ_AT`)**: one requirement forward per cycle while met, back at once to the first one not
  met; the step is finished when every requirement has held for its settle time. The supervision timer runs while
  a requirement is not met (in the run step it restarts when all are met again); at `T_Max` the alarm latches the
  step and the first requirement not met (`AL_Step`, `AL_Req`).
- **Expression rules met on the way** (on top of "The .aut format"): at most 8 inputs and 60 characters per
  expression; input letters in sort order, capitals first (`A B ... p q r`), else the pins are wired in a
  different order than meant (`aut.py` refuses such an expression).
- **Trip**: drop the commands in the command expressions themselves (`Fan_Cmd = !Trip & ...`), not through the
  chain: the chain reaches step 0 one cycle later.
- **An alarm object per step and requirement**: an ALARM block on `Seq_Alarm & AL_Step=k & AL_Req=j` (priority 2)
  per pair, one on the trip (priority 1); the server makes alarm objects `<program>/Alarms/Seq_S<k>_R<j>` whose text
  names the step and the requirement. **No single quote in the alarm text**: the .aut string is in single quotes,
  one inside ends it, and the alarm object comes with an empty text without any message (`aut.py` refuses it now).
  The same in a block's description or unit ("rank of today's hour"): there the check (`Fb-Check`) stops with
  the line number of that block. `aut.py` refuses a single quote in a name, unit, description or alarm text.
- **Seeing the alarms**: an **Alarm View** object (`Ws-New '<folder>' 'Alarm View' 'AlarmList'`, opened with
  `Ws-Open`) is a live alarm list; its Quick filter (top of the view) narrows it to one folder's sources. Window >
  Alarms was ticked on this machine but showed no pane.
- **Test by MQTT** (`examples/fan-sequence/run_tests.sh`, `seqtest.ps1`): commands go in through the MQTT client's
  subscription (`{"pointId":"/Server 1/<folder>/Cmd/<name>/Value","value":v}` on one topic, `mosquitto_pub -f` with
  the message in a file), the program's signals come out through data groups, `mosquitto_sub -F "%I %t %p"` writes
  them with their time. `%U` (sub-second time) is refused on Windows ("not supported"): the trace has whole
  seconds. With a Finnish (decimal comma) locale `Get-Date -UFormat %s` gives a comma: use
  `[DateTimeOffset]::UtcNow.ToUnixTimeSeconds()`.
- **Do not name a variable `$a`, `$ts` or `$ct` in code that calls the driver**: PowerShell names ignore case, and
  `lib.ps1` keeps the UI Automation classes in `$A`, `$TS`, `$CT`. A loop variable `$a` hid `$A` from every driver
  function called in the loop, which then failed with "You cannot call a method on a null-valued expression".
- A `mosquitto_sub` left running by a broken run keeps writing into the same trace file (NUL bytes, doubled
  lines): stop any left over before a new trace.
- **WorkStation logs off after 5 idle minutes**, and a new log-on closes the open tabs: log on and open the graphic
  right before each test. The graphic follows the program about 1 s behind.
- **Graphic helpers in `tgml.py`** for this kind of panel: `text_by` (text and colour by an integer state),
  `rect_by` / `circle_by` / `fill_by` (fill by an integer state), `button` (writes on click, no dialog:
  `setValue(b.getFullBindName(), v)` in the script), `set_button` (one per choice, filled while chosen) and `toggle`.
- `alarm_lamp()` (blinking) never showed lit in a screenshot: the capture tends to land in the hidden half of the
  blink. For a lamp that must show in a picture use `lamp()` with an alarm colour.

## Servers in containers, and more than one server (2026-11-23)

Schneider publishes the EBO servers as Linux container images: repository
`github.com/SchneiderElectricBuildings/EBO-Servers`, images `ghcr.io/schneiderelectricbuildings/ebo-enterprise-server`,
`ebo-edge-server` and `ebo-enterprise-central`, one tag per EBO build (see Versions below; linux/amd64 only). WorkStation and the editors stay Windows programs: the container replaces the server half only, and
WorkStation must be the same build as the server (7.1.1.132 here).

- **Licence and EULA come first, and they are the user's business, not the agent's.** The images are Schneider's
  and, by their README, subject to commercial licensing; activated licences are required. The server starts only
  with `NSP_ACCEPT_EULA=Yes`, which is accepting Schneider's end user licence agreement: read it, tell the user
  what it says, and start a container with that setting only when the user has said yes. With `No` the container
  exits with "EULA must be accepted before the server can start". A server without activated licences says so
  itself (system alarm "Licensing violation", a notice in WorkStation, and `System > LicenseManager`). This skill
  does not deal with licences and nothing in it is a way around them.
- **Versions**: the image tag is the EBO build, so a specific version is chosen in the `docker run` line. Tags in
  the registry on 2026-11-23:
  - Enterprise Server: 6.0.1.93, 6.0.2.112, 6.0.3.112, 7.0.1.71, 7.0.2.348, 7.0.3.142, 7.0.7010.1, 7.0.7010.3,
    7.1.0.10002, 7.1.1.132, 7.1.2.171, 7.1.2.9000, 8.0.1.20, and 18 hotfix tags (`HF-604-CP-10-14000-Consolidation`,
    `HF-712-CP-2-5000-Consolidation` ...).
  - Edge Server: the same builds without 7.1.2.9000, and also 5.0.1.128, 5.0.2.109, 5.0.3.117, 6.0.4.90; 22 hotfix
    tags.
  - The list as it is now (no account needed):
    `T=$(curl -s "https://ghcr.io/token?scope=repository:schneiderelectricbuildings/ebo-edge-server:pull" | python3 -c 'import json,sys;print(json.load(sys.stdin)["token"])')`,
    then `curl -s -H "Authorization: Bearer $T" "https://ghcr.io/v2/schneiderelectricbuildings/ebo-edge-server/tags/list?n=200"`.
  - WorkStation must be the same build as the server it logs on to, so another server version needs its own
    WorkStation installation. Keep an Edge Server and the Enterprise Server above it on the same build.
  - The database follows the version: use one volume per version (`es-7.1.2-db`), do not point an older image at a
    volume a newer one has opened. A newer image on an older volume means an upgrade (the image has
    `prepare-upgrade` and `get-upgrade-log` in `/opt/sbo/bin`); not tried.
  - A tag can be published again with other content. To stay on exactly what was tested, note the digest
    (`docker images --digests`) and start from `image@sha256:<digest>`, or keep a `docker save` copy.
  - Only 7.1.1.132 was run for these notes; the rest is the tag list.
- **Start** (Docker, published ports; the README's own example uses an ipvlan network, which a server needs when it
  must talk BACnet/IP or Modbus to field devices):
  `docker run -d --name es1 -h es1 --ulimit nofile=8192:8192 --restart unless-stopped -p 80:80 -p 443:443 -p 4444:4444
  -e NSP_ACCEPT_EULA=<the user's answer> --mount source=es1-db,target=/var/sbo
  ghcr.io/schneiderelectricbuildings/ebo-enterprise-server:7.1.1.132`.
  `Server state = ServerRunning` in the log after about 5 s. The database lives in the volume (`/var/sbo`): remove
  the volume and the server is new again. Log: `docker logs <name>`.
- **Weight**: image 1.1 GB; about 130 MB of memory and well under 1 % of a core idle, 140 MB with the AHU01 example
  running; database volume 80 MB.
- **First log-on of a new server** (a container, or a fresh database): user `admin` with the product's default
  password (the same as the user name), the certificate question, then a forced `Change Password` dialog (Old /
  New / Confirm), then `Select default workspace`. `EBO_SERVER=<address> ebo.sh firstlogon` does all of it; the
  new password is the one the user types into the credential box (or `EBO_ADMIN_PASSWORD`). It is pasted, not
  typed: a key that the keyboard layout maps differently would go wrong the same way in both boxes and nobody would
  know the password.
- **Certificate question** for a server reached by address: "issued for a different server's address", and
  "expired or not valid yet" as well when the dates of the two machines do not agree. The driver presses
  `Trust certificate` for that one log-on, never ticks "Always trust", and only for the address named in `EBO_SERVER`.
- **Classic Mode is off for a user who never switched it on** (so on every new server): `Ctrl+E` then opens the
  embedded editor and the pencil button is missing. `Fbe-Open` reads the toggle state of the `ShowClassicMode`
  button and switches it on.
- **Everything else is the same as on the Windows server.** The root is `/Server 1` there too, so paths and
  scripts do not change: `EBO_SERVER=<address> examples/ahu01/deploy.sh` loaded the whole AHU01 set (two programs,
  graphic, trend logs, schedules, dashboard, 165 bindings) unchanged.
- **Two servers, one WorkStation**: the window title is `<server name> - <address> - Building Operation
  WorkStation`. `Ws-Server` reads the address, and `ebo.sh logon` logs off first (`Shift+F4`, no question asked)
  when WorkStation is connected to another server than the one asked for. Plain `ebo.sh logon` means `localhost`.

### Edge Server

- The Edge Server image (`ebo-edge-server`, log line `Type = Edge Server CS`) is the software form of an
  automation server. It **runs alone**: WorkStation logs on to it directly, programs and graphics load as on the
  Enterprise Server, no Enterprise Server is needed. Its tree has `System` only (no `Servers`).
- `System > LicenseManager` is a folder on it; `LicenseStatus` in there holds one object per licensed feature:
  Automation Server, Enterprise Server (the connection to one), Field Devices, Server I/O, BACnet IP, Personal
  Dashboards, SAML Authentication, Meter Management, MQTT Read/Write, Microsoft SQL Server, OPC UA, AVEVA PI
  System, Serial Modbus, BACnet MS/TP, SmartDrivers, SNMP Notifications, TimescaleDB, WebStation, Zoning Tool.
  So field buses and protocols are licensed one by one: check there before planning a test with devices.
- `/opt/sbo/firmware` in the image holds Zigbee firmware only: firmware for field controllers has to come from
  elsewhere. Not tried: field devices of any kind, BACnet/IP, Modbus, firmware updates.

### An Edge Server below an Enterprise Server

- **Attach**: log on to the Enterprise Server, select `Servers`, `Ctrl+N` (the only type offered is Server), name,
  `Create`; next page Address / Protocol `https` / Port 443 / Username / Password of the lower server; `Next`
  shows an optional "Create Server from a Backup Set" page; `Create`. The lower server keeps its content, takes
  the new name (its log: `/Server 1 -> /Edge1`) and appears as `/Server 1/Servers/Edge1/...`. Done with
  `ebo.sh run` steps so far, there is no driver function for it.
- **The same name twice in the tree**: `Servers/Edge1/AHU01` now comes before `AHU01`. The driver's tree lookup
  matches direct children only, so `/Server 1/AHU01` is the Enterprise Server's own folder. (It used to take the
  first descendant of that name and exported the wrong object without any error.)
- **Bindings across servers, the rule: bind on the side of the lower server.**
  - Down (the lower server uses a value of the Enterprise Server): an input on the lower server bound to the
    Enterprise Server's value, written as the **absolute path** (`Object="/Server 1/AHU01/SIM/PLANT"`). A relative
    path that climbs above the lower server's root is dropped at import (its log: "A reference pointing above
    server root?") and the point reads 0 with no error on screen. `ebox.py bind` writes the absolute form when the
    target lies outside the place of import. Seen live: a change on the Enterprise Server reached the lower
    server's program input within seconds.
  - Up (the Enterprise Server uses a value of the lower server): **do not let the Enterprise Server read it.**
    A program input or a server value on the Enterprise Server bound to a signal of the lower server read 0, with
    the binding shown as made and no error (cause not found; the capture showed the lower server never opening a
    connection of its own, and the two machines' clocks were months apart). What works: plain value points on the
    Enterprise Server (`objects.py value()` without a source: BV for commands, AV for control signals), the lower
    server's program **output blocks** (`RO` / `BO`, shown as `<tag>_OUT`) bound to those points' `Value` with
    `Ws-Bind`, and the Enterprise Server's logic reading the points. The values then follow at once.
  - Proven with the AHU01 example split in two: plant simulation on the Enterprise Server, controller and graphic
    on the Edge Server (its own SIM program deleted). After Reset the unit ran in closed loop across the servers.
  - Deleting and re-importing a folder on one server leaves the other server's references to it dead (its log:
    `No Driver Module for Path ... of type system.NullType`): bind those again (`Ws-Bind`, in place).
- **Reading values by eye**: open the program, `Variables` tab, expand the module, then `Inputs` / `Outputs`:
  live values with units. The Graphics Viewer tab of a program is not a reliable reading.
- Server log of a Windows Enterprise Server: `...\Building Operation 7.1\Enterprise Server\db\logs\trace.log`.

### A real field controller on a container server (SpaceLogic RP-C, 2026-11-23)

Done with an RP-C-16A on the same network as the machine that runs the Enterprise Server container.

- **No ARM, so no Raspberry Pi**: every tag of the server images is `linux/amd64` only. Hardware for an Edge
  Server container is a small x86 machine.
- **The container needs the network itself for BACnet/IP.** With published TCP ports only (`-p 443:443` ...) the
  server hears no broadcasts and finds no devices. Start it with `--network host` (or on an ipvlan network as in
  Schneider's README) instead of `-p`; it still serves 80 / 443 / 4444. Then
  `Ws-New '/Server 1' 'BACnet Interface' 'BACnet'`; the log says `IP Network opened network #1 at <address>:47808`.
  With host networking only one server container can run on that machine's address.
- **A controller that was hosted by another server does not answer**: ping only, no Who-Is, no ReadProperty, no
  TCP port; it broadcasts a Who-Is for its former server's device instance every 30 s and Device Discovery does
  not list it. After its reset button it shows up under **ID initialization required**.
- **Hosting it**, on the server root, tab `Device Discovery`, type `BACnet devices`, binoculars = Discover all:
  1. right-click the row, `Initialize ID`, dialog `Assign device ID` (a free BACnet device instance): the row
     gets a name, model, firmware version, and `Not hosted`;
  2. make the device object: `Ws-New '/Server 1/BACnet/IP Network' 'RP-C-16A' 'Name'`;
  3. **drag** the discovered row onto that object in the System Tree. `Progress` lists Add IP Address to
     whitelist, Associate with device, Download, Upload. No menu command does this and the object's ID and
     serial fields cannot be typed.
- **Drag by script**: `Drag x1 y1 x2 y2` in `lib.ps1`. Moving the pointer with SetCursorPos while the button is
  down only selects the row; WPF starts a drag on real mouse-move input (absolute `mouse_event`). Expand the
  tree to the target first (`Ws-TreeItem '<path>'`): the Device Discovery view shows the tree collapsed.
- **`Ui-Click` on an element whose rectangle is empty clicks at 0,0** and opens the window's system menu: look at
  `Ui-Center` first, or click by position.
- **Programs**: `Fb-Load '<device>/Application' 'Name' file.aut 'SpaceLogic Function Block Program'`; the save
  downloads to the controller. Seen running in the device: `Executed by` = BACnet device, Status Running,
  `Number of cycles` counting. A blue arrow on an object in the tree means it still has to go to the device
  (`Device > Download ...`) or come from it (`Upload ...`). With a live device `Fbe-Save` can end with "after
  Save the foreground window is ''" although save and download went through (the wait at the end is too short).
- **Firmware**: a controller on much older firmware than the server (2.00 under a 7.1 server) was hosted and ran
  a small program; the server raised "Failure upgrading database download" on it. `Device > Upgrade firmware >
  Select device firmware` opens `Select Firmware`: a list (empty until a package is added), `Browse` for a file on
  the WorkStation machine, Download firmware (optimized / force), Compress, Show upgrade status, activation
  Manually / Immediately / at a time. The server does not fetch firmware by itself, with or without internet, and
  the images carry Zigbee firmware only: the controller firmware package comes from Schneider (partner software
  centre, account needed). Read its release notes for the allowed upgrade path first. Not done here: the upgrade
  itself, physical inputs and outputs.

### Modbus RTU on a SpaceLogic controller: device, register points, bindings (basics, 2026-11-23)

Seen on an RP-C-16A object under a 7.1 server. Made on a controller object that is not tied to hardware, so
creating and exporting are proven, live values are not.

- **Where**: `<controller>/IO Resources/Modbus` (type `bacnet.mpx.modbus.network.Modbus`). Serial only: Framing
  mode `RTU` (fixed), Baud rate, Parity, Stop bits, poll intervals in its properties. `IO Resources/Ports` lists
  the RS-485 ports and USB; there is no Modbus TCP on the controller (Modbus TCP devices go under a server).
- **Firmware**: a controller on old firmware (2.00) refuses the device at the commit with "Unsupported object
  type - structured-view" in the `Create New Object` log: the Modbus object needs newer controller firmware.
  Changing the Modbus object itself is refused the same way ("Unknown property '.../Modbus/BaudRate'"), and
  its blue arrow never clears.
- **Port**: the Modbus object's `Port reference` is empty at first; `...` opens "Choose an available port" with
  the controller's RS-485 ports. Set it, and Baud rate / Parity / Stop bits to match the devices.
- **Device**: `Ws-New '<controller>/IO Resources/Modbus' 'Modbus Device' 'Name'` (type
  `bacnet.mpx.modbus.MasterDevice`). Properties: `Device address` (the slave address, empty at first), `Poll
  register` and `Poll code` (what is read to decide the device is online), `Device identification`.
- **Points**, New below the device: `Modbus Analog Input Point`, `Modbus Digital Input Point`, `Modbus Integer
  Input Point`, `Modbus Multistate Input Point`, the same four as `... Output Point`, and `Modbus Point Group`
  (`Ws-New '<device>' 'Modbus Analog Input Point' 'Name'`, about 14 s each). Types in an export:
  `bacnet.mpx.modbus.point.AnalogInput`, `AnalogOutput`, `BinaryInput`, `BinaryOutput`, `IntegerOutput` ...
  Each is also a BACnet object of the controller (`ForeignAddress` `<analog-input, 11>`), numbered by the server.
- **Register settings** are on the point's Basic page under `Modbus Settings`: `Register number`, `Register
  type` (16 bit unsigned by default; pick the 32-bit / float form and word order the device uses), `Bit mask`
  for bits out of a register. Inputs are read, outputs are written.
- **Bindings**: as for the controller's own I/O points. A program input reads the point's `Value`
  (`Program/Inputs . X <- ../../<path to point> . Value`); an output point takes its value from a program
  **output block** (`<tag>_OUT`), bound with `Ws-Bind` or with `ebox.py bind` on an export. Bind again after a
  reload of the program.
- **After changes**: a blue arrow on the device or a point means it has not gone to the controller yet
  (`Device > Download ...`).

### A third-party BACnet/IP device on a server (2026-11-23)

- Device Discovery (server root tab, type `BACnet devices`, binoculars = Discover all) lists it, also a device
  behind a BACnet router (shown under `Network_1/<gateway>/Network_<n>`). The server and the device must be in
  one broadcast domain when the device has no BBMD; a firewall between them has to pass UDP 47808 both ways,
  the device's answers arrive as new flows.
- **Host it**: drag the discovered row onto `<server>/BACnet/IP Network` (`Drag`). A box says "Upload is
  required to host objects in device."; after OK the device is there as `bacnet.DeviceProxy` with an empty
  `Application`.
- **Bring its objects in**: right-click the device, `Device > Upload all objects`, `Progress` ... Done. The
  device's objects appear under `Application` with the device's own names, analog inputs as
  `bacnet.pointproxy.analog.Input` ("BACnet Analog Input (Generic)") with value, unit and status flags.
- Use them like any value: bind `<device>/Application/<object>` . `Value` into a program input, a graphic or a
  trend log. A device without COV is polled.
- The toolbar of the Device Discovery tab sits a few pixels differently from one server to the next (the
  binoculars were at x 500 on one, 516 on another): take a screenshot before clicking by position.

### Graphics: boxes with live content, colour by value (2026-11-23)

- `Graphic.popup(x, y, w, h, draw, side, mark)`: a round mark; a click opens a box whose content is drawn by
  `draw(p, ox, oy)` with everything a Graphic can draw (values, lamps, bars), a second click closes it. Same
  form as `info()` (a Component with a hidden Group and an OnMouseClick script). Binds inside a hidden Group
  keep running, and one bind name may stand in several places of a page.
- `Graphic.thermometer(x, y, name, lo, hi)`: fill colour and column height set by a script from the value, a
  straight-line blend cold - mid - hot (`setAttribute("Fill", "#rrggbb")` with a computed colour works).
  `Graphic.level_lamp(x, y, name, limit)`: two colours by a limit on an analog value (`ConvertValue`).
- **Loading a graphic again keeps its bindings** when the bind names are the same (`Gfx-Load` on an existing
  graphic; unlike a program, whose reload drops them). New bind names are simply unbound until `Ws-Bind`.
- `Gfx-Load` failed once while the graphic's own tab was open in WorkStation: `Tab-Close '<name>'` first.
- **Age of a polled value**: a device without COV or time stamps gives no "last updated". A small program with
  `DELR` (value of the cycle before), `TCYC` and an expression counts the seconds since any watched value
  changed (worked example: `examples/room-sensor`, `make_age.py`).

## Conference room floor: copies, bindings, MQTT test lane (2026-12-09)

Worked example `examples/confroom` (one room program copied per room, floor program, AHU01 as supply).

- **An RI may read another program's RI** (proven live): a room's `Inputs/T_Sup` bound to AHU01 `AHU/Inputs/TE2`
  showed the same 19.60 degC; `P_Duct` <- `PE1` likewise. Readers outside still get public pass-through copies
  (`Meas/T` = XPR "A") in this example, which are proven too.
- **MQTT commands write program parameters directly**: a subscribed message `{"pointId": "/Server 1/Floor1/CR103/
  Room/Set/Mode_Ovr", "value": 1}` (the full path of a public PVR / PVB, no `/Value`) changes it while the program
  runs, when the point is in a Data Group with Allow subscription. No server values in between are needed.
- **What can be forced or written from outside** (2026-12-27, WorkStation 7.1.1 with an administrator, program on an Enterprise Server). *Computed public signal*
  (SR, XPB, XPI ...): no. The property page shows it greyed out without `Force`, the value's menu has no force command, an MQTT write through a group with Allow
  subscription changes nothing (tried on a latch, a step number and a compressor command; a `PVR` in the same group took its value at once), and the Bindings view
  refuses it as the target of another program's output (red field, not saved). *Input block* (`RI` / `BI`): `Force` button on the tab Inputs, and the forced value goes through the program;
  an MQTT write does not change a bound input. *Output block* (`RO` / `BO`): `Force` button on the tab Outputs; the forced value stands against the program, also against its
  protections. Readers bound to the public signal in front of the output block do not see the force. A pressed `Force` holds from Save on; choose the value in the box beside it.
  Not tried: a binding from an import file, a Script program, a controller. So a memory inside a program cannot be forced away; a protection is lost through its
  inputs, its limits (`PVR`) or the output block.
- **A Data Group publishes changes only, also with the interval on**: a point that has not moved since the group
  was imported is never published (14 of 76 never showed). `PublishAllOnCOV` = 1 on the group publishes all its
  points whenever any one changes; with one live (changing) point in the group, every point arrives. Data Group
  parameters: `definitions\iot\DataGroup.xml` (also Delta, PublishOnStatusChange, Prefix, PathSectionCount).
- **`Ws-Bind` with ONE pair needs the unary comma**: `@(,@('point','/target'))`; `@(@('a','b'))` unrolls to two
  strings ("binding points not found: F, /"). Several pairs WITHOUT the comma: `@(@(...),@(...),@(...))`. With
  the comma and three pairs (`@(,@(a),@(b),@(c))`) the first pair was dropped ("binding points not found") and the
  third bound to a nonsense path, reported as "bound 2" (2026-12-16): read the bindings back after a `Ws-Bind`.
- **The log-on form keeps the Domain box** of the last log-on: a local `admin` after a domain user failed as
  "Wrong user name or password". `Ws-Logon` now empties the box when no domain is given.
- **One room folder exported (Special) and copied per room imports as many rooms** (`clone.py`): the copies share
  the program type; each has its own values (PVR values written into its copy) and its relative bindings resolve
  inside its own folder. Outside bindings go into one Special export of the floor with `ebox.py bind`, then
  delete and import. A Link target (an object, no property) is written as `path/` (`ebox.py bind` now writes a
  Reference without Property).
- **The command channel can time out in the middle of a long deploy** (the remote command ends with a timeout
  while the editor saved): the object may be half made (editor processes `tam32` left without windows). Make deploy scripts
  resumable at a step, kill stray `tam32`, delete the half object, go on.
- **Never edit a bash deploy script while it runs**: bash reads the file as it goes.
- Calendar and holiday exception from a file (`schedule.NSPCalendar` with hidden `DateCalendarEntry` /
  `DateRangeCalendarEntry` children, year 255 = any; a `SpecialEvent` child of the week schedule with a
  `CalendarReferencePeriod` and an OnOff TVP 0 at 00:00): **imported without error, not yet seen acting**.
- **Velocity PI that tracks the valve, with a release rule** (`examples/confroom/make_room.py`, proven runs 6-7).
  `u = u_final(previous cycle) + G*(e - e_prev) + G*e*dt/Ti`, clamped 0..100, where `u_final` is the command
  AFTER the interlock / guard / fault position / manual level, through a DELR: a held valve has nothing to wind up
  and the loop starts from what the valve really got. Release rule in the same expression as the manual level:
  `HV_Req = Man>=0 ? Man : (T_Bad ? FaultPos : (T_Good > H_SP + 0.3 ? 0 : PI))`, cooling mirrored below
  `C_SP - 0.3`: a valve steps closed at once without demand, never steps open (it integrates up from the 0). A
  release at the middle of the dead band let the cooling open below its set value (P kicks of 0.2 K measurement
  steps). After a held reading the P step is skipped for one cycle (`T_Good` jumps from the held to the live value).
  **This form was replaced (2026-12-28), do not copy it**: the output was its only memory, so a limit or the release rule that acted for ONE
  cycle overwrote the integral. One reading 10 K wrong left the heating valve at 100 % instead of 15 %, and in a room with a time constant of
  30 min or more the loop never settled (valve 0 to 100 % for good; all server tests had used a 300 s room, where it settles).
  **Now `u = G*e + I` with an integral of its own**, which follows the valve only for a named cause (manual, sensor fault, guard, the
  other valve open for more than 120 s). The release (600 s without demand), the opening rate (2 % per s) and the changeover wait (120 s) act on the valve and
  leave the integral alone. Ten hours on the server beside a plain PI law: 30 min room settled 0.00 K from it, the old form -1.64 .. +0.23 K; 300 s room after
  one reading 10 K wrong -0.28 .. +0.14 K, the old form -2.58 .. +0.42 K (`examples/confroom/twin/`). Price: a real changeover up to 120 s late (300 s room
  up to 5.7 K too warm, 30 min room 0.13 K). A shorter wait moves the price: with 30 s 1.3 K, but a reading 10 K too high for 45 to 120 s then opens the cooling
  valve (300 s room at worst 6.3 K too cold, 3.5 K with 120 s; offline). General: a rule may shut a valve, it must not empty the controller's integral; test a
  loop with a plant several times slower than the first model, for hours, beside the plain law.
- **Range checks and not-a-number**: every comparison with NaN is false, so `(A<lo)|(A>hi)` calls a NaN reading
  good. Write `!((A>=lo)&(A<=hi))`. Measured on a server (7.1.1,
  2026-12-30): `LN(-1)` is not-a-number and all four comparisons with it are false; the first form lets it pass, the
  second catches it. A clamp `A<0?0:(A>9?9:A)` and ABS pass it on, and a DELR memory it enters once stays not-a-number for good. `SQRT(-1)` is 0.
- **Division by zero gives the dividend**: `6/0` = 6, no error, no infinity (7.1.1, measured). The offline interpreters gave 0 until 2026-12-30.
  Guard every divisor in the program (`(B>0)?A/B:0`): in a PI written as expressions an integral time of 0 otherwise gives the fastest integral, not none (by reading).
  Not measured: MOD by zero, LN(0) (the offline interpreters assume -1e9), and an integral time of 0 inside a PIDA or PIDP block. A program whose START values divide by zero is refused by the editor ("Division by zero").
- **A program with `A=A` and `A<>A` crashes the Function Block editor at the save** (tried only as a pair) (`Tam32.exe`, c0000005) without a message; the program on the server stays empty,
  and the editor's Simulate said "compiles". So do not write the usual not-a-number test; use the range form above. `ebo.ps1` now reports a crashed editor.
- **An input reads 0 before its binding is live**: after a deploy the rooms read T = 0 degC for the first seconds
  (each room's own first-minute record: largest loop error 16 K). A range that admits 0 does not see it; what a
  binding to a source that has gone away reads was not measured. Ranges for linked inputs should exclude 0 where
  0 is not a real value, or a stale check is needed.
- **The same after an Enterprise Server restart, and worse**: with the service restarted (2026-12-10) every one
  of the 8 rooms drove its heating valve to 100 % in the first minute: T read 0 before the bindings were live, 0
  was inside the range 0..50, so the loop saw a 19 K error with a valid sensor. A deploy alone had only shown a
  1 % blip. Two things fixed it, proven by a second restart (2026-12-11: heating and cooling max 0.0 % in the
  first minute in all 8 rooms, `examples/confroom/results/startup-after-restart.txt`): ranges that exclude 0
  (T 5..50, RH 1..100, CO2 200..5000), and a **start hold**: an up-time counter in the program, valves 0 while it
  is below 20 s. Let the program record its own first minute (largest valve command, largest error, up-time):
  a test reads the record later, no sampling race with the restart. **Test a restart of the server, not only a
  deploy**, before calling a program with linked inputs done.
- **Server memory growth and a WorkStation that hangs at log-on** (2026-12-10, after two days of deploys, about
  ten delete + import rounds of 8 rooms, and test runs commanding points over MQTT): the Enterprise Server
  process grew from 1.4 to 2.2 GB in 25 minutes, and WorkStation's log-on stood at "Loading object information"
  for more than 6 minutes (normally seconds). Cause not found (not looked for). **Way out**: stop any test run,
  `Restart-Service 'Building Operation 7.1 Enterprise Server'` on the EBO machine (as administrator), wait about a minute,
  `ebo.sh logon`. Programs come back running with their operator values (set values, delay times, manual
  commands as last saved by the server); bindings and the MQTT harness are intact; timers, latches and
  integrators start from zero, so expect the start-up behaviour above. Check `(Get-Process | sort WS -desc |
  select -first 4)` before a long run when the server has been up for days of imports.
- **A long `ebo.sh sys` command does nothing and says nothing** (2026-12-11): one command of 53 000 characters
  (221 MQTT writes, the restore of 8 rooms) came back with empty output and wrote no value; 10 writes in one
  command work. Every floor test then started on the floor the test before had left, and six tests failed in a row
  for 2 h before anyone looked. Send in pieces (7000 characters worked), end each piece with a word the caller
  checks for (`'sent'`), raise when it is missing (`examples/confroom/benchlib.py` `set`). And look at the first
  test of a set when it ends, not at the set.
- **Alarm objects stay in state 3** (reset: cause gone, not acknowledged) until acknowledged; `AlarmState >= 1`
  then reads an old alarm as active. Active = 1 or 2, or read the program's own alarm condition.
- **An MQTT trace for tests** (`mosquitto_sub` on the EBO machine into a file, read back over the command channel): it lags its cause
  (a flag can arrive before the valve it moves: judge each effect with its own wait); a value can stand unchanged
  in it for 30 s to 2 min while the program counts (a delay timer read `49` for 123 s, then `183`): judge delays
  loosely by wall time, not by the traced timer; and the file grows (81 MB after 2 h, a whole-file read took 35 s
  and turned "3 s" samples into 35 s ones): read `Get-Content -Tail 20000` (8000 missed points that rarely
  change) and start a fresh file per test. Worked harness: `examples/confroom/benchlib.py`.
- **Room humidity in a plant model follows temperature**: moisture content as the RH it would give at 20 degC
  (`RH_20`, a lag of base + people / airflow), `RH = RH_20 * EXP(1.3393 - 17.62*T/(243.12+T))` (Magnus ratio,
  1.3393 = 17.62*20/263.12). A warming room keeps its dew point; with RH from people and airflow alone a
  condensation guard latches itself in a warming room.
- **WorkStation can be found logged off**: after hours without a click (seen once, after about four hours), and
  after every `Fb-Check` (it leaves WorkStation at the log-on page: log on again before the next `Ws-*`).
  `Ws-Open` / `Ws-Export` then fail with "You cannot call a method on a null-valued expression" at `Ws-TreeItem`: no
  tree. Take a screenshot before the first `Ws-*` call of a session, and `ebo.sh logon` when it shows the log-on
  page.
- **Screenshots of a page with blinking lamps**: an unacknowledged alarm lamp (`alarm_state`) is grey in its off
  phase, so one shot can show "ALARM" in the header and no lamp lit. Take three shots in a row and pick one;
  compare a lamp pixel between them to tell.
- **Pictures for a README**: stage the states first over the test lane (one room with a forced mode, both valves
  in manual, a broken sensor gives forced / interlock / rogue / ALARM / manual at once), wait a minute, `Ws-Open`
  the graphic, `ebo.sh shot`, crop to the page with PIL (1600 x 1200 screen: the page starts at about x 268,
  y 293), write the values back and read them back.
- **Test stages that failed while the program was right** (floor tests, each cost a run): (1) a plant model
  without limits: 60 people and no airflow gave CO2 93 000 ppm within minutes, past the sensor range, so the
  program did the right thing for a sensor fault and the test waited for something else. Stage a fault so that
  the other inputs stay plausible (one person: 3000 ppm). (2) A room model's state outlives the test: the next
  run started with the last run's CO2 (lag 300 s). Wait for the start condition in the test, do not assume
  `base()` gives it. (3) A wait shorter than a hold time the program has on purpose (15 min run-on against a
  10 min wait; an alarm inhibit of 300 s after a fan start against 120 s). List the program's own timers next to
  every wait when writing a test. When a wait is running out, read the live values at once: the cause was
  visible in one read each time.
- **Deleting an object drops every binding that pointed into it, and importing it again does not bring them
  back** (2026-12-11): the floor program was exported (Special), one public signal renamed in the export file,
  the program deleted and imported. Its own input bindings and operator values came back with the file; the
  plan page then showed `--` for every value of that program, while its values from the rooms stayed live. So
  after delete + import of a program: bind again everything that READS it (other programs' inputs, graphics,
  the AHU's inputs), from the same list the first deploy used. `examples/confroom/deploy_add.sh` does this now.
  **Do not rename a public signal by editing the export**: the export holds the program text gzipped (and
  base64) apart from the readable "Public Signals" list. Renaming only in the list leaves the block in the
  program under its old name and the new signal fed by nothing: it reads 0 for ever, with no error anywhere
  (seen: `Reset_Hold` 0 while the block behind it, still under its old name, was 1; the test caught it, not the
  import). Rename in the generator and `Fb-Load` the program, carrying operator values over with
  `keep_values.py`; `deploy_add.sh` with no room names does exactly that. A program already spoiled this way
  does not take a load: the editor imports and compiles, then Save ends in "Save Error / Parameter pathEnd cannot
  be null." Export its values first, delete it, load into a new object (`FRESH=1 deploy_add.sh`). That failed
  save also restarted the Enterprise Server service; WorkStation then sat at "Trying to connect to: Server 1",
  `ebo.sh logon` still reported "already logged on" and every export failed with "export file not written".
  Stop the WorkStation process and `ebo.sh logon` again. `ebox.py unpack` + `gunzip` shows the
  program text inside an export.
- **The Graphics Editor's first start of a session can take more than a minute** (splash on screen, no window
  yet): `Gfx-Load` waits 60 s and then says "Graphics Editor did not open". Look at the screen, let it finish
  starting, close it and call `Gfx-Load` again.

## Apartment block on the bench: clock, MQTT trace limits, test timing (2026-12-12)

Worked example: `examples/apartments` (site clock with a time warp, substation, one apartment unit, harness
`make_iot.py` + `benchlib.py`).
- **Compiler (7.1) accepts**: `INT(expr)` on an expression, `%` on reals, `s?-40:...`, `!=` on reals, negative
  literals after `?`, `:`, `(`; a program of 392 blocks (Apt) and one of 331 (Sub) compiled at the first try.
- **An SHR shows its sample one cycle later; a DELR delays exactly one cycle** (experiments on the server
  2026-12-12): a counter through a DELR outside its loop differs by 1 whatever the block order; a chain
  SHR -> DELR -> SHR taking every cycle differs by 2 (the SHR adds a cycle); a "new period" pulse made as
  `counter != DELR(SHR(counter, pulse))` stayed true for 2..3 cycles, so a period mean was taken again just after
  its reset and stored -1 (a 24 h and a 7-day mean never filled; offline, with an immediate SHR, all was well).
  Compare a period counter with a DELR (backup flag for restarts), never with an SHR; read an SHR log value at least
  one cycle after its take. `examples/apartments/autsim.py` models this since then, the interpreters
  of `heatpump` (used by confroom, ahu01, dh-ex2 and the loop scripts of apartments) and `firematrix` only since 2027-01-01. In between they hid that a loop
  behind a hold block starts on the value held from BEFORE a sensor fault and gets the true one a cycle later as a step (found on a server). `EBO_SHR_DELAY=0` gives the old behaviour.
  A test that compares "after the wrong reading" must count from one cycle later too, or the reading's own effect hides the fault.
- **The PIDA rule above holds**: a DHW supply PIDA with TSg = the final command through a DELR swung between 0 and
  100 % every cycle (the supply crept to 45 degC for a 58 set value). `aut.py` `check()` now refuses a PIDA / PIDP
  whose TSg does not come from its own output.
- **The clock blocks give UTC**: HOUR showed 05:53 while Windows showed 07:53 (EET, winter); DATE, MONTH and
  WDAY are UTC too. WDAY numbers Monday as 1. There is no YEAR block. Local time is the program's job: an offset
  in hours, the EU summer time rule from DATE / MONTH / WDAY / minute (from the last Sunday of March 01:00 UTC to
  the last Sunday of October 01:00 UTC: `(D - W%7 >= 25) & ((W%7 > 0) | (min >= 60))` = past that Sunday's
  01:00), the local date rolled on when the local day is ahead of UTC, and a year counter (set by the operator,
  +1 at New Year) for 29 February. Worked: `examples/apartments` `make_substation.py` `site()`.
- **One MQTT client sends only about 88 points per round** (Data Groups below it together). Past that it queues:
  (1) in a group of 120 with PublishAllOnCOV the points that never change arrived only up to about the 88th;
  (2) all event groups of a 360-point trace on one client: a point that changes every cycle arrived every ~100 s
  real (a test read a sensor age 80 simulated minutes old); (3) several PublishAllOnCOV snapshot groups on one
  client replayed values ~30 min old (the traced clock ran backwards). A group that is not event driven sends a
  changed point only in its own round (a flag and the OR of it looked 67 simulated minutes apart at warp 60).
  First layout, which still loses messages (below): the trace in chunks of at most 60 points, each chunk on ITS OWN MQTT client (4 clients per IoT
  Interface) with two groups: events (EventDriven, TransferRate 10 s: a change arrives in ~9 s end to end) and a
  snapshot (PublishAllOnCOV, 60 s, the always-changing simulated clock in it, topic `Prefix` `snap/`); the reader
  takes a snapshot value only for a point with no event value. The commands (subscription) on a client of their
  own. A fresh trace holds every point only after ~60 s: keep the subscriber running between test runs.
  Its fault (server log, 2026-12-30): once a minute both groups of a client go out together, 60 + 61 messages, about 100 fit, 21 are dropped: 126 a minute over six clients. **Count ALL groups of a client together:
  at most 60 points per client**, one group, fixed interval (section "Heat pump plant on the bench").
- **Writes over MQTT get lost now and then** (1 of a burst of 116): write, read back, send the missing ones again
  after 30 s. **A read of the trace can come back short or odd** (empty, or one value from long ago): read again
  before believing a missing point or a clock that runs backwards.
  Cause of the odd value, found 2026-12-31: the answer of an earlier call, next point.
- **An EBO machine driven through its hypervisor's agent: a call can return the output of an EARLIER call**, exit code 0, no error. Measured 2026-12-31 with a number in every call:
  7 of 250 calls; over these and about 6 h of tests after them 83 foreign answers, 50 of them with a number, every one the own answer of a call that had been refused before, none twice. So the refused call DID run, only its answer was
  lost, and it came later to somebody else. On a second machine the hypervisor's own tool reported it in its log: a result of another process id, left in the agent's buffer, was skipped. By inference: the agent keeps answers nobody fetched (a call killed or timed out)
  by process id, and Windows gives the ids out again. What to do: print a fresh number first in every command, take an answer only when it begins with that number, ask again only what may run twice, and never repeat a command blindly.
  Give traces a time of their own, so that an old answer cannot pass as the present one. `scripts/ebo.sh` run on the EBO machine itself starts PowerShell directly and does not use this path. Statements in this file that rest on a
  single call were read before this was known and were not gone through again.
- **A binding between two programs on one server carries the value in every cycle, whatever its `TransferRate`** (measured 2026-12-31, Enterprise Server 7.1.1, both programs in the same 1 s task: 1, 3, 10 and 30 alike, 682 cycles, all
  19 pulses of 3 s arrived). `TransferRate` 10 in an export is a setting, not the interval at which the value comes. Not measured: bindings between servers, other task cycles, hardware points.
- **The driver can answer empty for a step that worked** (Fb-Check once, Fb-Load once): judge by a positive word
  (`compiles`) or by reading the result back, never by the absence of an error.
- **Timing a delay on a live bench**: change the warp BEFORE the stimulus (a warp write at warp 60 takes ~10 s
  real = 10 simulated minutes); a flag and the timer beside it come from different trace rounds, so allow one
  observation on the early side too; a "held 60 min" measured from when the flag was SEEN is short by up to one
  observation; a flat-line (stuck value) test starts from a clear step, because noise of +-0.1 K inside a band of
  0.05 K can leave the reference several reports back.
- **Time a stimulus from the write, not from its read-back**: the read-back over the trace comes 10..20 s real
  later, minutes of simulated time at warp 60 in which the effect already runs (a 60 min alarm seen after 56.7 min,
  a 100 min hold that ran 127 min and tripped a 2 h delay, a clock jump that was past its event when the test
  slowed down). Take the simulated time just before the write as the start; lower the warp before a clock jump
  too; judge a counter by its rate over measured simulated time (`examples/apartments` `test.py`, `near`).

## Fire matrix on the bench: graphics without the editor, reserved names, big imports (2026-12-16)

Worked example: `examples/firematrix` (68 programs, 1679 bindings, 5 graphic types, one import).

- **A public signal named `Path` is refused on save** ("Property name 'Path' is not valid. Choose another name for
  your property.", Fb-Load save error). `Fb-Check` passes it. Avoid object property names as signal names.
- `Fb-Check` accepts `INT(expression)`, `%` on reals, `**`, `SQRT`, `PVI`, the clock blocks and 8-input
  expressions (nine programs up to 267 blocks compiled).
- **The Graphics Editor is the weak link for many pages.** After the first page of a WorkStation session the editor
  came up blank (title only "Graphics Editor", no document) for every further page, also after killing it and after
  a server restart; its first start took 60 to 160 s. `Gfx-Load` now waits 200 s, retries a blank editor once and
  stops the editor process after saving, but the reliable way is to not use the editor at all:
- **Graphics straight into an import file.** A graphic's drawing is the `FILE` parameter of its type in the
  `Types` part: `<InitValue DataType="6" Null="0"><FileContents Size="N">` base64 of the gzipped TGML, `Size` =
  length of the base64 text. A graphic made empty with `Ws-New ... 'Graphic'` has a type WITHOUT that parameter:
  copy a filled graphic type (one page loaded the normal way), give it the empty type's name, put the drawing in.
  Its binding points must be declared in the type as the editor would: values in `PropertyTab Bindings` /
  `PropertyGroup Bindings` as `PropertyReference` (`Type system.pt.Simple`, `Unit 0x10001`, `Scope Sys`, `Copy 1`,
  `Nullable 1`, `ParameterFlags 12`, `<InitReference/>`), links (`<Link Name=...>`) in `PropertyTab Links` as
  `ObjectReference` (`Type system.Object`, no Unit). Undeclared points are dropped on import ("Discarding property
  ... not defined in owning object"), a link declared as a value is ignored ("was an object reference type ...").
  `scripts/ebox.py gfx` (`fill_graphics()`, used by `examples/firematrix/clone.py`); unpack of the result gives
  the .tgml back byte for byte. Every page reloads with each deploy, no editor.
- **Give a filled page a NEW type name** (2026-12-18). The first look at the fire matrix pages on the server: every
  page drawn, every value "--", every lamp grey, while the editor-loaded pop-up next to them was live. The export
  was in order (104 of 104 points declared and bound). The empty type of a `Ws-New` graphic stays on the server
  after its object is deleted, and the filled drawing imported under that same type name never shows a live value
  in WorkStation. The same export under a fresh type name was live at once, Links and all. A delete and re-import
  under the old name stayed dead. `fill_graphics()` now gives each filled page a type name derived from its drawing.
  Look at one page live before calling a set of pages done; an offline preview cannot show this.
- **No Graphics Editor at all** (2026-12-19, heat pump plant). The editor came up blank even for the FIRST graphic
  of a session (twice). `scripts/graphic_type.xml` is a filled graphic type as WorkStation writes it, with the
  drawing and binding points removed; `fill_graphics()` copies it when the file holds no filled type. The heat pump
  plant's two pages and its pop-up (copied to 4 unit folders) went in this way: drawn and live at the first look.
- **`%` computes in 16-bit signed integers, and an XPI output saturates at 32767** (probe on the server, PVR A
  into XPRs): A = 100973 gave `A%100000` = -30099 and `A%10` = -9; A = 65535 gave `A%10` = -1; `XPI {A}` read
  32767 for both; `INT(A)` = 100973 and `A-INT(A/100000)*100000` = 973 were right. The compiler accepts `%` on
  reals, but the value is wrong past 32767: the fire matrix's delay test `A%100000>=d` (A = kind x 100000 +
  seconds) was false for ever, so no matrix cell ever acted live while the offline interpreter passed. Write a
  remainder as `x-INT(x/n)*n` (`examples/firematrix/firelib.py` `no_mod()` does it for every expression), and
  keep an XPI to small codes; counts, times and packed words go in XPR.
- **An integer wired into a real block arrives as raw bits, not converted** (probe on the server): an XPI
  latch `A=1?1:(B>0?B:0)` with B through a DELR read `K_Prev` = 1.4e-45 (the bits of integer 1 as a float);
  `B>0` still held, but the XPI made 0 of it, so every row latch of the fire matrix fell back as soon as its line
  went normal, while the offline interpreter (no types) latched. Expression inputs convert; plain blocks (DELR,
  SHR, ...) do not. Every real loop XPR -> DELR (all timers) works, so an expression that feeds a one-cycle delay
  or a sample is made an XPR (small codes are exact in a real) and keeps its DELR / SHR
  (`examples/firematrix/firelib.py` `retype()`); DELI / SHI were not proven on the server.
- **The share copy served an OLD file of the same name and size**: `sput` copied through the file share under the
  file's own name and checked only the size; the server machine kept reading a cached earlier file of that name, and a fix
  that changes `XPI` to `XPR` does not change the size. Three fire matrix programs of a first deploy stayed through
  four redeploys. `sput` now copies through a name used once and checks SHA-256; the fire matrix deploy compares
  SHA-256 of every file on both sides (`examples/firematrix/deploy.sh` step 1). Check a copy by its hash. `aut.py` `check()` refuses an integer output on a real input of a non-expression block and the
  other way round.
- **`Ws-Import` of a big file**: the import runs inside the click on Import; the Close button is there (disabled)
  the whole time and invoking it early fails with "Unrecognized error". The driver now waits for the
  "Finished Importing" text, keeps the warning list as `<file>.warnings.txt` (Copy to clipboard), then closes.
  Read the warnings: a clean import says "Finished Importing!" without "with warnings".
- The file share used by `sput` / `sget` failed for a whole working session; the slow copy over the command channel works but takes
  minutes for a 1.7 MB file.
- MQTT trace read over the command channel: one poll costs about 5 to 10 s and the trace lags its cause; a 5 s wait
  for a command echo sees nothing. Live tests count from the write time when the echo is late, judge times with
  -10 / +30 s, and a write meant "3 s into a movement" is made before the movement instead.
- Later live runs (2026-12-18, the whole T set) moved the window to -10 / +75 s and showed what the trace keeps:
  - A state shorter than a publish round is dropped (restart steps of 2 s, a 10 s `Reset_Refused`): judge from
    states that last (row, damper state, feedback) or from the point's whole history in the trace
    (`benchlib.Live.history`: events and snapshots, repeats dropped, no times).
  - A delay counts from the poll that first shows the stimulus's echo in the same trace, not from the write
    (`test.py T.delay`): both lags fall out. It needs the stimulus in the trace in time: ST1 counted from the
    fan's run feedback; T3's write showed no echo before the alarm and was counted from the write.
  - Clients publish out of phase. One signal of all copies (16 dampers' limit switches) goes on ONE client, or a
    comparison across copies sees a stale copy (T7 "one damper away at most" read two). `make_iot.py` groups points
    by signal with the copy name masked, a group never split over two clients.
  - A poll of a 40 000-line trace over the command channel takes tens of seconds: a 150 s run gave 2 rows, so a
    settle time from polled rows is meaningless; take a delay with `T.delay` and an extreme from the history.
  - A point the offline recording never read (a fan feedback the model only uses inside) is not in the trace set:
    list it in `make_iot.py` `live_extra`.

## Heat pump plant on the bench: one row = one publish round, plant level traps (2026-12-23)

Worked example: `examples/heatpump` (`make_iot.py`, `benchlib.py`, `test.py`). Two rounds of live tests failed on
their own trace before any program was at fault; the layout below replaced it.

- **Event driven plus PublishAllOnCOV on values that move every cycle floods the client.** The groups asked for
  about 25 messages a second per MQTT client; a client gets about 9 out. It queues the rest and sends it later: values
  up to an hour old arrived as new ones, mixed with current ones, and the traced plant clock ran backwards. A test on such
  a trace fails at random, and it can pass at random too.
- **The layout that gives one consistent row** (at most 60 points per client; the heat pump used 40, a day of trace): ONE Data Group per MQTT client, NOT event
  driven, Enable interval, Interval 10 s, `PublishAllOnCOV` 1, the plant clock in every group (it always moves, so every
  round is published whole), `ValueFormat` `@(Value)|@(TimeNowUnix)`. Every message of a round carries the same stamp, at
  most 2 s late, rounds 10 s apart. Over hours a few rounds still arrive incomplete or replayed (0 to 9 per test here). The reader builds a row only from a complete
  round and counts incomplete rounds and rounds that run backwards; a test with either count above 0 says so in its log.
- **Rows get lost between the server and a subscriber on the same machine; seen, cause open** (2026-12-25, 17 h, 16 tests). 5624 rows arrived and about 7 were lost, in five
  gaps; the reader counted 8 incomplete and 7 replayed rounds. One loss hit the very row a 20 s window was judged on, so the test could not decide. The
  counters are not enough: one gap (250 plant seconds instead of 100) stood in a test with both counts at 0. Check the spacing of the plant
  time in the trace after every test. A test whose deciding row is missing is invalid, a pass as much as a fail: let the test program decide that, from the publish
  stamps (a jump of more than 1.5 rounds between two rows, at a judged event), and prove the rule by dropping a row on purpose. The program's own timers settle the rest: a run or off
  timer that grows by exactly the length of the gap proves that nothing switched inside it.
  A second run (2026-12-26, 18 h, 16 tests) lost 29 of 5857 rows in 24 gaps, none at a judged event. Slow storage under the server does not settle it: the same latency
  was there with and without lost rows. A soak without tests (2026-12-27) lost 0 of 2175 rounds in 6 h with the flooding client of the next item off and 2 of 2162 in 6 h with it on: too few to
  blame the client, but far fewer than the 1.6 an hour of the run with tests. Cause still open.
- **One MQTT client that is asked for more than it can send loads the whole server** (seen 2026-12-27): each dropped message ("Buffer full, dropping new message") makes the server write an event
  and an alarm. The broker was running and took messages all the time; the cause was event driven groups with `PublishAllOnCOV` on values that move every cycle (the trace harness of `confroom`, left
  running): about 140 messages a second went out, 1300 were dropped. That made about 850 event and 1400 alarm records a second: 12 000 small writes and 11 MB a second without end, `event.db` 3.4 GB
  and `alarm.db` 1.9 GB (`<ProgramData>/Schneider Electric EcoStruxure/Building Operation 7.1/Enterprise Server/db/Historical`), an event log that reaches back less than two hours. The server's `db/logs/trace.log`
  names the client with a count about every five minutes. Look there before you judge timing on a shared server. The two files are SQLite and open read-only (`mode=ro`) with the server running: count the newest records by `Source`.
  Switching the client off (`Enabled` = No, tab Connection) stops it at once and keeps its objects: 1295 to 2 event records a second (over 6 h, 2026-12-27), 11 to 0.01 MB/s (over a minute). To compare, read `max(SEQNO)` twice:
  the file sizes do not change, the event log keeps its newest five million records.
  Repaired in `confroom` on 2026-12-30: every group as a whole each 10 s, not on change, AND at most 60 points per client. The interval alone was not enough: 161 points on
  one client let about 105 through per round and dropped the rest, always the same points, about 1750 messages every five minutes; five tests failed on values that never came. On three clients all 161 points
  arrived in every round and nothing was dropped in 44 min; 295 points on five clients: nothing in 11 min.
- **Prove a trace before the first test**: count the messages per point over at least 11 minutes and compare the number of points with the list that was asked for. The server writes its line about dropped
  messages only about every five minutes, so a look of one minute shows nothing. Stop the old subscriber first: two subscribers that write one file cut into each other's lines.
- **A quick look at the broker can end a recording**: `mqtt` of the driver used to stop every `mosquitto_sub` on the machine when it was done, a trace running beside it included (it cost one night of
  data, 2026-12-27). It now stops only its own.
- **End a judged trace on the row, not on the clock**: a trace asked to end 30 s before midnight ended one row after it, and a judge that wanted exactly
  eight clock hours failed on a ninth of 0.6 kWh. Drop an hour that is not complete, and test the judge with a trace that runs over.
- **"Cannot edit the program because the Function Block Editor has lost connection with the server"** stopped one load (seen once, cause open): the server process had
  not restarted and logged nothing. Close the editor and WorkStation, log on again, repeat the step.
- Put every signal that one check compares (condition, flag, its timer) in ONE group (at most 60 points per client); other signals
  for the record go in further groups on further clients. Two groups are never compared at an edge.
- **An interval of 5 s or 2 s published nothing at all**, without an error; 10 s worked.
- **A condition can live shorter than one sample.** At warp 10 a row comes every 100 plant seconds. A tank sensor fell
  through the start limit, the unit started and warmed the sensor again, all between two rows: the test saw a start
  without its condition. Take the crossing from the straight line through the last two rows before the event, and the
  moment of the event from the program's own timer (`Run_T`, `Off_T`), not from the row that shows it.
- **Read only what is new**: the reader keeps a byte offset per trace file and fetches the rest compressed. The file is open in
  the subscriber: open it with `FileShare` ReadWrite. Reading the tail each time cost 5 to 10 s and lost rows.
- **Start the subscriber through WMI** (`Win32_Process` `Create`). `Start-Process` with redirected output keeps the command
  channel open until its time-out. `mosquitto_sub` on Windows does not know `%U` in its output format.
- **Many commands: one `mosquitto_pub -l` reading a file of lines** (one JSON command per line), not a process per value:
  60 values in 5.5 s, before that minutes. Batches of at most 40, then read back and send the missing ones again.
- **A bench carries state from test to test.** Offline tests on a fresh bench passed while the server kept wear counters,
  day totals, violation counts and degree-minutes of the test before. Judge counters as differences, force a day change
  in the settle step, write every operator value back to its deployed value, and run the offline dry run of the
  live path on ONE shared bench too: it then finds these faults in seconds.
- **A controlled copy and its baseline must start equal, and the test must check it.** A settle step loaded a hot tank into both
  copies, the test's start values went only to the controlled one: the baseline ran 3 h 46 min on free heat and won the cost comparison
  by 0.18 EUR. Offline the same slip gave the baseline a tank 5 to 9 K warmer and nobody saw it. Write start values to every copy
  and compare the first row of both.
- **Degree-minutes need a floor.** The deficit integral for the peak stages was free to fall: after a night at -20 degC
  it stood at -1838 K min with the last stage due at -600, so all stages stayed called for long after the deficit was gone and used up
  the hour's energy budget. Floor it one step below the last stage's threshold (anti-windup, like any integrator).
  This was the one program fault in the live failures; an offline test on a fresh bench could not show it.
- **`Ws-Import` right after a start of WorkStation can lose the first typed characters** of the file name ("Path does not
  exist"). The text of that box cannot be read back; `Ws-Import` now sees the message by its window title and types the name again,
  up to 3 times.
- **Debug a plant from an hourly table first** (energy, unit hours, mode per hour, main against baseline), minute traces after.
  A mode that raises a set value also raises every other rule that reads it. List those rules before adding a mode.
- **Two electric loads under one hourly energy limit: share the hour by turns.** A guard that only blocks new starts lets the load
  that runs (an immersion heater) keep the budget and holds the space heating stage out for the hour. "Yield while the tap is warm
  enough" settles at that very limit and yields nothing. What works: a fixed order inside the clock hour, the smaller need
  first and for a time that grows with its deficit, then the other to the end of the hour; only while the guard has really
  held something back. It divides a shortage: when the hour holds less than both need, no order of turns keeps a comfort
  limit robustly. Make the heat balance (kW wanted against kW allowed) before tuning the rule.
- **One start state proves one start state.** A test passed offline at 23 of 30 min and failed on the server at 48. The same day from 125 start
  states (tank temperatures, time of the front) took seconds and showed 11 failures. Sweep the start states, not only the
  sample phase, before calling a limit held; a parameter that wins on one set of states must win on a second set too.
- **A substitute for a sensor must reach EVERY rule that reads it.** Three of four tank sensors had one; the top sensor, read raw in seven
  rules, had none. Open circuit (150 degC) looked like a full tank: the peak heat was cut for good, the take-over of a lost unit included, and
  the supply fell 9 K short at -10 degC. Make the substitute once, under a name, and let no rule below it read the raw input. Test
  it at the worst moment (a unit lost), not at a mild one.
- **Make every sensor bad in turn, by a loop, and judge the plant.** Not a number, 0, far out of range and one lost binding, on every sensor input of every
  program, with all units and with one lost: 214 cases in 15 s on the interpreter, 45 of them failed on programs that passed all their tests
  (`sensors.py`). Not a number stays in a PI loop, a degree-minute sum and every meter sum after the sensor is good again: check the input before any
  memory sees it. Compare with the same run on good sensors: a limit the healthy plant does not hold either says nothing.
- **A substitute must be tried in other weather, with a second fault and over a restart.** The loop above passed at -10 degC, and an independent read still found:
  a valve that stayed shut on its held value after a restart (room 12 degC), a boiler that heated the top layer to 92 degC because the
  substitute came from a layer below, a degree-minute sum that ran down all summer, a power meter whose "last good value" was 0 from before the load came on.
  A held value is no substitute for a control loop: work it back from another signal (valve position, command x rated power). Do not close
  the loop through that signal with a high gain: a supply worked back from the valve it drives made the valve jump 30 % every second while the room stayed
  at 21 degC; steer to the position the relation gives, and judge the valve travel in the test. A latch
  set in the first cycle, while the inputs still read 0, stays set: block sets for 30 s after a start.
- **Keep both sums of a ratio, or neither.** With one of four readings bad, COP went from 3.7 to 26 or 0.5 and stayed wrong for the year.
- **An input reads 0 until its binding has delivered, and when the binding is gone.** Where 0 is no real value (a tank), let the range start above it.
  Where it is one (outdoor, brine), bind a status that is 1 = good, so that a lost source reads "bad". One lost value binding beside a live status
  stays invisible there.
- **Two rules that share a budget and see each other late make contactors chatter.** A power meter shows a new load two or three cycles late: an immersion heater and
  a boiler stage started into the same room, the guard threw one out, 25 heater starts in an evening, six of them for half a minute. Now each
  waits a minute after the other has changed, a turn is given up only when the other side can use it at once, and the band of the switch-over
  is wide enough: 11 starts, and the comfort limit held from every start state where it had failed from one in ten to one in three. Count the
  starts in the test, or nobody sees it.
- **A condition that lives for a second cannot be judged from a 10 s trace: let the program keep it.** At each call of the lag unit the program stores the two
  deviations and the run time it called on, and counts the calls. A widened limit in the judge had passed 4 of 7 calls that the trace did not show.
- **Shed with a band.** Start and shed on the same forecast throws a stage out two minutes after it was let in, and its minimum pause
  then keeps it out. Shed only above limit + a band, smaller than what one shed step saves in the time left.
- **A pre-heat needs a real reserve.** "Top sensor above the curve" was true with three cold layers below it; the hot water pre-heat then
  took both units in the coldest hour. Block it while space heating asks for more heat.
- **Look beyond the end of the trace.** A 4 h test passed with the fault still running at its last row; at 8 h the worst stretch was
  twice the limit. Follow every judged condition until it is over; one still open at the end is a fail, not a length.
- **An allowance for the write is not an allowance for a duration.** A command needs seconds to arrive, times the warp. A time between
  two events inside the trace has no such delay: judge it as a range between rows, or from the program's timer, and call a
  window narrower than one row "not resolved", or run the event at warp 1.
- **A simulated plant clock is a program of its own**: dt = `TCYC` x warp, seconds since a sync command, hour, weekday and
  day of the year from it with `INT`. Every timer, ramp and integral takes dt; no program reads HOUR or WDAY. Timers
  resolve to one dt (at warp 60: 60 s, too coarse for a 30 s proof). `PIDA` integrates over wall time: under a warped
  clock write the PI in expressions, velocity form, from its final command. A time stamp later than the clock (from before a
  sync) must not count.
- `COS`, `SIN`, `LN`, `EXP`, `ABS`, `INT` inside larger expressions and negative `PVR` parameters compile. A state with very
  small steps (a borehole, 1e-6 K per cycle) is kept scaled (mK below a reference), as 32-bit reals would lose the step.
- Ranking N values costs about 4 N blocks (48 prices: 285 blocks). Above about 100 values send the ranks in from outside.
- **A digital value reaches a graphic's script as `true` / `false`.** `parseFloat` makes not-a-number of it: neither button of an On / Off pair
  was lit, and a toggle would write 1 for ever. `tgml.py` `button()` now keeps such a value as 1 / 0 (buttons on numbers were right all
  along). An offline preview that feeds numbers cannot show this: click each kind of button once on the server. Checked on
  2027-01-02: the pages of `firematrix` and the pop-up of `confroom` are drawn again and were clicked on the server, on and off; `fan-sequence` and `spot-price` have no button on
  a digital value. A page with a button on a digital value that was drawn with a `tgml.py` of before 2026-12-24 has to be drawn again.
- **Replace graphics without touching the programs**: cut the graphic objects (with their types and relative references) out of the last bound
  import file, give a changed drawing a new type name, `Ws-Delete` the graphic, `Ws-Import` the small file into its folder. Import the
  pages that link to it again afterwards, in one file. One pop-up file fits every unit folder, as its references are relative.
- **The Enterprise Server service can die in a long run; seen, cause open** (2026-12). Five times in 16 days on one test server, each time event 7031
  ("terminated unexpectedly") and a restart by itself within seconds, the last one 16 h after the machine's start, in the middle of a day test. One of the five came 11 s
  after a Windows low-memory event that named the server process with 10 GB; the others had no such event. Read later, the process grew by about 3 MB/s from
  1.7 to 1.9 GB and fell back to 0.6 GB within a minute: a saw-tooth, so one reading says little. The product's own crash collector wrote no dump: "Could not
  find file ... licenseresult.txt" in `S2ConnectAgent\Logs\SE.SBO.S2ConnectESCrashAgentLog.txt`; that log is still the quickest list of past crashes.
  The programs come back by themselves with a plant clock at 0 and their operator values kept, so a test runs on and judges two half days as one. Compare the
  start time of the process (`Get-Process SE.SBO.EnterpriseServer`) before and after each test and repeat the test when it differs.
