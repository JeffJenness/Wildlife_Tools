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

"""Summarize ERA5 Data for Features (era5_summary.py).

The test files are made by ERA5 Climate Data's own engine (era5_climate.build) from the made-up weather of
its stand-in for Copernicus (era5_stand_in.py), as the ERA5 suites make theirs: nothing touches Copernicus and
no key is read. The numbers are checked against the engine's own files (a day summarized from a file of hours
must be the engine's day) and against sums worked out here by hand from the file's own values. Jeff's two
real files in Pro_Test_Project are read too, read-only.

Run with Pro's Python:
  "C:\\Program Files\\ArcGIS\\Pro\\bin\\Python\\envs\\arcgispro-py3\\python.exe" era5_summary_test.py
"""
import datetime
import importlib.machinery
import importlib.util
import math
import os
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET

import netCDF4
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLBOXES = os.path.join(HERE, "..", "WildlifeTools", "Toolboxes")
sys.path.insert(0, TOOLBOXES)
sys.path.insert(0, HERE)
from stand_in_service import no_internet  # noqa: E402

guard = no_internet()
import era5_climate as E  # noqa: E402
import era5_summary as S  # noqa: E402
import prism_summary as PS  # noqa: E402
from era5_stand_in import Fake, write_nc  # noqa: E402

E.stored_key = lambda: (_ for _ in ()).throw(AssertionError("the test must never read the stored key"))
REAL_ERA5 = r"D:\ArcGIS_stuff\general_tools\Pro_Wildlife\Pro_Test_Project\ERA5_climate.nc"
REAL_LAND = r"D:\ArcGIS_stuff\general_tools\Pro_Wildlife\Pro_Test_Project\ERA5_climate_2.nc"

passed = failed = 0


