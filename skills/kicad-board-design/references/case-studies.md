# Case studies: what went wrong, and the rule it bought

Every entry here is a mistake this project actually made while designing two
PCBs entirely from Python scripts. Each states the belief that produced it, the
evidence that broke the belief, the fix, and the rule worth carrying forward.

The numbers matter more than the prose. "The pruner deleted 56 tracks and broke
ten nets" tells you what a bad cleanup pass looks like; "be careful with
pruning" does not.

**The commit hashes in this file name a history this repository does not carry.**
This method and its boards were extracted from the project they were built in,
and that project's git history did not come with them; the hashes are here as
provenance for where each measurement came from, not as something to look up.

**Where the evidence comes from.** Every claim below was read from the
on-disk file it cites, at commit `4d0765a`, or from the commit message that
recorded the measurement. Line numbers drift; the function and constant names
do not, so both are given.

**The board carries a different route from the one these numbers describe.**
Commit `4d0765a` stripped every track, via and zone — 605 segments and 192 vias —
to start the routing again in the search rather than in post-passes on finished
copper. The placement is untouched. The board was then re-routed, and what is on
disk today is 305 segments, 12 arcs, 95 vias and two poured ground planes. So
opening `base-station.kicad_pcb` will not reproduce the measurements below; they
belong to the run that was thrown away, and the scripts that made them are still
the scripts. `examples/base-station/ROUTING-LOG.md` carries the routing on from
there.

**Two of the entries are still live problems**, not history: the settings file
is not wired into anything (E2), and the ground stitching is not the separate
stage the pipeline table says it is (E3). They are here because the reader will
otherwise trust a document that is ahead of the code.

---

## At a glance

| # | The belief | What it cost |
|---|---|---|
| **A** | **Placement** | |
| A1 | A connector at the right coordinates is placed correctly | a DC jack 3.4 mm inside the board, no plug could ever seat |
| A2 | Blocks not overlapping means parts do not overlap | four block overlaps arriving as unrelated courtyard violations |
| A3 | A fiducial is small, so it fits in any gap | a 3 mm obstacle in the channel every inter-block net uses |
| A4 | Lay the board out the way the schematic reads | the regulator's PH pin unreachable, input loop round the package |
| A5 | The LED resistor goes beside its LED | the one connection on the board the router could not make |
| A6 | Indicators go beside the block that drives them | a 72 mm return across a fully routed board |
| **B** | **The router's cost model and search** | |
| B1 | Ban signals from the ground layer | a hard ban has no escape hatch for the last three connections |
| B2 | A via down and straight back up is a crossing | two ETH_INT vias in the same hole |
| B3 | `int(round(0.85 / 0.10))` is 9 | it is 8; the rule was silently 0.80 mm |
| B4 | The A* heuristic is the cell count | ten times too small, so A* degenerated to Dijkstra |
| B5 | The finer the routing grid the better | 3.7 M cells per layer, no route in ten minutes |
| B6 | Size a halo for the track being routed | 63 clearance violations |
| B7 | A contested halo cell belongs to somebody | copper straight through a gap, then 0.075 mm clearance |
| B8 | An over-large halo is harmless | the regulator's switch pin unreachable inside its own block |
| B9 | The board default clearance is the clearance | a "legal" track two DRC violations from a fiducial |
| B10 | Split the routing passes by net | V_PROT's TVS closed in before pass two reached it |
| B11 | Net order barely matters | the inductor could not be reached at all |
| B12 | Drop an unreachable pad and move on | 2 unreachable pads became 8 |
| B13 | A counter in the search state counts | it counted 0, 0, 0; every corner was bought with two vias |
| B14 | "Top layer first" is a separate search pass | a 14.89 mm connection routed as 50.07 mm of copper |
| B15 | A diagonal that costs what it covers is priced right | one 8.2 mm sweeping cut across an 11 mm block |
| B16 | A heuristic is cheap because the formula is short | 1,800 iterations per state popped |
| B17 | The list of links says which pads to connect | a third pad routed 21 mm to a net it could meet at 6 |
| B18 | Mark the pads joined, then route them | two nets silently left in two pieces, reported as done |
| B19 | A search that returns nothing found nothing | two routable connections called impossible, and a placement blamed |
| B20 | A pad reference identifies a pad | a SOT-223 tab silently left unconnected and reported as finished |
| B21 | Rip a net by name to re-route its block | a finished block's copper deleted by the next block's run |
| B22 | A run ends where it turns | it also arrives and it also vias; found one at a time, a re-route each |
| B23 | A pad rule applies to every track near the pad | corridors where nobody could turn, and four vias buying two corners |
| B24 | The router is how you route | on an empty layer it floods: 20 M cells, 5 GB, nothing drawn |
| **C** | **Post-passes on a finished board** | |
| C1 | Fix it in the router | twenty minutes to judge one constant |
| C2 | Straighten each net as it is laid | five pads finished unreachable |
| C3 | Measure clearance yourself, on the copper | 39, 39 and 41 DRC violations, three times |
| C4 | A bounding box is close enough | eight good moves rejected as collisions |
| C5 | Move what you can, skip the rest | eight nets left in two pieces |
| C6 | Hold chain members as list indices | 44 dangling ends, 34 broken nets |
| C7 | Snap to the grid and write it back | 34 nets unconnected |
| C8 | Merge every crossing you can find | a threshold nobody could justify |
| **D** | **Copper the scripts left behind** | |
| D1 | The path the search returned is the copper laid | branches laid starting in mid-air; the prune could never converge |
| D2 | Finding a dangling stub is a geometry problem | 56 tracks deleted, 10 nets broken |
| D3 | Loop the cleanup until it converges | round three lost the whole routing run |
| D4 | Ground is a net, so route it | 34 hand-routed ground branches |
| D5 | Ring candidates round a pad will find a via spot | seven pour fragments with pads and no tie |
| D6 | One clearance figure for the stitching | C18's ground fragment is 1.7 mm across |
| D7 | Check the via's centre cell | a stitching via 0.05 mm from a signal track |
| D8 | Pick the stitching anchors by eye | pours in thirteen disconnected pieces |
| D9 | Thermal reliefs are the friendly default | starved-thermal DRC errors |
| **E** | **The scripts and the pipeline** | |
| E1 | Each script may keep its own copy of the board frame | the ground plane missing from a quarter of the board |
| E2 | The config file is the source of the numbers | it is not, and the file says it is — **live** |
| E3 | Stitching is a pipeline stage | it is a function call in the router — **live** |
| E4 | ERC passing means the schematic is right | a rotation sign swapped both pins of every rotated part |
| E5 | A library fix reaches the board | a footprint fix silently ignored for a debugging round |
| E6 | A hand-drawn route is easy to add | three nets shorted through two pads |

---

# A. Placement

## A1. A connector at the right coordinates is placed correctly

**The belief.** If the footprint is at the coordinates the layout calls for and
DRC is clean, the connector is placed.

**What broke it.** J1, the DC barrel jack, was positioned from a guessed
pad-to-face distance and landed 3.4 mm inside the board edge. Nothing reported
it. It is not a rule violation — no clearance is breached, no courtyard
overlaps, ERC and DRC both pass — and the part is simply useless, because the
plug stops against the enclosure wall before it reaches the socket.

**The fix.** `place_board.EDGE_PARTS` declares the requirement as data:

```python
EDGE_PARTS = {
    "J1": ("top", 0.0, 1.0),
    "U5": ("top", 0.0, 1.0),
}
```

`check_edges()` measures each named part's real `F.Cu` courtyard box against
the named board edge and reports anything outside the overhang range. `main()`
prints `board not saved` and returns 2. The jack is now rotated 270 with
`dy 10.0`, which leaves its face 0.24 mm proud of the edge — the same small
overhang the RJ45 has.

**The rule.** DRC checks whether copper is legal, never whether a part does its
job. If a part has a mechanical requirement, declare the requirement in the
placement script and assert it there.

## A2. Blocks not overlapping means the parts do not overlap

**The belief.** One geometric check is enough if it covers the layout.

**What broke it.** Two different failures at two different scales. The first
version of the revision B layout had four block overlaps, and every one of them
arrived as a handful of confusing courtyard violations between parts that had
nothing to do with each other — the symptom, sixty seconds and one DRC round
trip away from the cause. Later, with the blocks correct, parts collided
*inside* a block, which the block-rectangle check cannot see at all.

**The fix.** Three checks at three prices, cheapest first, each refusing to
save:

| Check | Knows about | Cost |
|---|---|---|
| `check_layout()` | block rectangles, M3 holes as a 3.2 mm half-box, the 9 mm side margin | milliseconds, before `pcbnew` is opened |
| `check_courtyards()` | the bounding box of each placed footprint's real `F.Cu` courtyard, named in pairs | after placement, before the save |
| DRC | everything | ~60 s, last |

`check_courtyards()` names the pair and the amount, in the block's own
language — its docstring gives the shape as `L1 <-> U1 in 5V BUCK, overlap
1.4 x 2.0 mm`. `main()` runs
`check_layout()` first and returns 2 without loading the board at all.

**The rule.** Put the cheapest test first, and make each test report the cause
in its own vocabulary rather than the symptom in DRC's.

## A3. A fiducial is small, so it fits in any gap

**The belief.** Mechanical parts with no net do not interfere with routing.

