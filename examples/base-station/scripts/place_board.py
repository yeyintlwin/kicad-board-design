"""Place the base-station carrier PCB, revision B (plan Task 4).

    <KiCad>/bin/python.exe hardware/base-station/scripts/place_board.py

Re-runnable and idempotent: every position is absolute, so running it twice
produces the same board. Routing and pours belong to Task 5.

THE BOARD IS ORGANISED IN BLOCKS
A component is declared inside a functional block and positioned from that
block's corner, so the grouping is structural and moving a block moves
everything in it. Each block becomes a real KiCad group on the board, draws its
outline on the user drawings layer, and puts its name on silkscreen. They are the same
nine blocks the schematic uses, in the same order, so someone holding the bare
board and the schematic sees the same picture twice.

Parts inside a block sit close together. That is wanted: it shortens the loops
that matter and it is what makes the block legible. What still binds is
physical - courtyards may not overlap, a button has to stay reachable, a test
point has to stay probeable, and the regulator needs its copper.

100 x 92 mm. Revision B does not fit in revision A's 70 x 45 - the components
alone come to about 2,925 mm2, which was 93 per cent of the old outline before a
single track was drawn. Width stays at 100 because that is where low-cost
fabricators put their price break; the growth all went downward, which is free.

WHAT WANTS A BOARD EDGE, AND WHY
  the DC jack        its barrel opening is the plug's only way in
  the RJ45           the cable leaves the enclosure there
  both U.FL antennas the bottom edge, the face opposite the cables
  SETUP              2 mm tall against modules 11 mm and an RJ45 23.6 mm

The jack and the RJ45 share the top edge. That is a request from the enclosure,
not from the electronics: one face gets both cut-outs and the other five stay
plain.
"""

import hashlib
import math
import os
import re
import sys

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
BOARD_PATH = os.path.join(PROJECT, "base-station.kicad_pcb")

# The block machinery - declaring, placing, grouping and checking - is shared
# with the table display and lives in hardware/lib. None of it knows about
# either board, so a second copy would only be somewhere for the two to drift.
LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(HERE))), "lib")
if LIB not in sys.path:
    sys.path.insert(0, LIB)

import layout  # noqa: E402  - needs LIB on the path first

# --- Board frame -----------------------------------------------------------
LEFT, TOP = 100.0, 80.0
RIGHT, BOTTOM = 200.0, 172.0
EDGE_WIDTH = 0.15
CORNER_R = 3.0

M3_HOLES = [(104.0, 84.0), (196.0, 84.0), (104.0, 168.0), (196.0, 168.0)]
# In the side margins, where nothing routes. The first set put one at
# (150, 138.5), in the gap between two rows - which is the channel every
# inter-block connection uses. A fiducial asks for 0.60 mm of copper clearance
# and opens its solder mask 0.50 mm past its own edge, so it is a 3 mm wide
# obstacle sitting in the middle of the traffic. Three points, not in a line, so
# the placement machine can resolve rotation.
FIDUCIALS = [(104.0, 96.0), (196.0, 96.0), (104.0, 152.0)]

# No block starts within 9 mm of the left or right board edge. That strip belongs
# to the mounting hardware: an M3 screw head or a standoff is about 6 mm across
# and its hole centres are 4 mm in, so it covers everything out to 107 on one
# side and from 193 on the other. Blocks running to the very edge also made the
# board look crowded on one side and empty on the other, which is the opposite of
# what the grouping is for. Top and bottom have no such margin - the connector
# row has to touch the top edge, and the antennas have to reach the bottom.
SIDE_MARGIN = 9.0

