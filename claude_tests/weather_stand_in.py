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

"""The made-up NOAA files of the Weather Station Data suites (weather_stations_test.py, the engine;
weather_stations_dialog_test.py, the tool's dialog): station lists, inventories, GHCN-Daily files and GHCNh
parquet files in NOAA's own formats (GHCN-Daily readme sections III, IV and VII; GHCNh documentation sections
II-IX), with values chosen so that every right answer is known beforehand, and FakeNoaa, which serves them from a
StandIn at NOAA's paths. Importing this module writes the parquet files into a folder of its own, FILES.
"""
import datetime
import math
import os
import tempfile

import pyarrow as pa
import pyarrow.parquet as pq

from stand_in_service import pointed

D = datetime.date
FILES = tempfile.mkdtemp(prefix="weather_stand_in_")


# ===========================================================================================================
#  made-up NOAA files
# ===========================================================================================================
# Station 1 (ZZ000000001) stops on 20 June 2025; NOAA's hourly list holds the same ID, 0.3 km away, and its
# reports go on. A record with station 1's WMO number is 4 km away under another ID, and another record 3 km away:
# neither is joined to it (Jeff, 7 December 2026: the same ID only). Station 2 runs all 2025. Station 3 stops in
# 2024 (not in a 2025 run).
S1 = (40.10, 10.10)


def offset_km(lat, lon, north_km, east_km):
    return (lat + north_km / 111.32, lon + east_km / (111.32 * math.cos(math.radians(lat))))


DAILY = [
    # id, (lat, lon), elev, state, name, wmo, {element: (first, last)}
    ("ZZ000000001", S1, 100.0, "", "FIRST STATION", "11111", {"TMAX": (2000, 2025), "TMIN": (2000, 2025),
                                                              "PRCP": (2000, 2025)}),
    ("ZZ000000002", (40.30, 10.30), 250.5, "", "SECOND STATION", "", {"TMAX": (2000, 2025), "TMIN": (2000, 2025),
                                                                      "PRCP": (2000, 2025), "MDPR": (2000, 2025),
                                                                      "DAPR": (2000, 2025), "WT03": (2010, 2025)}),
    ("ZZ000000003", (40.45, 10.45), 300.0, "", "THIRD STATION", "", {"TMAX": (1990, 2024)}),
    ("ZZ000000009", (41.50, 11.50), 10.0, "", "FAR AWAY", "", {"TMAX": (1990, 2025)}),
    # ---- a second area (13.0 to 13.5 east, 43.0 to 43.5 north), for records NOAA lists under two IDs ------
    # an airport whose daily record runs past the span (so the hourly reports of its ID are not needed), and a rain
    # gauge 3 km from it that stopped in June. As NOAA's lists had it at 7 places in Kansas.
    ("ZZW00000050", (43.10, 13.10), 200.0, "", "AIRPORT", "", {"TMAX": (2000, 2026), "PRCP": (2000, 2026)}),
    ("ZZ100000051", offset_km(43.10, 13.10, 3.0, 0.0), 210.0, "", "RAIN GAUGE 3 KM N", "", {"PRCP": (2010, 2025)}),
    # a station NOAA's hourly list puts 12 km from where its daily list puts it, under the same ID
    ("ZZW00000060", (43.40, 13.20), 300.0, "", "TWO PLACES", "", {"TMAX": (2000, 2025)}),
    # a station whose daily record stops on 20 June 2025 and whose hourly record has its own ID
    ("ZZW00000070", (43.25, 13.25), 150.0, "", "ONE ID", "", {"TMAX": (2000, 2025), "TMIN": (2000, 2025),
                                                              "PRCP": (2000, 2025)}),
]
HOURLY = [
    # id, (lat, lon), elev, name, wmo, icao, {year: counts}
    ("ZZI0000AAAA", offset_km(*S1, 3.0, 0.0), 101.0, "THREE KM AIRPORT", "", "AAAA", {2025: [700] * 12}),
    ("ZZ000000001", offset_km(*S1, 0.0, 0.3), 100.0, "FIRST STATION", "11111", "", {2025: [700] * 12}),
    ("ZZM00011111", offset_km(*S1, 0.0, 4.0), 102.0, "SAME WMO NUMBER", "11111", "", {2025: [700] * 12}),
    ("ZZI0000BBBB", offset_km(40.30, 10.30, 2.0, 0.0), 251.0, "NEAR SECOND", "", "BBBB", {2025: [700] * 12}),
    ("ZZI0000CCCC", (40.20, 10.20), 150.0, "ON ITS OWN", "", "CCCC", {2025: [700] * 12}),
    ("ZZI0000DDDD", offset_km(*S1, -2.0, 0.0), 99.0, "OLD RECORD", "", "DDDD", {1990: [700] * 12}),
    ("ZZI0000EEEE", offset_km(40.45, 10.45, -6.0, 0.0), 301.0, "SIX KM", "", "EEEE", {2025: [700] * 12}),
    ("ZZI0000FFFF", (40.40, 10.05), 120.0, "STILL GOING", "", "FFFF", {2025: [700] * 12, 2026: [700, 700] + [0] * 10}),
    ("ZZI0000GGGG", (40.42, 10.07), 120.0, "STOPPED IN JANUARY", "", "GGGG", {2026: [700] + [0] * 11}),
    # ---- the second area --------------------------------------------------------------------------------
    ("ZZW00000050", (43.10, 13.10), 200.0, "AIRPORT", "", "ZZAP", {2025: [700] * 12}),
    ("ZZW00000060", offset_km(43.40, 13.20, 0.0, 12.0), 300.0, "TWO PLACES", "", "", {2025: [700] * 12}),
    ("ZZW00000070", offset_km(43.25, 13.25, 0.0, 0.5), 151.0, "ONE ID", "", "ZZOI", {2025: [700] * 12}),
    # two hourly IDs 1 km apart; the second with "400" where a WMO number belongs, as 445 records of NOAA's list
    ("ZZI0000NNN1", (43.30, 13.05), 90.0, "ONE PLACE FIRST ID", "", "NNN1", {2025: [700] * 12}),
    ("ZZI0000NNN2", offset_km(43.30, 13.05, 0.0, 1.0), 91.0, "ONE PLACE", "400", "NNN2", {2025: [700] * 12}),
]


