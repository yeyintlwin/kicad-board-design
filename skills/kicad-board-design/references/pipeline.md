# The pipeline

A board here is built by running a sequence of scripts, each one reading the
board file the previous one saved. There is no build system, no in-memory
pipeline object and no interactive editing. The `.kicad_pcb` file on disk is the
interface between stages.

**The commit hashes in this file name a history this repository does not carry.**
This method and its boards were extracted from the project they were built in,
and that project's git history did not come with them; the hashes are here as
provenance for where each measurement came from, not as something to look up.

Everything below was read from `examples/base-station/` at commit `f0b9cab`.
Where a document in the repository disagrees with the code, the code is what is
reported and the disagreement is named.

Every number describing the *board* — track counts, DRC results — is that
commit's. The commit after it, `4d0765a`, stripped all copper off the board on
purpose to start the routing again, so the board on disk now carries no tracks,
no vias and no zones. The scripts are unchanged between the two. `4d0765a` also
added `ROUTING-LOG.md`, one row per routing change with what it did and whether
it was kept, so that the numbers already tried are not tried again.

---

## The two properties the whole method rests on

**The board file is the interface.** Every stage does `LoadBoard`, changes
something, `SaveBoard` — or, in two cases, edits the file as text. Nothing is
passed between stages in memory. This is what makes it possible to stop after
any stage, open the board in KiCad, look at it, and resume.

**Every stage is idempotent.** Running a stage twice produces the same board as
running it once. Each script says so in its own words:

| Script | Its own claim |
|---|---|
| `make_libraries.py` | "deterministically, so re-running produces byte-identical files" |
| `make_schematic.py` | "every UUID is derived from the thing it names" |
| `import_netlist.py` | "a re-runnable build step, not a one-shot" |
| `place_board.py` | "every position is absolute, so running it twice produces the same board" |
| `zones.py` | "a re-run deletes exactly those and regenerates them, which keeps the board a pure function of the scripts" |

Without idempotence, "re-run only the stages the table names" would be unsafe —
a partial re-run would leave residue from the run before. It is also what keeps
the committed board diff readable: a real change shows up as only that change.

---

## Which interpreter

`pcbnew` ships only inside KiCad, so most stages must run under KiCad's own
Python, not the system one:

```sh
KIPY="$LOCALAPPDATA/Programs/KiCad/10.0/bin/python.exe"
KICAD_CLI="$LOCALAPPDATA/Programs/KiCad/10.0/bin/kicad-cli.exe"
```

| Needs KiCad's Python | Runs on any Python 3.11+ |
|---|---|
| `import_netlist.py`, `place_board.py`, `preview_layout.py`, `route_board.py`, `route_between.py`, `straighten.py`, `merge_bridges.py`, `zones.py`, and all eleven side tools | `make_libraries.py`, `make_schematic.py`, `check_netlist.py`, `fab.py` |

`zones.py` does not import `pcbnew` itself — it edits the board as text — but it
imports `place_board` for the board frame, and that pulls `pcbnew` in. Run it
under KiCad's Python like the rest.

`check_netlist.py` needs no `pcbnew` but does shell out to `kicad-cli`.

---

## The full run, from nothing

```sh
KIPY="$LOCALAPPDATA/Programs/KiCad/10.0/bin/python.exe"
cd examples/base-station

python  scripts/make_libraries.py          # symbols + socket footprints
python  scripts/make_schematic.py          # the .kicad_sch
python  scripts/check_netlist.py           # gate: exits non-zero on any difference
"$KIPY" scripts/import_netlist.py          # schematic -> board: footprints, nets, pads
"$KIPY" scripts/place_board.py             # blocks, outline, silkscreen
"$KIPY" scripts/preview_layout.py          # optional: the layout as a web page

"$KIPY" scripts/zones.py --strip           # required before routing
"$KIPY" scripts/route_board.py             # TWENTY MINUTES

"$KIPY" scripts/merge_bridges.py           # crossings that should have been one
"$KIPY" scripts/straighten.py              # saw teeth out of the finished copper
"$KIPY" scripts/zones.py                   # write the two ground pours, unfilled
sh      scripts/verify.sh                  # ERC, DRC, zone refill
```

Merge before straighten, because that is the order the committed board was
actually built in: `merge_bridges.py` landed in commit `d778a5c` and
`straighten.py` in `f0b9cab` after it. Neither script says which comes first —
both end by printing "next: scripts/zones.py, then scripts/verify.sh" — so the
git history is the only evidence there is. It is also the order that makes
sense: merging moves a top-layer hop down onto the bottom layer and deletes two
vias, which changes what there is to straighten, whereas straightening only
redraws a chain between two points that do not move.

Most of these take `--dry-run`: `import_netlist.py`, `merge_bridges.py` and
`straighten.py` all report what they would do and write nothing.

To see the layout page:

```sh
python -m http.server 8347 --directory build
```

---

## The stages

Ten stages are declared as data in `design.toml` lines 183–261 — one
`[[pipeline]]` table each, carrying `name`, `run`, `seconds`, `settings`,
`invalidates` and `note`. The table is readable by a tool and by a person
without opening a Python file.