# --- Blocks ----------------------------------------------------------------
# (name, x, y, width, height, [(ref, dx, dy, rotation)])
# dx/dy from the block's top-left corner; rotation in degrees counter-clockwise.
#
# BOTH EXTERNAL CONNECTORS ARE ON THE TOP EDGE. The DC jack's barrel opening and
# the RJ45 both face -Y, so one face of the enclosure carries both openings and
# every other face stays plain. That is the constraint the layout is built
# around, and it is what set the board height: the Ethernet module is 28 mm deep
# once its jack overhang is counted, so the connector row alone takes 28 of the
# 92 mm and the other three rows share what is left.
#
# Width stays at 100 mm on purpose. Every low-cost fabricator prices a two-layer
# prototype in a 100 x 100 mm bracket, so growing sideways costs real money while
# growing downward, to 92 mm, costs nothing.
#
# Row A  y  80-108   connectors: DC in, Ethernet, and the LDO that feeds it
# Row B  y 111-137   the 5 V supply, the UART pair, the test points
# Row C  y 140-171   the two radio modules and the indicators
#
# Blocks may not overlap each other or an M3 hole's clearance, and check_layout()
# asserts it before pcbnew is opened. check_courtyards() then does the same for
# individual parts once they are placed.

BLOCKS = [
    # --- row A, the connector row ----------------------------------------
    ("DC IN + PROTECT", 109.0, 80.0, 32.0, 28.0, [
        # 270 turns the jack's opening from -X to -Y. Pad 1 is the centre pin
        # and the barrel face sits 10.24 mm ahead of it, so dy 10.0 leaves the
        # face 0.24 mm proud of the board edge - the same small overhang the
        # RJ45 has, and what lets a plug seat fully instead of stopping against
        # the enclosure wall. EDGE_PARTS below asserts it.
        ("J1", 8.0, 10.0, 270),
        ("F1", 23.0, 4.0, 0),
        # 90, not 0. At 0 the SOT-23 stands with pins 1 and 2 stacked on its
        # west face and pin 3 alone on its east face, so the gate (pin 1) faces
        # the same way as the drain (pin 2) and the two power nets that land on
        # this part come in over the top of it. Every routing of this block
        # walled the gate in: V_FUSED and V_PROT are the shorter connections, so
        # they are drawn first, and drawn straight they close the only corridor
        # the gate had. The gate has 9 to 12 mm of clear board on an empty grid,
        # so this was never a lack of room - it was three nets arriving on one
        # face.
        #
        # Turned 90 the two power pins face north and south and the gate leaves
        # to the side, on its own, away from both of them.
        ("Q1", 23.0, 11.0, 90),
        ("D1", 5.0, 22.0, 0),
        ("R1", 14.0, 22.0, 0),
        ("D2", 25.0, 22.0, 0),
    ]),
    ("ETHERNET", 143.0, 80.0, 32.0, 29.0, [
        # Angle 0 keeps the footprint's RJ45 end at -Y, so the jack overhangs the
        # top board edge beside the power jack and both cables leave together.
        ("U5", 12.0, 15.75, 0),
        ("C15", 28.0, 7.0, 0),
        ("C16", 28.0, 14.0, 0),
        ("C17", 28.0, 21.0, 0),
    ]),
    ("3V3 LDO", 177.0, 80.0, 14.0, 28.0, [
        # The tab is VOUT, so its thermal pour is a top-layer island. It sits
        # directly beside the Ethernet block, its only load.
        ("U2", 7.0, 8.0, 0),
        ("C9", 4.0, 19.0, 0),
        ("C10", 10.0, 19.0, 0),
    ]),

    # --- row B, the supply row --------------------------------------------
    ("5V BUCK", 109.0, 111.0, 52.0, 26.0, [
        # ARRANGED AROUND THE REGULATOR'S REAL PINOUT, not around the schematic.
        # The TPS5430 brings BOOT and FB out on its left side and ENA, GND, VIN
        # and PH out on its right. The first version of this block put the input
        # capacitors on the left, which is the wrong side of the chip: the input
        # loop had to travel around the package to reach VIN, and once PH had
        # left for the inductor the router could not reach that pin at all.
        #
        # A buck's input loop - input capacitor to VIN, through the switch, out
        # of PH to the catch diode, and back to the capacitor's ground - carries
        # the whole switched current with nanosecond edges. It is the one loop on
        # this board whose physical area changes how the part behaves, so it was
        # laid out first and everything else fitted around it.
        #
        # Left of the chip:  the feedback divider, beside the pin it drives.
        # Above it:          the boot capacitor, which straddles pins 1 and 8.
        # Right of it:       the catch diode level with PH, the input ceramics
        #                    below that, the bulk input behind them.
        # Then:              the inductor, and the output bulk past its far pad.
        # Nudged in the GUI and adopted here: the divider moved up and R3
        # turned round, which shortens FB - the one net on this block whose
        # length the regulator can feel.
        ("R2", 4.0, 6.5, 0),        # feedback divider, top
        ("R3", 4.0, 11.0, 180),     # feedback divider, bottom
        ("U1", 12.0, 10.0, 0),
        ("C1", 12.0, 5.0, 0),       # boot cap
        ("D3", 20.0, 8.0, 0),       # catch diode, level with PH
        # Stacked in one column rather than spread over two, so the inductor
        # can come 3 mm closer to PH. The switch node is a dV/dt antenna and
        # every millimetre of it radiates; the column costs nothing, because the
        # ceramics only have to reach VIN and the ground beside it.
        ("C2", 18.0, 12.0, 0),      # input ceramics, hard against VIN and GND
        ("C3", 18.0, 15.5, 0),
        ("C4", 18.0, 19.0, 0),
        ("C5", 29.0, 4.5, 0),       # 100 uF bulk in
        ("L1", 28.0, 18.0, 0),
        ("C6", 45.0, 12.0, 0),      # 220 uF bulk out, past the inductor
        ("C7", 45.0, 19.0, 0),
        ("C8", 45.0, 22.5, 0),
    ]),
    # MOVED OFF THE BACK OF THE BOARD, for a purchasing reason rather than an
    # electrical one: two parts on the back move the order off JLCPCB's
    # single-sided assembly line onto their double-sided one - a second setup,
    # a second stencil and a second reflow pass, charged for two 0603 parts.
    #
    # POSITIONED BY HAND, in the GUI, and adopted here. The script's own
    # suggestion was the empty 12 mm gap in row B between the buck and the test
    # points, which fitted a block but sat 30 mm away from both modules the two
    # resistors serve. The developer put them in the 2 mm channel between
    # INDICATORS + SETUP and TABLE RADIO instead - on the line the two modules
    # actually face each other on, which is where a series resistor in a link
    # belongs.
    #
    # SO THE FRAME IS DRAWN TIGHT AROUND THEM rather than around a region. It
    # is 5 x 12 mm for two parts that span 3 x 4.5, which leaves 1 mm at the
    # sides and room above for the name. Its neighbours give way: INDICATORS +
    # SETUP loses 1.5 mm off its right edge, where nothing of its own reaches
    # past x = 154.75, and TABLE RADIO 2.4 mm off its left, which leaves D5
    # about a millimetre outside its own rectangle - the only part on the board
    # that is, and a documentation line rather than a clearance.
    ("UART", 162.0, 150.0, 5.0, 12.0, [
        # Both face the same way, the gateway's pin on the west end. At 0 the
        # two were mirror images of each other - R4 had GW_TX_MCU on the west
        # and R5 had GW_RX_MCU on the east - so the transmit pair and the
        # receive pair left in opposite directions and had to cross on the way
        # to the gateway. R5 is turned 180 to stop that.
        ("R4", 2.5, 4.5, 0),        # GW_TX_MCU west, GW_TX east
        ("R5", 2.5, 7.5, 180),      # GW_RX_MCU west, GW_RX east
    ]),
    # WIDENED WEST INTO THE GAP THE UART BLOCK LEFT. Row B ran 5V BUCK to 161,
    # then 12 mm of nothing, then TEST POINTS from 173. The UART pair briefly
    # sat in that 12 mm and then went to row C, where the developer put them on
    # the line the two modules face each other on - so the gap went back to
    # being a gap, and a gap between two blocks reads as a mistake rather than
    # as space.
    #
    # The probe points themselves have not moved. They are still the two offset
    # rows against the right edge, and the block now has 12 mm of clear board to
    # their west. Spreading nine points into one row of nine would fit the new
    # width - 25.6 mm of pitch in 29.5 mm of block - but every one of them is a
    # tap onto somebody else's net and moving them means re-routing nine runs.
    ("TEST POINTS", 161.5, 111.0, 29.5, 26.0, [
        # Two offset rows. 3.2 mm along a row is enough to land two probes on
        # neighbours. dx is measured from the block corner, which moved 11.5 mm
        # west, so every number here grew by the same 11.5.
        ("TP1", 14.1, 18.0, 0), ("TP2", 17.3, 18.0, 0), ("TP3", 20.5, 18.0, 0),
        ("TP4", 23.7, 18.0, 0), ("TP5", 26.9, 18.0, 0),
        ("TP6", 15.7, 22.0, 0), ("TP7", 18.9, 22.0, 0), ("TP8", 22.1, 22.0, 0),
        ("TP9", 25.3, 22.0, 0),
    ]),

    # --- row C, the radios and the lights ---------------------------------
    # The indicators sit between the two radios, not beside one of them, because
    # the gateway drives all three LEDs and the button. With the indicators at
    # the far end of the row, the radio LED's return had to cross 72 mm of a
    # board that every other net had already been routed across, and it was the
    # one connection on the board that could not be made.
    #
    # Putting them in the middle also pushes the two U.FL connectors from 28 mm
    # apart to 56, which is free isolation between two radios that transmit in
    # the same band. Both still leave through the bottom edge, the face opposite
    # the cables.
    ("GATEWAY", 109.0, 140.0, 26.0, 31.0, [
        ("D4", 5.0, 2.0, 0),
        ("C11", 12.0, 2.0, 0),
        ("C13", 19.0, 2.0, 0),
        ("U3", 13.0, 17.0, 0),
    ]),
    ("TABLE RADIO", 167.4, 140.0, 23.6, 31.0, [
        ("D5", 5.0, 2.0, 0),
        ("C12", 12.0, 2.0, 0),
        ("C14", 19.0, 2.0, 0),
        ("U4", 13.0, 17.0, 0),
    ]),
    ("INDICATORS + SETUP", 137.0, 140.0, 24.5, 31.0, [
        # Each resistor sits DIRECTLY ABOVE its LED, not beside it. Beside it,
        # the chain reads supply, resistor, cathode, anode from left to right -
        # so the anode track had to climb over and around the cathode pad to
        # reach the far side of the same part, and in doing so it closed the
        # only approach the cathode had. That is the one connection on the board
        # the router could not make.
        #
        # Above it, each anode is a 3 mm drop from its own resistor and every
        # cathode leaves west unobstructed, which is where all three of them are
        # going: the gateway sinks them.
        # R9 SITS ON THE SAME LINE AS R7, and that is the whole point of
        # moving it. GW_3V3 feeds R7, R8 and R9; with R9 five millimetres
        # higher than the others the rail could not run straight, so it
        # came east on a diagonal, dropped, and came back - the coil the
        # developer pointed at. Level with R7 it is one straight run east
        # and one drop down the column.
        ("R9", 5.0, 10.0, 0),       # SETUP pull-up, level with R7
        # And the debounce capacitor belongs beside the button it is
        # debouncing, not beside the pull-up. SETUP_N now reads down the
        # board in the order the signal travels: R9, C18, SW1.
        ("C18", 5.0, 13.0, 180),    # SETUP debounce
        ("R6", 16.0, 3.0, 0),
        ("D6", 16.0, 6.0, 0),       # PWR, green
        ("R7", 16.0, 10.0, 0),
        # 180: the cathode faces EAST, which is the side its track arrives
        # from. Facing west it had to cross its own anode link to reach the
        # pad, and that crossing cost two vias for three millimetres of
        # copper. Turned round, the cathode lands straight on and the anode
        # is a short hop on the other side of the part.
        ("D7", 16.0, 13.0, 180),    # WIFI, red
        ("R8", 16.0, 17.0, 0),
        ("D8", 16.0, 20.0, 180),    # ETH / RADIO, yellow
        ("SW1", 13.0, 26.0, 0),
    ]),
]

