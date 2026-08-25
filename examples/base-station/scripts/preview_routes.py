"""Draw one block's copper as a web page, big enough to argue about.

    <KiCad>/bin/python.exe scripts/preview_routes.py "DC IN + PROTECT"
    python -m http.server 8349 --directory build      # then open the page

WHY THIS EXISTS
The same reason preview_layout.py exists, one stage later. A KiCad render shows
the whole board at once and the shape of a single corner is three pixels across;
by the time a bad shape is visible it has already been saved. This page draws one
block at 40 pixels per millimetre with every segment measured, so "the cut is too
long" stops being an impression and becomes a number.

WHAT IT MEASURES
Every segment is either square (0 or 90) or a 45 degree cut, and the page lists
them separately. The rule being checked is that the cuts are the SHORT part: long
straight runs with a small corner taken off, the way a coil is drawn. The spiral
in lib/spiral.py is the reference - 5.2 mm sides, 1.98 mm cuts, a ratio of about
1 to 2.6 - and this page prints the same ratio for real copper.

Anything that is not at 0, 45, 90 or 135 degrees is drawn in red and counted. It
should always be zero; if it is not, something wrote copper without going through
the search.
"""

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import pcbnew                                   # noqa: E402
import place_board as pb                        # noqa: E402
import route_board as rb                        # noqa: E402

OUT_DIR = os.path.join(pb.PROJECT, "build")

# Pixels per millimetre. Six is right for a whole board; a corner needs forty.
SCALE = 40.0
PADDING = 3.0                                   # mm of board shown around a block

NET_COLOURS = ["#e8b06a", "#7dd3fc", "#f9a8d4", "#a3e635", "#fca5a5",
               "#c4b5fd", "#fde047", "#5eead4"]


def block_box(name):
    for entry in pb.BLOCKS:
        if entry[0] == name:
            _n, x, y, w, h, members = entry
            return x, y, x + w, y + h, [m[0] for m in members]
    raise SystemExit("no block called %r" % name)


def segments_of(board, refs):
    """Copper belonging to the nets that appear on this block's parts."""
    wanted = set()
    for pad in rb.collect_pads(board):
        if pad["ref"].split(".")[0] in refs and pad["net"]:
            if pad["net"] != rb.GND_NET and not pad["net"].startswith("unconnected-"):
                wanted.add(pad["net"])

    segs, vias = [], []
    for item in board.GetTracks():
        net = item.GetNetname()
        if net not in wanted:
            continue
        if item.GetClass() == "PCB_VIA":
            p = item.GetPosition()
            vias.append((net, pcbnew.ToMM(p.x), pcbnew.ToMM(p.y)))
            continue
        s, e = item.GetStart(), item.GetEnd()
        segs.append((net, item.GetLayer(),
                     pcbnew.ToMM(s.x), pcbnew.ToMM(s.y),
                     pcbnew.ToMM(e.x), pcbnew.ToMM(e.y),
                     pcbnew.ToMM(item.GetWidth())))
    return sorted(wanted), segs, vias


