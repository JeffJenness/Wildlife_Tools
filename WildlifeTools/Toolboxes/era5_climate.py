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

"""ERA5 climate data for a study area, as one netCDF file.

ERA5 and ERA5-Land are reanalyses of the European Centre for
Medium-Range Weather Forecasts (ECMWF), given out by the Copernicus
Climate Change Service through its Climate Data Store. ERA5 covers the
whole globe, land and ocean, on cells of a quarter of a degree, by the
hour since 1940. ERA5-Land covers the land on cells of a tenth of a
degree, by the hour since 1950.

What the Climate Data Store gives, and what this engine does with it:

  * A request names a dataset, variables, years, months, days, hours and
    a rectangle, and is put in a QUEUE. The engine sends it, asks from
    time to time how it stands, and downloads the one file it makes.
    Most of a run's time is that wait, and nobody can say beforehand
    how long it is.
  * A request may not be larger than a limit of Copernicus's own. The
    engine asks Copernicus what each request costs against that limit
    (a question that needs no key) and cuts the request in two until
    every part fits. Seen on 4 December 2026: the cost counts the
    variables and the times asked for, not the size of the rectangle;
    a year of hourly values of two variables of ERA5 fits in one
    request, and the same of ERA5-Land takes four. So a long run of
    hours is many requests. A request is also cut where its file would
    be too large to read at once (a large study area), and a first or
    last month that is needed only in part is asked for by its days.
  * Every request needs the user's own key (a "personal access token"),
    which is read from Windows Credential Manager and sent to Copernicus
    and nowhere else, and it needs the dataset's licence to have been
    accepted by the user on Copernicus's own page. The engine NEVER
    accepts a licence: it says which page to go to.
  * Requests go one at a time. A request the user cancels is taken out
    of Copernicus's queue.

Wind (decided 4 December 2026). The mean wind speed of a day is not in
any ERA5 product, and the mean of a direction cannot be taken from
means of degrees. So for the wind the engine downloads the HOURLY
eastward and northward components (u and v) and works out, for every
day or month: the mean of the hourly speeds; the mean u and the mean v;
the direction the wind comes from, as the direction of that mean u and
v (the vector mean); and the steadiness, which is the speed of the mean
u and v divided by the mean speed (1 = always from one direction, 0 =
from all directions alike). Only the monthly means of ERA5 itself hold a
ready mean speed; there the engine uses Copernicus's own monthly values.

Every file that holds wind holds u and v at 10 m above the surface for
every cell and every time step, with the date of each step, the cells'
centers and edges, and missing values marked. That is what a calculation
of wave energy from wind and fetch needs.

The other variables (5 December 2026). What Copernicus's files hold was
measured on real downloads before any of this was written; the notes
are in the memory file era5-files-seen.md.

  * A value AT a time (a temperature, a pressure, a snow depth) is the
    mean, over a day, of its 24 hourly values. An AMOUNT (precipitation,
    evaporation, runoff, snowfall, snowmelt, sunlight) and a HIGHEST
    value (the gust) belong to the hour that ENDS at the time stamp, so
    a day takes the 24 stamps after its first one.
  * ERA5's hourly amounts are each hour's own. ERA5-Land's are running
    totals since 00 UTC: the engine takes them apart (``_amounts``).
  * Copernicus's monthly means hold an amount as the MEAN DAILY amount:
    times the days of the month, it is the month's total. A month is
    always a month of UTC, whatever the days' clock.
  * ERA5-Land's plain monthly product is wrong for the amounts of
    September 2022 to February 2024 (ECMWF's known issue; measured 43%
    off for precipitation). For those months the engine asks the monthly
    product by hour of day at 00:00, which ECMWF names as the remedy and
    which was measured right (``monthly_streams``).
  * A day's highest and lowest temperature are those of its 24 hourly
    temperatures, as ECMWF recommends, in both datasets.
  * The ocean waves are on cells of half a degree, so they go to a file
    of their own (``Piece``, ``waves_path``).
  * The values are written in common units or in the source's, as the
    user chooses (``units_from``); evaporation keeps Copernicus's sign.
  * How long a run will wait is estimated from what Copernicus says each
    request costs (``expected_wait``): a rough figure, said as one.

The netCDF file is laid out as the PRISM Climate Data tool's file is:
the cells are the source's own, never resampled, with one more cell all
round the study area; lat_bnds, lon_bnds and cell_area are there; the
data are chunked in blocks of dates and of cells.

Only the Python standard library, numpy and netCDF4 are used here;
arcpy is touched only by ``run`` (the study area, the progress bar, the
metadata). All of them ship with ArcGIS Pro.
"""

import calendar
import datetime
import http.client
import json
import math
import os
import shutil
import socket
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

import gbif_occurrences as G
import prism_climate as P

API = "https://cds.climate.copernicus.eu/api"
SITE = "https://cds.climate.copernicus.eu"
HOW_TO = SITE + "/how-to-api"
USER_AGENT = G.USER_AGENT
CREDENTIAL_TARGET = "JennessWildlifeTools.Copernicus"
KEY_ENV = "ECMWF_DATASTORES_KEY"     # the variable Copernicus's own Python client reads
FILL = -9999.0
DEFAULT_MAX_GB = 5.0
DEFAULT_WAIT_MINUTES = 120           # the longest one request is waited for
LONG_WAIT_MINUTES = 15               # a run expected to wait longer than this is warned of (Jeff, 5 December 2026)
# A failure that may pass (Copernicus busy or out of service, a dropped connection, no answer in time) no longer
# ends a run whose request is already with Copernicus (Jeff, 25 December 2026; independent review). The QUESTIONS
# about such a request go on being asked; the SENDING of a request is never repeated; nothing goes on after
# Copernicus says it is limiting requests (429).
QUESTION_TIMEOUT = 20                # seconds a question about a request may take before it counts as unanswered
GIVE_UP_AFTER = 600.0                # seconds of unanswered questions after which the run stops (Jeff: ten minutes)
TROUBLE_WAITS = (5, 10, 15, 20, 30)  # seconds before an unanswered question is asked again; the last is repeated
FETCH_TRIES = 3                      # times the file of a finished request is downloaded before the run gives up
FETCH_WAITS = (5, 15)                # seconds before the second and the third download
MADE_WITH = "Wildlife and Forestry Tools for ArcGIS Pro: ERA5 Climate Data"

WGS84_A = 6378137.0
WGS84_INV_F = 298.257223563
WGS84_WKT = ('GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984",SPHEROID["WGS_1984",6378137.0,298.257223563]],'
             'PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]]')

n0 = G.n0
span = G.span
size_words = G.size_words
Cancelled = G.Cancelled


class Era5Error(Exception):
    """A failure the user can act on; shown without a traceback. ``passing`` marks a failure that may be over
    in a moment (Copernicus busy or out of service, a dropped connection, no answer in time); ``cause`` is the
    failure in a few words, without advice, for a message that says what the tool does about it."""

    def __init__(self, message, status=0, passing=False, cause=None):
        Exception.__init__(self, message)
        self.status = status
        self.passing = bool(passing)
        self.cause = cause or str(message)


# ---------------------------------------------------------------------------
#  what can be asked for
# ---------------------------------------------------------------------------
SET_ERA5, SET_LAND = "ERA5", "ERA5-Land"
STEP_HOURLY, STEP_DAILY, STEP_MONTHLY = "Hourly", "Daily", "Monthly"
TIME_STEPS = [STEP_DAILY, STEP_MONTHLY, STEP_HOURLY]
KIND_HOURLY, KIND_MONTHLY = "hourly", "monthly"

SETS = {
    SET_ERA5: {
        "per_degree": 4,
        "first": datetime.date(1940, 1, 1),
        KIND_HOURLY: "reanalysis-era5-single-levels",
        KIND_MONTHLY: "reanalysis-era5-single-levels-monthly-means",
        "comment": "Global, land and ocean. Cells of a quarter of a degree. From 1940.",
    },
    SET_LAND: {
        "per_degree": 10,
        "first": datetime.date(1950, 1, 1),
        KIND_HOURLY: "reanalysis-era5-land",
        KIND_MONTHLY: "reanalysis-era5-land-monthly-means",
        "comment": "Land only. Cells of a tenth of a degree. From 1950.",
    },
}
DATASETS = [SET_ERA5, SET_LAND]

# ---------------------------------------------------------------------------
#  how Copernicus asks for its data to be cited
# ---------------------------------------------------------------------------
# Copernicus asks everyone who uses its data to cite the dataset's entry in its catalogue AND the data, and
# gives the wording of both for every dataset: the "Citation and attribution" block of the dataset's page (the
# public record of a dataset, /api/catalogue/v1/collections/<id>, links to it as rel="layout"; its guidance is
# the page "How to acknowledge and cite a Climate Data Store (CDS) catalogue entry and the data published as
# part of it"). The wording below is Copernicus's own, letter for letter, as that block gave it on 5 December
# 2026, without the closing "(Accessed on DD-MMM-YYYY)": a run puts its own day there. Each pair is (the
# catalogue entry, the data). Jeff, 5 December 2026: every output's metadata and the run's report carry them.
# A pair is used only while the DOI in the catalogue's record of the dataset is the DOI of the pair: after a
# change at Copernicus a run names the dataset's page instead of giving wording that may be out of date.
CITED_AS_OF = "5 December 2026"
_CDS_WORDS = "Copernicus Climate Change Service (C3S) Climate Data Store (CDS)"
_ERA5_AUTHORS = ("Hersbach, H., Bell, B., Berrisford, P., Biavati, G., Hor\u00e1nyi, A., Mu\u00f1oz Sabater, J., "
                 "Nicolas, J., Peubey, C., Radu, R., Rozum, I., Schepers, D., Simmons, A., Soci, C., Dee, D., "
                 "Th\u00e9paut, J-N.")
CITATIONS = {
    "reanalysis-era5-single-levels": (
        "Copernicus Climate Change Service (2023): ERA5 hourly data on single levels from 1940 to present. "
        + _CDS_WORDS + ". DOI: 10.24381/cds.adbb2d47",
        _ERA5_AUTHORS + " (2023): ERA5 hourly data on single levels from 1940 to present. " + _CDS_WORDS
        + ", DOI: 10.24381/cds.adbb2d47"),
    "reanalysis-era5-single-levels-monthly-means": (
        "Copernicus Climate Change Service (2023): ERA5 monthly averaged data on single levels from 1940 to "
        "present. " + _CDS_WORDS + ". DOI: 10.24381/cds.f17050d7",
        _ERA5_AUTHORS + " (2023): ERA5 monthly averaged data on single levels from 1940 to present. " + _CDS_WORDS
        + ", DOI: 10.24381/cds.f17050d7"),
    "reanalysis-era5-land": (
        "Copernicus Climate Change Service (2019): ERA5-Land hourly data from 1950 to present. " + _CDS_WORDS
        + ". DOI: 10.24381/cds.e2161bac",
        "Mu\u00f1oz Sabater, J. (2019): ERA5-Land hourly data from 1950 to present. " + _CDS_WORDS
        + ". DOI: 10.24381/cds.e2161bac"),
    "reanalysis-era5-land-monthly-means": (
        "Copernicus Climate Change Service (2022): ERA5-Land monthly averaged data from 1950 to present. "
        + _CDS_WORDS + ". DOI: 10.24381/cds.68d2bb30",
        "Mu\u00f1oz Sabater, J. (2019): ERA5-Land monthly averaged data from 1950 to present. " + _CDS_WORDS
        + ". DOI: 10.24381/cds.68d2bb30"),
}
CITE_LEAD = ("Copernicus asks everyone who uses its data to cite the dataset's entry in its catalogue and the "
             "data themselves. Its own wording for what this run read, as its catalogue gave it on {}, with the "
             "day of the run as the date of access:".format(CITED_AS_OF))
_MONTH_3 = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def accessed_words(day):
    """A date of access as Copernicus's own examples write one: 05-Dec-2026. (Not strftime: its month names
    follow the locale of the machine.)"""
    return "{:02d}-{}-{}".format(day.day, _MONTH_3[day.month - 1], day.year)


# The licence this tool has wording for, by the id Copernicus's catalogue gives it (seen for all six datasets on
# 4 December 2026). While the catalogue names this licence and no other, the file, the citation line and the
# metadata say CC-BY 4.0; when it names another, or none, they name the dataset's page instead and the run says
# so. Until 2026-12-25 the words were fixed whatever the catalogue said (independent review).
LICENCE_ID = "cc-by"
LICENCE_NAME = "CC-BY 4.0"
LICENCE_LINK = "https://creativecommons.org/licenses/by/4.0/"


def licence_of(facts):
    """(known, pages, odd) for the datasets of a run (``facts`` is the run's {kind: {"id", "title", "licences"}}).
    ``known`` is True when the catalogue names the licence cc-by, and nothing else, for every one of them;
    ``pages`` are the datasets' pages; ``odd`` is [(title, the ids the catalogue gave)] for the others."""
    pages, odd = [], []
    for f in facts.values():
        page = "{}/datasets/{}".format(SITE, f.get("id"))
        if page not in pages:
            pages.append(page)
        ids = [str(i) for i in (f.get("licences") or [])]
        if ids != [LICENCE_ID]:
            odd.append((f.get("title") or f.get("id"), ids))
    return not odd, pages, odd


def citation_lines(facts, day):
    """How Copernicus asks for the datasets of a run to be cited, as lines of text: a lead, then the catalogue
    entry and the data of every dataset in its own wording, with the day of the run as the date of access.
    `facts` is the run's {kind: {"id", "title", "doi", ...}}. A dataset this tool holds no wording for, or
    whose DOI at Copernicus is no longer the DOI of the wording, gets one line that names its page instead."""
    cited, elsewhere = [], []
    tail = " (Accessed on {})".format(accessed_words(day))
    for f in facts.values():
        pair = CITATIONS.get(f.get("id"))
        doi = str(f.get("doi") or "").strip().lower()
        if pair is None or (doi and doi not in pair[0].lower()):
            elsewhere.append("Copernicus's own citations of {} are under \"Citation and attribution\" on its page: "
                             "{}/datasets/{}".format(f.get("title") or f.get("id"), SITE, f.get("id")))
            continue
        cited.append("Catalogue entry: " + pair[0] + tail)
        cited.append("Data: " + pair[1] + tail)
    if not cited:
        return (["Copernicus asks everyone who uses its data to cite the dataset's entry in its catalogue and the "
                 "data themselves."] + elsewhere) if elsewhere else []
    return [CITE_LEAD] + cited + elsewhere

# Copernicus's numbers for the variables inside its files (the attribute GRIB_paramId). Each was SEEN in a
# file from the Climate Data Store before it was written here.
PARAM_U10, PARAM_V10, PARAM_SPEED10 = 165, 166, 207
NAME_U10, NAME_V10, NAME_SPEED10 = "10m_u_component_of_wind", "10m_v_component_of_wind", "10m_wind_speed"

CALM = 1e-6                          # a mean wind slower than this (m/s) has no direction


# The units of the file: the ones people read, or the source's own (Jeff, 5 December 2026: "Make this
# optional for the user. Maybe they have other tools using Copernicus data that assume the original units").
UNITS_COMMON = "Common units (degrees C, mm, hPa, MJ m-2)"
UNITS_SOURCE = "Units of the source (K, m, Pa, J m-2)"
UNIT_CHOICES = [UNITS_COMMON, UNITS_SOURCE]

# (the common unit, what a value of the source is multiplied by, what is then added, and that in words)
TO_C = ("degree_Celsius", 1.0, -273.15, "273.15 was subtracted from each value")
TO_MM = ("mm", 1000.0, 0.0, "each value was multiplied by 1,000")
TO_HPA = ("hPa", 0.01, 0.0, "each value was divided by 100")
TO_MJ = ("MJ m-2", 1e-6, 0.0, "each value was divided by 1,000,000")


def units_from(choice):
    """One of UNIT_CHOICES from what a user or a script gave; the common units when nothing is given."""
    text = str(choice or "").strip().strip("'\"").lower()
    if not text or text.startswith("common"):
        return UNITS_COMMON
    if text.startswith("units of the source") or text.startswith("source") or text.startswith("copernicus"):
        return UNITS_SOURCE
    raise Era5Error("The units must be one of: {}.".format("; ".join(UNIT_CHOICES)))


# The ocean waves are on cells of their own, half a degree across, so they go to a file of their own.
GRID_MAIN, GRID_WAVES = "main", "waves"
WAVES_PER_DEGREE = 2
WAVES_SUFFIX = "_waves"

MEAN, SUM, MAX, MIN, POINT = "mean", "sum", "maximum", "minimum", "point"


class Variable(object):
    """One variable of the output file. ``note`` says what a value is where the tool works it out from the
    hours of a day or a month. ``hour_note`` says it for a file of hours, and ``month_note`` for a month
    that is taken from Copernicus's own monthly means; each is given only where it differs. ``units`` are
    the source's own; ``common`` gives the unit people read and how a value becomes it."""

    def __init__(self, code, label, units, long_name, standard_name=None, note="", height=None, steps=None,
                 hour_note=None, month_note=None, common=None, method=MEAN, hour_method=POINT, floor=None):
        self.code, self.label, self.units = code, label, units
        self.long_name, self.standard_name, self.note = long_name, standard_name, note
        self.height = height
        self.steps = steps               # None = at every time step, else the time steps it is written at
        self.hour_note, self.month_note = hour_note, month_note
        self.common = common
        self.method, self.hour_method = method, hour_method     # for the file's cell_methods
        self.floor = floor               # the least value there can be (0 for an amount of rain), or None

    def note_for(self, time_step, kind):
        """What a value is, for a time step and the kind of product its values come from."""
        if time_step == STEP_HOURLY and self.hour_note:
            return self.hour_note
        if time_step == STEP_MONTHLY and kind == KIND_MONTHLY and self.month_note:
            return self.month_note
        return self.note

    def units_in(self, units=UNITS_SOURCE):
        return self.common[0] if (self.common and units == UNITS_COMMON) else self.units

    def in_units(self, values, units=UNITS_SOURCE):
        """Values of the source, in the units asked for."""
        if self.common and units == UNITS_COMMON:
            return values * self.common[1] + self.common[2]
        return values

    def converted(self, units=UNITS_SOURCE):
        """The sentence that says the tool changed the units, or "" where it did not (Jeff, 5 December 2026:
        the metadata is to say "These units were converted by this tool from the original units of <X>")."""
        if self.common and units == UNITS_COMMON:
            return "These units were converted by this tool from the original units of {} ({}).".format(
                self.units, self.common[3])
        return ""


class Need(object):
    """What an element asks of Copernicus: a kind of product and its variables, by name and by number.
    ``totals`` are the names among them that are amounts (accumulated variables)."""

    def __init__(self, kind, names, params, totals=()):
        self.kind, self.names, self.params, self.totals = kind, list(names), list(params), list(totals)


# How the hourly values of a variable are stored in Copernicus's files. PROVED WITH NUMBERS on 4 December 2026
# against the monthly products (and it is what ECMWF's documentation says):
#   INSTANT  the value at the hour;
#   ACCUM    an amount. In ERA5 it is the amount of the hour that ENDS at the time. In ERA5-Land it is the
#            running total since 00 UTC: the value at 01:00 is the first hour's amount, the value at 00:00 is
#            the whole day before, and an hour's amount is the value less the value of the hour before;
#   ENDING   the highest or the lowest value in the hour that ENDS at the time (ERA5 only).
INSTANT, ACCUM, ENDING = "instant", "accum", "ending"


class Src(object):
    """Where a variable's values come from in one dataset: Copernicus's name for the variable, its number
    in the files (GRIB_paramId), and how its hourly values are stored."""

    def __init__(self, name, param, stored=INSTANT):
        self.name, self.param, self.stored = name, int(param), stored


class Item(object):
    """One variable of a plain element: what is written, how a day's value is made of the hours (MEAN, SUM,
    MAX or MIN), and where the values come from in each dataset that has them. ``said`` holds, by dataset, a
    sentence that is true of that dataset alone: it is added to the variable's note in the file."""

    def __init__(self, variable, how, sources, said=None):
        self.variable, self.how, self.sources, self.said = variable, how, dict(sources), dict(said or {})

    def written(self, time_step):
        return self.variable.steps is None or time_step in self.variable.steps


def _amounts(a, dataset, i0, i1, first_stamp):
    """The amounts of the hours that END at the times ``i0`` to ``i1 - 1`` of ``a`` (times, rows, cols), whose
    first time is the hour number ``first_stamp``. For ERA5-Land the time before ``i0`` must be in ``a``."""
    import numpy as np

    cur = a[i0:i1].astype("f8")
    if dataset != SET_LAND:
        return cur
    hour_of_day = (int(first_stamp) + np.arange(i0, i1)) % 24      # hour numbers count from a midnight of UTC
    fresh = (hour_of_day == 1)[:, None, None]                      # the day's first amount stands as it is
    return np.where(fresh, cur, cur - a[i0 - 1:i1 - 1].astype("f8"))


def _step_value(a, stored, how, dataset, time_step, lead, hours, first_stamp):
    """The value of one time step from hourly values ``a`` (times, rows, cols). ``a[lead]`` is the hour at
    which the step begins; the step is ``hours`` long."""
    if stored == INSTANT:
        part = a[lead:lead + hours]
        if time_step == STEP_HOURLY:
            return part[0].astype("f8")
        if how == MAX:
            return part.max(axis=0).astype("f8")
        if how == MIN:
            return part.min(axis=0).astype("f8")
        return part.mean(axis=0, dtype="f8")
    if stored == ENDING:
        if time_step == STEP_HOURLY:
            return a[lead].astype("f8")
        part = a[lead + 1:lead + hours + 1]                      # the hours that end within the step
        return (part.min(axis=0) if how == MIN else part.max(axis=0)).astype("f8")
    if time_step == STEP_HOURLY:
        return _amounts(a, dataset, lead, lead + 1, first_stamp)[0]
    return _amounts(a, dataset, lead + 1, lead + hours + 1, first_stamp).sum(axis=0, dtype="f8")


