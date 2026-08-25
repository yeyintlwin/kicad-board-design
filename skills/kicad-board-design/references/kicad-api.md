# The KiCad 10 Python API, as this project found it

Everything here was re-checked against KiCad 10.0.3 on Windows, running the
bundled interpreter at `<KiCad>/bin/python.exe` against
`examples/base-station/base-station.kicad_pcb` (board format `20260206`, 61
footprints, 797 tracks and vias). Nothing was saved during the checks.
`pcbnew.GetBuildVersion()` returns `10.0.3`.

Two facts about the API frame the whole method:

- **Only the interpreter inside KiCad carries `pcbnew`.** A system Python fails
  with an `ImportError` several frames deep, so say so in one line instead.
  `lib/design.py:require_pcbnew_python()` is that line, and it is worth
  knowing that as written it can never fire: `design.py` imports `pcbnew` at
  module scope (line 35), so the `ImportError` arrives before the guard runs.
  The check belongs in the script, not in the library the script imports.
- **The bindings are a thin SWIG wrapper over C++ objects that KiCad's own GUI
  owns.** Almost every trap below is that wrapper leaking: wrappers rebuilt on
  every call, C++ assertions that end the process instead of raising, and
  pointers that stop being downcast once the board has been edited.

A companion file, `pcbnew-python-traps.md`, holds the same ground as a numbered
trap list with the raw probe transcripts. This file is the one to read first: it
is organised by what you are trying to do.

**The commit hashes in this file name a history this repository does not carry.**
This method and its boards were extracted from the project they were built in,
and that project's git history did not come with them; the hashes are here as
provenance for where each measurement came from, not as something to look up.

Every line number below was checked against commit `4d0765a`. The scripts are
still moving, `route_board.py` fastest of all, so if a number does not land,
search for the function name in the same breath — the function names are stable
and the line numbers are not.

---

## What the API does not give you

Three absences shaped this project more than any trap.

| Missing | Checked by | Consequence |
|---|---|---|
| `NETLIST`, `BOARD_NETLIST_UPDATER` | `hasattr(pcbnew, …)` — both `False` | "Update PCB from Schematic" cannot be driven headlessly. `import_netlist.py` is the 510-line stand-in. |
| An autorouter in `kicad-cli` | `route_board.py:6` | Routing has to be written from scratch. `route_board.py` is grid A* over both copper layers. |
| Specctra DSN export | `route_board.py:7` | There is nothing to hand FreeRouting either, so there is no escape hatch. |

What you *do* get outside `pcbnew` is `kicad-cli`, and it carries the jobs
`pcbnew` will not do: `sch export netlist`, `sch erc`, and `pcb drc`. Both
`import_netlist.py:export_netlist()` and `check_netlist.py:export_netlist()`
shell out to it, and `verify.sh` is nothing but two `kicad-cli` calls.

Note that `kicad-cli pcb drc --refill-zones --save-board` **writes the board**.
The last stage of this pipeline is not read-only.

---

## Trap 1: object identity does not survive a second enumeration

This is the one that costs the most, because nothing about it looks wrong.

`pcbnew` builds a fresh Python wrapper on every call. Two consecutive
`board.GetTracks()` calls hand back different Python objects over the same C++
copper.

```
tracks 797
id equal      : False
is            : False
hash          : TypeError unhashable type: 'PCB_TRACK'
== same slot  : True
== diff slot  : False
.this equal   : True
in list       : True
```

Read that table carefully, because the parts that work are as important as the
parts that do not:

- `id()` and `is` are **meaningless across two reads**. Anything that remembers
  copper by `id()` between two `GetTracks()` calls silently forgets it.
  `design.py` records that this "bit three times in one afternoon".
- Wrappers are **unhashable**. You cannot put board items in a `set` or use them
  as `dict` keys. There is no workaround; the `TypeError` is immediate.
- `==` **does** work, and does compare the underlying C++ pointer, so `item in
  list` is a valid test. It is a linear scan, and it is only valid while the C++
  objects are alive.

**What to do instead.** Recognise copper by geometry. That is what
`design.track_key()` exists for, and a geometry key has the second virtue of
surviving a save and reload:

```python
def track_key(track):
    if track.GetClass() == "PCB_VIA":
        position = track.GetPosition()
        return ("via", track.GetNetCode(), int(position.x), int(position.y))
    return ("track", track.GetNetCode(), track.GetLayer(),
            int(track.GetStart().x), int(track.GetStart().y),
            int(track.GetEnd().x), int(track.GetEnd().y))
```

