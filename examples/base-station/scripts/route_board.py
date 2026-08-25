"""Route the base-station carrier PCB (plan Task 5, steps 1-2).

    <KiCad>/bin/python.exe hardware/base-station/scripts/route_board.py

The routing engine is the one the table display uses, unchanged: a deterministic
grid A* over both copper layers, because kicad-cli has no autorouter and KiCad
10 dropped Specctra DSN export. It is re-runnable - every track, via and zone it
made last time is deleted first - so the board is a pure function of this file
and of the placement script beside it.

What differs here is only the board. This one is roomy where the table display
was desperate: 100 x 92 mm for 54 parts, and nothing finer than a SOT-23. So the
rules go back up to the plan's 0.20 mm clearance with 0.25 mm signal tracks, and
0.50 mm on everything carrying supply current. There is no high-voltage class.

THREE RULES SHAPE WHAT COMES OUT, and each is enforced here rather than checked
by eye afterwards:

  The bottom layer is ground.   Every net is offered the top layer alone first.
                                Only a connection that cannot be made up there
                                is allowed a crossing, and the search prices
                                bottom-layer travel at ten times top-layer travel
                                so the crossing stays a crossing.

  Blocks are routed inside      Every functional block is finished internally,
  first.                        block by block, before a single connection
                                crosses a boundary. Otherwise a long inter-block
                                net drives through the middle of a block and its
                                own short loops detour around it.

  No dangling copper.           prune_dangling asks KiCad's own connectivity
                                engine - the one behind the DRC report - which
                                ends connect to nothing, and deletes those.

GND is not routed. It is poured on both layers by zones.py and stitched, so
every ground pad connects through copper rather than through 34 hand-routed
branches.
"""

import heapq
import math
import os
import sys

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

PROJECT = os.path.dirname(HERE)
BOARD_PATH = os.path.join(PROJECT, "base-station.kicad_pcb")

# For the board frame and the block declaration order, both of which belong to
# the script that draws them. Block membership itself comes off the board's
# groups. Keeping a second copy of the frame here is how zones.py came to pour
# ground over only the top three quarters of the board.
import place_board  # noqa: E402  - needs HERE on sys.path, set just above

# --- Board frame and rules -------------------------------------------------
BOARD_L, BOARD_T = place_board.LEFT, place_board.TOP
BOARD_R, BOARD_B = place_board.RIGHT, place_board.BOTTOM
# The board setup enforces 0.50 mm copper-to-edge. A via is the fattest thing
# the router places, so the routable region stops 0.50 + via radius from the cut.
EDGE_CLEARANCE = 0.50
EDGE_KEEPOUT = EDGE_CLEARANCE + 0.30

# 0.10 mm. Revision A needed 0.05 because the USB-C receptacle's twelve solder
# tails sat on 0.5 mm pitch and quantised into each other on anything coarser.
# Revision B has no USB-C. Its tightest pitch is the SOT-23 gate FET at 0.95 mm
# and the regulator's SOIC-8 at 1.27; everything else is 2.54 mm header or 0805.
#
# The grid is quadratic in search cost - 0.05 mm over a 100 x 92 mm board is
# 3.7 million cells per layer, and routing did not finish in ten minutes. At
# 0.10 mm it is 922 thousand.
GRID = 0.10

CLEARANCE = 0.20             # the plan's figure, and every netclass agrees
HV_CLEARANCE = 0.20          # no high-voltage class on this board
# Halos are sized on the board-wide clearance, not on the stricter EPD_HV class.
# A halo has to be laid down before it is known which class will route past it,
# and a stricter net asks for its extra millimetres through the per-net ring in
# `cell_free` instead.
MAX_CLEARANCE = CLEARANCE

# Track widths and clearances.
#
# This board has room, so it uses the plan's figures rather than fighting for
# space the way the table display had to: 0.25 mm on signals against a 0.20 mm
# minimum, and 0.50 mm on anything carrying module supply current.
#
# 0.50 mm of 35 um copper carries about 1.6 A at a 10 degC rise, against a
# 1.1 A polyfuse hold current and a worst case of roughly 0.75 A with both
# modules transmitting - so the supply tracks are sized above the fuse that
# protects them, which is the right way round. The project file carries the
# matching net classes.
WIDTH_SIGNAL = 0.25
WIDTH_HV = 0.25
WIDTH_POWER = 0.50
# Sizes the halo stamped around foreign copper, which is laid down before it is
# known which net will route past it, so it has to assume the widest track.
# Shrinking it to open the receptacle's 0.5 mm-pitch corridor was tried and
# reverted: it let 0.50 mm supply tracks settle 0.10 mm from their neighbours
# and produced 63 clearance violations.
WIDTH_MAX = 0.50
# Revision A needed a 0.15 mm exception for CC1 and CC2, which left a USB-C
# receptacle between 0.5 mm-pitch tails. Revision B has no USB-C and no net that
# has to squeeze anywhere, so there is no exception.
WIDTH_BY_NET = {}

VIA_DIAMETER = 0.60
VIA_DRILL = 0.30
VIA_COST = 25                # in grid steps; a mild bias against layer changes

# --- The bottom layer is ground --------------------------------------------
#
# Signals route on the top layer. The bottom layer is a ground pour, and the only
# thing a signal may do down there is duck under a top-layer track that is in the
# way: via down, cross, via back up.
#
# Every bottom-layer track cuts a slot in the plane, and every net crossing that
# slot has to send its return current around the end of it. A short crossing cuts
# a short slot. A long haul cuts a long one, and a plane with long slots in it is
# not a plane. On two layers there is exactly one ground layer, and it is the one
# being cut.
#
# This is enforced by price rather than by prohibition, because a hard ban leaves
# a genuinely blocked net with nowhere to go. A step costs 10 on top and 100 on
# the bottom, and a via pair costs 50, so a bottom hop L mm long is worth taking
# only when going round on top would cost more than about 10 x L:
#
#     bottom:  (L / 0.10) x 100 + 50   =   1000 L + 50
#     top:     (D / 0.10) x 10         =   100 D
#     equal at D = 10 L + 0.5
#
# A 1 mm hop under one track therefore beats a 10.5 mm detour, which is the trade
# that should happen. A 5 mm bottom run would need a 50 mm detour to be worth it,
# which on a 100 mm board never comes up.
#
# The price is the second line of defence, not the first. route_net offers every
# connection the top layer alone before it offers both, so anything that ends up
# on the bottom is there because there was no way round. report_layers() checks
# afterwards what actually happened.
STEP_COST = {pcbnew.F_Cu: 10, pcbnew.B_Cu: 100}

# HOW "TOP FIRST" IS ENFORCED: by price, or by a separate pass.
#
# The rule is "get round on this side; go to the other side only when you
# cannot". Two ways to say that, and they do not mean the same thing.
#
# As a PASS (True): search the top layer alone, and only if that finds nothing at
# all, search again with vias. This is what the router did, and it has one bad
# property - a top-only path is accepted at any length, because the alternative
# was never priced. Q1_GATE came back at 50.07 mm against a 14.89 mm straight
# line, walking three sides of the block, when a single crossing would have cost
# 950 in search terms against the 3,500 that detour cost.
#
# As a PRICE (False): one search, in which a bottom cell costs ten times a top
# one and a via costs 25 on top of that. The shortest legal crossing then prices
# at 950, which is nine millimetres of top copper - so the search goes round
# whenever going round is worth less than nine millimetres, and dives when it is
# not. That is the rule, arithmetically, with no second pass and no cliff.
TOP_FIRST = False
# Longest bottom-layer segment the rule tolerates. Wide enough to cross a 0.5 mm
# power track with its clearance and land a via either side, and no wider.
# Reported, not enforced: by the time a run is this long, the top layer has
# already refused the connection, and the alternative to a long crossing is no
# connection at all.
MAX_BOTTOM_RUN = 6.0
# Shortest one that is physically possible. Two 0.60 mm vias need 0.60 mm between
# centres before their barrels touch, and 0.85 leaves the drills a real gap. The
# search would otherwise happily dive and surface one 0.1 mm cell apart to step
# over a single blocked cell, which put two ETH_INT vias in the same hole.
# WHAT A CORNER COSTS. Nothing, before this - which is why a path with twenty
# turns tied with a path with two and the search took whichever it found first.
#
# 50 is half a millimetre of top-layer travel. The number came down from 300,
# which was wrong in the other direction: at 300 the search would go three
# millimetres out of its way to avoid a single bend, and it drew sweeping
# diagonals across the block that no one would draw by hand.
#
# The shape to aim at is a planar coil - see lib/spiral.py, which draws one.
# Long straight runs, a single 45 degree cut at each corner, and the cut in
# proportion to the run rather than a fixed size. A corner should cost enough
# that the search does not wander into one, and not so much that avoiding one is
# worth a detour.
TURN_COST = 50

# WHAT A 45 DEGREE MILLIMETRE COSTS, against a straight one.
#
# At 1.0 the two are the same price per millimetre: a diagonal step covers root
# two and costs root two. The search is then indifferent between the two shapes
# and simply takes the shorter path, and the shorter path between two pads offset
# in both axes is one long diagonal. That is where the sweeping cuts came from -
# not from a bug, from a tariff that said a diagonal is free.
#
# Above root two the arithmetic flips. Covering (1, 1) as a diagonal costs
# 1.414 x PENALTY; covering it as two straight steps costs 2. So at any penalty
# over 1.414 the straight pair is cheaper, the search lays axis-aligned runs, and
# a diagonal appears only where one is compulsory - at a corner, because a 90
# degree corner is never drawn. The cut then comes out as short as the rules
# allow, which is the shape a coil has: long straights, a small cut at each
# corner. lib/spiral.py draws one to measure against - its straight sides are
# 5.2 mm and its corner cuts are 1.98 mm, a ratio of about 1 to 2.6.
DIAGONAL_PENALTY = 1.7

# THE SHORTEST 45 DEGREE CUT THAT COUNTS AS A DECISION.
#
# A cut shorter than this is a wobble: at 0.14 mm - one grid step - it reads as a
# grid artefact, not as a corner someone drew. This is the floor, and it is the
# only limit on cut length that the search enforces.
#
# There is deliberately NO MAXIMUM any more. A maximum was the wrong tool for the
# real complaint, which was that the cuts were as long as the runs they joined -
# 5.5, 6.7 and 8.2 mm in a block whose longest straight was 11 mm. That is a
# PRICE problem, not a limit problem: while a diagonal millimetre cost the same
# as a straight one, one long diagonal was the cheapest path between two pads
# offset in both axes, and a hard cap would only have chopped it into two long
# diagonals. DIAGONAL_PENALTY prices it instead, and the cuts come out short
# because short is now cheap - not because a rule forbids long ones.
#
# The history of the floor: it started at 5 mm and came down twice, each time
# because the geometry said so. A diagonal of length L needs L over root two of
# offset in BOTH axes, plus the straight escape at each end. At 5 mm that is
# 5.5 mm in one axis and 3.5 in the other, and four of the six connections in a
# 32 x 28 mm block had no legal path. D2.1 and Q1.3 sit 0.94 mm apart across and
# 11 mm along, so no cut longer than 1.33 mm can exist between them at any price.
MIN_DIAGONAL = 1.0
# Reported by preview_routes.py, not enforced. A cut longer than this is worth
# looking at; it is not worth failing a connection over.
MAX_DIAGONAL = 5.0

