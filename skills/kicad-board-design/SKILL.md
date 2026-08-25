---
name: kicad-board-design
description: Use when designing a PCB in KiCad from scripts rather than by hand - generating symbols and footprints, laying out in functional blocks, routing with a ground plane on the bottom layer, and verifying with ERC and DRC. Also for KiCad Python API problems.
---

# Designing a KiCad board from scripts

The board is a pure function of the scripts: symbols, footprints, schematic,
placement, copper and pours are all generated, and nothing is edited by hand in
the GUI. Every stage loads the `.kicad_pcb` the previous stage saved, changes
one thing, and saves it again, so you can stop anywhere, open the board, look at
it, and resume. Because the scripts are the source and every stage is
idempotent, a change shows up in git as only that change, and re-running from
nothing reproduces the board.

## When to use this

**Use it** for a two-layer board you want to be reviewable and reproducible: a
carrier board, a module breakout, anything you expect to revise. It suits agents
well, because there is no interactive step to get stuck on.

**Do not use it** when a GUI session would be faster and the board is
throwaway; for four-layer or impedance-controlled work, where the layer policy
below does not apply; or when a commercial autorouter is available and
acceptable. KiCad 10 offers no autorouter and no Specctra DSN export, so the
router here was written from scratch — about 1,700 lines. That is the price of
entry.

## The pipeline

| # | Stage | Command | s |
|---|---|---|---|
| 1 | libraries | `make_libraries.py` — symbols and the footprints you draw yourself | 2 |
| — | gate | `check_netlist.py` — exported netlist against the declared net table, both directions | ? |
| 2 | schematic | `make_schematic.py` — generated from a net table, every net a global label | 5 |
| 3 | netlist | `import_netlist.py` — footprints, nets and pad bindings onto the board | 20 |
| 4 | place | `place_board.py` — block positions, outline, silkscreen | 10 |
| 5 | preview | `preview_layout.py` — the layout as a web page; touches no board | 3 |
| 6 | route | `route_group.py "<block>"` — one block at a time, shortest link first | 200 |
| — | trial | `route_group.py "<block>" --dry-run --set NAME=VALUE` — same route, nothing written | 200 |
| — | look | `preview_routes.py "<block>"` — that block's copper at 40 px/mm, every cut measured | 2 |
| — | see | `map_layer.py B.Cu --step 2` — a whole layer as a picture, before deciding to search it | 1 |
| — | twin | `replicate_block.py "<master>" "<twin>"` — copy a repeated block's copper onto its twin | 2 |
| — | check | `compare_blocks.py "<a>" "<b>"` — reports IDENTICAL, or every segment that differs | 1 |
| 6b | route all | `zones.py --strip && route_board.py` — the whole board in one pass | **1200** |
| 6c | between | `route_between.py` — whatever is still in two pieces, once every block is finished inside itself | ? |
| 7 | shape | `merge_bridges.py` — crossings that should have been one bridge | 1 |
| — | straighten | `straighten.py` — saw teeth out of the finished copper | ? |
| 8 | stitch | inside `route_board.py` — ground vias | 0 |
| 9 | pour | `zones.py` — the two ground pours, written unfilled | 3 |
| 10 | verify | `verify.sh` — ERC, then DRC with schematic parity; **it refills zones and saves the board** | 60 |
| 11 | package | `fab.py` — the JLCPCB order package: gerbers, drill, BOM and placement file | ? |

Four rows carry a `?` because nothing measures them: the netlist gate,
`straighten.py`, `route_between.py` and `fab.py`. Every number that is there is a
budget rather than a measurement — ten of them come from `design.toml`, and only
the router's twenty minutes is corroborated anywhere else. Merge before
straighten — that is the order the board was built in, and merging changes what
there is to straighten.

Those ten declared stages add up to 1,304 s, of which the whole-board route is
1,200 — ninety-two per cent. The per-block rows and the four `?` rows sit outside
that total. Three habits follow:

> **Never judge a constant by re-running the route.** Move the job to a cheap
> stage that reads the finished board, make the expensive stage smaller, and
> make trying a number cost nothing.

- **Post-pass instead of re-route.** Raising the via price to buy one long
  bridge instead of four short ones was tried and reverted; `merge_bridges.py`
  did it on the finished board in a second, 86 vias to 58, and its threshold
  could then be swept at 4, 6, 8 and 10 mm — eighty minutes of routing, saved.
