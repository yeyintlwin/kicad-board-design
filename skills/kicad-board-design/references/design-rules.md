# Design rules, with the reason for each

Every routing and placement rule this method enforces, and why it exists. The
rules were not chosen in advance. Almost all of them were written after
something went wrong, and where that is the case the failure is named with its
numbers, because the number is what tells you whether the rule still applies to
your board.

## The rules, and where the reason is

The twenty rules in `SKILL.md`, mapped to the section that argues each one.
**Read the section, not the file.** Everything here is reasoning; if you already
know what the rule is and only need the number, `design.toml` has it.

| Rules | Section | What it settles |
|---|---|---|
| 1 | [0](#0-the-rule-behind-all-the-other-rules) | why a rule that is not asserted by a script is not a rule |
| 19, 20 | [1](#1-the-grid-and-the-clearance-model) | grid, clearance, track widths, and how a halo is sized |
| 11, 12, 13 | [2](#2-layer-policy-the-bottom-layer-is-ground) | the bottom layer as a price, the floor on a crossing, one bridge per group of rivers |
| 18 | [3](#3-ground-poured-never-routed) | pour, stitch, return vias, and why ground is never a track |
| 8, 9, 10 | [4](#4-routing-order) | blocks before between-blocks, closest first, and joining the net rather than the pad |
| 14, 15, 16 | [5](#5-corner-geometry) | the 90 degree ban, cut length as a price, and pad escapes |
| 17 | [6](#6-stub-policy) | what counts as dangling, and who decides |
| 4, 5, 7 | [7](#7-placement-blocks) | blocks, real pinouts, and why a placed part stays put |
| 6 | [8](#8-what-must-reach-a-board-edge) | connectors, edges and overhangs |
| — | [9](#9-rules-that-are-written-down-but-not-wired-in) | the ones the scripts do not yet enforce |

Rule 2 (ask the authority) and rule 3 (never judge a constant by re-routing) are
method rather than geometry; they are argued in `SKILL.md` and in
`case-studies.md` sections C and E.

## How to read this

Rules are cited to a file and a function. Line numbers drift; function names do
not, so look for the name.

**The commit hashes in this file name a history this repository does not carry.**
This method and its boards were extracted from the project they were built in,
and that project's git history did not come with them; the hashes are here as
provenance for where each measurement came from, not as something to look up.

Everything here was verified against the base-station scripts at commit
`4d0765a`. Two warnings about that:

- **The table display is an older engine.** Its `route_board.py` has
  `GRID = 0.05`, `CLEARANCE = 0.15`, `WIDTH_SIGNAL = 0.15`, and none of
  `STEP_COST`, `top_only`, `MAX_BOTTOM_RUN`, `STITCH_PITCH`, `by_pass` or
  `report_layers`. Do not read table-display code as an example of the layer
  policy or the pass split.

  Much of the geometry *is* shared and can be read in either: `MITRE`,
  `mitre_corners()`, `_diagonal_clear()`, `emit()`, `via_fits()`,
  `VIA_PAD_MARGIN`, `MIN_VIA_SPACING`, `RETURN_VIA_RADIUS`,
  `STITCH_EXTRA_CELLS`. The one function to read only in the base station is
  `prune_dangling()`: the table display still carries the geometric version
  with the `abs(cross) > 1000` bug described in section 6, and that script's
  `main()` has the call commented out rather than the bug fixed.
- **`design.toml` is documentation, not configuration.** Its header says the
  scripts read it. They do not — no script imports `lib/config.py`, and
  every number below still lives as a module constant in the script that uses
  it. Changing a value in `design.toml` and re-running a stage does nothing.

---

## 0. The rule behind all the other rules

**If a constraint matters, a script asserts it and refuses to save. A constraint
that lives only in someone's attention is not a constraint.** (Spec B13.)

Three classes of mistake reached the board in one afternoon, each invisible to
the check that should have caught it:

| Mistake | What missed it | Now caught by |
|---|---|---|
| Parts overlapping inside a block | the block-rectangle check, which only knew block outlines | `check_courtyards()` over the real placed footprints |
| A connector 3.4 mm short of its edge | every DRC — it is not a rule violation | `EDGE_PARTS`, an explicit edge and overhang per connector |
| A library fix never reaching the board | the netlist import, which kept the embedded footprint when the library id was unchanged | reloading project-library footprints on every import |

The corollary shows up everywhere below: a stage that cannot do its job stops
rather than producing a plausible board. `place_board.main()` prints
"board not saved" and returns 2. `prune_dangling()` raises rather than save if
the unconnected count went up. `config.get()` raises on a missing value instead
of defaulting.

---

## 1. The grid and the clearance model

Every routing rule below is expressed on one data structure, so it has to come
first.

### The grid is 0.10 mm, and that was measured

`route_board.GRID = 0.10`. Search cost is quadratic in grid resolution:

| Grid | Cells per layer, 100 × 92 mm | Result |
|---|---:|---|
| 0.05 mm | 3,683,841 | did not finish in ten minutes |
| 0.10 mm | 921,921 | routes in about twenty minutes |

Revision A needed 0.05 mm only because a USB-C receptacle put twelve solder
tails on 0.5 mm pitch, which quantised into each other on anything coarser.
Revision B has no USB-C; its tightest pitch is a SOT-23 at 0.95 mm and a SOIC-8
at 1.27 mm, so the finer grid buys nothing.

### Widths and clearances

| Setting | Value | Reason |
|---|---:|---|
| `CLEARANCE` | 0.20 mm | the plan's figure, affordable because this board has room. **It is not a floor.** The project file's `min_clearance` is 0.15 mm, and the table display routes at 0.15 against a fabricator standard its own source cites as 0.127 mm |
| `WIDTH_SIGNAL` | 0.25 mm | the SIGNAL net class's width, so the router and DRC agree on what a signal track is. The board's DRC floor is `min_track_width` 0.15 mm |
| `WIDTH_POWER` | 0.50 mm | anything carrying supply current |
| `WIDTH_MAX` | 0.50 mm | sizes every halo — see below |
| `VIA_DIAMETER` / `VIA_DRILL` | 0.60 / 0.30 mm | exactly the project file's `min_via_diameter` and `min_through_hole_diameter`, and the pair all four net classes carry. A router via is the smallest thing DRC will pass, so no via it places can fail on size |
| `EDGE_CLEARANCE` | 0.50 mm | board setup's copper-to-edge rule |
| `EDGE_KEEPOUT` | 0.80 mm | `EDGE_CLEARANCE` + 0.30, a via's radius |

`POWER_NETS` is `V_IN, V_FUSED, V_PROT, SW_NODE, +5V, +3V3, GW_5V, RADIO_5V,
GW_3V3`. **SW_NODE is on the list because it carries the whole inductor current,
not because it is a rail.**

The stated reasoning for 0.50 mm: 35 µm copper at that width carries about 1.6 A
at a 10 °C rise, against a 1.1 A polyfuse hold current and a worst case near
0.75 A with both radios transmitting. The supply tracks are sized above the fuse
that protects them, which is the right way round.

### Halos are sized for the widest track on the board, not the track being routed

A halo is stamped around foreign copper *before* it is known which net will
route past it, so it must assume `WIDTH_MAX`. Shrinking it to open a 0.5 mm-pitch
corridor was tried and reverted: **0.50 mm supply tracks settled 0.10 mm from
their neighbours and produced 63 clearance violations.**

The margin around a piece of copper is therefore
`MAX_CLEARANCE + own_width/2 + WIDTH_MAX/2` — the clearance, plus our own half
width, plus the half width of whatever might come next. (`emit()`.)

### A cell wanted by two nets belongs to neither

`Occupancy` cell values (`route_board.Occupancy`):

| Value | Meaning |
|---|---|
| `None` | free |
| `""` | permanently blocked, or contested |
| `"NET"` | reserved as NET's halo |
| `"!NET"` | NET's actual copper; no halo may erase it |

Two earlier designs both failed:

- Letting a later net **overwrite** a halo let it lay copper straight through it.
- Letting the **first claimer keep** the halo let that net route into its own
  halo and finish 0.075 mm from the neighbour it was supposed to clear.

So `stamp_rect()` marks a contested cell `""` and nobody gets it.

The `"!"` tag exists for a separate failure: an early route passing legally
0.28 mm from a connector escape lane **erased the lane from the grid**, and the
net that owned it became unroutable. `force_cells()` writes real copper with the
tag, and `Occupancy.get()` strips it before comparing.

### Pad clearance and mask expansion are read per pad, never assumed

`collect_pads()` reads `pad.GetOwnClearance(pcbnew.F_Cu)` and
`pad.GetLocalSolderMaskMargin()` for each pad. The layer argument is not
optional on KiCad 10 — the same asymmetry that makes `via.GetWidth()` assert
without one. On this board `m_MinClearance` is
0.15 mm, but each fiducial asks for **0.60 mm** of clearance and opens its mask
**0.50 mm** past its copper. Assuming the board default put a track 0.375 mm from
FID3 — legal by the router's own halo, and two DRC violations on the real board.

### The mask-bridge margin is charged only to pads that need it

`MASK_BRIDGE = 0.25` is added **only when `pad["mask"] > 0`**:

```python
mask = pad["mask"] + MASK_BRIDGE if pad["mask"] > 0 else 0.0
margin = max(MAX_CLEARANCE, pad["clearance"], mask) + WIDTH_MAX / 2.0
```

Charging every pad for it grew each halo by 0.05 mm, which sounds harmless and
is not: **the regulator's SOIC-8 pins sit 0.67 mm apart, their halos met in the
gaps, and the switch pin became unreachable inside its own block.**

### No via inside a pad, but the ban is deliberately narrow

`VIA_PAD_MARGIN = 0.05`. A review found **41 vias sitting in SMD pads** — the
router dropped one wherever a track met a pad and needed a layer change, and
via-in-pad wicks solder away from the joint during reflow.

The ban covers the pad plus 0.05 mm, *not* the pad plus a via radius. Banning
that much cost a connection and a third of the stitching, because clearance to
foreign copper is already handled by the occupancy grid. All this rule has to
stop is a via centre landing on the pad it is feeding.

---

## 2. Layer policy: the bottom layer is ground

**The bottom copper layer is a ground plane. Signals belong on top. The only
thing a signal may do down there is duck under a top-layer track in the way —
via down, cross, via back up.** (Spec B7a.)

The reason is not aesthetic. Every bottom-layer track cuts a slot in the plane,
and every net crossing that slot has to send its return current around the end
of it. A short crossing cuts a short slot; a long haul cuts a long one, and a
plane with long slots in it is not a plane. On two layers there is exactly one
ground layer and it is the one being cut.

### It is a price, not a fallback pass

`STEP_COST = {F_Cu: 10, B_Cu: 100}`, `VIA_COST = 25` (a via pair costs 50). For
a bottom hop of *L* mm against a top-layer detour of *D* mm:

```
bottom:  (L / 0.10) × 100 + 50   =   1000·L + 50
top:     (D / 0.10) × 10         =    100·D
equal at  D = 10·L + 0.5
```

**A bottom hop wins only when the top detour exceeds about ten times its
length.** A 1 mm hop under one track beats a 10.5 mm detour, which is the trade
that should happen; a 5 mm run would need a 50 mm detour, which on a 100 mm
board never comes up. That arithmetic *is* the rule — get round on this side,
cross only when you cannot — and it holds at every length with no cliff in it.

**It used to be two passes and that was wrong.** `route_net()` searched
`top_only=True` first and fell back to both layers only on total failure, which
accepts a top-only path **at any length**, because the alternative is never
priced. Q1_GATE came back at 50.07 mm against a 14.89 mm straight line, walking
three sides of a block to avoid a crossing worth 950 against the 3,500 that
detour cost. `TOP_FIRST = False` retires the first pass; the third attempt
(`via_cost=0`) survives as the escape hatch for a genuinely blocked net.

`report_layers()` measures what actually happened, so the rule is proved in
numbers rather than assumed. On DC IN + PROTECT the price alone holds the plane
completely: six connections, 98.61 mm of copper, **nothing on the bottom layer
and no vias at all**.

### The heuristic has to agree with the price

Scaled by `min(STEP_COST.values())`, or it is ten times too small and A\*
degenerates into Dijkstra. Two further corrections, both from `case-studies.md`
B16 and B14:

- It must know what a diagonal costs. Estimating Manhattan × 10 while a diagonal
  step costs 24 for two Manhattan units undershoots badly, and two connections
  that took twenty seconds took over ten minutes.
- It must be O(1). A goal is a whole pad — 900 cells per layer for a 4.5 × 2.0 mm
  pad — so looping over the goal set costs 1,800 iterations on every state
  popped. A pad is a rectangle, so measure to its bounding box.

### A crossing has a floor of 0.85 mm

`MIN_BOTTOM_RUN = 0.85`. The A* search state carries a fourth field — cells
travelled on the bottom layer since the dive — and a via is forbidden while that
count is below `MIN_BOTTOM_CELLS`.

0.85 mm is not a round number picked for tidiness. Two 0.60 mm vias have their
barrels touching at 0.60 mm between centres, so 0.60 is where it stops being
physically possible; 0.85 is where the two drills still have a real gap between
them.

Without it, the cheapest way past a single blocked cell is via down, step once,
via straight back up: two 0.60 mm vias 0.1 mm apart. **That put two ETH_INT vias
in the same hole.** That is not a crossing, it is one hole.

The counter saturates at the minimum. Letting it keep climbing would multiply the
state space by the length of the board for nothing.

**The integer arithmetic is deliberate.** `int(round(0.85 / 0.10))` is **8, not
9** — the value is exactly 8.5 and Python 3 breaks a tie to the nearest *even*
integer. The minimum crossing would have been 0.80 mm, not the 0.85 the rule
argues for: a rule quietly weakened by a rounding step. It now reads

```python
MIN_BOTTOM_CELLS = -(-int(round(MIN_BOTTOM_RUN * 1000)) // int(round(GRID * 1000)))
```

which is ceiling division on integers, and gives 9.

### The longest tolerated run is 6.0 mm, and it is reported, not enforced

`MAX_BOTTOM_RUN = 6.0` — wide enough to cross a 0.5 mm power track with its
clearance and land a via either side. By the time a run is this long the top
layer has already refused the connection, and the alternative to a long crossing
is no connection at all. So `report_layers()` prints each over-length run as
`BOTTOM HAUL` and the run continues.

### The layer report measures excursions, not segments

`report_layers()` unions bottom-layer segments of the same net that share an
endpoint (union-find over track endpoints), and prints both the longest
contiguous excursion and the longest single segment.

Mitring cuts each corner into three pieces, so one crossing arrives as several
tracks. **On the table display the longest bottom segment is 18.95 mm and the
longest contiguous excursion is 30.50 mm.** The slot in the plane is the
excursion; half the violations were invisible to a per-segment check. Both
numbers are printed so that if they ever diverge sharply again it is visible.

### One bridge over parallel rivers, as a post-pass

A track getting past four tracks running side by side should dive once, run
underneath all four, and surface once. The router dived and surfaced four times:
**SETUP_N came back with eight vias, four crossings inside 8 mm.** Eleven other
nets did the same.

The cause is the cost model, and it is arithmetic. Four obstacles spread over
8 mm, each needing 1.8 mm of bottom to clear:

```
one bridge     80 cells under, 2 vias   =  8,000 + 2v
four bridges   72 cells under, 8 vias   =  7,200 + 8v
```

The single bridge wins only when `6v > 800`, that is when a via costs more than
**133**. It costs 25. The search took the four-bridge answer every time and was
right to, under the price it was given.

**Raising the via price was tried and reverted.** Two mechanisms for one problem
is worse than one, and a cost constant can only be judged by re-routing the whole
board — twenty minutes to find out whether a number is right.

So `merge_bridges.py` works on the finished board instead, where the whole row of
obstacles is visible at once rather than one obstacle at a time. Where two
crossings of a net are separated by a short top-layer hop, it deletes the two
middle vias and moves that hop down. **It runs in 0.6 seconds.**

```
signal vias   86 -> 58
top copper  2023 -> 1993 mm
bottom        94 -> 124 mm
SETUP_N        8 -> 2 vias
```

This is the worked example of the whole method: when a constant can only be
judged by re-running the expensive stage, move the job to a cheap stage that
reads the finished board.

Four constraints on the merge, each a way of breaking the board that was written
down before it could happen:

- **`MERGE_GAP = 6.0` mm.** Above this the two crossings are genuinely separate
  and the ground between them is worth keeping — a bridge is a slot in the
  plane. Sweeping the threshold shows the tool is finding the right thing:
  **4, 6, 8 and 10 mm all give exactly 58 vias**, because every gap found was
  between 0.7 and 4.0 mm and the next candidate is more than 10 mm away. 14 mm
  buys four more vias for 22 mm of extra slot.
- **Only an unbranched chain of top segments.** A fork means the copper is
  carrying more than this crossing's traffic, and moving it down takes the
  branch with it.
- **All or nothing per merge.** The replacement list is built in full first and
  set to `None` on the first blocked segment. The first version moved what it
  could and deleted the vias regardless: **eight segments had nowhere to go and
  their nets were left in two pieces.**
- **Real segment-to-segment distance, never a bounding box.** A bounding-box test
  was tried and **rejected eight perfectly good moves**: a 45° diagonal has a box
  far larger than the copper in it, so two tracks passing 2 mm apart looked as
  though they overlapped.

---

## 3. Ground: poured, never routed

**GND is never routed as tracks.** `main()` skips it when grouping pads by net.
It is poured on both layers by `zones.py` and stitched, so every ground pad
connects through copper rather than through 34 hand-routed branches.

### Pour settings

| Setting | Value | Reason |
|---|---:|---|
| edge inset | 0.55 mm | just past the 0.50 mm copper-to-edge rule, so poured copper never lands exactly on the limit |
| clearance | 0.20 mm | board-wide |
| minimum thickness | 0.25 mm | the thinnest copper the fill will keep — anything narrower is dropped instead of poured as a sliver. Same figure as `WIDTH_SIGNAL` |
| thermal gap | 0.25 mm | inert on this board; see below |
| thermal bridge | 0.50 mm | wide relative to the gap, so a spoke into an 0603 pad cannot starve. Also inert; see below |

**Pad connection is solid, not thermal relief** (`connect_pads yes`). Thermal
reliefs are friendlier for hand soldering and were not usable: several GND pads
are boxed in closely enough that only one spoke can form, KiCad requires two
(the project file's `min_resolved_spokes` is 2), and DRC reported starved
thermals. Solid connection also gives the converter the lowest-impedance return,
which matters more here than the two pads soldered by hand.

That is why the two thermal numbers above are inert: with solid connection no
relief is ever formed, so nothing reads them. They are written into the zone
because the zone format carries them, and they are sized so that switching back
to reliefs would not immediately fail DRC again.

### Stitching runs in three passes, in a fixed order

The order is by how load-bearing each pass is, **because an earlier via wins the
space**:

1. **A return via beside each signal via.** A signal changing layer moves its
   return current from one plane to the other; without a nearby ground via the
   return detours around the whole board and the pair becomes a loop antenna.
   The design review flagged this on the SPI clock, the noisiest net here.
   `RETURN_VIA_RADIUS = 0.95` mm — well inside the 1.8 mm the EMC rule asks for
   — falling back to 1.2 then 1.5 mm, eight candidate positions per radius.
2. **One via per ground pad, found by flooding.** This is correctness, not
   tidiness.
3. **A lattice over the rest.** `STITCH_PITCH = 7.0` mm.

### Ground-pad ties are found by flooding, never by trying points on a ring

The plane is on the bottom layer and every ground pad is on top, so a pad reaches
the plane only through whatever piece of top pour it sits in — and the tracks
above cut that pour into pieces. **A fragment with pads in it and no via is a set
of ground pads wired to each other and to nothing else.**

Two weaker versions were measured on this board:

| Method | Fragments left with pads and no via |
|---|---:|
| candidates on rings around the pad | 7 |
| rings, plus straight-line reachability | 3 |
| breadth-first flood through the pour | 0 |

Among the three the second version left were one holding the 3.3 V regulator's
ground pin and another holding both of the buck's output capacitors.

`flood_for_via()` does breadth-first over the top layer through cells that are
free or already GND, and **stops at any cell owned by another net — which is
exactly the fragment boundary**. By construction the via it finds is in the pad's
own fragment, and by breadth-first it is the nearest one there is.
`TIE_SEARCH_CELLS = 80` (8 mm); a pad with no room within that is reported by
name rather than quietly left ungrounded.

### The tie search tries a comfortable margin first, then the merely legal one

`STITCH_EXTRA_CELLS = VIA_BASE_CELLS + 3`, so the first attempt asks for 0.3 mm
more than the rules require. That extra is a courtesy to whoever reworks the
board, not a rule, and **C18's ground fragment is 1.7 mm across — room for a via,
not room for a via plus a courtesy.** A ground pad with no tie at all is worse
than a tie at the clearance the fabricator actually holds, so it falls back to
`VIA_BASE_CELLS`.

### Stitching spacing

`MIN_VIA_SPACING = 1.0` mm centre to centre, against a hole-to-hole fabricator
rule of 0.25 mm. Every candidate is tested with `via_fits()` at full via radius:
checking only the single centre cell **put a stitching via 0.05 mm from a signal
track**.

### The lattice pitch, and why it is a lattice

7.0 mm, on a plain square lattice. It is not staggered: the candidates are
`BOARD_L + 7.0 × (i + 0.5)` by `BOARD_T + 7.0 × (j + 0.5)`, a regular grid set
half a pitch in from the board's top-left corner so that no candidate starts on
the board edge.

At 2.4 GHz a wavelength in FR4 is about 60 mm, so 7 mm is roughly a tenth of
one. Points that do not fit are **skipped, not forced**, which thins the lattice
under the parts and fills it in over open copper — which is where it is wanted.

Revision A instead named eight anchor points by eye ("above the gateway socket",
"under the receptacle") on a 70 × 45 mm board that no longer exists. On the new
board they landed nowhere useful and **the pours came back in thirteen
disconnected pieces**.

---

## 4. Routing order

### Inside a block: closest pair first, and the third pad joins the copper

`route_group.py` routes one block at a time. `links()` ranks every pair of pads
in the block that share a net by how far apart they are, and takes them shortest
first. A short connection has the fewest ways to go wrong and takes the least
room, so routing it early costs the ones after it almost nothing — while a long
one routed early lies across the block and every short one detours round it.

**Ranking pairs by distance chooses the ORDER. It does not choose the TARGET.**
A three-pad net has two links to make; once the first is copper, the third pad
joins *the net*, not the pad the ranking happened to pair it with. `Joined`
carries the cells each component occupies — its pads to begin with, and whatever
`emit()` returns as it grows — and the search is handed one whole component as
its starts and the other as its goals:

```python
starts = joined.copper(first["ref"])
goals  = joined.copper(second["ref"])
```

Routing to the pad instead sent D1.1 twenty-one millimetres to a net it could
meet at six, and failed outright once the block filled up.

**`union()` runs after `emit()`, never before it.** Using `if not
joined.union(a, b): continue` as the loop guard merges the two components
whether or not the routing succeeded, so a failed link marks its pads joined and
the *alternative* link that would have closed the net is skipped as redundant.
Two nets finished in two pieces and the run reported one failure. For the same
reason the summary reports whether each **net is whole**, not how many links
were made.

### Blocks are routed inside first, and the split is by pad, not by net

Pass one is every connection that lives inside one block; pass two is everything
else. (Spec B7b, `route_board.by_pass()`.)

**A router that takes nets in one flat list sends an inter-block net straight
through the middle of a block, and that block's own short connections then detour
around a track that had no business being there.** Routing blocks first puts the
detours on the long nets, which are long anyway.

The split is by **pad**, and a net can appear in pass one for the pads it has in
a block and again in pass two for the rest. Splitting by net alone was tried and
failed: V_PROT reaches from the DC input across to the regulator, but two of its
pads — the FET's drain and the TVS — are neighbours inside the DC block, and that
link is as internal as any other. Left to pass two, **V_IN had already crossed
the block and closed the only approach to the TVS.**

Block membership is read off the board's real KiCad groups
(`block_of_footprint()`), not from a second copy of the layout, so the router
cannot disagree with the placement.

`route_net()` takes a `seed` of cells the net already occupies, so pass two
continues the tree pass one started rather than beginning again.

### Priority, in six groups

`PRIORITY`, applied within each pass:

| # | Group | Nets |
|---|---|---|
| 1 | the switching loop | `SW_NODE`, `BOOT`, `FB` |
| 2 | the input chain | `V_IN`, `V_FUSED`, `Q1_GATE`, `V_PROT` |
| 3 | the rails | `+5V`, `+3V3`, `GW_5V`, `RADIO_5V`, `GW_3V3` |
| 4 | the inter-processor UART | `GW_TX_MCU`, `GW_TX`, `GW_RX_MCU`, `GW_RX` |
| 5 | SPI to Ethernet, clock first | `ETH_SCK`, `ETH_MOSI`, `ETH_MISO`, `ETH_CS`, `ETH_INT`, `ETH_RST` |
| 6 | button, then the indicators | `WIFI_LED_K`, `RADIO_LED_K`, `SETUP_N`, then `PWR_LED_A`, `WIFI_LED_A`, `RADIO_LED_A` |

**The switching loop goes first on the whole board.** It is the shortest copper
here and the only copper whose length changes how a part behaves. It is also
what happened when it went second: **routing V_PROT into the regulator's VIN pin
first walled in the switch pin next door, and the inductor could not be reached
at all.**

**LED cathodes route before anodes.** A cathode runs 44 mm back to the gateway
that sinks it; an anode is a 3 mm drop inside its own block. The anode is the one
that can afford to detour.

Blocks themselves are taken in the order `place_board.BLOCKS` declares them, so
the routing log and the board read top to bottom the same way.

### The first pad of a net seeds the tree in the board's own order

Deliberately *not* sorted by position. Sorting the seed by position instead
**cost SW_NODE its connection to the regulator's switch pin**, because the tree
grew in from the far side and closed the pin in before reaching it. After the
seed, `route_net()` takes whichever remaining pad is nearest to anything already
connected.

### An unreachable pad stays in the connected set anyway

On failure, `route_net()` does `connected |= goals` and carries on. Dropping
unreachable targets was measured and took the board from **2 unreachable pads to
8**, because V_PROT shattered from two islands into seven.

---

## 5. Corner geometry

**No right-angle corners. Each turn is two 45° bends.** (Spec B6.) The outside of
a right angle etches to a point that traps etchant and can undercut, and the
extra copper at the elbow is a small discontinuity on a fast edge.

The ban has **no exception and no fallback**. A change of direction offered to
the search is one eighth of a circle; anything sharper is not a neighbour at all:

```python
angle = min((a - b) % 8, (b - a) % 8)
if angle > 1 and not ALLOW_RIGHT_ANGLE:
    continue
```

`ALLOW_RIGHT_ANGLE` exists so the ban can be lifted in a diagnostic run and the
difference measured. Nothing on the routing path ever sets it.

### The shape: long runs, small cuts

The 45° cut is the **short** part of a corner, not the long part. The reference
is `lib/spiral.py`, which draws a five-turn planar coil in legal
geometry: 5.2 mm straight sides, 1.98 mm cuts, a ratio of about 2.6.

Three settings produce that shape, and they do different jobs:

| Setting | Job |
|---|---|
| `DIAGONAL_PENALTY = 1.7` | what a 45° millimetre costs against a straight one |
| `MIN_DIAGONAL = 1.0` mm | the shortest cut that reads as a decision, not a grid artefact |
| `TURN_COST = 50` | half a millimetre of travel, so the search does not wander into a bend |

**The penalty is the one that sets the shape.** Above √2 a straight pair is
cheaper than the diagonal that covers the same offset, so straight runs win and a
diagonal appears only at a corner where one is compulsory. There is deliberately
**no maximum cut length**: a maximum chops one long diagonal into two long
diagonals, because the reason the diagonal was long was never a missing limit —
it was that a diagonal millimetre cost the same as a straight one. See B15.

`MIN_DIAGONAL` is carried in the search state as a **saturating step count**.
It was carried as a truncated bucket count for one revision, which made it
unsatisfiable and every corner on the board unbuildable — the single most
expensive bug in the router, written up as B13. If you touch this counter, read
that first.

### The retired mitre pass

`MITRE = 0.4` mm and `mitre_corners()` are still in the file and are **no longer
on the routing path**. They belong to the era when the search could only move
along the four compass directions and every corner was a right angle that had to
be trimmed afterwards. The search draws real diagonals now, and a 0.57 mm mitre
is not one of them. The constant survives in `design.toml` as history.

### `emit()` returns the copper it laid, not the path it was given

This is the single most important line in the router, and it is there because of
a bug that could not be fixed anywhere else.

`route_net()` used to grow its connected set from the path A* returned — which is
the path *before* mitring. `mitre_corners()` replaces each right-angle corner
with a diagonal that skips the corner cell. So **up to two cells per corner sat
in the connected set with no copper under them**. A* gives every start a cost of
zero and never checks a start for copper, so the outermost ghost was the cheapest
place for the net's next branch to begin — and that branch was laid starting in
mid-air.

It is not a hypothesis. On the routed board **24 tracks had a dangling end, and
seven of them sat 0.2828 mm from their own net's nearest copper — which is
`MITRE / √2` exactly**, the corner the mitre cut off.

It is also why stub pruning could never converge: deleting a ghost-started branch
leaves the next track hanging, and the whole branch unravels back to its pad. No
anchoring test could have fixed it; the cause was upstream.

```python
connected |= emit(board, net_code, net_name, segments, vias, occ)
# From the copper, not from the path.
```

### One diagonal per turn: `straighten.py`, after routing

Mitring each corner of a grid staircase decorates the staircase rather than
removing it. A grid search turns by stepping — right, down, right, down — so
**half the segments on the routed board were shorter than 0.6 mm and 155 of them
were a single 0.1 mm grid step.** What should be one line was a shiver of them.

**The rule: if a track turns, the turn is one 45° diagonal.**

```
signal segments  710 -> 605, over 36 chains
DRC errors         0 -> 0
warnings           1 -> 2  (a 0.12 mm neck where two +5V tracks meet)
```

**Those numbers predate the halo fix at the end of this section.** They were
measured while the pass claimed each track's bounding box; claiming the true
halo frees up the space around every mitred corner, and `straighten.py`'s own
comment puts the result at "far more" than 36 chains. The run has not been
re-measured since, so treat 605 as a ceiling and 36 as a floor.

Four attempts failed first, and each failure shaped the fifth:

- **Straightening inside the router, as each net was laid: five pads finished
  unreachable.** A diagonal cuts across a corridor an L-shaped path would have
  left open, so every net straightened early took the space a later one needed.
  The work has to happen after all the routing, when there is nothing left to
  starve.
- **Three passes that measured clearance themselves, on the copper: 39, 39 and 41
  DRC violations.** Reimplementing DRC is not a small job and getting it 95 per
  cent right is worth nothing. `straighten.py` rebuilds `route_board`'s own
  occupancy grid instead — minus the net being worked on — and asks it the same
  question the search asks. That grid is what produced a clean board in the first
  place.
- **Chain members were held as positions in a list that was being edited.**
  Removing one chain shifted every index after it, so the second chain of a net
  deleted whichever segments had slid into its old places: **44 dangling ends, 34
  broken nets.** They are held as the segments themselves now.
- **Endpoints were snapped to the 0.1 mm grid and written back rounded.** A pad
  is wherever the footprint puts it, so a track that ended on one moved off it —
  **34 nets unconnected**. The exact position of every original point is kept and
  restored.

One more detail worth carrying: when it rebuilds the grid, `straighten.py` claims
a track's halo **cell by cell along the track, not as one rectangle end to end.**
`emit()` claims the box, which is safe because it only over-claims; here it is
not harmless. The bounding box of a 45° run is a square with the copper on its
diagonal, so every mitred corner on the board would be holding a square of empty
space, and the straight lines this pass wants to draw run straight through those
squares.

The grid is rebuilt once per net — 28 nets, about a minute, against twenty
minutes for a re-route. That is the trade the whole pass rests on: a cheap stage
that reads the finished board can be run again on a whim, and the router cannot.

One correction to carry: the script's docstring says 28 rebuilds, and the code
does more than that. `main()` rebuilds the grid again after every chain it
actually changes, so that the next chain is measured against what this one now
occupies. 28 is the floor, not the count.

---

## 6. Stub policy

**Copper that connects at one end and goes nowhere is removed.** (Spec B7.) A
stub carries no current, radiates as an unterminated line, and makes the board
harder to read.

### Ask KiCad's connectivity engine, do not re-derive it

`prune_dangling()` calls
`connectivity.TestTrackEndpointDangling(item, False)` — the same engine that puts
"dangling track" in the DRC report.

It used to be a geometric test and it kept eating real copper. Three attempts on
the table display went:

| Attempt | Result | Baseline |
|---|---|---:|
| 1 | 56 tracks deleted, 10 nets broken | 4 unconnected |
| 2 | 9 unconnected, 4 dangling vias | 4 |
| 3 | 109 items deleted, 10 unconnected | 4 |

The test looked reasonable — an end is anchored if another track of the same net
passes through it — and its tolerance was written as

```python
if abs(cross) > 1000:        # 1 um in KiCad's nm units
```

which is not 1 µm of anything. `cross` is twice the area of the triangle, so it
scales with the length of the track being tested against; dividing through, the
tolerance it actually allows is `1000 / length`. **On a 10 mm track that is one
ten-thousandth of a nanometre.** The test demanded exact collinearity, and every
join that missed by a rounding step read as dangling.

Asking the tool that will judge the board is cheaper and safer than re-deriving
its answer from the finished copper.

### The policy around the call

- **Poured nets are skipped.** A pour connects to a track by covering it, not by
  meeting it end to end, and the pours are not filled until `verify.sh` runs. GND
  is skipped **by name** as well as by looking for a pour, because at this point
  `GetAreaCount()` is zero and every ground stitching via — which by design
  touches no track at all — would be offered to the test.
- **Vias only once the round's tracks are gone.** A via is dangling when nothing
  is left meeting it, which is not knowable until the tracks are actually
  removed. Testing both in one pass is how the earlier version ended up asking
  whether a via was held by a track it had already condemned.
- **Two rounds is the budget.** `board.Remove()` followed by re-enumerating the
  board poisons the swig layer progressively: **the third round raises
  "SwigPyObject is not iterable" out of `board.GetTracks()` itself, losing the
  whole routing run.** (See the traps document — the trigger is the
  re-enumeration, not the `RecalculateRatsnest()` the comment blames.)
- **It refuses to hide a problem.** If the unconnected count rose, it raises
  rather than saving: removing a track whose end connects to nothing cannot
  disconnect anything, so that means the dangling test and the ratsnest disagree.
  Anything left dangling after two rounds is reported as *"the router laying
  copper that starts nowhere, not copper to be trimmed"* — a router bug, not a
  trimming job.

---

## 7. Placement: blocks

**A component is declared inside a functional block and positioned from that
block's corner.** The grouping is structural: moving a block moves everything in
it. (Spec B5, `place_board.BLOCKS`.)

Each block becomes a real KiCad group, draws its outline on `Dwgs.User`, and puts
its name on silkscreen. They are the same nine blocks the schematic uses, in the
same order, so someone holding the bare board and the schematic sees the same
picture twice. The measure is whether someone looking at the bare board can see
what each region does without the schematic in front of them.

### Once placed, a part does not move

**A routing failure is never the argument for moving a part.** A move
invalidates every track already drawn near it, so each move buys one connection
and costs a round of ripping and redrawing; the work stops converging and the
session turns into a loop of delete-and-redraw.

When a connection will not go, the levers are the **routing order** and the
**cost constants**. Both are cheap, and neither invalidates finished copper. So
the router's failure message names those two and does not mention the placement.

That is not the same as saying a placement is never reconsidered. Q1 was turned
90° after **five** configurations had been measured and reported — and the
measurement is what made it the right call rather than a guess: the gate had 9
to 12 mm of clear board around it on an empty grid, so the problem was never
room. It was three nets arriving on one face of a SOT-23. What the rule forbids
is moving a part *because the router said no*; what it permits is a deliberate
placement decision taken once, with the numbers in front of it.

### The frame, and one copy of it

100 × 92 mm (`LEFT, TOP = 100, 80`; `RIGHT, BOTTOM = 200, 172`). **Width stays at
100 mm for commercial reasons, not electrical ones:** low-cost fabricators price
a two-layer prototype in a 100 × 100 mm bracket, so growing sideways costs real
money and growing downward costs nothing. When the layout needed room, it grew
down.

**Every script takes the frame from `place_board.py` by importing it.** Both
`route_board.py` and `zones.py` do. This is not style. `zones.py` kept its own
copy and **still said 150.0 for the bottom edge after the board grew to 172.0, so
the pour polygon stopped 22.5 mm short. Both radio sockets, both antenna areas,
the SETUP button and half the indicators were outside the ground plane — on a
board whose entire routing policy assumes there is one.**

(`design.toml`'s `[board]` section is now a third copy of those four numbers.
Wiring the config layer in has to *replace* the import, not sit beside it.)

### Side margin: 9 mm, left and right only

`SIDE_MARGIN = 9.0`. No block may start within 9 mm of the left or right board
edge. That strip belongs to the mounting hardware: an M3 screw head or standoff
is about 6 mm across and its hole centres are 4 mm in, so it covers everything
out to x=107 on one side and from x=193 on the other.

**Top and bottom have no such margin** — the connector row has to touch the top
edge and the antennas have to reach the bottom.

### Three checks, cheapest first

| Check | When | Cost | Catches |
|---|---|---|---|
| `check_layout()` | before `pcbnew` is opened at all | milliseconds | block overlaps, M3 clearance (3.2 mm half-box), side margin, running off the board |
| `check_courtyards()` | after placement, before the save | seconds | two parts colliding inside one block |
| DRC | end of the pipeline | ~60 s | everything else |

`check_layout()` returns exit code 2 before `LoadBoard` is ever called. **A DRC
round trip takes a minute and reports the symptom; this reports the cause in
milliseconds. The first version of this layout had four block overlaps, and every
one arrived as a handful of confusing courtyard violations between parts that had
nothing to do with each other.**

`check_courtyards()` runs on the placed footprints' F.Cu courtyards and names the
pair — `"L1 <-> U1 in 5V BUCK, overlap 1.4 x 2.0 mm"` — instead of letting it
arrive later as an anonymous DRC line. `check_layout()` only knows block
rectangles, so it can never catch this.

It compares **bounding boxes of those courtyards, not the courtyard polygons**.
That over-reports an L-shaped or rotated part, which is the safe direction for a
check that refuses to save — a false stop costs one look, a missed collision
costs a board. It is the opposite call from `merge_bridges.py`, which had to
measure real segment distance, because there a false positive silently threw
away good work.

If either reports, `main()` prints "board not saved" and returns 2.

### Fiducials go in the side margins, three of them, not in a line

`FIDUCIALS = [(104, 96), (196, 96), (104, 152)]`. The first set put one at
(150, 138.5), **in the gap between two rows — which is the channel every
inter-block connection uses.** A fiducial asks for 0.60 mm of copper clearance
and opens its solder mask 0.50 mm past its edge, so it is a 3 mm wide obstacle
sitting in the middle of the traffic.

Three points not in a line is what lets the placement machine resolve rotation.

### Placement follows the part's real pinout, not the schematic's arrangement

The TPS5430 brings BOOT and FB out on its left side and ENA, GND, VIN and PH out
on its right. So the feedback divider went left, and the catch diode, input
ceramics and bulk went right.

The first version put the input capacitors on the left. **The input loop then had
to travel around the package to reach VIN, and once PH had left for the inductor
the router could not reach that pin at all.**

A buck's input loop — input capacitor to VIN, through the switch, out of PH to
the catch diode, back to the capacitor's ground — carries the whole switched
current with nanosecond edges. It is the one loop on this board whose physical
area changes how the part behaves, so it was laid out first and everything else
fitted around it. The input ceramics are stacked in one column rather than spread
over two so the inductor can come 3 mm closer to PH.

### Each LED's resistor sits directly above its LED, not beside it

R6/D6, R7/D7 and R8/D8 are each 3 mm apart in the same column.

Beside it, the chain reads supply, resistor, cathode, anode from left to right —
so **the anode track had to climb over and around the cathode pad to reach the
far side of the same part, and in doing so it closed the only approach the
cathode had. That was the one connection on the board the router could not
make.** Above it, each anode is a 3 mm drop from its own resistor and every
cathode leaves west unobstructed, which is where all three are going: the gateway
sinks them.

### The indicators sit between the two radios, not beside one of them

`GATEWAY` at x=109, `INDICATORS + SETUP` at x=137, `TABLE RADIO` at x=165.

The gateway drives all three LEDs and the button. With the indicators at the far
end of the row, **the radio LED's return had to cross 72 mm of a board that every
other net had already been routed across, and it was the one connection that
could not be made.**

It also doubles the separation between the two U.FL connectors — from 28 mm to
**56 mm** (U3 at x=122, U4 at x=178) — which is free isolation between two radios
transmitting in the same band. Note that the spec (B11) and `preview_layout.py`
both still say 28 mm. **The block table is what builds the board; take the number
from there.**

### The layout is argued about in a browser before pcbnew writes anything

`preview_layout.py` draws the board as an HTML page from the same `BLOCKS` table
and the real footprint courtyard boxes after rotation, and runs the same
`check_courtyards()` and `check_edges()`. It writes only
`build/layout-preview.html` and **never touches the board**; it invalidates no
stage.

A KiCad render is the last artefact in the pipeline, which makes it the most
expensive place to discover that a block is in the wrong corner. On the page a
block moves for the cost of one line in `BLOCKS`, and because the geometry is
shared it is a preview rather than a sketch. (Spec B12.)

---

## 8. What must reach a board edge

**A connector that does not reach its edge passes every DRC there is.** The jack
was first placed from a guessed pad-to-face distance and **landed 3.4 mm inside
the board: no violation, no warning, and no plug would ever have seated.**

So parts that must reach an edge are declared, with the edge and the overhang
they are allowed:

```python
EDGE_PARTS = {
    "J1": ("top", 0.0, 1.0),   # DC barrel jack
    "U5": ("top", 0.0, 1.0),   # RJ45 / Ethernet module
}
```

`check_edges()` measures the placed courtyard box against the named board edge
and refuses to save if the overhang is outside the range. Negative overhang means
the part stops short.

Concretely for J1: rotation 270 turns the jack's opening from −X to −Y; pad 1 is
the centre pin and the barrel face sits 10.24 mm ahead of it, so `dy = 10.0`
leaves the face 0.24 mm proud of the board edge — the same small overhang the
RJ45 has, and what lets a plug seat fully instead of stopping against the
enclosure wall.

### Which parts need an edge, and why

| Part | Edge | Reason |
|---|---|---|
| DC jack (J1) | top | its barrel opening is the plug's only way in |
| RJ45 (U5) | top | the cable leaves the enclosure there |
| both U.FL antennas | bottom | the face opposite the cables, so no coax is threaded back over the board |
| SETUP button | reachable | 2 mm tall against modules at 11 mm and an RJ45 at 23.6 mm |

**Both cable connectors share the top edge** (spec B11). That is a request from
the enclosure, not from the electronics: one face gets both cut-outs and the
other five stay plain. It is also the single constraint that shaped the layout —
it forces the two deepest parts into the same row, the Ethernet module's 28 mm
depth then sets that row's height, and the board went to 92 mm tall to buy it.

Note that only J1 and U5 are *asserted*. The antennas and the button are argued
for in the spec and honoured by the block coordinates, but nothing refuses to
save if they move. That is a gap, not a decision.

---

## 9. Rules that are written down but not wired in

Carry these forward honestly; a reader who assumes otherwise will waste a day.

| Claim | Reality |
|---|---|
| "The scripts read `design.toml`" (its own header) | No script imports it or `lib/config.py`. Every number is still a module constant. The values agree today; nothing enforces it. |
| `min_segment = 1.0` in `design.toml [shape]` | Not read by any script. `straighten.py` has no such constant. |
| The pipeline table in `design.toml` | Lists ten stages and does not include `straighten.py`, which is committed and runs between `merge_bridges.py` and `zones.py`. Nothing else references it either. |
| `stitch` as a pipeline stage | It is `add_stitching_vias()` called inside `route_board.main()`. Changing a stitching number costs a full 20-minute re-route, not the 63 s the table reports. `design.toml` says so itself. |
| `route_board.py`'s docstring: "every track, via and zone it made last time is deleted first" | Stale. It deletes nothing — `require_clean_board()` exits if the board carries any track. `zones.py --strip` removes the copper as text first. |
| Where the strip sits | `design.toml` puts it inside the route stage (`zones.py --strip && route_board.py`); `route_board`'s own docstring puts it before placement. Both work, because stripping only removes copper and zones. Pick one and say so. |
| `escape_connector()` | Dead on this board, but still called. `ESCAPE_CONNECTOR = None`, so no pad reference ever matches and zero lanes are laid. |
| `connector_order()` and `connector_first_pads()` | Deader: `main()` never calls them at all. The table display's `main()` does, which is where their reasoning can be seen working. The machinery is kept for a future board with a fine-pitch connector; the `ESCAPE_PATHS` entries name revision A's nets. |
| `MANUAL_ROUTES` | Empty on purpose. A hand-drawn escape was tried and removed: `add_track()` lays copper **without consulting the occupancy grid**, so a waypoint list that looked right on paper ran through F1's pad and R1's ground pad and shorted three nets. Anything added there must be checked against the board, not reasoned about from coordinates. |
