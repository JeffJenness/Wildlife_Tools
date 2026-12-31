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

"""Made-up weather and a stand-in for the Copernicus Climate Data Store, for the suites of ERA5 Climate Data
(era5_climate_test.py, the engine; era5_dialog_test.py, the tool's dialog). Every value follows from the
variable, the hour and the cell, so the right answer of any time step is known beforehand; the stand-in writes
files in the forms Copernicus's files were SEEN to have on 4 and 5 December 2026:

  - hours of ERA5: an amount is that of the hour ENDING at the time; several kinds of variable come as a zip;
  - hours of ERA5-Land: an amount is the running total since 00 UTC (the value at 00:00 is the whole day before);
  - monthly means: an amount is the MEAN DAILY amount; ERA5 stamps its amounts 06:00 on the 1st, in a file of
    their own inside a zip;
  - ERA5-Land's monthly means: a request that mixes snow_depth or snow_cover with other variables comes back
    without them; the amounts of September 2022 to February 2024 are WRONG in the plain product and right in the
    product by hour of day, which stamps its value the 2nd of the month at 00:00;
  - the ocean waves of ERA5 are on cells of half a degree;
  - a rectangle across the 180th meridian is asked for with its west edge GREATER than its east edge (179 and
    -179), and the file's longitudes run on past 180 (179.0 ... 181.0): SEEN on 25 December 2026, for hours of
    ERA5. ``wrap_lons`` writes such a file the other way, with longitudes between -180 and 180 in rising
    order, which was NOT seen: the engine reads either.

Nothing here touches Copernicus, and no key is read.

Import this AFTER the folder of the engine under test is on sys.path: the engine it uses is the one found
there."""
import calendar
import datetime
import os
import zipfile

import netCDF4
import numpy as np

import era5_climate as E

H = E.hour_number

# kinds of variable, by Copernicus's numbers (this table is the stand-in's own, not the engine's)
AMOUNTS = {228, 144, 45, 182, 228251, 205, 169}                 # added up over time
HIGHEST = {49}                                                   # the highest within the hour that ends at the time
WAVES = set(range(140229, 140240))
DIRECTIONS = {140230, 140235, 140238}
KELVIN = {167, 168, 235, 34, 139, 170, 183, 236, 238}
WRONG = 0.57                                                     # what the faulty months of ERA5-Land are multiplied by


def numbers():
    """Copernicus's number for each name it is asked by, in each dataset, from the engine's own lists."""
    out = {}
    for e in E.ELEMENTS:
        for d in E.DATASETS:
            for t in E.TIME_STEPS:
                if not e.reason(d, t):
                    need = e.need(d, t)
                    out.update({(d, name): param for name, param in zip(need.names, need.params)})
    return out


NUMBER = numbers()


def truth(param, hours, lats, lons):
    """The made-up value of a variable for every hour and cell: the value AT the hour, or for an amount the
    amount of the hour that ENDS at it, or for a gust the highest of that hour. Double precision, except the
    wind at 10 m (which the first suites were written on)."""
    h = np.asarray(hours, dtype="f8")[:, None, None]
    la = np.asarray(lats, dtype="f8")[None, :, None]
    lo = np.asarray(lons, dtype="f8")[None, None, :]
    if param == E.PARAM_U10:
        return (4.0 * np.sin(0.26 * h + 0.3 * lo) + 0.05 * la).astype("f4")
    if param == E.PARAM_V10:
        return (3.0 * np.cos(0.11 * h + 0.2 * la) - 1.0 + 0.01 * lo).astype("f4")
    quick = np.sin(0.26 * h + 0.3 * lo + 0.37 * (param % 11))    # turns with the hour, differs from cell to cell
    slow = np.cos(0.11 * h + 0.2 * la + 0.53 * (param % 7))
    if param == 228246:
        return 6.0 * quick + 0.05 * la
    if param == 228247:
        return 5.0 * slow - 2.0 + 0.01 * lo
    if param in (182, 228251):                                   # evaporation: water leaving is negative
        return -(2e-5 + 1.5e-5 * (1.0 + quick)) * (1.0 + 0.1 * slow) * (5.0 if param == 228251 else 1.0)
    if param == 169:
        return 1.0e6 * (1.0 + quick) * (1.0 + 0.1 * slow)
    if param in AMOUNTS:
        return 2e-4 * (1.0 + quick) * (1.0 + 0.2 * slow)
    if param in DIRECTIONS:
        return (350.0 + 40.0 * quick + 5.0 * slow) % 360.0       # swings across north
    if param in WAVES:
        return 1.6 + 0.9 * quick + 0.1 * slow
    if param in HIGHEST:
        return 9.0 + 4.0 * quick + slow
    if param in KELVIN:
        return 280.0 + 8.0 * quick + slow + 0.1 * (param % 5)
    if param in (134, 151):
        return 100000.0 + 800.0 * quick + 50.0 * slow
    if param == 260038:
        return 50.0 + 40.0 * quick + 0.0 * slow
    if param in (164, 32):
        return 0.5 + 0.4 * quick + 0.0 * slow
    return 0.3 + 0.1 * quick + 0.02 * slow                       # depths, densities, soil water