- **One block, not the board.** Three minutes rather than twenty, and
  `--dry-run` writes nothing and deletes nothing: the block's nets are left off
  the occupancy grid, which is what ripping them would have achieved.
- **Report the numbers the rules are written in** — not just length and vias,
  but how much copper is straight, how much is at 45 degrees, and the ratio
  between them. A coil measures 2.6; copper measuring 0.5 has cuts twice as long
  as its runs. "The diagonals are too long" is unanswerable until it is a column.
- **Look at the layer before searching it.** `map_layer.py B.Cu --step 2` prints
  the layer as a picture, one character per two millimetres, in a second. A\* is
  the right tool for a crowded block, where the detours are real and finding the
  cheapest one is worth the arithmetic. It is the wrong tool for an **empty**
  layer: with nothing to route around, thousands of part-paths cost the same, the
  search has no reason to prefer any of them, and it floods outward in a circle
  instead of going anywhere. Six signals asked to cross an empty B.Cu spent
  twenty million cells and five gigabytes and drew nothing; the picture that says
  "this layer is empty and the two ends are here" costs one second and is enough
  to write the waypoints down by hand. **If you can see the answer, do not search
  for it.**
- **Two blocks built from the same parts are a free correctness check.** They
  should carry identical copper once the offset is removed, and when they do not
  it is usually a *tie* in the cost function broken by whatever the search
  happened to explore outside the block. `compare_blocks.py` reports it;
  `replicate_block.py` copies one onto the other rather than re-shaping every net
  on the board to make the router translation-invariant.

## Side tools

Not stages. Each is reached for when one particular thing is wrong, so none has a
number or a budget. Every one that writes the board says so below, and every one
takes `--dry-run` except `rip.py`, which has no such flag and writes the moment
it finds something.

Three more belong here and are already in the table above, as `—` rows.
`map_layer.py` and `compare_blocks.py` only look; `replicate_block.py` writes the
board, and takes `--dry-run`.

| Tool | What it owns | Writes the board |
|---|---|---|
| `rip.py` | named nets taken off the board; `--box l,t,r,b` confines it to one block's rectangle | yes, with **no `--dry-run`** |
| `connect.py` | one connection between two named pads, and stop; `--list` ranks what is left | yes |
| `draw_bus.py` | copper along waypoints you chose yourself, every cell checked before it lands | yes |
| `widen.py` | the supply tracks, at all the width the board still has room for | yes |
| `prune.py` | copper whose end connects to nothing, deleted | yes |
| `place_parts.py` | a named handful of footprints moved, and nothing else | yes |
| `models3d.py` | the 3D bodies the footprints' libraries carry, onto a board already built | yes |
| `stitch.py` | a ground via lattice, on a board that has none yet | yes |

Three of these deserve a sentence more:

- **Give `rip.py` a `--box` every time.** The flag is optional and should not be:
  with no box it removes the named net everywhere. A power net is not owned by a
  block — `+3V3` has pads in ETHERNET and in 3V3 LDO — so ripping it by name to
  redraw one of them silently deletes the other's finished copper. Inside a box
  it only removes track with *both* ends in the rectangle, which is why a change
  can leave a stub that only `prune.py` will find.
- **`connect.py --rip` takes no box at all**, and its removal path does not check
  `--dry-run` before saving. It is for a net you are drawing by hand and have
  changed your mind about, not for a board you want to keep.
- **`stitch.py` is not idempotent.** Run it only on a board with no lattice. See
  *Changing a finished board*.

`draw_bus.py` exists for the case where A\* is the wrong tool: look at the layer
with `map_layer.py`, see that it is empty, and write the waypoints down. It is
all-or-nothing — every cell is checked against the router's own occupancy grid
and the whole bus is refused if one is not free.

## The design rules

Twenty rules, one line each. Why each exists, and the failure that bought it,
is in `references/design-rules.md` — go there only when a rule is in your way.

