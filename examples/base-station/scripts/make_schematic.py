"""Generate hardware/base-station/base-station.kicad_sch (revision B).

    python hardware/base-station/scripts/make_schematic.py

Deterministic: every UUID is derived from the thing it names, so re-running
produces a byte-identical file and the diff of a real change is only that change.

STYLE 1: THE SHEET IS ORGANISED IN BLOCKS
Components are declared inside a functional block and positioned relative to its
corner, so the grouping is structural rather than a happy accident of
coordinates. Each block draws its own rectangle and heading, and moving a block
moves everything in it. The blocks are the same ones the PCB places as groups,
in the same order, so the schematic and the board read the same way.

STYLE 2: EVERY CONNECTION IS A LABEL
No net is drawn as a wire between two component pins. Each pin gets a short stub
and a global label, and nets join by name. Auto-placed orthogonal wires cross,
and two wires of different nets that cross at a coincident point are silently
one net in KiCad - a mistake no ERC rule catches and no reviewer sees. With
labels there is nothing to cross: every pin states its own net in text beside
it, and the netlist is a direct transcription of the NETS table.

check_netlist.py compares the exported netlist against that table in both
directions and fails on any difference. It has already earned its place once, on
a rotation sign that swapped both pins of every rotated two-terminal part while
ERC stayed clean.

Governing design: docs/superpowers/specs/2026-08-09-table-display-base-station-kicad-design.md
"""

import io
import os
import re
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
REPO = os.path.dirname(os.path.dirname(PROJECT))
OUT = os.path.join(PROJECT, "base-station.kicad_sch")

# The stock symbol libraries. KICAD_SYMBOLS overrides it, for a KiCad that is
# not where the installer puts it - the same escape hatch verify.sh gives
# KICAD_CLI. An absolute path was hardcoded here once; it named one machine's
# user account and worked nowhere else.
KICAD_SYMBOLS = os.environ.get(
    "KICAD_SYMBOLS",
    os.path.join(os.environ.get("LOCALAPPDATA", ""),
                 "Programs", "KiCad", "10.0", "share", "kicad", "symbols"),
)
LOCAL_SYMBOLS = os.path.join(PROJECT, "base-station.kicad_sym")

SHEET_UUID = "cdeea870-96e2-52a8-8326-c8ec777122e8"
TITLE = "Base Station Carrier rev B - DC in, 5 V buck, 3.3 V LDO, XIAO gateway + radio, W5500 Ethernet"
PAPER = "A3"          # 420 x 297 mm; revision B does not fit on A4

STUB = 2.54
GRID = 1.27


# --------------------------------------------------------------- symbol source

def _library_path(library):
    if library == "BaseStation":
        return LOCAL_SYMBOLS
    return os.path.join(KICAD_SYMBOLS, library + ".kicad_sym")


def _block(text, name):
    start = text.find('(symbol "%s"' % name)
    if start < 0:
        raise SystemExit("symbol not found: %s" % name)
    depth, i = 0, start
    while i < len(text):
        if text[i] == "(":
            depth += 1
        elif text[i] == ")":
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
        i += 1
    raise SystemExit("unbalanced symbol: %s" % name)


_CACHE = {}


def symbol_source(lib_id):
    if lib_id in _CACHE:
        return _CACHE[lib_id]
    library, name = lib_id.split(":")
    with io.open(_library_path(library), encoding="utf-8") as handle:
        text = handle.read()
    _CACHE[lib_id] = _block(text, name)
    return _CACHE[lib_id]


def pin_geometry(lib_id):
    """{number: (x, y, angle)} in library coordinates. (x, y) is the connection
    point; angle points from it toward the body."""
    found = {}
    for match in re.finditer(
            r'\(pin\s+\w+\s+\w+[\s\S]{0,80}?\(at ([-\d.]+) ([-\d.]+) (\d+)\)'
            r'[\s\S]{0,400}?\(number "([^"]*)"', symbol_source(lib_id)):
        x, y, angle, number = match.groups()
        found.setdefault(number, (float(x), float(y), int(angle)))
    return found


def embedded(lib_id):
    """Re-emitted for lib_symbols. Only the PARENT takes the qualified name -
    qualifying the nested unit symbols makes KiCad refuse the whole file."""
    library, name = lib_id.split(":")
    block = symbol_source(lib_id)
    block = block.replace('(symbol "%s"' % name, '(symbol "%s:%s"' % (library, name), 1)
    return "\n".join("\t\t" + line.strip("\n") for line in block.split("\n"))


# ------------------------------------------------------------------ transforms

def _map(angle, px, py):
    """Library (px, py) -> sheet offset for a symbol placed at `angle`.

    Library Y is up-positive and sheet Y is down-positive, so an unrotated pin
    lands at (px, -py); KiCad then rotates counter-clockwise on screen, which for
    a screen-space vector is (dx, dy) -> (dy, -dx) per 90 degrees. Getting 90 and
    270 the wrong way round swaps both pins of every rotated two-terminal part
    and ERC stays clean, because the schematic is still self-consistent.
    """
    return {0: (px, -py), 90: (-py, -px), 180: (-px, py), 270: (py, px)}[angle]