def check(name, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
    else:
        failed += 1
        print("FAIL  %s  %s" % (name, str(detail)[:400]))


def raises(name, kind, fn, has=None):
    try:
        fn()
        check(name, False, "nothing was raised")
    except kind as e:
        check(name, has is None or has in str(e), str(e)[:300])


def near(a, b, tol=1e-6):
    a, b = np.asarray(a, dtype="float64"), np.asarray(b, dtype="float64")
    return a.shape == b.shape and bool(np.all(np.isclose(a, b, rtol=tol, atol=tol, equal_nan=True)))


def deg(a):
    return np.degrees(a)


def ang_diff(a, b):
    return abs((float(a) - float(b) + 180.0) % 360.0 - 180.0)


work = tempfile.mkdtemp(prefix="era5_summary_test_")
H = E.hour_number
kw = dict(say=lambda t: None, warn=lambda t: None, step=lambda p, t: None, today=datetime.date(2026, 12, 4))
BOX = (-96.9, 38.3, -96.2, 38.6)                               # near Topeka: its days' clock is UTC-6
LAND_BOX = (10.0, 45.0, 10.45, 45.25)                          # ERA5-Land, tenths of a degree
ALL_DAILY = ["t2m", "t2m_extremes", "tp", "gust10", "wind10", "waves"]


def build(name, dataset, step, elements, first, last, box=BOX, **more):
    path = os.path.join(work, name)
    E.build(path, box, dataset, step, elements, first, last, service=Fake(**more.pop("fake", {})), **dict(kw, **more))
    return path


def read(path, code):
    ds = netCDF4.Dataset(path)
    a = np.ma.filled(np.ma.asarray(ds.variables[code][:]).astype("float64"), np.nan)
    ds.close()
    return a


def pt(oid, lon, lat, ident=None):
    return PS.Feature(oid, ident, "point", [(np.array([lon]), np.array([lat]))])


def poly(oid, ring, ident=None):
    xs, ys = zip(*ring)
    return PS.Feature(oid, ident, "polygon", [(np.array(xs), np.array(ys))])


def cell_of(src, lon, lat):
    lt = src.lattice
    return int(math.floor((lt.north - lat) / lt.cell)), int(math.floor((lon - lt.west) / lt.cell))


def center(src, r, c):
    lt = src.lattice
    return lt.west + (c + 0.5) * lt.cell, lt.north - (r + 0.5) * lt.cell


def csd_of(r):
    return float(np.degrees(np.sqrt(-2.0 * np.log(min(1.0, r)))))


# ==========================================================================================================
#  A. the files: what the engine of ERA5 Climate Data writes, and how this tool reads it
# ==========================================================================================================
hours_nc = build("hours.nc", E.SET_ERA5, E.STEP_HOURLY, ["t2m", "tp", "gust10", "wind10", "waves"],
                 "2025-02-01", "2025-02-03")
days_nc = build("days.nc", E.SET_ERA5, E.STEP_DAILY, ALL_DAILY, "2025-01-01", "2025-02-28", day_offset=-6)
hours_waves, days_waves = E.waves_path(hours_nc), E.waves_path(days_nc)
months_nc = build("months.nc", E.SET_ERA5, E.STEP_MONTHLY, ["t2m", "t2m_extremes", "tp", "gust10", "wind10"],
                  "2023-01-01", "2024-12-31", day_offset=-6)
land_nc = build("land_days.nc", E.SET_LAND, E.STEP_DAILY, ["t2m", "tp", "snowc", "wind10"], "2025-01-10",
                "2025-01-20", box=LAND_BOX, day_offset=1)
check("the stand-in made every file", all(os.path.isfile(p) for p in (hours_nc, days_nc, hours_waves, days_waves,
                                                                         months_nc, land_nc)))

h = S.Era5File(hours_nc)
check("a file of hours: what it is, read from the file",
      h.time_step == S.HOURLY and h.dataset == E.SET_ERA5 and len(h.stamps) == 72
      and h.stamps[0] == datetime.datetime(2025, 2, 1) and h.stamps[-1] == datetime.datetime(2025, 2, 3, 23), h.stamps[:2])
roles = {c: (h.vars[c].role, h.vars[c].ending) for c in h.codes}
check("the variables' roles come from their cell_methods and standard names",
      roles["t2m"] == (S.R_MEAN, False) and roles["tp"] == (S.R_SUM, True) and roles["gust10"] == (S.R_MAX, True)
      and roles["wd10"] == (S.R_WIND_DIR, False) and roles["u10"] == (S.R_MEAN, False), roles)
check("a file of hours offers a steadiness the tool works out from the hours (it is not in the file)",
      "steady10" in h.codes and h.vars["steady10"].made and h.vars["steady10"].role == S.R_STEADY
      and h.vars["steady10"].partners == {"u": "u10", "v": "v10", "speed": "ws10"})
check("a variable is labeled by the file's own long name, with its code", h.vars["t2m"].label ==
      "Air temperature at 2 m above the surface (t2m)", h.vars["t2m"].label)
check("the default clock of a file of hours is ERA5 Climate Data's own arithmetic on its longitude",
      h.default_offset() == -6 and h.clock_for(None) == (-6, True) and h.clock_for(0) == (0, False))
raises("a clock beyond -12 to 14 hours is refused", S.Era5SummaryError, lambda: h.clock_for(15), "-12 to 14")
d = S.Era5File(days_nc)
check("a file of days keeps the clock its days were made on", d.clock_text == "UTC-6" and d.clock_for(3) == (-6, False)
      and "steady10" in d.codes and not d.vars["steady10"].made and d.vars["t2m_max"].role == S.R_MEAN
      and d.vars["gust10"].role == S.R_MAX, (d.clock_text, d.vars["t2m_max"].methods))
m = S.Era5File(months_nc)
check("a file of months: months of UTC; the monthly extremes (mean over days) are averages",
      m.time_step == S.MONTHLY and m.clock_for(5) == (0, False) and m.vars["t2m_max"].role == S.R_MEAN
      and "mean over days" in m.vars["t2m_max"].methods and len(m.stamps) == 24 and m.step_weight(1) == 28.0)
hw = S.Era5File(hours_waves)
check("a waves file: each direction is weighted by the height of the same waves",
      {c: hw.vars[c].partners.get("height") for c in ("mwd", "mdww", "mdts")} == {"mwd": "swh", "mdww": "shww", "mdts": "shts"}
      and hw.lattice.cell == 0.5)
check("a file names the waves' file beside it", d.companion() == days_waves and S.Era5File(days_waves).companion() == days_nc)

# files this tool must not read
plain = os.path.join(work, "plain.nc")
ds = netCDF4.Dataset(plain, "w")
ds.createDimension("time", 1)
ds.close()
raises("a netCDF file that ERA5 Climate Data did not write is refused", S.Era5SummaryError, lambda: S.Era5File(plain),
       "not written by the ERA5 Climate Data tool")
raw = os.path.join(work, "copernicus.nc")
write_nc(raw, [H(datetime.datetime(2025, 1, 1, k)) for k in range(3)], [38.5, 38.25], [-96.5, -96.25],
         [("t2m", 167, np.zeros((3, 2, 2)) + 280.0)])
raises("a file that came from Copernicus itself is refused, and the user is told why", S.Era5SummaryError,
       lambda: S.Era5File(raw), "came from Copernicus itself")
raises("a file that is not there", S.Era5SummaryError, lambda: S.Era5File(os.path.join(work, "none.nc")), "no file")
raises("a variable the file does not hold is named with what it holds", S.Era5SummaryError,
       lambda: d.codes_from(["snow depth (sde)"]), "It holds")
check("a variable is found by its label or by its code", d.codes_from(["tp", "Air temperature at 2 m above the "
                                                                       "surface (t2m)"]) == ["t2m", "tp"])

# ==========================================================================================================
#  B. a day from a file of hours is the engine's own day
# ==========================================================================================================
P1 = pt(1, -96.55, 38.45, "a")
G1 = poly(2, [(-96.9, 38.3), (-96.2, 38.3), (-96.2, 38.6), (-96.9, 38.6)], "b")
rh = S.summarize(h, [P1, G1], summary=S.S_DAY, day_offset=-6)
rd = S.summarize(d, [P1, G1], summary=S.S_EACH, date_from="2025-02-01", date_to="2025-02-02")
check("the days of a file of hours on the clock UTC-6: the two whole days; the first and last are left out",
      [r.label for r in rh["rows"]] == ["2025-02-01", "2025-02-02"] and rh["left_out"]["t2m"] == ["2025-01-31", "2025-02-03"]
      and rh["offset"] == -6 and not rh["chosen_clock"], [r.label for r in rh["rows"]])
same = []
for code in ("t2m", "tp", "gust10", "ws10", "wd10", "u10", "v10", "steady10"):
    same.append((code, near(rh["values"][code]["mean"], rd["values"][code]["mean"], 2e-5)))
check("every variable of those days is the engine's own (average, total, gust, speed, direction, u, v, steadiness)",
      all(ok for _c, ok in same), same)
check("and the circular standard deviation of the hours is the engine's day's", near(
    rh["values"]["wd10"]["csd"], rd["values"]["wd10"]["csd"], 2e-4))
st = rd["values"]["steady10"]["mean"][0]
check("for one cell the circular standard deviation of the hours is sqrt(-2 ln steadiness) (Fisher 1993)",
      near(rd["values"]["wd10"]["csd"][0], np.degrees(np.sqrt(-2 * np.log(st))), 1e-9))
rhw = S.summarize(hw, [pt(1, -96.5, 38.5)], summary=S.S_DAY, day_offset=-6)
dw = S.Era5File(days_waves)
rdw = S.summarize(dw, [pt(1, -96.5, 38.5)], summary=S.S_EACH, date_from="2025-02-01", date_to="2025-02-02")
check("a day's wave directions from the hours, weighted by the square of the wave height, are the engine's",
      all(near(rhw["values"][c]["mean"], rdw["values"][c]["mean"], 2e-4) for c in ("mwd", "mdww", "mdts", "swh", "mwp")),
      [(rhw["values"][c]["mean"], rdw["values"][c]["mean"]) for c in ("mwd", "mdts")])

# the clock of UTC, by hand from the file's own hours
r0 = S.summarize(h, [P1], variables=["t2m", "tp", "gust10"], summary=S.S_DAY, day_offset=0)
rr, cc = cell_of(h, -96.55, 38.45)
T, TP, GU = read(hours_nc, "t2m")[:, rr, cc], read(hours_nc, "tp")[:, rr, cc], read(hours_nc, "gust10")[:, rr, cc]
check("days of UTC: three whole days of temperature; an amount's last day needs the stamp of the next midnight",
      [r.label for r in r0["rows"]] == ["2025-02-01", "2025-02-02", "2025-02-03"]
      and r0["left_out"]["tp"] == ["2025-01-31", "2025-02-03"] and r0["left_out"]["t2m"] == [],
      ([r.label for r in r0["rows"]], r0["left_out"]))
check("a value of the moment takes the stamps 00:00 to 23:00", near(r0["values"]["t2m"]["mean"][0],
                                                                    [T[0:24].mean(), T[24:48].mean(), T[48:72].mean()]))
check("an amount takes the hours that END from 01:00 to 24:00, and a gust the highest of them; the day it lacks is "
      "empty", near(r0["values"]["tp"]["mean"][0], [TP[1:25].sum(), TP[25:49].sum(), np.nan])
      and near(r0["values"]["gust10"]["mean"][0], [GU[1:25].max(), GU[25:49].max(), np.nan]))

# each hour on its own
re_ = S.summarize(h, [P1], variables=["t2m", "tp", "steady10"], summary=S.S_EACH, warn=lambda t: said.append(t)) \
    if False else None
said = []
re_ = S.summarize(h, [P1], variables=["t2m", "tp", "steady10"], summary=S.S_EACH, warn=said.append)
check("each hour of a file of hours: a row for each stamp, in UTC, with the file's own values",
      len(re_["rows"]) == 72 and re_["rows"][13].label == "2025-02-01 13:00 UTC" and re_["rows"][13].hour == 13
      and re_["hourly_each"] and near(re_["values"]["tp"]["mean"][0], TP) and near(re_["values"]["t2m"]["mean"][0], T))
check("a steadiness worked out from hours is left out of a table of single hours, and the run says why",
      "steady10" not in re_["codes"] and any("an hour on its own has none" in t for t in said), said)
check("with no direction spread over a single hour", "csd" not in S.summarize(h, [P1], variables=["wd10"],
                                                                                 summary=S.S_EACH)["values"]["wd10"])

# ==========================================================================================================
#  C. by hand, from a file of days
# ==========================================================================================================
rr, cc = cell_of(d, -96.55, 38.45)
jan = slice(0, 31)
A = {c: read(days_nc, c)[jan, rr, cc] for c in ("t2m", "t2m_max", "tp", "gust10", "u10", "v10", "ws10")}
rm = S.summarize(d, [P1], summary=S.S_MONTH)
check("months of a file of days: January and February whole", [r.label for r in rm["rows"]] == ["2025-01", "2025-02"]
      and rm["rows"][0].steps == 31 and rm["rows"][0].expected == 31)
v = {c: rm["values"][c]["mean"][0, 0] for c in rm["codes"]}
U, V, SP = A["u10"].mean(), A["v10"].mean(), A["ws10"].mean()
check("a month: the average of its days, the total, the highest gust, the mean of the days' highs",
      near(v["t2m"], A["t2m"].mean()) and near(v["tp"], A["tp"].sum()) and near(v["gust10"], A["gust10"].max())
      and near(v["t2m_max"], A["t2m_max"].mean()), v)
check("a month's wind: the direction of the mean u and v (where it comes from), steadiness, its spread",
      ang_diff(v["wd10"], deg(np.arctan2(-U, -V)) % 360) < 1e-6 and near(v["steady10"], math.hypot(U, V) / SP)
      and near(rm["values"]["wd10"]["csd"][0, 0], csd_of(math.hypot(U, V) / SP)), (v["wd10"], v["steady10"]))
# a wave direction over a month: the days as observations, each weighted by the square of its mean height
wr, wc = cell_of(dw, -96.5, 38.5)
hgt, dirs = read(days_waves, "swh")[jan, wr, wc], read(days_waves, "mwd")[jan, wr, wc]
a_, b_, c_ = (hgt ** 2 * np.sin(np.radians(dirs))).sum(), (hgt ** 2 * np.cos(np.radians(dirs))).sum(), (hgt ** 2).sum()
rmw = S.summarize(dw, [pt(1, -96.5, 38.5)], variables=["mwd"], summary=S.S_MONTH)
check("a month's wave direction from a file of days: the days weighted by the square of their mean height",
      ang_diff(rmw["values"]["mwd"]["mean"][0, 0], deg(np.arctan2(a_, b_)) % 360) < 1e-6
      and near(rmw["values"]["mwd"]["csd"][0, 0], csd_of(math.hypot(a_, b_) / c_)),
      (rmw["values"]["mwd"]["mean"][0, 0], deg(np.arctan2(a_, b_)) % 360))
hr_, hc_ = cell_of(hw, -96.5, 38.5)
hdir = read(hours_waves, "mwd")[6:30, hr_, hc_]                # the hours of 1 February on the clock UTC-6
check("the stand-in's hourly wave directions swing across north, so an average of degrees would be far off",
      hdir.max() - hdir.min() > 300 and ang_diff(rhw["values"]["mwd"]["mean"][0, 0], hdir.mean()) > 60,
      (hdir.min(), hdir.max(), rhw["values"]["mwd"]["mean"][0, 0]))

# a polygon: the cells whose centers lie inside it, each by the file's own cell area; time before space
cells = [(1, 1), (1, 2), (2, 1), (2, 2)]
xs = [center(d, r, c) for r, c in cells]
ring = [(min(x for x, _ in xs) - 0.1, min(y for _, y in xs) - 0.1), (max(x for x, _ in xs) + 0.1, min(y for _, y in xs) - 0.1),
        (max(x for x, _ in xs) + 0.1, max(y for _, y in xs) + 0.1), (min(x for x, _ in xs) - 0.1, max(y for _, y in xs) + 0.1)]
G2 = poly(3, ring)
ds = netCDF4.Dataset(days_nc)
area = np.asarray(ds.variables["cell_area"][:], dtype="float64")
ds.close()
rp = S.summarize(d, [G2], summary=S.S_MONTH, statistics=S.STATISTICS)
w_ = np.array([area[r, c] for r, c in cells])
by = {code: np.array([read(days_nc, code)[jan, r, c] for r, c in cells]) for code in ("t2m", "tp", "u10", "v10", "ws10")}
t_cells = by["t2m"].mean(axis=1)
check("a polygon: its four cells, each weighted by the file's own area, after each cell's month is made",
      near(rp["values"]["t2m"]["mean"][0, 0], (w_ * t_cells).sum() / w_.sum())
      and near(rp["values"]["tp"]["mean"][0, 0], (w_ * by["tp"].sum(axis=1)).sum() / w_.sum())
      and rp["counts"][0, 0] == 4 and near(rp["values"]["t2m"]["min"][0, 0], t_cells.min()))
Ui, Vi, Si = by["u10"].mean(axis=1), by["v10"].mean(axis=1), by["ws10"].mean(axis=1)
Uf, Vf, Sf = (w_ * Ui).sum() / w_.sum(), (w_ * Vi).sum() / w_.sum(), (w_ * Si).sum() / w_.sum()
cd = np.radians(deg(np.arctan2(-Ui, -Vi)))
Rc = math.hypot((w_ * np.sin(cd)).sum(), (w_ * np.cos(cd)).sum()) / w_.sum()
check("a polygon's wind: the direction of its cells' mean wind; the spread of the hours; the spread of its cells",
      ang_diff(rp["values"]["wd10"]["mean"][0, 0], deg(np.arctan2(-Uf, -Vf)) % 360) < 1e-6
      and near(rp["values"]["steady10"]["mean"][0, 0], math.hypot(Uf, Vf) / Sf)
      and near(rp["values"]["wd10"]["csd"][0, 0], csd_of(math.hypot(Uf, Vf) / Sf))
      and near(rp["values"]["wd10"]["sd"][0, 0], csd_of(Rc)), rp["values"]["wd10"])
check("a direction has no lowest or highest cell, and steadiness none of the cells' statistics",
      set(rp["values"]["wd10"]) == {"mean", "csd", "sd"} and set(rp["values"]["steady10"]) == {"mean"})
# seasons: DJF 2025 lacks its December
rk = S.summarize(d, [P1], variables=["t2m"], summary=S.S_SEASON, keep_incomplete=True)
check("a season that lacks its December is kept when asked, with its count of days",
      rk["rows"][0].label == "2025 DJF" and rk["rows"][0].steps == 59 and rk["rows"][0].expected == 90
      and rk["partial"]["t2m"] == [("2025 DJF", 59, 90)], [r.label for r in rk["rows"]])
raises("and with nothing whole the run says what to do", S.Era5SummaryError,
       lambda: S.summarize(d, [P1], variables=["t2m"], summary=S.S_SEASON), "Keep periods")

# ==========================================================================================================
#  D. a file of months: seasons, water years, the average across the years
# ==========================================================================================================
mr, mc = cell_of(m, -96.55, 38.45)
M = {c: read(months_nc, c)[:, mr, mc] for c in ("t2m", "t2m_max", "tp", "gust10", "u10", "v10", "ws10")}
days_in = np.array([31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31, 31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31], float)
rs = S.summarize(m, [P1], summary=S.S_SEASON)
mam = slice(2, 5)
row = [i for i, r in enumerate(rs["rows"]) if r.label == "2023 MAM"][0]
check("a season of months: each month counts for its days; amounts are added up",
      near(rs["values"]["t2m"]["mean"][0, row], (M["t2m"][mam] * days_in[mam]).sum() / days_in[mam].sum())
      and near(rs["values"]["tp"]["mean"][0, row], M["tp"][mam].sum())
      and near(rs["values"]["t2m_max"]["mean"][0, row], (M["t2m_max"][mam] * days_in[mam]).sum() / days_in[mam].sum())
      and near(rs["values"]["gust10"]["mean"][0, row], M["gust10"][mam].max()))
Um = (M["u10"][mam] * days_in[mam]).sum() / days_in[mam].sum()
Vm = (M["v10"][mam] * days_in[mam]).sum() / days_in[mam].sum()
check("a season's wind direction from the months' mean u and v, each month counting for its days",
      ang_diff(rs["values"]["wd10"]["mean"][0, row], deg(np.arctan2(-Um, -Vm)) % 360) < 1e-6)
rw = S.summarize(m, [P1], variables=["tp"], summary=S.S_WATER)
check("water years: 2024 whole (October 2023 to September 2024); 2023 lacks its October to December",
      [r.label for r in rw["rows"]] == ["Water year 2024"] and near(rw["values"]["tp"]["mean"][0, 0], M["tp"][9:21].sum())
      and rw["left_out"]["tp"] == ["Water year 2023", "Water year 2025"], [r.label for r in rw["rows"]])
ra = S.summarize(m, [P1], variables=["t2m", "wd10", "steady10"], summary=S.S_MONTH, across_years=True)
jan_vals = M["t2m"][[0, 12]]
check("the average January across the years, with its lowest and highest year and their spread",
      ra["rows"][0].label == "January" and ra["rows"][0].years == 2
      and near(ra["values"]["t2m"]["mean"][0, 0], jan_vals.mean())
      and near(ra["values"]["t2m"]["ylo"][0, 0], jan_vals.min()) and near(ra["values"]["t2m"]["yhi"][0, 0], jan_vals.max())
      and near(ra["values"]["t2m"]["ysd"][0, 0], np.std(jan_vals, ddof=1)))
yd = deg(np.arctan2(-M["u10"][[0, 12]], -M["v10"][[0, 12]]))
Ry = math.hypot(np.sin(np.radians(yd)).sum(), np.cos(np.radians(yd)).sum()) / 2.0
Ua, Va = M["u10"][[0, 12]].mean(), M["v10"][[0, 12]].mean()
check("across the years a direction is that of the years' mean wind, and its spread the circular SD of the years",
      ang_diff(ra["values"]["wd10"]["mean"][0, 0], deg(np.arctan2(-Ua, -Va)) % 360) < 1e-6
      and near(ra["values"]["wd10"]["ysd"][0, 0], csd_of(Ry)) and "ylo" not in ra["values"]["wd10"]
      and "ylo" in ra["values"]["steady10"])
# a count of years for each variable (Jeff, 30 December 2026): the file's two years, at the point
check("across the years: each variable's count of years is the file's two years in every month, a direction's and "
      "the steadiness's too",
      all(ra["years_n"][c_].tolist() == [[2] * 12] for c_ in ("t2m", "wd10", "steady10")), ra["years_n"]["t2m"].tolist())
fl_, ml_, _l = S.table_plan(ra)
nl_ = [f_[0] for f_ in fl_]
check("... in the table with a row for each feature and period it is a whole number after the variable's own "
      "columns, and its definition says what it counts",
      nl_.index("t2m_yn") == nl_.index("t2m_ysd") + 1 and nl_.index("wd10_yn") == nl_.index("wd10_ysd") + 1
      and nl_[-1] == "steady10_yn" and not [n_ for n_ in nl_ if n_.endswith(("_n", "_nexp"))]
      and [(f_[1], f_[2].split(": ")[-1]) for f_ in fl_ if f_[0].endswith("_yn")] == [("LONG", "years averaged")] * 3
      and "its lowest year, its highest year and its standard deviation of the years" in fl_[nl_.index("t2m_yn")][4]
      and "its circular standard deviation of the years" in fl_[nl_.index("wd10_yn")][4]
      and "N_Years counts the years of all the variables together" in fl_[nl_.index("t2m_yn")][4]
      and [r_[nl_.index("t2m_yn") - 1] for r_ in ml_(0)] == [2] * 12, nl_)
check("... and the columns counted before the work are the columns of the table",
      S.columns_needed(0, ra["keys"], S.L_LONG, False, True, 0) == len(fl_),
      (S.columns_needed(0, ra["keys"], S.L_LONG, False, True, 0), len(fl_)))
# The count is the FEATURE's: a cell with no value in the second January. The point on that cell has one
# January; the polygon (three cells in a row, the point's among them) keeps a value from the other two.
hole_nc = os.path.join(work, "one_january_missing_at_a_cell.nc")
shutil.copyfile(months_nc, hole_nc)
ds_ = netCDF4.Dataset(hole_nc, "r+")
ds_.variables["t2m"][12, mr, mc] = np.ma.masked
ds_.close()
rh2_ = S.summarize(S.Era5File(hole_nc), [P1, G1], variables=["t2m", "tp"], summary=S.S_MONTH, across_years=True)
check("a point with no value in one January of two: its count of years for January is 1; the average, the lowest "
      "and the highest year are that one January and there is no standard deviation; every other count is 2",
      rh2_["years_n"]["t2m"][0].tolist() == [1] + [2] * 11 and rh2_["years_n"]["tp"][0].tolist() == [2] * 12
      and near(rh2_["values"]["t2m"]["mean"][0, 0], M["t2m"][0]) and near(rh2_["values"]["t2m"]["ylo"][0, 0], M["t2m"][0])
      and near(rh2_["values"]["t2m"]["yhi"][0, 0], M["t2m"][0]) and bool(np.isnan(rh2_["values"]["t2m"]["ysd"][0, 0])),
      (rh2_["years_n"]["t2m"][0].tolist(), float(rh2_["values"]["t2m"]["mean"][0, 0]), float(M["t2m"][0])))
check("a polygon that keeps a value that January from its other cells has both years",
      int(rh2_["cells"][1]) == 3 and rh2_["years_n"]["t2m"][1].tolist() == [2] * 12,
      (int(rh2_["cells"][1]), rh2_["years_n"]["t2m"][1].tolist()))
fields_, make_, lead_ = S.table_plan(ra, S.L_WIDE, None, False)
check("averages across the years with a row for each feature: a direction's mean, its spread over the hours and "
      "over the years", [f_[0] for f_ in fields_][1:6] == ["t2m_Jan", "t2m_Jan_ylo", "t2m_Jan_yhi", "t2m_Jan_ysd",
                                                         "t2m_Feb"]
      and "wd10_Jan" in [f_[0] for f_ in fields_] and "wd10_Jan_csd" in [f_[0] for f_ in fields_]
      and "wd10_Jan_ysd" in [f_[0] for f_ in fields_] and "wd10_Jan_ylo" not in [f_[0] for f_ in fields_],
      [f_[0] for f_ in fields_][:12])
fields_, make_, lead_ = S.table_plan(ra, S.L_WIDE, None, True)
check("and in a dBASE table", "WD_Jan" in [f_[0] for f_ in fields_] and "WZ_Jan" in [f_[0] for f_ in fields_]
      and "WD_Jan_ysd" in [f_[0] for f_ in fields_] and all(len(f_[0]) <= 10 for f_ in fields_),
      [f_[0] for f_ in fields_][:12])
raw_ = S.summarize(dw, [pt(1, -96.5, 38.5)], variables=["mwd"], summary=S.S_MONTH)
acr_ = S.summarize(dw, [pt(1, -96.5, 38.5)], variables=["mwd"], summary=S.S_MONTH, across_years=True)
check("a wave direction averaged across a single year is that year's, and has no spread of years",
      near(acr_["values"]["mwd"]["mean"], raw_["values"]["mwd"]["mean"]) and np.all(np.isnan(acr_["values"]["mwd"]["ysd"]))
      and near(acr_["values"]["mwd"]["csd"], raw_["values"]["mwd"]["csd"]))
raises("the whole span cannot be averaged across the years", S.Era5SummaryError,
       lambda: S.summarize(m, [P1], summary=S.S_ALL, across_years=True), "nothing to average")
raises("a file of months cannot be summarized by day", S.Era5SummaryError,
       lambda: S.summarize(m, [P1], summary=S.S_DAY), "cannot be summarized by day")
check("estimate: the rows and time steps of a run, from the times alone",
      S.estimate(m, ["t2m"], summary=S.S_YEAR)[:2] == (2, 24) and S.estimate(m, ["wd10"], summary=S.S_YEAR)[1] == 72)

# ==========================================================================================================
#  E. cells without a value (ERA5-Land over the sea), and bilinear interpolation
# ==========================================================================================================
L = S.Era5File(land_nc)
coast = os.path.join(work, "coast.nc")
shutil.copy(land_nc, coast)
ds = netCDF4.Dataset(coast, "a")
for code in L.codes:
    if not L.vars[code].made:
        a = ds.variables[code][:]
        a[:, :, 0:2] = np.ma.masked                              # the two westernmost columns: "sea"
        ds.variables[code][:] = a
ds.close()
C = S.Era5File(coast)
sea_pt = pt(1, *center(C, 1, 0))
land_pt = pt(2, *center(C, 1, 3))
edge = [(center(C, 1, 0)[0] - 0.04, center(C, 2, 0)[1] - 0.04), (center(C, 1, 3)[0] + 0.04, center(C, 2, 0)[1] - 0.04),
        (center(C, 1, 3)[0] + 0.04, center(C, 1, 0)[1] + 0.04), (center(C, 1, 0)[0] - 0.04, center(C, 1, 0)[1] + 0.04)]
rc = S.summarize(C, [sea_pt, land_pt, poly(3, edge)], variables=["t2m"], summary=S.S_ALL, statistics=[S.ST_COUNT])
T2 = read(coast, "t2m")
cells_land = [(r, c) for r in (1, 2) for c in (2, 3)]
ds = netCDF4.Dataset(coast)
area = np.asarray(ds.variables["cell_area"][:], dtype="float64")
ds.close()
wl = np.array([area[r, c] for r, c in cells_land])
vl = np.array([T2[:, r, c].mean() for r, c in cells_land])
check("a point on a cell without a value has none; a polygon's mean is of its cells that have one",
      np.isnan(rc["values"]["t2m"]["mean"][0, 0]) and near(rc["values"]["t2m"]["mean"][1, 0], T2[:, 1, 3].mean())
      and near(rc["values"]["t2m"]["mean"][2, 0], (wl * vl).sum() / wl.sum()) and rc["counts"][2, 0] == 4
      and rc["no_value"]["t2m"] == [1], (rc["values"]["t2m"]["mean"][:, 0], rc["counts"][:, 0]))
x0, y0 = center(C, 1, 1)
bx, by_ = x0 + 0.03, y0 - 0.03                                  # among two "sea" cells and two land cells
bp = pt(4, bx, by_)
rb = S.summarize(C, [bp], variables=["t2m"], summary=S.S_ALL, point_method=S.PT_BILINEAR)
rows_, cols_, ww = PS.point_cells([bx], [by_], C.lattice, bilinear=True)
vals = np.array([T2[:, r, c].mean() for r, c in zip(rows_, cols_)])
ok = np.isfinite(vals)
check("bilinear: a cell without a value is left out and the others count for more",
      len(vals) == 4 and ok.sum() == 2 and np.isfinite(rb["values"]["t2m"]["mean"][0, 0])
      and near(rb["values"]["t2m"]["mean"][0, 0], (ww[ok] * vals[ok]).sum() / ww[ok].sum()), (vals, ww))

# ==========================================================================================================
#  F. preliminary values, names of columns, small things
# ==========================================================================================================
prelim_nc = build("prelim.nc", E.SET_ERA5, E.STEP_DAILY, ["t2m"], "2025-02-20", "2025-02-28", day_offset=-6,
                  fake={"prelim_from": H(datetime.datetime(2025, 2, 26))})
pr = S.Era5File(prelim_nc)
ds = netCDF4.Dataset(prelim_nc)
said_ = str(getattr(ds, "preliminary_values", ""))
ds.close()
check("the steps the file says are preliminary are its newest ones", pr.prelim == {6, 7, 8} or pr.prelim == {5, 6, 7, 8},
      (pr.prelim, said_))
rpr = S.summarize(pr, [P1], summary=S.S_ALL)
check("and a period counts them", rpr["rows"][0].prelim == len(pr.prelim) and rpr["prelim_known"])
check("the sentence ERA5 Climate Data writes is read in each of its forms",
      S.preliminary_steps("All 3 time steps hold preliminary values: x", [1, 2, 3], S.DAILY) == {0, 1, 2}
      and S.preliminary_steps("The time step holds preliminary values: x", [datetime.datetime(2025, 1, 1)], S.MONTHLY) == {0}
      and S.preliminary_steps("2 of the 4 time steps (the first of them 2025-01-03) hold preliminary values",
                              [datetime.datetime(2025, 1, k) for k in (1, 2, 3, 4)], S.DAILY) == {2, 3}
      and S.preliminary_steps("", [1], S.DAILY) is None)
codes = list(S.CODE2)
dbf_ok = []
for code in codes:
    # periods of their own year, and (with ylo, yhi, ysd) the same period of every year
    for tok, across_ in (("_202501", False), ("20250115", False), ("_2025DJF", False), ("_2025", False),
                         ("_WY2025", False), ("_Y2025", False), ("_S2025", False), ("_all", False), ("_Jan", True),
                         ("_DJF", True), ("_mean", True), ("_d0115", True)):
        r = S.Row()
        r.short, r.token = tok, "mean" if tok == "_mean" else "x"
        names = [S.wide_field(code, r, "mean", True)]
        if across_:
            names += [S.wide_field(code, r, k, True) for k in ("ylo", "yhi", "ysd")]
        if code in S.CSD2:
            names.append(S.wide_field(code, r, "csd", True))
        dbf_ok.append(all(len(n_) <= 10 for n_ in names))
    for key in ("min", "max", "sd", "csd", "ylo", "yhi", "ysd"):
        dbf_ok.append(len(S.stat_field(code, key, True)) <= 10)
check("every column name of a dBASE table fits in ten letters, for every variable ERA5 Climate Data writes",
      all(dbf_ok) and len(set(S.CODE2.values())) == len(set(S.CODE2)) - 1)
check("every variable ERA5 Climate Data can write has a two-letter code",
      all(v.code in S.CODE2 for e in E.ELEMENTS for v in e._vars), [v.code for e in E.ELEMENTS for v in e._vars
                                                                    if v.code not in S.CODE2])
check("the circular standard deviation: 0 for one direction, sqrt(-2 ln R) in degrees, none for R = 0",
      S.circular_sd(1.0) == 0.0 and near(S.circular_sd(0.5), np.degrees(math.sqrt(-2 * math.log(0.5))))
      and np.isnan(S.circular_sd(0.0)))
check("Fisher's angular deviation follows from the same R (as the help says): within 5% for R above 0.82",
      abs(np.degrees(math.sqrt(2 * (1 - 0.83))) / S.circular_sd(0.83) - 1) < 0.05)

# ==========================================================================================================
#  G. with ArcGIS: features, the table, its metadata, charts
# ==========================================================================================================
import arcpy  # noqa: E402

arcpy.env.overwriteOutput = True
gdb = os.path.join(work, "scratch.gdb")
arcpy.management.CreateFileGDB(work, "scratch.gdb")
wgs = arcpy.SpatialReference(4326)
utm = arcpy.SpatialReference(32614)
nad83 = arcpy.SpatialReference(4269)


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


pts = os.path.join(gdb, "pts_utm")
arcpy.management.CreateFeatureclass(gdb, "pts_utm", "POINT", spatial_reference=utm)
arcpy.management.AddFields(pts, [["Name", "TEXT", "", 20, "", ""], ["Site", "LONG", "", "", "", ""]])
want = [(1, 2), (0, 0), (2, 4)]
with arcpy.da.InsertCursor(pts, ["SHAPE@", "Name", "Site"]) as cur:
    for i, (r, c) in enumerate(want):
        x, y = center(d, r, c)
        cur.insertRow([arcpy.PointGeometry(arcpy.Point(x + 0.03, y - 0.02), wgs).projectAs(utm), "site %d" % i, 10 + i])
feats, kind, words = S.read_features(pts, "Name", d.lattice)
got = [tuple(int(v_[0]) for v_ in S.feature_cells(f, d)[:2]) for f in feats]
check("points in UTM are taken to WGS 84 and fall in their cells", kind == "point" and got == want and words == "3 points",
      got)
lines = os.path.join(gdb, "lines")
arcpy.management.CreateFeatureclass(gdb, "lines", "POLYLINE", spatial_reference=nad83)
line = arcpy.Polyline(arcpy.Array([arcpy.Point(-96.85, 38.35), arcpy.Point(-96.3, 38.57)]), nad83)
with arcpy.da.InsertCursor(lines, ["SHAPE@"]) as cur:
    cur.insertRow([line])
lf, _k, _w = S.read_features(lines, None, d.lattice)
_r, _c, lw, _h = S.feature_cells(lf[0], d)
geo = line.projectAs(wgs).getLength("GEODESIC", "METERS")
check("a line's cells are weighted by the length inside each; together they are the line's length on WGS 84",
      abs(lw.sum() - geo) / geo < 1e-4 and len(lw) >= 3, (lw.sum(), geo))
polys = os.path.join(gdb, "polys")
arcpy.management.CreateFeatureclass(gdb, "polys", "POLYGON", spatial_reference=nad83)
with arcpy.da.InsertCursor(polys, ["SHAPE@"]) as cur:
    cur.insertRow([arcpy.PointGeometry(arcpy.Point(*center(d, 1, 2)), nad83).buffer(0.3)])
pf, _k, _w = S.read_features(polys, None, d.lattice)
n_v = sum(len(p_[0]) for p_ in pf[0].parts) - 1
check("a geodatabase circle (a true curve) becomes straight pieces within a four-hundredth of a cell of it",
      n_v > 36 and 0.3 * (1 - math.cos(math.pi / n_v)) <= d.lattice.cell / 400.0 + 1e-9, n_v)

# ---- a file across the 180th meridian (Jeff, 25 December 2026): ERA5 Climate Data writes its longitudes on past
# 180, and features come from ArcGIS between -180 and 180: a point at 178.8 W is at 181.2 in the file
across_nc = build("across.nc", E.SET_ERA5, E.STEP_DAILY, ["t2m"], "2025-01-10", "2025-01-11",
                  box=(179.6, -18.0, 181.2, -17.0), day_offset=0)
da = S.Era5File(across_nc)
lons_ = read(across_nc, "lon")
check("across 180 degrees: the file's cells run from 179.25 on past 180 to 181.5",
      abs(da.lattice.west - 179.125) < 1e-9 and abs(da.lattice.east - 181.625) < 1e-9 and da.lattice.cols == 10,
      (da.lattice.west, da.lattice.east))
check("across 180 degrees: the days' clock of such a file of hours would be that of its middle (UTC-12), not of a "
      "longitude that does not exist", da.default_offset() == -12, da.default_offset())
isles = os.path.join(gdb, "isles")
arcpy.management.CreateFeatureclass(gdb, "isles", "POINT", spatial_reference=wgs)
arcpy.management.AddField(isles, "Name", "TEXT", field_length=20)
with arcpy.da.InsertCursor(isles, ["SHAPE@XY", "Name"]) as cur:
    cur.insertRow([(179.6, -17.4), "west of it"])
    cur.insertRow([(-178.8, -17.6), "east of it"])
side_ = []
try:
    fi, _k, _w = S.read_features(isles, "Name", da.lattice, side_)
except TypeError:                                               # an engine from before 25 December 2026
    fi, _k, _w = S.read_features(isles, "Name", da.lattice)
cells_ = [tuple(int(v_[0]) if len(v_) else -1 for v_ in S.feature_cells(f, da)[:2]) for f in fi]
col_west = int(np.argmin(np.abs(lons_ - 179.5)))               # the cell whose center is 179.5 holds 179.6
col_east = int(np.argmin(np.abs(lons_ - 181.25)))              # ... and 181.25 holds 181.2, which is 178.8 W
check("across 180 degrees: a point at 179.6 E and a point at 178.8 W each fall in their own cell of the file "
      "(the second at 181.2)", [c_[1] for c_ in cells_] == [col_west, col_east] and col_east - col_west == 7, cells_)
check("across 180 degrees: ... and the run is told to say that a feature was matched across the meridian",
      len(side_) == 1 and "from 179.25 to 181.5" in side_[0] and "1 of the features lies on the other side" in side_[0]
      and "178.8 W is at 181.2" in side_[0], side_)
m_ = Msgs()
out = os.path.join(gdb, "isles_days")
try:
    res = S.run(isles, across_nc, out, id_field="Name", summary=S.S_EACH, messages=m_, layer_name="isles")
    names, rows = table_rows(out)
    east_ = [r_ for r_ in rows if r_[1] == "east of it"]
    want_ = read(across_nc, "t2m")[:, int(cells_[1][0]), col_east]
    check("across 180 degrees: a whole run gives the point at 178.8 W the values of the cell at 181.25, on both days",
          len(rows) == 4 and len(east_) == 2 and near([r_[names.index("t2m")] for r_ in east_], want_, 1e-4)
          and not any("no value" in t_ or "outside" in t_ for t_ in m_.warn), (len(rows), east_, m_.warn))
    check("across 180 degrees: ... and says in its messages that it matched a feature across the meridian",
          any("on the other side of the 180th meridian" in t_ for t_ in m_.info), m_.info[-6:])
except Exception as e_:                                         # noqa: BLE001
    check("across 180 degrees: a whole run", False, repr(e_)[:300])
# a polygon across the meridian, drawn on a projected map of the Pacific: ArcGIS parts it at 180 degrees
pdc_ = arcpy.SpatialReference(3832)                            # WGS 1984 PDC Mercator, central meridian 150 E
per_ = 111319.490793
south_ = arcpy.PointGeometry(arcpy.Point(179.4, -17.9), wgs).projectAs(pdc_).firstPoint.Y
north_ = arcpy.PointGeometry(arcpy.Point(179.4, -17.1), wgs).projectAs(pdc_).firstPoint.Y
ring_ = arcpy.Polygon(arcpy.Array([arcpy.Point((179.4 - 150) * per_, south_), arcpy.Point((179.4 - 150) * per_, north_),
                                   arcpy.Point((181.4 - 150) * per_, north_), arcpy.Point((181.4 - 150) * per_, south_)]),
                      pdc_)
straddle = os.path.join(gdb, "straddle")
arcpy.management.CreateFeatureclass(gdb, "straddle", "POLYGON", spatial_reference=pdc_)
with arcpy.da.InsertCursor(straddle, ["SHAPE@"]) as cur:
    cur.insertRow([ring_])
fs, _k, _w = S.read_features(straddle, None, da.lattice)
rows_, cols_, _wt, _how = S.feature_cells(fs[0], da)
inside_ = sorted(set(int(c_) for c_ in cols_))
want_cols = [i_ for i_, v_ in enumerate(lons_) if 179.4 < v_ < 181.4]
check("across 180 degrees: a polygon from 179.4 E to 178.6 W takes the cells on BOTH sides of the meridian, and is "
      "not said to reach beyond the file", inside_ == want_cols and len(want_cols) == 8
      and not S.reaches_beyond(fs[0], da.lattice), (inside_, want_cols))
# nothing is moved for a file between -180 and 180
before_ = [np.array(p_[0]) for f in feats for p_ in f.parts]
moved_ = S.to_the_files_side(feats, d.lattice) if hasattr(S, "to_the_files_side") else -1
check("across 180 degrees: nothing is moved for a file that lies between -180 and 180",
      moved_ == 0 and all(np.array_equal(a_, p_[0]) for a_, (p_) in zip(before_, [p_ for f in feats for p_ in f.parts])))
globe_ = PS.Lattice(-180.125, 90.125, 0.25, 721, 1440)        # the whole globe, as Copernicus gives it from 180 W
gp_ = [pt(1, 179.95, 10.0), pt(2, -179.95, 10.0), pt(3, 0.0, 10.0)]
moved_ = S.to_the_files_side(gp_, globe_) if hasattr(S, "to_the_files_side") else -1
check("across 180 degrees: in a file of the whole globe a point at 179.95 E falls in the first cell (centered on "
      "180 W, half of it east of the meridian)", moved_ == 1 and abs(float(gp_[0].parts[0][0][0]) + 180.05) < 1e-9
      and float(gp_[1].parts[0][0][0]) == -179.95 and float(gp_[2].parts[0][0][0]) == 0.0,
      [float(g_.parts[0][0][0]) for g_ in gp_])
da.close()

m_ = Msgs()
out = os.path.join(gdb, "by_month")
res = S.run(pts, days_nc, out, id_field="Name", summary=S.S_MONTH, messages=m_, layer_name="pts_utm")
names, rows = table_rows(out)
check("a run: a row for each point and month, with the file's names for the columns",
      names[:9] == ["Feat_OID", "Name", "Period", "Start_Date", "End_Date", "Year", "N_Steps", "N_Expected", "t2m"]
      and "wd10_csd" in names and "steady10" in names and len(rows) == 6 and res["written"] == 6, names)
r1 = [r_ for r_ in rows if r_[1] == "site 0" and r_[2] == "2025-01"][0]
check("and the engine's numbers, to seven significant digits", abs(r1[names.index("t2m")] - read(days_nc, "t2m")[jan, 1, 2].mean()) < 1e-4)
check("the run tells of the waves' file beside the main one",
      any("summarize it in a run of its own" in t for t in m_.info), m_.info[:3])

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
      len(own_) == 1 and PS._id_plan("sum_pts_join", own_[0], os.path.join(gdb, "x"), False)[:2] == ["Name", "TEXT"]
      and PS._id_plan("sum_pts_join", "Name", os.path.join(work, "x.dbf"), True)[0] == "Name"
      and PS._id_plan("sum_pts_join", "pt_join_notes.Note", os.path.join(work, "x.dbf"), True)[0] == "Note",
      (own_, PS._id_plan("sum_pts_join", own_[0], os.path.join(gdb, "x"), False) if own_ else None))
