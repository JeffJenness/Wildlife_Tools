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

"""Gridded Wind Data: wind at 10 m for a study area, from one of six gridded
sources that need no account, as one netCDF file with a time dimension.

  NASA POWER              the whole globe, cells of 0.5 by 0.625 degree, 1981 on
  gridMET                 the conterminous United States, 1/24 degree, 1979 on
  NOAA Blended Sea Winds  the ocean, 0.25 degree, 1987 on
  ASCAT Metop-C           the ocean, a third of a degree, 2021 on (measured)
  ASCAT Metop-A           the ocean, 0.25 degree, 2009 to 2021 (measured)
  QuikSCAT                the ocean, 0.125 degree, 1999 to 2009 (measured)

(The wind of ERA5 and ERA5-Land is in ERA5 Climate Data, era5_climate.py,
which needs a Copernicus account.)

WHAT THE FILE HOLDS, for every source: the eastward and the northward wind
at 10 m (u10, v10) for every time step, the mean wind speed (ws10), and the
direction the wind comes FROM (wd10), which this tool ALWAYS works out from
u10 and v10. Steadiness (steady10) is written only where a source truly gives
both a mean speed and a mean vector. The cells are each source's own, never
resampled, with one more cell all round the study area.

  u = -speed x sin(direction FROM),  v = -speed x cos(direction FROM)

HOW EACH SOURCE IS ASKED (measured on 29 December 2026; the figures are in
the memory note wind-data-sources-research):

  NASA POWER   its own data store in Amazon S3 (Zarr), which NASA's pages say
               is the way past the limits of its web service and recommend for
               direct access. One object of the store holds one variable (U10M,
               V10M, WS10M) for a block of 15 by 15 cells and about 16 years
               of days, or 30 by 30 cells and every month: a run reads the
               objects that hold the study area, four at a time, and takes its
               dates from them. Where the dates are no more than half of what
               an object holds, only the parts of the object that hold them
               are fetched, in two requests (POWER_PART, ``fetch_piece``); the
               whole object otherwise. The days and months are those of local solar
               time (the stores named "lst"). The newest days are in a second
               store (the GEOS-IT model), read for the days after the first
               (MERRA-2) ends. Until 29 December 2026 this tool asked NASA
               POWER's web service: one parameter, a box of 10 degrees and 366
               days a request.
  gridMET      the NetCDF Subset Service of its THREDDS server: one variable a
               request (speed, direction), any span of days. gridMET holds no
               components: this tool works them out from the day's mean speed
               and direction, and says so in the file.
  NOAA         ERDDAP (griddap, a .nc file of the cells and dates asked for).
               The satellites' vector winds and their mean speed ("modulus")
               are in two datasets for QuikSCAT and Metop-A, in one for
               Metop-C. NOAA's 3-day composites are RUNNING composites, one
               stamped at the middle of every day: this tool takes every third.

THE RULES OF A RUN (Jeff's, for every tool that reads a provider): requests
to a provider's service go out one at a time, with a pause between them (the
objects of NASA POWER's store in Amazon S3, which is made to be read so, are
fetched four at a time, without a pause); the number of requests is worked
out and said BEFORE anything is asked, and a run that would need more than
its limit does not start; a server that is busy (502, 503, 504, a dropped
connection) is asked ONCE more after a minute and no more; a server that
says no (429, 4xx) is not asked again. The output is written beside the
name it will have (<name>.nc.part) and takes the name only when it is whole,
so a run that fails or is cancelled leaves nothing and never touches a file
that was there before. Text a user types never reaches a request: only the
numbers of a rectangle, dates and the tool's own fixed names do.

Only the standard library, numpy, netCDF4 and numcodecs (which unpacks the
objects of NASA POWER's store; ArcGIS Pro's Python has all three) are used;
arcpy is touched only by ``run`` (the study area, the messages, the metadata). The suite
(claude_tests/gridded_wind_test.py) reads no provider: a stand-in answers.
"""
import collections
import datetime
import fractions
import http.client
import json
import math
import os
import re
import shutil
import socket
import struct
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

import gbif_occurrences as G
import prism_climate as P
import era5_climate as E

# ---------------------------------------------------------------------------
#  constants
# ---------------------------------------------------------------------------
# The addresses. A test points them at a stand-in (stand_in_service.pointed).
POWER_S3 = "https://nasa-power.s3.us-west-2.amazonaws.com"      # NASA POWER's public data store in Amazon S3
GRIDMET_NCSS = "https://thredds.northwestknowledge.net/thredds/ncss"
ERDDAP_NOAA = "https://coastwatch.noaa.gov/erddap"              # NOAA CoastWatch: the Blended Sea Winds
ERDDAP_PFEG = "https://coastwatch.pfeg.noaa.gov/erddap"         # its West Coast Node: the satellites

SITE_POWER = "https://power.larc.nasa.gov/"
DOCS_POWER = "https://power.larc.nasa.gov/docs/services/api/temporal/daily/"
DOCS_POWER_AWS = "https://power.larc.nasa.gov/docs/services/aws/"
SITE_GRIDMET = "https://www.climatologylab.org/gridmet.html"
PAGE_BLENDED = "https://coastwatch.noaa.gov/cwn/products/noaa-ncei-experimental-blended-seawinds-nbs-v2.html"
PAGE_ASCAT = "https://coastwatch.noaa.gov/cwn/products/vector-winds-ascat-metop-abc.html"

PAUSE = 2.0                          # seconds between the end of one answer and the next request
RETRY_WAIT = 60.0                    # seconds before the ONE more try at a server that was busy
TIMEOUT = 180.0                      # seconds without a byte before a request is given up
MAX_ANSWER = 1024 ** 3               # bytes: no answer of this tool's requests is near it
MAX_VALUES = 2000000                 # values of one variable in one request (a few tens of megabytes)
DEFAULT_MAX_GB = 2.0
DEFAULT_MAX_REQUESTS = 120           # of a provider's service (gridMET's and NOAA's servers); see STORE_MAX_REQUESTS
# The limit itself may not be raised past MOST_REQUESTS: more is several runs. It was 1,000, a number of mine,
# until 29 December 2026, when Jeff Jenness asked what it rested on, and it became 2,500, his decision: NASA
# POWER's web service, which the tool asked then, fixes the size of one request (one parameter, a box of 10
# degrees, 366 days), and by that rule the whole daily record of the conterminous United States, 1981 to 2025,
# was 2,430 requests. Later that day the tool went over to NASA POWER's data store, where the same job is about
# 300 objects; the number was left as it was. Of the store it is a bound on what one run downloads (2,500
# objects of days are near 3.7 GB); of gridMET's and NOAA's services it is what it was.
MOST_REQUESTS = 2500
# The limit a run of NASA POWER's store opens with. It was 120, as of the services, until 30 December 2026, when a
# month of days on 44 by 32 cells was stopped at "up to 153 requests ... more than the limit of 120" though it
# was 2.5 MB to download (and, once the limit was raised, made 77 requests and 1.5 MB in 6 seconds). Jeff
# Jenness: "Is 153 requests really an outlandish thing to ask for, especially since it says it'll only be about
# 2.5 MB?  It seems like we ought to raise the Request limit in this case, since one criteria is that it be <=
# 2 GB, and the second criteria is limiting it to roughly 2 MB." A request to the store is a small read of one
# object, and an object read in part takes two, so the count says little of the size of a run. The store's
# limit is therefore the most there is; what holds a run of it back is the size of the file (DEFAULT_MAX_GB)
# and, in the window, the question below. The number is mine (told to him that day) and his to overrule.
STORE_MAX_REQUESTS = MOST_REQUESTS
ASK_ABOVE = 30                       # the window asks before a run of more requests than this of a service
# ... and before a run of NASA POWER's store that would download more than this, or take longer than this: the
# rule Jeff gave for Weather Station Data ("If the estimated download size exceeds 500MB (or 10 minutes, if you
# can estimate that), let's ask for a confirmation before proceeding"), with that tool's numbers
# (weather_stations.ASK_ABOVE_BYTES and ASK_ABOVE_SECONDS).
ASK_ABOVE_BYTES = 500 * 1000 * 1000
ASK_ABOVE_SECONDS = 600.0
FILL = -9999.0
CALM = E.CALM
MOST = 250.0                         # m/s: a number past it is a marker of "no value" that was not declared
HEIGHT = 10.0
MADE_WITH = "Wildlife and Forestry Tools for ArcGIS Pro: Gridded Wind Data"
CATALOG_NAME = "gridded_wind_sources.json"

WGS84_A, WGS84_INV_F, WGS84_WKT = E.WGS84_A, E.WGS84_INV_F, E.WGS84_WKT
DAY_UNITS = E.DAY_UNITS
_EPOCH = datetime.date(1900, 1, 1)

Cancelled = G.Cancelled
n0, span, size_words = G.n0, G.span, G.size_words
_F = fractions.Fraction


class WindError(Exception):
    """A failure the user can act on. ``passing`` marks trouble that may pass by itself (a busy server, a
    dropped connection): such a request is asked once more, after a wait."""

    def __init__(self, text, status=None, passing=False):
        Exception.__init__(self, text)
        self.status, self.passing = status, passing


STEP_DAILY, STEP_3DAY, STEP_MONTHLY = "Daily", "3-day", "Monthly"
TIME_STEPS = [STEP_DAILY, STEP_3DAY, STEP_MONTHLY]
STEP_WORDS = {STEP_DAILY: "day", STEP_3DAY: "three days", STEP_MONTHLY: "month"}

WIND_NOTE = E.WIND_NOTE
CODES = {"ws": "ws10", "wd": "wd10", "u": "u10", "v": "v10", "steady": "steady10"}


# ---------------------------------------------------------------------------
#  the cells of a source
# ---------------------------------------------------------------------------
class Grid(object):
    """The cells of one source. Column ``k`` has its center at longitude lon0 + k x dlon, row ``j`` at latitude
    lat0 + j x dlat (j rises northward); the numbers are kept as fractions, so that a cell's place is exact
    however far it is from the origin. ``j_lo`` and ``j_hi`` are the southmost and northmost rows the source
    holds. A source that goes round the globe has no ``k_lo`` and ``k_hi``; its own longitudes begin at
    ``lon_start`` (-180, or 0 for a source whose longitudes run from 0 to 360)."""

    def __init__(self, dlon, dlat, lon0=0, lat0=0, j_lo=None, j_hi=None, k_lo=None, k_hi=None, lon_start=-180):
        self.dlon, self.dlat, self.lon0, self.lat0 = _F(dlon), _F(dlat), _F(lon0), _F(lat0)
        self.j_lo, self.j_hi, self.k_lo, self.k_hi = j_lo, j_hi, k_lo, k_hi
        self.around = k_lo is None
        self.period = int(_F(360) / self.dlon) if self.around else None
        self.lon_start = lon_start

    def lon(self, k):
        return float(self.lon0 + k * self.dlon)

    def lat(self, j):
        return float(self.lat0 + j * self.dlat)

    @property
    def k_first(self):
        """The first column whose center is at or east of 180 W."""
        return int(math.ceil((_F(-180) - self.lon0) / self.dlon))

    def turn(self, k):
        """How many whole turns east of the source's own longitudes column ``k`` lies."""
        if not self.around:
            return 0
        return int(math.floor((self.lon0 + k * self.dlon - self.lon_start) / 360))

    def own_lon(self, k):
        """The longitude of column ``k`` as the source itself writes it."""
        return float(self.lon0 + k * self.dlon - 360 * self.turn(k))


class Window(object):
    """A block of a source's cells: ``cols`` columns eastward from column ``k_west`` and ``rows`` rows southward
    from row ``j_north``. Rows are kept north to south. The longitudes of a block that lies across the 180th
    meridian run on past 180."""

    def __init__(self, grid, k_west, j_north, cols, rows):
        self.grid = grid
        self.k_west, self.j_north, self.cols, self.rows = int(k_west), int(j_north), int(cols), int(rows)
        self.cell = float(grid.dlon)                             # degrees of longitude (for the cells' areas)

    def lon_centers(self):
        return [self.grid.lon(self.k_west + i) for i in range(self.cols)]

    def lat_centers(self):
        return [self.grid.lat(self.j_north - i) for i in range(self.rows)]

    def lon_edges(self):
        g = self.grid
        return [float(g.lon0 + (self.k_west + i - _F(1, 2)) * g.dlon) for i in range(self.cols + 1)]

    def lat_edges(self):
        """North to south. A row at a pole is a half row: its outer edge is the pole."""
        g = self.grid
        return [max(-90.0, min(90.0, float(g.lat0 + (self.j_north - i + _F(1, 2)) * g.dlat)))
                for i in range(self.rows + 1)]

    @property
    def west(self):
        return self.lon_edges()[0]

    @property
    def east(self):
        return self.lon_edges()[-1]

    @property
    def north(self):
        return self.lat_edges()[0]

    @property
    def south(self):
        return self.lat_edges()[-1]

    def runs(self):
        """The columns in stretches that are unbroken in the source's OWN longitudes: [(first column of the
        block, number of columns)]. A block that lies across the source's seam (the 180th meridian, or
        Greenwich for a source whose longitudes run from 0 to 360) is two stretches, asked for one by one."""
        out, start = [], 0
        for i in range(1, self.cols + 1):
            if i == self.cols or self.grid.turn(self.k_west + i) != self.grid.turn(self.k_west + start):
                out.append((start, i - start))
                start = i
        return out

    def column_of(self, lon, tolerance=0.02):
        """The column of this block that holds a longitude a file gives for a cell's center, or None when
        the block does not hold it. WindError when the longitude is not a cell center of the source."""
        g = self.grid
        k = (float(lon) - float(g.lon0)) / float(g.dlon)
        if abs(k - round(k)) > tolerance:
            raise WindError(OFF_CELLS)
        i = int(round(k)) - self.k_west
        if g.around:
            i %= g.period
        return i if 0 <= i < self.cols else None

    def row_of(self, lat, tolerance=0.02):
        g = self.grid
        j = (float(lat) - float(g.lat0)) / float(g.dlat)
        if abs(j - round(j)) > tolerance:
            raise WindError(OFF_CELLS)
        i = self.j_north - int(round(j))
        return i if 0 <= i < self.rows else None


OFF_CELLS = ("The file that came is not on the cells this tool knows for the source: the provider may have "
             "changed its grid. Nothing was written. Please report this, with the source and the dates.")


# ---------------------------------------------------------------------------
#  the sources
# ---------------------------------------------------------------------------
class Source(object):
    """One source of the tool. ``steady`` says, time step by time step, whether the source truly gives both
    a mean speed and a mean vector, so that a steadiness can be written."""

    def __init__(self, **facts):
        self.__dict__.update(facts)

    def reason(self, time_step):
        """None where the source has the time step, else why not."""
        if time_step in self.steps:
            return None
        if time_step == STEP_3DAY:
            return ("{} has no 3-day time step: that step is NOAA's own 3-day composite of a satellite's "
                    "passes, which only the three satellites have.".format(self.name))
        return "{} is not offered by the {}.".format(self.name, time_step.lower())


SAT_GAPS = ("A satellite passes over a place once or twice in a day at the most, and not every place every "
            "day: a cell it did not measure in a time step has no value.")
SAT_KIND = ("Measurements by a microwave scatterometer, a radar on a satellite that is designed to measure "
            "the wind at the surface of the ocean (NOAA's description). " + SAT_GAPS)
SAT_DIRECTION = ("NOAA gives the eastward and the northward wind as the satellite measured them; this tool "
                 "works the direction out from them.")
SAT_STEADY = ("Written, from NOAA's mean of the measured speeds and its mean vector. A day holds one or two "
              "passes of a place, so a day's steadiness is near 1 almost everywhere and says little; a "
              "month's says more.")
UTC_DAYS_SAT = ("Days of UTC: NOAA's composite of the satellite's passes in a day, which NOAA stamps at 12:00 "
                "UTC of the date.")
PFEG_LICENCE = ("NOAA's own words in each dataset: the data may be used and redistributed for free, and they "
                "are not intended for legal use, since they may contain inaccuracies.")
# How NOAA's own words on the use of a dataset open, as they were read in December 2026, in small letters:
# the words that a source's ``terms`` put plainly. NOAA's words are read again at every run (erddap_info) and
# written to the file as they came. When they no longer open so, ``terms`` is not given as NOAA's
# (``terms_of``): until 29 December 2026 the sentence was written whatever NOAA said.
KNOWN_LICENCE = {
    "ERDDAP_PFEG": "the data may be used and redistributed for free but is not intended for legal use",
    "ERDDAP_NOAA": "these data are publically available for use with citation of this data source",
}
CHANGED_LICENCE = ("NOAA's words on the use of this dataset are not the ones this tool knows: they have changed "
                   "since the tool was written, or NOAA's server did not send them. What NOAA sent on the day "
                   "of the run is in the file, in the attributes whose names begin with noaa_dataset_ and end "
                   "with _license. Read them, or the dataset's own page, before the data are used.")


def terms_of(source, infos):
    """(the words on the use of the data, True when NOAA's own words are no longer the ones this tool
    knows). ``infos`` is what NOAA's datasets said of themselves in this run (erddap_info); a source whose
    words are not read at a run has its ``terms``, which say when they were read."""
    known = KNOWN_LICENCE.get(getattr(source, "server", None))
    if not known or not infos:
        return source.terms, False
    for info in infos:
        if not " ".join(str(info.get("license") or "").lower().split()).startswith(known):
            return CHANGED_LICENCE, True
    return source.terms, False

POWER = Source(
    key="power", name="NASA POWER", label="NASA POWER (global, 1981 to now)", family="power",
    provider="NASA Langley Research Center, the POWER project", whose="NASA POWER's store",
    grid=Grid(_F(5, 8), _F(1, 2), 0, 0, j_lo=-180, j_hi=180),
    first=datetime.date(1981, 1, 1), last=None, historic=False, steps=(STEP_DAILY, STEP_MONTHLY),
    steady={STEP_DAILY: True, STEP_MONTHLY: True},
    coverage="The whole globe, land and ocean.",
    cells="0.5 degree of latitude by 0.625 degree of longitude (roughly 50 km).",
    period="1 January 1981 to a few days before today (three days, when it was looked at in December 2026).",
    kind="A reanalysis (NASA's MERRA-2): a weather model's reconstruction of the past, steered by "
         "observations. Its values are not measurements. The newest days, which NASA POWER does not have from "
         "MERRA-2 yet (about the last month), are from another model of NASA's, GEOS-IT: the file says which "
         "days those are.",
    direction="NASA POWER gives the eastward and the northward wind themselves; this tool works the "
              "direction out from them.",
    steadiness="Written, by the day and by the month: NASA POWER gives both the mean speed and the mean "
               "eastward and northward wind.",
    days="Days of local solar time as NASA POWER defines it (its LST time standard, the default of its "
         "daily service, and the one of the data this tool reads): by bands of longitude 15 degrees wide, with "
         "solar noon at the middle of each band.",
    asked="Read from NASA POWER's own data store in Amazon S3, which NASA's pages recommend for reading its "
          "data directly, and not asked of its web service. The store is in objects: each holds one of three "
          "variables (eastward wind, northward wind, speed) for a block of 15 by 15 cells and about 16 years "
          "of days, or for 30 by 30 cells and every month (as the store was arranged in December 2026). A run "
          "reads the objects that hold the study area, four at a time, and takes its dates from them. Where "
          "the dates are no more than half of the days (or months) an object holds, it fetches only the parts "
          "of the object that hold them, in two requests for each object: an object of days is packed in "
          "parts of about 146 days, and its first bytes say where each part is. Otherwise it fetches the "
          "whole object in one request (an object of days is about 1.5 MB). Either way it downloads more than "
          "it writes, and the number of requests follows from the size of the study area far more than from "
          "the dates.",
    fewer="A smaller study area would take fewer requests. The dates matter little: one object holds many "
          "years, and takes two requests where it is read in part and one where it is read whole.",
    pace="four at a time", asked_of="NASA POWER's data store", max_requests=STORE_MAX_REQUESTS,
    empty="", outside="",
    institution="NASA Langley Research Center (LaRC), Prediction Of Worldwide Energy Resources (POWER) project",
    # The store's own citation file (CITATION.cff, read 29 December 2026) asks that the data be cited from what
    # the file holds: the title, the three authors, version 10.0.0, released 1 January 2025, and the address.
    citation="NASA Prediction of Worldwide Energy Resources (POWER) Project, P. Stackhouse Jr. and F. Patadia. "
             "2025. NASA POWER Data v10 (version 10.0.0). NASA Langley Research Center. " + SITE_POWER
             + " (Wind at 10 m: its parameters U10M, V10M and WS10M.)",
    terms="NASA POWER's data store carries the Creative Commons Attribution 4.0 International licence (CC BY "
          "4.0) as its licence file, and a citation file that asks for the data to be cited as NASA POWER Data "
          "v10 (both read 29 December 2026). See NASA POWER's site for how it asks to be acknowledged.",
    links=[("NASA POWER", SITE_POWER), ("What its days are (the page of its daily service)", DOCS_POWER),
           ("Its data in Amazon Web Services", DOCS_POWER_AWS)])

