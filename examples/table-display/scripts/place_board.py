"""Place the table-display PCB (plan Task 4, steps 2-3).

Re-runnable and idempotent: it sets absolute positions, so running it twice
produces the same board. Routing and zone fills belong to Task 5 and are not
done here.

Run with the KiCad python:
    <KiCad>/bin/python.exe hardware/table-display/scripts/place_board.py
"""

import os
import sys

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
PROJECT = os.path.dirname(HERE)
BOARD_PATH = os.path.join(PROJECT, "table-display.kicad_pcb")
LOCAL_PRETTY = os.path.join(PROJECT, "table-display.pretty")

# The block machinery - declaring, placing, grouping and checking - is shared
# with the base station and lives in hardware/lib. None of it knows about either
# board, so keeping a second copy here would only be somewhere for the two to
# drift apart.
LIB = os.path.join(os.path.dirname(os.path.dirname(PROJECT)), "lib")
if LIB not in sys.path:
    sys.path.insert(0, LIB)

import layout  # noqa: E402  - needs LIB on the path first

# --- Board frame -----------------------------------------------------------
# Edge.Cuts is a 59.0 x 29.0 mm rectangle. Everything below is absolute mm in
# that frame. KiCad Y grows downward.
BOARD_L, BOARD_T = 85.5, 85.5
BOARD_R, BOARD_B = 144.5, 114.5
BOARD_CX = (BOARD_L + BOARD_R) / 2.0   # 115.0
BOARD_CY = (BOARD_T + BOARD_B) / 2.0   # 100.0

# --- Mechanical anchors ----------------------------------------------------
# The raw panel is 29.2 x 59.2 mm in its own frame with the FPC tail leaving
# local +Y. Rotated 90 deg its 59.2 mm axis lies along the board X axis and the
# tail leaves toward +X, which is the end the ZIF sits at.
PANEL_POS, PANEL_ROT = (BOARD_CX, BOARD_CY), 90

# XIAO ESP32-C3. Its USB-C and U.FL antenna share the module's local -Y end;
# rotated 90 deg that end faces the left board edge, so the USB opening and the
# antenna cable exit the same short side and sit as far as possible from the
# boost converter.
XIAO_POS, XIAO_ROT = (97.6, BOARD_CY), 90

# 24-pin ZIF at the right edge with its FPC entry facing +X, so the panel tail
# makes one gentle return bend around the board edge instead of a crease.
ZIF_POS, ZIF_ROT = (142.3, BOARD_CY), 270