for given_, tag_ in ((own_[0], "as the layer has it"), ("Name", "by its plain name")):
    out_j = os.path.join(gdb, "joined_" + tag_.split()[0])
    S.run("sum_pts_join", days_nc, out_j, id_field=given_, summary=S.S_MONTH, messages=Msgs())
    check("a run on features with a join, the field given %s: the table of the run without the join" % tag_,
          list(table_rows(out_j)) == [names, rows], table_rows(out_j)[0][:4])
raises("features with a join: a field that neither table has is named in the refusal", S.Era5SummaryError,
       lambda: S.read_features("sum_pts_join", "Nope", d.lattice), "no field named Nope")
md = arcpy.metadata.Metadata(out)
root = ET.fromstring(md.xml)
attrs = {a.findtext("attrlabl"): a.findtext("attrdef") or "" for a in root.findall("eainfo/detailed/attr")}
check("the table's metadata defines every column, with its units (Jeff, 6 December 2026)",
      all(n_ in attrs and attrs[n_] for n_ in names) and "Units: degrees Celsius" in attrs["t2m"]
      and "Units: millimeters" in attrs["tp"] and "circular standard deviation" in attrs["wd10_csd"]
      and "Units: degrees" in attrs["wd10_csd"] and "The columns" in (md.description or ""),
      [n_ for n_ in names if not attrs.get(n_)])
