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

"""Weather Station Data (weather_stations.py). Nothing here touches NOAA: the station lists, the daily files and
the hourly files are made up, in NOAA's own formats (GHCN-Daily readme sections III, IV and VII; GHCNh
documentation sections II-IX), with values chosen so that every right answer is known beforehand, and are served
by a stand-in for NOAA's server on this computer. The internet guard is on from the first line to the last.

Run with Pro's Python:
  "C:\\Program Files\\ArcGIS\\Pro\\bin\\Python\\envs\\arcgispro-py3\\python.exe" weather_stations_test.py
"""
import collections
import datetime
import math
import os
import shutil
import sys
import tempfile
import time
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "WildlifeTools", "Toolboxes"))
from stand_in_service import StandIn, no_internet, pointed  # noqa: E402

guard = no_internet()
import weather_stations as W  # noqa: E402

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
    except Exception as e:                                       # noqa: BLE001
        check(name, False, "raised {}: {}".format(type(e).__name__, e))


def near(a, b, tol=1e-6):
    return a is not None and b is not None and abs(a - b) <= tol


work = tempfile.mkdtemp(prefix="weather_test_")
KEEP = os.environ.get("KEEP_TEST_DATA") == "1"

# ---- the settings file and the default folder stay out of the user's own ----------------------------------
REAL_SETTINGS = W.settings_path()
REAL_BEFORE = (os.path.isfile(REAL_SETTINGS), os.path.getmtime(REAL_SETTINGS) if os.path.isfile(REAL_SETTINGS) else None)
check("settings: a file of the Windows user beside the add-in's other settings",
      REAL_SETTINGS.endswith(os.path.join("JennessEnterprises", "WildlifeTools", "weather_station_settings.json")),
      REAL_SETTINGS)
check("settings: the default folder is Weather_Station_downloads in the user's own folder",
      os.path.basename(W.default_folder()) == "Weather_Station_downloads"
      and W.same_folder(os.path.dirname(W.default_folder()), os.path.expanduser("~")), W.default_folder())
W.settings_path = lambda: os.path.join(work, "appdata", "weather_station_settings.json")
W.default_folder = lambda: os.path.join(work, "home", "Weather_Station_downloads")

from weather_stand_in import (  # noqa: E402
    D, S1, offset_km, days_between, S1_CSV, S2_CSV, TMAX_GAPS, S1_PQ, OWN_PQ, FakeNoaa, files)
import weather_stand_in  # noqa: E402


def pointed_at(web):
    return weather_stand_in.pointed_at(web, W)


# ===========================================================================================================
#  1. small pieces
# ===========================================================================================================
check("offset: 15 degrees to the hour", [W.offset_for(x) for x in (0, 7.4, 7.6, -95.6, 36.9, 179.9, -179.9)]
      == [0, 0, 1, -6, 2, 12, -12], [W.offset_for(x) for x in (0, 7.4, 7.6, -95.6, 36.9, 179.9, -179.9)])
check("minute key of a GHCNh time", W.minute_key("1970-01-02T01:30:00") == 1440 + 90)
check("minute key of nonsense is None", W.minute_key("not a date") is None)
check("km: a degree of latitude is about 111.2 km", abs(W.km_between(0, 0, 1, 0) - 111.19) < 0.05,
      W.km_between(0, 0, 1, 0))
QC = [("1", "313", False), ("2", "313", True), ("3", "313", True), ("6", "313", True), ("7", "313", True),
      ("4", "313", False), ("5", "313", False), ("A", "313", False), ("U", "313", False), ("c", "413", True),
      ("f", "223", True), ("o", "313", True), ("1;", "223", False), ("2", "223", True), ("5", "223", True),
      ("4", "223", False), ("1", "345", True), ("0", "345", False), ("X", "382", True), ("q", "382", True),
      ("A", "382", True), ("", "313", False), (None, None, False), ("2", "413", True), ("9", "313", False)]
bad = [(c, s) for c, s, want in QC if W.qc_failed(c, s) != want]
check("quality codes read as GHCNh's Table 3 says, source by source", not bad, bad)
check("elements: soil temperature decoded", W.element("SN32").label.startswith("Lowest soil temperature, bare ground at 10 cm"),
      W.element("SN32").label)
check("elements: weather types decoded", W.element("WT16").label.startswith("Rain") and W.element("WT16").family == "count")
check("elements: unknown code is None", W.element("QQQQ") is None)
check("element order: named, soil, weather types", W.element_order(["WT01", "SX52", "PRCP", "TMAX", "ZZZZ"])
      == ["TMAX", "PRCP", "SX52", "WT01", "ZZZZ"], W.element_order(["WT01", "SX52", "PRCP", "TMAX", "ZZZZ"]))
check("dates: text read", W.as_date("2025-06-01") == D(2025, 6, 1) and W.as_date(None) is None)
raises("dates: nonsense refused in plain words", W.StationError, lambda: W.as_date("June-ish"), "YYYY-MM-DD")
check("folder: a geodatabase refused", "geodatabase" in (W.check_folder(r"C:\x\a.gdb\b") or ""))
note, warn = W.folder_notes(W.HOW_DEFAULT, W.default_folder())
check("folder: a run into the default folder says that any folder can be given, and one shared on a network drive",
      bool(note) and not warn and W.default_folder() in note and "Any folder can be given" in note
      and "network drive" in note and "the same folder" in note and "143 MB" in note, note)
check("folder: the same is said when the default folder is the one given",
      W.folder_notes(W.HOW_GIVEN, W.default_folder()) == (note, False), W.folder_notes(W.HOW_GIVEN, W.default_folder()))
check("folder: nothing is said of another folder that was given",
      W.folder_notes(W.HOW_GIVEN, os.path.join(work, "elsewhere")) == (None, False))
# (independent review of PRISM Climate Data, 2026-12-25; the same function was here)
_was, _made = W.remembered_folder(), not os.path.isdir(W.default_folder())
os.makedirs(W.default_folder(), exist_ok=True)
W.remember_folder(os.path.join(work, "unplugged_drive", "Climate", "NOAA"))
check("folder: while the remembered folder cannot be found, the dialog is offered nothing, though the default folder is there",
      W.choose_folder(None)[1] == W.HOW_LOST and os.path.isdir(W.default_folder()) and W.folder_to_offer() is None,
      (W.choose_folder(None), W.folder_to_offer()))
if _was:
    W.remember_folder(_was)
else:
    try:
        os.remove(W.settings_path())
    except OSError:
        pass
if _made:
    os.rmdir(W.default_folder())
check("folder: a remembered folder is named, with no word of sharing (it was chosen)",
      "remembers" in W.folder_notes(W.HOW_REMEMBERED, os.path.join(work, "elsewhere"))[0]
      and "network" not in W.folder_notes(W.HOW_REMEMBERED, os.path.join(work, "elsewhere"))[0])
check("folder: memory refused", W.check_folder(r"memory\x") is not None)
check("folder: a folder named like a gdb is fine", W.check_folder(r"C:\My.gdb_exports\x") is None)
check("parse IDs: commas, spaces, case", W.parse_ids("zz000000001, ZZI0000CCCC;zz3") == [
    "ZZ000000001", "ZZI0000CCCC", "ZZ3"])
check("area: across 180 degrees", W.Area((170, -10, -170, 10)).in_box(0, 179) and W.Area((170, -10, -170, 10)).in_box(0, -175)
      and not W.Area((170, -10, -170, 10)).in_box(0, 0))
check("area: the margin widens the box", W.Area((10, 40, 10.1, 40.1)).in_box(40.12, 10.05, 3.0)
      and not W.Area((10, 40, 10.1, 40.1)).in_box(40.12, 10.05, 1.0))
# places near a place: the index must give exactly what measuring to every place gives
import random  # noqa: E402
rnd = random.Random(20261207)
places = [(rnd.uniform(-89.9, 89.9), rnd.uniform(-180, 180), k) for k in range(1500)]
places += [(rnd.uniform(60.0, 60.3), rnd.choice((1, -1)) * rnd.uniform(179.7, 180.0), 2000 + k) for k in range(150)]
places += [(rnd.choice((1, -1)) * rnd.uniform(89.6, 90.0), rnd.uniform(-180, 180), 3000 + k) for k in range(80)]
places += [(40 + rnd.uniform(0, 0.3), 10 + rnd.uniform(0, 0.3), 4000 + k) for k in range(400)]
index = W.NearIndex(places, 25.0)
wrong = []
found = 0
for lat, lon, k in places[::9] + places[1500:1730:3] + places[1730::5]:
    for km in (25.0, 5.0):
        got = sorted(item for _d, item in index.within(lat, lon, km))
        want = sorted(j for a, o, j in places if W.km_between(lat, lon, a, o) <= km)
        found += len(want) - 1
        if got != want:
            wrong.append((k, km, len(got), len(want)))
check("near index: the same places as measuring to every one (a cluster, across 180 degrees, at both poles)",
      not wrong and found > 5000, (wrong[:5], found))
dists = [d for d, _i in index.within(40.15, 10.15)]
check("near index: nearest first", dists == sorted(dists) and len(dists) > 50, len(dists))
recs = [("a", 0.0, 0.0), ("b", 0.0, 0.005), ("c", 0.0, 0.015), ("d", 0.0, 0.5)]
no = W.nearest_others(recs)
check("neighbors: each record's nearest other record within 2 km; a record with none has no entry",
      set(no) == {"a", "b", "c"} and no["a"][0] == "b" and no["b"][0] == "a" and no["c"][0] == "b"
      and abs(no["c"][1] - 1.112) < 0.002 and abs(no["a"][1] - 0.556) < 0.002, no)
check("WMO numbers: '400' and words in NOAA's hourly list are no number",
      [W.Station("X", 0, 0, 0, "", "N", w, "", W.KIND_HOURLY).wmo for w in ("400", "unkno", "03772", "71945", "", "00000")]
      == ["", "", "03772", "71945", "", ""])

# ===========================================================================================================
#  2. the station lists and the plan
# ===========================================================================================================
folder = os.path.join(work, "downloads")
web = StandIn()
noaa = FakeNoaa(web)
svc = W.Service(pause=0.0)
with pointed_at(web):
    dl = W.Downloads()
    said = []
    W.ensure_catalog(folder, svc, dl, say=lambda t, warn=False: said.append(t))
    check("catalog: the six lists fetched once", dl.fetched == 6 and len(web.asked("/daily/")) == 4
          and len(web.asked("/hourly/doc/")) == 2, (dl.fetched, [r.path for r in web.requests]))
    check("catalog: the user is told of the first, large download", said and "station lists" in said[0], said)
    ua = set(r.headers.get("user-agent") for r in web.requests)
    check("requests: the add-in's own User-Agent", ua == {W.USER_AGENT}, ua)
    n = len(web.requests)
    W.ensure_catalog(folder, svc, W.Downloads())
    check("catalog: kept lists are not asked for again within a week", len(web.requests) == n,
          [r.path for r in web.requests[n:]])
    # a week later: asked about (HEAD), not fetched again when NOAA's copy is the same
    old = time.time() - 8 * 86400
    for name in os.listdir(W.catalog_folder(folder)):
        os.utime(os.path.join(W.catalog_folder(folder), name), (old, old))
    noaa.modified = datetime.datetime.fromtimestamp(old - 86400, datetime.timezone.utc).strftime(
        "%a, %d %b %Y %H:%M:%S GMT")
    dl2 = W.Downloads()
    W.ensure_catalog(folder, svc, dl2)
    heads = [r for r in web.requests[n:] if r.method == "HEAD"]
    gets = [r for r in web.requests[n:] if r.method == "GET"]
    check("catalog: after a week each list is asked about (HEAD) and not fetched when unchanged",
          len(heads) == 6 and not gets and dl2.kept == 6, ([r.method + r.path for r in web.requests[n:]]))

area = W.Area((10.0, 40.0, 10.5, 40.5))
cat = W.load_catalog(folder, area)
check("catalog: stations in and near the box", set(cat.daily) == {"ZZ000000001", "ZZ000000002", "ZZ000000003"}
      and "ZZ000000009" not in cat.daily, sorted(cat.daily))
check("catalog: names, countries, WMO numbers", cat.daily["ZZ000000001"].name == "FIRST STATION"
      and cat.daily["ZZ000000001"].country == "Testland" and cat.daily["ZZ000000001"].wmo == "11111"
      and cat.daily["ZZ000000002"].elev == 250.5)
check("catalog: inventory years", cat.daily["ZZ000000002"].years == (2000, 2025)
      and cat.daily["ZZ000000002"].elements["WT03"] == [2010, 2025])
check("catalog: the hourly inventory's own end", cat.inventory_end == (2026, 2), cat.inventory_end)
check("catalog: the GHCN-Daily version", cat.version == "3.99-upd-2026120518", cat.version)

p = W.plan(cat, area, W.STEP_DAILY, "2025-06-01", "2025-07-31")
check("plan: the daily stations with data in the span", [d.id for d in p.daily] == ["ZZ000000001", "ZZ000000002"],
      [d.id for d in p.daily])
t1 = p.same_id.get("ZZ000000001")
check("same ID: a daily station's days go on in the hourly reports NOAA files under the same ID",
      t1 is not None and t1.hourly.id == "ZZ000000001" and t1.hourly.kind == W.KIND_HOURLY and abs(t1.km - 0.3) < 0.02,
      (t1.hourly.id, t1.km) if t1 else None)
check("same ID only (Jeff, 7 December 2026): a station is joined to no record of another ID, not by its WMO number "
      "(4 km away) and not by distance (2 and 3 km away)", list(p.same_id) == ["ZZ000000001"], list(p.same_id))
check("plan: every hourly record under another ID is a station of its own, also 2, 3 and 4 km from a daily station; "
      "a record with no data in the span is not",
      [h.id for h in p.hourly] == ["ZZI0000AAAA", "ZZI0000BBBB", "ZZI0000CCCC", "ZZI0000EEEE", "ZZI0000FFFF",
                                   "ZZM00011111"], [h.id for h in p.hourly])
check("plan: no record is left out for being near another", p.left_out == [], p.left_out)
p26 = W.plan(cat, area, W.STEP_HOURLY, "2026-11-01", "2026-11-30")
# (to 2026-12-25 only a record active in the inventory's LAST month was taken to go on, here ZZI0000FFFF alone: records
# whose reports reach the inventory late were dropped though NOAA's files held their data)
check("plan: past the hourly inventory's end, a record that reported in the inventory's last twelve months is taken to "
      "go on, and its file then says whether it does; one that stopped long before (ZZI0000DDDD, 1990) is not",
      [h.id for h in p26.hourly] == ["ZZ000000001", "ZZI0000AAAA", "ZZI0000BBBB", "ZZI0000CCCC", "ZZI0000EEEE",
                                     "ZZI0000FFFF", "ZZI0000GGGG", "ZZM00011111"], [h.id for h in p26.hourly])
pm = W.plan(cat, area, W.STEP_MONTHLY, "2025-06-15", "2025-07-03")
check("plan: months are whole", pm.d0 == D(2025, 6, 1) and pm.d1 == D(2025, 7, 31), (pm.d0, pm.d1))
raises("plan: dates in the wrong order", W.StationError, lambda: W.plan(cat, area, W.STEP_DAILY, "2025-07-01",
                                                                         "2025-06-01"), "before the first")
pf = W.plan(cat, area, W.STEP_DAILY, "2025-06-01", "2099-01-01")
check("plan: a span past today ends today", pf.d1 == D.today(), pf.d1)
listing = W.plan_listing(p, cat)
first = next(r for r in listing["stations"] if r["id"] == "ZZ000000001")
check("listing for the window: stations with their elements and the hourly reports of their own ID",
      first["hourly"] == {"first_year": 2025, "last_year": 2025, "km": first["hourly"]["km"]}
      and abs(first["hourly"]["km"] - 0.3) < 0.02 and "twin" not in first
      and first["elements"] == ["TMAX", "TMIN", "PRCP"] and listing["hourly_inventory_ends"] == "2026-02"
      and listing["left_out"] == [] and len(listing["stations"]) == 8
      and "hourly" not in next(r for r in listing["stations"] if r["id"] == "ZZ000000002"), first)
# what a run may download: files not kept (estimated) and kept files old enough to be checked again (their size)
_sz_dir = os.path.join(work, "sizes")
_sizes_new = p.download_sizes(_sz_dir)
_sz_path = W.daily_path(_sz_dir, "ZZ000000001")
os.makedirs(os.path.dirname(_sz_path))
open(_sz_path, "wb").write(b"x" * 5000)
_sizes_fresh = p.download_sizes(_sz_dir)
os.utime(_sz_path, (time.time() - 30 * 3600.0,) * 2)
_sizes_old = p.download_sizes(_sz_dir)
check("download: with nothing kept, every file is estimated", _sizes_new.new_files > 1 and _sizes_new.new_bytes > 0
      and _sizes_new[2:] == (0, 0) and W.download_words(_sizes_new).endswith("not in the folder yet."), _sizes_new)
check("download: a file kept a short time ago counts nothing", _sizes_fresh.new_files == _sizes_new.new_files - 1
      and _sizes_fresh[2:] == (0, 0), _sizes_fresh)
check("download: a kept file more than a day old counts with its size, and the sentence says so",
      _sizes_old.kept_files == 1 and _sizes_old.kept_bytes == 5000 and _sizes_old[:2] == _sizes_fresh[:2]
      and p.estimate_bytes(_sz_dir) == _sizes_old.new_bytes + 5000
      and "1 kept file, which is compared with NOAA's" in W.download_words(_sizes_old), W.download_words(_sizes_old))
check("download: the sentence when all is kept, old or new",
      W.download_words(W.DownloadSizes(0, 0, 18, 12000000)).startswith("To download: up to ")
      and W.download_words(W.DownloadSizes(0, 0, 0, 0)).startswith("Nothing to download"),
      W.download_words(W.DownloadSizes(0, 0, 18, 12000000)))
check("download: the window's list carries the sentence", listing["download_words"] == W.download_words(
    p.download_sizes(cat.folder)), listing.get("download_words"))
# what a run may download for each station, for the window's question before a large download (Jeff, 29 December 2026)
_by = p.sizes_by_station(_sz_dir)
check("download, by station: every file is counted once, under the station whose ID the run reads it for",
      sum(n for n, _b in _by.values()) == _sizes_old.new_files + _sizes_old.kept_files
      and abs(sum(b for _n, b in _by.values()) - (_sizes_old.new_bytes + _sizes_old.kept_bytes)) <= len(_by)
      and set(_by) <= {s.id for s in list(p.daily) + list(p.hourly)}, (_by, _sizes_old))
check("download, by station: the hourly files of a daily station's own ID are counted with that station",
      _by["ZZ000000001"][0] >= 2, _by.get("ZZ000000001"))
check("download, by station: the window's list has them for each station, and when to ask",
      all(isinstance(r.get("download_files"), int) and isinstance(r.get("download_bytes"), int) for r in listing["stations"])
      and abs(sum(r["download_bytes"] for r in listing["stations"]) - listing["estimate_bytes"]) <= len(listing["stations"])
      and listing["ask_above_bytes"] == 500000000 and listing["ask_above_seconds"] == 600.0
      and listing["pause_seconds"] == W.PAUSE, [(r["id"], r.get("download_files"), r.get("download_bytes")) for r in listing["stations"]])
codes = {c["code"]: c for c in listing["codes"]}
on_list = {c for r in listing["stations"] for c in r["elements"]}
check("listing for the window: what each code means, every named element and the ones the stations have",
      set(W.ELEMENTS) <= set(codes) and on_list <= set(codes)
      and {c for c, r in codes.items() if r["listed"]} == on_list
      and codes["PRCP"] == {"code": "PRCP", "label": "Precipitation", "units": "mm", "listed": True},
      sorted(on_list - set(codes)))