| # | Stage | Command | Owns | s |
|---|---|---|---|---|
| 1 | libraries | `make_libraries.py` | `base-station.kicad_sym`, `XIAO_Socket.kicad_mod`, `W5500_Socket.kicad_mod` | 2 |
| — | *(gate)* | `check_netlist.py` | nothing — a net/pin table on stdout, and an exit code | ? |
| 2 | schematic | `make_schematic.py` | `base-station.kicad_sch` | 5 |
| 3 | netlist | `import_netlist.py` | footprints on the board, nets, pad bindings | 20 |
| 4 | place | `place_board.py` | positions, groups, outline, graphics | 10 |
| 5 | preview | `preview_layout.py` | `build/layout-preview.html` — never the board | 3 |
| 6 | route | `route_group.py "<block>"`, once per block | that block's tracks and vias | 200 |
| — | *(trial)* | `route_group.py "<block>" --dry-run --set N=V` | nothing — the same route, reported and thrown away | 200 |
| — | *(look)* | `preview_routes.py "<block>"` | `build/routes-<block>.html` — never the board | 2 |
| 6b | route all | `zones.py --strip && route_board.py` | tracks, vias, stitching, the whole board at once | **1200** |
| 6c | between | `route_between.py` | whatever is still in two pieces, once every block is finished inside itself | ? |
| 7 | shape | `merge_bridges.py` | via pairs deleted, hops moved down | 1 |
| 8 | stitch | *inside `route_board.py`* | ground vias | 0 |
| 9 | pour | `zones.py` | two unfilled GND zones | 3 |
| 10 | verify | `verify.sh` | `fabrication/reports/erc.txt`, `fabrication/reports/drc.txt`, **and the board** | 60 |
| 11 | package | `fab.py` | the JLCPCB order package in `fabrication/`: gerbers, drill, BOM and placement file | ? |

**The 1,304 s total covers the ten stages `design.toml` declares** — libraries,
schematic, netlist, place, preview, route, shape, stitch, pour, verify — and of
that, routing is 1,200, or ninety-two per cent. About 22 minutes. Six rows sit
outside that total: the per-block `6 route`, its trial and its look — which are a
different way of spending the same 1,200 — and the gate, `6c` between and
`11` package, which carry a `?` because no measurement of them exists anywhere.

**Treat those numbers as budgets, not measurements.** Only two are corroborated
anywhere outside `design.toml`. The router's twenty minutes appears in
`merge_bridges.py` ("the router takes twenty minutes") and in a commit message
("twenty minutes to find out whether a number is right"). The shape stage's one
second is a rounded-up version of a measured 0.6 seconds. The other eight
figures exist in that one file and nowhere else. The gate's cost is not written
down anywhere at all, which is why the table says `?` rather than guessing: it
is one `kicad-cli` netlist export plus a dictionary comparison, so it is short,
but nothing in the repository says how short. `route_between.py` and `fab.py` are
in the same position, and both are new to this table: neither has ever been
timed, and `fab.py` is bounded below by the DRC run it does first.

### What each stage actually does

**1. libraries.** Reads nothing but its own geometry constants, taken from
Seeed's dimensioning DXF. Writes three library files: the project symbol library
and the two socket footprints.

It names schematic, netlist and place in `invalidates`, and not route. That
saves nothing in practice — place invalidates route, so a library change costs a
re-route through the chain anyway — and the reason to write it this way is that
`invalidates` is meant to record what each stage *directly* affects. Let the
closure do the transitive work; a stage that lists everything downstream of it
by hand is a stage whose list goes stale on the first edit.

**Gate: check_netlist.** Not listed as a stage, though the schematic stage's
note names it. It exports the netlist with `kicad-cli`, compares it against
`make_schematic.NETS` in both directions, and exits non-zero on any difference.
It catches what ERC cannot — ERC passing only means nothing contradicts itself.
It has earned its place once already, on a rotation sign that swapped both pins
of every rotated two-terminal part while ERC stayed clean. A reader following
the pipeline table alone would skip it. Do not.

**2. schematic.** Generated from a net table. Every net is a global label on a
short pin stub; no net is drawn as a wire between two pins, because two wires of
different nets crossing at a coincident point are silently one net in KiCad and
no ERC rule catches it.

**3. netlist.** The second largest thing the method had to reinvent, after the
router itself — 510 lines against `route_board.py`'s 1,544 — and the reason is a
missing binding rather than a design choice: KiCad 10's swig bindings expose
neither `NETLIST` nor `BOARD_NETLIST_UPDATER`, so "Update PCB from Schematic"
cannot be driven headlessly. `import_netlist.py` is the stand-in.

It is re-runnable without scrambling a placed board. Existing footprints keep
position, orientation and layer — `sync_footprints` saves an anchor of
`GetPosition()`, `GetOrientation()` and `IsFlipped()` before removing the old
footprint, and restores those three after adding the new one. Surviving nets
keep their net codes, so routed tracks survive.

Its docstring also promises lock state, and the code does not deliver it: there
is no `SetLocked` anywhere in the file, so a footprint that was locked comes back
unlocked from the reload path. Nothing on this board is locked, so it has not
bitten yet. Read the anchor, not the docstring.

One subtlety: footprints from the project's own library are reloaded from disk on
every run, even when the library id has not changed. Stock KiCad footprints are
kept as they are. A board embeds its footprints, so a library fix reaches the
board only through this reload — that cost a debugging round when the DC jack's
"+ CENTRE" note was moved off pad 1 in the library and the board went on printing
it in the old place.

