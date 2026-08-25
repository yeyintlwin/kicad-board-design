# Routing log, base station revision B

One line per step, in the order they were taken. What was changed, what it was
changed to, what it did, and whether it was kept.

The point of the file is that the next person - or the next session - does not
have to guess which numbers were already tried, or re-derive why a value is what
it is. A number with no history attached gets changed back.

## Where this starts

| | |
|---|---|
| board | 100 x 92 mm, 61 footprints, 9 groups |
| placement | committed and DRC clean; not touched by anything below |
| copper | none - stripped 2026-08-12 to start again deliberately |
| unconnected | 101, which is the whole board |

Everything below is copper. The placement is settled and is not part of this
log.

## What was already learned, before the strip

These are conclusions, not steps. They are here so they are not re-tried.

| Finding | Evidence |
|---|---|
| The bottom layer stays a plane if every net is offered the top layer alone first | 4 per cent of copper ended up on the bottom |
| A via priced at 25 buys four short bridges where one long one belongs | SETUP_N came back with 8 vias in 8 mm; a via has to cost more than 133 for one bridge to win |
| Straightening a net while routing starves the nets after it | 5 pads unreachable |
| Rewriting copper after routing needs a private DRC, and a private DRC is wrong | three attempts, 39, 39 and 41 violations |
| Rebuilding the router's own occupancy grid is the safe way to edit finished copper | 710 to 605 segments, no new errors |
| Some staircases cannot be removed at all by editing | a corridor shallower than 45 degrees has no other shape available in 45 degree geometry |
| A turn costs nothing in the search, so a path with twenty turns ties with a path with two | not yet fixed - this is the next thing |

## The rules, as they now stand

| | Rule |
|---|---|
| 1 | Groups are routed internally first; shortest link in the group first, then longer |
| 2 | Each link avoids what is already drawn; it goes to the other side only when it cannot get round on this one |
| 3 | The bottom layer is ground. A crossing is one dive, one run, one surface |
| 4 | **A 90 degree corner is never drawn.** A corner is two 45 degree bends with a diagonal between them |
| 5 | Nothing leaves or arrives at a pad on the slant - 0, 90, 180, 270 only, until 1 mm clear of the pad |
| 6 | The 45 degree cut at a corner is the SHORT part. Long straights, small cuts, in proportion to the run |
| 7 | No dangling copper |
| 8 | GND is poured and stitched, never routed |
| 9 | **A placed part never moves.** Not to make a track fit, not as a last resort |

Rule 4 has no exception: the router reports a failure by name and stops rather
than bending the copper into a shape the board does not draw.

Rule 9 is what a failure is *not* an argument for. Moving a part invalidates
every track already drawn near it, so each move buys one connection and costs a
round of ripping and redrawing - which is the loop this file exists to get out
of. When a connection will not go, the two levers are the ORDER the connections
are made in and the COST CONSTANTS. Both are cheap and neither invalidates
copper that is already down.

## Groups: all nine, finished internally

Internal connections only. GND is not here and neither is anything that crosses
between groups.

| Group | Links | Copper | Vias | 45 cuts, mm | Nets whole |
|---|---:|---:|---:|---|---|
| DC IN + PROTECT | 6 | 97.61 mm | 0 | 0.99 - 1.41 | 4 of 4 |
| ETHERNET | 4 | 21.00 mm | 0 | none needed | 1 of 1 |
| 3V3 LDO | 3 | 25.79 mm | 0 | 0.99 | 2 of 2 |
| 5V BUCK | 14 | 143.71 mm | 0 | 0.99 - 1.98 | 5 of 5 |
| GATEWAY | 3 | 28.25 mm | 0 | 0.99 | 1 of 1 |
| TABLE RADIO | 3 | 28.25 mm | 0 | 0.99 | 1 of 1 |
| INDICATORS + SETUP | 7 | 75.66 mm | 0 | 0.99 - 1.98 | 5 of 5 |
| UART | - | - | - | - | nothing internal |
| TEST POINTS | - | - | - | - | nothing internal |