# HOW FAR A TRACK RUNS SQUARE BEFORE IT MAY TURN. Measured from the edge of the
# pad, in millimetres.
#
# "The first step must be orthogonal" was the first attempt at this rule and it
# is worth almost nothing: a step is 0.1 mm, so a track left J1.1 straight for
# one tenth of a millimetre and then went diagonal. To anyone looking at the
# board it left the pad on the slant.
#
# So the rule is geometric instead of procedural. Every cell within this distance
# of any pad is marked, and no diagonal move may begin or end on a marked cell -
# which makes it true of every track near every pad, not only of the two ends of
# the one being routed.
PAD_ESCAPE = 0.5
# 0.5, down from 1.0, and the argument is electrical rather than cosmetic.
#
# At 1.0 the escape zones of V_PROT's own three capacitors, sitting in a column,
# merged into a corridor its own tracks could not turn in - so the regulator's
# VIN pin reached its input capacitor by a 12.18 mm route, against a 3.68 mm
# straight line. That loop is the second most important on a buck converter
# after the switching node, and its area is what it is because of that number.
#
# At 0.5 the same connection is 4.29 mm. The whole block fell from 164.80 mm of
# copper to 143.71, from 16 cuts to 12, with no vias either way and every net
# still whole. FB and BOOT came down too.
#
# 0.5 mm is twice the width of a signal track and once the width of a power one,
# so a track still leaves its pad square by a distance anyone can see. The rule
# is kept; only my guess at the number was wrong.

