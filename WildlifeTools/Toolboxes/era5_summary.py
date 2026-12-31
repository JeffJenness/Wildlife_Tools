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

"""A table of ERA5 climate data for point, polyline and polygon features.

Asked for by Jeff Jenness on 6 December 2026: the counterpart of Summarize PRISM Data for Features
(``prism_summary.py``) for the netCDF files that ERA5 Climate Data writes (``era5_climate.py``). A feature
becomes cells as it does there (the point, polyline and polygon code of prism_summary is used as it is), and the
time steps of a period are combined cell by cell before the cells of a feature are, as there.

Where it differs from the PRISM tool, as Jeff decided on 6 December 2026:

  - It reads only files that ERA5 Climate Data wrote (their global attribute made_with), or a raster layer
    that shows one: one file a run. The ocean waves' file (``<name>_waves.nc``) is a file like any other,
    summarized on its own half-degree cells.
  - What a variable is, and how its time steps are combined, is read from the file: its cell_methods
    ("time: sum" is added up; "time: mean" and "time: point" are averaged, each time step counting for its
    length; "time: maximum" and "time: minimum" give the highest and lowest of the period), its
    standard_name, its units and its long name. The day's highest and lowest air temperature (an
    air_temperature with a maximum or a minimum) is averaged over the days, which is what ERA5 Climate
    Data's own monthly values of it are ("maximum within days, mean over days").
  - Directions are never averaged as degrees. Wind: the direction of the mean eastward and northward wind
    (the vector mean), and steadiness = speed of the mean wind / mean speed, as ERA5 Climate Data makes a day
    from its hours. Waves: the vector mean of the time steps' directions, each weighted by the square of its
    significant wave height, as ERA5 Climate Data makes a day from its hours (Jeff: "yes"; from a file of
    days the days are the observations).
  - The spread of a direction is its circular standard deviation, sqrt(-2 ln R) in degrees (Fisher 1993:
    32-33; Jeff chose it over the angular deviation on 6 December 2026): of the hours (or days) of a
    period, of a feature's cells, and of the years. For the wind, R over the hours is the steadiness itself.
  - A file of hours: an amount and a highest value are those of the hour that ENDS at the time stamp. Its
    days, and every period made of days, run on one clock (by default the local standard time of the file's
    middle longitude, worked out as ERA5 Climate Data works it out).
  - Cells without a value (ERA5-Land over the sea; sea temperature and waves over land) are left out of a
    feature's mean; a feature none of whose cells holds a value has none.
  - Features are taken to WGS 84 (through clip_tools.project_geometry); a polygon's cells are weighted by
    the file's own cell areas, a line's by its length on WGS 84.

Only the Python standard library, numpy and netCDF4 are used here; arcpy is touched only by
``read_features``, ``write_table``, ``stamp_metadata`` and ``run``. All of them ship with ArcGIS Pro.
"""

import calendar
import datetime
import os
import re
import time

import numpy as np

import era5_climate as E
import gbif_occurrences as G
import prism_summary as P

Cancelled = G.Cancelled
n0 = G.n0


class Era5SummaryError(Exception):
    """A failure the user can act on, said in plain words."""


TOOL = "Summarize ERA5 Data for Features"
MADE_WITH = E.MADE_WITH

# ---------------------------------------------------------------------------
#  the choices, as the dialog words them (those PRISM's tool has keep its words)
# ---------------------------------------------------------------------------
S_EACH = P.S_EACH
S_DAY = "Each day"
S_MONTH, S_SEASON, S_YEAR, S_WATER = P.S_MONTH, P.S_SEASON, P.S_YEAR, P.S_WATER
S_YEAR_FROM, S_OWN, S_ALL = P.S_YEAR_FROM, P.S_OWN, P.S_ALL
SUMMARIES = [S_EACH, S_DAY, S_MONTH, S_SEASON, S_YEAR, S_WATER, S_YEAR_FROM, S_OWN, S_ALL]

L_LONG, L_WIDE, LAYOUTS = P.L_LONG, P.L_WIDE, list(P.LAYOUTS)
PT_CELL, PT_BILINEAR, POINT_METHODS = P.PT_CELL, P.PT_BILINEAR, list(P.POINT_METHODS)
ST_MIN, ST_MAX, ST_SD, ST_COUNT = P.ST_MIN, P.ST_MAX, P.ST_SD, P.ST_COUNT
STATISTICS = list(P.STATISTICS)
STAT_KEYS = dict(P.STAT_KEYS)
MONTHS, MON3, SEASONS = P.MONTHS, P.MON3, P.SEASONS
SEASON_WORDS, SEASON_YEAR = P.SEASON_WORDS, P.SEASON_YEAR
YEAR_KEYS, YEAR_WORDS = P.YEAR_KEYS, P.YEAR_WORDS
DBF_FIELDS, GDB_FIELDS = P.DBF_FIELDS, P.GDB_FIELDS
RESULT_BYTES = P.RESULT_BYTES
BLOCK_VALUES = P.BLOCK_VALUES

HOURLY, DAILY, MONTHLY = E.STEP_HOURLY, E.STEP_DAILY, E.STEP_MONTHLY
CALM = E.CALM                         # a mean wind slower than this (m/s) has no direction, as in ERA5 Climate Data

# The water year, as the USGS defines it (Jeff, 6 December 2026: kept as in the PRISM tool; the help says whose
# definition it is, and a year that starts in a month of the user's own serves any other).
WATER_YEAR_WORDS = ("A water year runs from 1 October to 30 September and is named for the calendar year in which "
                    "it ends, as the U.S. Geological Survey defines it.")

# What a variable is, read from the file (Jeff, 6 December 2026: "Variables and units should be read from the
# file itself, not from a fixed list").
R_SUM, R_MEAN, R_MAX, R_MIN = "sum", "mean", "maximum", "minimum"
R_WIND_DIR, R_STEADY, R_WAVE_DIR = "wind direction", "steadiness", "wave direction"
DIRECTIONS = (R_WIND_DIR, R_WAVE_DIR)
WAVE_HEIGHT_OF = {
    "sea_surface_wave_from_direction": "sea_surface_wave_significant_height",
    "sea_surface_wind_wave_from_direction": "sea_surface_wind_wave_significant_height",
    "sea_surface_swell_wave_from_direction": "sea_surface_swell_wave_significant_height",
}

# Column names. A dBASE table allows ten letters. A geodatabase table and comma-separated text keep the file's
# own names; in a dBASE table a statistic's column that would pass ten letters uses a short form of the name,
# and the table format with a row for each feature uses a two-letter code (Jeff, 6 December 2026: "The help and
# metadata should also clearly define all fields, including the units they use").
SHORT = {"steady10": "sty10", "steady100": "sty100", "t2m_max": "tmax", "t2m_min": "tmin"}
CODE2 = {"t2m": "T2", "t2m_max": "TX", "t2m_min": "TN", "d2m": "DP", "skt": "SK", "tp": "TP", "e": "EV",
         "pet": "PE", "pev": "PE", "ro": "RO", "sf": "SF", "smlt": "SM", "swe": "SW", "sde": "SD", "snowc": "SC",
         "rsn": "SN", "asn": "SA", "tsn": "ST", "ssrd": "SR", "tcc": "CC", "sp": "SP", "msl": "MP",
         "ws10": "WS", "wd10": "WD", "u10": "UE", "v10": "VN", "steady10": "WT",
         "ws100": "HS", "wd100": "HD", "u100": "HE", "v100": "HN", "steady100": "HT", "gust10": "GU",
         "swvl1": "M1", "swvl2": "M2", "swvl3": "M3", "swvl4": "M4", "stl1": "L1", "stl2": "L2", "stl3": "L3",
         "stl4": "L4", "sst": "SS", "swh": "WH", "mwd": "MD", "mwp": "MW", "pp1d": "PK", "shww": "WW",
         "mdww": "DW", "mpww": "PW", "shts": "SH", "mdts": "DS", "mpts": "PS"}
# the circular standard deviation of a direction over the time steps of a period, in the wide dBASE table
CSD2 = {"wd10": "WZ", "wd100": "HZ", "mwd": "MZ", "mdww": "DZ", "mdts": "SZ"}

# Units, as a column's alias and as a definition say them
UNIT_SHORT = {"degree_Celsius": "degrees C", "m s-1": "m/s", "degree": "degrees", "1": "0 to 1", "kg m-3": "kg/m3",
              "m3 m-3": "m3/m3", "MJ m-2": "MJ/m2", "J m-2": "J/m2"}
UNIT_WORDS = {"degree_Celsius": "degrees Celsius", "K": "kelvins", "mm": "millimeters", "m": "meters",
              "hPa": "hectopascals", "Pa": "pascals", "MJ m-2": "megajoules per square meter",
              "J m-2": "joules per square meter", "m s-1": "meters per second",
              "degree": "degrees clockwise from north", "1": "a fraction from 0 to 1", "%": "percent",
              "kg m-3": "kilograms per cubic meter", "m3 m-3": "cubic meters of water in a cubic meter of soil",
              "s": "seconds"}

FISHER = ("Fisher, N. I. 1993. Statistical Analysis of Circular Data. Cambridge University Press, Cambridge. "
          "Pages 32-33.")
BIDLOT = ("Bidlot, J.-R. 2020. Ocean wave model output parameters. European Centre for Medium-Range Weather "
          "Forecasts, 27 February 2020. Page 10.")

COPERNICUS_OWN = ("{} looks like a file that came from Copernicus itself. This tool reads the netCDF files that "
                  "the ERA5 Climate Data tool writes: in Copernicus's own files the times are hours of UTC, "
                  "ERA5-Land keeps its amounts as running totals, and the units are kelvins and meters, which "
                  "ERA5 Climate Data sorts out. Get the data with ERA5 Climate Data, and summarize its file.")
NOT_OURS = ("{} was not written by the ERA5 Climate Data tool (it does not say so in its attribute made_with). "
            "This tool reads only the netCDF files that ERA5 Climate Data writes.")


def month_number(text, default=None):
    """1 to 12 for a month's name or number; ``default`` when it is empty."""
    try:
        return P.month_number(text, default)
    except P.PrismError as e:
        raise Era5SummaryError(str(e))


def _as_date(value):
    """A date, or None, from a date, a datetime or text."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    try:
        return E.as_date(value)
    except E.Era5Error as e:
        raise Era5SummaryError(str(e))


def clock_words(offset):
    return E.offset_words(offset)


def _parse_clock(text):
    """Whole hours ahead of UTC from a clock's name: "UTC" is 0, "UTC-8" is -8; None when it cannot be read."""
    m = re.match(r"^\s*UTC\s*(?:([+-])\s*(\d{1,2}))?\s*$", str(text or ""))
    if not m:
        return None
    return 0 if not m.group(1) else int(m.group(2)) * (1 if m.group(1) == "+" else -1)


# ---------------------------------------------------------------------------
#  the variables of a file
# ---------------------------------------------------------------------------
class Var(object):
    """One variable of the file, as the file describes it."""

    def __init__(self, code, nc):
        self.code = code
        self.units = str(getattr(nc, "units", "") or "")
        self.long_name = str(getattr(nc, "long_name", "") or code)
        self.standard_name = str(getattr(nc, "standard_name", "") or "")
        self.methods = str(getattr(nc, "cell_methods", "") or "")
        self.comment = str(getattr(nc, "comment", "") or "")
        self.original_units = str(getattr(nc, "original_units", "") or "")
        h = getattr(nc, "height_above_surface_m", None)
        try:
            self.height = None if h is None else float(h)
        except (TypeError, ValueError):
            self.height = None
        self.made = False            # True: not in the file, worked out by this tool (steadiness from hours)
        self.role = None             # one of R_*, or None when the tool cannot place it
        self.why = None              # why it cannot be placed
        self.ending = False          # in a file of hours: the value of the hour that ENDS at the stamp
        self.partners = {}           # wind: "u", "v", "speed"; waves: "height" (codes of the file)

    @property
    def label(self):
        return "{}{} ({})".format(self.long_name[:1].upper(), self.long_name[1:], self.code)

    @property
    def name(self):
        return self.long_name[:1].upper() + self.long_name[1:]


def _methods_of(text):
    """The words after "time:" in cell_methods: "time: maximum within days time: mean over days" gives
    ["maximum", "mean"]."""
    return re.findall(r"time:\s*([a-z_]+)", str(text or "").lower())


def place_variables(variables, time_step):
    """Gives each Var its role and, for directions and steadiness, the variables they are worked out from."""
    by_sn = {}
    for v in variables:
        by_sn.setdefault((v.standard_name, v.height), v.code)
        by_sn.setdefault((v.standard_name, None), v.code)
    for v in variables:
        words = _methods_of(v.methods)
        last = words[-1] if words else ""
        v.ending = time_step == HOURLY and last in ("sum", "maximum", "minimum")
        if v.standard_name == "wind_from_direction" or v.long_name.lower().startswith("steadiness"):
            role = R_WIND_DIR if v.standard_name == "wind_from_direction" else R_STEADY
            u = by_sn.get(("eastward_wind", v.height))
            w = by_sn.get(("northward_wind", v.height))
            s = by_sn.get(("wind_speed", v.height))
            if u and w and s:
                v.role, v.partners = role, {"u": u, "v": w, "speed": s}
            else:
                v.why = ("it is worked out from the eastward and northward wind and the wind speed at the same "
                         "height, and the file does not hold all three")
            continue
        if v.standard_name in WAVE_HEIGHT_OF:
            h = by_sn.get((WAVE_HEIGHT_OF[v.standard_name], None))
            if h:
                v.role, v.partners = R_WAVE_DIR, {"height": h}
            else:
                v.why = ("a wave direction is weighted by the square of its wave height, and the file does not "
                         "hold that height")
            continue
        if last == "sum":
            v.role = R_SUM
        elif last in ("mean", "point"):
            v.role = R_MEAN
        elif last in ("maximum", "minimum"):
            # the day's highest or lowest air temperature is averaged over the days, as ERA5 Climate Data's own
            # monthly values of it are; a gust is the highest of the period
            v.role = R_MEAN if v.standard_name == "air_temperature" else (R_MAX if last == "maximum" else R_MIN)
        else:
            v.why = "its cell_methods (\"{}\") do not say how its time steps are to be combined".format(v.methods)


class _Attrs(object):
    """Attributes for a variable that is not in the file (see ``made_steadiness``)."""

    def __init__(self, **kw):
        self.__dict__.update(kw)


def made_steadiness(variables, time_step):
    """For a file of hours, which holds no steadiness: a steadiness of the wind at each height where the file has
    the eastward and northward wind and the speed. It is worked out over the hours of each period, as ERA5
    Climate Data works out a day's (Jeff, 6 December 2026, with the rest of the plan: "Hourly files hold no
    steadiness; I'd work it out for any period longer than an hour")."""
    if time_step != HOURLY:
        return []
    have = set((v.standard_name, v.height) for v in variables)
    codes = set(v.code for v in variables)
    out = []
    for v in variables:
        if v.standard_name != "eastward_wind" or v.height is None:
            continue
        h = v.height
        if ("northward_wind", h) not in have or ("wind_speed", h) not in have:
            continue
        if any(x.long_name.lower().startswith("steadiness") and x.height == h for x in variables):
            continue
        code = "steady%g" % h
        if code in codes:
            continue
        m = Var(code, _Attrs(units="1", long_name="steadiness of the wind at %g m above the surface, worked out by "
                             "this tool from the hours" % h, standard_name="", cell_methods="time: mean",
                             comment="", height_above_surface_m=h))
        m.made = True
        out.append(m)
    return out


def _extremes_of_days(v):
    return v.role == R_MEAN and v.standard_name == "air_temperature" and any(
        w in ("maximum", "minimum") for w in _methods_of(v.methods))


# ---------------------------------------------------------------------------
#  the file
# ---------------------------------------------------------------------------
_PRELIM = [
    (re.compile(r"^The time step holds preliminary", re.I), lambda m, total: (total, None)),
    (re.compile(r"^All ([\d,]+) time steps hold preliminary", re.I),
     lambda m, total: (int(m.group(1).replace(",", "")), None)),
    (re.compile(r"^One of the ([\d,]+) time steps \(([^)]+)\) holds preliminary", re.I),
     lambda m, total: (1, m.group(2))),
    (re.compile(r"^([\d,]+) of the ([\d,]+) time steps \(the first of them ([^)]+)\) hold preliminary", re.I),
     lambda m, total: (int(m.group(1).replace(",", "")), m.group(3))),
]


def _step_label(when, time_step):
    """A time step's name as ERA5 Climate Data writes it (era5_climate.plan_steps)."""
    if time_step == HOURLY:
        return when.strftime("%Y-%m-%d %H:00")
    if time_step == MONTHLY:
        return when.strftime("%Y-%m")
    return when.strftime("%Y-%m-%d")