check("and says how to cite the data", "Copernicus" in (md.credits or "") and "Neither the European Commission"
      in (md.accessConstraints or ""))
ix = sorted(i_.fields[0].name for i_ in arcpy.ListIndexes(out) if len(i_.fields) == 1 and i_.fields[0].type != "OID")
check("the table has an attribute index on the object IDs' column and on the field that names the features "
      "(Jeff, 9 December 2026), and the run says so",
      ix == ["Feat_OID", "Name"] and res["indexed"] == ["Feat_OID", "Name"]
      and any("Feat_OID and Name have attribute indexes" in t for t in m_.info), (ix, res.get("indexed")))
n_days = read(days_nc, "t2m").shape[0]
check("the run's closing line counts each time step of the file once, however many variables were read of it",
      res["steps_read"] == n_days and res["grids"] > n_days
      and any("from {} time step(s) of the file, read in ".format(n_days) in t for t in m_.info)
      and not any("in 0 seconds" in t for t in m_.info),
      (res["steps_read"], res["grids"], n_days, [t for t in m_.info if t.startswith("Wrote ")]))
specs = res["charts"]
check("charts for every variable but the direction", [s_["code"] for s_ in specs] ==
      [c for c in res["codes"] if c != "wd10"] and res["no_charts"] is None)
png = os.path.join(work, "month_chart.png")
ch = S.build_charts(specs[:1], data_source=out)[0]
ch.exportToPNG(png, 600, 400)
check("a chart draws outside ArcGIS Pro", os.path.isfile(png) and os.path.getsize(png) > 2000)

# a dBASE table, short names, -999
folder = os.path.join(work, "out_folder")
os.makedirs(folder)
m_ = Msgs()
res = S.run(lines, days_nc, os.path.join(folder, "lines"), summary=S.S_ALL, statistics=S.STATISTICS,
            variables=["t2m", "steady10", "wd10"], messages=m_)
names, rows = table_rows(res["table"])
check("a dBASE table: .dbf, and the statistics' names cut to ten letters",
      res["table"].endswith(".dbf") and all(len(n_) <= 10 for n_ in names) and "wd10_csd" in names and "wd10_sd" in names
      and "t2m_min" in names, names)
check("a dBASE table has its index too, in a file beside it (no field was named, so the object IDs' column alone)",
      res["indexed"] == ["Feat_OID"] and os.path.isfile(os.path.join(folder, "lines.Feat_OID.atx"))
      and any("The column Feat_OID has an attribute index" in t for t in m_.info),
      (res.get("indexed"), sorted(os.listdir(folder))))
# comma-separated text
m_ = Msgs()
res = S.run(pts, days_nc, os.path.join(folder, "points.csv"), summary=S.S_ALL, messages=m_)
check("comma-separated text", res["table"].lower().endswith("points.csv") and os.path.isfile(res["table"]))
check("comma-separated text has no index, and the run does not speak of one",
      res["indexed"] == [] and not any("attribute index" in t for t in m_.info)
      and not [f_ for f_ in os.listdir(folder) if f_.lower().startswith("points") and f_.lower().endswith(".atx")],
      (res.get("indexed"), sorted(os.listdir(folder))))
# the format with a row for each feature
m_ = Msgs()
res = S.run(pts, days_nc, os.path.join(gdb, "wide"), id_field="Site", layout=S.L_WIDE, summary=S.S_MONTH,
            variables=["t2m", "wd10"], messages=m_)
