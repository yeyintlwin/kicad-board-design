# The checks, and what each one caught

Almost every check in this pipeline exists because something got past, and was
written after the event rather than designed in advance. Two are exceptions, and
it is worth knowing which: `verify.sh` was planned from the start as the ERC and
DRC gate, and `require_gnd` guards a text-editing script against a mistake
nobody has made yet. The rule they share is written in the spec (section B13):

> If a constraint matters, a script asserts it and refuses to save. A constraint
> that lives only in someone's attention is not a constraint.

That rule has a second half which is easy to miss: DRC is not the check. DRC
runs at the end, takes about a minute, and reports symptoms. Almost every defect
below was either invisible to DRC or arrived from DRC as several lines that
named the wrong parts. Each check here is placed as early and as cheaply as it
can be made to run, and it names the cause.

---

## The whole set

| # | Check | Lives in | Runs | On failure |
|---|---|---|---|---|
| 1 | Block rectangles, M3 clearance, side margin, board bounds | `place_board.check_layout` | before the board file is loaded | exit 2, nothing loaded |
| 2 | Courtyard overlap between real placed footprints | `place_board.check_courtyards` | after placement, before save | exit 2, **board not saved** |
| 3 | Connectors reach the edge they name | `place_board.check_edges` | after placement, before save | exit 2, **board not saved** |
| 4 | Same two checks, drawn on a web page | `preview_layout.collect` | before the others by intent; nothing enforces it | page says so in words and red |
| 5 | Netlist matches the declared net table, both directions | `check_netlist.py` | after the schematic is generated | exit 1, gates a commit |
| 6 | Every netlist node found a pad | `import_netlist.main` | during netlist import | `RuntimeError`, board not saved |
| 7 | Project-library footprints reloaded every import | `import_netlist.sync_footprints` | during netlist import | not a check — a policy that removes the failure |
| 8 | Board carries no copper before routing | `route_board.require_clean_board` | first thing in the router | `sys.exit`, router does not start |
| 9 | Pruning did not break a connection | `route_board.prune_dangling` | after routing, before save | `RuntimeError`, **board not saved** |
| 10 | Bottom-layer excursions measured, not segments | `route_board.report_layers` | after routing | prints `BOTTOM HAUL`, saves anyway |
| 11 | A merge is all-or-nothing | `merge_bridges.main` | while planning the bridge merge | that one merge is abandoned, the rest proceed |
| 12 | Room under a bridge, by real segment distance | `merge_bridges.bottom_is_clear` | per segment of a planned merge | blocks the merge |
| 13 | A straightened chain must be shorter | `straighten.main` | per chain | chain left as it was |
| 14 | The board still has a GND net | `zones.py require_gnd` | before writing the pours | `sys.exit`, pours not written |
| 15 | ERC, DRC, schematic parity | `verify.sh` | last | non-zero exit, `set -eu` stops the script |

Checks 1–3, 6, 8, 9 and 14 are the ones that refuse to write. Everything else
either reports or declines to make one change.

---

## 1. Block rectangles, before anything is loaded

`place_board.check_layout()` walks the nine block rectangles plus a 3.2 mm
half-box around each M3 hole and reports three things: a block outside the 9 mm
side margin, any rectangle running off the board, and any two rectangles
overlapping.

It runs first in `main()` and returns exit code 2 **before `pcbnew.LoadBoard` is
called at all**. Its own docstring gives the reason:

> A DRC round trip takes a minute and reports the symptom; this reports the
> cause in milliseconds. The first version of this layout had four block
> overlaps and every one of them showed up as a handful of confusing courtyard
> violations between parts that had nothing to do with each other.

**Would have caught:** four overlapping blocks that instead arrived as
courtyard violations between unrelated parts.

The margin it enforces is 9 mm on the left and right and nothing top or bottom,
because that strip belongs to the mounting hardware — an M3 screw head is about
6 mm across with its hole centres 4 mm in — while the connector row has to touch
the top edge and the antennas have to reach the bottom.

## 2. Courtyard overlap, on the real footprints

`check_layout` only knows rectangles. It cannot see two parts colliding inside
one block, because inside a block there are no rectangles to compare.

`check_courtyards(board)` runs after placement on the true `GetCourtyard(F_Cu)`
bounding boxes and reports pairs with the block they are in and how far they
overlap:

```
L1 <-> U1 in 5V BUCK, overlap 1.40 x 2.00 mm
```