# Parts that must actually reach the board edge, and which edge. A connector
# that stops 3 mm short passes every DRC there is and is still useless, because
# the plug never reaches it. That happened here: the jack was placed from a
# guessed pad-to-face distance and landed 3.4 mm inside the board.
#   ref -> (edge, smallest allowed overhang, largest allowed overhang), in mm.
# Negative overhang means the part stops short of the edge.
EDGE_PARTS = {
    "J1": ("top", 0.0, 1.0),
    "U5": ("top", 0.0, 1.0),
}

# Where each block's name is printed. The rule is "inside the block, along its
# bottom edge" - printing it outside, in the gap above, put the row A names off
# the board entirely and left the rest floating between two blocks with nothing
# to say which one they belonged to.
#
# ETHERNET is the exception: its module fills the block, so the name goes in the
# clear band between the socket's two pin rows, which is where someone looking
# for it would look anyway.
LABEL_AT = {
    "DC IN + PROTECT": (125.0, 106.5),
    "ETHERNET": (155.0, 100.0),
    "3V3 LDO": (184.0, 106.5),
    "5V BUCK": (117.0, 136.0),
    # At the TOP of its block, not the bottom. The two resistors sit as low in
    # the block as the gap allows, because that is the way both their nets have
    # to travel - so the default position, 1.4 mm up from the bottom edge,
    # prints the block name straight through R5's reference.
    "UART": (164.5, 150.9),
    "TEST POINTS": (182.0, 136.0),
    "GATEWAY": (122.0, 170.0),
    "TABLE RADIO": (178.0, 170.0),
    "INDICATORS + SETUP": (150.0, 170.0),
}

