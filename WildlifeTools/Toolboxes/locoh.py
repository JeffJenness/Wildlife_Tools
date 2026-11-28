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
def build_local_hulls(xy, k, sr, is_geographic, messages=None):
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
            continue
        hulls.append(hull)
        areas.append(_polygon_area(hull, is_geographic))

        if messages is not None and (i + 1) % 250 == 0:
            messages.addMessage("  ...hulls built for {:,} of {:,} points".format(i + 1, n))

    if skipped and messages is not None:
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
        acc = acc.union(hull)
        cumulative.append(acc)
        if messages is not None and (idx + 1) % 250 == 0:
            messages.addMessage("  ...unioned {:,} of {:,} hulls".format(idx + 1, len(hulls_sorted)))
    return cumulative


def cumulative_point_counts(cumulative, xy, sr):
    """Count input points intersecting each cumulative isopleth.

    Cumulative unions are nested, so each point is assigned to the first (lowest)
    isopleth it intersects; the count at index i is the number of points assigned
    at or below i. Matches the legacy "intersects" semantics.
    """
    point_geoms = [arcpy.PointGeometry(arcpy.Point(float(px), float(py)), sr) for px, py in xy]
    n = len(point_geoms)
    m = len(cumulative)
    first_idx = [m] * n          # m == "never enclosed" (should not happen)
    remaining = list(range(n))

    _prog_start("Counting the points each isopleth encloses...", m)
    for i, poly in enumerate(cumulative):
        _prog(i + 1, m)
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
    counts = np.cumsum(counts)   # cumulative because unions are nested
    return counts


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


def _apply_metadata(out_path, summary, description):
    """Set Title (= feature class name), Tags, Summary, and Description."""
    from arcpy import metadata as md
    m = md.Metadata(out_path)
    m.title = arcpy.Describe(out_path).baseName
    m.tags = LOCOH_TAGS
    m.summary = summary
    m.description = description
    m.save()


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

    def __init__(self, field_name, id_def, analysed, left_out, without_id):
        self.field_name = field_name    # the Individual ID field of the input
        self.id_def = id_def            # its copy in the output (_id_field_def)
        self.analysed = analysed        # number of individuals analysed
        self.left_out = left_out        # number that could not be analysed
        self.without_id = without_id    # points with no value in the field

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
                   group=None):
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
        "Number of nearest neighbours (k): {k} (each local hull is built from a "
        "focal point and its {km1} nearest neighbours). "
        "{n:,} points were used in the analysis. "
        "The optional individual-hull output was {hulls}."
    ).format(product=product, base=in_base_name, coord=coord_kind, method=method,
             k=k, km1=k - 1, n=n_points,
             hulls=("also created" if individual_hulls else "not created"))
    if group is not None:
        description += group.sentence()
        _apply_field_metadata(out_path, group.defs(STANDARD_FIELDS), is_isopleth, group)
    else:
        _apply_field_metadata(out_path, STANDARD_FIELDS, is_isopleth)
    _apply_metadata(out_path, summary, description)