**4. place.** Components are declared inside functional blocks and positioned
from the block's corner; each block becomes a real KiCad group on the board, and
the router later reads block membership back off those groups rather than
keeping its own copy.

The stage refuses to save on any failure, and checks the cheap thing first:

| Check | When | Cost |
|---|---|---|
| block overlaps, M3 clearance, side margin | before `LoadBoard` is called at all | milliseconds |
| courtyard overlaps, edge parts | after placement, before save | seconds |
| DRC | stage 10 | 60 s |

`check_layout()` is the first line of `main()`, and anything it returns makes
`main()` exit 2 before `LoadBoard` is reached. Its reason
is written into the file: a DRC round trip takes a minute and reports the
symptom, this reports the cause in milliseconds. The first version of this
layout had four block overlaps and every one of them arrived as a handful of
confusing courtyard violations between parts that had nothing to do with each
other.

The stage writes the board twice — `SaveBoard` through `pcbnew`, then
`write_graphics()` re-opens the file as text and replaces every graphic. A reader
who assumes `pcbnew` is the only writer will be surprised by a file that changed
after `SaveBoard` returned.

**5. preview.** A deliberate side branch. It invalidates nothing, never touches
the board, and writes one HTML page. Its reason: a KiCad render is the last
artefact in the pipeline, which makes it the most expensive place to discover
that a block is in the wrong corner. This page is the first.

It is not a mock-up — the geometry comes from `place_board.BLOCKS` and the part
outlines from the real footprints' `F.Cu` courtyards after rotation, and it runs
the same overlap checks `place_board` runs. So the page can be argued with. It
is the one stage whose purpose is to stop later stages from running.

**6. route.** Two commands, and the strip is not optional — the router refuses
to start on a board that still carries copper:

```
board still carries 797 tracks/vias; run `scripts/zones.py --strip` first
```

The count is whatever is on the board — 797 is the routed board at `f0b9cab`,
605 track segments and 192 vias, which is also what `ROUTING-LOG.md` records the
strip as having removed.

The reason is a KiCad defect. Removing tracks through `BOARD.Remove()` and then
re-enumerating the board hands back undowncast swig pointers for everything
afterwards — even `FOOTPRINT.Pads()` stops working. So copper comes off as text,
before `pcbnew` is opened.

Inside the twenty minutes, `main()` runs a fixed sequence: load, require clean,
collect pads, group by net (skipping `unconnected-` and `GND`), build the
occupancy grid, escape the connector, pass 1 routing inside each block, pass 2
between blocks, manual routes, stitching, prune dangling, report layers, save.
It returns exit code 1 if any pad was unreachable.

The last three — stitching, pruning and the layer report — run on a board that is
already routed, which makes them the candidates for stages of their own. Two of
them would lift out cleanly: `prune_dangling()` and `report_layers()` take the
board and nothing else. Stitching would not, and the reason is under "Where the
table is behind the code" below.

**7. shape.** `merge_bridges.py` exists specifically to break out of the
twenty-minute loop, and says so: "Because it takes seconds and the router takes
twenty minutes. Re-routing the whole board to find out whether a cost constant
is right is the wrong loop to be in — the routing was not what needed fixing."

It reads the board once, computes the whole plan in Python, then edits once and
saves. That shape is forced by the same swig defect: `board.Remove()` followed by
another `board.GetTracks()` returns a bare `SwigPyObject` and the second pass
dies.

**Straightening.** `straighten.py` takes the saw teeth out of finished routing.
A grid search turns by stepping — right, down, right, down — and mitring each of
those corners decorates the staircase instead of removing it. Half the segments
on the routed board were shorter than 0.6 mm and 155 of them were a single
0.1 mm grid step. The rule it enforces: if a track turns, the turn is one 45
degree diagonal. Result, from the commit: 710 signal segments down to 605 over
36 chains, DRC errors 0 to 0, DRC warnings 1 to 2. The extra warning is the
0.1237 mm neck where two `+5V` tracks meet — so straightening did not arrive
free. A shorter path pulls two tracks of the same net together at the join, and
the connection-width rule notices. The board no longer carries it: the DRC
report is at zero violations today, and the current state is the table below.

Two things about it are worth carrying:

- It runs *after* routing, not during. Straightening each net as it was laid was
  tried and left five pads unreachable — a diagonal cuts across a corridor an
  L-shaped path would have left open, so every net straightened early took the
  space a later one needed.
- It rebuilds `route_board`'s own occupancy grid, minus the net being worked on,
  and asks it the same question the search asks. Three earlier attempts measured
  clearance themselves on the copper and produced 39, 39 and 41 DRC violations.
  Reimplementing DRC is not a small job and getting it 95 per cent right is
  worth nothing.

**This stage is not in the pipeline table.** `design.toml` has no `straighten`
entry, and no stage's `invalidates` mentions it. See "Where the table is behind
the code" below.

**8. stitch.** Not a script. It is `add_stitching_vias()` inside the router, and
it is described under "Where the table is behind the code" below, because the
reason it is not a stage is the interesting part.

**9. pour.** `zones.py` writes both ground pours as S-expression text, not
through the zone API. Every zone it writes carries a `BS_` name, and a re-run
deletes exactly those and regenerates them — which is what keeps the board a
pure function of the scripts.

It writes the pours **unfilled**. The script says so on the way out: "zones are
unfilled; scripts/verify.sh fills them."

