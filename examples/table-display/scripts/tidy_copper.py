"""Remove named pieces of copper that connect nothing, and only those.

    <KiCad>/bin/python.exe hardware/table-display/scripts/tidy_copper.py --dry-run
    <KiCad>/bin/python.exe hardware/table-display/scripts/tidy_copper.py

Routing by hand leaves crumbs: a via that ended up with copper on one layer
only, a track fourteen micrometres long left behind by a click. None of them
breaks a connection and all of them are reported by DRC, which makes the real
findings harder to see.

WHY EACH ONE IS NAMED, and nothing is searched for
route_board.prune_dangling() is the general version of this and it is switched
off, because three attempts to make its geometric test safe each took live
copper with it - 56 tracks deleted and 10 nets broken on the worst run. A pass
that decides for itself what is unused is not trustworthy yet. These are named
from a DRC report and each one is checked to match exactly one piece of copper
before anything is written, so the worst case is that it refuses.

WHY IT IS TEXT AND NOT pcbnew
BOARD.Remove() on KiCad 10.0.3 leaves the swig layer holding freed memory, and
what is saved afterwards is not reliably what was read.
"""

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
PROJECT = os.path.dirname(HERE)
BOARD_PATH = os.path.join(PROJECT, "table-display.kicad_pcb")

# (kind, start, end, why). A via has one point; a track has two. "track" is
# spelled `segment` in the file - the tag and the thing have different names.
#
# Every one of these was read off `kicad-cli pcb drc` and then checked with the
# board open: for each end, what else on the same net holds that point. All
# three are held, or hold nothing at all.
DOOMED = [
    # Three B.Cu tracks meet at this point and there is no front copper here at
    # all, which is what "connected on only one layer" means. The three tracks
    # stay joined without it.
    ("via", (127.450, 91.540), None,
     "EPD_3V3 via with copper on the back only"),
    # 14 micrometres long. One end sits on real copper, the other end holds
    # nothing - not a track, not a pad, not a pour.
    ("track", (129.320, 90.390), (129.310, 90.400),
     "BOOST_SW nub"),
    ("track", (120.420, 111.110), (120.410, 111.120),
     "BAT_SENSE_EN nub"),
    # The nub was on the end of a short spur, so taking the nub off just moves
    # the dangling end back one piece. These are those spurs. Each hangs off a
    # point where two real tracks meet, so the net is whole without them, and
    # each one's far end is where the nub used to be - which holds nothing.
    ("track", (129.510, 90.390), (129.320, 90.390),
     "BOOST_SW spur"),
    ("track", (120.490, 111.110), (120.420, 111.110),
     "BAT_SENSE_EN spur"),
]

TAG = {"via": "via", "track": "segment"}
TOLERANCE = 0.002    # mm; trailing zeros are stripped in the file


def blocks(text, tag):
    """Every top-level (tag ...) block, as (start, end) offsets."""
    out = []
    for match in re.finditer(r"\n\t\(%s\b" % tag, text):
        depth, i = 0, match.start() + 1
        while i < len(text):
            if text[i] == "(":
                depth += 1
            elif text[i] == ")":
                depth -= 1
                if depth == 0:
                    break
            i += 1
        out.append((match.start() + 1, i + 1))
    return out


def points(body):
    return [(float(a), float(b))
            for a, b in re.findall(r"\((?:at|start|end) ([-\d.]+) ([-\d.]+)\)", body)]


def near(a, b):
    return abs(a[0] - b[0]) < TOLERANCE and abs(a[1] - b[1]) < TOLERANCE


def main():
    dry = "--dry-run" in sys.argv

    with open(BOARD_PATH, encoding="utf-8", newline="") as handle:
        text = handle.read()

    cuts = []
    for kind, start, end, why in DOOMED:
        wanted = [start] if end is None else [start, end]
        hits = []
        for a, b in blocks(text, TAG[kind]):
            body = text[a:b]
            got = points(body)
            if len(got) != len(wanted):
                continue
            if all(near(g, w) for g, w in zip(got, wanted)):
                hits.append((a, b, body))
        if not hits:
            # Already gone. The list is a record of what this board needed
            # taking off it, so a second run has to be a no-op rather than a
            # failure - the entries do not disappear once they are used.
            print("  %-28s already gone" % why)
            continue
        if len(hits) > 1:
            print("REFUSING: %s matched %d pieces of copper, expected 1"
                  % (why, len(hits)))
            return 2
        a, b, body = hits[0]
        net = re.search(r'\(net "([^"]*)"\)', body)
        print("  %-28s %s  net %s  %d characters"
              % (why, kind, net.group(1) if net else "?", b - a))
        cuts.append((a, b))

    if dry:
        print("dry run; board not saved")
        return 0

    for a, b in sorted(cuts, reverse=True):
        text = text[:a] + text[b:]

    with open(BOARD_PATH, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)
    print("removed %d pieces of copper" % len(cuts))
    print("saved", BOARD_PATH)
    print("refill the pours: kicad-cli pcb drc --refill-zones --save-board")
    return 0


if __name__ == "__main__":
    sys.exit(main())