GRIDMET = Source(
    key="gridmet", name="gridMET", label="gridMET (conterminous US, 1979 to now)", family="gridmet",
    provider="the Climatology Lab (climatologylab.org)", whose="gridMET's server",
    # centers at (k + 0.6) / 24 degrees: 49.4 N is row 1185, 124.7667 W is column -2995 (585 by 1,386 cells)
    grid=Grid(_F(1, 24), _F(1, 24), _F(3, 5) / 24, _F(3, 5) / 24, j_lo=601, j_hi=1185, k_lo=-2995, k_hi=-1610),
    first=datetime.date(1979, 1, 1), last=None, historic=False, steps=(STEP_DAILY, STEP_MONTHLY),
    steady={STEP_DAILY: False, STEP_MONTHLY: True},
    coverage="The conterminous United States (the lower 48 states), land only.",
    cells="1/24 degree (about 4 km).",
    period="1 January 1979 to about two days before today. The newest values are provisional.",
    changes="gridMET's files say that its newest days are provisional or early, and subject to change with "
            "its later updates. They do not say which days those are.",
    kind="Not measurements: gridMET's own page says its wind is interpolated from a weather model with "
         "cells of 32 km (NARR/NLDAS-2), which is too coarse to capture the influence of terrain on the wind "
         "at finer scales. The cells are finer than what the wind in them knows.",
    direction="gridMET gives one mean speed and one mean direction for a day, and no components. This tool "
              "works the eastward and northward wind out from the two (u = -speed x sin(direction), "
              "v = -speed x cos(direction)), and says so in the file. gridMET's file calls the direction "
              "degrees clockwise from north without saying whether the wind comes from it or goes toward "
              "it; this tool reads it as the direction the wind comes FROM.",
    steadiness="Not written by the day: a day has one speed and one direction. Written by the month, where "
               "it measures how the direction changed from day to day only.",
    days="gridMET's own days, which end at about midnight Mountain Standard Time (0700 UTC of the next "
         "calendar day) over all of its area.",
    asked="Two requests (speed, direction) for each span of days; a long span of a large area is asked for "
          "in several parts.",
    empty="gridMET has values on the land of the conterminous United States only.",
    outside="The study area lies outside gridMET's cells, which cover the conterminous United States "
            "(24.9 to 49.4 degrees north, 124.8 to 67.0 degrees west).",
    institution="The Climatology Lab (gridMET), climatologylab.org",
    citation="Abatzoglou, J. T. 2013. Development of gridded surface meteorological data for ecological "
             "applications and modelling. International Journal of Climatology 33: 121-131. "
             "https://doi.org/10.1002/joc.3413",
    terms="gridMET's own page carries a CC0 public domain dedication: it says that its author has waived all "
          "copyright and related rights to gridMET, to the extent possible under law (read 29 December 2026). "
          "gridMET's files give the citation of Abatzoglou (2013).",
    links=[("gridMET", SITE_GRIDMET)])

BLENDED = Source(
    key="blended", name="NOAA Blended Sea Winds", label="NOAA Blended Sea Winds (ocean, 1987 to now)",
    family="erddap", provider="NOAA National Centers for Environmental Information, through NOAA CoastWatch",
    whose="NOAA's server", server="ERDDAP_NOAA",
    grid=Grid(_F(1, 4), _F(1, 4), 0, 0, j_lo=-359, j_hi=359, lon_start=0),
    first=datetime.date(1987, 7, 9), last=None, historic=False, steps=(STEP_DAILY, STEP_MONTHLY),
    steady={STEP_DAILY: False, STEP_MONTHLY: False},
    sets={STEP_DAILY: [("noaacwBlendedWindsDaily", {"u_wind": "u", "v_wind": "v", "windspeed": "s"})],
          STEP_MONTHLY: [("noaacwBlendedWindsMonthly", {"u_wind": "u", "v_wind": "v", "windspeed": "s"})]},
    height_name="zlev", lat_rising=True, stamp_hour=0,
    coverage="The oceans of the whole globe. No values on land.",
    cells="0.25 degree.",
    period="9 July 1987 to about a month before today (NOAA's science-quality series, version 2).",
    kind="A blend: NOAA makes the grid from the wind speeds that many satellites measured, by objective "
         "analysis (NOAA's words), so a cell has a value also where no satellite passed that day. In the days "
         "looked at for this tool, every cell at sea had a value every day.",
    direction="NOAA's file says the DIRECTION is from the ERA5 reanalysis, a weather model, not from the "
              "satellites: only the speed is measured. This tool works the direction out from NOAA's "
              "eastward and northward wind.",
    steadiness="Not written: the speed is from satellites and the direction from a weather model, and the "
               "two do not agree cell by cell (the mean speed of a day was seen below the length of the "
               "day's mean vector).",
    days="NOAA's own daily mean, which NOAA stamps at 00:00 UTC of the date.",
    asked="One request for each span of time steps; a long span of a large area is asked for in several "
          "parts, and a study area that lies across the Greenwich meridian in two.",
    empty="The Blended Sea Winds have values at sea only.", outside="",
    institution="NOAA National Centers for Environmental Information (NCEI), through NOAA CoastWatch",
    citation="NOAA NCEI Blended Sea Winds, version 2 (science quality), from NOAA CoastWatch, " + PAGE_BLENDED,
    terms="NOAA's own words in the dataset: the data are publicly available for use with citation of the "
          "data source.",
    links=[("NOAA's page for the Blended Sea Winds", PAGE_BLENDED)])

METOP_C = Source(
    key="metop-c", name="ASCAT Metop-C", label="ASCAT Metop-C (ocean, 2021 to now)", family="erddap",
    provider="NOAA CoastWatch, West Coast Node", whose="NOAA's server", server="ERDDAP_PFEG",
    # centers at 1/6 + k/3 degrees: 540 rows from 89.8333 S, 1,080 columns from 179.8333 W
    grid=Grid(_F(1, 3), _F(1, 3), _F(1, 6), _F(1, 6), j_lo=-270, j_hi=269, lon_start=-180),
    first=datetime.date(2021, 9, 3), last=None, historic=False, steps=(STEP_DAILY, STEP_3DAY, STEP_MONTHLY),
    steady={STEP_DAILY: True, STEP_3DAY: True, STEP_MONTHLY: True},
    sets={STEP_DAILY: [("erdQCwindproducts1day", {"wind_u": "u", "wind_v": "v", "wind_speed": "s"})],
          STEP_3DAY: [("erdQCwindproducts3day", {"wind_u": "u", "wind_v": "v", "wind_speed": "s"})],
          STEP_MONTHLY: [("erdQCwindproductsMonthly", {"wind_u": "u", "wind_v": "v", "wind_speed": "s"})]},
    height_name="altitude", lat_rising=False, stamp_hour=12,
    coverage="The oceans of the whole globe. No values on land.",
    cells="One third of a degree. (NOAA's title for the dataset says 0.25 degree; the cells of its files are "
          "a third of a degree.)",
    period="3 September 2021 to about a day before today (one day, when it was looked at in December 2026).",
    kind=SAT_KIND + " The radar is the ASCAT instrument on EUMETSAT's satellite Metop-C.",
    direction=SAT_DIRECTION, steadiness=SAT_STEADY, days=UTC_DAYS_SAT,
    asked="One request for each span of time steps; a study area that lies across the 180th meridian is "
          "asked for in two.",
    empty="A satellite's wind has values at sea only, and only where the satellite passed.", outside="",
    institution="NOAA CoastWatch, West Coast Node (NOAA NMFS SWFSC ERD)",
    citation="ASCAT Metop-C wind composites, NOAA CoastWatch West Coast Node, " + PAGE_ASCAT,
    terms=PFEG_LICENCE, links=[("NOAA's page for the ASCAT winds", PAGE_ASCAT)])

_TWO_SETS = "Two requests (the wind, and its mean speed) for each span of time steps; a study area that " \
            "lies across the Greenwich meridian is asked for in two parts."

METOP_A = Source(
    key="metop-a", name="ASCAT Metop-A", label="ASCAT Metop-A (ocean, 2009 to 2021, historic)",
    family="erddap", provider="NOAA CoastWatch, West Coast Node", whose="NOAA's server", server="ERDDAP_PFEG",
    grid=Grid(_F(1, 4), _F(1, 4), 0, 0, j_lo=-300, j_hi=300, lon_start=0),
    first=datetime.date(2009, 10, 3), last=datetime.date(2022, 10, 24), historic=True,
    steps=(STEP_DAILY, STEP_3DAY, STEP_MONTHLY),
    steady={STEP_DAILY: True, STEP_3DAY: True, STEP_MONTHLY: True},
    sets={STEP_DAILY: [("erdQAwind1day", {"x_wind": "u", "y_wind": "v"}), ("erdQAdivmod1day", {"mod": "s"})],
          STEP_3DAY: [("erdQAwind3day", {"x_wind": "u", "y_wind": "v"}), ("erdQAdivmod3day", {"mod": "s"})],
          STEP_MONTHLY: [("erdQAwindmday", {"x_wind": "u", "y_wind": "v"}),
                         ("erdQAdivmodmday", {"mod": "s"})]},
    height_name="altitude", lat_rising=True, stamp_hour=12,
    coverage="The oceans from 75 degrees south to 75 degrees north. No values on land.",
    cells="0.25 degree.",
    period="3 October 2009 to November 2021, when the satellite was taken out of service (NOAA's page). "
           "HISTORIC: no newer values will come. NOAA's server lists the dataset to October 2022.",
    kind=SAT_KIND + " The radar is the ASCAT instrument on EUMETSAT's satellite Metop-A.",
    direction=SAT_DIRECTION, steadiness=SAT_STEADY, days=UTC_DAYS_SAT, asked=_TWO_SETS,
    empty="A satellite's wind has values at sea only, and only where the satellite passed.",
    outside="The study area lies outside the latitudes ASCAT Metop-A is given for here, 75 degrees south to "
            "75 degrees north.",
    institution="NOAA CoastWatch, West Coast Node (NOAA NMFS SWFSC ERD)",
    citation="ASCAT Metop-A wind composites, NOAA CoastWatch West Coast Node, " + PAGE_ASCAT,
    terms=PFEG_LICENCE, links=[("NOAA's page for the ASCAT winds", PAGE_ASCAT)])

QUIKSCAT = Source(
    key="quikscat", name="QuikSCAT", label="QuikSCAT (ocean, 1999 to 2009, historic)", family="erddap",
    provider="NOAA CoastWatch, West Coast Node", whose="NOAA's server", server="ERDDAP_PFEG",
    grid=Grid(_F(1, 8), _F(1, 8), 0, 0, j_lo=-600, j_hi=600, lon_start=0),
    first=datetime.date(1999, 7, 21), last=datetime.date(2009, 11, 21), historic=True,
    steps=(STEP_DAILY, STEP_3DAY, STEP_MONTHLY),
    steady={STEP_DAILY: True, STEP_3DAY: True, STEP_MONTHLY: True},
    sets={STEP_DAILY: [("erdQSwind1day", {"x_wind": "u", "y_wind": "v"}), ("erdQSdivmod1day", {"mod": "s"})],
          STEP_3DAY: [("erdQSwind3day", {"x_wind": "u", "y_wind": "v"}), ("erdQSdivmod3day", {"mod": "s"})],
          STEP_MONTHLY: [("erdQSwindmday", {"x_wind": "u", "y_wind": "v"}),
                         ("erdQSdivmodmday", {"mod": "s"})]},
    height_name="altitude", lat_rising=True, stamp_hour=12,
    coverage="The oceans from 75 degrees south to 75 degrees north. No values on land.",
    cells="0.125 degree.",
    period="21 July 1999 to 21 November 2009, the whole of NOAA's dataset. HISTORIC: the dataset is "
           "closed, and no newer values will come.",
    kind=SAT_KIND + " The radar is the SeaWinds instrument on NASA's satellite QuikSCAT.",
    direction=SAT_DIRECTION, steadiness=SAT_STEADY, days=UTC_DAYS_SAT, asked=_TWO_SETS,
    empty="A satellite's wind has values at sea only, and only where the satellite passed.",
    outside="The study area lies outside the latitudes QuikSCAT is given for here, 75 degrees south to 75 "
            "degrees north.",
    institution="NOAA CoastWatch, West Coast Node (NOAA NMFS SWFSC ERD)",
    citation="Wind, QuikSCAT SeaWinds, 0.125 degree, Global, Science Quality, 1999-2009 (NOAA's title for "
             "the dataset), NOAA NMFS SWFSC ERD and NOAA CoastWatch: the datasets erdQSwind and erdQSdivmod of "
             "the ERDDAP server at coastwatch.pfeg.noaa.gov",
    # No page to link to: the two addresses NOAA's dataset names (its own page for the dataset, and NASA
    # JPL's winds site) did not answer on 29 December 2026, and a link that leads nowhere is not offered.
    terms=PFEG_LICENCE, links=[])

SOURCES = [POWER, GRIDMET, BLENDED, METOP_C, METOP_A, QUIKSCAT]
for _s in SOURCES:
    # how fast a source is asked, and what makes a run of it smaller (the window says both)
    _s.__dict__.setdefault("pace", "one request at a time")
    # the limit on the requests of a run that the source opens with (build, with max_requests not given)
    _s.__dict__.setdefault("max_requests", DEFAULT_MAX_REQUESTS)
    _s.__dict__.setdefault("asked_of", "the server of " + _s.name)
    _s.__dict__.setdefault("fewer", "A shorter span of dates, the monthly time step or a smaller study area would "
                                    "take fewer requests.")
LABELS = [s.label for s in SOURCES]
BY_LABEL = {s.label: s for s in SOURCES}
DEFAULT_SOURCE = POWER.label


def source_from(choice):
    """The source named by its label, its name or its key (in any case); NASA POWER when none is named."""
    if isinstance(choice, Source):
        return choice
    text = str(choice or "").strip().strip("'\"")
    if not text:
        return POWER
    low = text.lower()
    for s in SOURCES:
        if low in (s.label.lower(), s.name.lower(), s.key):
            return s
    raise WindError("'{}' is not a source of this tool. The sources are: {}.".format(text, "; ".join(LABELS)))


def server_of(source):
    """The address of an ERDDAP source's server, as it stands now (a test points the constants elsewhere)."""
    return globals()[source.server].rstrip("/")


def dataset_page(source, dataset):
    return "{}/griddap/{}.html".format(server_of(source), dataset)


# ---------------------------------------------------------------------------
#  the variables, and what each is in each source
# ---------------------------------------------------------------------------
class Variable(object):
    def __init__(self, code, label, units, long_name, standard_name, note, method=None):
        self.code, self.label, self.units, self.long_name = code, label, units, long_name
        self.standard_name, self.note, self.method = standard_name, note, method


EAST, NORTH = "Positive where the air moves toward the east. ", "Positive where the air moves toward the north. "
STEADY_IS = ("The length of the mean eastward and northward wind divided by the mean wind speed: 1 where the "
             "wind came from one direction throughout, near 0 where it came from all directions alike.")
GRIDMET_FROM = ("gridMET's file gives the direction as degrees clockwise from north and does not say whether "
                "the wind comes from it or goes toward it. This tool reads it as the direction the wind comes "
                "FROM, the convention of meteorology; at one place in Kansas over 31 days it lay a median of "
                "17 degrees from NASA POWER's direction the wind comes from (4 December 2026).")
GRIDMET_VECTOR = ("Worked out by this tool from gridMET's mean wind speed and mean wind direction of the day "
                  "(u = -speed x sin(direction), v = -speed x cos(direction)): gridMET itself holds no "
                  "components. The vector therefore has the length of the day's mean SPEED. The mean of the "
                  "wind's own components over a day is shorter than that wherever the wind turned during "
                  "the day, and gridMET does not hold it.")


def variables_for(source, time_step):
    """The variables a file of this source and time step holds, each with what it is there."""
    s, of = source, STEP_WORDS[time_step]
    if s.family == "power":
        made = "NASA POWER's own mean of the {} (its parameter {{}}).".format(of)
        notes = {"u": EAST + made.format("U10M"), "v": NORTH + made.format("V10M"),
                 "ws": "NASA POWER's own mean wind speed of the {} (its parameter WS10M).".format(of),
                 "wd": "The direction of NASA POWER's mean eastward and northward wind of the {}, worked out by "
                       "this tool. ".format(of) + WIND_NOTE,
                 "steady": STEADY_IS + " From NASA POWER's own mean vector and mean speed of the {}.".format(of)}
    elif s.family == "gridmet" and time_step == STEP_DAILY:
        notes = {"u": EAST + GRIDMET_VECTOR, "v": NORTH + GRIDMET_VECTOR,
                 "ws": "gridMET's own mean wind speed of the day.",
                 "wd": "gridMET's own mean wind direction of the day. " + GRIDMET_FROM + " " + WIND_NOTE}
    elif s.family == "gridmet":
        month = ("The mean, over the days of the month, of the component this tool worked out for each day "
                 "from gridMET's mean wind speed and mean wind direction of that day (u = -speed x "
                 "sin(direction), v = -speed x cos(direction)): gridMET itself holds no components. A month "
                 "has a value only where every one of its days has.")
        notes = {"u": EAST + month, "v": NORTH + month,
                 "ws": "The mean of gridMET's mean wind speeds of the days of the month, worked out by this "
                       "tool. A month has a value only where every one of its days has.",
                 "wd": "The direction of the month's mean eastward and northward wind (see u10 and v10). "
                       + GRIDMET_FROM + " " + WIND_NOTE,
                 "steady": STEADY_IS + " Here it measures how the wind changed FROM DAY TO DAY only: gridMET "
                           "holds one speed and one direction for a day, so the turning of the wind within "
                           "a day is not in it, and the number is higher than a steadiness worked out from "
                           "hourly winds would be."}
    elif s.key == "blended":
        made = "NOAA's own mean of the {}. NOAA's file says the direction of the wind is from the ERA5 " \
               "reanalysis (a weather model), and the speed from satellites.".format(of)
        notes = {"u": EAST + made, "v": NORTH + made,
                 "ws": "NOAA's own mean wind speed of the {}, blended from the speeds that satellites "
                       "measured.".format(of),
                 "wd": "The direction of NOAA's mean eastward and northward wind of the {}, worked out by this "
                       "tool. That wind's direction is from the ERA5 reanalysis, not from the satellites. "
                       .format(of) + WIND_NOTE}
    else:
        made = "NOAA's composite (the mean) of what the satellite measured in the {}.".format(of)
        notes = {"u": EAST + made, "v": NORTH + made,
                 "ws": "NOAA's mean of the wind speeds the satellite measured in the {} (NOAA calls it the "
                       "modulus).".format(of),
                 "wd": "The direction of NOAA's mean eastward and northward wind of the {}, worked out by this "
                       "tool. ".format(of) + WIND_NOTE,
                 "steady": STEADY_IS + " Among the satellite's passes in the {}{}".format(
                     of, ": a day holds one or two passes of a place, so the number is near 1 almost "
                     "everywhere and says little." if time_step == STEP_DAILY else ".")}
    out = [
        Variable(CODES["u"], "Eastward wind at 10 m", "m s-1", "eastward component of the wind at 10 m above "
                 "the surface", "eastward_wind", notes["u"], "mean"),
        Variable(CODES["v"], "Northward wind at 10 m", "m s-1", "northward component of the wind at 10 m above "
                 "the surface", "northward_wind", notes["v"], "mean"),
        Variable(CODES["ws"], "Wind speed at 10 m", "m s-1", "wind speed at 10 m above the surface",
                 "wind_speed", notes["ws"], "mean"),
        Variable(CODES["wd"], "Wind direction at 10 m", "degree", "direction the wind comes from at 10 m above "
                 "the surface", "wind_from_direction", notes["wd"]),
    ]
    if s.steady.get(time_step):
        out.append(Variable(CODES["steady"], "Wind steadiness at 10 m", "1", "steadiness of the wind at 10 m "
                            "above the surface", None, notes["steady"]))
    return out


# This tool reads NASA POWER's monthly store for local solar time (STORE_MONTHS). NASA POWER's Frequently Asked
# Questions (its "Other" page, read on 29 December 2026) say: "POWER defaults to providing LST for Hourly and
# Daily temporal levels and provides UTC for other temporal levels." MEASURED the same day, that is not what its
# monthly web service gives: its answer for Kansas, U10M, the months of 2025 and 2026 (460 values) equals this
# store in every value, and the monthly store for UTC in 71 of the 460 (differences up to 0.06 m/s). So the
# months of this tool are the ones the web service gives as well.
POWER_MONTHS = (" The months are months of local solar time, as NASA POWER's days are: of its two sets of "
                "monthly values, this tool reads the one for local solar time, not the one for UTC.")