# --- Blocks ----------------------------------------------------------------
# (name, x, y, width, height, [(ref, dx, dy, rotation)])
# dx/dy are measured from the block's top-left corner.
#
# THE BOARD IS ORGANISED IN BLOCKS, the same way the base station is. A part is
# declared inside a functional block and positioned from that block's corner, so
# the grouping is structural: moving a block moves everything in it. Each block
# becomes a real KiCad group, and draws its outline and its name on the user
# drawings layer.
#
# The block names go on Dwgs.User, not on silkscreen. On the base station they
# are printed; here they cannot be. This board is 59 x 29 mm with 49 parts and
# the silkscreen is already crowded enough that reference designators sit over
# pads - adding nine more strings would bury the four markings that have to
# survive to the real board (FPC pin 1, BAT+ polarity, the VGH/VGL warning, the
# antenna strip).
#
# TWO PARTS CANNOT MOVE, and every block is placed around them:
#
#   U1  the XIAO's USB-C mouth and its U.FL antenna share the module's short
#       end, which has to face the left board edge and its notch. The module is
#       23.1 x 22.1 mm of courtyard on a 59 x 29 mm board - it owns the whole
#       west third.
#   J1  the ZIF faces +X so the panel's tail makes one gentle return bend
#       around the east edge instead of a crease.
#
# THE CONNECTOR DECIDES THE EAST COLUMN. J1's 24 pads run down x = 142.30 at
# 0.5 mm pitch, so what a part connects to fixes how far up or down the board it
# belongs. Reading the panel datasheet's pin order from the top:
#
#   pin  2  3     GDR, RESE     y 94.75, 95.25   -> BOOST drives the converter
#   pin  5        VSH2          y 96.25          -> C9, at the foot of BOOST
#   pin  8 - 14   BS1 .. MOSI   y 97.75 - 100.75 -> SPI + CONTROL
#   pin 15 - 24   the rails     y 101.25 - 105.75-> PANEL RAILS
#
# So the east column is three blocks stacked in that order, and the west of the
# free area takes what is tied to the XIAO instead: the power switch it enables,
# and the battery it charges from.
BLOCKS = [
    # --- the two anchors ---------------------------------------------------
    # 85.5 to 108.7: the module's measured courtyard, which sits 0.5 mm west
    # of its origin. It reaches the west board edge exactly.
    ("MCU", 85.5, 88.9, 23.2, 22.2, [
        ("U1", 12.1, 11.1, XIAO_ROT),
    ]),
    # The frame stops at the nominal board edge, 144.5. The connector's own
    # courtyard reaches 144.9 - a ZIF's latch overhangs its pads - which is why
    # this block is checked against the outline and the part is not.
    ("PANEL FPC", 138.2, 92.6, 5.4, 14.8, [
        ("J1", 4.1, 7.4, ZIF_ROT),
    ]),

    # --- north row, left to right: switch, pump, converter ------------------
    # The panel's 3.3 V is switched, not permanent: Q1 is the high-side FET and
    # Q2 the level shifter that lets a 3.3 V GPIO pull its gate down. Q1 sits
    # with its source facing west, at U1's 3V3 pad, and its drain facing east,
    # at everything it feeds - the boost inductor and the panel's VCI/VDDIO.
    ("EPD POWER", 110.0, 86.0, 10.0, 10.9, [
        ("Q1", 2.3, 2.2, 0),
        ("R1", 6.3, 1.4, 0),
        ("C2", 6.3, 3.6, 0),
        # 90 puts the drain north, at Q1's gate, and the gate south-west, facing
        # the GPIO on U1's bottom row that drives it.
        ("Q2", 2.3, 6.3, 90),
        ("R2", 6.3, 5.8, 0),
        ("C3", 6.3, 8.0, 0),
        ("TP5", 2.3, 9.6, 0),
    ]),

    # The negative rail. C13 is the flying capacitor: it hangs off the boost's
    # switching node, so the pump sits immediately west of BOOST with C13 on
    # that shared edge and the two diodes stacked under it. CPUMP_NEG swings the
    # full 22 V at the switching frequency and touches three parts only, all
    # within 5 mm of each other - that is the whole point of this block.
    ("CHARGE PUMP", 120.0, 86.0, 6.8, 10.5, [
        ("C13", 4.8, 2.0, 180),
        ("D2", 4.8, 4.3, 180),
        ("D1", 4.8, 6.6, 0),
        ("C14", 4.8, 8.9, 0),
        # The two probe points for the negative rail, side by side: a ground to
        # clip to and the rail to measure. Nobody can read -20 V without both.
        ("TP4", 1.4, 5.0, 0),
        ("TP7", 1.4, 8.9, 0),
    ]),

    # The SSD1680 has no converter of its own - it only drives a gate and senses
    # a current, so the whole boost is out here: L1 into the switching node,
    # Q5 pulling it to ground, D3 rectifying it into VGH. That loop is the one
    # thing on this board that has to stay small, so those four parts and C15
    # are packed into the north-east corner and nothing else is allowed in.
    #
    # C9 belongs here rather than with the other rail capacitors, for a purely
    # geometric reason: it decouples VSH2, whose pin is 5 - up at the top of the
    # connector with GDR and RESE, nowhere near the rest of the rails - and this
    # is the block that reaches it. It lands 1.5 mm from its own pad.
    ("BOOST", 126.8, 86.0, 11.3, 10.5, [
        ("L1", 3.0, 2.2, 0),
        ("C15", 6.6, 1.6, 0),
        ("TP6", 9.9, 1.6, 0),
        # 180 turns the cathode east, so VGH leaves towards the connector.
        ("D3", 3.0, 5.4, 180),
        # 180 puts the gate and the source on the east face, looking straight at
        # the two connector pins that drive them, instead of 15 mm away on the
        # far side of the part.
        ("Q5", 8.6, 5.0, 180),
        ("R14", 3.2, 8.3, 0),
        ("R15", 6.8, 8.3, 0),
        # 90 stands C9 on end. Laid flat it is 3.05 mm wide and there is
        # not that much room left between R15 and the connector body.
        ("C9", 10.4, 8.8, 90),
    ]),

    # --- east column, middle: the six damped signals and the 4-wire strap ---
    # Ordered to match the connector. The lanes leave J1 westward at 0.5 mm
    # pitch and must not cross, so the three resistors whose pins are highest
    # take the top row, the next two the middle, the last two the bottom - and
    # within a row the part whose pin is nearest that row sits furthest east.
    # An arbitrary order here is what left them unroutable the first time.
    #
    #   pin  8 BS1  y 97.75 -> R13     pin 12 CS   y 99.75  -> R7
    #   pin  9 BUSY y 98.25 -> R10     pin 13 SCK  y 100.25 -> R11
    #   pin 10 RST  y 98.75 -> R9      pin 14 MOSI y 100.75 -> R12
    #   pin 11 DC   y 99.25 -> R8
    ("SPI + CONTROL", 126.8, 96.8, 11.3, 5.9, [
        ("R9", 2.0, 1.0, 0), ("R10", 5.6, 1.0, 0), ("R13", 9.2, 1.0, 0),
        ("R8", 5.6, 3.0, 0), ("R7", 9.2, 3.0, 0),
        ("R11", 5.6, 5.0, 0), ("R12", 9.2, 5.0, 0),
    ]),

    # --- east column, south: one capacitor per rail, each at its own pin ----
    # Same rule as the row above, for the same reason. Ten of the connector's
    # last twelve pins are supply rails and every one of them wants a capacitor
    # within a couple of millimetres.
    #
    #   pin 15/16 EPD_3V3 -> C5, C6    pin 20 VSH1 -> C10
    #   pin 18    VDD     -> C7        pin 22 VSL  -> C11
    #   pin 19    VPP     -> C8        pin 24 VCOM -> C12
    # C7, C8, C10, C11 and C12 are where they were moved to by hand while the
    # board was being routed, not where this script first put them. They are
    # written back here because the script and the board have to agree: the one
    # time they did not, a re-run snapped five capacitors back onto their
    # declared positions and broke every track that had been drawn to them.
    ("PANEL RAILS", 126.8, 102.8, 11.3, 7.0, [
        ("C5", 2.0, 1.0, 0), ("C6", 5.6, 1.0, 0), ("C7", 9.2, 1.0, 180),
        ("C8", 4.72, 3.84, 270), ("C10", 6.46, 3.8, 270),
        ("C11", 9.12, 4.17, 180), ("C12", 9.14, 5.85, 180),
        ("TP2", 2.0, 3.0, 0),
    ]),

    # --- south-west: the cell, and the switch that lets it be measured ------
    # BAT1 is two solder pads for the cell's leads and it sits as far west as
    # the block allows, because the pads it feeds - U1's BAT+ and BAT- - are
    # underneath the module at (97.2, 104.5) and (95.3, 104.5).
    #
    # Q3 disconnects the divider when nobody is reading it. A 1 M / 330 k
    # divider across a lithium cell would otherwise draw 3 uA for ever, which is
    # the difference between a month of standby and a year of it.
    ("BATTERY", 110.0, 101.8, 16.5, 9.7, [
        ("BAT1", 2.5, 4.7, 180),
        ("C1", 7.0, 2.7, 0),
        ("TP1", 7.0, 5.7, 0),
        ("Q3", 11.0, 2.7, 0),
        # 90 puts the drain north at Q3's gate and the gate south-west, at the
        # GPIO that switches it.
        ("Q4", 11.0, 7.2, 90),
        ("R3", 14.8, 1.2, 0),
        ("R4", 14.8, 7.7, 0),
    ]),

    # --- the strip under the module ----------------------------------------
    # The divider and its filter sit against U1's D1/GPIO3 pad at (92.52,
    # 108.50), which is an ADC input and the one high-impedance node on the
    # board. The long run is given to BAT_SENSE_V instead - that is the
    # low-impedance switched output of Q3, and it does not care.
    #
    # This is the only strip of board left outside the module's courtyard on
    # that side: 3 mm between it and the south edge. It starts at x = 90 so that
    # nothing enters the antenna volume, which is the left 4.5 mm.
    ("BATTERY ADC", 90.0, 111.6, 19.0, 2.9, [
        ("C4", 3.0, 1.4, 0),
        ("R6", 7.0, 1.4, 0),
        # Turned by hand during routing, like the rail capacitors above.
        ("R5", 10.8, 1.4, 180),
        ("TP3", 15.0, 1.4, 0),
    ]),
]

