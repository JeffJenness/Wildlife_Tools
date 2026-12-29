# Wildlife and Forestry Tools for ArcGIS Pro
# Copyright (C) 2000-2026 Jeff Jenness, Jenness Enterprises, Flagstaff, Arizona
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version, together with the additional terms
# in LICENSE-ADDITIONAL-TERMS.md (preservation of the Lois Engelman
# Memorial Award notice, marking of modified versions, use of names,
# and an additional permission to link with ArcGIS Pro).
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
"""Draws the floral corner ornament of the Ripples window.

Jeff Jenness asked on 28 December 2026 for "some floral corner ornaments" in
the corners around the circular pond, "simple, floral and pretty, in a dark
green color over the parchment skin", and showed two pictures for the style
(a vine with leaves, curls and a flower, as a plain silhouette). Both of
those need a licence and attribution, so NOTHING IS TAKEN FROM THEM: every
shape here is worked out by this script from a few numbers.

Having seen the first ornament (one design turned over for all four corners,
with a large flower in each), he asked the same day: "I'd like the top and
bottom to be different.  Both should be growing and reaching upward ...  The
right and left can be horizontal mirror images of each other ...  make them
a little more delicate.  Right now the five-petaled flower is too dark and
bulky, and draws the eye away from the pond.  We're going for delicate,
natural and relaxing here."  So there are two ornaments now.

Having seen those two in the window, he wrote (28 December 2026): "They are
too straight and linear, and resemble weedy groundcover.  Each of your images
has one small curlique shape, and I would like to expand on those a bit more.
Maybe make the main stem loop as well.  Let's just add a little of this extra
to the current images and see how they look."  So the main stem of each now
winds once around on its way (looped), each has more tendrils that wind in
on themselves (curl), and nothing else of the two designs was changed more
than was needed to make room for these:

  the TOP one, a vine that climbs: it comes up the side of the pond, winds
  once around in the corner and goes on rising toward the middle of the top,
  with slender leaves, a blossom held up from the top of the loop, another
  blossom and a bud beside it, a large tendril low in the corner and a
  smaller one higher up;

  the BOTTOM one, a plant rooted in the corner: one stem climbs the side and
  winds once around on its way, with a tendril on each side of it; a shorter
  one leans out along the foot of the pond, with a small blossom and a bud
  held up from it, and its tip winds up into a scroll; and a spray with a
  blossom rises between them, with a tendril of its own.

Both are drawn for the LEFT side of the square around the pond, in units of
which the square is 2000 across: its upper left corner is at (0, 0), the
middle of the pond at (1000, 1000), and the pond is a circle of radius POND.
The window turns each over, left to right, for the right side.

    python ripples_ornament.py <folder>

writes <folder>/ripples_ornament_top.txt and ripples_ornament_bottom.txt (the
outlines in the path language that WPF and SVG share, to be pasted into
RipplesWindow.xaml as the geometries "CornerOrnamentTop" and
"CornerOrnamentBottom") and pictures to look at: the pond on parchment with
all four corners (two sizes), and each of the two ornaments large.
"""
import math
import os
import sys

POND = 950.0            # radius of the pond: RipplesWindow.CircleShare of the half side
CLEAR = 26.0            # nothing comes nearer to the pond than this
EDGE = 14.0             # nor nearer to the edge of the square


def polar(theta_deg, rho):
    """A place by its direction from the middle of the pond (0 = toward the middle of the left
    side, 90 = toward the middle of the top, 45 = the upper left corner, -45 = the lower left
    one) and its distance from the middle."""
    t = math.radians(theta_deg)
    return (1000.0 - rho * math.cos(t), 1000.0 - rho * math.sin(t))


def along(start, heading, length, bend, n=18):
    """A midline: from a place, in a direction (radians; 0 = to the right, -pi/2 = up), turning
    steadily by `bend` in all."""
    pts = [start]
    x, y = start
    for k in range(n):
        a = heading + bend * (k + 0.5) / n
        x += math.cos(a) * length / n
        y += math.sin(a) * length / n
        pts.append((x, y))
    return pts


