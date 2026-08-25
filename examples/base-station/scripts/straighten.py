"""Take the saw teeth out of finished routing, using the router's own rules.

    <KiCad>/bin/python.exe hardware/base-station/scripts/straighten.py [--dry-run]

A grid search turns by stepping - right, down, right, down - and mitring each of
those corners decorates the staircase instead of removing it. Half the segments
on the routed board are shorter than 0.6 mm and 155 of them are a single 0.1 mm
grid step. What should be one line is a shiver of them.

THE RULE: if a track turns, the turn is ONE 45 degree diagonal.

WHY IT RUNS AFTER ROUTING AND NOT DURING
Straightening a net as it is routed was tried and it broke the board: a diagonal
cuts across a corridor that an L-shaped path would have left open, so each net
straightened early took space the later ones needed. Five pads finished
unreachable. Afterwards, every net is already placed and there is nothing left to
starve - a net can only be straightened into space that is genuinely free.

WHY IT USES THE ROUTER'S OCCUPANCY GRID AND NOT ITS OWN GEOMETRY
Three earlier attempts measured clearance themselves, on the copper, and each
produced a board with shorts in it - 39, 39 and 41 DRC violations. Reimplementing
DRC is not a small job and getting it 95 per cent right is worthless. The grid in
route_board already encodes every clearance correctly; it is what produced a
DRC-clean board in the first place. So this rebuilds that grid, minus the net
being worked on, and asks it the same question the search asks.

The grid is rebuilt once per net. That is 28 rebuilds and it costs about a
minute - against twenty for a re-route.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(HERE))), "lib")
if LIB not in sys.path:
    sys.path.insert(0, LIB)

import pcbnew                                   # noqa: E402
import route_board as rb                        # noqa: E402
import stitching                                # noqa: E402

BOARD_PATH = rb.BOARD_PATH
GND = rb.GND_NET


def sign(value):
    return (value > 0) - (value < 0)


# --- the board as plain numbers --------------------------------------------

def read_geometry(board):
    """Every track and via on the router's grid. See lib/stitching.py."""
    return stitching.read_geometry(rb, board)


def cells_on(start, end):
    """Grid cells a straight or 45 degree run covers. See lib/stitching.py."""
    return stitching.cells_on(start, end)


def build_occupancy(pads, tracks, vias, skip_net):
    """The router's grid with every net's copper on it. See lib/stitching.py.

    skip_net takes one net name, a collection of them, or None. Leaving a net
    off the grid is the same thing as ripping it up, as far as the search can
    tell, and it does not need board.Remove() - which poisons every later read
    of the board on KiCad 10.0.3. So a trial route costs nothing.
    """
    return stitching.build_occupancy(rb, pads, tracks, vias, skip_net)


# --- chains -----------------------------------------------------------------

def chains(tracks, net, layer, fixed):
    """Unbranched runs of one net on one layer, as ordered cell lists.

    A run ends at a via, a pad, or wherever three ends meet. Those points do not
    move: everything else in the chain is the search's stepping and is free to be
    redrawn.
    """
    # Members come back as the segments themselves, not as positions in the
    # list. Returning indices was tried and it was wrong in a way that took a
    # while to see: removing one chain shifts every index after it, so the
    # second chain of a net deleted whichever segments had slid into its old
    # positions. The board came back with 44 dangling ends and 34 broken nets.
    mine = [t for t in tracks if t[0] == net and t[1] == layer]
    at = {}
    for segment in mine:
        at.setdefault(segment[2], []).append(segment)
        at.setdefault(segment[3], []).append(segment)

    seen = set()
    out = []
    for segment in mine:
        if id(segment) in seen:
            continue
        points = [segment[2], segment[3]]
        members = [segment]
        seen.add(id(segment))
        for side in (0, 1):
            while True:
                tip = points[0] if side == 0 else points[-1]
                if tip in fixed or len(at.get(tip, [])) != 2:
                    break
                nxt = [s for s in at[tip] if id(s) not in seen]
                if len(nxt) != 1:
                    break
                step = nxt[0]
                seen.add(id(step))
                members.append(step)
                far = step[3] if step[2] == tip else step[2]
                if side == 0:
                    points.insert(0, far)
                else:
                    points.append(far)
        out.append((points, members))
    return out


# --- straightening ----------------------------------------------------------

def line_clear(occ, net, layer, start, end, extra):
    """Every cell on this run is free or already ours - the search's own test."""
    c1, r1 = start
    c2, r2 = end
    steps = max(abs(c2 - c1), abs(r2 - r1))
    if steps == 0:
        return True
    if abs(c2 - c1) not in (0, steps) or abs(r2 - r1) not in (0, steps):
        return False
    for col, row in cells_on(start, end):
        if not (0 <= col < rb.COLS and 0 <= row < rb.ROWS):
            return False
        if not rb.cell_free(occ, net, layer, col, row, extra):
            return False
        owner = occ.get(layer, col, row)
        if owner == "" or (owner is not None and owner != net):
            return False
    return True


