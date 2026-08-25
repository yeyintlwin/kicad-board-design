"""Generate the base-station project symbol library and socket footprints.

Both ESP32 modules on this carrier are the same 21.135 x 17.780 mm XIAO, so
there is ONE footprint for them drawn here and placed twice, and TWO symbols
that differ only in which GPIO number each D-pin carries. Revision B adds a
third socket for the W5500 Ethernet module, which is a different shape entirely.

    <KiCad>/bin/python.exe hardware/base-station/scripts/make_libraries.py

Writes, deterministically, so re-running produces byte-identical files:
    ../base-station.kicad_sym                     XIAO_ESP32S3, XIAO_ESP32C3,
                                                  W5500_Module
    ../base-station.pretty/XIAO_Socket.kicad_mod  2 x 7 THT socket + module body
    ../base-station.pretty/W5500_Socket.kicad_mod 2 x 6 THT socket + module body

WHY THE SYMBOLS ARE LAID OUT PHYSICALLY
The table-display board shipped a XIAO symbol whose right-hand column was
numbered backwards, which put the board's 3.3 V rail on the module's VBUS pin.
Neither ERC nor DRC can catch that: the symbol and the footprint agreed with
each other and both disagreed with the module. So these symbols put their pins
where the module puts them - USB end at the top, D0 and 5V as the top pair,
D6 and D7 as the bottom pair - and anyone comparing the symbol against a photo
of the board sees the same picture.

THE ROW SPACING IS THE NUMBER THAT MATTERS
15.440 mm, centre to centre, which is the module's INNER plated through-holes
(drill 0.95 mm, 1.17 mm inboard of each edge). Those are the holes a 0.64 mm
square male header pin fits; the castellated half-holes on the board edge at
17.780 mm drill only 0.70 mm and cannot take one. Getting this wrong by the
2.34 mm difference makes the board scrap, so it stays a caliper check before
Gerbers are accepted. The 17.0 mm figure in the Seeed literature is a different
thing again - the pad pitch for REFLOWING a XIAO onto a carrier, which is what
the table-display board does.
"""

import io
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
SYM_PATH = os.path.join(PROJECT, "base-station.kicad_sym")
PRETTY = os.path.join(PROJECT, "base-station.pretty")
FP_PATH = os.path.join(PRETTY, "XIAO_Socket.kicad_mod")

# --- Module geometry, from Seeed's dimensioning DXF and their own KiCad layout,
# --- both read as raw coordinates rather than off a drawn dimension.
BODY_W, BODY_L = 17.780, 21.135        # across the pin rows, and end to end
CORNER_R = 1.905
PIN_PITCH = 2.540
ROW_SPACING = 15.440                   # inner through-holes; see module docstring
USB_END_TO_PIN1 = 2.921                # board edge to the centre of pin 1
ANT_END_TO_PIN7 = 2.974                # the pin field is NOT centred on the board

USB_BODY_W, USB_BODY_D = 9.00, 7.35
USB_OVERHANG = 1.508                   # past the module's own board edge
UFL_SIZE, UFL_OFF_X, UFL_FROM_END = 2.6, -4.851, 1.729
B2B_W, B2B_D, B2B_OFF_X = 7.52, 2.97, 2.159
BTN_W, BTN_D, BTN_OFF_X = 1.6, 2.6, 5.842
BTN_FROM_USB_END = 0.351               # nearest edge of the button body

# --- Socket pads. 1.02 mm is what both header drawings recommend; KiCad's stock
# --- 2.54 mm socket footprints drill 1.00 mm, which is inside tolerance but
# --- gives away free clearance we would rather keep for a hand-soldered part.
DRILL = 1.02
PAD_DIA = 1.70

SILK_W, FAB_W, CRTYD_W = 0.12, 0.10, 0.05
CRTYD_MARGIN = 0.25

# Pin field centred on the origin; the board outline is then asymmetric about it.
PIN_SPAN = PIN_PITCH * 6               # 15.240, first to last centre
Y_FIRST = -PIN_SPAN / 2.0
TOP = Y_FIRST - USB_END_TO_PIN1        # USB end, -Y
BOTTOM = -Y_FIRST + ANT_END_TO_PIN7    # antenna end, +Y
LEFT, RIGHT = -BODY_W / 2.0, BODY_W / 2.0


def fmt(value):
    return ("%.4f" % value).rstrip("0").rstrip(".") or "0"


def xy(x, y):
    return "%s %s" % (fmt(x), fmt(y))


# --------------------------------------------------------------------- symbols