def uid(*parts):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "base-station/" + "/".join(map(str, parts))))


def fmt(value):
    return ("%.4f" % value).rstrip("0").rstrip(".") or "0"


def snap(value):
    """KiCad's connection grid is 1.27 mm; a pin off it does not connect."""
    return round(value / GRID) * GRID


# ------------------------------------------------------------------ part kinds
# Everything the BOM needs, so a component row names one kind. MPNs and LCSC
# codes live on the symbol as well as in ../parts.csv, because the table-display
# review was blocked by a BOM whose part numbers never reached the schematic.

KIND = {
    "jack": ("BaseStation:BarrelJack_DC005", "XKB Connection", "DC-005-5A-2.0", "C381116"),
    "fuse": ("Fuse:Fuse_1812_4532Metric", "TECHFUSE", "mSMD110-33V", "C70119"),
    "pfet": ("Package_TO_SOT_SMD:SOT-23", "Alpha & Omega", "AO3401A", "C15127"),
    "sod123": ("Diode_SMD:D_SOD-123", "See parts.csv", "BZT52C10", "C19077408"),
    "sma": ("Diode_SMD:D_SMA", "", "", ""),
    "buck": ("Package_SO:SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.29x3mm",
             "Texas Instruments", "TPS5430DDAR", "C9864"),
    # KiCad ships this exact part - 13.45 x 12.6 x 4.8 mm, matching the
    # datasheet. An earlier pass concluded no stock footprint existed and
    # proposed hand-drawing one; it had filtered its search on a pad pitch that
    # excluded the answer.
    "inductor": ("Inductor_SMD:L_Sunlord_MWSA1205S-150", "Sunlord",
                 "MWSA1205S-150MT", "C408517"),
    "ldo": ("Package_TO_SOT_SMD:SOT-223-3_TabPin2", "Diodes Incorporated",
            "AP2114H-3.3TRG1", "C150716"),
    "r0603": ("Resistor_SMD:R_0603_1608Metric", "UNI-ROYAL", "", ""),
    "c0603": ("Capacitor_SMD:C_0603_1608Metric", "", "", ""),
    "c0805": ("Capacitor_SMD:C_0805_2012Metric", "Samsung Electro-Mechanics",
              "CL21A226MAQNNNE", "C45783"),
    # There were two SMD aluminium electrolytics here, C5 and C6. Both are gone.
    # JLCPCB's basic library contains no aluminium electrolytic at any value, so
    # neither could ever be fitted without a feeder fee, and their assembly quote
    # came back able to supply zero of either. Both are now banks of the basic
    # 0805 ceramics this board already uses; see the note beside block 2 for what
    # that costs on the output side.
    "led0603": ("LED_SMD:LED_0603_1608Metric", "Hubei KENTO Elec", "KT-0603R", "C2286"),
    "led0805": ("LED_SMD:LED_0805_2012Metric", "Hubei KENTO Elec", "", ""),
    "button": ("Button_Switch_SMD:SW_SPST_TS-1088-xR020", "XUNPU",
               "TS-1088-AR02016", "C720477"),
    "testpoint": ("TestPoint:TestPoint_Pad_D1.5mm", "", "", ""),
    "xiao": ("BaseStation:XIAO_Socket", "Seeed Studio", "", ""),
    "eth": ("BaseStation:W5500_Socket", "WIZnet / USR IOT", "WIZ850io", ""),
    "virtual": ("", "", "", ""),
}

OVERRIDE = {
    "R1": ("0603WAF1003T5E", "C25803"), "R2": ("0603WAF6801T5E", "C23212"),
    "R3": ("0603WAF2201T5E", "C4190"), "R4": ("0603WAF1000T5E", "C22775"),
    "R5": ("0603WAF1000T5E", "C22775"), "R6": ("0603WAF1001T5E", "C21190"),
    "R7": ("0603WAF6800T5E", "C23228"), "R8": ("0603WAF6800T5E", "C23228"),
    "R9": ("0603WAF1002T5E", "C25804"),
    "R10": ("0603WAF2200T5E", "C22962"),
    "C1": ("0603B103K500NT", "C57112"),
    "C2": ("GRM21BR61H106KE43L", "C440198"), "C3": ("GRM21BR61H106KE43L", "C440198"),
    "C4": ("GRM21BR61H106KE43L", "C440198"), "C5": ("GRM21BR61H106KE43L", "C440198"),
    "C19": ("GRM21BR61H106KE43L", "C440198"), "C20": ("GRM21BR61H106KE43L", "C440198"),
    "C21": ("GRM21BR61H106KE43L", "C440198"),
    "C23": ("0603B222K500NT", "C1604"), "C24": ("0603B151K500NT", "C1594"),
    "C25": ("CL10B224KA8NNNC", "C21120"),
    "C11": ("CL10A106MA8NRNC", "C96446"), "C12": ("CL10A106MA8NRNC", "C96446"),
    "C13": ("CC0603KRX7R9BB104", "C14663"), "C14": ("CC0603KRX7R9BB104", "C14663"),
    "C15": ("CC0603KRX7R9BB104", "C14663"), "C16": ("CC0603KRX7R9BB104", "C14663"),
    "C17": ("CL10A106MA8NRNC", "C96446"), "C18": ("CC0603KRX7R9BB104", "C14663"),
    "D1": ("BZT52C10", "C19077408"), "D2": ("SMAJ15A", "C19077535"),
    "D3": ("SS54", "C22452"), "D4": ("SS54", "C22452"), "D5": ("SS54", "C22452"),
    "D6": ("KT-0805G", "C2297"), "D8": ("KT-0805Y", "C2296"),
    "U3": ("113991114", ""), "U4": ("113991054", ""),
}

