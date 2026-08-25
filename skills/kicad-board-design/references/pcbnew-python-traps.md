# pcbnew Python traps on KiCad 10.0.3

Every entry here cost this project time. Each one states what happens, what it
looks like when it goes wrong, and what to do instead.

**Build these were found and re-verified on:** KiCad 10.0.3, Windows, the
bundled interpreter at `<KiCad>/bin/python.exe`. `pcbnew.GetBuildVersion()`
returns `10.0.3`. Board format `20260206`.

Only the interpreter shipped inside KiCad carries `pcbnew`. A system Python
fails with an `ImportError` several frames deep, so fail early instead —
`lib/design.py:require_pcbnew_python()`.

Two claims that this repository's own comments still make **do not reproduce**
on this build. They are corrected in the last section rather than deleted,
because the fixes built on them are still the right fixes.

---

## At a glance

| # | Trap | Symptom |
|---|---|---|
| 1 | `id()` differs on every enumeration | membership and de-duplication silently wrong |
| 2 | Item wrappers are unhashable | `TypeError: unhashable type: 'PCB_TRACK'` |
| 3 | Re-enumerating after `Remove()` | `'SwigPyObject' object has no attribute 'Pads'`, then `GetTracks()` itself raises |
| 4 | `PCB_VIA.GetWidth()` with no layer | process aborts, exit code 3, `except BaseException` does not catch it |
| 5 | `GetNetsByName()` keys are `wxString` | `key == "GND"` is `False`; set membership never matches |
| 6 | `GetFieldText()` on a missing field | `KeyError: Field not found: X` |
| 7 | `FindPadByNumber()` | returns the first pad only; the rest keep no net |
| 8 | Fields made with `SetField()` | visible by default; every MPN lands on the silkscreen |
| 9 | Pads override board clearance and mask | a "legal" track is two DRC violations |
| 10 | `Dwgs.User` vs `User.Drawings` | board becomes unloadable; the API accepts both names |
| 11 | `(embedded_fonts …)` appears once per footprint, plus one at board level | inserting at the first match writes inside a footprint; `LoadBoard` returns `None` |
| 12 | `NETLIST` / `BOARD_NETLIST_UPDATER` absent | "Update PCB from Schematic" cannot be driven headlessly |
| 13 | No autorouter, no Specctra DSN export | nothing to hand FreeRouting either |
| 14 | `LoadBoard` on a bad file | sometimes `None`, sometimes a process abort — never an exception |

---

## 1. `id()` is meaningless across two enumerations

**What happens.** `pcbnew` builds a fresh Python wrapper on every call. Two
consecutive `board.GetTracks()` calls return different Python objects over the
same C++ copper.

```
tracks 902
same id first track: False
a1[0] is a2[0]:      False
```

**What it looks like when it goes wrong.** Anything that remembers copper by
`id()` between two reads silently forgets it. `lib/design.py` records
that this "bit three times in one afternoon".

**What to do instead.** Recognise copper by geometry, not by object. That is
what `design.track_key()` is for:

```python
def track_key(track):
    if track.GetClass() == "PCB_VIA":
        position = track.GetPosition()
        return ("via", track.GetNetCode(), int(position.x), int(position.y))
    return ("track", track.GetNetCode(), track.GetLayer(),
            int(track.GetStart().x), int(track.GetStart().y),
            int(track.GetEnd().x), int(track.GetEnd().y))
```

`id()` is safe in exactly one situation: among wrappers you captured once into
your own containers and are still holding. `merge_bridges.py:top_chain()` relies
on that — `collect()` stores the wrapper objects in its own dicts, so the same
Python objects come back out and `id(t) not in chain_ids` is a true test.

**A nuance worth knowing.** `==` on two wrappers *does* compare the underlying
C++ pointer and does survive across calls:

```
== across calls (same slot): True
== different objects       : False
```

So `item in list` works — but it is a linear scan, and it is only valid while
the C++ objects are alive. Geometry keys are still the better answer, because
they survive a save and reload.

---

## 2. Item wrappers are unhashable

**What happens.** `hash(track)` raises. You cannot put board items in a `set`
or use them as `dict` keys.