# (name, gpio on the S3, gpio on the C3, electrical type). Order is pad 1..14,
# counter-clockwise from the USB end, which is how the footprint numbers them.
PINS = [
    ("D0", "GPIO1", "GPIO2", "bidirectional"),
    ("D1", "GPIO2", "GPIO3", "bidirectional"),
    ("D2", "GPIO3", "GPIO4", "bidirectional"),
    ("D3", "GPIO4", "GPIO5", "bidirectional"),
    ("D4", "GPIO5", "GPIO6", "bidirectional"),
    ("D5", "GPIO6", "GPIO7", "bidirectional"),
    ("D6", "GPIO43", "GPIO21", "bidirectional"),
    ("D7", "GPIO44", "GPIO20", "bidirectional"),
    ("D8", "GPIO7", "GPIO8", "bidirectional"),
    ("D9", "GPIO8", "GPIO9", "bidirectional"),
    ("D10", "GPIO9", "GPIO10", "bidirectional"),
    ("3V3", None, None, "power_out"),
    ("GND", None, None, "passive"),
    # Passive, not power_in. The XIAO's 5V pin genuinely goes both ways: the
    # carrier feeds it through a branch Schottky, and the module drives it when
    # its own USB-C is plugged in for programming. Declaring it power_in would
    # also make ERC demand a power_out on each branch net, which would mean
    # hanging PWR_FLAGs on nets whose only source is a diode.
    ("5V", None, None, "passive"),
]

VARIANTS = [
    {
        "name": "XIAO_ESP32S3",
        "index": 1,
        "datasheet": "docs/hardware/source-docs/xiao-esp32-s3/schematic-v1.3.pdf",
        "description": ("Seeed Studio XIAO ESP32-S3 (standard) on a 2x7 socket; "
                        "base-station gateway, user-installed"),
    },
    {
        "name": "XIAO_ESP32C3",
        "index": 2,
        "datasheet": "docs/hardware/source-docs/xiao-esp32-c3/schematic-v1.3.pdf",
        "description": ("Seeed Studio XIAO ESP32-C3 on a 2x7 socket; "
                        "base-station table radio, user-installed"),
    },
]


def symbol_pin(number, name, etype, x, y, angle):
    return ('\t\t\t(pin %s line (at %s %d) (length 2.54) '
            '(name "%s" (effects (font (size 1.0 1.0)))) '
            '(number "%d" (effects (font (size 1.0 1.0)))))'
            % (etype, xy(x, y), angle, name, number))


def build_symbol(variant):
    gpio_key = variant["index"]
    lines = [
        '\t(symbol "%s"' % variant["name"],
        "\t\t(exclude_from_sim no) (in_bom yes) (on_board yes)",
        '\t\t(property "Reference" "U" (at 0 12.7 0) (effects (font (size 1.27 1.27))))',
        '\t\t(property "Value" "%s" (at 0 -12.7 0) (effects (font (size 1.27 1.27))))'
        % variant["name"],
        '\t\t(property "Footprint" "BaseStation:XIAO_Socket" (at 0 0 0) '
        '(effects (font (size 1.27 1.27)) hide))',
        '\t\t(property "Datasheet" "%s" (at 0 0 0) '
        '(effects (font (size 1.27 1.27)) hide))' % variant["datasheet"],
        '\t\t(property "Description" "%s" (at 0 0 0) '
        '(effects (font (size 1.27 1.27)) hide))' % variant["description"],
        '\t\t(symbol "%s_0_1"' % variant["name"],
        "\t\t\t(rectangle (start -7.62 10.16) (end 7.62 -10.16) "
        "(stroke (width 0.254) (type default)) (fill (type background)))",
        "\t\t)",
        '\t\t(symbol "%s_1_1"' % variant["name"],
    ]

    # Left column: pads 1..7, USB end at the top. Right column: pads 14..8 read
    # downward, so the drawn symbol matches the physical module.
    for index in range(7):
        name, s3, c3, etype = PINS[index]
        gpio = s3 if gpio_key == 1 else c3
        label = "%s/%s" % (name, gpio) if gpio else name
        lines.append(symbol_pin(index + 1, label, etype, -10.16, 7.62 - index * 2.54, 0))

    for offset in range(7):
        number = 14 - offset
        name, s3, c3, etype = PINS[number - 1]
        gpio = s3 if gpio_key == 1 else c3
        label = "%s/%s" % (name, gpio) if gpio else name
        lines.append(symbol_pin(number, label, etype, 10.16, 7.62 - offset * 2.54, 180))

    lines += ["\t\t)", "\t)"]
    return "\n".join(lines)