MANUFACTURER = {
    "C2": "Murata", "C3": "Murata", "C4": "Murata", "C5": "Murata",
    "C19": "Murata", "C20": "Murata", "C21": "Murata",
    "C11": "Samsung Electro-Mechanics", "C12": "Samsung Electro-Mechanics",
    "C17": "Samsung Electro-Mechanics", "C25": "Samsung Electro-Mechanics",
    "C13": "YAGEO", "C14": "YAGEO", "C15": "YAGEO", "C16": "YAGEO", "C18": "YAGEO",
    "C1": "Fenghua Advanced Technology",
    "C23": "Fenghua Advanced Technology", "C24": "Fenghua Advanced Technology",
    "D2": "See parts.csv - LCSC brand and datasheet publisher differ",
    "D3": "MDD", "D4": "MDD", "D5": "MDD",
    "U3": "Seeed Studio", "U4": "Seeed Studio",
}


# ---------------------------------------------------------------------- blocks
# (title, x, y, width, height, [(ref, lib_id, value, dx, dy, angle, dnp, kind)])
# dx/dy are measured from the block's top-left corner.

BLOCKS = [
    ("1  DC INPUT AND PROTECTION   9-12 V REGULATED ONLY", 20, 24, 88, 62, [
        ("J1", "Connector:Barrel_Jack_Switch", "DC-005 5.5x2.1", 20, 22, 0, False, "jack"),
        ("F1", "Device:Polyfuse", "1.1A 33V", 44, 22, 90, False, "fuse"),
        ("Q1", "Transistor_FET:Q_PMOS_GSD", "AO3401A", 62, 26, 0, False, "pfet"),
        ("R1", "Device:R", "100k", 56, 44, 0, False, "r0603"),
        ("D1", "Device:D_Zener", "BZT52C10", 72, 44, 90, False, "sod123"),
        ("D2", "Device:D_Zener", "SMAJ15A", 84, 22, 90, False, "sma"),
    ]),
    ("2  5 V BUCK REGULATOR   TPS5430, 500 kHz", 116, 24, 168, 62, [
        ("U1", "BaseStation:TPS5430", "TPS5430", 40, 30, 0, False, "buck"),
        ("C1", "Device:C", "10nF", 20, 16, 0, False, "c0603"),
        # Input ceramics. Seven of them: the three the regulator always had, plus
        # the four that replaced the 100 uF electrolytic that used to sit behind
        # them. The datasheet calls input bulk "not critical" and asks only that
        # the ripple stay inside the design target - at 3 A and 500 kHz these
        # come to about 45 uF after DC bias, which holds it near 35 mV.
        ("C2", "Device:C", "10uF 50V", 76, 14, 0, False, "c0805"),
        ("C3", "Device:C", "10uF 50V", 88, 14, 0, False, "c0805"),
        ("C4", "Device:C", "10uF 50V", 100, 14, 0, False, "c0805"),
        ("C5", "Device:C", "10uF 50V", 112, 14, 0, False, "c0805"),
        ("C19", "Device:C", "10uF 50V", 124, 14, 0, False, "c0805"),
        ("C20", "Device:C", "10uF 50V", 136, 14, 0, False, "c0805"),
        ("C21", "Device:C", "10uF 50V", 148, 14, 0, False, "c0805"),
        ("L1", "Device:L", "15uH 8A", 76, 40, 90, False, "inductor"),
        ("D3", "Device:D_Schottky", "SS54", 62, 52, 90, False, "sma"),
        # Output ceramics, five of them and no electrolytic. About 88 uF after DC
        # bias, which puts the LC corner at 4.4 kHz - inside the 7 kHz ceiling the
        # datasheet sets for an all-ceramic output filter.
        ("C6", "Device:C", "22uF 25V", 100, 40, 0, False, "c0805"),
        ("C22", "Device:C", "22uF 25V", 88, 40, 0, False, "c0805"),
        ("C7", "Device:C", "22uF 25V", 112, 40, 0, False, "c0805"),
        ("C8", "Device:C", "22uF 25V", 124, 40, 0, False, "c0805"),
        ("R2", "Device:R", "6.8k", 140, 26, 0, False, "r0603"),
        ("R3", "Device:R", "2.2k", 140, 46, 0, False, "r0603"),
        # The external compensation the all-ceramic output filter requires. The
        # divider alone is enough only while an electrolytic's ESR provides the
        # zero; without one the loop needs its own. C23 sits across R2, C24 and
        # the C25/R10 pair sit from FB to ground. Values are datasheet equations
        # 18-23 solved for this board and then rounded to JLCPCB basic parts.
        #
        # Their own column at dx 160, clear of the divider at 140. Rows are 14
        # apart because a stub is 2.54 and a two-pin symbol reaches 3.81 either
        # side of its centre: put two rows 12 apart at the same dx and the lower
        # symbol's top stub lands inside the upper symbol's bottom stub, which
        # joins the two nets in silence. check_netlist.py caught exactly that.
        ("C23", "Device:C", "2.2nF", 160, 12, 0, False, "c0603"),
        ("C24", "Device:C", "150pF", 160, 26, 0, False, "c0603"),
        ("C25", "Device:C", "220nF", 160, 40, 0, False, "c0603"),
        ("R10", "Device:R", "220", 160, 54, 0, False, "r0603"),
    ]),
    ("3  3.3 V LDO   ETHERNET ONLY", 292, 24, 84, 62, [
        ("U2", "BaseStation:AP2114H-3.3", "AP2114H-3.3", 34, 26, 0, False, "ldo"),
        ("C9", "Device:C", "22uF 25V", 14, 42, 0, False, "c0805"),
        ("C10", "Device:C", "22uF 25V", 62, 42, 0, False, "c0805"),
    ]),
    ("4  GATEWAY   XIAO ESP32-S3", 20, 96, 112, 76, [
        ("U3", "BaseStation:XIAO_ESP32S3", "XIAO ESP32-S3 (DNP)", 56, 38, 0, True, "xiao"),
        ("D4", "Device:D_Schottky", "SS54", 14, 22, 180, False, "sma"),
        ("C11", "Device:C", "10uF 25V", 14, 44, 0, False, "c0603"),
        ("C13", "Device:C", "100nF", 28, 44, 0, False, "c0603"),
    ]),
    ("5  TABLE RADIO   XIAO ESP32-C3", 140, 96, 112, 76, [
        ("U4", "BaseStation:XIAO_ESP32C3", "XIAO ESP32-C3 (DNP)", 56, 38, 0, True, "xiao"),
        ("D5", "Device:D_Schottky", "SS54", 14, 22, 180, False, "sma"),
        ("C12", "Device:C", "10uF 25V", 14, 44, 0, False, "c0603"),
        ("C14", "Device:C", "100nF", 28, 44, 0, False, "c0603"),
    ]),
    ("6  ETHERNET   W5500 module, SPI from the gateway", 260, 96, 116, 76, [
        ("U5", "BaseStation:W5500_Module", "W5500 module (DNP)", 58, 38, 0, True, "eth"),
        ("C15", "Device:C", "100nF", 16, 60, 0, False, "c0603"),
        ("C16", "Device:C", "100nF", 30, 60, 0, False, "c0603"),
        ("C17", "Device:C", "10uF 25V", 44, 60, 0, False, "c0603"),
    ]),
    ("7  UART LINK   gateway D6/D7 to radio D2/D3", 20, 182, 76, 52, [
        ("R4", "Device:R", "100", 24, 24, 90, False, "r0603"),
        ("R5", "Device:R", "100", 24, 40, 90, False, "r0603"),
    ]),
    ("8  INDICATORS AND SETUP", 104, 182, 148, 52, [
        ("R6", "Device:R", "1k", 18, 22, 0, False, "r0603"),
        ("D6", "Device:LED", "GREEN PWR", 18, 40, 90, False, "led0805"),
        ("R7", "Device:R", "680", 42, 22, 0, False, "r0603"),
        ("D7", "Device:LED", "RED WIFI", 42, 40, 90, False, "led0603"),
        ("R8", "Device:R", "680", 66, 22, 0, False, "r0603"),
        ("D8", "Device:LED", "YELLOW ETH/RADIO", 66, 40, 90, False, "led0805"),
        ("R9", "Device:R", "10k", 100, 22, 0, False, "r0603"),
        ("SW1", "Switch:SW_Push", "SETUP", 118, 40, 0, False, "button"),
        ("C18", "Device:C", "100nF", 136, 22, 0, False, "c0603"),
    ]),
    ("9  BRING-UP TEST POINTS", 260, 182, 116, 52, [
        ("TP1", "Connector:TestPoint", "V_IN", 14, 26, 0, False, "testpoint"),
        ("TP2", "Connector:TestPoint", "V_PROT", 26, 26, 0, False, "testpoint"),
        ("TP3", "Connector:TestPoint", "+5V", 38, 26, 0, False, "testpoint"),
        ("TP4", "Connector:TestPoint", "+3V3", 50, 26, 0, False, "testpoint"),
        ("TP5", "Connector:TestPoint", "GW_5V", 62, 26, 0, False, "testpoint"),
        ("TP6", "Connector:TestPoint", "RADIO_5V", 74, 26, 0, False, "testpoint"),
        ("TP7", "Connector:TestPoint", "GND", 86, 26, 0, False, "testpoint"),
        ("TP8", "Connector:TestPoint", "GW_TX", 98, 26, 0, False, "testpoint"),
        ("TP9", "Connector:TestPoint", "GW_RX", 110, 26, 0, False, "testpoint"),
    ]),
]