UART and TEST POINTS have no connection that begins and ends inside themselves:
the UART resistors sit between the gateway and the radio, and a test point is by
definition somewhere else's net. Both belong entirely to the between-groups pass.

**43 links, 0 refused, every net whole.** Measured on the saved file rather than
reported by the router:

| | |
|---|---|
| segments | 112 |
| 45 degree cuts | 37, from 0.99 to 1.98 mm, 1.09 average |
| square runs | 75, from 0.90 to 30.00 mm, 5.07 average |
| illegal angles | **0** |
| vias | **0** |
| copper | 420.26 mm |
| DRC | **0 violations** |

**Nothing at all is on the bottom layer.** The whole of the internal routing sits
on the top face, so the ground plane is still uncut before it has even been
poured. That is the layer policy holding on price alone, with no pass and no
exception - see step 13.

Unconnected pads 91 to 61. Those 61 are the between-group connections and GND.

### Identical circuits, identical copper

GATEWAY and TABLE RADIO hold the same four parts at the same offsets in the same
26 x 31 rectangle; one is the other shifted 56 mm. Routed independently they came
out the same LENGTH and a different SHAPE:

| | GATEWAY | TABLE RADIO |
|---|---|---|
| first | 5.50 mm down | 2.50 mm across |
| the cut | 0.99 mm | 0.99 mm |
| then | 1.80 mm across | 4.80 mm down |
| | **8.29 mm** | **8.29 mm** |

The same L, drawn in the opposite order. **Both cost exactly the same, so the
search was never choosing between them** - it had a tie, and a tie goes to
whichever state came off the heap first, which depends on what the search
happened to explore outside the block. One block has INDICATORS to its east; the
other has INDICATORS to its west and the board edge to its east.

Making A* translation-invariant would fix it in general and re-shape every net on
the board to do it. `replicate_block.py` does not touch the router: it takes one
block's copper and lays the same shapes in the twin, mapping nets by the offset
of the pads they land on, so GW_5V becomes RADIO_5V without either name being
written down anywhere.

**Every cell is tested against the twin's own grid before one is laid, and a
single blocked cell refuses the whole copy.** The twin's surroundings are not the
master's, and a half-replicated block would be worse than an honest difference.
Here nothing was blocked; DRC after the copy is still 0 violations and the
unconnected count did not move.

`compare_blocks.py "GATEWAY" "TABLE RADIO"` now reports IDENTICAL, and it is
worth re-running after anything that re-routes either of them - **replication is
not sticky.** Re-routing GATEWAY leaves TABLE RADIO carrying the old copy.

### The last two slivers went away on their own

Before the pad escape came down to 0.5 mm the board carried two Z-jogs - a
0.99 mm cut, a **0.10 mm** straight step, then another 0.99 mm cut the other way,
which is the shivering this whole line of work has been about. They are gone: the
shortest square run on the board is now 0.90 mm, which is in proportion to the
0.99 mm cuts either side of it.

Nothing was added to forbid them. A minimum straight run between two cuts was
the obvious fix and would have been the wrong one - the jogs were there because
the escape zones left nowhere better to turn, and giving the search somewhere
better removed the reason instead of banning the symptom.

### The first honest via pair

INDICATORS + SETUP is the first block to use the bottom layer, and after the
eight false vias of step 10 it was checked rather than believed. `SETUP_N` runs
1.80 mm underneath at x = 147.70, from y = 152.40 to y = 154.20. What is over
it:

```
GW_3V3   140.90,153.30 to 150.00,153.30
```

A 9 mm horizontal track straight across its path, on the top layer, at y =
153.30 - exactly between the dive and the surface. One obstacle, one dive, one
run, one surface. That is the rule, and this is what it looks like when it is
real: a crossing has something over it, and a corner disguised as a crossing
does not.