**10. verify.** ERC, then DRC with schematic parity. It is not read-only:

```sh
kicad-cli pcb drc --severity-all --schematic-parity \
                  --refill-zones --save-board --exit-code-violations
```

`--refill-zones --save-board` means the last stage in the pipeline writes the
board. Anyone treating verify as a reporter will be confused when the file
changes, and when pour-island queries return nothing before it has run —
`lib/design.py`'s `pour_islands()` reads filled polygons out of the
board text and says so itself: "only meaningful after the zones have been
filled".

Both reports go to `fabrication/reports/`, not to `reports/`. There is no
`reports/` directory; `build/` is where the preview page and the renders live.

Current state of the board, read out of `fabrication/reports/erc.txt` and
`fabrication/reports/drc.txt` after a fresh `verify.sh` — not from a summary of
them, and reproducible by running it:

| Report heading | Count | What |
|---|---|---|
| ERC messages | 0 errors, 0 warnings | clean |
| DRC violations | 0 | clean — the 0.1237 mm `+5V` neck and the D3/C2 silkscreen overlap that earlier reports carried are both gone |
| unconnected pads | 0 | clean — the two `BS_` ground pours are joined |
| Footprint errors | 7, all warnings | `extra_footprint` on the four M3 holes and the three fiducials — board-only parts with no schematic symbol, so parity has nothing to match them against |

Every check on the copper is clean, and verify.sh still does not reach its own
`== clean ==`. The seven board-only footprints are the only thing left, they are
warnings rather than errors, and `--severity-all --exit-code-violations` makes a
warning a non-zero exit exactly like an error — so `set -eu` stops the script on
the line before. A non-zero exit from verify means read the report; it does not
mean the board is broken.

---

## Side tools

Eleven scripts in `examples/base-station/scripts/` are not stages. None of them
appears in `design.toml`, none has a budget, and none belongs in a from-nothing
run. Each exists because one particular thing goes wrong often enough to deserve
a command.

| Tool | What it owns | Reads | Writes the board |
|---|---|---|---|
| `rip.py` | named nets taken off the board; `--box l,t,r,b` confines it to one block's rectangle | the board | yes, and it has **no `--dry-run`** |
| `connect.py` | one connection between two named pads, and stop; `--list` ranks what is left in a block | the board, `route_board`'s search and grid | yes |
| `draw_bus.py` | copper along waypoints you chose yourself, every cell checked before it lands | a bus file, the board | yes |
| `widen.py` | the supply tracks, at all the width the board still has room for | the board | yes |
| `prune.py` | copper whose end connects to nothing, deleted | the board, KiCad's connectivity engine | yes |
| `place_parts.py` | a named handful of footprints moved, and nothing else | its own `PLACE` table, the board | yes |
| `models3d.py` | the 3D bodies the footprints' libraries carry, onto a board already built | the footprint libraries, then the board | yes |
| `stitch.py` | a ground via lattice, on a board that has none yet | the board | yes |
| `map_layer.py` | one layer printed as a picture, one character per `--step` millimetres | the board | no |
| `replicate_block.py` | a repeated block's copper copied onto its twin | the board | yes |
| `compare_blocks.py` | two blocks reported as IDENTICAL, or every segment that differs | the board | no |

Every one of them takes `--dry-run` except `rip.py`, `map_layer.py` and
`compare_blocks.py`. The last two need none — they write nothing at all. `rip.py`
needs one and does not have it: it loads the board, removes what matches, and
saves in the same run.

Two of these carry a hazard worth naming here rather than in a footnote:

**`rip.py` without `--box` rips the net off the whole board.** The flag is
optional in the argument parser (`box = None`, and `inside()` returns `True` for
every item when it is `None`), and it should not be. A power net does not belong
to a block: `+3V3` has pads in ETHERNET and pads in 3V3 LDO. `route_group.py`
always passes one, computed from `place_board.BLOCKS` — copy that habit. Inside a
box, only track with **both** ends in the rectangle is removed, which is the
copper the block owns, and which is also why a change can leave a stub outside it
that only `prune.py` finds.

**`connect.py --rip` takes no box and ignores `--dry-run`.** Its removal branch
saves the board unconditionally before either flag is consulted. It is a
by-hand-routing convenience — "take that net off again, I have changed my mind" —
and not a tool to point at a board you want to keep.

`draw_bus.py` is the one whose reason for existing is not obvious. A\* is the
right tool for a crowded block, where the detours are real. It is the wrong tool
for an empty layer: with nothing to route around, thousands of part-paths cost
the same and the search floods instead of going anywhere. Six SPI signals asked
to cross an empty `B.Cu` spent twenty million cells and five gigabytes and drew
nothing. So the answer is supplied instead of searched for — a list of nets and
the points each track passes through — and every cell is checked against the
router's own occupancy grid before anything lands. The whole bus is refused if
one cell is not free, which is what makes drawing by hand practical: a wrong
waypoint costs two seconds.

---

## What a change forces

From the `invalidates` fields. `config.affected_by()` closes the chain
transitively and returns the stages in the order they must run.

```sh
"$KIPY" ../lib/config.py design.toml            # the whole pipeline
"$KIPY" ../lib/config.py design.toml routing    # "I changed this, what do I re-run"
```

