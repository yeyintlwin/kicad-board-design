"""Route one group, shortest connection first, in one command.

    <KiCad>/bin/python.exe scripts/route_group.py "DC IN + PROTECT"
    <KiCad>/bin/python.exe scripts/route_group.py "DC IN + PROTECT" --keep
    <KiCad>/bin/python.exe scripts/route_group.py "DC IN + PROTECT" --dry-run
    <KiCad>/bin/python.exe scripts/route_group.py "DC IN + PROTECT" --dry-run \
        --set DIAGONAL_PENALTY=1.7 --set PAD_ESCAPE=0.5

TRYING A NUMBER WITHOUT SPENDING THE BOARD
--dry-run routes the whole group in memory and reports the shape it got, and
writes nothing. It does not rip anything either: the group's nets are simply left
off the occupancy grid, which is the same thing as ripping them as far as the
search can tell, and it avoids board.Remove() entirely.

--set overrides any constant in route_board for that one run. So a question like
"what does a diagonal have to cost before the router stops drawing sweeping cuts"
is answered by running the group four times in a row and reading the table, not
by editing a file, re-routing, and remembering what the value used to be. The
constants stay in route_board where they are documented; --set only borrows them.

WHAT THE REPORT SAYS
Per connection: how much of it is straight, how much is at 45 degrees, how long
the longest and shortest 45 degree cut is, and how many vias it cost. Those are
the numbers the rules are written in, so they are the numbers to read.

THE ORDER, AND WHY
Shortest first, then progressively longer. Each connection avoids everything
already drawn. When one cannot be drawn on the top layer at all, it goes down to
the other side and comes back up.

The reason is not tidiness. A short connection has the fewest ways to go wrong
and takes the least room, so routing it first costs the ones after it almost
nothing - while a long one routed early lies across the block and every short one
then has to go round it. The order is the cheapest decision on the board and it
is free to make.

Everything in the group is ripped up first unless --keep is given, so the result
is a pure function of the placement and the rules. Re-running it twice gives the
same board.

GND IS NOT HERE. It is poured on both layers and stitched at the end.
"""

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import pcbnew                                   # noqa: E402
import route_board as rb                        # noqa: E402
import straighten                               # noqa: E402

# A 30-link block takes minutes and Python block-buffers stdout when it is
# redirected, so without this the run says nothing at all until it is over -
# no way to tell a slow search from a hung one. Every row is flushed as it is
# decided.
_print = print


def print(*args, **kwargs):                     # noqa: A001
    kwargs.setdefault("flush", True)
    return _print(*args, **kwargs)

BOARD_PATH = rb.BOARD_PATH
GND = rb.GND_NET


def block_box(name):
    """A block's rectangle, as left, top, right, bottom in millimetres."""
    for entry in rb.place_board.BLOCKS:
        if entry[0] == name:
            _n, x, y, w, h, _members = entry
            return x, y, x + w, y + h
    raise SystemExit("no block called %r" % name)


def block_of():
    names = {}
    for name, _x, _y, _w, _h, members in rb.place_board.BLOCKS:
        # entry[0] rather than a fixed unpack: a member may carry a fifth field
        # naming the side of the board it is fitted on.
        for entry in members:
            names[entry[0]] = name
    return names


def pad_key(pad):
    """What identifies a pad. NOT its reference.

    A reference is `<footprint>.<pad number>` and pad numbers repeat: a SOT-223
    regulator has its tab numbered 2 as well as its middle pin, so U2 has two
    pads both called `U2.2`, 6.3 mm apart and both on +3V3. They are two pieces
    of copper and the board needs a track between them.

    Keyed on the reference, the union-find treated them as one node, declared
    them already joined, and skipped the link - which would have left the tab
    connected to nothing but the pour and reported the block as finished.
    """
    return pad["ref"], round(pad["x"], 4), round(pad["y"], 4)


def label_duplicates(pads):
    """Give repeated references a suffix, so a report can tell them apart."""
    seen = {}
    for pad in pads:
        seen.setdefault(pad["ref"], []).append(pad)
    for ref, group in seen.items():
        for i, pad in enumerate(group):
            pad["label"] = ref if len(group) == 1 else "%s#%d" % (ref, i + 1)