# ERC needs a driving source on the two nets whose every pin is passive.
FLAGS = [("#FLG01", "V_IN", 30, 14), ("#FLG02", "GND", 46, 14),
         ("#FLG03", "V_PROT", 62, 14), ("#FLG04", "+5V", 78, 14)]


# ------------------------------------------------------------------------ nets

NETS = {
    # --- block 1: jack, fuse, reverse-polarity FET, TVS ---------------------
    "J1.1": "V_IN",                 # centre pin, positive
    "J1.2": "GND",                  # sleeve
    "J1.3": "GND",                  # break contact, tied to the sleeve
    "F1.1": "V_IN", "F1.2": "V_FUSED",
    # High-side P-FET. DRAIN ON THE FUSED INPUT, SOURCE ON THE LOAD - that way
    # round, and it is the whole point of the part.
    #
    # A P-channel MOSFET has a diode built into it that cannot be removed: its
    # anode is the DRAIN and its cathode is the SOURCE, so it always conducts
    # drain to source. Put the drain on the input and that diode points input to
    # load, which is the direction current is supposed to go; it carries the load
    # for the instant before the channel turns on, and on reverse polarity it is
    # back-biased and blocks. Put the SOURCE on the input - which is what this
    # table said until now - and the same diode points load to input, which is
    # exactly the direction reverse-fault current flows. The part then protects
    # nothing.
    #
    # Nothing catches that. Every net is connected either way, so ERC and DRC
    # both stay at zero, the board works perfectly on correct polarity, and the
    # fault only appears the first time somebody plugs the adapter in backwards -
    # which is the one event the block exists for. GND -> D2 -> V_PROT -> the body
    # diode -> V_FUSED -> F1 -> the adapter is a complete loop, and F1 holds
    # 1.1 A without tripping, so it is steady state rather than a transient: about
    # 2 W in a SOT-23 rated 1.4 W.
    #
    # D1's cathode has to follow the SOURCE, not stay on the input. On the input
    # it would forward-conduct on reverse polarity, drag the gate to about
    # -11.3 V against a source near 0 V, and switch Q1 hard on - the same fault
    # again, through the channel this time instead of the diode.
    #
    # R1 pulls the gate down to turn it on; D1 stops VGS exceeding the FET's
    # +/-12 V rating, which a 12 V input plus the TVS's 24.4 V clamp otherwise
    # would.
    #
    # Q_PMOS_GSD numbers its pins 1 = gate, 2 = source, 3 = drain. The
    # AO3401A symbol in the stock library only extends this one and carries
    # no pins of its own, so the generic is used directly and the part
    # number rides in the fields.
    "Q1.1": "Q1_GATE", "Q1.2": "V_PROT", "Q1.3": "V_FUSED",
    "R1.1": "Q1_GATE", "R1.2": "GND",
    "D1.1": "V_PROT", "D1.2": "Q1_GATE",
    "D2.1": "V_PROT", "D2.2": "GND",

    # --- block 2: 5 V buck --------------------------------------------------
    "U1.7": "V_PROT", "U1.6": "GND", "U1.9": "GND",
    "U1.8": "SW_NODE", "U1.1": "BOOT", "U1.4": "FB",
    "C1.1": "BOOT", "C1.2": "SW_NODE",
    "C2.1": "V_PROT", "C2.2": "GND",
    "C3.1": "V_PROT", "C3.2": "GND",
    "C4.1": "V_PROT", "C4.2": "GND",
    "C5.1": "V_PROT", "C5.2": "GND",
    "C19.1": "V_PROT", "C19.2": "GND",
    "C20.1": "V_PROT", "C20.2": "GND",
    "C21.1": "V_PROT", "C21.2": "GND",
    "D3.1": "SW_NODE", "D3.2": "GND",     # cathode to the switch node
    "L1.1": "SW_NODE", "L1.2": "+5V",
    "C6.1": "+5V", "C6.2": "GND",
    "C22.1": "+5V", "C22.2": "GND",
    "C7.1": "+5V", "C7.2": "GND",
    "C8.1": "+5V", "C8.2": "GND",
    "R2.1": "+5V", "R2.2": "FB",
    "R3.1": "FB", "R3.2": "GND",
    # Compensation. C23 in parallel with R2 places the second zero; C24 is the
    # small pole capacitor; C25 and R10 in series to ground place the first pole
    # and the first zero. FB_COMP is the private node between that pair and goes
    # nowhere else.
    "C23.1": "+5V", "C23.2": "FB",
    "C24.1": "FB", "C24.2": "GND",
    "C25.1": "FB", "C25.2": "FB_COMP",
    "R10.1": "FB_COMP", "R10.2": "GND",

    # --- block 3: 3.3 V LDO, feeding the Ethernet module and nothing else ----
    "U2.3": "+5V", "U2.1": "GND", "U2.2": "+3V3",
    "C9.1": "+5V", "C9.2": "GND",
    "C10.1": "+3V3", "C10.2": "GND",

    # --- block 4: gateway ---------------------------------------------------
    "D4.2": "+5V", "D4.1": "GW_5V",       # anode from the rail, cathode out
    "C11.1": "GW_5V", "C11.2": "GND",
    "C13.1": "GW_5V", "C13.2": "GND",
    "U3.14": "GW_5V", "U3.13": "GND", "U3.12": "GW_3V3",
    "U3.1": "WIFI_LED_K",        # D0  / GPIO1
    "U3.2": "RADIO_LED_K",       # D1  / GPIO2
    "U3.3": "SETUP_N",           # D2  / GPIO3
    "U3.4": "ETH_CS",            # D3  / GPIO4
    "U3.5": "ETH_INT",           # D4  / GPIO5
    "U3.6": "ETH_RST",           # D5  / GPIO6
    "U3.7": "GW_TX_MCU",         # D6  / GPIO43, UART0 TX
    "U3.8": "GW_RX_MCU",         # D7  / GPIO44, UART0 RX
    "U3.9": "ETH_SCK",           # D8  / GPIO7
    "U3.10": "ETH_MISO",         # D9  / GPIO8
    "U3.11": "ETH_MOSI",         # D10 / GPIO9

    # --- block 5: table radio ----------------------------------------------
    "D5.2": "+5V", "D5.1": "RADIO_5V",
    "C12.1": "RADIO_5V", "C12.2": "GND",
    "C14.1": "RADIO_5V", "C14.2": "GND",
    "U4.14": "RADIO_5V", "U4.13": "GND",
    "U4.3": "GW_TX",             # D2 / GPIO4, receives the gateway's TX
    "U4.4": "GW_RX",             # D3 / GPIO5, drives the gateway's RX

    # --- block 6: Ethernet --------------------------------------------------
    "U5.J1-1": "GND", "U5.J1-2": "GND", "U5.J2-1": "GND",
    "U5.J2-2": "+3V3", "U5.J2-3": "+3V3",
    "U5.J1-3": "ETH_MOSI", "U5.J1-4": "ETH_SCK", "U5.J1-5": "ETH_CS",
    "U5.J1-6": "ETH_INT", "U5.J2-5": "ETH_RST", "U5.J2-6": "ETH_MISO",
    "C15.1": "+3V3", "C15.2": "GND",
    "C16.1": "+3V3", "C16.2": "GND",
    "C17.1": "+3V3", "C17.2": "GND",

    # --- block 7: UART ------------------------------------------------------
    "R4.1": "GW_TX_MCU", "R4.2": "GW_TX",
    "R5.1": "GW_RX", "R5.2": "GW_RX_MCU",

    # --- block 8: indicators and setup -------------------------------------
    "R6.1": "+5V", "R6.2": "PWR_LED_A",
    "D6.2": "PWR_LED_A", "D6.1": "GND",
    "R7.1": "GW_3V3", "R7.2": "WIFI_LED_A",
    "D7.2": "WIFI_LED_A", "D7.1": "WIFI_LED_K",
    "R8.1": "GW_3V3", "R8.2": "RADIO_LED_A",
    "D8.2": "RADIO_LED_A", "D8.1": "RADIO_LED_K",
    "R9.1": "GW_3V3", "R9.2": "SETUP_N",
    "SW1.1": "SETUP_N", "SW1.2": "GND",
    "C18.1": "SETUP_N", "C18.2": "GND",

    # --- block 9: test points ----------------------------------------------
    "TP1.1": "V_IN", "TP2.1": "V_PROT", "TP3.1": "+5V", "TP4.1": "+3V3",
    "TP5.1": "GW_5V", "TP6.1": "RADIO_5V", "TP7.1": "GND",
    "TP8.1": "GW_TX", "TP9.1": "GW_RX",

    "#FLG01.1": "V_IN", "#FLG02.1": "GND",
    "#FLG03.1": "V_PROT", "#FLG04.1": "+5V",
}