`id()` is safe in exactly one situation: among wrappers you captured **once**
into your own containers and are still holding. `merge_bridges.py:top_chain()`
relies on that deliberately — `collect()` stores the wrapper objects in its own
dicts, so the same Python objects come back out and `id(t) not in chain_ids` is
a true test. The comment at `merge_bridges.py:98` states the rule at the point
it bites.

---

## Trap 2: removing an item, then enumerating again, poisons the bindings

Five separate scripts in this repository are shaped around this one defect.

**What is safe and what is not**, both reproduced on the routed board of
2026-08-12, which is where every track count below comes from:

```
enumerate, remove one, repeat:
  round 1 -> ('PADS', 796)
  round 2 -> BROKEN AttributeError 'SwigPyObject' object has no attribute 'Pads'
  swig/python detected a memory leak of type 'PCB_TRACK *', no destructor found.

one snapshot of 797, then 200 removals, then five reads:
  read 1 -> ('PADS', 597)
  read 2 -> ('PADS', 597)   … all five fine
```

So the rule is not "do not remove". It is:

> **Take one snapshot, do every removal from that snapshot, then stop
> enumerating.**

Two hundred removals from a single list did no harm. Two rounds of
enumerate-then-remove broke the bindings on the second round.

**What it looks like when it goes wrong.** Never a crash at the removal. A crash
several calls later in code that only reads — `FOOTPRINT.Pads()`,
`BOARD.GetDrawings()`, `BOARD.GetTracks()` itself — with an `AttributeError`
naming `SwigPyObject`, or with `SwigPyObject is not iterable` raised from inside
`pcbnew.py`. The SWIG memory-leak line on stderr is the visible marker in the
middle of it.

**Correction to a comment in this repository.**
`route_board.py:prune_dangling()` (line 1769) blames "`board.Remove()` followed
by `RecalculateRatsnest()`". The ratsnest rebuild is not involved: the probe
above interleaves `Remove()` with fresh `GetTracks()` calls, calls no ratsnest
function anywhere, and breaks on round two. The two-round budget that comment
defends is still correct. The stated cause is not.

**The five patterns this repository uses**, all of which follow from the rule:

| Where | Pattern |
|---|---|
| `merge_bridges.py:plan()` | read the board once, compute the whole plan in Python, then one batch of edits, then save. Its docstring says one pass is also *sufficient*: a row of four crossings has three gaps and marking all three at once collapses the row in one step. |
| `straighten.py:main()` (lines 245-264) | build every replacement track first, add them all, then remove the old list last |
| `table-display/scripts/place_board.py:691` | "Deletions last. Nothing may read the board after this point." |
| `route_board.py:prune_dangling()` | a budget of two enumerate-and-remove rounds, and a printed report rather than a third. It does raise, but for a different reason: if the unconnected count went up, pruning broke a connection and the board is not saved |
| `zones.py --strip` | do not use the API at all — delete tracks, vias and zones as text |

`route_board.py:require_clean_board()` enforces the pipeline that follows:
`zones.py --strip` → `place_board.py` → `route_board.py` → `zones.py`. It exits
if the board still carries copper, because the router has no safe way to clear
it. The router does remove copper — `prune_dangling()` deletes stubs — but only
the ones it laid itself, in the same run, inside the two-round budget above.

The same defect reaches beyond tracks. `import_netlist.py:sync_nets()` (lines
348-357) records that `board.Remove()` on a `NETINFO_ITEM` leaves the swig layer
holding freed memory, so stale nets are **reported but not removed** — and it
turns out removal was never needed, because the KiCad 10 board format carries no
standalone net declarations. Pads name their net directly, so a net with no pads
left is simply not written on save.

---

## Reading a board

### Units

Everything in the API is in internal units — nanometres, as integers.
`pcbnew.ToMM()` and `pcbnew.FromMM()` convert; `pcbnew.VECTOR2I(x, y)` is the
point type. `design.py` wraps all four as `mm`, `iu`, `at` and `xy` so nothing
downstream does the arithmetic by hand.

### Vias: `GetWidth()` without a layer ends the process

A via's width is per layer. Asking without one trips a C++ assertion, and on
this build the assertion **terminates the interpreter**:

```
with layer: 600000
pcb_track.cpp(387): assert "false" failed in GetWidth():
    Warning: PCB_VIA::GetWidth called without a layer argument
exit=3
```

