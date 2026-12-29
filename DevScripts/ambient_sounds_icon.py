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

"""The ribbon icon of the Ambient Sounds tool: two notes on one beam, and the sound going out from them.

Draws the four pictures the ribbon uses (16 and 32 pixels, for the light and the dark theme of ArcGIS Pro)
with the Pillow library that comes with ArcGIS Pro's Python. Each is drawn at eight times its size and made
small, and saved at 96 dots per inch, the size at which WPF shows a picture pixel for pixel.

    python DevScripts/ambient_sounds_icon.py WildlifeTools [--again] [--sheet picture.png]

WildlifeTools is the add-in's project folder: the pictures go into its Images and DarkImages folders. A
picture that is there is left alone unless --again is given. --sheet also writes one picture with the four
icons enlarged, on the light and on the dark ribbon, to look at.
"""
import os
import sys

from PIL import Image, ImageDraw

root = sys.argv[1]
sheet_path = sys.argv[sys.argv.index("--sheet") + 1] if "--sheet" in sys.argv else None


def icon(size, ink, wave):
    k = 8                                   # drawn eight times the size, then made small
    n = size * k
    im = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    u = n / 32.0                            # the drawing is thought of as 32 across
    big = size >= 32

    def head(cx, cy, rx, ry):               # a note's head, a little turned
        layer = Image.new("RGBA", (n, n), (0, 0, 0, 0))
        ImageDraw.Draw(layer).ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=ink + (255,))
        im.alpha_composite(layer.rotate(22, center=(cx, cy), resample=Image.BICUBIC))

    if big:
        heads = [(7.0 * u, 24.6 * u), (17.4 * u, 21.6 * u)]
        rx, ry, stem, top = 3.5 * u, 2.6 * u, 1.9 * u, [8.4 * u, 5.4 * u]
    else:
        heads = [(7.6 * u, 24.4 * u), (19.0 * u, 21.2 * u)]
        rx, ry, stem, top = 4.4 * u, 3.3 * u, 2.6 * u, [8.6 * u, 5.4 * u]
    for cx, cy in heads:
        head(cx, cy, rx, ry)
    d = ImageDraw.Draw(im)
    xs = []
    for (cx, cy), t in zip(heads, top):
        x = cx + rx - stem * 0.55
        xs.append(x)
        d.rectangle([x - stem / 2, t, x + stem / 2, cy], fill=ink + (255,))
    beam = (4.2 if big else 5.2) * u
    d.polygon([(xs[0] - stem / 2, top[0]), (xs[1] + stem / 2, top[1]), (xs[1] + stem / 2, top[1] + beam),
               (xs[0] - stem / 2, top[0] + beam)], fill=ink + (255,))
    # the sound: arcs that open to the right
    cx, cy = (20.5 if big else 21.5) * u, 13.0 * u
    arcs = [(5.2, 230), (9.4, 150)] if big else [(6.8, 220)]
    wide = int(round((1.7 if big else 2.6) * u))
    for r, alpha in arcs:
        d.arc([cx - r * u, cy - r * u, cx + r * u, cy + r * u], start=-48, end=48, fill=wave + (alpha,), width=wide)
    return im.resize((size, size), Image.LANCZOS)


for folder, ink, wave in (("Images", (38, 84, 50), (24, 116, 138)), ("DarkImages", (168, 214, 172), (140, 214, 228))):
    for size in (16, 32):
        path = os.path.join(root, folder, "AmbientSounds_%d.png" % size)
        assert not os.path.exists(path) or "--again" in sys.argv, path
        icon(size, ink, wave).save(path, dpi=(96, 96))
        print("wrote", path)

if sheet_path:
    # each icon eight times its size and at its own size, on the light and on the dark ribbon
    sheet = Image.new("RGBA", (32 * 8 + 16 * 8 + 120, 2 * (32 * 8 + 20)), (255, 255, 255, 255))
    y = 10
    for folder, back in (("Images", (243, 243, 243, 255)), ("DarkImages", (45, 45, 48, 255))):
        ImageDraw.Draw(sheet).rectangle([0, y - 10, sheet.width, y + 32 * 8 + 10], fill=back)
        x = 14
        for size in (32, 16):
            im = Image.open(os.path.join(root, folder, "AmbientSounds_%d.png" % size)).convert("RGBA")
            sheet.alpha_composite(im.resize((size * 8, size * 8), Image.NEAREST), (x, y))
            x += size * 8 + 14
            sheet.alpha_composite(im, (x, y))
            x += size + 14
        y += 32 * 8 + 20
    sheet.save(sheet_path)