NO_CONNECT = {
    "U1.2": "TPS5430 NC", "U1.3": "TPS5430 NC",
    # ENA carries an internal 1.5 Mohm pull-up, so an open pin enables the
    # regulator. It cannot take a divider to ground - the datasheet says so in
    # terms - and there is no reason to switch this rail off.
    "U1.5": "regulator always on; ENA has an internal pull-up",
    # The module's own docs call J2-4 NC; only one figure labels it PWDN.
    "U5.J2-4": "W5500 module J2-4 is NC on WIZnet's own documentation",
    # The radio's spare GPIO. The gateway has none left - all eleven are used.
    "U4.1": "radio D0 spare", "U4.2": "radio D1 spare",
    "U4.5": "radio D4 spare", "U4.6": "radio D5 spare",
    "U4.7": "radio D6 spare", "U4.8": "radio D7 spare",
    "U4.9": "radio D8 spare", "U4.10": "radio D9 spare",
    "U4.11": "radio D10 spare",
    # Never tie the two modules' 3V3 outputs together. Only the gateway's leaves
    # its module, and only to the LEDs and the SETUP pull-up.
    "U4.12": "radio 3V3 unused - never tie the two modules' 3V3 together",
}

NOTES = [
    (22, 88,
     "REGULATED adapter only. D2 stands off 15 V; an unregulated supply reaches\\n"
     "about 18 V at light load, where it conducts continuously and fails short."),
    (118, 88,
     "L1 is sized against the regulator's 6.0 A MAXIMUM current limit, not its\\n"
     "5.0 A typical - otherwise the core saturates before the IC folds back.\\n"
     "THE OUTPUT FILTER IS ALL CERAMIC, so C23, C24, C25 and R10 are not\\n"
     "optional - ceramics have no ESR zero and this loop has no other one."),
    (294, 88,
     "U2's SOT-223 tab is VOUT, not ground. Its thermal copper is a TOP-layer\\n"
     "island; the bottom stays solid ground under the SPI bus.\\n"
     "AP2114H and AP2114HA have different pin orders - the suffix matters."),
    (262, 174,
     "Do NOT mirror the module footprint - its pinout figure is a top view.\\n"
     "SPI capped at 33.3 MHz. Reset: 500 us low, then 50 ms before the first\\n"
     "transaction. Sockets are the 5.0 mm part; its pins are only 3 mm."),
    (22, 236,
     "GPIO43/44 are the ESP32-S3's UART0 console pins, so the gateway prints\\n"
     "boot text at the radio on every reset. Firmware must frame past it."),
]