It is not an exception. `try: … except BaseException:` does not help — the call
never returns and no handler runs. The getter and setter are asymmetric:
`via.SetWidth(600000)` with no layer is fine.

The assertion text and the source line reproduce exactly. What comes after them
does not: one run ended with exit code 3, a later run on the same build printed
the assertion and then blocked until it was killed, two minutes on. wxWidgets
decides which, and a session with a desktop attached is the one that hangs. So
do not build a harness that waits for an exit code from this — it may never
arrive.

`GetTracks()` returns tracks and vias mixed together, so **any width loop must
test `GetClass()` first**, or it will kill the run on the first via it meets.
`design.py:vias()` passes `F_CU`; `merge_bridges.py:bottom_is_clear()` passes
`pcbnew.B_Cu` and says why at the call site.

### Pads override the board's clearance, and several do

`pad.GetOwnClearance(layer)` resolves whatever applies to that one pad: usually
the net class, sometimes a footprint override, and never `m_MinClearance`. All
155 pads on the current board, by value:

```
board m_MinClearance : 0.15 mm   - and no pad reports it
144 ordinary pads    : 0.20 mm   - the Default net class
FID1, FID2, FID3     : 0.60 mm, solder mask margin 0.50 mm - footprint override
H1..H4               : 0.25 mm   - mounting holes, no net
U1, four pads        : 0.00 mm   - (layers "F.Paste"), no copper at all
```

Four values on one board, and `m_MinClearance` is not one of them. Note where
the two scripts that need a clearance figure get theirs: `route_board.py` uses
its own `CLEARANCE = 0.20` constant, while `merge_bridges.py:bottom_is_clear()`
reads `settings.m_MinClearance`. That is 0.15 here, 0.05 mm looser than the
0.20 every pad on this board actually asks for.

A router that assumes any one of them builds a clearance model that disagrees
with DRC. `route_board.py:collect_pads()` (lines 482-489) records exactly that
outcome: a track 0.375 mm from FID3, legal by the router's own halo model, and
two violations on the real board. Read both values per pad:

```python
"clearance": pcbnew.ToMM(pad.GetOwnClearance(pcbnew.F_Cu)),
"mask":      pcbnew.ToMM(pad.GetLocalSolderMaskMargin() or 0),
```

Note the `or 0`. `GetLocalSolderMaskMargin()` returns `None`, not `0`, on a pad
with no override — 152 of the 155 pads here, everything but the three fiducials.

The last row of the table is a second trap in the same loop: `FOOTPRINT.Pads()`
hands back paste apertures as well as copper. U1's exposed pad is stencilled as
four `(layers "F.Paste")` pads, with no net, no copper and no clearance of their
own. `route_board.py:build_occupancy()` survives them by accident — its
`if not layers:` fallback sends a pad that is on neither copper layer to a
branch that blocks both. Test `pad.IsOnLayer()` and decide what a paste-only pad
means to you rather than inheriting that.

### `FindPadByNumber()` returns one pad, and pad numbers are not unique

```
U1  pad number ''  appears 4 times -> FindPadByNumber gives (120.43, 120.25)
U2  pad number '2' appears 2 times -> FindPadByNumber gives (180.85, 88.00)
```

Neither of those is a connector. U1 is a TPS5430 in `SOIC-8-1EP`, and the four
pads numbered `""` are the exposed pad's paste apertures. U2 is an AP2114H in
`SOT-223-3_TabPin2`, where the heat tab is pin 2 for the second time. Connectors
are the case that costs a net rather than a stencil opening: a USB-C receptacle
numbers all four shell legs `SH`, and the XIAO footprint on the table display
has four mechanical pads all numbered `""`.

**What it looks like when it goes wrong.** DRC reporting "pad missing net given
by schematic" on parts you are certain you bound. The commit that fixed it
(`ef1083e`) records three of the receptacle's four shell legs with no net at
all.

Bind every pad carrying the number — `import_netlist.py:sync_nets()`:

```python
matched = [pad for pad in footprint.Pads() if pad.GetNumber() == pin]
for pad in matched:
    pad.SetNet(net)
```

### `GetNetsByName()` keys are `wxString` and never equal a `str`

```
key type      : wxString wxString('+3V3')
k == str(k)   : False
k in {str(k)} : False
str(k) in {k} : False
GetNetname ty : str
```