# --- Documentation graphics ------------------------------------------------
# Antenna clearance volume at the U.FL / USB end, and the battery envelope
# behind the board. Both are drawn so the Task 5 routing pass can see them.
#
# The documented antenna volume is the whole left strip, but the enforced rule
# area has to stop short of the XIAO's own castellated pads at x = 88.98 (their
# left edge is 88.33). The module's pads are part of the module; the rule area
# exists to keep *our* copper out.
#
# The enforced version is emitted by `scripts/zones.py`, which writes zones as
# text. KiCad 10.0.3's Python zone bindings are unusable here: BOARD.Zones() and
# BOARD.GetArea() return undowncast pointers, BOARD.Remove() trips over their
# missing ownership flag, and RemoveNative leaves the board holding freed memory
# and segfaults. This module keeps only the drawn documentation.
ANTENNA_VOLUME = (BOARD_L, BOARD_T, 90.0, BOARD_B)
ANTENNA_RULE_AREA = (BOARD_L, BOARD_T, 88.2, BOARD_B)
BATTERY_ENVELOPE = (BOARD_CX - 27.5, BOARD_CY - 14.0, BOARD_CX + 27.5, BOARD_CY + 14.0)

DOC_LAYER = "Dwgs.User"
KEEPOUT_TAG = "TD_PLACEMENT_DOC"