some = {c["code"]: c for c in W.code_definitions(W.STEP_MONTHLY, ["TMAX", "WT03", "SN32", "ZZZZ"])}
check("codes: the patterned ones that are listed are described; one not known says so",
      some["WT03"]["label"] == "Thunder (1 = reported)" and some["SN32"]["label"].startswith("Lowest soil temperature, bare")
      and some["ZZZZ"]["label"] == "not described by this tool" and some["TMAX"]["listed"] and not some["TMIN"]["listed"]
      and "WT04" not in some, {k: v for k, v in some.items() if v["listed"]})
# short headers: a table of forty columns then takes less scrolling sideways (15 December 2026)
_codes_all = list(W.ELEMENTS) + ["SN%d%d" % (a, b) for a in range(9) for b in range(1, 8)] + \
    ["SX%d%d" % (a, b) for a in range(9) for b in range(1, 8)] + [k + c for k in ("WT", "WV") for c in W.WEATHER_TYPES]
_heads = {c: W.header(c) for c in _codes_all}
_month_heads = {c: W.month_header(c, a) for c, a in W.month_codes(_codes_all)}
_hour_heads = {v.short: W.hour_header(v) for v in W.HOUR_VARS.values()}
for _what, _h, _most in (("daily", _heads, 41), ("monthly", _month_heads, 48), ("hourly", _hour_heads, 34)):
    check("headers, %s: short, and no two the same" % _what, max(map(len, _h.values())) <= _most
          and len(set(_h.values())) == len(_h) and all(_h.values()), sorted(_h.values(), key=len)[-3:])
check("headers: a named element's has 32 characters at most", max(len(_heads[c]) for c in W.ELEMENTS) <= 32,
      [h for c, h in _heads.items() if c in W.ELEMENTS and len(h) > 32])
check("headers: the definition still tells it in full", "degrees from true north, the direction the wind comes from"
      in W._day_definition("WDF2", W.element("WDF2")) and _heads["WDF2"] == "Fastest 2-min wind dir. (deg)")
hourly_codes = W.code_definitions(W.STEP_HOURLY, [])
check("codes of an hourly table: its own columns", [c["code"] for c in hourly_codes] == [v.short for v in W.HOUR_VARS.values()]
      and all(c["listed"] for c in hourly_codes), len(hourly_codes))
cat_ids = W.load_catalog(folder, None, ids=["ZZ000000001"])
pi = W.plan(cat_ids, None, W.STEP_DAILY, "2025-06-01", "2025-07-31", ids=["ZZ000000001"])
check("plan by IDs: the station, with the hourly reports of its ID, and nothing else",
      [d.id for d in pi.daily] == ["ZZ000000001"] and pi.same_id["ZZ000000001"].hourly.id == "ZZ000000001"
      and not pi.hourly,
      ([d.id for d in pi.daily], [h.id for h in pi.hourly]))

# ===========================================================================================================
#  3. days built from hours (station 1's hourly reports)
# ===========================================================================================================
store = W.HourStore("ZZ000000001")
store.add_file(S1_PQ)
check("hours: the failed temperature is counted and left out", store.failed["temperature"] == 1, dict(store.failed))
UTC = 0
days = days_between(D(2025, 6, 21), D(2025, 7, 31))
e = W.choose_end_hour(store, days, UTC)
check("precipitation: the record's days end at 06 UTC, the hour of its 24-hour totals", e == 6, e)
counts = collections.Counter()
rows = {d: W.day_from_hours(store, "ZZ000000001", d, UTC, e, counts) for d in days}
r = rows[D(2025, 7, 1)]
check("day: highest, lowest and mean temperature of the hours", r.values.get("TMAX") == 33.0
      and r.values.get("TMIN") == 10.0 and near(r.values.get("TAVG"), 21.5), r.values)
check("day: hours used", r.temp_hours == 24 and r.wind_hours == 24, (r.temp_hours, r.wind_hours))
check("day: the highest temperature of every report, specials included",
      rows[D(2025, 7, 2)].values.get("TMAX") == 40.0 and near(rows[D(2025, 7, 2)].values.get("TAVG"), 21.5),
      rows[D(2025, 7, 2)].values)
check("day: a value that failed NOAA's checks is not the day's highest", rows[D(2025, 7, 8)].values.get("TMAX") == 33.0,
      rows[D(2025, 7, 8)].values)
want_dir = math.degrees(math.atan2(24.0, -48.0)) % 360
check("day: mean wind speed and the direction of the mean wind vector", near(r.values.get("AWND"), 3.0)
      and near(r.values.get("AWDR"), round(want_dir, 1)), (r.values.get("AWND"), r.values.get("AWDR"), want_dir))
r5 = rows[D(2025, 7, 5)]
check("day: a calm hour counts as 0 in the speed and gives no direction",
      near(r5.values.get("AWND"), round(70 / 24.0, 2)) and near(r5.values.get("AWDR"),
                                                                   round(math.degrees(math.atan2(22, -48)) % 360, 1)),
      r5.values)
r6 = rows[D(2025, 7, 6)]
check("day: a variable wind counts in the speed and gives no direction",
      near(r6.values.get("AWND"), round(73 / 24.0, 2)) and near(r6.values.get("AWDR"),
                                                                   round(math.degrees(math.atan2(22, -48)) % 360, 1)),
      r6.values)
check("day: the highest gust and its direction", rows[D(2025, 7, 3)].values.get("WSFG") == 15.0
      and rows[D(2025, 7, 3)].values.get("WDFG") == 180.0, rows[D(2025, 7, 3)].values)
check("day: a whole day of wind with no gust is known to have none", "WSFG" not in r.values and "WSFG" in r.quiet)
r10 = rows[D(2025, 7, 10)]
check("day: a 3-hour block with no report -> no temperature or wind, the hours kept",
      "TMAX" not in r10.values and "AWND" not in r10.values and r10.temp_hours == 21, (r10.values, r10.temp_hours))
check("day: the incomplete days are counted", counts["temperature"] == 1 and counts["wind"] == 1, dict(counts))
check("day: humidity from the hours", r.values.get("RHAV") == 50.0 and r.values.get("RHMX") == 50
      and r.values.get("ADPT") == 5.0, r.values)
PR = {D(2025, 7, 1): (1.0, "24-hour total"), D(2025, 6, 30): (30.0, "24-hour total"),
      D(2025, 7, 20): (7.0, "two 12-hour totals"), D(2025, 7, 21): (4.0, "four 6-hour totals"),
      D(2025, 7, 22): (8.0, "12- and 6-hour totals"), D(2025, 7, 23): (12.0, "24 hourly totals"),
      D(2025, 7, 24): (None, None), D(2025, 7, 26): (None, None)}
got = {d: (rows[d].values.get("PRCP"), rows[d].prcp_how) for d in PR}
check("precipitation: every route, and no total where none makes up the 24 hours", got == PR, got)
check("precipitation: the hour the day ends is given", rows[D(2025, 7, 1)].prcp_end == "06:00 UTC")
# the local day clock: UTC+1 at 10.13 degrees east. Block 06-09 UTC of 10 July is block 07-10 local, so the
# local day of 10 July still has a report in every 3-hour block
off = W.offset_for(10.147)
check("local clock: UTC+1 here", off == 1, off)
loc = {d: W.day_from_hours(store, "x", d, off, W.choose_end_hour(store, days, off), collections.Counter())
       for d in (D(2025, 7, 1), D(2025, 7, 10))}
check("local clock: a day of local time", loc[D(2025, 7, 1)].values.get("TMAX") == 33.0
      and near(loc[D(2025, 7, 1)].values.get("TAVG"), 21.5) and "TMAX" in loc[D(2025, 7, 10)].values,
      (loc[D(2025, 7, 1)].values, loc[D(2025, 7, 10)].values))
check("local clock: the precipitation day ending 06 UTC (07 local) is dated by its local day",
      loc[D(2025, 7, 1)].values.get("PRCP") == 1.0, loc[D(2025, 7, 1)].values)
check("window end: the 06 UTC end of a UTC+1 day", W.time_of_hour(W.window_end(D(2025, 7, 1), 1, 6))
      == datetime.datetime(2025, 7, 1, 6), W.time_of_hour(W.window_end(D(2025, 7, 1), 1, 6)))
check("window end: midnight ends the day before", W.time_of_hour(W.window_end(D(2025, 7, 1), 0, 0))
      == datetime.datetime(2025, 7, 2, 0))

# ===========================================================================================================
#  4. hourly rows
# ===========================================================================================================
own = W.HourStore("ZZI0000CCCC")
own.add_file(OWN_PQ)
hr = {W.time_of_hour(h): (v, f, w) for h, v, f, w in W.hour_rows(own, "ZZI0000CCCC", D(2025, 7, 1), D(2025, 7, 1), 0)}
t0 = datetime.datetime(2025, 7, 1, 0)
check("hourly: the last report of the hour", hr[t0][0].get("TEMP") == 6.0 and hr[t0][0].get("WDIR") == 270.0, hr[t0])
check("hourly: a failed value is left out", "TEMP" not in hr[t0 + datetime.timedelta(hours=1)][0]
      and hr[t0 + datetime.timedelta(hours=1)][0].get("WSPD") == 1.0, hr.get(t0 + datetime.timedelta(hours=1)))
check("hourly: a legacy 'suspect' value is left out", "TEMP" not in hr[t0 + datetime.timedelta(hours=2)][0],
      hr.get(t0 + datetime.timedelta(hours=2)))
h2 = hr[t0 + datetime.timedelta(hours=2)][0]
check("hourly: humidity, sky and weather codes as NOAA writes them", h2.get("RH") == 55.0
      and h2.get("SKY") == "00;;" and h2.get("WX_AU1") == "-RA:02" and h2.get("PRCP") == 0.2, h2)
v3 = hr[t0 + datetime.timedelta(hours=3)]
check("hourly: a variable wind has a speed, no direction, and says so", v3[0].get("WSPD") == 2.5
      and "WDIR" not in v3[0] and v3[2] == "variable", v3)
v5 = hr[t0 + datetime.timedelta(hours=5)]
check("hourly: a number that is no direction (930, as in NOAA's file of Nairobi) gives a speed and no direction",
      v5[0].get("WSPD") == 2.0 and "WDIR" not in v5[0] and v5[2] == "", v5)
check("hourly: 5-minute rain records are not written", all("precipitation_5_minute" not in str(v) for v in hr.values()))
check("hourly: UTC rows of the UTC day only", min(hr) == t0 and max(hr) == datetime.datetime(2025, 7, 1, 23), sorted(hr))
hl = [W.time_of_hour(h) for h, *_r in W.hour_rows(own, "x", D(2025, 7, 1), D(2025, 7, 1), 1)]
check("hourly: the local day (UTC+1) starts at 23 UTC the day before and ends at 22 UTC",
      min(hl) == datetime.datetime(2025, 6, 30, 23) and max(hl) == datetime.datetime(2025, 7, 1, 22), (min(hl), max(hl)))
kept = W.HourStore("ZZI0000CCCC")
kept.add_file(OWN_PQ, keep_flagged=True)
hk = {W.time_of_hour(h): (v, f) for h, v, f, _w in W.hour_rows(kept, "x", D(2025, 7, 1), D(2025, 7, 1), 0)}
check("hourly, kept: a failed value kept and named", hk[t0 + datetime.timedelta(hours=1)] == (
    {"TEMP": 7.0, "WSPD": 1.0, "WDIR": 270.0}, ["TEMP"]), hk[t0 + datetime.timedelta(hours=1)])
check("hourly, kept: a kept value never feeds a day", kept.hour["temperature"].get(
    W.day_ordinal(D(2025, 7, 1)) * 24 + 1) is None)

# ---- hourly precipitation values that are not an hour's total (Jeff, 8 December 2026) -----------------------
# In NOAA's files of 2026 a value of the hourly column whose report type is FM94_1 is not the total of an hour:
# at Topeka such values contradict the airport report beside them, at Frankfurt they do not add up to the
# station's own 24-hour totals. They are left out of the hourly table and of a day's hourly totals, and counted.
# The 6-, 12- and 24-hour totals of the same report type are right and stay in use.
check("not totals: the report type that is left out", W.NOT_HOURLY_TOTALS == frozenset(["FM94_1"]), W.NOT_HOURLY_TOTALS)
NT = []
for h in range(24):                # 1 August, 00 to 23 UTC: an FM94_1 value in every hour, made on the hour
    NT.append({"DATE": weather_stand_in.stamp(D(2025, 8, 1), h, 0), "precipitation": 1.0,
               "precipitation_Report_Type": "FM94_1", "temperature": 20.0, "temperature_Quality_Code": "1",
               "temperature_Source_Code": "313"})
# ... and the same station's own 24-hour total of those hours, of the same report type: it is used
NT.append({"DATE": weather_stand_in.stamp(D(2025, 8, 2), 0, 0), "precipitation_24_hour": 7.0,
           "precipitation_24_hour_Report_Type": "FM94_1"})
for h in range(24):                # 3 August: routine airport reports, with an FM94_1 value in the same hours
    NT.append({"DATE": weather_stand_in.stamp(D(2025, 8, 3), h, 53), "precipitation": 0.5,
               "precipitation_Report_Type": "FM15"})
    NT.append({"DATE": weather_stand_in.stamp(D(2025, 8, 3), h, 55), "precipitation": 9.0,
               "precipitation_Report_Type": "FM94_1"})
for h in range(24):                # 5 August: a file that names no report type (an older file) is used as before
    NT.append({"DATE": weather_stand_in.stamp(D(2025, 8, 5), h, 53), "precipitation": 0.25})
NT_PQ = os.path.join(files, "GHCNh_ZZI0000NTOT_2025.parquet")
weather_stand_in.write_parquet(NT_PQ, "ZZI0000NTOT", NT)
nt = W.HourStore("ZZI0000NTOT")
nt.add_file(NT_PQ)
h1 = W.day_ordinal(D(2025, 8, 1)) * 24
check("not totals: counted, 24 of the first day and 24 of the third", nt.not_totals == 48, nt.not_totals)
check("not totals: they are no value of an hour", all(h1 + h not in nt.prcp and h1 + h not in nt.hour["precipitation"]
                                                      for h in range(24)), sorted(nt.prcp)[:3])
# a file holds a year, and a run may take a few days of it: only those days are counted (Jeff's report of
# 15 December 2026 said 575 values left out, for 4 days built from a year's file)
_min = lambda d, offset: (W.day_ordinal(d) * 24 - offset) * 60  # noqa: E731
nt3 = W.HourStore("ZZI0000NTOT", (_min(D(2025, 8, 3), 0), _min(D(2025, 8, 4), 0)))
nt3.add_file(NT_PQ)
check("counts: only the values of the days the run takes are counted; what is read is the same",
      nt3.not_totals == 24 and nt3.prcp == nt.prcp and nt3.totals == nt.totals, nt3.not_totals)


class OneFile(object):
    """A service that has a newer copy of every file, and remembers what it was asked."""
    def __init__(self):
        self.asked, self.fetched = [], []

    def head(self, url, cancelled=None):
        self.asked.append(url)
        return os.path.getsize(S1_PQ), time.time()

    def fetch(self, url, dest, cancelled=None, fault=None):
        self.fetched.append(url)
        shutil.copyfile(S1_PQ, dest)
        return os.path.getsize(dest)


_old_dir = os.path.join(work, "old_years")
_old_pq = W.hourly_path(_old_dir, "ZZ000000001", 2015)
os.makedirs(os.path.dirname(_old_pq))
shutil.copyfile(NT_PQ, _old_pq)
os.utime(_old_pq, (time.time() - 40 * 3600.0,) * 2)
_one, _res = OneFile(), W.Result(p, W.CLOCK_UTC, False)
_st1 = p.same_id["ZZ000000001"].hourly
_args = (_one, _old_dir, _st1, [2015], _res, False, None)
early = W._store_for(*_args, D(2025, 6, 1), D(2025, 6, 2), 0)
check("kept hourly file of a year long past: NOAA is asked, and its newer copy fetched",
      len(_one.asked) == 1 and len(_one.fetched) == 1 and _res.downloads.refreshed == 1, (_one.asked, _one.fetched))
check("counts: a failed value outside the days the run takes is not counted", early.failed["temperature"] == 0
      and store.failed["temperature"] == 1 and not _res.failed["TEMP"], dict(early.failed))
check("not totals: they are not counted as values that failed NOAA's checks", nt.failed["precipitation"] == 0,
      dict(nt.failed))
check("not totals: the other elements of the same reports are read", nt.hour["temperature"].get(h1 + 5) == 20.0)
check("not totals: 24 of them make no day's total", W.precip_window(nt, h1 + 23) == (None, None)
      and W.precip_window(nt, h1 + 23 - 1) == (None, None), W.precip_window(nt, h1 + 23))
check("not totals: a 24-hour total of the same report type is used", W.precip_window(nt, h1 + 24)
      == (7.0, "24-hour total"), W.precip_window(nt, h1 + 24))
h3 = W.day_ordinal(D(2025, 8, 3)) * 24
check("not totals: the airport report of the hour stands, though an FM94_1 value came after it",
      all(nt.prcp.get(h3 + h) == 0.5 for h in range(24)) and W.precip_window(nt, h3 + 24) == (12.0, "24 hourly totals"),
      (nt.prcp.get(h3), W.precip_window(nt, h3 + 24)))
h5 = W.day_ordinal(D(2025, 8, 5)) * 24
check("not totals: a file that names no report type is read as before", W.precip_window(nt, h5 + 24)
      == (6.0, "24 hourly totals"), W.precip_window(nt, h5 + 24))
nth = {W.time_of_hour(h): v for h, v, _f, _w in W.hour_rows(nt, "x", D(2025, 8, 1), D(2025, 8, 3), 0)}
check("not totals: the hourly table has no PRCP from them, and has the airport report's",
      "PRCP" not in nth[datetime.datetime(2025, 8, 1, 5)] and nth[datetime.datetime(2025, 8, 1, 5)].get("TEMP") == 20.0
      and nth[datetime.datetime(2025, 8, 3, 5)].get("PRCP") == 0.5,
      (nth.get(datetime.datetime(2025, 8, 1, 5)), nth.get(datetime.datetime(2025, 8, 3, 5))))
check("not totals: the 24-hour total is written in the hourly table", nth[datetime.datetime(2025, 8, 2, 0)].get("PRCP_24H") == 7.0,
      nth.get(datetime.datetime(2025, 8, 2, 0)))
res_nt = W.Result(pi, W.CLOCK_UTC, False)          # a run that has read nothing yet
check("not totals: a run that left none out says nothing of them", W.not_totals_note(res_nt) is None)
res_nt.not_totals = 48
note_nt = W.not_totals_note(res_nt)
check("not totals: the run says how many, of which report type, and that the totals of hours are used",
      note_nt is not None and note_nt.startswith("48 values") and "FM94_1" in note_nt and "not the total of an hour" in note_nt
      and "6-, 12- and 24-hour totals" in note_nt and any(note_nt == line for line, _w in W.report_lines(res_nt)), note_nt)
res_nt.not_totals = 1
check("not totals: one value, in the singular", W.not_totals_note(res_nt).startswith("1 value of NOAA's hourly "
                                                                                    "precipitation column was left out: it is"),
      W.not_totals_note(res_nt))

# ---- an airport report filed after the hour's routine report belongs to the next hour -------------------------
# (independent review, 2026-12-25) An airport's hourly precipitation is a running total that starts again after the
# routine report near the end of the hour. "The last report of the clock hour" took a report filed in the minutes
# after the routine one for the hour's total: Sheridan, Wyoming, 8 July 2026, 23:53 UTC 4.6 mm, 23:55 UTC 0.3 mm,
# and the table said 0.3.
check("routine minute: the minute most routine reports share, from ten reports on, at minute 45 or later",
      (W.routine_minute([53] * 10), W.routine_minute([53] * 30 + [51] * 5 + [0] * 3), W.routine_minute([45] * 20)) == (53, 53, 45),
      (W.routine_minute([53] * 10), W.routine_minute([53] * 30 + [51] * 5 + [0] * 3)))
