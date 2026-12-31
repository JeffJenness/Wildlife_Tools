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

"""A stand-in for the four servers Gridded Wind Data reads (NASA POWER's
data store in Amazon S3, the NetCDF Subset Service of gridMET's server, and
NOAA's two ERDDAP servers), for gridded_wind_test.py. Nothing here touches a
real server.

The files it sends have the form the real files had on 29 December 2026
(dimension and variable names, types, packing, fill values, the order of the
latitudes, the stamps of the time axis; the real samples are described in
the memory note wind-data-sources-research), and it refuses what the real
servers were seen to refuse: a moment past the end of an ERDDAP time axis, a
span of gridMET that lies wholly past its record. Like ERDDAP, it answers a
moment that lies between two of its time steps with the NEAREST step.

NASA POWER's store is the three sets of data the tool reads, arranged as the
real ones were that day (Zarr, version 2: the same paths, shapes, parts,
packing and attributes), with its list of the newest days. A day of the
GEOS-IT set holds ANOTHER wind than the same day of the MERRA-2 set, so that
a test sees which of the two a day was read from.

The wind is made up: ``raw_wind`` gives u, v and the mean speed of any cell
at any moment, so a test knows beforehand what every cell of the output must
hold (``expect``).
"""
import calendar
import collections
import datetime
import hashlib
import json
import os
import re
import struct
import tempfile
import threading
import time
import urllib.parse

import netCDF4
import numcodecs
import numpy as np

EPOCH_1970 = datetime.datetime(1970, 1, 1)
EPOCH_1900 = datetime.date(1900, 1, 1)


# ---------------------------------------------------------------------------
#  the made-up wind
# ---------------------------------------------------------------------------
def n_of(key):
    """A whole number for a moment: a date, or a (year, month) pair."""
    return (key[0] * 12 + key[1]) if isinstance(key, tuple) else key.toordinal()


def raw_wind(key, lats, lons):
    """(u, v, mean speed) of the cells at ``lats`` x ``lons`` at a moment. The same at a longitude and at that
    longitude plus 360. The mean speed is never below the length of (u, v)."""
    n = n_of(key) % 1000
    la = np.asarray(lats, dtype="f8")[:, None]
    lo = np.asarray(lons, dtype="f8")[None, :]
    u = 4.0 * np.sin(np.radians(lo) + 0.3 * n) + 0.05 * la
    v = 3.0 * np.cos(np.radians(2.0 * la) + 0.2 * n) + 0.0 * lo
    s = np.hypot(u, v) * (1.0 + 0.25 * (0.5 + 0.5 * np.sin(0.1 * n + np.radians(lo)))) + 0.01
    return u, v, s


def raw_wind_many(keys, lats, lons):
    """``raw_wind`` for many moments at once: three arrays (moments, latitudes, longitudes)."""
    n = np.array([n_of(k) % 1000 for k in keys], dtype="f8")[:, None, None]
    la = np.asarray(lats, dtype="f8")[None, :, None]
    lo = np.asarray(lons, dtype="f8")[None, None, :]
    u = 4.0 * np.sin(np.radians(lo) + 0.3 * n) + 0.05 * la
    v = 3.0 * np.cos(np.radians(2.0 * la) + 0.2 * n) + 0.0 * lo
    s = np.hypot(u, v) * (1.0 + 0.25 * (0.5 + 0.5 * np.sin(0.1 * n + np.radians(lo)))) + 0.01
    return u, v, s


def power_wind(model, u, v, s):
    """(u, v, mean speed) as one of NASA POWER's sets holds them: two decimals, and in the GEOS-IT set another
    wind than MERRA-2 has for the same day (its speed still no lower than the length of its vector)."""
    if model == "geosit":
        u, v, s = u + 1.0, v - 1.0, s + 2.0
    return np.round(u, 2), np.round(v, 2), np.round(s, 2)


def gaps(key, lats, lons):
    """True where a satellite did not measure a cell at a moment."""
    n = n_of(key)
    lo = np.round((np.asarray(lons, dtype="f8")[None, :] % 360.0) * 8.0).astype("i8")
    la = np.round(np.asarray(lats, dtype="f8")[:, None] * 8.0).astype("i8")
    return (n + lo + 2 * la) % 7 == 0


def gridmet_values(day, lats, lons):
    """(speed, direction) of gridMET's cells on a day, as its file holds them: tenths of a metre a second and
    whole degrees."""
    u, v, s = raw_wind(day, lats, lons)
    speed = np.round(s, 1)
    th = np.round(np.degrees(np.arctan2(-u, -v)) % 360.0)
    th = np.where(th >= 360.0, 0.0, th)
    return speed, th


def from_uv(u, v, s, steady):
    out = {"u10": u, "v10": v, "ws10": s}
    vec = np.hypot(u, v)
    wd = np.degrees(np.arctan2(-u, -v)) % 360.0
    wd = np.where(wd >= 360.0, 0.0, wd)
    out["wd10"] = np.where(vec < 1e-6, np.nan, wd)
    if steady:
        with np.errstate(invalid="ignore", divide="ignore"):
            out["steady10"] = np.where(s > 1e-6, np.minimum(1.0, vec / s), np.nan)
    return out