def time_note(source, time_step):
    """What a time step of the file is."""
    s = source
    if time_step == STEP_3DAY:
        return ("Each time step is three days of UTC, named by its first day: NOAA's own composite of the "
                "satellite's passes in those three days, which NOAA stamps at 12:00 UTC of the middle day. NOAA "
                "makes such a composite for every day; this file holds every third, so that no pass is in two "
                "time steps. The variable time_bnds holds the span of each step.")
    if time_step == STEP_MONTHLY:
        if s.family == "gridmet":
            return ("Each time step is one calendar month, named by its first day, worked out by this tool "
                    "from gridMET's days. " + s.days + " The variable time_bnds holds the span of each step.")
        return ("Each time step is one calendar month, named by its first day: {} own monthly {}.{} The "
                "variable time_bnds holds the span of each step.".format(
                    "NASA POWER's" if s.family == "power" else "NOAA's",
                    "mean" if s.key in ("power", "blended") else "composite of the satellite's passes",
                    POWER_MONTHS if s.family == "power" else ""))
    return "Each time step is one day, named by its date. {} The variable time_bnds holds the span of each " \
           "step.".format(s.days)


def bounds_note(source, time_step):
    if time_step == STEP_3DAY:
        return "Each pair is the first of the three days and the day after the third, in UTC."
    if time_step == STEP_MONTHLY:
        return "Each pair is the first day of the month and the first day of the next month."
    return ("Each pair is the day's date and the next date. The moments at which the source's day begins and "
            "ends are in the comment of the variable time.")


# ---------------------------------------------------------------------------
#  the catalog the window reads
# ---------------------------------------------------------------------------
def catalog():
    """What the tool offers, as plain data. The add-in's Gridded Wind Data window reads it from the file
    gridded_wind_sources.json beside this one (see ``write_catalog``), so that the window says of each source
    what the engine says and nothing else."""
    sources = []
    for s in SOURCES:
        sources.append({
            "key": s.key, "name": s.name, "label": s.label, "provider": s.provider,
            "historic": bool(s.historic), "first_day": s.first.isoformat(),
            "last_day": s.last.isoformat() if s.last else "",
            "time_steps": list(s.steps),
            "coverage": s.coverage, "cells": s.cells, "period": s.period, "kind": s.kind,
            "direction": s.direction, "steadiness": s.steadiness, "days": s.days, "asked": s.asked,
            "pace": s.pace, "fewer": s.fewer, "max_requests": s.max_requests,
            "citation": s.citation, "terms": s.terms,
            "links": [{"label": a, "url": b} for a, b in s.links],
            "variables": {t: [v.code for v in variables_for(s, t)] for t in s.steps},
            # for the window: what each variable is in a file of this source and time step, what a time
            # step of such a file is, and why a time step the source does not have is not offered
            "variable_notes": {t: {v.code: v.note for v in variables_for(s, t)} for t in s.steps},
            "time_notes": {t: time_note(s, t) for t in s.steps},
            "not_offered": {t: s.reason(t) for t in TIME_STEPS if t not in s.steps},
        })
    return {
        "about": "What Gridded Wind Data offers. Written by gridded_wind.write_catalog from the engine's own "
                 "lists and read by the add-in's window: do not edit it by hand.",
        "sources": sources,
        "time_steps": list(TIME_STEPS),
        "together": POWER_TOGETHER,
        "default_source": DEFAULT_SOURCE,
        "default_time_step": STEP_DAILY,
        "default_max_gb": DEFAULT_MAX_GB,
        "default_max_requests": DEFAULT_MAX_REQUESTS,
        "most_requests": MOST_REQUESTS,
        "ask_above_requests": ASK_ABOVE,
        "ask_above_bytes": ASK_ABOVE_BYTES,
        "ask_above_seconds": ASK_ABOVE_SECONDS,
        "pause_seconds": PAUSE,
        "variables": [{"code": v.code, "label": v.label, "units": v.units}
                      for v in variables_for(POWER, STEP_DAILY)],
    }


def catalog_text():
    return json.dumps(catalog(), indent=1, sort_keys=True) + "\n"


def write_catalog(folder=None):
    """Writes gridded_wind_sources.json beside this file (or into ``folder``). Run after any change to the
    sources: python -c "import gridded_wind; gridded_wind.write_catalog()" in this folder. A test compares
    the two."""
    path = os.path.join(folder or os.path.dirname(os.path.abspath(__file__)), CATALOG_NAME)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(catalog_text())
    return path


# ---------------------------------------------------------------------------
#  the cells that hold a study area
# ---------------------------------------------------------------------------
def window_for_box(source, box, margin=1):
    """The cells of ``source`` that hold the rectangle ``box`` (west, south, east, north, in degrees), with
    ``margin`` more cells on every side. A rectangle may run across the 180th meridian: its east edge is then
    past 180 (170 to 190) or its west edge below -180, and the cells run on past 180 to the east."""
    g = source.grid
    try:
        west, south, east, north = [float(v) for v in box]
    except (TypeError, ValueError):
        raise WindError(E.BAD_BOX)
    if not (-360.0 <= west <= east <= 360.0 and east - west <= 360.0 and -90.0 <= south <= north <= 90.0):
        raise WindError(E.BAD_BOX)
    west, east = E._placed(west, east)
    tiny = 1e-9                                              # a box that ends ON a cell edge takes no cell beyond it
    dlon, dlat, lon0, lat0 = float(g.dlon), float(g.dlat), float(g.lon0), float(g.lat0)
    k0 = int(math.floor((west - lon0) / dlon + 0.5 + tiny)) - margin
    k1 = int(math.ceil((east - lon0) / dlon + 0.5 - tiny)) - 1 + margin
    j0 = int(math.floor((south - lat0) / dlat + 0.5 + tiny)) - margin
    j1 = int(math.ceil((north - lat0) / dlat + 0.5 - tiny)) - 1 + margin
    # the cells that hold a part of the rectangle itself must be cells the source has
    if j1 - margin < g.j_lo or j0 + margin > g.j_hi:
        raise WindError(source.outside or "The study area lies outside the cells of {}.".format(source.name))
    reach = False
    if g.around:
        first = g.k_first
        last = first + g.period - 1
        within = west >= -180.0 and east <= 180.0
        # A source whose cells are centered ON the 180th meridian holds the last half cell before it in the
        # column at 180 W. A rectangle that reaches into that half cell from the west takes that column in
        # by running on past the meridian, as a rectangle given with an east edge past 180 does.
        reach = within and k1 - margin > last
        if within and not reach:
            k0, k1 = max(k0, first), min(k1, last)
        elif k1 - k0 + 1 >= g.period:
            k0, k1, reach = first, last, False               # the whole circle: every column once, from 180 W
    else:
        if k1 - margin < g.k_lo or k0 + margin > g.k_hi:
            raise WindError(source.outside or "The study area lies outside the cells of {}.".format(source.name))
        k0, k1 = max(k0, g.k_lo), min(k1, g.k_hi)
    j0, j1 = max(j0, g.j_lo), min(j1, g.j_hi)
    k1, j1 = max(k1, k0), max(j1, j0)
    window = Window(g, k0, j1, k1 - k0 + 1, j1 - j0 + 1)
    window.took_meridian = bool(reach)
    return window


def cut_words(window, source):
    """A sentence for a study area that the source's cells hold only in part, or None."""
    g = source.grid
    if g.around:
        return None
    if window.k_west == g.k_lo or window.k_west + window.cols - 1 == g.k_hi \
            or window.j_north == g.j_hi or window.j_north - window.rows + 1 == g.j_lo:
        return ("The study area reaches the edge of {}'s cells: the file ends where the source "
                "ends.".format(source.name))
    return None


# ---------------------------------------------------------------------------
#  the time steps
# ---------------------------------------------------------------------------
class Step(object):
    """One time step of the output: from ``start`` to the day before ``end`` (both dates)."""

    def __init__(self, start, end, label):
        self.start, self.end, self.label = start, end, label

    @property
    def middle(self):
        """The middle day of a 3-day step."""
        return self.start + datetime.timedelta(days=1)


def as_date(value):
    try:
        return E.as_date(value)
    except E.Era5Error as e:
        raise WindError(str(e))


def _month_after(d):
    return datetime.date(d.year + (d.month == 12), d.month % 12 + 1, 1)


def plan_steps(time_step, date_from, date_to):
    """The time steps from ``date_from`` to ``date_to``, both taken in. A 3-day step is three whole days:
    the steps follow one another from the first date, and days left over at the end (one or two) are in no
    step. A monthly step is a calendar month: any day of the first and of the last month names them."""
    a, b = as_date(date_from), as_date(date_to)
    if b < a:
        raise WindError("The last date is before the first date.")
    one = datetime.timedelta(days=1)
    steps = []
    if time_step == STEP_DAILY:
        d = a
        while d <= b:
            steps.append(Step(d, d + one, d.isoformat()))
            d += one
    elif time_step == STEP_3DAY:
        d = a
        while d + 2 * one <= b:
            steps.append(Step(d, d + 3 * one, d.isoformat()))
            d += 3 * one
        if not steps:
            raise WindError("The 3-day time step needs at least three days between the first date and the "
                            "last, both counted.")
    elif time_step == STEP_MONTHLY:
        d = datetime.date(a.year, a.month, 1)
        while d <= b:
            steps.append(Step(d, _month_after(d), "{:04d}-{:02d}".format(d.year, d.month)))
            d = _month_after(d)
    else:
        raise WindError("The time step must be one of: {}.".format(", ".join(TIME_STEPS)))
    return steps


def _days(d):
    return float((d - _EPOCH).days)


# ---------------------------------------------------------------------------
#  the requests
# ---------------------------------------------------------------------------
class Ask(object):
    """One request: its address, what to call it in a message, the layout of the file that answers it
    ("erddap", "gridmet", or "zarr" for an object of NASA POWER's store, see ``Piece``) and which of the
    file's variables go where ({name in the file: "u", "v", "s" (speed) or "th" (direction)})."""

    def __init__(self, url, words, layout, names):
        self.url, self.words, self.layout, self.names = url, words, layout, dict(names)


class Chunk(object):
    """The time steps written together, and the requests that fetch them. ``keys`` are the moments of the
    block that is held in memory: dates, or (year, month) pairs. ``kind`` is "direct" where each moment is one
    time step, or "months of days" where the time steps are months worked out from the days."""

    def __init__(self, first, steps, keys, kind, needs):
        self.first, self.steps, self.keys, self.kind, self.needs = first, list(steps), list(keys), kind, needs
        self.asks = []


def _deg(x):
    """A number of degrees for an address: six decimals at the most, no exponent."""
    text = "{:.6f}".format(float(x)).rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def _span_words(steps):
    return steps[0].label if len(steps) == 1 else "{} to {}".format(steps[0].label, steps[-1].label)


def _key_of(step, time_step):
    """The moment of a source's own file that holds a time step: its date (the middle day of three), or its
    year and month."""
    if time_step == STEP_MONTHLY:
        return (step.start.year, step.start.month)
    return step.middle if time_step == STEP_3DAY else step.start


def erddap_url(source, dataset, names, t0, t1, lat_a, lat_b, lon_a, lon_b):
    """A griddap request for a .nc file: every variable with the same four ranges (time, height, latitude,
    longitude), each as (first):1:(last) in the values of the axis. The latitudes are given in the order of
    the dataset's own axis."""
    def r(a, b):
        return "[({}):1:({})]".format(a, b)

    dims = r(t0, t1) + r("10.0", "10.0") + r(_deg(lat_a), _deg(lat_b)) + r(_deg(lon_a), _deg(lon_b))
    query = ",".join(n + dims for n in names)
    return "{}/griddap/{}.nc?{}".format(server_of(source), dataset, urllib.parse.quote(query, safe="(),:.-_"))