class Plain(object):
    """An element whose variables are each one variable of Copernicus's: its mean, its total, or its
    highest or lowest value over the time step."""

    of_days = False                      # True where its values are values of DAYS at the monthly time step too

    def __init__(self, key, label, group, items, caution="", grid=GRID_MAIN, default=False, steps=None,
                 why_step=None, why_not=None, monthly_kind=KIND_MONTHLY):
        self.key, self.label, self.group, self.caution = key, label, group, caution
        self.items, self.grid, self.default = list(items), grid, default
        self.steps = steps                                       # None = offered at every time step
        self.why_step = dict(why_step or {})                     # said, by time step, where it is not
        self.why_not = why_not                                   # said where a dataset does not have it
        self.monthly_kind = monthly_kind                         # where the values of a month come from
        self._vars = [it.variable for it in self.items]

    def outputs(self, time_step):
        return [it.variable for it in self.items if it.written(time_step)]

    def reason(self, dataset, time_step):
        if any(dataset not in it.sources for it in self.items):
            return self.why_not or "{} does not hold it.".format(dataset)
        if self.steps is not None and time_step not in self.steps:
            return self.why_step.get(time_step) or "It is not written for the {} time step.".format(time_step.lower())
        return None

    def kind(self, dataset, time_step):
        return self.monthly_kind if time_step == STEP_MONTHLY else KIND_HOURLY

    def need(self, dataset, time_step):
        names, params, totals = [], [], []
        for it in self.items:
            if it.written(time_step):
                src = it.sources[dataset]
                if src.param not in params:
                    names.append(src.name)
                    params.append(src.param)
                    if src.stored == ACCUM:
                        totals.append(src.name)
        return Need(self.kind(dataset, time_step), names, params, totals)

    def notes(self, dataset, time_step, clock=0):
        """What a value of each variable is, in this dataset at this time step: {code: text}. ``clock`` is
        the days' clock of the run (whole hours ahead of UTC), for the elements whose values are of days."""
        kind = self.kind(dataset, time_step)
        out = {}
        for it in self.items:
            if it.written(time_step):
                text = it.variable.note_for(time_step, kind)
                extra = it.said.get(dataset)
                out[it.variable.code] = "{} {}".format(text, extra).strip() if extra else text
        return out

    def span(self, dataset, time_step, clock=0):
        """(hours before the step, hours after it) whose values a step's own values need."""
        lead = tail = 0
        for it in self.items:
            if it.written(time_step) and it.sources[dataset].stored != INSTANT:
                if time_step != STEP_HOURLY:
                    tail = 1                                     # the last hour ENDS at the step's end
                elif dataset == SET_LAND and it.sources[dataset].stored == ACCUM:
                    lead = 1                                     # the running total of the hour before
        return lead, tail

    def from_hours(self, block, time_step, dataset, lead, hours, first_stamp, clock=0):
        import numpy as np

        out = {}
        for it in self.items:
            if it.written(time_step):
                src = it.sources[dataset]
                a = _step_value(block[src.param], src.stored, it.how, dataset, time_step, lead, hours, first_stamp)
                if it.variable.floor is not None:
                    a = np.maximum(a, it.variable.floor)         # a cell without a value stays without one
                out[it.variable.code] = a
        return out

    def from_month(self, fields, time_step, dataset, year, month):
        """The month's values from Copernicus's own monthly means. Its monthly value of an amount is the
        MEAN DAILY amount (proved with numbers, and so says ECMWF): times the days of the month, it is the
        month's total."""
        import numpy as np

        days = calendar.monthrange(year, month)[1]
        out = {}
        for it in self.items:
            if it.written(time_step):
                a = fields[it.sources[dataset].param].astype("f8")
                if it.how == SUM:
                    a = a * days
                if it.variable.floor is not None:
                    a = np.maximum(a, it.variable.floor)
                out[it.variable.code] = a
        return out


class DayExtremes(Plain):
    """The highest and the lowest temperature of a day; and of a month, the mean of its days' highest and the
    mean of its days' lowest (Jeff, 5 December 2026: "Yes, add those monthly means"). Copernicus's monthly
    means hold neither, so a month is worked out from its hours.

    These are values of DAYS, so the days' clock applies to a month of them as it does to a day: each day runs
    from midnight to midnight of that clock, and the month's value is the mean of the values that a daily file
    of the same clock holds for the days of the month. The month of these variables therefore begins and ends
    at the clock's midnight, while every other monthly value is a month of UTC."""

    of_days = True

    def span(self, dataset, time_step, clock=0):
        if time_step != STEP_MONTHLY:
            return Plain.span(self, dataset, time_step, clock)
        # the month of the days' clock begins ``clock`` hours before the month of UTC, and ends so too
        return max(0, int(clock)), max(0, -int(clock))

    def notes(self, dataset, time_step, clock=0):
        """``clock`` None: the clock is not known yet (the list of what the tool offers)."""
        out = Plain.notes(self, dataset, time_step, clock)
        if time_step == STEP_MONTHLY and clock is not None:
            for code in out:
                out[code] = "{} {}".format(out[code], days_of_month_words(clock))
        return out

    def from_hours(self, block, time_step, dataset, lead, hours, first_stamp, clock=0):
        if time_step != STEP_MONTHLY:
            return Plain.from_hours(self, block, time_step, dataset, lead, hours, first_stamp, clock)
        import numpy as np

        start, days = lead - int(clock), hours // 24             # block[lead] is the month's first hour of UTC
        out = {}
        for it in self.items:
            if it.written(time_step):
                a = block[it.sources[dataset].param]
                pick = np.min if it.how == MIN else np.max
                total = None
                for d in range(days):                            # a cell without a value stays without one
                    one = pick(a[start + 24 * d:start + 24 * d + 24], axis=0).astype("f8")
                    total = one if total is None else total + one
                out[it.variable.code] = total / float(days)
        return out


def days_of_month_words(clock):
    """What the days of a monthly value of days are, for a days' clock (whole hours ahead of UTC)."""
    clock = int(clock)
    if not clock:
        return "The days run from midnight to midnight of UTC."
    return ("The days run from midnight to midnight of the clock {}, so the month of this variable is the month "
            "of that clock: it begins and ends {} {} the month of UTC that the file's other variables "
            "keep.".format(offset_words(clock), "one hour" if abs(clock) == 1 else "{} hours".format(abs(clock)),
                           "before" if clock > 0 else "after"))


# ECMWF's own formula for ERA5's snow. Its page "ERA5: data documentation", section "Computation of snow cover"
# (read 5 December 2026; the page says it was last changed on 8 September 2026):
#     "For ERA5, the snow cover (SC) is computed using snow water equivalent (ie parameter SD (141.128)) as
#      follows: snow_cover (SC) = min(1, (RW*SD/RSN) / 0.1 ) where RW is density of water equal to 1000 and RSN
#      is density of snow (parameter 33.128). ERA5 physical depth of snow where there is snow cover is equal to
#      RW*SD/(RSN*SC)."
# Two depths follow from it. RW*SD/RSN is the depth as a mean over the whole cell; RW*SD/(RSN*SC) is the depth
# on the covered part alone, and by the formula it is exactly 0.1 m wherever the cell's mean is under 0.1 m.
# MEASURED on Copernicus's own files on 5 December 2026 (ERA5-Land's hours of 15 and 16 January 2025, Maine,
# 9,168 values): ERA5-Land's own snow depth is RW*SD/RSN of its own SD and RSN to 0.46 percent at the median
# (3.1 percent at most), and 42 percent away from the other form. So the depth that goes with ERA5-Land's
# snow depth is the cell's mean, RW*SD/RSN, and that is what is written for ERA5.
RHO_WATER = 1000.0
ERA5_DOC = "https://confluence.ecmwf.int/spaces/CKB/pages/76414402/ERA5+data+documentation"
LAND_DOC = "https://confluence.ecmwf.int/spaces/CKB/pages/140385202/ERA5-Land+data+documentation"
SNOW_FORMULA = ("ERA5 holds no depth of the snow itself, so this tool works it out at every hour as RW x SD / RSN: "
                "the density of water (RW, 1000 kg m-3) times ERA5's snow water equivalent (SD, in metres of "
                "water), divided by ERA5's snow density (RSN, in kg m-3). That is the depth of snow inside "
                "ECMWF's formula for ERA5's snow cover, and it is a mean over the whole cell (ECMWF, \"ERA5: data "
                "documentation\", section \"Computation of snow cover\", " + ERA5_DOC + ", read 5 December 2026).")


class SnowDepth(Plain):
    """The depth of the snow itself. ERA5-Land holds it. ERA5 does not, so there it is worked out from the hours
    of its snow water equivalent (``swe``) and snow density (``density``) by ECMWF's formula (see above), at
    every time step: a month too, because the mean of a month's depths is not the month's mean water equivalent
    over the month's mean density (the density of a cell without snow is 100 in ERA5's files, not missing)."""

    def __init__(self, key, label, group, items, swe, density, caution=""):
        Plain.__init__(self, key, label, group, items, caution)
        self.swe, self.density = swe, density

    def reason(self, dataset, time_step):
        return None

    def kind(self, dataset, time_step):
        return KIND_HOURLY if dataset == SET_ERA5 else Plain.kind(self, dataset, time_step)

    def need(self, dataset, time_step):
        if dataset != SET_ERA5:
            return Plain.need(self, dataset, time_step)
        return Need(KIND_HOURLY, [self.swe.name, self.density.name], [self.swe.param, self.density.param])

    def span(self, dataset, time_step, clock=0):
        return (0, 0) if dataset == SET_ERA5 else Plain.span(self, dataset, time_step, clock)

    def notes(self, dataset, time_step, clock=0):
        if dataset != SET_ERA5:
            return Plain.notes(self, dataset, time_step, clock)
        how = {STEP_HOURLY: "The value at that hour.", STEP_DAILY: "The mean of the day's 24 hourly depths.",
               STEP_MONTHLY: "The mean of the month's hourly depths."}[time_step]
        return {v.code: "The depth of the snow itself. {} {}".format(SNOW_FORMULA, how)
                for v in self.outputs(time_step)}

    def from_hours(self, block, time_step, dataset, lead, hours, first_stamp, clock=0):
        if dataset != SET_ERA5:
            return Plain.from_hours(self, block, time_step, dataset, lead, hours, first_stamp, clock)
        import numpy as np

        sd, rsn = block[self.swe.param], block[self.density.param]
        total = None
        for i in range(lead, lead + hours, 24):                  # a day at a time: a month of hours is not copied
            j = min(i + 24, lead + hours)
            s, r = sd[i:j].astype("f8"), rsn[i:j].astype("f8")
            with np.errstate(divide="ignore", invalid="ignore"):
                depth = np.where(r > 0, RHO_WATER * s / r, np.nan).sum(axis=0)
            total = depth if total is None else total + depth
        return {v.code: total / float(hours) for v in self.outputs(time_step)}


def _mean_item(code, label, units, long_name, about, sources, standard_name=None, common=None, height=None):
    about = about.strip() + " " if about else ""
    return Item(Variable(code, label, units, long_name, standard_name, about + "The mean of the day's 24 hourly values.",
                         height, hour_note=about + "The value at that hour.",
                         month_note=about + "Copernicus's own monthly mean.", common=common), MEAN, sources)


def _sum_item(code, label, units, long_name, about, sources, standard_name=None, common=None, floor=0.0):
    about = about.strip() + " " if about else ""
    return Item(Variable(code, label, units, long_name, standard_name, about + "The total of the day.",
                         hour_note=about + "The amount in the hour that ENDS at the time of the step, as in "
                                           "Copernicus's own files.",
                         month_note=about + "The total of the month: Copernicus's own monthly mean of the daily "
                                            "totals, multiplied by the number of days in the month.",
                         common=common, method=SUM, hour_method=SUM, floor=floor), SUM, sources)


def _both(name, param, stored=INSTANT, land_name=None):
    """The same variable in both datasets (``land_name`` where ERA5-Land calls it otherwise)."""
    return {SET_ERA5: Src(name, param, stored), SET_LAND: Src(land_name or name, param, stored)}


WIND_NOTE = ("The direction is the one the wind comes FROM, in degrees clockwise from north (90 = from the "
             "east). A cell with no wind to speak of has no direction and holds the no-data value, never 0.")


class Wind(object):
    """Wind at a height: speed, direction, the two components and steadiness. ``speed`` is Copernicus's own
    mean wind speed, where its monthly means hold one: without it a month's speed has to come from the hours."""

    group = "Wind"
    grid = GRID_MAIN
    of_days = False

    def __init__(self, key, label, height, u, v, speed=None, datasets=(SET_ERA5, SET_LAND), caution="",
                 default=False):
        self.key, self.label, self.height, self.caution, self.default = key, label, float(height), caution, default
        self.u, self.v, self.speed, self.datasets = u, v, speed, tuple(datasets)
        h = "%g" % height
        at = "at {} m".format(h)
        up = "{} m above the surface".format(h)
        self.codes = {"ws": "ws" + h, "wd": "wd" + h, "u": "u" + h, "v": "v" + h, "steady": "steady" + h}
        self._vars = [
            Variable(self.codes["ws"], "Wind speed " + at, "m s-1", "wind speed at " + up, "wind_speed",
                     "The mean of the hourly wind speeds.", self.height,
                     hour_note="The wind speed at that hour, worked out from the eastward and northward wind.",
                     month_note="Copernicus's own monthly mean of the wind speed."),
            Variable(self.codes["wd"], "Wind direction " + at, "degree",
                     "direction the wind comes from at " + up, "wind_from_direction",
                     "The direction of the mean eastward and northward wind. " + WIND_NOTE,
                     self.height, hour_note="The direction of the wind at that hour. " + WIND_NOTE,
                     month_note="The direction of Copernicus's own monthly mean eastward and northward wind. "
                                + WIND_NOTE),
            Variable(self.codes["u"], "Eastward wind " + at, "m s-1", "eastward component of the wind at " + up,
                     "eastward_wind", "Positive where the air moves toward the east. The mean of the hourly values.",
                     self.height, hour_note="Positive where the air moves toward the east. The value at that hour.",
                     month_note="Positive where the air moves toward the east. Copernicus's own monthly mean."),
            Variable(self.codes["v"], "Northward wind " + at, "m s-1", "northward component of the wind at " + up,
                     "northward_wind", "Positive where the air moves toward the north. The mean of the hourly values.",
                     self.height, hour_note="Positive where the air moves toward the north. The value at that hour.",
                     month_note="Positive where the air moves toward the north. Copernicus's own monthly mean."),
            Variable(self.codes["steady"], "Wind steadiness " + at, "1", "steadiness of the wind at " + up,
                     None, "The speed of the mean eastward and northward wind divided by the mean wind speed: 1 where "
                     "the wind came from one direction throughout, near 0 where it came from all directions alike.",
                     self.height, steps=(STEP_DAILY, STEP_MONTHLY)),
        ]

    def outputs(self, time_step):
        return [v for v in self._vars if v.steps is None or time_step in v.steps]

    def reason(self, dataset, time_step):
        return None if dataset in self.datasets else "{} does not hold it.".format(dataset)

    def need(self, dataset, time_step):
        if dataset == SET_ERA5 and time_step == STEP_MONTHLY and self.speed is not None:
            return Need(KIND_MONTHLY, [self.u.name, self.v.name, self.speed.name],
                        [self.u.param, self.v.param, self.speed.param])
        return Need(KIND_HOURLY, [self.u.name, self.v.name], [self.u.param, self.v.param])

    def span(self, dataset, time_step, clock=0):
        return 0, 0

    def notes(self, dataset, time_step, clock=0):
        kind = self.need(dataset, time_step).kind
        return {v.code: v.note_for(time_step, kind) for v in self.outputs(time_step)}

    def from_hours(self, block, time_step, dataset, lead, hours, first_stamp, clock=0):
        """The step's values from its hours: ``block`` holds (hours, rows, cols) of u and of v."""
        import numpy as np

        u, v = block[self.u.param][lead:lead + hours], block[self.v.param][lead:lead + hours]
        if time_step == STEP_HOURLY:
            u0, v0 = u[0].astype("f8"), v[0].astype("f8")
            return _wind_values(self.codes, u0, v0, np.hypot(u0, v0), steadiness=False)
        # the sums are kept in double precision; the hours themselves are not copied (a month of hours of a
        # large study area is a great many values)
        return _wind_values(self.codes, u.mean(axis=0, dtype="f8"), v.mean(axis=0, dtype="f8"),
                            np.hypot(u, v).mean(axis=0, dtype="f8"))

    def from_month(self, fields, time_step, dataset, year, month):
        """The month's values from Copernicus's own monthly means of u, v and speed."""
        return _wind_values(self.codes, fields[self.u.param].astype("f8"), fields[self.v.param].astype("f8"),
                            fields[self.speed.param].astype("f8"))


def _wind_values(codes, ub, vb, speed, steadiness=True):
    """Speed, direction, components and steadiness of one time step, from the mean u, the mean v and the mean
    speed. Cells without a value (NaN) stay without one. A calm has no direction."""
    import numpy as np

    with np.errstate(invalid="ignore", divide="ignore"):
        vec = np.hypot(ub, vb)
        direction = np.degrees(np.arctan2(-ub, -vb)) % 360.0
        direction = np.where(direction >= 360.0, 0.0, direction)
        direction = np.where(vec < CALM, np.nan, direction)
        out = {codes["ws"]: speed, codes["wd"]: direction, codes["u"]: ub, codes["v"]: vb}
        if steadiness:
            # Copernicus's own monthly speed is not exactly the mean of the hourly speeds of these cells
            # (seen: up to 0.024 m/s apart on one month), so where the wind is very steady the ratio could
            # pass 1 by a hair: it is held at 1.
            out[codes["steady"]] = np.where(speed > CALM, np.minimum(1.0, vec / speed), np.nan)
    return out


WAVE_FROM = ("The direction is the one the waves come FROM, in degrees clockwise from north (90 = from the "
             "east), as in Copernicus's own files.")


class Waves(object):
    """The ocean waves of ERA5: height, direction and period of all the waves together, of the wind waves and
    of the swell. They are on cells of their own (half a degree), so they go to a file of their own.

    The numbers are Copernicus's (GRIB_paramId), each SEEN in its files on 4 December 2026. That a direction
    says where the waves come FROM is ECMWF's own statement ("Ocean wave model output parameters", 2020: the
    meteorological convention, 0 from north, 90 from east) and was checked against the wind on real files: the
    wind waves' direction lay 3 degrees (median) from the direction the wind came from."""

    key = "waves"
    label = "Ocean waves (height, direction and period)"
    group = "Ocean"
    of_days = False
    grid = GRID_WAVES
    default = False
    caution = ("Copernicus keeps the waves on cells of their own, half a degree across, so this tool writes them "
               "to a file of their own beside the output file, with _waves added to its name (or to the output "
               "file itself where the waves are the only choice). A cell on land holds no value. Wind waves are "
               "the waves the wind is still driving, and swell is all the rest (ECMWF's definition). A direction "
               "says where the waves come FROM. The direction of a day is the mean of its 24 hourly directions "
               "with each hour weighted by the square of its wave height, so an hour of high waves counts for "
               "more than an hour of low ones. No direction is written for a month.")

    # (height, direction, period): code, Copernicus's number, Copernicus's name, the CF standard name
    _SETS = [
        ("all the waves together (wind waves and swell)",
         ("swh", 140229, "significant_height_of_combined_wind_waves_and_swell", "sea_surface_wave_significant_height"),
         ("mwd", 140230, "mean_wave_direction", "sea_surface_wave_from_direction"),
         ("mwp", 140232, "mean_wave_period", None)),
        ("the wind waves",
         ("shww", 140234, "significant_height_of_wind_waves", "sea_surface_wind_wave_significant_height"),
         ("mdww", 140235, "mean_direction_of_wind_waves", "sea_surface_wind_wave_from_direction"),
         ("mpww", 140236, "mean_period_of_wind_waves", None)),
        ("the swell",
         ("shts", 140237, "significant_height_of_total_swell", "sea_surface_swell_wave_significant_height"),
         ("mdts", 140238, "mean_direction_of_total_swell", "sea_surface_swell_wave_from_direction"),
         ("mpts", 140239, "mean_period_of_total_swell", None)),
    ]
    _PEAK = ("pp1d", 140231, "peak_wave_period", None)

    def __init__(self):
        mean = dict(note="The mean of the day's 24 hourly values.", hour_note="The value at that hour.",
                    month_note="Copernicus's own monthly mean.")
        self._vars, self._src, self._pairs = [], {}, []
        for what, h, d, p in self._SETS:
            self._vars.append(Variable(h[0], "Significant height of " + what, "m",
                                       "significant height of " + what, h[3], **mean))
            self._vars.append(Variable(
                d[0], "Mean direction of " + what, "degree", "direction of " + what + ": where the waves come from",
                d[3], "The mean of the day's 24 hourly directions, each hour weighted by the square of its wave "
                "height. " + WAVE_FROM + " A cell without waves has no direction.",
                steps=(STEP_HOURLY, STEP_DAILY), hour_note="The mean direction at that hour. " + WAVE_FROM))
            self._vars.append(Variable(p[0], "Mean period of " + what, "s", "mean period of " + what, None, **mean))
            self._pairs.append((h[0], d[0]))
            for one in (h, d, p):
                self._src[one[0]] = Src(one[2], one[1])
            if what.startswith("all"):
                code, param, name, _cf = self._PEAK
                self._vars.append(Variable(code, "Peak wave period", "s", "peak wave period", None, **mean))
                self._src[code] = Src(name, param)

    def outputs(self, time_step):
        return [v for v in self._vars if v.steps is None or time_step in v.steps]

    def reason(self, dataset, time_step):
        return None if dataset == SET_ERA5 else "{} does not hold it.".format(dataset)

    def need(self, dataset, time_step):
        got = [self._src[v.code] for v in self.outputs(time_step)]
        return Need(KIND_MONTHLY if time_step == STEP_MONTHLY else KIND_HOURLY,
                    [s.name for s in got], [s.param for s in got])

    def span(self, dataset, time_step, clock=0):
        return 0, 0

    def notes(self, dataset, time_step, clock=0):
        kind = self.need(dataset, time_step).kind
        return {v.code: v.note_for(time_step, kind) for v in self.outputs(time_step)}

    def from_hours(self, block, time_step, dataset, lead, hours, first_stamp, clock=0):
        import numpy as np

        part = {code: block[src.param][lead:lead + hours] for code, src in self._src.items()}
        directions = dict((d, h) for h, d in self._pairs)
        out = {}
        for v in self.outputs(time_step):
            a = part[v.code]
            if time_step == STEP_HOURLY:
                out[v.code] = a[0].astype("f8")
            elif v.code not in directions:
                out[v.code] = a.mean(axis=0, dtype="f8")
            else:
                # the mean direction, each hour weighted by the square of its wave height
                w = part[directions[v.code]].astype("f8") ** 2
                rad = np.radians(a.astype("f8"))
                east, north = (w * np.sin(rad)).sum(axis=0), (w * np.cos(rad)).sum(axis=0)
                with np.errstate(invalid="ignore"):
                    mean = np.degrees(np.arctan2(east, north)) % 360.0
                    mean = np.where(mean >= 360.0, 0.0, mean)
                    # no waves, or waves from all sides alike: no direction
                    out[v.code] = np.where(np.hypot(east, north) > 1e-9 * np.maximum(w.sum(axis=0), 1e-30), mean,
                                           np.nan)
        return out

    def from_month(self, fields, time_step, dataset, year, month):
        return {v.code: fields[self._src[v.code].param].astype("f8") for v in self.outputs(time_step)}


def _layers(code, label, long_name, units, names, params, common=None, standard_name=None):
    """Four variables, one for each of ECMWF's four soil layers (their depths are ECMWF's own, from the
    documentation of both datasets: 0 - 7 cm, 7 - 28 cm, 28 - 100 cm, 100 - 289 cm)."""
    depths = ("0 to 7 cm", "7 to 28 cm", "28 to 100 cm", "100 to 289 cm")
    return [_mean_item("{}{}".format(code, i + 1), "{}, layer {} ({})".format(label, i + 1, depths[i]), units,
                       "{} of the soil layer from {} below the surface".format(long_name, depths[i]), "",
                       _both(names.format(i + 1), params[i]), standard_name, common) for i in range(4)]


ALONG = "Copernicus's own sign is kept: "

T2M = Plain("t2m", "Air temperature at 2 m", "Temperature", [
    _mean_item("t2m", "Air temperature at 2 m", "K", "air temperature at 2 m above the surface", "",
               _both("2m_temperature", 167), "air_temperature", TO_C, height=2.0)], default=True)

