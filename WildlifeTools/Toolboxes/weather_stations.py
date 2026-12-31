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

"""Weather Station Data: hourly, daily and monthly records of weather stations, worldwide, with the stations'
locations, from NOAA's National Centers for Environmental Information (NCEI).

Asked for by Jeff Jenness on 6 December 2026, beside PRISM Climate Data and ERA5 Climate Data. His decisions
(6 December 2026): worldwide, with a note on how current the data are; hourly, daily and monthly time steps,
the months made from the days; every element a station has; a feature class of the stations and a table of
their values; where NOAA's daily records stop, days are built from the hourly records.

THE TWO SOURCES (both keyless, both static files)

  GHCN-Daily   Global Historical Climatology Network - Daily. A file per station of its whole record
               (``.../global-historical-climatology-network-daily/access/<ID>.csv``), the station list
               (ghcnd-stations.txt) and the inventory of each station's elements and years
               (ghcnd-inventory.txt). Current in the United States, Canada, Australia and Europe; in many
               other countries most of its stations end on 24 August 2025 (measured 6 December 2026), when
               NOAA's Global Summary of the Day ended. Some go on with daily values NOAA makes from the hourly
               reports (its Synoptic Summary of the Day, version 2: source flag 2 of GHCN-Daily).
  GHCNh        Global Historical Climatology Network - hourly, the successor of the Integrated Surface
               Database. A parquet file per station and year
               (``.../hourly/access/by-year/<YYYY>/parquet/GHCNh_<ID>_<YYYY>.parquet``), the station list
               (ghcnh-station-list.csv) and an inventory of records per station and month (ghcnh-inventory.txt,
               which on 6 December 2026 ended in February 2026 for every station, though the files run to
               December). Current worldwide.

THE RULES (each one Jeff's decision of 6 December 2026, recorded in the memory note station-climate-sources)

  * A daily station's rows come from GHCN-Daily through the last day GHCN-Daily holds for it. Later days are
    built from the hourly reports NOAA files under the SAME ID, where its hourly list holds that ID (7,907
    IDs are in both lists, 7 December 2026). Jeff, 7 December 2026 ("Option 2"): the same ID is the only
    thing that makes an hourly record the same station as a daily one. No record is joined to another by
    distance or by WMO number, and none is left out for being near another: the pairing by distance this
    tool first had was ours, not NOAA's, and stations 2 km apart measure different weather.
  * At the daily and monthly steps every other hourly record is a station of its own, at its own place, every
    day built from hours. The station feature class names each record's nearest other record within 2 km.
  * A day built from hours: the day is a day of local standard time worked out from the station's longitude
    (15 degrees to the hour, as ERA5 Climate Data does), or of UTC. Temperature, humidity, pressure and wind
    values need at least one report in each of the day's eight 3-hour blocks; incomplete days are counted and
    warned of, in the report and in the outputs' metadata. Highest and lowest temperature are of every
    report of the day; means are of the clock hours. Wind: mean speed of the hours (calms as 0), the vector
    mean direction of the hours that have a direction, the highest gust.
  * Precipitation of a day built from hours only from (a) hourly totals in all 24 hours, (b) a reported
    24-hour total, or (c) 12- and 6-hour totals that make up the 24 hours. Each station's days are the 24
    hours ending at one UTC hour, the one that gives it the most whole days (often the hour of its synoptic
    24-hour total), so that the days neither overlap nor leave gaps; a column gives that hour.
  * An hourly row is a station's UTC clock hour; each element is the last report of the hour that holds it
    (NOAA's own rule for hourly precipitation, GHCNh documentation section IX). For precipitation the hour
    ends at the airport's routine report: a report filed after it belongs to the next hour (AIRPORT_REPORTS).
  * Jeff, 8 December 2026 ("Our tool needs to report the correct values"; "Proceed with the tool edits"): a
    value of the hourly precipitation column whose report type is FM94_1 is NOT an hour's total and is left
    out everywhere (the hourly table, and a day's hourly totals), and counted. Measured that day in NOAA's
    files of 2026: at Topeka such values contradict the airport report printed beside them (24.0 mm where
    the report holds no precipitation), and with them the hours of the year add up to 1,573 mm against the
    daily record's 1,081 mm (Phoenix: 481 against 135); at Frankfurt, where every hourly value is of that
    type, 24 of them equal the station's own 24-hour total on 2 of 22 wet days. The 6-, 12- and 24-hour
    totals of the same report type are right (Frankfurt's 24-hour totals equal Germany's daily record on
    213 of 213 days) and stay in use.
  * Months are made from the days by NOAA's rules for the Global Summary of the Month (GSOM/GSOY Dataset
    Description Document v1.0.2, 19 February 2020): flagged values are left out; temperature-like values are
    missing when more than 5 days, or more than 3 days in a row, are missing; totals when more than 5 days
    are missing or an accumulation runs over more than 5 days; accumulations that cross a month's edge are
    left out. A highest or lowest temperature read for several days together (MDTX, MDTN; only Australian
    stations have them) counts as the value of one day, the others missing, and is left out when its days reach
    back past the month's first day. TAVG is made of the month's means before they are rounded (Jeff, 16 December
    2026: "Fix both"; compared that day with NOAA's own monthly files).
  * Values that fail NOAA's quality checks are left out and counted; a run can keep them in the daily or
    hourly table, marked, though the months still leave them out.
"""
import bisect
import calendar
import collections
import csv
import datetime
import http.client
import json
import math
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

import gbif_occurrences as G

n0 = G.n0
Cancelled = G.Cancelled
USER_AGENT = G.USER_AGENT

TOOL = "Weather Station Data"
MADE_WITH = "Wildlife and Forestry Tools for ArcGIS Pro: " + TOOL

DAILY_FILES = "https://www.ncei.noaa.gov/pub/data/ghcn/daily/"
DAILY_ACCESS = "https://www.ncei.noaa.gov/data/global-historical-climatology-network-daily/access/"
HOURLY_ROOT = "https://www.ncei.noaa.gov/oa/global-historical-climatology-network/hourly/"
HOURLY_DOC = HOURLY_ROOT + "doc/"
HOURLY_YEARS = HOURLY_ROOT + "access/by-year/"
DAILY_PAGE = "https://www.ncei.noaa.gov/products/land-based-station/global-historical-climatology-network-daily"
HOURLY_PAGE = "https://www.ncei.noaa.gov/products/global-historical-climatology-network-hourly"
GSOM_DOC = ("https://www.ncei.noaa.gov/data/global-summary-of-the-month/doc/"
            "GSOM_GSOY_Description_Document_v1.0.2_20200219.pdf")

PAUSE = 0.5                          # seconds between requests to NOAA's server
TRIES = 3                            # tries at a request the server answers "busy" (429, 500, 502, 503, 504)
BUSY_WAITS = (10.0, 30.0)            # seconds waited before the second and third tries
# A server that refuses (429, 503) or cannot be reached at every try of one request is asked nothing more in
# the run (Service.down): to 2026-12-25 every kept file after it cost three more requests, 40 seconds apart.
# A server that says how long to leave it alone (Retry-After) is waited for when that is short, and not asked
# again in the run when it is longer than LONGEST_WAIT.
DOWN_CODES = (429, 503)
LONGEST_WAIT = 60.0                  # seconds
CATALOG_DAYS = 7.0                   # a kept station list older than this is checked against NOAA's
CHECK_AFTER_HOURS = 20.0             # a kept data file younger than this is not checked again
SAME_ID_KM = 5.0                     # NOAA's two lists must place one ID within this for its hours to continue its days
DEFAULT_MAX_GB = 2.0
# The window has no box for the largest download. It asks before it starts a run whose download may be more than
# this, or whose pauses between requests alone take longer than this (Jeff, 29 December 2026: "If the estimated
# download size exceeds 500MB (or 10 minutes, if you can estimate that), let's ask for a confirmation before
# proceeding"). How long the files themselves take depends on the connection, which the tool cannot know.
ASK_ABOVE_BYTES = 500 * 1000 * 1000
ASK_ABOVE_SECONDS = 600.0
# A row (day) of a GHCN-Daily file is about this long, plus this much for each element the station has: fitted to
# 28 files of 2 to 58 elements, 114 to 371 bytes a row (15 December 2026).
BYTES_PER_DAY = 110
BYTES_PER_ELEMENT = 4.5
BYTES_PER_RECORD = 50                # GHCNh parquet, measured: Nairobi 2026, 584,471 bytes for 11,670 records
FOLDER_NAME = "Weather_Station_downloads"
SETTINGS_NAME = "weather_station_settings.json"

TIMEOUT = 300                        # seconds a request may go unanswered


def catalog_files():
    """(key, address, file name, what it is) of NOAA's station lists and inventories."""
    return [
        ("daily_stations", DAILY_FILES + "ghcnd-stations.txt", "ghcnd-stations.txt", "GHCN-Daily station list"),
        ("daily_inventory", DAILY_FILES + "ghcnd-inventory.txt", "ghcnd-inventory.txt", "GHCN-Daily inventory"),
        ("countries", DAILY_FILES + "ghcnd-countries.txt", "ghcnd-countries.txt", "country names"),
        ("daily_version", DAILY_FILES + "ghcnd-version.txt", "ghcnd-version.txt", "GHCN-Daily version"),
        ("hourly_stations", HOURLY_DOC + "ghcnh-station-list.csv", "ghcnh-station-list.csv", "GHCNh station list"),
        ("hourly_inventory", HOURLY_DOC + "ghcnh-inventory.txt", "ghcnh-inventory.txt", "GHCNh inventory"),
    ]
CATALOG_MB = 143                     # their sizes together, 6 December 2026
_CATALOG_SIZES_MB = {"ghcnd-stations.txt": 11, "ghcnd-inventory.txt": 36, "ghcnh-station-list.csv": 2,
                     "ghcnh-inventory.txt": 93}  # measured 6 December 2026; the others are a few kilobytes

STEP_HOURLY = "Hourly"
STEP_DAILY = "Daily"
STEP_MONTHLY = "Monthly"
TIME_STEPS = [STEP_DAILY, STEP_MONTHLY, STEP_HOURLY]

CLOCK_LOCAL = "Local standard time (from each station's longitude)"
CLOCK_UTC = "UTC"
CLOCKS = [CLOCK_LOCAL, CLOCK_UTC]

KIND_DAILY = "GHCN-Daily station"
KIND_HOURLY = "GHCNh hourly record"
SOURCE_DAILY = "GHCN-Daily"
SOURCE_HOURS = "Built from hourly reports (GHCNh)"
SOURCE_MIXED = "GHCN-Daily and hourly reports"

HOW_GIVEN, HOW_REMEMBERED, HOW_REMADE, HOW_DEFAULT, HOW_LOST = "given", "remembered", "remade", "default", "lost"

_EPOCH_ORD = datetime.date(1970, 1, 1).toordinal()


class StationError(Exception):
    """A problem the user can act on; its words are shown as they are."""


class NotThere(Exception):
    """NOAA's server has no file at the address (404): a station with no file for a year, usually."""


class ServerDown(StationError):
    """NOAA's server refused or could not be reached at every try of an earlier request of the run, so this
    one was not made. ``first`` is what was said of that earlier request."""

    def __init__(self, text, first=None):
        StationError.__init__(self, text)
        self.first = first or text


def retry_after(headers, now=None):
    """The seconds a server asks to be left alone (its Retry-After header: a number of seconds, or a date),
    or None when it does not say."""
    try:
        text = (headers.get("Retry-After") or "").strip()
    except AttributeError:
        return None
    if not text:
        return None
    if text.isdigit():
        return float(text)
    try:
        import email.utils
        when = email.utils.parsedate_to_datetime(text).timestamp()
    except (TypeError, ValueError, IndexError, OverflowError):
        return None
    return max(0.0, when - (time.time() if now is None else now))


def _wait_words(seconds):
    if seconds < 90:
        return "{:.0f} seconds".format(seconds)
    if seconds < 5400:
        return "about {:.0f} minutes".format(seconds / 60.0)
    return "about {:.0f} hours".format(seconds / 3600.0)


def citation_daily(version=None, day=None):
    """The citation GHCN-Daily's readme asks for, with the version the run used and the access date."""
    return ("Menne, M.J., I. Durre, B. Korzeniewski, S. McNeal, K. Thomas, X. Yin, S. Anthony, R. Ray, R.S. Vose, "
            "B.E. Gleason, and T.G. Houston, 2012: Global Historical Climatology Network - Daily (GHCN-Daily), "
            "Version {}. NOAA National Climatic Data Center. http://doi.org/10.7289/V5D21VHZ [accessed {}].".format(
                version or "3", (day or datetime.date.today()).isoformat()))


CITE_DAILY_ARTICLE = ("Menne, M.J., I. Durre, R.S. Vose, B.E. Gleason, and T.G. Houston, 2012: An overview of the "
                      "Global Historical Climatology Network-Daily Database. Journal of Atmospheric and Oceanic "
                      "Technology, 29, 897-910, doi:10.1175/JTECH-D-11-00103.1.")


def citation_hourly(day=None):
    """The citation of GHCNh's metadata record (its "Cite as"), with the access date."""
    return ("Menne, M.J., S. Noone, N.W. Casey, R.H. Dunn, S. McNeill, D. Kantor, P.W. Thorne, K. Orcutt, "
            "S. Cunningham, and N. Risavi, 2023: Global Historical Climatology Network-Hourly (GHCNh), Version 1. "
            "NOAA National Centers for Environmental Information. https://doi.org/10.25921/jp3d-3v19 "
            "[accessed {}].".format((day or datetime.date.today()).isoformat()))


GSOM_REFERENCE = ("NOAA National Centers for Environmental Information, 2020: Global Summary of the Month/Year "
                  "Dataset Description Document, version 1.0.2, 19 February 2020. " + GSOM_DOC)
NOAA_LIABILITY = ("NOAA and NCEI cannot provide any warranty as to the accuracy, reliability, or completeness of "
                  "furnished data. Users assume responsibility to determine the usability of these data. (GHCNh "
                  "metadata record, Use Constraints.)")
FMH1_REFERENCE = ("Office of the Federal Coordinator for Meteorological Services and Supporting Research, 2019: "
                  "Federal Meteorological Handbook No. 1, Surface Weather Observations and Reports (FCM-H1-2019). "
                  "Washington, D.C. https://www.icams-portal.gov/resources/ofcm/fmh/FMH1/fmh1_2019.pdf")
# Jeff, 6 December 2026: "Make sure if wind direction is recorded, we document how that is defined in the help
# page and metadata." NOAA's dataset documents give degrees from true north only; the observing standard defines it.
WIND_FROM = ("Every wind direction is the direction the wind comes FROM, in degrees clockwise from true north (90 = "
             "a wind from the east, 180 = from the south, 270 = from the west, 360 or 0 = from the north). The "
             "Federal Meteorological Handbook No. 1 (2019), the standard for surface weather observations that "
             "NOAA's GHCNh documentation refers to, defines wind direction as \"the direction ... from which the "
             "wind is blowing\" (section 5.3) and has it reported \"with reference to true north\" (section 5.5.1). "
             "NOAA's GHCNh and GHCN-Daily documents give directions only in degrees from true north; they do not "
             "themselves say \"from\" or \"toward\".")
# GHCN-Daily documentation (GHCND_documentation.pdf), page 1, read 6 December 2026
WMO_RESOLUTION_40 = ("NOAA's GHCN-Daily documentation says: \"Some of the data provided here are based on data "
                     "exchanged under the World Meteorological Organization (WMO) World Weather Watch Program "
                     "according to WMO Resolution 40 (Cg-XII). This allows WMO member countries to place restrictions "
                     "on the use or re-export of their data for commercial purposes outside of the receiving country. "
                     "Those countries' data summaries and products which are available here are intended for free and "
                     "unrestricted use in research, education, and other non-commercial activities. For non-U.S. "
                     "locations data, the data or any derived product shall not be provided to other users or be used "
                     "for the re-export of commercial services.\"")
SYNOPTIC_CAUTION = ("GHCN-Daily's readme says of daily values built from hourly synoptic reports (its source "
                    "\"S\"): \"Daily values derived in this fashion may differ significantly from 'true' daily "
                    "data, particularly for precipitation (i.e., use with caution).\" The days this tool builds "
                    "from hourly reports are made the same way, and the same caution applies to them.")


# ---------------------------------------------------------------------------
#  GHCN-Daily elements
# ---------------------------------------------------------------------------
class Element(object):
    """A GHCN-Daily element: its code, what it is, the factor from the file's units to the table's, the table's
    units, and how a month is made of it (``family``):

      tmax, tmin  GSOM's monthly mean and extreme of the day's highest or lowest temperature
      mean        a monthly mean, by GSOM's temperature rule (5 days missing, 3 in a row)
      total       a monthly total, by GSOM's precipitation rule (5 days missing, accumulations)
      depth       GSOM's highest daily snow depth (EMSD), by its precipitation rule
      max         the month's highest value, by the temperature rule (GSOM's fastest winds)
      dir         a direction of the day's fastest wind: written with its speed in the months
      mdir        a mean direction: a vector mean of the days' directions in the months
      count       a weather type: the number of days it was reported
      sunshine    GSOM's monthly total of sunshine minutes, by the temperature rule
      none        written for days only (times of day, multi-day totals and their day counts)
    """

    def __init__(self, code, label, scale, units, family, partner=None):
        self.code, self.label, self.scale, self.units, self.family = code, label, scale, units, family
        self.partner = partner           # the direction of a fastest wind, or the speed of a direction

    @property
    def alias(self):
        return "{} ({})".format(self.label, self.units) if self.units else self.label


_C, _MM, _MS, _HPA, _PCT, _DEG, _CM, _KM = ("degrees C", "mm", "m/s", "hPa", "percent",
                                            "degrees from true north, the direction the wind comes from", "cm", "km")
_ELEMENTS = [
    Element("TMAX", "Highest temperature of the day", 0.1, _C, "tmax"),
    Element("TMIN", "Lowest temperature of the day", 0.1, _C, "tmin"),
    Element("TAVG", "Mean temperature of the day", 0.1, _C, "none"),
    Element("TAXN", "Mean of the day's highest and lowest temperatures", 0.1, _C, "mean"),
    Element("TOBS", "Temperature at the time of observation", 0.1, _C, "mean"),
    Element("PRCP", "Precipitation", 0.1, _MM, "total"),
    Element("SNOW", "Snowfall", 1.0, _MM, "total"),
    Element("SNWD", "Snow depth", 1.0, _MM, "depth"),
    Element("WESD", "Water equivalent of the snow on the ground", 0.1, _MM, "mean"),
    Element("WESF", "Water equivalent of the snowfall", 0.1, _MM, "total"),
    Element("EVAP", "Evaporation from an evaporation pan", 0.1, _MM, "total"),
    Element("MNPN", "Lowest temperature of the water in an evaporation pan", 0.1, _C, "mean"),
    Element("MXPN", "Highest temperature of the water in an evaporation pan", 0.1, _C, "mean"),
    Element("WDMV", "Wind movement over 24 hours", 1.0, _KM, "total"),
    Element("ADPT", "Mean dew point temperature", 0.1, _C, "mean"),
    Element("AWBT", "Mean wet bulb temperature", 0.1, _C, "mean"),
    Element("ASLP", "Mean sea level pressure", 0.1, _HPA, "mean"),
    Element("ASTP", "Mean station level pressure", 0.1, _HPA, "mean"),
    Element("RHAV", "Mean relative humidity", 1.0, _PCT, "mean"),
    Element("RHMX", "Highest relative humidity", 1.0, _PCT, "mean"),
    Element("RHMN", "Lowest relative humidity", 1.0, _PCT, "mean"),
    Element("AWND", "Mean wind speed", 0.1, _MS, "mean"),
    Element("AWDR", "Mean wind direction", 1.0, _DEG, "mdir"),
    Element("WSF1", "Fastest 1-minute wind speed", 0.1, _MS, "max", "WDF1"),
    Element("WDF1", "Direction of the fastest 1-minute wind", 1.0, _DEG, "dir", "WSF1"),
    Element("WSF2", "Fastest 2-minute wind speed", 0.1, _MS, "max", "WDF2"),
    Element("WDF2", "Direction of the fastest 2-minute wind", 1.0, _DEG, "dir", "WSF2"),
    Element("WSF5", "Fastest 5-second wind speed", 0.1, _MS, "max", "WDF5"),
    Element("WDF5", "Direction of the fastest 5-second wind", 1.0, _DEG, "dir", "WSF5"),
    Element("WSFG", "Peak gust wind speed", 0.1, _MS, "max", "WDFG"),
    Element("WDFG", "Direction of the peak gust", 1.0, _DEG, "dir", "WSFG"),
    Element("WSFI", "Highest instantaneous wind speed", 0.1, _MS, "max", "WDFI"),
    Element("WDFI", "Direction of the highest instantaneous wind", 1.0, _DEG, "dir", "WSFI"),
    Element("WSFM", "Fastest mile wind speed", 0.1, _MS, "max", "WDFM"),
    Element("WDFM", "Direction of the fastest mile wind", 1.0, _DEG, "dir", "WSFM"),
    Element("FMTM", "Time of the fastest mile or fastest 1-minute wind (HHMM)", 1.0, "", "none"),
    Element("PGTM", "Time of the peak gust (HHMM)", 1.0, "", "none"),
    Element("PSUN", "Percent of possible sunshine", 1.0, _PCT, "mean"),
    Element("TSUN", "Total sunshine", 1.0, "minutes", "sunshine"),
    Element("ACMC", "Mean cloudiness, midnight to midnight, from a ceilometer", 1.0, _PCT, "mean"),
    Element("ACMH", "Mean cloudiness, midnight to midnight, observed", 1.0, _PCT, "mean"),
    Element("ACSC", "Mean cloudiness, sunrise to sunset, from a ceilometer", 1.0, _PCT, "mean"),
    Element("ACSH", "Mean cloudiness, sunrise to sunset, observed", 1.0, _PCT, "mean"),
    Element("THIC", "Thickness of ice on water", 0.1, _MM, "mean"),
    Element("FRGB", "Base of the frozen ground layer", 1.0, _CM, "mean"),
    Element("FRGT", "Top of the frozen ground layer", 1.0, _CM, "mean"),
    Element("FRTH", "Thickness of the frozen ground layer", 1.0, _CM, "mean"),
    Element("GAHT", "Difference between river and gauge height", 1.0, _CM, "mean"),
    Element("MDPR", "Multiday precipitation total", 0.1, _MM, "none"),
    Element("DAPR", "Number of days in the multiday precipitation total", 1.0, "days", "none"),
    Element("DWPR", "Number of days with precipitation in the multiday total", 1.0, "days", "none"),
    Element("MDSF", "Multiday snowfall total", 1.0, _MM, "none"),
    Element("DASF", "Number of days in the multiday snowfall total", 1.0, "days", "none"),
    Element("MDEV", "Multiday evaporation total", 0.1, _MM, "none"),
    Element("DAEV", "Number of days in the multiday evaporation total", 1.0, "days", "none"),
    Element("MDWM", "Multiday wind movement", 1.0, _KM, "none"),
    Element("DAWM", "Number of days in the multiday wind movement", 1.0, "days", "none"),
    Element("MDTX", "Multiday highest temperature", 0.1, _C, "none"),
    Element("DATX", "Number of days in the multiday highest temperature", 1.0, "days", "none"),
    Element("MDTN", "Multiday lowest temperature", 0.1, _C, "none"),
    Element("DATN", "Number of days in the multiday lowest temperature", 1.0, "days", "none"),
]
ELEMENTS = collections.OrderedDict((e.code, e) for e in _ELEMENTS)

WEATHER_TYPES = {
    "01": "Fog, ice fog, or freezing fog (may include heavy fog)",
    "02": "Heavy fog or heavy freezing fog (not always distinguished from fog)",
    "03": "Thunder", "04": "Ice pellets, sleet, snow pellets, or small hail", "05": "Hail (may include small hail)",
    "06": "Glaze or rime", "07": "Dust, volcanic ash, blowing dust, blowing sand, or blowing obstruction",
    "08": "Smoke or haze", "09": "Blowing or drifting snow", "10": "Tornado, waterspout, or funnel cloud",
    "11": "High or damaging winds", "12": "Blowing spray", "13": "Mist", "14": "Drizzle",
    "15": "Freezing drizzle", "16": "Rain (may include freezing rain, drizzle, and freezing drizzle)",
    "17": "Freezing rain", "18": "Snow, snow pellets, snow grains, or ice crystals",
    "19": "Unknown source of precipitation", "20": "Rain or snow shower", "21": "Ground fog",
    "22": "Ice fog or freezing fog"}
SOIL_COVER = {"0": "unknown cover", "1": "grass", "2": "fallow", "3": "bare ground", "4": "brome grass", "5": "sod",
              "6": "straw mulch", "7": "grass muck", "8": "bare muck"}
SOIL_DEPTH = {"1": "5 cm", "2": "10 cm", "3": "20 cm", "4": "50 cm", "5": "100 cm", "6": "150 cm", "7": "180 cm"}