Board-wide geometry, measured on the saved file rather than reported by the
router: 51 segments, **17 cuts between 0.99 and 1.41 mm**, 34 square runs
between 1.50 and 20.00 mm, **no illegal angles and no vias at all**.

GATEWAY and TABLE RADIO came out at 29.25 mm each, to the hundredth. They are
mirror-image blocks holding the same four-pad rail, so that is what a correct
router should produce, and it is the cheapest correctness check on the board.

ETHERNET holds only `+3V3` internally; its SPI lines all run to the gateway and
belong to the between-groups pass. Its four links came out entirely square - the
module's two 3V3 pins and the three decoupling capacitors sit on one line, so
there was no corner to cut.

3V3 LDO is where two workflow faults surfaced, both of which would have been
silent:

- **A pad reference is not unique.** U2 is a SOT-223 and its tab is numbered 2
  as well as its middle pin, so the block has two pads called `U2.2`, 6.30 mm
  apart, both on +3V3, both needing copper between them. Keyed on the reference,
  the union-find called them one node, declared them already joined and skipped
  the link. The tab would have been left connected to nothing. Keys are now the
  pad's identity - reference and position - and the report disambiguates them as
  `U2.2#1` and `U2.2#2`.
- **A rip by net name crosses block lines.** +3V3 has pads in ETHERNET and pads
  here, so re-routing this block would have deleted ETHERNET's finished copper.
  `rip.py --box` confines removal to the block's rectangle: the run reports
  `ripped 0 items inside 177,80 to 191,108`, and ETHERNET's 21.00 mm is still
  there afterwards, measured.

## Steps

| # | Date | Change | Result | Kept |
|---|---|---|---|---|
| 0 | 2026-08-12 | Stripped all tracks, vias and zones | 605 segments and 192 vias removed; placement untouched | yes |
| 1 | 2026-08-12 | `connect.py R1.1 D1.2` - Q1_GATE, the shortest pair in DC IN + PROTECT | 6.30 mm, 1 segment, no corner, no via, top layer only, 0.4 s. Unconnected 101 to 100 | yes |
| 2 | 2026-08-12 | `connect.py F1.2 Q1.2` - V_FUSED | 10.80 mm against 8.52 straight, 27 per cent longer, 2 segments | yes |
| 3 | 2026-08-12 | `connect.py D2.1 Q1.3` - V_PROT | 15.67 mm against 11.04, 42 per cent longer, 5 segments | yes |
| 4 | 2026-08-12 | `connect.py F1.1 J1.1` - V_IN | 18.03 mm against 14.19, 27 per cent longer, 6 segments | yes |
| 5 | 2026-08-12 | `connect.py R1.1 Q1.1` - closes Q1_GATE | 20.27 mm against 14.89, 36 per cent longer, 3 segments | yes |
| 6 | 2026-08-12 | `connect.py D1.1 Q1.2 --bottom` - closes V_FUSED, asked for through the bottom layer | 30.87 mm with 2 vias, against 36.26 mm and 21 segments on the top layer. The bottom route is 5.4 mm shorter and a third of the segments | superseded by 9 |
| 7 | 2026-08-12 | The search gained DIAGONAL MOVES, at root two the cost of a straight one. Both cells beside a diagonal must be usable, so it cannot squeeze between two obstacles touching at a corner | V_IN fell from 18.03 mm to 15.10, and from 27 per cent longer than the straight line to 6 | yes |
| 8 | 2026-08-12 | `path_to_segments` collapses a run in any direction, not only along an axis | Diagonal steps were each their own 0.14 mm track: V_IN came back as 61 segments where it is 4 | yes |
| 9 | 2026-08-12 | Every bend costs TURN_COST = 300, and a right angle costs twice that. Ripped the block and drew all six again | See the table below | yes |
| 10 | 2026-08-12 | Measured the eight vias instead of tuning for them | All four pairs 0.90 mm, on one axis, with nothing underneath. They are corners, not crossings | - |
| 11 | 2026-08-12 | `MIN_DIAGONAL` counter kept as a saturating step count instead of a truncated bucket count | 8 vias to 0, and the connection that had "no path" routed. No constant changed | yes |
| 12 | 2026-08-12 | `DIAGONAL_PENALTY = 1.7` - a 45 degree millimetre costs 1.7 straight ones | Cuts fell from 5.52-8.20 mm to 0.99-2.40 mm, average 1.44 against the coil's 1.98 | yes |
| 13 | 2026-08-12 | `TOP_FIRST = False` - the layer policy is a price, not a separate pass | Q1_GATE 50.07 mm to 17.22 mm. Still 0 vias, so the price holds the plane on its own | yes |
| 14 | 2026-08-12 | Heuristic covers the shared offset diagonally, and measures to the goal's bounding box rather than looping over 1,800 cells | Two connections that took ten minutes take three | yes |
| 15 | 2026-08-12 | `union()` moved after `emit()`, not before the routing it guards | A failed link no longer marks its pads joined; the alternative link that closes the net is tried instead of skipped | yes |
| 16 | 2026-08-12 | A third pad routes to its NET's copper, not to the pad it was paired with | D1.1 meets V_FUSED where V_FUSED is, not 21 mm away at Q1.2 | yes |

