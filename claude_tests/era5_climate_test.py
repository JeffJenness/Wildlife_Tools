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

"""ERA5 Climate Data (era5_climate.py). Nothing here touches Copernicus and
no key is read: the winds are made up, with values that follow from the
hour and the cell, and are handed to the engine by a stand-in for the
Climate Data Store that writes files in the form Copernicus's files have.
The engine's own web code is run against a web server on this computer.

Run with Pro's Python:
  "C:\\Program Files\\ArcGIS\\Pro\\bin\\Python\\envs\\arcgispro-py3\\python.exe" era5_climate_test.py
"""
import calendar
import datetime
import json
import os
import shutil
import sys
import tempfile
import time
import zipfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "WildlifeTools", "Toolboxes"))
sys.path.insert(0, HERE)
from stand_in_service import StandIn, no_internet  # noqa: E402

guard = no_internet()
import era5_climate as E  # noqa: E402
from era5_stand_in import (WRONG, Fake, expect, mean_of, month_truth, read_out, total_of, truth,  # noqa: E402
                           write_nc)

passed = failed = 0


def check(name, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
    else:
        failed += 1
        print("FAIL  %s  %s" % (name, detail))


def raises(name, kind, fn, has=None):
    try:
        fn()
        check(name, False, "nothing was raised")
    except kind as e:
        check(name, has is None or has in str(e), str(e)[:200])


work = tempfile.mkdtemp(prefix="era5_test_")
# (the engine's own function is kept for ONE check, which calls it with the reader of Windows Credential Manager
# replaced and a made-up text in the environment variable: the stored key itself is never read)
STORED_KEY_ITSELF = E.stored_key
E.stored_key = lambda: (_ for _ in ()).throw(AssertionError("the test must never read the stored key"))

# ---- the cells --------------------------------------------------------------------------------------------
w = E.window_for_box(E.SET_ERA5, (-97.0, 38.0, -95.0, 40.0), margin=0)
check("cells: a box that ends on cell centers takes those cells", (w.cols, w.rows) == (9, 9)
      and w.area() == [40.0, -97.0, 38.0, -95.0], str(w.area()))
check("cells: the edges are half a cell out", abs(w.west + 97.125) < 1e-12 and abs(w.north - 40.125) < 1e-12)
w = E.window_for_box(E.SET_ERA5, (-96.875, 38.0, -96.875, 38.0), margin=0)
check("cells: a point on a cell edge takes one cell", (w.cols, w.rows) == (1, 1), str(w.area()))
w = E.window_for_box(E.SET_ERA5, (-96.9, 38.3, -95.2, 39.1))
check("cells: one more cell on every side", w.area() == [39.25, -97.25, 38.0, -95.0], str(w.area()))
w = E.window_for_box(E.SET_LAND, (10.02, 45.0, 10.33, 45.2), margin=0)
check("cells: ERA5-Land's cells are tenths of a degree",
      [round(v, 6) for v in w.area()] == [45.2, 10.0, 45.0, 10.3], str(w.area()))
w = E.window_for_box(E.SET_ERA5, (-180.0, 88.0, -179.0, 90.0))
check("cells: nothing beyond the pole or the 180th meridian", w.lat_centers()[0] == 90.0
      and w.lon_centers()[0] == -180.0 and w.north == 90.0, str(w.area()))
check("cells: the row at the pole is a half row", abs(w.lat_edges()[0] - w.lat_edges()[1] - 0.125) < 1e-12)
# ---- across the 180th meridian (Jeff, 25 December 2026: a study area may lie across it, and a band may be wider
# than half the globe). The form of the request and of the file is the one SEEN at Copernicus that day.
def cells_of(box, **more):
    """The cells of a rectangle, or None where the engine refuses it (as one from before that day does)."""
    try:
        return E.window_for_box(E.SET_ERA5, box, **more)
    except E.Era5Error:
        return None


def crosses(w_):
    return bool(getattr(w_, "crosses_180", lambda: False)())


w = cells_of((170.0, 0.0, 190.0, 5.0))
check("180 degrees: a rectangle from 170 to 190 takes the cells across the meridian, their longitudes running on "
      "past 180", w is not None and crosses(w) and w.cols == 83
      and (w.lon_centers()[0], w.lon_centers()[-1]) == (169.75, 190.25), str(w and w.lon_centers()[:2]))
check("180 degrees: ... and is asked of Copernicus with its west edge GREATER than its east edge",
      w is not None and w.area() == [5.25, 169.75, -0.25, -169.75], str(w and w.area()))
w2 = cells_of((-190.0, 0.0, -170.0, 5.0))
check("180 degrees: -190 to -170 is the same rectangle", None not in (w, w2)
      and (w2.k_west, w2.cols, w2.area()) == (w.k_west, w.cols, w.area()))
w = cells_of((179.0, -18.0, 181.0, -17.0), margin=0)
check("180 degrees: the very request Copernicus was seen to take (north -17, west 179, south -18, east -179), "
      "for 9 longitudes and 5 latitudes", w is not None
      and w.area() == [-17.0, 179.0, -18.0, -179.0] and w.lon_centers() == [179.0 + i * 0.25 for i in range(9)] and w.rows == 5)
as_read = [-179.75, -179.5, -179.25, -179.0, 179.0, 179.25, 179.5, 179.75, 180.0]
check("180 degrees: a file as it is read (longitudes between -180 and 180, rising) is matched to the cells column by "
      "column", w is not None and w.columns_of(w.lat_centers(), as_read) == [4, 5, 6, 7, 8, 0, 1, 2, 3]
      and w.same_cells(w.lat_centers(), [179.0 + i * 0.25 for i in range(9)])
      and not w.same_cells(w.lat_centers(), as_read)
      and w.columns_of(w.lat_centers(), as_read[:-1] + [179.9]) is None
      and w.columns_of(w.lat_centers(), as_read[:-1] + [179.0]) is None)
w = cells_of((0.0, 10.0, 360.0, 20.0))
check("180 degrees: a rectangle all the way round is the whole circle, every cell once, from 180 W", w is not None
      and w.cols == 1440 and w.lon_centers()[0] == -180.0 and (w.area()[1], w.area()[3]) == (-180.0, 179.75))
w = cells_of((100.0, 10.0, 300.0, 20.0), margin=0)
check("180 degrees: a band wider than half the globe (100 to 300) is one piece", w is not None
      and w.cols == 801 and (w.area()[1], w.area()[3]) == (100.0, -60.0), str(w and w.area()))
w = cells_of((-200.0, 0.0, 100.0, 5.0), margin=0)
check("180 degrees: a band given from below -180 to east of Greenwich (-200 to 100, which is 160 E round to 100 E) "
      "keeps its numbers, so that no longitude is past 360; it is asked for as west 160, east 100", w is not None
      and (w.lon_centers()[0], w.lon_centers()[-1]) == (-200.0, 100.0) and w.cols == 1201 and crosses(w)
      and (w.area()[1], w.area()[3]) == (160.0, 100.0), str(w and (w.lon_centers()[0], w.lon_centers()[-1], w.area())))
w = cells_of((170.0, 0.0, 180.0, 5.0))
check("180 degrees: a rectangle that ends AT the meridian holds the last half cell before it, so its cells run on "
      "to take in the cells centered on the meridian and the cell added beyond (27 December 2026)",
      w.lon_centers()[-1] == 180.25 and crosses(w) and w.area()[1] == 169.75 and w.area()[3] == -179.75,
      (w.lon_centers()[-3:], w.area()))
w = cells_of((170.0, 0.0, 179.8, 5.0))
check("180 degrees: ... and one that ends before that half cell stops at the meridian, as before",
      w.lon_centers()[-1] == 179.75 and not crosses(w) and w.area()[1] == 169.75)
for bad in ((10.0, 0.0, 5.0, 1.0), (-200.0, 0.0, 170.0, 1.0), (-400.0, 0.0, -390.0, 1.0), (0.0, 5.0, 10.0, 1.0),
            (0.0, 0.0, 10.0, 91.0)):
    raises("180 degrees: a rectangle that cannot be %s is refused, and told what one across the meridian looks like"
           % (bad,), E.Era5Error, lambda: E.window_for_box(E.SET_ERA5, bad), "170 and 190")
check("180 degrees: the days' clock of an area across the meridian is that of its middle",
      [E.offset_for(b) for b in ((179.6, -18, 181.2, -17), (170, 0, 185, 1), (170, 0, 180, 1), (-180, 0, -170, 1))]
      == [-12, 12, 12, -12], str([E.offset_for(b) for b in ((179.6, -18, 181.2, -17), (170, 0, 185, 1))]))
band_of = getattr(E, "longitude_band", lambda spans, any_width=False: (None, None, None, None, None))
band = band_of([(179.6, 179.6), (-178.8, -178.8)])
check("180 degrees: two points at 179.6 E and 178.8 W: the band across the meridian, 1.6 degrees wide, and the plain "
      "one for the message", band[2] is True and abs(band[0] - 179.6) < 1e-9 and abs(band[1] - 181.2) < 1e-9
      and band[3] == (-178.8, 179.6) and band[4] is None, str(band))
spread = [(80.0, 80.0), (-80.0, -80.0), (170.0, 170.0), (-170.0, -170.0)]
band = band_of(spread)
check("180 degrees: features spread over more than half the globe keep the plain band, and the narrower band across "
      "the meridian is offered", band[:3] == (-170.0, 170.0, False) and band[4] == (80.0, 280.0), str(band))
check("180 degrees: ONE connected shape is across the meridian whenever that is its narrower band",
      band_of([(100.0, 180.0), (-180.0, -60.0)], any_width=True)[:3] == (100.0, 300.0, True)
      and band_of([(100.0, 180.0), (-180.0, -60.0)])[:3] == (-180.0, 180.0, False))
check("180 degrees: a stretch given past 180 (170 to 190) is across it; the whole circle is not",
      band_of([(170.0, 190.0)])[:3] == (170.0, 190.0, True)
      and band_of([(-180.0, 180.0)])[:3] == (-180.0, 180.0, False)
      and band_of([(0.0, 360.0)])[:3] == (-180.0, 180.0, False))
a = E.cell_areas_km2([40.125, 39.875], 0.25)[0]
check("cells: a quarter-degree cell at 40 N is about 592 square kilometers", abs(a - 592.3) < 1.0, repr(a))
total = sum(E.cell_areas_km2([90.0 - i * 0.5 for i in range(361)], 0.5)) * 720
check("cells: all cells together are the area of the earth", abs(total - 510065621.7) < 1000.0, repr(total))
w = E.window_for_box(E.SET_LAND, (10.02, 45.0, 10.33, 45.2), margin=0)
check("cells: Copernicus's own coordinates are recognised", w.same_cells([45.2, 45.1, 45.00000001],
      [10.0, 10.100000000000001, 10.2, 10.3]) and not w.same_cells([45.2, 45.1, 45.0], [10.0, 10.1, 10.2, 10.4]))

# ---- the time steps ---------------------------------------------------------------------------------------
H = E.hour_number
s = E.plan_steps(E.STEP_DAILY, "2025-01-03", "2025-01-05", 0)
check("steps: three days, each 24 hours of UTC", [x.label for x in s] == ["2025-01-03", "2025-01-04", "2025-01-05"]
      and s[0].first_hour == H(datetime.datetime(2025, 1, 3)) and all(x.hours == 24 for x in s))
s = E.plan_steps(E.STEP_DAILY, "2025-01-03", "2025-01-03", -7)
check("steps: a day of a clock 7 hours behind UTC begins at 0700 UTC",
      s[0].first_hour == H(datetime.datetime(2025, 1, 3, 7)) and s[0].last_hour == H(datetime.datetime(2025, 1, 4, 6)))
s = E.plan_steps(E.STEP_MONTHLY, "2024-01-15", "2024-03-02", 0)
check("steps: months, with a leap February", [x.label for x in s] == ["2024-01", "2024-02", "2024-03"]
      and [x.hours for x in s] == [744, 696, 744])
s = E.plan_steps(E.STEP_HOURLY, "2025-01-31", "2025-02-01", 5)
check("steps: hours are UTC hours whatever the days' clock", len(s) == 48 and s[0].label == "2025-01-31 00:00"
      and s[-1].label == "2025-02-01 23:00" and s[0].first_hour == H(datetime.datetime(2025, 1, 31)))
check("steps: the months that hold a run of hours", E.months_of_hours(
    H(datetime.datetime(2024, 12, 31, 20)), H(datetime.datetime(2025, 2, 1, 3))) == [(2024, 12), (2025, 1), (2025, 2)])
check("steps: the days' clock from the longitude", [E.offset_for((x, 0, x, 1)) for x in (-111.6, -95.7, 0.0, 7.4, 7.6, 144.8)]
      == [-7, -6, 0, 0, 1, 10])
check("steps: the clock in words", [E.offset_words(v) for v in (0, -7, 10)] == ["UTC", "UTC-7", "UTC+10"])
raises("steps: a last date before the first", E.Era5Error, lambda: E.plan_steps(E.STEP_DAILY, "2025-02-01", "2025-01-01"))
raises("steps: text that is no date", E.Era5Error, lambda: E.as_date("next week"), "not a date")
check("steps: dates as ArcGIS writes them", E.as_date("1/31/2025 12:00:00 AM") == datetime.date(2025, 1, 31)
      and E.as_date(datetime.datetime(2025, 1, 31, 5)) == datetime.date(2025, 1, 31))
raises("choices: a name that is no choice", E.Era5Error, lambda: E.elements_from("rainbows"), "not a choice")
check("choices: by key or by label; with none named, the tool's default choices (air temperature and precipitation)",
      E.elements_from("wind10") == [E.WIND] and E.elements_from([E.WIND.label]) == [E.WIND]
      and E.elements_from(None) == [E.T2M, E.TP] and E.elements_from("t2m;waves") == [E.T2M, E.WAVES])
shipped = os.path.join(HERE, "..", "WildlifeTools", "Toolboxes", E.CATALOG_NAME)
check("catalog: the file the add-in's window reads (era5_elements.json) is the engine's own list, to the letter "
      "(if not: python -c \"import era5_climate; era5_climate.write_catalog()\" in the Toolboxes folder)",
      os.path.isfile(shipped) and open(shipped, encoding="utf-8", newline="").read() == E.catalog_text())
cat = E.catalog()
check("catalog: every element says what it is and what it holds, and every variable its units of both kinds",
      [d["name"] for d in cat["datasets"]] == E.DATASETS and cat["time_steps"] == E.TIME_STEPS
      and all(e["label"] and e["group"] and e["variables"] and isinstance(e["caution"], str)
              and isinstance(e["default"], bool) for e in cat["elements"])
      and all(v["code"] and v["label"] and v["units"] and v["common_units"] and v["note"] and v["time_steps"]
              for e in cat["elements"] for v in e["variables"]))
codes = [(v["code"], t) for e in cat["elements"] for v in e["variables"] for t in v["time_steps"]]
check("catalog: no two variables of one time step share a name, no two choices a label, and no label would break a "
      "list of choices", len(codes) == len(set(codes)) and len(set(E.LABELS)) == len(E.LABELS)
      and not any(c in l for l in E.LABELS for c in ";'\""))
twice = sorted(set(c for c, _t in codes if [x for x, _y in codes].count(c) > 3))
check("catalog: only the highest and lowest temperature has two variables of one name (of a day, and of a month)",
      twice == [] and sorted(v["code"] + ":" + ",".join(v["time_steps"]) for e in cat["elements"]
                             if e["key"] == "t2m_extremes" for v in e["variables"])
      == ["t2m_max:Daily", "t2m_max:Monthly", "t2m_min:Daily", "t2m_min:Monthly"], str(twice))
check("catalog: the units to choose from, the default (the common ones), the waves' file and the long wait",
      cat["units"] == E.UNIT_CHOICES and cat["default_units"] == E.UNITS_COMMON and cat["waves_suffix"] == "_waves"
      and cat["long_wait_minutes"] == 15 and [e["key"] for e in cat["elements"] if e["own_file"]] == ["waves"]
      and [e["key"] for e in cat["elements"] if e["default"]] == ["t2m", "tp"])
check("catalog: where a dataset does not hold a thing, or a time step is not written, the reason is given",
      {(n["dataset"], n["time_step"]) for e in cat["elements"] if e["key"] == "sst" for n in e["not_offered"]}
      == {("ERA5-Land", t) for t in E.TIME_STEPS}
      and {(n["dataset"], n["time_step"]) for e in cat["elements"] if e["key"] == "t2m_extremes" for n in e["not_offered"]}
      == {(d, "Hourly") for d in E.DATASETS}
      and [n for e in cat["elements"] if e["key"] == "sde" for n in e["not_offered"]] == [])
check("catalog: the highest and lowest temperature is the one choice of days, and its months come from hours; the "
      "depth of the snow comes from hours at every time step of ERA5, and from ERA5-Land's own monthly means",
      [e["key"] for e in cat["elements"] if e["of_days"]] == ["t2m_extremes"]
      and all({"dataset": d, "time_step": "Monthly"} in e["from_hours"] for e in cat["elements"]
              if e["key"] == "t2m_extremes" for d in E.DATASETS)
      and [[(n["dataset"], n["time_step"]) for n in e["from_hours"] if n["time_step"] == "Monthly"]
           for e in cat["elements"] if e["key"] == "sde"] == [[("ERA5", "Monthly")]])
wind = [e for e in cat["elements"] if e["key"] == "wind10"][0]
check("catalog: the wind is worked out from hours everywhere but the months of ERA5, and has no steadiness by the hour",
      {"dataset": "ERA5", "time_step": "Monthly"} not in wind["from_hours"] and len(wind["from_hours"]) == 5
      and [v["time_steps"] for v in wind["variables"] if v["code"] == "steady10"] == [["Daily", "Monthly"]])
check("catalog: a wind variable that is written by the hour says what an hourly value is, and the ones taken from "
      "Copernicus's monthly means say so", all(("Hourly" in v["time_steps"]) == bool(v["hourly_note"])
                                               for v in wind["variables"])
      and all("Copernicus's own monthly mean" in v["monthly_product_note"] for v in wind["variables"] if v["code"] != "steady10")
      and all(v["hourly_note"] != v["note"] for v in wind["variables"]))


# ---- made-up winds ----------------------------------------------------------------------------------------
LATS, LONS = [40.0, 39.75, 39.5], [-97.0, -96.75, -96.5, -96.25]
hrs = list(range(H(datetime.datetime(2025, 1, 1)), H(datetime.datetime(2025, 1, 1)) + 5))
U, V = truth(E.PARAM_U10, hrs, LATS, LONS), truth(E.PARAM_V10, hrs, LATS, LONS)
U[2, 1, 2] = np.nan
p = os.path.join(work, "plain.nc")
write_nc(p, hrs, LATS, LONS, [("u10", E.PARAM_U10, U), ("v10", E.PARAM_V10, V)])
f = E.read_fields(p)
check("reading: both variables, by Copernicus's numbers", sorted(x.param for x in f) == [165, 166])
fu = [x for x in f if x.param == 165][0]
check("reading: hours, cells and values as written", list(fu.hours) == hrs and list(fu.lats) == LATS
      and list(fu.lons) == LONS and np.array_equal(fu.data, U, equal_nan=True) and np.isnan(fu.data[2, 1, 2]))
p2 = os.path.join(work, "turned.nc")
write_nc(p2, hrs, LATS, LONS, [("u10", E.PARAM_U10, U)], lat_up=True, lon_360=True, units="hours since 2025-01-01 00:00:00")
fu2 = E.read_fields(p2)[0]
check("reading: rows south to north, longitudes of 0 to 360 and another clock give the same", list(fu2.hours) == hrs
      and list(fu2.lats) == LATS and np.allclose(fu2.lons, LONS) and np.array_equal(fu2.data, U, equal_nan=True))
pz = os.path.join(work, "two.zip")
pv = os.path.join(work, "v_only.nc")
write_nc(pv, hrs, LATS, LONS, [("v10", E.PARAM_V10, V)], units="days since 2025-01-01 00:00:00")
with zipfile.ZipFile(pz, "w") as z:
    z.write(p2, "10m_u_component_of_wind_stream-oper.nc")
    z.write(pv, "10m_v_component_of_wind_0.nc")
    z.writestr("readme.txt", "not data")
fz = E.read_fields(pz)
check("reading: a zip file of netCDF files", sorted(x.param for x in fz) == [165, 166]
      and np.array_equal([x for x in fz if x.param == 166][0].data, V))
p3 = os.path.join(work, "members.nc")
write_nc(p3, hrs, LATS, LONS, [("u10", E.PARAM_U10, U)], extra_dim=1)
check("reading: one more dimension of length 1 is dropped", np.array_equal(E.read_fields(p3)[0].data, U, equal_nan=True))
write_nc(p3, hrs, LATS, LONS, [("u10", E.PARAM_U10, U)], extra_dim=2)
raises("reading: a layout the tool does not know is refused, not guessed at", E.Era5Error, lambda: E.read_fields(p3),
       "does not know")
with open(os.path.join(work, "junk.nc"), "wb") as fh:
    fh.write(b"this is no netCDF file")
raises("reading: a file that is no netCDF file", E.Era5Error, lambda: E.read_fields(os.path.join(work, "junk.nc")),
       "could not be read")

# ---- hours waiting to become time steps -------------------------------------------------------------------
st = E.HourStore()
later = E.read_fields(p)
for x in later:
    x.hours = x.hours + 5
st.feed(later)
st.feed(E.read_fields(p))
st.feed(E.read_fields(p))                                    # the same hours twice
b = st.block(hrs[0], 10)
check("store: files fed out of order and twice make one run of hours", len(st.t) == 10 and b is not None
      and np.array_equal(b[165][:5], U, equal_nan=True) and np.array_equal(b[165][5:], U, equal_nan=True))
check("store: a block with an hour missing is not given", st.block(hrs[0] - 1, 3) is None and st.block(hrs[0] + 8, 3) is None)
st.forget(hrs[0] + 7)
check("store: hours that are done with are let go", len(st.t) == 3 and st.block(hrs[0] + 7, 3) is not None
      and st.last() == hrs[0] + 9)

# ---- the wind arithmetic ----------------------------------------------------------------------------------
got = E._wind_values(E.WIND.codes, np.array([[-3.0, 0.0, 3.0, 0.0, 0.0]]), np.array([[0.0, -4.0, 0.0, 2.0, 0.0]]),
                     np.array([[3.0, 5.0, 6.0, 2.0, 0.0]]))
check("wind: air moving west comes from the east (90), moving south from the north (0)",
      np.allclose(got["wd10"][0, :4], [90.0, 0.0, 270.0, 180.0]), str(got["wd10"]))
check("wind: a calm has no direction and no steadiness, never north", np.isnan(got["wd10"][0, 4]) and np.isnan(got["steady10"][0, 4]))
check("wind: steadiness is the speed of the mean wind over the mean speed", np.allclose(got["steady10"][0, :4], [1.0, 0.8, 0.5, 1.0]))
got = E._wind_values(E.WIND.codes, np.array([[5.0]]), np.array([[0.0]]), np.array([[4.99]]))
check("wind: steadiness never passes 1", got["steady10"][0, 0] == 1.0)
blk = {165: np.array([[[3.0]], [[-3.0]], [[0.0]], [[0.0]]]), 166: np.array([[[0.0]], [[0.0]], [[4.0]], [[4.0]]])}
got = E.WIND.from_hours(blk, E.STEP_DAILY, E.SET_ERA5, 0, 4, 0)
check("wind: the mean speed is the mean of the hourly speeds, not the speed of the mean wind",
      abs(got["ws10"][0, 0] - 3.5) < 1e-12 and abs(got["v10"][0, 0] - 2.0) < 1e-12 and abs(got["u10"][0, 0]) < 1e-12
      and abs(got["wd10"][0, 0] - 180.0) < 1e-9 and abs(got["steady10"][0, 0] - 2.0 / 3.5) < 1e-12)
got = E.WIND.from_hours({165: blk[165][:1], 166: blk[166][:1]}, E.STEP_HOURLY, E.SET_ERA5, 0, 1, 0)
check("wind: an hour has speed, direction and components, and no steadiness",
      sorted(got) == ["u10", "v10", "wd10", "ws10"] and got["ws10"][0, 0] == 3.0 and got["wd10"][0, 0] == 270.0)
check("wind: u and v at 10 m are written at every time step", all(
    {"u10", "v10"} <= {v.code for v in E.WIND.outputs(t)} and all(v.height == 10.0 for v in E.WIND.outputs(t))
    for t in E.TIME_STEPS))


# ---- a stand-in for the Climate Data Store ----------------------------------------------------------------
BOX = (-96.9, 38.3, -96.2, 38.6)                               # near Topeka; its days' clock is UTC-6
said, warned, bar = [], [], []
kw = dict(say=said.append, warn=warned.append, step=lambda pc, text: bar.append((pc, text)),
          today=datetime.date(2026, 12, 4))

# ---- a run: days from hours -------------------------------------------------------------------------------
fake = Fake()
out_nc = os.path.join(work, "daily.nc")
out = E.build(out_nc, BOX, E.SET_ERA5, E.STEP_DAILY, "wind10", "2024-12-30", "2025-01-02", service=fake, **kw)
got, attrs, va = read_out(out_nc)
win = out["window"]
lats, lons = win.lat_centers(), win.lon_centers()
check("days: the file is there and its part file is gone", os.path.isfile(out_nc) and not os.path.exists(out_nc + ".part"))
check("days: the days' clock comes from the longitude and is said", out["offset"] == -6 and attrs["days_clock"] == "UTC-6"
      and any("UTC-6" in t for t in said))
check("days: two requests, in the order of time, each for no more days of hours than the days' clock needs", [
    (d, i["year"], i["month"], i["day"]) for d, i in fake.sent] == [
    ("reanalysis-era5-single-levels", ["2024"], ["12"], ["30", "31"]),
    ("reanalysis-era5-single-levels", ["2025"], ["01"], ["01", "02", "03"])],
    str([(i["year"], i["month"], i["day"]) for _d, i in fake.sent]))
check("days: the bar names the days of a request for part of a month", any(
    "(2024, month 12, days 30 to 31)" in t for _p, t in bar), str([t for _p, t in bar][:4]))
check("days: the request names the rectangle by its outermost cell centers, as north, west, south, east",
      fake.sent[0][1]["area"] == [38.75, -97.25, 38.0, -96.0] and fake.sent[0][1]["variable"] == [E.NAME_U10, E.NAME_V10]
      and fake.sent[0][1]["data_format"] == "netcdf" and len(fake.sent[0][1]["time"]) == 24, str(fake.sent[0][1]["area"]))
ok = True
for k, day in enumerate(["2024-12-30", "2024-12-31", "2025-01-01", "2025-01-02"]):
    d0 = datetime.datetime.strptime(day, "%Y-%m-%d")
    want = expect(H(d0) + 6, 24, lats, lons)
    for code in ("ws10", "wd10", "u10", "v10", "steady10"):
        ok = ok and np.allclose(got[code][k], want[code], atol=2e-4)
check("days: every value is the one worked out from the 24 hours of the day's own clock, across the turn of the year", ok)
check("days: the time steps are named by their dates", np.array_equal(
    got["time"], [(datetime.datetime(2024, 12, 30) - datetime.datetime(1900, 1, 1)).days + i for i in range(4)])
    and np.array_equal(got["time_bnds"][:, 1] - got["time_bnds"][:, 0], [1, 1, 1, 1])
    and va["time"]["units"] == E.DAY_UNITS and "bounds" not in va["time"])
check("days: the cells' centers, edges and areas", np.allclose(got["lat"], lats) and np.allclose(got["lon"], lons)
      and np.allclose(got["lat_bnds"][0], [lats[0] - 0.125, lats[0] + 0.125])
      and np.allclose(got["lon_bnds"][0], [lons[0] - 0.125, lons[0] + 0.125])
      and abs(float(got["cell_area"][0, 0]) - E.cell_areas_km2([lats[0] + 0.125, lats[0] - 0.125], 0.25)[0]) < 0.01)
check("days: u and v say their height and their meaning", va["u10"]["height_above_surface_m"] == 10.0
      and va["u10"]["standard_name"] == "eastward_wind" and va["v10"]["standard_name"] == "northward_wind"
      and va["wd10"]["standard_name"] == "wind_from_direction" and va["u10"]["units"] == "m s-1")
check("days: the file says what made it and where the values came from", attrs["made_with"] == E.MADE_WITH
      and "10.0000/made.up" in attrs["source"] and "CC-BY" in attrs["license"] and "changed by this tool" in attrs["comment"])
check("days: the credit holds the two sentences Copernicus asks for where its data were changed, with the year of the run",
      "Contains modified Copernicus Climate Change Service information 2026." in attrs["comment"]
      and "Neither the European Commission nor ECMWF is responsible for any use" in attrs["comment"]
      and attrs["comment"] == out["citation"], attrs["comment"][-260:])
check("days: the statistics file beside it holds every variable", os.path.isfile(out_nc + ".aux.xml")
      and all(c in open(out_nc + ".aux.xml").read() for c in ("/ws10 ", "/wd10 ", "/steady10 ")))
check("days: nothing missing, nothing warned, the bar ends at 100 and never goes back", not out["missing"] and not warned
      and bar[-1][0] == 100 and all(bar[i][0] <= bar[i + 1][0] for i in range(len(bar) - 1)))
check("days: the bar says which request is waited for", any("Request 2 of 2" in t and "queue" in t for _p, t in bar))
check("days: each variable says it is worked out from the day's hours, the time says whose clock, and two requests "
      "are said to go one at a time", va["ws10"]["comment"] == "The mean of the hourly wind speeds."
      and va["u10"]["comment"].endswith("The mean of the hourly values.") and out["clock"] == "UTC-6"
      and "UTC-6 (the local standard time of the study area's middle" in va["time"]["comment"]
      and "2 requests to Copernicus, sent one at a time, each waiting its turn in Copernicus's queue" in said[1], said[1])
check("the time's note: a clock the user chose is not said to come from the longitude; a month is a month of UTC "
      "whatever clock is given (Jeff's decision of 5 December 2026)",
      "clock UTC-7. The" in E.time_note(E.STEP_DAILY, -7) and "longitude" in E.time_note(E.STEP_DAILY, -7, True)
      and E.time_note(E.STEP_MONTHLY, 2) == E.time_note(E.STEP_MONTHLY, 0)
      and "one month of UTC (Copernicus's own clock)" in E.time_note(E.STEP_MONTHLY, 2)
      and "UTC+2" not in E.time_note(E.STEP_MONTHLY, 2) and "hour of UTC" in E.time_note(E.STEP_HOURLY, 5))
md = E.metadata_parts(out)
check("days: the metadata names the variables, the clock, the source and that a reanalysis is no measurement",
      "Wind steadiness" in md["description"] and "UTC-6" in md["description"] and "not measurements" in md["description"]
      and "10.0000/made.up" in md["credits"] and "CC-BY" in md["accessConstraints"])

# ---- a run: months of ERA5 from Copernicus's own monthly means ---------------------------------------------
fake = Fake()
out_nc = os.path.join(work, "monthly.nc")
out = E.build(out_nc, BOX, E.SET_ERA5, E.STEP_MONTHLY, "wind10", "2023-11-20", "2025-02-03", service=fake, **kw)
got, attrs, va = read_out(out_nc)
check("months: sixteen months", out["periods"] == 16 and out["first"] == "2023-11" and out["last"] == "2025-02")
check("months: three requests to the monthly product (the end of 2023, all of 2024, the start of 2025), with the speed",
      [(d, i["year"], i["month"]) for d, i in fake.sent] == [
          ("reanalysis-era5-single-levels-monthly-means", ["2023"], ["11", "12"]),
          ("reanalysis-era5-single-levels-monthly-means", ["2024"], ["%02d" % m for m in range(1, 13)]),
          ("reanalysis-era5-single-levels-monthly-means", ["2025"], ["01", "02"])]
      and fake.sent[0][1]["variable"] == [E.NAME_U10, E.NAME_V10, E.NAME_SPEED10]
      and fake.sent[0][1]["product_type"] == ["monthly_averaged_reanalysis"] and "day" not in fake.sent[0][1])
ok = True
for k, (y, m) in enumerate([(2023, 11), (2023, 12)] + [(2024, i) for i in range(1, 13)] + [(2025, 1), (2025, 2)]):
    h0 = H(datetime.datetime(y, m, 1))
    hh = list(range(h0, h0 + calendar.monthrange(y, m)[1] * 24))
    want = E.WIND.from_month({p: month_truth(p, hh, lats, lons) for p in (165, 166, 207)}, E.STEP_MONTHLY,
                             E.SET_ERA5, y, m)
    for code in want:
        ok = ok and np.allclose(got[code][k], want[code], atol=2e-4)
check("months: every value follows from Copernicus's monthly u, v and speed", ok)
check("months: a step is named by the first day of its month", got["time"][0] == (
    datetime.datetime(2023, 11, 1) - datetime.datetime(1900, 1, 1)).days and got["time_bnds"][1, 1] - got["time_bnds"][1, 0] == 31)
md = E.metadata_parts(out)
check("months: the values are said to be Copernicus's own monthly means, and the months to be months of UTC",
      va["ws10"]["comment"] == "Copernicus's own monthly mean of the wind speed."
      and va["u10"]["comment"].endswith("Copernicus's own monthly mean.")
      and va["wd10"]["comment"].startswith("The direction of Copernicus's own monthly mean eastward")
      and va["steady10"]["comment"].startswith("The speed of the mean") and attrs["days_clock"] == "UTC"
      and out["clock"] == "UTC" and out["offset"] == 0 and "one month of UTC (Copernicus's own clock)" in va["time"]["comment"]
      and "Copernicus's own monthly mean of the wind speed" in md["description"]
      and "mean of the hourly" not in md["description"] and "longitude alone" not in md["description"],
      str((va["ws10"]["comment"], attrs["days_clock"], out["offset"], va["time"]["comment"])))

# ---- a run: months of ERA5-Land, which has no ready speed, from hours ----------------------------------------
fake = Fake()
out_nc = os.path.join(work, "land_monthly.nc")
out = E.build(out_nc, (10.02, 45.0, 10.13, 45.1), E.SET_LAND, E.STEP_MONTHLY, "wind10", "2025-01-01", "2025-02-28",
              day_offset=5, service=fake, **kw)                  # a clock is given, and a month is a month of UTC all the same
got, attrs, va = read_out(out_nc)
lw = out["window"]
check("land: the hourly product of ERA5-Land is asked, without the names it does not take",
      fake.sent[0][0] == "reanalysis-era5-land" and "product_type" not in fake.sent[0][1]
      and fake.sent[0][1]["variable"] == [E.NAME_U10, E.NAME_V10] and fake.sent[0][1]["month"] == ["01", "02"])
want = expect(H(datetime.datetime(2025, 2, 1)), 28 * 24, lw.lat_centers(), lw.lon_centers(), E.STEP_MONTHLY)
check("land: February is the mean of its 672 hours on cells of a tenth of a degree",
      all(np.allclose(got[c][1], want[c], atol=2e-4) for c in want) and abs(lw.cell - 0.1) < 1e-12)
check("land: a month worked out from hours says so, and is a month of UTC though another clock was given",
      va["ws10"]["comment"] == "The mean of the hourly wind speeds." and attrs["days_clock"] == "UTC"
      and out["clock"] == "UTC" and out["offset"] == 0 and not out["by_longitude"]
      and "one month of UTC (Copernicus's own clock)" in va["time"]["comment"]
      and any("months of UTC" in t for t in said) and not any("UTC+5" in t for t in said))
# the stand-in prices these two months of hours at 17,856, which the engine reads as a wait of about 20 minutes
check("a long wait: a run expected to wait more than 15 minutes is warned of, with the wait and the way to shorten it",
      out["expected_seconds"] > 15 * 60 and len(warned) == 1 and warned[0].startswith(
          "This looks like a long wait: about 20 minutes for the one request.")
      and "can be cancelled at any time" in warned[0], str(warned))
del warned[:]

# ---- a run: hours --------------------------------------------------------------------------------------------
fake = Fake()
out_nc = os.path.join(work, "hourly.nc")
n_said = len(said)
out = E.build(out_nc, BOX, E.SET_ERA5, E.STEP_HOURLY, "wind10", "2025-03-01", "2025-03-02", service=fake, **kw)
got, attrs, va = read_out(out_nc)
md = E.metadata_parts(out)
check("hours: each value is said to be the value at its hour, the clock is UTC, and one request is one request",
      va["ws10"]["comment"].startswith("The wind speed at that hour") and va["u10"]["comment"].endswith("The value at that hour.")
      and va["v10"]["comment"].endswith("The value at that hour.")
      and va["wd10"]["comment"].startswith("The direction of the wind at that hour.") and attrs["days_clock"] == "UTC"
      and out["clock"] == "UTC" and out["offset"] == 0
      and "one request to Copernicus, which waits its turn in Copernicus's queue" in said[n_said + 1]
      and "one at a time" not in said[n_said + 1] and not any("midnight" in t for t in said[n_said:])
      and "at that hour" in md["description"] and "mean of the hourly" not in md["description"],
      str((va["ws10"]["comment"], attrs["days_clock"], out["offset"], said[n_said])))
h0 = H(datetime.datetime(2025, 3, 1))
want = expect(h0 + 30, 1, lats, lons, E.STEP_HOURLY)
check("hours: 48 steps, each an hour of UTC, with speed, direction, u and v and no steadiness",
      out["periods"] == 48 and "steady10" not in got and va["time"]["units"] == E.HOUR_UNITS
      and np.array_equal(got["time"], np.arange(h0, h0 + 48)) and all(np.allclose(got[c][30], want[c], atol=2e-4) for c in want))
check("hours: u and v are the source's own values", np.allclose(got["u10"], truth(165, range(h0, h0 + 48), lats, lons), atol=1e-6))
check("hours: final values are not called preliminary", out["preliminary"] == [] and "preliminary_values" not in attrs
      and "Preliminary" not in md["description"] and not warned)

# ---- the newest months: values Copernicus marks as preliminary ---------------------------------------------------
fake = Fake(prelim_from=H(datetime.datetime(2025, 3, 2, 6)))
out_nc = os.path.join(work, "prelim_hours.nc")
out = E.build(out_nc, BOX, E.SET_ERA5, E.STEP_HOURLY, "wind10", "2025-03-01", "2025-03-02", service=fake, **kw)
got, attrs, va = read_out(out_nc)
check("preliminary: the hours Copernicus marks so are counted, named in a warning, and written in the file and its metadata",
      len(out["preliminary"]) == 18 and out["preliminary"][0] == "2025-03-02 06:00"
      and attrs.get("preliminary_values", "").startswith(
          "18 of the 48 time steps (the first of them 2025-03-02 06:00) hold preliminary values")
      and len(warned) == 1 and "18 of the 48 time steps" in warned[0] and "Run again in a few months" in warned[0]
      and "Preliminary values." in E.metadata_parts(out)["description"]
      and np.allclose(got["u10"], truth(165, range(h0, h0 + 48), lats, lons), atol=1e-6),
      str((len(out["preliminary"]), attrs.get("preliminary_values"), warned)))
del warned[:]
fake = Fake(prelim_from=H(datetime.datetime(2025, 3, 2, 5)))
out = E.build(os.path.join(work, "prelim_days.nc"), BOX, E.SET_ERA5, E.STEP_DAILY, "wind10", "2025-03-01", "2025-03-02",
              service=fake, **kw)
check("preliminary: a day with one preliminary hour in it is preliminary (here the last hour of the first day, on its "
      "own clock)", out["preliminary"] == ["2025-03-01", "2025-03-02"] and "All 2 time steps hold preliminary" in warned[0],
      str((out["preliminary"], warned)))
del warned[:]
fake = Fake(prelim_from=H(datetime.datetime(2025, 2, 1)))
out = E.build(os.path.join(work, "prelim_months.nc"), BOX, E.SET_ERA5, E.STEP_MONTHLY, "wind10", "2025-01-01", "2025-02-28",
              service=fake, **kw)
check("preliminary: a month of Copernicus's monthly means that is marked so, in a file of two months",
      out["preliminary"] == ["2025-02"] and "One of the 2 time steps (2025-02) holds preliminary" in warned[0],
      str((out["preliminary"], warned)))
del warned[:]
out = E.build(os.path.join(work, "prelim_month.nc"), BOX, E.SET_ERA5, E.STEP_MONTHLY, "wind10", "2025-02-01", "2025-02-28",
              service=fake, **kw)
check("preliminary: ... and in a file of one month, where the mark is a single value",
      out["preliminary"] == ["2025-02"] and warned[0].startswith("The time step holds preliminary values"),
      str((out["preliminary"], warned)))
del warned[:]
plain = os.path.join(work, "no_mark.nc")
write_nc(plain, [h0, h0 + 1], lats, lons, [("u10", 165, truth(165, [h0, h0 + 1], lats, lons))])
ds_ = __import__("netCDF4").Dataset(plain, "a")
ds_.renameVariable("expver", "something_else")
ds_.close()
check("preliminary: a file without the mark is read, and nothing in it is called preliminary",
      not E.read_fields(plain)[0].prelim.any())

# ---- requests no larger than Copernicus allows -----------------------------------------------------------------
fake = Fake(limit=100000.0)                                  # here a year of two hourly variables does not fit
asks = E.plan_asks("reanalysis-era5-single-levels", E.KIND_HOURLY, [E.NAME_U10, E.NAME_V10],
                   [(y, m) for y in (2023, 2024, 2025) for m in range(1, 13)], [1, 2, 3, 4], fake)
check("size: three years of hours are cut until each request is under the limit, and stay in the order of time",
      all(fake.cost(a.dataset_id, a.inputs())[0] <= 100000.0 for a in asks) and len(asks) == 6
      and [a.first() for a in asks] == sorted(a.first() for a in asks)
      and sorted((y, m) for a in asks for y in a.years for m in a.months) == [(y, m) for y in (2023, 2024, 2025) for m in range(1, 13)],
      str([a.words() for a in asks]))
asks = E.plan_asks("x-monthly", E.KIND_MONTHLY, ["a"], [(y, m) for y in range(1950, 2025) for m in range(1, 13)],
                   [1, 2, 3, 4], Fake())
check("size: 75 years of monthly means are one request", len(asks) == 1 and len(asks[0].years) == 75)
asks = E.plan_asks("x", E.KIND_HOURLY, ["a"], [(2020, 6), (2021, 6), (2023, 6), (2024, 6)], [1, 2, 3, 4], Fake())
check("size: years with a gap between them are asked run by run", [a.years for a in asks] == [[2020, 2021], [2023, 2024]])
asks = E.plan_asks("x", E.KIND_HOURLY, ["a", "b"], [(2025, 1)], [1, 2, 3, 4], Fake(limit=3000.0))
check("size: a month too large is cut into runs of days", len(asks) > 1 and all(len(a.months) == 1 for a in asks)
      and sorted(d for a in asks for d in a.days) == E.ALL_DAYS)
raises("size: one day too large is said in plain words", E.Era5Error, lambda: E.plan_asks(
    "x", E.KIND_HOURLY, ["a"], [(2025, 1)], [1, 2, 3, 4], Fake(limit=10.0)), "smaller study area")
mm, part = E.months_and_days(H(datetime.datetime(2024, 1, 15, 7)), H(datetime.datetime(2024, 3, 10, 6)))
check("size: a first and a last month needed in part are named by their days", mm == [(2024, 1), (2024, 2), (2024, 3)]
      and part == {(2024, 1): ["%02d" % d for d in range(15, 32)], (2024, 3): ["%02d" % d for d in range(1, 11)]})
asks = E.plan_asks("x", E.KIND_HOURLY, ["a"], mm, [1, 2, 3, 4], Fake(), days=part)
check("size: ... and are requests of their own, in the order of time, around the whole months",
      [(a.months, len(a.days)) for a in asks] == [([1], 17), ([2], 31), ([3], 10)], str([a.words() for a in asks]))
mm, part = E.months_and_days(H(datetime.datetime(2024, 2, 1, 0)), H(datetime.datetime(2024, 2, 29, 23)))
check("size: a whole month, a leap February too, is asked for whole", part == {} and mm == [(2024, 2)])
mm, part = E.months_and_days(H(datetime.datetime(2025, 6, 3, 5)), H(datetime.datetime(2025, 6, 4, 4)))
check("size: a day and a half inside one month is one request of two days", part == {(2025, 6): ["03", "04"]})
asks = E.plan_asks("x", E.KIND_HOURLY, ["a", "b"], [(2024, m) for m in range(1, 13)], [1, 2, 3, 4], Fake(),
                   cells=239 * 103)
check("size: a year of hours on a large study area is cut so that no file is too large to read at once",
      len(asks) == 12 and all(a.values(239 * 103) <= E.MAX_REQUEST_VALUES for a in asks), str([a.words() for a in asks]))
raises("size: one day too large to read at once is said in plain words", E.Era5Error, lambda: E.plan_asks(
    "x", E.KIND_HOURLY, ["a", "b"], [(2025, 1)], [1, 2, 3, 4], Fake(), cells=3600 * 1801), "smaller study area")
# (independent review, 2026-12-25: the list of days 01 to 31 was halved as it stood, so a February on a large study
# area came down to a request for the days 30 and 31, and the run crashed after its first download)
for year_, last_ in ((2025, 28), (2024, 29)):
    asks = E.plan_asks("x", E.KIND_HOURLY, ["a", "b", "c", "d"], [(year_, 2)], [1, 2, 3, 4], Fake(), cells=140000)
    days_ = [d for a in asks for d in a.days]
    check("size: a February of %d cut into runs of days asks for each of its %d days once, and for no day it lacks"
          % (year_, last_), len(asks) > 4 and sorted(days_) == ["%02d" % d for d in range(1, last_ + 1)]
          and all(a.fields() > 0 and a.values(140000) <= E.MAX_REQUEST_VALUES for a in asks), str([a.words() for a in asks]))
check("180 degrees: two points at 179.6 E and 178.8 W lie across it; so do the Aleutians in two parts",
      E.lies_across_180([(179.6, 179.6), (-178.8, -178.8)]) and E.lies_across_180([(172.0, 180.0), (-180.0, -165.0)]))
check("180 degrees: one stretch, two stretches with the usual gap the widest, and features spread round the globe "
      "(no gap of 180 degrees) do not",
      not E.lies_across_180([(-112.0, -110.0)]) and not E.lies_across_180([(-112.0, -110.0), (-100.0, -95.0)])
      and not E.lies_across_180([(-170.0, -170.0), (-60.0, -60.0), (30.0, 30.0), (120.0, 120.0), (175.0, 175.0)])
      and not E.lies_across_180([(-170.0, -60.0), (30.0, 175.0)]))
asks = E.plan_asks("x", E.KIND_HOURLY, ["a"], [(y, 1) for y in (2021, 2022, 2023)], [1, 2, 3, 4], Fake(cost_known=False))
check("size: with no word from Copernicus on cost, hours are asked a year at a time", [a.years for a in asks] == [[2021], [2022], [2023]])

fake = Fake(limit=12000.0)
fake.cost = lambda d, i, _f=fake: (_f.__dict__.__setitem__("costed", _f.costed + 1), (
    len(i["variable"]) * len(i["year"]) * len(i["month"]) * len(i.get("day", [1])) * len(i["time"]) * 2.0, 12000.0))[1]
asks = E.plan_asks("reanalysis-era5-land", E.KIND_HOURLY, [E.NAME_U10, E.NAME_V10],
                   [(y, m) for y in range(1991, 2021) for m in range(1, 13)], [1, 2, 3, 4], fake)
check("size: thirty years of hours of ERA5-Land are 120 requests of three months, and Copernicus is asked the "
      "cost of each SHAPE of request, not of each request", len(asks) == 120 and all(len(a.months) == 3 and
      len(a.years) == 1 for a in asks) and fake.costed <= 16, "requests %d, costs asked %d" % (len(asks), fake.costed))
fake = Fake(cost_known=False)
asks = E.plan_asks("x", E.KIND_HOURLY, ["a"], [(y, m) for y in range(2000, 2010) for m in range(1, 13)], [1, 2, 3, 4], fake)
check("size: when Copernicus does not say what a request costs it is asked once, not for every request",
      fake.costed == 1 and len(asks) == 10, "costs asked %d" % fake.costed)

# ---- a look at what would be asked for ---------------------------------------------------------------------------
fake = Fake()
fake.key = None
said[:] = []
plan = E.build(None, BOX, E.SET_LAND, E.STEP_DAILY, "wind10", "2024-01-01", "2024-12-31", service=fake, plan_only=True, **kw)
check("plan: says the time steps, the cells, the requests and the size, with no key and no output file",
      plan["planned_only"] and plan["periods"] == 366 and plan["requests"] >= 1 and plan["cols"] == plan["window"].cols
      and plan["bytes_before_compression"] == 366 * plan["cols"] * plan["rows"] * 5 * 4.0 and plan["clock"] == "UTC-6"
      and plan["licence_pages"] == ["https://cds.climate.copernicus.eu/datasets/reanalysis-era5-land?tab=download#manage-licences"]
      and plan["licences"] == ["cc-by"], str({k: v for k, v in plan.items() if k != "window"}))
check("plan: nothing was asked for, checked or downloaded", not fake.sent and any("requests to Copernicus" in t
      or "one request to Copernicus" in t for t in said))
plan = E.build(os.path.join(work, "planned.nc"), BOX, E.SET_ERA5, E.STEP_MONTHLY, "wind10", "2020-01-01", "2024-12-31",
               service=Fake(), plan_only=True, **kw)
check("plan: a plan with an output file named writes no file, and monthly means of ERA5 are months of UTC",
      not os.path.exists(os.path.join(work, "planned.nc")) and plan["requests"] == 1 and plan["periods"] == 60
      and plan["clock"] == "UTC")
raises("plan: a plan is refused for the same reasons a run is", E.Era5Error, lambda: E.build(
    None, BOX, E.SET_LAND, E.STEP_DAILY, "wind10", "1949-01-01", "1949-01-02", service=Fake(), plan_only=True, **kw), "1950-01-01")

# ---- what can go wrong ----------------------------------------------------------------------------------------
def run_daily(name, service, first="2025-01-10", last="2025-01-11", **more):
    args = dict(kw)
    args.update(more)
    return E.build(os.path.join(work, name), BOX, E.SET_ERA5, E.STEP_DAILY, "wind10", first, last, service=service, **args)


def nothing_left(name):
    p_ = os.path.join(work, name)
    return not os.path.exists(p_) and not os.path.exists(p_ + ".part") and not os.path.exists(p_ + ".aux.xml")


fake = Fake(licences=("terms-of-use-cds",))
raises("licence: a licence not accepted names Copernicus's page and says the tool cannot accept it", E.Era5Error,
       lambda: run_daily("nolic.nc", fake), "datasets/reanalysis-era5-single-levels?tab=download#manage-licences")
raises("licence: ... in those words", E.Era5Error, lambda: run_daily("nolic.nc", fake), "cannot accept it for you")
check("licence: nothing was asked for and nothing written", not fake.sent and nothing_left("nolic.nc"))


class NoKey(Fake):
    key = None


fake = NoKey()
raises("key: no key saved is said before anything is asked of Copernicus", E.Era5Error, lambda: run_daily("nokey.nc", fake),
       "No Copernicus key is saved")
check("key: ... nothing at all was asked", fake.costed == 0 and not fake.sent)
fake = Fake(statuses=["accepted", "failed"])
raises("failure: a request Copernicus could not make ends the run with its reason", E.Era5Error,
       lambda: run_daily("failed.nc", fake), "Copernicus said: its reason")
fake = Fake(statuses=["accepted", "failed"])
fake.reason = ""
raises("failure: ... and says so when Copernicus gives no reason", E.Era5Error,
       lambda: run_daily("failed_silent.nc", fake), "(its word for the request: failed). Copernicus gave no reason.")
check("failure: the words of a failed request", E.failed_words("  a  b ") == "Copernicus said: a b"
      and E.failed_words(None) == E.NO_REASON and E.failed_words("") == E.NO_REASON)
check("failure: no file is left under the output's name, and the request is taken out of the queue",
      nothing_left("failed.nc") and fake.dismissed == ["job1"])
old = os.path.join(work, "kept.nc")
with open(old, "wb") as fh:
    fh.write(b"an earlier file")
fake = Fake(statuses=["accepted", "failed"])
raises("failure: ...", E.Era5Error, lambda: run_daily("kept.nc", fake))
check("failure: a file that was there before a failed run is still there", open(old, "rb").read() == b"an earlier file")
fake = Fake(statuses=["accepted"])
looks = {"n": 0}


def cancel_soon():
    looks["n"] += 1
    return looks["n"] > 6


raises("cancel: a run cancelled while it waits stops", E.Cancelled, lambda: run_daily("cancel.nc", fake, cancelled=cancel_soon))
check("cancel: nothing is left, and the waiting request is taken out of Copernicus's queue",
      nothing_left("cancel.nc") and fake.dismissed == ["job1"])
fake = Fake(statuses=["accepted"])
raises("wait: a request that never finishes is given up in plain words", E.Era5Error,
       lambda: run_daily("slow.nc", fake, max_wait_minutes=0), "taken out of Copernicus's queue")
check("wait: ... and is taken out of the queue", fake.dismissed == ["job1"] and nothing_left("slow.nc"))
gone = [H(datetime.datetime(2025, 1, 11, 9))]
fake = Fake(drop_hours=gone)
warned[:] = []
out = run_daily("gap.nc", fake)
got, _a, _v = read_out(os.path.join(work, "gap.nc"))
check("gap: a day with an hour missing has no values and is named; the other day is whole",
      out["missing"] == ["2025-01-11"] and np.all(got["ws10"][1] == E.FILL) and np.all(got["ws10"][0] != E.FILL)
      and len(warned) == 1 and "2025-01-11" in warned[0])
fake = Fake(ends="2025-01-10")
warned[:] = []
out = run_daily("short.nc", fake, last="2025-03-01", day_offset=0)
check("dates: a last date beyond what Copernicus has is cut back, and said", out["last"] == "2025-01-10" and out["periods"] == 1
      and any("reaches only to 2025-01-10" in t for t in warned))
fake = Fake(ends="2025-01-10")
warned[:] = []
out = run_daily("short6.nc", fake, first="2025-01-09", last="2025-03-01")
check("dates: a day whose last hours (on its own clock) Copernicus does not have yet is left out, and said",
      out["last"] == "2025-01-09" and out["periods"] == 1 and any("left out" in t and "2025-01-10" in t for t in warned)
      and fake.sent[0][1]["day"] == ["09", "10"], str(warned))
raises("dates: no time step that Copernicus holds whole", E.Era5Error, lambda: run_daily(
    "none.nc", Fake(ends="2025-01-10"), first="2025-01-10", last="2025-01-10"), "does not hold all the hours")
warned[:] = []
out = E.build(os.path.join(work, "first.nc"), (144.0, -38.0, 145.0, -37.0), E.SET_ERA5, E.STEP_DAILY, "wind10",
              "1940-01-01", "1940-01-03", service=Fake(), **kw)
check("dates: east of Greenwich the dataset's first day began before the dataset does, and is left out",
      out["offset"] == 10 and out["first"] == "1940-01-02" and out["periods"] == 2 and any("1940-01-01" in t for t in warned))
raises("dates: a first date beyond what Copernicus has", E.Era5Error, lambda: run_daily("late.nc", Fake(ends="2025-01-01")),
       "reaches only to")
raises("dates: a first date before the dataset begins", E.Era5Error, lambda: run_daily("early.nc", Fake(), first="1939-12-31"),
       "begins on 1940-01-01")
raises("dates: ERA5-Land begins in 1950", E.Era5Error, lambda: E.build(
    os.path.join(work, "l.nc"), BOX, E.SET_LAND, E.STEP_DAILY, "wind10", "1949-06-01", "1949-06-02", service=Fake(), **kw), "1950-01-01")
raises("size: a request larger than allowed is refused before anything is asked for", E.Era5Error,
       lambda: run_daily("big.nc", Fake(), first="1940-01-01", last="2025-12-31", max_gb=0.00001), "more than the")
raises("output: a name that is no netCDF file", E.Era5Error, lambda: run_daily("out.tif", Fake()), ".nc")
raises("output: a geodatabase is no place for a netCDF file", E.Era5Error, lambda: E.build(
    os.path.join(work, "x.gdb", "wind.nc"), BOX, service=Fake(), date_from="2025-01-01", date_to="2025-01-02", **kw), "geodatabase")


class Wrong(Fake):
    def fetch(self, href, path, size=None, cancelled=None, progress=None):
        write_nc(path, [H(datetime.datetime(2025, 1, 10))], [50.0], [0.0], [("u10", 165, np.zeros((1, 1, 1), "f4")),
                                                                              ("v10", 166, np.zeros((1, 1, 1), "f4"))])
        return 1


raises("answer: a file on other cells than were asked for is refused", E.Era5Error, lambda: run_daily("wrong.nc", Wrong()),
       "not on the cells")
check("answer: ... and leaves nothing", nothing_left("wrong.nc"))

# ---- a run across the 180th meridian ----------------------------------------------------------------------------
ACROSS = (179.6, -18.0, 181.2, -17.0)                           # two points 1.6 degrees apart, one on each side
for wrapped_, form_ in ((False, "longitudes running on past 180, as SEEN"),
                        (True, "longitudes between -180 and 180, a form not seen")):
    fake = Fake()
    fake.wrap_lons = wrapped_
    out_nc = os.path.join(work, "across%d.nc" % wrapped_)
    try:
        out = E.build(out_nc, ACROSS, E.SET_ERA5, E.STEP_DAILY, "wind10", "2025-01-10", "2025-01-11", day_offset=0,
                      service=fake, **kw)
    except E.Era5Error as e_:
        check("across 180 degrees (%s): the run is made" % form_, False, str(e_)[:150])
        continue
    got, _a, _v = read_out(out_nc)
    wn = out["window"]
    want = expect(H(datetime.datetime(2025, 1, 10)), 24, wn.lat_centers(), wn.lon_centers())
    check("across 180 degrees (%s): ONE request, for north -16.75, west 179.25, south -18.25, east -178.5" % form_,
          len(fake.sent) == 1 and fake.sent[0][1]["area"] == [-16.75, 179.25, -18.25, -178.5], str(fake.sent[0][1]["area"]))
    check("across 180 degrees (%s): the file is one piece whose longitudes run from 179.25 on past 180 to 181.5" % form_,
          np.allclose(got["lon"], [179.25 + i * 0.25 for i in range(10)]) and got["lon_bnds"][0][0] == 179.125
          and got["lon_bnds"][-1][1] == 181.625, str(got["lon"]))
    check("across 180 degrees (%s): every cell has the value of its own meridian" % form_,
          all(np.allclose(got[c][0], want[c], atol=2e-4) for c in want)
          and not np.allclose(got["ws10"][0][:, :5], got["ws10"][0][:, 5:], atol=2e-4))


# ---- a failure at Copernicus that may pass (Jeff, 25 December 2026: go on asking, say so, and let me cancel) ------
def passing_error(text, code=503, passing=True):
    try:
        return E.Era5Error(text, code, passing, "a made-up cause")
    except TypeError:                                            # an engine from before 25 December 2026
        return E.Era5Error(text, code)


class Shaky(Fake):
    """A Climate Data Store that does not answer some of what it is asked."""
    give_up_after = 30.0
    trouble_waits = (0.02,)
    fetch_waits = (0,)

    def __init__(self, fail_status=(), fail_results=0, fail_fetch=0, fail_submit=False, code=503, passing=True,
                 gone=None, **more):
        Fake.__init__(self, **more)
        self.fail_status = set(fail_status)                      # the looks, counted from 1, that get no answer
        self.fail_results, self.fail_fetch, self.fail_submit = fail_results, fail_fetch, fail_submit
        self.code, self.passing, self.gone = code, passing, gone
        self.asked_status = self.asked_results = self.fetched = self.submitted = 0

    def submit(self, dataset_id, inputs):
        self.submitted += 1
        if self.fail_submit:
            raise passing_error("made-up failure of the sending", self.code, self.passing)
        return Fake.submit(self, dataset_id, inputs)

    def status(self, job):
        self.asked_status += 1
        if self.asked_status in self.fail_status:
            raise passing_error("made-up failure of a question", self.code, self.passing)
        return Fake.status(self, job)

    def results(self, job):
        self.asked_results += 1
        if self.asked_results <= self.fail_results:
            raise passing_error("made-up failure of the question for the file", self.code, self.passing)
        return Fake.results(self, job)

    def fetch(self, href, path, size=None, cancelled=None, progress=None):
        self.fetched += 1
        if self.fetched <= self.fail_fetch:
            raise passing_error("made-up failure of the download", self.code, self.passing)
        return Fake.fetch(self, href, path, size, cancelled, progress)

    def dismiss(self, job):
        Fake.dismiss(self, job)
        return self.gone


def attempt(name, service, **more):
    """(what the run gave, or the error it ended in)."""
    try:
        return run_daily(name, service, **more), None
    except BaseException as e_:                                  # noqa: BLE001
        return None, e_


calm, _e = attempt("calm.nc", Fake())
calm_values = read_out(os.path.join(work, "calm.nc"))[0]["ws10"]
fake = Shaky(fail_status=(2, 3, 4))
said[:], warned[:], bar[:] = [], [], []
out, err = attempt("shaky.nc", fake)
check("a passing failure: three questions about a request that get no answer do not end the run",
      err is None and out is not None and np.array_equal(read_out(os.path.join(work, "shaky.nc"))[0]["ws10"], calm_values),
      repr(err)[:150])
check("a passing failure: the request is sent ONCE, and the questions go on until one is answered",
      fake.submitted == 1 and len(fake.sent) == 1 and fake.asked_status >= 5, (fake.submitted, fake.asked_status))
told = [x for x in warned if "A question to Copernicus about the request for" in x]
check("a passing failure: it is said once, with what the tool does, for how long, and that the run can be cancelled",
      len(told) == 1 and "not sent a second time" in told[0] and "for up to 30 seconds" in told[0]
      and "cancel the run at any time" in told[0] and "a made-up cause" in told[0], str(warned)[:300])
check("a passing failure: the progress line says that Copernicus is not answering, when it is asked again and when "
      "the run would stop", any("is not answering; asking again in" in x and "the run stops in" in x for _pc, x in bar),
      str([x for _pc, x in bar][-6:])[:300])
check("a passing failure: the run says when Copernicus answers again",
      sum("is answering again" in x for x in said) == 1, str(said)[-300:])

fake = Shaky(fail_status=range(2, 100000), gone=False)
fake.give_up_after, fake.trouble_waits = 0.4, (0.05,)
began_ = time.time()
out, err = attempt("gaveup.nc", fake)
check("a passing failure: when Copernicus has not answered for the time allowed, the run stops and says so",
      isinstance(err, E.Era5Error) and "The questions to Copernicus about the request for" in str(err)
      and "have failed for" in str(err) and "(the last time: a made-up cause)" in str(err)
      and 0.3 < time.time() - began_ < 5.0, repr(err)[:200])
check("a passing failure: ... and says that the request may still be in Copernicus's queue, and where to remove it",
      err is not None and "could not be taken out of Copernicus's queue" in str(err)
      and "list of your requests" in str(err) and E.SITE in str(err) and fake.dismissed == ["job1"], str(err)[-250:])
check("a passing failure: ... the request was sent once, and nothing is left of the output",
      fake.submitted == 1 and nothing_left("gaveup.nc"))

fake = Shaky(fail_status=(2,), code=429, passing=False)
out, err = attempt("limited.nc", fake)
check("a passing failure: after Copernicus says it is limiting requests (429), nothing more is asked",
      isinstance(err, E.Era5Error) and fake.asked_status == 2 and err.status == 429
      and "taken out of Copernicus's queue" in str(err), (repr(err)[:120], fake.asked_status))

fake = Shaky(fail_status=range(2, 100000))
fake.trouble_waits = (60,)
flag = {"stop": False}


def notice(pc, text):
    if "is not answering" in text:
        flag["stop"] = True


said[:], warned[:] = [], []
began_ = time.time()
out, err = attempt("cancelled_in_trouble.nc", fake, step=notice, cancelled=lambda: flag["stop"])
check("a passing failure: a run that waits to ask again (a minute here) is cancelled within a second or two",
      isinstance(err, E.Cancelled) and time.time() - began_ < 3.0, (repr(err)[:80], time.time() - began_))
check("a passing failure: ... its request is taken out of the queue, and the run says so",
      fake.dismissed == ["job1"] and any("taken out of Copernicus's queue" in x for x in said)
      and nothing_left("cancelled_in_trouble.nc"), str(said)[-200:])
fake = Shaky(fail_status=range(2, 100000), gone=False)
fake.trouble_waits = (60,)
flag["stop"] = False
said[:], warned[:] = [], []
out, err = attempt("cancelled_unreachable.nc", fake, step=notice, cancelled=lambda: flag["stop"])
check("a passing failure: a run cancelled while Copernicus cannot be reached WARNS that the request may still be in "
      "the queue", isinstance(err, E.Cancelled)
      and any("could not be taken out of Copernicus's queue" in x and "list of your requests" in x for x in warned)
      and not any("was taken out of Copernicus's queue" in x for x in said), str(warned)[-200:])

fake = Shaky(fail_submit=True)
out, err = attempt("unsent.nc", fake)
check("a passing failure: the SENDING of a request is never repeated: the run stops and says that it is not known "
      "whether Copernicus took the request", isinstance(err, E.Era5Error) and fake.submitted == 1
      and "not known whether Copernicus took it" in str(err) and "never sends a request a second time" in str(err)
      and fake.dismissed == [], (repr(err)[:200], fake.submitted))

fake = Shaky(fail_results=2)
out, err = attempt("where.nc", fake)
check("a passing failure: the question where the file is, is asked again too",
      err is None and fake.asked_results == 3 and fake.submitted == 1, (repr(err)[:120], fake.asked_results))

fake = Shaky(fail_fetch=2)
said[:], warned[:] = [], []
out, err = attempt("twice_cut.nc", fake)
check("a download that fails: the file is downloaded again, up to three times in all, and the run says so each time",
      err is None and fake.fetched == 3 and fake.submitted == 1
      and [("try 2 of 3" in x, "try 3 of 3" in x) for x in warned if "is downloaded again" in x]
      == [(True, False), (False, True)]
      and np.array_equal(read_out(os.path.join(work, "twice_cut.nc"))[0]["ws10"], calm_values),
      (repr(err)[:120], fake.fetched, str(warned)[:200]))
fake = Shaky(fail_fetch=3)
out, err = attempt("thrice_cut.nc", fake)
check("a download that fails three times ends the run in plain words; the request is taken out of the queue",
      isinstance(err, E.Era5Error) and "could not be downloaded in 3 tries" in str(err) and fake.fetched == 3
      and fake.dismissed == ["job1"] and nothing_left("thrice_cut.nc"), (repr(err)[:200], fake.fetched))
fake = Shaky(fail_fetch=1, code=404, passing=False)
out, err = attempt("no_file.nc", fake)
check("a download that fails for good (the file is not there) is not tried again",
      isinstance(err, E.Era5Error) and fake.fetched == 1, (repr(err)[:120], fake.fetched))

if hasattr(E, "_in_thread"):
    looks = {"n": 0}

    def cancel_second_look():
        looks["n"] += 1
        return looks["n"] > 1

    began_ = time.time()
    raises("a question: one that hangs (three seconds here) does not keep a cancel waiting", E.Cancelled,
           lambda: E._in_thread(lambda: time.sleep(3) or 1, cancel_second_look))
    check("a question: ... the cancel came through within a second", time.time() - began_ < 1.5, time.time() - began_)
    check("a question: its answer comes back, and so does its error", E._in_thread(lambda: 7, lambda: False) == 7)
    raises("a question: ...", E.Era5Error, lambda: E._in_thread(
        lambda: (_ for _ in ()).throw(E.Era5Error("made up")), lambda: False), "made up")
else:
    check("a question: asked so that a cancel does not wait for it", False, "the engine has no _in_thread")


# ---- the file of an earlier run is replaced only when the new file is whole ---------------------------------------
class Shown(object):
    """What stands in for the layers that show a file: they keep it open until they are removed."""

    def __init__(self, path, names, lets_go=True):
        self.path, self.names, self.lets_go = path, list(names), lets_go
        self.handle, self.asked, self.removed_at = open(path, "rb"), 0, None

    def callers(self, path):
        def holders():
            return list(self.names) if (path == self.path and not self.handle.closed) else []

        def release():
            self.asked += 1
            if path != self.path:
                return []
            if self.lets_go:
                self.handle.close()
            return list(self.names)

        return holders, release


earlier = os.path.join(work, "earlier.nc")
attempt("earlier.nc", Fake())
before = open(earlier, "rb").read()
stats_before = open(earlier + ".aux.xml", "rb").read()
fake = Fake(statuses=["accepted", "failed"])
out, err = attempt("earlier.nc", fake)
check("output: a run that fails leaves the earlier file of its name, and the statistics beside it, as they were",
      isinstance(err, E.Era5Error) and open(earlier, "rb").read() == before
      and open(earlier + ".aux.xml", "rb").read() == stats_before and not os.path.exists(earlier + ".part"))
held = open(earlier, "rb")
fake = Fake()
out, err = attempt("earlier.nc", fake)
held.close()
check("output: a file that is open in a program, with no layer of it to remove, stops the run BEFORE anything is "
      "asked of Copernicus", isinstance(err, E.Era5Error) and "is open in another program" in str(err)
      and "nothing was asked of Copernicus" in str(err) and fake.costed == 0 and not fake.sent
      and open(earlier, "rb").read() == before, (repr(err)[:200], fake.costed))
shown = Shown(earlier, ["earlier_ws10 (in the map Map)", "earlier_wdir10 (in the map Map)"])


class WhileWaiting(Fake):
    def status(self, job):
        shown.still_there = not shown.handle.closed and open(earlier, "rb").read() == before
        return Fake.status(self, job)


said[:], warned[:] = [], []
out, err = attempt("earlier.nc", WhileWaiting(), first="2025-01-12", last="2025-01-13", layer_callers=shown.callers)
check("output: layers that show the earlier file do not stop the run; file and layers are as they were while "
      "Copernicus is waited for", err is None and getattr(shown, "still_there", False)
      and any("is shown by 2 layers" in x and "Until then the earlier file and its layers are as they were" in x
              for x in said), (repr(err)[:200], str(said)[:200]))
check("output: ... the layers are removed just before the new file takes the name, and the run gives their names",
      out is not None and out["path"] == earlier and out["removed_layers"] == shown.names and shown.handle.closed
      and open(earlier, "rb").read() != before and out["first"] == "2025-01-12", str(out and out.get("removed_layers")))
shown = Shown(earlier, ["earlier_ws10 (in the map Map)"], lets_go=False)
now_ = open(earlier, "rb").read()
out, err = attempt("earlier.nc", Fake(), layer_callers=shown.callers)
beside = os.path.join(work, "earlier_2.nc")
check("output: a file that still cannot be replaced when the new one is whole: the new file is kept BESIDE it, as "
      "earlier_2.nc, with its statistics, and the earlier file is as it was",
      err is None and out["path"] == beside and out["asked"] == earlier and os.path.isfile(beside)
      and os.path.isfile(beside + ".aux.xml") and open(earlier, "rb").read() == now_ and shown.asked == 1
      and out["files"][0]["path"] == beside, (repr(err)[:200], out and out["path"]))
shown.handle.close()
for left_ in (beside, beside + ".aux.xml"):
    if os.path.exists(left_):
        os.remove(left_)


# ---- the other variables: days of ERA5 ----------------------------------------------------------------------------
def day0(text):
    return H(datetime.datetime.strptime(text, "%Y-%m-%d"))


def close(a, b, rtol=3e-5, atol=2e-4):
    return bool(np.allclose(a, b, rtol=rtol, atol=atol))


def hours_of(first, hours):
    return range(first, first + hours)


del said[:], warned[:], bar[:]
fake = Fake()
out_nc = os.path.join(work, "many_days.nc")
out = E.build(out_nc, BOX, E.SET_ERA5, E.STEP_DAILY, ["t2m", "t2m_extremes", "tp", "e", "ssrd", "gust10", "sp", "tcc"],
              "2025-01-31", "2025-02-01", service=fake, **kw)
got, attrs, va = read_out(out_nc)
first = day0("2025-02-01") + 6                                  # the second day, on the clock UTC-6
t_hours = truth(167, hours_of(first, 24), lats, lons)
check("variables: a day's mean, in degrees Celsius and hectopascals, is the mean of the values AT its 24 hours",
      close(got["t2m"][1], mean_of(167, first, 24, lats, lons) - 273.15)
      and close(got["sp"][1], mean_of(134, first, 24, lats, lons) / 100.0) and close(got["tcc"][1], mean_of(164, first, 24, lats, lons))
      and va["t2m"]["units"] == "degree_Celsius" and va["sp"]["units"] == "hPa" and va["tcc"]["units"] == "1"
      and va["t2m"]["cell_methods"] == "time: mean" and va["t2m"]["height_above_surface_m"] == 2.0)
check("variables: a day's total, in millimetres, is the amounts of the 24 hours that END within the day",
      close(got["tp"][1], 1000.0 * total_of(228, first, 24, lats, lons))
      and not close(got["tp"][1], 1000.0 * total_of(228, first - 1, 24, lats, lons))
      and va["tp"]["units"] == "mm" and va["tp"]["cell_methods"] == "time: sum"
      and va["tp"]["comment"] == "Rain and snow together, as a depth of water. The total of the day. These units were "
      "converted by this tool from the original units of m (each value was multiplied by 1,000).", va["tp"]["comment"])
check("variables: every variable whose units the tool changed says so in the file, with its original units, and one "
      "it did not change says nothing of the kind",
      va["tp"]["original_units"] == "m" and va["t2m"]["original_units"] == "K" and va["sp"]["original_units"] == "Pa"
      and va["ssrd"]["original_units"] == "J m-2" and va["t2m_max"]["original_units"] == "K"
      and va["t2m"]["comment"].endswith("These units were converted by this tool from the original units of K (273.15 "
                                        "was subtracted from each value).")
      and va["sp"]["comment"].endswith("from the original units of Pa (each value was divided by 100).")
      and va["ssrd"]["comment"].endswith("from the original units of J m-2 (each value was divided by 1,000,000).")
      and "original_units" not in va["tcc"] and "converted" not in va["tcc"]["comment"]
      and "original_units" not in va["gust10"] and "converted" not in va["gust10"]["comment"], va["sp"]["comment"])
check("variables: evaporation keeps Copernicus's sign (negative where water left the surface), and says so",
      close(got["e"][1], 1000.0 * total_of(182, first, 24, lats, lons)) and bool((got["e"] < 0).all())
      and "negative value is water that left the surface" in va["e"]["comment"] and "evaporation" in fake.sent[0][1]["variable"])
check("variables: sunlight is a total, in megajoules on a square metre",
      close(got["ssrd"][1], 1e-6 * total_of(169, first, 24, lats, lons)) and va["ssrd"]["units"] == "MJ m-2")
check("variables: the highest and lowest temperature of a day are those of its 24 hourly temperatures (ECMWF's own "
      "advice), and Copernicus's highest-within-the-hour variables are not asked for",
      close(got["t2m_max"][1], t_hours.max(axis=0) - 273.15) and close(got["t2m_min"][1], t_hours.min(axis=0) - 273.15)
      and va["t2m_max"]["cell_methods"] == "time: maximum" and va["t2m_min"]["cell_methods"] == "time: minimum"
      and "ECMWF recommends" in va["t2m_max"]["comment"]
      and not any("post_processing" in n and "temperature" in n for _d, i in fake.sent for n in i["variable"])
      and fake.sent[0][1]["variable"].count("2m_temperature") == 1, str(fake.sent[0][1]["variable"]))
check("variables: the gust of a day is the highest of the 24 hours that END within it",
      close(got["gust10"][1], truth(49, hours_of(first + 1, 24), lats, lons).max(axis=0))
      and va["gust10"]["cell_methods"] == "time: maximum" and va["gust10"]["units"] == "m s-1")
check("variables: the file and its credit say that the units were changed, and the run says which",
      attrs["units_of_values"] == E.UNITS_COMMON and "and units were changed to common ones" in attrs["comment"]
      and any(t.startswith("The values are written in common units, converted by this tool from the original units of "
                           "the source: degree_Celsius (from K) for t2m, t2m_max, t2m_min; mm (from m) for tp, e;")
              for t in said), str([t for t in said if "common" in t]))
check("variables: several kinds of variable come as a zip of files, and are read as one request",
      len(fake.sent) == 2 and out["requests"] == 2 and not out["missing"] and not warned, str(warned))
check("variables: the bar says how long is left, and never goes back", any("left in all" in t for _p, t in bar)
      and bar[-1][0] == 100 and all(bar[i][0] <= bar[i + 1][0] for i in range(len(bar) - 1)))
md = E.metadata_parts(out)
check("variables: the metadata gives each variable in the units of the file, says the units were changed, and is "
      "tagged by what it holds", "in degree_Celsius." in md["description"] and "in mm." in md["description"]
      and "Common units were chosen for this file" in md["description"] and "no units (a ratio)" in md["description"]
      and "temperature" in md["tags"] and "water" in md["tags"] and "wind" in md["tags"], md["tags"])
check("variables: the metadata says of each variable the tool converted that it did, from which units and how, and "
      "of no other",
      "(tp), in mm. These units were converted by this tool from the original units of m (each value was multiplied "
      "by 1,000). Rain and snow together" in md["description"]
      and "(t2m), in degree_Celsius. These units were converted by this tool from the original units of K (273.15 was "
          "subtracted from each value)." in md["description"]
      and md["description"].count("These units were converted by this tool") == 7       # t2m, max, min, tp, e, ssrd, sp
      and "(tcc), in no units (a ratio). The mean" in md["description"]
      and "(gust10), in m s-1. The highest gust" in md["description"], md["description"])

fake = Fake()
del said[:]
out = E.build(os.path.join(work, "source_units.nc"), BOX, E.SET_ERA5, E.STEP_DAILY, ["t2m", "tp"], "2025-02-01", "2025-02-01",
              day_offset=0, units=E.UNITS_SOURCE, service=fake, **kw)
got, attrs, va = read_out(out["path"])
first = day0("2025-02-01")
check("units: the units of the source, when chosen, are kept (kelvin, metres), and the credit claims no change of units",
      close(got["t2m"][0], mean_of(167, first, 24, lats, lons)) and close(got["tp"][0], total_of(228, first, 24, lats, lons), atol=1e-8)
      and va["t2m"]["units"] == "K" and va["tp"]["units"] == "m" and attrs["units_of_values"] == E.UNITS_SOURCE
      and "units were changed" not in attrs["comment"] and out["units"] == E.UNITS_SOURCE
      and "The units of the source were chosen for this file" in E.metadata_parts(out)["description"]
      and "this tool converted none" in E.metadata_parts(out)["description"]
      and "These units were converted" not in E.metadata_parts(out)["description"]
      and "original_units" not in va["t2m"] and "original_units" not in va["tp"]
      and "converted" not in va["t2m"]["comment"] and "converted" not in va["tp"]["comment"]
      and said and not any("converted" in t for t in said))
check("units: a total draws on the hour after its day, so the first hour of the next day is asked for too",
      [(i["month"], i["day"]) for _d, i in fake.sent] == [(["02"], ["01", "02"])], str([i["day"] for _d, i in fake.sent]))
fake = Fake()
E.build(os.path.join(work, "no_tail.nc"), BOX, E.SET_ERA5, E.STEP_DAILY, ["t2m"], "2025-02-01", "2025-02-01", day_offset=0,
        service=fake, **kw)
check("units: ... and a mean does not, so only the day itself is asked for", [i["day"] for _d, i in fake.sent] == [["01"]])
check("units: the choice by its words, and none given means the common units", E.units_from(None) == E.UNITS_COMMON
      and E.units_from("") == E.UNITS_COMMON and E.units_from(E.UNITS_SOURCE) == E.UNITS_SOURCE
      and E.units_from("'" + E.UNITS_COMMON + "'") == E.UNITS_COMMON)
raises("units: words that are no choice", E.Era5Error, lambda: E.units_from("furlongs"), "must be one of")
fake = Fake(units={167: "degC"})
E.build(os.path.join(work, "odd_units.nc"), BOX, E.SET_ERA5, E.STEP_DAILY, ["t2m"], "2025-02-01", "2025-02-01", day_offset=0,
        service=fake, **kw)
check("units: a file whose units are not the ones this tool knows is not changed in silence",
      len(warned) == 1 and "in the units \"degC\", where this tool knows it in \"K\"" in warned[0], str(warned))
del warned[:]

# ---- ERA5-Land: its amounts are running totals since 00 UTC ---------------------------------------------------------
LAND_BOX = (10.02, 45.0, 10.13, 45.1)                          # its days' clock is UTC+1
fake = Fake()
out = E.build(os.path.join(work, "land_days.nc"), LAND_BOX, E.SET_LAND, E.STEP_DAILY, ["tp", "e", "t2m", "swe", "sde", "snowc"],
              "2025-01-31", "2025-02-01", service=fake, **kw)
got, attrs, va = read_out(out["path"])
ll, lo_ = out["window"].lat_centers(), out["window"].lon_centers()
first = day0("2025-02-01") - 1                                  # the second day, on the clock UTC+1
check("land: a day's total is right though the day (UTC+1) runs across the hour at which the running total starts anew",
      out["offset"] == 1 and close(got["tp"][1], 1000.0 * total_of(228, first, 24, ll, lo_))
      and close(got["e"][1], 1000.0 * total_of(182, first, 24, ll, lo_))
      and close(got["t2m"][1], mean_of(167, first, 24, ll, lo_) - 273.15), str(out["offset"]))
check("land: snow water equivalent (millimetres), the depth of the snow itself (metres) and the snow cover (percent), "
      "each asked for by ERA5-Land's own name for it",
      close(got["swe"][1], 1000.0 * mean_of(141, first, 24, ll, lo_)) and close(got["sde"][1], mean_of(3066, first, 24, ll, lo_))
      and close(got["snowc"][1], mean_of(260038, first, 24, ll, lo_)) and va["swe"]["units"] == "mm"
      and va["sde"]["units"] == "m" and va["snowc"]["units"] == "%"
      and fake.sent[0][1]["variable"] == ["total_precipitation", "total_evaporation", "2m_temperature",
                                          "snow_depth_water_equivalent", "snow_depth", "snow_cover"],
      str(fake.sent[0][1]["variable"]))
fake = Fake()
out = E.build(os.path.join(work, "land_hours.nc"), LAND_BOX, E.SET_LAND, E.STEP_HOURLY, ["tp"], "2025-02-01", "2025-02-01",
              service=fake, **kw)
got, attrs, va = read_out(out["path"])
h0 = day0("2025-02-01")
check("land: by the hour, an amount is that of the hour ENDING at the time, taken out of the running total (the hour "
      "before the first one is asked for, to take it from)",
      close(got["tp"], 1000.0 * truth(228, hours_of(h0, 24), ll, lo_), atol=2e-5) and bool((got["tp"] >= 0).all())
      and [(i["month"], i["day"]) for _d, i in fake.sent] == [(["01"], ["31"]), (["02"], ["01"])]
      and va["tp"]["cell_methods"] == "time: sum" and "hour that ENDS at the time" in va["tp"]["comment"],
      str([(i["month"], i["day"]) for _d, i in fake.sent]))
fake = Fake()
out = E.build(os.path.join(work, "era5_hours.nc"), BOX, E.SET_ERA5, E.STEP_HOURLY, ["tp", "gust10"], "2025-02-01", "2025-02-01",
              service=fake, **kw)
got, attrs, va = read_out(out["path"])
check("hours of ERA5: an amount and a gust are Copernicus's own values, and no other hour is asked for",
      close(got["tp"], 1000.0 * truth(228, hours_of(h0, 24), lats, lons), atol=2e-5)
      and close(got["gust10"], truth(49, hours_of(h0, 24), lats, lons)) and [i["day"] for _d, i in fake.sent] == [["01"]]
      and va["gust10"]["cell_methods"] == "time: maximum" and va["tp"]["cell_methods"] == "time: sum"
      and "amount (precipitation, say) and a highest or lowest value are those of the hour that ENDS at it" in va["time"]["comment"])

# ---- months: Copernicus's own means and totals, and what it has no monthly value for -------------------------------
fake = Fake()
out = E.build(os.path.join(work, "months_mixed.nc"), BOX, E.SET_ERA5, E.STEP_MONTHLY, ["t2m", "tp", "wind10", "wind100", "gust10"],
              "2025-01-15", "2025-02-10", service=fake, **kw)
got, attrs, va = read_out(out["path"])
m1, m2 = day0("2025-01-01"), day0("2025-02-01")
u100, v100 = truth(228246, hours_of(m2, 672), lats, lons), truth(228247, hours_of(m2, 672), lats, lons)
check("months: a month's total is Copernicus's mean daily total times the days of the month, and a mean its monthly mean",
      close(got["tp"][0], 1000.0 * total_of(228, m1, 744, lats, lons), rtol=1e-4)
      and close(got["tp"][1], 1000.0 * total_of(228, m2, 672, lats, lons), rtol=1e-4)
      and close(got["t2m"][1], mean_of(167, m2, 672, lats, lons) - 273.15)
      and "multiplied by the number of days in the month" in va["tp"]["comment"]
      and va["t2m"]["comment"] == "Copernicus's own monthly mean. These units were converted by this tool from the "
      "original units of K (273.15 was subtracted from each value).", va["t2m"]["comment"])
check("months: the wind at 100 m and the highest gust, which Copernicus's monthly means do not hold, come from the "
      "month's hours in the same file, and every month is a month of UTC",
      close(got["ws100"][1], np.hypot(u100, v100).mean(axis=0)) and close(got["u100"][1], u100.mean(axis=0))
      and close(got["gust10"][1], truth(49, hours_of(m2 + 1, 672), lats, lons).max(axis=0))
      and close(got["ws10"][1], month_truth(207, list(hours_of(m2, 672)), lats, lons))
      and out["clock"] == "UTC" and out["offset"] == 0 and attrs["days_clock"] == "UTC"
      and va["gust10"]["comment"].startswith("The highest gust of the time step"))
check("months: one request to the monthly means (a zip: Copernicus stamps its totals 06:00) and the hours of both "
      "months, with the first hour of March for the gust",
      sorted(set(d for d, _i in fake.sent)) == ["reanalysis-era5-single-levels", "reanalysis-era5-single-levels-monthly-means"]
      and [i["variable"] for d, i in fake.sent if "monthly" in d] == [
          ["2m_temperature", "total_precipitation", E.NAME_U10, E.NAME_V10, E.NAME_SPEED10]]
      and [(i["month"], len(i["day"])) for d, i in fake.sent if "monthly" not in d] == [(["01", "02"], 31), (["03"], 1)]
      and all(i["variable"] == ["100m_u_component_of_wind", "100m_v_component_of_wind",
                                "10m_wind_gust_since_previous_post_processing"] for d, i in fake.sent if "monthly" not in d),
      str([(d[-14:], i["month"], len(i.get("day", []))) for d, i in fake.sent]))
raises("hours: the highest and lowest temperature of the day are not written by the hour", E.Era5Error, lambda: E.build(
    None, BOX, E.SET_ERA5, E.STEP_HOURLY, ["t2m_extremes"], "2025-01-01", "2025-01-31", service=Fake(), plan_only=True, **kw),
    "Highest and lowest air temperature of the day is not offered for ERA5 with the hourly time step: It is a value "
    "of a whole day: choose the daily or the monthly time step.")


# ---- months of days: the mean of the days' highest and of the days' lowest temperature -----------------------------
def days_extremes(first_hour, days, la, lo):
    """The mean of the days' highest and of the days' lowest temperature, the first day beginning at an hour."""
    highs, lows = [], []
    for d in range(days):
        one = truth(167, hours_of(first_hour + 24 * d, 24), la, lo)
        highs.append(one.max(axis=0))
        lows.append(one.min(axis=0))
    return np.mean(highs, axis=0), np.mean(lows, axis=0)


del said[:], warned[:]
fake = Fake()
out = E.build(os.path.join(work, "month_extremes.nc"), BOX, E.SET_ERA5, E.STEP_MONTHLY, ["t2m", "t2m_extremes"],
              "2025-02-01", "2025-02-28", service=fake, **kw)
got, attrs, va = read_out(out["path"])
hi, lo = days_extremes(m2 + 6, 28, lats, lons)                  # the days of the clock UTC-6
hi_utc, lo_utc = days_extremes(m2, 28, lats, lons)
check("months of days: a month's highest is the mean of its days' highest temperatures and its lowest the mean of its "
      "days' lowest, the days cut on the days' clock (UTC-6 here), not on UTC",
      close(got["t2m_max"][0], hi - 273.15) and close(got["t2m_min"][0], lo - 273.15)
      and not close(got["t2m_max"][0], hi_utc - 273.15) and not close(got["t2m_min"][0], lo_utc - 273.15),
      "%r %r" % (float(np.abs(got["t2m_max"][0] - (hi - 273.15)).max()), float(np.abs(hi - hi_utc).max())))
check("months of days: ... while the mean temperature in the same file is Copernicus's own, of the month of UTC",
      close(got["t2m"][0], mean_of(167, m2, 672, lats, lons) - 273.15) and va["t2m"]["comment"].startswith("Copernicus's own"))
check("months of days: the hours are asked for to the end of the clock's month (six hours into March), and the mean "
      "temperature of the monthly means",
      [i["variable"] for d, i in fake.sent if "monthly" in d] == [["2m_temperature"]]
      and [(i["variable"], i["month"], len(i["day"])) for d, i in fake.sent if "monthly" not in d]
      == [(["2m_temperature"], ["02"], 31), (["2m_temperature"], ["03"], 1)],
      str([(d[-14:], i["variable"], i["month"], len(i.get("day", []))) for d, i in fake.sent]))
check("months of days: the file says which clock its days are of, in the variables, in the time and in its attributes",
      out["clock"] == "UTC-6" and out["offset"] == -6 and out["of_days"] is True and out["by_longitude"] is True
      and attrs["days_clock"] == "UTC-6"
      and "it begins and ends 6 hours after the month of UTC that the file's other variables keep" in va["t2m_max"]["comment"]
      and "The mean, over the days of the month, of the day's lowest temperature. A day's lowest is the lowest of the "
          "day's 24 hourly temperatures" in va["t2m_min"]["comment"]
      and va["t2m_max"]["comment"].endswith("(273.15 was subtracted from each value).")
      and va["t2m_max"]["cell_methods"] == "time: maximum within days time: mean over days"
      and va["t2m_min"]["cell_methods"] == "time: minimum within days time: mean over days"
      and va["t2m_max"]["long_name"].startswith("mean over the days of the month of the day's highest")
      and "The exception is the mean of the days' highest and of the days' lowest temperature" in va["time"]["comment"]
      and "clock UTC-6 (the local standard time of the study area's middle" in va["time"]["comment"]
      and "one month of UTC" in va["time"]["comment"], va["time"]["comment"])
check("months of days: the run says so too, and warns of nothing",
      any(t == "The months are months of UTC, Copernicus's own clock. The highest and lowest temperature are values of "
               "days, and their days run from midnight to midnight of the clock UTC-6." for t in said) and not warned,
      str(warned))
md = E.metadata_parts(out)
check("months of days: the metadata names the two variables for what they are, and gives the clock of their days",
      "<b>Mean of the days' highest air temperature at 2 m</b> (t2m_max), in degree_Celsius." in md["description"]
      and "<b>Mean of the days' lowest air temperature at 2 m</b> (t2m_min), in degree_Celsius." in md["description"]
      and "The exception is the mean of the days" in md["description"], md["description"][:900])
fake = Fake()
daily = E.build(os.path.join(work, "month_of_days.nc"), BOX, E.SET_ERA5, E.STEP_DAILY, ["t2m_extremes"], "2025-02-01",
                "2025-02-28", service=fake, units=E.UNITS_SOURCE, **kw)
by_day = read_out(daily["path"])[0]
check("months of days: a month's value is the mean of what the daily time step writes for the days of that month",
      by_day["t2m_max"].shape[0] == 28 and close(got["t2m_max"][0], by_day["t2m_max"].astype("f8").mean(axis=0) - 273.15)
      and close(got["t2m_min"][0], by_day["t2m_min"].astype("f8").mean(axis=0) - 273.15))
fake = Fake()
out = E.build(os.path.join(work, "month_extremes_utc.nc"), BOX, E.SET_ERA5, E.STEP_MONTHLY, ["t2m_extremes"], "2025-02-01",
              "2025-02-28", day_offset=0, service=fake, **kw)
got, attrs, va = read_out(out["path"])
check("months of days: with the clock UTC the days are days of UTC, no hour of March is asked for, and the file says so",
      close(got["t2m_max"][0], hi_utc - 273.15) and close(got["t2m_min"][0], lo_utc - 273.15)
      and [(i["month"], len(i["day"])) for _d, i in fake.sent] == [(["02"], 31)] and out["clock"] == "UTC"
      and "The days run from midnight to midnight of UTC." in va["t2m_max"]["comment"]
      and "days of UTC too" in va["time"]["comment"] and out["by_longitude"] is False,
      str([(i["month"], len(i["day"])) for _d, i in fake.sent]))
fake = Fake()
out = E.build(os.path.join(work, "month_extremes_east.nc"), BOX, E.SET_ERA5, E.STEP_MONTHLY, ["t2m_extremes"], "2025-02-01",
              "2025-02-28", day_offset=2, service=fake, **kw)
got, attrs, va = read_out(out["path"])
hi2, lo2 = days_extremes(m2 - 2, 28, lats, lons)
check("months of days: a clock ahead of UTC reaches back into the month before (two hours of 31 January here)",
      close(got["t2m_max"][0], hi2 - 273.15) and close(got["t2m_min"][0], lo2 - 273.15)
      and [(i["month"], i["day"] if len(i["day"]) < 5 else len(i["day"])) for _d, i in fake.sent] == [(["01"], ["31"]), (["02"], 31)]
      and "it begins and ends 2 hours before the month of UTC" in va["t2m_max"]["comment"]
      and "clock UTC+2," in va["time"]["comment"] and "longitude alone" not in va["time"]["comment"],
      str([(i["month"], len(i["day"])) for _d, i in fake.sent]))
fake = Fake()
out = E.build(os.path.join(work, "month_extremes_land.nc"), LAND_BOX, E.SET_LAND, E.STEP_MONTHLY, ["t2m", "t2m_extremes"],
              "2025-02-01", "2025-02-28", service=fake, **kw)
got, attrs, va = read_out(out["path"])
hi3, lo3 = days_extremes(m2 - 1, 28, ll, lo_)                   # ERA5-Land, the clock UTC+1
check("months of days: the same of ERA5-Land, whose monthly means hold neither",
      close(got["t2m_max"][0], hi3 - 273.15) and close(got["t2m_min"][0], lo3 - 273.15)
      and close(got["t2m"][0], mean_of(167, m2, 672, ll, lo_) - 273.15) and out["clock"] == "UTC+1"
      and sorted(set(d for d, _i in fake.sent)) == ["reanalysis-era5-land", "reanalysis-era5-land-monthly-means"],
      str(sorted(set(d for d, _i in fake.sent))))
del warned[:]
plan = E.build(None, LAND_BOX, E.SET_LAND, E.STEP_MONTHLY, ["t2m_extremes"], "1950-01-01", "1950-02-28", service=Fake(),
               plan_only=True, **kw)
check("months of days: a month whose days reach before the dataset's first hour is left out, and the run says why",
      plan["first"] == "1950-02" and plan["periods"] == 1 and len(warned) == 1
      and "One time step is left out, because ERA5-Land does not hold all the hours it draws on (clock UTC+1" in warned[0]
      and "1950-01" in warned[0], str(warned))
del warned[:]
fake = Fake()
out = E.build(os.path.join(work, "waves_and_days.nc"), (-70.9, 42.1, -69.1, 43.4), E.SET_ERA5, E.STEP_MONTHLY,
              ["t2m_extremes", "waves"], "2025-02-01", "2025-02-28", service=fake, **kw)
wa, wva = read_out(out["files"][1]["path"])[1:]
check("months of days: the waves' file of the same run holds no days, and says that its months are months of UTC",
      out["files"][0]["of_days"] is True and out["files"][0]["clock"] == "UTC-5" and out["files"][1]["of_days"] is False
      and out["files"][1]["clock"] == "UTC" and wa["days_clock"] == "UTC" and "exception" not in wva["time"]["comment"]
      and "The exception" not in E.metadata_parts(out["files"][1])["description"]
      and "The exception" in E.metadata_parts(out["files"][0])["description"], wva["time"]["comment"])
del warned[:]

# ---- the depth of the snow for ERA5: worked out from its water equivalent and its density ---------------------------
def depth_of(first_hour, hours, la, lo):
    """The mean of the hourly depths RW*SD/RSN, by ECMWF's formula."""
    sd = truth(141, hours_of(first_hour, hours), la, lo).astype("f4").astype("f8")
    rsn = truth(33, hours_of(first_hour, hours), la, lo).astype("f4").astype("f8")
    return (1000.0 * sd / rsn).mean(axis=0), 1000.0 * sd.mean(axis=0) / rsn.mean(axis=0)


fake = Fake()
out = E.build(os.path.join(work, "era5_snow.nc"), BOX, E.SET_ERA5, E.STEP_DAILY, ["swe", "sde", "rsn"], "2025-01-31",
              "2025-02-01", service=fake, **kw)
got, attrs, va = read_out(out["path"])
first = day0("2025-02-01") + 6
depth, of_means = depth_of(first, 24, lats, lons)
check("snow depth of ERA5: a day's depth is the mean of its 24 hourly depths, each 1000 x water equivalent / density, "
      "and not the day's mean water equivalent over the day's mean density",
      close(got["sde"][1], depth, rtol=1e-5, atol=1e-3) and not close(got["sde"][1], of_means, rtol=1e-5, atol=1e-3)
      and close(got["swe"][1], 1000.0 * mean_of(141, first, 24, lats, lons))
      and close(got["rsn"][1], mean_of(33, first, 24, lats, lons)),
      "%r %r" % (float(np.abs(got["sde"][1] - depth).max()), float(np.abs(depth - of_means).max())))
check("snow depth of ERA5: the two variables it is made of are asked for once, by ERA5's names for them, and the "
      "variable says how it was made and where ECMWF gives the formula",
      [i["variable"] for _d, i in fake.sent] == [["snow_depth", "snow_density"]] * 2       # 31 January, and February
      and va["sde"]["units"] == "m" and "original_units" not in va["sde"] and va["sde"]["standard_name"] == "surface_snow_thickness"
      and "RW x SD / RSN" in va["sde"]["comment"] and E.ERA5_DOC in va["sde"]["comment"]
      and "Computation of snow cover" in va["sde"]["comment"] and "a mean over the whole cell" in va["sde"]["comment"]
      and va["sde"]["comment"].endswith("The mean of the day's 24 hourly depths.")
      and va["swe"]["original_units"] == "m" and va["swe"]["units"] == "mm", va["sde"]["comment"])
check("snow depth of ERA5: the page the formula is on is ECMWF's own documentation of ERA5",
      E.ERA5_DOC == "https://confluence.ecmwf.int/spaces/CKB/pages/76414402/ERA5+data+documentation" and E.RHO_WATER == 1000.0)
md = E.metadata_parts(out)
check("snow depth of ERA5: the metadata documents the conversion, with the citation",
      "(sde), in m. The depth of the snow itself. ERA5 holds no depth of the snow itself, so this tool works it out at "
      "every hour as RW x SD / RSN" in md["description"] and "ERA5+data+documentation" in md["description"],
      md["description"][:1500])
fake = Fake()
out = E.build(os.path.join(work, "era5_snow_months.nc"), BOX, E.SET_ERA5, E.STEP_MONTHLY, ["swe", "sde"], "2025-02-01",
              "2025-02-28", service=fake, **kw)
got, attrs, va = read_out(out["path"])
depth, of_means = depth_of(m2, 672, lats, lons)
check("snow depth of ERA5: a month's depth is the mean of the month's hourly depths (a month of UTC), from the hours, "
      "while the water equivalent in the same file is Copernicus's own monthly mean",
      close(got["sde"][0], depth, rtol=1e-5, atol=1e-3) and not close(got["sde"][0], of_means, rtol=1e-5, atol=1e-3)
      and close(got["swe"][0], 1000.0 * mean_of(141, m2, 672, lats, lons))
      and [(("monthly" in d), i["variable"]) for d, i in fake.sent] == [(False, ["snow_depth", "snow_density"]), (True, ["snow_depth"])]
      and va["sde"]["comment"].endswith("The mean of the month's hourly depths.") and out["clock"] == "UTC"
      and out["of_days"] is False, str([(d[-14:], i["variable"]) for d, i in fake.sent]))
fake = Fake()
out = E.build(os.path.join(work, "era5_snow_hours.nc"), BOX, E.SET_ERA5, E.STEP_HOURLY, ["sde"], "2025-02-01", "2025-02-01",
              service=fake, **kw)
got, attrs, va = read_out(out["path"])
sd = truth(141, hours_of(h0, 24), lats, lons).astype("f4").astype("f8")
rsn = truth(33, hours_of(h0, 24), lats, lons).astype("f4").astype("f8")
check("snow depth of ERA5: by the hour, it is 1000 x water equivalent / density of that hour",
      close(got["sde"], 1000.0 * sd / rsn, rtol=1e-5, atol=1e-3) and va["sde"]["comment"].endswith("The value at that hour.")
      and va["sde"]["cell_methods"] == "time: point")
block = {141: np.full((24, 2, 2), 0.05, "f4"), 33: np.full((24, 2, 2), 250.0, "f4")}
block[33][3, 0, 0] = 0.0                                        # a density of nothing
block[141][7, 1, 1] = np.nan                                    # an hour without a value
block[141][:, 0, 1] = 0.0                                       # no snow: ERA5 gives a density all the same
one = E.SNOW_DEPTH.from_hours(block, E.STEP_DAILY, E.SET_ERA5, 0, 24, 0)["sde"]
check("snow depth of ERA5: 0.05 m of water at 250 kg m-3 is 0.2 m of snow; no snow is a depth of 0; and a cell with an "
      "hour that has no value, or a density of nothing, has no value",
      abs(float(one[1, 0]) - 0.2) < 1e-6 and float(one[0, 1]) == 0.0 and bool(np.isnan(one[0, 0])) and bool(np.isnan(one[1, 1])),
      str(one))
check("snow depth: ERA5-Land's is still its own variable, with a note that claims no working-out",
      E.SNOW_DEPTH.need(E.SET_LAND, E.STEP_DAILY).names == ["snow_depth"]
      and E.SNOW_DEPTH.need(E.SET_LAND, E.STEP_MONTHLY).kind == E.KIND_MONTHLY
      and E.SNOW_DEPTH.notes(E.SET_LAND, E.STEP_DAILY)["sde"] == "The depth of the snow itself. The mean of the day's 24 hourly values."
      and "RW x SD" not in E.SNOW_DEPTH.notes(E.SET_LAND, E.STEP_MONTHLY)["sde"])
raises("choices: what a dataset does not hold is refused by name", E.Era5Error, lambda: E.build(
    None, LAND_BOX, E.SET_LAND, E.STEP_DAILY, ["sst"], "2025-01-01", "2025-01-31", service=Fake(), plan_only=True, **kw),
    "Sea surface temperature is not offered for ERA5-Land with the daily time step: ERA5-Land does not hold it.")
del warned[:]

# ---- ERA5-Land's monthly means: the faulty months, and the two snow variables --------------------------------------
fake = Fake()
out = E.build(os.path.join(work, "land_fault.nc"), LAND_BOX, E.SET_LAND, E.STEP_MONTHLY, ["t2m", "tp", "sde", "snowc"],
              "2022-08-01", "2022-10-31", service=fake, **kw)
got, attrs, va = read_out(out["path"])
ok = True
for k, (y, m, n) in enumerate([(2022, 8, 31), (2022, 9, 30), (2022, 10, 31)]):
    h = H(datetime.datetime(y, m, 1))
    ok = ok and close(got["tp"][k], 1000.0 * total_of(228, h, n * 24, ll, lo_), rtol=1e-4) and close(
        got["t2m"][k], mean_of(167, h, n * 24, ll, lo_) - 273.15) and close(got["sde"][k], mean_of(3066, h, n * 24, ll, lo_)) \
        and close(got["snowc"][k], mean_of(260038, h, n * 24, ll, lo_))
check("land's months: the totals of September and October 2022 are right, though the plain monthly product holds wrong "
      "ones for them (ECMWF's known issue; the stand-in's are %.0f%% of the truth)" % (100 * WRONG), ok and not out["missing"])
sent = [(i.get("product_type"), i["variable"], i["month"]) for _d, i in fake.sent]
check("land's months: the amounts of the faulty months are asked of the product by hour of day at 00:00, everything "
      "else of the plain product", sorted(sent, key=str) == sorted([
          (["monthly_averaged_reanalysis"], ["2m_temperature", "total_precipitation"], ["08"]),
          (["monthly_averaged_reanalysis"], ["2m_temperature"], ["09", "10"]),
          (["monthly_averaged_reanalysis_by_hour_of_day"], ["total_precipitation"], ["09", "10"]),
          (["monthly_averaged_reanalysis"], ["snow_depth", "snow_cover"], ["08", "09", "10"])], key=str)
      and all(i["time"] == ["00:00"] for _d, i in fake.sent), str(sent))
check("land's months: snow depth and snow cover are asked for by themselves (mixed with others they come back missing)",
      not any(set(v) & set(E.LAND_MONTHLY_ALONE) and set(v) - set(E.LAND_MONTHLY_ALONE) for _p, v, _m in sent)
      and out["requests"] == 4)
check("land's months: where the fault begins and ends", E.in_land_fault(2022, 9) and E.in_land_fault(2024, 2)
      and not E.in_land_fault(2022, 8) and not E.in_land_fault(2024, 3))
fake = Fake()
E.build(os.path.join(work, "land_sound.nc"), LAND_BOX, E.SET_LAND, E.STEP_MONTHLY, ["t2m", "tp"], "2024-03-01", "2024-04-30",
        service=fake, **kw)
check("land's months: outside the faulty span one request to the plain product serves",
      [(i["product_type"], i["variable"]) for _d, i in fake.sent] == [
          (["monthly_averaged_reanalysis"], ["2m_temperature", "total_precipitation"])])

# ---- a file that comes without a variable that was asked for --------------------------------------------------------
n_said = len(said)
fake = Fake(drop_names=["2m_dewpoint_temperature"])
out = E.build(os.path.join(work, "asked_again.nc"), BOX, E.SET_ERA5, E.STEP_DAILY, ["t2m", "d2m"], "2025-02-01", "2025-02-01",
              day_offset=0, service=fake, **kw)
got, attrs, va = read_out(out["path"])
first = day0("2025-02-01")
check("asked again: a variable that a file came without is asked for once more by itself, and the run says so",
      [i["variable"] for _d, i in fake.sent] == [["2m_temperature", "2m_dewpoint_temperature"], ["2m_dewpoint_temperature"]]
      and close(got["d2m"][0], mean_of(168, first, 24, lats, lons) - 273.15)
      and close(got["t2m"][0], mean_of(167, first, 24, lats, lons) - 273.15) and out["requests"] == 2
      and any("came without 2m_dewpoint_temperature: asking for it by itself" in t for t in said[n_said:]),
      str([i["variable"] for _d, i in fake.sent]))
fake = Fake(never_names=["2m_dewpoint_temperature"])
raises("asked again: what does not come the second time either stops the run in plain words", E.Era5Error, lambda: E.build(
    os.path.join(work, "never.nc"), BOX, E.SET_ERA5, E.STEP_DAILY, ["t2m", "d2m"], "2025-02-01", "2025-02-01",
    day_offset=0, service=fake, **kw), "does not hold a variable (2m_dewpoint_temperature) that was asked for")
check("asked again: ... after two requests and no more, and no file is left", len(fake.sent) == 2 and nothing_left("never.nc"))

# ---- the ocean waves: cells of their own, a file of their own -------------------------------------------------------
COAST = (-70.2, 43.2, -69.3, 43.9)
del said[:]
fake = Fake()
out_nc = os.path.join(work, "coast.nc")
out = E.build(out_nc, COAST, E.SET_ERA5, E.STEP_DAILY, ["t2m", "waves"], "2025-01-15", "2025-01-16", day_offset=0,
              service=fake, **kw)
waves_nc = os.path.join(work, "coast_waves.nc")
check("waves: chosen with other things they go to a file of their own, the output's name with _waves added",
      [f["path"] for f in out["files"]] == [out_nc, waves_nc] and os.path.isfile(out_nc) and os.path.isfile(waves_nc)
      and E.waves_path(out_nc) == waves_nc and not os.path.exists(waves_nc + ".part")
      and any("go to a file of their own: " + waves_nc in t for t in said), str([f["path"] for f in out["files"]]))
got, attrs, va = read_out(out_nc)
wgot, wattrs, wva = read_out(waves_nc)
ww = out["files"][1]["window"]
wl, wo = ww.lat_centers(), ww.lon_centers()
check("waves: the main file is on quarter-degree cells and holds no waves; the waves' file is on half-degree cells",
      "swh" not in got and "t2m" in got and "t2m" not in wgot and abs(ww.cell - 0.5) < 1e-12
      and abs(out["window"].cell - 0.25) < 1e-12 and np.allclose(wgot["lat"], wl) and np.allclose(wgot["lon"], wo)
      and np.allclose(wgot["lat_bnds"][0], [wl[0] - 0.25, wl[0] + 0.25]) and all(abs(v * 2 - round(v * 2)) < 1e-9 for v in wl + wo)
      and out["files"][1]["variables"] == ["swh", "mwd", "mwp", "pp1d", "shww", "mdww", "mpww", "shts", "mdts", "mpts"],
      str(out["files"][1]["variables"]))
check("waves: they are asked for in requests of their own, on their own rectangle",
      [(i["area"], len(i["variable"])) for _d, i in fake.sent] == [(out["window"].area(), 1), (ww.area(), 10)],
      str([(i["area"], len(i["variable"])) for _d, i in fake.sent]))
first = day0("2025-01-16")
height = truth(140229, hours_of(first, 24), wl, wo)
toward = np.radians(truth(140230, hours_of(first, 24), wl, wo))
want = np.degrees(np.arctan2((height ** 2 * np.sin(toward)).sum(axis=0), (height ** 2 * np.cos(toward)).sum(axis=0))) % 360.0
plain_mean = np.degrees(np.arctan2(np.sin(toward).sum(axis=0), np.cos(toward).sum(axis=0))) % 360.0
apart = np.abs((wgot["mwd"][1] - want + 180.0) % 360.0 - 180.0)
check("waves: a day's height and period are means; its direction is the mean of the 24 directions, each weighted by "
      "the square of its wave height, which is not the plain mean and is right across north",
      close(wgot["swh"][1], height.mean(axis=0)) and close(wgot["mwp"][1], mean_of(140232, first, 24, wl, wo))
      and float(apart.max()) < 1e-3 and float(np.abs((plain_mean - want + 180.0) % 360.0 - 180.0).max()) > 0.05
      and bool(((wgot["mwd"][1] >= 0) & (wgot["mwd"][1] < 360)).all()), str(float(apart.max())))
wmd = E.metadata_parts(out["files"][1])
check("waves: the file says that a direction is where the waves come FROM, and that its cells are Copernicus's own "
      "half degrees", "come FROM" in wva["mwd"]["comment"] and wva["mwd"]["standard_name"] == "sea_surface_wave_from_direction"
      and wva["mwd"]["units"] == "degree" and "Ocean waves" in wattrs["title"] and "Ocean waves" not in attrs["title"]
      and "cells of half a degree" in wmd["description"] and "ocean" in wmd["tags"]
      and os.path.isfile(waves_nc + ".aux.xml") and "half a degree" not in E.metadata_parts(out["files"][0])["description"])
fake = Fake()
raises("waves: a waves' file that exists is not replaced where outputs may not be", E.Era5Error, lambda: E.build(
    out_nc, COAST, E.SET_ERA5, E.STEP_DAILY, ["t2m", "waves"], "2025-01-15", "2025-01-16", day_offset=0, overwrite=False,
    service=fake, **kw), "a file of their own, " + waves_nc + ", and that file exists")
check("waves: ... and nothing was asked of Copernicus before that was said", fake.sent == [] and os.path.isfile(waves_nc))
fake = Fake()
out = E.build(os.path.join(work, "waves_months.nc"), COAST, E.SET_ERA5, E.STEP_MONTHLY, ["waves"], "2025-01-01", "2025-02-28",
              service=fake, **kw)
wgot, wattrs, wva = read_out(out["path"])
check("waves: chosen alone they are the output file itself; a month holds heights and periods (Copernicus's own "
      "monthly means) and no direction",
      len(out["files"]) == 1 and out["path"].endswith("waves_months.nc") and not os.path.exists(E.waves_path(out["path"]))
      and sorted(c for c in wgot if c in out["variables"]) == ["mpts", "mpww", "mwp", "pp1d", "shts", "shww", "swh"]
      and close(wgot["swh"][1], mean_of(140229, day0("2025-02-01"), 672, wl, wo))
      and len(fake.sent) == 1 and len(fake.sent[0][1]["variable"]) == 7 and "monthly" in fake.sent[0][0])
fake = Fake()
out = E.build(os.path.join(work, "waves_hours.nc"), COAST, E.SET_ERA5, E.STEP_HOURLY, ["waves"], "2025-01-15", "2025-01-15",
              service=fake, **kw)
wgot, wattrs, wva = read_out(out["path"])
check("waves: by the hour a direction is Copernicus's own value",
      close(wgot["mdts"], truth(140238, hours_of(day0("2025-01-15"), 24), wl, wo))
      and wva["mdts"]["comment"].startswith("The mean direction at that hour."))
raises("waves: ERA5-Land has none", E.Era5Error, lambda: E.build(
    None, COAST, E.SET_LAND, E.STEP_DAILY, ["waves"], "2025-01-15", "2025-01-16", service=Fake(), plan_only=True, **kw),
    "ERA5-Land does not hold it")
plan = E.build(None, COAST, E.SET_ERA5, E.STEP_DAILY, ["t2m", "waves"], "2025-01-15", "2025-01-16", service=Fake(),
               plan_only=True, **kw)
check("waves: a look beforehand counts both files and names no path", len(plan["files"]) == 2 and plan["files"][1]["path"] is None
      and plan["requests"] == 2 and plan["bytes_before_compression"] == sum(f["bytes_before_compression"] for f in plan["files"])
      and plan["files"][1]["cols"] == ww.cols)

# ---- the expected wait ------------------------------------------------------------------------------------------------
check("the wait in words: nothing finer than a queue allows", [E.wait_words(s) for s in (20, 89, 600, 5340, 3 * 3600, 30 * 3600)]
      == ["about a minute", "about a minute", "about 10 minutes", "about 89 minutes", "about 3.0 hours", "about 30 hours"])
small, large = E.Ask("x", E.KIND_HOURLY, ["a"], [2025], [1], [1, 2, 3, 4]), E.Ask("x", E.KIND_HOURLY, ["a"], [2025], [1], [1, 2, 3, 4])
small.cost, large.cost = 864.0, 105120.0
check("the wait: a larger request is expected to take longer, ERA5-Land's hours longer than ERA5's, and a request "
      "whose cost Copernicus does not name is judged by its number of fields",
      E.expected_wait(E.SET_ERA5, small) < E.expected_wait(E.SET_ERA5, large)
      and E.expected_wait(E.SET_LAND, small) > E.expected_wait(E.SET_ERA5, small)
      and 25 <= E.expected_wait(E.SET_ERA5, small) <= 60 and 600 <= E.expected_wait(E.SET_ERA5, large) <= 800
      and E.Ask("x", E.KIND_HOURLY, ["a", "b"], [2025], [2], [1, 2, 3, 4]).fields() == 2 * 28 * 24
      and E.expected_wait(E.SET_ERA5, E.Ask("x", E.KIND_MONTHLY, ["a"], [2024, 2025], [1, 2, 3], [1, 2, 3, 4])) == 45.0 + 0.5 * 6)
del warned[:], said[:]
plan = E.build(None, BOX, E.SET_ERA5, E.STEP_DAILY, None, "2025-01-01", "2025-01-31", service=Fake(), plan_only=True, **kw)
check("the wait: a look beforehand gives the expected wait; a short one is not warned of; with no choice named the "
      "run is the air temperature and the precipitation",
      0 < plan["expected_seconds"] < 15 * 60 and not warned and plan["variables"] == ["t2m", "tp"]
      and any("Expected wait: about" in t and "Copernicus's queue decides" in t for t in said), str(said))
plan = E.build(None, LAND_BOX, E.SET_LAND, E.STEP_DAILY, ["t2m", "tp"], "2023-01-01", "2024-12-31", service=Fake(),
               plan_only=True, **kw)
check("the wait: a long one is warned of in a look beforehand too, without the word on cancelling",
      plan["expected_seconds"] > 15 * 60 and len(warned) == 1 and warned[0].startswith("This looks like a long wait: about ")
      and "requests" in warned[0] and "cancelled" not in warned[0], str(warned))
del warned[:]

# ---- the engine's own web code, against a stand-in for the Climate Data Store on this computer ------------------
KEY = "11111111-2222-3333-4444-555555555555"
FILE_BYTES = b"\x89HDF" + bytes(range(256)) * 40
JSON = {"Content-Type": "application/json"}


def keyed(status, answer):
    """An answer given only to a request that carries the key in its PRIVATE-TOKEN header."""
    def handler(req):
        if req.headers.get("private-token") != KEY:
            return 401, JSON, json.dumps({"title": "Authentication failed", "detail": "bad token " + str(
                req.headers.get("private-token"))})
        return status, JSON, json.dumps(answer(req) if callable(answer) else answer)
    return handler


with StandIn() as web:
    svc = E.Service(KEY, base=web.url + "api", timeout=10)
    svc.retry_pause = 0
    web.answer("/api/catalogue/v1/collections/ds", json={"title": "A dataset", "links": []})
    web.answer("/api/retrieve/v1/processes/ds/costing", json={"id": "size", "cost": 12.0, "limit": 100.0})
    web.answer("/api/retrieve/v1/processes/odd/costing", json={"id": "size"})
    web.answer("/api/retrieve/v1/processes/ds/execution", handler=keyed(201, {"jobID": "j1", "status": "accepted"}))
    web.answer("/api/retrieve/v1/processes/ds", json={"inputs": {
        "variable": {"schema": {"type": "array", "items": {"enum": ["a", "b"]}}},
        "year": {"schema": {"enum": ["2025"]}}, "area": {"schema": {}}}})
    web.answer("/api/profiles/v1/account/verification/pat", handler=keyed(200, {"email": "someone@example.org", "id": 7}))
    web.answer("/api/profiles/v1/account/licences", handler=keyed(200, {"licences": [
        {"id": "cc-by", "revision": 1}, {"id": "terms-of-use-cds", "revision": 13}]}))
    web.answer("/api/retrieve/v1/jobs/j1/results", handler=keyed(200, {"asset": {"value": {
        "href": web.url + "file/whole", "file:size": len(FILE_BYTES), "type": "application/netcdf"}}}))
    web.answer("/api/retrieve/v1/jobs/j1", method="DELETE", handler=keyed(200, {"status": "dismissed"}))
    web.answer("/api/retrieve/v1/jobs/j1", handler=keyed(200, {"status": "accepted"}), times=1)
    web.answer("/api/retrieve/v1/jobs/j1", handler=keyed(200, {"status": "successful"}))
    web.answer("/file/whole", body=FILE_BYTES)

    check("web: the catalogue, the names a request takes and the cost are asked WITHOUT the key",
          svc.collection("ds")["title"] == "A dataset"
          and svc.inputs_of("ds") == {"variable": ["a", "b"], "year": ["2025"], "area": None}
          and svc.cost("ds", {"variable": ["a"]}) == (12.0, 100.0)
          and all("private-token" not in r.headers for r in web.requests), str(web.requests))
    check("web: the cost is asked with the request itself, as Copernicus's own form does",
          web.asked("/api/retrieve/v1/processes/ds/costing")[0].json() == {"inputs": {"variable": ["a"]}}
          and web.asked("/api/retrieve/v1/processes/ds/costing")[0].method == "POST")
    check("web: every request says which program is asking", all(
        r.headers.get("user-agent") == E.USER_AGENT for r in web.requests) and "WildlifeTools" in E.USER_AGENT)
    check("web: a cost Copernicus does not state is 'not known', not an error", svc.cost("odd", {}) is None)
    before = len(web.requests)
    check("web: the key is accepted and the licences read; nothing of the account is kept or given back",
          svc.check_key() is True and svc.licences() == {"cc-by", "terms-of-use-cds"}
          and all(r.headers.get("private-token") == KEY for r in web.requests[before:]))
    job = svc.submit("ds", {"variable": ["a"]})
    check("web: a request is sent as Copernicus's form sends it, and is followed to its file",
          job == "j1" and web.asked("/api/retrieve/v1/processes/ds/execution")[0].json() == {"inputs": {"variable": ["a"]}}
          and svc.status(job)[0] == "accepted" and svc.status(job)[0] == "successful"
          and svc.results(job) == (web.url + "file/whole", len(FILE_BYTES)))
    dest = os.path.join(work, "download.bin")
    n = svc.fetch(web.url + "file/whole", dest, len(FILE_BYTES))
    check("web: the file is downloaded whole, and the key is NOT sent to the file store",
          n == len(FILE_BYTES) and open(dest, "rb").read() == FILE_BYTES
          and "private-token" not in web.asked("/file/whole")[0].headers)
    os.remove(dest)
    svc.dismiss("j1")
    check("web: a request is taken out of the queue", len(web.asked("/api/retrieve/v1/jobs/j1", method="DELETE")) == 1)
    check("web: the key is never in an address", all(KEY not in r.target for r in web.requests))

    # a file that does not come whole
    web.fail("/file/cut_stream", "cut stream", body=FILE_BYTES)
    web.fail("/file/cut", "cut", body=FILE_BYTES)
    for how in ("cut", "cut_stream"):
        raises("web: a download that stops halfway (%s) is an error" % how, E.Era5Error,
               lambda: svc.fetch(web.url + "file/" + how, dest, len(FILE_BYTES)))
        check("web: ... and neither the half that came nor its part file is kept (%s)" % how,
              not os.path.exists(dest) and not os.path.exists(dest + ".part"))
    raises("web: a file of another size than Copernicus named is not kept", E.Era5Error,
           lambda: svc.fetch(web.url + "file/whole", dest, len(FILE_BYTES) + 1), "cut short")
    check("web: ... nor its part file", not os.path.exists(dest) and not os.path.exists(dest + ".part"))
    web.answer("/file/gone", status=404, body="no such file")
    raises("web: a file that is not there", E.Era5Error, lambda: svc.fetch(web.url + "file/gone", dest), "(404)")
    web.fail("/file/refused", "refuse")
    raises("web: a file store that drops the connection", E.Era5Error, lambda: svc.fetch(web.url + "file/refused", dest))

    # Copernicus says no, or says nothing
    web.answer("/api/retrieve/v1/processes/closed/execution", status=403, json={
        "type": "permission denied", "title": "required licences not accepted",
        "detail": "Not all the required licences have been accepted; please visit the page to accept the required licence(s)."})
    raises("web: a licence not accepted names the dataset's own page", E.Era5Error, lambda: svc.submit("closed", {}),
           "/datasets/closed?tab=download#manage-licences")
    check("web: ... and the request is sent once, not again and again",
          len(web.asked("/api/retrieve/v1/processes/closed/execution")) == 1)
    web.answer("/api/retrieve/v1/processes/forbidden/execution", status=403, json={"title": "not for you"})
    raises("web: another refusal is given in Copernicus's own words", E.Era5Error, lambda: svc.submit("forbidden", {}),
           "(403). not for you")
    web.answer("/api/retrieve/v1/processes/nosuch/execution", status=404, json={"title": "process not found"})
    raises("web: a dataset Copernicus does not know", E.Era5Error, lambda: svc.submit("nosuch", {}), "process not found")
    web.answer("/api/retrieve/v1/processes/many/execution", status=429, json={"title": "too many requests"})
    raises("web: too many requests is said as a limit, with what to do", E.Era5Error, lambda: svc.submit("many", {}),
           "Wait a few minutes")
    web.answer("/api/retrieve/v1/processes/busy/execution", status=503, json={"title": "busy " + KEY})
    try:
        svc.submit("busy", {})
        check("web: Copernicus out of service", False)
    except E.Era5Error as e:
        check("web: Copernicus out of service is said, and a key it echoed is taken out of the message",
              "out of service" in str(e) and KEY not in str(e) and "<key>" in str(e) and e.status == 503)
    check("web: a request that Copernicus may have taken is NOT sent a second time",
          len(web.asked("/api/retrieve/v1/processes/busy/execution")) == 1)
    # (25 December 2026: a question about a request is asked ONCE by the service; the run asks again by itself, for
    # up to ten minutes, with a cancel seen all the while)
    web.answer("/api/retrieve/v1/jobs/shaky", status=500, body="<html>Internal Server Error</html>", times=2)
    web.answer("/api/retrieve/v1/jobs/shaky", handler=keyed(200, {"status": "running"}))
    svc.trouble_waits, svc.give_up_after = (0.02,), 30.0
    def through(question, service, cancelled, what):
        if not hasattr(E, "_through_trouble"):
            raise E.Era5Error("this engine does not go on asking")
        return E._through_trouble(question, service, cancelled, what)

    try:
        answer_ = through(lambda: svc.status("shaky"), svc, lambda: False, "the request")[0]
    except E.Era5Error as e_:
        answer_ = str(e_)
    check("web: a question that fails twice and then works is asked again", answer_ == "running"
          and len(web.asked("/api/retrieve/v1/jobs/shaky")) == 3, (answer_, len(web.asked("/api/retrieve/v1/jobs/shaky"))))
    web.answer("/api/retrieve/v1/jobs/down", status=500, body="<html>Internal Server Error</html>")
    try:
        svc.status("down")
        check("web: a service that stays down", False)
    except E.Era5Error as e:
        check("web: a service that is down is said in plain words, without its web page, after ONE question, and is "
              "marked as a failure that may pass",
              "busy or out of service" in str(e) and "<html" not in str(e) and len(web.asked("/api/retrieve/v1/jobs/down")) == 1
              and getattr(e, "passing", None) is True and e.status == 500 and "number 500" in getattr(e, "cause", ""),
              (len(web.asked("/api/retrieve/v1/jobs/down")), getattr(e, "passing", None)))
    svc.give_up_after = 0.3
    raises("web: a service that stays down for the time allowed ends the run's asking", E.Era5Error,
           lambda: through(lambda: svc.status("down"), svc, lambda: False, "the request for January"),
           "The questions to Copernicus about the request for January have failed for")
    svc.give_up_after = 30.0
    web.answer("/api/retrieve/v1/jobs/limited", status=429, json={"title": "too many requests"})
    raises("web: after a 429 nothing more is asked", E.Era5Error,
           lambda: through(lambda: svc.status("limited"), svc, lambda: False, "the request"), "Wait a few minutes")
    check("web: ... the question went out once", len(web.asked("/api/retrieve/v1/jobs/limited")) == 1)
    web.answer("/api/retrieve/v1/jobs/page", body="<html><body>Please sign in</body></html>", headers={"Content-Type": "text/html"})
    raises("web: a web page in place of data", E.Era5Error, lambda: svc.status("page"), "not the expected data")
    web.answer("/api/retrieve/v1/jobs/nojob/results", handler=keyed(200, {"asset": {}}))
    raises("web: a finished request with no file named", E.Era5Error, lambda: svc.results("nojob"), "named no file")
    web.answer("/api/retrieve/v1/processes/nonumber/execution", handler=keyed(201, {"status": "accepted"}))
    raises("web: a request taken without a number", E.Era5Error, lambda: svc.submit("nonumber", {}), "no number")
    web.fail("/api/retrieve/v1/jobs/refused", "refuse")
    raises("web: a connection that is dropped", E.Era5Error, lambda: svc.status("refused"))
    web.fail("/api/retrieve/v1/jobs/silent", "silence", seconds=4)
    quick = E.Service(KEY, base=web.url + "api", timeout=1)
    quick.retry_pause = 0
    try:
        quick._call("GET", "/retrieve/v1/jobs/silent", tries=1)
        check("web: a service that does not answer", False)
    except E.Era5Error as e:
        check("web: a service that does not answer is said as that", "did not answer in time" in str(e), str(e))
    patient = E.Service(KEY, base=web.url + "api", timeout=30)
    patient.question_timeout = 1
    began_ = time.time()
    try:
        patient.status("silent")
        check("web: a question about a request has a short time-out of its own", False)
    except E.Era5Error as e:
        check("web: a question about a request has a short time-out of its own, and no answer in that time is a "
              "failure that may pass", time.time() - began_ < 3.5 and getattr(e, "passing", None) is True,
              (time.time() - began_, str(e)))
    for how, name in (("cut", "cut"), ("cut_stream", "cut_stream")):
        try:
            svc.fetch(web.url + "file/" + how, dest, len(FILE_BYTES))
            check("web: a download that stops halfway may be tried again (%s)" % name, False)
        except E.Era5Error as e:
            check("web: a download that stops halfway may be tried again (%s)" % name, getattr(e, "passing", None) is True)
    try:
        svc.fetch(web.url + "file/gone", dest)
        check("web: a file that is not there is not tried again", False)
    except E.Era5Error as e:
        check("web: a file that is not there is not tried again", getattr(e, "passing", None) is False)
    try:
        svc.fetch(web.url + "file/whole", os.path.join(work, "no_such_folder", "x.bin"), len(FILE_BYTES))
        check("web: a download that cannot be WRITTEN", False)
    except E.Era5Error as e:
        check("web: a download that cannot be written is the computer's own trouble: it is said as that, Copernicus "
              "is not blamed, and it is not tried again", "could not be written" in str(e) and "no_such_folder" in str(e)
              and "stopped part way" not in str(e) and getattr(e, "passing", None) is False, str(e))
    except OSError as e:
        check("web: a download that cannot be written is said in plain words", False, repr(e))
    bad = E.Service("wrong-key-000", base=web.url + "api", timeout=10)
    try:
        bad.check_key()
        check("web: a key Copernicus does not accept", False)
    except E.Era5Error as e:
        check("web: a key Copernicus does not accept is said in plain words, with the page that shows the key",
              "did not accept the key" in str(e) and E.HOW_TO in str(e) and e.status == 401)
        check("web: the key is never in a message", "wrong-key-000" not in str(e))
    raises("web: a call that needs the key says so when there is none, and asks nothing", E.Era5Error,
           lambda: E.Service(None, base=web.url + "api").check_key(), "No Copernicus key is saved")
    # (independent review, 2026-12-25: a saved key with a line break in it was quoted whole in the tool's messages
    # and in the error report that asks to be e-mailed. The text below is made up.)
    broken_ = "abcd1234\n-made-up-5678"
    check("the key: text that cannot be a key is told from text that can",
          [E.could_be_key(t) for t in (KEY, "wrong-key-000", broken_, "with a space 12", "short", "x" * 201, "", None)]
          == [True, True, False, False, False, False, False, False])
    n_before_ = len(web.requests)
    try:
        E.Service(broken_, base=web.url + "api", timeout=10).check_key()
        got_ = None
    except BaseException as e_:                                      # noqa: BLE001
        got_ = e_
    check("the key: one with a line break in it is refused in plain words, no part of it is in the message, and "
          "nothing is sent", isinstance(got_, E.Era5Error) and "cannot be a key" in str(got_)
          and "abcd1234" not in str(got_) and "5678" not in str(got_) and len(web.requests) == n_before_,
          (type(got_).__name__, len(web.requests) - n_before_))
    read_was_, env_was_ = E.G._read_windows_credential, os.environ.get(E.KEY_ENV)
    try:
        E.G._read_windows_credential = lambda target: None
        os.environ[E.KEY_ENV] = broken_
        try:
            STORED_KEY_ITSELF()
            got_ = None
        except BaseException as e_:                                  # noqa: BLE001
            got_ = e_
        check("the key: a saved one that cannot be a key is not handed to the run: the message says where it is kept "
              "and holds no part of it", isinstance(got_, E.Era5Error) and "in the environment variable " + E.KEY_ENV in str(got_)
              and "abcd1234" not in str(got_) and "5678" not in str(got_), repr(got_)[:60])
        os.environ[E.KEY_ENV] = "  " + KEY + "\n"
        check("the key: spaces and a line break AROUND a key are no fault", STORED_KEY_ITSELF() == KEY)
    finally:
        E.G._read_windows_credential = read_was_
        if env_was_ is None:
            os.environ.pop(E.KEY_ENV, None)
        else:
            os.environ[E.KEY_ENV] = env_was_
    web.answer("/api/retrieve/v1/jobs/whoknows", method="DELETE", status=500, body="no")
    check("web: taking a request out of the queue never raises, and says when Copernicus could not be told",
          svc.dismiss("whoknows") is False and svc.dismiss("j1") is True)
    web.answer("/api/retrieve/v1/jobs/nothere", method="DELETE", status=404, json={"title": "job not found"})
    check("web: ... a request Copernicus no longer has is not one that may still be in its queue",
          svc.dismiss("nothere") is True)

# a whole run with the engine's own web code: every address, in order, and what carries the key
with StandIn() as web:
    maker = Fake()
    order = []

    def execution(req):
        dataset_id = req.path.split("/")[-2]
        return {"jobID": maker.submit(dataset_id, req.json()["inputs"]), "status": "accepted"}

    def result(req):
        job_ = req.path.split("/")[-2]
        return {"asset": {"value": {"href": web.url + "store/" + job_ + ".nc", "type": "application/netcdf",
                                    "file:size": os.path.getsize(made(job_))}}}

    def made(job_):
        p_ = os.path.join(work, "store_" + job_ + ".nc")
        if not os.path.exists(p_):
            maker.fetch("fake://" + job_, p_)
        return p_

    def stored(req):
        with open(made(os.path.basename(req.path)[:-3]), "rb") as fh_:
            return 200, {"Content-Type": "application/netcdf"}, fh_.read()

    web.answer("/api/catalogue/v1/collections/", handler=lambda req: (200, JSON, json.dumps(
        maker.collection(req.path.split("/")[-1]))))
    web.answer(lambda req: req.path.endswith("/costing"), json={"id": "size", "cost": 1.0, "limit": 121000.0})
    web.answer(lambda req: req.path.endswith("/execution"), handler=keyed(201, execution))
    web.answer("/api/retrieve/v1/processes/", json={"inputs": {k: {"schema": {}} for k in (
        "variable", "year", "month", "day", "time", "area", "data_format", "download_format", "product_type")}})
    web.answer("/api/profiles/v1/account/verification/pat", handler=keyed(200, {"email": "someone@example.org"}))
    web.answer("/api/profiles/v1/account/licences", handler=keyed(200, {"licences": [{"id": "cc-by", "revision": 1}]}))
    web.answer(lambda req: req.path.endswith("/results"), handler=keyed(200, result))
    web.answer("/api/retrieve/v1/jobs/", method="DELETE", handler=keyed(200, {"status": "dismissed"}))
    web.answer("/api/retrieve/v1/jobs/job1", handler=keyed(200, {"status": "accepted"}), times=1)
    web.answer("/api/retrieve/v1/jobs/job1", handler=keyed(200, {"status": "running"}), times=1)
    web.answer("/api/retrieve/v1/jobs/job3", handler=keyed(200, {"status": "accepted"}))     # the third never gets its turn
    web.answer("/api/retrieve/v1/jobs/", handler=keyed(200, {"status": "successful"}))
    web.answer("/store/", handler=stored)
    real = E.Service(KEY, base=web.url + "api", timeout=10)
    real.pause, real.waits, real.retry_pause = 0, (0,), 0
    out_nc = os.path.join(work, "over_the_web.nc")
    out = E.build(out_nc, BOX, E.SET_ERA5, E.STEP_DAILY, "wind10", "2025-01-31", "2025-02-01", day_offset=0, service=real, **kw)
    got, _a, _v = read_out(out_nc)
    want = expect(H(datetime.datetime(2025, 2, 1)), 24, out["window"].lat_centers(), out["window"].lon_centers())
    check("a run over the web: the file holds the values, from two requests", out["requests"] == 2 and out["periods"] == 2
          and all(np.allclose(got[c][1], want[c], atol=2e-4) for c in want) and out["downloaded_bytes"] > 0)
    paths = [(r.method, r.path) for r in web.requests]
    first_send = paths.index(("POST", "/api/retrieve/v1/processes/reanalysis-era5-single-levels/execution"))
    check("a run over the web: what Copernicus has and what a request costs are asked first, without the key; then the "
          "key and the licences are checked; only then is anything requested",
          all("private-token" not in r.headers for r in web.requests if "/catalogue/" in r.path or r.path.endswith("/costing")
              or "/store/" in r.path or r.path == "/api/retrieve/v1/processes/reanalysis-era5-single-levels")
          and ("POST", "/api/profiles/v1/account/verification/pat") in paths[:first_send]
          and ("GET", "/api/profiles/v1/account/licences") in paths[:first_send], str(paths[:12]))
    check("a run over the web: one request at a time (the second is sent after the first one's file has come)",
          paths.index(("GET", "/store/job1.nc")) < paths.index(("GET", "/api/retrieve/v1/jobs/job2")), str(paths))
    check("a run over the web: the first request is asked about until it is ready; nothing is taken out of the queue",
          len(web.asked("/api/retrieve/v1/jobs/job1", method="GET")) == 4 and not web.asked(method="DELETE"))
    check("a run over the web: the licence is never accepted by the tool (nothing is ever PUT)",
          all(r.method in ("GET", "POST") for r in web.requests))
    check("a run over the web: every request was one the stand-in expected", web.unanswered == [], str(web.unanswered))

    # cancelled while the second run's request waits: it is taken out of Copernicus's queue
    looks = {"n": 0}

    def cancel_later():
        looks["n"] += 1
        return looks["n"] > 8

    raises("a run over the web, cancelled while it waits", E.Cancelled, lambda: E.build(
        os.path.join(work, "web_cancel.nc"), BOX, E.SET_ERA5, E.STEP_DAILY, "wind10", "2025-03-05", "2025-03-05", day_offset=0,
        service=real, cancelled=cancel_later, **kw))
    check("a run over the web, cancelled: the waiting request is deleted at Copernicus and no file is left",
          [r.path for r in web.asked(method="DELETE")] == ["/api/retrieve/v1/jobs/job3"] and nothing_left("web_cancel.nc"))

# a whole run over the web while Copernicus is out of service for a moment and its file store cuts a download
with StandIn() as web:
    maker = Fake()

    def made2(job_):
        p_ = os.path.join(work, "store2_" + job_ + ".nc")
        if not os.path.exists(p_):
            maker.fetch("fake://" + job_, p_)
        return p_

    web.answer("/api/catalogue/v1/collections/", handler=lambda req: (200, JSON, json.dumps(
        maker.collection(req.path.split("/")[-1]))))
    web.answer(lambda req: req.path.endswith("/costing"), json={"id": "size", "cost": 1.0, "limit": 121000.0})
    web.answer(lambda req: req.path.endswith("/execution"), handler=keyed(201, lambda req: {
        "jobID": maker.submit(req.path.split("/")[-2], req.json()["inputs"]), "status": "accepted"}))
    web.answer("/api/retrieve/v1/processes/", json={"inputs": {k: {"schema": {}} for k in (
        "variable", "year", "month", "day", "time", "area", "data_format", "download_format", "product_type")}})
    web.answer("/api/profiles/v1/account/verification/pat", handler=keyed(200, {"email": "someone@example.org"}))
    web.answer("/api/profiles/v1/account/licences", handler=keyed(200, {"licences": [{"id": "cc-by", "revision": 1}]}))
    web.answer(lambda req: req.path.endswith("/results"), status=502, body="<html>Bad Gateway</html>", times=1)
    web.answer(lambda req: req.path.endswith("/results"), handler=keyed(200, lambda req: {"asset": {"value": {
        "href": web.url + "store2/" + req.path.split("/")[-2] + ".nc", "type": "application/netcdf",
        "file:size": os.path.getsize(made2(req.path.split("/")[-2]))}}}))
    web.answer("/api/retrieve/v1/jobs/", method="DELETE", handler=keyed(200, {"status": "dismissed"}))
    web.answer("/api/retrieve/v1/jobs/job1", handler=keyed(200, {"status": "accepted"}), times=1)
    web.answer("/api/retrieve/v1/jobs/job1", status=503, json={"title": "Service Unavailable"}, times=2)
    web.fail("/api/retrieve/v1/jobs/job1", "refuse", times=1)
    web.answer("/api/retrieve/v1/jobs/", handler=keyed(200, {"status": "successful"}))
    web.fail("/store2/", "cut", times=1, body=FILE_BYTES)
    web.answer("/store2/", handler=lambda req: (200, {"Content-Type": "application/netcdf"},
                                                open(made2(os.path.basename(req.path)[:-3]), "rb").read()))
    real = E.Service(KEY, base=web.url + "api", timeout=10)
    real.pause, real.waits, real.retry_pause = 0, (0,), 0
    real.trouble_waits, real.fetch_waits = (0.02,), (0,)
    said[:], warned[:] = [], []
    out_nc = os.path.join(work, "through_trouble.nc")
    try:
        out = E.build(out_nc, BOX, E.SET_ERA5, E.STEP_DAILY, "wind10", "2025-02-03", "2025-02-04", day_offset=0,
                      service=real, **kw)
        got, _a, _v = read_out(out_nc)
        want = expect(H(datetime.datetime(2025, 2, 3)), 24, out["window"].lat_centers(), out["window"].lon_centers())
        check("a run over the web through trouble (two answers 503, a dropped connection, a 502 and a download cut "
              "short): the file is whole and right", all(np.allclose(got[c][0], want[c], atol=2e-4) for c in want))
    except E.Era5Error as e_:
        check("a run over the web through trouble: the run is made", False, str(e_)[:200])
    check("a run over the web through trouble: the request was sent ONCE, and nothing was taken out of the queue",
          len(web.asked(lambda req: req.path.endswith("/execution"))) == 1 and not web.asked(method="DELETE"),
          len(web.asked(lambda req: req.path.endswith("/execution"))))
    check("a run over the web through trouble: the questions and the download were made again (5 questions, 2 for the "
          "file's address, 2 downloads)", len(web.asked("/api/retrieve/v1/jobs/job1", method="GET")) == 7
          and len(web.asked("/store2/")) == 2, (len(web.asked("/api/retrieve/v1/jobs/job1", method="GET")),
                                              len(web.asked("/store2/"))))
    check("a run over the web through trouble: the run said what happened: a warning for each stretch without an "
          "answer and for the download, and a line when Copernicus answered again",
          sum("A question to Copernicus about the request for" in x and "failed: it " in x for x in warned) == 2
          and sum("is downloaded again" in x for x in warned) == 1
          and sum("is answering again" in x for x in said) == 2, (str(warned)[:300], len(said)))


# ---- potential evapotranspiration: ECMWF's name for what Copernicus lists as potential evaporation
pet_element = [e for e in E.ELEMENTS if e.key == "pet"][0]
check("potential evapotranspiration: the choice and its variable carry ECMWF's name, and the choice names "
      "Copernicus's too; the short name is pet, no choice or variable is named pev, and what is asked of Copernicus "
      "is unchanged",
      pet_element.label == "Potential evapotranspiration (named potential evaporation by Copernicus)"
      and pet_element.items[0].variable.label == "Potential evapotranspiration"
      and pet_element.items[0].variable.code == "pet"
      and not [e for e in E.ELEMENTS if e.key == "pev"]
      and not [e for e in E.ELEMENTS for i in getattr(e, "items", []) if i.variable.code == "pev"]
      and all(src.name == "potential_evaporation" and src.param == 228251 for src in pet_element.items[0].sources.values())
      and "Copernicus lists this variable under the name potential evaporation" in pet_element.caution
      and "the variable is written as pet (Copernicus's short name for it is pev)" in pet_element.caution,
      pet_element.label)
for dataset, page, words in ((E.SET_ERA5, E.ERA5_DOC, "well watered"), (E.SET_LAND, E.LAND_DOC, "pan evaporation")):
    fake = Fake()
    out = E.build(os.path.join(work, "pet_%s.nc" % dataset.replace("-", "_")), BOX, dataset, E.STEP_DAILY, ["pet"],
                  "2025-02-01", "2025-02-02", service=fake, **kw)
    got, attrs, va = read_out(out["path"])
    md = E.metadata_parts(out)["description"]
    check("potential evapotranspiration of %s: asked of Copernicus as potential_evaporation; the variable in the file "
          "is pet, named potential evapotranspiration, and says that Copernicus's own name is another, with ECMWF's page"
          % dataset,
          all(i["variable"] == ["potential_evaporation"] for _d, i in fake.sent) and "pet" in got and "pev" not in got
          and va["pet"]["long_name"].startswith("potential evapotranspiration (Copernicus's potential evaporation)")
          and "This tool calls the variable potential evapotranspiration and writes it as pet. Copernicus's own name "
              "for it is potential evaporation (pev)" in va["pet"]["comment"]
          and "section \"Actual and potential evapotranspiration\", " + page + ", read 5 December 2026)" in va["pet"]["comment"]
          and words in va["pet"]["comment"] and va["pet"]["units"] == "mm" and va["pet"]["original_units"] == "m",
          va["pet"]["comment"])
    check("potential evapotranspiration of %s: the metadata uses the name and says the same of Copernicus's" % dataset,
          "<b>Potential evapotranspiration</b> (pet), in mm." in md
          and "Copernicus's own name for it is potential evaporation (pev)" in md and page.rsplit("/", 1)[1] in md,
          md[:1800])
check("potential evapotranspiration: the page of ERA5-Land is ECMWF's own documentation of it",
      E.LAND_DOC == "https://confluence.ecmwf.int/spaces/CKB/pages/140385202/ERA5-Land+data+documentation")

# ---- how Copernicus asks for the data to be cited (Jeff, 5 December 2026: "Yes, add Copernicus's citations") ----
N_TILDE, A_ACUTE, E_ACUTE = chr(0xF1), chr(0xE1), chr(0xE9)     # the suite's own source stays plain ASCII
CDS_WORDS = "Copernicus Climate Change Service (C3S) Climate Data Store (CDS)"
four = sorted(E.SETS[s][k] for s in E.DATASETS for k in (E.KIND_HOURLY, E.KIND_MONTHLY))
check("citations: Copernicus's wording is held for each of the four datasets, entry and data, with one DOI in both",
      sorted(E.CITATIONS) == four and all(
          len(p) == 2 and p[0].startswith("Copernicus Climate Change Service (20") and "DOI: 10.24381/cds." in p[0]
          and p[0].rsplit("DOI: ", 1)[1] == p[1].rsplit("DOI: ", 1)[1] and "Accessed" not in p[0] + p[1]
          and CDS_WORDS in p[0] and CDS_WORDS in p[1] for p in E.CITATIONS.values()), str(sorted(E.CITATIONS)))
check("citations: the wording is Copernicus's to the letter, with the letters of the authors' names",
      E.CITATIONS["reanalysis-era5-single-levels"] == (
          "Copernicus Climate Change Service (2023): ERA5 hourly data on single levels from 1940 to present. "
          + CDS_WORDS + ". DOI: 10.24381/cds.adbb2d47",
          "Hersbach, H., Bell, B., Berrisford, P., Biavati, G., Hor" + A_ACUTE + "nyi, A., Mu" + N_TILDE
          + "oz Sabater, J., Nicolas, J., Peubey, C., Radu, R., Rozum, I., Schepers, D., Simmons, A., Soci, C., "
          "Dee, D., Th" + E_ACUTE + "paut, J-N. (2023): ERA5 hourly data on single levels from 1940 to present. "
          + CDS_WORDS + ", DOI: 10.24381/cds.adbb2d47")
      and E.CITATIONS["reanalysis-era5-single-levels-monthly-means"][1].endswith(
          "paut, J-N. (2023): ERA5 monthly averaged data on single levels from 1940 to present. " + CDS_WORDS
          + ", DOI: 10.24381/cds.f17050d7")
      and E.CITATIONS["reanalysis-era5-land"] == (
          "Copernicus Climate Change Service (2019): ERA5-Land hourly data from 1950 to present. " + CDS_WORDS
          + ". DOI: 10.24381/cds.e2161bac",
          "Mu" + N_TILDE + "oz Sabater, J. (2019): ERA5-Land hourly data from 1950 to present. " + CDS_WORDS
          + ". DOI: 10.24381/cds.e2161bac")
      and E.CITATIONS["reanalysis-era5-land-monthly-means"] == (
          "Copernicus Climate Change Service (2022): ERA5-Land monthly averaged data from 1950 to present. "
          + CDS_WORDS + ". DOI: 10.24381/cds.68d2bb30",
          "Mu" + N_TILDE + "oz Sabater, J. (2019): ERA5-Land monthly averaged data from 1950 to present. "
          + CDS_WORDS + ". DOI: 10.24381/cds.68d2bb30"))
check("citations: the engine's own source is plain ASCII all the same",
      all(b < 128 for b in open(E.__file__.replace(".pyc", ".py"), "rb").read()))
check("citations: a date of access is written as Copernicus's examples write one, whatever the machine's language",
      E.accessed_words(datetime.date(2026, 12, 5)) == "05-Dec-2026"
      and E.accessed_words(datetime.date(2027, 3, 31)) == "31-Mar-2027"
      and [E.accessed_words(datetime.date(2026, m, 1))[3:6] for m in range(1, 13)] == [
          "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])
REAL_DOI = {i: p[0].rsplit("DOI: ", 1)[1] for i, p in E.CITATIONS.items()}
land = {"id": "reanalysis-era5-land", "title": "ERA5-Land hourly", "doi": REAL_DOI["reanalysis-era5-land"]}
lines = E.citation_lines({E.KIND_HOURLY: land}, datetime.date(2026, 12, 5))
check("citations: one dataset gives a lead and two lines, entry then data, each ending with the day of the run",
      len(lines) == 3 and lines[0] == E.CITE_LEAD and "5 December 2026" in lines[0]
      and lines[1] == "Catalogue entry: " + E.CITATIONS[land["id"]][0] + " (Accessed on 05-Dec-2026)"
      and lines[2] == "Data: " + E.CITATIONS[land["id"]][1] + " (Accessed on 05-Dec-2026)", str(lines))
check("citations: a record that names no DOI is cited all the same; nothing read, nothing said",
      len(E.citation_lines({E.KIND_HOURLY: dict(land, doi=None)}, datetime.date(2026, 12, 5))) == 3
      and E.citation_lines({}, datetime.date(2026, 12, 5)) == [])
lines = E.citation_lines({E.KIND_HOURLY: dict(land, doi="10.24381/cds.another"),
                          E.KIND_MONTHLY: {"id": "a-new-dataset", "title": "A new dataset", "doi": "10.1/x"}},
                         datetime.date(2026, 12, 5))
check("citations: wording that Copernicus may have changed is never given: a dataset whose DOI is no longer the "
      "wording's, or one that is not known, is sent to its own page",
      len(lines) == 3 and not any("Accessed on" in t or "Catalogue entry" in t for t in lines)
      and lines[0].startswith("Copernicus asks everyone who uses its data to cite") and "5 December" not in lines[0]
      and lines[1].endswith('"Citation and attribution" on its page: ' + E.SITE + "/datasets/reanalysis-era5-land")
      and lines[2] == 'Copernicus\'s own citations of A new dataset are under "Citation and attribution" on its '
                      "page: " + E.SITE + "/datasets/a-new-dataset", str(lines))
fake = Fake()
fake.dois = REAL_DOI
out = E.build(os.path.join(work, "cited.nc"), LAND_BOX, E.SET_LAND, E.STEP_DAILY, ["t2m"], "2025-01-31", "2025-02-01",
              service=fake, **kw)
got, attrs, va = read_out(out["path"])
ref = attrs["references"]
munoz = "Data: Mu" + N_TILDE + "oz Sabater, J. (2019): ERA5-Land hourly data from 1950 to present. "
check("citations: a run's file holds Copernicus's citations of the dataset it read, with the day of the run, then "
      "Copernicus's site; the letters of the names come back from the file as they went in",
      ref.startswith(E.CITE_LEAD + " Catalogue entry: Copernicus Climate Change Service (2019): ERA5-Land hourly data ")
      and "DOI: 10.24381/cds.e2161bac (Accessed on 04-Dec-2026) " + munoz in ref
      and ref.endswith("DOI: 10.24381/cds.e2161bac (Accessed on 04-Dec-2026) " + E.SITE)
      and ref.count("Accessed on") == 2 and "\n" not in ref and out["cite_lines"] == out["files"][0]["cite_lines"]
      and "Contains modified Copernicus Climate Change Service information 2026." in attrs["comment"], ref)
md = E.metadata_parts(out["files"][0])
check("citations: the metadata gives them as a list under a heading of their own, and in the credits after the credit",
      "<p><b>How to cite the data.</b> " + E.G.html_text(E.CITE_LEAD) + "</p><ul><li>Catalogue entry: Copernicus "
      "Climate Change Service (2019): ERA5-Land hourly data from 1950 to present. " in md["description"]
      and "</li><li>" + munoz in md["description"]
      and md["description"].index("How to cite the data.") > md["description"].index("Source and credit.")
      and md["description"].index("How to cite the data.") < md["description"].index("Links to the source:")
      and md["credits"].startswith(out["citation"] + " " + E.CITE_LEAD + " Catalogue entry: ")
      and md["credits"].endswith("DOI: 10.24381/cds.e2161bac (Accessed on 04-Dec-2026)") and munoz in md["credits"],
      md["credits"])
fake = Fake()
fake.dois = REAL_DOI
out = E.build(os.path.join(work, "cited_two.nc"), LAND_BOX, E.SET_LAND, E.STEP_MONTHLY, ["t2m", "t2m_extremes"],
              "2025-02-01", "2025-02-28", service=fake, **kw)
check("citations: a run that read two datasets cites both, entry and data of each",
      sorted(set(d for d, _i in fake.sent)) == ["reanalysis-era5-land", "reanalysis-era5-land-monthly-means"]
      and len(out["cite_lines"]) == 5 and [t.split(":")[0] for t in out["cite_lines"][1:]] == [
          "Catalogue entry", "Data", "Catalogue entry", "Data"]
      and "ERA5-Land hourly data from 1950 to present" in out["cite_lines"][1]
      and "Copernicus Climate Change Service (2022): ERA5-Land monthly averaged data" in out["cite_lines"][3]
      and out["cite_lines"][4].startswith("Data: Mu" + N_TILDE + "oz Sabater, J. (2019): ERA5-Land monthly averaged"),
      str(out["cite_lines"]))
fake = Fake()
out = E.build(os.path.join(work, "cited_not.nc"), LAND_BOX, E.SET_LAND, E.STEP_DAILY, ["t2m"], "2025-01-31", "2025-02-01",
              service=fake, **kw)
got, attrs, va = read_out(out["path"])
md = E.metadata_parts(out["files"][0])
check("citations: where the catalogue's DOI is not the wording's, the file and its metadata name the dataset's page "
      "and give no citation of this tool's keeping",
      "Accessed on" not in attrs["references"] and attrs["references"].endswith(
          'on its page: ' + E.SITE + "/datasets/reanalysis-era5-land " + E.SITE)
      and "How to cite the data." in md["description"] and "Catalogue entry" not in md["description"]
      and "/datasets/reanalysis-era5-land" in md["credits"], attrs["references"])

# ---- a projected study area of many vertices with one long straight side (independent review, 2026-12-25) ----------
# 400 km wide in UTM zone 12, 604 vertices, 600 of them along the south side: the straight north side bows north
# when it is unprojected. Shapes of 400 vertices or more were not given vertices along their sides before. (The
# one part of this suite that needs arcpy.)
import arcpy  # noqa: E402

utm12_ = arcpy.SpatialReference(26912)
many_ = arcpy.Polygon(arcpy.Array([arcpy.Point(300000, 4000000), arcpy.Point(700000, 4000000)]
                                  + [arcpy.Point(700000 - 400000.0 * i_ / 600, 3960000) for i_ in range(601)]), utm12_)
mid_ = arcpy.PointGeometry(arcpy.Point(500000, 4000000), utm12_).projectAs(arcpy.SpatialReference(4326)).firstPoint
end_ = arcpy.PointGeometry(arcpy.Point(300000, 4000000), utm12_).projectAs(arcpy.SpatialReference(4326)).firstPoint
many_gdb_ = arcpy.management.CreateFileGDB(work, "many_vertices.gdb")[0]
many_fc_ = arcpy.management.CreateFeatureclass(many_gdb_, "many", "POLYGON", spatial_reference=utm12_)[0]
with arcpy.da.InsertCursor(many_fc_, ["SHAPE@"]) as cur_:
    cur_.insertRow([many_])
box_ = E.study_area_box(layer=many_fc_)
check("study area: a projected polygon of 604 vertices with a straight side 400 km long: the rectangle reaches the "
      "latitude of the side's middle, which lies %.4f degrees north of its ends" % (mid_.Y - end_.Y),
      mid_.Y - end_.Y > 0.005 and box_[3] >= mid_.Y - 1e-4, (box_, mid_.Y, end_.Y))
two_fc_ = arcpy.management.CreateFeatureclass(many_gdb_, "two_sides", "POINT", spatial_reference=arcpy.SpatialReference(4326))[0]
with arcpy.da.InsertCursor(two_fc_, ["SHAPE@XY"]) as cur_:
    cur_.insertRow([(179.6, -17.0)])
    cur_.insertRow([(-178.8, -18.0)])
notes_ = []
try:
    box_ = E.study_area_box(two_fc_, None, notes_)
except (E.Era5Error, TypeError) as e_:
    box_, notes_ = (0, 0, 0, 0), [str(e_)]
check("study area: points on both sides of the 180th meridian give the rectangle ACROSS it, 1.6 degrees wide, not a "
      "band round the globe", abs(box_[0] - 179.6) < 1e-9 and abs(box_[2] - 181.2) < 1e-9
      and abs(box_[1] + 18.0) < 1e-9 and abs(box_[3] + 17.0) < 1e-9, str(box_))
check("study area: ... and the run is told to say so, with the numbers for the band the other way round",
      len(notes_) == 1 and "taken across that meridian" in notes_[0] and "181.2 (178.8 W)" in notes_[0]
      and "1.6 degrees wide" in notes_[0] and "(358.4 degrees wide)" in notes_[0]
      and "west -178.8, east 179.6" in notes_[0], str(notes_)[:500])
if hasattr(E, "longitude_band"):
    notes_ = []
    check("study area: a rectangle typed as 170 to 190 is taken as typed, and the run says that it lies across the "
          "meridian", E.study_area_box(None, arcpy.Extent(170, -20, 190, -10), notes_) == (170.0, -20.0, 190.0, -10.0)
          and len(notes_) == 1 and "190 (170 W)" in notes_[0], str(notes_))
    notes_ = []
    check("study area: ... typed as -190 to -170 it is the same rectangle, and the run says how it was given",
          E.study_area_box(None, arcpy.Extent(-190, -20, -170, -10), notes_) == (170.0, -20.0, 190.0, -10.0)
          and "given as -190 to -170" in notes_[0], str(notes_))
    notes_ = []
    check("study area: a rectangle between -180 and 180 is as before, without a word; so is a band through Greenwich",
          E.study_area_box(None, arcpy.Extent(-112, 34, -110, 36), notes_) == (-112.0, 34.0, -110.0, 36.0)
          and E.study_area_box(None, arcpy.Extent(-170, -5, 170, 5), notes_) == (-170.0, -5.0, 170.0, 5.0) and notes_ == [])

    class Numbers(object):
        spatialReference = None

        def __init__(self, x0, y0, x1, y1):
            self.XMin, self.YMin, self.XMax, self.YMax = x0, y0, x1, y1

    for bad_ in ((10, 0, 5, 1), (-200, 0, 170, 1), (500000, 4000000, 600000, 4100000)):
        raises("study area: numbers that are no rectangle of degrees %s" % (bad_,), E.Era5Error,
               lambda: E.study_area_box(None, Numbers(*bad_)), "170 and 190")
    notes_ = []
    box_ = E.study_area_box(None, arcpy.Extent(170, 50, 190, 55, spatial_reference=arcpy.SpatialReference(4269)), notes_)
    check("study area: a rectangle across the meridian in another geographic coordinate system (NAD 83) is projected "
          "side by side", abs(box_[0] - 170) < 0.01 and abs(box_[2] - 190) < 0.01 and abs(box_[1] - 50) < 0.01
          and abs(box_[3] - 55) < 0.01 and len(notes_) == 1, str(box_))
    # a rectangle drawn on a projected map of the Pacific (WGS 1984 PDC Mercator, central meridian 150 E)
    pdc_ = arcpy.SpatialReference(3832)
    per_ = 111319.490793
    notes_ = []
    box_ = E.study_area_box(None, arcpy.Extent((170 - 150) * per_, -1000000, (190 - 150) * per_, 1000000,
                                               spatial_reference=pdc_), notes_)
    check("study area: a rectangle drawn on a projected map of the Pacific, from 170 E to 170 W, is taken across the "
          "meridian", abs(box_[0] - 170) < 0.01 and abs(box_[2] - 190) < 0.01 and len(notes_) == 1
          and "taken across that meridian" in notes_[0], (box_, notes_))
    notes_ = []
    box_ = E.study_area_box(None, arcpy.Extent((100 - 150) * per_, -1000000, (300 - 150) * per_, 1000000,
                                               spatial_reference=pdc_), notes_)
    check("study area: ... one 200 degrees wide, from 100 E to 60 W, is taken across it too (it is one shape)",
          abs(box_[0] - 100) < 0.01 and abs(box_[2] - 300) < 0.01, (box_, notes_))
    notes_ = []
    check("study area: a rectangle typed as -200 to 100 keeps its numbers, and the run says that it lies across the "
          "meridian", E.study_area_box(None, arcpy.Extent(-200, 0, 100, 5), notes_) == (-200.0, 0.0, 100.0, 5.0)
          and len(notes_) == 1 and "from -200 (160 E) to 100 degrees" in notes_[0] and "given as" not in notes_[0],
          str(notes_))
    # a map centered on 160 W that shows 30 E round to 10 E: the band would end at 370, and is written from -330
    m160_ = arcpy.SpatialReference()
    m160_.loadFromString(
        'PROJCS["Mercator_160W",GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984",SPHEROID["WGS_1984",6378137.0,'
        '298.257223563]],PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]],PROJECTION["Mercator"],'
        'PARAMETER["False_Easting",0.0],PARAMETER["False_Northing",0.0],PARAMETER["Central_Meridian",-160.0],'
        'PARAMETER["Standard_Parallel_1",0.0],UNIT["Meter",1.0]]')
    notes_ = []
    try:
        box_ = E.study_area_box(None, arcpy.Extent(-170 * per_, -1000000, 170 * per_, 1000000,
                                                   spatial_reference=m160_), notes_)
        cells_ = E.window_for_box(E.SET_ERA5, box_, margin=0)
        check("study area: a rectangle 340 degrees wide on a map centered on 160 W (30 E round to 10 E) is one band, "
              "no longitude of it past 360", abs(box_[0] + 330) < 0.01 and abs(box_[2] - 10) < 0.01
              and abs(cells_.area()[1] - 30) < 0.01 and abs(cells_.area()[3] - 10) < 0.01, (box_, cells_.area()))
    except E.Era5Error as e_:
        check("study area: a rectangle 340 degrees wide on a map centered on 160 W is one band", False, str(e_)[:200])
    wide_fc_ = arcpy.management.CreateFeatureclass(many_gdb_, "wide", "POINT", spatial_reference=arcpy.SpatialReference(4326))[0]
    with arcpy.da.InsertCursor(wide_fc_, ["SHAPE@XY"]) as cur_:
        for x_ in (80.0, -80.0, 170.0, -170.0):
            cur_.insertRow([(x_, 0.0)])
    notes_ = []
    box_ = E.study_area_box(wide_fc_, None, notes_)
    check("study area: features spread over more than half the globe keep the band through Greenwich, and the run "
          "offers the narrower band across the meridian with its numbers",
          abs(box_[0] + 170.0) < 1e-9 and abs(box_[2] - 170.0) < 1e-9 and len(notes_) == 1
          and "more than half the globe" in notes_[0] and "from -170 to 170 degrees of longitude" in notes_[0]
          and "(340 degrees wide)" in notes_[0] and "in 200 degrees" in notes_[0]
          and "west 80, east 280" in notes_[0], (box_, notes_))

# =====================================================================================================================
#  The minor faults of the independent review (25 December 2026). The check of each fault was seen to fail on the
#  engine as it stood before the fix. The checks that say "as before" pass on both, and so does the one on the
#  waves' own file, which the earlier change to how an output is replaced had already put right.
# =====================================================================================================================
def tried(fn):
    """(what fn gave, None) or (None, the error it raised): a check must FAIL on an engine without the fix, and
    not stop the suite."""
    try:
        return fn(), None
    except Exception as e_:                                      # noqa: BLE001
        return None, e_


edges_gdb = arcpy.management.CreateFileGDB(work, "edges.gdb")[0]


def poly_layer(name, w_, s_, e_, n_):
    fc_ = arcpy.management.CreateFeatureclass(edges_gdb, name, "POLYGON", spatial_reference=arcpy.SpatialReference(4326))[0]
    with arcpy.da.InsertCursor(fc_, ["SHAPE@"]) as cur_:
        cur_.insertRow([arcpy.Polygon(arcpy.Array([arcpy.Point(w_, s_), arcpy.Point(w_, n_), arcpy.Point(e_, n_),
                                                   arcpy.Point(e_, s_)]), arcpy.SpatialReference(4326))])
    return fc_


# -- a layer that ends exactly at the 180th meridian
notes_ = []
box_, err_ = tried(lambda: E.study_area_box(layer=poly_layer("to_180", 178, -18, 180, -16), notes=notes_))
check("180 degrees: a polygon layer that ends exactly AT the meridian is not across it, and nothing says that it is",
      err_ is None and box_ is not None and abs(box_[0] - 178.0) < 1e-9 and box_[2] == 180.0 and notes_ == [],
      (box_, notes_, err_))
notes_ = []
box_, err_ = tried(lambda: E.study_area_box(layer=poly_layer("from_180", -180, -18, -176, -16), notes=notes_))
check("180 degrees: ... nor is one that begins at it, as before", err_ is None and box_ is not None
      and abs(box_[0] + 180.0) < 1e-9 and abs(box_[2] + 176.0) < 1e-9 and notes_ == [], (box_, notes_, err_))
snap_ = getattr(E, "_snapped", lambda v_, l_: None)
check("a coordinate a hair past 180 or 90 is the edge itself; one that is farther past is left as it is",
      snap_(180.0000000000001, 180.0) == 180.0 and snap_(-180.0000004, 180.0) == -180.0
      and snap_(90.0000001, 90.0) == 90.0 and snap_(180.00001, 180.0) == 180.00001 and snap_(12.5, 180.0) == 12.5
      and snap_(-180.0, 180.0) == -180.0, snap_(180.0000000000001, 180.0))

# -- the column of cells centered on the meridian
# (27 December 2026: the tool takes those cells by itself. Until then it stopped at the meridian and named a
# rectangle to type.)
took_ = lambda w__: getattr(w__, "took_meridian", "none")
w_ = E.window_for_box(E.SET_ERA5, (179.95, -17.0, 179.95, -17.0))
check("180 degrees: a point at 179.95 E: the window runs on past the meridian to take in the point's own cell, "
      "which is centered on it, and the cell added beyond", w_.lon_centers() == [179.75, 180.0, 180.25]
      and took_(w_) == 179.875 and w_.area()[1] == 179.75 and w_.area()[3] == -179.75,
      (w_.lon_centers(), took_(w_), w_.area()))
w_ = E.window_for_box(E.SET_LAND, (179.2, -18.0, 179.96, -16.0))
check("180 degrees: ... for ERA5-Land's cells the last half cell begins at 179.95, and the rectangle asked for is "
      "of the form Copernicus took on 27 December 2026 (west 179.x, east -179.9)",
      abs((took_(w_) if took_(w_) != "none" else 0) - 179.95) < 1e-9 and abs(w_.lon_centers()[-1] - 180.1) < 1e-9
      and abs(w_.area()[1] - 179.1) < 1e-9 and abs(w_.area()[3] + 179.9) < 1e-9, (took_(w_), w_.lon_centers()[-3:], w_.area()))
w_ = E.window_for_box(E.SET_ERA5, (178.0, -18.0, 180.0, -16.0))
check("180 degrees: a rectangle that ends at exactly 180 holds the half cell too, and takes the cells in",
      took_(w_) == 179.875 and w_.lon_centers()[-2:] == [180.0, 180.25], (took_(w_), w_.lon_centers()[-3:]))
check("180 degrees: a rectangle that ends before the last half cell stops at the meridian as before (only its "
      "added cell is lost), and neither one west of the meridian, one across it, nor one far from it is touched",
      all(took_(E.window_for_box(E.SET_ERA5, b_)) is None for b_ in (
          (179.2, -18.0, 179.8, -16.0), (-179.95, -17.0, -179.95, -17.0), (179.0, -18.0, 181.0, -17.0), BOX))
      and E.window_for_box(E.SET_ERA5, (179.2, -18.0, 179.8, -16.0)).lon_centers()[-1] == 179.75
      and E.window_for_box(E.SET_ERA5, (179.2, -18.0, 179.875, -16.0)).lon_centers()[-1] == 179.75,
      [took_(E.window_for_box(E.SET_ERA5, b_)) for b_ in (
          (179.2, -18.0, 179.8, -16.0), (-179.95, -17.0, -179.95, -17.0), (179.0, -18.0, 181.0, -17.0), BOX)])
w_ = E.window_for_box(E.SET_ERA5, (-180.0, -18.0, 180.0, -16.0))
w2_ = E.window_for_box(E.SET_ERA5, (-179.5, -18.0, 179.95, -16.0))
check("180 degrees: a band round the whole globe holds every column once, the cells on the meridian among them, "
      "and is not said to run on past 180", w_.cols == 1440 and w2_.cols == 1440 and took_(w_) is None
      and took_(w2_) is None and w_.lon_centers()[0] == -180.0 and w_.lon_centers()[-1] == 179.75,
      (w_.cols, w2_.cols, took_(w_), took_(w2_)))
w_ = E.window_for_box(E.SET_ERA5, (-179.0, -18.0, 179.95, -16.0))
check("180 degrees: a band that is nearly the whole globe and reaches the last half cell holds no column twice",
      w_.cols == 1439 and len(set(int(round(c_ * 4)) % 1440 for c_ in w_.lon_centers())) == 1439
      and took_(w_) == 179.875, (w_.cols, took_(w_)))
del warned[:]
del said[:]
near_ = (179.2, -18.0, 179.95, -16.0)
out_, err_ = tried(lambda: E.build(os.path.join(work, "near180.nc"), near_, E.SET_ERA5, E.STEP_DAILY, "t2m",
                                   "2025-01-10", "2025-01-10", day_offset=0, service=Fake(), **kw))
took_said_ = [w for w in said if "last half cell before the 180th meridian" in w]
check("180 degrees: a run on a study area that reaches into the last half cell takes the cells on the meridian in "
      "and says so, in a message and not a warning", err_ is None and len(took_said_) == 1
      and "reaches to 179.95 degrees east" in took_said_[0] and "from 179.875 to 180 degrees" in took_said_[0]
      and "run on past 180, to 180.25 (179.75 W)" in took_said_[0]
      and not [w for w in warned if "last half cell" in w]
      and out_ is not None and out_["window"].lon_centers()[-2:] == [180.0, 180.25],
      (repr(err_), took_said_, [w for w in warned if "half cell" in w]))
del warned[:]
del said[:]
out_, err_ = tried(lambda: E.build(os.path.join(work, "past180.nc"), (179.2, -18.0, 180.5, -16.0), E.SET_ERA5,
                                   E.STEP_DAILY, "t2m", "2025-01-10", "2025-01-10", day_offset=0, service=Fake(), **kw))
check("180 degrees: ... and a rectangle given with an east edge past 180 holds the strip, with no such message",
      err_ is None and out_ is not None and 180.0 in out_["window"].lon_centers()
      and not [w for w in warned + said if "last half cell" in w], (repr(err_), warned))

# -- variables that come with different hours
first_ = day0("2025-03-01")


class LateAmounts(Fake):
    late = {"accum": first_ + 7}                                 # the amounts begin seven hours after the rest


del warned[:]
late_nc = os.path.join(work, "late.nc")
out_, err_ = tried(lambda: E.build(late_nc, BOX, E.SET_ERA5, E.STEP_DAILY, ["t2m", "tp"], "2025-03-01", "2025-03-02",
                                   day_offset=0, service=LateAmounts(), **kw))
check("hours: amounts that begin later than the other variables do not stop the run", err_ is None and out_ is not None,
      repr(err_)[:300])
if err_ is None:
    got_, _a, _v = read_out(late_nc)
    la_, lo_ = out_["window"].lat_centers(), out_["window"].lon_centers()
    check("hours: ... the day that draws on the hours without amounts has no precipitation, and its temperature is whole",
          bool((got_["tp"][0] == E.FILL).all()) and close(got_["t2m"][0], mean_of(167, first_, 24, la_, lo_) - 273.15),
          (float(got_["tp"][0].min()), float(got_["tp"][0].max())))
    check("hours: ... and the next day is whole",
          close(got_["tp"][1], 1000.0 * total_of(228, first_ + 24, 24, la_, lo_))
          and close(got_["t2m"][1], mean_of(167, first_ + 24, 24, la_, lo_) - 273.15))
    lack_ = [w for w in warned if "without 7 hours" in w]
    check("hours: ... the run says which variable came without which hours",
          len(lack_) == 1 and "between 2025-03-01 00:00 and 2025-03-01 06:00 UTC" in lack_[0]
          and "hold no value" in lack_[0] and out_.get("hours_lacking") == lack_, warned)
store_ = E.HourStore()
grid_ = np.arange(6, dtype="f4").reshape(1, 2, 3)
f_ = lambda q_, hh_, base_: E.Field(q_, "v%d" % q_, "", np.array(hh_, dtype="int64"), [1.0, 0.0], [0.0, 1.0, 2.0],
                                    np.concatenate([grid_ + base_ + h_ for h_ in hh_]))      # noqa: E731
_x, err_ = tried(lambda: store_.feed([f_(1, [10, 11, 12], 0.0), f_(2, [11, 12], 100.0)]))
_x, err2_ = tried(lambda: store_.feed([f_(1, [12, 13], 0.0), f_(2, [10, 12, 13], 100.0)]))
check("hours: the store lays each variable on all the hours of an answer, and an hour that comes again fills what "
      "its first copy lacked",
      err_ is None and err2_ is None and list(store_.t) == [10, 11, 12, 13]
      and bool(np.isnan(store_.a[1]).sum() == 0) and float(store_.a[2][0, 0, 0]) == 110.0
      and float(store_.a[2][1, 0, 0]) == 111.0 and float(store_.a[1][3, 1, 2]) == 18.0
      and store_.gap_words() == [],
      (repr(err_), repr(err2_), list(getattr(store_, "t", []))))
gappy_ = E.HourStore()
_x, err_ = tried(lambda: gappy_.feed([f_(1, [10, 11, 12], 0.0), f_(2, [12], 100.0)]))
check("hours: ... and an hour that never comes for a variable is told, with the variable's name",
      err_ is None and len(gappy_.gap_words()) == 1 and "the variable v2 without 2 hours" in gappy_.gap_words()[0],
      repr(err_) if err_ else getattr(gappy_, "gap_words", lambda: None)())
same_ = E.HourStore()
same_.feed([f_(1, [10, 11], 0.0), f_(2, [10, 11], 100.0)])
check("hours: variables that share their hours are stored as before, and nothing is said",
      list(same_.t) == [10, 11] and getattr(same_, "gaps", {}) == {} and float(same_.a[2][1, 1, 2]) == 116.0)

# -- the licence follows the catalogue
class OtherLicence(Fake):
    licence_ids = ("licence-to-use-copernicus-products",)

    def __init__(self, **more):
        Fake.__init__(self, licences=("cc-by", "terms-of-use-cds", "licence-to-use-copernicus-products"), **more)


del warned[:]
out_, err_ = tried(lambda: E.build(os.path.join(work, "licence.nc"), BOX, E.SET_ERA5, E.STEP_DAILY, "t2m", "2025-01-10",
                                   "2025-01-10", day_offset=0, service=OtherLicence(), **kw))
if err_ is None:
    _g, attrs_, _v = read_out(os.path.join(work, "licence.nc"))
    md_ = E.metadata_parts(out_)
    page_ = "https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels"
    check("licence: when the catalogue names another licence, the file, the citation and the metadata name the "
          "dataset's page and not CC-BY 4.0, and the run says so",
          "CC-BY" not in attrs_["license"] and page_ in attrs_["license"] and "Licence: CC-BY" not in out_["citation"]
          and page_ in out_["citation"] and "CC-BY 4.0: they may be used" not in md_["accessConstraints"]
          and page_ in md_["accessConstraints"]
          and any("names the licence licence-to-use-copernicus-products" in w and "read it there" in w for w in warned),
          (attrs_["license"], warned))
else:
    check("licence: a run where the catalogue names another licence", False, repr(err_)[:300])
del warned[:]
out_ = E.build(os.path.join(work, "licence2.nc"), BOX, E.SET_ERA5, E.STEP_DAILY, "t2m", "2025-01-10", "2025-01-10",
               day_offset=0, service=Fake(), **kw)
_g, attrs_, _v = read_out(os.path.join(work, "licence2.nc"))
check("licence: while the catalogue names cc-by the words are the ones of before, and nothing is said",
      attrs_["license"] == "CC-BY 4.0 (https://creativecommons.org/licenses/by/4.0/)"
      and "Licence: CC-BY 4.0. " in out_["citation"] and not [w for w in warned if "licence" in w]
      and "under the licence CC-BY 4.0: they may be used" in E.metadata_parts(out_)["accessConstraints"], warned)

# -- what time_bnds holds
_g, _a, va_ = read_out(os.path.join(work, "licence2.nc"))
check("time_bnds: a daily file on UTC says that its pairs are midnights of UTC",
      va_["time_bnds"].get("comment") == "Each pair is midnight of the day's date and midnight of the next date, in UTC.",
      va_["time_bnds"].get("comment"))
out_ = E.build(os.path.join(work, "bounds_local.nc"), BOX, E.SET_ERA5, E.STEP_DAILY, "t2m", "2025-01-10", "2025-01-10",
               service=Fake(), **kw)
_g, _a, va_ = read_out(os.path.join(work, "bounds_local.nc"))
check("time_bnds: a daily file on a local clock says that its pairs are dates of that clock, and how UTC differs",
      "ON THE CLOCK OF THE DAYS (UTC-6)" in str(va_["time_bnds"].get("comment"))
      and "begins and ends 6 hours later than its pair says" in str(va_["time_bnds"].get("comment")),
      va_["time_bnds"].get("comment"))
out_ = E.build(os.path.join(work, "bounds_hours.nc"), BOX, E.SET_ERA5, E.STEP_HOURLY, ["t2m", "tp"], "2025-01-10",
               "2025-01-10", service=Fake(), **kw)
_g, _a, va_ = read_out(os.path.join(work, "bounds_hours.nc"))
check("time_bnds: an hourly file says that an amount is that of the hour BEFORE the pair",
      "the hour that ENDS at the first of the two" in str(va_["time_bnds"].get("comment"))
      and "the hour BEFORE the pair" in str(va_["time_bnds"].get("comment")), va_["time_bnds"].get("comment"))
bn_ = getattr(E, "bounds_note", lambda *a_: "")
check("time_bnds: a clock ahead of UTC begins earlier; one hour is one hour; a month is of UTC",
      "10 hours earlier" in bn_(E.STEP_DAILY, 10) and "one hour later" in bn_(E.STEP_DAILY, -1)
      and bn_(E.STEP_MONTHLY, 0).startswith("Each pair is the first day of the month"), bn_(E.STEP_DAILY, 10))

# -- small numbers in the metadata's ranges
rn_ = getattr(E, "range_number", lambda v_: "{:,.2f}".format(v_))
check("metadata: a small number keeps three digits that say something; a number of 1 or more is written as before",
      [rn_(v_) for v_ in (0.000123456, 0.0, 0.5, 0.04567, -0.00081234, 1.0, 12.3456, 101325.0, -3.14159)]
      == ["0.000123", "0", "0.5", "0.0457", "-0.000812", "1.00", "12.35", "101,325.00", "-3.14"],
      [rn_(v_) for v_ in (0.000123456, 0.0, 0.5, 0.04567, -0.00081234, 1.0, 12.3456, 101325.0, -3.14159)])
out_ = E.build(os.path.join(work, "small.nc"), BOX, E.SET_ERA5, E.STEP_DAILY, ["tp"], "2025-01-10", "2025-01-10",
               day_offset=0, units=E.UNITS_SOURCE, service=Fake(), **kw)
md_ = E.metadata_parts(out_)["description"]
check("metadata: the range of precipitation in meters is not '0.00 to 0.00'",
      "values run from 0.00 to 0.00" not in md_ and "In this file its values run from 0.0" in md_,
      md_[md_.find("In this file its values run"):][:80])

# -- the key is not sent on after a redirect
with StandIn() as web, StandIn() as elsewhere:
    svc = E.Service(KEY, base=web.url + "api", timeout=10)
    svc.retry_pause = 0
    web.answer("/api/profiles/v1/account/licences", status=302, headers={"Location": elsewhere.url + "api/taken"})
    web.answer("/api/catalogue/v1/collections/ds", status=302, headers={"Location": elsewhere.url + "api/moved"})
    elsewhere.answer("/api/taken", json={"licences": [{"id": "cc-by"}]})
    elsewhere.answer("/api/moved", json={"title": "A dataset that moved", "links": []})
    got_, err_ = tried(svc.licences)
    check("the key: an answer that points to another address is not followed, so the key reaches no other computer",
          isinstance(err_, E.Era5Error) and "pointing to another address" in str(err_) and KEY not in str(err_)
          and not [r for r in elsewhere.requests if r.headers.get("private-token")] and len(elsewhere.requests) == 0,
          (repr(err_ or got_)[:200], [(r.target, r.headers.get("private-token")) for r in elsewhere.requests]))
    check("the key: ... a question that carries no key is followed as before",
          svc.collection("ds").get("title") == "A dataset that moved" and len(elsewhere.requests) == 1
          and "private-token" not in elsewhere.requests[0].headers)

# -- the waves' own file, when a program has it open
both_nc = os.path.join(work, "gulf.nc")
E.build(both_nc, COAST, E.SET_ERA5, E.STEP_DAILY, ["t2m", "waves"], "2025-01-15", "2025-01-15", day_offset=0,
        service=Fake(), **kw)
main_before_ = open(both_nc, "rb").read()
waves_before_ = open(E.waves_path(both_nc), "rb").read()
held_ = open(E.waves_path(both_nc), "rb")
fake = Fake()
out_, err_ = tried(lambda: E.build(both_nc, COAST, E.SET_ERA5, E.STEP_DAILY, ["t2m", "waves"], "2025-01-16", "2025-01-16",
                                   day_offset=0, service=fake, overwrite=True, **kw))
held_.close()
check("waves: their own file open in a program stops the run BEFORE anything is asked of Copernicus, by its name, and "
      "both earlier files are as they were",
      isinstance(err_, E.Era5Error) and E.waves_path(both_nc) in str(err_) and "is open in another program" in str(err_)
      and not fake.sent and open(both_nc, "rb").read() == main_before_
      and open(E.waves_path(both_nc), "rb").read() == waves_before_, (repr(err_)[:300], len(fake.sent)))
try:
    arcpy.management.ClearWorkspaceCache()
except Exception:                                                # noqa: BLE001
    pass

check("nothing in this suite reached, or tried to reach, another computer", guard.attempts == [], guard.attempts)
guard.stop()
shutil.rmtree(work, ignore_errors=True)
print("era5_climate_test: %d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