def classify(x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1
    angle = round(math.degrees(math.atan2(dy, dx))) % 180
    if angle in (0, 90):
        return "square", math.hypot(dx, dy), angle
    if angle in (45, 135):
        return "cut", math.hypot(dx, dy), angle
    return "illegal", math.hypot(dx, dy), angle


def main():
    block = None
    for arg in sys.argv[1:]:
        if not arg.startswith("--"):
            block = arg
    if block is None:
        print("usage: preview_routes.py \"<group name>\"")
        return 2

    left, top, right, bottom, refs = block_box(block)
    left -= PADDING
    top -= PADDING
    right += PADDING
    bottom += PADDING

    board = pcbnew.LoadBoard(rb.BOARD_PATH)
    nets, segs, vias = segments_of(board, set(refs))
    pads = [p for p in rb.collect_pads(board)
            if left <= p["x"] <= right and top <= p["y"] <= bottom]

    colour = {net: NET_COLOURS[i % len(NET_COLOURS)] for i, net in enumerate(nets)}

    width_px = (right - left) * SCALE
    height_px = (bottom - top) * SCALE

    def sx(x):
        return (x - left) * SCALE

    def sy(y):
        return (y - top) * SCALE

    squares, cuts, illegal = [], [], []
    body = []
    for net, layer, x1, y1, x2, y2, w in segs:
        kind, length, angle = classify(x1, y1, x2, y2)
        (squares if kind == "square" else cuts if kind == "cut" else illegal
         ).append((net, length, angle))
        stroke = "#dc2626" if kind == "illegal" else colour.get(net, "#e8b06a")
        dash = "" if layer == pcbnew.F_Cu else " stroke-dasharray='6 4'"
        body.append("<line x1='%.1f' y1='%.1f' x2='%.1f' y2='%.1f' stroke='%s' "
                    "stroke-width='%.1f' stroke-linecap='round' opacity='%s'%s/>"
                    % (sx(x1), sy(y1), sx(x2), sy(y2), stroke, w * SCALE,
                       "1" if layer == pcbnew.F_Cu else "0.55", dash))
        if kind == "cut":
            body.append("<text x='%.1f' y='%.1f' fill='#fff' font-size='11' "
                        "text-anchor='middle' opacity='0.85'>%.2f</text>"
                        % ((sx(x1) + sx(x2)) / 2, (sy(y1) + sy(y2)) / 2 - 6,
                           length))

    pad_svg = []
    for pad in pads:
        pad_svg.append("<rect x='%.1f' y='%.1f' width='%.1f' height='%.1f' "
                       "fill='#d1d5db' stroke='#374151' stroke-width='1' rx='1'/>"
                       % (sx(pad["left"]), sy(pad["top"]),
                          (pad["right"] - pad["left"]) * SCALE,
                          (pad["bottom"] - pad["top"]) * SCALE))
        pad_svg.append("<text x='%.1f' y='%.1f' fill='#0b1120' font-size='9' "
                       "text-anchor='middle'>%s</text>"
                       % (sx(pad["x"]), sy(pad["y"]) + 3, pad["ref"]))

    via_svg = []
    for net, x, y in vias:
        via_svg.append("<circle cx='%.1f' cy='%.1f' r='%.1f' fill='#0b1120' "
                       "stroke='%s' stroke-width='2'/>"
                       % (sx(x), sy(y), rb.VIA_DIAMETER / 2.0 * SCALE,
                          colour.get(net, "#fff")))

    if not os.path.isdir(OUT_DIR):
        os.makedirs(OUT_DIR)
    out = os.path.join(OUT_DIR, "routes-%s.html"
                       % block.lower().replace(" ", "-").replace("+", "and"))

    def stats(rows):
        if not rows:
            return "none", 0.0
        lengths = [r[1] for r in rows]
        return ("%.2f to %.2f mm, %.2f average"
                % (min(lengths), max(lengths), sum(lengths) / len(lengths)),
                sum(lengths))

    square_text, square_total = stats(squares)
    cut_text, cut_total = stats(cuts)
    ratio = (sum(r[1] for r in squares) / len(squares)
             / (sum(r[1] for r in cuts) / len(cuts))) if squares and cuts else 0.0

    with open(out, "w", encoding="utf-8") as fh:
        fh.write("<meta charset='utf-8'><title>%s copper</title>\n" % block)
        fh.write("""<style>
  :root { --ink:#0f172a; --dim:#64748b; --bg:#f8fafc; --card:#fff; --line:#cbd5e1; }
  @media (prefers-color-scheme: dark) { :root:not([data-theme=light]) {
    --ink:#e2e8f0; --dim:#94a3b8; --bg:#0b1120; --card:#111827; --line:#334155; } }
  body { margin:0; padding:24px; background:var(--bg); color:var(--ink);
         font:14px/1.5 "Segoe UI",system-ui,sans-serif; }
  h1 { font-size:20px; margin:0 0 4px; }
  p.sub { color:var(--dim); margin:0 0 16px; max-width:60em; }
  .wrap { display:flex; gap:24px; flex-wrap:wrap; align-items:flex-start; }
  svg { background:#1c6b3f; border-radius:8px; flex:none;
        box-shadow:0 8px 24px rgba(0,0,0,.25); max-width:100%; }
  table { border-collapse:collapse; background:var(--card);
          border:1px solid var(--line); border-radius:6px; overflow:hidden;
          min-width:340px; }
  td,th { padding:6px 10px; border-bottom:1px solid var(--line); text-align:left; }
  tr:last-child td { border-bottom:none; }
  th { font-weight:700; }
  .ok { color:#15803d; font-weight:700; }
  .bad { color:#be123c; font-weight:700; }
  .key { display:inline-block; width:12px; height:12px; border-radius:2px;
         vertical-align:-1px; margin-right:6px; }
</style>\n""")
        fh.write("<h1>%s &mdash; the copper, at %.0f pixels per millimetre</h1>\n"
                 % (block, SCALE))
        fh.write("<p class='sub'>Solid is the top layer, dashed is the bottom. "
                 "Each 45 degree cut is labelled with its length in millimetres. "
                 "The shape being aimed at is a coil: long square runs with a "
                 "small cut taken off each corner. lib/spiral.py draws one at "
                 "5.2 mm sides to 1.98 mm cuts, a ratio of 2.6.</p>\n")
        fh.write("<div class='wrap'>\n")
        fh.write("<svg width='%.0f' height='%.0f' viewBox='0 0 %.0f %.0f'>\n"
                 % (width_px, height_px, width_px, height_px))
        fh.write("\n".join(pad_svg) + "\n")
        fh.write("\n".join(body) + "\n")
        fh.write("\n".join(via_svg) + "\n")
        fh.write("</svg>\n")

        fh.write("<table>\n")
        fh.write("<tr><th colspan='2'>What is drawn</th></tr>\n")
        fh.write("<tr><td>nets</td><td>%d</td></tr>\n" % len(nets))
        fh.write("<tr><td>segments</td><td>%d</td></tr>\n" % len(segs))
        fh.write("<tr><td>vias</td><td>%d</td></tr>\n" % len(vias))
        fh.write("<tr><td>copper</td><td>%.2f mm</td></tr>\n"
                 % (square_total + cut_total))
        fh.write("<tr><th colspan='2'>Shape</th></tr>\n")
        fh.write("<tr><td>square runs</td><td>%d, %s</td></tr>\n"
                 % (len(squares), square_text))
        fh.write("<tr><td>45 degree cuts</td><td>%d, %s</td></tr>\n"
                 % (len(cuts), cut_text))
        fh.write("<tr><td>run to cut</td><td>%s</td></tr>\n"
                 % ("%.1f" % ratio if ratio else "-"))
        if illegal:
            fh.write("<tr><td>illegal angles</td><td class='bad'>%d</td></tr>\n"
                     % len(illegal))
        else:
            fh.write("<tr><td>illegal angles</td><td class='ok'>none</td></tr>\n")
        fh.write("<tr><th colspan='2'>Nets</th></tr>\n")
        for net in nets:
            fh.write("<tr><td colspan='2'><span class='key' style='background:%s'>"
                     "</span>%s</td></tr>\n" % (colour[net], net))
        fh.write("</table>\n</div>\n")

    print("wrote", out)
    print("%d segments, %d vias, %.2f mm" % (len(segs), len(vias),
                                             square_total + cut_total))
    print("square runs: %d, %s" % (len(squares), square_text))
    print("45 cuts:     %d, %s" % (len(cuts), cut_text))
    print("run to cut:  %.1f  (the spiral is 2.6)" % ratio)
    return 0


if __name__ == "__main__":
    sys.exit(main())