def daily_station_lines():
    out = []
    for sid, (lat, lon), elev, state, name, wmo, _els in DAILY:
        out.append("{:11} {:8.4f} {:9.4f} {:6.1f} {:2} {:30} {:3} {:3} {:5}".format(
            sid, lat, lon, elev, state, name, "", "", wmo))
    return "\n".join(out) + "\n"


def daily_inventory_lines():
    out = []
    for sid, (lat, lon), _e, _s, _n, _w, els in DAILY:
        for el, (y0, y1) in els.items():
            out.append("{:11} {:8.4f} {:9.4f} {:4} {:4d} {:4d}".format(sid, lat, lon, el, y0, y1))
    return "\n".join(out) + "\n"


def hourly_station_csv():
    out = ["GHCN_ID,LATITUDE,LONGITUDE,ELEVATION,STATE,NAME,GSN,(US)HCN_(US)CRN,WMO_ID,ICAO,ISO_CODE"]
    for sid, (lat, lon), elev, name, wmo, icao, _m in HOURLY:
        out.append("{},{:.4f},{:.4f},{},,{},,,{},{},ZZ".format(sid, lat, lon, elev, name, wmo, icao))
    return "\n".join(out) + "\n"


def hourly_inventory_lines():
    out = ["GHCNh_ID    YEAR    JAN   FEB   MAR   APR   MAY   JUN   JUL   AUG   SEP   OCT   NOV   DEC"]
    for sid, _p, _e, _n, _w, _i, months in HOURLY:
        for y, counts in sorted(months.items()):
            out.append("{} {}  ".format(sid, y) + " ".join("{:5d}".format(c) for c in counts))
    return "\n".join(out) + "\n"


# ---- GHCN-Daily files ---------------------------------------------------------------------------------------
def daily_csv(sid, rows, elements):
    """A GHCN-Daily access file: rows = [(date, {element: (raw value, mflag, qflag, sflag)})]."""
    lat, lon = next(p for i, p, *_r in DAILY if i == sid)
    head = ["STATION", "DATE", "LATITUDE", "LONGITUDE", "ELEVATION", "NAME"]
    for el in elements:
        head += [el, el + "_ATTRIBUTES"]
    out = [",".join('"{}"'.format(h) for h in head)]
    for day, vals in rows:
        cells = [sid, day.isoformat(), str(lat), str(lon), "100.0", "A STATION, ZZ"]
        for el in elements:
            if el in vals:
                v, m, q, s = vals[el]
                cells += ["{:5d}".format(v), "{},{},{}".format(m, q, s) + (",0700" if el == "PRCP" else "")]
            else:
                cells += ["", ""]
        out.append(",".join('"{}"'.format(c) if c != "" else "" for c in cells))
    return "\n".join(out) + "\n"