```
hash raises: TypeError unhashable type: 'PCB_TRACK'
```

**What to do instead.** Key on `track_key()`, or on `id()` within one captured
traversal. `merge_bridges.py` states the rule at the point it bites:
"swig wrappers are neither hashable nor reliably comparable".

---

## 3. Removing, then enumerating again, poisons the bindings

This is the largest trap in the project. Four separate scripts are shaped around
it.

**What happens.** `board.Remove()` on its own is fine. Re-enumerating the board
*and removing again* is not. On the second cycle the bindings stop downcasting.

Reproduced on the routed base-station board:

```
round 1: fresh GetTracks() then 1 Remove -> ok (Pads=PADS, 796 tracks)
round 2: fresh GetTracks() then 1 Remove -> BROKEN AttributeError:
         'SwigPyObject' object has no attribute 'Pads'
round 3: File "…/pcbnew.py", line 22456, in GetTracks
             def GetTracks(self): return list(self.Tracks())
```

The visible marker in the middle of it is SWIG's own complaint:

```
swig/python detected a memory leak of type 'PCB_TRACK *', no destructor found.
```

**What is actually safe.** One snapshot, many removals, then read as much as you
like:

```
snapshot of 605 tracks taken
100 removals from one snapshot, then one read -> ok (PADS, 697 tracks)
100 more removals from the SAME snapshot     -> ok (PADS, 597 tracks)
read #1 … #8 after removals                  -> ok, all eight
```

200 removals from a single snapshot did not poison anything. Two rounds of
enumerate-then-remove did.

**What it looks like when it goes wrong.** Not a crash at the removal. A crash
several function calls later, in code that only reads — `FOOTPRINT.Pads()`,
`BOARD.GetDrawings()`, `BOARD.GetTracks()` — with an `AttributeError` naming
`SwigPyObject`. The commit that first hit it records that "even
`FOOTPRINT.Pads()` raises".

**What to do instead.** Four patterns, all in this repository:

| Script | Pattern |
|---|---|
| `merge_bridges.py:plan()` | read the board once, compute the whole plan in Python, then one batch of edits, then save |
| `place_board.py:main()` | collect stale graphics first, add everything, and defer every deletion to just before `SaveBoard` — "Nothing may read the board after this point" |
| `zones.py --strip` | delete tracks, vias and zones as **text**, so `route_board.py` always starts from a board with no copper |
| `route_board.py:prune_dangling()` | budget of two enumerate-and-remove rounds, and raise rather than take a third |

`route_board.py:require_clean_board()` enforces the pipeline that follows from
this: `zones.py --strip` → `place_board.py` → `route_board.py` → `zones.py`.

**Correction to this repo's own comment.** `route_board.py:prune_dangling()`
blames `board.Remove()` *followed by* `RecalculateRatsnest()`. The ratsnest
rebuild is not involved. Three `board.Remove()` calls interleaved with fresh
`GetTracks()` calls poison the bindings with no ratsnest call anywhere. The
two-round budget is still correct; the stated cause is not.

---

## 4. `PCB_VIA.GetWidth()` needs a layer argument, and killing the process is how it says so

**What happens.** A via's width is per layer. Asking without one trips a
wxWidgets assertion, and on this build the assertion **terminates the process**.

```
pcb_track.cpp(387): assert "false" failed in GetWidth():
    Warning: PCB_VIA::GetWidth called without a layer argument
EXIT=3
```

**What it looks like when it goes wrong.** A script that stops mid-run with one
line of C++ source path and no Python traceback. Anything buffered on stdout is
lost — run with `python -u` or you will not even see how far it got.

**It cannot be caught.** `try: … except BaseException:` around the call does not
help. The interpreter is gone before the handler runs. Verified twice.

**What to do instead.** Always pass a layer to the getter. The setter is
asymmetric and takes no layer at all:

```python
via.GetWidth(pcbnew.F_Cu)   # 600000 (internal units)
via.SetWidth(600000)        # fine, one argument
```

`design.py:vias()` uses `item.GetWidth(F_CU)`. `merge_bridges.py:bottom_is_clear()`
uses `other.GetWidth(pcbnew.B_Cu)` and says why at the call site.

