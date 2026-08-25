# The pipeline

A board here is built by running a sequence of scripts, each one reading the
board file the previous one saved. There is no build system, no in-memory
pipeline object and no interactive editing. The `.kicad_pcb` file on disk is the
interface between stages.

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
| `import_netlist.py`, `place_board.py`, `preview_layout.py`, `route_board.py`, `straighten.py`, `merge_bridges.py`, `zones.py` | `make_libraries.py`, `make_schematic.py`, `check_netlist.py` |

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

Ten stages are declared as data in `design.toml` lines 135–213 — one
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
| 7 | shape | `merge_bridges.py` | via pairs deleted, hops moved down | 1 |
| 8 | stitch | *inside `route_board.py`* | ground vias | 0 |
| 9 | pour | `zones.py` | two unfilled GND zones | 3 |
| 10 | verify | `verify.sh` | `fabrication/reports/erc.txt`, `fabrication/reports/drc.txt`, **and the board** | 60 |

Total from scratch is 1,304 s, about 22 minutes, of which routing is 1,200 —
ninety-two per cent.

**Treat those numbers as budgets, not measurements.** Only two are corroborated
anywhere outside `design.toml`. The router's twenty minutes appears in
`merge_bridges.py` ("the router takes twenty minutes") and in a commit message
("twenty minutes to find out whether a number is right"). The shape stage's one
second is a rounded-up version of a measured 0.6 seconds. The other eight
figures exist in that one file and nowhere else. The gate's cost is not written
down anywhere at all, which is why the table says `?` rather than guessing: it
is one `kicad-cli` netlist export plus a dictionary comparison, so it is short,
but nothing in the repository says how short.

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
0.1237 mm neck where two `+5V` tracks meet, and it is the one the board still
carries — so straightening did not arrive free. A shorter path pulls two tracks
of the same net together at the join, and the connection-width rule notices.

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

Current state of the board at `f0b9cab`, from
`fabrication/reports/drc.txt` in that commit — not from a summary of it:

| Report heading | Count | What |
|---|---|---|
| ERC messages | 0 errors, 0 warnings | clean |
| DRC violations | 2, both warnings | a 0.1237 mm neck where two `+5V` tracks meet, and one silkscreen overlap between D3's outline and C2's reference |
| unconnected pads | 1, **error** | the two `BS_` ground pours, `BS_GND_F` and `BS_GND_B`, are not connected to each other |
| Footprint errors | 7, all warnings | `extra_footprint` on the four M3 holes and the three fiducials — board-only parts with no schematic symbol |

The board is **not** DRC clean, and verify.sh does not pass on it. The script
runs `set -eu` and passes `--exit-code-violations`, so `kicad-cli` returns
non-zero on that report and the script stops before printing its own
`== clean ==`. The commit that introduced `merge_bridges.py` describes the same
state in words — "DRC unchanged at one silkscreen warning, one pour fragment and
the seven board-only footprints" — which is the honest reading: three of the four
rows are accepted, and the pour fragment is real work left to do.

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
| `routing.grid` | 0.10 | `route_board.py:75` |
| `routing.via_cost` | 25 | `route_board.py:112` |
| `routing.step_cost_*` | 10 / 100 | `route_board.py:143` |
| `routing.mitre` | 0.4 | `route_board.py:631` |
| `routing.max_bottom_run` | 6.0 | `route_board.py:149` |
| `routing.min_bottom_run` | 0.85 | `route_board.py:154` |
| `rules.clearance` | 0.20 | `route_board.py:77`, `zones.py:47` |
| `rules.mask_bridge` | 0.25 | `route_board.py:164` |
| `stitching.lattice_pitch` | 7.0 | `route_board.py:1100` |
| `stitching.min_via_spacing` | 1.0 | `route_board.py:1079` |
| `stitching.return_via_radius` | 0.95 | `route_board.py:1109` |
| `stitching.tie_search` | 8.0 mm | `route_board.py:1084` as 80 cells |
| `rules.signal_width` | 0.25 | `route_board.py:96` |
| `rules.power_width` | 0.50 | `route_board.py:98` |
| `rules.edge_clearance` | 0.50 | `route_board.py:64` |
| `rules.via_diameter` | 0.60 | `route_board.py:110` |
| `rules.via_drill` | 0.30 | `route_board.py:111` |
| `shape.merge_gap` | 6.0 | `merge_bridges.py:56` |
| `order.priority` | 28 net names | `route_board.py:180-201`, the same 28 in the same order |
| `order.power_nets` | 9 net names | `route_board.py:174` |
| `order.ground_net` | `GND` | `route_board.py:170`, `zones.py` via `require_gnd` |
| `board.*`, `board.side_margin` | 100/80/200/172, 9.0 | `place_board.py:50-51, 71` |
| `board.corner_radius` | 3.0 | `place_board.py:53` |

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
the config file. `route_board.py:57` and `zones.py:35` both `import place_board`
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
`route_board.main()` at line 1527. It cannot be lifted out as written, because it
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

**3. The strip's position is stated twice, differently.** `design.toml:177`
puts `zones.py --strip` inside the route stage. The docstring of
`require_clean_board` (`route_board.py:315`, the ordering on line 322) puts it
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

**The pipeline ends at `fab.py`, not at verify.** `fab.py` builds the whole
JLCPCB package into `fabrication/` — the gerber zip with the drill file inside
it, the BOM and the placement CSV, plus an `ORDER.md` carrying the three things
the files cannot say. It runs DRC first at error severity and refuses to build a
board that fails; warnings do not stop it, and `--skip-drc` bypasses the gate
altogether. It is plain Python rather than KiCad's, because it only drives
`kicad-cli` and rewrites two CSV headers.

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