# --- USB notch -------------------------------------------------------------
# The XIAO's USB-C receptacle stands on the module's own PCB, 1.0 mm above this
# board, and its mouth ends up 0.40 mm *inside* the left board edge. The
# receptacle itself is clear, but a USB-C plug's overmould is about 4.5 mm tall
# and hangs below the connector centreline, so it fouls the board edge before
# the plug is home.
#
# Cutting the edge back under the connector fixes it without moving the module,
# which would push its castellated pads into the antenna keep-out. The plan
# allows adjusting the outline "only enough to align the raw panel/FPC and
# expose USB-C" - this is that.
USB_NOTCH_DEPTH = 0.9      # leaves the receptacle mouth 0.5 mm proud
USB_NOTCH_FROM_Y = 95.0
USB_NOTCH_TO_Y = 105.0


def mm(value):
    return pcbnew.FromMM(value)


def point(x, y):
    return pcbnew.VECTOR2I(mm(x), mm(y))


def draw_blocks(board):
    """A dashed frame and a name for each block, on the drawings layer.

    Dashed so that a frame is never mistaken for a board feature. The style is
    set through the stroke because a rectangle drawn solid at 0.08 mm looks
    exactly like a keep-out boundary, and this board already carries two of
    those.
    """
    dash = getattr(pcbnew, "LINE_STYLE_DASH", None)
    for name, bx, by, bw, bh, _parts in BLOCKS:
        shape = add_doc_rect(board, bx, by, bx + bw, by + bh, width=0.08)
        if dash is not None:
            stroke = shape.GetStroke()
            stroke.SetLineStyle(dash)
            shape.SetStroke(stroke)
        # Inside the block, along its top edge. Outside it, the name of a block
        # in the north row lands off the board.
        add_doc_text(board, name, bx + bw / 2.0, by + 0.9, 0.8)
    return len(BLOCKS)