A plain `PCB_TRACK.GetWidth()` with no argument is fine — the trap is vias only,
and `GetTracks()` returns both kinds mixed together. Test `GetClass()` first.

---

## 5. `GetNetsByName()` hands back `wxString`, which does not equal a `str`

**What happens.** The keys look like strings and print like strings. They are
not strings, and they do not compare equal to strings.

```
key: wxString('+3V3')
k == str(k):      False
k in {str(k)}:    False
str(k) in {k}:    False
```

**What it looks like when it goes wrong.** A stale-net check that finds nothing,
or finds everything, with no error anywhere. Both directions of the comparison
fail, so there is no arrangement that accidentally works.

**What to do instead.** Convert on the way out, once:

```python
present = [str(name) for name in board.GetNetsByName().keys()]
```

That is `import_netlist.py:sync_nets()`. Note that `track.GetNetname()` and
`pad.GetNetname()` **do** return real Python `str` — it is only the dictionary
keys that are `wxString`. Do not assume the rule generalises; check the type.

---

## 6. `GetFieldText()` raises on a field that does not exist

**What happens.** It raises rather than returning `""`.

```
HasField('Nope'): False
GetFieldText('Nope') -> KeyError('Field not found: Nope')
```

**What to do instead.** Ask first. `import_netlist.py:sync_footprints()`:

```python
current = footprint.GetFieldText(key) if footprint.HasField(key) else ""
```

---

## 7. `FindPadByNumber()` returns one pad, and connectors have several

**What happens.** Pad numbers are not unique. A USB-C receptacle numbers all
four shell legs `SH`; the base station's XIAO socket has four mechanical pads
all numbered `""`. `FindPadByNumber()` returns whichever it reaches first.

Verified on the current board:

```
U1: pad number '' appears 4 times; FindPadByNumber returns PAD at (120.43, 120.25)
    all positions: [(120.43, 120.25), (120.43, 121.75),
                    (121.57, 120.25), (121.57, 121.75)]
```

**What it looks like when it goes wrong.** DRC reports "pad missing net given by
schematic" on parts you are certain you bound. The commit that fixed it records
that three of the USB-C receptacle's four shell legs had no net at all.

**What to do instead.** Bind every pad carrying the number.
`import_netlist.py:sync_nets()`:

```python
matched = [pad for pad in footprint.Pads() if pad.GetNumber() == pin]
for pad in matched:
    pad.SetNet(net)
```

---

## 8. A field created through the API is visible by default

**What happens.** `SetField()` creates the field visible.

```
after SetField -> IsVisible(): True
```

**What it looks like when it goes wrong.** Every manufacturer name, MPN and LCSC
code silkscreened onto the board. On the table display that produced **199
overlap violations** and unreadable artwork.

**What to do instead.** Hide it immediately after creating it:

```python
footprint.SetField(key, wanted)
if footprint.HasField(key):
    footprint.GetField(key).SetVisible(False)
```

---

## 9. Pads override the board's clearance and mask expansion, and some do

**What happens.** `pad.GetOwnClearance(layer)` is not the board default. Stock
fiducial footprints ask for far more.

Verified on the current board (board `m_MinClearance` is 0.15 mm):

```
FID1, FID2, FID3 -> clearance 0.6 mm, solder mask margin 0.5 mm
H4               -> clearance 0.25 mm
```

**What it looks like when it goes wrong.** A router that assumes the board
default lays a track that its own halo model calls legal and DRC calls a
violation. `route_board.py:collect_pads()` records exactly that: a track 0.375 mm
from FID3, two DRC violations on the real board.

**What to do instead.** Read the per-pad values and feed them to whatever model
you are building:

```python
"clearance": pcbnew.ToMM(pad.GetOwnClearance(pcbnew.F_Cu)),
"mask":      pcbnew.ToMM(pad.GetLocalSolderMaskMargin() or 0),
```

Note the `or 0` — the mask margin can come back as `None`.

---

## 10. The drawings layer is `Dwgs.User` in the file and `User.Drawings` in the GUI