names, rows = table_rows(os.path.join(gdb, "wide"))
check("a row for each feature: t2m_2025_01, wd10_2025_01_csd", names == ["Feat_OID", "Site", "t2m_2025_01", "t2m_2025_02",
                                                                        "wd10_2025_01", "wd10_2025_01_csd",
                                                                        "wd10_2025_02", "wd10_2025_02_csd"], names)
check("that table has no column N_Prelim, so no warning of its run says the column counts the preliminary values; "
      "and it has its two indexes",
      "N_Prelim" not in names and not any("the column N_Prelim counts them" in t for t in m_.warn)
      and res["indexed"] == ["Feat_OID", "Site"], (m_.warn, res.get("indexed")))
res = S.run(pts, days_nc, os.path.join(folder, "wide.dbf"), layout=S.L_WIDE, summary=S.S_MONTH, variables=["t2m", "wd10"],
            messages=Msgs())
names, rows = table_rows(res["table"])
check("and in a dBASE table: two-letter codes", names == ["Feat_OID", "T2_202501", "T2_202502", "WD_202501",
                                                          "WZ_202501", "WD_202502", "WZ_202502"], names)
raises("hours do not fit a dBASE table with a row for each feature", S.Era5SummaryError,
       lambda: S.run(pts, hours_nc, os.path.join(folder, "hours_wide.dbf"), layout=S.L_WIDE, variables=["t2m"],
                     messages=Msgs()), "ten letters")
# an hourly table: the hour in a column of its own; a chart by the hour
res = S.run(pts, hours_nc, os.path.join(gdb, "hours"), variables=["t2m", "tp"], messages=Msgs())
names, rows = table_rows(os.path.join(gdb, "hours"))
check("each hour: Start_Date holds the hour, and Hour_UTC says it", "Hour_UTC" in names and len(rows) == 216
      and rows[13][names.index("Hour_UTC")] == 13 and rows[13][names.index("Start_Date")].hour == 13)
ch = S.build_charts(res["charts"][:1], data_source=os.path.join(gdb, "hours"))[0]
png = os.path.join(work, "hour_chart.png")
ch.exportToPNG(png, 600, 400)
check("a chart along the hours draws", res["charts"][0]["interval"] == ("HOURS", 1) and os.path.getsize(png) > 2000)
# Jeff's ERA5-Land file: the sea
m_ = Msgs()
sea = os.path.join(gdb, "sea")
arcpy.management.CreateFeatureclass(gdb, "sea", "POINT", spatial_reference=nad83)
with arcpy.da.InsertCursor(sea, ["SHAPE@"]) as cur:
    for x, y in ((-123.1, 37.6), (-121.49, 38.58)):
        cur.insertRow([arcpy.PointGeometry(arcpy.Point(x, y), nad83)])
res = S.run(sea, REAL_LAND, os.path.join(gdb, "sea_out"), summary=S.S_ALL, messages=m_)
names, rows = table_rows(os.path.join(gdb, "sea_out"))
check("Jeff's ERA5-Land file: a point at sea has no value, and the run names it and points to bilinear",
      rows[0][names.index("t2m")] is None and rows[1][names.index("t2m")] is not None
      and any("ERA5-Land holds no value over the sea" in t and "bilinear" in t for t in m_.warn), m_.warn)
check("and the last day's preliminary values are counted", rows[1][names.index("N_Prelim")] == 1)

# Jeff's two real files by hand: the whole month at a point
for path_ in (REAL_ERA5, REAL_LAND):
    src = S.Era5File(path_)
    x, y = -121.49, 38.58                                       # Sacramento
    r, c = cell_of(src, x, y)
    rr_ = S.summarize(src, [pt(1, x, y)], summary=S.S_ALL)
    vals = {code: read(path_, code)[:, r, c] for code in ("t2m", "tp", "u10", "v10", "ws10")}
    U, V = vals["u10"].mean(), vals["v10"].mean()
    check("Jeff's {} file at Sacramento, by hand: September's mean, total, wind direction and steadiness".format(src.dataset),
          near(rr_["values"]["t2m"]["mean"][0, 0], vals["t2m"].mean(), 1e-6)
          and near(rr_["values"]["tp"]["mean"][0, 0], vals["tp"].sum(), 1e-6)
          and ang_diff(rr_["values"]["wd10"]["mean"][0, 0], deg(np.arctan2(-U, -V)) % 360) < 1e-6
          and near(rr_["values"]["steady10"]["mean"][0, 0], math.hypot(U, V) / vals["ws10"].mean(), 1e-6),
          (rr_["values"]["t2m"]["mean"][0, 0], vals["t2m"].mean()))
    src.close()

# ==========================================================================================================
#  G2. the independent review of 25 December 2026
# ==========================================================================================================
# ---- a statistic's column never takes the name of a variable the file holds ---------------------------------
# The file of days holds t2m and also t2m_max and t2m_min (the day's highest and lowest temperature). With the
# highest and lowest cell asked for, the column t2m_max was the highest CELL of t2m, and the variable t2m_max
# was renamed t2m_max_1, without a word.
alone = S.run(polys, days_nc, os.path.join(gdb, "names_alone"), summary=S.S_ALL, variables=["t2m_max", "t2m_min"],
              messages=Msgs())
n_a, r_a = table_rows(alone["table"])
cells_ = S.run(polys, days_nc, os.path.join(gdb, "names_cells"), summary=S.S_ALL, statistics=S.STATISTICS,
               variables=["t2m"], messages=Msgs())
n_c, r_c = table_rows(cells_["table"])
for where_, tag_ in ((os.path.join(gdb, "names_both"), "a geodatabase table"), (os.path.join(folder, "names_both.dbf"), "a dBASE table")):
    m_ = Msgs()
    both = S.run(polys, days_nc, where_, summary=S.S_ALL, statistics=S.STATISTICS, variables=["t2m", "t2m_max", "t2m_min"],
                 messages=m_)
    n_b, r_b = table_rows(both["table"])
    check("names, {}: the column t2m_max is the variable t2m_max (the day's highest temperature) and t2m_min the variable "
          "t2m_min".format(tag_),
          "t2m_max" in n_b and "t2m_min" in n_b and near(r_b[0][n_b.index("t2m_max")], r_a[0][n_a.index("t2m_max")], 1e-5)
          and near(r_b[0][n_b.index("t2m_min")], r_a[0][n_a.index("t2m_min")], 1e-5),
          (n_b, r_b[0][n_b.index("t2m_max")] if "t2m_max" in n_b else None, r_a[0][n_a.index("t2m_max")]))
    # Jeff, 25 December 2026: t2m_max_1 for dBASE (ten letters); elsewhere a name long enough to be clear
    hi_, lo_ = ("t2m_max_1", "t2m_min_1") if where_.endswith(".dbf") else ("t2m_highest_cell", "t2m_lowest_cell")
    check("names, {}: the highest and lowest cell of t2m have columns of their own, {} and {}, with the right "
          "numbers".format(tag_, hi_, lo_),
          hi_ in n_b and lo_ in n_b
          and near(r_b[0][n_b.index(hi_)], r_c[0][n_c.index("t2m_max")], 1e-5)
          and near(r_b[0][n_b.index(lo_)], r_c[0][n_c.index("t2m_min")], 1e-5)
          and r_c[0][n_c.index("t2m_max")] != r_a[0][n_a.index("t2m_max")], n_b)
    check("names, {}: a statistic whose name no variable has keeps the name the help gives it (t2m_sd)".format(tag_),
          "t2m_sd" in n_b and not [n_ for n_ in n_b if n_.startswith("t2m_sd_")], n_b)
    check("names, {}: the run says which column holds which".format(tag_),
          any(t.startswith("The column t2m_max holds the variable t2m_max, which the file has. The highest cell of t2m")
              and t.endswith("is in the column {}.".format(hi_)) for t in m_.warn)
          and any("The lowest cell of t2m" in t and t.endswith("is in the column {}.".format(lo_)) for t in m_.warn), m_.warn)
    if not where_.endswith(".dbf"):
        al_ = dict((f_.name, f_.aliasName) for f_ in arcpy.ListFields(both["table"]))
        check("names, a geodatabase table: the alias of each of the two columns says which it is",
              al_.get("t2m_highest_cell", "").endswith(": highest cell") and not al_["t2m_max"].endswith("highest cell"),
              (al_.get("t2m_highest_cell"), al_["t2m_max"]))
check("names: a table without the two variables is named as before, and nothing is said",
      "t2m_max" in n_c and "t2m_max_1" not in n_c and "t2m_highest_cell" not in n_c
      and cells_.get("stat_renamed") in (None, []), n_c)

# ---- a feature that lies partly beyond the file's cells ---------------------------------------------------------
edge = os.path.join(gdb, "edge_polys")
arcpy.management.CreateFeatureclass(gdb, "edge_polys", "POLYGON", spatial_reference=nad83)
lt_ = d.lattice
with arcpy.da.InsertCursor(edge, ["SHAPE@"]) as cur:
    for x0, y0, x1, y1 in ((lt_.west + 0.1, lt_.north - 0.2, lt_.west + 0.6, lt_.north + 0.4),        # reaches north of the file
                           (lt_.west + 0.1, lt_.south + 0.05, lt_.west + 0.6, lt_.south + 0.45),      # inside
                           (lt_.east + 1.0, lt_.south, lt_.east + 1.4, lt_.north)):                   # wholly outside
        cur.insertRow([arcpy.Polygon(arcpy.Array([arcpy.Point(x0, y0), arcpy.Point(x0, y1), arcpy.Point(x1, y1),
                                                  arcpy.Point(x1, y0), arcpy.Point(x0, y0)]), nad83)])
m_ = Msgs()
res = S.run(edge, days_nc, os.path.join(gdb, "edge_out"), summary=S.S_ALL, variables=["t2m"], messages=m_)
ef, _k, _w = S.read_features(edge, None, d.lattice)
check("beyond the file: a polygon that reaches north of the file's cells does; one inside does not",
      S.reaches_beyond(ef[0], d.lattice) and not S.reaches_beyond(ef[1], d.lattice) and S.reaches_beyond(ef[2], d.lattice))
check("beyond the file: the run WARNS that the polygon is summarized from the part the file covers, and names it alone",
      [t for t in m_.warn if t.startswith("1 feature(s) reach beyond the area that the file's cells cover")
       and "object ID(s) {}.".format(ef[0].oid) in t and "not those of the whole features" in t] != [], m_.warn)
check("beyond the file: the polygon wholly outside is said to have no values, as before, and not counted with the first",
      any(t.startswith("1 feature(s) have no values at all") and "object ID(s) {}.".format(ef[2].oid) in t for t in m_.warn), m_.warn)
m_ = Msgs()
S.run(polys, days_nc, os.path.join(gdb, "edge_none"), summary=S.S_ALL, variables=["t2m"], messages=m_)
check("beyond the file: features inside the file bring no such warning", not [t for t in m_.warn if "reach beyond" in t], m_.warn)
# Points just outside the file's edge, interpolated (Jeff, 29 December 2026): counted in a warning of their own.
lt_ = d.lattice
ep = [pt(61, lt_.west - 0.3 * lt_.cell, lt_.north - 1.5 * lt_.cell),          # 0.3 of a cell west of the edge
      pt(62, lt_.west + 0.2 * lt_.cell, lt_.north - 1.5 * lt_.cell),          # inside, in the edge cell's outer half
      pt(63, lt_.west - 0.7 * lt_.cell, lt_.north - 1.5 * lt_.cell)]          # more than half a cell out
re2 = S.summarize(d, ep, variables=["t2m"], summary=S.S_ALL, point_method=S.PT_BILINEAR)
line_ = PS.edge_words(re2, ep, "the file's cells")
check("edge points: one point just outside the file's cells was interpolated with partial data, and is named",
      list(re2["edge_points"]) == [1, 0, 0] and list(re2["no_values"]) == [False, False, True] and line_ is not None
      and line_.startswith("1 point(s) lie just outside the edge of the file's cells (by less than half a cell) and "
                           "were interpolated with partial data: object ID(s) 61.")
      and S.beyond_words(re2, ep) is None, (list(re2["edge_points"]), list(re2["no_values"]), line_, S.beyond_words(re2, ep)))
re2 = S.summarize(d, ep, variables=["t2m"], summary=S.S_ALL)
check("edge points: none when each point has the cell it lies in", PS.edge_words(re2, ep, "the file's cells") is None
      and list(re2["no_values"]) == [True, False, True], list(re2["no_values"]))

# ---- a cell with a value in some time steps of a period and none in others --------------------------------------
gap_nc = os.path.join(work, "gap.nc")
shutil.copyfile(days_nc, gap_nc)
ds_ = netCDF4.Dataset(gap_nc, "r+")
r1_, c1_ = want[0]
ds_.variables["t2m"][9, :, :] = np.ma.masked                    # 10 January: no cell has a value
ds_.variables["tp"][40, r1_, c1_] = np.ma.masked                # 10 February: one cell has none
ds_.close()
m_ = Msgs()
res = S.run(pts, gap_nc, os.path.join(gdb, "gap_out"), id_field="Name", summary=S.S_MONTH, variables=["t2m", "tp"], messages=m_)
names, rows = table_rows(res["table"])
by_ = {(r_[names.index("Name")], r_[names.index("Period")]): r_ for r_ in rows}
check("a gap: a month with one day that no cell has a value for is empty at every feature (the rule as it is), and the "
      "other month is not",
      all(by_[("site %d" % i, "2025-01")][names.index("t2m")] is None for i in range(3))
      and all(by_[("site %d" % i, "2025-02")][names.index("t2m")] is not None for i in range(3)),
      [(k_, r_[names.index("t2m")]) for k_, r_ in sorted(by_.items())])