# The highest and lowest temperature of a day are taken from the hourly temperature in BOTH datasets. ERA5 does
# hold a highest and a lowest temperature within each hour (mx2t 201, mn2t 202), but they come from its
# forecasts while the hourly temperature is its analysis, and ECMWF's ERA5 documentation (Guidelines, read
# 5 December 2026) recommends the hourly temperature "to construct the minimum and maximum over longer periods,
# such as a day". SEEN on its files (15 January 2025): the hour's "highest" was below the temperature at one
# of the hour's two ends in 56 percent of 1,863 values, by up to 1.7 K.
_FROM_HOURS = ("of the day's 24 hourly temperatures, which is how ECMWF recommends that a day's highest and lowest "
               "be worked out. A {} between two hours is not in it.")
_OF_MONTH = ("The mean, over the days of the month, of the day's {0} temperature. A day's {0} is the {0} "
             + _FROM_HOURS.replace("{}", "{1}"))
T_EXTREMES = DayExtremes("t2m_extremes", "Highest and lowest air temperature of the day", "Temperature", [
    Item(Variable("t2m_max", "Highest air temperature of the day at 2 m", "K",
                  "highest air temperature of the day at 2 m above the surface", "air_temperature",
                  "The highest " + _FROM_HOURS.format("peak"), 2.0, steps=(STEP_DAILY,), common=TO_C, method=MAX),
         MAX, _both("2m_temperature", 167)),
    Item(Variable("t2m_min", "Lowest air temperature of the day at 2 m", "K",
                  "lowest air temperature of the day at 2 m above the surface", "air_temperature",
                  "The lowest " + _FROM_HOURS.format("dip"), 2.0, steps=(STEP_DAILY,), common=TO_C, method=MIN),
         MIN, _both("2m_temperature", 167)),
    # of a month: the same names, as monthly files of a highest and a lowest temperature are commonly named
    Item(Variable("t2m_max", "Mean of the days' highest air temperature at 2 m", "K",
                  "mean over the days of the month of the day's highest air temperature at 2 m above the surface",
                  "air_temperature", _OF_MONTH.format("highest", "peak"), 2.0, steps=(STEP_MONTHLY,), common=TO_C,
                  method="maximum within days time: mean over days"),
         MAX, _both("2m_temperature", 167)),
    Item(Variable("t2m_min", "Mean of the days' lowest air temperature at 2 m", "K",
                  "mean over the days of the month of the day's lowest air temperature at 2 m above the surface",
                  "air_temperature", _OF_MONTH.format("lowest", "dip"), 2.0, steps=(STEP_MONTHLY,), common=TO_C,
                  method="minimum within days time: mean over days"),
         MIN, _both("2m_temperature", 167)),
], steps=(STEP_DAILY, STEP_MONTHLY), monthly_kind=KIND_HOURLY, why_step={
    STEP_HOURLY: "It is a value of a whole day: choose the daily or the monthly time step."},
    caution="Of a month, these are the mean of its days' highest and the mean of its days' lowest temperature. "
            "Copernicus's monthly means hold neither, so the tool fetches every hour of the month, which is a much "
            "larger request than other monthly values. They are values of days, so the days' clock applies to a "
            "month of them as it does to a day: the month of these two variables begins and ends at that clock's "
            "midnight, while every other monthly value is a month of UTC. With the same clock, a month's value is "
            "the mean of the values that the daily time step gives for the days of that month.")

D2M = Plain("d2m", "Dewpoint temperature at 2 m", "Temperature", [
    _mean_item("d2m", "Dewpoint temperature at 2 m", "K", "dewpoint temperature at 2 m above the surface", "",
               _both("2m_dewpoint_temperature", 168), "dew_point_temperature", TO_C, height=2.0)])

SKT = Plain("skt", "Skin temperature (temperature of the surface itself)", "Temperature", [
    _mean_item("skt", "Skin temperature", "K", "temperature of the surface itself", "",
               _both("skin_temperature", 235), "surface_temperature", TO_C)])

TP = Plain("tp", "Total precipitation", "Water", [
    _sum_item("tp", "Total precipitation", "m", "total precipitation, rain and snow together, as a depth of water",
              "Rain and snow together, as a depth of water.", _both("total_precipitation", 228, ACCUM),
              "lwe_thickness_of_precipitation_amount", TO_MM)], default=True)

EVAP = Plain("e", "Evaporation", "Water", [
    _sum_item("e", "Evaporation", "m", "evaporation and transpiration, as a depth of water",
              ALONG + "a negative value is water that left the surface, a positive value water that settled "
              "on it.", _both("evaporation", 182, ACCUM, land_name="total_evaporation"), None, TO_MM, floor=None)],
    caution="The values are negative where water left the surface: that is Copernicus's own sign, and it is "
            "kept, so that precipitation plus evaporation is the water that was left. ERA5 calls the variable evaporation and ERA5-Land total evaporation; ECMWF gives both as the "
            "actual evaporation and transpiration together.")

# Jeff, 5 December 2026: the variable is called what ECMWF's documentation says it is, potential
# evapotranspiration, and the file and the metadata say that Copernicus's own name for it is another. Its
# short name here is pet (his word, the same day); pev is Copernicus's, and what is asked of Copernicus
# is unchanged (potential_evaporation).
_PET_NAME = ("This tool calls the variable potential evapotranspiration and writes it as pet. Copernicus's own "
             "name for it is potential evaporation (pev): ECMWF's documentation gives that variable as the "
             "potential evapotranspiration of the dataset (ECMWF, \"{}: data documentation\", section \"Actual "
             "and potential evapotranspiration\", {}, read 5 December 2026). ")

PET = Plain("pet", "Potential evapotranspiration (named potential evaporation by Copernicus)", "Water", [
    Item(Variable("pet", "Potential evapotranspiration", "m",
                  "potential evapotranspiration (Copernicus's potential evaporation), as a depth of water", None,
                  ALONG + "a negative value is water that would leave the surface. The total of the day.",
                  hour_note=ALONG + "a negative value is water that would leave the surface. The amount in the "
                            "hour that ENDS at the time of the step, as in Copernicus's own files.",
                  month_note=ALONG + "a negative value is water that would leave the surface. The total of the "
                             "month: Copernicus's own monthly mean of the daily totals, multiplied by the number "
                             "of days in the month.",
                  common=TO_MM, method=SUM, hour_method=SUM), SUM, _both("potential_evaporation", 228251, ACCUM),
         said={SET_ERA5: _PET_NAME.format("ERA5", ERA5_DOC)
                         + "In ERA5 it is worked out for farmland that is taken to be well watered. ECMWF lists "
                         "these values as \"largely underestimated over deserts and high-forested areas\".",
               SET_LAND: _PET_NAME.format("ERA5-Land", LAND_DOC)
                         + "In ERA5-Land it is worked out as the evaporation of open water (pan evaporation)."})],
    caution="Copernicus lists this variable under the name potential evaporation. ECMWF's documentation of each "
            "dataset gives it as that dataset's potential evapotranspiration, so that is the name used here, and "
            "the variable is written as pet (Copernicus's short name for it is pev); the file and its metadata "
            "give both names. ECMWF works it out differently in the "
            "two datasets: in ERA5 for farmland that is taken to be well watered, in ERA5-Land as the evaporation "
            "of open water (pan evaporation). In both, the air is taken as it was, unchanged by that wet surface. "
            "The two give very different values, and ECMWF asks users to make sure that the definition suits "
            "their work. ECMWF also lists a fault in ERA5's values: they are \"largely underestimated over deserts "
            "and high-forested areas\". The values are negative where water would leave the surface: that is "
            "Copernicus's own sign, and it is kept. ERA5's files also hold small positive values, and they are "
            "kept as they are.")

RUNOFF = Plain("ro", "Runoff", "Water", [
    _sum_item("ro", "Runoff", "m", "runoff, as a depth of water", "As a depth of water.",
              _both("runoff", 205, ACCUM), None, TO_MM)])

SNOWFALL = Plain("sf", "Snowfall", "Snow", [
    _sum_item("sf", "Snowfall", "m", "snowfall, as a depth of water",
              "As the depth of water the snow would make, not the depth of the snow.",
              _both("snowfall", 144, ACCUM), "lwe_thickness_of_snowfall_amount", TO_MM)])

SNOWMELT = Plain("smlt", "Snowmelt", "Snow", [
    _sum_item("smlt", "Snowmelt", "m", "snowmelt, as a depth of water", "As a depth of water.",
              _both("snowmelt", 45, ACCUM), None, TO_MM)])

SWE = Plain("swe", "Snow water equivalent", "Snow", [
    _mean_item("swe", "Snow water equivalent", "m", "snow water equivalent: the depth of water the snow on the "
               "ground would make", "The depth of water the snow on the ground would make, not the depth of "
               "the snow.", _both("snow_depth", 141, land_name="snow_depth_water_equivalent"),
               "lwe_thickness_of_surface_snow_amount", TO_MM)],
    caution="Copernicus's name for this variable in ERA5 is snow depth, but its values there are metres of "
            "water equivalent (ECMWF's ERA5 documentation, table 2, and its section on the computation of snow "
            "cover, which calls it snow water equivalent). ERA5-Land holds the same variable under the name "
            "snow depth water equivalent, and keeps the name snow depth for the depth of the snow itself. This "
            "tool therefore labels it snow water equivalent in both, and writes it as swe.")

SNOW_DEPTH = SnowDepth("sde", "Snow depth (the depth of the snow itself)", "Snow", [
    _mean_item("sde", "Snow depth", "m", "depth of the snow on the ground", "The depth of the snow itself.",
               {SET_LAND: Src("snow_depth", 3066)}, "surface_snow_thickness")],
    Src("snow_depth", 141), Src("snow_density", 33),
    caution="ERA5-Land holds the depth of the snow itself, and this is its own variable. ERA5 does not: its "
            "variable named snow depth is the snow water equivalent. For ERA5 this tool therefore works the depth "
            "out at every hour as 1000 x snow water equivalent / snow density, which is the depth of snow inside "
            "ECMWF's formula for ERA5's snow cover, a mean over the whole cell (ECMWF, \"ERA5: data "
            "documentation\", section \"Computation of snow cover\", " + ERA5_DOC + "). ECMWF's page also gives a "
            "depth for the snow-covered part of a cell alone, which is that depth divided by the snow cover. The "
            "tool does not write that one: by ECMWF's formula it is 10 cm wherever the cell's mean depth is under "
            "10 cm. Checked on Copernicus's files when this tool was written (Maine, 15 and 16 January 2025): "
            "ERA5-Land's own snow depth equalled the same formula applied to ERA5-Land's own snow water equivalent "
            "and density to within 3.1 percent, and to half a percent at the median. For ERA5 the values of a "
            "month are worked out from the month's hours, which is a larger request than most monthly ones.")

SNOW_COVER = Plain("snowc", "Snow cover", "Snow", [
    _mean_item("snowc", "Snow cover", "%", "part of the cell that snow covers", "",
               {SET_LAND: Src("snow_cover", 260038)}, "surface_snow_area_fraction")])

SNOW_DENSITY = Plain("rsn", "Snow density", "Snow", [
    _mean_item("rsn", "Snow density", "kg m-3", "density of the snow on the ground", "",
               _both("snow_density", 33), "snow_density")])

SNOW_ALBEDO = Plain("asn", "Snow albedo", "Snow", [
    _mean_item("asn", "Snow albedo", "1", "part of the sunlight that the snow reflects, from 0 to 1", "",
               _both("snow_albedo", 32))])

SNOW_TEMPERATURE = Plain("tsn", "Temperature of the snow layer", "Snow", [
    _mean_item("tsn", "Temperature of the snow layer", "K", "temperature of the snow layer", "",
               _both("temperature_of_snow_layer", 238), "temperature_in_surface_snow", TO_C)])

SSRD = Plain("ssrd", "Solar radiation reaching the surface", "Sun and cloud", [
    _sum_item("ssrd", "Surface solar radiation downwards", "J m-2",
              "energy of the sunlight that reaches a level surface", "The energy on a square metre of level "
              "ground.", _both("surface_solar_radiation_downwards", 169, ACCUM),
              "integral_wrt_time_of_surface_downwelling_shortwave_flux_in_air", TO_MJ)],
    caution="A value is an amount of energy added up over the time step, not a rate. In the units of the source "
            "(joules on a square metre), a day's total divided by 86,400, the seconds of a day, is the day's mean "
            "in watts on a square metre.")

TCC = Plain("tcc", "Total cloud cover", "Sun and cloud", [
    _mean_item("tcc", "Total cloud cover", "1", "part of the sky that cloud covers, from 0 to 1", "",
               {SET_ERA5: Src("total_cloud_cover", 164)}, "cloud_area_fraction")])

SP = Plain("sp", "Surface pressure", "Pressure", [
    _mean_item("sp", "Surface pressure", "Pa", "pressure of the air at the surface", "",
               _both("surface_pressure", 134), "surface_air_pressure", TO_HPA)])

MSL = Plain("msl", "Mean sea level pressure", "Pressure", [
    _mean_item("msl", "Mean sea level pressure", "Pa", "pressure of the air, brought down to sea level", "",
               {SET_ERA5: Src("mean_sea_level_pressure", 151)}, "air_pressure_at_mean_sea_level", TO_HPA)])

WIND = Wind("wind10", "Wind at 10 m (speed, direction, components, steadiness)", 10,
            Src(NAME_U10, PARAM_U10), Src(NAME_V10, PARAM_V10), Src(NAME_SPEED10, PARAM_SPEED10),
            caution="This is the wind of a whole cell, not of a place in it. A cell of ERA5 is a quarter of a "
                    "degree across (about 28 km from north to south) and a cell of ERA5-Land a tenth of a degree "
                    "(about 11 km), so gusts, sea breezes and the winds of single valleys and ridges are not in "
                    "it. The direction of a day or a month is the direction of the mean wind over that time, "
                    "worked out by this tool from the eastward and northward components. Where the steadiness "
                    "is low the wind came from many directions, and that one direction says little.")

WIND100 = Wind("wind100", "Wind at 100 m (speed, direction, components, steadiness)", 100,
               Src("100m_u_component_of_wind", 228246), Src("100m_v_component_of_wind", 228247),
               datasets=(SET_ERA5,),
               caution="As for the wind at 10 m: this is the wind of a whole cell, and the direction of a day or "
                       "a month is the direction of the mean wind. Copernicus's monthly means hold no wind speed "
                       "at 100 m, so the values of a month are worked out from the month's hours, which is a "
                       "larger request than a month of the wind at 10 m.")

GUST = Plain("gust10", "Wind gust at 10 m (the highest of the time step)", "Wind", [
    Item(Variable("gust10", "Highest wind gust at 10 m", "m s-1", "highest wind gust at 10 m above the surface",
                  "wind_speed_of_gust", "The highest gust of the time step: of the day, or of the month.", 10.0,
                  hour_note="The highest gust in the hour that ENDS at the time of the step, as in Copernicus's "
                            "own files.", method=MAX, hour_method=MAX), MAX,
         {SET_ERA5: Src("10m_wind_gust_since_previous_post_processing", 49, ENDING)})],
    monthly_kind=KIND_HOURLY,
    caution="The gusts come from ERA5's short forecasts and its hourly winds from its analysis, so, as ECMWF "
            "notes, the wind speed of an hour can be above the gust of that hour. Copernicus's monthly means "
            "hold no highest gust, so the value of a month is the highest of the month's hours, which is a "
            "larger request than most monthly ones.")

SOIL_WATER = Plain("swvl", "Soil water, four layers", "Soil", _layers(
    "swvl", "Soil water", "volumetric soil water", "m3 m-3", "volumetric_soil_water_layer_{}",
    (39, 40, 41, 42)))

SOIL_TEMPERATURE = Plain("stl", "Soil temperature, four layers", "Soil", _layers(
    "stl", "Soil temperature", "temperature", "K", "soil_temperature_level_{}", (139, 170, 183, 236), TO_C,
    "soil_temperature"))

SST = Plain("sst", "Sea surface temperature", "Ocean", [
    _mean_item("sst", "Sea surface temperature", "K", "temperature of the sea at its surface",
               "A cell on land holds no value.", {SET_ERA5: Src("sea_surface_temperature", 34)},
               "sea_surface_temperature", TO_C)])

WAVES = Waves()

ELEMENTS = [T2M, T_EXTREMES, D2M, SKT, TP, EVAP, PET, RUNOFF, SNOWFALL, SNOWMELT, SWE, SNOW_DEPTH, SNOW_COVER,
            SNOW_DENSITY, SNOW_ALBEDO, SNOW_TEMPERATURE, SSRD, TCC, SP, MSL, WIND, WIND100, GUST, SOIL_WATER,
            SOIL_TEMPERATURE, SST, WAVES]
BY_KEY = {e.key: e for e in ELEMENTS}
BY_LABEL = {e.label: e for e in ELEMENTS}
LABELS = [e.label for e in ELEMENTS]
DEFAULT_LABELS = [e.label for e in ELEMENTS if e.default]

# The units of each variable as Copernicus's files write them, SEEN in its files on 4 December 2026. A file
# that says otherwise is not refused, but the run says so: the change to common units would then be wrong.
SEEN_UNITS = {
    32: "(0 - 1)", 33: "kg m**-3", 34: "K", 39: "m**3 m**-3", 40: "m**3 m**-3", 41: "m**3 m**-3", 42: "m**3 m**-3",
    45: "m of water equivalent", 49: "m s**-1", 134: "Pa", 139: "K", 141: "m of water equivalent",
    144: "m of water equivalent", 151: "Pa", 164: "(0 - 1)", 165: "m s**-1", 166: "m s**-1", 167: "K", 168: "K",
    169: "J m**-2", 170: "K", 182: "m of water equivalent", 183: "K", 201: "K", 202: "K", 205: "m", 207: "m s**-1",
    228: "m", 235: "K", 236: "K", 238: "K", 3066: "m", 260038: "%", 228246: "m s**-1", 228247: "m s**-1",
    228251: "m", 140229: "m", 140230: "Degree true", 140231: "s", 140232: "s", 140234: "m", 140235: "degrees",
    140236: "s", 140237: "m", 140238: "degrees", 140239: "s",
}

# ECMWF's known issue (ERA5-Land documentation, read 5 December 2026): the monthly means of ERA5-Land hold
# wrong values for every accumulated variable from September 2022 to February 2024, and will not be replaced;
# the right ones are in the product "monthly averaged reanalysis by hour of day" at 00:00. PROVED WITH NUMBERS
# on 5 December 2026 (total precipitation, January 2023): the by-hour product equals the mean daily total of
# the month's hours to 0.0001 percent; the plain product is 43 percent off.
LAND_FAULT_FIRST, LAND_FAULT_LAST = (2022, 9), (2024, 2)
PRODUCT_MONTHLY = "monthly_averaged_reanalysis"
PRODUCT_BY_HOUR = "monthly_averaged_reanalysis_by_hour_of_day"

# From ERA5-Land's monthly means a request that mixes these two with other variables brings back only a part
# of what was asked (seen twice on 4 December 2026): they are asked for in a request of their own.
LAND_MONTHLY_ALONE = ("snow_depth", "snow_cover")


CATALOG_NAME = "era5_elements.json"


def _notes_where(e):
    """Where what a value is, in one dataset at one time step, is not what the variable's own notes say (a
    variable that is worked out, or defined, differently in one dataset): [{dataset, time_step, code, note}]."""
    out = []
    for d in DATASETS:
        for t in TIME_STEPS:
            if e.reason(d, t):
                continue
            kind, own = e.need(d, t).kind, e.notes(d, t, None)
            for v in e.outputs(t):
                if own.get(v.code, v.note) != v.note_for(t, kind):
                    out.append({"dataset": d, "time_step": t, "code": v.code, "note": own[v.code]})
    return out


def catalog():
    """What the tool offers, as plain data. The add-in's ERA5 Climate Data window reads it from the file
    era5_elements.json beside this one (see ``write_catalog``), so that the window lists what the engine
    has and nothing else."""
    elements = []
    for e in ELEMENTS:
        elements.append({
            "key": e.key, "label": e.label, "group": e.group, "caution": e.caution,
            "default": bool(e.default),                          # checked when the window opens
            "own_file": e.grid != GRID_MAIN,                     # written to a file of its own (the waves)
            "of_days": bool(e.of_days),                          # the days' clock applies to a month of it too
            # hourly_note and monthly_product_note are empty where the plain note serves; common_units is
            # the unit of the choice UNITS_COMMON, and the same as units where the two choices do not differ
            "variables": [{"code": v.code, "label": v.label, "units": v.units,
                           "common_units": v.units_in(UNITS_COMMON), "note": v.note,
                           "hourly_note": v.hour_note or "", "monthly_product_note": v.month_note or "",
                           "time_steps": list(v.steps) if v.steps else list(TIME_STEPS)} for v in e._vars],
            "not_offered": [{"dataset": d, "time_step": t, "why": e.reason(d, t)}
                            for d in DATASETS for t in TIME_STEPS if e.reason(d, t)],
            "from_hours": [{"dataset": d, "time_step": t} for d in DATASETS for t in TIME_STEPS
                           if not e.reason(d, t) and e.need(d, t).kind == KIND_HOURLY],
            "notes_where": _notes_where(e),
        })
    return {
        "about": "What ERA5 Climate Data offers. Written by era5_climate.write_catalog from the engine's own "
                 "lists and read by the add-in's window: do not edit it by hand.",
        "datasets": [{"name": d, "comment": SETS[d]["comment"], "first_day": SETS[d]["first"].isoformat(),
                      "cell_degrees": 1.0 / SETS[d]["per_degree"], "hourly_product": SETS[d][KIND_HOURLY],
                      "monthly_product": SETS[d][KIND_MONTHLY]} for d in DATASETS],
        "time_steps": list(TIME_STEPS),
        "default_dataset": SET_ERA5,
        "default_time_step": STEP_DAILY,
        "units": list(UNIT_CHOICES),
        "default_units": UNITS_COMMON,
        "waves_suffix": WAVES_SUFFIX,
        "elements": elements,
        "default_max_gb": DEFAULT_MAX_GB,
        "default_wait_minutes": DEFAULT_WAIT_MINUTES,
        "long_wait_minutes": LONG_WAIT_MINUTES,
    }


def catalog_text():
    return json.dumps(catalog(), indent=1, sort_keys=True) + "\n"


def write_catalog(folder=None):
    """Writes era5_elements.json beside this file (or into ``folder``). Run after any change to the lists:
    python -c "import era5_climate; era5_climate.write_catalog()" in this folder. A test compares the two."""
    path = os.path.join(folder or os.path.dirname(os.path.abspath(__file__)), CATALOG_NAME)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(catalog_text())
    return path


def elements_from(choices):
    """The elements named by key or by label; the tool's default choices when none is named."""
    if not choices:
        return [e for e in ELEMENTS if e.default]
    if isinstance(choices, str):
        choices = [c for c in choices.split(";") if c.strip()]
    got = []
    for c in choices:
        if isinstance(c, str):
            name = c.strip().strip("'\"")
            e = BY_KEY.get(name) or BY_LABEL.get(name)
            if e is None:
                raise Era5Error("'{}' is not a choice of this tool. The choices are: {}.".format(
                    name, "; ".join(LABELS)))
        else:
            e = c
        if e not in got:
            got.append(e)
    return got