EXTRA_SILK = [
    # CENTRED ON THE TEST POINTS BLOCK, which is what the two lines sit in.
    # They were centred on x = 182, the middle of that block before it widened
    # west into the gap the UART pair left - and at 1.3 mm the title is 20.7 mm
    # wide, so from 182 it ran to x = 192.35: past the block, past the 191 mm
    # side margin, and into the strip that belongs to the mounting hardware.
    # Nothing complained, because a check_layout() that measures blocks does not
    # measure a free-standing piece of silkscreen.
    #
    # From 176.25 the title spans 165.9 to 186.6 and the credit 166.9 to 185.6,
    # both well inside. Vertically they are centred in the clear band above the
    # probes rather than in the block: the block runs to y 137 but the topmost
    # thing the probes own is TP2's name at y 126.5, so the free strip is
    # 111 to 126.5 and its middle is 118.75.
    (176.25, 117.0, 1.3, "BASE STATION REV B"),
    # Under the board name. Smaller than the title on purpose - it says who
    # drew it, not what it is.
    (176.25, 120.5, 0.9, "DESIGNED BY YE YINT LWIN"),
    # The jack footprint silkscreens "+ CENTRE" beside its own centre pad; this
    # says the thing the footprint cannot know. Feeding this board from an
    # unregulated supply is the one wiring mistake that damages it.
    (120.0, 97.0, 1.0, "9-12V DC REGULATED"),
    (141.0, 166.0, 0.9, "SETUP"),
    # What each light means, printed under it. Beside them is now the radio
    # block, so the labels went into the gaps between the lights instead.
    (158.5, 146.0, 0.8, "PWR"),
    (158.5, 153.0, 0.8, "WIFI"),
    (158.5, 160.0, 0.8, "ETH"),
]