| | Rule | Held by |
|---|---|---|
| | **Method** | |
| 1 | A constraint that matters is asserted by a script that refuses to save | every stage's `check_*()` |
| 2 | Ask the authority, never build a second one — DRC for legality, KiCad for dangling, the router's own grid for fit | — |
| 3 | Never judge a constant by re-running the route; judge it on a trial that writes nothing | `route_group.py --dry-run --set` |
| | **Placement** | |
| 4 | Parts sit in functional blocks, positioned from the block corner; each block is a real KiCad group | `place_board.BLOCKS` |
| 5 | Placement follows the part's real pinout, not the schematic's arrangement | — |
| 6 | A connector that must reach an edge declares that edge and its overhang | `EDGE_PARTS`, `check_edges()` |
| 7 | Once placed, a part does not move, and a routing failure is never the argument for moving one | the report names the order and the constants instead |
| | **Order** | |
| 8 | Inside blocks first, between blocks second. Power blocks first | `route_group.py` per block |
| 9 | Within a block, the closest pair of pads first, then longer; each link avoids what is drawn | `links()` |
| 10 | A third pad joins the net's **copper**, not the pad it was paired with | `Joined.copper()` |
| | **Geometry** | |
| 11 | The bottom layer is ground; a signal may only duck under and come back — said as a **price**, not a fallback pass | `STEP_COST`, `TOP_FIRST = False` |
| 12 | A crossing runs at least 0.85 mm underneath, or it is one hole, not a crossing | `MIN_BOTTOM_RUN`, in the search state |
| 13 | One bridge over parallel rivers, not one bridge each | `merge_bridges.py` |
| 14 | **No 90 degree corner, ever, and no fallback.** A corner is two 45 degree bends | one-eighth turn limit in `astar()` |
| 15 | The 45 degree cut is the **short** part: long runs, small cuts, like a coil | `DIAGONAL_PENALTY`, `MIN_DIAGONAL` |
| 16 | Nothing leaves or arrives at a pad on the slant | `NO_SLANT_CELLS`, `PAD_ESCAPE` |
| 17 | Copper connected at one end and going nowhere is deleted | `prune_dangling()` |
| | **Ground** | |
| 18 | GND is never routed. It is poured on both layers and stitched | `zones.py`, `add_stitching_vias()` |
| | **Numbers** | |
| 19 | Grid 0.10, clearance 0.20, signal 0.25, power 0.50 mm | `design.toml [board]` |
| 20 | Every halo is sized for the widest track on the board, not the track being routed | `MAX_CLEARANCE + WIDTH_MAX` |

Two of these are worth a sentence more, because they are the ones people undo:

- **Rule 11 is a price, not a pass.** A fallback pass puts a cliff in the cost
  model, and the path just below a cliff is arbitrarily bad — 50.07 mm of copper
  to avoid a crossing, on a 14.89 mm connection.
- **Rule 15 is held by a price too.** A maximum cut length only turns one long
  diagonal into two long diagonals. `lib/spiral.py` draws the reference shape.

## Changing a finished board

The pipeline above builds a board from nothing. Changing one that is already
routed is a different sequence, and it used to be undocumented — so the only
copper-removal command named anywhere was `zones.py --strip`.

> **`--strip` is for starting the board again.** It removes every `BS_` zone,
> then every `(segment`, `(arc` and `(via` block in the file: all copper, both
> layers, every net, including the ground stitching. It returns before it can
> pour anything back.
>
> **`--no-pours` takes only the two ground planes** and leaves every track and
> via standing. It is also optional — see below.

| | Command | Run it when |
|---|---|---|
| 0 | `import_netlist.py` | the schematic changed. **Never `--restage`**: that throws every footprint back to the staging strip, position, rotation and flip |
| 1 | `place_parts.py` | a part was added, removed or moved. **Never `place_board.py`** |
| 2 | `route_group.py "<block>" --dry-run` | always. It writes nothing, rips nothing, and tells you whether the block still routes |
| 3 | `route_group.py "<block>"` | to redraw the block. It rips inside the block's own rectangle first, in a child process |
| 4 | `route_between.py --only "<net>"` | a changed net has pads outside the block |
| 5 | `merge_bridges.py` | the new copper dives more than once on one net. Whole board — read the dry run before letting it write |
| 6 | `prune.py` | a removed part left a stub. Run it twice: `--dry-run` reports, a plain run prunes |
| 7 | `zones.py` | always. The fill in the file describes copper that has changed; this throws it away and rewrites both pours unfilled |
| 8 | `verify.sh` | always. The only thing that fills the pours, and the only thing that checks the copper against the schematic |

