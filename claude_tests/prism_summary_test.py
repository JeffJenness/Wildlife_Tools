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

"""Summarize PRISM Data for Features (prism_summary.py). Nothing here touches PRISM or anyone's data: the
grids are made up, with values that say which month, row and column they belong to, and are written the way
PRISM Climate Data writes its netCDF file, as BIL files, loose TIFF files and zipped TIFF files under PRISM's
own names, and as rasters of a scratch geodatabase. The answers are worked out a second way in this file (plain arithmetic on
the whole arrays, a point-in-polygon test one center at a time, ArcGIS's own lengths and areas).

Run with Pro's Python:
  "C:\\Program Files\\ArcGIS\\Pro\\bin\\Python\\envs\\arcgispro-py3\\python.exe" -X utf8 -B prism_summary_test.py
"""
import datetime
import os
import shutil
import sys
import tempfile
import zipfile

import numpy as np
from osgeo import gdal, osr

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLBOXES = os.path.join(HERE, "..", "WildlifeTools", "Toolboxes")
sys.path.insert(0, TOOLBOXES)
import prism_climate as P  # noqa: E402
import prism_summary as S  # noqa: E402

gdal.UseExceptions()
passed = failed = 0


def check(name, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
    else:
        failed += 1
        print("FAIL  %s  %s" % (name, str(detail)[:300]))


def raises(name, kind, fn, has=None):
    try:
        fn()
        check(name, False, "nothing was raised")
    except kind as e:
        check(name, has is None or has in str(e), str(e)[:200])


def near(a, b, tol=1e-9):
    a, b = np.asarray(a, dtype="float64"), np.asarray(b, dtype="float64")
    return a.shape == b.shape and bool(np.all(np.isclose(a, b, rtol=tol, atol=tol, equal_nan=True)))


work = tempfile.mkdtemp(prefix="prism_summary_test_")

# ==========================================================================================================
#  A. a feature's cells
# ==========================================================================================================
L = S.Lattice(-112.0, 36.0, 0.25, 8, 10)


def cx(c):
    return L.west + (c + 0.5) * L.cell


def cy(r):
    return L.north - (r + 0.5) * L.cell


r, c, w = S.point_cells([-111.9], [35.9], L)
check("a point: the cell it lies in", list(r) == [0] and list(c) == [0] and list(w) == [1.0])
r, c, w = S.point_cells([cx(3)], [cy(2)], L, bilinear=True)
check("bilinear, a point on a cell's center: that cell alone", list(r) == [2] and list(c) == [3] and near(w, [1.0]))
r, c, w = S.point_cells([L.west + 4 * L.cell], [L.north - 3 * L.cell], L, bilinear=True)
check("bilinear, a point on the corner four cells share: a quarter each",
      sorted(zip(r, c)) == [(2, 3), (2, 4), (3, 3), (3, 4)] and near(w, [0.25] * 4))
r, c, w = S.point_cells([cx(3) + 0.25 * L.cell], [cy(2) - 0.25 * L.cell], L, bilinear=True)
got = dict(zip(zip(r, c), w))
check("bilinear, a quarter of the way to the next centers",
      near([got[(2, 3)], got[(2, 4)], got[(3, 3)], got[(3, 4)]], [0.5625, 0.1875, 0.1875, 0.0625]))
# a surface that is a plane: bilinear interpolation gives the plane's own value at any point
plane = lambda lon, lat: 3.0 * lon - 2.0 * lat + 7.0            # noqa: E731
rng = np.random.default_rng(11)
worst = 0.0
for _ in range(50):
    lon = rng.uniform(L.west + L.cell, L.east - L.cell)
    lat = rng.uniform(L.south + L.cell, L.north - L.cell)
    sets = S.CellSets([S.Feature(1, None, "point", [(np.array([lon]), np.array([lat]))])], L, True)
    vals = plane(cx(sets.ucol), cy(sets.urow))
    worst = max(worst, abs(sets.statistics(vals)["mean"][0] - plane(lon, lat)))
check("bilinear interpolation of a plane gives the plane, at 50 points", worst < 1e-9, worst)
r, c, w = S.point_cells([cx(1), cx(5), cx(5)], [cy(1), cy(6), cy(6)], L)
check("a multipoint: every point counts the same", dict(zip(zip(r, c), w)) == {(1, 1): 1.0, (6, 5): 2.0})
r, c, w = S.point_cells([L.west - 1.0], [cy(1)], L)
check("a point outside the grid has no cell of it", not L.inside(r, c).any())

# lines: against 200,000 points along the line, each put in its cell
line = [(np.array([-111.93, -110.71, -110.2, -111.5]), np.array([35.91, 34.62, 35.55, 34.2]))]
r, c, w = S.line_cells(line, L)
xs, ys = line[0]
dense_x, dense_y = [], []
for i in range(len(xs) - 1):
    t = (np.arange(60000) + 0.5) / 60000
    dense_x.append(xs[i] + t * (xs[i + 1] - xs[i]))
    dense_y.append(ys[i] + t * (ys[i + 1] - ys[i]))
    seg_len = S._meters(xs[i + 1] - xs[i], ys[i + 1] - ys[i], (ys[i] + ys[i + 1]) / 2)
brute = {}
for i in range(len(xs) - 1):
    t = (np.arange(60000) + 0.5) / 60000
    px, py = xs[i] + t * (xs[i + 1] - xs[i]), ys[i] + t * (ys[i + 1] - ys[i])
    piece = S._meters((xs[i + 1] - xs[i]) / 60000, (ys[i + 1] - ys[i]) / 60000, py)
    rr = np.floor((L.north - py) / L.cell).astype(int)
    cc = np.floor((px - L.west) / L.cell).astype(int)
    for a, b, m in zip(rr, cc, piece):
        brute[(a, b)] = brute.get((a, b), 0.0) + m
mine = dict(zip(zip(r.tolist(), c.tolist()), w.tolist()))
check("a line's cells are the cells its points fall in", set(mine) == set(brute),
      sorted(set(mine) ^ set(brute))[:6])
check("and each cell's length of line is right to a part in 10,000",
      all(abs(mine[k] - brute[k]) <= 1e-4 * sum(brute.values()) for k in brute))
check("the lengths add up to the line's length", abs(sum(mine.values()) - sum(brute.values())) < 1e-6 * sum(mine.values()))
r, c, w = S.line_cells([(np.array([cx(2) - 0.01, cx(2) + 0.01]), np.array([cy(2), cy(2) + 0.02]))], L)
check("a line inside one cell: that cell", list(zip(r, c)) == [(2, 2)])
r, c, w = S.line_cells([(np.array([cx(2), cx(2)]), np.array([cy(2), cy(2)]))], L)
check("a line with no length has no cells of its own", len(r) == 0)
f = S.Feature(1, None, "line", [(np.array([cx(2), cx(2)]), np.array([cy(2), cy(2)]))])
r, c, w, how = S.feature_cells(f, L)
check("and is given the cell of its first vertex", list(zip(r, c)) == [(2, 2)])


def inside_slow(x, y, rings):
    """Even-odd, one point at a time."""
    odd = False
    for xs_, ys_ in rings:
        n = len(xs_)
        for i in range(n):
            x1, y1, x2, y2 = xs_[i], ys_[i], xs_[(i + 1) % n], ys_[(i + 1) % n]
            if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
                odd = not odd
    return odd


outer = (np.array([-111.8, -110.3, -109.7, -110.6, -111.6]), np.array([35.8, 35.95, 34.9, 34.15, 34.4]))
hole = (np.array([-110.9, -110.4, -110.5, -111.0]), np.array([35.3, 35.2, 34.8, 34.9]))
r, c = S.polygon_cells([outer, hole], L)
slow = set((i, j) for i in range(L.rows) for j in range(L.cols) if inside_slow(cx(j), cy(i), [outer, hole]))
check("a polygon with a hole: the cells whose centers are inside, by a slow test of every center",
      set(zip(r.tolist(), c.tolist())) == slow and len(r) == len(slow), (len(r), len(slow)))
# two polygons that share an edge running exactly through cell centers
left = (np.array([cx(1) - 0.1, cx(4), cx(4), cx(1) - 0.1]), np.array([cy(1) + 0.1, cy(1) + 0.1, cy(5) - 0.1, cy(5) - 0.1]))
right = (np.array([cx(4), cx(7) + 0.1, cx(7) + 0.1, cx(4)]), np.array([cy(1) + 0.1, cy(1) + 0.1, cy(5) - 0.1, cy(5) - 0.1]))
both = (np.array([cx(1) - 0.1, cx(7) + 0.1, cx(7) + 0.1, cx(1) - 0.1]), np.array([cy(1) + 0.1, cy(1) + 0.1, cy(5) - 0.1, cy(5) - 0.1]))
a = set(zip(*[v.tolist() for v in S.polygon_cells([left], L)]))
b = set(zip(*[v.tolist() for v in S.polygon_cells([right], L)]))
whole = set(zip(*[v.tolist() for v in S.polygon_cells([both], L)]))
check("two polygons that share an edge through cell centers: no cell in both, none lost",
      not (a & b) and (a | b) == whole and len(whole) == 35, (len(a), len(b), len(whole)))
tiny = S.Feature(7, None, "polygon", [(np.array([cx(3) + 0.02, cx(3) + 0.05, cx(3) + 0.05, cx(3) + 0.02]),
                                       np.array([cy(4) + 0.02, cy(4) + 0.02, cy(4) + 0.05, cy(4) + 0.05]))])
r, c, w, how = S.feature_cells(tiny, L)
check("a polygon that holds no cell center: the cell its boundary crosses",
      how == "touched" and list(zip(r, c)) == [(4, 3)] and near(w, S.row_areas_km2(L, [4])))
astride = S.Feature(8, None, "polygon", [(np.array([cx(3) + 0.1, cx(3) + 0.14, cx(3) + 0.14, cx(3) + 0.1]),
                                          np.array([cy(4) - 0.1, cy(4) - 0.1, cy(4) - 0.14, cy(4) - 0.14]))])
r, c, w, how = S.feature_cells(astride, L)
check("one that lies across four cells and holds no center: those four",
      how == "touched" and sorted(zip(r, c)) == [(4, 3), (4, 4), (5, 3), (5, 4)])
edges = [L.north - i * L.cell for i in range(L.rows + 1)]
check("a cell's true area is the area PRISM Climate Data writes into its file",
      near(S.row_areas_km2(L, np.arange(L.rows)), P.cell_areas_km2(edges, L.cell), 1e-12))
far = S.Feature(9, None, "polygon", [(np.array([-100.0, -99.0, -99.0, -100.0]), np.array([30.0, 30.0, 31.0, 31.0]))])
check("a polygon outside the grid has no cells", len(S.feature_cells(far, L)[0]) == 0)

# the statistics of cells
sets = S.CellSets([S.Feature(1, None, "polygon", [both]), far, tiny], L)
vals = np.arange(len(sets.urow), dtype="float64")
vals[3] = np.nan
st = sets.statistics(vals, ("min", "max", "sd", "count"))
mine_cells = sets.cell[sets.ptr[0]:sets.ptr[1]]
wts = sets.weight[sets.ptr[0]:sets.ptr[1]]
ok = np.isfinite(vals[mine_cells])
mean = np.average(vals[mine_cells][ok], weights=wts[ok])
sd = np.sqrt(np.average((vals[mine_cells][ok] - mean) ** 2, weights=wts[ok]))
check("the weighted mean, lowest, highest, standard deviation and number of a feature's cells, a cell with "
      "no data left out",
      near([st["mean"][0], st["min"][0], st["max"][0], st["sd"][0], st["count"][0]],
           [mean, np.nanmin(vals[mine_cells]), np.nanmax(vals[mine_cells]), sd, ok.sum()]),
      (st["mean"][0], mean, st["sd"][0], sd))
check("a feature with no cells has no numbers", all(np.isnan(st[k][1]) for k in ("mean", "min", "max", "sd")))

# ==========================================================================================================
#  B. periods
# ==========================================================================================================
months = [datetime.date(2019 + i // 12, i % 12 + 1, 1) for i in range(36)]
M = P.STEP_MONTHLY
ps = S.plan_periods(months, M, S.S_EACH)
check("each time step: a period for each month", len(ps) == 36 and ps[0].label == "2019-01" and ps[0].expected == 1
      and ps[35].token == "2021_12" and ps[35].short == "_202112")
ps = S.plan_periods(months, M, S.S_SEASON)
by = {p.label: p for p in ps}
check("seasons: DJF is named for the year of its January",
      by["2020 DJF"].start == datetime.date(2019, 12, 1) and by["2020 DJF"].end == datetime.date(2020, 3, 1)
      and [months[i] for i in by["2020 DJF"].steps] == [datetime.date(2019, 12, 1), datetime.date(2020, 1, 1),
                                                           datetime.date(2020, 2, 1)])
check("the first DJF lacks its December and the last has only its December",
      len(by["2019 DJF"].steps) == 2 and len(by["2022 DJF"].steps) == 1 and by["2019 DJF"].expected == 3)
check("13 seasons in three years of months, in order", [p.label for p in ps][:5] == [
    "2019 DJF", "2019 MAM", "2019 JJA", "2019 SON", "2020 DJF"] and len(ps) == 13)
check("a season is named by the letters of its months, which hold in both hemispheres",
      all(p.label.split()[1] in ("DJF", "MAM", "JJA", "SON") for p in ps)
      and (by["2020 DJF"].token, by["2020 DJF"].short, by["2020 DJF"].group_token, by["2020 DJF"].group_short,
           by["2020 DJF"].group_label) == ("2020_DJF", "_2020DJF", "DJF", "_DJF", "DJF (December to February)")
      and not any(w in " ".join(p.label + p.group_label for p in ps)
                  for w in ("Winter", "Spring", "Summer", "Fall", "Autumn")))
ps = S.plan_periods(months, M, S.S_WATER)
check("water years run from October to September and are named for the year they end in",
      [(p.label, len(p.steps), p.expected) for p in ps] == [
          ("Water year 2019", 9, 12), ("Water year 2020", 12, 12), ("Water year 2021", 12, 12),
          ("Water year 2022", 3, 12)]
      and ps[1].start == datetime.date(2019, 10, 1) and ps[1].end == datetime.date(2020, 10, 1)
      and ps[1].token == "WY2020")
ps = S.plan_periods(months, M, S.S_YEAR)
check("calendar years", [(p.label, len(p.steps)) for p in ps] == [("2019", 12), ("2020", 12), ("2021", 12)])
ps = S.plan_periods(months, M, S.S_YEAR_FROM, first_month="July")
check("a year that starts in July", [p.label for p in ps] == [
    "Jul 2018 to Jun 2019", "Jul 2019 to Jun 2020", "Jul 2020 to Jun 2021", "Jul 2021 to Jun 2022"]
    and [len(p.steps) for p in ps] == [6, 12, 12, 6] and ps[1].year == 2020)
check("a year that starts in January is the calendar year",
      [p.label for p in S.plan_periods(months, M, S.S_YEAR_FROM, first_month=1)] == ["2019", "2020", "2021"])
ps = S.plan_periods(months, M, S.S_OWN, first_month="April", last_month="September")
check("a season of the user's own, April to September",
      [(p.label, len(p.steps), p.expected) for p in ps] == [("Apr to Sep 2019", 6, 6), ("Apr to Sep 2020", 6, 6),
                                                            ("Apr to Sep 2021", 6, 6)])
ps = S.plan_periods(months, M, S.S_OWN, first_month="Nov", last_month="Mar")
check("a season that crosses the new year is named for the year it ends in",
      [(p.label, len(p.steps), p.expected, p.year) for p in ps] == [
          ("Nov 2018 to Mar 2019", 3, 5, 2019), ("Nov 2019 to Mar 2020", 5, 5, 2020),
          ("Nov 2020 to Mar 2021", 5, 5, 2021), ("Nov 2021 to Mar 2022", 2, 5, 2022)])
ps = S.plan_periods(months, M, S.S_OWN, first_month=7, last_month=7)
check("a season of one month", [p.label for p in ps] == ["Jul 2019", "Jul 2020", "Jul 2021"])
ps = S.plan_periods(months, M, S.S_ALL, date_from="2019-06-01", date_to="2020-05-31")
check("the whole span, between two days", len(ps) == 1 and ps[0].label == "2019-06 to 2020-05"
      and len(ps[0].steps) == 12 and ps[0].expected == 12)
ps = S.plan_periods(months, M, S.S_EACH, date_from=datetime.datetime(2020, 1, 1), date_to="2020-12-01")
check("a month is used when its first day is in the span", len(ps) == 12)
days = [datetime.date(2020, 1, 1) + datetime.timedelta(days=i) for i in range(366)]
ps = S.plan_periods(days, P.STEP_DAILY, S.S_MONTH)
check("days into months: February 2020 has 29", len(ps) == 12 and ps[1].expected == 29 and len(ps[1].steps) == 29)
ps = S.plan_periods(days, P.STEP_DAILY, S.S_EACH)
check("each day", len(ps) == 366 and ps[59].label == "2020-02-29" and ps[59].short == "20200229"
      and ps[59].group_label == "February 29")
ps = S.plan_periods(days, P.STEP_DAILY, S.S_SEASON)
check("days into seasons: MAM has 92 days", by and [p.expected for p in ps if p.label == "2020 MAM"] == [92])
years = [datetime.date(y, 1, 1) for y in range(2000, 2010)]
check("annual grids: each year", len(S.plan_periods(years, P.STEP_ANNUAL, S.S_EACH)) == 10)
raises("annual grids cannot be summarized by season", S.PrismError,
       lambda: S.plan_periods(years, P.STEP_ANNUAL, S.S_SEASON), "annual grids")
raises("a year that starts in a month needs the month", S.PrismError,
       lambda: S.plan_periods(months, M, S.S_YEAR_FROM), "month the year starts")
raises("a season needs both months", S.PrismError,
       lambda: S.plan_periods(months, M, S.S_OWN, first_month=4), "first month and the last")
raises("a first day after the last day", S.PrismError,
       lambda: S.plan_periods(months, M, S.S_EACH, date_from="2021-01-01", date_to="2020-01-01"), "later")
check("months by name or number", S.month_number("october") == 10 and S.month_number("3") == 3
      and S.month_number("") is None and S.month_number("Sep") == 9)
raises("a month that is not one", S.PrismError, lambda: S.month_number("Smarch"), "not a month")

# ==========================================================================================================
#  C. the summary, from a netCDF file laid out as PRISM Climate Data lays it out
# ==========================================================================================================
WIN = P.Window(P.RES_4KM, 300, 350, 12, 9)
ROWS, COLS = WIN.rows, WIN.cols
RR, CC = np.indices((ROWS, COLS))
T = len(months)
PPT = np.stack([10.0 * (k + 1) + RR + 0.1 * CC + ((k * 7 + RR * 3 + CC) % 5) for k in range(T)]).astype("float32")
TMEAN = np.stack([0.5 * k - RR + 0.25 * CC for k in range(T)]).astype("float32")
HOLE = (4, 6)                                   # a cell with no data
PPT[:, HOLE[0], HOLE[1]] = P.FILL
TMEAN[:, HOLE[0], HOLE[1]] = P.FILL
DATA = {"ppt": PPT, "tmean": TMEAN}


def make_nc(path, dates, step, data, provisional=None):
    ds = P._create(path, WIN, [P.BY_CODE[c] for c in data], step, P.SET_AN, None,
                   {"made_with": P.MADE_WITH, "prism_time_step": step, "prism_resolution": P.RES_4KM,
                    "prism_dataset": P.SET_AN, "citation": "PRISM Group, Oregon State University, test."})
    for i, d in enumerate(dates):
        ds.variables["time"][i] = P._days(d)
        ds.variables["time_bnds"][i, :] = [P._days(d), P._days(S.step_end(d, step))]
        for code, arr in data.items():
            ds.variables[code][i, :, :] = arr[i]
        ds.variables["provisional"][i] = 0 if provisional is None else provisional[i]
    ds.close()


nc = os.path.join(work, "made_up.nc")
make_nc(nc, months, M, DATA, provisional=[0] * 34 + [1, 1])
src = S.open_source([nc])
LT = src.lattice
check("the file is read as PRISM Climate Data wrote it: its cells, dates, variables and time step",
      (LT.rows, LT.cols) == (ROWS, COLS) and abs(LT.west - WIN.west) < 1e-9 and abs(LT.north - WIN.north) < 1e-9
      and abs(LT.cell - 1 / 24) < 1e-12 and src.dates("ppt") == months and src.codes == ["ppt", "tmean"]
      and src.time_step == M)


def lon(c):
    return LT.west + (c + 0.5) * LT.cell


def lat(r):
    return LT.north - (r + 0.5) * LT.cell


def rect(c0, c1, r0, r1, shrink=0.2):
    """A rectangle that holds the centers of columns c0..c1 and rows r0..r1."""
    w_, e_ = lon(c0) - shrink * LT.cell, lon(c1) + shrink * LT.cell
    n_, s_ = lat(r0) + shrink * LT.cell, lat(r1) - shrink * LT.cell
    return (np.array([w_, e_, e_, w_]), np.array([n_, n_, s_, s_]))


def nan(a):
    a = a.astype("float64")
    a[a == P.FILL] = np.nan
    return a


pt = S.Feature(11, "pt", "point", [(np.array([lon(2) + 0.3 * LT.cell]), np.array([lat(3) - 0.2 * LT.cell]))])
poly = S.Feature(12, "poly", "polygon", [rect(5, 7, 3, 4)])               # holds the cell with no data
line = S.Feature(13, "line", "line", [(np.array([lon(1), lon(4)]), np.array([lat(7), lat(7)]))])
gone = S.Feature(14, "gone", "polygon", [(np.array([-90.0, -89.0, -89.0, -90.0]), np.array([30.0, 30.0, 31.0, 31.0]))])
FEATS = [pt, poly, line, gone]

res = S.summarize(src, FEATS)
check("each time step: a row for each month and both variables",
      len(res["rows"]) == 36 and res["codes"] == ["ppt", "tmean"] and res["rows"][0].label == "2019-01"
      and res["rows"][0].end == datetime.date(2019, 1, 31))
check("a point has the values of its cell, month by month",
      near(res["values"]["ppt"]["mean"][0], PPT[:, 3, 2]) and near(res["values"]["tmean"]["mean"][0], TMEAN[:, 3, 2]))
cells = [(3, 5), (3, 6), (3, 7), (4, 5), (4, 7)]                           # (4, 6) has no data
areas = S.row_areas_km2(LT, [a for a, _b in cells])
want_ppt = [np.average([PPT[k][a, b] for a, b in cells], weights=areas) for k in range(T)]
check("a polygon is the area-weighted mean of the cells whose centers it holds, the cell with no data left out",
      near(res["values"]["ppt"]["mean"][1], want_ppt, 1e-6), (res["values"]["ppt"]["mean"][1][:3], want_ppt[:3]))
check("a line along a row of cells is the length-weighted mean of the cells it crosses",
      near(res["values"]["ppt"]["mean"][2],
           [np.average(PPT[k][7, 1:5], weights=[0.5, 1, 1, 0.5]) for k in range(T)], 1e-6))
check("a feature outside the data has no values and no cells",
      np.all(np.isnan(res["values"]["ppt"]["mean"][3])) and res["cells"][3] == 0 and list(res["cells"][:3]) == [1, 6, 4])
check("the months PRISM had marked provisional are counted",
      [r_.provisional for r_ in res["rows"]][-3:] == [0, 1, 1])

res_b = S.summarize(src, [pt], point_method=S.PT_BILINEAR)
gx, gy = 0.3, 0.2
wq = [(1 - gx) * (1 - gy), gx * (1 - gy), (1 - gx) * gy, gx * gy]
want = [np.dot(wq, [TMEAN[k][3, 2], TMEAN[k][3, 3], TMEAN[k][4, 2], TMEAN[k][4, 3]]) for k in range(T)]
check("bilinear: the four cells around the point, by closeness", near(res_b["values"]["tmean"]["mean"][0], want, 1e-5))

# seasons: totals for precipitation, day-weighted means for temperature
res = S.summarize(src, FEATS, summary=S.S_SEASON)
labels = [r_.label for r_ in res["rows"]]
check("seasons: only the eleven that have all three months", len(labels) == 11 and labels[0] == "2019 MAM"
      and labels[-1] == "2021 SON" and res["left_out"]["ppt"] == ["2019 DJF", "2022 DJF"])
k0 = months.index(datetime.date(2019, 12, 1))
want = float(PPT[k0, 3, 2] + PPT[k0 + 1, 3, 2] + PPT[k0 + 2, 3, 2])
col = labels.index("2020 DJF")
check("a season's precipitation is the total of its months", abs(res["values"]["ppt"]["mean"][0, col] - want) < 1e-4)
dd = [31, 31, 29]
want = sum(d * float(TMEAN[k0 + i, 3, 2]) for i, d in enumerate(dd)) / sum(dd)
check("a season's temperature is the average of its months, each counting for its days (February 2020 had 29)",
      abs(res["values"]["tmean"]["mean"][0, col] - want) < 1e-5, (res["values"]["tmean"]["mean"][0, col], want))
check("the row says how many time steps it holds and should hold",
      (res["rows"][col].steps, res["rows"][col].expected, res["rows"][col].year) == (3, 3, 2020)
      and res["rows"][col].start == datetime.date(2019, 12, 1) and res["rows"][col].end == datetime.date(2020, 2, 29))
res_k = S.summarize(src, FEATS, summary=S.S_SEASON, keep_incomplete=True)
check("with the periods that lack time steps kept: thirteen seasons, the first with two of its three months",
      len(res_k["rows"]) == 13 and (res_k["rows"][0].steps, res_k["rows"][0].expected) == (2, 3)
      and abs(res_k["values"]["ppt"]["mean"][0, 0] - float(PPT[0, 3, 2] + PPT[1, 3, 2])) < 1e-4)

# time before space
res = S.summarize(src, [poly], summary=S.S_YEAR, statistics=[S.ST_MIN, S.ST_MAX, S.ST_SD, S.ST_COUNT])
year_tot = nan(PPT[12:24]).sum(axis=0)
vals = np.array([year_tot[a, b] for a, b in cells])
check("the lowest cell of a year is the lowest of the cells' yearly totals",
      abs(res["values"]["ppt"]["min"][0, 1] - vals.min()) < 1e-3 and abs(res["values"]["ppt"]["max"][0, 1] - vals.max()) < 1e-3)
per_month_min = sum(min(float(PPT[k][a, b]) for a, b in cells) for k in range(12, 24))
check("which is not the total of each month's lowest cell (the test's numbers tell the two apart)",
      abs(per_month_min - vals.min()) > 0.5)
m_ = np.average(vals, weights=areas)
check("the standard deviation and the number of cells",
      abs(res["values"]["ppt"]["sd"][0, 1] - np.sqrt(np.average((vals - m_) ** 2, weights=areas))) < 1e-3
      and res["counts"][0, 1] == 5)
res_p = S.summarize(src, [pt], summary=S.S_YEAR, statistics=[S.ST_MIN])
check("the statistics of cells are not made for points", res_p["want"] == [])

# water year, a year from July, a season of one's own, the whole span
res = S.summarize(src, [pt], summary=S.S_WATER)
check("water years: the two whole ones", [r_.label for r_ in res["rows"]] == ["Water year 2020", "Water year 2021"]
      and abs(res["values"]["ppt"]["mean"][0, 0] - float(PPT[9:21, 3, 2].sum())) < 1e-3)
res = S.summarize(src, [pt], summary=S.S_OWN, first_month="November", last_month="March")
check("a season from November to March", [r_.label for r_ in res["rows"]] == [
    "Nov 2019 to Mar 2020", "Nov 2020 to Mar 2021"]
    and abs(res["values"]["ppt"]["mean"][0, 1] - float(PPT[22:27, 3, 2].sum())) < 1e-3)
res = S.summarize(src, [pt], summary=S.S_ALL, date_from="2020-01-01", date_to="2020-12-31", variables=["tmean"])
dm = [31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
check("the whole span of 2020, one variable", res["codes"] == ["tmean"] and len(res["rows"]) == 1
      and abs(res["values"]["tmean"]["mean"][0, 0] - np.average(TMEAN[12:24, 3, 2], weights=dm)) < 1e-5)

# across the years
res = S.summarize(src, [pt, poly], across_years=True)
check("each month across the years: twelve rows, January to December",
      [r_.label for r_ in res["rows"]] == S.MONTHS and res["rows"][0].years == 3
      and (res["rows"][0].first_year, res["rows"][0].last_year) == (2019, 2021))
check("the mean January", abs(res["values"]["ppt"]["mean"][0, 0] - float(np.mean(PPT[[0, 12, 24], 3, 2]))) < 1e-4)
want = np.average([np.mean([PPT[k][a, b] for k in (6, 18, 30)]) for a, b in cells], weights=areas)
check("the mean July of a polygon", abs(res["values"]["ppt"]["mean"][1, 6] - want) < 1e-4)
# the lowest year, the highest year and the standard deviation of the years (Jeff, 1 December 2026)
jan = [float(PPT[k, 3, 2]) for k in (0, 12, 24)]
vp_ = res["values"]["ppt"]
check("a point's three Januaries: the lowest, the highest and their standard deviation (n - 1)",
      abs(vp_["ylo"][0, 0] - min(jan)) < 1e-4 and abs(vp_["yhi"][0, 0] - max(jan)) < 1e-4
      and abs(vp_["ysd"][0, 0] - float(np.std(jan, ddof=1))) < 1e-4, (vp_["ylo"][0, 0], vp_["yhi"][0, 0], vp_["ysd"][0, 0]))
july = [float(np.average([PPT[k][a, b] for a, b in cells], weights=areas)) for k in (6, 18, 30)]
check("a polygon's three Julys: each year's value is the polygon's own that year",
      abs(vp_["ylo"][1, 6] - min(july)) < 1e-4 and abs(vp_["yhi"][1, 6] - max(july)) < 1e-4
      and abs(vp_["ysd"][1, 6] - float(np.std(july, ddof=1))) < 1e-4)
tj = [float(TMEAN[k, 3, 2]) for k in (0, 12, 24)]
vt_ = res["values"]["tmean"]
check("the same for a variable that is averaged", abs(vt_["ylo"][0, 0] - min(tj)) < 1e-4
      and abs(vt_["yhi"][0, 0] - max(tj)) < 1e-4 and abs(vt_["ysd"][0, 0] - float(np.std(tj, ddof=1))) < 1e-4)
# a count of years for each variable (Jeff, 30 December 2026): the file's three years, at both features
check("across the years: each variable's count of years is 3 in every month, for the point and for the polygon",
      res["years_n"]["ppt"].tolist() == [[3] * 12, [3] * 12] and res["years_n"]["tmean"].tolist() == [[3] * 12, [3] * 12],
      res["years_n"]["ppt"].tolist())
one = S.summarize(src, [pt], across_years=True, date_from="2020-01-01", date_to="2020-12-31")
check("one year: the lowest and the highest are the value itself, and there is no standard deviation",
      one["rows"][0].years == 1 and near(one["values"]["ppt"]["ylo"], one["values"]["ppt"]["mean"], 1e-9)
      and near(one["values"]["ppt"]["yhi"], one["values"]["ppt"]["mean"], 1e-9)
      and bool(np.all(np.isnan(one["values"]["ppt"]["ysd"])))
      and one["years_n"]["ppt"].tolist() == [[1] * 12])
check("without the average across the years there is no count of years",
      S.summarize(src, [pt], summary=S.S_YEAR)["years_n"] == {})
check("without the average across the years there are no such numbers",
      "ylo" not in S.summarize(src, [pt], summary=S.S_YEAR)["values"]["ppt"])
res = S.summarize(src, [pt], summary=S.S_SEASON, across_years=True)
check("each season across the years, DJF from the two whole ones",
      [(r_.label, r_.years) for r_ in res["rows"]] == [
          ("DJF (December to February)", 2), ("MAM (March to May)", 3), ("JJA (June to August)", 3),
          ("SON (September to November)", 3)])
w1 = float(PPT[11:14, 3, 2].sum())
w2 = float(PPT[23:26, 3, 2].sum())
check("the mean DJF's precipitation", abs(res["values"]["ppt"]["mean"][0, 0] - (w1 + w2) / 2) < 1e-3)
check("and of its two years the lower, the higher and their standard deviation",
      abs(res["values"]["ppt"]["ylo"][0, 0] - min(w1, w2)) < 1e-3 and abs(res["values"]["ppt"]["yhi"][0, 0] - max(w1, w2)) < 1e-3
      and abs(res["values"]["ppt"]["ysd"][0, 0] - abs(w1 - w2) / 2 ** 0.5) < 1e-3)
res = S.summarize(src, [pt], summary=S.S_WATER, across_years=True)
check("the mean water year", len(res["rows"]) == 1 and res["rows"][0].label == "Water year (October to September)"
      and abs(res["values"]["ppt"]["mean"][0, 0] - (float(PPT[9:21, 3, 2].sum()) + float(PPT[21:33, 3, 2].sum())) / 2) < 1e-3)
raises("the whole span cannot be averaged across the years", S.PrismError,
       lambda: S.summarize(src, [pt], summary=S.S_ALL, across_years=True), "nothing to average")
raises("a variable the data do not hold", S.PrismError, lambda: S.summarize(src, [pt], variables=["tmax"]), "do not hold")
raises("no period with all its time steps", S.PrismError,
       lambda: S.summarize(src, [pt], summary=S.S_WATER, date_from="2019-01-01", date_to="2019-06-30"),
       "Keep periods")
raises("no time step in the span", S.PrismError,
       lambda: S.summarize(src, [pt], date_from="1990-01-01", date_to="1990-12-31"), "no time step")
old = S.RESULT_BYTES
S.RESULT_BYTES = 1000
raises("more numbers than the tool holds at once", S.PrismError, lambda: S.summarize(src, FEATS), "holds at once")
S.RESULT_BYTES = old
calls = []
S.summarize(src, [pt], step=lambda pct, text: calls.append((pct, text)))
check("the progress bar is told how far along the reading is",
      len(calls) > 5 and calls[-2][0] == 100.0 and "72 of 72" in calls[-2][1] and calls[-1][1] == "Writing the table")
raises("a run that is cancelled stops", S.Cancelled, lambda: S.summarize(src, [pt], cancelled=lambda: True))
rows_each, grids, seconds, left = S.estimate(src, 4, summary=S.S_SEASON)
check("the estimate for the dialog: rows, grids and periods left out", (rows_each, grids, left) == (11, 66, 4))

# the table's columns and rows
res = S.summarize(src, FEATS, summary=S.S_YEAR, statistics=[S.ST_MIN, S.ST_COUNT])
fields, make, lead = S.table_plan(res, S.L_LONG, ["Name", "TEXT", 20, "Name"])
check("a row for each feature and period: the columns",
      [f[0] for f in fields] == ["Feat_OID", "Name", "Period", "Start_Date", "End_Date", "Year", "N_Steps",
                                 "N_Expected", "N_Provis", "N_Cells", "ppt", "ppt_min", "ppt_n", "tmean",
                                 "tmean_min", "tmean_n"]
      and lead == 2 and all(len(f[0]) <= 10 for f in fields))
check("each variable's own count of time steps is a whole number, with an alias that names the variable",
      [(f[1], f[2]) for f in fields if f[0] in ("ppt_n", "tmean_n")]
      == [("LONG", "Precipitation: time steps summarized"), ("LONG", "Mean temperature: time steps summarized")],
      [(f[1], f[2]) for f in fields if f[0] in ("ppt_n", "tmean_n")])
rows = make(1)
check("its rows: one for each year, with the dates, the steps and the numbers",
      len(rows) == 3 and rows[2][:6] == ["2021", datetime.datetime(2021, 1, 1), datetime.datetime(2021, 12, 31),
                                         2021, 12, 12] and rows[2][6] == 2 and rows[2][7] == 5
      and abs(rows[1][8] - np.average(vals, weights=areas)) < 1e-3)
check("a feature outside the data has None where its numbers would be, and the variables' counts of time steps "
      "all the same (they count the time steps read, as N_Steps does)",
      make(3)[0][8:] == [None, None, 12, None, None, 12], make(3)[0][8:])
check("the counts of time steps of each variable: 12 in each year of a file with every month",
      [[r_[10], r_[13]] for r_ in make(1)] == [[12, 12]] * 3, [[r_[10], r_[13]] for r_ in make(1)])
check("every variable's count column has a name of ten letters at most, and no two columns of a table share one",
      all(len(S.stat_field(c_, "n")) <= 10 for c_ in P.BY_CODE)
      and len(set(S.stat_field(c_, k_).lower() for c_ in P.BY_CODE for k_ in ("mean", "min", "max", "sd", "n")))
      == 5 * len(P.BY_CODE), [S.stat_field(c_, "n") for c_ in P.BY_CODE])
res = S.summarize(src, [pt], summary=S.S_SEASON, across_years=True)
fields, make, lead = S.table_plan(res, S.L_LONG, None)
check("across the years: the columns", [f[0] for f in fields] == [
    "Feat_OID", "Period", "Period_No", "First_Year", "Last_Year", "N_Years", "ppt", "ppt_ylo", "ppt_yhi",
    "ppt_ysd", "ppt_yn", "tmean", "tmean_ylo", "tmean_yhi", "tmean_ysd", "tmean_yn"]
    and make(0)[1][:5] == ["MAM (March to May)", 2, 2019, 2021, 3]
    and make(0)[1][6] <= make(0)[1][5] <= make(0)[1][7] and make(0)[1][8] > 0, [f[0] for f in fields])
# DJF has the two whole ones of the three years, the other seasons all three
check("across the years: each variable's count of years is a whole number after its own columns, 2 for DJF and 3 "
      "for MAM, and its alias says what it counts",
      [(r_[0][:3], r_[9], r_[14]) for r_ in make(0)] == [("DJF", 2, 2), ("MAM", 3, 3), ("JJA", 3, 3), ("SON", 3, 3)]
      and [(f[1], f[2].split(": ")[-1]) for f in fields if f[0] in ("ppt_yn", "tmean_yn")] == [("LONG", "years averaged")] * 2,
      [(r_[0][:3], r_[9], r_[14]) for r_ in make(0)])
check("every variable's count of years has a name of ten letters at most, and no two columns of a table across the "
      "years share one", all(len(S.stat_field(c_, "yn")) <= 10 for c_ in P.BY_CODE)
      and len(set(S.stat_field(c_, k_).lower() for c_ in P.BY_CODE
                  for k_ in ("mean", "min", "max", "sd", "ylo", "yhi", "ysd", "yn"))) == 8 * len(P.BY_CODE),
      [S.stat_field(c_, "yn") for c_ in P.BY_CODE])
check("their aliases say which is which", [f[2].split(": ")[-1] for f in fields[7:10]] == [
    "lowest year", "highest year", "standard deviation of the years"], [f[2] for f in fields[6:10]])
res = S.summarize(src, [pt], summary=S.S_WATER)
fields, make, lead = S.table_plan(res, S.L_WIDE, None, dbf=False)
check("a row for each feature: a column for each variable and period",
      [f[0] for f in fields] == ["Feat_OID", "ppt_WY2020", "ppt_WY2021", "tmean_WY2020", "tmean_WY2021"]
      and len(make(0)) == 1 and len(make(0)[0]) == 4)
fields, make, lead = S.table_plan(res, S.L_WIDE, None, dbf=True)
check("the same in a dBASE table, whose names have ten letters at most",
      [f[0] for f in fields] == ["Feat_OID", "PP_WY2020", "PP_WY2021", "TM_WY2020", "TM_WY2021"])
res = S.summarize(src, [pt], summary=S.S_SEASON)
long_names = [f[0] for f in S.table_plan(res, S.L_WIDE, None, dbf=False)[0]]
short_names = [f[0] for f in S.table_plan(res, S.L_WIDE, None, dbf=True)[0]]
check("a season's columns carry the letters of its months: ppt_2020_DJF, and PP_2020DJF in a dBASE table",
      "ppt_2020_DJF" in long_names and "tmean_2021_SON" in long_names and "PP_2020DJF" in short_names
      and "TM_2021SON" in short_names and max(len(n) for n in short_names) == 10, (long_names[:4], short_names[:4]))
res = S.summarize(src, [pt], summary=S.S_SEASON, across_years=True)
check("and across the years: ppt_DJF, and PP_DJF in a dBASE table",
      [f[0] for f in S.table_plan(res, S.L_WIDE, None, dbf=False)[0]][1:6] == [
          "ppt_DJF", "ppt_DJF_ylo", "ppt_DJF_yhi", "ppt_DJF_ysd", "ppt_MAM"]
      and [f[0] for f in S.table_plan(res, S.L_WIDE, None, dbf=True)[0]][1:6] == [
          "PP_DJF", "PP_DJF_ylo", "PP_DJF_yhi", "PP_DJF_ysd", "PP_MAM"])
fields, make, lead = S.table_plan(res, S.L_WIDE, None, dbf=False)
check("the wide layout's row holds the average and the three numbers of the years, in the columns' order",
      len(make(0)[0]) == len(fields) - 1 == 32
      and abs(make(0)[0][0] - round(float(res["values"]["ppt"]["mean"][0, 0]), 4)) < 1e-9
      and abs(make(0)[0][3] - round(float(res["values"]["ppt"]["ysd"][0, 0]), 4)) < 1e-9
      and abs(make(0)[0][4] - round(float(res["values"]["ppt"]["mean"][0, 1]), 4)) < 1e-9, len(fields))


class RowOf(object):
    def __init__(self, token, short):
        self.token, self.short = token, short


check("the names of those columns: a year's are the other layout's, a day's are cut to ten letters in a dBASE table",
      S.year_field("ppt", RowOf("mean", "_mean"), "ylo", False) == "ppt_ylo"
      and S.year_field("soltotal", RowOf("mean", "_mean"), "ysd", False) == "solh_ysd"
      and S.year_field("soltotal", RowOf("mean", "_mean"), "ysd", True) == "SH_ysd"
      and S.year_field("vpdmax", RowOf("Jan_15", "_d0115"), "yhi", False) == "vpdmax_Jan_15_yhi"
      and S.year_field("vpdmax", RowOf("Jan_15", "_d0115"), "yhi", True) == "VX_d0115hi"
      and S.year_field("tdmean", RowOf("Jan", "_Jan"), "ysd", True) == "TD_Jan_ysd")
for summary, kw in ((S.S_EACH, {}), (S.S_SEASON, {}), (S.S_YEAR, {}), (S.S_OWN, {"first_month": 4, "last_month": 9}),
                    (S.S_YEAR_FROM, {"first_month": 7}), (S.S_ALL, {})):
    for across in (False, True):
        if across and summary == S.S_ALL:
            continue
        res = S.summarize(src, [pt], summary=summary, across_years=across, keep_incomplete=True, **kw)
        for dbf in (False, True):
            names = [f[0] for f in S.table_plan(res, S.L_WIDE, None, dbf)[0]]
            okn = len(set(n.lower() for n in names)) == len(names) and all(n[0].isalpha() for n in names) \
                and (not dbf or all(len(n) <= 10 for n in names))
            if not okn:
                check("column names for %s, across %s, dbf %s" % (summary[:20], across, dbf), False, names[:8])
check("the columns of the wide layout are different, begin with a letter, and fit a dBASE table, for every "
      "way to summarize", True)
check("how many columns the wide layout needs", S.columns_needed(36, 2, S.L_WIDE, True) == 74
      and S.columns_needed(36, 2, S.L_LONG) == 0)
check("and four for each variable and period with the average across the years",
      S.columns_needed(12, 2, S.L_WIDE, True, True) == 98 and S.columns_needed(12, 2, S.L_LONG, True, True) == 0
      and "four (the average" in S.too_wide(300, True, True) and "one for each" in S.too_wide(300, True))
check("too many columns for a dBASE table, and for a geodatabase",
      S.too_wide(254, True) is None and "geodatabase" in S.too_wide(255, True)
      and S.too_wide(60000, False) is None and "row for each feature and period" in S.too_wide(70000, False))
# charts of the table (Jeff, 1 December 2026: "an option to open the table in the graph view")
res = S.summarize(src, FEATS)
specs, why = S.chart_specs(res, S.L_LONG, "Name", FEATS)
check("months of four features: a line chart for each variable, along the first day of each month, a line for each feature",
      why is None and [(s_["kind"], s_["code"], s_["x"], s_["y"], s_["split"], s_["interval"]) for s_ in specs] == [
          ("line", "ppt", "Start_Date", ["ppt"], "Name", ("MONTHS", 1)),
          ("line", "tmean", "Start_Date", ["tmean"], "Name", ("MONTHS", 1))]
      and specs[0]["title"] == "Precipitation by month" and specs[0]["aggregation"] == "MEAN"
      and specs[0]["y_title"] == "Precipitation, total (mm)", specs[:1])
check("with no field to name the features, the lines are named by their object IDs",
      S.chart_specs(res, S.L_LONG, None, FEATS)[0][0]["split"] == "Feat_OID")
many = [S.Feature(100 + k_, "site %d" % k_, "point", pt.parts) for k_ in range(11)]
few_kinds = [S.Feature(200 + k_, "wet" if k_ % 2 else "dry", "point", pt.parts) for k_ in range(11)]
check("more features than a chart can tell apart: one line, their mean, and the title says so",
      S.chart_specs(res, S.L_LONG, "Name", many)[0][0]["split"] is None
      and S.chart_specs(res, S.L_LONG, "Name", many)[0][0]["title"] == "Precipitation by month (mean of 11 features)")
check("many features whose field has few different values: a line for each value, the mean of its features",
      S.chart_specs(res, S.L_LONG, "Habitat", few_kinds)[0][0]["split"] == "Habitat"
      and S.chart_specs(res, S.L_LONG, "Habitat", few_kinds)[0][0]["title"] == "Precipitation by month (mean of the features of each Habitat)")
check("one feature: its own line, and nothing said of a mean",
      S.chart_specs(res, S.L_LONG, "Name", [pt])[0][1]["split"] is None
      and S.chart_specs(res, S.L_LONG, "Name", [pt])[0][1]["title"] == "Mean temperature by month")
check("a column that was given another name in the table is charted under that name",
      S.chart_specs(res, S.L_LONG, "Name", FEATS, {"ppt": "ppt_1", "Start_Date": "Start_Da_1"})[0][0]["y"] == ["ppt_1"]
      and S.chart_specs(res, S.L_LONG, "Name", FEATS, {"ppt": "ppt_1", "Start_Date": "Start_Da_1"})[0][0]["x"] == "Start_Da_1")
got_ = {}
for summary, kw in ((S.S_SEASON, {}), (S.S_YEAR, {}), (S.S_WATER, {}), (S.S_OWN, {"first_month": 4, "last_month": 9}),
                    (S.S_YEAR_FROM, {"first_month": 7})):
    r_ = S.summarize(src, [pt], summary=summary, keep_incomplete=True, **kw)
    s_ = S.chart_specs(r_, S.L_LONG, None, [pt])[0][0]
    got_[summary] = (s_["interval"], s_["title"])
check("the time step of a line chart is the period: three months for seasons, a year for years",
      got_ == {S.S_SEASON: (("MONTHS", 3), "Precipitation by season"), S.S_YEAR: (("YEARS", 1), "Precipitation by calendar year"),
               S.S_WATER: (("YEARS", 1), "Precipitation by water year"), S.S_OWN: (("YEARS", 1), "Precipitation by season"),
               S.S_YEAR_FROM: (("YEARS", 1), "Precipitation by year")}, got_)
res = S.summarize(src, FEATS, across_years=True)
specs, why = S.chart_specs(res, S.L_LONG, "Name", FEATS)
check("averages across the years: bar charts, the months from January to December, bars for each feature",
      [(s_["kind"], s_["x"], s_["y"], s_["split"]) for s_ in specs] == [("bar", "Period", ["ppt"], "Name"),
                                                                       ("bar", "Period", ["tmean"], "Name")]
      and specs[0]["sort"] == S.MONTHS and specs[0]["title"] == "Precipitation: average month, 2019 to 2021", specs[:1])
specs, why = S.chart_specs(res, S.L_LONG, "Name", many)
check("and for many features their mean, with the lowest year, the average and the highest year side by side",
      specs[1]["y"] == ["tmean_ylo", "tmean", "tmean_yhi"] and specs[1]["split"] is None
      and specs[1]["title"] == "Mean temperature: average month, 2019 to 2021 (mean of 11 features)", specs[1])
check("no chart of the layout with a row for each feature, nor of a table with one period: a sentence says why",
      S.chart_specs(res, S.L_WIDE, "Name", FEATS) == ([], S.NO_CHART_WIDE)
      and S.NO_CHART_WIDE.startswith("Charts are made of the table format with a row for each feature and period. ")
      and "layout" not in S.NO_CHART_WIDE
      and "a column of its own" in S.NO_CHART_WIDE
      and S.chart_specs(S.summarize(src, [pt], summary=S.S_ALL), S.L_LONG, None, [pt])[0] == []
      and "nothing to chart over time" in S.chart_specs(S.summarize(src, [pt], summary=S.S_ALL), S.L_LONG, None, [pt])[1])


class FakeTable(object):
    def __init__(self, source):
        self.dataSource = source


ta, tb = FakeTable(r"D:\Work\Climate.gdb\Sites_PRISM"), FakeTable(r"D:\Work\tables\sites.dbf")
check("the table of a run is found in the map by its data, whatever the case or the slashes, a dBASE table with or without .dbf",
      S.find_table([ta, tb], "d:/work/climate.gdb/sites_prism") is ta and S.find_table([ta, tb], r"D:\Work\tables\sites") is tb
      and S.find_table([ta, tb], r"D:\Work\tables\SITES.DBF") is tb and S.find_table([ta, tb], r"D:\Work\tables\other.dbf") is None
      and S.find_table([ta, tb], "") is None)
src.close()

# days
days_2 = [datetime.date(2020, 1, 1) + datetime.timedelta(days=i) for i in range(150)]
DP = np.stack([1.0 + 0.01 * k + 0 * RR for k in range(150)]).astype("float32")
ncd = os.path.join(work, "days.nc")
make_nc(ncd, days_2, P.STEP_DAILY, {"ppt": DP, "tmax": DP * 2})
srcd = S.open_source([ncd])
res = S.summarize(srcd, [pt], summary=S.S_MONTH, date_to="2020-02-28")
check("days into months: January has all its 31 days, February lacks its last and is left out",
      [r_.label for r_ in res["rows"]] == ["2020-01"] and res["left_out"]["ppt"] == ["2020-02"]
      and abs(res["values"]["ppt"]["mean"][0, 0] - float(DP[:31, 3, 2].sum())) < 1e-4
      and abs(res["values"]["tmax"]["mean"][0, 0] - 2 * float(DP[:31, 3, 2].mean())) < 1e-5)
srcd.close()

# ==========================================================================================================
#  D. PRISM grids in folders, under PRISM's own names
# ==========================================================================================================
check("PRISM's names: the old and the new",
      S.parse_name("PRISM_ppt_stable_4kmD2_20110101_bil") == ("ppt", datetime.date(2011, 1, 1), P.STEP_DAILY, P.RES_4KM, "stable")
      and S.parse_name("PRISM_tmean_provisional_4kmM3_202407_bil") == ("tmean", datetime.date(2024, 7, 1), M, P.RES_4KM, "provisional")
      and S.parse_name("prism_ppt_us_30s_201901") == ("ppt", datetime.date(2019, 1, 1), M, P.RES_800M, None)
      and S.parse_name("PRISM_tmax_stable_800mM3_1999_bil") == ("tmax", datetime.date(1999, 1, 1), P.STEP_ANNUAL, P.RES_800M, "stable")
      and S.parse_name("prism_vpdmax_us_25m_20240229") == ("vpdmax", datetime.date(2024, 2, 29), P.STEP_DAILY, P.RES_4KM, None))
check("names that are not grids this tool summarizes",
      S.parse_name("PRISM_ppt_30yr_normal_4kmM4_01_bil") is None and S.parse_name("PRISM_rain_stable_4kmD2_20110101_bil") is None
      and S.parse_name("prism_ppt_us_30s_20190231") is None and S.parse_name("elevation") is None)


def write_grid(path, arr, driver, west=None, north=None, nodata=P.FILL, cell=None):
    cell = cell or WIN.cell
    d = gdal.GetDriverByName(driver).Create(path, arr.shape[1], arr.shape[0], 1, gdal.GDT_Float32)
    d.SetGeoTransform((WIN.west if west is None else west, cell, 0, WIN.north if north is None else north, 0, -cell))
    sr = osr.SpatialReference()
    sr.ImportFromEPSG(4269)
    d.SetProjection(sr.ExportToWkt())
    b = d.GetRasterBand(1)
    b.SetNoDataValue(nodata)
    b.WriteArray(arr)
    d.FlushCache()
    d = None


bil = os.path.join(work, "bil")
os.makedirs(os.path.join(bil, "deeper"))
for k, d in enumerate(months):
    token = "%04d%02d" % (d.year, d.month)
    write_grid(os.path.join(bil, "PRISM_ppt_stable_4kmM3_%s_bil.bil" % token), PPT[k], "EHdr")
    write_grid(os.path.join(bil, "deeper", "PRISM_tmean_stable_4kmM3_%s_bil.bil" % token), TMEAN[k], "EHdr")
srcb = S.open_source([bil])
check("a folder of BIL files, and a folder inside it: every grid found, by its name",
      srcb.codes == ["ppt", "tmean"] and srcb.dates("ppt") == months and srcb.time_step == M
      and srcb.resolution == P.RES_4KM and srcb.catalog.found == 72)
src = S.open_source([nc])
for label, kw in (("each month", {}), ("seasons with statistics", {"summary": S.S_SEASON, "statistics": [S.ST_MIN, S.ST_SD]}),
                  ("months across the years", {"across_years": True})):
    a = S.summarize(src, FEATS, **kw)
    b = S.summarize(srcb, FEATS, **kw)
    same = all(near(a["values"][c_][k_], b["values"][c_][k_], 1e-6) for c_ in a["values"] for k_ in a["values"][c_])
    check("the BIL files give the numbers the netCDF file gives: " + label, same and len(a["rows"]) == len(b["rows"]))

zips = os.path.join(work, "zips")
os.makedirs(zips)
for k, d in enumerate(months[:6]):
    stem = "prism_ppt_us_25m_%04d%02d" % (d.year, d.month)
    tif = os.path.join(work, stem + ".tif")
    write_grid(tif, PPT[k], "GTiff")
    with zipfile.ZipFile(os.path.join(zips, stem + ".zip"), "w") as z:
        z.write(tif, stem + ".tif")
        z.writestr(stem + ".info.txt", "made up")
    os.remove(tif)
srcz = S.open_source([zips])
a = S.summarize(src, FEATS, variables=["ppt"], date_from="2019-01-01", date_to="2019-06-30")
b = S.summarize(srcz, FEATS)
check("TIFF files inside zip files, as PRISM Climate Data keeps them: the same numbers",
      near(a["values"]["ppt"]["mean"], b["values"]["ppt"]["mean"], 1e-6) and len(b["rows"]) == 6)
check("a grid's name does not say whether it is provisional in PRISM's newer names",
      all(r_.provisional is None for r_ in b["rows"]))
check("a grid inside a zip file is counted as slow to read", srcz.cost() >= 0.2)
srcz.close()

# the same TIFF files loose (unzipped), three of them in a folder inside the folder
loose = os.path.join(work, "loose")
os.makedirs(os.path.join(loose, "by_year"))
for k, d in enumerate(months[:6]):
    stem = "prism_ppt_us_25m_%04d%02d" % (d.year, d.month)
    write_grid(os.path.join(loose, "by_year" if k >= 3 else "", stem + ".tif"), PPT[k], "GTiff")
srcl = S.open_source([loose])
b = S.summarize(srcl, FEATS)
check("TIFF files that are not in zip files: every grid found and the same numbers",
      srcl.catalog.found == 6 and srcl.dates("ppt") == months[:6] and len(b["rows"]) == 6
      and near(a["values"]["ppt"]["mean"], b["values"]["ppt"]["mean"], 1e-6))
check("a loose TIFF file is counted as quick to read, like a BIL file", srcl.cost() < 0.1
      and S.outline([loose], max_age=0).cost() < 0.1)
srcl.close()
shutil.copy(os.path.join(zips, "prism_ppt_us_25m_201901.zip"), loose)
cat = S.scan([loose], max_age=0)
kept = cat.kinds[(M, P.RES_4KM)]["ppt"][months[0]]
check("a TIFF file beside the zip file it came out of: the loose file is the one read",
      cat.found == 7 and cat.repeats == 1 and not kept.zipped and kept.path.lower().endswith(".tif")
      and not kept.path.startswith("/vsizip/"))

# the same grid twice, grids of another kind, grids that do not fit
mixed = os.path.join(work, "mixed")
os.makedirs(mixed)
write_grid(os.path.join(mixed, "PRISM_ppt_provisional_4kmM3_201901_bil.bil"), PPT[0] + 500, "EHdr")
write_grid(os.path.join(mixed, "PRISM_ppt_stable_4kmM3_201901_bil.bil"), PPT[0], "EHdr")
write_grid(os.path.join(mixed, "PRISM_ppt_stable_4kmD2_20190101_bil.bil"), PPT[0], "EHdr")
write_grid(os.path.join(mixed, "prism_notes_about_things.tif"), PPT[0], "GTiff")
cat = S.scan([mixed], max_age=0)
check("the same month twice: the stable grid is kept; a file that is not a grid is counted and left alone",
      cat.repeats == 1 and cat.strange == 1 and cat.kinds[(M, P.RES_4KM)]["ppt"][months[0]].how == "stable")
raises("months and days in one folder: one must be chosen", S.PrismError, lambda: S.open_source([mixed], max_age=0),
       "more than one time step")
srcm = S.open_source([mixed], time_step=P.STEP_DAILY, max_age=0)
check("with the time step chosen, the days are read", srcm.time_step == P.STEP_DAILY and len(srcm.dates("ppt")) == 1)
raises("a time step that is not there", S.PrismError, lambda: S.open_source([mixed], time_step=P.STEP_ANNUAL, max_age=0),
       "No annual grids")
check("a scan is used again for a few minutes", S.scan([mixed]) is S.scan([mixed]) and S.scan([mixed], max_age=0) is not cat)
empty = os.path.join(work, "empty")
os.makedirs(empty)
raises("a folder with no PRISM grid", S.PrismError, lambda: S.open_source([empty]), "No PRISM grid was found")
raises("a netCDF file together with a folder", S.PrismError, lambda: S.open_source([nc, bil]), "not both")
raises("nothing given", S.PrismError, lambda: S.open_source([]), "Give the PRISM data")
raises("a file that is not there", S.PrismError, lambda: S.open_source([os.path.join(work, "no.nc")]), "no file")


# what a raster layer says of its netCDF file, in the forms ArcGIS Pro 3.8.1 writes (seen 1 December 2026)
def same(a, b):
    return a is not None and os.path.samefile(a, b)


amp = os.path.join(work, "R&D grids")
os.makedirs(amp)
nc2 = os.path.join(amp, "made_up.nc")
shutil.copy(nc, nc2)
one_tif = os.path.join(loose, "prism_ppt_us_25m_201901.tif")
whole = ("<XmlRasterDataset><Values><AnyType xsi:type='xs:string'>%s</AnyType><AnyType>ppt</AnyType></Values>"
         "</XmlRasterDataset>" % nc)
apart = ("<DataConnections><CIMDataConnection><WorkspaceConnectionString>DATABASE=%s</WorkspaceConnectionString>"
         "<WorkspaceFactory>Raster</WorkspaceFactory><Dataset>made_up.nc</Dataset></CIMDataConnection></DataConnections>")
keyed = ("<WorkspaceName><ConnectionProperties><PropertySetProperty><Key>DATABASE</Key><Value xsi:type='xs:string'>%s"
         "</Value></PropertySetProperty></ConnectionProperties></WorkspaceName><Name>made_up.nc</Name>"
         "<NameString>RASTER: Workspace = %s; RasterDataset = made_up.nc;</NameString>")
check("a layer's netCDF file, named whole inside the description of its dataset", same(S.netcdf_in_texts(["", None, whole]), nc))
check("named with the folder in one place and the file's name in another", same(S.netcdf_in_texts([apart % work]), nc))
check("named with the folder as a property that has a key", same(S.netcdf_in_texts([keyed % (work, work)]), nc))
check("a folder written with &amp; for its ampersand", same(S.netcdf_in_texts([apart % amp.replace("&", "&amp;")]), nc2))
check("the file with a layer's own name after it, and the file given as a database",
      same(S.netcdf_in_texts([os.path.join(nc, "ppt_layer")]), nc) and same(S.netcdf_in_texts(["DATABASE=" + nc]), nc))
check("two different files are not a layer of one file; a file that is gone is none; a TIFF file is none",
      S.netcdf_in_texts([whole, apart % amp.replace("&", "&amp;")]) is None
      and S.netcdf_in_texts([os.path.join(work, "gone.nc"), apart % os.path.join(work, "no_such_folder")]) is None
      and S.netcdf_in_texts([one_tif, "DATABASE=" + loose]) is None)
paths, notes = S.data_paths("'%s';%s;%s" % (loose, zips, loose))
check("PRISM data given as paths stay as they are, a path given twice counts once",
      paths == [loose, zips] and notes == [] and S.data_paths([loose])[0] == [loose] and S.data_paths(None) == ([], []))
raises("one TIFF file given as the PRISM data: told to give its folder", S.PrismError,
       lambda: S.open_source([one_tif], max_age=0), "is one file")

cut = os.path.join(work, "cut")
os.makedirs(cut)
write_grid(os.path.join(cut, "PRISM_ppt_stable_4kmM3_201901_bil.bil"), PPT[0], "EHdr")
write_grid(os.path.join(cut, "PRISM_ppt_stable_4kmM3_201902_bil.bil"), PPT[1][1:7, 4:9], "EHdr",
           west=WIN.west + 4 * WIN.cell, north=WIN.north - 1 * WIN.cell)
srcc = S.open_source([cut], max_age=0)
b = S.summarize(srcc, [pt, poly], variables=["ppt"])
check("a grid cut smaller than the others: its cells where it has them, no data where it has none",
      np.isnan(b["values"]["ppt"]["mean"][0, 1]) and abs(b["values"]["ppt"]["mean"][1, 1] - want_ppt[1]) < 1e-4
      and abs(b["values"]["ppt"]["mean"][0, 0] - float(PPT[0, 3, 2])) < 1e-4)
srcc.close()
for name, kw, has in (("shifted", {"west": WIN.west + 0.4 * WIN.cell}, "do not line up"),
                      ("coarse", {"cell": WIN.cell * 2}, "another size")):
    bad = os.path.join(work, name)
    os.makedirs(bad)
    write_grid(os.path.join(bad, "PRISM_ppt_stable_4kmM3_201901_bil.bil"), PPT[0], "EHdr")
    write_grid(os.path.join(bad, "PRISM_ppt_stable_4kmM3_201902_bil.bil"), PPT[1], "EHdr", **kw)
    sb = S.open_source([bad], max_age=0)
    raises("a grid whose cells are %s" % name, S.PrismError, lambda: S.summarize(sb, [pt]), has)

# ==========================================================================================================
#  E. with ArcGIS: a geodatabase of rasters, feature classes, the table
# ==========================================================================================================
import arcpy  # noqa: E402

arcpy.env.overwriteOutput = True
gdb = os.path.join(work, "scratch.gdb")
arcpy.management.CreateFileGDB(work, "scratch.gdb")
nad83 = arcpy.SpatialReference(4269)
utm = arcpy.SpatialReference(26912)
rasters = os.path.join(work, "rasters.gdb")
arcpy.management.CreateFileGDB(work, "rasters.gdb")
for k in range(4):
    for code, arr in (("ppt", PPT), ("tmean", TMEAN)):
        a = arr[k].astype("float32")
        ras = arcpy.NumPyArrayToRaster(a, arcpy.Point(WIN.west, WIN.south), WIN.cell, WIN.cell, P.FILL)
        name = os.path.join(rasters, "PRISM_%s_stable_4kmM3_%04d%02d_bil" % (code, months[k].year, months[k].month))
        ras.save(name)
        arcpy.management.DefineProjection(name, nad83)
arcpy.management.CopyRaster(os.path.join(rasters, "PRISM_ppt_stable_4kmM3_201901_bil"), os.path.join(rasters, "my_own_name"))
check("a geodatabase's rasters are listed from its own catalog",
      sorted(S.geodatabase_rasters(rasters))[0] == "PRISM_ppt_stable_4kmM3_201901_bil" and len(S.geodatabase_rasters(rasters)) == 9)
srcg = S.open_source([rasters], max_age=0)
check("a geodatabase of PRISM rasters: found by their names, one of another name left alone",
      srcg.codes == ["ppt", "tmean"] and srcg.dates("tmean") == months[:4] and srcg.catalog.strange == 1
      # the grids are parts of PRISM's whole-country grid, which is the lattice of the run
      and abs(srcg.lattice.west - P.WEST) < 1e-9 and (srcg.lattice.rows, srcg.lattice.cols) == (621, 1405))
a = S.summarize(src, FEATS, date_from="2019-01-01", date_to="2019-04-30", statistics=[S.ST_MAX])
b = S.summarize(srcg, FEATS, statistics=[S.ST_MAX])
check("the geodatabase's rasters give the numbers the netCDF file gives",
      all(near(a["values"][c_][k_], b["values"][c_][k_], 1e-6) for c_ in a["values"] for k_ in a["values"][c_]))
both_src = S.open_source([rasters, zips], max_age=0)
check("a geodatabase and a folder together make one set of grids",
      len(both_src.dates("ppt")) == 6 and len(both_src.dates("tmean")) == 4 and both_src.catalog.repeats == 4)
b = S.summarize(both_src, [pt])
check("a variable with fewer months than another has no value in the months it lacks",
      len(b["rows"]) == 6 and np.isnan(b["values"]["tmean"]["mean"][0, 5])
      and abs(b["values"]["ppt"]["mean"][0, 5] - float(PPT[5, 3, 2])) < 1e-4)

# feature classes: points in UTM, a polygon with a true curve and a hole, a line in UTM
pts = os.path.join(gdb, "pts_utm")
arcpy.management.CreateFeatureclass(gdb, "pts_utm", "POINT", spatial_reference=utm)
arcpy.management.AddFields(pts, [["Name", "TEXT", "", 20, "", ""], ["Site_No", "LONG", "", "", "", ""]])
want_cells = [(3, 2), (0, 0), (8, 11), (5, 9)]
with arcpy.da.InsertCursor(pts, ["SHAPE@", "Name", "Site_No"]) as cur:
    for i, (rw, cl) in enumerate(want_cells):
        g = arcpy.PointGeometry(arcpy.Point(lon(cl) + 0.1 * LT.cell, lat(rw) + 0.1 * LT.cell), nad83).projectAs(utm)
        cur.insertRow([g, "site %d" % i, 100 + i])
feats, kind, words = S.read_features(pts, "Name", LT)
got = [tuple(int(v[0]) for v in S.feature_cells(f, LT)[:2]) for f in feats]
check("points in UTM coordinates fall in the right cells", kind == "point" and got == want_cells and feats[2].ident == "site 2"
      and words == "4 points", (got, words))
lyr = arcpy.management.MakeFeatureLayer(pts, "pts_sel", "Site_No >= 101").getOutput(0)
arcpy.management.SelectLayerByAttribute(lyr, "NEW_SELECTION", "Site_No <= 102")
feats, kind, words = S.read_features(lyr, "Site_No", LT)
check("a layer's definition query and its selection are both honored", [f.ident for f in feats] == [101, 102])

polys = os.path.join(gdb, "polys")
arcpy.management.CreateFeatureclass(gdb, "polys", "POLYGON", spatial_reference=nad83)
arcpy.management.AddField(polys, "Name", "TEXT", field_length=20)
center = arcpy.PointGeometry(arcpy.Point(lon(5) + 0.03, lat(4) - 0.02), nad83)
circle = center.buffer(0.118)                                 # a true curve in a geodatabase
ring_out = arcpy.Array([arcpy.Point(lon(1) - 0.01, lat(1) + 0.01), arcpy.Point(lon(9) + 0.01, lat(1) + 0.012),
                        arcpy.Point(lon(9) + 0.012, lat(7) - 0.01), arcpy.Point(lon(1) - 0.012, lat(7) - 0.011)])
ring_in = arcpy.Array([arcpy.Point(lon(3) - 0.01, lat(3) + 0.01), arcpy.Point(lon(3) - 0.012, lat(5) - 0.01),
                       arcpy.Point(lon(6) + 0.01, lat(5) - 0.011), arcpy.Point(lon(6) + 0.011, lat(3) + 0.012)])
holed = arcpy.Polygon(arcpy.Array([arcpy.Array(list(ring_out) + [ring_out[0], None] + list(ring_in) + [ring_in[0]])]), nad83)
small = arcpy.Polygon(arcpy.Array([arcpy.Point(lon(2) + 0.004, lat(2) + 0.004), arcpy.Point(lon(2) + 0.012, lat(2) + 0.004),
                                   arcpy.Point(lon(2) + 0.012, lat(2) + 0.012)]), nad83)
with arcpy.da.InsertCursor(polys, ["SHAPE@", "Name"]) as cur:
    for g, nm in ((circle, "circle"), (holed, "holed"), (small, "small")):
        cur.insertRow([g, nm])
with arcpy.da.SearchCursor(polys, ["SHAPE@", "Name"]) as cur:
    stored = {nm: g for g, nm in cur}
feats, kind, words = S.read_features(polys, "Name", LT)
for f in feats:
    rws, cls, wts, how = S.feature_cells(f, LT)
    g = stored[f.ident]
    by_arcgis = set((i, j) for i in range(ROWS) for j in range(COLS)
                    if g.contains(arcpy.PointGeometry(arcpy.Point(lon(j), lat(i)), nad83)))
    if f.ident == "small":
        check("a polygon smaller than a cell is given the cell it lies in", how == "touched" and list(zip(rws, cls)) == [(2, 2)])
    else:
        check("the cells of the %s polygon are the cells whose centers ArcGIS finds inside it%s" % (
            f.ident, " (a true curve)" if f.ident == "circle" else " (a hole)"),
            set(zip(rws.tolist(), cls.tolist())) == by_arcgis and len(by_arcgis) > 10, (len(rws), len(by_arcgis)))
check("the circle was a true curve in the geodatabase", bool(stored["circle"].hasCurves))

lines = os.path.join(gdb, "lines_utm")
arcpy.management.CreateFeatureclass(gdb, "lines_utm", "POLYLINE", spatial_reference=utm)
geo_line = arcpy.Polyline(arcpy.Array([arcpy.Point(lon(0) + 0.01, lat(8) + 0.01), arcpy.Point(lon(6), lat(2) - 0.013),
                                       arcpy.Point(lon(11) - 0.01, lat(5))]), nad83)
with arcpy.da.InsertCursor(lines, ["SHAPE@"]) as cur:
    cur.insertRow([geo_line.projectAs(utm)])
feats, kind, words = S.read_features(lines, None, LT)
rws, cls, wts, how = S.feature_cells(feats[0], LT)
with arcpy.da.SearchCursor(lines, ["SHAPE@"]) as cur:
    true_len = [g.getLength("GEODESIC", "METERS") for (g,) in cur][0]
check("a line in UTM coordinates: the lengths in its cells add up to ArcGIS's geodesic length, to a part in 100,000",
      kind == "line" and abs(wts.sum() - true_len) < 1e-5 * true_len, (wts.sum(), true_len))


class Msgs(object):
    def __init__(self):
        self.info, self.warn = [], []

    def addMessage(self, t):
        self.info.append(t)

    def addWarningMessage(self, t):
        self.warn.append(t)

    def addErrorMessage(self, t):
        self.warn.append("ERROR " + t)


def table_rows(path):
    names = [f.name for f in arcpy.ListFields(path) if f.type not in ("OID",)]
    with arcpy.da.SearchCursor(path, names) as cur:
        return names, [list(r_) for r_ in cur]


m = Msgs()
out = os.path.join(gdb, "summary_long")
res = S.run(pts, [nc], out, id_field="Name", summary=S.S_YEAR, messages=m, layer_name="pts_utm")
names, rows = table_rows(out)
check("the tool's run on points: a table with a row for each point and year",
      names == ["Feat_OID", "Name", "Period", "Start_Date", "End_Date", "Year", "N_Steps", "N_Expected", "N_Provis",
                "ppt", "ppt_n", "tmean", "tmean_n"] and len(rows) == 12 and res["written"] == 12, names)
check("the table's counts of time steps of each variable are whole numbers, 12 in every row",
      [f.type for f in arcpy.ListFields(out) if f.name in ("ppt_n", "tmean_n")] == ["Integer", "Integer"]
      and all(r_[names.index("ppt_n")] == 12 and r_[names.index("tmean_n")] == 12 for r_ in rows),
      [f.type for f in arcpy.ListFields(out) if f.name in ("ppt_n", "tmean_n")])
row = [r_ for r_ in rows if r_[1] == "site 0" and r_[2] == "2020"][0]
check("with the numbers of the point's cell", abs(row[9] - float(PPT[12:24, 3, 2].sum())) < 1e-3
      and row[3] == datetime.datetime(2020, 1, 1) and row[4] == datetime.datetime(2020, 12, 31) and row[6:9] == [12, 12, 0])
check("the messages say what was read, how the numbers were made and what was written",
      any("PRISM data:" in t for t in m.info) and any("Features: 4 points of pts_utm" in t for t in m.info)
      and any("the cell it lies in" in t for t in m.info) and any("12 row(s)" in t for t in m.info)
      and any("cited" in t for t in m.info) and not m.warn, m.warn)
md = arcpy.metadata.Metadata(out)
check("the table's metadata says how it was made and how the numbers were made",
      S.TOOL in (md.summary or "") and "the cell it lies in" in (md.description or "")
      and "very long-term trends" in (md.description or ""))
ix = sorted(i_.fields[0].name for i_ in arcpy.ListIndexes(out) if len(i_.fields) == 1 and i_.fields[0].type != "OID")
check("the table has an attribute index on the object IDs' column and on the field that names the features "
      "(Jeff, 9 December 2026), and the run says so",
      ix == ["Feat_OID", "Name"] and res["indexed"] == ["Feat_OID", "Name"]
      and any("Feat_OID and Name have attribute indexes" in t for t in m.info), (ix, res.get("indexed")))

# --- features WITH A JOIN (Jeff, 23 December 2026): the field is taken as the layer has it (pts_utm.Name, which
#     is what the dialog's list gives) or by its plain name, and the copied column takes the field's own name
jn_ = arcpy.management.CreateTable(gdb, "pt_join_notes")[0]
arcpy.management.AddFields(jn_, [["Name", "TEXT", "", 20], ["Note", "TEXT", "", 20]])
with arcpy.da.InsertCursor(jn_, ["Name", "Note"]) as c_:
    for r_ in arcpy.da.SearchCursor(pts, ["Name"]):
        c_.insertRow((r_[0], "note of " + str(r_[0])))
arcpy.management.MakeFeatureLayer(pts, "sum_pts_join")
arcpy.management.AddJoin("sum_pts_join", "Name", jn_, "Name", "KEEP_ALL")
own_ = [f.name for f in arcpy.ListFields("sum_pts_join") if f.name.lower() == "pts_utm.name"]
check("features with a join: the copied column takes the field's own name, without the table that the join "
      "puts in front, whether the field is given as the layer has it or by its plain name",
      len(own_) == 1 and S._id_plan("sum_pts_join", own_[0], os.path.join(gdb, "x"), False)[:2] == ["Name", "TEXT"]
      and S._id_plan("sum_pts_join", "Name", os.path.join(work, "x.dbf"), True)[0] == "Name"
      and S._id_plan("sum_pts_join", own_[0], os.path.join(gdb, "x"), False)[3] == "Name"
      and S._id_plan("sum_pts_join", "pt_join_notes.Note", os.path.join(work, "x.dbf"), True)[0] == "Note"
      and S._id_plan("sum_pts_join", "Note", os.path.join(gdb, "x"), False)[0] == "Note"
      and S._id_plan(pts, "Name", os.path.join(gdb, "x"), False)[:2] == ["Name", "TEXT"],
      (own_, S._id_plan("sum_pts_join", own_[0], os.path.join(gdb, "x"), False) if own_ else None))
for given_, tag_ in ((own_[0], "as the layer has it"), ("Name", "by its plain name")):
    out_j = os.path.join(gdb, "joined_" + tag_.split()[0])
    S.run("sum_pts_join", [nc], out_j, id_field=given_, summary=S.S_YEAR, messages=Msgs())
    check("a run on features with a join, the field given %s: the table of the run without the join" % tag_,
          list(table_rows(out_j)) == [names, rows], table_rows(out_j)[0])
raises("features with a join: a field that neither table has is named in the refusal", S.PrismError,
       lambda: S.read_features("sum_pts_join", "Nope", LT), "no field named Nope")

folder_out = os.path.join(work, "tables")
os.makedirs(folder_out)
m = Msgs()
res = S.run(polys, [nc], os.path.join(folder_out, "by_polygon"), id_field="Name", summary=S.S_SEASON,
            statistics=[S.ST_MIN, S.ST_MAX, S.ST_SD, S.ST_COUNT], messages=m)
check("a table in a folder is a dBASE table", res["table"].lower().endswith("by_polygon.dbf") and os.path.isfile(res["table"]))
check("and has its two indexes, each in a file beside it",
      res["indexed"] == ["Feat_OID", "Name"] and os.path.isfile(os.path.join(folder_out, "by_polygon.Feat_OID.atx"))
      and os.path.isfile(os.path.join(folder_out, "by_polygon.Name.atx")),
      (res.get("indexed"), sorted(os.listdir(folder_out))))
md = arcpy.metadata.Metadata(res["table"])
check("the metadata of a table of seasons says the names are the initials of the months, and which year DJF is",
      "initials of its months" in (md.description or "") and "December, January and February" in (md.description or "")
      and "2020 DJF runs from December 2019" in (md.description or ""), (md.description or "")[-700:])
names, rows = table_rows(res["table"])
check("its columns have ten letters at most", all(len(n) <= 10 for n in names) and "tmean_sd" in names and "N_Cells" in names, names)
check("the messages say the small polygon was summarized by the cell it lies in, and that -999 stands for no value",
      any("hold no cell center" in t for t in m.info) and any("-999" in t for t in m.info))

m = Msgs()
out = os.path.join(gdb, "summary_wide")
res = S.run(pts, [nc], out, id_field="Site_No", summary=S.S_WATER, layout=S.L_WIDE, point_method=S.PT_BILINEAR, messages=m)
names, rows = table_rows(out)
check("a row for each point, a column for each variable and water year",
      names == ["Feat_OID", "Site_No", "ppt_WY2020", "ppt_WY2021", "tmean_WY2020", "tmean_WY2021"] and len(rows) == 4
      and [r_[1] for r_ in rows] == [100, 101, 102, 103], names)
m = Msgs()
res = S.run(pts, [nc], os.path.join(folder_out, "wide.dbf"), layout=S.L_WIDE, summary=S.S_YEAR, messages=m)
names, rows = table_rows(res["table"])
check("the wide layout in a dBASE table", names == ["Feat_OID", "PP_2019", "PP_2020", "PP_2021", "TM_2019", "TM_2020", "TM_2021"], names)
raises("the wide layout with more columns than a dBASE table holds", S.PrismError,
       lambda: S.run(pts, [ncd], os.path.join(folder_out, "too_wide.dbf"), layout=S.L_WIDE,
                     messages=Msgs()), "dBASE table holds 255")
check("and nothing is left behind", not os.path.isfile(os.path.join(folder_out, "too_wide.dbf")))

far_fc = os.path.join(gdb, "far_pts")
arcpy.management.CreateFeatureclass(gdb, "far_pts", "POINT", spatial_reference=nad83)
with arcpy.da.InsertCursor(far_fc, ["SHAPE@XY"]) as cur:
    cur.insertRow([(-90.0, 30.0)])
    cur.insertRow([(lon(4), lat(6))])              # the cell with no data is (4, 6): this is another cell
    cur.insertRow([(lon(HOLE[1]), lat(HOLE[0]))])
m = Msgs()
res = S.run(far_fc, [nc], os.path.join(gdb, "far_out"), summary=S.S_ALL, messages=m)
names, rows = table_rows(os.path.join(gdb, "far_out"))
v_ = names.index("tmean")
check("a point outside the data, and a point on a cell with no data: rows with NULL, and a warning",
      len(rows) == 3 and rows[0][v_] is None and rows[2][v_] is None and rows[1][v_] is not None
      and any("outside the PRISM data" in t for t in m.warn), (rows, m.warn))
check("their counts of time steps are numbers all the same: the 36 months that were read",
      [r_[names.index("tmean_n")] for r_ in rows] == [36, 36, 36] and [r_[names.index("ppt_n")] for r_ in rows] == [36] * 3,
      [r_[names.index("tmean_n")] for r_ in rows])
res = S.run(far_fc, [nc], os.path.join(folder_out, "far_out.dbf"), summary=S.S_ALL, messages=Msgs())
names, rows = table_rows(res["table"])
v_ = names.index("tmean")
check("in a dBASE table the same two have -999", rows[0][v_] == -999 and rows[2][v_] == -999 and rows[1][v_] > 0)
check("and the counts of time steps are never -999 there: they are counts, 36 in each row",
      [r_[names.index("tmean_n")] for r_ in rows] == [36, 36, 36], [r_[names.index("tmean_n")] for r_ in rows])
m = Msgs()
res = S.run(pts, [rasters], os.path.join(gdb, "from_gdb"), id_field="OBJECTID", across_years=True, messages=m)
names, rows = table_rows(os.path.join(gdb, "from_gdb"))
check("from a geodatabase of rasters, across the years, with the object ID as the field: its own column name",
      names[:3] == ["Feat_OID", "Feat_ID", "Period"] and len(rows) == 16 and rows[0][2] == "January", names)
check("and the messages say one raster had another name", any("do not carry a name PRISM gives" in t for t in m.info))
src.close()
srcb.close()

# ==========================================================================================================
#  F. the tool in the toolbox: its dialog pass by pass, and runs through arcpy (from a COPY of the toolbox)
# ==========================================================================================================
import importlib.machinery  # noqa: E402
import importlib.util  # noqa: E402

copy_dir = os.path.join(work, "Toolboxes_copy")
shutil.copytree(TOOLBOXES, copy_dir, ignore=shutil.ignore_patterns("__pycache__"))
pyt_copy = os.path.join(copy_dir, "JennessEnterprisesTools.pyt")
loader = importlib.machinery.SourceFileLoader("jenness_pyt_copy", pyt_copy)
spec = importlib.util.spec_from_loader("jenness_pyt_copy", loader)
pyt = importlib.util.module_from_spec(spec)
loader.exec_module(pyt)
tool = pyt.SummarizePRISMData()
real = tool.getParameterInfo()
check("the tool's parameters, in the order a script gives them",
      [p.name for p in real] == ["in_features", "id_field", "prism_data", "time_step", "resolution", "variables",
                                 "date_from", "date_to", "summarize_by", "first_month", "last_month", "across_years",
                                 "keep_incomplete", "layout", "point_method", "statistics", "out_table", "open_chart",
                                 "rows_written"],
      [p.name for p in real])
check("the tool is in the toolbox's list, in the Ecological Analysis toolset",
      pyt.SummarizePRISMData in pyt.Toolbox().tools and tool.category == "Ecological Analysis Tools"
      and tool.label == S.TOOL)
check("its help page is named", pyt._HELP_PAGES.get("SummarizePRISMData") == "ecological-analysis/summarize-prism-data-for-features.html")


class Filter(object):
    def __init__(self):
        self.list, self.type = [], ""


class Box(object):
    """A parameter of the dialog: what the tool's validation reads and writes, and the flags ArcGIS Pro keeps."""

    def __init__(self, name, value=None, real=None):
        self.name, self.value = name, value
        self.hasBeenValidated, self.altered, self.enabled = True, False, True
        self.derived = False         # True: ArcGIS SAYS a model hands the value over from another tool's output
        self.in_model = False        # True: a model does hand it over (ArcGIS did not say so in Jeff's model)
        self.filter = Filter()
        self.error = self.warning = None
        # what the real parameter says of itself, in the real class's own words
        self.direction = getattr(real, "direction", "Input")
        self.parameterType = getattr(real, "parameterType", "Optional")
        self.datatype = getattr(real, "datatype", "String")

    @property
    def values(self):
        return self.value if isinstance(self.value, list) else None if self.value in (None, "") else [self.value]

    @values.setter
    def values(self, v):
        self.value = list(v) if v else None

    @property
    def valueAsText(self):
        if self.value in (None, "", []):
            return None
        return ";".join(str(v) for v in self.value) if isinstance(self.value, list) else str(self.value)

    def isInputValueDerived(self):
        """A METHOD, as on arcpy.Parameter (taken for a property it is always true)."""
        return self.derived

    def setErrorMessage(self, text):
        self.error, self.warning = text, None

    def setWarningMessage(self, text):
        self.error, self.warning = None, text

    def hasError(self):
        """A METHOD too, as on arcpy.Parameter."""
        return self.error is not None

    def hasWarning(self):
        return self.warning is not None


class Dialog(object):
    def __init__(self):
        self.tool = pyt.SummarizePRISMData()
        self.boxes = [Box(p.name, p.value, p) for p in self.tool.getParameterInfo()]
        self.b = {b.name: b for b in self.boxes}

    def opened(self, **given):
        for name, value in given.items():
            self.b[name].value, self.b[name].altered = value, True
        for b in self.boxes:
            b.hasBeenValidated = False
        self.tool.updateParameters(self.boxes)
        for b in self.boxes:
            b.hasBeenValidated = True
        return self

    def sets(self, name, value):
        box = self.b[name]
        box.value, box.altered, box.hasBeenValidated = value, value not in (None, "", []), False
        self.tool.updateParameters(self.boxes)
        box.hasBeenValidated = True
        return self

    def messages(self):
        for b in self.boxes:
            b.error = b.warning = None
        # ArcGIS's own check comes first. Outside a model it refuses PRISM data that it cannot find (measured
        # 2 December 2026: ERROR 000732 for a file, a folder and a geodatabase that are not on disk; one raster
        # of a geodatabase is no file on disk and yet is found, and passes); in a model it lets through what
        # an earlier step will write.
        data = self.b["prism_data"]
        gone = [p_ for p_ in (data.values or []) if isinstance(p_, str) and not arcpy.Exists(p_)]
        if gone and not (data.in_model or data.derived):
            data.error = "ERROR 000732: PRISM data: Dataset %s does not exist or is not supported" % gone[0]
        self.tool.updateMessages(self.boxes)
        return {b.name: b.error for b in self.boxes if b.error}, {b.name: b.warning for b in self.boxes if b.warning}


arcpy.env.workspace = gdb
ppt_label, tmean_label = P.BY_CODE["ppt"].label, P.BY_CODE["tmean"].label
d = Dialog().opened()
check("the dialog opens with nothing chosen and nothing to say but what is missing",
      not d.b["time_step"].enabled and not d.b["first_month"].enabled and d.b["summarize_by"].value == S.S_EACH)
d.sets("in_features", pts)
check("choosing point features suggests a table named after them, and offers the value at a point",
      os.path.basename(d.b["out_table"].valueAsText or "") == "pts_utm_PRISM" and d.b["point_method"].enabled
      and not d.b["statistics"].enabled, d.b["out_table"].valueAsText)
d.sets("prism_data", [nc])
check("before any PRISM data are chosen the list of variables is PRISM's nine",
      Dialog().opened().b["variables"].filter.list == list(P.LABELS) and len(P.LABELS) == 9)
check("choosing the PRISM data cuts the list of variables to those the data hold (Jeff, 1 December 2026)",
      d.b["variables"].filter.list == [ppt_label, tmean_label], d.b["variables"].filter.list)
check("choosing the PRISM data fills in its variables and its first and last days",
      d.b["variables"].value == [ppt_label, tmean_label] and d.b["date_from"].value == datetime.datetime(2019, 1, 1)
      and d.b["date_to"].value == datetime.datetime(2021, 12, 31) and not d.b["time_step"].enabled,
      (d.b["variables"].value, d.b["date_from"].value, d.b["date_to"].value))
errs, warns = d.messages()
check("and the dialog has no complaint", errs == {} and warns == {}, (errs, warns))
d.sets("summarize_by", S.S_OWN)
errs, warns = d.messages()
check("a season of one's own asks for its two months", d.b["first_month"].enabled and d.b["last_month"].enabled
      and set(errs) == {"first_month", "last_month"}, errs)
d.sets("first_month", "November").sets("last_month", "March")
errs, warns = d.messages()
check("with the months chosen it is content, and warns of the seasons at the ends that lack months",
      errs == {} and "lack some of their time steps" in (warns.get("keep_incomplete") or ""), (errs, warns))
d.sets("summarize_by", S.S_WATER).sets("date_to", datetime.datetime(2019, 6, 30))
errs, warns = d.messages()
check("a span that holds no whole water year: an error that says what to do",
      "Keep periods" in (errs.get("summarize_by") or "") and not d.b["last_month"].enabled, errs)
d.sets("keep_incomplete", True)
check("and none when the periods that lack time steps are kept", d.messages()[0] == {})
d.sets("summarize_by", S.S_ALL)
check("the whole span cannot be averaged across the years", not d.b["across_years"].enabled)
d.sets("prism_data", [ncd]).sets("layout", S.L_WIDE).sets("out_table", os.path.join(folder_out, "wide_days.dbf"))
d.sets("summarize_by", S.S_EACH)
errs, warns = d.messages()
check("300 columns for a dBASE table: an error on the layout", "dBASE table holds 255" in (errs.get("layout") or ""), errs)
d.sets("out_table", os.path.join(gdb, "wide_days"))
check("and none for a geodatabase table", d.messages()[0] == {})
d.sets("prism_data", [mixed])
errs, warns = d.messages()
check("a folder of months and days: the time step must be chosen, and the box for it is open",
      d.b["time_step"].enabled and d.b["time_step"].filter.list == [P.STEP_MONTHLY, P.STEP_DAILY]
      and "more than one time step" in (errs.get("time_step") or ""), (errs, d.b["time_step"].filter.list))
check("and while it is still to be chosen, only the variables those grids hold are offered and checked",
      d.b["variables"].filter.list == [ppt_label] and d.b["variables"].value == [ppt_label],
      (d.b["variables"].filter.list, d.b["variables"].value))
d.sets("time_step", P.STEP_DAILY)
check("with the days chosen: their variable and their one day",
      d.b["variables"].value == [ppt_label] and d.b["date_from"].value == datetime.datetime(2019, 1, 1)
      and d.b["date_to"].value == datetime.datetime(2019, 1, 1) and d.messages()[0] == {},
      (d.b["variables"].value, d.b["date_from"].value, d.messages()[0]))
d.sets("prism_data", [nc])
check("back to the netCDF file: the time step chosen for the folder is let go, so nothing is stuck",
      d.b["time_step"].value is None and not d.b["time_step"].enabled and d.messages()[0] == {}
      and d.b["variables"].value == [ppt_label, tmean_label], (d.b["time_step"].value, d.messages()[0]))
d.sets("prism_data", None)
check("with the PRISM data taken away again, the list of variables is PRISM's nine once more",
      d.b["variables"].filter.list == list(P.LABELS))
d.sets("prism_data", [nc])
d.sets("in_features", polys).sets("layout", S.L_LONG)
check("polygons: the statistics of cells are offered, the value at a point is not",
      d.b["statistics"].enabled and not d.b["point_method"].enabled)
d.sets("layout", S.L_WIDE)
check("and not in the layout with a row for each feature", not d.b["statistics"].enabled)
ann = os.path.join(work, "annual.nc")
years_ = [datetime.date(y, 1, 1) for y in range(2015, 2021)]
make_nc(ann, years_, P.STEP_ANNUAL, {"ppt": PPT[:6]})
d = Dialog().opened()
d.sets("summarize_by", S.S_SEASON).sets("prism_data", [ann])
check("annual grids: only the ways to summarize that years allow, and a season chosen before is let go",
      d.b["summarize_by"].filter.list == [S.S_EACH, S.S_YEAR, S.S_ALL] and d.b["summarize_by"].value == S.S_EACH
      and d.b["date_to"].value == datetime.datetime(2020, 12, 31))
d = Dialog().opened(in_features=pts, prism_data=[nc], date_from=datetime.datetime(2020, 3, 1), variables=["tmean"],
                    out_table=os.path.join(gdb, "given"))
check("a script's values are kept as given: its dates, its variables, its table",
      d.b["date_from"].value == datetime.datetime(2020, 3, 1) and d.b["date_to"].value is None
      and d.b["variables"].value == ["tmean"] and d.b["out_table"].value == os.path.join(gdb, "given"))

arcpy.ImportToolbox(pyt_copy)
out = os.path.join(gdb, "by_arcpy")
got = arcpy.jenness.SummarizePRISMData(in_features=pts, id_field="Name", prism_data=nc, summarize_by=S.S_YEAR,
                                       out_table=out)
names, rows = table_rows(out)
check("the tool run through arcpy: the table, and the count of its rows as a second output",
      got.getOutput(0) == out and int(got.getOutput(1)) == 12 and len(rows) == 12 and names[:3] == ["Feat_OID", "Name", "Period"],
      (got.getOutput(0), got.getOutput(1)))
check("its messages give the help page and the lines a script needs",
      "summarize-prism-data-for-features.html" in got.getMessages() and "arcpy.jenness.SummarizePRISMData" in got.getMessages())
try:
    arcpy.jenness.SummarizePRISMData(pts, None, nc, variables="ppt", out_table=os.path.join(gdb, "never0"))
    check("a variable is named as the dialog lists it, as in PRISM Climate Data", False, "a bare code was taken")
except arcpy.ExecuteError:
    check("a variable is named as the dialog lists it, as in PRISM Climate Data", ppt_label in arcpy.GetMessages(2))
got = arcpy.jenness.SummarizePRISMData(polys, "Name", [rasters, zips], None, None, ppt_label, None, None, S.S_ALL,
                                       None, None, False, False, S.L_LONG, None, [S.ST_MIN, S.ST_COUNT],
                                       os.path.join(folder_out, "positional"))
names, rows = table_rows(got.getOutput(0))
check("every parameter in order, a geodatabase and a folder as the PRISM data, a table in a folder",
      got.getOutput(0).lower().endswith("positional.dbf") and len(rows) == 3 and "ppt_min" in names and "N_Cells" in names,
      (got.getOutput(0), names))
try:
    arcpy.jenness.SummarizePRISMData(pts, None, ann, summarize_by=S.S_SEASON, out_table=os.path.join(gdb, "never"))
    check("annual grids by season through arcpy: refused", False, "it ran")
except arcpy.ExecuteError:
    check("annual grids by season through arcpy: refused", not arcpy.Exists(os.path.join(gdb, "never")))
try:
    arcpy.jenness.SummarizePRISMData(pts, None, mixed, out_table=os.path.join(gdb, "never2"))
    check("months and days through arcpy with none chosen: refused, with the reason", False, "it ran")
except arcpy.ExecuteError:
    check("months and days through arcpy with none chosen: refused, with the reason",
          "more than one time step" in arcpy.GetMessages(2), arcpy.GetMessages(2)[:200])
got = arcpy.jenness.SummarizePRISMData(pts, None, mixed, P.STEP_DAILY, out_table=os.path.join(gdb, "one_day"))
check("and with the days chosen it runs", int(got.getOutput(1)) == 4)
# the forms the help file's script examples use: dates as text, months by name, a list of statistics as text
out = os.path.join(gdb, "as_the_examples")
got = arcpy.jenness.SummarizePRISMData(
    in_features=polys, id_field="Name", prism_data=nc,
    variables="'%s';'%s'" % (ppt_label, tmean_label), date_from="2019-06-01", date_to="2021-05-31",
    summarize_by=S.S_OWN, first_month="November", last_month="March", across_years=True,
    statistics="'Lowest cell';'Highest cell'", out_table=out)
names, rows = table_rows(out)
check("dates as text, months by name and statistics as text, as the help file's examples give them",
      len(rows) == 3 and rows[0][2] == "November to March" and rows[0][4:7] == [2020, 2021, 2]
      and names[-14:] == ["ppt", "ppt_min", "ppt_max", "ppt_ylo", "ppt_yhi", "ppt_ysd", "ppt_yn", "tmean",
                          "tmean_min", "tmean_max", "tmean_ylo", "tmean_yhi", "tmean_ysd", "tmean_yn"],
      (names, rows[0][:8]))
at = {n_: k_ for k_, n_ in enumerate(names)}
check("and each variable's count of years is the two seasons of the dates, at every feature",
      [(r_[at["ppt_yn"]], r_[at["tmean_yn"]], r_[at["N_Years"]]) for r_ in rows] == [(2, 2, 2)] * 3,
      [(r_[at["ppt_yn"]], r_[at["tmean_yn"]]) for r_ in rows])
check("and in the table each feature's average lies from its lowest year to its highest, with a standard deviation",
      all(r_[at["ppt_ylo"]] <= r_[at["ppt"]] <= r_[at["ppt_yhi"]] and r_[at["ppt_ysd"]] > 0
          and r_[at["tmean_ylo"]] <= r_[at["tmean"]] <= r_[at["tmean_yhi"]] for r_ in rows),
      [r_[at["ppt_ylo"]:at["ppt_ysd"] + 1] for r_ in rows])
check("the run's messages say what the columns of the years are",
      "lowest value among those years" in got.getMessages() and "one less than the number of years" in got.getMessages())

# ==========================================================================================================
#  G. the PRISM data given as a raster layer of a map. Jeff, 1 December 2026: a layer that shows the netCDF
#     file, dragged into the box, was "not a folder or a file geodatabase".
# ==========================================================================================================
check("the tool's PRISM data may be a file, a geodatabase, a folder or a raster layer",
      real[2].datatype == ["File", "Workspace", "Folder", "Raster Layer"], real[2].datatype)
md_layer = arcpy.md.MakeMultidimensionalRasterLayer(nc, "made_up_ppt", ["ppt"]).getOutput(0)
check("a multidimensional layer of one variable, made as PRISM Climate Data makes its layers: its file is found",
      S.is_layer(md_layer) and same(S.layer_netcdf(md_layer), nc), (md_layer.dataSource, S.layer_netcdf(md_layer)))
nc_layer = arcpy.md.MakeNetCDFRasterLayer(nc, "tmean", "lon", "lat", "made_up_tmean_plain").getOutput(0)
check("a layer made by Make NetCDF Raster Layer: its file is found", same(S.layer_netcdf(nc_layer), nc),
      (nc_layer.dataSource, S.layer_netcdf(nc_layer)))
tif_layer = arcpy.management.MakeRasterLayer(one_tif, "one_grid").getOutput(0)
check("a layer of one TIFF grid shows no netCDF file", S.layer_netcdf(tif_layer) is None, S.layer_netcdf(tif_layer))
raises("and is refused in words that name the layer", S.PrismError, lambda: S.data_paths([tif_layer]), "The layer one_grid")
paths, notes = S.data_paths([md_layer, nc_layer])
check("two layers of one file are the file once, with a sentence for each layer",
      len(paths) == 1 and same(paths[0], nc) and len(notes) == 2 and "made_up_ppt" in notes[0]
      and "whatever the layer shows" in notes[1], (paths, notes))
raises("one raster of a geodatabase given as the PRISM data: told to give the geodatabase", S.PrismError,
       lambda: S.open_source([os.path.join(rasters, "PRISM_ppt_stable_4kmM3_201901_bil")], max_age=0), "Give the geodatabase")


class FakeMap(object):
    def __init__(self, layers):
        self.layers = layers

    def listLayers(self):
        return self.layers


class FakeLayer(object):
    def __init__(self, name, raster=True, group=None, uri=None):
        self.name, self.isRasterLayer, self.URI = name, raster, uri
        self.longName = group + "\\" + name if group else name


fa, fb, fc_ = FakeLayer("climate", raster=False), FakeLayer("climate", group="PRISM", uri="CIMPATH=map/climate.json"), FakeLayer("other")
check("a layer is found by its name, by its name in its group, or by its address in the project; a feature "
      "layer of the same name is passed over; the first map that has one wins",
      S.find_layer([FakeMap([fa, fb, fc_])], "climate") is fb and S.find_layer([FakeMap([fa, fb])], "PRISM\\climate") is fb
      and S.find_layer([FakeMap([fc_]), FakeMap([fb])], "cimpath=Map/climate.json") is fb
      and S.find_layer([FakeMap([fa, fc_])], "climate") is None and S.find_layer([FakeMap([fb])], "") is None)
check("a text that is not a path is looked up as a layer's name; a name of nothing is left for the engine to refuse",
      same(S.data_paths(["made_up_ppt"], lambda t: md_layer if t == "made_up_ppt" else None)[0][0], nc)
      and S.data_paths(["no_such_layer"], lambda t: None)[0] == ["no_such_layer"]
      and S.data_paths([loose], lambda t: md_layer)[0] == [loose])
d = Dialog().opened()
d.sets("in_features", pts).sets("prism_data", [md_layer])
errs, warns = d.messages()
check("the dialog, given the layer of one variable: the file's variables (both) and its dates, and no complaint",
      d.b["variables"].value == [ppt_label, tmean_label] and d.b["variables"].filter.list == [ppt_label, tmean_label]
      and d.b["date_from"].value == datetime.datetime(2019, 1, 1)
      and d.b["date_to"].value == datetime.datetime(2021, 12, 31) and errs == {}, (errs, d.b["variables"].value))
d.sets("prism_data", [tif_layer])
errs, warns = d.messages()
check("given a layer of one grid: an error on the PRISM data that names the layer",
      "The layer one_grid" in (errs.get("prism_data") or ""), errs)
out_file, out_layer, out_name = [os.path.join(gdb, n_) for n_ in ("from_file", "from_layer", "from_layer_name")]
arcpy.jenness.SummarizePRISMData(pts, "Name", nc, summarize_by=S.S_YEAR, out_table=out_file)
got = arcpy.jenness.SummarizePRISMData(pts, "Name", md_layer, summarize_by=S.S_YEAR, out_table=out_layer)
check("the tool run with the layer in place of the file: the same table, and a message that names the file read",
      table_rows(out_layer) == table_rows(out_file) and len(table_rows(out_layer)[1]) == 12
      and "The layer made_up_ppt shows" in got.getMessages() and "made_up.nc" in got.getMessages(), got.getMessages()[:400])
got = arcpy.jenness.SummarizePRISMData(pts, "Name", "made_up_tmean_plain", summarize_by=S.S_YEAR, out_table=out_name)
check("and with a layer's name as text", table_rows(out_name) == table_rows(out_file))
try:
    arcpy.jenness.SummarizePRISMData(pts, None, tif_layer, out_table=os.path.join(gdb, "never3"))
    check("a layer of one grid through arcpy: refused, the layer named", False, "it ran")
except arcpy.ExecuteError:
    check("a layer of one grid through arcpy: refused, the layer named",
          "The layer one_grid" in arcpy.GetMessages(2) and not arcpy.Exists(os.path.join(gdb, "never3")), arcpy.GetMessages(2)[:300])
try:
    arcpy.jenness.SummarizePRISMData(pts, None, "no_such_layer_or_path", out_table=os.path.join(gdb, "never4"))
    check("a name of nothing through arcpy: refused", False, "it ran")
except arcpy.ExecuteError:
    check("a name of nothing through arcpy: refused", not arcpy.Exists(os.path.join(gdb, "never4")))

# ==========================================================================================================
#  H. charts of the table: made by ArcGIS, drawn to a picture here, handed to the tool's output
# ==========================================================================================================
check("ArcGIS Pro still has the function its own script tools open a chart with (LOOK AGAIN AFTER A PRO UPGRADE)",
      callable(getattr(arcpy.charts, "_openChartView", None)) and hasattr(real[16], "charts"))


class FakeChart(object):
    def __init__(self, name):
        self.name = name


class FakeChartTable(object):
    def __init__(self, names):
        self.charts = [FakeChart(n) for n in names]

    def getDefinition(self, version):
        return self


asked = []


def fake_opener(table, name):
    asked.append(name)
    if name == "stuck":
        raise RuntimeError("this one will not open")


check("every chart of the table is opened, in the order they are listed, not the first only",
      S.open_charts_of(FakeChartTable(["Precipitation", "Mean temperature", "Dew point"]), fake_opener)
      == ["Precipitation", "Mean temperature", "Dew point"] and asked == ["Precipitation", "Mean temperature", "Dew point"])
del asked[:]
check("a chart that will not open does not stop the others, and a chart without a name is passed over",
      S.open_charts_of(FakeChartTable(["a", "stuck", None, "b"]), fake_opener) == ["a", "b"] and asked == ["a", "stuck", "b"])
check("a table without charts: nothing is opened",
      S.open_charts_of(FakeChartTable([]), fake_opener) == [] and not hasattr(S, "open_first_chart"))
m = Msgs()
res = S.run(pts, [nc], os.path.join(gdb, "chart_long"), id_field="Name", messages=m)
check("a run says what charts its table can have: a line chart for each variable, a line for each point",
      [(s_["kind"], s_["y"], s_["split"]) for s_ in res["charts"]] == [("line", ["ppt"], "Name"), ("line", ["tmean"], "Name")]
      and res["no_charts"] is None and res["id_column"] == "Name", res["charts"])
pictures = os.path.join(work, "pictures")
os.makedirs(pictures)
charts = S.build_charts(res["charts"], res["table"])
charts[0].exportToPNG(os.path.join(pictures, "line.png"), 900, 500)
check("ArcGIS draws the line chart from the table (a picture of more than a few thousand bytes)",
      type(charts[0]).__name__ == "Line" and charts[0].title == "Precipitation by month"
      and os.path.getsize(os.path.join(pictures, "line.png")) > 8000, os.path.getsize(os.path.join(pictures, "line.png")))
res = S.run(pts, [nc], os.path.join(folder_out, "chart_bars"), id_field="OBJECTID", across_years=True, messages=Msgs())
charts = S.build_charts(res["charts"], res["table"])
charts[1].exportToPNG(os.path.join(pictures, "bars.png"), 900, 500)
check("and the bar chart of the averages across the years, from a dBASE table, the bars named by the copy of the object ID",
      type(charts[1]).__name__ == "Bar" and res["id_column"] == "Feat_ID" and res["charts"][1]["split"] == "Feat_ID"
      and os.path.getsize(os.path.join(pictures, "bars.png")) > 8000, (res["id_column"], os.path.getsize(os.path.join(pictures, "bars.png"))))
check("a chart for a tool's output has no data of its own, as Esri's tools leave theirs",
      S.build_charts(res["charts"])[0].dataSource in ("", None))
d = Dialog().opened()
d.sets("in_features", pts).sets("prism_data", [nc])
check("the chart is offered with a row for each feature and period, and is off until asked for",
      d.b["open_chart"].enabled and d.b["open_chart"].value is False)
d.sets("layout", S.L_WIDE)
off_wide = not d.b["open_chart"].enabled
d.sets("layout", S.L_LONG).sets("summarize_by", S.S_ALL)
check("and not with a row for each feature, nor for the whole span of dates", off_wide and not d.b["open_chart"].enabled)
got = arcpy.jenness.SummarizePRISMData(pts, "Name", nc, summarize_by=S.S_YEAR, out_table=os.path.join(gdb, "charted"),
                                       open_chart=True)
check("the tool run with the chart asked for: the table as before, and a message that names the two charts",
      int(got.getOutput(1)) == 12 and "2 chart(s) of the table were made" in got.getMessages()
      and "Precipitation by calendar year; Mean temperature by calendar year" in got.getMessages()
      and "could not be made" not in got.getMessages(), got.getMessages()[-700:])
kept = arcpy.charts.ListCharts(os.path.join(gdb, "charted"))
kept[0].exportToPNG(os.path.join(pictures, "kept.png"), 700, 400)
check("run outside ArcGIS Pro, nothing is opened and the charts are stored with the table, where a script finds and draws them",
      [c_.title for c_ in kept] == ["Precipitation by calendar year", "Mean temperature by calendar year"]
      and os.path.getsize(os.path.join(pictures, "kept.png")) > 5000,
      ([getattr(c_, "title", c_) for c_ in kept], os.path.getsize(os.path.join(pictures, "kept.png"))))
md_ = arcpy.metadata.Metadata(os.path.join(gdb, "charted"))
check("and the table's metadata is still the tool's own (how it was made, what its numbers are, PRISM's credit)",
      "PRISM climate data for" in (md_.summary or "") and len(md_.description or "") > 1000 and "PRISM" in (md_.credits or ""),
      ((md_.summary or "")[:80], len(md_.description or "")))
got = arcpy.jenness.SummarizePRISMData(pts, "Name", nc, layout=S.L_WIDE, out_table=os.path.join(gdb, "box_wide"),
                                       open_chart=True)                 # (no "chart" in the name: the messages name it)
# Jeff, 19 December 2026: the box is hidden in the dialog for this table format and for the whole span of dates,
# and a hidden box keeps its check; the run used to warn "No chart was made" of a box nobody could see.
check("with a row for each feature the chart box is hidden: a check left in it is disregarded, no chart is made "
      "and nothing is said of charts",
      "chart" not in got.getMessages().lower() and not arcpy.charts.ListCharts(os.path.join(gdb, "box_wide"))
      and arcpy.Exists(os.path.join(gdb, "box_wide")), [l for l in got.getMessages().splitlines() if "chart" in l.lower()])
got = arcpy.jenness.SummarizePRISMData(pts, "Name", nc, summarize_by=S.S_ALL, out_table=os.path.join(gdb, "box_all"),
                                       open_chart=True)
check("and so for the whole span of dates",
      "chart" not in got.getMessages().lower() and arcpy.Exists(os.path.join(gdb, "box_all")),
      [l for l in got.getMessages().splitlines() if "chart" in l.lower()])
import types as _types                                                            # noqa: E402
_box = lambda v: _types.SimpleNamespace(value=v, valueAsText=v)                    # noqa: E731
_P = lambda chart, layout, summary: {"open_chart": _box(chart), "layout": _box(layout),    # noqa: E731
                                      "summarize_by": _box(summary)}
check("the rule the three summary tools share: the box counts when it is checked and shown (a row for each "
      "feature and period, and not the whole span); with no way to summarize given, the tool's own",
      pyt._charts_wanted(_P(True, S.L_LONG, S.S_YEAR), S, S.S_EACH)
      and pyt._charts_wanted(_P(True, None, None), S, S.S_EACH)
      and not pyt._charts_wanted(_P(True, S.L_WIDE, S.S_YEAR), S, S.S_EACH)
      and not pyt._charts_wanted(_P(True, S.L_LONG, S.S_ALL), S, S.S_EACH)
      and not pyt._charts_wanted(_P(False, S.L_LONG, S.S_YEAR), S, S.S_EACH)
      and not pyt._charts_wanted(_P(None, S.L_LONG, S.S_YEAR), S, S.S_EACH))
got = arcpy.jenness.SummarizePRISMData(pts, "Name", nc, out_table=os.path.join(gdb, "not_charted"))
check("and without the option no chart is made and none is missed",
      "chart(s) of the table" not in got.getMessages() and "No chart was made" not in got.getMessages())
help_file = os.path.join(TOOLBOXES, "JennessEnterprisesTools.SummarizePRISMData.pyt.xml")
import xml.etree.ElementTree as ET  # noqa: E402
tree = ET.parse(help_file)
documented = [p_.get("name") for p_ in tree.iter("param")]
check("the help file describes every parameter, in the tool's order, under the tool's own labels",
      documented == [p_.name for p_ in real]
      and [p_.get("displayname") for p_ in tree.iter("param")] == [p_.displayName for p_ in real],
      [(a, b.displayName) for a, b in zip([p_.get("displayname") for p_ in tree.iter("param")], real) if a != b.displayName][:3])
text = open(help_file, encoding="utf-8").read()
check("and names every way to summarize, layout, point value and statistic as the dialog words them",
      all(("<b>%s</b>" % w) in text for w in S.SUMMARIES + S.LAYOUTS + S.POINT_METHODS + S.STATISTICS),
      [w for w in S.SUMMARIES + S.LAYOUTS + S.POINT_METHODS + S.STATISTICS if ("<b>%s</b>" % w) not in text])
check("the tool's summary in the help file is its description in the toolbox",
      " ".join(tool.description.split()) in " ".join(text.split()))

# ==========================================================================================================
#  I. the review of 1 December 2026: what two independent readers found, each kept from coming back
# ==========================================================================================================
mix = os.path.join(work, "mixed_names")
os.makedirs(mix)
for k, d_ in enumerate(months[:3]):
    write_grid(os.path.join(mix, "prism_ppt_us_25m_%04d%02d.tif" % (d_.year, d_.month)), PPT[k], "GTiff")
    write_grid(os.path.join(mix, "PRISM_tmean_stable_4kmM3_%04d%02d_bil.bil" % (d_.year, d_.month)), TMEAN[k], "EHdr")
got = S.summarize(S.open_source([mix], max_age=0), [pt])
check("PRISM's newer names for one variable and its older names for the next: no fault, and the older names "
      "still say how settled the grids are",
      got["rows"][0].provisional == 0 and near(got["values"]["ppt"]["mean"][0, :3], PPT[:3, 3, 2], 1e-6)
      and near(got["values"]["tmean"]["mean"][0, :3], TMEAN[:3, 3, 2], 1e-6))

both = os.path.join(work, "both_names")
os.makedirs(both)
write_grid(os.path.join(both, "PRISM_ppt_stable_4kmM3_201901_bil.bil"), PPT[0], "EHdr")
write_grid(os.path.join(both, "prism_ppt_us_25m_201901.tif"), PPT[5], "GTiff")
sb2 = S.open_source([both], max_age=0)
check("the same month under an older name and a newer name: the newer file is the one read",
      sb2.catalog.repeats == 1 and near(S.summarize(sb2, [pt])["values"]["ppt"]["mean"][0, 0], PPT[5, 3, 2], 1e-6))

two = os.path.join(work, "downloads")
for sub, k in (("an_4km", 0), ("lt_4km", 1)):
    os.makedirs(os.path.join(two, sub, "ppt"))
    write_grid(os.path.join(two, sub, "ppt", "prism_ppt_us_25m_2019%02d.tif" % (k + 1)), PPT[k], "GTiff")
check("a folder says which of PRISM's datasets its grids are",
      S.dataset_of(r"D:\x\an_800m\ppt") == "an" and S.dataset_of(r"D:/x/LT_800m") == "lt"
      and S.dataset_of(r"D:\plan_4km\ppt") is None and S.dataset_of(os.path.join(two, "lt_4km", "ppt")) == "lt")
raises("one variable's grids from both of PRISM's datasets, even for different months: refused, both folders named",
       S.PrismError, lambda: S.open_source([two], max_age=0), "two of PRISM's datasets")
raises("and the dialog is told the same", S.PrismError, lambda: S.outline([two], max_age=0), os.path.join(two, "lt_4km", "ppt"))
check("each dataset's own folder is read",
      S.open_source([os.path.join(two, "an_4km")], max_age=0).dates("ppt") == [months[0]]
      and S.open_source([os.path.join(two, "lt_4km")], max_age=0).dates("ppt") == [months[1]])

# Each variable whole, but from two of PRISM's datasets: the run goes on with a warning (Jeff, 27 December 2026)
two_v = os.path.join(work, "downloads_two_variables")
os.makedirs(os.path.join(two_v, "an_4km", "ppt"))
os.makedirs(os.path.join(two_v, "lt_4km", "tmean"))
write_grid(os.path.join(two_v, "an_4km", "ppt", "prism_ppt_us_25m_201901.tif"), PPT[0], "GTiff")
write_grid(os.path.join(two_v, "lt_4km", "tmean", "prism_tmean_us_25m_201901.tif"), TMEAN[0], "GTiff")
src2 = S.open_source([two_v], max_age=0)
across = src2.catalog.mixed_across(src2.time_step, src2.resolution)
check("variables from the two of PRISM's datasets, each variable from one: a sentence names which is from which; "
      "none when the run asks for the variables of one dataset only, or all are of one",
      bool(across) and "ppt from " + S.SET_WORDS["an"] + ", and tmean from " + S.SET_WORDS["lt"] in across
      and src2.catalog.mixed_across(src2.time_step, src2.resolution, ["ppt"]) is None
      and src2.catalog.mixed_across(src2.time_step, src2.resolution, ["tmean"]) is None
      and S.open_source([os.path.join(two, "an_4km")], max_age=0).catalog.mixed_across(src2.time_step, src2.resolution) is None,
      across)
m = Msgs()
S.run(pts, [two_v], os.path.join(gdb, "two_sets_out"), messages=m)
m1 = Msgs()
S.run(pts, [two_v], os.path.join(gdb, "two_sets_one_var"), variables=["ppt"], messages=m1)
check("and a run of both variables warns of it, once; a run of one of them does not",
      [w for w in m.warn if "come from two of PRISM's datasets" in w] == [across]
      and not [w for w in m1.warn if "two of PRISM's datasets" in w], (m.warn, m1.warn))

check("a grid on PRISM's own cells is a part of PRISM's whole-country grid; another grid is not",
      (S.whole_grid(S.Lattice(WIN.west, WIN.north, WIN.cell, 5, 5)).rows,
       S.whole_grid(S.Lattice(WIN.west, WIN.north, WIN.cell, 5, 5)).cols) == (621, 1405)
      and S.whole_grid(S.Lattice(-112.0, 36.0, 0.25, 8, 10)) is None
      and S.whole_grid(S.Lattice(WIN.west + 0.5 * WIN.cell, WIN.north, WIN.cell, 5, 5)) is None)
cutf = os.path.join(work, "cut_first")
os.makedirs(cutf)
write_grid(os.path.join(cutf, "PRISM_ppt_stable_4kmM3_201901_bil.bil"), PPT[0][:4, :4], "EHdr")
write_grid(os.path.join(cutf, "PRISM_ppt_stable_4kmM3_201902_bil.bil"), PPT[1], "EHdr")
far = S.Feature(21, "far", "point", [(np.array([lon(6)]), np.array([lat(8)]))])
sc = S.open_source([cutf], max_age=0)
got = S.summarize(sc, [far, pt])["values"]["ppt"]["mean"]
check("the earliest grid cut smaller than the rest: a point beyond it still has the later months",
      (sc.lattice.rows, sc.lattice.cols) == (621, 1405) and np.isnan(got[0, 0]) and near(got[0, 1], PPT[1, 8, 6], 1e-6)
      and near(got[1], [PPT[0, 3, 2], PPT[1, 3, 2]], 1e-6), got)

gap = os.path.join(work, "eleven_months")
os.makedirs(gap)
for k in range(12):
    if k != 5:
        write_grid(os.path.join(gap, "PRISM_ppt_stable_4kmM3_2019%02d_bil.bil" % (k + 1)), PPT[k], "EHdr")
got = S.summarize(S.open_source([gap], max_age=0), [pt], summary=S.S_ALL)
check("the whole span of dates knows the month it lacks, and is summarized all the same",
      (got["rows"][0].steps, got["rows"][0].expected) == (11, 12) and got["partial"]["ppt"][0][1:] == (11, 12)
      and got["left_out"]["ppt"] == []
      and near(got["values"]["ppt"]["mean"][0, 0], float(PPT[:12, 3, 2].sum() - PPT[5, 3, 2]), 1e-4), got["partial"])
m = Msgs()
S.run(pts, [gap], os.path.join(gdb, "review_span"), summary=S.S_ALL, messages=m)
check("and a warning says so", any("lacks 1 of its 12 time steps" in w for w in m.warn), m.warn)
m = Msgs()
S.run(pts, [nc], os.path.join(gdb, "review_partial"), summary=S.S_SEASON, across_years=True, keep_incomplete=True,
      messages=m)
check("periods that lack time steps and are kept, then averaged across the years: a warning says how many",
      any("went into the averages across the years" in w and "2 period(s)" in w for w in m.warn), m.warn)
m = Msgs()
S.run(pts, [nc], os.path.join(gdb, "review_whole"), summary=S.S_SEASON, across_years=True, messages=m)
check("and without them nothing of the kind is said", not any("went into the averages" in w for w in m.warn), m.warn)

hole_pt = S.Feature(22, "hole", "point", [(np.array([lon(HOLE[1])]), np.array([lat(HOLE[0])]))])
check("a feature on a cell with no data is told apart from one with values",
      list(S.summarize(S.open_source([nc]), [hole_pt, pt, gone])["no_values"]) == [True, False, True])

# geodatabase rasters are asked one by one
def save_raster(gdb_, name, arr, west, south, cell, sr):
    ras = arcpy.NumPyArrayToRaster(arr, arcpy.Point(west, south), cell, cell, -9999)
    ras.save(os.path.join(gdb_, name))
    arcpy.management.DefineProjection(os.path.join(gdb_, name), sr)


def review_gdb(name, second, **kw):
    arcpy.management.CreateFileGDB(work, name + ".gdb")
    g_ = os.path.join(work, name + ".gdb")
    save_raster(g_, "PRISM_ppt_stable_4kmM3_201901_bil", PPT[0], WIN.west, WIN.south, WIN.cell, nad83)
    args = {"west": WIN.west, "south": WIN.south, "cell": WIN.cell, "sr": nad83}
    args.update(kw)
    save_raster(g_, "PRISM_ppt_stable_4kmM3_201902_bil", second, **args)
    return g_


whole_numbers = np.where(PPT[1] == P.FILL, -9999, np.trunc(PPT[1])).astype("int32")
got = S.summarize(S.open_source([review_gdb("whole_numbers", whole_numbers)], max_age=0), [pt, hole_pt])
check("a geodatabase raster of whole numbers is read, and its cells with no data are still empty",
      near(got["values"]["ppt"]["mean"][0], [PPT[0, 3, 2], np.trunc(PPT[1, 3, 2])], 1e-6)
      and bool(np.all(np.isnan(got["values"]["ppt"]["mean"][1]))), got["values"]["ppt"]["mean"])
for name, has, second, kw in (
        ("half_cells", "cells of another size", np.repeat(np.repeat(PPT[1], 2, axis=0), 2, axis=1), {"cell": WIN.cell / 2}),
        ("shifted", "do not line up", PPT[1], {"west": WIN.west + 0.5 * WIN.cell}),
        ("in_utm", "projected coordinate system", PPT[1], {"west": 400000.0, "south": 3900000.0, "cell": 4000.0, "sr": utm})):
    g_ = review_gdb(name, second, **kw)
    raises("a geodatabase raster that is not the first of its geodatabase and is %s: refused" % name.replace("_", " "),
           S.PrismError, lambda g_=g_: S.summarize(S.open_source([g_], max_age=0), [pt]), has)

# where the table goes, and the field that names the features, are looked at before any grid is read
check("a place the table cannot go is known beforehand: a feature dataset, another extension, a mobile geodatabase",
      "feature dataset" in (S.output_problem(os.path.join(gdb, "some_dataset", "t")) or "")
      and "t.txt" in (S.output_problem(os.path.join(work, "t.txt")) or "")
      and "mobile geodatabase" in (S.output_problem(r"C:\data\field.geodatabase\main.t") or "")
      and S.output_problem(os.path.join(gdb, "t")) is None and S.output_problem(os.path.join(work, "t.dbf")) is None
      and S.output_problem(os.path.join(work, "t")) is None and S.output_problem(r"memory\t") is None
      and S.output_problem(None) is None)


class NoGrids(object):
    """Stands in for the PRISM data: any reading of it is a fault."""
    def __getattr__(self, name):
        raise AssertionError("the PRISM data were opened")


opened = S.open_source
S.open_source = lambda *a, **k: NoGrids()
try:
    raises("a table with another extension is refused before the PRISM data are opened", S.PrismError,
           lambda: S.run(pts, [nc], os.path.join(work, "t.txt")), "dBASE")
finally:
    S.open_source = opened
raises("the shape field cannot name the features, and is refused before any grid is read", S.PrismError,
       lambda: S.run(pts, [nc], os.path.join(gdb, "never5"), id_field="Shape"), "cannot name a feature")
check("and no table was left", not arcpy.Exists(os.path.join(gdb, "never5")))

# a naming field called like one of the tool's own columns
yr = os.path.join(gdb, "pts_year")
arcpy.management.CreateFeatureclass(gdb, "pts_year", "POINT", spatial_reference=nad83)
arcpy.management.AddFields(yr, [["Year", "TEXT", "", 12, "", ""]])
with arcpy.da.InsertCursor(yr, ["SHAPE@", "Year"]) as cur:
    cur.insertRow([arcpy.PointGeometry(arcpy.Point(lon(2), lat(3)), nad83), "first"])
    cur.insertRow([arcpy.PointGeometry(arcpy.Point(lon(6), lat(8)), nad83), "second"])
m = Msgs()
res = S.run(yr, [nc], os.path.join(gdb, "review_year"), id_field="Year", summary=S.S_YEAR, messages=m)
names, rows = table_rows(os.path.join(gdb, "review_year"))
check("a naming field called Year: the tool's Year keeps its name, the copy of the field is Year_1, and a message says so",
      names[:2] == ["Feat_OID", "Year_1"] and "Year" in names and res["id_renamed"] == ("Year", "Year_1")
      and sorted(set(r_[1] for r_ in rows)) == ["first", "second"] and sorted(set(r_[names.index("Year")] for r_ in rows)) == [2019, 2020, 2021]
      and any("is named Year_1 in the table" in t for t in m.info), (names, m.info[-6:]))
check("and its charts are split by the copy of the field, not by the tool's column",
      [s_["split"] for s_ in res["charts"]] == ["Year_1", "Year_1"] and res["charts"][0]["x"] == "Start_Date", res["charts"])

# charts
res = S.run(pts, [nc], os.path.join(gdb, "review_lines"), id_field="Name", summary=S.S_YEAR)
charts = S.build_charts(res["charts"], res["table"])
check("a line chart keeps its last period (ArcGIS would trim it as an unfinished interval)",
      [c_.trimIncompleteTimeInterval for c_ in charts] == [False, False])
res = S.summarize(S.open_source([nc]), FEATS)
check("a dBASE table that holds missing values gets no charts, and is told why; a geodatabase table gets them",
      S.chart_specs(res, S.L_LONG, "Name", FEATS, dbf=True)[0] == []
      and "-999" in S.chart_specs(res, S.L_LONG, "Name", FEATS, dbf=True)[1]
      and len(S.chart_specs(res, S.L_LONG, "Name", FEATS)[0]) == 2
      and len(S.chart_specs(S.summarize(S.open_source([nc]), [pt, line]), S.L_LONG, "Name", [pt, line], dbf=True)[0]) == 2)

# the dialog: a file that another tool of a model has yet to write, and a place the table cannot go
d = Dialog().opened()
d.sets("in_features", pts)
d.b["prism_data"].derived = False
d.sets("prism_data", [os.path.join(work, "not_written_yet.nc")])
errs, warns = d.messages()
first = "prism_data" in errs
d.b["prism_data"].derived = True
errs, warns = d.messages()
check("a netCDF file that is not there is an error, unless a model is to hand it over from another tool",
      first and "prism_data" not in errs, errs)
d.b["prism_data"].derived = False
errs, warns = d.messages()
check("and outside a model the error is the tool's own sentence, not ArcGIS's number",
      (errs.get("prism_data") or "").startswith("There is no file at"), errs)
d.b["prism_data"].in_model = True
errs, warns = d.messages()
check("in a model where ArcGIS does NOT say the file comes from another tool (Jeff's model, 2 December 2026: the "
      "error stood, the tool was grey and the model stopped): a warning that it is read when the model runs, and "
      "no error", "prism_data" not in errs and "not_written_yet.nc yet" in (warns.get("prism_data") or "")
      and "as the model runs" in warns["prism_data"], (errs, warns))
d.b["prism_data"].in_model = False
d.sets("out_table", os.path.join(work, "t.txt"))
errs, warns = d.messages()
check("the dialog says at once when the table cannot be written where it is asked for",
      "t.txt" in (errs.get("out_table") or "") and ".csv" in (errs.get("out_table") or ""), errs)

# a naming field of one of the newer date and time types is written as text
try:
    arcpy.management.AddField(yr, "Seen", "DATEONLY")
    with arcpy.da.UpdateCursor(yr, ["Seen"]) as cur:
        for row in cur:
            cur.updateRow([datetime.date(2020, 5, 1)])
    newer = True
except Exception:                                                # noqa: BLE001
    newer = False
if newer:
    S.run(yr, [nc], os.path.join(gdb, "review_seen"), id_field="Seen", summary=S.S_ALL)
    names, rows = table_rows(os.path.join(gdb, "review_seen"))
    kinds = {f.name: f.type for f in arcpy.ListFields(os.path.join(gdb, "review_seen"))}
    check("a naming field that holds dates without times is written as text, as the date reads",
          kinds.get("Seen") == "String" and rows[0][1] == "2020-05-01", (kinds.get("Seen"), rows[0][1]))

# ==========================================================================================================
#  J. the second review of 1 December 2026: faults in the first fixes, and subtler ones
# ==========================================================================================================
# the dialog asks a REAL ArcGIS parameter whether a model hands its value over (it is a method, not a property)
real_data = [p_ for p_ in tool.getParameterInfo() if p_.name == "prism_data"][0]


class Handed(object):
    def isInputValueDerived(self):
        return True


check("a parameter of the dialog is not taken for one handed over by a model, and one that is, is",
      pyt.SummarizePRISMData._derived(real_data) is False and pyt.SummarizePRISMData._derived(Handed()) is True
      and pyt.SummarizePRISMData._derived(object()) is False)
d = Dialog().opened()
d.sets("in_features", pts).sets("prism_data", [two])
errs, warns = d.messages()
check("so the dialog still says what is wrong with the PRISM data: here, both of PRISM's datasets in one folder",
      "two of PRISM's datasets" in (errs.get("prism_data") or ""), errs)

# the name suggested for the table follows the features, unless the user gave a name
d = Dialog().opened()
d.sets("in_features", pts)
first = os.path.basename(d.b["out_table"].valueAsText or "")
d.sets("in_features", yr)
second = os.path.basename(d.b["out_table"].valueAsText or "")
d.b["out_table"].value, d.b["out_table"].altered = os.path.join(gdb, "my_own_table"), True
d.sets("in_features", pts)
check("another layer of features gets another suggested name; a name the user gave stays",
      (first, second) == ("pts_utm_PRISM", "pts_year_PRISM")
      and os.path.basename(d.b["out_table"].valueAsText) == "my_own_table", (first, second, d.b["out_table"].valueAsText))

# no raster of a geodatabase stays open after the reading, so the geodatabase can be renamed or deleted
g_ = review_gdb("to_delete", PPT[1])
m = Msgs()
S.run(pts, [g_], os.path.join(gdb, "review_lock"), messages=m)
gone_ok = True
try:
    arcpy.management.Delete(g_)
except Exception:                                                # noqa: BLE001
    gone_ok = False
check("after a run from a geodatabase nothing of it is kept open: it can be deleted",
      S._GDB_LAST == [None, None] and gone_ok and not arcpy.Exists(g_))
g_ = review_gdb("refused_and_free", PPT[1], west=WIN.west + 0.5 * WIN.cell)
raises("and after a run that refuses a raster, the same", S.PrismError,
       lambda: S.summarize(S.open_source([g_], max_age=0), [pt]), "do not line up")
check("(nothing kept open)", S._GDB_LAST == [None, None])
g_ = review_gdb("smaller_second", PPT[1][:4, :4], south=WIN.north - 4 * WIN.cell)
got = S.summarize(S.open_source([g_], max_age=0), [far, pt])["values"]["ppt"]["mean"]
check("a geodatabase raster cut smaller than the first of its geodatabase is read where it has cells",
      near(got[0, 0], PPT[0, 8, 6], 1e-6) and np.isnan(got[0, 1]) and near(got[1], [PPT[0, 3, 2], PPT[1, 3, 2]], 1e-6), got)
flat = arcpy.NumPyArrayToRaster(PPT[1], arcpy.Point(WIN.west, WIN.south), WIN.cell, WIN.cell * 1.5, -9999)
g_ = review_gdb("not_square", PPT[1])
flat.save(os.path.join(g_, "PRISM_ppt_stable_4kmM3_201903_bil"))
arcpy.management.DefineProjection(os.path.join(g_, "PRISM_ppt_stable_4kmM3_201903_bil"), nad83)
del flat
raises("a geodatabase raster whose cells are not square is refused", S.PrismError,
       lambda: S.summarize(S.open_source([g_], max_age=0), [pt]), "not square")

# grids must be on PRISM's own cells, even when they all agree with each other
off = os.path.join(work, "all_shifted")
os.makedirs(off)
for k in range(2):
    write_grid(os.path.join(off, "PRISM_ppt_stable_4kmM3_2019%02d_bil.bil" % (k + 1)), PPT[k], "EHdr",
               west=WIN.west + WIN.cell / 3.0)
raises("grids that were all shifted alike are refused: they are not on PRISM's own cells", S.PrismError,
       lambda: S.open_source([off], max_age=0), "not on PRISM's own 4 km cells")
fine = os.path.join(work, "named_4km_but_800m")
os.makedirs(fine)
write_grid(os.path.join(fine, "PRISM_ppt_stable_4kmM3_201901_bil.bil"), PPT[0], "EHdr", cell=1.0 / 120)
raises("and so is a grid named for 4 km whose cells are those of the 800 m grid", S.PrismError,
       lambda: S.open_source([fine], max_age=0), "not on PRISM's own 4 km cells")
check("PRISM's whole-country grid at 800 m; a grid on PRISM's cells that reaches beyond its edge is on its cells "
      "too, and one a fraction of a cell off is not",
      (S.whole_grid(S.Lattice(P.WEST, P.NORTH, 1.0 / 120, 10, 10)).rows,
       S.whole_grid(S.Lattice(P.WEST, P.NORTH, 1.0 / 120, 10, 10)).cols) == (3105, 7025)
      and S.whole_grid(S.Lattice(P.WEST - 5.0 / 24, P.NORTH, 1.0 / 24, 5, 5)).cols == 1405
      and S.whole_grid(S.Lattice(P.WEST, P.NORTH, 1.0 / 24, 622, 5)).rows == 621
      and S.whole_grid(S.Lattice(P.WEST - 0.4 / 24, P.NORTH, 1.0 / 24, 5, 5)) is None)

# both datasets: in zip files, in a geodatabase under a dataset's folder, and given as two inputs
two_z = os.path.join(work, "downloads_zipped")
os.makedirs(os.path.join(two_z, "an_4km", "ppt"))
os.makedirs(os.path.join(two_z, "lt_4km", "ppt"))
stem = "prism_ppt_us_25m_201901"
tif = os.path.join(work, stem + ".tif")
write_grid(tif, PPT[0], "GTiff")
with zipfile.ZipFile(os.path.join(two_z, "an_4km", "ppt", stem + ".zip"), "w") as z:
    z.write(tif, stem + ".tif")
os.remove(tif)
write_grid(os.path.join(two_z, "lt_4km", "ppt", "prism_ppt_us_25m_201902.tif"), PPT[1], "GTiff")
raises("one dataset in zip files and the other loose: refused", S.PrismError,
       lambda: S.open_source([two_z], max_age=0), "two of PRISM's datasets")
raises("the two datasets' folders given as two inputs: refused", S.PrismError,
       lambda: S.open_source([os.path.join(two, "an_4km"), os.path.join(two, "lt_4km")], max_age=0),
       "two of PRISM's datasets")
two_g = os.path.join(work, "downloads_gdb")
os.makedirs(os.path.join(two_g, "an_4km", "ppt"))
os.makedirs(os.path.join(two_g, "lt_4km"))
write_grid(os.path.join(two_g, "an_4km", "ppt", "prism_ppt_us_25m_201901.tif"), PPT[0], "GTiff")
arcpy.management.CreateFileGDB(os.path.join(two_g, "lt_4km"), "lt.gdb")
save_raster(os.path.join(two_g, "lt_4km", "lt.gdb"), "prism_ppt_us_25m_201902", PPT[1], WIN.west, WIN.south, WIN.cell, nad83)
raises("one dataset as files and the other in a geodatabase under its dataset's folder: refused", S.PrismError,
       lambda: S.open_source([two_g], max_age=0), "two of PRISM's datasets")

# names
newer = os.path.join(work, "newer_zipped")
os.makedirs(newer)
write_grid(os.path.join(newer, "PRISM_ppt_stable_4kmM3_201901_bil.bil"), PPT[0], "EHdr")
tif = os.path.join(work, stem + ".tif")
write_grid(tif, PPT[7], "GTiff")
with zipfile.ZipFile(os.path.join(newer, stem + ".zip"), "w") as z:
    z.write(tif, stem + ".tif")
os.remove(tif)
got = S.summarize(S.open_source([newer], max_age=0), [pt])
check("a newer name inside a zip file still comes before an older name that is loose, and such a grid does not "
      "say whether it was provisional",
      near(got["values"]["ppt"]["mean"][0, 0], PPT[7, 3, 2], 1e-6) and got["rows"][0].provisional is None,
      (got["values"]["ppt"]["mean"], got["rows"][0].provisional))

# the whole span is one for all the variables
uneven = os.path.join(work, "uneven_span")
os.makedirs(uneven)
for k in range(12):
    write_grid(os.path.join(uneven, "PRISM_ppt_stable_4kmM3_2019%02d_bil.bil" % (k + 1)), PPT[k], "EHdr")
    if k < 11:
        write_grid(os.path.join(uneven, "PRISM_tmean_stable_4kmM3_2019%02d_bil.bil" % (k + 1)), TMEAN[k], "EHdr")
su = S.open_source([uneven], max_age=0)
got = S.summarize(su, [pt], summary=S.S_ALL)
check("the whole span when one variable ends a month sooner: the row is the span of both, and the shorter is "
      "known to lack a month",
      got["rows"][0].label == "2019-01 to 2019-12" and (got["rows"][0].steps, got["rows"][0].expected) == (12, 12)
      and "ppt" not in got["partial"] and got["partial"]["tmean"][0][1:] == (11, 12), (got["rows"][0].label, got["partial"]))
check("the dialog counts the whole span the same way, lacking months or not",
      S.estimate(su, 1, summary=S.S_ALL)[0] == 1 and S.estimate(S.open_source([gap], max_age=0), 1, summary=S.S_ALL)[0] == 1)
f_, mk_, _lead = S.table_plan(got, S.L_LONG)
n_ = [x_[0] for x_ in f_]
row_ = dict(zip(n_[1:], mk_(0)[0]))
check("a count of time steps for each variable (Jeff, 29 December 2026): where one variable ends a month sooner, "
      "ppt_n is 12 and tmean_n is 11, and N_Steps stays the most among them",
      (row_["N_Steps"], row_["N_Expected"], row_["ppt_n"], row_["tmean_n"]) == (12, 12, 12, 11), row_)
got = S.summarize(su, [pt], across_years=True)
check("averages across the years: a variable with fewer years than the table's count of years is told apart",
      "ppt" not in got["years_of"] and got["years_of"]["tmean"] == (1, 1, 2019, 2019, 1) and len(got["rows"]) == 12
      and got["rows"][11].years == 1, got["years_of"])
more = os.path.join(work, "uneven_years")
os.makedirs(more)
for k in range(36):
    write_grid(os.path.join(more, "PRISM_ppt_stable_4kmM3_%04d%02d_bil.bil" % (months[k].year, months[k].month)), PPT[k], "EHdr")
    if k < 24:
        write_grid(os.path.join(more, "PRISM_tmean_stable_4kmM3_%04d%02d_bil.bil" % (months[k].year, months[k].month)), TMEAN[k], "EHdr")
m = Msgs()
res = S.run(pts, [more], os.path.join(gdb, "review_years"), summary=S.S_YEAR, across_years=True, messages=m)
check("and a warning says so: three years of one variable, two of the other",
      res["years_of"] == {"tmean": (2, 2, 2019, 2020, 0)} and res["rows"][0].years == 3
      and any("tmean: its averages across the years are of 2 year(s), 2019 to 2020" in w for w in m.warn), m.warn)
names, rows = table_rows(os.path.join(gdb, "review_years"))
check("and the table says so in each row (Jeff, 30 December 2026): ppt_yn is 3 and tmean_yn is 2 at each of the four "
      "points, beside N_Years, which is 3",
      [(r_[names.index("ppt_yn")], r_[names.index("tmean_yn")], r_[names.index("N_Years")]) for r_ in rows] == [(3, 2, 3)] * 4
      and [f.type for f in arcpy.ListFields(os.path.join(gdb, "review_years")) if f.name in ("ppt_yn", "tmean_yn")]
      == ["Integer", "Integer"],
      [(r_[names.index("ppt_yn")], r_[names.index("tmean_yn")], r_[names.index("N_Years")]) for r_ in rows])
m = Msgs()
S.run(pts, [nc], os.path.join(gdb, "review_kept"), summary=S.S_SEASON, keep_incomplete=True, messages=m)
check("periods that lack time steps and are kept are named in a warning, averaged across the years or not",
      any("were kept, summarized from the time steps they have" in w and "2 period(s)" in w for w in m.warn), m.warn)

# a date the netCDF file holds for some variables only
late = dict(DATA)
late["tmean"] = TMEAN.copy()
late["tmean"][35] = P.FILL
nc_late = os.path.join(work, "last_month_missing.nc")
make_nc(nc_late, months, M, late)
sl = S.open_source([nc_late])
got = S.summarize(sl, [pt], summary=S.S_YEAR)
check("the file's last date with no value for a variable is not one of that variable's time steps",
      sl.empty_tail("tmean") == 1 and sl.empty_tail("ppt") == 0 and len(sl.dates("tmean")) == 35 and len(sl.dates("ppt")) == 36
      and got["left_out"]["tmean"] == ["2021"] and got["left_out"]["ppt"] == []
      and np.isnan(got["values"]["tmean"]["mean"][0, 2]) and not np.isnan(got["values"]["ppt"]["mean"][0, 2]), got["left_out"])
f_, mk_, _lead = S.table_plan(got, S.L_LONG)
n_ = [x_[0] for x_ in f_]
by_ = {r_[0]: dict(zip(n_[1:], r_)) for r_ in mk_(0)}
check("a year left out for one variable only: that variable's count is 0 in the year's row, its value is empty, "
      "and the other variable's count is 12",
      (by_["2021"]["tmean_n"], by_["2021"]["tmean"], by_["2021"]["ppt_n"], by_["2021"]["N_Steps"]) == (0, None, 12, 12)
      and (by_["2019"]["tmean_n"], by_["2019"]["ppt_n"]) == (12, 12), by_["2021"])
ga_ = S.summarize(sl, [pt], across_years=True)
f_, mk_, _lead = S.table_plan(ga_, S.L_LONG)
n_ = [x_[0] for x_ in f_]
by_ = {r_[0]: dict(zip(n_[1:], r_)) for r_ in mk_(0)}
check("the average across the years has a count of years for each variable and none of time steps: where one "
      "variable lacks the last December, its count there is 2 and the other's is 3",
      not [x_ for x_ in n_ if x_.endswith("_n")] and "N_Years" in n_
      and (by_["December"]["ppt_yn"], by_["December"]["tmean_yn"], by_["December"]["N_Years"]) == (3, 2, 3)
      and (by_["January"]["ppt_yn"], by_["January"]["tmean_yn"], by_["January"]["N_Years"]) == (3, 3, 3), by_["December"])
f_, mk_, _lead = S.table_plan(S.summarize(sl, [pt], summary=S.S_YEAR), S.L_WIDE)
fa_, _mk, _lead = S.table_plan(ga_, S.L_WIDE)
check("the table format with a row for each feature has no count columns of the variables, across the years or not",
      not [x_[0] for x_ in f_ + fa_ if x_[0].endswith(("_n", "_yn"))], [x_[0] for x_ in f_])
# The count is the FEATURE's: a cell with no value in one January of the three. The point on that cell has two
# Januaries; the polygon keeps a value that January from its other cells, so it has three.
holed = dict(DATA)
holed["ppt"] = PPT.copy()
holed["ppt"][12, 3, 2] = P.FILL                                 # January 2020 at the point's cell
holed["ppt"][12, 3, 5] = P.FILL                                 # and at one of the polygon's five cells
nc_hole = os.path.join(work, "one_january_missing_at_a_cell.nc")
make_nc(nc_hole, months, M, holed)
gh_ = S.summarize(S.open_source([nc_hole]), [pt, poly], across_years=True)
two_ = [float(PPT[k, 3, 2]) for k in (0, 24)]
check("a point with no value in one January of three: its count of years for January is 2; the average, the lowest "
      "year, the highest year and their standard deviation are of those two; every other count is 3",
      gh_["years_n"]["ppt"][0].tolist() == [2] + [3] * 11 and gh_["years_n"]["tmean"][0].tolist() == [3] * 12
      and abs(gh_["values"]["ppt"]["mean"][0, 0] - sum(two_) / 2) < 1e-4
      and abs(gh_["values"]["ppt"]["ylo"][0, 0] - min(two_)) < 1e-4
      and abs(gh_["values"]["ppt"]["yhi"][0, 0] - max(two_)) < 1e-4
      and abs(gh_["values"]["ppt"]["ysd"][0, 0] - abs(two_[0] - two_[1]) / 2 ** 0.5) < 1e-4,
      (gh_["years_n"]["ppt"][0].tolist(), float(gh_["values"]["ppt"]["mean"][0, 0]), sum(two_) / 2))
check("a polygon that keeps a value that January from its other cells has all three years",
      (3, 5) in cells and len(cells) == 5 and gh_["years_n"]["ppt"][1].tolist() == [3] * 12,
      gh_["years_n"]["ppt"][1].tolist())
fh_, mh_, _lead = S.table_plan(gh_, S.L_LONG)
nh_ = [x_[0] for x_ in fh_][1:]
check("and the table's rows carry each feature's own count",
      (mh_(0)[0][nh_.index("ppt_yn")], mh_(1)[0][nh_.index("ppt_yn")], mh_(0)[1][nh_.index("ppt_yn")]) == (2, 3, 3),
      (mh_(0)[0][nh_.index("ppt_yn")], mh_(1)[0][nh_.index("ppt_yn")]))
got = S.summarize(sl, [pt], summary=S.S_ALL)
check("and the whole span knows that variable lacks it", got["partial"]["tmean"][0][1:] == (35, 36) and "ppt" not in got["partial"]
      and near(got["values"]["tmean"]["mean"][0, 0], float(np.average(TMEAN[:35, 3, 2].astype("float64"),
               weights=[(S.step_end(d_, M) - d_).days for d_ in months[:35]])), 1e-5), got["partial"])
sl.close()
m = Msgs()
S.run(pts, [nc_late], os.path.join(gdb, "review_late"), summary=S.S_YEAR, messages=m)
check("a message says which variable the file's last date has no values for",
      any("last 1 date(s) hold no values for tmean" in t for t in m.info), m.info[:4])

# cells
got = S.summarize(S.open_source([nc]), [hole_pt], point_method=S.PT_BILINEAR)
check("bilinear interpolation at the very center of a cell with no data gives no value, as the cell itself does",
      bool(np.all(np.isnan(got["values"]["ppt"]["mean"]))), got["values"]["ppt"]["mean"][0, :3])
world = [(np.array([-170.0, -50.0, -50.0, -170.0]), np.array([80.0, 80.0, 5.0, 5.0]))]
r, c = S.polygon_cells(world, L)
check("a polygon far larger than the grid lists the grid's cells and no more",
      len(r) == L.rows * L.cols and r.min() == 0 and r.max() == L.rows - 1 and c.min() == 0 and c.max() == L.cols - 1, len(r))
part = [(np.array([cx(3) - 0.1, 20.0, 20.0, cx(3) - 0.1]), np.array([60.0, 60.0, cy(5) - 0.01, cy(5) - 0.01]))]
r, c = S.polygon_cells(part, L)
check("and one that reaches beyond two sides of the grid keeps the cells it holds inside",
      sorted(zip(r.tolist(), c.tolist())) == [(rr_, cc_) for rr_ in range(0, 6) for cc_ in range(3, L.cols)], len(r))
res = S.summarize(srcb, [gone])
check("a polygon beyond the grids given has no values and is not counted as summarized by the cells it touches",
      bool(res["no_values"][0]) and not bool((res["touched"] & ~res["no_values"]).any()))

# the table
check("where the table cannot go, further: the geodatabase itself, a folder named like one, a name it will not take",
      "is a geodatabase" in (S.output_problem(gdb) or "") and "is a geodatabase" in (S.output_problem(gdb + os.sep) or "")
      and ".gdb in it" in (S.output_problem(os.path.join(work, "My.gdb_exports", "t")) or "")
      and "not a name a table can have" in (S.output_problem(os.path.join(gdb, "2019 summary")) or "")
      and S.output_problem(os.path.join(gdb, "t") + os.sep) is None
      and S.output_problem(os.path.join(work, "t.dbf")) is None
      and S.output_problem(r"C:\data\pack.gpkg\main.t") is None
      and S.output_problem(r"C:\data\conn.sde\owner.t") is None,
      [S.output_problem(x) for x in (gdb, os.path.join(work, "My.gdb_exports", "t"), os.path.join(gdb, "2019 summary"),
                                     os.path.join(gdb, "t") + os.sep)])
res = S.run(pts, [nc], os.path.join(gdb, "review_sep") + os.sep, summary=S.S_ALL)
check("a table's path that ends in a separator is written as the table it names",
      arcpy.Exists(os.path.join(gdb, "review_sep")) and res["written"] == 4)
real_summarize = S.summarize


def never(*a, **k):
    raise AssertionError("the grids were read")


S.summarize = never
try:
    raises("the shape field as the naming field is refused BEFORE the grids are read", S.PrismError,
           lambda: S.run(pts, [nc], os.path.join(gdb, "never6"), id_field="Shape"), "cannot name a feature")
finally:
    S.summarize = real_summarize
big = S.Feature(3000000000, "big", "point", pt.parts)
res = S.summarize(S.open_source([nc]), [big], summary=S.S_ALL)
S.write_table(res, [big], os.path.join(gdb, "review_big"))
names, rows = table_rows(os.path.join(gdb, "review_big"))
check("an object ID beyond the whole numbers of a LONG column is still written", rows[0][0] == 3000000000, rows[0][:2])
long_fc = os.path.join(gdb, "pts_long_name")
arcpy.management.CreateFeatureclass(gdb, "pts_long_name", "POINT", spatial_reference=nad83)
arcpy.management.AddField(long_fc, "Notes", "TEXT", field_length=300)
with arcpy.da.InsertCursor(long_fc, ["SHAPE@", "Notes"]) as cur:
    cur.insertRow([arcpy.PointGeometry(arcpy.Point(lon(2), lat(3)), nad83), "n" * 300])
    cur.insertRow([arcpy.PointGeometry(arcpy.Point(lon(HOLE[1]), lat(HOLE[0])), nad83), "on the cell with no data"])
dbf_out = os.path.join(work, "review_long.dbf")
m = Msgs()
res = S.run(long_fc, [nc], dbf_out, id_field="Notes", summary=S.S_YEAR, messages=m)
names, rows = table_rows(dbf_out)
check("a naming value longer than a dBASE table holds is cut to what it holds, and the table is written",
      len(rows) == 6 and len(rows[0][1]) == 254 and rows[0][1] == "n" * 254, len(rows[0][1]))
check("that run, to a dBASE table with a feature that has no values: the warning counts the feature, and no chart "
      "is offered",
      any("1 feature(s) have no values" in w for w in m.warn) and res["charts"] == [] and "-999" in (res["no_charts"] or ""),
      (m.warn, res["no_charts"]))

# the size of averages across the years counts every cell's numbers
keep_bytes = S.RESULT_BYTES
S.RESULT_BYTES = 2000
try:
    raises("averages across the years of more cells than the tool holds at once: refused, and the cells are named",
           S.PrismError, lambda: S.summarize(S.open_source([nc]), [poly], across_years=True), "three numbers for each of the 6 cells")
    check("while the same features without the averages are summarized",
          len(S.summarize(S.open_source([nc]), [poly], summary=S.S_YEAR)["rows"]) == 3)
finally:
    S.RESULT_BYTES = keep_bytes

# a run looks at the folder afresh
grow = os.path.join(work, "growing")
os.makedirs(grow)
write_grid(os.path.join(grow, "PRISM_ppt_stable_4kmM3_201901_bil.bil"), PPT[0], "EHdr")
a = S.run(pts, [grow], os.path.join(gdb, "review_grow1"))
write_grid(os.path.join(grow, "PRISM_ppt_stable_4kmM3_201902_bil.bil"), PPT[1], "EHdr")
b = S.run(pts, [grow], os.path.join(gdb, "review_grow2"))
check("a grid put in the folder between two runs is in the second run", (len(a["rows"]), len(b["rows"])) == (1, 2))

# ==========================================================================================================
#  K. the third review of 1 December 2026: one more reader, on the second round of fixes alone
# ==========================================================================================================
print("\nK. the third review")

# where the table goes
spaced = os.path.join(work, "my table.dbf")
spaced_folder = os.path.join(work, "my tables")
os.makedirs(spaced_folder)
check("a table whose own name has a space is turned away with the name that would do, in a folder as in a "
      "geodatabase (Jeff, 2 December 2026; the third review had let it through in a folder), and a space in "
      "the FOLDER's name is no fault",
      all("my_table would do" in (S.output_problem(t_) or "") for t_ in (spaced, os.path.join(work, "my table"),
                                                                         os.path.join(gdb, "my table")))
      and S.output_problem(os.path.join(spaced_folder, "plain")) is None
      and S.output_problem(os.path.join(spaced_folder, "plain.dbf")) is None,
      (S.output_problem(spaced), S.output_problem(os.path.join(gdb, "my table")),
       S.output_problem(os.path.join(spaced_folder, "plain"))))
raises("and the engine does not write it", S.PrismError, lambda: S.run(pts, [nc], spaced, summary=S.S_ALL),
       "my_table would do")
res = S.run(pts, [nc], os.path.join(spaced_folder, "plain"), summary=S.S_ALL)
names, rows = table_rows(os.path.join(spaced_folder, "plain.dbf"))
check("a table in a folder whose name has a space is written and read back",
      res["written"] == 4 and len(rows) == 4 and not os.path.exists(spaced), len(rows))
check("a geodatabase kept under a folder named like a geodatabase is turned away before any grid is read",
      ".gdb in it" in (S.output_problem(os.path.join(work, "My.gdb_exports", "inner.gdb", "t")) or "")
      and S.output_problem(os.path.join(gdb, "t")) is None,
      S.output_problem(os.path.join(work, "My.gdb_exports", "inner.gdb", "t")))

# a polygon that holds cell centers, none of them in the grid
beside = [(np.array([L.west - 5.0, L.west + 0.3 * L.cell, L.west + 0.3 * L.cell, L.west - 5.0]),
           np.array([L.north + 5.0, L.north + 5.0, L.north - 0.3 * L.cell, L.north - 0.3 * L.cell]))]
r, c, w, how = S.feature_cells(S.Feature(1, None, "polygon", beside), L)
tiny = [(np.array([cx(3) + 0.05, cx(3) + 0.1, cx(3) + 0.1, cx(3) + 0.05]),
         np.array([cy(5) + 0.1, cy(5) + 0.1, cy(5) + 0.05, cy(5) + 0.05]))]
r2, c2, w2, how2 = S.feature_cells(S.Feature(2, None, "polygon", tiny), L)
check("a large polygon beside the grid, one corner in an edge cell, holds centers but none of the grid's: it has "
      "no cells (the second round gave it the edge cell); a polygon too small to hold a center still takes the "
      "cell it lies in",
      len(r) == 0 and how == "inside" and S.holds_center(beside, L) and not S.holds_center(tiny, L)
      and how2 == "touched" and list(zip(r2.tolist(), c2.tolist())) == [(5, 3)], (len(r), how, how2, r2, c2))
rng = np.random.default_rng(7)
free = S.Lattice(L.west, L.north, L.cell)
agree, holds, holds_not = True, 0, 0
for k in range(400):
    n_ = int(rng.integers(3, 8))
    size = float(rng.choice([0.05, 0.2, 1.0, 6.0]))
    x0, y0 = L.west + rng.uniform(-4, 6), L.north - rng.uniform(-4, 6)
    ang = np.sort(rng.uniform(0, 2 * np.pi, n_))
    rad = size * rng.uniform(0.3, 1.0, n_)
    ring = [(x0 + rad * np.cos(ang), y0 + rad * np.sin(ang))]
    slow = len(S.polygon_cells(ring, free)[0]) > 0
    agree = agree and slow == S.holds_center(ring, L, rows_at_once=int(rng.choice([1, 3, 2000])))
    holds += int(slow)
    holds_not += int(not slow)
check("whether a polygon holds any cell center, in the grid or beyond it: 400 polygons, a few rows at a time, "
      "agree with the cells listed on a grid without edges", agree and holds > 50 and holds_not > 50, (holds, holds_not))

# a grid on PRISM's cells that reaches beyond PRISM's edge
edge = os.path.join(work, "beyond_edge")
os.makedirs(edge)
cell4 = 1.0 / 24
pad = np.arange(36, dtype="float32").reshape(6, 6) + 100.0
write_grid(os.path.join(edge, "PRISM_ppt_stable_4kmM3_201901_bil.bil"), pad, "EHdr", west=P.WEST - cell4,
           north=P.NORTH + cell4, cell=cell4)
corner = S.Feature(31, "corner", "point", [(np.array([P.WEST + 0.5 * cell4]), np.array([P.NORTH - 0.5 * cell4]))])
got = S.summarize(S.open_source([edge], max_age=0), [corner])["values"]["ppt"]["mean"]
check("a grid on PRISM's cells that begins a cell beyond PRISM's edge is read (the second round called it "
      "resampled), and PRISM's first cell has its value", near(got[0, 0], pad[1, 1], 1e-6), got)

# variables with nothing to give
m = Msgs()
res = S.run(pts, [more], os.path.join(gdb, "third_nosteps"), date_from="2021-01-01", date_to="2021-12-31",
            summary=S.S_ALL, messages=m)
check("a variable with no time step in the dates asked for is named in a warning",
      res["no_steps"] == ["tmean"] and any("tmean: the PRISM data hold no time step of it" in w_ for w_ in m.warn), m.warn)
void = dict(DATA)
void["tmean"] = np.full_like(TMEAN, P.FILL)
nc_void = os.path.join(work, "void.nc")
make_nc(nc_void, months, M, void)
m = Msgs()
S.run(pts, [nc_void], os.path.join(gdb, "third_void"), summary=S.S_YEAR, messages=m)
check("a variable with no value at any date of the netCDF file is named in a warning",
      any("tmean: the file holds no value of it at any date" in w_ for w_ in m.warn), m.warn)
m = Msgs()
S.run(pts, [nc_late], os.path.join(gdb, "third_ppt_only"), variables=["ppt"], summary=S.S_YEAR, messages=m)
check("a run of one variable says nothing of the file's last dates of another",
      not any("tmean" in t for t in m.info + m.warn), (m.info[:4], m.warn))
looked = []
real_has = S.NetcdfSource._has_values


def counted(self, code, index):
    looked.append(code)
    return real_has(self, code, index)


S.NetcdfSource._has_values = counted
try:
    s1 = S.open_source([nc_late])
    again = s1.empty_tail("tmean")
    s1.close()
    first_look = list(looked)
    st_ = os.stat(nc_late)
    os.utime(nc_late, (st_.st_atime, st_.st_mtime + 10))
    s1 = S.open_source([nc_late])
    after_change = s1.empty_tail("tmean")
    s1.close()
finally:
    S.NetcdfSource._has_values = real_has
check("the file's last dates are looked at once for a file as it stands, and again when the file has changed",
      again == 1 and first_look == [] and after_change == 1 and len(looked) > 0, (first_look, looked))

# whole numbers longer than a LONG column holds
big1 = S.Feature(3000000123, 3000000123, "point", pt.parts)
big2 = S.Feature(123456789012345, 123456789012345, "point", pt.parts)
res = S.summarize(S.open_source([nc]), [big1, big2], summary=S.S_ALL)
oid_name = arcpy.Describe(pts).OIDFieldName
want_ids = [[3000000123, 3000000123], [123456789012345, 123456789012345]]
S.write_table(res, [big1, big2], os.path.join(gdb, "third_big"), layer=pts, id_field=oid_name)
names, rows = table_rows(os.path.join(gdb, "third_big"))
check("the object ID chosen as the naming field, with IDs longer than a LONG column holds: both columns are "
      "written (the copy of the field stopped the run)",
      [[int(v) for v in r_[:2]] for r_ in rows] == want_ids, [r_[:2] for r_ in rows])
dbf_big = os.path.join(work, "third_big.dbf")
S.write_table(res, [big1, big2], dbf_big, layer=pts, id_field=oid_name)
names, rows = table_rows(dbf_big)
check("and in a dBASE table every digit of them is kept (a plain number column keeps twelve)",
      [[int(v) for v in r_[:2]] for r_ in rows] == want_ids and names[:2] == ["Feat_OID", "Feat_ID"], (names[:3], [r_[:2] for r_ in rows]))

# the warning of a variable with other years
other = os.path.join(work, "other_years")
os.makedirs(other)
for k in range(36):
    token = "%04d%02d" % (months[k].year, months[k].month)
    if months[k].year <= 2020:
        write_grid(os.path.join(other, "PRISM_ppt_stable_4kmM3_%s_bil.bil" % token), PPT[k], "EHdr")
    if months[k].year >= 2020:
        write_grid(os.path.join(other, "PRISM_tmean_stable_4kmM3_%s_bil.bil" % token), TMEAN[k], "EHdr")
m = Msgs()
res = S.run(pts, [other], os.path.join(gdb, "third_years"), summary=S.S_YEAR, across_years=True, messages=m)
check("two variables with two years each, not the same two: each is told its own years, and neither that it has "
      "fewer than the other",
      set(res["years_of"]) == {"ppt", "tmean"} and sum("which are not all the years" in w_ for w_ in m.warn) == 2
      and not any("fewer than" in w_ for w_ in m.warn)
      and any("ppt: its averages across the years are of 2 year(s), 2019 to 2020" in w_ for w_ in m.warn)
      and any("count of years" in w_ for w_ in m.warn), m.warn)
m = Msgs()
S.run(pts, [other], os.path.join(gdb, "third_years_wide"), summary=S.S_YEAR, across_years=True, layout=S.L_WIDE, messages=m)
check("the table with a row for each feature has no count of years, and the warning does not speak of one",
      any("which are not all the years" in w_ for w_ in m.warn) and not any("count of years" in w_ for w_ in m.warn), m.warn)
m = Msgs()
S.run(pts, [uneven], os.path.join(gdb, "third_periods"), across_years=True, messages=m)
check("a variable with no value for one of the twelve months of the year is told so",
      any("tmean" in w_ and "It has no value for 1 of the 12 periods" in w_ for w_ in m.warn), m.warn)

# the line chart's axis
res = S.run(pts, [nc], os.path.join(gdb, "third_chart"))
check("a line chart's axis is named for the period alone: Month, not First day of the month",
      [c_["x_title"] for c_ in res["charts"]] == ["Month", "Month"] and res["charts"][0]["kind"] == "line",
      [c_["x_title"] for c_ in res["charts"]])

# ==========================================================================================================
#  L. 2 December 2026, from Jeff's three checks in ArcGIS Pro: a table in a folder, and the tool in a model
# ==========================================================================================================
print("\nL. a table in a folder, and the tool in a model")
import mahalanobis as MH  # noqa: E402

plain_folder = os.path.join(work, "tables_L")
os.makedirs(plain_folder)
a_file = os.path.join(work, "one_file.geodatabase")
open(a_file, "w").close()
one_mdb = os.path.join(work, "one_file.mdb")                    # a database kept in one file, known only by being one
open(one_mdb, "w").close()
os.makedirs(os.path.join(spaced_folder, "out"))                 # a folder, and a table that is to carry its name
want = {
    os.path.join(plain_folder, "a"): os.path.join(plain_folder, "a.dbf"),
    os.path.join(spaced_folder, "plain3"): os.path.join(spaced_folder, "plain3.dbf"),
    os.path.join(work, "a_folder_to_come", "a"): os.path.join(work, "a_folder_to_come", "a.dbf"),
    os.path.join(spaced_folder, "out"): os.path.join(spaced_folder, "out.dbf"),
    plain_folder.replace("\\", "/") + "/a": plain_folder.replace("\\", "/") + "/a.dbf",
    "\\\\server\\share\\tables\\a": "\\\\server\\share\\tables\\a.dbf",
    os.path.join(plain_folder, "a.dbf"): None, os.path.join(plain_folder, "a.DBF"): None,
    os.path.join(plain_folder, "a.txt"): None, os.path.join(gdb, "a"): None, "memory\\a": None, "a": None,
    plain_folder + "\\": None, os.path.join(work, "x.gpkg", "a"): None, "\\\\server\\share": None,
    os.path.join(a_file, "a"): None, os.path.join(one_mdb, "a"): None, "%scratchFolder%\\a": None,
    os.path.join(plain_folder, "%Name of thing%"): None,
    os.path.join(work, "50% done", "a"): os.path.join(work, "50% done", "a.dbf"),
    "D:\\out\\%Name%_PRISM": None,
    os.path.join(work, "inner.gdb", "fds", "a"): None, "": None, None: None}
got_ = {k_: MH.folder_table_default(k_) for k_ in want}
check("a table given in a folder with no extension gets .dbf (ArcGIS takes it for an INFO table otherwise, and "
      "refuses a space anywhere in its path), also when a folder carries the same name; a geodatabase, the "
      "memory workspace, a database in one file, a bare name, a share with no folder, a path with a model's "
      "variable in it and a name that has an extension are left alone", got_ == want,
      {k_: v_ for k_, v_ in got_.items() if v_ != want[k_]})
check("a space in a folder table's own name is a fault with or without .dbf, and nowhere else",
      all("my_table would do" in (MH.folder_table_name_problem(os.path.join(plain_folder, n_)) or "")
          for n_ in ("my table", "my table.dbf"))
      and all(MH.folder_table_name_problem(t_) is None for t_ in (
          os.path.join(spaced_folder, "plain"), os.path.join(spaced_folder, "plain.dbf"),
          os.path.join(gdb, "my table"), "memory\\my table", "my table", os.path.join(plain_folder, "a"), "", None)))

# through ArcGIS, which makes its own check of the name between the tool's two
got = arcpy.jenness.SummarizePRISMData(in_features=pts, prism_data=nc, summarize_by=S.S_YEAR,
                                       out_table=os.path.join(spaced_folder, "from_arcpy"))
check("through arcpy, a table with no extension in a folder whose name has a space: written as a dBASE table "
      "(ArcGIS refused it with ERROR 000734, of INFO tables and coverages)",
      got.getOutput(0).lower().endswith("my tables\\from_arcpy.dbf") and arcpy.Exists(got.getOutput(0))
      and int(got.getOutput(1)) == 12, got.getOutput(0))
for given in ("my table", "my table.dbf"):
    try:
        arcpy.jenness.SummarizePRISMData(in_features=pts, prism_data=nc, out_table=os.path.join(plain_folder, given))
        check("through arcpy, a table named %r in a folder: refused" % given, False, "it ran")
    except arcpy.ExecuteError:
        # "Parameters are not valid": turned away by the dialog's check, before the tool ran (the engine
        # refuses with the same sentence, so the sentence alone would not tell the two apart)
        check("through arcpy, a table named %r in a folder: refused with the name that would do" % given,
              "my_table would do" in arcpy.GetMessages(2) and "000734" not in arcpy.GetMessages(2)
              and "Parameters are not valid" in arcpy.GetMessages(2)
              and not os.path.exists(os.path.join(plain_folder, "my table.dbf")), arcpy.GetMessages(2)[:300])
try:
    got = arcpy.management.CopyRows(os.path.join(spaced_folder, "from_arcpy.dbf"), os.path.join(spaced_folder, "out"))
    info_refused = False
except arcpy.ExecuteError:
    info_refused = "000734" in arcpy.GetMessages(2)
got = arcpy.jenness.SummarizePRISMData(in_features=pts, prism_data=nc, summarize_by=S.S_ALL,
                                       out_table=os.path.join(spaced_folder, "out"))
check("through arcpy, a table named as a folder beside it is named: written as out.dbf (Esri's Copy Rows shows "
      "what ArcGIS makes of the bare name: ERROR 000734)",
      info_refused and got.getOutput(0).lower().endswith("my tables\\out.dbf") and arcpy.Exists(got.getOutput(0)),
      (info_refused, got.getOutput(0)))

# every tool of the toolbox that writes a table
marked, unmarked, broke = [], [], []
for cls in pyt.Toolbox().tools:
    try:
        tables = pyt._output_tables(cls().getParameterInfo())
    except Exception as e_:                                      # noqa: BLE001
        broke.append((cls.__name__, str(e_)[:80]))
        continue
    if tables:
        (marked if getattr(cls, "folder_tables", False) else unmarked).append(cls.__name__)
    elif getattr(cls, "folder_tables", False):
        unmarked.append(cls.__name__ + " (marked, and writes no table)")
check("every tool of the toolbox that writes a table carries the rule: twelve of them",
      not unmarked and not broke and sorted(marked) == sorted([
          "MahalanobisRaster", "MahalanobisPoints", "MahalanobisCovariance", "AspectZonalStatisticsAsTable",
          "SlopeZonalStatisticsAsTable", "WeightedSummaryStatistics", "ClassificationAccuracy",
          "LoadBurnSeverityBundle", "SummarizePRISMData", "SummarizeERA5Data", "WeatherStationData",
          "SummarizeWeatherStationData"]),
      (unmarked, broke, marked))
wrong = []
n_tables = 0


def ticked(params):
    """The Mahalanobis tools empty a table's box until its "Generate ..." box is ticked."""
    for p_ in params:
        if p_.name.startswith("gen_"):
            p_.value = True


for name_ in marked:
    tool_ = getattr(pyt, name_)()
    for which in range(len(pyt._output_tables(tool_.getParameterInfo()))):
        n_tables += 1
        # REAL parameters, and the tool's own two functions: the name with no extension, then a name with a space
        params_ = tool_.getParameterInfo()
        tp = pyt._output_tables(params_)[which]
        ticked(params_)
        tp.value = os.path.join(spaced_folder, "t_%s" % tp.name)
        try:
            tool_.updateParameters(params_)
        except Exception as e_:                                  # noqa: BLE001
            wrong.append((name_, tp.name, "updateParameters: %s" % e_))
            continue
        if not str(tp.valueAsText or "").lower().endswith("t_%s.dbf" % tp.name.lower()):
            wrong.append((name_, tp.name, "no .dbf: %s" % tp.valueAsText))
        params_ = tool_.getParameterInfo()
        tp = pyt._output_tables(params_)[which]
        ticked(params_)
        tp.value = os.path.join(plain_folder, "my table")
        try:
            tool_.updateParameters(params_)
            tool_.updateMessages(params_)
        except Exception as e_:                                  # noqa: BLE001
            wrong.append((name_, tp.name, "updateMessages: %s" % e_))
            continue
        # the rule's own sentence, except where the tool has a reason of its own that comes first
        said = "file geodatabase" if name_ == "LoadBurnSeverityBundle" else "my_table would do"
        if not (tp.hasError() and said in (tp.message or "")):
            wrong.append((name_, tp.name, "a name with a space: %s | %s" % (tp.valueAsText, tp.message)))
check("each of their table parameters, as REAL ArcGIS parameters through the tool's own updateParameters and "
      "updateMessages: .dbf is put on a name in a folder, and a name with a space is an error (%d parameters)"
      % n_tables, not wrong and n_tables >= 17, wrong)

# the tool in a model, with real parameters: ArcGIS's own check has not spoken, and the file is not there
real_params = tool.getParameterInfo()
RP = {p_.name: p_ for p_ in real_params}
RP["in_features"].value = pts
RP["out_table"].value = os.path.join(gdb, "model_out")
RP["prism_data"].values = [grow]                 # a folder that holds precipitation only
tool.updateParameters(real_params)
only_ppt = list(RP["variables"].filter.list)
RP["prism_data"].values = [os.path.join(work, "a_model_writes_this.nc")]
tool.updateParameters(real_params)
tool.updateMessages(real_params)
check("real parameters, PRISM data that are not on disk and no word from ArcGIS's own check, as in a model: a "
      "warning and no error",
      RP["prism_data"].hasWarning() and not RP["prism_data"].hasError()
      and "a_model_writes_this.nc yet" in RP["prism_data"].message and not RP["out_table"].hasError(),
      (RP["prism_data"].message, RP["out_table"].message))
check("and the list of variables, cut to precipitation by the data chosen before, is PRISM's nine again, so "
      "that a variable of the file to come can be chosen (it stayed cut)",
      only_ppt == [ppt_label] and list(RP["variables"].filter.list) == list(P.LABELS),
      (only_ppt, list(RP["variables"].filter.list)))

# what is there for ArcGIS without being a file on disk is no "file to come": one raster of a geodatabase
one_raster = os.path.join(rasters, "PRISM_ppt_stable_4kmM3_201901_bil")
real_params = tool.getParameterInfo()
RP = {p_.name: p_ for p_ in real_params}
RP["in_features"].value = pts
RP["out_table"].value = os.path.join(gdb, "model_out2")
RP["prism_data"].values = [one_raster]
tool.updateParameters(real_params)
tool.updateMessages(real_params)
d = Dialog().opened()
d.sets("in_features", pts).sets("prism_data", [one_raster])
errs, warns = d.messages()
check("one raster of a geodatabase, which ArcGIS finds and its own check passes: still the tool's ERROR that "
      "says to give the geodatabase, with real parameters and in the dialog (it had become the warning of a "
      "file to come, and the run failed later)",
      arcpy.Exists(one_raster) and not os.path.exists(one_raster)
      and RP["prism_data"].hasError() and "one raster of a geodatabase" in RP["prism_data"].message
      and "one raster of a geodatabase" in (errs.get("prism_data") or "") and "prism_data" not in warns,
      (RP["prism_data"].message, errs, warns))
check("absent() names a file, a folder or a geodatabase that is not there, and nothing that is there or that "
      "lies inside a geodatabase or the memory workspace",
      S.absent([nc, plain_folder, gdb, one_raster, os.path.join(rasters, "no_such_raster"), "memory\\ras"]) == []
      and S.absent(os.path.join(work, "no.nc") + ";" + nc) == [os.path.join(work, "no.nc")]
      and S.absent([os.path.join(work, "no_such.gdb"), os.path.join(work, "no_folder")])
      == [os.path.join(work, "no_such.gdb"), os.path.join(work, "no_folder")])

# a tool's own suggestion must pass the rule
mr = pyt.MahalanobisRaster()
params_ = mr.getParameterInfo()
MP = {p_.name: p_ for p_ in params_}
MP["out_raster"].value = os.path.join(plain_folder, "my maha.tif")
MP["gen_mean"].value = True
mr.updateParameters(params_)
mr.updateMessages(params_)
check("Mahalanobis Distance Raster beside a raster whose name has a space: the table it suggests has "
      "underscores, and is not refused (it suggested my maha_Means and then refused it)",
      os.path.basename(MP["save_mean"].valueAsText or "") == "my_maha_Means.dbf"
      and "would do" not in (MP["save_mean"].message or ""), (MP["save_mean"].valueAsText, MP["save_mean"].message))
check("a suggested name is known again once .dbf is on it",
      pyt._same_suggestion(os.path.join(plain_folder, "x.dbf"), os.path.join(plain_folder, "x"))
      and pyt._same_suggestion(os.path.join(gdb, "x"), os.path.join(gdb, "x")) and pyt._same_suggestion(None, None)
      and not pyt._same_suggestion(os.path.join(plain_folder, "y.dbf"), os.path.join(plain_folder, "x"))
      and not pyt._same_suggestion(os.path.join(plain_folder, "x"), None)
      and not pyt._same_suggestion(os.path.join(gdb, "x.dbf"), os.path.join(gdb, "x")))

# ---- after the second reader of 2 December 2026 ----------------------------------------------------------
# a model's variable is a NAME BETWEEN TWO percent signs; the dialog leaves such a path alone, the running
# tool judges every path, and one percent sign is a folder's own
pct = os.path.join(work, "100%")
os.makedirs(pct)
half = os.path.join(work, "50% done")
os.makedirs(half)
check("a model's variable is a name between two percent signs, and one percent sign is none",
      all(MH.has_model_variable(t_) for t_ in ("%scratchGDB%\\t", "%scratchFolder%/t", "D:\\out\\%Name of thing%_PRISM"))
      and not any(MH.has_model_variable(t_) for t_ in (os.path.join(pct, "t"), os.path.join(half, "t"), "D:\\50%\\60%\\t",
                                                         "D:\\plain\\t", "", None)))
real_params = tool.getParameterInfo()
RP = {p_.name: p_ for p_ in real_params}
RP["in_features"].value = pts
RP["prism_data"].values = [nc]
RP["out_table"].value = "%scratchGDB%\\%Name.of thing%"
tool.updateParameters(real_params)
tool.updateMessages(real_params)
check("the dialog leaves a table whose path holds a model's variable as it is: no .dbf, no complaint of the "
      "space or the dot in the variable's name (the model puts the value in when it runs)",
      RP["out_table"].valueAsText == "%scratchGDB%\\%Name.of thing%" and not RP["out_table"].hasError(),
      (RP["out_table"].valueAsText, RP["out_table"].message))
check("the running tool judges every path: under a folder named 100% the checks are all made (they were "
      "skipped for any percent sign), and a name with a space is refused there as anywhere",
      "my_table would do" in (S.output_problem(os.path.join(pct, "my table")) or "")
      and ".txt" in (S.output_problem(os.path.join(pct, "t.txt")) or "")
      and S.output_problem(os.path.join(pct, "g.gdb", "fds", "t")) is not None
      and S.output_problem(os.path.join(pct, "t.dbf")) is None,
      (S.output_problem(os.path.join(pct, "t.txt")), S.output_problem(os.path.join(pct, "g.gdb", "fds", "t"))))
real_params = tool.getParameterInfo()
RP = {p_.name: p_ for p_ in real_params}
RP["in_features"].value = pts
RP["prism_data"].values = [nc]
RP["out_table"].value = os.path.join(pct, "t.txt")
tool.updateParameters(real_params)
tool.updateMessages(real_params)
check("and so does the dialog, for a table under a folder named 100%",
      RP["out_table"].hasError() and ".txt" in (RP["out_table"].message or ""), RP["out_table"].message)
got = arcpy.jenness.SummarizePRISMData(in_features=pts, prism_data=nc, summarize_by=S.S_ALL,
                                       out_table=os.path.join(half, "t"))
check("through arcpy, a table with no extension under a folder named '50% done': written as t.dbf (the first "
      "form of the rule left it to ArcGIS, which refused it for the space: ERROR 000734)",
      got.getOutput(0).lower().endswith("50% done\\t.dbf") and arcpy.Exists(got.getOutput(0)), got.getOutput(0))


# a file to come excuses only itself
def in_a_model(data):
    """What the dialog says of the PRISM data when ArcGIS's own check has said nothing, as in a model: real
    parameters, the tool's own two functions."""
    ps_ = tool.getParameterInfo()
    R_ = {p_.name: p_ for p_ in ps_}
    R_["in_features"].value = pts
    R_["out_table"].value = os.path.join(gdb, "model_out3")
    R_["prism_data"].values = list(data)
    tool.updateParameters(ps_)
    tool.updateMessages(ps_)
    q_ = R_["prism_data"]
    return ("error" if q_.hasError() else "warning" if q_.hasWarning() else "nothing"), (q_.message or "")


nc_later, nc_later2 = os.path.join(work, "written_later.nc"), os.path.join(work, "written_later_2.nc")
folder_later = os.path.join(work, "grids_to_come")
said = {
    "a raster of a geodatabase, then a folder to come": in_a_model([one_raster, folder_later]),
    "a folder to come, then a raster of a geodatabase": in_a_model([folder_later, one_raster]),
    "one file that is no netCDF file, with a folder to come": in_a_model([one_tif, folder_later]),
    "a netCDF file that is there, with one to come": in_a_model([nc, nc_later]),
    "a folder that is there, with a netCDF file to come": in_a_model([grow, nc_later]),
    "two netCDF files to come": in_a_model([nc_later, nc_later2]),
}
wanted = {
    "a raster of a geodatabase, then a folder to come": "one raster of a geodatabase",
    "a folder to come, then a raster of a geodatabase": "one raster of a geodatabase",
    "one file that is no netCDF file, with a folder to come": "is one file",
    "a netCDF file that is there, with one to come": "not both",
    "a folder that is there, with a netCDF file to come": "not both",
    "two netCDF files to come": "not both",
}
check("in a model, PRISM data to come do not excuse what is wrong with the rest of the list: each of these "
      "is the ERROR it would be at the run (one path to come had turned them all into the warning)",
      all(said[k_][0] == "error" and wanted[k_] in said[k_][1] for k_ in wanted),
      {k_: v_ for k_, v_ in said.items() if not (v_[0] == "error" and wanted[k_] in v_[1])})
kind_, text_ = in_a_model([grow, folder_later])
check("a folder that is there and holds PRISM grids, with a folder to come: the warning, and it names the "
      "folder to come alone",
      kind_ == "warning" and "grids_to_come yet" in text_ and "growing" not in text_, (kind_, text_))
check("to_come(): nothing to come and no fault when all the data are there; the paths to come and no fault "
      "for a file or a folder alone",
      S.to_come([nc]) == ([], None) and S.to_come([grow, rasters]) == ([], None)
      and S.to_come([nc_later]) == ([nc_later], None) and S.to_come([folder_later, grow]) == ([folder_later], None))

# what arcpy.Exists alone finds: one band of a raster file is no file on disk, and no file to come
band = one_tif + "\\Band_1"
check("one band of a raster file, which only ArcGIS finds, is not counted as a file to come",
      arcpy.Exists(band) and not os.path.exists(band) and S.absent([band]) == []
      and S.absent([band + "_no"]) == [band + "_no"], (arcpy.Exists(band), S.absent([band]), S.absent([band + "_no"])))

# what earlier data left behind in the dialog, when the data chosen next are yet to be written
later = os.path.join(work, "to_come.nc")
d = Dialog().opened()
d.sets("in_features", pts).sets("prism_data", [ann])
cut = list(d.b["summarize_by"].filter.list)
filled = (d.b["date_from"].value, d.b["date_to"].value, list(d.b["variables"].value or []))
d.b["prism_data"].in_model = True
d.sets("prism_data", [later])
errs, warns = d.messages()
check("annual data chosen, then a file to come: every way to summarize is offered again, the first and last "
      "day the tool had filled in are emptied and so are the variables it had checked (the file arrived "
      "holding other years, and the run found no time step in the span of dates)",
      len(cut) < len(S.SUMMARIES) and None not in filled[:2] and filled[2]
      and d.b["summarize_by"].filter.list == list(S.SUMMARIES)
      and d.b["date_from"].value is None and d.b["date_to"].value is None and not d.b["variables"].value
      and d.b["variables"].filter.list == list(P.LABELS) and errs == {} and "to_come.nc yet" in (warns.get("prism_data") or ""),
      (cut, filled, d.b["summarize_by"].filter.list, d.b["date_from"].value, d.b["variables"].value, errs, warns))
d = Dialog().opened()
d.sets("in_features", pts).sets("prism_data", [nc]).sets("date_from", datetime.datetime(2020, 1, 1))
d.b["prism_data"].in_model = True
d.sets("prism_data", [later])
check("a first day the user gave is kept; the last day, which the tool had filled in, is emptied",
      d.b["date_from"].value == datetime.datetime(2020, 1, 1) and d.b["date_to"].value is None,
      (d.b["date_from"].value, d.b["date_to"].value))
d.b["prism_data"].in_model = False
d.sets("prism_data", [nc])
check("and when data that are there are chosen again, their variables and days are filled in as before",
      d.b["variables"].value == [ppt_label, tmean_label] and d.b["date_to"].value == datetime.datetime(2021, 12, 31),
      (d.b["variables"].value, d.b["date_to"].value))

# a variable the data lack: ArcGIS says so on the list; the tool adds nothing about dates
lacking = [l_ for l_ in P.LABELS if l_ not in (ppt_label, tmean_label)][0]
d = Dialog().opened(in_features=pts, prism_data=[nc], variables=[lacking])
errs, warns = d.messages()
check("a script asks for a variable the data lack: the tool no longer adds that no time step lies in the span "
      "of dates (none was given)", d.b["variables"].value == [lacking] and "summarize_by" not in errs, errs)

# the three tools that recognize their own suggested table name, with real parameters: a second layer gets
# its own name once .dbf is on the first suggestion
arcpy.env.workspace = plain_folder
stuck = []
for cls_name, in_name, tail in (("AspectZonalStatisticsAsTable", "in_zone_data", "_AspectZonal"),
                                ("SlopeZonalStatisticsAsTable", "in_zone_data", "_SlopeZonal"),
                                ("WeightedSummaryStatistics", "in_features", "_WeightedStats")):
    t_ = getattr(pyt, cls_name)()
    ps_ = t_.getParameterInfo()
    R_ = {p_.name: p_ for p_ in ps_}
    R_[in_name].value = polys
    t_.updateParameters(ps_)
    one_ = os.path.basename(R_["out_table"].valueAsText or "")
    was_altered = R_["out_table"].altered
    R_[in_name].value = lines
    t_.updateParameters(ps_)
    two_ = os.path.basename(R_["out_table"].valueAsText or "")
    if not (one_ == "polys" + tail + ".dbf" and was_altered and two_ == "lines_utm" + tail + ".dbf"):
        stuck.append((cls_name, one_, was_altered, two_))
arcpy.env.workspace = gdb
check("Aspect and Slope Zonal Statistics and Weighted Summary Statistics, in a folder: the table suggested "
      "for one layer gets .dbf, and is still known as the tool's own suggestion when another layer is chosen "
      "(a real parameter that holds a value says it was altered)", not stuck, stuck)

# ---- after the third reader of 2 December 2026 -----------------------------------------------------------
# beside data to come, only what is wrong with a path BY ITSELF is an error; what the data hold is a matter
# for the whole list, which cannot be judged until the rest is written
def in_a_model(data, time_step=None):                           # noqa: F811
    """As above, with a time step asked for."""
    ps_ = tool.getParameterInfo()
    R_ = {p_.name: p_ for p_ in ps_}
    R_["in_features"].value = pts
    R_["out_table"].value = os.path.join(gdb, "model_out4")
    R_["prism_data"].values = list(data)
    if time_step:
        R_["time_step"].value = time_step
    tool.updateParameters(ps_)
    tool.updateMessages(ps_)
    q_ = R_["prism_data"]
    return ("error" if q_.hasError() else "warning" if q_.hasWarning() else "nothing"), (q_.message or "")


empty_there = os.path.join(work, "empty_there")
os.makedirs(empty_there)
said = {
    "a folder that is there and holds no grid yet, with a folder to come": in_a_model([empty_there, folder_later]),
    "an empty folder, with a folder to come inside it": in_a_model([empty_there, os.path.join(empty_there, "sub")]),
    "a folder of monthly grids with a folder to come, daily grids asked for":
        in_a_model([grow, folder_later], time_step=P.STEP_DAILY),
}
alone = {}
for what_, data_, step_ in (("empty", [empty_there], None), ("monthly", [grow], P.STEP_DAILY)):
    try:
        S.outline(data_, step_)
        alone[what_] = None
    except S.PrismError as e_:
        alone[what_] = str(e_)
check("in a model, what the data that are there HOLD is not judged beside data to come: each of these is the "
      "WARNING, for the run can succeed once the rest is written (looked at alone they are faults, and for a "
      "while they were errors here)",
      all(v_[0] == "warning" and " yet" in v_[1] for v_ in said.values())
      and "No PRISM grid was found" in (alone["empty"] or "") and "no daily grids" in (alone["monthly"] or "").lower(),
      ({k_: v_ for k_, v_ in said.items() if v_[0] != "warning"}, alone))
said = {ext_: in_a_model([os.path.join(work, "to_come" + ext_)]) for ext_ in (".tif", ".bil", ".zip", ".TIF")}
check("a path to come whose name is one grid file's or a zip file's is an error already: whatever is written "
      "there, the tool reads no single file but its netCDF file",
      all(v_[0] == "error" and "is one file" in v_[1] for v_ in said.values())
      and in_a_model([os.path.join(work, "to_come.gdb")])[0] == "warning"
      and in_a_model([os.path.join(work, "grids.v2")])[0] == "warning", said)

# the lists of time steps and resolutions go back to PRISM's own as well
d = Dialog().opened()
d.sets("in_features", pts).sets("prism_data", [nc])
cut = (list(d.b["time_step"].filter.list), list(d.b["resolution"].filter.list))
d.b["prism_data"].in_model = True
d.sets("prism_data", [later])
check("data chosen, then a file to come: the lists of time steps and resolutions, cut to the earlier data's, "
      "are PRISM's own again",
      len(cut[0]) == 1 and len(cut[1]) == 1 and d.b["time_step"].filter.list == list(P.TIME_STEPS)
      and d.b["resolution"].filter.list == list(P.RESOLUTIONS),
      (cut, d.b["time_step"].filter.list, d.b["resolution"].filter.list))

# two percent signs in the name of a folder that is on disk are the folder's own
encoded = os.path.join(work, "My%20Project%20Files")
os.makedirs(encoded)
check("a folder on disk whose own name holds two percent signs is no model's variable: a table in it gets "
      ".dbf and its name is judged; a name that is not on disk still passes for a variable",
      not MH.has_model_variable(os.path.join(encoded, "t")) and not MH.has_model_variable(os.path.join(encoded, "my table"))
      and MH.folder_table_default(os.path.join(encoded, "t")) == os.path.join(encoded, "t.dbf")
      and "my_table would do" in (MH.folder_table_name_problem(os.path.join(encoded, "my table")) or "")
      and MH.has_model_variable(os.path.join(encoded, "%Name%_PRISM"))
      and MH.has_model_variable(os.path.join(work, "%Folder of the run%", "t"))
      and MH.has_model_variable("%scratchGDB%\\t"))

# a variable the user checked is the user's: it stays while the data are to come, and when they arrive
def model_validates_again(d_):
    """The pass a model makes on a step whose dialog the user has closed, and may make again when the step
    before hands its output over: the tool's validation with the box of the PRISM data unvalidated, though the
    user changed nothing in it. (Inferred from Jeff's Model10 of 2 December 2026, which stored no variable
    after he had checked one: only such a pass emptied them. A model stores every value it holds as altered,
    as the model's own file shows.)"""
    for b_ in d_.boxes:
        if b_.value not in (None, "", []):
            b_.altered = True
    d_.b["prism_data"].hasBeenValidated = False
    d_.tool.updateParameters(d_.boxes)
    d_.b["prism_data"].hasBeenValidated = True


tmax_label = P.BY_CODE["tmax"].label
three = os.path.join(work, "three_variables.nc")
make_nc(three, months, M, {"ppt": PPT, "tmean": TMEAN, "tmax": TMEAN})
arrives = os.path.join(work, "model_run.nc")
d = Dialog().opened()
d.sets("in_features", pts)
d.b["prism_data"].in_model = True
d.sets("prism_data", [arrives]).sets("variables", [tmean_label])
model_validates_again(d)
errs, warns = d.messages()
check("in a model, a variable checked for a file to come stays checked when the model validates the step "
      "again (it was emptied, the model stored none, and the run summarized every variable of the file)",
      d.b["variables"].value == [tmean_label] and errs == {} and "model_run.nc yet" in (warns.get("prism_data") or ""),
      (d.b["variables"].value, errs, warns))
shutil.copyfile(three, arrives)
model_validates_again(d)
errs, warns = d.messages()
check("and when the earlier step has written the file, which holds that variable and two more, it is still "
      "the only one checked (every variable of the data was checked again whenever the data changed)",
      d.b["variables"].value == [tmean_label] and len(d.b["variables"].filter.list) == 3
      and tmax_label in d.b["variables"].filter.list and errs == {} and warns.get("prism_data") is None,
      (d.b["variables"].value, d.b["variables"].filter.list, errs, warns))
d = Dialog().opened()
d.sets("in_features", pts).sets("prism_data", [nc]).sets("variables", [tmean_label]).sets("prism_data", [three])
held = list(d.b["variables"].value or [])
d.sets("prism_data", [ann])
check("in the dialog too: a variable the user checked stays checked when other data that hold it are chosen, "
      "and gives way to every variable of data that do not hold it",
      held == [tmean_label] and d.b["variables"].value == [ppt_label], (held, d.b["variables"].value))
d = Dialog().opened()
d.sets("in_features", pts).sets("prism_data", [nc])
own = list(d.b["variables"].value or [])
d.sets("prism_data", [three])
check("variables the tool itself had checked give way to every variable of the data chosen next, as before: "
      "a third variable of the new data is checked with the two",
      own == [ppt_label, tmean_label] and not d.b["variables"].altered
      and sorted(d.b["variables"].value or []) == sorted([ppt_label, tmean_label, tmax_label]),
      (own, d.b["variables"].altered, d.b["variables"].value))
d.sets("variables", [ppt_label]).sets("variables", None).sets("prism_data", [nc])
check("and a list the user checked and then emptied is the tool's again: every variable of the data chosen next",
      d.b["variables"].value == [ppt_label, tmean_label], d.b["variables"].value)

# a suggested name is a free name: in a folder too, where a table is name.dbf, a feature class name.shp and a
# raster name.tif, and ArcGIS, asked whether folder\name exists, finds none of them
import re  # noqa: E402

free_dir = os.path.join(work, "free names")
os.makedirs(os.path.join(free_dir, "grid_folder"))
for f_ in ("tbl.dbf", "fc.shp", "ras.tif", "ras.tif.aux.xml", "two.dbf", "two_2.DBF", "notes.txt"):
    open(os.path.join(free_dir, f_), "w").close()
asked = ("tbl", "fc", "ras", "two", "TBL", "new", "grid_folder", "notes", "ras.tif")
names = {b_: os.path.basename(pyt._unique_name(b_, free_dir)) for b_ in asked}
check("in a folder a suggested name is free of every file and folder of that name, whatever the extension: "
      "beside tbl.dbf it is tbl_2, beside two.dbf and two_2.DBF it is two_3 (the same name was suggested again "
      "after every run)",
      names == {"tbl": "tbl_2", "fc": "fc_2", "ras": "ras_2", "two": "two_3", "TBL": "TBL_2", "new": "new",
                "grid_folder": "grid_folder_2", "notes": "notes_2", "ras.tif": "ras.tif_2"}, names)
check("in a geodatabase, in a folder that is not there and with no workspace, a name is chosen as before",
      pyt._unique_name("pts_utm", gdb) == os.path.join(gdb, "pts_utm_2")
      and pyt._unique_name("not_there_yet", gdb) == os.path.join(gdb, "not_there_yet")
      and pyt._unique_name("a", os.path.join(work, "no such folder")) == os.path.join(work, "no such folder", "a")
      and pyt._unique_name("a", None) == "a",
      (pyt._unique_name("pts_utm", gdb), pyt._unique_name("a", os.path.join(work, "no such folder")), pyt._unique_name("a", None)))

# Summarize PRISM Data: the table it suggests is free after a run has written the one it suggested before
d = Dialog().opened()
d.sets("in_features", pts)
first_ = d.b["out_table"].value
arcpy.management.CreateTable(os.path.dirname(first_), os.path.basename(first_))      # the run writes it
d.sets("summarize_by", S.S_YEAR)                                                      # any later pass
second_ = d.b["out_table"].value
check("when a run has written the table the tool suggested, the next pass suggests a free name in the same "
      "place (the name stayed, and the next run replaced the table or was refused)",
      second_ != first_ and os.path.dirname(second_) == os.path.dirname(first_) == gdb and not arcpy.Exists(second_)
      and re.match(r"^pts_utm_PRISM(_\d+)?$", os.path.basename(first_)) is not None
      and re.match(r"^pts_utm_PRISM_\d+$", os.path.basename(second_)) is not None and not d.b["out_table"].altered,
      (first_, second_, d.b["out_table"].altered))
arcpy.management.Delete(first_)
d.sets("summarize_by", S.S_EACH)
check("and when that table is gone again, so is the number on the name", d.b["out_table"].value == first_,
      (first_, d.b["out_table"].value))
arcpy.env.workspace = free_dir
d = Dialog().opened()
d.sets("in_features", pts)
first_ = d.b["out_table"].value
arcpy.management.CreateTable(free_dir, os.path.basename(first_))
d.sets("summarize_by", S.S_YEAR)
second_ = d.b["out_table"].value
arcpy.env.workspace = gdb
check("the same in a folder, where the table is a dBASE file: pts_utm_PRISM.dbf, then pts_utm_PRISM_2.dbf",
      first_ == os.path.join(free_dir, "pts_utm_PRISM.dbf") and second_ == os.path.join(free_dir, "pts_utm_PRISM_2.dbf"),
      (first_, second_))
# a table the user placed stays where it is, under the name it has, though a table of that name is there
placed = os.path.join(free_dir, "pts_utm_PRISM.dbf")
d = Dialog().opened()
d.sets("in_features", pts).sets("out_table", placed)
d.sets("summarize_by", S.S_YEAR).sets("in_features", polys)
check("a table the user placed is the user's: neither renamed nor moved on a later pass or when other features "
      "are chosen, though a table of that name is already there (the fault of 30 November 2026 must not return)",
      d.b["out_table"].value == placed and arcpy.Exists(placed), (d.b["out_table"].value, arcpy.Exists(placed)))
d = Dialog().opened(in_features=pts, prism_data=[nc], out_table=placed)
d.sets("summarize_by", S.S_YEAR)
check("and so is a table given by a script, a model or a dialog opened from History",
      d.b["out_table"].value == placed, d.b["out_table"].value)

# ---- the table as comma-separated text (Jeff, 2 December 2026) -----------------------------------------------
# "I want tools that output tables to create .CSV files if the user types that and if they specify a folder."
# A value that could not be worked out is an empty cell, the columns keep their names at full length, and the
# types of the columns are in the folder's schema.ini. The shared routine has its own suite (csv_tables_test).
csv_dir = os.path.join(work, "csv tables")
os.makedirs(csv_dir)


def same_tables(a, b):
    """True when two tables have the same columns, in name and type, and the same rows."""
    na, ra = table_rows(a)
    nb, rb = table_rows(b)
    ta = [f.type for f in arcpy.ListFields(a) if f.type != "OID"]
    tb = [f.type for f in arcpy.ListFields(b) if f.type != "OID"]
    if (na, ta) != (nb, tb) or len(ra) != len(rb):
        return False
    for x, y in zip(ra, rb):
        for u, v in zip(x, y):
            if isinstance(u, float) and isinstance(v, float):
                if abs(u - v) > 1e-12 * max(1.0, abs(v)):
                    return False
            elif u != v:
                return False
    return True


m = Msgs()
by_year = os.path.join(csv_dir, "by_year.csv")
res = S.run(pts, [nc], by_year, id_field="Name", summary=S.S_YEAR, messages=m, layer_name="pts_utm")
S.run(pts, [nc], os.path.join(gdb, "csv_twin_long"), id_field="Name", summary=S.S_YEAR, messages=Msgs())
check("a table asked for as .csv in a folder is written as that file, and the run says so, with no word of -999",
      res["table"] == by_year and os.path.isfile(by_year) and res["written"] == 12
      and any("Wrote " + by_year in t for t in m.info) and not any("-999" in t for t in m.info) and not m.warn,
      (res["table"], m.warn))
check("the .csv has the columns of the geodatabase table, in name and type (the dates as dates), and the same rows",
      same_tables(by_year, os.path.join(gdb, "csv_twin_long"))
      and table_rows(by_year)[0] == ["Feat_OID", "Name", "Period", "Start_Date", "End_Date", "Year", "N_Steps",
                                     "N_Expected", "N_Provis", "ppt", "ppt_n", "tmean", "tmean_n"],
      (table_rows(by_year)[0], [f.type for f in arcpy.ListFields(by_year)]))
md = arcpy.metadata.Metadata(by_year)
check("and its metadata, kept beside the file, says how it was made and that no value is an empty cell there",
      os.path.isfile(by_year + ".xml") and S.TOOL in (md.summary or "")
      and "an empty cell in comma-separated text" in (md.description or ""), (md.summary or "")[:200])
m = Msgs()
res = S.run(far_fc, [nc], os.path.join(csv_dir, "far.csv"), summary=S.S_ALL, messages=m)
names, rows = table_rows(res["table"])
raw_ = open(res["table"], encoding="utf-8-sig").read()
check("a point outside the data and a point on a cell with no data: EMPTY CELLS in the .csv, which ArcGIS reads as "
      "NULL, where a dBASE table has -999",
      len(rows) == 3 and rows[0][names.index("tmean")] is None and rows[2][names.index("tmean")] is None
      and rows[1][names.index("tmean")] > 0 and "-999" not in raw_
      and raw_.splitlines()[1].endswith(",,36") and any("outside the PRISM data" in t for t in m.warn), (rows, raw_[:300]))
S.run(pts, [nc], os.path.join(gdb, "csv_twin_wide"), layout=S.L_WIDE, summary=S.S_YEAR, messages=Msgs())
res = S.run(pts, [nc], os.path.join(csv_dir, "wide.csv"), layout=S.L_WIDE, summary=S.S_YEAR, messages=Msgs())
check("with a row for each feature the .csv has the column names of the geodatabase table at full length "
      "(ppt_2019, where the dBASE table has PP_2019)",
      same_tables(res["table"], os.path.join(gdb, "csv_twin_wide"))
      and table_rows(res["table"])[0] == ["Feat_OID", "ppt_2019", "ppt_2020", "ppt_2021", "tmean_2019", "tmean_2020",
                                          "tmean_2021"], table_rows(res["table"])[0])
res = S.run(pts, [ncd], os.path.join(csv_dir, "very_wide.csv"), layout=S.L_WIDE, messages=Msgs())
n_cols = len(arcpy.ListFields(res["table"]))
check("and holds more columns than a dBASE table can (the same run to a .dbf is refused): ArcGIS reads them all",
      n_cols > 255 and n_cols == len(open(res["table"], encoding="utf-8-sig").readline().split(",")), n_cols)
res = S.run(pts, [nc], os.path.join(csv_dir, "chart.csv"), id_field="Name", messages=Msgs())
charts = S.build_charts(res["charts"], res["table"])
charts[0].exportToPNG(os.path.join(pictures, "line_csv.png"), 900, 500)
check("a run to a .csv says what charts its table can have, as for a geodatabase table, and ArcGIS draws the line "
      "chart from the file (a picture of more than a few thousand bytes)",
      [(s_["kind"], s_["y"], s_["split"]) for s_ in res["charts"]] == [("line", ["ppt"], "Name"), ("line", ["tmean"], "Name")]
      and res["no_charts"] is None and os.path.getsize(os.path.join(pictures, "line_csv.png")) > 8000,
      (res["charts"], os.path.getsize(os.path.join(pictures, "line_csv.png"))))
check("the table of a map is found by the .csv's path, capitals aside",
      S.find_table([FakeTable(by_year)], by_year.upper()) is not None
      and S.find_table([FakeTable(by_year)], os.path.join(csv_dir, "other.csv")) is None)
check("a place the table cannot go: .txt and any ending but .dbf and .csv are refused with a sentence that names "
      "both; .csv is not",
      S.output_problem(os.path.join(csv_dir, "t.csv")) is None and S.output_problem(os.path.join(csv_dir, "T.CSV")) is None
      and all(".dbf" in (S.output_problem(os.path.join(csv_dir, n_)) or "")
              and ".csv" in (S.output_problem(os.path.join(csv_dir, n_)) or "") for n_ in ("t.txt", "t.xlsx", "v1.2"))
      and "my_table would do" in (S.output_problem(os.path.join(csv_dir, "my table.csv")) or ""),
      [S.output_problem(os.path.join(csv_dir, n_)) for n_ in ("t.csv", "t.txt", "my table.csv")])
check("name.csv in a geodatabase, where the table could not be made at the end of the run: refused in the words "
      "every tool that writes a table uses (comma-separated text is written to a folder), not with \"t_csv would "
      "do\"; another name with a period there keeps the answer it had",
      "written to a folder" in (S.output_problem(os.path.join(gdb, "t.csv")) or "")
      and "t_csv" not in (S.output_problem(os.path.join(gdb, "T.CSV")) or "t_csv").lower()
      and "written to a folder" in (S.output_problem(os.path.join(gdb, "T.CSV")) or "")
      and "would do" in (S.output_problem(os.path.join(gdb, "a.b")) or ""),
      (S.output_problem(os.path.join(gdb, "t.csv")), S.output_problem(os.path.join(gdb, "a.b"))))

# the dialog, and a run through ArcGIS
d = Dialog().opened()
d.sets("in_features", pts).sets("prism_data", [ncd]).sets("layout", S.L_WIDE)
d.sets("out_table", os.path.join(csv_dir, "from_dialog.dbf"))
errs_dbf, _w = d.messages()
d.sets("out_table", os.path.join(csv_dir, "from_dialog.csv"))
errs_csv, _w = d.messages()
check("in the dialog a .csv is kept as typed and is no error; and the table with a row for each feature, too wide "
      "for a dBASE table, is not too wide for a .csv",
      d.b["out_table"].value == os.path.join(csv_dir, "from_dialog.csv") and "out_table" not in errs_csv
      and "layout" not in errs_csv and "dBASE table holds 255" in (errs_dbf.get("layout") or ""), (errs_dbf, errs_csv))
got = arcpy.jenness.SummarizePRISMData(in_features=pts, id_field="Name", prism_data=nc, summarize_by=S.S_YEAR,
                                       out_table=os.path.join(csv_dir, "from_arcpy.csv"))
check("through arcpy: the tool's output is the .csv file itself, for ArcGIS Pro to load as a table",
      os.path.normcase(got.getOutput(0)) == os.path.normcase(os.path.join(csv_dir, "from_arcpy.csv"))
      and os.path.isfile(got.getOutput(0)) and int(got.getOutput(1)) == 12
      and same_tables(got.getOutput(0), os.path.join(gdb, "csv_twin_long")), got.getOutput(0))
try:
    arcpy.jenness.SummarizePRISMData(in_features=pts, prism_data=nc, out_table=os.path.join(csv_dir, "from_arcpy.txt"))
    check("through arcpy, a table named .txt in a folder: refused", False, "it ran")
except arcpy.ExecuteError:
    check("through arcpy, a table named .txt in a folder: refused by the dialog's check, with the sentence",
          "comma-separated text (.csv)" in arcpy.GetMessages(2) and "Parameters are not valid" in arcpy.GetMessages(2)
          and not os.path.exists(os.path.join(csv_dir, "from_arcpy.txt")), arcpy.GetMessages(2)[:300])
was_ws_ = arcpy.env.workspace
arcpy.env.workspace = "memory"
left_ = list(arcpy.ListTables("csv_*") or [])
arcpy.env.workspace = was_ws_
check("no table a .csv was built in is left in the memory workspace, no half-written file in the folder, and the "
      "folder's schema.ini has one section for each .csv",
      not left_ and not [f_ for f_ in os.listdir(csv_dir) if f_.endswith(".writing")]
      and all(open(os.path.join(csv_dir, "schema.ini"), encoding="utf-8").read().count("[%s]" % f_) == 1
              for f_ in os.listdir(csv_dir) if f_.endswith(".csv")), (left_, os.listdir(csv_dir)))

# ---- the independent review of 25 December 2026 ----------------------------------------------------------------
# 1. A feature that lies partly beyond the data was given the mean of the part inside, and nothing said so.
src = S.open_source([nc])
half_ = S.Feature(21, "half", "polygon", [rect(-3, 2, 3, 4)])           # columns -3 to 2: half of it west of the file
within_ = S.Feature(22, "within", "polygon", [rect(1, 3, 3, 4)])
away_ = S.Feature(23, "away", "polygon", [rect(-9, -6, 3, 4)])          # none of it in the file
res_ = S.summarize(src, [half_, within_, away_], variables=["ppt"])
check("a netCDF file: the polygon that reaches beyond the file's cells is marked, the one inside and the one wholly "
      "outside are not", list(res_["beyond"]) == [True, False, False] and list(res_["no_values"]) == [False, False, True],
      (list(res_["beyond"]), list(res_["no_values"])))
check("a netCDF file: its number is that of the part inside (columns 0 to 2), which is why it must be said",
      near(res_["values"]["ppt"]["mean"][0][0], float(PPT[0, 3:5, 0:3].mean()), 1e-4), res_["values"]["ppt"]["mean"][0][0])
line_ = S.beyond_words(res_, [half_, within_, away_])
check("a netCDF file: the warning counts such features and gives their object IDs",
      line_ is not None and line_.startswith("1 feature(s) reach beyond the area that the PRISM data cover, and are "
                                             "summarized from the part of them that the data cover: object ID(s) 21.")
      and "not those of the whole features" in line_, line_)
check("no warning when every feature lies inside the data", S.beyond_words(S.summarize(src, [within_], variables=["ppt"]), [within_]) is None)
# 1b. Points just outside the data's edge, interpolated (Jeff, 29 December 2026): bilinear interpolation gave a point
# less than half a cell beyond the edge the values of the edge cells, and the run said it was "summarized from the
# part" of the feature, or nothing.
def at(col, row):
    """A point at this place, in cells from the lattice's west and north EDGES."""
    return (np.array([LT.west + col * LT.cell]), np.array([LT.north - row * LT.cell]))


just_ = S.Feature(41, "just", "point", [at(-0.3, 3.5)])                    # 0.3 of a cell west of the edge
inner_ = S.Feature(42, "inner", "point", [at(0.2, 3.5)])                   # inside, in the outer half of the edge cell
gone_ = S.Feature(43, "gone", "point", [at(-0.7, 3.5)])                    # more than half a cell out: no cell
deep_ = S.Feature(44, "deep", "point", [at(4.5, 3.5)])                     # well inside
two_ = S.Feature(45, "two", "point", [at(-0.3, 3.5), at(-0.2, 4.5), at(4.5, 3.5)])     # a multipoint, two just out
mixed_ = S.Feature(46, "mixed", "point", [at(-0.3, 3.5), at(-3.0, 3.5), at(4.5, 3.5)])  # one just out, one far out
edge_feats = [just_, inner_, gone_, deep_, two_, mixed_]
check("edge points: counted by how far beyond the edge they lie",
      [S.edge_points(f, LT) for f in edge_feats] == [(1, 0), (0, 0), (0, 1), (0, 0), (2, 0), (1, 1)]
      and S.edge_points(half_, LT) == (0, 0), [S.edge_points(f, LT) for f in edge_feats])
res_ = S.summarize(src, edge_feats, variables=["ppt"], point_method=S.PT_BILINEAR)
check("edge points: the point just outside has the value of the edge cell beside it",
      near(res_["values"]["ppt"]["mean"][0][0], float(PPT[0, 3, 0]), 1e-4)
      and list(res_["no_values"]) == [False, False, True, False, False, False],
      (res_["values"]["ppt"]["mean"][0][0], float(PPT[0, 3, 0]), list(res_["no_values"])))
check("edge points: the run's numbers of them",
      list(res_["edge_points"]) == [1, 0, 0, 0, 2, 1] and list(res_["edge_only"]) == [True, False, False, False, True, False],
      (list(res_["edge_points"]), list(res_["edge_only"])))
line_ = S.edge_words(res_, edge_feats)
check("edge points: the warning counts the POINTS, names the features and says what partial data are",
      line_ is not None and line_.startswith("4 point(s) lie just outside the edge of the PRISM data (by less than half "
                                             "a cell) and were interpolated with partial data: object ID(s) 41, 45, 46.")
      and "comes from the cells of the edge alone" in line_, line_)
line_ = S.beyond_words(res_, edge_feats)
check("edge points: the warning of a PART of a feature is kept for the multipoint with a point far outside, and is "
      "not given for the points the other warning tells of",
      line_ is not None and line_.startswith("1 feature(s) reach beyond") and "object ID(s) 46." in line_, line_)
res_ = S.summarize(src, edge_feats, variables=["ppt"])
check("edge points: with each point on the cell it lies in, a point outside has no cell and there is no such warning",
      S.edge_words(res_, edge_feats) is None and not res_["edge_points"].any()
      and list(res_["no_values"]) == [True, False, True, False, False, False],
      (S.edge_words(res_, edge_feats), list(res_["no_values"])))
check("edge points: other words for the data", "the edge of the file's cells (by" in S.edge_words(
    S.summarize(src, edge_feats, variables=["ppt"], point_method=S.PT_BILINEAR), edge_feats, "the file's cells"))
cut_dir = os.path.join(work, "cut_grids")
os.makedirs(cut_dir)
for k in range(2):                                                         # January whole, February cut to six columns
    write_grid(os.path.join(cut_dir, "PRISM_ppt_stable_4kmM3_%04d%02d_bil.bil" % (months[k].year, months[k].month)),
               PPT[k] if k == 0 else PPT[k][:, :6], "EHdr")
srcc = S.open_source([cut_dir], max_age=0)
over_ = S.Feature(31, "over", "polygon", [rect(4, 7, 3, 4)])              # columns 4 to 7; February's grid ends at 5
res_ = S.summarize(srcc, [over_, within_], variables=["ppt"])
check("grids cut to a smaller area: a polygon that reaches past the cells of ONE of the grids is marked",
      list(res_["beyond"]) == [True, False], list(res_["beyond"]))
m = Msgs()
S.run(pts, [cut_dir], os.path.join(gdb, "beyond_none"), messages=m)
check("points that lie beyond one of the grids have no value there, which the table shows: no warning of a part",
      not any("reach beyond" in t for t in m.warn), m.warn)
with_shp = os.path.join(work, "with_shp")
os.makedirs(with_shp)

# 2. A table named as a shapefile in the folder is named: ArcGIS deleted the whole shapefile for it.
shp_ = arcpy.management.CreateFeatureclass(with_shp, "transects.shp", "POINT", spatial_reference=nad83)[0]
with arcpy.da.InsertCursor(shp_, ["SHAPE@XY"]) as cur_:
    cur_.insertRow([(lon(2), lat(3))])
parts_ = sorted(n_ for n_ in os.listdir(with_shp) if n_.lower().startswith("transects."))
why_ = S.output_problem(os.path.join(with_shp, "Transects.dbf"))
check("a table named as a shapefile that is in the folder: refused, in words that say why",
      why_ is not None and "holds the shapefile transects.shp" in why_ and "would destroy the shapefile" in why_
      and S.output_problem(os.path.join(with_shp, "transects")) is not None
      and S.output_problem(os.path.join(with_shp, "transects.csv")) is None
      and S.output_problem(os.path.join(with_shp, "other.dbf")) is None, why_)
raises("the run refuses it too, before anything is read", S.PrismError,
       lambda: S.run(shp_, [nc], os.path.join(with_shp, "transects.dbf"), messages=Msgs()), "would destroy the shapefile")
try:
    arcpy.jenness.SummarizePRISMData(in_features=shp_, prism_data=nc, out_table=os.path.join(with_shp, "transects.dbf"))
    check("through arcpy, with overwriting allowed: refused", False, "it ran")
except arcpy.ExecuteError:
    check("through arcpy, with overwriting allowed: refused by the dialog's check, and the shapefile is whole",
          "would destroy the shapefile" in arcpy.GetMessages(2)
          and sorted(n_ for n_ in os.listdir(with_shp) if n_.lower().startswith("transects.")) == parts_
          and int(arcpy.management.GetCount(shp_)[0]) == 1,
          (arcpy.GetMessages(2)[:300], os.listdir(with_shp)))

# 3. A zip file that cannot be opened was passed over as a file whose NAME is not PRISM's.
bad_zip = os.path.join(work, "bad_zip")
os.makedirs(bad_zip)
write_grid(os.path.join(bad_zip, "PRISM_ppt_stable_4kmM3_201901_bil.bil"), PPT[0], "EHdr")
cut_zip_ = os.path.join(bad_zip, "prism_ppt_us_25m_201902.zip")
open(cut_zip_, "wb").write(b"PK\x03\x04" + b"\x00" * 200)               # the beginning of a zip file, and no more
cat = S.scan([bad_zip], max_age=0)
check("a zip file that cannot be opened is kept apart from the files whose names are not PRISM's",
      cat.unreadable == [cut_zip_] and cat.strange == 0, (cat.unreadable, cat.strange))
# Jeff, 25 December 2026: a zip file that cannot be opened STOPS the run when its grid is one the run asks for
# and no other copy of it can be read (the data cannot be summarized, so the run does not go on as if they
# were not there). The grid is known by the file's name. A damaged file the run would not read only warns.
def stopped(**kw):
    m_ = Msgs()
    out_ = os.path.join(gdb, "bad_zip_run_%d" % len(stops_))
    stops_.append(out_)
    try:
        S.run(pts, [bad_zip], out_, messages=m_, **kw)
        return None, m_, out_
    except S.PrismError as e_:
        return str(e_), m_, out_


stops_ = []
why_, m, out_ = stopped()
check("a damaged zip whose grid the run asks for STOPS the run: the error names the file, its variable and its "
      "month, and says what to do",
      why_ is not None and why_.startswith("1 zip file(s) of PRISM grids that this run asks for could NOT BE OPENED, "
                                           "and the PRISM data hold no other copy of its grid: " + cut_zip_ + " (ppt, 2019-02).")
      and "the run was stopped and no table was written" in why_
      and "Delete the damaged file and run PRISM Climate Data again" in why_ and "or move it out of the folder" in why_, why_)
check("and no table is written", not arcpy.Exists(out_), out_)
why_, m, out_ = stopped(date_to=datetime.date(2019, 1, 31))
check("the same file with dates that end before its month: the run goes on, WARNS that the file could not be opened, "
      "and does not call its name strange",
      why_ is None and arcpy.Exists(out_)
      and any("1 zip file(s) could NOT BE OPENED and were left out: " + cut_zip_ in t
              and "This run does not ask for their grids, or it has them from another file" in t for t in m.warn)
      and not any("do not carry a name PRISM gives" in t for t in m.info), (why_, m.warn, m.info[:4]))
other_var_ = os.path.join(bad_zip, "prism_tmean_us_25m_201901.zip")
os.rename(cut_zip_, other_var_)
why_, m, out_ = stopped(variables=["ppt"])
check("a damaged zip of a variable that was not asked for only warns", why_ is None and arcpy.Exists(out_)
      and any("could NOT BE OPENED and were left out: " + other_var_ in t for t in m.warn), (why_, m.warn))
why_, m, out_ = stopped()
check("with every variable asked for (none named), the same file stops the run: its variable is one of the folder's",
      why_ is not None and other_var_ + " (tmean, 2019-01)" in why_, why_)
other_step_ = os.path.join(bad_zip, "prism_ppt_us_25m_20190115.zip")
os.rename(other_var_, other_step_)
why_, m, out_ = stopped()
check("a damaged zip of another time step (a day, where the run reads months) only warns", why_ is None and arcpy.Exists(out_)
      and any("could NOT BE OPENED and were left out: " + other_step_ in t for t in m.warn), (why_, m.warn))
os.rename(other_step_, cut_zip_)
write_grid(os.path.join(bad_zip, "PRISM_ppt_stable_4kmM3_201902_bil.bil"), PPT[1], "EHdr")
why_, m, out_ = stopped()
names_, rows_ = table_rows(out_) if why_ is None else ([], [])
check("with another copy of its grid in the folder that can be read, the damaged zip only warns, and the month is "
      "summarized from the copy",
      why_ is None and any("could NOT BE OPENED and were left out: " + cut_zip_ in t for t in m.warn)
      and any(str(r_[names_.index("Period")]) == "2019-02" and r_[names_.index("ppt")] is not None for r_ in rows_), (why_, m.warn))
only_bad_ = os.path.join(work, "only_bad_zip")
os.makedirs(only_bad_)
shutil.copyfile(cut_zip_, os.path.join(only_bad_, os.path.basename(cut_zip_)))
try:
    S.run(pts, [only_bad_], os.path.join(gdb, "only_bad_run"), messages=Msgs())
    why_ = None
except S.PrismError as e_:
    why_ = str(e_)
check("a folder that holds nothing but a damaged zip: the error that no grid was found says that the zip could not "
      "be opened", why_ is not None and why_.startswith("No PRISM grid was found in")
      and "1 zip file(s) named as PRISM names its grids could NOT BE OPENED: " + os.path.join(only_bad_, os.path.basename(cut_zip_)) in why_, why_)

# ---- the minor faults of the independent review (25 December 2026) -------------------------------------------
def tried(fn):
    try:
        return fn(), None
    except Exception as e_:                                      # noqa: BLE001
        return None, "%s: %s" % (type(e_).__name__, e_)


def grids_of(folder_, code_, ks_, arr_):
    for k_ in ks_:
        write_grid(os.path.join(folder_, "PRISM_%s_stable_4kmM3_%04d%02d_bil.bil" % (
            code_, months[k_].year, months[k_].month)), arr_[k_], "EHdr")


# 1. A time step that the data lack in the middle, and a variable that lacks a date another has: the table had
#    no row, or an empty value, and nothing was said.
gap_dir = os.path.join(work, "gap_grids")
os.makedirs(gap_dir)
grids_of(gap_dir, "ppt", [0, 2, 3, 12, 13, 14, 15], PPT)                  # no February 2019
grids_of(gap_dir, "tmean", [0, 2, 12, 13, 14, 15], TMEAN)                 # nor April 2019
srcq = S.open_source([gap_dir], max_age=0)
res_, why_ = tried(lambda: S.summarize(srcq, [pt]))
check("each time step: a month that the data lack between the first and the last one, though they hold that month "
      "of another year, is named", why_ is None and res_.get("absent") == ["2019-02"], (why_, res_ and res_.get("absent")))
check("and a variable that lacks a month which another variable has is named with the month",
      why_ is None and res_.get("lacking") == {"tmean": ["2019-04"]}, (why_, res_ and res_.get("lacking")))
res_, why_ = tried(lambda: S.summarize(srcq, [pt], summary=S.S_YEAR, keep_incomplete=True))
check("by year, where both years have time steps, no period is absent (the years that lack months are told as before)",
      why_ is None and res_.get("absent") == [] and res_["partial"].get("ppt"), (why_, res_ and res_.get("absent")))
res_, why_ = tried(lambda: S.summarize(both_src, [pt]))
check("a variable that ends sooner than another: its months are named", why_ is None
      and res_.get("lacking") == {"tmean": ["2019-05", "2019-06"]} and res_.get("absent") == [],
      (why_, res_ and res_.get("lacking")))
yr_nc = os.path.join(work, "no_2020.nc")
ks_ = list(range(12)) + list(range(24, 36))
make_nc(yr_nc, [months[k_] for k_ in ks_], M, {"ppt": PPT[ks_]})
sry = S.open_source([yr_nc])
res_, why_ = tried(lambda: S.summarize(sry, [pt], summary=S.S_YEAR))
check("by year: a year that the data lack altogether, between two that they hold, is named",
      why_ is None and [r_.label for r_ in res_["rows"]] == ["2019", "2021"] and res_.get("absent") == ["2020"],
      (why_, res_ and res_.get("absent")))
res_, why_ = tried(lambda: S.summarize(sry, [pt]))
check("each time step: its twelve months are named", why_ is None and len(res_.get("absent") or []) == 12
      and res_["absent"][0] == "2020-01" and res_["absent"][-1] == "2020-12", (why_, res_ and res_.get("absent")))
res_, why_ = tried(lambda: S.summarize(sry, [pt], summary=S.S_SEASON, keep_incomplete=True))
check("by season: the three seasons with no month at all (DJF of 2020 has its December, and is told as before)",
      why_ is None and res_.get("absent") == ["2020 MAM", "2020 JJA", "2020 SON"], (why_, res_ and res_.get("absent")))
res_, why_ = tried(lambda: S.summarize(sry, [pt], summary=S.S_ALL))
check("the whole span of dates: nothing is called absent (its own warning counts the time steps it lacks)",
      why_ is None and res_.get("absent") == [] and res_["partial"]["ppt"][0][1:] == (24, 36), (why_, res_ and res_["partial"]))
jja_nc = os.path.join(work, "jja.nc")
ks_ = [5, 6, 7, 17, 18, 19, 29, 30, 31]
make_nc(jja_nc, [months[k_] for k_ in ks_], M, {"ppt": PPT[ks_]})
srj = S.open_source([jja_nc])
res_, why_ = tried(lambda: S.summarize(srj, [pt]))
res2_, why2_ = tried(lambda: S.summarize(srj, [pt], summary=S.S_OWN, first_month="June", last_month="August"))
check("data that hold June to August of every year by design: no month is called absent, by time step or by season",
      why_ is None and why2_ is None and res_.get("absent") == [] and res2_.get("absent") == [] and len(res_["rows"]) == 9,
      (why_, why2_, res_ and res_.get("absent")))
ks_ = [5, 6, 7, 17, 19, 29, 30, 31]                                        # July 2020 is not there
jja2_nc = os.path.join(work, "jja_gap.nc")
make_nc(jja2_nc, [months[k_] for k_ in ks_], M, {"ppt": PPT[ks_]})
srj2 = S.open_source([jja2_nc])
res_, why_ = tried(lambda: S.summarize(srj2, [pt]))
check("and a July that such data lack is named", why_ is None and res_.get("absent") == ["2020-07"], (why_, res_ and res_.get("absent")))
dgap_nc = os.path.join(work, "day_gap.nc")
days_ = [datetime.date(2020, 1, 1) + datetime.timedelta(days=i_) for i_ in range(10) if i_ != 4]
make_nc(dgap_nc, days_, P.STEP_DAILY, {"ppt": PPT[:9]})
srd = S.open_source([dgap_nc])
res_, why_ = tried(lambda: S.summarize(srd, [pt]))
check("a file of days that lacks one day in the middle: the day is named", why_ is None and res_.get("absent") == ["2020-01-05"],
      (why_, res_ and res_.get("absent")))
for x_ in (sry, srj, srj2, srd):
    x_.close()
m = Msgs()
_r, why_ = tried(lambda: S.run(pts, [gap_dir], os.path.join(gdb, "gap_run"), messages=m))
check("the run warns of the absent month, and says that the table has nothing for it", why_ is None and any(
    t_.startswith("1 period(s) between the first and the last one summarized have no time step in the PRISM data, for "
                  "any of the variables: 2019-02.") and t_.endswith("They are not in the table.") for t_ in m.warn), (why_, m.warn))
check("and of the variable's month", any(
    t_ == "tmean: the PRISM data hold no time step of it for 1 of the table's period(s): 2019-04. Its values there are "
          "empty." for t_ in m.warn), m.warn)
m = Msgs()
_r, why_ = tried(lambda: S.run(pts, [yr_nc], os.path.join(gdb, "gap_years"), summary=S.S_MONTH, across_years=True, messages=m))
check("with the average across the years: the absent months are named, and the averages are said to be made without them",
      why_ is None and any(t_.startswith("12 period(s) between the first and the last one summarized have no time step")
                           and "2020-01, 2020-02" in t_ and t_.endswith("The averages across the years are made without them.")
                           for t_ in m.warn), (why_, m.warn))
m = Msgs()
S.run(pts, [nc], os.path.join(gdb, "plain_defaults"), messages=m)
check("a run of the dialog's own choices on data that lack nothing: no warning at all", not m.warn, m.warn)

# 2. Features with a value in some periods and none in others went unmentioned.
far_pt_ = S.Feature(41, "east", "point", [(np.array([lon(7)]), np.array([lat(3)]))])
res_, why_ = tried(lambda: S.summarize(srcc, [far_pt_, within_, over_], variables=["ppt"]))
check("grids of different extents: the point that one of them does not cover is marked, the features with a value "
      "in every period are not", why_ is None and list(res_.get("some_empty", [])) == [True, False, False]
      and res_.get("empty_values") == 1, (why_, res_ and res_.get("some_empty")))
m = Msgs()
_r, why_ = tried(lambda: S.run(pts, [cut_dir], os.path.join(gdb, "some_empty_run"), messages=m))
check("the run warns of them, with their number, the number of empty values and their object IDs", why_ is None and any(
    t_.startswith("2 feature(s) have a value in some periods and none in others (2 empty value(s) in all): object "
                  "ID(s) 3, 4.") and "do not cover" in t_ for t_ in m.warn), (why_, m.warn))

# 3. Features with no coordinate system were read as degrees on NAD 83 without a word.
nocs_ = arcpy.management.CreateFeatureclass(gdb, "pts_no_cs", "POINT")[0]
with arcpy.da.InsertCursor(nocs_, ["SHAPE@XY"]) as cur_:
    cur_.insertRow([(lon(2), lat(3))])
c_ = []
got_, why_ = tried(lambda: S.read_features(nocs_, None, LT, cautions=c_))
check("features with no coordinate system whose numbers could be degrees: read as degrees on NAD 83, with a caution",
      why_ is None and len(got_[0]) == 1 and c_ == [S.NO_CS_WORDS] and "taken as degrees on NAD 83" in c_[0], (why_, c_))
c_ = []
got_, why_ = tried(lambda: S.read_features(pts, None, LT, cautions=c_))
check("no caution for features that have a coordinate system", why_ is None and c_ == [], (why_, c_))
m = Msgs()
_r, why_ = tried(lambda: S.run(nocs_, [nc], os.path.join(gdb, "no_cs_run"), messages=m))
check("the run gives it as a warning", why_ is None and any("have no coordinate system" in t_ and "NAD 83" in t_ for t_ in m.warn),
      (why_, m.warn))

# 4. The count of time steps is the most among the variables; an average across the years is named as one.
res_ = S.summarize(src, [pt], summary=S.S_YEAR)
al_ = {f_[0]: f_[2] for f_ in S.table_plan(res_, S.L_LONG)[0]}
check("the alias of N_Steps says that it is the most among the variables", "the most among the variables" in al_["N_Steps"], al_["N_Steps"])
res_ = S.summarize(src, [pt], across_years=True)
al_ = {f_[0]: f_[2] for f_ in S.table_plan(res_, S.L_LONG)[0]}
alw_ = {f_[0]: f_[2] for f_ in S.table_plan(res_, S.L_WIDE)[0]}
check("with the average across the years, a variable's alias says so, in both table formats",
      al_["ppt"] == "Precipitation, total (mm), averaged across the years" and al_["ppt_ylo"].endswith(": lowest year")
      and alw_["ppt_Jan"] == "Precipitation, total (mm), averaged across the years: January", (al_["ppt"], alw_.get("ppt_Jan")))
res_ = S.summarize(src, [pt], summary=S.S_YEAR)
check("and not without it", {f_[0]: f_[2] for f_ in S.table_plan(res_, S.L_LONG)[0]}["ppt"] == "Precipitation, total (mm)")
out_ = os.path.join(gdb, "meta_words")
S.run(pts, [nc], out_, summary=S.S_YEAR, messages=Msgs())
check("the table's metadata says the same of N_Steps",
      "N_Steps is how many time steps were summarized (the most among the variables)" in (arcpy.metadata.Metadata(out_).description or ""))
check("and it tells of each variable's own count",
      "Each variable has its own count as well, in the column named for it with _n at the end (ppt_n)"
      in (arcpy.metadata.Metadata(out_).description or ""))

# 5. "The PRISM data hold no time step in the span of dates" was said of a season whose months the data lack.
q1_nc = os.path.join(work, "q1.nc")
make_nc(q1_nc, months[:3], M, {"ppt": PPT[:3]})
srq1 = S.open_source([q1_nc])
raises("a season whose months the data do not hold: the error gives that cause", S.PrismError,
       lambda: S.summarize(srq1, [pt], summary=S.S_OWN, first_month="June", last_month="August"),
       "none of them lies in the months of the season, June to August")
raises("dates that the data do not hold: that cause, as before", S.PrismError,
       lambda: S.summarize(srq1, [pt], date_from="2030-01-01"), "hold no time step in the span of dates asked for")
srq1.close()
d = Dialog().opened()
d.sets("in_features", pts).sets("prism_data", [q1_nc]).sets("summarize_by", S.S_OWN)
d.sets("first_month", "June").sets("last_month", "August")
errs, warns = d.messages()
check("the dialog gives the same cause", "none of them lies in the months of the season, June to August"
      in (errs.get("summarize_by") or ""), errs)

# 6. A statistic left checked in a box that the dialog hides brought a warning about a box the user cannot see.
got_, why_ = tried(lambda: arcpy.jenness.SummarizePRISMData(
    in_features=pts, prism_data=nc, summarize_by=S.S_YEAR, statistics=[S.ST_MIN], out_table=os.path.join(gdb, "stats_points")))
check("a statistic given with points, where the dialog hides the box: disregarded, and nothing is said (as the hidden "
      "box of the charts)", why_ is None and "were left out" not in got_.getMessages(1), why_ or got_.getMessages(1))
got_, why_ = tried(lambda: arcpy.jenness.SummarizePRISMData(
    in_features=polys, prism_data=nc, summarize_by=S.S_YEAR, layout=S.L_WIDE, statistics=[S.ST_MIN],
    out_table=os.path.join(gdb, "stats_wide")))
check("the same in the table format with a row for each feature", why_ is None and "were left out" not in got_.getMessages(1),
      why_ or got_.getMessages(1))
out_ = os.path.join(gdb, "stats_shown")
got_, why_ = tried(lambda: arcpy.jenness.SummarizePRISMData(
    in_features=polys, prism_data=nc, summarize_by=S.S_YEAR, statistics=[S.ST_MIN], out_table=out_))
check("where the box is shown the statistic is made, as before", why_ is None and "ppt_min" in table_rows(out_)[0], why_)
m = Msgs()
S.run(pts, [nc], os.path.join(gdb, "stats_engine"), summary=S.S_YEAR, statistics=[S.ST_MIN], messages=m)
check("the engine, called by itself, still says that it left them out", any("were left out" in t_ for t_ in m.warn), m.warn)

del lyr, md, got, d, md_layer, nc_layer, tif_layer
print("\n%d passed, %d failed" % (passed, failed))
try:
    shutil.rmtree(work)
except OSError:
    pass
sys.exit(1 if failed else 0)