| Change | Re-run, in order | Real cost |
|---|---|---|
| `[shape]` | shape → pour → verify | 64 s |
| `[stitching]` | stitch → pour → verify | **63 s declared, 1,263 s in fact** |
| `[routing]`, `[rules]`, `[order]` | route → shape → stitch → pour → verify | 1,264 s |
| `[board]` | place, preview → route → shape → stitch → pour → verify | 1,277 s |

`preview` invalidates nothing, on purpose.

Every row above was produced by running the command. There is no row for the
libraries stage, because there cannot be one: `affected_by()` takes a *settings
section*, and `libraries` is a stage whose `settings` list is empty. Asking for
it prints `nothing depends on [libraries]`. Editing `make_libraries.py` means
reading the `invalidates` chain by hand — schematic, netlist, place, and route
through place — which is 1,301 s, everything except the 3 s preview.

---

## Changing a board that is already routed

Everything above describes building a board from nothing. That is the rarer job.
The common one is a board whose copper is finished and hand-tuned, where a
handful of parts changed — and running the from-nothing sequence on it destroys
the work.

The two commands that clear copper are not interchangeable, and only one of them
appeared anywhere in this document before:

| Command | What it removes | What survives |
|---|---|---|
| `zones.py --strip` | every `BS_` zone, then every top-level `(segment`, `(arc` and `(via` block in the file | footprints, graphics, nets, groups |
| `zones.py --no-pours` | the two `BS_` ground pours only | every track and via, including the ground stitching |

Both start the same way: `main()` (`zones.py:210`) calls
`strip_generated_zones()` on the file text, which deletes every zone carrying the
`BS_` name prefix. `--strip` then loops `strip_blocks()` over `segment`, `arc`
and `via`, writes, and **returns at line 237** — before `require_gnd`, before the
pour polygon is computed, before anything is written back. A board that has been
stripped has no copper and no zones on it at all.

`--no-pours` runs the whole of the rest of `main()` with the pour list empty
(`blocks = [] if no_pours else [...]`, line 248), so the file is rewritten with
its tracks and vias untouched and no ground plane on either face. The script
says so on the way out, in capitals.

### The sequence

| | Command | Run it when | Reads | Writes |
|---|---|---|---|---|
| 0 | `import_netlist.py` | the schematic changed | `.kicad_sch` via `kicad-cli`, the board | footprints, nets, pad bindings |
| 1 | `place_parts.py` | a part was added, removed or moved | the `PLACE` table, the board | position and rotation of the listed refs, nothing else |
| 2 | `route_group.py "<block>" --dry-run` | always, first | the board | nothing |
| 3 | `route_group.py "<block>"` | to redraw the block | the board, `place_board.BLOCKS` | that block's tracks and vias |
| 4 | `route_between.py --only "<net>"` | a changed net has pads outside the block | the board | tracks and vias joining that net's islands |
| 5 | `merge_bridges.py` | the new copper dives more than once on one net | the board | via pairs deleted, hops moved down |
| 6 | `prune.py` | a removed part left a stub | the board, KiCad's connectivity engine | dangling tracks and vias deleted |
| 7 | `zones.py` | always, after any copper change | the board text, `place_board`'s frame | both pours, rewritten unfilled |
| 8 | `verify.sh` | always, last | the schematic and the board | the reports **and the board** — it refills the zones |

Rows 0 to 7 need KiCad's own `python.exe`. Row 8 is POSIX `sh` driving
`kicad-cli`, and takes `KICAD_CLI` from the environment.

**Every row is its own process, and that is not a style choice.** On KiCad
10.0.3 a `BOARD.Remove()` followed by any further read of the board hands back
undowncast swig pointers — `board.GetTracks()` itself eventually raises
`SwigPyObject is not iterable`. So removal and routing cannot share an
interpreter. `route_group.py` spawns `rip.py` as a subprocess for exactly this
reason (`route_group.py:299-302`), and `prune.py --dry-run` reports and then
*refuses to also prune in the same run*, telling you to run the command twice
(`prune.py:42-47`).

**`route_group.py` saves the board and then reports failure.** The save is at
line 421-422; the whole/broken tally that decides the exit code is computed at
lines 429-439 and returned at line 457. A non-zero exit means a net came out in
more than one piece — on a board that has already been written. Read the table,
do not read the exit code alone.

### The router cannot see a zone, so taking the pours off is optional

This is worth stating because the natural assumption is the opposite one: that
copper poured over the board must be in the router's way, and has to come off
before anything is redrawn. It is not, and it does not.

- `stitching.read_geometry()` (`lib/stitching.py:40`) walks `board.GetTracks()`.
  That returns `PCB_TRACK` and `PCB_VIA` items. Zones are not tracks and never
  appear.
- `route_board.build_occupancy(pads)` (`route_board.py:496`) is handed a pad
  list. It blocks the board edge from `BOARD_L/T/R/B`, blocks
  `ANTENNA_RULE_AREA` — a module constant, not a zone read off the board — and
  then stamps pad halos. It never opens a zone.
- `stitching.build_occupancy()` (`lib/stitching.py:79`) calls that, then lays the
  track and via list on top. Still no zone.
- The only `board.GetArea()` call in the router is in `prune_dangling()`
  (`route_board.py:1757`), and the only other one in the whole script directory
  is the mirror of it in `prune.py:52`.

So `zones.py --no-pours` buys three things, none of them correctness:

1. **Honesty.** The `filled_polygon` blocks in the file describe the copper as it
   was when the zones were last filled. Change a track and they are wrong.
   Nothing downstream is misled by that in this flow, but a person looking at the
   board is.
2. **File size and load time.** The two filled pours are the bulk of the
   `.kicad_pcb`, and every `LoadBoard` and `SaveBoard` carries them.
3. **Legibility.** Copper being worked on is easier to see against bare board.

And it costs one thing. `prune_dangling()` builds its skip set as
`{GND_NET} | {every poured net's name}`. With the pours gone, the second half is
empty. On these two boards that changes nothing, because GND is skipped by name
regardless and GND is the only net either board pours. On a board that pours a
second net — a supply plane, say — pruning with the pours off would offer that
net's copper to `TestTrackEndpointDangling`, which has no way of knowing a pour
was going to cover it. **Put the pours back before pruning.**

### What must never run on a finished board

**`place_board.py`.** `main()` calls `place_footprints()`, which reaches
`lib/layout.py:198-200` and does `SetPosition()` and `SetOrientationDegrees()` on
every footprint named in `BLOCKS`; `add_mechanical()` does the same to the four
M3 holes and the three fiducials. Nothing in either file removes a track. The
result is not a board that fails — it is a board where pads have moved out from
under copper that has not, so tracks end in the middle of nowhere and the
connectivity engine quietly disagrees with the schematic. There is a second cost:
the base station's `place_board.py` never calls `layout.strip_groups()` — only
the table display's does — so each run adds a fresh `PCB_GROUP` per block. The
board on disk already carries `5V BUCK` and `INDICATORS + SETUP` twice.
`place_parts.py` exists for this case and says so in its own docstring.

**`route_board.py`.** `require_clean_board()` (`route_board.py:444`) counts
`board.GetTracks()` and exits on any non-zero result, with a message naming
`zones.py --strip` as the fix. Taking that advice on a hand-tuned board throws
the board away.

**`zones.py --strip`.** Legitimate only immediately before a full
`route_board.py` run.

**`import_netlist.py --restage`.** Without the flag, `fresh = set(added)` — only
genuinely new footprints go to the staging strip, because `sync_footprints()` has
already restored position, orientation and flip for everything it reloaded. With
the flag, `fresh = set(footprints)` (`import_netlist.py:496`) and every footprint
on the board is moved, rotated to zero and unflipped. The comment above that line
records what it cost the first time: the barrel jack and all three module
sockets, every one of them routed.

**`stitch.py`.** Not idempotent, and the numbers are measurable rather than
argued. The committed board carries 72 GND vias, which is 18 clusters of four at
the 18 mm lattice pitch. `stitch.py --dry-run` on that same board reports
22 clusters placed, 8 points skipped, 88 vias. Comparing the positions it would
choose against the vias already on the board: **all 72 existing vias sit exactly
on points it asks for again, and 16 of its 88 are new.** The reason is
`via_fits()` (`route_board.py:642`), which treats a cell whose owner is the net
doing the asking as free — a GND via does not block a GND via. The standalone
script is a lattice pass for a board that has none.

**`straighten.py`** is not forbidden, but it has no way to be aimed. Its only
argument is `--dry-run` (`straighten.py:193`); it takes the net list as every
non-GND net on the board (`straighten.py:203`), and it finishes by removing every
non-GND `PCB_TRACK` and re-adding the whole set from its in-memory list. Chains
it did not shorten come back at their original coordinates, so the copper is
unchanged in shape — but the operation is board-wide by construction. Run it
deliberately, on the whole board, or not at all.

### The hole in this: per-block stitching cannot be regenerated

If ground vias inside one block are lost, there is no command that puts them
back. The three-pass stitching — a return via beside each signal via, a tie for
each ground pad that has no via near it, then the lattice over what is left — is
`add_stitching_vias()` inside `route_board.py`, and it consumes two things only
a live routing run has: the occupancy grid as every routed net has mutated it,
and `SIGNAL_VIAS`, a module global appended to inside `emit()`. The standalone
`stitch.py` reproduces the lattice pass only, takes no bounding box, and would
duplicate the lattice that is already there.

The remedies are hand-placing the vias in the pcbnew GUI, or a full strip and
re-route. Neither is good, and naming that is better than implying a command
exists.

The ordinary per-block flow does not create this situation. `route_group.py`
builds its net list from `links()` (`route_group.py:115`), which filters
`p["net"] != GND` at line 125, and that same list is what it hands `rip.py`. GND
is never in a rip that the pipeline generates. **Adding it by hand is what
creates the hole.**

### Two questions this does not answer

**Can a stale filled pour mislead a DRC run?** In this flow, no: `verify.sh`
always passes `--refill-zones`, so the fill is rebuilt before any violation is
reported. The claim that *nothing* reads fill data is too strong, though — two
things in the repository do. `lib/design.py`'s `pour_islands()` parses
`filled_polygon` blocks out of the board text, and the standalone
`design.py <board.kicad_pcb>` summary calls it; `lib/stitching.py`'s
`orphan_islands()` does the same, and the **table display's** `stitch.py` calls
it to find pour fragments with no via in them. Neither is reachable from any
base-station script. Both docstrings say they are only meaningful after a refill.
What a hand-run `kicad-cli pcb drc` without `--refill-zones` reports against a
stale fill is not answered anywhere in this code, because nothing here does that.