def spline(ctrl, each=14):
    """A smooth line through the given places (Catmull-Rom)."""
    p = [ctrl[0]] + list(ctrl) + [ctrl[-1]]
    out = []
    for k in range(1, len(p) - 2):
        a, b, c, d = p[k - 1], p[k], p[k + 1], p[k + 2]
        for j in range(each):
            t = j / each
            out.append(tuple(0.5 * ((2 * b[i]) + (-a[i] + c[i]) * t + (2 * a[i] - 5 * b[i] + 4 * c[i] - d[i]) * t * t
                                    + (-a[i] + 3 * b[i] - 3 * c[i] + d[i]) * t ** 3) for i in (0, 1)))
    out.append(ctrl[-1])
    return out


def normals(pts):
    out = []
    for k in range(len(pts)):
        a = pts[max(0, k - 1)]
        b = pts[min(len(pts) - 1, k + 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        d = math.hypot(dx, dy) or 1.0
        out.append((-dy / d, dx / d))
    return out


def heading_at(pts, k):
    a = pts[max(0, k - 1)]
    b = pts[min(len(pts) - 1, k + 1)]
    return math.atan2(b[1] - a[1], b[0] - a[0])


def ribbon(pts, widths):
    """A line of changing width as an outline."""
    nrm = normals(pts)
    left = [(p[0] + n[0] * w / 2, p[1] + n[1] * w / 2) for p, n, w in zip(pts, nrm, widths)]
    right = [(p[0] - n[0] * w / 2, p[1] - n[1] * w / 2) for p, n, w in zip(pts, nrm, widths)]
    return left + right[::-1]


def stem_widths(shares, w0, w1, power=0.85, foot=0.0):
    """How wide a stem is at each of its places (each given as a share of the stem, 0 to 1): stout
    low down, fine at its tip. With `foot` (a share of its length) it rises out of a point there,
    as a shoot does, instead of beginning with a cut end."""
    widths = []
    for s in shares:
        w = w0 + (w1 - w0) * s ** power
        if foot > 0 and s < foot:
            w *= 0.22 + 0.78 * math.sin(math.pi / 2 * s / foot)
        widths.append(w)
    return widths


def stem(pts, w0, w1, power=0.85, foot=0.0):
    """A stem as an outline (see stem_widths); its places are taken to be evenly spaced."""
    n = len(pts) - 1
    return ribbon(pts, stem_widths([k / n for k in range(n + 1)], w0, w1, power, foot))


def shares_of(pts):
    """How far along a line each of its places is, as a share of its whole length."""
    far = [0.0]
    for a, b in zip(pts, pts[1:]):
        far.append(far[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
    whole = far[-1] or 1.0
    return [f / whole for f in far]


def looped(pts, far, span, radius, side, n=56):
    """A line with one loop in it: the stem winds once around and goes on. The loop stands on the
    stretch of the line about `far` (a share of the line, as wide as `span`), on the side given
    (+1 or -1, as leaves_on counts the sides), and is about twice `radius` high. On that stretch
    the place moves along the line as before and, besides, once around a circle; since the way
    around the circle is much longer than the stretch, the stem crosses itself.

    Gives the new line; for each of its places the share of the plain line it belongs to (for
    place); and the place at the top of the loop."""
    last = len(pts) - 1
    k0 = max(1, int(round((far - span / 2) * last)))
    k1 = min(last - 1, max(k0 + 1, int(round((far + span / 2) * last))))
    a, b = pts[k0], pts[k1]
    d = math.hypot(b[0] - a[0], b[1] - a[1]) or 1.0
    tx, ty = (b[0] - a[0]) / d, (b[1] - a[1]) / d
    nx, ny = -ty * side, tx * side
    line = list(pts[:k0])
    base = [k / last for k in range(k0)]
    for j in range(n + 1):
        t = j / n
        u = k0 + (k1 - k0) * t
        i = min(int(u), last - 1)
        f = u - i
        x = pts[i][0] + (pts[i + 1][0] - pts[i][0]) * f
        y = pts[i][1] + (pts[i + 1][1] - pts[i][1]) * f
        phi = 2 * math.pi * t
        on, away = radius * math.sin(phi), radius * (1.0 - math.cos(phi))
        line.append((x + tx * on + nx * away, y + ty * on + ny * away))
        base.append(u / last)
    line += pts[k1 + 1:]
    base += [k / last for k in range(k1 + 1, last + 1)]
    return line, base, k0 + n // 2


def place(base, far):
    """The place of a looped line that belongs to a share of the plain line."""
    k = min(range(len(base)), key=lambda i: abs(base[i] - far))
    return max(1, min(len(base) - 2, k))


def looping_stem(pts, top, w0, w1, power=0.85, foot=0.0):
    """A stem with a loop in it, as two outlines that overlap at the top of the loop. (One outline
    would cross itself where the stem crosses itself, and a shape that crosses itself is not
    filled the same way by everything that draws it.) Its width goes by the length of the stem."""
    widths = stem_widths(shares_of(pts), w0, w1, power, foot)
    return [ribbon(pts[:top + 2], widths[:top + 2]), ribbon(pts[top - 1:], widths[top - 1:])]


def disc(c, r, n=14):
    return [(c[0] + r * math.cos(2 * math.pi * k / n), c[1] + r * math.sin(2 * math.pi * k / n)) for k in range(n)]


def leaf(base, heading, length, width, bend=0.0, vein=True, n=12):
    """A leaf: widest a good third of the way along, pointed at the tip. With a vein it is two
    halves with a sliver of parchment between them, which makes it lighter."""
    mid = along(base, heading, length, bend, n)
    nrm = normals(mid)
    half = []
    for k in range(n + 1):
        s = k / n
        half.append(width / 2 * math.sin(math.pi * s ** 0.72) ** 0.9)
    if not vein:
        up = [(p[0] + q[0] * h, p[1] + q[1] * h) for p, q, h in zip(mid, nrm, half)]
        down = [(p[0] - q[0] * h, p[1] - q[1] * h) for p, q, h in zip(mid, nrm, half)]
        return [up[:-1] + down[::-1][:-1]]
    gap = max(2.4, width * 0.07)
    shapes = []
    for side in (1.0, -1.0):
        outer, inner = [], []
        for k in range(1, n):                       # the vein runs from near the base to near the tip
            p, q, h = mid[k], nrm[k], half[k]
            g = min(gap, h * 0.5)
            outer.append((p[0] + side * q[0] * h, p[1] + side * q[1] * h))
            inner.append((p[0] + side * q[0] * g, p[1] + side * q[1] * g))
        shapes.append([mid[0]] + outer + [mid[n]] + inner[::-1])
    return shapes


def petal(centre, heading, r0, r1, width, n=14):
    """A slender petal: a point toward the middle of the flower, round at its end."""
    ux, uy = math.cos(heading), math.sin(heading)
    out = []
    for k in range(n):
        t = 2 * math.pi * k / n
        s = (1.0 - math.cos(t)) / 2.0               # 0 at the middle of the flower, 1 at the end of the petal
        far = r0 + (r1 - r0) * s
        across = width / 2 * math.sin(t) * (0.35 + 0.65 * s)
        out.append((centre[0] + ux * far - uy * across, centre[1] + uy * far + ux * across))
    return out


def blossom(centre, r, turn=0.0, petals=5):
    """A small open flower: slender petals that do not touch, and a dot in the middle."""
    shapes = [petal(centre, turn + 2 * math.pi * k / petals, r * 0.24, r, r * 0.50) for k in range(petals)]
    shapes.append(disc(centre, r * 0.13, 10))
    return shapes


def bud(base, heading, length):
    """A bud at the end of its stalk: closed, a little plump, with two small leaves under it."""
    shapes = leaf(base, heading, length, length * 0.46, 0.0, vein=False, n=10)
    for side in (1, -1):
        shapes += leaf(base, heading + side * 0.95, length * 0.42, length * 0.16, -side * 0.5, vein=False, n=8)
    return shapes


def curl(start, heading, length, turns, w0, w1, n=44, berry=1.5, lead=1.5):
    """A tendril that winds in on itself and ends in a small berry. With more turns to it, give it
    more places (n), or the innermost turn shows its corners. With a larger `lead` it reaches out
    farther before it begins to wind."""
    pts = [start]
    x, y = start
    for k in range(n):
        t = (k + 0.5) / n
        a = heading + turns * 2 * math.pi * t ** lead
        step = length / n * (1.5 - 1.1 * t)
        x += math.cos(a) * step
        y += math.sin(a) * step
        pts.append((x, y))
    widths = [w0 + (w1 - w0) * k / n for k in range(n + 1)]
    return [ribbon(pts, widths), disc(pts[-1], w1 * berry, 10)]


def leaves_on(pts, places, shapes, base=None):
    """Leaves along a stem. Each place: (how far along the stem, 0 to 1; side, +1 or -1; length;
    how far the leaf leans away from the stem, radians). A leaf points the way the stem grows.
    For a stem with a loop in it, `base` is what looped gave, and "how far along" is counted on
    the stem as it was without the loop."""
    n = len(pts) - 1
    for far, side, length, lean in places:
        k = place(base, far) if base else max(1, min(n - 1, int(round(far * n))))
        a = heading_at(pts, k) + side * lean
        shapes += leaf(pts[k], a, length, length * 0.38, bend=-side * 0.32, vein=length >= 74)


def spray(start, heading, length, bend, w0=7.0, w1=4.2, n=14):
    """A fine stalk; gives its outline, its end and the way it points there."""
    mid = along(start, heading, length, bend, n)
    return stem(mid, w0, w1), mid[-1], heading + bend


UP = -math.pi / 2


def top_ornament():
    """The vine of the upper left corner: up the side, once around in the corner, on toward the top."""
    shapes = []
    first, last = 15.0, 78.5

    def rho(theta):
        s = (theta - first) / (last - first)
        return 995.0 + 118.0 * math.sin(math.pi * s ** 0.92) ** 2
    plain = [polar(first + (last - first) * k / 72, rho(first + (last - first) * k / 72)) for k in range(73)]
    # the vine winds once around where it comes through the corner
    vine, base, top = looped(plain, 0.47, 0.08, 44.0, -1.0)
    shapes += looping_stem(vine, top, 13.0, 4.6, foot=0.10)

    # leaves, by turns on the side of the corner (-1) and on the side of the pond (+1); small where the room is small
    leaves_on(vine, ((0.05, 1, 30, 0.40), (0.105, -1, 46, 0.50), (0.17, 1, 46, 0.42), (0.235, -1, 78, 0.72), (0.31, 1, 70, 0.70),
                     (0.37, -1, 74, 0.80), (0.415, 1, 88, 0.78), (0.535, 1, 60, 0.62),
                     (0.665, 1, 76, 0.74), (0.775, -1, 62, 0.70), (0.80, 1, 58, 0.60), (0.865, -1, 54, 0.56),
                     (0.925, 1, 44, 0.46)), shapes, base)
    shapes += leaf(vine[-1], heading_at(vine, len(vine) - 1) + 0.10, 46, 16, bend=-0.2, vein=False)

    def branch(k, heading, length, bend, end, size, turn=0.3, leaves=()):
        outline, tip, way = spray(vine[k], heading, length, bend)
        shapes.append(outline)
        mid = along(vine[k], heading, length, bend, 14)
        leaves_on(mid, leaves, shapes)
        if end == "blossom":
            shapes.extend(blossom((tip[0] + math.cos(way) * size * 0.2, tip[1] + math.sin(way) * size * 0.2), size, turn))
        else:
            shapes.extend(bud(tip, way, size))

    # held up into the corner: a blossom from the top of the loop, another beside it, and a bud
    branch(top, UP - 0.80, 88, 0.50, "blossom", 38, 0.2, leaves=((0.5, 1, 34, 0.7),))
    branch(place(base, 0.55), UP - 0.05, 96, 0.42, "blossom", 34, 0.9, leaves=((0.5, 1, 32, 0.7),))
    branch(place(base, 0.70), UP + 0.12, 30, 0.30, "bud", 28)

    # tendrils that wind in on themselves: a large one low in the corner, a smaller one between the blossom and the bud
    for far, heading, length, turns, w0, lead in ((0.30, UP - 0.10, 228.0, -1.60, 7.0, 2.2), (0.61, UP - 0.05, 150.0, 1.35, 6.0, 1.8)):
        k = place(base, far)
        shapes += curl(vine[k], heading, length, turns, w0, 4.2, n=72, lead=lead)
    return shapes


def bottom_ornament():
    """The plant of the lower left corner: rooted in the corner, reaching up."""
    shapes = []
    root = (58.0, 1944.0)

    # the stem that climbs the side, and winds once around on its way
    plain = spline([root, (98.0, 1806.0), (126.0, 1664.0), (104.0, 1528.0), (66.0, 1420.0), (50.0, 1336.0)], 13)
    climber, base, top = looped(plain, 0.50, 0.11, 36.0, -1.0)
    shapes += looping_stem(climber, top, 13.0, 4.6)
    leaves_on(climber, ((0.17, -1, 40, 0.60), (0.25, 1, 90, 0.85), (0.33, -1, 54, 0.66),
                        (0.41, 1, 94, 0.86), (0.59, 1, 76, 0.76), (0.66, -1, 46, 0.6),
                        (0.81, -1, 36, 0.5), (0.89, 1, 34, 0.42)), shapes, base)
    shapes += leaf(climber[-1], heading_at(climber, len(climber) - 1) - 0.06, 44, 15, bend=0.15, vein=False)

    # the stem that leans out along the foot of the pond; its tip winds up into a scroll
    runner = spline([root, (160.0, 1896.0), (290.0, 1900.0), (410.0, 1936.0), (500.0, 1954.0), (560.0, 1944.0)], 13)
    shapes.append(stem(runner, 11.5, 4.4))
    leaves_on(runner, ((0.25, -1, 54, 0.80), (0.36, 1, 44, 0.55), (0.50, -1, 60, 0.74),
                       (0.61, 1, 34, 0.45), (0.71, -1, 50, 0.66), (0.81, 1, 28, 0.4)), shapes)
    shapes += curl(runner[-1], heading_at(runner, len(runner) - 1), 120.0, -1.35, 4.4, 3.8, n=72)
    # a small blossom and a bud held up from it
    for far, heading, length, bend, size, turn in ((0.43, UP + 0.22, 92, -0.30, 34, 0.5), (0.60, UP + 0.10, 40, 0.20, 0, 0.0)):
        k = int(round(far * (len(runner) - 1)))
        outline, tip, way = spray(runner[k], heading, length, bend, 6.2, 4.0)
        shapes.append(outline)
        if size:
            shapes += blossom((tip[0] + math.cos(way) * size * 0.2, tip[1] + math.sin(way) * size * 0.2), size, turn)
        else:
            shapes += bud(tip, way, 28)

    # between them, a spray that rises toward the pond and ends in a blossom
    mid = along(root, UP + 0.88, 280, -0.62, 16)
    shapes.append(stem(mid, 9.0, 4.2))
    leaves_on(mid, ((0.34, 1, 46, 0.72), (0.50, -1, 52, 0.72), (0.68, 1, 38, 0.66)), shapes)
    way = UP + 0.88 - 0.62
    shapes += blossom((mid[-1][0] + math.cos(way) * 9, mid[-1][1] + math.sin(way) * 9), 44, 0.55)

    # tendrils that wind in on themselves: from the climbing stem on the side of the edge and, higher, on the side of
    # the pond; and from the spray into the open space under the blossom
    k = place(base, 0.25)
    shapes += curl(climber[k], heading_at(climber, k) - 0.95, 150.0, -1.40, 6.2, 4.0, n=72)
    k = place(base, 0.74)
    shapes += curl(climber[k], heading_at(climber, k) + 0.85, 105.0, 1.20, 5.4, 4.0, n=72)
    k = int(round(0.48 * (len(mid) - 1)))
    shapes += curl(mid[k], UP + 1.62, 150.0, -1.45, 6.2, 4.0, n=72, lead=2.4)

    # the foot: rounded, with one small leaf
    shapes.append(disc(root, 6.5, 12))
    shapes += leaf(root, UP + 0.36, 46, 17, bend=0.3, vein=False)
    return shapes


def area(shape):
    return sum(shape[k][0] * shape[(k + 1) % len(shape)][1] - shape[(k + 1) % len(shape)][0] * shape[k][1]
               for k in range(len(shape))) / 2.0


def path_text(shapes):
    """The outline for WPF: F1 = a place is inside when the outlines around it do not cancel, so
    every shape is given the same way round and overlapping shapes make one."""
    parts = ["F1"]
    for s in shapes:
        if area(s) < 0:
            s = s[::-1]
        parts.append("M" + " ".join("%.1f,%.1f" % p for p in s[:1]) + " L" + " ".join("%.1f,%.1f" % p for p in s[1:]) + " Z")
    return " ".join(parts)


def check(shapes):
    """Nothing in the pond, nothing off the square, nothing over the middle line (where the
    ornament of the other side begins)."""
    nearest_pond, nearest_edge, rightmost = 1e9, 1e9, 0.0
    for s in shapes:
        for x, y in s:
            nearest_pond = min(nearest_pond, math.hypot(x - 1000.0, y - 1000.0) - POND)
            nearest_edge = min(nearest_edge, x, y, 2000.0 - y)
            rightmost = max(rightmost, x)
    return nearest_pond, nearest_edge, rightmost


INK = (38, 66, 44)
PARCHMENT = (239, 227, 196)
WATER = (74, 104, 82)


def picture(shapes, path, size=1100, window=None):
    """All four corners around the pond; or, with a window (left, top, span), a part of the left side large."""
    from PIL import Image, ImageDraw
    k = 3                                           # drawn three times the size and made smaller, for smooth edges
    left, top, span = window if window else (0.0, 0.0, 2000.0)
    scale = size * k / span
    im = Image.new("RGB", (size * k, size * k), PARCHMENT)
    d = ImageDraw.Draw(im)
    d.ellipse([(1000 - POND - left) * scale, (1000 - POND - top) * scale, (1000 + POND - left) * scale, (1000 + POND - top) * scale],
              fill=WATER)
    turns = [lambda p: p] if window else [lambda p: p, lambda p: (2000 - p[0], p[1])]
    for turn in turns:
        for s in shapes:
            d.polygon([((turn(p)[0] - left) * scale, (turn(p)[1] - top) * scale) for p in s], fill=INK)
    im.resize((size, size), Image.LANCZOS).save(path)


if __name__ == "__main__":
    folder = sys.argv[1] if len(sys.argv) > 1 else "."
    top, bottom = top_ornament(), bottom_ornament()
    bad = False
    for name, shapes in (("top", top), ("bottom", bottom)):
        pond, edge, right = check(shapes)
        text = path_text(shapes)
        with open(os.path.join(folder, "ripples_ornament_%s.txt" % name), "w", encoding="ascii", newline="\n") as f:
            f.write(text + "\n")
        print("%s: %d shapes, %d characters; nearest to the pond %.1f (at least %.0f), nearest to the edge %.1f (at least %.0f), "
              "as far right as %.0f (the middle is 1000)" % (name, len(shapes), len(text), pond, CLEAR, edge, EDGE, right))
        if pond < CLEAR or edge < EDGE or right > 960.0:
            print("TOO NEAR: " + name)
            for k, s in enumerate(shapes):
                p, e, r = check([s])
                if p < CLEAR or e < EDGE:
                    print("    shape %d about (%.0f, %.0f): pond %.1f, edge %.1f"
                          % (k, sum(q[0] for q in s) / len(s), sum(q[1] for q in s) / len(s), p, e))
            bad = True
    both = top + bottom
    picture(both, os.path.join(folder, "ripples_ornament.png"))
    picture(both, os.path.join(folder, "ripples_ornament_small.png"), 440)
    picture(top, os.path.join(folder, "ripples_ornament_top.png"), 900, (0.0, 0.0, 860.0))
    picture(bottom, os.path.join(folder, "ripples_ornament_bottom.png"), 900, (0.0, 1140.0, 860.0))
    if bad:
        sys.exit(1)