# The table's column headers (field aliases). Short, so that a table of forty columns takes less scrolling sideways
# (they were up to 99 characters long). What a column holds is told in full in its definition, in the table's
# metadata.
HEADERS = {
    "TMAX": "Highest temperature (deg C)", "TMIN": "Lowest temperature (deg C)", "TAVG": "Mean temperature (deg C)",
    "TAXN": "Mean of TMAX and TMIN (deg C)", "TOBS": "Temp. at observation (deg C)",
    "WESD": "Water in snow on ground (mm)", "WESF": "Water in snowfall (mm)", "EVAP": "Pan evaporation (mm)",
    "MNPN": "Pan water lowest temp. (deg C)", "MXPN": "Pan water highest temp. (deg C)",
    "WDMV": "Wind movement, 24 hours (km)", "ADPT": "Mean dew point (deg C)", "AWBT": "Mean wet bulb (deg C)",
    "ASTP": "Mean station pressure (hPa)", "RHAV": "Mean relative humidity (%)",
    "RHMX": "Highest relative humidity (%)", "RHMN": "Lowest relative humidity (%)",
    "AWDR": "Mean wind direction (deg)", "WSF1": "Fastest 1-min wind (m/s)", "WDF1": "Fastest 1-min wind dir. (deg)",
    "WSF2": "Fastest 2-min wind (m/s)", "WDF2": "Fastest 2-min wind dir. (deg)",
    "WSF5": "Fastest 5-sec wind (m/s)", "WDF5": "Fastest 5-sec wind dir. (deg)", "WSFG": "Peak gust (m/s)",
    "WDFG": "Peak gust direction (deg)", "WSFI": "Highest instant wind (m/s)",
    "WDFI": "Highest instant wind dir. (deg)", "WSFM": "Fastest mile wind (m/s)",
    "WDFM": "Fastest mile wind dir. (deg)", "FMTM": "Time of fastest wind (HHMM)", "PSUN": "Possible sunshine (%)",
    "TSUN": "Total sunshine (minutes)", "ACMC": "Cloudiness, 24 h, ceilometer (%)",
    "ACMH": "Cloudiness, 24 h, observed (%)", "ACSC": "Cloudiness, day, ceilometer (%)",
    "ACSH": "Cloudiness, day, observed (%)", "THIC": "Ice thickness on water (mm)", "FRGB": "Frozen ground base (cm)",
    "FRGT": "Frozen ground top (cm)", "FRTH": "Frozen ground thickness (cm)", "GAHT": "River-gauge difference (cm)",
    "MDPR": "Multiday precipitation (mm)", "DAPR": "Days in multiday precipitation",
    "DWPR": "Wet days in multiday total", "MDSF": "Multiday snowfall (mm)", "DASF": "Days in multiday snowfall",
    "MDEV": "Multiday evaporation (mm)", "DAEV": "Days in multiday evaporation", "DAWM": "Days in multiday wind movement",
    "MDTX": "Multiday highest temp. (deg C)", "DATX": "Days in multiday highest temp.",
    "MDTN": "Multiday lowest temp. (deg C)", "DATN": "Days in multiday lowest temp.",
    "EMXT": "Month's highest temp. (deg C)", "EMNT": "Month's lowest temp. (deg C)",
    "EMXP": "Highest daily precip. (mm)", "EMSN": "Highest daily snowfall (mm)", "EMSD": "Highest daily snow depth (mm)"}
WEATHER_HEADERS = {
    "01": "Fog", "02": "Heavy fog", "04": "Ice pellets or small hail", "05": "Hail", "07": "Dust, ash or sand",
    "10": "Tornado or funnel cloud", "16": "Rain", "18": "Snow or ice crystals", "19": "Unknown precipitation",
    "22": "Ice or freezing fog"}


def header(code):
    """The short header of a daily element's column (see HEADERS)."""
    if code in HEADERS:
        return HEADERS[code]
    el = element(code)
    if el is None:
        return code
    if el.family == "count":
        what = WEATHER_HEADERS.get(code[2:], WEATHER_TYPES.get(code[2:], "Weather type " + code[2:]))
        return what + (", vicinity" if code.startswith("WV") else "")
    if code[:2] in ("SN", "SX") and code not in ELEMENTS:
        return "Soil {}, {}, {} (deg C)".format("lowest" if code[:2] == "SN" else "highest",
                                                SOIL_COVER[code[2]].replace(" ground", "").replace(" cover", ""),
                                                SOIL_DEPTH[code[3]])
    return el.alias


def month_header(code, alias):
    """The short header of a monthly column, whose full words are ``alias`` (month_codes)."""
    if code == "SNWD_Mis":
        return "Days with no snow depth"
    if code.endswith("_Mis"):
        return "Days missing: " + code[:-4]
    if code.endswith("_Acc"):
        return "Days in multiday totals: " + code[:-4]
    el = element(code)
    if el is None or el.family == "none":
        return HEADERS.get(code, alias)
    if el.family == "count":
        return "Days with: " + header(code)
    if el.family == "dir":
        return header(code)
    if el.family in ("tmax", "tmin"):
        return "Mean daily {} (deg C)".format("highest" if el.family == "tmax" else "lowest")
    if el.family == "total":
        return "Total: " + header(code)
    if el.family in ("mean", "mdir"):
        return header(code) if header(code).startswith("Mean ") else "Mean: " + header(code)
    return header(code)


# the months' statistics that GSOM names, and what they are of
MONTH_EXTREMES = {"TMAX": ("EMXT", "Highest temperature of the month"),
                  "TMIN": ("EMNT", "Lowest temperature of the month"),
                  "PRCP": ("EMXP", "Highest daily precipitation of the month"),
                  "SNOW": ("EMSN", "Highest daily snowfall of the month"),
                  "SNWD": ("EMSD", "Highest daily snow depth of the month")}


def element(code):
    """The Element of a code, including the patterned ones (SN*#, SX*#, WT**, WV**); None when unknown."""
    e = ELEMENTS.get(code)
    if e is not None:
        return e
    m = re.match(r"^(SN|SX)([0-8])([1-7])$", code or "")
    if m:
        kind = "Lowest" if m.group(1) == "SN" else "Highest"
        return Element(code, "{} soil temperature, {} at {}".format(
            kind, SOIL_COVER.get(m.group(2), "unknown cover"), SOIL_DEPTH.get(m.group(3), "unknown depth")),
            0.1, _C, "mean")
    m = re.match(r"^(WT|WV)(\d\d)$", code or "")
    if m:
        what = WEATHER_TYPES.get(m.group(2), "weather type " + m.group(2))
        return Element(code, ("{} (1 = reported)" if m.group(1) == "WT" else "{} in the vicinity (1 = reported)")
                       .format(what), 1.0, "", "count")
    return None


def element_order(codes):
    """Codes in the order the table gives them: the named elements as listed, then soil, then weather types,
    then any not known."""
    known = list(ELEMENTS)

    def key(c):
        if c in ELEMENTS:
            return (0, known.index(c), c)
        if c[:2] in ("SN", "SX"):
            return (1, 0, c)
        if c[:2] in ("WT", "WV"):
            return (2, 0, c)
        return (3, 0, c)
    return sorted(set(codes), key=key)


# ---------------------------------------------------------------------------
#  GHCNh variables
# ---------------------------------------------------------------------------
class HourVar(object):
    """A GHCNh variable as the hourly table writes it: the file's column, the table's short name, num or text,
    units and alias."""

    def __init__(self, column, short, kind, units, label):
        self.column, self.short, self.kind, self.units, self.label = column, short, kind, units, label

    @property
    def alias(self):
        return "{} ({})".format(self.label, self.units) if self.units else self.label


_HV = [
    HourVar("temperature", "TEMP", "num", _C, "Air temperature"),
    HourVar("dew_point_temperature", "DEWP", "num", _C, "Dew point temperature"),
    HourVar("relative_humidity", "RH", "num", _PCT, "Relative humidity"),
    HourVar("wet_bulb_temperature", "WETB", "num", _C, "Wet bulb temperature"),
    HourVar("station_level_pressure", "STNP", "num", _HPA, "Station level pressure"),
    HourVar("sea_level_pressure", "SLP", "num", _HPA, "Sea level pressure"),
    HourVar("altimeter", "ALTM", "num", _HPA, "Altimeter setting"),
    HourVar("pressure_3hr_change", "P3HR", "num", _HPA, "Change of pressure over the last 3 hours"),
    HourVar("wind_direction", "WDIR", "num", _DEG, "Wind direction"),
    HourVar("wind_speed", "WSPD", "num", _MS, "Wind speed"),
    HourVar("wind_gust", "GUST", "num", _MS, "Wind gust"),
    HourVar("precipitation", "PRCP", "num", _MM, "Precipitation of the hour"),
    HourVar("precipitation_3_hour", "PRCP_3H", "num", _MM, "Precipitation of the last 3 hours"),
    HourVar("precipitation_6_hour", "PRCP_6H", "num", _MM, "Precipitation of the last 6 hours"),
    HourVar("precipitation_9_hour", "PRCP_9H", "num", _MM, "Precipitation of the last 9 hours"),
    HourVar("precipitation_12_hour", "PRCP_12H", "num", _MM, "Precipitation of the last 12 hours"),
    HourVar("precipitation_15_hour", "PRCP_15H", "num", _MM, "Precipitation of the last 15 hours"),
    HourVar("precipitation_18_hour", "PRCP_18H", "num", _MM, "Precipitation of the last 18 hours"),
    HourVar("precipitation_21_hour", "PRCP_21H", "num", _MM, "Precipitation of the last 21 hours"),
    HourVar("precipitation_24_hour", "PRCP_24H", "num", _MM, "Precipitation of the last 24 hours"),
    HourVar("snow_depth", "SNWD", "num", _MM, "Snow depth"),
    HourVar("visibility", "VIS", "num", _KM, "Visibility"),
    HourVar("ceiling_height", "CEIL", "text", "", "Ceiling height and code (meters; see NOAA's sky cover codes)"),
    HourVar("sky_condition", "SKY", "text", "", "Sky condition codes (see NOAA's sky cover codes)"),
    HourVar("sky_condition_baseht", "SKY_HT", "text", "", "Sky condition base heights (meters, coded)"),
] + [HourVar("sky_cover_layer_{}".format(i), "LAYER{}".format(i), "text", "",
             "Cloud layer {} cover code".format(i)) for i in range(1, 5)] \
  + [HourVar("sky_cover_layer_baseht_{}".format(i), "LAYER{}_HT".format(i), "text", "",
             "Cloud layer {} base height (meters, coded)".format(i)) for i in range(1, 5)] \
  + [HourVar("sky_cover_summation_{}".format(i), "SUMM{}".format(i), "text", "",
             "Sky cover summation {} code".format(i)) for i in range(1, 5)] \
  + [HourVar("sky_cover_summation_baseht_{}".format(i), "SUMM{}_HT".format(i), "text", "",
             "Sky cover summation {} base height (meters, coded)".format(i)) for i in range(1, 5)] \
  + [HourVar("pres_wx_{}{}".format(s, i), "WX_{}{}".format(s, i), "text", "",
             "Present weather, {} report {} (code)".format(
                 {"MW": "manual", "AU": "automated (ASOS/AWOS)", "AW": "automated"}[s], i))
     for s in ("MW", "AU", "AW") for i in range(1, 4)]
HOUR_VARS = collections.OrderedDict((v.column, v) for v in _HV)


def hour_header(var):
    """The short header of an hourly column (see HEADERS)."""
    n = var.short[-1] if var.short[-1].isdigit() else var.short[-4:-3]
    if var.short.startswith("WX_"):
        return "Weather, {} {} (code)".format(
            {"MW": "manual", "AU": "ASOS/AWOS", "AW": "automated"}[var.short[3:5]], n)
    if var.short.startswith("LAYER") or var.short.startswith("SUMM"):
        what = "Cloud layer" if var.short.startswith("LAYER") else "Sky summation"
        return "{} {} {}".format(what, n, "base (m, coded)" if var.short.endswith("_HT") else "cover code")
    return {"WDIR": "Wind direction (deg)", "CEIL": "Ceiling height and code", "SKY": "Sky condition codes",
            "SKY_HT": "Sky base heights (m, coded)", "P3HR": "Pressure change, 3 hours (hPa)"}.get(
                var.short, var.alias.replace("of the last ", ", ").replace(" ,", ",").replace("degrees C", "deg C"))


TOTAL_HOURS = (6, 12, 24)            # the synoptic totals a day of precipitation can be made of


_FAIL_ANYWHERE = set("abcdefhiklmnopqrstuvwxz")     # GHCNh's integrated checks, o/f of the derived values, q
_LEGACY_313 = {"313", "314", "315", "322", "335", "343", "344", "346"}
_LEGACY_220 = {"220", "221", "222", "223", "347", "348"}
_PRCP_NOT_A_TOTAL = set("1357IJ4")                  # measurement codes: impossible, missing, accumulated ...
_VRB = re.compile(r"(?<![A-Z0-9])VRB\d{2,3}(?:G\d{2,3})?(?:KT|MPS|KMH)")   # a variable wind in a report's text


def prcp_not_a_total(code, source=None):
    """True when the measurement code of an hourly precipitation value says that the value is not the total of
    its hours (GHCNh documentation, Table 2): 1 the measurement was impossible or inaccurate, 3 and 4 the
    beginning and end of a period whose amount was gathered at its end, 5 and 7 the beginning of a deleted or
    missing period, I and J an incomplete amount. The hourly precipitation stations (source 382) give the
    number of hours of the period instead: more than one hour is not an hour's total. A trace (2 or T), an
    estimate (E) and the ends of deleted and missing periods (6, 8) are totals."""
    mc = str(code or "").strip().split(";")[0].strip()
    if not mc:
        return False
    if str(source or "").strip() == "382" and mc.isdigit():
        return int(mc) > 1
    return any(ch in _PRCP_NOT_A_TOTAL for ch in mc)
# Report types whose values in the hourly column "precipitation" are not the total of an hour (module
# docstring, 8 December 2026). Their 6-, 12- and 24-hour totals are used as every other report type's.
NOT_HOURLY_TOTALS = frozenset(["FM94_1"])
# An airport's hourly precipitation is a RUNNING total that starts again after its routine report (FM15), which
# "comes near the end of the hour: at or after minute 45" (GHCNh documentation, section IX); a report between two
# routine reports (FM16, and some FM15) carries the total so far. So a report filed in the minutes AFTER the
# routine report belongs to the NEXT hour, and "the last report of the clock hour" took it for the hour's total:
# Sheridan, Wyoming, 8 July 2026, 23:53 UTC 4.6 mm, 23:55 UTC 0.3 mm, and the table said 0.3 (independent review,
# 2026-12-25). Measured that day on NOAA's files of seven U.S. airports against their GHCN-Daily records: with
# such reports filed under the next hour the days' totals differ from the daily record by 24 to 48 percent less
# (Sheridan 28.5 to 19.7 mm over 112 days, Quillayute 102.9 to 53.3 mm over 113), and by more at no station.
AIRPORT_REPORTS = frozenset(["FM15", "FM16"])
# For dates after the end of NOAA's hourly inventory, a record is presumed to go on when it reported in one of
# the inventory's last so many months, and its file then says whether it does. Taken as "reported in the LAST
# month", records whose reports reach the inventory late were dropped though NOAA's files held their data
# (independent review, 2026-12-25: Oak Creek Canyon, Arizona, 720 hourly values in June 2026, and a run for June
# 2026 found "no station"). In the inventory that ends in February 2026, 10,178 records report in its last
# month; 1,444 more stop in the three months before it (1,309 of them in December 2025), 2,652 in the six
# months before, 3,071 in the twelve. THE NUMBER IS JEFF'S TO CHOOSE (put to him 2026-12-25).
STILL_REPORTING_MONTHS = 12
ROUTINE_REPORT = "FM15"


def routine_minute(minutes_of_hour):
    """The minute of the hour at which a station files its routine airport report, from the minutes of the
    routine reports in one of its files: the minute most of them share, when there are at least ten, more than
    half are at that minute, and it is minute 45 or later. None when the file shows no such minute (then no
    report is taken to follow a routine one)."""
    counts = collections.Counter(minutes_of_hour)
    n = sum(counts.values())
    if n < 10:
        return None
    minute, most = counts.most_common(1)[0]
    if minute < 45 or 2 * most <= n:
        return None
    return minute


def qc_failed(code, source=None):
    """True when GHCNh's quality code says a value failed: a lowercase letter (the checks applied to every
    source after they are merged, and the o/f of derived humidity); 2, 3, 6 or 7 from the legacy sources 313-346
    (suspect or erroneous; also for sources not listed); 2, 3 or 5 from sources 220-223, 347, 348 (suspect,
    erroneous, removed); 1 or 3 from source 345; a failure letter of source 382 (GHCNh documentation, Table 3)."""
    if code is None:
        return False
    src = str(source or "").strip()
    for part in str(code).split(";"):
        p = part.strip()
        if not p:
            continue
        if any(ch in _FAIL_ANYWHERE for ch in p):
            return True
        if src == "382":
            if any(ch in "XNYKGOZMDQRA" for ch in p):
                return True
            continue
        if src in _LEGACY_220:
            if p in ("2", "3", "5"):
                return True
            continue
        if src == "345":
            if p in ("1", "3"):
                return True
            continue
        if p in ("2", "3", "6", "7"):
            return True
    return False


# ---------------------------------------------------------------------------
#  small helpers
# ---------------------------------------------------------------------------
def offset_for(lon):
    """The whole hours local standard time is ahead of UTC at a longitude (15 degrees to the hour): no
    country's clock, no daylight saving. The arithmetic of ERA5 Climate Data."""
    try:
        return int(max(-12, min(14, math.floor(float(lon) / 15.0 + 0.5))))
    except (TypeError, ValueError):
        return 0


def offset_words(offset):
    return "UTC" if not offset else "UTC{}{}".format("+" if offset > 0 else "-", abs(int(offset)))


def km_between(lat1, lon1, lat2, lon2):
    """Distance on a sphere of 6,371.0088 km (the mean radius of the WGS 84 ellipsoid): for pairing records
    within a few kilometers, where the ellipsoid's difference is a few meters."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    d = (math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 6371.0088 * 2 * math.asin(min(1.0, math.sqrt(d)))


class NearIndex(object):
    """Places (lat, lon, item) sorted into bands of latitude, to find those within a few kilometers of a place
    without measuring to every one of them (NOAA's lists hold 170,000 stations). ``km`` is the largest distance
    that will be asked for. A band is a little wider than that distance, so a place within it is in the asked
    place's own band or one beside it; within a band the places are in order of longitude, and only those in
    the span of longitude the distance can reach are measured. Distances are km_between's."""

    def __init__(self, places, km):
        self.km = float(km)
        self.step = self.km / 110.0                  # degrees; a degree of latitude is 111.19 km on km_between's sphere
        bands = collections.defaultdict(list)
        for lat, lon, item in places:
            bands[int(math.floor(lat / self.step))].append((lon, lat, item))
        self.bands = {}
        for b, rows in bands.items():
            rows.sort(key=lambda r: r[0])
            self.bands[b] = ([r[0] for r in rows], rows)

    def within(self, lat, lon, km=None):
        """[(km, item)] of the places within ``km`` (not more than the index's own) of a place, nearest first."""
        km = self.km if km is None else min(float(km), self.km)
        out = []
        b = int(math.floor(lat / self.step))
        cos = math.cos(math.radians(min(90.0, abs(lat) + self.step)))
        reach = self.step / cos if cos > 0.05 else 360.0     # degrees of longitude; near a pole, the whole band
        whole = reach >= 180.0 or lon - reach < -180.0 or lon + reach > 180.0
        for k in (b - 1, b, b + 1):
            band = self.bands.get(k)
            if band is None:
                continue
            lons, rows = band
            i, j = (0, len(rows)) if whole else (bisect.bisect_left(lons, lon - reach),
                                                 bisect.bisect_right(lons, lon + reach))
            for o, a, item in rows[i:j]:
                d = km_between(lat, lon, a, o)
                if d <= km:
                    out.append((d, item))
        out.sort(key=lambda t: t[0])
        return out


NEAR_KM = 2.0                        # records of a run this near to each other are warned of (Jeff, 7 December 2026)


def nearest_others(records, km=NEAR_KM):
    """{key: (key of the nearest OTHER record, km)} for every record that has one within ``km``. ``records``:
    (key, lat, lon). Ties go to the smaller key."""
    index = NearIndex([(lat, lon, key) for key, lat, lon in records], km)
    out = {}
    for key, lat, lon in records:
        best = None
        for d, other in index.within(lat, lon, km):
            if other == key:
                continue
            if best is None or (d, str(other)) < (best[1], str(best[0])):
                best = (other, d)
        if best is not None:
            out[key] = best
    return out


def as_date(value):
    """A date from a date, a datetime or text (YYYY-MM-DD, or the system's own short form). None for None."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    text = str(value).strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y", "%d.%m.%Y", "%Y-%m-%d %H:%M:%S", "%m/%d/%Y %I:%M:%S %p"):
        try:
            return datetime.datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    raise StationError("\"{}\" is not a date this tool can read: give it as YYYY-MM-DD.".format(text))


def day_ordinal(d):
    return d.toordinal() - _EPOCH_ORD


def date_of_day(n):
    return datetime.date.fromordinal(int(n) + _EPOCH_ORD)


def minute_key(text):
    """'2026-01-01T00:53:00' -> minutes since 1 January 1970 (UTC). None when it cannot be read."""
    try:
        s = str(text)
        d = datetime.date(int(s[0:4]), int(s[5:7]), int(s[8:10]))
        return day_ordinal(d) * 1440 + int(s[11:13]) * 60 + int(s[14:16])
    except (ValueError, TypeError, IndexError):
        return None


def time_of_hour(h):
    """An hour key (hours since 1970) -> datetime."""
    return datetime.datetime(1970, 1, 1) + datetime.timedelta(hours=int(h))


def _num(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        f = float(v)
    else:
        t = str(v).strip()
        if not t:
            return None
        try:
            f = float(t)
        except ValueError:
            return None
    if math.isnan(f) or f <= -9998.0:
        return None
    return f + 0.0                       # -0.0 becomes 0.0


def _round(v, places=2):
    return None if v is None else round(float(v), places)


def month_range(year, month):
    first = datetime.date(year, month, 1)
    return first, datetime.date(year, month, calendar.monthrange(year, month)[1])


# ---------------------------------------------------------------------------
#  the folder of downloaded files (the pattern of PRISM Climate Data)
# ---------------------------------------------------------------------------
def settings_path():
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "JennessEnterprises", "WildlifeTools", SETTINGS_NAME)


def default_folder():
    """Where the files go when no folder has ever been given: a folder in the user's own folder, outside every
    project (not Documents, which Windows may copy to OneDrive)."""
    return os.path.join(os.path.expanduser("~"), FOLDER_NAME)


def _read_settings():
    try:
        with open(settings_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def same_folder(a, b):
    return bool(a) and bool(b) and os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


def remembered_folder():
    text = _read_settings().get("download_folder")
    if isinstance(text, str) and text.strip():
        return os.path.normpath(text.strip())
    return None


def remember_folder(folder):
    """Writes the folder to the settings file, keeping whatever else it holds. None, or why it could not."""
    try:
        path = settings_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        data = _read_settings()
        data["download_folder"] = os.path.normpath(os.path.abspath(folder))
        tmp = path + ".part"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, path)
        return None
    except (OSError, TypeError, ValueError) as e:
        return str(e)


def choose_folder(given=None):
    """(folder, how, lost) as in prism_climate.choose_folder."""
    text = "" if given in (None, "") else str(given).strip().strip('"').strip()
    if text:
        return os.path.normpath(os.path.abspath(text)), HOW_GIVEN, None
    kept = remembered_folder()
    if not kept or same_folder(kept, default_folder()):
        return default_folder(), HOW_DEFAULT, None
    if os.path.isdir(kept):
        return kept, HOW_REMEMBERED, None
    if os.path.isdir(os.path.dirname(kept)):
        return kept, HOW_REMADE, None
    return default_folder(), HOW_LOST, kept


def folder_to_offer():
    try:
        folder, how, _lost = choose_folder(None)
        # as in prism_climate.folder_to_offer: a remembered folder that cannot be found offers nothing, so
        # that the dialog warns and the run does not remember the default folder in its place (2026-12-25)
        if how == HOW_LOST:
            return None
        return folder if os.path.isdir(folder) else None
    except Exception:                                            # noqa: BLE001
        return None


def check_folder(path):
    """None when the path can be the folder of downloaded files, or why it cannot."""
    p = str(path or "").strip()
    low = p.lower().replace("/", "\\").rstrip("\\")
    if not low:
        return "Give a folder for the downloaded files."
    if low.split("\\")[0] in ("memory", "in_memory") or any(
            low.endswith(e) or (e + "\\") in low for e in (".gdb", ".sde")):
        return ("NOAA's files are kept in a folder on disk: they cannot go into a geodatabase or to memory.")
    if os.path.isfile(p):
        return "{} is a file, not a folder.".format(p)
    return None


# Jeff, 7 December 2026: a run into the default folder says that any folder may be chosen, and that people who
# share a network drive should share one folder, so that one download of the station lists serves all of them
ANY_FOLDER = ("Any folder can be given in its place, and the tool remembers it for every project. Where several "
              "people use this tool and share a network drive, it is best that all of them give the same folder on "
              "that drive: a file one of them has downloaded, NOAA's station lists (about {} MB) among them, then "
              "serves the others too, until NOAA has a newer copy.".format(CATALOG_MB))


def folder_notes(how, folder, lost=None):
    """(text, is a warning) about a folder that was not named, or that is the default folder; (None, False) for
    any other folder that was named."""
    if how == HOW_DEFAULT or (how == HOW_GIVEN and same_folder(folder, default_folder())):
        return ("The downloaded files go to {}, the folder the tool uses until another is chosen. {}".format(
            folder, ANY_FOLDER), False)
    if how == HOW_REMEMBERED:
        return ("No folder was given for the downloaded files, so the tool uses the one it remembers from an "
                "earlier run: {}.".format(folder), False)
    if how == HOW_REMADE:
        return ("No folder was given for the downloaded files. The one the tool remembers, {}, is no longer "
                "there, so it is made again in the same place and the files are downloaded afresh.".format(folder),
                True)
    if how == HOW_LOST:
        return ("The folder the tool remembers for the downloaded files, {}, cannot be found. If it is on a drive "
                "that is not connected, connect the drive and run the tool again. For this run the files go to "
                "{}. The tool still remembers that folder.".format(lost, folder), True)
    return (None, False)


def catalog_folder(folder):
    return os.path.join(folder, "catalog")


def daily_path(folder, sid):
    return os.path.join(folder, "daily", "ghcnd_{}.csv".format(sid))


def hourly_path(folder, sid, year):
    return os.path.join(folder, "hourly", str(int(year)), "GHCNh_{}_{}.parquet".format(sid, int(year)))


def daily_url(sid):
    return DAILY_ACCESS + "{}.csv".format(sid)


def hourly_url(sid, year):
    return HOURLY_YEARS + "{0}/parquet/GHCNh_{1}_{0}.parquet".format(int(year), sid)


# ---------------------------------------------------------------------------
#  NOAA's server
# ---------------------------------------------------------------------------
PART_AGE = 24 * 3600.0
REPLACE_TRIES = 5
REPLACE_WAIT = 0.4
_OWN_PART = re.compile(r"^(ghcnd[-_].+|ghcnh-.+|GHCNh_.+)\.[0-9a-f]{8}\.part$")


def _remove(path):
    """Removes a file. True when it is not there afterwards. Never raises."""
    try:
        if os.path.exists(path):
            os.remove(path)
    except OSError:
        pass
    return not os.path.exists(path)


def not_written_words(folder, url, error):
    """The error for a file that could not be written into the folder of downloaded files. What goes wrong on
    THIS computer (a full drive, a folder that may not be written to) is told apart from what goes wrong on
    the way from NOAA: until 2026-12-26 both were one error, the run said that NOAA's server had stopped
    sending, and it asked NOAA for the file a second time (the fault PRISM Climate Data had: tracker entry
    50)."""
    return ("{} could not be written to ({}), so the file from {} is not there. That is a fault of the folder "
            "or of its drive (a full drive, or no permission to write there) and not of NOAA, so the tool did "
            "not ask NOAA for the file again. Free some space, or choose another folder for the downloaded "
            "files, and run the tool again.".format(
                folder or "The folder for the downloaded files", " ".join(str(error).split())[:300], url))


def _sweep_parts(folder):
    """Removes this tool's own unfinished downloads more than a day old in a folder (what a killed run left).
    A younger one may be another person's download in a shared folder and is left alone. Never raises."""
    try:
        now = time.time()
        for name in os.listdir(folder):
            if _OWN_PART.match(name):
                p = os.path.join(folder, name)
                try:
                    if now - os.path.getmtime(p) > PART_AGE:
                        os.remove(p)
                except OSError:
                    pass
    except OSError:
        pass


class Service(object):
    """NOAA's file server. ``head`` asks a file's size and date, ``fetch`` writes a file. A test gives the
    engine another object with the same methods, or points the addresses at a stand-in."""

    def __init__(self, pause=PAUSE):
        self.pause = pause
        self._last = 0.0
        self._swept = set()
        self.requests = 0
        self.down = None                 # what was said when the server refused or could not be reached at
        #                                  every try of a request: nothing more is asked by this object (a run)

    def _wait(self, cancelled=None, seconds=None):
        wait_until = self._last + (self.pause if seconds is None else seconds)
        while True:
            left = wait_until - time.time()
            if left <= 0:
                break
            if cancelled is not None and cancelled():
                raise Cancelled()
            time.sleep(min(0.25, left))
        self._last = time.time()

    def _answered(self):
        """The pause between requests runs from the END of an answer, also of one that failed. It ran from
        the moment a request was sent, so a file that took longer than the pause to come was followed by the
        next request at once, and a request that had hung until its time-out was tried again at once (tracker
        entry 54, 26 December 2026; PRISM Climate Data's Service._answered is the same)."""
        self._last = time.time()

    def _open(self, url, method="GET", cancelled=None, timeout=None):
        if self.down is not None:
            raise ServerDown("{} After that the tool asked NOAA's server nothing more in this run, so {} was "
                             "not asked for. Run the tool again later.".format(self.down, url), self.down)
        last = None
        down = False
        asked = None                     # the seconds the server asked to be left alone, the last time
        for attempt in range(TRIES):
            self._wait(cancelled, None if attempt == 0 else max(
                BUSY_WAITS[min(attempt - 1, len(BUSY_WAITS) - 1)], asked or 0.0))
            self.requests += 1
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT}, method=method)
            try:
                return urllib.request.urlopen(req, timeout=TIMEOUT if timeout is None else timeout)
            except urllib.error.HTTPError as e:
                self._answered()
                if e.code == 404:
                    raise NotThere(url)
                try:
                    detail = e.read(400).decode("utf-8", "replace").strip() if method == "GET" else ""
                except Exception:                                # noqa: BLE001
                    detail = ""
                last = StationError("NOAA's server answered {} for {}.{}".format(
                    e.code, url, " It said: " + " ".join(detail.split())[:200] if detail else ""))
                if e.code not in (429, 500, 502, 503, 504):
                    raise last
                down = e.code in DOWN_CODES
                asked = retry_after(getattr(e, "headers", None)) if down else None
                if asked is not None and asked > LONGEST_WAIT:
                    last = StationError("NOAA's server answered {} for {} and asked for no more requests for "
                                        "{}.".format(e.code, url, _wait_words(asked)))
                    break
                continue
            except (urllib.error.URLError, http.client.HTTPException, OSError) as e:
                self._answered()
                last = StationError("NOAA's server at {} could not be reached ({}). Check the internet "
                                    "connection, or try again in a few minutes.".format(
                                        urllib.parse.urlsplit(url).netloc, getattr(e, "reason", e)))
                down, asked = True, None
                continue
        if down:
            self.down = " ".join(str(last).split())
        raise last

    def head(self, url, cancelled=None):
        """(size in bytes or None, last modified as seconds since 1970 or None). NotThere for 404."""
        resp = self._open(url, "HEAD", cancelled)
        try:
            length = G.promised_length(resp)
            stamp = resp.headers.get("Last-Modified")
        finally:
            resp.close()
            self._answered()
        modified = None
        if stamp:
            try:
                import email.utils
                modified = email.utils.parsedate_to_datetime(stamp).timestamp()
            except (TypeError, ValueError, IndexError, OverflowError):
                modified = None
        return length, modified

    def fetch(self, url, dest, cancelled=None, fault=None):
        """Downloads a file to ``dest``; returns its size. NotThere for 404. A transfer that breaks off is tried
        once more. Written under a name of its own and renamed when whole, so no one ever reads half a file
        (the folder may be shared). ``fault``: a function of a file's path that says why it is not the file it
        should be, or None (daily_file_fault, hourly_file_fault): what the server sent is tested before it gets
        the file's name, so a web page is never kept and never replaces a kept copy."""
        folder = os.path.dirname(dest)
        if folder:
            os.makedirs(folder, exist_ok=True)
            if folder not in self._swept:
                self._swept.add(folder)
                _sweep_parts(folder)
        part = "{}.{}.part".format(dest, uuid.uuid4().hex[:8])
        last = None
        for attempt in range(2):
            size = 0
            try:
                resp = self._open(url, "GET", cancelled)
                promised = G.promised_length(resp)
                try:
                    try:
                        f = open(part, "wb")
                    except OSError as e:
                        raise StationError(not_written_words(folder, url, e))
                    try:
                        while True:
                            block = resp.read(1 << 20)
                            if not block:
                                break
                            try:
                                f.write(block)
                            except OSError as e:
                                raise StationError(not_written_words(folder, url, e))
                            size += len(block)
                            if cancelled is not None and cancelled():
                                raise Cancelled()
                        try:
                            f.flush()
                        except OSError as e:
                            raise StationError(not_written_words(folder, url, e))
                    finally:
                        try:
                            f.close()
                        except OSError:
                            pass
                finally:
                    resp.close()
                    self._answered()
            except (http.client.HTTPException, OSError) as e:
                last = StationError("NOAA's server stopped sending {} part way ({}). Try again in a few "
                                    "minutes.".format(url, e))
                _remove(part)
                continue
            except BaseException:
                _remove(part)
                raise
            if promised is not None and size < promised:
                # Python reports a connection closed early as an ordinary end (gbif_occurrences.promised_length)
                last = StationError("NOAA's server stopped sending {} part way: {} of {} bytes came. Try again in "
                                    "a few minutes.".format(url, n0(size), n0(promised)))
                _remove(part)
                continue
            why = fault(part) if fault is not None else None
            if why:
                _remove(part)
                raise StationError("NOAA's server sent something for {} that is not the file asked for: {}. "
                                   "Nothing was kept of it. Try again in a few minutes.".format(url, why))
            for tries in range(REPLACE_TRIES):
                try:
                    os.replace(part, dest)
                    break
                except OSError:
                    if tries + 1 < REPLACE_TRIES:
                        time.sleep(REPLACE_WAIT)
                        continue
                    _remove(part)
                    if not os.path.isfile(dest):
                        raise
            return size
        raise last