Rows 0 to 7 need KiCad's own `python.exe`, and each needs its own process; row 8
is a POSIX shell script driving `kicad-cli`. `board.Remove()` leaves the swig
layer handing back undowncast pointers for anything read afterwards — which is
why ripping lives in `rip.py`, pruning in `prune.py`, and why `prune.py
--dry-run` reports and refuses to also prune.

`route_group.py` exits 1 when a net in the block ends up in more than one piece,
**and it still saves the board** — the save happens before the whole/broken
tally is even computed. A zero exit is not the same as "the block routed": read
the table it prints.

### Taking the ground planes off is optional

Worth saying plainly, because the opposite is the natural assumption. No script
in the router can see a zone. `read_geometry` walks `board.GetTracks()`, which
returns tracks and vias and never zones; `route_board.build_occupancy` is handed
pads and blocks the board edge from constants, and the shared
`stitching.build_occupancy` adds only that track and via list on top. The one
`board.GetArea()` call in the whole router is in `prune_dangling`.

So `zones.py --no-pours` is housekeeping, not correctness:

- the fill data in the file is stale the moment copper changes, so anything you
  look at before a refill is lying;
- the two `filled_polygon` blocks are most of the file's bulk, and every load and
  save carries them;
- your own copper is easier to see in the GUI without them.

One caveat comes with it. `prune` takes its skip list from `board.GetArea()`, and
with the pours gone that list is empty. On these two boards nothing changes — GND
is skipped by name as well, and GND is the only poured net — but on a board that
pours a second net, pruning with the pours off would let `prune` delete that net's
copper. **If you take the pours off, put them back before you prune.**

### What must not run on a finished board

| | Why |
|---|---|
| `place_board.py` | `SetPosition` and `SetOrientationDegrees` on every footprint in `BLOCKS`, every M3 hole and every fiducial — and it does **not** delete tracks. The pads move out from under copper that stays exactly where it was, and connections break silently. It also leaves another set of duplicate groups each run: the base station's copy never calls `layout.strip_groups`, and its board already carries `5V BUCK` and `INDICATORS + SETUP` twice. Use `place_parts.py`. |
| `route_board.py` | `require_clean_board()` aborts on any track, and its message tells you to run `zones.py --strip` — which costs the whole hand-tuned board. |
| `zones.py --strip` | The start-again button. Legitimate only before a full `route_board.py` run — see *Starting a new board*, step 14. |
| `import_netlist.py --restage` | Forces every footprint back to staging, not only the new ones. It once moved the barrel jack and all three module sockets, every one of them routed. |
| `stitch.py` | Not idempotent, and measured: the board carries 72 ground vias at 18 lattice centres, and `stitch.py --dry-run` on that same board reports 22 clusters and 88 vias. All 72 of the vias already there sit on points it would ask for again, because a cell owned by the net asking for it reads as free — so a re-run duplicates every one of them and adds four more clusters. |
| `straighten.py` | Not forbidden, but its only flag is `--dry-run` and nothing confines it to a block: it walks every non-GND net, then deletes every non-GND track on the board and re-lays the lot from its own list. Run it deliberately and board-wide, or not at all. |

### The gap this leaves

If ground stitching inside one block is destroyed, **nothing regenerates it for
that block.** `stitch.py` takes no box and would duplicate the lattice that is
already there; the richer three-pass stitching — a return via beside each signal
via, a tie per ground pad, then the lattice — lives only inside
`route_board.add_stitching_vias`, which runs only on an empty board. Put the vias
back by hand in pcbnew, or accept a full strip and re-route.

The normal per-block flow does not destroy them. `route_group.py` builds its rip
list from `links()`, which drops GND, so the lattice is never in the rip. **Do
not add GND to a rip by hand.**

## Starting a new board

An installed plugin puts `lib/` and `examples/` at the plugin root, two levels
above this file. A new board starts by copying an example's `scripts/` folder.

**Depth matters.** Four scripts find `lib/` by applying `os.path.dirname()` three
times to their own `scripts/` folder — `place_board.py:52`,
`preview_layout.py:23`, `stitch.py:40`, `straighten.py:38`. So a new board goes
at `examples/<board>/scripts/`, or any folder at the same depth. A board made at
the repo root will not find `lib/`.