def days_between(a, b):
    return [a + datetime.timedelta(days=i) for i in range((b - a).days + 1)]


S1_ROWS = []
for d in days_between(D(2025, 6, 1), D(2025, 6, 20)):
    vals = {"TMAX": (250 + d.day, "", "", "S"), "TMIN": (100 + d.day, "", "", "S"), "PRCP": (d.day * 10, "", "", "S")}
    if d.day == 5:
        vals["PRCP"] = (0, "T", "", "S")                       # a trace
    if d.day == 7:
        vals["TMAX"] = (999, "", "O", "S")                     # failed the climatological outlier check
    S1_ROWS.append((d, vals))
S1_CSV = daily_csv("ZZ000000001", S1_ROWS, ["PRCP", "TMAX", "TMIN"])

# station 2: every day of 2025, with gaps that test NOAA's monthly rules
S2_ROWS = []
TMAX_GAPS = {6: [2, 5, 9, 14, 20, 27],                       # June: 6 days missing -> no monthly TMAX
             7: [3, 8, 15, 22, 29],                          # July: 5 missing, none in a row -> a value
             8: [10, 11, 12, 13],                            # August: 4 in a row -> no value
             9: [10, 11, 12]}                                # September: 3 in a row -> a value
for d in days_between(D(2025, 1, 1), D(2025, 12, 31)):
    vals = {"TMIN": (50 + d.day, "", "", "7")}
    if d.day not in TMAX_GAPS.get(d.month, []):
        vals["TMAX"] = (200 + 10 * (d.day % 7), "", "", "7")
    if d.month == 10 and d.day == 15:
        vals["TMAX"] = (900, "", "X", "7")                     # failed the bounds check
    prcp = {6: 10, 7: 20, 8: 30, 9: 40}.get(d.month, 5)
    vals["PRCP"] = (prcp, "", "", "7")
    if d.month == 6 and d.day in (10, 11, 12):
        del vals["PRCP"]
    if d.month == 6 and d.day == 12:
        vals["MDPR"] = (60, "", "", "7")
        vals["DAPR"] = (3, "", "", "7")
    if d.month == 7 and d.day in (1, 2):
        del vals["PRCP"]
    if d.month == 7 and d.day == 2:
        vals["MDPR"] = (90, "", "", "7")
        vals["DAPR"] = (3, "", "", "7")                         # reaches back into June: left out
    if d.month == 8 and d.day in (3, 6, 9, 12, 15, 18):
        del vals["PRCP"]                                     # 6 missing -> no August total
    if d.month == 9 and d.day in (5, 6, 7, 8, 9, 10):
        del vals["PRCP"]
    if d.month == 9 and d.day == 10:
        vals["MDPR"] = (120, "", "", "7")
        vals["DAPR"] = (6, "", "", "7")                         # 6 days of accumulation -> no September total
    if d.month == 6 and d.day in (4, 5, 6):
        vals["WT03"] = (1, "", "", "7")
    S2_ROWS.append((d, vals))
S2_CSV = daily_csv("ZZ000000002", S2_ROWS, ["PRCP", "MDPR", "DAPR", "TMAX", "TMIN", "WT03"])

# ---- GHCNh files ---------------------------------------------------------------------------------------------