def write_symbols():
    body = "\n".join(
        [build_symbol(v) for v in VARIANTS]
        + [build_w5500_symbol(),
           build_ic_symbol(
               "AP2114H-3.3", LDO_PINS, "AP2114H-3.3",
               "Package_TO_SOT_SMD:SOT-223-3_TabPin2",
               "hardware/base-station/datasheets/AP2114H-3.3TRG1.pdf",
               "5 V to 3.3 V LDO, 1 A, ceramic-stable. SOT-223 (H) pinout: "
               "1 GND, 2 VOUT, 3 VIN, tab = pin 2 = VOUT. The (HA) variant is "
               "a different pin order and is NOT interchangeable.",
               half=1),
           build_ic_symbol(
               "TPS5430", BUCK_PINS, "TPS5430",
               "Package_SO:SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.29x3mm",
               "hardware/base-station/datasheets/TPS5430DDAR.pdf",
               "5.5-36 V to 5 V, 3 A, 500 kHz non-synchronous buck. PIN ORDER "
               "NOT READ OFF THE SAVED PDF - check against TI's pinout drawing "
               "before Gerbers.")])
    text = "\n".join([
        "(kicad_symbol_lib",
        "\t(version 20241209)",
        '\t(generator "kicad_symbol_editor")',
        '\t(generator_version "10.0")',
        body,
        ")",
        "",
    ])
    with io.open(SYM_PATH, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    print("wrote", os.path.relpath(SYM_PATH, PROJECT).replace("\\", "/"))


# ------------------------------------------------------------------- footprint

def line(x1, y1, x2, y2, layer, width):
    return ('\t(fp_line (start %s) (end %s) (stroke (width %s) (type solid)) '
            '(layer "%s"))' % (xy(x1, y1), xy(x2, y2), fmt(width), layer))


# Stock KiCad 3D models, borrowed for the three footprints drawn here. All three
# are shapes KiCad already ships, so nothing has to be modelled or downloaded and
# nothing breaks if the project moves to another machine - the paths resolve
# through KICAD10_3DMODEL_DIR like every other model on the board.
SOCKET_1X7 = ("Connector_PinSocket_2.54mm.3dshapes/"
              "PinSocket_1x07_P2.54mm_Vertical.step")
SOCKET_1X6 = ("Connector_PinSocket_2.54mm.3dshapes/"
              "PinSocket_1x06_P2.54mm_Vertical.step")
JACK_MODEL = "Connector_BarrelJack.3dshapes/BarrelJack_Horizontal.step"


def model(path, x=0.0, y=0.0, z=0.0, rz=0.0):
    """A stock KiCad 3D model, placed at a point in the footprint.

    WHY THE Y IS NEGATED. The board editor's Y grows downward; the 3D viewer's
    grows upward. A model offset is written in the viewer's frame, so a part that
    sits at footprint y = -7.62 is written as y = +7.62. Get this backwards and
    the model lands mirrored about the footprint origin, which on a two-row
    socket looks almost right and is completely wrong.

    These three footprints are drawn here rather than taken from a library, so
    nothing else was ever going to give them a body. Without one they are holes
    in the 3D view exactly where the tallest parts on the board are - the two
    modules and the jack - which is the view somebody uses to check an enclosure.
    """
    return ("\t(model \"${KICAD10_3DMODEL_DIR}/%s\"\n"
            "\t\t(offset\n\t\t\t(xyz %s %s %s)\n\t\t)\n"
            "\t\t(scale\n\t\t\t(xyz 1 1 1)\n\t\t)\n"
            "\t\t(rotate\n\t\t\t(xyz 0 0 %s)\n\t\t)\n\t)"
            % (path, fmt(x), fmt(-y), fmt(z), fmt(rz)))


def rect(cx, cy, w, h, layer, width):
    x1, x2 = cx - w / 2.0, cx + w / 2.0
    y1, y2 = cy - h / 2.0, cy + h / 2.0
    return [line(x1, y1, x2, y1, layer, width), line(x2, y1, x2, y2, layer, width),
            line(x2, y2, x1, y2, layer, width), line(x1, y2, x1, y1, layer, width)]


def arc(cx, cy, radius, start_deg, end_deg, layer, width):
    def point(deg):
        rad = math.radians(deg)
        return cx + radius * math.cos(rad), cy + radius * math.sin(rad)
    sx, sy = point(start_deg)
    mx, my = point((start_deg + end_deg) / 2.0)
    ex, ey = point(end_deg)
    return ('\t(fp_arc (start %s) (mid %s) (end %s) (stroke (width %s) (type solid)) '
            '(layer "%s"))' % (xy(sx, sy), xy(mx, my), xy(ex, ey), fmt(width), layer))


def rounded_outline(layer, width):
    """The module board edge: four straights and four filleted corners."""
    r = CORNER_R
    out = [
        line(LEFT + r, TOP, RIGHT - r, TOP, layer, width),
        line(RIGHT, TOP + r, RIGHT, BOTTOM - r, layer, width),
        line(RIGHT - r, BOTTOM, LEFT + r, BOTTOM, layer, width),
        line(LEFT, BOTTOM - r, LEFT, TOP + r, layer, width),
    ]
    # KiCad Y grows downward, so -90 deg is toward TOP and +90 deg toward BOTTOM.
    out.append(arc(RIGHT - r, TOP + r, r, -90, 0, layer, width))
    out.append(arc(RIGHT - r, BOTTOM - r, r, 0, 90, layer, width))
    out.append(arc(LEFT + r, BOTTOM - r, r, 90, 180, layer, width))
    out.append(arc(LEFT + r, TOP + r, r, 180, 270, layer, width))
    return out


def pad(number, x, y, shape):
    return ('\t(pad "%d" thru_hole %s (at %s) (size %s %s) (drill %s) '
            '(layers "*.Cu" "*.Mask") (remove_unused_layers no))'
            % (number, shape, xy(x, y), fmt(PAD_DIA), fmt(PAD_DIA), fmt(DRILL)))


def write_footprint():
    half = ROW_SPACING / 2.0
    body = []

    # --- pads: 1..7 down the -X row, 8..14 back up the +X row, so pads 7 and 8
    # --- are the adjacent pair at the antenna end and 1 and 14 at the USB end.
    for index in range(7):
        body.append(pad(index + 1, -half, Y_FIRST + index * PIN_PITCH,
                        "rect" if index == 0 else "circle"))
    for index in range(7):
        body.append(pad(8 + index, half, -Y_FIRST - index * PIN_PITCH, "circle"))

    # --- the two headers, in 3D. The socket is what is soldered to this board;
    # --- the module plugs into it and has no model to give. Pads 1..7 run +Y
    # --- from Y_FIRST, so that row is the stock model as drawn. Pads 8..14 run
    # --- the other way, so that row is the same model turned 180 degrees, with
    # --- its origin moved to pad 8.
    body.append(model(SOCKET_1X7, -half, Y_FIRST))
    body.append(model(SOCKET_1X7, half, -Y_FIRST, rz=180))

    # --- module board edge and everything standing on it, on Fab
    body += rounded_outline("F.Fab", FAB_W)
    body += rect(0, TOP - USB_OVERHANG + USB_BODY_D / 2.0, USB_BODY_W, USB_BODY_D,
                 "F.Fab", FAB_W)
    body += rect(UFL_OFF_X, BOTTOM - UFL_FROM_END, UFL_SIZE, UFL_SIZE, "F.Fab", FAB_W)
    body += rect(B2B_OFF_X, BOTTOM - UFL_FROM_END, B2B_W, B2B_D, "F.Fab", FAB_W)
    for sign in (-1, 1):
        body += rect(sign * BTN_OFF_X, TOP + BTN_FROM_USB_END + BTN_D / 2.0,
                     BTN_W, BTN_D, "F.Fab", FAB_W)

    # --- silkscreen: the module hides anything under it, so mark only the
    # --- outline corners and pin 1, outside the module edge.
    tick = 2.0
    off = 0.25
    for sx in (LEFT - off, RIGHT + off):
        body.append(line(sx, TOP - off, sx, TOP - off + tick, "F.SilkS", SILK_W))
        body.append(line(sx, BOTTOM + off, sx, BOTTOM + off - tick, "F.SilkS", SILK_W))
    body.append(line(LEFT - off, TOP - off, LEFT - off + tick, TOP - off, "F.SilkS", SILK_W))
    body.append(line(RIGHT + off, TOP - off, RIGHT + off - tick, TOP - off, "F.SilkS", SILK_W))
    body.append(line(LEFT - off, BOTTOM + off, LEFT - off + tick, BOTTOM + off, "F.SilkS", SILK_W))
    body.append(line(RIGHT + off, BOTTOM + off, RIGHT + off - tick, BOTTOM + off, "F.SilkS", SILK_W))
    body.append('\t(fp_circle (center %s) (end %s) (stroke (width %s) (type solid)) '
                '(fill none) (layer "F.SilkS"))'
                % (xy(-half - 1.6, Y_FIRST), xy(-half - 1.3, Y_FIRST), fmt(SILK_W)))

    # --- courtyard: module envelope plus the USB shell that hangs past it
    body += rect(0,
                 (TOP - USB_OVERHANG + BOTTOM) / 2.0,
                 BODY_W + 2 * CRTYD_MARGIN,
                 (BOTTOM - (TOP - USB_OVERHANG)) + 2 * CRTYD_MARGIN,
                 "F.CrtYd", CRTYD_W)

    text = "\n".join([
        '(footprint "XIAO_Socket"',
        '\t(version 20260206)',
        '\t(generator "make_libraries.py")',
        '\t(generator_version "10.0")',
        '\t(layer "F.Cu")',
        '\t(descr "Seeed XIAO 2x7 module on two 1x7 2.54 mm female headers. '
        'Rows 15.44 mm apart - the module\'s inner plated through-holes, which is '
        'where a square male header pin fits; the 17.78 mm castellations on the '
        'board edge drill only 0.70 mm and cannot. Fab shows the 21.135 x 17.78 mm '
        'module, its USB-C with 1.508 mm overhang, the U.FL, the 30-pin '
        'board-to-board connector and both buttons. Fits XIAO ESP32-S3 and '
        'XIAO ESP32-C3 alike.")',
        '\t(tags "seeed xiao socket esp32 module")',
        '\t(attr through_hole)',
        '\t(property "Reference" "U" (at 0 %s 0) (layer "F.SilkS") '
        '(effects (font (size 1 1) (thickness 0.15))))' % fmt(TOP - USB_OVERHANG - 1.2),
        '\t(property "Value" "XIAO_Socket" (at 0 %s 0) (layer "F.Fab") '
        '(effects (font (size 1 1) (thickness 0.15))))' % fmt(BOTTOM + 1.2),
    ] + body + [")", ""])

    os.makedirs(PRETTY, exist_ok=True)
    with io.open(FP_PATH, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    print("wrote", os.path.relpath(FP_PATH, PROJECT).replace("\\", "/"))


# ------------------------------------------------- W5500 Ethernet module socket
#
# The USR-ES1 / WIZ850io family: 23.00 x 25.00 mm, two 1 x 6 headers on 2.54 mm
# pitch at 20.32 mm row centres, RJ45 with magnetics on the top face overhanging
# one end - the SAME end as pin 1 of both rows.
#
# THE FOOTPRINT IS NOT MIRRORED. The module's published pinout figure is
# explicitly labelled a top view, so it maps straight onto a top-layer socket:
# J1 (GND, GND, MOSI, SCLK, nSS, nINT) on one side and J2 (GND, 3V3, 3V3, PWDN,
# nRESET, MISO) on the other, in the same left-right sense as the drawing. The
# first sourcing pass argued the carrier sees the module from below and the
# pinout must be flipped; the checker refuted it against the figure. Mirroring
# here would swap MOSI and MISO, which is the same shape of mistake as the
# table-display pin bug.
W5500_BODY_W, W5500_BODY_L = 23.00, 25.00
W5500_ROW_SPACING = 20.32              # 0.800 in, so the module is breadboard-legal
W5500_END_TO_PIN1 = 6.40               # RJ45 end of the board to the first pin
W5500_RJ45_OVERHANG = 3.00             # 2.50 nominal, +/-0.50; take the worst case
W5500_RJ45_W, W5500_RJ45_L = 16.10, 21.40

# Pad names follow the module's own silkscreen: its two headers are both
# numbered 1-6, so a flat 1-12 would be ambiguous against the datasheet.
W5500_PINS = [
    ("J1-1", "GND"), ("J1-2", "GND"), ("J1-3", "MOSI"), ("J1-4", "SCLK"),
    ("J1-5", "nSS"), ("J1-6", "nINT"),
    ("J2-1", "GND"), ("J2-2", "3V3"), ("J2-3", "3V3"), ("J2-4", "PWDN"),
    ("J2-5", "nRESET"), ("J2-6", "MISO"),
]


def write_w5500_footprint():
    path = os.path.join(PRETTY, "W5500_Socket.kicad_mod")
    half = W5500_ROW_SPACING / 2.0
    span = PIN_PITCH * 5                       # 6 pins, 12.70 mm first to last
    y_first = -span / 2.0
    top = y_first - W5500_END_TO_PIN1          # RJ45 end, -Y
    bottom = top + W5500_BODY_L
    left, right = -W5500_BODY_W / 2.0, W5500_BODY_W / 2.0

    body = []
    for index, (name, _) in enumerate(W5500_PINS):
        x = -half if index < 6 else half
        y = y_first + (index % 6) * PIN_PITCH
        shape = "rect" if index % 6 == 0 else "circle"
        body.append('\t(pad "%s" thru_hole %s (at %s) (size %s %s) (drill %s) '
                    '(layers "*.Cu" "*.Mask") (remove_unused_layers no))'
                    % (name, shape, xy(x, y), fmt(PAD_DIA), fmt(PAD_DIA), fmt(DRILL)))

    # Both rows are numbered 1..6 from the RJ45 end, so both run +Y and both are
    # the stock model as drawn, only moved out to their own row.
    body.append(model(SOCKET_1X6, -half, y_first))
    body.append(model(SOCKET_1X6, half, y_first))

    body += rect(0, (top + bottom) / 2.0, W5500_BODY_W, W5500_BODY_L, "F.Fab", FAB_W)
    # The magjack, and the part of it that hangs past the board edge.
    body += rect(0, top - W5500_RJ45_OVERHANG + W5500_RJ45_L / 2.0,
                 W5500_RJ45_W, W5500_RJ45_L, "F.Fab", FAB_W)

    off, tick = 0.25, 2.5
    for sx in (left - off, right + off):
        body.append(line(sx, top - off, sx, top - off + tick, "F.SilkS", SILK_W))
        body.append(line(sx, bottom + off, sx, bottom + off - tick, "F.SilkS", SILK_W))
    body.append('\t(fp_circle (center %s) (end %s) (stroke (width %s) (type solid)) '
                '(fill none) (layer "F.SilkS"))'
                % (xy(-half - 1.6, y_first), xy(-half - 1.3, y_first), fmt(SILK_W)))
    body.append('\t(fp_text user "RJ45 THIS END" (at 0 %s 0) (layer "F.SilkS") '
                '(effects (font (size 0.8 0.8) (thickness 0.12))))'
                % fmt(bottom + 1.6))

    body += rect(0,
                 ((top - W5500_RJ45_OVERHANG) + bottom) / 2.0,
                 W5500_BODY_W + 2 * CRTYD_MARGIN,
                 (bottom - (top - W5500_RJ45_OVERHANG)) + 2 * CRTYD_MARGIN,
                 "F.CrtYd", CRTYD_W)

    text = "\n".join([
        '(footprint "W5500_Socket"',
        "\t(version 20260206)",
        '\t(generator "make_libraries.py")',
        '\t(generator_version "10.0")',
        '\t(layer "F.Cu")',
        '\t(descr "USR-ES1 / WIZ850io W5500 Ethernet module on two 1x6 2.54 mm '
        'female headers at 20.32 mm row centres. NOT mirrored - the module\'s '
        'pinout figure is a top view and maps straight onto this top-layer '
        'pattern. Pad names follow the module\'s own two headers rather than a '
        'flat 1-12, because both of its headers are numbered 1-6. The RJ45 '
        'overhangs the -Y end by up to 3 mm and the module stands about 23.6 mm '
        'above the carrier once socketed, which is what sets the enclosure.")',
        '\t(tags "w5500 ethernet module socket wiznet")',
        "\t(attr through_hole)",
        '\t(property "Reference" "U" (at 0 %s 0) (layer "F.SilkS") '
        '(effects (font (size 1 1) (thickness 0.15))))'
        % fmt(top - W5500_RJ45_OVERHANG - 1.2),
        '\t(property "Value" "W5500_Socket" (at 0 %s 0) (layer "F.Fab") '
        '(effects (font (size 1 1) (thickness 0.15))))' % fmt(bottom + 3.2),
    ] + body + [")", ""])

    with io.open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    print("wrote", os.path.relpath(path, PROJECT).replace("\\", "/"))


def build_w5500_symbol():
    """12 pins in the module's own two-header numbering, laid out physically."""
    lines = [
        '\t(symbol "W5500_Module"',
        "\t\t(exclude_from_sim no) (in_bom yes) (on_board yes)",
        '\t\t(property "Reference" "U" (at 0 12.7 0) (effects (font (size 1.27 1.27))))',
        '\t\t(property "Value" "W5500_Module" (at 0 -12.7 0) '
        "(effects (font (size 1.27 1.27))))",
        '\t\t(property "Footprint" "BaseStation:W5500_Socket" (at 0 0 0) '
        "(effects (font (size 1.27 1.27)) hide))",
        '\t\t(property "Datasheet" "hardware/base-station/datasheets/USR-ES1.pdf" '
        "(at 0 0 0) (effects (font (size 1.27 1.27)) hide))",
        '\t\t(property "Description" "USR-ES1 / WIZ850io W5500 Ethernet module, '
        '3.3 V only, socketed and user-installed" (at 0 0 0) '
        "(effects (font (size 1.27 1.27)) hide))",
        '\t\t(symbol "W5500_Module_0_1"',
        "\t\t\t(rectangle (start -7.62 8.89) (end 7.62 -8.89) "
        "(stroke (width 0.254) (type default)) (fill (type background)))",
        "\t\t)",
        '\t\t(symbol "W5500_Module_1_1"',
    ]
    electrical = {
        "GND": "passive", "3V3": "power_in", "MOSI": "input", "SCLK": "input",
        "nSS": "input", "nINT": "output", "nRESET": "input", "MISO": "output",
        "PWDN": "passive",
    }
    for index, (name, signal) in enumerate(W5500_PINS):
        side = -1 if index < 6 else 1
        y = 6.35 - (index % 6) * 2.54
        lines.append('\t\t\t(pin %s line (at %s %s %d) (length 2.54) '
                     '(name "%s" (effects (font (size 1.0 1.0)))) '
                     '(number "%s" (effects (font (size 1.0 1.0)))))'
                     % (electrical[signal], fmt(side * 10.16), fmt(y),
                        0 if side < 0 else 180, signal, name))
    lines += ["\t\t)", "\t)"]
    return "\n".join(lines)


# ------------------------------------------------------- regulators (revision B)
#
# KiCad 10 ships neither of these. The stock switching library has TPS54302 and
# TPS54308, which are different parts with different pinouts, and it has no
# AP2114 at all.

# AP2114H-3.3, SOT-223. READ OUT OF THE DATASHEET, not assumed: the pin
# description table on page 3 of AP2114H-3.3TRG1.pdf gives its columns as
# "SOT-223 (H)" and "SOT-223 (HA)" separately, and for the (H) part - which is
# ours - the rows are 1 = GND, 2 = VOUT, 3 = VIN. The (HA) variant is 1 = VIN,
# 2 = GND, 3 = VOUT, so the two are NOT interchangeable and the suffix matters.
# The tab is pin 2, which is why the stock SOT-223-3_TabPin2 footprint fits and
# why the tab carries VOUT rather than ground.
LDO_PINS = [("1", "GND", "power_in"), ("2", "VOUT", "power_out"),
            ("3", "VIN", "power_in")]

# TPS5430, SOIC-8 with PowerPAD. NOT verified against the saved PDF: the
# datasheet gives its pinout only in a drawing, and the text layer yields the
# signal set {BOOT, NC, NC, VSENSE, ENA, GND, VIN, PH} without an order that
# survives extraction. The numbering below is the part's published pinout, and
# it is CONSISTENT with that set, but it has not been read off the sheet here.
# Check it against TI's pinout drawing before any Gerber is accepted - the whole
# regulator hangs on it.
#
# Pin 9 is the exposed PowerPAD. The stock SOIC-8-1EP footprint has a pad 9, so
# the symbol needs the pin or schematic parity reports it on every build. It is
# the part's thermal path and its ground: tie it to GND, and give it copper.
BUCK_PINS = [("1", "BOOT", "passive"), ("2", "NC", "no_connect"),
             ("3", "NC", "no_connect"), ("4", "VSENSE", "input"),
             ("5", "ENA", "input"), ("6", "GND", "power_in"),
             ("7", "VIN", "power_in"), ("8", "PH", "power_out"),
             ("9", "PAD", "passive")]


def build_ic_symbol(name, pins, value, footprint, datasheet, description, half=None):
    half = half or (len(pins) + 1) // 2
    height = max(half, len(pins) - half) * 2.54 + 2.54
    lines = [
        '\t(symbol "%s"' % name,
        "\t\t(exclude_from_sim no) (in_bom yes) (on_board yes)",
        '\t\t(property "Reference" "U" (at 0 %s 0) (effects (font (size 1.27 1.27))))'
        % fmt(height + 1.27),
        '\t\t(property "Value" "%s" (at 0 %s 0) (effects (font (size 1.27 1.27))))'
        % (value, fmt(-height - 1.27)),
        '\t\t(property "Footprint" "%s" (at 0 0 0) '
        "(effects (font (size 1.27 1.27)) hide))" % footprint,
        '\t\t(property "Datasheet" "%s" (at 0 0 0) '
        "(effects (font (size 1.27 1.27)) hide))" % datasheet,
        '\t\t(property "Description" "%s" (at 0 0 0) '
        "(effects (font (size 1.27 1.27)) hide))" % description,
        '\t\t(symbol "%s_0_1"' % name,
        "\t\t\t(rectangle (start -7.62 %s) (end 7.62 %s) "
        "(stroke (width 0.254) (type default)) (fill (type background)))"
        % (fmt(height), fmt(-height)),
        "\t\t)",
        '\t\t(symbol "%s_1_1"' % name,
    ]
    for index, (number, label, etype) in enumerate(pins):
        left = index < half
        row = index if left else index - half
        y = height - 2.54 - row * 2.54
        lines.append('\t\t\t(pin %s line (at %s %s %d) (length 2.54) '
                     '(name "%s" (effects (font (size 1.0 1.0)))) '
                     '(number "%s" (effects (font (size 1.0 1.0)))))'
                     % (etype, fmt(-10.16 if left else 10.16), fmt(y),
                        0 if left else 180, label, number))
    lines += ["\t\t)", "\t)"]
    return "\n".join(lines)


# ------------------------------------------------------------ DC barrel jack
#
# A derivative of Connector_BarrelJack:BarrelJack_Horizontal, which is close but
# not right for the XKB DC-005-5A-2.0: its pad 2 sits at 6.00 mm where the
# drawing says 5.90, and its slots are 3.0 mm long where the drawing asks 3.5.
# Everything else - pad 3's position and its 4.70 mm perpendicular offset -
# already matches.
#
# Pin order, read off the drawing rather than assumed: 1 is the CENTRE PIN and
# the positive input, 2 is the SLEEVE, 3 is a break contact normally closed onto
# the sleeve when no plug is inserted. Pin 3 is tied to pin 2 on this board - the
# detect function is unused, and shorting them makes the makers' disagreement
# about which of 2 and 3 is the sleeve unable to hurt anything.
JACK_PIN1_TO_PIN2 = 5.90
JACK_PIN3_OFFSET = 4.70
JACK_PIN3_BACK = 2.90               # pin 3 sits between the other two in X
JACK_SLOT_W, JACK_SLOT_L = 1.0, 3.5
JACK_PAD_W, JACK_PAD_L = 2.0, 4.5
JACK_BODY_D, JACK_BODY_W = 14.0, 9.0
JACK_BARREL_AXIS = 6.50             # above the board, from the drawing


def write_jack_footprint():
    path = os.path.join(PRETTY, "BarrelJack_DC005.kicad_mod")

    def slot(number, x, y, horizontal):
        w, l = (JACK_PAD_L, JACK_PAD_W) if horizontal else (JACK_PAD_W, JACK_PAD_L)
        dw, dl = (JACK_SLOT_L, JACK_SLOT_W) if horizontal else (JACK_SLOT_W, JACK_SLOT_L)
        return ('\t(pad "%d" thru_hole oval (at %s) (size %s %s) '
                '(drill oval %s %s) (layers "*.Cu" "*.Mask") '
                "(remove_unused_layers no))"
                % (number, xy(x, y), fmt(w), fmt(l), fmt(dw), fmt(dl)))

    body = [
        slot(1, 0, 0, False),
        slot(2, -JACK_PIN1_TO_PIN2, 0, False),
        slot(3, -JACK_PIN3_BACK, JACK_PIN3_OFFSET, True),
    ]

    # The body, with the barrel opening at the -X end where the plug goes in.
    cx = -JACK_PIN1_TO_PIN2 / 2.0
    body += rect(cx, JACK_PIN3_OFFSET / 2.0, JACK_BODY_D, JACK_BODY_W, "F.Fab", FAB_W)
    body += rect(cx, JACK_PIN3_OFFSET / 2.0,
                 JACK_BODY_D + 2 * CRTYD_MARGIN, JACK_BODY_W + 2 * CRTYD_MARGIN,
                 "F.CrtYd", CRTYD_W)
    # Clear of pad 1. The pad is a 2.0 x 4.5 mm slot centred on the origin, so a
    # note at y = 0 prints on top of it, and the solder mask opening cuts the ink
    # away exactly where it needs to be readable.
    body.append('\t(fp_text user "+ CENTRE" (at %s %s 0) (layer "F.SilkS") '
                '(effects (font (size 0.8 0.8) (thickness 0.12))))'
                % (fmt(2.6), fmt(-3.4)))

    # The stock jack's body, borrowed whole. This footprint is a derivative of
    # BarrelJack_Horizontal and the only thing it moves is pad 2, by 0.10 mm, so
    # the stock model sits on it to within a tenth of a millimetre - closer than
    # the 3D view can show and far closer than the moulding tolerance of a jack.
    body.append(model(JACK_MODEL))

    text = "\n".join([
        '(footprint "BarrelJack_DC005"',
        "\t(version 20260206)",
        '\t(generator "make_libraries.py")',
        '\t(generator_version "10.0")',
        '\t(layer "F.Cu")',
        '\t(descr "XKB DC-005-5A-2.0 barrel jack for a 5.5 x 2.1 mm '
        'CENTRE-POSITIVE plug. Derived from the stock BarrelJack_Horizontal, '
        'which has pad 2 at 6.00 mm where the drawing says 5.90 and 3.0 mm '
        'slots where it asks 3.5. Pin 1 is the centre pin and the positive '
        'input; pin 2 is the sleeve; pin 3 is a break contact normally closed '
        'onto the sleeve, tied to pin 2 on this board. Body 14.0 x 9.0 x '
        '11.0 mm with the barrel axis 6.50 mm above the board, so it needs its '
        'own board edge.")',
        '\t(tags "dc jack barrel power thru-hole")',
        "\t(attr through_hole)",
        '\t(property "Reference" "J" (at %s %s 0) (layer "F.SilkS") '
        '(effects (font (size 1 1) (thickness 0.15))))' % (fmt(cx), fmt(-6.0)),
        '\t(property "Value" "BarrelJack_DC005" (at %s %s 0) (layer "F.Fab") '
        '(effects (font (size 1 1) (thickness 0.15))))' % (fmt(cx), fmt(9.5)),
    ] + body + [")", ""])

    with io.open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    print("wrote", os.path.relpath(path, PROJECT).replace("\\", "/"))


def main():
    write_symbols()
    write_footprint()
    write_w5500_footprint()
    write_jack_footprint()
    print()
    print("module      %.3f x %.3f mm, corners R%.3f" % (BODY_L, BODY_W, CORNER_R))
    print("pads        14 thru-hole, %.2f mm drill on %.2f mm pad" % (DRILL, PAD_DIA))
    print("rows        %.3f mm apart, %.2f mm pitch, %.3f mm span"
          % (ROW_SPACING, PIN_PITCH, PIN_SPAN))
    print("USB end     y = %.3f, overhang to y = %.3f" % (TOP, TOP - USB_OVERHANG))
    print("antenna end y = %.3f" % BOTTOM)
    print()
    print("CALIPER CHECK before Gerbers: row spacing, pitch, and module thickness.")


if __name__ == "__main__":
    main()
