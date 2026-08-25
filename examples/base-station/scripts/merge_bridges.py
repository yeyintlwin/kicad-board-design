"""Merge crossings that should have been one bridge, on a board already routed.

    <KiCad>/bin/python.exe hardware/base-station/scripts/merge_bridges.py [--dry-run]

ONE BRIDGE OVER PARALLEL RIVERS
When a track has to get past four others running side by side, it should dive
once, run underneath all four, and surface once - not dive and surface four
times. The search does not always see that, because at the moment it decides it
is looking at one obstacle rather than at the row.

This pass looks at the finished board instead, where the whole row is visible.
Where two crossings of the same net are separated by a short hop on the top
layer, it deletes the two vias in the middle and moves that hop down: one bridge
where there were two. Repeated to a fixed point, a row of four crossings
collapses into one.

WHY IT IS A SEPARATE PASS AND NOT A ROUTER CHANGE
Because it takes seconds and the router takes twenty minutes. Re-routing the
whole board to find out whether a cost constant is right is the wrong loop to be
in - the routing was not what needed fixing. This reads the board, edits the
copper in place, and can be run again immediately with a different threshold.

Raising the router's price for a via was the other candidate fix and was tried:
the arithmetic says a via has to cost more than 133 before one long bridge beats
four short ones, against the 25 it charges now. It was reverted. Two mechanisms
for one problem is worse than one, and this is the mechanism that can be
measured in under a second - the price could only be judged by re-routing the
whole board, which is the loop this pass exists to get out of.

WHAT IT WILL NOT DO
  - merge across anything but a plain chain of top-layer segments;
  - lay bottom copper where another net's bottom copper already is;
  - merge over a gap longer than MERGE_GAP, because two obstacles far apart
    should have two bridges and the plane between them left intact.
"""

import os
import sys

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

PROJECT = os.path.dirname(HERE)
BOARD_PATH = os.path.join(PROJECT, "base-station.kicad_pcb")

GND_NET = "GND"

# The longest top-layer hop worth swallowing. Above this the two crossings are
# genuinely separate and the ground between them is worth keeping: the whole
# point of the layer policy is that the plane stays whole, and a bridge is a slot
# in it. 6 mm covers a row of obstacles at any pitch this board uses and stops
# well short of joining crossings at opposite ends of a block.
MERGE_GAP = 6.0

# Two points are the same point below this. The router works on a 0.1 mm grid and
# writes nanometres, so anything that met exactly still meets exactly; this is
# only here so a rounding step cannot silently break the chain.
TOUCH = 1000            # nanometres


def key(point):
    return (int(point.x), int(point.y))


def near(a, b):
    return abs(a[0] - b[0]) <= TOUCH and abs(a[1] - b[1]) <= TOUCH


def collect(board):
    """Tracks and vias, per net, indexed by the points they meet at."""
    nets = {}
    for item in board.GetTracks():
        name = item.GetNetname()
        if not name:
            continue
        entry = nets.setdefault(name, {"tracks": [], "vias": [], "at": {}})
        if item.GetClass() == "PCB_VIA":
            entry["vias"].append(item)
            entry["at"].setdefault(key(item.GetPosition()), []).append(item)
        else:
            entry["tracks"].append(item)
            for end in (item.GetStart(), item.GetEnd()):
                entry["at"].setdefault(key(end), []).append(item)
    return nets