**Does rule 7 bind a change where the part itself changed?** Rule 7 says a placed
part does not move, and that a routing failure is never the argument for moving
one. `place_parts.py` exists to move parts on a board that is already routed, and
its docstring frames the case as legitimate: parts genuinely added or replaced by
a schematic change, placed one at a time rather than by re-running the whole
table. The two are in tension and the code does not resolve it. What the code
does say is narrower and is not in doubt: the reason a part may not move is never
that a track was awkward — `route_group.py:377-383` says so at the point of
failure, and points at the routing order and the constants instead.

---

## The expensive stage, and what follows from it

The router is 1,200 of the 1,304 seconds. Every structural decision in this
pipeline follows from that one number, and it comes down to a single rule:

> **Never judge a constant by re-running the route.**

The worked example is the via price. Getting past four tracks running side by
side should be one dive, one run underneath, one surface — not four of each. The
obvious fix is to make the router charge more for a via. The arithmetic, from
`design.toml` lines 51–56: four obstacles spread over 8 mm, each needing 1.8 mm
of bottom copper to clear, cost 7,200 + 8 vias as four bridges against
8,000 + 2 vias as one. So the single bridge only wins when a via costs more than
133. The router charges 25, and at 25 the search took the four-bridge answer
every time.

Raising the price to 250 was tried, and reverted. `merge_bridges.py` does the
same job on the finished board in under a second: signal vias 86 → 58, top
copper 2,023 → 1,993 mm, `SETUP_N` from 8 vias to 2.

Because the merge pass is cheap, its own threshold could actually be swept:
`merge_gap` at 4, 6, 8 and 10 mm gives exactly 58 vias every time, because every
gap found on this board is between 0.7 and 4.0 mm and the next candidate is more
than 10 mm away. That is a real answer, obtained in seconds. The same question
asked of the router would have cost eighty minutes for four data points.

`design.toml` carries the warning at the constant itself:

> `via_cost = 25` — "CHANGING THIS COSTS A FULL RE-ROUTE. merge_bridges does the
> same job in a second on the finished board; try that first."

Both post-passes follow the same shape, and it generalises:

**When a constant can only be judged by re-running the expensive stage, move the
job to a cheap stage that reads the finished board instead.**

Straightening is the second instance. It could not have been a router change
either — it was tried there first and left five pads unreachable — so it became a
pass over the finished board, using the router's own grid to stay honest about
clearance.

---

## Settings live in design.toml, not in the scripts

The intent, from `lib/config.py`:

> Because changing a number should not mean opening a Python file, and because
> the number that matters is usually the one nobody remembers is there. One file
> per board, read by every stage.

`design.toml` has six sections — `[board]`, `[rules]`, `[routing]`,
`[stitching]`, `[shape]`, `[order]` — and every value carries the reason it has
that value beside it. `config.get()` raises on a missing value unless the caller
passes a default explicitly: "a typo in a config file should stop the run, not
silently route the board with a clearance of None." That is the same principle as
`place_board` refusing to save and the pruner raising rather than trimming
copper. A stage that cannot do its job stops.

`lib/config.py` knows about no particular board. A new project writes
its own `design.toml` with the same section names and gets the same tooling.

### But no script reads it yet

**This is the most important caveat in this document.** `design.toml` line 4
says "The scripts read this file; they do not carry their own copies of these
numbers any more." That is not true. A grep of both script directories for
`import config`, `hardware.lib` and `toml` returns nothing. Every number is
still a module constant:

| Setting | In `design.toml` | Still hard-coded at |
|---|---|---|
| `routing.grid` | 0.10 | `route_board.py:76` |
| `routing.via_cost` | 25 | `route_board.py:113` |
| `routing.step_cost_*` | 10 / 100 | `route_board.py:144` |
| `routing.mitre` | 0.4 | `route_board.py:1086` |
| `routing.max_bottom_run` | 6.0 | `route_board.py:169` |
| `routing.min_bottom_run` | 0.85 | `route_board.py:262` |
| `rules.clearance` | 0.20 | `route_board.py:78`, `zones.py:47` |
| `rules.mask_bridge` | 0.25 | `route_board.py:288` |
| `stitching.lattice_pitch` | 7.0 | `route_board.py:1559` as `STITCH_PITCH` |
| `stitching.min_via_spacing` | 1.0 | `route_board.py:1538` |
| `stitching.return_via_radius` | 0.95 | `route_board.py:1568` |
| `stitching.tie_search` | 8.0 mm | `route_board.py:1543` as `TIE_SEARCH_CELLS = 80` |
| `rules.signal_width` | 0.25 | `route_board.py:97` |
| `rules.power_width` | 0.50 | `route_board.py:99` |
| `rules.edge_clearance` | 0.50 | `route_board.py:65` |
| `rules.via_diameter` | 0.60 | `route_board.py:111` |
| `rules.via_drill` | 0.30 | `route_board.py:112` |
| `shape.merge_gap` | 6.0 | `merge_bridges.py:56` |
| `order.priority` | 28 net names | `route_board.py:304-324`, the same 28 in the same order |
| `order.power_nets` | 9 net names | `route_board.py:298-299` |
| `order.ground_net` | `GND` | `route_board.py:294`, `zones.py` via `require_gnd` |
| `board.*`, `board.side_margin` | 100/80/200/172, 9.0 | `place_board.py:59-60, 80` |
| `board.corner_radius` | 3.0 | `place_board.py:62` |

