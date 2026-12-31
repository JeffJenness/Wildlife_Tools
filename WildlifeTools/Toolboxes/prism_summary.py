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

"""A table of PRISM climate data for point, polyline and polygon features.

Asked for by Jeff Jenness on 30 November 2026: "a tool to summarize PRISM
data from features". It reads the netCDF file that PRISM Climate Data
writes (``prism_climate.py``), and also PRISM grids kept in other forms
(folders of BIL or TIFF files, zipped or not, and rasters in file
geodatabases), which people already have and should not have to copy.
A raster layer of a map that shows the netCDF file can be given in the
file's place: ``data_paths`` turns the layer into its file (Jeff, 1
December 2026, who dragged such a layer into the dialog).

What a value is, in the order the work is done:

  1. A feature becomes a set of CELLS, each with a weight.
       point    the cell it lies in; or, for bilinear interpolation,
                the four cells whose centers surround it, weighted by
                closeness;
       line     every cell the line crosses, weighted by the length of
                line inside it (true lengths on the GRS 80 ellipsoid);
       polygon  every cell whose CENTER lies inside it, weighted by the
                cell's true area; a polygon that holds no cell center
                uses the cells its boundary crosses (Jeff, 22 November
                2026). The cells are squares of latitude and longitude,
                so they narrow northward.
  2. For every cell the time steps of a PERIOD are combined: added up
     for precipitation, averaged for every other variable (a month
     counts for as many days as it has). A period is a time step, a
     month, a season, a year, a water year, a season of the user's own,
     or the whole span of dates.
  3. Optionally the same period is averaged ACROSS THE YEARS, cell by
     cell (the mean January, the mean water year).
  4. Only then are the cells of a feature combined: their weighted
     mean, and when asked their lowest and highest cell, their weighted
     standard deviation and their number.

Time before space, because the lowest cell of a season's total is a
place, while the season's total of each day's lowest cell is not.

A period that lacks some of its time steps (a file that begins in
January lacks the December of its first season) is left out unless the
caller asks for it, since a total over part of a season looks like a
dry season.

Only the Python standard library, numpy, GDAL and netCDF4 are used
here; arcpy is touched only by ``read_features``, ``write_table``,
``stamp_metadata``, ``run`` and the reader of geodatabase rasters. All
of them ship with ArcGIS Pro.
"""

import calendar
import datetime
import html
import math
import os
import re
import time
import zipfile

import numpy as np

import gbif_occurrences as G
import prism_climate as C

PrismError = C.PrismError
Cancelled = G.Cancelled
n0 = G.n0

TOOL = "Summarize PRISM Data for Features"

# ---------------------------------------------------------------------------
#  the choices, as the dialog words them
# ---------------------------------------------------------------------------
S_EACH = "Each time step in the data (no summary)"
S_MONTH = "Each month"
S_SEASON = "Each season (December-February, March-May, June-August, September-November)"
S_YEAR = "Each calendar year"
S_WATER = "Each water year (October-September)"
S_YEAR_FROM = "Each year that starts in the month chosen below"
S_OWN = "A season of your own in each year (the months chosen below)"
S_ALL = "The whole span of dates"
SUMMARIES = [S_EACH, S_MONTH, S_SEASON, S_YEAR, S_WATER, S_YEAR_FROM, S_OWN, S_ALL]

L_LONG = "A row for each feature and period"
L_WIDE = "A row for each feature, with a column for each variable and period"
LAYOUTS = [L_LONG, L_WIDE]

PT_CELL = "The value of the cell the point is in"
PT_BILINEAR = "Interpolated from the four nearest cell centers (bilinear)"
POINT_METHODS = [PT_CELL, PT_BILINEAR]

ST_MIN, ST_MAX, ST_SD, ST_COUNT = "Lowest cell", "Highest cell", "Standard deviation of the cells", "Number of cells"
STATISTICS = [ST_MIN, ST_MAX, ST_SD, ST_COUNT]

MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]
MON3 = [m[:3] for m in MONTHS]
# The seasons of three whole months, each named by the first letters of its months. Those names hold in
# both hemispheres, while "winter" is December to February only north of the equator (Jeff, 1 December 2026).
SEASONS = [("DJF", (12, 1, 2)), ("MAM", (3, 4, 5)), ("JJA", (6, 7, 8)), ("SON", (9, 10, 11))]
# What those names say, for the metadata of a table of seasons (the wording is Jeff's, 1 December 2026).
SEASON_WORDS = ("A season is named by the initials of its months: for example, DJF names the three-month "
                "period extending through December, January and February.")
SEASON_YEAR = ("DJF is named for the year of its January and February: 2020 DJF runs from December 2019 "
               "through February 2020.")

DBF_FIELDS = 255                     # the most fields a dBASE table holds
GDB_FIELDS = 65534                   # and a table of a file geodatabase
RESULT_BYTES = 1500 * 1024 * 1024    # the most memory the results of a run may take
BLOCK_VALUES = 48000000              # values of a netCDF variable read in one go

# Column names. A dBASE table allows ten letters, and the tool gives a table the same columns wherever it is
# written, so the two long variable names are shortened where a statistic is added to them.
SHORT = {"soltotal": "solh", "solslope": "sols"}
CODE2 = {"ppt": "PP", "tmin": "TN", "tmean": "TM", "tmax": "TX", "tdmean": "TD", "vpdmin": "VN", "vpdmax": "VX",
         "soltotal": "SH", "solslope": "SS"}
STAT_KEYS = {ST_MIN: "min", ST_MAX: "max", ST_SD: "sd"}
# With an average across the years, each feature's lowest year, its highest year and the standard deviation
# of its years (Jeff, 1 December 2026). A column's name ends in the key: ppt_ylo, ppt_yhi, ppt_ysd. The y
# keeps them apart from ppt_min, ppt_max and ppt_sd, which are a feature's lowest cell, highest cell and
# the standard deviation of its cells.
YEAR_KEYS = ("ylo", "yhi", "ysd")
YEAR_WORDS = {"ylo": "lowest year", "yhi": "highest year", "ysd": "standard deviation of the years"}


def month_number(text, default=None):
    """1 to 12 for a month's name or number; ``default`` when it is empty."""
    t = str(text if text is not None else "").strip()
    if not t:
        return default
    if t.isdigit() and 1 <= int(t) <= 12:
        return int(t)
    for i, name in enumerate(MONTHS):
        if name.lower().startswith(t.lower()[:3]) and len(t) >= 3:
            return i + 1
    raise PrismError("\"{}\" is not a month. Give a month's name, or a number from 1 to 12.".format(t))


# ---------------------------------------------------------------------------
#  the grid
# ---------------------------------------------------------------------------
class Lattice(object):
    """A grid of squares of latitude and longitude: its west and north EDGES, the size of a cell in degrees,
    and (when the grid has an end) its rows and columns. Row 0 is the northernmost."""

    def __init__(self, west, north, cell, rows=None, cols=None):
        self.west = float(west)
        self.north = float(north)
        self.cell = float(cell)
        self.rows = None if rows is None else int(rows)
        self.cols = None if cols is None else int(cols)

    @property
    def east(self):
        return None if self.cols is None else self.west + self.cols * self.cell

    @property
    def south(self):
        return None if self.rows is None else self.north - self.rows * self.cell

    def inside(self, rows, cols):
        """Which of these cells are cells of the grid."""
        ok = np.ones(len(rows), dtype=bool)
        if self.rows is not None:
            ok &= (rows >= 0) & (rows < self.rows)
        if self.cols is not None:
            ok &= (cols >= 0) & (cols < self.cols)
        return ok

    def words(self):
        km = self.cell * 111.32
        return "about {} km".format(int(round(km))) if km >= 1.5 else "about {} m".format(int(round(km * 10)) * 100)


_F = 1.0 / C.GRS80_INV_F
_E2 = _F * (2.0 - _F)
_E = math.sqrt(_E2)
_B = C.GRS80_A * (1.0 - _F)


def _zone_terms(lat_degrees):
    s = np.sin(np.radians(np.asarray(lat_degrees, dtype="float64")))
    return s / (1.0 - _E2 * s * s) + np.log((1.0 + _E * s) / (1.0 - _E * s)) / (2.0 * _E)


def row_areas_km2(lattice, rows):
    """The true area, in square kilometers on the GRS 80 ellipsoid, of a cell in each of these rows (the same
    numbers as ``prism_climate.cell_areas_km2``, for any rows)."""
    rows = np.asarray(rows, dtype="float64")
    top = lattice.north - rows * lattice.cell
    k = _B * _B / 2.0 * math.radians(lattice.cell) / 1e6
    return np.abs(k * (_zone_terms(top) - _zone_terms(top - lattice.cell)))


def _meters(dlon, dlat, lat):
    """The length on the GRS 80 ellipsoid of short pieces of line: ``dlon`` and ``dlat`` degrees long, at
    latitude ``lat``. Exact in the limit of a short piece; the pieces here are never longer than a cell."""
    phi = np.radians(lat)
    w2 = 1.0 - _E2 * np.sin(phi) ** 2
    n = C.GRS80_A / np.sqrt(w2)
    m = C.GRS80_A * (1.0 - _E2) / (w2 * np.sqrt(w2))
    return np.hypot(np.radians(dlon) * n * np.cos(phi), np.radians(dlat) * m)


# ---------------------------------------------------------------------------
#  a feature's cells
# ---------------------------------------------------------------------------
def _merge(rows, cols, weights):
    """The same cells listed once, their weights added."""
    rows = np.asarray(rows, dtype="int64")
    cols = np.asarray(cols, dtype="int64")
    weights = np.asarray(weights, dtype="float64")
    keep = weights > 0
    rows, cols, weights = rows[keep], cols[keep], weights[keep]
    if len(rows) < 2:
        return rows, cols, weights
    order = np.lexsort((cols, rows))
    rows, cols, weights = rows[order], cols[order], weights[order]
    first = np.ones(len(rows), dtype=bool)
    first[1:] = (rows[1:] != rows[:-1]) | (cols[1:] != cols[:-1])
    starts = np.flatnonzero(first)
    return rows[starts], cols[starts], np.add.reduceat(weights, starts)


def point_cells(lons, lats, lattice, bilinear=False):
    """The cells of one point feature (a point, or a multipoint: every point counts the same). Returns rows,
    columns and weights. ``bilinear``: the four cells whose centers surround each point, weighted by how near
    the point is to each center; otherwise the one cell each point lies in."""
    lons = np.atleast_1d(np.asarray(lons, dtype="float64"))
    lats = np.atleast_1d(np.asarray(lats, dtype="float64"))
    if len(lons) == 0:
        return _merge([], [], [])
    fx = (lons - lattice.west) / lattice.cell
    fy = (lattice.north - lats) / lattice.cell
    if not bilinear:
        return _merge(np.floor(fy), np.floor(fx), np.ones(len(lons)))
    gx, gy = fx - 0.5, fy - 0.5
    c0, r0 = np.floor(gx), np.floor(gy)
    tx, ty = gx - c0, gy - r0
    rows = np.concatenate([r0, r0, r0 + 1, r0 + 1])
    cols = np.concatenate([c0, c0 + 1, c0, c0 + 1])
    w = np.concatenate([(1 - tx) * (1 - ty), tx * (1 - ty), (1 - tx) * ty, tx * ty])
    # A point on a cell's center has that cell alone. Rounding left a neighbor a weight of about 1e-13,
    # and where the point's own cell had no data that neighbor became the whole value (second review, 1
    # December 2026).
    w[w < 1e-9] = 0.0
    return _merge(rows, cols, w)


def _edges(parts, close):
    """Every straight piece of these parts as four arrays (x1, y1, x2, y2). ``close`` joins the last vertex of
    each part to its first, as a polygon's ring is closed."""
    x1, y1, x2, y2 = [], [], [], []
    for xs, ys in parts:
        xs = np.asarray(xs, dtype="float64")
        ys = np.asarray(ys, dtype="float64")
        if len(xs) < 2:
            continue
        if close and (xs[0] != xs[-1] or ys[0] != ys[-1]):
            xs = np.append(xs, xs[0])
            ys = np.append(ys, ys[0])
        x1.append(xs[:-1])
        y1.append(ys[:-1])
        x2.append(xs[1:])
        y2.append(ys[1:])
    if not x1:
        z = np.zeros(0)
        return z, z, z, z
    return np.concatenate(x1), np.concatenate(y1), np.concatenate(x2), np.concatenate(y2)


def _runs(first, count):
    """For each i, the numbers first[i], first[i] + 1, ... (count[i] of them), all in one array, and beside
    it the i each came from."""
    count = np.maximum(count, 0).astype("int64")
    total = int(count.sum())
    if total == 0:
        return np.zeros(0, dtype="int64"), np.zeros(0, dtype="int64")
    owner = np.repeat(np.arange(len(count)), count)
    starts = np.cumsum(count) - count
    return np.repeat(first.astype("int64"), count) + (np.arange(total) - np.repeat(starts, count)), owner


def line_cells(parts, lattice, close=False):
    """The cells that lines cross, with the length of line inside each, in meters. ``parts`` is a list of
    (longitudes, latitudes). A line is straight between its vertices in latitude and longitude."""
    x1, y1, x2, y2 = _edges(parts, close)
    moving = (x1 != x2) | (y1 != y2)
    x1, y1, x2, y2 = x1[moving], y1[moving], x2[moving], y2[moving]
    if len(x1) == 0:
        return _merge([], [], [])
    u1, u2 = (x1 - lattice.west) / lattice.cell, (x2 - lattice.west) / lattice.cell
    v1, v2 = (lattice.north - y1) / lattice.cell, (lattice.north - y2) / lattice.cell
    seg = [np.arange(len(x1)), np.arange(len(x1))]
    ts = [np.zeros(len(x1)), np.ones(len(x1))]
    for a, b in ((u1, u2), (v1, v2)):
        lo, hi = np.minimum(a, b), np.maximum(a, b)
        k0 = np.floor(lo) + 1
        k1 = np.ceil(hi) - 1
        ks, owner = _runs(k0, k1 - k0 + 1)
        if len(ks):
            seg.append(owner)
            ts.append((ks - a[owner]) / (b[owner] - a[owner]))
    seg = np.concatenate(seg)
    ts = np.clip(np.concatenate(ts), 0.0, 1.0)
    order = np.lexsort((ts, seg))
    seg, ts = seg[order], ts[order]
    same = seg[1:] == seg[:-1]
    s = seg[:-1][same]
    ta, tb = ts[:-1][same], ts[1:][same]
    dt = tb - ta
    keep = dt > 0
    s, ta, dt = s[keep], ta[keep], dt[keep]
    mid = ta + dt / 2.0
    rows = np.floor(v1[s] + mid * (v2[s] - v1[s]))
    cols = np.floor(u1[s] + mid * (u2[s] - u1[s]))
    length = _meters((x2[s] - x1[s]) * dt, (y2[s] - y1[s]) * dt, y1[s] + mid * (y2[s] - y1[s]))
    return _merge(rows, cols, length)


def polygon_cells(rings, lattice):
    """The cells whose CENTERS lie inside a polygon, as rows and columns. ``rings`` is a list of (longitudes,
    latitudes), one for each ring of every part, holes included: a center is inside when a line drawn from it
    crosses the rings an odd number of times. A center exactly on the boundary counts on one side only, so
    two polygons that share an edge never both take a cell."""
    x1, y1, x2, y2 = _edges(rings, True)
    if len(x1) == 0:
        return np.zeros(0, dtype="int64"), np.zeros(0, dtype="int64")
    # where each end of an edge lies among the rows' center lines: a whole number r is the center of row r
    p1 = (lattice.north - y1) / lattice.cell - 0.5
    p2 = (lattice.north - y2) / lattice.cell - 0.5
    lo, hi = np.minimum(p1, p2), np.maximum(p1, p2)
    r0 = np.floor(lo) + 1
    r1 = np.floor(hi)
    if lattice.rows is not None:
        # only the rows of the grid: a polygon far larger than the grid listed every cell it covers before
        # they were cut to the grid, gigabytes for a continent at 800 m (second review, 1 December 2026)
        r0 = np.maximum(r0, 0)
        r1 = np.minimum(r1, lattice.rows - 1)
    rows, owner = _runs(r0, r1 - r0 + 1)
    if len(rows) == 0:
        return np.zeros(0, dtype="int64"), np.zeros(0, dtype="int64")
    t = (rows - p1[owner]) / (p2[owner] - p1[owner])
    xc = x1[owner] + t * (x2[owner] - x1[owner])
    order = np.lexsort((xc, rows))
    rows, xc = rows[order], xc[order]
    # the crossings of a row come in pairs: in, out
    ra, xa, xb = rows[0::2], xc[0::2], xc[1::2]
    n = min(len(xa), len(xb))
    ra, xa, xb = ra[:n], xa[:n], xb[:n]
    c0 = np.ceil((xa - lattice.west) / lattice.cell - 0.5)
    c1 = np.ceil((xb - lattice.west) / lattice.cell - 0.5) - 1
    if lattice.cols is not None:
        c0 = np.maximum(c0, 0)
        c1 = np.minimum(c1, lattice.cols - 1)
    cols, pair = _runs(c0, c1 - c0 + 1)
    return ra[pair].astype("int64"), cols.astype("int64")


def holds_center(rings, lattice, rows_at_once=2000):
    """True when the polygon holds the center of ANY cell of the lattice's rows and columns carried on beyond
    the grid's edge. ``polygon_cells`` lists only the cells of the grid, so an empty list does not say
    whether the polygon is too small to hold a center or holds centers that all lie outside the grid: the
    first is summarized by the cells its boundary crosses, the second has no cells (third review, 1 December
    2026: a large polygon beside the grid, one corner inside an edge cell, took that cell's value). The rows
    are looked at a few at a time and the cells are never listed, so a polygon of any size costs little."""
    x1, y1, x2, y2 = _edges(rings, True)
    if len(x1) == 0:
        return False
    p1 = (lattice.north - y1) / lattice.cell - 0.5
    p2 = (lattice.north - y2) / lattice.cell - 0.5
    lo, hi = np.minimum(p1, p2), np.maximum(p1, p2)
    r0 = np.floor(lo) + 1
    r1 = np.floor(hi)
    if not np.any(r1 >= r0):
        return False
    first, last = int(np.min(r0[r1 >= r0])), int(np.max(r1[r1 >= r0]))
    for a in range(first, last + 1, rows_at_once):
        b = a + rows_at_once - 1
        ra0, ra1 = np.maximum(r0, a), np.minimum(r1, b)
        rows, owner = _runs(ra0, ra1 - ra0 + 1)
        if len(rows) == 0:
            continue
        t = (rows - p1[owner]) / (p2[owner] - p1[owner])
        xc = x1[owner] + t * (x2[owner] - x1[owner])
        order = np.lexsort((xc, rows))
        xc = xc[order]
        xa, xb = xc[0::2], xc[1::2]
        n = min(len(xa), len(xb))
        c0 = np.ceil((xa[:n] - lattice.west) / lattice.cell - 0.5)
        c1 = np.ceil((xb[:n] - lattice.west) / lattice.cell - 0.5) - 1
        if np.any(c1 >= c0):
            return True
    return False


class Feature(object):
    """One feature, in degrees of longitude and latitude on NAD 83. ``kind`` is "point", "line" or
    "polygon"; ``parts`` is a list of (longitudes, latitudes): the points of a point feature in one part, the
    paths of a line, the rings of a polygon (every ring of every part)."""

    def __init__(self, oid, ident, kind, parts):
        self.oid = oid
        self.ident = ident
        self.kind = kind
        self.parts = parts