This is the quietest trap in the set. Both directions of the comparison fail, so
there is no arrangement that accidentally works, and nothing raises. A stale-net
check written the obvious way matches nothing and reports nothing.

Convert once, on the way out — `import_netlist.py:sync_nets()` line 358:

```python
present = [str(name) for name in board.GetNetsByName().keys()]
```

The type is not consistent across the API: `track.GetNetname()` and
`pad.GetNetname()` return real Python `str`. Only the dictionary keys are
`wxString`. Check the type at each accessor rather than assuming a rule.

### Footprint fields

Three accessors behave unlike their names suggest. All three were confirmed on
a freshly loaded board:

```
HasField('Nope')      : False
GetFieldText('Nope')  : KeyError 'Field not found: Nope'
after SetField(...)   : IsVisible() True
```

- **`GetFieldText()` raises** on a missing field rather than returning `""`. Ask
  first: `footprint.GetFieldText(key) if footprint.HasField(key) else ""`
  (`import_netlist.py:323`). Stock footprints are the ones that bite, because
  they do not carry the fields your schematic does.
- **A field created through `SetField()` is visible by default**, so every
  Manufacturer, MPN and LCSC code lands on the silkscreen. On the base station
  that produced 199 overlap violations and unreadable artwork (commit
  `ef1083e`); the table display's own copy of the mistake put 63 part numbers on
  a 59 x 29 mm board and took its silk warnings from 46 to 398
  (`table-display/scripts/place_board.py:516-532`). Hide the field in the same
  breath (`import_netlist.py:330-331`):

  ```python
  footprint.SetField(key, wanted)
  if footprint.HasField(key):
      footprint.GetField(key).SetVisible(False)
  ```

- **`FOOTPRINT.Reference()` and `FOOTPRINT.GetFields()` do not segfault** on
  this build, despite the comment at
  `table-display/scripts/place_board.py:581-583`
  saying they do. On a freshly loaded board `Reference()` returns a `PCB_FIELD`
  and `GetFields()` returns a `PCB_FIELDS` — 9 fields on the first footprint, 4
  to 9 across the board. The base station relies on the
  first of those working: `place_board.py:add_mechanical()` calls
  `Reference().SetVisible(False)` on every mounting hole and fiducial, and that
  script runs. The likely explanation is trap 2 in disguise — the original
  observation was almost certainly made on a board that had already been
  mutated.

### Groups carry the block structure

`PCB_GROUP` is how a functional block survives from the placement script to the
router. `place_board.py:make_groups()` creates one group per block and calls
`group.AddItem(footprint)`; `route_board.py:block_of_footprint()` and
`design.blocks()` read membership straight back off `board.Groups()`. The router
keeps no copy of the block table, so it cannot disagree with the placement.

### Connectivity: ask KiCad, do not re-derive it

`board.GetConnectivity()` gives the same engine that produces the DRC report:

```python
connectivity = board.GetConnectivity()
connectivity.RecalculateRatsnest()
connectivity.TestTrackEndpointDangling(item, False)
connectivity.GetUnconnectedCount(False)
```

`route_board.py:prune_dangling()` uses it in place of a geometric test, and its
docstring is the argument for doing so: three hand-written attempts on the table
display went 56 tracks deleted and 10 nets broken, then 9 unconnected with 4
dangling vias, then 109 items deleted and 10 unconnected, against a baseline of
4. The tolerance in that test, written as `if abs(cross) > 1000: # 1 um`, was
not 1 µm of anything — `cross` is twice a triangle's area, so it scales with the
length of the track being tested against and on a 10 mm track allowed one
ten-thousandth of a nanometre.

`design.py` states the same policy for the whole library: "there is no clearance
checker here and there will not be one … three attempts at a private
reimplementation produced three boards with shorts in them. Ask KiCad."

---

## Writing a board through `pcbnew`

The additive half of the API is well behaved. Tracks, vias, footprints, nets and
groups can all be created and added, and nothing below has a trap in it:

```python
track = pcbnew.PCB_TRACK(board)
track.SetStart(point); track.SetEnd(point)
track.SetWidth(pcbnew.FromMM(0.25)); track.SetLayer(pcbnew.F_Cu)
track.SetNetCode(net_code); board.Add(track)

via = pcbnew.PCB_VIA(board)
via.SetPosition(point)
via.SetWidth(pcbnew.FromMM(0.6)); via.SetDrill(pcbnew.FromMM(0.3))
via.SetNetCode(net_code); via.SetViaType(pcbnew.VIATYPE_THROUGH)
via.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu); board.Add(via)

board.Add(pcbnew.NETINFO_ITEM(board, name))
board.BuildListOfNets()
pcbnew.SaveBoard(path, board)
```