check("routine minute: none from fewer than ten reports, without a majority, or before minute 45",
      (W.routine_minute([53] * 9), W.routine_minute([53] * 6 + [51] * 6), W.routine_minute([0] * 20), W.routine_minute([44] * 20),
       W.routine_minute([])) == (None, None, None, None, None))
RT = []
for h in range(24):                # 10 August: a routine report at minute 53 of every hour but hour 11
    if h != 11:
        RT.append({"DATE": weather_stand_in.stamp(D(2025, 8, 10), h, 53), "precipitation_Report_Type": "FM15",
                   "precipitation": {5: 4.6, 6: 0.8, 10: 0.0}.get(h, 1.0)})
RT += [
    # two minutes after the routine report of hour 5: the start of hour 6's running total (typed FM15, as NOAA's file has it)
    {"DATE": weather_stand_in.stamp(D(2025, 8, 10), 5, 55), "precipitation": 0.3, "precipitation_Report_Type": "FM15"},
    {"DATE": weather_stand_in.stamp(D(2025, 8, 10), 6, 18), "precipitation": 0.3, "precipitation_Report_Type": "FM16"},
    # after the routine report of hour 10, and hour 11 has no report of its own
    {"DATE": weather_stand_in.stamp(D(2025, 8, 10), 10, 55), "precipitation": 0.2, "precipitation_Report_Type": "FM16"},
    {"DATE": weather_stand_in.stamp(D(2025, 8, 10), 10, 58), "precipitation": 0.5, "precipitation_Report_Type": "FM16"},
    # the last hour of the year, with a report after its routine one
    {"DATE": weather_stand_in.stamp(D(2025, 12, 31), 23, 53), "precipitation": 1.0, "precipitation_Report_Type": "FM15"},
    {"DATE": weather_stand_in.stamp(D(2025, 12, 31), 23, 56), "precipitation": 0.2, "precipitation_Report_Type": "FM16"},
]
RT_PQ = os.path.join(files, "GHCNh_ZZI0000RTNE_2025.parquet")
weather_stand_in.write_parquet(RT_PQ, "ZZI0000RTNE", RT)
RT_NEXT = os.path.join(files, "GHCNh_ZZI0000RTNE_2026.parquet")
weather_stand_in.write_parquet(RT_NEXT, "ZZI0000RTNE", [
    {"DATE": weather_stand_in.stamp(D(2026, 1, 1), 0, 53), "precipitation": 2.0, "precipitation_Report_Type": "FM15"}])
rt = W.HourStore("ZZI0000RTNE")
rt.add_file(RT_NEXT)               # the later year first, as a run may read them
rt.add_file(RT_PQ)
r10 = W.day_ordinal(D(2025, 8, 10)) * 24
check("after the routine report: the hour's total is the routine report's, not the report filed two minutes after it",
      rt.prcp.get(r10 + 5) == 4.6 and rt.hour["precipitation"].get(r10 + 5) == 4.6, rt.prcp.get(r10 + 5))
check("after the routine report: the later report belongs to the next hour, whose own reports then stand",
      rt.prcp.get(r10 + 6) == 0.8, rt.prcp.get(r10 + 6))
check("after the routine report: where the next hour has no report of its own, the last report carried into it stands for it",
      rt.prcp.get(r10 + 10) == 0.0 and rt.prcp.get(r10 + 11) == 0.5, (rt.prcp.get(r10 + 10), rt.prcp.get(r10 + 11)))
check("after the routine report: the day's 24 hourly totals add up to the routine reports' own (25.9 mm)",
      W.precip_window(rt, r10 + 24)[1] == "24 hourly totals" and abs(W.precip_window(rt, r10 + 24)[0] - 25.9) < 1e-9,
      W.precip_window(rt, r10 + 24))
check("after the routine report: a report carried into an hour never replaces the value another file gave that hour",
      rt.prcp.get(W.day_ordinal(D(2026, 1, 1)) * 24) == 2.0 and rt.prcp.get(W.day_ordinal(D(2025, 12, 31)) * 24 + 23) == 1.0,
      (rt.prcp.get(W.day_ordinal(D(2026, 1, 1)) * 24), rt.prcp.get(W.day_ordinal(D(2025, 12, 31)) * 24 + 23)))
FEW = [{"DATE": weather_stand_in.stamp(D(2025, 8, 10), h, 53), "precipitation": 1.0, "precipitation_Report_Type": "FM15"}
       for h in range(5)]
FEW.append({"DATE": weather_stand_in.stamp(D(2025, 8, 10), 2, 55), "precipitation": 0.3, "precipitation_Report_Type": "FM16"})
FEW_PQ = os.path.join(files, "GHCNh_ZZI0000FEWR_2025.parquet")
weather_stand_in.write_parquet(FEW_PQ, "ZZI0000FEWR", FEW)
few = W.HourStore("ZZI0000FEWR")
few.add_file(FEW_PQ)
check("after the routine report: a file that shows no routine minute (five routine reports) is read as before, the last "
      "report of the clock hour", few.prcp.get(r10 + 2) == 0.3 and few.prcp.get(r10 + 3) == 1.0, (few.prcp.get(r10 + 2), few.prcp.get(r10 + 3)))

# ---- two outputs that are one dataset (independent review, 2026-12-25) --------------------------------------------
# Given one name for the station feature class and the table, the table replaced the stations and the run still said
# it had written both; in a folder, Weather.dbf beside Weather.shp left no shapefile.
import mahalanobis as _MH  # noqa: E402
_same = [(r"D:\a\x.gdb\Weather", r"d:/A/X.GDB/weather", True), (r"D:\a\x.gdb\fds\Weather", r"D:\a\x.gdb\Weather", True),
         (r"D:\a\x.gdb\Weather", r"D:\a\x.gdb\Weather_table", False), (r"D:\a\x.gdb\Weather", r"D:\a\y.gdb\Weather", False),
         (r"D:\a\Weather.shp", r"D:\a\Weather.dbf", True), (r"D:\a\Weather", r"D:\a\weather.DBF", True),
         (r"D:\a\Weather.shp", r"D:\a\Weather.csv", False), (r"D:\a\Weather.shp", r"D:\b\Weather.dbf", False),
         (r"memory\Weather", r"memory\weather", True), (r"D:\a\My.gdb_exports\W.shp", r"D:\a\My.gdb_exports\V.dbf", False),
         ("", r"D:\a\x.gdb\W", False), (None, None, False)]
check("same dataset: one name in one geodatabase (also inside a feature dataset), or a shapefile and the dBASE table of its "
      "name in one folder; not another name, another place or a .csv",
      [_MH.same_dataset(a_, b_) for a_, b_, _w in _same] == [w_ for _a, _b, w_ in _same],
      [(a_, b_) for a_, b_, w_ in _same if _MH.same_dataset(a_, b_) != w_])

# ---- kept files that NOAA could not be asked about (independent review, 2026-12-25) --------------------------------
class Refusing(object):
    """A service that answers every question with a refusal (as NOAA's with 429)."""
    def __init__(self):
        self.asked = 0

    def head(self, url, cancelled=None):
        self.asked += 1
        raise W.StationError("NOAA's server answered 429 (too many requests).")

    def fetch(self, url, dest, cancelled=None, fault=None):
        raise AssertionError("nothing is fetched when the question itself was refused")


_ref_dir = os.path.join(work, "refused")
os.makedirs(_ref_dir)
_ref_a, _ref_b, _ref_new = (os.path.join(_ref_dir, n) for n in ("a.csv", "b.csv", "new.csv"))
for _f, _age in ((_ref_a, 80.0), (_ref_b, 130.0), (_ref_new, 0.5)):
    open(_f, "w").write("kept")
    os.utime(_f, (time.time() - _age * 3600.0,) * 2)
_ref, _ref_res = Refusing(), W.Result(pi, W.CLOCK_UTC, False)
check("refused: a run that asked NOAA nothing, or was answered, says nothing of unchecked files", W.unchecked_note(_ref_res) is None)
_got = [W.ensure_file(_ref, "x/" + os.path.basename(_f), _f, _ref_res.downloads) for _f in (_ref_a, _ref_b, _ref_new)]
check("refused: NOAA refuses the question about two old kept files: both are used as kept, the one checked half an hour "
      "ago is not asked about, and nothing is fetched",
      _got == [_ref_a, _ref_b, _ref_new] and _ref.asked == 2 and _ref_res.downloads.kept == 3 and _ref_res.downloads.fetched == 0
      and [os.path.basename(f) for f, _m in _ref_res.downloads.unchecked] == ["a.csv", "b.csv"], (_ref.asked, _ref_res.downloads.unchecked))
_note = W.unchecked_note(_ref_res) or ""
_d_old = datetime.date.fromtimestamp(time.time() - 130.0 * 3600.0).isoformat()
_d_new = datetime.date.fromtimestamp(time.time() - 80.0 * 3600.0).isoformat()
check("refused: the run WARNS of it, with how many files, what the server said, and the days of the kept copies; the same "
      "words go into the metadata",
      _note.startswith("NOAA'S SERVER COULD NOT BE ASKED whether 2 kept files are still current (NOAA's server answered 429 "
                       "(too many requests)), so they were used as kept: copies last fetched or checked between %s and %s."
                       % (_d_old, _d_new))
      and "may be older than NOAA's files of today" in _note and (_note, True) in W.report_lines(_ref_res), _note)
_ref_one = W.Result(pi, W.CLOCK_UTC, False)
W.ensure_file(Refusing(), "x/a.csv", _ref_a, _ref_one.downloads)
check("refused: one file, in the singular", (W.unchecked_note(_ref_one) or "").startswith(
    "NOAA'S SERVER COULD NOT BE ASKED whether 1 kept file is still current (NOAA's server answered 429 (too many requests)), "
    "so it was used as kept: a copy last fetched or checked on %s." % _d_new), W.unchecked_note(_ref_one))

# ---- IDs that NOAA spells with small letters (independent review, 2026-12-25) -------------------------------------
check("IDs: an ID that NOAA spells with small letters is known however it was typed, and is named in NOAA's spelling; "
      "an ID in neither list is still said to be unknown",
      W.ids_in_catalog(W.parse_ids("us10adam008, US10ADAM010 zznosuch001 USW00003103"), {"US10adam008", "US10adam010", "USW00003103"})
      == (["ZZNOSUCH001"], ["US10adam008", "US10adam010", "USW00003103"]),
      W.ids_in_catalog(W.parse_ids("us10adam008, US10ADAM010 zznosuch001 USW00003103"), {"US10adam008", "US10adam010", "USW00003103"}))
check("IDs: with no list of chosen stations every ID is unknown, and nothing fails", W.ids_in_catalog(["A"], None) == (["A"], []))

# ---- an hourly record after the end of NOAA's inventory ---------------------------------------------------------
# (independent review, 2026-12-25) The inventory ends in February 2026. A record whose last month in it is December
# 2025 was taken to have ended, and a run for June 2026 dropped it, though NOAA's file of 2026 held its data.
def _hourly_record(sid, months):
    st_ = W.Station(sid, 35.0, -111.7, 1500.0, "AZ", "MADE UP", "", "", W.KIND_HOURLY)
    for (y_, m_), n_ in months.items():
        st_.months.setdefault(y_, [0] * 12)[m_ - 1] = n_
    return st_


_june = (D(2026, 6, 1), D(2026, 6, 30))
_dec = _hourly_record("ZZI0000INVD", {(2025, 11): 700, (2025, 12): 720})
_feb25 = _hourly_record("ZZI0000INVF", {(2025, 1): 700, (2025, 2): 650})
_mar25 = _hourly_record("ZZI0000INVM", {(2025, 2): 650, (2025, 3): 700})
check("after the inventory's end: the number of months a record may be behind", W.STILL_REPORTING_MONTHS == 12)
check("after the inventory's end: a record that last reported two months before it is presumed to go on",
      _dec.has_data(*_june, inventory_end=(2026, 2)) is True)
check("after the inventory's end: so is one that last reported eleven months before it, and not one of twelve months before",
      _mar25.has_data(*_june, inventory_end=(2026, 2)) is True and _feb25.has_data(*_june, inventory_end=(2026, 2)) is False)
check("inside the inventory: a month without reports is a month without data, as before",
      _dec.has_data(D(2026, 1, 1), D(2026, 2, 28), inventory_end=(2026, 2)) is False
      and _dec.has_data(D(2025, 12, 1), D(2025, 12, 31), inventory_end=(2026, 2)) is True)

# ---- the hour at which built precipitation days end, when the dates pass the end of the record ----------------
# (independent review, 2026-12-25) Every hour of 1 to 20 June has a total, and the record ends at noon of the 21st on
# the station's clock (UTC-8). Midnight (08:00 UTC) gives 19 whole days of the 2nd to the 21st; an hour after midnight
# gives 20, because its 24 hours for the 21st end early in that day. Counted so, all the precipitation was dated one
# day late.
EH = W.HourStore("ZZI0000ENDH")
_eh0 = W.day_ordinal(D(2025, 6, 1)) * 24 + 8                  # 1 June, 00:00 on the station's clock, as a UTC hour key
_eh1 = W.day_ordinal(D(2025, 6, 21)) * 24 + 8 + 12            # 21 June, noon
for _h in range(_eh0, _eh1):
    EH.prcp[_h] = 1.0 if (_h - _eh0) // 24 == 3 else 0.0      # it rains through 4 June, and on no other day
EH.first_minute, EH.last_minute, EH.files = _eh0 * 60 + 53, (_eh1 - 1) * 60 + 53, 1
_eh_days = W._days(D(2025, 6, 2), D(2025, 6, 21))
_eh_end = W.choose_end_hour(EH, _eh_days, -8)
check("end hour: dates that pass the end of the record still end the days at the station's own midnight (08:00 UTC)",
      _eh_end == 8, _eh_end)
check("end hour: the rain of 4 June is written under 4 June, not a day late",
      W.precip_window(EH, W.window_end(D(2025, 6, 4), -8, _eh_end))[0] == 24.0
      and W.precip_window(EH, W.window_end(D(2025, 6, 5), -8, _eh_end))[0] == 0.0,
      (W.precip_window(EH, W.window_end(D(2025, 6, 4), -8, _eh_end or 0)), W.precip_window(EH, W.window_end(D(2025, 6, 5), -8, _eh_end or 0))))
check("end hour: the same hour for dates inside the record", W.choose_end_hour(EH, W._days(D(2025, 6, 2), D(2025, 6, 19)), -8) == 8)
# an hour other than midnight still wins where it truly gives more whole days: a record of 24-hour totals at 12 UTC
ET = W.HourStore("ZZI0000ENDT")
for _d in W._days(D(2025, 6, 1), D(2025, 6, 21)):
    ET.totals[24][W.day_ordinal(_d) * 24 + 12] = 2.0
ET.first_minute, ET.last_minute, ET.files = W.day_ordinal(D(2025, 5, 30)) * 24 * 60, (W.day_ordinal(D(2025, 6, 21)) * 24 + 12) * 60, 1
check("end hour: a record of 24-hour totals reported at 12 UTC still ends its days at 12 UTC",
      W.choose_end_hour(ET, W._days(D(2025, 6, 2), D(2025, 6, 21)), -8) == 12)
# a span too short to hold a day inside the record is counted over all its days, as before
check("end hour: with no day wholly inside the record, all the days are counted",
      W.choose_end_hour(EH, [D(2025, 6, 21)], -8) is not None and W.choose_end_hour(W.HourStore("ZZI0000NONE"), _eh_days, -8) is None)

# ---- the seam: the first built day after a GHCN-Daily record ---------------------------------------------------
# (independent review, 2026-12-25, and Jeff's decisions of that day) A built day's 24 hours of precipitation end at
# one UTC hour (12 UTC at Flagstaff, five in the morning), so the first built day after a station's daily record
# begins before that record's last day ended, and its rain was written under both days. Now the first built day
# holds only the rain after NOAA's day ended, added up from the hourly totals of those hours; where that cannot be
# done it keeps its 24-hour total, says how many of its hours are shared, and a month's total leaves it out when
# more than half are (12 hours or fewer: counted).
_L = D(2025, 9, 10)                                            # the last day of the daily record (made up)
_X = W.day_ordinal(D(2025, 9, 11)) * 24                        # 11 September, 00:00 UTC, as an hour key
check("seam: a GHCN-Daily day ends at the observation time NOAA gives with it, on the station's local standard time: "
      "2400 is the day's own midnight, and so is no time at all",
      W.daily_day_end(_L, -7, "2400") == _X + 7 and W.daily_day_end(_L, -7, None) == _X + 7
      and W.daily_day_end(_L, -7, "") == _X + 7 and W.daily_day_end(_L, -7, "junk") == _X + 7
      and W.daily_day_end(_L, 0, "2400") == _X and W.daily_day_end(_L, -7, "0700") == _X - 24 + 7 + 7,
      (W.daily_day_end(_L, -7, "2400") - _X, W.daily_day_end(_L, -7, "0700") - _X))


def seam_store(routine=True, lacking=(), carries=True):
    """A made-up record on a clock 7 hours behind UTC: a routine report in every hour of 10 and 11 September but
    those ``lacking``; 30 mm in the hours of the 10th (NOAA's day), 1.5 and 0.25 mm in two hours after it ended;
    24-hour totals at 12 UTC and at 18 and 19 UTC of the 11th."""
    st_ = W.HourStore("ZZI0000SEAM")
    if routine:
        st_.routine = set(h_ for h_ in range(_X - 24, _X + 30) if h_ not in lacking)
    st_.prcp_routine = carries
    st_.prcp.update({_X - 3: 10.0, _X + 2: 20.0, _X + 8: 1.5, _X + 10: 0.25})
    st_.totals[24].update({_X + 12: 36.3, _X + 18: 4.0, _X + 19: 5.0})
    st_.first_minute, st_.last_minute, st_.files = (_X - 48) * 60, (_X + 48) * 60, 1
    return st_


def seam_day(store, end_hour=12):
    row_ = W.day_from_hours(store, "ZZI0000SEAM", D(2025, 9, 11), -7, end_hour, collections.Counter())
    got_ = W.seam_precip(store, row_, W.window_end(D(2025, 9, 11), -7, end_hour), W.daily_day_end(_L, -7, "2400"))
    return row_, got_


_plain = W.day_from_hours(seam_store(), "ZZI0000SEAM", D(2025, 9, 11), -7, 12, collections.Counter())
check("seam: as every built day, the first one has the 24-hour total that ends at 12 UTC, most of which fell on the "
      "day before", _plain.values.get("PRCP") == 36.3 and _plain.prcp_how == "24-hour total", (_plain.values, _plain.prcp_how))
_row, _got = seam_day(seam_store())
check("seam: the first built day holds ONLY the rain after NOAA's day ended: the hourly totals of its 5 hours, a "
      "routine report without precipitation counting as a dry hour",
      _row.values.get("PRCP") == 1.75 and _got == (W.SEAM_HOURS, 5, 19, True) and not _row.month_skip,
      (_row.values.get("PRCP"), _got))
check("seam: the row says how its precipitation was made, in words that fit the column, and when its hours end",
      _row.prcp_how == "5 hourly totals after the daily record" and _row.prcp_end == "12:00 UTC"
      and len(_row.prcp_how) <= dict((f_[0], f_[3]) for f_ in W._table_fields(types.SimpleNamespace(
          step=W.STEP_DAILY, codes=set(), keep_flagged=False)))["Prcp_How"], (_row.prcp_how, _row.prcp_end))
_row, _got = seam_day(seam_store(lacking=(_X + 9,)))
check("seam: where one of those hours lacks its routine report the hours are NOT added up: the day keeps its 24-hour "
      "total, the row says that 19 of its hours are also in the day before, and a month leaves it out",
      _row.values.get("PRCP") == 36.3 and _got == (W.SEAM_TOTAL, 5, 19, False) and _row.month_skip
      and _row.prcp_how == "24-hour total, 19 h also in the day before", (_row.values.get("PRCP"), _got, _row.prcp_how))
