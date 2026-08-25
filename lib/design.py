"""Handles for picking a KiCad board up and turning it over in Python.

    import sys, os
    sys.path.insert(0, os.path.join(<repo root>, "lib"))
    import design

    board = design.open_board(path)
    for part in design.parts(board):
        print(part.ref, part.at, part.size)
    print(design.summary(board))

WHY THIS EXISTS
Every question worth asking about a board - how long is this net, which ground
pads cannot reach the plane, how much copper is on the bottom layer, is this
piece of pour connected to anything - was answered this week by writing the same
forty lines again in a throwaway script. They are here instead.

The other reason is a bug that bit three times in one afternoon. pcbnew hands
back a fresh Python wrapper on every call, so `id()` on a track from one
`GetTracks()` means nothing to the next, and `item in list` is not the test it
looks like. Anything here that has to recognise a piece of copper again does it
by geometry - see `track_key`. Do the same in anything built on top.

WHAT IT DOES NOT DO
It does not decide anything. There is no clearance checker here and there will
not be one: the board's own DRC is the authority on whether copper is legal, and
three attempts at a private reimplementation produced three boards with shorts
in them. Ask KiCad.
"""

import collections
import os
import sys

import pcbnew

F_CU = pcbnew.F_Cu
B_CU = pcbnew.B_Cu


# --- units -----------------------------------------------------------------

def mm(internal):
    """KiCad's internal units to millimetres."""
    return pcbnew.ToMM(internal)


def iu(millimetres):
    """Millimetres to KiCad's internal units."""
    return pcbnew.FromMM(millimetres)


def at(x, y):
    return pcbnew.VECTOR2I(iu(x), iu(y))


def xy(point):
    """A KiCad point as a plain (x, y) pair in millimetres."""
    return (mm(point.x), mm(point.y))


# --- opening and saving ----------------------------------------------------

def open_board(path):
    board = pcbnew.LoadBoard(path)
    if board is None:
        raise IOError("could not open %s" % path)
    return board


def save_board(board, path):
    pcbnew.SaveBoard(path, board)
    return path


def kicad_python():
    """The interpreter these scripts have to run under, for error messages."""
    return sys.executable


def require_pcbnew_python():
    """Fail early and clearly if run under the wrong Python.

    Only the interpreter shipped inside KiCad has pcbnew, and the error it gives
    otherwise is an ImportError several frames deep.
    """
    if "pcbnew" not in sys.modules:
        raise RuntimeError("run this with <KiCad>/bin/python.exe")


# --- identity ---------------------------------------------------------------

def track_key(track):
    """Recognise a piece of copper again, by what it is rather than by id().

    pcbnew builds a new wrapper object on every call, so identity does not
    survive a second GetTracks(). Geometry does.
    """
    if track.GetClass() == "PCB_VIA":
        position = track.GetPosition()
        return ("via", track.GetNetCode(), int(position.x), int(position.y))
    return ("track", track.GetNetCode(), track.GetLayer(),
            int(track.GetStart().x), int(track.GetStart().y),
            int(track.GetEnd().x), int(track.GetEnd().y))


def pad_key(footprint, pad):
    return "%s.%s" % (footprint.GetReference(), pad.GetNumber())


# --- what is on the board ---------------------------------------------------

Part = collections.namedtuple(
    "Part", "ref value at angle size courtyard footprint block")
Pad = collections.namedtuple(
    "Pad", "ref net at box clearance mask layers pad")
Track = collections.namedtuple("Track", "net layer start end width length item")
Via = collections.namedtuple("Via", "net at diameter drill item")


def blocks(board):
    """Reference -> block name, from the groups the placement script made."""
    out = {}
    for group in board.Groups():
        name = group.GetName()
        for item in group.GetItems():
            if item.GetClass() == "FOOTPRINT":
                out[item.GetReference()] = name
    return out


def parts(board):
    of_block = blocks(board)
    out = []
    for footprint in board.GetFootprints():
        box = footprint.GetCourtyard(F_CU).BBox()
        size = (mm(box.GetWidth()), mm(box.GetHeight()))
        out.append(Part(
            ref=footprint.GetReference(),
            value=footprint.GetValue(),
            at=xy(footprint.GetPosition()),
            angle=footprint.GetOrientationDegrees(),
            size=size,
            courtyard=(mm(box.GetLeft()), mm(box.GetTop()),
                       mm(box.GetRight()), mm(box.GetBottom())),
            footprint=footprint,
            block=of_block.get(footprint.GetReference()),
        ))
    return sorted(out, key=lambda p: p.ref)