def running_total(param, hours, lats, lons):
    """ERA5-Land's form of an amount: the total since 00 UTC, and at 00:00 the whole day before."""
    out = []
    for h in hours:
        k = int(h) % 24
        out.append(truth(param, range(h - 23, h + 1) if k == 0 else range(h - k + 1, h + 1), lats, lons).sum(axis=0))
    return np.stack(out)


def month_truth(param, hours, lats, lons):
    """A monthly mean, as Copernicus has it, from the hours of the month (``hours``): the mean of the values
    at the hours, or for an amount the mean DAILY amount."""
    if param in (165, 166, 207):
        u, v = truth(165, hours, lats, lons).astype("f8"), truth(166, hours, lats, lons).astype("f8")
        return {165: u.mean(0), 166: v.mean(0), 207: np.hypot(u, v).mean(0)}[param].astype("f4")
    if param in AMOUNTS:
        return truth(param, [h + 1 for h in hours], lats, lons).sum(axis=0) / (len(hours) / 24.0)
    return truth(param, hours, lats, lons).mean(axis=0)


def write_nc(path, hours, lats, lons, variables, units="seconds since 1970-01-01", lat_up=False, lon_360=False,
             extra_dim=None, prelim_from=None, expver_per_time=True):
    """A netCDF file in the form of Copernicus's: valid_time, latitude, longitude, a scalar ``number`` and a
    text ``expver``, and variables that carry GRIB_paramId and the units Copernicus's files give them.
    ``variables`` = [(name, param, array)].

    ``expver`` is written as it was SEEN in Copernicus's files on 4 December 2026: one text value for every
    time in a file of hours (``expver_per_time``), a single text value in a file of one month; "0001" for
    final values and "0005" for preliminary ones, which here are the times from the hour ``prelim_from`` on."""
    ds = netCDF4.Dataset(path, "w", format="NETCDF4")
    ds.createDimension("valid_time", len(hours))
    ds.createDimension("latitude", len(lats))
    ds.createDimension("longitude", len(lons))
    t = ds.createVariable("valid_time", "i8", ("valid_time",))
    t.units, t.calendar = units, "proleptic_gregorian"
    when = [E.hour_time(h) for h in hours]
    t[:] = netCDF4.date2num(when, units, "proleptic_gregorian")
    la = ds.createVariable("latitude", "f8", ("latitude",))
    lo = ds.createVariable("longitude", "f8", ("longitude",))
    lat_idx = list(range(len(lats)))[::-1] if lat_up else list(range(len(lats)))
    la[:] = np.array(lats)[lat_idx]
    lo[:] = np.array([v % 360.0 for v in lons]) if lon_360 else np.array(lons)
    ds.createVariable("number", "i8")[...] = 0
    marks = ["0005" if prelim_from is not None and h >= prelim_from else "0001" for h in hours]
    if expver_per_time:
        ev = ds.createVariable("expver", str, ("valid_time",))
        for i, mark in enumerate(marks):
            ev[i] = mark
    else:
        ds.createVariable("expver", str)[...] = marks[0] if marks else "0001"
    dims = ("valid_time", "latitude", "longitude")
    if extra_dim:
        ds.createDimension("member", extra_dim)
        dims = ("valid_time", "member", "latitude", "longitude")
    for name, param, arr in variables:
        v = ds.createVariable(name, "f4", dims, fill_value=np.nan)
        v.GRIB_paramId = param
        v.units = E.SEEN_UNITS.get(param, "m s**-1")
        a = np.asarray(arr)[:, lat_idx, :]
        v[:] = a if not extra_dim else np.repeat(a[:, None, :, :], extra_dim, axis=1)
    ds.close()