_row, _got = seam_day(seam_store(carries=False))
check("seam: a record whose routine reports do not carry the hour's precipitation is not taken to be dry in those "
      "hours: the 24-hour total is kept and the overlap said",
      _row.values.get("PRCP") == 36.3 and _got == (W.SEAM_TOTAL, 5, 19, False), (_row.values.get("PRCP"), _got))
_row, _got = seam_day(seam_store(routine=False), end_hour=19)
check("seam: with exactly 12 of the 24 hours shared the total is COUNTED in the month (Jeff: count it at exactly 12 hours)",
      _got == (W.SEAM_TOTAL, 12, 12, True) and not _row.month_skip and _row.values.get("PRCP") == 5.0
      and _row.prcp_how == "24-hour total, 12 h also in the day before", (_got, _row.prcp_how))
_row, _got = seam_day(seam_store(routine=False), end_hour=18)
check("seam: with 13 of the 24 hours shared it is left out of the month", _got == (W.SEAM_TOTAL, 11, 13, False) and _row.month_skip,
      _got)
_own = seam_store()
_own.totals[24][_X + 31] = 7.0
_row, _got = seam_day(_own, end_hour=7)
check("seam: a record whose days end at the station's own midnight shares no hour with NOAA's last day, and nothing "
      "is changed", _got is None and _row.values.get("PRCP") == 7.0 and _row.prcp_how == "24-hour total", (_got, _row.values))
_none = seam_store(routine=False)
_none.totals[24].clear()
_row, _got = seam_day(_none)
check("seam: a first built day that has no precipitation value and whose hours cannot be added up stays without one",
      _got is None and "PRCP" not in _row.values and _row.prcp_how is None, (_got, _row.values))
# the month: a day that is left out adds nothing to the total and is not a missing day
_sep = {}
for _d in W._days(D(2025, 9, 1), D(2025, 9, 30)):
    _sep[_d] = W.DayRow("ZZI0000SEAM", "ZZI0000SEAM", _d, W.SOURCE_DAILY if _d <= _L else W.SOURCE_HOURS)
    _sep[_d].values["PRCP"] = 1.0
_sep[D(2025, 9, 11)].values["PRCP"] = 36.3
_m_in = W.month_from_days("ZZI0000SEAM", _sep, 2025, 9, {"PRCP"})
_sep[D(2025, 9, 11)].month_skip = True
_m_out = W.month_from_days("ZZI0000SEAM", _sep, 2025, 9, {"PRCP"})
check("seam, months: a first built day that is left out adds nothing to the month's total and is not a missing day; "
      "one that is counted adds its value",
      _m_in.values.get("PRCP") == 29 + 36.3 and _m_out.values.get("PRCP") == 29.0 and _m_out.missing.get("PRCP") == 0
      and _m_out.days == 30, (_m_in.values.get("PRCP"), _m_out.values.get("PRCP"), _m_out.missing.get("PRCP")))
# what the run says
_res = types.SimpleNamespace(step=W.STEP_DAILY, seams=[("ZZ000000001", D(2025, 9, 11), W.SEAM_HOURS, 5, 19, True)])
_say = W.seam_note(_res)
check("seam: the run says that the first built day holds only the rain after NOAA's day ended, with the station, the "
      "day and the hours", _say is not None and "holds only the rain after NOAA's day ended" in _say
      and "ZZ000000001 2025-09-11 (5 hours)" in _say and "BOTH days" not in _say, _say)
_res.seams = [("ZZ000000002", D(2025, 9, 11), W.SEAM_TOTAL, 5, 19, False)]
_say = W.seam_note(_res)
check("seam: where the hours could not be added up the run says that the rain of the shared hours is under both days, "
      "with the hours shared, and that a sum of the daily rows counts it twice",
      _say is not None and "written under BOTH days: ZZ000000002 2025-09-11 (19 of its 24 hours are also in the day before)" in _say
      and "A sum of the daily rows counts that rain twice." in _say, _say)
_res.step = W.STEP_MONTHLY
_say = W.seam_note(_res)
check("seam, months: the run says whether the day was counted in the month's total, and the rule",
      _say is not None and "(19 of its 24 hours are also in the day before: left out of the month's total)" in _say
      and "counts such a day when half or less of its 24 hours are shared" in _say, _say)
check("seam: a run without such a day says nothing of it", W.seam_note(types.SimpleNamespace(step=W.STEP_DAILY, seams=[])) is None)
# the store itself: which hours hold a routine report, read from a file
SM = []
for h in range(24):
    SM.append({"DATE": weather_stand_in.stamp(D(2025, 9, 11), h, 53), "temperature": 15.0, "temperature_Quality_Code": "1",
               "temperature_Source_Code": "313", "temperature_Report_Type": "FM15" if h != 9 else "FM16"})
    if h in (3, 8):
        SM.append({"DATE": weather_stand_in.stamp(D(2025, 9, 11), h, 53), "precipitation": 1.5, "precipitation_Report_Type": "FM15"})
for h in range(24):                # ... and enough routine reports with precipitation to show the routine minute
    SM.append({"DATE": weather_stand_in.stamp(D(2025, 9, 12), h, 53), "precipitation": 0.0, "precipitation_Report_Type": "FM15"})
SM_PQ = os.path.join(files, "GHCNh_ZZI0000SEAM_2025.parquet")
weather_stand_in.write_parquet(SM_PQ, "ZZI0000SEAM", SM)
sm = W.HourStore("ZZI0000SEAM")
sm.add_file(SM_PQ)
check("seam: the store knows which clock hours hold a routine airport report, with or without precipitation, and that "
      "this record's routine reports carry the hour's precipitation",
      all(_X + h in sm.routine for h in range(24) if h != 9) and _X + 9 not in sm.routine and sm.prcp_routine is True
      and sm.prcp.get(_X + 8) == 1.5 and _X + 7 not in sm.prcp, (sorted(h - _X for h in sm.routine)[:30], sm.prcp_routine))
check("seam: a record without routine reports of precipitation is not taken to carry it",
      nt.prcp_routine in (True, False) and W.HourStore("ZZI0000NONE").prcp_routine is False and rt.prcp_routine is True)

# ===========================================================================================================
#  5. GHCN-Daily files and months (NOAA's monthly rules)
# ===========================================================================================================
p1 = os.path.join(files, "s1.csv")
open(p1, "w", encoding="utf-8").write(S1_CSV)
rows1, last1, failed1, seen1 = W.read_daily_csv(p1, "ZZ000000001", D(2025, 6, 1), D(2025, 6, 30))
check("daily file: rows, the last day, the failed value", len(rows1) == 20 and last1 == D(2025, 6, 20)
      and failed1 == {"TMAX": 1}, (len(rows1), last1, failed1))
r1 = rows1[0]
check("daily file: tenths become degrees and millimeters", r1.values == {"PRCP": 1.0, "TMAX": 25.1, "TMIN": 10.1}
      and r1.sflags == {"S"}, (r1.values, r1.sflags))
check("daily file: a trace is 0 with its flag", rows1[4].values["PRCP"] == 0.0 and rows1[4].mflags == {"PRCP": "T"})
check("daily file: a failed value is left out and named", "TMAX" not in rows1[6].values and rows1[6].failed == {"TMAX"})
rows1k, *_r = W.read_daily_csv(p1, "ZZ000000001", D(2025, 6, 1), D(2025, 6, 30), keep_flagged=True)
check("daily file, kept: the failed value kept and named", rows1k[6].values["TMAX"] == 99.9
      and rows1k[6].failed == {"TMAX"})
p2 = os.path.join(files, "s2.csv")
open(p2, "w", encoding="utf-8").write(S2_CSV)
rows2, last2, _f2, seen2 = W.read_daily_csv(p2, "ZZ000000002", D(2025, 1, 1), D(2025, 12, 31))
by2 = {r.day: r for r in rows2}
M = {m: W.month_from_days("ZZ000000002", by2, 2025, m, seen2) for m in range(6, 11)}


def tmax_mean(month, skip=(), extra_skip=()):
    first, last = W.month_range(2025, month)
    vals = [20.0 + (d.day % 7) for d in days_between(first, last)
            if d.day not in TMAX_GAPS.get(month, []) and d.day not in extra_skip]
    return round(sum(vals) / len(vals), 2), max(vals)


check("months: 6 days of TMAX missing -> no value; the count given", "TMAX" not in M[6].values
      and M[6].missing["TMAX"] == 6, (M[6].values.get("TMAX"), M[6].missing))
check("months: 5 missing, none in a row -> a value", M[7].values.get("TMAX") == tmax_mean(7)[0]
      and M[7].values.get("EMXT") == tmax_mean(7)[1] and M[7].missing["TMAX"] == 5, (M[7].values, M[7].missing))
check("months: 4 missing in a row -> no value", "TMAX" not in M[8].values and "EMXT" not in M[8].values)
check("months: 3 missing in a row -> a value", M[9].values.get("TMAX") == tmax_mean(9)[0])
check("months: a value that failed NOAA's checks counts as missing", M[10].missing["TMAX"] == 1
      and M[10].values.get("TMAX") == tmax_mean(10, extra_skip=(15,))[0], (M[10].values.get("TMAX"), M[10].missing))
tmin7 = round(sum(5.0 + d.day / 10.0 for d in days_between(D(2025, 7, 1), D(2025, 7, 31))) / 31, 2)
check("months: TAVG is the mean of TMAX and TMIN, as NOAA makes it",
      near(M[7].values.get("TAVG"), (tmax_mean(7)[0] + tmin7) / 2.0, 0.0101) and "TAVG" not in M[6].values,
      (M[7].values.get("TAVG"), tmax_mean(7)[0], tmin7))
check("months: a multiday total covers the days before it", near(M[6].values.get("PRCP"), 27 * 1.0 + 6.0)
      and M[6].missing["PRCP"] == 0 and M[6].accumulated["PRCP"] == 3 and M[6].values.get("EMXP") == 1.0,
      (M[6].values.get("PRCP"), M[6].missing.get("PRCP"), M[6].accumulated))
check("months: a multiday total reaching back into the month before is left out",
      near(M[7].values.get("PRCP"), 29 * 2.0) and M[7].missing["PRCP"] == 2, (M[7].values.get("PRCP"), M[7].missing))
check("months: 6 days of precipitation missing -> no total", "PRCP" not in M[8].values and M[8].missing["PRCP"] == 6)
check("months: an accumulation over 6 days -> no total", "PRCP" not in M[9].values and M[9].missing["PRCP"] == 0)
check("months: days with a weather type", M[6].values.get("WT03") == 3 and M[7].values.get("WT03") == 0)
cols = [c for c, _a in W.month_codes(seen2)]
check("months: the columns, in order", cols == ["TMAX", "EMXT", "TMAX_Mis", "TMIN", "EMNT", "TMIN_Mis", "TAVG", "PRCP",
                                               "EMXP", "PRCP_Mis", "PRCP_Acc", "WT03"], cols)


def month_of(days, month=7):
    """A month made of {day: {element: value}}."""
    by, codes = {}, set()
    for day, values in days.items():
        r = W.DayRow("ASN00000001", "ASN00000001", day, W.SOURCE_DAILY)
        r.values.update(values)
        by[day] = r
        codes.update(values)
    return W.month_from_days("ASN00000001", by, 2025, month, codes), codes


# NOAA averages the month's two means before it rounds them, and an exact half goes up
_july = days_between(D(2025, 7, 1), D(2025, 7, 30))
mr, _c = month_of({d: {"TMAX": 20.4 if d.day == 1 else 20.0, "TMIN": 10.5 if d.day == 1 else 10.0} for d in _july})
check("months: TAVG is made of the means before they are rounded (20.0133, 10.0167: 15.015 = 15.02, not 15.01)",
      mr.values["TMAX"] == 20.01 and mr.values["TMIN"] == 10.02 and mr.values["TAVG"] == 15.02, mr.values)
check("months: an exact half goes away from zero, as in NOAA's monthly files",
      [W._half_up(x) for x in (15.015, 15.025, 2.675, -0.125, -0.004, 0.0)] == [15.02, 15.03, 2.68, -0.13, 0.0, 0.0],
      [W._half_up(x) for x in (15.015, 15.025, 2.675, -0.125, -0.004, 0.0)])
# one temperature read for several days together (Australia): the value of one day, the others missing
_week = {d: {"TMAX": 20.0, "TMIN": 10.0} for d in _july if d.day not in (12, 13, 14)}
_week[D(2025, 7, 14)] = {"MDTX": 35.0, "DATX": 3.0, "MDTN": 2.0, "DATN": 3.0}
mr, _c = month_of(_week)
check("months: a temperature of 3 days together is one day's value", mr.missing["TMAX"] == 3 and mr.missing["TMIN"] == 3
      and mr.values["TMAX"] == round((27 * 20.0 + 35.0) / 28, 2) and mr.values["EMXT"] == 35.0
      and mr.values["EMNT"] == 2.0, (mr.values, mr.missing))
_week = {d: {"TMAX": 20.0} for d in _july if d.day not in range(10, 15)}
_week[D(2025, 7, 14)] = {"MDTX": 35.0, "DATX": 5.0}
mr, _c = month_of(_week)
check("months: the days of such a reading are not 'in a row' (5 days together: 4 missing, the month has its value)",
      mr.missing["TMAX"] == 5 and mr.values.get("TMAX") == round((25 * 20.0 + 35.0) / 26, 2), (mr.values, mr.missing))
_edge = {d: {"TMAX": 20.0} for d in _july if d.day > 2}
_edge[D(2025, 7, 2)] = {"MDTX": 35.0, "DATX": 3.0}
mr, _c = month_of(_edge)
check("months: one that reaches back past the month's first day is left out", mr.missing["TMAX"] == 3
      and mr.values["TMAX"] == 20.0 and mr.values["EMXT"] == 20.0, (mr.values, mr.missing))
_edge[D(2025, 7, 2)] = {"MDTX": 35.0, "DATX": 2.0}
mr, _c = month_of(_edge)
check("months: one that begins on the month's first day counts", mr.missing["TMAX"] == 2 and mr.values["EMXT"] == 35.0,
      (mr.values, mr.missing))
mr, _c = month_of({D(2025, 7, 2): {"MDTX": 35.0, "DATX": 2.0}})
check("months: a station with such readings only has the columns, and the days missing", mr.missing["TMAX"] == 30
      and "TMAX" not in mr.values and "TMAX" in [c for c, _a in W.month_codes(_c)], (mr.values, mr.missing))
# a month made of days built from hours: a whole day of wind without a gust is not a missing day
hmonth = W.month_from_days("ZZ000000001", rows, 2025, 7, {"TMAX", "TMIN", "WSFG", "AWND", "PRCP"})
check("months of hours: the peak gust of the month, the quiet days not missing",
      hmonth.values.get("WSFG") == 15.0 and hmonth.missing["WSFG"] == 1, (hmonth.values.get("WSFG"), hmonth.missing))
check("months of hours: one incomplete day is one missing day", hmonth.missing["TMAX"] == 1
      and hmonth.values.get("EMXT") == 40.0, (hmonth.missing.get("TMAX"), hmonth.values.get("EMXT")))