# ---------------------------------------------------------------------------
#  the cells
# ---------------------------------------------------------------------------
class Window(object):
    """A block of a dataset's cells. The cells' CENTERS lie on whole steps of the cell size (a quarter or a
    tenth of a degree), so a cell is named by whole numbers: column ``k`` has its center at longitude
    k / per_degree, row ``j`` at latitude j / per_degree. Rows are kept north to south. ``per`` is given for
    cells that are not the dataset's own (the ocean waves of ERA5 are on cells of half a degree)."""

    def __init__(self, dataset, k_west, j_north, cols, rows, per=None):
        self.dataset = dataset
        self.per = int(per or SETS[dataset]["per_degree"])
        self.cell = 1.0 / self.per
        self.k_west, self.j_north, self.cols, self.rows = int(k_west), int(j_north), int(cols), int(rows)

    def lon_centers(self):
        return [(self.k_west + i) / float(self.per) for i in range(self.cols)]

    def lat_centers(self):
        return [(self.j_north - i) / float(self.per) for i in range(self.rows)]

    def lon_edges(self):
        return [(self.k_west - 0.5 + i) / self.per for i in range(self.cols + 1)]

    def lat_edges(self):
        """North to south. The rows at the poles are half rows: their outer edge is the pole."""
        return [max(-90.0, min(90.0, (self.j_north + 0.5 - i) / self.per)) for i in range(self.rows + 1)]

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

    def crosses_180(self):
        """True when the cells run on past the 180th meridian: the east end is at a longitude of 180 or more."""
        return self.k_west + self.cols - 1 >= 180 * self.per or self.k_west < -180 * self.per

    def area(self):
        """The rectangle to ask Copernicus for: the outermost cell centers, as north, west, south, east. Each
        longitude is given between -180 and 180. Cells that run on past the 180th meridian are therefore asked
        for with a west edge GREATER than the east edge (179 and -179): the form in which Copernicus was seen
        to take such a rectangle on 25 December 2026, answering with one file whose longitudes run on past 180
        (179.0, 179.25 ... 181.0)."""
        lat, lon = self.lat_centers(), self.lon_centers()
        return [lat[0], _in_range(lon[0]), lat[-1], _in_range(lon[-1])]

    def columns_of(self, lats, lons, tolerance=1e-4):
        """For each column of these cells, the column of a file (its ``lats`` and ``lons``) that lies on the
        same meridian: the same longitude, or 360 degrees from it. None when the file is not on these cells. A
        file read by ``read_fields`` has its longitudes between -180 and 180 and in rising order, so the
        columns of cells that run on past the 180th meridian are found in another order than the cells'."""
        mine_lat = self.lat_centers()
        if len(lats) != len(mine_lat) or len(lons) != self.cols:
            return None
        if not all(abs(float(a) - b) <= tolerance for a, b in zip(lats, mine_lat)):
            return None
        whole, where = 360 * self.per, {}
        for i, lon in enumerate(lons):
            k = float(lon) * self.per
            if abs(k - round(k)) > tolerance * self.per:
                return None                                  # not on a cell center at all
            where.setdefault(int(round(k)) % whole, []).append(i)
        order = []
        for i in range(self.cols):
            hit = where.get((self.k_west + i) % whole)
            if not hit or len(hit) != 1:
                return None
            order.append(hit[0])
        return order

    def same_cells(self, lats, lons, tolerance=1e-4):
        """True when a file's cells are these cells, in this order (a longitude may be 360 degrees off)."""
        return self.columns_of(lats, lons, tolerance) == list(range(self.cols))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """For the requests that carry the key. Python follows a redirect by itself and sends the same headers
    to the new address, so an answer that pointed elsewhere would have carried the key to another computer
    (independent review, 2026-12-25; Copernicus was never seen to answer so). With this, such an answer is
    an error, and the key goes to the address the tool was given and to no other."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_KEYED = urllib.request.build_opener(_NoRedirect)


def _wrap(lon):
    """A longitude brought between -180 (included) and 180 (not included)."""
    return ((float(lon) + 180.0) % 360.0) - 180.0


def _in_range(lon):
    """A cell center as it is put in a request: itself when it lies between -180 and 180, else wrapped."""
    return lon if -180.0 <= lon < 180.0 else round(_wrap(lon), 9)


def _placed(west, east):
    """A stretch of longitude with numbers past 180 degrees, as the tool writes it: its west edge between -180
    and 180 and its east edge running on past 180 (170 to 190, also when it was given as -190 to -170). A
    stretch that would then end past 360 (it begins east of Greenwich and ends east of Greenwich again, as
    160 to 460) is written a whole turn lower, from below -180 (-200 to 100), so that no longitude of a file
    is past 360 degrees either way."""
    west, east = float(west), float(east)
    if not -180.0 <= west < 180.0:
        turn = math.floor((west + 180.0) / 360.0) * 360.0
        west, east = west - turn, east - turn
    if east > 360.0:
        west, east = west - 360.0, east - 360.0
    return west, east


BAD_BOX = ("The study area's rectangle needs a west edge that is not greater than its east edge, longitudes from "
           "-360 to 360, a width of no more than 360 degrees, and a south edge that is not greater than its north "
           "edge, both from -90 to 90. A rectangle across the 180th meridian is given with an east edge past 180 "
           "(170 and 190) or a west edge below -180 (-190 and -170).")


# A coordinate this close past 180 degrees of longitude, or 90 of latitude, is the edge itself, moved by the
# rounding of a feature class: a polygon drawn from 178 to 180 comes from ArcGIS with the extent
# 180.0000000000001, and was refused as crossing the meridian (and, once such areas were taken across it, said to
# lie on both sides of it) until 2026-12-25 (independent review). A millionth of a degree is 0.1 m at most.
EDGE_SNAP = 1e-6


def _snapped(value, limit):
    """A coordinate that lies past ``limit`` or -``limit`` by EDGE_SNAP at most, brought back onto it."""
    value = float(value)
    if limit < value <= limit + EDGE_SNAP:
        return float(limit)
    if -limit - EDGE_SNAP <= value < -limit:
        return -float(limit)
    return value


def _wrapped_spans(spans):
    """Stretches of longitude brought between -180 and 180. One that runs on past 180 degrees (or begins below
    -180) becomes two, one on each side of the 180th meridian; one that is 360 degrees wide or more is the
    whole circle."""
    out = []
    for a, b in spans:
        a, b = min(float(a), float(b)), max(float(a), float(b))
        if b - a >= 360.0:
            return [(-180.0, 180.0)]
        if not -180.0 <= a <= 180.0:
            turn = math.floor((a + 180.0) / 360.0) * 360.0
            a, b = a - turn, b - turn
        if b <= 180.0:
            out.append((a, b))
        else:
            out += [(a, 180.0), (-180.0, b - 360.0)]
    return out


def longitude_band(spans, any_width=False):
    """The band of longitude that holds stretches of longitude (west, east): (west, east, across, plain, other).

    ``plain`` is the band from the least longitude to the greatest, between -180 and 180. The stretches lie
    ACROSS the 180th meridian when the widest empty gap between them is not the one at 180 degrees: the band
    that leaves that gap out is narrower than the plain one, and runs on past 180 (west 179.6, east 181.2 for
    two points at 179.6 E and 178.8 W, whose plain band, 178.8 W to 179.6 E, goes round the whole globe). That
    band is taken (``across`` True) when the gap is 180 degrees wide or more, so that everything fits in half
    the globe only across the meridian; with ``any_width`` (ONE connected shape, such as a rectangle drawn on a
    map of the Pacific) whenever it is the narrower. Otherwise the plain band is taken and ``other`` is the
    narrower band across the meridian, if there is one, for a message that offers it."""
    merged = []
    for a, b in sorted(_wrapped_spans(spans)):
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    plain = (merged[0][0], merged[-1][1])
    if len(merged) < 2:
        return plain[0], plain[1], False, plain, None
    usual = merged[0][0] + 360.0 - merged[-1][1]             # the gap across 180 degrees
    k = max(range(1, len(merged)), key=lambda i: merged[i][0] - merged[i - 1][1])
    widest = merged[k][0] - merged[k - 1][1]
    band = (merged[k][0], merged[k - 1][1] + 360.0)
    if widest > usual and (any_width or widest >= 180.0):
        return band[0], band[1], True, plain, None
    return plain[0], plain[1], False, plain, (band if widest > usual else None)


def lies_across_180(spans):
    """True when stretches of longitude (west, east) lie on both sides of the 180th meridian and fit within
    half the globe only when taken across it (``longitude_band``). Two points at 179.6 E and 178.8 W are 1.6
    degrees apart across the meridian; their plain rectangle, from 178.8 W to 179.6 E, is a band round the
    whole globe, which the tool asked Copernicus for without a word until 2026-12-25 (independent review).
    Features spread round the globe (no gap of 180 degrees) are not across it: their rectangle is the plain
    one, as before."""
    return longitude_band(spans)[2]


def _num(value):
    """A number of degrees for a message: three decimals at most, no zeros at its end (181.2, -170, 0)."""
    text = "{:.3f}".format(float(value)).rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def _lon_words(lon):
    """181.2 -> '181.2 (178.8 W)': a longitude past 180 degrees, and the meridian it is."""
    lon = float(lon)
    if -180.0 <= lon <= 180.0:
        return _num(lon)
    w = _wrap(lon)
    return "{} ({} {})".format(_num(lon), _num(abs(w)), "W" if w < 0 else "E")


def _lon_spans(g, projected=False):
    """The stretches of longitude (west, east) of a geometry on WGS 84: of each point, and of each part of a
    polyline or polygon. A shape drawn on a projected map of the Pacific comes from ArcGIS as one part whose
    vertices jump from one side of 180 degrees to the other, or with longitudes past 180 (``projected``): each
    of its short sides then covers the shorter way between its two ends. A shape drawn in degrees is taken as
    ArcGIS takes it, from its least longitude to its greatest. (The rule of weather_stations._lon_spans.)"""
    def wrap(x):
        return x if -180.0 <= x <= 180.0 else ((x + 180.0) % 360.0) - 180.0

    try:
        if g.type == "point":
            p = g.firstPoint
            return [(wrap(p.X), wrap(p.X))]
        if g.type == "multipoint":
            return [(wrap(p.X), wrap(p.X)) for p in g if p is not None]
        out = []
        for part in g:
            xs = [p.X for p in part if p is not None]
            if not xs:
                continue
            if projected and (max(xs) - min(xs) > 180.0 or min(xs) < -180.0 or max(xs) > 180.0):
                ws = [wrap(x) for x in xs]
                for x1, x2 in zip(ws, ws[1:] or ws):
                    lo, hi = min(x1, x2), max(x1, x2)
                    out += [(lo, hi)] if hi - lo <= 180.0 else [(hi, 180.0), (-180.0, lo)]
            else:
                out.append((min(xs), max(xs)))
        if out:
            return out
    except Exception:                                            # noqa: BLE001
        pass
    e = g.extent
    return [(e.XMin, e.XMax)]


def window_for_box(dataset, box, margin=1, per=None):
    """The cells that hold the rectangle ``box`` (west, south, east, north, in degrees), with ``margin`` more
    cells on every side. ``per`` (cells to the degree) is given for cells that are not the dataset's own."""
    if dataset not in SETS:
        raise Era5Error("The dataset must be one of: {}.".format(", ".join(DATASETS)))
    per = int(per or SETS[dataset]["per_degree"])
    west, south, east, north = [float(v) for v in box]
    if not (-360.0 <= west <= east <= 360.0 and east - west <= 360.0 and -90.0 <= south <= north <= 90.0):
        raise Era5Error(BAD_BOX)
    # A rectangle may run across the 180th meridian (Jeff, 25 December 2026): its east edge is then past 180
    # (170 to 190), or its west edge below -180 (-190 to -170, the same rectangle). The west edge is brought
    # between -180 and 180, and the cells run on past 180 to the east, as the longitudes of Copernicus's own
    # file do (_placed, which also keeps every longitude within 360 degrees).
    west, east = _placed(west, east)
    tiny = 1e-9                                              # a box that ends ON a cell edge takes no cell beyond it
    k0 = int(math.floor(west * per + 0.5 + tiny)) - margin
    k1 = int(math.ceil(east * per + 0.5 - tiny)) - 1 + margin
    j0 = int(math.floor(south * per + 0.5 + tiny)) - margin
    j1 = int(math.ceil(north * per + 0.5 - tiny)) - 1 + margin
    own_east = k1 - margin                                   # the east-most column that holds a part of the box
    within = west >= -180.0 and east <= 180.0
    # The cells centered ON the meridian hold the last half cell before it (179.875 to 180 for cells of a
    # quarter degree) and are the west-most column of the grid, at 180 W. A rectangle that reaches into that
    # half cell from the west has a strip that only those cells hold, so its cells run on past the meridian
    # to take them in, with the added cells beyond them (``reach``): the same form as a rectangle given with
    # an east edge past 180. Until 2026-12-25 such a rectangle stopped at the meridian without a word
    # (independent review); from then until 2026-12-27 the run warned and named a rectangle to type. Copernicus
    # was seen to take the form for ERA5 (25 December 2026) and for ERA5-Land (27 December 2026).
    reach = within and own_east >= 180 * per
    if within and not reach:
        k0, k1 = max(k0, -180 * per), min(k1, 180 * per - 1)    # a rectangle that ends before that half cell
    elif k1 - k0 + 1 >= 360 * per:
        k0, k1 = -180 * per, 180 * per - 1                   # the whole circle: every cell once, from 180 W
        reach = False                                        # (the cells on the meridian are its first column)
    j0, j1 = max(j0, -90 * per), min(j1, 90 * per)
    if k1 < k0:
        k1 = k0
    if j1 < j0:
        j1 = j0
    window = Window(dataset, k0, j1, k1 - k0 + 1, j1 - j0 + 1, per)
    window.took_meridian = (180 * per - 0.5) / per if reach else None    # where the last half cell begins
    return window


def meridian_taken_words(window, box, what="cells"):
    """What a run says of a study area that reaches into the last half cell before the 180th meridian from
    the west, or None: the cells that hold that strip are centered on the meridian, and the file takes them
    in by running on past 180."""
    edge = getattr(window, "took_meridian", None)
    if edge is None:
        return None
    last = window.lon_centers()[-1]
    return ("The study area reaches to {} degrees east, into the last half cell before the 180th meridian. The "
            "{} that hold the strip from {} to 180 degrees are centered on the meridian itself, so the file "
            "takes them in: its longitudes run on past 180, to {}, as those of Copernicus's own files "
            "do.".format(_num(float(box[2])), what, _num(edge), _lon_words(last)))


def _zone_term(lat_degrees):
    """The authalic-latitude term of the WGS 84 ellipsoid: the area of the zone between the equator and a
    parallel is proportional to it."""
    f = 1.0 / WGS84_INV_F
    e2 = f * (2.0 - f)
    e = math.sqrt(e2)
    s = math.sin(math.radians(lat_degrees))
    return s / (1.0 - e2 * s * s) + math.log((1.0 + e * s) / (1.0 - e * s)) / (2.0 * e)


def cell_areas_km2(lat_edges, cell_degrees):
    """The true area in square kilometers of a cell in each row, on the WGS 84 ellipsoid."""
    f = 1.0 / WGS84_INV_F
    b = WGS84_A * (1.0 - f)
    k = b * b / 2.0 * math.radians(cell_degrees) / 1e6
    terms = [_zone_term(v) for v in lat_edges]
    return [abs(k * (terms[i] - terms[i + 1])) for i in range(len(lat_edges) - 1)]


# ---------------------------------------------------------------------------
#  the time steps
# ---------------------------------------------------------------------------
_EPOCH = datetime.datetime(1900, 1, 1)


def hour_number(when):
    """Whole hours from 1 January 1900 to a date and time (to the nearest hour)."""
    return int(math.floor((when - _EPOCH).total_seconds() / 3600.0 + 0.5))


def hour_time(number):
    return _EPOCH + datetime.timedelta(hours=int(number))


def as_date(value):
    """A date from a date, a datetime or text such as 2025-01-31."""
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    text = str(value or "").strip()
    for form in ("%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y", "%Y-%m-%d %H:%M:%S", "%m/%d/%Y %I:%M:%S %p", "%Y-%m", "%Y%m%d"):
        try:
            return datetime.datetime.strptime(text, form).date()
        except ValueError:
            pass
    raise Era5Error("'{}' is not a date. Write a date as 2025-01-31.".format(text))


class Step(object):
    """One time step of the output: ``start`` and ``end`` name it (the end is the start of the next step);
    ``first_hour`` and ``hours`` are the hours of Copernicus's clock (UTC) that make it up."""

    def __init__(self, start, end, label, first_hour, hours):
        self.start, self.end, self.label = start, end, label
        self.first_hour, self.hours = int(first_hour), int(hours)

    @property
    def last_hour(self):
        return self.first_hour + self.hours - 1


def _month_after(d):
    return datetime.date(d.year + (d.month == 12), d.month % 12 + 1, 1)


def plan_steps(time_step, date_from, date_to, day_offset=0):
    """The time steps from ``date_from`` to ``date_to``, both taken in. ``day_offset`` is the whole hours the
    days' clock is ahead of UTC (-7 for a day that begins at 0700 UTC): a day, and a month worked out from
    hours, runs from midnight to midnight of that clock. Hourly steps are UTC hours."""
    a, b = as_date(date_from), as_date(date_to)
    if b < a:
        raise Era5Error("The last date is before the first date.")
    shift = datetime.timedelta(hours=int(day_offset))
    steps = []
    if time_step == STEP_HOURLY:
        t = datetime.datetime(a.year, a.month, a.day)
        end = datetime.datetime(b.year, b.month, b.day) + datetime.timedelta(days=1)
        hour = datetime.timedelta(hours=1)
        while t < end:
            steps.append(Step(t, t + hour, t.strftime("%Y-%m-%d %H:00"), hour_number(t), 1))
            t += hour
    elif time_step == STEP_DAILY:
        day = datetime.timedelta(days=1)
        d = a
        while d <= b:
            t = datetime.datetime(d.year, d.month, d.day)
            steps.append(Step(t, t + day, d.isoformat(), hour_number(t - shift), 24))
            d += day
    elif time_step == STEP_MONTHLY:
        d = datetime.date(a.year, a.month, 1)
        while d <= b:
            nxt = _month_after(d)
            t, t1 = datetime.datetime(d.year, d.month, 1), datetime.datetime(nxt.year, nxt.month, 1)
            steps.append(Step(t, t1, d.strftime("%Y-%m"), hour_number(t - shift), (nxt - d).days * 24))
            d = nxt
    else:
        raise Era5Error("The time step must be one of: {}.".format(", ".join(TIME_STEPS)))
    return steps


def months_of_hours(first_hour, last_hour):
    """The (year, month) pairs of Copernicus's clock that hold the hours from first to last."""
    a, b = hour_time(first_hour), hour_time(last_hour)
    d, end = datetime.date(a.year, a.month, 1), datetime.date(b.year, b.month, 1)
    got = []
    while d <= end:
        got.append((d.year, d.month))
        d = _month_after(d)
    return got


def months_and_days(first_hour, last_hour):
    """The (year, month) pairs of Copernicus's clock that hold the hours from first to last and, for a first
    or last month that is needed only in part, the days of it that are needed: {(year, month): [days]}."""
    a, b = hour_time(first_hour).date(), hour_time(last_hour).date()
    months = months_of_hours(first_hour, last_hour)
    part = {}
    for y, m in (months[0], months[-1]):
        n = calendar.monthrange(y, m)[1]
        lo = a.day if (y, m) == (a.year, a.month) else 1
        hi = b.day if (y, m) == (b.year, b.month) else n
        if lo > 1 or hi < n:
            part[(y, m)] = ["%02d" % d for d in range(lo, hi + 1)]
    return months, part


def offset_for(box):
    """The whole hours that the local standard time of the study area's middle is ahead of UTC, from its
    longitude alone (15 degrees to the hour): no country's clock, no daylight saving."""
    middle = (float(box[0]) + float(box[2])) / 2.0
    if not -180.0 <= middle <= 180.0:
        middle = _wrap(middle)                               # a study area across the 180th meridian
    return int(max(-12, min(14, math.floor(middle / 15.0 + 0.5))))


def offset_words(offset):
    if not offset:
        return "UTC"
    return "UTC{}{}".format("+" if offset > 0 else "-", abs(int(offset)))


# ---------------------------------------------------------------------------
#  the key
# ---------------------------------------------------------------------------
def stored_key():
    """The user's Copernicus key (personal access token), or None.

    It is the one the ERA5 Climate Data window keeps in Windows Credential Manager, under the user's own
    Windows login (entry "JennessWildlifeTools.Copernicus"; the key is the entry's password). For an account
    that has no such entry (a scheduled task, say) the environment variable ECMWF_DATASTORES_KEY is read
    instead, which is the one Copernicus's own Python client reads. The key is never written to a message, a
    file or a parameter."""
    try:
        got = G._read_windows_credential(CREDENTIAL_TARGET)
    except Exception:                                            # noqa: BLE001
        got = None
    if got and (got[1] or "").strip():
        key, where = got[1].strip(), None
    else:
        key, where = (os.environ.get(KEY_ENV) or "").strip(), KEY_ENV
    if not key:
        return None
    if not could_be_key(key):
        raise Era5Error(bad_key_words(where))
    return key


def could_be_key(text):
    """False for text that cannot be a key at all: shorter than 8 or longer than 200 characters, or with a
    space, a line break or a character outside printable ASCII in it. The rule of the window's
    CopernicusAccount.CouldBeKey. Such text is never put into a request: a line break in it made Python's own
    HTTP code refuse the header with an error that QUOTED THE WHOLE TEXT, which then went into the tool's
    messages and into the error report that asks to be e-mailed (independent review, 2026-12-25)."""
    t = text if isinstance(text, str) else ""
    return 8 <= len(t) <= 200 and all(32 < ord(c) < 127 for c in t)


def bad_key_words(where=None):
    """What is said of a saved key that cannot be a key. It names where the key is kept and no part of it."""
    return ("The Copernicus key saved on this computer ({}) cannot be a key: it is shorter than 8 or longer than "
            "200 characters, or it holds a space, a line break or another character that a key cannot hold. "
            "Nothing was sent to Copernicus. Save the key again in the ERA5 Climate Data window, on the tab "
            "Copernicus account{}.".format(
                "in the environment variable " + where if where else "in Windows Credential Manager",
                ", or correct the environment variable" if where else ""))


NO_KEY = ("No Copernicus key is saved on this computer. ERA5 needs a free account of the Copernicus Climate "
          "Data Store and its key (a personal access token), which the page " + HOW_TO + " shows when you are "
          "signed in. Save the key in the ERA5 Climate Data window, on the tab Copernicus account.")


def licence_page(dataset_id):
    return "{}/datasets/{}?tab=download#manage-licences".format(SITE, dataset_id)


