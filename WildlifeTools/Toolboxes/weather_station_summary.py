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

"""A table of weather station data for the stations themselves, or for other points.

Asked for by Jeff Jenness on 17 December 2026: the counterpart of Summarize PRISM Data for Features
(``prism_summary.py``) and Summarize ERA5 Data for Features (``era5_summary.py``) for the station points and
the table of values that Weather Station Data writes (``weather_stations.py``). His decisions of 17 and 18
December 2026 are the rules below.

WHAT IT READS. The station points and the DAILY or MONTHLY table of one Weather Station Data run (an hourly
table is refused: a daily run already holds the days built from hourly reports). A value that is Null, an
empty cell or -999 is no value. The records that the two layers show are the ones used (selections and
definition queries).

TIME FIRST, AT EACH STATION. A daily table is made into months exactly as Weather Station Data makes them
(``weather_stations.month_from_days``: NOAA's Global Summary of the Month). Months are made into longer
periods: a mean is the mean of the months' means, EACH MONTH WEIGHTED BY ITS NUMBER OF DAYS (Jeff, 18
December 2026: "people would be more interested in the mean variable itself, rather than the mean of a bunch
of differently-sized months"; the PRISM and ERA5 summary tools do the same; NOAA's own year is the plain
mean of its months, NCEI 2020, section 2.2, so a year here can differ a little from NOAA's); a total is
their sum, an extreme the highest or lowest of them, a count of days their sum, a mean direction the mean of
the months' unit vectors weighted by their days. As NOAA's year, a period is missing when any of its months
is, unless the caller keeps incomplete periods; then every value says how many months it lacks (``_MoMis``)
and how many of the period's days have no value (``_Mis``), and an average across the years says how many of
its years lack months (``_yinc``).

MONTHS FIRST, WHERE INCOMPLETE PERIODS ARE KEPT AND SOMETHING IS ESTIMATED (Jeff, 24 December 2026: "If it is
an objectively better choice, make that change"). A station's kept year may be made of 12 months or of 2, and
stations' years combined at a point would weigh the two as if both were whole. For a period longer than a
month each month is therefore estimated at the point from the stations that have that month, and the point's
months are made into the period (``Result.months_first``); the accuracy test does the same and compares an
estimate with a record made of the same months. Trial 10 (seven regions, 2023 and 2024, leave-one-out): part
years combined stations first gave a year's precipitation 110 mm low on average (MAE 175 mm), months first 18
mm low (MAE 114 mm), and whole years only, which stays the rule with nothing kept, 2 mm low (MAE 119 mm).

THEN IN SPACE. At a point that is not a station a value is estimated from the stations that have that value
for that period: the nearest one alone, or the mean of the nearest N within a maximum distance, each
weighted by 1 / distance ** power (inverse distance weighting; power 2 unless the caller says otherwise).
Distances are on the WGS 84 ellipsoid. A point with no such station within the distance has no value.
  - Temperatures can be adjusted for the difference in elevation between the point and each station, by
    rates the caller enters (degrees C per 1,000 m): one for the daily maximum (and the period's highest),
    one for the daily minimum (and the period's lowest), their average for the mean temperature. A rate is
    never worked out from the stations (Jeff, 18 December 2026).
  - A mean wind direction is the direction of the weighted mean of the stations' unit vectors, never a
    mean of degrees.
  - One day's precipitation is first judged wet or dry, after Daymet (Thornton, Running and White 1997:
    221-222): wet when the weighted share of the stations that recorded precipitation is 0.5 or more, and
    then the weighted mean of the wet stations only.
  - A count of days over or under a threshold is taken at each station first, after the station's daily
    temperatures are moved to the point's elevation, and the counts are then blended. It is never counted
    from blended daily values.
  - Station-level pressure, the direction of a fastest wind, times of day, multiday totals and weather types
    are given at the stations only.

HOW GOOD THE ESTIMATES ARE. Every station is estimated from the other stations with the run's own settings
and compared with what it recorded (leave-one-out cross-validation, as Thornton et al. 1997: 227 and Stahl
et al. 2006: 231): the number of values tested, the mean absolute error, the bias and the root mean squared
error of every element, and optionally a table with a row for each station and element.

Only the Python standard library and numpy are used by the calculations; arcpy (and GDAL, for an elevation
raster) is touched only by ``read_stations``, ``read_points``, ``read_table``, ``raster_elevations``,
``write_table``, ``write_accuracy``, ``stamp_metadata``, ``outline`` and ``run``. All of them ship with
ArcGIS Pro.
"""

import collections
import datetime
import math
import os
import re
import time

import numpy as np

import gbif_occurrences as G
import prism_summary as P
import weather_stations as W

Cancelled = G.Cancelled
n0 = G.n0

TOOL = "Summarize Weather Station Data for Features"


class StationSummaryError(Exception):
    """A plain sentence for the person running the tool."""


# ---------------------------------------------------------------------------
#  the choices, as the dialog words them
# ---------------------------------------------------------------------------
DAILY, MONTHLY = W.STEP_DAILY, W.STEP_MONTHLY
S_EACH, S_MONTH, S_SEASON, S_YEAR = P.S_EACH, P.S_MONTH, P.S_SEASON, P.S_YEAR
S_WATER, S_YEAR_FROM, S_OWN, S_ALL = P.S_WATER, P.S_YEAR_FROM, P.S_OWN, P.S_ALL
SUMMARIES = P.SUMMARIES
L_LONG, L_WIDE, LAYOUTS = P.L_LONG, P.L_WIDE, P.LAYOUTS
YEAR_KEYS, YEAR_WORDS = P.YEAR_KEYS, P.YEAR_WORDS

M_WEIGHTED = "The nearest stations, weighted by distance"
M_NEAREST = "The nearest station alone"
METHODS = [M_WEIGHTED, M_NEAREST]

E_FIELD = "A field of the points"
E_RASTER = "An elevation raster"
E_Z = "The Z values of the points"
ELEV_SOURCES = [E_FIELD, E_RASTER, E_Z]

# the units offered for the farthest distance to a station: lengths on the ground, never degrees
DISTANCE_UNITS = ("Kilometers", "Meters", "Miles", "Feet", "Yards", "NauticalMiles")
U_M, U_FT, U_FTUS = "Meters", "Feet", "US survey feet"
ELEV_UNITS = collections.OrderedDict([(U_M, 1.0), (U_FT, 0.3048), (U_FTUS, 1200.0 / 3937.0)])

C_ABOVE, C_BELOW = "at or above", "at or below"
CONDITIONS = [C_ABOVE, C_BELOW]
NAME_MOST = 64                       # the characters a count's column name may have (the user gives it)
DBF_NAME_MOST = 10                   # those a dBASE table keeps: see count_names_problem

DEFAULT_N = 5                        # stations blended (the trial of 17 December 2026: no gain past five)
MAX_N = 20                           # the most: their IDs, comma-separated, fit a dBASE text column (254)
IDS_MOST = 21                        # the IDs listed of a period estimated month by month (as many as fit 254)
DEFAULT_KM = 50.0                    # the maximum distance
DEFAULT_POWER = 2.0                  # weight = 1 / distance ** power
POWER_RANGE = (0.0, 6.0)
RATE_MAX = 7.0                       # degrees C the daily maximum falls for every 1,000 m of climb
RATE_MIN = 3.0                       # and the daily minimum
POP_CRIT = 0.5                       # a day is wet when this share of the weighted stations is wet
MIN_KM = 0.001                       # a station nearer than this is taken to be at 1 m
PAIR_DZ = 200.0                      # meters apart in elevation, for the rate the run's stations imply
FIRST_PICK = 3                       # neighbors looked at first: FIRST_PICK * N + 10

ADJ_MAX, ADJ_MIN, ADJ_AVG = "max", "min", "avg"
ADJUSTED = {"TMAX": ADJ_MAX, "EMXT": ADJ_MAX, "TMIN": ADJ_MIN, "EMNT": ADJ_MIN, "TAVG": ADJ_AVG, "TAXN": ADJ_AVG}
STATIONS_ONLY = {"ASTP": "station-level pressure depends on the station's own elevation"}
PERIOD_EXTREMES = {"EMXT": "Highest temperature of the period", "EMNT": "Lowest temperature of the period",
                   "EMXP": "Highest daily precipitation of the period",
                   "EMSN": "Highest daily snowfall of the period", "EMSD": "Highest daily snow depth of the period"}
# NOAA's rule for a month of a count of days: that of a total where the element is added up or is a depth
# (no more than 5 days without a value), that of a temperature for every other element (no more than 5 days,
# and no more than 3 in a row).
TOTAL_FAMILIES = ("total", "depth")

THORNTON_1997 = ("Thornton, P.E., S.W. Running, and M.A. White, 1997: Generating surfaces of daily meteorological "
                 "variables over large regions of complex terrain. Journal of Hydrology, 190, 214-251, "
                 "doi:10.1016/S0022-1694(96)03128-9.")
STAHL_2006 = ("Stahl, K., R.D. Moore, J.A. Floyer, M.G. Asplin, and I.G. McKendry, 2006: Comparison of approaches "
              "for spatial interpolation of daily air temperature in a large region with complex topography and "
              "highly variable station density. Agricultural and Forest Meteorology, 139, 224-236, "
              "doi:10.1016/j.agrformet.2006.07.004.")


def month_number(text, default=None):
    return P.month_number(text, default)


def as_day(value):
    """A date of the table as a datetime.date; None when it is not one."""
    if value is None:
        return None
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    text = str(value).strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y %H:%M:%S",
                "%m/%d/%Y", "%Y%m%d"):
        try:
            return datetime.datetime.strptime(text[:19] if "S" in fmt else text[:10], fmt).date()
        except ValueError:
            continue
    return None


def number(value):
    """A value of the table as a float; None for no value: Null, an empty cell, text that is no number, and
    -999, which a dBASE table holds in place of Null (Jeff, 17 December 2026)."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, str):
        value = value.strip()
        if not value:
            return None
        try:
            value = float(value)
        except ValueError:
            return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if v != v or abs(v + 999.0) < 1e-9 or abs(v) == float("inf"):
        return None
    return v


def _month_first(day):
    return datetime.date(day.year, day.month, 1)


def _next_month(day):
    return datetime.date(day.year + (day.month == 12), day.month % 12 + 1, 1)


# ---------------------------------------------------------------------------
#  what the table holds, as arrays
# ---------------------------------------------------------------------------
class Raw(object):
    """The values of a table: ``values[column]`` is an array of (time steps, stations), NaN where there is no
    value. ``dates`` holds the first day of EVERY time step from the first to the last, none left out;
    ``sids`` the station IDs in the order of the arrays' columns. For a daily table ``built`` is True where
    the day was built from hourly reports."""

    def __init__(self, step, sids, dates, values, built=None):
        self.step = step
        self.sids = list(sids)
        self.dates = list(dates)
        self.values = values
        self.built = built
        self.prcp_skip = None        # of days: True where the day's precipitation is left out of a total (its
        #                              24-hour total lies mostly in the day before: weather_stations.seam_precip)
        self.rows = 0                # rows of the table that were used
        self.other = 0               # rows of stations that are not among the station points
        self.outside = 0             # rows outside the dates asked for
        self.unknown = []            # numeric columns that are not elements of Weather Station Data
        self.failed = 0              # values that failed NOAA's checks and were left out

    @property
    def codes(self):
        return list(self.values)

    def silent(self):
        """The IDs of the stations that have no value at all. The companions of a month's value (its days
        missing, its days inside multiday totals) are not values of the weather: a station whose months all
        lack too many days has rows that hold nothing but those (seen in Jeff's Wyoming run, 19 December
        2026: two such stations were left out of the table without a word)."""
        has = np.zeros(len(self.sids), bool)
        for name, a in self.values.items():
            if name.endswith(("_Mis", "_Acc")):
                continue
            has |= np.isfinite(a).any(axis=0)
        return [s for s, h in zip(self.sids, has) if not h]


def _key(step, day):
    """A time step as a whole number: a day's ordinal, or year * 12 + month - 1 of a month."""
    return day.toordinal() if step == DAILY else day.year * 12 + day.month - 1