**What happens.** The file format and the display name differ, and the API is
tolerant of both while the file parser is not.

```
GetLayerID('Dwgs.User')     -> 17
GetLayerID('User.Drawings') -> 17
GetLayerName(Dwgs_User)     -> 'User.Drawings'
```

**What it looks like when it goes wrong.** Writing `(layer "User.Drawings")` into
a `.kicad_pcb` makes the board unloadable. In the GUI it is a flat
"Failed to load board" with no line number. Under the bundled Python,
`LoadBoard` on that file did not return `None` and did not raise — it aborted
the process with `pgm_base.cpp(1053): assert "process" failed in Pgm()`.

The dangerous combination is `GetLayerName()` feeding a text generator: the API
gives you the display name, and the display name is the one that breaks the file.

**What to do instead.** Hard-code the file name when generating text.
`place_board.py:graphics_sexpr()` says so at the call site, and
`table-display/scripts/place_board.py` keeps it in one constant,
`DOC_LAYER = "Dwgs.User"`.

Verified side by side, one process each:

```
Dwgs.User, before embedded_fonts     -> LOADED, 60 drawings
User.Drawings, before embedded_fonts -> process aborted
```

---

## 11. `(embedded_fonts …)` appears once per footprint, not once per board

**What happens.** A board with 54 footprints has **62** `(embedded_fonts …)`
elements: 61 nested inside footprints at indent 2, and exactly one at board
level, as the last element before the closing paren.

```
embedded_fonts occurrences: 62
indents seen: [1, 2]
top-level ones: 1 at char 727707 of 727729
tail after it: '(embedded_fonts no)\n)\n'
```

**The counts are an illustration; the rule is the finding.** The figures above
come from a probe of the board as it then stood, and the board has grown since —
today it carries 69 footprints and 70 `(embedded_fonts …)` elements. The
transcript's own pair does not reconcile either: 54 footprints cannot hold 61
nested elements, so one of those two numbers was already wrong when it was
written, and this repository's history is squashed, so which one cannot be
recovered now. What holds regardless of the totals is the shape — one element
per footprint, plus exactly one at board level, last before the closing paren.

**What it looks like when it goes wrong.** A text generator that searches for
`(embedded_fonts` and inserts at the **first** match writes its graphics into the
body of a footprint. `LoadBoard` then returns `None`, with no message.

Verified:

```
insert at first embedded_fonts (indent 2) -> RESULT: None
insert at last  embedded_fonts (indent 1) -> LOADED, 60 drawings
```

**What to do instead.** Take the last match. `place_board.py:write_graphics()`
does, via `fonts[-1]`.

**Correction to this repo's own comment.** The comment beside that line, and the
commit message that introduced it, say `(embedded_fonts …)` must stay the last
element and that KiCad rejects the file if anything follows it. That does not
reproduce on 10.0.3. `gr_line`, `gr_arc` and `gr_text` appended *after* the
top-level `(embedded_fonts no)` all load, and all three are parsed:

```
baseline                       -> 59 drawings
before_all (3 elements added)  -> LOADED, 62 drawings
after_all  (3 elements added)  -> LOADED, 62 drawings
```

`fonts[-1]` is still the right code. The reason is "do not write inside a
footprint", not "nothing may follow embedded_fonts".

---

## 12. There is no headless "Update PCB from Schematic"

**What happens.** The classes that do it are not exposed.

```
pcbnew has NETLIST:               False
pcbnew has BOARD_NETLIST_UPDATER: False
```

**What to do instead.** Do the job by hand, which is what
`examples/base-station/scripts/import_netlist.py` is: export the netlist with
`kicad-cli sch export netlist --format kicadsexpr`, load every footprint from its
library, add it to the board, create every net, bind every pad.

Two rules that script learned the hard way:

- **Finish all library access before the board is opened.** Once a loaded board
  has been edited, `pcbnew.FootprintLoad()` returns a bare `SwigPyObject` with no
  methods, and so does `FOOTPRINT.GetBoundingBox()`. `Library.__init__` reads
  every footprint up front for that reason.