def side_of(parts):
    """Which face of the board a block's parts are fitted on."""
    return layout.side_of(parts)


def check_layout():
    """Blocks may not overlap each other, an M3 hole's clearance, or the margin.

    The rule and the reasoning are in hardware/lib/layout.py; what belongs to
    this board is the margin and the four screw holes that go through it.
    """
    keepouts = [("M3 at (%.1f, %.1f)" % (x, y), x - 3.2, y - 3.2,
                 x + 3.2, y + 3.2) for x, y in M3_HOLES]
    return layout.check_layout(BLOCKS, (LEFT, TOP, RIGHT, BOTTOM),
                               margin=SIDE_MARGIN, keepouts=keepouts)


def fmt(value):
    return ("%.4f" % value).rstrip("0").rstrip(".") or "0"


def tag_uuid(*parts):
    """A stable UUID for a generated graphic, so re-runs do not churn the file."""
    digest = hashlib.sha1(("base-station/" + "/".join(map(str, parts)))
                          .encode("utf-8")).hexdigest()
    return "-".join([digest[0:8], digest[8:12], "4" + digest[13:16],
                     "8" + digest[17:20], digest[20:32]])


def mm(value):
    return pcbnew.FromMM(value)


def vector(x, y):
    return pcbnew.VECTOR2I(mm(x), mm(y))