def _key_date(step, key):
    if step == DAILY:
        return datetime.date.fromordinal(int(key))
    return datetime.date(int(key) // 12, int(key) % 12 + 1, 1)


MOST_YEARS = 400                     # a table said to span more is taken to hold a date that is not one


def raw_from_keys(step, sids, station, keys, columns, built=None, date_from=None, date_to=None, skipped=None):
    """A Raw from columns of a table: ``station`` the number of each row's station among ``sids`` (-1 for a
    station that is not one of them), ``keys`` its time step (_key), ``columns`` {column: an array of the
    rows' values, NaN where there is none}, ``built`` True where a day was built from hourly reports,
    ``skipped`` True where a day's precipitation is left out of a total (Raw.prcp_skip). -999 is no value. Rows of other stations and of other dates are counted and left out; of two rows of the same
    station and time step the later one counts. Of a table of months, every month that the dates asked for
    touch is used."""
    d0, d1 = as_day(date_from), as_day(date_to)
    if d0 is not None and d1 is not None and d0 > d1:
        raise StationSummaryError("The first day is later than the last day.")
    station = np.asarray(station, np.int64)
    keys = np.asarray(keys, np.int64)
    mine = station >= 0
    inside = np.ones(len(keys), bool)
    if d0 is not None:
        inside &= keys >= _key(step, d0)
    if d1 is not None:
        inside &= keys <= _key(step, d1)
    use = mine & inside
    count = len(sids)
    if not use.any():
        raw = Raw(step, sids, [], {}, np.zeros((0, count), bool) if step == DAILY else None)
        raw.other, raw.outside = int((~mine).sum()), int((mine & ~inside).sum())
        return raw
    j, t = station[use], keys[use]
    lo, hi = int(t.min()), int(t.max())
    steps = hi - lo + 1
    if steps > MOST_YEARS * (366 if step == DAILY else 12):
        raise StationSummaryError(
            "The table of values spans {} to {}, more than {} years: one of its dates is not a date of the "
            "record. Give the first and last day to use.".format(_key_date(step, lo), _key_date(step, hi),
                                                                MOST_YEARS))
    dates = [_key_date(step, k) for k in range(lo, hi + 1)]
    arrays = collections.OrderedDict()
    for code, col in columns.items():
        v = np.asarray(col, float)[use]
        with np.errstate(invalid="ignore"):
            ok = np.isfinite(v) & (np.abs(v + 999.0) > 1e-9)
        if not ok.any():
            continue
        a = np.full((steps, count), np.nan)
        a[t[ok] - lo, j[ok]] = v[ok]
        arrays[code] = a
    built_at = skip_at = None
    if step == DAILY:
        built_at = np.zeros((steps, count), bool)
        if built is not None:
            b = np.asarray(built, bool)[use]
            built_at[t[b] - lo, j[b]] = True
        if skipped is not None:
            k = np.asarray(skipped, bool)[use]
            if k.any():
                skip_at = np.zeros((steps, count), bool)
                skip_at[t[k] - lo, j[k]] = True
                prcp = arrays.get("PRCP")
                skip_at &= np.isfinite(prcp) if prcp is not None else False
                if not skip_at.any():
                    skip_at = None
    raw = Raw(step, sids, dates, arrays, built_at)
    raw.prcp_skip = skip_at
    raw.rows, raw.other, raw.outside = int(use.sum()), int((~mine).sum()), int((mine & ~inside).sum())
    return raw


def raw_from_rows(step, sids, rows, date_from=None, date_to=None):
    """A Raw from rows of (station ID, day, {column: value}, built from hours[, the row's Prcp_How]). ``day``
    is the day of a daily row and any day of the month of a monthly row. See raw_from_keys."""
    col_of = {s: j for j, s in enumerate(sids)}
    station, keys, built, kept, skipped = [], [], [], [], []
    for sid, day, values, was_built, *more in rows:
        day = as_day(day)
        if day is None:
            continue
        station.append(col_of.get(sid, -1))
        keys.append(_key(step, day))
        built.append(bool(was_built))
        skipped.append(W.seam_left_out(more[0]) if more else False)
        kept.append(values)
    columns = collections.OrderedDict()
    for i, values in enumerate(kept):
        for code, v in values.items():
            v = number(v)
            if v is None:
                continue
            c = columns.get(code)
            if c is None:
                c = columns[code] = np.full(len(kept), np.nan)
            c[i] = v
    return raw_from_keys(step, sids, station, keys, columns, built, date_from, date_to, skipped)


def seam_words(raw):
    """What a run says of the days whose precipitation it leaves out of the totals (Raw.prcp_skip), or None."""
    skip = getattr(raw, "prcp_skip", None)
    if skip is None or not skip.any():
        return None
    n, m = int(skip.sum()), int(skip.any(axis=0).sum())
    return ("{} at {} hold{} a 24-hour precipitation total of which more than {} hours are also in the day "
            "before: the first day built from hourly reports after the station's daily record ends (the "
            "Prcp_How column of the table of values says how many hours). {} precipitation is left out of the "
            "totals and of the counts of days here, as it is in the months of the Weather Station Data tool: "
            "the day before holds most of that rain.".format(
                "1 day" if n == 1 else "{:,} days".format(n), "1 station" if m == 1 else "{:,} stations".format(m),
                "s" if n == 1 else "", W.SEAM_MOST_SHARED, "Its" if n == 1 else "Their"))


def months_of_days(raw, cancelled=None, tick=None):
    """A Raw of months from a Raw of days. Every month of every station is made by Weather Station Data's own
    code (weather_stations.month_from_days), so a table of days gives the months that a monthly run of that
    tool writes: NOAA's Global Summary of the Month."""
    if raw.step != DAILY:
        return raw
    months = []
    if raw.dates:
        d = _month_first(raw.dates[0])
        while d <= raw.dates[-1]:
            months.append(d)
            d = _next_month(d)
    month_of_day = np.array([(d.year - months[0].year) * 12 + d.month - months[0].month for d in raw.dates],
                            int) if months else np.zeros(0, int)
    S, M = len(raw.sids), len(months)
    arrays = {}

    def put(code, i, j, v):
        a = arrays.get(code)
        if a is None:
            a = arrays[code] = np.full((M, S), np.nan)
        a[i, j] = v

    codes = raw.codes
    for j, sid in enumerate(raw.sids):
        if cancelled is not None and cancelled():
            raise Cancelled()
        if tick is not None and j % 20 == 0:
            tick(j, S)
        column = {c: raw.values[c][:, j] for c in codes}
        have = [c for c in codes if np.isfinite(column[c]).any()]
        if not have:
            continue
        seen = np.zeros(len(raw.dates), bool)
        for c in have:
            seen |= np.isfinite(column[c])
        rows = {}
        for t in np.nonzero(seen)[0]:
            r = W.DayRow(sid, sid, raw.dates[t], "")
            for c in have:
                v = column[c][t]
                if v == v:
                    r.values[c] = float(v)
            # a whole day of wind built from hourly reports with no gust has no gust to report: it is not a
            # missing day (weather_stations.day_from_hours marks it so; the table does not say, so it is
            # read from the row: built from hours, a mean wind speed, no gust)
            if raw.built is not None and raw.built[t, j] and "AWND" in r.values and "WSFG" not in r.values:
                r.quiet.add("WSFG")
            # the first day built from hourly reports after a daily record, whose 24-hour total lies mostly in
            # the day before: left out of the month's total, as in a monthly run of Weather Station Data
            if raw.prcp_skip is not None and raw.prcp_skip[t, j]:
                r.month_skip = True
            rows[r.day] = r
        for i in sorted(set(month_of_day[seen].tolist())):
            m = W.month_from_days(sid, rows, months[i].year, months[i].month, have)
            for c, v in m.values.items():
                if v is not None:
                    put(c, i, j, v)
            for c, v in m.missing.items():
                put(c + "_Mis", i, j, v)
            for c, v in m.accumulated.items():
                put(c + "_Acc", i, j, v)
    out = Raw(MONTHLY, raw.sids, months, arrays)
    out.rows, out.other, out.outside, out.unknown, out.failed = raw.rows, raw.other, raw.outside, raw.unknown, \
        raw.failed
    return out


# ---------------------------------------------------------------------------
#  the columns of values
# ---------------------------------------------------------------------------
class Col(object):
    """A column of values. ``name`` is its name in the table, ``stem`` what its companion columns begin with
    (TMAX_N, TMAX_IDs ...), ``element`` the element the user chose it by. ``kind`` says how months are made
    into a longer period: mean, sum, highest, lowest, vector (a direction), dirof (the direction that goes
    with a highest wind), day (a day's value as it is). ``adjust`` says which rate moves it with elevation."""

    def __init__(self, name, element, kind, label, units, stem=None):
        self.name = name
        self.stem = stem or name
        self.element = element
        self.kind = kind
        self.label = label
        self.units = units
        self.adjust = None
        self.estimable = True
        self.why_not = ""
        self.partner = None          # dirof: the column of the speed
        self.mis = None              # the array of days missing that goes with it
        self.acc = None              # and of days inside multiday totals
        self.wet_dry = False         # a day's precipitation: wet or dry first
        self.count = None            # a DayCount
        self.no_chart = ""           # why no chart is made of it (a day's weather type, a time of day)

    @property
    def direction(self):
        return self.kind in ("vector", "dirof")


def base_of(code):
    """The element that a monthly column belongs to: TMAX for EMXT, WSFG for WDFG."""
    for base, (ext, _words) in W.MONTH_EXTREMES.items():
        if code == ext:
            return base
    el = W.element(code)
    if el is not None and el.family == "dir" and el.partner:
        return el.partner
    return code


def element_label(code):
    """An element as the dialog lists it: 'TMAX: Highest temperature of the day (degrees C)'."""
    if code == "TAVG":
        return "TAVG: Mean temperature (degrees C)"
    el = W.element(code)
    return "{}: {}".format(code, el.alias if el is not None else code)


def code_of(label):
    """The element code of a dialog label, or of a bare code."""
    return str(label or "").split(":")[0].strip().strip("'\"").upper()


def elements_of(codes, step, each_day=False):
    """The elements that can be chosen from a table with these columns, in the table's order. ``each_day``:
    the days of a daily table as they are; otherwise months and longer periods."""
    codes = [c for c in codes if not c.endswith(("_Mis", "_Acc"))]
    if step == DAILY and each_day:
        return W.element_order([c for c in codes if W.element(c) is not None])
    monthly = [c for c, _a in W.month_codes(codes)] if step == DAILY else codes
    bases = []
    for c in monthly:
        if c.endswith(("_Mis", "_Acc")):
            continue
        b = base_of(c)
        if b not in bases:
            bases.append(b)
    known = W.element_order([b for b in bases if b != "TAVG"])
    if "TAVG" in bases:
        k = known.index("TMIN") + 1 if "TMIN" in known else len(known)
        known.insert(k, "TAVG")
    return known


def _not_estimable(col, family):
    if col.name in STATIONS_ONLY:
        return STATIONS_ONLY[col.name]
    if col.kind == "dirof":
        return "the direction of a fastest wind belongs to the station that recorded it"
    if family == "count":
        return "a weather type is a code of the station's own report"
    if family == "none" and col.name not in ("TAVG",):
        return "a time of day, a multiday total and its number of days belong to the station's own record"
    return ""


def month_columns(codes, chosen=None):
    """The columns of values that months and longer periods have, for the monthly columns ``codes``; only
    those of the elements ``chosen`` when given."""
    present = set(codes)
    out = []
    order = []
    for c in elements_of([c for c in codes], MONTHLY):
        order.append(c)
        for base, (ext, _w) in W.MONTH_EXTREMES.items():
            if base == c and ext in present:
                order.append(ext)
        el = W.element(c)
        if el is not None and el.partner and el.family == "max" and el.partner in present:
            order.append(el.partner)
    for ext in ("EMSD",):                      # a month of snow depth has only its highest day
        if ext in present and ext not in order:
            order.append(ext)
    for code in order:
        if code not in present:
            continue
        element = base_of(code)
        if chosen is not None and element not in chosen:
            continue
        el = W.element(code)
        family = el.family if el is not None else None
        if code in PERIOD_EXTREMES:
            base_el = W.element(base_of(code))
            col = Col(code, element, "lowest" if code == "EMNT" else "highest", PERIOD_EXTREMES[code],
                      base_el.units if base_el is not None else "")
        elif code == "TAVG":
            col = Col(code, element, "mean", "Mean temperature: (mean daily highest + mean daily lowest) / 2",
                      "degrees C")
        elif el is None or family == "none":
            continue
        else:
            kind = {"tmax": "mean", "tmin": "mean", "mean": "mean", "total": "sum", "sunshine": "sum",
                    "max": "highest", "dir": "dirof", "mdir": "vector", "count": "sum"}.get(family)
            if kind is None:
                continue
            how = {"tmax": "Mean of the days' highest temperatures", "tmin": "Mean of the days' lowest temperatures",
                   "total": "Total: " + el.label, "sunshine": "Total: " + el.label,
                   "max": "Highest: " + el.label, "count": "Days with: " + el.label.replace(" (1 = reported)", ""),
                   "mdir": el.label, "dir": el.label}.get(family) or (
                       el.label if el.label.startswith("Mean ") else "Mean: " + el.label)
            col = Col(code, element, kind, how, "days" if family == "count" else el.units)
            if family == "dir":
                col.partner = el.partner
        col.adjust = ADJUSTED.get(code)
        col.why_not = _not_estimable(col, family)
        col.estimable = not col.why_not
        # the days missing of a highest or lowest value are those of its element (TMAX_Mis for EMXT); a month
        # of snow depth has only its highest day, and the days with no depth
        mis_of = "SNWD" if code == "EMSD" else None if code in PERIOD_EXTREMES else code
        if mis_of and mis_of + "_Mis" in present and col.kind != "dirof":
            col.mis = mis_of + "_Mis"
        if code + "_Acc" in present:
            col.acc = code + "_Acc"
        out.append(col)
    return out


def day_columns(codes, chosen=None):
    """The columns of values that the days of a daily table have, as they are."""
    out = []
    for code in W.element_order([c for c in codes if W.element(c) is not None]):
        if chosen is not None and code not in chosen:
            continue
        el = W.element(code)
        kind = "vector" if el.family == "mdir" else "dirof" if el.family == "dir" else "day"
        col = Col(code, code, kind, el.label, el.units)
        col.partner = el.partner if el.family == "dir" else None
        col.adjust = ADJUSTED.get(code)
        col.why_not = _not_estimable(col, el.family)
        col.estimable = not col.why_not
        col.wet_dry = code == "PRCP"
        if el.family == "count":
            col.no_chart = NO_CHART_TYPE
        elif code in TIMES_OF_DAY:
            col.no_chart = NO_CHART_TIME
        out.append(col)
    return out


# ---------------------------------------------------------------------------
#  counts of days over or under a threshold
# ---------------------------------------------------------------------------
class DayCount(object):
    """The number of days of a period on which an element is at or above, or at or below, a value. ``days``
    is the element's array of days (days, stations); ``bounds`` the first and one-past-last day of every
    month in that array (the array's own first and last month may be cut short); ``valid`` and ``missing``
    say, for every month and station, whether NOAA's rule for a month of the element is met and how many
    days have no value."""

    def __init__(self, name, element, condition, value, stem):
        self.name = name
        self.element = element
        self.condition = condition
        self.value = float(value)
        self.stem = stem
        self.days = None
        self.bounds = []
        self.starts = np.zeros(0, int)
        self.valid = None
        self.missing = None

    def words(self):
        el = W.element(self.element)
        return "Days with {} {} {:g}{}".format(self.element, self.condition, self.value,
                                               " " + _short_units(el.units) if el is not None and el.units else "")

    def meets(self, block):
        with np.errstate(invalid="ignore"):
            return block >= self.value if self.condition == C_ABOVE else block <= self.value

    def prepare(self, raw_days, months):
        """Reads the element's days and works out which months hold a count."""
        el = W.element(self.element)
        days = raw_days.values.get(self.element)
        S = len(raw_days.sids)
        if days is None:
            days = np.full((len(raw_days.dates), S), np.nan)
        skip = getattr(raw_days, "prcp_skip", None)
        if self.element == "PRCP" and skip is not None:
            # as in the month's total (months_of_days): a day whose 24-hour total lies mostly in the day before
            # is a day with a value, and that value is 0, so a day of rain is not counted under two days
            days = np.where(skip & np.isfinite(days), 0.0, days)
        self.days = days
        # as the months' days missing: none for a station that never records the element, nor for a month in
        # which the station has no row at all
        seen = np.zeros(days.shape, bool)
        for a in raw_days.values.values():
            seen |= np.isfinite(a)
        never = ~np.isfinite(days).any(axis=0)
        # a whole day of wind built from hourly reports with no gust has no gust to report: it is not a missing
        # day, as it is none in the month's own highest gust (months_of_days). It has no value either, so it is
        # a day neither at or above nor at or below the value asked for. (The review of 24 December 2026: a
        # month had its highest gust and no count of its days of gusts.)
        quiet = np.zeros(days.shape, bool)
        built = getattr(raw_days, "built", None)
        wind = raw_days.values.get("AWND")
        if self.element == "WSFG" and built is not None and wind is not None:
            quiet = np.asarray(built, bool) & np.isfinite(wind) & ~np.isfinite(days)
        first = raw_days.dates[0] if raw_days.dates else None
        self.bounds = []
        self.valid = np.zeros((len(months), S), bool)
        self.missing = np.full((len(months), S), np.nan)
        total_rule = el is not None and el.family in TOTAL_FAMILIES
        T = len(raw_days.dates)
        for i, m in enumerate(months):
            length = (_next_month(m) - m).days
            a = (m - first).days
            b = a + length
            a0, b0 = max(a, 0), min(b, T)
            self.bounds.append((a0, max(b0, a0)))
            block = days[a0:b0] if b0 > a0 else np.zeros((0, S))
            miss = ~np.isfinite(block)
            valued = block.shape[0] - miss.sum(axis=0)       # the days that have a value
            if b0 > a0:
                miss = miss & ~quiet[a0:b0]
            n = length - (block.shape[0] - miss.sum(axis=0))
            run = np.zeros(S, int)
            longest = np.zeros(S, int)
            lead = a0 - a                                # days of the month before the table's first day
            if lead > 0:
                run = run + lead
                longest = np.maximum(longest, run)
            for row in miss:
                run = np.where(row, run + 1, 0)
                longest = np.maximum(longest, run)
            tail = b - b0                                # and after its last
            if tail > 0:
                longest = np.maximum(longest, run + tail)
            ok = (n <= 5) if total_rule else ((n <= 5) & (longest <= 3))
            ok &= valued > 0
            self.valid[i] = ok
            rowed = seen[a0:b0].any(axis=0) if b0 > a0 else np.zeros(S, bool)
            self.missing[i] = np.where(rowed & ~never, n, np.nan)
        self.starts = np.array([a for a, _b in self.bounds], int)

    def counts(self, columns=None, shift=None):
        """The count of every month for the stations ``columns`` (all of them when None), after ``shift`` is
        added to each station's days: an array of (months, stations), NaN where the month holds no count."""
        days = self.days if columns is None else self.days[:, columns]
        valid = self.valid if columns is None else self.valid[:, columns]
        if shift is not None:
            days = days + shift[None, :]
        hit = self.meets(days)
        if not hit.shape[0]:
            return np.full(valid.shape, np.nan)
        # the months tile the days, each with a day at least: one sum for each month
        out = np.add.reduceat(hit.astype(float), self.starts, axis=0)
        out[~valid] = np.nan
        return out


def _short_units(units):
    return {"degrees C": "deg C", "percent": "%"}.get(units, (units or "").split(",")[0])


def _count_rows(spec):
    """The rows of the counts of days asked for, each of four cells (element, condition, value, name of the
    column or nothing): from a list of rows, or from the same as text with the rows apart by semicolons."""
    if not spec:
        return []
    if isinstance(spec, str):
        rows = []
        for part in spec.split(";"):
            part = part.strip()
            if not part:
                continue
            m = re.match(r"""^(?:'([^']*)'|"([^"]*)"|(\S+))\s+(?:'([^']*)'|"([^"]*)"|(at or above|at or below))\s+"""
                         r"""(\S+)(?:\s+(\S+))?\s*$""", part)
            if not m:
                raise StationSummaryError("\"{}\" is not a count of days. Give an element, \"at or above\" or \"at or "
                                          "below\", and a value.".format(part))
            g = m.groups()
            rows.append([g[0] or g[1] or g[2], g[3] or g[4] or g[5], g[6], g[7]])
        spec = rows
    return [(list(row) + [None] * 4)[:4] for row in spec]


def _count_name(row, k):
    """The name of the column of count number ``k``: the one given, or Days_ and the number."""
    name = str(row[3] or "").strip().strip("'\"") or "Days_{}".format(k)
    return "Days_{}".format(k) if name in ("#", "''", '""') else name


# The names a table of this tool has for its own columns, and the endings of the columns that go with a column
# of values (TMAX_Mis, D1_N ...): a count of days cannot be named as one of them (the review of 24 December
# 2026: a count named Year became Year_1 without a word, and one named as the points' ID field took that
# column's place).
TABLE_COLUMNS = ("Station_ID", "Feat_OID", "Period", "Start_Date", "End_Date", "Year", "N_Months", "Period_No",
                 "First_Year", "Last_Year", "N_Years", "OBJECTID", "OID", "FID", "Shape", "Field1")
COMPANIONS = ("Mis", "MoMis", "Acc", "N", "ID", "IDs", "km", "kmNr", "kmAv", "kmMx", "dz", "ylo", "yhi", "ysd",
              "yn", "yinc")


def reserved_name(name):
    """Why a count of days cannot have this name (the end of a sentence), or None when it can: the name of
    one of the table's own columns, or of a column that goes with an element or with a count (TMAX_N,
    D1_Mis)."""
    low = str(name).lower()
    if low in set(c.lower() for c in TABLE_COLUMNS):
        return "is the name of one of the table's own columns"
    stem, _sep, tail = str(name).rpartition("_")
    if stem and tail.lower() in set(c.lower() for c in COMPANIONS) and (
            W.element(stem.upper()) is not None or stem.upper() in PERIOD_EXTREMES or stem.upper() == "TAVG"
            or re.match(r"^[Dd]\d+$", stem)):
        return "is a name the table keeps for a column that goes with {}".format(stem)
    return None


def count_names_problem(spec, out_table, layout=L_LONG, id_field=None):
    """Why the name given to a count of days cannot be a column of the table asked for (a sentence), or None
    when every name can. The user gives these names, and how long one may be is the table's affair: a dBASE
    table keeps ten characters of a column's name; a geodatabase table, a memory table and a .csv file take the
    whole of it. For those ArcGIS itself is asked (arcpy.ValidateFieldName), which also knows the words a
    geodatabase keeps for itself (Order, Select, Table) and the limit of an enterprise geodatabase. Nothing
    is said where the table cannot be judged: no name of a table yet, a model variable in it, or a workspace
    that is not there (ArcGIS judges a missing workspace as a folder, ten characters: measured 24 December
    2026). A dBASE table with a row for each feature names its columns from D1, D2 ..., so the name given is
    no column of it. ``id_field``: the field of the points that the table copies, whose name a count cannot
    have."""
    try:
        rows = _count_rows(spec)
    except StationSummaryError:
        return None                                              # parse_day_counts says what is wrong
    if not rows:
        return None
    import mahalanobis as _mh
    path = str(out_table or "").strip().strip("'\"").rstrip("\\/")
    judged = bool(path) and not _mh.has_model_variable(path)
    final = _mh.one_file_database_table(_mh.dbf_table_path(path)) if judged else ""
    dbf = judged and _mh.is_dbf_table(final)
    if dbf and layout == L_WIDE:
        return None
    names = [(k, _count_name(row, k)) for k, row in enumerate(rows, 1)]
    names = [(k, n) for k, n in names if re.match(r"^[A-Za-z][A-Za-z0-9_]*$", n) and len(n) <= NAME_MOST]
    if id_field:
        # the field as the table names it: of a joined layer, the part after the last dot
        own = set(x.lower() for x in (str(id_field), str(id_field).split(".")[-1]) if x)
        for k, name in names:
            if name.lower() in own or (dbf and name.lower()[:DBF_NAME_MOST] in set(o[:DBF_NAME_MOST] for o in own)):
                return ("Count of days {}: {} is the name of the points' ID field, which the table copies. Give "
                        "the count another name.".format(k, name))
    if not judged:
        return None
    if dbf:
        for k, name in names:
            if len(name) > DBF_NAME_MOST:
                return ("Count of days {}: the name {} has {} characters, and a dBASE table keeps {} of a "
                        "column's name. Give a shorter name, or write the table to a geodatabase or as "
                        "comma-separated text (.csv), which take a name of up to {} characters.".format(
                            k, name, len(name), DBF_NAME_MOST, NAME_MOST))
    ws = "memory" if _mh.is_csv_table(final) else os.path.dirname(final.replace("/", "\\").rstrip("\\"))
    try:
        import arcpy
        if ws.lower() not in ("memory", "in_memory") and not arcpy.Exists(ws):
            return None
        for k, name in names:
            legal = arcpy.ValidateFieldName(name, ws)
            if legal == name:
                continue
            if len(legal) < len(name):
                return ("Count of days {}: the name {} has {} characters, and the workspace of the output "
                        "table keeps {} of a column's name. Give a shorter name.".format(k, name, len(name),
                                                                                         len(legal)))
            return ("Count of days {}: {} cannot be a column's name in the workspace of the output table "
                    "(ArcGIS would change it to {}). Give another name.".format(k, name, legal))
    except Exception:                                            # noqa: BLE001
        return None
    return None


def parse_day_counts(spec, available):
    """The counts of days asked for, as DayCounts. ``spec`` is a list of rows (element, condition, value,
    name of the column or nothing), or the same as text with the rows apart by semicolons. Raises a plain
    sentence for a row that cannot be used."""
    out, taken = [], set()
    for k, row in enumerate(_count_rows(spec), 1):
        code = code_of(row[0])
        el = W.element(code)
        if el is None or code not in available:
            raise StationSummaryError("Count of days {}: the table of values has no element {}.".format(k, code))
        if el.family in ("count", "dir", "mdir") or (el.family == "none" and code != "TAVG"):
            raise StationSummaryError("Count of days {}: {} is not a quantity that can be at or above a value. "
                                      "Choose a temperature, a precipitation or snow amount, a wind speed or a "
                                      "like element.".format(k, code))
        cond = str(row[1] or "").strip().strip("'\"").lower()
        if cond not in CONDITIONS:
            raise StationSummaryError("Count of days {}: choose \"{}\" or \"{}\".".format(k, C_ABOVE, C_BELOW))
        if row[2] is None or str(row[2]).strip().strip("'\"") in ("", "#"):
            raise StationSummaryError("Count of days {}: give the value that a day's {} is compared with."
                                      .format(k, code))
        value = number(row[2])
        if value is None:
            raise StationSummaryError("Count of days {}: \"{}\" is not a number.".format(k, row[2]))
        name = _count_name(row, k)
        if not re.match(r"^[A-Za-z][A-Za-z0-9_]*$", name) or len(name) > NAME_MOST:
            raise StationSummaryError("Count of days {}: \"{}\" cannot be a column's name. A name begins with a "
                                      "letter and has letters, digits and underscores only, {} characters at most "
                                      "({} in a dBASE table).".format(k, name, NAME_MOST, DBF_NAME_MOST))
        if name.lower() in taken or W.element(name.upper()) is not None or name.upper() in PERIOD_EXTREMES:
            raise StationSummaryError("Count of days {}: the name {} is already the name of another column."
                                      .format(k, name))
        why = reserved_name(name)
        if why:
            raise StationSummaryError("Count of days {}: {} {}. Give the count another name.".format(k, name, why))
        taken.add(name.lower())
        out.append(DayCount(name, code, cond, value, "D{}".format(k)))
    return out


# ---------------------------------------------------------------------------
#  periods, and months made into them at each station
# ---------------------------------------------------------------------------
class Plan(object):
    """The periods of a run: ``periods`` (prism_summary.Period, oldest first), for each the numbers of the
    time steps it is made of (``steps``) and how many it has when none is missing (``expected``).
    ``weights``: the number of days each time step lasts (a month's days; 1 for a day), by which a mean of
    months is weighted."""

    def __init__(self, periods, time_step, summary, n_steps, weights=None):
        self.periods = periods
        self.time_step = time_step
        self.summary = summary
        self.n_steps = int(n_steps)
        self.weights = (np.ones(self.n_steps) if weights is None else np.asarray(weights, float))
        self.steps = [np.array(p.steps, int) for p in periods]
        self.expected = np.array([p.expected for p in periods], int)
        # one time step to a period: nothing to combine
        self.identity = bool(periods) and all(len(s) == 1 for s in self.steps) and bool(
            (self.expected == 1).all())
        self.flat = np.array([s[0] for s in self.steps], int) if self.identity else None
        self._matrix = None

    def __len__(self):
        return len(self.periods)

    def only(self, keep):
        """The plan of the periods for which ``keep`` is true."""
        return Plan([p for p in self.periods if keep(p)], self.time_step, self.summary, self.n_steps,
                    self.weights)

    @property
    def matrix(self):
        """Periods by time steps: 1 where the time step belongs to the period."""
        if self._matrix is None:
            m = np.zeros((len(self.periods), self.n_steps))
            for k, idx in enumerate(self.steps):
                m[k, idx] = 1.0
            self._matrix = m
        return self._matrix

    def sums(self, values, keep_incomplete=False):
        """``combine(values, self, "sum", keep_incomplete)`` in one multiplication, for the counts of days
        that are made anew for every point."""
        ok = np.isfinite(values)
        have = self.matrix @ ok.astype(float)
        total = self.matrix @ np.where(ok, values, 0.0)
        expected = self.expected[:, None]
        good = (have >= expected) | (bool(keep_incomplete) & (have > 0))
        return np.where(good, total, np.nan), expected - have


def plan_periods(dates, time_step, summary, first_month=None, last_month=None, date_from=None, date_to=None):
    """The periods that the time steps beginning on ``dates`` make up (prism_summary.plan_periods)."""
    step = P.C.STEP_DAILY if time_step == DAILY else P.C.STEP_MONTHLY
    d0 = as_day(date_from)
    if d0 is not None and time_step == MONTHLY:
        d0 = _month_first(d0)            # the month that holds the first day is a month of the run
    try:
        periods = P.plan_periods(dates, step, summary, first_month, last_month, d0, as_day(date_to))
    except P.PrismError as e:
        raise StationSummaryError(str(e))
    days = [(_next_month(d) - d).days for d in dates] if time_step == MONTHLY else None
    return Plan(periods, time_step, summary, len(dates), days)


def combine(values, plan, kind, keep_incomplete=False, speed=None):
    """Months made into periods: ``values`` is an array of (months, stations); returns (the periods' values,
    the number of months each lacks). A period has a value when every one of its months has one, or, with
    ``keep_incomplete``, when at least one has. ``kind``: mean (the mean of the months' means, each weighted
    by its number of days: Jeff's decision of 18 December 2026, as the PRISM and ERA5 summary tools; NOAA's own
    year is the plain mean of its months), sum, highest, lowest, vector (the mean of the months' unit vectors,
    each weighted by its days, for a direction), dirof (the direction of the month whose ``speed`` is the
    period's highest)."""
    Pn, S = len(plan), values.shape[1]
    if plan.identity:
        # a period is one time step: its value as it is
        out = values[plan.flat].astype(float)
        if kind == "dirof":
            sp = speed[plan.flat] if speed is not None else np.full(out.shape, np.nan)
            out = np.where(np.isfinite(sp), out, np.nan)
            return out, (~np.isfinite(sp)).astype(float)
        return out, (~np.isfinite(out)).astype(float)
    out = np.full((Pn, S), np.nan)
    lack = np.zeros((Pn, S))
    for k, idx in enumerate(plan.steps):
        block = values[idx] if len(idx) else np.zeros((0, S))
        if kind == "dirof":
            # the direction of the month that holds the period's highest speed; the period has one when it
            # has a highest speed (every month of the speed, or what there is when incomplete periods are kept)
            sp = speed[idx] if (speed is not None and len(idx)) else np.full(block.shape, np.nan)
            oksp = np.isfinite(sp)
            have = oksp.sum(axis=0)
            lack[k] = plan.expected[k] - have
            good = (have >= plan.expected[k]) | (keep_incomplete & (have > 0))
            if block.shape[0] and good.any():
                at = np.where(oksp, sp, -np.inf).argmax(axis=0)
                out[k] = np.where(good, block[at, np.arange(S)], np.nan)
            continue
        ok = np.isfinite(block)
        have = ok.sum(axis=0)
        lack[k] = plan.expected[k] - have
        good = (have >= plan.expected[k]) | (keep_incomplete & (have > 0))
        if not good.any():
            continue
        with np.errstate(invalid="ignore", divide="ignore"):
            if kind == "sum":
                v = np.where(ok, block, 0.0).sum(axis=0)
            elif kind == "highest":
                v = np.where(ok, block, -np.inf).max(axis=0)
            elif kind == "lowest":
                v = np.where(ok, block, np.inf).min(axis=0)
            elif kind == "vector":
                w = ok * plan.weights[idx][:, None]
                r = np.radians(np.where(ok, block, 0.0))
                east, north = (np.sin(r) * w).sum(axis=0), (np.cos(r) * w).sum(axis=0)
                v = np.degrees(np.arctan2(east, north)) % 360.0
                v = np.where(np.hypot(east, north) < 1e-9 * max(1.0, float(w.sum(axis=0).max())), np.nan, v)
            else:
                # each month counts for its days
                w = ok * plan.weights[idx][:, None]
                total = w.sum(axis=0)
                v = (np.where(ok, block, 0.0) * w).sum(axis=0) / np.where(total > 0, total, 1)
        out[k] = np.where(good, v, np.nan)
    return out, lack


def sum_present(values, plan):
    """The sum of what each period's time steps hold, a time step with no value counting as nothing: the days
    missing of a period, from the days missing of its months. NaN where none of the time steps holds a value
    (a station that does not record the element, or has no rows in the period)."""
    if plan.identity:
        return values[plan.flat].astype(float)
    out = np.full((len(plan), values.shape[1]), np.nan)
    ok = np.isfinite(values)
    filled = np.where(ok, values, 0.0)
    for k, idx in enumerate(plan.steps):
        if len(idx):
            out[k] = np.where(ok[idx].any(axis=0), filled[idx].sum(axis=0), np.nan)
    return out


def days_missing(values, plan):
    """The days of each period that have no value, from the days missing of its months (``values``: months by
    features, NaN for a month with no number: no row of the station, or a month that could not be estimated).
    A month with no number has none of its days, and neither has a month of the period that the dates do not
    hold: the days of the period, less the days that have a value. NaN where none of the period's months has
    a number (a station that does not record the element, or has no row in the period). Before 24 December
    2026 a month with no number counted as nothing (sum_present), so a year kept with 4 of its months said 2
    days missing where 247 were (the review of that day)."""
    if plan.identity:
        return values[plan.flat].astype(float)
    out = np.full((len(plan), values.shape[1]), np.nan)
    ok = np.isfinite(values)
    have = np.where(ok, plan.weights[:, None] - np.where(ok, values, 0.0), 0.0)
    for k, idx in enumerate(plan.steps):
        if len(idx):
            p = plan.periods[k]
            total = float((p.end - p.start).days)
            out[k] = np.where(ok[idx].any(axis=0), total - have[idx].sum(axis=0), np.nan)
    return out


def across_the_years(values, plan, kind, lack=None):
    """Each feature's mean of the same period of every year, with its lowest year, highest year, the standard
    deviation of its years (n - 1) and the number of years: ``values`` is an array of (periods, features);
    returns (rows, {key: array of (groups, features)}). A direction has the mean of its years' unit vectors
    and no lowest, highest or standard deviation. ``lack`` (periods by features: the months each period
    lacks, when periods that lack months are kept) adds ``yinc``: how many of the years averaged lack
    months."""
    periods = plan.periods
    groups = sorted(set((p.order, p.group) for p in periods))
    at = {g: i for i, g in enumerate(groups)}
    n = values.shape[1]
    G_ = len(groups)
    out = {k: np.full((G_, n), np.nan) for k in ("mean", "ylo", "yhi", "ysd")}
    out["yn"] = np.zeros((G_, n))
    if lack is not None:
        out["yinc"] = np.zeros((G_, n))
    members = collections.defaultdict(list)
    for k, p in enumerate(periods):
        members[at[(p.order, p.group)]].append(k)
    for g, ks in members.items():
        block = values[ks]
        ok = np.isfinite(block)
        cnt = ok.sum(axis=0)
        out["yn"][g] = cnt
        if lack is not None:
            with np.errstate(invalid="ignore"):
                out["yinc"][g] = (ok & (lack[ks] > 0)).sum(axis=0)
        with np.errstate(invalid="ignore", divide="ignore"):
            if kind in ("vector", "dirof"):
                r = np.radians(np.where(ok, block, 0.0))
                east, north = (np.sin(r) * ok).sum(axis=0), (np.cos(r) * ok).sum(axis=0)
                mean = np.degrees(np.arctan2(east, north)) % 360.0
                out["mean"][g] = np.where((cnt > 0) & (np.hypot(east, north) >= 1e-9), mean, np.nan)
                continue
            mean = np.where(ok, block, 0.0).sum(axis=0) / np.where(cnt > 0, cnt, 1)
            out["mean"][g] = np.where(cnt > 0, mean, np.nan)
            out["ylo"][g] = np.where(cnt > 0, np.where(ok, block, np.inf).min(axis=0), np.nan)
            out["yhi"][g] = np.where(cnt > 0, np.where(ok, block, -np.inf).max(axis=0), np.nan)
            ss = (np.where(ok, block - mean[None, :], 0.0) ** 2).sum(axis=0)
            out["ysd"][g] = np.where(cnt > 1, np.sqrt(ss / np.where(cnt > 1, cnt - 1, 1)), np.nan)
    return groups, members, out


def periods_with_values(result):
    """For every period of a Result (its ``rows``): True when at least one column has a value there for at
    least one feature. A period can be in the plan and hold nothing: the month that the table's last day cuts
    short has too many days missing for a value. Such a period has no row in the table with a row for each
    feature and period, so it is not one of the periods the run says it wrote (Jeff, 24 December 2026: "we say
    we report X periods but actually only report X-1 periods because the last one is incomplete")."""
    filled = np.zeros(len(result.rows), bool)
    for c in result.cols:
        v = result.values.get(c.name)
        if v is not None and np.ndim(v) == 2 and v.shape[0] == filled.shape[0]:
            filled |= np.isfinite(v).any(axis=1)
    return filled


def period_rows(plan, across_years):
    """The rows of the table (prism_summary.Row): a period, or the same period of every year."""
    rows = []
    if across_years:
        groups = sorted(set((p.order, p.group) for p in plan.periods))
        for order, g in groups:
            mine = [p for p in plan.periods if (p.order, p.group) == (order, g)]
            r = P.Row()
            r.label = mine[0].group_label
            r.order = order
            r.first_year, r.last_year = min(p.year for p in mine), max(p.year for p in mine)
            r.years = len(mine)
            r.token, r.short = mine[0].group_token, mine[0].group_short
            rows.append(r)
        return rows
    for p in plan.periods:
        r = P.Row()
        r.label, r.start, r.end = p.label, p.start, p.end - datetime.timedelta(days=1)
        r.year, r.expected, r.order = p.year, p.expected, p.order
        r.steps = len(p.steps)
        r.token, r.short = p.token, p.short
        rows.append(r)
    return rows


# ---------------------------------------------------------------------------
#  distances on the WGS 84 ellipsoid
# ---------------------------------------------------------------------------
WGS84_A = 6378137.0
WGS84_F = 1.0 / 298.257223563
SPHERE_KM = 6371.0088                # the mean radius, for the first look only


def sphere_km(lat1, lon1, lat2, lon2):
    """Great-circle distance on a sphere of the earth's mean radius (the haversine formula). It is within
    about half a percent of the ellipsoid's, and is used only to choose the pairs worth measuring exactly."""
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dl = np.radians(lon2) - np.radians(lon1)
    h = np.sin((p2 - p1) / 2.0) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2.0) ** 2
    return 2.0 * SPHERE_KM * np.arcsin(np.sqrt(np.clip(h, 0.0, 1.0)))