def collect_stale_graphics(board):
    """Find graphics from a previous run, without touching the board yet.

    Nothing is removed here. `BOARD.Remove()` corrupts this KiCad build: the
    very next accessor hands back undowncast swig pointers, and even
    `BOARD.GetDrawings()` stops being iterable. So the whole script reads and
    adds first and deletes once, immediately before saving.
    """
    layer_id = board.GetLayerID(DOC_LAYER)
    doomed = []
    for drawing in board.GetDrawings():
        if drawing.GetClass() == "PCB_TEXT" and any(
            drawing.IsOnLayer(board.GetLayerID(name)) for name in SILK_LAYERS
        ):
            doomed.append(drawing)
            continue
        if drawing.GetClass() == "PCB_SHAPE" and drawing.IsOnLayer(
            board.GetLayerID("Edge.Cuts")
        ):
            doomed.append(drawing)
            continue
        if drawing.GetLayer() != layer_id:
            continue
        # Every shape and every string on the drawings layer belongs to this
        # script: the keep-out rectangles, the block frames and the block names.
        # An earlier version only reclaimed text carrying KEEPOUT_TAG, which was
        # fine while that was the only text there - the block names have no tag
        # and would have piled up one copy per run.
        if drawing.GetClass() in ("PCB_TEXT", "PCB_SHAPE"):
            doomed.append(drawing)
    return doomed


def draw_board_outline(board):
    """Redraw Edge.Cuts as a rectangle with the USB notch cut into the left edge."""
    edge = board.GetLayerID("Edge.Cuts")
    notch_x = BOARD_L + USB_NOTCH_DEPTH
    corners = [
        (BOARD_L, BOARD_T),
        (BOARD_R, BOARD_T),
        (BOARD_R, BOARD_B),
        (BOARD_L, BOARD_B),
        (BOARD_L, USB_NOTCH_TO_Y),
        (notch_x, USB_NOTCH_TO_Y),
        (notch_x, USB_NOTCH_FROM_Y),
        (BOARD_L, USB_NOTCH_FROM_Y),
    ]
    for start, end in zip(corners, corners[1:] + corners[:1]):
        line = pcbnew.PCB_SHAPE(board)
        line.SetShape(pcbnew.SHAPE_T_SEGMENT)
        line.SetStart(point(*start))
        line.SetEnd(point(*end))
        line.SetLayer(edge)
        line.SetWidth(mm(0.1))
        board.Add(line)
    print(
        f"board outline redrawn with a {USB_NOTCH_DEPTH} mm USB notch "
        f"from y {USB_NOTCH_FROM_Y} to {USB_NOTCH_TO_Y}"
    )


def add_doc_rect(board, x1, y1, x2, y2, width=0.15):
    shape = pcbnew.PCB_SHAPE(board)
    shape.SetShape(pcbnew.SHAPE_T_RECT)
    shape.SetStart(point(x1, y1))
    shape.SetEnd(point(x2, y2))
    shape.SetLayer(board.GetLayerID(DOC_LAYER))
    shape.SetWidth(mm(width))
    shape.SetFilled(False)
    board.Add(shape)
    return shape


def add_doc_text(board, text, x, y, size=1.0):
    item = pcbnew.PCB_TEXT(board)
    item.SetText(text)
    item.SetPosition(point(x, y))
    item.SetLayer(board.GetLayerID(DOC_LAYER))
    item.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size)))
    item.SetTextThickness(mm(size * 0.15))
    board.Add(item)
    return item


# Global fiducials for pick-and-place.
#
# The board carries 48 SMD parts with a finest pad dimension of 0.30 mm, and
# assembly machines need three per populated side to register the panel. They
# have no schematic symbol, so they are board-only like the panel reference.
# Placed as a wide, non-collinear triangle - three points in a line give the
# machine no rotation reference - and kept off the antenna volume.
# The bottom-left corner looks like the natural third point but C4, R5, R6 and
# TP3 fill that strip, so the third fiducial goes bottom-right instead. The
# triangle is still wide and non-collinear, which is all the machine needs.
FIDUCIALS = [
    ("FID1", 92.5, 87.0),
    ("FID2", 141.5, 87.0),
    ("FID3", 136.0, 113.0),
]
FIDUCIAL_FOOTPRINT = ("Fiducial", "Fiducial_1mm_Mask2mm")

STOCK_FOOTPRINT_DIR = os.path.join(
    os.environ.get("LOCALAPPDATA", ""), "Programs", "KiCad", "10.0",
    "share", "kicad", "footprints",
)