# ----------------------------------------------------------------- emit helpers

def _field(name, value, x, y, hide=True):
    return ('\t\t(property "%s" "%s" (at %s %s 0) (show_name no) '
            '(do_not_autoplace no) (effects (font (size 1.27 1.27))%s))'
            % (name, value, fmt(x), fmt(y), " (hide yes)" if hide else ""))


def component_block(ref, lib_id, value, x, y, angle, dnp, kind):
    pins = pin_geometry(lib_id)
    is_power = lib_id.startswith("power:")
    off_bom = is_power or kind == "testpoint"
    footprint, manufacturer, mpn, lcsc = KIND[kind]
    if ref in OVERRIDE:
        mpn, lcsc = OVERRIDE[ref]
    manufacturer = MANUFACTURER.get(ref, manufacturer)

    lines = [
        "\t(symbol",
        '\t\t(lib_id "%s")' % lib_id,
        "\t\t(at %s %s %d)" % (fmt(x), fmt(y), angle),
        "\t\t(unit 1)",
        "\t\t(body_style 1)",
        "\t\t(exclude_from_sim no)",
        "\t\t(in_bom %s)" % ("no" if off_bom else "yes"),
        "\t\t(on_board %s)" % ("no" if is_power else "yes"),
        "\t\t(in_pos_files %s)" % ("no" if is_power or dnp else "yes"),
        "\t\t(dnp %s)" % ("yes" if dnp else "no"),
        '\t\t(uuid "%s")' % uid("sym", ref),
        _field("Reference", ref, x, y - 11.43, hide=is_power),
        _field("Value", value, x, y + 11.43, hide=is_power),
        _field("Footprint", footprint, x, y),
        _field("Datasheet", "", x, y),
        _field("Description", "", x, y),
    ]
    for name, text in (("Manufacturer", manufacturer), ("MPN", mpn), ("LCSC", lcsc)):
        if text:
            lines.append(_field(name, text, x, y))
    for number in sorted(pins, key=lambda n: (len(n), n)):
        lines.append('\t\t(pin "%s" (uuid "%s"))' % (number, uid("pin", ref, number)))
    lines.append('\t\t(instances (project "base-station" (path "/%s" '
                 '(reference "%s") (unit 1))))' % (SHEET_UUID, ref))
    lines.append("\t)")
    return "\n".join(lines)