def geodesic_km(lat1, lon1, lat2, lon2):
    """The shortest distance on the WGS 84 ellipsoid between points of latitude and longitude in degrees, in
    kilometers (Vincenty's inverse formula; arrays are taken element by element). Two points nearly on
    opposite sides of the earth, where the formula does not settle, get the sphere's distance: no station is
    looked for that far away."""
    lat1, lon1, lat2, lon2 = np.broadcast_arrays(*[np.asarray(v, float) for v in (lat1, lon1, lat2, lon2)])
    a, f = WGS84_A, WGS84_F
    b = a * (1.0 - f)
    u1 = np.arctan((1.0 - f) * np.tan(np.radians(lat1)))
    u2 = np.arctan((1.0 - f) * np.tan(np.radians(lat2)))
    big = (np.radians(lon2 - lon1) + np.pi) % (2.0 * np.pi) - np.pi
    su1, cu1, su2, cu2 = np.sin(u1), np.cos(u1), np.sin(u2), np.cos(u2)
    lam = big.copy()
    done = np.zeros(lam.shape, bool)
    with np.errstate(invalid="ignore", divide="ignore"):
        for _ in range(60):
            sl, cl = np.sin(lam), np.cos(lam)
            ss = np.sqrt((cu2 * sl) ** 2 + (cu1 * su2 - su1 * cu2 * cl) ** 2)
            cs = su1 * su2 + cu1 * cu2 * cl
            sig = np.arctan2(ss, cs)
            sa = np.where(ss > 0, cu1 * cu2 * sl / np.where(ss > 0, ss, 1.0), 0.0)
            c2a = 1.0 - sa * sa
            c2m = np.where(c2a > 1e-15, cs - 2.0 * su1 * su2 / np.where(c2a > 1e-15, c2a, 1.0), 0.0)
            c = f / 16.0 * c2a * (4.0 + f * (4.0 - 3.0 * c2a))
            new = big + (1.0 - c) * f * sa * (sig + c * ss * (c2m + c * cs * (-1.0 + 2.0 * c2m * c2m)))
            done = np.abs(new - lam) < 1e-12
            lam = new
            if done.all():
                break
        usq = c2a * (a * a - b * b) / (b * b)
        aa = 1.0 + usq / 16384.0 * (4096.0 + usq * (-768.0 + usq * (320.0 - 175.0 * usq)))
        bb = usq / 1024.0 * (256.0 + usq * (-128.0 + usq * (74.0 - 47.0 * usq)))
        dsig = bb * ss * (c2m + bb / 4.0 * (cs * (-1.0 + 2.0 * c2m * c2m)
                                            - bb / 6.0 * c2m * (-3.0 + 4.0 * ss * ss) * (-3.0 + 4.0 * c2m * c2m)))
        km = b * aa * (sig - dsig) / 1000.0
    rough = sphere_km(lat1, lon1, lat2, lon2)
    return np.where(done & np.isfinite(km), km, rough)


class Neighbors(object):
    """For every point the stations within the maximum distance, the nearest first: ``idx[p]`` their numbers,
    ``km[p]`` their distances."""

    def __init__(self, idx, km):
        self.idx = idx
        self.km = km

    def __len__(self):
        return len(self.idx)

    def none(self):
        """The numbers of the points with no station within the distance."""
        return [p for p, i in enumerate(self.idx) if not i.size]