def links(pads, block):
    """Every pad pair in a group that shares a net, closest first.

    A net with three pads in the group appears twice: the two shortest pairs are
    enough to join all three, and the third pair is dropped once its two ends are
    already on the same tree.
    """
    names = block_of()
    here = [p for p in pads
            if names.get(p["ref"].split(".")[0]) == block
            and p["net"] and p["net"] != GND
            and not p["net"].startswith("unconnected-")]
    label_duplicates(here)
    by_net = {}
    for pad in here:
        by_net.setdefault(pad["net"], []).append(pad)

    out = []
    for net, group in by_net.items():
        for i in range(len(group)):
            for j in range(i + 1, len(group)):
                a, b = group[i], group[j]
                out.append((math.hypot(a["x"] - b["x"], a["y"] - b["y"]),
                            net, a, b))
    return sorted(out, key=lambda row: row[0])


class Joined(object):
    """Which pads are already on the same piece of copper, and where that is.

    A THIRD PAD JOINS THE NET, NOT THE PAD IT WAS PAIRED WITH. The links are
    listed pad to pad, which is the right way to decide the ORDER, and the wrong
    way to route the third one: once F1.2 and Q1.2 are joined, D1.1 does not have
    to reach Q1.2 - it has to reach the copper, and the copper now runs most of
    the way across the block. Routing it to the pad instead sent it 21 mm to a
    point it could have met at 6, and when the block filled up it failed
    outright.

    So each component carries the cells it occupies: its pads to begin with, and
    everything emit() lays as it grows. The search is then given the whole of one
    component as its starts and the whole of the other as its goals, and it
    picks the closest pair itself.
    """

    def __init__(self):
        self.parent = {}
        self.cells = {}
        # Pad cells only, kept apart from the copper the component grows. A 45
        # degree run may end short at a PAD, where the geometry can be tight and
        # there is one position to reach; it may not end short at the net's own
        # track, which can be met anywhere along its length. Keeping the two
        # sets apart is what lets the search be told which is which.
        self.pads = {}

    def find(self, ref):
        self.parent.setdefault(ref, ref)
        while self.parent[ref] != ref:
            self.parent[ref] = self.parent[self.parent[ref]]
            ref = self.parent[ref]
        return ref

    def hold(self, ref, cells):
        """Seed a pad's own component with its own cells."""
        root = self.find(ref)
        self.cells.setdefault(root, set()).update(cells)
        self.pads.setdefault(root, set()).update(cells)

    def copper(self, ref):
        return self.cells.setdefault(self.find(ref), set())

    def pad_cells(self, ref):
        return self.pads.setdefault(self.find(ref), set())

    def joined(self, a, b):
        return self.find(a) == self.find(b)

    def union(self, a, b, laid=()):
        ra, rb_ = self.find(a), self.find(b)
        if ra == rb_:
            return False
        merged = self.cells.pop(ra, set()) | self.cells.pop(rb_, set()) | set(laid)
        pads = self.pads.pop(ra, set()) | self.pads.pop(rb_, set())
        self.parent[rb_] = ra
        self.cells[ra] = merged
        self.pads[ra] = pads
        return True


def shape_of(segments):
    """Split a routed path into its straight runs and its 45 degree cuts.

    The rules are written in these two numbers, so the report is too. A cut that
    is 8 mm long is a sweeping diagonal; a cut that is 0.3 mm long is a sliver
    left over from the grid; the shape being aimed at has long straights and
    small cuts, the way a coil does.
    """
    straight, diagonal = [], []
    for (_layer, c1, r1), (_l2, c2, r2) in segments:
        dx = rb.to_x(c2) - rb.to_x(c1)
        dy = rb.to_y(r2) - rb.to_y(r1)
        length = math.hypot(dx, dy)
        (diagonal if (dx and dy) else straight).append(length)
    return straight, diagonal


def overrides(argv):
    """--set NAME=VALUE, applied to route_board for this run only."""
    changed = {}
    for i, arg in enumerate(argv):
        if arg.startswith("--set="):
            body = arg[len("--set="):]
        elif arg == "--set":
            # By position. Looking the argument up with argv.index() finds the
            # first "--set" every time, so a second override silently re-read the
            # first one's value.
            body = argv[i + 1]
        else:
            continue
        name, _, value = body.partition("=")
        if not hasattr(rb, name):
            raise SystemExit("route_board has no constant %r" % name)
        current = getattr(rb, name)
        if isinstance(current, bool):
            # bool("False") is True, which would turn every attempt to switch a
            # flag off into an attempt to switch it on.
            parsed = value.strip().lower() in ("1", "true", "yes", "on")
        else:
            parsed = type(current)(value)
        setattr(rb, name, parsed)
        changed[name] = (current, getattr(rb, name))
    if changed:
        # MIN_DIAGONAL is read once at import into a step count, so setting it
        # alone would change the documentation and not the search.
        rb.MIN_DIAGONAL_STEPS = max(1, int(round(
            rb.MIN_DIAGONAL / rb.DIAGONAL_STEP_MM)))
    return changed