PQ_COLUMNS = [
    ("STATION", pa.string()), ("DATE", pa.string()),
    ("temperature", pa.float64()), ("temperature_Quality_Code", pa.string()), ("temperature_Source_Code", pa.string()),
    # (NOAA's files give every variable's report type; the tool reads these two to know which clock hours hold a
    #  routine airport report, FM15: seen in its file of Flagstaff for 2026)
    ("temperature_Report_Type", pa.string()), ("wind_speed_Report_Type", pa.string()),
    ("dew_point_temperature", pa.float64()),
    ("relative_humidity", pa.string()), ("relative_humidity_Measurement_Code", pa.string()),
    ("wind_direction", pa.string()), ("wind_direction_Measurement_Code", pa.string()),
    ("wind_direction_Quality_Code", pa.string()), ("wind_direction_Source_Code", pa.string()),
    ("wind_speed", pa.float64()), ("wind_speed_Measurement_Code", pa.string()),
    ("wind_speed_Quality_Code", pa.string()), ("wind_speed_Source_Code", pa.string()),
    ("wind_gust", pa.float64()),
    ("precipitation", pa.float64()), ("precipitation_Measurement_Code", pa.string()),
    ("precipitation_Source_Code", pa.string()),
    ("precipitation_Report_Type", pa.string()), ("precipitation_24_hour_Report_Type", pa.string()),
    ("precipitation_6_hour", pa.float64()), ("precipitation_12_hour", pa.float64()),
    ("precipitation_24_hour", pa.float64()), ("precipitation_24_hour_Measurement_Code", pa.string()),
    ("precipitation_5_minute", pa.float64()),
    ("sky_condition", pa.string()), ("pres_wx_AU1", pa.string()), ("REM", pa.string()),
]


def write_parquet(path, sid, reports):
    cols = {name: [] for name, _t in PQ_COLUMNS}
    for r in reports:
        for name, _t in PQ_COLUMNS:
            cols[name].append(sid if name == "STATION" else r.get(name))
    table = pa.table({name: pa.array(cols[name], type=t) for name, t in PQ_COLUMNS})
    pq.write_table(table, path)


def stamp(day, hour, minute=50):
    return "{}T{:02d}:{:02d}:00".format(day.isoformat(), hour, minute)


S1_REPORTS = []
S1_HOUR_DAYS = days_between(D(2025, 6, 15), D(2025, 7, 31))
for d in S1_HOUR_DAYS:
    for h in range(24):
        if d == D(2025, 7, 10) and h in (6, 7, 8):
            continue                                         # block 06-09 UTC of 10 July has no report
        r = {"DATE": stamp(d, h), "temperature": 10.0 + h, "temperature_Quality_Code": "1",
             "temperature_Source_Code": "313", "dew_point_temperature": 5.0,
             "wind_speed": 2.0 if h < 12 else 4.0, "wind_direction": "090" if h < 12 else "180",
             "wind_direction_Measurement_Code": "N", "wind_speed_Measurement_Code": "N",
             "relative_humidity": "50", "relative_humidity_Measurement_Code": "D"}
        if d == D(2025, 7, 5) and h == 3:
            r.update(wind_speed=0.0, wind_direction="999", wind_direction_Measurement_Code="C",
                     wind_speed_Measurement_Code="C")
        if d == D(2025, 7, 6) and h == 4:
            r.update(wind_speed=3.0, wind_direction="999", wind_direction_Measurement_Code="V",
                     wind_speed_Measurement_Code="V")
        if d == D(2025, 7, 3) and h == 15:
            r["wind_gust"] = 15.0
        if d == D(2025, 7, 22) and h >= 6 or d == D(2025, 7, 23) and h < 6:
            r["precipitation"] = 0.5
        S1_REPORTS.append(r)
        if d == D(2025, 7, 2) and h == 14:
            S1_REPORTS.append({"DATE": stamp(d, h, 20), "temperature": 40.0, "temperature_Quality_Code": "1",
                                 "temperature_Source_Code": "313"})
        if d == D(2025, 7, 8) and h == 12:
            S1_REPORTS.append({"DATE": stamp(d, h, 55), "temperature": 99.0, "temperature_Quality_Code": "c",
                                 "temperature_Source_Code": "413"})
    # the synoptic report at 06 UTC with the 24-hour total (the day of the month, in mm)
    if d.month == 6 or d.day not in (20, 21, 22, 23, 24, 26):
        S1_REPORTS.append({"DATE": stamp(d, 6, 0), "precipitation_24_hour": float(d.day)})
    if d == D(2025, 7, 26):
        S1_REPORTS.append({"DATE": stamp(d, 6, 0), "precipitation_24_hour": 7.0,
                             "precipitation_24_hour_Measurement_Code": "1"})   # measurement impossible
