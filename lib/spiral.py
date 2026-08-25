"""Draw a spiral bus, in the only geometry a board is allowed: 0, 45 and 90.

    python hardware/lib/spiral.py > /tmp/spiral.html

WHY AN OCTAGON AND NOT A CIRCLE
A PCB track can only run along an axis or at 45 degrees to one. A circle is
therefore not available and neither is a smooth spiral - what is available is an
octagon whose radius grows, which is what every planar coil on every board is.
Each turn is eight sides: four along the axes and four at 45 degrees.

HOW IT GROWS
The naive way is to increase the radius a little on every side, but that breaks
the geometry - a side drawn between two different radii is no longer at 0 or 45
degrees. So the radius is constant around a turn and steps outward once, on the
last side. That single longer side is the crossover, and it is exactly what a
real coil looks like: seven sides of the turn are true, and one carries the step.

THE GEOMETRY OF ONE TURN
An octagon inside a square of half-width a, with each corner cut back by c:

    straight side   2a - 2c        four of these, along the axes
    diagonal side   c x root two   four of these, at 45 degrees

c is fixed by the pitch: cutting the corner at 0.4 of the half-width gives the
familiar octagon. The whole turn is 4(2a - 2c) + 4c x root2 long.
"""

import math
import sys

# Everything in millimetres.
START_RADIUS = 4.0        # half-width of the innermost turn
PITCH = 2.0               # centre to centre between turns
TURNS = 5
WIDTH = 0.25              # track width
CORNER = 0.35             # how much of the half-width each corner cuts back


def spiral(centre_x, centre_y, start=START_RADIUS, pitch=PITCH, turns=TURNS,
           corner=CORNER):
    """The spiral as a list of points, walked from the inside out.

    Every segment between consecutive points is horizontal, vertical, or at
    exactly 45 degrees. That is checked by `audit` below rather than asserted
    here, because a geometry rule that is not measured is a geometry rule that
    is not held.
    """
    points = []
    a = start
    for turn in range(turns):
        c = a * corner
        outward = pitch if turn < turns - 1 else 0.0
        # Eight sides, anticlockwise from the middle of the right-hand edge.
        # The last one carries the step outward to the next turn.
        ring = [
            (a, -(a - c)),          # up the right edge
            (a - c, -a),            # 45 across the top right corner
            (-(a - c), -a),         # left along the top
            (-a, -(a - c)),         # 45 across the top left corner
            (-a, a - c),            # down the left edge
            (-(a - c), a),          # 45 across the bottom left corner
            (a - c, a),             # right along the bottom
            (a, a - c),             # 45 across the bottom right corner
        ]
        if not points:
            points.append((centre_x + ring[0][0], centre_y + ring[0][1]))
        for x, y in ring[1:]:
            points.append((centre_x + x, centre_y + y))
        # Step out along the right edge, which is where the turn began.
        a += outward
        if outward:
            points.append((centre_x + a, centre_y + ring[7][1]))
            points.append((centre_x + a, centre_y - (a - a * corner)))
    return points


def audit(points):
    """Every segment must be at 0, 45 or 90 degrees. Report anything else."""
    bad, lengths, angles = [], [], []
    for (x1, y1), (x2, y2) in zip(points, points[1:]):
        dx, dy = x2 - x1, y2 - y1
        lengths.append(math.hypot(dx, dy))
        angle = round(math.degrees(math.atan2(dy, dx))) % 180
        angles.append(angle)
        if angle not in (0, 45, 90, 135):
            bad.append(((x1, y1), (x2, y2), angle))
    return bad, lengths, angles


def main():
    points = spiral(0.0, 0.0)
    bad, lengths, angles = audit(points)

    span = max(max(abs(x), abs(y)) for x, y in points) + 2
    scale = 480.0 / (2 * span)

    def sx(x):
        return 500 + x * scale

    def sy(y):
        return 500 + y * scale

    path = " ".join(("M" if i == 0 else "L") + "%.2f %.2f" % (sx(x), sy(y))
                    for i, (x, y) in enumerate(points))

    counts = {}
    for angle in angles:
        counts[angle] = counts.get(angle, 0) + 1

    print("<meta charset='utf-8'><title>Spiral bus</title>")
    print("""<style>
      :root { --ink:#0f172a; --dim:#64748b; --bg:#f8fafc; --card:#fff;
              --line:#cbd5e1; --copper:#b87333; }
      @media (prefers-color-scheme: dark) { :root:not([data-theme=light]) {
        --ink:#e2e8f0; --dim:#94a3b8; --bg:#0b1120; --card:#111827;
        --line:#334155; } }
      body { margin:0; padding:24px; background:var(--bg); color:var(--ink);
             font:14px/1.5 "Segoe UI",system-ui,sans-serif; }
      h1 { font-size:20px; margin:0 0 4px; }
      p.sub { color:var(--dim); margin:0 0 16px; }
      .wrap { display:flex; gap:24px; flex-wrap:wrap; align-items:flex-start; }
      svg { background:#1c6b3f; border-radius:8px; flex:none;
            box-shadow:0 8px 24px rgba(0,0,0,.25); }
      table { border-collapse:collapse; background:var(--card);
              border:1px solid var(--line); border-radius:6px; overflow:hidden;
              min-width:280px; }
      td,th { padding:6px 10px; border-bottom:1px solid var(--line);
              text-align:left; }
      tr:last-child td { border-bottom:none; }
      th { font-weight:700; }
      .ok { color:#15803d; font-weight:700; }
      .bad { color:#be123c; font-weight:700; }
    </style>""")
    print("<h1>Spiral bus, %d turns</h1>" % TURNS)
    print("<p class='sub'>Octagonal, because a track can only run along an axis "
          "or at 45 degrees to one. Radius is constant around each turn and "
          "steps outward once, on the crossover.</p>")
    print("<div class='wrap'>")
    print("<svg width='1000' height='1000' viewBox='0 0 1000 1000'>")
    print("<path d='%s' fill='none' stroke='%s' stroke-width='%.2f' "
          "stroke-linecap='round' stroke-linejoin='round'/>"
          % (path, "#e8b06a", max(2.0, WIDTH * scale)))
    for x, y in (points[0], points[-1]):
        print("<circle cx='%.2f' cy='%.2f' r='6' fill='#fff'/>" % (sx(x), sy(y)))
    print("</svg>")

    print("<table>")
    print("<tr><th colspan='2'>What came out</th></tr>")
    print("<tr><td>turns</td><td>%d</td></tr>" % TURNS)
    print("<tr><td>segments</td><td>%d</td></tr>" % (len(points) - 1))
    print("<tr><td>total length</td><td>%.2f mm</td></tr>" % sum(lengths))
    print("<tr><td>shortest segment</td><td>%.2f mm</td></tr>" % min(lengths))
    print("<tr><td>longest segment</td><td>%.2f mm</td></tr>" % max(lengths))
    print("<tr><td>pitch between turns</td><td>%.2f mm</td></tr>" % PITCH)
    print("<tr><td>outside size</td><td>%.1f x %.1f mm</td></tr>"
          % (2 * span - 4, 2 * span - 4))
    print("<tr><td>angles used</td><td>%s</td></tr>"
          % ", ".join("%d deg x%d" % (a, n) for a, n in sorted(counts.items())))
    if bad:
        print("<tr><td>illegal angles</td><td class='bad'>%d</td></tr>" % len(bad))
    else:
        print("<tr><td>illegal angles</td><td class='ok'>none</td></tr>")
    print("</table>")
    print("</div>")
    return 0


if __name__ == "__main__":
    sys.exit(main())