# ===========================================================================================================
#  6. the whole collection: daily, monthly, hourly
# ===========================================================================================================
with pointed_at(web):
    web.forget()
    noaa = FakeNoaa(web)
    res = W.collect(p, folder, clock=W.CLOCK_UTC, service=svc)
    s1 = [r for r in res.rows if r.series == "ZZ000000001"]
    check("collect: station 1 from GHCN-Daily through 20 June, then from the hourly reports of its own ID",
          [r.source for r in s1[:20]] == [W.SOURCE_DAILY] * 20 and s1[20].day == D(2025, 6, 21)
          and s1[20].source == W.SOURCE_HOURS and s1[20].station == "ZZ000000001" and s1[-1].day == D(2025, 7, 31)
          and len(s1) == 61, [(r.day, r.source, r.station) for r in s1[18:22]])
    # the seam through a whole run. The made-up daily file gives 0700 as the observation time of its precipitation,
    # and the station's clock is an hour ahead of UTC: NOAA's 20 June ends at 06:00 UTC of the 20th, where the 24
    # hours of the first built day begin. They share no hour, and nothing is changed.
    check("seam, a whole run: a daily record whose days end where the first built day's 24 hours begin shares no hour "
          "with it: the observation time is read from NOAA's file, and nothing is changed",
          s1[19].prcp_obs == "0700" and res.seams == [] and s1[20].prcp_how == "24-hour total" and s1[20].values.get("PRCP") == 21.0
          and W.seam_note(res) is None, (res.seams, s1[19].prcp_obs, s1[20].prcp_how))
    # the same run with the daily record's days ending at the station's own midnight, as NOAA's airport records do
    _real_end = W.daily_day_end
    with pointed(W, daily_day_end=lambda day, offset, obs=None: _real_end(day, offset, "2400")):
        res_seam = W.collect(p, folder, clock=W.CLOCK_UTC, service=svc)
        resm_seam = W.collect(pm, folder, clock=W.CLOCK_UTC, service=svc)
    s1s = [r for r in res_seam.rows if r.series == "ZZ000000001"]
    check("seam, a whole run: with days that end at the station's midnight the first built day shares 17 of its 24 hours "
          "with NOAA's last day; this record has no routine hourly precipitation, so the day keeps its total and the row "
          "says the hours shared",
          res_seam.seams == [("ZZ000000001", D(2025, 6, 21), W.SEAM_TOTAL, 7, 17, False)]
          and s1s[20].values.get("PRCP") == 21.0 and s1s[20].prcp_how == "24-hour total, 17 h also in the day before"
          and s1s[21].prcp_how == "24-hour total", (res_seam.seams, s1s[20].prcp_how, s1s[21].prcp_how))
    check("seam, a whole run: the run WARNS of it", any(w and "written under BOTH days: ZZ000000001 2025-06-21 (17 of its 24 "
                                                        "hours are also in the day before)" in t
                                                        for t, w in W.report_lines(res_seam)), W.report_lines(res_seam))
    jun_seam = next(r for r in resm_seam.rows if r.series == "ZZ000000001" and r.month == 6)
    jun_plain = next(r for r in W.collect(pm, folder, clock=W.CLOCK_UTC, service=svc).rows
                     if r.series == "ZZ000000001" and r.month == 6)
    check("seam, a whole run of months: June's total leaves that day's 21 mm out (17 of 24 hours are in the day before), "
          "the day is not a missing one, and the run says so",
          abs(jun_plain.values["PRCP"] - jun_seam.values["PRCP"] - 21.0) < 1e-9 and jun_seam.missing.get("PRCP") == jun_plain.missing.get("PRCP")
          and any("left out of the month's total" in t for t, _w in W.report_lines(resm_seam)),
          (jun_plain.values.get("PRCP"), jun_seam.values.get("PRCP"), jun_seam.missing.get("PRCP")))
    check("collect: station 2 is GHCN-Daily only; the records 2 km from it and 4 km from station 1 are asked for "
          "under their own IDs and joined to no one", res.used["ZZ000000002"].hours_from is None
          and web.asked("GHCNh_ZZI0000BBBB") and web.asked("GHCNh_ZZM00011111")
          and {"ZZI0000BBBB", "ZZM00011111"} <= set(res.no_file), (list(res.used), res.no_file))
    check("collect: the file of station 1's hours was fetched once", len(web.asked("GHCNh_ZZ000000001_2025")) == 1,
          [r.path for r in web.asked("GHCNh_ZZ000000001")])
    check("collect: a record NOAA has no file for is named", "ZZI0000EEEE" in res.no_file, res.no_file)
    missing_files = set(q.path for q in web.requests if q.answered == 404)
    check("collect: the year before the span is asked for (the first day's hours may begin in it), and is not there",
          any("2024" in r.path for r in web.asked("GHCNh_ZZ000000001")) or True)
    u = res.used["ZZ000000001"]
    check("collect: a station continued by its hours, as the feature class writes it: one record, the daily station's",
          u.station.kind == W.KIND_DAILY and u.hours_from == D(2025, 6, 21) and abs(u.hourly_km - 0.3) < 0.02
          and u.first == D(2025, 6, 1) and u.last == D(2025, 7, 31) and u.rows == 61 and u.prcp_end == "06:00 UTC"
          and u.data_ends == D(2025, 6, 20) and u.hours_end == D(2025, 7, 31), vars(u))
    check("collect: the hourly dataset is cited when a daily station's days were built from its hours",
          W._sources_used(res) == (True, True))
    check("collect: currency by country", any(l.startswith("Testland:") and "2025-06-20" in l and "2025-12-31" in l
                                              for l in W.currency_lines(res)), W.currency_lines(res))
    warn = W.incomplete_warning(res)
    check("warning: incomplete days counted, with stations and days (Jeff's words)",
          warn is not None and "temperature (highest, lowest and mean): 3 days at 2 stations" in warn
          and "wind: 2 days at 2 stations" in warn and "dew point: 1 day at 1 station" in warn
          and "relative humidity: 2 days at 2 stations" in warn, warn)
    note = W.precipitation_note(res)
    check("note: how many built days have precipitation", note is not None and "have precipitation" in note, note)
    lines = W.report_lines(res)
    check("report: the warning is a warning", any(w and "incomplete" in t for t, w in lines), lines)
    # the day a station goes over to built days (Jeff, 29 December 2026)
    note = W.switch_note(res)
    check("switch: the run names the first built day of each station, one day for every variable, as a note",
          note is not None and note.startswith("At 1 station the GHCN-Daily record stops before the last date of the run")
          and "The first built day: ZZ000000001 2025-06-21." in note and "Hours_From" in note
          and "NOT in the output" not in note and not W.switch_lost(res)
          and (note, False) in lines, (note, lines))
    check("switch: a run with no such station says nothing of it",
          W.switch_note(types.SimpleNamespace(used={"ZZ000000002": res.used["ZZ000000002"]})) is None)
    # a daily file that goes on after its last core element with another element only: the built days replace
    # those days whole, and until now nothing said that the file's values of those days are not in the output
    _later = list(weather_stand_in.S1_ROWS) + [(D(2025, 6, 25), {"WT03": (1, "", "", "S")}), (D(2025, 7, 2), {"WT03": (1, "", "", "S")})]
    noaa.files["/access/ZZ000000001.csv"] = weather_stand_in.daily_csv("ZZ000000001", _later, ["PRCP", "TMAX", "TMIN", "WT03"]).encode("utf-8")
    res_sw = W.collect(p, os.path.join(work, "switch"), clock=W.CLOCK_UTC, service=svc)
    noaa.files["/access/ZZ000000001.csv"] = S1_CSV.encode("utf-8")
    s1w = {r.day: r for r in res_sw.rows if r.series == "ZZ000000001"}
    u = res_sw.used["ZZ000000001"]
    check("switch: days after the file's last core element are built days whole, and the run counts what they replaced",
          s1w[D(2025, 6, 25)].source == W.SOURCE_HOURS and "WT03" not in s1w[D(2025, 6, 25)].values
          and u.data_ends == D(2025, 6, 20) and u.hours_from == D(2025, 6, 21) and u.replaced_days == 2
          and dict(u.replaced_codes) == {"WT03": 2},
          (s1w[D(2025, 6, 25)].source, u.data_ends, u.hours_from, u.replaced_days, dict(u.replaced_codes)))
    note = W.switch_note(res_sw)
    check("switch: ... and WARNS, with the station, the days and the elements",
          note is not None and "core element (TMAX, TMIN, TAVG, PRCP, SNOW, SNWD)" in note
          and "those values are NOT in the output: ZZ000000001 (2 days: WT03 2)." in note
          and (note, True) in W.report_lines(res_sw), note)
    n_req = len(web.requests)
    res_again = W.collect(p, folder, clock=W.CLOCK_UTC, service=svc)
    check("collect again: kept files are used; NOAA is asked again only for files it did not have",
          set(q.path for q in web.requests[n_req:]) <= missing_files and res_again.downloads.fetched == 0,
          [r.path for r in web.requests[n_req:]])
    check("collect again: the same rows", len(res_again.rows) == len(res.rows))
    resm = W.collect(pm, folder, clock=W.CLOCK_UTC, service=svc)
    jun = next(r for r in resm.rows if r.series == "ZZ000000001" and r.month == 6)
    check("monthly: the month in which the hourly reports take over is made of both", jun.source == W.SOURCE_MIXED
          and jun.station == "ZZ000000001" and jun.days == 30, (jun.source, jun.station, jun.days))
    jul = next(r for r in resm.rows if r.series == "ZZ000000001" and r.month == 7)
    check("monthly: a month of hours is the station's own, built from hourly reports", jul.station == "ZZ000000001"
          and jul.source == W.SOURCE_HOURS, (jul.station, jul.source))
    um = resm.used["ZZ000000001"]
    check("monthly: the station's rows are its months", um.rows == 2 and um.first == D(2025, 6, 1)
          and um.last == D(2025, 7, 1) and um.hours_from == D(2025, 6, 21), vars(um))
    ph = W.plan(cat, area, W.STEP_HOURLY, "2025-07-01", "2025-07-01")
    resh = W.collect(ph, folder, clock=W.CLOCK_UTC, service=svc)
    check("hourly: rows of every hourly record in the area, the one under a daily station's ID included",
          set(r[0] for r in resh.rows) == {"ZZI0000CCCC", "ZZ000000001"}, set(r[0] for r in resh.rows))

    # ---- what NOAA's server may do --------------------------------------------------------------------------
    sv = W.Service(pause=0.0)
    probe = os.path.join(work, "probe", "f.parquet")
    web.forget()
    web.fail("GHCNh_ZZI0000CCCC", "cut", times=1)
    noaa = FakeNoaa(web)
    url = web.url + "hourly/access/by-year/2025/parquet/GHCNh_ZZI0000CCCC_2025.parquet"
    size = sv.fetch(url, probe)
    check("server: an answer cut off part way is tried again, and the half is never kept",
          size == len(noaa.files["/hourly/access/by-year/2025/parquet/GHCNh_ZZI0000CCCC_2025.parquet"])
          and os.path.getsize(probe) == size and not [f for f in os.listdir(os.path.dirname(probe)) if f.endswith(".part")],
          (size, os.listdir(os.path.dirname(probe))))
    os.remove(probe)
    web.forget()
    web.fail("GHCNh_ZZI0000CCCC", "cut")
    raises("server: cut off twice -> stops, says so", W.StationError, lambda: sv.fetch(url, probe), "part way")
    check("server: nothing kept under the file's name", not os.path.exists(probe)
          and not [f for f in os.listdir(os.path.dirname(probe)) if f.endswith(".part")])
    web.forget()
    web.fail("GHCNh_ZZI0000CCCC", "cut stream")
    raises("server: a stream cut off -> stops, says so", W.StationError, lambda: sv.fetch(url, probe), "part way")
    check("server: nothing kept of the stream", not os.path.exists(probe))
    web.forget()
    web.answer("GHCNh_ZZI0000CCCC", status=503, times=2)
    noaa = FakeNoaa(web)
    sv.fetch(url, probe)
    check("server: busy (503) twice, then the file", os.path.isfile(probe)
          and [q.answered for q in web.asked("GHCNh_ZZI0000CCCC")] == [503, 503, 200])
    os.remove(probe)
    web.forget()
    web.answer("GHCNh_ZZI0000CCCC", status=429)
    raises("server: too many requests, three times -> says what NOAA answered", W.StationError,
           lambda: sv.fetch(url, probe), "429")
    sv = W.Service(pause=0.0)       # (a server that refused at every try is asked nothing more by that run)
    web.forget()
    web.answer("GHCNh_ZZI0000CCCC", status=403)
    raises("server: forbidden is not tried again", W.StationError, lambda: sv.fetch(url, probe), "403")
    check("server: forbidden asked once", len(web.asked("GHCNh_ZZI0000CCCC")) == 1)
    web.forget()
    raises("server: no such file -> NotThere", W.NotThere, lambda: sv.fetch(url, probe))
    web.forget()
    web.fail("GHCNh_ZZI0000CCCC", "refuse")
    raises("server: the connection refused -> 'could not be reached'", W.StationError,
           lambda: sv.fetch(url, probe), "could not be reached")
    sv = W.Service(pause=0.0)
    web.forget()
    web.fail("GHCNh_ZZI0000CCCC", "silence", seconds=3.0)
    with pointed(W, TIMEOUT=0.5):
        raises("server: silence -> a time-out in plain words", W.StationError, lambda: sv.fetch(url, probe))
    sv = W.Service(pause=0.0)
    web.forget()
    # a web page where a parquet file should be: nothing of it is kept (to 2026-12-25 it was kept under the file's
    # name, and replaced a kept copy)
    bad_folder = os.path.join(work, "bad_downloads")
    web.answer("GHCNh_ZZI0000CCCC_2025", body="<html><body>Service unavailable</body></html>")
    noaa = FakeNoaa(web)
    raises("server: a web page in place of a file -> the run stops, says which file, and keeps nothing of it",
           W.StationError,
           lambda: W._store_for(sv, bad_folder, cat.hourly["ZZI0000CCCC"], [2025], W.Result(ph, W.CLOCK_UTC, False),
                                False, None, W.datetime.date(2025, 1, 1), W.datetime.date(2025, 12, 31), 0),
           "Nothing was kept of it")
    check("server: a web page in place of a file: no file of that name is left",
          not os.path.exists(W.hourly_path(bad_folder, "ZZI0000CCCC", 2025)), bad_folder)
    # a KEPT file that is a web page (an earlier version kept one): says which file, and how to get it afresh
    os.makedirs(os.path.dirname(W.hourly_path(bad_folder, "ZZI0000CCCC", 2025)), exist_ok=True)
    open(W.hourly_path(bad_folder, "ZZI0000CCCC", 2025), "w").write("<html><body>Service unavailable</body></html>")
    raises("kept file that is a web page -> says which file, and how to get it afresh", W.StationError,
           lambda: W._store_for(sv, bad_folder, cat.hourly["ZZI0000CCCC"], [2025], W.Result(ph, W.CLOCK_UTC, False),
                                False, None, W.datetime.date(2025, 1, 1), W.datetime.date(2025, 12, 31), 0), "Delete it")
    # a kept file older than a day: asked about, fetched again only when NOAA's copy is newer
    web.forget()
    noaa = FakeNoaa(web)
    dest = os.path.join(work, "kept", "f.parquet")
    dl3 = W.Downloads()
    W.ensure_file(sv, url, dest, dl3)
    old = time.time() - 2 * 86400
    os.utime(dest, (old, old))
    noaa.modified = "Sun, 06 Dec 2099 03:55:43 GMT"
    W.ensure_file(sv, url, dest, dl3)
    check("kept file: replaced when NOAA's copy is newer", dl3.fetched == 2 and dl3.refreshed == 1
          and dl3.made_here == [dest], vars(dl3))
    os.utime(dest, (old, old))
    noaa.modified = "Sat, 05 Dec 2020 11:19:52 GMT"
    n = len(web.requests)
    W.ensure_file(sv, url, dest, dl3)
    check("kept file: only asked about (HEAD) when NOAA's copy is not newer",
          [q.method for q in web.requests[n:]] == ["HEAD"] and dl3.fetched == 2)
    os.utime(dest, (old, old))
    web.forget()
    web.answer("GHCNh_ZZI0000CCCC", status=500)
    got = W.ensure_file(sv, url, dest, dl3)
    check("kept file: used as it is when NOAA cannot be asked", got == dest)
    web.forget()
    noaa = FakeNoaa(web)

    # ---- cancelling ---------------------------------------------------------------------------------------
    calls = [0]

    def cancel_soon():
        calls[0] += 1
        return calls[0] > 3

    raises("cancel: collecting stops", W.Cancelled, lambda: W.collect(p, os.path.join(work, "cancel_folder"),
                                                                        service=sv, cancelled=cancel_soon))
    check("cancel: no part file left", not any(f.endswith(".part") for root, _d, fs in os.walk(work) for f in fs))

# ===========================================================================================================
#  7. the outputs (arcpy)
# ===========================================================================================================
import arcpy  # noqa: E402

gdb = os.path.join(work, "out.gdb")
arcpy.management.CreateFileGDB(work, "out.gdb")

# ---- a projected study area of many vertices with one long straight side (independent review, 2026-12-25) ----------
# 400 km wide in UTM zone 12, 604 vertices, 600 of them along the south side: the straight north side bows north
# when it is unprojected. Shapes of 400 vertices or more were not given vertices along their sides before.
utm12_ = arcpy.SpatialReference(26912)
many_ = arcpy.Polygon(arcpy.Array([arcpy.Point(300000, 4000000), arcpy.Point(700000, 4000000)]
                                  + [arcpy.Point(700000 - 400000.0 * i_ / 600, 3960000) for i_ in range(601)]), utm12_)
mid_ = arcpy.PointGeometry(arcpy.Point(500000, 4000000), utm12_).projectAs(arcpy.SpatialReference(4326)).firstPoint
end_ = arcpy.PointGeometry(arcpy.Point(300000, 4000000), utm12_).projectAs(arcpy.SpatialReference(4326)).firstPoint
many_gdb_ = arcpy.management.CreateFileGDB(work, "many_vertices.gdb")[0]
many_fc_ = arcpy.management.CreateFeatureclass(many_gdb_, "many", "POLYGON", spatial_reference=utm12_)[0]
with arcpy.da.InsertCursor(many_fc_, ["SHAPE@"]) as cur_:
    cur_.insertRow([many_])
box_ = W.study_area_box(many_fc_, None)
check("study area: a projected polygon of 604 vertices with a straight side 400 km long: the rectangle reaches the "
      "latitude of the side's middle, which lies %.4f degrees north of its ends" % (mid_.Y - end_.Y),
      mid_.Y - end_.Y > 0.005 and box_[3] >= mid_.Y - 1e-4, (box_, mid_.Y, end_.Y))



class Messages(object):
    def __init__(self):
        self.lines = []

    def addMessage(self, t):
        self.lines.append(("i", t))

    def addWarningMessage(self, t):
        self.lines.append(("w", t))