class Downloads(object):
    """What a run fetched, kept and checked; which files it made (only those may be removed when downloads
    are not kept: a file that was in the folder before the run is never deleted)."""

    def __init__(self):
        self.fetched = 0
        self.bytes = 0
        self.kept = 0
        self.refreshed = 0
        self.missing = 0
        self.made_here = []
        self.deleted = 0
        self.not_deleted = []            # files this run downloaded and could not delete again
        self.unchecked = []              # (path, its time) of kept files NOAA could not be asked about
        self.unchecked_why = ""          # what the server said, the last time
        self.stale = []                  # (path, its time) of kept files NOAA has a newer copy of, which
        self.stale_why = ""              # could not be fetched; and what happened, the last time


def ensure_file(service, url, dest, downloads, check=True, max_age_hours=CHECK_AFTER_HOURS, cancelled=None,
                fault=None):
    """The kept copy of a file, fetched when there is none or when NOAA's copy is newer (asked only when
    ``check`` and the kept copy is older than ``max_age_hours``). Returns the path, or None when NOAA has no
    such file and none is kept. A kept copy is used when NOAA cannot be asked, and when NOAA's newer copy
    cannot be fetched: the run says so (unchecked_note, stale_note). ``fault``: see Service.fetch."""
    if os.path.isfile(dest):
        mtime = os.path.getmtime(dest)
        if not check or time.time() - mtime < max_age_hours * 3600.0:
            downloads.kept += 1
            return dest
        try:
            length, modified = service.head(url, cancelled)
        except NotThere:
            downloads.kept += 1
            return dest
        except StationError as e:
            # NOAA refused or could not be reached: the kept copy is used, and the run SAYS so (unchecked_note).
            # Until 2026-12-25 it said nothing, and the messages, the citation's access date and the note on
            # how current the data are all read as if the files were NOAA's of that day (independent review).
            downloads.kept += 1
            downloads.unchecked.append((dest, mtime))
            downloads.unchecked_why = " ".join(str(getattr(e, "first", None) or e).split())
            return dest
        size = os.path.getsize(dest)
        if (modified is not None and modified > mtime + 1.0) or (length is not None and length != size):
            had = True
        else:
            try:
                os.utime(dest, None)                 # checked now: not asked again for a while
            except OSError:
                pass
            downloads.kept += 1
            return dest
    else:
        had = False
    try:
        size = (service.fetch(url, dest, cancelled) if fault is None
                else service.fetch(url, dest, cancelled, fault=fault))
    except NotThere:
        downloads.missing += 1
        return dest if had else None
    except StationError as e:
        if not had:
            raise
        # NOAA has a newer copy, and it broke off, was refused or was not the file: the kept copy is whole and
        # is used, and the run SAYS so (stale_note). Until 2026-12-25 the whole run failed (independent review).
        downloads.kept += 1
        downloads.stale.append((dest, mtime))
        downloads.stale_why = " ".join(str(getattr(e, "first", None) or e).split())
        return dest
    downloads.fetched += 1
    downloads.bytes += size
    if had:
        downloads.refreshed += 1
    else:
        downloads.made_here.append(dest)
    return dest


# ---------------------------------------------------------------------------
#  the station lists
# ---------------------------------------------------------------------------
# The third character of an ID. GHCN-Daily's readme (section IV) defines 0, 1, C, E, M, N, P, R, S and W; GHCNh's
# documentation (version 1.1.0, updated March 10, 2026, section II) defines A, I, L and U as well, which 16,577
# of its 38,870 records have (the field was empty for them to 2026-12-25).
NETWORKS = {"0": "unspecified", "1": "CoCoRaHS", "C": "U.S. Cooperative Network", "E": "ECA&D",
            "M": "WMO number", "N": "National meteorological or hydrological service", "P": "Pre-Coop",
            "R": "RAWS (Remote Automatic Weather Stations)", "S": "SNOTEL", "W": "WBAN number",
            "A": "Retired WMO identifier used by the USAF 14th Weather Squadron",
            "I": "International Civil Aviation Organization (ICAO) identifier",
            "L": "U.S. National Weather Service Location Identifier (NWSLI)", "U": "unspecified"}


class Station(object):
    """A GHCN-Daily station or a GHCNh hourly record."""

    def __init__(self, sid, lat, lon, elev, state, name, wmo, icao, kind):
        self.id, self.lat, self.lon = sid, lat, lon
        self.elev = elev
        self.state = (state or "").strip()
        self.name = (name or "").strip()
        # A WMO number is five digits, block and station (01001 and up). NOAA's hourly list also holds, in that
        # column, "400" for 445 records, and a few words: those are no number, and never match a station.
        wmo = (wmo or "").strip()
        self.wmo = wmo if wmo.isdigit() and int(wmo) >= 1001 else ""
        self.wmo_number = int(self.wmo) if self.wmo else None
        self.icao = (icao or "").strip()
        self.kind = kind
        self.elements = {}               # GHCN-Daily: code -> [first year, last year]
        self.months = {}                 # GHCNh: year -> 12 counts of records
        self.country = ""                # its name, filled in from ghcnd-countries.txt

    @property
    def network(self):
        return NETWORKS.get(self.id[2:3], "") if len(self.id) > 2 else ""

    @property
    def years(self):
        """(first, last) year of data from the inventory, or (None, None)."""
        if self.kind == KIND_DAILY:
            if not self.elements:
                return None, None
            return (min(v[0] for v in self.elements.values()), max(v[1] for v in self.elements.values()))
        ys = [y for y, c in self.months.items() if any(c)]
        return (min(ys), max(ys)) if ys else (None, None)

    def has_data(self, d0, d1, inventory_end=None):
        """Whether the inventory says the record has data between the dates d0 and d1: in some year of them for
        a GHCN-Daily station (its inventory knows years), in some month of them for an hourly record. For months
        after the GHCNh inventory's end (``inventory_end``, a (year, month)), an hourly record with data in one
        of the inventory's last STILL_REPORTING_MONTHS months is presumed to go on (the files are newer than
        the inventory, and the file then says whether it does)."""
        if self.kind == KIND_DAILY:
            return any(not (v[1] < d0.year or v[0] > d1.year) for v in self.elements.values())
        active = False
        if inventory_end is not None:
            y, m = inventory_end
            for _n in range(STILL_REPORTING_MONTHS):
                counts = self.months.get(y)
                if counts and counts[m - 1] > 0:
                    active = True
                    break
                m -= 1
                if m < 1:
                    y, m = y - 1, 12
        y, m = d0.year, d0.month
        while (y, m) <= (d1.year, d1.month):
            if inventory_end is not None and (y, m) > tuple(inventory_end):
                return active
            counts = self.months.get(y)
            if counts and counts[m - 1] > 0:
                return True
            m += 1
            if m > 12:
                y, m = y + 1, 1
        return False

    def as_dict(self):
        y0, y1 = self.years
        return {"id": self.id, "name": self.name, "lat": self.lat, "lon": self.lon, "elevation": self.elev,
                "state": self.state, "country": self.country, "wmo": self.wmo, "icao": self.icao,
                "kind": self.kind, "network": self.network, "first_year": y0, "last_year": y1,
                "elements": element_order(self.elements) if self.kind == KIND_DAILY else []}


def _float(text, missing=None):
    try:
        v = float(text)
    except (TypeError, ValueError):
        return missing
    if missing is not None and v <= -999.0:
        return None
    return v


def read_daily_stations(path, keep=None):
    """{ID: Station} from ghcnd-stations.txt (fixed columns, readme section IV). ``keep(lat, lon)`` chooses."""
    out = {}
    with open(path, "r", encoding="latin-1") as f:
        for line in f:
            if len(line) < 40:
                continue
            lat, lon = _float(line[12:20]), _float(line[21:30])
            if lat is None or lon is None or (keep is not None and not keep(lat, lon)):
                continue
            sid = line[0:11].strip()
            elev = _float(line[31:37].strip(), missing=-999.0)
            out[sid] = Station(sid, lat, lon, elev, line[38:40], line[41:71], line[80:85], "", KIND_DAILY)
    return out


def read_daily_inventory(path, stations):
    """Fills each Station's ``elements`` from ghcnd-inventory.txt (readme section VII)."""
    with open(path, "r", encoding="latin-1") as f:
        for line in f:
            st = stations.get(line[0:11].strip())
            if st is None:
                continue
            try:
                code, y0, y1 = line[31:35].strip(), int(line[36:40]), int(line[41:45])
            except ValueError:
                continue
            have = st.elements.get(code)
            st.elements[code] = [min(y0, have[0]), max(y1, have[1])] if have else [y0, y1]


def read_hourly_stations(path, keep=None):
    """{ID: Station} from ghcnh-station-list.csv."""
    out = {}
    with open(path, "r", encoding="utf-8", errors="replace", newline="") as f:
        rows = csv.reader(f)
        head = next(rows, None)
        if not head:
            return out
        ix = {h.strip().upper(): i for i, h in enumerate(head)}

        def col(r, name):
            i = ix.get(name)
            return r[i] if i is not None and i < len(r) else ""
        for r in rows:
            lat, lon = _float(col(r, "LATITUDE")), _float(col(r, "LONGITUDE"))
            if lat is None or lon is None or (keep is not None and not keep(lat, lon)):
                continue
            sid = col(r, "GHCN_ID").strip() or col(r, "ID").strip()
            if not sid:
                continue
            out[sid] = Station(sid, lat, lon, _float(col(r, "ELEVATION"), missing=-999.0), col(r, "STATE"),
                               col(r, "NAME"), col(r, "WMO_ID"), col(r, "ICAO"), KIND_HOURLY)
    return out


def read_hourly_inventory(path, stations):
    """Fills each Station's ``months`` from ghcnh-inventory.txt (records per month); returns the inventory's
    own last (year, month) with any record, over all its stations."""
    end = None
    with open(path, "r", encoding="latin-1") as f:
        for line in f:
            p = line.split()
            if len(p) != 14 or not p[1].isdigit():
                continue
            year = int(p[1])
            if end is not None and year < end[0] and p[0] not in stations:
                continue                     # of no station asked for, and too old to be the inventory's end
            try:
                counts = [int(x) for x in p[2:]]
            except ValueError:
                continue
            last = max((m for m in range(12) if counts[m] > 0), default=None)
            if last is not None and (end is None or (year, last + 1) > end):
                end = (year, last + 1)
            st = stations.get(p[0])
            if st is not None:
                st.months[year] = counts
    return end


def read_countries(path):
    out = {}
    try:
        with open(path, "r", encoding="latin-1") as f:
            for line in f:
                if len(line) > 3:
                    out[line[0:2]] = line[3:].strip()
    except OSError:
        pass
    return out


def read_version(path):
    """GHCN-Daily's version from ghcnd-version.txt ('GHCN Daily 3.32-upd-2026120518' -> '3.32-upd-2026120518')."""
    try:
        with open(path, "r", encoding="latin-1") as f:
            text = f.read(400)
    except OSError:
        return None
    m = re.search(r"(\d+\.\d+[-\w.]*)", text)
    return m.group(1) if m else None


# The SHORTEST degree of latitude, in kilometers: at the equator, a(1 - e2) x pi / 180 on WGS 84 = 110.574 km.
# A margin in kilometers is turned into degrees of latitude with it, so that the rectangle is never short.
# It was 111.32 (a degree of LONGITUDE at the equator), which is longer than a degree of latitude below 60
# degrees: the first rectangle of a large distance ended up to 0.7 percent short to the north and south, less
# its 0.01 degree to spare, and a station in that strip was left out before the true distance was measured
# (about 0.6 km of strip for 300 km at 20 degrees of latitude; the pass of 26 December 2026, tracker entry 40).
KM_PER_DEGREE_LAT = 110.57


class Area(object):
    """A study area: a rectangle on WGS 84 (west, south, east, north; west > east crosses 180 degrees), and a
    finer test of a point when the area is a layer's features and a distance."""

    def __init__(self, box, contains=None, words=""):
        self.box = tuple(float(v) for v in box)
        self.contains_fine = contains
        self.words = words

    def in_box(self, lat, lon, margin_km=0.0):
        w, s, e, n = self.box
        dlat = margin_km / KM_PER_DEGREE_LAT
        if lat < s - dlat or lat > n + dlat:
            return False
        dlon = margin_km / max(1.0, 111.32 * math.cos(math.radians(min(89.0, abs(lat)))))
        if e < w:
            e += 360.0                   # the box crosses 180 degrees
        w, e = w - dlon, e + dlon
        if e - w >= 360.0:
            return True
        lon = ((lon - w) % 360.0) + w
        return w <= lon <= e

    def contains(self, lat, lon):
        if not self.in_box(lat, lon):
            return False
        return True if self.contains_fine is None else bool(self.contains_fine(lat, lon))


class Catalog(object):
    """The station lists and inventories, read for the stations in and near a study area."""

    def __init__(self, folder):
        self.folder = folder
        self.daily = {}
        self.hourly = {}
        self.countries = {}
        self.version = None
        self.inventory_end = None
        self.dated = {}                  # key -> the date NOAA's copy was written (the kept file's time)

    def path(self, key):
        for k, _url, name, _what in catalog_files():
            if k == key:
                return os.path.join(catalog_folder(self.folder), name)
        raise KeyError(key)


def ensure_catalog(folder, service, downloads, check=True, cancelled=None, say=None):
    """Fetches the station lists and inventories that are not kept, or older than CATALOG_DAYS and changed at
    NOAA. A list NOAA does not have (the version file) is left out."""
    os.makedirs(catalog_folder(folder), exist_ok=True)
    missing = [name for _k, _u, name, _w in catalog_files()
               if not os.path.isfile(os.path.join(catalog_folder(folder), name))]
    if missing and say is not None:
        mb = sum(_CATALOG_SIZES_MB.get(name, 0) for name in missing)
        say("Downloading NOAA's {} ({}, once: they are kept in {} and checked for news once a week).".format(
            "station lists and inventories" if mb else "list of countries and GHCN-Daily's version",
            "about {} MB".format(mb) if mb else "a few kilobytes", catalog_folder(folder)))
    for key, url, name, what in catalog_files():
        if cancelled is not None and cancelled():
            raise Cancelled()
        dest = os.path.join(catalog_folder(folder), name)
        # GHCN-Daily's version (270 bytes) is asked about as often as the station files are: asked about once a
        # week, like the lists, the citation could name a version up to a week older than the data it cites.
        got = ensure_file(service, url, dest, downloads, check=check, cancelled=cancelled,
                          max_age_hours=CHECK_AFTER_HOURS if key == "daily_version" else CATALOG_DAYS * 24.0)
        if got is None and key not in ("daily_version",):
            raise StationError("NOAA's server has no {} at {}: the tool cannot find stations without it.".format(
                what, url))


def load_catalog(folder, area=None, margin_km=SAME_ID_KM + 1.0, ids=None):
    """A Catalog of the stations in the area (and margin_km around it: NOAA's two lists can place one ID on
    either side of the area's edge), or of the IDs given."""
    cat = Catalog(folder)
    want = set(i.strip().upper() for i in ids) if ids else None

    def keep(lat, lon):
        return area is None or area.in_box(lat, lon, margin_km)
    cat.daily = read_daily_stations(cat.path("daily_stations"), keep if want is None else None)
    cat.hourly = read_hourly_stations(cat.path("hourly_stations"), keep if want is None else None)
    if want is not None:
        chosen = {s.id for s in list(cat.daily.values()) + list(cat.hourly.values()) if s.id.upper() in want}
        cat.daily = {k: v for k, v in cat.daily.items() if k in chosen}
        cat.hourly = {k: v for k, v in cat.hourly.items() if k in chosen}
        cat.chosen = chosen
    else:
        cat.chosen = None
    read_daily_inventory(cat.path("daily_inventory"), cat.daily)
    cat.inventory_end = read_hourly_inventory(cat.path("hourly_inventory"), cat.hourly)
    cat.countries = read_countries(cat.path("countries"))
    cat.version = read_version(cat.path("daily_version"))
    for st in list(cat.daily.values()) + list(cat.hourly.values()):
        st.country = cat.countries.get(st.id[:2], "")
    for key, _u, _n, _w in catalog_files():
        try:
            cat.dated[key] = datetime.date.fromtimestamp(os.path.getmtime(cat.path(key)))
        except OSError:
            pass
    return cat


# ---------------------------------------------------------------------------
#  which stations a run uses
# ---------------------------------------------------------------------------
class SameID(object):
    """A GHCN-Daily station and the hourly record NOAA files under the same ID, with the distance between the
    places its two lists give for that ID."""

    def __init__(self, daily, hourly, km):
        self.daily, self.hourly, self.km = daily, hourly, km