def pin_point(lib_id, angle, x, y, number):
    px, py, pin_angle = pin_geometry(lib_id)[number]
    dx, dy = _map(angle, px, py)
    ox = -{0: 1.0, 90: 0.0, 180: -1.0, 270: 0.0}[pin_angle]
    oy = -{0: 0.0, 90: 1.0, 180: 0.0, 270: -1.0}[pin_angle]
    sx, sy = _map(angle, ox, oy)
    return x + dx, y + dy, sx, sy


def wire(x1, y1, x2, y2, tag):
    return ("\t(wire (pts (xy %s %s) (xy %s %s)) "
            '(stroke (width 0) (type default)) (uuid "%s"))'
            % (fmt(x1), fmt(y1), fmt(x2), fmt(y2), uid("wire", tag)))


def label(x, y, text, sx, sy, tag):
    if sx > 0:
        angle, justify = 0, "left"
    elif sx < 0:
        angle, justify = 180, "right"
    elif sy < 0:
        angle, justify = 90, "left"
    else:
        angle, justify = 270, "right"
    # Global, not local: a local label is scoped to its sheet and KiCad names its
    # net after the sheet path, so every net-class pattern and every script has
    # to spell the "/" prefix, and one place that does not silently matches
    # nothing.
    return ('\t(global_label "%s" (shape bidirectional) (at %s %s %d) '
            '(effects (font (size 1.27 1.27)) (justify %s)) (uuid "%s"))'
            % (text, fmt(x), fmt(y), angle, justify, uid("label", tag)))