MIN_BOTTOM_RUN = 0.85
# In integers. int(round(0.85 / 0.10)) is 8, not 9: the division lands on
# 8.499999999999998 and rounds down, so the minimum crossing would have been
# 0.80 mm and not the 0.85 the comment above argues for.
MIN_BOTTOM_CELLS = -(-int(round(MIN_BOTTOM_RUN * 1000)) // int(round(GRID * 1000)))

# A diagonal step covers GRID x root two, so these are in steps, not cells.
DIAGONAL_STEP_MM = GRID * 1.41421356
# In steps, saturating. The state carries "how many 45 degree steps in a row so
# far", and the only question ever asked of it is whether that has reached the
# minimum - so it stops counting there and the state grows by 8 values, not 106.
#
# THIS COUNTER WAS BROKEN FROM THE DAY IT WAS WRITTEN. It used to be held in
# buckets of six steps and stored as `steps // 6 * 6`, which the next step then
# read back and incremented: 0 becomes 1, 1 is stored as 0, 0 becomes 1 again.
# It never reached six, so `diagonal < minimum` was true forever and A DIAGONAL
# RUN COULD NEVER LEGALLY END. The only ways off a diagonal left were arriving at
# the target, or a via - which is exactly what the board showed: every one of the
# four diagonals in DC IN + PROTECT ended in a via, and the eight vias in a block
# that needs none were not crossings at all. They were corners.
MIN_DIAGONAL_STEPS = max(1, int(round(MIN_DIAGONAL / DIAGONAL_STEP_MM)))

# Smallest gap a fabricator will hold between two solder mask openings before
# they merge and the dam between them peels. Used to size pad keep-outs, since a
# pad that opens its mask wider than its copper - a fiducial does - needs more
# room than its copper clearance alone asks for.
MASK_BRIDGE = 0.25

# Neither module has an on-board chip antenna - both use U.FL - so unlike the
# table display there is no antenna volume to keep copper out of.
ANTENNA_RULE_AREA = None

GND_NET = "GND"

# Everything carrying supply current, at 0.50 mm. SW_NODE is in the list because
# it carries the whole inductor current, not because it is a supply rail.
POWER_NETS = {"V_IN", "V_FUSED", "V_PROT", "SW_NODE", "+5V", "+3V3",
              "GW_5V", "RADIO_5V", "GW_3V3"}
HV_NETS = set()

# Routed in this order within each pass, so the nets that carry current or matter
# most get the direct paths and the indicators take what is left.
PRIORITY = [
    # 1. the switching loop, first on the whole board. It is the shortest copper
    #    here and the only copper whose length changes how a part behaves. It is
    #    also what happens when it goes second: routing V_PROT into the
    #    regulator's VIN pin first walled in the switch pin next door, and the
    #    inductor could not be reached at all.
    "SW_NODE", "BOOT", "FB",
    # 2. the input chain, from the jack to the regulator
    "V_IN", "V_FUSED", "Q1_GATE", "V_PROT",
    # 3. the rails
    "+5V", "+3V3", "GW_5V", "RADIO_5V", "GW_3V3",
    # 4. the inter-processor UART, kept together and short
    "GW_TX_MCU", "GW_TX", "GW_RX_MCU", "GW_RX",
    # 5. the SPI bus to the Ethernet module, clock first
    "ETH_SCK", "ETH_MOSI", "ETH_MISO", "ETH_CS", "ETH_INT", "ETH_RST",
    # 6. the button, then the indicators last - but the LED cathodes before the
    #    anodes. A cathode runs 44 mm back to the gateway that sinks it; an
    #    anode is a 3 mm drop inside its own block. The anode is the one that
    #    can afford to detour, so it goes second.
    "WIFI_LED_K", "RADIO_LED_K", "SETUP_N",
    "PWR_LED_A", "WIFI_LED_A", "RADIO_LED_A",
]

LAYERS = (pcbnew.F_Cu, pcbnew.B_Cu)

# The eight ways a track can leave a cell, in order around the circle, so the
# angle between two of them is the distance between their positions in this list.
DIRECTIONS = [(1, 0), (1, 1), (0, 1), (-1, 1),
              (-1, 0), (-1, -1), (0, -1), (1, -1)]

COLS = int(round((BOARD_R - BOARD_L) / GRID)) + 1
ROWS = int(round((BOARD_B - BOARD_T) / GRID)) + 1


def to_col(x):
    return int(round((x - BOARD_L) / GRID))


def to_row(y):
    return int(round((y - BOARD_T) / GRID))


def to_x(col):
    return BOARD_L + col * GRID


def to_y(row):
    return BOARD_T + row * GRID


def mm(value):
    return pcbnew.FromMM(value)


def point(x, y):
    return pcbnew.VECTOR2I(mm(x), mm(y))


def net_width(net):
    if net in WIDTH_BY_NET:
        return WIDTH_BY_NET[net]
    if net in HV_NETS:
        return WIDTH_HV
    if net in POWER_NETS:
        return WIDTH_POWER
    return WIDTH_SIGNAL


def net_clearance(net):
    return HV_CLEARANCE if net in HV_NETS else CLEARANCE


class Occupancy:
    """Per-layer grid of which net owns each cell, plus a hard-blocked mask."""

    # Cell values:
    #   None      free
    #   ""        permanently blocked, or wanted by two nets so neither may have it
    #   "NET"     reserved as NET's halo
    #   "!NET"    NET's actual copper - a halo may never erase this
    def __init__(self):
        self.cells = {layer: [None] * (COLS * ROWS) for layer in LAYERS}

    def index(self, col, row):
        return row * COLS + col

    def get(self, layer, col, row):
        value = self.cells[layer][self.index(col, row)]
        if value and value[0] == "!":
            return value[1:]
        return value

    def stamp_rect(self, layer, x1, y1, x2, y2, owner):
        c1, c2 = max(0, to_col(x1)), min(COLS - 1, to_col(x2))
        r1, r2 = max(0, to_row(y1)), min(ROWS - 1, to_row(y2))
        grid = self.cells[layer]
        for row in range(r1, r2 + 1):
            base = row * COLS
            for col in range(c1, c2 + 1):
                cur = grid[base + col]
                if cur == "" or (cur and cur[0] == "!"):
                    continue
                grid[base + col] = owner if cur is None else ("" if cur != owner else owner)

    def block_rect(self, x1, y1, x2, y2, layers=LAYERS):
        for layer in layers:
            c1, c2 = max(0, to_col(x1)), min(COLS - 1, to_col(x2))
            r1, r2 = max(0, to_row(y1)), min(ROWS - 1, to_row(y2))
            grid = self.cells[layer]
            for row in range(r1, r2 + 1):
                base = row * COLS
                for col in range(c1, c2 + 1):
                    grid[base + col] = ""

    def claim_rect(self, layer, x1, y1, x2, y2, owner):
        """Reserve the halo around a piece of copper.

        A halo is not the owner's property, it is the gap that has to exist. Two
        earlier versions got this wrong. Letting a later net overwrite the halo
        let it lay copper straight through; letting the first claimer keep it let
        *that* net route into its own halo and end up 0.075 mm from the neighbour
        it was supposed to clear. So a cell wanted by two nets belongs to
        neither: `stamp_rect` marks it permanently blocked.
        """
        self.stamp_rect(layer, x1, y1, x2, y2, owner)

    def force_cells(self, layer, cells, owner):
        """Mark cells where this net's copper actually sits.

        Tagged so a later net's halo cannot blank them. Without that, an early
        route passing legally 0.28 mm from a connector escape lane would erase
        the lane from the grid, and the net that owned it became unroutable.
        """
        grid = self.cells[layer]
        tagged = "!" + owner
        for _, col, row in cells:
            if 0 <= col < COLS and 0 <= row < ROWS:
                grid[self.index(col, row)] = tagged


def require_clean_board(board):
    """This script only adds copper; `zones.py --strip` clears the previous run.

    Removing tracks through `BOARD.Remove()` corrupts the board on this KiCad
    build: afterwards every accessor hands back undowncast swig pointers and
    even `FOOTPRINT.Pads()` stops working. So the pipeline is

        zones.py --strip  ->  place_board.py  ->  route_board.py  ->  zones.py

    and this refuses to run on a board that still carries copper.
    """
    existing = len(board.GetTracks())
    if existing:
        sys.exit(
            f"board still carries {existing} tracks/vias; "
            "run `scripts/zones.py --strip` first"
        )
    print("board is clean; routing from scratch")


def collect_pads(board):
    pads = []
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            net = pad.GetNetname()
            box = pad.GetBoundingBox()
            pads.append(
                {
                    "ref": f"{fp.GetReference()}.{pad.GetNumber()}",
                    "net": net,
                    "x": pcbnew.ToMM(pad.GetPosition().x),
                    "y": pcbnew.ToMM(pad.GetPosition().y),
                    "left": pcbnew.ToMM(box.GetLeft()),
                    "top": pcbnew.ToMM(box.GetTop()),
                    "right": pcbnew.ToMM(box.GetRight()),
                    "bottom": pcbnew.ToMM(box.GetBottom()),
                    "front": pad.IsOnLayer(pcbnew.F_Cu),
                    "back": pad.IsOnLayer(pcbnew.B_Cu),
                    # A pad may override the board's clearance and its solder
                    # mask expansion, and some do: a fiducial asks for 0.60 mm
                    # of clearance against the board's 0.20, and opens its mask
                    # 0.50 mm past its copper. Assuming the board default put a
                    # track 0.375 mm from FID3 - legal by the router's own halo,
                    # and two DRC violations on the real board.
                    "clearance": pcbnew.ToMM(pad.GetOwnClearance(pcbnew.F_Cu)),
                    "mask": pcbnew.ToMM(pad.GetLocalSolderMaskMargin() or 0),
                    "pad": pad,
                }
            )
    return pads


def build_occupancy(pads):
    occ = Occupancy()

    # Board edge keep-out.
    occ.block_rect(BOARD_L, BOARD_T, BOARD_R, BOARD_T + EDGE_KEEPOUT)
    occ.block_rect(BOARD_L, BOARD_B - EDGE_KEEPOUT, BOARD_R, BOARD_B)
    occ.block_rect(BOARD_L, BOARD_T, BOARD_L + EDGE_KEEPOUT, BOARD_B)
    occ.block_rect(BOARD_R - EDGE_KEEPOUT, BOARD_T, BOARD_R, BOARD_B)

    # Antenna rule area. Both modules use U.FL rather than a chip antenna, so
    # there is no copper-free volume to reserve on this board.
    if ANTENNA_RULE_AREA is not None:
        occ.block_rect(*ANTENNA_RULE_AREA)

    # Pads: a pad's own net may use its cells, any other net may not. The margin
    # is measured to the *centreline* of a foreign track, so it has to include
    # that track's own half width, not just the clearance.
    #
    # Halos go down first and pad copper is forced on top afterwards. Adjacent
    # ZIF pads sit 0.5 mm apart and their halos overlap, so stamping alone would
    # mark both pads' own cells contested and make them unroutable.
    # NOTHING LEAVES OR ARRIVES AT A PAD ON THE SLANT - and that is a rule about
    # the track that MEETS the leg, not about every track in the neighbourhood.
    #
    # It used to be one global mask: PAD_ESCAPE stamped 1.0 mm around every pad,
    # in every direction, applying to every net. That sterilises whole corridors.
    # V_PROT ran straight down x = 125.10 with the top layer completely free and
    # could not turn anywhere along it, because the whole stretch was inside some
    # pad's escape zone - so it bought two corners with four vias, and neither
    # crossing had anything over it. Same shape as the eight false vias of step
    # 10, different cause.
    #
    # So it is split in two:
    #   NO_SLANT_CELLS   the pad itself plus a hair - nobody bends ON a pad
    #   NO_SLANT_BY_NET  the escape zone, and only for the pad's OWN net, which
    #                    is the track the rule is actually about
    NO_SLANT_CELLS.clear()
    NO_SLANT_BY_NET.clear()
    for pad in pads:
        c1 = max(0, to_col(pad["left"] - GRID))
        c2 = min(COLS - 1, to_col(pad["right"] + GRID))
        r1 = max(0, to_row(pad["top"] - GRID))
        r2 = min(ROWS - 1, to_row(pad["bottom"] + GRID))
        for col in range(c1, c2 + 1):
            for row in range(r1, r2 + 1):
                NO_SLANT_CELLS.add((col, row))

        if not pad["net"] or pad["net"] == GND_NET:
            continue
        mine = NO_SLANT_BY_NET.setdefault(pad["net"], set())
        c1 = max(0, to_col(pad["left"] - PAD_ESCAPE))
        c2 = min(COLS - 1, to_col(pad["right"] + PAD_ESCAPE))
        r1 = max(0, to_row(pad["top"] - PAD_ESCAPE))
        r2 = min(ROWS - 1, to_row(pad["bottom"] + PAD_ESCAPE))
        for col in range(c1, c2 + 1):
            for row in range(r1, r2 + 1):
                mine.add((col, row))

    NO_VIA_RECTS.clear()
    for pad in pads:
        NO_VIA_RECTS.append((
            pad["left"] - VIA_PAD_MARGIN,
            pad["top"] - VIA_PAD_MARGIN,
            pad["right"] + VIA_PAD_MARGIN,
            pad["bottom"] + VIA_PAD_MARGIN,
        ))

    pad_own_cells = []
    for pad in pads:
        # Whichever is worse: keeping the pad's own copper clearance, or keeping
        # far enough that the two solder mask openings do not merge into one.
        #
        # The mask term applies only to a pad that actually asks for a wider
        # opening than its own copper - a fiducial asks for 0.50 mm. Charging
        # every pad for it grew each halo by 0.05 mm, which sounds harmless and
        # is not: the regulator's SOIC-8 pins sit 0.67 mm apart, their halos met
        # in the gaps, and the switch pin became unreachable inside its own
        # block.
        mask = pad["mask"] + MASK_BRIDGE if pad["mask"] > 0 else 0.0
        margin = max(MAX_CLEARANCE, pad["clearance"], mask) + WIDTH_MAX / 2.0
        owner = pad["net"] or ""
        layers = []
        if pad["front"]:
            layers.append(pcbnew.F_Cu)
        if pad["back"]:
            layers.append(pcbnew.B_Cu)
        if not layers:
            layers = list(LAYERS)
        for layer in layers:
            occ.stamp_rect(
                layer,
                pad["left"] - margin,
                pad["top"] - margin,
                pad["right"] + margin,
                pad["bottom"] + margin,
                owner,
            )
            if owner:
                cells = {
                    (layer, col, row)
                    for col in range(to_col(pad["left"]), to_col(pad["right"]) + 1)
                    for row in range(to_row(pad["top"]), to_row(pad["bottom"]) + 1)
                }
                pad_own_cells.append((layer, cells, owner))

    for layer, cells, owner in pad_own_cells:
        occ.force_cells(layer, cells, owner)
    return occ


# A via is fatter than the track that feeds it, and the occupancy grid is sized
# for tracks. This is the extra ring a via needs on both layers.
VIA_BASE_CELLS = int(round(((VIA_DIAMETER - WIDTH_MAX) / 2.0) / GRID)) + 1

# A stitching via needs more than legal clearance: it needs poured copper to
# actually reach it on both layers. Two vias placed with the routing margin
# alone came out isolated in gaps the pour could not fill.
STITCH_EXTRA_CELLS = VIA_BASE_CELLS + 3

# Pad rectangles, inflated a little. No via may land inside one, not even on its
# own net. The review found 41 vias sitting in SMD pads: the router was dropping
# a via right where a track met a pad whenever it needed to change layer. The
# board does tent its vias, but via-in-pad still wicks solder away from the
# joint during reflow and it is not something to ship by accident.
# The ban covers the pad itself and a whisker beyond, not the pad plus a whole
# via radius. Banning that much cost a connection and a third of the stitching:
# clearance to *foreign* copper is already handled by the occupancy grid, so all
# this rule has to stop is a via centre landing on the pad it is feeding.
NO_VIA_RECTS = []

# Cells where a track may not turn: too close to a pad. Filled by
# build_occupancy, read by the search.
NO_SLANT_CELLS = set()
# net name -> cells where a track OF THAT NET may not bend, because it is inside
# the escape zone of one of its own pads. See build_occupancy.
NO_SLANT_BY_NET = {}
VIA_PAD_MARGIN = 0.05


def inside_a_pad(x, y):
    for left, top, right, bottom in NO_VIA_RECTS:
        if left <= x <= right and top <= y <= bottom:
            return True
    return False


def via_fits(occ, net, col, row, extra=None):
    if inside_a_pad(to_x(col), to_y(row)):
        return False
    VIA_EXTRA_CELLS = VIA_BASE_CELLS if extra is None else extra
    for dcol in range(-VIA_EXTRA_CELLS, VIA_EXTRA_CELLS + 1):
        ncol = col + dcol
        if not 0 <= ncol < COLS:
            return False
        for drow in range(-VIA_EXTRA_CELLS, VIA_EXTRA_CELLS + 1):
            nrow = row + drow
            if not 0 <= nrow < ROWS:
                return False
            for layer in LAYERS:
                owner = occ.get(layer, ncol, nrow)
                if owner == "" or (owner is not None and owner != net):
                    return False
    return True


def cell_free(occ, net, layer, col, row, extra):
    """Is this cell usable by `net`, allowing for a wider clearance class?

    Halos are laid out on the board-wide 0.20 mm. A net in a stricter class has
    to keep further away from everything, so it checks a small ring around each
    cell instead of the cell alone.
    """
    for dcol in range(-extra, extra + 1):
        ncol = col + dcol
        if not 0 <= ncol < COLS:
            return False
        for drow in range(-extra, extra + 1):
            nrow = row + drow
            if not 0 <= nrow < ROWS:
                return False
            owner = occ.get(layer, ncol, nrow)
            if owner == "" or (owner is not None and owner != net):
                return False
    return True


# How many cells the search will look at before it accepts there is no way
# through. A budget is needed at all because a search with no answer does not
# fail, it runs - with the shape rules on, connections that have no legal path
# ran past a two minute limit and were killed.
#
# 3 million, not 400 thousand. At 400 thousand the budget was reporting "no path"
# for connections that have one: D2.1 to Q1.3 finds its route after about a
# million cells, and at the old figure it was being told the placement was at
# fault when the placement was fine. A budget that is too small does not slow
# the board down, it lies about it.
#
# The 45 degree rules are what make this expensive. Forbidding right angles means
# the search cannot turn without committing to a diagonal, so it has to look much
# further ahead before it knows whether a corner works.
SEARCH_BUDGET = 20000000
# 20 million, and it has been raised twice for the same reason both times.
#
# At 400 thousand it called two routable connections impossible. At 3 million it
# did it again: +5V could not reach R2.1 across the 5V BUCK block, all four ways
# of asking were refused, and the net finished in two pieces. At 20 million the
# first way of asking routes in 50.68 mm.
#
# The raise made the block FASTER, not slower - 12m55 to 1m46. A budget that is
# too small does not save time, it spends the whole budget and then buys nothing
# with it, and here it did that four times over on the same question. Paired
# with route_group's refused-pairs memory, an impossible question is now asked
# once and the budget is only ever spent on questions that might have answers.

# WHY THE LAST SEARCH RETURNED NOTHING. Set by astar() on every call, read by
# whoever is reporting the failure.
#
# "No path" and "I gave up" are different answers and they used to look identical
# from outside. That cost real time: two connections were reported unroutable, a
# placement was blamed for them, and both turned out to be inside the budget once
# it was raised. A search that stops early has to say so, in the report, in
# words - not leave the caller to guess which of the two it meant.
LAST_FAILURE = None

# HOW HARD THE SEARCH IS PUSHED TOWARDS THE GOAL.
#
# 1.0 is plain A*: the estimate never exceeds the truth, so the path that comes
# back is the cheapest one there is. That is the right default and it is what
# every net on this board was routed with.
#
# It is also what makes an EMPTY layer expensive. On the ground plane there is
# nothing to route around, so thousands of part-paths cost exactly the same and
# A* has no reason to prefer any of them - it stops being a search and becomes a
# flood, spreading in a circle until the circle reaches the target. Six SPI
# signals asked to run 67 mm across an empty B.Cu took the whole 20 million cell
# budget and five gigabytes of memory, and drew nothing.
#
# Above 1.0 the estimate is allowed to overshoot. Ties break towards the goal,
# the circle collapses into a beam, and the search finishes in a fraction of the
# states. The path can come back a few per cent longer than the true optimum -
# and for a bundle of signals meant to run side by side that is not a cost at
# all, because straighter is what was wanted.
#
# Raise it for a long run over open copper. Leave it at 1.0 for anything routed
# in a crowded block, where the detours are real and worth searching properly.
HEURISTIC_WEIGHT = 1.0

# NEVER TRUE ON A REAL BOARD. It exists only so the rule can be taken away in a
# diagnostic and the question "which rule is stopping this connection" can be
# answered - a rule that cannot be tested in isolation cannot be argued about.
# Nothing in the routing path sets it: a right angle is not a fallback, it is a
# thing this project does not draw.
ALLOW_RIGHT_ANGLE = False


def astar(occ, net, starts, goals, via_cost=None, top_only=False,
          short_cut_ok=None):
    """Grid A* over both layers. starts/goals are sets of (layer, col, row).

    Search states carry a fourth field: how many cells the path has travelled on
    the bottom layer since it dived. It is zero everywhere on top, and it exists
    to forbid surfacing again before MIN_BOTTOM_CELLS - without it the cheapest
    way past a single blocked cell is to via down, step once, and via straight
    back up, which asks for two 0.6 mm vias 0.1 mm apart. That is not a crossing,
    it is one hole.

    top_only forbids the bottom layer outright. The rip-up pass uses it on any
    net whose crossing grew into a haul.

    short_cut_ok is the subset of the goals where a 45 degree run is allowed to
    end shorter than MIN_DIAGONAL. It defaults to all of them, which is right
    when the goal is a pad: a pad has one position, the geometry around it can
    be genuinely tight, and a connection that is made beats a rule about how it
    looks.

    It is NOT right when the goal is the net's own copper. A track can be met
    anywhere along its length, so there is always somewhere to meet it squarely,
    and taking the exemption there buys nothing and leaves a sliver - GW_5V came
    back with a 0.57 mm cut where it joined its own copper. Pass the pad cells
    only and the sliver has nowhere to happen.
    """
    extra = int(round((net_clearance(net) - CLEARANCE) / GRID))
    # Where this net may not bend: on any pad at all, and anywhere inside the
    # escape zone of one of its OWN pads.
    no_slant = NO_SLANT_CELLS | NO_SLANT_BY_NET.get(net, set())
    goal_set = set(goals)
    exempt = goal_set if short_cut_ok is None else set(short_cut_ok)
    if not goal_set:
        return None

    # THE HEURISTIC HAS TO KNOW ABOUT DIAGONALS, or A* pays for them twice.
    #
    # It was the Manhattan distance times the cheapest step. That was right while
    # the search could only move along the four compass directions. With diagonal
    # moves it is wrong in both directions at once, depending on the penalty:
    #
    #   penalty 1.0  a diagonal step costs 14 and removes 2 from the Manhattan
    #                distance, so the true rate is 7 per unit and an estimate of
    #                10 OVERSHOOTS. A* is fast and no longer optimal.
    #   penalty 1.7  a diagonal step costs 24 for the same 2 units - 12 per unit -
    #                so an estimate of 10 UNDERSHOOTS badly, and the search
    #                explores states it will never use. Two connections that took
    #                twenty seconds took over ten minutes.
    #
    # So estimate the real thing: cover the shared part of the offset diagonally
    # and the rest straight, or go all the way round in straight steps, whichever
    # is cheaper. Obstacles and turns can only add to that, so it stays a lower
    # bound - admissible, and tight enough to be worth computing.
    # And it has to be O(1). It used to loop over every goal cell on every pop,
    # and a goal is a whole pad: J1.1 is 4.5 x 2.0 mm, which on a 0.1 mm grid is
    # 900 cells on each of two layers. That is 1,800 iterations of arithmetic to
    # answer one question, on every state the search takes off the heap.
    #
    # A pad is a rectangle, so the distance to the nearest cell of it is the
    # distance to its bounding box - exactly, not approximately. Two subtractions
    # instead of eighteen hundred, and the same number comes out.
    cheapest = min(STEP_COST.values())
    cheapest_diagonal = int(round(cheapest * 1.41421356 * DIAGONAL_PENALTY))
    weight = HEURISTIC_WEIGHT
    goal_cols = [gc for _, gc, _ in goal_set]
    goal_rows = [gr for _, _, gr in goal_set]
    col_lo, col_hi = min(goal_cols), max(goal_cols)
    row_lo, row_hi = min(goal_rows), max(goal_rows)

    def heuristic(state):
        _, col, row, _run, _heading, _diagonal = state
        dcol = col_lo - col if col < col_lo else (col - col_hi if col > col_hi else 0)
        drow = row_lo - row if row < row_lo else (row - row_hi if row > row_hi else 0)
        shared = dcol if dcol < drow else drow
        straight = dcol + drow
        return weight * min(shared * cheapest_diagonal
                            + (straight - 2 * shared) * cheapest,
                            straight * cheapest)

    open_heap = []
    came = {}
    cost = {}
    # A counter, so two states with the same estimated cost are separated by
    # insertion order and never compared with each other. Once the state gained
    # a heading, which is a tuple or None, heapq tried to order None against a
    # tuple and the search died with a TypeError instead of routing.
    tie = 0
    for layer, col, row in starts:
        if top_only and layer == pcbnew.B_Cu:
            continue
        # A start on the bottom layer is a through-hole pad, not the far side of
        # a via, so it begins with the minimum already satisfied and may leave
        # for the top immediately. Heading None means "not going anywhere yet",
        # so the first step is not charged as a turn.
        # A start is a pad, on whichever layer, so it has not just arrived
        # through a via and may leave for the other side immediately.
        state = (layer, col, row, MIN_BOTTOM_CELLS, None, 0)
        cost[state] = 0
        tie += 1
        heapq.heappush(open_heap, (heuristic(state), tie, state))

    global LAST_FAILURE
    LAST_FAILURE = None
    looked_at = 0
    while open_heap:
        _, _order, state = heapq.heappop(open_heap)
        spent = cost[state]
        looked_at += 1
        if looked_at > SEARCH_BUDGET:
            LAST_FAILURE = ("gave up after %d cells - raise SEARCH_BUDGET "
                            "before believing this one" % looked_at)
            return None
        # ARRIVING IS AN ENDING, AND AN ENDING IS NOT A TURN.
        #
        # The minimum cut length is enforced where a 45 degree run CHANGES
        # DIRECTION, which is the only place a run can end - except here. A path
        # that simply stops on its goal in the middle of a diagonal never
        # changes direction, so nothing looked at how long that diagonal was,
        # and GW_5V arrived on a 0.57 mm stub of one. Restricting the arrival
        # exemption did not help, because the exemption was never consulted.
        #
        # So the ending is checked too. A short cut is allowed to land on a PAD,
        # where the geometry can be tight and there is one position to reach; it
        # is not allowed to land on the net's own copper, which can be met
        # anywhere along its length. When it is refused the state is not
        # discarded - the search carries on through it and finds somewhere
        # square to meet.
        came_in_on, cut_so_far = state[4], state[5]
        stub = (came_in_on is not None and came_in_on[0] and came_in_on[1]
                and cut_so_far < MIN_DIAGONAL_STEPS
                and state[:3] not in exempt)
        if state[:3] in goal_set and not stub:
            path = [state[:3]]
            while state in came:
                state = came[state]
                path.append(state[:3])
            path.reverse()
            return path

        layer, col, row, run, heading, diagonal = state
        neighbours = []
        step = STEP_COST[layer]
        on_bottom = layer == pcbnew.B_Cu

        # THE SEARCH CAN MOVE DIAGONALLY. Without this it can only step along
        # the four compass directions, so every path it finds is a Manhattan
        # path and the mitre pass afterwards is only shaving the corners off a
        # staircase that is already there. That is not a tidying problem, it is
        # a movement problem: on the first six connections routed by hand, every
        # one whose pads were not on the same row came out 27 to 42 per cent
        # longer than the straight line between them.
        #
        # A diagonal step costs root two, rounded - 14 against 10 - so the search
        # has no reason to prefer either shape and simply takes the shorter path.
        #
        # Both orthogonal cells beside the diagonal have to be usable too. A
        # diagonal that squeezes between two obstacles touching at a corner is
        # copper passing through a gap that is not there.
        diagonal_step = int(round(step * 1.41421356 * DIAGONAL_PENALTY))
        moves = [((1, 0), step), ((-1, 0), step), ((0, 1), step), ((0, -1), step),
                 ((1, 1), diagonal_step), ((1, -1), diagonal_step),
                 ((-1, 1), diagonal_step), ((-1, -1), diagonal_step)]

        def usable(ncol, nrow):
            if not (0 <= ncol < COLS and 0 <= nrow < ROWS):
                return False
            if not cell_free(occ, net, layer, ncol, nrow, extra):
                return False
            owner = occ.get(layer, ncol, nrow)
            return not (owner == "" or (owner is not None and owner != net))

        for (dcol, drow), move_cost in moves:
            ncol, nrow = col + dcol, row + drow
            if not (0 <= ncol < COLS and 0 <= nrow < ROWS):
                continue
            if dcol and drow:
                if not (usable(col + dcol, row) and usable(col, row + drow)):
                    continue
            # Counted on BOTH layers now, not only the bottom. It is the
            # distance travelled since the last change of layer, and the via
            # rule below reads it, so a via can never immediately undo itself.
            nrun = min(run + 1, MIN_BOTTOM_CELLS)
            step_direction = (dcol, drow)
            slanted = bool(dcol and drow)
            was_slanted = heading is not None and heading[0] and heading[1]

            # A 45 degree run may not end before MIN_DIAGONAL. Arriving at a PAD
            # is exempt - a connection that is made beats a rule about its shape,
            # and a pad has one position to be reached. Arriving at the net's own
            # copper is not exempt: a track can be met anywhere along its length,
            # so the exemption would buy a sliver for nothing. See short_cut_ok.
            arriving = (layer, ncol, nrow) in exempt

            # NOTHING LEAVES OR ARRIVES AT A PAD ON THE SLANT. A track meets a
            # component's leg square on - 0, 90, 180 or 270 - and only turns once
            # it is a millimetre clear of it. A diagonal landing on a pad is
            # awkward to inspect, awkward to rework, and leaves an acute corner
            # between the track and the pad where etchant collects.
            if slanted and ((col, row) in no_slant or (ncol, nrow) in no_slant):
                continue

            if was_slanted and step_direction != heading:
                if diagonal < MIN_DIAGONAL_STEPS and not arriving:
                    continue

            if slanted:
                # Consecutive 45 degree steps, saturating at the minimum. It
                # saturates because the only question ever asked of it is "has
                # this run reached the minimum yet", so counting past that would
                # multiply the search state for an answer nobody reads.
                ndiagonal = min(diagonal + 1, MIN_DIAGONAL_STEPS) \
                    if step_direction == heading else 1
            else:
                ndiagonal = 0

            turn = 0
            if heading is not None and step_direction != heading:
                # NO RIGHT ANGLES. A track that has to turn a corner turns it as
                # two 45 degree bends with a diagonal between them, never as one
                # 90 degree bend. So a change of direction may be one eighth of a
                # circle and no more; anything sharper is not offered to the
                # search at all, and the shape that comes out is the only one it
                # can build: straight, 45, diagonal, 45, straight.
                a = DIRECTIONS.index(heading)
                b = DIRECTIONS.index(step_direction)
                angle = min((a - b) % 8, (b - a) % 8)
                if angle > 1 and not ALLOW_RIGHT_ANGLE:
                    continue
                turn = angle * TURN_COST
            neighbours.append(((layer, ncol, nrow, nrun, step_direction,
                                ndiagonal), move_cost + turn))

        other = pcbnew.B_Cu if layer == pcbnew.F_Cu else pcbnew.F_Cu
        may_via = not (top_only and other == pcbnew.B_Cu)
        if run < MIN_BOTTOM_CELLS:
            # NO VIA MAY UNDO THE ONE BEFORE IT. The floor used to apply on the
            # bottom layer only, which stopped a crossing being one hole - and
            # left the mirror image wide open. Coming UP and going straight back
            # DOWN at the same cell costs two vias and no travel, and through a
            # via the track may set off in any direction without paying for a
            # bend. So it is a corner again, bought with two holes.
            #
            # It cost 8 vias on one SPI signal that never leaves the bottom
            # layer: four corners, two vias each, stacked in four holes. The
            # copper looked right and the via count did not.
            #
            # The rule reads the same in both directions now: after changing
            # layers, travel MIN_BOTTOM_RUN before changing again.
            may_via = False
        if heading is not None and heading[0] and heading[1] \
                and diagonal < MIN_DIAGONAL_STEPS:
            # A VIA ENDS A 45 DEGREE RUN, exactly as a turn does. Through a via
            # the track sets off in any direction it likes, so the diagonal that
            # arrived at it is finished - and if it is shorter than the minimum
            # it is a sliver, whatever comes next. This was the third and last
            # way a run can end: turn, arrive, and change layer. Missing it put a
            # 0.14 mm cut - one grid step - into the 5V buck.
            may_via = False
        if may_via and via_fits(occ, net, col, row):
            # Through a via the track may set off in any direction without that
            # counting as a bend - it is a different piece of copper.
            neighbours.append(((other, col, row, 0, None, 0),
                               VIA_COST if via_cost is None else via_cost))

        for nxt, step in neighbours:
            nlayer, ncol, nrow, _nrun, _nheading, _ndiagonal = nxt
            if nxt[:3] not in goal_set \
                    and not cell_free(occ, net, nlayer, ncol, nrow, extra):
                continue
            owner = occ.get(nlayer, ncol, nrow)
            if owner == "" or (owner is not None and owner != net):
                continue
            new_cost = spent + step
            if new_cost < cost.get(nxt, 1 << 30):
                cost[nxt] = new_cost
                came[nxt] = state
                tie += 1
                heapq.heappush(open_heap, (new_cost + heuristic(nxt), tie, nxt))
    # The heap emptied. Every state reachable under the rules was looked at and
    # none of them was the goal, so this one really has no path - and unlike the
    # budget exit above, that is a fact about the board rather than about how
    # long anyone was willing to wait.
    LAST_FAILURE = "searched %d cells and ran out - there is no legal path" % looked_at
    return None


def path_to_segments(path):
    """Collapse a cell path into runs and via transitions.

    A run is any number of steps in the same direction, and since the search
    gained diagonal moves that includes 45 degree runs. Testing only for a shared
    row or a shared column - which is what this did while the search was
    orthogonal - leaves every diagonal step as its own 0.14 mm segment: one
    connection came back as 61 tracks where it should have been three.

    So the test is the direction itself. Two consecutive steps continue the same
    run when they point the same way, whether that way is along an axis or across
    one.
    """
    segments = []
    vias = []
    run_start = path[0]
    prev = path[0]
    heading = None

    def direction(a, b):
        return ((b[1] > a[1]) - (b[1] < a[1]), (b[2] > a[2]) - (b[2] < a[2]))

    for cell in path[1:]:
        if cell[0] != prev[0]:
            if run_start != prev:
                segments.append((run_start, prev))
            vias.append(prev)
            run_start = cell
            prev = cell
            heading = None
            continue
        step = direction(prev, cell)
        if heading is None:
            heading = step
        elif step != heading:
            segments.append((run_start, prev))
            run_start = prev
            heading = step
        prev = cell
    if run_start != prev:
        segments.append((run_start, prev))
    return segments, vias


# --- 45 degree corners ------------------------------------------------------
# The most a corner is cut back, in mm. Small on purpose: the point is to
# replace the right angle, not to reshape the route. A corner whose legs are too
# short to give up this much is trimmed by less, and one that cannot give up a
# whole grid cell is left square.
MITRE = 0.4


def _step(a, b):
    """Unit direction from cell a to cell b, as (dcol, drow)."""
    _, c1, r1 = a
    _, c2, r2 = b
    return ((c2 > c1) - (c2 < c1), (r2 > r1) - (r2 < r1))


def _span(a, b):
    _, c1, r1 = a
    _, c2, r2 = b
    return max(abs(c2 - c1), abs(r2 - r1))


def _diagonal_clear(occ, layer, start, end, net):
    """True when every cell the diagonal crosses is free or already ours.

    The triangle a mitre cuts lies inside the elbow, which is inside the halo
    the two legs already claimed, so this is nearly always true - but it is
    checked rather than assumed, because 'nearly always' is how a board grows a
    short.
    """
    c1, r1 = start
    c2, r2 = end
    steps = max(abs(c2 - c1), abs(r2 - r1))
    if steps == 0:
        return False
    dc = (c2 - c1) // steps
    dr = (r2 - r1) // steps
    for i in range(steps + 1):
        col, row = c1 + dc * i, r1 + dr * i
        if not (0 <= col < COLS and 0 <= row < ROWS):
            return False
        owner = occ.get(layer, col, row)
        if owner not in (None, net):
            return False
    return True


def mitre_corners(segments, occ, net):
    """Replace each right-angle corner with two 45 degree bends.

    Walks the chain once. Each corner is trimmed on both legs by the same
    amount - at most MITRE, never more than half of either leg, so two corners
    on one run cannot eat into each other - and the gap is bridged by a
    diagonal. Where the diagonal will not fit, the corner is left square.
    """
    limit = max(1, int(round(MITRE / GRID)))
    segs = list(segments)
    out = []
    index = 0
    while index < len(segs):
        first = segs[index]
        if index + 1 >= len(segs):
            out.append(first)
            break
        second = segs[index + 1]
        (layer, c1, r1), corner = first
        (next_layer, nc1, nr1), (_, c2, r2) = second

        turning = (layer == next_layer and corner == (next_layer, nc1, nr1))
        before = _step(first[0], first[1])
        after = _step(second[0], second[1])
        square = before[0] * after[0] + before[1] * after[1] == 0 and before != after

        cut = min(limit, _span(*first) // 2, _span(*second) // 2) if turning and square else 0
        if cut < 1:
            out.append(first)
            index += 1
            continue

        start = (corner[1] - before[0] * cut, corner[2] - before[1] * cut)
        end = (corner[1] + after[0] * cut, corner[2] + after[1] * cut)
        if not _diagonal_clear(occ, layer, start, end, net):
            out.append(first)
            index += 1
            continue

        out.append(((layer, c1, r1), (layer,) + start))
        out.append(((layer,) + start, (layer,) + end))
        segs[index + 1] = ((next_layer,) + end, (next_layer, c2, r2))
        index += 1
    return out


def emit(board, net_code, net_name, segments, vias, occ):
    """Lay the copper, and return the cells it actually covers.

    The return value is the point. route_net used to grow its connected set from
    the path the search returned, which is the path BEFORE mitring - and
    mitre_corners replaces each right-angle corner with a diagonal that skips the
    corner cell. Up to two cells per corner were therefore in the connected set
    with no copper under them, and because A* gives every start a cost of zero
    and never checks a start for copper, the outermost of those ghosts was the
    cheapest place for the net's next branch to begin. That branch was laid
    starting in mid-air.

    It is not a hypothesis. On the routed board 24 tracks had a dangling end and
    seven of them sat 0.2828 mm from their own net's nearest copper, which is
    MITRE / sqrt(2) exactly - the corner the mitre cut off. It is also why
    pruning could never converge: deleting a ghost-started branch leaves the next
    track hanging, and the whole branch unravels back to its pad.
    """
    laid = set()
    width = net_width(net_name)
    clearance = net_clearance(net_name)
    # Same reasoning as the pad margin: reserve our own half width, the required
    # clearance, and the half width of the widest track that could come next.
    margin = MAX_CLEARANCE + width / 2.0 + WIDTH_MAX / 2.0
    for (layer, c1, r1), (_, c2, r2) in segments:
        track = pcbnew.PCB_TRACK(board)
        track.SetStart(point(to_x(c1), to_y(r1)))
        track.SetEnd(point(to_x(c2), to_y(r2)))
        track.SetWidth(mm(width))
        track.SetLayer(layer)
        track.SetNetCode(net_code)
        board.Add(track)
        x1, x2 = sorted((to_x(c1), to_x(c2)))
        y1, y2 = sorted((to_y(r1), to_y(r2)))
        occ.claim_rect(layer, x1 - margin, y1 - margin, x2 + margin, y2 + margin, net_name)
        run = set()
        if r1 == r2:
            for col in range(min(c1, c2), max(c1, c2) + 1):
                run.add((layer, col, r1))
        elif c1 == c2:
            for row in range(min(r1, r2), max(r1, r2) + 1):
                run.add((layer, c1, row))
        else:
            # A mitred corner's diagonal, one column per row.
            steps = max(abs(c2 - c1), abs(r2 - r1))
            dcol = (c2 - c1) // steps
            drow = (r2 - r1) // steps
            for i in range(steps + 1):
                run.add((layer, c1 + dcol * i, r1 + drow * i))
        occ.force_cells(layer, run, net_name)
        laid |= run

    for _, col, row in vias:
        SIGNAL_VIAS.append((to_x(col), to_y(row)))
        via = pcbnew.PCB_VIA(board)
        via.SetPosition(point(to_x(col), to_y(row)))
        via.SetWidth(mm(VIA_DIAMETER))
        via.SetDrill(mm(VIA_DRILL))
        via.SetNetCode(net_code)
        via.SetViaType(pcbnew.VIATYPE_THROUGH)
        via.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
        board.Add(via)
        vmargin = MAX_CLEARANCE + VIA_DIAMETER / 2.0 + WIDTH_MAX / 2.0
        radius = int(round((VIA_DIAMETER / 2.0) / GRID))
        for layer in LAYERS:
            occ.claim_rect(
                layer,
                to_x(col) - vmargin,
                to_y(row) - vmargin,
                to_x(col) + vmargin,
                to_y(row) + vmargin,
                net_name,
            )
            barrel = {
                (layer, col + dc, row + dr)
                for dc in range(-radius, radius + 1)
                for dr in range(-radius, radius + 1)
            }
            occ.force_cells(layer, barrel, net_name)
            laid |= barrel

    return laid


# Cells added to a pad's reachable set by the connector escape pass.
PAD_EXTRA_CELLS = {}

# The ZIF's 24 pads sit at 0.5 mm pitch on one column. Two things follow.
#
# A track can only leave a pad along that pad's own row, so routing the nets one
# at a time lets whichever net goes first lay copper across its neighbours' only
# exit. And nothing can change layers in that band: a 0.60 mm via needs about
# 0.675 mm of clear space around its centre, well over the pitch.
#
# So the escape is built explicitly, before any net is routed. Each pad gets a
# straight run west under the connector body, then a single dog-leg out to a
# breakout column on a much coarser pitch, where vias fit and the general router
# can take over. The dog-legs are laid outermost-first at receding turn columns,
# which is what keeps them from crossing each other.
#
# A dog-leg fan-out to a coarse pitch was tried and abandoned. Spreading 19
# tracks from 0.5 mm to a via-friendly 1.4 mm needs 26 mm of vertical run, and
# the board only has 27 mm in total, so the fan lands back on top of the pad
# rows it came from and shorts against them. The parts that these pins feed are
# already placed right at the connector, so the escape only has to clear the
# connector body: each pad gets a straight westward run and the general router
# picks it up from there.
ESCAPE_CONNECTOR = None   # see the note above; wrong shape for a USB-C
ESCAPE_TO_X = 137.5

# Per-net lane extensions, laid at the same time as the straight lanes.
#
# A lane that stops inside the band can be trapped there. VGL's exit at
# (137.5, 105.25) has VSL's lane 0.5 mm north, VCOM's 0.5 mm south, and once VGH
# routes it puts a wall down x = 136.95 across the only way west. A via cannot
# rescue it either: a 0.60 mm via needs 0.525 mm to a neighbouring lane and the
# pitch gives 0.5 mm, so no connector net can ever change layers inside the
# band.
#
# Laying VGL's dog-leg up front claims the space before any net is routed, which
# is the whole reason the lanes are pre-laid in the first place.
# VSL, one pin north of VGL, is trapped the same way and heads for the same
# corner, so it gets its own column 0.5 mm west. Both stay east of the capacitor
# pads, whose right edge is x = 136.225.
ESCAPE_PATHS = {
    "VGL": [(137.20, 105.25), (137.20, 108.00)],
    "VSL": [(136.70, 104.75), (136.70, 108.00)],
}


def add_track(board, net_code, net_name, occ, layer, x1, y1, x2, y2):
    width = net_width(net_name)
    margin = MAX_CLEARANCE + width / 2.0 + WIDTH_MAX / 2.0
    track = pcbnew.PCB_TRACK(board)
    track.SetStart(point(x1, y1))
    track.SetEnd(point(x2, y2))
    track.SetWidth(mm(width))
    track.SetLayer(layer)
    track.SetNetCode(net_code)
    board.Add(track)
    lo_x, hi_x = sorted((x1, x2))
    lo_y, hi_y = sorted((y1, y2))
    occ.claim_rect(layer, lo_x - margin, lo_y - margin, hi_x + margin, hi_y + margin, net_name)
    cells = set()
    if abs(y1 - y2) < 1e-9:
        row = to_row(y1)
        for col in range(to_col(lo_x), to_col(hi_x) + 1):
            cells.add((layer, col, row))
    else:
        col = to_col(x1)
        for row in range(to_row(lo_y), to_row(hi_y) + 1):
            cells.add((layer, col, row))
    occ.force_cells(layer, cells, net_name)
    return cells


def escape_connector(board, occ, pads):
    """Lay a straight westward exit lane from every ZIF pad, before any routing.

    These lanes are not an optimisation, they are load-bearing. Adjacent ZIF
    pads are 0.5 mm apart and each one's halo reaches 0.475 mm, so on the grid
    every pad's own exit row is marked contested and no route can leave any pin.
    Laying the lanes directly, outside the grid search, is what opens the
    connector up at all.
    """
    laid = 0
    for pad in pads:
        ref = pad["ref"]
        if not ref.startswith(f"{ESCAPE_CONNECTOR}."):
            continue
        net = pad["net"]
        if not net or net.startswith("unconnected-") or net == GND_NET:
            continue
        net_code = pad["pad"].GetNetCode()
        waypoints = [(pad["x"], pad["y"])] + ESCAPE_PATHS.get(
            net, [(ESCAPE_TO_X, pad["y"])]
        )
        cells = set()
        for start, end in zip(waypoints, waypoints[1:]):
            cells = add_track(board, net_code, net, occ, pcbnew.F_Cu, *start, *end)
        # Only the far tip of the lane is offered to the router. Offering the
        # whole lane let routes join part-way along and leave the rest of it
        # hanging as an unused stub, which DRC reports as a dangling track.
        end_x, end_y = waypoints[-1]
        end_col, end_row = to_col(end_x), to_row(end_y)
        PAD_EXTRA_CELLS[ref] = {
            (layer, col, row)
            for layer, col, row in cells
            if abs(col - end_col) <= 3 and abs(row - end_row) <= 3
        } or cells
        laid += 1
    print(f"connector escape lanes laid: {laid} ({len(ESCAPE_PATHS)} with a dog-leg)")


def connector_order(by_net, pads):
    """Route connector nets first, in pin order, outermost pin inward.

    Pre-laying all 19 exit lanes and then routing was a dead end. Nineteen
    parallel lanes at 0.5 mm pitch *are* the corridor west of the connector:
    nothing else fits between them, and a track cannot terminate at a 0603 pad
    on its own row without blocking both neighbouring rows, so nine nets could
    never reach their parts.

    Vias are the only way out of the band, and a via needs about 0.675 mm of
    clear space - more than the pitch. The way that works is a staircase: route
    one pin at a time from the outside in, and each net leaves the band by
    stepping into the row its already-routed neighbour has vacated, where the
    next live lane is a full 1.0 mm away. That only emerges if the lanes are not
    laid in advance and the pins are taken in order, so that is what this does.
    """
    pin_y = {}
    for pad in pads:
        if not pad["ref"].startswith(f"{ESCAPE_CONNECTOR}."):
            continue
        net = pad["net"]
        if net in by_net:
            pin_y.setdefault(net, pad["y"])

    # Strictly sequential, and from the high-numbered pins back. Sequential is
    # what makes the staircase work: when a net is routed its neighbour on one
    # side has already left the band, so it can step into the vacated row and
    # drop a via there with a full 1.0 mm to the next live lane. Taking the
    # outermost pins first instead left seventeen pads unreachable, because the
    # early nets grabbed wide paths and boxed in everything behind them.
    #
    # Ascending, from pin 1 down. Reversing it was tried: it frees VGL but costs
    # five other pads, because the capacitors at the far end lose their turn at
    # the open board. VGL gets its exit from `ESCAPE_PATHS` instead.
    return sorted(pin_y, key=lambda n: pin_y[n])


def connector_first_pads(net_pads, pads_by_ref):
    """Put the connector pad first so its escape is routed before anything else."""
    for index, pad in enumerate(net_pads):
        if pad["ref"].startswith(f"{ESCAPE_CONNECTOR}."):
            if index:
                net_pads[0], net_pads[index] = net_pads[index], net_pads[0]
            return


def pad_cells(pad):
    """Cells a route may start from or terminate on for this pad.

    A connector pad is represented by its escape lane, not by the pad itself:
    routing to the pad directly would leave the far end of the lane dangling.
    """
    lane = PAD_EXTRA_CELLS.get(pad["ref"])
    if lane:
        return set(lane)
    cells = set()
    layers = []
    if pad["front"]:
        layers.append(pcbnew.F_Cu)
    if pad["back"]:
        layers.append(pcbnew.B_Cu)
    if not layers:
        layers = list(LAYERS)
    col, row = to_col(pad["x"]), to_row(pad["y"])
    for layer in layers:
        for dcol in range(-1, 2):
            for drow in range(-1, 2):
                ncol, nrow = col + dcol, row + drow
                if 0 <= ncol < COLS and 0 <= nrow < ROWS:
                    cells.add((layer, ncol, nrow))
    return cells


def route_net(board, occ, net_name, pads, seed=None):
    """Connect every pad of one net, growing a connected set pad by pad.

    `seed` carries in the cells this net already occupies from an earlier pass,
    so pass two continues the tree pass one started rather than beginning again.
    Returns the connected set so the caller can hand it back next time.
    """
    net_code = pads[0]["pad"].GetNetCode()
    connected = set(seed) if seed else set()
    if connected:
        remaining = sorted(pads, key=lambda p: (p["x"], p["y"]))
    else:
        # The first pad seeds the tree, and which one that is changes the whole
        # shape of the net. Keeping the board's own order here is not arbitrary:
        # sorting the seed by position instead cost SW_NODE its connection to the
        # regulator's switch pin, because the tree grew in from the far side and
        # closed the pin in before reaching it.
        connected = set(pad_cells(pads[0]))
        remaining = sorted(pads[1:], key=lambda p: (p["x"], p["y"]))
    remaining = [p for p in remaining if not (set(pad_cells(p)) & connected)]
    if not remaining:
        return True, 0, connected
    failures = 0

    while remaining:
        # take the pad nearest to anything already connected
        best_idx, best_dist = 0, None
        for idx, cand in enumerate(remaining):
            col, row = to_col(cand["x"]), to_row(cand["y"])
            dist = min(abs(col - c) + abs(row - r) for _, c, r in connected)
            if best_dist is None or dist < best_dist:
                best_idx, best_dist = idx, dist
        target = remaining.pop(best_idx)

        goals = pad_cells(target)
        # The bottom layer is ground, so the first attempt is not allowed to
        # touch it. Only a connection that genuinely cannot be made on the top
        # layer earns a crossing, which is the rule stated exactly: everything on
        # the bottom is there because there was no way round on top.
        path = astar(occ, net_name, connected, goals, top_only=True)
        if path is None:
            path = astar(occ, net_name, connected, goals)
        if path is None:
            # Last resort, with free layer changes. The via penalty exists to
            # keep ordinary routes tidy, not to block the last few connections.
            path = astar(occ, net_name, connected, goals, via_cost=0)
        if path is None:
            print(f"    FAILED to reach {target['ref']}")
            failures += 1
            connected |= goals
            continue
        segments, vias = path_to_segments(path)
        # No mitre pass. The search draws its own diagonals now, and mitring
        # turns each remaining right angle into a 0.57 mm diagonal - which is
        # exactly the shivering this work set out to remove, and breaks the rule
        # that a diagonal is between 5 and 15 mm. A corner the search chose to
        # leave square is a corner that had no room for anything else.
        # From the copper, not from the path: see emit's docstring.
        connected |= emit(board, net_code, net_name, segments, vias, occ)
        # The pads themselves stay in the set whether or not a track reached
        # them, and so does a target that could not be reached at all. Dropping
        # the unreachable ones was measured: it took the board from 2 unreachable
        # pads to 8, because V_PROT shattered from two islands into seven.
        connected |= goals

    return failures == 0, failures, connected


# Hand routes, applied after the search.
#
# The grid router leaves VGL in two islands: J1 pin 23's escape lane, and the
# C11 / C12 / C14 / TP7 / D1 cluster. Going straight south out of the lane end
# is blocked by pin 24's lane halo, which reaches x 137.075, and the search
# never finds its way around a one-cell gap. Stepping 0.5 mm west first clears
# it, and the column at x = 137.0 runs all the way down: it is east of every
# capacitor in that block (their courtyards stop at x 136.525) and west of J1
# and TP2.
# Empty on purpose. A hand-drawn CC1 escape was tried and removed: add_track
# lays copper without consulting the occupancy grid, so a waypoint list that
# looks right on paper ran straight through F1's pad and R1's ground pad and
# shorted three nets. Anything added here has to be checked against the board,
# not reasoned about from coordinates.
MANUAL_ROUTES = []


def apply_manual_routes(board, occ):
    laid = 0
    for net_name, layer, waypoints in MANUAL_ROUTES:
        net = board.FindNet(net_name)
        if net is None:
            print(f"  manual route skipped, no net {net_name}")
            continue
        for start, end in zip(waypoints, waypoints[1:]):
            add_track(board, net.GetNetCode(), net_name, occ, layer, *start, *end)
            laid += 1
    print(f"manual route segments laid: {laid}")


MIN_VIA_SPACING = 1.0   # centre to centre; the hole-to-hole rule is 0.25 mm
# How far the flood will follow a fragment looking for somewhere to put the
# tie via. 8 mm is past the width of any fragment this board produces, and a
# pad whose own pour has no room for a via within 8 mm of it is a pad the
# layout has boxed in - reported by name rather than quietly left ungrounded.
TIE_SEARCH_CELLS = 80

# Plane ties go in as 2 x 2 clusters at chosen anchors, not as a lattice.
# Grouping them keeps the board readable: four vias together read as a
# deliberate tie point, where the same number scattered reads as noise.
# A lattice, not hand-picked clusters. Revision A named eight anchor points by
# eye - "above the gateway socket", "under the receptacle" - which were positions
# on a 70 x 45 mm board that no longer exists. On the new board they landed
# nowhere useful and the pours came back with thirteen pieces that DRC could not
# see a connection between.
#
# 7 mm is the pitch. At 2.4 GHz a wavelength in FR4 is about 60 mm, so this is
# roughly a tenth of one - close enough that no piece of pour is left floating
# and no return current has far to look for a way between the layers. Points
# that do not fit are simply skipped, so the lattice thins out under the parts
# and fills in over open copper, which is where it is wanted anyway.
STITCH_PITCH = 7.0

# Every via the router places, in order. A signal that changes layer moves its
# return current from one plane to the other, and it can only follow if there is
# a ground via nearby - otherwise the return detours around the whole board and
# the pair becomes a loop antenna. The design review flagged this on the SPI
# clock, the noisiest net here, so the stitching pass offers candidates around
# each of these first.
SIGNAL_VIAS = []
RETURN_VIA_RADIUS = 0.95   # well inside the 1.8 mm the EMC rule asks for


def add_stitching_vias(board, occ, pads=None):
    """Tie the two ground pours together, and tie every ground pad to them.

    Three passes, in this order, because an earlier via wins the space:

      1. one beside each signal via, so a signal that changes layer has a way
         for its return current to follow;
      2. one for each ground pad, found by flooding outward from the pad
         through copper the pour can actually occupy;
      3. a lattice over the rest of the board.
    """
    gnd = board.FindNet(GND_NET)
    counts = {"return": 0, "pad": 0, "lattice": 0}
    taken = []

    def free_of_neighbours(x, y):
        return not any(abs(x - px) < MIN_VIA_SPACING
                       and abs(y - py) < MIN_VIA_SPACING for px, py in taken)

    def place(x, y, kind):
        col, row = to_col(x), to_row(y)
        if not (0 <= col < COLS and 0 <= row < ROWS):
            return False
        # The same full-radius test the router uses. Checking the single centre
        # cell instead put a stitching via 0.05 mm from a signal track.
        if not via_fits(occ, GND_NET, col, row, extra=STITCH_EXTRA_CELLS):
            return False
        if not free_of_neighbours(x, y):
            return False
        taken.append((x, y))
        counts[kind] += 1
        via = pcbnew.PCB_VIA(board)
        via.SetPosition(point(x, y))
        via.SetWidth(mm(VIA_DIAMETER))
        via.SetDrill(mm(VIA_DRILL))
        via.SetNetCode(gnd.GetNetCode())
        via.SetViaType(pcbnew.VIATYPE_THROUGH)
        via.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
        board.Add(via)
        return True

    # 1. Return vias. A signal that changes layer moves its return current from
    #    one plane to the other, and it can only follow if there is a ground via
    #    nearby - otherwise the return detours around the whole board and the
    #    pair becomes a loop antenna. One each is enough; a ring of eight
    #    candidates per via was where most of the old clutter came from.
    for via_x, via_y in SIGNAL_VIAS:
        for radius in (RETURN_VIA_RADIUS, 1.2, 1.5):
            diagonal = round(radius * 0.72, 2)
            done = False
            for dx, dy in (
                (radius, 0.0), (-radius, 0.0), (0.0, radius), (0.0, -radius),
                (diagonal, diagonal), (-diagonal, -diagonal),
                (diagonal, -diagonal), (-diagonal, diagonal),
            ):
                if place(round(via_x + dx, 2), round(via_y + dy, 2), "return"):
                    done = True
                    break
            if done:
                break

    # 2. One via for every ground pad, FOUND BY FLOODING, not by guessing.
    #
    #    This is correctness, not tidiness. The plane is on the bottom layer and
    #    every ground pad is on the top, so a pad reaches the plane only through
    #    whatever piece of top pour it happens to sit in - and the tracks above
    #    cut that pour into pieces. A fragment with pads in it and no via is a
    #    set of ground pads wired to each other and to nothing else.
    #
    #    Offering candidates on rings around the pad is not enough, and the board
    #    proved it twice: rings alone left seven such fragments, and rings that
    #    additionally had to be reachable in a straight line left three - among
    #    them one holding the 3.3 V regulator's ground pin and another holding
    #    both of the buck's output capacitors. Nothing on any ring was inside the
    #    same piece of copper as the pad.
    #
    #    So the search follows the copper instead. Breadth-first from the pad
    #    through cells the pour can occupy - free, or already ground - and the
    #    first cell that will take a via gets one. By construction it is in the
    #    pad's own fragment, and by breadth-first it is the closest one there is.
    unreachable = []
    for pad in (pads or []):
        if pad["net"] != GND_NET:
            continue
        # The comfortable margin first, then the merely legal one. The extra
        # 0.3 mm STITCH_EXTRA_CELLS asks for is a courtesy to whoever reworks the
        # board, not a rule - and a ground pad with no tie at all is worse than a
        # tie that sits at the clearance the fabricator actually holds. C18's
        # ground fragment is 1.7 mm across, which is room for a via and not room
        # for a via plus a courtesy.
        spot = (flood_for_via(occ, pad, free_of_neighbours, STITCH_EXTRA_CELLS)
                or flood_for_via(occ, pad, free_of_neighbours, VIA_BASE_CELLS))
        if spot is None:
            unreachable.append(pad["ref"])
        else:
            place(spot[0], spot[1], "pad")

    # 3. Plane ties, on a lattice across the rest of the board. A pour cut into
    #    pieces by the tracks above it is not a plane, and on two layers there is
    #    only the one to lose.
    columns = int((BOARD_R - BOARD_L) / STITCH_PITCH)
    rows = int((BOARD_B - BOARD_T) / STITCH_PITCH)
    for i in range(columns + 1):
        for j in range(rows + 1):
            place(round(BOARD_L + STITCH_PITCH * (i + 0.5), 2),
                  round(BOARD_T + STITCH_PITCH * (j + 0.5), 2), "lattice")

    placed = sum(counts.values())
    print(f"stitching vias: {placed} placed - {counts['return']} beside signal "
          f"vias, {counts['pad']} beside ground pads, {counts['lattice']} on the "
          f"lattice")
    if unreachable:
        print(f"  NO PLANE TIE FOUND for {len(unreachable)} ground pad(s): "
              f"{', '.join(unreachable)}")
    return unreachable


def flood_for_via(occ, pad, free_of_neighbours, extra):
    """Nearest cell to this pad that is in its own pour and will take a via.

    Breadth-first over the top layer through cells the pour can occupy: free, or
    already this net's. A cell owned by another net is a halo or its copper, and
    the pour stops there - which is exactly the boundary of the fragment the pad
    is sitting in, so the search stops there too.
    """
    start = (to_col(pad["x"]), to_row(pad["y"]))
    seen = {start}
    queue = [(start, 0)]
    head = 0
    while head < len(queue):
        (col, row), depth = queue[head]
        head += 1
        if depth > TIE_SEARCH_CELLS:
            continue
        if depth and via_fits(occ, GND_NET, col, row, extra=extra):
            x, y = round(to_x(col), 2), round(to_y(row), 2)
            if free_of_neighbours(x, y):
                return x, y
        for dcol, drow in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nxt = (col + dcol, row + drow)
            if nxt in seen:
                continue
            if not (0 <= nxt[0] < COLS and 0 <= nxt[1] < ROWS):
                continue
            owner = occ.get(pcbnew.F_Cu, nxt[0], nxt[1])
            if owner is not None and owner != GND_NET:
                continue
            seen.add(nxt)
            queue.append((nxt, depth + 1))
    return None


def prune_dangling(board):
    """Delete every track with an end that connects to nothing.

    WHY THIS IS NOT A GEOMETRIC TEST ANY MORE
    It was, and it kept eating real copper. Three attempts on the table display
    went 56 tracks deleted and 10 nets broken, then 9 unconnected with 4 dangling
    vias, then 109 items deleted and 10 unconnected, against a baseline of 4.
    The test looked reasonable - an end is anchored if another track of the same
    net passes through it - and its tolerance was written as

        if abs(cross) > 1000:        # 1 um in KiCad's nm units

    which is not 1 um of anything. `cross` is twice the area of the triangle, so
    it scales with the length of the track being tested against: dividing through,
    the tolerance it actually allows is 1000 / length. On a 10 mm track that is
    one ten-thousandth of a nanometre. The test demanded exact collinearity, and
    every join that missed by a rounding step read as dangling.

    So the geometry is gone. KiCad already knows which ends connect to nothing -
    it is the same engine that puts "dangling track" in the DRC report - and
    TestTrackEndpointDangling asks it directly. What is left here is the policy:
    which items to offer it, how to iterate, and how to prove afterwards that
    nothing was lost.

    Nets that a zone fills are skipped. A pour connects to a track by covering
    it, not by meeting it end to end, and the pours are not filled until
    verify.sh runs - so at this point in the pipeline a perfectly good ground
    track has nothing to show for itself.
    """
    # GND is skipped by name, not only by looking for a pour. At this point in
    # the pipeline zones.py --strip has emptied the board and zones.py has not
    # run yet, so GetAreaCount() is zero and every ground stitching via - which
    # by design touches no track at all - would be offered to the test.
    poured = {GND_NET}
    poured |= {board.GetArea(i).GetNetname() for i in range(board.GetAreaCount())}
    poured.discard("")

    connectivity = board.GetConnectivity()
    connectivity.RecalculateRatsnest()
    before = connectivity.GetUnconnectedCount(False)

    def loose(items):
        return [item for item in items
                if item.GetNetname() not in poured
                and connectivity.TestTrackEndpointDangling(item, False)]

    # board.Remove() followed by RecalculateRatsnest() poisons the swig layer,
    # progressively: two rounds are fine and the third raises "SwigPyObject is
    # not iterable" out of board.GetTracks() itself, which loses the whole
    # routing run. Two rounds is therefore the budget, and it is enough - the
    # cascade this pass used to chase came from the router starting branches on
    # mitre ghosts, and emit() no longer lets it. If anything is left after two
    # rounds, that is a router bug and the run says so rather than trimming
    # copper until the symptom goes away.
    removed, rounds = 0, 0
    while rounds < 2:
        rounds += 1
        tracks = [t for t in board.GetTracks() if t.GetClass() == "PCB_TRACK"]
        doomed = loose(tracks)

        # Vias only once the tracks have settled. A via is dangling when nothing
        # is left meeting it, which is not knowable until this round's tracks are
        # actually gone - and testing both in one pass is how the earlier version
        # ended up asking whether a via was held by a track it had already
        # condemned.
        if not doomed:
            doomed = loose([t for t in board.GetTracks()
                            if t.GetClass() == "PCB_VIA"])
        if not doomed:
            break

        for item in doomed:
            board.Remove(item)
        removed += len(doomed)
        connectivity.RecalculateRatsnest()

    after = connectivity.GetUnconnectedCount(False)
    left = len(loose([t for t in board.GetTracks()
                      if t.GetClass() == "PCB_TRACK"]))
    print(f"dangling stubs removed: {removed} in {rounds} rounds, "
          f"{left} left, unconnected {before} -> {after}")
    if after > before:
        raise RuntimeError(
            "pruning broke %d connection(s) - board not saved. Removing a track "
            "whose end connects to nothing cannot disconnect anything, so this "
            "means the dangling test and the ratsnest disagree."
            % (after - before))
    if left:
        print(f"  {left} dangling ends survived the budget - that is the router "
              f"laying copper that starts nowhere, not copper to be trimmed")
    return removed


def report_layers(board):
    """Prove the ground-plane rule held, in numbers.

    Cost shaping makes long bottom-layer runs expensive, not impossible, so this
    measures what the router actually did.

    IT MEASURES EXCURSIONS, NOT SEGMENTS. A crossing arrives as several tracks,
    because mitring cuts each corner into three pieces, and a per-segment check
    reports the pieces rather than the slot. On the table display the longest
    bottom segment is 18.95 mm and the longest contiguous excursion is 30.50: the
    slot in the plane is the excursion, and half the violations were invisible.
    So segments of the same net that share an endpoint are joined first, and both
    numbers are printed - if the two ever diverge sharply again, it is visible.
    """
    length = {pcbnew.F_Cu: 0.0, pcbnew.B_Cu: 0.0}
    vias, longest_segment = 0, 0.0
    parent, run_of, ends = {}, {}, {}

    def find(key):
        while parent[key] != key:
            parent[key] = parent[parent[key]]
            key = parent[key]
        return key

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra
            run_of[ra] += run_of[rb]

    for track in board.GetTracks():
        if track.GetClass() == "PCB_VIA":
            vias += 1
            continue
        layer = track.GetLayer()
        run = pcbnew.ToMM(track.GetLength())
        length[layer] = length.get(layer, 0.0) + run
        if layer != pcbnew.B_Cu:
            continue
        longest_segment = max(longest_segment, run)
        key = track.m_Uuid.AsString()
        parent[key], run_of[key] = key, run
        for point in (track.GetStart(), track.GetEnd()):
            at = (track.GetNetCode(), point.x, point.y)
            if at in ends:
                union(ends[at], key)
            else:
                ends[at] = key

    excursions = {}
    for key in parent:
        excursions.setdefault(find(key), 0.0)
    for root in excursions:
        excursions[root] = run_of[root]

    longest = max(excursions.values()) if excursions else 0.0
    hauls = ["%.2f mm" % run for run in sorted(excursions.values(), reverse=True)
             if run > MAX_BOTTOM_RUN]

    total = length[pcbnew.F_Cu] + length[pcbnew.B_Cu]
    share = 100.0 * length[pcbnew.B_Cu] / total if total else 0.0
    print("\ncopper     %.0f mm top, %.0f mm bottom (%.1f%%), %d vias"
          % (length[pcbnew.F_Cu], length[pcbnew.B_Cu], share, vias))
    print("crossings  %d, longest %.2f mm (longest single segment %.2f), "
          "limit %.1f" % (len(excursions), longest, longest_segment,
                          MAX_BOTTOM_RUN))
    for line in hauls:
        print("  BOTTOM HAUL: " + line)
    return hauls


def block_of_footprint(board):
    """Reference -> block name, taken from the groups the placement script made.

    The blocks are already on the board as real KiCad groups, so the router does
    not need its own copy of the layout and cannot disagree with it.
    """
    of_ref = {}
    for group in board.Groups():
        name = group.GetName()
        for item in group.GetItems():
            if item.GetClass() != "FOOTPRINT":
                continue
            of_ref[item.GetReference()] = name
    return of_ref


def by_pass(by_net, of_ref):
    """Work out what pass one routes, block by block.

    Pass one is every connection that lives inside one block. That is not the
    same as every net that lives inside one block: V_PROT reaches from the DC
    input across to the regulator, but two of its pads - the FET's drain and the
    TVS - are neighbours inside the DC block, and that link is as internal as any
    other. Splitting by net alone left it to pass two, where V_IN had already
    crossed the block on its way to a test point and closed the only approach to
    the TVS. So the split is by pad, and a net can appear in pass one for the
    pads it has in a block and again in pass two for the rest.

    The order matters. A router that takes nets in one flat list sends an
    inter-block net straight through the middle of a block, and that block's own
    short connections then have to detour around a track that had no business
    being there. Doing it this way puts the detours on the long nets, which are
    long anyway.
    """
    order = {name: i for i, name in enumerate(PRIORITY)}

    def ranked(names):
        return sorted(names, key=lambda n: (order.get(n, len(PRIORITY)), n))

    inside = {}
    for net, pads in by_net.items():
        here = {}
        for pad in pads:
            block = of_ref.get(pad["ref"].rsplit(".", 1)[0])
            if block is not None:
                here.setdefault(block, []).append(pad)
        for block, members in here.items():
            if len(members) > 1:
                inside.setdefault(block, {})[net] = members

    # Blocks in the order the placement script declares them, so the routing log
    # and the board read top to bottom the same way.
    block_order = [name for name, *_ in place_board.BLOCKS if name in inside]
    block_order += sorted(n for n in inside if n not in block_order)
    return ([(name, [(net, inside[name][net]) for net in ranked(inside[name])])
             for name in block_order],
            ranked(by_net))


def main():
    board = pcbnew.LoadBoard(BOARD_PATH)
    require_clean_board(board)

    pads = collect_pads(board)
    by_net = {}
    for pad in pads:
        net = pad["net"]
        if not net or net.startswith("unconnected-") or net == GND_NET:
            continue
        by_net.setdefault(net, []).append(pad)

    occ = build_occupancy(pads)
    escape_connector(board, occ, pads)

    inside, ordered = by_pass(by_net, block_of_footprint(board))
    total_failures = 0
    laid = {}                       # net -> cells it already occupies

    print("pass 1 - inside each block")
    for block, nets in inside:
        print(f"  {block}")
        for net_name, members in nets:
            ok, failures, cells = route_net(board, occ, net_name, members,
                                            laid.get(net_name))
            laid[net_name] = cells
            total_failures += failures
            status = "ok" if ok else f"{failures} unreachable"
            print(f"    {net_name:<16} {len(members)} pads  {status}")

    print("pass 2 - between blocks")
    for net_name in ordered:
        ok, failures, cells = route_net(board, occ, net_name, by_net[net_name],
                                        laid.get(net_name))
        laid[net_name] = cells
        total_failures += failures
        status = "ok" if ok else f"{failures} unreachable"
        print(f"  {net_name:<16} {len(by_net[net_name])} pads  {status}")

    apply_manual_routes(board, occ)
    add_stitching_vias(board, occ, pads)
    prune_dangling(board)

    hauls = report_layers(board)

    pcbnew.SaveBoard(BOARD_PATH, board)
    print(f"\nrouted {len(ordered)} nets, {total_failures} unreachable pads")
    if hauls:
        print(f"{len(hauls)} bottom-layer runs are too long to be crossings")
    print(f"saved {BOARD_PATH}")
    print("next: scripts/zones.py writes the pours, then scripts/verify.sh fills them")
    return 1 if total_failures else 0


if __name__ == "__main__":
    sys.exit(main())