**What broke it.** The first fiducial set put one at (150, 138.5) — the gap
between two rows of blocks, which is the channel every inter-block connection
uses. A fiducial asks for 0.60 mm of copper clearance against the board's 0.20,
and opens its solder mask 0.50 mm past its own copper. It is a 3 mm wide
obstacle sitting in the middle of the traffic.

**The fix.** `FIDUCIALS = [(104.0, 96.0), (196.0, 96.0), (104.0, 152.0)]` — all
three inside the 9 mm side margins where nothing routes, and deliberately not in
a straight line so the placement machine can resolve rotation.

**The rule.** A part with no net still occupies routing space, and sometimes
more of it than its copper suggests. Put the mechanical parts where the routing
is not.

## A4. Lay the board out the way the schematic reads

**The belief.** The schematic arrangement is a reasonable starting point for the
physical arrangement.

**What broke it.** The first version of the `5V BUCK` block put the input
capacitors on the left of the TPS5430. The chip brings BOOT and FB out on its
left side and ENA, GND, VIN and PH out on its right. So the input loop had to
travel all the way around the package to reach VIN — and once PH had left for
the inductor, the router could not reach that pin at all.

**The fix.** The block is arranged around the real pinout: feedback divider
(R2, R3) left beside the pin it drives; boot capacitor C1 above, straddling
pins 1 and 8; catch diode D3 right, level with PH; input ceramics C2/C3/C4
stacked in one column at `dx 18.0` rather than spread over two, so the inductor
comes 3 mm closer to PH.

**The rule.** A buck's input loop — input capacitor to VIN, through the switch,
out of PH to the diode, back to the capacitor's ground — is the one loop on this
board whose physical area changes how a part behaves. Place that first and fit
everything else around it. Routing failures are a good detector for this class
of mistake: an unreachable pin usually means the placement was wrong, not the
router.

## A5. The LED resistor goes beside its LED

**The belief.** Two parts in series are laid out in series, left to right.

**What broke it.** With the resistor beside the LED, the chain reads supply,
resistor, cathode, anode from left to right. The anode track therefore had to
climb over and around the cathode pad to reach the far side of the same part —
and in doing so it closed the only approach the cathode had. That was the one
connection on the board the router could not make.

**The fix.** Each resistor sits directly above its LED, 3 mm apart in the same
column: R6/D6, R7/D7, R8/D8. Each anode is now a 3 mm drop from its own
resistor, and every cathode leaves west unobstructed, which is where all three
are going — the gateway sinks them.

**The rule.** A two-terminal part has an orientation, and it is set by where its
two nets are going, not by how the schematic draws it.

## A6. Indicators go beside the block that drives them

**The belief.** Put the LEDs next to the microcontroller that drives them.

**What broke it.** With the indicators at the far end of row C, the radio LED's
return had to cross 72 mm of a board that every other net had already been
routed across. It was the one connection that could not be made.

**The fix.** `INDICATORS + SETUP` at x 137, between `GATEWAY` at x 109 and
`TABLE RADIO` at x 165. The gateway drives all three LEDs and the button, and it
is now adjacent to them.

A second benefit fell out of it: U3 lands at x 122 and U4 at x 178, so the two
U.FL connectors moved from 28 mm apart to 56 — free isolation between two radios
transmitting in the same band.

**The rule.** A block that talks to two neighbours goes between them. Also: the
spec text and `preview_layout.py` both still say the U.FL connectors are 28 mm
apart. The block table is what builds the board, so the block table is the
authority; prose drifts.

---

# B. The router's cost model and search

## B1. Ban signals from the ground layer

**The belief.** The policy is "the bottom layer is ground", so the router should
refuse to put signals there.

**What broke it.** A hard ban leaves a genuinely blocked net with nowhere to go,
and the last three connections on a dense board are always genuinely blocked.

**The fix.** Three mechanisms, none of them a ban.

1. **A first attempt that cannot break the rule.** `route_net` calls
   `astar(..., top_only=True)` first; only if that returns `None` does it offer
   both layers; only if that fails too does it retry with `via_cost=0`.
2. **A price, with the arithmetic written down.** `STEP_COST` is 10 on `F.Cu`
   and 100 on `B.Cu`, and a via pair costs 50 (`VIA_COST = 25`). So a bottom hop
   of length L competes with a top detour of length D:

   ```
   bottom:  (L / 0.10) x 100 + 50  =  1000 L + 50
   top:     (D / 0.10) x 10        =   100 D
   equal at D = 10 L + 0.5
   ```

   A 1 mm hop under one track beats a 10.5 mm detour, which is the trade that
   should happen. A 5 mm bottom run would need a 50 mm detour to be worth it,
   which on a 100 mm board never comes up.
3. **A measurement afterwards.** `report_layers()` prints top and bottom copper,
   the share, the crossing count and the longest excursion, and flags anything
   over `MAX_BOTTOM_RUN = 6.0` as a `BOTTOM HAUL`. That limit is reported, not
   enforced: by the time a run is that long the top layer has already refused
   the connection, and the alternative to a long crossing is no connection.

**The rule.** Enforce a policy with a first attempt that cannot violate it, a
price that makes violation rare, and a report that proves what happened.
Prohibition has no escape hatch, and the escape hatch is where the last three
connections live.

## B2. A via down and straight back up is a crossing

**The belief.** If the search wants to change layers, let it.

**What broke it.** The cheapest way past a single blocked cell is via down, step
once, via straight back up: two 0.60 mm vias 0.1 mm apart. That put two ETH_INT
vias in the same hole.

**The fix.** `MIN_BOTTOM_RUN = 0.85` mm, and — this is the part worth copying —
it is carried **in the A\* search state**, not checked afterwards. Each state is
`(layer, col, row, run)` where `run` counts bottom-layer cells since the dive.
A via is forbidden while `run < MIN_BOTTOM_CELLS`. Two details make it
affordable:

- The counter **saturates** at `MIN_BOTTOM_CELLS`. Past the minimum one bottom
  cell is like any other, and letting it keep climbing would multiply the state
  space by the length of the board for nothing.
- A start on the bottom layer is a through-hole pad, not the far side of a via,
  so it begins with the minimum already satisfied and may leave immediately.

**The rule.** Some constraints are properties of the path, not of the cell.
Those belong in the search state, where the search can respect them, rather than
in a validity check that can only reject a finished path.

## B3. `int(round(0.85 / 0.10))` is 9

**The belief.** Converting a millimetre rule into grid cells is arithmetic too
simple to get wrong.

**What broke it.** It is 8, and the reason is not the one the source comment
gives. `0.85 / 0.10` is exactly 8.5 as a float — `Decimal(0.85 / 0.10)` prints
`8.5`, with no tail — and Python 3's `round()` breaks a tie to the nearest
*even* integer. So `round(8.5)` is 8 while `round(9.5)` is 10. The minimum
crossing was therefore 0.80 mm, not the 0.85 mm the comment above it argues for.
The rule was quietly weakened by a rounding step and there was nothing to notice.

> **A correction worth knowing.** `route_board.py`'s comment blames "the
> division lands on 8.499999999999998". It does not; the value is exactly 8.5.
> The number 8 is right and the diagnosis beside it is wrong, which is why the
> mechanism is written out here rather than quoted.

**The fix.** Ceiling division in integers:

```python
MIN_BOTTOM_CELLS = -(-int(round(MIN_BOTTOM_RUN * 1000)) // int(round(GRID * 1000)))
```

**The rule.** A rule stated in millimetres and enforced in grid cells is two
numbers with a conversion between them. Do the conversion in integers, and round
in the direction that keeps the rule. `round()` will not do that for you. It
breaks ties to even, so an exact halfway case goes whichever way the neighbouring
integer happens to fall, and nothing warns you which way that was.

## B4. The A* heuristic is the cell count

**The belief.** Manhattan distance to the goal is the obvious admissible
heuristic for a grid search.

**What broke it.** It is admissible, and it was ten times too small. The step
price is 10, so returning the raw cell count understated every remaining cost by
an order of magnitude. An A* whose heuristic is near zero *is* Dijkstra: the
search explored most of the board for every net.

**The fix.** Scale by the cheapest step there is, so the heuristic stays
admissible while actually doing something:

```python
cheapest = min(STEP_COST.values())
return best * cheapest
```

**The rule.** If you price the steps, the heuristic has to be in the same units
as the price. An admissible heuristic can still be useless.

## B5. The finer the routing grid the better

**The belief.** A finer grid gives the router more room to find a path.

**What broke it.** Search cost is quadratic in grid resolution. At 0.05 mm over
a 100 x 92 mm board that is 3.7 million cells per layer, and routing did not
finish in ten minutes.

**The fix.** `GRID = 0.10`, which is 922 thousand cells. Revision A genuinely
needed 0.05 mm, because a USB-C receptacle's twelve solder tails sat on 0.5 mm
pitch and quantised into each other on anything coarser. Revision B has no
USB-C; its tightest pitch is a SOT-23 at 0.95 mm and a SOIC-8 at 1.27 mm, and
everything else is 2.54 mm header or 0805.

**The rule.** The grid is set by the tightest pitch actually on this board.
Inheriting the previous board's grid inherits the previous board's worst part.

## B6. Size a halo for the track being routed

**The belief.** The clearance a piece of copper needs depends on the track
coming past it, so size the reservation accordingly.