It names the block from the same `BLOCKS` table that placed the parts, and when
the two parts are in different blocks it prints both names.

`main()` runs it together with check 3 and, if either reports, prints
`board not saved` and returns 2. The board on disk stays the output of the last
run that succeeded.

**Would have caught:** a part collision inside a block, which the block check is
structurally unable to see and which DRC reports without saying which block or
which offset is wrong.

## 3. Connectors that must reach their edge

This is the check with the least obvious need, and the one whose absence cost
the most.

```python
EDGE_PARTS = {
    "J1": ("top", 0.0, 1.0),
    "U5": ("top", 0.0, 1.0),
}
```

Each entry is a reference, the edge it must reach, and the smallest and largest
allowed overhang in millimetres. `check_edges(board)` measures the footprint's
F.Cu courtyard box against that edge and reports anything outside the range.

The failure it exists for, from the source:

> A connector that stops 3 mm short passes every DRC there is and is still
> useless, because the plug never reaches it. That happened here: the jack was
> placed from a guessed pad-to-face distance and landed 3.4 mm inside the board.

**Would have caught:** a barrel jack 3.4 mm inside the board outline. No
violation, no warning, and no plug would ever have seated. This is the clearest
case in the project of a rule that no DRC anywhere can express, because it is
not an electrical rule at all.

The placement that satisfies it is written down with its arithmetic: the jack is
rotated 270 so its opening faces -Y, pad 1 is the centre pin, the barrel face
sits 10.24 mm ahead of it, and `dy 10.0` leaves the face 0.24 mm proud of the
edge.

## 4. The same checks, drawn, before any of them

`preview_layout.py` places the whole board **into memory only** — it never calls
`SaveBoard` — and renders it to `build/layout-preview.html` at 6 pixels per
millimetre. The part outlines are the real F.Cu courtyards after the planned
rotation, taken from the same `BLOCKS` table, so the page cannot drift from what
will be built.

It then runs `pb.check_courtyards(board) + pb.check_edges(board)` — literally the
same functions place_board refuses to save on — and prints their output on the
page, colouring the offending parts red.

**Why it counts as a check:** it moves checks 2 and 3 to a point where the fix
costs one line in `BLOCKS` and no re-run of anything. A KiCad render is the last
artefact in the pipeline, which makes it the most expensive place to discover
that a block is in the wrong corner.

Note one inconsistency when reading it. The words on the page are the whole of
`check_courtyards` plus `check_edges`; the red comes from `overlapping()`, which
runs its own axis-aligned box test over the parts listed in `BLOCKS`. Two things
follow from that. A clash involving an M3 hole or a fiducial appears in words and
colours nothing, because those parts are added by `add_mechanical` and are not in
`BLOCKS`. And a connector that misses its edge has no overlapping part to colour
at all, yet the page still counts it in the heading "N parts overlap", which is
the wrong word for it. The text is the authority.

## 5. The netlist against the declaration, in both directions

ERC passing means only that nothing contradicts itself. `check_netlist.py`
checks the stronger thing. It exports the schematic's netlist with
`kicad-cli sch export netlist`, parses out every `(ref, pin) -> net`, and
compares it against `make_schematic.NETS` **both ways**:

| Direction | Reports |
|---|---|
| declared, not resolved | `R3.1 declared FB but KiCad left it OPEN` |
| declared, resolved differently | `R3.1 declared FB but KiCad resolved SW_NODE` |
| resolved, never declared | `R3.1 was never declared but sits on FB` |
| declared no-connect, but connected | `U1.5 is marked no-connect but sits on GND` |

It exits non-zero on any difference, so it can gate a commit. Power flags are
excluded (they carry no netlist node), and KiCad's `unconnected-*` names are
treated as open pins rather than nets.

**Would have caught:** the failure named in `make_schematic.py` — a rotation
sign that swapped both pins of every rotated two-terminal part, while ERC stayed
clean. A label typo, a pin landing off grid, or a stub drawn in the wrong
direction all show here and nowhere else.

The one-way version of this check is worthless. Comparing only declared against
resolved misses a pin that acquired a net it was never given, and that is
exactly what a swapped-pin bug looks like.

## 6. Every netlist node found a pad

```python
created, stale, bound, missing = sync_nets(board, nets, footprints)
if missing:
    raise RuntimeError("no pad for these netlist nodes: %s" % ", ".join(missing))
```