S1_REPORTS += [
    {"DATE": stamp(D(2025, 7, 19), 18, 0), "precipitation_12_hour": 4.0},
    {"DATE": stamp(D(2025, 7, 20), 6, 0), "precipitation_12_hour": 3.0},       # 20 July: two 12-hour totals = 7
    {"DATE": stamp(D(2025, 7, 20), 12, 0), "precipitation_6_hour": 1.0},
    {"DATE": stamp(D(2025, 7, 20), 18, 0), "precipitation_6_hour": 1.0},
    {"DATE": stamp(D(2025, 7, 21), 0, 0), "precipitation_6_hour": 1.0},
    {"DATE": stamp(D(2025, 7, 21), 6, 0), "precipitation_6_hour": 1.0},        # 21 July: four 6-hour totals = 4
    {"DATE": stamp(D(2025, 7, 21), 12, 0), "precipitation_6_hour": 2.0},
    {"DATE": stamp(D(2025, 7, 21), 18, 0), "precipitation_6_hour": 1.0},
    {"DATE": stamp(D(2025, 7, 22), 6, 0), "precipitation_12_hour": 5.0},       # 22 July: 12 + 6 + 6 = 8
]
# 23 July: 24 hourly totals of 0.5 = 12; 24 July: nothing; 26 July: an impossible total -> nothing

OWN_REPORTS = [   # the record of its own (ZZI0000CCCC), for the hourly time step
    {"DATE": stamp(D(2025, 6, 30), 23), "temperature": 4.0, "temperature_Quality_Code": "1",
     "temperature_Source_Code": "313"},
    {"DATE": stamp(D(2025, 7, 1), 0, 10), "temperature": 5.0, "temperature_Quality_Code": "1",
     "temperature_Source_Code": "313"},
    {"DATE": stamp(D(2025, 7, 1), 0, 50), "temperature": 6.0, "temperature_Quality_Code": "1",
     "temperature_Source_Code": "313", "wind_speed": 3.0, "wind_direction": "270",
     "wind_direction_Measurement_Code": "N"},
    {"DATE": stamp(D(2025, 7, 1), 1, 50), "temperature": 7.0, "temperature_Quality_Code": "c",
     "temperature_Source_Code": "413", "wind_speed": 1.0, "wind_direction": "270",
     "wind_direction_Measurement_Code": "N"},
    {"DATE": stamp(D(2025, 7, 1), 2, 50), "temperature": 8.0, "temperature_Quality_Code": "2",
     "temperature_Source_Code": "313", "relative_humidity": "55", "relative_humidity_Measurement_Code": "D",
     "sky_condition": "00;;", "pres_wx_AU1": "-RA:02", "precipitation": 0.2},
    {"DATE": stamp(D(2025, 7, 1), 3, 5), "precipitation_5_minute": 0.1},
    {"DATE": stamp(D(2025, 7, 1), 3, 50), "wind_speed": 2.5, "wind_direction": "999",
     "wind_direction_Measurement_Code": "V", "wind_speed_Measurement_Code": "V"},
    # 930 where a direction belongs, as NOAA's file of Nairobi has in 2026 (930 and 969): no direction
    {"DATE": stamp(D(2025, 7, 1), 5, 50), "wind_speed": 2.0, "wind_direction": "930",
     "wind_direction_Measurement_Code": "N", "wind_speed_Measurement_Code": "N"},
    {"DATE": stamp(D(2025, 7, 1), 22, 50), "temperature": 9.0, "temperature_Quality_Code": "1",
     "temperature_Source_Code": "313"},
    {"DATE": stamp(D(2025, 7, 1), 23, 50), "temperature": 10.0, "temperature_Quality_Code": "1",
     "temperature_Source_Code": "313"},
]

files = FILES
S1_PQ = os.path.join(files, "GHCNh_ZZ000000001_2025.parquet")
OWN_PQ = os.path.join(files, "GHCNh_ZZI0000CCCC_2025.parquet")
write_parquet(S1_PQ, "ZZ000000001", S1_REPORTS)
write_parquet(OWN_PQ, "ZZI0000CCCC", OWN_REPORTS)
FIRST_PQ = os.path.join(files, "GHCNh_ZZI0000FFFF_2026.parquet")
write_parquet(FIRST_PQ, "ZZI0000FFFF", [{"DATE": stamp(D(2026, 11, 30), 12), "temperature": 1.0,
                                         "temperature_Quality_Code": "1", "temperature_Source_Code": "313"}])
