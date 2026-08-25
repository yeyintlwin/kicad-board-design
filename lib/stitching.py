"""Read the copper already on a board, and tie two ground pours through it.

    import stitching
    tracks, vias, exact = stitching.read_geometry(rb, board)
    occ = stitching.build_occupancy(rb, pads, tracks, vias)
    clusters = stitching.lattice(rb, occ, frame, keepouts, pitch, spacing, edge)

WHY THE POURS NEED TYING AT ALL
Two pours on two layers are two separate pieces of copper. A signal that has
crossed to the bottom layer has its return current on the top one, and where the
two are not joined that current has to go round the end of the board to get
back. The loop it makes is the antenna. Vias through both pours give it
somewhere to cross.

WHY FOUR AT A TIME, and not one
A tie point is only as good as the inductance of the metal in it, and a single
0.3 mm barrel is about a nanohenry. Four in parallel is a quarter of that. Four
also survives one via being drilled badly. ALL FOUR OR NONE: a cluster with two
of its vias dropped is not a smaller cluster, it is an off-centre one, and the
lattice stops being a lattice.

WHERE THEY GO
On a lattice, and only where all four fit. The check is the router's own
occupancy grid - the same one that decided whether a track fits - so a cluster
never lands on a pad, a track, or another net's clearance. Points that do not
fit are skipped, which thins the lattice under the parts and fills it in over
open copper, which is where it is wanted.

WHY THE ROUTER COMES IN AS AN ARGUMENT
Each board's route_board.py owns its own grid, clearances and via sizes, so
there is no one right set to hardcode. Everything here takes that module as `rb`
and asks it. Nothing in this file knows which board it is working on - which is
also what lets it run over copper somebody laid by hand, rather than only over
copper the router itself produced.
"""

import math


def read_geometry(rb, board):
    """Every track and via on the router's grid, and where each point really is.

    The grid is coarse and a pad is wherever the footprint puts it, so a point
    snapped to a cell and converted back can move by up to half a cell. On a
    track that ends on a pad that is enough to disconnect it. So the exact
    position of every original endpoint is kept alongside the snapped one.
    """
    tracks, vias = [], []
    exact = {}

    def cell(point):
        x, y = rb.pcbnew.ToMM(point.x), rb.pcbnew.ToMM(point.y)
        at = (rb.to_col(x), rb.to_row(y))
        exact.setdefault(at, (x, y))
        return at

    for item in board.GetTracks():
        net = item.GetNetname()
        if item.GetClass() == "PCB_VIA":
            vias.append((net,) + cell(item.GetPosition()))
            continue
        tracks.append((net, item.GetLayer(),
                       cell(item.GetStart()), cell(item.GetEnd())))
    return tracks, vias, exact


def cells_on(start, end):
    """Grid cells a straight or 45 degree run covers."""
    c1, r1 = start
    c2, r2 = end
    steps = max(abs(c2 - c1), abs(r2 - r1))
    if steps == 0:
        return [(c1, r1)]
    dc = (c2 - c1) // steps
    dr = (r2 - r1) // steps
    return [(c1 + dc * i, r1 + dr * i) for i in range(steps + 1)]