Raised before `SaveBoard`, so a netlist that does not fit the footprints leaves
the board untouched.

The subtle half of this is in `sync_nets` itself: it binds **every** pad
carrying the pin number, not the first one.

> A USB-C receptacle numbers all four shell legs "SH", and `FindPadByNumber`
> returns one of them; the other three would keep no net at all.

**Would have caught:** three of four shell legs with no net, which surfaces much
later and much more obscurely as `pad missing net given by schematic` in the DRC
report.

## 7. Project-library footprints reloaded on every import

Not a check but a policy, and it belongs here because it replaces a check that
could not be written.

A `.kicad_pcb` embeds a copy of every footprint. Fixing a footprint in the
library therefore does nothing to a board that already has one. `sync_footprints`
reloads a footprint whenever its library is one of the project's own, even when
the library id has not changed, and keeps stock KiCad footprints in place
because those never change.

```python
from_project = comp["footprint"].split(":", 1)[0] in library.dirs
if (old is not None and not from_project
        and old.GetFPIDAsString() == comp["footprint"]):
```

The reload preserves position, orientation and flip across the swap, which is
what makes it safe to do on a placed and routed board:

```python
anchor = (old.GetPosition(), old.GetOrientation(), old.IsFlipped())
```

**Would have caught:** the jack's `+ CENTRE` silkscreen note. It was moved off
pad 1 in the library, the board went on printing it in the old place, and that
cost a full debugging round before anyone thought to suspect the embedded copy.

There is no cheap check for "the board's embedded footprint differs from the
library" — comparing two footprint graphics is its own project. Reloading
unconditionally removes the question.

## 8. The board must be clean before routing

```python
existing = len(board.GetTracks())
if existing:
    sys.exit(f"board still carries {existing} tracks/vias; "
             "run `scripts/zones.py --strip` first")
```

The router only adds copper. It has no path for clearing a previous run, and the
reason is a KiCad defect rather than a preference: removing tracks through
`BOARD.Remove()` corrupts the board on this build, and afterwards every accessor
hands back undowncast swig pointers — even `FOOTPRINT.Pads()` stops working. The
router does call `Remove()` in one place, the prune in check 9, and that defect
is exactly why the prune is capped at two rounds.

So the copper is stripped as **text** by `zones.py --strip`, which removes every
top-level `segment`, `arc` and `via` block, and the router refuses to start on
anything else.

**Would have caught:** a second routing run silently laying a second set of
tracks on top of the first, and the swig corruption that any attempt to clear
them through the API produces.

`strip_blocks` carries its own scar in a comment: the cut runs from the newline
*before* a block to that block's closing paren and stops there, because
swallowing the trailing whitespace instead ate the next block's newline and
indent, the search stopped matching, and half the tracks survived every strip.

## 9. The audit that refuses to save a worse board

`prune_dangling` deletes tracks whose ends connect to nothing. It is the most
dangerous pass in the pipeline, because its failure mode is deleting real
copper, and it carries three separate guards.

**It asks KiCad, not geometry.** The geometric version was tried three times on
the table display and the results are recorded: 56 tracks deleted and 10 nets
broken; then 9 unconnected with 4 dangling vias; then 109 items deleted and 10
unconnected — against a baseline of 4. The tolerance was written as

```python
if abs(cross) > 1000:        # 1 um in KiCad's nm units
```

which is not 1 µm of anything. `cross` is twice the area of a triangle, so it
scales with the length of the track being tested against; dividing through, the
tolerance actually allowed is `1000 / length`. On a 10 mm track that is one
ten-thousandth of a nanometre. The test demanded exact collinearity and every
join that missed by a rounding step read as dangling. It now calls
`connectivity.TestTrackEndpointDangling(item, False)` — the same engine that
writes "dangling track" into the DRC report.

**It is bounded to two rounds.** `board.Remove()` followed by another
`RecalculateRatsnest()` and another enumeration poisons the swig layer
progressively; the third round raises `SwigPyObject is not iterable` out of
`board.GetTracks()` itself, losing the whole twenty-minute routing run.

**It refuses to save a worse board.** The unconnected count is taken before and
after, and:

```python
if after > before:
    raise RuntimeError(
        "pruning broke %d connection(s) - board not saved. Removing a track "
        "whose end connects to nothing cannot disconnect anything, so this "
        "means the dangling test and the ratsnest disagree." % (after - before))
```