Two smaller notes from `import_netlist.py`:

- `footprint.SetFPIDAsString(fpid)` after `pcbnew.FootprintLoad(dir, name)` —
  the loaded footprint does not carry the library it came from.
- `footprint.Flip(position, pcbnew.FLIP_DIRECTION_TOP_BOTTOM)` — the flip
  direction is a required enum on KiCad 10, and `footprint.SetPath(
  pcbnew.KIID_PATH(sheetpath + "/" + uuid))` is how a board footprint is tied
  back to its schematic symbol.

### Finish all library access before the board is opened

The `Library` class in `import_netlist.py` reads every footprint the netlist
asks for up front (`__init__`, lines 182-205), and its docstring gives the
reason (lines 173-180): once a loaded board has been edited,
`pcbnew.FootprintLoad()` returns a bare `SwigPyObject` with no methods, and so
does `FOOTPRINT.GetBoundingBox()`. This is trap 2 again, reaching a function
that has nothing to do with the board.

---

## Writing a board as text

Two stages of this pipeline edit the `.kicad_pcb` file as S-expressions rather
than through the bindings, and both were forced, not chosen.

- `place_board.py:write_graphics()` replaces every top-level graphic, because
  `board.Remove()` on a drawing is trap 2 and a re-runnable script cannot delete
  what it drew last time (`place_board.py:412-415`).
- `zones.py` writes both ground pours, and every zone it writes carries a `BS_`
  name so a re-run deletes exactly those and regenerates them. That is what
  keeps the board a pure function of the scripts.

Text editing has its own two traps.

### The drawings layer is `Dwgs.User` in the file and `User.Drawings` in the GUI

```
GetLayerID('Dwgs.User')     -> 17
GetLayerID('User.Drawings') -> 17
GetLayerName(17)            -> 'User.Drawings'
```

The API accepts both spellings and hands back the dangerous one. Writing
`(layer "User.Drawings")` into a board file does not fail gracefully:

```
gr_line with layer "Dwgs.User"     -> LOADED 60 drawings
gr_line with layer "User.Drawings" -> pgm_base.cpp(1053): assert "process"
                                      failed in Pgm().   exit=3
```

Re-run in August 2026 the same file blocked on that assertion instead of
exiting, exactly as `GetWidth()` does above; either way the process is finished.
In the GUI it is a flat "Failed to load board" with no line number. The trap is
self-inflicting: any generator that round-trips a layer through `GetLayerName()`
writes the name that breaks the file. Hard-code the file name —
`table-display/scripts/place_board.py` keeps it in one constant,
`DOC_LAYER = "Dwgs.User"`, and `place_board.py:482-484` says so at the call
site.

### `(embedded_fonts …)` appears once per footprint, not once per board

The current board has 69 footprints and 70 `(embedded_fonts …)` elements: 69
nested inside footprint bodies at two tabs of indent, and exactly one at board
level at one tab, as the last element before the closing paren. The ratio is the
point, not the totals — one per footprint, plus one for the board.

Inserting graphics at the **first** match writes them into the body of a
footprint, and the failure is silent:

```
insert at first embedded_fonts (indent 2) -> LoadBoard returns None
insert at last  embedded_fonts (indent 1) -> LOADED 60 drawings
```

`place_board.py:write_graphics()` takes `fonts[-1]`, which is correct.

**Correction to the comment beside it.** That comment (lines 569-571) says
`(embedded_fonts …)` must remain the last element and that KiCad rejects the
file if anything follows it. That does not reproduce on 10.0.3 — a `gr_line`
appended *after* the top-level `(embedded_fonts no)` loads fine, 60 drawings.
The repository disproves it in passing, too: `zones.py:main()` appends both
ground pours past the closing `(embedded_fonts no)`, and `verify.sh` then loads
that file to fill them. Finished boards do not show it because
`kicad-cli pcb drc --save-board` rewrites the file with `embedded_fonts` back at
the end.

The real rule is "do not write inside a footprint", which generalises usefully:
**when generating `.kicad_pcb` text, find the top-level insertion point by
nesting depth, not by string search**, because most board-level tags also occur
inside footprints.

### Zone bindings: a claim this repository makes that no longer reproduces