### Step 10: the eight vias were not crossings

The block came back with eight vias. Four pairs, one per net, and every pair had
the same signature:

| Net | Dived at | Surfaced at | Went under |
|---|---|---|---|
| V_IN | 120.300, 89.900 | 119.400, 89.900 | 0.90 mm, same y |
| V_FUSED | 134.200, 92.000 | 133.300, 92.000 | 0.90 mm, same y |
| V_PROT | 128.000, 92.000 | 128.000, 91.100 | 0.90 mm, same x |
| Q1_GATE | 127.000, 91.000 | 127.000, 90.100 | 0.90 mm, same x |

0.90 mm is `MIN_BOTTOM_RUN` - the shortest crossing the rules allow. Each pair
starts and ends on the same axis, and there is nothing underneath any of them.
**They are not crossings. They are corners.** A via resets the heading, so where
a 45 degree corner is illegal, a pair of vias is the only way to turn.

The other tell: every 45 degree run in the block ended in a via. Not one of them
ended in a bend.

### Step 11: why a 45 degree corner was illegal - the counter never counted

`MIN_DIAGONAL` is carried in the search state as a count of consecutive 45 degree
steps, and a run may not turn until the count reaches the minimum. The count was
held in buckets of six steps and **stored truncated**:

```python
nsteps = (diagonal + 1) if step_direction == heading else 1
...
(layer, ncol, nrow, nrun, step_direction,
 ndiagonal // DIAGONAL_BUCKET * DIAGONAL_BUCKET)
```

The stored value is `steps // 6 * 6`. The next step reads it back and increments
it: 0 becomes 1, 1 is stored as 0, 0 becomes 1. It never reaches six. So
`diagonal < minimum` was true forever and **a 45 degree run could never legally
end** - only arrive at its target, or take a via.

Fixed by keeping the true count, saturating at the minimum:

```python
ndiagonal = min(diagonal + 1, MIN_DIAGONAL_STEPS) if step_direction == heading else 1
```

Eight values in the state instead of 106, and no quantisation to be wrong about.

| | Vias | Copper | Longest 45 cut |
|---|---:|---:|---:|
| before | 8 | 67.26 mm, one connection failed | 8.20 mm |
| after | **0** | 140.19 mm, all six made | 11.17 mm |

Every constant was left exactly where it was. Three rounds had been spent tuning
`PAD_ESCAPE`, `TURN_COST` and `DIAGONAL_PENALTY` looking for the number that
would bring the via count down, and none of them was the problem.

### Step 12: a diagonal now costs more per millimetre than a straight run