That message is the important part. The check does not merely refuse the change;
it says what the refusal implies about the two mechanisms involved.

If dangling ends survive the two-round budget, they are reported and left:

> that is the router laying copper that starts nowhere, not copper to be trimmed

Two details make the pass correct rather than merely careful. Poured nets are
skipped — GND by name as well as by looking for a zone, because at this point in
the pipeline `zones.py --strip` has emptied the board, `GetAreaCount()` is zero,
and every ground stitching via (which by design touches no track) would be
offered to the test. And vias are only tested once the round's tracks are gone,
because a via's danglingness is not knowable until then; the earlier version
asked whether a via was held by a track it had already condemned.

## 10. The layer report measures excursions, not segments

`report_layers` proves the ground-plane rule held, in numbers, after the fact.
Cost shaping makes long bottom-layer runs expensive rather than impossible, so
the only honest check is measurement.

It joins bottom-layer segments of the same net that share an endpoint —
union-find over `(net_code, x, y)` — and prints both the longest joined
excursion and the longest single segment, then lists every excursion over the
6.0 mm limit as `BOTTOM HAUL`.

**Would have caught:** what a per-segment check cannot see. On the table display
the longest bottom **segment** is 18.95 mm and the longest contiguous
**excursion** is 30.50 mm. Mitring cuts each corner into three pieces, so a
crossing arrives as several tracks; the slot in the ground plane is the
excursion, and half the violations were invisible.

Printing both numbers is deliberate: if the two diverge sharply again, it is
visible without anyone having to suspect it.

This check **does not refuse to save**. By the time a bottom run is that long the
top layer has already refused the connection, and the alternative to a long
crossing is no connection at all. It is a report to a human, and the exit code
tracks unreachable pads instead.

## 11 and 12. The bridge merge: all-or-nothing, and real distances

`merge_bridges.py` finds two crossings of the same net separated by a short
top-layer hop, and moves the hop down so one bridge replaces two.

**All-or-nothing.** The full replacement track list is built first, and the first
segment with no room underneath sets `planned = None` and abandons that merge
entirely.

> Moving part of a chain down and removing the vias anyway would leave the net in
> two pieces - which is what happened the first time this ran: eight segments had
> nowhere to go and their vias were deleted regardless.

A blocked merge prints `has no room underneath, left alone` and the other merges
still proceed.

**Real segment-to-segment distance.** `bottom_is_clear` computes the true closest
approach between two segments rather than testing bounding boxes.

> A bounding-box test was tried first and rejected eight perfectly good moves: a
> diagonal 45 degree segment has a box far larger than the copper in it, so two
> tracks that pass 2 mm apart look as though they overlap.

Vias are handled separately in that loop, and the comment says why:
`PCB_VIA.GetWidth()` needs a layer argument on KiCad 10 and asserts without one.

The pass also prints a census — signal vias, top copper, bottom copper — before
and after, so the effect of the change is always on screen. The recorded run:
86 signal vias to 58, top copper 2023 to 1993 mm, bottom 94 to 124 mm.

## 13. A straightened chain must be shorter

`straighten.py` replaces grid staircases with single 45 degree diagonals. Its
acceptance test is one comparison:

```python
pulled = straighten_chain(points, layer, net, occ, extra)
if len(pulled) >= len(points):
    continue
```

A chain is only swapped when the result has strictly fewer points. Everything
else is left exactly as the router made it.

Two more constraints in that script are worth reading as checks in disguise:

- **It asks the router's occupancy grid, not its own geometry.** Three earlier
  attempts measured clearance themselves on the finished copper and each
  produced a board with shorts — 39, 39 and 41 DRC violations. Reimplementing
  DRC is its own project and getting it 95 per cent right is worthless.
- **Original endpoint positions are kept exactly.** The grid is 0.1 mm, so a
  point snapped to a cell and converted back can move by half a cell. Writing
  the rounded coordinates back left 34 nets unconnected. Any endpoint that
  survives straightening is written at the position it came from.

It also runs after routing rather than during, because straightening a net as it
was routed took corridors the later nets needed and finished with five
unreachable pads.

## 14. The board still has a GND net

```python
def require_gnd(text):
    """KiCad 10 boards reference nets by name only; there is no numeric table."""
    if '(net "GND")' not in text:
        sys.exit("no pad references the GND net in this board")
```

