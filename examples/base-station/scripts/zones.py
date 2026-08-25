"""Write the ground pours into the board as text.

KiCad 10.0.3's Python zone bindings are unusable on this build:

  * `BOARD.Zones()` and `BOARD.GetArea()` return undowncast swig pointers with
    no `GetIsRuleArea`, so a zone cannot be inspected;
  * `BOARD.Remove()` raises on those pointers because `thisown` is missing;
  * `BOARD.RemoveNative()` succeeds but leaves the board referencing freed
    memory and the next board operation segfaults.

So zones are generated here as `.kicad_pcb` S-expressions instead. Every zone
this script writes carries a `BS_` name, and a re-run deletes exactly those and
regenerates them, which keeps the board a pure function of the scripts.

Run after `route_board.py`:
    <KiCad>/bin/python.exe hardware/base-station/scripts/zones.py
"""

import hashlib
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
PROJECT = os.path.dirname(HERE)
BOARD_PATH = os.path.join(PROJECT, "base-station.kicad_pcb")

# The board frame comes from the script that draws Edge.Cuts, so it cannot drift
# from it. It did drift: this file kept 150.0 for the bottom edge after the board
# grew to 172.0, and the pour polygon stopped 22.5 mm short. Both radio sockets,
# both antenna areas, the SETUP button and half the indicators were outside the
# ground plane on a board whose whole routing policy assumes there is one.
import place_board  # noqa: E402  - needs HERE on sys.path, set just above

BOARD_L, BOARD_T = place_board.LEFT, place_board.TOP
BOARD_R, BOARD_B = place_board.RIGHT, place_board.BOTTOM
# The board setup enforces 0.50 mm copper-to-edge; inset a little past it so the
# poured copper never lands exactly on the limit.
EDGE_KEEPOUT = 0.55

# Neither module has a chip antenna - both use U.FL - so there is no
# copper-free rule area to write on this board.
ANTENNA_RULE_AREA = None

CLEARANCE = 0.20
MIN_THICKNESS = 0.25
# A narrow spoke into a 0603 pad starves and DRC rejects it. A wide bridge over
# a small gap keeps every thermal connection formable.
THERMAL_GAP = 0.25
THERMAL_BRIDGE = 0.50

NAME_PREFIX = "BS_"


def stable_uuid(seed):
    """Deterministic uuid, so re-running does not churn the file."""
    digest = hashlib.sha1(seed.encode()).hexdigest()
    return f"{digest[0:8]}-{digest[8:12]}-{digest[12:16]}-{digest[16:20]}-{digest[20:32]}"


def require_gnd(text):
    """KiCad 10 boards reference nets by name only; there is no numeric table."""
    if '(net "GND")' not in text:
        sys.exit("no pad references the GND net in this board")


def strip_blocks(text, tag):
    """Remove every top-level `(tag ...)` block, matching parens properly.

    The cut runs from the newline *before* the block to the block's closing
    paren, and stops there. Swallowing the whitespace after the block instead
    would eat the next block's own newline and indent, so the search stopped
    matching and half the tracks survived every strip.
    """
    removed = 0
    needle = f"\n\t({tag}"
    while True:
        start = text.find(needle)
        if start == -1:
            break
        end = end_of_block(text, start + 1)
        text = text[:start] + text[end:]
        removed += 1
    return text, removed


def end_of_block(text, start):
    depth = 0
    index = start
    while index < len(text):
        char = text[index]
        if char == '"':
            index += 1
            while index < len(text) and text[index] != '"':
                index += 2 if text[index] == "\\" else 1
        elif char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                return index + 1
        index += 1
    return index


def strip_generated_zones(text):
    """Remove every previously generated zone by matching balanced parens."""
    removed = 0
    while True:
        marker = text.find(f'(name "{NAME_PREFIX}')
        if marker == -1:
            break
        start = text.rfind("(zone", 0, marker)
        if start == -1:
            break
        # Take the indent that precedes the block with it, and nothing after.
        line_start = text.rfind("\n", 0, start)
        cut = start if line_start == -1 else line_start
        text = text[:cut] + text[end_of_block(text, start):]
        removed += 1
    return text, removed


def polygon(points):
    pts = " ".join(f"(xy {x:g} {y:g})" for x, y in points)
    return "\n".join(
        [
            "\t\t(polygon",
            "\t\t\t(pts",
            f"\t\t\t\t{pts}",
            "\t\t\t)",
            "\t\t)",
        ]
    )