`DIAGONAL_PENALTY = 1.7`. A diagonal step covers root two and used to cost root
two, so per millimetre the two shapes were the same price and the search simply
took the geometrically shortest path - which between two pads offset in both axes
is one long diagonal. That is where the 5.52, 6.65 and 8.20 mm cuts came from.

Above root two the arithmetic flips: covering an offset of one cell in each axis
costs 1.414 x penalty as a diagonal against 2 as a straight pair. Straight runs
win, and a diagonal appears only at a corner, where one is compulsory. The cut
comes out as short as `MIN_DIAGONAL` allows.

`MAX_DIAGONAL` is no longer enforced. A maximum was the wrong tool: it chops one
long diagonal into two long diagonals, because the reason the cut was long was
never a missing limit.

### Step 13: "top layer first" stopped being a separate pass

The layer policy was two searches - the top layer alone, and only if that found
nothing, the whole board. That accepts a top-only path **at any length**, because
the alternative is never priced. With the counter fixed, Q1_GATE's second link
came back at 50.07 mm against a 14.89 mm straight line: it walked three sides of
the block to avoid a crossing.

The arithmetic says it should not have. The shortest legal crossing costs 950 in
search terms - two vias at 25 and nine bottom cells at 100 - and that detour cost
3,500. So the policy is said as a price and searched once: `TOP_FIRST = False`.
A crossing wins only when going round is worth more than nine millimetres of top
copper, which is the rule, arithmetically, with no cliff in it.

### Step 14: the heuristic learned about diagonals

A* was estimating the remaining cost as the Manhattan distance times the cheapest
step. True while the search could only move along the four compass directions;
wrong once it could move diagonally, and wrong in whichever direction the penalty
pushed it. At penalty 1.7 a diagonal step costs 24 and removes 2 from the
Manhattan distance - 12 per unit against an estimate of 10 - so the estimate
undershot and the search explored states it would never use. Two connections that
had taken twenty seconds took over ten minutes.

The estimate now covers the shared part of the offset diagonally and the rest
straight, or goes all the way round straight, whichever is cheaper. Obstacles and
turns can only add to that, so it stays a lower bound.

### Step 17: Q1 turned 90 degrees, on instruction

Every configuration with a diagonal priced above root two left Q1's gate pin
unroutable. The four constants that could plausibly have helped were each tried
on their own:

| Trial | Changed | Cuts, mm | Vias | Gate |
|---|---|---|---:|---|
| K | penalty 1.0 | 0.99 - 8.20 | 0 | reached |
| J | penalty 1.7 | 0.99 - 2.40 | 0 | **no** |
| L | penalty 1.45 | 0.99 - 2.40 | 0 | **no** |
| M | penalty 1.7, min cut 0.7 | 0.71 - 2.40 | 0 | **no** |
| N | penalty 1.7, pad escape 0.6 | 0.99 - 1.27 | 0 | **no** |

The mechanism is not congestion. **Pricing the diagonal makes tracks straight,
and straight tracks seal a corridor that slanted ones leave open.** V_FUSED and
V_PROT are the two shortest connections in the block, so they are drawn first,
and drawn straight they close the gate's only way out.

It was not the placement leaving too little room either: on an empty grid the
gate had 9 to 12 mm clear in three directions. It was three nets arriving on one
face of a SOT-23 - pins 1 and 2 stacked on the west face, pin 3 alone on the
east - so the two power nets came in over the top of the gate.

Turned 90 degrees, the two power pins face north and south and the gate leaves
west on its own, with 30 mm of clear board in front of it and neither power net
between.

**This does not weaken rule 9.** The rule is that a routing failure is never an
argument for moving a part, and it held: five configurations were measured and
reported before the placement was touched at all, and the instruction to turn
Q1 came from the developer, not from the router giving up. What the rule forbids
is the loop - move, rip, redraw, move again - not a deliberate placement
decision taken once, with the measurements in front of it.

### Step 9: what a turn cost bought

Six connections, redrawn from nothing with diagonals and a price on bending.