Three things to know before starting, because none of them is optional and none
is quick:

1. **There is no `BOARD_NAME` constant.** Eleven files spell the board's name out
   as a literal string. The directory is discovered; the filename is not. A new
   board is a search-and-replace across the copied `scripts/` folder.
2. **The first step is manual and cannot be automated.** No script creates a
   `.kicad_pro` or a `.kicad_pcb` — `place_board.py`, `import_netlist.py` and
   `zones.py` all call `LoadBoard` on a file they assume exists. Make the project
   in the KiCad GUI first. The schematic is the exception: `make_schematic.py`
   writes the whole `.kicad_sch` from nothing, reading only the stock symbol
   libraries.
3. **The net table is the work.** In `make_schematic.py` the parts list is
   `BLOCKS` (line 228) and the net table is `NETS` (line 337) — together about
   240 lines for the example board, inside roughly 370 lines of declared tables.
   Everything downstream derives from them.

### The order

| | Do this |
|---|---|
| 1 | Make `<board>.kicad_pro` and `.kicad_pcb` in the GUI, plus the `<board>.pretty` folder. `make_schematic.py` will write the `.kicad_sch` at step 7. |
| 2 | Write `fp-lib-table` and `sym-lib-table` by hand: a `(version 7)` line and one `(lib …)` line each, copied from an example. Pick your own library nickname and point the uris at `${KIPRJMOD}/<board>.pretty` and `${KIPRJMOD}/<board>.kicad_sym`. |
| 3 | Set the netclasses and DRC minimums in `<board>.kicad_pro` to what the router assumes: clearance 0.20, signal 0.25, power 0.50, via 0.60/0.30, copper-to-edge 0.50. In `route_board.py` those are `CLEARANCE` line 78, `WIDTH_SIGNAL` 97, `WIDTH_POWER` 99, `VIA_DIAMETER`/`VIA_DRILL` 111-112 and `EDGE_CLEARANCE` 65. Disagree here and the router lays copper DRC then rejects — twenty minutes later. |
| 4 | Copy `examples/base-station/scripts/` to `examples/<board>/scripts/`, and `design.toml` beside it, in the board folder. Replace the literal `base-station` with your board name across the whole folder, and the library nickname `BaseStation` with yours. |
| 5 | Generate a fresh `SHEET_UUID` (`make_schematic.py:52`) and change the `tag_uuid` seed (`place_board.py:387`, which hashes `"base-station/" + …`), so your board does not share identifiers with the example. |
| 6 | Decide about `make_libraries.py`. It draws a XIAO socket, a W5500 socket and a barrel jack footprint, and symbols for those plus an LDO and a buck regulator. Different modules mean rewriting its `PINS` (line 91), `VARIANTS` (line 113) and the geometry constants above them — or deleting it and using stock footprints. |
| 7 | Write the parts list and the net table in `make_schematic.py`. Run it, then run `check_netlist.py`, which exports the netlist with `kicad-cli` and compares it against `NETS` in both directions — every pin KiCad resolved is the pin the table asked for, and no pin acquired a net it was never given. It is the only thing that catches a rotation sign flipping both pins of a two-terminal part. |
| 8 | Move the staging area in `import_netlist.py` (`STAGE_X0`/`STAGE_Y0`, lines 50–51) below **your** outline, and rewrite `STAGING_GROUPS` (line 61). An inherited table lists parts that are no longer in the netlist and skips them without a word, and any reference you forget lands in a trailing group called `7 UNGROUPED - ADD TO STAGING_GROUPS` — visible on the board, but it does not stop the run. Run `--dry-run`, then for real. This is what puts footprints on the board. |
| 9 | Set the board frame in `place_board.py` (`LEFT`/`TOP` line 59, `RIGHT`/`BOTTOM` line 60) **before** writing `BLOCKS`, because `check_layout()` measures every block against that frame, the `SIDE_MARGIN` (line 80) and the M3 keep-outs. |
| 10 | Write `BLOCKS` (line 105), then `EDGE_PARTS` (line 306). `EDGE_PARTS` is worth the effort: it is the only check that catches a connector placed inside the board, which passes every DRC and is still useless. It has already caught one — a jack placed from a guessed pad-to-face distance, 3.4 mm in. |
| 11 | Update `preview_layout.py` and **run it before `place_board.py`**. It draws the layout to scale as a web page without touching the board. Arguing about placement here costs one line; arguing after a KiCad render costs a re-route. |
| 12 | Run `place_board.py`. It refuses to save on an overlapping block, a block off the frame or inside the margin, an overlapping courtyard, or a connector that misses its edge — so a clean run is real evidence. |
| 13 | Set the routing tables in `route_board.py`: `POWER_NETS` (line 298), `PRIORITY` (line 304), `MANUAL_ROUTES` (line 1522). The priority is not cosmetic — routing `V_PROT` into the regulator's VIN pin first walled in the switch pin next door and the inductor could not be reached at all, which is why the switching loop is at the top of the list. |
| 14 | `zones.py --strip`, then `route_board.py`. Budget twenty minutes, and do not iterate on a constant here — try it with `route_group.py --dry-run --set` instead. |
| 15 | `merge_bridges.py`, then `zones.py`, then `verify.sh`. |
| 16 | `fab.py`, once the board passes. |