# ---------------------------------------------------------------------------
#  talking to the Climate Data Store
# ---------------------------------------------------------------------------
def explain(status, body, dataset_id=None):
    """Copernicus's error, in plain words. ``body`` is its answer, a dict or text."""
    title = detail = ""
    if isinstance(body, dict):
        title, detail = str(body.get("title") or ""), str(body.get("detail") or body.get("message") or "")
    elif body:
        detail = str(body).strip()
        if detail.startswith("<"):
            detail = ""                                          # an HTML error page
    if len(detail) > 500:
        detail = detail[:500] + "..."
    if status == 401:
        return ("Copernicus did not accept the key. Copy it again from " + HOW_TO + " (signed in) and save it "
                "on the tab Copernicus account of the ERA5 Climate Data window.")
    if status == 403 and "licence" in (title + detail).lower():
        where = licence_page(dataset_id) if dataset_id else "the dataset's page"
        return ("The licence of this dataset has not been accepted on your Copernicus account. Open {} in "
                "your browser, sign in, and click Accept Terms of Use at the foot of the form. The tool cannot "
                "accept it for you. Then run again.".format(where))
    if status == 429:
        lead = "Copernicus is limiting requests from this account or this computer. Wait a few minutes and run again."
    elif status >= 500:
        lead = "The Copernicus Climate Data Store is busy or out of service right now. Try again later."
    else:
        lead = "Copernicus returned an error ({}).".format(status)
    more = " ".join(t for t in (title, detail) if t)
    return lead if not more else lead + " " + more


class Service(object):
    """The Copernicus Climate Data Store, as the engine uses it. A test gives its own in place of this one."""

    pause = 1.0                          # seconds between two requests of a run
    retry_pause = 2.0                    # seconds before a question that failed is asked again (then longer)
    waits = (3, 5, 8, 10, 15, 20, 30)    # seconds between questions about a job; the last is repeated
    question_timeout = QUESTION_TIMEOUT  # what a question about a request in the queue may take
    give_up_after = GIVE_UP_AFTER        # how long such questions go on being asked while none is answered
    trouble_waits = TROUBLE_WAITS
    fetch_tries = FETCH_TRIES
    fetch_waits = FETCH_WAITS

    def __init__(self, key=None, base=API, timeout=100):
        self.key, self.base, self.timeout = key, base.rstrip("/"), timeout

    # -- the plain call -----------------------------------------------------------------------------------
    def _scrub(self, text):
        """``text`` with the key taken out, as it is and URL-encoded (a key may hold a character that an
        address writes as a percent sign and two digits)."""
        s = str(text)
        if self.key:
            for form in (self.key, urllib.parse.quote(self.key, safe=""), urllib.parse.quote_plus(self.key)):
                s = s.replace(form, "<key>")
        return s

    def _call(self, method, path, body=None, with_key=True, dataset_id=None, tries=3, timeout=None):
        if with_key and not self.key:
            raise Era5Error(NO_KEY)
        if with_key and not could_be_key(self.key):
            raise Era5Error("The Copernicus key given cannot be a key: it is shorter than 8 or longer than 200 "
                            "characters, or it holds a space, a line break or another character that a key "
                            "cannot hold. Nothing was sent to Copernicus.")
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if with_key:
            headers["PRIVATE-TOKEN"] = self.key
        # a request that asks Copernicus to DO something (a body) is sent once; a question may be repeated
        n = max(1, tries if (method == "GET" or not with_key) else 1)
        last = None
        for attempt in range(n):
            req = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
            try:
                opened = (_KEYED.open if with_key else urllib.request.urlopen)(req, timeout=timeout or self.timeout)
                with opened as resp:
                    text = resp.read().decode("utf-8", "replace")
                try:
                    return json.loads(text or "null")
                except ValueError:
                    last = Era5Error("Copernicus returned something that is not the expected data.", 0, True,
                                     "it sent something that is not the expected data")
            except urllib.error.HTTPError as e:
                if with_key and 300 <= e.code < 400:
                    try:
                        where = urllib.parse.urlsplit(str(e.headers.get("Location") or "")).netloc
                    except Exception:                            # noqa: BLE001
                        where = ""
                    raise Era5Error(self._scrub(
                        "Copernicus answered a request that carries your key by pointing to another address{}. "
                        "The tool sends the key to Copernicus's own address only, so it did not follow, and "
                        "nothing was sent there. Try again later; if it goes on, please report it.".format(
                            " ({})".format(where) if where else "")), e.code)
                try:
                    text = e.read().decode("utf-8", "replace")
                except Exception:                                # noqa: BLE001
                    text = ""
                try:
                    answer = json.loads(text)
                except ValueError:
                    answer = text
                last = Era5Error(self._scrub(explain(e.code, answer, dataset_id)), e.code, e.code >= 500,
                                 "it answered with an error of its own, number {}".format(e.code))
                if e.code < 500:
                    raise last
            except urllib.error.URLError as e:
                if isinstance(getattr(e, "reason", None), (TimeoutError, socket.timeout)):
                    last = Era5Error("Copernicus did not answer in time. Try again.", 0, True,
                                     "it did not answer in time")
                else:
                    last = Era5Error(self._scrub(
                        "The Copernicus Climate Data Store could not be reached ({}). Check the internet "
                        "connection; in an office, the proxy settings are a question for the IT staff.".format(
                            getattr(e, "reason", e))), 0, True,
                        self._scrub("it could not be reached: {}".format(getattr(e, "reason", e))))
            except (TimeoutError, OSError, http.client.HTTPException) as e:
                last = Era5Error(self._scrub(G.silence_words("Copernicus", e)), 0, True,
                                 self._scrub("it did not answer: {}".format(e)))
            if attempt + 1 < n:
                time.sleep(self.retry_pause * (1 + 1.5 * attempt))
        raise last

    # -- questions that need no key -------------------------------------------------------------------------
    def collection(self, dataset_id):
        """The catalogue's record of a dataset: title, DOI, dates, licence."""
        return self._call("GET", "/catalogue/v1/collections/" + dataset_id, with_key=False) or {}

    def inputs_of(self, dataset_id):
        """The names a request to the dataset may hold, each with its allowed values (or None)."""
        got = self._call("GET", "/retrieve/v1/processes/" + dataset_id, with_key=False) or {}
        out = {}
        for name, spec in (got.get("inputs") or {}).items():
            schema = (spec or {}).get("schema") or {}
            out[name] = schema.get("enum") or (schema.get("items") or {}).get("enum")
        return out

    def cost(self, dataset_id, inputs):
        """(cost, limit) of a request, as Copernicus counts them, or None when it does not say."""
        try:
            got = self._call("POST", "/retrieve/v1/processes/{}/costing".format(dataset_id), {"inputs": inputs},
                             with_key=False)
            return float(got["cost"]), float(got["limit"])
        except (Era5Error, KeyError, TypeError, ValueError):
            return None

    # -- the account ------------------------------------------------------------------------------------------
    def check_key(self):
        """Raises when Copernicus does not accept the key. Nothing of the account is kept or returned."""
        self._call("POST", "/profiles/v1/account/verification/pat")
        return True

    def licences(self):
        """The ids of the licences the account has accepted."""
        got = self._call("GET", "/profiles/v1/account/licences") or {}
        return set(str(item.get("id")) for item in (got.get("licences") or []) if isinstance(item, dict))

    # -- a request ----------------------------------------------------------------------------------------------
    def submit(self, dataset_id, inputs):
        got = self._call("POST", "/retrieve/v1/processes/{}/execution".format(dataset_id), {"inputs": inputs},
                         dataset_id=dataset_id) or {}
        job = got.get("jobID")
        if not job:
            raise Era5Error("Copernicus took the request but gave it no number, so it cannot be followed.")
        return str(job)

    def status(self, job):
        """(status, what Copernicus says of it). Statuses: accepted, running, successful, failed, dismissed.
        Asked once, with a short time-out: the run asks again by itself (``_through_trouble``)."""
        got = self._call("GET", "/retrieve/v1/jobs/" + job, tries=1, timeout=self.question_timeout) or {}
        said = " ".join(str(got.get(k)) for k in ("title", "detail", "message") if got.get(k))
        return str(got.get("status") or ""), said

    def results(self, job):
        """(address of the file, its size in bytes or None). Asked once, as ``status`` is."""
        got = self._call("GET", "/retrieve/v1/jobs/{}/results".format(job), tries=1,
                         timeout=self.question_timeout) or {}
        asset = ((got.get("asset") or {}).get("value") or {}) if isinstance(got, dict) else {}
        href = asset.get("href")
        if not href:
            raise Era5Error("Copernicus finished the request but named no file to download.")
        try:
            size = int(asset.get("file:size"))
        except (TypeError, ValueError):
            size = None
        return str(href), size

    def dismiss(self, job):
        """Takes a request out of Copernicus's queue. Never raises. False when Copernicus could not be told (it
        is out of reach or out of service), so that the request may still be there; else True."""
        try:
            self._call("DELETE", "/retrieve/v1/jobs/" + job, tries=1, timeout=self.question_timeout)
        except Era5Error as e:
            return not e.passing
        except Exception:                                        # noqa: BLE001
            return False
        return True

    def fetch(self, href, path, size=None, cancelled=None, progress=None):
        """Downloads the file of a finished request to ``path``. The key is NOT sent: the address is on
        Copernicus's file store, which asks for none. A file that came short of what was promised is not
        kept. Returns the bytes written."""
        part = path + ".part"
        req = urllib.request.Request(href, headers={"User-Agent": USER_AGENT})
        try:
            resp = urllib.request.urlopen(req, timeout=self.timeout)
        except urllib.error.HTTPError as e:
            raise Era5Error(self._scrub(explain(e.code, "")), e.code, e.code >= 500,
                            "Copernicus's file store answered with an error of its own, number {}".format(e.code))
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            why = self._scrub(str(getattr(e, "reason", e)))
            raise Era5Error("The file Copernicus made could not be downloaded ({}).".format(why), 0, True,
                            "its file store could not be reached: {}".format(why))

        def local(e):
            # the computer's own trouble (a full or locked drive) is not Copernicus's, and is not tried again
            return Era5Error("The file Copernicus sent could not be written to the folder of temporary files, "
                             "{} ({}). Check the free space on that drive.".format(os.path.dirname(part), e))

        got = 0
        try:
            promised = G.promised_length(resp)
            try:
                f = open(part, "wb")
            except OSError as e:
                raise local(e)
            with f:
                while True:
                    if cancelled is not None and cancelled():
                        raise Cancelled()
                    try:
                        piece = resp.read(262144)
                    except (TimeoutError, OSError, http.client.HTTPException) as e:
                        why = self._scrub(str(e))
                        raise Era5Error("The download from Copernicus stopped part way ({}). Run again.".format(
                            why), 0, True, "the download stopped part way: {}".format(why))
                    if not piece:
                        break
                    try:
                        f.write(piece)
                    except OSError as e:
                        raise local(e)
                    got += len(piece)
                    if progress is not None:
                        progress(got, promised or size)
            for want in (promised, size):
                if want is not None and got != want:
                    raise Era5Error("The download from Copernicus was cut short: {} of {} bytes came. Run "
                                    "again.".format(n0(got), n0(want)), 0, True,
                                    "it was cut short: {} of {} bytes came".format(n0(got), n0(want)))
            try:
                os.replace(part, path)
            except OSError as e:
                raise local(e)
            return got
        finally:
            try:
                resp.close()
            except Exception:                                    # noqa: BLE001
                pass
            _remove(part)


def _remove(path):
    try:
        if path and os.path.isfile(path):
            os.remove(path)
    except OSError:
        pass


# ---------------------------------------------------------------------------
#  requests no larger than Copernicus allows
# ---------------------------------------------------------------------------
ALL_DAYS = ["%02d" % d for d in range(1, 32)]
ALL_HOURS = ["%02d:00" % h for h in range(24)]


class Ask(object):
    """One request: a product, its variables, years, months and (for hours) days, on a rectangle.
    ``product`` names the monthly product where it is not the plain one; ``params`` are the numbers of the
    variables asked for, as the file will name them."""

    def __init__(self, dataset_id, kind, names, years, months, area, days=None, allowed=None, params=None,
                 product=None):
        self.dataset_id, self.kind, self.names = dataset_id, kind, list(names)
        self.years, self.months = sorted(years), sorted(months)
        self.days = list(days) if days else list(ALL_DAYS)
        self.area, self.allowed = list(area), allowed
        self.params = list(params) if params is not None else None
        self.product = product
        self.piece = None                                        # the file of the run it is for
        self.again = False                                       # asked a second time, for what a file lacked
        self.cost = None                                         # what Copernicus says the request costs

    def inputs(self):
        got = {"variable": self.names, "year": ["%04d" % y for y in self.years],
               "month": ["%02d" % m for m in self.months], "area": self.area,
               "data_format": "netcdf", "download_format": "unarchived"}
        if self.kind == KIND_HOURLY:
            got.update({"product_type": ["reanalysis"], "day": self.days, "time": ALL_HOURS})
        else:
            got.update({"product_type": [self.product or PRODUCT_MONTHLY], "time": ["00:00"]})
        if self.allowed is not None:                             # a dataset takes only the names it lists
            got = {k: v for k, v in got.items() if k in self.allowed}
        return got

    def first(self):
        return (self.years[0], self.months[0], self.days[0])

    def copy(self, **changes):
        a = Ask(self.dataset_id, self.kind, self.names, self.years, self.months, self.area, self.days,
                self.allowed, self.params, self.product)
        a.piece, a.again = self.piece, self.again
        for k, v in changes.items():
            setattr(a, k, list(v))
        return a

    def halves(self):
        """Two requests that together ask for the same, or None when this one cannot be cut."""
        for name in ("years", "months") + (("days",) if self.kind == KIND_HOURLY else ()):
            seq = getattr(self, name)
            if name == "days":
                # Days are cut only when one year and one month are left, and then only the days that the
                # month HAS are shared out. Until 2026-12-25 the list 01 to 31 was halved as it stood: a
                # February on a large study area came down to a request for the days 30 and 31, and the run
                # crashed ("day is out of range for month") after its first download (independent review).
                last = min(calendar.monthrange(y, m)[1] for y in self.years for m in self.months)
                seq = [d for d in seq if int(d) <= last]
            if len(seq) > 1:
                mid = len(seq) // 2
                return [self.copy(**{name: seq[:mid]}), self.copy(**{name: seq[mid:]})]
        return None

    def fields(self):
        """How many fields (a variable at a time) the request asks for. Copernicus's own count of a request's
        cost is NOT this number (it weighs the variables), but it grows with it."""
        if self.kind == KIND_HOURLY:
            days = 0
            for y in self.years:
                for m in self.months:
                    n = calendar.monthrange(y, m)[1]
                    days += sum(1 for d in self.days if int(d) <= n)
            return days * 24 * len(self.names)
        return len(self.years) * len(self.months) * len(self.names)

    def words(self):
        y = "{}".format(self.years[0]) if len(self.years) == 1 else "{} to {}".format(self.years[0], self.years[-1])
        if len(self.months) == 12:
            return y
        m = "month {}".format(self.months[0]) if len(self.months) == 1 else "months {} to {}".format(
            self.months[0], self.months[-1])
        d = ""
        if self.kind == KIND_HOURLY and len(self.days) < len(ALL_DAYS):
            d = ", day {}".format(int(self.days[0])) if len(self.days) == 1 else ", days {} to {}".format(
                int(self.days[0]), int(self.days[-1]))
        return "{}, {}{}".format(y, m, d)

    def values(self, cells):
        """About how many values the request's file holds (no fewer)."""
        times = len(self.years) * len(self.months) * (len(self.days) * 24 if self.kind == KIND_HOURLY else 1)
        return float(times) * len(self.names) * cells


UNKNOWN_HOURLY_YEARS = 1             # with no word from Copernicus on cost: hours are asked a year at a time


MAX_REQUEST_VALUES = 50e6            # the most values taken in one request: its file is read into memory whole


def expected_wait(dataset, ask):
    """About how many seconds Copernicus takes to make the file of one request. A ROUGH figure, drawn from
    the waits of this tool's own requests of December 2026: for hours of ERA5 from 29 s for a cost (as
    Copernicus counts it) of 864 to 686 s for 105,120; for hours of ERA5-Land from 45 s for 288 to 559 s for 8,928 (and once
    437 s for 2,976); for monthly means 28 to 129 s. Copernicus's queue decides, and it gives no figure."""
    cost = ask.cost if getattr(ask, "cost", None) is not None else float(ask.fields())
    if ask.kind == KIND_MONTHLY:
        return 45.0 + 0.5 * cost
    if dataset == SET_LAND:
        return 30.0 + 0.065 * cost
    return 40.0 + 0.0065 * cost


def wait_words(seconds):
    """A wait in round words: nothing finer than Copernicus's queue allows."""
    minutes = seconds / 60.0
    if minutes < 1.5:
        return "about a minute"
    if minutes < 90:
        return "about {} minutes".format(int(round(minutes)))
    hours = minutes / 60.0
    return "about {:.1f} hours".format(hours) if hours < 10 else "about {} hours".format(int(round(hours)))


def in_land_fault(year, month):
    return LAND_FAULT_FIRST <= (year, month) <= LAND_FAULT_LAST


def monthly_streams(dataset, names, params, totals, months):
    """How the monthly means are asked for: a list of (names, params, product, months). One request serves
    for all, except in ERA5-Land, where (1) snow_depth and snow_cover are asked for by themselves, and (2) the
    amounts of September 2022 to February 2024 are asked of the product by hour of day (see LAND_FAULT_FIRST)."""
    pairs = list(zip(names, params))
    if dataset != SET_LAND:
        return [(list(names), list(params), None, list(months))]
    alone = [p for p in pairs if p[0] in LAND_MONTHLY_ALONE]
    rest = [p for p in pairs if p[0] not in LAND_MONTHLY_ALONE]
    faulty = [m for m in months if in_land_fault(*m)]
    sound = [m for m in months if not in_land_fault(*m)]
    sums = [p for p in rest if p[0] in totals]
    out = []

    def add(some, product, when):
        if some and when:
            out.append(([p[0] for p in some], [p[1] for p in some], product, list(when)))

    if sums and faulty:
        add(rest, None, sound)
        add([p for p in rest if p[0] not in totals], None, faulty)
        add(sums, PRODUCT_BY_HOUR, faulty)
    else:
        add(rest, None, months)
    add(alone, None, months)
    return out


def plan_asks(dataset_id, kind, names, months, area, service, allowed=None, days=None, cells=1, params=None,
              product=None):
    """The requests that fetch ``months`` (a list of (year, month)), each within Copernicus's limit, in the
    order of time. Years that need the same months go into one request, which is then cut in two for as
    long as Copernicus says it is too large, or its file would be too large to read at once (``cells`` is
    the number of cells of the study area). ``days`` names the months that are needed only in part, with
    the days of them that are needed: each of those is a request of its own."""
    days = days or {}
    by_year = {}
    for y, m in months:
        if (y, m) not in days:
            by_year.setdefault(y, set()).add(m)
    groups = {}
    for y in sorted(by_year):
        groups.setdefault(tuple(sorted(by_year[y])), []).append(y)
    out = []
    known = {}

    def price(ask):
        """What Copernicus says the request costs. Requests of the same shape (as many years, the same months
        and days) cost the same but for a leap day, so Copernicus is asked once for each shape, and again
        only where the answer is within 3 percent of the limit."""
        shape = (len(ask.years), tuple(ask.months), tuple(ask.days) if kind == KIND_HOURLY else ())
        if shape in known:
            got = known[shape]
            if got is None or not 0.97 * got[1] <= got[0] <= 1.03 * got[1]:
                return got
        if known.get("silent"):
            return None
        priced = service.cost(dataset_id, ask.inputs())
        if priced is None:
            known["silent"] = True                              # Copernicus does not say: it is not asked again
        known[shape] = priced
        return priced

    def fit(ask):
        priced = price(ask)
        too_large = (priced is not None and priced[0] > priced[1]) or (
            priced is None and kind == KIND_HOURLY and len(ask.years) > UNKNOWN_HOURLY_YEARS) or (
            ask.values(cells) > MAX_REQUEST_VALUES)
        if not too_large:
            ask.cost = None if priced is None else float(priced[0])
            out.append(ask)
            return
        parts = ask.halves()
        if parts is None:
            raise Era5Error("One day of these values on this study area is more than can be asked for in one "
                            "request. Use a smaller study area, or fewer choices.")
        for p in parts:
            if p.fields() > 0:                                   # never a request for days its month lacks
                fit(p)

    for month_set, years in groups.items():
        # a run of years with a gap in it is asked run by run, so that the requests stay in the order of time
        run = [years[0]]
        for y in years[1:] + [None]:
            if y is not None and y == run[-1] + 1:
                run.append(y)
                continue
            fit(Ask(dataset_id, kind, names, run, month_set, area, allowed=allowed, params=params, product=product))
            run = [y]
    for (y, m), some in sorted(days.items()):
        fit(Ask(dataset_id, kind, names, [y], [m], area, days=some, allowed=allowed, params=params, product=product))
    out.sort(key=lambda a: a.first())
    return out


# ---------------------------------------------------------------------------
#  reading Copernicus's files
# ---------------------------------------------------------------------------
class Field(object):
    """One variable of a file from Copernicus: ``data`` is (times, rows north to south, columns west to
    east), NaN where there is no value; ``hours`` are the hour numbers of its times; ``prelim`` says, time by
    time, whether Copernicus marks the values as preliminary."""

    def __init__(self, param, name, units, hours, lats, lons, data, prelim=None):
        self.param, self.name, self.units = param, name, units
        self.hours, self.lats, self.lons, self.data = hours, lats, lons, data
        self.prelim = prelim


_TIME_NAMES, _LAT_NAMES, _LON_NAMES = ("valid_time", "time"), ("latitude", "lat"), ("longitude", "lon")

# Copernicus's files carry "expver": 0001 for final values and 0005 for the preliminary ones of the newest
# months (ERA5T), which it may still replace. Seen on 4 December 2026: in a file of hours it is a text value
# for every time; in a file of one month it is a single text value.
EXPVER_PRELIMINARY = "0005"


def _preliminary(ds, time_name, count):
    """For each of the ``count`` times of a file: are its values marked preliminary? Never raises."""
    import numpy as np

    out = np.zeros(count, dtype=bool)
    try:
        var = ds.variables.get("expver")
        if var is None:
            return out
        raw = var[...]
        if isinstance(raw, (str, bytes)):
            values = [raw]
        else:
            values = list(np.atleast_1d(np.ma.filled(raw, "")).ravel())
        values = [(v.decode("ascii", "replace") if isinstance(v, bytes) else str(v)).strip() for v in values]
        if len(values) == count and tuple(var.dimensions) == (time_name,):
            out[:] = [v == EXPVER_PRELIMINARY for v in values]
        elif len(values) == 1:
            out[:] = values[0] == EXPVER_PRELIMINARY
    except Exception:                                            # noqa: BLE001
        pass
    return out


def _hours_of(var):
    import netCDF4
    import numpy as np

    values = np.atleast_1d(np.ma.filled(var[:], 0))
    calendar = getattr(var, "calendar", "standard")
    try:
        times = netCDF4.num2date(values, var.units, calendar, only_use_cftime_datetimes=False,
                                 only_use_python_datetimes=True)
    except TypeError:
        times = netCDF4.num2date(values, var.units, calendar)
    out = []
    for t in np.atleast_1d(times):
        out.append(hour_number(datetime.datetime(t.year, t.month, t.day, t.hour, t.minute, t.second)))
    return np.array(out, dtype="int64")