def find_neighbors(plat, plon, slat, slon, max_km, skip_self=False, cancelled=None):
    """The Neighbors of points among stations. ``skip_self``: the points ARE the stations, and a station is
    not its own neighbor (the accuracy test)."""
    plat, plon = np.asarray(plat, float), np.asarray(plon, float)
    slat, slon = np.asarray(slat, float), np.asarray(slon, float)
    n, count = len(plat), len(slat)
    idx = [np.zeros(0, int) for _ in range(n)]
    km = [np.zeros(0) for _ in range(n)]
    if not n or not count:
        return Neighbors(idx, km)
    chunk = max(1, int(4000000 // count))
    for a in range(0, n, chunk):
        if cancelled is not None and cancelled():
            raise Cancelled()
        b = min(n, a + chunk)
        rough = sphere_km(plat[a:b, None], plon[a:b, None], slat[None, :], slon[None, :])
        pi, si = np.nonzero(rough <= max_km * 1.01 + 1.0)
        if not pi.size:
            continue
        d = geodesic_km(plat[a + pi], plon[a + pi], slat[si], slon[si])
        keep = d <= max_km
        if skip_self:
            keep &= (a + pi) != si
        pi, si, d = pi[keep], si[keep], d[keep]
        order = np.lexsort((si, d, pi))
        pi, si, d = pi[order], si[order], d[order]
        cuts = np.searchsorted(pi, np.arange(b - a + 1))
        for k in range(b - a):
            if cuts[k + 1] > cuts[k]:
                idx[a + k] = si[cuts[k]:cuts[k + 1]]
                km[a + k] = d[cuts[k]:cuts[k + 1]]
    return Neighbors(idx, km)


# ---------------------------------------------------------------------------
#  a value at a point, from the stations near it
# ---------------------------------------------------------------------------
def _blend(block, km, n_use, power, rate=None, dz=None, direction=False, wet_dry=False, with_used=False,
           extra=None):
    """One point: ``block`` is (rows, its neighbors nearest first). In every row the first ``n_use`` neighbors
    that have a value are used, each weighted by 1 / distance ** power."""
    ok = np.isfinite(block)
    sel = ok & (np.cumsum(ok, axis=1) <= n_use)
    n = sel.sum(axis=1)
    has = n > 0
    w = (1.0 / np.maximum(km, MIN_KM) ** power)[None, :] * sel
    sw = w.sum(axis=1)
    swd = np.where(sw > 0, sw, 1.0)
    v0 = np.where(sel, block, 0.0)
    if direction:
        # never a mean of degrees: the direction of the weighted mean of the stations' unit vectors
        r = np.radians(v0)
        east, north = (w * np.sin(r)).sum(axis=1), (w * np.cos(r)).sum(axis=1)
        value = np.degrees(np.arctan2(east, north)) % 360.0
        value = np.where(np.hypot(east, north) > 1e-9 * swd, value, np.nan)
    else:
        if rate is not None:
            # each station's value moved to the point's elevation: dz is point minus station
            v0 = v0 - (rate / 1000.0) * dz[None, :] * sel
        if wet_dry:
            # Daymet (Thornton et al. 1997: 221-222): wet when the weighted share of wet stations reaches the
            # critical value, and then the weighted mean of the wet stations only
            ww = w * (v0 > 0)
            sww = ww.sum(axis=1)
            value = np.where(sww / swd >= POP_CRIT, (ww * v0).sum(axis=1) / np.where(sww > 0, sww, 1.0), 0.0)
        else:
            value = (w * v0).sum(axis=1) / swd
    out = {"value": np.where(has, value, np.nan), "n": n}
    kk = np.broadcast_to(km[None, :], block.shape)
    nd = np.where(has, n, 1)
    out["km_near"] = np.where(has, np.where(sel, kk, np.inf).min(axis=1), np.nan)
    out["km_max"] = np.where(has, np.where(sel, kk, -np.inf).max(axis=1), np.nan)
    out["km_mean"] = np.where(has, (sel * kk).sum(axis=1) / nd, np.nan)
    if dz is not None:
        # the weighted mean difference: times the rate, it is the adjustment that was made
        out["dz"] = np.where(has, (w * dz[None, :]).sum(axis=1) / swd, np.nan)
    for key, x in (extra or {}).items():
        top = np.where(sel & np.isfinite(x), x, -np.inf).max(axis=1)
        out[key] = np.where(has & np.isfinite(top), top, np.nan)
    if with_used:
        loc = np.argsort(~sel, axis=1, kind="stable")[:, :n_use]
        if loc.shape[1] < n_use:
            loc = np.concatenate([loc, np.full((loc.shape[0], n_use - loc.shape[1]), -1, loc.dtype)], axis=1)
        out["used"] = np.where(np.arange(n_use)[None, :] < n[:, None], loc, -1)
    return out


def estimate(source, nb, n_use, power, rate=None, needs_z=False, z_points=None, z_stations=None,
             direction=False, wet_dry=False, with_used=False, extras=None, n_rows=None, cancelled=None,
             tick=None):
    """Values at points from the stations near them. ``source`` is an array of (rows, stations), or a function
    ``source(point number, station numbers, dz)`` that gives the block of (rows, those stations) for one point
    (the counts of days, which are taken anew at every point's elevation). ``needs_z``: the point and every
    station used need an elevation; ``rate`` (degrees C a temperature falls for every 1,000 m) is then applied
    to an array. Returns a dict of arrays of (rows, points): value, n, km_near, km_mean, km_max, and dz (the
    weighted mean of point minus station elevation), used (rows, points, n_use: station numbers, -1 where
    fewer were used) and the highest of each of ``extras`` among the stations used, when asked for."""
    array = isinstance(source, np.ndarray)
    rows = source.shape[0] if array else int(n_rows)
    count = len(nb)
    out = {"value": np.full((rows, count), np.nan), "n": np.zeros((rows, count), np.int16),
           "km_near": np.full((rows, count), np.nan), "km_mean": np.full((rows, count), np.nan),
           "km_max": np.full((rows, count), np.nan)}
    if needs_z:
        out["dz"] = np.full((rows, count), np.nan)
    extras = extras or {}
    for key in extras:
        out[key] = np.full((rows, count), np.nan)
    if with_used:
        out["used"] = np.full((rows, count, n_use), -1, np.int32)
    first = FIRST_PICK * n_use + 10
    for p in range(count):
        if cancelled is not None and p % 50 == 0 and cancelled():
            raise Cancelled()
        if tick is not None and p % 200 == 0:
            tick(p, count)
        idx, km = nb.idx[p], nb.km[p]
        if not idx.size:
            continue
        dz = None
        if needs_z:
            zp = z_points[p]
            if not np.isfinite(zp):
                continue
            ok = np.isfinite(z_stations[idx])
            idx, km = idx[ok], km[ok]
            if not idx.size:
                continue
            dz = zp - z_stations[idx]
        kw = dict(rate=rate if array else None, direction=direction, wet_dry=wet_dry, with_used=with_used)
        if not array:
            got = _blend(source(p, idx, dz), km, n_use, power, dz=dz,
                         extra={k: x[:, idx] for k, x in extras.items()}, **kw)
        elif idx.size <= first:
            got = _blend(source[:, idx], km, n_use, power, dz=dz,
                         extra={k: x[:, idx] for k, x in extras.items()}, **kw)
        else:
            # the nearest few first; only the rows that did not find their stations among them look farther
            head = idx[:first]
            got = _blend(source[:, head], km[:first], n_use, power, dz=None if dz is None else dz[:first],
                         extra={k: x[:, head] for k, x in extras.items()}, **kw)
            short = np.nonzero(got["n"] < n_use)[0]
            if short.size:
                more = _blend(source[short][:, idx], km, n_use, power, dz=dz,
                              extra={k: x[short][:, idx] for k, x in extras.items()}, **kw)
                for key in got:
                    got[key][short] = more[key]
        for key, v in got.items():
            if key == "used":
                out["used"][:, p, :] = np.where(v >= 0, idx[np.clip(v, 0, idx.size - 1)], -1)
            else:
                out[key][:, p] = v
    return out


def implied_rate(values, nb, z):
    """(rate, pairs): the single rate, in degrees C a temperature falls for every 1,000 m of climb, that best
    explains the differences between pairs of stations that are neighbors (``nb``, station to station) and
    200 m or more apart in elevation, over every time step that both have: the slope through the origin of
    the temperature difference on the elevation difference, as the trial of 17 December 2026 took it. (None,
    0) when there is no such pair."""
    if values is None:
        return None, 0
    num = den = 0.0
    pairs = 0
    z = np.asarray(z, float)
    for i in range(len(nb)):
        idx = nb.idx[i]
        if not idx.size or not np.isfinite(z[i]):
            continue
        with np.errstate(invalid="ignore"):
            j = idx[np.isfinite(z[idx]) & (np.abs(z[idx] - z[i]) >= PAIR_DZ)]
        if not j.size:
            continue
        dz = (z[i] - z[j])[None, :]
        dt = values[:, [i]] - values[:, j]
        ok = np.isfinite(dt)
        pairs += int(ok.any(axis=0).sum())
        num += float(np.where(ok, dt * dz, 0.0).sum())
        den += float(np.where(ok, dz * dz, 0.0).sum() * 1.0) if ok.any() else 0.0
    if den <= 0 or pairs < 2:
        return None, 0
    return -1000.0 * num / den, pairs // 2


# ---------------------------------------------------------------------------
#  how good the estimates are: every station estimated from the others
# ---------------------------------------------------------------------------
class Accuracy(object):
    """The accuracy test: ``rows`` has a dict for each column (n, mae, bias, rmse, mean, not_est, ...);
    ``by_station[column]`` the same numbers for each station, as arrays."""

    def __init__(self):
        self.rows = []
        self.by_station = collections.OrderedDict()
        self.stations = 0
        self.seconds = 0.0


def error_stats(est, obs, direction=False):
    """The errors of estimates against records, arrays of (rows, stations): (the numbers of all of them, the
    numbers of each station). An error is the estimate minus the record; for a direction it is the smaller
    angle between the two (350 and 10 degrees are 20 degrees apart), which has no sign and so no bias."""
    both = np.isfinite(est) & np.isfinite(obs)
    err = np.where(both, est - obs, 0.0)
    if direction:
        d = np.abs(err) % 360.0
        err = np.where(d > 180.0, 360.0 - d, d)

    def stats(axis):
        n = both.sum(axis=axis)
        nd = np.where(n > 0, n, 1)
        with np.errstate(invalid="ignore"):
            out = {"n": n,
                   "mae": np.where(n > 0, np.abs(err).sum(axis=axis) / nd, np.nan),
                   "bias": np.where(n > 0, err.sum(axis=axis) / nd, np.nan),
                   "rmse": np.where(n > 0, np.sqrt((err * err).sum(axis=axis) / nd), np.nan),
                   "mean": np.where(n > 0, np.where(both, obs, 0.0).sum(axis=axis) / nd, np.nan),
                   "not_est": (np.isfinite(obs) & ~np.isfinite(est)).sum(axis=axis)}
        if direction:
            out["bias"] = np.full(np.shape(n), np.nan)
            out["mean"] = np.full(np.shape(n), np.nan)
        return out

    every = {k: (float(v) if k not in ("n", "not_est") else int(v)) for k, v in stats(None).items()}
    every["stations"] = int((both.sum(axis=0) > 0).sum())
    return every, stats(0)


# ---------------------------------------------------------------------------
#  the stations, the points, the result
# ---------------------------------------------------------------------------
class Stations(object):
    """The station points: IDs, positions in degrees of WGS 84, elevations in meters (NaN where NOAA gives
    none), names and object IDs."""

    def __init__(self, sids, lon, lat, elev=None, names=None, oids=None):
        self.sids = [str(s) for s in sids]
        self.lon = np.asarray(lon, float)
        self.lat = np.asarray(lat, float)
        n = len(self.sids)
        self.elev = np.full(n, np.nan) if elev is None else np.array(
            [np.nan if (e is None or e != e or e <= -999.0) else float(e) for e in elev], float)
        self.names = list(names) if names is not None else [""] * n
        self.oids = list(oids) if oids is not None else list(range(1, n + 1))

    def __len__(self):
        return len(self.sids)


class Points(object):
    """The points to estimate at: object IDs, positions in degrees of WGS 84, elevations in meters (NaN where
    there is none), and the values of the user's field."""

    def __init__(self, oids, lon, lat, elev=None, idents=None):
        self.oids = list(oids)
        self.lon = np.asarray(lon, float)
        self.lat = np.asarray(lat, float)
        n = len(self.oids)
        self.elev = np.full(n, np.nan) if elev is None else np.array(
            [np.nan if (e is None or e != e) else float(e) for e in elev], float)
        self.idents = list(idents) if idents is not None else [None] * n

    def __len__(self):
        return len(self.oids)


class Result(object):
    """What a run worked out. ``values[column]`` is an array of (rows, features); ``extra[column][key]`` its
    companions (Mis: days missing; MoMis: months missing; N, kmNr, kmAv, kmMx, dz: the stations used; ylo,
    yhi, ysd, yn: the years); ``used[column]`` the numbers of the stations used, (rows, features, N)."""

    def __init__(self):
        self.estimated = False
        self.months_first = False    # periods that lack months kept: each month estimated first (summarize)
        self.layout = L_LONG         # the table format written (set by the run, for what it says)
        self.cols = []
        self.rows = []
        self.values = collections.OrderedDict()
        self.extra = {}
        self.used = {}
        self.sids = []
        self.plan = None
        self.across_years = False
        self.summary = None
        self.table_step = None       # the table that was read: of days or of months
        self.time_step = None        # what the periods are made of
        self.each_day = False
        self.keep_incomplete = False
        self.left_out = []
        self.dropped = []            # (column, why) given at the stations only
        self.absent = []             # elements chosen that the table has no value of
        self.settings = {}
        self.accuracy = None
        self.rates = {}              # {"TMAX": (rate, pairs), "TMIN": ...} that the stations imply
        self.no_station = []         # numbers of the points with no station within the distance
        self.no_elevation = []       # numbers of the points with no elevation, when temperatures are adjusted
        self.stations_no_elev = 0
        self.n_features = 0
        self.n_stations = 0
        self.seconds = 0.0
        self.how_elevation = ""
        # set by write_table and the run
        self.column_names = {}
        self.id_column = self.id_alias = self.id_renamed = None
        self.own_renamed = []                      # (name planned, name written) of the tool's own columns
        self.indexed = self.not_indexed = self.accuracy_indexed = None
        self.table = self.fields = self.accuracy_table = None
        self.written = 0
        self.charts, self.no_charts = [], None


TEMPERATURES = ("TMAX", "TMIN", "TAVG", "TAXN")


def wants_temperature(codes, elements=None, day_counts=None):
    """True when a temperature that elevation moves is among the elements chosen (all of the table's columns
    ``codes`` when none is named) or among the counts of days: only then are elevations needed."""
    if elements is None:
        if any(base_of(c) in TEMPERATURES for c in codes):
            return True
    elif any(code_of(e) in TEMPERATURES for e in elements):
        return True
    if not day_counts:
        return False
    if isinstance(day_counts, str):
        return bool(re.search(r"(?<![A-Za-z0-9_])(%s)(?![A-Za-z0-9_])" % "|".join(TEMPERATURES), day_counts.upper()))
    return any(code_of(row[0]) in TEMPERATURES for row in day_counts if row)


def rate_of(col, rate_max, rate_min):
    """The rate that moves a column with elevation; None for a column that is not a temperature."""
    return {ADJ_MAX: float(rate_max), ADJ_MIN: float(rate_min),
            ADJ_AVG: (float(rate_max) + float(rate_min)) / 2.0}.get(col.adjust)


def check_settings(method, n_stations, max_km, power, adjust, rate_max, rate_min, used=True):
    """The settings of an estimate as numbers; a plain sentence for one that cannot be used. A setting is
    looked at only where the run uses it, as the dialog shows it only there (the review of 24 December 2026):
    none of them when nothing is estimated (``used`` False: the stations themselves, with no accuracy test);
    the number of stations and the power only where several stations are weighted; the rates only where
    temperatures are adjusted."""
    if not used:
        return DEFAULT_N, DEFAULT_KM, DEFAULT_POWER, RATE_MAX, RATE_MIN
    if method not in METHODS:
        raise StationSummaryError("\"{}\" is not one of the ways to estimate. They are: {}.".format(
            method, "; ".join(METHODS)))
    weighted = method == M_WEIGHTED
    try:
        n = int(n_stations if n_stations not in (None, "") else DEFAULT_N) if weighted else 1
        km = float(max_km if max_km not in (None, "") else DEFAULT_KM)
        pw = float(power if power not in (None, "") else DEFAULT_POWER) if weighted else DEFAULT_POWER
        r1 = float(rate_max if rate_max not in (None, "") else RATE_MAX) if adjust else RATE_MAX
        r2 = float(rate_min if rate_min not in (None, "") else RATE_MIN) if adjust else RATE_MIN
    except (TypeError, ValueError):
        raise StationSummaryError("The number of stations, the maximum distance, the power and the rates must be "
                                  "numbers.")
    if not 1 <= n <= MAX_N:
        raise StationSummaryError("The number of stations must be from 1 to {}.".format(MAX_N))
    if not (km > 0 and km == km and km < 20000):
        raise StationSummaryError("The maximum distance must be more than 0 kilometers.")
    if not POWER_RANGE[0] <= pw <= POWER_RANGE[1]:
        raise StationSummaryError("The power of the distance must be from {:g} to {:g}. 0 gives every station "
                                  "used the same weight; 2 is the usual choice.".format(*POWER_RANGE))
    if adjust and not (abs(r1) <= 20 and abs(r2) <= 20):
        raise StationSummaryError("A rate must be between -20 and 20 degrees C for every 1,000 meters.")
    return n, km, pw, r1, r2


def summarize(raw, stations, points=None, elements=None, summary=S_MONTH, first_month=None, last_month=None,
              date_from=None, date_to=None, across_years=False, keep_incomplete=False, day_counts=None,
              method=M_WEIGHTED, n_stations=DEFAULT_N, max_km=DEFAULT_KM, power=DEFAULT_POWER, adjust=False,
              rate_max=RATE_MAX, rate_min=RATE_MIN, station_columns=True, accuracy=None, say=None, warn=None,
              step=None, cancelled=None, precheck=None):
    """The numbers of the table, without arcpy: a Result.

    ``raw`` is the table of values (raw_from_rows) of ``stations``; with ``points`` the values are estimated
    at them, without them the table is of the stations themselves. ``elements``: the element codes wanted
    (all when None). ``day_counts``: see parse_day_counts. ``accuracy``: run the accuracy test (None: when
    estimating)."""
    say = say or (lambda text: None)
    warn = warn or (lambda text: None)
    step = step or (lambda percent, text: None)
    t0 = time.time()
    if raw.step not in (DAILY, MONTHLY):
        raise StationSummaryError("The table of values must be a table of days or of months.")
    if list(raw.sids) != list(stations.sids):
        raise ValueError("the table's stations are not the station points, in their order")
    if summary not in SUMMARIES:
        raise StationSummaryError("\"{}\" is not one of the ways to summarize. They are: {}.".format(
            summary, "; ".join(SUMMARIES)))
    estimating = points is not None
    if accuracy is None:
        accuracy = estimating
    n_use, max_km, power, rate_max, rate_min = check_settings(method, n_stations, max_km, power, adjust,
                                                              rate_max, rate_min, bool(estimating or accuracy))
    adjust = bool(adjust) and (estimating or accuracy)
    keep = bool(keep_incomplete)
    if not raw.dates or not raw.values:
        raise StationSummaryError("The table of values holds no value of these stations in the dates asked for.")
    each_day = raw.step == DAILY and summary == S_EACH
    counts = parse_day_counts(day_counts, set(raw.codes))
    if counts and raw.step != DAILY:
        raise StationSummaryError("Counts of days are made from the days: give the table of days that Weather "
                                  "Station Data writes, not its table of months.")
    if counts and each_day:
        raise StationSummaryError("A count of days needs a period of a month or longer: choose another way to "
                                  "summarize, or leave the counts of days empty.")
    chosen = None
    if elements is not None:
        chosen = []
        for e in elements:
            code = code_of(e)
            if code and code not in chosen:
                chosen.append(code)

    # --- time first, at each station
    if raw.step == DAILY and not each_day:
        step(2, "Making months of the days")
        series = months_of_days(raw, cancelled,
                                lambda j, n: step(2 + 28.0 * j / max(n, 1), "Making months of the days"))
        words = seam_words(raw)
        if words:
            say(words)
    else:
        series = raw
    time_step = DAILY if each_day else MONTHLY
    every = day_columns(series.codes, None) if each_day else month_columns(series.codes, None)
    absent = []
    if chosen is None:
        cols = every
    else:
        offered = set(c.element for c in every)
        for code in chosen:
            if W.element(code) is None:
                raise StationSummaryError("{} is not an element of the Weather Station Data tool.".format(code))
            if code not in offered:
                absent.append(code)
        cols = [c for c in every if c.element in chosen]
    if not cols and not counts:
        raise StationSummaryError("The table of values holds no value of the elements chosen ({}), for these "
                                  "stations and dates.".format(", ".join(chosen or []) or "none"))
    step(32, "Making the periods")
    whole = plan_periods(series.dates, time_step, summary, first_month, last_month, date_from, date_to)
    plan = whole.only(lambda p: len(p.steps) > 0 and (keep or len(p.steps) >= p.expected))
    left_out = [p.label for p in whole.periods if p.steps and len(p.steps) < p.expected and not keep]
    if not len(plan) and not whole.periods and series.dates and summary == S_OWN \
            and month_number(first_month) and month_number(last_month):
        # the true cause, of two (tracker entry 70: Summarize ERA5 Data and Summarize PRISM Data said "no time
        # step in the span of dates" of a season whose months the data do not hold, and so did this tool)
        raise StationSummaryError(
            "The table of values holds {} in the dates asked for, but none of them lies in the months of the "
            "season, {} to {}. Choose months that the table holds, or another way to summarize.".format(
                "days" if time_step == DAILY else "months", P.MONTHS[month_number(first_month) - 1],
                P.MONTHS[month_number(last_month) - 1]))
    if not len(plan):
        raise StationSummaryError(
            "No period of these dates has all its {}, so there is nothing to summarize. {}".format(
                "days" if time_step == DAILY else "months",
                "Check \"Keep periods that lack some of their months\" to summarize what is there, or choose a "
                "way to summarize that the dates fill." if whole.periods else
                "The table of values holds nothing in the span of dates asked for."))
    count = len(stations)
    sv, lack, mis, mv = {}, {}, {}, {}
    for k, col in enumerate(cols):
        if cancelled is not None and cancelled():
            raise Cancelled()
        arr = series.values.get(col.name)
        if arr is None:
            arr = np.full((len(series.dates), count), np.nan)
        mv[col.name] = arr
        speed = series.values.get(col.partner) if col.kind == "dirof" else None
        sv[col.name], lack[col.name] = combine(arr, plan, col.kind, keep, speed)
        if col.mis and col.mis in series.values:
            # given also where the period has no value: the days missing are often why
            mis[col.name] = days_missing(series.values[col.mis], plan)
    for dc in counts:
        dc.prepare(raw, series.dates)
        col = Col(dc.name, dc.element, "sum", dc.words(), "days", stem=dc.stem)
        col.count = dc
        col.adjust = ADJUSTED.get(dc.element)
        sv[col.name], lack[col.name] = plan.sums(dc.counts(), keep)
        mis[col.name] = days_missing(dc.missing, plan)
        cols.append(col)
    if precheck is not None:
        # before the long work, with the columns the table will have: one given at the stations only has no
        # column at points
        precheck([c for c in cols if c.estimable or not estimating], plan)
    # Periods that lack months are kept: at points (and in the accuracy test) every MONTH is then estimated
    # first, from the stations that have that month, and the months are made into the period at the point.
    # Stations first, a station's year of 2 months was weighted with another's of 12 as if both were years
    # (the review of 24 December 2026; the trial of that day: a year's precipitation 110 mm low on average
    # across seven regions, and months first better in nearly every element and region). With every period
    # complete the order stays stations first: there months first is no better (same trial).
    months_first = bool(keep and (estimating or accuracy) and not plan.identity)

    res = Result()
    res.estimated = estimating
    res.months_first = months_first
    res.sids = list(stations.sids)
    res.summary, res.table_step, res.time_step, res.each_day = summary, raw.step, time_step, each_day
    res.keep_incomplete, res.left_out, res.absent = keep, left_out, absent
    res.n_stations = count
    res.settings = {"method": method, "n": n_use, "max_km": max_km, "power": power, "adjust": adjust,
                    "rate_max": rate_max, "rate_min": rate_min, "station_columns": bool(station_columns)}

    def spatial(col, nb, z_points, with_used, tick=None):
        rate = rate_of(col, rate_max, rate_min) if adjust else None
        extras = {}
        if col.name in mis:
            extras["Mis"] = mis[col.name]
        if keep:
            extras["MoMis"] = lack[col.name]
        if col.count is not None and rate is not None:
            dc = col.count

            def block(p, idx, dz):
                # each station's days moved to the point's elevation, counted there, made into periods
                return plan.sums(dc.counts(idx, -(rate / 1000.0) * dz), keep)[0]
            return estimate(block, nb, n_use, power, needs_z=True, z_points=z_points, z_stations=stations.elev,
                            with_used=with_used, extras=extras, n_rows=len(plan), cancelled=cancelled, tick=tick)
        return estimate(sv[col.name], nb, n_use, power, rate=rate, needs_z=rate is not None, z_points=z_points,
                        z_stations=stations.elev, direction=col.direction, wet_dry=col.wet_dry and each_day,
                        with_used=with_used, extras=extras, cancelled=cancelled, tick=tick)

    def own_months(col):
        """A column's months at every station: (months, stations)."""
        return col.count.counts() if col.count is not None else mv[col.name]

    def spatial_months(col, nb, z_points, companions, tick=None, like=None):
        """Months first (see ``months_first``): every month is estimated at the feature from the stations
        that have that month, and the feature's months are made into its periods, a period from the months
        that could be estimated. ``like`` (months, features): where it has no number the month is left out
        (the accuracy test: a station's estimate is made of the months the station itself has). Returns the
        periods' value, MoMis (the months that could not be estimated), Mis, months (the months' estimates)
        and, with ``companions``, what describes the stations used in any month of the period: n, km_near,
        km_mean, km_max, dz, used."""
        rate = rate_of(col, rate_max, rate_min) if adjust else None
        extras = {}
        if col.count is not None:
            extras["Mis"] = col.count.missing
        elif col.mis and col.mis in series.values:
            extras["Mis"] = series.values[col.mis]
        if col.count is not None and rate is not None:
            dc = col.count

            def block(p, idx, dz):
                # each station's days moved to the point's elevation and counted there, month by month
                return dc.counts(idx, -(rate / 1000.0) * dz)
            got = estimate(block, nb, n_use, power, needs_z=True, z_points=z_points, z_stations=stations.elev,
                           with_used=companions, extras=extras, n_rows=len(series.dates), cancelled=cancelled,
                           tick=tick)
        else:
            got = estimate(own_months(col), nb, n_use, power, rate=rate, needs_z=rate is not None,
                           z_points=z_points, z_stations=stations.elev, direction=col.direction,
                           with_used=companions, extras=extras, cancelled=cancelled, tick=tick)
        value = got["value"]
        if like is not None:
            value = np.where(np.isfinite(like), value, np.nan)
        ok = np.isfinite(value)
        out = {"months": value}
        out["value"], gone = combine(value, plan, col.kind, True)
        out["MoMis"] = np.where(np.isfinite(out["value"]), gone, np.nan)
        if "Mis" in got:
            # in a month estimated, the most at any station used; of a month not estimated, every day
            m = np.where(ok, np.where(np.isfinite(got["Mis"]), got["Mis"], 0.0), np.nan)
            out["Mis"] = days_missing(m, plan)
        if not companions:
            return out
        Pn, F = len(plan), value.shape[1]
        used_m = got["used"]                                   # (months, features, n_use)
        out["n"] = np.zeros((Pn, F), np.int32)
        for key in ("km_near", "km_mean", "km_max"):
            out[key] = np.full((Pn, F), np.nan)
        used = np.full((Pn, F, IDS_MOST), -1, np.int32)
        month_of = np.repeat(np.arange(used_m.shape[0]), used_m.shape[2])
        for p in range(F):
            if cancelled is not None and p % 200 == 0 and cancelled():
                raise Cancelled()
            idx, km = nb.idx[p], nb.km[p]
            if not idx.size or not ok[:, p].any():
                continue
            flat = used_m[:, p, :].ravel()
            good = (flat >= 0) & ok[month_of, p]
            if not good.any():
                continue
            order = np.argsort(idx, kind="stable")
            pos = order[np.searchsorted(idx[order], flat[good])]
            in_month = np.zeros((used_m.shape[0], idx.size))
            in_month[month_of[good], pos] = 1.0
            per = (plan.matrix @ in_month) > 0                 # (periods, its neighbors nearest first)
            cnt = per.sum(axis=1)
            has = cnt > 0
            kk = np.broadcast_to(km[None, :], per.shape)
            out["n"][:, p] = cnt
            out["km_near"][:, p] = np.where(has, np.where(per, kk, np.inf).min(axis=1), np.nan)
            out["km_max"][:, p] = np.where(has, np.where(per, kk, -np.inf).max(axis=1), np.nan)
            out["km_mean"][:, p] = np.where(has, (per * kk).sum(axis=1) / np.where(has, cnt, 1), np.nan)
            for k in np.nonzero(has)[0]:
                js = np.nonzero(per[k])[0][:IDS_MOST]
                used[k, p, :js.size] = idx[js]
        out["used"] = used[:, :, :max(1, min(IDS_MOST, int(out["n"].max()) if out["n"].size else 1))]
        if "dz" in got:
            d = np.where(ok, got["dz"], np.nan)
            okd = np.isfinite(d)
            den = plan.matrix @ okd.astype(float)
            out["dz"] = np.where(den > 0, (plan.matrix @ np.where(okd, d, 0.0)) / np.where(den > 0, den, 1.0),
                                 np.nan)
        return out

    between = None                       # station to station, for the accuracy test and the rate they imply
    if estimating or accuracy:
        between = find_neighbors(stations.lat, stations.lon, stations.lat, stations.lon, max_km, True, cancelled)
        for code in ("TMAX", "TMIN"):
            res.rates[code] = implied_rate(series.values.get(code), between, stations.elev)
        res.stations_no_elev = int((~np.isfinite(stations.elev)).sum()) if adjust else 0

    if not estimating:
        res.n_features = count
        for col in cols:
            res.values[col.name] = sv[col.name]
            res.extra[col.name] = {}
            if col.name in mis:
                res.extra[col.name]["Mis"] = mis[col.name]
            if keep:
                res.extra[col.name]["MoMis"] = np.where(np.isfinite(sv[col.name]), lack[col.name], np.nan)
    else:
        res.dropped = [(c.name, c.why_not) for c in cols if not c.estimable]
        cols = [c for c in cols if c.estimable]
        if not cols:
            raise StationSummaryError("None of the elements chosen can be estimated at other points: {}.".format(
                "; ".join("{}, because {}".format(n, w) for n, w in res.dropped)))
        res.n_features = len(points)
        step(36, "Finding the stations near each point")
        nb = find_neighbors(points.lat, points.lon, stations.lat, stations.lon, max_km, False, cancelled)
        res.no_station = nb.none()
        if adjust and any(c.adjust for c in cols):
            res.no_elevation = [p for p in range(len(points)) if not np.isfinite(points.elev[p])]
        ids = bool(station_columns)
        for k, col in enumerate(cols):
            lo, hi = 38 + 37.0 * k / len(cols), 38 + 37.0 * (k + 1) / len(cols)
            text = "Estimating {} at the points ({} of {})".format(col.name, k + 1, len(cols))
            step(lo, text)
            tick = (lambda p, n, lo=lo, hi=hi, text=text: step(lo + (hi - lo) * p / max(n, 1), text))
            got = (spatial_months if months_first else spatial)(col, nb, points.elev, ids, tick)
            res.values[col.name] = got["value"]
            ex = res.extra[col.name] = {}
            for key in ("Mis", "MoMis"):
                if key in got:
                    ex[key] = got[key]
            if "n" in got:
                ex["N"] = np.where(np.isfinite(got["value"]), got["n"], np.nan)
                ex["kmNr"], ex["kmAv"], ex["kmMx"] = got["km_near"], got["km_mean"], got["km_max"]
            if "dz" in got:
                ex["dz"] = got["dz"]
            if ids:
                res.used[col.name] = got["used"]

    # --- the accuracy test: every station from the others, with the same settings and periods
    if accuracy:
        t1 = time.time()
        acc = Accuracy()
        acc.stations = count
        testable = [c for c in cols if c.estimable]
        for k, col in enumerate(testable):
            lo, hi = 76 + 20.0 * k / len(testable), 76 + 20.0 * (k + 1) / len(testable)
            text = "Accuracy test: {} at every station from the others ({} of {})".format(
                col.name, k + 1, len(testable))
            step(lo, text)
            tick = (lambda p, n, lo=lo, hi=hi, text=text: step(lo + (hi - lo) * p / max(n, 1), text))
            if months_first:
                # like with like: the estimate and the record of a period are made of the same months, those
                # that the station has and that could be estimated from the others
                own = own_months(col)
                got = spatial_months(col, between, stations.elev, False, tick, like=own)
                record = combine(np.where(np.isfinite(got["months"]), own, np.nan), plan, col.kind, True)[0]
                every_one, each = error_stats(got["value"], record, col.direction)
                lost = np.isfinite(sv[col.name]) & ~np.isfinite(got["value"])
                every_one["not_est"], each["not_est"] = int(lost.sum()), lost.sum(axis=0)
            else:
                got = spatial(col, between, stations.elev, False, tick)
                every_one, each = error_stats(got["value"], sv[col.name], col.direction)
            row = dict(every_one)
            moved = bool(adjust and col.adjust)
            recorded = np.isfinite(sv[col.name])
            row.update({"name": col.name, "label": col.label, "units": col.units, "direction": col.direction,
                        "kind": col.kind, "wet_right": None, "pct_mae": None, "pct_bias": None,
                        # for what the run says of the test: was the column moved with elevation; how many
                        # values the stations recorded; how many of them at stations that have no elevation
                        "adjusted": moved, "recorded": int(recorded.sum()),
                        "no_elev": int(recorded[:, ~np.isfinite(stations.elev)].sum()) if moved else 0})
            if col.kind == "sum" and row["n"] and row["mean"] and row["mean"] > 0:
                row["pct_mae"] = 100.0 * row["mae"] / row["mean"]
                row["pct_bias"] = 100.0 * row["bias"] / row["mean"]
            if col.wet_dry and each_day:
                both = np.isfinite(got["value"]) & np.isfinite(sv[col.name])
                if both.any():
                    same = (got["value"] > 0) == (sv[col.name] > 0)
                    row["wet_right"] = 100.0 * float((same & both).sum()) / float(both.sum())
            acc.rows.append(row)
            acc.by_station[col.name] = each
        acc.seconds = time.time() - t1
        res.accuracy = acc

    # --- the same period of every year
    res.across_years = bool(across_years)
    res.plan = plan
    res.rows = period_rows(plan, res.across_years)
    if res.across_years:
        step(97, "Averaging across the years")
        for col in cols:
            # with periods that lack months kept, a year that lacks months is averaged with the whole years:
            # how many such years there are is said beside the average (yinc)
            gone = res.extra.get(col.name, {}).get("MoMis") if (keep and not plan.identity) else None
            _groups, _members, got = across_the_years(res.values[col.name], plan, col.kind, gone)
            res.values[col.name] = got["mean"]
            res.extra[col.name] = {"yn": got["yn"]}
            if "yinc" in got:
                res.extra[col.name]["yinc"] = got["yinc"]
            if not col.direction:
                for key in YEAR_KEYS:
                    res.extra[col.name][key] = got[key]
        res.used = {}
    res.cols = cols
    res.seconds = time.time() - t0
    return res


# ---------------------------------------------------------------------------
#  arcpy: the station points, the table of values, the points and their elevations
# ---------------------------------------------------------------------------
HOURLY_REFUSED = ("The table of values is a table of hours. This tool reads the table of days or the table of "
                  "months that the Weather Station Data tool writes: run that tool with its time step set to "
                  "days (it builds days from the hourly reports) or to months.")
NOT_A_TABLE = ("The table of values is not one that the Weather Station Data tool writes: it has no column {}. "
               "Give that tool's table of days or of months.")
_NOT_VALUES = set("station_id day source temp_hours wind_hours prcp_how prcp_end qc_flags m_flags s_flags year "
                  "month first_day days objectid oid fid field1 rowid shape".split())
_NUMBERS = ("Double", "Single", "Integer", "SmallInteger", "BigInteger")


def canonical(name):
    """The column of Weather Station Data that a field is, whatever the case of its name: TMAX, TMAX_Mis,
    PRCP_Acc, EMXT; None when it is none of them."""
    up = str(name or "").strip().upper()
    tail = ""
    if up.endswith("_MIS"):
        up, tail = up[:-4], "_Mis"
    elif up.endswith("_ACC"):
        up, tail = up[:-4], "_Acc"
    if W.element(up) is None and up not in PERIOD_EXTREMES:
        return None
    return up + tail


def kind_of_fields(names):
    """(DAILY or MONTHLY, None) for the field names of a table of values; (None, why not) otherwise."""
    low = set(str(n).lower() for n in names)
    if "time_utc" in low or "hour_utc" in low:
        return None, HOURLY_REFUSED
    if "station_id" not in low:
        return None, NOT_A_TABLE.format("Station_ID")
    if "day" in low:
        return DAILY, None
    if "year" in low and "month" in low:
        return MONTHLY, None
    return None, NOT_A_TABLE.format("Day, and no columns Year and Month")


def outline(table):
    """What a table of values is, for the dialog: {"step": DAILY or MONTHLY, "codes": its columns of values,
    "why": a sentence when it cannot be used}. Never raises."""
    try:
        import arcpy

        names = [f.name for f in arcpy.ListFields(table)]
    except Exception as e:                                       # noqa: BLE001
        return {"step": None, "codes": [], "unreadable": True,
                "why": "The table of values could not be read: {}".format(e)}
    if not names:
        # nothing is there yet (a table that an earlier step of a model writes)
        return {"step": None, "codes": [], "unreadable": True, "why": "The table of values could not be read."}
    if any("." in n for n in names):
        # a join: every column is named with its table in front, so none is found
        return {"step": None, "codes": [], "why": table_join_problem(table) or NOT_A_TABLE.format("Station_ID")}
    step, why = kind_of_fields(names)
    codes = [c for c in (canonical(n) for n in names if n.lower() not in _NOT_VALUES) if c]
    if step is not None and not codes:
        step, why = None, "The table of values has no column of an element of the Weather Station Data tool."
    return {"step": step, "codes": codes, "why": why}


def element_choices(codes, step, summary):
    """The elements that the dialog lists for a table with these columns and this way to summarize, as
    labels (element_label)."""
    return [element_label(c) for c in elements_of(codes, step, step == DAILY and summary == S_EACH)]


def countable(codes):
    """The elements of a table of days that a count of days can be taken of, as labels."""
    out = []
    for c in W.element_order([c for c in codes if W.element(c) is not None]):
        el = W.element(c)
        if el.family in ("count", "dir", "mdir") or (el.family == "none" and c != "TAVG"):
            continue
        out.append(element_label(c))
    return out


JOINED_STATIONS = ("This layer has a join. The stations that the joined layer shows are used: a join that keeps "
                   "only matching records hides the other stations, and they would take no part in the run.")


def own_fields(layer):
    """({name in lower case: the name as the layer has it}, joined) for the layer's OWN fields. A layer with
    a join names every field with its table in front (Stations.Station_ID, Accuracy_PRCP.Station_ID), so a
    plain name is not among them: see mahalanobis.own_fields, which this is."""
    import mahalanobis as _mh

    return _mh.own_fields(layer)


def table_join_problem(table):
    """A sentence when the table of values has a join (it is not read with one), else None. Never raises."""
    import mahalanobis as _mh

    return _mh.join_problem(table, "The table of values")


def stations_note(layer):
    """For the dialog: a sentence of warning when the station layer has a join, else None. Never raises."""
    try:
        return JOINED_STATIONS if own_fields(layer)[1] else None
    except Exception:                                            # noqa: BLE001
        return None


def stations_problem(layer):
    """For the dialog: a sentence when the layer cannot be the station points of the Weather Station Data
    tool, else None. Never raises; a layer that cannot be read yet (a model's) is no problem here."""
    try:
        import arcpy

        d = arcpy.Describe(layer)
        shape = str(getattr(d, "shapeType", "") or "")
        names = own_fields(layer)[0]
    except Exception:                                            # noqa: BLE001
        return None
    if not names:
        return None
    if shape and shape != "Point":
        return ("The stations must be points: give the station points that the Weather Station Data tool "
                "writes.")
    if "station_id" not in names:
        return ("These points have no field Station_ID. Give the station points that the Weather Station Data "
                "tool writes; other points go in the box of points to estimate at.")
    return None


def states_units(source, points=None, raster=None):
    """For the dialog: True when the source of the points' elevations says what its units are (the vertical
    coordinate system of the raster, or of the points' Z values), False when it does not (a field never
    does), None when that cannot be told yet. Never raises."""
    if source == E_FIELD:
        return False
    try:
        import arcpy

        if source == E_Z and points:
            return _vertical(arcpy.Describe(points).spatialReference)[0] is not None
        if source == E_RASTER and raster:
            return _vertical(arcpy.Describe(raster).spatialReference)[0] is not None
    except Exception:                                            # noqa: BLE001
        pass
    return None


def has_z(points):
    """For the dialog: True or False as the points have Z values, None when that cannot be told."""
    try:
        import arcpy

        return bool(arcpy.Describe(points).hasZ)
    except Exception:                                            # noqa: BLE001
        return None


def _spatial_reference(layer, what):
    import arcpy

    try:
        d = arcpy.Describe(layer)
    except Exception as e:                                       # noqa: BLE001
        raise StationSummaryError("{} could not be read: {}".format(what, e))
    sr = getattr(d, "spatialReference", None)
    if sr is None or not getattr(sr, "name", "") or sr.name == "Unknown":
        raise StationSummaryError("{} have no coordinate system, so their places on the earth are not known. "
                                  "Define it (Define Projection) and run the tool again.".format(what))
    return d, sr


def read_stations(layer):
    """(Stations, notes): the station points that the Weather Station Data tool writes, those that the layer
    shows (its selection and definition query are honored, and so is a join: a join kept to matching records
    hides the other points). ``notes`` is a dict: duplicates (IDs met more than once; the first is used),
    no_shape, no_elev, joined, shown (the points a joined layer shows) and in_class (those of its feature
    class; None when that cannot be counted)."""
    import arcpy
    import clip_tools

    d, sr = _spatial_reference(layer, "The station points")
    if str(getattr(d, "shapeType", "")) != "Point":
        raise StationSummaryError("The stations must be points: give the station points that the Weather "
                                  "Station Data tool writes.")
    names, joined = own_fields(layer)
    if "station_id" not in names:
        raise StationSummaryError("The station points have no field Station_ID. Give the station points that "
                                  "the Weather Station Data tool writes.")
    wgs = arcpy.SpatialReference(4326)
    direct = int(getattr(sr, "factoryCode", 0) or 0) == 4326
    fields = [names["station_id"], "OID@", "SHAPE@XY" if direct else "SHAPE@"]
    k_elev = k_name = None
    if "elev_m" in names:
        k_elev = len(fields)
        fields.append(names["elev_m"])
    if "name" in names:
        k_name = len(fields)
        fields.append(names["name"])
    sids, lon, lat, elev, labels, oids = [], [], [], [], [], []
    seen, twice, no_shape = set(), [], 0
    shown = set()
    with arcpy.da.SearchCursor(layer, fields) as cur:
        for row in cur:
            if joined:
                # a join of one row to many shows a point once for each of those rows: it is one station
                if row[1] in shown:
                    continue
                shown.add(row[1])
            sid = str(row[0] or "").strip()
            if not sid:
                continue
            if sid in seen:
                twice.append(sid)
                continue
            if direct:
                xy = row[2]
                if xy is None or xy[0] is None or xy[1] is None:
                    no_shape += 1
                    continue
                x, y = float(xy[0]), float(xy[1])
            else:
                geom = row[2]
                if geom is None or geom.firstPoint is None:
                    no_shape += 1
                    continue
                pt = clip_tools.project_geometry(geom, wgs).firstPoint
                x, y = float(pt.X), float(pt.Y)
            if not (x == x and y == y and -90.0 <= y <= 90.0):
                no_shape += 1
                continue
            seen.add(sid)
            sids.append(sid)
            lon.append(x)
            lat.append(y)
            elev.append(number(row[k_elev]) if k_elev is not None else None)
            labels.append(str(row[k_name] or "") if k_name is not None else "")
            oids.append(row[1])
    if not sids:
        raise StationSummaryError("The station points hold no station (if the layer has a selection or a "
                                  "definition query, only the stations it shows are used).")
    st = Stations(sids, lon, lat, elev, labels, oids)
    in_class = None
    if joined:
        try:
            in_class = int(arcpy.management.GetCount(d.catalogPath)[0])
        except Exception:                                        # noqa: BLE001
            in_class = None
    return st, {"duplicates": twice, "no_shape": no_shape, "no_elev": int((~np.isfinite(st.elev)).sum()),
                "has_elev_field": k_elev is not None, "joined": joined, "shown": len(shown) if joined else None,
                "in_class": in_class}


def unit_factor(units):
    """Meters in one of the elevation units of the dialog; None when ``units`` is none of them."""
    text = str(units or "").strip().lower()
    for name, factor in ELEV_UNITS.items():
        if name.lower() == text:
            return factor
    return None


def _vertical(sr):
    """(meters in one unit, the unit's name) of a spatial reference's vertical coordinate system; (None, None)
    when it has none."""
    try:
        vcs = sr.VCS
        if vcs is None:
            return None, None
        m = float(vcs.metersPerUnit)
        if m > 0 and m == m:
            return m, str(vcs.linearUnitName or "units")
    except Exception:                                            # noqa: BLE001
        pass
    return None, None


NEED_UNITS = ("Choose the units of the elevations: {} not say what they are.")


def raster_elevations(raster, geoms, cancelled=None):
    """(values, spatial reference, name): the raster's value at every point geometry of ``geoms`` (None for
    a point off the raster or on cells with no value), in the raster's own units. A value is the bilinear
    interpolation of the four cell centers around the point; where one of the four has no value, the value of
    the cell the point lies in."""
    import arcpy
    import clip_tools
    import mahalanobis as _mh

    try:
        d = arcpy.Describe(raster)
        rsr = d.spatialReference
        name = str(getattr(d, "baseName", "") or getattr(d, "name", "") or raster)
    except Exception as e:                                       # noqa: BLE001
        raise StationSummaryError("The elevation raster could not be read: {}".format(e))
    if rsr is None or not getattr(rsr, "name", "") or rsr.name == "Unknown":
        raise StationSummaryError("The elevation raster has no coordinate system. Define it (Define Projection) "
                                  "and run the tool again.")
    gdal = _mh._gdal()
    path, tmp = _mh._gdal_source_path(raster, arcpy.env.scratchFolder)
    out = [None] * len(geoms)
    ds = None
    try:
        ds = gdal.Open(path)
        band = ds.GetRasterBand(1)
        nodata = band.GetNoDataValue()
        mask = band.GetMaskBand()
        gt = ds.GetGeoTransform()
        inv = gdal.InvGeoTransform(gt)
        wide, high = ds.RasterXSize, ds.RasterYSize
        for i, geom in enumerate(geoms):
            if cancelled is not None and i % 200 == 0 and cancelled():
                raise Cancelled()
            if geom is None:
                continue
            try:
                pt = clip_tools.project_geometry(geom, rsr).firstPoint
            except Exception:                                    # noqa: BLE001
                continue
            if pt is None or pt.X is None or pt.Y is None or pt.X != pt.X or pt.Y != pt.Y:
                continue
            px = inv[0] + inv[1] * pt.X + inv[2] * pt.Y
            py = inv[3] + inv[4] * pt.X + inv[5] * pt.Y
            if not (0 <= px < wide and 0 <= py < high):
                continue
            cx, cy = px - 0.5, py - 0.5                  # in cell centers
            x0 = int(min(max(math.floor(cx), 0), max(wide - 2, 0)))
            y0 = int(min(max(math.floor(cy), 0), max(high - 2, 0)))
            nx, ny = min(2, wide), min(2, high)
            block = band.ReadAsArray(x0, y0, nx, ny)
            good = mask.ReadAsArray(x0, y0, nx, ny)
            if block is None or good is None:
                continue
            block = block.astype(float)
            ok = (good != 0) & np.isfinite(block)
            if nodata is not None and nodata == nodata:
                ok &= block != nodata
            home = (min(max(int(py) - y0, 0), ny - 1), min(max(int(px) - x0, 0), nx - 1))
            if ok.all() and nx == 2 and ny == 2:
                fx = min(max(cx - x0, 0.0), 1.0)
                fy = min(max(cy - y0, 0.0), 1.0)
                top = block[0, 0] * (1 - fx) + block[0, 1] * fx
                low = block[1, 0] * (1 - fx) + block[1, 1] * fx
                out[i] = float(top * (1 - fy) + low * fy)
            elif ok[home]:
                out[i] = float(block[home])
    finally:
        band = mask = None
        ds = None
        if tmp:
            try:
                arcpy.management.Delete(tmp)
            except Exception:                                    # noqa: BLE001
                pass
    return out, rsr, name


def read_points(layer, id_field=None, elev_source=None, elev_field=None, elev_raster=None, elev_units=None,
                cancelled=None):
    """(Points, notes): the points that the layer shows (its selection and definition query are honored),
    with their elevations in meters when ``elev_source`` says where those come from. ``notes`` is a dict:
    words (what the points are), elevation (where the elevations came from, in words), no_shape, joined.

    A layer with a join: a field may be given as the layer has it (Points.Name) or by its plain name
    (Name), and a point that a join of one row to many shows once for each row is read once."""
    import arcpy
    import clip_tools
    import mahalanobis as _mh

    d, sr = _spatial_reference(layer, "The points")
    shape = str(getattr(d, "shapeType", ""))
    if shape != "Point":
        raise StationSummaryError(
            "This tool estimates at points, and these features are {}. Give a layer of points: for other "
            "features, points that stand for them, such as their centers.".format(
                {"Polygon": "polygons", "Polyline": "polylines", "Multipoint": "multipoints"}.get(shape, shape)))
    every = list(arcpy.ListFields(layer))
    joined = any("." in f.name for f in every)
    fields = ["OID@", "SHAPE@"]
    k_id = k_elev = None
    if id_field:
        f = _mh.field_of(layer, id_field, every)
        if f is None:
            raise StationSummaryError("The points have no field named {}.".format(id_field))
        k_id = len(fields)
        fields.append(f.name)
    factor = None
    how = ""
    if elev_source:
        if elev_source not in ELEV_SOURCES:
            raise StationSummaryError("\"{}\" is not one of the sources of elevation. They are: {}.".format(
                elev_source, "; ".join(ELEV_SOURCES)))
        factor = unit_factor(elev_units)
        if elev_source == E_FIELD:
            f = _mh.field_of(layer, elev_field, every)
            if f is None:
                raise StationSummaryError("Choose the field that holds the points' elevations."
                                          if not elev_field else
                                          "The points have no field named {}.".format(elev_field))
            if f.type not in _NUMBERS:
                raise StationSummaryError("The field {} does not hold numbers, so it cannot give elevations."
                                          .format(f.name))
            if factor is None:
                raise StationSummaryError(NEED_UNITS.format("a field does"))
            k_elev = len(fields)
            fields.append(f.name)
            how = "the field {} ({})".format(f.name, str(elev_units).lower())
        elif elev_source == E_Z:
            if not getattr(d, "hasZ", False):
                raise StationSummaryError("The points have no Z values. Choose a field or an elevation raster "
                                          "for their elevations.")
            m, unit = _vertical(sr)
            if m is not None:
                factor, how = m, "the points' Z values ({}, from their vertical coordinate system)".format(
                    unit.lower())
            elif factor is None:
                raise StationSummaryError(NEED_UNITS.format("the points have no vertical coordinate system, so "
                                                            "their Z values do"))
            else:
                how = "the points' Z values ({})".format(str(elev_units).lower())
        elif not elev_raster:
            raise StationSummaryError("Choose the elevation raster.")
    wgs = arcpy.SpatialReference(4326)
    direct = int(getattr(sr, "factoryCode", 0) or 0) == 4326
    oids, lon, lat, elev, idents, geoms = [], [], [], [], [], []
    no_shape = 0
    seen = set()
    with arcpy.da.SearchCursor(layer, fields) as cur:
        for n, row in enumerate(cur):
            if cancelled is not None and n % 500 == 0 and cancelled():
                raise Cancelled()
            if joined:
                # a join of one row to many shows a point once for each row: it is one point
                if row[0] in seen:
                    continue
                seen.add(row[0])
            geom = row[1]
            first = geom.firstPoint if geom is not None else None
            if first is None or first.X is None or first.Y is None:
                no_shape += 1
                continue
            pt = first if direct else clip_tools.project_geometry(geom, wgs).firstPoint
            x, y = float(pt.X), float(pt.Y)
            if not (x == x and y == y and -90.0 <= y <= 90.0):
                no_shape += 1
                continue
            z = None
            if elev_source == E_FIELD:
                z = number(row[k_elev])
            elif elev_source == E_Z:
                z = number(first.Z)
            oids.append(row[0])
            lon.append(x)
            lat.append(y)
            elev.append(None if z is None else z * factor)
            idents.append(row[k_id] if k_id is not None else None)
            if elev_source == E_RASTER:
                geoms.append(geom)
    if not oids:
        raise StationSummaryError("The layer holds no point (if it has a selection or a definition query, only "
                                  "the points it shows are used).")
    if elev_source == E_RASTER:
        values, rsr, name = raster_elevations(elev_raster, geoms, cancelled)
        m, unit = _vertical(rsr)
        if m is not None:
            factor, how = m, "the raster {} ({}, from its vertical coordinate system)".format(name, unit.lower())
        elif factor is None:
            raise StationSummaryError(NEED_UNITS.format("the raster has no vertical coordinate system, so it "
                                                        "does"))
        else:
            how = "the raster {} ({})".format(name, str(elev_units).lower())
        elev = [None if v is None else v * factor for v in values]
    pts = Points(oids, lon, lat, elev if elev_source else None, idents)
    return pts, {"elevation": how, "no_shape": no_shape, "joined": joined}


_DAY_TEXT = ("source", "qc_flags", "prcp_how")       # the text columns of a table of days that are read


def read_table(table, stations, date_from=None, date_to=None, cancelled=None):
    """The Raw of a table of values that the Weather Station Data tool writes (of days or of months), for the
    stations given: the rows that the table shows (a selection and a definition query are honored). A value
    whose element the row's QC_Flags names failed NOAA's checks and is left out."""
    import arcpy

    try:
        fields = list(arcpy.ListFields(table))
    except Exception as e:                                       # noqa: BLE001
        raise StationSummaryError("The table of values could not be read: {}".format(e))
    if any("." in f.name for f in fields):
        raise StationSummaryError(table_join_problem(table) or NOT_A_TABLE.format("Station_ID"))
    step, why = kind_of_fields([f.name for f in fields])
    if step is None:
        raise StationSummaryError(why)
    by = {f.name.lower(): f for f in fields}
    wanted, unknown = [], []
    for f in fields:
        low = f.name.lower()
        if low in _NOT_VALUES or f.type in ("OID", "Geometry", "Blob", "Raster", "GlobalID", "Guid", "Date",
                                             "DateOnly", "TimeOnly", "TimestampOffset"):
            continue
        code = canonical(f.name)
        if code is None:
            if f.type in _NUMBERS:
                unknown.append(f.name)
            continue
        wanted.append((f.name, code))
    if not wanted:
        raise StationSummaryError("The table of values has no column of an element of the Weather Station Data "
                                  "tool.")
    keys = [by["station_id"].name] + ([by["day"].name] if step == DAILY else [by["year"].name, by["month"].name])
    more = [by[n].name for n in (_DAY_TEXT if step == DAILY else ()) if n in by]
    names = keys + more + [n for n, _c in wanted]
    col_of = {s: j for j, s in enumerate(stations.sids)}
    try:
        got = _columns_fast(arcpy, table, by, names, step, col_of)
    except Cancelled:
        raise
    except Exception:                                            # noqa: BLE001
        got = _columns_slow(arcpy, table, names, step, col_of, len(keys), cancelled)
    station, tkeys, text, values = got
    columns = collections.OrderedDict()
    for (_name, code), v in zip(wanted, values):
        columns[code] = v
    built = None
    failed = 0
    if step == DAILY:
        if "source" in by:
            built = np.array([str(s or "").strip() == W.SOURCE_HOURS for s in text[by["source"].name]], bool)
        if "qc_flags" in by:
            flags = text[by["qc_flags"].name]
            for i in np.nonzero(np.array([bool(str(s or "").strip()) for s in flags], bool))[0]:
                for code in str(flags[i]).split():
                    col = columns.get(code.strip().upper())
                    if col is not None and col[i] == col[i]:
                        # only a value that was THERE is counted. The Weather Station Data tool leaves the
                        # cell of a failed value empty unless it is told to keep it, and an empty cell of a
                        # whole-number column is read as -999: seven empty DAPR cells were reported as "7
                        # value(s) that failed NOAA's checks were left out" (Jeff's run of 24 December 2026,
                        # whose table held no failed value at all). A dBASE table's -999 is no value either.
                        if abs(col[i] + 999.0) > 1e-9:
                            failed += 1
                        col[i] = np.nan
    skipped = None
    if step == DAILY and "prcp_how" in by:
        skipped = np.array([W.seam_left_out(s) for s in text[by["prcp_how"].name]], bool)
    raw = raw_from_keys(step, stations.sids, station, tkeys, columns, built, date_from, date_to, skipped)
    raw.unknown, raw.failed = unknown, failed
    return raw


def _month_keys(year, month):
    year, month = np.asarray(year, float), np.asarray(month, float)
    ok = np.isfinite(year) & np.isfinite(month) & (month >= 1) & (month <= 12) & (year > 0) & (year < 10000)
    return np.where(ok, year, 0).astype(np.int64) * 12 + np.where(ok, month, 1).astype(np.int64) - 1, ok


def _columns_fast(arcpy, table, by, names, step, col_of):
    """The table's columns as arrays, read in one piece (arcpy.da.TableToNumPyArray)."""
    nulls = {}
    for n in names:
        t = by[n.lower()].type
        if t in ("Double", "Single"):
            nulls[n] = np.nan
        elif t in ("Integer", "SmallInteger", "BigInteger"):
            nulls[n] = -999
        elif t == "String":
            nulls[n] = ""
    arr = arcpy.da.TableToNumPyArray(table, names, null_value=nulls)
    sid = np.char.strip(arr[names[0]].astype(str))
    uniq, inverse = np.unique(sid, return_inverse=True)
    station = np.array([col_of.get(u, -1) for u in uniq], np.int64)[inverse] if len(uniq) else np.zeros(0, np.int64)
    if step == DAILY:
        day = arr[names[1]]
        if day.dtype.kind == "M":
            bad = np.isnat(day)
            tkeys = np.where(bad, 0, day.astype("datetime64[D]").astype(np.int64) + 719163)
        else:
            days = [as_day(v) for v in day]
            bad = np.array([v is None for v in days], bool)
            tkeys = np.array([0 if v is None else v.toordinal() for v in days], np.int64)
        n_keys = 2
    else:
        tkeys, ok = _month_keys(arr[names[1]], arr[names[2]])
        bad = ~ok
        n_keys = 3
    station = np.where(bad, -2, station)
    text, values = {}, []
    for n in names[n_keys:]:
        col = arr[n]
        if n.lower() in _DAY_TEXT:
            text[n] = col
        elif col.dtype.kind in "fiu":
            values.append(col.astype(float))
        else:
            values.append(np.array([np.nan if number(v) is None else number(v) for v in col], float))
    keep = station != -2
    if not keep.all():
        station, tkeys = station[keep], tkeys[keep]
        text = {k: v[keep] for k, v in text.items()}
        values = [v[keep] for v in values]
    return station, tkeys, text, values


def _columns_slow(arcpy, table, names, step, col_of, n_keys, cancelled=None):
    """The same, a row at a time: for a table that cannot be read in one piece."""
    station, tkeys = [], []
    n_text = sum(1 for n in names[n_keys:] if n.lower() in _DAY_TEXT)
    text_names = names[n_keys:n_keys + n_text]
    text = {n: [] for n in text_names}
    values = [[] for _ in names[n_keys + n_text:]]
    with arcpy.da.SearchCursor(table, names) as cur:
        for k, row in enumerate(cur):
            if cancelled is not None and k % 2000 == 0 and cancelled():
                raise Cancelled()
            if step == DAILY:
                day = as_day(row[1])
                if day is None:
                    continue
                key = day.toordinal()
            else:
                y, m = number(row[1]), number(row[2])
                if y is None or m is None or not 1 <= m <= 12 or not 0 < y < 10000:
                    continue
                key = int(y) * 12 + int(m) - 1
            station.append(col_of.get(str(row[0] or "").strip(), -1))
            tkeys.append(key)
            for i, n in enumerate(text_names):
                text[n].append(row[n_keys + i])
            for i, v in enumerate(row[n_keys + n_text:]):
                v = number(v)
                values[i].append(np.nan if v is None else v)
    return (np.array(station, np.int64), np.array(tkeys, np.int64),
            {n: np.array(v, object) for n, v in text.items()}, [np.array(v, float) for v in values])


# ---------------------------------------------------------------------------
#  the table
# ---------------------------------------------------------------------------
DBF_FIELDS, GDB_FIELDS = P.DBF_FIELDS, P.GDB_FIELDS
SHARED = {"EMXT": "TMAX", "EMNT": "TMIN"}    # their days missing, months missing and stations are the other's
ID_LENGTH = 11                                # of a station's ID


def _tidy(x, places=2):
    if x is None:
        return None
    x = float(x)
    if not np.isfinite(x):
        return None
    return round(x, places) + 0.0


def _whole(x):
    if x is None or not np.isfinite(x):
        return None
    return int(round(float(x)))


def _degrees(x):
    v = _tidy(x, 1)
    return None if v is None else (v % 360.0) + 0.0


def units_words(col):
    return col.units or "no units"


ACROSS_WORDS = ", averaged across the years"


def column_alias(col, what=None):
    text = "{} ({})".format(col.label, _short_units(col.units)) if col.units else col.label
    return "{}: {}".format(text, what) if what else text


def too_wide(n_columns, dbf, layout):
    most = DBF_FIELDS if dbf else GDB_FIELDS
    if n_columns <= most - 1:
        return None
    if layout == L_WIDE:
        return ("With a row for each feature the table needs {} columns, and a {} holds {}. {}".format(
            n0(n_columns), "dBASE table" if dbf else "geodatabase table", n0(most),
            "Write the table to a geodatabase, or choose a row for each feature and period."
            if dbf and n_columns <= GDB_FIELDS - 1 else "Choose a row for each feature and period."))
    return ("The table needs {} columns, and a {} holds {}. Choose fewer elements, leave out the columns that "
            "describe the stations used{}.".format(
                n0(n_columns), "dBASE table" if dbf else "geodatabase table", n0(most),
                ", or write the table to a geodatabase" if dbf else ""))


def wide_field(col, row, key, dbf):
    """A column of the table with a row for each feature: TMAX_2025_01 and TMAX_Jan_ylo in a geodatabase,
    TMAX202501 in a dBASE table (ten letters at most: a name that does not fit is refused by table_plan)."""
    if not dbf:
        return "{}_{}".format(col.name, row.token) if key == "mean" else "{}_{}_{}".format(col.name, row.token, key)
    stem = col.stem if col.count is not None else col.name
    name = stem + row.short
    if len(name) > 10:
        name = stem + row.short[1:]
    if key != "mean":
        name += key[1:]
    return name


def long_columns(result, dbf=False):
    """The columns of values of the table with a row for each feature and period, in order: lists of
    [name, type, alias, length, definition, how to read the value of (row, feature)]."""
    out = []
    across = result.across_years
    st = result.settings
    stations = result.estimated and st["station_columns"] and not across
    monthly = bool(getattr(result, "months_first", False))      # each month estimated first (summarize)
    # month by month the nearest station that has a value can change, so there may be several
    nearest = st["n"] == 1 and not monthly
    sids = result.sids
    where = "at the point" if result.estimated else "at the station"
    for col in result.cols:
        values = result.values[col.name]
        ex = result.extra.get(col.name, {})
        read = _degrees if col.direction else _tidy
        what = "{}{}. Units: {}.".format(
            col.label, " ({})".format(col.count.words()) if col.count is not None and col.label != col.count.words()
            else "", units_words(col))
        if across:
            what = "The mean, across the years, of: " + what
        elif result.estimated and monthly:
            what += (" Estimated at the point month by month, each month from the stations near the point that "
                     "have it; the period is made of the months that could be estimated.")
        elif result.estimated:
            what += " Estimated from the stations near the point."
        # (the alias says the second step too: "Highest temperature (deg C)" for the mean of the years'
        # highest was the fault of Summarize ERA5 Data: tracker entry 69)
        out.append([col.name, "DOUBLE", column_alias(col) + (ACROSS_WORDS if across else ""), "", what,
                    (lambda k, i, v=values, f=read: f(v[k, i]))])
        if across:
            for key in YEAR_KEYS:
                if key in ex:
                    out.append(["{}_{}".format(col.stem, key), "DOUBLE", column_alias(col, YEAR_WORDS[key]), "",
                                "{}: the feature's {} among the years averaged. Units: {}.".format(
                                    col.name, YEAR_WORDS[key], units_words(col)),
                                (lambda k, i, v=ex[key], p=(3 if key == "ysd" else 2): _tidy(v[k, i], p))])
            out.append(["{}_yn".format(col.stem), "LONG", "{}: years averaged".format(col.name), "",
                        "{}: how many years have a value and were averaged.".format(col.name),
                        (lambda k, i, v=ex["yn"]: _whole(v[k, i]))])
            if "yinc" in ex:
                out.append(["{}_yinc".format(col.stem), "LONG",
                            "{}: years averaged that lack months".format(col.name), "",
                            "{}: how many of the years averaged lack one or more of their months{}. Such a year "
                            "is summarized from the months it has, so its total is low and its mean leaves "
                            "months out; with 0 here, every year averaged is whole.".format(
                                col.name, " (months that could not be estimated at the point)"
                                if result.estimated else ""),
                            (lambda k, i, v=ex["yinc"]: _whole(v[k, i]))])
            continue
        if col.name in SHARED and any(c.name == SHARED[col.name] for c in result.cols):
            continue
        if "Mis" in ex:
            name = col.mis if col.count is None else col.stem + "_Mis"
            base = name[:-4] if col.count is None else col.name
            out.append([name, "LONG", "Days missing: {}".format(base), "",
                        "The days of the period that have no value of {}{} {}{}".format(
                            col.count.element if col.count is not None else base,
                            ", or one that failed NOAA's checks," if result.table_step == DAILY else "",
                            where,
                            ": in a month that was estimated, the most at any station used; of a month that could "
                            "not be estimated, every day." if (result.estimated and monthly) else
                            ": the most at any station used." if result.estimated else
                            ". Every day of a month that has no row in the table of values is one of them."
                            if not result.each_day and result.summary not in (S_EACH, S_MONTH) else "."),
                        (lambda k, i, v=ex["Mis"]: _whole(v[k, i]))])
        if "MoMis" in ex and not result.each_day:
            out.append([col.stem + "_MoMis", "LONG", "Months missing: {}".format(col.name), "",
                        "How many months of the period {} (0: the period is complete){}".format(
                            "could not be estimated at the point, because no station within the distance has a "
                            "value of {} for them".format(col.name) if (result.estimated and monthly) else
                            "have no value of {}".format(col.name),
                            "." if (monthly or not result.estimated) else ": the most at any station used."),
                        (lambda k, i, v=ex["MoMis"]: _whole(v[k, i]))])
        if not stations:
            continue
        used = result.used.get(col.name)
        if nearest:
            if used is not None:
                out.append([col.stem + "_ID", "TEXT", "Station used: {}".format(col.name), ID_LENGTH,
                            "The ID of the station whose value of {} was used: the nearest one that has it."
                            .format(col.name),
                            (lambda k, i, u=used: sids[u[k, i, 0]] if u[k, i, 0] >= 0 else None)])
            out.append([col.stem + "_km", "DOUBLE", "Distance to the station (km): {}".format(col.name), "",
                        "The distance to that station, in kilometers on the WGS 84 ellipsoid.",
                        (lambda k, i, v=ex["kmNr"]: _tidy(v[k, i], 3))])
        else:
            out.append([col.stem + "_N", "LONG", "Stations used: {}".format(col.name), "",
                        "How many different stations the estimate of {} was made of, in all the months of the "
                        "period: from month to month the stations that have a value can change.".format(col.name)
                        if monthly else
                        "How many stations the estimate of {} was made of.".format(col.name),
                        (lambda k, i, v=ex["N"]: _whole(v[k, i]))])
            if used is not None:
                out.append([col.stem + "_IDs", "TEXT", "IDs of the stations used: {}".format(col.name),
                            used.shape[2] * (ID_LENGTH + 1) - 1,
                            "The IDs of the stations the estimate of {} was made of{}, the nearest first, with "
                            "commas between them{}.".format(
                                col.name, " in any month of the period" if monthly else "",
                                " (the nearest {} at most; the column ending in _N counts them all)".format(IDS_MOST)
                                if monthly else ""),
                            (lambda k, i, u=used: ",".join(sids[j] for j in u[k, i] if j >= 0) or None)])
            for key, label, words in (("kmNr", "Nearest", "the nearest"), ("kmAv", "Mean", "the mean of the"),
                                      ("kmMx", "Farthest", "the farthest")):
                out.append(["{}_{}".format(col.stem, key), "DOUBLE",
                            "{} distance to the stations used (km): {}".format(label, col.name), "",
                            "{}: {} distance{} to the stations used, in kilometers on the WGS 84 ellipsoid.".format(
                                col.name, words, "s" if key == "kmAv" else ""),
                            (lambda k, i, v=ex[key]: _tidy(v[k, i], 3))])
        if "dz" in ex:
            out.append([col.stem + "_dz", "DOUBLE", "Elevation of the point above the stations (m): {}".format(
                col.name), "",
                "{}: the elevation of the point minus that of the {}, in meters{}. Times the rate, it is how far "
                "the temperature was moved.".format(
                    col.name, "station used" if nearest else "stations used",
                    "" if nearest else " (their mean, weighted as the estimate is; then the mean of the months)"
                    if monthly else " (their mean, weighted as the estimate is)"),
                (lambda k, i, v=ex["dz"]: _tidy(v[k, i], 1))])
    return out


def period_definition(result):
    s = result.summary
    text = "The name of the period"
    if result.across_years:
        text += ": the same period of every year, averaged across the years"
    text += "."
    if s == S_SEASON:
        text += " " + P.SEASON_WORDS + ("" if result.across_years else " " + P.SEASON_YEAR)
    if s == S_WATER:
        text += " A water year runs from October to September and is named for the year it ends in."
    return text


def table_plan(result, layout=L_LONG, id_field=None, dbf=False):
    """(fields, row maker, lead): the table's columns as [name, type, alias, length, definition] lists, the
    feature's own columns first, and a function that gives the rows of feature number i (lists, None where
    there is no value). In the table with a row for each feature and period, a period in which the feature
    has no value of any element has no row."""
    rows, across = result.rows, result.across_years
    if result.estimated:
        fields = [["Feat_OID", "LONG", "Object ID of the point", "",
                   "The object ID of the point in the layer the table was made from."]]
        if id_field:
            fields.append([id_field[0], id_field[1], id_field[3] if len(id_field) > 3 else id_field[0],
                           id_field[2] or "", "A copy of the field {} of the points.".format(
                               id_field[3] if len(id_field) > 3 else id_field[0])])
    else:
        fields = [["Station_ID", "TEXT", "Station or record ID", ID_LENGTH,
                   "NOAA's identifier of the station: the Station_ID of the station points and of the table of "
                   "values."]]
    lead = len(fields)
    if layout == L_WIDE:
        names, cells = [], []
        for col in result.cols:
            ex = result.extra.get(col.name, {})
            read = _degrees if col.direction else _tidy
            for k, r in enumerate(rows):
                for key in ("mean",) + (tuple(k_ for k_ in YEAR_KEYS if k_ in ex) if across else ()):
                    name = wide_field(col, r, key, dbf)
                    names.append(name)
                    what = (r.label + (ACROSS_WORDS if across else "")) if key == "mean" \
                        else "{}, {}".format(r.label, YEAR_WORDS[key])
                    fields.append([name, "DOUBLE", column_alias(col, what), "",
                                   "{}{}. Units: {}. Period: {}.".format(
                                       col.label, (": the mean across the years" if across else "")
                                       if key == "mean" else ": the feature's {} among the years"
                                       .format(YEAR_WORDS[key]), units_words(col), r.label)])
                    v = result.values[col.name] if key == "mean" else ex[key]
                    cells.append((lambda i, v=v, k=k, f=(read if key == "mean" else _tidy): f(v[k, i])))
        if dbf and any(len(n) > 10 for n in names):
            raise StationSummaryError(
                "A dBASE table's column names have ten letters at most, and the periods of this table do not fit "
                "in them. Write the table to a geodatabase or as comma-separated text (.csv), or choose a row for "
                "each feature and period.")
        if len(set(n.lower() for n in names)) != len(names):
            raise StationSummaryError("Two columns of the table would have the same name. Choose the table format "
                                      "with a row for each feature and period.")

        def make_wide(i):
            return [[c(i) for c in cells]]
        return fields, make_wide, lead
    if layout != L_LONG:
        raise StationSummaryError("\"{}\" is not one of the table formats. They are: {}.".format(
            layout, "; ".join(LAYOUTS)))
    fields.append(["Period", "TEXT", "Period", 40, period_definition(result)])
    months = result.time_step == MONTHLY and result.summary != S_EACH
    if across:
        fields += [["Period_No", "LONG", "Order of the period within the year", "",
                    "The order of the period within the year (1 for January, or for DJF)."],
                   ["First_Year", "LONG", "First year averaged", "", "The first year of the periods averaged."],
                   ["Last_Year", "LONG", "Last year averaged", "", "The last year of the periods averaged."],
                   ["N_Years", "LONG", "Years in the span", "",
                    "How many years of the period the dates hold. Each element says in its own column (_yn) how "
                    "many of them have a value."]]
    else:
        fields += [["Start_Date", "DATE", "First day of the period", "", "The first day of the period."],
                   ["End_Date", "DATE", "Last day of the period", "", "The last day of the period."],
                   ["Year", "LONG", "Year the period is named for", "", "The year the period is named for."]]
        if months:
            fields.append(["N_Months", "LONG", "Months in the period", "",
                           "How many months the period has when none is missing."])
    body = long_columns(result, dbf)
    readers = [c[5] for c in body]
    fields += [c[:5] for c in body]
    have = np.zeros((len(rows), result.n_features), bool)
    for col in result.cols:
        have |= np.isfinite(result.values[col.name])

    def make(i):
        out = []
        for k in np.nonzero(have[:, i])[0]:
            r = rows[k]
            if across:
                row = [r.label, r.order, r.first_year, r.last_year, r.years]
            else:
                row = [r.label, datetime.datetime(r.start.year, r.start.month, r.start.day),
                       datetime.datetime(r.end.year, r.end.month, r.end.day), r.year]
                if months:
                    row.append(r.expected)
            row += [read(k, i) for read in readers]
            out.append(row)
        return out
    return fields, make, lead


def output_problem(out_table):
    return P.output_problem(out_table)


def _create(arcpy, out_table, fields, dbf):
    ws, name = os.path.split(out_table)
    if arcpy.Exists(out_table):
        arcpy.management.Delete(out_table)
    arcpy.management.CreateTable(ws, name)
    arcpy.management.AddFields(out_table, [[f[0], f[1], f[2], f[3] if f[3] else "", "", ""] for f in fields])
    if dbf:
        try:
            arcpy.management.DeleteField(out_table, ["Field1"])
        except Exception:                                        # noqa: BLE001
            pass


def write_table(result, heads, out_table, layout=L_LONG, layer=None, id_field=None, messages=None,
                cancelled=None, tick=None):
    """Creates the table and writes its rows. ``heads`` holds, for each feature, the values of its own
    columns: (object ID, the user's field) of a point, (station ID,) of a station. Returns (path, rows
    written, True when the table is a dBASE file, the fields as written)."""
    import arcpy
    import mahalanobis as _mh

    target = _mh.TableTarget(str(out_table))
    out_table, dbf = target.build, target.is_dbf
    idp = None
    if result.estimated and id_field and layer is not None:
        try:
            idp = P._id_plan(layer, id_field, out_table, dbf)
        except P.PrismError as e:
            raise StationSummaryError(str(e))
    fields, make, lead = table_plan(result, layout, idp, dbf)
    why = too_wide(len(fields), dbf, layout)
    if why:
        raise StationSummaryError(why)
    planned = [f[0] for f in fields]
    mine = 1 if idp else None
    taken = set()
    for i in [j for j in range(len(fields)) if j != mine] + ([mine] if idp else []):
        f = fields[i]
        base, k = f[0], 0
        while f[0].lower() in taken or f[0].lower() in ("objectid", "oid", "fid"):
            k += 1
            f[0] = "{}_{}".format(base[:8] if dbf else base, k)
        taken.add(f[0].lower())
    result.column_names = {p: f[0] for j, (p, f) in enumerate(zip(planned, fields)) if j != mine}
    # (a count of days that the user named as one of the tool's other columns, TMAX_N say, took the name or
    # lost it by the order of the columns, and nothing said which: the run now says it)
    result.own_renamed = [(p, f[0]) for j, (p, f) in enumerate(zip(planned, fields)) if j != mine and p != f[0]]
    result.id_column = fields[1][0] if idp else None
    result.id_alias = (fields[1][2] or None) if idp else None
    result.id_renamed = (planned[1], fields[1][0]) if idp and planned[1] != fields[1][0] else None
    as_text = bool(idp) and idp[1] == "TEXT"
    cut = None
    if as_text and dbf and idp[2]:
        # a dBASE column is sized for the BYTES of the values it copies (prism_summary.dbf_text_length)
        cut = fields[1][3] = P.dbf_text_length(idp[2], [h[1] for h in heads if len(h) > 1])

    def long_number(v):
        return isinstance(v, int) and not isinstance(v, bool) and abs(v) > 2147483647

    if result.estimated:
        if any(h[0] is not None and long_number(int(h[0])) for h in heads):
            fields[0][1] = "DOUBLE"
        if idp and idp[1] == "LONG" and any(long_number(h[1]) for h in heads):
            fields[1][1] = "DOUBLE"
    written = 0
    try:
        _create(arcpy, out_table, fields, dbf)
        types = [f[1] for f in fields]
        with arcpy.da.InsertCursor(out_table, [f[0] for f in fields]) as cur:
            for i, head in enumerate(heads):
                if cancelled is not None and i % 100 == 0 and cancelled():
                    raise Cancelled()
                if tick is not None and i % 100 == 0:
                    tick(i, len(heads))
                head = list(head[:lead])
                if idp:
                    ident = P.id_value(head[1])
                    if as_text and ident is not None and not isinstance(ident, str):
                        ident = str(ident)
                    if cut and ident is not None:
                        ident = P.dbf_text(ident, cut)
                    head[1] = ident
                for body in make(i):
                    row = head + body
                    if dbf:
                        row = _mh.shp_safe_attrs(row, types)
                    cur.insertRow(row)
                    written += 1
    except BaseException:
        try:
            if arcpy.Exists(out_table):
                arcpy.management.Delete(out_table)
        except Exception:                                        # noqa: BLE001
            pass
        target.discard()
        raise
    # the table is made to be joined or related to the features: an index on the column that names them
    id_columns = [fields[j][0] for j in range(lead)]
    result.indexed = _mh.index_columns(out_table, id_columns)
    result.not_indexed = _mh.no_index_sentence(out_table, id_columns, result.indexed)
    return target.finish(messages), written, dbf, fields


def accuracy_fields():
    return [["Station_ID", "TEXT", "Station or record ID", ID_LENGTH,
             "NOAA's identifier of the station: the Station_ID of the station points, to join or relate by."],
            ["Element", "TEXT", "Column tested", NAME_MOST, "The column of the table that was tested."],
            ["Descript", "TEXT", "What the column is", 120, "What the column is, with its units."],
            ["N_Tested", "LONG", "Values tested", "",
             "How many of the station's values were estimated from the other stations and compared."],
            ["MAE", "DOUBLE", "Mean absolute error", "",
             "The mean of the errors without their signs, in the column's units. An error is the estimate minus "
             "the station's record; for a direction it is the smaller angle between the two, in degrees."],
            ["Bias", "DOUBLE", "Bias (mean error)", "",
             "The mean of the errors with their signs: above 0, the estimates run high at this station. None for "
             "a direction."],
            ["RMSE", "DOUBLE", "Root mean squared error", "",
             "The square root of the mean of the squared errors. It counts a large miss for more than the mean "
             "absolute error does."],
            ["Mean_Rec", "DOUBLE", "Mean of the values recorded", "",
             "The mean of the station's recorded values that were tested. None for a direction."],
            ["Not_Est", "LONG", "Values not estimated", "",
             "How many of the station's values could not be estimated: no other station with a value within the "
             "maximum distance (or, for an adjusted temperature, no elevation)."]]


def write_accuracy(result, out_table, messages=None, cancelled=None):
    """The table of the accuracy test: a row for each station and column tested. Returns (path, rows written,
    True when it is a dBASE file, the fields)."""
    import arcpy
    import mahalanobis as _mh

    acc = result.accuracy
    target = _mh.TableTarget(str(out_table))
    path, dbf = target.build, target.is_dbf
    fields = accuracy_fields()
    by_name = {c.name: c for c in result.cols}
    written = 0
    try:
        _create(arcpy, path, fields, dbf)
        types = [f[1] for f in fields]
        with arcpy.da.InsertCursor(path, [f[0] for f in fields]) as cur:
            for j, sid in enumerate(result.sids):
                if cancelled is not None and j % 100 == 0 and cancelled():
                    raise Cancelled()
                for name, each in acc.by_station.items():
                    n, lost = int(each["n"][j]), int(each["not_est"][j])
                    if not n and not lost:
                        continue
                    col = by_name[name]
                    row = [sid, name, column_alias(col)[:120], n, _tidy(each["mae"][j], 3),
                           _tidy(each["bias"][j], 3), _tidy(each["rmse"][j], 3), _tidy(each["mean"][j], 3), lost]
                    if dbf:
                        row = _mh.shp_safe_attrs(row, types)
                    cur.insertRow(row)
                    written += 1
    except BaseException:
        try:
            if arcpy.Exists(path):
                arcpy.management.Delete(path)
        except Exception:                                        # noqa: BLE001
            pass
        target.discard()
        raise
    result.accuracy_indexed = _mh.index_columns(path, [fields[0][0]])
    return target.finish(messages), written, dbf, fields


# ---------------------------------------------------------------------------
#  what a run says: in its messages and in the table's metadata
# ---------------------------------------------------------------------------
def _f(x, places=2):
    return "{:.{}f}".format(float(x), places)


def how_words(result):
    """How the numbers were made, as sentences."""
    st = result.settings
    cols = result.cols
    # a column is named only in a table that has it: the table with a row for each feature has the values
    # alone (the review of 24 December 2026)
    long = getattr(result, "layout", L_LONG) == L_LONG
    monthly = bool(getattr(result, "months_first", False))
    other = " The table with a row for each feature and period has {}; this table format has not."
    out = []
    out.append("A value that is Null, an empty cell or -999 in the table of values is no value{}.".format(
        ", and so is a value that the row's QC_Flags says failed one of NOAA's checks"
        if result.table_step == DAILY else ""))
    if result.each_day:
        out.append("Each row is a day: the day's values estimated at the point from what the stations near it "
                   "recorded that day." if result.estimated else
                   "Each row is a day of the table of values, as the station recorded it.")
    else:
        if result.table_step == DAILY:
            out.append(
                "The days are first made into months, at each station, as the Weather Station Data tool makes its "
                "table of months: by the rules of NOAA's Global Summary of the Month (NCEI 2020). A month's mean or "
                "extreme needs all but 5 of its days and no more than 3 missing in a row; a total needs all but 5 "
                "days; the mean temperature is the mean of the month's mean daily highest and mean daily lowest.")
        else:
            out.append("The months are those of the table of values, as the Weather Station Data tool made them.")
        if result.summary not in (S_EACH, S_MONTH) or result.across_years:
            parts = ["a mean is the mean of its months' means, each month weighted by its number of days (NOAA's "
                     "own year is the plain mean of its twelve months, NCEI 2020, so it can differ a little)"]
            if any(c.kind == "sum" and c.count is None for c in cols):
                parts.append("a total is the sum of its months")
            if any(c.kind in ("highest", "lowest") for c in cols):
                parts.append("a highest or lowest value is the highest or lowest of its months")
            if any(c.kind == "vector" for c in cols):
                parts.append("a mean wind direction is the true mean direction of its months' directions, "
                             "calculated using circular statistical methods with each month weighted by its "
                             "days, never an arithmetic average of the degree values")
            if any(c.kind == "dirof" for c in cols):
                parts.append("the direction of a fastest wind is that of the month whose speed is the period's "
                             "highest")
            out.append("A period longer than a month is made of its months, {}: ".format(
                "at each point" if (monthly and result.estimated) else "at each station") + "; ".join(parts) + ".")
        if result.summary not in (S_EACH, S_MONTH):
            if not result.keep_incomplete:
                out.append("A period has a value only when every one of its months has one, as a year of NOAA's "
                           "is missing when any of its months is.")
            elif result.across_years:
                out.append("A period that lacks months is summarized from the months it has, so a year that lacks "
                           "months is averaged with the whole years: its total is low, and its mean leaves months "
                           "out.{}".format(" The column whose name ends in _yinc says how many of the years "
                                           "averaged are such years." if long else
                                           other.format("a column, ending in _yinc, that says how many of the "
                                                        "years averaged are such years")))
            else:
                out.append("A period that lacks months is summarized from the months it has.{}".format(
                    " The columns whose names end in _MoMis say how many it lacks." if long else
                    other.format("columns, ending in _MoMis, that say how many it lacks")))
    counts = [c for c in cols if c.count is not None]
    if counts:
        out.append(
            "A count of days ({}) is taken at each station, month by month. A month's count needs all but 5 of its "
            "days{}, so a count can be low by the days that have no value{}".format(
                "; ".join("{}: {}".format(c.name, c.count.words()) for c in counts),
                " (for a temperature or a wind speed, also no more than 3 missing in a row)"
                if any(W.element(c.count.element).family not in TOTAL_FAMILIES for c in counts) else "",
                "." if result.across_years else ": the column whose name ends in _Mis gives them." if long else
                "." + other.format("a column, ending in _Mis, that gives them")))
        if any(c.count.element == "WSFG" for c in counts) and result.table_step == DAILY:
            out.append("A day of wind built from hourly reports that reported no gust is not a missing day, as it "
                       "is none for the month's highest gust; it has no gust, so it is a day neither at or above "
                       "nor at or below a value.")
    if result.estimated or result.accuracy is not None:
        lead = "The value at a point" if result.estimated else "In the accuracy test, the value at a station"
        when = "month" if monthly else "day" if result.each_day else "period"
        if monthly:
            lead = ("Because periods that lack months are kept, each MONTH is estimated at the {0} first, and the "
                    "{0}'s months are then made into the period: a period is made of the months that could be "
                    "estimated, so a station that has 2 months of a year is never weighed against one that has "
                    "12. A month's value at a {0}".format("point" if result.estimated else "station"))
        if st["n"] == 1:
            out.append("{} is that of the nearest station that has a value for the {}, no farther than {} km "
                       "away. Distances are on the WGS 84 ellipsoid. Where no station within that distance has a "
                       "value there is none.".format(lead, when, _f(st["max_km"], 1).rstrip("0").rstrip(".")))
        else:
            out.append(
                "{} is estimated from the nearest {} stations that have a value for the {}, no farther than {} "
                "km away, each weighted by 1 / distance to the power {} (inverse distance weighting; with fewer "
                "such stations, from those there are). Distances are on the WGS 84 ellipsoid. Where no station "
                "within that distance has a value there is none.{}".format(
                    lead, st["n"], when, _f(st["max_km"], 1).rstrip("0").rstrip("."), "{:g}".format(st["power"]),
                    "" if (monthly or result.each_day) else
                    " The values are combined in time at each station first, and estimated in space afterward."))
        temps = [c for c in cols if c.adjust]
        if temps and st["adjust"]:
            out.append(
                "Temperatures are adjusted for elevation: before the stations' values are combined, each is moved "
                "to the elevation of the point by {} degrees C for every 1,000 m for a daily highest temperature "
                "(and a period's highest), {} for a daily lowest (and a period's lowest) and their average, {}, for "
                "a mean temperature: cooler where the point is higher. The stations' elevations are their Elev_m, "
                "from NOAA's station list. No other element is adjusted.".format(
                    "{:g}".format(st["rate_max"]), "{:g}".format(st["rate_min"]),
                    "{:g}".format((st["rate_max"] + st["rate_min"]) / 2.0)))
            if any(c.count is not None for c in temps):
                out.append("For a count of days of a temperature, each station's days are moved to the point's "
                           "elevation first and counted there, and the stations' counts are then combined.")
        elif temps:
            out.append("Temperatures are NOT adjusted for elevation: a point is given the temperatures of the "
                       "stations near it, whatever their elevations.")
        if any(c.kind == "vector" for c in cols):
            out.append("A mean wind direction at a point is the weighted true mean direction of the stations' "
                       "directions, calculated using circular statistical methods, never an arithmetic average "
                       "of the degree values.")
        if result.each_day and any(c.wet_dry for c in cols):
            out.append(
                "A day's precipitation is first judged wet or dry, as Daymet does (Thornton et al. 1997: 221-222): "
                "the day is wet at the point when the stations that recorded precipitation carry {:g} or more of "
                "the weight of the stations used, and its amount is then the weighted mean of the wet stations "
                "only; otherwise it is 0.".format(POP_CRIT))
    if result.across_years:
        out.append("Each average is that of the same period across the years, at each feature. The columns whose "
                   "names end in ylo, yhi and ysd are the feature's lowest value among those years, its highest, "
                   "and the sample standard deviation of its yearly values (none for a single year){}".format(
                       "; the column ending in yn says how many years have a value." if long else
                       "." + other.format("a column, ending in yn, that says how many years have a value")))
    return out


def rate_words(result):
    """What rate of temperature with elevation the run's own stations imply, as a sentence; None when the
    run has no use for it."""
    if not result.rates or not any(c.adjust for c in result.cols):
        return None                      # no temperature among the columns: the rate is nothing to this run
    st = result.settings
    hi, lo = result.rates.get("TMAX", (None, 0)), result.rates.get("TMIN", (None, 0))
    km = _f(st["max_km"], 1).rstrip("0").rstrip(".")
    if hi[0] is None and lo[0] is None:
        return ("The stations do not say what rate of temperature with elevation they imply: no two of them "
                "within {} km of each other are {:g} m or more apart in elevation and have values of TMAX or TMIN "
                "at the same times.".format(km, PAIR_DZ))

    def words(rate):
        return "{} {} degrees C".format("falls" if rate >= 0 else "RISES", _f(abs(rate), 1))
    parts = []
    if hi[0] is not None:
        parts.append("the daily highest temperature {} for every 1,000 m of climb ({} pairs of stations)".format(
            words(hi[0]), n0(hi[1])))
    if lo[0] is not None:
        parts.append("the daily lowest {} ({} pairs)".format(words(lo[0]), n0(lo[1])))
    text = ("The rate that the run's own stations imply, from the pairs of stations within {} km of each other "
            "and {:g} m or more apart in elevation: {}.".format(km, PAIR_DZ, "; ".join(parts)))
    if st["adjust"]:
        text += " The run used {:g} and {:g}.".format(st["rate_max"], st["rate_min"])
    return text


def accuracy_lines(result):
    """The accuracy test, as sentences: one that says what it is, then one for each column."""
    acc = result.accuracy
    if acc is None:
        return []
    km = _f(result.settings["max_km"], 1).rstrip("0").rstrip(".")
    out = ["Accuracy test (leave-one-out cross-validation): each station was estimated from the OTHER stations "
           "with the settings of this run, period by period, and the estimate compared with what the station "
           "recorded.{} An error is the estimate minus the record. The mean absolute error is the mean size of the "
           "errors; the bias is their mean with their signs (above 0: the estimates run high); the root mean "
           "squared error counts a large miss for more.".format(
               " With periods that lack months kept, each month is estimated first, and a period's estimate and "
               "its record are both made of the months that the station has and that could be estimated."
               if getattr(result, "months_first", False) else "")]
    for r in acc.rows:
        head = "{} ({}{})".format(r["name"], r["label"], ", " + r["units"] if r["units"] else "")
        moved = bool(r.get("adjusted"))                  # only a temperature moved with elevation needs them
        no_elev = int(r.get("no_elev") or 0)
        if not r["n"]:
            if not r.get("recorded", 1):
                out.append("{}: nothing to test: no station has a value of it for a period of this run.".format(head))
            elif moved and no_elev >= r["not_est"]:
                out.append("{}: no station could be tested: the stations that have a value have no elevation, so "
                           "nothing can be moved to them.".format(head))
            else:
                out.append("{}: no station could be tested: none has another station with a value{} within {} km."
                           .format(head, " and an elevation" if moved else "", km))
            continue
        if r["direction"]:
            text = ("{}: {} value(s) at {} station(s); mean absolute difference {} degrees (the smaller angle "
                    "between the two directions), root mean squared {} degrees".format(
                        head, n0(r["n"]), n0(r["stations"]), _f(r["mae"], 1), _f(r["rmse"], 1)))
        else:
            text = "{}: {} value(s) at {} station(s); mean absolute error {}, bias {}, root mean squared error {}".format(
                head, n0(r["n"]), n0(r["stations"]), _f(r["mae"]), "{:+.2f}".format(r["bias"]), _f(r["rmse"]))
            if r["pct_mae"] is not None:
                text += " (the mean absolute error is {}% of the mean value recorded, {}; the bias {}%)".format(
                    _f(r["pct_mae"], 1), _f(r["mean"]), "{:+.1f}".format(r["pct_bias"]))
        if r["wet_right"] is not None:
            text += "; wet or dry was right on {}% of the days".format(_f(r["wet_right"], 1))
        if r["not_est"]:
            lost, far = int(r["not_est"]), "no other station with a value{} within {} km".format(
                " and an elevation" if moved else "", km)
            if moved and no_elev >= lost:
                why = "at station(s) that have no elevation, so nothing can be moved to them"
            elif moved and no_elev:
                why = "{} at station(s) that have no elevation; {} with {}".format(n0(no_elev), n0(lost - no_elev), far)
            else:
                why = far
            text += "; {} recorded value(s) could not be estimated ({})".format(n0(lost), why)
        out.append(text + ".")
    return out


NCEI_2020 = ("NOAA National Centers for Environmental Information, 2020: Global Summary of the Month/Year "
             "Dataset Description Document, version 1.0.2.")


def source_credits(table):
    """The credits of the table of values, which the Weather Station Data tool wrote with NOAA's citations."""
    try:
        import arcpy

        try:
            table = arcpy.Describe(table).catalogPath or table       # a table view's own table
        except Exception:                                        # noqa: BLE001
            pass
        text = arcpy.metadata.Metadata(table).credits
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", str(text or ""))).strip()
    except Exception:                                            # noqa: BLE001
        return ""


def stamp_metadata(table, result, words, fields=None, credits="", messages=None, accuracy_table=False):
    """Title, tags, summary, description, credits, and a definition of every column with its units. Never
    raises: metadata is a courtesy, not the result. ``words``: who the table is for and what it was made of,
    {"features", "stations", "values"}."""
    credit = credits or ("NOAA National Centers for Environmental Information: Global Historical Climatology "
                         "Network - Daily (GHCN-Daily) and - Hourly (GHCNh), as downloaded by the Weather Station "
                         "Data tool. The table of values this table was made from says how to cite the data.")
    try:
        import arcpy

        cols = result.cols
        # the periods the table holds values of (periods_with_values): not one that has none at all
        filled = periods_with_values(result)
        rows = [r for r, f in zip(result.rows, filled) if f] or result.rows
        para = lambda head, text: "<p><b>{}</b> {}</p>".format(G.html_text(head), G.html_text(text))    # noqa: E731
        span = ""
        if rows:
            span = "{} to {}".format(rows[0].label, rows[-1].label) if len(rows) > 1 else rows[0].label
        made = ("{} for {}: {}, summarized by \"{}\"{}; {} {}. From the table of values {} and the station points "
                "{}. Written on {} by the {} tool of Wildlife and Forestry Tools for ArcGIS Pro.".format(
                    "The accuracy test of weather station data estimated" if accuracy_table else
                    "Weather station data estimated" if result.estimated else "Weather station data",
                    words.get("features") or "features", ", ".join(c.name for c in cols), result.summary,
                    ", then averaged across the years" if result.across_years else "", n0(len(rows)),
                    "period" if len(rows) == 1 else "periods" + (" ({})".format(span) if span else ""),
                    words.get("values") or "", words.get("stations") or "", datetime.date.today().isoformat(),
                    TOOL))
        items = ["<b>{}</b>: {}".format(G.html_text(f[0]), G.html_text(f[4] if len(f) > 4 else f[2]))
                 for f in fields or []]
        acc = accuracy_lines(result)
        rate = rate_words(result)
        description = (
            "<p>" + G.html_text(
                "{} made by the {} tool of Wildlife and Forestry Tools from the station points and the table of "
                "values of the Weather Station Data tool. The values are measurements of weather stations, from "
                "NOAA's Global Historical Climatology Network{}".format(
                    "The accuracy test of a table of weather station data," if accuracy_table else
                    "A table of weather station data,", TOOL,
                    "; at the points of this table they are ESTIMATES from the stations near each point, not "
                    "measurements." if result.estimated else ".")) + "</p>"
            + para("How the numbers were made.", " ".join(how_words(result)))
            + (para("How good the estimates are.", " ".join(acc)) if acc else "")
            + (para("Temperature and elevation.", rate) if rate else "")
            + "<p><b>The columns.</b></p>" + G.html_list(items)
            + para("Values that could not be worked out.", "NULL in a geodatabase table, an empty cell in "
                   "comma-separated text (.csv), -999 in a dBASE table.")
            + para("How to cite the data.", credit)
            + "<p><b>References.</b></p>" + G.html_list(
                [G.html_text(NCEI_2020), G.html_text(THORNTON_1997), G.html_text(STAHL_2006)]))
        md = arcpy.metadata.Metadata(table)
        md.title = os.path.basename(str(table))
        md.tags = ("weather stations, GHCN-Daily, GHCNh, NOAA, climate, summary, interpolation, Wildlife and "
                   "Forestry Tools")
        md.summary = made
        md.description = description
        md.credits = credit
        md.save()
    except Exception as e:                                       # noqa: BLE001
        if messages is not None:
            try:
                messages.addWarningMessage("Could not write the table's metadata: {}".format(e))
            except Exception:                                    # noqa: BLE001
                pass
    if fields:
        try:
            import tool_metadata

            tool_metadata.set_entity_and_fields(
                table, entity=("The accuracy test of weather station data estimated at points, made by the {} "
                               "tool." if accuracy_table else "A table of weather station data for {}, made by "
                               "the {} tool.").format(*([TOOL] if accuracy_table else
                                                        [words.get("features") or "features", TOOL])),
                fields=[{"name": f[0], "description": f[4] if len(f) > 4 else f[2]} for f in fields],
                messages=messages)
        except Exception:                                        # noqa: BLE001
            pass


# ---------------------------------------------------------------------------
#  charts of the table (as prism_summary's: one table format only)
# ---------------------------------------------------------------------------
CHART_SERIES = P.CHART_SERIES
NO_CHART_WIDE = P.NO_CHART_WIDE
NO_CHART_DIRECTION = ("A direction is not charted: its degrees jump from 359 back to 0, so a line would mislead. "
                      "The Polar Plots tool draws directions.")
# A day's weather type is 1 or nothing (NOAA's files hold no 0 for it), so its chart would be a row of 1s; a
# month's or a longer period's is a number of days and is charted. Jeff, 19 December 2026: "Would it be a line
# going back and forth from 0 to 1?"
NO_CHART_TYPE = ("A weather type of a single day is not charted: it is 1 on a day it was reported and empty on "
                 "every other day, so a chart would show nothing but 1s. Summarize by month or by a longer period "
                 "to chart the number of days with it.")
NO_CHART_TIME = ("A time of day is not charted: it is written as hours and minutes (HHMM), which a line cannot "
                 "follow.")
TIMES_OF_DAY = ("FMTM", "PGTM")


def not_charted(result):
    """[(names of the columns, why)] for the columns of values, other than the directions, that no chart is
    made of."""
    by_why = collections.OrderedDict()
    for c in result.cols:
        why = getattr(c, "no_chart", "")
        if why and not c.direction:
            by_why.setdefault(why, []).append(c.name)
    return [(names, why) for why, names in by_why.items()]


def chart_specs(result, layout=L_LONG, names=None, split_column=None, split_alias=None, kinds=0, dbf=False):
    """(charts to make of the table, why none), as prism_summary.chart_specs: one chart for each column of
    values but the directions. ``split_column``: the column that names the features (Station_ID, or the copy
    of the user's field), with ``kinds`` different values."""
    names = names or {}

    def col_name(name):
        return names.get(name, name)

    if layout != L_LONG:
        return [], NO_CHART_WIDE
    rows, across = result.rows, result.across_years
    cols = [c for c in result.cols if not c.direction and not getattr(c, "no_chart", "")]
    n = result.n_features
    if not cols:
        whys = ([NO_CHART_DIRECTION] if any(c.direction for c in result.cols) else []) + [
            why for _names, why in not_charted(result)]
        return [], " ".join(whys) or NO_CHART_DIRECTION
    if not rows or not n:
        return [], "The table has no rows to chart."
    if not across and len(rows) < 2:
        return [], "The table holds one period for each feature, so there is nothing to chart over time."
    if dbf and any(not np.all(np.isfinite(result.values[c.name])) for c in cols):
        return [], ("The table is a dBASE table and holds missing values, which a dBASE table keeps as -999 and a "
                    "chart would draw as data. Write the table to a geodatabase to have charts.")
    summary = result.summary
    if summary == S_EACH:
        unit = "day" if result.time_step == DAILY else "month"
    else:
        unit = {S_MONTH: "month", S_SEASON: "season", S_YEAR: "calendar year", S_WATER: "water year",
                S_YEAR_FROM: "year", S_OWN: "season", S_ALL: "span"}[summary]
    interval = {"day": ("DAYS", 1), "month": ("MONTHS", 1)}.get(unit) or (
        ("MONTHS", 3) if summary == S_SEASON else ("YEARS", 1))
    split, how = None, ""
    whom = "points" if result.estimated else "stations"
    if n > 1:
        if split_column and 1 < kinds <= CHART_SERIES:
            split = col_name(split_column)
            if kinds < n:
                how = " (mean of the {} of each {})".format(whom, split)
        else:
            how = " (mean of {} {})".format(n0(n), whom)
    legend = None if split is None else (split_alias or split)

    def how_of(c):
        """A chart of the mean of the features says how many of them it is the mean of: a station that does
        not record the element has no value of it and is not in the mean (Jeff's Wyoming run: "mean of 32
        stations" over a mean of the 3 that report glaze or rime, hence 0.33 and 0.67 of a day)."""
        if split is not None or n <= 1:
            return how
        m = int(np.isfinite(result.values[c.name]).any(axis=0).sum())
        if m >= n:
            return how
        if m == 1:
            return " (the 1 of {} {} with values)".format(n0(n), whom)
        return " (mean of the {} of {} {} with values)".format(n0(m), n0(n), whom)

    specs = []
    for c in cols:
        mean = col_name(c.name)
        y_title = column_alias(c)
        how_c = how_of(c)
        if across:
            first = min(r.first_year for r in rows)
            last = max(r.last_year for r in rows)
            years = "{}".format(first) if first == last else "{} to {}".format(first, last)
            y = [mean] if split else [col_name(c.stem + "_ylo"), mean, col_name(c.stem + "_yhi")]
            specs.append({"kind": "bar", "code": c.name, "x": col_name("Period"), "y": y, "split": split,
                          "legend": legend, "aggregation": "MEAN", "sort": [r.label for r in rows],
                          "title": "{}: average {}, {}{}".format(c.label, unit, years, how_c),
                          "x_title": unit[:1].upper() + unit[1:], "y_title": y_title})
        else:
            specs.append({"kind": "line", "code": c.name, "x": col_name("Start_Date"), "y": [mean], "split": split,
                          "legend": legend, "aggregation": "MEAN", "interval": interval,
                          "title": "{} by {}{}".format(c.label, unit, how_c),
                          "x_title": unit[:1].upper() + unit[1:], "y_title": y_title})
    return specs, None


build_charts = P.build_charts
open_charts = P.open_charts
open_charts_of = P.open_charts_of
find_table = P.find_table
add_table_to = P.add_table_to
show_table = P.show_table


# ---------------------------------------------------------------------------
#  the run
# ---------------------------------------------------------------------------
def run(stations, values_table, out_table, **kwargs):
    """See ``_run``. Returns its Result."""
    import arcpy

    try:
        auto = arcpy.env.autoCancelling
    except Exception:                                            # noqa: BLE001
        auto = None
    try:
        if auto is not None:
            arcpy.env.autoCancelling = False
        try:
            return _run(stations, values_table, out_table, **kwargs)
        except P.PrismError as e:
            raise StationSummaryError(str(e))
        except MemoryError:
            raise StationSummaryError("The computer ran out of memory. Use fewer stations, a shorter span of dates "
                                      "or fewer elements; of a long record, summarize the months rather than "
                                      "each day.")
    finally:
        if auto is not None:
            try:
                arcpy.env.autoCancelling = auto
            except Exception:                                    # noqa: BLE001
                pass


def _some(items, most=8):
    items = [str(i) for i in items]
    return ", ".join(items[:most]) + (" ..." if len(items) > most else "")


def _same_path(a, b):
    def norm(p):
        return os.path.normcase(os.path.abspath(str(p).strip().strip("'\"").replace("/", "\\").rstrip("\\")))
    return bool(a) and bool(b) and norm(a) == norm(b)


def _run(stations, values_table, out_table, in_points=None, id_field=None, elements=None, date_from=None,
         date_to=None, summary=S_MONTH, first_month=None, last_month=None, across_years=False, layout=L_LONG,
         keep_incomplete=False, day_counts=None, method=M_WEIGHTED, n_stations=DEFAULT_N, max_km=DEFAULT_KM,
         power=DEFAULT_POWER, adjust=False, elev_source=None, elev_field=None, elev_raster=None, elev_units=None,
         rate_max=RATE_MAX, rate_min=RATE_MIN, station_columns=True, out_accuracy=None, messages=None,
         stations_name=None, points_name=None, values_name=None):
    """Reads the station points, the table of values and (when given) the points; works out the table
    (summarize); writes it, the optional table of the accuracy test and their metadata. Returns the Result,
    with ``table``, ``written``, ``fields``, ``charts``, ``no_charts`` and ``accuracy_table`` added."""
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
        raise StationSummaryError("\"{}\" is not one of the table formats. They are: {}.".format(
            layout, "; ".join(LAYOUTS)))
    why = output_problem(out_table)
    if why:
        raise StationSummaryError(why)
    out_table = str(out_table).strip().strip("'\"").rstrip("\\/")
    out_accuracy = str(out_accuracy).strip().strip("'\"").rstrip("\\/") if out_accuracy else None
    why = count_names_problem(day_counts, out_table, layout, id_field if in_points else None)
    if why:
        raise StationSummaryError(why)
    if out_accuracy:
        why = output_problem(out_accuracy)
        if why:
            raise StationSummaryError("The table of the accuracy test: " + why)
        if _same_path(out_table, out_accuracy) or _mh.same_dataset(out_table, out_accuracy):
            raise StationSummaryError("The table of the accuracy test needs a name of its own: it is the same as "
                                      "the table of values to write.")
    estimating = bool(in_points)
    asked = bool(adjust) and (estimating or bool(out_accuracy))
    check_settings(method, n_stations, max_km, power, asked, rate_max, rate_min, estimating or bool(out_accuracy))
    dbf = _mh.is_dbf_table(str(out_table))

    step(0, "Reading the station points")
    st, notes = read_stations(stations)
    say("Station points: {} station(s){}.".format(n0(len(st)), " of " + stations_name if stations_name else ""))
    if notes.get("joined"):
        shown, in_class = notes.get("shown"), notes.get("in_class")
        if in_class is not None and shown is not None and shown >= in_class:
            say("The station layer has a join. It shows all {} points of its feature class.".format(n0(in_class)))
        elif in_class is not None and shown is not None:
            warn("The station layer has a join, and the stations that the joined layer shows are used: {} of "
                 "the {} points of its feature class. A join that keeps only matching records hides the other "
                 "stations, and they take no part in this run.".format(n0(shown), n0(in_class)))
        else:
            warn("The station layer has a join, and the stations that the joined layer shows are used. A join "
                 "that keeps only matching records hides the other stations, and they take no part in this "
                 "run.")
    if notes["duplicates"]:
        warn("{} station ID(s) are on more than one point; the first point of each was used: {}.".format(
            n0(len(set(notes["duplicates"]))), _some(sorted(set(notes["duplicates"])))))
    if notes["no_shape"]:
        warn("{} station point(s) have no place on the earth and were left out.".format(n0(notes["no_shape"])))
    step(1, "Reading the table of values")
    raw = read_table(values_table, st, date_from, date_to, cancelled)
    # elevations are needed only when a temperature is among what is asked for
    adjust = asked and wants_temperature(raw.codes, elements, day_counts)
    if asked and not adjust:
        say("No temperature is among the elements chosen, so nothing is adjusted for elevation.")
    if adjust and estimating and not elev_source:
        raise StationSummaryError("To adjust temperatures for elevation, say where the points' elevations come "
                                  "from: a field, an elevation raster or the points' Z values. Or uncheck the "
                                  "adjustment: the points are then given the temperatures of the stations near "
                                  "them, whatever their elevations.")
    if adjust and notes["no_elev"] == len(st):
        raise StationSummaryError("None of the station points has an elevation (the field Elev_m), so temperatures "
                                  "cannot be adjusted for elevation. Uncheck the adjustment.")
    if not raw.rows:
        raise StationSummaryError(
            "The table of values holds no row of these stations{}. The station points and the table must be those "
            "of the same run of the Weather Station Data tool (they go together by Station_ID).".format(
                " in the dates asked for" if (date_from or date_to) else ""))
    say("Table of values: a table of {}{}; {} row(s) of these stations, {} to {}.".format(
        "days" if raw.step == DAILY else "months", " ({})".format(values_name) if values_name else "",
        n0(raw.rows), raw.dates[0].isoformat() if raw.step == DAILY else raw.dates[0].strftime("%Y-%m"),
        raw.dates[-1].isoformat() if raw.step == DAILY else raw.dates[-1].strftime("%Y-%m")))
    if raw.other:
        say("{} row(s) of the table belong to stations that are not among the station points, and were left out."
            .format(n0(raw.other)))
    silent = raw.silent()
    if silent:
        say("{} station(s) have no value in the table{}: {}.".format(
            n0(len(silent)), " in these dates" if (date_from or date_to) else "", _some(silent)))
    if raw.step == DAILY and summary != S_EACH and (
            raw.dates[0].day != 1 or (raw.dates[-1] + datetime.timedelta(days=1)).day != 1):
        say("The days used run from {} to {}. A month that these days cut short is made by the same rules as any "
            "other, so it has a value only when few enough of its days are missing.".format(
                raw.dates[0].isoformat(), raw.dates[-1].isoformat()))
    if raw.failed:
        say("{} value(s) that failed NOAA's checks (named in the rows' QC_Flags) were left out.".format(
            n0(raw.failed)))
    if raw.unknown:
        say("Column(s) of the table that are not elements of the Weather Station Data tool were left out: {}."
            .format(_some(raw.unknown)))
    points = None
    how_elev = ""
    if estimating:
        step(3, "Reading the points")
        points, pnotes = read_points(in_points, id_field, elev_source if adjust else None, elev_field,
                                     elev_raster, elev_units, cancelled)
        how_elev = pnotes["elevation"]
        say("Points: {} point(s){}.".format(n0(len(points)), " of " + points_name if points_name else ""))
        if pnotes.get("joined"):
            import mahalanobis as _mh

            note, is_warning = _mh.join_note(in_points, "points", "The layer of points")
            if note:
                (warn if is_warning else say)(note)
        if pnotes["no_shape"]:
            warn("{} point(s) have no place on the earth and were left out.".format(n0(pnotes["no_shape"])))
        if adjust:
            say("Elevations of the points: {}.".format(how_elev))
            z = points.elev[np.isfinite(points.elev)]
            if elev_source == E_Z and len(z) and not np.any(z):
                # points are often given Z values of 0 that are no elevations
                warn("Every point's Z value is 0. Unless these points are at sea level, their Z values are not "
                     "elevations, and the temperatures here are adjusted as if they were: choose a field or an "
                     "elevation raster for the points' elevations instead.")
        if id_field:
            try:
                P._id_plan(in_points, id_field, out_table, dbf)
            except P.PrismError as e:
                raise StationSummaryError(str(e))

    def precheck(columns, plan):
        # before the long work: a table with a row for each feature that would have too many columns. The
        # columns are counted as table_plan makes them: one for each column of values and period, and across
        # the years three more (lowest year, highest year, standard deviation) for all but a direction.
        if layout != L_WIDE:
            return
        periods = len(set((p.order, p.group) for p in plan.periods)) if across_years else len(plan)
        each = sum((1 if (c.direction or not across_years) else 1 + len(YEAR_KEYS)) for c in columns)
        need = (1 + (1 if (estimating and id_field) else 0)) + each * periods
        if need > (DBF_FIELDS if dbf else GDB_FIELDS) - 1:
            raise StationSummaryError(too_wide(need, dbf, layout))

    result = summarize(raw, st, points, elements, summary, first_month, last_month, date_from, date_to,
                       across_years, keep_incomplete, day_counts, method, n_stations, max_km, power, adjust,
                       rate_max, rate_min, station_columns, True if out_accuracy else None, say, warn, step,
                       cancelled, precheck)
    result.how_elevation = how_elev
    result.layout = layout
    if result.left_out:
        warn("{} period(s) lack some of their {} in the table's dates and were left out: {}. Check \"Keep periods "
             "that lack some of their months\" to have them.".format(
                 n0(len(result.left_out)), "days" if result.time_step == DAILY else "months",
                 _some(result.left_out, 6)))
    for code in result.absent:
        warn("{}: the table of values holds no value of it for these stations and dates{}, so it has no column."
             .format(code, "" if result.each_day or raw.step == MONTHLY else
                     " (or it is an element that is given for each day only)"))
    for name, why_not in result.dropped:
        say("{} is given at the stations only and was left out: {}.".format(name, why_not))
    if estimating:
        if result.no_station:
            warn("{} point(s) have no station within {} km and have no row in the table: object ID(s) {}.".format(
                n0(len(result.no_station)), "{:g}".format(result.settings["max_km"]),
                _some([points.oids[p] for p in result.no_station])))
        if result.no_elevation:
            warn("{} point(s) have no elevation ({}), so their temperatures could not be adjusted for elevation "
                 "and they have NO value of the temperatures: object ID(s) {}.".format(
                     n0(len(result.no_elevation)), how_elev or "none was found",
                     _some([points.oids[p] for p in result.no_elevation])))
    if result.stations_no_elev:
        say("{} station(s) have no elevation in NOAA's station list and were not used for the adjusted "
            "temperatures.".format(n0(result.stations_no_elev)))
    words = {"features": ("the points of {}".format(points_name) if points_name else "points") if estimating
             else ("the stations of {}".format(stations_name) if stations_name else "the stations"),
             "stations": stations_name or "", "values": values_name or ""}
    step(98, "Writing the table")
    heads = ([(points.oids[i], points.idents[i]) for i in range(len(points))] if estimating
             else [(sid,) for sid in st.sids])
    table, written, dbf, fields = write_table(result, heads, out_table, layout, in_points, id_field, messages,
                                              cancelled)
    try:
        return _after_table(result, table, written, dbf, fields, layout, estimating, points, st, silent, words,
                            values_table, out_accuracy, messages, cancelled, say, warn)
    except BaseException:
        # a run that is cancelled or fails after its table is written leaves no table behind (Jeff's rule; the
        # review of 24 December 2026: cancelled while the table of the accuracy test was written, the run said
        # "No table was written" and left this one)
        _remove_table(table)
        if getattr(result, "accuracy_table", None):
            _remove_table(result.accuracy_table)
        raise


def _remove_table(path):
    """Removes a table this run wrote, and its metadata file beside it. Never raises."""
    try:
        import arcpy

        if arcpy.Exists(path):
            arcpy.management.Delete(path)
    except Exception:                                            # noqa: BLE001
        pass
    for extra in ("", ".xml"):
        try:
            if os.path.isfile(str(path) + extra):
                os.remove(str(path) + extra)
        except Exception:                                        # noqa: BLE001
            pass


def _after_table(result, table, written, dbf, fields, layout, estimating, points, st, silent, words, values_table,
                 out_accuracy, messages, cancelled, say, warn):
    """What a run says and does once its table is written: its messages, the table's metadata, the table of
    the accuracy test, the charts. Returns the Result."""
    import mahalanobis as _mh

    if getattr(result, "id_renamed", None):
        say("The field {} is named {} in the table, because the table has a column of its own named {}.".format(
            result.id_renamed[0], result.id_renamed[1], result.id_renamed[0]))
    for planned_name, written_name in getattr(result, "own_renamed", None) or []:
        warn("Two columns of the table were planned under the name {0}. One of them is named {1} in the table: "
             "the fields' aliases and the table's metadata say what each holds. To keep them apart by name, "
             "give the count of days another name.".format(planned_name, written_name))
    counted = [c for c in result.cols if c.count is not None]
    if dbf and layout == L_WIDE and counted:
        # the names the user gave are no columns of this table: say which column is which
        say("A dBASE table keeps ten letters of a column's name, so in this table format the counts of days are "
            "named for their order, with the period after: {}.".format(
                "; ".join("{} is {} ({})".format(c.stem, c.name, c.count.words()) for c in counted)))
    for line in how_words(result):
        say(line)
    line = rate_words(result)
    if line:
        say(line)
    for line in accuracy_lines(result):
        say(line)
    whom = "point" if estimating else "station"
    # the features that have a value of at least one column, in at least one period
    has = np.zeros(result.n_features, bool)
    for c in result.cols:
        has |= np.isfinite(result.values[c.name]).any(axis=0)
    with_rows = int(has.sum()) if layout == L_LONG else result.n_features
    # the periods that hold a value: a period with none at all (the month that the table's last day cuts
    # short) has no row, and is said apart, by name
    filled = periods_with_values(result)
    n_filled = int(filled.sum())
    say("Wrote {}: {} row(s) for {} {}(s) and {} period(s), worked out in {}.".format(
        table, n0(written), n0(result.n_features) if with_rows == result.n_features else "{} of {}".format(
            n0(with_rows), n0(result.n_features)), whom, n0(n_filled),
        "less than a second" if result.seconds < 1 else G.span(result.seconds)))
    empty = [r.label for r, f in zip(result.rows, filled) if not f]
    if empty and n_filled:
        say("{} more period(s) of the dates have no value of any element chosen at any {}{}, so {}: {}.".format(
            n0(len(empty)), whom, "" if result.each_day else " (a month with too many days missing has no value)",
            "they have no row" if layout == L_LONG else "their columns are empty", _some(empty, 6)))
    elif empty:
        # nothing at all: a table with no rows is no success to pass over in silence (the review of 24 December
        # 2026: the whole span of dates, cut short by the table's last day, wrote 0 rows without a word)
        longer = not result.each_day and result.summary not in (S_EACH, S_MONTH)
        warn("The table has no {}: {} of any element chosen at any {}.{}".format(
            "rows" if layout == L_LONG else "values",
            "the period of the dates ({}) has no value".format(empty[0]) if len(empty) == 1 else
            "none of the {} periods of the dates ({}) has a value".format(n0(len(empty)), _some(empty, 6)), whom,
            " A period longer than a month has a value only where every one of its months has one, and a month "
            "only when few enough of its days are missing: the month that the table's last day cuts short is "
            "often the one that fails. Check \"Keep periods that lack some of their months\" to summarize the "
            "months there are, or give a last day that ends a whole month."
            if (longer and not result.keep_incomplete) else
            "" if result.each_day else " A month has a value only when few enough of its days are missing."))
    if layout == L_LONG and written < result.n_features * n_filled:
        say("A {} has a row for a period only when it has a value of at least one element for it.".format(whom))
    if not estimating and not has.all():
        # (a point with no row is named above, with the reason: no station within the distance)
        none = [sid for sid, h in zip(result.sids, has) if not h and sid not in silent]
        if none:
            say("{} station(s) have rows in the table of values but no value of the elements chosen{}, {}: {}."
                .format(n0(len(none)), "" if result.each_day else " in any period (a month with too many days "
                        "missing has no value)", "so they have no row" if layout == L_LONG else
                        "so their rows are empty", _some(none)))
    if estimating and n_filled and not has.all():
        # a point that has stations near it and still no value is named too (the review of 24 December 2026:
        # 76 of 85 points had no row for an element that few stations record, and nothing said which)
        far = set(result.no_station)
        none = [points.oids[p] for p in range(result.n_features) if not has[p] and p not in far]
        if none:
            warn("{} point(s) have a station within {} km and still no value of any element chosen, in any "
                 "period, so {}: object ID(s) {}. No station within that distance has a value of these elements"
                 "{}{}.".format(
                     n0(len(none)), "{:g}".format(result.settings["max_km"]),
                     "they have no row" if layout == L_LONG else "their rows are empty", _some(none),
                     "" if result.each_day else " for a period",
                     ", or the point has no elevation, which an adjusted temperature needs"
                     if result.no_elevation else ""))
    if _mh.index_sentence(result.indexed):
        say(_mh.index_sentence(result.indexed))
    if result.not_indexed:
        say(result.not_indexed)
    if dbf:
        say("A dBASE table cannot hold NULL, so a value that could not be worked out is -999.")
    credits = source_credits(values_table)
    say("The table's metadata defines every column, with its units, and says how the numbers were made.")
    stamp_metadata(table, result, words, fields, credits, messages)
    result.accuracy_table = None
    if out_accuracy and result.accuracy is not None:
        path, n_acc, _dbf, acc_fields = write_accuracy(result, out_accuracy, messages, cancelled)
        say("Wrote {}: the accuracy test, {} row(s), one for each station and column tested. Join or relate it to "
            "the station points by Station_ID to map where the estimates miss.".format(path, n0(n_acc)))
        stamp_metadata(path, result, words, acc_fields, credits, messages, True)
        result.accuracy_table = path
    split = kinds = alias = None
    if estimating and getattr(result, "id_column", None):
        split, alias = result.id_column, result.id_alias
        kinds = len(set(str(i) for i in points.idents))
    elif estimating:
        split, alias, kinds = "Feat_OID", "Object ID", len(points)
    else:
        split, alias, kinds = "Station_ID", "Station", len(st)
    result.charts, result.no_charts = chart_specs(result, layout, getattr(result, "column_names", None), split,
                                                  alias, kinds or 0, dbf)
    result.table, result.written, result.fields = table, written, fields
    return result
