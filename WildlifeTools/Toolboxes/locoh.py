# -*- coding: utf-8 -*-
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

"""Local Convex Hull (LoCoH) home-range construction.

Port of the legacy ArcMap VB6 ``LoCoH_Standard`` routine (LoCoH.bas) to arcpy.

Standard (k-) LoCoH (Getz & Wilmers 2004):
  1. For every point, take the focal point plus its k-1 nearest neighbours
     (k points total) and build their convex hull.
  2. Sort the hulls by area, ascending.
  3. Union the hulls cumulatively in that order. Each cumulative union is an
     isopleth; the proportion of all points it encloses is its utilization level.

Parity notes vs. the legacy tool:
  - Nearest-neighbour distances use the Haversine formula for geographic data
    (x=lon, y=lat) and planar distance for projected data -- see wildlife_geom.
  - Hull areas (which drive the sort order) use the spheroid-corrected spherical
    area for geographic data, planar area for projected data.
  - Point counts use an "intersects" test against the cumulative union, matching
    the legacy esriSpatialRelIntersects spatial filter.
"""

import os
import json
from datetime import datetime

import numpy as np
import arcpy

import wildlife_geom as wg
import tool_metadata as tmeta   # shared field-level metadata writer

GETZ_WILMERS_DOI = "https://doi.org/10.1111/j.0906-7590.2004.03835.x"
GETZ_2007_DOI = "https://doi.org/10.1371/journal.pone.0000207"
ADEHABITAT_DOI = "https://doi.org/10.1016/j.ecolmodel.2006.03.017"     # Calenge (2006)

# Same tags authored for the tool metadata, applied to output feature classes.
LOCOH_TAGS = ("home range, LoCoH, local convex hull, utilization distribution, isopleth, "
              "nearest neighbor, wildlife, telemetry, animal movement, point pattern, Getz, Wilmers")

# Symbology template for the cumulative-isopleth output, shipped with the toolbox.
LAYER_TEMPLATE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              "LayerTemplates", "Cumulative_LoCoH_Standard.lyrx")


# ---------------------------------------------------------------------------
# Input
# ---------------------------------------------------------------------------
def read_points(in_features):
    """Read non-empty point geometries into an (N, 2) array of (x, y).

    Returns (xy, spatial_reference, is_geographic). For geographic data x is
    longitude and y is latitude. Every point of a multipoint feature is read
    (explode_to_points); without it SHAPE@XY is the feature's centroid, and a
    multipoint of fifty locations would count as one.
    """
    desc = arcpy.Describe(in_features)
    sr = desc.spatialReference
    is_geographic = (sr is not None and sr.type == "Geographic")

    coords = []
    with arcpy.da.SearchCursor(in_features, ["SHAPE@XY"],
                               explode_to_points=True) as cur:
        for (xy,) in cur:
            if xy is None:
                continue
            x, y = xy
            if x is None or y is None:
                continue
            coords.append((x, y))

    return np.asarray(coords, dtype=float), sr, is_geographic


# ---------------------------------------------------------------------------
# Points at the same location
# ---------------------------------------------------------------------------
# The offset of a point is worked out from the point itself, by arithmetic on
# whole numbers that is the same in every language: the LoCoH Parameter
# Explorer (LocohOffsets.cs) does the same sums, so the tools and the Explorer
# move a point to the same spot. (Until 1.121.85 the offsets came from numpy's
# random generator in the order the points were read, which the Explorer
# could not have repeated.) claude_tests/LocohExplorerTest compares the two.
_MASK64 = 0xFFFFFFFFFFFFFFFF
OFFSET_EARTH_RADIUS = 6371000.79000915          # wildlife_geom.HAVERSINE_RADIUS


def _mix64(z):
    """The finishing step of SplitMix64: 64 bits in, 64 well-stirred bits out."""
    z = (z + 0x9E3779B97F4A7C15) & _MASK64
    z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & _MASK64
    z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & _MASK64
    return z ^ (z >> 31)


def offset_of(x, y, number, attempt, is_geographic, dist_mpu, max_m):
    """Where the point (x, y) goes: (new x, new y), no farther than max_m meters
    from where it was, in a direction and at a distance that depend only on
    its coordinates, on `number` (1 for the second point at a place, 2 for the
    third ...; 0 for a point moved because its hull was a line) and on
    `attempt` (0, or 1 to 3 for the tries at a hull that is a line).
    The distances are spread evenly over a circle of radius max_m."""
    import math
    import struct
    xb = struct.unpack("<Q", struct.pack("<d", float(x) + 0.0))[0]
    yb = struct.unpack("<Q", struct.pack("<d", float(y) + 0.0))[0]
    h = _mix64(_mix64(_mix64(xb) ^ yb) ^ ((int(number) << 8) | (int(attempt) & 0xFF)))
    u_angle = (_mix64(h ^ 1) >> 11) * (1.0 / 9007199254740992.0)       # [0, 1)
    u_dist = (_mix64(h ^ 2) >> 11) * (1.0 / 9007199254740992.0)
    angle = u_angle * 2.0 * math.pi
    dist = float(max_m) * math.sqrt(1.0 - u_dist)                      # (0, max_m]
    east, north = dist * math.cos(angle), dist * math.sin(angle)       # meters
    if is_geographic:
        per_degree = OFFSET_EARTH_RADIUS * math.pi / 180.0
        cos_lat = max(math.cos(float(y) * math.pi / 180.0), 1e-6)
        return float(x) + east / (per_degree * cos_lat), float(y) + north / per_degree
    return float(x) + east / dist_mpu, float(y) + north / dist_mpu


def offset_repeated_points(xy, is_geographic, dist_mpu, max_m):
    """(a copy of xy, the number of points moved): every point at a location
    that an EARLIER point already had is moved up to max_m meters in a random
    direction; the first point of each location stays where it is.

    This is what the adehabitat package for R does with duplicated points in
    its LoCoH functions (Calenge 2006: NNCH displaces them a set amount in a
    random direction; LoCoH.k, LoCoH.r and LoCoH.a of adehabitatHR move them
    slightly at random by default), and T-LoCoH offsets them one map unit by
    default. It is offered because a place recorded many times (a roost, a
    nest box) cannot form a hull: its points are then at one location, the
    hull has no area, and the place can end up outside every isopleth.

    The offset of the second, third ... point at a place comes from the
    place's coordinates and that number (offset_of), not from the order of
    the points: the same points always end up at the same spots, in whatever
    order they are read, whether an individual is analysed alone or with
    others, and in the Parameter Explorer as in the tools. The input features
    are never changed.
    """
    out = np.array(xy, dtype=float, copy=True)
    if not max_m or not max_m > 0:
        return out, 0
    seen, moved = {}, 0
    for i in range(out.shape[0]):
        key = (float(out[i, 0]), float(out[i, 1]))
        number = seen.get(key, 0)
        seen[key] = number + 1
        if number:
            out[i, 0], out[i, 1] = offset_of(key[0], key[1], number, 0, is_geographic, dist_mpu, max_m)
            moved += 1
    return out, moved


def offset_points_in_a_line(original, current, index_sets, is_geographic, dist_mpu, max_m, attempt):
    """(a copy of current, the number of points moved): the points named in
    index_sets, the points of hulls that came out as a line, are each moved up
    to max_m meters in a random direction, like the repeated points.

    A hull is a line when its points lie exactly in one line without being at
    one location: GPS coordinates are recorded in steps, so three fixes apart
    from the rest can share one latitude or one longitude to the last digit
    (three barn owls of 29 each had such a group). offset_repeated_points does
    not move them, since no two are at one location. adehabitat, whose
    treatment of duplicated points that is, does NOT do this; it is done here
    because it serves the same purpose (Jeff, 2026-11-30: only the points of
    such hulls, not every point).

    A point that was already moved (current differs from original) is left
    where it is, so that no point ends farther than max_m from where it was
    recorded. `attempt` (1, 2, 3) gives each try its own offsets. The input
    features are never changed.
    """
    out = np.array(current, dtype=float, copy=True)
    if not max_m or not max_m > 0:
        return out, 0
    wanted = sorted({int(j) for one in index_sets for j in one})
    moved = 0
    for j in wanted:
        if out[j, 0] == original[j, 0] and out[j, 1] == original[j, 1]:
            out[j, 0], out[j, 1] = offset_of(original[j, 0], original[j, 1], 0, attempt,
                                             is_geographic, dist_mpu, max_m)
            moved += 1
    return out, moved


def _fine_sr(sr, factor=100.0):
    """A copy of sr whose coordinate grid and XY tolerance are `factor` times
    finer, for the geometry of points that were offset.

    ArcGIS merges vertices closer than the XY tolerance, about 1 mm in the
    usual spatial reference. Sixty points offset within a meter of one place
    lie centimeters apart, some of them millimeters, and the hulls built on
    them are a few centimeters across: on a real barn owl (RenPc2 of Huysman,
    Castaneda and Johnson 2021, 62 fixes at one place) the union of those
    hulls failed at the 284th hull with the usual tolerance, and ran with one
    100 times finer. The outputs are written to a feature class with the
    usual grid; only the hulls, their unions and the point counts are worked
    out on the finer one. Returns sr itself if the copy cannot be made.
    """
    try:
        clean = _clean_sr(sr)
        fx, fy, units = str(clean.falseOriginAndUnits).split()[:3]
        tol = float(clean.XYTolerance)
        head = str(clean.exportToString()).split(";")[0]
        fine = arcpy.SpatialReference()
        fine.loadFromString("{};{} {} {!r};-100000 10000;-100000 10000;{!r};0.001;0.001;"
                            "IsHighPrecision".format(head, fx, fy, float(units) * factor, tol / factor))
        if not fine.XYTolerance < tol * 0.5:
            return sr
        return fine
    except Exception:
        return sr


# ---------------------------------------------------------------------------
# k from the number of points (Standard)
# ---------------------------------------------------------------------------
def k_from_points(n, multiple):
    """k for n points as `multiple` times the square root of n, to the nearest
    whole number, never less than 3 nor more than n. With multiple = 1 this
    is the starting value k1 of Getz et al. (2007); they report that half the
    square root worked better with 1,000 points, and name two thirds of it as
    a rule that would have come within 50% of the best k."""
    return max(3, min(int(n), int(round(float(multiple) * float(np.sqrt(n))))))