def preliminary_steps(text, stamps, time_step):
    """The numbers of the time steps that hold values Copernicus marks as preliminary, from the sentence ERA5
    Climate Data writes in the file's attribute preliminary_values (``era5_climate.preliminary_words``). Such
    values are always the newest, so they are the file's last time steps. None when the file says nothing."""
    text = str(text or "").strip()
    if not text:
        return None
    total = len(stamps)
    for pattern, read in _PRELIM:
        m = pattern.match(text)
        if not m:
            continue
        n, first = read(m, total)
        n = max(0, min(n, total))
        if first:
            labels = [_step_label(s, time_step) for s in stamps]
            if first in labels:
                start = labels.index(first)
                if total - start != n:
                    n = total - start            # the step the sentence names wins over its count
        return set(range(total - n, total))
    return None


class Era5File(object):
    """A netCDF file that ERA5 Climate Data wrote. What it holds stays known after ``close``; only the
    values need the file open."""

    kind = "netcdf"

    def __init__(self, path):
        import netCDF4

        self.path = str(path or "").strip().strip("'\"")
        if not self.path:
            raise Era5SummaryError("Give the netCDF file that ERA5 Climate Data wrote.")
        if not os.path.isfile(self.path):
            raise Era5SummaryError("There is no file at {}.".format(self.path))
        try:
            self.ds = netCDF4.Dataset(self.path)
        except Exception as e:                                   # noqa: BLE001
            raise Era5SummaryError("{} could not be read as a netCDF file: {}".format(self.path, e))
        ds = self.ds
        try:
            made = str(getattr(ds, "made_with", "") or "")
            if made != MADE_WITH:
                raw = "valid_time" in ds.variables or any(hasattr(v, "GRIB_paramId") for v in ds.variables.values())
                raise Era5SummaryError((COPERNICUS_OWN if raw else NOT_OURS).format(self.path))
            for name in ("time", "lat", "lon"):
                if name not in ds.variables:
                    raise Era5SummaryError("{} has no variable named {}: it is not laid out as ERA5 Climate Data "
                                           "lays out its files.".format(self.path, name))
            lat = np.asarray(ds.variables["lat"][:], dtype="float64")
            lon = np.asarray(ds.variables["lon"][:], dtype="float64")
            if len(lat) < 1 or len(lon) < 1:
                raise Era5SummaryError("{} holds no cells.".format(self.path))
            if "lon_bnds" in ds.variables:
                b = np.asarray(ds.variables["lon_bnds"][0, :], dtype="float64")
                cell = abs(float(b[1] - b[0]))
            elif len(lon) > 1:
                cell = abs(float(lon[1] - lon[0]))
            else:
                raise Era5SummaryError("{} does not say how large its cells are.".format(self.path))
            if len(lat) > 1 and lat[1] > lat[0]:
                raise Era5SummaryError("{} lists its rows from south to north, which ERA5 Climate Data never "
                                       "does.".format(self.path))
            self.lattice = P.Lattice(lon[0] - cell / 2.0, lat[0] + cell / 2.0, cell, len(lat), len(lon))
            self.time_step = str(getattr(ds, "time_step", "") or "")
            if self.time_step not in E.TIME_STEPS:
                raise Era5SummaryError("{} does not say whether its time steps are hours, days or months."
                                       .format(self.path))
            self.dataset = str(getattr(ds, "dataset", "") or "")
            self.clock_text = str(getattr(ds, "days_clock", "") or "")
            self.file_offset = _parse_clock(self.clock_text)
            self.units_choice = str(getattr(ds, "units_of_values", "") or "")
            self.title = str(getattr(ds, "title", "") or "")
            self.source_text = str(getattr(ds, "source", "") or "")
            self.license = str(getattr(ds, "license", "") or "")
            self.citation = str(getattr(ds, "comment", "") or "")
            self.references = str(getattr(ds, "references", "") or "")
            self.history = str(getattr(ds, "history", "") or "")
            t = ds.variables["time"]
            raw = np.asarray(t[:], dtype="float64")
            got = netCDF4.num2date(raw, t.units, getattr(t, "calendar", "standard"),
                                   only_use_cftime_datetimes=False, only_use_python_datetimes=True)
            stamps = []
            for d in np.atleast_1d(got):
                d = datetime.datetime(d.year, d.month, d.day, d.hour, d.minute, d.second)
                if d.minute >= 30:
                    d += datetime.timedelta(hours=1)
                stamps.append(d.replace(minute=0, second=0))
            self.stamps = stamps
            if self.time_step != HOURLY:
                self.stamps = [datetime.datetime(s.year, s.month, s.day) for s in stamps]
            if "cell_area" in ds.variables:
                self.cell_area = np.ma.filled(np.ma.asarray(ds.variables["cell_area"][:]).astype("float64"), np.nan)
            else:
                self.cell_area = None
            found = [Var(name, v) for name, v in ds.variables.items()
                     if tuple(v.dimensions) == ("time", "lat", "lon")]
            found += made_steadiness(found, self.time_step)
            place_variables(found, self.time_step)
            self.vars = {v.code: v for v in found}
            self.order = [v.code for v in found]
            self.codes = [v.code for v in found if v.role]
            self.refused = [(v.code, v.why) for v in found if not v.role]
            if not self.codes:
                raise Era5SummaryError("{} holds no variable this tool can summarize.".format(self.path))
            self.prelim = preliminary_steps(getattr(ds, "preliminary_values", ""), self.stamps, self.time_step)
        except Exception:
            self.close()
            raise

    # -- time -------------------------------------------------------------------------------------------------
    def default_offset(self):
        """The days' clock of a file of hours when none is given: the local standard time of the file's
        middle longitude, worked out as ERA5 Climate Data works it out (era5_climate.offset_for)."""
        lt = self.lattice
        return E.offset_for((lt.west, lt.south, lt.east, lt.north))

    def clock_for(self, day_offset=None):
        """(whole hours ahead of UTC of the days, True when the tool chose it). A file of days keeps the clock
        its days were made on; a file of months is months of UTC."""
        if self.time_step == DAILY:
            return (self.file_offset or 0), False
        if self.time_step == MONTHLY:
            return 0, False
        if day_offset is None or (isinstance(day_offset, str) and not day_offset.strip()):
            return self.default_offset(), True
        try:
            off = int(day_offset)
        except (TypeError, ValueError):
            raise Era5SummaryError("\"{}\" is not a whole number of hours.".format(day_offset))
        if not -12 <= off <= 14:
            raise Era5SummaryError("Give a whole number of hours from -12 to 14 (0 is UTC), or leave the clock "
                                   "empty for the local standard time of the file's middle longitude.")
        return off, False

    def times(self, ending=False, offset=0, summary=None):
        """The time each time step stands for, on the days' clock: what a period is chosen by. In a file of
        hours, an amount or a highest value stands for the hour that ENDS at its stamp, so it is placed an hour
        earlier; each hour of the file on its own (no summary) keeps its stamp, in UTC."""
        if self.time_step != HOURLY or summary == S_EACH:
            return list(self.stamps)
        shift = datetime.timedelta(hours=int(offset) - (1 if ending else 0))
        return [s + shift for s in self.stamps]

    def days_span(self, summary=None, day_offset=None):
        """(first day, last day) of the file's time steps as a run places them: on the days' clock for a file
        of hours whose periods are longer than an hour, else the dates of the stamps. It is what the dates of a
        run are compared with, so the dialog fills its two boxes with it. (Until 2026-12-25 the dialog gave the
        days of UTC, and a run with the dates as filled lost the file's first hours west of Greenwich, or its
        last ones east of it: independent review.) None for a file without time steps."""
        if not self.stamps:
            return None
        try:
            offset = self.clock_for(day_offset)[0]
        except Era5SummaryError:
            offset = self.clock_for(None)[0]
        times = self.times(False, offset, summary)
        return times[0].date(), times[-1].date()

    def step_weight(self, index):
        """What a time step counts for in a mean: days for a month, 1 for a day or an hour."""
        if self.time_step == MONTHLY:
            s = self.stamps[index]
            return float(calendar.monthrange(s.year, s.month)[1])
        return 1.0

    # -- values -----------------------------------------------------------------------------------------------
    def cell_series(self, code, indices, sets):
        """(index, values at the different cells of ``sets``) for each time step asked for, in order: float64,
        NaN where a cell holds no value."""
        var = self.ds.variables[code]
        win = sets.window()
        if win is None:
            for i in indices:
                yield i, np.zeros(0)
            return
        r0, r1, c0, c1 = win
        rr, cc = sets.urow - r0, sets.ucol - c0
        per = max(1, (r1 - r0) * (c1 - c0))
        most = max(1, BLOCK_VALUES // per)
        indices = list(indices)
        at = 0
        while at < len(indices):
            end = at + 1
            while end < len(indices) and indices[end] == indices[end - 1] + 1 and end - at < most:
                end += 1
            block = var[indices[at]:indices[end - 1] + 1, r0:r1, c0:c1]
            block = np.ma.filled(np.ma.masked_invalid(np.ma.asarray(block)).astype("float64"), np.nan)
            block[block == E.FILL] = np.nan
            for k in range(end - at):
                yield indices[at + k], block[k][rr, cc]
            at = end

    def words(self):
        what = {HOURLY: "hours", DAILY: "days", MONTHLY: "months"}[self.time_step]
        clock = ""
        if self.time_step == DAILY:
            clock = ", days of the clock {}".format(clock_words(self.file_offset or 0))
        return "{} ({} {} of {}, cells of {:g} degree{})".format(
            self.path, n0(len(self.stamps)), what, self.dataset or "ERA5", self.lattice.cell, clock)

    def companion(self):
        """The ocean waves' file beside a main file, or the main file beside a waves file, when it is there."""
        stem, ext = os.path.splitext(self.path)
        if stem.endswith(E.WAVES_SUFFIX):
            other = stem[:-len(E.WAVES_SUFFIX)] + (ext or ".nc")
        else:
            other = stem + E.WAVES_SUFFIX + (ext or ".nc")
        return other if os.path.isfile(other) else None

    def close(self):
        ds, self.ds = getattr(self, "ds", None), None
        if ds is not None:
            try:
                ds.close()
            except Exception:                                    # noqa: BLE001
                pass

    # -- the variables asked for ------------------------------------------------------------------------------
    def labels(self):
        return [self.vars[c].label for c in self.codes]

    def codes_from(self, variables):
        """The file's codes of the variables asked for (their labels, as the dialog lists them, or the codes
        themselves), in the file's order; every variable the tool can summarize when none is asked for."""
        if not variables:
            return list(self.codes)
        if isinstance(variables, str):
            variables = [v for v in variables.split(";")]
        asked = []
        for item in variables:
            text = str(item or "").strip().strip("'\"")
            if not text:
                continue
            m = re.search(r"\(([A-Za-z0-9_]+)\)\s*$", text)
            code = m.group(1) if m else text
            if code not in self.vars:
                raise Era5SummaryError("The file does not hold {}. It holds: {}.".format(
                    text, "; ".join(self.labels())))
            if not self.vars[code].role:
                raise Era5SummaryError("{} cannot be summarized: {}.".format(code, self.vars[code].why))
            asked.append(code)
        return [c for c in self.codes if c in asked]


_OUTLINES = {}                       # a file's outline, by its path, size and time of writing


def outline(path):
    """What a file holds, for the dialog: an Era5File that is already closed. Kept while the file is
    unchanged."""
    path = str(path or "").strip().strip("'\"")
    try:
        st = os.stat(path)
        key = (os.path.normcase(os.path.abspath(path)), st.st_size, st.st_mtime)
    except OSError:
        key = None
    if key is not None and key in _OUTLINES:
        return _OUTLINES[key]
    src = Era5File(path)
    src.close()
    if key is not None:
        if len(_OUTLINES) > 20:
            _OUTLINES.clear()
        _OUTLINES[key] = src
    return src


def catalog_labels():
    """Every variable ERA5 Climate Data can write, labeled as the dialog labels a file's: for a dialog whose file
    is still to come (a model). A variable is matched by the code in brackets, so a label made here finds its
    variable in the file whatever the file's own long name."""
    out, seen = [], set()
    for e in E.ELEMENTS:
        for v in e._vars:
            if v.code in seen:
                continue
            seen.add(v.code)
            out.append("{}{} ({})".format(v.long_name[:1].upper(), v.long_name[1:], v.code))
    return out


def code_of(label):
    m = re.search(r"\(([A-Za-z0-9_]+)\)\s*$", str(label or ""))
    return m.group(1) if m else str(label or "").strip()


# ---------------------------------------------------------------------------
#  a layer of the map, or a file
# ---------------------------------------------------------------------------
def data_path(item, lookup=None):
    """(the file to read, a sentence when a layer stood for it). ``item`` is a path, a raster layer, or a
    layer's name (``lookup`` turns a name into its layer). A raster layer that shows a netCDF file is replaced
    by the file: every variable and date in it is read, whatever the layer shows."""
    if item is None:
        return None, None
    if isinstance(item, (list, tuple)):
        items = [i for i in item if i is not None and str(i).strip()]
        if not items:
            return None, None
        if len(items) > 1:
            raise Era5SummaryError("Give one netCDF file of ERA5 Climate Data. (To summarize several, run the tool "
                                   "once for each.)")
        item = items[0]
    layer = item if P.is_layer(item) else None
    if layer is None:
        path = str(item).strip().strip("'\"")
        if not path:
            return None, None
        if lookup is not None and not os.path.exists(path):
            layer = lookup(path)
        if layer is None:
            return path, None
    name = str(getattr(layer, "name", "") or layer)
    path = P.layer_netcdf(layer)
    if path is None:
        raise Era5SummaryError("The layer {} does not show a netCDF file. Give the netCDF file that ERA5 Climate "
                               "Data wrote, or a layer that shows it.".format(name))
    return path, ("The layer {} shows {}. That file is what is read: every variable and date in it, whatever the "
                  "layer shows.".format(name, path))


# ---------------------------------------------------------------------------
#  a feature's cells (prism_summary's, with WGS 84 and the file's own cell areas)
# ---------------------------------------------------------------------------
_F = 1.0 / E.WGS84_INV_F
_E2 = _F * (2.0 - _F)


def _meters(dlon, dlat, lat):
    """The length on the WGS 84 ellipsoid of short pieces of line (as prism_summary._meters on GRS 80)."""
    phi = np.radians(lat)
    w2 = 1.0 - _E2 * np.sin(phi) ** 2
    n = E.WGS84_A / np.sqrt(w2)
    m = E.WGS84_A * (1.0 - _E2) / (w2 * np.sqrt(w2))
    return np.hypot(np.radians(dlon) * n * np.cos(phi), np.radians(dlat) * m)


def line_cells(parts, lattice, close=False):
    """The cells that lines cross, with the length of line inside each in meters on WGS 84
    (prism_summary.line_cells, whose lengths are on GRS 80)."""
    x1, y1, x2, y2 = P._edges(parts, close)
    moving = (x1 != x2) | (y1 != y2)
    x1, y1, x2, y2 = x1[moving], y1[moving], x2[moving], y2[moving]
    if len(x1) == 0:
        return P._merge([], [], [])
    u1, u2 = (x1 - lattice.west) / lattice.cell, (x2 - lattice.west) / lattice.cell
    v1, v2 = (lattice.north - y1) / lattice.cell, (lattice.north - y2) / lattice.cell
    seg = [np.arange(len(x1)), np.arange(len(x1))]
    ts = [np.zeros(len(x1)), np.ones(len(x1))]
    for a, b in ((u1, u2), (v1, v2)):
        lo, hi = np.minimum(a, b), np.maximum(a, b)
        k0 = np.floor(lo) + 1
        k1 = np.ceil(hi) - 1
        ks, owner = P._runs(k0, k1 - k0 + 1)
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
    return P._merge(rows, cols, length)


def cell_area_of(source, rows, cols):
    """The true areas (km2) of these cells: the file's own cell_area, or the WGS 84 area of their rows."""
    rows = np.asarray(rows, dtype="int64")
    cols = np.asarray(cols, dtype="int64")
    lt = source.lattice
    area = getattr(source, "cell_area", None)
    if area is not None and area.shape == (lt.rows, lt.cols):
        r = np.clip(rows, 0, lt.rows - 1)
        c = np.clip(cols, 0, lt.cols - 1)
        got = area[r, c]
        if np.all(np.isfinite(got)):
            return got
    top = lt.north - rows.astype("float64") * lt.cell
    return np.array([E.cell_areas_km2([t, t - lt.cell], lt.cell)[0] for t in top], dtype="float64")


def feature_cells(feature, source, bilinear=False):
    """(rows, columns, weights, how) for one feature, as prism_summary.feature_cells: a point's cell (or the
    four around it), a line's cells by the length of line in each, a polygon's cells whose centers lie inside
    it by their true areas, or the cells its boundary crosses when it holds no center."""
    lattice = source.lattice
    how = "inside"
    if feature.kind == "point":
        xs = np.concatenate([np.atleast_1d(np.asarray(p[0], dtype="float64")) for p in feature.parts]) \
            if feature.parts else np.zeros(0)
        ys = np.concatenate([np.atleast_1d(np.asarray(p[1], dtype="float64")) for p in feature.parts]) \
            if feature.parts else np.zeros(0)
        rows, cols, w = P.point_cells(xs, ys, lattice, bilinear)
    elif feature.kind == "line":
        rows, cols, w = line_cells(feature.parts, lattice)
        if len(rows) == 0 and feature.parts:
            rows, cols, w = P.point_cells(feature.parts[0][0][:1], feature.parts[0][1][:1], lattice)
    else:
        rows, cols = P.polygon_cells(feature.parts, lattice)
        if len(rows) == 0 and not P.holds_center(feature.parts, lattice):
            how = "touched"
            rows, cols, _lengths = line_cells(feature.parts, lattice, close=True)
            if len(rows) == 0 and feature.parts:
                rows, cols, _w = P.point_cells(feature.parts[0][0][:1], feature.parts[0][1][:1], lattice)
        ok = lattice.inside(np.asarray(rows, dtype="int64"), np.asarray(cols, dtype="int64"))
        rows, cols = np.asarray(rows, dtype="int64")[ok], np.asarray(cols, dtype="int64")[ok]
        rows, cols, w = P._merge(rows, cols, cell_area_of(source, rows, cols) if len(rows) else [])
    ok = lattice.inside(rows, cols)
    return rows[ok], cols[ok], w[ok], how


def reaches_beyond(feature, lattice):
    """True when some of the feature lies beyond the outer edges of the file's cells: one of its points is west,
    east, north or south of them. (A feature is summarized from the cells it has INSIDE the file, so the numbers of
    such a feature are those of a part of it; until 2026-12-25 nothing said so: independent review.)"""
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


class CellSets(P.CellSets):
    """prism_summary.CellSets, with the cells of this module's ``feature_cells``."""

    def __init__(self, features, source, bilinear=False):
        rows, cols, weights, counts, touched, beyond = [], [], [], [], [], []
        for f in features:
            r, c, w, how = feature_cells(f, source, bilinear)
            rows.append(r)
            cols.append(c)
            weights.append(w)
            counts.append(len(r))
            touched.append(how == "touched" and len(r) > 0)
            beyond.append(len(r) > 0 and reaches_beyond(f, source.lattice))
        self.n = len(features)
        self.counts = np.array(counts, dtype="int64")
        self.ptr = np.concatenate([[0], np.cumsum(self.counts)]).astype("int64")
        self.touched = np.array(touched, dtype=bool)
        self.beyond = np.array(beyond, dtype=bool)     # has cells, and reaches beyond the file's cells
        rows = np.concatenate(rows) if rows else np.zeros(0, dtype="int64")
        cols = np.concatenate(cols) if cols else np.zeros(0, dtype="int64")
        self.weight = np.concatenate(weights) if weights else np.zeros(0)
        self.owner = np.repeat(np.arange(self.n), self.counts)
        if len(rows):
            self.r0, self.c0 = int(rows.min()), int(cols.min())
            span = int(cols.max()) - self.c0 + 1
            key = (rows - self.r0) * span + (cols - self.c0)
            ukey, self.cell = np.unique(key, return_inverse=True)
            self.cell = self.cell.ravel()
            self.urow = ukey // span + self.r0
            self.ucol = ukey % span + self.c0
        else:
            self.cell = np.zeros(0, dtype="int64")
            self.urow = np.zeros(0, dtype="int64")
            self.ucol = np.zeros(0, dtype="int64")


# ---------------------------------------------------------------------------
#  directions
# ---------------------------------------------------------------------------
def circular_sd(r):
    """The circular standard deviation, sqrt(-2 ln R) in degrees (Fisher 1993: 32-33), of a mean resultant
    length R; NaN where R is not above 0. Large when the directions are spread around the compass."""
    r = np.asarray(r, dtype="float64")
    with np.errstate(invalid="ignore", divide="ignore"):
        out = np.degrees(np.sqrt(-2.0 * np.log(np.minimum(r, 1.0))))
    out = np.where(np.isfinite(r) & (r > 0), out, np.nan)
    return np.where(out < 0, 0.0, out)


def _direction(east, north):
    with np.errstate(invalid="ignore"):
        d = np.degrees(np.arctan2(east, north)) % 360.0
    return np.where(d >= 360.0, 0.0, d)


def cells_spread(sets, cell_dirs):
    """The circular standard deviation of the cells' own directions (degrees; NaN = none), each cell counting
    by its weight: how far the directions of a feature's cells differ."""
    v = cell_dirs[sets.cell] if len(sets.cell) else np.zeros(0)
    ok = np.isfinite(v)
    w = np.where(ok, sets.weight, 0.0)
    rad = np.radians(np.where(ok, v, 0.0))
    sw = np.bincount(sets.owner, weights=w, minlength=sets.n)
    se = np.bincount(sets.owner, weights=w * np.sin(rad), minlength=sets.n)
    sn = np.bincount(sets.owner, weights=w * np.cos(rad), minlength=sets.n)
    with np.errstate(invalid="ignore", divide="ignore"):
        r = np.hypot(se, sn) / sw
    r[sw <= 0] = np.nan
    return circular_sd(r)


def wind_numbers(sets, ub, vb, sb, want_sd=False, want_count=False):
    """A feature's wind from each cell's mean eastward wind, northward wind and speed: its direction (where the
    feature's mean wind comes from), its steadiness (speed of the mean wind / mean speed, as ERA5 Climate Data
    works it out), the circular standard deviation that the steadiness stands for, and, as asked, the circular
    standard deviation of its cells' directions and the number of its cells with a value."""
    out = {}
    if len(sets.cell) == 0:
        for k in ("mean", "steady", "csd") + (("sd",) if want_sd else ()) + (("count",) if want_count else ()):
            out[k] = np.full(sets.n, np.nan)
        return out
    u, v, s = ub[sets.cell], vb[sets.cell], sb[sets.cell]
    ok = np.isfinite(u) & np.isfinite(v) & np.isfinite(s)
    w = np.where(ok, sets.weight, 0.0)
    sw = np.bincount(sets.owner, weights=w, minlength=sets.n)
    with np.errstate(invalid="ignore", divide="ignore"):
        U = np.bincount(sets.owner, weights=w * np.where(ok, u, 0.0), minlength=sets.n) / sw
        V = np.bincount(sets.owner, weights=w * np.where(ok, v, 0.0), minlength=sets.n) / sw
        S = np.bincount(sets.owner, weights=w * np.where(ok, s, 0.0), minlength=sets.n) / sw
    none = sw <= 0
    vec = np.hypot(U, V)
    d = _direction(-U, -V)
    d = np.where(none | ~(vec >= CALM), np.nan, d)
    with np.errstate(invalid="ignore", divide="ignore"):
        steady = np.where(S > CALM, np.minimum(1.0, vec / S), np.nan)
    steady[none] = np.nan
    out["mean"], out["steady"], out["csd"] = d, steady, circular_sd(steady)
    if want_sd:
        with np.errstate(invalid="ignore"):
            cd = np.where(np.hypot(ub, vb) >= CALM, _direction(-ub, -vb), np.nan)
        out["sd"] = cells_spread(sets, cd)
        out["sd"][none] = np.nan
    if want_count:
        out["count"] = np.bincount(sets.owner, weights=ok.astype("float64"), minlength=sets.n)
    return out


def wave_numbers(sets, se, sn, sh, want_sd=False, want_count=False):
    """A feature's wave direction from each cell's sums over the period of h^2 sin(direction), h^2
    cos(direction) and h^2 (h, the significant height of the same waves): the direction of their sum over the
    cells, each cell counting by its weight too, and the circular standard deviation of the weighted
    directions; as asked, that of the cells' own directions and the number of cells with a value."""
    out = {}
    if len(sets.cell) == 0:
        for k in ("mean", "csd") + (("sd",) if want_sd else ()) + (("count",) if want_count else ()):
            out[k] = np.full(sets.n, np.nan)
        return out
    a, b, c = se[sets.cell], sn[sets.cell], sh[sets.cell]
    ok = np.isfinite(a) & np.isfinite(b) & np.isfinite(c)
    w = np.where(ok, sets.weight, 0.0)
    sw = np.bincount(sets.owner, weights=w, minlength=sets.n)
    A = np.bincount(sets.owner, weights=w * np.where(ok, a, 0.0), minlength=sets.n)
    B = np.bincount(sets.owner, weights=w * np.where(ok, b, 0.0), minlength=sets.n)
    C = np.bincount(sets.owner, weights=w * np.where(ok, c, 0.0), minlength=sets.n)
    vec = np.hypot(A, B)
    # no waves, or waves from all sides alike: no direction (ERA5 Climate Data's own test)
    real = (sw > 0) & (C > 0) & (vec > 1e-9 * np.maximum(C, 1e-30))
    out["mean"] = np.where(real, _direction(A, B), np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        out["csd"] = np.where(real, circular_sd(vec / C), np.nan)
    if want_sd:
        with np.errstate(invalid="ignore"):
            own = np.where(np.hypot(se, sn) > 1e-9 * np.maximum(sh, 1e-30), _direction(se, sn), np.nan)
        out["sd"] = cells_spread(sets, own)
        out["sd"][sw <= 0] = np.nan
    if want_count:
        out["count"] = np.bincount(sets.owner, weights=ok.astype("float64"), minlength=sets.n)
    return out


# ---------------------------------------------------------------------------
#  periods
# ---------------------------------------------------------------------------
def _month_start(t):
    return datetime.datetime(t.year, t.month, 1)


def _add_months(t, months):
    k = t.year * 12 + t.month - 1 + months
    return datetime.datetime(k // 12, k % 12 + 1, 1)


def step_length(time_step):
    if time_step == HOURLY:
        return datetime.timedelta(hours=1)
    return datetime.timedelta(days=1)


def step_end(t, time_step):
    """The start of the time step after the one that begins at ``t``."""
    if time_step == MONTHLY:
        return _add_months(t, 1)
    return t + step_length(time_step)


def count_steps(start, end, time_step):
    """How many of the file's time steps lie from ``start`` to ``end`` (the start of the step after the last)."""
    if time_step == HOURLY:
        return int(round((end - start).total_seconds() / 3600.0))
    if time_step == DAILY:
        return (end - start).days
    return (end.year - start.year) * 12 + end.month - start.month


def steps_absent(rows, time_step):
    """How many time steps between the first and the last row are not among the rows, for a table with a row
    for each time step: 0 for a file as ERA5 Climate Data writes it. A file that other software has changed
    can lack time steps in the middle; the longer periods say so (they lack time steps), and the table of
    single time steps said nothing: the time step simply had no row (tracker entry 77)."""
    starts = sorted(set(r.start for r in rows if getattr(r, "start", None) is not None))
    if len(starts) < 2:
        return 0
    return max(0, count_steps(starts[0], step_end(starts[-1], time_step), time_step) - len(starts))


def summary_allowed(summary, time_step):
    """None when ``summary`` can be made from time steps of this kind, else why not."""
    if summary not in SUMMARIES:
        return "\"{}\" is not one of the ways to summarize. They are: {}.".format(summary, "; ".join(SUMMARIES))
    if summary == S_DAY and time_step == MONTHLY:
        return ("The file holds months, so it cannot be summarized by day. Choose each time step, or a month, a "
                "season or a year.")
    return None


def _day_period(day, y, m, expected):
    start = datetime.datetime(day.year, day.month, day.day)
    return P.Period((y, m, day.day), day.isoformat(), start, start + datetime.timedelta(days=1), y, expected,
                    (m, day.day), "{} {}".format(MONTHS[m - 1], day.day), m * 100 + day.day,
                    "{:04d}_{:02d}_{:02d}".format(y, m, day.day), "{:04d}{:02d}{:02d}".format(y, m, day.day),
                    "{}_{:02d}".format(MON3[m - 1], day.day), "_d{:02d}{:02d}".format(m, day.day))


def _period_for(t, time_step, summary, m0, m1):
    """The period that the time step standing for ``t`` belongs to, or None (a month outside a season of the
    user's own). ``Period.expected`` counts the file's own time steps."""
    y, m = t.year, t.month
    count = lambda a, b: count_steps(a, b, time_step)                  # noqa: E731
    if summary == S_EACH and time_step == HOURLY:
        hr = t.hour
        return P.Period((y, m, t.day, hr), "{} {:02d}:00 UTC".format(t.date().isoformat(), hr), t,
                        t + datetime.timedelta(hours=1), y, 1, (m, t.day, hr),
                        "{} {}, {:02d}:00 UTC".format(MONTHS[m - 1], t.day, hr), (m * 100 + t.day) * 100 + hr,
                        "{:04d}_{:02d}_{:02d}_{:02d}".format(y, m, t.day, hr),
                        "{:04d}{:02d}{:02d}{:02d}".format(y, m, t.day, hr),
                        "{}_{:02d}_{:02d}".format(MON3[m - 1], t.day, hr), "_h{:02d}{:02d}{:02d}".format(m, t.day, hr))
    if (summary == S_EACH and time_step == DAILY) or summary == S_DAY:
        return _day_period(t.date(), y, m, 1 if time_step == DAILY else 24)
    if summary == S_YEAR or (summary == S_YEAR_FROM and m0 == 1):
        start, end = datetime.datetime(y, 1, 1), datetime.datetime(y + 1, 1, 1)
        return P.Period((y, 0), "{:04d}".format(y), start, end, y, count(start, end), (0,), "Calendar year", 1,
                        "{:04d}".format(y), "_{:04d}".format(y), "mean", "_mean")
    if summary in (S_EACH, S_MONTH):
        start = _month_start(t)
        end = _add_months(start, 1)
        return P.Period((y, m), "{:04d}-{:02d}".format(y, m), start, end, y, count(start, end), (m,),
                        MONTHS[m - 1], m, "{:04d}_{:02d}".format(y, m), "_{:04d}{:02d}".format(y, m),
                        MON3[m - 1], "_" + MON3[m - 1])
    if summary == S_SEASON:
        for i, (name, months) in enumerate(SEASONS):
            if m in months:
                year = y + 1 if m == 12 else y                # DJF is named for the year of its January
                start = datetime.datetime(year - 1, 12, 1) if i == 0 else datetime.datetime(year, months[0], 1)
                end = _add_months(start, 3)
                return P.Period((year, i), "{:04d} {}".format(year, name), start, end, year, count(start, end),
                                (i,), "{} ({} to {})".format(name, MONTHS[months[0] - 1], MONTHS[months[2] - 1]),
                                i + 1, "{:04d}_{}".format(year, name), "_{:04d}{}".format(year, name), name,
                                "_" + name)
    if summary in (S_WATER, S_YEAR_FROM):
        first = 10 if summary == S_WATER else m0
        year = y + 1 if m >= first else y                     # named for the year it ends in
        start, end = datetime.datetime(year - 1, first, 1), datetime.datetime(year, first, 1)
        last = MON3[(first + 10) % 12]
        if summary == S_WATER:
            label, group_label, token, short = ("Water year {:04d}".format(year), "Water year (October to September)",
                                                "WY{:04d}".format(year), "_WY{:04d}".format(year))
        else:
            label = "{} {:04d} to {} {:04d}".format(MON3[first - 1], year - 1, last, year)
            group_label = "Year from {} to {}".format(MONTHS[first - 1], MONTHS[(first + 10) % 12])
            token, short = "Y{:04d}".format(year), "_Y{:04d}".format(year)
        return P.Period((year, 0), label, start, end, year, count(start, end), (0,), group_label, 1, token, short,
                        "mean", "_mean")
    if summary == S_OWN:
        n = (m1 - m0) % 12 + 1
        if (m - m0) % 12 >= n:
            return None
        year = y + 1 if (m0 > m1 and m >= m0) else y          # named for the year it ends in
        start = datetime.datetime(year - 1 if m0 > m1 else year, m0, 1)
        end = _add_months(start, n)
        if m0 == m1:
            label, group_label = "{} {:04d}".format(MON3[m0 - 1], year), MONTHS[m0 - 1]
        elif m0 < m1:
            label = "{} to {} {:04d}".format(MON3[m0 - 1], MON3[m1 - 1], year)
            group_label = "{} to {}".format(MONTHS[m0 - 1], MONTHS[m1 - 1])
        else:
            label = "{} {:04d} to {} {:04d}".format(MON3[m0 - 1], year - 1, MON3[m1 - 1], year)
            group_label = "{} to {}".format(MONTHS[m0 - 1], MONTHS[m1 - 1])
        return P.Period((year, 0), label, start, end, year, count(start, end), (0,), group_label, 1,
                        "S{:04d}".format(year), "_S{:04d}".format(year), "mean", "_mean")
    raise Era5SummaryError("\"{}\" is not one of the ways to summarize.".format(summary))


def _time_words(t, time_step):
    if time_step == HOURLY:
        return t.strftime("%Y-%m-%d %H:00")
    if time_step == MONTHLY:
        return t.strftime("%Y-%m")
    return t.date().isoformat()


def plan_periods(times, time_step, summary, first_month=None, last_month=None, date_from=None, date_to=None,
                 span=None, clock=None):
    """The periods that time steps standing for ``times`` make up, oldest first. A time step is used when the
    day it stands for lies from ``date_from`` to ``date_to``. Each period lists the time steps found for it
    (their numbers in the file); ``Period.expected`` says how many it has when none is missing. ``clock`` is
    the name of the days' clock (UTC-7), for the label of the whole span of a file of hours."""
    why = summary_allowed(summary, time_step)
    if why:
        raise Era5SummaryError(why)
    m0 = month_number(first_month)
    m1 = month_number(last_month)
    if summary == S_YEAR_FROM and m0 is None:
        raise Era5SummaryError("Choose the month the year starts in.")
    if summary == S_OWN and (m0 is None or m1 is None):
        raise Era5SummaryError("Choose the first month and the last month of the season.")
    d0, d1 = _as_date(date_from), _as_date(date_to)
    if d0 is not None and d1 is not None and d0 > d1:
        raise Era5SummaryError("The first day is later than the last day.")
    chosen = [(i, t) for i, t in enumerate(times)
              if (d0 is None or t.date() >= d0) and (d1 is None or t.date() <= d1)]
    if summary == S_ALL:
        if not chosen:
            return []
        first, last = span or (chosen[0][1], chosen[-1][1])
        end = step_end(last, time_step)
        label = "{} to {}".format(_time_words(first, time_step), _time_words(last, time_step))
        if clock and time_step == HOURLY:
            label += " " + clock                 # the hours of the label are hours of the days' clock
        # How many time steps the span has when none is missing is counted between the first and the last time
        # step that THESE times have in the dates. An amount of a file of hours stands an hour before its
        # stamp, so a limit of dates may cut one hour more or less of it than of the values of the moment;
        # counted from the span of those, an amount "lacked 1 of its time steps" in a file without a gap, or a
        # row had more time steps than it expected (independent review, 2026-12-25).
        own_end = step_end(chosen[-1][1], time_step)
        p = P.Period((0, 0), label, first, end, last.year, count_steps(chosen[0][1], own_end, time_step), (0,),
                     label, 1, "all", "_all", "all", "_all")
        p.steps = [i for i, _t in chosen]
        return [p]
    found = {}
    for i, t in chosen:
        p = _period_for(t, time_step, summary, m0, m1)
        if p is None:
            continue
        found.setdefault(p.key, p).steps.append(i)
    return [found[k] for k in sorted(found)]


# ---------------------------------------------------------------------------
#  the units of work: a variable, or a direction with the variables it is worked out from
# ---------------------------------------------------------------------------
class Unit(object):
    """What is read and worked out together: ``kind`` is "scalar" (one variable), "wind" (eastward wind,
    northward wind and speed at one height, for its direction and its steadiness) or "wave" (a wave direction
    and its height); ``outputs`` are the codes it gives values for."""

    def __init__(self, kind, outputs, inputs, ending=False, role=None):
        self.kind, self.outputs, self.inputs, self.ending, self.role = kind, list(outputs), list(inputs), ending, role


def plan_units(source, codes):
    units, winds = [], {}
    for code in codes:
        v = source.vars[code]
        if v.role in (R_WIND_DIR, R_STEADY):
            key = (v.partners["u"], v.partners["v"], v.partners["speed"])
            if key in winds:
                winds[key].outputs.append(code)
                continue
            u = Unit("wind", [code], list(key))
            winds[key] = u
            units.append(u)
        elif v.role == R_WAVE_DIR:
            units.append(Unit("wave", [code], [code, v.partners["height"]]))
        else:
            units.append(Unit("scalar", [code], [code], ending=v.ending, role=v.role))
    return units


def time_spread_given(source, role, summary):
    """True when a direction has its circular standard deviation over the time steps of a period: the wind
    wherever a period holds more than one hour (from the steadiness), a wave direction wherever a period may
    hold more than one time step of the file."""
    if role == R_WIND_DIR:
        return not (source.time_step == HOURLY and summary == S_EACH)
    if role == R_WAVE_DIR:
        return summary != S_EACH
    return False


def keys_of(role, want, across, csd):
    """The numbers kept for a variable: always "mean" (for a direction: the direction), then as asked."""
    keys = ["mean"]
    if role in DIRECTIONS:
        if csd:
            keys.append("csd")
        if "sd" in want:
            keys.append("sd")
        if across:
            keys.append("ysd")
        return keys
    if role == R_STEADY:
        return keys + (list(YEAR_KEYS) if across else [])
    keys += [w for w in ("min", "max", "sd") if w in want]
    return keys + (list(YEAR_KEYS) if across else [])


# ---------------------------------------------------------------------------
#  the summary
# ---------------------------------------------------------------------------
def whole_span(source, units, offset, date_from=None, date_to=None):
    """(first, last) time the variables have in the span of dates asked for, or None. The time steps of a file
    of hours are placed by their stamps for this (an amount's hour ends at its stamp), so that the span is the
    file's own."""
    d0, d1 = _as_date(date_from), _as_date(date_to)
    days = [t for t in source.times(False, offset, S_ALL)
            if (d0 is None or t.date() >= d0) and (d1 is None or t.date() <= d1)]
    return (min(days), max(days)) if days else None


STEADY_ALONE = ("A steadiness is worked out over the hours of a period, and an hour on its own has none. With "
                "each hour of the file as a row there is nothing to summarize for {}. Choose a way to summarize "
                "whose periods are longer than one hour (each day, each month, ...), or choose another variable as "
                "well.")


def nothing_words(source, variables=None, date_from=None, date_to=None, summary=S_EACH, first_month=None,
                  last_month=None, day_offset=None):
    """Why a run has no period at all, in a sentence: the true cause, of three. (Until 2026-12-25 all three
    read "The file holds no time step in the span of dates asked for": independent review.)"""
    codes, dropped = codes_for(source, variables, summary)
    if not codes and dropped:
        return STEADY_ALONE.format(", ".join(dropped))
    d0, d1 = _as_date(date_from), _as_date(date_to)
    offset = source.clock_for(day_offset)[0]
    in_dates = False
    for ending in sorted(set(u.ending for u in plan_units(source, codes))) or [False]:
        if any((d0 is None or t_.date() >= d0) and (d1 is None or t_.date() <= d1)
               for t_ in source.times(ending, offset, summary)):
            in_dates = True
            break
    m0, m1 = month_number(first_month), month_number(last_month)
    if in_dates and summary == S_OWN and m0 and m1:
        return ("The file holds time steps in the dates asked for, but none of them lies in the months of the "
                "season, {} to {}. Choose months that the file holds, or another way to summarize.".format(
                    MONTHS[m0 - 1], MONTHS[m1 - 1]))
    return "The file holds no time step in the span of dates asked for."


def codes_for(source, variables, summary):
    """(the codes of the variables a run summarizes, those left out). A steadiness this tool works out from a
    file's hours needs a period of more than one hour, so it is left out when each hour is a row of its own."""
    codes = source.codes_from(variables)
    if source.time_step == HOURLY and summary == S_EACH:
        dropped = [c for c in codes if source.vars[c].made]
        return [c for c in codes if c not in dropped], dropped
    return codes, []


class Row(P.Row):
    def __init__(self):
        P.Row.__init__(self)
        self.prelim = None
        self.hour = None


def summarize(source, features, variables=None, date_from=None, date_to=None, summary=S_EACH, first_month=None,
              last_month=None, across_years=False, point_method=PT_CELL, statistics=(), keep_incomplete=False,
              day_offset=None, say=None, warn=None, step=None, cancelled=None):
    """The numbers of the table, without arcpy: a dict as prism_summary.summarize gives, and also

    roles        {code: what the variable is (R_*)}
    keys         {code: the numbers kept for it, in the order of the table's columns}
    offset       the days' clock (hours ahead of UTC); ``chosen_clock`` True when the tool chose it
    no_value     {code: object IDs of the features that have no value at all}
    """
    say = say or (lambda text: None)
    warn = warn or (lambda text: None)
    step = step or (lambda percent, text: None)
    cancelled = cancelled or (lambda: False)

    codes, dropped = codes_for(source, variables, summary)
    if not codes and dropped:
        raise Era5SummaryError(STEADY_ALONE.format(", ".join(dropped)))
    if dropped and variables:
        warn("{}: a steadiness is worked out over the hours of a period, and an hour on its own has none, so it was "
             "left out.".format(", ".join(dropped)))
    if not codes:
        raise Era5SummaryError("Choose at least one variable.")
    if across_years and summary == S_ALL:
        raise Era5SummaryError("The whole span of dates is one period, so there is nothing to average across the "
                               "years. Choose another way to summarize, or leave the average across the years off.")
    why = summary_allowed(summary, source.time_step)
    if why:
        raise Era5SummaryError(why)
    want = []
    lines_or_polygons = any(f.kind != "point" for f in features)
    for label in statistics or ():
        if label not in STATISTICS:
            raise Era5SummaryError("\"{}\" is not one of the statistics. They are: {}.".format(
                label, "; ".join(STATISTICS)))
        if lines_or_polygons:
            want.append("count" if label == ST_COUNT else STAT_KEYS[label])
    if point_method not in POINT_METHODS:
        raise Era5SummaryError("\"{}\" is not one of the ways to value a point. They are: {}.".format(
            point_method, "; ".join(POINT_METHODS)))
    bilinear = point_method == PT_BILINEAR
    offset, chosen_clock = source.clock_for(day_offset)
    ts = source.time_step

    sets = CellSets(features, source, bilinear)
    F = len(features)
    units = plan_units(source, codes)

    # the periods of each unit, and the rows they make
    plans, left_out, partial, meta = {}, {}, {}, {}
    span = whole_span(source, units, offset, date_from, date_to) if summary == S_ALL else None
    keep = keep_incomplete or summary == S_ALL
    planned = {}                     # the periods are those of the times, which differ only by ``ending``
    expected_of = {}                 # period -> the most time steps a variable expects of it
    for u in units:
        if u.ending not in planned:
            planned[u.ending] = plan_periods(source.times(u.ending, offset, summary), ts, summary, first_month,
                                             last_month, date_from, date_to, span,
                                             clock_words(offset) if ts == HOURLY else None)
        periods = planned[u.ending]
        for code in u.outputs:
            plans[code] = periods
            left_out[code] = [p.label for p in periods if p.steps and len(p.steps) < p.expected and not keep]
            short = [p for p in periods if p.steps and keep and len(p.steps) < p.expected]
            if short:
                partial[code] = [(p.label, len(p.steps), p.expected) for p in short]
        u.periods = [p for p in periods if p.steps and (keep or len(p.steps) >= p.expected)]
        for p in u.periods:
            meta.setdefault(p.key, p)
            expected_of[p.key] = max(expected_of.get(p.key, 0), p.expected)
    if not meta:
        some = any(plans[c] for c in codes)
        raise Era5SummaryError(
            "No period of these dates has all its time steps, so there is nothing to summarize. {}".format(
                "Check \"Keep periods that lack some of their time steps\" to summarize what is there, or choose a "
                "way to summarize that the dates fill." if some else
                nothing_words(source, variables, date_from, date_to, summary, first_month, last_month, day_offset)))
    keys = sorted(meta)
    rows = []
    if across_years:
        groups = sorted(set((meta[k].order, meta[k].group) for k in keys))
        col_of_group = {g: i for i, g in enumerate(groups)}
        for order, g in groups:
            mine = [meta[k] for k in keys if (meta[k].order, meta[k].group) == (order, g)]
            r = Row()
            r.label, r.order = mine[0].group_label, order
            r.first_year, r.last_year = min(p.year for p in mine), max(p.year for p in mine)
            r.years = len(mine)
            r.token, r.short = mine[0].group_token, mine[0].group_short
            rows.append(r)
    else:
        col_of_key = {k: i for i, k in enumerate(keys)}
        for k in keys:
            p = meta[k]
            r = Row()
            r.label, r.start = p.label, p.start
            # the last day: that of the last hour, or the day before the day after the period
            r.end = p.end - (datetime.timedelta(hours=1) if ts == HOURLY else datetime.timedelta(days=1))
            if ts == HOURLY and summary == S_EACH:
                r.end = p.start
                r.hour = p.start.hour
            r.year, r.expected, r.order = p.year, expected_of.get(k, p.expected), p.order
            r.token, r.short = p.token, p.short
            rows.append(r)
    K = len(rows)
    years_of = {}
    if across_years:
        for code in codes:
            per = {}
            for u in units:
                if code in u.outputs:
                    for p in u.periods:
                        per.setdefault(col_of_group[(p.order, p.group)], []).append(p.year)
            if per and (len(per) != K or any(len(ys) != rows[g].years for g, ys in per.items())):
                every = [y for ys in per.values() for y in ys]
                years_of[code] = (min(len(ys) for ys in per.values()), max(len(ys) for ys in per.values()),
                                  min(every), max(every), K - len(per))

    roles = {c: source.vars[c].role for c in codes}
    csd_of = {c: time_spread_given(source, roles[c], summary) for c in codes}
    keys_for = {c: keys_of(roles[c], want, across_years, csd_of[c]) for c in codes}
    n_numbers = sum(len(keys_for[c]) for c in codes)
    size = F * K * (n_numbers + (5 + len(codes) if across_years else 0)) * 8
    if size > RESULT_BYTES:
        raise Era5SummaryError(
            "{} features and {} periods make {} numbers for each of {} variable(s), which is more than this tool "
            "holds at once. Summarize fewer features, a shorter span of dates or longer periods.".format(
                n0(F), n0(K), n0(F * K), len(codes)))
    ncells = len(sets.urow)
    if across_years and size + 4 * K * ncells * 8 * len(units) > RESULT_BYTES:
        raise Era5SummaryError(
            "The averages across the years keep a few numbers for each of the {} cells of the features in each of "
            "{} periods, which is more than this tool holds at once. Summarize fewer or smaller features, or longer "
            "periods.".format(n0(ncells), n0(K)))

    values = {c: {k: np.full((F, K), np.nan) for k in keys_for[c]} for c in codes}
    counts = np.full((F, K), np.nan) if "count" in want else None
    # the time steps summarized for each variable in each period, and how many the period has for that variable
    # when none is missing (Jeff, 29 December 2026: a count for each variable, beside N_Steps and N_Expected,
    # which are the most among them). 0 where a variable has no such period.
    steps_of = {c: np.zeros(K, dtype=np.int64) for c in codes}
    expected_by = {c: np.zeros(K, dtype=np.int64) for c in codes}
    # with the average across the years: in how many of the years each feature has a value of each variable
    # for each period (Jeff, 30 December 2026: a count for each variable there too, beside N_Years, which is
    # of all the variables together). The variable's numbers of the years are of these years. 0 where a
    # feature has no value in any year.
    years_n = {c: np.zeros((F, K), dtype=np.int64) for c in codes} if across_years else {}
    if not across_years:
        # a period the variable has time steps in says how many it has when none is missing, also where it was
        # left out for lacking some of them (the variable's count is then 0 of that many)
        for code in codes:
            for p in plans.get(code) or ():
                col = col_of_key.get(p.key)
                if col is not None and p.steps:
                    expected_by[code][col] = p.expected
    total_steps = sum(len(p.steps) * len(u.inputs) for u in units for p in u.periods)
    done = [0]
    began = time.time()
    prelim_seen = {}
    gaps = {}                        # code -> [(period, cells with a gap, True when no cell is left)]
    window = sets.window()

    def tick(code):
        if total_steps:
            left = ""
            spent = time.time() - began
            if done[0] >= 50 and spent > 3:
                left = " (about {} left)".format(G.span(spent / done[0] * (total_steps - done[0])))
            step(100.0 * done[0] / total_steps, "Reading the time steps of {}: {} of {}{}".format(
                code, n0(done[0]), n0(total_steps), left))

    def feeds(u, wanted):
        return [source.cell_series(c, wanted, sets) for c in u.inputs]

    def count_into(col_or_group, got):
        if counts is not None and "count" in got:
            counts[:, col_or_group] = np.fmax(counts[:, col_or_group], got["count"])

    for u in units:
        if not u.periods:
            continue
        name = u.outputs[0]
        wanted = [i for p in u.periods for i in p.steps]
        streams = feeds(u, wanted) if window else None
        if across_years:
            gsum = np.zeros((K, 3 if u.kind != "scalar" else 1, ncells))
            gcnt = np.zeros((K, ncells))
            # each feature's own value in each year, for each output: kept as a running count, mean and sum of
            # squares (or, for a direction, the sums of the sines and cosines of its yearly directions)
            yr = {c: {"n": np.zeros((F, K)), "mean": np.zeros((F, K)), "m2": np.zeros((F, K)),
                      "lo": np.full((F, K), np.inf), "hi": np.full((F, K), -np.inf),
                      "e": np.zeros((F, K)), "c": np.zeros((F, K))} for c in u.outputs}
        for p in u.periods:
            acc = [np.zeros(ncells) for _ in range(3)]
            weight = 0.0
            first = True
            prelim = 0
            held = np.zeros(ncells)                  # in how many of the period's time steps each cell has a value
            for i in p.steps:
                if cancelled():
                    raise Cancelled()
                vals = [next(s)[1] for s in streams] if streams is not None else None
                w = source.step_weight(i)
                if vals is not None:
                    held += np.all([np.isfinite(x_) for x_ in vals], axis=0)
                    if u.kind == "scalar":
                        x = vals[0]
                        if u.role == R_SUM:
                            acc[0] += x
                        elif u.role == R_MEAN:
                            acc[0] += x * w
                        elif first:
                            acc[0] = x.copy()
                        elif u.role == R_MAX:
                            acc[0] = np.maximum(acc[0], x)
                        else:
                            acc[0] = np.minimum(acc[0], x)
                    elif u.kind == "wind":
                        acc[0] += vals[0] * w
                        acc[1] += vals[1] * w
                        acc[2] += vals[2] * w
                    else:                                         # waves: direction, height
                        h2 = vals[1] * vals[1]
                        rad = np.radians(vals[0])
                        acc[0] += h2 * np.sin(rad)
                        acc[1] += h2 * np.cos(rad)
                        acc[2] += h2
                weight += w
                first = False
                if source.prelim is not None and i in source.prelim:
                    prelim += 1
                done[0] += len(u.inputs)
                if done[0] % 100 < len(u.inputs) or done[0] == total_steps:
                    tick(name)
            # A cell that has a value in some of the period's time steps and none in others is left out of the
            # whole period (its sum is not a number). The run SAYS so (gap_words): until 2026-12-25 a month with
            # one empty day was written as empty, or a polygon's mean was of fewer cells, while N_Steps counted
            # every day and no message said anything (independent review).
            if streams is not None and len(p.steps):
                part = (held > 0) & (held < len(p.steps))
                if part.any():
                    whole = int(np.sum(held >= len(p.steps)))
                    for code in u.outputs:
                        gaps.setdefault(code, []).append((p.label, int(part.sum()), whole == 0))
            # the period's value in each cell
            if u.kind == "scalar":
                cell = [acc[0] / weight if (u.role == R_MEAN and weight) else acc[0]]
            elif u.kind == "wind":
                cell = [a / weight if weight else np.full(ncells, np.nan) for a in acc]
            else:
                cell = acc
            if across_years:
                g = col_of_group[(p.order, p.group)]
                ok = np.all([np.isfinite(c) for c in cell], axis=0)
                for j, c in enumerate(cell):
                    gsum[g, j] += np.where(ok, c, 0.0)
                gcnt[g] += ok
                got = _feature_numbers(u, sets, cell, ())
                for code in u.outputs:
                    y = yr[code]
                    v = got[_key_for(source, code, u)]
                    has = np.isfinite(v)
                    if roles[code] in DIRECTIONS:
                        rad = np.radians(np.where(has, v, 0.0))
                        y["e"][:, g] += np.where(has, np.sin(rad), 0.0)
                        y["c"][:, g] += np.where(has, np.cos(rad), 0.0)
                        y["n"][:, g] += has
                        continue
                    x = np.where(has, v, 0.0)
                    y["n"][:, g] += has
                    with np.errstate(invalid="ignore", divide="ignore"):
                        delta = np.where(has, x - y["mean"][:, g], 0.0)
                        y["mean"][:, g] += np.where(has, delta / np.maximum(y["n"][:, g], 1), 0.0)
                    y["m2"][:, g] += delta * np.where(has, x - y["mean"][:, g], 0.0)
                    y["lo"][:, g] = np.where(has, np.minimum(y["lo"][:, g], x), y["lo"][:, g])
                    y["hi"][:, g] = np.where(has, np.maximum(y["hi"][:, g], x), y["hi"][:, g])
            else:
                col = col_of_key[p.key]
                got = _feature_numbers(u, sets, cell, want)
                for code in u.outputs:
                    k = _key_for(source, code, u)
                    values[code]["mean"][:, col] = got[k]
                    for key in values[code]:
                        if key == "csd" and roles[code] in DIRECTIONS:
                            values[code]["csd"][:, col] = got["csd"]
                        elif key in ("min", "max", "sd") and key in got and key != "mean":
                            values[code][key][:, col] = got[key]
                count_into(col, got)
                rows[col].steps = max(rows[col].steps, len(p.steps))
                for code in u.outputs:
                    steps_of[code][col] = len(p.steps)
                if source.prelim is not None:
                    prelim_seen[col] = max(prelim_seen.get(col, 0), prelim)
        if across_years:
            for g in range(K):
                with np.errstate(invalid="ignore", divide="ignore"):
                    cell = [gsum[g, j] / gcnt[g] for j in range(gsum.shape[1])]
                for c in cell:
                    c[gcnt[g] <= 0] = np.nan
                got = _feature_numbers(u, sets, cell, want)
                for code in u.outputs:
                    values[code]["mean"][:, g] = got[_key_for(source, code, u)]
                    for key in values[code]:
                        if key == "csd" and roles[code] in DIRECTIONS:
                            values[code]["csd"][:, g] = got["csd"]
                        elif key in ("min", "max", "sd") and key in got:
                            values[code][key][:, g] = got[key]
                count_into(g, got)
            for code in u.outputs:
                y = yr[code]
                years_n[code] = y["n"].astype(np.int64)
                if roles[code] in DIRECTIONS:
                    with np.errstate(invalid="ignore", divide="ignore"):
                        r = np.hypot(y["e"], y["c"]) / y["n"]
                    sd = circular_sd(r)
                    sd[y["n"] < 2] = np.nan               # one year has no spread
                    values[code]["ysd"] = sd
                    continue
                with np.errstate(invalid="ignore", divide="ignore"):
                    ysd = np.sqrt(np.maximum(y["m2"], 0.0) / (y["n"] - 1.0))
                ysd[y["n"] < 2] = np.nan
                values[code]["ylo"] = np.where(y["n"] > 0, y["lo"], np.nan)
                values[code]["yhi"] = np.where(y["n"] > 0, y["hi"], np.nan)
                values[code]["ysd"] = ysd
    if not across_years and source.prelim is not None:
        for col, r in enumerate(rows):
            r.prelim = prelim_seen.get(col, 0)
    step(100.0, "Writing the table")
    no_value = {}
    oids = [f.oid for f in features]
    for code in codes:
        have = np.isfinite(values[code]["mean"]).any(axis=1)
        no_value[code] = [oids[i] for i in range(F) if not have[i]]
    edge_n, edge_only = P.edge_counts(features, sets.beyond, source.lattice, bilinear)
    return {
        "codes": codes, "rows": rows, "values": values, "counts": counts, "want": want,
        "steps_of": steps_of, "expected_by": expected_by, "years_n": years_n,
        "cells": sets.counts.copy(), "touched": sets.touched.copy(), "left_out": left_out,
        "beyond": sets.beyond.copy(), "edge_points": edge_n, "edge_only": edge_only, "gaps": gaps,
        "partial": partial, "years_of": years_of,
        "no_steps": [c for c in codes if not plans[c]],
        "no_values": ~np.any([np.isfinite(values[c]["mean"]).any(axis=1) for c in codes], axis=0),
        "no_value": no_value,
        "across_years": bool(across_years), "summary": summary, "bilinear": bilinear,
        "grids": total_steps, "seconds": time.time() - began, "time_step": ts,
        # the time steps of the file that went into the table, each counted once however many variables
        # were read of it ("grids" counts a variable at a time step)
        "steps_read": len(set(i for u in units for p in u.periods for i in p.steps)),
        "keep_incomplete": bool(keep_incomplete), "roles": roles, "keys": keys_for, "csd": csd_of,
        "offset": offset, "chosen_clock": chosen_clock, "prelim_known": source.prelim is not None,
        "file_offset": getattr(source, "file_offset", None),
        "hourly_each": ts == HOURLY and summary == S_EACH and not across_years,
        "vars": {c: source.vars[c] for c in codes}, "dataset": source.dataset,
    }


def _key_for(source, code, u):
    """The number of ``_feature_numbers`` that is the value of an output."""
    if u.kind == "wind":
        return "steady" if source.vars[code].role == R_STEADY else "mean"
    return "mean"


def _feature_numbers(u, sets, cell, want):
    if u.kind == "scalar":
        return sets.statistics(cell[0], [w for w in want if not (u.role in DIRECTIONS)])
    if u.kind == "wind":
        return wind_numbers(sets, cell[0], cell[1], cell[2], "sd" in want, "count" in want)
    return wave_numbers(sets, cell[0], cell[1], cell[2], "sd" in want, "count" in want)


def estimate(source, variables=None, date_from=None, date_to=None, summary=S_EACH, first_month=None,
             last_month=None, across_years=False, keep_incomplete=False, day_offset=None):
    """(rows for each feature, time steps to read, periods left out): what a run would do, from the times
    alone, for the dialog."""
    codes, _dropped = codes_for(source, variables, summary)
    offset, _chosen = source.clock_for(day_offset)
    keys, groups, steps, left = set(), set(), 0, 0
    span = whole_span(source, None, offset, date_from, date_to) if summary == S_ALL else None
    planned = {}
    for u in plan_units(source, codes):
        # The periods are those of the times, and the times of two variables differ only by ``ending``: they
        # are planned once for each, not once for each variable (ten years of hours and 14 variables took 15
        # seconds at every change in the dialog: independent review, 2026-12-25).
        if u.ending not in planned:
            planned[u.ending] = plan_periods(source.times(u.ending, offset, summary), source.time_step, summary,
                                             first_month, last_month, date_from, date_to, span)
        for p in planned[u.ending]:
            if p.steps and (keep_incomplete or summary == S_ALL or len(p.steps) >= p.expected):
                keys.add(p.key)
                groups.add((p.order, p.group))
                steps += len(p.steps) * len(u.inputs)
            elif p.steps:
                left += 1
    return (len(groups) if across_years else len(keys)), steps, left


# ---------------------------------------------------------------------------
#  the table's columns
# ---------------------------------------------------------------------------
def unit_short(units):
    return UNIT_SHORT.get(units, units)


def unit_words(units):
    return UNIT_WORDS.get(units, units or "no units")


def how_word(var, key="mean"):
    """What the main number of a variable is: total, average, highest, lowest, direction, steadiness."""
    role = var.role
    if role == R_SUM:
        return "total"
    if role == R_MAX:
        return "highest"
    if role == R_MIN:
        return "lowest"
    if role in DIRECTIONS:
        return "mean direction"
    if role == R_STEADY:
        return "steadiness"
    return "average"


KEY_WORDS = {"min": "lowest cell", "max": "highest cell", "sd": "standard deviation of the cells",
             "ylo": "lowest year", "yhi": "highest year", "ysd": "standard deviation of the years",
             "n": "number of time steps summarized",
             "nexp": "number of time steps the period has when none is missing",
             "yn": "number of years averaged"}
# A variable's own counts of time steps, in the table with a row for each feature and period (Jeff, 29 December
# 2026): t2m_n and t2m_nexp. N_Steps and N_Expected, the most among the variables, stay as they were.
COUNT_KEYS = ("n", "nexp")
# What a statistic's column is called when the name the help gives it (t2m_max) belongs to a variable of the
# file: long enough to be clear, t2m_highest_cell (Jeff, 2026-12-25: "Yes, for dBASE. Otherwise you can make it
# long enough to be clear"). A dBASE table, with its ten letters, keeps t2m_max_1.
LONG_KEYS = {"min": "lowest_cell", "max": "highest_cell", "sd": "sd_of_cells", "csd": "circular_sd",
             "ylo": "lowest_year", "yhi": "highest_year", "ysd": "sd_of_years",
             "n": "time_steps", "nexp": "time_steps_expected", "yn": "years"}


def key_words(var, key, step_word="time steps"):
    if var.role in DIRECTIONS:
        return {"csd": "circular standard deviation of the {}".format(step_word),
                "sd": "circular standard deviation of the cells",
                "ysd": "circular standard deviation of the years"}.get(key, KEY_WORDS.get(key, key))
    return KEY_WORDS.get(key, key)


def alias(var, what=None, key="mean", across=False):
    """A column's alias: the variable, what number it is, and its units. ``across``: the number is an average
    across the years, which the alias then says (until 2026-12-25 a gust's read "highest (m/s)" for the mean of
    the years' highest gusts: independent review)."""
    units = "degrees" if key in ("csd", "sd", "ysd") and var.role in DIRECTIONS else unit_short(var.units)
    text = "{}, {}{} ({})".format(var.name, how_word(var), ", averaged across the years" if across else "", units)
    return text if not what else "{}: {}".format(text, what)


ACROSS_WORDS = (" Across the years: the number is worked out for the period of each year, and the years are then "
                "averaged, cell by cell, before the cells of the feature are combined.")


def stat_field(code, key, dbf=False):
    """A column of the table with a row for each feature and period: t2m, t2m_min, wd10_csd, ..."""
    name = code if key == "mean" else "{}_{}".format(code, key)
    if dbf and len(name) > 10:
        name = "{}_{}".format(SHORT.get(code, code), key)
        if len(name) > 10:
            name = name[:10]
    return name


def wide_field(code, row, key, dbf):
    """A column of the table with a row for each feature: t2m_2025_01 and wd10_2025_01_csd in a geodatabase,
    T2_202501 and WZ_202501 in a dBASE table."""
    if not dbf:
        return "{}_{}".format(code, row.token) if key == "mean" else "{}_{}_{}".format(code, row.token, key)
    if key == "csd":
        return CSD2.get(code, (CODE2.get(code, "X") + "Z")[:2]) + row.short
    base = CODE2.get(code) or (code.upper()[:2])
    if key == "mean":
        return base + row.short
    if row.token == "mean":
        return "{}_{}".format(base, key)
    name = "{}_{}".format(base + row.short, key)
    if len(name) > 10:
        name = base + row.short + key[1:]
    return name


def _csd_step_word(result, code):
    """What a direction's spread over a period is of: the hours (the wind always; waves from a file of hours),
    or the days (waves from a file of days)."""
    if result["roles"].get(code) == R_WAVE_DIR and result["time_step"] == DAILY:
        return "days"
    return "hours"


def table_plan(result, layout=L_LONG, id_field=None, dbf=False):
    """(fields, row maker, lead): the table's columns as [name, type, alias, length, definition] lists, the
    feature's own columns first, and a function that gives the rows of feature number i (lists, None where
    there is no value)."""
    rows, codes, values = result["rows"], result["codes"], result["values"]
    across, keys_for, var = result["across_years"], result["keys"], result["vars"]
    fields = [["Feat_OID", "LONG", "Object ID of the feature", "",
               "The object ID of the feature in the layer the table was made from."]]
    if id_field:
        fields.append([id_field[0], id_field[1], id_field[3] if len(id_field) > 3 else id_field[0],
                       id_field[2] or "", "A copy of the field {} of the features.".format(
                           id_field[3] if len(id_field) > 3 else id_field[0])])
    lead = len(fields)

    def tidy(x):
        if x is None or not np.isfinite(x):
            return None
        return float("%.7g" % float(x))

    def definition(code, key):
        v = var[code]
        if key in ("csd", "sd", "ysd") and v.role in DIRECTIONS:
            unit_text = "degrees"
        else:
            unit_text = unit_words(v.units)
        return "{} ({}): {}. Units: {}.{}".format(
            v.name, code, value_words(result, code, key), unit_text,
            ACROSS_WORDS if across and key not in YEAR_KEYS else "")

    def named(code, what, key):
        return alias(var[code], what, key, across and key not in YEAR_KEYS)

    if layout == L_WIDE:
        names, cells = [], []
        for code in codes:
            for k, r in enumerate(rows):
                for key in keys_for[code]:
                    if key in ("min", "max", "sd"):
                        continue                         # statistics of the cells belong to the other format
                    name = wide_field(code, r, key, dbf)
                    names.append(name)
                    what = r.label if key == "mean" else "{}, {}".format(
                        r.label, key_words(var[code], key, _csd_step_word(result, code)))
                    fields.append([name, "DOUBLE", named(code, what, key), "",
                                   "{} Period: {}.".format(definition(code, key), r.label)])
                    cells.append((code, key, k))
        if dbf and any(len(n) > 10 for n in names):
            raise Era5SummaryError("A dBASE table's column names have ten letters at most, and the periods of this "
                                   "table do not fit in them. Write the table to a geodatabase or as comma-separated "
                                   "text (.csv), or choose a row for each feature and period.")
        if len(set(n.lower() for n in names)) != len(names):
            raise Era5SummaryError("Two columns of the table would have the same name. Choose the table format with "
                                   "a row for each feature and period.")

        def make(i):
            return [[tidy(values[code][key][i, k]) for code, key, k in cells]]
        return fields, make, lead

    if layout != L_LONG:
        raise Era5SummaryError("\"{}\" is not one of the table formats. They are: {}.".format(
            layout, "; ".join(LAYOUTS)))
    hourly_each = result.get("hourly_each")
    fields.append(["Period", "TEXT", "Period", 50, period_definition(result)])
    if across:
        fields += [["Period_No", "LONG", "Order of the period within the year", "",
                    "The order of the period within the year (1 for January, or for DJF)."],
                   ["First_Year", "LONG", "First year averaged", "", "The first year averaged."],
                   ["Last_Year", "LONG", "Last year averaged", "", "The last year averaged."],
                   ["N_Years", "LONG", "Number of years averaged", "", "How many years were averaged."]]
    else:
        clock = _clock_sentence(result)
        fields += [["Start_Date", "DATE", "First day of the period" if not hourly_each else "Hour of the time step",
                    "", ("The hour (UTC) of the file's time step." if hourly_each else
                         "The first day of the period. " + clock)],
                   ["End_Date", "DATE", "Last day of the period" if not hourly_each else "Hour of the time step",
                    "", ("The hour (UTC) of the file's time step, as Start_Date." if hourly_each else
                         "The last day of the period. " + clock)]]
        if hourly_each:
            fields.append(["Hour_UTC", "LONG", "Hour of the day, UTC", "",
                           "The hour of the day (0 to 23) of the file's time step, in UTC. A dBASE table keeps no "
                           "time of day in its dates, so the hour is a column of its own in every table."])
        fields += [["Year", "LONG", "Year the period is named for", "", "The year the period is named for."],
                   ["N_Steps", "LONG", "Time steps summarized", "",
                    "How many of the file's time steps ({}) fall in the period and were read for it: the most "
                    "among the variables.{} A time step "
                    "that is in the file counts here whether or not it holds a value: a time step with no value "
                    "is what the file gives, not a missing time step. (A cell with no value in one of the "
                    "period's time steps is left out of the period, and the run warns of it.)".format(
                        {HOURLY: "hours", DAILY: "days", MONTHLY: "months"}[result["time_step"]],
                        " In a file of hours an amount and a highest value belong to the hour that ends at the "
                        "time stamp, so at the file's first or last hour, or at a limit of dates, such a variable "
                        "may have one time step fewer or more than the others; the run's messages name a variable "
                        "that has fewer than the period expects." if result["time_step"] == HOURLY else "")],
                   ["N_Expected", "LONG", "Time steps the period has when none is missing", "",
                    "How many time steps the period has when none is missing (the most among the variables)."]]
        if result.get("prelim_known"):
            fields.append(["N_Prelim", "LONG", "Time steps Copernicus marks as preliminary", "",
                           "How many of the time steps summarized hold values that Copernicus marks as preliminary "
                           "(ERA5T, expver 0005): they may still be replaced by final values."])
    want = result["want"]
    if "count" in want:
        fields.append(["N_Cells", "LONG", "Cells with a value that stand for the feature", "",
                       "How many cells with a value stand for the feature (the most among the variables)."])
    order = []
    for code in codes:
        for key in keys_for[code]:
            name = stat_field(code, key, dbf)
            what = None if key == "mean" else key_words(var[code], key, _csd_step_word(result, code))
            fields.append([name, "DOUBLE", named(code, what, key), "", definition(code, key)])
            order.append((code, key))
        if not across:
            # the variable's own counts of time steps, after its own columns
            v = var[code]
            steps_word = {HOURLY: "hours", DAILY: "days", MONTHLY: "months"}[result["time_step"]]
            fields.append([stat_field(code, "n", dbf), "LONG", "{}: time steps summarized".format(v.name), "",
                           "{} ({}): how many of the file's time steps ({}) of the period were summarized for "
                           "this variable. 0 where the variable has no time step in the period, or where the "
                           "period lacks some of its time steps and was left out. A time step that is in the "
                           "file counts here whether or not it holds a value. N_Steps is the most among the "
                           "variables.".format(v.name, code, steps_word)])
            order.append((code, "n"))
            fields.append([stat_field(code, "nexp", dbf), "LONG",
                           "{}: time steps the period has when none is missing".format(v.name), "",
                           "{} ({}): how many time steps the period has for this variable when none is "
                           "missing. 0 where the file holds no time step of the variable in the period. "
                           "N_Expected is the most among the variables.".format(v.name, code)])
            order.append((code, "nexp"))
        else:
            # with the average across the years: the years the feature has a value of the variable in
            v = var[code]
            fields.append([stat_field(code, "yn", dbf), "LONG", "{}: years averaged".format(v.name), "",
                           "{} ({}): in how many of the years averaged the feature has a value of this "
                           "variable for the period. The variable's numbers of the years ({}) are of these "
                           "years. 0 where the feature has no value in any of them. N_Years counts the "
                           "years of all the variables together.".format(
                               v.name, code, "its circular standard deviation of the years"
                               if v.role in DIRECTIONS else
                               "its lowest year, its highest year and its standard deviation of the years")])
            order.append((code, "yn"))
    # which columns are a STATISTIC of a variable (its lowest cell, its highest year, ...) and not the variable's
    # own: write_table lets the variables' own columns take their names first (see there)
    result["stat_columns"] = {len(fields) - len(order) + n: ck for n, ck in enumerate(order) if ck[1] != "mean"}
    counts = result["counts"]
    count_of = {"n": result.get("steps_of") or {}, "nexp": result.get("expected_by") or {}}

    years_n = result.get("years_n") or {}

    def cell(i, k, code, key):
        if key in count_of:
            mine = count_of[key].get(code)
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
                start = r.start if isinstance(r.start, datetime.datetime) else datetime.datetime(
                    r.start.year, r.start.month, r.start.day)
                end = r.end if isinstance(r.end, datetime.datetime) else datetime.datetime(
                    r.end.year, r.end.month, r.end.day)
                if not hourly_each:
                    start = datetime.datetime(start.year, start.month, start.day)
                    end = datetime.datetime(end.year, end.month, end.day)
                row = [r.label, start, end]
                if hourly_each:
                    row.append(r.hour)
                row += [r.year, r.steps, r.expected]
                if result.get("prelim_known"):
                    row.append(r.prelim)
            if "count" in want:
                c = counts[i, k]
                row.append(None if not np.isfinite(c) else int(c))
            row += [cell(i, k, code, key) for code, key in order]
            out.append(row)
        return out
    return fields, make, lead


def period_definition(result):
    s = result["summary"]
    text = "The name of the period"
    if result["across_years"]:
        text += ": the same period of every year, averaged across the years"
    elif s == S_EACH and result["time_step"] == HOURLY:
        text += ": the file's hour, in UTC"
    elif s == S_ALL and result["time_step"] == HOURLY:
        text += (": the first and the last hour that the values of the moment have in the dates, on the days' "
                 "clock {}".format(clock_words(result["offset"])))
    text += "."
    if s == S_SEASON:
        text += " " + SEASON_WORDS + ("" if result["across_years"] else " " + SEASON_YEAR)
    if s == S_WATER:
        text += " " + WATER_YEAR_WORDS
    return text


def value_words(result, code, key):
    """What one column's number is, in a sentence (without the units)."""
    v = result["vars"][code]
    role = v.role
    steps = {HOURLY: "hours", DAILY: "days", MONTHLY: "months"}[result["time_step"]]
    each = result["summary"] == S_EACH
    if key == "csd":
        if role == R_WIND_DIR:
            return ("the circular standard deviation, sqrt(-2 ln R), of the hourly wind directions of the period "
                    "in the feature's cells, each hour weighted by its wind speed; R is the feature's steadiness")
        return ("the circular standard deviation, sqrt(-2 ln R), of the directions of the period's {} in the "
                "feature's cells, each weighted by the square of its significant wave height".format(
                    _csd_step_word(result, code)))
    if key == "sd":
        if role in DIRECTIONS:
            return "the circular standard deviation, sqrt(-2 ln R), of the directions of the feature's cells"
        return "the weighted standard deviation of the values of the feature's cells"
    if key in ("min", "max"):
        return "the {} value among the feature's cells".format("lowest" if key == "min" else "highest")
    if key == "ysd" and role in DIRECTIONS:
        return "the circular standard deviation, sqrt(-2 ln R), of the feature's directions in the years averaged"
    if key in ("ylo", "yhi", "ysd"):
        return {"ylo": "the feature's lowest value among the years averaged",
                "yhi": "the feature's highest value among the years averaged",
                "ysd": "the sample standard deviation of the feature's values in the years averaged"}[key]
    if role == R_WIND_DIR:
        return ("the direction the feature's mean wind comes from, in degrees clockwise from north (90 = from the "
                "east): the direction of the mean eastward and northward wind")
    if role == R_STEADY:
        return ("the speed of the feature's mean wind divided by its mean wind speed: 1 where the wind came from one "
                "direction throughout, near 0 where it came from all directions alike")
    if role == R_WAVE_DIR:
        return ("the direction the waves come from, in degrees clockwise from north: the true mean direction, "
                "calculated using circular statistical methods with each direction weighted by the square of the "
                "significant height of the same waves")
    if each:
        what = "the file's value"
    elif role == R_SUM:
        what = "the total of the period's {}".format(steps)
    elif role == R_MAX:
        what = "the highest of the period's {}".format(steps)
    elif role == R_MIN:
        what = "the lowest of the period's {}".format(steps)
    elif _extremes_of_days(v):
        what = "the average over the period's days of the day's value, each {} counting for its length".format(
            steps[:-1])
    else:
        what = "the average of the period's {}, each counting for its length".format(steps)
    return what + ", then the weighted mean of the feature's cells"


def months_exception(result):
    """A sentence for a file of months that holds the day's highest or lowest air temperature and was made on
    a days' clock other than UTC: the months of those two are months of that clock, as the file itself says in
    their comments. "" otherwise. (Until 2026-12-25 the table's metadata and the messages said of every
    variable that its months are months of UTC: independent review.)"""
    off = result.get("file_offset")
    if result["time_step"] != MONTHLY or not off:
        return ""
    codes = [c for c in result["codes"] if _extremes_of_days(result["vars"][c])]
    if not codes:
        return ""
    n = abs(int(off))
    return (" The exception: {} {} made of days of the clock {}, so {} months begin and end {} {} the months of "
            "UTC.".format(" and ".join(codes), "is" if len(codes) == 1 else "are", clock_words(off),
                          "its" if len(codes) == 1 else "their", "one hour" if n == 1 else "{} hours".format(n),
                          "after" if off < 0 else "before"))


def _clock_sentence(result):
    ts = result["time_step"]
    if ts == MONTHLY:
        return "The months are months of UTC." + months_exception(result)
    if ts == DAILY:
        return "The days are those of the file, on its clock {}.".format(clock_words(result["offset"]))
    return "The days run from midnight to midnight of the clock {}.".format(clock_words(result["offset"]))


def columns_needed(n_rows, keys_for, layout, has_id=True, across=False, extra=0):
    """How many columns the table needs. ``extra``: the columns that only some tables with a row for each feature
    and period have (the hour of a file of hours, the preliminary time steps, the cells that stand for a
    feature). ``write_table`` counts the columns again, as written."""
    if layout != L_WIDE:
        return (1 + (1 if has_id else 0) + 1 + (4 if across else 5) + extra
                + sum(len(ks) + (1 if across else len(COUNT_KEYS)) for ks in keys_for.values()))
    per = sum(len([k for k in ks if k not in ("min", "max", "sd")]) for ks in keys_for.values())
    return 1 + (1 if has_id else 0) + n_rows * per


def too_wide(n_columns, dbf, layout=L_WIDE):
    """Why the table cannot be made, or None. The table with a row for each feature and period can pass the
    limit too: each variable has its value, the statistics asked for, and its two counts of time steps (or,
    with the average across the years, its count of years)."""
    most = DBF_FIELDS if dbf else GDB_FIELDS
    if n_columns <= most - 1:
        return None
    if layout == L_LONG:
        return ("The table needs {} columns, and a {} holds {}. {}".format(
            n0(n_columns), "dBASE table" if dbf else "geodatabase table", n0(most),
            "Write the table to a geodatabase, or summarize fewer variables or ask for fewer statistics."
            if dbf and n_columns <= GDB_FIELDS - 1 else "Summarize fewer variables, or ask for fewer statistics."))
    return ("With a row for each feature the table needs {} columns, and a {} holds {}. {}".format(
        n0(n_columns), "dBASE table" if dbf else "geodatabase table", n0(most),
        "Write the table to a geodatabase, or choose a row for each feature and period."
        if dbf and n_columns <= GDB_FIELDS - 1 else "Choose a row for each feature and period."))


# ---------------------------------------------------------------------------
#  arcpy: the features, the table, the metadata
# ---------------------------------------------------------------------------
def to_the_files_side(features, lattice):
    """Brings features to the longitudes that the file gives its cells; returns how many were moved.

    ERA5 Climate Data writes a file across the 180th meridian with longitudes that run on past 180 (179.75,
    180, 180.25), as Copernicus's own files do, and a file of the whole globe begins half a cell west of
    180 W. Features come from ArcGIS between -180 and 180, so a feature at 178.8 W (-178.8) lies at 181.2 in
    such a file, and without this it had no cell there. Each point by itself, and each path of a polyline or
    ring of a polygon as a whole, is moved one whole turn (360 degrees) east or west when that puts more of
    it over the file's cells. A path or ring is never bent: ArcGIS parts a shape at the meridian when it
    takes the shape to WGS 84 (measured, Pro 3.8), so the pieces on each side move separately. Nothing is
    moved for a file that lies between -180 and 180."""
    if lattice is None or lattice.cols is None:
        return 0
    west, east = lattice.west, lattice.east
    if west >= -180.0 and east <= 180.0:
        return 0
    moved = 0
    for f in features:
        parts, changed = [], False
        for x, y in f.parts:
            x = np.asarray(x, dtype="float64")
            new = x
            if len(x) == 0:
                pass
            elif f.kind == "point":
                new = x.copy()
                for turn in (360.0, -360.0):
                    fits = ((new < west) | (new > east)) & (new + turn >= west) & (new + turn <= east)
                    new[fits] += turn
            else:
                lo, hi = float(np.min(x)), float(np.max(x))

                def over(turn):
                    return min(hi + turn, east) - max(lo + turn, west)

                turn = max((0.0, 360.0, -360.0), key=lambda k: (over(k), k == 0.0))
                if turn:
                    new = x + turn
            if new is not x and not np.array_equal(new, x):
                changed = True
            parts.append((new, y))
        if changed:
            f.parts = parts
            moved += 1
    return moved


NO_CS_WORDS = ("The features have no coordinate system. Their coordinates are within the range of degrees of "
               "longitude and latitude, so they were taken as degrees on WGS 84. If they are not, the values of "
               "this table are those of other places: define the layer's coordinate system (the Define Projection "
               "tool) and run the tool again.")


def read_features(layer, id_field=None, lattice=None, notes=None, cautions=None):
    """(features, kind, words): the layer's features (its selection and definition query are honored) as
    prism_summary.Feature objects in degrees on WGS 84, what they are, and a sentence for the messages. True
    curves become straight pieces a twentieth of a cell long, and long straight sides of projected shapes get
    vertices so that they stay in place when the shape is unprojected (as prism_summary.read_features).
    Features on the other side of the 180th meridian from the longitudes the file gives its cells are brought
    to those longitudes (``to_the_files_side``); ``notes`` (a list) gets a sentence that says so."""
    import arcpy
    import clip_tools
    import wildlife_geom as _wg

    desc = arcpy.Describe(layer)
    shape = str(getattr(desc, "shapeType", "") or "")
    kind = {"Point": "point", "Multipoint": "point", "Polyline": "line", "Polygon": "polygon"}.get(shape)
    if kind is None:
        raise Era5SummaryError("The features must be points, polylines or polygons.")
    sr = getattr(desc, "spatialReference", None)
    known = sr is not None and getattr(sr, "name", "") not in ("", "Unknown")
    wgs84 = arcpy.SpatialReference(4326)
    projected = known and getattr(sr, "type", "") == "Projected"
    cell = lattice.cell if lattice else 0.25
    if projected:
        per_meter = 1.0 / (getattr(sr, "metersPerUnit", 1.0) or 1.0)
        fine = cell * 111320.0 / 20.0 * per_meter
        far = 10000.0 * per_meter
    else:
        fine = cell / 20.0
        far = None
    if id_field:
        # the name as the layer has it: a layer with a join names the field Table.Field, and a script may
        # give either that or the plain name
        import mahalanobis as _mh

        f = _mh.field_of(layer, id_field)
        if f is None:
            raise Era5SummaryError("The features have no field named {}.".format(id_field))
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
            if known and sr.factoryCode != 4326:
                g = clip_tools.project_geometry(g, wgs84)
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
                parts = P._xy(g)
            if not parts:
                empty += 1
                continue
            features.append(P.Feature(oid, ident, kind, parts))
    past_180 = lattice is not None and lattice.cols is not None and (lattice.west < -180.0 or lattice.east > 180.0)
    if not known and features:
        x = np.concatenate([p[0] for f in features[:50] for p in f.parts])
        y = np.concatenate([p[1] for f in features[:50] for p in f.parts])
        # (a file across the 180th meridian has longitudes up to 360, and features may be given so too)
        if not (np.all(np.abs(x) <= (360 if past_180 else 180)) and np.all(np.abs(y) <= 90)):
            raise Era5SummaryError("The features have no coordinate system and their coordinates are not degrees "
                                   "of longitude and latitude. Define their coordinate system first.")
        if cautions is not None:
            cautions.append(NO_CS_WORDS)         # (until 2026-12-25 nothing was said: independent review)
    if not features:
        raise Era5SummaryError("The layer has no features to summarize.")
    moved = to_the_files_side(features, lattice)
    if moved and notes is not None:
        notes.append(
            "The file's longitudes run from {} to {}: {}. {} of the features {} on the other side of the 180th "
            "meridian from those numbers (a feature at 178.8 W is at 181.2 in such a file), and {} matched to the "
            "file's cells there.".format(
                E._num(lattice.west + lattice.cell / 2.0), E._num(lattice.east - lattice.cell / 2.0),
                "its cells lie across the 180th meridian" if lattice.east > 180.0 + lattice.cell
                else "it goes round the whole globe, and its first cell lies across the 180th meridian",
                n0(moved), "lies" if moved == 1 else "lie", "was" if moved == 1 else "were"))
    words = "{} {}{}".format(n0(len(features)), kind, "" if len(features) == 1 else "s")
    if empty:
        words += " ({} with no shape left out)".format(n0(empty))
    return features, kind, words


def output_problem(out_table):
    return P.output_problem(out_table)


def write_table(result, features, out_table, layout=L_LONG, layer=None, id_field=None, messages=None,
                cancelled=None):
    """Creates the table and writes its rows (prism_summary.write_table, with this tool's columns). Returns
    (path, rows written, True when the table is a dBASE file, the fields as written)."""
    import arcpy
    import mahalanobis as _mh

    target = _mh.TableTarget(str(out_table))
    out_table, dbf = target.build, target.is_dbf
    try:
        idp = P._id_plan(layer, id_field, out_table, dbf) if (id_field and layer is not None) else None
    except P.PrismError as e:
        raise Era5SummaryError(str(e))
    result["stat_columns"] = {}
    fields, make, lead = table_plan(result, layout, idp, dbf)
    why = too_wide(len(fields), dbf, layout)
    if why:
        raise Era5SummaryError(why)
    planned = [f[0] for f in fields]
    mine = 1 if idp else None
    # A VARIABLE'S OWN COLUMN KEEPS ITS NAME. A file that holds t2m and also t2m_max and t2m_min (the day's
    # highest and lowest temperature) plans two columns named t2m_max when the highest cell is asked for: the
    # highest cell of t2m, and the variable t2m_max. Named in the order planned, the statistic took the name and
    # the variable became t2m_max_1, without a word, so that the column named t2m_max was NOT the day's highest
    # temperature (independent review, 2026-12-25). The table's own columns and the variables' own take their
    # names first, a statistic's column takes another, and the run says so (stat_renamed). The other name says
    # what the column holds where the table allows the length (t2m_highest_cell, LONG_KEYS); a dBASE table gets
    # t2m_max_1, and so does any table in which even the long name is taken.
    stat = result.get("stat_columns") or {}
    first = [j for j in range(len(fields)) if j != mine and j not in stat]
    later = [j for j in range(len(fields)) if j != mine and j in stat]
    taken = set()
    for i in first + later + ([mine] if idp else []):
        f = fields[i]
        base, k = f[0], 0
        if i in stat and not dbf and f[0].lower() in taken and stat[i][1] in LONG_KEYS:
            base = f[0] = "{}_{}".format(stat[i][0], LONG_KEYS[stat[i][1]])
        while f[0].lower() in taken or f[0].lower() in ("objectid", "oid", "fid"):
            k += 1
            f[0] = "{}_{}".format(base[:8] if dbf else base, k)
        taken.add(f[0].lower())
    result["stat_renamed"] = [(planned[j], fields[j][0], stat[j][0], stat[j][1]) for j in later
                              if fields[j][0] != planned[j]]
    # (the name planned -> the name written: where two columns were planned under one name, the variable's own)
    result["column_names"] = {planned[j]: fields[j][0] for j in later + first}
    result["id_column"] = fields[1][0] if idp else None
    result["id_alias"] = (fields[1][2] or None) if idp else None
    result["id_renamed"] = (planned[1], fields[1][0]) if idp and planned[1] != fields[1][0] else None
    as_text = bool(idp) and idp[1] == "TEXT"
    cut = None
    if as_text and dbf and idp[2]:
        # a dBASE column is sized for the BYTES of the values it copies (prism_summary.dbf_text_length)
        cut = fields[1][3] = P.dbf_text_length(idp[2], [f.ident for f in features])

    def long_number(v):
        return isinstance(v, int) and not isinstance(v, bool) and abs(v) > 2147483647

    exact = []
    if any(f.oid is not None and long_number(int(f.oid)) for f in features):
        fields[0][1] = "DOUBLE"
        exact.append(0)
    if idp and idp[1] == "LONG" and any(long_number(f.ident) for f in features):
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
                ident = P.id_value(feat.ident)
                if as_text and ident is not None and not isinstance(ident, str):
                    ident = str(ident)
                if cut and ident is not None:
                    ident = P.dbf_text(ident, cut)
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
    return target.finish(messages), written, dbf, fields


def _empty_cells_sentence(result):
    """What becomes of a cell that holds no value, in the words that fit the file."""
    tail = " is left out of a feature's mean, and a feature none of whose cells holds a value has none."
    if result.get("dataset") == E.SET_LAND:
        return "ERA5-Land holds no value over the sea: a cell over the sea" + tail
    sea = [c for c, v in result["vars"].items()
           if v.standard_name == "sea_surface_temperature" or "wave" in v.standard_name or v.role == R_WAVE_DIR
           or c in ("mwp", "pp1d", "mpww", "mpts")]
    if sea:
        return ("The sea's temperature and the ocean waves hold no value over land: a cell over land" + tail)
    return "A cell that holds no value" + tail


def how_words(result, kind):
    """Plain sentences on how the numbers were made: for the messages and the metadata."""
    out = []
    if kind == "point":
        out.append("Each point has the value of the cell it lies in." if not result["bilinear"] else
                   "Each point's value is interpolated from the four cells whose centers surround it, each weighted "
                   "by how near its center is (bilinear interpolation); a cell with no value is left out and the "
                   "others count for more.")
    elif kind == "line":
        out.append("Each polyline is summarized by every cell it crosses, each weighted by the length of polyline inside it "
                   "(on the WGS 84 ellipsoid).")
    else:
        out.append("Each polygon is summarized by the cells whose centers lie inside it, each weighted by its true "
                   "area (the cells are squares of latitude and longitude, so they narrow toward the poles). A "
                   "polygon that holds no cell center is summarized by the cells its boundary crosses.")
    out.append(_empty_cells_sentence(result))
    ts, summary = result["time_step"], result["summary"]
    roles = result["roles"]
    if ts == HOURLY and summary == S_EACH and not result["across_years"]:
        out.append("Each row is one of the file's hours, named by its time stamp in UTC. An amount (precipitation, "
                   "say) and a highest value are those of the hour that ends at the stamp, as in the file.")
    elif ts == HOURLY and summary == S_EACH:
        # (until 2026-12-25 this case was given the sentences of the days' clock, which it does not use:
        # independent review)
        out.append("Each row is one hour of the year (March 1, 00:00 UTC, say), averaged across the years. The "
                   "hours are the file's own, named by their time stamps in UTC, and no days' clock is used. An "
                   "amount (precipitation, say) and a highest value are those of the hour that ends at the stamp, "
                   "as in the file.")
    else:
        steps = {HOURLY: "hours", DAILY: "days", MONTHLY: "months"}[ts]
        parts = []
        if any(r == R_SUM for r in roles.values()):
            parts.append("an amount is the total of its {}".format(steps))
        if any(r == R_MEAN for r in roles.values()):
            parts.append("a value of the moment, or a mean, is the average of its {}{}".format(
                steps, ", each month counting for as many days as it has" if ts == MONTHLY else ""))
        if any(r == R_MAX for r in roles.values()):
            parts.append("a highest value (the gust) is the highest of its {}".format(steps))
        if any(r == R_MIN for r in roles.values()):
            parts.append("a lowest value is the lowest of its {}".format(steps))
        if any(_extremes_of_days(result["vars"][c]) for c in result["codes"]):
            parts.append("the day's highest and lowest air temperature are averaged over the days, which is what "
                         "ERA5 Climate Data's own monthly values of them are")
        if parts:
            out.append("Within a period, " + "; ".join(parts) + ". The time steps are combined cell by cell before "
                       "the cells of a feature are.")
        if ts == HOURLY:
            out.append("The file's hours are UTC. The days, and every period made of days, run from midnight to "
                       "midnight of the clock {}{}. An amount and a highest value belong to the hour that ends at "
                       "the file's time stamp, so a day takes the amounts of the hours that end from 01:00 to 24:00 "
                       "of its clock, and the values of the moment from 00:00 to 23:00.".format(
                           clock_words(result["offset"]),
                           " (the local standard time of the file's middle longitude, 15 degrees to the hour, as "
                           "ERA5 Climate Data works it out)" if result.get("chosen_clock") else ""))
        elif ts == DAILY:
            out.append("The days are the file's own, on its clock {}; months, seasons and years are made of those "
                       "days.".format(clock_words(result["offset"])))
        else:
            out.append("The months are the file's own, months of UTC." + months_exception(result))
    if any(r == R_WIND_DIR or r == R_STEADY for r in roles.values()):
        out.append("A wind direction is never an average of degrees: it is the direction the mean eastward and "
                   "northward wind comes from, and the steadiness is the speed of the mean wind "
                   "divided by the mean wind speed, as ERA5 Climate Data works them out from the hours. The mean of "
                   "a file's daily or monthly eastward and northward wind is the mean of their hours, so both are "
                   "what the hours themselves would give.")
    if any(r == R_WAVE_DIR for r in roles.values()):
        out.append("A wave direction is the true mean direction of the time steps' directions, calculated using "
                   "circular statistical methods with each time step weighted by the square of the significant "
                   "height of the same waves: wave energy goes with the square of the "
                   "height, and ECMWF works out the mean direction of a wave spectrum with each part weighted by its "
                   "energy (Bidlot 2020). ERA5 Climate Data makes a day's wave direction from its hours so; from a "
                   "file of days, this tool takes the days as the observations, weighted by the square of the day's "
                   "mean height, which carries ECMWF's weighting over to days and is this tool's own choice.")
    if any(r in DIRECTIONS for r in roles.values()):
        out.append("The spread of a direction is its circular standard deviation, sqrt(-2 ln R) in degrees (Fisher "
                   "1993), where R is the mean resultant length of the directions with their "
                   "weights; the angular deviation, sqrt(2(1 - R)), and other measures follow from R as well. For "
                   "the wind's spread over the hours of a period, R is the steadiness, the hours weighted by their "
                   "speed.")
    if result["across_years"]:
        out.append("Each average is that of the same period across the years, worked out cell by cell. The columns "
                   "whose names end in ylo, yhi and ysd are the feature's lowest value among those years, its "
                   "highest, and the sample standard deviation of its yearly values (none for a single year); for a "
                   "direction, ysd is the circular standard deviation of its yearly directions.")
    return out


# ---------------------------------------------------------------------------
#  charts of the table (as prism_summary's; Jeff's PRISM decision holds: one table format only)
# ---------------------------------------------------------------------------
CHART_SERIES = P.CHART_SERIES
NO_CHART_WIDE = P.NO_CHART_WIDE
NO_CHART_DIRECTION = ("A direction is not charted: its degrees jump from 359 back to 0, so a line would mislead. "
                      "The Polar Plots tool draws directions (the help page says how to give it this table).")


def chart_specs(result, layout=L_LONG, id_column=None, features=None, names=None, id_alias=None, dbf=False):
    """(charts to make of the table, why none), as prism_summary.chart_specs: one chart for each variable but
    the directions."""
    names = names or {}

    def col(name):
        return names.get(name, name)

    if layout != L_LONG:
        return [], NO_CHART_WIDE
    rows, codes, across = result["rows"], result["codes"], result["across_years"]
    codes = [c for c in codes if result["roles"][c] not in DIRECTIONS]
    summary, ts = result["summary"], result["time_step"]
    features = list(features or [])
    n = len(features)
    if not codes:
        return [], NO_CHART_DIRECTION
    if not rows or not n:
        return [], "The table has no rows to chart."
    if not across and len(rows) < 2:
        return [], "The table holds one period for each feature, so there is nothing to chart over time."
    if dbf and any(not np.all(np.isfinite(result["values"][c][k]))
                   for c in codes for k in (("mean", "ylo", "yhi") if across else ("mean",))
                   if k in result["values"][c]):
        return [], ("The table is a dBASE table and holds missing values, which a dBASE table keeps as -999 and a "
                    "chart would draw as data. Write the table to a geodatabase to have charts.")
    if summary == S_EACH:
        unit = {HOURLY: "hour", DAILY: "day", MONTHLY: "month"}[ts]
    else:
        unit = {S_DAY: "day", S_MONTH: "month", S_SEASON: "season", S_YEAR: "calendar year", S_WATER: "water year",
                S_YEAR_FROM: "year", S_OWN: "season", S_ALL: "span"}[summary]
    interval = {"hour": ("HOURS", 1), "day": ("DAYS", 1), "month": ("MONTHS", 1)}.get(unit) or (
        ("MONTHS", 3) if summary == S_SEASON else ("YEARS", 1))
    split, how = None, ""
    if n > 1:
        kinds = len(set(str(f.ident) for f in features)) if id_column else n
        if 1 < kinds <= CHART_SERIES:
            split = id_column if id_column else col("Feat_OID")
            if kinds < n:
                how = " (mean of the features of each {})".format(split)
        else:
            how = " (mean of {} features)".format(n0(n))
    legend = None if split is None else (id_alias or split) if id_column else "Object ID"
    specs = []
    for code in codes:
        v = result["vars"][code]
        mean = col(stat_field(code, "mean", dbf))
        if across:
            first = min(r.first_year for r in rows)
            last = max(r.last_year for r in rows)
            years = "{}".format(first) if first == last else "{} to {}".format(first, last)
            y = [mean] if split else [col(stat_field(code, "ylo", dbf)), mean, col(stat_field(code, "yhi", dbf))]
            specs.append({"kind": "bar", "code": code, "x": col("Period"), "y": y, "split": split, "legend": legend,
                          "aggregation": "MEAN", "sort": [r.label for r in rows],
                          "title": "{}: average {}, {}{}".format(v.name, unit, years, how),
                          "x_title": unit[:1].upper() + unit[1:], "y_title": alias(v)})
        else:
            specs.append({"kind": "line", "code": code, "x": col("Start_Date"), "y": [mean], "split": split,
                          "legend": legend, "aggregation": "MEAN", "interval": interval,
                          "title": "{} by {}{}".format(v.name, unit, how),
                          "x_title": unit[:1].upper() + unit[1:], "y_title": alias(v)})
    return specs, None


build_charts = P.build_charts
open_charts = P.open_charts
open_charts_of = P.open_charts_of
find_table = P.find_table


def stamp_metadata(table, result, source, kind, layer_words, settings, fields=None, messages=None):
    """Title, tags, summary, description, credits, use limitations, and a definition of every column with its
    units (Jeff, 6 December 2026). Never raises: metadata is a courtesy, not the result."""
    try:
        import arcpy

        rows, codes = result["rows"], result["codes"]
        para = lambda head, text: "<p><b>{}</b> {}</p>".format(G.html_text(head), G.html_text(text))    # noqa: E731
        span = ""
        if rows:
            span = "{} to {}".format(rows[0].label, rows[-1].label) if len(rows) > 1 else rows[0].label
        summary = ("{} data for {} ({}): {}, summarized by \"{}\"{}; {} {}. From {}. Written on {} by the {} tool of "
                   "Wildlife and Forestry Tools for ArcGIS Pro.".format(
                       source.dataset or "ERA5", layer_words, settings.get("layer_name") or "features",
                       ", ".join(codes), result["summary"],
                       ", then averaged across the years" if result["across_years"] else "", n0(len(rows)),
                       "period" if len(rows) == 1 else "periods" + (" ({})".format(span) if span else ""),
                       source.words(), datetime.date.today().isoformat(), TOOL))
        items = []
        for f in fields or []:
            items.append("<b>{}</b>: {}".format(G.html_text(f[0]), G.html_text(f[4] if len(f) > 4 else f[2])))
        credit = source.citation or source.source_text or "Copernicus Climate Change Service, Climate Data Store."
        description = (
            "<p>" + G.html_text(
                "A table of {} climate data, made by the {} tool of Wildlife and Forestry Tools from a file of the "
                "ERA5 Climate Data tool. ERA5 and ERA5-Land are reanalyses of the European Centre for Medium-Range "
                "Weather Forecasts (ECMWF) for the Copernicus Climate Change Service: a model's estimates of the "
                "weather, not measurements.".format(source.dataset or "ERA5", TOOL)) + "</p>"
            + para("How the numbers were made.", " ".join(how_words(result, kind)))
            + "<p><b>The columns.</b></p>" + G.html_list(items)
            + para("Values that could not be worked out.", "A feature outside the file's cells, or on cells with no "
                   "value, has no value: NULL in a geodatabase table, an empty cell in comma-separated text (.csv), "
                   "-999 in a dBASE table.")
            + para("The file summarized.", "{}. {}".format(source.words(), source.title))
            + para("How to cite the data.", (source.references if len(source.references) > 60 else "")
                   + " " + credit)
            + "<p><b>References.</b></p>" + G.html_list([G.html_text(FISHER), G.html_text(BIDLOT)]))
        md = arcpy.metadata.Metadata(table)
        md.title = os.path.basename(str(table))
        md.tags = "ERA5, ERA5-Land, Copernicus, climate, reanalysis, summary, Wildlife and Forestry Tools"
        md.summary = summary
        md.description = description
        md.credits = credit
        md.accessConstraints = "<p>" + G.html_text(
            "{} Licence of the data: {}. Neither the European Commission nor ECMWF is responsible for any use that may "
            "be made of the Copernicus information or data it contains.".format(
                "Contains modified Copernicus Climate Change Service information {}.".format(
                    datetime.date.today().year), source.license or "CC-BY 4.0")) + "</p>"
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
                table, entity="A table of {} climate data for the features of {}, made by the {} tool.".format(
                    source.dataset or "ERA5", settings.get("layer_name") or "a layer", TOOL),
                fields=[{"name": f[0], "description": f[4] if len(f) > 4 else f[2]} for f in fields],
                messages=messages)
        except Exception:                                        # noqa: BLE001
            pass


# ---------------------------------------------------------------------------
#  the run
# ---------------------------------------------------------------------------
def run(in_features, era5_data, out_table, **kwargs):
    """See ``_run``. Returns its dict."""
    import arcpy

    try:
        auto = arcpy.env.autoCancelling
    except Exception:                                            # noqa: BLE001
        auto = None
    try:
        if auto is not None:
            arcpy.env.autoCancelling = False
        try:
            return _run(in_features, era5_data, out_table, **kwargs)
        except P.PrismError as e:
            raise Era5SummaryError(str(e))
    finally:
        if auto is not None:
            try:
                arcpy.env.autoCancelling = auto
            except Exception:                                    # noqa: BLE001
                pass


def _run(in_features, era5_data, out_table, id_field=None, variables=None, date_from=None, date_to=None,
         summary=S_EACH, first_month=None, last_month=None, across_years=False, layout=L_LONG,
         point_method=PT_CELL, statistics=None, keep_incomplete=False, day_offset=None, messages=None,
         layer_name=None):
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
        raise Era5SummaryError("\"{}\" is not one of the table formats. They are: {}.".format(
            layout, "; ".join(LAYOUTS)))
    why = output_problem(out_table)
    if why:
        raise Era5SummaryError(why)
    out_table = str(out_table).strip().strip("'\"").rstrip("\\/")
    path, note = data_path(era5_data)
    if note:
        say(note)
    step(0, "Looking at the ERA5 file")
    source = Era5File(path)
    try:
        say("ERA5 file: {}.".format(source.words()))
        for code, why_not in source.refused:
            say("{} is in the file but cannot be summarized: {}.".format(code, why_not))
        other = source.companion()
        if other:
            say("{} beside it holds the {} of the same run, on cells of {}: summarize it in a run of its own.".format(
                other, "ocean waves" if not source.path.lower().endswith(E.WAVES_SUFFIX + ".nc") else
                "other variables", "their own"))
        step(0, "Reading the features")
        side_notes, cautions = [], []
        features, kind, words = read_features(in_features, id_field, source.lattice, side_notes, cautions)
        say("Features: {}{}.".format(words, " of " + layer_name if layer_name else ""))
        for note in side_notes:
            say(note)
        for note in cautions:
            warn(note)
        if kind != "point" and point_method == PT_BILINEAR:
            point_method = PT_CELL
        stats = list(statistics or [])
        if stats and (kind == "point" or layout == L_WIDE):
            warn("The statistics of a feature's cells are for polylines and polygons, in the table format with a row for "
                 "each feature and period. They were left out.")
            stats = []
        dbf = _mh.is_dbf_table(str(out_table))
        if id_field:
            try:
                P._id_plan(in_features, id_field, out_table, dbf)
            except P.PrismError as e:
                raise Era5SummaryError(str(e))
        rows_each, n_steps, _left = estimate(source, variables, date_from, date_to, summary, first_month,
                                             last_month, across_years, keep_incomplete, day_offset)
        if layout in (L_WIDE, L_LONG):
            # before the work: a table of too many columns (the format with a row for each feature and period
            # has a value, the statistics asked for and two counts of time steps for every variable)
            codes, _dropped = codes_for(source, variables, summary)
            roles = {c: source.vars[c].role for c in codes}
            asked = [STAT_KEYS[s] for s in stats if s in STAT_KEYS] if layout == L_LONG else []
            kf = {c: keys_of(roles[c], asked, across_years, time_spread_given(source, roles[c], summary))
                  for c in codes}
            extra = 0
            if layout == L_LONG:
                extra = ((1 if ST_COUNT in stats else 0)
                         + (1 if source.time_step == HOURLY and summary == S_EACH and not across_years else 0)
                         + (1 if source.prelim is not None and not across_years else 0))
            why = too_wide(columns_needed(rows_each, kf, layout, bool(id_field), across_years, extra), dbf, layout)
            if why:
                raise Era5SummaryError(why)
        result = summarize(source, features, variables, date_from, date_to, summary, first_month, last_month,
                           across_years, point_method, stats, keep_incomplete, day_offset, say, warn, step, cancelled)
        if source.time_step == HOURLY and summary != S_EACH:
            say("The days' clock: {}{}.".format(
                clock_words(result["offset"]), ", the local standard time of the file's middle longitude"
                if result["chosen_clock"] else ""))
        if summary == S_EACH and not across_years:
            absent = steps_absent(result["rows"], source.time_step)
            if absent:
                warn("The file lacks {} of the time steps between the first and the last one used. A time step "
                     "that is not in the file has no row in the table.".format(n0(absent)))
        for code in result["codes"]:
            gone = result["left_out"].get(code) or []
            if gone:
                warn("{}: {} period(s) lack some of their time steps and were left out: {}{}. Check \"Keep periods "
                     "that lack some of their time steps\" to have them.".format(
                         code, n0(len(gone)), ", ".join(gone[:6]), " ..." if len(gone) > 6 else ""))
        for code in result["codes"]:
            short = result["partial"].get(code) or []
            if short and summary == S_ALL:
                label, have, should = short[0]
                warn("{}: the span {} lacks {} of its {} time steps. Its row is made of the {} that are there.".format(
                    code, label, n0(should - have), n0(should), n0(have)))
            elif short and across_years:
                warn("{}: {} period(s) that lack some of their time steps went into the averages across the years: "
                     "{}{}.".format(code, n0(len(short)), ", ".join(s[0] for s in short[:6]),
                                    " ..." if len(short) > 6 else ""))
            elif short:
                warn("{}: {} period(s) lack some of their time steps and were kept, summarized from the time steps "
                     "they have: {}{}.".format(code, n0(len(short)), ", ".join(s[0] for s in short[:6]),
                                              " ..." if len(short) > 6 else ""))
            few = result["years_of"].get(code)
            if few:
                text = ("{}: its averages across the years are of {} year(s), {} to {}, which are not all the years "
                        "that the variables have together.".format(
                            code, n0(few[0]) if few[0] == few[1] else "{} to {}".format(n0(few[0]), n0(few[1])),
                            few[2], few[3]))
                if few[4]:
                    text += " It has no value for {} of the {} periods.".format(n0(few[4]), n0(len(result["rows"])))
                warn(text)
        for code in result.get("no_steps") or []:
            warn("{}: the file holds no time step of it in the dates asked for, so its columns are empty.".format(code))
        outside = int(np.sum(result["no_values"]))
        n_feat = len(features)
        none_at_all = set(features[i].oid for i in range(n_feat) if result["no_values"][i])
        for code in result["codes"]:
            # the features that have values of other variables and none of this one (the sea's temperature on
            # land, say); those with none at all are said once, below
            ids = [i for i in (result["no_value"].get(code) or []) if i not in none_at_all]
            if ids:
                warn("{}: {} feature(s) have no value, because none of their cells holds one{}: object ID(s) "
                     "{}{}.{}".format(code, n0(len(ids)), _no_value_why(source, code),
                                      ", ".join(str(i) for i in ids[:8]), " ..." if len(ids) > 8 else "",
                                      _no_value_hint(kind, point_method)))
        for line in gap_words(result):
            warn(line)
        for line in partly_empty_words(result, features):
            warn(line)
        if outside:
            ids = [features[i].oid for i in range(n_feat) if result["no_values"][i]]
            warn("{} feature(s) have no values at all: they lie outside the file's cells, or on cells that hold no "
                 "value{}{}: object ID(s) {}{}.{}".format(
                     n0(outside), _no_value_why(source, None),
                     ", or on cells that lack a value in some time steps of every period (see the warning before "
                     "this one)" if any((result.get("gaps") or {}).values()) else "",
                     ", ".join(str(i) for i in ids[:8]), " ..." if len(ids) > 8 else "",
                     # the hint is for a point on a cell without a value, not for one outside the file's cells
                     # (independent review, 2026-12-25)
                     _no_value_hint(kind, point_method) if any(
                         result["no_values"][i] and not reaches_beyond(features[i], source.lattice)
                         for i in range(n_feat)) else ""))
        for line in (P.edge_words(result, features, "the file's cells"), beyond_words(result, features)):
            if line:
                warn(line)
        touched = int(np.sum(result["touched"] & ~result["no_values"]))
        if touched:
            say("{} polygon(s) hold no cell center and were summarized by the cells their boundaries cross.".format(
                n0(touched)))
        if result.get("prelim_known") and not across_years and any((r.prelim or 0) > 0 for r in result["rows"]):
            if layout == L_LONG:
                warn("Some periods hold values that Copernicus marks as preliminary (ERA5T): the column N_Prelim "
                     "counts them. Copernicus may still replace them with final values.")
            else:
                # (a table with a row for each feature has no column N_Prelim, and the warning named one:
                # seen 9 December 2026)
                warn("Some periods hold values that Copernicus marks as preliminary (ERA5T). Copernicus may still "
                     "replace them with final values. The table format with a row for each feature and period "
                     "counts them, in its column N_Prelim.")
        settings = {"layout": layout, "layer_name": layer_name}
        table, written, dbf, fields = write_table(result, features, out_table, layout, in_features, id_field,
                                                  messages, cancelled)
        if result.get("id_renamed"):
            say("The field {} is named {} in the table, because the table has a column of its own named {}.".format(
                result["id_renamed"][0], result["id_renamed"][1], result["id_renamed"][0]))
        for line in stat_renamed_words(result):
            warn(line)
        for line in how_words(result, kind):
            say(line)
        # (the count was that of the grids read, a variable at a time step, under the words "time step(s) of
        # the file": 240 for 30 days of eight variables; and a reading that took a third of a second was said
        # to take "0 seconds". Seen in Jeff's run of 9 December 2026.)
        say("Wrote {}: {} row(s), {} for each of {} feature(s), from {} time step(s) of the file, read in {}.".format(
            table, n0(written), n0(len(result["rows"])) if layout == L_LONG else "one", n0(n_feat),
            n0(result["steps_read"]),
            "less than a second" if result["seconds"] < 1 else G.span(result["seconds"])))
        if _mh.index_sentence(result.get("indexed")):
            say(_mh.index_sentence(result.get("indexed")))
        if result.get("not_indexed"):
            say(result["not_indexed"])
        if dbf:
            say("A dBASE table cannot hold NULL, so a value that could not be worked out is -999.")
        say("The table's metadata defines every column, with its units, and says how to cite the data.")
        stamp_metadata(table, result, source, kind, words, settings, fields, messages)
        result["charts"], result["no_charts"] = chart_specs(
            result, layout, result.get("id_column"), features, result.get("column_names"), result.get("id_alias"),
            dbf)
        result["table"] = table
        result["written"] = written
        result["features"] = n_feat
        result["fields"] = fields
        return result
    finally:
        source.close()


def stat_renamed_words(result):
    """The warnings for statistics' columns that could not have the names the help gives them, because the file
    holds a variable of that name."""
    out = []
    for planned, written, code, key in result.get("stat_renamed") or []:
        v = result["vars"][code]
        out.append("The column {0} holds the variable {0}, which the file has. The {1} of {2} ({3}) is in the "
                   "column {4}.".format(planned, key_words(v, key, _csd_step_word(result, code)), code, v.name,
                                        written))
    return out


def beyond_words(result, features):
    """The warning for features that lie partly beyond the file's cells, or None. A point feature that is beyond
    them only by points that were interpolated at the edge is told of by ``prism_summary.edge_words`` instead."""
    beyond = result.get("beyond")
    if beyond is None:
        return None
    only = result.get("edge_only")
    ids = [features[i].oid for i in range(len(features)) if beyond[i] and not result["no_values"][i]
           and not (only is not None and only[i])]
    if not ids:
        return None
    return ("{} feature(s) reach beyond the area that the file's cells cover, and are summarized from the part of "
            "them that the file covers: object ID(s) {}{}. Their values are not those of the whole features. Download "
            "a file that covers them to have those.".format(
                n0(len(ids)), ", ".join(str(i) for i in ids[:8]), " ..." if len(ids) > 8 else ""))


def partly_empty_words(result, features):
    """The warnings for features that have a value in some periods and none in others, where the warning of
    ``gap_words`` does not already tell of it: cells of the file that hold a value at some time steps only
    (the sea's temperature beside sea ice, say). Only a feature with no value AT ALL was spoken of (tracker
    entry 78; Summarize PRISM Data got the same warning on 25 December 2026). A period in which NO feature
    has a value is not counted: the variable has no time step there, and other warnings tell of that."""
    out = []
    for code in result["codes"]:
        if (result.get("gaps") or {}).get(code):
            continue
        ok = np.isfinite(np.asarray(result["values"][code]["mean"], dtype="float64"))
        if ok.ndim != 2 or not ok.size:
            continue
        cols = ok.any(axis=0)
        holes = (~ok[:, cols]).sum(axis=1)
        partly = np.nonzero(ok.any(axis=1) & (holes > 0))[0]
        if not len(partly):
            continue
        ids = [features[i].oid for i in partly]
        out.append("{}: {} feature(s) have a value in some periods and none in others ({} empty value(s) in "
                   "all): object ID(s) {}{}. In those periods the file holds no value at the feature's "
                   "cells.".format(code, n0(len(ids)), n0(int(holes[partly].sum())),
                                   ", ".join(str(i) for i in ids[:8]), " ..." if len(ids) > 8 else ""))
    return out


def gap_words(result):
    """The warnings for cells that have a value in some time steps of a period and none in others."""
    out = []
    for code in result["codes"]:
        gaps = (result.get("gaps") or {}).get(code) or []
        if not gaps:
            continue
        empty = [g[0] for g in gaps if g[2]]
        text = ("{}: in {} period(s) some of the cells have a value in some time steps and none in others. A cell "
                "is left out of a period when it lacks a value in any of the period's time steps, so in those "
                "periods a feature is summarized from the cells that are left, and has no value when none is "
                "left: {}{}.".format(code, n0(len(gaps)), ", ".join(g[0] for g in gaps[:6]),
                                     " ..." if len(gaps) > 6 else ""))
        if empty:
            text += " In {} of them no cell is left, so every feature is empty: {}{}.".format(
                n0(len(empty)), ", ".join(empty[:6]), " ..." if len(empty) > 6 else "")
        # (Jeff, 2026-12-25: an empty time step is what ERA5 gave, and is never counted as a lacking one)
        text += (" These time steps are in the file and hold no value there, so they are not missing time steps: "
                 "N_Steps counts them, and \"Keep periods that lack some of their time steps\" does not apply to "
                 "them. A table with a row for each time step shows which ones are empty.")
        out.append(text)
    return out


def _no_value_why(source, code):
    v = source.vars.get(code) if code is not None else None
    if v is not None:
        sea = v.standard_name == "sea_surface_temperature" or v.role == R_WAVE_DIR or "wave" in v.standard_name
        if sea:
            return " (it has values over the sea only)"
    if source.dataset == E.SET_LAND:
        return " (ERA5-Land holds no value over the sea)"
    return ""


def _no_value_hint(kind, point_method):
    if kind == "point" and point_method != PT_BILINEAR:
        return (" Interpolation from the four nearest cells (bilinear) takes a point's value from the neighboring "
                "cells that hold one.")
    return ""