def ground_pour(layer, points):
    """A GND pour with solid pad connections.

    `connect_pads` with no keyword would give thermal reliefs, which is the
    friendlier choice for hand soldering. It is not usable here: several GND
    pads are boxed in closely enough that only one spoke can form, and KiCad
    requires two, so DRC reports starved thermals. Solid connection also gives
    the boost converter the lowest-impedance return, which matters more on this
    board than the two pads the owner solders by hand.
    """
    name = f"{NAME_PREFIX}GND_{'B' if layer == 'B.Cu' else 'F'}"
    return "\n".join(
        [
            "\t(zone",
            '\t\t(net "GND")',
            f'\t\t(layer "{layer}")',
            f'\t\t(uuid "{stable_uuid(name)}")',
            f'\t\t(name "{name}")',
            "\t\t(hatch edge 0.5)",
            "\t\t(connect_pads yes",
            f"\t\t\t(clearance {CLEARANCE:g})",
            "\t\t)",
            f"\t\t(min_thickness {MIN_THICKNESS:g})",
            "\t\t(fill",
            f"\t\t\t(thermal_gap {THERMAL_GAP:g})",
            f"\t\t\t(thermal_bridge_width {THERMAL_BRIDGE:g})",
            "\t\t\t(island_removal_mode 0)",
            "\t\t)",
            polygon(points),
            "\t)",
        ]
    )


def antenna_keepout(points):
    """No track, via or pour in the antenna volume. Pads stay allowed: the strip
    is deliberately narrower than the XIAO's own castellated pads."""
    name = f"{NAME_PREFIX}KEEPOUT_ANTENNA"
    return "\n".join(
        [
            "\t(zone",
            '\t\t(layers "F.Cu" "B.Cu")',
            f'\t\t(uuid "{stable_uuid(name)}")',
            f'\t\t(name "{name}")',
            "\t\t(hatch edge 0.5)",
            "\t\t(connect_pads",
            "\t\t\t(clearance 0)",
            "\t\t)",
            f"\t\t(min_thickness {MIN_THICKNESS:g})",
            "\t\t(keepout",
            "\t\t\t(tracks not_allowed)",
            "\t\t\t(vias not_allowed)",
            "\t\t\t(pads allowed)",
            "\t\t\t(copperpour not_allowed)",
            "\t\t\t(footprints allowed)",
            "\t\t)",
            "\t\t(placement",
            "\t\t\t(enabled no)",
            '\t\t\t(sheetname "")',
            "\t\t)",
            "\t\t(fill",
            f"\t\t\t(thermal_gap {THERMAL_GAP:g})",
            f"\t\t\t(thermal_bridge_width {THERMAL_BRIDGE:g})",
            "\t\t\t(island_removal_mode 0)",
            "\t\t)",
            polygon(points),
            "\t)",
        ]
    )


def main():
    strip_only = "--strip" in sys.argv
    # --no-pours takes the two ground planes off and leaves everything else
    # standing: tracks, vias and any rule area. --strip is the other thing
    # entirely - it clears the copper as well, to hand route_board.py a blank
    # board. Reversible either way: a plain run pours them back.
    no_pours = "--no-pours" in sys.argv

    with open(BOARD_PATH, "r", encoding="utf-8") as handle:
        text = handle.read()

    text, removed = strip_generated_zones(text)
    print(f"removed {removed} previously generated zones")

    if strip_only:
        # Hand the pcbnew scripts a board with no copper on it. Deleting tracks
        # through `BOARD.Remove()` leaves this KiCad build handing back
        # undowncast swig pointers for everything afterwards - even
        # `FOOTPRINT.Pads()` stops working - so the copper comes off here, as
        # text, and route_board.py starts from a clean board every time.
        for tag in ("segment", "arc", "via"):
            text, gone = strip_blocks(text, tag)
            if gone:
                print(f"removed {gone} {tag} blocks")
        with open(BOARD_PATH, "w", encoding="utf-8") as handle:
            handle.write(text)
        print("stripped; the board now carries no tracks, vias or zones")
        return

    require_gnd(text)

    inset = EDGE_KEEPOUT
    pour_points = [
        (BOARD_L + inset, BOARD_T + inset),
        (BOARD_R - inset, BOARD_T + inset),
        (BOARD_R - inset, BOARD_B - inset),
        (BOARD_L + inset, BOARD_B - inset),
    ]
    blocks = [] if no_pours else [
        ground_pour("B.Cu", pour_points),
        ground_pour("F.Cu", pour_points),
    ]
    if ANTENNA_RULE_AREA is not None:
        x1, y1, x2, y2 = ANTENNA_RULE_AREA
        blocks.append(antenna_keepout([(x1, y1), (x2, y1), (x2, y2), (x1, y2)]))

    closing = text.rstrip()
    if not closing.endswith(")"):
        sys.exit("board file does not end with a closing paren")
    body = closing[:-1].rstrip("\n")
    tail = ("\n" + "\n".join(blocks)) if blocks else ""
    text = body + tail + "\n)\n"

    with open(BOARD_PATH, "w", encoding="utf-8") as handle:
        handle.write(text)

    if no_pours:
        print("wrote %d zones. NO GROUND PLANE ON EITHER FACE - every GND pad is"
              % len(blocks))
        print("now connected only by whatever track reaches it.")
    else:
        print(f"wrote {len(blocks)} zones: 2 ground pours"
              + (" and 1 antenna keep-out" if ANTENNA_RULE_AREA else ""))
    print("zones are unfilled; scripts/verify.sh fills them")


if __name__ == "__main__":
    main()