| Net | Before | After | Segments |
|---|---:|---:|---|
| Q1_GATE R1.1-D1.2 | 6.30 | 6.30 | 1 to 1 |
| V_FUSED F1.2-Q1.2 | 10.80 | 10.24 | 2 to 3 |
| V_PROT | 15.67 | **11.09** | 5 to **2** |
| V_IN | 18.03 | **15.10** | 6 to **2** |
| Q1_GATE R1.1-Q1.1 | 20.27 | **28.82** | 3 to 6 |
| V_FUSED D1.1-Q1.2 | 30.87, 2 vias | **22.66**, none | 7 to **2** |
| | 101.94, 2 vias | **94.21, none** | 23 to **16** |

V_PROT came out at 11.09 mm against a straight line of 11.04 - the direct path,
to within a tenth of a millimetre. V_FUSED's second link no longer needs the
bottom layer at all: two vias and 8 mm of copper bought back by letting the
search go diagonally.

The one that got worse is Q1_GATE's second link, from 20.27 to 28.82. Nothing
about it changed; the five connections routed before it did, and they now sit
where it used to go. That is the cost of routing in a fixed order, and it is an
argument for choosing the order deliberately rather than by distance alone.

### The three changes, and why they are one change

None of these is a tidying pass. They are all the same defect seen from three
sides: the search could not express a diagonal, so it produced staircases; the
segment builder could not express a diagonal run, so it chopped them into grid
steps; and nothing charged for a bend, so among equally long paths it took
whichever it found first. Fixing any one alone would not have helped much -
diagonals without a turn cost gave a 61-piece track, and a turn cost without
diagonals would only have made the staircases longer.

DC IN + PROTECT is finished: six links, 101.94 mm of copper, two vias, and 95
connections left on the board.

### What the first six connections showed

Every one of them except the first came out 27 to 42 per cent longer than the
straight line between its pads, and the first was only clean because its two pads
happened to be on the same row.

The reason is not congestion. **The search can only move along the four compass
directions.** It has no diagonal move at all, so every path it finds is a
Manhattan path and the mitre pass afterwards only shaves the corners off a
staircase that is already there. That is the root of the shivering: it is not a
tidying problem, it is a movement problem.

Giving the search four more neighbours at 1.41 times the cost would remove it at
source. Not done yet - it is the next change, and it is why the copper was
stripped rather than patched.

### GND

Not routed, not counted, not thought about until the end. It is poured on both
layers and stitched, and `connect.py` refuses to route it rather than leaving
that to memory. 34 of the board's ground pads are handled that way.

## Routing by hand, one connection at a time

Started at step 1. The board is being routed deliberately rather than in one
twenty-minute pass, so that each decision can be looked at while it is still
cheap to change.

The order is by distance, closest first, inside a group before between groups.
Closest first is not arbitrary: a short connection has the fewest ways to go
wrong and takes the least room, and each one routed early is one less obstacle
for the ones that are hard.

`connect.py --list "<group>"` ranks what is left in a group. `connect.py A B`
makes one connection and stops. Both take under a second.

### DC IN + PROTECT, in order

GND is not in this list. It is poured on both layers and stitched.

| | Net | From | To | mm | Done |
|---|---|---|---|---:|---|
| 1 | Q1_GATE | R1.1 | D1.2 | 6.52 | step 1 |
| 2 | V_FUSED | F1.2 | Q1.2 | 8.52 | |
| 3 | V_PROT | D2.1 | Q1.3 | 11.04 | |
| 4 | V_IN | F1.1 | J1.1 | 14.19 | |
| 5 | Q1_GATE | R1.1 | Q1.1 | 14.89 | |
| 6 | V_FUSED | D1.1 | Q1.2 | 21.24 | |

The distances are straight lines between pad centres, so they are a lower bound
on the track and a fair way to rank. Rows 5 and 6 close the two nets that have
three pads each; rows 1 to 4 are the first link of each net.
