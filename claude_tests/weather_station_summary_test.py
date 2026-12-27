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

"""Summarize Weather Station Data for Features (weather_station_summary.py).

Nothing touches NOAA. The stations and their weather are made up here, and written as the Weather Station Data
tool writes its station points and its tables (the tables' columns come from that tool's own code). One part
runs Weather Station Data itself against its stand-in for NOAA (weather_stand_in.py) and summarizes what it
wrote, so that the months this tool makes of a table of days can be held against that tool's own table of
months.

The numbers are checked against work done here by other means: distances against ArcGIS's geodesic distance,
estimates and the accuracy test against plain loops over the stations, months against
weather_stations.month_from_days, periods against sums written out by hand.

Run with Pro's Python:
  "C:\\Program Files\\ArcGIS\\Pro\\bin\\Python\\envs\\arcgispro-py3\\python.exe" weather_station_summary_test.py
"""
import datetime
import math
import os
import shutil
import sys
import tempfile
import types

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLBOXES = os.path.join(HERE, "..", "WildlifeTools", "Toolboxes")
sys.path.insert(0, TOOLBOXES)
sys.path.insert(0, HERE)
from stand_in_service import StandIn, no_internet  # noqa: E402

guard = no_internet()
import arcpy  # noqa: E402
import mahalanobis as MH  # noqa: E402
import weather_station_summary as X  # noqa: E402
import weather_stations as W  # noqa: E402
import weather_stand_in  # noqa: E402
from weather_stand_in import FakeNoaa  # noqa: E402

D = datetime.date
passed = failed = 0


