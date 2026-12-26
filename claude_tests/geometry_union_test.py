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

"""Two shared geometry helpers, measured with ArcGIS's own geometry engine.

1. wildlife_geom.union: a union that does not fail by where its two shapes
   came from (a coordinate system with no authority code; polygons that
   were densified and then projected).
2. clip_tools.with_side_vertices and project_shape: a zone or a mask is
   given vertices along its long straight sides before it is projected,
   so that a side stays where it is in the other coordinate system.

Needs arcpy (run with ArcGIS Pro's Python). Writes nothing.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "WildlifeTools", "Toolboxes"))

import arcpy                                                     # noqa: E402
import clip_tools as CT                                          # noqa: E402
import wildlife_geom as WG                                       # noqa: E402

PASSED, FAILED = [0], [0]


def check(name, ok, detail=""):
    if ok:
        PASSED[0] += 1
    else:
        FAILED[0] += 1
        print("FAIL  {}{}".format(name, "  [{}]".format(detail) if detail else ""))


def box(x0, y0, x1, y1, sr):
    return arcpy.Polygon(arcpy.Array([arcpy.Point(x0, y0), arcpy.Point(x0, y1), arcpy.Point(x1, y1),
                                      arcpy.Point(x1, y0), arcpy.Point(x0, y0)]), sr)


def main():
    wgs = arcpy.SpatialReference(4326)
    utm = arcpy.SpatialReference(32612)                           # WGS 84 / UTM zone 12N (central meridian -111)

    # ---- 1. union ----------------------------------------------------------------------------------------
    a, b = box(0, 0, 10, 10, utm), box(5, 5, 15, 15, utm)
    u = WG.union(a, b)
    check("union: two ordinary squares", abs(u.area - 175.0) < 1e-6, u.area)
    # a home-made coordinate system (no authority code): arcpy's own union raises ValueError there
    own = arcpy.SpatialReference()
    own.loadFromString(
        'PROJCS["Home made",GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984",SPHEROID["WGS_1984",6378137.0,298.257223563]],'
        'PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]],PROJECTION["Lambert_Azimuthal_Equal_Area"],'
        'PARAMETER["False_Easting",0.0],PARAMETER["False_Northing",0.0],PARAMETER["Central_Meridian",-111.3],'
        'PARAMETER["Latitude_Of_Origin",35.2],UNIT["Meter",1.0]]')
    a2, b2 = box(0, 0, 1000, 1000, own), box(500, 500, 1500, 1500, own)
    try:
        a2.union(b2)
        plain = "merged"
    except ValueError:
        plain = "refused"
    u2 = WG.union(a2, b2)
    check("union: in a home-made coordinate system", abs(u2.area - 1750000.0) < 1.0, (plain, u2.area))
    check("union: the result keeps the coordinate system", (u2.spatialReference.name or "") == "Home made",
          u2.spatialReference.name)
    print("  (arcpy's own union in the home-made coordinate system: {})".format(plain))
    # buffers that were densified and then projected (the case of gbif_occurrences._rebuilt)
    merc = arcpy.SpatialReference(3857)
    p1 = arcpy.PointGeometry(arcpy.Point(-12400000.0, 4180000.0), merc).buffer(500.0)
    p2 = arcpy.PointGeometry(arcpy.Point(-12397000.0, 4180000.0), merc).buffer(500.0)
    d1, d2 = WG.densify_curves(p1, 10.0), WG.densify_curves(p2, 10.0)
    g1, g2 = CT.project_geometry(d1, wgs), CT.project_geometry(d2, wgs)
    try:
        g1.union(g2)
        plain = "merged"
    except ValueError:
        plain = "refused"
    u3 = WG.union(g1, g2)
    check("union: two buffers densified and projected", u3 is not None and u3.partCount == 2
          and abs(u3.area - (g1.area + g2.area)) < 1e-6 * u3.area, (plain, u3.partCount, u3.area))
    check("union: arcpy's own union refuses that pair (the reason for the helper)", plain == "refused", plain)
    print("  (arcpy's own union of the two projected buffers: {})".format(plain))

    # ---- 2. vertices along long sides before projecting ----------------------------------------------------
    one = box(-111.5, 45.0, -110.5, 46.0, wgs)                    # one degree each way, 5 vertices
    bare = CT.project_geometry(one, utm)
    full = CT.project_shape(one, utm)
    check("sides: the shape gains vertices", full.pointCount > 100 and bare.pointCount == 5,
          (bare.pointCount, full.pointCount))
    # the middle of the south side, where it truly is in UTM
    mid = CT.project_geometry(arcpy.PointGeometry(arcpy.Point(-111.0, 45.0), wgs), utm).firstPoint
    off_bare = bare.boundary().distanceTo(arcpy.PointGeometry(mid, utm))
    off_full = full.boundary().distanceTo(arcpy.PointGeometry(mid, utm))
    print("  (the middle of the south side of a one-degree rectangle at 45 N, in UTM: {:.1f} m off the "
          "boundary projected by its corners, {:.3f} m off with vertices added)".format(off_bare, off_full))
    check("sides: by its corners alone the side is far off", off_bare > 50.0, off_bare)
    check("sides: with vertices added it is within a meter", off_full < 1.0, off_full)
    # at 80 degrees north the pieces still hold a meter
    high = box(-111.5, 79.5, -110.5, 80.0, wgs)
    mid80 = CT.project_geometry(arcpy.PointGeometry(arcpy.Point(-111.0, 80.0), wgs), utm).firstPoint
    off80 = CT.project_shape(high, utm).boundary().distanceTo(arcpy.PointGeometry(mid80, utm))
    check("sides: within a meter at 80 degrees north", off80 < 1.0, off80)
    # what is left alone
    small = box(-111.01, 45.0, -111.0, 45.01, wgs)
    check("sides: a shape no wider than the step is the same object", CT.with_side_vertices(small) is small)
    circle = arcpy.PointGeometry(arcpy.Point(500000.0, 5000000.0), utm).buffer(5000.0)
    check("sides: a shape with true curves is left to its caller",
          (not circle.hasCurves) or CT.with_side_vertices(circle) is circle, circle.hasCurves)
    pt = arcpy.PointGeometry(arcpy.Point(-111.0, 45.0), wgs)
    check("sides: a point is the same object", CT.with_side_vertices(pt) is pt)
    nosr = arcpy.Polygon(arcpy.Array([arcpy.Point(0, 0), arcpy.Point(0, 9e6), arcpy.Point(9e6, 9e6),
                                      arcpy.Point(0, 0)]))
    check("sides: a shape with no coordinate system is left as it is",
          CT.with_side_vertices(nosr).pointCount == nosr.pointCount)
    feet = arcpy.SpatialReference(2223)                           # NAD 83 / Arizona Central (ft)
    big = box(600000.0, 1400000.0, 900000.0, 1500000.0, feet)     # 300,000 ft wide
    got = CT.with_side_vertices(big)
    longest = max(
        ((got[0][i].X - got[0][i + 1].X) ** 2 + (got[0][i].Y - got[0][i + 1].Y) ** 2) ** 0.5
        for i in range(len(got[0]) - 1))
    check("sides: the step is in the shape's own units (feet)", 6000.0 < longest <= CT.SIDE_M / feet.metersPerUnit + 1e-6,
          longest)

    print("{} passed, {} failed".format(PASSED[0], FAILED[0]))
    return 1 if FAILED[0] else 0


if __name__ == "__main__":
    sys.exit(main())