class Fake(object):
    pause = 0
    waits = (0,)
    wrap_lons = False                                            # see the top of this file
    dois = {}                                                    # {dataset: the DOI its record gives}; else a made-up one
    licence_ids = ("cc-by",)                                     # the licences the catalogue's record names
    late = {}                                                    # {kind of variable ("accum", ...): its first hour}

    def __init__(self, ends="2025-12-31", licences=("cc-by", "terms-of-use-cds"), limit=121000.0, statuses=None,
                 drop_hours=(), cost_known=True, prelim_from=None, drop_names=(), never_names=(), units=None):
        self.ends, self.have, self.limit, self.cost_known = ends, set(licences), limit, cost_known
        self.prelim_from = prelim_from                           # the hour from which values are preliminary
        self.statuses = statuses or ["accepted", "running", "successful"]
        self.reason = "its reason"       # what Copernicus says of a failed request; "" for nothing
        self.drop_hours = set(drop_hours)
        self.drop_names = set(drop_names)                        # left out, without a word, of a request for more
        self.never_names = set(never_names)                      # never sent, even when asked for by themselves
        self.units = dict(units or {})                           # {number: units to write instead of the usual}
        self.sent, self.jobs, self.looks, self.dismissed, self.costed = [], {}, {}, [], 0

    def collection(self, dataset_id):
        end = self.ends if "monthly" not in dataset_id else self.ends[:8] + "01"
        return {"title": "Made-up " + dataset_id, "sci:doi": self.dois.get(dataset_id, "10.0000/made.up"),
                "links": [{"rel": "license", "id": i} for i in self.licence_ids] + [{"rel": "self", "href": "x"}],
                "extent": {"temporal": {"interval": [["1940-01-01T00:00:00+00:00", end + "T00:00:00+00:00"]]}}}

    def inputs_of(self, dataset_id):
        names = ["variable", "year", "month", "area", "data_format", "download_format", "time"]
        if "land" not in dataset_id or "monthly" in dataset_id:
            names.append("product_type")
        if "monthly" not in dataset_id:
            names.append("day")
        return {n: None for n in names}

    def cost(self, dataset_id, inputs):
        self.costed += 1
        if not self.cost_known:
            return None
        n = len(inputs["variable"]) * len(inputs["year"]) * len(inputs["month"]) * len(inputs.get("day", [1])) \
            * len(inputs["time"])
        return n * 6.0, self.limit

    def check_key(self):
        return True

    def licences(self):
        return set(self.have)

    def submit(self, dataset_id, inputs):
        job = "job{}".format(len(self.sent) + 1)
        self.sent.append((dataset_id, inputs))
        self.jobs[job] = (dataset_id, inputs)
        self.looks[job] = 0
        return job

    def status(self, job):
        k = min(self.looks[job], len(self.statuses) - 1)
        self.looks[job] += 1
        return self.statuses[k], self.reason if self.statuses[k] == "failed" else ""

    def results(self, job):
        return "fake://" + job, None

    def dismiss(self, job):
        self.dismissed.append(job)

    def fetch(self, href, path, size=None, cancelled=None, progress=None):
        dataset_id, inputs = self.jobs[href.split("//")[1]]
        land, monthly = "land" in dataset_id, "monthly" in dataset_id
        dataset = E.SET_LAND if land else E.SET_ERA5
        by_hour = monthly and inputs.get("product_type") == [E.PRODUCT_BY_HOUR]
        asked = list(inputs["variable"])
        numbers = [NUMBER.get((dataset, n)) for n in asked]
        assert all(q is not None for q in numbers), "a name the dataset does not have: {}".format(asked)
        waves = [q in WAVES for q in numbers]
        assert all(waves) or not any(waves), "the waves are on cells of their own: never asked with other things"
        # what comes back without a word
        names = [n for n in asked if n not in self.never_names]
        if len(asked) > len(self.drop_names & set(asked)):
            names = [n for n in names if n not in self.drop_names]
        if land and monthly and any(n not in E.LAND_MONTHLY_ALONE for n in names):
            names = [n for n in names if n not in E.LAND_MONTHLY_ALONE]

        north, west, south, east = inputs["area"]
        if east < west:
            east += 360.0                                        # across the 180th meridian
        per = 2 if all(waves) else (10 if land else 4)
        lats = [north - i / float(per) for i in range(int(round((north - south) * per)) + 1)]
        lons = [west + i / float(per) for i in range(int(round((east - west) * per)) + 1)]
        hours = []
        for y in inputs["year"]:
            for m in inputs["month"]:
                if monthly:
                    hours.append(H(datetime.datetime(int(y), int(m), 1)))
                    continue
                for d in inputs["day"]:
                    if int(d) <= calendar.monthrange(int(y), int(m))[1]:
                        for t in inputs["time"]:
                            hours.append(H(datetime.datetime(int(y), int(m), int(d), int(t[:2]))))
        hours = [h for h in hours if h not in self.drop_hours]

        streams = {}                                             # the files of the answer: {key: (stamps, variables)}
        for name in names:
            param = NUMBER[(dataset, name)]
            short = "v{}".format(param)
            if monthly:
                rows = []
                for h in hours:
                    a = E.hour_time(h)
                    hh = list(range(h, h + calendar.monthrange(a.year, a.month)[1] * 24))
                    value = month_truth(param, hh, lats, lons)
                    if land and param in AMOUNTS and not by_hour and E.in_land_fault(a.year, a.month):
                        value = value * WRONG                    # ECMWF's known issue
                    rows.append(value)
                if by_hour:
                    key, stamps = "by hour", [h + 24 for h in hours]              # the 2nd at 00:00
                elif param in AMOUNTS and not land:
                    key, stamps = "accum", [h + 6 for h in hours]                 # the 1st at 06:00
                else:
                    key, stamps = "instant", hours
                values = np.stack(rows) if rows else np.zeros((0, len(lats), len(lons)))
            else:
                key = "one" if land else ("accum" if param in AMOUNTS else "max" if param in HIGHEST else "instant")
                stamps = hours
                if self.late.get(key) is not None:               # a kind of variable that begins later than the others
                    stamps = [h for h in hours if h >= self.late[key]]
                values = (running_total if (land and param in AMOUNTS) else truth)(param, stamps, lats, lons)
            streams.setdefault(key, (stamps, []))[1].append((short, param, values))

        def one_file(target, stamps, variables):
            # A file of one month carries a single mark and a file of hours one for every time (both SEEN). A
            # file of several months was not seen: here it gets one for every time, and the engine reads either.
            file_lons, file_vars = lons, variables
            if self.wrap_lons:
                wrapped = [((v + 180.0) % 360.0) - 180.0 for v in lons]
                order = sorted(range(len(lons)), key=lambda i: wrapped[i])
                file_lons = [wrapped[i] for i in order]
                file_vars = [(n, q, np.asarray(a)[:, :, order]) for n, q, a in variables]
            write_nc(target, stamps, lats, file_lons, file_vars, prelim_from=self.prelim_from,
                     expver_per_time=not monthly or len(stamps) != 1)
            if self.units:
                ds = netCDF4.Dataset(target, "a")
                for v in ds.variables.values():
                    if getattr(v, "GRIB_paramId", None) in self.units:
                        v.units = self.units[int(v.GRIB_paramId)]
                ds.close()

        if len(streams) == 1:
            stamps, variables = list(streams.values())[0]
            one_file(path, stamps, variables)
        else:                                                    # several kinds of variable: a zip of files
            with zipfile.ZipFile(path, "w") as z:
                for key, (stamps, variables) in streams.items():
                    inner = path + "." + key.replace(" ", "_") + ".nc"
                    one_file(inner, stamps, variables)
                    z.write(inner, "data_stream-{}.nc".format(key.replace(" ", "_")))
                    os.remove(inner)
        return os.path.getsize(path)