def _plan_erddap(source, window, steps, time_step):
    g, cells = source.grid, window.rows * window.cols
    per = 3 if time_step == STEP_3DAY else 1                 # NOAA's 3-day composites come one for every day
    n = max(1, MAX_VALUES // (cells * per))
    lat_n, lat_s = window.lat_centers()[0], window.lat_centers()[-1]
    lat_a, lat_b = (lat_s, lat_n) if source.lat_rising else (lat_n, lat_s)
    chunks = []
    for i in range(0, len(steps), n):
        part = steps[i:i + n]
        keys = [_key_of(s, time_step) for s in part]
        chunk = Chunk(i, part, keys, "direct", ["u", "v", "s"])
        if time_step == STEP_MONTHLY:
            # NOAA stamps a month near its middle (the 15th or the 16th): the 16th finds it
            t0 = "{:04d}-{:02d}-16T00:00:00Z".format(*keys[0])
            t1 = "{:04d}-{:02d}-16T00:00:00Z".format(*keys[-1])
        else:
            t0 = "{}T{:02d}:00:00Z".format(keys[0].isoformat(), source.stamp_hour)
            t1 = "{}T{:02d}:00:00Z".format(keys[-1].isoformat(), source.stamp_hour)
        for start, count in window.runs():
            lon_a = g.own_lon(window.k_west + start)
            lon_b = g.own_lon(window.k_west + start + count - 1)
            for dataset, names in source.sets[time_step]:
                words = "{}, {}{}".format(
                    _span_words(part), "the mean speed" if list(names.values()) == ["s"] else "the wind",
                    "" if len(window.runs()) == 1 else ", {} part".format("west" if start == 0 else "east"))
                chunk.asks.append(Ask(erddap_url(source, dataset, list(names), t0, t1, lat_a, lat_b, lon_a,
                                                 lon_b), words, "erddap", names))
        chunks.append(chunk)
    return chunks


# ---------------------------------------------------------------------------
#  NASA POWER: its data store in Amazon S3
# ---------------------------------------------------------------------------
# NASA POWER keeps its data in a public store in Amazon S3 (Zarr, version 2). Its page on that store
# (DOCS_POWER_AWS, read on 29 December 2026) says that its web service has rate, data transfer and timeout
# limits, that reading the data in AWS directly is the way past them, and that the Zarr store is what the POWER
# team recommends for direct access. Until that day this tool asked the web service, which takes one parameter, a
# box of at most 10 degrees a side and at most 366 days a request: the whole daily record of the conterminous
# United States was 2,430 requests and about two hours. Jeff Jenness had the store tried on the conterminous
# United States for 2025 by the day: 96 objects, 143 MB and 9 seconds with eight at a time, and every one of
# 4,830 values compared with the web service's answers was the same. So the store is read, and the service is not.
#
# WHAT WAS READ OF THE STORE that day (the figures are in the memory note wind-data-sources-research):
#   <store>/last_available.json                 the last day each of NASA POWER's sets of data holds
#   <store>/<set>.zarr/.zmetadata               how a set is arranged, as one JSON document
#   <store>/<set>.zarr/time/0, lat/0, lon/0     its axes, one object each
#   <store>/<set>.zarr/U10M/<t>.<y>.<x>         one object of one variable: part t of the time axis, for the
#                                               block of cells y (from the south) and x (from 180 W)
# An object is packed with Blosc, and names its own length and that of what it unpacks to in its first 16
# bytes. A value is kept as (value - 1000) x 100 in a 4-byte float (Zarr's filter "fixedscaleoffset"); turned
# back and rounded to the two decimals that scale stands for, it is the value the web service gives. A cell
# without a value is NaN. An object that is not in the store is, by Zarr's rule, all "no value".
# After those 16 bytes comes a table of where each of the object's blocks starts (41 blocks of 131,072 unpacked
# bytes, about 146 days, in an object of days; 17 in the object of months that was looked at), and each block
# unpacks on its own. The store answers a request for a range of an object's bytes (HTTP 206, with the object's
# length in Content-Range and its ETag), one range to a request, and honours If-Match: tried on 29 December 2026
# with two requests, and on the 97 objects that were on disk, of which 970 parts unpacked to the bytes of the
# whole. That is what POWER_PART and ``fetch_piece`` go by.
# The sets read here are those of local solar time ("lst"), as the web service's days were; there are others
# for UTC, and others arranged for a whole day of the globe in one object ("spatial"), which this tool does not
# read.
POWER_NAMES = [("U10M", "u", "the eastward wind"), ("V10M", "v", "the northward wind"),
               ("WS10M", "s", "the speed")]
POWER_TOGETHER = 4                       # objects fetched at the same time
TOGETHER_WORDS = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight"}
# A look at a request, which asks nobody anything, cannot know where MERRA-2 ends today. It counts every day in
# the MERRA-2 set, and the days of the last POWER_RECENT days in the GEOS-IT set as well: "at the most". (On 29
# December 2026 MERRA-2 ended 29 days back.)
POWER_RECENT = 120
ZARR_VALUES = 8000000                    # values of one variable that a run holds in memory at a time
MAX_OBJECT = 256 * 1024 ** 2             # bytes one object may unpack to: a store with larger ones is not read
# AN OBJECT READ IN PART (Jeff, 29 December 2026). An object is packed with Blosc in blocks, each of which unpacks
# on its own, and begins with a table of where each block starts. Where a run needs no more than POWER_PART of
# the moments an object holds, it asks for the first POWER_HEAD bytes (the header and the table), and then for
# the blocks that hold its moments: two requests for the object in place of one, and a small part of its bytes
# (a run of September 2026 on 44 by 32 cells: 77 requests and 1.39 MB in place of 41 requests and 51.2 MB,
# worked out from the objects of the real store on 29 December 2026). The blocks go to the same decoder as a
# whole object, under a header written for them (``part_plan``). An object that is not packed as this tool
# knows, or that changed between the two requests, is read whole (``fetch_piece``).
POWER_PART = 0.5
POWER_HEAD = 2048                        # bytes: the header (16) and the table (4 for each block; 41 blocks seen)
POWER_BLOCK = 131072                     # bytes a block unpacks to, as the store was packed on 29 December 2026:
#                                          a look, which asks nobody, counts the bytes of a run by it


class Store(object):
    """One of NASA POWER's sets of data in its store, as it was arranged when it was read on 29 December 2026:
    ``first`` is the moment of the first place of its time axis (a date, or a year and a month), ``length`` the
    number of places, ``chunks`` how many places of time, rows and columns one object holds, ``size`` about
    how many bytes an object is, and ``look`` about how many bytes the set's own account of itself is (its
    .zmetadata and its three axes), which every run reads first. A look at a request counts by these. A run
    reads the arrangement from the store itself (``read_store``) and goes by what it finds there."""

    def __init__(self, key, path, model, monthly, first, length, chunks, size, look):
        self.key, self.path, self.model, self.monthly = key, path, model, monthly
        self.first, self.length, self.chunks, self.size = first, length, tuple(chunks), size
        self.look = look


STORE_MERRA2 = Store("merra2", "merra2/temporal/power_merra2_daily_temporal_lst.zarr", "MERRA-2", False,
                     datetime.date(1980, 12, 31), 17898, (5844, 15, 15), 1500000, 65000)
STORE_GEOSIT = Store("geosit", "geosit/temporal/power_geosit_daily_temporal_lst.zarr", "GEOS-IT", False,
                     datetime.date(2019, 12, 31), 3654, (1473, 15, 15), 310000, 63000)
STORE_MONTHS = Store("months", "merra2/temporal/power_merra2_monthly_temporal_lst.zarr", "MERRA-2", True,
                     (1981, 1), 588, (588, 30, 30), 600000, 386000)
STORES = [STORE_MERRA2, STORE_GEOSIT, STORE_MONTHS]
POWER_NEWEST = 5000          # about the bytes of the store's list of the newest days it holds

LAYOUT_CHANGED = ("NASA POWER's data store is not arranged as this tool knows it ({}): NASA may have changed it "
                  "since the tool was written. Nothing was written. Please report this, with the source and the "
                  "dates.")
STORE_GONE = ("NASA POWER's data were not found where this tool looks for them in Amazon S3 ({}, HTTP {}): NASA "
              "may have moved or renamed them. Nothing was written. Please report this.")
NO_NUMCODECS = ("NASA POWER's data are packed in a form that this tool unpacks with numcodecs, a part of ArcGIS "
                "Pro's Python, and it was not found in the Python this tool runs in. Nothing was asked for, and "
                "nothing was written. The other sources of this tool do not need it.")
BAD_NEWEST = ("NASA POWER's list of the newest days it holds (last_available.json) is not in the form this tool "
              "reads. Nothing was written. Please report this.")


class Layout(object):
    """Where the moments and the cells of a set are in its objects: ``index`` gives the place of a moment (a
    date, or a year and a month) on the time axis, ``chunks`` how many places of time, rows and columns one
    object holds, ``sep`` what stands between the three numbers of an object's name, and ``arrays`` what the
    store says of each of its arrays (see ``_array``; empty for an arrangement that was not read from the
    store, by which nothing is unpacked)."""

    def __init__(self, store, chunks, index, sep=".", arrays=None):
        self.store, self.chunks, self.index, self.sep = store, tuple(int(n) for n in chunks), index, sep
        self.arrays = arrays or {}


_KNOWN = {}


def known_layout(store):
    """The arrangement of a set as it was read on 29 December 2026, for a look that asks nobody anything."""
    if store.key not in _KNOWN:
        if store.monthly:
            y, m = store.first
            index = {(y + (m - 1 + i) // 12, (m - 1 + i) % 12 + 1): i for i in range(store.length)}
        else:
            index = {store.first + datetime.timedelta(days=i): i for i in range(store.length)}
        _KNOWN[store.key] = Layout(store, store.chunks, index)
    return _KNOWN[store.key]


class Piece(Ask):
    """One object of NASA POWER's store: variable ``name`` of the set ``arranged`` (a Layout), part ``at`` (of
    the time axis, of the rows, of the columns). ``span`` is the first and the last of the object's own
    places of time that the run needs. ``held`` is None while the file that was fetched for it holds the whole
    object, and (the first byte, the number of bytes) of the object's unpacked bytes where it holds a part."""

    def __init__(self, arranged, name, key, at, words, span=None):
        url = "{}/{}/{}/{}".format(POWER_S3.rstrip("/"), arranged.store.path, name,
                                   arranged.sep.join(str(int(i)) for i in at))
        Ask.__init__(self, url, words, "zarr", {name: key})
        self.arranged, self.name, self.at = arranged, name, tuple(int(i) for i in at)
        self.span = None if span is None else (int(span[0]), int(span[1]))
        self.held = None

    @property
    def by_parts(self):
        """True where the run needs no more than POWER_PART of the moments the object holds: it is then read
        in part, in two requests."""
        if self.span is None:
            return False
        return (self.span[1] - self.span[0] + 1) <= POWER_PART * self.arranged.chunks[0]

    @property
    def requests(self):
        """The requests that fetching the object takes, as planned."""
        return 2 if self.by_parts else 1

    @property
    def about_bytes(self):
        """About how many bytes fetching the object takes, by the sizes this tool knows of the store."""
        size = self.arranged.store.size
        if not self.by_parts:
            return size
        nt, ny, nx = self.arranged.chunks
        moment = ny * nx * 4
        blocks = max(1, -(-nt * moment // POWER_BLOCK))
        first, last = self.span[0] * moment // POWER_BLOCK, ((self.span[1] + 1) * moment - 1) // POWER_BLOCK
        return POWER_HEAD + int(round(size * min(1.0, (last - first + 1) / float(blocks))))


def power_cells(window):
    """The rows (counted from the south pole) and the columns (counted from 180 W) of NASA POWER's own grid that
    the rows and the columns of a block of cells are."""
    g = window.grid
    rows = [window.j_north - r - g.j_lo for r in range(window.rows)]
    cols = [(window.k_west + c - g.k_first) % g.period for c in range(window.cols)]
    return rows, cols


def power_chunks(window, steps, time_step, layouts, ends):
    """(the chunks of a run that reads NASA POWER's store, the objects it fetches). ``layouts`` is {key of a
    set: Layout} for the sets that are read, ``ends`` {key: the last day the set holds}. A day is taken from
    MERRA-2 where MERRA-2 has it, and from GEOS-IT where only that has it; a moment that neither holds yet is in
    a chunk without objects, and is written without values. The time steps of a chunk lie in one part of a
    set's time axis and are no more than fit in memory together; chunks that lie in the same part share its
    objects, each of which is fetched once."""
    rows, cols = power_cells(window)
    placed = []                                              # for each step: (Layout, place on its time axis)
    for s in steps:
        key = _key_of(s, time_step)
        lay = None
        if time_step == STEP_MONTHLY:
            lay = layouts.get("months")
        elif "merra2" in layouts and key <= ends["merra2"]:
            lay = layouts["merra2"]
        elif "geosit" in layouts and key <= ends["geosit"]:
            lay = layouts["geosit"]
        at = lay.index.get(key) if lay is not None else None
        placed.append((lay, at) if at is not None else (None, None))
    most = max(1, ZARR_VALUES // (window.rows * window.cols))
    chunks, pieces, i = [], [], 0
    while i < len(steps):
        lay, at = placed[i]
        part = None if lay is None else at // lay.chunks[0]
        j = i
        while j < len(steps) and placed[j][0] is lay and (lay is None or placed[j][1] // lay.chunks[0] == part):
            j += 1
        asks = []
        if lay is not None:
            blocks = [(y, x) for y in sorted(set(r // lay.chunks[1] for r in rows))
                      for x in sorted(set(c // lay.chunks[2] for c in cols))]
            span_words = _span_words(steps[i:j])
            own = [p[1] - part * lay.chunks[0] for p in placed[i:j]]     # the places within the object
            for name, key, what in POWER_NAMES:
                for n, (y, x) in enumerate(blocks):
                    asks.append(Piece(lay, name, key, (part, y, x), "{}, {}{}".format(
                        span_words, what, "" if len(blocks) == 1 else ", block {} of {}".format(n + 1, len(blocks))),
                        (min(own), max(own))))
            pieces += asks
        for a in range(i, j, most):
            b = min(j, a + most)
            chunk = Chunk(a, steps[a:b], [_key_of(s, time_step) for s in steps[a:b]], "direct", ["u", "v", "s"])
            chunk.asks, chunk.places = asks, [p[1] for p in placed[a:b]]
            chunks.append(chunk)
        i = j
    return chunks, pieces


def power_look_bytes(stores):
    """About how many bytes a run reads to see what the sets ``stores`` hold and how they are arranged: each
    set's own account of itself and, for the sets of days, the store's list of its newest days."""
    stores = list(stores)
    return sum(s.look for s in stores) + (POWER_NEWEST if any(not s.monthly for s in stores) else 0)


def power_parts(pieces):
    """(how many of the objects are read in part, how many whole)."""
    parts = sum(1 for a in pieces if a.by_parts)
    return parts, len(pieces) - parts


def power_count(window, steps, time_step, today):
    """(the requests that look at the store, the requests for the objects of a run, the bytes of all of them,
    True where the run may need fewer, (objects read in part, objects read whole)), counted by the arrangement
    of the store as it was read on 29 December 2026, without asking anyone. An object that is read in part
    takes two requests. The bytes are those of the objects and of what the looks read (``power_look_bytes``):
    for a small run the looks are the larger part, and a count without them said 113 KB of a run that the
    store sent 202 KB for (30 December 2026).
    By the day the count is "at the most" for dates among the last POWER_RECENT days: which of them MERRA-2
    holds is known only when the store is asked."""
    def of(pieces):
        return sum(a.requests for a in pieces), sum(a.about_bytes for a in pieces)

    if time_step == STEP_MONTHLY:
        _c, pieces = power_chunks(window, steps, time_step, {"months": known_layout(STORE_MONTHS)}, {})
        count, size = of(pieces)
        return 4, count, size + power_look_bytes([STORE_MONTHS]), False, power_parts(pieces)
    far = datetime.date.max
    _c, old = power_chunks(window, steps, time_step, {"merra2": known_layout(STORE_MERRA2)}, {"merra2": far})
    looks, (count, size), every, seen = 5, of(old), list(old), [STORE_MERRA2]
    edge = today - datetime.timedelta(days=POWER_RECENT)
    new = [s for s in steps if s.start > edge]
    if new:
        _c, more = power_chunks(window, new, time_step, {"geosit": known_layout(STORE_GEOSIT)}, {"geosit": far})
        looks, count, size, every = looks + 4, count + of(more)[0], size + of(more)[1], every + list(more)
        seen.append(STORE_GEOSIT)
    return looks, count, size + power_look_bytes(seen), bool(new), power_parts(every)


def _plan_power(source, window, steps, time_step):
    """The chunks of a run of NASA POWER as a look counts them: by the arrangement of the store as it was read
    on 29 December 2026, with every day in MERRA-2. A run plans again from what the store says (``power_look``)."""
    if time_step == STEP_MONTHLY:
        return power_chunks(window, steps, time_step, {"months": known_layout(STORE_MONTHS)}, {})[0]
    return power_chunks(window, steps, time_step, {"merra2": known_layout(STORE_MERRA2)},
                        {"merra2": datetime.date.max})[0]


def _blosc():
    """What unpacks an object of the store."""
    try:
        import numcodecs
    except ImportError:
        raise WindError(NO_NUMCODECS)
    return numcodecs.Blosc()


_FLOATS = ("<f4", "<f8")


def _array(meta, name, dims):
    """What a store says of one of its arrays, as a dict (name, shape, chunks, sep, dtype, packed, scale, offset,
    decimals, count, bytes, units), after it was checked. The store's own description is not trusted: a Zarr
    array may name any way of packing its values, and some of those ways run code that the values carry. Only
    the forms this tool knows are let through (Blosc; whole numbers or floats as they are, or floats kept by a
    scale and an offset), and anything else stops the run."""
    def no(why):
        return WindError(LAYOUT_CHANGED.format("{}: {}".format(name, why)))

    a, attrs = meta.get(name + "/.zarray"), meta.get(name + "/.zattrs") or {}
    if not isinstance(a, dict) or not isinstance(attrs, dict):
        raise no("it is not described")

    def whole(v):
        return isinstance(v, list) and len(v) == len(dims) and all(type(n) is int and n > 0 for n in v)

    shape, chunks = a.get("shape"), a.get("chunks")
    if not whole(shape) or not whole(chunks):
        raise no("its shape is not given as {} whole numbers".format(len(dims)))
    if attrs.get("_ARRAY_DIMENSIONS") != list(dims):
        raise no("its dimensions are not {}".format(", ".join(dims)))
    if a.get("zarr_format") != 2 or a.get("order") != "C":
        raise no("its form is not the one of Zarr, version 2, in rows")
    sep = a.get("dimension_separator", ".")
    if sep not in (".", "/"):
        raise no("the names of its objects")
    comp = a.get("compressor")
    if not isinstance(comp, dict) or comp.get("id") != "blosc":
        raise no("it is packed in a way this tool does not read")
    dtype = a.get("dtype")
    packed, scale, offset, decimals = dtype, 1.0, 0.0, None
    filters = a.get("filters") or []
    if len(dims) == 3:
        if dtype not in _FLOATS:
            raise no("its numbers are of a kind this tool does not read")
        if filters:
            f = filters[0] if isinstance(filters, list) and len(filters) == 1 else None
            if not isinstance(f, dict) or f.get("id") != "fixedscaleoffset" or f.get("dtype", dtype) != dtype:
                raise no("its values are kept in a way this tool does not read")
            packed = f.get("astype") or dtype
            try:
                scale, offset = float(f["scale"]), float(f["offset"])
            except (KeyError, TypeError, ValueError):
                raise no("the scale of its values is not given")
            if packed not in _FLOATS or not math.isfinite(scale) or not math.isfinite(offset) or scale == 0.0:
                raise no("its values are kept in a way this tool does not read")
            for n in range(0, 7):
                if scale == 10.0 ** n:
                    decimals = n                             # the decimals such a scale stands for
    elif filters or dtype not in (("<i8", "<i4", "<f8") if name == "time" else _FLOATS):
        raise no("its numbers are of a kind this tool does not read")
    count = 1
    for n in chunks:
        count *= n
    size = count * int(packed[2:])
    if size > MAX_OBJECT:
        raise no("its objects are larger than this tool takes")
    return {"name": name, "shape": shape, "chunks": chunks, "sep": sep, "dtype": dtype, "packed": packed,
            "scale": scale, "offset": offset, "decimals": decimals, "count": count, "bytes": size,
            "units": str(attrs.get("units", ""))}


def _header(head, size, array, whose):
    """Raises a passing WindError unless the first bytes of an object name ``size`` as its own length and
    exactly the bytes one object of ``array`` unpacks to (Blosc's header: 16 bytes, the two lengths as whole
    numbers of four bytes at 4 and at 12)."""
    unpacked = length = None
    if len(head) >= 16:
        unpacked, _block, length = struct.unpack("<III", head[4:16])
    if length != size or unpacked != array["bytes"]:
        said = _said(head) if (b"<" in head[:80] or b"{" in head[:80]) else ""
        raise WindError("{} sent something that is not a whole object of its array {} ({} bytes).{}".format(
            whose, array["name"], n0(size), " It said: " + said if said else ""), passing=True)


def _unpacked(body, array, whose, part=None):
    """The numbers of one object, as the store keeps them, in the shape of one object of ``array``. The object
    is not trusted: nothing is unpacked unless its own header names exactly the bytes that shape needs.
    ``part``: the bytes that a part of an object (see ``fetch_piece``) unpacks to; its numbers are returned in
    one row, as many as those bytes hold."""
    import numpy as np

    want = array if part is None else dict(array, bytes=int(part), count=int(part) // int(array["packed"][2:]))
    _header(body[:600], len(body), want, whose)
    codec = _blosc()
    try:
        raw = codec.decode(body)
        values = np.frombuffer(raw, dtype=array["packed"])
    except WindError:
        raise
    except Exception as e:                                       # noqa: BLE001
        raise WindError("An object of {} could not be unpacked ({}: {}).".format(
            whose, type(e).__name__, str(e)[:120]), passing=True)
    if values.size != want["count"]:
        raise WindError("An object of {} unpacked to {} values, not the {} of its array {}.".format(
            whose, n0(values.size), n0(want["count"]), array["name"]), passing=True)
    return values if part is not None else values.reshape(array["chunks"])


def part_plan(head, total, array, span):
    """How to read the moments ``span`` (the first and the last place of time in the object) from a part of an
    object whose first bytes are ``head`` and whose length the store gave as ``total``: a dict, or None where
    the object is not packed as this tool knows, or where every block is needed (the object is then read whole).

    Blosc's header is 16 bytes: the versions, the flags and the size of a number, and three whole numbers of
    four bytes, which are the bytes the object unpacks to, the bytes of one block, and the object's own length.
    After it comes a table of where each block starts. A part is unpacked as an object of its own: the first
    four bytes as they are, the three numbers worked out for the blocks that are kept, their starts counted
    from the new beginning (``lead``), and then the blocks as they came. Nothing is taken on trust: the header
    must name the object's length and the bytes its array needs, and the table must lie in order within the
    object. ("first", "last": the bytes of the object to ask for; "from", "bytes": where the part's unpacked
    bytes begin among the object's, and how many they are; "length": the bytes of the part with its lead.)

    THE ORDER OF THE BLOCKS. The table says where each block starts, not where it ends: a block ends where the
    next one in the object begins. Blosc writes the blocks in their order when it packs with one thread, and
    every object of the real store that was looked at is so (97 objects, 29 December 2026). Packed with several
    threads, the blocks lie in the order the threads finished: such an object has no plan here and is read
    whole, which costs a larger download and nothing else."""
    if total is None or len(head) < 16:
        return None
    flags, kind = head[2], head[3]
    unpacked, block, length = struct.unpack("<III", head[4:16])
    item = int(array["packed"][2:])
    if (length != total or unpacked != array["bytes"] or (flags & 0x02) or kind != item
            or block <= 0 or block % item or block >= unpacked):
        return None                                          # (0x02: kept as it is, without blocks or a table)
    count = -(-unpacked // block)
    lead = 16 + 4 * count
    if lead > len(head) or lead >= total:
        return None
    starts = list(struct.unpack("<{}I".format(count), head[16:lead]))
    ends = starts[1:] + [length]
    if starts[0] != lead or any(b <= a for a, b in zip(starts, ends)):
        return None
    moment = int(array["chunks"][1]) * int(array["chunks"][2]) * item
    first, last = span[0] * moment // block, ((span[1] + 1) * moment - 1) // block
    if not (0 <= first <= last < count) or last - first + 1 == count:
        return None
    kept = last - first + 1
    # the last block of an object is shorter than the others
    out = (kept - 1) * block + (unpacked - (count - 1) * block if last == count - 1 else block)
    table, at = [], 16 + 4 * kept
    for b in range(first, last + 1):
        table.append(at)
        at += ends[b] - starts[b]
    # (alone, a short last block is an object of one block of its own size: the decoder refuses a block larger
    # than the object)
    return {"first": starts[first], "last": ends[last] - 1, "from": first * block, "bytes": out, "length": at,
            "lead": bytes(head[:4]) + struct.pack("<III", out, min(block, out), at)
            + struct.pack("<{}I".format(kept), *table)}


def _total_of(content_range, first, last):
    """The length of an object from the Content-Range of an answer that holds its bytes ``first`` to ``last``
    ("bytes 0-2047/1500758"), or None where the header does not say exactly that."""
    m = re.match(r"^\s*bytes\s+(\d+)-(\d+)/(\d+)\s*$", str(content_range or ""))
    if not m or int(m.group(1)) != first or int(m.group(2)) != last or int(m.group(3)) <= last:
        return None
    return int(m.group(3))


def fetch_piece(once, ask, dest, whose, limit):
    """Fetches one object of NASA POWER's store into the file ``dest``: the whole object, or, where the run needs
    no more than POWER_PART of its moments, the blocks that hold them (``ask.held`` then says which bytes of the
    object the file unpacks to). ``once(address, file or None, headers, info, limit)`` makes one request and
    fills ``info`` with the answer's status, its Content-Range and its ETag.

    In part, an object takes two requests: its first POWER_HEAD bytes, and the blocks, asked for with If-Match
    on the object's ETag so that an object that was written again between the two is not mixed with itself.
    Whenever something is not as this tool knows it, the whole object is fetched in one more request, as
    before: a store that does not answer with a part, a header or a table that does not fit, no ETag, an
    object that changed (HTTP 412), an answer that is not the bytes asked for."""
    ask.held = None
    if not ask.by_parts:
        once(ask.url, dest, None, None, limit)
        return

    def keep(body):
        try:
            with open(dest, "wb") as f:
                f.write(body)
        except OSError as e:
            raise WindError("The answer of {} could not be written to {}: {}. Check the free space of the "
                            "drive.".format(whose, os.path.dirname(dest), e))

    def whole():
        once(ask.url, dest, None, None, limit)

    array = ask.arranged.arrays[ask.name]
    info = {}
    try:
        head = once(ask.url, None, {"Range": "bytes=0-{}".format(POWER_HEAD - 1)}, info, limit)
    except WindError as e:
        if e.status == 416:                                  # an object with no bytes: let the whole say so
            return whole()
        raise
    if info.get("status") == 200:                            # the whole object came: the store took no notice
        return keep(head)
    total = None
    if info.get("status") == 206 and head:
        m = re.match(r"^\s*bytes\s+0-(\d+)/(\d+)\s*$", str(info.get("range") or ""))
        if m and int(m.group(1)) == len(head) - 1:
            total = int(m.group(2))
    if total is not None and total == len(head):             # an object no longer than its first bytes
        return keep(head)
    plan = part_plan(head, total, array, ask.span) if info.get("etag") else None
    if plan is None:
        return whole()
    more = {}
    asked = plan["last"] - plan["first"] + 1
    try:
        blocks = once(ask.url, None, {"Range": "bytes={}-{}".format(plan["first"], plan["last"]),
                                      "If-Match": info["etag"]}, more, max(asked, limit))
    except WindError as e:
        if e.status in (412, 416):                           # written again since its first bytes were read
            return whole()
        raise
    if more.get("status") == 200:
        return keep(blocks)
    if (more.get("status") != 206 or len(blocks) != asked
            or _total_of(more.get("range"), plan["first"], plan["last"]) != total):
        return whole()
    keep(plan["lead"] + blocks)
    ask.held = (plan["from"], plan["bytes"])


def piece_whole(path, ask, whose):
    """Raises a passing WindError when a fetched object is not a whole object of its array (or, of an object
    that was read in part, not the whole of that part)."""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            head = f.read(600)
    except OSError as e:
        raise WindError("The answer of {} could not be read back from the disk: {}.".format(whose, e))
    array = ask.arranged.arrays[ask.name]
    _header(head, size, array if ask.held is None else dict(array, bytes=ask.held[1]), whose)


def piece_answer(path, ask, chunk, window, whose):
    """The part of one object that a chunk of the run needs, in the form ``place`` takes: the moments of the
    chunk, the object's block of cells, and the values turned back from the form the store keeps them in.
    ``path`` None is an object the store does not have: by Zarr's rule every value of it is the fill value,
    which is "no value"."""
    import numpy as np

    lay = ask.arranged
    array = lay.arrays[ask.name]
    part, y, x = ask.at
    nt, ny, nx = lay.chunks
    g = window.grid
    ys = [i for i in range(ny) if y * ny + i < array["shape"][1]]         # the last block of an axis is short
    xs = [i for i in range(nx) if x * nx + i < array["shape"][2]]
    lats = [g.lat(g.j_lo + y * ny + i) for i in ys]
    lons = [g.lon(g.k_first + x * nx + i) for i in xs]
    ts = [p - part * nt for p in chunk.places]
    if path is None:
        data = np.full((len(ts), len(ys), len(xs)), np.nan)
    else:
        try:
            with open(path, "rb") as f:
                body = f.read()
        except OSError as e:
            raise WindError("The answer of {} could not be read back from the disk: {}.".format(whose, e))
        if ask.held is None:
            block, t0 = _unpacked(body, array, whose), 0
        else:
            # a part of the object: its numbers in one row, from the byte ``ask.held[0]`` of the object's own.
            # The moments of the chunk are cut out of it and put in the object's shape.
            item = int(array["packed"][2:])
            moment = ny * nx * item
            flat = _unpacked(body, array, whose, ask.held[1])
            t0 = ts[0]
            lo, hi = t0 * moment - ask.held[0], (ts[-1] + 1) * moment - ask.held[0]
            if lo < 0 or hi > ask.held[1] or lo % item:
                raise WindError("The part of an object of {} that was fetched does not hold the time steps it "
                                "was fetched for ({}). Nothing was written. Please report this.".format(
                                    whose, ask.words))
            block = flat[lo // item:hi // item].reshape(ts[-1] - t0 + 1, ny, nx)
        if ts[-1] - ts[0] + 1 == len(ts):
            kept = block[ts[0] - t0:ts[-1] - t0 + 1, :len(ys), :len(xs)]
        else:
            kept = block[np.ix_([t - t0 for t in ts], ys, xs)]
        data = kept.astype("f8") / array["scale"] + array["offset"]
        if array["decimals"] is not None:
            data = np.round(data, array["decimals"])
        with np.errstate(invalid="ignore"):
            data[np.abs(data) > MOST] = np.nan                   # a marker of "no value" that was not declared
    return {"moments": list(chunk.keys), "lats": lats, "lons": lons, "data": {ask.name: data}}


def power_ends(body):
    """{"merra2": the last day NASA POWER has from MERRA-2, "geosit": the last from GEOS-IT}, from its own list
    (last_available.json), for its sets by the day in local solar time."""
    try:
        got = json.loads(body.decode("utf-8"))
        ends = {}
        for key in ("merra2", "geosit"):
            ends[key] = datetime.datetime.strptime(str(got[key]["temporal"]["daily"]["lst"]), "%Y-%m-%d").date()
    except (ValueError, KeyError, TypeError, UnicodeDecodeError):
        raise WindError(BAD_NEWEST)
    return ends


def read_store(store, source, get):
    """The arrangement of one of NASA POWER's sets, read from the store itself in four requests: its own
    description, and its three axes. ``get(address, words, limit)`` gives the bytes of an address. Everything is
    checked: the arrays are of a form this tool reads, the latitudes and longitudes are the cells this tool
    knows, and the time axis is days (or months) that each come once."""
    import numpy as np

    def no(why):
        return WindError(LAYOUT_CHANGED.format(why))

    base = "{}/{}".format(POWER_S3.rstrip("/"), store.path)
    try:
        body = get(base + "/.zmetadata", "how NASA POWER's {} data are arranged".format(store.model), 16 * 1024 ** 2)
    except WindError as e:
        if e.status in (403, 404):
            raise WindError(STORE_GONE.format(store.path, e.status), e.status)
        raise
    try:
        meta = json.loads(body.decode("utf-8"))["metadata"]
        if not isinstance(meta, dict):
            raise ValueError("no metadata")
    except (ValueError, KeyError, TypeError, UnicodeDecodeError):
        raise no("its description is not that of a Zarr store, version 2")
    arrays = {n: _array(meta, n, (n,)) for n in ("time", "lat", "lon")}
    for name, _key, _what in POWER_NAMES:
        arrays[name] = a = _array(meta, name, ("time", "lat", "lon"))
        if a["units"].strip().lower().replace(" ", "") not in ("m/s", "ms-1", "ms^-1", "meterspersecond"):
            raise WindError("The wind {} holds is in units this tool does not know ({}). Nothing was "
                            "written.".format(source.whose, a["units"][:40] or "none"))
    first = arrays[POWER_NAMES[0][0]]
    if any(arrays[n]["shape"] != first["shape"] or arrays[n]["chunks"] != first["chunks"]
           or arrays[n]["sep"] != first["sep"] for n, _k, _w in POWER_NAMES):
        raise no("its three variables are not arranged alike")
    if first["shape"] != [arrays[n]["shape"][0] for n in ("time", "lat", "lon")]:
        raise no("its variables do not have the lengths of its axes")
    g = source.grid
    if first["shape"][1] != g.j_hi - g.j_lo + 1 or first["shape"][2] != g.period:
        raise WindError(OFF_CELLS)
    axes = {}
    for n, words in (("time", "dates"), ("lat", "latitudes"), ("lon", "longitudes")):
        a = arrays[n]
        if a["chunks"][0] < a["shape"][0]:
            raise no("{} is in more than one object".format(n))
        body = get("{}/{}/0".format(base, n), "the {} of NASA POWER's {} data".format(words, store.model),
                   a["bytes"] + 65536)
        axes[n] = _unpacked(body, a, source.whose)[:a["shape"][0]]
    lat = np.array([g.lat(g.j_lo + i) for i in range(len(axes["lat"]))])
    lon = np.array([g.lon(g.k_first + i) for i in range(len(axes["lon"]))])
    with np.errstate(invalid="ignore"):
        if not ((np.abs(axes["lat"] - lat) < 1e-6).all() and (np.abs(axes["lon"] - lon) < 1e-6).all()):
            raise WindError(OFF_CELLS)
    moments = _moments(axes["time"].tolist(), (meta.get("time/.zattrs") or {}).get("units"))
    if store.monthly:
        index = {(m.year, m.month): i for i, m in enumerate(moments)}
    else:
        if any(m.hour or m.minute or m.second for m in moments):
            raise no("its days are not whole days")
        index = {m.date(): i for i, m in enumerate(moments)}
    if len(index) != len(moments):
        raise no("its time axis holds a moment twice")
    return Layout(store, first["chunks"], index, first["sep"], arrays)


def power_look(service, source, steps, time_step, cancelled=None, one=None, done=None):
    """What NASA POWER's store holds for a run, asked of the store itself: ({key of a set: Layout}, {key: the
    last day the set holds}). By the day, its own list of the newest days is read first, and then the
    arrangement of MERRA-2 where the dates reach into it, and that of GEOS-IT where they reach past it. By the
    month there is one set. ``one(words)`` says which request is being made and gives what is said while a busy
    server is waited for; ``done`` is the count of the requests made, in a list."""
    _blosc()                                                 # before anything is asked: nothing could be read without it

    def get(url, words, limit):
        body = service.fetch(url, None, source.whose, cancelled, one(words) if one is not None else None,
                             limit=limit)
        if done is not None:
            done[0] += 1
        return body

    if time_step == STEP_MONTHLY:
        return {"months": read_store(STORE_MONTHS, source, get)}, {}
    ends = power_ends(get(POWER_S3.rstrip("/") + "/last_available.json", "the newest days NASA POWER holds",
                          1024 ** 2))
    first, last = steps[0].start, steps[-1].start
    layouts = {}
    if first <= ends["merra2"]:
        layouts["merra2"] = read_store(STORE_MERRA2, source, get)
    # GEOS-IT only where a day of the run lies after MERRA-2's last day and not after its own
    if max(first, ends["merra2"] + datetime.timedelta(days=1)) <= min(last, ends["geosit"]):
        layouts["geosit"] = read_store(STORE_GEOSIT, source, get)
    return layouts, ends


def power_models(chunks, time_step, ends):
    """(which of NASA's models the time steps of a run are from, in sentences; what to say of values that may
    change, or "")."""
    if time_step == STEP_MONTHLY:
        return "Every month is from NASA's MERRA-2 model.", ""
    spans = []                                               # [model or None, first label, last label]
    for c in chunks:
        model = c.asks[0].arranged.store.model if c.asks else None
        if spans and spans[-1][0] == model:
            spans[-1][2] = c.steps[-1].label
        else:
            spans.append([model, c.steps[0].label, c.steps[-1].label])

    def days(a, b):
        return a if a == b else "{} to {}".format(a, b)

    words, changing = [], ""
    for model, a, b in spans:
        if model is None:
            words.append("Not held by NASA POWER on the day of the run: {}.".format(days(a, b)))
        else:
            words.append("From NASA's {} model: {}.".format(model, days(a, b)))
        if model == STORE_GEOSIT.model:
            changing = ("The days {} are from NASA's GEOS-IT model, because NASA POWER's values from its MERRA-2 "
                        "model ended on {} when the run was made. A run made when NASA POWER has those days from "
                        "MERRA-2 takes them from there, and its values may differ.".format(
                            days(a, b), ends["merra2"].isoformat()))
    return " ".join(words), changing


GRIDMET_SETS = [("agg_met_vs_1979_CurrentYear_CONUS.nc", "daily_mean_wind_speed", "s", "the speed"),
                ("agg_met_th_1979_CurrentYear_CONUS.nc", "daily_mean_wind_direction", "th", "the direction")]


def gridmet_url(dataset, variable, window, first, last):
    """A request to the NetCDF Subset Service of gridMET's server, for a netCDF-3 file (its netCDF-4 answer
    was seen to fail, with HTTP 500, on 29 December 2026). The box reaches 0.4 of a cell beyond the outermost
    cell centers."""
    lats, lons = window.lat_centers(), window.lon_centers()
    pad = 0.4 * window.cell
    query = [("var", variable), ("north", _deg(lats[0] + pad)), ("west", _deg(lons[0] - pad)),
             ("east", _deg(lons[-1] + pad)), ("south", _deg(lats[-1] - pad)),
             ("time_start", first.isoformat() + "T00:00:00Z"), ("time_end", last.isoformat() + "T00:00:00Z"),
             ("accept", "netcdf")]
    return "{}/{}?{}".format(GRIDMET_NCSS.rstrip("/"), dataset, urllib.parse.urlencode(query))


def _plan_gridmet(source, window, steps, time_step):
    cells = window.rows * window.cols
    most_days = max(1, MAX_VALUES // cells)
    one = datetime.timedelta(days=1)
    groups, i = [], 0
    if time_step == STEP_MONTHLY:
        while i < len(steps):                                # whole months, as many as fit (one at the least)
            j, days = i, 0
            while j < len(steps) and (j == i or days + (steps[j].end - steps[j].start).days <= most_days):
                days += (steps[j].end - steps[j].start).days
                j += 1
            groups.append((i, steps[i:j]))
            i = j
    else:
        groups = [(i, steps[i:i + most_days]) for i in range(0, len(steps), most_days)]
    chunks = []
    for first, part in groups:
        a, b = part[0].start, part[-1].end - one
        keys = [a + datetime.timedelta(days=d) for d in range((b - a).days + 1)]
        chunk = Chunk(first, part, keys, "months of days" if time_step == STEP_MONTHLY else "direct", ["s", "th"])
        for dataset, variable, key, what in GRIDMET_SETS:
            chunk.asks.append(Ask(gridmet_url(dataset, variable, window, a, b),
                                  "{}, {}".format(_span_words(part), what), "gridmet", {variable: key}))
        chunks.append(chunk)
    return chunks


def plan_requests(source, window, steps, time_step):
    """The chunks of a run, each with its requests, in the order in which they are asked. (Of NASA POWER
    this is how a look counts; a run plans again from what its store says.)"""
    if source.family == "power":
        return _plan_power(source, window, steps, time_step)
    if source.family == "gridmet":
        return _plan_gridmet(source, window, steps, time_step)
    return _plan_erddap(source, window, steps, time_step)


def output_bytes(steps, window, variables):
    return len(steps) * window.rows * window.cols * len(variables) * 4


# ---------------------------------------------------------------------------
#  the service
# ---------------------------------------------------------------------------
def _said(body):
    """A server's own words from the body of an error answer: ERDDAP's message="...", NASA POWER's JSON, or
    the text of a page, in one line."""
    text = body.decode("utf-8", "replace") if isinstance(body, bytes) else str(body or "")
    m = re.search(r'message\s*=\s*"(.*?)"\s*;?\s*}', text, re.S)
    if m:
        text = m.group(1)
    else:
        try:
            got = json.loads(text)
            parts = []
            for key in ("messages", "detail", "message"):
                v = got.get(key) if isinstance(got, dict) else None
                if isinstance(v, str):
                    parts.append(v)
                elif isinstance(v, list):
                    parts += [str(x.get("msg", x)) if isinstance(x, dict) else str(x) for x in v]
            if parts:
                text = " ".join(parts)
        except ValueError:
            text = re.sub(r"<[^>]+>", " ", text)
    return " ".join(text.split())[:400]


BUSY = (502, 503, 504)


def timed_out(error):
    """True for a request, or the reading of an answer, that ended because nothing came in time."""
    return (isinstance(error, TimeoutError) or isinstance(getattr(error, "reason", None), TimeoutError)
            or "timed out" in str(error).lower())


class Service(object):
    """The providers' servers. One request at a time, ``pause`` seconds after the end of the answer before;
    a server that was busy is asked once more after ``retry_wait`` seconds, and no more. A test gives
    ``build`` a Service with short waits, and points the module's addresses at a stand-in."""

    def __init__(self, pause=PAUSE, retry_wait=RETRY_WAIT, timeout=TIMEOUT):
        self.pause, self.retry_wait, self.timeout = float(pause), float(retry_wait), float(timeout)
        self._last = 0.0
        self._count = threading.Lock()       # the three numbers below are also added to by ``fetch_together``
        self.requests = 0                    # every request that went out, tries after a wait counted too
        self.bytes = 0
        self.seconds = 0.0                   # spent waiting for answers and reading them
        self.second_tries = 0                # requests made again after a wait: each is one more than was planned
        self.first_failure = ""              # what the first of them said the first time
        self.down = None                     # what a server said when it refused: nothing more is asked then

    def _wait(self, cancelled):
        while True:
            left = self.pause - (time.time() - self._last)
            if left <= 0:
                return
            if cancelled is not None and cancelled():
                raise Cancelled()
            time.sleep(min(0.25, left))

    def _asked(self, work, cancelled):
        """Runs one request on a thread of its own and waits for it, looking for a cancel four times a second.
        The thread never asks ArcGIS anything: a cancel reaches it through ``stop``, which it looks at between
        the pieces of an answer. It is given two seconds to close its file before the run goes on."""
        stop, box = threading.Event(), {}

        def go():
            try:
                box["value"] = work(stop.is_set)
            except BaseException as e:                           # noqa: BLE001
                box["error"] = e

        worker = threading.Thread(target=go, name="gridded-wind-request")
        worker.daemon = True
        worker.start()
        while True:
            worker.join(0.25)
            if not worker.is_alive():
                break
            if cancelled is not None and cancelled():
                stop.set()
                worker.join(2.0)
                raise Cancelled()
        if "error" in box:
            raise box["error"]
        return box.get("value")

    def _once(self, url, dest, whose, cancelled, limit, alone=True, headers=None, info=None):
        """One request: the answer written to ``dest`` (or returned as bytes when ``dest`` is None). With
        ``alone`` False it is one of several that ``fetch_together`` makes at the same time: it does not wait
        for the pause, and the time it takes is counted by that. ``headers`` are sent with the request (a
        Range, for a part of an object); ``info``, a dict, is given the answer's "status", its Content-Range
        ("range") and its ETag ("etag")."""
        host = urllib.parse.urlsplit(url).netloc
        if alone:
            self._wait(cancelled)
        with self._count:
            self.requests += 1
        began = time.time()
        sent = {"User-Agent": G.USER_AGENT, "Accept": "*/*"}
        sent.update(headers or {})
        req = urllib.request.Request(url, headers=sent)
        try:
            try:
                resp = urllib.request.urlopen(req, timeout=self.timeout)
                if info is not None:
                    info["status"] = getattr(resp, "status", None)
                    info["range"] = resp.headers.get("Content-Range")
                    info["etag"] = resp.headers.get("ETag")
            except urllib.error.HTTPError as e:
                try:
                    detail = _said(e.read(4000))
                except Exception:                            # noqa: BLE001
                    detail = ""
                words = "{} answered with an error ({}){}".format(
                    whose, e.code, ". It said: " + detail if detail else ".")
                # A server that says how long to leave it alone (its Retry-After header) is never asked again
                # sooner than that (Jeff, 25 December 2026: a tool must not go on asking a server that has
                # said no). This tool asks once more after RETRY_WAIT and no later: a longer wait that the
                # server asks for ends the asking.
                asked = G.retry_after(getattr(e, "headers", None)) if e.code in BUSY or e.code == 429 else None
                if e.code in BUSY:
                    words += " That is a server that is busy or out of service for the moment."
                    if asked is not None and asked > self.retry_wait:
                        raise WindError("{} It asked to be left alone for {}, which is longer than this tool "
                                        "waits.".format(words, span(asked)), e.code)
                    raise WindError(words, e.code, passing=True)
                if e.code == 429:
                    words += " That is a server saying it is being asked too often."
                    if asked is not None:
                        words += " It asked to be left alone for {}.".format(span(asked))
                raise WindError(words, e.code)
            except (urllib.error.URLError, http.client.HTTPException, OSError) as e:
                if timed_out(e):
                    # a server that is slow is not a fault of the user's connection
                    raise WindError("{} ({}) did not answer within {}.".format(whose, host, span(self.timeout)),
                                    passing=True)
                raise WindError("{} ({}) could not be reached: {}. Check the internet connection.".format(
                    whose, host, getattr(e, "reason", e)), passing=True)
            promised = G.promised_length(resp)
            size, pieces = 0, []
            try:
                out = open(dest, "wb") if dest else None
            except OSError as e:
                # this computer's trouble, not the server's: said as that, and not asked for again
                try:
                    resp.close()
                except Exception:                            # noqa: BLE001
                    pass
                raise WindError("The answer of {} could not be written to {}: {}. Check that the folder can be "
                                "written to.".format(whose, os.path.dirname(dest), e))
            try:
                while True:
                    if cancelled is not None and cancelled():
                        raise Cancelled()
                    try:
                        piece = resp.read(65536)
                    except (http.client.HTTPException, OSError) as e:
                        if timed_out(e):
                            raise WindError("The answer of {} stopped before its end: nothing more came for "
                                            "{}.".format(whose, span(self.timeout)), passing=True)
                        raise WindError("The answer of {} broke off before its end ({}).".format(
                            whose, type(e).__name__), passing=True)
                    if not piece:
                        break
                    size += len(piece)
                    if size > limit:
                        raise WindError("The answer of {} is larger than this tool takes ({}). Nothing was "
                                        "kept.".format(whose, size_words(limit)))
                    if out is not None:
                        try:
                            out.write(piece)
                        except OSError as e:
                            raise WindError("The answer of {} could not be written to {}: {}. Check the free "
                                            "space of the drive.".format(whose, os.path.dirname(dest), e))
                    else:
                        pieces.append(piece)
            finally:
                if out is not None:
                    out.close()
                try:
                    resp.close()
                except Exception:                            # noqa: BLE001
                    pass
            # Python gives no error when a connection closes before the promised bytes have come
            # (gbif_occurrences.promised_length): the bytes are counted here.
            if promised is not None and size != promised:
                raise WindError("The answer of {} broke off before its end: {} of {} bytes came.".format(
                    whose, n0(size), n0(promised)), passing=True)
            with self._count:
                self.bytes += size
            return size if dest else b"".join(pieces)
        finally:
            if alone:
                self._last = time.time()
                self.seconds += self._last - began

    def fetch(self, url, dest, whose, cancelled=None, waiting=None, check=None, limit=MAX_ANSWER, expected=None):
        """Asks for ``url`` and writes the answer to ``dest`` (None: returns it as bytes). ``check(dest)`` may
        raise a passing WindError for an answer that is not whole. Trouble that may pass is tried ONCE more
        after a wait; ``waiting(seconds left, error)`` is called while the wait lasts. Any other failure, and a
        second one, ends the run, and nothing more is asked of anyone. ``expected(error)`` names a refusal
        that is an answer in itself (see ``past_the_end``): it is raised as it is, and the run may go on."""
        if self.down:
            raise WindError(self.down)
        for attempt in (0, 1):
            if cancelled is not None and cancelled():            # before anything more is asked
                raise Cancelled()
            try:
                got = self._asked(lambda stopped: self._once(url, dest, whose, stopped, limit), cancelled)
                if check is not None:
                    check(dest)
                return got
            except WindError as e:
                if dest:
                    E._remove(dest)
                if expected is not None and expected(e):
                    raise
                if not e.passing or attempt == 1:
                    words = str(e)
                    if attempt == 1:
                        words += (" The tool waited {} and asked once more, with the same kind of result, and "
                                  "then asked nothing further. Try again later.".format(span(self.retry_wait)))
                    self.down = words + " Nothing more was asked in this run."
                    raise WindError(words, e.status, e.passing)
                self.second_tries += 1
                self.first_failure = self.first_failure or str(e)
                end = time.time() + self.retry_wait
                while True:
                    left = end - time.time()
                    if left <= 0:
                        break
                    if cancelled is not None and cancelled():
                        raise Cancelled()
                    if waiting is not None:
                        waiting(left, e)
                    time.sleep(min(0.5, left))

    def fetch_together(self, items, whose, cancelled=None, told=None, waiting=None, expected=None,
                       together=1, limit=MAX_ANSWER):
        """Fetches several addresses, ``together`` of them at the same time, each into a file: ``items`` is
        [(address, file, check or None)], or [(address, file, check or None, job, requests)] for an address
        that may take more than one request: ``job(once, file)`` makes them, with
        ``once(address, file or None, headers, info, limit)`` for each (see ``fetch_piece``), and ``requests``
        is how many were planned for it. It is for a store that is made to be read so (the objects of NASA
        POWER's store in Amazon S3), never for a provider's service. Returns {address: error} for the
        addresses that were refused in the way ``expected`` names, which is an answer in itself; every other
        one is in its file. ``told(n)`` is called, from the thread that called this, when the planned requests
        of the addresses that are in come to n. ``check(file)`` may raise a passing WindError for an answer
        that is not whole.

        The rules are those of ``fetch``. Trouble that may pass (a busy server, a dropped connection) stops
        the asking: what is on its way is let end (an object that is read in part ends both of its requests,
        which is fewer requests in all than asking for its first bytes again after the wait), the tool waits
        ONCE, and then asks for what is still missing; trouble of that kind after the wait ends the run, and
        any other failure, or a cancel, ends it at once, with no further request.
        The threads that fetch never ask ArcGIS anything: a cancel reaches them through ``stop``."""
        if self.down:
            raise WindError(self.down)
        def cost(item):
            return int(item[4]) if len(item) > 4 else 1

        refused, todo = {}, list(items)
        for attempt in (0, 1):
            if cancelled is not None and cancelled():            # before anything more is asked
                raise Cancelled()
            stop, hold, lock = threading.Event(), threading.Event(), threading.Lock()
            queue, again, fatal = collections.deque(todo), [], []
            count = [sum(cost(i) for i in items) - sum(cost(i) for i in todo)]
            began = time.time()

            def work(stop=stop, hold=hold, lock=lock, queue=queue, again=again, fatal=fatal, count=count):
                while not stop.is_set() and not hold.is_set():
                    with lock:
                        if not queue:
                            return
                        item = queue.popleft()
                    url, dest, check = item[:3]
                    job = item[3] if len(item) > 3 else None
                    try:
                        if job is None:
                            self._once(url, dest, whose, stop.is_set, limit, alone=False)
                        else:
                            def once(u, d, headers=None, info=None, most=limit, stop=stop):
                                if stop.is_set():                # a cancel, or a failure that ends the run:
                                    raise Cancelled()            # the object's next request is not made
                                return self._once(u, d, whose, stop.is_set, most, alone=False, headers=headers,
                                                  info=info)
                            job(once, dest)
                        if check is not None:
                            check(dest)
                    except Cancelled:
                        E._remove(dest)
                        return
                    except WindError as e:
                        E._remove(dest)
                        with lock:
                            if expected is not None and expected(e):
                                refused[url] = e
                                count[0] += cost(item)
                            elif e.passing:
                                again.append((item, e))
                                hold.set()
                            else:
                                fatal.append(e)
                                stop.set()
                        continue
                    except BaseException as e:                   # noqa: BLE001
                        E._remove(dest)
                        with lock:
                            fatal.append(e)
                        stop.set()
                        return
                    with lock:
                        count[0] += cost(item)

            threads = [threading.Thread(target=work, name="gridded-wind-object")
                       for _n in range(max(1, min(int(together), len(todo))))]
            for t in threads:
                t.daemon = True
                t.start()
            said = None
            while True:
                alive = [t for t in threads if t.is_alive()]
                if not alive:
                    break
                alive[0].join(0.1)
                if cancelled is not None and cancelled():
                    stop.set()
                    for t in threads:
                        t.join(2.0)
                    raise Cancelled()
                if told is not None and count[0] != said:
                    said = count[0]
                    told(said)
            self._last = time.time()
            self.seconds += self._last - began
            if told is not None and count[0] != said:
                told(count[0])
            if fatal:
                e = fatal[0]
                if not isinstance(e, WindError):
                    raise e
                self.down = str(e) + " Nothing more was asked in this run."
                raise WindError(str(e), e.status, e.passing)
            if not again:
                return refused
            e = again[0][1]
            if attempt == 1:
                words = ("{} The tool waited {} and asked once more, with the same kind of result, and then asked "
                         "nothing further. Try again later.".format(e, span(self.retry_wait)))
                self.down = words + " Nothing more was asked in this run."
                raise WindError(words, e.status, e.passing)
            todo = [item for item, _e in again] + list(queue)
            self.second_tries += len(again)
            self.first_failure = self.first_failure or str(e)
            end = time.time() + self.retry_wait
            while True:
                left = end - time.time()
                if left <= 0:
                    break
                if cancelled is not None and cancelled():
                    raise Cancelled()
                if waiting is not None:
                    waiting(left, e)
                time.sleep(min(0.5, left))
        return refused

    def text(self, url, whose, cancelled=None, waiting=None):
        return self.fetch(url, None, whose, cancelled, waiting, limit=4 * 1024 * 1024).decode("utf-8", "replace")


def erddap_info(service, source, dataset, cancelled=None, waiting=None):
    """What an ERDDAP dataset says of itself: the first and last moment of its time axis (datetimes, UTC) and
    its own words on its use ({"first", "last", "title", "license", "references", "acknowledgement"})."""
    url = "{}/info/{}/index.json".format(server_of(source), dataset)
    text = service.text(url, source.whose, cancelled, waiting)
    try:
        table = json.loads(text)["table"]
        names = table["columnNames"]
        rows = [dict(zip(names, r)) for r in table["rows"]]
    except (ValueError, KeyError, TypeError):
        raise WindError("{} did not describe its dataset {} in the form this tool reads. Nothing was "
                        "written.".format(source.whose, dataset))
    out = {"dataset": dataset}
    for r in rows:
        variable, attribute, value = r.get("Variable Name"), r.get("Attribute Name"), r.get("Value")
        if variable == "time" and attribute == "actual_range":
            try:
                lo, hi = [float(v) for v in str(value).split(",")]
                base = datetime.datetime(1970, 1, 1)
                out["first"] = base + datetime.timedelta(seconds=lo)
                out["last"] = base + datetime.timedelta(seconds=hi)
            except (ValueError, OverflowError):
                pass
        elif variable == "NC_GLOBAL" and attribute in ("title", "license", "references", "acknowledgement"):
            out[attribute] = " ".join(str(value or "").split())
    if "first" not in out:
        raise WindError("{} did not say which dates its dataset {} holds. Nothing was written.".format(
            source.whose, dataset))
    return out


# ---------------------------------------------------------------------------
#  reading an answer
# ---------------------------------------------------------------------------
_SINCE = re.compile(r"^\s*(seconds|hours|days)\s+since\s+(\d{4})-(\d{1,2})-(\d{1,2})"
                    r"(?:[T ](\d{1,2}):(\d{2})(?::(\d{2}))?)?", re.I)


def _moments(values, units):
    """Datetimes from the numbers of a time axis and its units ("days since 1980-12-31", "seconds since
    1970-01-01T00:00:00Z")."""
    m = _SINCE.match(str(units or ""))
    if not m:
        raise WindError("The time axis of the file that came is not in a form this tool reads ({}). Nothing "
                        "was written.".format(str(units)[:60] or "no units"))
    base = datetime.datetime(int(m.group(2)), int(m.group(3)), int(m.group(4)), int(m.group(5) or 0),
                             int(m.group(6) or 0), int(m.group(7) or 0))
    per = {"seconds": 1.0, "hours": 3600.0, "days": 86400.0}[m.group(1).lower()]
    return [base + datetime.timedelta(seconds=float(v) * per) for v in values]


LAYOUTS = {
    # layout: (time, latitude, longitude)
    "erddap": ("time", "latitude", "longitude"),
    "gridmet": ("day", "lat", "lon"),
}


def not_whole(path, whose):
    """Raises a passing WindError when a downloaded file is not a whole netCDF file: not netCDF at all (a
    page of text in its place), or shorter than its own header says its values are."""
    import netCDF4

    try:
        with open(path, "rb") as f:
            head = f.read(600)
    except OSError as e:
        raise WindError("The answer of {} could not be read back from the disk: {}.".format(whose, e))
    if head[:3] != b"CDF" and head[:4] != b"\x89HDF":
        raise WindError("{} sent something that is not a netCDF file{}".format(
            whose, ". It said: " + _said(head) if head.strip() else " (nothing at all)."), passing=True)
    try:
        ds = netCDF4.Dataset(path)
    except Exception as e:                                       # noqa: BLE001
        raise WindError("The file {} sent cannot be read as netCDF ({}): it may have been cut "
                        "short.".format(whose, e), passing=True)
    try:
        if str(ds.data_model).startswith("NETCDF3"):
            # a file of this form holds every value unpacked, so it cannot be shorter than its values
            need = sum(int(v.size) * v.dtype.itemsize for v in ds.variables.values())
            if os.path.getsize(path) < need:
                raise WindError("The file {} sent is shorter than its own header says ({} of at least {} "
                                "bytes): it was cut short.".format(whose, n0(os.path.getsize(path)), n0(need)),
                                passing=True)
    finally:
        ds.close()


def read_answer(path, layout, names, whose):
    """A downloaded netCDF file as plain arrays: {"moments": [datetime], "lats": [...], "lons": [...], "data":
    {name: array (time, latitude, longitude), NaN where there is no value}}. The file is not trusted: its
    dimensions and units are checked. (An object of NASA POWER's store is read by ``piece_answer``.)"""
    import netCDF4
    import numpy as np

    t_name, y_name, x_name = LAYOUTS[layout]
    try:
        ds = netCDF4.Dataset(path)
    except Exception as e:                                       # noqa: BLE001
        raise WindError("The file {} sent cannot be read as netCDF ({}).".format(whose, e))
    try:
        for n in (t_name, y_name, x_name) + tuple(names):
            if n not in ds.variables:
                raise WindError("The file {} sent does not hold '{}', which this tool asked for. Nothing was "
                                "written.".format(whose, n))
        raw = np.asarray(ds.variables[t_name][:]).ravel()
        moments = _moments(raw.tolist(), getattr(ds.variables[t_name], "units", ""))
        lats = [float(v) for v in np.asarray(ds.variables[y_name][:]).ravel()]
        lons = [float(v) for v in np.asarray(ds.variables[x_name][:]).ravel()]
        data = {}
        for n in names:
            v = ds.variables[n]
            units = str(getattr(v, "units", "")).strip().lower()
            if n in ("daily_mean_wind_direction",):
                if "degree" not in units:
                    raise WindError("The direction {} sent is in units this tool does not know ({}). Nothing "
                                    "was written.".format(whose, units[:40] or "none"))
            elif units.replace(" ", "") not in ("m/s", "ms-1", "ms^-1", "meterspersecond", "metersecond-1"):
                raise WindError("The wind {} sent is in units this tool does not know ({}). Nothing was "
                                "written.".format(whose, units[:40] or "none"))
            v.set_auto_maskandscale(True)
            a = np.ma.filled(np.ma.masked_invalid(np.ma.asarray(v[:], dtype="f8")), np.nan)
            if a.ndim == 4 and a.shape[1] == 1:                  # (time, height, latitude, longitude)
                a = a[:, 0]
            if a.shape != (len(moments), len(lats), len(lons)):
                raise WindError("The file {} sent has '{}' in a shape this tool does not read ({}). Nothing "
                                "was written.".format(whose, n, "x".join(str(d) for d in a.shape)))
            limit = 360.5 if n == "daily_mean_wind_direction" else MOST
            with np.errstate(invalid="ignore"):
                a[np.abs(a) > limit] = np.nan                    # a marker of "no value" that was not declared
            data[n] = a
        return {"moments": moments, "lats": lats, "lons": lons, "data": data}
    finally:
        ds.close()


def place(answer, ask, chunk, window, block, got, time_step, held=None):
    """Puts the values of one answer into the chunk's block: each of the file's cells into the cell of the
    study area's block that it is, each of its moments into the moment of the chunk that it is. Cells and
    moments that were not asked for are left out (a server that is asked for a moment it does not hold gives
    the nearest one). held, a list with one entry for each moment of the chunk, is set to True for every
    moment the answer holds, whatever its values are."""
    import numpy as np

    rows = [window.row_of(v) for v in answer["lats"]]
    cols = [window.column_of(v) for v in answer["lons"]]
    yi = [i for i, r in enumerate(rows) if r is not None]
    xi = [i for i, c in enumerate(cols) if c is not None]
    where = {}
    for i, k in enumerate(chunk.keys):
        where[k] = i
    # the chunk's moments are months only where the SOURCE's own file is by the month: a month of gridMET is
    # worked out from its days, and its chunk holds days
    by_month = bool(chunk.keys) and isinstance(chunk.keys[0], tuple)
    ti, to = [], []
    for i, m in enumerate(answer["moments"]):
        if isinstance(m, tuple):
            key = m
        elif by_month:
            key = (m.year, m.month)
        else:
            key = m.date() if isinstance(m, datetime.datetime) else m
        if key in where:
            ti.append(i)
            to.append(where[key])
    if held is not None:
        for j in to:
            held[j] = True
    if not yi or not xi:
        return
    ry, rx = [rows[i] for i in yi], [cols[i] for i in xi]
    for name, key in ask.names.items():
        got[key][np.ix_(ry, rx)] = True
        if ti:
            part = answer["data"][name][np.ix_(ti, yi, xi)]
            block[key][np.ix_(to, ry, rx)] = part


# ---------------------------------------------------------------------------
#  the file
# ---------------------------------------------------------------------------
AREA_WHY = "The cells are rectangles of latitude and longitude, so they narrow toward the poles."


def _create(path, window, variables, source, time_step, chunks, attributes):
    import netCDF4
    import numpy as np

    g = window.grid
    ds = netCDF4.Dataset(path, "w", format="NETCDF4")
    for k, v in attributes.items():
        ds.setncattr(k, v)
    ds.createDimension("time", None)
    ds.createDimension("lat", window.rows)
    ds.createDimension("lon", window.cols)
    ds.createDimension("nv", 2)

    t = ds.createVariable("time", "f8", ("time",))
    t.units = DAY_UNITS
    t.calendar = "standard"
    t.standard_name = "time"
    t.long_name = {STEP_DAILY: "the day", STEP_3DAY: "first of the three days",
                   STEP_MONTHLY: "first day of the month"}[time_step]
    t.axis = "T"
    # NOT t.bounds = "time_bnds": see prism_climate._create. ArcGIS Pro would read every step as a span and
    # its time slider could then never move a layer of the file.
    t.comment = time_note(source, time_step)
    tb = ds.createVariable("time_bnds", "f8", ("time", "nv"))
    tb.units = DAY_UNITS
    tb.calendar = "standard"
    tb.long_name = "start of each time step, and start of the next"
    tb.comment = bounds_note(source, time_step)

    lat_e, lon_e = window.lat_edges(), window.lon_edges()
    la = ds.createVariable("lat", "f8", ("lat",))
    la.units = "degrees_north"
    la.standard_name = "latitude"
    la.long_name = "latitude of the cell's center"
    la.axis = "Y"
    la.bounds = "lat_bnds"
    la[:] = np.array(window.lat_centers())
    lo = ds.createVariable("lon", "f8", ("lon",))
    lo.units = "degrees_east"
    lo.standard_name = "longitude"
    lo.long_name = "longitude of the cell's center"
    lo.axis = "X"
    lo.bounds = "lon_bnds"
    lo[:] = np.array(window.lon_centers())
    lab = ds.createVariable("lat_bnds", "f8", ("lat", "nv"))
    lab[:] = np.array([[lat_e[i + 1], lat_e[i]] for i in range(window.rows)])      # south edge, north edge
    lob = ds.createVariable("lon_bnds", "f8", ("lon", "nv"))
    lob[:] = np.array([[lon_e[i], lon_e[i + 1]] for i in range(window.cols)])      # west edge, east edge

    crs = ds.createVariable("crs", "i4")
    crs.grid_mapping_name = "latitude_longitude"
    crs.long_name = "WGS 84, latitude and longitude"
    crs.semi_major_axis = WGS84_A
    crs.inverse_flattening = WGS84_INV_F
    crs.longitude_of_prime_meridian = 0.0
    crs.crs_wkt = WGS84_WKT
    crs.spatial_ref = WGS84_WKT
    crs.GeoTransform = "{!r} {!r} 0 {!r} 0 {!r} ".format(
        lon_e[0], float(g.dlon), float(g.lat0 + (window.j_north + _F(1, 2)) * g.dlat), -float(g.dlat))

    area = ds.createVariable("cell_area", "f4", ("lat", "lon"), zlib=True, complevel=4)
    area.units = "km2"
    area.standard_name = "cell_area"
    area.long_name = "true area of the cell on the WGS 84 ellipsoid"
    area.grid_mapping = "crs"
    area.comment = "This is each cell's true area. " + AREA_WHY
    per_row = np.array(E.cell_areas_km2(lat_e, float(g.dlon)), dtype="float32")
    area[:] = np.repeat(per_row[:, None], window.cols, axis=1)

    for v in variables:
        nv = ds.createVariable(v.code, "f4", ("time", "lat", "lon"), zlib=True, complevel=4, shuffle=True,
                               fill_value=FILL, chunksizes=chunks)
        nv.units = v.units
        nv.long_name = v.long_name
        if v.standard_name:
            nv.standard_name = v.standard_name
        nv.height_above_surface_m = HEIGHT
        nv.grid_mapping = "crs"
        nv.cell_measures = "area: cell_area"
        if v.method:
            nv.cell_methods = "time: " + v.method
        nv.comment = v.note
    return ds


def step_values(chunk, block, source, time_step):
    """The values of each time step of a chunk, from the block of what was fetched: yields (step, {code:
    array (rows, columns)}), NaN where there is no value."""
    import numpy as np

    steady = bool(source.steady.get(time_step))
    if source.family != "gridmet":
        for i, s in enumerate(chunk.steps):
            u, v, speed = (block[k][i].astype("f8") for k in ("u", "v", "s"))
            yield s, E._wind_values(CODES, u, v, speed, steadiness=steady)
        return

    def components(speed, th):
        with np.errstate(invalid="ignore"):
            rad = np.radians(th)
            return -speed * np.sin(rad), -speed * np.cos(rad)

    if chunk.kind == "direct":
        for i, s in enumerate(chunk.steps):
            speed, th = block["s"][i].astype("f8"), block["th"][i].astype("f8")
            u, v = components(speed, th)
            yield s, E._wind_values(CODES, u, v, speed, steadiness=False)
        return
    where = {k: i for i, k in enumerate(chunk.keys)}
    for s in chunk.steps:
        a, b = where[s.start], where[s.end - datetime.timedelta(days=1)] + 1
        speed, th = block["s"][a:b].astype("f8"), block["th"][a:b].astype("f8")
        u, v = components(speed, th)
        # a month has a value only where every one of its days has: a month of some of its days is not the
        # month's mean
        whole = np.isfinite(speed).all(axis=0) & np.isfinite(th).all(axis=0)
        with np.errstate(invalid="ignore"):
            ub, vb, sb = (np.where(whole, x.sum(axis=0) / float(b - a), np.nan) for x in
                          (np.where(np.isfinite(u), u, 0.0), np.where(np.isfinite(v), v, 0.0),
                           np.where(np.isfinite(speed), speed, 0.0)))
        yield s, E._wind_values(CODES, ub, vb, sb, steadiness=steady)


# ---------------------------------------------------------------------------
#  the run, without arcpy
# ---------------------------------------------------------------------------
def past_the_end(source):
    """A test of an error: True where it is gridMET's server saying that it holds NONE of the days that were
    asked for. A span of days that begins within gridMET's record and runs past its end comes back with the
    days there are; one that lies wholly past the end is refused with HTTP 400 and the words "does not
    intersect actual time range" (seen 29 December 2026, for a day two days after the newest). The first date
    of a run is never before gridMET's first day, so those words can only mean days that are not there YET:
    they are written without values, as the days past the end of a longer span are."""
    def test(error):
        return (source.family == "gridmet" and getattr(error, "status", None) == 400
                and "does not intersect actual time range" in str(error))
    return test


MOST_WORDS = ("The most requests of one run may be set to {} at the most. A run asks one provider for everything "
              "it needs, and the providers' servers are free services that many people share: get more than that "
              "in several runs, on different days.".format(n0(MOST_REQUESTS)))


def expected_seconds(requests, pause=PAUSE, source=None):
    """A plain guess at how long the requests of a run take: a few seconds each, and the pause. Of NASA POWER's
    store, whose objects come some at a time and without a pause, a quarter of a second each (96 objects of
    days came in 8.4 seconds with eight at a time on 29 December 2026; with four it was not timed)."""
    if source is not None and source.family == "power":
        return 4.0 + requests * 0.25
    return requests * (pause + 6.0)


def power_object_words(time_step):
    """What one object of NASA POWER's store holds, in words, from the arrangement this tool knows."""
    if time_step == STEP_MONTHLY:
        t, y, x = STORE_MONTHS.chunks
        whole = "every month of the record" if t >= STORE_MONTHS.length else "{} years of months".format(n0(t // 12))
        return "{} for a block of {} by {} cells".format(whole, y, x)
    t, y, x = STORE_MERRA2.chunks
    return "about {} years of days for a block of {} by {} cells".format(int(round(t / 365.25)), y, x)


def power_part_words(time_step):
    """About how many days (or months) one of the parts holds that an object is packed in, in words, from the
    arrangement this tool knows."""
    _t, y, x = (STORE_MONTHS if time_step == STEP_MONTHLY else STORE_MERRA2).chunks
    return "about {} {}".format(n0(int(round(POWER_BLOCK / float(y * x * 4)))),
                                "months" if time_step == STEP_MONTHLY else "days")


def download_why_words(time_step, download, size, parted=(0, 1)):
    """Why a run of NASA POWER downloads much more than its file holds, or "" where it does not (a download no
    more than twice the file before compression needs no explaining). Said beside the two sizes wherever both
    are given: 825 KB for the file beside 62.1 MB to download read as a contradiction (Jeff, 29 December
    2026). ``parted``: (the objects of the run that are read in part, those read whole)."""
    if download <= 2 * size:
        return ""
    what = "months" if time_step == STEP_MONTHLY else "days"
    keeps = "keeps the {} and cells of the request and discards the rest.".format(what)
    parts, wholes = parted
    if not parts:
        return ("NASA POWER's store is read in whole objects where the dates of a request are more than half of "
                "the {} an object holds, as here, and one object holds {}. The tool {}".format(
                    what, power_object_words(time_step), keeps))
    lead = ("NASA POWER's store keeps its values in objects, each of which holds {} and is packed in parts of "
            "{}.".format(power_object_words(time_step), power_part_words(time_step)))
    if not wholes:
        return "{} The tool reads the parts that hold the dates of the request, {}".format(lead, keeps)
    return ("{} The tool reads the parts that hold the dates of the request, or the whole object where the dates "
            "are more than half of its {}; it {}".format(lead, what, keeps))


def parts_words(parted):
    """Why a run takes more requests than it has objects, or "": an object read in part takes two."""
    parts, wholes = parted
    if not parts:
        return ""
    two = "first the table of its parts, then the parts that hold the dates"
    if not wholes:
        if parts == 1:
            return "The object of the store is read in part, in two requests: {}.".format(two)
        return "Each of the {} objects of the store is read in part, in two requests: {}.".format(n0(parts), two)
    return ("Of the {} objects of the store, {} read in part, in two requests each ({}), and {} whole, in "
            "one.".format(n0(parts + wholes), "one is" if parts == 1 else n0(parts) + " are", two,
                          "one" if wholes == 1 else n0(wholes)))


def second_try_words(tries, wait, failure):
    """What the report says of requests that were made a second time, so that its count of requests explains
    itself: a second try is one request more than the look counted."""
    if tries == 1:
        lead = "One of those requests was a second try, made {} after the first try failed.".format(span(wait))
    else:
        lead = "{} of those requests were second tries, made {} after the first tries failed.".format(
            n0(tries), span(wait))
    return "{} The first failure: {}".format(lead, failure) if failure else lead


def asks_first(source, requests, download, seconds):
    """True where the add-in's window asks before it starts such a run. Of a provider's service, which is
    asked one request at a time: a run of more than ASK_ABOVE requests. Of NASA POWER's store, whose requests
    are many and small: a run that would download more than ASK_ABOVE_BYTES or, as a rough figure, take longer
    than ASK_ABOVE_SECONDS. (Until 30 December 2026 it was the count of the store as well, and a run of 153
    requests and 2.5 MB was asked about as if it were a large one.)"""
    if source.family == "power":
        return download > ASK_ABOVE_BYTES or seconds > ASK_ABOVE_SECONDS
    return requests > ASK_ABOVE


def too_many_words(source, requests, limit, at_most, seconds, download):
    """Why a run that would take more requests than its limit does not start, and what to do."""
    lead = "The run would take {}{} requests to {}, more than the limit of {}. {}".format(
        "up to " if at_most else "", n0(requests), source.whose, n0(limit), source.asked)
    if source.family == "power":
        size = ("the objects are fetched {} at a time, and a run of this size is about {} and about {} to "
                "download".format(TOGETHER_WORDS.get(POWER_TOGETHER, POWER_TOGETHER), span(seconds),
                                  size_words(download)))
        if limit >= MOST_REQUESTS:
            return ("{} That limit is the highest there is. Give a smaller study area, or get the study area in "
                    "parts, in several runs: {}.".format(lead, size))
        return "{} Give a smaller study area, or raise the limit, which can be as high as {}: {}.".format(
            lead, n0(MOST_REQUESTS), size)
    return ("{} Give a smaller study area, fewer dates or the monthly time step, or raise the limit: the requests "
            "go out one at a time, and a run of this size is about {}.".format(lead, span(seconds)))


def _range_words(source, time_step, info):
    kind = {STEP_DAILY: "daily values", STEP_3DAY: "3-day composites", STEP_MONTHLY: "monthly values"}[time_step]
    if time_step == STEP_MONTHLY:
        a, b = info["first"].strftime("%Y-%m"), info["last"].strftime("%Y-%m")
    else:
        a, b = info["first"].date().isoformat(), info["last"].date().isoformat()
    return kind, a, b


def check_span(source, time_step, steps, info):
    """Raises WindError when the time steps are not all within what a dataset of NOAA's holds today."""
    kind, a, b = _range_words(source, time_step, info)
    if time_step == STEP_MONTHLY:
        lo, hi = (info["first"].year, info["first"].month), (info["last"].year, info["last"].month)
    else:
        lo, hi = info["first"].date(), info["last"].date()
    first, last = _key_of(steps[0], time_step), _key_of(steps[-1], time_step)
    if first < lo or last > hi:
        if time_step == STEP_3DAY:
            extra = (" A 3-day step is named by its first day and NOAA's composite by its middle day: the first "
                     "date may be no earlier than {}, and the last no later than {}.".format(
                         (lo - datetime.timedelta(days=1)).isoformat(), (hi + datetime.timedelta(days=1)).isoformat()))
        else:
            extra = ""
        raise WindError("{} has {} from {} to {} on NOAA's server today: give dates within that span.{}".format(
            source.name, kind, a, b, extra))


def build(out_nc, box, source=None, time_step=STEP_DAILY, date_from=None, date_to=None, max_gb=DEFAULT_MAX_GB,
          max_requests=None, service=None, say=None, warn=None, step=None, cancelled=None,
          area_words=None, today=None, work_folder=None, plan_only=False, layer_callers=None):
    """Fetches the wind and writes the netCDF file. ``box`` is the study area's rectangle (west, south, east,
    north, in degrees). Returns a dict that describes what was written.

    With ``plan_only`` nothing is asked of anyone and nothing is written: the run stops when it knows what it
    would ask for, and returns that (time steps, cells, requests, size). A plan needs no output file.

    ``max_requests``: a run that would take more requests stops before it asks anything. When it is not given
    (None), it is the source's own: DEFAULT_MAX_REQUESTS of gridMET's and NOAA's servers, STORE_MAX_REQUESTS of
    NASA POWER's store.

    A file of the output's name that is already there is replaced only when the new file is whole
    (``prism_climate.put_in_place``); until then nothing is done to it. ``layer_callers(path)`` gives what
    names the layers that show a file and what removes them (``prism_climate.layer_callers``)."""
    import numpy as np

    say = say or (lambda text: None)
    warn = warn or (lambda text: None)
    step = step or (lambda percent, text: None)
    cancelled = cancelled or (lambda: False)
    today = today or datetime.date.today()

    if out_nc or not plan_only:
        why = P.check_output(out_nc)
        if why:
            raise WindError(why)
    src = source_from(source)
    if time_step not in TIME_STEPS:
        raise WindError("The time step must be one of: {}.".format(", ".join(TIME_STEPS)))
    reason = src.reason(time_step)
    if reason:
        raise WindError(reason)
    if date_from is None or date_to is None:
        raise WindError("Give the first and the last date.")
    first, last = as_date(date_from), as_date(date_to)
    if last < first:
        raise WindError("The last date is before the first date.")
    monthly = time_step == STEP_MONTHLY
    begins = src.first.replace(day=1) if monthly else src.first
    if first < begins:
        raise WindError("{} begins on {}: give a first date no earlier than that.".format(
            src.name, src.first.isoformat()))
    if src.last is not None and last > (_month_after(src.last) - datetime.timedelta(days=1) if monthly else src.last):
        raise WindError("{} ends on {}: give a last date no later than that. It is a historic source, and no "
                        "newer values will come.".format(src.name, src.last.isoformat()))
    if last > today:
        raise WindError("The last date is after today.")
    try:
        g_limit = float(max_gb)
        r_limit = src.max_requests if max_requests is None else int(max_requests)
    except (TypeError, ValueError):
        raise WindError("The largest output file and the most requests must be numbers.")
    if g_limit <= 0 or r_limit < 1:
        raise WindError("The largest output file must be greater than zero, and the most requests at least 1.")
    if r_limit > MOST_REQUESTS:
        raise WindError(MOST_WORDS)

    window = window_for_box(src, box)
    steps = plan_steps(time_step, first, last)
    variables = variables_for(src, time_step)
    stored = src.family == "power"                           # read from a store of objects, not asked of a service
    download, at_most, parted = 0, False, (0, 0)
    if stored:
        chunks = None                                        # known when the store has said what it holds
        looks, objects, download, at_most, parted = power_count(window, steps, time_step, today)
        requests = looks + objects
    else:
        chunks = plan_requests(src, window, steps, time_step)
        looks = len(src.sets[time_step]) if src.family == "erddap" else 0     # what NOAA's datasets hold is asked first
        requests = looks + sum(len(c.asks) for c in chunks)
    size = output_bytes(steps, window, variables)
    seconds = expected_seconds(requests, source=src)
    why = download_why_words(time_step, download, size, parted) if stored else ""
    summary = {
        "source": src.label, "source_name": src.name, "source_key": src.key, "time_step": time_step,
        "window": window, "cols": window.cols, "rows": window.rows,
        "west": window.west, "east": window.east, "south": window.south, "north": window.north,
        "periods": len(steps), "first": steps[0].label, "last": steps[-1].label,
        "variables": [v.code for v in variables], "notes": {v.code: v.note for v in variables},
        "requests_planned": requests, "requests_at_most": at_most, "download_bytes": download,
        "ask_first": asks_first(src, requests, download, seconds), "max_requests": r_limit,
        "pace": src.pace, "asked_of": src.asked_of, "fewer": src.fewer, "download_why": why,
        "objects_in_part": parted[0], "objects_whole": parted[1], "parts_words": parts_words(parted),
        "bytes_before_compression": size,
        "expected_seconds": seconds, "area_words": area_words,
        "path": out_nc, "citation": src.citation, "run_date": today.isoformat(),
    }
    if time_step == STEP_3DAY:
        left = (last - (steps[-1].end - datetime.timedelta(days=1))).days
        if left:
            say("The last {} of the dates given {} in no 3-day step: the steps run from {} to {}.".format(
                "day" if left == 1 else "{} days".format(left), "is" if left == 1 else "are",
                steps[0].start.isoformat(), (steps[-1].end - datetime.timedelta(days=1)).isoformat()))
    count = "One request" if requests == 1 else "{} requests".format(n0(requests))
    if at_most:
        count = "At the most " + count[:1].lower() + count[1:]
    together, after = TOGETHER_WORDS.get(POWER_TOGETHER, POWER_TOGETHER), ""
    if stored and why:
        # the file and the download are said apart, with the reason the one is so much more than the other
        how = " (about {}, {} at a time)".format(span(seconds), together)
        after = " The download is {} {}, much more than the file will hold: {}".format(
            "up to" if at_most else "about", size_words(download), why)
    elif stored:
        how = " (about {}, {} at a time, and about {} to download)".format(
            span(seconds), together, size_words(download))
    else:
        how = "" if requests < 4 else " (about {}, one at a time)".format(span(seconds))
    if stored and parts_words(parted):
        after = " " + parts_words(parted) + after
    say("{}, {}: {} on {} by {} cells of the source ({:.3f} to {:.3f} degrees of longitude, {:.3f} to {:.3f} of "
        "latitude). {} to {}{}. The file would hold {} before compression.{}".format(
            src.name, time_step.lower(),
            "one time step ({})".format(steps[0].label) if len(steps) == 1
            else "{} time steps ({} to {})".format(n0(len(steps)), steps[0].label, steps[-1].label),
            n0(window.cols), n0(window.rows), window.west, window.east, window.south, window.north,
            count, src.whose, how, size_words(size), after))
    if window.lon_centers()[-1] >= 180.0:
        say("The cells of the file lie across the 180th meridian: its longitudes run on past 180, to "
            "{}.".format(E._lon_words(window.lon_centers()[-1])))
    cut = cut_words(window, src)
    if cut:
        say(cut)
    if size > g_limit * 1024 ** 3:
        raise WindError("The file would hold {} before compression, more than the limit of {} GB. Give a "
                        "smaller study area, fewer dates or a longer time step, or raise the limit.".format(
                            size_words(size), E._num(g_limit)))
    if requests > r_limit:
        raise WindError(too_many_words(src, requests, r_limit, at_most, seconds, download))
    if plan_only:
        step(100, "Done.")
        summary["planned_only"] = True
        summary["requests"] = requests
        return summary

    if P.in_use(out_nc):
        # A file that is to be replaced and is open in a program is said BEFORE anything is asked for. Layers
        # that the run can take out of the map at its end do not stop it; anything else does.
        holders, release = layer_callers(out_nc) if layer_callers else ((lambda: []), None)
        showing = holders()
        if not showing or release is None:
            raise WindError(P.held_words(out_nc, showing, "asked of " + src.whose))
        say("{} is shown by {} ({}). When the new file is whole, the run removes {}, puts the new file in the "
            "earlier one's place and adds the new file's layers. Until then the earlier file and its layers "
            "are as they were.".format(
                out_nc, "one layer" if len(showing) == 1 else "{} layers".format(n0(len(showing))),
                "; ".join(showing), "it" if len(showing) == 1 else "them"))

    # the objects of NASA POWER's store come some at a time and without a pause between them
    service = service or Service(pause=0.0 if stored else PAUSE)
    own_work = work_folder is None
    work = work_folder or tempfile.mkdtemp(prefix="gridded_wind_")
    part = "{}.{}.part".format(out_nc, uuid.uuid4().hex[:8])
    total = [max(1, requests)]
    done = [0]
    gone = [0, 0]                                            # objects of a store that were not there, and all asked for
    parted_now = [0, 0, 0]                                   # objects read in part, read whole, and of those that
    #                                                          were to be read in part, the ones read whole
    ds = None

    def at():
        return 2.0 + 93.0 * min(1.0, done[0] / float(total[0]))

    def waiting(lead):
        def tell(left, error):
            step(at(), "{}: {} was busy; asking once more in {}...".format(lead, src.whose, E.clock_words(left)))
        return tell

    def one(words):
        """Says which request is being made, and gives what is said while a busy server is waited for."""
        lead = "Request {} of {} ({})".format(done[0] + 1, n0(total[0]), words)
        step(at(), lead + "...")
        return waiting(lead)

    def fetch_pieces(need):
        """Fetches objects of NASA POWER's store, some at a time: {id of an object's request: its file, or
        None for an object the store does not have}."""
        first_done = done[0]
        largest = max(a.arranged.arrays[a.name]["bytes"] for a in need) + 65536
        items, upto, planned = [], [], 0
        for i, ask in enumerate(need):
            dest = os.path.join(work, "object_{}.bin".format(first_done + i + 1))
            # an object that is read in part takes two requests (fetch_piece)
            items.append((ask.url, dest, lambda p, a=ask: piece_whole(p, a, src.whose),
                          lambda once, d, a=ask: fetch_piece(once, a, d, src.whose, largest), ask.requests))
            planned += ask.requests
            upto.append(planned)

        def told(n):
            done[0] = first_done + n
            if n < planned:
                k = next(i for i, m in enumerate(upto) if m > n)
                step(at(), "Request {} of {} ({})...".format(done[0] + 1, n0(total[0]), need[k].words))

        told(0)
        lead = "Requests {} to {} of {}".format(first_done + 1, first_done + planned, n0(total[0]))
        absent = service.fetch_together(items, src.whose, cancelled, told, waiting(lead),
                                        expected=lambda e: getattr(e, "status", None) == 404,
                                        together=POWER_TOGETHER, limit=largest)
        done[0] = first_done + planned
        gone[0], gone[1] = gone[0] + len(absent), gone[1] + len(need)
        for a in need:
            if a.url not in absent:
                parted_now[0 if a.held is not None else 1] += 1
                if a.by_parts and a.held is None:
                    parted_now[2] += 1
        return {id(a): (None if a.url in absent else item[1]) for a, item in zip(need, items)}

    try:
        # what NOAA's datasets hold today, and their own words on their use
        infos = []
        if src.family == "erddap":
            for dataset, _names in src.sets[time_step]:
                infos.append(erddap_info(service, src, dataset, cancelled, one("what NOAA holds")))
                done[0] += 1
            for info in infos:
                check_span(src, time_step, steps, info)
        terms, terms_changed = terms_of(src, infos)
        fetched = may_change_words(src, today)
        models = ""
        if stored:
            # what NASA POWER's store holds today and how it is arranged, asked of the store itself; and then the
            # objects of the run, which the look before could only count by the arrangement it knew
            layouts, ends = power_look(service, src, steps, time_step, cancelled, one, done)
            chunks, pieces = power_chunks(window, steps, time_step, layouts, ends)
            total[0] = max(1, done[0] + sum(a.requests for a in pieces))
            if total[0] > r_limit:
                raise WindError(too_many_words(
                    src, total[0], r_limit, False, expected_seconds(total[0], source=src),
                    sum(a.about_bytes for a in pieces) + power_look_bytes(l.store for l in layouts.values())))
            models, changing = power_models(chunks, time_step, ends)
            if changing:
                fetched = "{} The values of this file were fetched on {}.".format(changing, today.isoformat())
            if time_step != STEP_MONTHLY and (changing or any(not c.asks for c in chunks)):
                say("NASA POWER holds days to {} today, and its days from the MERRA-2 model end on {}. {}".format(
                    max(ends.values()).isoformat(), ends["merra2"].isoformat(), models))

        shape = P.chunk_shape(len(steps), window.rows, window.cols)
        seen = {v.code: {"n": 0, "sum": 0.0, "sum2": 0.0, "min": None, "max": None} for v in variables}
        attributes = {
            "Conventions": "CF-1.8",
            "title": "{} {} wind at 10 m".format(src.name, time_step.lower()),
            "source": "{}. {}".format(src.name, src.kind),
            "institution": src.institution,
            "references": " ".join([src.citation] + [b for _a, b in src.links]),
            "license": terms,
            "history": "{}: written by the Gridded Wind Data tool of Wildlife and Forestry Tools for ArcGIS "
                       "Pro".format(today.isoformat()),
            "made_with": MADE_WITH,
            "wind_source": src.label,
            "time_step": time_step,
            "days_of_the_source": src.days,
            "how_the_direction_was_obtained": src.direction,
            "comment": "The cells are the source's own, not resampled, with one more cell all round the study "
                       "area. Cells and time steps without a value hold -9999.",
        }
        if models:
            attributes["models_of_the_time_steps"] = models
        if fetched:
            attributes["values_that_may_change"] = fetched
        for i, info in enumerate(infos):
            for key in ("title", "license", "references", "acknowledgement"):
                if info.get(key):
                    attributes["noaa_dataset_{}_{}".format(i + 1, key)] = info[key]
            attributes["noaa_dataset_{}_id".format(i + 1)] = info["dataset"]
        ds = _create(part, window, variables, src, time_step, shape, attributes)
        ds.variables["time"][:] = np.array([_days(s.start) for s in steps])
        ds.variables["time_bnds"][:] = np.array([[_days(s.start), _days(s.end)] for s in steps])

        missing, not_held, written = [], [], 0
        not_yet = past_the_end(src)
        last_use = {}                                            # the last chunk that takes values from a request
        for n, chunk in enumerate(chunks):
            for ask in chunk.asks:
                last_use[id(ask)] = n
        have = {}                                                # of a store: the file of every object fetched
        for n, chunk in enumerate(chunks):
            held = [False] * len(chunk.keys)                     # the moments an answer holds, with or without values
            block = {k: np.full((len(chunk.keys), window.rows, window.cols), np.nan, dtype="f4")
                     for k in chunk.needs}
            got = {k: np.zeros((window.rows, window.cols), dtype=bool) for k in chunk.needs}
            if stored:
                need = [a for a in chunk.asks if id(a) not in have]
                if need:
                    have.update(fetch_pieces(need))
                for ask in chunk.asks:
                    if cancelled():
                        raise Cancelled()
                    place(piece_answer(have[id(ask)], ask, chunk, window, src.whose), ask, chunk, window, block,
                          got, time_step, held)
                    if last_use[id(ask)] == n and have[id(ask)]:
                        E._remove(have[id(ask)])
                if not chunk.asks:                               # moments the store does not hold yet: no values
                    for k in chunk.needs:
                        got[k][:] = True
            for ask in ([] if stored else chunk.asks):
                dest = os.path.join(work, "answer_{}.nc".format(done[0] + 1))
                try:
                    service.fetch(ask.url, dest, src.whose, cancelled, one(ask.words),
                                  check=lambda p: not_whole(p, src.whose), expected=not_yet)
                except WindError as e:
                    if not not_yet(e):
                        raise
                    for key in ask.names.values():               # none of these days is there yet: no values
                        got[key][:] = True
                    done[0] += 1
                    continue
                try:
                    place(read_answer(dest, ask.layout, list(ask.names), src.whose), ask, chunk, window, block,
                          got, time_step, held)
                finally:
                    E._remove(dest)
                done[0] += 1
            for k in chunk.needs:
                if not got[k].all():
                    raise WindError("{} sent {} of the {} cells that were asked for ({}). Nothing was written. "
                                    "Try again later; if it happens again, please report it.".format(
                                        src.whose, n0(int(got[k].sum())), n0(got[k].size), _span_words(chunk.steps)))
            for i, (s, values) in enumerate(step_values(chunk, block, src, time_step)):
                if cancelled():
                    raise Cancelled()
                any_value = False
                for v in variables:
                    a = values[v.code]
                    ok = np.isfinite(a)
                    count_ok = int(ok.sum())
                    if count_ok:
                        any_value = True
                        x = a[ok]
                        t = seen[v.code]
                        t["n"] += count_ok
                        t["sum"] += float(x.sum())
                        t["sum2"] += float((x * x).sum())
                        t["min"] = float(x.min()) if t["min"] is None else min(t["min"], float(x.min()))
                        t["max"] = float(x.max()) if t["max"] is None else max(t["max"], float(x.max()))
                    ds.variables[v.code][chunk.first + i] = np.where(ok, a, FILL).astype("f4")
                if not any_value:
                    missing.append(s.label)
                    # NOAA's datasets have one moment for each time step, in the order of the steps
                    if src.family == "erddap" and not held[i]:
                        not_held.append(s.label)
                written += 1
            del block
        ds.close()
        ds = None
        release = layer_callers(out_nc)[1] if layer_callers else None
        path, removed = P.put_in_place(part, out_nc, release)
    except BaseException:
        if ds is not None:
            try:
                ds.close()
            except Exception:                                    # noqa: BLE001
                pass
        E._remove(part)
        raise
    finally:
        if own_work:
            shutil.rmtree(work, ignore_errors=True)

    out = dict(summary)
    out.update({"asked": out_nc, "path": path, "removed_layers": removed, "missing": missing,
                "not_held": not_held, "terms": terms, "may_change": fetched, "models": models,
                "requests": service.requests, "downloaded_bytes": service.bytes, "waited": service.seconds,
                "second_tries": service.second_tries, "first_failure": service.first_failure,
                "retry_wait": service.retry_wait,
                "noaa": infos, "ranges": {}})
    for v in variables:
        r = P.value_range(seen[v.code])
        if r:
            out["ranges"][v.code] = r
    P.write_statistics(path, out["ranges"])
    out["bytes"] = os.path.getsize(path)
    for words in missing_words(src, time_step, missing, not_held, len(steps)):
        warn(words)
    if gone[0]:
        # Zarr's rule, which is followed; but NASA POWER has wind for every cell it has, so it is said
        warn("{} did not have {} of the {} objects this run asked for (HTTP 404). In a store of this kind an object "
             "that is not there means no values, so the cells and time steps of {} were written without values. "
             "That was not seen when this tool was written: if time steps that NASA POWER should have are empty, "
             "please report it.".format(src.whose, n0(gone[0]), n0(gone[1]),
                                        "that object" if gone[0] == 1 else "those objects"))
    out["objects_absent"] = gone[0]
    out["objects_in_part"], out["objects_whole"] = parted_now[0], parted_now[1]
    if parted_now[2]:
        # not a fault of the run: the values are the same. It is said because the run downloaded more than the
        # look before it gave, and because it means the store is no longer packed as this tool knows it.
        say("{} of the objects that were to be read in part {} read whole: {} did not give {} in part as this "
            "tool knows it (an object that changed while it was read, or one that is packed in another way). "
            "The values are the same; the run downloaded more than was said before it. If it happens in every "
            "run, please report it.".format(
                "One" if parted_now[2] == 1 else n0(parted_now[2]), "was" if parted_now[2] == 1 else "were",
                src.whose, "it" if parted_now[2] == 1 else "them"))
    if terms_changed:
        warn(terms)
    if not out["ranges"]:
        # where the server holds none of the time steps, the place is not the reason
        warn("No cell of the study area has a value in any time step. {}".format(
            "" if len(not_held) == len(steps) else src.empty).strip())
    step(100, "Done.")
    return out


def missing_why(source, time_step):
    """Why a time step may hold no value, source by source."""
    if source.family == "power":
        return ("NASA POWER adds a day some days after it has passed, and a month after the month is over: "
                "a time step it does not hold yet has no values.")
    if source.family == "gridmet":
        if time_step == STEP_MONTHLY:
            return ("A month has a value only where gridMET has every one of its days, so the month that is "
                    "not over yet has none. " + source.empty)
        return "gridMET adds a day about two days after it has passed. " + source.empty
    if source.key == "blended":
        return source.empty
    return ("A satellite does not pass over every place in every time step, and a day on which it sent "
            "nothing has no composite. " + source.empty)


def may_change_words(source, today):
    """For a source whose newest values the provider may still change: its words on that, with the day the
    values of this run were fetched, which is what tells a reader whether they have been replaced since.
    Empty for the other sources."""
    words = getattr(source, "changes", "")
    if not words:
        return ""
    return "{} The values of this file were fetched on {}.".format(words, today.isoformat())


def starts_sentence(words):
    """Words that begin a sentence: with a capital, except a name that is written without one (gridMET)."""
    return words if words.startswith("gridMET") else words[:1].upper() + words[1:]


def missing_words(source, time_step, missing, not_held, total, most=6):
    """The sentences about the time steps that were written without a value, each one a paragraph of its
    own. Two cases are kept apart because their reasons differ: a time step that NOAA's dataset does not
    hold at all (seen 29 December 2026: NOAA's monthly Blended Sea Winds have no June 2025 and no September
    2025, with every other month of that year there), and a time step that the provider holds but that has
    no value in any cell of the study area. most: how many time steps are named (None: none of them)."""
    def named(labels):
        if most is None:
            return ""
        return ": {}{}".format(", ".join(labels[:most]),
                               "" if len(labels) <= most else ", and {} more".format(n0(len(labels) - most)))

    gone = [m for m in missing if m in set(not_held)]
    rest = [m for m in missing if m not in set(not_held)]
    out = []
    if gone:
        one = len(gone) == 1
        out.append("{} does not hold {} of the {} time steps{}. It has no values for {} in any place, and the "
                   "file holds {} without values.".format(
                       starts_sentence(source.whose), n0(len(gone)), n0(total), named(gone),
                       "that time step" if one else "those time steps", "it" if one else "them"))
    if rest:
        out.append("{} of the {} time steps {} no value in any cell{}. {}".format(
            n0(len(rest)), n0(total), "has" if len(rest) == 1 else "have", named(rest),
            missing_why(source, time_step)))
    return out


# ---------------------------------------------------------------------------
#  the run, in ArcGIS Pro
# ---------------------------------------------------------------------------
PAST_180 = "The longitudes of the file run on past 180 in the same way."


def study_area_box(layer=None, extent=None, notes=None):
    """The rectangle (west, south, east, north) on WGS 84 that holds a layer's features or an extent: the one
    of ERA5 Climate Data (``era5_climate.study_area_box``), with the same rules for a study area that lies
    across the 180th meridian."""
    try:
        return E.study_area_box(layer, extent, notes, past_180=PAST_180)
    except E.Era5Error as e:
        raise WindError(str(e))


def run(out_nc, **kwargs):
    """See ``_run``. Returns the dict of ``build``."""
    import arcpy

    try:
        auto = arcpy.env.autoCancelling
    except Exception:                                            # noqa: BLE001
        auto = None
    try:
        if auto is not None:
            arcpy.env.autoCancelling = False
        return _run(out_nc, **kwargs)
    finally:
        if auto is not None:
            try:
                arcpy.env.autoCancelling = auto
            except Exception:                                    # noqa: BLE001
                pass


def _run(out_nc, study_area=None, extent=None, messages=None, maps=None, own_layers=None, **choices):
    """``own_layers(path)`` gives the names of the layers that this session's earlier runs made from a file
    (the toolbox keeps them): in a script they are what holds a file open that the run is to replace."""
    import arcpy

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

    if out_nc or not choices.get("plan_only"):
        why = P.check_output(out_nc) or P.may_replace(out_nc)
        if why:
            raise WindError(why)
    notes = []
    box = study_area_box(study_area, extent, notes)
    for text in notes:
        say(text)

    def callers(path):
        names = own_layers(path) if callable(own_layers) else own_layers
        # (the group of an earlier run's layers goes with them when it is left empty: layers_as_group)
        return P.layer_callers(path, maps, names, empty_groups=True)

    choices.setdefault("layer_callers", callers)
    out = build(out_nc, box, say=say, warn=warn, step=step, cancelled=cancelled, **choices)
    if out.get("planned_only"):
        say("Nothing was asked of {} and no file was written: this was a look at what a run would ask "
            "for.".format(out["source_name"]))
        return out
    said, warned = P.replaced_notes(out)
    for text in said:
        say(text)
    for text in warned:
        warn(text)
    say("Wrote {}: {} for {} ({} to {}) on {} by {} cells, {}.".format(
        out["path"], ", ".join(out["variables"]),
        "one time step" if out["periods"] == 1 else "{} time steps".format(n0(out["periods"])),
        out["first"], out["last"], n0(out["cols"]), n0(out["rows"]), size_words(out["bytes"])))
    src = source_from(out["source"])
    say("{} was asked {} and sent {}; {} of the run was the wait for its answers.".format(
        starts_sentence(src.whose), "once" if out["requests"] == 1 else "{} times".format(
            n0(out["requests"])), size_words(out["downloaded_bytes"]), span(out["waited"])))
    if out.get("second_tries"):
        say(second_try_words(out["second_tries"], out["retry_wait"], out.get("first_failure")))
    say("Source: " + out["citation"])
    say(out.get("terms") or src.terms)
    if out.get("may_change"):
        say(out["may_change"])
    stamp_metadata(out, messages)
    return out


def metadata_parts(out):
    """The metadata that goes with the file, as a dict: title, tags, summary, description, credits and
    accessConstraints. Needs no arcpy."""
    src = source_from(out["source"])
    w, T, step = out["window"], out["periods"], out["time_step"]
    para = lambda head, text: "<p><b>{}</b> {}</p>".format(G.html_text(head), G.html_text(text))    # noqa: E731
    summary = "{} {} wind at 10 m: {}, on {} by {} cells of the source ({:.3f} to {:.3f} degrees of " \
              "longitude, {:.3f} to {:.3f} of latitude{}).".format(
                  src.name, step.lower(),
                  "one time step ({})".format(out["first"]) if T == 1
                  else "{} time steps ({} to {})".format(n0(T), out["first"], out["last"]),
                  n0(w.cols), n0(w.rows), w.west, w.east, w.south, w.north,
                  ", around " + out["area_words"] if out.get("area_words") else "")
    summary += " Written{} by the Gridded Wind Data tool of Wildlife and Forestry Tools for ArcGIS Pro.".format(
        " on " + out["run_date"] if out.get("run_date") else "")
    by_code = {v.code: v for v in variables_for(src, step)}
    items = []
    for code in out["variables"]:
        v = by_code.get(code)
        if v is None:
            continue
        r = (out.get("ranges") or {}).get(code)
        items.append("<b>{}</b> ({}), in {}. {}{}".format(
            G.html_text(v.label), G.html_text(code),
            G.html_text("no units (a ratio)" if v.units == "1" else v.units), G.html_text(v.note),
            "" if not r else G.html_text(" In this file its values run from {} to {}.".format(
                E.range_number(r["min"]), E.range_number(r["max"])))))
    noaa = []
    for info in out.get("noaa") or []:
        words = [G.html_text("Dataset {}{}.".format(info["dataset"], ": " + info["title"] if info.get("title")
                                                    else ""))]
        for key, head in (("license", "Its licence, in NOAA's words"), ("references", "Its references"),
                          ("acknowledgement", "Its acknowledgement")):
            if info.get(key):
                words.append(G.html_text("{}: {}".format(head, info[key])))
        words.append(G.html_link(dataset_page(src, info["dataset"])))
        noaa.append(" ".join(words))
    description = (
        "<p>" + G.html_text(
            "Wind at 10 m above the surface from {}, fetched by the Gridded Wind Data tool of Wildlife and "
            "Forestry Tools and written to one netCDF file with a time dimension. The cells are the source's "
            "own, not resampled, with one more cell all round the study area.".format(src.name)) + "</p>"
        + para("The source.", "{} {} Its cells: {} Its dates: {}".format(src.coverage, src.kind, src.cells,
                                                                       src.period))
        + para("The direction of the wind.", src.direction + " In this file the direction is always the one "
               "the wind comes FROM, in degrees clockwise from true north, and it is always worked out from "
               "the eastward and northward wind of the same time step.")
        + "<p><b>The variables.</b> " + G.html_text(
            "Each is one value for every cell at every time step. Cells without a value hold -9999.")
        + "</p>" + G.html_list(items)
        + para("Steadiness.", src.steadiness)
        + para("The dates.", time_note(src, step))
        + para("How the values were fetched.", src.asked)
        + ("" if not out.get("models") else para("The model each time step is from.", out["models"]))
        + ("" if not out.get("may_change") else para("Values that may change.", out["may_change"]))
        + ("" if not out.get("missing") else para(
            "Time steps without a value.", " ".join(missing_words(
                src, step, out["missing"], out.get("not_held") or [], T, most=None))))
        + para("Also in the file.", "The edges of every cell (lat_bnds, lon_bnds) and its true area in square "
               "kilometers (cell_area). " + AREA_WHY)
        + para("Source and credit.", out["citation"])
        + ("" if not noaa else "<p><b>NOAA's datasets, as they described themselves on the day of the "
                               "run:</b></p>" + G.html_list(noaa))
        + ("" if not src.links else "<p><b>Links to the source:</b></p>" + G.html_list(
            ["{}: {}".format(G.html_text(a), G.html_link(b)) for a, b in src.links])))
    return {
        "title": os.path.basename(out["path"]),
        "tags": ", ".join(["wind", "wind speed", "wind direction", src.name, "climate", "netCDF",
                           "multidimensional", "Wildlife and Forestry Tools"]),
        "summary": summary,
        "description": description,
        "credits": out["citation"],
        "accessConstraints": "<p>" + G.html_text(out.get("terms") or src.terms) + " " + " ".join(
            G.html_link(b) for _a, b in src.links) + "</p>",
    }


def stamp_metadata(out, messages=None):
    """Title, tags, summary, description, credits and use limitations beside the file (<file>.nc.xml). Never
    raises: metadata is a courtesy, not the result."""
    try:
        import arcpy

        parts = metadata_parts(out)
        md = arcpy.metadata.Metadata(out["path"])
        md.title = parts["title"]
        md.tags = parts["tags"]
        md.summary = parts["summary"]
        md.description = parts["description"]
        md.credits = parts["credits"]
        md.accessConstraints = parts["accessConstraints"]
        md.save()
    except Exception as e:                                       # noqa: BLE001
        if messages is not None:
            try:
                messages.addWarningMessage("Could not write the output's metadata: {}".format(e))
            except Exception:                                    # noqa: BLE001
                pass


# ---------------------------------------------------------------------------
#  the layers of a run, for the map
# ---------------------------------------------------------------------------
# Jeff, 30 December 2026: "When more than 2 layers are added to the map in a single run of the tool, put them
# in a group layer named according to the data source and date range. Expand the top layer so you see the
# legend, but the layers after that should be minimized."
#
# How it is done. In ArcGIS Pro the run makes a layer of each variable, saves each to a layer file (so that
# every definition is the one ArcGIS itself writes, with the stretch it took from the statistics beside the
# file), puts the definitions together as ONE layer file whose top is a group layer, and hands that file to
# ArcGIS as an output of the tool: ArcGIS adds the group to the map in one step. Simple Hypsometric Shading
# hands its group to ArcGIS in the same way. The layers made on the way are layers of the Python session,
# under names no layer of a map has, and they are removed again by NAME, which leaves the netCDF file alone
# and lets go of it (prism_climate.session_layers; measured again for this on 30 December 2026: removing by
# the layer OBJECT removes nothing). In a script outside ArcGIS Pro there is no map, and none of this is
# done: the run gives back the names of its layers, as it did before.
#
# Measured on that day, in a script, on a file of the test stand-in: a layer file made this way names the
# netCDF file by its whole path and the variable (and no temporary file), keeps the stretch with its lowest
# and highest value and the layer's time, and arcpy.mp reads the group with every layer sound. What ArcGIS
# Pro shows of it in the Contents pane was not seen by me.
# Jeff saw the group in ArcGIS Pro that day, in a run from the window: "The layer grouping looks great."
#
# The work itself is prism_climate's since later that day, when PRISM Climate Data and ERA5 Climate Data were
# given the same group ("Yes, change PRISM Climate Data and ERA5 Climate Data the same way."): see its section
# of the same name. What is here is this tool's own: the order of its layers and the name of its group.
GROUP_LAYERS_OVER = P.GROUP_LAYERS_OVER          # more layers than this in one run: one group layer for them
LAYERS_TOP_DOWN = ("ws10", "wd10", "steady10", "u10", "v10")     # in a group: the wind speed at the top
MONTH_WORDS = P.MONTH_WORDS
GROUP_FILE = "Gridded_wind_layers.lyrx"


def in_pro():
    """True inside ArcGIS Pro with a project open that has a map: where a run's layers go to a map."""
    return P.in_pro()


def layers_top_down(codes):
    """The variables of a file in the order of their layers in a group, top to bottom: the wind speed, the
    direction, the steadiness, then the eastward and the northward wind. A variable that is none of those
    follows them, in the order given."""
    codes = list(codes or [])
    return [c for c in LAYERS_TOP_DOWN if c in codes] + [c for c in codes if c not in LAYERS_TOP_DOWN]


def _day_words(d):
    return "{} {} {}".format(d.day, MONTH_WORDS[d.month - 1], d.year)


def group_name(source_name, time_step, first, last):
    """The name of a run's group layer: the source and the dates the file holds, 'NASA POWER, 30 Jan 2025 to
    2 Feb 2025'; with the monthly step, 'gridMET, Jan 2020 to Dec 2024'. ``first`` and ``last`` are the
    labels of the first and the last time step as a run gives them back ('2025-01-30', or '2025-01' of a
    month). A 3-day step is named by its first day, so its last day is two days later. The months are in
    English whatever the language of the computer, as in the groups of the fire tools."""
    try:
        if time_step == STEP_MONTHLY:
            (y0, m0), (y1, m1) = [(int(str(t)[:4]), int(str(t)[5:7])) for t in (first, last)]
            a, b = "{} {}".format(MONTH_WORDS[m0 - 1], y0), "{} {}".format(MONTH_WORDS[m1 - 1], y1)
        else:
            d0, d1 = datetime.date.fromisoformat(str(first)), datetime.date.fromisoformat(str(last))
            if time_step == STEP_3DAY:
                d1 += datetime.timedelta(days=2)
            a, b = _day_words(d0), _day_words(d1)
    except (TypeError, ValueError, IndexError):
        a, b = str(first), str(last)
    return "{}, {}".format(source_name, a if a == b else "{} to {}".format(a, b))


def free_name(name, taken):
    """``name``, or ``name (2)``, ``name (3)`` where a layer of the map has the name already."""
    return P.free_name(name, taken)


def map_layer_names():
    """The names of the layers of the active map of the project open in ArcGIS Pro; an empty set outside it."""
    return P.map_layer_names()


def group_document(name, definitions, head=None, token="run"):
    """The layer file of a run's group, as a dict to be written as JSON (prism_climate.group_document)."""
    return P.group_document(name, definitions, head, token, "gridded_wind_layers")


def layers_as_group(path, codes, stem, name, folder=None, taken=None):
    """The group layer file of a run: ``{"file": the layer file, "name": the group's name, "layers": the
    names of its layers from the top, "left": the variables no layer could be made of}``, or None where the
    run has too few layers for a group (GROUP_LAYERS_OVER or fewer), in which case nothing is left behind.

    ``path`` the netCDF file, ``codes`` its variables, ``stem`` what begins every layer's name (the file's
    name without .nc), ``name`` the group's name (``group_name``). ``folder`` and ``taken`` as in
    prism_climate.layers_as_group, which does the work. The layers are in this tool's order
    (``layers_top_down``): the wind speed at the top."""
    got = P.layers_as_group([(path, code, "{}_{}".format(stem, code)) for code in layers_top_down(codes)], name,
                            folder, taken, file_name=GROUP_FILE, prefix="gridded_wind_layers_")
    if got:
        got["left"] = [code for _path, code, _name in got["left"]]
    return got