def _k_rule_text(multiple):
    for value, text in ((1.0, "the square root"), (2.0 / 3.0, "two thirds of the square root"),
                        (0.5, "half the square root")):
        if abs(float(multiple) - value) < 1e-9:
            return text
    return "{:g} times the square root".format(float(multiple))


# ---------------------------------------------------------------------------
# One analysis for each individual (the optional Individual ID field)
# ---------------------------------------------------------------------------
class _Unusable(arcpy.ExecuteError):
    """A set of points from which the analysis cannot be made: too few points,
    k greater than their number, no hull that is a polygon. For a whole layer
    it stops the tool with its message, as before. For one individual of
    several, that individual is left out with a warning and the others go on."""


class _Individual(object):
    """The points of one individual: the value of the ID field (None when the
    layer is analysed as a whole), that value as text, and the coordinates."""
    __slots__ = ("value", "label", "xy")

    def __init__(self, value, label, xy):
        self.value, self.label, self.xy = value, label, xy


def _id_key(value):
    """(key, label) for one value of the Individual ID field, or (None, None)
    for a value that names no individual: null, blank text, not a number.

    Text is compared without the spaces around it, and exactly otherwise
    ('Owl 7' and 'owl 7' are two individuals, as they are to a query)."""
    if value is None:
        return None, None
    if isinstance(value, str):
        text = value.strip()
        return (text, text) if text else (None, None)
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            return None, None
        return value, (str(int(value)) if value == int(value) else repr(value))
    if isinstance(value, int):
        return value, str(value)
    text = str(value).strip()                  # a date, a GUID
    return (text, text) if text else (None, None)


def _id_order(key):
    """Sort key for the individuals: numbers by value; text without regard to
    case, and with the digits in it read as numbers (Owl_2 before Owl_10)."""
    if not isinstance(key, str):
        return (0, key)
    import re
    parts = re.split(r"(\d+)", key)            # text, digits, text, ... always in that order
    return (1, [int(p) if i % 2 else p.lower() for i, p in enumerate(parts)], key)


def _find_field(in_features, name):
    """The field of in_features with this name (any case), or an ExecuteError."""
    wanted = str(name).strip().lower()
    for f in arcpy.ListFields(in_features):
        if f.name.lower() == wanted:
            return f
    raise arcpy.ExecuteError(
        "The Individual ID field '{}' is not a field of the input point features.".format(name))


def read_individuals(in_features, individual_field):
    """Read the points of in_features, one set for each value of individual_field.

    Returns (individuals, spatial_reference, is_geographic, n_without_id, field).
    individuals is a list of _Individual in the order of their IDs. Points
    whose ID is null or blank belong to no individual: they are counted in
    n_without_id and left out. Every point of a multipoint feature is read,
    each with its feature's ID.
    """
    desc = arcpy.Describe(in_features)
    sr = desc.spatialReference
    is_geographic = (sr is not None and sr.type == "Geographic")
    field = _find_field(in_features, individual_field)

    coords, labels, without = {}, {}, 0
    with arcpy.da.SearchCursor(in_features, ["SHAPE@XY", field.name],
                               explode_to_points=True) as cur:
        for xy, value in cur:
            if xy is None or xy[0] is None or xy[1] is None:
                continue
            key, label = _id_key(value)
            if key is None:
                without += 1
                continue
            coords.setdefault(key, []).append((xy[0], xy[1]))
            labels[key] = label
    individuals = [_Individual(key, labels[key], np.asarray(coords[key], dtype=float))
                   for key in sorted(coords, key=_id_order)]
    return individuals, sr, is_geographic, without, field


class _OneIndividualMessages(object):
    """The messages object handed to the hull builders while one individual of
    several is analysed: their progress lines are dropped (thirty individuals
    would write hundreds of them), and a warning is passed on with the
    individual's name in front of it."""

    def __init__(self, messages, label):
        self._messages, self._label = messages, label

    def addMessage(self, text):
        pass

    def addWarningMessage(self, text):
        if self._messages is not None:
            self._messages.addWarningMessage('"{}": {}'.format(self._label, text))

    def addErrorMessage(self, text):
        self.addWarningMessage(text)


# ---------------------------------------------------------------------------
# Progress (determinate; standing rule)
# ---------------------------------------------------------------------------
_PROGRESS_PREFIX = ""      # the individual being analysed, when there are several


def _prog_start(label, total):
    try:
        arcpy.SetProgressor("step", _PROGRESS_PREFIX + label, 0, max(int(total), 1), 1)
    except Exception:
        pass