def xy(x, y):
    return "%s %s" % (fmt(x), fmt(y))


# ------------------------------------------------------------------- graphics

def graphics_sexpr():
    """Outline, block outlines and silkscreen, as .kicad_pcb text.

    Not built through pcbnew: on KiCad 10.0.3, board.Remove() on a drawing
    leaves the swig layer holding freed memory and the next board operation
    segfaults, so a re-runnable script cannot delete what it drew last time
    through the API. Written as text, a re-run simply replaces them.
    """
    out = []

    def stroke(width, style="default"):
        return ("\t\t(stroke\n\t\t\t(width %s)\n\t\t\t(type %s)\n\t\t)"
                % (fmt(width), style))

    def line(x1, y1, x2, y2, layer, width, style="default"):
        out.append("\t(gr_line\n\t\t(start %s)\n\t\t(end %s)\n%s\n"
                   '\t\t(layer "%s")\n\t\t(uuid "%s")\n\t)'
                   % (xy(x1, y1), xy(x2, y2), stroke(width, style), layer,
                      tag_uuid("line", x1, y1, x2, y2, layer)))

    def text(x, y, size, body, layer="F.SilkS"):
        # Text on a back layer is MIRRORED, or it prints backwards to the only
        # person who will ever read it - somebody holding the board upside down.
        # KiCad spells that "(justify mirror)".
        mirror = "\n\t\t\t(justify mirror)" if layer.startswith("B.") else ""
        out.append('\t(gr_text "%s"\n\t\t(at %s 0)\n\t\t(layer "%s")\n'
                   '\t\t(uuid "%s")\n\t\t(effects\n\t\t\t(font\n'
                   "\t\t\t\t(size %s %s)\n\t\t\t\t(thickness %s)\n\t\t\t)%s\n\t\t)\n\t)"
                   % (body, xy(x, y), layer, tag_uuid("text", body, x, y),
                      fmt(size), fmt(size), fmt(size * 0.15), mirror))

    r = CORNER_R
    for (x1, y1), (x2, y2) in [((LEFT + r, TOP), (RIGHT - r, TOP)),
                               ((RIGHT, TOP + r), (RIGHT, BOTTOM - r)),
                               ((RIGHT - r, BOTTOM), (LEFT + r, BOTTOM)),
                               ((LEFT, BOTTOM - r), (LEFT, TOP + r))]:
        line(x1, y1, x2, y2, "Edge.Cuts", EDGE_WIDTH)

    for cx, cy, start, end in [(LEFT + r, TOP + r, 180, 270),
                               (RIGHT - r, TOP + r, 270, 360),
                               (RIGHT - r, BOTTOM - r, 0, 90),
                               (LEFT + r, BOTTOM - r, 90, 180)]:
        def point(deg):
            return (cx + r * math.cos(math.radians(deg)),
                    cy + r * math.sin(math.radians(deg)))
        sx, sy = point(start)
        mx, my = point((start + end) / 2.0)
        ex, ey = point(end)
        out.append("\t(gr_arc\n\t\t(start %s)\n\t\t(mid %s)\n\t\t(end %s)\n%s\n"
                   '\t\t(layer "Edge.Cuts")\n\t\t(uuid "%s")\n\t)'
                   % (xy(sx, sy), xy(mx, my), xy(ex, ey), stroke(EDGE_WIDTH),
                      tag_uuid("arc", cx, cy, start, end)))

    # Each block gets a dashed outline on the user drawings layer and its name in
    # silkscreen. The outline is documentation, so it sits on a user layer where
    # it cannot collide with copper or with the solder mask.
    for name, bx, by, bw, bh, _parts in BLOCKS:
        # A block whose parts are all fitted on the back gets its frame and its
        # name printed on the back, in silkscreen rather than on the drawings
        # layer: the drawings layer is documentation and never reaches the
        # board, and a block on the far side has to be findable by somebody
        # holding the board upside down with nothing else in front of them.
        #
        # 0.15 mm, not the 0.10 mm the documentation frames use, because 0.15 is
        # what a fabricator will actually print. A frame too thin to print is
        # not a frame.
        on_back = side_of(_parts) == "B.Cu"
        frame_layer, frame_width = (("B.SilkS", 0.15) if on_back
                                    else ("Dwgs.User", 0.10))
        for (x1, y1), (x2, y2) in [((bx, by), (bx + bw, by)),
                                   ((bx + bw, by), (bx + bw, by + bh)),
                                   ((bx + bw, by + bh), (bx, by + bh)),
                                   ((bx, by + bh), (bx, by))]:
            # "Dwgs.User" is the layer's name IN THE FILE; "User.Drawings" is
            # only how the GUI displays it, and writing the display name makes
            # KiCad refuse the whole board with nothing but "Failed to load".
            line(x1, y1, x2, y2, frame_layer, frame_width, "dash")
        lx, ly = LABEL_AT.get(name, (bx + bw / 2.0, by + bh - 1.4))
        text(lx, ly, 1.0, name, "B.SilkS" if on_back else "F.SilkS")

    for x, y, size, body in EXTRA_SILK:
        text(x, y, size, body)

    return out