def pads(board):
    out = []
    for footprint in board.GetFootprints():
        for pad in footprint.Pads():
            box = pad.GetBoundingBox()
            layers = tuple(layer for layer in (F_CU, B_CU)
                           if pad.IsOnLayer(layer))
            out.append(Pad(
                ref=pad_key(footprint, pad),
                net=pad.GetNetname(),
                at=xy(pad.GetPosition()),
                box=(mm(box.GetLeft()), mm(box.GetTop()),
                     mm(box.GetRight()), mm(box.GetBottom())),
                clearance=mm(pad.GetOwnClearance(F_CU)),
                mask=mm(pad.GetLocalSolderMaskMargin() or 0),
                layers=layers,
                pad=pad,
            ))
    return out


def tracks(board, net=None, layer=None):
    out = []
    for item in board.GetTracks():
        if item.GetClass() == "PCB_VIA":
            continue
        if net is not None and item.GetNetname() != net:
            continue
        if layer is not None and item.GetLayer() != layer:
            continue
        out.append(Track(
            net=item.GetNetname(), layer=item.GetLayer(),
            start=xy(item.GetStart()), end=xy(item.GetEnd()),
            width=mm(item.GetWidth()), length=mm(item.GetLength()), item=item))
    return out


def vias(board, net=None):
    out = []
    for item in board.GetTracks():
        if item.GetClass() != "PCB_VIA":
            continue
        if net is not None and item.GetNetname() != net:
            continue
        out.append(Via(net=item.GetNetname(), at=xy(item.GetPosition()),
                       diameter=mm(item.GetWidth(F_CU)),
                       drill=mm(item.GetDrill()), item=item))
    return out


def nets(board):
    """Net name -> the pads on it, skipping the unconnected placeholders."""
    out = {}
    for pad in pads(board):
        if not pad.net or pad.net.startswith("unconnected-"):
            continue
        out.setdefault(pad.net, []).append(pad)
    return out


# --- measuring --------------------------------------------------------------

def net_copper(board, net):
    """(top mm, bottom mm, via count) for one net."""
    top = sum(t.length for t in tracks(board, net=net, layer=F_CU))
    bottom = sum(t.length for t in tracks(board, net=net, layer=B_CU))
    return top, bottom, len(vias(board, net=net))


def excursions(board, layer=B_CU):
    """Contiguous runs on one layer, joined where segments share an endpoint.

    A crossing arrives as several tracks because mitring cuts each corner into
    three, so measuring segments one at a time understates how long a run is -
    and it is the run, not the segment, that cuts the slot in the plane.
    """
    parent, total, ends = {}, {}, {}

    def find(node):
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    for track in tracks(board, layer=layer):
        if track.net == "GND":
            continue
        node = track_key(track.item)
        parent[node], total[node] = node, track.length
        for point in (track.start, track.end):
            spot = (track.net, round(point[0], 4), round(point[1], 4))
            if spot in ends:
                a, b = find(ends[spot]), find(node)
                if a != b:
                    parent[b] = a
                    total[a] += total[b]
            else:
                ends[spot] = node

    runs = {}
    for node in parent:
        runs[find(node)] = total[find(node)]
    return sorted(runs.values(), reverse=True)


def dangling(board):
    """Tracks with an end that connects to nothing, per KiCad's own test."""
    connectivity = board.GetConnectivity()
    connectivity.RecalculateRatsnest()
    out = []
    for item in board.GetTracks():
        if item.GetClass() != "PCB_TRACK":
            continue
        if connectivity.TestTrackEndpointDangling(item, False):
            out.append(Track(
                net=item.GetNetname(), layer=item.GetLayer(),
                start=xy(item.GetStart()), end=xy(item.GetEnd()),
                width=mm(item.GetWidth()), length=mm(item.GetLength()),
                item=item))
    return out


def unconnected(board):
    connectivity = board.GetConnectivity()
    connectivity.RecalculateRatsnest()
    return connectivity.GetUnconnectedCount(False)