def write_metadata_adaptive(out_path, in_base_name, a_report, report_unit, used_max,
                            n_points, is_geographic, individual_hulls, is_isopleth,
                            group=None, a_values=None):
    """a_values: for a run made for each individual with the automatic length,
    every individual's own length in the reporting unit."""
    coord_kind = "geographic" if is_geographic else "projected"
    method = ("Haversine (spherical) formula" if is_geographic
              else "planar distance converted to meters")
    product = ("dissolved cumulative isopleth polygons" if is_isopleth
               else "individual local convex hulls")
    if group is not None and used_max:
        a_phrase = ("set automatically, for each individual, to the maximum distance between "
                    "any pair of that individual's points ({})").format(
                        _range_text(a_values or [a_report], report_unit))
    else:
        a_phrase = ("set automatically to the maximum distance between any pair of points "
                    "({a:,.2f} {unit})" if used_max
                    else "specified as {a:,.2f} {unit}").format(a=a_report, unit=report_unit)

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
        description += group.sentence()
        _apply_field_metadata(out_path, group.defs(ADAPTIVE_FIELDS), is_isopleth, group)
    else:
        _apply_field_metadata(out_path, ADAPTIVE_FIELDS, is_isopleth)
    _apply_metadata(out_path, summary, description)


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
    lyr_dir = os.path.dirname(ws) if ws_norm.endswith((".gdb", ".sde")) else ws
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
         field_defs, analyse, write_meta):
    """Read the points, analyse them, and write the outputs: as one set, or,
    with an Individual ID field, as one set for each individual.

    analyse(xy, sr, is_geographic, dist_mpu, messages, say) returns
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

    done = []                  # (individual, iso_rows, hull_rows, facts)
    left_out = 0
    try:
        for number, ind in enumerate(individuals, start=1):
            if not grouped:
                done.append((ind,) + tuple(analyse(ind.xy, sr, is_geographic, dist_mpu,
                                                   messages, log)))
                continue
            n_i = ind.xy.shape[0]
            _PROGRESS_PREFIX = '"{}" ({:,} of {:,}): '.format(ind.label, number, len(individuals))
            try:
                if n_i < 3:
                    raise _Unusable("a hull needs at least 3 points.")
                iso_rows, hull_rows, facts = analyse(
                    ind.xy, sr, is_geographic, dist_mpu,
                    _OneIndividualMessages(messages, ind.label), lambda _msg: None)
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
                       len(done), left_out, without)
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
                       individual_field=None):
    """Standard (k-) LoCoH.

    individual_field: an optional field of in_features that names the
        individual each point belongs to. With it the analysis is made
        separately for each individual, and the outputs carry the field.
        The same k is used for every individual; one with fewer than k
        points is left out with a warning.
    """
    k = int(k)

    def analyse(xy, sr, is_geographic, dist_mpu, msgs, say):
        n = xy.shape[0]
        if k < 3:
            raise arcpy.ExecuteError("Number of nearest neighbours (k) must be at least 3.")
        if k > n:
            raise _Unusable("k ({}) cannot exceed the number of points ({}).".format(k, n))

        say("Pass 1: building local convex hulls...")
        hulls_sorted, areas_sorted = build_local_hulls(xy, k, sr, is_geographic, msgs)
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
        return iso_rows, hull_rows, {}

    def write_meta(out_path, is_isopleth, hulls_made, in_base, n_points, is_geographic,
                   facts_list, group):
        write_metadata(out_path, in_base, k, n_points, is_geographic,
                       individual_hulls=hulls_made, is_isopleth=is_isopleth, group=group)

    return _run("Standard", in_features, individual_field, out_isopleths, out_hulls, messages,
                STANDARD_FIELDS, analyse, write_meta)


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


def build_adaptive_hulls(xy, sr, is_geographic, dist_mpu, a_meters, messages=None):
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
            continue
        hulls.append(hull)
        areas.append(_polygon_area(hull, is_geographic))
        counts.append(sel_count)
        cumdists.append(float(cum[sel_count - 1]))
        if messages is not None and (i + 1) % 250 == 0:
            messages.addMessage("  ...hulls built for {:,} of {:,} points".format(i + 1, n))

    if skipped and messages is not None:
        messages.addWarningMessage(
            "{} hull(s) were degenerate (collinear or duplicate points) and skipped.".format(skipped))

    # Getz et al. (2007) a-/r-LoCoH ordering: most points first (descending point
    # count), smallest area first as the tie-break, so isopleths build from the
    # densest core outward. (This corrects the legacy tool's reversed ordering.)
    order = sorted(range(len(hulls)), key=lambda j: (-counts[j], areas[j]))
    return ([hulls[j] for j in order], [areas[j] for j in order],
            [counts[j] for j in order], [cumdists[j] for j in order])


def run_locoh_adaptive(in_features, a_meters, report_factor, report_unit,
                       out_isopleths, out_hulls=None, messages=None, individual_field=None):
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
    """
    used_max = a_meters is None

    def analyse(xy, sr, is_geographic, dist_mpu, msgs, say):
        n = xy.shape[0]
        a = a_meters
        if used_max:
            say("Computing the maximum distance between any pair of points...")
            a = _max_pairwise_distance_m(xy, is_geographic, dist_mpu)
            say("  maximum pairwise distance a = {:,.2f} m".format(a))
            if a <= 0:
                raise _Unusable("The maximum cumulative length (a) must be greater than zero.")
        elif a <= 0:
            raise arcpy.ExecuteError("The maximum cumulative length (a) must be greater than zero.")

        say("Pass 1: building adaptive local convex hulls (a = {:,.2f} m)...".format(a))
        hulls_sorted, areas_sorted, counts_sorted, cumdists_sorted = build_adaptive_hulls(
            xy, sr, is_geographic, dist_mpu, a, msgs)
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
        return iso_rows, hull_rows, {
            "a_m": a, "note": ", a = {:,.2f} m".format(a) if used_max else ""}

    def write_meta(out_path, is_isopleth, hulls_made, in_base, n_points, is_geographic,
                   facts_list, group):
        values = [f["a_m"] / report_factor for f in facts_list]
        write_metadata_adaptive(out_path, in_base, values[0], report_unit, used_max,
                                n_points, is_geographic, hulls_made, is_isopleth=is_isopleth,
                                group=group, a_values=values)

    return _run("Adaptive", in_features, individual_field, out_isopleths, out_hulls, messages,
                ADAPTIVE_FIELDS, analyse, write_meta)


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