The `[order]` rows matter most, because they are the ones a reader is most
likely to reach for: routing order is the thing you change when a net will not
route, and the 28 names sit twice, once in each file, with nothing comparing
them.

The values agree today. Nothing enforces it. **Telling a reader to change a
number in `design.toml` and re-run the stage it names would be telling them to do
nothing.** Until the wiring exists, treat `design.toml` as documentation of the
numbers and of the pipeline graph, and change the constant in the script as well.

`shape.min_segment = 1.0` has no implementation at all — no script defines
`MIN_SEGMENT` or reads it.

### One number that is genuinely shared, and why

The board frame is shared between stages by importing `place_board`, not through
the config file. `route_board.py:58` and `zones.py:35` both `import place_board`
and take `LEFT/TOP/RIGHT/BOTTOM` from it.

That is not laziness — it is the fix for the worst geometry failure in the
project. `zones.py` kept 150.0 for the bottom edge after the board grew to 172.0,
and the pour polygon stopped 22.5 mm short. Both radio sockets, both antenna
areas, the SETUP button and half the indicators finished outside the ground plane
on a board whose entire routing policy assumes there is one.

`design.toml`'s `[board]` section is now a second literal copy of those four
numbers — `place_board.py` holds the originals, `route_board.py` and `zones.py`
import them rather than repeating them, which is the whole point. Wiring the
config in has to **replace** the import, not sit beside it, or the count goes
back up.

---

## Where the table is behind the code

Four places. All were checked directly.

**1. Straightening is not in the table.** `straighten.py` is committed and has
been run — the board's DRC report at `f0b9cab` matches that commit's numbers — but
`design.toml` has no stage for it, no timing, and nothing invalidates it. Its
own script says "next: scripts/zones.py, then scripts/verify.sh", the same as
`merge_bridges.py`, so neither states which of the two runs first; only the
commit order does, and it puts merge first. Its cost is also unsettled: the docstring
says "about a minute", the commit title says ten seconds. The code rebuilds the
grid once per net *and* once more after every straightened chain — 28 nets plus
36 chains, not the 28 rebuilds the docstring describes. Either figure is two
orders of magnitude below the router, which is the only comparison that matters.

**2. Stitching is not a stage.** It is `add_stitching_vias()` called from
`route_board.main()` at line 1986. It cannot be lifted out as written, because it
consumes two things only the router has: the live occupancy grid, mutated by
every routed net, and `SIGNAL_VIAS` — a module-global list that starts empty and
is appended to inside `emit()` as each signal via is placed. A standalone
stitcher has to rebuild the occupancy grid from the finished board and recover
the signal via positions from the board's own via list. `straighten.py` already
proves the grid rebuild is practical.

`design.toml` admits the gap in the table itself, rather than being quietly
wrong: "STILL INSIDE THE ROUTER, so changing a stitching number costs a full
re-route. Splitting it out is the next job." That is the behaviour to copy —
a declared cost that is wrong should say so.

**3. The strip's position is stated twice, differently.** `design.toml:225`
puts `zones.py --strip` inside the route stage. The docstring of
`require_clean_board` (`route_board.py:444`, the ordering on line 451) puts it
first of all: `zones.py --strip → place_board.py → route_board.py →
zones.py`, before placement. Both work — the strip only removes copper and
zones, and placement does not care. Pick one and note the other rather than
letting a reader discover the contradiction.

**4. `route_board.py`'s docstring is stale about clearing the board.** Lines 7–9
claim "It is re-runnable — every track, via and zone it made last time is deleted
first." It deletes nothing; `require_clean_board()` exits if the board carries
any track at all.

---

## What is not in the pipeline

**The run ends at `fab.py`, not at verify** — which is why it is now stage 11 in
the table above, even though `design.toml` does not declare it and nothing has
ever timed it. `fab.py` builds the whole JLCPCB package into `fabrication/` — the
gerber zip with the drill file inside it, the BOM and the placement CSV, plus an
`ORDER.md` carrying the three things the files cannot say. It runs DRC first at
error severity and refuses to build a board that fails; warnings do not stop it,
and `--skip-drc` bypasses the gate altogether. It is plain Python rather than
KiCad's, because it only drives `kicad-cli` and rewrites two CSV headers. Like
`make_libraries.py`, `make_schematic.py` and `check_netlist.py`, it runs on any
Python 3.11+.

What is still manual is the order form itself: the through-hole surcharge, the
DNP modules, and checking LED rotation against the fabricator's preview, all of
which `ORDER.md` lists.

No script renders the board to an image. The KiCad renders behind these
measurements were made by hand, are not in this repository, and nothing here
regenerates them. What the scripts do produce is the layout preview: run
`scripts/preview_layout.py` and open the page it writes into `build/`.

---

## The other board

This pipeline is the base station's only. The table display is the same engine
one board older: it has no `design.toml`, and none of `make_libraries`,
`make_schematic`, `check_netlist`, `preview_layout`, `merge_bridges` or
`straighten`.

The stages the base station has and the table display does not are exactly the
ones invented while doing the base station — generated libraries, generated
schematic, the netlist gate, the HTML preview, the bridge merge, the
straightener. That progression is the method's own history. It also means
table-display code is not a valid example of any rule described here.