**What broke it.** Halos are stamped around foreign copper **before** it is
known which net will route past them. Shrinking `WIDTH_MAX` to open the USB-C
receptacle's 0.5 mm-pitch corridor was tried and reverted: it let 0.50 mm supply
tracks settle 0.10 mm from their neighbours, and produced 63 clearance
violations.

**The fix.** `WIDTH_MAX = 0.50` — the widest track anywhere on the board. A net
in a stricter class asks for its extra millimetres separately, through a per-net
margin checked in `cell_free()` at route time, when the net *is* known.

**The rule.** A reservation made before the claimant is known has to assume the
worst claimant. Anything that varies per claimant is checked at claim time, not
baked into the reservation.

## B7. A contested halo cell belongs to somebody

**The belief.** When two nets' halos overlap, one of them must own the cell —
either the first to claim it or the last.

**What broke it.** Both designs were tried and both failed, in opposite
directions.

| Design | What happened |
|---|---|
| Later net overwrites the halo | it laid copper straight through the gap that was supposed to exist |
| First claimer keeps the halo | *that* net routed into its own halo and finished 0.075 mm from the neighbour it was meant to clear |

**The fix.** A cell wanted by two nets belongs to neither. `stamp_rect()` marks
it `""`, permanently blocked. The grid has four cell states, and the distinction
between the last two is what makes it work:

| Value | Meaning |
|---|---|
| `None` | free |
| `""` | permanently blocked, or contested, so nobody may have it |
| `"NET"` | reserved as NET's halo |
| `"!NET"` | NET's actual copper — a later halo may never erase this |

`force_cells()` writes the `!` tag. Without it, an early route passing legally
0.28 mm from a connector escape lane erased the lane from the grid, and the net
that owned the lane became unroutable.

**The rule.** A halo is not property, it is the gap that has to exist. Model
"nobody may have this" as its own state, and tag real copper so a reservation
cannot delete it.

## B8. An over-large halo is harmless

**The belief.** Being generous with clearance is the safe direction to err.

**What broke it.** Twice, in opposite corners of the same file.

- **The mask bridge, charged to every pad.** The 0.25 mm solder-mask bridge
  margin was added to every pad's halo, which grew each one by 0.05 mm. That
  sounds harmless and is not: the regulator's SOIC-8 pins sit 0.67 mm apart,
  their halos met in the gaps, and the switch pin became unreachable inside its
  own block.
- **The via-in-pad ban, drawn too wide.** A review found 41 vias sitting in SMD
  pads — the router dropped one wherever a track met a pad and needed a layer
  change, and via-in-pad wicks solder away from the joint during reflow. But
  banning the pad *plus a whole via radius* cost a connection and a third of the
  stitching.

**The fix.** Charge each margin once, to the thing that actually needs it.

```python
mask = pad["mask"] + MASK_BRIDGE if pad["mask"] > 0 else 0.0
```

The mask term applies only to a pad that really does open its mask wider than
its copper — a fiducial asks for 0.50 mm. And `VIA_PAD_MARGIN = 0.05`, because
clearance to *foreign* copper is already the occupancy grid's job; all this rule
has to stop is a via centre landing on the pad it is feeding.

**The rule.** Over-claiming is not the safe direction, it is the other failure
mode. Every margin should be charged exactly once, by the mechanism that owns it.

## B9. The board default clearance is the clearance

**The belief.** The board's design settings say what clearance to keep.

**What broke it.** Pads override it, and some do. A fiducial asks for 0.60 mm
against the board's 0.20, and opens its solder mask 0.50 mm past its copper.
Building the router's model from the board default put a track 0.375 mm from
FID3 — legal by the router's own halo, and two DRC violations on the real board.

**The fix.** `collect_pads()` reads the override off each pad:

```python
"clearance": pcbnew.ToMM(pad.GetOwnClearance(pcbnew.F_Cu)),
"mask": pcbnew.ToMM(pad.GetLocalSolderMaskMargin() or 0),
```

The `or 0` is not decoration — the mask margin comes back `None` on most pads.

**The rule.** Read every constraint off the object it applies to. A model built
from board-wide defaults disagrees with DRC precisely where it matters, and
agrees everywhere else, so it looks right.

## B10. Split the routing passes by net

**The belief.** "Route inside each block first" means: find the nets whose pads
are all inside one block, and route those first.

**What broke it.** V_PROT reaches from the DC input across the board to the
regulator, so by that definition it is an inter-block net. But two of its pads —
the FET's drain and the TVS — are neighbours inside the DC block, and that link
is as internal as any other. Splitting by net left it to pass two, by which time
V_IN had crossed the block on its way to a test point and closed the only
approach to the TVS.

**The fix.** `by_pass()` splits by **pad**, not by net. A net can appear in pass
one for the pads it has inside a block, and again in pass two for the rest.
Block membership is read off the board's real KiCad groups
(`block_of_footprint()`), so the router holds no copy of the layout and cannot
disagree with it.

**The rule.** The unit of "inside a block" is the connection, not the net. And
the reason the pass split exists at all is worth stating: a router taking nets
in one flat list sends an inter-block net straight through the middle of a
block, and that block's own short connections then detour around a track that
had no business being there. Routing blocks first puts the detours on the long
nets, which are long anyway.

## B11. Net order barely matters

**The belief.** A good search finds a path whatever order you give it the nets
in.

**What broke it.** A greedy router spends space in the order you give it, and
space spent is gone.

- Routing V_PROT into the regulator's VIN pin first walled in the switch pin
  next door, and the inductor could not be reached at all.
- Sorting a net's *seed pad* by position instead of keeping the board's own
  order cost SW_NODE its connection to the switch pin: the tree grew in from the
  far side and closed the pin in before reaching it.

**The fix.** `PRIORITY` orders nets in six named groups within each pass:

| Group | Why it is where it is |
|---|---|
| 1. switching loop — SW_NODE, BOOT, FB | the shortest copper on the board, and the only copper whose length changes how a part behaves |
| 2. input chain — V_IN, V_FUSED, Q1_GATE, V_PROT | jack to regulator |
| 3. rails | +5V, +3V3 and the module feeds |
| 4. UART pair | kept together and short |
| 5. SPI to the Ethernet module | clock first |
| 6. the two LED cathodes, then the button, then the three anodes | a cathode runs 44 mm back to the gateway that sinks it; an anode is a 3 mm drop inside its own block, so the anode is the one that can afford to detour |

Read the list, not the comment above it. `PRIORITY`'s own comment says "the
button, then the indicators last", and the list does not do that: `SETUP_N` sits
between the cathodes and the anodes. The list is what runs.

And `route_net()` keeps the board's own pad order for the seed, with a comment
saying why.

**The rule.** Order is a resource allocation. Spend the space first on copper
whose length changes behaviour, then on copper that cannot afford to detour,
and last on copper that can.

## B12. Drop an unreachable pad and move on

**The belief.** If a pad cannot be reached, remove it from the net's connected
set so the rest of the net is not distorted by a target that failed.

**What broke it.** Measured, and it was backwards: dropping unreachable targets
took the board from 2 unreachable pads to 8, because V_PROT shattered from two
islands into seven. Each dropped pad removed an anchor that later branches could
have grown from.

**The fix.** `route_net()` adds the target's cells to the connected set on both
ways out of the loop — once where the search gave up, and once after copper was
laid — so the pad is in the set whether or not anything reached it:

```python
if path is None:
    print(f"    FAILED to reach {target['ref']}")
    failures += 1
    connected |= goals
    continue
...
connected |= goals
```

The 2-to-8 measurement is written into the comment above the second one, so
whoever comes along to tidy up the apparent duplication finds out first what it
costs.

**The rule.** A failure should not also destroy the state the next attempt needs.
Fail the connection, keep the geometry.

## B13. A counter in the search state counts

**The belief.** B2 established the pattern: a property of the *path* rather than
of the cell belongs in the A\* state, and the counter saturates so the state
space stays small. The same pattern was then reused for "a 45 degree run must be
at least `MIN_DIAGONAL` long before it may turn". Same idea, same shape, assumed
to work the same way.

**What broke it.** The reuse added one thing B2 did not have: **quantisation**.
Counting every step was measured at 106 values in the state and the search
stopped finishing, so the count was bucketed at six steps and stored truncated:

```python
nsteps = (diagonal + 1) if step_direction == heading else 1
ndiagonal = min(nsteps, MAX_DIAGONAL_BUCKETS * DIAGONAL_BUCKET)
...
neighbours.append(((layer, ncol, nrow, nrun, step_direction,
                    ndiagonal // DIAGONAL_BUCKET * DIAGONAL_BUCKET), cost))
```

The stored value is `steps // 6 * 6`. The next step reads that value back and
increments it. So the sequence is 0 → store 0 → 1 → store 0 → 1 → store 0. **The
counter never reaches six.** `diagonal < MIN` is therefore true forever, and the
guard it feeds —

```python
if was_slanted and step_direction != heading:
    if diagonal < MIN_DIAGONAL_BUCKETS * DIAGONAL_BUCKET and not arriving:
        continue
```

— forbids every turn out of a diagonal, permanently. **A 45 degree run could
never legally end.** The only two exits left were arriving at the target, and a
via, because a via resets the heading and does not count as a bend.

**How it showed up.** Not as an error. As eight vias in a block that needs none.
Every one of them was a pair, every pair was the shortest crossing the rules
allow (0.90 mm), and every pair started and finished at the *same y coordinate*,
having crossed nothing:

```
V_FUSED  134.200,92.000 -> via -> 0.90 mm along the bottom -> via -> 133.300,92.000
```

Those are not crossings. They are **corners**, and the router was buying them at
two vias each because the 45 degree corner it wanted had been made illegal. Three
rounds of tuning `PAD_ESCAPE`, `TURN_COST` and `DIAGONAL_PENALTY` were spent
looking for the constant that would bring the via count down, and none of them
was the problem. Fixing the counter took the block from **8 vias to 0** with
every constant left where it was.

**The fix.** Keep the true count, saturating at the only threshold anyone asks
about:

```python
ndiagonal = min(diagonal + 1, MIN_DIAGONAL_STEPS) if step_direction == heading else 1
```

Eight values in the state instead of 106, no quantisation, and the question the
guard asks — "has this run reached the minimum yet" — is answerable.

**The rule.** **A saturating counter is safe; a truncating one is a different
thing that looks identical.** Saturation caps a value that has already been
counted. Truncation destroys the low bits *before* they are counted, so a counter
that is read back and incremented can never leave its first bucket. If a state
field is quantised, the increment must be computed from the un-quantised value —
or, better, quantise nothing and pick a threshold small enough that you do not
have to.

And the meta-rule, which cost more than the bug: **when a constant is tuned three
times and the symptom does not move, the symptom is not about that constant.**
Eight vias with identical 0.90 mm lengths at identical start and end coordinates
was a signature, not a cost-model preference. Read the copper before turning
another dial.

## B14. "Top layer first" is a separate search pass

**The belief.** The layer policy — get round on this side, go to the other side
only when you cannot — is naturally expressed as two passes. Search the top layer
alone; only if that finds nothing at all, search again with vias allowed.

**What broke it.** A top-only path is then accepted **at any length**, because
the alternative is never priced. With the diagonal counter fixed, Q1_GATE's
second link came back at 50.07 mm against a straight line of 14.89 — it walked
three sides of the block to avoid a crossing that would have cost 950 in search
terms, while the detour it took cost 3,500.

The two-pass form has a cliff in it: below the cliff a crossing is infinitely
expensive, above it a crossing is free. Neither is the rule anyone meant.

**The fix.** Say it as a price and search once. A bottom cell costs ten times a
top cell and a via costs 25 on top of that, so the shortest legal crossing prices
at 950 — nine millimetres of top copper. The search goes round whenever going
round is worth less than nine millimetres, and dives when it is not.

```python
TOP_FIRST = False      # the policy is the price, not a pass
```

**The rule.** A preference is a price. A prohibition is a pass. If you find
yourself writing a fallback pass for something you only *prefer*, you have built
a cliff, and the path just below the cliff will be arbitrarily bad.

## B15. A diagonal that costs what it covers is priced right

**The belief.** A diagonal step covers `root 2` and costs `root 2`. Neutral,
honest, nothing to argue with.

**What broke it.** Neutral per millimetre means the search has no reason to
prefer either shape, so it takes the geometrically shortest path — and between
two pads offset in both axes, that is **one long diagonal**. DC IN + PROTECT came
back with cuts of 5.52, 6.65 and 8.20 mm in a block whose longest straight run is
11 mm. The cut was as long as the run it joined, which is not what a routed board
looks like.

**The fix.** Price a 45 degree millimetre above a straight one:

```python
DIAGONAL_PENALTY = 1.7
diagonal_step = int(round(step * 1.41421356 * DIAGONAL_PENALTY))
```

Above `root 2` the arithmetic flips: covering `(1, 1)` diagonally costs
`1.414 x PENALTY` where the straight pair costs 2, so straight runs win and a
diagonal appears only where one is compulsory — at a corner, because a 90 degree
corner is never drawn. The cut then comes out as short as `MIN_DIAGONAL` allows.

A hard maximum was tried first and is the wrong tool: it chops one long diagonal
into two long diagonals. The reference shape is `lib/spiral.py` — 5.2 mm sides,
1.98 mm cuts, a ratio of about 2.6.

**The rule.** When copper comes out the wrong *shape* rather than the wrong
*length*, look at the relative prices before adding a limit. A limit forbids the
symptom; a price removes the reason.

## B16. A heuristic is cheap because the formula is short

**The belief.** The A\* heuristic is three lines of arithmetic. Whatever is slow
about the search, it is not that.

**What broke it.** The goal is not a point. It is a **pad**, and a pad is every
cell the pad covers on every layer it appears on. J1.1 is 4.5 x 2.0 mm, which on
a 0.1 mm grid is 900 cells on each of two layers. The heuristic looped over all
of them:

```python
best = min(abs(col - gc) + abs(row - gr) for _, gc, gr in goal_set)
```

That is 1,800 iterations to answer one question, and the question is asked on
every state the search takes off the heap. B4 had already established that this
heuristic was the difference between A\* and Dijkstra — and then the thing that
made it correct made it the bottleneck.

**The fix.** A pad is a rectangle, so the distance to its nearest cell is the
distance to its bounding box — exactly, not approximately. Precompute the box
once per search and the heuristic is two comparisons:

```python
dcol = col_lo - col if col < col_lo else (col - col_hi if col > col_hi else 0)
```

**The rule.** Cost per call times calls per second is the number that matters,
and in a search the second factor is enormous. Anything inside the heuristic,
the neighbour loop, or the occupancy test is on that path. Before optimising a
search, ask what its inner loop iterates over — the answer is often a set that
was sized by geometry rather than by the algorithm.

## B17. The list of links says which pads to connect

**The belief.** A net with three pads needs two connections. Rank all three pairs
by distance, take the two shortest, drop the third once its ends are on the same
tree. Route each pair pad to pad.

**What broke it.** Ranking pairs by distance is the right way to choose the
**order**. It is the wrong way to choose the **target**. Once F1.2 and Q1.2 were
joined, V_FUSED's copper ran most of the way across the block — so D1.1 no longer
had to reach Q1.2 at all. It had to reach *the net*, and the net was six
millimetres away rather than twenty-one. Routing to the pad instead:

- drew a 21 mm connection where a 6 mm one existed, and
- **failed outright** once the block filled up, reporting no legal path for a
  connection that had one all along.

**The fix.** The union-find that tracks which pads are joined also carries the
cells each component occupies — its pads to begin with, and everything `emit()`
returns as it grows. The search gets one whole component as its starts and the
other as its goals, and picks the closest pair itself:

```python
starts = joined.copper(first["ref"])
goals = joined.copper(second["ref"])
...
laid = rb.emit(board, net_code, net, segments, new_vias, occ)
joined.union(first["ref"], second["ref"], laid)
```

The component grows from what `emit()` laid, not from the path the search
returned — same reason as D1.

**The rule.** A pair in a work list is a *decision about sequencing*, not a
specification of endpoints. Once part of a net is copper, the rest of the net
connects to the copper.

## B18. Mark the pads joined, then route them

**The belief.** The union-find call reads naturally as the loop guard — union
returns False when the two pads are already on the same tree, so the redundant
third pair of a three-pad net skips itself:

```python
for direct, net, first, second in rows:
    if not joined.union(first["ref"], second["ref"]):
        print("... already on the same copper")
        continue
    ...route...
```

**What broke it.** `union()` merges the two components **before** anything is
routed, so it merges them whether or not the routing succeeds. When
`Q1_GATE R1.1 -> Q1.1` failed, Q1.1 was recorded as joined to the tree anyway,
and the next row — `D1.2 -> Q1.1`, the alternative way to close the same net —
was skipped as "already on the same copper". Two nets finished in two pieces and
the run reported the failure once, as though the net had had only one chance.

The report even shows it: a `FAILED` line and an `already joined` line for the
same pad, three rows apart.

**The fix.** Ask and act separately. Test with `joined()`, and only `union()`
after `emit()` has actually laid the copper.

**The rule.** A predicate that mutates is fine right up to the point where the
action it guards can fail. Then it has committed to an outcome that did not
happen — and the damage is silent, because the data structure is now consistent
with a board that was never drawn.

## B19. A search that returns nothing found nothing

**The belief.** `astar()` returns `None`, so there is no path. Report the
connection as unroutable and look at the placement.

**What broke it.** `astar()` has two exits that both return `None`: the heap
emptied, and `looked_at > SEARCH_BUDGET`. The first means *there is no path*. The
second means *I stopped looking*. From outside they are the same value.

At `SEARCH_BUDGET = 400000` two connections came back `None`, were reported as
unroutable, and the placement was blamed for them in writing. Both had paths:
`D2.1 -> Q1.3` finds its route after about a million cells. A budget that is too
small does not make the router faster — **it makes it lie**, and the lie points
at the one thing the rules say must not change.

The 45 degree rules are what make it expensive: forbidding right angles means the
search cannot turn without committing to a diagonal, so it has to look much
further ahead before it knows whether a corner works.

**The fix.** The budget is 3,000,000, and — more importantly — the two exits say
which one they are:

```python
if looked_at > SEARCH_BUDGET:
    LAST_FAILURE = ("gave up after %d cells - raise SEARCH_BUDGET "
                    "before believing this one" % looked_at)
    return None
...
LAST_FAILURE = "searched %d cells and ran out - there is no legal path" % looked_at
```

The report prints whichever it was, so nobody has to remember that the
distinction exists.