def expect(fake, source_key, time_step, step_start, step_end, lats, lons, steady):
    """What the output must hold for one time step: {code: array (rows, columns)}, NaN where there is no
    value. ``step_start`` and ``step_end`` are the dates of its time_bnds."""
    one = datetime.timedelta(days=1)
    if source_key == "gridmet":
        if time_step == "Daily":
            if step_start > fake.gridmet_last:
                return {c: np.full((len(lats), len(lons)), np.nan) for c in ("u10", "v10", "ws10", "wd10")}
            s, th = gridmet_values(step_start, lats, lons)
            return from_uv(-s * np.sin(np.radians(th)), -s * np.cos(np.radians(th)), s, False)
        days = [step_start + i * one for i in range((step_end - step_start).days)]
        if days[-1] > fake.gridmet_last:
            return {c: np.full((len(lats), len(lons)), np.nan) for c in ("u10", "v10", "ws10", "wd10", "steady10")}
        us, vs, ss = [], [], []
        for d in days:
            s, th = gridmet_values(d, lats, lons)
            us.append(-s * np.sin(np.radians(th)))
            vs.append(-s * np.cos(np.radians(th)))
            ss.append(s)
        return from_uv(np.mean(us, axis=0), np.mean(vs, axis=0), np.mean(ss, axis=0), True)
    if time_step == "Monthly":
        key = (step_start.year, step_start.month)
    elif time_step == "3-day":
        key = step_start + one
    else:
        key = step_start
    if source_key == "metop-c":
        # the wind of a cell is the wind at the place NOAA's own axis gives it, a hair off the round number
        lats = QC["lat"][[int(np.argmin(np.abs(QC["lat"] - v))) for v in lats]]
        lons = QC["lon"][[int(np.argmin(np.abs(QC["lon"] - ((v + 180.0) % 360.0 - 180.0)))) for v in lons]]
    u, v, s = raw_wind(key, lats, lons)
    if source_key != "power":
        u, v, s = u.astype("f4").astype("f8"), v.astype("f4").astype("f8"), s.astype("f4").astype("f8")
    nothing = np.zeros(u.shape, dtype=bool)
    if source_key == "power":
        model = fake.power_model(key)
        if model is None or fake.power_absent:
            nothing[:] = True
        else:
            u, v, s = power_wind(model, u, v, s)
    elif source_key == "blended":
        nothing |= fake.land(lats, lons)
        if key in fake.absent.get(SETS_OF[source_key][time_step][0], ()):
            nothing[:] = True
    else:
        nothing |= gaps(key, lats, lons) | fake.land(lats, lons)
        dataset = SETS_OF[source_key][time_step][0]
        if key in fake.absent.get(dataset, ()):
            nothing[:] = True
    u, v, s = (np.where(nothing, np.nan, x) for x in (u, v, s))
    return from_uv(u, v, s, steady)


# ---------------------------------------------------------------------------
#  NOAA's datasets
# ---------------------------------------------------------------------------
D = datetime.date


def _axis(first, step, count):
    return np.array([first + i * step for i in range(count)], dtype="f8")


QS = dict(lat=_axis(-75.0, 0.125, 1201), lon=_axis(0.0, 0.125, 2881), height="altitude", kind="f4",
          fill=-9999999.0, first=D(1999, 7, 21), last=D(2009, 11, 21), hour=12)
QA = dict(lat=_axis(-75.0, 0.25, 601), lon=_axis(0.0, 0.25, 1441), height="altitude", kind="f4",
          fill=-9999999.0, first=D(2009, 10, 3), last=D(2022, 10, 24), hour=12)
# the real axes: 0.333333 degree steps from 89.833333 N southward and from 179.833333 W eastward
QC = dict(lat=_axis(89.833333, -0.333333, 540), lon=_axis(-179.833333, 0.333333, 1080), height="altitude",
          kind="f8", fill=-9999.0, first=D(2021, 9, 3), last=D(2026, 12, 28), hour=12)
BL = dict(lat=_axis(-89.75, 0.25, 719), lon=_axis(0.0, 0.25, 1440), height="zlev", kind="f4", fill=-9999.0,
          first=D(1987, 7, 9), last=D(2026, 11, 30), hour=0)


# NASA POWER's own cells, and the three sets of its store that the tool reads, as they were arranged on 29
# December 2026: the first moment of the time axis, its length, and how many places of time, rows and columns one
# object holds.
POWER_LATS = np.arange(361) * 0.5 - 90.0
POWER_LONS = np.arange(576) * 0.625 - 180.0
POWER_STORES = {
    "merra2/temporal/power_merra2_daily_temporal_lst.zarr":
        dict(model="merra2", monthly=False, first=D(1980, 12, 31), length=17898, chunks=(5844, 15, 15)),
    "geosit/temporal/power_geosit_daily_temporal_lst.zarr":
        dict(model="geosit", monthly=False, first=D(2019, 12, 31), length=3654, chunks=(1473, 15, 15)),
    "merra2/temporal/power_merra2_monthly_temporal_lst.zarr":
        dict(model="merra2", monthly=True, first=(1981, 1), length=588, chunks=(588, 30, 30)),
}