def feature_cells(feature, lattice, bilinear=False):
    """(rows, columns, weights, how) for one feature: the cells that stand for it and what each counts for.
    ``how`` is "inside", or "touched" for a polygon that holds no cell center and so uses the cells its
    boundary crosses."""
    how = "inside"
    if feature.kind == "point":
        xs = np.concatenate([np.atleast_1d(np.asarray(p[0], dtype="float64")) for p in feature.parts]) \
            if feature.parts else np.zeros(0)
        ys = np.concatenate([np.atleast_1d(np.asarray(p[1], dtype="float64")) for p in feature.parts]) \
            if feature.parts else np.zeros(0)
        rows, cols, w = point_cells(xs, ys, lattice, bilinear)
    elif feature.kind == "line":
        rows, cols, w = line_cells(feature.parts, lattice)
        if len(rows) == 0 and feature.parts:
            # a line with no length: the cell of its first vertex
            rows, cols, w = point_cells(feature.parts[0][0][:1], feature.parts[0][1][:1], lattice)
    else:
        rows, cols = polygon_cells(feature.parts, lattice)
        if len(rows) == 0 and not holds_center(feature.parts, lattice):
            how = "touched"
            rows, cols, _lengths = line_cells(feature.parts, lattice, close=True)
            if len(rows) == 0 and feature.parts:
                rows, cols, _w = point_cells(feature.parts[0][0][:1], feature.parts[0][1][:1], lattice)
        rows, cols, w = _merge(rows, cols, row_areas_km2(lattice, rows) if len(rows) else [])
    ok = lattice.inside(rows, cols)
    return rows[ok], cols[ok], w[ok], how


def reaches_beyond(feature, lattice):
    """True when some of the feature lies beyond the outer edges of the lattice's cells: one of its points is
    west, east, north or south of them. (A feature is summarized from the cells it has INSIDE the data, so
    the numbers of such a feature are those of a part of it; until 2026-12-25 nothing said so: independent
    review. The same test as era5_summary.reaches_beyond.)"""
    if lattice.rows is None or lattice.cols is None or not feature.parts:
        return False
    try:
        x = np.concatenate([np.atleast_1d(np.asarray(p[0], dtype="float64")) for p in feature.parts])
        y = np.concatenate([np.atleast_1d(np.asarray(p[1], dtype="float64")) for p in feature.parts])
    except (TypeError, ValueError):
        return False
    x, y = x[np.isfinite(x)], y[np.isfinite(y)]
    if not len(x) or not len(y):
        return False
    tol = lattice.cell * 1e-9
    return bool(x.min() < lattice.west - tol or x.max() > lattice.east + tol
                or y.max() > lattice.north + tol or y.min() < lattice.south - tol)


def edge_points(feature, lattice):
    """For a point feature, (partial, lost): how many of its points lie beyond the outer edge of the lattice's
    cells by LESS than half a cell, and how many lie farther out. Bilinear interpolation takes the four cells
    whose centers surround a point. A point less than half a cell beyond the edge still has the cells of the
    edge among those four, so it gets a value, made from those alone: partial data. A point farther out has
    none of its four cells in the data and no value. (0, 0) for any other feature and for a lattice with no
    end."""
    if feature.kind != "point" or lattice.rows is None or lattice.cols is None or not feature.parts:
        return 0, 0
    try:
        x = np.concatenate([np.atleast_1d(np.asarray(p[0], dtype="float64")) for p in feature.parts])
        y = np.concatenate([np.atleast_1d(np.asarray(p[1], dtype="float64")) for p in feature.parts])
    except (TypeError, ValueError):
        return 0, 0
    if len(x) != len(y):
        return 0, 0
    ok = np.isfinite(x) & np.isfinite(y)
    fx = (x[ok] - lattice.west) / lattice.cell
    fy = (lattice.north - y[ok]) / lattice.cell
    tol = 1e-9
    out = (fx < -tol) | (fx > lattice.cols + tol) | (fy < -tol) | (fy > lattice.rows + tol)
    close = (fx > -0.5) & (fx < lattice.cols + 0.5) & (fy > -0.5) & (fy < lattice.rows + 0.5)
    return int(np.sum(out & close)), int(np.sum(out & ~close))


def edge_counts(features, beyond, lattice, bilinear):
    """(points, only) for a run: for each feature the number of its points that were interpolated from the
    edge cells alone (``edge_points``), and whether that is all that takes it beyond the data (so that the
    warning of ``beyond_words``, which speaks of a PART of a feature, is not also given for it). Zeros unless
    the points are interpolated."""
    points = np.zeros(len(features), dtype="int64")
    only = np.zeros(len(features), dtype=bool)
    if bilinear:
        for i, f in enumerate(features):
            if beyond[i] and f.kind == "point":
                partial, lost = edge_points(f, lattice)
                points[i] = partial
                only[i] = partial > 0 and lost == 0
    return points, only


def edge_words(result, features, data="the PRISM data"):
    """The warning for points that lie just beyond the edge of the data and were interpolated from the cells of
    the edge alone, or None."""
    points = result.get("edge_points")
    if points is None:
        return None
    hit = [i for i in range(len(features)) if points[i] > 0 and not result["no_values"][i]]
    if not hit:
        return None
    ids = [features[i].oid for i in hit]
    return ("{} point(s) lie just outside the edge of {} (by less than half a cell) and were interpolated with "
            "partial data: object ID(s) {}{}. Interpolation takes a point's value from the four cells around it. "
            "For these points not all four are in the data, so the value comes from the cells of the edge alone. "
            "To have values from all four cells, use data that reach at least one cell beyond every point.".format(
                n0(int(sum(points[i] for i in hit))), data, ", ".join(str(i) for i in ids[:8]),
                " ..." if len(ids) > 8 else ""))


def beyond_words(result, features):
    """The warning for features that lie partly beyond the PRISM data, or None. A point feature that is beyond
    the data only by points that were interpolated at the edge is told of by ``edge_words`` instead."""
    beyond = result.get("beyond")
    if beyond is None:
        return None
    only = result.get("edge_only")
    ids = [features[i].oid for i in range(len(features)) if beyond[i] and not result["no_values"][i]
           and not (only is not None and only[i])]
    if not ids:
        return None
    return ("{} feature(s) reach beyond the area that the PRISM data cover, and are summarized from the part "
            "of them that the data cover: object ID(s) {}{}. Their values are not those of the whole features. "
            "To have those, use PRISM data that cover the whole of each feature.".format(
                n0(len(ids)), ", ".join(str(i) for i in ids[:8]), " ..." if len(ids) > 8 else ""))


class CellSets(object):
    """Every feature's cells in one table: the cells of feature i are entries ptr[i] to ptr[i + 1]; ``cell``
    numbers each entry's cell among the different cells (``urow``, ``ucol``) of all features."""

    def __init__(self, features, lattice, bilinear=False):
        rows, cols, weights, counts, touched = [], [], [], [], []
        for f in features:
            r, c, w, how = feature_cells(f, lattice, bilinear)
            rows.append(r)
            cols.append(c)
            weights.append(w)
            counts.append(len(r))
            touched.append(how == "touched" and len(r) > 0)
        self.n = len(features)
        self.counts = np.array(counts, dtype="int64")
        self.ptr = np.concatenate([[0], np.cumsum(self.counts)]).astype("int64")
        self.touched = np.array(touched, dtype=bool)
        rows = np.concatenate(rows) if rows else np.zeros(0, dtype="int64")
        cols = np.concatenate(cols) if cols else np.zeros(0, dtype="int64")
        self.weight = np.concatenate(weights) if weights else np.zeros(0)
        self.owner = np.repeat(np.arange(self.n), self.counts)
        if len(rows):
            self.r0, self.c0 = int(rows.min()), int(cols.min())
            span = int(cols.max()) - self.c0 + 1
            key = (rows - self.r0) * span + (cols - self.c0)
            ukey, self.cell = np.unique(key, return_inverse=True)
            self.urow = ukey // span + self.r0
            self.ucol = ukey % span + self.c0
        else:
            self.cell = np.zeros(0, dtype="int64")
            self.urow = np.zeros(0, dtype="int64")
            self.ucol = np.zeros(0, dtype="int64")

    def window(self):
        """(first row, row after the last, first column, column after the last) that holds every cell."""
        if len(self.urow) == 0:
            return None
        return int(self.urow.min()), int(self.urow.max()) + 1, int(self.ucol.min()), int(self.ucol.max()) + 1

    def statistics(self, values, want=()):
        """The features' numbers from one value for each different cell (NaN = no data): a dict of arrays,
        one number for each feature. Always "mean" (the weighted mean of the cells that have data); and, as
        asked in ``want``, "min", "max", "sd" (the weighted standard deviation) and "count"."""
        out = {}
        if len(self.cell) == 0:
            for k in ("mean",) + tuple(want):
                out[k] = np.full(self.n, np.nan)
            return out
        v = values[self.cell]
        ok = np.isfinite(v)
        w = np.where(ok, self.weight, 0.0)
        v0 = np.where(ok, v, 0.0)
        sw = np.bincount(self.owner, weights=w, minlength=self.n)
        with np.errstate(invalid="ignore", divide="ignore"):
            mean = np.bincount(self.owner, weights=w * v0, minlength=self.n) / sw
        mean[sw <= 0] = np.nan
        out["mean"] = mean
        if "count" in want:
            out["count"] = np.bincount(self.owner, weights=ok.astype("float64"), minlength=self.n)
        if "sd" in want:
            d = np.where(ok, v0 - np.nan_to_num(mean)[self.owner], 0.0)
            with np.errstate(invalid="ignore", divide="ignore"):
                sd = np.sqrt(np.bincount(self.owner, weights=w * d * d, minlength=self.n) / sw)
            sd[sw <= 0] = np.nan
            out["sd"] = sd
        if "min" in want or "max" in want:
            has = self.counts > 0
            starts = self.ptr[:-1][has]
            for key, fill, fn in (("min", np.inf, np.minimum), ("max", -np.inf, np.maximum)):
                if key in want:
                    got = np.full(self.n, np.nan)
                    red = fn.reduceat(np.where(ok, v, fill), starts)
                    red[~np.isfinite(red)] = np.nan
                    got[has] = red
                    out[key] = got
        return out


# ---------------------------------------------------------------------------
#  time
# ---------------------------------------------------------------------------
def step_end(day, time_step):
    """The day after the last day of the time step that begins on ``day``."""
    if time_step == C.STEP_DAILY:
        return day + datetime.timedelta(days=1)
    if time_step == C.STEP_MONTHLY:
        return datetime.date(day.year + (day.month == 12), day.month % 12 + 1, 1)
    return datetime.date(day.year + 1, 1, 1)


def count_steps(start, end, time_step):
    """How many time steps lie between ``start`` and ``end`` (the day after the last)."""
    if time_step == C.STEP_DAILY:
        return (end - start).days
    if time_step == C.STEP_MONTHLY:
        return (end.year - start.year) * 12 + end.month - start.month
    return end.year - start.year