def top_chain(entry, start_via):
    """Walk the top-layer segments leading away from one via.

    Returns (segments, length_mm, end_via) when the walk arrives at another via
    of the same net through an unbranched chain, and None otherwise. Unbranched
    matters: if the chain forks, the piece is carrying more than this crossing's
    traffic and moving it down would take the branch with it.
    """
    # swig wrappers are neither hashable nor reliably comparable, so identity is
    # tracked by id() and membership by `is` rather than by `in`.
    here = key(start_via.GetPosition())
    chain, chain_ids, total = [], set(), 0.0
    guard = 0
    while True:
        guard += 1
        if guard > 200:
            return None
        touching = entry["at"].get(here, [])
        # What leaves this point on the top layer, other than what we arrived on.
        options = [t for t in touching
                   if t.GetClass() == "PCB_TRACK"
                   and t.GetLayer() == pcbnew.F_Cu
                   and id(t) not in chain_ids]
        if len(options) != 1:
            return None
        segment = options[0]
        chain.append(segment)
        chain_ids.add(id(segment))
        total += pcbnew.ToMM(segment.GetLength())
        if total > MERGE_GAP:
            return None
        far = key(segment.GetEnd())
        if near(far, here):
            far = key(segment.GetStart())
        here = far
        for via in entry["vias"]:
            if near(key(via.GetPosition()), here) and via is not start_via:
                return chain, total, via
        # Not a via: carry on only if exactly one more top segment continues.
        onward = [t for t in entry["at"].get(here, [])
                  if t.GetClass() == "PCB_TRACK" and id(t) not in chain_ids]
        if len(onward) != 1 or onward[0].GetLayer() != pcbnew.F_Cu:
            return None


def segment_distance(a1, a2, b1, b2):
    """Closest approach between two line segments, in KiCad's nanometres."""
    def dot(u, v):
        return u[0] * v[0] + u[1] * v[1]

    def sub(u, v):
        return (u[0] - v[0], u[1] - v[1])

    def point_to_segment(p, s, e):
        d = sub(e, s)
        length2 = dot(d, d)
        if not length2:
            return (dot(sub(p, s), sub(p, s))) ** 0.5
        t = max(0.0, min(1.0, dot(sub(p, s), d) / float(length2)))
        near_point = (s[0] + d[0] * t, s[1] + d[1] * t)
        gap = sub(p, near_point)
        return dot(gap, gap) ** 0.5

    return min(point_to_segment(a1, b1, b2), point_to_segment(a2, b1, b2),
               point_to_segment(b1, a1, a2), point_to_segment(b2, a1, a2))


def bottom_is_clear(board, start, end, width, net_code):
    """Is there room on the bottom layer for a track along this line?

    The bottom layer is a ground pour and almost nothing else, so this is nearly
    always yes - but "nearly" is not a thing to assume about copper.

    Measured as a real distance between segments. A bounding-box test was tried
    first and rejected eight perfectly good moves: a diagonal 45 degree segment
    has a box far larger than the copper in it, so two tracks that pass 2 mm
    apart look as though they overlap.
    """
    settings = board.GetDesignSettings()
    clearance = settings.m_MinClearance
    a1, a2 = (start.x, start.y), (end.x, end.y)
    for other in board.GetTracks():
        if other.GetNetCode() == net_code:
            continue
        if other.GetClass() == "PCB_VIA":
            # A via's width depends on which layer is being asked about, and
            # KiCad 10 asserts if the question is put without one.
            position = other.GetPosition()
            gap = segment_distance(a1, a2, (position.x, position.y),
                                   (position.x, position.y))
            if gap < clearance + (width + other.GetWidth(pcbnew.B_Cu)) / 2.0:
                return False
            continue
        if other.GetLayer() != pcbnew.B_Cu:
            continue
        b1 = (other.GetStart().x, other.GetStart().y)
        b2 = (other.GetEnd().x, other.GetEnd().y)
        if segment_distance(a1, a2, b1, b2) < clearance + (width + other.GetWidth()) / 2.0:
            return False
    return True