class Plan(object):
    """The stations a run reads: ``daily`` (GHCN-Daily stations), ``same_id`` (daily ID -> SameID: the hourly
    record of the same ID, whose reports continue the station's days where its daily record stops), ``hourly``
    (the hourly records under every other ID: stations of their own), for a time step and span."""

    def __init__(self, step, d0, d1):
        self.step, self.d0, self.d1 = step, d0, d1
        self.daily = []
        self.same_id = {}
        self.hourly = []
        self.inventory_end = None
        self.left_out = []               # (Station, why) of hourly records whose ID NOAA's lists place far apart

    @property
    def stations(self):
        return len(self.daily) + len(self.hourly)

    def estimate_bytes(self, folder=None):
        """The most the run would download, roughly (see download_sizes)."""
        s = self.download_sizes(folder)
        return s.new_bytes + s.kept_bytes

    def download_sizes(self, folder=None):
        """What the run may download: files that are not in the folder (their sizes estimated), and kept files old
        enough to be checked against NOAA's copy, which are fetched again whole when NOAA's is newer (their sizes
        as kept). A kept file checked a short time ago is used as it is, and counts nothing. Until 15 December 2026
        no kept file was counted, although NOAA gives every daily file a new date with each update, so that all of
        them are fetched again (Jeff's run of that day: 18 of 18)."""
        new_files = new_bytes = kept_files = kept_bytes = 0
        for _owner, is_new, size in self._may_download(folder):
            if is_new:
                new_files += 1
                new_bytes += size
            else:
                kept_files += 1
                kept_bytes += size
        return DownloadSizes(new_files, int(new_bytes), kept_files, int(kept_bytes))

    def sizes_by_station(self, folder=None):
        """{station ID: (files, bytes)}: what the run may download for each of its stations, counted as
        ``download_sizes`` counts it. The hourly files of a daily station's own ID belong to that station. The
        window adds up the stations the user left checked, so that it can ask before a large download."""
        out = {}
        for owner, _is_new, size in self._may_download(folder):
            files, total = out.get(owner, (0, 0))
            out[owner] = (files + 1, total + size)
        return {k: (n, int(b)) for k, (n, b) in out.items()}

    def _may_download(self, folder=None):
        """(station ID, not in the folder yet, bytes) for every file the run may download: a file that is not
        in the folder (its size estimated), or a kept file old enough to be compared with NOAA's copy (its size as
        kept). A kept file checked a short time ago is not among them."""
        now = time.time()
        wanted = []
        for st in self.daily:
            a, b = st.years
            row = BYTES_PER_DAY + BYTES_PER_ELEMENT * len(st.elements)
            wanted.append((st.id, daily_path(folder, st.id) if folder else None,
                           (b - a + 1) * 365 * row if a is not None else 0))
        for st, years in self.hourly_years():
            for y in years:
                wanted.append((st.id, hourly_path(folder, st.id, y) if folder else None,
                               BYTES_PER_RECORD * self._records(st, y)))
        out = []
        for owner, path, size in wanted:
            try:
                kept = os.stat(path) if path else None
            except OSError:
                kept = None
            if kept is None:
                out.append((owner, True, size))
            elif now - kept.st_mtime >= CHECK_AFTER_HOURS * 3600.0:
                out.append((owner, False, kept.st_size))
        return out

    def _records(self, st, year):
        counts = st.months.get(year)
        if counts and any(counts):
            return sum(counts)
        known = [sum(c) for y, c in st.months.items() if any(c)]
        return max(known[-3:]) if known else 9000

    def hourly_years(self):
        """(record, years) of every hourly file the run may need: the hourly stations' years, and for a daily
        station with an hourly record of the same ID, the years from the daily record's last inventory year
        (the hours are read only if the daily record stops before the span does)."""
        out = []
        y0, y1 = self.d0.year, self.d1.year
        for st in self.hourly:
            out.append((st, list(range(y0, y1 + 1))))
        for t in self.same_id.values():
            last = t.daily.years[1] or y0
            out.append((t.hourly, list(range(max(y0, last), y1 + 1))))
        return out


DownloadSizes = collections.namedtuple("DownloadSizes", "new_files new_bytes kept_files kept_bytes")


def download_words(s):
    """One sentence on what a run may download, for the report and for the window's second tab."""
    def files(n, what):
        return "{} {}file{}".format(n0(n), what, "" if n == 1 else "s")
    if not s.new_files and not s.kept_files:
        return "Nothing to download: the files needed are in the folder, checked less than a day ago."
    new = "about {} for {} not in the folder yet".format(G.size_words(s.new_bytes), files(s.new_files, ""))
    kept = ("{} for {}, which {} compared with NOAA's and downloaded again where NOAA's is newer".format(
        G.size_words(s.kept_bytes), files(s.kept_files, "kept "), "is" if s.kept_files == 1 else "are"))
    if not s.kept_files:
        return "To download: {}.".format(new)
    if not s.new_files:
        return "To download: up to {}.".format(kept)
    return "To download: up to about {}. That is {}, and {}.".format(G.size_words(s.new_bytes + s.kept_bytes), new, kept)


def check_dates(step, date_from, date_to):
    """Stops a run whose dates cannot be used, with the words ``plan`` has for them. Asked at the very start
    of a run, before a folder is chosen, remembered or made and before NOAA is asked for anything: until
    2026-12-26 a run with its dates the wrong way round had by then remembered the folder it was given and
    fetched NOAA's station lists into it (tracker entry 56)."""
    d0, d1 = as_date(date_from), as_date(date_to)
    if d0 is None or d1 is None:
        raise StationError("Give the first and last dates.")
    if d1 < d0:
        raise StationError("The last date, {}, is before the first, {}.".format(d1, d0))
    if step == STEP_MONTHLY:
        d0 = d0.replace(day=1)
    if d0 > datetime.date.today():
        raise StationError("The first date, {}, is after today.".format(d0))


def plan(cat, area, step, date_from, date_to, ids=None):
    """Which stations a run uses (Jeff's rules of 6 December 2026, module docstring)."""
    d0, d1 = as_date(date_from), as_date(date_to)
    if d0 is None or d1 is None:
        raise StationError("Give the first and last dates.")
    if d1 < d0:
        raise StationError("The last date, {}, is before the first, {}.".format(d1, d0))
    if step == STEP_MONTHLY:
        d0 = d0.replace(day=1)
        d1 = month_range(d1.year, d1.month)[1]
    today = datetime.date.today()
    if d1 > today:
        d1 = today
    if d0 > d1:
        raise StationError("The first date, {}, is after today.".format(d0))
    p = Plan(step, d0, d1)
    p.inventory_end = cat.inventory_end
    y0 = d0.year
    chosen = getattr(cat, "chosen", None)

    def inside(st):
        if chosen is not None:
            return st.id in chosen
        return area is None or area.contains(st.lat, st.lon)

    hourly_ok = [h for h in cat.hourly.values() if h.has_data(d0, d1, cat.inventory_end)]
    if step == STEP_HOURLY:
        p.hourly = sorted([h for h in hourly_ok if inside(h)], key=lambda s: s.id)
        return p

    p.daily = sorted([d for d in cat.daily.values() if inside(d) and d.has_data(d0, d1)], key=lambda s: s.id)
    # A daily station's days go on, where its daily record stops, in the hourly reports NOAA files under the
    # SAME ID, and in no other record (Jeff, 7 December 2026, "Option 2"; module docstring). One check is ours:
    # NOAA's two lists place 267 of the 7,907 IDs they share more than 5 km apart (7 December 2026), and such
    # an hourly record does not continue the daily record. It cannot be a station of its own either, since a
    # station is named by its ID, so it is left out, and the run says so.
    far = {}
    for d in p.daily:
        h = cat.hourly.get(d.id)
        if h is None:
            continue
        km = km_between(d.lat, d.lon, h.lat, h.lon)
        if km > SAME_ID_KM:
            far[d.id] = km
            continue
        # with data in the years from the daily record's last inventory year to the span's end
        last = d.years[1] or y0
        if h.has_data(max(d0, datetime.date(last, 1, 1)), d1, cat.inventory_end):
            p.same_id[d.id] = SameID(d, h, km)
    # every hourly record under another ID is a station of its own, wherever it stands
    daily_ids = {d.id for d in p.daily}
    for h in sorted(hourly_ok, key=lambda s: s.id):
        if not inside(h):
            continue
        if h.id in daily_ids:
            if h.id in far:
                p.left_out.append((h, "NOAA's two lists place this ID {:.1f} km apart, so its hourly reports are not "
                                      "taken to continue the GHCN-Daily record of the same ID, which is used "
                                      "(the hourly time step gives its reports)".format(far[h.id])))
            continue
        p.hourly.append(h)
    return p


def plan_neighbors(p):
    """{ID: (Station, km)}: for each record of the plan that has another record of the plan within NEAR_KM, the
    nearest such record and its distance. (A plan holds an ID once: the hourly record under a daily station's
    ID is that station, not a record of its own.)"""
    stations = {st.id: st for st in list(p.daily) + list(p.hourly)}
    near = nearest_others([(st.id, st.lat, st.lon) for st in stations.values()])
    return {key: (stations[other], km) for key, (other, km) in near.items()}


def code_definitions(step, listed):
    """What the codes of the window's Elements column mean, for its "What the codes mean" button (Jeff, 15 December
    2026): code, label, units, and whether a station of the list has it (``listed``: the codes they have). Every
    named GHCN-Daily element, and those of the patterned ones (soil temperatures, weather types) that are in the
    list. For an hourly table, whose records have no such codes in NOAA's inventory, the table's own columns."""
    if step == STEP_HOURLY:
        return [{"code": v.short, "label": v.label, "units": v.units, "listed": True} for v in HOUR_VARS.values()]
    listed = set(listed)
    rows = []
    for code in element_order(set(ELEMENTS) | listed):
        e = element(code)
        rows.append({"code": code, "label": e.label if e is not None else "not described by this tool",
                     "units": e.units if e is not None else "", "listed": code in listed})
    return rows


def plan_listing(p, cat):
    """The plan as plain data for the window (a JSON file): every station; for a daily station whose days can go
    on in the hourly reports of the same ID, those reports' years (``hourly``); the left-out records; and for
    each record the nearest other record within NEAR_KM (near_id, near_name, near_km), so that the user can
    uncheck one of two records of one place."""
    near = plan_neighbors(p)
    sizes = p.sizes_by_station(cat.folder)

    def listed(st):
        r = st.as_dict()
        other, km = near.get(st.id, (None, None))
        r["near_id"] = other.id if other is not None else None
        r["near_name"] = other.name if other is not None else None
        r["near_km"] = round(km, 2) if other is not None else None
        # what a run may download for this station (the window adds up the stations left checked)
        r["download_files"], r["download_bytes"] = sizes.get(st.id, (0, 0))
        return r
    rows = []
    for d in p.daily:
        r = listed(d)
        t = p.same_id.get(d.id)
        if t is not None:
            y0, y1 = t.hourly.years
            r["hourly"] = {"first_year": y0, "last_year": y1, "km": round(t.km, 2)}
        rows.append(r)
    for h in p.hourly:
        rows.append(listed(h))
    return {"step": p.step, "date_from": p.d0.isoformat(), "date_to": p.d1.isoformat(),
            "hourly_inventory_ends": "{}-{:02d}".format(*p.inventory_end) if p.inventory_end else None,
            "stations": rows,
            "codes": code_definitions(p.step, [c for r in rows for c in r["elements"]]),
            "near_km": NEAR_KM,
            "near_count": sum(1 for r in rows if r["near_id"]),
            "left_out": [dict(h.as_dict(), why=why) for h, why in p.left_out],
            "estimate_bytes": p.estimate_bytes(cat.folder),
            "download_words": download_words(p.download_sizes(cat.folder)),
            # the window asks before a run that may download more, or whose pauses alone last longer
            "ask_above_bytes": ASK_ABOVE_BYTES, "ask_above_seconds": ASK_ABOVE_SECONDS, "pause_seconds": PAUSE}


# ---------------------------------------------------------------------------
#  GHCN-Daily records
# ---------------------------------------------------------------------------
class DayRow(object):
    """One day of one station: values in the table's units, the codes that failed NOAA's checks, measurement
    and source flags, and for a day built from hours the hours used and how its precipitation was made."""

    __slots__ = ("series", "station", "day", "source", "values", "failed", "mflags", "sflags", "temp_hours",
                 "wind_hours", "prcp_how", "prcp_end", "quiet", "prcp_obs", "month_skip")

    def __init__(self, series, station, day, source):
        self.series, self.station, self.day, self.source = series, station, day, source
        self.values = {}
        self.failed = set()              # codes whose values failed NOAA's checks (kept or left out)
        self.mflags = {}
        self.sflags = set()
        self.temp_hours = None
        self.wind_hours = None
        self.prcp_how = None
        self.prcp_end = None
        self.quiet = set()               # codes known to have nothing to report (no gust in a whole day of wind)
        self.prcp_obs = None             # a GHCN-Daily day: the observation time NOAA gives with its precipitation
        self.month_skip = False          # its precipitation is left out of the month's total (seam_precip)


_CORE = ("TMAX", "TMIN", "TAVG", "PRCP", "SNOW", "SNWD")