def expect(first_hour, hours, lats, lons, time_step=E.STEP_DAILY):
    """The wind at 10 m of a time step that begins at ``first_hour`` and is ``hours`` long."""
    hh = list(range(first_hour, first_hour + hours))
    return E.WIND.from_hours({165: truth(165, hh, lats, lons), 166: truth(166, hh, lats, lons)}, time_step,
                             E.SET_ERA5, 0, hours, first_hour)


def mean_of(param, first_hour, hours, lats, lons):
    """The mean of the values AT the hours of a time step."""
    return truth(param, range(first_hour, first_hour + hours), lats, lons).astype("f8").mean(axis=0)


def total_of(param, first_hour, hours, lats, lons):
    """The amount of a time step: the amounts of the hours that END within it."""
    return truth(param, range(first_hour + 1, first_hour + hours + 1), lats, lons).astype("f8").sum(axis=0)


def read_out(path):
    ds = netCDF4.Dataset(path)
    ds.set_auto_mask(False)
    got = {n: ds.variables[n][:] for n in ds.variables}
    attrs = {k: ds.getncattr(k) for k in ds.ncattrs()}
    var_attrs = {n: {k: ds.variables[n].getncattr(k) for k in ds.variables[n].ncattrs()} for n in ds.variables}
    ds.close()
    return got, attrs, var_attrs