def build_occupancy(rb, pads, tracks, vias, skip_net=None, skip_gnd=True):
    """The router's grid, with every net's copper on it except the skipped ones.

    Claimed the way the router claims it - the halo first, then the copper
    forced on top so a later halo cannot blank it - because a grid built any
    other way answers a different question than the one the search asked.

    skip_net takes one net name, a collection of them, or None. Leaving a net
    off the grid is the same thing as ripping it up, as far as the search can
    tell, and it does not need board.Remove() - which poisons every later read
    of the board on KiCad 10.0.3. So a trial route costs nothing and changes
    nothing.

    Ground is skipped by default: it is poured, not routed, and the pour is what
    the stitching is trying to reach.
    """
    if skip_net is None:
        skipped = frozenset()
    elif isinstance(skip_net, str):
        skipped = frozenset([skip_net])
    else:
        skipped = frozenset(skip_net)

    occ = rb.build_occupancy(pads)
    for net, layer, start, end in tracks:
        if net in skipped or (skip_gnd and net == rb.GND_NET):
            continue
        width = rb.net_width(net)
        margin = rb.MAX_CLEARANCE + width / 2.0 + rb.WIDTH_MAX / 2.0
        # The halo is claimed cell by cell along the track, not as one rectangle
        # from end to end. For a horizontal or vertical run the two are the same
        # thing; for a 45 degree run they are not remotely - the bounding box of
        # a diagonal is a square with the copper on its diagonal, and claiming
        # the square reserves roughly twice the board area the track occupies.
        run = cells_on(start, end)
        for col, row in run:
            x, y = rb.to_x(col), rb.to_y(row)
            occ.claim_rect(layer, x - margin, y - margin,
                           x + margin, y + margin, net)
        occ.force_cells(layer, {(layer, col, row) for col, row in run}, net)

    for net, col, row in vias:
        if net in skipped:
            continue
        margin = rb.MAX_CLEARANCE + rb.VIA_DIAMETER / 2.0 + rb.WIDTH_MAX / 2.0
        radius = int(round((rb.VIA_DIAMETER / 2.0) / rb.GRID))
        for layer in rb.LAYERS:
            occ.claim_rect(layer, rb.to_x(col) - margin, rb.to_y(row) - margin,
                           rb.to_x(col) + margin, rb.to_y(row) + margin, net)
            occ.force_cells(layer, {(layer, col + dc, row + dr)
                                    for dc in range(-radius, radius + 1)
                                    for dr in range(-radius, radius + 1)}, net)
    return occ


def lattice(rb, occ, frame, keepouts=(), pitch=18.0, spacing=1.0, edge=2.0):
    """Where a cluster of four ground vias fits, on a lattice over the board.

    frame is (left, top, right, bottom). keepouts are (x, y, radius) circles for
    things that are not pads and so are not on the grid - mounting holes and
    fiducials. Returns a list of clusters, each a list of four (x, y).

    Clusters are claimed on the grid as they are chosen, so the next one is
    measured against them rather than against empty board.
    """
    left, top, right, bottom = frame
    half = spacing / 2.0
    offsets = [(-half, -half), (half, -half), (-half, half), (half, half)]
    gnd = rb.GND_NET

    def clear_of_hardware(x, y):
        return all(math.hypot(x - hx, y - hy) > r for hx, hy, r in keepouts)

    placed, skipped = [], 0
    y = top + edge + half
    while y <= bottom - edge - half:
        x = left + edge + half
        while x <= right - edge - half:
            spots = [(x + dx, y + dy) for dx, dy in offsets]
            if all(rb.via_fits(occ, gnd, rb.to_col(sx), rb.to_row(sy))
                   and clear_of_hardware(sx, sy) for sx, sy in spots):
                placed.append(spots)
                margin = (rb.MAX_CLEARANCE + rb.VIA_DIAMETER / 2.0
                          + rb.WIDTH_MAX / 2.0)
                for sx, sy in spots:
                    for layer in rb.LAYERS:
                        occ.claim_rect(layer, sx - margin, sy - margin,
                                       sx + margin, sy + margin, gnd)
            else:
                skipped += 1
            x += pitch
        y += pitch
    return placed, skipped


def return_vias(rb, occ, positions, radii=(0.95, 1.2, 1.5), spacing=1.0):
    """One ground via beside each signal via, where one will fit.

    A signal that changes layer moves its return current from one plane to the
    other, and it can only follow if there is a ground via nearby - otherwise
    the return detours around the whole board and the pair becomes a loop
    antenna. These are worth more than any lattice point, so they go down first
    and the lattice is measured against them.

    One is enough per signal via. Rings of eight candidates were where most of
    the clutter came from on the first board. Returns a list of clusters of one,
    so it composes with what lattice() returns.
    """
    gnd = rb.GND_NET
    placed, taken = [], []
    for via_x, via_y in positions:
        done = False
        for radius in radii:
            diagonal = round(radius * 0.72, 2)
            for dx, dy in ((radius, 0.0), (-radius, 0.0),
                           (0.0, radius), (0.0, -radius),
                           (diagonal, diagonal), (-diagonal, -diagonal),
                           (diagonal, -diagonal), (-diagonal, diagonal)):
                x, y = round(via_x + dx, 2), round(via_y + dy, 2)
                if any(abs(x - px) < spacing and abs(y - py) < spacing
                       for px, py in taken):
                    continue
                if not rb.via_fits(occ, gnd, rb.to_col(x), rb.to_row(y)):
                    continue
                placed.append([(x, y)])
                taken.append((x, y))
                margin = (rb.MAX_CLEARANCE + rb.VIA_DIAMETER / 2.0
                          + rb.WIDTH_MAX / 2.0)
                for layer in rb.LAYERS:
                    occ.claim_rect(layer, x - margin, y - margin,
                                   x + margin, y + margin, gnd)
                done = True
                break
            if done:
                break
    return placed