def place_fiducials(board):
    library, name = FIDUCIAL_FOOTPRINT
    pretty = os.path.join(STOCK_FOOTPRINT_DIR, f"{library}.pretty")
    placed = 0
    for ref, x, y in FIDUCIALS:
        fp = board.FindFootprintByReference(ref)
        if fp is None:
            fp = pcbnew.FootprintLoad(pretty, name)
            if fp is None:
                sys.exit(f"could not load {library}:{name} from {pretty}")
            fp.SetReference(ref)
            board.Add(fp)
        fp.SetPosition(point(x, y))
        fp.SetAttributes(
            fp.GetAttributes()
            | pcbnew.FP_BOARD_ONLY
            | pcbnew.FP_EXCLUDE_FROM_BOM
            | pcbnew.FP_EXCLUDE_FROM_POS_FILES
        )
        placed += 1
    print(f"fiducials placed: {placed}")


# Production markings, plan Task 5 step 3.
#
# The front is full. Components start at y = 87.26 and end at y = 113.78, which
# leaves two thin margin strips and nothing else, so the front carries only what
# has to be read while the board is being handled. The back is empty copper
# under the battery spacer and takes the full legend; KiCad mirrors B.SilkS text
# automatically.
# Board-level silkscreen text belongs to this script and nothing else, so a
# re-run can clear it by layer. An earlier version tagged each string instead
# and the tag ended up printed on the board.
SILK_LAYERS = ("F.SilkS", "B.SilkS")

# The front's top strip already carries component references, and the revision
# collided with Q1 and Q2. It lives on the back now; the front keeps only the
# warning somebody needs while the board is powered.
FRONT_MARKINGS = [
    (128.0, 113.9, "VGH +22V  VGL -20V", 0.8),
]

# Centred on x = 125, not on the board's own centre at 115. BAT1's two
# through-holes sit at x = 112.5 spanning y 103.1 to 107.4, and three of
# these lines are wide enough to run straight over them. Silk on a pad is
# clipped away by the fab, so the legend loses characters exactly where it
# says which test point is which.
BACK_MARKINGS = [
    (125.0, 91.5, "TABLE DISPLAY REV A", 1.2),
    # Under the board name, and smaller than it: it says who drew the board, not
    # what the board is. On the back with the rest of the legend because the
    # front has no room - components start at y 87.26 and end at 113.78, which
    # leaves two thin margin strips and the one warning somebody needs while the
    # board is powered.
    (125.0, 93.6, "DESIGNED BY YE YINT LWIN", 0.8),
    (125.0, 96.0, "U1 XIAO - USB AND ANTENNA AT LEFT", 0.8),
    (125.0, 98.3, "J1 FPC PIN 1 AT TOP - CHECK PANEL", 0.8),
    (125.0, 100.6, "BAT1 PLUS IS THE LOWER PAD", 0.8),
    (125.0, 102.9, "TP1 BAT+  TP2 GND  TP3 D0  TP5 3V3", 0.8),
    (125.0, 105.2, "TP4 GND  TP6 VGH  TP7 VGL", 0.8),
    (125.0, 107.5, "VGH +22V  VGL -20V WHEN DRIVING", 0.8),
    (125.0, 109.8, "NO COPPER IN LEFT 4.5MM - ANTENNA", 0.8),
]


def add_production_markings(board):
    """Silkscreen the things a person needs while assembling and bringing up."""
    for layer_name, entries in (("F.SilkS", FRONT_MARKINGS), ("B.SilkS", BACK_MARKINGS)):
        layer = board.GetLayerID(layer_name)
        for x, y, text, size in entries:
            item = pcbnew.PCB_TEXT(board)
            item.SetText(text)
            item.SetPosition(point(x, y))
            item.SetLayer(layer)
            item.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size)))
            item.SetTextThickness(mm(size * 0.15))
            item.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_CENTER)
            if layer_name == "B.SilkS":
                item.SetMirrored(True)
            board.Add(item)
    print(
        f"production markings: {len(FRONT_MARKINGS)} front, {len(BACK_MARKINGS)} back"
    )