def _fields_of(ds):
    import numpy as np

    def find(names):
        for n in names:
            if n in ds.variables and n in ds.dimensions:
                return n
        return None

    tn, yn, xn = find(_TIME_NAMES), find(_LAT_NAMES), find(_LON_NAMES)
    if not (tn and yn and xn):
        return []
    hours = _hours_of(ds.variables[tn])
    prelim = _preliminary(ds, tn, len(hours))
    lats = np.asarray(np.ma.filled(ds.variables[yn][:], np.nan), dtype="f8")
    lons = np.asarray(np.ma.filled(ds.variables[xn][:], np.nan), dtype="f8")
    lons = np.where(lons > 180.0, lons - 360.0, lons)
    got = []
    for name, var in ds.variables.items():
        dims = var.dimensions
        if not (tn in dims and yn in dims and xn in dims):
            continue
        a = np.ma.filled(var[:].astype("f4"), np.nan)
        extra = [i for i, d in enumerate(dims) if d not in (tn, yn, xn)]
        if any(a.shape[i] != 1 for i in extra):
            raise Era5Error("A file from Copernicus is laid out in a way this tool does not know (the variable "
                            "{} has the dimensions {}).".format(name, ", ".join(dims)))
        a = a.squeeze(axis=tuple(extra)) if extra else a
        kept = [d for d in dims if d in (tn, yn, xn)]
        a = np.transpose(a, (kept.index(tn), kept.index(yn), kept.index(xn)))
        if len(lats) > 1 and lats[0] < lats[-1]:
            a = a[:, ::-1, :]
        order = np.argsort(lons, kind="stable")
        if not np.array_equal(order, np.arange(len(lons))):
            a = a[:, :, order]
        try:
            param = int(getattr(var, "GRIB_paramId"))
        except (AttributeError, TypeError, ValueError):
            param = None
        got.append(Field(param, name, getattr(var, "units", ""), hours,
                         np.sort(lats)[::-1], np.sort(lons), np.ascontiguousarray(a), prelim))
    return got


NOTHING_IN_FILE = "The file Copernicus sent holds none of the values that were asked for."


def read_fields(path):
    """Every variable of a file from Copernicus: a netCDF file, or a zip file that holds netCDF files."""
    import netCDF4

    with open(path, "rb") as f:
        head = f.read(4)
    fields = []
    try:
        if head[:2] == b"PK":
            with zipfile.ZipFile(path) as z:
                for name in z.namelist():
                    if name.lower().endswith(".nc"):
                        ds = netCDF4.Dataset("inside.nc", memory=z.read(name))
                        try:
                            fields += _fields_of(ds)
                        finally:
                            ds.close()
        else:
            ds = netCDF4.Dataset(path)
            try:
                fields += _fields_of(ds)
            finally:
                ds.close()
    except Era5Error:
        raise
    except Exception as e:                                       # noqa: BLE001
        raise Era5Error("The file Copernicus sent could not be read ({}).".format(e))
    if not fields:
        raise Era5Error(NOTHING_IN_FILE)
    return fields


class HourStore(object):
    """Hourly values waiting to be made into time steps: for each variable number, (hours, rows, cols)."""

    def __init__(self):
        import numpy as np

        self.t = np.empty(0, dtype="int64")
        self.a = {}
        self.gaps = {}               # variable number: [its name in the file, the hours it came without]

    def feed(self, fields):
        import numpy as np

        if not fields:
            return
        hours = fields[0].hours
        ragged = False
        for f in fields:
            if f.param is None:
                raise Era5Error("The variables of a file from Copernicus do not share one set of hours.")
            if len(f.hours) != len(hours) or not np.array_equal(f.hours, hours):
                ragged = True
        new = {}
        if not ragged:
            for f in fields:
                new[f.param] = f.data
        else:
            # Copernicus sends each kind of variable in a file of its own, and the files of one answer need
            # not hold the same hours. Each variable is laid on all the hours of the answer, with no value
            # where it has none, so that only the time steps that draw on those hours are empty, and only for
            # that variable. Until 2026-12-25 the whole run stopped here (independent review, which inferred
            # from ECMWF's documentation that the amounts of ERA5's first day, 1 January 1940, begin at 07 UTC;
            # no such file was seen).
            hours = np.unique(np.concatenate([np.asarray(f.hours, dtype="int64") for f in fields]))
            for f in fields:
                a = np.full((len(hours),) + f.data.shape[1:], np.nan, dtype=f.data.dtype)
                a[np.searchsorted(hours, f.hours)] = f.data
                new[f.param] = a
                lacks = np.setdiff1d(hours, f.hours)
                if len(lacks):
                    self.gaps.setdefault(f.param, [f.name, set()])[1].update(int(h) for h in lacks)
        if self.a and set(new) != set(self.a):
            raise Era5Error("Two files from Copernicus hold different variables.")
        t = np.concatenate([self.t, hours])
        order = np.argsort(t, kind="stable")
        t = t[order]
        keep = np.ones(len(t), dtype=bool)
        keep[1:] = t[1:] != t[:-1]                               # an hour sent twice is taken once
        twice = np.nonzero(~keep)[0] if self.gaps else ()
        for p in new:
            a = (new[p] if p not in self.a else np.concatenate([self.a[p], new[p]], axis=0))[order]
            for i in twice:                  # ... and where its first copy has no value, the later copy's is taken
                first = i - 1
                while not keep[first]:
                    first -= 1
                hole = np.isnan(a[first])
                if hole.any():
                    a[first] = np.where(hole, a[i], a[first])
                if p in self.gaps and not np.isnan(a[first]).all():
                    self.gaps[p][1].discard(int(t[i]))           # it came after all
            self.a[p] = a[keep]
        self.t = t[keep]

    def gap_words(self):
        """One sentence for each variable that came without some of the hours the others came with."""
        out = []
        for _param, (name, hours) in sorted(self.gaps.items()):
            if not hours:
                continue
            first, last = hour_time(min(hours)), hour_time(max(hours))
            out.append("Copernicus sent the variable {} without {} that it sent other variables for ({}). The "
                       "time steps that draw on {} hold no value for what is worked out from it.".format(
                           name, "one hour" if len(hours) == 1 else "{} hours".format(n0(len(hours))),
                           "{:%Y-%m-%d %H}:00 UTC".format(first) if len(hours) == 1
                           else "between {:%Y-%m-%d %H}:00 and {:%Y-%m-%d %H}:00 UTC".format(first, last),
                           "that hour" if len(hours) == 1 else "those hours"))
        return out

    def last(self):
        return int(self.t[-1]) if len(self.t) else None

    def block(self, first_hour, hours):
        """The values of ``hours`` hours from ``first_hour``, or None unless every one of them is here."""
        import numpy as np

        i = int(np.searchsorted(self.t, first_hour))
        if i + hours > len(self.t) or self.t[i] != first_hour or self.t[i + hours - 1] != first_hour + hours - 1:
            return None
        return {p: a[i:i + hours] for p, a in self.a.items()}

    def forget(self, before_hour):
        import numpy as np

        i = int(np.searchsorted(self.t, before_hour))
        if i > 0:
            self.t = self.t[i:]
            for p in self.a:
                self.a[p] = self.a[p][i:]


# ---------------------------------------------------------------------------
#  the netCDF file
# ---------------------------------------------------------------------------
DAY_UNITS = "days since 1900-01-01 00:00:00"
HOUR_UNITS = "hours since 1900-01-01 00:00:00"
AREA_WHY = "The cells are squares of latitude and longitude, so they narrow toward the poles."


def time_note(time_step, offset, by_longitude=False, of_days=False):
    """What a time step of the file is. ``by_longitude`` says that the clock was worked out by the tool from
    the study area's longitude (the user chose none). ``of_days`` says that a monthly file holds values of
    days (the mean of the days' highest and lowest temperature), whose days are days of the clock."""
    if time_step == STEP_HOURLY:
        return ("Each time step is one hour of UTC, named by the hour itself. A value is the value AT that "
                "hour, not a mean over it; an amount (precipitation, say) and a highest or lowest value are "
                "those of the hour that ENDS at it, as in Copernicus's own files.")
    if time_step == STEP_MONTHLY:
        # Jeff, 5 December 2026: "make monthly values UTC values"
        text = ("Each time step is one month of UTC (Copernicus's own clock), named by its first day, and runs "
                "from midnight to midnight of UTC, whatever the clock of the study area. The variable time_bnds "
                "holds the span of each step.")
        if of_days and offset:
            text += (" The exception is the mean of the days' highest and of the days' lowest temperature: those "
                     "are values of days, their days run from midnight to midnight of the clock {}{}, and so "
                     "their month begins and ends at that clock's midnight.".format(
                         offset_words(offset), " (the local standard time of the study area's middle, from its "
                         "longitude alone)" if by_longitude else ""))
        elif of_days:
            text += " The days of the mean of the days' highest and lowest temperature are days of UTC too."
        return text
    clock = offset_words(offset)
    if not offset:
        clock += " (Copernicus's own clock)"
    elif by_longitude:
        clock += " (the local standard time of the study area's middle, from its longitude alone)"
    return ("Each time step is one day, named by its date, and runs from midnight to midnight of the clock "
            "{}. The variable time_bnds holds the span of each step.".format(clock))


def bounds_note(time_step, offset, of_days=False):
    """What the pairs of time_bnds are. They are on the same clock as the variable time, which for a daily
    file is the days' clock and not UTC; and in an hourly file they are the hour of the stamp, which is not
    the hour an amount fell in. Until 2026-12-25 the file did not say either (independent review)."""
    if time_step == STEP_HOURLY:
        return ("Each pair is the hour of the time step and the hour after it, in UTC. A value AT the hour "
                "belongs to the first of the two. An amount (precipitation, say) and a highest or lowest value "
                "are those of the hour that ENDS at the first of the two, as in Copernicus's own files: for them "
                "the step covers the hour BEFORE the pair.")
    if time_step == STEP_MONTHLY:
        return ("Each pair is the first day of the month and the first day of the next month, in UTC."
                + (" The days of the mean of the days' highest and lowest temperature run on the clock {}: see "
                   "the comment of the variable time.".format(offset_words(offset)) if of_days and offset else ""))
    if not offset:
        return "Each pair is midnight of the day's date and midnight of the next date, in UTC."
    return ("Each pair is midnight of the day's date and midnight of the next date ON THE CLOCK OF THE DAYS ({0}), "
            "as the variable time is: the numbers are dates of that clock, not moments of UTC. In UTC every day "
            "begins and ends {1} {2} than its pair says.".format(
                offset_words(offset), "one hour" if abs(int(offset)) == 1 else "{} hours".format(abs(int(offset))),
                "later" if offset < 0 else "earlier"))


def _time_value(time_step, when):
    if time_step == STEP_HOURLY:
        return float(hour_number(when))
    return (when - _EPOCH).total_seconds() / 86400.0


def _create(path, window, variables, time_step, chunks, attributes, offset, notes=None, by_longitude=False,
            unit_choice=UNITS_SOURCE, of_days=False):
    import netCDF4
    import numpy as np

    ds = netCDF4.Dataset(path, "w", format="NETCDF4")
    for k, v in attributes.items():
        ds.setncattr(k, v)
    ds.createDimension("time", None)
    ds.createDimension("lat", window.rows)
    ds.createDimension("lon", window.cols)
    ds.createDimension("nv", 2)

    units = HOUR_UNITS if time_step == STEP_HOURLY else DAY_UNITS
    t = ds.createVariable("time", "f8", ("time",))
    t.units = units
    t.calendar = "standard"
    t.standard_name = "time"
    t.long_name = {STEP_HOURLY: "the hour (UTC)", STEP_DAILY: "the day",
                   STEP_MONTHLY: "first day of the month"}[time_step]
    t.axis = "T"
    # NOT t.bounds = "time_bnds": see prism_climate._create. ArcGIS Pro would read every step as a span and
    # its time slider could then never move a layer of the file.
    t.comment = time_note(time_step, offset, by_longitude, of_days)
    tb = ds.createVariable("time_bnds", "f8", ("time", "nv"))
    tb.units = units
    tb.calendar = "standard"
    tb.long_name = "start of each time step, and start of the next"
    tb.comment = bounds_note(time_step, offset, of_days)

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
    crs.GeoTransform = "{!r} {!r} 0 {!r} 0 {!r} ".format(lon_e[0], window.cell, (window.j_north + 0.5) / window.per,
                                                        -window.cell)

    area = ds.createVariable("cell_area", "f4", ("lat", "lon"), zlib=True, complevel=4)
    area.units = "km2"
    area.standard_name = "cell_area"
    area.long_name = "true area of the cell on the WGS 84 ellipsoid"
    area.grid_mapping = "crs"
    area.comment = "This is each cell's true area. " + AREA_WHY
    per_row = np.array(cell_areas_km2(lat_e, window.cell), dtype="float32")
    area[:] = np.repeat(per_row[:, None], window.cols, axis=1)

    for v in variables:
        nv = ds.createVariable(v.code, "f4", ("time", "lat", "lon"), zlib=True, complevel=4, shuffle=True,
                               fill_value=FILL, chunksizes=chunks)
        nv.units = v.units_in(unit_choice)
        nv.long_name = v.long_name
        if v.standard_name:
            nv.standard_name = v.standard_name
        if v.height is not None:
            nv.height_above_surface_m = float(v.height)
        nv.grid_mapping = "crs"
        nv.cell_measures = "area: cell_area"
        nv.cell_methods = "time: " + (v.hour_method if time_step == STEP_HOURLY else v.method)
        note, changed = (notes or {}).get(v.code, v.note), v.converted(unit_choice)
        nv.comment = "{} {}".format(note, changed).strip()
        if changed:
            nv.original_units = v.units                          # the units of Copernicus's own file
    return ds


# ---------------------------------------------------------------------------
#  the run, without arcpy
# ---------------------------------------------------------------------------
def _sleep(seconds, cancelled):
    end = time.time() + seconds
    while True:
        if cancelled():
            raise Cancelled()
        left = end - time.time()
        if left <= 0:
            return
        time.sleep(min(0.5, left))


def _in_thread(work, cancelled):
    """Runs ``work()`` on a thread of its own and waits for it, looking for a cancel four times a second. A
    cancel does not wait for the answer: the thread is left to end by itself (a question to Copernicus has a
    time-out, and the thread touches nothing of ArcGIS). Only QUESTIONS are asked this way, never the sending
    of a request: a question left unanswered changes nothing at Copernicus."""
    box = {}

    def run():
        try:
            box["value"] = work()
        except BaseException as e:                               # noqa: BLE001
            box["error"] = e

    worker = threading.Thread(target=run, name="era5-question")
    worker.daemon = True
    worker.start()
    while True:
        worker.join(0.25)
        if not worker.is_alive():
            break
        if cancelled():
            raise Cancelled()
    if "error" in box:
        raise box["error"]
    return box.get("value")


def _through_trouble(question, service, cancelled, what, failing=None, back=None):
    """Asks Copernicus a QUESTION about a request that it already has (how the request stands, where its file
    is) and returns the answer. A failure that may pass (``Era5Error.passing``: Copernicus busy or out of
    service, a dropped connection, no answer in time) does not end the run: the question is asked again, at
    growing intervals, for as long as ``service.give_up_after`` seconds counted from the first question that
    failed, and a cancel is seen within a second all the while. Any other failure is raised at once; so is a
    429, which says Copernicus is limiting requests, and after which nothing more is asked. ``failing(error,
    count, seconds to the next question, seconds left, new)`` is called twice a second while a question waits
    to be asked again (``new`` on the first call for each failure); ``back(seconds, count)`` when Copernicus
    answers again. ``what`` names the request for the message of a run that gives up."""
    limit = float(getattr(service, "give_up_after", GIVE_UP_AFTER))
    pauses = list(getattr(service, "trouble_waits", TROUBLE_WAITS)) or [5]
    first, count = None, 0
    while True:
        try:
            got = _in_thread(question, cancelled)
        except Era5Error as e:
            if not getattr(e, "passing", False):
                raise
            now = time.time()
            if first is None:
                first = now
            count += 1
            if now - first >= limit:
                raise Era5Error(
                    "The questions to Copernicus about {} have failed for {} (the last time: {}), so the run "
                    "stops here.".format(
                        what, span(now - first), getattr(e, "cause", e)), getattr(e, "status", 0), True,
                    getattr(e, "cause", None))
            end = now + max(0.0, min(pauses[min(count - 1, len(pauses) - 1)], limit - (now - first)))
            new = True
            while True:
                if cancelled():
                    raise Cancelled()
                at = time.time()
                if failing is not None:
                    failing(e, count, max(0.0, end - at), max(0.0, first + limit - at), new)
                new = False
                if at >= end:
                    break
                time.sleep(min(0.5, end - at))
            continue
        if first is not None and back is not None:
            back(time.time() - first, count)
        return got


def _wait(service, job, ask, cancelled, tell, max_wait_minutes, failing=None, back=None):
    """Follows a request until Copernicus has finished it. ``tell(status, seconds)`` is called at each look.
    A question that Copernicus does not answer is asked again (``_through_trouble``)."""
    began = time.time()
    waits = list(getattr(service, "waits", (3, 5, 8, 10, 15, 20, 30)))
    k = 0
    while True:
        status, said = _through_trouble(lambda: service.status(job), service, cancelled,
                                        "the request for " + ask.words(), failing, back)
        waited = time.time() - began
        tell(status, waited)
        if status == "successful":
            return waited
        if status in ("failed", "dismissed", "rejected"):
            # The message relays what Copernicus says of the request, and says so when it says nothing (Jeff,
            # 29 December 2026: the help promised "its reason", and no real failed request has been seen).
            raise Era5Error("Copernicus could not make the data of {} (its word for the request: {}). {}".format(
                ask.words(), status, failed_words(said)))
        if waited > max_wait_minutes * 60.0:
            raise Era5Error("Copernicus had not finished the request for {} after {}. Its queue is long right "
                            "now: run again later.".format(ask.words(), span(waited)))
        _sleep(waits[min(k, len(waits) - 1)], cancelled)
        k += 1


NO_REASON = "Copernicus gave no reason."


def failed_words(said):
    """What a run says of a request that Copernicus failed, refused or dismissed: Copernicus's own words about
    it, or that it gave none."""
    said = " ".join(str(said or "").split())
    return "Copernicus said: " + said if said else NO_REASON


NOT_REMOVED = ("The request could not be taken out of Copernicus's queue, because Copernicus could not be "
               "reached. It may still be waiting there, or be made with nobody to collect it. To remove it, sign "
               "in at " + SITE + " and delete it from the list of your requests.")
REMOVED = "The request was taken out of Copernicus's queue."


def output_bytes(steps, window, variables):
    return float(len(steps)) * window.rows * window.cols * len(variables) * 4.0


def preliminary_steps(steps, hours, months, lead=0, tail=0):
    """The labels of the time steps that hold a value Copernicus marks as preliminary: ``hours`` are the
    hour numbers so marked in its hourly files, ``months`` the (year, month) pairs in its monthly ones.
    ``lead`` and ``tail`` are the hours before and after a step that its values also draw on."""
    if not hours and not months:
        return []
    first = min(hours) if hours else None
    got = []
    for s in steps:
        if (s.start.year, s.start.month) in months:
            got.append(s.label)
        elif first is not None and s.last_hour + tail >= first and any(
                h in hours for h in range(s.first_hour - lead, s.last_hour + tail + 1)):
            got.append(s.label)
    return got


def preliminary_words(labels, total):
    """One sentence on the time steps that hold preliminary values (``labels``), of ``total`` in the file."""
    n = len(labels)
    if total == 1:
        lead = "The time step holds"
    elif n == total:
        lead = "All {} time steps hold".format(n0(total))
    elif n == 1:
        lead = "One of the {} time steps ({}) holds".format(n0(total), labels[0])
    else:
        lead = "{} of the {} time steps (the first of them {}) hold".format(n0(n), n0(total), labels[0])
    return (lead + " preliminary values: Copernicus marks them so in its files (expver 0005) and may still "
            "replace them with final ones.")


def waves_path(out_nc):
    """Where the waves go when other choices are written too: the output's name with _waves added."""
    if not out_nc:
        return None
    stem, ext = os.path.splitext(out_nc)
    return stem + WAVES_SUFFIX + (ext or ".nc")


class Piece(object):
    """One file of a run: the choices that share one set of cells, and what is being gathered for them."""

    def __init__(self, grid, elements, window, path):
        self.grid, self.elements, self.window, self.path = grid, list(elements), window, path
        self.part = path + ".part" if path else None
        self.needs, self.variables, self.notes, self.asks = [], [], {}, []
        self.lead = self.tail = 0                                # hours before and after a step that it draws on
        self.clock = 0                                           # the days' clock, whole hours ahead of UTC
        self.of_days = False                                     # a monthly file that holds values of days
        self.store = HourStore()
        self.monthly = {}                                        # (year, month) -> {param: 2-D array}
        self.prelim_hours, self.prelim_months = set(), set()     # what Copernicus marks as preliminary
        self.missing = []
        self.asked = 0                                           # how many of its requests have been dealt with
        self.pos, self.buffer, self.start = 0, [], 0
        self.ds, self.seen, self.chunks = None, {}, None

    def kinds(self):
        return sorted(set(n.kind for _e, n in self.needs))

    def waits_for(self, s):
        """Could a request not yet dealt with still bring values of the time step ``s``?"""
        for a in self.asks[self.asked:]:
            if a.kind == KIND_HOURLY:
                y, m, d = a.first()
                d = min(int(d), calendar.monthrange(y, m)[1])    # (a day the month lacks cannot stop the run)
                if hour_number(datetime.datetime(y, m, d)) <= s.last_hour + self.tail:
                    return True
            elif (a.years[0], a.months[0]) <= (s.start.year, s.start.month):
                return True
        return False

    def flush(self):
        import numpy as np

        if not self.buffer:
            return
        t0 = self.start
        for v in self.variables:
            block = np.stack([row[v.code] for row in self.buffer]).astype("f8")
            good = np.isfinite(block)
            if good.any():
                vals = block[good]
                s = self.seen[v.code]
                s["n"] += int(vals.size)
                s["sum"] += float(vals.sum())
                s["sum2"] += float((vals * vals).sum())
                s["min"] = float(vals.min()) if s["min"] is None else min(s["min"], float(vals.min()))
                s["max"] = float(vals.max()) if s["max"] is None else max(s["max"], float(vals.max()))
            self.ds.variables[v.code][t0:t0 + len(self.buffer)] = np.where(good, block, FILL).astype("f4")
        self.start += len(self.buffer)
        self.buffer = []

    def put(self, values):
        import numpy as np

        if values is None:
            values = {v.code: np.full((self.window.rows, self.window.cols), np.nan) for v in self.variables}
        self.buffer.append(values)
        if len(self.buffer) >= self.chunks[0]:
            self.flush()

    def make(self, s, dataset, time_step, units):
        """The values of one time step, or None when a part of it never came."""
        row = {}
        for e, need in self.needs:
            if need.kind == KIND_HOURLY:
                first = s.first_hour - self.lead
                block = self.store.block(first, s.hours + self.lead + self.tail)
                if block is None or any(q not in block for q in need.params):
                    return None
                row.update(e.from_hours(block, time_step, dataset, self.lead, s.hours, first, self.clock))
            else:
                fields = self.monthly.get((s.start.year, s.start.month))
                if fields is None or any(q not in fields for q in need.params):
                    return None
                row.update(e.from_month(fields, time_step, dataset, s.start.year, s.start.month))
        for v in self.variables:
            row[v.code] = v.in_units(row[v.code], units)
        return row

    def advance(self, steps, dataset, time_step, units):
        """Writes every time step whose values have all come (or, at the end, never will)."""
        while self.pos < len(steps):
            s = steps[self.pos]
            if self.waits_for(s):
                break
            row = self.make(s, dataset, time_step, units)
            if row is None:
                self.missing.append(s.label)
            self.put(row)
            self.monthly.pop((s.start.year, s.start.month), None)
            self.pos += 1
        if self.pos < len(steps):
            self.store.forget(steps[self.pos].first_hour - self.lead)

    def close(self):
        if self.ds is not None:
            ds, self.ds = self.ds, None
            ds.close()