- **Do not remove stale nets through the API.** `board.Remove()` on a
  `NETINFO_ITEM` is the same poisoning as trap 3. It is also unnecessary: the
  KiCad 10 board format carries no standalone net declarations — pads name their
  net directly — so a net with no pads left simply is not written on save.

---

## 13. No autorouter, and no Specctra DSN export to escape to

`kicad-cli` has no autorouter, and KiCad 10 dropped Specctra DSN export, so
FreeRouting cannot be fed either. Routing has to be written against `pcbnew`.
That is why `route_board.py` exists — grid A* over both layers.

---

## 14. `LoadBoard` fails in two different ways, and neither is an exception

| Bad file | Result |
|---|---|
| graphics written inside a footprint body | returns `None` |
| unknown layer name (`User.Drawings`) | aborts the process, wxWidgets assert |

**What to do instead.** Check for `None` *and* accept that some malformed files
end the process. Validate each variant in its own subprocess when testing, and
run with `python -u` so the output written before the abort survives.

Loading a second board in the same process after a failed load is itself
unreliable — the abort above appeared on the second `LoadBoard` of a session,
after wxWidgets had already reported duplicate image handlers.

---

## Corrections: claims in this repository that no longer reproduce

Both are recorded here rather than quietly dropped, because in each case the
code written to work around them is still correct.

**Zone bindings are not undowncast.** `zones.py`, `design.py:pour_islands()` and
`table-display/scripts/place_board.py` all state that `BOARD.Zones()` and
`BOARD.GetArea()` return undowncast pointers with no usable methods, that
`BOARD.Remove()` raises on them because `thisown` is missing, and that
`ZONE.Outline()` has no `NewOutline`. On a freshly loaded board, none of that
holds:

```
GetArea(0) type: ZONE      GetIsRuleArea: True   GetNetname: True
Zones() type: tuple        Zones()[0] type: ZONE
Outline() type: SHAPE_POLY_SET   NewOutline: True   AddPolygon: True
thisown: False
Remove(zone): ok, area count now 1
next accessor GetFootprints()[0].Pads(): PADS
```

The likely explanation is that those observations were made on a board that had
*already* been mutated — that is, they are trap 3 in a different disguise, not a
separate defect in the zone bindings.

Generating zones as text is still the better choice for a different reason, and
`zones.py` states it: every zone it writes carries a `BS_` name, a re-run deletes
exactly those and regenerates them, and the board stays a pure function of the
scripts.

**`RecalculateRatsnest()` is not what poisons the swig layer.** See trap 3.

---

## Adjacent traps that are not the Python API

Kept here because they cost the same kind of time.

| Trap | Why it matters |
|---|---|
| Never pipe a file-writing `kicad-cli` command through PowerShell's `Select-Object -First` | it terminates the pipeline early and truncates the output file — it emptied the board once |
| Schematic wires that cross at a coincident point become one net | no ERC rule catches it and no reviewer sees it; `make_schematic.py` uses global labels so there is nothing to cross |
| A local schematic label is scoped to its sheet | KiCad names the net after the sheet path, so every net-class pattern has to spell the `/` prefix; use global labels |
| A schematic pin off the 1.27 mm grid does not connect | `make_schematic.py:snap()` |
| Qualifying nested unit symbols in `lib_symbols` | only the parent takes the `Library:Name` form; qualifying the children makes KiCad refuse the whole file |
| Library Y is up-positive, sheet Y is down-positive | getting 90 and 270 the wrong way round swaps both pins of every rotated two-terminal part, and ERC stays clean because the sheet is still self-consistent |
| `FOOTPRINT.Reference()` and `FOOTPRINT.GetFields()` segfault | the silkscreen tidy-up had to be abandoned and done in the GUI |

---

## How to re-verify any of this

Each trap above was checked by running a short script under
`<KiCad>/bin/python.exe -u` against
`examples/base-station/base-station.kicad_pcb`. Nothing was saved. Two rules make
that safe and readable:

1. **One variant per process.** Several of these traps end the process, so a
   single script testing four things reports only the first.
2. **`-u`.** Buffered stdout is lost on an abort, and the abort is the
   interesting case.