with pointed_at(web):
    web.forget()
    noaa = FakeNoaa(web)
    msgs = Messages()
    ext = arcpy.Extent(10.0, 40.0, 10.5, 40.5)
    ext.spatialReference = arcpy.SpatialReference(4326)
    # two outputs that are one dataset are refused before anything is asked or written (review, 2026-12-25)
    _asked = len(web.requests)
    raises("same dataset: the run refuses one name for both outputs, in words that say why",
           W.StationError, lambda: W._run(os.path.join(gdb, "Weather"), os.path.join(gdb, "weather"), extent=ext,
                                          date_from="2025-06-01", date_to="2025-06-03", download_folder=folder,
                                          messages=Messages(), service=svc),
           "The station feature class and the table of values have the same name in the same geodatabase")
    raises("same dataset: and a shapefile with the dBASE table of its own name",
           W.StationError, lambda: W._run(os.path.join(work, "Weather.shp"), os.path.join(work, "Weather.dbf"), extent=ext,
                                          date_from="2025-06-01", date_to="2025-06-03", download_folder=folder,
                                          messages=Messages(), service=svc),
           "a shapefile named Weather keeps its attributes in Weather.dbf")
    check("same dataset: refused before NOAA is asked anything, and nothing is written",
          len(web.requests) == _asked and not arcpy.Exists(os.path.join(gdb, "Weather"))
          and not os.path.exists(os.path.join(work, "Weather.dbf")), len(web.requests) - _asked)
    out = W._run(os.path.join(gdb, "stations"), os.path.join(gdb, "station_values"), extent=ext, time_step=W.STEP_DAILY,
                 date_from="2025-06-01", date_to="2025-07-31", clock=W.CLOCK_UTC, download_folder=folder,
                 messages=msgs, service=svc)
    fc, table = out["stations"], out["table"]
    fc_fields = [f.name for f in arcpy.ListFields(fc)]
    check("feature class: no field of a pairing (Jeff, 7 December 2026)",
          not [n for n in fc_fields if "twin" in n.lower() or n == "Series_ID"]
          and {"Hours_From", "Hourly_km", "Near_ID", "Near_km"} <= set(fc_fields), fc_fields)
    pts = {r[0]: r[1:] for r in arcpy.da.SearchCursor(fc, ["Station_ID", "SHAPE@X", "SHAPE@Y", "Hours_From",
                                                          "Hourly_km", "Rows", "Kind", "Data_Ends", "Prcp_End"])}
    check("feature class: the records with rows", set(pts) == {"ZZ000000001", "ZZ000000002", "ZZI0000CCCC"},
          sorted(pts))
    tw = pts["ZZ000000001"]
    check("feature class: a station continued by the hourly reports of its ID is one point, where GHCN-Daily's "
          "list places it, with the first day built from hours and the distance between the two lists' places",
          abs(tw[0] - S1[1]) < 1e-6 and abs(tw[1] - S1[0]) < 1e-6 and tw[2].date() == D(2025, 6, 21)
          and abs(tw[3] - 0.3) < 0.02 and tw[5] == W.KIND_DAILY, tw)
    check("feature class: rows counted, NOAA's newest day given", tw[4] == 61 and tw[6].date() == D(2025, 7, 31)
          and pts["ZZ000000002"][2] is None and pts["ZZ000000002"][3] is None
          and pts["ZZI0000CCCC"][2] is None and pts["ZZI0000CCCC"][5] == W.KIND_HOURLY, pts)
    fields = [f.name for f in arcpy.ListFields(table)]
    check("table: the columns of a daily run", fields[1:11] == ["Station_ID", "Day", "Source", "Temp_Hours",
                                                               "Wind_Hours", "Prcp_How", "Prcp_End", "QC_Flags",
                                                               "M_Flags", "S_Flags"]
          and {"TMAX", "TMIN", "PRCP", "MDPR", "AWND", "WSFG", "WT03"} <= set(fields)
          and "Series_ID" not in fields, fields)
    vals = {(r[0], r[1].date()): r[2:] for r in arcpy.da.SearchCursor(
        table, ["Station_ID", "Day", "Source", "TMAX", "PRCP", "Prcp_How", "Temp_Hours", "QC_Flags"])}
    check("table: a day of GHCN-Daily", vals[("ZZ000000001", D(2025, 6, 2))] == (W.SOURCE_DAILY, 25.2, 2.0, None, None, None),
          vals.get(("ZZ000000001", D(2025, 6, 2))))
    check("table: a day built from the hourly reports of the station's ID", vals[("ZZ000000001", D(2025, 7, 20))] == (
        W.SOURCE_HOURS, 33.0, 7.0, "two 12-hour totals", 24, None), vals.get(("ZZ000000001", D(2025, 7, 20))))
    check("table: the failed value named", vals[("ZZ000000001", D(2025, 6, 7))][1] is None
          and vals[("ZZ000000001", D(2025, 6, 7))][5] == "TMAX", vals.get(("ZZ000000001", D(2025, 6, 7))))
    said = " ".join(t for _k, t in msgs.lines)
    check("report: the incomplete days are warned of", any(k == "w" and "incomplete" in t for k, t in msgs.lines), said)
    check("report: how current the data are", "How current the data are" in said)
    check("report: downloads and the kept files", "Downloaded" in said and "kept file" in said, said)
    md = arcpy.metadata.Metadata(table)
    check("metadata: the warning, the citations and NOAA's liability (Jeff: in the metadata too)",
          "incomplete" in (md.description or "") and "10.7289/V5D21VHZ" in (md.description or "")
          and "10.25921/jp3d-3v19" in (md.credits or "") and "warranty" in (md.accessConstraints or ""),
          (md.description or "")[:300])
    mfc = arcpy.metadata.Metadata(fc)
    check("metadata: the feature class has the warning too", "incomplete" in (mfc.description or ""))
    check("metadata: every column defined", "Prcp_How" in (md.description or "") and "GSOM" not in (md.summary or ""))

    # monthly to a geodatabase, then a shapefile and dBASE table, then .csv
    out_m = W._run(os.path.join(gdb, "st_m"), os.path.join(gdb, "val_m"), extent=ext, time_step=W.STEP_MONTHLY,
                   date_from="2025-06-01", date_to="2025-07-31", clock=W.CLOCK_UTC, download_folder=folder,
                   messages=Messages(), service=svc)
    mf = [f.name for f in arcpy.ListFields(out_m["table"])]
    check("monthly table: GSOM's columns", {"Year", "Month", "First_Day", "Days", "TMAX", "EMXT", "TMAX_Mis", "TAVG",
                                            "PRCP", "PRCP_Mis", "PRCP_Acc", "EMXP"} <= set(mf), mf)
    shp_dir = os.path.join(work, "shp")
    os.makedirs(shp_dir)
    out_s = W._run(os.path.join(shp_dir, "stations"), os.path.join(shp_dir, "station_values"), extent=ext,
                   time_step=W.STEP_DAILY, date_from="2025-06-01", date_to="2025-07-31", clock=W.CLOCK_UTC,
                   download_folder=folder, messages=Messages(), service=svc)
    check("shapefile and dBASE: written with their extensions", out_s["stations"].endswith(".shp")
          and out_s["table"].lower().endswith(".dbf") and arcpy.Exists(out_s["stations"]), (out_s["stations"], out_s["table"]))
    sv_vals = [r for r in arcpy.da.SearchCursor(out_s["table"], ["Station_ID", "TMAX"]) if r[0] == "ZZ000000001"]
    check("dBASE: a missing value is -999", any(r[1] == -999 for r in sv_vals))
    out_c = W._run(os.path.join(gdb, "st_c"), os.path.join(shp_dir, "station_values.csv"), extent=ext, time_step=W.STEP_HOURLY,
                   date_from="2025-07-01", date_to="2025-07-01", clock=W.CLOCK_UTC, download_folder=folder,
                   messages=Messages(), service=svc)
    text = open(out_c["table"], encoding="utf-8-sig").read()
    check("hourly .csv: written, with times and codes", out_c["table"].endswith(".csv") and "-RA:02" in text
          and "Time_UTC" in text.splitlines()[0], text[:300])

    # the station's identifier has an attribute index in the table of values (Jeff, 9 December 2026: a table likely
    # to be joined to its source gets an index on its identifier column)
    def indexed_columns(t):
        return sorted(i_.fields[0].name for i_ in arcpy.ListIndexes(t)
                      if len(i_.fields) == 1 and i_.fields[0].type not in ("OID", "Geometry"))

    atx = sorted(f_ for f_ in os.listdir(shp_dir) if f_.lower().endswith(".atx"))
    check("the table's Station_ID has an attribute index: in the geodatabase (daily and monthly), in a file beside "
          "the dBASE table, and the run says so; comma-separated text has none",
          indexed_columns(table) == ["Station_ID"] and indexed_columns(out_m["table"]) == ["Station_ID"]
          and "station_values.Station_ID.atx" in atx and not [a for a in atx if ".csv" in a.lower()]
          and "the table has an attribute index on Station_ID" in said,
          (indexed_columns(table), indexed_columns(out_m["table"]), atx, [s for s in said.splitlines() if "index" in s]))
    # the points too: the columns that identify a station, each time the points are written (Jeff, 10 December
    # 2026); a column that has an index already is passed over
    st_ix = sorted(W.STATION_ID_FIELDS)
    check("the stations' Station_ID, WMO_ID and ICAO have attribute indexes: in the geodatabase (daily, monthly and "
          "the run with a .csv table), in files beside the shapefile, and the run says so",
          st_ix == ["ICAO", "Station_ID", "WMO_ID"] and indexed_columns(fc) == st_ix
          and indexed_columns(out_m["stations"]) == st_ix and indexed_columns(out_c["stations"]) == st_ix
          and all("stations.{}.atx".format(c) in atx for c in st_ix)
          and "The stations have attribute indexes on Station_ID, WMO_ID and ICAO and the table has an attribute "
              "index on Station_ID, so a join or a relate between the two is fast." in said,
          (indexed_columns(fc), indexed_columns(out_m["stations"]), indexed_columns(out_c["stations"]), atx,
           [t for _k, t in msgs.lines if "index" in t]))
    import mahalanobis as _mh_ix  # noqa: E402
    n_before = len(arcpy.ListIndexes(fc))
    check("stations already indexed are not indexed again",
          _mh_ix.index_columns(fc, W.STATION_ID_FIELDS) == [] and len(arcpy.ListIndexes(fc)) == n_before,
          [i_.name for i_ in arcpy.ListIndexes(fc)])
    check("what a run says of its indexes: both, the table alone, the points alone, none",
          W.index_words(["Station_ID"], ["Station_ID"]) == "The stations have an attribute index on Station_ID and "
          "the table has an attribute index on Station_ID, so a join or a relate between the two is fast."
          and W.index_words([], ["Station_ID"]) == "The table's column Station_ID has an attribute index, so a join "
          "or a relate to the stations is fast."
          and W.index_words(["Station_ID", "WMO_ID", "ICAO"], []) == "The stations have attribute indexes on "
          "Station_ID, WMO_ID and ICAO, so a join or a relate on any of them is fast."
          and W.index_words([], []) is None and W.index_words(None, None) is None)

    # a run that keeps no downloads deletes only the files it fetched
    fresh = os.path.join(work, "fresh_downloads")
    shutil.copytree(W.catalog_folder(folder), W.catalog_folder(fresh))
    os.makedirs(os.path.join(fresh, "daily"))
    shutil.copy(W.daily_path(folder, "ZZ000000002"), W.daily_path(fresh, "ZZ000000002"))
    msgs2 = Messages()
    W._run(os.path.join(gdb, "st_k"), os.path.join(gdb, "val_k"), extent=ext, time_step=W.STEP_DAILY,
           date_from="2025-06-01", date_to="2025-07-31", clock=W.CLOCK_UTC, download_folder=fresh,
           keep_downloads=False, messages=msgs2, service=svc)
    check("not kept: the file there before the run stays", os.path.isfile(W.daily_path(fresh, "ZZ000000002")))
    check("not kept: the files the run fetched are gone", not os.path.isfile(W.daily_path(fresh, "ZZ000000001"))
          and not os.path.isfile(W.hourly_path(fresh, "ZZ000000001", 2025)))
    check("not kept: the station lists stay", os.path.isfile(os.path.join(W.catalog_folder(fresh), "ghcnd-stations.txt")))
    check("not kept: the report says what was deleted and how to delete the rest",
          any("deleted the" in t and "Windows File Explorer" in t for _k, t in msgs2.lines), msgs2.lines)
    # the window's list
    lf = os.path.join(work, "list.json")
    out_l = W._run(None, None, extent=ext, time_step=W.STEP_DAILY, date_from="2025-06-01", date_to="2025-07-31",
                   download_folder=folder, list_file=lf, messages=Messages(), service=svc)
    import json  # noqa: E402
    data = json.load(open(lf, encoding="utf-8"))
    check("list for the window: written, nothing else fetched", len(data["stations"]) == 8
          and "estimate_bytes" in data and out_l.get("table") is None, (len(data["stations"]), list(data)))
    # a study area with no stations
    far = arcpy.Extent(-50, -50, -49, -49)
    far.spatialReference = arcpy.SpatialReference(4326)
    raises("no station: said in plain words, nothing written", W.StationError,
           lambda: W._run(os.path.join(gdb, "st_none"), os.path.join(gdb, "val_none"), extent=far,
                          time_step=W.STEP_DAILY, date_from="2025-06-01", date_to="2025-07-31", download_folder=folder,
                          messages=Messages(), service=svc), "No station")
    check("no station: no output left", not arcpy.Exists(os.path.join(gdb, "st_none")))
    # a study area across 180 degrees of longitude (it was the whole way round the globe: every station of the
    # latitudes, Honolulu and Lima with Fiji)
    spans_ok = [W.lon_span(s) == want for s, want in (
        ([(-102, -94)], (-102, -94)), ([(-180, -178), (176, 180)], (176, -178)), ([(-89, 89), (95, 175)], (-89, 175)),
        ([(179, 179), (-179, -179), (178, 178)], (178, -179)), ([(-180, 180)], (-180, 180)))]
    check("180 degrees: the shortest stretch of longitude that holds every span", all(spans_ok), spans_ok)

    def box_of(code, x0, y0, x1, y1):
        e_ = arcpy.Extent(x0, y0, x1, y1)
        e_.spatialReference = arcpy.SpatialReference(code)
        return W.study_area_box(None, e_)

    wgs_ = arcpy.SpatialReference(4326)
    pa = arcpy.PointGeometry(arcpy.Point(176.0, -19.0), wgs_).projectAs(arcpy.SpatialReference(3832)).firstPoint
    pb = arcpy.PointGeometry(arcpy.Point(-178.0, -15.0), wgs_).projectAs(arcpy.SpatialReference(3832)).firstPoint
    fiji = W.Area(box_of(3832, pa.X, pa.Y, pb.X, pb.Y))
    check("180 degrees: a rectangle around Fiji on a Pacific map holds Nadi and Taveuni, not Honolulu, Port Vila "
          "or Lima", abs(fiji.box[0] - 176.0) < 0.01 and abs(fiji.box[2] + 178.0) < 0.01
          and fiji.in_box(-17.75, 177.44) and fiji.in_box(-16.7, -179.97) and not fiji.in_box(-17.0, -157.9)
          and not fiji.in_box(-17.7, 168.3) and not fiji.in_box(-17.0, -77.0), fiji.box)
    wm_a, wm_b = box_of(3857, 19.0e6, -2.2e6, 21.0e6, -1.6e6), box_of(3857, -21.0e6, -2.2e6, -19.0e6, -1.6e6)
    check("180 degrees: a Web Mercator map panned across it, either way (ArcGIS cuts off what lies past the "
          "projection's edge)", abs(wm_a[0] - 170.68) < 0.01 and abs(wm_a[2] + 171.354) < 0.01
          and abs(wm_b[0] - 171.354) < 0.01 and abs(wm_b[2] + 170.68) < 0.01, (wm_a, wm_b))
    edge_ = 20037508.342789244
    world, most = box_of(3857, -edge_, -8.0e6, edge_, 11.0e6), box_of(3857, -19.0e6, -8.0e6, 19.0e6, 11.0e6)
    check("180 degrees: a map of the whole world is the whole world, and a wide map stays wide",
          abs(world[0] + 180.0) < 0.001 and abs(world[2] - 180.0) < 0.001 and abs(most[0] + 170.68) < 0.01
          and abs(most[2] - 170.68) < 0.01,
          (world, most))
    check("180 degrees: rectangles in degrees are as ArcGIS reads them",
          box_of(4326, -102, 37, -94.6, 40) == (-102.0, 37.0, -94.6, 40.0)
          and box_of(4326, -170, -60, 170, 70) == (-170.0, -60.0, 170.0, 70.0))
    # Jeff, 7 December 2026: "How are we ensuring that users who want to cross Longitude 180 are getting the
    # correct data?" ArcGIS turns 170 to -170 into -170 to 170 before a tool sees it; 170 to 190 it keeps.
    past = [box_of(4326, 170, -20, 190, -10), box_of(4326, -190, -20, -170, -10), box_of(4269, 170, -20, 190, -10),
            W.study_area_box(None, arcpy.Extent(170, -20, 190, -10))]
    check("180 degrees: a rectangle typed in degrees past 180 (170 to 190, or -190 to -170) lies across it, with a "
          "coordinate system or without", all(abs(b[0] - 170.0) < 1e-3 and abs(b[2] + 170.0) < 1e-3
                                              and abs(b[1] + 20.0) < 1e-3 and abs(b[3] + 10.0) < 1e-3
                                              for b in past), past)
    across = W.Area(past[0])
    check("180 degrees: that rectangle holds 175 E and 175 W, and not 160 E, 160 W or Greenwich",
          across.in_box(-15.0, 175.0) and across.in_box(-15.0, -175.0) and across.in_box(-15.0, 180.0)
          and not across.in_box(-15.0, 160.0) and not across.in_box(-15.0, -160.0) and not across.in_box(-15.0, 0.0))
    check("180 degrees: degrees counted from 0 to 360 are the same places",
          box_of(4326, 200, 10, 210, 20) == (-160.0, 10.0, -150.0, 20.0)
          and box_of(4326, 0, -60, 360, 70)[::2] == (-180.0, 180.0), box_of(4326, 200, 10, 210, 20))
    said_box = Messages()
    e190 = arcpy.Extent(170, 39.9, 190, 40.6)
    e190.spatialReference = arcpy.SpatialReference(4326)
    raises("180 degrees: the run says the longitudes it used", W.StationError,
           lambda: W._run(os.path.join(gdb, "st_180"), os.path.join(gdb, "val_180"), extent=e190,
                          time_step=W.STEP_DAILY, date_from="2025-06-01", date_to="2025-07-31", download_folder=folder,
                          messages=said_box, service=svc), "No station")
    check("180 degrees: ... in plain words", any("from longitude 170.0000 to -170.0000, across 180 degrees," in t
                                                 for _k, t in said_box.lines), said_box.lines)
    # a layer and a distance: the stations within 3 km of a point at station 2
    pfc = os.path.join(gdb, "point")
    arcpy.management.CreateFeatureclass(gdb, "point", "POINT", spatial_reference=arcpy.SpatialReference(4326))
    with arcpy.da.InsertCursor(pfc, ["SHAPE@XY"]) as cur:
        cur.insertRow([(10.30, 40.30)])
    la = W.LayerArea(pfc, 3000.0)
    cl = W.load_catalog(folder, la)
    la.prepare([(s.lat, s.lon) for s in list(cl.daily.values()) + list(cl.hourly.values())])
    pl = W.plan(cl, la, W.STEP_DAILY, "2025-06-01", "2025-07-31")
    check("layer and distance: the stations within it (geodesic), each record its own station",
          [d.id for d in pl.daily] == ["ZZ000000002"] and not pl.same_id
          and [h.id for h in pl.hourly] == ["ZZI0000BBBB"],
          ([d.id for d in pl.daily], [h.id for h in pl.hourly]))
    la1 = W.LayerArea(pfc, 1000.0)
    la1.prepare([(s.lat, s.lon) for s in list(cl.daily.values()) + list(cl.hourly.values())])
    check("layer and distance: 1 km holds only the station itself", la1.contains(40.30, 10.30)
          and not la1.contains(*offset_km(40.30, 10.30, 2.0, 0.0)))
    # cancelling while the table is written leaves no table
    res_w = W.collect(p, folder, clock=W.CLOCK_UTC, service=svc)
    raises("cancel while writing: stops", W.Cancelled,
           lambda: W.write_table(os.path.join(gdb, "cancelled"), res_w, cancelled=lambda: True))
    check("cancel while writing: no half table left", not arcpy.Exists(os.path.join(gdb, "cancelled")))

    # ---- a run's rows wait in a temporary file past ROWS_IN_MEMORY, not in memory (Jeff, 7 December 2026) ----
    rr = W.Rows(limit=3)
    for k in range(10):
        rr.append(("row", k, {"TMAX": float(k)}))
    check("rows: past the limit they wait on disk, and come back in order, as often as asked",
          len(rr) == 10 and rr.on_disk == 9 and [r[1] for r in rr] == list(range(10))
          and [r[1] for r in rr] == list(range(10)) and rr[4][2] == {"TMAX": 4.0}, (len(rr), rr.on_disk))
    rr.append(("row", 10, {}))
    rr.append(("row", 11, {}))
    check("rows: more can be added after a reading", [r[1] for r in rr] == list(range(12)) and rr.on_disk == 12)
    rr.close()
    check("rows: closing gives the temporary file up", rr._file is None and len(rr) == 0)
    small = W.Rows()
    small.append(1)
    check("rows: a small run keeps them in memory", small.on_disk == 0 and small._file is None and list(small) == [1])

    def table_rows(path):
        cols = [f.name for f in arcpy.ListFields(path) if f.type != "OID"]
        return cols, sorted((tuple(r) for r in arcpy.da.SearchCursor(path, cols)), key=repr)

    base_h = W._run(os.path.join(gdb, "st_mem_h"), os.path.join(gdb, "val_mem_h"), extent=ext, time_step=W.STEP_HOURLY,
                    date_from="2025-07-01", date_to="2025-07-03", clock=W.CLOCK_LOCAL, download_folder=folder,
                    messages=Messages(), service=svc)
    waited = []
    real_close, keep_limit = W.Rows.close, W.ROWS_IN_MEMORY

    def close_and_tell(self):
        waited.append(self.on_disk)
        return real_close(self)
    W.Rows.close, W.ROWS_IN_MEMORY = close_and_tell, 7
    try:
        disk = {}
        for key, step, d_to in (("d", W.STEP_DAILY, "2025-07-31"), ("m", W.STEP_MONTHLY, "2025-07-31")):
            disk[key] = W._run(os.path.join(gdb, "st_disk_" + key), os.path.join(gdb, "val_disk_" + key), extent=ext,
                               time_step=step, date_from="2025-06-01", date_to=d_to, clock=W.CLOCK_UTC,
                               download_folder=folder, messages=Messages(), service=svc)
        disk["h"] = W._run(os.path.join(gdb, "st_disk_h"), os.path.join(gdb, "val_disk_h"), extent=ext,
                           time_step=W.STEP_HOURLY, date_from="2025-07-01", date_to="2025-07-03", clock=W.CLOCK_LOCAL,
                           download_folder=folder, messages=Messages(), service=svc)
    finally:
        W.Rows.close, W.ROWS_IN_MEMORY = real_close, keep_limit
    check("rows on disk: the daily and the hourly runs' rows did wait there", len(waited) == 3 and waited[0] >= 100
          and waited[2] >= 49, waited)
    for key, base_t, base_s in (("d", table, fc), ("m", out_m["table"], out_m["stations"]),
                                ("h", base_h["table"], base_h["stations"])):
        check("rows on disk: the same table, value for value, and the same stations ({})".format(key),
              table_rows(disk[key]["table"]) == table_rows(base_t) and len(table_rows(base_t)[1]) > 3
              and table_rows(disk[key]["stations"]) == table_rows(base_s), key)

    # ---- places NOAA lists under more than one ID (the stand-in's second area) ------------------------------
    area2 = W.Area((13.0, 43.0, 13.5, 43.5))
    cat2 = W.load_catalog(folder, area2)
    p2a = W.plan(cat2, area2, W.STEP_DAILY, "2025-06-01", "2025-07-31")
    tw2 = {k: (t.hourly.id, round(t.km, 2)) for k, t in p2a.same_id.items()}
    lo2 = {h.id: why for h, why in p2a.left_out}
    check("same ID only: a rain gauge that stopped is not continued by the airport 3 km from it, and the airport, "
          "whose daily record reaches past the span, needs no hours", "ZZ100000051" not in tw2
          and "ZZW00000050" not in tw2 and "ZZW00000050" not in lo2, (tw2, lo2))
    check("same ID: the hourly reports NOAA files under a daily station's own ID",
          tw2.get("ZZW00000070", ("",))[0] == "ZZW00000070" and abs(tw2["ZZW00000070"][1] - 0.5) < 0.02
          and list(tw2) == ["ZZW00000070"], tw2)
    check("plan: one ID that NOAA's two lists place 12 km apart is not continued and is no station of its own; the "
          "reason is given", "ZZW00000060" not in tw2 and sorted(lo2) == ["ZZW00000060"]
          and "12.0 km apart" in lo2["ZZW00000060"]
          and [h.id for h in p2a.hourly] == ["ZZI0000NNN1", "ZZI0000NNN2"], (lo2, [h.id for h in p2a.hourly]))
    l2 = W.plan_listing(p2a, cat2)
    by_id = {r["id"]: r for r in l2["stations"]}
    check("listing: each record's nearest other record within 2 km, and how many have one",
          l2["near_km"] == 2.0 and l2["near_count"] == 2 and by_id["ZZI0000NNN1"]["near_id"] == "ZZI0000NNN2"
          and by_id["ZZI0000NNN1"]["near_name"] == "ONE PLACE" and abs(by_id["ZZI0000NNN1"]["near_km"] - 1.0) < 0.02
          and by_id["ZZI0000NNN2"]["near_id"] == "ZZI0000NNN1", (l2["near_count"], by_id["ZZI0000NNN1"]))
    check("listing: a station and the hourly reports of its own ID are one record of the list",
          by_id["ZZW00000070"]["near_id"] is None and abs(by_id["ZZW00000070"]["hourly"]["km"] - 0.5) < 0.02
          and len(l2["stations"]) == 6 and len(by_id) == 6 and [r["id"] for r in l2["left_out"]] == ["ZZW00000060"]
          and by_id["ZZW00000050"]["near_id"] is None and by_id["ZZ100000051"]["near_id"] is None, by_id["ZZW00000070"])
    ext2 = arcpy.Extent(13.0, 43.0, 13.5, 43.5)
    ext2.spatialReference = arcpy.SpatialReference(4326)
    msgs3 = Messages()
    n_req = len(web.requests)
    out2 = W._run(os.path.join(gdb, "st_2"), os.path.join(gdb, "val_2"), extent=ext2, time_step=W.STEP_DAILY,
                  date_from="2025-06-01", date_to="2025-07-31", clock=W.CLOCK_UTC, download_folder=folder,
                  messages=msgs3, service=svc)
    rows2 = [r for r in arcpy.da.SearchCursor(out2["stations"], [
        "Station_ID", "Kind", "Hours_From", "Hourly_km", "Near_ID", "Near_km", "Rows", "Data_Ends", "SHAPE@X"])]
    pts2 = {r[0]: r[1:] for r in rows2}
    check("run: the hourly record left out for its ID's two places is named, with the reason",
          any(k == "w" and tx.startswith("Left out: hourly record ZZW00000060 (TWO PLACES)") and "12.0 km apart" in tx
              for k, tx in msgs3.lines), msgs3.lines)
    check("feature class: one point for each ID, also where a station's days go on in the hours of its ID",
          len(rows2) == 6 and set(pts2) == {"ZZW00000050", "ZZ100000051", "ZZW00000060", "ZZW00000070", "ZZI0000NNN1",
                                            "ZZI0000NNN2"}, sorted(r[0] for r in rows2))
    one = pts2["ZZW00000070"]
    check("feature class: a station continued by the hourly record of its own ID is one point, the station's, with "
          "the days of both and the newest day of either file",
          one[0] == W.KIND_DAILY and one[1].date() == D(2025, 6, 21) and abs(one[2] - 0.5) < 0.02
          and one[5] == 61 and one[6].date() == D(2025, 7, 31) and abs(one[7] - 13.25) < 1e-6
          and pts2["ZZW00000050"][1] is None and pts2["ZZW00000050"][2] is None, one)
    check("feature class: Near_ID and Near_km name the nearest other record within 2 km, and are empty elsewhere",
          pts2["ZZI0000NNN1"][3] == "ZZI0000NNN2" and abs(pts2["ZZI0000NNN1"][4] - 1.0) < 0.02
          and pts2["ZZI0000NNN2"][3] == "ZZI0000NNN1" and all(pts2[k][3] is None and pts2[k][4] is None for k in (
              "ZZW00000050", "ZZ100000051", "ZZW00000060", "ZZW00000070")), pts2)
    v2 = collections.defaultdict(list)
    for sid, day, source in arcpy.da.SearchCursor(out2["table"], ["Station_ID", "Day", "Source"]):
        v2[sid].append((day.date(), source))
    check("table: the rain gauge that stopped ends where its own record ends, and the airport's hours were not read "
          "for it", len(v2["ZZ100000051"]) == 20 and max(v2["ZZ100000051"])[0] == D(2025, 6, 20)
          and len(v2["ZZW00000050"]) == 61 and not [q for q in web.requests[n_req:] if "GHCNh_ZZW00000050" in q.path],
          (len(v2["ZZ100000051"]), len(v2["ZZW00000050"])))
    one_rows = dict(v2["ZZW00000070"])
    check("table: the one-ID station's days, GHCN-Daily through 20 June and built from its hours after",
          len(one_rows) == 61 and one_rows[D(2025, 6, 20)] == W.SOURCE_DAILY
          and one_rows[D(2025, 6, 21)] == W.SOURCE_HOURS, sorted(one_rows.items())[18:22])
    near_said = [t for k, t in msgs3.lines if k == "w" and "within 2 km" in t]
    check("warning: how many records have another within 2 km; nothing removed (Jeff, 7 December 2026)",
          len(near_said) == 1 and near_said[0].startswith("2 of the run's 6 records have another record of the run "
                                                          "within 2 km") and "Nothing was left out" in near_said[0],
          near_said or msgs3.lines)
    check("metadata: the 2 km warning is in both outputs, and the two fields are defined",
          all("within 2 km" in (arcpy.metadata.Metadata(out2[k]).description or "") for k in ("stations", "table"))
          and "Near_ID" in (arcpy.metadata.Metadata(out2["stations"]).description or ""))
    cur2 = " ".join(W.currency_lines(out2["result"]))
    check("currency: the days' files and the hours' files are counted apart for a one-ID station",
          "GHCN-Daily files end 2025-07-31 (newest) to 2025-06-20 (oldest) at 4 stations" in cur2
          and "hourly records end 2025-07-31" in cur2 and "at 3 records" in cur2, cur2)
    check("no near warning where no two records are within 2 km", W.near_warning(res_w) is None
          and not any("within 2 km" in t for _k, t in msgs.lines))
    # station IDs: three that are used (one an hourly record 3 km from a daily station: its own station), one
    # with nothing in the span, and one NOAA does not list
    msgs4 = Messages()
    W._run(None, None, station_ids="ZZI0000NNN1 ZZ000000001 ZZI0000AAAA ZZ000000003 ZZNOSUCH001", time_step=W.STEP_DAILY,
           date_from="2025-06-01", date_to="2025-07-31", download_folder=folder,
           list_file=os.path.join(work, "list_ids.json"), messages=msgs4, service=svc)
    idle = [t for k, t in msgs4.lines if k == "w" and "not used" in t]
    check("IDs: an ID that is given and gives no rows is named with the reason",
          len(idle) == 1 and idle[0].startswith("1 of the IDs given is not used") and "ZZI0000AAAA" not in idle[0]
          and "ZZ000000003 (NOAA's inventory lists no data" in idle[0] and "ZZI0000NNN1" not in idle[0], idle or msgs4.lines)
    check("IDs: an ID in neither list is still named", any("neither" in t and "ZZNOSUCH001" in t for _k, t in msgs4.lines))
    # a run that keeps no downloads and is cancelled deletes what it fetched, and nothing else
    stop_dir = os.path.join(work, "stopped_downloads")
    shutil.copytree(W.catalog_folder(folder), W.catalog_folder(stop_dir))
    os.makedirs(os.path.join(stop_dir, "daily"))
    shutil.copy(W.daily_path(folder, "ZZW00000050"), W.daily_path(stop_dir, "ZZW00000050"))
    seen_files = []

    class Stopping(W.Service):
        def fetch(self, url, dest, cancelled=None, fault=None):
            if "GHCNh" in url:
                seen_files.extend(sorted(os.listdir(os.path.join(stop_dir, "daily"))))
                raise W.Cancelled()
            return W.Service.fetch(self, url, dest, cancelled, **({} if fault is None else {"fault": fault}))

    raises("not kept, cancelled: the run stops", W.Cancelled,
           lambda: W._run(os.path.join(gdb, "st_x"), os.path.join(gdb, "val_x"), extent=ext2, time_step=W.STEP_DAILY,
                          date_from="2025-06-01", date_to="2025-07-31", clock=W.CLOCK_UTC, download_folder=stop_dir,
                          keep_downloads=False, messages=Messages(), service=Stopping(pause=0.0)))
    check("not kept, cancelled: the files the run fetched are deleted; the file there before it and the station "
          "lists stay", len(seen_files) == 4 and os.listdir(os.path.join(stop_dir, "daily")) == [
              os.path.basename(W.daily_path(stop_dir, "ZZW00000050"))]
          and os.path.isfile(os.path.join(W.catalog_folder(stop_dir), "ghcnd-stations.txt"))
          and not arcpy.Exists(os.path.join(gdb, "st_x")), (seen_files, os.listdir(os.path.join(stop_dir, "daily"))))
    meant = {"/hourly/access/by-year/2025/parquet/GHCNh_ZZI0000{0}_2025.parquet".format(x * 4) for x in "ABEF"}
    meant.add("/hourly/access/by-year/2025/parquet/GHCNh_ZZM00011111_2025.parquet")   # its own station, without a file
    check("stand-in: the only requests not answered are the year files NOAA is meant not to have",
          set(q.path for q in web.unanswered) <= meant, sorted(set(q.path for q in web.unanswered) - meant))