def build(out_nc, box, dataset=SET_ERA5, time_step=STEP_DAILY, elements=None, date_from=None, date_to=None,
          day_offset=None, max_gb=DEFAULT_MAX_GB, max_wait_minutes=DEFAULT_WAIT_MINUTES, service=None,
          say=None, warn=None, step=None, cancelled=None, area_words=None, today=None, work_folder=None,
          plan_only=False, units=None, overwrite=True, layer_callers=None):
    """Fetches the values and writes the netCDF file. ``box`` is the study area's rectangle (west, south,
    east, north, in degrees). Returns a dict that describes what was written.

    The ocean waves are on cells of their own: chosen with other things they go to a second file, the
    output's name with _waves added (``overwrite`` says whether one that exists may be replaced). The dict's
    "files" lists what was written, file by file; its other entries are those of the first file and of the
    run as a whole.

    With ``plan_only`` nothing is downloaded and nothing is written: the run stops when it knows what it
    would ask of Copernicus, and returns that (time steps, cells, requests, size, expected wait). A plan
    needs no key and no output file.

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
            raise Era5Error(why)
    if dataset not in SETS:
        raise Era5Error("The dataset must be one of: {}.".format(", ".join(DATASETS)))
    if time_step not in TIME_STEPS:
        raise Era5Error("The time step must be one of: {}.".format(", ".join(TIME_STEPS)))
    unit_choice = units_from(units)
    chosen = elements_from(elements)
    for e in chosen:
        reason = e.reason(dataset, time_step)
        if reason:
            raise Era5Error("{} is not offered for {} with the {} time step: {}".format(
                e.label, dataset, time_step.lower(), reason))
    if date_from is None or date_to is None:
        raise Era5Error("Give the first and the last date.")
    first, last = as_date(date_from), as_date(date_to)
    if last < first:
        raise Era5Error("The last date is before the first date.")
    if first < SETS[dataset]["first"]:
        raise Era5Error("{} begins on {}: give a first date no earlier than that.".format(
            dataset, SETS[dataset]["first"].isoformat()))

    # the files: one for each set of cells
    pieces = []
    main = [e for e in chosen if e.grid == GRID_MAIN]
    waves = [e for e in chosen if e.grid == GRID_WAVES]
    if main:
        pieces.append(Piece(GRID_MAIN, main, window_for_box(dataset, box), out_nc))
    if waves:
        pieces.append(Piece(GRID_WAVES, waves, window_for_box(dataset, box, per=WAVES_PER_DEGREE),
                            waves_path(out_nc) if main else out_nc))
    window = pieces[0].window
    side = [p for p in pieces[1:] if p.path]
    for p in side:
        if not plan_only and os.path.exists(p.path) and not overwrite:
            raise Era5Error("The ocean waves are written to a file of their own, {}, and that file exists. Give "
                            "the output file another name, or move that file away.".format(p.path))
    if not plan_only:
        # A file that is to be replaced and is open in a program is said BEFORE anything is asked of Copernicus.
        # Layers that the run can take out of the map at its end do not stop it; anything else does.
        for p in pieces:
            if not (p.path and P.in_use(p.path)):
                continue
            holders, release = layer_callers(p.path) if layer_callers else ((lambda: []), None)
            showing = holders()
            if not showing or release is None:
                raise Era5Error(P.held_words(p.path, showing, "asked of Copernicus"))
            say("{} is shown by {} ({}). When the new file is whole, the run removes {}, puts the new file in "
                "the earlier one's place and adds the new file's layers. Until then the earlier file and its "
                "layers are as they were.".format(
                    p.path, "one layer" if len(showing) == 1 else "{} layers".format(n0(len(showing))),
                    "; ".join(showing), "it" if len(showing) == 1 else "them"))
    offset = offset_for(box) if day_offset is None else int(day_offset)
    if not -12 <= offset <= 14:
        raise Era5Error("The days' clock must be between 12 hours behind UTC and 14 hours ahead of it.")
    if service is None:
        service = Service(None if plan_only else stored_key())
    if not plan_only and getattr(service, "key", "") is None:
        raise Era5Error(NO_KEY)                                  # said before anything is asked of Copernicus

    step(0, "Asking Copernicus what it has...")
    # Only a day has a clock of its own. Hours are hours of UTC, and so is every month: Copernicus's own
    # monthly means are months of UTC, and a month worked out from hours is cut the same way (Jeff,
    # 5 December 2026: "make monthly values UTC values"). The one exception is a monthly value of DAYS, the
    # mean of the days' highest and lowest temperature: its days are days of the days' clock, as in a daily
    # file, so that a month's value is the mean of the daily file's values for the days of that month.
    of_days = time_step == STEP_MONTHLY and any(e.of_days for e in chosen)
    by_clock = time_step == STEP_DAILY or of_days
    by_longitude = by_clock and day_offset is None
    if not by_clock:
        offset = 0
    for p in pieces:
        p.clock = offset
        p.of_days = of_days and any(e.of_days for e in p.elements)
        p.needs = [(e, e.need(dataset, time_step)) for e in p.elements]
        for e, n in p.needs:
            if n.kind == KIND_HOURLY:
                before, after = e.span(dataset, time_step, offset)
                p.lead, p.tail = max(p.lead, before), max(p.tail, after)
    kinds = sorted(set(k for p in pieces for k in p.kinds()))
    lead, tail = max(p.lead for p in pieces), max(p.tail for p in pieces)
    facts = {}
    for kind in kinds:
        ds_id = SETS[dataset][kind]
        rec = service.collection(ds_id)
        licence_ids = [str(l.get("id")) for l in (rec.get("links") or [])
                       if isinstance(l, dict) and l.get("rel") == "license" and l.get("id")]
        ends = None
        try:
            ends = as_date(str(rec["extent"]["temporal"]["interval"][0][1])[:10])
        except (KeyError, IndexError, TypeError, Era5Error):
            pass
        facts[kind] = {"id": ds_id, "title": rec.get("title") or ds_id, "doi": rec.get("sci:doi"),
                       "licences": licence_ids, "ends": ends, "allowed": set(service.inputs_of(ds_id)) or None}
    ends = [f["ends"] for f in facts.values() if f["ends"]]
    if ends:
        final = min(ends)
        if time_step == STEP_MONTHLY and KIND_MONTHLY in facts and facts[KIND_MONTHLY]["ends"]:
            nxt = _month_after(facts[KIND_MONTHLY]["ends"])      # its last record is the first day of its last month
            final = min([nxt - datetime.timedelta(days=1)] + [f["ends"] for k, f in facts.items()
                                                              if k != KIND_MONTHLY and f["ends"]])
        if first > final:
            raise Era5Error("{} reaches only to {} so far: give earlier dates.".format(dataset, final.isoformat()))
        if last > final:
            warn("{} reaches only to {} so far: the file stops there.".format(dataset, final.isoformat()))
            last = final
    steps = plan_steps(time_step, first, last, offset if time_step == STEP_DAILY else 0)
    if KIND_HOURLY in kinds:
        # A day of a clock other than UTC reaches into the day before or the day after of Copernicus's clock,
        # and an amount draws on the hour after its step (in ERA5-Land's hours, on the hour before): the
        # dataset may not hold those.
        lo = hour_number(datetime.datetime.combine(SETS[dataset]["first"], datetime.time()))
        hi = None
        if facts[KIND_HOURLY]["ends"]:
            hi = hour_number(datetime.datetime.combine(facts[KIND_HOURLY]["ends"], datetime.time())) + 23
        kept = [s for s in steps if s.first_hour - lead >= lo and (hi is None or s.last_hour + tail <= hi)]
        clock = offset_words(offset) if by_clock else "UTC"
        if not kept:
            raise Era5Error("{} does not hold all the hours that any time step between those dates draws on (on "
                            "the clock {}). Give other dates.".format(dataset, clock))
        if len(kept) < len(steps):
            gone = [s.label for s in steps if s not in kept]
            warn("{} left out, because {} does not hold all the hours {} on (clock {}{}): {}.".format(
                "One time step is" if len(gone) == 1 else "{} time steps are".format(n0(len(gone))), dataset,
                "it draws" if len(gone) == 1 else "they draw", clock,
                "; the days of the highest and lowest temperature run on that clock, so the month of those two "
                "reaches past the month of UTC" if of_days else
                "; an amount, and a highest or lowest value, draws on the hour after its time step too"
                if tail else "", ", ".join(gone[:6]) + (
                    "" if len(gone) <= 6 else ", and {} more".format(n0(len(gone) - 6)))))
        steps = kept
    size = 0.0
    for p in pieces:
        p.variables = [v for e in p.elements for v in e.outputs(time_step)]
        for e in p.elements:
            p.notes.update(e.notes(dataset, time_step, offset))
        size += output_bytes(steps, p.window, p.variables)
    variables = [v for p in pieces for v in p.variables]
    if size > float(max_gb) * 1024 ** 3:
        raise Era5Error("This request is {} time steps of {} by {} cells and {} variables{}: {} before compression, "
                        "more than the {} GB allowed. Ask for fewer dates, a longer time step or a smaller "
                        "study area, or raise the limit.".format(
                            n0(len(steps)), n0(window.cols), n0(window.rows), len(pieces[0].variables),
                            "" if len(pieces) == 1 else ", with the ocean waves in a file of their own",
                            size_words(size), max_gb))

    # the requests
    asks = []
    for p in pieces:
        cells = p.window.rows * p.window.cols
        for kind in p.kinds():
            names, params, totals = [], [], []
            for _e, n in p.needs:
                if n.kind == kind:
                    for name, param in zip(n.names, n.params):
                        if name not in names:
                            names.append(name)
                            params.append(param)
                    totals += [t for t in n.totals if t not in totals]
            if kind == KIND_HOURLY:
                months, part = months_and_days(min(s.first_hour for s in steps) - p.lead,
                                               max(s.last_hour for s in steps) + p.tail)
                streams = [(names, params, None, months, part)]
            else:
                months = [(s.start.year, s.start.month) for s in steps]
                streams = [one + (None,) for one in monthly_streams(dataset, names, params, totals, months)]
            for some, numbers, product, when, part in streams:
                got = plan_asks(facts[kind]["id"], kind, some, when, p.window.area(), service,
                                facts[kind]["allowed"], days=part, cells=cells, params=numbers, product=product)
                for a in got:
                    a.piece = p
                p.asks += got
        p.asks.sort(key=lambda a: a.first())
        asks += p.asks
    waits = [expected_wait(dataset, a) for a in asks]
    expected = float(sum(waits))
    say("{} of {}: {} on {} by {} cells ({:.3f} to {:.3f} degrees of longitude, {:.3f} to {:.3f} of latitude), "
        "{} ({} to {}).".format(
            time_step, dataset, "; ".join(e.label for e in pieces[0].elements), n0(window.cols), n0(window.rows),
            window.west, window.east, window.south, window.north,
            "one time step" if len(steps) == 1 else "{} time steps".format(n0(len(steps))),
            steps[0].label, steps[-1].label))
    for p in pieces[1:]:
        say("The ocean waves are on cells of their own, half a degree across ({} by {} of them here), so they "
            "go to a file of their own{}.".format(n0(p.window.cols), n0(p.window.rows),
                                                  ": " + p.path if p.path else ""))
    say("That is {} in Copernicus's queue. Expected wait: {}. That figure is drawn from the waits of this tool's "
        "own requests when it was written (December 2026); Copernicus's queue decides, and at a busy hour it "
        "takes much longer.".format(
            "one request to Copernicus, which waits its turn" if len(asks) == 1 else
            "{} requests to Copernicus, sent one at a time, each waiting its turn".format(n0(len(asks))),
            wait_words(expected)))
    if expected > LONG_WAIT_MINUTES * 60.0:
        warn("This looks like a long wait: {} for {}. A shorter span of dates, fewer choices or a smaller study "
             "area would shorten it{}.".format(
                 wait_words(expected), "the one request" if len(asks) == 1 else "the {} requests".format(n0(len(asks))),
                 "" if plan_only else "; the run can be cancelled at any time, and nothing is then written"))
    for p in pieces:
        took = meridian_taken_words(p.window, box, "cells" if p.grid == GRID_MAIN else "cells of the ocean waves")
        if took:
            say(took)
    if time_step == STEP_DAILY:
        say("The days run from midnight to midnight of the clock {}.".format(offset_words(offset)))
    elif time_step == STEP_MONTHLY:
        say("The months are months of UTC, Copernicus's own clock.{}".format(
            "" if not of_days else " The highest and lowest temperature are values of days, and their days run "
            "from midnight to midnight of the clock {}.".format(offset_words(offset))))
    if unit_choice == UNITS_COMMON and any(v.common for v in variables):
        by_unit = {}
        for v in variables:
            if v.common:
                by_unit.setdefault((v.common[0], v.units), []).append(v.code)
        say("The values are written in common units, converted by this tool from the original units of the "
            "source: {}.".format("; ".join("{} (from {}) for {}".format(u, was, ", ".join(codes))
                                           for (u, was), codes in by_unit.items())))
    common = {"dataset": dataset, "time_step": time_step, "periods": len(steps), "first": steps[0].label,
              "last": steps[-1].label, "requests": len(asks), "offset": offset,
              "clock": offset_words(offset) if by_clock else "UTC", "by_longitude": by_longitude,
              "of_days": of_days, "units": unit_choice, "expected_seconds": expected, "area_words": area_words}

    def described(p):
        f = dict(common)
        if not p.of_days and time_step == STEP_MONTHLY:          # the waves of a run whose other file holds days
            f.update({"of_days": False, "clock": "UTC", "offset": 0, "by_longitude": False})
        f.update({"path": p.path, "grid": p.grid, "window": p.window, "cols": p.window.cols, "rows": p.window.rows,
                  "west": p.window.west, "east": p.window.east, "south": p.window.south, "north": p.window.north,
                  "variables": [v.code for v in p.variables], "elements": [e.label for e in p.elements],
                  "notes": p.notes, "missing": p.missing,
                  "bytes_before_compression": output_bytes(steps, p.window, p.variables)})
        return f

    def whole(files):
        out = dict(files[0])
        out["files"] = files
        out["variables"] = [c for f in files for c in f["variables"]]
        out["elements"] = [l for f in files for l in f["elements"]]
        out["bytes_before_compression"] = size
        return out

    if plan_only:
        step(100, "Done.")
        out = whole([described(p) for p in pieces])
        out.update({"planned_only": True, "licence_pages": [licence_page(facts[k]["id"]) for k in kinds],
                    "licences": sorted(set(l for k in kinds for l in facts[k]["licences"]))})
        return out

    # the account
    step(1, "Checking the Copernicus account...")
    service.check_key()
    have = service.licences()
    for kind in kinds:
        if any(l not in have for l in facts[kind]["licences"]):
            raise Era5Error(explain(403, {"title": "required licences not accepted"}, facts[kind]["id"]), 403)

    work = work_folder or tempfile.mkdtemp(prefix="era5_")
    own_work = work_folder is None
    run_date = today.isoformat()
    source = "; ".join("{}{}".format(f["title"], " (doi:{})".format(f["doi"]) if f["doi"] else "")
                       for f in facts.values())
    # The two closing sentences are the ones Copernicus asks for where its data have been changed (its page
    # "How to acknowledge and cite a Climate Data Store (CDS) catalogue entry and the data published as part
    # of it", read 4 December 2026).
    licence_known, licence_pages, licence_odd = licence_of(facts)
    for title, ids in licence_odd:
        warn("Copernicus's catalogue names {} for {}, and this tool has wording only for the licence {}. The file "
             "and its metadata therefore name the dataset's page for the licence: read it there before you pass "
             "the data on.".format(
                 "no licence" if not ids else "the licence {}".format(", ".join(ids)) if len(ids) == 1
                 else "the licences {}".format(", ".join(ids)), title, LICENCE_NAME))
    licence_words = LICENCE_NAME if licence_known else "see the dataset's page at Copernicus ({})".format(
        "; ".join(licence_pages))
    citation = ("Copernicus Climate Change Service, Climate Data Store: {}. Downloaded {}. Licence: {}. "
                "The values were changed by this tool: time steps were worked out from the hourly or monthly "
                "values of the source{}. Contains modified Copernicus Climate Change Service information {}. "
                "Neither the European Commission nor ECMWF is responsible for any use that may be made of the "
                "Copernicus information or data it contains.".format(
                    source, run_date, licence_words, ", and units were changed to common ones"
                    if unit_choice == UNITS_COMMON and any(v.common for v in variables) else "", today.year))
    cite_lines = citation_lines(facts, today)
    common.update({"citation": citation, "run_date": run_date, "facts": facts, "cite_lines": cite_lines,
                   "licence_known": licence_known, "licence_pages": licence_pages})
    totals = {"downloaded_bytes": 0, "waited": 0.0, "requests": 0, "expected_done": 0.0, "waited_done": 0.0}
    job = [None]
    told_units = set()

    def left_words(i, waited):
        """About how long the rest of the run will wait, by how the waits so far compare with what was
        expected of them."""
        ratio = 1.0
        if totals["expected_done"] > 0:
            ratio = max(0.25, min(8.0, totals["waited_done"] / totals["expected_done"]))
        left = max(waits[i] * ratio - waited, 0.1 * waited) + ratio * sum(waits[i + 1:])
        return wait_words(left)

    def fetch(ask, i, lead_words, base, share):
        """Sends one request, waits for it and reads its file: the fields that were asked for."""
        if cancelled():
            raise Cancelled()
        step(base, lead_words + ": sending...")
        if totals["requests"]:
            _sleep(getattr(service, "pause", 0), cancelled)
        try:
            job[0] = service.submit(ask.dataset_id, ask.inputs())
        except Era5Error as e:
            if not getattr(e, "passing", False):
                raise
            # The sending of a request is NEVER repeated: a second one would wait in the queue beside the first.
            raise Era5Error(
                "{} This happened while the request for {} was being sent, so it is not known whether Copernicus "
                "took it. The tool never sends a request a second time. Before you run again, sign in at {} and "
                "look at the list of your requests: if this one is there, delete it or let it finish.".format(
                    e, ask.words(), SITE), e.status, True, e.cause)
        totals["requests"] += 1
        at = [base]                                              # where the progress bar stands

        def tell(status, waited):
            words = {"accepted": "waiting in Copernicus's queue", "running": "Copernicus is making the file",
                     "successful": "ready"}.get(status, status or "waiting")
            # the bar creeps toward four fifths of the request's share and never claims more than it knows
            at[0] = base + share * 0.8 * (1.0 - math.exp(-1.6 * waited / max(20.0, waits[i])))
            step(at[0], "{}: {} ({}); {} left in all".format(lead_words, words, span(waited), left_words(i, waited)))

        def failing(e, count, next_in, left, new):
            # Copernicus did not answer a question about a request it already has: said once in the messages,
            # and on the progress line twice a second, with the time left before the run gives up
            if new and count == 1:
                warn("A question to Copernicus about the request for {} failed: {}. The request itself is "
                     "still with Copernicus, and it is not sent a second time. The tool goes on asking, every few "
                     "seconds, for up to {}; the progress line shows how much of that time is left. If "
                     "Copernicus has not answered by then, the run stops. You can cancel the run at any "
                     "time.".format(ask.words(), getattr(e, "cause", e),
                                    span(getattr(service, "give_up_after", GIVE_UP_AFTER))))
            step(at[0], "{}: Copernicus is not answering; asking again in {}; the run stops in {} unless it "
                        "answers".format(lead_words, clock_words(next_in), clock_words(left)))

        def back(seconds, count):
            say("Copernicus is answering again, {} after the first question that failed. The run goes "
                "on.".format(span(seconds)))

        waited = _wait(service, job[0], ask, cancelled, tell, max_wait_minutes, failing, back)
        totals["waited"] += waited
        href, size_said = _through_trouble(lambda: service.results(job[0]), service, cancelled,
                                           "the request for " + ask.words(), failing, back)
        path = os.path.join(work, "request_{:04d}".format(totals["requests"]))
        step(base + share * 0.85, lead_words + ": downloading...")
        # A download that is cut short, or that the file store does not answer, is made again: the file of a
        # finished request stays where it is, so this asks nothing new of Copernicus's queue.
        tries = max(1, int(getattr(service, "fetch_tries", FETCH_TRIES)))
        pauses = list(getattr(service, "fetch_waits", FETCH_WAITS)) or [5]
        for attempt in range(1, tries + 1):
            try:
                totals["downloaded_bytes"] += service.fetch(href, path, size_said, cancelled)
                break
            except Era5Error as e:
                if not getattr(e, "passing", False):
                    raise
                if attempt == tries:
                    raise Era5Error("The file Copernicus made for {} could not be downloaded in {}: {}. Run again "
                                    "later.".format(ask.words(), "one try" if tries == 1 else "{} tries".format(tries),
                                                    e.cause), e.status, True, e.cause)
                warn("The download of Copernicus's file for {} failed: {}. It is downloaded again (try {} of "
                     "{}).".format(ask.words(), e.cause, attempt + 1, tries))
                step(base + share * 0.85, "{}: downloading again (try {} of {})...".format(
                    lead_words, attempt + 1, tries))
                _sleep(pauses[min(attempt - 1, len(pauses) - 1)], cancelled)
        job[0] = None
        try:
            fields = read_fields(path)
        except Era5Error as e:
            if str(e) != NOTHING_IN_FILE:
                raise
            fields = []                                          # said below, with the names of what did not come
        finally:
            _remove(path)
        fields = [f for f in fields if f.param in ask.params]
        p = ask.piece
        for f in fields:
            order = p.window.columns_of(f.lats, f.lons)
            if order is None:
                raise Era5Error("The file Copernicus sent for {} is not on the cells that were asked "
                                "for.".format(ask.words()))
            if order != list(range(len(order))):
                # cells that run on past the 180th meridian: the file's columns, read from 180 W eastward, are
                # put in the cells' order, west to east across the meridian
                f.data = np.ascontiguousarray(f.data[:, :, order])
            f.lons = np.array(p.window.lon_centers())
            known = SEEN_UNITS.get(f.param)
            if known and f.units and str(f.units) != known and f.param not in told_units:
                told_units.add(f.param)
                warn("Copernicus's file gives {} in the units \"{}\", where this tool knows it in \"{}\". Check "
                     "the values of what was made from it before using them.".format(f.name, f.units, known))
            if f.prelim is not None and f.prelim.any():
                marked = [int(h) for h in f.hours[f.prelim]]
                if ask.kind == KIND_HOURLY:
                    p.prelim_hours.update(marked)
                else:
                    p.prelim_months.update((hour_time(h).year, hour_time(h).month) for h in marked)
        return fields, waited

    try:
        for p in pieces:
            p.chunks = P.chunk_shape(len(steps), p.window.rows, p.window.cols)
            p.seen = {v.code: {"n": 0, "sum": 0.0, "sum2": 0.0, "min": None, "max": None} for v in p.variables}
            attributes = {
                "Conventions": "CF-1.8",
                "title": "{} {} values of {}".format(dataset, time_step.lower(), "; ".join(e.label for e in p.elements)),
                "source": source,
                "institution": "European Centre for Medium-Range Weather Forecasts (ECMWF), through the Copernicus "
                               "Climate Change Service",
                # the citations Copernicus asks for, in its own wording (one line of text: some readers of
                # netCDF attributes stop at a line break), then its site
                "references": " ".join(cite_lines + [SITE]),
                "license": "{} ({})".format(LICENCE_NAME, LICENCE_LINK) if licence_known else
                           "See the dataset's page at Copernicus: {}".format("; ".join(licence_pages)),
                "history": "{}: written by the ERA5 Climate Data tool of Wildlife and Forestry Tools for ArcGIS "
                           "Pro".format(run_date),
                "made_with": MADE_WITH,
                "dataset": dataset,
                "time_step": time_step,
                "days_clock": common["clock"] if (time_step == STEP_DAILY or p.of_days) else "UTC",
                "units_of_values": unit_choice,
                "comment": citation,
            }
            p.ds = _create(p.part, p.window, p.variables, time_step, p.chunks, attributes, offset, p.notes,
                           by_longitude, unit_choice, p.of_days)
            p.ds.variables["time"][:] = np.array([_time_value(time_step, s.start) for s in steps])
            p.ds.variables["time_bnds"][:] = np.array(
                [[_time_value(time_step, s.start), _time_value(time_step, s.end)] for s in steps])
        for i, ask in enumerate(asks):
            p = ask.piece
            lead_words = "Request {} of {} ({}{})".format(
                i + 1, len(asks), ask.words(), "" if len(pieces) == 1 or p.grid == GRID_MAIN else ", waves")
            base = 2.0 + 93.0 * sum(waits[:i]) / max(expected, 1e-9)
            share = 93.0 * waits[i] / max(expected, 1e-9)
            fields, waited = fetch(ask, i, lead_words, base, share)
            got = set(f.param for f in fields)
            lacking = [(n, q) for n, q in zip(ask.names, ask.params) if q not in got]
            if lacking and len(lacking) < len(ask.names):
                # Copernicus sent a part of what was asked for, without a word (seen of ERA5-Land's monthly
                # means on 4 December 2026): the rest is asked for once more, by itself
                again = ask.copy(names=[n for n, _q in lacking], params=[q for _n, q in lacking])
                again.again = True
                say("Copernicus's file for {} came without {}: asking for {} by itself.".format(
                    ask.words(), " and ".join(n for n, _q in lacking), "it" if len(lacking) == 1 else "them"))
                more, waited_more = fetch(again, i, lead_words + ", asked again", base, share)
                waited += waited_more
                fields += more
                got = set(f.param for f in fields)
                lacking = [(n, q) for n, q in zip(ask.names, ask.params) if q not in got]
            if lacking:
                raise Era5Error("The file Copernicus sent for {} does not hold {} that {} asked for.".format(
                    ask.words(), "the variables" if len(lacking) > 1 else "a variable ({})".format(lacking[0][0]),
                    "were" if len(lacking) > 1 else "was"))
            totals["expected_done"] += waits[i]
            totals["waited_done"] += waited
            if ask.kind == KIND_HOURLY:
                p.store.feed(fields)
            else:
                asked = set((y, m) for y in ask.years for m in ask.months)
                for f in fields:
                    for k, h in enumerate(f.hours):
                        when = hour_time(h)
                        if (when.year, when.month) not in asked:
                            raise Era5Error("The file Copernicus sent for {} holds a month that was not asked "
                                            "for ({}-{:02d}).".format(ask.words(), when.year, when.month))
                        p.monthly.setdefault((when.year, when.month), {})[f.param] = f.data[k]
            p.asked += 1
            step(base + share * 0.95, lead_words + ": writing...")
            p.advance(steps, dataset, time_step, unit_choice)
        files = []
        for p in pieces:
            p.advance(steps, dataset, time_step, unit_choice)       # what never came is written as no value
            p.flush()
            f = described(p)
            f["preliminary"] = preliminary_steps(steps, p.prelim_hours, p.prelim_months, p.lead, p.tail)
            if f["preliminary"]:
                p.ds.setncattr("preliminary_values", preliminary_words(f["preliminary"], len(steps)))
            files.append(f)
            p.close()
        for p, f in zip(pieces, files):                          # only now, when every file is whole
            # the earlier file of the name is replaced in one step; layers that show it are taken out of the
            # map first; if it still cannot be replaced, the new file is kept beside it (prism_climate)
            release = layer_callers(p.path)[1] if layer_callers else None
            f["asked"] = p.path
            f["path"], f["removed_layers"] = P.put_in_place(p.part, p.path, release)
    except BaseException as e:
        for p in pieces:
            try:
                p.close()
            except Exception:                                    # noqa: BLE001
                pass
            _remove(p.part)
        if job[0] is not None:
            # a request nobody will collect leaves the queue; when Copernicus cannot be told, the run says so
            gone = service.dismiss(job[0]) is not False
            if isinstance(e, Era5Error):
                raise Era5Error("{} {}".format(e, REMOVED if gone else NOT_REMOVED), e.status, e.passing, e.cause)
            (say if gone else warn)(REMOVED if gone else NOT_REMOVED)
        raise
    finally:
        if own_work:
            shutil.rmtree(work, ignore_errors=True)

    for p, f in zip(pieces, files):
        f["ranges"] = {}
        for v in p.variables:
            r = P.value_range(p.seen[v.code])
            if r:
                f["ranges"][v.code] = r
        P.write_statistics(f["path"], f["ranges"])
        f["bytes"] = os.path.getsize(f["path"])
        f["requests"] = totals["requests"]
        f["downloaded_bytes"], f["waited"] = totals["downloaded_bytes"], totals["waited"]
    out = whole(files)
    out["bytes"] = sum(f["bytes"] for f in files)
    out["ranges"] = dict((c, r) for f in files for c, r in f["ranges"].items())
    out["missing"] = [s.label for s in steps if any(s.label in f["missing"] for f in files)]
    out["preliminary"] = [s.label for s in steps if any(s.label in f["preliminary"] for f in files)]
    out["hours_lacking"] = [w for p in pieces for w in p.store.gap_words()]
    for w in out["hours_lacking"]:
        warn(w)
    if out["missing"]:
        m = out["missing"]
        warn("{} of the {} time steps {} no values, because Copernicus sent no values for a part of {}: {}{}.".format(
            n0(len(m)), n0(len(steps)), "has" if len(m) == 1 else "have", "it" if len(m) == 1 else "them",
            ", ".join(m[:6]), "" if len(m) <= 6 else ", and {} more".format(n0(len(m) - 6))))
    if out["preliminary"]:
        warn(preliminary_words(out["preliminary"], len(steps)) + " Run again in a few months if you need the "
             "final values.")
    for f in files:
        if not f["ranges"]:
            warn("No cell of the study area has a value{}.{}".format(
                "" if len(files) == 1 else " in " + os.path.basename(f["path"]),
                " ERA5-Land has values on land only." if dataset == SET_LAND else (
                    " The ocean waves have values at sea only." if f["grid"] == GRID_WAVES else "")))
    step(100, "Done.")
    return out


# ---------------------------------------------------------------------------
#  the run, in ArcGIS Pro
# ---------------------------------------------------------------------------
def clock_words(seconds):
    """A wait still to come, for the progress line: '45 s', '8 min 40 s'."""
    s = int(math.ceil(max(0.0, float(seconds))))
    return "{} s".format(s) if s < 60 else "{} min {:02d} s".format(s // 60, s % 60)


PAST_180 = "The longitudes of the file run on past 180 in the same way, as those of Copernicus's own files do."


def _degrees_box(extent, sr, notes, past_180=PAST_180):
    """The rectangle of an extent whose numbers are degrees (no coordinate system, or a geographic one). Its
    longitudes may run across the 180th meridian: an east edge past 180, or a west edge below -180. The
    rectangle is given back with its west edge between -180 and 180 and its east edge past 180 where it
    crosses. Where the coordinate system is not WGS 84, its corners are projected (clip_tools.project_geometry,
    as every datum change here is)."""
    import arcpy
    import clip_tools

    wgs84 = arcpy.SpatialReference(4326)
    x0, y0, x1, y1 = float(extent.XMin), float(extent.YMin), float(extent.XMax), float(extent.YMax)
    a0, a1 = (x0, x1) if (x0 == 180.0 and x1 == 180.0) else _placed(x0, x1)
    turn = x0 - a0
    west, south, east, north = a0, y0, a1, y1
    if sr is not None and sr.factoryCode != 4326:
        # the four corners, each projected as a point: a point cannot be torn in two at the 180th meridian, as
        # the side of a polygon that lies ON it can. A corner's new longitude is the one nearest its old one.
        def moved(lon, lat):
            p = clip_tools.project_geometry(arcpy.PointGeometry(arcpy.Point(_wrap(lon), lat), sr), wgs84).firstPoint
            return lon + _wrap(p.X - _wrap(lon)), p.Y

        try:
            corners = [moved(a0, y0), moved(a0, y1), moved(a1, y0), moved(a1, y1)]
            west, east = min(corners[0][0], corners[1][0]), max(corners[2][0], corners[3][0])
            south, north = min(c[1] for c in corners), max(c[1] for c in corners)
        except Exception:                                        # noqa: BLE001
            pass                                                 # the numbers as they are
    if east > 180.0 or west < -180.0:
        notes.append("The rectangle lies across the 180th meridian: it runs from {} to {} degrees of longitude{}. "
                     "{}".format(_lon_words(west), _lon_words(east),
                                 "" if turn == 0.0 else " (it was given as {} to {})".format(_num(x0), _num(x1)),
                                 past_180))
    return (west, south, east, north)


NO_CS_LAYER_NOT_DEGREES = (
    "The study area layer has no coordinate system, and its coordinates are not degrees of longitude and "
    "latitude. Give the layer its coordinate system (the Define Projection tool) and run the tool again.")
NO_CS_LAYER_NOTE = (
    "The study area layer has no coordinate system. Its coordinates were taken as degrees of longitude and "
    "latitude on WGS 84. If they are not, give the layer its coordinate system (the Define Projection tool) "
    "and run the tool again.")


def study_area_box(layer=None, extent=None, notes=None, past_180=PAST_180):
    """The rectangle (west, south, east, north) on WGS 84 that holds a layer's features (points, polylines or
    polygons; its selection and definition query are honored) or an extent.

    A study area on both sides of the 180th meridian is taken ACROSS it (Jeff, 25 December 2026): the west
    edge is then between -180 and 180 and the east edge is past 180 (179.6 and 181.2). A layer whose features
    fit in half the globe only that way gets that rectangle by itself, and the run says so, with the numbers
    for the band the other way round (``notes``, a list, receives what the run is to say). A rectangle typed in
    degrees is taken as typed: 170 to 190, or -190 to -170, is across the meridian; -170 to 170 is the band
    through the Greenwich meridian."""
    import arcpy
    import clip_tools

    notes = notes if notes is not None else []
    wgs84 = arcpy.SpatialReference(4326)
    geoms = []
    if layer is not None:
        with arcpy.da.SearchCursor(layer, ["SHAPE@"]) as cur:
            for (g,) in cur:
                if g is not None and g.pointCount > 0:
                    geoms.append(g)
        if not geoms:
            raise Era5Error("The study area has no features to use.")
        # A layer with no coordinate system is read as degrees, as a rectangle with none is, and the run says
        # so. Numbers that cannot be degrees stop the run with the cure: they ended as "The study area's
        # rectangle needs a west edge that is not greater than its east edge", which named no cause (tracker
        # entry 72, 26 December 2026).
        sr0 = geoms[0].spatialReference
        if sr0 is None or getattr(sr0, "name", "") in ("", "Unknown"):
            for g in geoms:
                ge = g.extent
                if not (-360 - 1e-6 <= ge.XMin and ge.XMax <= 360 + 1e-6
                        and -90 - 1e-6 <= ge.YMin and ge.YMax <= 90 + 1e-6):
                    raise Era5Error(NO_CS_LAYER_NOT_DEGREES)
            notes.append(NO_CS_LAYER_NOTE)
    elif extent is not None:
        sr = getattr(extent, "spatialReference", None)
        known = sr is not None and getattr(sr, "name", "") not in ("", "Unknown")
        if not known or getattr(sr, "type", "") != "Projected":
            # numbers that are degrees: the rectangle is what was given, also across the 180th meridian
            if not (-360 <= extent.XMin <= extent.XMax <= 360 and extent.XMax - extent.XMin <= 360
                    and -90 <= extent.YMin <= extent.YMax <= 90):
                raise Era5Error(BAD_BOX if known else
                                "The rectangle has no coordinate system and its numbers are not degrees of "
                                "longitude and latitude. " + BAD_BOX)
            return _degrees_box(extent, sr if known else None, notes, past_180)
        geoms.append(arcpy.Polygon(arcpy.Array([
            arcpy.Point(extent.XMin, extent.YMin), arcpy.Point(extent.XMin, extent.YMax),
            arcpy.Point(extent.XMax, extent.YMax), arcpy.Point(extent.XMax, extent.YMin),
            arcpy.Point(extent.XMin, extent.YMin)]), sr))
    else:
        raise Era5Error("Give a study area: a layer, or a rectangle.")

    xs, ys, spans = [], [], []
    for g in geoms:
        sr = g.spatialReference
        projected = sr is not None and getattr(sr, "type", "") == "Projected"
        try:
            # straighten true curves, and add vertices along long straight edges so that they stay in
            # place when the shape is unprojected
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
        xs += [_snapped(e.XMin, 180.0), _snapped(e.XMax, 180.0)]
        ys += [_snapped(e.YMin, 90.0), _snapped(e.YMax, 90.0)]
        spans += [(_snapped(a, 180.0), _snapped(b, 180.0)) for a, b in _lon_spans(g, projected)]
    if not xs:
        raise Era5Error("The study area has no features to use.")
    # one rectangle drawn on a projected map is one connected shape: it is across the meridian whenever that is
    # its narrower band. The features of a layer are, when they fit in half the globe only that way.
    west, east, across, plain, other = longitude_band(spans, any_width=layer is None)
    if across:
        west, east = _placed(west, east)
        notes.append(
            "The study area lies on both sides of the 180th meridian, so its rectangle is taken across that "
            "meridian: from {} to {} degrees of longitude, {} degrees wide. {} For the band the other way round, "
            "through the Greenwich meridian ({} degrees wide), give a rectangle as the study area instead: west "
            "{}, east {}.".format(_lon_words(west), _lon_words(east), _num(east - west), past_180,
                                  _num(plain[1] - plain[0]), _num(plain[0]), _num(plain[1])))
        return (west, min(ys), east, max(ys))
    if other is not None:
        notes.append(
            "The study area lies on both sides of the 180th meridian and is spread over more than half the "
            "globe. Its rectangle runs from {} to {} degrees of longitude, through the Greenwich meridian ({} "
            "degrees wide). A band across the 180th meridian would hold it in {} degrees: to ask for that band, "
            "give a rectangle as the study area instead: west {}, east {}.".format(
                _num(min(xs)), _num(max(xs)), _num(max(xs) - min(xs)),
                _num(other[1] - other[0]), _num(other[0]), _num(other[1])))
    return (min(xs), min(ys), max(xs), max(ys))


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
            raise Era5Error(why)
    notes = []
    box = study_area_box(study_area, extent, notes)
    for text in notes:
        say(text)

    def callers(path):
        names = own_layers(path) if callable(own_layers) else own_layers
        # (the group of an earlier run's layers goes with them when it is left empty: P.layers_as_group)
        return P.layer_callers(path, maps, names, empty_groups=True)

    choices.setdefault("layer_callers", callers)
    if "overwrite" not in choices:
        # the waves' file of a run is one of its outputs: it is replaced only where ArcGIS may replace outputs
        try:
            choices["overwrite"] = bool(arcpy.env.overwriteOutput)
        except Exception:                                        # noqa: BLE001
            pass
    out = build(out_nc, box, say=say, warn=warn, step=step, cancelled=cancelled, **choices)
    if out.get("planned_only"):
        say("Nothing was downloaded and no file was written: this was a look at what would be asked for. "
            "The {} would hold {} before compression.".format(
                "file" if len(out["files"]) == 1 else "{} files together".format(len(out["files"])),
                size_words(out["bytes_before_compression"])))
        return out
    for f in out["files"]:
        said, warned = P.replaced_notes(f)
        for text in said:
            say(text)
        for text in warned:
            warn(text)
    for f in out["files"]:
        say("Wrote {}: {} for {} ({} to {}) on {} by {} cells, {}.".format(
            f["path"], ", ".join(f["variables"]),
            "one time step" if f["periods"] == 1 else "{} time steps".format(n0(f["periods"])),
            f["first"], f["last"], n0(f["cols"]), n0(f["rows"]), size_words(f["bytes"])))
    say("Copernicus was asked {} and sent {}; {} of the run was the wait for Copernicus.".format(
        "once" if out["requests"] == 1 else "{} times".format(n0(out["requests"])),
        size_words(out["downloaded_bytes"]), span(out["waited"])))
    say(out["citation"])
    for line in out.get("cite_lines") or []:
        say(line)
    for f in out["files"]:
        stamp_metadata(f, messages)
    return out


def range_number(value):
    """A number for the sentence on a variable's range: two decimals, as before, for a number of 1 or more;
    three significant digits for a smaller one. Until 2026-12-25 every number had two decimals, so the range
    of a small quantity in the units of the source (precipitation in meters, say) read "0.00 to 0.00"
    (independent review)."""
    x = float(value)
    if x != x or x in (float("inf"), float("-inf")):
        return str(x)
    a = abs(x)
    if a >= 1.0:
        return "{:,.2f}".format(x)
    if a == 0.0:
        return "0"
    digits = min(15, 2 - int(math.floor(math.log10(a))))
    text = "{:.{}f}".format(x, digits).rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def metadata_parts(out):
    """The metadata that goes with the file, as a dict: title, tags, summary, description, credits and
    accessConstraints. Needs no arcpy."""
    w = out["window"]
    T = out["periods"]
    para = lambda head, text: "<p><b>{}</b> {}</p>".format(G.html_text(head), G.html_text(text))    # noqa: E731
    summary = "{} {} values: {} for {}, on {} by {} cells of the source ({:.3f} to {:.3f} degrees of longitude, " \
              "{:.3f} to {:.3f} of latitude{}).".format(
                  out["dataset"], out["time_step"].lower(), "; ".join(out["elements"]),
                  "one time step ({})".format(out["first"]) if T == 1
                  else "{} time steps ({} to {})".format(n0(T), out["first"], out["last"]),
                  n0(w.cols), n0(w.rows), w.west, w.east, w.south, w.north,
                  ", around " + out["area_words"] if out.get("area_words") else "")
    summary += " Written{} by the ERA5 Climate Data tool of Wildlife and Forestry Tools for ArcGIS Pro.".format(
        " on " + out["run_date"] if out.get("run_date") else "")
    by_code = {v.code: v for e in ELEMENTS for v in e.outputs(out["time_step"])}
    unit_choice = out.get("units") or UNITS_SOURCE
    cites = list(out.get("cite_lines") or [])                # Copernicus's own citations of what the run read
    items = []
    for code in out["variables"]:
        v = by_code.get(code)
        if v is None:
            continue
        r = (out.get("ranges") or {}).get(code)
        changed = v.converted(unit_choice)
        items.append("<b>{}</b> ({}), in {}. {}{}{}".format(
            G.html_text(v.label), G.html_text(code),
            G.html_text("no units (a ratio)" if v.units_in(unit_choice) == "1" else v.units_in(unit_choice)),
            G.html_text(changed + " " if changed else ""),
            G.html_text((out.get("notes") or {}).get(code, v.note)),
            "" if not r else G.html_text(" In this file its values run from {} to {}.".format(
                range_number(r["min"]), range_number(r["max"])))))
    description = (
        "<p>" + G.html_text(
            "Values of the {} reanalysis of the European Centre for Medium-Range Weather Forecasts, fetched "
            "from the Copernicus Climate Data Store by the ERA5 Climate Data tool of Wildlife and Forestry Tools "
            "and written to one netCDF file with a time dimension. The cells are the source's own, not "
            "resampled. A reanalysis is a weather model's reconstruction of the past, steered by "
            "observations: its values are not measurements.".format(out["dataset"])) + "</p>"
        + "<p><b>The variables.</b> " + G.html_text(
            "Each is one value for every cell at every time step. Cells without a value hold -9999.")
        + "</p>" + G.html_list(items)
        + ("" if not any(by_code[c].common for c in out["variables"] if c in by_code) else para(
            "The units.", "Common units were chosen for this file, not the units of Copernicus's own files "
            "(kelvin became degrees Celsius, metres of water millimetres, pascals hectopascals, and joules on a "
            "square metre megajoules). Every variable above that this tool converted says so, with its original "
            "units and what was done to its values; a variable that does not say so is in the units of the "
            "source." if unit_choice == UNITS_COMMON else
            "The units of the source were chosen for this file: every value is in the units of Copernicus's own "
            "files, and this tool converted none."))
        + ("" if out.get("grid") != GRID_WAVES else para(
            "The cells.", "The ocean waves are on cells of half a degree, Copernicus's own cells for them, "
            "which are larger than the cells of its other variables."))
        + para("The dates.", time_note(out["time_step"], out.get("offset") or 0, out.get("by_longitude"),
                                       out.get("of_days")))
        + ("" if not out.get("preliminary") else para(
            "Preliminary values.", preliminary_words(out["preliminary"], T) + " This file was written on {}.".format(
                out.get("run_date") or "the day of the run")))
        + para("Also in the file.", "The edges of every cell (lat_bnds, lon_bnds) and its true area in square "
               "kilometers (cell_area). " + AREA_WHY)
        + para("Source and credit.", out["citation"])
        + ("" if not cites else para("How to cite the data.", cites[0]) + G.html_list(
            [G.html_text(line) for line in cites[1:]]))
        + "<p><b>Links to the source:</b></p>" + G.html_list(
            ["Copernicus Climate Data Store: " + G.html_link(SITE)]
            + ["{}: {}".format(G.html_text(f["title"]), G.html_link(SITE + "/datasets/" + f["id"]))
               for f in (out.get("facts") or {}).values()]))
    return {
        "title": os.path.basename(out["path"]),
        "tags": ", ".join(["ERA5", "Copernicus", "climate", "reanalysis"] + sorted(set(
            BY_LABEL[l].group.lower() for l in out["elements"] if l in BY_LABEL)) + [
                "netCDF", "multidimensional", "Wildlife and Forestry Tools"]),
        "summary": summary,
        "description": description,
        "credits": " ".join([out["citation"]] + cites),
        "accessConstraints": ("<p>" + G.html_text(
            "The data are given out under the licence {}: they may be used for any purpose when the "
            "source is credited and changes are indicated. ".format(LICENCE_NAME))
            + G.html_link(LICENCE_LINK) + "</p>") if out.get("licence_known", True) else (
            "<p>" + G.html_text(
                "The licence of these data is the one named on the dataset's page at Copernicus. When this file "
                "was made, Copernicus's catalogue did not name the licence {}, the one this tool has wording "
                "for: read the licence there before you pass the data on. ".format(LICENCE_NAME))
            + " ".join(G.html_link(p) for p in (out.get("licence_pages") or [SITE])) + "</p>"),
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