def _add_months(day, months):
    k = day.year * 12 + day.month - 1 + months
    return datetime.date(k // 12, k % 12 + 1, 1)


def _day_words(day, time_step):
    if time_step == C.STEP_DAILY:
        return day.isoformat()
    if time_step == C.STEP_MONTHLY:
        return "{:04d}-{:02d}".format(day.year, day.month)
    return "{:04d}".format(day.year)


class Period(object):
    """One period of one year. ``key`` orders the periods and is the same for the same period of any
    variable; ``start`` is its first day and ``end`` the day after its last; ``year`` the year it is named
    for; ``expected`` the time steps it has when none is missing; ``steps`` the time steps found for it (as
    numbers of the variable's dates). ``group`` and ``group_label`` name the same period of any year, for an
    average across the years, and ``order`` puts those in the order of the calendar. ``token`` and ``short``
    end a column's name in the wide layout: in a geodatabase and in a dBASE table."""

    def __init__(self, key, label, start, end, year, expected, group, group_label, order, token, short,
                 group_token, group_short):
        self.key = key
        self.label = label
        self.start = start
        self.end = end
        self.year = year
        self.expected = expected
        self.group = group
        self.group_label = group_label
        self.order = order
        self.token = token
        self.short = short
        self.group_token = group_token
        self.group_short = group_short
        self.steps = []


def summary_allowed(summary, time_step):
    """None when ``summary`` can be made from data of this time step, else why not."""
    if summary not in SUMMARIES:
        return "\"{}\" is not one of the ways to summarize. They are: {}.".format(summary, "; ".join(SUMMARIES))
    if time_step == C.STEP_ANNUAL and summary not in (S_EACH, S_YEAR, S_ALL):
        return ("These PRISM data are annual grids, one value for each year, so they cannot be summarized by "
                "month, season or water year. Choose each time step, each calendar year, or the whole span of "
                "dates; or use monthly or daily data.")
    return None


def _period_for(day, time_step, summary, m0, m1):
    """The period that the time step beginning on ``day`` belongs to, or None when it belongs to none (a
    month outside a season of the user's own)."""
    y, m = day.year, day.month
    if summary == S_YEAR or (summary == S_YEAR_FROM and m0 == 1) or (
            summary == S_EACH and time_step == C.STEP_ANNUAL):
        start = datetime.date(y, 1, 1)
        return Period((y, 0), "{:04d}".format(y), start, datetime.date(y + 1, 1, 1), y,
                      count_steps(start, datetime.date(y + 1, 1, 1), time_step), (0,),
                      "Calendar year" if summary != S_EACH else "All years", 1, "{:04d}".format(y),
                      "_{:04d}".format(y), "mean", "_mean")
    if summary == S_EACH or (summary == S_MONTH and time_step == C.STEP_MONTHLY):
        end = step_end(day, time_step)
        if time_step == C.STEP_DAILY:
            return Period((y, m, day.day), day.isoformat(), day, end, y, 1, (m, day.day),
                          "{} {}".format(MONTHS[m - 1], day.day), m * 100 + day.day,
                          "{:04d}_{:02d}_{:02d}".format(y, m, day.day), "{:04d}{:02d}{:02d}".format(y, m, day.day),
                          "{}_{:02d}".format(MON3[m - 1], day.day), "_d{:02d}{:02d}".format(m, day.day))
        return Period((y, m), "{:04d}-{:02d}".format(y, m), day, end, y, 1, (m,), MONTHS[m - 1], m,
                      "{:04d}_{:02d}".format(y, m), "_{:04d}{:02d}".format(y, m), MON3[m - 1], "_" + MON3[m - 1])
    if summary == S_MONTH:
        start = datetime.date(y, m, 1)
        end = _add_months(start, 1)
        return Period((y, m), "{:04d}-{:02d}".format(y, m), start, end, y, count_steps(start, end, time_step),
                      (m,), MONTHS[m - 1], m, "{:04d}_{:02d}".format(y, m), "_{:04d}{:02d}".format(y, m),
                      MON3[m - 1], "_" + MON3[m - 1])
    if summary == S_SEASON:
        for i, (name, months) in enumerate(SEASONS):
            if m in months:
                # DJF is named for the year of its January and February
                year = y + 1 if m == 12 else y
                start = datetime.date(year - 1, 12, 1) if i == 0 else datetime.date(year, months[0], 1)
                end = _add_months(start, 3)
                return Period((year, i), "{:04d} {}".format(year, name), start, end, year,
                              count_steps(start, end, time_step), (i,),
                              "{} ({} to {})".format(name, MONTHS[months[0] - 1], MONTHS[months[2] - 1]), i + 1,
                              "{:04d}_{}".format(year, name), "_{:04d}{}".format(year, name), name, "_" + name)
    if summary in (S_WATER, S_YEAR_FROM):
        first = 10 if summary == S_WATER else m0
        # a year that begins in another month than January is named for the year it ends in
        year = y + 1 if m >= first else y
        start = datetime.date(year - 1, first, 1)
        end = datetime.date(year, first, 1)
        last = MON3[(first + 10) % 12]
        if summary == S_WATER:
            label, group_label, token, short = ("Water year {:04d}".format(year), "Water year (October to September)",
                                                "WY{:04d}".format(year), "_WY{:04d}".format(year))
        else:
            label = "{} {:04d} to {} {:04d}".format(MON3[first - 1], year - 1, last, year)
            group_label = "Year from {} to {}".format(MONTHS[first - 1], MONTHS[(first + 10) % 12])
            token, short = "Y{:04d}".format(year), "_Y{:04d}".format(year)
        return Period((year, 0), label, start, end, year, count_steps(start, end, time_step), (0,), group_label,
                      1, token, short, "mean", "_mean")
    if summary == S_OWN:
        n = (m1 - m0) % 12 + 1                       # months in the season
        if (m - m0) % 12 >= n:
            return None
        # the season is named for the year it ends in
        year = y + 1 if (m0 > m1 and m >= m0) else y
        start = datetime.date(year - 1 if m0 > m1 else year, m0, 1)
        end = _add_months(start, n)
        if m0 == m1:
            label = "{} {:04d}".format(MON3[m0 - 1], year)
            group_label = MONTHS[m0 - 1]
        elif m0 < m1:
            label = "{} to {} {:04d}".format(MON3[m0 - 1], MON3[m1 - 1], year)
            group_label = "{} to {}".format(MONTHS[m0 - 1], MONTHS[m1 - 1])
        else:
            label = "{} {:04d} to {} {:04d}".format(MON3[m0 - 1], year - 1, MON3[m1 - 1], year)
            group_label = "{} to {}".format(MONTHS[m0 - 1], MONTHS[m1 - 1])
        return Period((year, 0), label, start, end, year, count_steps(start, end, time_step), (0,), group_label,
                      1, "S{:04d}".format(year), "_S{:04d}".format(year), "mean", "_mean")
    raise PrismError("\"{}\" is not one of the ways to summarize.".format(summary))


def plan_periods(dates, time_step, summary, first_month=None, last_month=None, date_from=None, date_to=None,
                 span=None):
    """The periods that the time steps beginning on ``dates`` make up, oldest first. Only the time steps
    whose first day lies from ``date_from`` to ``date_to`` are used. Each period lists the time steps found
    for it; ``Period.expected`` says how many it has when none is missing."""
    why = summary_allowed(summary, time_step)
    if why:
        raise PrismError(why)
    m0 = month_number(first_month)
    m1 = month_number(last_month)
    if summary == S_YEAR_FROM and m0 is None:
        raise PrismError("Choose the month the year starts in.")
    if summary == S_OWN and (m0 is None or m1 is None):
        raise PrismError("Choose the first month and the last month of the season.")
    d0 = C._as_date(date_from)
    d1 = C._as_date(date_to)
    if d0 is not None and d1 is not None and d0 > d1:
        raise PrismError("The first day is later than the last day.")
    chosen = [(i, d) for i, d in enumerate(dates)
              if (d0 is None or d >= d0) and (d1 is None or d <= d1)]
    if summary == S_ALL:
        if not chosen:
            return []
        # ``span``: the first and last time step of ALL the variables summarized (see whole_span)
        first, last = span or (chosen[0][1], chosen[-1][1])
        end = step_end(last, time_step)
        label = "{} to {}".format(_day_words(first, time_step),
                                  _day_words(end - datetime.timedelta(days=1), time_step))
        # every time step from the first to the last, so that the table and a warning can say how many of
        # them the data lack (review of 1 December 2026: eleven months of twelve passed as a whole year)
        p = Period((0, 0), label, first, end, last.year, count_steps(first, end, time_step), (0,), label, 1,
                   "all", "_all", "all", "_all")
        p.steps = [i for i, _d in chosen]
        return [p]
    found = {}
    for i, d in chosen:
        p = _period_for(d, time_step, summary, m0, m1)
        if p is None:
            continue
        found.setdefault(p.key, p).steps.append(i)
    return [found[k] for k in sorted(found)]


# ---------------------------------------------------------------------------
#  PRISM data: the netCDF file of PRISM Climate Data
# ---------------------------------------------------------------------------
def _infer_step(dates):
    if len(dates) < 2:
        return C.STEP_MONTHLY
    gap = min((dates[i + 1] - dates[i]).days for i in range(len(dates) - 1))
    return C.STEP_DAILY if gap <= 1 else C.STEP_MONTHLY if gap <= 31 else C.STEP_ANNUAL


_TAILS = {}                          # (a netCDF file's path, size, time of writing, variable) -> dates with values


class NetcdfSource(object):
    """The file that PRISM Climate Data writes: every variable on the same cells and the same dates."""

    kind = "netcdf"

    def __init__(self, path):
        import netCDF4

        self.path = str(path)
        if not os.path.isfile(self.path):
            raise PrismError("There is no file at {}.".format(self.path))
        try:
            self.ds = netCDF4.Dataset(self.path)
        except Exception as e:                                   # noqa: BLE001
            raise PrismError("{} could not be read as a netCDF file: {}".format(self.path, e))
        ds = self.ds
        try:
            for name in ("time", "lat", "lon"):
                if name not in ds.variables:
                    raise PrismError(
                        "{} is not laid out as the PRISM Climate Data tool lays out its file: it has no "
                        "variable named {}. This tool reads the netCDF file that PRISM Climate Data writes, "
                        "or a folder or geodatabase of PRISM's own grids.".format(self.path, name))
            lat = np.asarray(ds.variables["lat"][:], dtype="float64")
            lon = np.asarray(ds.variables["lon"][:], dtype="float64")
            if len(lat) < 1 or len(lon) < 1:
                raise PrismError("{} holds no cells.".format(self.path))
            if "lon_bnds" in ds.variables:
                b = np.asarray(ds.variables["lon_bnds"][0, :], dtype="float64")
                cell = abs(float(b[1] - b[0]))
            elif len(lon) > 1:
                cell = abs(float(lon[1] - lon[0]))
            else:
                raise PrismError("{} does not say how large its cells are.".format(self.path))
            if len(lat) > 1 and lat[1] > lat[0]:
                raise PrismError("{} lists its rows from south to north. This tool reads the netCDF file that "
                                 "PRISM Climate Data writes, whose rows run from north to south.".format(self.path))
            self.lattice = Lattice(lon[0] - cell / 2.0, lat[0] + cell / 2.0, cell, len(lat), len(lon))
            t = ds.variables["time"]
            if str(getattr(t, "units", "")) == C.TIME_UNITS:
                self._dates = [C._EPOCH + datetime.timedelta(days=int(round(float(v)))) for v in t[:]]
            else:
                got = netCDF4.num2date(t[:], t.units, getattr(t, "calendar", "standard"))
                self._dates = [datetime.date(d.year, d.month, d.day) for d in got]
            self.codes = [v.code for v in C.VARIABLES if v.code in ds.variables
                          and tuple(ds.variables[v.code].dimensions) == ("time", "lat", "lon")]
            if not self.codes:
                raise PrismError("{} holds none of PRISM's climate variables ({}).".format(
                    self.path, ", ".join(v.code for v in C.VARIABLES)))
            step = str(getattr(ds, "prism_time_step", "") or "")
            self.time_step = step if step in C.TIME_STEPS else _infer_step(self._dates)
            self.resolution = str(getattr(ds, "prism_resolution", "") or "") or self.lattice.words()
            self.dataset = str(getattr(ds, "prism_dataset", "") or "")
            self.citation = str(getattr(ds, "citation", "") or "")
            self._provisional = None
            if "provisional" in ds.variables:
                self._provisional = np.ma.filled(ds.variables["provisional"][:], -1)
            self._held = {}                  # {code: how many of the file's dates the variable has values for}
            self._void = set()               # the variables with no value at any date
        except Exception:
            self.close()
            raise

    def _has_values(self, code, index):
        """True when the variable has a value anywhere at this date. A few cells are looked at first, since
        one value settles it; all of them only when those few are empty."""
        var = self.ds.variables[code]
        stride = max(1, int(math.sqrt(self.lattice.rows * self.lattice.cols / 10000.0)))
        for step in ((stride, stride), (1, 1)) if stride > 1 else ((1, 1),):
            part = np.ma.filled(np.ma.masked_invalid(var[index, ::step[0], ::step[1]]).astype("float32"), np.nan)
            if np.any(np.isfinite(part) & (part != C.FILL)):
                return True
        return False

    def empty_tail(self, code):
        """How many of the file's LAST dates hold no value for this variable. PRISM Climate Data writes a
        date that PRISM had issued for some variables and not yet for others, with no-data for the others.
        Those dates are not time steps of the variable (second review, 1 December 2026: they counted as
        there, so a year was 12 months of 12 and its value was empty, with nothing said)."""
        if code not in self._held:
            # looked at once for a file as it stands: the dialog and the run that follows share the answer
            # (third review: a whole-country file cost about a second for each variable, each time)
            key = None
            try:
                st = os.stat(self.path)
                key = (os.path.normcase(os.path.abspath(self.path)), st.st_size, st.st_mtime, code)
            except OSError:
                pass
            n = _TAILS.get(key) if key is not None else None
            if n is None:
                n = len(self._dates)
                try:
                    while n > 0 and not self._has_values(code, n - 1):
                        n -= 1
                except Exception:                                # noqa: BLE001
                    n, key = len(self._dates), None
                if key is not None:
                    if len(_TAILS) > 200:
                        _TAILS.clear()
                    _TAILS[key] = n
            if n == 0:
                self._void.add(code)
            self._held[code] = n if n > 0 else len(self._dates)   # a variable with no value at all: as it was
        return len(self._dates) - self._held[code]

    def no_values_at_all(self, code):
        """True when the file holds no value of this variable at any date."""
        self.empty_tail(code)
        return code in self._void

    def dates(self, code):
        return self._dates[:len(self._dates) - self.empty_tail(code)]

    def provisional(self, code, index):
        if self._provisional is None or self._provisional[index] < 0:
            return None
        return bool(self._provisional[index] == 1)

    def grids(self, code, indices, r0, r1, c0, c1):
        """(index, values) for each time step asked for, in order: the cells of rows r0 to r1 and columns c0
        to c1 (the ends not included) as float32, NaN where there is no data."""
        var = self.ds.variables[code]
        per = max(1, (r1 - r0) * (c1 - c0))
        most = max(1, BLOCK_VALUES // per)
        indices = list(indices)
        at = 0
        while at < len(indices):
            end = at + 1
            while end < len(indices) and indices[end] == indices[end - 1] + 1 and end - at < most:
                end += 1
            block = var[indices[at]:indices[end - 1] + 1, r0:r1, c0:c1]
            block = np.ma.filled(np.ma.masked_invalid(block).astype("float32"), np.nan)
            block[block == C.FILL] = np.nan
            for k in range(end - at):
                yield indices[at + k], block[k]
            at = end

    def cost(self):
        """Seconds a grid takes to read, roughly: for the estimate of the time a run will take."""
        return 0.002

    def words(self):
        return "{} ({} grids at {}{})".format(self.path, self.time_step.lower(), self.resolution,
                                              ", " + self.dataset if self.dataset else "")

    def close(self):
        try:
            self.ds.close()
        except Exception:                                        # noqa: BLE001
            pass


# ---------------------------------------------------------------------------
#  PRISM data: grids in folders and geodatabases, as PRISM names them
# ---------------------------------------------------------------------------
# PRISM_ppt_stable_4kmD2_20110101_bil, PRISM_tmean_provisional_4kmM3_202407_bil (the names of PRISM's
# downloads until 2025), and prism_ppt_us_30s_201901 (the names since)
_OLD = re.compile(r"^PRISM_(?P<var>[a-z]+)_(?P<how>stable|provisional|early)_(?P<res>4km|800m)(?P<ver>[A-Za-z]\d)_"
                  r"(?P<date>\d{4}|\d{6}|\d{8})(_(?P<fmt>bil|asc|tif|nc))?$", re.I)
_NEW = re.compile(r"^prism_(?P<var>[a-z]+)_us_(?P<res>25m|30s)_(?P<date>\d{4}|\d{6}|\d{8})$", re.I)
_RES = {"4km": C.RES_4KM, "25m": C.RES_4KM, "800m": C.RES_800M, "30s": C.RES_800M}
_GRID_FILES = (".bil", ".tif", ".tiff", ".asc", ".nc")
# Which of two files of the same grid is used. A file under PRISM's newer names (which say nothing of how
# settled the grid is) is the later download, so it comes before any file under the older names (Jeff, 1
# December 2026).
_RANK = {None: 0, "stable": 1, "provisional": 2, "early": 3}
# PRISM Climate Data keeps its downloads in a folder for each dataset and resolution (an_4km, an_800m,
# lt_800m), and the two datasets carry the SAME file names: only the folder tells them apart.
_SET_FOLDER = re.compile(r"^(an|lt)_(4km|800m)$", re.I)
SET_WORDS = {"an": C.SET_AN, "lt": C.SET_LT}


def dataset_of(folder):
    """"an" or "lt" when ``folder`` is, or lies under, one of the folders PRISM Climate Data keeps a
    dataset's downloads in; else None."""
    for part in reversed(os.path.normpath(str(folder)).replace("/", "\\").split("\\")):
        m = _SET_FOLDER.match(part)
        if m:
            return m.group(1).lower()
    return None


class Entry(object):
    """One grid: a variable on a date. ``path`` is what GDAL opens, or the geodatabase raster's path when
    ``reader`` is "arcpy"; ``how`` is stable, provisional or early where the name says so."""

    def __init__(self, code, date, time_step, resolution, how, path, reader, zipped=False, dataset=None,
                 folder=None):
        self.dataset = dataset       # "an" or "lt" where the folder says so (see dataset_of)
        self.folder = folder
        self.code = code
        self.date = date
        self.time_step = time_step
        self.resolution = resolution
        self.how = how
        self.path = path
        self.reader = reader
        self.zipped = zipped


def parse_name(stem):
    """(code, date, time step, resolution, how) from the name PRISM gives a grid, or None when the name is
    not one of PRISM's or is a grid this tool does not summarize (a thirty-year normal)."""
    m = _OLD.match(stem) or _NEW.match(stem)
    if not m:
        return None
    code = m.group("var").lower()
    if code not in C.BY_CODE:
        return None
    token = m.group("date")
    try:
        if len(token) == 8:
            day, step = datetime.date(int(token[:4]), int(token[4:6]), int(token[6:])), C.STEP_DAILY
        elif len(token) == 6:
            day, step = datetime.date(int(token[:4]), int(token[4:]), 1), C.STEP_MONTHLY
        else:
            day, step = datetime.date(int(token), 1, 1), C.STEP_ANNUAL
    except ValueError:
        return None
    if day.year < 1800 or day.year > 2200:
        return None
    how = m.groupdict().get("how")
    return code, day, step, _RES[m.group("res").lower()], how.lower() if how else None


def is_geodatabase(path):
    return str(path or "").lower().replace("/", "\\").rstrip("\\").endswith(".gdb")


def geodatabase_rasters(gdb):
    """The names of the raster datasets of a file geodatabase, read from its own catalog table (a second or
    so for 1,700 rasters). Opening a geodatabase's rasters one by one through GDAL costs seconds for each."""
    from osgeo import gdal

    gdal.UseExceptions()
    try:
        ds = gdal.OpenEx(str(gdb), gdal.OF_VECTOR, open_options=["LIST_ALL_TABLES=YES"])
        layer = ds.GetLayerByName("GDB_Items") if ds is not None else None
        if layer is None:
            raise RuntimeError("no catalog table")
        names = []
        for f in layer:
            if "DERasterDataset" in (f.GetField("Definition") or "")[:400]:
                names.append(f.GetField("Name"))
        ds = None
        return names
    except Exception:                                            # noqa: BLE001
        import arcpy

        old = arcpy.env.workspace
        try:
            arcpy.env.workspace = str(gdb)
            return list(arcpy.ListRasters() or [])
        finally:
            arcpy.env.workspace = old


def scan_folder(folder, unreadable=None):
    """(entries, not PRISM's): the PRISM grids in a folder and the folders inside it (BIL, TIFF, ASCII and
    netCDF files, loose or inside zip files), and how many grid files had a name that is not one of
    PRISM's. Geodatabases inside the folder are scanned too. The paths of zip files that cannot be opened
    are added to ``unreadable`` (a list): until 2026-12-25 such a file was counted among the names that are
    not PRISM's, so a damaged download was passed over with the word that its NAME was strange (independent
    review)."""
    entries, strange = [], 0
    for where, folders, files in os.walk(str(folder)):
        tag = dataset_of(where)
        for name in list(folders):
            if name.lower().endswith(".gdb"):
                folders.remove(name)
                got, odd = scan_geodatabase(os.path.join(where, name))
                entries += got
                strange += odd
        for name in files:
            stem, ext = os.path.splitext(name)
            ext = ext.lower()
            full = os.path.join(where, name)
            if ext in _GRID_FILES:
                got = parse_name(stem)
                if got:
                    entries.append(Entry(got[0], got[1], got[2], got[3], got[4], full, "gdal", dataset=tag,
                                         folder=where))
                elif stem.lower().startswith("prism"):
                    strange += 1
            elif ext == ".zip" and stem.lower().startswith("prism"):
                try:
                    with zipfile.ZipFile(full) as z:
                        members = z.namelist()
                except Exception:                                # noqa: BLE001
                    if unreadable is None:
                        strange += 1
                    else:
                        unreadable.append(full)
                    continue
                for member in members:
                    mstem, mext = os.path.splitext(os.path.basename(member))
                    if mext.lower() in _GRID_FILES:
                        got = parse_name(mstem)
                        if got:
                            entries.append(Entry(got[0], got[1], got[2], got[3], got[4],
                                                 "/vsizip/{{{}}}/{}".format(full, member), "gdal", zipped=True,
                                                 dataset=tag, folder=where))
    return entries, strange


def scan_geodatabase(gdb):
    """(entries, not PRISM's): the rasters of a file geodatabase that carry the names PRISM gives its grids,
    and how many rasters do not."""
    entries, strange = [], 0
    for name in geodatabase_rasters(gdb):
        got = parse_name(name)
        if got:
            entries.append(Entry(got[0], got[1], got[2], got[3], got[4], os.path.join(str(gdb), name), "arcpy",
                                 dataset=dataset_of(str(gdb)), folder=str(gdb)))
        else:
            strange += 1
    return entries, strange


_ONE_FILE = ("{} is one file. Give the folder that holds the PRISM grids, or the netCDF file that PRISM Climate "
             "Data wrote.")


def path_fault(p):
    """A sentence when ``p`` is nothing that PRISM grids can be listed from, else None: it is a folder, or a
    file geodatabase that is there. Asked of every path as a Catalog is made, and by ``to_come`` of the paths
    that are there while others are yet to be written."""
    if is_geodatabase(p):
        return None if os.path.isdir(p) else "There is no geodatabase at {}.".format(p)
    if os.path.isdir(p):
        return None
    if os.path.isfile(p):
        return _ONE_FILE.format(p)
    if is_geodatabase(os.path.dirname(p.rstrip("\\/"))):
        return ("{} is one raster of a geodatabase. Give the geodatabase that holds the PRISM grids: {}."
                .format(p, os.path.dirname(p.rstrip("\\/"))))
    return "{} is not a folder or a file geodatabase.".format(p)


class Catalog(object):
    """The PRISM grids found in some folders and geodatabases: ``kinds`` maps (time step, resolution) to
    {code: {date: Entry}}. Where the same grid is found more than once, a file under PRISM's newer names is
    kept before one under the older names, a stable grid before a provisional one, and a loose file before
    one inside a zip file. ``sets`` remembers which of PRISM's datasets each variable's grids came from,
    where the folders say so."""

    def __init__(self, paths):
        self.paths = [str(p) for p in paths]
        self.kinds = {}
        self.sets = {}
        self.strange = 0
        self.unreadable = []               # zip files named as PRISM names them that cannot be opened
        self.repeats = 0
        self.found = 0
        for p in self.paths:
            why = path_fault(p)
            if why:
                raise PrismError(why)
            got, odd = scan_geodatabase(p) if is_geodatabase(p) else scan_folder(p, self.unreadable)
            self.strange += odd
            for e in got:
                self.found += 1
                if e.dataset:
                    self.sets.setdefault((e.time_step, e.resolution), {}).setdefault(e.code, {}).setdefault(
                        e.dataset, e.folder)
                slot = self.kinds.setdefault((e.time_step, e.resolution), {}).setdefault(e.code, {})
                old = slot.get(e.date)
                if old is None:
                    slot[e.date] = e
                else:
                    self.repeats += 1
                    if (_RANK.get(e.how, 1), e.zipped) < (_RANK.get(old.how, 1), old.zipped):
                        slot[e.date] = e
        # which grid each zip file that cannot be opened is, by the name PRISM gave the file (None when the
        # name is not that of a grid this tool reads): see damaged_needed
        self.unreadable_grids = dict(
            (p, parse_name(os.path.splitext(os.path.basename(p))[0])) for p in self.unreadable)

    def unreadable_words(self, most=6):
        """The zip files that cannot be opened, for an error about data that were not found."""
        if not self.unreadable:
            return ""
        return (" {} zip file(s) named as PRISM names its grids could NOT BE OPENED: {}{}. A zip file that was "
                "cut short while it was downloaded or copied is like this. Delete them and run PRISM Climate "
                "Data again, which downloads them anew.".format(
                    n0(len(self.unreadable)), "; ".join(self.unreadable[:most]),
                    " ..." if len(self.unreadable) > most else ""))

    def damaged_needed(self, time_step, resolution, codes=None, date_from=None, date_to=None):
        """[(path, code, date)] for the zip files that cannot be opened and whose grid a run of this kind
        asks for, when no copy of that grid that CAN be read was found. ``codes`` are the variables asked
        for (None: all of them), the dates the span asked for (None: no limit).

        Jeff's rule of 25 December 2026: a damaged file whose grid the run would have read stops the run,
        as a damaged TIFF does; one the run would not read only brings a warning. A grid is known by the
        file's NAME, since the file cannot be opened."""
        d0, d1 = C._as_date(date_from), C._as_date(date_to)
        have = self.kinds.get((time_step, resolution), {})
        out = []
        for path in self.unreadable:
            got = self.unreadable_grids.get(path)
            if not got:
                continue
            code, day, step, res = got[0], got[1], got[2], got[3]
            if step != time_step or res != resolution:
                continue
            if codes is not None and code not in codes:
                continue
            if (d0 is not None and day < d0) or (d1 is not None and day > d1):
                continue
            if day in have.get(code, {}):
                continue                 # another copy of the grid was found and can be read
            out.append((path, code, day))
        return out

    def mixed(self, time_step, resolution):
        """A sentence when a variable's grids of this kind come from BOTH of PRISM's datasets, else None.
        The two carry the same file names, so their grids would pass for one series (review of 1 December
        2026: long-term grids for some months and all-networks grids for the rest, with nothing said)."""
        for code, sets in sorted(self.sets.get((time_step, resolution), {}).items()):
            if "an" in sets and "lt" in sets:
                return ("The PRISM data hold {} grids of two of PRISM's datasets under the same file names: {} "
                        "in {}, and {} in {}. They are different data and their files cannot be told apart. "
                        "Give the folder of one dataset, not a folder that holds both.").format(
                            code, SET_WORDS["an"], sets["an"], SET_WORDS["lt"], sets["lt"])
        return None

    def mixed_across(self, time_step, resolution, codes=None):
        """A sentence when the variables of a run come from the two of PRISM's datasets, each variable from
        one of them, else None (Jeff, 27 December 2026: a warning). ``mixed`` stops a run whose ONE variable
        comes from both. Here each variable is whole, so the run goes on, but its columns are not of one
        dataset. Only what the folders say is known: a variable whose folder names no dataset is left out
        of the comparison. ``codes``: the variables the run asks for (None: all that are there)."""
        by_set = {}
        for code, sets in sorted(self.sets.get((time_step, resolution), {}).items()):
            if (codes is None or code in codes) and len(sets) == 1:
                by_set.setdefault(next(iter(sets)), []).append(code)
        if len(by_set) < 2:
            return None
        return ("The variables of this run come from two of PRISM's datasets: {} from {}, and {} from {}. The "
                "two are different data, so the columns of this table are not of one dataset. To have every "
                "variable from the same dataset, give the folder of that dataset alone.").format(", ".join(by_set["an"]), SET_WORDS["an"], ", ".join(by_set["lt"]), SET_WORDS["lt"])

    def kind_words(self):
        """One line for each kind of grid found: for the messages."""
        out = []
        for (step, res), by_code in sorted(self.kinds.items()):
            n = sum(len(d) for d in by_code.values())
            out.append("{} grids at {}: {} ({} grids)".format(step, res, ", ".join(
                v.code for v in C.VARIABLES if v.code in by_code), n0(n)))
        return out


_SCANS = {}                          # (paths) -> (when, Catalog): a scan is kept for a few minutes


def scan(paths, max_age=600.0):
    """The Catalog of these folders and geodatabases. A scan of the same paths made less than ``max_age``
    seconds ago is used again, since a geodatabase of thousands of rasters takes a second or more to list
    and the dialog asks every time a box changes."""
    key = tuple(os.path.normcase(os.path.abspath(str(p))) for p in paths)
    got = _SCANS.get(key)
    if got and max_age and time.time() - got[0] < max_age:
        return got[1]
    cat = Catalog(paths)
    _SCANS[key] = (time.time(), cat)
    return cat


_GDB_LAST = [None, None]             # the geodatabase raster asked for last: its path, ArcGIS's object


def _gdb_raster(path):
    """ArcGIS's raster object for a geodatabase raster. The one asked for last is kept, so that a raster's
    own lattice and then a window of its values cost one opening: 0.17 s for both, the same as the window
    alone (measured on 1,560 monthly rasters, 1 December 2026)."""
    import arcpy

    if _GDB_LAST[0] != path:
        _GDB_LAST[0], _GDB_LAST[1] = None, None
        _GDB_LAST[1] = arcpy.Raster(path)
        _GDB_LAST[0] = path
    return _GDB_LAST[1]


def _gdb_release():
    """Lets go of the geodatabase raster kept last. An open raster holds a lock on its geodatabase, which
    could then not be renamed or deleted until this tool ran again or ArcGIS Pro closed, and a raster
    replaced under the same name was still served from the kept one (second review, 1 December 2026)."""
    _GDB_LAST[0], _GDB_LAST[1] = None, None


def _gdb_reader(path, lattice, r0, r1, c0, c1):
    """A window of a geodatabase raster through ArcGIS's own reader (0.2 s; GDAL's takes seconds for each
    raster of a large geodatabase). ``lattice`` is the raster's OWN lattice. The raster is let go of when
    its window has been read."""
    try:
        return _gdb_window(path, lattice, r0, r1, c0, c1)
    finally:
        _gdb_release()


def _gdb_window(path, lattice, r0, r1, c0, c1):
    import arcpy

    r = _gdb_raster(path)
    corner = arcpy.Point(lattice.west + c0 * lattice.cell, lattice.north - r1 * lattice.cell)
    if getattr(r, "isInteger", False):
        # whole numbers cannot hold NaN: cells with no data are asked for as the end of the raster's own
        # range of numbers, which is then made NaN
        kind = str(getattr(r, "pixelType", "") or "S32").upper()
        bits = max(int("".join(ch for ch in kind if ch.isdigit()) or 32), 8)
        mark = -(2 ** (bits - 1)) if kind.startswith("S") else 2 ** bits - 1
        whole = np.asarray(arcpy.RasterToNumPyArray(r, corner, c1 - c0, r1 - r0, mark))
        a = whole.astype("float32")
        a[whole == mark] = np.nan
        return a
    a = arcpy.RasterToNumPyArray(r, corner, c1 - c0, r1 - r0, np.nan)
    return np.asarray(a, dtype="float32")


def _gdb_lattice(path):
    """The lattice of ONE geodatabase raster. Every raster is asked (review of 1 December 2026: only the
    first of a geodatabase was, so a resampled or projected raster among the others gave values from the
    wrong place, or none, with nothing said)."""
    try:
        r = _gdb_raster(path)
        e = r.extent
        sr = getattr(r, "spatialReference", None)
        if sr is not None and getattr(sr, "type", "") == "Projected":
            raise PrismError(
                "{} is in a projected coordinate system. This tool reads PRISM's grids as PRISM made them, in "
                "latitude and longitude.".format(path))
        wide, tall = float(r.meanCellWidth), float(r.meanCellHeight)
        if abs(wide - tall) > 1e-9 * wide:
            raise PrismError("The PRISM grid at {} has cells that are not square.".format(path))
        return Lattice(e.XMin, e.YMax, wide, r.height, r.width)
    except Exception:
        _gdb_release()
        raise


def whole_grid(own):
    """PRISM's whole-country lattice when ``own`` lies on its cells (cut smaller, whole, or carried on
    beyond PRISM's edge with cells that hold no data), else None. With it as the lattice of a run, the
    grids may differ in extent in any order (review of 1 December 2026: the earliest grid of the first
    variable set the extent for all). A grid that reaches beyond PRISM's edge is not turned away: it is on
    PRISM's cells, and was called resampled or shifted when it was neither (third review)."""
    for g in C.GRIDS.values():
        cell = 1.0 / g["per_degree"]
        if abs(own.cell - cell) > 1e-7 * cell:
            continue
        dr = (C.NORTH - own.north) / cell
        dc = (own.west - C.WEST) / cell
        if abs(dr - round(dr)) > 0.01 or abs(dc - round(dc)) > 0.01:
            return None
        return Lattice(C.WEST, C.NORTH, cell, g["rows"], g["cols"])
    return None


def pick_kind(catalog, time_step=None, resolution=None):
    """Which grids of a Catalog to use. Returns (time step, resolution, time steps found, resolutions found
    for that time step, what is still to choose, why). The fifth is None when the choice is made, or
    "time_step" or "resolution" when the folders hold more than one and none was chosen; a choice that the
    folders do not hold raises."""
    kinds = sorted(catalog.kinds)
    damaged = catalog.unreadable_words() if hasattr(catalog, "unreadable_words") else ""
    if not kinds:
        raise PrismError(
            "No PRISM grid was found in {}. The tool knows a grid by the name PRISM gives it, such as "
            "PRISM_ppt_stable_4kmD2_20110101_bil or prism_ppt_us_30s_201901: BIL, TIFF, ASCII and netCDF "
            "files, loose or in zip files, and rasters in file geodatabases.{}".format(
                "; ".join(catalog.paths), damaged))
    steps = sorted(set(k[0] for k in kinds), key=C.TIME_STEPS.index)
    if time_step:
        if time_step not in steps:
            raise PrismError("No {} grids were found. Found: {}.{}".format(
                time_step.lower(), "; ".join(catalog.kind_words()), damaged))
    elif len(steps) > 1:
        return None, None, steps, [], "time_step", (
            "These PRISM data hold grids of more than one time step. Choose one: {}.".format(
                "; ".join(catalog.kind_words())))
    step = time_step or steps[0]
    ress = sorted(set(k[1] for k in kinds if k[0] == step), key=C.RESOLUTIONS.index)
    if resolution:
        if resolution not in ress:
            raise PrismError("No {} grids at {} were found. Found: {}.{}".format(
                step.lower(), resolution, "; ".join(catalog.kind_words()), damaged))
    elif len(ress) > 1:
        return step, None, steps, ress, "resolution", (
            "These PRISM data hold {} grids at more than one resolution. Choose one: {}.".format(
                step.lower(), "; ".join(catalog.kind_words())))
    return step, resolution or ress[0], steps, ress, None, None


class Outline(object):
    """What some PRISM data hold, learned without opening a grid: enough for ``plan_periods`` and
    ``estimate``, which is what a dialog needs. ``needs`` is None, or "time_step" or "resolution" when the
    data hold more than one and one must be chosen first (``why`` says so in a sentence); the dates are
    known only when nothing is left to choose. ``held`` lists the variables the data hold as far as is
    known: those of the grids chosen, or, while something is left to choose, those of every grid it may
    be chosen from. A dialog offers these and no others (Jeff, 1 December 2026)."""

    def __init__(self, time_step, resolution, dates_by_code, seconds, steps_found, resolutions_found,
                 needs=None, why=None, kind="netcdf", held=None):
        self.time_step = time_step
        self.resolution = resolution
        self._dates = dates_by_code
        self.codes = [v.code for v in C.VARIABLES if v.code in dates_by_code]
        self.held = self.codes if held is None else [v.code for v in C.VARIABLES if v.code in held]
        self._seconds = seconds
        self.steps_found = steps_found
        self.resolutions_found = resolutions_found
        self.needs = needs
        self.why = why
        self.kind = kind

    def dates(self, code):
        return self._dates[code]

    def cost(self):
        return self._seconds

    def span(self):
        """(first day, last day) of everything the data hold, or None."""
        every = [d for ds in self._dates.values() for d in ds]
        if not every:
            return None
        return min(every), step_end(max(every), self.time_step) - datetime.timedelta(days=1)


def clean_paths(paths):
    """The paths of a parameter that takes several: a list, or one text with semicolons between them (the
    form a dialog hands over, with quotes around a path that has a space in it)."""
    if paths is None:
        return []
    if not isinstance(paths, (list, tuple)):
        paths = str(paths).split(";")
    return [str(p).strip().strip("'\"") for p in paths if str(p).strip().strip("'\"")]


# ---------------------------------------------------------------------------
#  PRISM data given as a raster layer of a map
# ---------------------------------------------------------------------------
# A raster layer that shows a netCDF file names the file in one of three ways. Looked at in ArcGIS Pro 3.8.1
# on 1 December 2026; LOOK AGAIN AFTER A PRO UPGRADE (the suite makes the first and third kinds and checks):
#   1. A layer made by Make Multidimensional Raster Layer, which is how PRISM Climate Data adds its layers,
#      has an empty data source. The whole path is inside the description of the layer's dataset, which
#      ArcGIS writes as XML: <AnyType xsi:type='xs:string'>D:\climate\PRISM_climate.nc</AnyType>.
#   2. A layer added by hand (Add Data, Multidimensional Raster Layer) has the path as its data source. In
#      the XML it has the folder in one place (DATABASE=D:\climate, or a property with the key DATABASE)
#      and the file's name in another.
#   3. A layer made by Make NetCDF Raster Layer has the path with the layer's own name after it.
# arcpy.Describe is of no use here: for the first two it names a temporary .afr file.
_NC_IN_XML = re.compile(r">\s*([^<>]+?\.nc)\s*<", re.I)
_FOLDER_IN_XML = re.compile(
    r"(?:DATABASE\s*=\s*|<PathName>\s*|<Key>\s*DATABASE\s*</Key>\s*<Value\b[^>]*>\s*)([^<>;]+)", re.I)


def netcdf_in_texts(texts):
    """The one netCDF file named in some texts taken from a raster layer (its data source, its connection,
    the description of its dataset), or None. Only a file that exists counts, and two different files give
    None: a layer of one netCDF file is what is asked for."""
    files, names, folders = [], [], []
    for text in texts:
        text = str(text or "").strip()
        if not text:
            continue
        if "<" in text:
            # XML writes an ampersand as &amp;, whose semicolon would end a folder's name too soon
            text = html.unescape(text)
            for m in _NC_IN_XML.finditer(text):
                p = m.group(1).strip()
                (files if os.path.isabs(p) else names).append(p)
            folders.extend(m.group(1).strip() for m in _FOLDER_IN_XML.finditer(text))
            continue
        for piece in text.split(";"):
            piece = piece.strip()
            if piece.upper().startswith("DATABASE="):
                piece = piece[len("DATABASE="):].strip()
                folders.append(piece)
            for p in (piece, os.path.dirname(piece)):            # the file, or the file and a layer's name
                if p.lower().endswith(".nc"):
                    (files if os.path.isabs(p) else names).append(p)
                    break
    for folder in folders:
        if folder.lower().endswith(".nc"):
            files.append(folder)
        files.extend(os.path.join(folder, name) for name in names)
    found = None
    for p in files:
        if not (os.path.isabs(p) and os.path.isfile(p)):
            continue
        p = os.path.abspath(p)
        if found is None:
            found = p
        elif os.path.normcase(p) != os.path.normcase(found):
            return None
    return found


def is_layer(item):
    """True for a layer of a map (an arcpy.mp Layer), which can be asked where its data are."""
    return hasattr(item, "getDefinition") or hasattr(item, "dataSource")


def layer_netcdf(layer):
    """The netCDF file a raster layer shows, or None when it shows something else or the file is gone."""
    texts = []
    try:
        texts.append(layer.dataSource)
    except Exception:                                            # noqa: BLE001
        pass
    try:
        props = layer.connectionProperties or {}
        folder = (props.get("connection_info") or {}).get("database")
        if folder:
            texts.append("DATABASE=" + str(folder))
            if props.get("dataset"):
                texts.append(os.path.join(str(folder), str(props["dataset"])))
    except Exception:                                            # noqa: BLE001
        pass
    got = netcdf_in_texts(texts)
    if got:
        return got
    try:
        conn = layer.getDefinition("V3").dataConnection
        texts.extend(getattr(conn, k, None) for k in ("workspaceConnectionString", "dataset"))
    except Exception:                                            # noqa: BLE001
        return None
    return netcdf_in_texts(texts)


def find_layer(maps, text):
    """The raster layer that ``text`` names among the layers of some maps, or None. ``text`` is the layer's
    name, its name with the names of its groups before it, or its address in the project (CIMPATH=...),
    which is what a dialog sometimes hands a tool for a layer. The first map that has one wins, so the
    active map goes first."""
    want = str(text or "").strip().strip("'\"")
    if not want:
        return None
    low = want.lower()
    for m in maps:
        try:
            layers = list(m.listLayers())
        except Exception:                                        # noqa: BLE001
            continue
        for layer in layers:
            try:
                if not layer.isRasterLayer:
                    continue
                uri = str(getattr(layer, "URI", "") or "").lower()
                if want in (layer.name, layer.longName) or (uri and low in (uri, "cimpath=" + uri)):
                    return layer
            except Exception:                                    # noqa: BLE001
                continue
    return None


def data_paths(items, lookup=None):
    """The PRISM data a tool was given, as paths: (paths, a sentence for each layer that stood for its file).
    ``items`` are the values of the tool's parameter: paths, raster layers, or one text with semicolons
    between paths. A raster layer that shows a netCDF file is replaced by the file, since the file is what
    is read: every variable and date in it, whatever the layer shows. ``lookup`` turns a text that is not a
    path into the layer of that name, or None (a dialog may hand over a layer's name). A layer that shows
    no netCDF file raises."""
    if items is None:
        return [], []
    if isinstance(items, str):
        items = clean_paths(items)
    elif not isinstance(items, (list, tuple)):
        items = [items]
    paths, notes, seen = [], [], set()
    for item in items:
        if item is None:
            continue
        layer = item if is_layer(item) else None
        if layer is None:
            path = str(item).strip().strip("'\"")
            if not path:
                continue
            if lookup is not None and not os.path.exists(path):
                layer = lookup(path)
        if layer is not None:
            name = str(getattr(layer, "name", "") or layer)
            path = layer_netcdf(layer)
            if path is None:
                raise PrismError(
                    "The layer {} does not show a netCDF file. Give the netCDF file that PRISM Climate Data "
                    "wrote, or a layer that shows it, or the folders and geodatabases that hold the PRISM "
                    "grids.".format(name))
            notes.append("The layer {} shows {}. That file is what is read: every variable and date in it, "
                         "whatever the layer shows.".format(name, path))
        key = os.path.normcase(os.path.abspath(path))
        if key not in seen:
            seen.add(key)
            paths.append(path)
    return paths, notes


def absent(paths):
    """Those of ``paths`` that are not on disk. In a model the PRISM data may be the output of a tool that
    has not run yet: PRISM Climate Data's netCDF file, joined to the tool that summarizes it. The dialog
    then holds its checks of the data until the tool runs (see the tool's updateMessages).

    Only a file, a folder or a geodatabase ITSELF can be such an output. A path INSIDE a geodatabase or the
    memory workspace is never counted, and neither is anything ArcGIS can find: one raster of a geodatabase
    is no file on disk, yet it is there, and the tool's sentence about it ("... is one raster of a
    geodatabase. Give the geodatabase ...") must stay an error (the reader of 2 December 2026: it had
    become the warning of a file to come, and the run failed later with the same sentence)."""
    import mahalanobis as _mh

    try:
        import arcpy

        there = arcpy.Exists
    except Exception:                                            # noqa: BLE001
        there = os.path.exists
    gone = []
    for p in clean_paths(paths):
        if os.path.exists(p) or _mh.is_memory_workspace(p):
            continue
        if _mh.in_gdb_container(p) and not _mh.is_gdb_workspace(p):
            continue
        try:
            if there(p):
                continue
        except Exception:                                        # noqa: BLE001
            pass
        gone.append(p)
    return gone


_NOT_BOTH = ("Give one netCDF file, or folders and geodatabases of PRISM grids, not both. (To summarize several "
             "netCDF files, run the tool once for each.)")


_FILES_TO_COME = tuple(e for e in _GRID_FILES if e != ".nc") + (".zip",)


def to_come(paths):
    """``(the paths that are not there yet, a fault that waiting cannot cure or None)``, for a dialog that
    finds PRISM data it cannot look at. With paths to come and no fault the dialog warns and lets the tool
    run; with a fault it says the fault, as an error.

    A path to come excuses only itself (the second reader of 2 December 2026: one path to come had turned
    EVERY error of the list into the warning, and the run then failed on a fault that was plain beforehand).
    But only what is wrong with a path BY ITSELF is a fault here; what the data HOLD is a matter for the
    whole list, which cannot be judged until the rest is written. (The third reader: with the data that are
    there outlined alone, a folder that held no grid yet, or no grid of the time step asked for, was an
    error beside a folder to come, and the run would have succeeded.) So:
      - a netCDF file together with anything else is refused, by the names alone;
      - a path that is there must be a folder or a file geodatabase (``path_fault``): one raster of a
        geodatabase and one file that is no netCDF file are said;
      - a path to come whose name is that of one grid file or of a zip file is "one file" already."""
    paths = clean_paths(paths)
    gone = absent(paths)
    if not gone:
        return [], None
    if len(paths) > 1 and any(p.lower().endswith(".nc") and not os.path.isdir(p) for p in paths):
        return gone, _NOT_BOTH
    for p in paths:
        if p in gone:
            if os.path.splitext(p.rstrip("\\/"))[1].lower() in _FILES_TO_COME:
                return gone, _ONE_FILE.format(p)
            continue
        if p.lower().endswith(".nc") and not os.path.isdir(p):
            continue
        why = path_fault(p)
        if why:
            return gone, why
    return gone, None


_OUTLINES = {}                       # a netCDF file's outline, by its path, size and time of writing


def outline(paths, time_step=None, resolution=None, max_age=600.0):
    """The Outline of the PRISM data at ``paths`` (see ``open_source``)."""
    paths = clean_paths(paths)
    if not paths:
        raise PrismError("Give the PRISM data: the netCDF file that PRISM Climate Data wrote, or a folder or "
                         "geodatabase of PRISM grids.")
    files = [p for p in paths if p.lower().endswith(".nc") and not os.path.isdir(p)]
    if files:
        if len(paths) > 1:
            raise PrismError(_NOT_BOTH)
        path = files[0]
        try:
            st = os.stat(path)
            key = (os.path.normcase(os.path.abspath(path)), st.st_size, st.st_mtime)
        except OSError:
            key = None
        if key in _OUTLINES:
            return _OUTLINES[key]
        src = NetcdfSource(path)
        try:
            got = Outline(src.time_step, src.resolution, {c: list(src.dates(c)) for c in src.codes}, src.cost(),
                          [src.time_step], [src.resolution])
        finally:
            src.close()
        if key is not None:
            _OUTLINES.clear()
            _OUTLINES[key] = got
        return got
    cat = scan(paths, max_age)
    step, res, steps, ress, needs, why = pick_kind(cat, time_step or None, resolution or None)
    if needs:
        held = set(c for (s_, _r), by in cat.kinds.items() if step is None or s_ == step for c in by)
        return Outline(step, res, {}, 0.0, steps, ress, needs, why, kind="catalog", held=held)
    two = cat.mixed(step, res)
    if two:
        raise PrismError(two)
    by_code = cat.kinds[(step, res)]
    slow = any(e.reader == "arcpy" or e.zipped for d in by_code.values() for e in d.values())
    return Outline(step, res, {c: sorted(d) for c, d in by_code.items()}, 0.2 if slow else 0.06, steps, ress,
                   kind="catalog")


class CatalogSource(object):
    """PRISM grids kept one to a file or one to a geodatabase raster. Every grid may have its own extent
    (a grid cut to a state is as good as a whole one), but all must lie on PRISM's own cells: the lattice of
    a run is PRISM's whole-country lattice, and a grid that is not a part of it is refused."""

    kind = "catalog"
    gdb_reader = staticmethod(_gdb_reader)       # tests put their own here
    gdb_lattice = staticmethod(_gdb_lattice)

    def __init__(self, catalog, time_step=None, resolution=None):
        self.catalog = catalog
        step, res, _steps, _ress, needs, why = pick_kind(catalog, time_step, resolution)
        if needs:
            raise PrismError(why)
        self.time_step, self.resolution = step, res
        two = catalog.mixed(step, res)
        if two:
            raise PrismError(two)
        self.by_code = catalog.kinds[(self.time_step, self.resolution)]
        self.codes = [v.code for v in C.VARIABLES if v.code in self.by_code]
        self._dates = {c: sorted(self.by_code[c]) for c in self.codes}
        self.dataset = ""
        self.citation = ""
        self._lattices = {}
        first = self.by_code[self.codes[0]][self._dates[self.codes[0]][0]]
        own = self._lattice_of(first)
        _gdb_release()
        whole = whole_grid(own)
        named = 1.0 / C.GRIDS[self.resolution]["per_degree"]
        if whole is None or abs(whole.cell - named) > 1e-7 * named:
            # the help has always said so; until the second review of 1 December 2026 grids that were all
            # shifted or resampled alike were read, and only grids that disagreed with each other refused
            raise PrismError(
                "The PRISM grid at {} is not on PRISM's own {} cells: its cells are {:.6f} degrees wide and "
                "begin at longitude {:.6f}, latitude {:.6f}. This tool reads PRISM's grids as PRISM made them. "
                "A grid cut to a smaller area is read; one that was resampled, shifted or projected is "
                "not.".format(first.path, self.resolution, own.cell, own.west, own.north))
        self.lattice = whole
        # the rows and columns of the lattice that EVERY grid read so far holds (first row, row after the last,
        # first column, column after the last): a grid cut to a smaller area holds fewer than the lattice
        self.covered = None
        self._readers = set(e.reader for d in self.by_code.values() for e in d.values())
        self._zipped = any(e.zipped for d in self.by_code.values() for e in d.values())

    def _lattice_of(self, entry):
        """The lattice of one grid: its own, asked of every grid."""
        if entry.reader == "arcpy":
            return type(self).gdb_lattice(entry.path)
        got = self._lattices.get(entry.path)
        if got is None:
            got, _ds = self._open(entry)
            self._lattices[entry.path] = got
        return got

    @staticmethod
    def _open(entry):
        from osgeo import gdal

        gdal.UseExceptions()
        try:
            ds = gdal.Open(entry.path)
            if ds is not None and ds.RasterCount == 0:
                subs = ds.GetSubDatasets()
                ds = gdal.Open(subs[0][0]) if subs else None
        except Exception as e:                                   # noqa: BLE001
            raise PrismError("The PRISM grid at {} could not be read: {}".format(entry.path, e))
        if ds is None or ds.RasterCount == 0:
            raise PrismError("The PRISM grid at {} could not be read.".format(entry.path))
        gt = ds.GetGeoTransform()
        if abs(gt[2]) > 1e-12 or abs(gt[4]) > 1e-12 or gt[5] >= 0 or abs(abs(gt[5]) - gt[1]) > 1e-9 * gt[1]:
            raise PrismError("The PRISM grid at {} is turned or has cells that are not square.".format(entry.path))
        if abs(gt[1]) > 1.0:
            raise PrismError(
                "The PRISM grid at {} has cells {} units wide, so it is not in latitude and longitude. This "
                "tool reads PRISM's grids as PRISM made them.".format(entry.path, gt[1]))
        return Lattice(gt[0], gt[3], gt[1], ds.RasterYSize, ds.RasterXSize), ds

    def dates(self, code):
        return self._dates[code]

    def provisional(self, code, index):
        how = self.by_code[code][self._dates[code][index]].how
        return None if how is None else how != "stable"

    def _offsets(self, own, entry):
        """How many rows and columns the grid's first cell lies from the lattice's."""
        L = self.lattice
        if abs(own.cell - L.cell) > 1e-7 * L.cell:
            raise PrismError("The PRISM grid at {} has cells of another size ({:.6f} degrees) than the others "
                             "({:.6f}). Summarize one resolution at a time.".format(entry.path, own.cell, L.cell))
        dr = (L.north - own.north) / L.cell
        dc = (own.west - L.west) / L.cell
        if abs(dr - round(dr)) > 0.01 or abs(dc - round(dc)) > 0.01:
            raise PrismError("The cells of the PRISM grid at {} do not line up with the cells of the others. "
                             "It may have been resampled.".format(entry.path))
        return int(round(dr)), int(round(dc))

    def grids(self, code, indices, r0, r1, c0, c1):
        try:
            for got in self._grids(code, indices, r0, r1, c0, c1):
                yield got
        finally:
            _gdb_release()               # however the reading ends, no raster of a geodatabase stays open

    def _grids(self, code, indices, r0, r1, c0, c1):
        dates = self._dates[code]
        for i in indices:
            entry = self.by_code[code][dates[i]]
            out = np.full((r1 - r0, c1 - c0), np.nan, dtype="float32")
            if entry.reader == "arcpy":
                own, ds = self._lattice_of(entry), None
            else:
                own, ds = self._open(entry)
            dr, dc = self._offsets(own, entry)
            cov = (dr, dr + own.rows, dc, dc + own.cols)
            self.covered = cov if self.covered is None else (
                max(self.covered[0], cov[0]), min(self.covered[1], cov[1]),
                max(self.covered[2], cov[2]), min(self.covered[3], cov[3]))
            # the part of the window that this grid holds, in the grid's own rows and columns
            a0, a1 = max(r0 - dr, 0), min(r1 - dr, own.rows)
            b0, b1 = max(c0 - dc, 0), min(c1 - dc, own.cols)
            if a1 > a0 and b1 > b0:
                if entry.reader == "arcpy":
                    got = type(self).gdb_reader(entry.path, own, a0, a1, b0, b1)
                    if got.shape != (a1 - a0, b1 - b0):
                        raise PrismError(
                            "The raster {} did not give the cells asked of it ({} by {} came, {} by {} "
                            "were asked for).".format(entry.path, got.shape[0], got.shape[1], a1 - a0, b1 - b0))
                else:
                    band = ds.GetRasterBand(1)
                    got = band.ReadAsArray(b0, a0, b1 - b0, a1 - a0).astype("float32")
                    nd = band.GetNoDataValue()
                    if nd is not None:
                        got[got == np.float32(nd)] = np.nan
                got[(got == C.FILL) | (np.abs(got) > 1e30)] = np.nan
                out[a0 + dr - r0:a1 + dr - r0, b0 + dc - c0:b1 + dc - c0] = got
            ds = None
            yield i, out

    def cost(self):
        if "arcpy" in self._readers or self._zipped:
            return 0.2
        return 0.06

    def words(self):
        return "{} ({} grids at {})".format("; ".join(self.catalog.paths), self.time_step.lower(), self.resolution)

    def close(self):
        _gdb_release()


def open_source(paths, time_step=None, resolution=None, max_age=600.0):
    """The PRISM data at ``paths``: one netCDF file written by PRISM Climate Data, or one or more folders and
    file geodatabases of PRISM's own grids."""
    paths = clean_paths(paths)
    if not paths:
        raise PrismError("Give the PRISM data: the netCDF file that PRISM Climate Data wrote, or a folder or "
                         "geodatabase of PRISM grids.")
    files = [p for p in paths if p.lower().endswith(".nc") and not os.path.isdir(p)]
    if files:
        if len(paths) > 1:
            raise PrismError(_NOT_BOTH)
        return NetcdfSource(files[0])
    return CatalogSource(scan(paths, max_age), time_step or None, resolution or None)


# ---------------------------------------------------------------------------
#  the summary
# ---------------------------------------------------------------------------
def whole_span(source, codes, date_from=None, date_to=None):
    """(first, last) time step that ANY of these variables has in the span of dates asked for, or None.
    The whole span of dates is one period for all the variables, so one that begins later or ends sooner
    than the others is seen to lack time steps (second review, 1 December 2026: ten years of one variable
    and two of another shared a row that named the ten, with nothing said)."""
    d0, d1 = C._as_date(date_from), C._as_date(date_to)
    days = [d for c in codes for d in source.dates(c) if (d0 is None or d >= d0) and (d1 is None or d <= d1)]
    return (min(days), max(days)) if days else None


def absent_periods(source, codes, plans, summary, first_month=None, last_month=None, date_from=None,
                   date_to=None):
    """The names of the periods that lie between the first and the last time step used and of which the data
    hold no time step, for ANY of the variables: oldest first. (Until 2026-12-25 the table simply had no row
    for them and nothing was said: independent review.)

    PRISM Climate Data can be asked for chosen months of every year, and such data lack the other months by
    design. So a time step is looked for only in the months of the year that the data hold in some year. One
    year of January, March and April is therefore taken as it is: nothing tells a February that was never
    asked for from one that is missing. A period that has SOME of its time steps is not named here; it is
    left out or kept, and told of, as a period that lacks time steps.

    ``plans``: {code: its periods}, as plan_periods gave them."""
    if summary == S_ALL:
        return []                    # one period; its own warning counts the time steps it lacks
    d0, d1 = C._as_date(date_from), C._as_date(date_to)
    have = set(d for c in codes for d in source.dates(c) if (d0 is None or d >= d0) and (d1 is None or d <= d1))
    if len(have) < 2:
        return []
    m0, m1 = month_number(first_month), month_number(last_month)
    months_held = set(d.month for d in have)
    keys = set(p.key for c in codes for p in plans.get(c) or [])
    out = {}
    day, last = min(have), max(have)
    while day < last:
        if day not in have and (source.time_step == C.STEP_ANNUAL or day.month in months_held):
            p = _period_for(day, source.time_step, summary, m0, m1)
            if p is not None and p.key not in keys:
                out.setdefault(p.key, p.label)
        day = step_end(day, source.time_step)
    return [out[k] for k in sorted(out)]


def nothing_words(source, variables=None, date_from=None, date_to=None, summary=S_EACH, first_month=None,
                  last_month=None):
    """Why a run has no period at all, in a sentence: the true cause, of two. (Until 2026-12-25 a season of
    the user's own whose months the data do not hold read "The PRISM data hold no time step in the span of
    dates asked for", as in Summarize ERA5 Data: independent review.) The dialog asks this too."""
    try:
        codes = [v.code for v in C.variables_from(variables)] if variables else list(source.codes)
        d0, d1 = C._as_date(date_from), C._as_date(date_to)
        m0, m1 = month_number(first_month), month_number(last_month)
        in_dates = any((d0 is None or d >= d0) and (d1 is None or d <= d1)
                       for c in codes if c in source.codes for d in source.dates(c))
    except Exception:                                            # noqa: BLE001
        in_dates = False
    if in_dates and summary == S_OWN and m0 and m1:
        return ("The PRISM data hold time steps in the dates asked for, but none of them lies in the months of "
                "the season, {} to {}. Choose months that the data hold, or another way to summarize.".format(
                    MONTHS[m0 - 1], MONTHS[m1 - 1]))
    return "The PRISM data hold no time step in the span of dates asked for."


class Row(object):
    """One row of the result for every feature: a period, or the same period of every year."""

    def __init__(self):
        self.label = ""
        self.start = None
        self.end = None              # the LAST day (not the day after)
        self.year = None
        self.steps = 0
        self.expected = 0
        self.provisional = None
        self.order = 1
        self.first_year = None
        self.last_year = None
        self.years = 0
        self.token = ""
        self.short = ""


def summarize(source, features, variables=None, date_from=None, date_to=None, summary=S_EACH, first_month=None,
              last_month=None, across_years=False, point_method=PT_CELL, statistics=(), keep_incomplete=False,
              say=None, warn=None, step=None, cancelled=None):
    """The numbers of the table, without arcpy. Returns a dict:

    codes        the variables summarized, in PRISM's order
    rows         a Row for each period (or, with ``across_years``, for the same period of every year)
    values       {code: {"mean": array, "min": ..., "max": ..., "sd": ...}}, each array features by rows;
                 with ``across_years`` also "ylo", "yhi" and "ysd": each feature's lowest and highest
                 value among the years, and the standard deviation of its yearly values (n - 1)
    cells        for each feature, how many cells stand for it
    touched      for each feature, True when it is a polygon that held no cell center
    left_out     {code: [labels of the periods left out because they lack time steps]}
    """
    say = say or (lambda text: None)
    warn = warn or (lambda text: None)
    step = step or (lambda percent, text: None)
    cancelled = cancelled or (lambda: False)

    codes = [v.code for v in C.variables_from(variables)] if variables else list(source.codes)
    missing = [c for c in codes if c not in source.codes]
    if missing:
        raise PrismError("These PRISM data do not hold: {}. They hold: {}.".format(
            ", ".join(missing), ", ".join(source.codes)))
    if not codes:
        raise PrismError("Choose at least one climate variable.")
    if across_years and summary == S_ALL:
        raise PrismError("The whole span of dates is one period, so there is nothing to average across the "
                         "years. Choose another way to summarize, or leave the average across the years off.")
    want = []
    lines_or_polygons = any(f.kind != "point" for f in features)
    for label in statistics or ():
        if label not in STATISTICS:
            raise PrismError("\"{}\" is not one of the statistics. They are: {}.".format(
                label, "; ".join(STATISTICS)))
        if lines_or_polygons:
            want.append("count" if label == ST_COUNT else STAT_KEYS[label])
    bilinear = point_method == PT_BILINEAR
    if point_method not in POINT_METHODS:
        raise PrismError("\"{}\" is not one of the ways to value a point. They are: {}.".format(
            point_method, "; ".join(POINT_METHODS)))

    sets = CellSets(features, source.lattice, bilinear)
    F = len(features)
    if getattr(source, "covered", None) is not None:
        source.covered = None            # of this run's grids only

    # the periods of each variable, and the rows they make
    plans, used, left_out = {}, {}, {}
    partial = {}                     # {code: [(label, time steps it has, time steps it should have)]}
    meta = {}
    span = whole_span(source, codes, date_from, date_to) if summary == S_ALL else None
    for code in codes:
        periods = plan_periods(source.dates(code), source.time_step, summary, first_month, last_month,
                               date_from, date_to, span)
        plans[code] = periods
        # the whole span is one period and is never left out: a warning says what it lacks
        keep = keep_incomplete or summary == S_ALL
        used[code] = [p for p in periods if p.steps and (keep or len(p.steps) >= p.expected)]
        left_out[code] = [p.label for p in periods if p.steps and len(p.steps) < p.expected and not keep]
        short = [p for p in used[code] if len(p.steps) < p.expected]
        if short:
            partial[code] = [(p.label, len(p.steps), p.expected) for p in short]
        for p in used[code]:
            meta.setdefault(p.key, p)
    if not meta:
        some = any(plans[c] for c in codes)
        raise PrismError(
            "No period of these dates has all its time steps, so there is nothing to summarize. {}".format(
                "Check \"Keep periods that lack some of their time steps\" to summarize what is there, or "
                "choose a way to summarize that the dates fill." if some else
                nothing_words(source, variables, date_from, date_to, summary, first_month, last_month)))
    keys = sorted(meta)
    # The periods that the data do not hold at all, and the table's periods that one variable has no time
    # step for: the table had no row, or an empty value, and nothing was said (independent review,
    # 2026-12-25). With the average across the years a variable of fewer years is told of below (years_of).
    absent = absent_periods(source, codes, plans, summary, first_month, last_month, date_from, date_to)
    lacking = {}
    if not across_years and summary != S_ALL:
        for code in codes:
            mine = set(p.key for p in plans[code])
            gone = [meta[k].label for k in keys if k not in mine] if mine else []
            if gone:
                lacking[code] = gone
    rows = []
    if across_years:
        groups = sorted(set((meta[k].order, meta[k].group) for k in keys))
        col_of_group = {g: i for i, g in enumerate(groups)}
        for order, g in groups:
            mine = [meta[k] for k in keys if (meta[k].order, meta[k].group) == (order, g)]
            r = Row()
            r.label = mine[0].group_label
            r.order = order
            r.first_year, r.last_year = min(p.year for p in mine), max(p.year for p in mine)
            r.years = len(mine)
            r.token, r.short = mine[0].group_token, mine[0].group_short
            rows.append(r)
    else:
        col_of_key = {k: i for i, k in enumerate(keys)}
        for k in keys:
            p = meta[k]
            r = Row()
            r.label, r.start, r.end = p.label, p.start, p.end - datetime.timedelta(days=1)
            r.year, r.expected, r.order = p.year, p.expected, p.order
            r.token, r.short = p.token, p.short
            rows.append(r)
    K = len(rows)
    # the table's N_Years, First_Year and Last_Year are of all the variables together: a variable averaged
    # over fewer years is told apart here, for a warning (second review, 1 December 2026)
    years_of = {}
    if across_years:
        for code in codes:
            per = {}
            for p in used[code]:
                per.setdefault(col_of_group[(p.order, p.group)], []).append(p.year)
            if per and (len(per) != K or any(len(ys) != rows[g].years for g, ys in per.items())):
                every = [y for ys in per.values() for y in ys]
                years_of[code] = (min(len(ys) for ys in per.values()), max(len(ys) for ys in per.values()),
                                  min(every), max(every), K - len(per))
    year_keys = list(YEAR_KEYS) if across_years else []
    size = F * K * (len(codes) * (1 + len(want) + len(year_keys) + (1 if across_years else 0))
                    + (5 if across_years else 0)) * 8
    if size > RESULT_BYTES:
        raise PrismError(
            "{} features and {} periods make {} numbers for each of {} variable(s), which is more than this "
            "tool holds at once. Summarize fewer features, a shorter span of dates or longer periods.".format(
                n0(F), n0(K), n0(F * K), len(codes)))
    # averages across the years keep every cell's sum, count and mean for each period of the year
    if across_years and size + 3 * K * len(sets.urow) * 8 > RESULT_BYTES:
        raise PrismError(
            "The averages across the years keep three numbers for each of the {} cells of the features in each "
            "of {} periods, which is more than this tool holds at once. Summarize fewer or smaller features, or "
            "longer periods.".format(n0(len(sets.urow)), n0(K)))

    values = {c: {k: np.full((F, K), np.nan) for k in ["mean"] + [w for w in want if w != "count"] + year_keys}
              for c in codes}
    counts = np.full((F, K), np.nan) if "count" in want else None
    # the time steps summarized for each variable in each period (Jeff, 29 December 2026: a count for each
    # variable, beside N_Steps, which is the most among them). 0 where a variable has no such period.
    steps_of = {c: np.zeros(K, dtype=np.int64) for c in codes}
    # with the average across the years: in how many of the years each feature has a value of each variable
    # for each period (Jeff, 30 December 2026: a count for each variable there too, beside N_Years, which is
    # of all the variables together). They are the years the lowest year, the highest year and the standard
    # deviation of the years are of. 0 where a feature has no value in any year.
    years_n = {c: np.zeros((F, K), dtype=np.int64) for c in codes} if across_years else {}
    total_grids = sum(len(p.steps) for c in codes for p in used[c])
    done = 0
    began = time.time()
    window = sets.window()
    ncells = len(sets.urow)

    def tick(code):
        if total_grids:
            left = ""
            spent = time.time() - began
            if done >= 5 and spent > 3:
                left = " (about {} left)".format(G.span(spent / done * (total_grids - done)))
            step(100.0 * done / total_grids, "Reading PRISM grids of {}: {} of {}{}".format(
                code, n0(done), n0(total_grids), left))

    provisional_seen = {}
    made = {c: set() for c in codes}         # the table's columns of periods that each variable was worked out for
    for code in codes:
        total_var = C.BY_CODE[code].total
        dates = source.dates(code)
        periods = used[code]
        if not periods:
            continue
        wanted = [i for p in periods for i in p.steps]
        feed = source.grids(code, wanted, *window) if window else None
        gsum = gcnt = None
        if across_years:
            gsum = np.zeros((K, ncells))
            gcnt = np.zeros((K, ncells))
            # each feature's own value in each year: how many years, their running mean and sum of
            # squares (Welford's way, so that no year has to be kept), the lowest and the highest
            yn, ymean, ym2 = np.zeros((F, K)), np.zeros((F, K)), np.zeros((F, K))
            ylo, yhi = np.full((F, K), np.inf), np.full((F, K), -np.inf)
        for p in periods:
            acc = np.zeros(ncells)
            weight = 0.0
            prov = 0
            prov_known = True
            for i in p.steps:
                if cancelled():
                    raise Cancelled()
                if feed is not None:
                    got_i, grid = next(feed)
                    if got_i != i:
                        raise PrismError("The PRISM grids came back out of order.")
                    cellvals = grid[sets.urow - window[0], sets.ucol - window[2]].astype("float64")
                    if total_var:
                        acc += cellvals
                    else:
                        days = (step_end(dates[i], source.time_step) - dates[i]).days
                        acc += cellvals * days
                        weight += days
                state = source.provisional(code, i)
                if state is None:
                    prov_known = False
                elif state:
                    prov += 1
                done += 1
                if done % 5 == 0 or done == total_grids:
                    tick(code)
            cell_value = acc if total_var else (acc / weight if weight else np.full(ncells, np.nan))
            made[code].add(col_of_group[(p.order, p.group)] if across_years else col_of_key[p.key])
            if across_years:
                g = col_of_group[(p.order, p.group)]
                ok = np.isfinite(cell_value)
                gsum[g] += np.where(ok, cell_value, 0.0)
                gcnt[g] += ok
                year_value = sets.statistics(cell_value)["mean"]
                has = np.isfinite(year_value)
                v = np.where(has, year_value, 0.0)
                yn[:, g] += has
                with np.errstate(invalid="ignore", divide="ignore"):
                    delta = np.where(has, v - ymean[:, g], 0.0)
                    ymean[:, g] += np.where(has, delta / yn[:, g], 0.0)
                ym2[:, g] += delta * np.where(has, v - ymean[:, g], 0.0)
                ylo[:, g] = np.where(has, np.minimum(ylo[:, g], v), ylo[:, g])
                yhi[:, g] = np.where(has, np.maximum(yhi[:, g], v), yhi[:, g])
            else:
                col = col_of_key[p.key]
                got = sets.statistics(cell_value, want)
                for k in values[code]:
                    values[code][k][:, col] = got[k]
                if counts is not None:
                    counts[:, col] = np.fmax(counts[:, col], got["count"])
                rows[col].steps = max(rows[col].steps, len(p.steps))
                steps_of[code][col] = len(p.steps)
                # the most that any variable had; None while no variable's names have said (a later
                # variable under PRISM's older names met None here and stopped the run with a TypeError)
                if prov_known:
                    before = provisional_seen.get(col)
                    provisional_seen[col] = prov if before is None else max(before, prov)
                else:
                    provisional_seen.setdefault(col, None)
        if across_years:
            with np.errstate(invalid="ignore", divide="ignore"):
                gmean = gsum / gcnt
            gmean[gcnt <= 0] = np.nan
            for g in range(K):
                got = sets.statistics(gmean[g], want)
                for k in values[code]:
                    if k in got:
                        values[code][k][:, g] = got[k]
                if counts is not None:
                    counts[:, g] = np.fmax(counts[:, g], got["count"])
            with np.errstate(invalid="ignore", divide="ignore"):
                ysd = np.sqrt(np.maximum(ym2, 0.0) / (yn - 1.0))
            ysd[yn < 2] = np.nan                     # one year has no standard deviation
            values[code]["ylo"] = np.where(yn > 0, ylo, np.nan)
            values[code]["yhi"] = np.where(yn > 0, yhi, np.nan)
            values[code]["ysd"] = ysd
            years_n[code] = yn.astype(np.int64)
    if not across_years:
        for col, r in enumerate(rows):
            r.provisional = provisional_seen.get(col)
    step(100.0, "Writing the table")
    # The features that reach beyond the data: beyond the lattice (a netCDF file cut to a study area, PRISM's
    # own edge), or onto cells that a grid cut to a smaller area does not hold. They are summarized from the
    # cells they have inside, and until 2026-12-25 nothing said so (independent review).
    beyond = np.array([sets.counts[i] > 0 and reaches_beyond(f, source.lattice) for i, f in enumerate(features)],
                      dtype=bool)
    edge_n, edge_only = edge_counts(features, beyond, source.lattice, bilinear)
    cov = getattr(source, "covered", None)
    if cov is not None and len(sets.urow):
        off = (sets.urow < cov[0]) | (sets.urow >= cov[1]) | (sets.ucol < cov[2]) | (sets.ucol >= cov[3])
        if off.any():
            # PARTLY outside: some of the feature's cells are held by every grid and some are not. A feature
            # with none of its cells in one of the grids (a point beyond a cut grid) has no value there, which
            # the table shows; it is not a number made from a part.
            n_off = np.bincount(sets.owner[off[sets.cell]], minlength=sets.n)
            beyond |= (n_off > 0) & (n_off < sets.counts)
    # The features with a value in some periods and none in others: grids of different extents, or a date of
    # a file that holds no data at the feature's cells. Only a feature with no value AT ALL was spoken of
    # until 2026-12-25 (independent review). Counted over the periods each variable was worked out for: a
    # variable with no time step for a period is told of by ``lacking``.
    filled, holes = np.zeros(F, dtype=bool), np.zeros(F, dtype=int)
    for c in codes:
        cols = sorted(made[c])
        if cols:
            ok = np.isfinite(values[c]["mean"][:, cols])
            filled |= ok.any(axis=1)
            holes += (~ok).sum(axis=1)
    some_empty = filled & (holes > 0)
    return {
        "beyond": beyond, "edge_points": edge_n, "edge_only": edge_only,
        "absent": absent, "lacking": lacking,
        "some_empty": some_empty, "empty_values": int(holes[some_empty].sum()),
        "codes": codes, "rows": rows, "values": values, "counts": counts, "want": want,
        "steps_of": steps_of, "years_n": years_n,
        "cells": sets.counts.copy(), "touched": sets.touched.copy(), "left_out": left_out,
        "partial": partial, "years_of": years_of,
        # the variables that have no time step at all in the dates asked for: their columns are empty
        "no_steps": [c for c in codes if not plans[c]],
        "no_values":~np.any([np.isfinite(values[c]["mean"]).any(axis=1) for c in codes], axis=0),
        "across_years": bool(across_years), "summary": summary, "bilinear": bilinear,
        "grids": total_grids, "seconds": time.time() - began, "time_step": source.time_step,
        "keep_incomplete": bool(keep_incomplete),
    }


def estimate(source, n_features, variables=None, date_from=None, date_to=None, summary=S_EACH, first_month=None,
             last_month=None, across_years=False, keep_incomplete=False):
    """(rows for each feature, grids to read, seconds, periods left out): what a run would do, worked out
    from the dates alone, for the dialog."""
    codes = [v.code for v in C.variables_from(variables)] if variables else list(source.codes)
    codes = [c for c in codes if c in source.codes]
    keys, groups, grids, left = set(), set(), 0, 0
    span = whole_span(source, codes, date_from, date_to) if summary == S_ALL else None
    for code in codes:
        for p in plan_periods(source.dates(code), source.time_step, summary, first_month, last_month,
                              date_from, date_to, span):
            if p.steps and (keep_incomplete or summary == S_ALL or len(p.steps) >= p.expected):
                keys.add(p.key)
                groups.add((p.order, p.group))
                grids += len(p.steps)
            elif p.steps:
                left += 1
    rows = len(groups) if across_years else len(keys)
    return rows, grids, grids * source.cost(), left


# ---------------------------------------------------------------------------
#  the table's columns and rows
# ---------------------------------------------------------------------------
def _alias(code, what=None, across=False):
    """``across``: the number is an average across the years, and the alias says so (until 2026-12-25 the
    mean of the years' totals read "total": independent review of Summarize ERA5 Data, the same words)."""
    v = C.BY_CODE[code]
    how = "total" if v.total else "average"
    text = "{}{}, {} ({}){}".format(v.long_name[:1].upper(), v.long_name[1:], how, v.units,
                                    ", averaged across the years" if across else "")
    return text if not what else "{}: {}".format(text, what)


def stat_field(code, key):
    """The column of a statistic of a variable: ppt, ppt_min, ppt_max, ppt_sd; ppt_n, the time steps
    summarized for the variable; and, with the average across the years, ppt_ylo, ppt_yhi, ppt_ysd and
    ppt_yn, the years the feature has a value of the variable in."""
    return code if key == "mean" else "{}_{}".format(SHORT.get(code, code), key)


def count_alias(code, across=False):
    """The alias of a variable's count: of time steps, or (``across``) of the years averaged."""
    v = C.BY_CODE[code]
    return "{}{}: {}".format(v.long_name[:1].upper(), v.long_name[1:],
                             "years averaged" if across else "time steps summarized")


def year_field(code, row, key, dbf):
    """The column of a feature's lowest year, highest year or standard deviation of the years in the wide
    layout: ppt_Jan_ylo in a geodatabase table and PP_Jan_ylo in a dBASE table. Where the period is the
    year itself (its column is ppt_mean) the name is the one the other layout uses: ppt_ylo. A dBASE name
    that would pass ten letters drops what it can: PP_d0115lo."""
    if row.token == "mean":
        return "{}_{}".format(CODE2[code], key) if dbf else stat_field(code, key)
    name = "{}_{}".format(CODE2[code] + row.short if dbf else "{}_{}".format(code, row.token), key)
    if dbf and len(name) > 10:
        name = CODE2[code] + row.short + key[1:]
    return name


def table_plan(result, layout=L_LONG, id_field=None, dbf=False):
    """(fields, row maker): the table's columns as [name, type, alias, length] lists, the feature's own two
    columns first, and a function that gives the rows of feature number i (each a list, None where there is
    no value). ``id_field`` is (name, type, length) of the column that copies the user's field, or None.
    ``dbf``: the short column names a dBASE table needs, in the wide layout."""
    rows, codes, values = result["rows"], result["codes"], result["values"]
    across = result["across_years"]
    fields = [["Feat_OID", "LONG", "Object ID of the feature", ""]]
    if id_field:
        fields.append([id_field[0], id_field[1], id_field[3] if len(id_field) > 3 else id_field[0], id_field[2] or ""])
    lead = len(fields)

    def tidy(x):
        return None if x is None or not np.isfinite(x) else round(float(x), 4)

    if layout == L_WIDE:
        names, cells = [], []
        for code in codes:
            for k, r in enumerate(rows):
                name = (CODE2[code] + r.short) if dbf else "{}_{}".format(code, r.token)
                names.append(name)
                fields.append([name, "DOUBLE", _alias(code, r.label, across), ""])
                cells.append((code, "mean", k))
                for key in (YEAR_KEYS if across else ()):
                    names.append(year_field(code, r, key, dbf))
                    fields.append([names[-1], "DOUBLE",
                                   _alias(code, "{}, {}".format(r.label, YEAR_WORDS[key])), ""])
                    cells.append((code, key, k))
        if len(set(n.lower() for n in names)) != len(names):
            raise PrismError("Two columns of the table would have the same name. Choose the table format with a row "
                             "for each feature and period.")

        def make(i):
            return [[tidy(values[code][key][i, k]) for code, key, k in cells]]
        return fields, make, lead

    if layout != L_LONG:
        raise PrismError("\"{}\" is not one of the layouts. They are: {}.".format(layout, "; ".join(LAYOUTS)))
    fields.append(["Period", "TEXT", "Period", 40])
    if across:
        fields += [["Period_No", "LONG", "Order of the period within the year", ""],
                   ["First_Year", "LONG", "First year averaged", ""],
                   ["Last_Year", "LONG", "Last year averaged", ""],
                   ["N_Years", "LONG", "Number of years averaged", ""]]
    else:
        fields += [["Start_Date", "DATE", "First day of the period", ""],
                   ["End_Date", "DATE", "Last day of the period", ""],
                   ["Year", "LONG", "Year the period is named for", ""],
                   ["N_Steps", "LONG", "Time steps summarized (the most among the variables)", ""],
                   ["N_Expected", "LONG", "Time steps the period has when none is missing", ""]]
        show_prov = any(r.provisional is not None for r in rows)
        if show_prov:
            fields.append(["N_Provis", "LONG", "Time steps PRISM had marked provisional", ""])
    want = result["want"]
    if "count" in want:
        fields.append(["N_Cells", "LONG", "Cells with data that stand for the feature", ""])
    stat_words = {"min": "lowest cell", "max": "highest cell", "sd": "standard deviation of the cells"}
    order = []
    for code in codes:
        fields.append([stat_field(code, "mean"), "DOUBLE", _alias(code, None, across), ""])
        order.append((code, "mean"))
        for key in ("min", "max", "sd"):
            if key in want:
                fields.append([stat_field(code, key), "DOUBLE", _alias(code, stat_words[key]), ""])
                order.append((code, key))
        for key in (YEAR_KEYS if across else ()):
            fields.append([stat_field(code, key), "DOUBLE", _alias(code, YEAR_WORDS[key]), ""])
            order.append((code, key))
        # the variable's own count, after its own columns: of time steps, or, with the average across the
        # years, of the years the feature has a value in
        own = "yn" if across else "n"
        fields.append([stat_field(code, own), "LONG", count_alias(code, across), ""])
        order.append((code, own))
    counts = result["counts"]
    steps_of = result.get("steps_of") or {}
    years_n = result.get("years_n") or {}

    def cell(i, k, code, key):
        if key == "n":
            mine = steps_of.get(code)
            return int(mine[k]) if mine is not None else 0
        if key == "yn":
            mine = years_n.get(code)
            return int(mine[i, k]) if mine is not None else 0
        return tidy(values[code][key][i, k])

    def make(i):
        out = []
        for k, r in enumerate(rows):
            if across:
                row = [r.label, r.order, r.first_year, r.last_year, r.years]
            else:
                row = [r.label, datetime.datetime(r.start.year, r.start.month, r.start.day),
                       datetime.datetime(r.end.year, r.end.month, r.end.day), r.year, r.steps, r.expected]
                if show_prov:
                    row.append(r.provisional)
            if "count" in want:
                c = counts[i, k]
                row.append(None if not np.isfinite(c) else int(c))
            row += [cell(i, k, code, key) for code, key in order]
            out.append(row)
        return out
    return fields, make, lead


def columns_needed(n_rows, n_codes, layout, has_id=True, across=False):
    """How many columns the wide layout needs (0 for the other layout, which never has too many). With an
    average across the years each variable and period has four: the average, the lowest year, the highest
    year and the standard deviation of the years."""
    if layout != L_WIDE:
        return 0
    return 1 + (1 if has_id else 0) + n_rows * n_codes * (1 + (len(YEAR_KEYS) if across else 0))


def too_wide(n_columns, dbf, across=False):
    """None when a table can hold ``n_columns`` columns, else why not."""
    most = DBF_FIELDS if dbf else GDB_FIELDS
    if n_columns <= most - 1:
        return None
    return ("With a row for each feature the table needs {} columns, {} for each variable and period, and a "
            "{} holds {}. {}".format(
                n0(n_columns), "four (the average, the lowest year, the highest year and the standard "
                "deviation of the years)" if across else "one",
                "dBASE table" if dbf else "geodatabase table", n0(most),
                "Write the table to a geodatabase, or choose a row for each feature and period."
                if dbf and n_columns <= GDB_FIELDS - 1 else "Choose a row for each feature and period."))


# ---------------------------------------------------------------------------
#  arcpy: the features, the table, the metadata
# ---------------------------------------------------------------------------
def _xy(parts_array):
    """The rings or paths of an arcpy geometry as (longitudes, latitudes) arrays. In a polygon a None among
    the points parts an outer ring from a hole: each becomes a ring of its own."""
    out = []
    for part in parts_array:
        xs, ys = [], []
        for pt in part:
            if pt is None:
                if len(xs) > 1:
                    out.append((np.array(xs), np.array(ys)))
                xs, ys = [], []
            else:
                xs.append(pt.X)
                ys.append(pt.Y)
        if len(xs) > 1:
            out.append((np.array(xs), np.array(ys)))
    return out


NO_CS_WORDS = ("The features have no coordinate system. Their coordinates are within the range of degrees of "
               "longitude and latitude, so they were taken as degrees on NAD 83. If they are not, the values of "
               "this table are those of other places: define the layer's coordinate system (the Define Projection "
               "tool) and run the tool again.")


def read_features(layer, id_field=None, lattice=None, cautions=None):
    """(features, kind, words): the layer's features (its selection and definition query are honored) as
    Feature objects in degrees on NAD 83, what they are ("point", "line" or "polygon"), and a sentence for
    the messages. True curves are replaced by straight pieces, and long straight sides of projected shapes
    are given vertices so that they stay in place when the shape is unprojected. ``cautions``: a list that
    is given the sentences a run should say as warnings."""
    import arcpy
    import clip_tools
    import wildlife_geom as _wg

    desc = arcpy.Describe(layer)
    shape = str(getattr(desc, "shapeType", "") or "")
    kind = {"Point": "point", "Multipoint": "point", "Polyline": "line", "Polygon": "polygon"}.get(shape)
    if kind is None:
        raise PrismError("The features must be points, polylines or polygons.")
    sr = getattr(desc, "spatialReference", None)
    known = sr is not None and getattr(sr, "name", "") not in ("", "Unknown")
    nad83 = arcpy.SpatialReference(4269)
    projected = known and getattr(sr, "type", "") == "Projected"
    if projected:
        per_meter = 1.0 / (getattr(sr, "metersPerUnit", 1.0) or 1.0)
        fine = (lattice.cell if lattice else 1.0 / 24.0) * 111320.0 / 20.0 * per_meter
        far = 10000.0 * per_meter
    else:
        fine = (lattice.cell if lattice else 1.0 / 24.0) / 20.0
        far = None
    # ``fine`` is a twentieth of a cell: wildlife_geom.densify_curves then follows a true curve to within a
    # four-hundredth of a cell. At half a cell a circle of 0.118 degrees came back with 37 vertices and lost
    # a cell whose center lay 0.006 of a cell inside the true circle (measured 30 November 2026).
    if id_field:
        # the name as the layer has it: a layer with a join names the field Table.Field, and a script may
        # give either that or the plain name
        import mahalanobis as _mh

        f = _mh.field_of(layer, id_field)
        if f is None:
            raise PrismError("The features have no field named {}.".format(id_field))
        id_field = f.name
    fields = ["OID@", "SHAPE@"] + ([id_field] if id_field else [])
    features, empty = [], 0
    with arcpy.da.SearchCursor(layer, fields) as cur:
        for rec in cur:
            oid, g = rec[0], rec[1]
            ident = rec[2] if id_field else None
            if g is None or g.pointCount == 0:
                empty += 1
                continue
            if kind != "point":
                try:
                    if getattr(g, "hasCurves", False):
                        g = _wg.densify_curves(g, fine)
                    elif far is not None and g.length > far:
                        g = _wg.densify_curves(g, far)
                except Exception:                                # noqa: BLE001
                    pass
            if known and sr.factoryCode != 4269:
                g = clip_tools.project_geometry(g, nad83)
                if g is None or g.pointCount == 0:
                    empty += 1
                    continue
            if kind == "point":
                if shape == "Point":
                    pt = g.firstPoint
                    parts = [(np.array([pt.X]), np.array([pt.Y]))]
                else:
                    parts = [(np.array([p.X for p in g]), np.array([p.Y for p in g]))]
            else:
                parts = _xy(g)
            if not parts:
                empty += 1
                continue
            features.append(Feature(oid, ident, kind, parts))
    if not known and features:
        x = np.concatenate([p[0] for f in features[:50] for p in f.parts])
        y = np.concatenate([p[1] for f in features[:50] for p in f.parts])
        if not (np.all(np.abs(x) <= 180) and np.all(np.abs(y) <= 90)):
            raise PrismError("The features have no coordinate system and their coordinates are not degrees of "
                             "longitude and latitude. Define their coordinate system first.")
        if cautions is not None:
            cautions.append(NO_CS_WORDS)         # (until 2026-12-25 nothing was said: independent review)
    if not features:
        raise PrismError("The layer has no features to summarize.")
    words = "{} {}{}".format(n0(len(features)), {"point": "point", "line": "polyline", "polygon": "polygon"}[kind],
                             "" if len(features) == 1 else "s")
    if empty:
        words += " ({} with no shape left out)".format(n0(empty))
    return features, kind, words


def dbf_text_length(length, values):
    """The length for a text column of a dBASE table that copies ``values``: wide enough for the BYTES of the
    longest of them, and 254 at most.

    A dBASE table (and a shapefile) holds text as UTF-8 and counts a column's length in bytes. ArcGIS tests a
    value by its characters, and then cuts it to the bytes without a word, also through the middle of a
    character. MEASURED in ArcGIS Pro 3.7 on 26 December 2026: a column of length 10 refused eleven plain
    letters ("Field length exceeded"), took six letters e-acute (12 bytes) and gave back five, and took five
    emoji and gave back one and a broken half. A column as long as the user's field is in characters
    therefore lost the end of an ID that holds accented letters, and nothing said so (tracker entry 92).
    Summarize PRISM Data, Summarize ERA5 Data and Summarize Weather Station Data size the copy of the user's
    field with this."""
    need = max([len(str(v).encode("utf-8", "surrogatepass")) for v in values if v is not None] or [1])
    return min(254, max(int(length or 1), need))


def id_value(ident):
    """A value of the features' naming field as it is copied into the table. A date-time loses any fraction of
    a second: a date field rounds a fraction to the nearest second, so 23:59:59.6 was written as the next
    day's 00:00:00 (tracker entry 110, as Movebank Animal Tracks). Anything else is returned as it is."""
    if isinstance(ident, datetime.datetime) and ident.microsecond:
        return ident.replace(microsecond=0)
    return ident


def dbf_text(text, length):
    """``text`` made to fit a dBASE text column of ``length`` bytes, never cut through a character."""
    if text is None:
        return None
    if text.isascii():
        return text[:length]
    if len(text.encode("utf-8", "surrogatepass")) <= length:
        return text
    return G.cut_utf8(text, length)


def _id_plan(layer, id_field, out_table, dbf):
    """(name, type, length, alias) of the column that copies the user's field. The field may be given as
    the layer has it or, for a layer with a join, by its plain name (mahalanobis.field_of); the column takes
    the field's own name, without the table that a join puts in front (gbifID, never Points_gbifID or, cut
    to the ten characters of a dBASE table, Points_gbi)."""
    import arcpy
    import mahalanobis as _mh

    every = list(arcpy.ListFields(layer))
    joined = any("." in x.name for x in every)
    f = _mh.field_of(layer, id_field, every)
    if f is None:
        raise PrismError("The features have no field named {}.".format(id_field))
    if f.type in ("Geometry", "Blob", "Raster"):
        raise PrismError("The field {} holds shapes or pictures, which cannot name a feature. Choose "
                         "another field.".format(f.name))
    if f.type in ("String", "GlobalID", "Guid"):
        ftype, flen = "TEXT", max(int(f.length or 50), 1)
    elif f.type in ("DateOnly", "TimeOnly", "TimestampOffset"):
        ftype, flen = "TEXT", 40          # written as text: a number would hide what it is
    elif f.type in ("Integer", "SmallInteger", "OID"):
        ftype, flen = "LONG", None
    elif f.type == "Date":
        ftype, flen = "DATE", None
    elif f.type == "BigInteger":
        ftype, flen = ("DOUBLE" if dbf else "BIGINTEGER"), None
    else:
        ftype, flen = "DOUBLE", None
    if dbf and ftype == "TEXT":
        flen = min(flen, 254)        # the most a dBASE table holds; longer values are cut to it
    plain = _mh.plain_field_name(f.name, joined)
    name = plain if f.type != "OID" else "Feat_ID"
    try:
        name = arcpy.ValidateFieldName(name, os.path.dirname(str(out_table)))
    except Exception:                                    # noqa: BLE001
        pass
    if dbf:
        name = name[:10]
    alias = f.aliasName or plain
    if alias.lower() == f.name.lower():
        alias = plain
    return [name, ftype, flen, alias, f.type]


def output_problem(out_table):
    """A sentence when the table cannot be written where it is asked for, else None. Asked before any grid
    is read (review of 1 December 2026: these surfaced as ArcGIS errors after the whole run).

    The DIALOG does not ask about a path that holds a model's variable (%scratchGDB%\\t: see
    mahalanobis.has_model_variable and the tool's updateMessages). The running tool always asks: by then the
    value is in, and a percent sign in the path is a folder's own."""
    import mahalanobis as _mh

    text = str(out_table or "").strip().strip("'\"")
    if not text:
        return None
    low = text.lower().replace("/", "\\")
    if _mh.is_memory_workspace(low):
        # the memory workspace: a name in it is all that is asked
        return None if "\\" in low.rstrip("\\") else "{} is the memory workspace. Give the table a name in it.".format(text)
    if _mh.is_gdb_workspace(low):
        return "{} is a geodatabase. Give the table a name in it.".format(text)
    low = low.rstrip("\\")
    text = text.rstrip("\\/")
    if low.endswith(".geodatabase") or ".geodatabase\\" in low:
        return ("{} is in a mobile geodatabase, which this tool does not write to. Write the table to a file "
                "geodatabase or to a folder.".format(text))
    if ".gpkg\\" in low:
        return None                  # a GeoPackage: ArcGIS says what it will
    parent = os.path.dirname(low)
    name = os.path.basename(text)
    if _mh.in_gdb_container(low):
        # a geodatabase kept under a folder that is itself named like one: ArcGIS makes the table and then
        # cannot add a field to it (ERROR 000852, third review)
        parts = low.split("\\")
        at = next(i for i, p in enumerate(parts) if p.endswith((".gdb", ".sde")))
        if any(".gdb" in p for p in parts[:at]):
            return ("ArcGIS cannot write a table to {}, which lies under a folder whose name has .gdb in it. "
                    "Choose a geodatabase somewhere else.".format(text))
        if not _mh.is_gdb_workspace(parent):
            return ("{} is inside a feature dataset, where a table cannot be written. Give the table a place in "
                    "the geodatabase itself.".format(text))
        if ".sde\\" in low:
            return None              # an enterprise geodatabase names its tables with their owner
        if name.lower().endswith(".csv"):
            # name.csv in a geodatabase: the sentence every tool that writes a table gives (comma-separated
            # text goes in a folder), not "name_csv would do"
            why = _mh.container_table_name_problem(text)
            if why:
                return why
        return _name_problem(name, os.path.dirname(text))
    ext = os.path.splitext(low)[1]
    if ext not in ("",) + _mh.FOLDER_TABLE_ENDINGS:
        # .csv is written (Jeff, 2 December 2026); .txt and the rest are refused, in the words every tool
        # that writes a table uses
        return ("A table in a folder is written as a dBASE table (.dbf) or as comma-separated text (.csv). "
                "Give {} one of those endings, or write the table to a geodatabase.".format(name))
    if ".gdb" in parent:
        # ArcGIS itself cannot make a table in a folder that is named like a geodatabase (ERROR 161025)
        return ("ArcGIS cannot write a table to {}, a folder whose name has .gdb in it. Choose another "
                "folder.".format(os.path.dirname(text)))
    why = _mh.shapefile_beside_table(text)
    if why:
        return why
    return _name_problem(name[:-4] if name.lower().endswith(_mh.FOLDER_TABLE_ENDINGS) else name,
                         os.path.dirname(text))


def _name_problem(name, workspace):
    """A sentence when ArcGIS's own check of a name would change this one for a table of this workspace,
    else None. A space in a dBASE table's name is one such: ArcGIS writes and reads "my table.dbf", and the
    third review of 1 December 2026 let it through for that reason, but a query on a layer joined to such a
    table fails when it writes the joined column's name bare (ERROR 000358, measured 2 December 2026). Jeff's
    decision of that day: a table's name with a space is refused in a folder as in a geodatabase, with the
    name that would do. A space in the folder's name is no fault."""
    try:
        import arcpy

        good = arcpy.ValidateTableName(name, workspace)
    except Exception:                                            # noqa: BLE001
        return None
    if not good or good.lower() == name.lower():
        return None
    return "{} is not a name a table can have there. {} would do.".format(name, good)


def write_table(result, features, out_table, layout=L_LONG, layer=None, id_field=None, messages=None,
                cancelled=None):
    """Creates the table and writes its rows. Returns (path, rows written, True when the table is a dBASE
    file). A value that could not be worked out is NULL in a geodatabase and -999 in a dBASE table, which
    cannot hold NULL. A .csv in a folder is made as a geodatabase table is, in the memory workspace, and
    written as comma-separated text when its rows are in: such a value is an empty cell there."""
    import arcpy
    import mahalanobis as _mh

    target = _mh.TableTarget(str(out_table))
    out_table, dbf = target.build, target.is_dbf
    idp = _id_plan(layer, id_field, out_table, dbf) if (id_field and layer is not None) else None
    fields, make, lead = table_plan(result, layout, idp, dbf)
    why = too_wide(len(fields), dbf, result["across_years"])
    if why:
        raise PrismError(why)
    planned = [f[0] for f in fields]
    # The tool's own columns keep their names, and the copy of the user's field gives way to them: a field
    # named Year becomes Year_1 (Jeff, 1 December 2026; it was the other way round, and a chart then split
    # on the tool's column).
    mine = 1 if idp else None
    taken = set()
    for i in [j for j in range(len(fields)) if j != mine] + ([mine] if idp else []):
        f = fields[i]
        base, k = f[0], 0
        while f[0].lower() in taken or f[0].lower() in ("objectid", "oid", "fid"):
            k += 1
            f[0] = "{}_{}".format(base[:8] if dbf else base, k)
        taken.add(f[0].lower())
    # the names the tool's columns were given, for the charts
    result["column_names"] = {p: f[0] for j, (p, f) in enumerate(zip(planned, fields)) if j != mine}
    result["id_column"] = fields[1][0] if idp else None
    result["id_alias"] = (fields[1][2] or None) if idp else None
    result["id_renamed"] = (planned[1], fields[1][0]) if idp and planned[1] != fields[1][0] else None
    as_text = bool(idp) and idp[1] == "TEXT"
    cut = None
    if as_text and dbf and idp[2]:
        # a dBASE column is sized for the BYTES of the values it copies (dbf_text_length)
        cut = fields[1][3] = dbf_text_length(idp[2], [f.ident for f in features])
    def long_number(v):
        return isinstance(v, int) and not isinstance(v, bool) and abs(v) > 2147483647

    exact = []                           # whole numbers too long for a plain number column of a dBASE table
    if any(f.oid is not None and long_number(int(f.oid)) for f in features):
        fields[0][1] = "DOUBLE"            # object IDs beyond the whole numbers a LONG column holds
        exact.append(0)
    if idp and idp[1] == "LONG" and any(long_number(f.ident) for f in features):
        # the object ID chosen as the naming field: its copy is as long as Feat_OID (third review: this
        # column was still LONG, and the first long ID stopped the run after every grid had been read)
        fields[1][1] = "DOUBLE"
        exact.append(1)
    elif idp and len(idp) > 4 and idp[4] == "BigInteger" and dbf:
        exact.append(1)
    ws, name = os.path.split(out_table)
    if arcpy.Exists(out_table):
        arcpy.management.Delete(out_table)
    arcpy.management.CreateTable(ws, name)
    try:
        ahead = 0
        if dbf and exact:
            # A plain number column of a dBASE table keeps 12 digits, so a longer whole number came back
            # rounded (123456789012345 as 123456789012000). With 18 digits and no decimals it keeps all
            # that a number can hold. These are the first columns of the table, so they are added first.
            ahead = max(exact) + 1
            for j in range(ahead):
                f = fields[j]
                if j in exact:
                    arcpy.management.AddField(out_table, f[0], "DOUBLE", 18, 0, field_alias=f[2] or "")
                else:
                    arcpy.management.AddFields(out_table, [[f[0], f[1], f[2], f[3] if f[3] else "", "", ""]])
        arcpy.management.AddFields(
            out_table, [[f[0], f[1], f[2], f[3] if f[3] else "", "", ""] for f in fields[ahead:]])
        if dbf:
            try:
                arcpy.management.DeleteField(out_table, ["Field1"])
            except Exception:                                    # noqa: BLE001
                pass
        types = [f[1] for f in fields]
        written = 0
        with arcpy.da.InsertCursor(out_table, [f[0] for f in fields]) as cur:
            for i, feat in enumerate(features):
                if cancelled is not None and i % 200 == 0 and cancelled():
                    raise Cancelled()
                ident = id_value(feat.ident)
                if as_text and ident is not None and not isinstance(ident, str):
                    ident = str(ident)
                if cut and ident is not None:
                    ident = dbf_text(ident, cut)
                head = [feat.oid] + ([ident] if idp else [])
                for body in make(i):
                    row = head + body
                    if dbf:
                        row = _mh.shp_safe_attrs(row, types)
                    cur.insertRow(row)
                    written += 1
    except Exception:
        try:
            arcpy.management.Delete(out_table)
        except Exception:                                        # noqa: BLE001
            pass
        raise
    # the table is made to be joined or related to the features: an index on the column of their object IDs
    # and on the copy of the field that names them (Jeff, 9 December 2026)
    id_columns = [fields[0][0]] + ([fields[1][0]] if idp else [])
    result["indexed"] = _mh.index_columns(out_table, id_columns)
    # a dBASE table cannot index a text column wider than 80 characters: the copy of the user's field keeps its
    # values whole, has no index, and the run says so (Jeff, 10 December 2026)
    result["not_indexed"] = _mh.no_index_sentence(out_table, id_columns, result["indexed"])
    return target.finish(messages), written, dbf


def how_words(result, kind):
    """Plain sentences on how the numbers were made: for the messages and the metadata."""
    out = []
    if kind == "point":
        out.append("Each point has the value of the cell it lies in." if not result["bilinear"] else
                   "Each point's value is interpolated from the four cells whose centers surround it, each "
                   "weighted by how near its center is (bilinear interpolation); a cell with no data is left "
                   "out and the others count for more.")
    elif kind == "line":
        out.append("Each polyline is summarized by every cell it crosses, each weighted by the length of polyline "
                   "inside it.")
    else:
        out.append("Each polygon is summarized by the cells whose centers lie inside it, each weighted by its "
                   "true area (the cells are squares of latitude and longitude, so they narrow northward). A "
                   "polygon that holds no cell center is summarized by the cells its boundary crosses.")
    step = {C.STEP_DAILY: "days", C.STEP_MONTHLY: "months", C.STEP_ANNUAL: "years"}[result["time_step"]]
    if result["summary"] != S_EACH or result["across_years"]:
        out.append("Within a period, precipitation is the total of its {0} and every other variable is the "
                   "average of its {0}{1}. The {0} are combined cell by cell before the cells of a feature "
                   "are.".format(step, ", each month counting for as many days as it has"
                                 if result["time_step"] == C.STEP_MONTHLY else ""))
    if result["across_years"]:
        out.append("Each average is that of the same period across the years, worked out cell by cell. The "
                   "columns whose names end in ylo, yhi and ysd are the feature's lowest value among those "
                   "years, its highest, and the standard deviation of its yearly values (the sample standard "
                   "deviation, with one less than the number of years as the divisor; none for a single "
                   "year).")
    return out


# ---------------------------------------------------------------------------
#  charts of the table (Jeff, 1 December 2026: "an option to open the table in the graph view")
# ---------------------------------------------------------------------------
# ArcGIS Pro draws line and bar charts of a table, and a tool can hand its output a list of them
# (arcpy.Parameter.charts, which is documented). OPENING a chart when the tool is done is not documented:
# it is done the way Esri's own script tools do it (SSDirectionalTrend.py and
# SSEvaluateAggregationBinSizes.py in ArcGIS Pro's ArcToolBox\Scripts folder, read on 1 December 2026 in
# Pro 3.8.1): in the tool's postExecute, which runs after the table is in the map, with the private
# function arcpy.charts._openChartView(table, chart name). LOOK AGAIN AFTER A PRO UPGRADE: the suite checks
# that the function is still there; what it does on screen only a look in ArcGIS Pro can tell.
CHART_SERIES = 10                    # the most lines (or bars side by side) a chart is given for features
# Why the layout with a row for each feature has no charts (Jeff, 1 December 2026: the option stays
# unavailable for it, which in ArcGIS Pro's pane means it does not appear, and the help says why). Said to
# a script that asks for charts of that layout all the same.
NO_CHART_WIDE = ("Charts are made of the table format with a row for each feature and period. A chart is drawn "
                 "along one column of dates or of period names, and the table format with a row for each feature "
                 "gives each period a column of its own.")


def chart_specs(result, layout=L_LONG, id_column=None, features=None, names=None, id_alias=None, dbf=False):
    """(what charts to make of the table, why none), without arcpy: a list of dicts, one chart for each
    variable, or an empty list and a sentence.

    A table of periods with dates makes LINE charts along the first day of each period. A table of averages
    across the years makes BAR charts of the periods in the order of the calendar. While the features (or
    the different values of the field that names them) are few, each has its own line or its own bar;
    beyond ``CHART_SERIES`` the chart shows their mean, and bars then come in threes: the lowest year, the
    average and the highest year. ``names`` maps a column's planned name to the name it was given in the
    table, where the two differ; ``id_alias`` is the alias of the field that names the features, for the
    legend's title."""
    names = names or {}

    def col(name):
        return names.get(name, name)

    if layout != L_LONG:
        return [], NO_CHART_WIDE
    rows, codes, across = result["rows"], result["codes"], result["across_years"]
    summary, step = result["summary"], result["time_step"]
    features = list(features or [])
    n = len(features)
    if not rows or not n:
        return [], "The table has no rows to chart."
    if not across and len(rows) < 2:
        return [], "The table holds one period for each feature, so there is nothing to chart over time."
    if dbf and any(not np.all(np.isfinite(result["values"][c][k]))
                   for c in codes for k in (("mean", "ylo", "yhi") if across else ("mean",))):
        # a chart cannot leave values out, and would draw -999 as data (review of 1 December 2026)
        return [], ("The table is a dBASE table and holds missing values, which a dBASE table keeps as -999 and "
                    "a chart would draw as data. Write the table to a geodatabase to have charts.")
    unit = {S_MONTH: "month", S_SEASON: "season", S_YEAR: "calendar year", S_WATER: "water year",
            S_YEAR_FROM: "year", S_OWN: "season", S_ALL: "span"}.get(summary) or {
                C.STEP_DAILY: "day", C.STEP_MONTHLY: "month", C.STEP_ANNUAL: "year"}[step]
    interval = {"day": ("DAYS", 1), "month": ("MONTHS", 1)}.get(unit) or (
        ("MONTHS", 3) if summary == S_SEASON else ("YEARS", 1))
    split, how = None, ""
    if n > 1:
        kinds = len(set(str(f.ident) for f in features)) if id_column else n
        if 1 < kinds <= CHART_SERIES:
            split = id_column if id_column else col("Feat_OID")     # id_column is the name as given
            if kinds < n:
                how = " (mean of the features of each {})".format(split)
        else:
            how = " (mean of {} features)".format(n0(n))
    legend = None if split is None else (id_alias or split) if id_column else "Object ID"
    specs = []
    for code in codes:
        v = C.BY_CODE[code]
        name = v.long_name[:1].upper() + v.long_name[1:]
        mean = col(stat_field(code, "mean"))
        if across:
            first = min(r.first_year for r in rows)
            last = max(r.last_year for r in rows)
            years = "{}".format(first) if first == last else "{} to {}".format(first, last)
            y = [mean] if split else [col(stat_field(code, "ylo")), mean, col(stat_field(code, "yhi"))]
            specs.append({"kind": "bar", "code": code, "x": col("Period"), "y": y, "split": split, "legend": legend,
                          "aggregation": "MEAN", "sort": [r.label for r in rows],
                          "title": "{}: average {}, {}{}".format(name, unit, years, how),
                          "x_title": unit[:1].upper() + unit[1:], "y_title": _alias(code)})
        else:
            specs.append({"kind": "line", "code": code, "x": col("Start_Date"), "y": [mean], "split": split,
                          "legend": legend,
                          "aggregation": "MEAN", "interval": interval,
                          "title": "{} by {}{}".format(name, unit, how),
                          # the unit alone: "Month", not "First day of the month" (Jeff, 1 December 2026)
                          "x_title": unit[:1].upper() + unit[1:], "y_title": _alias(code)})
    return specs, None


def build_charts(specs, data_source=None):
    """ArcGIS Pro's chart objects for ``chart_specs``. For a tool's output parameter they are left without a
    data source of their own, as Esri's tools leave theirs; with ``data_source`` (a table's path) a chart
    can be exported to a picture outside ArcGIS Pro, which is how the suite looks at them."""
    import arcpy

    out = []
    for s in specs:
        y = s["y"] if len(s["y"]) > 1 else s["y"][0]
        if s["kind"] == "line":
            chart = arcpy.charts.Line(
                x=s["x"], y=y, aggregation=s["aggregation"], timeIntervalUnits=s["interval"][0],
                timeIntervalSize=s["interval"][1], trimIncompleteTimeInterval=False, nullPolicy="null",
                title=s["title"], xTitle=s["x_title"],
                yTitle=s["y_title"])
        else:
            chart = arcpy.charts.Bar(x=s["x"], y=y, aggregation=s["aggregation"], title=s["title"],
                                     xTitle=s["x_title"], yTitle=s["y_title"])
            try:
                chart.xAxis.sort = list(s["sort"])               # January to December, not the alphabet
            except Exception:                                    # noqa: BLE001
                pass
        if s.get("split"):
            chart.splitCategory = s["split"]
            try:
                chart.legend.title = s.get("legend") or s["split"]   # or the lines are named 1, 2, 3 and no more
            except Exception:                                    # noqa: BLE001
                pass
        chart.dataSource = data_source if data_source is not None else ""
        out.append(chart)
    return out


def _table_key(path):
    key = os.path.normcase(os.path.normpath(str(path or "").strip().strip("'\"")))
    return key[:-4] if key.endswith(".dbf") else key


def find_table(tables, path):
    """The table of a map that shows the dataset at ``path``, or None (a dBASE table with or without its
    .dbf)."""
    want = _table_key(path)
    if not want or want == ".":
        return None
    for table in tables:
        try:
            if _table_key(table.dataSource) == want:
                return table
        except Exception:                                        # noqa: BLE001
            continue
    return None


def open_charts_of(table, opener):
    """Opens every chart of a map's table, in the order they are listed under it, with
    ``opener(table, chart name)``, and returns the names of those that opened. A chart that will not open
    does not stop the others (Jeff, 1 December 2026: the first run opened the chart of the first variable
    only, by design then; he wanted them all)."""
    opened = []
    for chart in getattr(table.getDefinition("V3"), "charts", None) or []:
        name = getattr(chart, "name", None)
        if not name:
            continue
        try:
            opener(table, name)
        except Exception:                                        # noqa: BLE001
            continue
        opened.append(name)
    return opened


def open_charts(table_path):
    """In ArcGIS Pro, after a run has put its table in the map: opens every chart of that table, and returns
    their names (an empty list when there is no such table or chart). Raises outside ArcGIS Pro."""
    import arcpy

    amap = arcpy.mp.ArcGISProject("CURRENT").activeMap
    if amap is None:
        return []
    table = find_table(amap.listTables(), table_path)
    if table is None:
        return []
    return open_charts_of(table, arcpy.charts._openChartView)


def add_table_to(amap, table_path):
    """Puts the table at ``table_path`` in the map ``amap`` unless the map already shows it, and returns True
    when it was added. The check is what keeps a table from being listed twice: after a second run that
    writes over it, and if ArcGIS Pro one day adds every output table of a run itself (its pane adds the
    first only: Jeff's run of 23 December 2026 wrote the table of an accuracy test and never showed it)."""
    if amap is None or not str(table_path or "").strip():
        return False
    if find_table(amap.listTables(), table_path) is not None:
        return False
    amap.addDataFromPath(table_path)
    return True


def show_table(table_path):
    """In ArcGIS Pro, after a run has put its outputs in the map (a tool's postExecute): adds the table at
    ``table_path`` to the active map, when the table exists and the map does not show it already. A dBASE
    table may be named without its .dbf. Returns True when it was added. Raises outside ArcGIS Pro."""
    import arcpy

    path = str(table_path or "").strip()
    if not path:
        return False
    if not arcpy.Exists(path):
        if os.path.splitext(path)[1] or not arcpy.Exists(path + ".dbf"):
            return False
        path += ".dbf"
    return add_table_to(arcpy.mp.ArcGISProject("CURRENT").activeMap, path)


def stamp_metadata(table, result, source, kind, layer_words, settings, messages=None):
    """Title, tags, summary (how this table was made), description (what its numbers are), credits and use
    limitations. Never raises: metadata is a courtesy, not the result."""
    try:
        import arcpy

        rows = result["rows"]
        codes = result["codes"]
        para = lambda head, text: "<p><b>{}</b> {}</p>".format(G.html_text(head), G.html_text(text))    # noqa: E731
        items = []
        for code in codes:
            v = C.BY_CODE[code]
            items.append("<b>{}</b>: {}, in {}.".format(
                G.html_text(stat_field(code, "mean") if settings["layout"] == L_LONG else code),
                G.html_text(v.long_name), G.html_text(v.units)))
        span = ""
        if rows:
            span = "{} to {}".format(rows[0].label, rows[-1].label) if len(rows) > 1 else rows[0].label
        summary = "PRISM climate data for {} ({}): {}, summarized by \"{}\"{}; {} {}. From {}. Written{} by the " \
                  "{} tool of Wildlife and Forestry Tools for ArcGIS Pro.".format(
                      layer_words, settings.get("layer_name") or "features", ", ".join(codes),
                      result["summary"], ", then averaged across the years" if result["across_years"] else "",
                      n0(len(rows)), "period" if len(rows) == 1 else "periods" + (" ({})".format(span) if span else ""),
                      source.words(), " on " + datetime.date.today().isoformat(), TOOL)
        description = (
            "<p>" + G.html_text(
                "A table of the climate data of the PRISM Group, Oregon State University, for the features of a "
                "layer, made by the {} tool of Wildlife and Forestry Tools.".format(TOOL)) + "</p>"
            + para("How the numbers were made.", " ".join(how_words(result, kind)))
            + "<p><b>The variables.</b></p>" + G.html_list(items)
            + para("The rows.", "Feat_OID is the object ID of the feature in the layer the table was made "
                   "from." + (" Period names the period, and Start_Date and End_Date are its first and last "
                              "days. N_Steps is how many time steps were summarized (the most among the "
                              "variables) and N_Expected how many the period has when none is missing. "
                              "Each variable has its own count as well, in the column named for it with _n "
                              "at the end (ppt_n): the time steps summarized for that variable, 0 where it "
                              "has none in the period."
                              if settings["layout"] == L_LONG
                              and not result["across_years"] else
                              " Period names the period of the year, and First_Year, Last_Year and N_Years "
                              "say which years were averaged, of all the variables together. Each variable "
                              "has its own count as well, in the column named for it with _yn at the end "
                              "(ppt_yn): in how many of those years the feature has a value of that "
                              "variable for the period, 0 where it has none. They are the years that the "
                              "variable's lowest year, highest year and standard deviation of the years "
                              "are of."
                              if settings["layout"] == L_LONG else "")
                   + (" " + SEASON_WORDS + ("" if result["across_years"] else " " + SEASON_YEAR)
                      if result["summary"] == S_SEASON else ""))
            + para("Values that could not be worked out.", "A feature outside the PRISM data, or on cells with "
                   "no data, has no value: NULL in a geodatabase table, an empty cell in comma-separated text "
                   "(.csv), -999 in a dBASE table.")
            + "<p>" + G.html_text(C.CAUTION) + "</p>"
            + para("How to cite.", "PRISM asks that any description of the use of its data state its name, its "
                   "web address and the date of access. " + (source.citation or
                                                             "PRISM Group, Oregon State University, " + C.SITE))
            + "<p><b>Links to the source:</b></p>" + G.html_list([
                "PRISM: " + G.html_link(C.SITE), "PRISM's terms of use: " + G.html_link(C.TERMS)]))
        md = arcpy.metadata.Metadata(table)
        md.title = os.path.basename(str(table))
        md.tags = "PRISM, climate, precipitation, temperature, summary, Wildlife and Forestry Tools"
        md.summary = summary
        md.description = description
        md.credits = source.citation or "PRISM Group, Oregon State University, " + C.SITE
        md.accessConstraints = "<p>" + G.html_text(C.TERMS_WORDS) + G.html_link(C.TERMS) + "</p>"
        md.save()
    except Exception as e:                                       # noqa: BLE001
        if messages is not None:
            try:
                messages.addWarningMessage("Could not write the table's metadata: {}".format(e))
            except Exception:                                    # noqa: BLE001
                pass


def run(in_features, prism_data, out_table, **kwargs):
    """See ``_run``. Returns its dict."""
    import arcpy

    try:
        auto = arcpy.env.autoCancelling
    except Exception:                                            # noqa: BLE001
        auto = None
    try:
        if auto is not None:
            arcpy.env.autoCancelling = False
        return _run(in_features, prism_data, out_table, **kwargs)
    finally:
        if auto is not None:
            try:
                arcpy.env.autoCancelling = auto
            except Exception:                                    # noqa: BLE001
                pass


def damaged_stop_words(needed, time_step, most=8):
    """The error for zip files that cannot be opened and whose grids the run asks for: ``needed`` is
    Catalog.damaged_needed's list."""
    def when(day):
        if time_step == C.STEP_DAILY:
            return day.isoformat()
        return "{:04d}-{:02d}".format(day.year, day.month) if time_step == C.STEP_MONTHLY else str(day.year)

    one = len(needed) == 1
    return ("{} zip file(s) of PRISM grids that this run asks for could NOT BE OPENED, and the PRISM data hold "
            "no other copy of {}: {}{}. A zip file that was cut short while it was downloaded or copied is like "
            "this. The summary would lack {}, so the run was stopped and no table was written. Delete the "
            "damaged file{} and run PRISM Climate Data again, which downloads {} anew, or move {} out of the "
            "folder to summarize without {}. Then run this tool again.".format(
                n0(len(needed)), "its grid" if one else "their grids",
                "; ".join("{} ({}, {})".format(p, code, when(day)) for p, code, day in needed[:most]),
                " ..." if len(needed) > most else "",
                "that grid" if one else "those grids", "" if one else "s",
                "it" if one else "them", "it" if one else "them", "it" if one else "them"))


def _run(in_features, prism_data, out_table, id_field=None, variables=None, date_from=None, date_to=None,
         summary=S_EACH, first_month=None, last_month=None, across_years=False, layout=L_LONG,
         point_method=PT_CELL, statistics=None, keep_incomplete=False, time_step=None, resolution=None,
         messages=None, layer_name=None):
    import arcpy
    import mahalanobis as _mh

    def say(text):
        if messages is not None:
            messages.addMessage(text)

    def warn(text):
        if messages is not None:
            messages.addWarningMessage(text)

    def step(percent, text):
        try:
            arcpy.SetProgressor("step", text, 0, 100, 1)
            arcpy.SetProgressorPosition(int(max(0, min(100, percent))))
        except Exception:                                        # noqa: BLE001
            pass

    def cancelled():
        try:
            return bool(arcpy.env.isCancelled)
        except Exception:                                        # noqa: BLE001
            return False

    if layout not in LAYOUTS:
        raise PrismError("\"{}\" is not one of the layouts. They are: {}.".format(layout, "; ".join(LAYOUTS)))
    why = output_problem(out_table)
    if why:
        raise PrismError(why)
    out_table = str(out_table).strip().strip("'\"").rstrip("\\/")
    paths = clean_paths(prism_data)
    step(0, "Looking at the PRISM data")
    # a run looks at the folders afresh: a scan kept from a moment ago may lack a grid added since
    source = open_source(paths, time_step, resolution, max_age=0)
    try:
        say("PRISM data: {}.".format(source.words()))
        if source.kind == "netcdf":
            # only the variables of this run are looked at and spoken of (third review: a run of ppt alone
            # told of tmean, and paid for looking)
            asked = [v.code for v in C.variables_from(variables)] if variables else list(source.codes)
            for code in [c for c in source.codes if c in asked]:
                n_empty = source.empty_tail(code)
                if n_empty:
                    say("The file's last {} date(s) hold no values for {}: PRISM had not issued them when the "
                        "file was made. They are taken as missing for {}.".format(n0(n_empty), code, code))
                elif source.no_values_at_all(code):
                    warn("{}: the file holds no value of it at any date, so its columns are empty.".format(code))
        if source.kind == "catalog":
            cat = source.catalog
            two_sets = cat.mixed_across(source.time_step, source.resolution,
                                        [v.code for v in C.variables_from(variables)] if variables else None)
            if two_sets:
                warn(two_sets)
            if cat.repeats:
                # (the last sentence since 26 December 2026: two copies that are alike in those three ways,
                # in two subfolders, were chosen between with nothing said of how; tracker entry 126)
                say("{} grid(s) were found more than once. A file under PRISM's newer names was used before one "
                    "under the older names, a stable grid before a provisional one, and a loose file before "
                    "one in a zip file. Of two copies alike in those ways, the one found first was used: the "
                    "tool does not compare what they hold.".format(n0(cat.repeats)))
            if cat.strange:
                say("{} raster(s), or file(s) whose names begin with prism, do not carry a name PRISM gives "
                    "the grids this tool reads, and were left alone.".format(n0(cat.strange)))
            if cat.unreadable:
                # A zip file that cannot be opened and whose grid this run asks for STOPS the run, before
                # anything is read or written (Jeff, 25 December 2026: the data cannot be summarized, so the
                # run should not go on as if they were not there). One that the run would not have read, or
                # whose grid is there in another file, only brings a warning.
                asked = [v.code for v in C.variables_from(variables)] if variables else None
                needed = cat.damaged_needed(source.time_step, source.resolution, asked, date_from, date_to)
                if needed:
                    raise PrismError(damaged_stop_words(needed, source.time_step))
                warn("{} zip file(s) could NOT BE OPENED and were left out: {}{}. A zip file that was cut "
                     "short while it was downloaded or copied is like this. This run does not ask for their "
                     "grids, or it has them from another file that can be read, so the summary lacks nothing "
                     "by them. Delete them, or download them again (PRISM Climate Data does so when the "
                     "damaged file is deleted from its folder), so that a later run does not stop at "
                     "them.".format(
                         n0(len(cat.unreadable)), "; ".join(cat.unreadable[:6]),
                         " ..." if len(cat.unreadable) > 6 else ""))
        step(0, "Reading the features")
        cautions = []
        features, kind, words = read_features(in_features, id_field, source.lattice, cautions)
        say("Features: {}{}.".format(words, " of " + layer_name if layer_name else ""))
        for note in cautions:
            warn(note)
        if kind != "point" and point_method == PT_BILINEAR:
            point_method = PT_CELL
        stats = list(statistics or [])
        if stats and (kind == "point" or layout == L_WIDE):
            warn("The statistics of a feature's cells are for polylines and polygons, in the table format with a "
                 "row for each feature and period. They were left out.")
            stats = []
        dbf = _mh.is_dbf_table(str(out_table))
        if id_field:
            _id_plan(in_features, id_field, out_table, dbf)      # a field that cannot name a feature: said now
        rows_each, grids, seconds, _left = estimate(
            source, len(features), variables, date_from, date_to, summary, first_month, last_month, across_years,
            keep_incomplete)
        if layout == L_WIDE:
            n_codes = len([v for v in (C.variables_from(variables) if variables else source.codes)])
            why = too_wide(columns_needed(rows_each, n_codes, layout, bool(id_field), across_years), dbf,
                           across_years)
            if why:
                raise PrismError(why)
        if seconds > 90:
            say("{} grids to read, which will take about {}.".format(n0(grids), G.span(seconds)))
        result = summarize(source, features, variables, date_from, date_to, summary, first_month, last_month,
                           across_years, point_method, stats, keep_incomplete, say, warn, step, cancelled)
        for code in result["codes"]:
            gone = result["left_out"].get(code) or []
            if gone:
                warn("{}: {} period(s) lack some of their time steps and were left out: {}{}. Check \"Keep "
                     "periods that lack some of their time steps\" to have them.".format(
                         code, n0(len(gone)), ", ".join(gone[:6]), " ..." if len(gone) > 6 else ""))
        for code in result["codes"]:
            short = result["partial"].get(code) or []
            if short and summary == S_ALL:
                label, have, should = short[0]
                warn("{}: the span {} lacks {} of its {} time steps. Its row is made of the {} that are "
                     "there.".format(code, label, n0(should - have), n0(should), n0(have)))
            elif short and across_years:
                warn("{}: {} period(s) that lack some of their time steps went into the averages across the "
                     "years: {}{}.".format(code, n0(len(short)), ", ".join(s[0] for s in short[:6]),
                                           " ..." if len(short) > 6 else ""))
            elif short:
                warn("{}: {} period(s) lack some of their time steps and were kept, summarized from the time "
                     "steps they have: {}{}.".format(code, n0(len(short)), ", ".join(s[0] for s in short[:6]),
                                                    " ..." if len(short) > 6 else ""))
            few = result["years_of"].get(code)
            if few:
                # said of what the variable has, not against the others: two variables with two years each,
                # not the same two, were both told they had "fewer than the other variables" (third review)
                text = ("{}: its averages across the years are of {} year(s), {} to {}, which are not all the "
                        "years that the variables have together.".format(
                            code, n0(few[0]) if few[0] == few[1] else "{} to {}".format(n0(few[0]), n0(few[1])),
                            few[2], few[3]))
                if few[4]:
                    text += " It has no value for {} of the {} periods.".format(n0(few[4]), n0(len(result["rows"])))
                if layout == L_LONG:
                    text += (" The table's count of years and its first and last year are of all the variables "
                             "together.")
                warn(text)
        for code in result.get("no_steps") or []:
            warn("{}: the PRISM data hold no time step of it in the dates asked for, so its columns are "
                 "empty.".format(code))
        gone = result.get("absent") or []
        if gone:
            warn("{} period(s) between the first and the last one summarized have no time step in the PRISM "
                 "data, for any of the variables: {}{}. {}".format(
                     n0(len(gone)), ", ".join(gone[:6]), " ..." if len(gone) > 6 else "",
                     "The averages across the years are made without them." if across_years else
                     "They are not in the table."))
        for code in result["codes"]:
            gone = (result.get("lacking") or {}).get(code) or []
            if gone:
                warn("{}: the PRISM data hold no time step of it for {} of the table's period(s): {}{}. Its "
                     "values there are empty.".format(code, n0(len(gone)), ", ".join(gone[:6]),
                                                      " ..." if len(gone) > 6 else ""))
        outside = int(np.sum(result["no_values"]))
        if outside:
            warn("{} feature(s) have no values: they lie outside the PRISM data, or on cells that hold no "
                 "data.".format(n0(outside)))
        partly = [features[i].oid for i in np.nonzero(result["some_empty"])[0]] if "some_empty" in result else []
        if partly:
            warn("{} feature(s) have a value in some periods and none in others ({} empty value(s) in all): "
                 "object ID(s) {}{}. In those periods the PRISM grids do not cover the feature, or hold no data "
                 "at its cells.".format(n0(len(partly)), n0(result.get("empty_values") or 0),
                                        ", ".join(str(i) for i in partly[:8]), " ..." if len(partly) > 8 else ""))
        for line in (edge_words(result, features), beyond_words(result, features)):
            if line:
                warn(line)
        touched = int(np.sum(result["touched"] & ~result["no_values"]))
        if touched:
            say("{} polygon(s) hold no cell center and were summarized by the cells their boundaries cross."
                .format(n0(touched)))
        settings = {"layout": layout, "layer_name": layer_name}
        table, written, dbf = write_table(result, features, out_table, layout, in_features, id_field, messages,
                                          cancelled)
        if result.get("id_renamed"):
            say("The field {} is named {} in the table, because the table has a column of its own named "
                "{}.".format(result["id_renamed"][0], result["id_renamed"][1], result["id_renamed"][0]))
        for line in how_words(result, kind):
            say(line)
        say("Wrote {}: {} row(s), {} for each of {} feature(s), from {} PRISM grid(s) in {}.".format(
            table, n0(written), n0(len(result["rows"])) if layout == L_LONG else "one", n0(len(features)),
            n0(result["grids"]), G.span(result["seconds"])))
        if _mh.index_sentence(result.get("indexed")):
            say(_mh.index_sentence(result.get("indexed")))
        if result.get("not_indexed"):
            say(result["not_indexed"])
        if dbf:
            say("A dBASE table cannot hold NULL, so a value that could not be worked out is -999.")
        say("When the data are used, PRISM asks that they be cited with its name, its web address and the date "
            "of access. PRISM also advises care with change over long periods: the table's metadata has its "
            "words.")
        stamp_metadata(table, result, source, kind, words, settings, messages)
        result["charts"], result["no_charts"] = chart_specs(
            result, layout, result.get("id_column"), features, result.get("column_names"),
            result.get("id_alias"), dbf)
        result["table"] = table
        result["written"] = written
        result["features"] = len(features)
        return result
    finally:
        source.close()