Small, but it is the guard on a text-editing script. `zones.py` writes both
ground pours by appending S-expression text, and a pour naming a net that no pad
references would load cleanly and connect nothing.

## 15. ERC, DRC and schematic parity, last

`verify.sh` is POSIX `sh` with `set -eu`, so any non-zero exit stops it.

```sh
kicad-cli sch erc --severity-all --exit-code-violations ...
kicad-cli pcb drc --severity-all --schematic-parity --refill-zones --save-board \
                  --exit-code-violations ...
```

Three flags carry weight:

| Flag | Why |
|---|---|
| `--severity-all` | warnings count, not only errors |
| `--exit-code-violations` | violations become a non-zero exit, so it can gate |
| `--schematic-parity` | the board is checked against the schematic, which is how a field mismatch or a pad with no net is found |

**This stage writes the board.** `--refill-zones --save-board` is how the pours
get filled at all — `zones.py` writes them unfilled and says so. Anyone treating
verify as read-only will be surprised by a changed board file, and by
`design.pour_islands()` returning nothing until it has run.

---

## What stops the pipeline and what only reports

This distinction is easy to get wrong when reading the scripts, and the exit
codes are not uniform.

| Situation | Board written? | Exit |
|---|---|---|
| Block overlap, margin, off-board | no — never loaded | 2 |
| Courtyard overlap or edge miss | **no** | 2 |
| Footprint missing or not placed | **yes** | 1 |
| Netlist node with no pad | no | `RuntimeError` |
| Board not clean before routing | no | `sys.exit` |
| Unreachable pads after routing | **yes** | 1 |
| Bottom hauls over the limit | **yes** | tracks unreachable pads only |
| Pruning broke a connection | no | `RuntimeError` |
| Dangling ends survived two rounds | yes | printed, not fatal |
| ERC violation | no — `set -eu` stops the script before DRC runs | non-zero |
| DRC violation | **yes** — `--save-board` wrote it before reporting | non-zero |

The pattern: a check refuses to save when the bad output would be **misleading**
— a board that looks placed but has parts on top of each other, or a board whose
copper was trimmed into disconnection. It reports and saves when the bad output
is **honest and useful** — a routed board with two unreachable pads is worth
having and worth looking at.

## The ordering principle

Each check is placed as early and as cheaply as it can be made to run, and as far
ahead of the expensive stage as it will reach. What each one costs, and what it
stands in front of:

| Check | Cost | Sits ahead of |
|---|---|---|
| Preview page | seconds, board loaded but never saved | everything |
| Block rectangles | milliseconds, board not loaded at all | placement |
| Courtyards and edges | seconds, after placement | 20 minutes of routing |
| Netlist comparison | seconds, one `kicad-cli` export | the netlist import |
| Clean-board guard | instant | 20 minutes of routing |
| Prune audit | seconds | the save |
| DRC | ~60 s | the fabricator |

The 1,200-second router is what the whole ordering is arranged around. Any check
that can be made to run before it should be.

## Known gaps

State these plainly rather than implying the set is complete.

- **`check_netlist.py` is not in `verify.sh`** and has no entry in the pipeline
  table in `design.toml`, though the schematic stage's note names it. A reader
  following the table alone will skip it.
- **Nothing checks that a stage was run in the right order.** Two guards catch
  one ordering mistake each, and only as a side effect: the router refuses a
  board that still carries copper, and `require_gnd` refuses to pour before the
  netlist import has put a GND net on the board. Nothing else notices. The two
  sources even disagree on the order — the spec has the preview page drawn
  before placement writes anything, while the pipeline table in `design.toml`
  lists `preview` after `place`, and no script settles it.
- **The fabrication outputs are gated by DRC, not by a check of their own.**
  `fab.py` runs `kicad-cli pcb drc` at error severity before it writes any of the
  package and stops on a single error, so a package can only exist for a board
  that passes — unless `--skip-drc` is passed. Nothing inspects the gerbers
  themselves after they are written.
- **`design.toml` is not read by any script.** Nothing imports `lib/config.py`;
  every constant the file lists is still duplicated in a module, and the file's
  own header says the opposite — "The scripts read this file; they do not carry
  their own copies of these numbers any more." Nothing checks that the two
  agree, and the pipeline's
  own history — a bottom edge of 150.0 kept in `zones.py` after the board grew to
  172.0, which left both radio sockets and both antenna areas outside the ground
  plane — is a story about exactly that kind of drift.