check("a gap: the run WARNS of it, with the variable, the period, and that no cell is left",
      any(t.startswith("t2m: in 1 period(s) some of the cells have a value in some time steps and none in others.")
          and "2025-01" in t and "In 1 of them no cell is left, so every feature is empty: 2025-01." in t for t in m_.warn), m_.warn)
check("a gap in one cell: the point on it has no total for that month, the others have, and the warning names the month "
      "without saying that no cell is left",
      by_[("site 0", "2025-02")][names.index("tp")] is None and by_[("site 1", "2025-02")][names.index("tp")] is not None
      and any(t.startswith("tp: in 1 period(s)") and "2025-02" in t and "no cell is left" not in t for t in m_.warn), m_.warn)
# Jeff, 25 December 2026: a time step that is in the file and holds no value is what ERA5 gave. It is never dropped
# (a table with a row for each time step shows it, empty), and it is never counted as a LACKING time step.
check("an empty time step: the warning says that it is not a missing time step, and that Keep does not apply to it",
      any('they are not missing time steps: N_Steps counts them, and "Keep periods that lack some of their time steps" does '
          'not apply to them' in t for t in m_.warn), m_.warn)
check("an empty time step: N_Steps of the month that holds it is the whole month, as N_Expected is",
      (by_[("site 0", "2025-01")][names.index("N_Steps")], by_[("site 0", "2025-01")][names.index("N_Expected")]) == (31, 31),
      (by_[("site 0", "2025-01")][names.index("N_Steps")], by_[("site 0", "2025-01")][names.index("N_Expected")]))
mk_ = Msgs()
resk_ = S.run(pts, gap_nc, os.path.join(gdb, "gap_keep"), id_field="Name", summary=S.S_MONTH, variables=["t2m", "tp"],
              keep_incomplete=True, messages=mk_)
nk_, rk_ = table_rows(resk_["table"])
byk_ = {(r_[nk_.index("Name")], r_[nk_.index("Period")]): r_ for r_ in rk_}
check("an empty time step: with Keep checked the month is empty all the same (Keep is for time steps absent from the file)",
      all(byk_[("site %d" % i, "2025-01")][nk_.index("t2m")] is None for i in range(3))
      and sorted(byk_) == sorted(by_), sorted(byk_)[:4])
me_ = Msgs()
rese_ = S.run(pts, gap_nc, os.path.join(gdb, "gap_each"), id_field="Name", summary=S.S_EACH, variables=["t2m", "tp"], messages=me_)
ne_, re_ = table_rows(rese_["table"])
tenth_ = [r_ for r_ in re_ if r_[ne_.index("Start_Date")] == datetime.datetime(2025, 1, 10)]
ninth_ = [r_ for r_ in re_ if r_[ne_.index("Start_Date")] == datetime.datetime(2025, 1, 9)]
check("an empty time step, a row for each time step: the row of the empty day is WRITTEN for every feature, with no "
      "value for the variable that has none and the value of the variable that has one",
      len(tenth_) == 3 and all(r_[ne_.index("t2m")] is None and r_[ne_.index("tp")] is not None for r_ in tenth_)
      and len(ninth_) == 3 and all(r_[ne_.index("t2m")] is not None for r_ in ninth_)
      and len(re_) == 3 * len(set(r_[ne_.index("Start_Date")] for r_ in re_)),
      (len(tenth_), [(r_[ne_.index("t2m")], r_[ne_.index("tp")]) for r_ in tenth_], len(re_)))
defs_ = dict((f_[0], f_[4]) for f_ in rese_.get("fields") or [])
check("an empty time step: the definition of N_Steps says that a time step with no value counts",
      "counts here whether or not it holds a value" in (defs_.get("N_Steps") or ""), defs_.get("N_Steps"))
m_ = Msgs()
S.run(pts, days_nc, os.path.join(gdb, "gap_none"), id_field="Name", summary=S.S_MONTH, variables=["t2m", "tp"], messages=m_)
check("a gap: a file without gaps brings no such warning", not [t for t in m_.warn if "none in others" in t], m_.warn)


# ==========================================================================================================
#  The minor faults of the independent review (25 December 2026). The check of each fault was seen to fail on
#  the engine as it stood before the fix; the checks that say "as before" pass on both.
# ==========================================================================================================
def tried(fn):
    """(what fn gave, None) or (None, the error it raised): a check must FAIL on an engine without the fix, and
    not stop the suite."""
    try:
        return fn(), None
    except Exception as e_:                                      # noqa: BLE001
        return None, e_


D_ = datetime.date
span_, err_ = tried(lambda: (h.days_span(S.S_DAY, None), h.days_span(S.S_EACH), h.days_span(S.S_DAY, 10),
                             d.days_span(S.S_MONTH), h.days_span(S.S_DAY, 99)))
check("the file's days as a run places them: a file of hours on the clock UTC-6 begins on 31 January, on UTC+10 it "
      "ends on 4 February; each hour on its own, and a file of days, keep the dates of their stamps",
      err_ is None and span_ == ((D_(2025, 1, 31), D_(2025, 2, 3)), (D_(2025, 2, 1), D_(2025, 2, 3)),
                                 (D_(2025, 2, 1), D_(2025, 2, 4)), (D_(2025, 1, 1), D_(2025, 2, 28)),
                                 (D_(2025, 1, 31), D_(2025, 2, 3))), span_ or repr(err_))

# -- the whole span of a file of hours, with limits of dates that cut an hour of the amounts
PH = pt(1, *center(h, 0, 0))
rw = S.summarize(h, [PH], variables=["t2m", "tp"], summary=S.S_ALL, date_from="2025-02-01", date_to="2025-02-03")
check("the whole span, west of Greenwich: an amount whose last hour the limit of dates cuts lacks no time step, "
      "and the row counts 66 of 66",
      not rw["partial"] and (rw["rows"][0].steps, rw["rows"][0].expected) == (66, 66),
      (rw["partial"], rw["rows"][0].steps, rw["rows"][0].expected))
check("the whole span: its label names the clock its hours are on, and fits the Period column",
      rw["rows"][0].label == "2025-02-01 00:00 to 2025-02-03 17:00 UTC-6" and len(rw["rows"][0].label) <= 50
      and [f_[3] for f_ in S.table_plan(rw)[0] if f_[0] == "Period"] == [50]
      and "on the days' clock UTC-6" in S.period_definition(rw), rw["rows"][0].label)
re_ = S.summarize(h, [PH], variables=["t2m", "tp"], summary=S.S_ALL, date_from="2025-02-01", date_to="2025-02-03",
                  day_offset=10)
check("the whole span, east of Greenwich: the amounts have an hour more than the values of the moment, and "
      "N_Steps does not pass N_Expected (63 of 63)",
      not re_["partial"] and (re_["rows"][0].steps, re_["rows"][0].expected) == (63, 63)
      and re_["rows"][0].label.endswith(" UTC+10"), (re_["partial"], re_["rows"][0].steps, re_["rows"][0].expected))
rn_ = S.summarize(h, [PH], variables=["t2m", "tp"], summary=S.S_ALL)
check("the whole span without dates: 72 of 72 for both, and the values are as before",
      not rn_["partial"] and (rn_["rows"][0].steps, rn_["rows"][0].expected) == (72, 72)
      and near(rn_["values"]["tp"]["mean"][0, 0], read(hours_nc, "tp")[:, 0, 0].sum()),
      (rn_["rows"][0].steps, rn_["rows"][0].expected))
fd_ = {f_[0]: f_ for f_ in S.table_plan(S.summarize(h, [PH], variables=["t2m", "tp"], summary=S.S_DAY,
                                                    keep_incomplete=True))[0]}
check("N_Steps and N_Expected say that they are the most among the variables, and why the variables of a file of "
      "hours may differ", "the most among the variables" in fd_["N_Steps"][4]
      and "belong to the hour that ends at the time stamp" in fd_["N_Steps"][4]
      and "the most among the variables" in fd_["N_Expected"][4], fd_["N_Steps"][4])
check("each variable's own counts are whole numbers with definitions that say what a 0 is",
      fd_["t2m_n"][1] == "LONG" and fd_["tp_nexp"][1] == "LONG"
      and "0 where the variable has no time step in the period" in fd_["t2m_n"][4]
      and "N_Steps is the most among the variables" in fd_["t2m_n"][4]
      and "N_Expected is the most among the variables" in fd_["tp_nexp"][4], fd_["t2m_n"])
# The whole span of 1 to 3 February on the clock UTC+10: the file's hours there run from 10:00 on 1 February, which
# leaves 14 + 24 + 24 = 62 hours of the values of the moment; the amount stamped 00:00 on 4 February is the last
# hour of 3 February, so the amounts have 63.
fs_, ms_, _l = S.table_plan(re_)
rs_ = dict(zip([f_[0] for f_ in fs_][1:], ms_(0)[0]))
check("the whole span, east of Greenwich: the temperature's own count is 62 of 62 and the precipitation's 63 of 63, "
      "while N_Steps and N_Expected say 63",
      (rs_["t2m_n"], rs_["t2m_nexp"], rs_["tp_n"], rs_["tp_nexp"], rs_["N_Steps"], rs_["N_Expected"])
      == (62, 62, 63, 63, 63, 63), rs_)
# Each day on the file's own clock (UTC-6), incomplete days kept: 31 January has the hours from 18:00 (6 of the
# values of the moment, 7 of the amounts: the one stamped at midnight is the day's last hour), 3 February ends at
# 17:00 (18 of the values of the moment, 17 of the amounts).
fk_, mk_, _l = S.table_plan(S.summarize(h, [PH], variables=["t2m", "tp"], summary=S.S_DAY, keep_incomplete=True))
nk_ = [f_[0] for f_ in fk_][1:]
check("each day, incomplete days kept: the counts of the temperature are 6, 24, 24, 18 and those of the "
      "precipitation 7, 24, 24, 17, each of 24",
      [(r_[nk_.index("t2m_n")], r_[nk_.index("tp_n")], r_[nk_.index("t2m_nexp")], r_[nk_.index("tp_nexp")])
       for r_ in mk_(0)] == [(6, 7, 24, 24), (24, 24, 24, 24), (24, 24, 24, 24), (18, 17, 24, 24)],
      [(r_[nk_.index("t2m_n")], r_[nk_.index("tp_n")], r_[nk_.index("t2m_nexp")], r_[nk_.index("tp_nexp")])
       for r_ in mk_(0)])
ra2_ = S.summarize(d, [PH], variables=["t2m"], summary=S.S_MONTH, across_years=True)
fa_ = [f_[0] for f_ in S.table_plan(ra2_)[0]]
fw_ = [f_[0] for f_ in S.table_plan(S.summarize(d, [PH], variables=["t2m"], summary=S.S_MONTH), S.L_WIDE)[0]]
fx_ = [f_[0] for f_ in S.table_plan(ra2_, S.L_WIDE)[0]]
check("the average across the years has a count of years for each variable (t2m_yn) and no counts of time steps; "
      "the table format with a row for each feature has no count columns, across the years or not",
      "t2m_yn" in fa_ and not [n_ for n_ in fa_ + fw_ + fx_ if n_.endswith(("_n", "_nexp"))]
      and not [n_ for n_ in fw_ + fx_ if n_.endswith("_yn")], fa_ + fw_ + fx_)
# every variable the tool knows, with every statistic, in a dBASE table: names of ten letters at most
check("a dBASE table's count columns have names of ten letters at most",
      all(len(S.stat_field(c_, k_, True)) <= 10 for c_ in list(h.vars) + list(d.vars) for k_ in ("n", "nexp", "yn"))
      and len(set(S.stat_field(c_, "yn", True).lower() for c_ in d.vars)) == len(d.vars),
      [S.stat_field(c_, "nexp", True) for c_ in list(d.vars)])
check("a table with a row for each feature and period that needs more columns than its kind holds is refused "
      "before the work, with the way out",
      S.too_wide(300, True, S.L_LONG) is not None and "Write the table to a geodatabase" in S.too_wide(300, True, S.L_LONG)
      and S.too_wide(300, False, S.L_LONG) is None and S.too_wide(200, True, S.L_LONG) is None
      and "choose a row for each feature and period" in S.too_wide(300, True, S.L_WIDE)
      and S.columns_needed(3, {"t2m": ["mean", "min"], "wd10": ["mean", "csd"]}, S.L_LONG, True) == 2 + 1 + 5 + 4 + 4,
      S.too_wide(300, True, S.L_LONG))