**The rule.** **A resource limit and a real answer must never share a return
value.** Any function with a budget, a timeout, or a retry cap has two failure
modes that mean opposite things — one is a fact about the problem, the other is a
fact about how long you waited — and the caller cannot tell them apart unless you
say so. Say so in the report, not in a comment.

## B20. A pad reference identifies a pad

**The belief.** `f"{footprint}.{pad.GetNumber()}"` names a pad. Use it as the key
for the union-find that tracks which pads are joined.

**What broke it.** **Pad numbers repeat within a footprint.** A SOT-223
regulator's tab is numbered 2, the same as its middle pin, because they are the
same electrical node inside the package. So U2 has two pads called `U2.2`, 6.30
mm apart, both on `+3V3` — and they are two separate pieces of copper that the
board needs a track between.

Keyed on the reference, `find("U2.2") == find("U2.2")` is true before anything is
routed. The link is skipped as redundant, the tab is connected to nothing but the
pour, and the block reports **whole**. The list of work shows it plainly once you
know to look:

```
+3V3      U2.2     U2.2         6.30
```

**The fix.** Key on identity, not on name, and disambiguate in the report:

```python
def pad_key(pad):
    return pad["ref"], round(pad["x"], 4), round(pad["y"], 4)
```

The two now appear as `U2.2#1` and `U2.2#2` and the 6.20 mm link between them
gets drawn.

**The rule.** Before using a name as a key, check that the format it comes from
guarantees uniqueness. KiCad does not: pad numbers are electrical node labels,
not identifiers, and every part with a thermal tab or a multi-pad ground pour
breaks the assumption. The failure is silent — a *missing* connection, which
looks exactly like a connection nobody needed.

## B21. Rip a net by name to re-route its block

**The belief.** Re-routing a block means ripping its nets first, so the result is
a pure function of the placement and the rules. `rip.py V_IN V_PROT` — remove
every track on those nets and draw again.

**What broke it.** Nothing, on the first two blocks. **A net is not owned by a
block.** `+3V3` has pads in ETHERNET and pads in 3V3 LDO, so the day 3V3 LDO is
routed, ripping `+3V3` by name would delete ETHERNET's finished copper — silently,
in a run whose output says nothing about ETHERNET at all.

That defect does not appear on the day it is written. It appears later, in a
block nobody was working on, and gets blamed on the router.

**The fix.** `rip.py --box l,t,r,b`, and `route_group` passes the block's own
rectangle. Only track lying wholly inside it is removed, which is exactly the
copper the block owns:

```
ripped 0 items, 0.00 mm, from 2 nets inside 177,80 to 191,108
```

ETHERNET's 21.00 mm was still there afterwards, measured rather than assumed.

**The rule.** When work is divided into regions but the data is divided by
something else — nets, layers, whatever — a destructive operation must be scoped
to the region, not to the data. And prove it: the check is not "did my block
route", it is "is the neighbouring block's copper still the length it was".

## B22. A run ends where it turns

**The belief.** `MIN_DIAGONAL` is enforced at the only place a 45° run can end —
where it changes direction:

```python
if was_slanted and step_direction != heading:
    if diagonal < MIN_DIAGONAL_STEPS and not arriving:
        continue
```

**What broke it.** GW_5V came back with a **0.57 mm cut** — four grid steps,
well under the 0.99 mm minimum. There is a second way for a run to end: **the
path stops.** A path that reaches its goal in the middle of a diagonal never
changes direction, so the guard never fires. The goal test on `heapq.heappop`
accepted it and returned.

The instructive part is the wrong fix that came first. The guard has an
`arriving` exemption — a short cut may land on a goal, because a connection that
is made beats a rule about how it looks. That exemption looked like the culprit,
so it was narrowed to pads only (a *track* can be met anywhere along its length,
so a sliver there buys nothing). Reasonable, correct on its own terms, and the
0.57 mm cut came back **unchanged**, because `arriving` was never consulted on
that path at all.

**The fix, first attempt.** Check the ending as well as the turn, at the goal
test:

```python
stub = (came_in_on is not None and came_in_on[0] and came_in_on[1]
        and cut_so_far < MIN_DIAGONAL_STEPS
        and state[:3] not in exempt)
if state[:3] in goal_set and not stub:
```

Refusing does not discard the state — the search carries on through it and finds
somewhere square to meet. GATEWAY went from 29.43 mm to 29.25.

**And then a 0.14 mm cut appeared in the 5V buck**, which is one grid step. The
list of endings was still short by one: **a via ends a run too.** Through a via
the track sets off in any direction it likes, so the diagonal that arrived at it
is finished, and the via transition never consulted the minimum:

```python
if heading is not None and heading[0] and heading[1] \
        and diagonal < MIN_DIAGONAL_STEPS:
    may_via = False
```

So the endings are three, and they were found one at a time, each after copper
had already been drawn with the hole in it: **turn, arrive, change layer.**

**The rule.** **A rule enforced on a transition is not enforced at a
termination.** Any invariant checked when state changes has a hole wherever the
state stops changing — the last iteration, the goal, the return, the shutdown.
Enumerate the terminations *first*, on paper, and check the list is complete;
finding them one bug at a time costs a re-route each.

## B23. A pad rule applies to every track near the pad

**The belief.** "Nothing leaves or arrives at a pad on the slant" is a geometric
rule, so make it geometric: mark every cell within `PAD_ESCAPE` of every pad, and
forbid a diagonal from beginning or ending on a marked cell. That way it holds
for every track near every pad, not only for the two ends of the one being
routed. (This is the reasoning in the source comment, and it sounds airtight.)

**What broke it.** It is a much stronger rule than the one anybody stated. The
rule is about the track that **meets the leg**; the mask applies it to a track
that merely passes a millimetre away and has nothing to do with that pad.

On this board the escape zones of a column of three capacitors merged into a
corridor several millimetres long in which **no track of any net could turn at
all**. V_PROT ran straight down x = 125.10 with the top layer completely free —
every cell free, every cell marked no-slant — and bought its two corners with
four vias, neither crossing having anything over it. Identical shape to the eight
false vias of B13, entirely different cause, and only visible because the same
audit was run again: *does this crossing have something over it?*

**The fix.** Split the mask by who it is about:

| Mask | Applies to |
|---|---|
| `NO_SLANT_CELLS` — pad body plus one grid step | every net. Nobody bends *on* a pad |
| `NO_SLANT_BY_NET[net]` — pad box plus `PAD_ESCAPE` | that pad's own net only |

```python
no_slant = NO_SLANT_CELLS | NO_SLANT_BY_NET.get(net, set())
```

5V BUCK went from four vias to two and from 155.55 mm to 149.41.

**The rule.** When a rule about a *relationship* — this track, that pad — is
implemented as a rule about a *region*, it silently applies to everything that
enters the region. Ask who the rule is about, and key the data structure on that,
even when the geometric version is simpler to write and sounds more thorough.

## B24. The router is how you route

**The belief.** The board has a router. Six SPI signals need to cross from the
Ethernet module to the gateway on the bottom layer. Point the router at them.

**What broke it.** A\* guarantees the *cheapest* path, and paying for that
guarantee means examining every path that might still be cheapest. In a crowded
block that is a handful — the obstacles do the pruning, and a link routes in
seconds. On an **empty** layer nothing prunes: thousands of part-paths cost
exactly the same, the search has no reason to prefer any of them, and it stops
being a search and becomes a flood, spreading outward in a circle until the
circle happens to touch the target.

Sixty-seven millimetres of empty B.Cu, six times over:

| attempt | outcome |
|---|---|
| plain A\*, 20 M cell budget | **5 GB of memory, killed, nothing drawn** |
| weighted heuristic, 4 M budget | 6 minutes, 3 of 6 routed, one 15.56 mm cut, 64 mm links drawn as 98 |

The weighting made it finish. It did not make it right.

**The fix.** Look at the layer. `map_layer.py B.Cu --step 2` prints it as a
picture, one character per two millimetres, in about a second:

```
 100 .......:::::....:....oo.........o..::..............
     ......:.........#....oo.........o...:..............
     ......::::::::::#...................:..............
```

Two `#` on the whole layer, and both ends visible. Anyone can see there is no
obstacle, see where the lane is, and write the waypoints down. A search was
being asked to *discover* something that was already visible.

The same picture answered a second question for free: the socket pads are
through-hole, so they exist on B.Cu already — **the bundle needs no vias at
all**, which no amount of searching would have pointed out.

**The rule.** **If you can see the answer, do not search for it.** A search is
for when the answer is hidden, and its cost scales with how much of the space it
has to eliminate — which is highest exactly when the space is empty and the
answer is obvious. Before pointing an optimiser at something, spend one second
looking at the problem; the cheapest tool is often a picture and a decision.

This one came from the developer, not from the log.

And a second one, paid for twice today: **when a fix does not move the number,
the diagnosis was wrong.** Narrowing `arriving` was a good change for its own
reasons, and keeping it was right, but it was not the bug — and running the same
measurement again is what said so. See B13, which is the same lesson at three
times the price.

---

# C. Post-passes on a finished board

## C1. Fix it in the router

**The belief.** A routing defect is a router defect, so change the router.

**What broke it.** The router takes twenty minutes. Judging a cost constant
means re-routing the whole board to see what the constant did — which is a
twenty-minute loop around a one-line change, and the routing was usually not
what needed fixing.