# Manufacturer fields, taken straight from the table `scripts/add_mpns.py`
# writes onto the schematic, so the two can never drift apart.
#
# KiCad's schematic-parity check compares footprint fields against symbol
# fields, so adding an MPN to the schematic alone reports a parity mismatch per
# part. The board has to carry the same values.
import add_mpns  # noqa: E402  - same directory, shares the part table

MANUFACTURER_FIELDS = {
    ref: {"Manufacturer": manufacturer, "MPN": mpn, "LCSC": lcsc}
    for ref, (manufacturer, mpn, lcsc) in add_mpns.PARTS.items()
}


def apply_manufacturer_fields(board):
    """Mirror the schematic's MPN fields onto the footprints, hidden.

    A new field defaults to visible, which put sixty-three part numbers on the
    silkscreen of a 59 x 29 mm board and took the silk warnings from 46 to 398.
    They are data for the BOM, not markings.
    """
    applied = 0
    for ref, fields in MANUFACTURER_FIELDS.items():
        fp = board.FindFootprintByReference(ref)
        if fp is None:
            continue
        for name, value in fields.items():
            fp.SetField(name, value)
            field = fp.GetField(name)
            if field is not None:
                field.SetVisible(False)
        applied += 1
    print(f"manufacturer fields written to footprints: {applied} (hidden)")


def place_panel(board):
    """Add the panel mechanical footprint once, then position it.

    The panel spans the whole board, so its courtyard would collide with every
    real part. It is a mechanical reference with no pads and no assembly line
    item, so its courtyard graphics are moved to a comment layer on the board
    instance; the outline stays visible, it just stops driving the DRC
    courtyard rule.
    """
    panel = board.FindFootprintByReference("MECH1")
    if panel is None:
        panel = pcbnew.FootprintLoad(LOCAL_PRETTY, "E0213A179_Panel")
        if panel is None:
            sys.exit("could not load E0213A179_Panel from the project library")
        panel.SetReference("MECH1")
        board.Add(panel)
    panel.SetPosition(point(*PANEL_POS))
    panel.SetOrientation(pcbnew.EDA_ANGLE(PANEL_ROT, pcbnew.DEGREES_T))

    # Board-only: it has no schematic symbol, so keep it out of the parity check.
    panel.SetAttributes(
        panel.GetAttributes()
        | pcbnew.FP_BOARD_ONLY
        | pcbnew.FP_EXCLUDE_FROM_BOM
        | pcbnew.FP_EXCLUDE_FROM_POS_FILES
    )

    comments = board.GetLayerID("Cmts.User")
    moved = 0
    for item in list(panel.GraphicalItems()):
        if item.GetLayer() in (pcbnew.F_CrtYd, pcbnew.B_CrtYd):
            item.SetLayer(comments)
            moved += 1
    print(f"panel courtyard graphics moved to Cmts.User: {moved}")
    return panel


# Silkscreen note: the board is 59 x 29 mm with 49 parts, so the per-passive
# reference designators inevitably crowd each other and sit over pads. DRC
# reports those as silk warnings, not errors, and the fab trims silk off pads
# anyway. Plan Task 5 step 3 owns the production markings that must survive to
# the real board (FPC pin 1, BAT+/BAT-, VGH, VGL, 3V3, GND, USB direction,
# XIAO orientation), so the silkscreen is deliberately left alone here.
#
# Moving the designators from Python was attempted and abandoned: both
# FOOTPRINT.Reference() and FOOTPRINT.GetFields() segfault the KiCad 10.0.3
# swig bindings on this build.


# Bodies generated by scripts/make_models.py for the two footprints KiCad cannot
# supply. Everything else on the board resolves a stock KiCad STEP model.
LOCAL_MODELS = {
    "U1": "${KIPRJMOD}/models/XIAO_ESP32C3_body.wrl",
    "MECH1": "${KIPRJMOD}/models/E0213A179_panel_body.wrl",
}