def _prog(done, total):
    # about a hundred updates per pass
    if done == total or done % max(1, int(total) // 100) == 0:
        try:
            arcpy.SetProgressorPosition(int(done))
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Geometry helpers (arcpy side)
# ---------------------------------------------------------------------------
def _extract_rings(polygon):
    """Return all rings of an arcpy polygon as closed lists of (x, y) tuples.

    Interior rings (holes) are included; the ``None`` separators arcpy uses
    between rings within a part are honoured.
    """
    rings = []
    for part in polygon:
        current = []
        for pnt in part:
            if pnt is None:           # ring separator within a part
                if current:
                    if current[0] != current[-1]:
                        current.append(current[0])
                    rings.append(current)
                    current = []
            else:
                current.append((pnt.X, pnt.Y))
        if current:
            if current[0] != current[-1]:
                current.append(current[0])
            rings.append(current)
    return rings


def _polygon_area(geom, is_geographic):
    """Area of an arcpy polygon: spheroid-corrected if geographic, else planar."""
    if is_geographic:
        return wg.geodesic_area(_extract_rings(geom))
    return geom.area


def _density_per_sqkm(count, area, is_geographic, dist_mpu):
    """Point density in points per square kilometer.

    `area` is the value from _polygon_area (square meters for geographic data,
    square CRS-units for projected data); it is converted to square meters, then
    to km2, so the result is always points/km2.
    """
    area_m2 = area if is_geographic else area * (dist_mpu ** 2)
    return (count * 1.0e6 / area_m2) if area_m2 > 0 else 0.0


def _convex_hull(xy_subset, sr):
    """Convex hull (arcpy geometry) of an (m, 2) coordinate array."""
    arr = arcpy.Array([arcpy.Point(float(x), float(y)) for x, y in xy_subset])
    return arcpy.Multipoint(arr, sr).convexHull()


# ---------------------------------------------------------------------------
# Core algorithm
# ---------------------------------------------------------------------------
def build_local_hulls(xy, k, sr, is_geographic, messages=None, lines_out=None):
    """Build one convex hull per point from its k nearest neighbours.

    Returns (hulls, areas) as parallel lists, already sorted by area ascending.
    Degenerate hulls (collinear/duplicate neighbours that do not form a polygon)
    are skipped with a warning.
    """
    n = xy.shape[0]
    x = xy[:, 0]
    y = xy[:, 1]

    hulls = []
    areas = []
    skipped = 0

    _prog_start("Building local convex hulls...", n)
    for i in range(n):
        _prog(i + 1, n)
        if is_geographic:
            dist = wg.haversine_distance(y[i], x[i], y, x)
        else:
            dist = wg.euclidean_distance(x[i], y[i], x, y)
        # k nearest including the focal point itself (distance 0).
        nearest = np.argsort(dist, kind="stable")[:k]
        hull = _convex_hull(xy[nearest], sr)
        if hull is None or hull.type != "polygon" or hull.area == 0:
            skipped += 1
            if lines_out is not None:          # the caller wants the points of such hulls
                lines_out.append(np.array(nearest))
            continue
        hulls.append(hull)
        areas.append(_polygon_area(hull, is_geographic))

        if messages is not None and (i + 1) % 250 == 0:
            messages.addMessage("  ...hulls built for {:,} of {:,} points".format(i + 1, n))

    if skipped and messages is not None and lines_out is None:
        messages.addWarningMessage(
            "{} hull(s) were degenerate (collinear or duplicate points) and skipped.".format(skipped))

    order = np.argsort(np.asarray(areas), kind="stable")
    hulls_sorted = [hulls[j] for j in order]
    areas_sorted = [areas[j] for j in order]
    return hulls_sorted, areas_sorted


def cumulative_unions(hulls_sorted, messages=None):
    """Return the running cumulative union of hulls (ascending area order)."""
    cumulative = []
    acc = hulls_sorted[0]
    cumulative.append(acc)
    _prog_start("Building cumulative isopleths...", len(hulls_sorted))
    for idx, hull in enumerate(hulls_sorted[1:], start=1):
        _prog(idx + 1, len(hulls_sorted))
        try:
            acc = acc.union(hull)
        except ValueError:
            # The geometry engine could not merge the two (shapes with
            # vertices closer than the tolerance): once more, on shapes it
            # has cleaned itself. Until 1.121.84 this stopped the tool with
            # a traceback.
            try:
                acc = acc.buffer(0).union(hull.buffer(0))
            except ValueError:
                raise arcpy.ExecuteError(
                    "The hulls could not be merged into isopleths: hull {:,} of {:,} is too small "
                    "or too thin for the coordinate system's tolerance. If points were offset, "
                    "try a greater offset distance.".format(idx + 1, len(hulls_sorted)))
        cumulative.append(acc)
        if messages is not None and (idx + 1) % 250 == 0:
            messages.addMessage("  ...unioned {:,} of {:,} hulls".format(idx + 1, len(hulls_sorted)))
    return cumulative


def cumulative_point_counts(cumulative, xy, sr):
    """Count input points intersecting each cumulative isopleth.

    Cumulative unions are nested, so each point is assigned to the first (lowest)
    isopleth it intersects; the count at index i is the number of points assigned
    at or below i. Matches the legacy "intersects" semantics.

    The first isopleth of a point is found by halving: because the unions are
    nested, "this isopleth does not touch the point" is true up to some index
    and false from there on, so about log2(m) tests find the index. The test
    itself (isopleth.disjoint(point)) is the one cumulative_point_counts_one_by_one
    asks of every isopleth in turn, and the counts are the same; on 2,619 points
    with k = 10 it is 30 thousand tests in place of some millions (2 seconds in
    place of 140). A point that the widest isopleth does not touch is in none
    of them (its own hull was degenerate and no other hull reaches it).
    """
    n = len(xy)
    m = len(cumulative)
    counts = np.zeros(m, dtype=np.int64)
    widest = cumulative[m - 1]

    _prog_start("Counting the points each isopleth encloses...", n)
    for q, (px, py) in enumerate(xy):
        _prog(q + 1, n)
        pt = arcpy.PointGeometry(arcpy.Point(float(px), float(py)), sr)
        if widest.disjoint(pt):
            continue                               # enclosed by no isopleth
        lo, hi = 0, m - 1                          # cumulative[hi] touches the point
        while lo < hi:
            mid = (lo + hi) // 2
            if cumulative[mid].disjoint(pt):
                lo = mid + 1
            else:
                hi = mid
        counts[lo] += 1
    return np.cumsum(counts)     # cumulative because unions are nested


def cumulative_point_counts_one_by_one(cumulative, xy, sr):
    """The counts of cumulative_point_counts as they were found until version
    1.121.83: every isopleth in turn against every point not yet enclosed.
    Kept as the reference the tests compare the faster search with."""
    point_geoms = [arcpy.PointGeometry(arcpy.Point(float(px), float(py)), sr) for px, py in xy]
    n = len(point_geoms)
    m = len(cumulative)
    first_idx = [m] * n          # m == enclosed by no isopleth
    remaining = list(range(n))
    for i, poly in enumerate(cumulative):
        if not remaining:
            break
        still = []
        for q in remaining:
            if poly.disjoint(point_geoms[q]):
                still.append(q)
            else:
                first_idx[q] = i
        remaining = still

    counts = np.zeros(m, dtype=np.int64)
    for fi in first_idx:
        if fi < m:
            counts[fi] += 1
    return np.cumsum(counts)


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------
# Field definitions as (geodatabase name, type, shapefile name). Shapefile (.dbf)
# field names are capped at 10 characters, so short names are used only when the
# output is a shapefile; geodatabase outputs keep the full descriptive names.
STANDARD_FIELDS = [
    ("Area", "DOUBLE", "Area"),
    ("Point_Count", "LONG", "Point_Cnt"),
    ("Point_Proportion", "DOUBLE", "Point_Prop"),
    ("Pts_per_SqKm", "DOUBLE", "Pts_SqKm"),
]
ADAPTIVE_FIELDS = [
    ("Area", "DOUBLE", "Area"),
    ("Point_Count", "LONG", "Point_Cnt"),
    ("Point_Proportion", "DOUBLE", "Point_Prop"),
    ("Adaptive_Cumulative_Dist", "DOUBLE", "Cum_Dist"),
    ("Pts_per_SqKm", "DOUBLE", "Pts_SqKm"),
]
FIXEDSPHERE_FIELDS = [
    ("Area", "DOUBLE", "Area"),
    ("Point_Count", "LONG", "Point_Cnt"),
    ("Point_Proportion", "DOUBLE", "Point_Prop"),
    ("Sphere_Point_Count", "LONG", "Sphere_Pts"),
    ("Pts_per_SqKm", "DOUBLE", "Pts_SqKm"),
]


def _is_shapefile(out_path):
    # A bare name in a plain folder becomes a shapefile too, not only a path
    # that already ends in .shp (shared, boundary-aware test).
    import mahalanobis as _mh
    return _mh.is_shapefile_target(out_path)


def _field_names(out_path, field_defs):
    """Ordered field names for the target format (short names for shapefiles)."""
    shp = _is_shapefile(out_path)
    return [(d[2] if shp else d[0]) for d in field_defs]


def _clean_sr(sr):
    """A copy of ``sr`` without its dataset-specific XY domain, so the
    output never inherits a cramped domain from the input (hulls can
    reach past the points' recorded domain -> ``coordinates or
    measures are out of bounds`` on insert). locoh deliberately does
    not import mahalanobis, so this mirrors mahalanobis.clean_sr
    inline."""
    try:
        if sr is None or not hasattr(sr, "exportToString"):
            return sr
        s = arcpy.SpatialReference()
        s.loadFromString(str(sr.exportToString()).split(";")[0])
        return s
    except Exception:
        return sr


def _target_type(field_def, shp):
    """(type, length) of a field in the target format. A shapefile has no
    64-bit integer field: there a BIGINTEGER is written as text, which keeps
    every digit (a DOUBLE would not)."""
    ftype = field_def[1]
    length = field_def[3] if len(field_def) > 3 else None
    if ftype == "BIGINTEGER" and shp:
        return "TEXT", 20
    if ftype == "TEXT":
        return "TEXT", min(int(length or 255), 254) if shp else int(length or 255)
    return ftype, None


def _create_polygon_fc(out_path, sr, field_defs):
    out_ws, out_name = os.path.split(out_path)
    arcpy.management.CreateFeatureclass(out_ws, out_name, "POLYGON",
                                        spatial_reference=_clean_sr(sr))
    shp = _is_shapefile(out_path)
    # one AddFields call, not one AddField per field (standing rule)
    rows = []
    for fd in field_defs:
        ftype, length = _target_type(fd, shp)
        rows.append([fd[2] if shp else fd[0], ftype, "", length or "", "", ""])
    arcpy.management.AddFields(out_path, rows)
    if shp:
        # Shapefiles are created with a default "Id" field; drop it now that our own
        # fields exist (a shapefile must always retain at least one attribute field).
        # (Not when "Id" is one of our own: the user's Individual ID field.)
        ours = {fd[2].lower() for fd in field_defs}
        if "id" not in ours and any(f.name.lower() == "id" for f in arcpy.ListFields(out_path)):
            arcpy.management.DeleteField(out_path, "Id")
    return out_path


def _write_rows(out_path, rows, field_defs):
    """rows: iterable of (geometry, value1, value2, ...) matching field_defs order.

    LONG and BIGINTEGER fields are cast to int and TEXT fields to text (cut to
    the field's length); other numeric values are written as-is.
    """
    shp = _is_shapefile(out_path)
    names = _field_names(out_path, field_defs)
    kinds = [_target_type(fd, shp) for fd in field_defs]

    def cast(value, kind):
        ftype, length = kind
        if ftype in ("LONG", "BIGINTEGER"):
            return int(value)
        if ftype == "TEXT":
            text = value if isinstance(value, str) else str(value)
            return text[:length] if length else text
        return value

    with arcpy.da.InsertCursor(out_path, ["SHAPE@"] + names) as cur:
        for row in rows:
            cur.insertRow([row[0]] + [cast(v, kind) for v, kind in zip(row[1:], kinds)])


# Names an Individual ID field may not take in the output: the tool's own
# fields in both spellings, and the fields every feature class has.
_RESERVED_FIELD_NAMES = {
    "area", "point_count", "point_cnt", "point_proportion", "point_prop", "pts_per_sqkm",
    "pts_sqkm", "adaptive_cumulative_dist", "cum_dist", "sphere_point_count", "sphere_pts",
    "shape", "shape_length", "shape_area", "objectid", "fid", "oid",
}


def _id_field_def(field, individuals):
    """Definition of the output's copy of the Individual ID field, in the form
    of the *_FIELDS lists with a length added: (geodatabase name, type,
    shapefile name, length).

    The field keeps the input field's name, so the output joins and queries
    on the same name as the input, unless that name is one of the tool's own:
    then "_ID" is added. Whole numbers stay whole numbers (64-bit ones too),
    decimal numbers stay DOUBLE, and everything else is text as long as the
    longest ID.
    """
    import re
    name = re.sub(r"[^0-9A-Za-z_]", "_", field.name.split(".")[-1]) or "Individual"
    if name[0].isdigit():
        name = "F" + name
    gdb_name = name[:60]
    if gdb_name.lower() in _RESERVED_FIELD_NAMES:
        gdb_name += "_ID"
    shp_name = gdb_name[:10]
    if shp_name.lower() in _RESERVED_FIELD_NAMES:
        shp_name = gdb_name[:7] + "_ID"
    kind = (field.type or "").lower()
    if kind in ("smallinteger", "integer", "oid"):
        return (gdb_name, "LONG", shp_name, None)
    if kind == "biginteger":
        return (gdb_name, "BIGINTEGER", shp_name, None)
    if kind in ("single", "double"):
        return (gdb_name, "DOUBLE", shp_name, None)
    longest = max([len(i.label) for i in individuals] + [1])
    return (gdb_name, "TEXT", shp_name, longest)


def _id_value(individual, id_def):
    """The individual's ID as it is written to the output field."""
    return individual.label if id_def[1] == "TEXT" else individual.value


# ---------------------------------------------------------------------------
# Metadata
# ---------------------------------------------------------------------------
def _long_date():
    now = datetime.now()
    return "{:%B} {}, {}".format(now, now.day, now.year)


CREDITS_2004 = ("Tool by Jeff Jenness, Jenness Enterprises (https://www.jennessent.com). Method: "
                "Getz and Wilmers (2004), " + GETZ_WILMERS_DOI + ".")
CREDITS_2007 = ("Tool by Jeff Jenness, Jenness Enterprises (https://www.jennessent.com). Method: "
                "Getz et al. (2007), " + GETZ_2007_DOI + ", building on Getz and Wilmers (2004), "
                + GETZ_WILMERS_DOI + ".")


def _apply_metadata(out_path, summary, description, credits=None):
    """Set Title (= feature class name), Tags, Summary, Description and Credits."""
    from arcpy import metadata as md
    m = md.Metadata(out_path)
    m.title = arcpy.Describe(out_path).baseName
    m.tags = LOCOH_TAGS
    m.summary = summary
    m.description = description
    if credits:
        m.credits = credits
    m.save()


def _analysis_facts(n, n_hulls, counts, msgs):
    """What the messages and the metadata say of one analysis: its points, its
    isopleths, the hulls that were degenerate, and the points that no isopleth
    encloses. A degenerate hull adds no area (Getz et al. 2007 say the same of
    a point with one neighbour or none in the r- method), so the points whose
    only hulls are degenerate stay outside, and the widest isopleth holds less
    than all of the points. The warning says so, since the row of the widest
    isopleth is otherwise the only place it shows."""
    outside = n - int(counts[-1])
    if outside and msgs is not None:
        if outside == 1:
            said = ("1 of the {:,} points is in no isopleth: its hull was degenerate (repeated or "
                    "collinear locations) and no other hull reaches it.").format(n)
        else:
            said = ("{:,} of the {:,} points are in no isopleth: the hull of each was degenerate "
                    "(repeated or collinear locations) and no other hull reaches it.").format(outside, n)
        msgs.addWarningMessage(
            said + " The widest isopleth holds {:.1%} of the points.".format(counts[-1] / float(n)))
    return {"n": n, "isopleths": n_hulls, "skipped": n - n_hulls, "outside": outside}


def _facts_text(facts):
    """', 508 hulls were degenerate (...) and left out, 398 points are in no
    isopleth (the widest isopleth holds 62.7% of the points)', or '' when
    neither happened."""
    text = ""
    if facts.get("skipped"):
        text += (", 1 hull was" if facts["skipped"] == 1 else ", {:,} hulls were".format(
            facts["skipped"])) + " degenerate (repeated or collinear locations) and left out"
    if facts.get("outside"):
        text += (", 1 point is" if facts["outside"] == 1 else ", {:,} points are".format(
            facts["outside"])) + " in no isopleth (the widest isopleth holds {:.1%} of the points)".format(
                (facts["n"] - facts["outside"]) / float(facts["n"]))
    return text


def _described(description, facts_list, group, params=None):
    """The Description of an output, finished: for a run of one set of points,
    the text with a sentence on degenerate hulls when there were any; for a run
    made for each individual, the text, what the run says of the individuals,
    and a list with a line for each individual (its points, its own value of the
    parameter in `params`, its isopleths, and what was left out)."""
    import html
    offset = ""
    moved = [f for f in facts_list if f.get("offset_text")]
    if moved:
        lined = sum(f.get("lined", 0) for f in moved)
        offset = (" Before the analysis, each point at a location that an earlier point already had "
                  "was offset by up to {} in a random direction ({:,} point(s) in all), as the "
                  "adehabitat package for R does with duplicated points (Calenge 2006, {}).").format(
                      moved[0]["offset_text"], sum(f.get("moved", 0) for f in moved), ADEHABITAT_DOI)
        if lined:
            offset += (" The points of each hull that still had no area, because they lay exactly "
                       "in one line, were offset in the same way ({:,} point(s) in all); adehabitat "
                       "does not do this, but it serves the same purpose.").format(lined)
        offset += " The input points themselves were not changed."
    if group is None:
        extra = _facts_text(facts_list[0]) if facts_list else ""
        return description + offset + (" " + extra[2:] + "." if extra else "")
    items = []
    for i, (label, facts) in enumerate(group.members):
        line = "{}: {:,} points".format(label, facts.get("n", 0))
        if params:
            line += ", " + params[i]
        line += ", {:,} isopleths".format(facts.get("isopleths", 0))
        if facts.get("offset_text"):
            line += ", {:,} repeated point(s) offset".format(facts.get("moved", 0))
            if facts.get("lined"):
                line += ", {:,} point(s) in a line offset".format(facts["lined"])
        line += _facts_text(facts)
        items.append("<li>" + html.escape(line, quote=False) + "</li>")
    return ("<p>" + html.escape(description + group.sentence() + offset, quote=False) + "</p>"
            + "<p><b>The individuals:</b></p><ul>" + "".join(items) + "</ul>")


# Per-field descriptions for the LoCoH outputs (keyed by geodatabase field name;
# shapefile short names are mapped to these automatically).
_FIELD_DESCRIPTIONS = {
    "Area": "Area of this polygon, in square meters for geographic input (computed on "
            "the spheroid) or in square map units for projected input.",
    "Point_Count": "Number of input points enclosed by this polygon: the cumulative "
                   "count for isopleths, or the hull's own neighbour count for "
                   "individual hulls.",
    "Point_Proportion": "Proportion of all input points enclosed (Point_Count divided "
                        "by the total number of input points).",
    "Pts_per_SqKm": "Point density within this polygon, in input points per square "
                    "kilometre.",
    "Adaptive_Cumulative_Dist": "The adaptive cumulative neighbour distance (the 'a' "
                                "length) at which this hull closed, in the chosen "
                                "reporting unit.",
    "Sphere_Point_Count": "Number of input points within the fixed sphere-of-influence "
                          "radius (r) of the focal point.",
}
_ENTITY_ISOPLETH = ("Cumulative Local Convex Hull (LoCoH) home-range isopleths: nested "
                    "polygons that each enclose a given proportion of the input points.")
_ENTITY_HULLS = ("Individual Local Convex Hull (LoCoH) hulls, one per input point, each "
                 "built from that point's local neighbourhood.")


def _apply_field_metadata(out_path, field_defs, is_isopleth, group=None):
    """Write entity + per-field descriptions onto a LoCoH output (handles shapefile
    short field names). `group` is the _Group of a run made for each individual,
    whose ID field is described and whose counts are of one individual's points."""
    names = _field_names(out_path, field_defs)
    descriptions = dict(_FIELD_DESCRIPTIONS)
    entity = _ENTITY_ISOPLETH if is_isopleth else _ENTITY_HULLS
    if group is not None:
        descriptions[group.id_def[0]] = (
            "The individual this polygon belongs to: the value of the field '{}' of the "
            "input points from which it was built.".format(group.field_name))
        descriptions["Point_Count"] = (
            "Number of the individual's points enclosed by this polygon: the cumulative "
            "count for isopleths, or the hull's own neighbour count for individual hulls.")
        descriptions["Point_Proportion"] = (
            "Proportion of the individual's points enclosed (Point_Count divided by the "
            "number of points of that individual).")
        entity += (" The analysis was made separately for each individual, and each "
                   "polygon belongs to one individual.")
    fields = [{"name": actual, "description": descriptions[fd[0]]}
              for fd, actual in zip(field_defs, names) if fd[0] in descriptions]
    tmeta.set_entity_and_fields(out_path, entity=entity, fields=fields)


class _Group(object):
    """What a run made for each individual has to say in its outputs."""

    def __init__(self, field_name, id_def, analysed, left_out, without_id, members=None):
        self.field_name = field_name    # the Individual ID field of the input
        self.id_def = id_def            # its copy in the output (_id_field_def)
        self.analysed = analysed        # number of individuals analysed
        self.left_out = left_out        # number that could not be analysed
        self.without_id = without_id    # points with no value in the field
        self.members = members or []    # (label, facts) of each individual analysed

    def defs(self, field_defs):
        """The output's fields: the ID first, then the tool's own."""
        return [self.id_def] + [tuple(fd) for fd in field_defs]

    def sentence(self):
        """For the Description of the outputs."""
        s = (" The analysis was made separately for each of {:,} individuals named by the "
             "field '{}' of the input points. The field '{}' of each polygon names its "
             "individual, and its point count and point proportion are of that "
             "individual's own points.").format(self.analysed, self.field_name, self.id_def[0])
        if self.left_out:
            s += (" {:,} individual(s) were left out because the analysis could not be made "
                  "from their points (see the messages of the run).").format(self.left_out)
        if self.without_id:
            s += " {:,} point(s) with no value in that field were left out.".format(self.without_id)
        return s


def _range_text(values, unit):
    """'1,234.50 Meters' for one value, '900.00 to 1,234.50 Meters' for several."""
    lo, hi = min(values), max(values)
    if abs(hi - lo) < 0.005:
        return "{:,.2f} {}".format(lo, unit)
    return "{:,.2f} to {:,.2f} {}".format(lo, hi, unit)


def write_metadata(out_path, in_base_name, k, n_points, is_geographic, individual_hulls, is_isopleth,
                   group=None, facts_list=None, k_multiple=None):
    """k_multiple: None when k was given as a number; otherwise the multiple
    of the square root of the number of points that k was set to, for each
    set of points from its own number (facts_list holds each k)."""
    ks = [f.get("k", k) for f in (facts_list or [])] or [k]
    if k_multiple is None:
        k_phrase = ("{} (each local hull is built from a focal point and its {} nearest "
                    "neighbours)").format(k, k - 1)
    elif group is None:
        k_phrase = ("{}, set automatically to {} of the number of points (each local hull is "
                    "built from a focal point and its {} nearest neighbours)").format(
                        ks[0], _k_rule_text(k_multiple), ks[0] - 1)
    else:
        k_phrase = ("set automatically, for each individual, to {} of the number of that "
                    "individual's points (k = {}; each local hull is built from a focal point "
                    "and its k - 1 nearest neighbours)").format(
                        _k_rule_text(k_multiple),
                        str(min(ks)) if min(ks) == max(ks) else "{} to {}".format(min(ks), max(ks)))
    coord_kind = "geographic" if is_geographic else "projected"
    method = "Haversine (spherical) formula" if is_geographic else "planar (Euclidean) distance"
    product = ("dissolved cumulative isopleth polygons" if is_isopleth
               else "individual local convex hulls")

    summary = (
        'Local Convex Hulls, calculated according to methods described by Wayne M. '
        'Getz and Christopher C. Wilmers in their 2004 manuscript "A local '
        'nearest-neighbor convex-hull construction of home ranges and utilization '
        'distributions" (see {doi}). Hulls calculated from {base} on {date}.'
    ).format(doi=GETZ_WILMERS_DOI, base=in_base_name, date=_long_date())

    description = (
        "This feature class contains the {product} from a Standard (k-) Local "
        "Convex Hull (LoCoH) home-range analysis. "
        "Input point features: '{base}' ({coord} coordinate system; "
        "nearest-neighbour distances computed using the {method}). "
        "Number of nearest neighbours (k): {k_phrase}. "
        "{n:,} points were used in the analysis. "
        "The optional individual-hull output was {hulls}."
    ).format(product=product, base=in_base_name, coord=coord_kind, method=method,
             k_phrase=k_phrase, n=n_points,
             hulls=("also created" if individual_hulls else "not created"))
    if group is not None:
        _apply_field_metadata(out_path, group.defs(STANDARD_FIELDS), is_isopleth, group)
    else:
        _apply_field_metadata(out_path, STANDARD_FIELDS, is_isopleth)
    _apply_metadata(out_path, summary,
                    _described(description, facts_list or [], group,
                               ["k = {}".format(v) for v in ks] if group else None),
                    CREDITS_2004)


def write_metadata_adaptive(out_path, in_base_name, a_report, report_unit, used_max,
                            n_points, is_geographic, individual_hulls, is_isopleth,
                            group=None, a_values=None, facts_list=None, a_multiple=1.0):
    """a_values: for a run made for each individual, every individual's own
    length in the reporting unit. a_multiple: the multiple of the maximum
    distance between two points that the automatic length was set to."""
    coord_kind = "geographic" if is_geographic else "projected"
    method = ("Haversine (spherical) formula" if is_geographic
              else "planar distance converted to meters")
    product = ("dissolved cumulative isopleth polygons" if is_isopleth
               else "individual local convex hulls")
    of_what = ("the maximum distance" if a_multiple == 1.0
               else "{:g} times the maximum distance".format(a_multiple))
    if group is not None and used_max:
        a_phrase = ("set automatically, for each individual, to {} between "
                    "any pair of that individual's points ({})").format(
                        of_what, _range_text(a_values or [a_report], report_unit))
    else:
        a_phrase = ("set automatically to {of} between any pair of points "
                    "({a:,.2f} {unit})" if used_max
                    else "specified as {a:,.2f} {unit}").format(of=of_what, a=a_report,
                                                                unit=report_unit)

    summary = (
        'Adaptive (a-) Local Convex Hulls, calculated according to methods described by '
        'Wayne M. Getz et al. in their 2007 manuscript "LoCoH: nonparametric kernel '
        'methods for constructing home ranges and utilization distributions" (see {doi2007}), '
        'building on Getz and Wilmers (2004, see {doi2004}). Hulls calculated from {base} on {date}.'
    ).format(doi2007=GETZ_2007_DOI, doi2004=GETZ_WILMERS_DOI, base=in_base_name, date=_long_date())

    description = (
        "This feature class contains the {product} from an Adaptive (a-) Local Convex "
        "Hull (LoCoH) home-range analysis. Each local hull is built from a focal point "
        "and its nearest neighbours, adding neighbours in order of increasing distance "
        "until their cumulative distance reaches the maximum cumulative length a. "
        "The value of a was {a_phrase}. "
        "Input point features: '{base}' ({coord} coordinate system; distances computed "
        "using the {method}). {n:,} points were used in the analysis. "
        "Cumulative distances are reported in {unit}. "
        "The optional individual-hull output was {hulls}."
    ).format(product=product, a_phrase=a_phrase, base=in_base_name, coord=coord_kind,
             method=method, n=n_points, unit=report_unit,
             hulls=("also created" if individual_hulls else "not created"))
    if group is not None:
        _apply_field_metadata(out_path, group.defs(ADAPTIVE_FIELDS), is_isopleth, group)
    else:
        _apply_field_metadata(out_path, ADAPTIVE_FIELDS, is_isopleth)
    params = (["a = {:,.2f} {}".format(v, report_unit) for v in a_values]
              if group is not None and a_values else None)
    _apply_metadata(out_path, summary, _described(description, facts_list or [], group, params),
                    CREDITS_2007)


def write_layer_file(out_fc, messages=None):
    """Create a .lyrx beside out_fc, styled by the cumulative-isopleth template
    (graduated colors by point proportion).

    Works for geodatabase and shapefile outputs: the template renderer is retargeted
    to the output's proportion field (Point_Proportion in a gdb, Point_Prop in a
    shapefile). The .lyrx is written to the folder containing the output workspace
    (layer files cannot live inside a gdb). Returns the .lyrx path, or None on failure.
    """
    if not os.path.exists(LAYER_TEMPLATE):
        if messages is not None:
            messages.addWarningMessage("Layer-file template not found; skipping layer file.")
        return None
    ws = os.path.dirname(out_fc)
    name = arcpy.Describe(out_fc).baseName
    # Normalized before the suffix test (trailing separators / forward slashes
    # defeat a bare endswith); locoh deliberately does not import mahalanobis,
    # so this mirrors mahalanobis.is_gdb_workspace inline.
    ws_norm = ws.lower().replace("/", "\\").rstrip("\\")
    if ws_norm.split("\\", 1)[0] in ("memory", "in_memory"):
        return None                    # no on-disk home for a side .lyrx
    # The folder that HOLDS the geodatabase, wherever in the geodatabase the
    # output is. For an output in a FEATURE DATASET (x.gdb\animals) this was
    # the dataset's own path: Save To Layer File then made a plain folder
    # "animals" inside the geodatabase's folder, and from then on the feature
    # dataset listed nothing and nothing could be made in it, until that
    # folder was taken out again (found 2 December 2026). The tools suggest
    # the dataset whenever the input points are in one.
    # (The geodatabase is looked for in the path AS WRITTEN, blind to case.
    # A position found in the lower-cased path cut it one letter late for
    # every capital dotted I before the geodatabase, a folder İzmir, since
    # that letter is two characters in lower case: 3 December 2026.)
    import re
    lyr_dir = ws
    ws_whole = ws.replace("/", "\\").rstrip("\\")
    _ends = [m.end() for m in re.finditer(r"\.(?:gdb|sde)(?=\\|\Z)", ws_whole,
                                          re.IGNORECASE | re.ASCII)]
    if _ends:
        lyr_dir = os.path.dirname(ws_whole[:_ends[-1]])
    out_lyrx = os.path.join(lyr_dir, name + ".lyrx")
    prop_field = "Point_Prop" if _is_shapefile(out_fc) else "Point_Proportion"
    tmp = "loc_locoh_tmp_layer"            # unique name; renamed in the .lyrx below

    # Step 1: base layer file carrying the correct data connection for this output.
    try:
        try:
            arcpy.management.Delete(tmp)
        except Exception:
            pass
        arcpy.management.MakeFeatureLayer(out_fc, tmp)
        if os.path.exists(out_lyrx):      # SaveToLayerFile refuses to overwrite
            try:
                import mahalanobis as _mh_said
                _mh_said.say_shared_lyrx(out_lyrx, out_fc, messages)
            except Exception:
                pass
            os.remove(out_lyrx)
        arcpy.management.SaveToLayerFile(tmp, out_lyrx, "RELATIVE")
    except Exception as e:
        if messages is not None:
            messages.addWarningMessage("Could not create layer file: {}".format(e))
        return None
    finally:
        try:
            arcpy.management.Delete(tmp)
        except Exception:
            pass

    # Step 2: splice in the template renderer (retargeted to the proportion field)
    # and carry over layer-level styling such as transparency.
    try:
        with open(LAYER_TEMPLATE, encoding="utf-8") as f:
            tmpl_ld = json.load(f)["layerDefinitions"][0]
        renderer = tmpl_ld["renderer"]
        renderer["field"] = prop_field
        renderer["heading"] = prop_field
        for vv in renderer.get("visualVariables", []):
            vei = vv.get("valueExpressionInfo")
            if vei and "expression" in vei:
                vei["expression"] = "$feature." + prop_field
        with open(out_lyrx, encoding="utf-8") as f:
            lyr = json.load(f)
        out_ld = lyr["layerDefinitions"][0]
        out_ld["renderer"] = renderer
        out_ld["name"] = name
        if "transparency" in tmpl_ld:                 # layer transparency (e.g. 20%)
            out_ld["transparency"] = tmpl_ld["transparency"]
        with open(out_lyrx, "w", encoding="utf-8") as f:
            json.dump(lyr, f)
    except Exception as e:
        if messages is not None:
            messages.addWarningMessage(
                "Layer file created but symbology could not be applied: {}".format(e))
    import mahalanobis as _mh
    return _mh.ensure_label_class(out_lyrx, messages)


# ---------------------------------------------------------------------------
# Output Coordinate System environment
# ---------------------------------------------------------------------------
def _reproject_in_place(fc, src_sr, messages=None):
    """Honor the Output Coordinate System environment as a last step.

    If arcpy.env.outputCoordinateSystem is set and differs from src_sr, reproject the
    finished output feature class in place. Only the geometry is transformed; the Area,
    count, density and distance attributes were measured in the input coordinate system
    (Haversine/spheroidal for geographic, planar for projected) and are preserved.
    """
    if not fc:
        return
    target = arcpy.env.outputCoordinateSystem
    if target is None:
        return

    def _same(a, b):
        if a is None or b is None:
            return False
        if getattr(a, "factoryCode", 0) and getattr(b, "factoryCode", 0):
            return a.factoryCode == b.factoryCode
        return (a.name or "") == (b.name or "")

    if _same(target, src_sr):
        return
    try:
        base = arcpy.Describe(fc).baseName
        import clip_tools as _ct
        # Produce, then swap: the projected copy is written BESIDE the output
        # (same workspace and format) before the original is removed, so a
        # failure part-way never leaves the user with no output at all.
        ws, name = os.path.split(str(fc))
        stem, ext = os.path.splitext(name)
        sibling = arcpy.CreateUniqueName(stem + "_prj" + ext, ws)
        arcpy.management.Project(fc, sibling, target,
                                 _ct.transformation_name(src_sr, target) or "")
        arcpy.management.Delete(fc)
        arcpy.management.Rename(sibling, fc)
        if messages is not None:
            messages.addMessage(
                "Reprojected {} to {} (Output Coordinate System).".format(
                    base, target.name))
    except Exception as e:
        if messages is not None:
            messages.addWarningMessage("Could not reproject output: {}".format(e))


# ---------------------------------------------------------------------------
# The run shared by the three variants
# ---------------------------------------------------------------------------
def _run(variant, in_features, individual_field, out_isopleths, out_hulls, messages,
         field_defs, analyse, write_meta, offset_m=None, offset_text=None):
    """Read the points, analyse them, and write the outputs: as one set, or,
    with an Individual ID field, as one set for each individual.

    analyse(xy, sr, is_geographic, dist_mpu, messages, say, lines=None) returns
        None when `lines` is a list and some hulls came out as a line (it has
        then put the indices of their points into the list); otherwise
        (iso_rows, hull_rows, facts). iso_rows are the cumulative isopleths,
        largest first; hull_rows the individual hulls; each row is (geometry,
        Area, Point_Count, Point_Proportion, ...) in the order of field_defs.
        facts is what the metadata needs to know of this analysis, with an
        optional "note" for the message line of an individual. It raises
        _Unusable when the analysis cannot be made from these points.
    write_meta(out_path, is_isopleth, hulls_made, in_base, n_points,
        is_geographic, facts_list, group) writes an output's metadata.

    Returns the path of the isopleths' layer file, or None.
    """
    global _PROGRESS_PREFIX

    def log(msg):
        if messages is not None:
            messages.addMessage(msg)

    def warn(msg):
        if messages is not None:
            messages.addWarningMessage(msg)

    grouped = bool(individual_field)
    without, field = 0, None
    if grouped:
        individuals, sr, is_geographic, without, field = read_individuals(
            in_features, individual_field)
    else:
        xy, sr, is_geographic = read_points(in_features)
        individuals = [_Individual(None, None, xy)] if xy.shape[0] else []
    n_read = sum(ind.xy.shape[0] for ind in individuals)
    if n_read == 0:
        raise arcpy.ExecuteError(
            "Input contains no non-empty point features."
            + (" (No point has a value in the field '{}'.)".format(field.name) if grouped else ""))
    dist_mpu = None if is_geographic else float(sr.metersPerUnit)
    kind = "geographic" if is_geographic else "projected"
    if grouped:
        log("Read {:,} points of {:,} individuals, named by the field '{}' ({} coordinate "
            "system). The analysis is made separately for each individual.".format(
                n_read, len(individuals), field.name, kind))
        if without:
            warn("{:,} point(s) have no value in the field '{}' and were left out.".format(
                without, field.name))
    else:
        log("Read {:,} points ({} coordinate system).".format(n_read, kind))
    if grouped and offset_m:
        log("Each point at a location that an earlier point of the same individual already had is "
            "offset by up to {} in a random direction, and so are the points of any hull that "
            "still comes out as a line. The input points are not changed.".format(offset_text))

    def analysed(ind, msgs, say, tell):
        """analyse() for one set of points. With the offset chosen (offset_m)
        the analysis is made on a COPY of the points in which
          1. each point at a location an earlier point already had is moved
             up to offset_m meters (offset_repeated_points), and then
          2. the points of any hull that still comes out as a line are moved
             in the same way (offset_points_in_a_line), and the hulls are
             built again. adehabitat, whose treatment of duplicated points
             step 1 is, does not do step 2; it serves the same purpose.
        The counts are of that copy; ind.xy, and the input, stay as they
        were. `tell`, when given, is told of each step in words."""
        if not offset_m:
            return analyse(ind.xy, sr, is_geographic, dist_mpu, msgs, say)
        xy_i, moved = offset_repeated_points(ind.xy, is_geographic, dist_mpu, offset_m)
        if tell:
            tell("Offset {:,} point(s) at a location that an earlier point already had, by "
                 "up to {} in a random direction. The input points are not changed.".format(
                     moved, offset_text))
        lined, result = 0, None
        for attempt in (1, 2, 3):
            lines = []
            sr_i = _fine_sr(sr) if (moved or lined) else sr        # see _fine_sr
            result = analyse(xy_i, sr_i, is_geographic, dist_mpu, msgs, say, lines)
            if result is not None:
                break
            xy_i, more = offset_points_in_a_line(ind.xy, xy_i, lines, is_geographic, dist_mpu,
                                                 offset_m, attempt)
            if not more:
                break
            lined += more
            if tell:
                tell("{:,} hull(s) came out as a line, their points lying exactly in one line: "
                     "offset those {:,} point(s) in the same way, and building the hulls "
                     "again.".format(len(lines), more))
        if result is None:
            # Still a line after three tries, or no point left that may be
            # moved: as without the offset, with the usual warning.
            sr_i = _fine_sr(sr) if (moved or lined) else sr
            result = analyse(xy_i, sr_i, is_geographic, dist_mpu, msgs, say)
        result[2].update({"moved": moved, "lined": lined, "offset_text": offset_text})
        return result

    done = []                  # (individual, iso_rows, hull_rows, facts)
    left_out = 0
    try:
        for number, ind in enumerate(individuals, start=1):
            if not grouped:
                done.append((ind,) + tuple(analysed(ind, messages, log, log)))
                continue
            n_i = ind.xy.shape[0]
            _PROGRESS_PREFIX = '"{}" ({:,} of {:,}): '.format(ind.label, number, len(individuals))
            try:
                if n_i < 3:
                    raise _Unusable("a hull needs at least 3 points.")
                iso_rows, hull_rows, facts = analysed(
                    ind, _OneIndividualMessages(messages, ind.label), lambda _msg: None, None)
                if offset_m:
                    facts["note"] = (facts.get("note", "")
                                     + ", {:,} repeated point(s) offset".format(facts["moved"])
                                     + ("" if not facts["lined"] else
                                        ", {:,} point(s) in a line offset".format(facts["lined"])))
            except _Unusable as e:
                left_out += 1
                warn('Individual "{}" ({:,} point{}) was left out: {}'.format(
                    ind.label, n_i, "" if n_i == 1 else "s", e))
                continue
            done.append((ind, iso_rows, hull_rows, facts))
            log('  {:,} of {:,}: "{}", {:,} points, {:,} isopleths{}.'.format(
                number, len(individuals), ind.label, n_i, len(iso_rows), facts.get("note", "")))
    finally:
        _PROGRESS_PREFIX = ""
    if not done:
        raise arcpy.ExecuteError(
            "None of the {:,} individuals could be analysed. The warnings above say why "
            "each was left out.".format(len(individuals)))

    group, defs = None, field_defs
    if grouped:
        group = _Group(field.name, _id_field_def(field, [d[0] for d in done]),
                       len(done), left_out, without,
                       members=[(d[0].label, d[3]) for d in done])
        defs = group.defs(field_defs)

    def rows_of(which, largest_first):
        """All the rows of one output: 1 = isopleths, 2 = individual hulls."""
        if not grouped:
            return done[0][which]
        pairs = [(d[0], row) for d in done for row in d[which]]
        if largest_first:
            # One drawing order for all the individuals together: the widest
            # isopleths first (by proportion of the individual's points), so
            # the cores of every individual are drawn over the outer
            # isopleths of the others. The sort is stable and an individual's
            # own rows already run from its widest isopleth to its smallest,
            # so their order among themselves is exactly as it was. (Area is
            # NOT part of the key: two isopleths of one individual can be the
            # same polygon, their areas one bit apart either way.)
            pairs.sort(key=lambda p: -float(p[1][3]))
        return [(row[0], _id_value(ind, group.id_def)) + tuple(row[1:]) for ind, row in pairs]

    n_used = sum(d[0].xy.shape[0] for d in done)
    facts_list = [d[3] for d in done]
    in_base = arcpy.Describe(in_features).baseName

    # --- primary output: dissolved cumulative isopleths -----------------
    # Written largest -> smallest so nested isopleths stack with smaller on top.
    log("Writing isopleth polygons: {}".format(out_isopleths))
    iso_all = rows_of(1, True)
    _create_polygon_fc(out_isopleths, sr, defs)
    _write_rows(out_isopleths, iso_all, defs)
    _reproject_in_place(out_isopleths, sr, messages)
    write_meta(out_isopleths, True, bool(out_hulls), in_base, n_used, is_geographic,
               facts_list, group)
    iso_lyrx = write_layer_file(out_isopleths, messages)
    if iso_lyrx:
        log("Created layer file: {}".format(iso_lyrx))

    # --- optional output: individual hulls ------------------------------
    if out_hulls:
        log("Writing individual hulls: {}".format(out_hulls))
        _create_polygon_fc(out_hulls, sr, defs)
        _write_rows(out_hulls, rows_of(2, False), defs)
        _reproject_in_place(out_hulls, sr, messages)
        write_meta(out_hulls, False, True, in_base, n_used, is_geographic, facts_list, group)

    if grouped:
        log("LoCoH ({}) complete: {:,} isopleths for {:,} individuals{}.".format(
            variant, len(iso_all), len(done),
            "" if not left_out else " ({:,} left out)".format(left_out)))
    else:
        log("LoCoH ({}) complete: {:,} isopleths.".format(variant, len(iso_all)))
    return iso_lyrx


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def run_locoh_standard(in_features, k, out_isopleths, out_hulls=None, messages=None,
                       individual_field=None, k_multiple=None, offset_m=None, offset_text=None):
    """Standard (k-) LoCoH.

    individual_field: an optional field of in_features that names the
        individual each point belongs to. With it the analysis is made
        separately for each individual, and the outputs carry the field.
        The same k is used for every individual, unless k_multiple is given;
        one with fewer than k points is left out with a warning.
    k_multiple: None to use k as given. Otherwise k is this multiple of the
        square root of the number of points (k_from_points), and the k
        argument is not used: 1 is the starting value of Getz et al. (2007),
        and they also name two thirds and half of the square root. With an
        Individual ID field each individual gets its own k from its own
        number of points.
    offset_m, offset_text: see _run and offset_repeated_points.
    """
    by_rule = k_multiple is not None
    if by_rule and not float(k_multiple) > 0:
        raise arcpy.ExecuteError("The multiple of the square root of the number of points must be "
                                 "greater than zero.")
    k_given = int(k) if k is not None else 0

    def analyse(xy, sr, is_geographic, dist_mpu, msgs, say, lines=None):
        n = xy.shape[0]
        k = k_from_points(n, k_multiple) if by_rule else k_given
        if k < 3:
            raise arcpy.ExecuteError("Number of nearest neighbours (k) must be at least 3.")
        if k > n:
            raise _Unusable("k ({}) cannot exceed the number of points ({}).".format(k, n))
        if by_rule:
            say("k = {} ({} of the number of points, {:,}).".format(k, _k_rule_text(k_multiple), n))

        say("Pass 1: building local convex hulls...")
        hulls_sorted, areas_sorted = build_local_hulls(xy, k, sr, is_geographic, msgs, lines)
        if lines:
            return None            # hulls that are lines: _run offsets their points and asks again
        if not hulls_sorted:
            raise _Unusable("No valid convex hulls could be built from the input.")

        say("Pass 2: building cumulative isopleths...")
        cumulative = cumulative_unions(hulls_sorted, msgs)

        say("Pass 3: counting enclosed points and measuring areas...")
        counts = cumulative_point_counts(cumulative, xy, sr)
        iso_areas = [_polygon_area(geom, is_geographic) for geom in cumulative]
        proportions = counts / float(n)

        iso_rows = [(cumulative[i], iso_areas[i], counts[i], proportions[i],
                     _density_per_sqkm(counts[i], iso_areas[i], is_geographic, dist_mpu))
                    for i in range(len(cumulative) - 1, -1, -1)]
        # Each hull reports its OWN statistics over its OWN area: every k-LoCoH
        # hull is built from exactly k points (the focal point and its k-1 nearest
        # neighbours), so Point_Count is k and Pts_per_SqKm is k over the hull area.
        k_prop = k / float(n)
        hull_rows = [(hulls_sorted[i], areas_sorted[i], k, k_prop,
                      _density_per_sqkm(k, areas_sorted[i], is_geographic, dist_mpu))
                     for i in range(len(hulls_sorted))]
        facts = _analysis_facts(n, len(hulls_sorted), counts, msgs)
        facts["k"] = k
        if by_rule:
            facts["note"] = ", k = {}".format(k)
        return iso_rows, hull_rows, facts

    def write_meta(out_path, is_isopleth, hulls_made, in_base, n_points, is_geographic,
                   facts_list, group):
        write_metadata(out_path, in_base, k_given, n_points, is_geographic,
                       individual_hulls=hulls_made, is_isopleth=is_isopleth, group=group,
                       facts_list=facts_list, k_multiple=k_multiple)

    return _run("Standard", in_features, individual_field, out_isopleths, out_hulls, messages,
                STANDARD_FIELDS, analyse, write_meta, offset_m=offset_m, offset_text=offset_text)


# ---------------------------------------------------------------------------
# Adaptive (a-) LoCoH
# ---------------------------------------------------------------------------
def _focal_distances_m(xy, i, is_geographic, dist_mpu):
    """Distances (meters) from point i to all points."""
    x = xy[:, 0]
    y = xy[:, 1]
    if is_geographic:
        return wg.haversine_distance(y[i], x[i], y, x)            # already meters
    return wg.euclidean_distance(x[i], y[i], x, y) * dist_mpu     # CRS units -> meters


def _max_pairwise_distance_m(xy, is_geographic, dist_mpu):
    """Maximum distance (meters) between any pair of points (Trainor et al. heuristic)."""
    n = xy.shape[0]
    mx = 0.0
    for i in range(n - 1):
        d = _focal_distances_m(xy, i, is_geographic, dist_mpu)
        m = float(np.max(d[i + 1:]))
        if m > mx:
            mx = m
    return mx


def build_adaptive_hulls(xy, sr, is_geographic, dist_mpu, a_meters, messages=None, lines_out=None):
    """Build one hull per point from its adaptive (cumulative-distance <= a) neighbours.

    Returns (hulls, areas, counts, cumdists) as parallel lists sorted by point count
    then area (legacy a-LoCoH ordering). `counts` is each hull's own neighbour count
    (used for the sort); `cumdists` is the cumulative neighbour distance in meters.
    """
    n = xy.shape[0]
    hulls, areas, counts, cumdists = [], [], [], []
    skipped = 0
    _prog_start("Building adaptive local convex hulls...", n)
    for i in range(n):
        _prog(i + 1, n)
        d = _focal_distances_m(xy, i, is_geographic, dist_mpu)
        order = np.argsort(d, kind="stable")
        cum = np.cumsum(d[order])
        # include neighbours (focal first, distance 0) while cumulative distance <= a
        sel_count = int(np.count_nonzero(cum <= a_meters))
        # Getz et al. 2007: always include at least the focal point and its two
        # nearest neighbours, so every hull can form a polygon.
        sel_count = max(sel_count, min(3, len(order)))
        sel = order[:sel_count]
        hull = _convex_hull(xy[sel], sr)
        if hull is None or hull.type != "polygon" or hull.area == 0:
            skipped += 1
            if lines_out is not None:          # the caller wants the points of such hulls
                lines_out.append(np.array(sel))
            continue
        hulls.append(hull)
        areas.append(_polygon_area(hull, is_geographic))
        counts.append(sel_count)
        cumdists.append(float(cum[sel_count - 1]))
        if messages is not None and (i + 1) % 250 == 0:
            messages.addMessage("  ...hulls built for {:,} of {:,} points".format(i + 1, n))

    if skipped and messages is not None and lines_out is None:
        messages.addWarningMessage(
            "{} hull(s) were degenerate (collinear or duplicate points) and skipped.".format(skipped))

    # Getz et al. (2007) a-/r-LoCoH ordering: most points first (descending point
    # count), smallest area first as the tie-break, so isopleths build from the
    # densest core outward. (This corrects the legacy tool's reversed ordering.)
    order = sorted(range(len(hulls)), key=lambda j: (-counts[j], areas[j]))
    return ([hulls[j] for j in order], [areas[j] for j in order],
            [counts[j] for j in order], [cumdists[j] for j in order])


def run_locoh_adaptive(in_features, a_meters, report_factor, report_unit,
                       out_isopleths, out_hulls=None, messages=None, individual_field=None,
                       a_multiple=1.0, offset_m=None, offset_text=None):
    """Adaptive (a-) LoCoH.

    a_meters: the maximum cumulative length in meters, or None to use the maximum
        distance between any pair of points.
    report_factor: meters per reporting unit (1.0 for meters); Adaptive_Cumulative_Dist
        is reported as meters / report_factor.
    report_unit: name of the reporting unit (e.g. "Meters", "Feet") for metadata.
    individual_field: an optional field of in_features that names the
        individual each point belongs to. With it the analysis is made
        separately for each individual, and the outputs carry the field. The
        automatic length is then found for each individual from its own points.
    a_multiple: with a_meters None, a is this multiple of the maximum distance
        between any pair of points (1 = that distance itself, the starting
        value a1 of Getz et al. 2007; 0.5 = half of it). With an Individual ID
        field it is the same multiple of each individual's own distance.
    """
    used_max = a_meters is None
    a_multiple = float(a_multiple or 1.0)
    if used_max and not a_multiple > 0:
        raise arcpy.ExecuteError("The multiple of the maximum distance must be greater than zero.")

    def analyse(xy, sr, is_geographic, dist_mpu, msgs, say, lines=None):
        n = xy.shape[0]
        a = a_meters
        if used_max:
            say("Computing the maximum distance between any pair of points...")
            a_max = _max_pairwise_distance_m(xy, is_geographic, dist_mpu)
            a = a_max * a_multiple
            if a_multiple == 1.0:
                say("  maximum pairwise distance a = {:,.2f} m".format(a))
            else:
                say("  maximum pairwise distance = {:,.2f} m; a = {:g} x that = {:,.2f} m".format(
                    a_max, a_multiple, a))
            if a <= 0:
                raise _Unusable("The maximum cumulative length (a) must be greater than zero.")
        elif a <= 0:
            raise arcpy.ExecuteError("The maximum cumulative length (a) must be greater than zero.")

        say("Pass 1: building adaptive local convex hulls (a = {:,.2f} m)...".format(a))
        hulls_sorted, areas_sorted, counts_sorted, cumdists_sorted = build_adaptive_hulls(
            xy, sr, is_geographic, dist_mpu, a, msgs, lines)
        if lines:
            return None            # hulls that are lines: _run offsets their points and asks again
        if not hulls_sorted:
            raise _Unusable(
                "No valid hulls were built: every focal point had fewer than 3 neighbours "
                "within the cumulative length a. Try a larger value.")

        say("Pass 2: building cumulative isopleths...")
        cumulative = cumulative_unions(hulls_sorted, msgs)

        say("Pass 3: counting enclosed points and measuring areas...")
        counts = cumulative_point_counts(cumulative, xy, sr)
        iso_areas = [_polygon_area(geom, is_geographic) for geom in cumulative]
        proportions = counts / float(n)
        cumdist_report = [cd / report_factor for cd in cumdists_sorted]   # meters -> report unit

        # dissolved cumulative isopleths (largest -> smallest)
        iso_rows = [(cumulative[i], iso_areas[i], counts[i], proportions[i], cumdist_report[i],
                     _density_per_sqkm(counts[i], iso_areas[i], is_geographic, dist_mpu))
                    for i in range(len(cumulative) - 1, -1, -1)]
        # Each hull reports its OWN statistics: Point_Count is the hull's own
        # neighbour count and Pts_per_SqKm is that count over the hull's own area.
        hull_rows = [(hulls_sorted[i], areas_sorted[i], counts_sorted[i],
                      counts_sorted[i] / float(n), cumdist_report[i],
                      _density_per_sqkm(counts_sorted[i], areas_sorted[i], is_geographic, dist_mpu))
                     for i in range(len(hulls_sorted))]
        facts = _analysis_facts(n, len(hulls_sorted), counts, msgs)
        note = ""
        if used_max:
            note = ", a = {:,.2f} m".format(a)
            if a_multiple != 1.0:
                note += " ({:g} x {:,.2f} m)".format(a_multiple, a / a_multiple)
        facts.update({"a_m": a, "note": note})
        return iso_rows, hull_rows, facts

    def write_meta(out_path, is_isopleth, hulls_made, in_base, n_points, is_geographic,
                   facts_list, group):
        values = [f["a_m"] / report_factor for f in facts_list]
        write_metadata_adaptive(out_path, in_base, values[0], report_unit, used_max,
                                n_points, is_geographic, hulls_made, is_isopleth=is_isopleth,
                                group=group, a_values=values, facts_list=facts_list,
                                a_multiple=a_multiple if used_max else 1.0)

    return _run("Adaptive", in_features, individual_field, out_isopleths, out_hulls, messages,
                ADAPTIVE_FIELDS, analyse, write_meta, offset_m=offset_m, offset_text=offset_text)


# ---------------------------------------------------------------------------
# Fixed-sphere (r-) LoCoH
# ---------------------------------------------------------------------------
def _max_nearest_neighbor_distance_m(xy, is_geographic, dist_mpu):
    """Greatest nearest-neighbour distance (meters): for each point, the distance to
    its closest other point, then the maximum of those. Getz r1 = half this value."""
    n = xy.shape[0]
    mx = 0.0
    for i in range(n):
        d = _focal_distances_m(xy, i, is_geographic, dist_mpu)
        d[i] = np.inf                      # exclude self
        m = float(np.min(d))
        if m > mx:
            mx = m
    return mx


def build_fixed_sphere_hulls(xy, sr, is_geographic, dist_mpu, r_meters, messages=None,
                             lines_out=None):
    """Build one hull per point from the points within radius r (the "sphere of
    influence"), always including at least the focal point and its two nearest
    neighbours (Getz et al. 2007).

    Returns (hulls, areas, counts, sphere_counts) sorted most-points-first, area
    ascending for ties. `counts` is the hull's point count (used for ordering);
    `sphere_counts` is the true number of points within radius r.
    """
    n = xy.shape[0]
    hulls, areas, counts, sphere_counts = [], [], [], []
    skipped = 0
    _prog_start("Building fixed-sphere local convex hulls...", n)
    for i in range(n):
        _prog(i + 1, n)
        d = _focal_distances_m(xy, i, is_geographic, dist_mpu)
        order = np.argsort(d, kind="stable")
        within = int(np.count_nonzero(d <= r_meters))     # points within r (incl. focal)
        hull_count = max(within, min(3, n))               # Getz: at least focal + 2 nearest
        sel = order[:hull_count]
        hull = _convex_hull(xy[sel], sr)
        if hull is None or hull.type != "polygon" or hull.area == 0:
            skipped += 1
            if lines_out is not None:          # the caller wants the points of such hulls
                lines_out.append(np.array(sel))
            continue
        hulls.append(hull)
        areas.append(_polygon_area(hull, is_geographic))
        counts.append(hull_count)
        sphere_counts.append(within)
        if messages is not None and (i + 1) % 250 == 0:
            messages.addMessage("  ...hulls built for {:,} of {:,} points".format(i + 1, n))

    if skipped and messages is not None and lines_out is None:
        messages.addWarningMessage(
            "{} hull(s) were degenerate (collinear or duplicate points) and skipped.".format(skipped))

    # Getz et al. 2007 a-/r-LoCoH ordering: most points first, smallest area for ties.
    order = sorted(range(len(hulls)), key=lambda j: (-counts[j], areas[j]))
    return ([hulls[j] for j in order], [areas[j] for j in order],
            [counts[j] for j in order], [sphere_counts[j] for j in order])


def write_metadata_fixed_sphere(out_path, in_base_name, r_report, report_unit, used_auto,
                                n_points, is_geographic, individual_hulls, is_isopleth,
                                group=None, r_values=None, facts_list=None, r_multiple=1.0):
    """r_values: for a run made for each individual, every individual's own
    radius in the reporting unit. r_multiple: the multiple of half the maximum
    nearest-neighbour distance that the automatic radius was set to."""
    coord_kind = "geographic" if is_geographic else "projected"
    method = ("Haversine (spherical) formula" if is_geographic
              else "planar distance converted to meters")
    product = ("dissolved cumulative isopleth polygons" if is_isopleth
               else "individual local convex hulls")
    of_what = ("half the maximum" if r_multiple == 1.0
               else "{:g} times half the maximum".format(r_multiple))
    if group is not None and used_auto:
        r_phrase = ("set automatically, for each individual, to {} "
                    "nearest-neighbour distance among that individual's points (r = {})").format(
                        of_what, _range_text(r_values or [r_report], report_unit))
    else:
        r_phrase = ("set automatically to {of} nearest-neighbour distance "
                    "(r = {r:,.2f} {unit})" if used_auto
                    else "specified as r = {r:,.2f} {unit}").format(of=of_what, r=r_report,
                                                                    unit=report_unit)

    summary = (
        'Fixed-sphere (r-) Local Convex Hulls, calculated according to methods described by '
        'Wayne M. Getz et al. in their 2007 manuscript "LoCoH: nonparametric kernel methods '
        'for constructing home ranges and utilization distributions" (see {doi2007}), building '
        'on Getz and Wilmers (2004, see {doi2004}). Hulls calculated from {base} on {date}.'
    ).format(doi2007=GETZ_2007_DOI, doi2004=GETZ_WILMERS_DOI, base=in_base_name, date=_long_date())

    description = (
        "This feature class contains the {product} from a Fixed-sphere (r-) Local Convex "
        "Hull (LoCoH) home-range analysis. Each local hull is the convex hull of a focal "
        "point and all points within a sphere of influence of radius r (always including at "
        "least the focal point and its two nearest neighbours). The radius r was {r_phrase}. "
        "Input point features: '{base}' ({coord} coordinate system; distances computed using "
        "the {method}). {n:,} points were used in the analysis. "
        "The optional individual-hull output was {hulls}."
    ).format(product=product, r_phrase=r_phrase, base=in_base_name, coord=coord_kind,
             method=method, n=n_points,
             hulls=("also created" if individual_hulls else "not created"))
    if group is not None:
        _apply_field_metadata(out_path, group.defs(FIXEDSPHERE_FIELDS), is_isopleth, group)
    else:
        _apply_field_metadata(out_path, FIXEDSPHERE_FIELDS, is_isopleth)
    params = (["r = {:,.2f} {}".format(v, report_unit) for v in r_values]
              if group is not None and r_values else None)
    _apply_metadata(out_path, summary, _described(description, facts_list or [], group, params),
                    CREDITS_2007)


def run_locoh_fixed_sphere(in_features, r_meters, report_factor, report_unit,
                           out_isopleths, out_hulls=None, messages=None, individual_field=None,
                           r_multiple=1.0, offset_m=None, offset_text=None):
    """Fixed-sphere (r-) LoCoH.

    r_meters: the sphere radius in meters, or None to use half the maximum
        nearest-neighbour distance (Getz r1 heuristic).
    report_factor / report_unit: meters per reporting unit and its name (the radius
        is recorded in metadata in this unit).
    individual_field: an optional field of in_features that names the
        individual each point belongs to. With it the analysis is made
        separately for each individual, and the outputs carry the field. The
        automatic radius is then found for each individual from its own points.
    r_multiple: with r_meters None, r is this multiple of half the maximum
        nearest-neighbour distance (1 = that half, the starting value r1 of
        Getz et al. 2007; 2 = the maximum nearest-neighbour distance itself).
        With an Individual ID field it is the same multiple of each
        individual's own value.
    """
    used_auto = r_meters is None
    r_multiple = float(r_multiple or 1.0)
    if used_auto and not r_multiple > 0:
        raise arcpy.ExecuteError("The multiple of the automatic radius must be greater than zero.")

    def analyse(xy, sr, is_geographic, dist_mpu, msgs, say, lines=None):
        n = xy.shape[0]
        r = r_meters
        if used_auto:
            say("Computing the radius (half the maximum nearest-neighbour distance)...")
            max_nn = _max_nearest_neighbor_distance_m(xy, is_geographic, dist_mpu)
            r = max_nn / 2.0 * r_multiple
            if r_multiple == 1.0:
                say("  max nearest-neighbour distance = {:,.2f} m; radius r = {:,.2f} m".format(
                    max_nn, r))
            else:
                say("  max nearest-neighbour distance = {:,.2f} m; radius r = {:g} x half of that "
                    "= {:,.2f} m".format(max_nn, r_multiple, r))
            if r <= 0:
                raise _Unusable("The radius (r) must be greater than zero.")
        elif r <= 0:
            raise arcpy.ExecuteError("The radius (r) must be greater than zero.")

        say("Pass 1: building fixed-sphere local convex hulls (r = {:,.2f} m)...".format(r))
        hulls_sorted, areas_sorted, counts_sorted, sphere_sorted = build_fixed_sphere_hulls(
            xy, sr, is_geographic, dist_mpu, r, msgs, lines)
        if lines:
            return None            # hulls that are lines: _run offsets their points and asks again
        if not hulls_sorted:
            raise _Unusable("No valid hulls were built from the input.")

        say("Pass 2: building cumulative isopleths...")
        cumulative = cumulative_unions(hulls_sorted, msgs)

        say("Pass 3: counting enclosed points and measuring areas...")
        counts = cumulative_point_counts(cumulative, xy, sr)
        iso_areas = [_polygon_area(geom, is_geographic) for geom in cumulative]
        proportions = counts / float(n)

        iso_rows = [(cumulative[i], iso_areas[i], counts[i], proportions[i], sphere_sorted[i],
                     _density_per_sqkm(counts[i], iso_areas[i], is_geographic, dist_mpu))
                    for i in range(len(cumulative) - 1, -1, -1)]
        # Each hull reports its OWN statistics: Point_Count is the number of
        # points used to build the hull (focal point + within-r neighbours,
        # at least 3); Sphere_Point_Count is the true count within radius r;
        # Pts_per_SqKm is Point_Count over the hull's own area.
        hull_rows = [(hulls_sorted[i], areas_sorted[i], counts_sorted[i],
                      counts_sorted[i] / float(n), sphere_sorted[i],
                      _density_per_sqkm(counts_sorted[i], areas_sorted[i], is_geographic, dist_mpu))
                     for i in range(len(hulls_sorted))]
        facts = _analysis_facts(n, len(hulls_sorted), counts, msgs)
        note = ""
        if used_auto:
            note = ", r = {:,.2f} m".format(r)
            if r_multiple != 1.0:
                note += " ({:g} x {:,.2f} m)".format(r_multiple, r / r_multiple)
        facts.update({"r_m": r, "note": note})
        return iso_rows, hull_rows, facts

    def write_meta(out_path, is_isopleth, hulls_made, in_base, n_points, is_geographic,
                   facts_list, group):
        values = [f["r_m"] / report_factor for f in facts_list]
        write_metadata_fixed_sphere(out_path, in_base, values[0], report_unit, used_auto,
                                    n_points, is_geographic, hulls_made, is_isopleth=is_isopleth,
                                    group=group, r_values=values, facts_list=facts_list,
                                    r_multiple=r_multiple if used_auto else 1.0)

    return _run("Fixed Sphere", in_features, individual_field, out_isopleths, out_hulls, messages,
                FIXEDSPHERE_FIELDS, analyse, write_meta, offset_m=offset_m, offset_text=offset_text)