Two worked examples, both now separate passes.

**Bridges.** A track getting past four tracks running side by side should dive
once, run underneath all four, and surface once. SETUP_N came back with 8 vias,
four crossings inside 8 mm, weaving through the gateway socket's fan-out;
eleven other nets did the same. The cause is arithmetic, and the router was
right under the price it was given:

```
four obstacles over 8 mm, each needing 1.8 mm of bottom to clear
  one bridge    80 cells under, 2 vias  =  8,000 + 2v
  four bridges  72 cells under, 8 vias  =  7,200 + 8v
one bridge wins only when 6v > 800, i.e. a via costing more than 133
the router charges 25
```

Raising the price to 250 was tried and reverted. `merge_bridges.py` works on the
finished board instead, where the whole row of obstacles is visible at once:
signal vias 86 → 58, top copper 2023 → 1993 mm, bottom 94 → 124 mm, SETUP_N
8 → 2 vias. It runs in 0.6 seconds.

**Staircases.** A grid search turns by stepping — right, down, right, down — and
mitring each of those corners decorates the staircase rather than removing it.
Half the segments on the routed board were shorter than 0.6 mm and 155 of them
were a single 0.1 mm grid step. `straighten.py` on the finished board: signal
segments 710 → 605 over 36 chains, DRC errors 0 → 0.

**The rule.** When a constant can only be judged by re-running an expensive
stage, move the job to a cheap pass that reads the finished board. And keep
**one** mechanism per problem — the router keeps its price of 25 and the
post-pass does the work, because two mechanisms for one problem is worse than
one.

## C2. Straighten each net as it is laid

**The belief.** Since the router already knows the occupancy grid, straighten
each net while it is being routed.

**What broke it.** Five pads finished unreachable. A diagonal cuts across a
corridor that an L-shaped path would have left open, so every net straightened
early took the space a later one needed.

**The fix.** Run the whole pass after all routing is done. By then every net is
placed and there is nothing left to starve — a net can only be straightened into
space that is genuinely free.

**The rule.** An optimisation that consumes shared space cannot run while the
space is still being allocated. Do it when allocation is finished.

## C3. Measure clearance yourself, on the copper

**The belief.** A post-pass that moves copper has to check clearance, and
checking clearance is geometry.

**What broke it.** Three passes tried it and produced boards with shorts in
them: 39, 39 and 41 DRC violations. `lib/design.py` records the same
conclusion independently — "three attempts at a private reimplementation
produced three boards with shorts in them" — and states the policy: there is no
clearance checker in that library and there will not be one.

Reimplementing DRC is not a small job, and getting it 95 per cent right is worth
nothing.

**The fix.** `straighten.py` rebuilds `route_board`'s own occupancy grid, minus
the net being worked on, and asks it the same question the search asks. That
grid is what produced a DRC-clean board in the first place. The whole pass costs
about a minute, against twenty for a re-route.

Count the rebuilds from `main()` rather than from the docstring. The docstring
says "once per net. That is 28 rebuilds"; the loop rebuilds again after every
chain it changes, so the run that straightened 36 chains did 28 + 36 of them. It
is still a minute either way — but the count is the whole argument for why the
pass is affordable, so it is worth having right.

**The rule.** Ask the authority. Reuse the model that already produced a correct
board rather than writing a second model that has to agree with it.

## C4. A bounding box is close enough

**The belief.** For a clearance test, an axis-aligned box around a segment is a
conservative approximation, and conservative is safe.

**What broke it.** Twice, and the second time the "conservative" direction was
the wrong one.

- **`merge_bridges`.** Its first clearance test was bounding-box, and it
  rejected eight perfectly good moves. A 45 degree diagonal has a box far larger
  than the copper in it, so two tracks passing 2 mm apart looked as though they
  overlapped.
- **`straighten.py`.** It claims a track's halo cell by cell along the run, not
  as one rectangle end to end. `emit()` claims the box, which is safe there
  because it only ever over-claims. Here it is not: every mitred corner on the
  board would be holding a square of empty space, and the straight lines this
  pass wants to draw run straight through those squares. With the box, 36 chains
  straightened. With the true halo, far more.

**The fix.** `merge_bridges.segment_distance()` computes real segment-to-segment
closest approach in nanometres. `straighten.build_occupancy()` walks
`cells_on(start, end)` and claims a margin around each cell.

**The rule.** The bounding box of a diagonal is roughly twice the area of the
copper in it. Over-claiming is safe when you are **reserving** space and wrong
when you are **asking** whether space is free. Know which one you are doing.

## C5. Move what you can, skip the rest

**The belief.** If part of a planned edit does not fit, do the part that does.

**What broke it.** `merge_bridges`' first version moved what it could and
deleted the two vias regardless. Eight segments had nowhere to go, and their
nets were left in two pieces.

**The fix.** The whole replacement chain is built first, and the first blocked
segment sets `planned = None` and abandons the merge:

```python
for segment in chain:
    if not bottom_is_clear(...):
        planned = None
        break
```

The abandoned merge is reported by name, not silently dropped — the format
string is `"%-12s %5.2f mm hop has no room underneath, left alone"`, so the net
and the gap it refused both appear in the log.

**The rule.** An edit that is only correct as a whole is applied as a whole or
not at all. Plan it completely, then commit it.

## C6. Hold chain members as list indices

**The belief.** A chain of segments can be recorded as positions in the list
they came from.

**What broke it.** The list was being edited. Removing one chain shifted every
index after it, so the second chain of a net deleted whichever segments had slid
into its old positions. The board came back with 44 dangling ends and 34 broken
nets — and nothing about the symptom pointed at indexing.

**The fix.** `chains()` returns the segments themselves, and `main()` removes
them by value.

**The rule.** Never index into a container you are mutating. In `pcbnew` this
rule has teeth, because the obvious alternatives are also unavailable: item
wrappers are unhashable, and `id()` is unstable across enumerations. Recognise
copper by geometry — see the traps reference.

## C7. Snap to the grid and write it back

**The belief.** The router works on a 0.1 mm grid, so grid coordinates are the
board's coordinates.

**What broke it.** Endpoints were snapped to the grid and written back rounded.
A pad is wherever the footprint puts it, not where the grid would like it to be,
so a track that ended on a pad moved off it. Half a cell is 0.05 mm, and that is
enough: 34 nets came back unconnected.

**The fix.** `read_geometry()` keeps an `exact` map from grid cell to the true
millimetre position of the original point:

```python
def cell(point):
    x, y = pcbnew.ToMM(point.x), pcbnew.ToMM(point.y)
    at = (rb.to_col(x), rb.to_row(y))
    exact.setdefault(at, (x, y))
    return at
```

`place()` restores the original position for any endpoint that survives, and
only synthesises a grid position for points the pass genuinely invented.

**The rule.** Quantise for the search, never for the output. Keep the exact
input alongside the quantised one and write the exact one back.

## C8. Merge every crossing you can find

**The belief.** If merging two crossings into one saves vias, merge every pair
you can.

**What broke it.** A bridge is a slot in the ground plane. Two obstacles far
apart deserve two bridges with the plane between them left intact; merging them
cuts one long slot for no benefit.

**The fix.** `MERGE_GAP = 6.0`, and the value was found rather than chosen.
Sweeping the threshold gives exactly 58 vias at 4, 6, 8 and 10 mm, because every
gap the tool found was between 0.7 and 4.0 mm and the next candidate is more
than 10 mm away. At 14 mm it buys four more vias for 22 mm of extra slot, which
is not a trade worth making.

**The rule.** Sweep the threshold. If the answer is flat across a wide range,
the tool is finding the right thing and the exact value does not matter. If it
is not flat, you have picked a number rather than found one, and you should say
so.

---

# D. Copper the scripts left behind

## D1. The path the search returned is the copper that got laid

This is the most valuable entry in the file. It is the bug that made three
earlier bugs unfixable.

**The belief.** After A* returns a path, the cells on that path are the cells
the net now occupies, so the connected set can be grown from the path.

**What broke it.** `mitre_corners()` runs between the search and the copper. It
replaces each right-angle corner with a diagonal that **skips the corner cell**.
So up to two cells per corner sat in `route_net`'s connected set with no copper
under them.

That would be harmless, except that A\* gives every start a cost of zero and
never checks a start for copper. The outermost ghost cell was therefore the
cheapest place for the net's next branch to begin — and that branch was laid
starting in mid-air.

The signature is exact and worth the arithmetic: on the routed board, 24 tracks
had a dangling end, and seven of them sat 0.2828 mm from their own net's nearest
copper. That is `MITRE / sqrt(2)` — 0.4 / 1.41421 — the corner the mitre cut off.

It is also **why stub pruning could never converge**. Deleting a ghost-started
branch leaves the next track hanging, so the whole branch unravels back to its
pad. No anchoring test could have fixed it, because the cause was upstream of
the pruner entirely.

**The fix.** `emit()` returns the set of cells copper was actually laid on —
including the diagonal, one column per row — and `route_net` grows from that:

```python
connected |= emit(board, net_code, net_name, segments, vias, occ)
```

**The rule.** Grow state from the artefact, not from the plan. And when a
cleanup pass will not converge no matter how it is written, stop rewriting the
cleanup pass and look at what produced its input.

## D2. Finding a dangling stub is a geometry problem

**The belief.** A track end is anchored if another track of the same net passes
through it, which is a collinearity test.