def _sets(base, names, per):
    return dict(base, names=names, per=per)


DATASETS = {
    "erdQSwind1day": _sets(QS, {"x_wind": "u", "y_wind": "v"}, "day"),
    "erdQSwind3day": _sets(QS, {"x_wind": "u", "y_wind": "v"}, "day"),
    "erdQSwindmday": _sets(QS, {"x_wind": "u", "y_wind": "v"}, "month"),
    "erdQSdivmod1day": _sets(QS, {"mod": "s", "divw": "u"}, "day"),
    "erdQSdivmod3day": _sets(QS, {"mod": "s", "divw": "u"}, "day"),
    "erdQSdivmodmday": _sets(QS, {"mod": "s", "divw": "u"}, "month"),
    "erdQAwind1day": _sets(QA, {"x_wind": "u", "y_wind": "v"}, "day"),
    "erdQAwind3day": _sets(QA, {"x_wind": "u", "y_wind": "v"}, "day"),
    "erdQAwindmday": _sets(QA, {"x_wind": "u", "y_wind": "v"}, "month"),
    "erdQAdivmod1day": _sets(QA, {"mod": "s", "divw": "u"}, "day"),
    "erdQAdivmod3day": _sets(QA, {"mod": "s", "divw": "u"}, "day"),
    "erdQAdivmodmday": _sets(QA, {"mod": "s", "divw": "u"}, "month"),
    "erdQCwindproducts1day": _sets(QC, {"wind_u": "u", "wind_v": "v", "wind_speed": "s"}, "day"),
    "erdQCwindproducts3day": _sets(QC, {"wind_u": "u", "wind_v": "v", "wind_speed": "s"}, "day"),
    "erdQCwindproductsMonthly": _sets(QC, {"wind_u": "u", "wind_v": "v", "wind_speed": "s"}, "month"),
    "noaacwBlendedWindsDaily": _sets(BL, {"u_wind": "u", "v_wind": "v", "windspeed": "s"}, "day"),
    "noaacwBlendedWindsMonthly": _sets(BL, {"u_wind": "u", "v_wind": "v", "windspeed": "s"}, "month"),
}
SETS_OF = {
    "quikscat": {"Daily": ("erdQSwind1day", "erdQSdivmod1day"), "3-day": ("erdQSwind3day", "erdQSdivmod3day"),
                 "Monthly": ("erdQSwindmday", "erdQSdivmodmday")},
    "metop-a": {"Daily": ("erdQAwind1day", "erdQAdivmod1day"), "3-day": ("erdQAwind3day", "erdQAdivmod3day"),
                "Monthly": ("erdQAwindmday", "erdQAdivmodmday")},
    "metop-c": {"Daily": ("erdQCwindproducts1day",), "3-day": ("erdQCwindproducts3day",),
                "Monthly": ("erdQCwindproductsMonthly",)},
    "blended": {"Daily": ("noaacwBlendedWindsDaily",), "Monthly": ("noaacwBlendedWindsMonthly",)},
}
LICENCE = "The data may be used and redistributed for free but is not intended for legal use (a stand-in)."
# NOAA's own words in its two Blended Sea Winds datasets, as they were read on 29 December 2026
LICENCE_BLENDED = "These data are publically available for use with citation of this data source."


def month_stamp(year, month):
    """The moment NOAA stamps a month with: its middle."""
    days = calendar.monthrange(year, month)[1]
    return datetime.datetime(year, month, 1) + datetime.timedelta(days=days / 2.0)


def _seconds(when):
    return (when - EPOCH_1970).total_seconds()


def _nc_bytes(write, form):
    """The bytes of a netCDF file that ``write(dataset)`` fills."""
    folder = tempfile.mkdtemp(prefix="wind_stand_in_")
    path = os.path.join(folder, "answer.nc")
    try:
        ds = netCDF4.Dataset(path, "w", format=form)
        try:
            write(ds)
        finally:
            ds.close()
        with open(path, "rb") as f:
            return f.read()
    finally:
        try:
            os.remove(path)
            os.rmdir(folder)
        except OSError:
            pass


_RANGE = r"\[\((.*?)\):1:\((.*?)\)\]"
_VARIABLE = re.compile(r"(\w+)" + _RANGE * 4)


_PACK = threading.Lock()


def one_thread(codec, values):
    """``values`` packed with Blosc by ONE thread, whichever thread asks: the blocks of the object then lie in
    their order, as those of the real store's objects do. (numcodecs packs with several threads when it is
    called from the main thread, and the blocks then lie in the order the threads finished.)"""
    with _PACK:
        was = numcodecs.blosc.use_threads
        numcodecs.blosc.use_threads = False
        try:
            return bytes(codec.encode(values))
        finally:
            numcodecs.blosc.use_threads = was