# ------------------------------------------------------------------ placement

def place_footprints(board):
    """Position every declared part. See lib/layout.py."""
    return layout.place_footprints(board, BLOCKS)


def make_groups(board, groups):
    """Real KiCad groups, so a block selects and moves as one object."""
    return layout.make_groups(board, groups)


def add_mechanical(board):
    by_ref = {fp.GetReference(): fp for fp in board.GetFootprints()}
    library = os.path.join(os.path.dirname(os.path.dirname(sys.executable)),
                           "share", "kicad", "footprints")
    added = 0
    for index, (x, y) in enumerate(M3_HOLES, start=1):
        ref = "H%d" % index
        if ref in by_ref:
            by_ref[ref].SetPosition(vector(x, y))
            by_ref[ref].Reference().SetVisible(False)
            continue
        footprint = pcbnew.FootprintLoad(
            os.path.join(library, "MountingHole.pretty"), "MountingHole_3.2mm_M3")
        footprint.SetReference(ref)
        footprint.SetValue("M3")
        footprint.Reference().SetVisible(False)
        footprint.SetPosition(vector(x, y))
        footprint.SetExcludedFromBOM(True)
        footprint.SetExcludedFromPosFiles(True)
        board.Add(footprint)
        added += 1
    for index, (x, y) in enumerate(FIDUCIALS, start=1):
        ref = "FID%d" % index
        if ref in by_ref:
            by_ref[ref].SetPosition(vector(x, y))
            by_ref[ref].Reference().SetVisible(False)
            continue
        footprint = pcbnew.FootprintLoad(
            os.path.join(library, "Fiducial.pretty"), "Fiducial_1mm_Mask2mm")
        footprint.SetReference(ref)
        footprint.SetValue("FIDUCIAL")
        footprint.Reference().SetVisible(False)
        footprint.SetPosition(vector(x, y))
        footprint.SetExcludedFromBOM(True)
        footprint.SetExcludedFromPosFiles(True)
        board.Add(footprint)
        added += 1
    return added