def plan(board):
    """Work out every merge before touching anything.

    The board is read once and the whole plan is computed in Python. That is not
    tidiness: board.Remove() followed by another board.GetTracks() returns a bare
    SwigPyObject on KiCad 10.0.3 and the second pass dies. So there is exactly one
    pass over the board, then one batch of edits, then a save.

    Doing it in one pass is also enough. A row of four crossings has three gaps
    between them; marking all three at once collapses the row in a single step,
    with no need to re-examine anything.
    """
    nets = collect(board)
    merges = []

    for name in sorted(nets):
        if name == GND_NET:
            continue
        entry = nets[name]

        def dives(via):
            """Does a bottom-layer track start at this via?"""
            at = key(via.GetPosition())
            for item in entry["at"].get(at, []):
                if item.GetClass() != "PCB_TRACK":
                    continue
                if item.GetLayer() != pcbnew.B_Cu:
                    continue
                if near(key(item.GetStart()), at) or near(key(item.GetEnd()), at):
                    return True
            return False

        seen_pairs = set()
        for via in entry["vias"]:
            if not dives(via):
                continue
            walked = top_chain(entry, via)
            if walked is None:
                continue
            chain, gap, other = walked
            if not dives(other):
                continue
            pair = tuple(sorted((key(via.GetPosition()),
                                 key(other.GetPosition()))))
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            merges.append((name, gap, chain, via, other))
    return merges


def main():
    global MERGE_GAP
    dry = "--dry-run" in sys.argv
    for arg in sys.argv[1:]:
        if arg.startswith("--gap="):
            MERGE_GAP = float(arg.split("=", 1)[1])
    print("merge gap %.1f mm" % MERGE_GAP)
    board = pcbnew.LoadBoard(BOARD_PATH)

    def census():
        vias = sum(1 for t in board.GetTracks()
                   if t.GetClass() == "PCB_VIA" and t.GetNetname() != "GND")
        bottom = sum(pcbnew.ToMM(t.GetLength()) for t in board.GetTracks()
                     if t.GetClass() == "PCB_TRACK" and t.GetLayer() == pcbnew.B_Cu)
        top = sum(pcbnew.ToMM(t.GetLength()) for t in board.GetTracks()
                  if t.GetClass() == "PCB_TRACK" and t.GetLayer() == pcbnew.F_Cu)
        return vias, top, bottom

    before = census()
    merges = plan(board)

    report, blocked = [], []
    add, drop = [], []
    for name, gap, chain, via, other in merges:
        # All of it or none of it. Moving part of a chain down and removing the
        # vias anyway would leave the net in two pieces - which is what happened
        # the first time this ran: eight segments had nowhere to go and their
        # vias were deleted regardless.
        planned = []
        for segment in chain:
            if not bottom_is_clear(board, segment.GetStart(), segment.GetEnd(),
                                   segment.GetWidth(), segment.GetNetCode()):
                planned = None
                break
            copy = pcbnew.PCB_TRACK(board)
            copy.SetStart(segment.GetStart())
            copy.SetEnd(segment.GetEnd())
            copy.SetWidth(segment.GetWidth())
            copy.SetLayer(pcbnew.B_Cu)
            copy.SetNetCode(segment.GetNetCode())
            planned.append(copy)
        if planned is None:
            blocked.append("%-12s %5.2f mm hop has no room underneath, left alone"
                           % (name, gap))
            continue
        add.extend(planned)
        drop.extend(chain)
        drop.append(via)
        drop.append(other)
        report.append("%-12s %5.2f mm hop moved under, 2 vias removed"
                      % (name, gap))

    for item in add:
        board.Add(item)
    for item in drop:
        board.Remove(item)

    after = census()
    for line in report:
        print("  " + line)
    for line in blocked:
        print("  " + line)
    print("signal vias  %d -> %d" % (before[0], after[0]))
    print("top copper   %.0f -> %.0f mm" % (before[1], after[1]))
    print("bottom       %.0f -> %.0f mm" % (before[2], after[2]))

    if dry:
        print("dry run; board not saved")
        return 0
    pcbnew.SaveBoard(BOARD_PATH, board)
    print("saved", BOARD_PATH)
    print("next: scripts/zones.py, then scripts/verify.sh")
    return 0


if __name__ == "__main__":
    sys.exit(main())
