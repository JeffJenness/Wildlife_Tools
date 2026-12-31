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

"""Gridded Wind Data (gridded_wind.py). Nothing here touches NASA POWER's
store, gridMET's server or NOAA: the wind is made up, with values that follow
from the moment and the cell, and a stand-in on this computer sends it in the
form each provider's files and objects have (wind_stand_in.py). The suite runs wholly inside
the guard that refuses any connection to another computer.

Run with Pro's Python:
  "C:\\Program Files\\ArcGIS\\Pro\\bin\\Python\\envs\\arcgispro-py3\\python.exe" gridded_wind_test.py
"""
import datetime
import os
import shutil
import sys
import tempfile
import time
import urllib.parse

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "WildlifeTools", "Toolboxes"))
sys.path.insert(0, HERE)
from stand_in_service import StandIn, no_internet, pointed  # noqa: E402

guard = no_internet()
import gridded_wind as W  # noqa: E402
from wind_stand_in import Fake, expect, read_out  # noqa: E402
import wind_stand_in as S  # noqa: E402

passed = failed = 0
D = datetime.date
TODAY = D(2026, 12, 29)
EPOCH = D(1900, 1, 1)


def check(name, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
    else:
        failed += 1
        print("FAIL  %s  %s" % (name, detail))


def raises(name, fn, has=None, kind=None):
    try:
        fn()
        check(name, False, "nothing was raised")
        return None
    except (kind or W.WindError) as e:
        check(name, has is None or has in str(e), str(e)[:300])
        return e


work = tempfile.mkdtemp(prefix="wind_test_")
GUAM = (143.3, 12.3, 145.7, 14.7)
KANSAS = (-96.4, 38.6, -95.6, 39.4)
US = (-124.8, 24.5, -66.9, 49.4)                    # the conterminous United States


def quick():
    return W.Service(pause=0.02, retry_wait=0.15, timeout=5)


class Run(object):
    """One run of the engine against the stand-in."""

    def __init__(self, web, fake, name, box, source, step, a, b, service=None, **more):
        self.said, self.warned, self.steps = [], [], []
        self.path = os.path.join(work, name) if name else None
        self.service = service or quick()
        self.before = len(web.requests)
        self.out = self.error = None
        try:
            self.out = W.build(self.path, box, source=source, time_step=step, date_from=a, date_to=b,
                               service=self.service, say=self.said.append, warn=self.warned.append,
                               step=lambda pc, text: self.steps.append((pc, text)), today=TODAY, **more)
        except (W.WindError, W.Cancelled) as e:
            self.error = e
        self.asked = web.requests[self.before:]

    def worst(self, fake):
        """The largest difference between the file and what it must hold; inf where a value is missing or
        there where none should be."""
        got = read_out(self.out["path"])
        src = W.source_from(self.out["source"])
        codes = sorted(got["vars"])
        most = 0.0
        for i in range(len(got["time"])):
            a = EPOCH + datetime.timedelta(days=float(got["time_bnds"][i, 0]))
            b = EPOCH + datetime.timedelta(days=float(got["time_bnds"][i, 1]))
            want = expect(fake, src.key, self.out["time_step"], a, b, got["lat"], got["lon"],
                          "steady10" in codes)
            if sorted(want) != codes:
                return float("inf")
            for code in codes:
                x, y = got["vars"][code][i], want[code]
                if (np.isnan(x) != np.isnan(y)).any():
                    return float("inf")
                if np.isfinite(x).any():
                    d = np.abs(x - y)
                    if code == "wd10":
                        d = np.minimum(d, 360.0 - d)
                    most = max(most, float(np.nanmax(d)))
        return most


def leftovers():
    return [f for f in os.listdir(work) if f.endswith(".part")]


# ---------------------------------------------------------------------------
#  the cells, the time steps and the requests, without any server
# ---------------------------------------------------------------------------
w = W.window_for_box(W.POWER, KANSAS)
check("cells: NASA POWER's cells are 0.625 by 0.5 degree, with one more all round",
      (w.cols, w.rows) == (4, 5) and abs(w.west + 97.1875) < 1e-9 and abs(w.north - 40.25) < 1e-9
      and abs(w.lon_centers()[0] + 96.875) < 1e-9 and abs(w.lat_centers()[0] - 40.0) < 1e-9
      and abs(w.south - 37.75) < 1e-9, str((w.cols, w.rows, w.west, w.north)))
w = W.window_for_box(W.GRIDMET, KANSAS)
check("cells: gridMET's cells are 1/24 degree, their centers 0.6 of a cell from whole steps",
      abs(w.lat_centers()[0] * 24 - round(w.lat_centers()[0] * 24 - 0.6) - 0.6) < 1e-6 and w.cols == 22 and w.rows == 22,
      str((w.cols, w.rows, w.lat_centers()[0])))
w = W.window_for_box(W.METOP_C, GUAM)
check("cells: Metop-C's cells are a third of a degree, centered a sixth off whole degrees",
      abs(w.lon_centers()[0] - 142.8333333) < 1e-6 and abs(w.lat_centers()[-1] - 11.8333333) < 1e-6 and w.runs() == [(0, w.cols)])
w = W.window_for_box(W.BLENDED, (-2.0, 40.0, 2.0, 44.0))
check("cells: a source whose longitudes run from 0 to 360 is asked in two parts across Greenwich",
      w.runs() == [(0, 9), (9, 10)] and abs(W.BLENDED.grid.own_lon(w.k_west) - 357.75) < 1e-9
      and abs(W.BLENDED.grid.own_lon(w.k_west + 9)) < 1e-9, str(w.runs()))
w = W.window_for_box(W.BLENDED, (170.0, -5.0, 190.0, 5.0))
check("cells: and in one part across the 180th meridian, its longitudes running on past 180",
      w.runs() == [(0, w.cols)] and w.lon_centers()[-1] > 190.0 and w.lon_centers()[0] < 170.0)
w = W.window_for_box(W.METOP_C, (170.0, -5.0, 190.0, 5.0))
check("cells: a source whose longitudes run from -180 to 180 is asked in two parts across the 180th meridian",
      len(w.runs()) == 2 and W.METOP_C.grid.own_lon(w.k_west + w.runs()[1][0]) < -179.0 and w.lon_centers()[-1] > 190.0)
w = W.window_for_box(W.POWER, (-180.0, -90.0, 180.0, 90.0))
check("cells: the whole globe is every column once and every row to both poles",
      (w.cols, w.rows) == (576, 361) and w.north == 90.0 and w.south == -90.0 and w.runs() == [(0, 576)])
w = W.window_for_box(W.POWER, (179.8, 0.0, 180.0, 1.0))
check("cells: a rectangle that reaches the 180th meridian takes in the cells centered on it",
      w.lon_centers()[-1] >= 180.0 and w.took_meridian)
raises("cells: a study area outside gridMET's cells stops the run with where they are",
       lambda: W.window_for_box(W.GRIDMET, GUAM), "conterminous United States")
raises("cells: so does one outside the latitudes of QuikSCAT",
       lambda: W.window_for_box(W.QUIKSCAT, (10.0, 78.0, 12.0, 80.0)), "75 degrees")
w = W.window_for_box(W.GRIDMET, (-125.5, 48.0, -124.0, 50.0))
check("cells: a study area over the edge of gridMET is cut at the edge, and the run says so",
      w.k_west == -2995 and w.j_north == 1185 and "ends where the source ends" in (W.cut_words(w, W.GRIDMET) or ""))
raises("cells: a rectangle with its west edge east of its east edge is refused",
       lambda: W.window_for_box(W.POWER, (10.0, 0.0, 5.0, 1.0)), "west edge")

steps = W.plan_steps(W.STEP_3DAY, D(2025, 1, 1), D(2025, 1, 11))
check("steps: 3-day steps follow one another from the first date; days left over are in none",
      [s.label for s in steps] == ["2025-01-01", "2025-01-04", "2025-01-07"] and steps[0].middle == D(2025, 1, 2)
      and steps[-1].end == D(2025, 1, 10))
raises("steps: fewer than three days make no 3-day step",
       lambda: W.plan_steps(W.STEP_3DAY, D(2025, 1, 1), D(2025, 1, 2)), "three days")
steps = W.plan_steps(W.STEP_MONTHLY, D(2024, 11, 17), D(2025, 2, 3))
check("steps: any day of the first and of the last month names the months",
      [s.label for s in steps] == ["2024-11", "2024-12", "2025-01", "2025-02"] and steps[-1].end == D(2025, 3, 1))
raises("steps: a last date before the first is refused", lambda: W.plan_steps(W.STEP_DAILY, D(2025, 1, 2), D(2025, 1, 1)))
raises("steps: text that is not a date is refused", lambda: W.plan_steps(W.STEP_DAILY, "next week", D(2025, 1, 1)),
       "not a date")

days_2025 = W.plan_steps(W.STEP_DAILY, D(2025, 1, 1), D(2025, 12, 31))
kansas = W.window_for_box(W.POWER, (-100.2, 38.9, -100.1, 39.1))     # western Kansas: 3 by 3 cells in one block
chunks = W.plan_requests(W.POWER, W.window_for_box(W.POWER, KANSAS), days_2025, W.STEP_DAILY)
check("NASA POWER: the box of eastern Kansas that the runs below use lies across two blocks of cells: six objects",
      sorted(a.url.split(".zarr/")[1] for a in chunks[0].asks)
      == sorted(n + "/2.17." + x for n in ("U10M", "V10M", "WS10M") for x in "89"))
chunks = W.plan_requests(W.POWER, kansas, days_2025, W.STEP_DAILY)
urls = [a.url for a in chunks[0].asks]
check("NASA POWER: a small study area is one block of cells of its store: three objects, one for each variable, of "
      "the set for local solar time",
      len(chunks) == 1 and [u.split(".zarr/")[1] for u in urls] == ["U10M/2.17.8", "V10M/2.17.8", "WS10M/2.17.8"]
      and all(u.startswith(W.POWER_S3 + "/merra2/temporal/power_merra2_daily_temporal_lst.zarr/") for u in urls),
      str(urls))
chunks = W.plan_requests(W.POWER, W.window_for_box(W.POWER, US), days_2025, W.STEP_DAILY)
names = sorted(set(a.url.split(".zarr/")[1] for c in chunks for a in c.asks))
check("NASA POWER: the conterminous United States for a year is 96 objects (32 blocks of 15 by 15 cells, three "
      "variables): the ones that were fetched from the real store on 29 December 2026",
      len(names) == 96 and "U10M/2.15.5" in names and "WS10M/2.18.12" in names and len(chunks) == 1, str(len(names)))
all_days = W.plan_steps(W.STEP_DAILY, D(1981, 1, 1), D(2025, 12, 31))
chunks = W.plan_requests(W.POWER, kansas, all_days, W.STEP_DAILY)
check("NASA POWER: the dates matter little: 45 years of days of a small study area are nine objects, and the days "
      "of a chunk of the run lie in one part of the store's time axis (16 years)",
      len(set(a.url for c in chunks for a in c.asks)) == 9
      and [c.steps[0].label for c in chunks] == ["1981-01-01", "1996-12-31", "2012-12-31"]
      and sum(len(c.steps) for c in chunks) == len(all_days), str([c.steps[0].label for c in chunks]))
with pointed(W, ZARR_VALUES=900):
    chunks = W.plan_requests(W.POWER, kansas, days_2025, W.STEP_DAILY)
    check("NASA POWER: a run that does not fit in memory at once is written in parts, which share their objects",
          [len(c.steps) for c in chunks] == [100, 100, 100, 65] and all(c.asks is chunks[0].asks for c in chunks)
          and chunks[1].places[0] == chunks[0].places[0] + 100, str([len(c.steps) for c in chunks]))
chunks = W.plan_requests(W.POWER, W.window_for_box(W.POWER, (175.0, -3.0, 185.0, 3.0)), days_2025[:2], W.STEP_DAILY)
xs = sorted(set(a.at[2] for a in chunks[0].asks))
check("NASA POWER across the 180th meridian: the blocks at both ends of the store's longitudes",
      xs == [0, 37, 38], str(xs))
chunks = W.plan_requests(W.POWER, W.window_for_box(W.POWER, (-10.0, 88.0, 10.0, 90.0)), days_2025[:2], W.STEP_DAILY)
check("NASA POWER at a pole: the last block of the store's latitudes, which is one row",
      max(a.at[1] for a in chunks[0].asks) == 24, str(sorted(set(a.at[1] for a in chunks[0].asks))))
# AN OBJECT READ IN PART (Jeff, 29 December 2026). An object of days is 5,844 days of 15 by 15 cells in 4-byte
# floats, packed in blocks of 131,072 bytes: 41 blocks of about 146 days. The year 2025 is the days 4,384 to
# 4,748 of the third object of the time axis (which begins on 31 December 2012): the bytes 3,945,600 to
# 4,274,099, in the blocks 30 to 32. A look counts two requests for such an object, and its bytes as the first
# 2,048 and three 41sts of the 1,500,000 it knows an object by.
check("NASA POWER: a look counts without asking anyone: five requests to see what the store holds, and two for "
      "each of three objects that are read in part, with the bytes of the parts",
      W.power_count(kansas, days_2025, W.STEP_DAILY, TODAY)
      == (5, 6, 3 * (2048 + int(round(1500000 * 3 / 41.0))) + 70000, False, (3, 0)),
      str(W.power_count(kansas, days_2025, W.STEP_DAILY, TODAY)))
recent = W.plan_steps(W.STEP_DAILY, D(2026, 11, 1), D(2026, 12, 29))
# 1 November to 29 December 2026: the days 5,053 to 5,111 of the MERRA-2 object (blocks 34 and 35 of 41), and the
# days 1,024 to 1,082 of the second GEOS-IT object, which holds 1,473 days in 11 blocks (block 7)
check("NASA POWER: for dates among the newest days the count is 'at the most': which of them MERRA-2 holds is "
      "known only when the store is asked",
      W.power_count(kansas, recent, W.STEP_DAILY, TODAY)
      == (9, 12, 3 * (2048 + int(round(1500000 * 2 / 41.0))) + 3 * (2048 + int(round(310000 / 11.0))) + 133000,
          True, (6, 0)),
      str(W.power_count(kansas, recent, W.STEP_DAILY, TODAY)))
half = W.plan_steps(W.STEP_DAILY, D(2013, 1, 1), D(2020, 12, 31))          # 2,922 days: half of an object's 5,844
over = W.plan_steps(W.STEP_DAILY, D(2013, 1, 1), D(2021, 1, 1))            # one day more
check("NASA POWER: an object is read in part where the dates are no more than half of the days it holds, and "
      "whole where they are more: 2,922 days of 5,844 in part, 2,923 whole",
      len(half) == 2922 and W.POWER_PART == 0.5
      and W.power_count(kansas, half, W.STEP_DAILY, TODAY)[1:] == (6, 3 * (2048 + int(round(1500000 * 21 / 41.0))) + 70000, False, (3, 0))
      and W.power_count(kansas, over, W.STEP_DAILY, TODAY)[1:] == (3, 4500000 + 70000, False, (0, 3)),
      str((W.power_count(kansas, half, W.STEP_DAILY, TODAY), W.power_count(kansas, over, W.STEP_DAILY, TODAY))))
months = W.plan_steps(W.STEP_MONTHLY, D(1981, 1, 1), D(2025, 12, 31))
chunks = W.plan_requests(W.POWER, kansas, months, W.STEP_MONTHLY)
check("NASA POWER by the month: every month of a small study area is three objects of the monthly set for local "
      "solar time",
      len(chunks) == 1 and [a.url.split("/merra2/temporal/")[1] for a in chunks[0].asks]
      == ["power_merra2_monthly_temporal_lst.zarr/%s/0.8.4" % n for n in ("U10M", "V10M", "WS10M")]
      and W.power_count(kansas, months, W.STEP_MONTHLY, TODAY) == (4, 3, 1800000 + 386000, False, (0, 3)),
      str([a.url for a in chunks[0].asks]))
# by the month an object holds 588 months of 30 by 30 cells in 17 blocks of about 36 months: the year 2025 is the
# months 528 to 539, the bytes 1,900,800 to 1,943,999, all in the block 14
check("NASA POWER by the month: a year of months is read in part too",
      W.power_count(kansas, W.plan_steps(W.STEP_MONTHLY, D(2025, 1, 1), D(2025, 12, 31)), W.STEP_MONTHLY, TODAY)
      == (4, 6, 3 * (2048 + int(round(600000 / 17.0))) + 386000, False, (3, 0)),
      str(W.power_count(kansas, W.plan_steps(W.STEP_MONTHLY, D(2025, 1, 1), D(2025, 12, 31)), W.STEP_MONTHLY, TODAY)))

# ---- the plan of a part: made of an object's own first bytes, and refused for anything it does not know ----
import struct  # noqa: E402

import numcodecs  # noqa: E402

rng_ = np.random.RandomState(20261229)
whole_ = np.round(rng_.normal(0.0, 300.0, (200, 15, 15))).astype("<f4")
# packed by one thread, so that the blocks lie in their order, as those of the real store's objects do
body_ = S.one_thread(numcodecs.Blosc(cname="zstd", clevel=3, shuffle=1, blocksize=8192), whole_)
arr_ = {"name": "U10M", "packed": "<f4", "chunks": [200, 15, 15], "bytes": whole_.nbytes, "count": whole_.size}
flat_ = whole_.tobytes()
blocks_ = -(-whole_.nbytes // 8192)                      # 22 blocks, the last of them short
wrong_, tried_ = [], 0
# (day 9, the bytes 8,100 to 8,999, lies across the blocks 0 and 1; the days 10 to 198 need every block but the
# first, 21 of the 22)
for a_, b_ in ((0, 0), (0, 8), (9, 9), (9, 10), (17, 40), (100, 100), (150, 199), (191, 199), (199, 199), (10, 198)):
    plan_ = W.part_plan(body_[:W.POWER_HEAD], len(body_), arr_, (a_, b_))
    tried_ += 1
    if plan_ is None:
        wrong_.append((a_, b_, "no plan"))
        continue
    got_ = bytes(numcodecs.Blosc().decode(plan_["lead"] + body_[plan_["first"]:plan_["last"] + 1]))
    lo_ = a_ * 900 - plan_["from"]
    if (len(got_) != plan_["bytes"] or got_ != flat_[plan_["from"]:plan_["from"] + plan_["bytes"]] or lo_ < 0
            or got_[lo_:lo_ + (b_ - a_ + 1) * 900] != flat_[a_ * 900:(b_ + 1) * 900]
            or len(plan_["lead"]) + plan_["last"] - plan_["first"] + 1 != plan_["length"]):
        wrong_.append((a_, b_, "other bytes"))
check("a part of an object: the blocks that hold the days asked for, under a header made for them, unpack to the "
      "very bytes of the whole object (the first block, the last and shorter one, one day, many)",
      blocks_ == 22 and tried_ == 10 and not wrong_, str(wrong_))
p_ = W.part_plan(body_[:W.POWER_HEAD], len(body_), arr_, (10, 10))
q_ = W.part_plan(body_[:W.POWER_HEAD], len(body_), arr_, (9, 9))
check("a part of an object: day 10 (the bytes 9,000 to 9,899) is the block 1 alone, asked for by the bytes the "
      "object's table gives; day 9, which lies across two blocks, is the blocks 0 and 1; and the days 1 to 198, "
      "which need every block, have no plan",
      p_ is not None and p_["bytes"] == 8192 and p_["from"] == 8192
      and (p_["first"], p_["last"] + 1) == struct.unpack("<2I", body_[16 + 4 * 1:16 + 4 * 3])
      and q_ is not None and (q_["bytes"], q_["from"]) == (2 * 8192, 0)
      and (q_["first"], q_["last"] + 1) == (struct.unpack("<I", body_[16:20])[0], struct.unpack("<I", body_[24:28])[0])
      and W.part_plan(body_[:W.POWER_HEAD], len(body_), arr_, (1, 198)) is None,
      str(p_ and (p_["first"], p_["last"], p_["from"])))


def twisted(at, fmt, value):
    return body_[:at] + struct.pack(fmt, value) + body_[at + struct.calcsize(fmt):]


head_ = body_[:W.POWER_HEAD]
check("a part of an object is planned only for an object that is packed as the tool knows: not where every block is "
      "needed, where the length or the bytes it unpacks to are other than the store's, where it has no blocks, "
      "where its numbers are of another size, where its table is out of order or does not begin after itself, "
      "or where the table is longer than the bytes that were read",
      W.part_plan(head_, len(body_), arr_, (0, 199)) is None
      and W.part_plan(head_, len(body_) + 1, arr_, (9, 9)) is None
      and W.part_plan(head_, None, arr_, (9, 9)) is None
      and W.part_plan(head_, len(body_), dict(arr_, bytes=whole_.nbytes + 900), (9, 9)) is None
      and W.part_plan(twisted(2, "<B", body_[2] | 0x02), len(body_), arr_, (9, 9)) is None
      and W.part_plan(twisted(3, "<B", 8), len(body_), arr_, (9, 9)) is None
      and W.part_plan(twisted(8, "<I", whole_.nbytes), len(body_), arr_, (9, 9)) is None
      and W.part_plan(twisted(8, "<I", 8190), len(body_), arr_, (9, 9)) is None
      and W.part_plan(twisted(16, "<I", 16 + 4 * blocks_ + 4), len(body_), arr_, (9, 9)) is None
      and W.part_plan(twisted(24, "<I", len(body_) + 5), len(body_), arr_, (9, 9)) is None
      and W.part_plan(body_[:60], len(body_), arr_, (9, 9)) is None
      and W.part_plan(body_[:12], len(body_), arr_, (9, 9)) is None
      and W.part_plan(head_, len(body_), arr_, (9, 200)) is None)
other_ = S.swapped(body_)
check("an object whose blocks do not lie in their order (as Blosc writes them when it packs with several threads) "
      "is a good object, which unpacks to the same values, and has no plan of a part: it is read whole",
      len(other_) == len(body_) and other_ != body_ and bytes(numcodecs.Blosc().decode(other_)) == flat_
      and W.part_plan(other_[:W.POWER_HEAD], len(other_), arr_, (9, 9)) is None
      and W.part_plan(other_[:W.POWER_HEAD], len(other_), arr_, (100, 100)) is None)
check("NASA POWER: what the window says of its pace is the number the engine fetches together",
      W.POWER.pace == W.TOGETHER_WORDS[W.POWER_TOGETHER] + " at a time" and W.catalog()["together"] == W.POWER_TOGETHER
      and all(s.pace.startswith("one request at a time") for s in W.SOURCES if s is not W.POWER)
      and all(s.fewer for s in W.SOURCES))

# what a store says of itself is not trusted: only the forms the tool knows are let through
good = {"chunks": [5844, 15, 15], "compressor": {"id": "blosc", "cname": "zstd"}, "dtype": "<f4", "fill_value": "NaN",
        "filters": [{"astype": "<f4", "dtype": "<f4", "id": "fixedscaleoffset", "offset": 1000, "scale": 100}],
        "order": "C", "shape": [17898, 361, 576], "zarr_format": 2}
attrs = {"_ARRAY_DIMENSIONS": ["time", "lat", "lon"], "units": "m/s"}


def described(**change):
    a = dict(good)
    a.update(change)
    return W._array({"U10M/.zarray": a, "U10M/.zattrs": attrs}, "U10M", ("time", "lat", "lon"))


a = described()
check("store: an array as NASA POWER's were on 29 December 2026 is read: its scale, its offset, and the two decimals "
      "the scale stands for",
      (a["scale"], a["offset"], a["decimals"], a["bytes"], a["sep"]) == (100.0, 1000.0, 2, 5844 * 15 * 15 * 4, "."), str(a))
for name, change in (("a way of packing that is not Blosc", {"compressor": {"id": "zlib", "level": 1}}),
                     ("a filter that runs code the values carry", {"filters": [{"id": "pickle", "protocol": 4}]}),
                     ("two filters", {"filters": good["filters"] * 2}),
                     ("whole numbers in place of floats", {"dtype": "<i4"}),
                     ("a scale of zero", {"filters": [dict(good["filters"][0], scale=0)]}),
                     ("columns first", {"order": "F"}),
                     ("another version of Zarr", {"zarr_format": 3}),
                     ("a shape that is not three whole numbers", {"shape": [17898, 361.5, 576]}),
                     ("objects of 4 GB", {"chunks": [5844, 361, 576]}),
                     ("no description of how it is packed", {"compressor": None})):
    raises("store: %s stops the run before anything is unpacked" % name, lambda c=change: described(**c),
           "not arranged as this tool knows it")
raises("store: an object that is a page of text is not unpacked",
       lambda: W._unpacked(b"<html><body>Down for maintenance</body></html>", a, "NASA POWER's store"), "Down for maintenance")
raises("store: nor one whose own header names other lengths than the array needs",
       lambda: W._unpacked(b"\x02\x01\x91\x04" + (99).to_bytes(4, "little") + (0).to_bytes(4, "little")
                           + (32).to_bytes(4, "little") + b"\0" * 16, a, "NASA POWER's store"), "not a whole object")
check("store: the list of the newest days is read for the two sets by the day in local solar time",
      W.power_ends(b'{"merra2": {"temporal": {"daily": {"utc": "2026-12-01", "lst": "2026-11-30"}}}, '
                   b'"geosit": {"temporal": {"daily": {"lst": "2026-12-26"}}}}')
      == {"merra2": D(2026, 11, 30), "geosit": D(2026, 12, 26)})
raises("store: and a list in another form stops the run", lambda: W.power_ends(b'{"merra2": {}}'), "last_available.json")

win = W.window_for_box(W.METOP_C, GUAM)
chunks = W.plan_requests(W.METOP_C, win, W.plan_steps(W.STEP_DAILY, D(2025, 1, 1), D(2025, 1, 10)), W.STEP_DAILY)
url = chunks[0].asks[0].url
query = urllib.parse.unquote(url.split("?", 1)[1])
check("NOAA: one request holds the three variables, each with the same four ranges",
      len(chunks) == 1 and len(chunks[0].asks) == 1 and query.count("[(2025-01-01T12:00:00Z):1:(2025-01-10T12:00:00Z)]") == 3
      and query.startswith("wind_u[") and ",wind_v[" in query and ",wind_speed[" in query and "[(10.0):1:(10.0)]" in query, query[:200])
lat_part = query.split("]")[2]
check("NOAA: Metop-C's latitudes are asked north to south, as its own axis runs",
      lat_part.startswith("[(15.166667):1:(11.833333)"), lat_part)
check("NOAA: the brackets of an address are written as codes", "[" not in url and "%5B" in url and " " not in url)
chunks = W.plan_requests(W.QUIKSCAT, W.window_for_box(W.QUIKSCAT, GUAM),
                         W.plan_steps(W.STEP_3DAY, D(2005, 1, 1), D(2005, 1, 9)), W.STEP_3DAY)
q0 = urllib.parse.unquote(chunks[0].asks[0].url)
check("NOAA: QuikSCAT is two requests (the wind, its mean speed); a 3-day step is asked for by its middle day",
      [a.words.split(", ")[1] for a in chunks[0].asks] == ["the wind", "the mean speed"]
      and "erdQSwind3day.nc?x_wind[(2005-01-02T12:00:00Z):1:(2005-01-08T12:00:00Z)]" in q0
      and "erdQSdivmod3day.nc?mod[" in urllib.parse.unquote(chunks[0].asks[1].url), q0[:200])
with pointed(W, MAX_VALUES=2000):
    win = W.window_for_box(W.BLENDED, GUAM)
    chunks = W.plan_requests(W.BLENDED, win, W.plan_steps(W.STEP_DAILY, D(2025, 1, 1), D(2025, 1, 31)), W.STEP_DAILY)
    per = 2000 // (win.rows * win.cols)
    check("requests: a long span of a large area is asked for in parts no larger than the limit",
          len(chunks) == -(-31 // per) and all(len(c.steps) <= per for c in chunks) and sum(len(c.steps) for c in chunks) == 31,
          str((len(chunks), per)))
chunks = W.plan_requests(W.GRIDMET, W.window_for_box(W.GRIDMET, KANSAS),
                         W.plan_steps(W.STEP_DAILY, D(1979, 1, 1), D(2025, 12, 31)), W.STEP_DAILY)
check("gridMET: two requests for a span of days, for netCDF-3 (its netCDF-4 answer fails)",
      all(len(c.asks) == 2 for c in chunks) and "accept=netcdf&" not in chunks[0].asks[0].url
      and chunks[0].asks[0].url.endswith("accept=netcdf") and "var=daily_mean_wind_speed" in chunks[0].asks[0].url
      and "agg_met_th_1979_CurrentYear_CONUS.nc?var=daily_mean_wind_direction" in chunks[0].asks[1].url)

check("sources: six, each with what the window says of it",
      len(W.SOURCES) == 6 and all(s.coverage and s.cells and s.period and s.kind and s.direction and s.steadiness
                                  and s.days and s.asked and s.citation and s.terms for s in W.SOURCES))
check("sources: every link is an https address, and each source has a page of its provider but QuikSCAT: the two "
      "addresses NOAA's dataset names for it did not answer on 29 December 2026, and no dead link is offered",
      all(b.startswith("https://") for s in W.SOURCES for _a, b in s.links)
      and [s.key for s in W.SOURCES if not s.links] == ["quikscat"] and "winds.jpl" not in W.catalog_text()
      and "infog" not in W.catalog_text())
check("gridMET: its terms are said as its own page says them (a CC0 dedication) and its files' citation is named",
      "CC0" in W.GRIDMET.terms and "Abatzoglou (2013)" in W.GRIDMET.terms and "10.1002/joc.3413" in W.GRIDMET.citation)
check("sources: the two closed ones are marked historic in the choice itself",
      [s.key for s in W.SOURCES if s.historic] == ["metop-a", "quikscat"]
      and all("historic" in s.label for s in W.SOURCES if s.historic))
check("sources: named by label, by name or by key, in any case",
      W.source_from("quikscat") is W.QUIKSCAT and W.source_from("NASA power") is W.POWER
      and W.source_from(W.GRIDMET.label) is W.GRIDMET and W.source_from("") is W.POWER)
raises("sources: anything else is refused, and reaches no address",
       lambda: W.source_from("power'; DROP TABLE--"), "is not a source of this tool")
check("sources: only the three satellites have the 3-day step",
      [s.key for s in W.SOURCES if W.STEP_3DAY in s.steps] == ["metop-c", "metop-a", "quikscat"])
check("variables: u10, v10, speed and direction for every source and time step; steadiness where it is true",
      all([v.code for v in W.variables_for(s, t)][:4] == ["u10", "v10", "ws10", "wd10"] for s in W.SOURCES for t in s.steps)
      and [v.code for v in W.variables_for(W.GRIDMET, W.STEP_DAILY)] == ["u10", "v10", "ws10", "wd10"]
      and "steady10" in [v.code for v in W.variables_for(W.GRIDMET, W.STEP_MONTHLY)]
      and "steady10" not in [v.code for v in W.variables_for(W.BLENDED, W.STEP_MONTHLY)]
      and "steady10" in [v.code for v in W.variables_for(W.POWER, W.STEP_DAILY)])
check("variables: every direction says it is the one the wind comes FROM",
      all("comes FROM" in v.note for s in W.SOURCES for t in s.steps for v in W.variables_for(s, t) if v.code == "wd10"))
check("variables: gridMET's components say they were worked out from speed and direction",
      all("gridMET itself holds no components" in v.note for t in W.GRIDMET.steps
          for v in W.variables_for(W.GRIDMET, t) if v.code in ("u10", "v10")))
with open(os.path.join(HERE, "..", "WildlifeTools", "Toolboxes", W.CATALOG_NAME), encoding="utf-8") as f:
    check("catalog: the file the window reads is what the engine has now", f.read() == W.catalog_text(),
          "run gridded_wind.write_catalog()")

# ---------------------------------------------------------------------------
#  every source, against the stand-in
# ---------------------------------------------------------------------------
web = StandIn()
fake = Fake()
fake.serve(web)
ADDRESSES = fake.addresses(web)

with pointed(W, **ADDRESSES):
    # ---- a look asks nobody anything ----
    r = Run(web, fake, None, GUAM, "quikscat", W.STEP_DAILY, D(2005, 1, 1), D(2005, 1, 10), plan_only=True)
    check("look: nothing is asked of anyone and nothing is written",
          r.error is None and r.asked == [] and r.out["planned_only"] and os.listdir(work) == [])
    check("look: it says the time steps, the cells, the requests and the size",
          r.out["periods"] == 10 and r.out["requests"] == 4 and r.out["cols"] > 0
          and r.out["bytes_before_compression"] == 10 * r.out["cols"] * r.out["rows"] * 5 * 4
          and any("4 requests to NOAA's server" in s for s in r.said), str(r.said))

    # ---- QuikSCAT by the day ----
    r = Run(web, fake, "qs_day.nc", GUAM, W.QUIKSCAT.label, W.STEP_DAILY, D(2005, 1, 1), D(2005, 1, 10))
    check("QuikSCAT daily: the run ends well", r.error is None, str(r.error))
    check("QuikSCAT daily: every cell of every day holds the wind of its place and day (and none where the "
          "satellite did not pass)", r.worst(fake) < 2e-4, str(r.worst(fake)))
    check("QuikSCAT daily: four requests, as the look said: what the two datasets hold, the wind, its mean speed",
          [q.path.split("/erddap/")[1] for q in r.asked] == ["info/erdQSwind1day/index.json", "info/erdQSdivmod1day/index.json",
                                                             "griddap/erdQSwind1day.nc", "griddap/erdQSdivmod1day.nc"]
          and r.out["requests"] == 4, str([q.path for q in r.asked]))
    check("requests: each says who asks", all("WildlifeTools-AddIn" in q.headers.get("user-agent", "") for q in r.asked))
    check("requests: one at a time, each after the pause that follows the answer before",
          all(b.time - a.time >= 0.02 for a, b in zip(r.asked, r.asked[1:])))
    got = read_out(r.out["path"])
    check("file: time is days since 1900, named by the day, with its span beside it",
          got["time"][0] == (D(2005, 1, 1) - EPOCH).days and (got["time_bnds"][:, 1] - got["time_bnds"][:, 0] == 1).all()
          and "bounds" not in got["time_attrs"] and "12:00 UTC" in got["time_attrs"]["comment"])
    check("file: rows north to south, the edges of every cell, and its true area",
          got["lat"][0] > got["lat"][-1] and np.allclose(got["lat_bnds"][:, 1] - got["lat_bnds"][:, 0], 0.125)
          and np.allclose(got["lon_bnds"][:, 1] - got["lon_bnds"][:, 0], 0.125)
          and abs(got["cell_area"][0, 0] - 13.826 * 13.52) < 3.0, str(got["cell_area"][0, 0]))
    va = got["var_attrs"]
    check("file: every variable says its height, its units and what it is",
          all(va[c]["height_above_surface_m"] == 10.0 and va[c]["comment"] for c in va)
          and va["wd10"]["standard_name"] == "wind_from_direction" and "comes FROM" in va["wd10"]["comment"]
          and va["u10"]["units"] == "m s-1" and va["steady10"]["units"] == "1")
    at = got["attrs"]
    check("file: it names the source, how the direction was obtained, and NOAA's own words on the data",
          at["wind_source"] == W.QUIKSCAT.label and "works the direction out" in at["how_the_direction_was_obtained"]
          and at["noaa_dataset_1_id"] == "erdQSwind1day" and "used and redistributed for free" in at["noaa_dataset_1_license"]
          and at["noaa_dataset_2_id"] == "erdQSdivmod1day" and "Gridded Wind Data" in at["history"])
    check("file: the statistics of every variable over all its time steps are beside it",
          os.path.isfile(r.out["path"] + ".aux.xml") and set(r.out["ranges"]) == set(va)
          and 0.0 <= r.out["ranges"]["steady10"]["min"] <= r.out["ranges"]["steady10"]["max"] <= 1.0)
    check("file: no unfinished file is left", leftovers() == [])
    check("steadiness: never above 1", np.nanmax(got["vars"]["steady10"]) <= 1.0)
    parts = W.metadata_parts(r.out)
    check("metadata: the summary, the direction the wind comes FROM, the credit and NOAA's own words",
          "QuikSCAT daily wind at 10 m" in parts["summary"] and "comes FROM" in parts["description"]
          and "erdQSwind1day" in parts["description"] and "QuikSCAT" in parts["credits"]
          and "redistributed for free" in parts["accessConstraints"] and "<a href=" in parts["description"])

    # ---- the satellites' 3-day and monthly composites ----
    r = Run(web, fake, "qs_3day.nc", GUAM, "quikscat", W.STEP_3DAY, D(2005, 1, 1), D(2005, 1, 11))
    check("QuikSCAT 3-day: every third of NOAA's running composites, each named by its first day",
          r.error is None and r.out["periods"] == 3 and r.worst(fake) < 2e-4, str(r.error or r.worst(fake)))
    check("QuikSCAT 3-day: the run says which of the dates given are in no step",
          any("in no 3-day step" in s and "2005-01-09" in s for s in r.said), str(r.said))
    got = read_out(r.out["path"])
    check("QuikSCAT 3-day: a step's span is three days",
          (got["time_bnds"][:, 1] - got["time_bnds"][:, 0] == 3).all() and "middle day" in got["time_attrs"]["comment"])
    r = Run(web, fake, "qs_month.nc", GUAM, "quikscat", W.STEP_MONTHLY, D(2005, 1, 15), D(2005, 4, 2))
    check("QuikSCAT monthly: NOAA's own monthly composites, found by their stamps in the middle of each month",
          r.error is None and r.out["periods"] == 4 and r.worst(fake) < 2e-4, str(r.error or r.worst(fake)))
    r = Run(web, fake, "qa_day.nc", GUAM, "metop-a", W.STEP_DAILY, D(2015, 1, 1), D(2015, 1, 6))
    check("Metop-A daily", r.error is None and r.worst(fake) < 2e-4, str(r.error or r.worst(fake)))
    r = Run(web, fake, "qa_3day.nc", GUAM, "metop-a", W.STEP_3DAY, D(2015, 1, 1), D(2015, 1, 6))
    check("Metop-A 3-day", r.error is None and r.out["periods"] == 2 and r.worst(fake) < 2e-4, str(r.error or r.worst(fake)))
    r = Run(web, fake, "qc_day.nc", GUAM, "metop-c", W.STEP_DAILY, D(2025, 1, 1), D(2025, 1, 6))
    check("Metop-C daily: one dataset holds the wind and its mean speed (two requests in all); its latitudes "
          "run north to south and its cells are a hair off the round numbers",
          r.error is None and r.worst(fake) < 2e-4 and len(r.asked) == 2, str(r.error or r.worst(fake)))
    r = Run(web, fake, "qc_month.nc", GUAM, "metop-c", W.STEP_MONTHLY, D(2025, 1, 1), D(2025, 3, 31))
    check("Metop-C monthly", r.error is None and r.out["periods"] == 3 and r.worst(fake) < 2e-4, str(r.error or r.worst(fake)))
    r = Run(web, fake, "qc_180.nc", (178.0, -2.0, 182.5, 2.0), "metop-c", W.STEP_DAILY, D(2025, 1, 1), D(2025, 1, 3))
    got = read_out(r.out["path"]) if r.out else None
    check("Metop-C across the 180th meridian: asked for in two parts, written as one, its longitudes past 180",
          r.error is None and r.worst(fake) < 2e-4 and len(r.asked) == 3 and got["lon"][-1] > 182.5
          and (np.diff(got["lon"]) > 0).all() and any("across the 180th meridian" in s for s in r.said),
          str(r.error or r.worst(fake)))

    # ---- the Blended Sea Winds ----
    r = Run(web, fake, "bl_day.nc", GUAM, "blended", W.STEP_DAILY, D(2025, 1, 1), D(2025, 1, 8))
    got = read_out(r.out["path"]) if r.out else None
    check("Blended daily: u, v, speed and direction; no steadiness",
          r.error is None and r.worst(fake) < 2e-4 and sorted(got["vars"]) == ["u10", "v10", "wd10", "ws10"],
          str(r.error or r.worst(fake)))
    check("Blended daily: the file says where the direction is from",
          "ERA5" in got["var_attrs"]["u10"]["comment"] and "ERA5" in got["attrs"]["how_the_direction_was_obtained"]
          and "00:00 UTC" in got["time_attrs"]["comment"])
    r = Run(web, fake, "bl_greenwich.nc", (-2.0, 40.0, 2.0, 44.0), "blended", W.STEP_MONTHLY, D(2025, 1, 1), D(2025, 2, 28))
    got = read_out(r.out["path"]) if r.out else None
    check("Blended across Greenwich: asked for in two parts, written as one from west to east",
          r.error is None and r.worst(fake) < 2e-4 and len(r.asked) == 3 and got["lon"][0] < 0 < got["lon"][-1],
          str(r.error or r.worst(fake)))
    with pointed(W, MAX_VALUES=600):
        r = Run(web, fake, "bl_parts.nc", GUAM, "blended", W.STEP_DAILY, D(2025, 1, 1), D(2025, 1, 12))
        check("Blended in several parts: every part lands on its own days",
              r.error is None and r.worst(fake) < 2e-4 and len(r.asked) == 1 + 4, str(r.error or (r.worst(fake), len(r.asked))))

    # ---- NASA POWER ----
    def keys_of(run):
        """What a run asked NASA POWER's store for: each address, without the store's own."""
        return [q.path.split("/s3/", 1)[1] for q in run.asked]

    MERRA = "merra2/temporal/power_merra2_daily_temporal_lst.zarr/"
    GEOSIT = "geosit/temporal/power_geosit_daily_temporal_lst.zarr/"
    MONTHS = "merra2/temporal/power_merra2_monthly_temporal_lst.zarr/"
    LOOK = [".zmetadata", "time/0", "lat/0", "lon/0"]
    WIND = ("U10M", "V10M", "WS10M")

    del fake.power_ranged[:]
    r = Run(web, fake, "pw_day.nc", KANSAS, W.POWER.label, W.STEP_DAILY, D(2025, 1, 1), D(2025, 1, 31))
    got = read_out(r.out["path"]) if r.out else None
    asked = keys_of(r)
    check("NASA POWER daily: its list of the newest days, how the MERRA-2 set is arranged and its three axes, then "
          "six objects (two blocks of cells); u, v, speed, direction and steadiness",
          r.error is None and r.worst(fake) < 2e-4 and asked[:5] == ["last_available.json"] + [MERRA + k for k in LOOK]
          and sorted(asked[5:]) == sorted(2 * [MERRA + n + "/2.17." + x for n in WIND for x in "89"])
          and "steady10" in got["vars"],
          str(r.error or (r.worst(fake), asked)))

    def parts_of(first, last, path=MERRA, day=900):
        """What a run of the places ``first`` to ``last`` of an object must ask the stand-in's store for, worked
        out here from each object's own table: {object: (the range of its blocks, their bytes)}."""
        out = {}
        for n in WIND:
            for x in "89":
                body = fake.power_object(path.rstrip("/"), n, (2, 17, int(x)))
                unpacked, block, length = struct.unpack("<III", body[4:16])
                count = -(-unpacked // block)
                starts = list(struct.unpack("<%dI" % count, body[16:16 + 4 * count])) + [length]
                b0, b1 = first * day // block, ((last + 1) * day - 1) // block
                out["%s%s/2.17.%s" % (path, n, x)] = ("bytes=%d-%d" % (starts[b0], starts[b1 + 1] - 1),
                                                     starts[b1 + 1] - starts[b0], len(body))
        return out

    # January 2025: the days 4,384 to 4,414 of the object
    want = parts_of(4384, 4414)
    ranged = [q for q in fake.power_ranged if q[0] in want]
    firsts = [q for q in ranged if q[2] is None]
    seconds = [q for q in ranged if q[2] is not None]
    check("NASA POWER daily, an object read in part: two requests for each object, first its first 2,048 bytes and "
          "then the bytes of the blocks that hold the days, as its own table gives them, and both answered in part",
          len(ranged) == 12 and len(firsts) == len(seconds) == 6
          and all(q[1] == "bytes=0-2047" and q[3] == 206 for q in firsts)
          and sorted((q[0], q[1], q[3]) for q in seconds) == sorted((k, v[0], 206) for k, v in want.items()),
          str(ranged[:4]))
    objects_asked = set(q.path.split("/s3/", 1)[1] for q in r.asked[5:])
    check("... the second request names the object's ETag in If-Match, so that an object that was written again "
          "between the two is not mixed with itself; and no request asks for more than one range",
          all(q[2].startswith('"') and len(q[2]) == 34 for q in seconds) and len(objects_asked) == 6
          and all("," not in (q.headers.get("range") or "") for q in r.asked), str([q[2] for q in seconds][:2]))
    looked = sum(len(fake.power_axis(MERRA.rstrip("/"), n)) for n in ("time", "lat", "lon"))
    check("... and the run downloaded the first bytes and the blocks of each object and no more: a small part of "
          "the six objects",
          r.out is not None and r.out["objects_in_part"] == 6 and r.out["objects_whole"] == 0
          and sum(v[1] for v in want.values()) + 6 * 2048 < 0.2 * sum(v[2] for v in want.values())
          and r.service.bytes < looked + 100000 + sum(v[1] for v in want.values()) + 6 * 2048
          and r.service.bytes > sum(v[1] for v in want.values()) + 6 * 2048,
          str((r.service.bytes, looked, sum(v[1] for v in want.values()), sum(v[2] for v in want.values()))))
    check("NASA POWER daily: the days are read, and described, as its days of local solar time",
          all("_lst.zarr/" in k for k in asked[1:]) and "local solar time" in got["time_attrs"]["comment"]
          and "15 degrees" in got["attrs"]["days_of_the_source"])
    check("NASA POWER daily: the direction is the one the mean wind comes FROM (from the east, u is negative)",
          np.allclose((np.degrees(np.arctan2(-got["vars"]["u10"], -got["vars"]["v10"])) % 360.0), got["vars"]["wd10"] % 360.0, atol=1e-3))
    check("NASA POWER daily: the values are the two decimals the store keeps; the look counted what the run asked; "
          "the file says which model the days are from",
          np.allclose(got["vars"]["u10"], np.round(got["vars"]["u10"], 2), atol=1e-5)
          and r.out["requests"] == r.out["requests_planned"] == 17 and not r.out["requests_at_most"]
          and r.out["objects_absent"] == 0 and not any("did not have" in x for x in r.warned)
          and not any("read whole" in x for x in r.said)
          and got["attrs"]["models_of_the_time_steps"] == "From NASA's MERRA-2 model: 2025-01-01 to 2025-01-31.",
          str((r.out["requests"], r.out["requests_planned"], r.service.bytes)))
    first = next((t for t in r.said if "requests to" in t), "")
    check("NASA POWER: the size of the file and the size of the download are said apart, with the reason the download "
          "is so much more; and a run with no second try says nothing of one",
          "17 requests to NASA POWER's store (about 8 seconds, four at a time). The file would hold " in first
          and " before compression. Each of the 6 objects of the store is read in part, in two requests: first the "
          "table of its parts, then the parts that hold the dates. The download is about 295 KB, much more than "
          "the file will hold: NASA POWER's store keeps its values in objects, each of which holds about 16 years of "
          "days for a block of 15 by 15 cells and is packed in parts of about 146 days. The tool reads the parts "
          "that hold the dates of the request, keeps the days and cells of the request and discards the rest." in first
          and "to download" not in first and r.out["download_why"] == W.download_why_words(W.STEP_DAILY, 2, 0, (6, 0))
          and r.out["download_bytes"] == 6 * (2048 + int(round(1500000 / 41.0))) + 70000
          and r.out["second_tries"] == 0 and r.out["first_failure"] == "", first)
    check("NASA POWER: ... a download no more than twice the file is not explained; by the month an object holds every "
          "month; and the words on a second try",
          W.download_why_words(W.STEP_DAILY, 2000, 1000) == "" and W.download_why_words(W.STEP_DAILY, 2001, 1000) != ""
          and W.power_object_words(W.STEP_MONTHLY) == "every month of the record for a block of 30 by 30 cells"
          and "keeps the months and cells" in W.download_why_words(W.STEP_MONTHLY, 9, 1)
          and W.download_why_words(W.STEP_DAILY, 9, 1, (0, 3)).startswith(
              "NASA POWER's store is read in whole objects where the dates of a request are more than half of the days "
              "an object holds, as here, and one object holds about 16 years of days")
          and "packed in parts of about 36 months" in W.download_why_words(W.STEP_MONTHLY, 9, 1, (3, 0))
          and "or the whole object where the dates are more than half of its days; it keeps the days and cells"
          in W.download_why_words(W.STEP_DAILY, 9, 1, (3, 3))
          and W.parts_words((0, 4)) == "" and W.parts_words((1, 0)).startswith("The object of the store is read in part")
          and W.parts_words((3, 6)).startswith("Of the 9 objects of the store, 3 are read in part, in two requests each")
          and W.parts_words((3, 6)).endswith("and 6 whole, in one.")
          and W.second_try_words(1, 60, "It said no.") == "One of those requests was a second try, made 60 seconds "
          "after the first try failed. The first failure: It said no."
          and W.second_try_words(3, 60, "") == "3 of those requests were second tries, made 60 seconds after the first "
          "tries failed.", W.second_try_words(1, 60, "It said no."))
    r = Run(web, fake, "pw_parts.nc", KANSAS, "power", W.STEP_DAILY, D(2012, 12, 28), D(2013, 1, 3))
    check("NASA POWER, days on both sides of the end of a part of the store's time axis: the objects of both parts, "
          "each day from its own",
          r.error is None and r.worst(fake) < 2e-4 and len(r.asked) == 5 + 2 * 12
          and sorted(k.split("/")[-1] for k in keys_of(r)[5:]) == ["1.17.8"] * 6 + ["1.17.9"] * 6 + ["2.17.8"] * 6
          + ["2.17.9"] * 6,
          str(r.error or (r.worst(fake), keys_of(r))))
    with pointed(W, ZARR_VALUES=100):
        r = Run(web, fake, "pw_mem.nc", KANSAS, "power", W.STEP_DAILY, D(2025, 1, 1), D(2025, 1, 31))
        check("NASA POWER written in parts that fit in memory: every object is still fetched once (in its two "
              "requests), and every day is right", r.error is None and r.worst(fake) < 2e-4 and len(r.asked) == 17,
              str(r.error or (r.worst(fake), len(r.asked))))
    r = Run(web, fake, "pw_month.nc", KANSAS, "power", W.STEP_MONTHLY, D(2023, 11, 1), D(2025, 2, 28))
    check("NASA POWER monthly: its own monthly means, read from its monthly set for local solar time: four requests "
          "to see how it is arranged, and three objects, each read in part (16 of its 588 months)",
          r.error is None and r.out["periods"] == 16 and r.worst(fake) < 2e-4 and r.out["objects_in_part"] == 3
          and keys_of(r)[:4] == [MONTHS + k for k in LOOK]
          and sorted(keys_of(r)[4:]) == sorted(2 * [MONTHS + n + "/0.8.4" for n in WIND])
          and r.out["models"] == "Every month is from NASA's MERRA-2 model.", str(r.error or (r.worst(fake), keys_of(r))))
    fake.slow = 0.03
    fake.most_together = 0
    r = Run(web, fake, "pw_wide.nc", (-112.0, 30.0, -96.0, 44.0), "power", W.STEP_DAILY, D(2025, 3, 1), D(2025, 3, 3))
    fake.slow = 0.0
    blocks = len(set(a.at[1:] for a in W.plan_requests(W.POWER, r.out["window"], W.plan_steps(
        W.STEP_DAILY, D(2025, 3, 1), D(2025, 3, 3)), W.STEP_DAILY)[0].asks)) if r.out else 0
    check("NASA POWER, a wide study area: several blocks of cells, put together cell for cell",
          r.error is None and r.worst(fake) < 2e-4 and blocks == 9 and len(r.asked) == 5 + 2 * 3 * blocks,
          str(r.error or (r.worst(fake), len(r.asked), blocks)))
    check("NASA POWER: its objects are fetched four at a time and no more, and nothing else is asked for at the "
          "same time as anything", fake.most_together == W.POWER_TOGETHER == 4, str(fake.most_together))
    r = Run(web, fake, "pw_180.nc", (176.0, -2.0, 184.0, 2.0), "power", W.STEP_DAILY, D(2025, 3, 1), D(2025, 3, 2))
    got = read_out(r.out["path"]) if r.out else None
    check("NASA POWER across the 180th meridian: blocks from both ends of the store, one file with longitudes past 180",
          r.error is None and r.worst(fake) < 2e-4 and got["lon"][-1] > 184.0 and (np.diff(got["lon"]) > 0).all(),
          str(r.error or r.worst(fake)))
    r = Run(web, fake, "pw_new.nc", KANSAS, "power", W.STEP_DAILY, D(2026, 12, 24), D(2026, 12, 29))
    check("NASA POWER, the newest days: read from its GEOS-IT set, which alone has them; days it does not hold yet "
          "are asked of nobody, written without values, and the run says which",
          r.error is None and r.worst(fake) < 2e-4 and r.out["missing"] == ["2026-12-27", "2026-12-28", "2026-12-29"]
          and any("3 of the 6 time steps have no value" in x and "some days after" in x for x in r.warned)
          and keys_of(r)[:5] == ["last_available.json"] + [GEOSIT + k for k in LOOK] and len(r.asked) == 5 + 2 * 6
          and r.out["models"] == "From NASA's GEOS-IT model: 2026-12-24 to 2026-12-26. Not held by NASA POWER on the "
                                 "day of the run: 2026-12-27 to 2026-12-29.", str(r.error or (r.warned, keys_of(r))))
    r = Run(web, fake, "pw_both.nc", KANSAS, "power", W.STEP_DAILY, D(2026, 11, 28), D(2026, 12, 3))
    got = read_out(r.out["path"]) if r.out else None
    check("NASA POWER across the end of MERRA-2: each day from the set that holds it (the stand-in's two sets hold "
          "different winds), and the look's 'at the most' was what the run asked",
          r.error is None and r.worst(fake) < 2e-4 and len(r.asked) == 1 + 4 + 12 + 4 + 12
          and r.out["requests_planned"] == 33 and r.out["requests_at_most"]
          and any("At the most 33 requests to NASA POWER's store" in x for x in r.said),
          str(r.error or (r.worst(fake), len(r.asked), r.said[:1])))
    check("... and the run, the file and its metadata say which days are from GEOS-IT, that a later run may hold "
          "other values for them, and the day these were fetched",
          r.error is None and r.out["may_change"].startswith("The days 2026-12-01 to 2026-12-03 are from NASA's GEOS-IT model")
          and "ended on 2026-11-30" in r.out["may_change"]
          and r.out["may_change"].endswith("The values of this file were fetched on 2026-12-29.")
          and got["attrs"]["values_that_may_change"] == r.out["may_change"]
          and got["attrs"]["models_of_the_time_steps"] == "From NASA's MERRA-2 model: 2026-11-28 to 2026-11-30. From "
                                                          "NASA's GEOS-IT model: 2026-12-01 to 2026-12-03."
          and any(x.startswith("NASA POWER holds days to 2026-12-26 today, and its days from the MERRA-2 model end on "
                               "2026-11-30.") for x in r.said)
          and "The model each time step is from." in W.metadata_parts(r.out)["description"]
          and "Values that may change." in W.metadata_parts(r.out)["description"], str(r.error or r.out.get("may_change")))
    r = Run(web, fake, "pw_none.nc", KANSAS, "power", W.STEP_DAILY, D(2026, 12, 28), D(2026, 12, 29))
    check("NASA POWER, only days it does not hold yet: one request (its list of the newest days), the days written "
          "without values, and the run says so",
          r.error is None and r.out["missing"] == ["2026-12-28", "2026-12-29"] and keys_of(r) == ["last_available.json"]
          and any("No cell of the study area has a value" in x for x in r.warned), str(r.error or (r.warned, keys_of(r))))

    r = Run(web, fake, "pw_newm.nc", KANSAS, "power", W.STEP_MONTHLY, D(2026, 10, 1), D(2026, 12, 29))
    check("NASA POWER, the newest months: a month that is not over has no values in its store, and is written without",
          r.error is None and r.worst(fake) < 2e-4 and r.out["missing"] == ["2026-12"]
          and any("a month after the month is over" in x for x in r.warned), str(r.error or r.warned))
    fake.power_absent = True
    r = Run(web, fake, "pw_absent.nc", KANSAS, "power", W.STEP_DAILY, D(2025, 1, 1), D(2025, 1, 2))
    check("NASA POWER, objects that are not in the store (404): by the rule of such a store they hold no values, "
          "which is no failure",
          r.error is None and r.out["ranges"] == {} and len(r.asked) == 11 and r.service.down is None
          and r.worst(fake) == 0.0 and r.out["missing"] == ["2025-01-01", "2025-01-02"], str(r.error or len(r.asked)))
    check("... and the run says how many objects were not there, and what that means",
          r.error is None and r.out["objects_absent"] == 6
          and any(x.startswith("NASA POWER's store did not have 6 of the 6 objects this run asked for (HTTP 404).")
                  and "written without values" in x for x in r.warned), str(r.warned))
    fake.power_absent = False

    # ---- NASA POWER: more than half of an object's days, and every way back from a part to the whole object ----
    del fake.power_ranged[:]
    r = Run(web, fake, "pw_long.nc", KANSAS, "power", W.STEP_DAILY, D(2013, 1, 1), D(2021, 1, 1))
    check("NASA POWER, dates that are more than half of the days an object holds (2,923 of 5,844): each object is "
          "fetched whole, in one request without a range, as before",
          r.error is None and r.worst(fake) < 2e-4 and len(r.asked) == 5 + 6 and r.out["requests_planned"] == 11
          and (r.out["objects_in_part"], r.out["objects_whole"]) == (0, 6)
          and [(q[1], q[2], q[3]) for q in fake.power_ranged] == [(None, None, 200)] * 6
          and not any("read whole" in x for x in r.said), str(r.error or (r.worst(fake), len(r.asked))))

    def back(name, arrange, undo, asked, statuses, whole=6):
        """One run of January 2025 against a store that does not give an object in part as the tool knows it:
        the values are right all the same, from whole objects, and the run says that it downloaded more."""
        del fake.power_ranged[:]
        arrange()
        try:
            run = Run(web, fake, "pw_back.nc", KANSAS, "power", W.STEP_DAILY, D(2025, 1, 1), D(2025, 1, 31))
        finally:
            undo()
        seen = sorted(set(q[3] for q in fake.power_ranged))
        check(name, run.error is None and run.worst(fake) < 2e-4 and len(run.asked) == asked and seen == statuses
              and (run.out["objects_in_part"], run.out["objects_whole"]) == (6 - whole, whole)
              and run.out["requests_planned"] == 17 and run.out["requests"] == asked
              and any(x.startswith("{} of the objects that were to be read in part were read whole".format(whole))
                      and "The values are the same" in x for x in run.said) and not run.warned,
              str(run.error or (run.worst(fake), len(run.asked), seen, run.said[-1:])))
        return run

    back("NASA POWER, a store that takes no notice of a range and sends the whole object: the whole object is kept, "
         "and no second request is made for it",
         lambda: setattr(fake, "power_ranges", False), lambda: setattr(fake, "power_ranges", True), 5 + 6, [200])
    back("NASA POWER, a store that names no ETag: nothing ties the two requests to one object, so the whole object "
         "is fetched", lambda: setattr(fake, "power_etag", False), lambda: setattr(fake, "power_etag", True),
         5 + 12, [200, 206])
    back("NASA POWER, an object that was written again after its first bytes were read (HTTP 412 to If-Match): its "
         "parts are not mixed, the whole object is fetched",
         lambda: setattr(fake, "power_rewrite", True), lambda: setattr(fake, "power_rewrite", False),
         5 + 18, [200, 206, 412])
    back("NASA POWER, an answer that is not the bytes that were asked for: not used, the whole object is fetched",
         lambda: setattr(fake, "power_range_off", 1), lambda: setattr(fake, "power_range_off", 0),
         5 + 18, [200, 206])
    back("NASA POWER, an object that is packed as one block, which has no parts: the whole object is fetched",
         lambda: setattr(fake, "power_one_block", True), lambda: setattr(fake, "power_one_block", False),
         5 + 12, [200, 206])
    back("NASA POWER, objects whose blocks do not lie in their order: the whole object is fetched",
         lambda: setattr(fake, "power_any_order", True), lambda: setattr(fake, "power_any_order", False),
         5 + 12, [200, 206])

    # ---- gridMET ----
    r = Run(web, fake, "gm_day.nc", KANSAS, "gridmet", W.STEP_DAILY, D(2025, 1, 1), D(2025, 1, 5))
    got = read_out(r.out["path"]) if r.out else None
    check("gridMET daily: u and v worked out from the day's speed and direction; no steadiness",
          r.error is None and r.worst(fake) < 2e-4 and sorted(got["vars"]) == ["u10", "v10", "wd10", "ws10"]
          and [q.one("var") for q in r.asked] == ["daily_mean_wind_speed", "daily_mean_wind_direction"],
          str(r.error or r.worst(fake)))
    check("gridMET daily: the vector has the length of the day's mean speed, and the file says so",
          np.allclose(np.hypot(got["vars"]["u10"], got["vars"]["v10"]), got["vars"]["ws10"], atol=1e-4)
          and "length of the day's mean SPEED" in got["var_attrs"]["u10"]["comment"]
          and "Mountain Standard Time" in got["time_attrs"]["comment"])
    r = Run(web, fake, "gm_month.nc", KANSAS, "gridmet", W.STEP_MONTHLY, D(2025, 1, 1), D(2025, 2, 28))
    got = read_out(r.out["path"]) if r.out else None
    check("gridMET monthly: worked out from the days; a steadiness among the days, and the file says what it is",
          r.error is None and r.worst(fake) < 2e-4 and "steady10" in got["vars"] and len(r.asked) == 2
          and "FROM DAY TO DAY" in got["var_attrs"]["steady10"]["comment"] and np.nanmax(got["vars"]["steady10"]) <= 1.0,
          str(r.error or r.worst(fake)))
    r = Run(web, fake, "gm_new.nc", KANSAS, "gridmet", W.STEP_MONTHLY, D(2026, 11, 1), D(2026, 12, 29))
    check("gridMET monthly: a month that is not over has no value, and the run says so",
          r.error is None and r.worst(fake) < 2e-4 and r.out["missing"] == ["2026-12"]
          and any("every one of its days" in x for x in r.warned), str(r.warned))
    r = Run(web, fake, "gm_newd.nc", KANSAS, "gridmet", W.STEP_DAILY, D(2026, 12, 26), D(2026, 12, 29))
    check("gridMET, the newest days: a span that runs past its record comes with the days there are",
          r.error is None and r.worst(fake) < 2e-4 and r.out["missing"] == ["2026-12-28", "2026-12-29"]
          and any("about two days after" in x for x in r.warned), str(r.error or r.warned))
    r = Run(web, fake, "gm_none.nc", KANSAS, "gridmet", W.STEP_DAILY, D(2026, 12, 28), D(2026, 12, 29))
    check("gridMET, only days it does not hold yet: its server refuses the span (400), which is no failure: the "
          "days are written without values, the run says so, and both requests were made",
          r.error is None and r.out["missing"] == ["2026-12-28", "2026-12-29"] and len(r.asked) == 2
          and r.service.down is None and any("No cell of the study area has a value" in x for x in r.warned),
          str(r.error or r.warned))
    with pointed(W, MAX_VALUES=5000):
        r = Run(web, fake, "gm_parts.nc", KANSAS, "gridmet", W.STEP_MONTHLY, D(2025, 1, 1), D(2025, 4, 30))
        check("gridMET monthly in several parts: whole months to a part",
              r.error is None and r.worst(fake) < 2e-4 and len(r.asked) == 8, str(r.error or (r.worst(fake), len(r.asked))))

    # ---- what is refused before anything is asked ----
    n = len(web.requests)
    r = Run(web, fake, "no.nc", GUAM, "power", W.STEP_3DAY, D(2025, 1, 1), D(2025, 1, 9))
    check("refused: the 3-day step of a source that has none", r.error is not None and "no 3-day time step" in str(r.error))
    r = Run(web, fake, "no.nc", GUAM, "quikscat", W.STEP_DAILY, D(1999, 7, 1), D(1999, 8, 1))
    check("refused: a first date before the source begins", r.error is not None and "begins on 1999-07-21" in str(r.error))
    r = Run(web, fake, "no.nc", GUAM, "quikscat", W.STEP_DAILY, D(2009, 11, 1), D(2010, 1, 1))
    check("refused: a last date after a historic source ends, with why",
          r.error is not None and "ends on 2009-11-21" in str(r.error) and "historic" in str(r.error))
    r = Run(web, fake, "no.nc", GUAM, "blended", W.STEP_DAILY, D(2026, 12, 1), D(2027, 1, 5))
    check("refused: a last date after today", r.error is not None and "after today" in str(r.error))
    r = Run(web, fake, "no.nc", US, "power", W.STEP_DAILY, D(1981, 1, 1), D(2025, 12, 31), max_requests=120)
    check("refused: more requests than the limit, with how many, how long, how much to download, and what to do",
          r.error is not None and "293 requests to NASA POWER's store" in str(r.error) and "limit of 120" in str(r.error)
          and "raise the limit, which can be as high as 2,500" in str(r.error) and "412.1 MB to download" in str(r.error)
          and "smaller study area" in str(r.error), str(r.error))
    # ---- the limit on the requests is the source's own (Jeff, 30 December 2026) ----
    check("the limit on the requests that a source opens with: 2,500 of NASA POWER's store, the most there is, and 120 "
          "of every server that is asked one request at a time",
          W.POWER.max_requests == W.STORE_MAX_REQUESTS == W.MOST_REQUESTS == 2500
          and [s.max_requests for s in W.SOURCES if s is not W.POWER] == [120] * 5 and W.DEFAULT_MAX_REQUESTS == 120,
          str([(s.key, s.max_requests) for s in W.SOURCES]))
    # His case: 30 days of September 2026, looked at on 30 December 2026, on a study area that touches 12 blocks of
    # 15 by 15 cells. The days are among the last 120, so each may be in either of NASA POWER's two sets: 12 blocks
    # x 3 values x 2 sets = 72 objects, each read in part in two requests, and 5 + 4 requests to see what the two
    # sets hold. It was stopped at the limit of 120; it is 2.5 MB.
    his = (-116.0, 31.0, -90.0, 46.0)
    look = W.build(None, his, source="power", time_step=W.STEP_DAILY, date_from=D(2026, 9, 1), date_to=D(2026, 9, 30),
                   plan_only=True, today=D(2026, 12, 30))
    rows_, cols_ = W.power_cells(look["window"])
    blocks_ = len(set(r_ // 15 for r_ in rows_)) * len(set(c_ // 15 for c_ in cols_))
    check("a month of days of NASA POWER for a study area of 12 blocks, among the newest days: up to 153 requests and "
          "about 2.5 MB, which the store's own limit lets through, and which the window does not ask about",
          blocks_ == 12 and look["requests"] == blocks_ * 3 * 2 * 2 + 9 == 153 and look["requests_at_most"]
          and 2400000 < look["download_bytes"] < 2700000 and look["max_requests"] == 2500 and look["ask_first"] is False,
          "{} blocks, {} requests, {} bytes, limit {}, ask {}".format(
              blocks_, look["requests"], look["download_bytes"], look["max_requests"], look["ask_first"]))
    r = Run(web, fake, "no.nc", his, "power", W.STEP_DAILY, D(2026, 9, 1), D(2026, 9, 30), max_requests=120)
    check("... with a limit of 120 GIVEN it is stopped as before, and told how high the limit can be",
          r.error is not None and "limit of 120" in str(r.error) and "as high as 2,500" in str(r.error), str(r.error))
    look = W.build(None, GUAM, source="quikscat", time_step=W.STEP_DAILY, date_from=D(2005, 1, 1), date_to=D(2005, 1, 9),
                   plan_only=True, today=TODAY)
    check("... a server that is asked one request at a time keeps its limit of 120, and a limit that is given is the "
          "one in force", look["max_requests"] == 120
          and W.build(None, GUAM, source="quikscat", time_step=W.STEP_DAILY, date_from=D(2005, 1, 1),
                      date_to=D(2005, 1, 9), plan_only=True, today=TODAY, max_requests=7)["max_requests"] == 7
          and W.build(None, KANSAS, source="power", time_step=W.STEP_DAILY, date_from=D(2025, 1, 1),
                      date_to=D(2025, 1, 2), plan_only=True, today=TODAY, max_requests=500)["max_requests"] == 500)
    check("whether the window asks before a run: of a server, more than 30 requests; of NASA POWER's store, a download "
          "of more than 500 MB or a wait of more than 10 minutes, and never the count of its requests",
          W.asks_first(W.GRIDMET, 31, 0, 0.0) and not W.asks_first(W.GRIDMET, 30, 10 ** 12, 10.0 ** 6)
          and not W.asks_first(W.POWER, 153, 2612068, 42.25) and not W.asks_first(W.POWER, 2000, 500 * 1000 * 1000, 600.0)
          and W.asks_first(W.POWER, 2000, 500 * 1000 * 1000 + 1, 100.0) and W.asks_first(W.POWER, 40, 1000, 600.5)
          and W.ASK_ABOVE == 30 and W.ASK_ABOVE_BYTES == 500000000 and W.ASK_ABOVE_SECONDS == 600.0)
    words_ = W.too_many_words(W.POWER, 2600, W.MOST_REQUESTS, False, 654.0, 3900000000)
    check("more requests than the most there is: the message does not say to raise a limit that cannot be raised",
          "limit of 2,500" in words_ and "highest there is" in words_ and "raise the limit" not in words_
          and "in parts, in several runs" in words_ and "smaller study area" in words_, words_)
    r = Run(web, fake, "no.nc", GUAM, "quikscat", W.STEP_DAILY, D(2005, 1, 1), D(2005, 12, 31), max_requests=3)
    check("refused: ... and of a provider's service, that its requests go out one at a time",
          r.error is not None and "limit of 3" in str(r.error) and "one at a time" in str(r.error)
          and "fewer dates or the monthly time step" in str(r.error), str(r.error))
    r = Run(web, fake, "no.nc", (-125.0, 25.0, -67.0, 49.0), "gridmet", W.STEP_DAILY, D(2020, 1, 1), D(2024, 12, 31), max_gb=0.5)
    check("refused: a file larger than the limit", r.error is not None and "more than the limit of 0.5 GB" in str(r.error), str(r.error))
    r = Run(web, fake, "no.nc", KANSAS, "power", W.STEP_DAILY, D(2025, 1, 1), D(2025, 1, 2), max_requests=2501)
    check("refused: a limit on the requests above 2,500, whatever the run would ask for",
          r.error is not None and "2,500 at the most" in str(r.error) and "several runs" in str(r.error), str(r.error))
    # what the 2,500 was set by (29 December 2026): the whole daily record of the conterminous United States was
    # 2,430 requests of NASA POWER's web service. Of its store, which the tool reads since that day, it is 293.
    look = W.build(None, US, source="power", time_step=W.STEP_DAILY,
                   date_from=D(1981, 1, 1), date_to=D(2025, 12, 31), plan_only=True,     # (the store's own limit)
                   max_gb=50, today=TODAY)
    check("the job that set the most requests of one run at 2,500 can be planned: NASA POWER's whole daily record of "
          "the conterminous United States, 288 objects of its store and five requests to see what it holds",
          W.MOST_REQUESTS == 2500 and look["requests"] == 293 and look["download_bytes"] == 288 * 1500000 + 70000
          and look["download_why"] == ""                       # the file is larger than the download: nothing to explain
          and not look["requests_at_most"] and (look["cols"], look["rows"]) == (96, 53)
          and look["max_requests"] == 2500 and look["ask_first"] is False,      # 412 MB and about a minute
          "{} requests, {} x {} cells".format(look["requests"], look["cols"], look["rows"]))
    note = W.time_note(W.POWER, W.STEP_MONTHLY)
    check("NASA POWER by the month: the file says that the months are of local solar time, which is what was "
          "measured (its documentation says UTC), and says so of no other source",
          "NASA POWER's own monthly mean. The months are months of local solar time" in note
          and "local solar" not in W.time_note(W.BLENDED, W.STEP_MONTHLY), note)
    r = Run(web, fake, "no.txt", GUAM, "blended", W.STEP_DAILY, D(2025, 1, 1), D(2025, 1, 2))
    check("refused: an output that is not a .nc file", r.error is not None and ".nc" in str(r.error))
    check("refused: none of these asked anyone anything, or wrote anything",
          len(web.requests) == n and not os.path.exists(os.path.join(work, "no.nc")) and leftovers() == [])

    # ---- what NOAA holds today decides, not the tool's own dates ----
    r = Run(web, fake, "late.nc", GUAM, "blended", W.STEP_DAILY, D(2026, 11, 25), D(2026, 12, 10))
    check("NOAA's own span: dates past what the dataset holds today stop the run, with the span",
          r.error is not None and "from 1987-07-09 to 2026-11-30 on NOAA's server today" in str(r.error)
          and len(r.asked) == 1 and not os.path.exists(os.path.join(work, "late.nc")), str(r.error))
    fake.absent = {"erdQCwindproducts3day": {D(2026, 12, 27), D(2026, 12, 28)}}      # its newest: 26 December
    r = Run(web, fake, "late3.nc", GUAM, "metop-c", W.STEP_3DAY, D(2026, 12, 24), D(2026, 12, 29))
    check("NOAA's own span: a 3-day step whose middle day is past the newest composite stops the run",
          r.error is not None and "3-day composites from 2021-09-03 to 2026-12-26" in str(r.error)
          and "middle day" in str(r.error) and "no later than 2026-12-27" in str(r.error), str(r.error))
    fake.absent = {}

    # ---- days and cells without a value ----
    fake.absent = {"erdQCwindproducts1day": {D(2025, 2, 3), D(2025, 2, 4)}}
    r = Run(web, fake, "qc_gap.nc", GUAM, "metop-c", W.STEP_DAILY, D(2025, 2, 1), D(2025, 2, 6))
    check("a day NOAA has no composite for is written without values (the nearest day is not put in its place)",
          r.error is None and r.worst(fake) < 2e-4 and r.out["missing"] == ["2025-02-03", "2025-02-04"]
          and r.out["not_held"] == ["2025-02-03", "2025-02-04"]
          and any(x.startswith("NOAA's server does not hold 2 of the 6 time steps: 2025-02-03, 2025-02-04. It has no "
                               "values for those time steps in any place") for x in r.warned)
          and not any("have no value in any cell" in x for x in r.warned), str(r.error or r.warned))
    r = Run(web, fake, "qc_gap1.nc", GUAM, "metop-c", W.STEP_DAILY, D(2025, 2, 3), D(2025, 2, 3))
    check("so is a single day that NOAA answers with its neighbour",
          r.error is None and r.out["missing"] == ["2025-02-03"] and any("No cell of the study area has a value" in x for x in r.warned),
          str(r.error or r.warned))
    check("... and the run says that NOAA does not hold that day, not that the place is the reason",
          r.out["not_held"] == ["2025-02-03"]
          and any(x.startswith("NOAA's server does not hold 1 of the 1 time steps: 2025-02-03. It has no values for "
                               "that time step in any place, and the file holds it without values.") for x in r.warned)
          and not any("at sea only" in x for x in r.warned), str(r.warned))
    fake.absent = {}

    # seen at NOAA's server on 29 December 2026: its monthly Blended Sea Winds have no June 2025 and no September
    # 2025, and every other month of that year
    fake.absent = {"noaacwBlendedWindsMonthly": {(2025, 6), (2025, 9)}}
    r = Run(web, fake, "bl_months.nc", GUAM, "blended", W.STEP_MONTHLY, D(2025, 1, 1), D(2025, 12, 31))
    check("months that NOAA's monthly Blended Sea Winds do not hold are written without values, the others as they are",
          r.error is None and r.worst(fake) < 2e-4 and r.out["missing"] == ["2025-06", "2025-09"]
          and r.out["not_held"] == ["2025-06", "2025-09"], str(r.error or r.out.get("missing")))
    check("... and the run says that NOAA's server does not hold them; it does not say that the sea is the reason",
          any(x.startswith("NOAA's server does not hold 2 of the 12 time steps: 2025-06, 2025-09. It has no values "
                           "for those time steps in any place, and the file holds them without values.")
              for x in r.warned)
          and not any("at sea only" in x for x in r.warned), str(r.warned))
    described = W.metadata_parts(r.out)["description"] if r.error is None else ""
    check("... and so does the file's metadata",
          "Time steps without a value." in described and "does not hold 2 of the 12 time steps." in described
          and "at sea only" not in described.split("Time steps without a value.")[1].split("</p>")[0], described[-900:])
    fake.absent = {}
    check("a sentence that begins with a provider's name: gridMET keeps its small g",
          W.starts_sentence(W.GRIDMET.whose).startswith("gridMET") and W.starts_sentence("nOAA's server") == "NOAA's server"
          and W.starts_sentence(W.POWER.whose) == W.POWER.whose, W.starts_sentence(W.GRIDMET.whose))
    fake.land = lambda lats, lons: np.ones((len(lats), len(lons)), dtype=bool)
    r = Run(web, fake, "land.nc", GUAM, "blended", W.STEP_DAILY, D(2025, 1, 1), D(2025, 1, 2))
    check("a study area on land, of a source of the sea: the file is written, and the run says it is empty and why",
          r.error is None and r.out["ranges"] == {} and any("values at sea only" in x for x in r.warned), str(r.warned))
    fake.land = lambda lats, lons: np.zeros((len(lats), len(lons)), dtype=bool)

    # ---- an earlier file is replaced only by a whole new one ----
    old = os.path.join(work, "keep.nc")
    with open(old, "wb") as f:
        f.write(b"an earlier file")
    r = Run(web, fake, "keep.nc", GUAM, "blended", W.STEP_DAILY, D(2025, 1, 1), D(2025, 1, 2))
    check("replace: a run that ends well puts its file in the earlier one's place",
          r.error is None and r.out["path"] == old and open(old, "rb").read(3) in (b"\x89HD", b"CDF") and leftovers() == [])

    # ---- every way a server can fail ----
    def failing(name, arrange, has, tries, source="blended", box=GUAM, step=W.STEP_DAILY, a=D(2025, 1, 1), b=D(2025, 1, 2),
                service=None, ends_well=False):
        """One run with the stand-in made to fail: the message, the number of requests, and that nothing is left."""
        web.forget()
        arrange()
        fake.serve(web)
        keep = os.path.join(work, "fail.nc")
        with open(keep, "wb") as f:
            f.write(b"an earlier file")
        run = Run(web, fake, "fail.nc", box, source, step, a, b, service=service)
        if ends_well:
            check(name, run.error is None and run.worst(fake) < 2e-4 and len(run.asked) == tries
                  and (has is None or any(has in t for _pc, t in run.steps)), str(run.error or len(run.asked)))
        else:
            kept = open(keep, "rb").read() == b"an earlier file"
            check(name, run.error is not None and has in str(run.error) and len(run.asked) == tries and kept
                  and leftovers() == [], "%s | asked %d | kept %s" % (run.error, len(run.asked), kept))
        return run

    DATA = "griddap/noaacwBlendedWindsDaily"
    r = failing("fails: 503 once, then well: the request is asked once more after a wait, and the run goes on",
                lambda: web.answer(DATA, status=503, body="<html><body><h1>Unknown Reason</h1></body></html>", times=1),
                "was busy; asking once more", 3, ends_well=True)
    check("fails: ... and the run keeps that one request was a second try, with what the first try said",
          r.out is not None and r.out["second_tries"] == 1 and "(503)" in r.out["first_failure"]
          and r.out["requests"] == 3, str(r.out and (r.out["second_tries"], r.out["first_failure"])))
    r = failing("fails: 503 twice: the run stops and says it waited and asked once more",
                lambda: web.answer(DATA, status=503, body='Error {\n code=503;\n message="Service Unavailable: wait a minute";\n}'),
                "waited", 3)
    check("fails: the server's own words are in the message", "Service Unavailable: wait a minute" in str(r.error) and "(503)" in str(r.error))
    failing("fails: 429 is a server saying no: it is not asked again",
            lambda: web.answer(DATA, status=429, body="Too many requests"), "asked too often", 2)
    # a server that says how long to leave it alone (Retry-After) is never asked again sooner
    r = failing("fails: 503 with the server's own wait, longer than the tool's: it is not asked again",
                lambda: web.answer(DATA, status=503, body="busy", headers={"Retry-After": "120"}),
                "It asked to be left alone for 2 minutes, which is longer than this tool waits.", 2)
    check("fails: ... and the run does not say that it waited and asked once more", "asked once more" not in str(r.error), str(r.error))
    failing("fails: 503 with a wait no longer than the tool's own is asked once more, and the run goes on",
            lambda: web.answer(DATA, status=503, body="busy", headers={"Retry-After": "0"}, times=1),
            "was busy; asking once more", 3, ends_well=True)
    failing("fails: 429 with the server's own wait: not asked again, and the wait is said",
            lambda: web.answer(DATA, status=429, body="Too many requests", headers={"Retry-After": "120"}),
            "asked too often. It asked to be left alone for 2 minutes.", 2)
    failing("fails: 500 is not asked again either", lambda: web.answer(DATA, status=500, body="Internal error"), "(500)", 2)
    r = failing("fails: 404 with ERDDAP's own message",
                lambda: web.answer(DATA, status=404, body='Error {\n    code=404;\n    message="Not Found: Your query produced no matching results.";\n}'),
                "Your query produced no matching results", 2)
    failing("fails: 401 and 403 are said as they are", lambda: web.answer(DATA, status=403, body="Forbidden"), "(403)", 2)
    failing("fails: a connection that is dropped is tried once more, then the run stops",
            lambda: web.fail(DATA, "refuse"), "could not be reached", 3)
    failing("fails: a file that is promised whole and stops halfway is not kept",
            lambda: web.fail(DATA, "cut", body=b"CDF\x01" + b"\0" * 4000), "broke off before its end", 3)
    failing("fails: nor is one that comes in pieces and stops halfway",
            lambda: web.fail(DATA, "cut stream", body=b"CDF\x01" + b"\0" * 4000), "broke off before its end", 3)
    failing("fails: a file cut short ONCE is asked for once more, and the run ends well",
            lambda: web.fail(DATA, "cut", body=b"CDF\x01" + b"\0" * 4000, times=1), None, 3, ends_well=True)
    failing("fails: a page of text in place of the file",
            lambda: web.answer(DATA, body="<html><body>Down for maintenance</body></html>"), "not a netCDF file", 3)
    failing("fails: an empty answer", lambda: web.answer(DATA, body=b""), "not a netCDF file", 3)
    failing("fails: silence (no answer in time) is said as that, not as trouble with the internet connection",
            lambda: web.fail(DATA, "silence", seconds=2.5), "did not answer within 1 second", 3,
            service=W.Service(pause=0.02, retry_wait=0.1, timeout=0.6))
    failing("fails: NOAA's description of a dataset in a form the tool does not read",
            lambda: setattr(fake, "info_form", "not json"), "did not describe its dataset", 1)
    failing("fails: a description without the dataset's dates",
            lambda: setattr(fake, "info_form", "no time"), "did not say which dates", 1)
    fake.info_form = "good"
    failing("fails: the description itself refused", lambda: web.answer("erddap/info", status=503, body="busy"), "waited", 2)
    # NASA POWER's store. One object at a time here, so that the number of requests is the same in every run:
    # with four at a time, how many are on their way when one fails is a matter of moments.
    SLOW_DOWN = "<Error><Code>SlowDown</Code><Message>Please reduce your request rate.</Message></Error>"
    with pointed(W, POWER_TOGETHER=1):
        r = failing("fails: an object of NASA POWER's store refused once (503), then well: the tool waits once, asks "
                    "for what is missing, and the run goes on",
                    lambda: web.answer("U10M/", status=503, body=SLOW_DOWN, times=1),
                    "was busy; asking once more", 5 + 1 + 12, source="power", box=KANSAS, ends_well=True)
        check("fails: ... and the run keeps that one request was a second try, with the store's own words",
              r.out is not None and r.out["second_tries"] == 1 and "Please reduce your request rate" in r.out["first_failure"]
              and r.out["requests"] == 18 and r.out["requests_planned"] == 17,
              str(r.out and (r.out["second_tries"], r.out["requests"])))
        r = failing("fails: an object refused twice: the run stops and says it waited and asked once more",
                    lambda: web.answer("U10M/", status=503, body=SLOW_DOWN), "waited", 5 + 2, source="power", box=KANSAS)
        check("fails: ... with the store's own words", "Please reduce your request rate" in str(r.error)
              and "NASA POWER's store answered with an error (503)" in str(r.error), str(r.error))
        failing("fails: an object that is refused outright (403) ends the run at once",
                lambda: web.answer("V10M/", status=403, body="<Error><Code>AccessDenied</Code></Error>"),
                "(403)", 5 + 4 + 1, source="power", box=KANSAS)
        failing("fails: a page of text in place of an object is not unpacked: asked once more, then the run stops",
                lambda: web.answer("V10M/", body="<html><body>Down for maintenance</body></html>"),
                "not a whole object of its array V10M", 5 + 4 + 2, source="power", box=KANSAS)
        failing("fails: an object that is promised whole and stops halfway is not kept",
                lambda: web.fail("WS10M/", "cut", body=b"\x02\x01\x91\x04" + b"\0" * 4000),
                "broke off before its end", 5 + 8 + 2, source="power", box=KANSAS)
        failing("fails: an object cut short ONCE is asked for once more, and the run ends well",
                lambda: web.fail("WS10M/", "cut", body=b"\x02\x01\x91\x04" + b"\0" * 4000, times=1),
                None, 5 + 8 + 1 + 4, source="power", box=KANSAS, ends_well=True)
        # the SECOND request of an object (the one that names its ETag) fails: the object is asked for anew
        failing("fails: the blocks of an object cut short ONCE: the object is asked for once more, from its first "
                "bytes, and the run ends well",
                lambda: web.fail(lambda q: "if-match" in q.headers, "cut", body=b"\0" * 4000, times=1),
                None, 5 + 2 + 12, source="power", box=KANSAS, ends_well=True)
        r = failing("fails: the blocks of an object refused twice (503): the run stops and says it waited and asked "
                    "once more",
                    lambda: web.answer(lambda q: "if-match" in q.headers, status=503, body=SLOW_DOWN),
                    "waited", 5 + 2 + 2, source="power", box=KANSAS)

        def wider(path, md):
            for n in ("U10M", "V10M", "WS10M"):
                md[n + "/.zarray"]["chunks"] = [5844, 15, 16]
        fake.power_twist = wider
        failing("untrusted: an object that does not unpack to what the store's own description says is not unpacked",
                lambda: None, "not a whole object of its array U10M", 5 + 2 + 2, source="power", box=KANSAS)
        fake.power_twist = None
    failing("fails: NASA POWER's data not found where the tool looks for them is said as that, with what to do",
            lambda: web.answer(".zmetadata", status=404, body="<Error><Code>NoSuchKey</Code></Error>"),
            "may have moved or renamed", 2, source="power", box=KANSAS)
    fake.newest_form = "not json"
    failing("fails: NASA POWER's list of its newest days in a form the tool does not read",
            lambda: None, "last_available.json) is not in the form this tool reads", 1, source="power", box=KANSAS)
    fake.newest_form = "no merra2"
    failing("fails: ... or without the days of MERRA-2", lambda: None, "is not in the form this tool reads", 1,
            source="power", box=KANSAS)
    fake.newest_form = "good"
    fake.power_twist = lambda path, md: md["U10M/.zarray"]["compressor"].update(id="zlib")
    failing("untrusted: a store that is packed in another way is not read, and the run says that it has changed",
            lambda: None, "not arranged as this tool knows it (U10M: it is packed in a way", 2, source="power", box=KANSAS)
    fake.power_twist = lambda path, md: md["V10M/.zarray"].update(filters=[{"id": "pickle", "protocol": 4}])
    failing("untrusted: a store that names a way of keeping its values that runs code is not read",
            lambda: None, "V10M: its values are kept in a way this tool does not read", 2, source="power", box=KANSAS)
    fake.power_twist = lambda path, md: md["time/.zattrs"].update(units="fortnights since 1980-12-31")
    failing("untrusted: a time axis in units the tool does not know is not read", lambda: None, "time axis", 5,
            source="power", box=KANSAS)
    fake.power_twist = None
    fake.power_lat_shift = 0.05
    failing("untrusted: cells of NASA POWER's store that are not the cells the tool knows are not written",
            lambda: None, "not on the cells", 5, source="power", box=KANSAS)
    fake.power_lat_shift = 0.0
    failing("fails: a 400 of gridMET's server that is NOT about days past its record stops the run",
            lambda: web.answer("/thredds/", status=400, body="Variable not found in dataset"),
            "Variable not found in dataset", 1, source="gridmet", box=KANSAS)
    failing("fails: gridMET's server out of service", lambda: web.answer("/thredds/", status=500, body="-101: NetCDF: HDF error"),
            "-101: NetCDF: HDF error", 1, source="gridmet", box=KANSAS)

    # ---- an answer that is not what was asked for ----
    fake.wrong_units = True
    failing("untrusted: wind in units the tool does not know is not written", lambda: None, "units this tool does not know", 2,
            source="power", box=KANSAS)
    fake.wrong_units = False
    fake.shift = 0.05
    failing("untrusted: cells that are not the source's cells are not written", lambda: None, "not on the cells", 2)
    fake.shift = 0.0
    fake.short = True
    failing("untrusted: an answer that lacks cells that were asked for is not written", lambda: None, "cells that were asked for", 2)
    fake.short = False

    # ---- NOAA's own words on the use of a dataset, read at every run ----
    def attribute(path, name):
        import netCDF4
        with netCDF4.Dataset(path) as ds:
            return str(ds.getncattr(name)) if name in ds.ncattrs() else None

    web.forget()
    fake.serve(web)
    r = Run(web, fake, "lic_known.nc", GUAM, "blended", W.STEP_DAILY, D(2025, 1, 1), D(2025, 1, 2))
    check("NOAA's words on use as the tool knows them: the tool's plain sentence is given, with no warning",
          r.error is None and r.out["terms"] == W.BLENDED.terms and attribute(r.out["path"], "license") == W.BLENDED.terms
          and attribute(r.out["path"], "noaa_dataset_1_license") == S.LICENCE_BLENDED
          and not any("not the ones this tool knows" in x for x in r.warned), str(r.error or r.warned))
    fake.licence = {"noaacwBlendedWindsDaily": "Creative Commons Attribution 4.0"}
    r = Run(web, fake, "lic_other.nc", GUAM, "blended", W.STEP_DAILY, D(2025, 1, 1), D(2025, 1, 2))
    check("NOAA's words on use that are NOT the ones the tool knows: the run warns, and the tool's sentence is not given as NOAA's",
          r.error is None and r.out["terms"] == W.CHANGED_LICENCE and W.CHANGED_LICENCE in r.warned
          and attribute(r.out["path"], "license") == W.CHANGED_LICENCE
          and attribute(r.out["path"], "noaa_dataset_1_license") == "Creative Commons Attribution 4.0"
          and "publicly available" not in W.metadata_parts(r.out)["accessConstraints"]
          and "not the ones this tool knows" in W.metadata_parts(r.out)["accessConstraints"], str(r.error or r.warned))
    fake.licence = {"erdQSdivmod1day": ""}
    r = Run(web, fake, "lic_none.nc", GUAM, "quikscat", W.STEP_DAILY, D(2005, 1, 1), D(2005, 1, 2))
    check("... and so it is when ONE of a source's two datasets sends no words on its use",
          r.error is None and r.out["terms"] == W.CHANGED_LICENCE and W.CHANGED_LICENCE in r.warned, str(r.error or r.warned))
    fake.licence = {}
    check("a source whose words are not read at a run keeps its dated sentence",
          W.terms_of(W.POWER, []) == (W.POWER.terms, False) and W.terms_of(W.GRIDMET, []) == (W.GRIDMET.terms, False)
          and "read 29 December 2026" in W.POWER.terms and "CC BY 4.0" in W.POWER.terms
          and "NASA POWER Data v10" in W.POWER.citation and "read 29 December 2026" in W.GRIDMET.terms)

    # ---- values that a provider may still change: the day they were fetched ----
    r = Run(web, fake, "gm_change.nc", KANSAS, "gridmet", W.STEP_DAILY, D(2025, 1, 1), D(2025, 1, 2))
    words = "provisional or early, and subject to change with its later updates. They do not say which days those " \
            "are. The values of this file were fetched on " + TODAY.isoformat() + "."
    check("gridMET: the file and its metadata say that the newest days may change, and the day the values were fetched",
          r.error is None and r.out["may_change"].endswith(words)
          and (attribute(r.out["path"], "values_that_may_change") or "").endswith(words)
          and "Values that may change." in W.metadata_parts(r.out)["description"]
          and words in W.metadata_parts(r.out)["description"], str(r.error or r.out.get("may_change")))
    r = Run(web, fake, "pw_change.nc", KANSAS, "power", W.STEP_DAILY, D(2025, 1, 1), D(2025, 1, 2))
    check("... and a source that says nothing of the kind has no such note",
          r.error is None and r.out["may_change"] == "" and attribute(r.out["path"], "values_that_may_change") is None
          and "Values that may change." not in W.metadata_parts(r.out)["description"], str(r.error))
    check("the catalog does not say that Metop-C runs to yesterday without saying when that was looked at",
          "yesterday" not in W.METOP_C.period and "when it was looked at in December 2026" in W.METOP_C.period, W.METOP_C.period)

    # ---- cancelling ----
    web.forget()
    fake.serve(web)
    keep = os.path.join(work, "cancel.nc")
    with open(keep, "wb") as f:
        f.write(b"an earlier file")
    seen = []

    def after_two():
        return len(web.requests) - start >= 2

    start = len(web.requests)
    r = Run(web, fake, "cancel.nc", KANSAS, "power", W.STEP_DAILY, D(2025, 1, 1), D(2025, 1, 31), cancelled=after_two)
    check("cancel: the run stops, asks nothing more, leaves nothing, and the earlier file is as it was",
          isinstance(r.error, W.Cancelled) and len(r.asked) == 2 and open(keep, "rb").read() == b"an earlier file"
          and leftovers() == [], "%r asked %d" % (r.error, len(r.asked)))
    web.forget()
    fake.serve(web)
    start = len(web.requests)
    r = Run(web, fake, "cancel.nc", KANSAS, "power", W.STEP_DAILY, D(2025, 1, 1), D(2025, 1, 31),
            cancelled=lambda: len(web.requests) - start >= 6)
    check("cancel: a cancel while the objects of NASA POWER's store are fetched stops the run and leaves nothing",
          isinstance(r.error, W.Cancelled) and 6 <= len(r.asked) <= 17 and open(keep, "rb").read() == b"an earlier file"
          and leftovers() == [], "%r asked %d" % (r.error, len(r.asked)))
    web.forget()
    web.fail("/s3/", "silence", seconds=4.0)
    fake.serve(web)
    began = time.time()
    flag = []
    r = Run(web, fake, "cancel2.nc", KANSAS, "power", W.STEP_DAILY, D(2025, 1, 1), D(2025, 1, 31),
            cancelled=lambda: time.time() - began > 0.6, service=W.Service(pause=0.02, retry_wait=0.1, timeout=30))
    check("cancel: a cancel during a request that gets no answer does not wait for the answer",
          isinstance(r.error, W.Cancelled) and time.time() - began < 3.5 and leftovers() == [], "%r after %.1f s" % (r.error, time.time() - began))

    check("stand-in: every request was one it knows", web.unanswered == [], str(web.unanswered[:3]))

web.close()

# ---------------------------------------------------------------------------
#  small things
# ---------------------------------------------------------------------------
check("words: a server's message is taken out of ERDDAP's form, NASA POWER's and a web page",
      W._said(b'Error {\n    code=404;\n    message="Not Found: nothing";\n}') == "Not Found: nothing"
      and W._said(b'{"header": "x", "messages": ["One.", "Two."]}') == "One. Two."
      and W._said(b'{"detail": [{"msg": "Input should be less"}]}') == "Input should be less"
      and W._said(b"<html><body><h1>Busy</h1></body></html>") == "Busy")
check("words: a time axis is read from its units",
      W._moments([16072], "days since 1980-12-31")[0] == datetime.datetime(2025, 1, 1)
      and W._moments([1104580800.0], "seconds since 1970-01-01T00:00:00Z")[0] == datetime.datetime(2005, 1, 1, 12)
      and W._moments([45656.0], "days since 1900-01-01 00:00:00")[0] == datetime.datetime(2025, 1, 1))
raises("words: and a time axis in units it does not know is refused", lambda: W._moments([1], "fortnights since 1900"), "time axis")
check("numbers: degrees in an address have six decimals at the most and no exponent",
      W._deg(1e-7) == "0" and W._deg(-0.0) == "0" and W._deg(14.8333333333) == "14.833333" and W._deg(143.0) == "143")

check("the guard: nothing tried to reach another computer", guard.attempts == [], str(guard.attempts[:3]))
shutil.rmtree(work, ignore_errors=True)
print("gridded_wind_test: %d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