# the count before the work is the count of the table as written, with the columns only some tables have
for label_, kw_, extra_ in (
        ("each hour, with the cells counted", dict(summary=S.S_EACH, statistics=[S.ST_COUNT, S.ST_MIN]), 2),
        ("each day", dict(summary=S.S_DAY, keep_incomplete=True), 0)):
    rq_ = S.summarize(h, [G1] if "statistics" in kw_ else [PH], variables=["t2m", "tp"], **kw_)
    extra_ += 1 if rq_.get("prelim_known") else 0
    check("the columns counted before the work are the columns of the table: " + label_,
          S.columns_needed(0, rq_["keys"], S.L_LONG, False, False, extra_) == len(S.table_plan(rq_)[0]),
          (S.columns_needed(0, rq_["keys"], S.L_LONG, False, False, extra_), [f_[0] for f_ in S.table_plan(rq_)[0]]))

# -- nothing to summarize: the true cause
raises("nothing to summarize: a season whose months the file does not hold is named as the cause",
       S.Era5SummaryError, lambda: S.summarize(h, [PH], summary=S.S_OWN, first_month="June", last_month="August"),
       "none of them lies in the months of the season, June to August")
raises("nothing to summarize: the steadiness alone, with each hour as a row, is named as the cause",
       S.Era5SummaryError, lambda: S.summarize(h, [PH], variables=["steady10"], summary=S.S_EACH),
       "an hour on its own has none")
raises("nothing to summarize: dates outside the file are the cause, as before", S.Era5SummaryError,
       lambda: S.summarize(h, [PH], date_from="2030-01-01"), "The file holds no time step in the span of dates")
raises("nothing to summarize: periods that lack time steps are the cause, as before", S.Era5SummaryError,
       lambda: S.summarize(d, [PH], summary=S.S_SEASON), "Keep periods")

# -- averages across the years say so in each column
PM = pt(1, *center(m, 0, 0))
ra_ = S.summarize(m, [PM], variables=["gust10", "t2m", "wd10"], summary=S.S_MONTH, across_years=True)
fa_ = {f_[0]: f_ for f_ in S.table_plan(ra_)[0]}
check("across the years: the alias and the definition of a variable's column say that the number is an average "
      "across the years", fa_["gust10"][2].startswith(m.vars["gust10"].name + ", highest, averaged across the years (")
      and "Across the years: the number is worked out for the period of each year" in fa_["gust10"][4]
      and "averaged across the years" in fa_["t2m"][2] and "Across the years:" in fa_["wd10"][4], fa_["gust10"][2:5])
check("across the years: the columns of the years' lowest, highest and spread say what they are, as before",
      "averaged across the years" not in fa_["gust10_yhi"][2] and fa_["gust10_yhi"][2].endswith(": highest year")
      and "Across the years:" not in fa_["gust10_ysd"][4], fa_["gust10_yhi"][2:5])
fw_ = S.table_plan(ra_, S.L_WIDE)[0]
check("across the years: so do the columns of the table with a row for each feature",
      all("averaged across the years" in f_[2] for f_ in fw_ if f_[0].startswith("gust10_") and not f_[0].endswith(
          ("_ylo", "_yhi", "_ysd"))), [f_[2] for f_ in fw_][:4])
rs_ = S.summarize(m, [PM], variables=["gust10"], summary=S.S_MONTH)
check("without the average across the years the alias and the definition are as before",
      [f_[2] for f_ in S.table_plan(rs_)[0] if f_[0] == "gust10"] == [S.alias(m.vars["gust10"])]
      and "averaged" not in S.alias(m.vars["gust10"])
      and not [f_ for f_ in S.table_plan(rs_)[0] if "Across the years" in str(f_[4])])

# -- the months of the day's highest and lowest temperature
rm_ = S.summarize(m, [PM], variables=["t2m", "t2m_max", "t2m_min"], summary=S.S_EACH)
want_ = ("The months are months of UTC. The exception: t2m_max and t2m_min are made of days of the clock UTC-6, so "
         "their months begin and end 6 hours after the months of UTC.")
check("a file of months made on the clock UTC-6: the table's definitions and the messages give the months of the "
      "day's highest and lowest temperature as the exception",
      S._clock_sentence(rm_) == want_ and any(want_.replace("The months are months", "The months are the file's own, "
                                                             "months") == l_ for l_ in S.how_words(rm_, "point")),
      S._clock_sentence(rm_))
rm_ = S.summarize(m, [PM], variables=["t2m", "tp"], summary=S.S_EACH)
check("... and without those two variables the sentence is as before", S._clock_sentence(rm_) ==
      "The months are months of UTC.", S._clock_sentence(rm_))

# -- each hour averaged across the years is an hour of UTC
rh_ = S.summarize(h, [PH], variables=["t2m", "tp"], summary=S.S_EACH, across_years=True)
hw_ = " ".join(S.how_words(rh_, "point"))
check("each hour averaged across the years: the sentences say hours of UTC, and nothing of a days' clock in use",
      "one hour of the year" in hw_ and "no days' clock is used" in hw_ and "midnight to midnight" not in hw_, hw_[:400])
m_ = Msgs()
S.run(pts, hours_nc, os.path.join(gdb, "each_across"), summary=S.S_EACH, across_years=True, variables=["t2m"],
      messages=m_)
check("... and the run names no days' clock", not [l_ for l_ in m_.info if l_.startswith("The days' clock")],
      [l_ for l_ in m_.info if "clock" in l_])
nx_, rx_ = table_rows(os.path.join(gdb, "each_across"))
check("... and its table carries the count of years as a whole number: 1 where the point has a value (the file is "
      "of one year) and 0 where it has none",
      [f_.type for f_ in arcpy.ListFields(os.path.join(gdb, "each_across")) if f_.name == "t2m_yn"] == ["Integer"]
      and all(r_[nx_.index("t2m_yn")] == (0 if r_[nx_.index("t2m")] is None else 1) for r_ in rx_)
      and any(r_[nx_.index("t2m_yn")] == 1 for r_ in rx_) and all(r_[nx_.index("N_Years")] == 1 for r_ in rx_),
      sorted(set((r_[nx_.index("t2m_yn")], r_[nx_.index("N_Years")]) for r_ in rx_)))
m_ = Msgs()
S.run(pts, hours_nc, os.path.join(gdb, "day_clock"), summary=S.S_DAY, variables=["t2m"], messages=m_)
check("... while a run by day names it, as before", [l_ for l_ in m_.info if l_.startswith("The days' clock: UTC-6")],
      m_.info)

# -- features with no coordinate system
no_cs = os.path.join(gdb, "no_cs")
arcpy.management.CreateFeatureclass(gdb, "no_cs", "POINT")
with arcpy.da.InsertCursor(no_cs, ["SHAPE@XY"]) as cur:
    cur.insertRow([center(d, 1, 2)])
m_ = Msgs()
S.run(no_cs, days_nc, os.path.join(gdb, "no_cs_out"), summary=S.S_ALL, variables=["t2m"], messages=m_)
check("features with no coordinate system whose numbers look like degrees: the run warns that they were taken as "
      "degrees on WGS 84", len([w_ for w_ in m_.warn if "have no coordinate system" in w_
                                and "taken as degrees on WGS 84" in w_]) == 1, m_.warn)
m_ = Msgs()
S.run(pts, days_nc, os.path.join(gdb, "has_cs_out"), summary=S.S_ALL, variables=["t2m"], messages=m_)
check("... and features with a coordinate system bring no such warning", not [w_ for w_ in m_.warn
                                                                             if "no coordinate system" in w_], m_.warn)

# -- the hint of bilinear interpolation is not for a point outside the file's cells
far_ = os.path.join(gdb, "far_pt")
arcpy.management.CreateFeatureclass(gdb, "far_pt", "POINT", spatial_reference=wgs)
with arcpy.da.InsertCursor(far_, ["SHAPE@XY"]) as cur:
    cur.insertRow([(-80.0, 30.0)])
m_ = Msgs()
S.run(far_, days_nc, os.path.join(gdb, "far_out"), summary=S.S_ALL, variables=["t2m"], messages=m_)
none_ = [w_ for w_ in m_.warn if "have no values at all" in w_]
check("a point outside the file's cells has no values, and the warning does not offer bilinear interpolation",
      len(none_) == 1 and "bilinear" not in none_[0], none_)

# -- the dialog's estimate plans the periods once for each kind of time, not once for each variable
calls_ = []
real_plan_ = S.plan_periods
S.plan_periods = lambda *a_, **k_: (calls_.append(1), real_plan_(*a_, **k_))[1]
try:
    est_ = S.estimate(h, None, summary=S.S_DAY, keep_incomplete=True)
finally:
    S.plan_periods = real_plan_
check("the dialog's estimate plans twice at most (the values of the moment, and the hours that end at the stamp), "
      "and its numbers are those of a plan for each variable",
      len(calls_) <= 2 and est_[0] == 4 and est_[1] == sum(
          len(p_.steps) * len(u_.inputs) for u_ in S.plan_units(h, S.codes_for(h, None, S.S_DAY)[0])
          for p_ in real_plan_(h.times(u_.ending, -6, S.S_DAY), S.HOURLY, S.S_DAY)), (len(calls_), est_))

# ==========================================================================================================
#  H. the tool in the toolbox: its dialog pass by pass, and a run through arcpy (from a COPY of the toolbox)
# ==========================================================================================================
copy_dir = os.path.join(work, "Toolboxes_copy")
shutil.copytree(TOOLBOXES, copy_dir, ignore=shutil.ignore_patterns("__pycache__"))
pyt_copy = os.path.join(copy_dir, "JennessEnterprisesTools.pyt")
loader = importlib.machinery.SourceFileLoader("jenness_pyt_copy_e5s", pyt_copy)
spec = importlib.util.spec_from_loader("jenness_pyt_copy_e5s", loader)
pyt = importlib.util.module_from_spec(spec)
loader.exec_module(pyt)
tool = pyt.SummarizeERA5Data()
real = tool.getParameterInfo()
check("the tool's parameters, in the order a script gives them",
      [p_.name for p_ in real] == ["in_features", "id_field", "era5_data", "variables", "date_from", "date_to",
                                   "summarize_by", "first_month", "last_month", "day_utc_offset", "across_years",
                                   "keep_incomplete", "layout", "point_method", "statistics", "out_table", "open_chart",
                                   "rows_written"], [p_.name for p_ in real])
check("the tool is in the toolbox's list, in the Ecological Analysis toolset, with its help page",
      pyt.SummarizeERA5Data in pyt.Toolbox().tools and tool.category == "Ecological Analysis Tools"
      and tool.label == S.TOOL and pyt._HELP_PAGES.get("SummarizeERA5Data") ==
      "ecological-analysis/summarize-era5-data-for-features.html")


class Filter(object):
    def __init__(self):
        self.list, self.type = [], ""


class Box(object):
    def __init__(self, name, value=None):
        self.name, self.value = name, value
        self.hasBeenValidated, self.altered, self.enabled = True, False, True
        self.derived, self.in_model = False, False
        self.filter = Filter()
        self.error = self.warning = None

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
        return self.derived

    def setErrorMessage(self, text):
        self.error, self.warning = text, None

    def setWarningMessage(self, text):
        self.error, self.warning = None, text

    def hasError(self):
        return self.error is not None


class Dialog(object):
    def __init__(self):
        self.tool = pyt.SummarizeERA5Data()
        self.boxes = [Box(p_.name, p_.value) for p_ in self.tool.getParameterInfo()]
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
        data = self.b["era5_data"]
        if data.valueAsText and not arcpy.Exists(data.valueAsText) and not (data.in_model or data.derived):
            data.error = "ERROR 000732"
        self.tool.updateMessages(self.boxes)
        return {b.name: b.error for b in self.boxes if b.error}, {b.name: b.warning for b in self.boxes if b.warning}


arcpy.env.workspace = gdb
dlg = Dialog().opened()
check("the dialog opens with every variable ERA5 Climate Data can write, and no clock",
      dlg.b["variables"].filter.list == S.catalog_labels() and not dlg.b["day_utc_offset"].enabled)
dlg.sets("in_features", pts)
check("choosing the features suggests a table named after them", os.path.basename(dlg.b["out_table"].valueAsText or "")
      == "pts_utm_ERA5", dlg.b["out_table"].valueAsText)
dlg.sets("era5_data", days_nc)
d_labels = S.outline(days_nc).labels()
check("choosing a file of days: its own variables, its first and last day, and no 'Each day'",
      dlg.b["variables"].filter.list == d_labels and dlg.b["variables"].value == d_labels
      and dlg.b["date_from"].value == datetime.datetime(2025, 1, 1) and dlg.b["date_to"].value == datetime.datetime(2025, 2, 28)
      and S.S_DAY not in dlg.b["summarize_by"].filter.list and not dlg.b["day_utc_offset"].enabled)
errs, warns = dlg.messages()
check("and the dialog has no complaint", errs == {} and warns == {}, (errs, warns))
dlg.sets("summarize_by", S.S_SEASON)
errs, warns = dlg.messages()
check("seasons of January and February: DJF lacks its December, and the dialog says nothing is whole",
      "summarize_by" in errs and "Keep periods" in errs["summarize_by"], errs)
dlg.sets("summarize_by", S.S_MONTH).sets("variables", [d_labels[0]])
dlg.sets("era5_data", hours_nc)
h_labels = S.outline(hours_nc).labels()
check("choosing a file of hours: 'Each day', the clock, and the variable the user checked kept by its code",
      S.S_DAY in dlg.b["summarize_by"].filter.list and dlg.b["day_utc_offset"].enabled
      and dlg.b["variables"].value == [h_labels[0]] and dlg.b["variables"].filter.list == h_labels)