def swapped(body):
    """The same object with its first two blocks in the other order, as Blosc may write them when it packs with
    several threads. Its table says where each block is, so it unpacks to the same values."""
    unpacked, block, _length = struct.unpack("<III", body[4:16])
    count = -(-unpacked // block)
    starts = list(struct.unpack("<%dI" % count, body[16:16 + 4 * count]))
    lead = 16 + 4 * count
    first, second = body[starts[0]:starts[1]], body[starts[1]:starts[2]]
    table = [lead + len(second), lead] + starts[2:]
    return body[:16] + struct.pack("<%dI" % count, *table) + second + first + body[starts[2]:]


class Fake(object):
    """The four servers. ``addresses(web)`` gives what to point the engine at; ``serve(web)`` adds the rules
    that answer everything, after any rule a test has added to make something fail."""

    def __init__(self):
        self.absent = {}                         # {dataset: set of moments its time axis does not hold}
        self.licence = {}                        # {dataset: other words on its use than NOAA's of today}
        self.land = lambda lats, lons: np.zeros((len(lats), len(lons)), dtype=bool)
        self.power_last = D(2026, 12, 26)        # the newest day NASA POWER has (from its GEOS-IT set)
        self.merra_last = D(2026, 11, 30)        # the newest day of its MERRA-2 set
        self.gridmet_last = D(2026, 12, 27)
        self.wrong_units = False                 # NASA POWER's store holds its wind in knots
        self.newest_form = "good"                # NASA POWER's list of its newest days: or "not json", "no merra2"
        self.power_twist = None                  # (path of a set, its description) -> None: changes the description
        self.power_lat_shift = 0.0               # degrees by which the latitudes of NASA POWER's sets are off
        self.power_absent = False                # the store has none of the objects of the wind (404)
        self.slow = 0.0                          # seconds NASA POWER's store takes over each answer
        # A request for a range of an object's bytes, as Amazon S3 answered on 29 December 2026: HTTP 206 with
        # Content-Range and the object's ETag; HTTP 412 where If-Match names another ETag; one range a request.
        self.power_ranges = True                 # False: the store takes no notice of a range and sends the whole
        self.power_etag = True                   # False: the store names no ETag
        self.power_rewrite = False               # True: an object is written again after its first bytes were read
        self.power_range_off = 0                 # bytes by which the part that is sent is off what was asked
        self.power_one_block = False             # True: an object is packed as ONE block, which has no parts
        self.power_any_order = False             # True: an object's blocks do not lie in their order (see swapped)
        self.power_ranged = []                   # (object, the Range asked for, the If-Match sent, the status)
        self._written = {}                       # {object: how often it was written again}
        self.most_together = 0                   # the most requests NASA POWER's store had on its hands at once
        self._now, self._gate = 0, threading.Lock()
        self._objects = collections.OrderedDict()
        self.shift = 0.0                         # degrees by which the cells of an ERDDAP answer are off
        self.short = False                       # an ERDDAP answer lacks its east-most column
        self.info_form = "good"                  # or "no time", "not json"

    def power_month_held(self, key):
        """NASA POWER has a month when the month is over (seen 29 December 2026: through November), and it
        has its months from MERRA-2 only."""
        return D(key[0], key[1], calendar.monthrange(key[0], key[1])[1]) <= self.merra_last

    def power_model(self, key):
        """The set a run must take a moment from ("merra2" or "geosit"), or None for one NASA POWER does not
        hold yet."""
        if isinstance(key, tuple):
            return "merra2" if self.power_month_held(key) else None
        return "merra2" if key <= self.merra_last else ("geosit" if key <= self.power_last else None)

    def addresses(self, web):
        return {"POWER_S3": web.url + "s3", "GRIDMET_NCSS": web.url + "thredds/ncss",
                "ERDDAP_NOAA": web.url + "noaa/erddap", "ERDDAP_PFEG": web.url + "pfeg/erddap"}

    def serve(self, web):
        web.answer(re.compile(r"/erddap/info/"), handler=self.info)
        web.answer(re.compile(r"/erddap/griddap/"), handler=self.griddap)
        web.answer("/s3/", handler=self.power)
        web.answer("/thredds/ncss/", handler=self.gridmet)

    # ---- ERDDAP ------------------------------------------------------------------------------------------
    def moments(self, dataset):
        """The time axis of a dataset: [(moment key, datetime)]."""
        d = DATASETS[dataset]
        gone = self.absent.get(dataset, ())
        out = []
        if d["per"] == "month":
            y, m = d["first"].year, d["first"].month
            while (y, m) <= (d["last"].year, d["last"].month):
                if (y, m) not in gone:
                    out.append(((y, m), month_stamp(y, m)))
                y, m = (y + (m == 12), m % 12 + 1)
            return out
        day = d["first"]
        while day <= d["last"]:
            if day not in gone:
                out.append((day, datetime.datetime(day.year, day.month, day.day, d["hour"])))
            day += datetime.timedelta(days=1)
        return out

    def info(self, req):
        dataset = req.path.rstrip("/").split("/")[-2]
        if dataset not in DATASETS:
            return 404, {}, 'Error {\n    code=404;\n    message="Not Found: Currently unknown datasetID=%s";\n}' % dataset
        if self.info_form == "not json":
            return 200, {"Content-Type": "text/html"}, "<html><body>Down for maintenance</body></html>"
        axis = self.moments(dataset)
        rows = [["attribute", "NC_GLOBAL", "title", "String", "Wind, a stand-in for " + dataset],
                ["attribute", "NC_GLOBAL", "license", "String", self.licence.get(
                    dataset, LICENCE_BLENDED if dataset.startswith("noaacwBlended") else LICENCE)],
                ["attribute", "NC_GLOBAL", "references", "String", "https://example.invalid/reference"],
                ["attribute", "NC_GLOBAL", "acknowledgement", "String", "NOAA NESDIS COASTWATCH (a stand-in)"],
                ["dimension", "time", "", "double", "nValues=%d, evenlySpaced=false" % len(axis)]]
        if self.info_form != "no time":
            rows.append(["attribute", "time", "actual_range", "double",
                         "%.7E, %.7E" % (_seconds(axis[0][1]), _seconds(axis[-1][1]))])
        return {"table": {"columnNames": ["Row Type", "Variable Name", "Attribute Name", "Data Type", "Value"],
                          "columnTypes": ["String"] * 5, "rows": rows}}

    @staticmethod
    def _error(code, text):
        return code, {"Content-Type": "text/plain"}, 'Error {\n    code=%d;\n    message="%s";\n}\n' % (code, text)

    def griddap(self, req):
        dataset = req.path.rstrip("/").split("/")[-1]
        if not dataset.endswith(".nc") or dataset[:-3] not in DATASETS:
            return self._error(404, "Not Found: Currently unknown datasetID=" + dataset)
        d = DATASETS[dataset[:-3]]
        query = urllib.parse.unquote(req.query_text)
        asked = _VARIABLE.findall(query)
        if not asked or ",".join(m[0] + "".join("[(%s):1:(%s)]" % (m[i], m[i + 1]) for i in (1, 3, 5, 7))
                                 for m in asked) != query:
            return self._error(400, "Bad Request: Query error: the query is not one this stand-in reads: " + query)
        if len(set(m[1:] for m in asked)) != 1:
            return self._error(400, "Bad Request: Query error: the variables have different ranges")
        t0, t1, h0, h1, y0, y1, x0, x1 = asked[0][1:]
        for name in [m[0] for m in asked]:
            if name not in d["names"]:
                return self._error(400, "Bad Request: Query error: Unrecognized variable=" + name)
        axis = self.moments(dataset[:-3])
        stamps = np.array([_seconds(when) for _key, when in axis])

        def moment(text):
            return _seconds(datetime.datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ"))

        a, b = moment(t0), moment(t1)
        if a > stamps[-1] + 1 or b < stamps[0] - 1:
            return self._error(404, "Not Found: Your query produced no matching results. Query error: For "
                               "variable=%s axis#0=time Constraint=\\\"[(%s):1:(%s)]\\\": Start=\\\"%s\\\" is "
                               "outside of the axis range" % (asked[0][0], t0, t1, t0))
        # like ERDDAP: the step NEAREST each end, whichever side of it
        ti0, ti1 = int(np.argmin(np.abs(stamps - a))), int(np.argmin(np.abs(stamps - b)))

        def nearest(values, text):
            return int(np.argmin(np.abs(values - float(text))))

        yi0, yi1 = nearest(d["lat"], y0), nearest(d["lat"], y1)
        xi0, xi1 = nearest(d["lon"], x0), nearest(d["lon"], x1)
        if ti1 < ti0 or yi1 < yi0 or xi1 < xi0 or float(h0) != 10.0 or float(h1) != 10.0:
            return self._error(400, "Bad Request: Query error: a range runs the wrong way round")
        if self.short:
            xi1 -= 1
        keys = [axis[i][0] for i in range(ti0, ti1 + 1)]
        lats, lons = d["lat"][yi0:yi1 + 1], d["lon"][xi0:xi1 + 1]

        def write(ds):
            ds.createDimension("time", len(keys))
            ds.createDimension(d["height"], 1)
            ds.createDimension("latitude", len(lats))
            ds.createDimension("longitude", len(lons))
            t = ds.createVariable("time", "f8", ("time",))
            t.units = "seconds since 1970-01-01T00:00:00Z"
            t[:] = stamps[ti0:ti1 + 1]
            h = ds.createVariable(d["height"], "f8", (d["height"],))
            h.units = "m"
            h[:] = [10.0]
            la = ds.createVariable("latitude", "f8", ("latitude",))
            la.units = "degrees_north"
            la[:] = lats + self.shift
            lo = ds.createVariable("longitude", "f8", ("longitude",))
            lo.units = "degrees_east"
            lo[:] = lons
            for name in [m[0] for m in asked]:
                v = ds.createVariable(name, d["kind"], ("time", d["height"], "latitude", "longitude"),
                                      fill_value=d["fill"])
                v.units = "m s-1"
                v.missing_value = np.array(d["fill"], dtype=d["kind"])
                block = np.empty((len(keys), 1, len(lats), len(lons)), dtype=d["kind"])
                for i, key in enumerate(keys):
                    u, vv, s = raw_wind(key, lats, lons)
                    values = {"u": u, "v": vv, "s": s}[d["names"][name]]
                    nothing = self.land(lats, lons)
                    if dataset.startswith("erdQ"):                 # a satellite does not see every cell
                        nothing = nothing | gaps(key, lats, lons)
                    block[i, 0] = np.where(nothing, d["fill"], values)
                v.set_auto_maskandscale(False)
                v[:] = block
        return 200, {"Content-Type": "application/x-netcdf"}, _nc_bytes(write, "NETCDF3_CLASSIC")

    # ---- NASA POWER: its data store in Amazon S3 ----------------------------------------------------------
    @staticmethod
    def _no_key(key, code=404):
        """As Amazon S3 answers for an object that is not there."""
        return code, {"Content-Type": "application/xml"}, (
            '<?xml version="1.0" encoding="UTF-8"?>\n<Error><Code>NoSuchKey</Code><Message>The specified key does '
            'not exist.</Message><Key>%s</Key><RequestId>STANDIN</RequestId></Error>' % key)

    def power_newest(self):
        """NASA POWER's list of the last day each of its sets holds, in the form it had on 29 December 2026."""
        if self.newest_form == "not json":
            return 200, {"Content-Type": "text/html"}, "<html><body>Down for maintenance</body></html>"
        one = datetime.timedelta(days=1)
        merra, newest = self.merra_last.isoformat(), self.power_last.isoformat()
        days = {"utc": (self.merra_last + one).isoformat(), "lst": merra}
        new = {"utc": (self.power_last + one).isoformat(), "lst": newest}
        got = {"flashflux": {"spatial": {"daily": {"lst": newest}}, "temporal": {"daily": {"lst": newest}}},
               "geosit": {"spatial": {"hourly": dict(new), "daily": dict(new)},
                          "temporal": {"hourly": dict(new), "daily": dict(new)}},
               "merra2": {"spatial": {"hourly": dict(days), "daily": dict(days),
                                      "monthly": {"utc": merra, "lst": merra}},
                          "temporal": {"hourly": dict(days), "daily": dict(days),
                                       "monthly": {"utc": merra, "lst": merra}}}}
        if self.newest_form == "no merra2":
            del got["merra2"]
        return got

    def power_keys(self, path):
        """The moments of a set's time axis: dates, or (year, month) pairs."""
        st = POWER_STORES[path]
        if st["monthly"]:
            y, m = st["first"]
            return [(y + (m - 1 + i) // 12, (m - 1 + i) % 12 + 1) for i in range(st["length"])]
        return [st["first"] + datetime.timedelta(days=i) for i in range(st["length"])]

    def power_meta(self, path):
        """A set's own description (.zmetadata), with the attributes the real one had."""
        st = POWER_STORES[path]
        axis_pack = {"blocksize": 0, "clevel": 5, "cname": "lz4", "id": "blosc", "shuffle": 1}
        data_pack = {"blocksize": 0, "clevel": 3, "cname": "zstd", "id": "blosc", "shuffle": 1}
        md = {".zgroup": {"zarr_format": 2},
              ".zattrs": {"conventions": "CF-1.8", "institution": "a stand-in", "version": "10.0.0"}}

        def axis(name, n, dtype, fill, attrs):
            md[name + "/.zarray"] = {"chunks": [n], "compressor": dict(axis_pack), "dimension_separator": ".",
                                     "dtype": dtype, "fill_value": fill, "filters": None, "order": "C",
                                     "shape": [n], "zarr_format": 2}
            md[name + "/.zattrs"] = dict(attrs, _ARRAY_DIMENSIONS=[name])

        if st["monthly"]:
            units = "days since 1981-01-31 00:00:00"
        else:
            units = "days since {} 00:00:00".format(st["first"].isoformat())
        axis("time", st["length"], "<i8", None, {"axis": "T", "calendar": "proleptic_gregorian",
                                                 "long_name": "Time", "units": units})
        axis("lat", len(POWER_LATS), "<f8", "NaN", {"axis": "Y", "long_name": "Latitude", "units": "degrees_north"})
        axis("lon", len(POWER_LONS), "<f8", "NaN", {"axis": "X", "long_name": "Longitude", "units": "degrees_east"})
        for name in ("T2M", "U10M", "V10M", "WS10M"):           # T2M: an array the tool has no business with
            md[name + "/.zarray"] = {
                "chunks": list(st["chunks"]), "compressor": dict(data_pack), "dimension_separator": ".",
                "dtype": "<f4", "fill_value": "NaN",
                "filters": [{"astype": "<f4", "dtype": "<f4", "id": "fixedscaleoffset", "offset": 1000, "scale": 100}],
                "order": "C", "shape": [st["length"], len(POWER_LATS), len(POWER_LONS)], "zarr_format": 2}
            md[name + "/.zattrs"] = {
                "_ARRAY_DIMENSIONS": ["time", "lat", "lon"], "base": "float32", "cell_methods": "time: mean",
                "significant_digits": 2, "status": "official",
                "units": "C" if name == "T2M" else ("knots" if self.wrong_units else "m/s")}
        if self.power_twist is not None:
            self.power_twist(path, md)
        return {"metadata": md, "zarr_consolidated_format": 1}

    def power_axis(self, path, name):
        """One of a set's three axes, packed as the real ones are."""
        st = POWER_STORES[path]
        if name == "lat":
            values = (POWER_LATS + self.power_lat_shift).astype("<f8")
        elif name == "lon":
            values = POWER_LONS.astype("<f8")
        elif st["monthly"]:
            base = D(1981, 1, 31)                                # a month is stamped with its last day
            values = np.array([(D(y, m, calendar.monthrange(y, m)[1]) - base).days
                               for y, m in self.power_keys(path)], dtype="<i8")
        else:
            values = np.arange(st["length"], dtype="<i8")
        return bytes(numcodecs.Blosc(cname="lz4", clevel=5, shuffle=1).encode(values))

    def power_object(self, path, name, at):
        """One object of a set: the wind of its block of cells at the moments of its part of the time axis,
        kept as (value - 1000) x 100 in 4-byte floats and packed with Blosc. NaN where the set has no value: a
        moment after its last, and the rows and columns past the end of an axis."""
        tag = (path, name, at, self.merra_last, self.power_last, self.power_one_block)
        if tag in self._objects:
            return self._objects[tag]
        st = POWER_STORES[path]
        nt, ny, nx = st["chunks"]
        t, y, x = at
        keys = self.power_keys(path)[t * nt:(t + 1) * nt]
        lats, lons = POWER_LATS[y * ny:(y + 1) * ny], POWER_LONS[x * nx:(x + 1) * nx]
        out = np.full((nt, ny, nx), np.nan)
        which = ["U10M", "V10M", "WS10M"].index(name)
        if st["monthly"]:
            held = np.array([self.power_month_held(k) for k in keys], dtype=bool)
        elif st["model"] == "merra2":
            held = np.array([k <= self.merra_last for k in keys], dtype=bool)
        else:
            held = np.array([k <= self.power_last for k in keys], dtype=bool)
        if held.any():
            some = [k for k, h in zip(keys, held) if h]
            values = power_wind(st["model"], *raw_wind_many(some, lats, lons))[which]
            out[np.where(held)[0][:, None, None], np.arange(len(lats))[None, :, None],
                np.arange(len(lons))[None, None, :]] = values
        packed = np.round((out - 1000.0) * 100.0).astype("<f4")
        size = packed.nbytes if self.power_one_block else 0      # 0: Blosc's own choice, as the real store's
        body = one_thread(numcodecs.Blosc(cname="zstd", clevel=3, shuffle=1, blocksize=size), packed)
        self._objects[tag] = body
        while len(self._objects) > 24:
            self._objects.popitem(last=False)
        return body

    def power(self, req):
        with self._gate:
            self._now += 1
            self.most_together = max(self.most_together, self._now)
        try:
            if self.slow:
                time.sleep(self.slow)
            return self._power(req)
        finally:
            with self._gate:
                self._now -= 1

    def _power(self, req):
        key = req.path.split("/s3/", 1)[1]
        if key == "last_available.json":
            return self.power_newest()
        for path, st in POWER_STORES.items():
            if not key.startswith(path + "/"):
                continue
            rest = key[len(path) + 1:]
            if rest == ".zmetadata":
                return 200, {"Content-Type": "application/json"}, json.dumps(self.power_meta(path))
            if rest in ("time/0", "lat/0", "lon/0"):
                return 200, {"Content-Type": "binary/octet-stream"}, self.power_axis(path, rest[:-2])
            m = re.match(r"^(U10M|V10M|WS10M)/(\d+)\.(\d+)\.(\d+)$", rest)
            if m and not self.power_absent:
                at = tuple(int(v) for v in m.groups()[1:])
                parts = [-(-n // c) for n, c in zip((st["length"], len(POWER_LATS), len(POWER_LONS)), st["chunks"])]
                if all(i < n for i, n in zip(at, parts)):
                    return self._ranged(req, key, self.power_object(path, m.group(1), at))
        return self._no_key(key)

    def _ranged(self, req, key, body):
        """An object, or the range of its bytes that was asked for, as Amazon S3 sends it."""
        if self.power_any_order:
            body = swapped(body)
        tag = '"%s"' % hashlib.md5(body + b"%d" % self._written.get(key, 0)).hexdigest()
        headers = {"Content-Type": "binary/octet-stream", "Accept-Ranges": "bytes"}
        if self.power_etag:
            headers["ETag"] = tag
        asked, match = req.headers.get("range"), req.headers.get("if-match")

        def note(status):
            with self._gate:
                self.power_ranged.append((key, asked, match, status))
            return status

        if match is not None and match != tag:
            return note(412), {"Content-Type": "application/xml"}, (
                '<?xml version="1.0" encoding="UTF-8"?>\n<Error><Code>PreconditionFailed</Code><Message>At least '
                'one of the pre-conditions you specified did not hold</Message><Condition>If-Match</Condition>'
                '</Error>')
        m = re.match(r"^bytes=(\d+)-(\d+)$", asked or "")
        if not m or not self.power_ranges:
            return note(200), headers, body
        a, z = int(m.group(1)), min(int(m.group(2)), len(body) - 1)
        if a >= len(body) or z < a:
            return note(416), {"Content-Type": "application/xml", "Content-Range": "bytes */%d" % len(body)}, (
                '<?xml version="1.0" encoding="UTF-8"?>\n<Error><Code>InvalidRange</Code></Error>')
        if a == 0 and self.power_rewrite:
            with self._gate:
                self._written[key] = self._written.get(key, 0) + 1     # the next request meets another ETag
        off = self.power_range_off if a else 0
        headers["Content-Range"] = "bytes %d-%d/%d" % (a + off, z + off, len(body))
        return note(206), headers, body[a + off:z + off + 1]

    # ---- gridMET ----------------------------------------------------------------------------------------
    def gridmet(self, req):
        dataset = req.path.rstrip("/").split("/")[-1]
        variable = req.one("var", "")
        want = {"agg_met_vs_1979_CurrentYear_CONUS.nc": "daily_mean_wind_speed",
                "agg_met_th_1979_CurrentYear_CONUS.nc": "daily_mean_wind_direction"}
        if want.get(dataset) != variable:
            return 400, {}, "Variable not found in dataset"
        if req.one("accept") != "netcdf":
            return 500, {}, "-101: NetCDF: HDF error"
        north, south = float(req.one("north")), float(req.one("south"))
        west, east = float(req.one("west")), float(req.one("east"))
        cell = 1.0 / 24.0
        # like the real service, cells a little beyond the box come too
        rows = [j for j in range(1185, 600, -1) if south - cell <= (j + 0.6) / 24.0 <= north + cell]
        cols = [k for k in range(-2995, -1609) if west - cell <= (k + 0.6) / 24.0 <= east + cell]
        lats = np.array([(j + 0.6) / 24.0 for j in rows])
        lons = np.array([(k + 0.6) / 24.0 for k in cols]) + 3.3e-8      # the real longitudes are a hair off
        a = datetime.datetime.strptime(req.one("time_start"), "%Y-%m-%dT%H:%M:%SZ").date()
        if a > self.gridmet_last:                                # as the real service answered on 29 Dec 2026
            return 400, {"Content-Type": "application/x-netcdf"}, (
                "Requested time range {0} - {1} does not intersect actual time range 1979-01-01T00:00:00Z - "
                "{2}T00:00:00Z".format(req.one("time_start"), req.one("time_end"), self.gridmet_last.isoformat()))
        b = min(datetime.datetime.strptime(req.one("time_end"), "%Y-%m-%dT%H:%M:%SZ").date(), self.gridmet_last)
        days = [a + datetime.timedelta(days=i) for i in range(max(0, (b - a).days + 1))]
        which = 0 if variable.endswith("speed") else 1

        def write(ds):
            ds.createDimension("day", len(days))
            ds.createDimension("lat", len(lats))
            ds.createDimension("lon", len(lons))
            v = ds.createVariable(variable, "i2", ("day", "lat", "lon"), fill_value=32767)
            v.units = "m/s" if which == 0 else "Degrees Clockwise from north"
            v.missing_value = np.int16(32767)
            v.scale_factor = 0.1 if which == 0 else 1.0
            v.add_offset = 0.0
            v.setncattr("_Unsigned", "true")
            v.set_auto_maskandscale(False)
            t = ds.createVariable("day", "f8", ("day",))
            t.units = "days since 1900-01-01 00:00:00"
            t[:] = [(day - EPOCH_1900).days for day in days]
            ds.createVariable("lat", "f8", ("lat",))[:] = lats
            ds.createVariable("lon", "f8", ("lon",))[:] = lons
            ds.note2 = "Citation: Abatzoglou, J.T., 2013 (a stand-in)"
            for i, day in enumerate(days):
                values = gridmet_values(day, lats, lons)[which]
                packed = np.round(values * 10.0) if which == 0 else values
                packed = np.where(self.land(lats, lons), 32767, packed)      # (here "land" = no value)
                v[i] = packed.astype("i2")
        return 200, {"Content-Type": "application/x-netcdf"}, _nc_bytes(write, "NETCDF3_CLASSIC")


def read_out(path):
    """An output file of the engine as plain data."""
    ds = netCDF4.Dataset(path)
    try:
        ds.set_auto_maskandscale(False)
        out = {"lat": np.array(ds.variables["lat"][:], dtype="f8"), "lon": np.array(ds.variables["lon"][:], dtype="f8"),
               "time": np.array(ds.variables["time"][:], dtype="f8"),
               "time_bnds": np.array(ds.variables["time_bnds"][:], dtype="f8"),
               "lat_bnds": np.array(ds.variables["lat_bnds"][:], dtype="f8"),
               "lon_bnds": np.array(ds.variables["lon_bnds"][:], dtype="f8"),
               "cell_area": np.array(ds.variables["cell_area"][:], dtype="f8"),
               "attrs": {k: ds.getncattr(k) for k in ds.ncattrs()}, "vars": {}, "var_attrs": {}}
        for name, v in ds.variables.items():
            if v.ndim == 3:
                a = np.array(v[:], dtype="f8")
                out["vars"][name] = np.where(a == -9999.0, np.nan, a)
                out["var_attrs"][name] = {k: v.getncattr(k) for k in v.ncattrs()}
        out["time_attrs"] = {k: ds.variables["time"].getncattr(k) for k in ds.variables["time"].ncattrs()}
        return out
    finally:
        ds.close()