# the second area: the station with one ID in both lists (the first station's days and hourly reports), and the
# two hourly IDs of one place (the hours of the record of its own)
ONE_ID_CSV = daily_csv("ZZW00000070", S1_ROWS, ["PRCP", "TMAX", "TMIN"])
# the airport's daily record has every day of June and July; the rain gauge 3 km from it stops on 20 June
AIRPORT_CSV = daily_csv("ZZW00000050", [(d, {"TMAX": (300, "", "", "W"), "PRCP": (10, "", "", "W")})
                                        for d in days_between(D(2025, 6, 1), D(2025, 7, 31))], ["PRCP", "TMAX"])
GAUGE_CSV = daily_csv("ZZ100000051", [(d, {"PRCP": (20, "", "", "N")})
                                      for d in days_between(D(2025, 6, 1), D(2025, 6, 20))], ["PRCP"])
TWO_PLACES_CSV = daily_csv("ZZW00000060", [(d, {"TMAX": (280, "", "", "W")})
                                           for d in days_between(D(2025, 6, 1), D(2025, 6, 20))], ["TMAX"])
ONE_ID_PQ = os.path.join(files, "GHCNh_ZZW00000070_2025.parquet")
write_parquet(ONE_ID_PQ, "ZZW00000070", S1_REPORTS)
PLACE_PQ = [os.path.join(files, "GHCNh_ZZI0000NNN{}_2025.parquet".format(k)) for k in (1, 2)]
for k, path in enumerate(PLACE_PQ):
    write_parquet(path, "ZZI0000NNN{}".format(k + 1), OWN_REPORTS)


class FakeNoaa(object):
    """Registers the made-up files with a StandIn, at NOAA's paths."""

    def __init__(self, web):
        self.web = web
        self.files = {
            "/daily/ghcnd-stations.txt": daily_station_lines().encode("latin-1"),
            "/daily/ghcnd-inventory.txt": daily_inventory_lines().encode("latin-1"),
            "/daily/ghcnd-countries.txt": b"ZZ Testland\n",
            "/daily/ghcnd-version.txt": b"GHCN Daily 3.99-upd-2026120518\n",
            "/hourly/doc/ghcnh-station-list.csv": hourly_station_csv().encode("utf-8"),
            "/hourly/doc/ghcnh-inventory.txt": hourly_inventory_lines().encode("latin-1"),
            "/access/ZZ000000001.csv": S1_CSV.encode("utf-8"),
            "/access/ZZ000000002.csv": S2_CSV.encode("utf-8"),
            "/hourly/access/by-year/2025/parquet/GHCNh_ZZ000000001_2025.parquet": open(S1_PQ, "rb").read(),
            "/hourly/access/by-year/2025/parquet/GHCNh_ZZI0000CCCC_2025.parquet": open(OWN_PQ, "rb").read(),
            "/hourly/access/by-year/2026/parquet/GHCNh_ZZI0000FFFF_2026.parquet": open(FIRST_PQ, "rb").read(),
            "/access/ZZW00000070.csv": ONE_ID_CSV.encode("utf-8"),
            "/access/ZZW00000050.csv": AIRPORT_CSV.encode("utf-8"),
            "/access/ZZ100000051.csv": GAUGE_CSV.encode("utf-8"),
            "/access/ZZW00000060.csv": TWO_PLACES_CSV.encode("utf-8"),
            "/hourly/access/by-year/2025/parquet/GHCNh_ZZW00000070_2025.parquet": open(ONE_ID_PQ, "rb").read(),
            "/hourly/access/by-year/2025/parquet/GHCNh_ZZI0000NNN1_2025.parquet": open(PLACE_PQ[0], "rb").read(),
            "/hourly/access/by-year/2025/parquet/GHCNh_ZZI0000NNN2_2025.parquet": open(PLACE_PQ[1], "rb").read(),
        }
        self.modified = "Sat, 05 Dec 2026 11:19:52 GMT"
        web.answer(lambda r: r.path in self.files, handler=self.serve)

    def serve(self, req):
        body = self.files[req.path]
        return 200, {"Last-Modified": self.modified, "Content-Length": str(len(body))}, body


def pointed_at(web, W):
    """Points the engine module W at the stand-in (and takes the waits out of its retries)."""
    return pointed(W, DAILY_FILES=web.url + "daily/", DAILY_ACCESS=web.url + "access/",
                   HOURLY_ROOT=web.url + "hourly/", HOURLY_DOC=web.url + "hourly/doc/",
                   HOURLY_YEARS=web.url + "hourly/access/by-year/", BUSY_WAITS=(0.0, 0.0))