def monotone_runs(points):
    """Split a chain wherever it doubles back; each piece is one staircase."""
    runs, start, sc, sr = [], 0, 0, 0
    for i in range(len(points) - 1):
        dc = sign(points[i + 1][0] - points[i][0])
        dr = sign(points[i + 1][1] - points[i][1])
        if (dc and sc and dc != sc) or (dr and sr and dr != sr):
            runs.append(points[start:i + 1])
            start, sc, sr = i, dc, dr
            continue
        sc, sr = sc or dc, sr or dr
    runs.append(points[start:])
    return [run for run in runs if len(run) > 1]


def straighten_chain(points, layer, net, occ, extra):
    """One straight run and one diagonal per staircase, where they fit."""
    out = [points[0]]
    for run in monotone_runs(points):
        a, b = run[0], run[-1]
        dc, dr = b[0] - a[0], b[1] - a[1]
        diagonal = min(abs(dc), abs(dr))
        corners = []
        if dc and dr and abs(dc) != abs(dr):
            if abs(dc) > abs(dr):
                corners = [(b[0] - sign(dc) * diagonal, a[1]),
                           (a[0] + sign(dc) * diagonal, b[1])]
            else:
                corners = [(a[0], b[1] - sign(dr) * diagonal),
                           (b[0], a[1] + sign(dr) * diagonal)]

        taken = None
        if not corners:
            if line_clear(occ, net, layer, a, b, extra):
                taken = [b]
        else:
            for corner in corners:
                if (line_clear(occ, net, layer, a, corner, extra)
                        and line_clear(occ, net, layer, corner, b, extra)):
                    taken = [corner, b]
                    break
        out.extend(taken if taken is not None else run[1:])
    return out


def main():
    dry = "--dry-run" in sys.argv
    board = pcbnew.LoadBoard(BOARD_PATH)
    pads = rb.collect_pads(board)
    tracks, vias, exact = read_geometry(board)

    fixed = {(col, row) for _net, col, row in vias}
    for pad in pads:
        fixed.add((rb.to_col(pad["x"]), rb.to_row(pad["y"])))

    before = len([t for t in tracks if t[0] != GND])
    nets = sorted({t[0] for t in tracks if t[0] and t[0] != GND})
    report = []

    for net in nets:
        extra = int(round((rb.net_clearance(net) - rb.CLEARANCE) / rb.GRID))
        occ = build_occupancy(pads, tracks, vias, skip_net=net)
        for layer in rb.LAYERS:
            for points, members in chains(tracks, net, layer, fixed):
                if len(points) < 3:
                    continue
                pulled = straighten_chain(points, layer, net, occ, extra)
                if len(pulled) >= len(points):
                    continue
                # Swap this chain for the straightened one, in place, so the
                # next net is built against what this one actually occupies.
                for segment in members:
                    tracks.remove(segment)
                for start, end in zip(pulled, pulled[1:]):
                    tracks.append((net, layer, start, end))
                report.append("%-12s %s  %d segments -> %d"
                              % (net, "top" if layer == pcbnew.F_Cu else "bot",
                                 len(points) - 1, len(pulled) - 1))
                occ = build_occupancy(pads, tracks, vias, skip_net=net)

    after = len([t for t in tracks if t[0] != GND])
    for line in report[:30]:
        print("  " + line)
    if len(report) > 30:
        print("  ... and %d more chains" % (len(report) - 30))
    print("chains straightened  %d" % len(report))
    print("signal segments      %d -> %d" % (before, after))

    if dry:
        print("dry run; board not saved")
        return 0
    if not report:
        print("nothing to do")
        return 0

    # One batch of edits at the end: board.Remove() followed by another read of
    # the board poisons the swig layer, so the board is read once and written
    # once.
    old = [item for item in board.GetTracks()
           if item.GetClass() == "PCB_TRACK" and item.GetNetname() != GND]
    def place(at):
        """Back to millimetres, at the original position where there was one."""
        if at in exact:
            return rb.point(*exact[at])
        return rb.point(rb.to_x(at[0]), rb.to_y(at[1]))

    for net, layer, start, end in tracks:
        if net == GND:
            continue
        track = pcbnew.PCB_TRACK(board)
        track.SetStart(place(start))
        track.SetEnd(place(end))
        track.SetWidth(rb.mm(rb.net_width(net)))
        track.SetLayer(layer)
        track.SetNetCode(board.FindNet(net).GetNetCode())
        board.Add(track)
    for item in old:
        board.Remove(item)

    pcbnew.SaveBoard(BOARD_PATH, board)
    print("saved", BOARD_PATH)
    print("next: scripts/zones.py, then scripts/verify.sh")
    return 0


if __name__ == "__main__":
    sys.exit(main())