def no_connect(x, y, tag):
    return '\t(no_connect (at %s %s) (uuid "%s"))' % (fmt(x), fmt(y), uid("nc", tag))


def text_note(x, y, body, tag, size=1.27):
    return ('\t(text "%s" (at %s %s 0) (effects (font (size %s %s)) '
            '(justify left top)) (uuid "%s"))'
            % (body, fmt(x), fmt(y), fmt(size), fmt(size), uid("text", tag)))


def block_frame(title, x, y, width, height, index):
    """The rectangle and heading that make a functional block visible."""
    return [
        "\t(rectangle (start %s %s) (end %s %s) "
        "(stroke (width 0.254) (type dash)) (fill (type none)) "
        '(uuid "%s"))' % (fmt(x), fmt(y), fmt(x + width), fmt(y + height),
                          uid("frame", index)),
        text_note(x + 2, y - 5.5, title, "head%d" % index, 2.0),
    ]


# ------------------------------------------------------------------------ main

def main():
    placed = {}
    for title, bx, by, bw, bh, parts in BLOCKS:
        for ref, lib_id, value, dx, dy, angle, dnp, kind in parts:
            placed[ref] = (lib_id, value, snap(bx + dx), snap(by + dy),
                           angle, dnp, kind)
    for ref, _net, fx, fy in FLAGS:
        placed[ref] = ("power:PWR_FLAG", "PWR_FLAG", snap(fx), snap(fy),
                       0, False, "virtual")

    unknown = [key for key in list(NETS) + list(NO_CONNECT)
               if key.split(".")[0] not in placed]
    if unknown:
        raise SystemExit("nets reference unplaced components: %s" % unknown)

    body = []
    for index, (title, bx, by, bw, bh, _parts) in enumerate(BLOCKS):
        body += block_frame(title, bx, by, bw, bh, index)

    for ref in sorted(placed):
        body.append(component_block(ref, *placed[ref]))

    for key in sorted(NETS):
        ref, number = key.split(".", 1)
        lib_id, _, x, y, angle, _, _ = placed[ref]
        px, py, sx, sy = pin_point(lib_id, angle, x, y, number)
        ex, ey = px + sx * STUB, py + sy * STUB
        if (sx, sy) != (0.0, 0.0):
            body.append(wire(px, py, ex, ey, key))
        body.append(label(ex, ey, NETS[key], sx, sy, key))

    for key in sorted(NO_CONNECT):
        ref, number = key.split(".", 1)
        lib_id, _, x, y, angle, _, _ = placed[ref]
        px, py, _, _ = pin_point(lib_id, angle, x, y, number)
        body.append(no_connect(px, py, key))

    for index, (x, y, note) in enumerate(NOTES):
        body.append(text_note(x, y, note, "note%d" % index, 1.1))

    lib_ids = sorted(set(row[0] for row in placed.values()))
    text = "\n".join([
        "(kicad_sch",
        "\t(version 20260306)",
        '\t(generator "make_schematic.py")',
        '\t(generator_version "10.0")',
        '\t(uuid "%s")' % SHEET_UUID,
        '\t(paper "%s")' % PAPER,
        "\t(title_block",
        '\t\t(title "%s")' % TITLE,
        '\t\t(comment 1 "Generated by scripts/make_schematic.py - edit that, not this")',
        '\t\t(comment 2 "Blocks match the PCB groups. Every connection is a label.")',
        "\t)",
        "\t(lib_symbols",
    ] + [embedded(lib_id) for lib_id in lib_ids] + [
        "\t)",
    ] + body + [
        "\t(sheet_instances",
        '\t\t(path "/"',
        '\t\t\t(page "1")',
        "\t\t)",
        "\t)",
        "\t(embedded_fonts no)",
        ")",
        "",
    ])

    with io.open(OUT, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)

    print("wrote", os.path.relpath(OUT, REPO).replace(os.sep, "/"))
    print("  %d blocks, %d components, %d symbol definitions"
          % (len(BLOCKS), len(placed), len(lib_ids)))
    print("  %d pin connections across %d nets"
          % (len(NETS), len(set(NETS.values()))))
    print("  %d deliberate no-connects" % len(NO_CONNECT))


if __name__ == "__main__":
    main()