def orphan_islands(path):
    """Filled pour pieces with no via in them, with their outlines kept.

    design.pour_islands answers whether there are any; this needs to put a via
    inside one, so it keeps the polygon as well as the box. Read from the text
    for the same reason: KiCad 10.0.3 hands zones back as undowncast pointers
    with no usable methods.

    Only meaningful after the zones have been filled.
    """
    import re
    text = open(path, encoding="utf-8").read()
    via_points = [(float(a), float(b)) for a, b in
                  re.findall(r"\(via\s*\(at ([-\d.]+) ([-\d.]+)\)", text)]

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
        if not points or any(inside(p, points) for p in via_points):
            continue
        area = 0.0
        for k in range(len(points)):
            x1, y1 = points[k]
            x2, y2 = points[(k + 1) % len(points)]
            area += x1 * y2 - x2 * y1
        out.append((match.group(1), abs(area) / 2.0, points))
    return out


def inside(point, polygon):
    """Ray cast, the same test design.pour_islands uses."""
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


def island_vias(rb, occ, islands, step=0.05, spacing=1.0):
    """One via inside each stranded piece of pour, to reach the other plane.

    A pour that routing has cut into pieces is not a plane. Each piece that
    holds ground pads and no via is a little group of pads connected to each
    other and to nothing else, and no amount of lattice elsewhere helps: the
    via has to be in that piece.

    These pieces are usually slivers a millimetre across, so the search is
    exhaustive over the piece rather than a lattice, and takes the fitting spot
    nearest the middle - furthest from the copper that cut the piece out.
    """
    gnd = rb.GND_NET
    placed, taken, missed = [], [], []
    for _layer, _area, polygon in islands:
        xs = [p[0] for p in polygon]
        ys = [p[1] for p in polygon]
        cx = sum(xs) / len(xs)
        cy = sum(ys) / len(ys)

        best = None
        y = min(ys)
        while y <= max(ys):
            x = min(xs)
            while x <= max(xs):
                if inside((x, y), polygon) and rb.via_fits(
                        occ, gnd, rb.to_col(x), rb.to_row(y)):
                    if not any(abs(x - px) < spacing and abs(y - py) < spacing
                               for px, py in taken):
                        d = (x - cx) ** 2 + (y - cy) ** 2
                        if best is None or d < best[0]:
                            best = (d, round(x, 3), round(y, 3))
                x += step
            y += step

        if best is None:
            missed.append((round(cx, 2), round(cy, 2)))
            continue
        _d, x, y = best
        placed.append([(x, y)])
        taken.append((x, y))
        margin = rb.MAX_CLEARANCE + rb.VIA_DIAMETER / 2.0 + rb.WIDTH_MAX / 2.0
        for layer in rb.LAYERS:
            occ.claim_rect(layer, x - margin, y - margin,
                           x + margin, y + margin, gnd)
    return placed, missed


def ground_net_code(pads, gnd_name):
    for pad in pads:
        if pad["net"] == gnd_name:
            return pad["pad"].GetNetCode()
    return None


def place_vias(rb, board, clusters, net_code):
    """Drop the chosen clusters onto the board as through vias."""
    made = 0
    for spots in clusters:
        for x, y in spots:
            via = rb.pcbnew.PCB_VIA(board)
            via.SetPosition(rb.point(x, y))
            via.SetDrill(rb.mm(rb.VIA_DRILL))
            via.SetWidth(rb.mm(rb.VIA_DIAMETER))
            via.SetNetCode(net_code)
            via.SetViaType(rb.pcbnew.VIATYPE_THROUGH)
            via.SetLayerPair(rb.pcbnew.F_Cu, rb.pcbnew.B_Cu)
            board.Add(via)
            made += 1
    return made