dlg.sets("summarize_by", S.S_EACH)
check("each hour on its own needs no clock", not dlg.b["day_utc_offset"].enabled)
dlg.sets("summarize_by", S.S_DAY).sets("day_utc_offset", 20)
errs, warns = dlg.messages()
check("a clock beyond -12 to 14 is refused", "day_utc_offset" in errs, errs)
dlg.sets("day_utc_offset", None)
gone = os.path.join(work, "to_come.nc")
dlg.b["era5_data"].in_model = True
dlg.sets("era5_data", gone)
errs, warns = dlg.messages()
check("in a model, a file that an earlier step will write is a warning, and every variable is offered",
      "era5_data" in warns and "Nothing is at" in warns["era5_data"] and "era5_data" not in errs
      and dlg.b["variables"].filter.list == S.catalog_labels(), (errs, warns))


# -- the minor faults of the independent review (25 December 2026), in the dialog
check("in a model, a file still to be written: the days' clock is offered, and the warning says when it counts",
      dlg.b["day_utc_offset"].enabled and "counts only if the file turns out to hold hours" in warns.get("era5_data", ""),
      (dlg.b["day_utc_offset"].enabled, warns))
dl = Dialog().opened()
dl.sets("in_features", pts).sets("era5_data", hours_nc)
steady_ = [l_ for l_ in h_labels if S.code_of(l_) == "steady10"]
check("a file of hours with each hour as a row: the tool does not check the steadiness, which a run would leave out; "
      "the dates are those of the stamps",
      len(steady_) == 1 and steady_[0] not in dl.b["variables"].value and len(dl.b["variables"].value) == len(h_labels) - 1
      and (dl.b["date_from"].value, dl.b["date_to"].value) == (datetime.datetime(2025, 2, 1), datetime.datetime(2025, 2, 3)),
      (dl.b["variables"].value, dl.b["date_from"].value))
dl.sets("summarize_by", S.S_DAY)
check("by day: the steadiness is checked with the rest, and the dates become the file's days on the clock UTC-6",
      dl.b["variables"].value == h_labels
      and (dl.b["date_from"].value, dl.b["date_to"].value) == (datetime.datetime(2025, 1, 31), datetime.datetime(2025, 2, 3)),
      (dl.b["date_from"].value, dl.b["date_to"].value))
dl.sets("day_utc_offset", 10)
check("the clock UTC+10: the dates follow, to 1 and 4 February",
      (dl.b["date_from"].value, dl.b["date_to"].value) == (datetime.datetime(2025, 2, 1), datetime.datetime(2025, 2, 4)),
      (dl.b["date_from"].value, dl.b["date_to"].value))
dl.sets("summarize_by", S.S_ALL)
dl.sets("date_from", datetime.datetime(2025, 2, 4)).sets("date_to", datetime.datetime(2025, 2, 4))
errs, warns = dl.messages()
check("4 February, which the file holds on the clock UTC+10, is not refused", "date_from" not in errs, errs)
dl.sets("day_utc_offset", -6)
errs, warns = dl.messages()
check("dates the user gave stay when the clock changes; on UTC-6 the file ends on 3 February, and the dialog says "
      "so with the clock", dl.b["date_from"].value == datetime.datetime(2025, 2, 4)
      and "The file runs from 2025-01-31 to 2025-02-03 on the clock UTC-6" in errs.get("date_from", ""), errs)
dl = Dialog().opened()
dl.sets("in_features", pts).sets("era5_data", hours_nc).sets("variables", steady_)
errs, warns = dl.messages()
check("the steadiness alone with each hour as a row: the dialog gives the true cause",
      "an hour on its own has none" in errs.get("summarize_by", ""), errs)
dl = Dialog().opened()
dl.sets("in_features", pts).sets("era5_data", days_nc).sets("summarize_by", S.S_OWN)
dl.sets("first_month", "June").sets("last_month", "August")
errs, warns = dl.messages()
check("a season whose months the file does not hold: the dialog gives the true cause",
      "none of them lies in the months of the season, June to August" in errs.get("summarize_by", ""), errs)

arcpy.ImportToolbox(pyt_copy)
out = os.path.join(gdb, "by_arcpy")
got = arcpy.jenness.SummarizeERA5Data(in_features=pts, id_field="Name", era5_data=days_nc, variables=["t2m", "wd10"],
                                      summarize_by=S.S_MONTH, out_table=out)
names, rows = table_rows(out)
check("a run through arcpy, with variables named by their codes alone: the table and its count of rows",
      got.getOutput(0) == out and int(got.getOutput(1)) == 6
      and names[3:] == ["Start_Date", "End_Date", "Year", "N_Steps", "N_Expected", "t2m", "t2m_n", "t2m_nexp", "wd10",
                        "wd10_csd", "wd10_n", "wd10_nexp"], names)
check("a count of time steps for each variable (Jeff, 29 December 2026): whole numbers, the days of each month, with "
      "aliases and definitions of their own",
      [f_.type for f_ in arcpy.ListFields(out) if f_.name in ("t2m_n", "t2m_nexp")] == ["Integer", "Integer"]
      and sorted(set((r_[names.index("Period")], r_[names.index("t2m_n")], r_[names.index("t2m_nexp")],
                      r_[names.index("wd10_n")], r_[names.index("wd10_nexp")]) for r_ in rows))
      == [("2025-01", 31, 31, 31, 31), ("2025-02", 28, 28, 28, 28)]
      and [f_.aliasName for f_ in arcpy.ListFields(out) if f_.name == "t2m_n"][0].endswith(": time steps summarized"),
      sorted(set((r_[names.index("Period")], r_[names.index("t2m_n")], r_[names.index("t2m_nexp")]) for r_ in rows)))
check("its messages give the help page and the lines a script needs",
      "summarize-era5-data-for-features.html" in got.getMessages() and "arcpy.jenness.SummarizeERA5Data" in got.getMessages())
try:
    arcpy.jenness.SummarizeERA5Data(pts, None, plain, out_table=os.path.join(gdb, "never"))
    check("a file ERA5 Climate Data did not write fails the tool, without a traceback", False, "it ran")
except arcpy.ExecuteError as e:
    check("a file ERA5 Climate Data did not write fails the tool, without a traceback",
          "not written by the ERA5 Climate Data tool" in str(e) and "Traceback" not in str(e), str(e)[:300])

out = os.path.join(gdb, "by_arcpy_hours")
got = arcpy.jenness.SummarizeERA5Data(in_features=pts, id_field="Name", era5_data=hours_nc,
                                      variables="t2m;tp;wd10;steady10", summarize_by="Each day", day_utc_offset=0,
                                      point_method=S.PT_BILINEAR, out_table=out)
names, rows = table_rows(out)
check("the help's second example: codes in one text, days of UTC from a file of hours, the steadiness worked out",
      [n_ for n_ in names[8:] if not n_.endswith(("_n", "_nexp"))] == ["t2m", "tp", "wd10", "wd10_csd", "steady10"]
      and names[8:11] == ["t2m", "t2m_n", "t2m_nexp"] and names[-3:] == ["steady10", "steady10_n", "steady10_nexp"]
      and len(rows) == 9 and "The days' clock: UTC" in got.getMessages(), names)
# On the clock of UTC the file's 72 hours are three whole days of the values of the moment. An amount belongs to the
# hour that ENDS at its time stamp, so the file's first hour is the last of 31 January and 3 February has 23 of its
# 24: that day is left out for the amounts, and its row has the other variables only.
d3_ = [r_ for r_ in rows if r_[names.index("Period")] == "2025-02-03"]
d1_ = [r_ for r_ in rows if r_[names.index("Period")] == "2025-02-01"]
check("the counts tell the variables apart: on 3 February the temperature has 24 of 24 time steps, and the "
      "precipitation, whose day lacks an hour and was left out, 0 of 24 with no value",
      len(d3_) == 3 and all((r_[names.index("t2m_n")], r_[names.index("t2m_nexp")], r_[names.index("tp_n")],
                             r_[names.index("tp_nexp")], r_[names.index("tp")]) == (24, 24, 0, 24, None) for r_ in d3_)
      and all((r_[names.index("tp_n")], r_[names.index("tp_nexp")]) == (24, 24) and r_[names.index("tp")] is not None
              for r_ in d1_), [dict(zip(names, r_)) for r_ in d3_[:1]])

# Jeff, 19 December 2026: where the dialog hides the chart box (a row for each feature; the whole span of dates) a
# check left in it is disregarded and nothing is said; where it is shown, the charts are made as before.
for label_, extra_ in (("a row for each feature", dict(summarize_by=S.S_MONTH, layout=S.L_WIDE)),
                       ("the whole span of dates", dict(summarize_by=S.S_ALL))):
    out = os.path.join(gdb, "hidden_box_%d" % len(extra_))        # (no "chart" in the name: the messages name it)
    got = arcpy.jenness.SummarizeERA5Data(in_features=pts, id_field="Name", era5_data=days_nc, variables=["t2m"],
                                          out_table=out, open_chart=True, **extra_)
    check("the chart box left checked where it is hidden (%s): the table is written, no chart is made and nothing "
          "is said of charts" % label_, arcpy.Exists(out) and "chart" not in got.getMessages().lower()
          and not arcpy.charts.ListCharts(out), [l for l in got.getMessages().splitlines() if "chart" in l.lower()])
out = os.path.join(gdb, "shown_box")
got = arcpy.jenness.SummarizeERA5Data(in_features=pts, id_field="Name", era5_data=days_nc, variables=["t2m"],
                                      summarize_by=S.S_MONTH, out_table=out, open_chart=True)
check("the chart box shown and checked: the chart is made, as before",
      "1 chart(s) of the table were made" in got.getMessages() and len(arcpy.charts.ListCharts(out)) == 1,
      got.getMessages()[-500:])

# A statistic left checked in a box that the dialog hides brought a warning about a box the user cannot see (the
# independent review of Summarize PRISM Data, 25 December 2026; the same lines were here).
got_, why_ = tried(lambda: arcpy.jenness.SummarizeERA5Data(
    in_features=pts, era5_data=days_nc, variables=["t2m"], summarize_by=S.S_MONTH, statistics=[S.ST_MIN],
    out_table=os.path.join(gdb, "stats_points")))
check("a statistic given with points, where the dialog hides the box: disregarded, and nothing is said",
      why_ is None and "were left out" not in got_.getMessages(1), why_ or got_.getMessages(1))
got_, why_ = tried(lambda: arcpy.jenness.SummarizeERA5Data(
    in_features=polys, era5_data=days_nc, variables=["t2m"], summarize_by=S.S_MONTH, layout=S.L_WIDE,
    statistics=[S.ST_MIN], out_table=os.path.join(gdb, "stats_wide")))
check("the same in the table format with a row for each feature", why_ is None and "were left out" not in got_.getMessages(1),
      why_ or got_.getMessages(1))
out_ = os.path.join(gdb, "stats_shown")
got_, why_ = tried(lambda: arcpy.jenness.SummarizeERA5Data(
    in_features=polys, era5_data=days_nc, variables=["t2m"], summarize_by=S.S_MONTH, statistics=[S.ST_MIN], out_table=out_))
check("where the box is shown the statistic is made, as before",
      why_ is None and "t2m_min" in [f_.name for f_ in arcpy.ListFields(out_)], why_)

# the tool's help (sidecar) against the tool
side = ET.parse(os.path.join(TOOLBOXES, "JennessEnterprisesTools.SummarizeERA5Data.pyt.xml")).getroot()
ps_ = side.findall("tool/parameters/param")
check("the help file lists the tool's parameters in order, with their labels, kinds and directions",
      [(p_.get("name"), p_.get("displayname"), p_.get("type"), p_.get("direction")) for p_ in ps_]
      == [(p_.name, p_.displayName, p_.parameterType, p_.direction) for p_ in real],
      [(p_.get("name"), p_.get("displayname")) for p_ in ps_])
summary_text = ET.tostring(side.find("tool/summary"), encoding="unicode")
samples = "".join(c_.text or "" for c_ in side.findall("tool/scriptExamples/scriptExample/code"))
usage = side.find("tool/usage").text or ""
usage_all = ET.tostring(side.find("tool/usage"), encoding="unicode")
check("its summary links the help page and repeats the tool's description",
      "summarize-era5-data-for-features.html" in summary_text and tool.description in summary_text.replace("\n", " "))
check("every way to summarize is listed in the first example, as the dialog words it",
      all("'{}'".format(s_) in samples for s_ in S.SUMMARIES))
check("the help says how to draw the directions with Polar Plots, and defines the two-letter codes",
      "Polar Plots" in usage_all and "From attribute field" in usage_all and "Exclude negative values" in usage_all
      and all("{} {}".format(v_, k_) in usage_all for k_, v_ in S.CODE2.items() if k_ != "pev"))
check("and never says a hidden parameter is greyed out", "grey" not in ET.tostring(side, encoding="unicode").lower()
      and "gray" not in ET.tostring(side, encoding="unicode").lower())

for x in (h, d, m, hw, dw, L, C, pr):
    x.close()
print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