def pour_islands(path):
    """Filled pour pieces with no via inside them, read from the board file.

    Read from the text, not through the bindings: KiCad 10.0.3 hands back zones
    as undowncast pointers with no usable methods. Returns (layer, area_mm2,
    bounding box) for each piece, and a piece that holds a ground pad but no via
    is a set of ground pads connected to each other and to nothing else.

    Only meaningful after the zones have been filled - run the DRC with
    --refill-zones first.
    """
    import re
    text = open(path, encoding="utf-8").read()
    via_points = [(float(a), float(b)) for a, b in
                  re.findall(r"\(via\s*\(at ([-\d.]+) ([-\d.]+)\)", text)]

    def inside(point, polygon):
        x, y = point
        hit = False
        for i in range(len(polygon)):
            x1, y1 = polygon[i]
            x2, y2 = polygon[(i + 1) % len(polygon)]
            if (y1 > y) != (y2 > y):
                crossing = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
                if x < crossing:
                    hit = not hit
        return hit

    out = []
    for match in re.finditer(r"\(filled_polygon\s*\(layer \"([^\"]+)\"\)", text):
        depth, i = 0, match.start()
        while i < len(text):
            if text[i] == "(":
                depth += 1
            elif text[i] == ")":
                depth -= 1
                if depth == 0:
                    break
            i += 1
        points = [(float(a), float(b)) for a, b in
                  re.findall(r"\(xy ([-\d.]+) ([-\d.]+)\)", text[match.start():i])]
        if not points:
            continue
        if any(inside(point, points) for point in via_points):
            continue
        area = 0.0
        for k in range(len(points)):
            x1, y1 = points[k]
            x2, y2 = points[(k + 1) % len(points)]
            area += x1 * y2 - x2 * y1
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        out.append((match.group(1), abs(area) / 2.0,
                    (min(xs), min(ys), max(xs), max(ys))))
    return out


def pads_in(board, box):
    """Every pad whose centre is inside a box, for asking what an island holds."""
    x1, y1, x2, y2 = box
    return [pad for pad in pads(board)
            if x1 <= pad.at[0] <= x2 and y1 <= pad.at[1] <= y2]


# --- one screen of numbers --------------------------------------------------

def summary(board, path=None):
    """The state of a board in the terms this project keeps arguing about."""
    top = sum(t.length for t in tracks(board, layer=F_CU) if t.net != "GND")
    bottom = sum(t.length for t in tracks(board, layer=B_CU) if t.net != "GND")
    signal_vias = [v for v in vias(board) if v.net != "GND"]
    ground_vias = [v for v in vias(board) if v.net == "GND"]
    segments = [t for t in tracks(board) if t.net != "GND"]
    short = [t for t in segments if t.length < 1.0]
    runs = excursions(board)
    box = board.GetBoardEdgesBoundingBox()

    lines = [
        "board       %.0f x %.0f mm, %d parts, %d groups"
        % (mm(box.GetWidth()), mm(box.GetHeight()),
           len(parts(board)), len(list(board.Groups()))),
        "copper      %.0f mm top, %.0f mm bottom (%.1f%%)"
        % (top, bottom, 100.0 * bottom / (top + bottom) if top + bottom else 0),
        "vias        %d signal, %d ground" % (len(signal_vias), len(ground_vias)),
        "segments    %d, of which %d are under 1 mm (%.0f%%)"
        % (len(segments), len(short),
           100.0 * len(short) / len(segments) if segments else 0),
        "crossings   %d, longest %.2f mm"
        % (len(runs), runs[0] if runs else 0.0),
        "dangling    %d" % len(dangling(board)),
        "unconnected %d" % unconnected(board),
    ]
    if path:
        islands = pour_islands(path)
        holding = [(layer, area, pads_in(board, box))
                   for layer, area, box in islands]
        lines.append("pour islands %d, %d holding pads"
                     % (len(islands), sum(1 for _l, _a, p in holding if p)))
    return "\n".join(lines)


def main():
    require_pcbnew_python()
    if len(sys.argv) < 2:
        print(__doc__.strip().splitlines()[0])
        print("usage: design.py <board.kicad_pcb>")
        return 2
    path = sys.argv[1]
    print(summary(open_board(path), path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