def daily_file_fault(path):
    """Why a file is not a GHCN-Daily station file, or None. Such a file begins with a line that names its
    columns, STATION and DATE among them. An empty file and a web page were read as a station with no days: the
    station was dropped, or all its days were built from hourly reports, and nothing was said (independent
    review, 2026-12-25)."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace", newline="") as f:
            head = next(csv.reader(f), None)
    except (OSError, csv.Error) as e:
        return "it could not be read ({})".format(e)
    if not head:
        return "it is empty"
    if not {"STATION", "DATE"} <= set(h.strip().lstrip("\ufeff") for h in head):
        return ("its first line does not name the columns STATION and DATE, so it is not a GHCN-Daily "
                "station file")
    return None


def hourly_file_fault(path):
    """Why a file is not a parquet file, or None: a parquet file begins and ends with the letters PAR1."""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            first = f.read(4)
            f.seek(max(0, size - 4))
            last = f.read(4)
    except OSError as e:
        return "it could not be read ({})".format(e)
    if size == 0:
        return "it is empty"
    if size < 12 or first != b"PAR1" or last != b"PAR1":
        return "it does not begin and end as a parquet file does, so it is not a file of hourly reports"
    return None


def read_daily_csv(path, series, d0, d1, keep_flagged=False):
    """(rows in the span, the last day with a core element anywhere in the file, failed count, codes seen) from
    a GHCN-Daily station file. A value whose quality flag is not blank failed one of NOAA's checks (readme
    section III): it is left out, or kept and marked when ``keep_flagged``. A file that is not a GHCN-Daily
    station file raises csv.Error with the reason (daily_file_fault)."""
    why = daily_file_fault(path)
    if why:
        raise csv.Error(why)
    rows = []
    last_core = None
    last_any = None
    failed = collections.Counter()
    seen = set()
    lo, hi = d0.isoformat(), d1.isoformat()
    with open(path, "r", encoding="utf-8", errors="replace", newline="") as f:
        reader = csv.reader(f)
        head = next(reader, None)
        if not head:
            return rows, None, failed, seen
        head = [h.strip().lstrip("\ufeff") for h in head]
        ix = {h: i for i, h in enumerate(head)}
        i_date, i_station = ix.get("DATE"), ix.get("STATION")
        cols = [(h, i, ix.get(h + "_ATTRIBUTES")) for h, i in ix.items()
                if h not in ("STATION", "DATE", "LATITUDE", "LONGITUDE", "ELEVATION", "NAME")
                and not h.endswith("_ATTRIBUTES")]
        core_at = [i for code, i, _ia in cols if code in _CORE]
        other_at = [i for code, i, _ia in cols if code not in _CORE]
        sid = None
        for r in reader:
            if i_date is None or i_date >= len(r):
                continue
            ds = r[i_date].strip()[:10]
            if sid is None and i_station is not None and i_station < len(r):
                sid = r[i_station].strip()
            core_here = False
            any_here = False
            inside = lo <= ds <= hi
            if not inside:
                # a day outside the span (most of a long record) only says how far the file reaches
                n = len(r)
                if any(i < n and r[i].strip() for i in core_at):
                    last_core = last_any = ds
                elif any(i < n and r[i].strip() for i in other_at):
                    last_any = ds
                continue
            row = None
            for code, i, ia in cols:
                if i >= len(r):
                    continue
                text = r[i].strip()
                if not text:
                    continue
                any_here = True
                if code in _CORE:
                    core_here = True
                if not inside:
                    continue
                el = element(code)
                v = _num(text)
                if v is None:
                    continue
                attrs = r[ia].split(",") if ia is not None and ia < len(r) else []
                mflag = attrs[0].strip() if len(attrs) > 0 else ""
                qflag = attrs[1].strip() if len(attrs) > 1 else ""
                sflag = attrs[2].strip() if len(attrs) > 2 else ""
                if row is None:
                    try:
                        row = DayRow(series, sid or series, datetime.date(int(ds[0:4]), int(ds[5:7]),
                                                                          int(ds[8:10])), SOURCE_DAILY)
                    except ValueError:
                        break
                if qflag:
                    failed[code] += 1
                    row.failed.add(code)
                    if not keep_flagged:
                        continue
                scale = el.scale if el is not None else 1.0
                row.values[code] = round(v * scale, 4) if scale != 1.0 else v
                seen.add(code)
                if mflag:
                    row.mflags[code] = mflag
                if sflag:
                    row.sflags.add(sflag)
                if code == "PRCP" and len(attrs) > 3:
                    row.prcp_obs = attrs[3].strip() or None      # 2400: the day ends at its own midnight
            if any_here:
                last_any = ds
            if core_here:
                last_core = ds
            if row is not None and (row.values or row.failed):
                rows.append(row)
    last = last_core or last_any
    try:
        last_day = datetime.date(int(last[0:4]), int(last[5:7]), int(last[8:10])) if last else None
    except ValueError:
        last_day = None
    return rows, last_day, failed, seen


# ---------------------------------------------------------------------------
#  GHCNh records
# ---------------------------------------------------------------------------
class HourStore(object):
    """A record's reports, read from its year files. For every variable, the value of each UTC clock hour: the
    last report of the hour whose value passed NOAA's checks (``hour``; what days are built from); values that
    failed and are kept for the hourly table (``kept``, only when a run keeps them); every passing report's
    temperature and humidity (for a day's highest and lowest); the wind of each hour; the gusts with the
    direction of their own report; the synoptic precipitation totals by the hour they end; the precipitation of
    each clock hour."""

    def __init__(self, sid, counted=None):
        """``counted``: (first, after the last) minute of the days the run takes from this record. Only the values
        in them are counted as failed or left out: a file holds a whole year, of which a run may use four days
        (Jeff's report of 15 December 2026 counted the year). None counts all."""
        self.id = sid
        self.counted = counted
        self.hour = collections.defaultdict(dict)        # column -> {hour key: value}
        self.kept = collections.defaultdict(dict)        # hour key -> {short: value} of failed values kept
        self.reports = collections.defaultdict(list)     # column -> [(minute, value)] of passing reports
        self.wind = {}                                   # hour key -> (speed, direction or None, code)
        self.wind_code = {}                              # hour key -> "calm", "variable" or ""
        self.gusts = []                                  # [(minute, gust, direction or None)]
        self.totals = {n: {} for n in TOTAL_HOURS}       # hours -> {end hour key: value}
        self.prcp = {}                                   # hour key -> the hour's precipitation
        self.routine = set()                             # hour keys that hold a routine airport report (FM15)
        self.prcp_routine = False                        # its routine reports carry the hour's precipitation
        self.failed = collections.Counter()
        self.not_totals = 0                              # hourly precipitation values left out: NOT_HOURLY_TOTALS
        self.prcp_coded = 0                              # ... and those left out for their measurement code
        self.first_minute = None
        self.last_minute = None
        self.files = 0

    def add_file(self, path, keep_flagged=False):
        import numpy as np
        import pyarrow as pa
        import pyarrow.parquet as pq

        names = set(pq.read_schema(path).names)
        if "DATE" not in names:
            return
        want = ["DATE"]
        for col in HOUR_VARS:
            if col in names:
                want.append(col)
                for suffix in ("_Quality_Code", "_Source_Code", "_Measurement_Code"):
                    if col + suffix in names:
                        want.append(col + suffix)
        if "precipitation" in want and "precipitation_Report_Type" in names:
            want.append("precipitation_Report_Type")
        # which clock hours hold a routine airport report, whether or not it reports precipitation (seam_precip:
        # at an airport that reports the hour's precipitation, a routine report without one is a dry hour)
        kind_columns = [c for c in ("temperature_Report_Type", "wind_speed_Report_Type") if c in names]
        want += kind_columns
        t = pq.read_table(path, columns=want)
        minutes = [minute_key(s) for s in t.column("DATE").to_pylist()]
        idx = [i for _m, i in sorted((m, i) for i, m in enumerate(minutes) if m is not None)]
        if not idx:
            return
        self.files += 1
        lo, hi = minutes[idx[0]], minutes[idx[-1]]
        self.first_minute = lo if self.first_minute is None else min(self.first_minute, lo)
        self.last_minute = hi if self.last_minute is None else max(self.last_minute, hi)

        # Most cells of a file are empty (a U.S. airport's year: 87,000 reports, 76,000 of them 5-minute rain
        # records with nothing else), so each variable is read only at the reports that hold it.
        order = np.array(idx, dtype="int64")             # the reports in order of time
        want_set = set(want)

        def rows_with(*cols):
            """The reports, in order of time, that hold a value in any of the columns."""
            mask = None
            for name in cols:
                if name in want_set and t.column(name).null_count < t.num_rows:
                    here = np.asarray(t.column(name).is_valid().to_numpy(), dtype=bool)
                    mask = here if mask is None else (mask | here)
            return [] if mask is None else order[mask[order]].tolist()

        def column(name, rows):
            """A column's values at the reports ``rows``."""
            if name not in want_set or t.column(name).null_count == t.num_rows:
                return [None] * len(rows)
            return t.column(name).take(pa.array(rows, type=pa.int64())).to_pylist()

        verdicts = {}

        def failed(code, source):
            # a file holds a handful of different pairs of quality code and source
            key = (code, source)
            if key not in verdicts:
                verdicts[key] = qc_failed(code, source)
            return verdicts[key]

        for name in kind_columns + ["precipitation_Report_Type"]:
            rows = rows_with(name)
            for j, kind in enumerate(column(name, rows) if rows else []):
                if str(kind or "").strip() == ROUTINE_REPORT:
                    self.routine.add(minutes[rows[j]] // 60)
        totals = {"precipitation_6_hour": 6, "precipitation_12_hour": 12, "precipitation_24_hour": 24}
        file_gusts = []
        count_lo, count_hi = self.counted or (-math.inf, math.inf)
        for col, var in HOUR_VARS.items():
            if col not in want_set or col in ("wind_direction", "wind_speed"):
                continue
            rows = rows_with(col)
            if not rows:
                continue
            vals, qcs, srcs, mcs = (column(col, rows), column(col + "_Quality_Code", rows),
                                    column(col + "_Source_Code", rows), column(col + "_Measurement_Code", rows))
            hours = self.hour[col]
            keep_reports = col in ("temperature", "relative_humidity")
            total_n = totals.get(col)
            is_prcp = col.startswith("precipitation")
            kinds = column("precipitation_Report_Type", rows) if col == "precipitation" else None
            routine = None
            carried = set()                               # hours that so far hold only a report carried into them
            if kinds is not None:
                routine = routine_minute(minutes[i] % 60 for j, i in enumerate(rows)
                                         if vals[j] not in (None, "") and str(kinds[j] or "").strip() == ROUTINE_REPORT)
                if routine is not None:
                    self.prcp_routine = True
            for j, i in enumerate(rows):
                v = vals[j]
                if v is None or v == "":
                    continue
                if kinds is not None and str(kinds[j] or "").strip() in NOT_HOURLY_TOTALS:
                    if count_lo <= minutes[i] < count_hi:
                        self.not_totals += 1             # not an hour's total: not in the table, not in a day
                    continue
                if var.kind == "num":
                    v = _num(v)
                    if v is None:
                        continue
                else:
                    v = str(v).strip()
                    if not v:
                        continue
                m = minutes[i]
                h = m // 60
                if (routine is not None and m % 60 > routine
                        and str(kinds[j] or "").strip() in AIRPORT_REPORTS):
                    # filed after the hour's routine report: the start of the NEXT hour's running total. It
                    # stands for that hour only until a report of that hour itself comes, and never replaces
                    # a value that another file has already given the hour.
                    h += 1
                    if h in hours and h not in carried:
                        continue
                    carried.add(h)
                else:
                    carried.discard(h)
                if failed(qcs[j], srcs[j]):
                    if count_lo <= m < count_hi:
                        self.failed[col] += 1
                    if keep_flagged:
                        self.kept[h][var.short] = v
                    continue
                if is_prcp and prcp_not_a_total(mcs[j], srcs[j]):
                    # not the total of its hours: in no day and not in the hourly table, where it would stand
                    # unmarked beside the hours' totals (to 2026-12-25 it was left out of days only, and the
                    # number of hours that source 382 gives was read digit by digit: "02" was taken for a total)
                    if count_lo <= m < count_hi:
                        self.prcp_coded += 1
                    continue
                hours[h] = v
                if h in self.kept:
                    self.kept[h].pop(var.short, None)    # a later report of the hour passed
                if keep_reports:
                    self.reports[col].append((m, v))
                if col == "precipitation":
                    self.prcp[h] = v
                elif total_n:
                    self.totals[total_n][(m + 30) // 60] = v
                if col == "wind_gust":
                    file_gusts.append((m, v, i))
        # wind: speed, direction and code belong to one report
        report_dir = {}
        rows = rows_with("wind_speed", "wind_direction")
        if rows:
            sp, sq, ss, sm = (column("wind_speed", rows), column("wind_speed_Quality_Code", rows),
                              column("wind_speed_Source_Code", rows), column("wind_speed_Measurement_Code", rows))
            dr, dq, ds, dm = (column("wind_direction", rows), column("wind_direction_Quality_Code", rows),
                              column("wind_direction_Source_Code", rows),
                              column("wind_direction_Measurement_Code", rows))
            # A report with a speed above 0, no direction and no measurement code: from April 2026 the airport
            # reports come from a source that fills in no code, and a variable wind is known only from the
            # report's own text (the column REM: "KSEZ 121535Z VRB05KT ..."). Of 4,229 such reports in five
            # kept files of 2026, 4,227 say VRB there; the code V is on every variable wind through 26 March
            # 2026 and on none after it (independent review, 2026-12-25). The text is read only for those
            # reports.
            said_vrb = set()
            if "REM" in names:
                ask = []
                for j in range(len(rows)):
                    s, d = _num(sp[j]), _num(dr[j])
                    if (s is not None and s > 0.0 and (d is None or not 0.0 <= d <= 360.0)
                            and not str(dm[j] or "").strip() and not str(sm[j] or "").strip()):
                        ask.append(j)
                if ask:
                    rem = pq.read_table(path, columns=["REM"]).column("REM").take(
                        pa.array([rows[j] for j in ask], type=pa.int64())).to_pylist()
                    said_vrb = set(j for j, words in zip(ask, rem) if words and _VRB.search(str(words)))
            for j, i in enumerate(rows):
                s, d = _num(sp[j]), _num(dr[j])
                if s is None and d is None:
                    continue
                m = minutes[i]
                h = m // 60
                code = (str(dm[j] or "").strip() or str(sm[j] or "").strip())[:1]
                s_bad = s is not None and failed(sq[j], ss[j])
                d_bad = d is not None and failed(dq[j], ds[j])
                if count_lo <= m < count_hi:
                    if s_bad:
                        self.failed["wind_speed"] += 1
                    if d_bad:
                        self.failed["wind_direction"] += 1
                calm = code == "C" or (s == 0.0 and (d is None or d in (0.0, 999.0)))
                variable = code == "V" or j in said_vrb
                # a direction is 0 to 360 degrees; 999 is none, and NOAA's files hold a few numbers that are
                # neither (930 and 969 at Nairobi in 2026): those are no direction either
                usable = d is not None and not calm and not variable and 0.0 <= d <= 360.0
                direction = (0.0 if d == 360.0 else d) if usable else None
                if not d_bad:
                    report_dir[i] = direction
                kind = "calm" if calm else ("variable" if variable else "")
                if not s_bad and not d_bad:
                    # passing: the hour's wind (its last report), for the table and for days
                    if s is not None:
                        self.hour["wind_speed"][h] = s
                        self.wind[h] = (s, direction, kind)
                    if direction is not None:
                        self.hour["wind_direction"][h] = direction
                    elif s is not None:
                        self.hour["wind_direction"].pop(h, None)
                    self.wind_code[h] = kind
                    if h in self.kept:
                        self.kept[h].pop("WSPD", None)
                        self.kept[h].pop("WDIR", None)
                    continue
                # one of the two failed: the passing one still counts for the hourly table
                if s is not None and not s_bad:
                    self.hour["wind_speed"][h] = s
                    self.wind[h] = (s, None, kind)
                if direction is not None and not d_bad:
                    self.hour["wind_direction"][h] = direction
                self.wind_code[h] = kind
                if keep_flagged:
                    if s_bad:
                        self.kept[h]["WSPD"] = s
                    if d_bad and direction is not None:
                        self.kept[h]["WDIR"] = direction
        # a gust's direction is the direction of its own report (passing directions only)
        self.gusts.extend((m, g, report_dir.get(i)) for m, g, i in file_gusts)
        for col in ("temperature", "relative_humidity"):
            self.reports[col].sort()
        self.gusts.sort(key=lambda t: t[0])

    @property
    def last_day_utc(self):
        return None if self.last_minute is None else date_of_day(self.last_minute // 1440)


def _span_values(reports, m0, m1):
    """The values of the reports from minute m0 (included) to m1 (not)."""
    i = bisect.bisect_left(reports, (m0, -float("inf")))
    j = bisect.bisect_left(reports, (m1, -float("inf")))
    return [v for _m, v in reports[i:j]]


def _blocks_complete(hours, start):
    """True when the hours (keys) hold one in each of the eight 3-hour blocks of the day that begins at hour key
    ``start``."""
    return len({(h - start) // 3 for h in hours if start <= h < start + 24}) == 8


def _mean_of_hours(values, start):
    """(mean, count, complete) of a variable's clock-hour values in the day beginning at hour ``start``."""
    got = [(h, values[h]) for h in range(start, start + 24) if h in values]
    if not got:
        return None, 0, False
    complete = _blocks_complete([h for h, _v in got], start)
    return sum(v for _h, v in got) / len(got), len(got), complete


def precip_window(store, end):
    """(total, how) of precipitation for the 24 hours ending at hour key ``end``, or (None, None): a reported
    24-hour total; else 12- and 6-hour totals that make up the 24 hours; else hourly totals in all 24 hours."""
    t24 = store.totals[24]
    if end in t24:
        return t24[end], "24-hour total"
    t12, t6 = store.totals[12], store.totals[6]

    def tile(at, left):
        # fewest pieces first: a 12-hour total before two 6-hour ones
        if left == 0:
            return []
        for n, table in ((12, t12), (6, t6)):
            if n <= left and at in table:
                rest = tile(at - n, left - n)
                if rest is not None:
                    return [(n, table[at])] + rest
        return None
    pieces = tile(end, 24)
    if pieces:
        sizes = sorted(n for n, _v in pieces)
        how = {(12, 12): "two 12-hour totals", (6, 6, 6, 6): "four 6-hour totals"}.get(
            tuple(sizes), "12- and 6-hour totals")
        return sum(v for _n, v in pieces), how
    hours = [store.prcp.get(h) for h in range(end - 24, end)]
    if all(v is not None for v in hours):
        return sum(hours), "24 hourly totals"
    return None, None


def window_end(day, offset, end_hour):
    """The hour key at which the precipitation day ``day`` ends: the hour ``end_hour`` (UTC) whose last minute
    falls on that day of the day clock."""
    start = day_ordinal(day) * 24 - offset          # the day's first hour, as a UTC hour key
    for end in range(start + 1, start + 25):
        if end % 24 == end_hour:
            return end
    return start + 24


def choose_end_hour(store, days, offset):
    """The UTC hour at which the record's precipitation days end: the one that gives the most whole days over
    ``days``; ties go to the day clock's own midnight, then to the earliest hour. None when no hour gives one.

    The hours are compared over the SAME days: those that the record's reports cover whole together with the
    day before, so that every hour's 24 hours for the day lie inside the record. Counted over all the days,
    the day in which a record's reports END gave every hour after midnight one whole day more than midnight
    itself (its 24 hours end early in that day, midnight's at the day's end, which the reports do not reach),
    so a run whose dates passed the end of the record dated all its precipitation by an hour after midnight:
    one day late (independent review, 2026-12-25; Clatskanie, Oregon: 08:00 UTC, its midnight, for dates
    inside the record, 09:00 UTC for dates that passed its end, and 8 of 20 days differed). Where no day is
    covered so, all the days are counted, as before."""
    midnight = (-offset) % 24
    lo, hi = store.first_minute, store.last_minute

    def inside(d):
        start = day_ordinal(d) * 24 - offset
        return lo is not None and hi is not None and (start - 24) * 60 >= lo and (start + 24) * 60 <= hi

    for over in ([d for d in days if inside(d)], days):
        best = None
        for e in sorted(range(24), key=lambda e: (e != midnight, e)):
            n = sum(1 for d in over if precip_window(store, window_end(d, offset, e))[0] is not None)
            if n and (best is None or n > best[0]):
                best = (n, e)
        if best is not None:
            return best[1]
    return None


def daily_day_end(day, offset, obs=None):
    """The UTC hour key at which a GHCN-Daily day ends: the observation time NOAA gives with the day's
    precipitation (HHMM on the station's local standard time; 2400 is the midnight that ends the day), and
    local midnight where it gives none. ``offset``: the hours local standard time is ahead of UTC."""
    hours = 24
    text = str(obs or "").strip()
    if len(text) == 4 and text.isdigit():
        got = (int(text[:2]) * 60 + int(text[2:]) + 30) // 60
        if 0 < got <= 24:
            hours = got
    return day_ordinal(day) * 24 - offset + hours


SEAM_MOST_SHARED = 12                # a 24-hour total with more hours than these in the day before is left out of
#                                      a month's total (Jeff, 25 December 2026: "count it at exactly 12 hours")
SEAM_HOURS = "hours"                 # the first built day's precipitation: the hours after NOAA's last day ended
SEAM_TOTAL = "total"                 # ... or its 24-hour total, part of which NOAA's last day also holds


def seam_precip(store, row, end, daily_end):
    """Settles the precipitation of the FIRST day built from hourly reports after a GHCN-Daily record, whose 24
    hours (ending at hour key ``end``) begin before NOAA's last daily day ended (hour key ``daily_end``): a
    Flagstaff day ends at 12 UTC, five in the morning, so the first built day reaches 19 hours back into the
    last day of the daily record, and that rain was written under both days (independent review, 2026-12-25:
    17 July 36.3 mm from GHCN-Daily and 18 July 36.3 mm built). Returns None when the two do not overlap, or
    (how, hours added up, hours shared, counted in the month).

    Jeff's decisions of 25 December 2026. The day holds ONLY the rain after NOAA's day ended, added up from
    the hourly totals of those hours: every one of them needs a routine airport report, and at a record whose
    routine reports carry the hour's precipitation a routine report without one is a dry hour (0). Where that
    cannot be done, the day keeps its 24-hour total and says how many of its hours NOAA's value also holds;
    a MONTH's total counts it when half or less of the 24 hours are shared (12 or fewer: counting it is the
    smaller error) and leaves it out when more are. Hours stand in for rain there, since the rain cannot be
    divided without hourly amounts. Never an empty day when there are data."""
    shared = min(24, daily_end - (end - 24))
    if shared <= 0:
        return None
    hours = list(range(daily_end, end))
    if hours and store.prcp_routine and all(h in store.routine for h in hours):
        row.values["PRCP"] = round(sum(store.prcp.get(h) or 0.0 for h in hours), 2)
        row.prcp_how = "{} hourly total{} after the daily record".format(len(hours), "" if len(hours) == 1 else "s")
        row.prcp_end = "{:02d}:00 UTC".format(end % 24)
        return SEAM_HOURS, len(hours), shared, True
    if "PRCP" not in row.values:
        return None                      # no 24-hour total either: a built day without precipitation, as any
    counted = shared <= SEAM_MOST_SHARED
    row.prcp_how = "{}, {} h also in the day before".format(row.prcp_how or "24-hour total", shared)
    row.month_skip = not counted
    return SEAM_TOTAL, 24 - shared, shared, counted


_SEAM_SHARED = re.compile(r"(\d+) h also in the day before")


def seam_left_out(prcp_how):
    """True when a daily row's Prcp_How says that more than half of the day's 24 hours are also in the day
    before (the words seam_precip writes): its precipitation is left out of a month's total. The Summarize
    Weather Station Data tool reads the table of days and makes its own months, so it reads the rule from the
    row (tracker entry 52: until 27 December 2026 it counted such a day, and its months then differed from this
    tool's own)."""
    m = _SEAM_SHARED.search(str(prcp_how or ""))
    return bool(m) and int(m.group(1)) > SEAM_MOST_SHARED


def _vector_mean(pairs):
    """The direction (degrees from north, the direction blown from) of the mean of (speed, direction) vectors;
    None when there are none or they cancel."""
    east = north = 0.0
    n = 0
    for s, d in pairs:
        if d is None or s is None:
            continue
        r = math.radians(d)
        east += s * math.sin(r)
        north += s * math.cos(r)
        n += 1
    if n == 0 or math.hypot(east, north) < 1e-9:
        return None
    return round(math.degrees(math.atan2(east, north)) % 360.0, 1)


def day_from_hours(store, series, day, offset, end_hour, counts):
    """A DayRow built from a record's hourly reports (Jeff's rules, module docstring). ``counts`` gathers the
    incomplete days: 'temperature' and 'wind' -> days that lacked a report in a 3-hour block."""
    start = day_ordinal(day) * 24 - offset
    m0, m1 = start * 60, (start + 24) * 60
    row = DayRow(series, store.id, day, SOURCE_HOURS)
    temps = store.hour.get("temperature", {})
    mean, n, complete = _mean_of_hours(temps, start)
    row.temp_hours = n
    if n:
        if complete:
            reports = _span_values(store.reports["temperature"], m0, m1)
            row.values["TMAX"] = round(max(reports), 1) if reports else None
            row.values["TMIN"] = round(min(reports), 1) if reports else None
            row.values["TAVG"] = round(mean, 2)
        else:
            counts["temperature"] += 1
    for col, code in (("dew_point_temperature", "ADPT"), ("wet_bulb_temperature", "AWBT"),
                      ("sea_level_pressure", "ASLP"), ("station_level_pressure", "ASTP")):
        mean, n, complete = _mean_of_hours(store.hour.get(col, {}), start)
        if n and complete:
            row.values[code] = round(mean, 2)
        elif n:
            counts[code] += 1
    mean, n, complete = _mean_of_hours(store.hour.get("relative_humidity", {}), start)
    if n and complete:
        reports = _span_values(store.reports["relative_humidity"], m0, m1)
        row.values["RHAV"] = round(mean, 1)
        if reports:
            row.values["RHMX"] = max(reports)
            row.values["RHMN"] = min(reports)
    elif n:
        counts["RHAV"] += 1
    # wind
    hours = [h for h in range(start, start + 24) if h in store.wind and store.wind[h][0] is not None]
    row.wind_hours = len(hours)
    if hours:
        if _blocks_complete(hours, start):
            speeds = [store.wind[h][0] for h in hours]
            row.values["AWND"] = round(sum(speeds) / len(speeds), 2)
            awdr = _vector_mean([(store.wind[h][0], store.wind[h][1]) for h in hours])
            if awdr is not None:
                row.values["AWDR"] = awdr
            i = bisect.bisect_left(store.gusts, (m0,))
            j = bisect.bisect_left(store.gusts, (m1,))
            day_gusts = store.gusts[i:j]
            if day_gusts:
                top = max(day_gusts, key=lambda t: t[1])
                row.values["WSFG"] = top[1]
                if top[2] is not None:
                    row.values["WDFG"] = top[2]
            else:
                row.quiet.add("WSFG")    # gusts are reported only when there are any: a whole day without one
        else:
            counts["wind"] += 1
    depths = [(h, v) for h, v in store.hour.get("snow_depth", {}).items() if start <= h < start + 24]
    if depths:
        row.values["SNWD"] = max(depths)[1]
    if end_hour is not None:
        end = window_end(day, offset, end_hour)
        total, how = precip_window(store, end)
        if total is not None:
            row.values["PRCP"] = round(total, 2)
            row.prcp_how = how
            row.prcp_end = "{:02d}:00 UTC".format(end_hour)
    row.values = {k: v for k, v in row.values.items() if v is not None}
    return row                           # built from passing values only: nothing in it failed


def hour_rows(store, series, d0, d1, offset):
    """The hourly table's rows of a record: (hour key, values {short: value}, failed shorts, wind code) for
    every UTC clock hour from the start of d0 to the end of d1 on the run's day clock (``offset`` hours ahead of
    UTC) that holds a value."""
    h0, h1 = day_ordinal(d0) * 24 - offset, (day_ordinal(d1) + 1) * 24 - offset
    keys = set()
    for col, hours in store.hour.items():
        keys.update(h for h in hours if h0 <= h < h1)
    keys.update(h for h in store.kept if h0 <= h < h1 and store.kept[h])
    out = []
    for h in sorted(keys):
        values = {}
        for col, var in HOUR_VARS.items():
            v = store.hour.get(col, {}).get(h)
            if v is not None:
                values[var.short] = v
        failed = []
        for short, v in sorted(store.kept.get(h, {}).items()):
            if short not in values:
                values[short] = v
                failed.append(short)
        out.append((h, values, failed, store.wind_code.get(h, "")))
    return out


# ---------------------------------------------------------------------------
#  months from days (GSOM)
# ---------------------------------------------------------------------------
_ACCUMULATIONS = {"PRCP": ("MDPR", "DAPR"), "SNOW": ("MDSF", "DASF"), "EVAP": ("MDEV", "DAEV"),
                  "WDMV": ("MDWM", "DAWM")}
# the highest and the lowest temperature of several days together, and the number of those days
_MULTIDAY_TEMPERATURES = {"TMAX": ("MDTX", "DATX"), "TMIN": ("MDTN", "DATN")}


def _month_elements(codes):
    """The daily element codes the months are made of: ``codes``, and TMAX or TMIN also where the only readings
    are of several days together."""
    return set(codes) | set(c for c, (md, _da) in _MULTIDAY_TEMPERATURES.items() if md in codes)


class MonthRow(object):
    __slots__ = ("series", "station", "year", "month", "source", "values", "missing", "accumulated", "days")

    def __init__(self, series, station, year, month, source):
        self.series, self.station, self.year, self.month, self.source = series, station, year, month, source
        self.values = {}
        self.missing = {}
        self.accumulated = {}
        self.days = 0


def _longest_run(flags):
    best = run = 0
    for f in flags:
        run = run + 1 if f else 0
        best = max(best, run)
    return best


def month_from_days(series, rows, year, month, codes):
    """A MonthRow of a series from its DayRows of the month (``rows``: {date: DayRow}), for the element codes the
    series has, by GSOM's rules (module docstring). Values that failed NOAA's checks count as missing."""
    first, last = month_range(year, month)
    days = [first + datetime.timedelta(days=i) for i in range((last - first).days + 1)]
    here = [rows[d] for d in days if d in rows]
    stations = collections.Counter(r.station for r in here)
    sources = set(r.source for r in here)
    out = MonthRow(series, stations.most_common(1)[0][0] if stations else series, year, month,
                   sources.pop() if len(sources) == 1 else (SOURCE_MIXED if sources else ""))
    out.days = len(here)

    def value(d, code):
        r = rows.get(d)
        if r is None or code in r.failed:
            return None
        if code == "PRCP" and r.month_skip and "PRCP" in r.values:
            return 0.0                   # most of its 24 hours are in the day before, which holds that rain
        return r.values.get(code)

    def temp_rule(code):
        vals = [value(d, code) for d in days]
        inside = set()
        md, da = _MULTIDAY_TEMPERATURES.get(code, (None, None))
        if md:
            # GSOM: a temperature read for several days together is the value of one day, the day it is filed
            # under; the other days stay missing. One that reaches back past the month's first day is left out.
            # The days of such a reading do not count toward the 3 days in a row (not in GSOM's document: seen in
            # NOAA's monthly files on 16 December 2026, where a reading of 5 days leaves the month its value).
            # Compared with those files that day, 32 stations: 85,535 values equal, none different, 15 that NOAA
            # gives and this rule does not, all in 6 months of TMAX with 4 or more other days in a row missing:
            # there NOAA departs from its own written rule (its TMIN does not), and the written rule is kept.
            for i, d in enumerate(days):
                v, n = value(d, md), value(d, da)
                if vals[i] is None and v is not None and n and i - int(n) + 1 >= 0:
                    vals[i] = v
                    inside.update(range(i - int(n) + 1, i))
        missing = [v is None and not (d in rows and code in rows[d].quiet) for d, v in zip(days, vals)]
        n = sum(missing)
        ok = n <= 5 and _longest_run([m and i not in inside for i, m in enumerate(missing)]) <= 3
        return [v for v in vals if v is not None], n, ok

    means = {}                           # not rounded: TAVG is made of these
    for code in _month_elements(codes):
        el = element(code)
        if el is None:
            continue
        fam = el.family
        if fam in ("tmax", "tmin", "mean", "sunshine"):
            vals, n, ok = temp_rule(code)
            out.missing[code] = n
            if ok and vals:
                if fam == "sunshine":
                    out.values[code] = round(sum(vals), 1)
                else:
                    means[code] = sum(vals) / len(vals)
                    out.values[code] = _half_up(means[code])
                if fam == "tmax":
                    out.values["EMXT"] = max(vals)
                elif fam == "tmin":
                    out.values["EMNT"] = min(vals)
        elif fam == "max":
            vals, n, ok = temp_rule(code)
            out.missing[code] = n
            if ok and vals:
                top = max(vals)
                out.values[code] = top
                if el.partner:
                    for d in days:
                        if value(d, code) == top:
                            dv = value(d, el.partner)
                            if dv is not None:
                                out.values[el.partner] = dv
                            break
        elif fam == "mdir":
            vals, n, ok = temp_rule(code)
            out.missing[code] = n
            if ok and vals:
                v = _vector_mean([(1.0, x) for x in vals])
                if v is not None:
                    out.values[code] = v
        elif fam == "count":
            n = sum(1 for d in days if value(d, code))
            if any(d in rows for d in days):
                out.values[code] = n
        elif fam == "depth":
            vals = [value(d, code) for d in days]
            n = sum(1 for v in vals if v is None)
            out.missing[code] = n
            got = [v for v in vals if v is not None]
            if n <= 5 and got:
                out.values["EMSD"] = max(got)
        elif fam == "total":
            total, n, acc, ok, top = _gsom_total(code, days, value)
            out.missing[code] = n
            if acc:
                out.accumulated[code] = acc
            if ok:
                out.values[code] = round(total, 2)
            if top is not None and ok:
                ext = MONTH_EXTREMES.get(code)
                if ext:
                    out.values[ext[0]] = top
    if "TMAX" in means and "TMIN" in means:
        out.values["TAVG"] = _half_up((means["TMAX"] + means["TMIN"]) / 2.0)
    return out


def _half_up(v):
    """A month's mean to hundredths as NOAA's monthly files have it: an exact half goes away from zero (Python's
    round takes it to the even digit, or wherever the binary fraction falls)."""
    return math.copysign(math.floor(abs(v) * 100.0 + 0.5 + 1e-7) / 100.0, v) + 0.0


def _gsom_total(code, days, value):
    """(total, days missing, days covered by accumulations, valid, highest single day) of a precipitation-like
    element over a month, by GSOM's rule: a multiday total covers the days before it that have no daily value;
    one that reaches back past the month's first day is left out; the month is missing when more than 5 days are
    missing or an accumulation runs over more than 5 days."""
    md, da = _ACCUMULATIONS.get(code, (None, None))
    daily = {d: value(d, code) for d in days}
    covered = set()
    total = 0.0
    long_run = False
    acc_days = 0
    if md:
        for i, d in enumerate(days):
            v = value(d, md)
            n = value(d, da)
            if v is None:
                continue
            n = int(n) if n else 1
            if i - n + 1 < 0:
                continue                         # crosses the month's start: left out
            span = days[i - n + 1:i + 1]
            if n > 5:
                long_run = True
            total += v
            covered.update(span)
            acc_days += len(span)
    missing = 0
    singles = []
    for d in days:
        v = daily[d]
        if v is not None and d not in covered:
            total += v
            singles.append(v)
        elif d not in covered:
            missing += 1
    ok = missing <= 5 and not long_run
    return total, missing, acc_days, ok, (max(singles) if singles else None)


def month_codes(codes):
    """The monthly table's columns made of the daily element codes: (code, alias) pairs in order."""
    codes = _month_elements(codes)
    out = []
    for code in element_order(codes):
        el = element(code)
        if el is None or el.family == "none":
            continue                             # TAVG is made of TMAX and TMIN below, as GSOM makes it
        fam = el.family
        if fam == "dir":
            continue                             # written beside its speed
        if fam == "depth":
            out.append(("EMSD", "Highest daily snow depth of the month (mm)"))
            out.append(("SNWD_Mis", "Days of the month with no snow depth"))
            continue
        if fam == "count":
            out.append((code, "Days with: " + el.label.replace(" (1 = reported)", "")))
            continue
        how = {"tmax": "Mean of the days' highest temperatures", "tmin": "Mean of the days' lowest temperatures",
               "total": "Total", "sunshine": "Total", "max": "Highest of the month:",
               "mdir": "Mean of the days' directions:", "mean": "Mean of the days:"}[fam]
        alias = "{} ({})".format(how, el.units) if fam in ("tmax", "tmin") else "{} {}".format(
            how, el.alias[0].lower() + el.alias[1:])
        out.append((code, alias))
        if fam == "max" and el.partner:
            out.append((el.partner, "Direction of that wind (degrees from north)"))
        ext = MONTH_EXTREMES.get(code)
        if ext:
            out.append((ext[0], "{} ({})".format(ext[1], el.units)))
        out.append((code + "_Mis", "Days of the month missing or flagged for " + code))
        if fam == "total" and code in _ACCUMULATIONS:
            out.append((code + "_Acc", "Days of the month inside a multiday total of " + code))
    if "TMAX" in codes and "TMIN" in codes:
        i = next((k for k, (c, _a) in enumerate(out) if c == "TMIN_Mis"), len(out) - 1)
        out.insert(i + 1, ("TAVG", "Mean temperature of the month: (mean of TMAX + mean of TMIN) / 2 (degrees C)"))
    return out


# ---------------------------------------------------------------------------
#  reading a run's stations
# ---------------------------------------------------------------------------
class Used(object):
    """A record as the station feature class writes it."""

    def __init__(self, station, offset):
        self.station = station
        self.offset = offset
        self.first = None
        self.last = None
        self.rows = 0
        self.prcp_steps = 0
        self.codes = set()
        self.data_ends = None            # the newest day NOAA's files hold for it
        # a GHCN-Daily station whose days go on in the hourly reports NOAA files under the same ID:
        self.hours_end = None            # the newest day of those reports
        self.hours_from = None           # the first of its days that was built from them
        # days of its GHCN-Daily file, after the file's last core element, that a built day took the place of,
        # and the elements those days held in the file (they are not in the output)
        self.replaced_days = 0
        self.replaced_codes = collections.Counter()
        self.hourly_km = None            # the distance between the places NOAA's two lists give for the ID
        self.prcp_end = None
        self.near_id = None              # the nearest other record of the run within NEAR_KM
        self.near_km = None

    def add(self, day, codes, prcp):
        self.first = day if self.first is None or day < self.first else self.first
        self.last = day if self.last is None or day > self.last else self.last
        self.rows += 1
        self.codes.update(codes)
        if prcp:
            self.prcp_steps += 1


ROWS_IN_MEMORY = 50000               # a run's rows past this many wait in a temporary file, not in memory


class Rows(object):
    """A run's rows, in the order they were made. The table's columns are known only when every station has
    been read, so the rows wait until then; past ROWS_IN_MEMORY they wait in a temporary file (blocks of rows)
    and not in memory, which some years of hours at a few hundred records would fill. Jeff, 7 December 2026."""

    def __init__(self, limit=None):
        self.limit = max(1, int(ROWS_IN_MEMORY if limit is None else limit))
        self._mem = []
        self._file = None
        self._blocks = 0
        self.count = 0

    def append(self, row):
        self._mem.append(row)
        self.count += 1
        if len(self._mem) >= self.limit:
            import pickle
            import tempfile

            if self._file is None:
                self._file = tempfile.TemporaryFile(prefix="weather_station_rows_")
            pickle.dump(self._mem, self._file, protocol=pickle.HIGHEST_PROTOCOL)
            self._blocks += 1
            self._mem = []

    def __len__(self):
        return self.count

    def __iter__(self):
        if self._file is not None:
            import pickle

            self._file.seek(0)
            for _block in range(self._blocks):
                for row in pickle.load(self._file):
                    yield row
            self._file.seek(0, 2)
        for row in self._mem:
            yield row

    def __getitem__(self, i):
        return (self._mem if self._file is None else list(self))[i]

    @property
    def on_disk(self):
        """The rows that wait in the temporary file."""
        return self.count - len(self._mem)

    def close(self):
        """Deletes the temporary file. The rows that waited in it are gone."""
        f, self._file, self._blocks = self._file, None, 0
        if f is not None:
            self.count = len(self._mem)
            try:
                f.close()
            except Exception:                                    # noqa: BLE001
                pass


class Result(object):
    def __init__(self, p, clock, keep_flagged):
        self.plan = p
        self.step, self.d0, self.d1 = p.step, p.d0, p.d1
        self.clock = clock
        self.keep_flagged = keep_flagged
        self.rows = Rows()               # DayRow, MonthRow or (station ID, hour key, values, failed, wind code)
        self.used = collections.OrderedDict()   # station ID -> Used
        self.failed = collections.Counter()     # element -> values that failed NOAA's checks
        self.incomplete = collections.defaultdict(lambda: [set(), 0])   # what -> [station IDs, days]
        self.prcp_built = [0, 0]                # days built from hours: [with precipitation, all]
        self.seams = []                         # (station ID, day, how, hours added up, hours shared, counted)
        self.not_totals = 0                     # hourly precipitation values left out (NOT_HOURLY_TOTALS)
        self.prcp_coded = 0                     # ... and those left out for their measurement code
        self.notes = []
        self.warnings = []
        self.downloads = Downloads()
        self.version = None
        self.codes = set()               # the element codes (daily, monthly) or shorts (hourly) written
        self.no_file = []                # station IDs NOAA had no file for
        self.indexed = []                # the table's columns that got an attribute index (write_table)
        self.stations_indexed = []       # the points' columns that got one (write_stations)

    def use(self, station, offset):
        u = self.used.get(station.id)
        if u is None:
            u = self.used[station.id] = Used(station, offset)
        return u


def _store_for(service, folder, st, years, result, keep_flagged, cancelled, d0, d1, offset):
    """A HourStore of an hourly record's year files (fetched or kept), for the days d0 to d1 on a clock ``offset``
    hours ahead of UTC. NOAA is asked about every kept file that is not new, whatever its year: it replaces the
    files of years long past too (Topeka's of 2015 in July 2026). Until 15 December 2026 the files from before
    last year were never asked about."""
    store = HourStore(st.id, ((day_ordinal(d0) * 24 - offset) * 60, ((day_ordinal(d1) + 1) * 24 - offset) * 60))
    for y in years:
        if cancelled is not None and cancelled():
            raise Cancelled()
        path = ensure_file(service, hourly_url(st.id, y), hourly_path(folder, st.id, y), result.downloads,
                           cancelled=cancelled, fault=hourly_file_fault)
        if path is None:
            continue
        try:
            store.add_file(path, keep_flagged)
        except Exception as e:                                   # noqa: BLE001
            raise StationError("The hourly file {} could not be read ({}). Delete it with Windows File Explorer "
                               "and run the tool again to download it afresh.".format(path, e))
    for col, n in store.failed.items():
        var = HOUR_VARS.get(col)
        result.failed[var.short if var else col] += n
    result.not_totals += store.not_totals
    result.prcp_coded += store.prcp_coded
    return store


def _days(d0, d1):
    return [d0 + datetime.timedelta(days=i) for i in range((d1 - d0).days + 1)]


def _hours_days(service, folder, st, d0, d1, result, clock, cancelled, same_id=None, daily_end=None):
    """DayRows built from an hourly record's reports, d0 to d1. ``same_id``: the SameID when these are the
    hourly reports of a GHCN-Daily station of the run: then the station is one record of the run and one point,
    the daily station's, and the hours' newest day is kept beside the days'. ``daily_end``: the UTC hour key
    at which the last day of that station's GHCN-Daily record ended, when d0 is the day after it and that day
    has precipitation in the run's rows (then the first built day is settled by seam_precip)."""
    at = st if same_id is None else same_id.daily
    offset = offset_for(at.lon) if clock == CLOCK_LOCAL else 0
    first = d0 - datetime.timedelta(days=2)
    last = d1 + datetime.timedelta(days=1)
    years = list(range(first.year, last.year + 1))
    store = _store_for(service, folder, st, years, result, False, cancelled, d0, d1, offset)
    u = result.use(at, offset)
    if same_id is None:
        u.data_ends = store.last_day_utc
    else:
        u.hours_end = store.last_day_utc
        u.hourly_km = same_id.km
    if store.files == 0:
        if same_id is None:
            result.no_file.append(st.id)
        return []
    days = _days(d0, min(d1, (store.last_day_utc or d1)))
    end_hour = choose_end_hour(store, days, offset)
    u.prcp_end = None if end_hour is None else "{:02d}:00 UTC".format(end_hour)
    counts = collections.Counter()
    rows = []
    for d in days:
        r = day_from_hours(store, st.id, d, offset, end_hour, counts)
        if daily_end is not None and d == d0 and end_hour is not None:
            seam = seam_precip(store, r, window_end(d, offset, end_hour), daily_end)
            if seam is not None:
                result.seams.append((at.id, d) + seam)
        if r.values or r.temp_hours or r.wind_hours:
            rows.append(r)
            result.prcp_built[1] += 1
            if "PRCP" in r.values:
                result.prcp_built[0] += 1
    for what, n in counts.items():
        if n:
            entry = result.incomplete[what]
            entry[0].add(st.id)
            entry[1] += n
    return rows


def mark_neighbors(result):
    """Gives every record that has rows the nearest OTHER record that has rows, when one is within NEAR_KM
    (``near_id``, ``near_km``). Jeff, 7 December 2026: nothing is removed; the run warns, and the station
    feature class names each record's neighbor, so that a place NOAA lists under two IDs can be seen and one
    of the two left out of a later run."""
    used = [u for u in result.used.values() if u.rows]
    near = nearest_others([(u.station.id, u.station.lat, u.station.lon) for u in used])
    for u in used:
        u.near_id, u.near_km = near.get(u.station.id, (None, None))


def collect(p, folder, clock=CLOCK_LOCAL, keep_flagged=False, service=None, say=None, progress=None,
            cancelled=None, version=None, downloads=None):
    """Downloads (or reuses) every file the plan needs and builds the rows. Returns a Result. ``downloads``:
    the run's Downloads, which then knows what was fetched even when the collecting is cancelled or fails.
    The caller closes the Result's rows (``result.rows.close()``) when it has written them."""
    result = Result(p, clock, keep_flagged)
    try:
        _collect(result, folder, service, say, progress, cancelled, version, downloads)
    except BaseException:
        result.rows.close()
        raise
    mark_neighbors(result)
    return result


def _collect(result, folder, service, say, progress, cancelled, version, downloads):
    p, clock, keep_flagged = result.plan, result.clock, result.keep_flagged
    service = service or Service()
    if downloads is not None:
        result.downloads = downloads
    result.version = version
    say = say or (lambda text, warn=False: None)
    total = p.stations or 1
    done = 0

    def step_progress(label):
        if progress is not None:
            progress(label, int(100.0 * done / total))

    if p.step == STEP_HOURLY:
        for st in p.hourly:
            if cancelled is not None and cancelled():
                raise Cancelled()
            step_progress("Hourly records of {} ({})".format(st.id, st.name))
            offset = offset_for(st.lon) if clock == CLOCK_LOCAL else 0
            first = p.d0 - datetime.timedelta(days=1)
            last = p.d1 + datetime.timedelta(days=1)
            store = _store_for(service, folder, st, range(first.year, last.year + 1), result, keep_flagged,
                               cancelled, p.d0, p.d1, offset)
            u = result.use(st, offset)
            u.data_ends = store.last_day_utc
            if store.files == 0:
                result.no_file.append(st.id)
            for h, values, failed, wind in hour_rows(store, st.id, p.d0, p.d1, offset):
                result.rows.append((st.id, h, values, failed, wind))
                u.add(time_of_hour(h + offset).date(), values.keys(), "PRCP" in values)
                result.codes.update(values)
            done += 1
        return

    def finish(u, rows):
        """A station's rows join the run's as soon as the station is read ({date: DayRow}): its days, or the
        months made from them. Nothing of it is held after that."""
        if p.step == STEP_DAILY:
            for day in sorted(rows):
                r = rows[day]
                result.rows.append(r)
                result.codes.update(r.values)
                u.add(day, r.values.keys(), "PRCP" in r.values)
            return
        codes = set()
        for r in rows.values():
            codes.update(r.values)
        y, m = p.d0.year, p.d0.month
        while (y, m) <= (p.d1.year, p.d1.month):
            mr = month_from_days(u.station.id, rows, y, m, codes)
            if mr.days:
                result.rows.append(mr)
                result.codes.update(codes)
                u.add(datetime.date(y, m, 1), mr.values.keys(), "PRCP" in mr.values)
            m += 1
            if m > 12:
                y, m = y + 1, 1

    for d in p.daily:
        if cancelled is not None and cancelled():
            raise Cancelled()
        step_progress("Daily records of {} ({})".format(d.id, d.name))
        offset = offset_for(d.lon) if clock == CLOCK_LOCAL else 0
        path = ensure_file(service, daily_url(d.id), daily_path(folder, d.id), result.downloads, check=True,
                           cancelled=cancelled, fault=daily_file_fault)
        rows, last_day = [], None
        u = result.use(d, offset)
        if path is None:
            result.no_file.append(d.id)
        else:
            try:
                rows, last_day, failed, _seen = read_daily_csv(path, d.id, p.d0, p.d1, keep_flagged)
            except (OSError, csv.Error, UnicodeError) as e:
                raise StationError("The daily file {} could not be read ({}). Delete it with Windows File Explorer "
                                   "and run the tool again to download it afresh.".format(path, e))
            result.failed.update(failed)
            u.data_ends = last_day
        mine = {r.day: r for r in rows}
        same = p.same_id.get(d.id)
        if same is not None and (last_day is None or last_day < p.d1):
            start = max(p.d0, (last_day + datetime.timedelta(days=1)) if last_day else p.d0)
            step_progress("Hourly reports of {} ({}), after its daily record".format(d.id, d.name))
            # where the first built day follows a day of the daily record that has precipitation in this run,
            # its 24 hours begin before that day ended: see seam_precip. NOAA's day is one of the station's
            # local standard time, whatever clock the run's built days keep.
            daily_end = None
            before = mine.get(last_day) if last_day else None
            if before is not None and "PRCP" in before.values and start == last_day + datetime.timedelta(days=1):
                daily_end = daily_day_end(last_day, offset_for(d.lon), before.prcp_obs)
            for r in _hours_days(service, folder, same.hourly, start, p.d1, result, clock, cancelled, same_id=same,
                                 daily_end=daily_end):
                old = mine.get(r.day)
                if old is not None:
                    # a day after the file's last core element, on which the file still holds other elements
                    u.replaced_days += 1
                    u.replaced_codes.update(set(old.values) | set(old.failed))
                mine[r.day] = r
                if u.hours_from is None or r.day < u.hours_from:
                    u.hours_from = r.day
        finish(u, mine)
        done += 1
    for h in p.hourly:
        if cancelled is not None and cancelled():
            raise Cancelled()
        step_progress("Hourly reports of {} ({})".format(h.id, h.name))
        rows = _hours_days(service, folder, h, p.d0, p.d1, result, clock, cancelled)
        finish(result.used[h.id], {r.day: r for r in rows})
        done += 1


# ---------------------------------------------------------------------------
#  what the run says
# ---------------------------------------------------------------------------
def currency_lines(result):
    """How current the data are, country by country: the newest day of the GHCN-Daily files and of the hourly
    records the run read (Jeff, 6 December 2026: "a note per region on how current the data are")."""
    daily = collections.defaultdict(list)
    hourly = collections.defaultdict(list)
    for u in result.used.values():
        name = u.station.country or u.station.id[:2]
        if u.data_ends is not None:
            (daily if u.station.kind == KIND_DAILY else hourly)[name].append(u.data_ends)
        if u.hours_end is not None:
            hourly[name].append(u.hours_end)         # the hourly reports NOAA files under a daily station's ID
    out = []
    for name in sorted(set(daily) | set(hourly)):
        parts = []
        if daily.get(name):
            ds = daily[name]
            parts.append("GHCN-Daily files end {} (newest) to {} (oldest) at {} station{}".format(
                max(ds).isoformat(), min(ds).isoformat(), len(ds), "" if len(ds) == 1 else "s"))
        if hourly.get(name):
            hs = hourly[name]
            parts.append("hourly records end {}{} at {} record{}".format(
                max(hs).isoformat(), " to {}".format(min(hs).isoformat()) if min(hs) != max(hs) else "",
                len(hs), "" if len(hs) == 1 else "s"))
        out.append("{}: {}.".format(name, "; ".join(parts)))
    return out


_INCOMPLETE_WORDS = {"temperature": "temperature (highest, lowest and mean)", "wind": "wind",
                     "ADPT": "dew point", "AWBT": "wet bulb temperature", "ASLP": "sea level pressure",
                     "ASTP": "station level pressure", "RHAV": "relative humidity"}


def incomplete_warning(result):
    """Jeff, 6 December 2026: "write a warning if the data are incomplete with the number of stations and
    observations that are incomplete ... in both the report and in the metadata of the output datasets"."""
    parts = []
    for what in ("temperature", "wind", "ADPT", "AWBT", "ASLP", "ASTP", "RHAV"):
        entry = result.incomplete.get(what)
        if entry and entry[1]:
            parts.append("{}: {} day{} at {} station{}".format(
                _INCOMPLETE_WORDS[what], n0(entry[1]), "" if entry[1] == 1 else "s", len(entry[0]),
                "" if len(entry[0]) == 1 else "s"))
    if not parts:
        return None
    return ("Some days built from hourly reports are incomplete: they lack a report in one or more of the day's "
            "eight 3-hour blocks, so they have no value for these elements (the Temp_Hours and Wind_Hours columns "
            "give the hours each day had). " + "; ".join(parts) + ".")


def near_warning(result):
    """Jeff, 7 December 2026: the run warns how many of its records have another record of the run within
    2 km, and removes none of them."""
    used = [u for u in result.used.values() if u.rows]
    n = sum(1 for u in used if u.near_id)
    if not n:
        return None
    return ("{} of the run's {} record{} {} another record of the run within {:g} km: the Near_ID and Near_km "
            "fields of the station feature class name each one's nearest. NOAA lists some places under more than "
            "one ID, and separate instruments can stand at one place; "
            "its lists do not say which. Nothing was left out for being near. To count such a place once, run "
            "the tool again without one of the two.".format(
                n0(n), n0(len(used)), "" if len(used) == 1 else "s", "has" if n == 1 else "have", NEAR_KM))


def precipitation_note(result):
    with_p, all_days = result.prcp_built
    if not all_days:
        return None
    return ("Of the {} day{} built from hourly reports, {} {} precipitation. A day gets precipitation only from "
            "a reported 24-hour total, from 12- and 6-hour totals that make up its 24 hours, or from hourly totals "
            "in all 24 hours: an hour with no report is not taken to be dry. The Prcp_How and Prcp_End columns "
            "say how each day's total was made and the UTC hour its 24 hours end.".format(
                n0(all_days), "" if all_days == 1 else "s", n0(with_p), "has" if with_p == 1 else "have"))


def seam_note(result, most=8):
    """What was done with the first day built from hourly reports after a GHCN-Daily record, whose 24 hours of
    precipitation begin before the record's last day ended (seam_precip), or None."""
    if not result.seams:
        return None

    def some(items):
        return "; ".join(items[:most]) + (" ..." if len(items) > most else "")

    hours = [x for x in result.seams if x[2] == SEAM_HOURS]
    whole = [x for x in result.seams if x[2] == SEAM_TOTAL]
    out = ["A built day's 24 hours of precipitation end at one UTC hour, so the first day built from hourly "
           "reports after a station's GHCN-Daily record begins before that record's last day ended, and the "
           "rain of the hours they share is in NOAA's value of that last day."]
    if hours:
        out.append("At {} station{} the first built day therefore holds only the rain after NOAA's day ended, "
                   "added up from the hourly totals of those hours (a routine report without precipitation "
                   "counts as a dry hour), so that no rain is written under two days: {}.".format(
                       n0(len(hours)), "" if len(hours) == 1 else "s",
                       some(["{} {} ({} hour{})".format(sid, day.isoformat(), n, "" if n == 1 else "s")
                             for sid, day, _how, n, _shared, _counted in hours])))
    if whole:
        out.append("At {} station{} those hours could not be added up (the record has no routine hourly "
                   "precipitation, or an hour lacks its routine report), so the first built day keeps its 24-hour "
                   "total, and the rain of the shared hours is written under BOTH days: {}.".format(
                       n0(len(whole)), "" if len(whole) == 1 else "s",
                       some(["{} {} ({} of its 24 hours are also in the day before{})".format(
                           sid, day.isoformat(), shared,
                           "" if result.step != STEP_MONTHLY else
                           (": counted in the month's total" if counted else ": left out of the month's total"))
                           for sid, day, _how, _n, shared, counted in whole])))
        if result.step == STEP_MONTHLY:
            out.append("A month's total counts such a day when half or less of its 24 hours are shared, and "
                       "leaves it out when more are: the hours stand in for the rain, which cannot be divided "
                       "without hourly amounts.")
        else:
            out.append("A sum of the daily rows counts that rain twice. The Prcp_How column of the row gives "
                       "the hours shared; at the monthly time step this tool leaves such a day out of the "
                       "month's total when more than half of its 24 hours are shared.")
    return " ".join(out)


def switch_note(result, most=20):
    """Jeff, 29 December 2026: "Can the messages state the day on which the variable shifted from daily records to
    built days for each variable?" A station goes over on ONE day for every variable (the first day built from
    hourly reports, ``Used.hours_from``), so the run names that day for each station, and says which values of
    the GHCN-Daily file the built days took the place of. None when no station goes over."""
    used = sorted((u for u in result.used.values() if u.hours_from is not None and u.station.kind == KIND_DAILY),
                  key=lambda u: u.station.id)
    if not used:
        return None

    def some(items):
        return "; ".join(items[:most]) + (" ..." if len(items) > most else "")

    one = len(used) == 1
    out = ["At {} station{} the GHCN-Daily record stops before the last date of the run, and the later days were "
           "built from the hourly reports NOAA files under the same ID. A station goes over on one day for every "
           "variable at once. The first built day: {}. The Hours_From field of the station feature class holds "
           "{}.".format(n0(len(used)), "" if one else "s",
                        some(["{} {}".format(u.station.id, u.hours_from.isoformat()) for u in used]),
                        "it" if one else "it for every station")]
    lost = [u for u in used if getattr(u, "replaced_days", 0)]
    if lost:
        out.append("A GHCN-Daily record counts as stopped after the last day on which it holds a core element ({}). "
                   "At {} of these stations the file goes on after that day with other elements only, and a built "
                   "day takes the place of the whole day, so those values are NOT in the output: {}.".format(
                       ", ".join(_CORE), n0(len(lost)),
                       some(["{} ({} day{}: {})".format(
                           u.station.id, n0(u.replaced_days), "" if u.replaced_days == 1 else "s",
                           ", ".join("{} {}".format(c, n0(n)) for c, n in sorted(u.replaced_codes.items())))
                           for u in lost])))
    return " ".join(out)


def switch_lost(result):
    """True when built days took the place of days that the GHCN-Daily file still held values for."""
    return any(getattr(u, "replaced_days", 0) for u in result.used.values())


def not_totals_note(result):
    """Jeff, 8 December 2026: the run counts the hourly precipitation values it left out, and says why."""
    if not result.not_totals:
        return None
    return ("{} value{} of NOAA's hourly precipitation column {} left out: {} of the report type {}, and "
            "such a value is not the total of an hour (in NOAA's files of 2026 they contradict the airport reports "
            "beside them and do not add up to the stations' own 24-hour totals). The 6-, 12- and 24-hour totals of "
            "the same reports are used: they are right.".format(
                n0(result.not_totals), "" if result.not_totals == 1 else "s",
                "was" if result.not_totals == 1 else "were", "it is" if result.not_totals == 1 else "they are",
                " or ".join(sorted(NOT_HOURLY_TOTALS))))


def coded_note(result):
    """The run counts the hourly precipitation values it left out for their measurement code, and says why."""
    n = getattr(result, "prcp_coded", 0)
    if not n:
        return None
    return ("{} value{} of NOAA's hourly precipitation columns {} left out: {} measurement code says that {} not "
            "the total of {} hours (the measurement was impossible or inaccurate, the amount is incomplete, or it "
            "was gathered over a longer period). Such a value is in no day and not in an hourly table.".format(
                n0(n), "" if n == 1 else "s", "was" if n == 1 else "were", "its" if n == 1 else "their",
                "it is" if n == 1 else "they are", "its" if n == 1 else "their"))


def failed_note(result):
    if not result.failed:
        return None
    total = sum(result.failed.values())
    top = ", ".join("{} {}".format(k, n0(v)) for k, v in result.failed.most_common(8))
    if result.keep_flagged:
        return ("{} values failed NOAA's quality checks ({}). They are KEPT in the table, as this run was asked to, "
                "and the QC_Flags column names them in each row. Months leave them out, as NOAA's monthly "
                "summaries do; days built from hourly reports use only values that passed.".format(n0(total), top))
    return ("{} values failed NOAA's quality checks and are left out ({}).".format(n0(total), top))


# ---------------------------------------------------------------------------
#  the outputs
# ---------------------------------------------------------------------------
STATION_FIELDS = [
    # name, type, alias, length, definition
    ("Station_ID", "TEXT", "Station or record ID", 11,
     "NOAA's identifier of the station (GHCN-Daily) or hourly record (GHCNh). The first two letters are the "
     "country's FIPS code."),
    ("Name", "TEXT", "Name", 40, "The name NOAA's station list gives."),
    ("Kind", "TEXT", "Kind of record", 24,
     "GHCN-Daily station (NOAA's daily records) or GHCNh hourly record (NOAA's hourly reports)."),
    ("Country", "TEXT", "Country", 50, "The country, from NOAA's list of country codes."),
    ("State", "TEXT", "State or province", 2, "The U.S. state or Canadian province, from NOAA's station list."),
    ("Latitude", "DOUBLE", "Latitude (degrees)", None, "Latitude from NOAA's station list (WGS 84)."),
    ("Longitude", "DOUBLE", "Longitude (degrees)", None, "Longitude from NOAA's station list (WGS 84)."),
    ("Elev_m", "DOUBLE", "Elevation (m)", None, "Elevation from NOAA's station list, in meters."),
    ("WMO_ID", "TEXT", "WMO number", 5, "The station's World Meteorological Organization number, when known."),
    ("ICAO", "TEXT", "ICAO airport code", 4, "The airport's ICAO code, for hourly records at airports."),
    ("Network", "TEXT", "Network", 80,
     "The numbering system that the ID's third character stands for, as GHCN-Daily's readme (section IV) and "
     "GHCNh's documentation (version 1.1.0, section II) define it."),
    ("Hours_From", "DATE", "First day built from hourly reports", None,
     "The first day that the tool built from hourly reports (GHCNh) because the station's daily record "
     "(GHCN-Daily) had already stopped. For example, if you ask for data through December 10 and the daily "
     "record stops on December 6, the tool builds December 7 to 10 from the hourly reports NOAA holds under the "
     "same station ID, and Hours_From is December 7. Empty when all of the station's data came from GHCN-Daily. "
     "Also empty for a GHCNh hourly record, because the tool takes nothing for it from GHCN-Daily."),
    ("Hourly_km", "DOUBLE", "Distance between NOAA's two locations of the ID (km)", None,
     "For a station that has a value in Hours_From: the distance between the place GHCN-Daily's station list "
     "gives for the ID (this point) and the place GHCNh's list gives for it, in kilometers."),
    ("Near_ID", "TEXT", "Nearest other record within 2 km", 11,
     "The ID of the nearest other record of this run within 2 km of this one; empty when there is none. NOAA "
     "lists some places under more than one ID, and separate instruments can stand at one place: its lists do "
     "not say which. No record is joined to another, and none is left out, for being near; to count such a "
     "place once, leave one of the two out."),
    ("Near_km", "DOUBLE", "Distance to that record (km)", None,
     "The distance to the record that Near_ID names, in kilometers."),
    ("UTC_Offset", "SHORT", "Day clock (hours ahead of UTC)", None,
     "The hours that the tool's local standard time for this station is ahead of UTC (a negative number is "
     "behind UTC). It is an estimate made from the station's longitude: one hour for every 15 degrees, to the "
     "nearest whole hour, with no daylight saving time. NOAA's files do not give a station's time zone, and the "
     "tool does not look up the boundaries of the time zones, because the zones kept in practice follow political boundaries, some "
     "are a half hour off, and they change over time. So the number can differ from the official time at the "
     "station. It applies to days built from hourly reports and to the local times of an hourly table; days from "
     "GHCN-Daily are the station's own observation days. 0 for every station when you choose UTC."),
    ("First_Row", "DATE", "First time step written", None,
     "The first of the record's rows: its day, or the first day of its month. For an hourly table, the day of "
     "the first hour on the run's day clock; the hour itself is not kept here."),
    ("Last_Row", "DATE", "Last time step written", None,
     "The last of the record's rows: its day, or the first day of its month. For an hourly table, the day of "
     "the last hour on the run's day clock; the hour itself is not kept here."),
    ("Rows", "LONG", "Rows written", None, "The number of rows of this record in the table."),
    ("Prcp_Steps", "LONG", "Time steps with precipitation", None,
     "The number of the record's rows that have a precipitation value."),
    ("Prcp_End", "TEXT", "Precipitation days end (UTC)", 10,
     "For days built from hourly reports: the UTC hour at which each day's 24 hours of precipitation end."),
    ("Data_Ends", "DATE", "Newest day in NOAA's files", None,
     "The newest day NOAA's files held for this record when the tool ran: how current the data are."),
    ("Elements", "TEXT", "Elements written", 254, "The codes of the elements the record has in the table."),
]


def _table_fields(result):
    """[name, type, alias, length, definition] of the table, for the run's time step."""
    step = result.step
    if step == STEP_HOURLY:
        f = [["Station_ID", "TEXT", "Hourly record ID", 11, "NOAA's identifier of the hourly record."],
             ["Time_UTC", "DATE", "Hour (UTC)", None,
              "The UTC clock hour (in a dBASE table only the date is kept: see Hour_UTC)."],
             ["Hour_UTC", "SHORT", "Hour of the day (UTC)", None, "0 to 23."],
             ["Time_Local", "DATE", "Hour (local standard time)", None,
              "The same hour in local standard time estimated from the record's longitude (one hour for every 15 "
              "degrees; no daylight saving time, and no look at the boundaries of the time zones, so it can differ from the official time "
              "there), or UTC when the run's day clock is UTC."],
             ["Hour_Local", "SHORT", "Hour of the day (local)", None, "0 to 23."],
             ["Wind_Code", "TEXT", "Wind code", 10,
              "calm or variable when the hour's last wind report said so (then WDIR is empty). Variable is read "
              "from the report's measurement code or, where NOAA's file gives a speed with no direction and no "
              "code, from the letters VRB where the wind stands in the report's own text (GHCNh column REM). A "
              "speed with no direction has no code here when the report gives neither."],
             ["QC_Flags", "TEXT", "Values that failed NOAA's checks", 120,
              "The columns of this row whose values failed NOAA's quality checks and were kept (only when the run "
              "kept them)."]]
        for var in HOUR_VARS.values():
            if var.short in result.codes:
                f.append([var.short, "DOUBLE" if var.kind == "num" else "TEXT", hour_header(var),
                          None if var.kind == "num" else 60,
                          "{}: the last report of the clock hour that holds it (GHCNh column {}).{}".format(
                              var.alias, var.column,
                              " An airport's hour ends at its routine report: a report filed after it in the same "
                              "clock hour is counted in the next hour. Values of the report type {} are left out: "
                              "they are not an hour's total.".format(
                                  " or ".join(sorted(NOT_HOURLY_TOTALS))) if var.column == "precipitation" else "")])
        return f
    if step == STEP_MONTHLY:
        f = [["Station_ID", "TEXT", "Station or record ID", 11, STATION_FIELDS[0][4]],
             ["Year", "SHORT", "Year", None, "The year."],
             ["Month", "SHORT", "Month", None, "The month, 1 to 12."],
             ["First_Day", "DATE", "First day of the month", None, "The month's first day."],
             ["Source", "TEXT", "Made from", 40,
              "GHCN-Daily, days built from hourly reports, or both (the month in which a station's daily "
              "record stops and the hourly reports of the same ID go on)."],
             ["Days", "SHORT", "Days with a row", None, "The days of the month that have a daily row."]]
        for code, alias in month_codes(result.codes):
            kind = "SHORT" if (code.endswith("_Mis") or code.endswith("_Acc")
                               or code[:2] in ("WT", "WV")) else "DOUBLE"
            f.append([code, kind, month_header(code, alias), None, alias + ". " + _month_rule(code)])
        return f
    f = [["Station_ID", "TEXT", "Station or record ID", 11, STATION_FIELDS[0][4]],
         ["Day", "DATE", "Day", None,
          "The day. GHCN-Daily days are the station's own observation days; days built from hourly reports are "
          "days of the run's day clock (see UTC_Offset in the station feature class)."],
         ["Source", "TEXT", "Made from", 40, "GHCN-Daily, or built from hourly reports (GHCNh)."],
         ["Temp_Hours", "SHORT", "Hours with a temperature", None,
          "For a day built from hourly reports: the clock hours that had a temperature report."],
         ["Wind_Hours", "SHORT", "Hours with a wind report", None,
          "For a day built from hourly reports: the clock hours that had a wind report."],
         ["Prcp_How", "TEXT", "How the precipitation was made", 60,
          "For a day built from hourly reports: 24-hour total, two 12-hour totals, four 6-hour totals, 12- and "
          "6-hour totals, or 24 hourly totals. On the first built day after a station's GHCN-Daily record, whose "
          "24 hours begin before that record's last day ended: the number of hourly totals added up (the hours "
          "after NOAA's day ended), or the total with the number of its hours that are also in the day before."],
         ["Prcp_End", "TEXT", "Precipitation day ends (UTC)", 10,
          "For a day built from hourly reports: the UTC hour its 24 hours of precipitation end."],
         ["QC_Flags", "TEXT", "Values that failed NOAA's checks", 120,
          "Elements of the row whose values failed one of NOAA's quality checks; kept only when the run was "
          "asked to keep them, and otherwise left out of the row."],
         ["M_Flags", "TEXT", "Measurement flags", 120,
          "GHCN-Daily's measurement flags of the row's values, as ELEMENT:flag (T = trace; H = for a "
          "temperature, the highest or lowest hourly temperature or the mean of the hourly values; for "
          "precipitation, an amount that the station reported as 0, or that could not be calculated, on a day "
          "when its weather observations noted precipitation, so that a trace or more may have fallen; A-G = "
          "a precipitation total built from 6-, 12- or 24-hour reports; see GHCN-Daily's readme, section "
          "III)."],
         ["S_Flags", "TEXT", "Source codes", 30,
          "GHCN-Daily's source codes of the row's values. S and 2 mark values NOAA itself made from hourly "
          "synoptic reports (S = its Global Summary of the Day, ended in 2025; 2 = its successor, the Synoptic "
          "Summary of the Day, version 2): \"use with caution\", GHCN-Daily's readme."]]
    for code in element_order(result.codes):
        el = element(code)
        if el is None:
            f.append([code, "DOUBLE", code, None, "GHCN-Daily element " + code + "."])
            continue
        kind = "SHORT" if (el.family == "count" or code.startswith("DA") or code in ("DWPR", "FMTM", "PGTM")) \
            else "DOUBLE"
        f.append([code, kind, header(code), None, _day_definition(code, el)])
    return f


def _month_rule(code):
    base = code.split("_")[0]
    el = element(base)
    if code.endswith("_Mis"):
        return "Days missing count also the days whose values failed NOAA's checks (GSOM)."
    if code.endswith("_Acc"):
        return "A multiday total covers the days before it that have no daily value (GSOM)."
    if code == "TAVG":
        return ("The month's mean highest temperature (TMAX) and mean lowest temperature (TMIN), added and divided by "
                "2. Missing when either is missing (NOAA's Global Summary of the Month).")
    if code in ("EMXT", "EMNT", "TMAX", "TMIN"):
        return ("Missing when more than 5 days, or more than 3 days in a row, of the month have no value. A "
                "temperature read for several days together counts as the value of one day (NOAA's Global Summary of "
                "the Month).")
    if code in ("EMXP", "EMSN", "EMSD") or (el is not None and el.family in ("total", "depth")):
        return ("Missing when more than 5 days of the month have no value, or a multiday total covers more than "
                "5 days; multiday totals that reach back past the month's first day are left out (NOAA's Global "
                "Summary of the Month).")
    if el is not None and el.family == "count":
        return "Days with no report count as days without it."
    return ("Missing when more than 5 days, or more than 3 days in a row, of the month have no value (NOAA's Global "
            "Summary of the Month's rule for temperature, used for every averaged element).")


def _day_definition(code, el):
    words = "{} ({}), GHCN-Daily element {}.".format(el.label, el.units or "code", code) if el.units else \
        "{}, GHCN-Daily element {}.".format(el.label, code)
    built = {
        "TMAX": "Built from hourly reports: the highest temperature of any report of the day.",
        "TMIN": "Built from hourly reports: the lowest temperature of any report of the day.",
        "TAVG": "Built from hourly reports: the mean of the clock hours' temperatures.",
        "ADPT": "Built from hourly reports: the mean of the clock hours.",
        "AWBT": "Built from hourly reports: the mean of the clock hours.",
        "ASLP": "Built from hourly reports: the mean of the clock hours.",
        "ASTP": "Built from hourly reports: the mean of the clock hours.",
        "RHAV": "Built from hourly reports: the mean of the clock hours.",
        "RHMX": "Built from hourly reports: the highest of any report.",
        "RHMN": "Built from hourly reports: the lowest of any report.",
        "AWND": "Built from hourly reports: the mean of the clock hours' speeds (calms as 0).",
        "AWDR": "Built from hourly reports: the true mean direction of the hours that have a direction (calm and "
                "variable hours have none), calculated using circular statistical methods with each hour weighted "
                "by its wind speed.",
        "WSFG": "Built from hourly reports: the highest gust reported in the day.",
        "WDFG": "Built from hourly reports: the direction of the report with the highest gust.",
        "SNWD": "Built from hourly reports: the last report of the day.",
        "PRCP": "Built from hourly reports: see Prcp_How and Prcp_End.",
    }.get(code)
    return words + (" " + built if built else "")


def _shapefile_path(path):
    import mahalanobis as _mh

    p = str(path)
    if _mh.is_shapefile_target(p) and not p.lower().endswith(".shp"):
        p += ".shp"
    return p


# the columns of the points that identify a station: each gets an attribute index (write_stations)
STATION_ID_FIELDS = ["Station_ID", "WMO_ID", "ICAO"]


def _index_words(columns):
    """'an attribute index on A' or 'attribute indexes on A, B and C'."""
    columns = list(columns)
    if len(columns) == 1:
        return "an attribute index on {}".format(columns[0])
    return "attribute indexes on {} and {}".format(", ".join(columns[:-1]), columns[-1])


def index_words(stations_indexed, table_indexed):
    """What a run says of the attribute indexes it made on the points and on the table; None when it made none
    (the memory workspace and comma-separated text take none)."""
    st, tb = list(stations_indexed or []), list(table_indexed or [])
    if st and tb:
        return ("The stations have {} and the table has {}, so a join or a relate between the two is "
                "fast.".format(_index_words(st), _index_words(tb)))
    if tb:
        return ("The table's column {} has an attribute index, so a join or a relate to the stations is "
                "fast.".format(tb[0]))
    if st:
        return "The stations have {}, so a join or a relate on {} is fast.".format(
            _index_words(st), "it" if len(st) == 1 else "any of them")
    return None


def write_stations(out_fc, result, cancelled=None):
    """The point feature class of the records the run read (WGS 84). Returns (path, written, fields)."""
    import arcpy
    import mahalanobis as _mh

    out_fc = _shapefile_path(out_fc)
    shp = _mh.is_shapefile_target(out_fc)
    ws, name = os.path.split(out_fc)
    if arcpy.Exists(out_fc):
        arcpy.management.Delete(out_fc)
    sr = _mh.clean_sr(arcpy.SpatialReference(4326))
    arcpy.management.CreateFeatureclass(ws, name, "POINT", has_m="DISABLED", has_z="DISABLED", spatial_reference=sr)
    written = 0
    try:
        arcpy.management.AddFields(out_fc, [[f[0], f[1], f[2], f[3] or "", "", ""] for f in STATION_FIELDS])
        if shp:
            try:
                arcpy.management.DeleteField(out_fc, ["Id"])
            except Exception:                                    # noqa: BLE001
                pass
        names = [f[0] for f in STATION_FIELDS]
        types = [f[1] for f in STATION_FIELDS]
        with arcpy.da.InsertCursor(out_fc, ["SHAPE@XY"] + names) as cur:
            for u in result.used.values():
                if cancelled is not None and cancelled():
                    raise Cancelled()
                if not u.rows:
                    continue
                st = u.station
                built = u.hours_from is not None
                vals = [st.id, st.name[:40], st.kind, (st.country or "")[:50], st.state[:2], st.lat,
                        st.lon, st.elev, st.wmo[:5], st.icao[:4], st.network[:50],
                        u.hours_from, round(u.hourly_km, 3) if built and u.hourly_km is not None else None,
                        u.near_id, round(u.near_km, 3) if u.near_km is not None else None,
                        u.offset, u.first, u.last, u.rows, u.prcp_steps, u.prcp_end,
                        max([x for x in (u.data_ends, u.hours_end) if x is not None], default=None),
                        " ".join(element_order(u.codes))[:254]]
                if shp:
                    vals = _mh.shp_safe_attrs(vals, types)
                cur.insertRow([(st.lon, st.lat)] + vals)
                written += 1
    except BaseException:
        G.discard_output(out_fc)
        raise
    # The points are what the table of values, and other tables of stations, are joined or related to: the
    # columns that identify a station (NOAA's ID, the WMO number, the airport's ICAO code) get an attribute
    # index each time the points are written (Jeff, 10 December 2026). A column that has one already is passed
    # over; the memory workspace takes none. The run says so from result.stations_indexed.
    result.stations_indexed = _mh.index_columns(out_fc, STATION_ID_FIELDS)
    return out_fc, written, STATION_FIELDS


def write_table(out_table, result, messages=None, cancelled=None):
    """The table of values. Returns (path, written, dbf, fields)."""
    import arcpy
    import mahalanobis as _mh

    target = _mh.TableTarget(str(out_table))
    path, dbf = target.build, target.is_dbf
    fields = _table_fields(result)
    if len(fields) > (250 if dbf else 1000):
        raise StationError("The table would have {} columns, more than a {} table can hold. Write it to a "
                           "geodatabase, or choose fewer stations.".format(len(fields),
                                                                         "dBASE" if dbf else "geodatabase"))
    if dbf:
        for f in fields:
            f[0] = f[0][:10]
    ws, name = os.path.split(path)
    if arcpy.Exists(path):
        arcpy.management.Delete(path)
    arcpy.management.CreateTable(ws, name)
    written = 0
    try:
        arcpy.management.AddFields(path, [[f[0], f[1], f[2], f[3] or "", "", ""] for f in fields])
        if dbf:
            try:
                arcpy.management.DeleteField(path, ["Field1"])
            except Exception:                                    # noqa: BLE001
                pass
        names = [f[0] for f in fields]
        types = [f[1] for f in fields]
        with arcpy.da.InsertCursor(path, names) as cur:
            for i, row in enumerate(result.rows):
                if cancelled is not None and i % 500 == 0 and cancelled():
                    raise Cancelled()
                vals = _row_values(result, row, fields)
                if dbf:
                    vals = _mh.shp_safe_attrs(vals, types)
                cur.insertRow(vals)
                written += 1
    except BaseException:
        try:
            if arcpy.Exists(path):
                arcpy.management.Delete(path)
        except Exception:                                        # noqa: BLE001
            pass
        target.discard()
        raise
    # The station's identifier is what a join or a relate to the stations goes by, so that column gets an
    # attribute index (none in a .csv or in the memory workspace). The run says so from result.indexed.
    result.indexed = _mh.index_columns(path, [fields[0][0]])
    return target.finish(messages), written, dbf, fields


def _row_values(result, row, fields):
    names = [f[0] for f in fields]
    if result.step == STEP_HOURLY:
        sid, h, values, failed, wind = row
        when = time_of_hour(h)
        local = time_of_hour(h + result.used[sid].offset)
        head = [sid, when, when.hour, local, local.hour, wind or None, " ".join(failed) or None]
        return head + [values.get(n) for n in names[len(head):]]
    if result.step == STEP_MONTHLY:
        head = [row.series, row.year, row.month, datetime.date(row.year, row.month, 1), row.source, row.days]
        out = head[:]
        for n in names[len(head):]:
            if n.endswith("_Mis"):
                out.append(row.missing.get(n.split("_")[0]))
            elif n.endswith("_Acc"):
                out.append(row.accumulated.get(n.split("_")[0]))
            else:
                out.append(row.values.get(n))
        return out
    mflags = " ".join("{}:{}".format(k, v) for k, v in sorted(row.mflags.items())) or None
    sflags = " ".join(sorted(row.sflags)) or None
    head = [row.series, row.day, row.source, row.temp_hours, row.wind_hours, row.prcp_how,
            row.prcp_end, " ".join(element_order(row.failed)) or None, mflags[:120] if mflags else None,
            sflags[:30] if sflags else None]
    return head + [row.values.get(n) for n in names[len(head):]]


# ---------------------------------------------------------------------------
#  metadata
# ---------------------------------------------------------------------------
def unchecked_note(result):
    """The warning for kept files that NOAA could not be asked about (they were used as kept), or None."""
    d = getattr(result, "downloads", None)
    files = list(getattr(d, "unchecked", None) or [])
    if not files:
        return None
    days = sorted(datetime.date.fromtimestamp(m).isoformat() for _p, m in files)
    one = len(files) == 1
    why = getattr(d, "unchecked_why", "")
    return ("NOAA'S SERVER COULD NOT BE ASKED whether {} still current{}, so {} used as kept: {} last fetched or "
            "checked {}. The values, the access date in the citation and the note on how current the data are "
            "describe {}, which may be older than NOAA's files of today. Run the tool again later to check "
            "{}.".format(
                "1 kept file is" if one else "{} kept files are".format(n0(len(files))),
                " ({})".format(why.rstrip(".")) if why else "",
                "it was" if one else "they were",
                "a copy" if one else "copies",
                "on {}".format(days[0]) if days[0] == days[-1] else "between {} and {}".format(days[0], days[-1]),
                "that kept copy" if one else "those kept copies",
                "it" if one else "them"))


def stale_note(result):
    """The warning for kept files that NOAA has a newer copy of, which could not be fetched (the kept copies were
    used), or None."""
    d = getattr(result, "downloads", None)
    files = list(getattr(d, "stale", None) or [])
    if not files:
        return None
    days = sorted(datetime.date.fromtimestamp(m).isoformat() for _p, m in files)
    one = len(files) == 1
    why = getattr(d, "stale_why", "")
    return ("NOAA HAS A NEWER COPY of {}, but {} could not be fetched{}, so the kept {} used: {} last fetched "
            "or checked {}. The values, the access date in the citation and the note on how current the data "
            "are describe {}, which {} older than NOAA's {} of today. Run the tool again later to fetch "
            "{}.".format(
                "1 kept file" if one else "{} kept files".format(n0(len(files))),
                "it" if one else "they",
                " ({})".format(why.rstrip(".")) if why else "",
                "copy was" if one else "copies were",
                "a copy" if one else "copies",
                "on {}".format(days[0]) if days[0] == days[-1] else "between {} and {}".format(days[0], days[-1]),
                "that kept copy" if one else "those kept copies",
                "is" if one else "are", "file" if one else "files",
                "it" if one else "them"))


def report_lines(result):
    """The notes and warnings of a run, as (text, is a warning): the same words go into the metadata."""
    out = []
    for line in result.notes:
        out.append((line, False))
    warn = incomplete_warning(result)
    if warn:
        out.append((warn, True))
    warn = near_warning(result)
    if warn:
        out.append((warn, True))
    note = precipitation_note(result)
    if note:
        out.append((note, False))
    note = switch_note(result)
    if note:
        out.append((note, switch_lost(result)))
    note = seam_note(result)
    if note:
        out.append((note, any(x[2] == SEAM_TOTAL for x in result.seams)))
    note = not_totals_note(result)
    if note:
        out.append((note, False))
    note = coded_note(result)
    if note:
        out.append((note, False))
    note = failed_note(result)
    if note:
        out.append((note, False))
    if result.no_file:
        out.append(("NOAA's server had no file for {} of the run's records ({}{}), so they have no rows.".format(
            len(result.no_file), ", ".join(result.no_file[:10]), " ..." if len(result.no_file) > 10 else ""), True))
    note = unchecked_note(result)
    if note:
        out.append((note, True))
    note = stale_note(result)
    if note:
        out.append((note, True))
    cur = currency_lines(result)
    if cur:
        out.append(("How current the data are, by country (the newest day in NOAA's files when the tool ran): "
                    + " ".join(cur), False))
    for line in result.warnings:
        out.append((line, True))
    return out


def _sources_used(result):
    used = [u for u in result.used.values() if u.rows]
    kinds = set(u.station.kind for u in used)
    return (KIND_DAILY in kinds, KIND_HOURLY in kinds or any(u.hours_from is not None for u in used))


def citations(result):
    daily, hourly = _sources_used(result)
    out = []
    if daily:
        out.append(citation_daily(result.version))
        out.append(CITE_DAILY_ARTICLE)
    if hourly:
        out.append(citation_hourly())
    return out


def references(result):
    """The documents whose rules the run follows (not data: these are not cited as the data's source)."""
    out = []
    if result.step == STEP_MONTHLY:
        out.append(GSOM_REFERENCE)
    if any(c in result.codes for c in ("WDIR", "AWDR", "WDF1", "WDF2", "WDF5", "WDFG", "WDFI", "WDFM")):
        out.append(FMH1_REFERENCE)
    return out


def how_words(result):
    """How the rows were made, for the metadata's description."""
    words = []
    if result.step == STEP_HOURLY:
        words.append("Each row is one UTC clock hour of one hourly record; each element is the last report of the "
                     "hour that holds it (NOAA's own rule for hourly precipitation, GHCNh documentation section IX). "
                     "An airport's hourly precipitation is a running total that starts again after its routine "
                     "report near the end of the hour, so a report filed after the routine report in the same clock "
                     "hour is counted in the next hour. "
                     "A value of the hourly precipitation column whose report type is {} is not an hour's total "
                     "and is left out (the 6-, 12- and 24-hour totals of such reports are written). "
                     "Five- and fifteen-minute rain records and the raw report text are not written.".format(
                         " or ".join(sorted(NOT_HOURLY_TOTALS))))
    else:
        words.append("A GHCN-Daily station's rows come from its GHCN-Daily file through the last day the file "
                     "holds. Later days are built from the hourly reports NOAA files under the same ID, where its "
                     "hourly dataset (GHCNh) holds that ID; the Source column says which each row is, and the "
                     "Hours_From field of the station feature class gives the first such day. The same ID is the "
                     "only thing that makes an hourly record the same station as a daily one: no record is joined "
                     "to another by distance or by WMO number, and none is left out for being near another. Every "
                     "hourly record under another ID is a station of its own, at its own place, every day built "
                     "from its hourly reports. (Where NOAA's two lists place one ID more than {:g} km apart, the "
                     "hourly reports of that ID are not used at this time step.)".format(SAME_ID_KM))
        words.append("A day built from hourly reports is a day of {}. Temperature, humidity, pressure and wind "
                     "values need at least one report in each of the day's eight 3-hour blocks. The highest and "
                     "lowest temperature are of every report; means are of the clock hours (each hour's last "
                     "report). Wind: the mean speed of the hours (calms as 0), the true mean direction of the hours "
                     "(calculated using circular statistical methods, each hour weighted by its wind speed), "
                     "the highest gust. Precipitation only from a reported 24-hour total, 12- and 6-hour "
                     "totals that make up the 24 hours, or hourly totals in all 24 hours (never from an hourly "
                     "value of the report type FM94_1, which is not an hour's total); each record's days are "
                     "the 24 hours ending at the one UTC hour that gives it the most whole days. The first "
                     "built day after a station's GHCN-Daily record begins before that record's last day ended "
                     "(a GHCN-Daily day ends at the observation time NOAA gives with it, at these stations "
                     "the station's own midnight): it holds only the rain after NOAA's day ended, added up "
                     "from the hourly totals of those hours, where the record's routine reports give them; "
                     "where they do not, it keeps its 24-hour total, its Prcp_How says how many of its hours "
                     "are also in the day before, and a month's total leaves it out when more than half "
                     "are.".format(
                         "local standard time from each record's longitude (15 degrees to the hour, no daylight "
                         "saving)" if result.clock == CLOCK_LOCAL else "UTC"))
        words.append(SYNOPTIC_CAUTION)
    if any(c in result.codes for c in ("WDIR", "AWDR", "WDF1", "WDF2", "WDF5", "WDFG", "WDFI", "WDFM")):
        words.append(WIND_FROM)
    if result.step == STEP_MONTHLY:
        words.append("Months are made from the days by the rules of NOAA's Global Summary of the Month: values "
                     "that failed NOAA's checks count as missing; means and extremes are missing when more than 5 "
                     "days, or more than 3 days in a row, have no value; totals when more than 5 days have none or "
                     "a multiday total covers more than 5 days; multiday totals that reach back past the month's "
                     "first day are left out. A temperature read for several days together counts as the value of "
                     "one day, the others missing. TAVG is the month's mean highest and mean lowest temperature "
                     "added and divided by 2.")
    return words


def stamp_metadata(path, result, kind, fields, area_words, messages=None):
    """Title, tags, summary, description (rules, notes, warnings, every column), credits and use limitations of an
    output. Never raises: metadata is a courtesy, not the result."""
    try:
        import arcpy

        para = lambda head, text: "<p><b>{}</b> {}</p>".format(G.html_text(head), G.html_text(text))  # noqa: E731
        what = "stations" if kind == "stations" else "{} values".format(result.step.lower())
        summary = ("Weather {} from NOAA (GHCN-Daily and GHCNh) for {}, {} to {}: {} record{}. Written on {} by the "
                   "{} tool of Wildlife and Forestry Tools for ArcGIS Pro.".format(
                       what, area_words or "a study area", result.d0.isoformat(), result.d1.isoformat(),
                       n0(sum(1 for u in result.used.values() if u.rows)),
                       "" if sum(1 for u in result.used.values() if u.rows) == 1 else "s",
                       datetime.date.today().isoformat(), TOOL))
        notes = report_lines(result)
        items = ["<b>{}</b>: {}".format(G.html_text(f[0]), G.html_text(f[4])) for f in fields]
        description = (
            "<p>" + G.html_text(
                "Records of weather stations from NOAA's National Centers for Environmental Information: the Global "
                "Historical Climatology Network - Daily (GHCN-Daily) and - hourly (GHCNh). {}".format(
                    "This feature class holds the records the run read, one point for each ID, at the place "
                    "NOAA's station list gives for it. A GHCN-Daily station whose later days were built from the "
                    "hourly reports of the same ID is one point, at the place GHCN-Daily's list gives."
                    if kind == "stations" else "This table holds the values; join it to the station feature class "
                    "by Station_ID.")) + "</p>"
            + para("How the rows were made.", " ".join(how_words(result)))
            + "".join(para("Warning." if warn else "Note.", text) for text, warn in notes)
            + "<p><b>The fields.</b></p>" + G.html_list(items)
            + para("Values that could not be worked out.",
                   "NULL in a geodatabase, an empty cell in comma-separated text (.csv), -999 in a shapefile or "
                   "dBASE table.")
            + "<p><b>How to cite the data.</b></p>" + G.html_list([G.html_text(c) for c in citations(result)])
            + ("<p><b>References.</b></p>" + G.html_list([G.html_text(c) for c in references(result)])
               if references(result) else ""))
        md = arcpy.metadata.Metadata(path)
        md.title = os.path.splitext(os.path.basename(str(path)))[0]
        md.tags = "weather stations, GHCN-Daily, GHCNh, NOAA, NCEI, climate, Wildlife and Forestry Tools"
        md.summary = summary
        md.description = description
        md.credits = " ".join(citations(result))
        md.accessConstraints = ("<p>" + G.html_text(NOAA_LIABILITY) + "</p>"
                                + ("<p>" + G.html_text(WMO_RESOLUTION_40) + "</p>"
                                   if _sources_used(result)[0] else ""))
        md.save()
    except Exception as e:                                       # noqa: BLE001
        if messages is not None:
            try:
                messages.addWarningMessage("Could not write the metadata of {}: {}".format(path, e))
            except Exception:                                    # noqa: BLE001
                pass
    try:
        import tool_metadata

        tool_metadata.set_entity_and_fields(
            path, entity=("Weather stations read by the {} tool." if kind == "stations"
                          else "{} weather values made by the {} tool.").format(
                              TOOL if kind == "stations" else result.step, TOOL),
            fields=[{"name": f[0], "description": f[4]} for f in fields], messages=messages)
    except Exception:                                            # noqa: BLE001
        pass


# ---------------------------------------------------------------------------
#  the study area
# ---------------------------------------------------------------------------
# A layer with no coordinate system cannot be used: its numbers were taken as degrees (UTM coordinates then
# gave "No station ... has data"), and ArcGIS's Near tool, which measures the distances, stops with ERROR
# 000523 whatever the numbers are (independent review, 2026-12-25).
NO_CS_LAYER = ("The study area layer has no coordinate system, so the tool cannot tell where its features are or "
               "measure distances from them. Give the layer its coordinate system (ArcGIS's Define Projection "
               "tool) and run the tool again.")


def study_area_box(layer=None, extent=None):
    """(west, south, east, north) on WGS 84 of a layer's features (selection and definition query honored) or of
    an extent: the arithmetic of era5_climate.study_area_box."""
    import arcpy
    import clip_tools

    wgs84 = arcpy.SpatialReference(4326)
    geoms = []
    if layer is not None:
        with arcpy.da.SearchCursor(layer, ["SHAPE@"]) as cur:
            for (g,) in cur:
                if g is not None and g.pointCount > 0:
                    geoms.append(g)
        if not geoms:
            raise StationError("The study area layer has no features to use.")
        sr = geoms[0].spatialReference
        if sr is None or (getattr(sr, "name", "") or "Unknown") == "Unknown":
            raise StationError(NO_CS_LAYER)
    elif extent is not None:
        sr = getattr(extent, "spatialReference", None)
        if sr is None or getattr(sr, "name", "") in ("", "Unknown"):
            if not (-360 <= extent.XMin <= 360 and -360 <= extent.XMax <= 360
                    and -90 <= extent.YMin <= 90 and -90 <= extent.YMax <= 90):
                raise StationError("The rectangle has no coordinate system and its numbers are not degrees of "
                                   "longitude and latitude.")
            sr = wgs84
        # A Web Mercator map panned across 180 degrees gives an extent that runs past the projection's own edge
        # (x beyond +-20,037,508 m), and ArcGIS cuts off what lies past it: the rectangle is taken in the pieces
        # on either side of 180 degrees. So is a rectangle in degrees that is counted past 180: the way to type
        # one that lies across 180 degrees, 170 to 190 (ArcGIS keeps those; 170 to -170 it turns into -170 to
        # 170 before any tool sees it, measured in ArcGIS Pro 3.7, 7 December 2026).
        pieces = [(extent.XMin, extent.XMax)]
        edge = None
        if getattr(sr, "factoryCode", 0) in (3857, 102100, 102113):
            edge = 20037508.342789244
        elif getattr(sr, "type", "") == "Geographic" and "degree" in str(
                getattr(sr, "angularUnitName", "Degree") or "Degree").lower():
            edge = 180.0
        if edge is not None and (extent.XMin < -edge or extent.XMax > edge):
            width = extent.XMax - extent.XMin
            if width >= 2.0 * edge:
                pieces = [(-edge, edge)]
            else:
                x0 = ((extent.XMin + edge) % (2.0 * edge)) - edge
                pieces = [(x0, min(x0 + width, edge))]
                if x0 + width > edge:
                    pieces.append((-edge, x0 + width - 2.0 * edge))
        for x0, x1 in pieces:
            geoms.append(arcpy.Polygon(arcpy.Array([
                arcpy.Point(x0, extent.YMin), arcpy.Point(x0, extent.YMax),
                arcpy.Point(x1, extent.YMax), arcpy.Point(x1, extent.YMin),
                arcpy.Point(x0, extent.YMin)]), sr))
    else:
        raise StationError("Give a study area: a layer, a rectangle, or station IDs.")
    spans, ys = [], []
    for g in geoms:
        sr = g.spatialReference
        projected = sr is not None and getattr(sr, "type", "") == "Projected"
        try:
            if g.type in ("polygon", "polyline"):
                ext = g.extent
                size = max(ext.width, ext.height) / 200.0
                # EVERY projected shape, whatever its number of vertices. Until 2026-12-25 one with 400 vertices or more was
                # taken to have short sides and left as it was: a polygon 400 km wide in UTM with 603 vertices and one
                # straight north side lost a strip of 0.007 degrees along that side (independent review).
                if size > 0 and (getattr(g, "hasCurves", False) or projected):
                    import wildlife_geom as _wg
                    g = _wg.densify_curves(g, size)
        except Exception:                                        # noqa: BLE001
            pass
        if sr is not None and getattr(sr, "name", "") not in ("", "Unknown") and sr.factoryCode != 4326:
            g = clip_tools.project_geometry(g, wgs84)
        if g is None or g.pointCount == 0:
            continue
        e = g.extent
        ys += [e.YMin, e.YMax]
        spans += _lon_spans(g, projected)
    if not spans:
        raise StationError("The study area has no features to use.")
    west, east = lon_span(spans)
    return (west, min(ys), east, max(ys))


def _wrap_lon(x):
    return x if -180.0 <= x <= 180.0 else ((x + 180.0) % 360.0) - 180.0


def _lon_spans(g, projected=False):
    """The stretches of longitude (west, east) of a geometry on WGS 84, part by part. A study area across 180
    degrees that was drawn on a projected map (``projected``: a map centered on the Pacific) comes from ArcGIS
    in parts on either side of 180 degrees, or as one part whose vertices jump from one side to the other, or
    with longitudes past 180: its extent alone would be the whole way round the globe. Its vertices, close-set
    after study_area_box's densifying, say where it lies. A geometry drawn in degrees is taken as ArcGIS takes
    it: from its least longitude to its greatest."""
    try:
        if g.type == "point":
            p = g.firstPoint
            return [(_wrap_lon(p.X), _wrap_lon(p.X))]
        if g.type == "multipoint":
            return [(_wrap_lon(p.X), _wrap_lon(p.X)) for p in g if p is not None]
        out = []
        for part in g:
            xs = [p.X for p in part if p is not None]
            if not xs:
                continue
            if projected and (max(xs) - min(xs) > 180.0 or min(xs) < -180.0 or max(xs) > 180.0):
                # each short side of the close-set boundary covers the shorter way between its two ends
                ws = [_wrap_lon(x) for x in xs]
                for x1, x2 in zip(ws, ws[1:] or ws):
                    lo, hi = min(x1, x2), max(x1, x2)
                    if hi - lo <= 180.0:
                        out.append((lo, hi))
                    else:
                        out += [(hi, 180.0), (-180.0, lo)]
            elif min(xs) < -180.0 or max(xs) > 180.0:
                # degrees counted past 180 (a dataset of the Pacific in 0 to 360): the same stretch, in -180 to 180
                lo, width = _wrap_lon(min(xs)), max(xs) - min(xs)
                if width >= 360.0:
                    out.append((-180.0, 180.0))
                elif lo + width <= 180.0:
                    out.append((lo, lo + width))
                else:
                    out += [(lo, 180.0), (-180.0, lo + width - 360.0)]
            else:
                out.append((min(xs), max(xs)))
        if out:
            return out
    except Exception:                                            # noqa: BLE001
        pass
    e = g.extent
    return [(e.XMin, e.XMax)]


def lon_span(spans):
    """(west, east) of the shortest stretch of longitude that holds every span (a, b), a <= b, in degrees from
    -180 to 180: the whole circle less the widest gap between the spans. west > east when the stretch lies
    across 180 degrees (a study area around Fiji, the Aleutians or Chukotka)."""
    merged = []
    for a, b in sorted((max(-180.0, min(a, b)), min(180.0, max(a, b))) for a, b in spans):
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    west, east = merged[0][0], merged[-1][1]
    widest = west + 360.0 - east                     # the gap across 180 degrees: the usual one
    for k in range(1, len(merged)):
        gap = merged[k][0] - merged[k - 1][1]
        if gap > widest:
            widest, west, east = gap, merged[k][0], merged[k - 1][1]
    return west, east


class LayerArea(Area):
    """The stations within ``distance_m`` of a layer's features (geodesic distance, ArcGIS's Near tool), the
    layer's selection and definition query honored."""

    def __init__(self, layer, distance_m, words=""):
        box = study_area_box(layer)
        km = max(0.0, float(distance_m or 0.0)) / 1000.0
        # A degree of longitude is shortest at the rectangle's edge nearest a pole: the margin is the distance
        # in degrees THERE. Reckoned at the middle latitude, as it was to 2026-12-25, the rectangle of a tall
        # area ended short of stations that were within the distance of its poleward features.
        far = max(abs(box[1]), abs(box[3]))
        dlat = km / KM_PER_DEGREE_LAT + 0.01
        dlon = km / max(1.0, 111.32 * math.cos(math.radians(min(89.0, far + dlat)))) + 0.01
        Area.__init__(self, (box[0] - dlon, max(-90.0, box[1] - dlat), box[2] + dlon, min(90.0, box[3] + dlat)),
                      None, words)
        self.layer = layer
        self.distance_m = max(0.0, float(distance_m or 0.0))
        self.inside = None
        self.contains_fine = self._inside

    def prepare(self, points):
        """Works out, in one call of the Near tool, which of the points (lat, lon) are within the distance."""
        import arcpy

        pts = sorted(set((round(a, 6), round(o, 6)) for a, o in points if Area.in_box(self, a, o)))
        self.inside = set()
        if not pts:
            return
        fc = "memory\\ws_points_{}".format(uuid.uuid4().hex[:8])
        try:
            arcpy.management.CreateFeatureclass("memory", fc.split("\\")[1], "POINT",
                                                spatial_reference=arcpy.SpatialReference(4326))
            arcpy.management.AddField(fc, "K", "LONG")
            with arcpy.da.InsertCursor(fc, ["SHAPE@XY", "K"]) as cur:
                for k, (a, o) in enumerate(pts):
                    cur.insertRow([(o, a), k])
            radius = "{} Meters".format(max(1.0, self.distance_m))
            arcpy.analysis.Near(fc, self.layer, radius, method="GEODESIC")
            with arcpy.da.SearchCursor(fc, ["K", "NEAR_DIST"]) as cur:
                for k, dist in cur:
                    if dist is not None and 0 <= dist <= self.distance_m + 1e-6:
                        self.inside.add(pts[k])
        finally:
            try:
                arcpy.management.Delete(fc)
            except Exception:                                    # noqa: BLE001
                pass

    def _inside(self, lat, lon):
        return self.inside is not None and (round(lat, 6), round(lon, 6)) in self.inside


def parse_ids(text):
    """Station IDs from text: separated by commas, semicolons or spaces."""
    if not text:
        return []
    if isinstance(text, (list, tuple)):
        text = " ".join(str(t) for t in text)
    return [t for t in re.split(r"[\s,;]+", str(text).strip().upper()) if t]


OUT_STATIONS_WORDS, OUT_TABLE_WORDS = "the station feature class", "the table of values"


def ids_in_catalog(ids, chosen):
    """(the IDs given that NOAA's lists do not have, the IDs they have in NOAA's OWN spelling), both in the order
    given. ``ids`` come from ``parse_ids`` in capitals; NOAA spells 1,679 GHCN-Daily IDs and 96 hourly ones
    with small letters (US10adam008), and compared letter for letter those were used and still warned of as
    "in neither of NOAA's station lists" (independent review, 2026-12-25)."""
    spelled = {c.upper(): c for c in (chosen or ())}
    return [i for i in ids if i.upper() not in spelled], [spelled[i.upper()] for i in ids if i.upper() in spelled]


# ---------------------------------------------------------------------------
#  the run
# ---------------------------------------------------------------------------
def run(out_stations=None, out_table=None, **kwargs):
    """See ``_run``. Returns its dict."""
    import arcpy

    try:
        auto = arcpy.env.autoCancelling
    except Exception:                                            # noqa: BLE001
        auto = None
    try:
        if auto is not None:
            arcpy.env.autoCancelling = False
        return _run(out_stations, out_table, **kwargs)
    finally:
        if auto is not None:
            try:
                arcpy.env.autoCancelling = auto
            except Exception:                                    # noqa: BLE001
                pass


def _run(out_stations, out_table, layer=None, distance_m=0.0, extent=None, station_ids=None, time_step=STEP_DAILY,
         date_from=None, date_to=None, clock=CLOCK_LOCAL, keep_flagged=False, download_folder=None,
         keep_downloads=True, max_download_gb=DEFAULT_MAX_GB, list_file=None, messages=None, area_words=None,
         service=None):
    import arcpy

    def say(text, warn=False):
        if messages is not None:
            (messages.addWarningMessage if warn else messages.addMessage)(text)

    def cancelled():
        try:
            return bool(arcpy.env.isCancelled)
        except Exception:                                        # noqa: BLE001
            return False

    import mahalanobis as _mh

    def progress(label, pct):
        # a determinate bar with a real estimate (the suite's standing rule): the stations done of those planned
        try:
            arcpy.SetProgressorLabel(label)
        except Exception:                                        # noqa: BLE001
            pass
        _mh.phase_step(max(0, min(100, int(pct))), 100)

    _mh.begin_phases([("Reading NOAA's station lists...", 1), ("Getting the stations' records...", 8),
                      ("Writing the outputs...", 1)])
    _mh.phase_advance()
    try:
        return _run_phases(out_stations, out_table, layer, distance_m, extent, station_ids, time_step, date_from,
                           date_to, clock, keep_flagged, download_folder, keep_downloads, max_download_gb, list_file,
                           messages, area_words, service, say, cancelled, progress, _mh)
    finally:
        _mh.end_phases()


def _run_phases(out_stations, out_table, layer, distance_m, extent, station_ids, time_step, date_from, date_to,
                clock, keep_flagged, download_folder, keep_downloads, max_download_gb, list_file, messages, area_words,
                service, say, cancelled, progress, _mh):
    if time_step not in TIME_STEPS:
        raise StationError("The time step must be one of: {}.".format(", ".join(TIME_STEPS)))
    # (given one name, the table replaced the stations and the run still said it wrote both: review, 2026-12-25)
    same = None if list_file else _mh.same_dataset_words(out_stations, OUT_STATIONS_WORDS, out_table, OUT_TABLE_WORDS)
    if same:
        raise StationError(same)
    ids = parse_ids(station_ids)
    check_dates(time_step, date_from, date_to)
    folder, how, lost = choose_folder(download_folder)
    why = check_folder(folder)
    if why:
        raise StationError(why)
    text, warn = folder_notes(how, folder, lost)
    if text:
        say(text, warn)
    if how == HOW_GIVEN:
        problem = remember_folder(folder)
        if problem:
            say("The folder could not be remembered for later runs ({}).".format(problem), True)
    os.makedirs(folder, exist_ok=True)
    service = service or Service()
    downloads = Downloads()                  # everything this run fetches, whether or not it ends well
    ensure_catalog(folder, service, downloads, cancelled=cancelled, say=say)

    if ids:
        area = None
        words = area_words or "the stations {}".format(", ".join(ids[:5]) + (" ..." if len(ids) > 5 else ""))
    elif layer is not None:
        area = LayerArea(layer, distance_m, area_words or "")
        words = area_words or "a layer's features"
    else:
        area = Area(study_area_box(None, extent), None, area_words or "")
        w, s, e, n = area.box
        # the rectangle's numbers go into the metadata too: they were only in this message, and the metadata
        # said "a rectangle" (tracker entry 104)
        words = area_words or "a rectangle"
        if words == "a rectangle":
            words = "a rectangle (longitude {:.4f} to {:.4f}{}, latitude {:.4f} to {:.4f})".format(
                w, e, ", across 180 degrees" if e < w else "", s, n)
            area.words = words
        say("The rectangle runs from longitude {:.4f} to {:.4f}{} and from latitude {:.4f} to {:.4f}.".format(
            w, e, ", across 180 degrees," if e < w else "", s, n))
    cat = load_catalog(folder, area, ids=ids or None)
    if isinstance(area, LayerArea):
        area.prepare([(s.lat, s.lon) for s in list(cat.daily.values()) + list(cat.hourly.values())])
    known = []
    if ids:
        unknown, known = ids_in_catalog(ids, cat.chosen)
        if unknown:
            say("These IDs are in neither of NOAA's station lists: {}.".format(", ".join(unknown)), True)
    p = plan(cat, area, time_step, date_from, date_to, ids=ids or None)
    if ids:
        # an ID that was asked for by name and gives no rows is said, with the reason
        taken = {d.id for d in p.daily} | {h.id for h in p.hourly}
        why = {h.id: text for h, text in p.left_out}
        idle = [i for i in known if i not in taken]
        if idle:
            say("{} of the IDs given {} not used: {}.".format(
                len(idle), "is" if len(idle) == 1 else "are", "; ".join("{} ({})".format(
                    i, why.get(i) or ("NOAA's inventory lists no {}data for it between the dates".format(
                        "hourly " if time_step == STEP_HOURLY else ""))) for i in idle[:20])
                + (" ..." if len(idle) > 20 else "")), True)
    say("{} GHCN-Daily station{}{} and {} hourly record{} of {}, {} to {}.".format(
        len(p.daily), "" if len(p.daily) == 1 else "s",
        " ({} with hourly reports under the same ID)".format(len(p.same_id)) if p.daily else "", len(p.hourly),
        "" if len(p.hourly) == 1 else "s", words, p.d0.isoformat(), p.d1.isoformat()))
    if p.inventory_end and p.d1.year >= p.inventory_end[0] and (p.hourly or p.same_id):
        say("NOAA's list of which hourly records have data in which months ends in {0}-{1:02d}. For later dates the "
            "tool asks for every record that reported in the {2} months before that list's end, and each record's "
            "own file then says how far it reaches. A station that began reporting after {0}-{1:02d} is not yet "
            "in NOAA's list and cannot be found.".format(p.inventory_end[0], p.inventory_end[1],
                                                         STILL_REPORTING_MONTHS))
    estimate = p.estimate_bytes(folder)
    if list_file:
        data = plan_listing(p, cat)
        with open(list_file, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1, default=str)
        say("Listed {} stations; nothing else was downloaded.".format(len(data["stations"])))
        return {"plan": p, "listing": data, "estimate": estimate}
    for h, why in p.left_out[:20]:
        say("Left out: hourly record {} ({}). {}.".format(h.id, h.name, why), True)
    if len(p.left_out) > 20:
        say("... and {} more hourly records left out for the same reason.".format(len(p.left_out) - 20), True)
    if not p.stations:
        raise StationError("No station in {} has data from {} to {}.".format(words, p.d0, p.d1))
    if max_download_gb is not None and estimate > float(max_download_gb) * 1e9:
        raise StationError("The run could download up to about {} ({} station{}), more than the most allowed ({} "
                           "GB). Choose a smaller area or a shorter span, or allow more. {}".format(
                               G.size_words(estimate), p.stations, "" if p.stations == 1 else "s",
                               max_download_gb, download_words(p.download_sizes(folder))))
    say(download_words(p.download_sizes(folder)))
    result = None
    made_out = []
    _mh.phase_advance()
    try:
        result = collect(p, folder, clock=clock, keep_flagged=keep_flagged, service=service, say=say,
                         progress=progress, cancelled=cancelled, version=cat.version, downloads=downloads)
        if not result.rows:
            raise StationError("The stations of {} have no values from {} to {}.".format(words, p.d0, p.d1))
        if ids:
            # an ID that was asked for by name, is in NOAA's lists for the years, and has no value between the
            # dates is in neither output: it is said (the IDs NOAA had no file for are named by report_lines)
            silent = [i for i in known if i in taken and i not in result.no_file
                      and not getattr(result.used.get(i), "rows", 0)]
            if silent:
                result.warnings.append(
                    "{} of the IDs given {} no values from {} to {} in NOAA's files, and {} in neither output: "
                    "{}{}.".format(len(silent), "has" if len(silent) == 1 else "have", p.d0, p.d1,
                                   "is" if len(silent) == 1 else "are", ", ".join(silent[:20]),
                                   " ..." if len(silent) > 20 else ""))
        _mh.phase_advance()
        fc, n_st, st_fields = write_stations(out_stations, result, cancelled)
        made_out.append(fc)
        table, n_rows, dbf, t_fields = write_table(out_table, result, messages, cancelled)
        made_out.append(table)
    except BaseException:
        for path in made_out:
            G.discard_output(path)
        raise
    finally:
        if result is not None:
            result.rows.close()          # the rows that waited in a temporary file
        # also when the run was cancelled or failed: with the files not kept, what it fetched is deleted. Only
        # the files this run added to the folder are its own to delete; NOAA's station lists always stay.
        if not keep_downloads:
            catalog = os.path.normcase(catalog_folder(folder)) + os.sep
            for path in downloads.made_here:
                if not os.path.normcase(path).startswith(catalog):
                    if _remove(path):
                        downloads.deleted += 1
                    else:
                        downloads.not_deleted.append(path)
    say("Wrote {} station{} to {} and {} row{} to {}.".format(n0(n_st), "" if n_st == 1 else "s", fc, n0(n_rows),
                                                            "" if n_rows == 1 else "s", table))
    if index_words(getattr(result, "stations_indexed", None), getattr(result, "indexed", None)):
        say(index_words(getattr(result, "stations_indexed", None), getattr(result, "indexed", None)))
    d = downloads
    say("Downloaded {} file{} ({}); used {} kept file{}{}.".format(
        n0(d.fetched), "" if d.fetched == 1 else "s", G.size_words(d.bytes), n0(d.kept),
        "" if d.kept == 1 else "s", "; {} kept file{} replaced by NOAA's newer copy".format(
            d.refreshed, "" if d.refreshed == 1 else "s") if d.refreshed else ""))
    if not keep_downloads:
        say("This run deleted the {} station file{} it downloaded and no other file. Files kept from earlier runs, "
            "and NOAA's station lists, stay in {}: to delete them, use Windows File Explorer.".format(
                d.deleted, "" if d.deleted == 1 else "s", folder))
        if d.not_deleted:
            say("{} this run downloaded could not be deleted and {} still in that folder, most likely because "
                "another program has {} open: {}{}.".format(
                    "1 station file" if len(d.not_deleted) == 1 else "{} station files".format(
                        n0(len(d.not_deleted))),
                    "is" if len(d.not_deleted) == 1 else "are", "it" if len(d.not_deleted) == 1 else "them",
                    "; ".join(os.path.basename(x) for x in d.not_deleted[:8]),
                    " and {} more".format(n0(len(d.not_deleted) - 8)) if len(d.not_deleted) > 8 else ""), True)
    for text, warn in report_lines(result):
        say(text, warn)
    stamp_metadata(fc, result, "stations", st_fields, words, messages)
    stamp_metadata(table, result, "table", t_fields, words, messages)
    return {"stations": fc, "table": table, "result": result, "plan": p, "written": n_rows}