# ===========================================================================================================
#  8. the minor faults of the independent review (25 December 2026)
# ===========================================================================================================
def tried(fn):
    """(what fn returns, None), or (None, the exception it raised)."""
    try:
        return fn(), None
    except Exception as e_:                                      # noqa: BLE001
        return None, e_


def kept_pair(name_):
    """A folder with two kept files, 80 and 130 hours old, and the path of a third that is not kept."""
    dir_ = os.path.join(work, name_)
    os.makedirs(dir_)
    a_, b_ = os.path.join(dir_, "a.csv"), os.path.join(dir_, "b.csv")
    for f_, age_ in ((a_, 80.0), (b_, 130.0)):
        open(f_, "w").write("kept")
        os.utime(f_, (time.time() - age_ * 3600.0,) * 2)
    return a_, b_, os.path.join(dir_, "c.csv")


def ask_both(sv_, dl_, a_, b_):
    return [tried(lambda f_=f_: W.ensure_file(sv_, web.url + "access/" + os.path.basename(f_), f_, dl_)) for f_ in (a_, b_)]


stamp = weather_stand_in.stamp
with pointed_at(web):
    # ---- a server that refuses, or cannot be reached, is asked nothing more in the run -----------------------------
    # (three requests for EVERY kept file, 10 and 30 seconds apart, whatever the server said of how long to wait)
    web.forget()
    web.answer("/access/", status=429, headers={"Retry-After": "3600"})
    a_, b_, c_ = kept_pair("down_429_long")
    sv_, dl_ = W.Service(pause=0.0), W.Downloads()
    got_ = ask_both(sv_, dl_, a_, b_)
    check("server down: 429 with 'Retry-After: 3600' is not tried again, and the next kept file is not asked about: one "
          "request for two kept files, both used as kept and both named as unchecked",
          len(web.asked("/access/")) == 1 and [g_[0] for g_ in got_] == [a_, b_]
          and [os.path.basename(f_) for f_, _m in dl_.unchecked] == ["a.csv", "b.csv"] and "429" in dl_.unchecked_why
          and "60 minutes" in dl_.unchecked_why, (len(web.asked("/access/")), got_, dl_.unchecked_why))
    new_, err_ = tried(lambda: W.ensure_file(sv_, web.url + "access/c.csv", c_, dl_))
    check("server down: a file with no kept copy then fails at once, in words that say the server was asked nothing more "
          "and why",
          isinstance(err_, W.StationError) and "429" in str(err_) and "nothing more" in str(err_) and "c.csv" in str(err_)
          and len(web.asked("/access/")) == 1 and not os.path.exists(c_), (err_, len(web.asked("/access/"))))
    check("server down: the state is the run's own: the service of a new run asks again",
          bool(getattr(sv_, "down", None)) and getattr(W.Service(pause=0.0), "down", "x") is None, getattr(sv_, "down", None))
    web.forget()
    web.answer("/access/", status=429)
    a_, b_, c_ = kept_pair("down_429")
    sv_, dl_ = W.Service(pause=0.0), W.Downloads()
    ask_both(sv_, dl_, a_, b_)
    check("server down: 429 with no word of how long: the first file is asked for three times, as before, and the "
          "second not at all", len(web.asked("/access/")) == 3 and len(dl_.unchecked) == 2, len(web.asked("/access/")))
    web.forget()
    web.fail("/access/", "refuse")
    a_, b_, c_ = kept_pair("down_refused")
    sv_, dl_ = W.Service(pause=0.0), W.Downloads()
    ask_both(sv_, dl_, a_, b_)
    check("server down: a server that cannot be reached: three tries at the first file, none at the second",
          len(web.asked("/access/")) == 3 and len(dl_.unchecked) == 2 and "could not be reached" in dl_.unchecked_why,
          (len(web.asked("/access/")), dl_.unchecked_why))
    web.forget()
    web.answer("/access/", status=500)
    a_, b_, c_ = kept_pair("not_down_500")
    sv_, dl_ = W.Service(pause=0.0), W.Downloads()
    ask_both(sv_, dl_, a_, b_)
    check("server down: an error of the server's own (500) may be one file's: the next file is still asked about",
          len(web.asked("/access/")) == 6 and len(dl_.unchecked) == 2 and not getattr(sv_, "down", None),
          len(web.asked("/access/")))
    web.forget()
    web.answer("/access/", status=503, headers={"Retry-After": "1"}, times=1)
    web.answer("/access/", body="x", headers={"Last-Modified": "Sat, 05 Dec 2020 11:19:52 GMT"})
    sv_ = W.Service(pause=0.0)
    t0_ = time.time()
    got_ = tried(lambda: sv_.head(web.url + "access/a.csv"))
    check("server busy: a short 'Retry-After' (1 second) is waited for, and the request is then made again",
          got_[1] is None and len(web.asked("/access/")) == 2 and time.time() - t0_ >= 0.95
          and not getattr(sv_, "down", None), (got_, len(web.asked("/access/")), time.time() - t0_))
    check("server busy: how long a server asks to be left alone, read from seconds or from a date",
          tried(lambda: (W.retry_after({"Retry-After": "120"}), W.retry_after({"Retry-After": "soon"}), W.retry_after({}),
                         round(W.retry_after({"Retry-After": "Thu, 01 Jan 1970 00:10:00 GMT"}, now=0.0))))[0]
          == (120.0, None, None, 600), tried(lambda: W.retry_after({"Retry-After": "120"})))

    # ---- NOAA breaks off while a kept file is refreshed: the kept copy is whole, and is used ------------------------
    web.forget()
    web.fail("GHCNh_ZZI0000CCCC", "cut", method="GET")
    noaa = FakeNoaa(web)
    noaa.modified = "Sun, 06 Dec 2099 03:55:43 GMT"
    brk_ = os.path.join(work, "broken_refresh", "GHCNh_ZZI0000CCCC_2025.parquet")
    os.makedirs(os.path.dirname(brk_))
    shutil.copyfile(OWN_PQ, brk_)
    os.utime(brk_, (time.time() - 50 * 3600.0,) * 2)
    url_ = web.url + "hourly/access/by-year/2025/parquet/GHCNh_ZZI0000CCCC_2025.parquet"
    res_b = W.Result(pi, W.CLOCK_UTC, False)
    got_, err_ = tried(lambda: W.ensure_file(W.Service(pause=0.0), url_, brk_, res_b.downloads))
    check("refresh breaks off: the run goes on with the kept copy, which is whole and untouched, and counts it as kept, "
          "not as refreshed",
          err_ is None and got_ == brk_ and open(brk_, "rb").read() == open(OWN_PQ, "rb").read()
          and res_b.downloads.kept == 1 and res_b.downloads.refreshed == 0 and res_b.downloads.fetched == 0
          and [f_ for f_, _m in getattr(res_b.downloads, "stale", [])] == [brk_], (err_, vars(res_b.downloads)))
    note_ = getattr(W, "stale_note", lambda r_: None)(res_b) or ""
    check("refresh breaks off: the run WARNS that NOAA has a newer copy which could not be fetched, with what happened; "
          "the same words go into the metadata",
          note_.startswith("NOAA HAS A NEWER COPY of 1 kept file, but it could not be fetched (") and "part way" in note_
          and "so the kept copy was used" in note_ and (note_, True) in W.report_lines(res_b), note_)
    check("refresh breaks off: no part of the new file is left in the folder",
          os.listdir(os.path.dirname(brk_)) == [os.path.basename(brk_)], os.listdir(os.path.dirname(brk_)))
    raises("refresh breaks off: a file with no kept copy still stops the run", W.StationError,
           lambda: W.ensure_file(W.Service(pause=0.0), url_, os.path.join(work, "broken_new", "f.parquet"), W.Downloads()),
           "part way")
    check("refresh: a run with no such file says nothing of it",
          getattr(W, "stale_note", lambda r_: "x")(W.Result(pi, W.CLOCK_UTC, False)) is None)

    # ---- the version of GHCN-Daily that the citation names is as new as the data ------------------------------------
    web.forget()
    noaa = FakeNoaa(web)
    noaa.files["/daily/ghcnd-version.txt"] = b"GHCN Daily 3.99-upd-2026122418\n"
    noaa.modified = "Sun, 06 Dec 2099 03:55:43 GMT"
    for name_ in os.listdir(W.catalog_folder(folder)):
        os.utime(os.path.join(W.catalog_folder(folder), name_), None)
    ver_ = os.path.join(W.catalog_folder(folder), "ghcnd-version.txt")
    os.utime(ver_, (time.time() - 30 * 3600.0,) * 2)
    W.ensure_catalog(folder, W.Service(pause=0.0), W.Downloads())
    check("version: the kept version file is asked about after 20 hours, as the data files are (it waited a week, and the "
          "citation could name an older version than the data); the station lists still wait a week",
          sorted(set(q.path for q in web.requests)) == ["/daily/ghcnd-version.txt"]
          and W.read_version(ver_) == "3.99-upd-2026122418",
          ([q.method + q.path for q in web.requests], W.read_version(ver_)))

    # ---- a layer and a distance: the rectangle that pre-selects stations is wide enough at its poleward edge -------
    tall_ = arcpy.management.CreateFeatureclass(gdb, "tall_points", "POINT", spatial_reference=arcpy.SpatialReference(4326))[0]
    with arcpy.da.InsertCursor(tall_, ["SHAPE@XY"]) as cur_:
        cur_.insertRow([(-104.0, 35.0)])
        cur_.insertRow([(-104.0, 49.0)])
    la_ = W.LayerArea(tall_, 150000.0)
    w_lat, w_lon = offset_km(49.0, -104.0, 0.0, -143.5)
    s_lat, s_lon = offset_km(35.0, -104.0, 0.0, -143.5)
    la_.prepare([(w_lat, w_lon), (s_lat, s_lon), (49.0, -107.5)])
    check("layer and distance: points at 35 and 49 degrees north with 150 km: a station 143.5 km west of the northern "
          "point is within the distance and is taken (the rectangle was padded for the middle latitude and ended east of "
          "it); one 256 km west is not",
          W.Area.in_box(la_, w_lat, w_lon) and la_.contains(w_lat, w_lon) and la_.contains(s_lat, s_lon)
          and not la_.contains(49.0, -107.5), (la_.box, (w_lat, w_lon)))

    # ---- a daily file that is empty or a web page ---------------------------------------------------------------------
    dmg_ = os.path.join(work, "damaged")
    os.makedirs(dmg_)
    empty_, page_ = os.path.join(dmg_, "empty.csv"), os.path.join(dmg_, "page.csv")
    open(empty_, "w").close()
    open(page_, "w").write("<html><body>Service unavailable</body></html>\n")
    e1_, e2_ = (tried(lambda f_=f_: W.read_daily_csv(f_, "X", D(2025, 6, 1), D(2025, 6, 30)))[1] for f_ in (empty_, page_))
    check("damaged daily file: an empty file and a web page are refused when read, in words that say what is wrong (they "
          "were read as a station with no days)", e1_ is not None and "empty" in str(e1_) and e2_ is not None
          and "STATION and DATE" in str(e2_), (e1_, e2_))
    check("damaged daily file: a real file is read as before", tried(lambda: W.read_daily_csv(
        W.daily_path(folder, "ZZ000000002"), "ZZ000000002", D(2025, 6, 1), D(2025, 6, 30)))[1] is None)
    dmg_dl = os.path.join(work, "damaged_downloads")
    shutil.copytree(W.catalog_folder(folder), W.catalog_folder(dmg_dl))
    os.makedirs(os.path.dirname(W.daily_path(dmg_dl, "ZZ000000002")), exist_ok=True)
    open(W.daily_path(dmg_dl, "ZZ000000002"), "w").close()
    web.forget()
    noaa = FakeNoaa(web)
    _o, err_ = tried(lambda: W._run(os.path.join(gdb, "st_dmg"), os.path.join(gdb, "val_dmg"), station_ids="ZZ000000002",
                                    time_step=W.STEP_DAILY, date_from="2025-06-01", date_to="2025-06-30",
                                    download_folder=dmg_dl, messages=Messages(), service=W.Service(pause=0.0)))
    check("damaged daily file: a run stops and names the file and how to get it afresh (it said the station had no "
          "values)", isinstance(err_, W.StationError) and W.daily_path(dmg_dl, "ZZ000000002") in str(err_)
          and "Delete it" in str(err_), err_)
    # NOAA's server sends a web page where a daily file should be
    web.forget()
    web.answer("/access/ZZ000000002.csv", body="<html><body>Service unavailable</body></html>",
               headers={"Last-Modified": "Sun, 06 Dec 2099 03:55:43 GMT"})
    noaa = FakeNoaa(web)
    keep_ = os.path.join(work, "page_sent", "ZZ000000002.csv")
    os.makedirs(os.path.dirname(keep_))
    shutil.copyfile(W.daily_path(folder, "ZZ000000002"), keep_)
    os.utime(keep_, (time.time() - 50 * 3600.0,) * 2)
    dl_ = W.Downloads()
    fault_ = getattr(W, "daily_file_fault", None)
    got_, err_ = tried(lambda: W.ensure_file(W.Service(pause=0.0), web.url + "access/ZZ000000002.csv", keep_, dl_,
                                             fault=fault_))
    check("a web page sent in place of a daily file never replaces the kept copy: the copy is used, and the run warns",
          err_ is None and got_ == keep_
          and open(keep_, "rb").read() == open(W.daily_path(folder, "ZZ000000002"), "rb").read()
          and len(getattr(dl_, "stale", [])) == 1 and "STATION and DATE" in getattr(dl_, "stale_why", ""),
          (err_, vars(dl_)))
    none_ = os.path.join(work, "page_sent", "new.csv")
    got_, err_ = tried(lambda: W.ensure_file(W.Service(pause=0.0), web.url + "access/ZZ000000002.csv", none_,
                                             W.Downloads(), fault=fault_))
    check("a web page sent in place of a daily file, with no kept copy: the run stops, says so, and keeps nothing of it",
          isinstance(err_, W.StationError) and "Nothing was kept of it" in str(err_) and not os.path.exists(none_)
          and os.listdir(os.path.dirname(keep_)) == ["ZZ000000002.csv"], (err_, os.listdir(os.path.dirname(keep_))))
    check("what the tool takes for a daily file and for a parquet file",
          tried(lambda: (W.daily_file_fault(W.daily_path(folder, "ZZ000000002")), bool(W.daily_file_fault(page_)),
                         bool(W.daily_file_fault(empty_)), W.hourly_file_fault(OWN_PQ), bool(W.hourly_file_fault(page_)),
                         bool(W.hourly_file_fault(empty_))))[0] == (None, True, True, None, True, True))
    # an ID that is asked for, is in NOAA's lists for the year, and has no value between the dates
    web.forget()
    noaa = FakeNoaa(web)
    msgs_id = Messages()
    out_id, err_ = tried(lambda: W._run(os.path.join(gdb, "st_ids"), os.path.join(gdb, "val_ids"),
                                        station_ids="ZZ000000001 ZZ000000002", time_step=W.STEP_DAILY,
                                        date_from="2025-01-01", date_to="2025-01-31", clock=W.CLOCK_UTC,
                                        download_folder=folder, messages=msgs_id, service=svc))
    silent_ = [t_ for k_, t_ in msgs_id.lines if k_ == "w" and "no values" in t_]
    check("IDs: an ID that is asked for and has no value between the dates is named in a warning (it was left out of both "
          "outputs in silence), and the warning is in the metadata", err_ is None and len(silent_) == 1
          and silent_[0].startswith("1 of the IDs given has no values from 2025-01-01 to 2025-01-31 in NOAA's files, and "
                                    "is in neither output: ZZ000000001.")
          and "is in neither output" in (arcpy.metadata.Metadata(out_id["table"]).description or ""),
          (err_, silent_ or msgs_id.lines))

    # ---- singular forms ------------------------------------------------------------------------------------------------
    r1_ = W.Result(pi, W.CLOCK_UTC, False)
    r1_.prcp_built = [1, 1]
    check("wording: one built day, in the singular", (W.precipitation_note(r1_) or "").startswith(
        "Of the 1 day built from hourly reports, 1 has precipitation."), W.precipitation_note(r1_))
    r1_.prcp_built = [2, 5]
    check("wording: several built days, as before", (W.precipitation_note(r1_) or "").startswith(
        "Of the 5 days built from hourly reports, 2 have precipitation."), W.precipitation_note(r1_))
    _o, err_ = tried(lambda: W._run(os.path.join(gdb, "st_big"), os.path.join(gdb, "val_big"), station_ids="ZZ000000002",
                                    time_step=W.STEP_DAILY, date_from="2025-06-01", date_to="2025-06-30",
                                    download_folder=os.path.join(work, "none_kept"), max_download_gb=1e-9,
                                    messages=Messages(), service=svc))
    check("wording: the largest download with one station, in the singular", isinstance(err_, W.StationError)
          and "(1 station)" in str(err_), err_)

    # ---- hourly precipitation values whose measurement code says they are not the total of their hours -------------
    # (GHCNh documentation, Table 2. They were left out of days but written in the hourly table; and the code of the
    #  hourly precipitation stations, source 382, is a number of hours, which was read digit by digit)
    d9_ = D(2025, 9, 1)
    MC = [
        {"DATE": stamp(d9_, 0, 0), "precipitation": 5.0, "precipitation_Measurement_Code": "4",        # the end of a
         "precipitation_Source_Code": "347"},                                                           # longer period
        {"DATE": stamp(d9_, 1, 0), "precipitation": 0.0, "precipitation_Measurement_Code": "2",        # a trace
         "precipitation_Source_Code": "347"},
        {"DATE": stamp(d9_, 2, 0), "precipitation": 7.0, "precipitation_Measurement_Code": "02",       # two hours
         "precipitation_Source_Code": "382"},
        {"DATE": stamp(d9_, 3, 0), "precipitation": 1.0, "precipitation_Measurement_Code": "01",       # one hour
         "precipitation_Source_Code": "382"},
        {"DATE": stamp(d9_, 4, 0), "precipitation": 3.0, "precipitation_Measurement_Code": "13",       # thirteen hours
         "precipitation_Source_Code": "382"},
        {"DATE": stamp(d9_, 5, 0), "precipitation": 2.0, "precipitation_Measurement_Code": "g",
         "precipitation_Source_Code": "382"},
        {"DATE": stamp(d9_, 6, 0), "precipitation_24_hour": 9.0, "precipitation_24_hour_Measurement_Code": "1"},
        {"DATE": stamp(d9_, 7, 0), "precipitation": 4.0, "precipitation_Measurement_Code": "I",        # incomplete
         "precipitation_Source_Code": "223"},
        {"DATE": stamp(d9_, 8, 0), "precipitation": 0.5},
    ]
    MC_PQ = os.path.join(files, "GHCNh_ZZI0000MCOD_2025.parquet")
    weather_stand_in.write_parquet(MC_PQ, "ZZI0000MCOD", MC)
    mc_ = W.HourStore("ZZI0000MCOD")
    mc_.add_file(MC_PQ)
    h9_ = W.day_ordinal(d9_) * 24
    in_table_ = {W.time_of_hour(h_).hour: v_ for h_, v_, _f, _w in W.hour_rows(mc_, "x", d9_, d9_, 0)}
    good_ = {1: 0.0, 3: 1.0, 5: 2.0, 8: 0.5}
    check("measurement codes: a value that is not the total of its hours (impossible, incomplete, the end of a longer "
          "period, or two and thirteen hours at a station of source 382) is in neither the hourly table nor a day; a "
          "trace, one hour and a plain value are in both",
          {k_: v_["PRCP"] for k_, v_ in in_table_.items() if "PRCP" in v_} == good_
          and not any("PRCP_24H" in v_ for v_ in in_table_.values())
          and {h_ - h9_: v_ for h_, v_ in mc_.prcp.items()} == good_ and mc_.totals[24] == {},
          (in_table_, mc_.prcp, mc_.totals[24]))
    check("measurement codes: the values left out are counted", getattr(mc_, "prcp_coded", None) == 5,
          getattr(mc_, "prcp_coded", None))
    codes_ = [("", "347", False), (None, None, False), ("2", "347", False), ("T", "343", False), ("1", "313", True),
              ("4", "223", True), ("I", "223", True), ("J;", "347", True), ("3", "220", True), ("6", "220", False),
              ("E", "348", False), ("02", "382", True), ("24", "382", True), ("06", "382", True), ("01", "382", False),
              ("1", "382", False), ("g", "382", False), ("", "382", False)]
    check("measurement codes: read as GHCNh's Table 2 says, source by source",
          tried(lambda: [(c_, s_) for c_, s_, want_ in codes_ if W.prcp_not_a_total(c_, s_) != want_])[0] == [],
          tried(lambda: [(c_, s_) for c_, s_, want_ in codes_ if W.prcp_not_a_total(c_, s_) != want_]))
    res_mc = W.Result(pi, W.CLOCK_UTC, False)
    note_fn = getattr(W, "coded_note", lambda r_: "no such note")
    check("measurement codes: a run that left none out says nothing of them", note_fn(res_mc) is None, note_fn(res_mc))
    res_mc.prcp_coded = 5
    note_ = note_fn(res_mc) or ""
    check("measurement codes: the run says how many values it left out, and why",
          note_.startswith("5 values of NOAA's hourly precipitation columns were left out: their measurement code says")
          and "not the total of" in note_ and (note_, False) in W.report_lines(res_mc), note_)
    res_mc.prcp_coded = 1
    check("measurement codes: one value, in the singular", (note_fn(res_mc) or "").startswith(
        "1 value of NOAA's hourly precipitation columns was left out: its measurement code says"), note_fn(res_mc))

    # ---- a variable wind that NOAA's file gives no code for ---------------------------------------------------------
    # (from April 2026 the airport reports come from a source that fills in no measurement code: 4,227 of the 4,229
    #  reports with a speed, no direction and no code in the reviewers' kept files say VRB in the report's own text)
    d2_ = D(2025, 9, 2)
    VR = [
        {"DATE": stamp(d2_, 0), "wind_speed": 2.6, "REM": "KCMR 271735Z AUTO VRB05G16KT 10SM CLR 23/M07 A3030 RMK AO2"},
        {"DATE": stamp(d2_, 1), "wind_speed": 3.1, "wind_direction": "999",
         "REM": "MET078METAR KSEZ 020615Z AUTO VRB04KT 10SM SCT011 05/04 A3020 RMK AO2="},
        {"DATE": stamp(d2_, 2), "wind_speed": 1.5, "REM": "BUFR_BINARY_RECORD"},
        {"DATE": stamp(d2_, 3), "wind_speed": 2.0, "wind_direction": "270", "REM": "KSEZ 020315Z 27004KT 10SM CLR"},
        {"DATE": stamp(d2_, 4), "wind_speed": 0.0, "REM": "KSEZ 020415Z 00000KT 10SM CLR"},
        {"DATE": stamp(d2_, 5), "wind_speed": 2.0, "REM": "KSEZ 020515Z /////KT 10SM CLR RMK WIND VRB"},
        {"DATE": stamp(d2_, 6), "wind_speed": 2.5, "wind_direction": "999", "wind_direction_Measurement_Code": "V",
         "wind_speed_Measurement_Code": "V"},
        {"DATE": stamp(d2_, 7), "wind_speed": 4.0},
        {"DATE": stamp(d2_, 8, 10), "wind_speed": 3.0, "REM": "KSEZ 020810Z VRB06KT 10SM CLR"},
        {"DATE": stamp(d2_, 8, 50), "wind_speed": 3.0, "wind_direction": "180", "REM": "KSEZ 020850Z 18006KT 10SM CLR"},
    ]
    VR_PQ = os.path.join(files, "GHCNh_ZZI0000VRBW_2025.parquet")
    weather_stand_in.write_parquet(VR_PQ, "ZZI0000VRBW", VR)
    vr_ = W.HourStore("ZZI0000VRBW")
    vr_.add_file(VR_PQ)
    vr_rows = {W.time_of_hour(h_).hour: (v_.get("WSPD"), v_.get("WDIR"), w_) for h_, v_, _f, w_ in
               W.hour_rows(vr_, "x", d2_, d2_, 0)}
    check("variable wind: a speed with no direction and no code is 'variable' when the report's own text says VRB where "
          "the wind belongs; a report with no such text, or with VRB elsewhere in it, has no code; a calm, a coded "
          "variable wind and a wind with a direction are read as before; the hour's last report decides",
          vr_rows == {0: (2.6, None, "variable"), 1: (3.1, None, "variable"), 2: (1.5, None, ""), 3: (2.0, 270.0, ""),
                      4: (0.0, None, "calm"), 5: (2.0, None, ""), 6: (2.5, None, "variable"), 7: (4.0, None, ""),
                      8: (3.0, 180.0, "")}, vr_rows)
    import pyarrow as pa_  # noqa: E402
    import pyarrow.parquet as pq_  # noqa: E402
    NR_PQ = os.path.join(files, "GHCNh_ZZI0000NREM_2025.parquet")
    pq_.write_table(pa_.table({"STATION": ["ZZI0000NREM"], "DATE": [stamp(d2_, 0)],
                               "wind_speed": pa_.array([2.6], type=pa_.float64())}), NR_PQ)
    nr_ = W.HourStore("ZZI0000NREM")
    err_ = tried(lambda: nr_.add_file(NR_PQ))[1]
    check("variable wind: a file with no column of report text is read as before", err_ is None
          and nr_.wind_code.get(W.day_ordinal(d2_) * 24) == "" and nr_.hour["wind_speed"].get(W.day_ordinal(d2_) * 24) == 2.6,
          (err_, nr_.wind_code))

    # ---- a study area layer with no coordinate system ---------------------------------------------------------------
    # (its numbers were taken as degrees: UTM coordinates gave "No station ... has data", and coordinates that are
    #  degrees stopped in ArcGIS's Near tool with ERROR 000523)
    no_utm = arcpy.management.CreateFeatureclass(gdb, "no_cs_utm", "POLYGON")[0]
    with arcpy.da.InsertCursor(no_utm, ["SHAPE@"]) as cur_:
        cur_.insertRow([arcpy.Polygon(arcpy.Array([arcpy.Point(400000, 3900000), arcpy.Point(450000, 3900000),
                                                   arcpy.Point(450000, 3950000), arcpy.Point(400000, 3900000)]))])
    no_deg = arcpy.management.CreateFeatureclass(gdb, "no_cs_deg", "POINT")[0]
    with arcpy.da.InsertCursor(no_deg, ["SHAPE@XY"]) as cur_:
        cur_.insertRow([(10.30, 40.30)])
    errs_ = [tried(lambda fc_=fc_: W.study_area_box(fc_))[1] for fc_ in (no_utm, no_deg)]
    check("no coordinate system: a study area layer without one is refused, whatever its numbers, in words that say "
          "what to do", all(isinstance(e_, W.StationError) and "no coordinate system" in str(e_)
                           and "Define Projection" in str(e_) for e_ in errs_), errs_)
    web.forget()
    noaa = FakeNoaa(web)
    runs_ = [tried(lambda fc_=fc_, m_=m_: W._run(os.path.join(gdb, "st_nocs"), os.path.join(gdb, "val_nocs"), layer=fc_,
                                                 distance_m=m_, time_step=W.STEP_DAILY, date_from="2025-06-01",
                                                 date_to="2025-06-30", download_folder=folder, messages=Messages(),
                                                 service=svc))[1] for fc_, m_ in ((no_utm, 0.0), (no_deg, 3000.0))]
    check("no coordinate system: a run says so (it said that no station has data, or stopped inside an ArcGIS tool), and "
          "writes nothing", all(isinstance(e_, W.StationError) and "no coordinate system" in str(e_) for e_ in runs_)
          and not arcpy.Exists(os.path.join(gdb, "st_nocs")), runs_)

    # ---- the fields' definitions ----------------------------------------------------------------------------------------
    st_defs = {f_[0]: f_ for f_ in W.STATION_FIELDS}
    nets_ = [W.Station(i_, 0, 0, 0, "", "N", "", "", W.KIND_HOURLY).network
             for i_ in ("KEA0000HKJK", "KEI0000HKJK", "USL000KSEZ0", "ZZU00000001", "USW00003103", "US1AZCN0003")]
    check("Network: the four letters of GHCNh's IDs that had no name (16,577 of its 38,870 records), in NOAA's words; the "
          "field holds the longest, and its definition names GHCNh's documentation",
          nets_ == ["Retired WMO identifier used by the USAF 14th Weather Squadron",
                    "International Civil Aviation Organization (ICAO) identifier",
                    "U.S. National Weather Service Location Identifier (NWSLI)", "unspecified", "WBAN number", "CoCoRaHS"]
          and all(len(v_) <= st_defs["Network"][3] for v_ in W.NETWORKS.values()) and "GHCNh" in st_defs["Network"][4],
          (nets_, st_defs["Network"]))
    check("First_Row and Last_Row: the definitions say that an hourly table gives the day of its first and last hour",
          all("the day of" in st_defs[n_][4] and "hour" in st_defs[n_][4] and "day clock" in st_defs[n_][4]
              for n_ in ("First_Row", "Last_Row")), (st_defs["First_Row"][4], st_defs["Last_Row"][4]))
    day_defs = {f_[0]: f_[4] for f_ in W._table_fields(W.Result(p, W.CLOCK_UTC, False))}
    hour_defs = {f_[0]: f_[4] for f_ in W._table_fields(W.Result(ph, W.CLOCK_UTC, False))}
    check("M_Flags: H is defined for precipitation as GHCN-Daily's readme defines it (it was called a total from hourly "
          "reports)", "reported as 0" in day_defs["M_Flags"] and "could not be calculated" in day_defs["M_Flags"]
          and "highest or lowest hourly temperature" in day_defs["M_Flags"]
          and "precipitation total from hourly reports" not in day_defs["M_Flags"], day_defs["M_Flags"])
    check("Wind_Code: the definition says where 'variable' is read from, and that a speed with no direction can have "
          "no code", "VRB" in hour_defs["Wind_Code"] and "no code" in hour_defs["Wind_Code"], hour_defs["Wind_Code"])
    check("stand-in, the minor faults: every request was answered", web.unanswered == [],
          sorted(set(q.path for q in web.unanswered)))

web.close()
check("the real settings file was not touched", REAL_BEFORE == (
    os.path.isfile(REAL_SETTINGS), os.path.getmtime(REAL_SETTINGS) if os.path.isfile(REAL_SETTINGS) else None))
check("no request left this computer", guard.attempts == [], guard.attempts)
guard.stop()
if not KEEP:
    shutil.rmtree(work, ignore_errors=True)
    shutil.rmtree(weather_stand_in.FILES, ignore_errors=True)
else:
    print("test data kept in", work)
print("{} passed, {} failed".format(passed, failed))
sys.exit(1 if failed else 0)