Three files carry the claim, and they do not carry the same claim. `zones.py:3-9`
is the detailed one: `BOARD.Zones()` and `BOARD.GetArea()` return undowncast
pointers with no `GetIsRuleArea`, `BOARD.Remove()` raises on them because
`thisown` is missing, and `BOARD.RemoveNative()` succeeds but leaves the board
referencing freed memory. `table-display/scripts/place_board.py:254-257` repeats
all three, in one sentence each. `design.py:pour_islands()` says only "undowncast
pointers with no usable methods", and that one sentence is why it reads the pour
out of the file as text.

On a freshly loaded board none of it holds:

```
areas: 2                       (the two ground pours - a stripped board has none)
GetArea(0) type: ZONE   has GetIsRuleArea: True   net: GND
Zones() type: tuple, element ZONE
Outline type: SHAPE_POLY_SET   NewOutline: True
```

The last line answers a question nobody in this repository asked: `Outline()`
and `NewOutline()` are what a zone generator would need, and they are there.

Do not read `route_board.py:prune_dangling()` (line 1757) as further proof. It
does call `board.GetArea(i).GetNetname()`, but its own comment five lines above
says `GetAreaCount()` is zero at that point in the pipeline, because `zones.py`
has not run yet — so the loop body never executes on a normal run. The probe is
the evidence; that line is not.

Again, the most likely explanation for the original observation is trap 2: it was
made on a board that had already been mutated.

Generating zones as text is still the right choice, for the separate reason
`zones.py` gives in the same docstring: the `BS_` naming makes a re-run exactly
reversible.

---

## How things fail, and how to see it

Failure in these bindings comes in four flavours, and only one of them is a
Python exception.

| Flavour | Example | What you see |
|---|---|---|
| Exception | `GetFieldText('Nope')` | a normal `KeyError` |
| Silent `None` | `LoadBoard` on graphics written inside a footprint | `RESULT: None`, no message |
| Delayed corruption | trap 2 | an `AttributeError` about `SwigPyObject`, several calls away from the cause |
| Process abort | `PCB_VIA.GetWidth()`, an unknown layer name | one line of C++ source path, then exit code 3 or an indefinite hang, no traceback, no way to catch it |

Three habits follow:

1. **Check `LoadBoard` for `None`.** `design.open_board()` raises `IOError` on
   it rather than letting the `None` travel.
2. **One variant per process when probing.** Several of these end the process,
   so a single script testing four things reports only the first.
3. **Run with `python -u`, and do not pipe.** Piping the abort case through
   `tail` lost the script's own output entirely; the same command unpiped kept
   it. On Windows, also avoid piping a file-writing `kicad-cli` command through
   PowerShell's `Select-Object -First` — it terminates the pipeline early and
   truncates the output file, which emptied the board once.

---

## The short version

If you carry six lines from this file into a new board project, carry these.

1. Never remember a board item by `id()` across two enumerations, and never put
   one in a `set`. Key on geometry.
2. Take one snapshot, remove everything from it, then stop enumerating. If you
   need more than that, edit the file as text.
3. Pass a layer to `PCB_VIA.GetWidth()`, and test `GetClass()` before any width
   loop. The getter without a layer ends the run on the first via it meets.
4. Read clearance and mask expansion from each pad, never from the board. Four
   different values live on this one board, and DRC believes the pad.
5. Bind every pad carrying a pin number, not the first one. The rest keep no net
   and only DRC notices.
6. Ask KiCad's connectivity engine and its DRC whether copper is legal. Do not
   re-derive either.

---

## Re-verifying any of this

Every figure above came from a short script run as

```
"$LOCALAPPDATA/Programs/KiCad/10.0/bin/python.exe" -u probe.py \
    examples/base-station/base-station.kicad_pcb
```

with nothing saved. The board changes as the project moves, and some of these
numbers have already moved: the 797 is the routed board of 2026-08-12, 605 tracks
and 192 vias, which `examples/base-station/ROUTING-LOG.md` records being
stripped the same day so the routing could be started again. Every trap that
needs copper on the board has to be re-run against a routed one. The footprint
count has moved too — the board carries 69 footprints and 70 `embedded_fonts`
today, where the probes read 61 and 62 — but none of the behaviours have
drifted. Re-run the probes before trusting a number, and re-run them first of
all on a different KiCad build, because most of what is written here is a
property of 10.0.3 rather than of KiCad.