**What broke it.** Three attempts on the table display went 56 tracks deleted
and 10 nets broken, then 9 unconnected with 4 dangling vias, then 109 items
deleted and 10 unconnected — against a baseline of 4.

The tolerance was the trap. It was written:

```python
if abs(cross) > 1000:        # 1 um in KiCad's nm units
```

`cross` is twice the area of the triangle, so it scales with the length of the
track being tested against. Dividing through, the tolerance it actually allows
is `1000 / length`: on a 10 mm track, one ten-thousandth of a nanometre. The
test demanded exact collinearity, and every join that missed by a rounding step
read as dangling.

**The fix.** The geometry is gone. KiCad already knows which ends connect to
nothing — it is the same engine that puts "dangling track" in the DRC report:

```python
connectivity.TestTrackEndpointDangling(item, False)
```

What is left in `prune_dangling()` is policy: which items to offer it, how to
iterate, and how to prove afterwards that nothing was lost. Nets that a zone
fills are skipped, GND by name, because at this point in the pipeline the pours
are not filled yet and every ground stitching via touches no track at all.

**The rule.** A tolerance in absolute units, applied to a quantity that scales
with something else, is not a tolerance. Write the units out. Better still, ask
the tool that will judge the board rather than re-deriving its answer.

## D3. Loop the cleanup until it converges

**The belief.** Run the prune repeatedly until nothing more is removed.

**What broke it.** `board.Remove()` followed by re-reading the board poisons the
swig layer, progressively. Two rounds are fine; the third raises
`SwigPyObject is not iterable` out of `board.GetTracks()` itself, which loses
the whole twenty-minute routing run.

> **A correction worth knowing.** `route_board.py`'s comment blames
> `board.Remove()` **followed by `RecalculateRatsnest()`**. A probe against this
> build shows the trigger is re-enumerating the board after a `Remove()`, not
> the ratsnest rebuild — 200 removals from a single snapshot are safe. The
> two-round budget is still right, for the reason below. See the traps reference
> for the probe.

**The fix.** A budget of two rounds, plus three pieces of policy:

- Vias are only tested once the round's tracks are actually gone, because a via
  is dangling when nothing is left meeting it — testing both in one pass is how
  an earlier version asked whether a via was held by a track it had already
  condemned.
- If the unconnected count went **up**, the pass raises rather than saving:
  removing a track whose end connects to nothing cannot disconnect anything, so
  a rise means the dangling test and the ratsnest disagree.
- Whatever survives the budget is printed as a router bug, not trimmed:
  `that is the router laying copper that starts nowhere, not copper to be
  trimmed`.

**The rule.** A cleanup pass that needs an unbounded loop is hiding a bug
upstream. Give it a budget, and make what survives the budget an error rather
than another iteration.

## D4. Ground is a net, so route it

**The belief.** GND has pads like any other net, so the router should connect
them.

**What broke it.** On this board that is 34 hand-routed branches, each one a
track cutting the plane it is trying to be part of.

**The fix.** GND is skipped when `main()` builds `by_net`. It is poured on both
layers by `zones.py` and stitched, so every ground pad connects through copper
rather than through a branch.

**The rule.** A plane is a connection strategy, not a routing job. Exclude it
from the router explicitly and by name.

## D5. Ring candidates round a pad will find a via spot

**The belief.** To tie a ground pad to the plane, try candidate positions on
rings of increasing radius around the pad and take the first that fits.

**What broke it.** The board proved it wrong twice. The plane is on the bottom
layer and every ground pad is on the top, so a pad reaches the plane only
through whatever piece of top pour it happens to sit in — and the tracks above
cut that pour into pieces.

| Attempt | Fragments left with pads and no via |
|---|---|
| rings alone | 7 |
| rings that also had to be reachable in a straight line | 3 |

Among the three were one fragment holding the 3.3 V regulator's ground pin and
another holding both of the buck's output capacitors. Nothing on any ring was
inside the same piece of copper as the pad. A fragment with pads and no via is a
set of ground pads wired to each other and to nothing else.

**The fix.** `flood_for_via()` follows the copper instead: breadth-first from
the pad over the top layer, through cells the pour can occupy — free, or already
GND — and stopping at any cell owned by another net, which is exactly the
fragment boundary. By construction the answer is in the pad's own fragment; by
breadth-first it is the nearest one there is. `TIE_SEARCH_CELLS = 80` (8 mm)
bounds it, and a pad with nothing inside that is **named in the output** rather
than quietly left ungrounded: the pass collects them into `unreachable` and
prints `NO PLANE TIE FOUND for N ground pad(s):` followed by the references.

**The rule.** Search the connectivity, not the neighbourhood. Proximity is not
connection, and this is correctness rather than tidiness.

## D6. One clearance figure for the stitching

**The belief.** A via either fits with the required clearance or it does not.

**What broke it.** Two vias placed with the routing margin alone came out
isolated in gaps the pour could not fill, which argued for a more generous
margin. But C18's ground fragment is 1.7 mm across — room for a via, and not
room for a via plus a courtesy.

**The fix.** Try the comfortable margin, then fall back to the merely legal one:

```python
spot = (flood_for_via(occ, pad, free_of_neighbours, STITCH_EXTRA_CELLS)
        or flood_for_via(occ, pad, free_of_neighbours, VIA_BASE_CELLS))
```

`STITCH_EXTRA_CELLS` is `VIA_BASE_CELLS + 3`, an extra 0.3 mm. That extra is a
courtesy to whoever reworks the board, not a rule — and a ground pad with no tie
at all is worse than a tie at the clearance the fabricator actually holds.

**The rule.** Separate the comfortable margin from the legal one, try them in
that order, and be explicit about which is which.

## D7. Check the via's centre cell

**The belief.** If the grid cell at the via's centre is free, the via fits.

**What broke it.** A via is fatter than the track that feeds it, and the grid is
sized for tracks. Checking the centre cell alone put a stitching via 0.05 mm
from a signal track.

**The fix.** `via_fits()` tests a filled square of cells around the centre —
`-N` to `+N` on both axes, on **both** layers — before accepting a position. `N`
is `VIA_BASE_CELLS` for a signal via and `STITCH_EXTRA_CELLS` for a stitching
one, which is where D6's comfortable-then-legal fallback lives. And
`MIN_VIA_SPACING = 1.0` mm centre to centre keeps stitching vias apart, against
a hole-to-hole fabricator rule of 0.25 mm — so 1.0 mm is the working figure with
room in it.

**The rule.** Test the object's real footprint, not its anchor point. A grid
sized for one object class will quietly under-report for a fatter one.

## D8. Pick the stitching anchors by eye

**The belief.** A person who can see the board can choose better tie points than
a rule can.

**What broke it.** Revision A named eight anchor points by eye — "above the
gateway socket", "under the receptacle". They were positions on a 70 x 45 mm
board that no longer exists. On the new board they landed nowhere useful and the
pours came back in thirteen disconnected pieces that DRC could not see a
connection between.

**The fix.** A square lattice at `STITCH_PITCH = 7.0` mm, its first point half a
pitch in from the board's top-left corner so no candidate lands on the edge —
15 columns by 14 rows on this board — with points that do not fit simply skipped
rather than forced. The lattice therefore thins out under the parts and fills in
over open copper, which is where it is wanted anyway.

7 mm is a tenth of a wavelength: at 2.4 GHz a wavelength in FR4 is about 60 mm.
A tenth of one is close enough that no piece of pour is left floating and no
return current has far to look for a way between the layers.

Three passes run in a fixed order, because an earlier via wins the space and the
order is by how load-bearing the via is:

| Pass | What it places | Why first |
|---|---|---|
| 1 | a return via beside every signal via, `RETURN_VIA_RADIUS = 0.95` mm, falling back to 1.2 then 1.5 | a signal changing layer moves its return current between planes; without a nearby ground via the return detours round the whole board and the pair is a loop antenna. Flagged in review on the SPI clock, the noisiest net here. 0.95 mm is well inside the 1.8 mm the EMC rule asks for |
| 2 | one per ground pad, found by flooding (D5) | correctness — a fragment with pads and no tie |
| 3 | the lattice | cosmetic and general |

**The rule.** Hand-picked coordinates do not survive a board resize, and they
fail silently when they stop being right. Generate them from a rule and let the
rule skip what does not fit.

## D9. Thermal reliefs are the friendly default

**The belief.** Thermal reliefs make a board easier to hand-solder, so leave
them on.

**What broke it.** Several GND pads on this board are boxed in closely enough
that only one spoke can form. KiCad requires two, so DRC reported starved
thermals.

**The fix.** `(connect_pads yes ...)` — solid connection on both pours. It also
gives the converter the lowest-impedance return, which matters more on this
board than the two pads the owner solders by hand. The remaining thermal
settings are shaped the same way: `THERMAL_BRIDGE = 0.50` against
`THERMAL_GAP = 0.25`, a wide bridge over a small gap, because a narrow spoke
into an 0603 pad starves and DRC rejects it.

**The rule.** The friendly default is a default, not a decision. Decide it
against this board's pads and write down which way you went and why.

---

# E. The scripts and the pipeline

## E1. Each script may keep its own copy of the board frame

**The belief.** Four numbers are trivial. Every script that needs the board
outline can define it.

