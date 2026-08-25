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
| 7 | shape | `merge_bridges.py` — crossings that should have been one bridge | 1 |
| — | straighten | `straighten.py` — saw teeth out of the finished copper | ? |
| 8 | stitch | inside `route_board.py` — ground vias | 0 |
| 9 | pour | `zones.py` — the two ground pours, written unfilled | 3 |
| 10 | verify | `verify.sh` — ERC, then DRC with schematic parity; **it refills zones and saves the board** | 60 |

Two rows carry a `?` because nothing in the source project measures them. The
timings that do carry a number are budgets from a settings file, not
measurements; only the router's twenty minutes is corroborated anywhere else.
Merge before straighten — that is the order the board was built in, and merging
changes what there is to straighten.

Routing is ninety-two per cent of the run, so three habits follow:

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
| `references/pipeline.md` | Running the thing. Stage by stage, what each owns, what a change forces you to re-run, and where the pipeline table is behind the code. |
| `references/design-rules.md` | Choosing a number, or wondering why a rule is what it is. Grid, clearances, layer policy, ground, routing order, corners, stubs, placement. |
| `references/checks.md` | Adding a check, or deciding whether one should stop the run. Fifteen checks, what each caught, and which seven refuse to write the board. |
| `references/kicad-api.md` | Before writing any `pcbnew` code. Organised by what you are trying to do. |
| `references/pcbnew-python-traps.md` | A trap has already bitten and you want the raw probe transcript for it. |
| `references/case-studies.md` | You are about to do something that seems obviously right. Fifty-seven beliefs that were wrong, each with what it cost. |

## One caveat carried from the source project

`design.toml` declares every tunable and the pipeline graph, and its header says
the scripts read it. **They do not** — every number still lives as a module
constant in the script that uses it. Treat a settings file as documentation
until you have checked that something imports it, or you will change a value and
re-run a stage that never read it.