**Step 14 is the one place `zones.py --strip` is right.** *Changing a finished
board* above forbids it, and that is not a contradiction: the strip is for a
board with nothing on it worth keeping. Once the copper is drawn and tuned, the
same command throws the work away.

Two traps worth knowing before you copy anything:

- **The two examples do not name the board frame the same way.** `base-station`
  uses `LEFT`/`TOP`/`RIGHT`/`BOTTOM` (`place_board.py:59-60`); `table-display`
  uses `BOARD_L`/`BOARD_T`/`BOARD_R`/`BOARD_B`
  (`table-display/scripts/place_board.py:36-37`). Copying
  snippets from both will not line up.
- **Inherited constants go stale quietly.** The base station's own staging area
  is the example: `STAGE_Y0 = 133.0` with an outline running from y 80 to 172, so
  the staging rows now sit *inside* the board. It has not bitten because nothing
  new has been staged since the board grew. Yours will not be so lucky.

Two files need a look on any machine that is not the original author's:
`make_schematic.py` finds the stock symbol libraries through `LOCALAPPDATA` and
takes a `KICAD_SYMBOLS` override (line 45); `verify.sh` takes a `KICAD_CLI`
override (line 9).

## Read this first if you are about to write pcbnew code

`references/kicad-api.md`. Two of the traps in it cost a day each and neither
looks like a bug while it is happening:

1. **Object identity does not survive a second enumeration.** `pcbnew` builds a
   fresh Python wrapper on every call, so two `board.GetTracks()` calls hand back
   different objects over the same copper. Never key on `id()`, never put a board
   item in a `set`. Key on geometry.
2. **Removing an item and then enumerating again poisons the bindings.** After a
   `Remove()`, a second enumeration returns undowncast pointers and even
   `FOOTPRINT.Pads()` stops working. Take one snapshot, remove everything from
   it, then stop enumerating. If you need more than that, edit the file as text
   — which is why the strip and the pours are text operations.

Also: `PCB_VIA.GetWidth()` without a layer argument ends the process rather than
raising.

## The reference files

| File | Open it when |
|---|---|
| `references/pipeline.md` | Running the thing. Stage by stage, what each owns, the side tools, the sequence for changing a board that is already routed, what a change forces you to re-run, and where the pipeline table is behind the code. |
| `references/design-rules.md` | Choosing a number, or wondering why a rule is what it is. Grid, clearances, layer policy, ground, routing order, corners, stubs, placement. |
| `references/checks.md` | Adding a check, or deciding whether one should stop the run. Fifteen checks, what each caught, and which seven refuse to write the board. |
| `references/kicad-api.md` | Before writing any `pcbnew` code. Organised by what you are trying to do. |
| `references/pcbnew-python-traps.md` | A trap has already bitten and you want the raw probe transcript for it. |
| `references/case-studies.md` | You are about to do something that seems obviously right. Fifty-seven beliefs that were wrong, each with what it cost. |

## design.toml is documentation, not configuration

`design.toml` declares every tunable and the pipeline graph, and its header says
the scripts read it. **They do not** — every number still lives as a module
constant in the script that uses it. Treat a settings file as documentation
until you have checked that something imports it, or you will change a value and
re-run a stage that never read it.