def main():
    block = None
    skip_next = False
    for arg in sys.argv[1:]:
        if skip_next:
            skip_next = False
            continue
        if arg == "--set":
            skip_next = True
            continue
        if not arg.startswith("--"):
            block = arg
    if block is None:
        print("usage: route_group.py \"<group name>\" "
              "[--keep] [--dry-run] [--set NAME=VALUE]")
        return 2

    dry = "--dry-run" in sys.argv
    changed = overrides(sys.argv[1:])
    for name, (was, now) in sorted(changed.items()):
        print("  %s %s -> %s" % (name, was, now))

    board = pcbnew.LoadBoard(BOARD_PATH)
    pads = rb.collect_pads(board)
    rows = links(pads, block)
    if not rows:
        print("no connections in %r" % block)
        return 1

    nets = sorted({row[1] for row in rows})
    if "--keep" in sys.argv:
        off_grid = frozenset()
    elif dry:
        # Nothing is deleted for a trial. The group's nets are left off the grid,
        # which is what ripping them would have achieved, and the board on disk
        # is never opened for writing.
        off_grid = frozenset(nets)
    else:
        # Ripped in a child process. board.Remove() followed by any further read
        # of the board returns a bare SwigPyObject on KiCad 10.0.3 - the removal
        # and the routing cannot happen in one interpreter, so they do not.
        #
        # Confined to this block's rectangle. A power net is not owned by a
        # block: +3V3 has pads in ETHERNET and pads in 3V3 LDO, so ripping it by
        # name to redraw one of them would delete the other's finished copper
        # without saying so.
        import subprocess
        subprocess.run([sys.executable, os.path.join(HERE, "rip.py"),
                        "--box=%g,%g,%g,%g" % block_box(block)] + nets,
                       check=True)
        board = pcbnew.LoadBoard(BOARD_PATH)
        pads = rb.collect_pads(board)
        rows = links(pads, block)
        off_grid = frozenset()

    print("%s: %d links, shortest first%s"
          % (block, len(rows), " (trial, nothing written)" if dry else ""))
    print("%-9s %-8s %-8s %7s %7s %7s %7s %5s  %s"
          % ("NET", "FROM", "TO", "direct", "track", "square", "45 cut",
             "vias", "how"))

    # One grid, built once and kept up to date by emit() as each connection is
    # laid. Rebuilding it per connection meant reloading the board, and reloading
    # the board is what breaks the bindings.
    tracks, vias, _exact = straighten.read_geometry(board)
    occ = straighten.build_occupancy(pads, tracks, vias, skip_net=off_grid)

    joined = Joined()
    for _direct, _net, first, second in rows:
        joined.hold(pad_key(first), rb.pad_cells(first))
        joined.hold(pad_key(second), rb.pad_cells(second))

    # Pairs of components that have already refused each other. Nothing between
    # two failures changes the answer: a later link can only ADD copper, and
    # adding copper never opens a path. +5V asked the same impossible question
    # four times in a row - R2.1 against the same island, from four different
    # pads - and spent two minutes of search budget on each of them.
    #
    # Cleared whenever a union happens, because a union GROWS a component, and a
    # bigger component has places to start from that the smaller one did not.
    refused_pairs = set()

    made = failed = 0
    total = 0.0
    all_cuts = []
    all_square = []
    via_count = 0
    for direct, net, first, second in rows:
        if joined.joined(pad_key(first), pad_key(second)):
            print("%-9s %-8s %-8s %7.2f %7s %7s %7s %5s  already joined"
                  % (net, first["label"], second["label"], direct, "-", "-", "-", "-"))
            continue

        pair = frozenset((joined.find(pad_key(first)), joined.find(pad_key(second))))
        if pair in refused_pairs:
            print("%-9s %-8s %-8s %7.2f %7s %7s %7s %5s  same two pieces refused "
                  "above, and nothing since could have opened a path"
                  % (net, first["label"], second["label"], direct,
                     "-", "-", "-", "-"))
            continue

        # The whole of each side's copper, not just the two pads. See Joined.
        starts = joined.copper(pad_key(first))
        goals = joined.copper(pad_key(second))
        # Only the pads among the goals waive the minimum cut length.
        short_cut_ok = joined.pad_cells(pad_key(second))

        # Round what is already drawn, on this side. Only if that is impossible
        # does it go to the other side and come back - said either as a separate
        # pass or as a price, see route_board.TOP_FIRST.
        path = None
        how = "top"
        if rb.TOP_FIRST:
            path = rb.astar(occ, net, starts, goals, top_only=True,
                            short_cut_ok=short_cut_ok)
        if path is None:
            path = rb.astar(occ, net, starts, goals,
                            short_cut_ok=short_cut_ok)
            how = "priced"
        if path is None:
            path = rb.astar(occ, net, starts, goals, via_cost=0,
                            short_cut_ok=short_cut_ok)
            how = "other side, free vias"
        if path is None:
            # There is no right-angle fallback and there is not going to be one,
            # and there is no moving a part either: a placement that has been
            # settled is not re-opened because a track is awkward, because that
            # is the loop this whole method exists to get out of. A failure here
            # is a question for the ROUTING ORDER or for the constants, both of
            # which are cheap to change and neither of which invalidates
            # anything that has already been drawn.
            print("%-9s %-8s %-8s %7.2f %7s %7s %7s %5s  NO PATH: %s"
                  % (net, first["label"], second["label"], direct,
                     "-", "-", "-", "-", rb.LAST_FAILURE or "unknown"))
            refused_pairs.add(pair)
            failed += 1
            continue

        segments, new_vias = rb.path_to_segments(path)
        square, cuts = shape_of(segments)
        length = sum(square) + sum(cuts)
        bottom = sum(math.hypot(rb.to_x(b[1]) - rb.to_x(a[1]),
                                rb.to_y(b[2]) - rb.to_y(a[2]))
                     for a, b in segments if a[0] == pcbnew.B_Cu)
        how = "top" if not bottom else "crosses, %.2f mm under" % bottom
        # A trial lays its copper too. It has to: every connection after this one
        # routes around what this one drew, and a grid that does not know about
        # it answers a question nobody asked. The board object is thrown away
        # unsaved at the end, so nothing reaches the file.
        #
        # emit() returns the cells it actually laid, and those cells - not the
        # path the search returned - are what the net now owns. Growing the
        # component from the path instead is the ghost-copper bug that put 24
        # dangling ends on the finished board.
        laid = rb.emit(board, first["pad"].GetNetCode(), net,
                       segments, new_vias, occ)
        joined.union(pad_key(first), pad_key(second), laid)
        refused_pairs.clear()
        made += 1
        total += length
        all_cuts.extend(cuts)
        all_square.extend(square)
        via_count += len(new_vias)
        print("%-9s %-8s %-8s %7.2f %7.2f %7.2f %7s %5d  %s"
              % (net, first["label"], second["label"], direct, length, sum(square),
                 ("%.2f-%.2f" % (min(cuts), max(cuts))) if cuts else "none",
                 len(new_vias), how))

    if not dry:
        pcbnew.SaveBoard(BOARD_PATH, board)
    # WHETHER THE NETS ARE WHOLE, which is not the same question as how many
    # links were made. A net with three pads has two links to make and three
    # ways of making them, so one link failing is only a failure if no other
    # link closed the net. Counting failures alone reported a finished block as
    # broken and, before union() was moved, a broken block as finished.
    print()
    whole, broken = [], []
    for name in sorted({row[1] for row in rows}):
        refs = {pad_key(pad) for _d, net, a, b in rows
                for pad in (a, b) if net == name}
        roots = {joined.find(ref) for ref in refs}
        (whole if len(roots) == 1 else broken).append(
            (name, len(refs), len(roots)))
    for name, pad_count, pieces in whole:
        print("%-9s whole - %d pads on one piece of copper" % (name, pad_count))
    for name, pad_count, pieces in broken:
        print("%-9s BROKEN - %d pads in %d pieces" % (name, pad_count, pieces))

    print()
    print("%d links made, %d refused, %.2f mm of copper, %d vias"
          % (made, failed, total, via_count))
    if all_cuts:
        average_cut = sum(all_cuts) / len(all_cuts)
        print("45 degree cuts: %d of them, %.2f to %.2f mm, %.2f mm on average"
              % (len(all_cuts), min(all_cuts), max(all_cuts), average_cut))
        if all_square:
            # The one number that says whether the copper is the right SHAPE.
            # Long runs with small cuts taken off the corners is a coil, which
            # is what a routed board looks like; a ratio near or below 1 means
            # the cuts are as long as the runs, which is what nobody draws.
            # lib/spiral.py measures 2.6.
            print("run to cut:     %.1f  (lib/spiral.py measures 2.6)"
                  % ((sum(all_square) / len(all_square)) / average_cut))
    print("nothing written" if dry else "saved " + BOARD_PATH)
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