def attach_local_models(board):
    """Give U1 and the panel their generated bodies, replacing any stale entry."""
    attached = 0
    for ref, filename in LOCAL_MODELS.items():
        fp = board.FindFootprintByReference(ref)
        if fp is None:
            continue
        models = fp.Models()
        while len(models):
            models.pop()
        model = pcbnew.FP_3DMODEL()
        model.m_Filename = filename
        model.m_Show = True
        fp.Models().push_back(model)
        attached += 1
    print(f"local 3D bodies attached: {attached}")


def refuse_on_routed_board():
    """This script moves parts. A routed board is the wrong place to do that.

    Run on a board with copper on it, it snaps every footprint back to its
    declared position - including any that were nudged by hand since - and every
    track drawn to those pads is left hanging. That is not hypothetical: it
    happened, and it cost five capacitors, one resistor, ten shorts and twelve
    solder-mask bridges before the board was restored from a backup.

    So placement runs on a bare board, and `--force` is there for the case where
    that really is what is wanted. To change only the silkscreen on a board that
    is already routed, use scripts/silkscreen.py.
    """
    if "--force" in sys.argv:
        return False
    with open(BOARD_PATH, encoding="utf-8") as handle:
        text = handle.read()
    copper = text.count("(segment") + text.count("(via ")
    if not copper:
        return False
    print("REFUSING: the board carries %d tracks and vias." % copper)
    print("  Placing moves footprints, and anything routed to them comes off.")
    print("  For silkscreen only:  scripts/silkscreen.py")
    print("  To strip and start again:  scripts/zones.py --strip")
    print("  To place anyway:  --force")
    return True


def main():
    if refuse_on_routed_board():
        return 2

    # The arrangement is checked before pcbnew is opened. A block on top of its
    # neighbour is a mistake about the plan, not about the board, and it costs
    # nothing to find here.
    problems = layout.check_layout(BLOCKS, (BOARD_L, BOARD_T, BOARD_R, BOARD_B))
    if problems:
        for line in problems:
            print("LAYOUT: " + line)
        return 2

    removed_groups = layout.strip_groups(BOARD_PATH)
    board = pcbnew.LoadBoard(BOARD_PATH)

    # Note what the last run left behind, but do not delete it yet: every
    # removal is deferred to just before the save.
    stale = collect_stale_graphics(board)

    placed, missing, unplaced, groups = layout.place_footprints(board, BLOCKS)
    if missing:
        sys.exit("missing footprints on the board: %s" % ", ".join(missing))

    place_panel(board)
    place_fiducials(board)
    apply_manufacturer_fields(board)
    add_production_markings(board)
    draw_board_outline(board)
    attach_local_models(board)

    add_doc_rect(board, *ANTENNA_VOLUME)
    add_doc_text(board, f"{KEEPOUT_TAG} ANTENNA VOLUME - NO ADDED COPPER", 104.0, 86.6, 0.8)
    add_doc_rect(board, *BATTERY_ENVELOPE)
    add_doc_text(board, f"{KEEPOUT_TAG} BATTERY ENVELOPE 55.0 x 28.0 x 7.0", 115.0, 113.6, 0.8)
    drawn = draw_blocks(board)

    # Now that the parts are where they will be, ask the courtyards. Refuse to
    # save a board with parts on top of each other or hanging out of the block
    # that claims them - both are placement mistakes and both are invisible
    # until something downstream trips over them.
    complaints = (layout.check_courtyards(board, BLOCKS)
                  + layout.check_blocks_hold_their_parts(board, BLOCKS))
    if complaints:
        for line in complaints:
            print("PLACEMENT: " + line)
        print("board not saved")
        return 2

    grouped = layout.make_groups(board, groups)

    # Deletions last. Nothing may read the board after this point.
    for item in stale:
        board.Remove(item)

    pcbnew.SaveBoard(BOARD_PATH, board)

    print("blocks     %d, %d frames drawn on %s" % (len(BLOCKS), drawn, DOC_LAYER))
    print("placed     %d footprints plus the panel reference" % placed)
    print("groups     %d created (%d stale ones removed first)"
          % (grouped, removed_groups))
    print("graphics   %d stale removed" % len(stale))
    if unplaced:
        print("NOT PLACED: %s" % ", ".join(unplaced))
    print("saved", BOARD_PATH)
    return 1 if unplaced else 0


if __name__ == "__main__":
    sys.exit(main())