def build_fixed_sphere_hulls(xy, sr, is_geographic, dist_mpu, r_meters, messages=None):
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
            continue
        hulls.append(hull)
        areas.append(_polygon_area(hull, is_geographic))
        counts.append(hull_count)
        sphere_counts.append(within)
        if messages is not None and (i + 1) % 250 == 0:
            messages.addMessage("  ...hulls built for {:,} of {:,} points".format(i + 1, n))

    if skipped and messages is not None:
        messages.addWarningMessage(
            "{} hull(s) were degenerate (collinear or duplicate points) and skipped.".format(skipped))

    # Getz et al. 2007 a-/r-LoCoH ordering: most points first, smallest area for ties.
    order = sorted(range(len(hulls)), key=lambda j: (-counts[j], areas[j]))
    return ([hulls[j] for j in order], [areas[j] for j in order],
            [counts[j] for j in order], [sphere_counts[j] for j in order])


def write_metadata_fixed_sphere(out_path, in_base_name, r_report, report_unit, used_auto,
                                n_points, is_geographic, individual_hulls, is_isopleth,
                                group=None, r_values=None):
    """r_values: for a run made for each individual with the automatic radius,
    every individual's own radius in the reporting unit."""
    coord_kind = "geographic" if is_geographic else "projected"
    method = ("Haversine (spherical) formula" if is_geographic
              else "planar distance converted to meters")
    product = ("dissolved cumulative isopleth polygons" if is_isopleth
               else "individual local convex hulls")
    if group is not None and used_auto:
        r_phrase = ("set automatically, for each individual, to half the maximum "
                    "nearest-neighbour distance among that individual's points (r = {})").format(
                        _range_text(r_values or [r_report], report_unit))
    else:
        r_phrase = ("set automatically to half the maximum nearest-neighbour distance "
                    "(r = {r:,.2f} {unit})" if used_auto
                    else "specified as r = {r:,.2f} {unit}").format(r=r_report, unit=report_unit)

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
        description += group.sentence()
        _apply_field_metadata(out_path, group.defs(FIXEDSPHERE_FIELDS), is_isopleth, group)
    else:
        _apply_field_metadata(out_path, FIXEDSPHERE_FIELDS, is_isopleth)
    _apply_metadata(out_path, summary, description)


def run_locoh_fixed_sphere(in_features, r_meters, report_factor, report_unit,
                           out_isopleths, out_hulls=None, messages=None, individual_field=None):
    """Fixed-sphere (r-) LoCoH.

    r_meters: the sphere radius in meters, or None to use half the maximum
        nearest-neighbour distance (Getz r1 heuristic).
    report_factor / report_unit: meters per reporting unit and its name (the radius
        is recorded in metadata in this unit).
    individual_field: an optional field of in_features that names the
        individual each point belongs to. With it the analysis is made
        separately for each individual, and the outputs carry the field. The
        automatic radius is then found for each individual from its own points.
    """
    used_auto = r_meters is None

    def analyse(xy, sr, is_geographic, dist_mpu, msgs, say):
        n = xy.shape[0]
        r = r_meters
        if used_auto:
            say("Computing the radius (half the maximum nearest-neighbour distance)...")
            max_nn = _max_nearest_neighbor_distance_m(xy, is_geographic, dist_mpu)
            r = max_nn / 2.0
            say("  max nearest-neighbour distance = {:,.2f} m; radius r = {:,.2f} m".format(max_nn, r))
            if r <= 0:
                raise _Unusable("The radius (r) must be greater than zero.")
        elif r <= 0:
            raise arcpy.ExecuteError("The radius (r) must be greater than zero.")

        say("Pass 1: building fixed-sphere local convex hulls (r = {:,.2f} m)...".format(r))
        hulls_sorted, areas_sorted, counts_sorted, sphere_sorted = build_fixed_sphere_hulls(
            xy, sr, is_geographic, dist_mpu, r, msgs)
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
        return iso_rows, hull_rows, {
            "r_m": r, "note": ", r = {:,.2f} m".format(r) if used_auto else ""}

    def write_meta(out_path, is_isopleth, hulls_made, in_base, n_points, is_geographic,
                   facts_list, group):
        values = [f["r_m"] / report_factor for f in facts_list]
        write_metadata_fixed_sphere(out_path, in_base, values[0], report_unit, used_auto,
                                    n_points, is_geographic, hulls_made, is_isopleth=is_isopleth,
                                    group=group, r_values=values)

    return _run("Fixed Sphere", in_features, individual_field, out_isopleths, out_hulls, messages,
                FIXEDSPHERE_FIELDS, analyse, write_meta)