**What broke it.** The worst geometry failure in the project, and it failed
without a single error message. `zones.py` kept `BOARD_B = 150.0` after the board
grew to 172.0, so the ground pour polygon stopped 22.5 mm short. Both radio
sockets, both antenna areas, the SETUP button and half the indicators sat
outside the ground plane — on a board whose entire routing policy assumes there
is one.

The board saved. DRC ran. The plane was simply not there.

**The fix.** `route_board.py` and `zones.py` both import the script that draws
`Edge.Cuts` and take the frame from it:

```python
import place_board
BOARD_L, BOARD_T = place_board.LEFT, place_board.TOP
BOARD_R, BOARD_B = place_board.RIGHT, place_board.BOTTOM
```

`route_board.py`'s comment beside it names the failure, so nobody re-introduces
the copy for convenience.

**The rule.** Geometry belongs to the script that draws it, and every other
script imports it. A duplicated constant does not fail loudly — it produces a
plausible board that is wrong in a way only a render will show.

## E2. The config file is the source of the numbers — **live problem**

**The belief.** `examples/base-station/design.toml` collects every tunable in one
place with the reason beside it, so a reader changes a number there and re-runs
the stage the pipeline table names.

**What broke it.** No script reads it. Grepping the repository for `design.toml` or
an import of `config` matches nothing outside `lib/config.py` itself —
its own docstring, its `load()` helper and its usage line. No pipeline stage
imports it. Every value is still a module constant in the script that uses it:

| Constant | Still lives in |
|---|---|
| `GRID = 0.10`, `VIA_COST = 25`, `STEP_COST`, `MIN_BOTTOM_RUN`, `STITCH_PITCH` | `route_board.py` |
| `MERGE_GAP = 6.0` | `merge_bridges.py` |
| `SIDE_MARGIN = 9.0`, the board frame | `place_board.py` |
| `CLEARANCE = 0.20` | `zones.py` |

And the file's own header says the opposite, in as many words: *"The scripts read
this file; they do not carry their own copies of these numbers any more."*

The values agree today. Nothing enforces it, and `design.toml`'s `[board]`
section is now a third copy of the four numbers whose second copy caused E1.

**What to do until it is wired in.** Treat `design.toml` as documentation of the
numbers and of the pipeline dependency graph — which is genuinely useful and
genuinely accurate — and change the constant in the script. Wiring the config in
has to *replace* the `import place_board` frame, not sit beside it, or it makes
E1 more likely rather than less.

**The rule.** This is E1 one level up, and it is live. A document that claims to
be the source of truth, and is not, is worse than no document: it tells a
careful reader to make a change that does nothing.

## E3. Stitching is a pipeline stage — **live problem**

**The belief.** The pipeline table in `design.toml` lists ten stages, and
`stitch` is one of them, so a stitching change costs a stitching re-run.

**What broke it.** It is a function call inside the router:
`add_stitching_vias(board, occ, pads)`, run from `route_board.main()`. The table
is honest about it —

```toml
name = "stitch"
run = "route_board.py (inside)"
seconds = 0
note = "STILL INSIDE THE ROUTER, so changing a stitching number costs a
        full re-route. Splitting it out is the next job."
```

— so `config.py design.toml stitching` follows the invalidation chain and
reports 63 s: stitch 0, pour 3, verify 60. What a stitching change actually
costs is a re-route, which the same tool prices at 1,264 s under `routing`.

**Why it cannot be lifted out as written.** It consumes two things only the
router has: the **live occupancy grid**, mutated by every net as it routes
(`via_fits`, `flood_for_via`), and `SIGNAL_VIAS`, a module global that starts
empty and is appended to inside `emit()` as each signal via is placed. A
standalone stitcher must rebuild the grid from the finished board and recover
the signal via positions from the board's own via list.

That is now known to be possible: `straighten.py` does exactly the first half —
it rebuilds `route_board`'s occupancy grid from the saved board, minus one net,
once per net and again after every chain it edits, and the whole pass still
takes about a minute.

**The rule.** A cost table that is wrong in one place and says so is far better
than one that is silently wrong. Carry the note forward; do not quietly copy the
63 seconds.

## E4. ERC passing means the schematic is right

**The belief.** A clean ERC means the netlist is what was intended.

**What broke it.** ERC only means nothing contradicts itself. A rotation sign
error swapped both pins of every rotated two-terminal part on the sheet, and ERC
stayed clean throughout — every net still had a driver and a load, they were
just the wrong ones.

**The fix.** Two mechanisms.

- **Labels, not wires.** No net is drawn as a wire between two pins. Each pin
  gets a short stub and a global label, and nets join by name. Auto-placed
  orthogonal wires cross, and two wires of different nets that cross at a
  coincident point are silently one net in KiCad — a mistake no ERC rule catches
  and no reviewer sees. With labels there is nothing to cross.
- **A gate that compares in both directions.** `check_netlist.py` exports the
  netlist with `kicad-cli` and compares it against `make_schematic.NETS` both
  ways: every pin KiCad resolved onto a net is the pin the table asked for, and
  no pin acquired a net it was never given. It exits non-zero on any difference,
  so it can gate a commit. It caught the rotation-sign bug.

**The rule.** Check the generated artefact against the table that generated it,
in both directions. Self-consistency is not correctness, and a generator's own
output is not evidence that the generator is right.

## E5. A library fix reaches the board

**The belief.** Fix the footprint in the library, re-run the netlist import, and
the board picks it up.

**What broke it.** A board **embeds** its footprints. When the jack's
"+ CENTRE" note was moved off pad 1 in the library, the board went on printing
it in the old place, because the import kept the embedded copy whenever the
library id was unchanged. That cost a debugging round chasing a fix that had
already been made.

**The fix.** `sync_footprints()` reloads any footprint from the project's own
library on every run, id unchanged or not — saving `(position, orientation,
flipped)` before removing the old one and restoring it afterwards, so a placed
board is not scrambled by a library refresh. Stock KiCad footprints never
change, so they are kept.

**The rule.** Know which of your artefacts are copies of something else, and
refresh the copies on every build. This is the edge that makes
`libraries → netlist` a real dependency rather than a nominal one.

## E7. Editing a file from a script changes only what you edited

**The belief.** A three-line Python script that reads a source file, does a
couple of `str.replace()` calls and writes it back is a safe way to make several
small edits at once — safer than hand-editing, because the replacements are
exact.

**What broke it.** On Windows, `pathlib.Path.write_text()` opens in text mode,
and text mode translates `\n` to `\r\n`. A file that was LF comes back CRLF.
Nothing in the source has changed except the edits, and `git diff --numstat`
reports **1970 insertions, 1902 deletions** on a file where ten lines were
touched.

The damage is not to the code — it still runs — it is to the history. Every
later `git log -p`, `git blame` and review of that file is now hiding ten real
lines inside two thousand fake ones, and the commit that did it looks like a
rewrite.

**The fix.** Newline handling has to be explicit in both directions:

```python
s = p.read_text(encoding="utf-8")
p.write_text(s, encoding="utf-8", newline="")     # write back what was read
```

Or use the editor tool, which does not translate. `file <path>` names the line
terminators, and `git diff --numstat` catches it before the commit does.

**The rule.** Check the diff *size* before committing, not just the diff
content. A change whose line count is wildly larger than the edit you made is
telling you that something rewrote the file — encoding, line endings, a
formatter — and the time to notice is before it is in the history, not during the
next review.

## E6. A hand-drawn route is easy to add

**The belief.** When the router cannot make one connection, hand-draw that one
from coordinates.

**What broke it.** A hand-drawn CC1 escape was tried and removed. `add_track()`
lays copper without consulting the occupancy grid, so a waypoint list that
looked right on paper ran straight through F1's pad and R1's ground pad and
shorted three nets.

**The fix.** `MANUAL_ROUTES = []`, empty on purpose, with the failure recorded
beside it so the next person knows the list is not merely unused.

**The rule.** Anything added by hand has to be checked against the board, not
reasoned about from coordinates. If a mechanism bypasses the model that keeps
the board correct, it will eventually be used to bypass the model.

---

# The three rules underneath all of it

**1. If a constraint matters, a script asserts it and refuses to save.** The
spec states this as a rule of its own, with a table of three mistakes that
reached the board in one afternoon — parts overlapping inside a block, a
connector 3.4 mm short of its edge, and a library fix that never arrived. Each
was invisible to the check that should have caught it. A constraint that lives
only in someone's attention is not a constraint.

Across the codebase this is consistent: `place_board` prints `board not saved`
and returns 2; `prune_dangling` raises rather than saving when the unconnected
count rises; `config.get()` raises on a missing value unless the caller passes a
default, because a typo in a config file should stop the run rather than
silently route the board with a clearance of `None`.

**2. Ask the authority; do not build a second one.** DRC decides whether copper
is legal — three private reimplementations produced three boards with shorts.
KiCad's connectivity engine decides what is dangling — three geometric tests
deleted 56, then 9, then 109 items. The router's own occupancy grid decides
whether a straightened line fits, because that grid is what produced a clean
board in the first place.

**3. Put the loop where the iteration is cheap.** The router costs twenty
minutes and every other stage costs a minute or less. Every structural decision
in this project follows from that one ratio: the HTML preview that argues about
placement before any board is written, the bridge merge and the straightener
that read a finished board in seconds, the pipeline table that says what a
change actually invalidates. The cost of an iteration decides how good the board
gets.