def write_graphics():
    """Replace every top-level graphic with a fresh set. This script owns all of
    them - the board carries no hand-drawn artwork."""
    import io

    with io.open(BOARD_PATH, encoding="utf-8", newline="") as handle:
        text = handle.read()
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.replace("\r\n", "\n").split("\n")

    kept, removed, depth, dropping = [], 0, 0, False
    for line in lines:
        if not dropping and re.match(
                r"\t\((gr_line|gr_arc|gr_rect|gr_circle|gr_poly|gr_text)\b", line):
            dropping, depth, removed = True, 0, removed + 1
        if dropping:
            depth += line.count("(") - line.count(")")
            if depth <= 0:
                dropping = False
            continue
        kept.append(line)

    # (embedded_fonts ...) has to stay the last element before the closing
    # paren - KiCad rejects the whole file if anything follows it - so insert
    # ahead of it rather than ahead of the final ")".
    fonts = [i for i, line in enumerate(kept) if line.strip().startswith("(embedded_fonts")]
    end = fonts[-1] if fonts else max(i for i, line in enumerate(kept)
                                      if line.strip() == ")")

    # graphics_sexpr builds with "\n"; split it so the whole file keeps one
    # line ending, whichever pcbnew happened to write.
    body = []
    for chunk in graphics_sexpr():
        body.extend(chunk.split("\n"))

    with io.open(BOARD_PATH, "w", encoding="utf-8", newline="") as handle:
        handle.write(newline.join(kept[:end] + body + kept[end:]))
    return removed, len(body)


def check_courtyards(board):
    """Every pair of footprints whose courtyards overlap. See lib/layout.py."""
    return layout.check_courtyards(board, BLOCKS)


def check_edges(board):
    """Connectors listed in EDGE_PARTS have to reach the edge they name."""
    by_ref = {fp.GetReference(): fp for fp in board.GetFootprints()}
    problems = []
    for ref, (edge, low, high) in sorted(EDGE_PARTS.items()):
        footprint = by_ref.get(ref)
        if footprint is None:
            problems.append("%s is not on the board" % ref)
            continue
        box = footprint.GetCourtyard(pcbnew.F_Cu).BBox()
        over = {
            "top": TOP - pcbnew.ToMM(box.GetTop()),
            "bottom": pcbnew.ToMM(box.GetBottom()) - BOTTOM,
            "left": LEFT - pcbnew.ToMM(box.GetLeft()),
            "right": pcbnew.ToMM(box.GetRight()) - RIGHT,
        }[edge]
        if not low <= over <= high:
            problems.append(
                "%s overhangs the %s edge by %.2f mm, wanted %.2f to %.2f"
                % (ref, edge, over, low, high))
    return problems


def main():
    problems = check_layout()
    if problems:
        for line in problems:
            print("LAYOUT: " + line)
        return 2

    board = pcbnew.LoadBoard(BOARD_PATH)

    mechanical = add_mechanical(board)
    placed, missing, unplaced, groups = place_footprints(board)
    grouped = make_groups(board, groups)

    clashes = check_courtyards(board) + check_edges(board)
    if clashes:
        for line in clashes:
            print("PLACEMENT: " + line)
        print("board not saved")
        return 2

    board.BuildListOfNets()
    pcbnew.SaveBoard(BOARD_PATH, board)
    removed, added = write_graphics()

    print("outline    %.0f x %.0f mm, R%.1f corners"
          % (RIGHT - LEFT, BOTTOM - TOP, CORNER_R))
    print("mechanical %d added (%d M3 holes, %d fiducials)"
          % (mechanical, len(M3_HOLES), len(FIDUCIALS)))
    print("placed     %d footprints in %d blocks" % (placed, len(BLOCKS)))
    print("groups     %d created on the board" % grouped)
    print("graphics   %d replaced with %d" % (removed, added))
    if missing:
        print("MISSING from the board: %s" % ", ".join(missing))
    if unplaced:
        print("NOT PLACED: %s" % ", ".join(unplaced))
    print("saved", BOARD_PATH)
    return 1 if (missing or unplaced) else 0


if __name__ == "__main__":
    sys.exit(main())