def check(name, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
    else:
        failed += 1
        print("FAIL  %s  %s" % (name, str(detail)[:500]))


def raises(name, kind, fn, has=None):
    try:
        fn()
        check(name, False, "nothing was raised")
    except kind as e:
        check(name, has is None or has in str(e), "raised, but said: %s" % e)
    except Exception as e:                                       # noqa: BLE001
        check(name, False, "raised %s: %s" % (type(e).__name__, e))


def near(a, b, tol=1e-6):
    if a is None or b is None:
        return a is None and b is None
    return abs(float(a) - float(b)) <= tol


class Messages(object):
    def __init__(self):
        self.lines = []

    def addMessage(self, t):
        self.lines.append(("i", t))

    def addWarningMessage(self, t):
        self.lines.append(("w", t))

    def text(self, kind=None):
        return "\n".join(t for k, t in self.lines if kind is None or k == kind)


work = tempfile.mkdtemp(prefix="wss_test_")

# ---- the settings file and the default folder of Weather Station Data stay out of the user's own -----------
# Section 10 runs that tool with a downloads folder, and a run REMEMBERS the folder it is given. Until 24
# December 2026 this suite left the user's own setting pointing at its temporary folder after every run.
REAL_SETTINGS = W.settings_path()
REAL_BEFORE = (os.path.isfile(REAL_SETTINGS), os.path.getmtime(REAL_SETTINGS) if os.path.isfile(REAL_SETTINGS) else None)
W.settings_path = lambda: os.path.join(work, "appdata", "weather_station_settings.json")
W.default_folder = lambda: os.path.join(work, "home", "Weather_Station_downloads")
arcpy.env.overwriteOutput = True
arcpy.env.scratchWorkspace = work
gdb = arcpy.management.CreateFileGDB(work, "t.gdb").getOutput(0)
WGS = arcpy.SpatialReference(4326)

# ===========================================================================================================
#  1. small pieces
# ===========================================================================================================
check("number: Null, an empty cell, text and -999 are no value",
      [X.number(v) for v in (None, "", "  ", "x", -999, -999.0, "-999", float("nan"), True)] == [None] * 9
      and X.number("1.5") == 1.5 and X.number(0) == 0.0 and X.number(-99.9) == -99.9)
check("as_day: dates, date-times and text",
      [X.as_day(v) for v in (D(2020, 2, 29), datetime.datetime(2020, 2, 29, 13), "2020-02-29", "2020-02-29 00:00:00",
                             "2/29/2020", None, "", "soon")]
      == [D(2020, 2, 29)] * 5 + [None] * 3)
check("canonical: a column of Weather Station Data, whatever the case of its name",
      [X.canonical(n) for n in ("TMAX", "tmax", "TMAX_MIS", "prcp_acc", "EMXT", "emsd", "WT16", "SN32", "TAVG",
                                "Shape_Length", "Elev_m", "Days")]
      == ["TMAX", "TMAX", "TMAX_Mis", "PRCP_Acc", "EMXT", "EMSD", "WT16", "SN32", "TAVG", None, None, None])
check("kind of a table: days, months, hours refused, another table refused",
      X.kind_of_fields(["Station_ID", "Day", "TMAX"])[0] == X.DAILY
      and X.kind_of_fields(["STATION_ID", "YEAR", "MONTH", "TMAX"])[0] == X.MONTHLY
      and X.kind_of_fields(["Station_ID", "Time_UTC", "Hour_UTC", "TEMP"]) == (None, X.HOURLY_REFUSED)
      and X.kind_of_fields(["OBJECTID", "Name"])[0] is None and "Station_ID" in X.kind_of_fields(["OBJECTID"])[1])

# --- distances against ArcGIS
rng = np.random.default_rng(11)
worst = 0.0
for _ in range(300):
    a = (rng.uniform(-180, 180), rng.uniform(-85, 85))
    b = (a[0] + rng.uniform(-4, 4), max(-89.5, min(89.5, a[1] + rng.uniform(-4, 4))))
    d = arcpy.PointGeometry(arcpy.Point(*a), WGS).angleAndDistanceTo(arcpy.PointGeometry(arcpy.Point(*b), WGS),
                                                                    "GEODESIC")[1] / 1000.0
    worst = max(worst, abs(d - float(X.geodesic_km(a[1], a[0], b[1], b[0]))))
check("distance: the ellipsoid's, as ArcGIS measures it (300 pairs, to a millimeter)", worst < 1e-6, worst)
check("distance: the same place is 0; across the date line; pole to pole falls back without failing",
      float(X.geodesic_km(10, 20, 10, 20)) == 0.0
      and near(float(X.geodesic_km(0, 179.5, 0, -179.5)), 111.319, 0.01)
      and 19900 < float(X.geodesic_km(-90, 0, 90, 0)) < 20100 and np.isfinite(X.geodesic_km(0, 0, 0, 180)))
check("distance: the sphere's first look is within 0.6% of the ellipsoid's",
      all(abs(float(X.sphere_km(la, 10, la + 0.3, 10.4)) / float(X.geodesic_km(la, 10, la + 0.3, 10.4)) - 1) < 0.006
          for la in (-80, -45, 0, 30, 60, 85)))


# ===========================================================================================================
#  2. a made-up network
# ===========================================================================================================
def arc_km(lon1, lat1, lon2, lat2):
    return arcpy.PointGeometry(arcpy.Point(lon1, lat1), WGS).angleAndDistanceTo(
        arcpy.PointGeometry(arcpy.Point(lon2, lat2), WGS), "GEODESIC")[1] / 1000.0


N_ST = 14
SIDS = ["ZZ0000%05d" % (i + 1) for i in range(N_ST)]
rng = np.random.default_rng(5)
LON = (-111.6 + rng.uniform(-0.35, 0.35, N_ST)).round(4)
LAT = (35.2 + rng.uniform(-0.28, 0.28, N_ST)).round(4)
ELEV = rng.uniform(1500, 2900, N_ST).round(1)
LON[12], LAT[12] = -109.0, 36.5                    # far from every other station
ELEV_GIVEN = list(ELEV)
ELEV_GIVEN[11] = None                              # NOAA gives no elevation
FIRST, LAST = D(2018, 1, 1), D(2020, 12, 31)
DAYS = [FIRST + datetime.timedelta(days=i) for i in range((LAST - FIRST).days + 1)]
CODES = ["TMAX", "TMIN", "PRCP", "SNOW", "SNWD", "AWND", "AWDR", "WSFG", "WDFG", "ASTP", "WT16", "FMTM"]
DAY_ROWS = {}                                      # {(station, day): (values, failed codes, built)}
for j, sid in enumerate(SIDS):
    for t, day in enumerate(DAYS):
        if j == 3 and day < D(2018, 9, 12):
            continue                               # a station that starts late
        if j == 4 and D(2019, 3, 5) <= day <= D(2019, 3, 10):
            continue                               # six days in a row: no March 2019
        if rng.random() < 0.012:
            continue
        season = -10.0 * math.cos(2 * math.pi * (day.timetuple().tm_yday - 15) / 365.25)
        z = ELEV[j]
        v = {"TMAX": round(22 + season - 7.2 * (z - 2000) / 1000 + rng.normal(0, 1.5), 1),
             "TMIN": round(6 + season - 3.1 * (z - 2000) / 1000 + rng.normal(0, 1.5), 1),
             "PRCP": round(max(0.0, rng.normal(-3, 5)), 1), "SNOW": 0.0, "SNWD": float(rng.integers(0, 3)) * 10.0,
             "AWND": round(abs(rng.normal(4, 1.5)), 1), "AWDR": float(rng.integers(0, 360)),
             "WSFG": round(8 + abs(rng.normal(4, 3)), 1), "WDFG": float(rng.integers(0, 36) * 10),
             "ASTP": round(1013 - z / 8.5 + rng.normal(0, 2), 1), "FMTM": float(rng.integers(0, 24) * 100)}
        if v["PRCP"] > 6:
            v["WT16"] = 1.0
        if j == 5:
            v = {"PRCP": v["PRCP"]}                # a rain gauge
        if j == 6 and rng.random() < 0.3:
            del v["TMAX"]                          # many days without a highest temperature
        flagged = set()
        if j == 7 and t % 97 == 0:
            flagged.add("TMIN")                    # failed NOAA's checks, kept by the run
        DAY_ROWS[(sid, day)] = (v, flagged, j == 8)

# the days as the Weather Station Data tool holds them, and its months of them
SERIES = {}
for (sid, day), (v, flagged, built) in DAY_ROWS.items():
    r = W.DayRow(sid, sid, day, W.SOURCE_HOURS if built else W.SOURCE_DAILY)
    r.values.update(v)
    r.failed = set(flagged)
    SERIES.setdefault(sid, {})[day] = r
MONTHS = [D(y, m, 1) for y in (2018, 2019, 2020) for m in range(1, 13)]
TRUE_MONTH = {}
for sid in SIDS:
    have = sorted(set(c for r in SERIES[sid].values() for c in r.values))
    for m in MONTHS:
        if any(d.year == m.year and d.month == m.month for d in SERIES[sid]):
            TRUE_MONTH[(sid, m)] = W.month_from_days(sid, SERIES[sid], m.year, m.month, have)


def as_rows(daily=True):
    if daily:
        out = []
        for (sid, day), (v, failed, built) in DAY_ROWS.items():
            out.append((sid, day, {k: x for k, x in v.items() if k not in failed}, built))
        return out
    out = []
    for (sid, m), row in TRUE_MONTH.items():
        vals = dict(row.values)
        vals.update({k + "_Mis": x for k, x in row.missing.items()})
        vals.update({k + "_Acc": x for k, x in row.accumulated.items()})
        out.append((sid, m, vals, False))
    return out


ST = X.Stations(SIDS, LON, LAT, ELEV_GIVEN, ["Station %d" % (i + 1) for i in range(N_ST)])
RAW = X.raw_from_rows(X.DAILY, SIDS, as_rows())
RAW_M = X.raw_from_rows(X.MONTHLY, SIDS, as_rows(False))
check("raw: every day from the first to the last, every station a column, NaN where there is no value",
      RAW.dates == DAYS and RAW.values["TMAX"].shape == (len(DAYS), N_ST) and RAW.rows == len(DAY_ROWS)
      and np.isnan(RAW.values["TMAX"][:, 5]).all() and np.isnan(RAW.values["TMAX"][0, 3])
      and near(RAW.values["PRCP"][10, 0], DAY_ROWS.get((SIDS[0], DAYS[10]), ({"PRCP": np.nan},))[0]["PRCP"])
      or (SIDS[0], DAYS[10]) not in DAY_ROWS)
check("raw: the days built from hourly reports are marked", RAW.built[:, 8].sum() == sum(
    1 for (s, _d) in DAY_ROWS if s == SIDS[8]) and RAW.built.sum() == RAW.built[:, 8].sum())
r_ = X.raw_from_rows(X.DAILY, ["A", "B"], [("A", D(2020, 1, 1), {"TMAX": -999, "TMIN": None, "PRCP": "", "SNOW": 1}, False),
                                           ("C", D(2020, 1, 2), {"TMAX": 5}, False),
                                           ("B", "2020-01-05", {"TMAX": "7.5"}, False),
                                           ("B", D(2021, 1, 5), {"TMAX": 9}, False),
                                           ("B", D(2020, 1, 5), {"TMAX": 8.5}, False)],
                     date_to=D(2020, 12, 31))
check("raw: -999, Null and an empty cell are no value; other stations and other dates are counted and left out; "
      "of two rows of a station and day the later counts",
      list(r_.values) == ["SNOW", "TMAX"] and r_.other == 1 and r_.outside == 1 and len(r_.dates) == 5
      and r_.values["TMAX"][4, 1] == 8.5 and np.isnan(r_.values["TMAX"][0, 0]) and r_.rows == 3,
      (list(r_.values), r_.other, r_.outside, r_.rows))
raises("raw: a first day after the last day", X.StationSummaryError,
       lambda: X.raw_from_rows(X.DAILY, ["A"], [], D(2021, 1, 1), D(2020, 1, 1)), "later than the last day")
raises("raw: a date that is not one of the record", X.StationSummaryError,
       lambda: X.raw_from_rows(X.DAILY, ["A"], [("A", D(1200, 1, 1), {"TMAX": 1}, False),
                                               ("A", D(2020, 1, 1), {"TMAX": 1}, False)]), "more than 400 years")

# ===========================================================================================================
#  3. months of the days: the Weather Station Data tool's own
# ===========================================================================================================
MON = X.months_of_days(RAW)
bad = []
n_cmp = 0
for j, sid in enumerate(SIDS):
    for i, m in enumerate(MON.dates):
        truth = TRUE_MONTH.get((sid, m))
        for code in MON.codes:
            mine = MON.values[code][i, j]
            if code.endswith("_Mis"):
                want = truth.missing.get(code[:-4]) if truth else None
            elif code.endswith("_Acc"):
                want = truth.accumulated.get(code[:-4]) if truth else None
            else:
                want = truth.values.get(code) if truth else None
            n_cmp += 1
            if not near(None if mine != mine else mine, want, 1e-9):
                bad.append((sid, m, code, mine, want))
check("months: every value of every month is that of weather_stations.month_from_days (%d compared)" % n_cmp,
      MON.dates == MONTHS and not bad and n_cmp > 5000, bad[:5])
check("months: a station with six days in a row missing has no March 2019, and its days missing are counted",
      np.isnan(MON.values["TMAX"][14, 4]) and MON.values["TMAX_Mis"][14, 4] >= 6
      and np.isfinite(MON.values["TMAX"][13, 4]))
check("months: a value that failed NOAA's checks is a day missing",
      MON.values["TMIN_Mis"][0, 7] >= 1 and TRUE_MONTH[(SIDS[7], MONTHS[0])].missing["TMIN"]
      == MON.values["TMIN_Mis"][0, 7])
# a day of wind built from hours with no gust is not a day missing
quiet_rows = [("Q", D(2020, 6, d), {"AWND": 3.0, "WSFG": 9.0 if d % 2 else None}, True) for d in range(1, 31)]
loud_rows = [("Q", D(2020, 6, d), {"AWND": 3.0, "WSFG": 9.0 if d % 2 else None}, False) for d in range(1, 31)]
mq = X.months_of_days(X.raw_from_rows(X.DAILY, ["Q"], quiet_rows))
ml = X.months_of_days(X.raw_from_rows(X.DAILY, ["Q"], loud_rows))
check("months: a day built from hours with wind and no gust is not missing a gust; a GHCN-Daily day is",
      mq.values["WSFG"][0, 0] == 9.0 and mq.values["WSFG_Mis"][0, 0] == 0 and "WSFG" not in ml.values
      and ml.values["WSFG_Mis"][0, 0] == 15, (list(mq.values), list(ml.values)))
# a day whose 24-hour precipitation total lies mostly in the day before: the first day built from hourly reports
# after a daily record (tracker entry 52, 27 December 2026: Weather Station Data's own months left it out, this
# tool's months of the same table of days counted it)
def _seam_rows(with_how=True):
    out_ = []
    for d in range(1, 31):
        how_ = ("24-hour total, 19 h also in the day before" if d == 10 else
                "24-hour total, 12 h also in the day before" if d == 20 else "24 hourly totals" if d > 10 else "")
        row_ = ("Q", D(2020, 6, d), {"PRCP": 2.0, "TMAX": 20.0}, d >= 10)
        out_.append(row_ + (how_,) if with_how else row_)
    return out_
rs_ = X.raw_from_rows(X.DAILY, ["Q"], _seam_rows())
rp_ = X.raw_from_rows(X.DAILY, ["Q"], _seam_rows(False))
ms_, mp_ = X.months_of_days(rs_), X.months_of_days(rp_)
check("seam: the words of Prcp_How are read as the rule was made: more than 12 shared hours, and only those",
      W.seam_left_out("24-hour total, 19 h also in the day before") and W.seam_left_out("x, 13 h also in the day before")
      and not W.seam_left_out("24-hour total, 12 h also in the day before") and not W.seam_left_out("24 hourly totals")
      and not W.seam_left_out("5 hourly totals after the daily record") and not W.seam_left_out(None)
      and not W.seam_left_out(""))
check("seam: a day whose 24-hour total has 19 hours in the day before is left out of the month's total, as in "
      "Weather Station Data's own months; one of exactly 12 hours is counted; the day is not a day missing",
      rs_.prcp_skip is not None and int(rs_.prcp_skip.sum()) == 1 and bool(rs_.prcp_skip[9, 0])
      and abs(ms_.values["PRCP"][0, 0] - 58.0) < 1e-9 and ms_.values["PRCP_Mis"][0, 0] == 0
      and abs(ms_.values["TMAX"][0, 0] - 20.0) < 1e-9,
      (None if rs_.prcp_skip is None else int(rs_.prcp_skip.sum()), ms_.values["PRCP"][0, 0]))
check("seam: ... and a table of days without the Prcp_How column is summed as it stands",
      rp_.prcp_skip is None and abs(mp_.values["PRCP"][0, 0] - 60.0) < 1e-9, mp_.values["PRCP"][0, 0])
_dc = X.parse_day_counts([["PRCP", "at or above", 1, "Wet"]], {"PRCP", "TMAX"})[0]
_dc.prepare(rs_, ms_.dates)
_dp = X.parse_day_counts([["PRCP", "at or above", 1, "Wet"]], {"PRCP", "TMAX"})[0]
_dp.prepare(rp_, mp_.dates)
check("seam: a count of days with precipitation does not count that day either (29 of 30; 30 without the column)",
      _dc.counts()[0, 0] == 29.0 and _dp.counts()[0, 0] == 30.0 and rs_.values["PRCP"][9, 0] == 2.0,
      (_dc.counts()[0, 0], _dp.counts()[0, 0]))
_w = X.seam_words(rs_)
check("seam: the run's words name the days, the stations and the rule; none for a table without such a day",
      _w is not None and _w.startswith("1 day at 1 station holds a 24-hour precipitation total of which more than "
                                       "12 hours are also in the day before")
      and "Its precipitation is left out of the totals and of the counts of days" in _w
      and X.seam_words(rp_) is None and X.seam_words(RAW) is None, _w)
_st1 = X.Stations(["Q"], np.array([-111.6]), np.array([35.2]))
_said = []
_res = X.summarize(rs_, _st1, summary=X.S_MONTH, say=_said.append)
_said_each = []
_res_each = X.summarize(rs_, _st1, summary=X.S_EACH, say=_said_each.append)
check("seam: a run that makes months says it once; a run of each day keeps the table's own values and says nothing",
      len([t_ for t_ in _said if "24-hour precipitation total" in t_]) == 1
      and not [t_ for t_ in _said_each if "24-hour precipitation total" in t_],
      ([t_[:60] for t_ in _said], [t_[:60] for t_ in _said_each]))

# ===========================================================================================================
#  4. periods of the months
# ===========================================================================================================
two = X.raw_from_rows(X.MONTHLY, ["A", "B"], [
    ("A", D(2020, 1, 1), {"TMAX": 10.0, "PRCP": 31.0, "EMXT": 15.0, "EMNT": -8.0, "AWDR": 350.0, "WSFG": 12.0, "WDFG": 90.0}, False),
    ("A", D(2020, 2, 1), {"TMAX": 20.0, "PRCP": 28.0, "EMXT": 25.0, "EMNT": -3.0, "AWDR": 10.0, "WSFG": 20.0, "WDFG": 180.0}, False),
    ("B", D(2020, 1, 1), {"TMAX": 4.0, "PRCP": 5.0}, False),
    ("B", D(2020, 3, 1), {"TMAX": 6.0, "PRCP": 7.0}, False)])
pl = X.plan_periods(two.dates, X.MONTHLY, X.S_OWN, "January", "February")
v, lack = X.combine(two.values["TMAX"], pl, "mean")
check("periods: a mean weights each month by its days (January 10 and February 20 of 2020, 31 and 29 days, make "
      "14.83, not 15), and a station that lacks a month has none",
      len(pl) == 1 and near(v[0, 0], (10.0 * 31 + 20.0 * 29) / 60.0, 1e-12) and np.isnan(v[0, 1])
      and list(lack[0]) == [0, 1] and list(pl.weights) == [31.0, 29.0, 31.0], (v, lack, pl.weights))
check("periods: total, highest, lowest", X.combine(two.values["PRCP"], pl, "sum")[0][0, 0] == 59.0
      and X.combine(two.values["EMXT"], pl, "highest")[0][0, 0] == 25.0
      and X.combine(two.values["EMNT"], pl, "lowest")[0][0, 0] == -8.0)
dir_hand = math.degrees(math.atan2(31 * math.sin(math.radians(350.0)) + 29 * math.sin(math.radians(10.0)),
                                   31 * math.cos(math.radians(350.0)) + 29 * math.cos(math.radians(10.0)))) % 360.0
check("periods: a mean direction is that of the mean unit vector, each month weighted by its days (350 for 31 "
      "days and 10 for 29 make 359.7, not 180 and not 0)",
      near(X.combine(two.values["AWDR"], pl, "vector")[0][0, 0], dir_hand, 1e-9) and 359.6 < dir_hand < 359.7,
      (X.combine(two.values["AWDR"], pl, "vector")[0][0, 0], dir_hand))
check("periods: the direction of a fastest wind is that of the month with the highest speed",
      X.combine(two.values["WDFG"], pl, "dirof", speed=two.values["WSFG"])[0][0, 0] == 180.0)
vk, lk = X.combine(two.values["TMAX"], pl, "mean", keep_incomplete=True)
check("periods kept though incomplete: made of the months there are, with the months lacking counted",
      vk[0, 1] == 4.0 and lk[0, 1] == 1 and near(vk[0, 0], 890.0 / 60.0, 1e-12))
plm = X.plan_periods(MON.dates, X.MONTHLY, X.S_YEAR)
for kind in ("sum", "mean", "highest", "lowest", "vector"):
    pass
a_, la_ = X.combine(MON.values["PRCP"], plm, "sum", True)
b_, lb_ = plm.sums(MON.values["PRCP"], True)
check("periods: the sums made in one multiplication are those made period by period",
      np.allclose(a_, b_, equal_nan=True) and np.array_equal(la_, lb_))
a_, _l = X.combine(MON.values["PRCP"], plm, "sum", False)
b_, _l = plm.sums(MON.values["PRCP"], False)
check("periods: and so when every month is asked for", np.allclose(a_, b_, equal_nan=True) and np.isnan(a_[0, 3])
      and np.isfinite(a_[1, 3]))
DIM = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
t_hand = sum(TRUE_MONTH[(SIDS[0], D(2019, m, 1))].values["TMAX"] * DIM[m - 1] for m in range(1, 13)) / 365.0
t_plain = sum(TRUE_MONTH[(SIDS[0], D(2019, m, 1))].values["TMAX"] for m in range(1, 13)) / 12.0
t_got = X.combine(MON.values["TMAX"], plm, "mean")[0][1, 0]
check("periods: a year's mean temperature is its months' means weighted by their days, by hand (and that is not "
      "the plain mean of the twelve)", near(t_got, t_hand, 1e-9) and abs(t_hand - t_plain) > 1e-6,
      (t_got, t_hand, t_plain))
ply_s = X.plan_periods(MON.dates, X.MONTHLY, X.S_SEASON)
check("periods: the weights are the months' own days, leap year and all, and a plan cut down keeps them",
      list(plm.weights[:3]) == [31.0, 28.0, 31.0] and plm.weights[25] == 29.0 and len(plm.weights) == 36
      and np.array_equal(ply_s.only(lambda p_: p_.year == 2019).weights, plm.weights)
      and np.array_equal(X.plan_periods(RAW.dates, X.DAILY, X.S_EACH).weights, np.ones(len(RAW.dates))))
hand = sum(TRUE_MONTH[(SIDS[0], D(2019, m, 1))].values["PRCP"] for m in range(1, 13))
check("periods: a year's precipitation is the sum of its twelve months, by hand", near(a_[1, 0], hand, 1e-6),
      (a_[1, 0], hand))
ident = X.plan_periods(MON.dates, X.MONTHLY, X.S_MONTH)
check("periods: each month is the month itself", ident.identity and np.array_equal(
    X.combine(MON.values["TMAX"], ident, "mean")[0], MON.values["TMAX"], equal_nan=True))
sp = X.sum_present(MON.values["TMAX_Mis"], plm)
check("periods: days missing add up over the months there are",
      near(sp[1, 0], sum(TRUE_MONTH[(SIDS[0], D(2019, m, 1))].missing["TMAX"] for m in range(1, 13))))
yrs = np.array([[1.0, 350.0], [2.0, 10.0], [6.0, np.nan], [np.nan, np.nan]])
pl4 = X.plan_periods([D(2017 + i, 7, 1) for i in range(4)], X.MONTHLY, X.S_OWN, "July", "July")
g, mem, got = X.across_the_years(yrs, pl4, "mean")
check("across the years: mean, lowest and highest year, sample standard deviation, years counted",
      len(g) == 1 and near(got["mean"][0, 0], 3.0) and got["ylo"][0, 0] == 1 and got["yhi"][0, 0] == 6
      and near(got["ysd"][0, 0], math.sqrt(((1 - 3) ** 2 + (2 - 3) ** 2 + (6 - 3) ** 2) / 2.0)) and got["yn"][0, 0] == 3)
got = X.across_the_years(yrs, pl4, "vector")[2]
check("across the years: a direction is the mean of its years' unit vectors",
      near(got["mean"][0, 1] % 360.0, 0.0, 1e-9) or near(got["mean"][0, 1], 360.0, 1e-9))

# ===========================================================================================================
#  5. counts of days
# ===========================================================================================================
jan = [("H", D(2021, 1, d), {"TMAX": float(d), "PRCP": 0.0 if d % 3 else 2.0}, False) for d in range(1, 32)
       if d not in (4, 5, 6)]
feb = [("H", D(2021, 2, d), {"TMAX": 30.0, "PRCP": 1.0}, False) for d in range(1, 29) if d not in (10, 11, 12, 13)]
mar = [("H", D(2021, 3, d), {"TMAX": 30.0, "PRCP": 1.0}, False) for d in range(1, 32) if d not in (2, 9, 16, 20, 25, 30)]
rh = X.raw_from_rows(X.DAILY, ["H"], jan + feb + mar)
mh = X.months_of_days(rh)
dcs = X.parse_day_counts([["TMAX", "at or above", 20, "Hot"], ["PRCP", "at or above", 1, ""],
                          ["TMAX", "at or below", 3.0, None]], set(rh.codes))
for dc in dcs:
    dc.prepare(rh, mh.dates)
c0, c1, c2 = [dc.counts()[:, 0] for dc in dcs]
check("count of days: by hand; three days in a row missing is allowed for a temperature, four are not, six "
      "days of a month are not; the days missing are counted",
      c0[0] == 12 and np.isnan(c0[1]) and np.isnan(c0[2]) and list(dcs[0].missing[:, 0]) == [3, 4, 6]
      and c2[0] == 3, (c0, dcs[0].missing[:, 0], c2))
check("count of days: a total needs all but five days, in a row or not",
      c1[0] == sum(1 for d in range(1, 32) if d not in (4, 5, 6) and d % 3 == 0) and c1[1] == 24 and np.isnan(c1[2]),
      c1)
check("count of days: each station's days moved before they are counted",
      dcs[0].counts(shift=np.array([5.0]))[0, 0] == 17 and dcs[0].counts(np.array([0]), np.array([-5.0]))[0, 0] == 7)
check("count of days: names (Days_n unless given) and the stems of their companions",
      [(d.name, d.stem) for d in dcs] == [("Hot", "D1"), ("Days_2", "D2"), ("Days_3", "D3")])
txt = X.parse_day_counts("'TMAX: Highest temperature of the day (degrees C)' 'at or above' 32.2 Hot90; "
                         "PRCP 'at or below' 0", {"TMAX", "PRCP"})
check("count of days: as the dialog's table hands it over", [(d.element, d.condition, d.value, d.name) for d in txt]
      == [("TMAX", X.C_ABOVE, 32.2, "Hot90"), ("PRCP", X.C_BELOW, 0.0, "Days_2")])
for spec, has in (([["XXXX", "at or above", 1]], "no element XXXX"), ([["TMAX", "over", 1]], "at or above"),
                  ([["TMAX", "at or above", "hot"]], "not a number"), ([["AWDR", "at or above", 1]], "not a quantity"),
                  ([["TMAX", "at or above", 1, "a b"]], "cannot be a column"),
                  ([["TMAX", "at or above", 1, "TMIN"]], "already the name"),
                  ([["TMAX", "at or above", 1, "Same"], ["TMAX", "at or above", 2, "same"]], "already the name")):
    raises("count of days refused: %s" % has, X.StationSummaryError,
           lambda spec=spec: X.parse_day_counts(spec, {"TMAX", "PRCP", "AWDR", "TMIN"}), has)
# a count's name is the user's (Jeff, 24 December 2026): 64 letters at most here; what the table asked for can
# hold is asked of the table (count_names_problem, tested with the tables below)
check("count of days: a name may have 64 characters",
      [d.name for d in X.parse_day_counts([["TMAX", "at or above", 32.2, "Days_TMAX_GTE_32_2"],
                                           ["TMIN", "at or below", 0, "A" * 64]], {"TMAX", "TMIN"})]
      == ["Days_TMAX_GTE_32_2", "A" * 64])
raises("count of days refused: a name of 65 characters", X.StationSummaryError,
       lambda: X.parse_day_counts([["TMAX", "at or above", 1, "A" * 65]], {"TMAX"}), "64 characters at most (10 in a dBASE")
# THE REVIEW OF 24 DECEMBER 2026. A count cannot have the name of one of the table's own columns (a count named
# Year became Year_1 without a word), nor of a column that goes with an element or a count; and a count with no
# value is refused, not taken at 0.
for spec, has in (([["TMAX", "at or above", 1, "Year"]], "one of the table's own columns"),
                  ([["TMAX", "at or above", 1, "station_id"]], "one of the table's own columns"),
                  ([["TMAX", "at or above", 1, "N_Years"]], "one of the table's own columns"),
                  ([["TMAX", "at or above", 1, "TMAX_N"]], "a column that goes with TMAX"),
                  ([["TMAX", "at or above", 1, "prcp_momis"]], "a column that goes with prcp"),
                  ([["TMAX", "at or above", 1, "D1_Mis"]], "a column that goes with D1"),
                  ([["TMAX", "at or above", None, "x"]], "give the value"),
                  ([["TMAX", "at or above", "#", "x"]], "give the value"),
                  ("TMIN 'at or below' # x", "give the value that a day's TMIN is compared with")):
    raises("count of days refused: %s" % has, X.StationSummaryError,
           lambda spec=spec: X.parse_day_counts(spec, {"TMAX", "PRCP", "AWDR", "TMIN"}), has)
check("count of days: names that only look like the table's are taken",
      [d.name for d in X.parse_day_counts([["TMAX", "at or above", 1, "Frost_N"], ["TMAX", "at or above", 2, "Yearly"],
                                           ["TMAX", "at or above", 3, "Days_Mis"], ["TMAX", "at or above", 0, "Zero"]],
                                          {"TMAX"})] == ["Frost_N", "Yearly", "Days_Mis", "Zero"]
      and X.reserved_name("Days_1") is None and X.reserved_name("EMXT_yinc") is not None)
# a day of wind built from hourly reports with no gust is no missing day for a count of days of gusts, as it is
# none for the month's highest gust (a month had its highest gust, and no count of its days of gusts)
rq, rl = X.raw_from_rows(X.DAILY, ["Q"], quiet_rows), X.raw_from_rows(X.DAILY, ["Q"], loud_rows)
dq = X.parse_day_counts([["WSFG", "at or above", 5, "Gusty"]], set(rq.codes))[0]
dl = X.parse_day_counts([["WSFG", "at or above", 5, "Gusty"]], set(rl.codes))[0]
dq.prepare(rq, mq.dates)
dl.prepare(rl, ml.dates)
dqb = X.parse_day_counts([["WSFG", "at or below", 50, "Calm"]], set(rq.codes))[0]
dqb.prepare(rq, mq.dates)
check("count of days of gusts: the 15 days built from hours that have wind and no gust are not missing, so the "
      "month has its count as it has its highest gust (15 days at or above 5, none missing); such a day has no "
      "gust, so it is not a day at or below a value either; a GHCN-Daily day with no gust is missing, and that "
      "month has no count",
      dq.counts()[0, 0] == 15 and dq.missing[0, 0] == 0 and dqb.counts()[0, 0] == 15
      and np.isnan(dl.counts()[0, 0]) and dl.missing[0, 0] == 15, (dq.counts(), dq.missing, dl.counts(), dl.missing))


# ===========================================================================================================
#  6. the estimate at a point, against plain loops
# ===========================================================================================================
def plain(values_row, order, kms, n, power, rate=None, zp=None, direction=False, wet_dry=False):
    """One value by a plain loop: the nearest n stations of ``order`` (nearest first) that have a value."""
    use = []
    for j, km in zip(order, kms):
        v = values_row[j]
        if v != v:
            continue
        if rate is not None and ELEV_GIVEN[j] is None:
            continue
        use.append((j, km, v))
        if len(use) == n:
            break
    if not use or (rate is not None and zp is None):
        return None, use
    w = [1.0 / max(km, 0.001) ** power for _j, km, _v in use]
    if direction:
        e = sum(wi * math.sin(math.radians(v)) for wi, (_j, _k, v) in zip(w, use))
        nn = sum(wi * math.cos(math.radians(v)) for wi, (_j, _k, v) in zip(w, use))
        return math.degrees(math.atan2(e, nn)) % 360.0, use
    vals = [v - (rate / 1000.0) * (zp - ELEV_GIVEN[j]) if rate is not None else v for j, _k, v in use]
    if wet_dry:
        wet = [(wi, v) for wi, v in zip(w, vals) if v > 0]
        if sum(wi for wi, _v in wet) / sum(w) >= 0.5:
            return sum(wi * v for wi, v in wet) / sum(wi for wi, _v in wet), use
        return 0.0, use
    return sum(wi * v for wi, v in zip(w, vals)) / sum(w), use


PTS = [(1, -111.60, 35.20, 2150.0, "a"), (2, -111.45, 35.31, 1800.0, "b"), (3, -111.80, 35.05, None, "c"),
       (4, -100.00, 30.00, 500.0, "d"), (5, float(LON[0]), float(LAT[0]), float(ELEV[0]), "e")]
PO = X.Points([p[0] for p in PTS], [p[1] for p in PTS], [p[2] for p in PTS], [p[3] for p in PTS],
              [p[4] for p in PTS])
KM = 60.0
NB = X.find_neighbors(PO.lat, PO.lon, ST.lat, ST.lon, KM)
ok = True
for p, pt in enumerate(PTS):
    d = sorted((arc_km(pt[1], pt[2], float(LON[j]), float(LAT[j])), j) for j in range(N_ST))
    inside = [(km, j) for km, j in d if km <= KM]
    ok &= [j for _k, j in inside] == list(NB.idx[p]) and all(near(a, b, 1e-6) for (a, _j), b in zip(inside, NB.km[p]))
check("neighbors: the stations within the distance, nearest first, as ArcGIS measures them", ok
      and NB.none() == [3] and len(NB.idx[0]) > 5)
BETWEEN = X.find_neighbors(ST.lat, ST.lon, ST.lat, ST.lon, KM, True)
check("neighbors among the stations: a station is not its own neighbor, and the far one has none",
      all(j not in BETWEEN.idx[j] for j in range(N_ST)) and not len(BETWEEN.idx[12]))

PLY = X.plan_periods(MON.dates, X.MONTHLY, X.S_YEAR)
TMAXY = X.combine(MON.values["TMAX"], PLY, "mean")[0]
got = X.estimate(TMAXY, NB, 5, 2.0, with_used=True)
bad = []
for p in range(len(PTS)):
    for k in range(len(PLY)):
        want, use = plain(TMAXY[k], NB.idx[p], NB.km[p], 5, 2.0)
        if not near(None if got["value"][k, p] != got["value"][k, p] else got["value"][k, p], want, 1e-9):
            bad.append((p, k, got["value"][k, p], want))
        if use and (got["n"][k, p] != len(use) or [u for u in got["used"][k, p] if u >= 0] != [u[0] for u in use]
                    or not near(got["km_near"][k, p], use[0][1], 1e-9) or not near(got["km_max"][k, p], use[-1][1], 1e-9)
                    or not near(got["km_mean"][k, p], sum(u[1] for u in use) / len(use), 1e-9)):
            bad.append((p, k, "stations", got["used"][k, p], use))
check("estimate: the nearest 5 stations WITH A VALUE, weighted by 1 / distance squared; the stations used, and "
      "their nearest, mean and farthest distance", not bad and np.isnan(got["value"][:, 3]).all()
      and np.isfinite(got["value"][:, 0]).all(), bad[:3])
check("estimate: a rain gauge (no temperature) is passed over for the next station",
      all(5 not in got["used"][k, p] for k in range(3) for p in range(5)) and 5 in list(NB.idx[0][:14]))


class FakeMapTable(object):
    def __init__(self, source):
        self.dataSource = source


class FakeTableMap(object):
    """A map as far as add_table_to goes: the tables it shows, and what was added to it."""
    def __init__(self, sources):
        self.tables = [FakeMapTable(src) for src in sources]
        self.added = []

    def listTables(self):
        return list(self.tables)

    def addDataFromPath(self, path):
        self.added.append(path)
        self.tables.append(FakeMapTable(path))


ACC = r"D:\Work\Weather.gdb\Springs_Accuracy"
fmap = FakeTableMap([r"D:\Work\Weather.gdb\Springs_summary"])
first, again = X.add_table_to(fmap, ACC), X.add_table_to(fmap, "d:/work/weather.gdb/springs_accuracy")
check("the table of the accuracy test is added to the map once: a map that already shows it (a second run, or "
      "ArcGIS Pro adding it itself) is left alone, whatever the case or the slashes of the path",
      first is True and again is False and fmap.added == [ACC]
      and X.add_table_to(FakeTableMap([ACC.upper()]), ACC) is False
      and X.add_table_to(None, ACC) is False and X.add_table_to(fmap, "") is False
      and X.add_table_to(FakeTableMap([r"D:\Work\acc.dbf"]), r"D:\Work\acc") is False, (first, again, fmap.added))
try:
    shown = X.show_table(os.path.join(tempfile.gettempdir(), "no_such.gdb", "no_such_table"))
except Exception as e:                                           # noqa: BLE001
    shown = e
check("a table that was not written is not added to the map, and outside ArcGIS Pro nothing is asked of a map",
      shown is False, shown)
for n, pw in ((1, 2.0), (3, 0.0), (4, 1.0), (20, 3.5)):
    g = X.estimate(TMAXY, NB, n, pw)
    bad = [(p, k) for p in range(5) for k in range(3)
           if not near(None if g["value"][k, p] != g["value"][k, p] else g["value"][k, p],
                       plain(TMAXY[k], NB.idx[p], NB.km[p], n, pw)[0], 1e-9)]
    check("estimate: %d station(s), power %g" % (n, pw), not bad, bad[:3])
g0 = X.estimate(TMAXY, NB, 3, 0.0, with_used=True)
check("estimate: power 0 is the plain mean of the stations used",
      near(g0["value"][1, 0], np.mean([TMAXY[1, j] for j in g0["used"][1, 0]]), 1e-9))
check("estimate: a point on a station gets (nearly) that station's value",
      abs(got["value"][1, 4] - TMAXY[1, 0]) < 1e-3 and got["km_near"][1, 4] < 1e-6)
ga = X.estimate(TMAXY, NB, 5, 2.0, rate=7.0, needs_z=True, z_points=PO.elev, z_stations=ST.elev, with_used=True)
bad = []
for p in range(5):
    for k in range(3):
        want, use = plain(TMAXY[k], NB.idx[p], NB.km[p], 5, 2.0, rate=7.0, zp=PTS[p][3])
        mine = ga["value"][k, p]
        if not near(None if mine != mine else mine, want, 1e-9):
            bad.append((p, k, mine, want))
        if want is not None:
            w = [1.0 / max(u[1], 0.001) ** 2 for u in use]
            dz = sum(wi * (PTS[p][3] - ELEV_GIVEN[u[0]]) for wi, u in zip(w, use)) / sum(w)
            if not near(ga["dz"][k, p], dz, 1e-9):
                bad.append((p, k, "dz", ga["dz"][k, p], dz))
check("estimate with elevation: each station's value moved to the point's elevation by the rate; a point with "
      "no elevation has no value; a station with no elevation is not used; dz is the weighted mean difference",
      not bad and np.isnan(ga["value"][:, 2]).all() and np.isfinite(ga["value"][:, 0]).all()
      and all(11 not in ga["used"][k, p] for k in range(3) for p in range(5)), bad[:3])
check("estimate with elevation: a higher point is cooler",
      X.estimate(TMAXY, NB, 5, 2.0, rate=7.0, needs_z=True, z_points=PO.elev + 1000.0, z_stations=ST.elev)["value"][1, 0]
      < ga["value"][1, 0] - 6.99)
AWDRY = X.combine(MON.values["AWDR"], PLY, "vector")[0]
gd = X.estimate(AWDRY, NB, 4, 2.0, direction=True)
bad = [(p, k) for p in range(5) for k in range(3)
       if not near(None if gd["value"][k, p] != gd["value"][k, p] else gd["value"][k, p],
                   plain(AWDRY[k], NB.idx[p], NB.km[p], 4, 2.0, direction=True)[0], 1e-7)]
one = X.Neighbors([np.array([0, 1])], [np.array([10.0, 10.0])])
check("estimate of a direction: the weighted mean of unit vectors (350 and 10 at the same distance make 0)",
      not bad and min(X.estimate(np.array([[350.0, 10.0]]), one, 2, 2.0, direction=True)["value"][0, 0],
                      360 - X.estimate(np.array([[350.0, 10.0]]), one, 2, 2.0, direction=True)["value"][0, 0]) < 1e-9, bad[:3])
three = X.Neighbors([np.array([0, 1, 2])], [np.array([10.0, 20.0, 20.0])])
wd = X.estimate(np.array([[4.0, 0.0, 0.0], [0.0, 3.0, 5.0], [0.0, 0.0, 6.0], [np.nan, 2.0, 0.0]]), three, 3, 2.0,
                wet_dry=True)["value"][:, 0]
check("a day's precipitation, wet or dry first (Daymet): wet when the wet stations carry half the weight; then "
      "the weighted mean of the wet stations only",
      near(wd[0], 4.0) and near(wd[1], 0.0) and near(wd[2], 0.0) and near(wd[3], 2.0)
      and near(X.estimate(np.array([[0.0, 3.0, 5.0]]), X.Neighbors([np.array([0, 1, 2])], [np.array([20.0, 10.0, 20.0])]),
                          3, 2.0, wet_dry=True)["value"][0, 0], (4 * 3.0 + 1 * 5.0) / 5.0), wd)
ex = X.estimate(TMAXY, NB, 3, 2.0, with_used=True, extras={"Mis": np.arange(3 * N_ST, dtype=float).reshape(3, N_ST)})
check("estimate: a companion of the estimate is the most at any station used",
      all(ex["Mis"][k, 0] == max(k * N_ST + j for j in ex["used"][k, 0] if j >= 0) for k in range(3)))
# more neighbors than the first look takes
big = np.random.default_rng(2)
BS = 300
blon, blat = -100 + big.uniform(-1, 1, BS), 40 + big.uniform(-1, 1, BS)
bval = big.normal(10, 3, (6, BS))
bval[big.random((6, BS)) < 0.85] = np.nan
bnb = X.find_neighbors(np.array([40.0, 40.3]), np.array([-100.0, -100.2]), blat, blon, 150.0)
gb = X.estimate(bval, bnb, 4, 2.0)
bad = []
for p in range(2):
    for k in range(6):
        use = [(j, km) for j, km in zip(bnb.idx[p], bnb.km[p]) if bval[k, j] == bval[k, j]][:4]
        want = (sum(bval[k, j] / km ** 2 for j, km in use) / sum(1 / km ** 2 for _j, km in use)) if use else None
        if not near(None if gb["value"][k, p] != gb["value"][k, p] else gb["value"][k, p], want, 1e-9):
            bad.append((p, k, gb["value"][k, p], want))
check("estimate: rows that do not find their stations among the nearest few look farther (%d neighbors)"
      % len(bnb.idx[0]), not bad and len(bnb.idx[0]) > X.FIRST_PICK * 4 + 10, bad[:3])
slope_t = 25.0 - 6.5 * (ST.elev - 2000.0) / 1000.0
rate, pairs = X.implied_rate(np.vstack([slope_t, slope_t + 1.0]), BETWEEN, ST.elev)
check("the rate the stations imply: 6.5 from stations made with 6.5; none where no pair is 200 m apart",
      near(rate, 6.5, 1e-9) and pairs > 5
      and X.implied_rate(np.vstack([slope_t]), BETWEEN, np.full(N_ST, 2000.0)) == (None, 0)
      and X.implied_rate(None, BETWEEN, ST.elev) == (None, 0), (rate, pairs))

# ===========================================================================================================
#  7. the whole of it: summarize
# ===========================================================================================================
res = X.summarize(RAW, ST, summary=X.S_MONTH)
names = [c.name for c in res.cols]
check("stations, by month: the columns of the Weather Station Data tool's table of months, and no accuracy test",
      names == ["TMAX", "EMXT", "TMIN", "EMNT", "TAVG", "PRCP", "EMXP", "SNOW", "EMSN", "EMSD", "ASTP", "AWND",
                "AWDR", "WSFG", "WDFG", "WT16"] and res.accuracy is None and not res.estimated
      and len(res.rows) == 36 and res.values["TMAX"].shape == (36, N_ST), names)
check("stations, by month: the values are the months'", np.array_equal(res.values["TMAX"], MON.values["TMAX"],
                                                                      equal_nan=True)
      and np.array_equal(res.extra["TMAX"]["Mis"][np.isfinite(MON.values["TMAX"])],
                         MON.values["TMAX_Mis"][np.isfinite(MON.values["TMAX"])])
      and "Mis" not in res.extra["EMXT"] and "Mis" in res.extra["EMSD"] and "MoMis" not in res.extra["TMAX"])
res_m = X.summarize(RAW_M, ST, summary=X.S_YEAR)
res_d = X.summarize(RAW, ST, summary=X.S_YEAR)
check("a table of months gives what the table of days gives",
      [c.name for c in res_m.cols] == [c.name for c in res_d.cols]
      and all(np.allclose(res_m.values[c.name], res_d.values[c.name], equal_nan=True) for c in res_d.cols)
      and all(np.allclose(res_m.extra[c.name].get("Mis", 0), res_d.extra[c.name].get("Mis", 0), equal_nan=True)
              for c in res_d.cols))
check("stations, by year: a year with a month missing has no value; the station that starts in September has "
      "no 2018", np.isnan(res_d.values["TMAX"][1, 4]) and np.isnan(res_d.values["TMAX"][0, 3])
      and np.isfinite(res_d.values["TMAX"][1, 3]) and [r.label for r in res_d.rows] == ["2018", "2019", "2020"])
res_k = X.summarize(RAW, ST, summary=X.S_YEAR, keep_incomplete=True)
check("incomplete periods kept: the year has a value made of 11 months, and the months missing are counted",
      np.isfinite(res_k.values["TMAX"][1, 4]) and res_k.extra["TMAX"]["MoMis"][1, 4] == 1
      and res_k.extra["TMAX"]["MoMis"][1, 0] == 0 and res_k.extra["TMAX"]["MoMis"][0, 3] == 9
      and near(res_k.values["TMAX"][1, 4], np.nansum(MON.values["TMAX"][12:24, 4] * np.array(DIM))
               / np.array(DIM)[np.isfinite(MON.values["TMAX"][12:24, 4])].sum(), 1e-9),
      (res_k.values["TMAX"][1, 4], res_k.extra["TMAX"]["MoMis"][:, [0, 3, 4]]))
res_e = X.summarize(RAW, ST, summary=X.S_EACH, elements=["TMAX", "FMTM", "WT16", "AWDR"])
check("stations, each day: the days as they are, with the elements given for days only",
      [c.name for c in res_e.cols] == ["TMAX", "AWDR", "FMTM", "WT16"] and len(res_e.rows) == len(DAYS)
      and np.array_equal(res_e.values["TMAX"], RAW.values["TMAX"], equal_nan=True) and res_e.each_day)
# Jeff, 19 December 2026: "What would the 'Charts' produce for variables that just have '1 = reported'?  Would it
# be a line going back and forth from 0 to 1?" A day's weather type is 1 or nothing, so its chart would be a row
# of 1s: no chart is made of it, nor of a time of day; a month's number of days with it is charted.
sp_e, why_e = X.chart_specs(res_e, X.L_LONG, None, "Station_ID", "Station", len(SIDS))
check("each day: no chart of a weather type (1 = reported) or of a time of day, and the run can say why",
      [c_["code"] for c_ in sp_e] == ["TMAX"] and why_e is None
      and X.not_charted(res_e) == [(["FMTM"], X.NO_CHART_TIME), (["WT16"], X.NO_CHART_TYPE)]
      and "nothing but 1s" in X.NO_CHART_TYPE and "number of days with it" in X.NO_CHART_TYPE, X.not_charted(res_e))
res_w1 = X.summarize(RAW, ST, summary=X.S_EACH, elements=["WT16"])
res_w2 = X.summarize(RAW, ST, summary=X.S_EACH, elements=["WT16", "AWDR"])
check("each day, a weather type alone, or with a direction: no chart, and the reason of each",
      X.chart_specs(res_w1, X.L_LONG, None, "Station_ID", "Station", len(SIDS)) == ([], X.NO_CHART_TYPE)
      and X.chart_specs(res_w2, X.L_LONG, None, "Station_ID", "Station", len(SIDS))
      == ([], X.NO_CHART_DIRECTION + " " + X.NO_CHART_TYPE))
res_w3 = X.summarize(RAW, ST, summary=X.S_MONTH, elements=["WT16"])
sp_w3 = X.chart_specs(res_w3, X.L_LONG, None, "Station_ID", "Station", len(SIDS))[0]
check("by month a weather type is a number of days, and is charted (the mean of the stations that record it)",
      [c_["code"] for c_ in sp_w3] == ["WT16"] and sp_w3[0]["title"].startswith("Days with: ")
      and "(days)" in sp_w3[0]["y_title"] and X.not_charted(res_w3) == []
      and sp_w3[0]["title"].endswith("(mean of the 13 of 14 stations with values)"), sp_w3[:1])
res_c = X.summarize(RAW, ST, summary=X.S_SEASON, elements=["TMAX: Highest temperature of the day (degrees C)"])
check("elements chosen by the dialog's label; seasons: the first (December 2017 to February 2018) lacks a month "
      "and is left out", [c.name for c in res_c.cols] == ["TMAX", "EMXT"] and "2018 DJF" in res_c.left_out
      and res_c.rows[0].label == "2018 MAM", (res_c.left_out, [r.label for r in res_c.rows][:3]))
res_a = X.summarize(RAW, ST, summary=X.S_ALL, elements=["PRCP"])
check("the whole span: one period, and only the stations with every month have a value",
      len(res_a.rows) == 1 and np.isfinite(res_a.values["PRCP"][0, 0]) and np.isnan(res_a.values["PRCP"][0, 3])
      and near(res_a.values["PRCP"][0, 0], np.nansum(MON.values["PRCP"][:, 0]), 1e-6))
w = []
res_x = X.summarize(RAW, ST, summary=X.S_YEAR, elements=["TMAX", "EVAP", "FMTM"], warn=w.append)
check("an element the table has no value of is named, not refused", res_x.absent == ["EVAP", "FMTM"]
      and [c.name for c in res_x.cols] == ["TMAX", "EMXT"])
# the settings of an estimate are looked at where something is estimated (here: the accuracy test)
EST = dict(accuracy=True, max_km=KM, elements=["PRCP"])
for kw, has in ((dict(elements=["BOGUS"]), "not an element"), (dict(elements=["EVAP"]), "holds no value"),
                (dict(summary="Each fortnight"), "not one of the ways"), (dict(EST, n_stations=0), "from 1 to 20"),
                (dict(EST, n_stations=21), "from 1 to 20"), (dict(EST, max_km=0), "more than 0"),
                (dict(EST, power=9), "power of the distance"), (dict(EST, method="Kriging"), "ways to estimate"),
                (dict(EST, adjust=True, rate_max=30, elements=["TMAX"]), "between -20 and 20"),
                (dict(summary=X.S_EACH, day_counts=[["TMAX", "at or above", 30]]), "a month or longer"),
                (dict(date_from=D(2030, 1, 1)), "holds no value of these stations")):
    raises("summarize refused: %s" % has, X.StationSummaryError,
           lambda kw=kw: X.summarize(RAW if "date_from" not in kw else X.raw_from_rows(
               X.DAILY, SIDS, as_rows(), kw["date_from"]), ST, **{k: v for k, v in kw.items() if k != "date_from"}),
           has)
raises("counts of days from a table of months are refused", X.StationSummaryError,
       lambda: X.summarize(RAW_M, ST, summary=X.S_YEAR, day_counts=[["TMAX", "at or above", 30]]), "table of days")
# THE REVIEW OF 24 DECEMBER 2026 (two independent reviews of the tool; every fault they found has a test here or
# below). A setting is looked at only where the run uses it, as the dialog shows it only there.
free = X.summarize(RAW, ST, summary=X.S_YEAR, elements=["PRCP"], n_stations=0, power=9, max_km=0, method="Kriging",
                   rate_max=99)
check("the stations themselves, nothing estimated: the settings of an estimate are not looked at",
      not free.estimated and free.accuracy is None and np.array_equal(free.values["PRCP"], res_d.values["PRCP"],
                                                                      equal_nan=True))
near_ = X.summarize(RAW, ST, PO, summary=X.S_YEAR, max_km=KM, method=X.M_NEAREST, elements=["PRCP"], n_stations=99,
                    power=9, rate_max=99)
check("the nearest station alone: neither the number of stations nor the power is looked at; nor the rates with "
      "nothing adjusted", near_.settings["n"] == 1 and near_.settings["power"] == X.DEFAULT_POWER
      and np.isfinite(near_.values["PRCP"][1, 0]))
check("check_settings: what it gives back", X.check_settings(X.M_WEIGHTED, 3, 40, 1.5, True, 6, 2) == (3, 40.0, 1.5, 6.0, 2.0)
      and X.check_settings("x", "y", "z", "w", True, "a", "b", used=False)
      == (X.DEFAULT_N, X.DEFAULT_KM, X.DEFAULT_POWER, X.RATE_MAX, X.RATE_MIN))

# the days of a period with no value: every day of a month that has no number counts (a year kept with 4 of its
# months said 2 days missing where 247 were)
gap = X.raw_from_rows(X.MONTHLY, ["A", "B", "C"], [
    ("A", D(2021, 1, 1), {"PRCP": 5.0, "PRCP_Mis": 1.0}, False), ("A", D(2021, 2, 1), {"PRCP": 5.0, "PRCP_Mis": 0.0}, False),
    ("A", D(2021, 3, 1), {"PRCP_Mis": 9.0}, False), ("A", D(2021, 12, 1), {"PRCP": 1.0, "PRCP_Mis": 2.0}, False),
    ("B", D(2021, 6, 1), {"PRCP": 1.0, "PRCP_Mis": 0.0}, False)] + [
    ("C", D(2021, m, 1), {"PRCP": 1.0, "PRCP_Mis": 0.0}, False) for m in range(1, 13)])
plg = X.plan_periods(gap.dates, X.MONTHLY, X.S_YEAR)
dm = X.days_missing(gap.values["PRCP_Mis"], plg)
check("days missing of a period: the period's days less the days that have a value (A: 365 - 30 - 28 - 22 - 29 = "
      "256, of which 12 are in months that have a row); a whole year has none; the old sum gave 12",
      dm.shape == (1, 3) and dm[0, 0] == 365 - (31 - 1) - 28 - (31 - 9) - (31 - 2) == 256 and dm[0, 1] == 365 - 30
      and dm[0, 2] == 0 and X.sum_present(gap.values["PRCP_Mis"], plg)[0, 0] == 12, dm)
plg2 = X.plan_periods(gap.dates[:6], X.MONTHLY, X.S_YEAR)                # the dates hold January to June only
check("days missing of a period that the dates cut short: the months outside the dates have no value either",
      X.days_missing(gap.values["PRCP_Mis"][:6], plg2)[0, 2] == 365 - 181
      and np.isnan(X.days_missing(np.full((6, 1), np.nan), plg2)[0, 0])
      and np.array_equal(X.days_missing(MON.values["TMAX_Mis"], ident), MON.values["TMAX_Mis"], equal_nan=True))
kept_g = X.summarize(gap, X.Stations(["A", "B", "C"], [0.0, 0.1, 0.2], [0.0, 0.0, 0.0]), summary=X.S_YEAR,
                     keep_incomplete=True)
check("a year kept though it lacks months: its days missing and its months missing tell the same story",
      kept_g.extra["PRCP"]["Mis"][0, 0] == 256 and kept_g.extra["PRCP"]["MoMis"][0, 0] == 9
      and kept_g.values["PRCP"][0, 0] == 11.0 and kept_g.extra["PRCP"]["Mis"][0, 2] == 0)

# --- at points
COUNTS = [["TMAX", "at or above", 25, "Hot"], ["TMIN", "at or below", 0, ""], ["PRCP", "at or above", 5, "Wet"]]
res_p = X.summarize(RAW, ST, PO, summary=X.S_YEAR, max_km=KM, adjust=True, day_counts=COUNTS)
names = [c.name for c in res_p.cols]
check("points, by year: the direction of the gust, station pressure and weather types are left to the stations",
      names == ["TMAX", "EMXT", "TMIN", "EMNT", "TAVG", "PRCP", "EMXP", "SNOW", "EMSN", "EMSD", "AWND", "AWDR",
                "WSFG", "Hot", "Days_2", "Wet"] and [d[0] for d in res_p.dropped] == ["ASTP", "WDFG", "WT16"]
      and res_p.estimated and res_p.accuracy is not None, (names, res_p.dropped))
SV = {c.name: X.combine(MON.values[c.name], PLY, c.kind, False,
                        MON.values.get(c.partner) if c.partner else None)[0] for c in res_p.cols if c.count is None}
bad = []
for c in res_p.cols:
    if c.count is not None:
        continue
    rate = {"max": 7.0, "min": 3.0, "avg": 5.0}.get(c.adjust)
    for p in range(5):
        for k in range(3):
            want = plain(SV[c.name][k], NB.idx[p], NB.km[p], 5, 2.0, rate=rate, zp=PTS[p][3],
                         direction=c.direction)[0]
            mine = res_p.values[c.name][k, p]
            if not near(None if mine != mine else mine, want, 1e-7):
                bad.append((c.name, p, k, mine, want))
check("points, by year: every column is the plain loop's, the temperatures moved by 7 (highest), 3 (lowest) and "
      "5 (mean) degrees for every 1,000 m", not bad and res_p.no_station == [3] and res_p.no_elevation == [2]
      and np.isnan(res_p.values["TMAX"][:, 2]).all() and np.isfinite(res_p.values["PRCP"][:, 2]).all(), bad[:3])
# counts of days: move, count at each station, blend
bad = []
for name, code, test, rate in (("Hot", "TMAX", lambda v: v >= 25, 7.0), ("Days_2", "TMIN", lambda v: v <= 0, 3.0),
                               ("Wet", "PRCP", lambda v: v >= 5, None)):
    el_total = code == "PRCP"
    for p in (0, 1, 4):
        zp = PTS[p][3]
        per_station = np.full((3, N_ST), np.nan)
        for j in range(N_ST):
            if rate is not None and ELEV_GIVEN[j] is None:
                continue
            shift = -(rate / 1000.0) * (zp - ELEV_GIVEN[j]) if rate is not None else 0.0
            for y in range(3):
                total, good = 0, True
                for m in range(1, 13):
                    first = D(2018 + y, m, 1)
                    n_days = (X._next_month(first) - first).days
                    vals = [DAY_ROWS.get((SIDS[j], first + datetime.timedelta(days=i)), ({}, set(), False))
                            for i in range(n_days)]
                    vals = [None if (code not in v[0] or code in v[1]) else v[0][code] for v in vals]
                    miss = [v is None for v in vals]
                    run = best = 0
                    for f in miss:
                        run = run + 1 if f else 0
                        best = max(best, run)
                    if sum(miss) > 5 or (not el_total and best > 3) or all(miss):
                        good = False
                        break
                    total += sum(1 for v in vals if v is not None and test(v + shift))
                if good:
                    per_station[y, j] = total
        for k in range(3):
            want = plain(per_station[k], NB.idx[p], NB.km[p], 5, 2.0)[0]
            mine = res_p.values[name][k, p]
            if not near(None if mine != mine else mine, want, 1e-7):
                bad.append((name, p, k, mine, want))
check("counts of days at points: each station's days moved to the point's elevation, counted there by NOAA's "
      "rule for a month, added up over the year, and then weighted (plain loops over the days)", not bad, bad[:4])
check("counts of days at points: a count of a temperature is not what the unmoved counts would give",
      abs(res_p.values["Hot"][1, 1] - X.summarize(RAW, ST, PO, summary=X.S_YEAR, max_km=KM, adjust=False,
                                                  day_counts=COUNTS, accuracy=False).values["Hot"][1, 1]) > 1.0)
check("points: the companions (stations used, distances, elevation difference, days missing)",
      set(res_p.extra["TMAX"]) == {"Mis", "N", "kmNr", "kmAv", "kmMx", "dz"}
      and set(res_p.extra["PRCP"]) == {"Mis", "N", "kmNr", "kmAv", "kmMx"} and res_p.used["TMAX"].shape == (3, 5, 5)
      and "dz" in res_p.extra["Hot"] and "dz" not in res_p.extra["Wet"] and res_p.extra["TMAX"]["N"][1, 0] == 5)
res_n = X.summarize(RAW, ST, PO, summary=X.S_YEAR, max_km=KM, method=X.M_NEAREST, elements=["PRCP"])
check("the nearest station alone: its value, whatever number of stations was typed",
      res_n.settings["n"] == 1 and near(res_n.values["PRCP"][1, 0], plain(SV["PRCP"][1], NB.idx[0], NB.km[0], 1, 2.0)[0])
      and res_n.used["PRCP"].shape == (3, 5, 1))
res_y = X.summarize(RAW, ST, PO, summary=X.S_MONTH, across_years=True, max_km=KM, elements=["TMAX", "AWDR"])
m_est = X.summarize(RAW, ST, PO, summary=X.S_MONTH, max_km=KM, elements=["TMAX", "AWDR"], accuracy=False)
jan_ = m_est.values["TMAX"][[0, 12, 24], 0]
check("across the years, at points: each year's period is estimated, then the years are averaged at the point",
      len(res_y.rows) == 12 and res_y.rows[0].label == "January" and near(res_y.values["TMAX"][0, 0], jan_.mean(), 1e-9)
      and near(res_y.extra["TMAX"]["ysd"][0, 0], jan_.std(ddof=1), 1e-9) and res_y.extra["TMAX"]["yn"][0, 0] == 3
      and res_y.extra["TMAX"]["ylo"][0, 0] == jan_.min() and set(res_y.extra["AWDR"]) == {"yn"} and not res_y.used)
res_ed = X.summarize(RAW, ST, PO, summary=X.S_EACH, max_km=KM, elements=["PRCP", "TMAX"], adjust=True,
                     date_from=D(2019, 6, 1), date_to=D(2019, 6, 30))
RAW_J = X.raw_from_rows(X.DAILY, SIDS, as_rows(), D(2019, 6, 1), D(2019, 6, 30))
bad = []
for p in (0, 1):
    for k in range(30):
        want = plain(RAW_J.values["PRCP"][k], NB.idx[p], NB.km[p], 5, 2.0, wet_dry=True)[0]
        if not near(res_ed.values["PRCP"][k, p], want, 1e-9):
            bad.append((p, k, res_ed.values["PRCP"][k, p], want))
check("each day at points: precipitation wet or dry first; 30 days of June 2019", not bad and len(res_ed.rows) == 30
      and (res_ed.values["PRCP"][:, 0] == 0).any() and res_ed.accuracy.rows[1]["wet_right"] is not None, bad[:3])

# --- PERIODS THAT LACK MONTHS KEPT, AT POINTS: MONTHS FIRST (Jeff, 24 December 2026: "If estimating each month at
#     the point first is better, what would that mean?  If it is an objectively better choice, make that change").
#     Each month is estimated at the point from the stations that have it, and the point's months are made into
#     the period. Stations first, a station's year of 2 months was weighed against another's of 12.
res_kp = X.summarize(RAW, ST, PO, summary=X.S_YEAR, max_km=KM, adjust=True, keep_incomplete=True, day_counts=COUNTS)
check("months first: only where periods that lack months are kept and something is estimated, for periods longer "
      "than a month", res_kp.months_first and not res_p.months_first and not res_k.months_first
      and not X.summarize(RAW, ST, PO, summary=X.S_MONTH, max_km=KM, keep_incomplete=True, elements=["PRCP"],
                          accuracy=False).months_first)
DIMS = np.array([(X._next_month(m) - m).days for m in MON.dates], float)


def of_months(kind, vals, wts):
    """A period of the months there are, by hand."""
    if kind == "sum":
        return sum(vals)
    if kind == "highest":
        return max(vals)
    if kind == "lowest":
        return min(vals)
    if kind == "vector":
        e = sum(w_ * math.sin(math.radians(v_)) for v_, w_ in zip(vals, wts))
        n_ = sum(w_ * math.cos(math.radians(v_)) for v_, w_ in zip(vals, wts))
        return math.degrees(math.atan2(e, n_)) % 360.0
    return sum(v_ * w_ for v_, w_ in zip(vals, wts)) / sum(wts)


bad = []
n_kept = 0
for c in res_kp.cols:
    if c.count is not None:
        continue
    rate = {"max": 7.0, "min": 3.0, "avg": 5.0}.get(c.adjust)
    arr = MON.values[c.name]
    mis_m = MON.values.get(c.mis) if c.mis else None
    ex = res_kp.extra[c.name]
    for p in range(5):
        for k in range(3):
            vals, wts, used_all, days_with = [], [], {}, 0.0
            for m in range(12 * k, 12 * k + 12):
                v, use = plain(arr[m], NB.idx[p], NB.km[p], 5, 2.0, rate=rate, zp=PTS[p][3], direction=c.direction)
                if v is None:
                    continue
                vals.append(v)
                wts.append(DIMS[m])
                used_all.update({j: km for j, km, _v in use})
                if mis_m is not None:
                    days_with += DIMS[m] - max(mis_m[m, j] for j, _km, _v in use)
            mine = res_kp.values[c.name][k, p]
            if not vals:
                if mine == mine:
                    bad.append((c.name, p, k, mine, None))
                continue
            n_kept += 1
            want = of_months(c.kind, vals, wts)
            if not near(mine, want, 1e-7):
                bad.append((c.name, p, k, mine, want))
            order = sorted(used_all, key=used_all.get)
            if (ex["MoMis"][k, p] != 12 - len(vals) or ex["N"][k, p] != len(order)
                    or [j for j in res_kp.used[c.name][k, p] if j >= 0] != order
                    or not near(ex["kmNr"][k, p], min(used_all.values()), 1e-9)
                    or not near(ex["kmMx"][k, p], max(used_all.values()), 1e-9)
                    or not near(ex["kmAv"][k, p], sum(used_all.values()) / len(order), 1e-9)):
                bad.append((c.name, p, k, "stations", ex["MoMis"][k, p], ex["N"][k, p], order))
            if mis_m is not None and "Mis" in ex and not near(ex["Mis"][k, p], (366 if k == 2 else 365) - days_with,
                                                              1e-9):
                bad.append((c.name, p, k, "days missing", ex["Mis"][k, p], (366 if k == 2 else 365) - days_with))
check("months first, at points: every column is a plain loop's over the months (each month from the nearest 5 "
      "stations that have it, moved by the rate; the year from the months estimated); the months that could not "
      "be estimated, the different stations used in any month (counted, named nearest first, their distances) "
      "and the days missing (%d point-years)" % n_kept, not bad and n_kept > 100, bad[:4])
check("months first: more than five different stations can serve a year, and a year at a point is whole though "
      "a station near it lacks a month", (res_kp.extra["PRCP"]["N"] > 5).any()
      and res_kp.extra["TMAX"]["MoMis"][1, 0] == 0 and res_kp.used["PRCP"].shape[2] > 5
      and res_kp.used["PRCP"].shape[2] <= X.IDS_MOST, res_kp.used["PRCP"].shape)
bad = []
for name, code, test, rate in (("Hot", "TMAX", lambda v: v >= 25, 7.0), ("Wet", "PRCP", lambda v: v >= 5, None)):
    for p in (0, 1, 4):
        zp = PTS[p][3]
        per_month = np.full((36, N_ST), np.nan)
        for j in range(N_ST):
            if rate is not None and ELEV_GIVEN[j] is None:
                continue
            shift = -(rate / 1000.0) * (zp - ELEV_GIVEN[j]) if rate is not None else 0.0
            for mi, first in enumerate(MONTHS):
                n_days = (X._next_month(first) - first).days
                vals = [DAY_ROWS.get((SIDS[j], first + datetime.timedelta(days=i)), ({}, set(), False))
                        for i in range(n_days)]
                vals = [None if (code not in v[0] or code in v[1]) else v[0][code] for v in vals]
                miss = [v is None for v in vals]
                run = best = 0
                for f in miss:
                    run = run + 1 if f else 0
                    best = max(best, run)
                if sum(miss) > 5 or (code != "PRCP" and best > 3) or all(miss):
                    continue
                per_month[mi, j] = sum(1 for v in vals if v is not None and test(v + shift))
        for k in range(3):
            ests = [plain(per_month[m], NB.idx[p], NB.km[p], 5, 2.0)[0] for m in range(12 * k, 12 * k + 12)]
            ests = [e for e in ests if e is not None]
            mine = res_kp.values[name][k, p]
            if not near(None if mine != mine else mine, sum(ests) if ests else None, 1e-7) or (
                    ests and res_kp.extra[name]["MoMis"][k, p] != 12 - len(ests)):
                bad.append((name, p, k, mine, sum(ests) if ests else None))
check("months first, counts of days at points: each station's days moved to the point's elevation and counted "
      "there month by month, each month's counts weighted, and the months added up (plain loops over the days)",
      not bad, bad[:4])
two_st = X.Stations(["A", "B"], [0.0, 0.2], [0.0, 0.0])
pt_mid = X.Points([1], [0.1], [0.0])
raw2 = X.raw_from_rows(X.MONTHLY, ["A", "B"], [("A", D(2021, m, 1), {"PRCP": 10.0, "PRCP_Mis": 0.0}, False)
                                              for m in range(1, 13)] + [
    ("B", D(2021, m, 1), {"PRCP": 10.0, "PRCP_Mis": 0.0}, False) for m in (1, 2)])
kept2 = X.summarize(raw2, two_st, pt_mid, summary=X.S_YEAR, keep_incomplete=True, accuracy=False)
whole2 = X.summarize(raw2, two_st, pt_mid, summary=X.S_YEAR, accuracy=False)
check("months first, the case that prompted it: a station with 12 months of 10 mm and one with 2, as far from "
      "the point, make a year of 120 mm (stations first they made 70: half of 120 and half of 20); it is whole, "
      "of 2 stations; and it is what the whole-year station alone gives when nothing is kept",
      near(kept2.values["PRCP"][0, 0], 120.0, 1e-9) and near(whole2.values["PRCP"][0, 0], 120.0, 1e-9)
      and kept2.extra["PRCP"]["MoMis"][0, 0] == 0 and kept2.extra["PRCP"]["N"][0, 0] == 2
      and whole2.extra["PRCP"]["N"][0, 0] == 1 and kept2.used["PRCP"].shape == (1, 1, 2)
      and kept2.extra["PRCP"]["Mis"][0, 0] == 0, (kept2.values["PRCP"], kept2.extra["PRCP"]))
raw3 = X.raw_from_rows(X.MONTHLY, ["A", "B"], [("A", D(2021, m, 1), {"PRCP": 10.0, "PRCP_Mis": 0.0}, False)
                                              for m in range(1, 7)] + [
    ("B", D(2021, m, 1), {"PRCP": 4.0, "PRCP_Mis": 1.0}, False) for m in (5, 6, 7)])
kept3 = X.summarize(raw3, two_st, pt_mid, summary=X.S_YEAR, keep_incomplete=True, accuracy=False)
check("months first: a year at a point of the 7 months that could be estimated (4 of 10, 2 of 7, 1 of 4: 58 mm), "
      "with the 5 it lacks counted, and its days missing: 2 in the months estimated with the second station, and "
      "every day of the months not estimated",
      near(kept3.values["PRCP"][0, 0], 58.0, 1e-9) and kept3.extra["PRCP"]["MoMis"][0, 0] == 5
      and kept3.extra["PRCP"]["Mis"][0, 0] == 3 + (365 - 212), (kept3.values["PRCP"], kept3.extra["PRCP"]))
acc_k = res_kp.accuracy
bad = []
for name in ("TMAX", "EMXT", "PRCP", "AWDR"):
    c = next(c_ for c_ in res_kp.cols if c_.name == name)
    rate = {"max": 7.0, "min": 3.0, "avg": 5.0}.get(c.adjust)
    arr = MON.values[name]
    errs, lost = [], 0
    for j in range(N_ST):
        for k in range(3):
            months_k = range(12 * k, 12 * k + 12)
            if not any(arr[m, j] == arr[m, j] for m in months_k):
                continue                                       # the station has no value of the year
            est_m, own_m, wts = [], [], []
            for m in months_k:
                if arr[m, j] != arr[m, j]:
                    continue
                e = plain(arr[m], BETWEEN.idx[j], BETWEEN.km[j], 5, 2.0, rate=rate, zp=ELEV_GIVEN[j],
                          direction=c.direction)[0]
                if e is None:
                    continue
                est_m.append(e)
                own_m.append(arr[m, j])
                wts.append(DIMS[m])
            if not est_m:
                lost += 1
                continue
            e = of_months(c.kind, est_m, wts) - of_months(c.kind, own_m, wts)
            if c.direction:
                e = abs(e) % 360.0
                e = 360.0 - e if e > 180 else e
            errs.append(e)
    row = next(r_ for r_ in acc_k.rows if r_["name"] == name)
    want = (len(errs), np.mean(np.abs(errs)), math.sqrt(np.mean(np.square(errs))), lost)
    if not (row["n"] == want[0] and near(row["mae"], want[1], 1e-7) and near(row["rmse"], want[2], 1e-7)
            and row["not_est"] == want[3]):
        bad.append((name, (row["n"], row["mae"], row["rmse"], row["not_est"]), want))
check("months first, the accuracy test: each station's months from the others, and its year's estimate and "
      "record both made of the months that the station has and that could be estimated (plain loops)",
      not bad and "each month is estimated first" in X.accuracy_lines(res_kp)[0]
      and "each month is estimated first" not in X.accuracy_lines(res_p)[0], bad[:3])
hw_k = " ".join(X.how_words(res_kp))
hw_p = " ".join(X.how_words(res_p))
check("months first, in words: the run says each month is estimated at the point first, and why; it no longer "
      "says the values are combined at each station first; a run that keeps nothing still does",
      "each MONTH is estimated at the point first" in hw_k and "never weighed against one that has 12" in hw_k
      and "nearest 5 stations that have a value for the month" in hw_k
      and "combined in time at each station first" not in hw_k and "combined in time at each station first" in hw_p
      and "nearest 5 stations that have a value for the period" in hw_p
      and "The columns whose names end in _MoMis say how many it lacks." in hw_k, hw_k[:400])
lc_k = {f[0]: f[4] for f in X.long_columns(res_kp)}
check("months first, the columns' definitions: the value, the months that could not be estimated, the stations "
      "of any month, the days missing",
      "month by month" in lc_k["TMAX"] and "could not be estimated at the point" in lc_k["TMAX_MoMis"]
      and "in any month of the period" in lc_k["TMAX_IDs"] and "different stations" in lc_k["TMAX_N"]
      and "of a month that could not be estimated, every day" in lc_k["TMAX_Mis"]
      and "then the mean of the months" in lc_k["TMAX_dz"]
      and "month by month" not in {f[0]: f[4] for f in X.long_columns(res_p)}["TMAX"], lc_k["TMAX_IDs"])
res_kn = X.summarize(RAW, ST, PO, summary=X.S_YEAR, max_km=KM, method=X.M_NEAREST, elements=["PRCP"],
                     keep_incomplete=True, accuracy=False)
check("months first with the nearest station alone: the nearest station that has each month, so there may be "
      "several, and the columns are those of several stations",
      [f[0] for f in X.long_columns(res_kn)][:8] == ["PRCP", "PRCP_Mis", "PRCP_MoMis", "PRCP_N", "PRCP_IDs",
                                                      "PRCP_kmNr", "PRCP_kmAv", "PRCP_kmMx"]
      and [f[0] for f in X.long_columns(res_n)][:4] == ["PRCP", "PRCP_Mis", "PRCP_ID", "PRCP_km"],
      [f[0] for f in X.long_columns(res_kn)])

# --- across the years with periods that lack months kept: how many of the years averaged lack months
res_ky = X.summarize(RAW, ST, summary=X.S_YEAR, across_years=True, keep_incomplete=True, elements=["TMAX"])
want_inc = (np.isfinite(res_k.values["TMAX"]) & (res_k.extra["TMAX"]["MoMis"] > 0)).sum(axis=0)
check("across the years, incomplete years kept: the years averaged that lack months are counted for each "
      "station (the one that starts in September and the one with no March 2019 have 1 each); the count is a "
      "column after the years averaged; without the keeping there is none",
      np.array_equal(res_ky.extra["TMAX"]["yinc"][0], want_inc) and want_inc[3] == 1 and want_inc[4] == 1
      and want_inc[0] == 0 and res_ky.extra["TMAX"]["yn"][0, 4] == 3
      and [f[0] for f in X.long_columns(res_ky)][:6] == ["TMAX", "TMAX_ylo", "TMAX_yhi", "TMAX_ysd", "TMAX_yn",
                                                          "TMAX_yinc"]
      and "yinc" not in X.summarize(RAW, ST, summary=X.S_YEAR, across_years=True, elements=["TMAX"]).extra["TMAX"]
      and "_yinc says how many of the years averaged are such years" in " ".join(X.how_words(res_ky))
      and "_MoMis" not in " ".join(X.how_words(res_ky)), (res_ky.extra["TMAX"]["yinc"], want_inc))
res_kpy = X.summarize(RAW, ST, PO, summary=X.S_YEAR, across_years=True, keep_incomplete=True, max_km=KM,
                      elements=["PRCP"], accuracy=False)
check("across the years at points, incomplete years kept: the years are the points' own, month by month, and "
      "their average is that of the run for each year",
      near(res_kpy.values["PRCP"][0, 0], np.mean(res_kp.values["PRCP"][:, 0]), 1e-9)
      and res_kpy.extra["PRCP"]["yinc"][0, 0] == (res_kp.extra["PRCP"]["MoMis"][:, 0] > 0).sum(),
      (res_kpy.values["PRCP"][0, 0], res_kp.values["PRCP"][:, 0]))

# --- what a run says, in a table that lacks the column it would point to; and of what it did not use
res_kp.layout = X.L_WIDE
hw_w = " ".join(X.how_words(res_kp))
res_kp.layout = X.L_LONG
check("a table with a row for each feature has the values alone, and the run does not point to columns it "
      "lacks (_MoMis, _Mis)", "The columns whose names end in _MoMis say" not in hw_w
      and "the column whose name ends in _Mis gives them" not in hw_w
      and "this table format has not" in hw_w and "ending in _MoMis" in hw_w, hw_w[:300])
res_rain = X.summarize(RAW, ST, PO, summary=X.S_YEAR, max_km=KM, elements=["PRCP"], adjust=True)
check("no temperature among the columns: the rate that the stations imply is not spoken of",
      X.rate_words(res_rain) is None and res_rain.rates["TMAX"][0] is not None and X.rate_words(res_p) is not None)
check("each day at points: a row is the day's estimate, not what a station recorded",
      "the day's values estimated at the point" in " ".join(X.how_words(res_ed))
      and "as the station recorded it" in " ".join(X.how_words(res_e))
      and "combined in time" not in " ".join(X.how_words(res_ed)))
al = {l.split(" (")[0]: l for l in X.accuracy_lines(res_p)[1:]}
rt = next(r_ for r_ in res_p.accuracy.rows if r_["name"] == "TMAX")
check("accuracy test in words: elevations are spoken of for a temperature that was moved, not for precipitation "
      "or wind; a value at a station with no elevation is said to be that",
      rt["no_elev"] == 3 and rt["not_est"] > 3 and rt["adjusted"]
      and ("3 at station(s) that have no elevation; {} with no other station with a value and an elevation within "
           "60 km".format(rt["not_est"] - 3)) in al["TMAX"]
      and "(no other station with a value within 60 km)" in al["PRCP"] and "elevation" not in al["PRCP"]
      and "elevation" not in al["AWND"], (al["TMAX"][-200:], al["PRCP"][-120:]))
none_ = X.summarize(X.raw_from_rows(X.MONTHLY, ["A", "B"], [
    ("A", D(2021, 1, 1), {"PRCP": 5.0}, False), ("B", D(2021, 2, 1), {"PRCP": 5.0}, False)]), two_st,
    summary=X.S_ALL, accuracy=True)
check("accuracy test in words: where no station has a value of a period there is nothing to test, and the run "
      "does not blame the distance", "nothing to test: no station has a value of it" in X.accuracy_lines(none_)[1]
      and "within" not in X.accuracy_lines(none_)[1], X.accuracy_lines(none_)[1])

# --- the accuracy test, against a plain loop
acc = res_p.accuracy
bad = []
for row in acc.rows:
    c = next(c for c in res_p.cols if c.name == row["name"])
    if c.count is not None:
        continue
    rate = {"max": 7.0, "min": 3.0, "avg": 5.0}.get(c.adjust)
    errs, lost = [], 0
    per = {}
    for j in range(N_ST):
        for k in range(3):
            obs = SV[c.name][k, j]
            if obs != obs:
                continue
            est = plain(SV[c.name][k], BETWEEN.idx[j], BETWEEN.km[j], 5, 2.0, rate=rate, zp=ELEV_GIVEN[j],
                        direction=c.direction)[0]
            if est is None:
                lost += 1
                continue
            e = est - obs
            if c.direction:
                e = abs(e) % 360.0
                e = 360.0 - e if e > 180 else e
            errs.append(e)
            per.setdefault(j, []).append(e)
    want = (len(errs), np.mean(np.abs(errs)), np.mean(errs), math.sqrt(np.mean(np.square(errs))), lost)
    mine = (row["n"], row["mae"], row["bias"], row["rmse"], row["not_est"])
    if not (mine[0] == want[0] and near(mine[1], want[1], 1e-7) and near(mine[3], want[3], 1e-7) and mine[4] == want[4]
            and (c.direction or near(mine[2], want[2], 1e-7))):
        bad.append((row["name"], mine, want))
    each = acc.by_station[c.name]
    for j, e in per.items():
        if each["n"][j] != len(e) or not near(each["mae"][j], np.mean(np.abs(e)), 1e-7):
            bad.append((row["name"], "station", j))
check("accuracy test: every station from the others with the run's settings; values tested, mean absolute "
      "error, bias and root mean squared error, of all and of each station (plain loops)", not bad
      and len(acc.rows) == len(res_p.cols), bad[:3])
arow = {r["name"]: r for r in acc.rows}
check("accuracy test: a total also as a percent of the mean recorded; a direction by the smaller angle, with "
      "no bias; the station with no neighbor is counted as not estimated",
      near(arow["PRCP"]["pct_mae"], 100 * arow["PRCP"]["mae"] / arow["PRCP"]["mean"]) and arow["TMAX"]["pct_mae"] is None
      and arow["AWDR"]["bias"] != arow["AWDR"]["bias"] and 0 <= arow["AWDR"]["mae"] <= 180
      and acc.by_station["PRCP"]["not_est"][12] == 3 and acc.by_station["PRCP"]["n"][12] == 0
      and arow["TMAX"]["mae"] < 1.5, (arow["PRCP"], arow["AWDR"]))
check("accuracy test: the adjusted temperatures do better than the unadjusted ones in these mountains",
      arow["TMAX"]["mae"] < X.summarize(RAW, ST, PO, summary=X.S_YEAR, max_km=KM, elements=["TMAX"])
      .accuracy.rows[0]["mae"])
check("the rate the stations imply is reported with every estimate",
      abs(res_p.rates["TMAX"][0] - 7.2) < 0.4 and abs(res_p.rates["TMIN"][0] - 3.1) < 0.4 and res_p.rates["TMAX"][1] > 5,
      res_p.rates)
res_s = X.summarize(RAW, ST, summary=X.S_YEAR, elements=["TMAX"], max_km=KM, adjust=True, accuracy=True)
check("the stations themselves, with the accuracy test asked for: the test alone is run",
      not res_s.estimated and res_s.accuracy is not None
      and near(res_s.accuracy.rows[0]["mae"], arow["TMAX"]["mae"], 1e-9) and "N" not in res_s.extra["TMAX"])
lines = X.accuracy_lines(res_p)
check("accuracy test in words", lines[0].startswith("Accuracy test (leave-one-out cross-validation)")
      and any(l.startswith("TMAX (") and "mean absolute error" in l and "bias" in l and "root mean squared error" in l
              for l in lines) and any(l.startswith("AWDR") and "smaller angle" in l for l in lines)
      and any("% of the mean value recorded" in l for l in lines), lines[:3])
hw = " ".join(X.how_words(res_p))
check("how the numbers were made, in words", "Global Summary of the Month" in hw
      and "each month weighted by its number of days" in hw
      and "1 / distance to the power 2" in hw and "7 degrees C for every 1,000 m" in hw and "-999" in hw
      and "moved to the point's elevation first and counted there" in hw and "QC_Flags" in hw, hw[:300])
check("how the numbers were made: unadjusted temperatures are said to be unadjusted; Daymet is named for a "
      "day's precipitation", "NOT adjusted for elevation" in " ".join(X.how_words(res_y))
      and "Thornton et al. 1997" in " ".join(X.how_words(res_ed)))
rw = X.rate_words(res_p)
check("the rate in words", "falls 7." in rw and "The run used 7 and 3." in rw and "pairs" in rw, rw)

# ===========================================================================================================
#  8. ArcGIS: the station points, the tables, the points
# ===========================================================================================================
def make_stations(path, sr=WGS, skip=()):
    ws, name = os.path.split(path)
    arcpy.management.CreateFeatureclass(ws, name, "POINT", spatial_reference=sr)
    arcpy.management.AddFields(path, [["Station_ID", "TEXT", "", 11], ["Name", "TEXT", "", 60], ["Elev_m", "DOUBLE"]])
    with arcpy.da.InsertCursor(path, ["SHAPE@", "Station_ID", "Name", "Elev_m"]) as cur:
        for j, sid in enumerate(SIDS):
            if j in skip:
                continue
            g = arcpy.PointGeometry(arcpy.Point(float(LON[j]), float(LAT[j])), WGS)
            if sr.factoryCode != 4326:
                g = g.projectAs(sr)
            cur.insertRow([g, sid, "Station %d" % (j + 1), ELEV_GIVEN[j] if ELEV_GIVEN[j] is not None else -999.9])
    return path


def make_table(path, daily=True):
    """A table as the Weather Station Data tool writes it: its own columns (weather_stations._table_fields)."""
    target = MH.TableTarget(path)
    build, dbf = target.build, target.is_dbf
    fields = W._table_fields(types.SimpleNamespace(step=W.STEP_DAILY if daily else W.STEP_MONTHLY, codes=CODES))
    if dbf:
        for f in fields:
            f[0] = f[0][:10]
    ws, name = os.path.split(build)
    arcpy.management.CreateTable(ws, name)
    arcpy.management.AddFields(build, [[f[0], f[1], f[2], f[3] or "", "", ""] for f in fields])
    if dbf:
        arcpy.management.DeleteField(build, ["Field1"])
    names_, kinds = [f[0] for f in fields], [f[1] for f in fields]
    with arcpy.da.InsertCursor(build, names_) as cur:
        if daily:
            for (sid, day), (v, failed, built) in sorted(DAY_ROWS.items()):
                row = [sid, datetime.datetime(day.year, day.month, day.day),
                       W.SOURCE_HOURS if built else W.SOURCE_DAILY, None, None, None, None,
                       " ".join(sorted(failed)) or None, None, None] + [v.get(n) for n in names_[10:]]
                cur.insertRow(MH.shp_safe_attrs(row, kinds) if dbf else row)
        else:
            for (sid, m), mr in sorted(TRUE_MONTH.items()):
                row = [sid, m.year, m.month, datetime.datetime(m.year, m.month, 1), mr.source, mr.days]
                for n in names_[6:]:
                    row.append(mr.missing.get(n[:-4]) if n.endswith("_Mis") else
                               mr.accumulated.get(n[:-4]) if n.endswith("_Acc") else mr.values.get(n))
                cur.insertRow(MH.shp_safe_attrs(row, kinds) if dbf else row)
    return target.finish()


FC = make_stations(os.path.join(gdb, "stations"))
UTM = arcpy.SpatialReference(26912)
FC_UTM = make_stations(os.path.join(gdb, "stations_utm"), UTM)
T_DAY = make_table(os.path.join(gdb, "days"))
T_MON = make_table(os.path.join(gdb, "months"), False)
T_DBF = make_table(os.path.join(work, "days.dbf"))
T_CSV = make_table(os.path.join(work, "days.csv"))

st, notes = X.read_stations(FC)
check("stations read: IDs, places, elevations (NOAA's -999.9 is none), names",
      st.sids == SIDS and np.allclose(st.lon, LON) and np.allclose(st.lat, LAT) and np.isnan(st.elev[11])
      and np.allclose(st.elev[:11], ELEV[:11]) and notes["no_elev"] == 1 and st.names[2] == "Station 3"
      and notes["duplicates"] == [])
st_u, _n = X.read_stations(FC_UTM)
check("stations read from another coordinate system: brought to WGS 84 (within a meter or two of the datum)",
      max(float(X.geodesic_km(a, b, c, d)) for a, b, c, d in zip(st_u.lat, st_u.lon, LAT, LON)) < 0.003,
      max(float(X.geodesic_km(a, b, c, d)) for a, b, c, d in zip(st_u.lat, st_u.lon, LAT, LON)))
arcpy.management.MakeFeatureLayer(FC, "wss_some", "Station_ID NOT IN ('%s', '%s')" % (SIDS[1], SIDS[13]))
st_q, _n = X.read_stations("wss_some")
check("stations read: only those the layer shows (a definition query)",
      st_q.sids == [s for j, s in enumerate(SIDS) if j not in (1, 13)])
with arcpy.da.InsertCursor(FC_UTM, ["SHAPE@XY", "Station_ID"]) as cur:
    cur.insertRow([(440000.0, 3890000.0), SIDS[0]])
check("stations read: an ID on two points is said, and the first is used",
      X.read_stations(FC_UTM)[1]["duplicates"] == [SIDS[0]] and len(X.read_stations(FC_UTM)[0]) == N_ST)
arcpy.management.CreateFeatureclass(gdb, "polys", "POLYGON", spatial_reference=WGS)
raises("stations must be points", X.StationSummaryError, lambda: X.read_stations(os.path.join(gdb, "polys")),
       "must be points")
arcpy.management.CreateFeatureclass(gdb, "bare", "POINT", spatial_reference=WGS)
raises("stations need a Station_ID", X.StationSummaryError, lambda: X.read_stations(os.path.join(gdb, "bare")),
       "no field Station_ID")

# a station layer with a JOIN: its fields are named with their tables in front (stations.Station_ID,
# joinrows.Station_ID), a join kept to matching records hides stations, and a join of one row to many shows
# a station once for each row
JT = os.path.join(gdb, "joinrows")
arcpy.management.CreateTable(gdb, "joinrows")
arcpy.management.AddFields(JT, [["Station_ID", "TEXT", "", 11], ["Elev_m", "DOUBLE"], ["Val", "DOUBLE"]])
with arcpy.da.InsertCursor(JT, ["Station_ID", "Elev_m", "Val"]) as cur:
    for sid, val in ((SIDS[0], 1.0), (SIDS[0], 2.0), (SIDS[2], 3.0), (SIDS[5], 4.0)):
        cur.insertRow([sid, -5.0, val])
arcpy.management.MakeFeatureLayer(FC, "wss_join_some")
arcpy.management.AddJoin("wss_join_some", "Station_ID", JT, "Station_ID", "KEEP_COMMON")
arcpy.management.MakeFeatureLayer(FC, "wss_join_all")
arcpy.management.AddJoin("wss_join_all", "Station_ID", JT, "Station_ID", "KEEP_ALL")
own, was_joined = X.own_fields("wss_join_some")
check("a joined station layer: its own fields are found under their plain names, not the join table's",
      was_joined and own["station_id"].lower() == "stations.station_id" and own["elev_m"].lower() == "stations.elev_m"
      and "val" not in own and X.own_fields(FC) == ({f.name.lower(): f.name for f in arcpy.ListFields(FC)}, False),
      own)
check("a joined station layer is no problem in the dialog, and a warning says what a join can hide",
      X.stations_problem("wss_join_some") is None and X.stations_problem("wss_join_all") is None
      and "has a join" in str(X.stations_note("wss_join_some")) and X.stations_note(FC) is None
      and X.stations_note(os.path.join(gdb, "no_such_layer")) is None)
st_j, n_j = X.read_stations("wss_join_some")
check("a joined station layer, matching records only: the stations it shows, each once, with its own elevations",
      st_j.sids == [SIDS[0], SIDS[2], SIDS[5]] and n_j["joined"] and n_j["shown"] == 3 and n_j["in_class"] == N_ST
      and n_j["duplicates"] == [] and np.allclose(st_j.elev, [ELEV[0], ELEV[2], ELEV[5]])
      and st_j.names == ["Station 1", "Station 3", "Station 6"],
      (st_j.sids, n_j))
st_a, n_a = X.read_stations("wss_join_all")
check("a joined station layer, all records kept: every station, each once",
      st_a.sids == SIDS and n_a["joined"] and n_a["shown"] == N_ST and n_a["in_class"] == N_ST
      and n_a["duplicates"] == [] and notes.get("joined") is False and notes.get("shown") is None,
      (len(st_a), n_a))
msgs_j = Messages()
RJ = X.run("wss_join_some", T_DAY, os.path.join(gdb, "out_joined"), summary=X.S_MONTH, elements=["TMAX"],
           messages=msgs_j)
msgs_a = Messages()
X.run("wss_join_all", T_DAY, os.path.join(gdb, "out_joined_all"), summary=X.S_MONTH, elements=["TMAX"],
      messages=msgs_a)
arcpy.management.MakeFeatureLayer(FC, "wss_three", "Station_ID IN ('%s', '%s', '%s')" % (SIDS[0], SIDS[2], SIDS[5]))
X.run("wss_three", T_DAY, os.path.join(gdb, "out_three"), summary=X.S_MONTH, elements=["TMAX"])


def every_row(path):
    cols = [f.name for f in arcpy.ListFields(path) if f.type != "OID"]
    return cols, sorted((tuple(r) for r in arcpy.da.SearchCursor(path, cols)), key=repr)


joined_rows, three_rows = every_row(os.path.join(gdb, "out_joined")), every_row(os.path.join(gdb, "out_three"))
check("a run on a joined station layer: the same table as a run on those stations without the join, and the "
      "report says how many stations the join shows",
      len(joined_rows[1]) > 0 and joined_rows == three_rows
      and "3 of the %d points of its feature class" % N_ST in msgs_j.text("w")
      and "It shows all %d points" % N_ST in msgs_a.text() and "has a join" not in msgs_a.text("w"),
      (len(joined_rows[1]), len(three_rows[1]), msgs_j.text("w"), msgs_a.text()[:120]))
# the TABLE OF VALUES is not read with a join: the dialog and the run say that a join is in the way
arcpy.management.MakeTableView(T_DAY, "wss_days_joined")
arcpy.management.AddJoin("wss_days_joined", "Station_ID", JT, "Station_ID", "KEEP_ALL")
o_j = X.outline("wss_days_joined")
check("a table of values with a join: the dialog says a join is in the way, and what to do",
      o_j["step"] is None and "The table of values has a join" in str(o_j["why"])
      and " in place of " in str(o_j["why"]) and "Remove the join" in str(o_j["why"])
      and X.table_join_problem(T_DAY) is None and X.outline(T_DAY)["step"] is not None, o_j)
raises("a table of values with a join: the run says the same", X.StationSummaryError,
       lambda: X.read_table("wss_days_joined", st), "The table of values has a join")


def same_raw(a, b, tol=1e-9):
    return (a.step == b.step and a.dates == b.dates and sorted(a.values) == sorted(b.values)
            and all(np.allclose(a.values[c], b.values[c], atol=tol, equal_nan=True) for c in a.values))


# what the table holds: the values that failed NOAA's checks are in it (the run kept them) and named in QC_Flags
RAW_T = X.read_table(T_DAY, ST)
check("table of days read from a geodatabase: the values made here, the flagged ones left out and counted",
      same_raw(RAW_T, RAW) and RAW_T.failed == sum(len(f) for _v, f, _b in DAY_ROWS.values()) and RAW_T.failed > 5
      and np.array_equal(RAW_T.built, RAW.built) and RAW_T.unknown == [], (RAW_T.failed, sorted(RAW_T.values)))
# ... and ONLY a value that is there is counted as left out. The Weather Station Data tool leaves the cell of a
# failed value empty unless it is told to keep it; an empty cell of a whole-number column (DAPR) is read as -999
# and was counted (24 December 2026: "7 value(s) that failed NOAA's checks were left out" of a table with none).
T_QC = arcpy.management.CreateTable(gdb, "days_qc").getOutput(0)
arcpy.management.AddFields(T_QC, [["Station_ID", "TEXT", "", 20], ["Day", "DATE"], ["Source", "TEXT", "", 20],
                                  ["QC_Flags", "TEXT", "", 60], ["TMAX", "DOUBLE"], ["PRCP", "DOUBLE"],
                                  ["MDPR", "DOUBLE"], ["DAPR", "SHORT"]])
with arcpy.da.InsertCursor(T_QC, ["Station_ID", "Day", "Source", "QC_Flags", "TMAX", "PRCP", "MDPR", "DAPR"]) as _c:
    _d = datetime.datetime(2025, 1, 1)
    _c.insertRow([SIDS[0], _d, "GHCN-Daily", None, 10.0, 0.0, None, None])
    _c.insertRow([SIDS[0], _d + datetime.timedelta(1), "GHCN-Daily", "TMAX", None, 1.0, None, None])       # empty
    _c.insertRow([SIDS[0], _d + datetime.timedelta(2), "GHCN-Daily", "MDPR DAPR", 11.0, None, None, None])  # empty
    _c.insertRow([SIDS[0], _d + datetime.timedelta(3), "GHCN-Daily", "DAPR", 12.0, None, 5.0, None])        # empty
    _c.insertRow([SIDS[0], _d + datetime.timedelta(4), "GHCN-Daily", "TMAX", 99.0, 2.0, None, None])        # THERE
    _c.insertRow([SIDS[0], _d + datetime.timedelta(5), "GHCN-Daily", "MDPR DAPR", 13.0, None, 7.0, 3])      # THERE x 2
RAW_QC = X.read_table(T_QC, ST)
_j = SIDS.index(SIDS[0])
check("a failed value is counted only when it is in the table: 3 there, 4 empty cells that the flags name",
      RAW_QC.failed == 3, RAW_QC.failed)
check("... and the failed values that were there are left out, the others kept",
      [None if v != v else float(v) for v in RAW_QC.values["TMAX"][:6, _j]] == [10.0, None, 11.0, 12.0, None, 13.0]
      and ("DAPR" not in RAW_QC.values or not np.isfinite(RAW_QC.values["DAPR"][:6, _j]).any())
      and [None if v != v else float(v) for v in RAW_QC.values["MDPR"][:6, _j]] == [None, None, None, 5.0, None, None],
      (RAW_QC.values["TMAX"][:6, _j], sorted(RAW_QC.values), RAW_QC.values["MDPR"][:6, _j]))
# the Prcp_How column of a table of days is read, in a geodatabase and in a dBASE table (tracker entry 52)
for _kind in ("gdb", "dbf"):
    _path = (arcpy.management.CreateTable(gdb, "days_seam") if _kind == "gdb" else
             arcpy.management.CreateTable(work, "days_seam.dbf")).getOutput(0)
    arcpy.management.AddFields(_path, [["Station_ID", "TEXT", "", 20], ["Day", "DATE"], ["Source", "TEXT", "", 60],
                                       ["Prcp_How", "TEXT", "", 60], ["PRCP", "DOUBLE"]])
    with arcpy.da.InsertCursor(_path, ["Station_ID", "Day", "Source", "Prcp_How", "PRCP"]) as _c:
        _d = datetime.datetime(2025, 6, 1)
        for _i in range(30):
            _c.insertRow([SIDS[0], _d + datetime.timedelta(_i), "GHCN-Daily" if _i < 14 else W.SOURCE_HOURS,
                          "24-hour total, 17 h also in the day before" if _i == 14 else
                          ("24 hourly totals" if _i > 14 else (None if _kind == "gdb" else "")), 1.5])
    _raw = X.read_table(_path, ST)
    _mon = X.months_of_days(_raw)
    _j0 = SIDS.index(SIDS[0])
    check("seam: read from a table (%s): the one such day is found and the month's total is without it" % _kind,
          _raw.prcp_skip is not None and int(_raw.prcp_skip.sum()) == 1 and bool(_raw.prcp_skip[14, _j0])
          and abs(_mon.values["PRCP"][0, _j0] - 43.5) < 1e-9,
          (None if _raw.prcp_skip is None else int(_raw.prcp_skip.sum()), _mon.values["PRCP"][0, _j0]))
_slow = X._columns_slow(arcpy, _path, ["Station_ID", "Day", "Source", "Prcp_How", "PRCP"], X.DAILY,
                        {s: j for j, s in enumerate(SIDS)}, 2)
check("seam: ... and the reading a row at a time gives the same column of words",
      sum(1 for s_ in _slow[2]["Prcp_How"] if W.seam_left_out(s_)) == 1 and len(_slow[3]) == 1
      and abs(float(np.nansum(_slow[3][0])) - 45.0) < 1e-9, (list(_slow[2]), len(_slow[3])))
RAW_DBF = X.read_table(T_DBF, ST)
check("table of days read from a dBASE table, where no value is -999", same_raw(RAW_DBF, RAW)
      and np.array_equal(RAW_DBF.built, RAW.built), (sorted(RAW_DBF.values), sorted(RAW.values)))
RAW_CSV = X.read_table(T_CSV, ST)
check("table of days read from comma-separated text, where no value is an empty cell", same_raw(RAW_CSV, RAW)
      and np.array_equal(RAW_CSV.built, RAW.built), (sorted(RAW_CSV.values), RAW_CSV.dates[:1], RAW_CSV.rows))
check("table of months read", same_raw(X.read_table(T_MON, ST), RAW_M))
slow = X._columns_slow(arcpy, T_DAY, ["Station_ID", "Day", "Source", "QC_Flags", "TMAX"], X.DAILY,
                       {s: j for j, s in enumerate(SIDS)}, 2)
fast = X._columns_fast(arcpy, T_DAY, {f.name.lower(): f for f in arcpy.ListFields(T_DAY)},
                       ["Station_ID", "Day", "Source", "QC_Flags", "TMAX"], X.DAILY, {s: j for j, s in enumerate(SIDS)})
check("the table read a row at a time is the table read in one piece",
      np.array_equal(slow[0], fast[0]) and np.array_equal(slow[1], fast[1])
      and np.allclose(slow[3][0], fast[3][0], equal_nan=True)
      and [str(x or "") for x in slow[2]["QC_Flags"]] == [str(x or "") for x in fast[2]["QC_Flags"]])
arcpy.management.MakeTableView(T_DAY, "wss_rows", "Day >= timestamp '2019-01-01 00:00:00' AND Station_ID <> '%s'" % SIDS[2])
RAW_V = X.read_table("wss_rows", ST)
check("table read: only the rows the table shows (a definition query)", RAW_V.dates[0] == D(2019, 1, 1)
      and np.isnan(RAW_V.values["TMAX"][:, 2]).all() and np.isfinite(RAW_V.values["TMAX"][:, 0]).any())
RAW_R = X.read_table(T_DAY, st_q, D(2019, 2, 10), D(2019, 3, 20))
check("table read: rows of stations that are not among the points, and of other dates, are counted and left out",
      RAW_R.dates[0] == D(2019, 2, 10) and RAW_R.dates[-1] == D(2019, 3, 20) and RAW_R.other > 1500
      and RAW_R.outside > 10000 and len(RAW_R.sids) == N_ST - 2, (RAW_R.other, RAW_R.outside))
arcpy.management.CreateTable(gdb, "hours")
arcpy.management.AddFields(os.path.join(gdb, "hours"), [["Station_ID", "TEXT", "", 11], ["Time_UTC", "DATE"],
                                                        ["Hour_UTC", "SHORT"], ["TEMP", "DOUBLE"]])
raises("a table of hours is refused, with what to do", X.StationSummaryError,
       lambda: X.read_table(os.path.join(gdb, "hours"), ST), "time step set to")
raises("another table is refused", X.StationSummaryError, lambda: X.read_table(FC, ST), "no column Day")
o = X.outline(T_DAY)
check("the dialog's look at a table: days, with its elements; and what it lists",
      o["step"] == X.DAILY and o["why"] is None and set(CODES) == set(o["codes"])
      and X.element_choices(o["codes"], X.DAILY, X.S_MONTH)[:3] == [
          "TMAX: Highest temperature of the day (degrees C)", "TMIN: Lowest temperature of the day (degrees C)",
          "TAVG: Mean temperature (degrees C)"]
      and "FMTM" not in " ".join(X.element_choices(o["codes"], X.DAILY, X.S_MONTH))
      and any(c.startswith("FMTM") for c in X.element_choices(o["codes"], X.DAILY, X.S_EACH))
      and X.outline(T_MON)["step"] == X.MONTHLY and X.outline(os.path.join(gdb, "hours"))["why"] == X.HOURLY_REFUSED
      and X.outline(os.path.join(gdb, "nothing_here"))["step"] is None,
      (o, X.element_choices(o["codes"], X.DAILY, X.S_MONTH)[:3]))
check("the dialog's list for a table of months is that of the table of days",
      X.element_choices(X.outline(T_MON)["codes"], X.MONTHLY, X.S_YEAR)
      == X.element_choices(o["codes"], X.DAILY, X.S_YEAR), X.element_choices(X.outline(T_MON)["codes"], X.MONTHLY, X.S_YEAR))
check("the elements a count of days can be taken of", [c.split(":")[0] for c in X.countable(o["codes"])]
      == ["TMAX", "TMIN", "PRCP", "SNOW", "SNWD", "ASTP", "AWND", "WSFG"], X.countable(o["codes"]))

# --- the points and their elevations
PT_FC = os.path.join(gdb, "pts")
arcpy.management.CreateFeatureclass(gdb, "pts", "POINT", spatial_reference=WGS)
arcpy.management.AddFields(PT_FC, [["Site", "TEXT", "", 20], ["Elev_ft", "DOUBLE"], ["Words", "TEXT", "", 10]])
with arcpy.da.InsertCursor(PT_FC, ["SHAPE@XY", "Site", "Elev_ft"]) as cur:
    for p in PTS:
        cur.insertRow([(p[1], p[2]), p[4], None if p[3] is None else p[3] / 0.3048])
po, pn = X.read_points(PT_FC, "Site", X.E_FIELD, "Elev_ft", None, X.U_FT)
check("points read: places, the user's field, elevations from a field in feet",
      np.allclose(po.lon, PO.lon) and np.allclose(po.lat, PO.lat) and po.idents == ["a", "b", "c", "d", "e"]
      and np.allclose(po.elev[[0, 1, 3, 4]], PO.elev[[0, 1, 3, 4]]) and np.isnan(po.elev[2])
      and pn["elevation"] == "the field Elev_ft (feet)", (po.elev, pn))
check("points read without elevations", np.isnan(X.read_points(PT_FC)[0].elev).all())
raises("a field of elevations needs its units", X.StationSummaryError,
       lambda: X.read_points(PT_FC, None, X.E_FIELD, "Elev_ft"), "Choose the units")
raises("a field of elevations must hold numbers", X.StationSummaryError,
       lambda: X.read_points(PT_FC, None, X.E_FIELD, "Words", None, X.U_M), "does not hold numbers")
raises("points with no Z values", X.StationSummaryError,
       lambda: X.read_points(PT_FC, None, X.E_Z, None, None, X.U_M), "no Z values")
raises("polygons are refused, with what to do", X.StationSummaryError,
       lambda: X.read_points(os.path.join(gdb, "polys")), "points that stand for them")
check("units: meters, feet, US survey feet", X.unit_factor("Meters") == 1.0 and X.unit_factor("feet") == 0.3048
      and near(X.unit_factor(X.U_FTUS), 0.3048006096, 1e-9) and X.unit_factor("cubits") is None)
check("vertical units of a coordinate system: said when it has one",
      X._vertical(arcpy.SpatialReference(26912, 5703)) == (1.0, "Meter")
      and X._vertical(arcpy.SpatialReference(26912)) == (None, None)
      and near(X._vertical(arcpy.SpatialReference(26912, 6360))[0], 0.3048006096, 1e-9))
ZFT = arcpy.SpatialReference(4326, 6360)
arcpy.management.CreateFeatureclass(gdb, "pts_z", "POINT", spatial_reference=ZFT, has_z="ENABLED")
with arcpy.da.InsertCursor(os.path.join(gdb, "pts_z"), ["SHAPE@"]) as cur:
    for p in PTS[:2]:
        cur.insertRow([arcpy.PointGeometry(arcpy.Point(p[1], p[2], p[3] / 0.3048006096), ZFT, True)])
pz, pzn = X.read_points(os.path.join(gdb, "pts_z"), None, X.E_Z)
check("elevations from Z values: the units are those of the vertical coordinate system, with none asked for",
      np.allclose(pz.elev, [2150.0, 1800.0], atol=1e-4) and "vertical coordinate system" in pzn["elevation"],
      (pz.elev, pzn))
# a raster that is a plane, so that the interpolation between cell centers is exact
from osgeo import gdal, osr  # noqa: E402

gdal.UseExceptions()

TIF = os.path.join(work, "dem.tif")
X0, Y0, CELL, NX, NY = 380000.0, 3960000.0, 250.0, 420, 420


def plane(x, y):
    return 1500.0 + 0.004 * (x - X0) + 0.003 * (Y0 - y)


ds = gdal.GetDriverByName("GTiff").Create(TIF, NX, NY, 1, gdal.GDT_Float32)
ds.SetGeoTransform((X0, CELL, 0, Y0, 0, -CELL))
srs = osr.SpatialReference()
srs.ImportFromEPSG(26912)
ds.SetProjection(srs.ExportToWkt())
xs = X0 + (np.arange(NX) + 0.5) * CELL
ys = Y0 - (np.arange(NY) + 0.5) * CELL
grid = plane(xs[None, :], ys[:, None]).astype("float32")
utm_pts = [arcpy.PointGeometry(arcpy.Point(p[1], p[2]), WGS).projectAs(UTM).firstPoint for p in PTS]
hole_c, hole_r = int((utm_pts[1].X - X0) // CELL), int((Y0 - utm_pts[1].Y) // CELL)
grid[hole_r, hole_c + 1] = -9999.0               # a cell with no value beside the second point's cell
band = ds.GetRasterBand(1)
band.SetNoDataValue(-9999.0)
band.WriteArray(grid)
band.FlushCache()
band = None
ds = None
pr, prn = X.read_points(PT_FC, None, X.E_RASTER, None, TIF, X.U_M)
check("elevations from a raster: interpolated between the four cell centers (a plane is returned exactly); a "
      "point off the raster has none",
      near(pr.elev[0], plane(utm_pts[0].X, utm_pts[0].Y), 0.05) and near(pr.elev[2], plane(utm_pts[2].X, utm_pts[2].Y), 0.05)
      and np.isnan(pr.elev[3]) and prn["elevation"] == "the raster dem (meters)",
      (pr.elev, plane(utm_pts[0].X, utm_pts[0].Y), prn))
check("elevations from a raster: beside a cell with no value, the value of the point's own cell",
      near(pr.elev[1], float(plane(xs[hole_c], ys[hole_r])), 0.01) or near(pr.elev[1], plane(utm_pts[1].X, utm_pts[1].Y), 0.05),
      (pr.elev[1], float(plane(xs[hole_c], ys[hole_r]))))
check("elevations from a raster in feet", np.allclose(X.read_points(PT_FC, None, X.E_RASTER, None, TIF, X.U_FT)[0].elev[:3],
                                                     pr.elev[:3] * 0.3048, atol=1e-6))
raises("a raster with no vertical units needs them", X.StationSummaryError,
       lambda: X.read_points(PT_FC, None, X.E_RASTER, None, TIF), "Choose the units")
arcpy.management.CopyRaster(TIF, os.path.join(gdb, "dem_gdb"))
pg, _n = X.read_points(PT_FC, None, X.E_RASTER, None, os.path.join(gdb, "dem_gdb"), X.U_M)
check("elevations from a raster in a geodatabase are those of the file", np.allclose(pg.elev, pr.elev, atol=1e-3,
                                                                                   equal_nan=True), (pg.elev, pr.elev))

# ===========================================================================================================
#  9. the run: tables written
# ===========================================================================================================
def table_rows(path):
    names_ = [f.name for f in arcpy.ListFields(path) if f.type not in ("OID",)]
    return names_, [dict(zip(names_, r)) for r in arcpy.da.SearchCursor(path, names_)]


msgs = Messages()
out = os.path.join(gdb, "out_long")
acc_t = os.path.join(gdb, "out_accuracy")
R = X.run(FC, T_DAY, out, in_points=PT_FC, id_field="Site", summary=X.S_YEAR, max_km=KM, adjust=True,
          elev_source=X.E_FIELD, elev_field="Elev_ft", elev_units=X.U_FT, day_counts=COUNTS, out_accuracy=acc_t,
          messages=msgs, stations_name="stations", points_name="pts", values_name="days")
names_, rows = table_rows(out)
want_names = ["Feat_OID", "Site", "Period", "Start_Date", "End_Date", "Year", "N_Months", "TMAX", "TMAX_Mis",
              "TMAX_N", "TMAX_IDs", "TMAX_kmNr", "TMAX_kmAv", "TMAX_kmMx", "TMAX_dz", "EMXT", "TMIN", "TMIN_Mis"]
check("the table at points: its columns, in order; the period's highest temperature has TMAX's companions",
      names_[:18] == want_names and "EMXT_N" not in names_ and "EMXP_N" in names_ and "Hot" in names_
      and "D1_Mis" in names_ and "D1_dz" in names_ and "D3_N" in names_ and "D3_dz" not in names_
      and "WDFG" not in names_, names_)
by = {(r["Feat_OID"], r["Period"]): r for r in rows}
check("the table at points: a row for each point and year that has a value; the point with no station has no "
      "row; the point with no elevation has rows, without temperatures",
      len(rows) == 12 and (4, "2019") not in by and by[(3, "2019")]["TMAX"] is None
      and by[(3, "2019")]["PRCP"] is not None and by[(1, "2019")]["Site"] == "a", len(rows))
r19 = by[(1, "2019")]
check("the table at points: the values are the run's, rounded; the dates of the period",
      near(r19["TMAX"], round(float(res_p.values["TMAX"][1, 0]), 2), 1e-9) and near(r19["Hot"], round(float(
          res_p.values["Hot"][1, 0]), 2), 1e-9) and r19["Start_Date"] == datetime.datetime(2019, 1, 1)
      and r19["End_Date"] == datetime.datetime(2019, 12, 31) and r19["Year"] == 2019 and r19["N_Months"] == 12,
      (r19["TMAX"], res_p.values["TMAX"][1, 0]))
use = plain(SV["TMAX"][1], NB.idx[0], NB.km[0], 5, 2.0, rate=7.0, zp=2150.0)[1]
check("the table at points: the stations used, comma-separated and nearest first, with their distances",
      r19["TMAX_IDs"] == ",".join(SIDS[u[0]] for u in use) and r19["TMAX_N"] == 5
      and near(r19["TMAX_kmNr"], round(use[0][1], 3), 1e-9) and near(r19["TMAX_kmMx"], round(use[-1][1], 3), 1e-9)
      and near(r19["TMAX_kmAv"], round(sum(u[1] for u in use) / 5, 3), 1e-9) and r19["TMAX_dz"] is not None,
      (r19["TMAX_IDs"], use))
idx = [i.fields[0].name for i in arcpy.ListIndexes(out)]
check("the table at points: indexes on the columns that name the points", "Feat_OID" in idx and "Site" in idx, idx)
md = arcpy.metadata.Metadata(out)
check("the table's metadata: how the numbers were made, the accuracy test, the rate, the columns, the references",
      "Global Summary of the Month" in (md.description or "") and "Accuracy test" in md.description
      and "TMAX_IDs" in md.description and "Thornton" in md.description and "ESTIMATES" in md.description
      and "estimated for the points of pts" in (md.summary or "") and (md.credits or "").startswith("NOAA"),
      (md.summary, (md.description or "")[:200]))
text = msgs.text()
check("the run's messages: what was read, the warnings, the accuracy test, the rate, what was written",
      "Station points: 14 station(s) of stations." in text and "Table of values: a table of days (days);" in text
      and "Points: 5 point(s) of pts." in text and "Elevations of the points: the field Elev_ft (feet)." in text
      and "Accuracy test (leave-one-out" in text and "The rate that the run's own stations imply" in text
      and "Wrote " in text and "value(s) that failed NOAA's checks" in text
      and "WDFG is given at the stations only" in text, text[:600])
warn_text = msgs.text("w")
check("the run's warnings: a point with no station within the distance, and a point with no elevation, by "
      "object ID", "1 point(s) have no station within 60 km and have no row in the table: object ID(s) 4." in warn_text
      and "1 point(s) have no elevation (the field Elev_ft (feet))" in warn_text and "object ID(s) 3." in warn_text,
      warn_text)
an, arows = table_rows(acc_t)
ab = {(r["Station_ID"], r["Element"]): r for r in arows}
check("the table of the accuracy test: a row for each station and column tested, with the run's numbers; "
      "indexed by Station_ID; with metadata",
      an == ["Station_ID", "Element", "Descript", "N_Tested", "MAE", "Bias", "RMSE", "Mean_Rec", "Not_Est"]
      and near(ab[(SIDS[0], "TMAX")]["MAE"], round(float(R.accuracy.by_station["TMAX"]["mae"][0]), 3), 1e-9)
      and ab[(SIDS[12], "PRCP")]["N_Tested"] == 0 and ab[(SIDS[12], "PRCP")]["Not_Est"] == 3
      and ab[(SIDS[12], "PRCP")]["MAE"] is None and (SIDS[5], "TMAX") not in ab and ab[(SIDS[0], "AWDR")]["Bias"] is None
      and "Station_ID" in [i.fields[0].name for i in arcpy.ListIndexes(acc_t)]
      and "accuracy test" in (arcpy.metadata.Metadata(acc_t).summary or "").lower() and R.accuracy_table == acc_t,
      (an, len(arows)))
check("the run's charts: a line for each column but the direction, split by the user's field",
      R.no_charts is None and len(R.charts) == len(R.cols) - 1 and R.charts[0]["kind"] == "line"
      and R.charts[0]["x"] == "Start_Date" and R.charts[0]["split"] == "Site" and R.charts[0]["y"] == ["TMAX"]
      and R.charts[0]["interval"] == ("YEARS", 1), R.charts[:1])

# --- the stations themselves
msgs = Messages()
out_s = os.path.join(gdb, "out_stations")
RS = X.run(FC, T_DAY, out_s, summary=X.S_MONTH, elements=["TMAX", "PRCP", "WSFG"], messages=msgs)
ns, rows_s = table_rows(out_s)
bs = {(r["Station_ID"], r["Period"]): r for r in rows_s}
check("the table of the stations themselves: Station_ID, the period, each element with its days missing, the "
      "direction beside its speed; no accuracy test",
      ns == ["Station_ID", "Period", "Start_Date", "End_Date", "Year", "N_Months", "TMAX", "TMAX_Mis", "EMXT",
             "PRCP", "PRCP_Mis", "EMXP", "WSFG", "WSFG_Mis", "WDFG"]
      and "Accuracy test" not in msgs.text() and RS.accuracy is None, ns)
tm = TRUE_MONTH[(SIDS[0], D(2019, 7, 1))]
r_ = bs[(SIDS[0], "2019-07")]
check("the table of the stations: a month's values are the Weather Station Data tool's",
      near(r_["TMAX"], tm.values["TMAX"], 1e-9) and r_["TMAX_Mis"] == tm.missing["TMAX"]
      and near(r_["PRCP"], tm.values["PRCP"], 1e-9) and near(r_["EMXT"], tm.values["EMXT"], 1e-9)
      and near(r_["WDFG"], tm.values["WDFG"], 1e-9) and r_["N_Months"] == 1, (r_, tm.values))
# a month in which the station with many days without a highest temperature has none for the month
GAP = next(m for m in MONTHS if "TMAX" not in TRUE_MONTH[(SIDS[6], m)].values and "PRCP" in TRUE_MONTH[(SIDS[6], m)].values)
check("the table of the stations: a month with no value of any element has no row; a station that does not "
      "record an element has Null for it and for its days missing; a month with too many days missing has Null, "
      "and its days missing say why",
      (SIDS[3], "2018-03") not in bs and (SIDS[4], "2019-03") not in bs and (SIDS[5], "2019-03") in bs
      and bs[(SIDS[5], "2019-03")]["TMAX"] is None and bs[(SIDS[5], "2019-03")]["TMAX_Mis"] is None
      and bs[(SIDS[5], "2019-03")]["PRCP"] is not None and bs[(SIDS[6], GAP.strftime("%Y-%m"))]["TMAX"] is None
      and bs[(SIDS[6], GAP.strftime("%Y-%m"))]["TMAX_Mis"] == TRUE_MONTH[(SIDS[6], GAP)].missing["TMAX"] > 5
      and bs[(SIDS[6], GAP.strftime("%Y-%m"))]["PRCP"] is not None
      and "has a row for a period only when" in msgs.text(),
      (bs.get((SIDS[5], "2019-03")), bs.get((SIDS[6], GAP.strftime("%Y-%m")))))
titles_ = {c_["code"]: c_["title"] for c_ in RS.charts}
check("the table of the stations: indexed by Station_ID; charts are means of the stations (more than ten)",
      "Station_ID" in [i.fields[0].name for i in arcpy.ListIndexes(out_s)] and RS.charts[0]["split"] is None
      and titles_["PRCP"].endswith("by month (mean of 14 stations)"), titles_)
# Jeff's Wyoming run, 19 December 2026: "Days with: Glaze or rime by month (mean of 32 stations)" showed 0.33 and
# 0.67 of a day, because 3 of the 32 stations record it and the chart is the mean of those 3.
with_tmax = int(np.isfinite(RS.values["TMAX"]).any(axis=0).sum())
check("a chart of the mean of the stations says how many of them have values of its element: the rain gauge has "
      "no highest temperature and no gust, so those are means of 13 of the 14",
      with_tmax == 13 and titles_["TMAX"].endswith("by month (mean of the 13 of 14 stations with values)")
      and titles_["WSFG"].endswith("by month (mean of the 13 of 14 stations with values)"), titles_)
msgs_t = Messages()
RT = X.run(FC, T_DAY, os.path.join(gdb, "out_stations_tmax"), summary=X.S_MONTH, elements=["TMAX"], messages=msgs_t)
check("a station that has rows but no value of the elements chosen has no row, and the run names it and counts "
      "the stations that have rows",
      "row(s) for 13 of 14 station(s)" in msgs_t.text()
      and ("1 station(s) have rows in the table of values but no value of the elements chosen in any period (a month "
           "with too many days missing has no value), so they have no row: " + SIDS[5] + ".") in msgs_t.text()
      and "row(s) for 14 station(s)" in msgs.text() and "but no value of the elements chosen" not in msgs.text(),
      [l for l in msgs_t.text().splitlines() if "station(s)" in l])
# THE PERIODS A RUN SAYS IT WROTE ARE THE PERIODS THAT HOLD A VALUE (Jeff, 24 December 2026: his table's days
# ended on the 17th of a month, the run said "24 period(s)" and the table had 23). A month that the last day
# cuts short is in the dates and has no value: it is not counted, and it is named.
check("a run whose days fill every month counts them all and names no empty period",
      "and 36 period(s)" in msgs_t.text() and "more period(s) of the dates" not in msgs_t.text(),
      [l for l in msgs_t.text().splitlines() if "period(s)" in l])
msgs_cut = Messages()
out_cut = os.path.join(gdb, "out_cut_short")
RCUT = X.run(FC, T_DAY, out_cut, summary=X.S_MONTH, elements=["TMAX"], date_to=D(2020, 12, 10), messages=msgs_cut)
cut_periods = sorted(set(r[0] for r in arcpy.da.SearchCursor(out_cut, ["Period"])))
check("a run whose last month is cut short: the table has 35 months, and the run says 35, not 36",
      len(cut_periods) == 35 and cut_periods[-1] == "2020-11" and "and 35 period(s)" in msgs_cut.text()
      and "36 period(s)" not in msgs_cut.text(), (len(cut_periods), [l for l in msgs_cut.text().splitlines() if "period(s)" in l]))
check("... and it names the month that has no row, with the reason",
      ("1 more period(s) of the dates have no value of any element chosen at any station (a month with too many "
       "days missing has no value), so they have no row: 2020-12.") in msgs_cut.text(),
      [l for l in msgs_cut.text().splitlines() if "more period(s)" in l])
check("... and X.periods_with_values says which", list(X.periods_with_values(RCUT)) == [True] * 35 + [False]
      and len(RCUT.rows) == 36, list(X.periods_with_values(RCUT))[-3:])
md_cut = arcpy.metadata.Metadata(out_cut).summary or ""
check("... and the table's metadata gives the months it holds", "35 periods (2018-01 to 2020-11)" in md_cut, md_cut)
msgs_cw = Messages()
out_cw = os.path.join(gdb, "out_cut_short_wide")
X.run(FC, T_DAY, out_cw, summary=X.S_MONTH, elements=["TMAX"], date_to=D(2020, 12, 10), layout=X.L_WIDE,
      messages=msgs_cw)
check("... and with a row for each feature the month's columns are there and empty, and the run says so",
      "and 35 period(s)" in msgs_cw.text() and "so their columns are empty: 2020-12." in msgs_cw.text()
      and any(f.name.endswith("2020_12") for f in arcpy.ListFields(out_cw))
      and all(r[0] is None for r in arcpy.da.SearchCursor(
          out_cw, [next(f.name for f in arcpy.ListFields(out_cw) if f.name.endswith("2020_12"))])),
      ([l for l in msgs_cw.text().splitlines() if "period(s)" in l],
       [f.name for f in arcpy.ListFields(out_cw)][-4:]))
one_ = X.raw_from_rows(X.MONTHLY, ["A", "B", "C"], [
    ("A", D(2020, 1, 1), {"PRCP": 5.0, "PRCP_Mis": 0.0}, False), ("B", D(2020, 1, 1), {"PRCP_Mis": 31.0}, False)])
check("a station whose months hold only their days missing has no value: it is named with those that have no row",
      one_.silent() == ["B", "C"], one_.silent())

# --- across the years, the other table format, the other kinds of table
out_y = os.path.join(gdb, "out_years")
RY = X.run(FC, T_MON, out_y, summary=X.S_SEASON, across_years=True, elements=["TMAX", "AWDR"], keep_incomplete=True)
ny, rows_y = table_rows(out_y)
check("across the years, from the table of months: the seasons, each element with its lowest and highest year, "
      "the spread and the years counted; a direction has only its mean and its years",
      ny == ["Station_ID", "Period", "Period_No", "First_Year", "Last_Year", "N_Years", "TMAX", "TMAX_ylo",
             "TMAX_yhi", "TMAX_ysd", "TMAX_yn", "TMAX_yinc", "EMXT", "EMXT_ylo", "EMXT_yhi", "EMXT_ysd", "EMXT_yn",
             "EMXT_yinc", "AWDR", "AWDR_yn", "AWDR_yinc"]
      and len(rows_y) == 4 * 13 and RY.charts[0]["kind"] == "bar", (ny, len(rows_y)))
inc_y = {(r["Station_ID"], r["Period"]): r for r in rows_y}
check("across the years with periods that lack months kept: the years averaged that lack months are a column. "
      "The first station's December-to-February is averaged from 4 years, of which the 2 that the table's dates "
      "cut (January and February 2018; December 2020) lack months; its other seasons have none",
      [(r["TMAX_yn"], r["TMAX_yinc"]) for r in rows_y if r["Station_ID"] == SIDS[0]]
      == [(4, 2), (3, 0), (3, 0), (3, 0)]
      and all(r["TMAX_yinc"] <= r["TMAX_yn"] for r in rows_y if r["TMAX_yn"] is not None),
      [(r["Period"], r["TMAX_yn"], r["TMAX_yinc"]) for r in rows_y if r["Station_ID"] == SIDS[0]])
out_w = os.path.join(gdb, "out_wide")
RW = X.run(FC, T_DAY, out_w, in_points=PT_FC, summary=X.S_YEAR, max_km=KM, layout=X.L_WIDE, elements=["TMAX", "PRCP"])
nw, rows_w = table_rows(out_w)
check("a row for each point, a column for each element and year: every point has a row; no charts, and why",
      nw == ["Feat_OID", "TMAX_2018", "TMAX_2019", "TMAX_2020", "EMXT_2018", "EMXT_2019", "EMXT_2020", "PRCP_2018",
             "PRCP_2019", "PRCP_2020", "EMXP_2018", "EMXP_2019", "EMXP_2020"] and len(rows_w) == 5
      and rows_w[3]["TMAX_2019"] is None and RW.charts == [] and RW.no_charts == X.NO_CHART_WIDE
      and near(rows_w[0]["PRCP_2019"], round(float(X.summarize(RAW, ST, PO, summary=X.S_YEAR, max_km=KM, elements=[
          "PRCP"], accuracy=False).values["PRCP"][1, 0]), 2), 1e-9), nw)
out_d = os.path.join(work, "out_stations.dbf")
msgs = Messages()
RD = X.run(FC, T_DBF, out_d, in_points=PT_FC, id_field="Site", summary=X.S_YEAR, max_km=KM, adjust=True,
           elev_source=X.E_FIELD, elev_field="Elev_ft", elev_units=X.U_FT, day_counts=COUNTS, messages=msgs,
           out_accuracy=os.path.join(work, "acc"))
nd, rows_d = table_rows(out_d)
bd = {(r["Feat_OID"], r["Period"]): r for r in rows_d}
check("a dBASE table, from a dBASE table of days: names of ten letters at most, -999 where there is no value, "
      "the same numbers", all(len(n) <= 10 for n in nd) and "TMAX_kmNr" in nd and "D1_MoMis" not in nd
      and bd[(3, "2019")]["TMAX"] == -999 and near(bd[(1, "2019")]["TMAX"], r19["TMAX"], 1e-9)
      and bd[(1, "2019")]["TMAX_IDs"] == r19["TMAX_IDs"] and "-999" in msgs.text()
      and os.path.isfile(os.path.join(work, "acc.dbf")) and RD.charts == [] and "dBASE" in RD.no_charts, nd)

# --- the NAME OF A COUNT is the user's (Jeff, 24 December 2026: "allow longer user-specified field names when
#     the workspace supports them, and only block when the workspace can't"): a geodatabase table, a memory
#     table and a .csv take it whole; a dBASE table keeps ten letters, so there alone a longer name is refused
LONG_COUNTS = [["TMAX", "at or above", 25, "Days_TMAX_GTE_25"], ["TMIN", "at or below", 0, ""],
               ["PRCP", "at or above", 5, "Days_Precip_GTE_5"]]


def name_problem(out_, layout_=X.L_LONG, spec=None):
    return X.count_names_problem(LONG_COUNTS if spec is None else spec, out_, layout_)


check("a long name of a count is taken by a geodatabase table, a memory table and a .csv file, in both table "
      "formats; by a dBASE table with a row for each feature (its columns are named from D1); and nothing is "
      "said of a workspace that is not there, a model variable, or no table",
      all(name_problem(o_, l_) is None for o_, l_ in (
          (os.path.join(gdb, "x"), X.L_LONG), (os.path.join(gdb, "x"), X.L_WIDE), ("memory\\x", X.L_LONG),
          (os.path.join(work, "x.csv"), X.L_LONG), (os.path.join(work, "x.dbf"), X.L_WIDE),
          (os.path.join(work, "nothere.gdb", "x"), X.L_LONG), ("%scratchGDB%\\x", X.L_LONG), ("", X.L_LONG))))
why_dbf = name_problem(os.path.join(work, "x.dbf")) or ""
check("a dBASE table with a row for each feature and period refuses it: the count's number, the name, its "
      "length and both limits; the same for a table in a folder with no extension, and as text",
      all(t in why_dbf for t in ("Count of days 1", "Days_TMAX_GTE_25", "16 characters", "keeps 10", "up to 64 characters"))
      and name_problem(os.path.join(work, "x")) == why_dbf
      and "Count of days 1" in (name_problem(os.path.join(work, "x.dbf"), X.L_LONG,
                                             "TMAX 'at or above' 25 Days_TMAX_GTE_25") or ""), why_dbf)
check("a short name is taken by a dBASE table as before",
      name_problem(os.path.join(work, "x.dbf"), X.L_LONG, COUNTS) is None)
check("a word that a geodatabase keeps for itself is refused as a name, with what ArcGIS would make of it",
      "Order_" in (name_problem(os.path.join(gdb, "x"), X.L_LONG, [["TMAX", "at or above", 1, "Order"]]) or ""))
raises("a run to a dBASE table refuses the long name before it reads anything", X.StationSummaryError,
       lambda: X.run(FC, T_DAY, os.path.join(work, "long_names.dbf"), summary=X.S_YEAR, day_counts=LONG_COUNTS),
       "keeps 10")
check("and leaves no table behind", not os.path.exists(os.path.join(work, "long_names.dbf")))
out_ln, acc_ln = os.path.join(gdb, "out_long_names"), os.path.join(work, "acc_long_names.dbf")
X.run(FC, T_DAY, out_ln, in_points=PT_FC, id_field="Site", summary=X.S_YEAR, max_km=KM, adjust=True,
      elev_source=X.E_FIELD, elev_field="Elev_ft", elev_units=X.U_FT, day_counts=LONG_COUNTS, out_accuracy=acc_ln)
nl, rows_l = table_rows(out_ln)
_n0, rows_0 = table_rows(os.path.join(gdb, "out_long"))
b0 = {(r["Feat_OID"], r["Period"]): r for r in rows_0}
check("a run to a geodatabase table writes the long names; their companions keep the short stems D1, D3; the "
      "counts are those of the same run with short names",
      "Days_TMAX_GTE_25" in nl and "Days_Precip_GTE_5" in nl and "Days_2" in nl and "D1_Mis" in nl
      and "D3_N" in nl and len(rows_l) == len(rows_0) > 0
      and all(near(r["Days_TMAX_GTE_25"], b0[(r["Feat_OID"], r["Period"])]["Hot"], 1e-12)
              and near(r["Days_Precip_GTE_5"], b0[(r["Feat_OID"], r["Period"])]["Wet"], 1e-12) for r in rows_l), nl)
_na, rows_a = table_rows(acc_ln)
check("the accuracy test's table, a dBASE table here, holds the long name whole in its Element column",
      {"Days_TMAX_GTE_25", "Days_Precip_GTE_5"} <= set(str(r["Element"]).strip() for r in rows_a),
      sorted(set(str(r["Element"]).strip() for r in rows_a)))
out_lw = os.path.join(gdb, "out_long_names_wide")
X.run(FC, T_DAY, out_lw, summary=X.S_YEAR, layout=X.L_WIDE, day_counts=LONG_COUNTS)
nw, _rw = table_rows(out_lw)
check("with a row for each feature, a geodatabase table's columns begin with the long name",
      any(n.startswith("Days_TMAX_GTE_25_") for n in nw) and any(n.startswith("Days_Precip_GTE_5_") for n in nw), nw)
out_dw = os.path.join(work, "long_names_wide.dbf")
msgs_dw = Messages()
X.run(FC, T_DAY, out_dw, summary=X.S_YEAR, layout=X.L_WIDE, day_counts=LONG_COUNTS, messages=msgs_dw)
ndw, _rdw = table_rows(out_dw)
check("and a dBASE table's are named from D1, D2, D3, ten letters at most",
      all(len(n) <= 10 for n in ndw) and all(any(n.startswith(d_) for n in ndw) for d_ in ("D1", "D2", "D3")), ndw)
msgs_lw = Messages()
X.run(FC, T_DAY, os.path.join(gdb, "out_long_names_wide2"), summary=X.S_YEAR, layout=X.L_WIDE,
      day_counts=LONG_COUNTS, messages=msgs_lw)
check("... and the run says which column is which, since the names given are no columns of that table; a "
      "geodatabase table, which has the names, needs no such line",
      "the counts of days are named for their order" in msgs_dw.text()
      and "D1 is Days_TMAX_GTE_25 (" in msgs_dw.text() and "D2 is Days_2 (" in msgs_dw.text()
      and "D3 is Days_Precip_GTE_5 (" in msgs_dw.text() and "named for their order" not in msgs_lw.text()
      and "this table format has not" in msgs_lw.text()
      and "the column whose name ends in _Mis gives them" not in msgs_lw.text(),
      [l for l in msgs_dw.text().splitlines() if "D1" in l])
out_lc = os.path.join(work, "long_names.csv")
X.run(FC, T_DAY, out_lc, summary=X.S_YEAR, day_counts=LONG_COUNTS)
with open(out_lc, encoding="utf-8-sig") as fh:
    head_lc = fh.readline()
check("a .csv file has the long names in its first line",
      "Days_TMAX_GTE_25" in head_lc and "Days_Precip_GTE_5" in head_lc, head_lc)

# --- points WITH A JOIN (Jeff, 23 December 2026): a field is taken as the layer has it (pts.Site, which is what
#     the dialog's list gives) or by its plain name; a point that a join of one row to many shows once for each
#     row is read once; the copied column takes the field's own name
PJT = os.path.join(gdb, "pt_notes")
arcpy.management.CreateTable(gdb, "pt_notes")
arcpy.management.AddFields(PJT, [["Site", "TEXT", "", 20], ["Elev_ft", "DOUBLE"], ["Visit", "TEXT", "", 10]])
with arcpy.da.InsertCursor(PJT, ["Site", "Elev_ft", "Visit"]) as cur:
    for r in (("a", -1.0, "v1"), ("a", -2.0, "v2"), ("b", -3.0, "v1"), ("c", -4.0, "v1"), ("d", -5.0, "v1"),
              ("e", -6.0, "v1")):
        cur.insertRow(r)
arcpy.management.MakeFeatureLayer(PT_FC, "wss_pts_join")
arcpy.management.AddJoin("wss_pts_join", "Site", PJT, "Site", "KEEP_ALL")
shown_oids = [r[0] for r in arcpy.da.SearchCursor("wss_pts_join", ["OID@"])]
pj, pjn = X.read_points("wss_pts_join", "pts.Site", X.E_FIELD, "pts.Elev_ft", None, X.U_FT)
pp, _n = X.read_points("wss_pts_join", "Site", X.E_FIELD, "Elev_ft", None, X.U_FT)
check("points with a join: each point once, though the join shows one of them twice; the layer's own fields "
      "by the names the layer has and by their plain names (never the joined table's of the same name)",
      len(shown_oids) == 6 and len(set(shown_oids)) == 5 and pj.oids == po.oids and pj.idents == po.idents
      and np.allclose(pj.elev, po.elev, equal_nan=True) and pp.oids == po.oids and pp.idents == po.idents
      and np.allclose(pp.elev, po.elev, equal_nan=True) and pjn["joined"] and not pn["joined"],
      (shown_oids, pj.oids, pj.idents, pp.idents, pj.elev, pp.elev))
pv, _n = X.read_points("wss_pts_join", "Visit")
check("points with a join: a field of the joined table by its plain name, when the layer's own table has none "
      "of that name", pv.oids == po.oids and all(v in ("v1", "v2") for v in pv.idents), pv.idents)
raises("points with a join: a field that neither table has", X.StationSummaryError,
       lambda: X.read_points("wss_pts_join", "Nope"), "no field named Nope")
check("the copied column takes the field's own name, without the table that a join puts in front",
      X.P._id_plan("wss_pts_join", "pts.Site", os.path.join(gdb, "x"), False)[:2] == ["Site", "TEXT"]
      and X.P._id_plan("wss_pts_join", "Site", os.path.join(work, "x.dbf"), True)[0] == "Site"
      and X.P._id_plan("wss_pts_join", "pt_notes.Visit", os.path.join(work, "x.dbf"), True)[0] == "Visit"
      and X.P._id_plan("wss_pts_join", "pts.Site", os.path.join(gdb, "x"), False)[3] == "Site"
      and X.P._id_plan(PT_FC, "Site", os.path.join(gdb, "x"), False)[:2] == ["Site", "TEXT"],
      (X.P._id_plan("wss_pts_join", "pts.Site", os.path.join(gdb, "x"), False),
       X.P._id_plan("wss_pts_join", "pt_notes.Visit", os.path.join(work, "x.dbf"), True)))
by_row = lambda r_: (r_["Feat_OID"], r_["Period"])                      # noqa: E731
for given_id, given_elev, tag in (("pts.Site", "pts.Elev_ft", "as the layer has them"),
                                  ("Site", "Elev_ft", "by their plain names")):
    out_pj = os.path.join(gdb, "out_pts_join_" + tag.split()[0])
    msgs_pj = Messages()
    X.run(FC, T_DAY, out_pj, in_points="wss_pts_join", id_field=given_id, summary=X.S_YEAR, max_km=KM,
          adjust=True, elev_source=X.E_FIELD, elev_field=given_elev, elev_units=X.U_FT, day_counts=COUNTS,
          messages=msgs_pj)
    nj, rows_j = table_rows(out_pj)
    check("a run at points with a join, the fields given %s: the table of the run at the same points without "
          "the join, the user's column named Site, and a line says the layer has a join" % tag,
          nj == names_ and sorted(rows_j, key=by_row) == sorted(rows, key=by_row) and len(rows_j) == 12
          and "The layer of points has a join. It shows all 5 points of its feature class." in msgs_pj.text("i")
          and "has a join" not in msgs_pj.text("w") and "has a join" not in msgs.text(),
          (nj[:3], len(rows_j), msgs_pj.text("w")[:200]))
out_c = os.path.join(work, "out_points.csv")
RC = X.run(FC, T_CSV, out_c, in_points=PT_FC, summary=X.S_MONTH, max_km=KM, elements=["PRCP"],
           method=X.M_NEAREST, date_from="2019-01-01", date_to="2019-12-31")
head = open(out_c, encoding="utf-8-sig").readline().strip().split(",")
n_lines = sum(1 for _l in open(out_c, encoding="utf-8-sig")) - 1
check("comma-separated text, from comma-separated text: the nearest station alone has an ID and a distance",
      head == ["Feat_OID", "Period", "Start_Date", "End_Date", "Year", "N_Months", "PRCP", "PRCP_Mis", "PRCP_ID",
               "PRCP_km", "EMXP", "EMXP_ID", "EMXP_km"] and n_lines == 4 * 12 and RC.written == 48, (head, n_lines))
out_m = "memory\\wss_out"
RM = X.run(FC, T_DAY, out_m, summary=X.S_YEAR, elements=["PRCP"])
check("a table in the memory workspace", arcpy.Exists(out_m) and int(arcpy.management.GetCount(out_m)[0]) == RM.written
      and RM.written > 30)
arcpy.management.Delete(out_m)
out_e = os.path.join(gdb, "out_each")
RE = X.run(FC, T_DAY, out_e, in_points=PT_FC, summary=X.S_EACH, max_km=KM, elements=["PRCP", "TMAX"],
           date_from="2019-06-01", date_to="2019-06-30", station_columns=False)
ne, rows_e = table_rows(out_e)
check("each day at points, the columns of the stations left out", ne == ["Feat_OID", "Period", "Start_Date",
                                                                        "End_Date", "Year", "TMAX", "PRCP"]
      and len(rows_e) == 4 * 30 and rows_e[0]["Period"] == "2019-06-01", (ne, len(rows_e)))
out_dw = os.path.join(work, "wide.dbf")
RDW = X.run(FC, T_DAY, out_dw, summary=X.S_MONTH, elements=["PRCP"], layout=X.L_WIDE,
            date_from="2019-01-01", date_to="2019-03-31")
check("a dBASE table with a column for each month: names that fit in ten letters",
      [f.name for f in arcpy.ListFields(out_dw)][1:] == ["Station_ID", "PRCP201901", "PRCP201902", "PRCP201903",
                                                          "EMXP201901", "EMXP201902", "EMXP201903"],
      [f.name for f in arcpy.ListFields(out_dw)])
msgs = Messages()
arcpy.management.MakeFeatureLayer(FC_UTM, "wss_utm")
X.run("wss_utm", T_DAY, "memory\\wss_rain", in_points=PT_FC, max_km=KM, summary=X.S_MONTH, elements=["PRCP"],
      adjust=True, date_from="2019-01-10", date_to="2019-03-31", messages=msgs)
arcpy.management.Delete("memory\\wss_rain")
check("no temperature among the elements: no elevations are asked for, and the run says nothing is adjusted; "
      "an ID on two points and the months cut short by the dates are said",
      "No temperature is among the elements chosen" in msgs.text() and "on more than one point" in msgs.text("w")
      and "The days used run from 2019-01-10 to 2019-03-31." in msgs.text(), msgs.text()[:500])
check("which elements need elevations", X.wants_temperature(["TMAX", "PRCP"]) and not X.wants_temperature(["PRCP", "AWND"])
      and X.wants_temperature(["TMAX", "PRCP"], ["TAVG: Mean temperature (degrees C)"])
      and not X.wants_temperature(["TMAX", "PRCP"], ["PRCP"])
      and X.wants_temperature(["TMAX", "PRCP"], ["PRCP"], [["TMIN", "at or below", 0]])
      and X.wants_temperature(["PRCP"], ["PRCP"], "'TMAX: Highest' 'at or above' 30 Hot")
      and not X.wants_temperature(["PRCP"], ["PRCP"], "PRCP 'at or above' 1 TMAXish")
      and X.wants_temperature(["EMXT", "TMAX_Mis"]))
rs_ = X.raw_from_rows(X.DAILY, ["A", "B"], [("A", D(2020, 1, 1), {"TMAX": 1.0}, False)])
check("the stations with no value in the table are named", rs_.silent() == ["B"] and RAW.silent() == [])
arcpy.management.CreateFeatureclass(gdb, "pts_z0", "POINT", spatial_reference=arcpy.SpatialReference(4326, 5703),
                                    has_z="ENABLED")
with arcpy.da.InsertCursor(os.path.join(gdb, "pts_z0"), ["SHAPE@"]) as cur:
    for p in PTS[:2]:
        cur.insertRow([arcpy.PointGeometry(arcpy.Point(p[1], p[2], 0.0), arcpy.SpatialReference(4326, 5703), True)])
msgs = Messages()
X.run(FC, T_DAY, "memory\\wss_z0", in_points=os.path.join(gdb, "pts_z0"), max_km=KM, summary=X.S_YEAR,
      elements=["TMAX"], adjust=True, elev_source=X.E_Z, messages=msgs)
arcpy.management.Delete("memory\\wss_z0")
check("Z values that are all 0 raise a warning that they may not be elevations",
      "Every point's Z value is 0" in msgs.text("w"), msgs.text("w")[:300])
# --- THE REVIEW OF 24 DECEMBER 2026, at the level of a run
msgs_k = Messages()
out_k = os.path.join(gdb, "out_kept")
RK = X.run(FC, T_DAY, out_k, in_points=PT_FC, id_field="Site", summary=X.S_YEAR, max_km=KM, adjust=True,
           elev_source=X.E_FIELD, elev_field="Elev_ft", elev_units=X.U_FT, keep_incomplete=True,
           elements=["TMAX", "PRCP"], messages=msgs_k)
nk, rows_k = table_rows(out_k)
bk = {(r["Feat_OID"], r["Period"]): r for r in rows_k}
ids_k = next(f for f in arcpy.ListFields(out_k) if f.name == "PRCP_IDs")
check("periods that lack months kept, at points: the table has the months that could not be estimated and the "
      "stations of any month; the values are the months-first run's; the column of IDs is as long as the most "
      "stations of a period need; and the run says each month is estimated first",
      nk[:11] == ["Feat_OID", "Site", "Period", "Start_Date", "End_Date", "Year", "N_Months", "TMAX", "TMAX_Mis",
                  "TMAX_MoMis", "TMAX_N"] and RK.months_first
      and near(bk[(1, "2019")]["TMAX"], round(float(res_kp.values["TMAX"][1, 0]), 2), 1e-9)
      and near(bk[(1, "2019")]["PRCP"], round(float(res_kp.values["PRCP"][1, 0]), 2), 1e-9)
      and bk[(1, "2019")]["PRCP_N"] == int(res_kp.extra["PRCP"]["N"][1, 0])
      and bk[(1, "2019")]["PRCP_IDs"] == ",".join(SIDS[j] for j in res_kp.used["PRCP"][1, 0] if j >= 0)
      and ids_k.length == RK.used["PRCP"].shape[2] * 12 - 1 and ids_k.length <= 254
      and "each MONTH is estimated at the point first" in msgs_k.text()
      and "each month is estimated first" in msgs_k.text(), (nk[:12], ids_k.length))
msgs_0 = Messages()
out_0 = os.path.join(gdb, "out_none")
R0 = X.run(FC, T_DAY, out_0, summary=X.S_ALL, elements=["TMAX"], date_to=D(2020, 12, 10), messages=msgs_0,
           out_accuracy=os.path.join(gdb, "out_none_acc"))
check("a run that has no value at all (the whole span of dates, cut short by the last day) says so in a "
      "warning, with what to do; and its accuracy test says there is nothing to test, not that the stations are "
      "too far",
      R0.written == 0 and "The table has no rows: the period of the dates (" in msgs_0.text("w")
      and "has no value of any element chosen at any station." in msgs_0.text("w")
      and "Check \"Keep periods that lack some of their months\"" in msgs_0.text("w")
      and "or give a last day that ends a whole month" in msgs_0.text("w")
      and "nothing to test: no station has a value of it for a period of this run" in msgs_0.text()
      and "no station could be tested" not in msgs_0.text(), msgs_0.text("w")[:500])
msgs_1 = Messages()
R1 = X.run(FC, T_DAY, os.path.join(gdb, "out_some"), summary=X.S_ALL, elements=["TMAX"], date_to=D(2020, 12, 10),
           keep_incomplete=True, messages=msgs_1)
check("the same run with the periods that lack months kept has rows and no such warning",
      R1.written == 13 and "The table has no" not in msgs_1.text("w"), (R1.written, msgs_1.text("w")[:200]))
msgs_n = Messages()
X.run(FC, T_DAY, os.path.join(gdb, "out_no_value"), in_points=PT_FC, summary=X.S_YEAR, max_km=KM, adjust=True,
      elev_source=X.E_FIELD, elev_field="Elev_ft", elev_units=X.U_FT, elements=["TMAX"], messages=msgs_n)
check("a point that has stations within the distance and still no value in any period is named in a warning, "
      "apart from the point that has no station",
      ("1 point(s) have a station within 60 km and still no value of any element chosen, in any period, so they "
       "have no row: object ID(s) 3.") in msgs_n.text("w")
      and "or the point has no elevation, which an adjusted temperature needs" in msgs_n.text("w")
      and "have no station within 60 km and have no row in the table: object ID(s) 4." in msgs_n.text("w")
      and "still no value" not in warn_text, msgs_n.text("w")[:600])
check("a count of days cannot be named as the points' ID field, which the table copies: by the field's plain "
      "name, by the name a joined layer gives it, whatever the case; and nothing is said without points",
      all("is the name of the points' ID field" in (X.count_names_problem(
          [["TMAX", "at or above", 1, n_]], os.path.join(gdb, "x"), X.L_LONG, f_) or "")
          for n_, f_ in (("Site", "Site"), ("site", "pts.Site"), ("SITE", "Site")))
      and X.count_names_problem([["TMAX", "at or above", 1, "Site"]], os.path.join(gdb, "x"), X.L_LONG) is None
      and X.count_names_problem([["TMAX", "at or above", 1, "Sites"]], os.path.join(gdb, "x"), X.L_LONG, "Site") is None
      and "points' ID field" in (X.count_names_problem([["TMAX", "at or above", 1, "Site"]], "", X.L_LONG, "Site") or ""))
raises("a run refuses such a name before it reads anything", X.StationSummaryError,
       lambda: X.run(FC, T_DAY, os.path.join(gdb, "o2"), in_points=PT_FC, id_field="Site", summary=X.S_YEAR,
                     max_km=KM, day_counts=[["TMAX", "at or above", 1, "site"]]), "points' ID field")
raises("and a count named as one of the table's own columns", X.StationSummaryError,
       lambda: X.run(FC, T_DAY, os.path.join(gdb, "o2"), summary=X.S_YEAR,
                     day_counts=[["TMAX", "at or above", 1, "Year"]]), "one of the table's own columns")
raises("and a count with no value", X.StationSummaryError,
       lambda: X.run(FC, T_DAY, os.path.join(gdb, "o2"), summary=X.S_YEAR,
                     day_counts="TMAX 'at or above' # Hot"), "give the value")
check("none of them left a table", not arcpy.Exists(os.path.join(gdb, "o2")))
# the columns are counted as the table will have them: a column given at the stations only (the direction of the
# fastest gust) is none at points, and before the fix it was counted, so this table of 253 columns was refused
out_fit = os.path.join(work, "wide_fit.dbf")
RF = X.run(FC, T_DAY, out_fit, in_points=PT_FC, summary=X.S_MONTH, max_km=KM, layout=X.L_WIDE,
           elements=["WSFG", "PRCP", "TMAX", "TMIN"])
n_fit = len([f for f in arcpy.ListFields(out_fit) if f.type != "OID"])
check("a table with a row for each feature that just fits a dBASE table (Feat_OID and 7 columns for each of 36 "
      "months: 253) is written; the direction of the gust, given at the stations only, is not counted",
      n_fit == 253 and len(RF.cols) == 7 and [n_ for n_, _w in RF.dropped] == ["WDFG"], (n_fit, len(RF.cols)))
raises("one column more does not fit, and the run says how many columns it needs", X.StationSummaryError,
       lambda: X.run(FC, T_DAY, os.path.join(work, "wide_nofit.dbf"), in_points=PT_FC, summary=X.S_MONTH, max_km=KM,
                     layout=X.L_WIDE, elements=["WSFG", "PRCP", "TMAX", "TMIN", "AWND"]), "needs 289 columns")
# across the years a column of values has its lowest year, its highest year and its spread beside it, and a
# direction has only its mean: Station_ID + (4 columns x 4 + 1 direction) x 12 months = 205
out_fy = os.path.join(work, "wide_years.dbf")
RFY = X.run(FC, T_MON, out_fy, summary=X.S_MONTH, across_years=True, layout=X.L_WIDE, elements=["TMAX", "TMIN", "AWDR"])
n_fy = len([f for f in arcpy.ListFields(out_fy) if f.type != "OID"])
check("a table with a row for each feature, averaged across the years: its columns are counted as it has them",
      n_fy == 205 and [c.name for c in RFY.cols] == ["TMAX", "EMXT", "TMIN", "EMNT", "AWDR"],
      (n_fy, [c.name for c in RFY.cols]))
raises("and with two columns of values more it needs 205 + 2 x 4 x 12 = 301, which a dBASE table does not hold",
       X.StationSummaryError,
       lambda: X.run(FC, T_MON, os.path.join(work, "wide_years2.dbf"), summary=X.S_MONTH, across_years=True,
                     layout=X.L_WIDE, elements=["TMAX", "TMIN", "AWDR", "PRCP"]), "needs 301 columns")
# a run that is cancelled, or fails, once its table is written leaves no table behind
real_write = X.write_accuracy


def stop_write(*_a, **_k):
    raise X.Cancelled()


for out_cx, acc_cx in ((os.path.join(gdb, "out_cancelled"), os.path.join(gdb, "out_cancelled_acc")),
                       (os.path.join(work, "cancelled.dbf"), os.path.join(work, "cancelled_acc.dbf"))):
    X.write_accuracy = stop_write
    try:
        raises("a run cancelled while the table of the accuracy test is written stops (%s)"
               % os.path.basename(out_cx), X.Cancelled,
               lambda: X.run(FC, T_DAY, out_cx, summary=X.S_YEAR, elements=["PRCP"], out_accuracy=acc_cx))
    finally:
        X.write_accuracy = real_write
    check("... and leaves no table behind: the table of values it had written is removed, with its metadata",
          not arcpy.Exists(out_cx) and not arcpy.Exists(acc_cx) and not os.path.exists(out_cx + ".xml"),
          [f for f in os.listdir(work) if f.startswith("cancelled")])
for kw, has in ((dict(out="x", layout="Sideways"), "table formats"),
                (dict(out=os.path.join(work, "s.dbf"), layout=X.L_WIDE, summary=X.S_SEASON), "ten letters"),
                (dict(out=os.path.join(gdb, "o1"), in_points=PT_FC, adjust=True), "where the points' elevations come from"),
                (dict(out=os.path.join(gdb, "o1"), out_accuracy=os.path.join(gdb, "O1")), "a name of its own"),
                (dict(out=os.path.join(gdb, "o1"), in_points=PT_FC, id_field="Nope"), "no field named Nope"),
                (dict(out=os.path.join(gdb, "o1"), date_from="2031-01-01"), "holds no row of these stations"),
                (dict(out=os.path.join(gdb, "o1"), in_points=PT_FC, n_stations=50), "from 1 to 20")):
    kw = dict(kw)
    target = kw.pop("out")
    raises("the run refused: %s" % has, X.StationSummaryError, lambda kw=kw, target=target: X.run(FC, T_DAY, target, **kw),
           has)
check("a run that was refused left no table", not arcpy.Exists(os.path.join(gdb, "o1"))
      and not arcpy.Exists(os.path.join(work, "s.dbf")))
cancel_at = [0]


def cancel_soon():
    cancel_at[0] += 1
    return cancel_at[0] > 3


raises("a run that is cancelled stops", X.Cancelled,
       lambda: X.summarize(RAW, ST, PO, summary=X.S_YEAR, max_km=KM, cancelled=cancel_soon))

# ===========================================================================================================
#  10. what the Weather Station Data tool itself writes (against its stand-in for NOAA)
# ===========================================================================================================
web = StandIn()
svc = W.Service(pause=0.0)
folder = os.path.join(work, "downloads")
with weather_stand_in.pointed_at(web, W):
    noaa = FakeNoaa(web)
    ext = arcpy.Extent(10.0, 40.0, 10.5, 40.5)
    ext.spatialReference = WGS
    made = {}
    for step in (W.STEP_DAILY, W.STEP_MONTHLY):
        made[step] = W._run(os.path.join(gdb, "noaa_st_" + step), os.path.join(gdb, "noaa_" + step), extent=ext,
                            time_step=step, date_from="2025-06-01", date_to="2025-07-31", clock=W.CLOCK_UTC,
                            download_folder=folder, messages=Messages(), service=svc)
st_w, _n = X.read_stations(made[W.STEP_DAILY]["stations"])
raw_wd = X.read_table(made[W.STEP_DAILY]["table"], st_w)
raw_wm = X.read_table(made[W.STEP_MONTHLY]["table"], st_w)
mine = X.months_of_days(raw_wd)
codes_ = sorted(set(raw_wm.values) | set(mine.values))
bad = [(c, mine.values.get(c), raw_wm.values.get(c)) for c in codes_
       if c not in mine.values or c not in raw_wm.values
       or not np.allclose(mine.values[c], raw_wm.values[c], atol=1e-9, equal_nan=True)]
check("Weather Station Data's own tables: the months this tool makes of its table of days are its table of "
      "months, column for column (%d columns, %d stations)" % (len(codes_), len(st_w)),
      not bad and len(codes_) > 8 and len(st_w) >= 3 and mine.dates == raw_wm.dates == [D(2025, 6, 1), D(2025, 7, 1)],
      [(b[0],) for b in bad][:8])
msgs = Messages()
RN = X.run(made[W.STEP_DAILY]["stations"], made[W.STEP_DAILY]["table"], os.path.join(gdb, "noaa_out"),
           summary=X.S_MONTH, messages=msgs)
check("Weather Station Data's own tables: the run reads them and carries NOAA's citations into the metadata",
      RN.written >= 3 and "Menne" in (arcpy.metadata.Metadata(RN.table).credits or ""),
      (RN.written, arcpy.metadata.Metadata(RN.table).credits))

# ===========================================================================================================
#  11. the tool in the toolbox: its dialog pass by pass, and runs through arcpy (from a COPY of the toolbox)
# ===========================================================================================================
import importlib.machinery  # noqa: E402
import importlib.util  # noqa: E402

copy_dir = os.path.join(work, "Toolboxes_copy")
shutil.copytree(TOOLBOXES, copy_dir, ignore=shutil.ignore_patterns("__pycache__"))
pyt_copy = os.path.join(copy_dir, "JennessEnterprisesTools.pyt")
loader = importlib.machinery.SourceFileLoader("jenness_pyt_copy_wss", pyt_copy)
spec = importlib.util.spec_from_loader("jenness_pyt_copy_wss", loader)
pyt = importlib.util.module_from_spec(spec)
loader.exec_module(pyt)
tool = pyt.SummarizeWeatherStationData()
real = tool.getParameterInfo()
ORDER = ["in_stations", "in_table", "in_points", "id_field", "elements", "date_from", "date_to", "summarize_by",
         "first_month", "last_month", "across_years", "keep_incomplete", "day_counts", "layout", "method",
         "n_stations", "max_distance", "power", "adjust_elevation", "elevation_source", "elevation_field",
         "elevation_raster", "elevation_units", "rate_max", "rate_min", "station_columns", "out_table",
         "out_accuracy", "open_chart", "rows_written"]
check("the tool's parameters, in the order a script gives them", [p_.name for p_ in real] == ORDER,
      [p_.name for p_ in real])
check("the tool is in the toolbox's list, in the Ecological Analysis toolset, with its help page, and marked as "
      "a tool that writes tables",
      pyt.SummarizeWeatherStationData in pyt.Toolbox().tools and tool.category == "Ecological Analysis Tools"
      and tool.label == X.TOOL and getattr(pyt.SummarizeWeatherStationData, "folder_tables", False)
      and pyt._HELP_PAGES.get("SummarizeWeatherStationData") == "ecological-analysis/summarize-weather-station-data.html")
by_name = {p_.name: p_ for p_ in real}
check("as the dialog opens: the adjustment for elevation is checked and worded as asked, 5 stations within 50 km, "
      "power 2, rates 7 and 3, months, no points",
      by_name["adjust_elevation"].displayName == 'Adjust temperature for elevation (aka the "Lapse Rate")'
      and by_name["adjust_elevation"].value is True and by_name["n_stations"].value == 5
      and by_name["max_distance"].valueAsText == "50 Kilometers" and by_name["power"].value == 2.0
      and by_name["rate_max"].value == 7.0 and by_name["rate_min"].value == 3.0
      and by_name["summarize_by"].value == X.S_MONTH and by_name["layout"].value == X.L_LONG
      and by_name["in_points"].parameterType == "Optional" and list(by_name["in_points"].filter.list) == ["Point"]
      and X.DISTANCE_UNITS == ("Kilometers", "Meters", "Miles", "Feet", "Yards", "NauticalMiles"),
      (by_name["max_distance"].valueAsText, by_name["adjust_elevation"].displayName))


class Filter(object):
    def __init__(self):
        self.list, self.type = [], ""


class Box(object):
    def __init__(self, real_):
        self.name, self.value = real_.name, real_.value
        self.direction, self.parameterType, self.datatype = real_.direction, real_.parameterType, real_.datatype
        self.hasBeenValidated, self.altered, self.enabled = True, False, real_.enabled
        self.derived = False
        self.filter = Filter()
        try:
            self.filter.list = list(real_.filter.list or [])
        except Exception:
            self.filter.list = []
        self.filters = [Filter() for _ in range(4)]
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

    def hasWarning(self):
        return self.warning is not None


class Dialog(object):
    def __init__(self):
        self.tool = pyt.SummarizeWeatherStationData()
        self.boxes = [Box(p_) for p_ in self.tool.getParameterInfo()]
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
        self.tool.updateMessages(self.boxes)
        return {b.name: b.error for b in self.boxes if b.error}, {b.name: b.warning for b in self.boxes if b.warning}

    def shown(self):
        return [b.name for b in self.boxes if b.enabled and b.name in ESTIMATING]


ESTIMATING = ["id_field", "method", "n_stations", "max_distance", "power", "adjust_elevation", "elevation_source",
              "elevation_field", "elevation_raster", "elevation_units", "rate_max", "rate_min", "station_columns"]
arcpy.env.workspace = gdb
codes_t = X.outline(T_DAY)["codes"]
L_MONTHS = X.element_choices(codes_t, X.DAILY, X.S_MONTH)
L_DAYS = X.element_choices(codes_t, X.DAILY, X.S_EACH)
label = {X.code_of(l): l for l in L_MONTHS + L_DAYS}
dlg = Dialog().opened()
check("the dialog opens with nothing about estimating shown, and the counts of days offered",
      dlg.shown() == [] and dlg.b["day_counts"].enabled and not dlg.b["first_month"].enabled
      and dlg.b["elements"].filter.list == [], dlg.shown())
dlg.sets("in_stations", FC)
check("choosing the stations suggests a table named after them",
      os.path.basename(dlg.b["out_table"].valueAsText or "") == "stations_summary", dlg.b["out_table"].valueAsText)
dlg.sets("in_table", T_DAY)
check("choosing the table of days: the elements a month has of them, all checked, and the elements that can be counted",
      dlg.b["elements"].filter.list == L_MONTHS and dlg.b["elements"].value == L_MONTHS
      and dlg.b["day_counts"].filters[0].list == X.countable(codes_t) and label["TMAX"] in X.countable(codes_t)
      and label["AWDR"] not in X.countable(codes_t) and label["TAVG"] in L_MONTHS
      and label["TAVG"] not in L_DAYS and label["FMTM"] in L_DAYS and label["FMTM"] not in L_MONTHS
      and "EMXT" not in label,
      (dlg.b["elements"].filter.list, dlg.b["day_counts"].filters[0].list))
errs, warns = dlg.messages()
check("and the dialog has no complaint", errs == {} and warns == {}, (errs, warns))
dlg.sets("summarize_by", X.S_EACH)
check("each day on its own: the days' own elements, all checked since all were; no counts of days, nothing to keep",
      dlg.b["elements"].filter.list == L_DAYS and dlg.b["elements"].value == L_DAYS
      and not dlg.b["day_counts"].enabled and not dlg.b["keep_incomplete"].enabled)
dlg.sets("summarize_by", X.S_YEAR).sets("elements", [label["TMAX"], label["PRCP"], label["TAVG"]])
dlg.sets("summarize_by", X.S_EACH)
check("the elements the user checked stay checked when the way to summarize changes the list, where it still has them",
      dlg.b["elements"].value == [label["TMAX"], label["PRCP"]], dlg.b["elements"].value)
dlg.sets("summarize_by", X.S_OWN)
errs, warns = dlg.messages()
check("a season of your own asks for its months", dlg.b["first_month"].enabled and dlg.b["last_month"].enabled
      and "first_month" in errs and "last_month" in errs, errs)
dlg.sets("summarize_by", X.S_YEAR).sets("in_points", PT_FC)
errs, warns = dlg.messages()
check("choosing points: the table is named after them, the settings of an estimate are shown, and the source of "
      "the points' elevations is asked for",
      os.path.basename(dlg.b["out_table"].valueAsText or "") == "pts_weather"
      and dlg.shown() == ["id_field", "method", "n_stations", "max_distance", "power", "adjust_elevation",
                          "elevation_source", "rate_max", "rate_min", "station_columns"]
      and list(errs) == ["elevation_source"] and "uncheck the adjustment" in errs["elevation_source"],
      (dlg.b["out_table"].valueAsText, dlg.shown(), errs))
dlg.sets("elements", [label["PRCP"]])
errs, warns = dlg.messages()
check("with no temperature among the elements, no elevations are asked for", errs == {}, errs)
dlg.sets("day_counts", [["TMIN", "At or Below", 0.0, None]])
errs, warns = dlg.messages()
check("a count of days of a temperature asks for them again; its element gets its label, its condition its own "
      "letters and its column the name Days_1",
      list(errs) == ["elevation_source"]
      and dlg.b["day_counts"].value == [[label["TMIN"], "at or below", 0.0, "Days_1"]], (errs, dlg.b["day_counts"].value))
dlg.sets("day_counts", [[label["TMIN"], "at or below", 0.0, "Days_1"], [label["PRCP"], "at or above", 5.0, ""]])
check("a second count gets the name of its row", dlg.b["day_counts"].value[1][3] == "Days_2", dlg.b["day_counts"].value)
dlg.sets("day_counts", [[label["TMIN"], "at or below", 0.0, "Days_2"], [label["PRCP"], "at or above", 5.0, ""]])
check("or the next free one, when another count has that name", dlg.b["day_counts"].value[1][3] == "Days_3",
      dlg.b["day_counts"].value)
dlg.sets("day_counts", [[label["TMIN"], "at or below", 0.0, "TMAX"]])
errs, warns = dlg.messages()
check("a count named as another column is refused", "already the name" in errs.get("day_counts", ""), errs)
dlg.sets("day_counts", [[label["TMIN"], "at or below", 0.0, "Frost days"]])
errs, warns = dlg.messages()
check("and so is a name that cannot be a column's", "cannot be a column's name" in errs.get("day_counts", ""), errs)
# a name longer than ten letters: the output table decides (Jeff, 24 December 2026)
was_out, was_altered = dlg.b["out_table"].valueAsText, dlg.b["out_table"].altered
dlg.sets("day_counts", [[label["TMIN"], "at or below", 0.0, "Days_TMIN_LTE_0"]]).sets(
    "out_table", os.path.join(gdb, "dlg_long_name"))
errs, warns = dlg.messages()
check("a count's name longer than ten letters is taken when the output table is in a geodatabase",
      "day_counts" not in errs, errs)
dlg.sets("out_table", os.path.join(work, "dlg_long_name.dbf"))
errs, warns = dlg.messages()
check("and refused, at the list of counts, when the output table is a dBASE table",
      "keeps 10" in errs.get("day_counts", "") and "Days_TMIN_LTE_0" in errs.get("day_counts", ""), errs)
dlg.sets("layout", X.L_WIDE)
errs, warns = dlg.messages()
check("but not with a row for each feature, whose dBASE columns are named from D1",
      "day_counts" not in errs, errs)
dlg.sets("layout", X.L_LONG).sets("out_table", was_out)
dlg.b["out_table"].altered = was_altered                         # the table's name was the tool's own suggestion
dlg.sets("day_counts", None).sets("elements", [label["TMAX"], label["PRCP"]])
dlg.sets("elevation_source", X.E_FIELD)
errs, warns = dlg.messages()
check("elevations from a field: the field and its units are asked for",
      dlg.b["elevation_field"].enabled and dlg.b["elevation_units"].enabled and not dlg.b["elevation_raster"].enabled
      and sorted(errs) == ["elevation_field", "elevation_units"] and "a field does not say" in errs["elevation_units"],
      errs)
dlg.sets("elevation_field", "Elev_ft").sets("elevation_units", X.U_FT)
errs, warns = dlg.messages()
check("with the field and its units, the dialog has no complaint", errs == {} and warns == {}, (errs, warns))
dlg.sets("elevation_source", X.E_Z)
errs, warns = dlg.messages()
check("Z values of points that have none are refused", "no Z values" in errs.get("elevation_source", "")
      and not dlg.b["elevation_field"].enabled, errs)
dlg.sets("in_points", os.path.join(gdb, "pts_z")).sets("elevation_units", None)
errs, warns = dlg.messages()
check("Z values with a vertical coordinate system: the units are not asked for",
      not dlg.b["elevation_units"].enabled and errs == {}, (dlg.b["elevation_units"].enabled, errs))
dlg.sets("in_points", PT_FC).sets("elevation_source", X.E_RASTER)
errs, warns = dlg.messages()
check("an elevation raster is asked for", dlg.b["elevation_raster"].enabled and list(errs) == ["elevation_raster"], errs)
dlg.sets("elevation_raster", TIF)
errs, warns = dlg.messages()
check("a raster with no vertical coordinate system: its units are asked for",
      dlg.b["elevation_units"].enabled and list(errs) == ["elevation_units"]
      and "no vertical coordinate system" in errs["elevation_units"], errs)
dlg.sets("elevation_units", X.U_M)
dlg.sets("method", X.M_NEAREST)
check("the nearest station alone: no number of stations and no power",
      not dlg.b["n_stations"].enabled and not dlg.b["power"].enabled and dlg.b["max_distance"].enabled)
dlg.sets("method", X.M_WEIGHTED).sets("n_stations", 25).sets("power", 9.0).sets("rate_max", 30.0)
dlg.sets("max_distance", "0 Kilometers")
errs, warns = dlg.messages()
check("settings out of their ranges are refused, each in its own box",
      sorted(errs) == ["max_distance", "n_stations", "power", "rate_max"], errs)
dlg.sets("n_stations", 5).sets("power", 2.0).sets("rate_max", 7.0).sets("max_distance", "2 DecimalDegrees")
errs, warns = dlg.messages()
check("a distance in degrees, should one reach the tool, is refused", list(errs) == ["max_distance"]
      and "not in degrees" in errs["max_distance"], errs)
dlg.sets("max_distance", "90 Miles")
errs, warns = dlg.messages()
check("a distance beyond 100 km is a warning, not an error", errs == {} and list(warns) == ["max_distance"], (errs, warns))
dlg.sets("max_distance", "50 Kilometers").sets("layout", X.L_WIDE)
check("a row for each feature: no columns of the stations used, and no charts",
      not dlg.b["station_columns"].enabled and not dlg.b["open_chart"].enabled)
dlg.sets("layout", X.L_LONG).sets("adjust_elevation", False)
errs, warns = dlg.messages()
check("with the adjustment unchecked, nothing about elevation is shown or asked",
      errs == {} and dlg.shown() == ["id_field", "method", "n_stations", "max_distance", "power", "adjust_elevation",
                                     "station_columns"], (errs, dlg.shown()))
dlg.sets("adjust_elevation", True).sets("in_points", None)
check("with the points taken away the settings of an estimate are hidden again, and the table follows the stations",
      dlg.shown() == [] and os.path.basename(dlg.b["out_table"].valueAsText or "") == "stations_summary",
      (dlg.shown(), dlg.b["out_table"].valueAsText))
dlg.sets("out_accuracy", os.path.join(gdb, "acc_only"))
errs, warns = dlg.messages()
check("the table of the accuracy test alone shows the settings of an estimate, and asks for no points' elevations",
      dlg.shown() == ["method", "n_stations", "max_distance", "power", "adjust_elevation", "rate_max", "rate_min"]
      and errs == {}, (dlg.shown(), errs))
dlg.sets("out_accuracy", dlg.b["out_table"].valueAsText)
errs, warns = dlg.messages()
check("the two tables cannot be one", "name of its own" in errs.get("out_accuracy", ""), errs)
dlg.sets("out_accuracy", None).sets("in_table", T_MON)
L_MON_T = X.element_choices(X.outline(T_MON)["codes"], X.MONTHLY, X.S_YEAR)
check("choosing the table of months: its elements, with the two the user had checked kept, and no counts of days",
      dlg.b["elements"].filter.list == L_MON_T and dlg.b["elements"].value == [label["TMAX"], label["PRCP"]]
      and not dlg.b["day_counts"].enabled, dlg.b["elements"].value)
dlg.sets("in_table", acc_t)
errs, warns = dlg.messages()
check("a table that Weather Station Data did not write is refused in its box",
      "not one that the Weather Station Data tool writes" in errs.get("in_table", ""), errs)
dlg.sets("in_table", T_DAY).sets("in_stations", PT_FC)
errs, warns = dlg.messages()
check("points that are not station points are refused in their box", "no field Station_ID" in errs.get("in_stations", ""),
      errs)
dlg.sets("in_stations", FC)
dlg.b["in_table"].derived = True
dlg.sets("in_table", os.path.join(gdb, "to_come"))
errs, warns = dlg.messages()
check("in a model, a table that an earlier step will write is no error, and nothing is listed to choose from",
      errs == {} and dlg.b["elements"].filter.list == [], (errs, dlg.b["elements"].filter.list))
dlg2 = Dialog().opened(in_stations=FC, in_table=T_DAY, elements=["TMAX", "PRCP"], summarize_by=X.S_YEAR)
check("opened with elements named by their codes alone (a script): each gets its label",
      dlg2.b["elements"].value == [label["TMAX"], label["PRCP"]], dlg2.b["elements"].value)

# THE REVIEW OF 24 DECEMBER 2026, in the dialog
dlg3 = Dialog().opened(in_stations=FC, in_table=T_DAY, in_points=PT_FC, summarize_by=X.S_YEAR)
on_year = dlg3.b["station_columns"].enabled
dlg3.sets("across_years", True)
on_across = dlg3.b["station_columns"].enabled
dlg3.sets("summarize_by", X.S_ALL)
on_span = dlg3.b["station_columns"].enabled
dlg3.sets("summarize_by", X.S_YEAR).sets("across_years", False)
check("the box of the columns of the stations used is hidden where the table has no such columns: averaged "
      "across the years. With the whole span of dates, where nothing is averaged across years, it is shown",
      on_year and not on_across and on_span and dlg3.b["station_columns"].enabled,
      (on_year, on_across, on_span))
dlg3.sets("elements", [label["PRCP"]]).sets("id_field", "Site")
dlg3.sets("day_counts", [[label["PRCP"], "at or above", 5.0, "Site"]])
errs, warns = dlg3.messages()
check("a count named as the points' ID field is refused at the list of counts",
      "points' ID field" in errs.get("day_counts", ""), errs)
dlg3.sets("day_counts", [[label["PRCP"], "at or above", 5.0, "Year"]])
errs, warns = dlg3.messages()
check("and one named as a column of the table's own", "one of the table's own columns" in errs.get("day_counts", ""),
      errs)
dlg3.sets("day_counts", [[label["PRCP"], "at or above", None, "Wet"]])
errs, warns = dlg3.messages()
check("and a count whose value is empty: the dialog asks for the value, and does not take it at 0",
      "give the value that a day's PRCP is compared with" in errs.get("day_counts", ""), errs)

# the same code with REAL ArcGIS parameters (the boxes above stand in for them)
real_params = tool.getParameterInfo()
RP = {p_.name: p_ for p_ in real_params}
RP["in_stations"].value = FC
RP["in_table"].value = T_DAY
RP["in_points"].value = PT_FC
RP["out_table"].value = os.path.join(gdb, "real_out")
RP["day_counts"].value = [["TMIN", "at or below", 0, ""]]
tool.updateParameters(real_params)
tool.updateMessages(real_params)
check("real parameters: the elements and the countable elements are listed, the count's element gets its label and "
      "its column a name, the boxes of an estimate are shown, and the source of elevations is asked for",
      list(RP["elements"].filter.list) == L_MONTHS and list(RP["day_counts"].filters[0].list) == X.countable(codes_t)
      and [list(r_) for r_ in RP["day_counts"].value] == [[label["TMIN"], "at or below", 0.0, "Days_1"]]
      and RP["id_field"].enabled and RP["method"].enabled and RP["elevation_source"].enabled
      and not RP["elevation_field"].enabled and RP["elevation_source"].hasError()
      and [p_.name for p_ in real_params if p_.hasError()] == ["elevation_source"],
      (RP["day_counts"].value, [(p_.name, p_.message) for p_ in real_params if p_.hasError()]))
RP["elevation_source"].value = X.E_FIELD
RP["elevation_field"].value = "Elev_ft"
RP["elevation_units"].value = X.U_FT
RP["max_distance"].value = "30 Miles"
for p_ in real_params:                       # ArcGIS clears the messages before each pass
    p_.clearMessage()
tool.updateParameters(real_params)
tool.updateMessages(real_params)
check("real parameters: with a field of elevations and its units, nothing is refused and nothing warned of",
      [(p_.name, p_.message) for p_ in real_params if p_.hasError() or p_.hasWarning()] == []
      and RP["elevation_field"].enabled and RP["elevation_units"].enabled and not RP["elevation_raster"].enabled,
      [(p_.name, p_.message) for p_ in real_params if p_.hasError() or p_.hasWarning()])
RP["in_points"].value = None
RP["summarize_by"].value = X.S_EACH
for p_ in real_params:
    p_.clearMessage()
tool.updateParameters(real_params)
tool.updateMessages(real_params)
check("real parameters: no points and each day: nothing of an estimate is shown, no counts of days, the days' elements",
      not [n_ for n_ in ESTIMATING if RP[n_].enabled] and not RP["day_counts"].enabled
      and list(RP["elements"].filter.list) == L_DAYS and not [p_.name for p_ in real_params if p_.hasError()],
      ([n_ for n_ in ESTIMATING if RP[n_].enabled], [(p_.name, p_.message) for p_ in real_params if p_.hasError()]))

# a count whose value is left empty: ArcGIS hands the empty number over as a number, and the list's text has #
real_c = tool.getParameterInfo()
RC_ = {p_.name: p_ for p_ in real_c}
RC_["in_stations"].value = FC
RC_["in_table"].value = T_DAY
RC_["out_table"].value = os.path.join(gdb, "real_out_c")
RC_["day_counts"].value = "TMIN 'at or below' # Frost"
rows_real = tool._count_rows(RC_)
tool.updateParameters(real_c)
tool.updateMessages(real_c)
check("real parameters: a count of days given no value (# in a script, an empty cell in the dialog) keeps no "
      "value, whatever number ArcGIS makes of the empty cell, and the dialog asks for it",
      len(rows_real) == 1 and rows_real[0][2] is None and RC_["day_counts"].hasError()
      and "give the value that a day's TMIN is compared with" in (RC_["day_counts"].message or ""),
      (rows_real, RC_["day_counts"].valueAsText, RC_["day_counts"].message))
RC_["day_counts"].value = "TMIN 'at or below' 0 Frost"
for p_ in real_c:
    p_.clearMessage()
rows_real = tool._count_rows(RC_)
tool.updateParameters(real_c)
tool.updateMessages(real_c)
check("real parameters: a count at or below 0 is a count at or below 0",
      len(rows_real) == 1 and rows_real[0][2] == 0.0 and not RC_["day_counts"].hasError(),
      (rows_real, RC_["day_counts"].message))

arcpy.ImportToolbox(pyt_copy)


def same_tables(a, b):
    na, ra = table_rows(a)
    nb, rb = table_rows(b)
    if na != nb or len(ra) != len(rb):
        return False

    def eq(u, v):
        if isinstance(u, float) and isinstance(v, float):
            return abs(u - v) <= 1e-9 * max(1.0, abs(u))
        return u == v
    return all(eq(x_[k], y_[k]) for x_, y_ in zip(ra, rb) for k in na)


out_a = os.path.join(gdb, "by_arcpy")
got = arcpy.jenness.SummarizeWeatherStationData(in_stations=FC, in_table=T_DAY, elements=["TMAX", "PRCP"],
                                                summarize_by=X.S_YEAR, out_table=out_a)
out_b = os.path.join(gdb, "by_engine")
RB = X.run(FC, T_DAY, out_b, summary=X.S_YEAR, elements=["TMAX", "PRCP"])
check("a run through arcpy for the stations themselves, with elements named by their codes: the engine's own table, "
      "and its count of rows",
      got.getOutput(0) == out_a and int(got.getOutput(2)) == RB.written > 0 and same_tables(out_a, out_b),
      (got.getOutput(0), got.getOutput(2), RB.written))
check("its messages give the help page and the lines a script needs",
      "summarize-weather-station-data.html" in got.getMessages()
      and "arcpy.jenness.SummarizeWeatherStationData" in got.getMessages(), got.getMessages()[:300])
out_a2, acc_a2 = os.path.join(gdb, "by_arcpy_pts"), os.path.join(gdb, "by_arcpy_acc")
got = arcpy.jenness.SummarizeWeatherStationData(
    in_stations=FC, in_table=T_DAY, in_points=PT_FC, id_field="Site", summarize_by=X.S_YEAR,
    day_counts=[["TMAX", "at or above", 25, "Hot"], ["TMIN", "at or below", 0, ""], ["PRCP", "at or above", 5, "Wet"]],
    max_distance="%.10f Miles" % (KM / 1.609344), elevation_source=X.E_FIELD, elevation_field="Elev_ft",
    elevation_units=X.U_FT, out_table=out_a2, out_accuracy=acc_a2)
check("a run through arcpy at points, with counts of days, a distance in miles, elevations from a field and the "
      "table of the accuracy test: the tables of the engine's own run with the same settings",
      same_tables(out_a2, out) and same_tables(acc_a2, acc_t) and got.getOutput(1) == acc_a2,
      (table_rows(out_a2)[0][:12], got.getOutput(1)))
out_a3 = os.path.join(gdb, "by_arcpy_text")
got = arcpy.jenness.SummarizeWeatherStationData(
    FC, T_DAY, PT_FC, "Site", summarize_by=X.S_YEAR, day_counts="TMAX 'at or above' 25 Hot;TMIN 'at or below' 0 #;"
    "PRCP 'at or above' 5 Wet", max_distance="60 Kilometers", elevation_source=X.E_FIELD, elevation_field="Elev_ft",
    elevation_units=X.U_FT, out_table=out_a3)
check("the counts of days given as text, an unnamed one with #: the same table", same_tables(out_a3, out),
      table_rows(out_a3)[0][-8:])
try:
    arcpy.jenness.SummarizeWeatherStationData(FC, T_DAY, summarize_by=X.S_YEAR, day_counts="TMIN 'at or below' # Frost",
                                              out_table=os.path.join(gdb, "never"))
    refused = ""
except arcpy.ExecuteError:
    refused = arcpy.GetMessages(2)
check("a count of days given no value in a script (#) is refused, not run at 0, and no table is written",
      "give the value that a day's TMIN is compared with" in refused and not arcpy.Exists(os.path.join(gdb, "never")),
      refused[:300])
out_a5 = os.path.join(gdb, "by_arcpy_across")
got = arcpy.jenness.SummarizeWeatherStationData(FC, T_DAY, PT_FC, elements="PRCP", summarize_by=X.S_YEAR,
                                                across_years=True, max_distance="60 Kilometers",
                                                station_columns=True, out_table=out_a5)
check("the box of the stations' columns left checked where it is hidden (averaged across the years): the run "
      "completes, the table has no such columns, and nothing is said of them",
      [n_ for n_ in table_rows(out_a5)[0] if n_.startswith("PRCP")] == ["PRCP", "PRCP_ylo", "PRCP_yhi", "PRCP_ysd",
                                                                        "PRCP_yn"]
      and "stations used" not in got.getMessages(1), table_rows(out_a5)[0])
try:
    arcpy.jenness.SummarizeWeatherStationData(FC, T_DAY, PT_FC, out_table=os.path.join(gdb, "never"))
    refused = ""
except arcpy.ExecuteError:
    refused = arcpy.GetMessages(2)
check("points with the adjustment left checked and no source of elevations: refused, with what to do, and no table",
      "points' elevations come from" in refused and not arcpy.Exists(os.path.join(gdb, "never")), refused[:300])
for unit_ in ("DecimalDegrees", "Unknown"):
    try:
        arcpy.jenness.SummarizeWeatherStationData(FC, T_DAY, PT_FC, max_distance="2 " + unit_, adjust_elevation=False,
                                                  out_table=os.path.join(gdb, "never"))
        refused = ""
    except arcpy.ExecuteError:
        refused = arcpy.GetMessages(2)
    check("the list of units of the farthest distance has no %s: ArcGIS itself refuses it, and no table is "
          "written" % unit_, "000800" in refused and "Kilometers" in refused
          and not arcpy.Exists(os.path.join(gdb, "never")), refused[:300])
out_a4 = os.path.join(gdb, "by_arcpy_plain")
got = arcpy.jenness.SummarizeWeatherStationData(FC, T_DAY, PT_FC, elements="TMAX", summarize_by=X.S_YEAR,
                                                max_distance="60 Kilometers", adjust_elevation=False,
                                                station_columns=False, out_table=out_a4, open_chart=True)
names_, rows_ = table_rows(out_a4)
check("with the adjustment unchecked the run needs no elevations; the columns of the stations used can be left out; "
      "charts are made when asked for",
      names_ == ["Feat_OID", "Period", "Start_Date", "End_Date", "Year", "N_Months", "TMAX", "TMAX_Mis", "EMXT"]
      and "chart(s) of the table were made" in got.getMessages(), (names_, got.getMessages()[-400:]))
# The chart box is hidden in the dialog for a table with a row for each feature, and for one summary of the
# whole span, and a hidden box keeps its check. Jeff, 19 December 2026: would the tool then crash? It did not,
# but it warned of a box that could not be seen; his decision the same day: there the tool says nothing.
for label_, extra_ in (("a row for each feature", dict(summarize_by=X.S_YEAR, layout=X.L_WIDE)),
                       ("one summary of the whole span", dict(summarize_by=X.S_ALL))):
    out_h = os.path.join(gdb, "hidden_box_%d" % len(extra_))      # (no "chart" in the name: the messages name it)
    got = arcpy.jenness.SummarizeWeatherStationData(FC, T_DAY, PT_FC, elements="TMAX", max_distance="60 Kilometers",
                                                    adjust_elevation=False, out_table=out_h, open_chart=True,
                                                    **extra_)
    msgs_ = got.getMessages()
    check("the chart box left checked where it is hidden (%s): the run completes, the table is written, no chart "
          "is made and NOTHING is said of charts, no warning" % label_,
          arcpy.Exists(out_h) and int(got.getOutput(2)) > 0 and "chart" not in msgs_.lower()
          and "Traceback" not in msgs_ and not arcpy.charts.ListCharts(out_h),
          [l for l in msgs_.splitlines() if "chart" in l.lower()])
got = arcpy.jenness.SummarizeWeatherStationData(FC, T_DAY, elements=["TMAX", "WT16"], summarize_by=X.S_EACH,
                                                date_from="2019-06-01", date_to="2019-06-30",
                                                out_table=os.path.join(gdb, "days_types"), open_chart=True)
check("each day, through the toolbox: the chart of the temperature is made, and a message says why the weather "
      "type has none",
      "1 chart(s) of the table were made" in got.getMessages()
      and "No chart of WT16. A weather type of a single day is not charted" in got.getMessages(),
      [l for l in got.getMessages().splitlines() if "chart" in l.lower()])
out_h = os.path.join(gdb, "shown_box_none")
got = arcpy.jenness.SummarizeWeatherStationData(FC, T_DAY, elements="AWDR", summarize_by=X.S_MONTH, out_table=out_h,
                                                open_chart=True)
check("the chart box shown and checked where no chart can be made (a direction alone): the warning says why",
      arcpy.Exists(out_h) and "No chart was made. A direction is not charted" in got.getMessages(1)
      and "Polar Plots" in got.getMessages(1), got.getMessages()[-500:])
folder_out = os.path.join(work, "stations in a folder")
os.mkdir(folder_out)
got = arcpy.jenness.SummarizeWeatherStationData(FC, T_MON, elements="PRCP", summarize_by=X.S_ALL,
                                                out_table=os.path.join(folder_out, "rain"))
check("a table asked for in a folder with no extension is a dBASE table, and no INFO folder is left beside it",
      got.getOutput(0).lower().endswith("rain.dbf") and os.path.exists(os.path.join(folder_out, "rain.dbf"))
      and not os.path.exists(os.path.join(folder_out, "info")), (got.getOutput(0), os.listdir(folder_out)))

shutil.rmtree(weather_stand_in.FILES, ignore_errors=True)
arcpy.management.ClearWorkspaceCache()
check("the user's own Weather Station Data settings file was not touched", REAL_BEFORE == (
    os.path.isfile(REAL_SETTINGS), os.path.getmtime(REAL_SETTINGS) if os.path.isfile(REAL_SETTINGS) else None))
shutil.rmtree(work, ignore_errors=True)
print("%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
