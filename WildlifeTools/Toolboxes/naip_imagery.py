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

"""NAIP aerial imagery for a study area, as ONE four-band raster.

The National Agriculture Imagery Program (NAIP) of the USDA Farm
Service Agency photographs the United States from the air in four
bands (red, green, blue, near infrared), state by state, every few
years, in cells of 1 m, 0.6 m or 0.3 m. The images are quarter
quadrangles, about 6 km by 7.5 km each, in the UTM zone they lie in.

Where the images come from (measured on 3 December 2026):

  * MICROSOFT'S PLANETARY COMPUTER holds the images of 2010 to 2025 as
    cloud-optimized GeoTIFF files and has a catalog (STAC) that says
    which images lie on a rectangle, and of which years. Such a file
    can be read in pieces: GDAL asks for the blocks of cells it needs
    and no others. So the engine reads exactly the cells of the study
    area, at their original size, out of as many images as the area
    touches, and never downloads a whole image (one is about 1.4 GB).
    There is no largest request, and nothing is resampled by a server.
    Reading needs a short-lived token that anyone may ask for, with no
    account. The terms say a token belongs to the one it was issued to
    and is not to be passed on: so THIS computer asks for its own, at
    each run, keeps it in memory only, and never writes it to a
    message, a file or a log (``PlanetaryComputer.scrub``). The
    service is a "preview" that Microsoft may change or end without
    notice, so everything that knows about it is in the one class
    ``PlanetaryComputer``; the rest of the engine asks a source only
    for ``search`` and ``path`` (or ``read_tile``).
  * USGS THE NATIONAL MAP serves the NEWEST imagery only, as an image
    service that sends a rectangle of at most 4,000 by 4,000 cells
    for each request. In practice (that day) a request of 4,000 cells
    square timed out at its gateway after 90 seconds, three times out
    of three, and one of 1,000 cells square took 16 seconds. So the
    fallback asks for tiles of 1,000 cells, which is some twenty times
    slower than the first source. It is there for the day the first
    source is not.

What is written:

  * one raster of four 8-bit bands in NAD 83 UTM, on the images' own
    cells unless another cell size is asked for; cells outside the
    study area's polygons (when asked) and cells no image covers are
    NoData. NoData is the file's MASK, not a value: a cell of 0 in
    all bands is a dark cell and stays a value (ArcGIS Pro reads the
    mask as NoData, in the file and after CopyRaster: tested);
  * optionally NDVI = (NIR - Red) / (NIR + Red) and
    NDWI = (Green - NIR) / (Green + NIR), as 32-bit rasters on the
    same cells. NAIP's values are 8-bit digital numbers, not surface
    reflectance (Zhang, Zimba and Nzewi 2019, who found NDVI made
    from them to differ from Landsat's by a root mean square error of
    0.37 at 150 sites, and 0.08 after their correction). The indices
    are therefore RELATIVE: good for comparing places within one
    image, not values to set beside those of Landsat or of another
    year or flight. And one image can itself be put together from
    more than one source image, with values that step at the seam: in
    the image of 15 June 2023 on Lower Lake Mary, near Flagstaff, Arizona,
    the near infrared values of the lake's surface step from about 160
    to about 100 across a straight line (read from the file itself,
    3 December 2026; what made the two sides differ was not found out).

Only the Python standard library, numpy and GDAL are used by ``build``
and the sources; arcpy is touched only by ``run`` and the dialog
helpers (the study area, the progress bar, delivery, metadata).
"""

import datetime
import gc
import http.client
import json
import math
import os
import re
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import uuid

import numpy as np

import gbif_occurrences as G

USER_AGENT = "WildlifeTools-AddIn (Jenness Enterprises; ArcGIS Pro)"
STAC = "https://planetarycomputer.microsoft.com/api/stac/v1"
TOKEN_URL = "https://planetarycomputer.microsoft.com/api/sas/v1/token/naip"
PC_SITE = "https://planetarycomputer.microsoft.com/dataset/naip"
PC_TERMS = "https://planetarycomputer.microsoft.com/terms"
NAIP_SITE = "https://naip-usdaonline.hub.arcgis.com/"
USGS = "https://imagery.nationalmap.gov/arcgis/rest/services/USGSNAIPPlus/ImageServer"
USGS_CELL_UNKNOWN = 0.6              # the cell size asked for where that service's catalog gives none (meters)
USGS_SITE = USGS                        # the service's own page: it says what the service holds (www.usgs.gov refuses scripts)

SOURCE_PC = "Microsoft Planetary Computer (a choice of years)"
SOURCE_USGS = "USGS The National Map (one year only; slow)"
SOURCES = [SOURCE_PC, SOURCE_USGS]
YEAR_NEWEST = "Newest"
BANDS = ("Red", "Green", "Blue", "NearInfrared")
NODATA_INDEX = -9999.0
DEFAULT_MAX_GB = 5.0
STRIP_CELLS = 8 * 1024 * 1024          # cells of the output read and written at a time
MEAN_CELLS = 8 * 1024 * 1024           # cells of the IMAGERY read at a time where the cells written are means
MEAN_MB = 256                           # GDAL's working memory for one such read (it cuts the read to fit)
BUFFER_MOST = 720                       # the most straight pieces to a quarter circle (see ``buffer_pieces``)
PAGE = 250                              # images asked of the catalog at a time
MOST_PAGES = 400                        # 100,000 images: far more than any raster that fits a disk
DIALOG_PAGES = 4                        # what the dialog will wait for
EMPTY_PAGES = 2                         # pages in a row with no image, after which the catalog is asked no more
FIRST_YEAR = 2010                       # the catalog's first year of NAIP (its own record of the collection)
FEW = 5                                 # images asked for where the question is whether a year has any
DIALOG_WAIT = 15.0                      # seconds the dialog gives the questions about single years
TOKEN_SPARE = 5 * 60.0                  # a token with less life left than this is asked for again,
TOKEN_GAP = 60.0                        # but not more often than this (the service repeats itself: see renewed)
RATE_PC = 1.4e6                         # output cells a second, measured (four bands, original cells)
RATE_USGS = 6.4e4                       # the same for the image service, in tiles of 1,000 cells
USGS_TILE = 1000
USGS_PAUSE = 1.0
USGS_TIMEOUT = 150
MADE_WITH = "Wildlife and Forestry Tools for ArcGIS Pro: NAIP Imagery"

NDVI_CITE = ("Rouse, J. W., Jr., R. H. Haas, J. A. Schell, and D. W. Deering. 1974. Monitoring vegetation systems "
             "in the Great Plains with ERTS. Third ERTS-1 Symposium, NASA Goddard Space Flight Center, Volume 1, "
             "Section A, Paper A20. https://ntrs.nasa.gov/citations/19740022614; Tucker, C. J. 1979. Red and "
             "photographic infrared linear combinations for monitoring vegetation. Remote Sensing of Environment "
             "8(2):127-150. https://doi.org/10.1016/0034-4257(79)90013-0")
NDWI_CITE = ("McFeeters, S. K. 1996. The use of the Normalized Difference Water Index (NDWI) in the delineation of "
             "open water features. International Journal of Remote Sensing 17(7):1425-1432. "
             "https://doi.org/10.1080/01431169608948714")
VALUES_CITE = ("Zhang, H., P. V. Zimba, and E. U. Nzewi. 2019. A new pseudoinvariant near-infrared threshold method "
               "for relative radiometric correction of aerial imagery. Remote Sensing 11(16):1931. "
               "https://doi.org/10.3390/rs11161931")
VALUES_NOTE = "NAIP's values are digital numbers from 0 to 255, not surface reflectance."
RELATIVE_NOTE = (VALUES_NOTE + " An index made from them is therefore relative: use it to compare places within "
                 "this image, and look out for straight lines where its values step, since an image can be put "
                 "together from more than one source image. Its values are not ones to set beside NDVI or NDWI from "
                 "Landsat or another calibrated source, or beside those of another year or flight, without a "
                 "correction (Zhang, Zimba and Nzewi 2019, https://doi.org/10.3390/rs11161931).")

Cancelled = G.Cancelled
n0, span, size_words = G.n0, G.span, G.size_words


class NaipError(Exception):
    """A failure the user can act on; its text is the message."""


def _gdal():
    from osgeo import gdal

    gdal.UseExceptions()
    return gdal


# ---------------------------------------------------------------------------
#  what the catalog knows of one image
# ---------------------------------------------------------------------------
class Image(object):
    """One quarter-quadrangle image of one year."""
    __slots__ = ("id", "year", "day", "state", "gsd", "epsg", "box", "lonlat", "href")

    def __init__(self, id_, year, day, state, gsd, epsg, box, lonlat, href):
        self.id, self.year, self.day, self.state = id_, int(year), day, state
        self.gsd, self.epsg = round(float(gsd), 9), int(epsg)     # the catalog has 0.5999999999999955 for 0.6
        self.box = tuple(float(v) for v in box)             # xmin, ymin, xmax, ymax in its UTM zone
        self.lonlat = tuple(float(v) for v in lonlat)       # west, south, east, north
        self.href = href


def _epsg_of(props):
    v = props.get("proj:epsg")
    if v in (None, ""):
        v = props.get("proj:code")
    m = re.search(r"(\d{4,6})\s*$", str(v or ""))
    return int(m.group(1)) if m else None


def limit_words(who, seconds=None):
    """The message for a service that says requests are being limited (429), with the time it asks for when it
    names one. A service that has said so is not asked again by the run."""
    return ("{} is limiting requests from this connection just now (error 429{}). Wait {} and run the tool "
            "again.".format(who, "; it asks for {}".format(span(seconds)) if seconds else "",
                            "that long" if seconds else "a few minutes"))


def _pause(seconds, cancelled=None):
    """A wait between two tries. Cancel is looked at four times a second and ends it: a plain sleep of 2, 4
    and 6 seconds held a cancelled run that long (independent review, 2026-12-25)."""
    left = float(seconds)
    while left > 0:
        if cancelled is not None and cancelled():
            raise Cancelled()
        time.sleep(min(0.25, left))
        left -= 0.25


def image_from_item(item):
    """An ``Image`` from one feature of the catalog's answer, or None when the feature lacks what the engine
    needs (it is then left out, and counted)."""
    try:
        p = item.get("properties") or {}
        epsg = _epsg_of(p)
        box = p.get("proj:bbox")
        href = ((item.get("assets") or {}).get("image") or {}).get("href")
        day = str(p.get("datetime") or "")[:10]
        year = p.get("naip:year") or day[:4]
        gsd = p.get("gsd")
        if gsd in (None, "") and p.get("proj:transform"):
            gsd = abs(float(p["proj:transform"][0]))
        if not (epsg and box and href and year and gsd):
            return None
        return Image(item.get("id") or os.path.basename(href), year, day, str(p.get("naip:state") or ""),
                     gsd, epsg, box, item.get("bbox") or (0, 0, 0, 0), href)
    except (TypeError, ValueError, KeyError, IndexError):
        return None


# ---------------------------------------------------------------------------
#  the first source: Microsoft's Planetary Computer
# ---------------------------------------------------------------------------
class PlanetaryComputer(object):
    """The catalog and the files of the Planetary Computer. A test gives ``build`` and ``run`` another object
    with ``name``, ``rate``, ``search``, ``path``, ``renewed`` and ``scrub``."""

    name = SOURCE_PC
    rate = RATE_PC
    words = "Microsoft's Planetary Computer"
    covers = (" It holds NAIP imagery of the conterminous United States and of parts of Hawaii, Puerto Rico and "
              "the US Virgin Islands, from 2010 on.")

    def __init__(self):
        self.passed_over = set()         # ids of catalog items that lacked what the tool needs (see search)
        self._token = None
        self._expires = 0.0
        self._renewed = False
        self._asked = 0.0

    # -- the web ---------------------------------------------------------
    def _open(self, url, data=None, timeout=60):
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        if data is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers)
        host = urllib.parse.urlsplit(url).netloc
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()                           # in one piece: a short read raises
        except urllib.error.HTTPError as e:
            try:
                detail = " ".join(e.read(600).decode("utf-8", "replace").split())
            except Exception:                                # noqa: BLE001
                detail = ""
            if e.code == 429:
                raise NaipError(limit_words("The Planetary Computer", G.retry_after(e.headers)))
            raise NaipError("The Planetary Computer returned an error ({}) from {}.{}".format(
                e.code, host, " It said: " + self.scrub(detail)[:300] if detail else ""))
        except http.client.IncompleteRead:
            raise NaipError("The answer from the Planetary Computer at {} broke off part way. Try again in a "
                            "few minutes.".format(host))
        except (urllib.error.URLError, http.client.HTTPException, OSError) as e:
            raise NaipError("The Planetary Computer at {} could not be reached ({}). Check the internet "
                            "connection, or try again in a few minutes.".format(host, getattr(e, "reason", e)))

    def search(self, box, year=None, cancelled=None, most_pages=MOST_PAGES, timeout=60, limit=PAGE):
        """The images that lie on ``box`` (west, south, east, north in degrees), of one year or of all.
        Returns (images, complete): ``complete`` is False when the catalog had more than ``most_pages``
        pages and the rest were not asked for, or when it sent ``EMPTY_PAGES`` pages in a row with no image
        that each named a next page. ``limit`` is how many images a page holds."""
        body = {"collections": ["naip"], "bbox": [float(v) for v in box], "limit": int(limit),
                "fields": {"include": ["id", "bbox", "properties.datetime", "properties.gsd",
                                       "properties.naip:year", "properties.naip:state", "properties.proj:epsg",
                                       "properties.proj:code", "properties.proj:bbox",
                                       "properties.proj:transform", "assets.image.href"],
                           "exclude": ["geometry", "collection", "stac_version", "stac_extensions"]}}
        if year is not None:
            # By the NAIP year itself, which is NOT always the calendar year of the flight: the catalog holds
            # fl_m_2708115_nw_17_060_20220114, an image of NAIP year 2021 flown on 14 January 2022. Until
            # 2026-12-25 the year was asked for by the dates 1 January to 31 December, so such an image was
            # never listed: a year the dialog offered was refused, or part of it came out NoData (independent
            # review). The catalog answers this question with that one image of the eight on its ground
            # (asked 2026-12-25).
            body["query"] = {"naip:year": {"eq": str(int(year))}}
        url, images, pages, empty = STAC + "/search", [], 0, 0
        ids = set()                                          # an image the catalog lists twice is kept once
        while True:
            if cancelled is not None and cancelled():
                raise Cancelled()
            try:
                got = json.loads(self._open(url, json.dumps(body).encode("utf-8"), timeout).decode("utf-8"))
                if not isinstance(got, dict):                # JSON, but no catalog answer (null, a list)
                    raise ValueError("not an object")
            except ValueError:
                raise NaipError("The Planetary Computer's catalog sent an answer that could not be read. Try "
                                "again in a few minutes.")
            feats = got.get("features") if isinstance(got.get("features"), list) else []
            for item in feats:
                im = image_from_item(item) if isinstance(item, dict) else None
                if im is None:
                    # left out, and counted: the run says so (until 2026-12-26 it was left out in silence)
                    self.passed_over.add(str(item.get("id")) if isinstance(item, dict) and item.get("id")
                                         else "item {} of page {}".format(feats.index(item) + 1, pages + 1))
                if im is not None and (year is None or im.year == int(year)) and im.id not in ids:
                    ids.add(im.id)
                    images.append(im)
            pages += 1
            empty = 0 if feats else empty + 1
            links = got.get("links") if isinstance(got.get("links"), list) else []
            nxt = [ln for ln in links if isinstance(ln, dict) and ln.get("rel") == "next"]
            # (a page with no images that still names a next page is not the last: until 2026-12-26 it
            # ended the list, which was then called complete. The next page is asked for, but a catalog
            # that goes on sending empty pages is not asked page after page up to most_pages: after
            # EMPTY_PAGES of them in a row the reading ends, and the list is not called complete.)
            if not nxt:
                return images, True
            if pages >= most_pages or empty >= EMPTY_PAGES:
                return images, False
            ln = nxt[0]
            if isinstance(ln.get("body"), dict):
                # the link's body is the request again with a token, or (with "merge") the token alone:
                # laid over the request that was sent, both come to the same
                body = dict(body, **ln["body"])
            else:
                href = ln.get("href") or ""
                token = urllib.parse.parse_qs(urllib.parse.urlsplit(href).query).get("token")
                if not token:
                    return images, False
                body = dict(body, token=token[0])

    def _fresh_token(self):
        try:
            got = json.loads(self._open(TOKEN_URL, timeout=40).decode("utf-8"))
            token = str(got["token"])
        except (ValueError, KeyError, TypeError):
            raise NaipError("The Planetary Computer did not issue a token for reading NAIP imagery. Try again "
                            "in a few minutes.")
        expires = time.time() + 40 * 60.0
        try:
            stamp = datetime.datetime.strptime(str(got.get("msft:expiry"))[:19], "%Y-%m-%dT%H:%M:%S")
            expires = (stamp - datetime.datetime(1970, 1, 1)).total_seconds()
        except (ValueError, TypeError):
            pass
        return token, expires

    def _take_token(self):
        """Asks the service for its token and holds it. True when it is another than the one held."""
        token, expires = self._fresh_token()
        self._asked = time.time()
        changed = token != self._token
        self._token, self._expires = token, expires
        return changed

    def renewed(self):
        """True, once, when the token has been replaced since the paths were last made: the paths the engine
        holds are then out of date and it makes them again.

        The service gives the SAME token to every request until it replaces it. Measured on 3 December 2026,
        from a computer with no account: a token is good for about 15 minutes when it is first given, the
        same one is given to everyone who asks for about 5 minutes, and it is replaced when it has about 10
        minutes left. So what is left of a token when it arrives is between 10 and 15 minutes, a run of any
        length needs several, and the life of one is whatever ``msft:expiry`` says, never a number assumed
        here. A token with under 5 minutes left is asked for again, at most once a minute, and only a token
        other than the one held is a replacement: an ask that brings the same token back changes nothing and
        nothing is opened again.

        An ask that FAILS while the token held still has time left is not the run's failure (one answer of
        503 with four minutes left ended a run, the reader of 3 December 2026): the run goes on with the
        token held, and asks again after the usual gap. The failure is raised when there is no token, or
        the one held has under half a minute left."""
        now = time.time()
        if self._token is None or (self._expires - now < TOKEN_SPARE and now - self._asked >= TOKEN_GAP):
            try:
                if self._take_token():
                    self._renewed = True
            except NaipError:
                if self._token is None or self._expires - now < 30.0:
                    raise
                self._asked = now
        was, self._renewed = self._renewed, False
        return was

    def refresh(self):
        """After a read that failed: the token held may have run out, so the service is asked for its token
        again (not more often than every few seconds). The engine opens its files again whatever comes back,
        so nothing is flagged; and a token service that does not answer just now is not the read's failure."""
        if time.time() - self._asked >= 5.0:
            try:
                self._take_token()
            except NaipError:
                self._asked = time.time()
        self._renewed = False

    def path(self, image):
        """What GDAL opens to read ``image`` in pieces. It holds the token: never print it."""
        if self._token is None:
            self.renewed()
            self._renewed = False                            # the paths being made now hold the new token
        return "/vsicurl?empty_dir=yes&max_retry=3&retry_delay=2&url=" + urllib.parse.quote(
            image.href + "?" + self._token, safe="")

    def scrub(self, text):
        """``text`` with the token, and anything else a signed address carries, taken out."""
        s = str(text)
        if self._token:
            s = s.replace(self._token, "(token)").replace(urllib.parse.quote(self._token, safe=""), "(token)")
        # (a value may BEGIN with an encoded character: a signature that begins "%2B" or "%2F" stayed in the
        # text when its token was not the one held; independent review, 2026-12-25)
        s = re.sub(r"(?i)(sig|se|st|sp|sv|sr|skoid|sktid|skt|ske|sks|skv)(=|%3D)(?:%[0-9A-F]{2}|[^&\s'\"%])+",
                   r"\1=(removed)", s)
        return s


# ---------------------------------------------------------------------------
#  the second source: the image service of USGS The National Map
# ---------------------------------------------------------------------------
class NationalMap(object):
    """USGS The National Map's NAIP Plus image service: one year for each place (the newest it holds, which
    can be older than the Planetary Computer's newest), sent in tiles.

    Its own description says it holds NAIP imagery and other high resolution orthoimagery, and its default
    mosaic lays the newest year on top of whatever else it holds (sort field Year, read on 3 December 2026).
    So a run names the one year it keeps (``keep_year``) and every tile is asked for with a rule that keeps
    that year alone: where it has no imagery of that year the cells come back 0, which is NoData here."""

    name = SOURCE_USGS
    rate = RATE_USGS
    words = "USGS The National Map"
    covers = ""
    tile = USGS_TILE

    def __init__(self, pause=USGS_PAUSE):
        self.pause = pause
        self._last = 0.0
        self.only_year = None

    def keep_year(self, year):
        """Every tile asked for from now on holds imagery of ``year`` alone."""
        self.only_year = int(year)

    def scrub(self, text):
        return str(text)

    def renewed(self):
        return False

    def _get(self, url, timeout=None, cancelled=None):
        if cancelled is not None and cancelled():            # before every request, not only while waiting a turn:
            raise Cancelled()                                # seven more requests went out after Cancel
        while True:
            left = self.pause - (time.time() - self._last)
            if left <= 0:
                break
            if cancelled is not None and cancelled():
                raise Cancelled()
            time.sleep(min(0.25, left))
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=timeout or USGS_TIMEOUT) as resp:
                return resp.read(), resp.headers             # in one piece: a short read raises
        finally:
            # the pause is counted from the END of an answer. Counted from the moment a request was sent, as
            # it was until 2026-12-25, a tile that took longer than the pause (they take about 16 seconds)
            # was followed by the next request at once.
            self._last = time.time()

    def newest(self, box, cancelled=None, timeout=None):
        """What the service's catalog says of the imagery on ``box`` (degrees): a list of
        (year, day, cell size in meters, state, bands, name), newest first. Empty when it has none there.
        The catalog answers with 50 rows at most, so it is asked for the newest first."""
        q = {"f": "json", "geometry": "{},{},{},{}".format(*box), "geometryType": "esriGeometryEnvelope",
             "inSR": 4269, "spatialRel": "esriSpatialRelIntersects", "returnGeometry": "false",
             "outFields": "Name,Year,acquisition_date,resolution_value,resolution_units,State,Category,band_count",
             "where": "Category = 1", "orderByFields": "Year DESC"}
        try:
            body, _h = self._get(USGS + "/query?" + urllib.parse.urlencode(q), timeout, cancelled)
            got = json.loads(body.decode("utf-8"))
        except Cancelled:
            raise
        except urllib.error.HTTPError as e:
            if e.code == 429:
                raise NaipError(limit_words(self.words, G.retry_after(e.headers)))
            raise NaipError("The National Map's image service returned an error ({}). Try again in a few "
                            "minutes.".format(e.code))
        except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as e:
            raise NaipError("The National Map's image service could not be reached ({}). Check the internet "
                            "connection, or try again in a few minutes.".format(getattr(e, "reason", e)))
        if not isinstance(got, dict):                        # JSON, but no catalog answer (null, a list)
            raise NaipError("The National Map's image service sent an answer that could not be read. Try again "
                            "in a few minutes.")
        if "error" in got:
            why = got["error"]
            raise NaipError("The National Map's image service refused the question: {}".format(
                " ".join(str((why.get("message") if isinstance(why, dict) else None) or why).split())[:300]))
        rows = []
        for f in got.get("features") if isinstance(got.get("features"), list) else []:
            a = (f.get("attributes") if isinstance(f, dict) else None) or {}
            if not isinstance(a, dict):
                continue
            try:
                year = int(a.get("Year"))
            except (TypeError, ValueError):
                continue
            day = ""
            try:
                day = (datetime.datetime(1970, 1, 1) + datetime.timedelta(
                    milliseconds=float(a["acquisition_date"]))).strftime("%Y-%m-%d")
            except (TypeError, ValueError, KeyError, OverflowError):
                pass
            try:
                cell = float(a.get("resolution_value"))
                unit = str(a.get("resolution_units") or "METER").upper()
                if unit.startswith("F"):
                    cell *= 0.3048
                elif unit.startswith("I"):
                    cell *= 0.0254
            except (TypeError, ValueError):
                cell = None
            try:
                bands = int(a.get("band_count"))
            except (TypeError, ValueError):
                bands = None
            rows.append((year, day, cell, str(a.get("State") or ""), bands, str(a.get("Name") or "").strip()))
        rows.sort(key=lambda r: (r[0], r[1], r[2] or 0.0, r[3]), reverse=True)
        return rows

    def read_tile(self, epsg, x0, y1, cols, rows, cell, cancelled=None):
        """The four bands of the rectangle whose upper left corner is (x0, y1), as a uint8 array
        (4, rows, cols). A tile the gateway gives up on is asked for again in four pieces."""
        gdal = _gdal()
        q = {"f": "image", "bbox": "{:.4f},{:.4f},{:.4f},{:.4f}".format(x0, y1 - rows * cell, x0 + cols * cell, y1),
             "bboxSR": epsg, "imageSR": epsg, "size": "{},{}".format(cols, rows), "format": "tiff",
             "pixelType": "U8", "bandIds": "0,1,2,3", "interpolation": "RSP_NearestNeighbor"}
        if self.only_year is not None:                       # one year, and no other year under it
            q["mosaicRule"] = json.dumps({
                "mosaicMethod": "esriMosaicAttribute", "sortField": "Year", "sortValue": "3000", "ascending": True,
                "where": "Year = {}".format(self.only_year), "mosaicOperator": "MT_FIRST"}, separators=(",", ":"))
        url = USGS + "/exportImage?" + urllib.parse.urlencode(q)
        last = None
        for attempt in range(3):
            try:
                body, headers = self._get(url, cancelled=cancelled)
            except Cancelled:
                raise
            except urllib.error.HTTPError as e:
                last = "error {}".format(e.code)
                if e.code == 429:                            # the service has said no: it is not asked again
                    raise NaipError(limit_words(self.words, G.retry_after(e.headers)))
                if 400 <= e.code < 500:                      # a refusal: asking again changes nothing
                    break
                if e.code in (500, 502, 503, 504) and max(cols, rows) > 250 and attempt >= 1:
                    return self._in_pieces(epsg, x0, y1, cols, rows, cell, cancelled)
                continue
            except (urllib.error.URLError, http.client.HTTPException, OSError) as e:
                last = str(getattr(e, "reason", e))
                continue
            if body[:2] not in (b"II", b"MM"):
                last = " ".join(body[:300].decode("utf-8", "replace").split())
                continue
            name = "/vsimem/naip_tile_{}.tif".format(uuid.uuid4().hex)
            gdal.FileFromMemBuffer(name, body)
            try:
                ds = gdal.Open(name)
                ok = ds.RasterCount >= 4 and ds.RasterXSize == cols and ds.RasterYSize == rows
                a = ds.ReadAsArray() if ok else None
                ds = None
            except RuntimeError as e:
                last, a = str(e), None
            finally:
                gdal.Unlink(name)
            if a is not None:
                return np.ascontiguousarray(a[:4]).astype(np.uint8, copy=False)
            last = last or "an image of another size than was asked for"
        raise NaipError("The National Map's image service did not send the imagery ({}). Try again in a few "
                        "minutes, or choose the other source.".format(last or "no answer"))

    def _in_pieces(self, epsg, x0, y1, cols, rows, cell, cancelled):
        out = np.zeros((4, rows, cols), dtype=np.uint8)
        hc, hr = (cols + 1) // 2, (rows + 1) // 2
        for r0, nr in ((0, hr), (hr, rows - hr)):
            for c0, nc in ((0, hc), (hc, cols - hc)):
                if nr > 0 and nc > 0:
                    out[:, r0:r0 + nr, c0:c0 + nc] = self.read_tile(
                        epsg, x0 + c0 * cell, y1 - r0 * cell, nc, nr, cell, cancelled)
        return out


def source_for(label):
    if (label or SOURCE_PC) == SOURCE_USGS:
        return NationalMap()
    return PlanetaryComputer()


# ---------------------------------------------------------------------------
#  the plan of a run: which images, on which cells
# ---------------------------------------------------------------------------
def utm_epsg(lon, lat=None):
    """NAD 83 UTM zone (north) of a longitude: EPSG 26901 to 26923."""
    zone = int(math.floor((float(lon) + 180.0) / 6.0)) + 1
    return 26900 + max(1, min(23, zone))


def zone_words(epsg):
    """The coordinate system of a run in words: "NAD 83 UTM zone 12" for EPSG 26912. NAIP's images are in
    NAD 83 UTM; an image the catalog gives another code is named by what it is, never by a subtraction."""
    code = int(epsg)
    if 26901 <= code <= 26923:
        return "NAD 83 UTM zone {}".format(code - 26900)
    if 32601 <= code <= 32660:
        return "WGS 84 UTM zone {}".format(code - 32600)
    return "the coordinate system EPSG:{}".format(code)


def years_asked(service, box, cancelled=None, timeout=60, known=(), until=None):
    """{year: a few of its images} for the years with imagery on ``box`` that are not in ``known``, found by
    asking the catalog about each year BY ITSELF, from this year back to the catalog's first.

    For a study area with more images than the catalog is asked to list (``DIALOG_PAGES`` pages). The list
    is then cut short, and which years it holds depends on the order the catalog sends them in, so nothing
    is concluded from a year's absence from it. Before 3 December 2026 the years were taken from the study
    area's middle point instead, and "Newest" on a study area that two states flew in different years was
    the year of the state the middle lay in. A question of this kind took about 0.3 seconds on rectangles of
    0.2, 1 and 3 degrees (measured that day), so all of them take about 5.

    ``until`` is a time (``time.time()``) after which no more is asked and NaipError is raised: the dialog
    does not wait longer than that."""
    known = {int(y) for y in known}
    out = {}
    for year in range(datetime.date.today().year, FIRST_YEAR - 1, -1):
        if year in known:
            continue
        if cancelled is not None and cancelled():
            raise Cancelled()
        if until is not None and time.time() > until:
            raise NaipError("{} took too long to say which years have NAIP imagery on the study area. The "
                            "run asks it again.".format(getattr(service, "words", "The catalog")))
        few, _ = service.search(box, year, cancelled, most_pages=1, timeout=timeout, limit=FEW)
        if few:
            out[year] = few
    return out


def years_there(service, box, found, complete, cancelled=None):
    """The years with imagery on ``box``, newest first. ``found`` is the catalog's list of the images of all
    years there, and ``complete`` says whether that is the whole list; when it is not, the years the list
    lacks are asked of the catalog one by one (``years_asked``). So the newest year is the newest on the
    whole study area, whatever its size."""
    years = {im.year for im in found}
    if not complete:
        years |= set(years_asked(service, box, cancelled, known=years))
    return sorted(years, reverse=True)


def years_of(images):
    """{year: {"images": n, "gsd": finest, "days": (first, last), "share": None, "grid": [...]}} for a list
    of images. "grid" holds each image's (zone, cell size, x and y of its upper left corner), in the list's
    order, for ``dialog_plan``."""
    out = {}
    for im in images:
        y = out.setdefault(im.year, {"images": 0, "gsd": im.gsd, "days": [im.day, im.day], "share": None,
                                     "grid": []})
        y["images"] += 1
        y["gsd"] = min(y["gsd"], im.gsd)
        y["grid"].append((im.epsg, im.gsd, im.box[0], im.box[3]))
        if im.day:
            y["days"][0] = min(y["days"][0] or im.day, im.day)
            y["days"][1] = max(y["days"][1] or im.day, im.day)
    return out


def shares(images, box, n=80):
    """About how much of ``box`` (degrees) the images of each year lie on, from the images' own rectangles:
    {year: 0..1}. A guide for the dialog; the run counts the cells."""
    west, south, east, north = box
    if east <= west or north <= south:
        return {}
    xs = west + (np.arange(n) + 0.5) * (east - west) / n
    ys = south + (np.arange(n) + 0.5) * (north - south) / n
    grids = {}
    for im in images:
        g = grids.setdefault(im.year, np.zeros((n, n), dtype=bool))
        w, s, e, nn = im.lonlat
        g[np.ix_((ys >= s) & (ys <= nn), (xs >= w) & (xs <= e))] = True
    return {y: float(g.mean()) for y, g in grids.items()}


class Plan(object):
    """The cells a run writes: the zone, the cell size, the upper left corner, the columns and rows."""

    def __init__(self, epsg, cell, x0, y1, cols, rows):
        self.epsg, self.cell = int(epsg), float(cell)
        self.x0, self.y1 = float(x0), float(y1)
        self.cols, self.rows = int(cols), int(rows)

    @property
    def bounds(self):
        return (self.x0, self.y1 - self.rows * self.cell, self.x0 + self.cols * self.cell, self.y1)

    @property
    def cells(self):
        return self.cols * self.rows

    @property
    def transform(self):
        return (self.x0, self.cell, 0.0, self.y1, 0.0, -self.cell)


def plan_for(box_m, epsg, cell, snap=None):
    """A ``Plan`` for the rectangle ``box_m`` (xmin, ymin, xmax, ymax in the zone's meters): the cells are
    whole multiples of ``cell`` away from ``snap`` (an image's own corner), so that at the images' own cell
    size the output's cells ARE the images' cells."""
    sx, sy = snap if snap else (0.0, 0.0)
    xmin, ymin, xmax, ymax = box_m
    x0 = sx + math.floor((xmin - sx) / cell + 1e-6) * cell
    y1 = sy + math.ceil((ymax - sy) / cell - 1e-6) * cell
    cols = int(math.ceil((xmax - x0) / cell - 1e-6))
    rows = int(math.ceil((y1 - ymin) / cell - 1e-6))
    return Plan(epsg, cell, x0, y1, max(cols, 0), max(rows, 0))


def main_zone(images, lon):
    """The UTM zone the output is written in: the zone of the study area's middle when images of that zone
    are among them, else the zone most of the images are in."""
    here = utm_epsg(lon)
    zones = {}
    for im in images:
        zones[im.epsg] = zones.get(im.epsg, 0) + 1
    if here in zones or not zones:
        return here
    return sorted(zones, key=lambda z: (-zones[z], z))[0]


class _InZone(object):
    __slots__ = ("epsg",)

    def __init__(self, epsg):
        self.epsg = epsg


def zone_and_snap(grid, lon, own_cell):
    """The zone a run writes in, and the corner its cells are counted from, for the images of one year.
    ``grid`` is [(zone, cell size, x of the upper left corner, y of it)] in the catalog's order. The corner
    is that of the first image of the zone at the finest cell size (the first of the zone, when none is that
    fine); None when the zone has no image. The run and the dialog both ask here, so that the dialog's count
    of cells is the run's."""
    epsg = main_zone([_InZone(g[0]) for g in grid], lon)
    same = ([g for g in grid if g[0] == epsg and abs(g[1] - own_cell) < 1e-9]
            or [g for g in grid if g[0] == epsg])
    return epsg, ((same[0][2], same[0][3]) if same else None)


def raw_bytes(cells, ndvi=False, ndwi=False):
    """The size of the outputs before compression."""
    return cells * (4 + (4 if ndvi else 0) + (4 if ndwi else 0))


def is_mean(cell, own):
    """True where a cell of the output is LARGER than the imagery's own, by any amount: its value is then the
    mean of the imagery's own cells it covers (Jeff's decision B of 3 December 2026: "a larger cell size is
    the true mean"). Until 2026-12-25 the mean began at 1.5 times the imagery's cell size, and cells between
    1 and 1.5 times were interpolated: at 0.75, 0.8 and 0.89 m from 0.6 m they lay 6 to 12 of 255 from the
    true mean on average, where the mean as ``Mosaic._mean`` makes it was within 0.5 (independent review,
    on an image of noise)."""
    return bool(own) and float(cell) > float(own) * (1.0 + 1e-6)


def cells_read(plan, own=None):
    """The cells of the imagery a run reads. At the imagery's own cell size those are the plan's cells. At a
    larger one each cell written is the mean of the imagery's own cells it covers, and every one of those is
    read: (cell / own) squared of them for each cell written. ``own`` is the imagery's own cell size."""
    if is_mean(plan.cell, own):
        return plan.cells * (plan.cell / float(own)) ** 2
    return float(plan.cells)


# What is known of the cells of a source that sends tiles: it is asked for cells of the imagery's own size and,
# for each, the value of the imagery's cell nearest to its center. Where its images' cells lie against the
# cells asked for is not known to the tool, so "the cells are the imagery's own" is not said of it.
NEAREST_NOTE = ("The cells are of the imagery's own size ({:g} m). {} was asked, for each cell, for the value of "
                "the imagery's cell nearest to its center. Where the imagery's own cells do not lie on the cells "
                "of this raster, or the imagery is of another UTM zone, that moves values by up to half a cell.")
NEAREST_SUMMARY = ("The cells are of the imagery's own size ({:g} m), each with the value of the imagery's "
                   "nearest cell as the service places it, which can move values by up to half a cell. ")


def own_cells_only(words="USGS The National Map"):
    """Why the source that sends pictures takes no cell size (the dialog says it and the run says it). It
    was asked for the value of the imagery's cell nearest to each cell's center, which is a sample of the
    imagery and no mean; the mean needs the imagery's own cells, and the other source gives those."""
    return ("{} is read on the imagery's own cells only. Leave the cell size empty, or choose the other "
            "source, where a larger cell is the mean of the imagery's own cells that it covers.".format(words))


def naip_name(name):
    """False when an image's name in The National Map's catalog is not a NAIP image's. NAIP's images are named
    m_<quadrangle>_<quarter>_<zone>_<cell size>_<date>. The service's own description says that it holds other
    high resolution imagery as well, and on 27 December 2026 its catalog, asked for the rows of four bands
    whose names do not begin with m, answered with imagery of Alaska of 2020 named Alaska_state_20Q3_...,
    with no cell size (50 rows, and more than it sent). The rows of four bands of 2021 and later all had names
    that begin with m. An empty name tells nothing, and passes."""
    name = str(name or "").strip()
    return (not name) or name[:1].lower() == "m"


def not_naip_words(rows, year, words):
    """The warning for imagery of ``year`` that is not NAIP by its names (rows of NationalMap.newest), or
    None. It also says so when the catalog gives no cell size for the year's imagery."""
    mine = [r for r in rows if r[0] == year]
    other = [r[5] for r in mine if len(r) > 5 and not naip_name(r[5])]
    if not other:
        return None
    names = sorted(set(other))
    listed = "; ".join(names[:3]) + (" and {} more".format(n0(len(names) - 3)) if len(names) > 3 else "")
    if len(other) == len(mine):
        out = ("The imagery of {} that {} holds on the study area is not NAIP imagery, by the name{} of its "
               "image{} ({}).".format(year, words, "" if len(mine) == 1 else "s", "" if len(mine) == 1 else "s",
                                      listed))
        where = "it is not NAIP imagery"
    else:
        out = ("{} of the {} images of {} that {} holds on the study area {} not NAIP imagery, by {} "
               "({}).".format(n0(len(other)), n0(len(mine)), year, words, "is" if len(other) == 1 else "are",
                              "its name" if len(other) == 1 else "their names", listed))
        where = "it is not NAIP imagery where {}".format("that image lies" if len(other) == 1 else
                                                         "those images lie")
    out += (" That service holds other imagery as well as NAIP, and this tool reads what the service holds for "
            "the place: the raster is written, and {}.".format(where))
    if not [r for r in mine if r[2]]:
        out += (" The catalog gives no cell size for the imagery of {} here, so the tool asks for cells of "
                "{:g} m: they may be finer than the imagery's own, and then hold no more detail than it "
                "has.".format(year, USGS_CELL_UNKNOWN))
    return out


def size_sentence(plan, n_images, service, ndvi=False, ndwi=False, year=None, own=None):
    """What a request asks for, for the dialog and the messages. ``own`` is the imagery's own cell size:
    where the plan's cells are larger, the words say that every one of the imagery's own cells is read."""
    seconds = seconds_for(plan, n_images, service, own)
    what = "{} of {}".format("one image" if n_images == 1 else "{} images".format(n0(n_images)), year) \
        if n_images else ("the imagery of {}".format(year) if year else "the newest imagery")
    head = "This request reads {} from {}: {} by {} cells of {:g} m ({} cells), about {} before compression".format(
        what, service.words, n0(plan.cols), n0(plan.rows), plan.cell, n0(plan.cells),
        size_words(raw_bytes(plan.cells, ndvi, ndwi)))
    read = cells_read(plan, None if hasattr(service, "read_tile") else own)
    if read > plan.cells:
        return head + (". Each cell is the mean of the imagery's own cells of {:g} m that it covers, and the "
                       "tool reads every one of those ({} cells): about {} of reading at the pace measured "
                       "for this source.".format(float(own), n0(int(round(read))), span(seconds)))
    return head + ", and about {} of reading at the pace measured for this source.".format(span(seconds))


def time_sentence(reading, pyramids, copying, indices=()):
    """Where a run's time went, in one sentence for its last message; "" for a run of under a minute.
    ``indices`` names the index rasters the run wrote: they are calculated strip by strip inside the reading,
    so their time is part of it."""
    if reading + pyramids + copying < 60:
        return ""
    parts = ["the reading took {}".format(span(reading))]
    if indices:
        parts[0] += " ({} calculated as the imagery is read)".format(
            "{} is".format(indices[0]) if len(indices) == 1 else "{} are".format(" and ".join(indices)))
    if pyramids >= 1:
        parts.append("the pyramids {}".format(span(pyramids)))
    if copying >= 1:
        parts.append("the copying into the geodatabase {}".format(span(copying)))
    return "Of this run's time, {}.".format(
        parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1])


def seconds_for(plan, n_images, service, own=None):
    """About how long the reading takes: the cells of the imagery that are read (``cells_read``) at the
    source's pace, and the opening of each image (or, for a service that sends tiles, its catalog's answer)."""
    tiles = hasattr(service, "read_tile")
    extra = 12.0 if tiles else 2.0 + 0.8 * n_images
    return max(5.0, cells_read(plan, None if tiles else own) / float(service.rate) + extra)


# ---------------------------------------------------------------------------
#  reading: each image on the plan's cells, laid over the others
# ---------------------------------------------------------------------------
def _box_in(box, epsg_from, epsg_to):
    """The rectangle (in the zone ``epsg_to``) that holds a rectangle of the zone ``epsg_from``."""
    if int(epsg_from) == int(epsg_to):
        return box
    from osgeo import osr

    a, b = osr.SpatialReference(), osr.SpatialReference()
    a.ImportFromEPSG(int(epsg_from))
    b.ImportFromEPSG(int(epsg_to))
    a.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    b.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    ct = osr.CoordinateTransformation(a, b)
    x0, y0, x1, y1 = box
    xs, ys = [], []
    for i in range(21):
        t = i / 20.0
        for x, y in ((x0 + t * (x1 - x0), y0), (x0 + t * (x1 - x0), y1), (x0, y0 + t * (y1 - y0)),
                     (x1, y0 + t * (y1 - y0))):
            px, py = ct.TransformPoint(x, y)[:2]
            xs.append(px)
            ys.append(py)
    return (min(xs), min(ys), max(xs), max(ys))


class _Reading(object):
    """Open while imagery is read from another computer through GDAL.

    GDAL prints what it has to say to the standard error stream, and what it says of a request it tries
    again is the request's whole address, token and all ("HTTP error code: 500 - https://...?sv=...&sig=...
    Retrying", the reader of 3 December 2026). Nothing is printed while this is open. A failure still
    raises, and the engine takes the token out of what was raised before anyone sees it.

    GDAL also waits as long as it is told to for a connection that says nothing, and in ArcGIS Pro's Python
    that is 15 minutes (GDAL_HTTP_TIMEOUT reads 900 in Pro 3.8.1), during which Cancel is not looked at.
    While this is open a connection is given 20 seconds to be made, and one that brings under 1,000 bytes
    a second for 30 seconds is given up: the read fails, and the engine looks at Cancel and tries again."""
    LIMITS = (("GDAL_HTTP_CONNECTTIMEOUT", "20"), ("GDAL_HTTP_LOW_SPEED_TIME", "30"),
              ("GDAL_HTTP_LOW_SPEED_LIMIT", "1000"))

    def __enter__(self):
        gdal = _gdal()
        self._kept = [(k, gdal.GetConfigOption(k)) for k, _v in self.LIMITS]
        for k, v in self.LIMITS:
            gdal.SetConfigOption(k, v)
        gdal.PushErrorHandler("CPLQuietErrorHandler")
        return self

    def __exit__(self, *_exc):
        gdal = _gdal()
        gdal.PopErrorHandler()
        for k, v in self._kept:
            gdal.SetConfigOption(k, v)
        return False


class _View(object):
    """One image, opened, and where its cells lie on the plan."""
    __slots__ = ("src", "ds", "direct", "dc", "dr", "w", "h", "masked", "how")


class Mosaic(object):
    """The images of a run, read a strip of the plan's rows at a time and laid over one another: the later
    image over the earlier, and an image of the plan's own UTM zone over one that had to be reprojected.

    How an image's cells reach the plan's cells (``methods`` says which were used):

      own       its cells ARE the plan's cells: its values are copied;
      moved     its cells are of the plan's size but lie a part of a cell off the plan's (the images of one
                year do not always share one grid): its values are copied, each to the nearest cell, which
                moves them by at most half a cell (``shift`` is the largest move, in cells);
      average   the plan's cells are larger: each is the mean of the image's OWN cells it covers, every one
                of them read, each weighted by the share of it that lies under the cell (``_mean``);
      bilinear  the plan's cells are smaller, or the image is of another UTM zone: interpolated.

    Nothing in a file is taken to mean "no imagery" but a mask of the file's own: a fourth band is the
    near infrared band whatever the file calls it, and a value is a value."""

    def __init__(self, service, images, plan):
        self.service, self.plan = service, plan
        self.rows, self.methods, self.shift, self._views = {}, {}, 0.0, {}
        self.used, self.shifts, self._pending = set(), {}, []    # the images that gave cells (see ``settle``)
        self.images = []
        for im in sorted(images, key=lambda i: (i.epsg == plan.epsg, i.day, i.id)):
            win = self._window(im, 2)
            if win is not None:
                self.rows[im.id] = (win[1], win[1] + win[3])
                self.images.append(im)

    def _window(self, im, pad=0):
        """The plan's cells that the image's rectangle (as the catalog gives it) lies on: (column, row,
        columns, rows), or None when it lies on none."""
        p = self.plan
        x0, y0, x1, y1 = _box_in(im.box, im.epsg, p.epsg)
        c0 = max(0, int(math.floor((x0 - p.x0) / p.cell + 1e-6)) - pad)
        c1 = min(p.cols, int(math.ceil((x1 - p.x0) / p.cell - 1e-6)) + pad)
        r0 = max(0, int(math.floor((p.y1 - y1) / p.cell + 1e-6)) - pad)
        r1 = min(p.rows, int(math.ceil((p.y1 - y0) / p.cell - 1e-6)) + pad)
        if c1 <= c0 or r1 <= r0:
            return None
        return (c0, r0, c1 - c0, r1 - r0)

    def _view(self, im):
        v = self._views.get(im.id)
        if v is not None:
            return v
        gdal = _gdal()
        p = self.plan
        src = gdal.Open(self.service.path(im))
        if src.RasterCount < 4:
            raise NaipError("The image {} has {} band{}, and so no near infrared band. This tool reads NAIP's "
                            "four-band imagery: choose another year.".format(
                                im.id, src.RasterCount, "" if src.RasterCount == 1 else "s"))
        gt = src.GetGeoTransform()
        code = None
        try:
            code = src.GetSpatialRef().GetAuthorityCode(None)
        except Exception:                                    # noqa: BLE001
            pass
        zone = int(code) if code and str(code).isdigit() else im.epsg
        v = _View()
        v.src = src
        if (zone == p.epsg and gt[2] == 0 and gt[4] == 0 and abs(gt[1] - p.cell) <= 1e-6 * p.cell
                and abs(-gt[5] - p.cell) <= 1e-6 * p.cell):
            fx, fy = (gt[0] - p.x0) / p.cell, (p.y1 - gt[3]) / p.cell
            v.dc, v.dr = int(round(fx)), int(round(fy))
            off = max(abs(fx - v.dc), abs(fy - v.dr))
            v.direct, v.ds, v.w, v.h = True, src, src.RasterXSize, src.RasterYSize
            v.masked = src.GetRasterBand(1).GetMaskFlags() == gdal.GMF_PER_DATASET
            v.how = "own" if off <= 1e-3 else "moved"
            self.shift = max(self.shift, off if v.how == "moved" else 0.0)
            self.shifts[im.id] = off if v.how == "moved" else 0.0
        else:
            win = self._window(im) or (0, 0, 0, 0)
            c0, r0, nc, nr = win
            v.direct, v.masked, v.dc, v.dr, v.w, v.h = False, False, c0, r0, nc, nr
            v.how = "average" if is_mean(p.cell, abs(gt[1])) else "bilinear"
            v.ds = None
            if nc > 0 and nr > 0 and v.how == "average":
                v.ds = src                                   # read a strip at a time by _mean
            elif nc > 0 and nr > 0:
                v.ds = gdal.Warp("", src, options=gdal.WarpOptions(
                    format="VRT", dstSRS="EPSG:{}".format(p.epsg), width=nc, height=nr,
                    outputBounds=(p.x0 + c0 * p.cell, p.y1 - (r0 + nr) * p.cell, p.x0 + (c0 + nc) * p.cell,
                                  p.y1 - r0 * p.cell),
                    resampleAlg=v.how, srcBands=[1, 2, 3, 4], srcAlpha=False, srcNodata="None", dstAlpha=True))
                if v.ds is None or v.ds.RasterCount < 5:
                    raise NaipError("The image {} could not be brought to the output's cells.".format(im.id))
        self.methods[im.id] = v.how
        self._views[im.id] = v
        return v

    def _mean(self, v, c0, r0, nc, nr):
        """The means of an image's own cells on ``nc`` by ``nr`` cells of the plan from column ``c0`` and
        row ``r0``: (values (4, nr, nc), the cells with imagery, the cells that lie WHOLLY on the image).

        The image's own cells are read, all of them (``overviewLevel="NONE"``). Left to itself GDAL reads
        the reduced copies kept inside the file, and those are no means: at 5 m from 0.6 m the cells came
        out 4.5 of 255 from the true mean on average and 51 at the most, NDVI 0.024 on average (a 2025 image
        near Flagstaff, measured 3 December 2026; Jeff's decision B of that day: the original cells are what
        is read). Read this way the values are the true means, each of the image's cells weighted by the
        share of it under the cell, to within the rounding to a whole number (compared with means worked
        out apart from GDAL, cells of 0.9 to 30 m from 0.6 m, corners on and off the image's grid).

        A cell that lies only partly on the image comes back with the mean of that part alone, marked as
        imagery like any other. So one more cell is asked for on every side, and a cell counts as lying
        wholly on the image when it and its eight neighbors all hold imagery: where part of a cell is off
        the image, the neighbor on that side holds none. ``_read`` keeps a part-cell only where no image
        gives the whole cell. GDAL cuts the read into pieces that fit ``MEAN_MB`` of memory."""
        gdal = _gdal()
        p = self.plan
        x0, y1 = p.x0 + (c0 - 1) * p.cell, p.y1 - (r0 - 1) * p.cell
        ds = gdal.Warp("", v.src, options=gdal.WarpOptions(
            format="MEM", dstSRS="EPSG:{}".format(p.epsg), width=nc + 2, height=nr + 2,
            outputBounds=(x0, y1 - (nr + 2) * p.cell, x0 + (nc + 2) * p.cell, y1),
            resampleAlg="average", overviewLevel="NONE", warpMemoryLimit=MEAN_MB,
            srcBands=[1, 2, 3, 4], srcAlpha=False, srcNodata="None", dstAlpha=True))
        a = None if ds is None else ds.ReadAsArray()
        ds = None
        if a is None or a.ndim != 3 or a.shape[0] < 5:
            return None, None, None
        has = a[4] > 0
        whole = np.ones((nr, nc), dtype=bool)
        for dy in range(3):
            for dx in range(3):
                whole &= has[dy:dy + nr, dx:dx + nc]
        return a[:4, 1:-1, 1:-1], has[1:-1, 1:-1], whole

    def read(self, row0, nrows):
        """(values uint8 (4, nrows, columns), cells with imagery bool (nrows, columns)) for rows ``row0`` on."""
        with _Reading():
            return self._read(row0, nrows)

    def _read(self, row0, nrows):
        if self.service.renewed():
            self.close()                                     # the paths hold the old token: open again
        p = self.plan
        out = np.zeros((4, nrows, p.cols), dtype=np.uint8)
        valid = np.zeros((nrows, p.cols), dtype=bool)
        whole = None                                         # where means are laid: the cells that hold a whole cell's
        # which image gave each cell (its place in self.images), kept only while an image on these rows is
        # not yet known to have given cells: the later image lies over the earlier, so that an image was
        # read says nothing of whether any cell of it is in the output
        here = [k for k, im in enumerate(self.images)
                if not (self.rows[im.id][1] <= row0 or self.rows[im.id][0] >= row0 + nrows)]
        owner = None
        if any(self.images[k].id not in self.used for k in here):
            owner = np.full((nrows, p.cols), -1, dtype=np.int16 if len(self.images) < 32000 else np.int32)
        wrote = set()
        for k, im in enumerate(self.images):
            first, end = self.rows[im.id]
            if end <= row0 or first >= row0 + nrows:
                continue
            v = self._view(im)
            c0, c1 = max(v.dc, 0), min(v.dc + v.w, p.cols)
            r0, r1 = max(v.dr, row0), min(v.dr + v.h, row0 + nrows)
            if v.ds is None or c1 <= c0 or r1 <= r0:
                continue
            where = (c0 - v.dc, r0 - v.dr, c1 - c0, r1 - r0)
            rows, cols = slice(r0 - row0, r1 - row0), slice(c0, c1)
            full = None
            if v.direct:
                a = v.ds.ReadAsArray(*where, band_list=[1, 2, 3, 4])
                m = (v.ds.GetRasterBand(1).GetMaskBand().ReadAsArray(*where) > 0) if v.masked else None
            elif v.how == "average":
                a, m, full = self._mean(v, c0, r0, c1 - c0, r1 - r0)
            else:
                a = v.ds.ReadAsArray(*where)
                m = None if a is None else a[4] > 0
            if a is None:
                raise RuntimeError("no cells came from the image {}".format(im.id))
            if full is not None:
                # the later image over the earlier, but a cell that lies only partly on an image (the mean
                # of that part alone) never over a cell that another image gave whole
                if whole is None:
                    whole = valid.copy()
                known = whole[rows, cols]
                take = full | (m & ~known)
                if take.any():
                    part = out[:, rows, cols]
                    part[:, take] = a[:, take]
                    valid[rows, cols] |= take
                    if owner is not None:
                        owner[rows, cols][take] = k
                        wrote.add(k)
                known |= full
                continue
            if whole is not None:
                whole[rows, cols] |= True if m is None else m
            if m is None:
                out[:, rows, cols] = a[:4]
                valid[rows, cols] = True
                if owner is not None:
                    owner[rows, cols] = k
                    wrote.add(k)
            elif m.any():
                part = out[:, rows, cols]
                part[:, m] = a[:4][:, m]
                valid[rows, cols] |= m
                if owner is not None:
                    owner[rows, cols][m] = k
                    wrote.add(k)
        for im in self.images:                               # an image wholly above the next strip is done with
            if self.rows[im.id][1] <= row0 + nrows:
                self._views.pop(im.id, None)
        if owner is not None:
            self._pending.append((row0, owner, wrote))
        return out, valid

    def settle(self, row0, valid):
        """Notes which images gave cells to the rows read since the last call. ``valid`` holds the cells of
        the rows from ``row0`` on that the output keeps (those with imagery, inside the study area's
        polygons). ``build`` calls it for every strip, after the cut to the polygons.

        The days and the names a run reports were those of every image the catalog listed for the study
        area's rectangle, also of images that lay beside the polygons or wholly under a later image
        (independent review, 2026-12-25)."""
        for r0, owner, wrote in self._pending:
            lo = r0 - row0
            sub = valid[lo:lo + owner.shape[0]] if 0 <= lo and lo + owner.shape[0] <= valid.shape[0] else None
            for k in wrote:
                if self.images[k].id in self.used:
                    continue
                if sub is None or bool(((owner == k) & sub).any()):
                    self.used.add(self.images[k].id)
        self._pending = []

    def gave(self):
        """The images that gave cells, in the order they were laid; all of them when none is known."""
        got = [im for im in self.images if im.id in self.used]
        return got or list(self.images)

    def close(self):
        self._views = {}


# ---------------------------------------------------------------------------
#  writing
# ---------------------------------------------------------------------------
def _wkt(epsg):
    from osgeo import osr

    sr = osr.SpatialReference()
    sr.ImportFromEPSG(int(epsg))
    return sr.ExportToWkt()


# The GeoTIFFs are compressed with DEFLATE and a predictor: differences along the row for the 8-bit bands,
# the floating-point predictor for the indices. Both are lossless. LZW, used at first, made some NAIP rasters
# LARGER than they are uncompressed. Measured on 3 December 2026 on this engine's own outputs, the size of
# the file against cells x 4 bytes: a scene at 2.5 m 81% with LZW and 69% with DEFLATE; ground at 0.3 m 95%
# and 78%; rippled water at 0.3 m 113% and 90%; NDVI rasters 96% and 108% with LZW, 82% and 88% with DEFLATE.
# ArcGIS Pro reads them, mask and all (the suite reads every output through arcpy).
def _create_image(path, plan):
    gdal = _gdal()
    before = gdal.GetConfigOption("GDAL_TIFF_INTERNAL_MASK")
    gdal.SetConfigOption("GDAL_TIFF_INTERNAL_MASK", "YES")
    try:
        ds = gdal.GetDriverByName("GTiff").Create(
            path, plan.cols, plan.rows, 4, gdal.GDT_Byte,
            options=["TILED=YES", "BLOCKXSIZE=512", "BLOCKYSIZE=512", "COMPRESS=DEFLATE", "PREDICTOR=2",
                     "INTERLEAVE=PIXEL", "PHOTOMETRIC=RGB", "ALPHA=NO", "BIGTIFF=IF_SAFER"])
        ds.SetGeoTransform(plan.transform)
        ds.SetProjection(_wkt(plan.epsg))
        ds.CreateMaskBand(gdal.GMF_PER_DATASET)
        for i, name in enumerate(BANDS):
            ds.GetRasterBand(i + 1).SetDescription(name)
    finally:
        gdal.SetConfigOption("GDAL_TIFF_INTERNAL_MASK", before)
    return ds


def _create_index(path, plan):
    gdal = _gdal()
    ds = gdal.GetDriverByName("GTiff").Create(
        path, plan.cols, plan.rows, 1, gdal.GDT_Float32,
        options=["TILED=YES", "BLOCKXSIZE=512", "BLOCKYSIZE=512", "COMPRESS=DEFLATE", "PREDICTOR=3",
                 "BIGTIFF=IF_SAFER"])
    ds.SetGeoTransform(plan.transform)
    ds.SetProjection(_wkt(plan.epsg))
    ds.GetRasterBand(1).SetNoDataValue(NODATA_INDEX)
    return ds


class _ByteStats(object):
    """Exact statistics of an 8-bit band from a count of each value."""

    def __init__(self):
        self.counts = np.zeros(256, dtype=np.int64)

    def add(self, values):
        if values.size:
            self.counts += np.bincount(values.ravel(), minlength=256)

    def write(self, band):
        n = int(self.counts.sum())
        if n == 0:
            return None
        v = np.arange(256, dtype=np.float64)
        mean = float((self.counts * v).sum() / n)
        std = float(math.sqrt(max((self.counts * v * v).sum() / n - mean * mean, 0.0)))
        used = np.nonzero(self.counts)[0]
        band.SetStatistics(float(used[0]), float(used[-1]), mean, std)
        band.SetDefaultHistogram(-0.5, 255.5, [int(c) for c in self.counts])
        return {"min": int(used[0]), "max": int(used[-1]), "mean": mean, "std": std, "count": n}


class _IndexStats(object):
    """Statistics of an index, which lies between -1 and 1, and its histogram on that span."""

    def __init__(self):
        self.n, self.sum, self.sumsq = 0, 0.0, 0.0
        self.min, self.max = np.inf, -np.inf
        self.counts = np.zeros(256, dtype=np.int64)

    def add(self, values):
        if values.size == 0:
            return
        v = values.astype(np.float64, copy=False)
        self.n += int(v.size)
        self.sum += float(v.sum())
        self.sumsq += float(np.square(v).sum())
        self.min, self.max = min(self.min, float(v.min())), max(self.max, float(v.max()))
        self.counts += np.histogram(v, bins=256, range=(-1.0, 1.0))[0]

    def write(self, band):
        if self.n == 0:
            return None
        mean = self.sum / self.n
        std = float(math.sqrt(max(self.sumsq / self.n - mean * mean, 0.0)))
        band.SetStatistics(float(self.min), float(self.max), float(mean), std)
        band.SetDefaultHistogram(-1.0, 1.0, [int(c) for c in self.counts])
        return {"min": self.min, "max": self.max, "mean": mean, "std": std, "count": self.n}


def _index(a, b, valid):
    """(a - b) / (a + b) as float32, NODATA_INDEX where not valid or where a + b is 0. Returns the array and
    the cells that hold a value."""
    fa, fb = a.astype(np.float32), b.astype(np.float32)
    total = fa + fb
    ok = valid & (total > 0)
    out = np.full(a.shape, np.float32(NODATA_INDEX), dtype=np.float32)
    np.divide(fa - fb, total, out=out, where=ok)
    return out, ok


def buffer_pieces(margin, cell):
    """The straight pieces to a quarter circle, for the round corners of a distance around polygons: as many
    as keep the pieces within a quarter of a cell of the true line (12 at the least, ``BUFFER_MOST`` at the
    most). With 12 pieces whatever the distance, as it was until 2026-12-25, the line fell short of the
    distance by 0.21 per cent of it at the middle of a piece: with 300 m around a square and cells of 0.6 m,
    2,268 cells within the distance were left out, the farthest 0.63 m inside the line (independent
    review)."""
    try:
        sag = 0.25 * float(cell) / float(margin)
    except (TypeError, ValueError, ZeroDivisionError):
        return 12
    if not 0.0 < sag < 1.0:
        return 12
    return int(min(BUFFER_MOST, max(12, math.ceil(math.pi / (4.0 * math.acos(1.0 - sag))))))


class _Clip(object):
    """The study area's polygons, burned into a strip of cells at a time (a cell is inside when its CENTER
    is)."""

    def __init__(self, wkbs, plan, margin=0.0):
        from osgeo import ogr, osr

        self.plan = plan
        sr = osr.SpatialReference()
        sr.ImportFromEPSG(plan.epsg)
        gdal = _gdal()
        try:
            self._src = gdal.GetDriverByName("MEM").Create("", 0, 0, 0, gdal.GDT_Unknown)
            self._layer = self._src.CreateLayer("area", sr, ogr.wkbUnknown)
        except (RuntimeError, AttributeError):               # GDAL before 3.11
            self._src = ogr.GetDriverByName("Memory").CreateDataSource("naip_clip")
            self._layer = self._src.CreateLayer("area", sr, ogr.wkbUnknown)
        defn = self._layer.GetLayerDefn()
        n = 0
        for wkb in wkbs:
            g = ogr.CreateGeometryFromWkb(bytes(wkb))
            if g is None or g.IsEmpty():
                continue
            if margin and margin > 0:
                g = g.Buffer(float(margin), buffer_pieces(margin, plan.cell))
            f = ogr.Feature(defn)
            f.SetGeometry(g)
            self._layer.CreateFeature(f)
            n += 1
        if n == 0:
            raise NaipError("The study area has no polygons to cut the imagery to.")

    def inside(self, row0, nrows):
        gdal = _gdal()
        p = self.plan
        mem = gdal.GetDriverByName("MEM").Create("", p.cols, nrows, 1, gdal.GDT_Byte)
        mem.SetGeoTransform((p.x0, p.cell, 0.0, p.y1 - row0 * p.cell, 0.0, -p.cell))
        mem.SetProjection(_wkt(p.epsg))
        gdal.RasterizeLayer(mem, [1], self._layer, burn_values=[1])
        a = mem.GetRasterBand(1).ReadAsArray() > 0
        mem = None
        return a


def strip_rows(plan, tile=None):
    if tile:
        return int(tile)
    rows = int(STRIP_CELLS // max(plan.cols, 1))
    return max(256, min(plan.rows, (rows // 512) * 512 or 256))


def mean_rows(plan, images):
    """Where the cells written are means of the imagery's own cells: the rows of the plan to read at a time,
    as many as take about ``MEAN_CELLS`` cells of the imagery (one row at the least). None where the cells
    are not means. A strip is still what is WRITTEN at a time (whole blocks of the GeoTIFF); but a strip of
    means read in one piece could be minutes of reading without a look at Cancel or a word of progress."""
    own = min([im.gsd for im in images or () if getattr(im, "gsd", None)] or [plan.cell])
    if not is_mean(plan.cell, own):
        return None
    return max(1, int(MEAN_CELLS // max(plan.cols * (plan.cell / own) ** 2, 1.0)))


def build(image_path, plan, service, images=None, clip_wkbs=None, margin=0.0, ndvi_path=None, ndwi_path=None,
          step=None, cancelled=None, pace=None):
    """Reads the imagery of ``plan`` from ``service`` and writes the GeoTIFF ``image_path`` (four bands and
    a mask), and the indices when their paths are given. Every path must be new: nothing is replaced here.
    A run that fails or is cancelled removes what it wrote. Returns a dict of what was written."""
    gdal = _gdal()
    if plan.cols < 1 or plan.rows < 1:
        raise NaipError("The study area holds no cells.")
    tiles = hasattr(service, "read_tile")
    if not tiles and not images:
        raise NaipError("There are no images to read.")
    clip = _Clip(clip_wkbs, plan, margin) if clip_wkbs else None
    layers = None if tiles else Mosaic(service, images, plan)
    made = []
    out = idx = wdx = None
    try:
        out = _create_image(image_path, plan)
        made.append(image_path)
        if ndvi_path:
            idx = _create_index(ndvi_path, plan)
            made.append(ndvi_path)
        if ndwi_path:
            wdx = _create_index(ndwi_path, plan)
            made.append(ndwi_path)
        mask = out.GetRasterBand(1).GetMaskBand()
        band_stats = [_ByteStats() for _ in range(4)]
        ndvi_stats, ndwi_stats = _IndexStats(), _IndexStats()
        per = strip_rows(plan, service.tile if tiles else None)
        n_strips = int(math.ceil(plan.rows / float(per)))
        part = None if tiles else mean_rows(plan, images)
        wanted = with_imagery = 0
        began = time.time()

        def tick(rows_done):                                 # progress by rows, where a strip is many reads
            if step is not None:
                spent = time.time() - began
                left = spent / max(rows_done, 1) * (plan.rows - rows_done)
                step(rows_done, plan.rows, "Reading the imagery: {} of {} rows{}".format(
                    n0(rows_done), n0(plan.rows),
                    "" if rows_done >= plan.rows or spent < 10 else ", about {} left".format(span(left))))
        for s in range(n_strips):
            if cancelled is not None and cancelled():
                raise Cancelled()
            row0 = s * per
            nrows = min(per, plan.rows - row0)
            inside = clip.inside(row0, nrows) if clip is not None else None
            if inside is not None and not inside.any():
                values = np.zeros((4, nrows, plan.cols), dtype=np.uint8)
                valid = np.zeros((nrows, plan.cols), dtype=bool)
            elif tiles:
                values, valid = _read_tiles(service, plan, row0, nrows, inside, cancelled)
            elif part:
                values, valid = _read_parts(layers, row0, nrows, part, inside, service, cancelled, tick)
            else:
                values, valid = _read_layers(layers, row0, nrows, service, cancelled)
            n_in = int(inside.sum()) if inside is not None else nrows * plan.cols
            if inside is not None:
                valid &= inside
            if layers is not None:
                layers.settle(row0, valid)
            wanted += n_in
            with_imagery += int(valid.sum())
            if not valid.all():
                values[:, ~valid] = 0
            out.WriteArray(values, 0, row0)
            mask.WriteArray(valid.astype(np.uint8) * 255, 0, row0)
            for i in range(4):
                band_stats[i].add(values[i][valid])
            if idx is not None:
                a, ok = _index(values[3], values[0], valid)
                idx.GetRasterBand(1).WriteArray(a, 0, row0)
                ndvi_stats.add(a[ok])
            if wdx is not None:
                a, ok = _index(values[1], values[3], valid)
                wdx.GetRasterBand(1).WriteArray(a, 0, row0)
                ndwi_stats.add(a[ok])
            values = valid = inside = None
            if part:
                tick(row0 + nrows)
            elif step is not None:
                done = s + 1
                left = (time.time() - began) / done * (n_strips - done)
                step(done, n_strips, "Reading the imagery: {} of {} strips{}".format(
                    n0(done), n0(n_strips), "" if done == n_strips or done < 2 else ", about {} left".format(span(left))))
        seconds = time.time() - began
        stats = [band_stats[i].write(out.GetRasterBand(i + 1)) for i in range(4)]
        ndvi_result = ndvi_stats.write(idx.GetRasterBand(1)) if idx is not None else None
        ndwi_result = ndwi_stats.write(wdx.GetRasterBand(1)) if wdx is not None else None
        out.FlushCache()
        out = mask = None
        if idx is not None:
            idx.FlushCache()
            idx = None
        if wdx is not None:
            wdx.FlushCache()
            wdx = None
        if pace is not None and with_imagery:
            pace(plan.cells / max(seconds, 0.001))
        return {"image": image_path, "ndvi": ndvi_path, "ndwi": ndwi_path, "cols": plan.cols, "rows": plan.rows,
                "cell": plan.cell, "epsg": plan.epsg, "wanted": wanted, "with_imagery": with_imagery,
                "stats": stats, "ndvi_stats": ndvi_result, "ndwi_stats": ndwi_result, "seconds": seconds,
                # of the images that gave cells: how their cells reached the output's, and the largest move.
                # A source that sends tiles is asked for the nearest cell of the imagery, and that is all that
                # is known of its cells ("own" was written here until 2026-12-25, with nothing checked).
                "methods": (sorted({layers.methods[im.id] for im in layers.gave() if im.id in layers.methods})
                            or sorted(set(layers.methods.values()))) if layers is not None else ["nearest"],
                "shift": (max([layers.shifts.get(im.id, 0.0) for im in layers.gave()] or [0.0]) * plan.cell)
                if layers is not None else 0.0,
                "used": [im.id for im in layers.gave()] if layers is not None and layers.used else None}
    except BaseException as e:
        out = mask = idx = wdx = None
        # A write that GDAL refuses (a full disk) raises from inside GDAL's own functions, and the frames of
        # the traceback then hold the open files: Windows deletes no file that is open, and the part
        # written stayed behind (the reader of 3 December 2026). The frames are emptied first.
        try:
            traceback.clear_frames(e.__traceback__)
        except Exception:                                    # noqa: BLE001
            pass
        gc.collect()
        for path in made:
            remove_tiff(path)
        raise
    finally:
        if layers is not None:
            layers.close()


def _forget_failed_opens():
    """GDAL remembers an address that failed to open, and answers the next open of it from that memory with
    no request to the server. So the tool's second and third tries asked nobody (a first answer of 403 or 404:
    the server was asked once, and the run failed after its own waits), and a later run in the same session
    failed with no request at all, until the token and with it the address changed (independent review,
    2026-12-25). What GDAL remembers of the web is dropped after every read that failed. Never raises."""
    try:
        _gdal().VSICurlClearCache()
    except Exception:                                        # noqa: BLE001
        pass


def _read_layers(layers, row0, nrows, service, cancelled):
    last = None
    for attempt in range(3):
        if cancelled is not None and cancelled():
            raise Cancelled()
        try:
            return layers.read(row0, nrows)
        except RuntimeError as e:                            # a read that broke off: open again and try once more
            last = service.scrub(e)
            layers.close()
            _forget_failed_opens()
            if "response code: 429" in str(last).lower():    # the store has said no: it is not asked again
                raise NaipError(limit_words(service.words))
            if attempt < 2:                                  # no wait after the last try
                _pause(2.0 * (attempt + 1), cancelled)
                again = getattr(service, "refresh", None)    # the token may have run out
                if again is not None:
                    again()
    raise NaipError("Reading the imagery from {} broke off three times at the same place ({}). Check the "
                    "internet connection, or try again in a few minutes.".format(
                        service.words, " ".join(str(last).split())[:300]))


def _read_parts(layers, row0, nrows, part, inside, service, cancelled, tick=None):
    """A strip whose cells are means, read ``part`` rows at a time (``mean_rows``). Rows that lie wholly
    outside the study area's polygons are not read."""
    values = np.zeros((4, nrows, layers.plan.cols), dtype=np.uint8)
    valid = np.zeros((nrows, layers.plan.cols), dtype=bool)
    for r in range(0, nrows, part):
        n = min(part, nrows - r)
        if inside is None or inside[r:r + n].any():
            values[:, r:r + n], valid[r:r + n] = _read_layers(layers, row0 + r, n, service, cancelled)
        elif cancelled is not None and cancelled():
            raise Cancelled()
        if tick is not None and r + n < nrows:
            tick(row0 + r + n)
    return values, valid


def _read_tiles(service, plan, row0, nrows, inside, cancelled):
    values = np.zeros((4, nrows, plan.cols), dtype=np.uint8)
    t = int(service.tile)
    for c0 in range(0, plan.cols, t):
        nc = min(t, plan.cols - c0)
        if inside is not None and not inside[:, c0:c0 + nc].any():
            continue
        if cancelled is not None and cancelled():
            raise Cancelled()
        values[:, :, c0:c0 + nc] = service.read_tile(
            plan.epsg, plan.x0 + c0 * plan.cell, plan.y1 - row0 * plan.cell, nc, nrows, plan.cell, cancelled)
    # the service marks nothing as empty: a cell of 0 in all four bands is taken to have no imagery
    return values, values.max(axis=0) > 0


def remove_tiff(path):
    """Removes a GeoTIFF this run wrote, and the files GDAL keeps beside it. Never raises."""
    for p in (path, path + ".aux.xml", path + ".msk", path + ".ovr"):
        try:
            if p and os.path.isfile(p):
                os.remove(p)
        except OSError:
            pass


# ---------------------------------------------------------------------------
#  the study area (arcpy from here on)
# ---------------------------------------------------------------------------
def _box_polygon(extent, sr):
    import arcpy

    return arcpy.Polygon(arcpy.Array([
        arcpy.Point(extent.XMin, extent.YMin), arcpy.Point(extent.XMin, extent.YMax),
        arcpy.Point(extent.XMax, extent.YMax), arcpy.Point(extent.XMax, extent.YMin),
        arcpy.Point(extent.XMin, extent.YMin)]), sr)


def study_area(layer=None, extent=None, most=None):
    """The study area's shapes, each with its coordinate system: the features of a layer (its selection and
    definition query are honored) or a rectangle. Returns (shapes, all of them polygons?). With ``most``,
    a layer of more features than that is taken as its rectangle (for the dialog, which must be quick)."""
    import arcpy

    geoms = []
    if layer is not None:
        if most is not None:
            try:
                if int(arcpy.management.GetCount(layer)[0]) > most:
                    d = arcpy.Describe(layer)
                    return [_box_polygon(d.extent, d.spatialReference)], False
            except Exception:                                # noqa: BLE001
                pass
        with arcpy.da.SearchCursor(layer, ["SHAPE@"]) as cur:
            for (g,) in cur:
                if g is not None and g.pointCount > 0:
                    geoms.append(g)
        if not geoms:
            raise NaipError("The study area has no features to use.")
        sr = geoms[0].spatialReference
        if sr is None or getattr(sr, "name", "") in ("", "Unknown"):
            raise NaipError("The study area has no coordinate system, so the tool cannot tell where it is. Give "
                            "the layer its coordinate system (the Define Projection tool) and run the tool again.")
        return geoms, all(g.type == "polygon" for g in geoms)
    if extent is not None:
        sr = getattr(extent, "spatialReference", None)
        if sr is None or getattr(sr, "name", "") in ("", "Unknown"):
            if not (-180 <= extent.XMin <= 180 and -180 <= extent.XMax <= 180
                    and -90 <= extent.YMin <= 90 and -90 <= extent.YMax <= 90):
                raise NaipError("The rectangle has no coordinate system and its numbers are not degrees of "
                                "longitude and latitude.")
            sr = arcpy.SpatialReference(4269)
        return [_box_polygon(extent, sr)], False
    raise NaipError("Give a study area: a layer, or a rectangle.")


def _straightened(g, step=None):
    """``g`` with its true curves replaced by straight pieces, and with vertices added along long straight
    edges so that they stay in place when the shape is projected.

    ``step``, in the shape's own units, is the size of the cells the shape will be burned into. A curve is
    then followed with pieces of that length, which wildlife_geom keeps within a twentieth of it of the
    curve. Pieces of 1/500 of the shape's extent, used for every shape before, left a buffer circle of 5 km
    up to 0.99 m inside its curve: three cells of 0.3 m (the reader of 3 December 2026). The floor of
    1/100,000 of the shape's length keeps a shape that has long straight sides besides its curves from
    being cut into millions of pieces."""
    try:
        if g.type in ("polygon", "polyline"):
            ext = g.extent
            size = max(ext.width, ext.height) / 500.0
            curved = bool(getattr(g, "hasCurves", False))
            if curved and step and step > 0:
                size = min(size, max(float(step), g.length / 100000.0))
            # EVERY projected shape, whatever its number of vertices. Until 2026-12-25 one with 400 vertices or more was
            # taken to have short sides and left as it was: a polygon 400 km wide in UTM with 603 vertices and one
            # straight north side lost a strip of 0.007 degrees along that side (independent review).
            if size > 0:
                import wildlife_geom as _wg
                return _wg.densify_curves(g, size)
    except Exception:                                        # noqa: BLE001
        pass
    return g


def _own_units(sr, meters):
    """``meters`` in the units of the coordinate system ``sr``: degrees for latitude and longitude."""
    try:
        if sr.type == "Geographic":
            return meters / 111320.0
        if sr.type == "Projected" and sr.metersPerUnit:
            return meters / float(sr.metersPerUnit)
    except Exception:                                        # noqa: BLE001
        pass
    return meters


def _projected(geoms, epsg, cell=None):
    """The shapes in the coordinate system ``epsg``. ``cell``, in meters, is the size of the cells the
    shapes will be burned into: their curves are then followed closer than a cell (see ``_straightened``)."""
    import arcpy
    import clip_tools

    target = arcpy.SpatialReference(int(epsg))
    out = []
    for g in geoms:
        g = _straightened(g, _own_units(g.spatialReference, float(cell)) if cell else None)
        sr = g.spatialReference
        if sr is not None and getattr(sr, "name", "") not in ("", "Unknown") and sr.factoryCode != int(epsg):
            g = clip_tools.project_geometry(g, target)
        if g is not None and g.pointCount > 0:
            out.append(g)
    if not out:
        raise NaipError("The study area has no features to use.")
    return out


def box_of(geoms):
    """(xmin, ymin, xmax, ymax) of shapes that share a coordinate system."""
    xs, ys = [], []
    for g in geoms:
        e = g.extent
        xs += [e.XMin, e.XMax]
        ys += [e.YMin, e.YMax]
    return (min(xs), min(ys), max(xs), max(ys))


def lonlat_box(geoms, margin_m=0.0):
    """The rectangle of the study area on NAD 83, in degrees, widened by ``margin_m`` meters."""
    west, south, east, north = box_of(_projected(geoms, 4269))
    if margin_m and margin_m > 0:
        dy = margin_m / 111320.0
        # at the edge nearest a pole, where a degree of longitude is shortest: at the middle latitude the
        # margin fell short along that edge (tracker entry 86)
        dx = margin_m / (111320.0 * max(0.05, math.cos(math.radians(max(abs(south), abs(north))))))
        west, south, east, north = west - dx, south - dy, east + dx, north + dy
    if not (-180 <= west <= 180 and -90 <= south <= 90 and -180 <= east <= 180 and -90 <= north <= 90):
        raise NaipError("The study area could not be placed on the Earth: check its coordinate system.")
    return (west, south, east, north)


def lonlat_of_rectangle(box_m, epsg, pad=2e-5):
    """The rectangle in degrees on NAD 83 that holds the rectangle ``box_m`` (xmin, ymin, xmax, ymax) of the
    projected coordinate system ``epsg``. Its outline is unprojected with points along its sides, because the
    sides of a rectangle in a UTM zone are not lines of longitude and latitude; ``pad`` degrees (about 2 m)
    are added for what 16 points to a side do not show."""
    import arcpy
    import clip_tools

    xmin, ymin, xmax, ymax = [float(v) for v in box_m]
    n = 16
    pts = ([(xmin + (xmax - xmin) * i / n, ymin) for i in range(n)]
           + [(xmax, ymin + (ymax - ymin) * i / n) for i in range(n)]
           + [(xmax - (xmax - xmin) * i / n, ymax) for i in range(n)]
           + [(xmin, ymax - (ymax - ymin) * i / n) for i in range(n)])
    line = arcpy.Polyline(arcpy.Array([arcpy.Point(x, y) for x, y in pts + pts[:1]]),
                          arcpy.SpatialReference(int(epsg)))
    e = clip_tools.project_geometry(line, arcpy.SpatialReference(4269)).extent
    return (e.XMin - pad, e.YMin - pad, e.XMax + pad, e.YMax + pad)


def box_holds(outer, inner):
    return (outer[0] <= inner[0] and outer[1] <= inner[1] and outer[2] >= inner[2] and outer[3] >= inner[3])


def box_around(a, b):
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


def catalog_box(geoms, margin_m, box, cell_size=None):
    """The rectangle in degrees that the catalog is asked about for a raster that is NOT cut to polygons: the
    study area's rectangle in degrees (``box``) together with the rectangle the raster will have in the UTM
    zone of the study area's middle. The raster is a rectangle in the UTM zone, which leans against the lines
    of longitude and latitude, so its corners reach beyond ``box``. Until 2026-12-25 the catalog was asked
    about ``box`` alone: an image that lay only on a corner was never listed, and its cells were written
    NoData under the untrue warning that no imagery of the year covers them (independent review: 58,264 cells
    in four cases). The raster's own zone and cells are known only once the images are (``zone_and_snap``),
    so this is made a little too large (two cells, and no less than 30 m), and the run checks the plan it then
    makes against it."""
    zone = utm_epsg((box[0] + box[2]) / 2.0)
    xmin, ymin, xmax, ymax = box_of(_projected(geoms, zone))
    try:
        more = 2.0 * float(cell_size) if cell_size not in (None, "") else 0.0
    except (TypeError, ValueError):
        more = 0.0
    pad = max(0.0, float(margin_m or 0.0)) + max(30.0, more)
    return box_around(box, lonlat_of_rectangle((xmin - pad, ymin - pad, xmax + pad, ymax + pad), zone))


# ---------------------------------------------------------------------------
#  the dialog's questions (quick, and never raising anything but NaipError)
# ---------------------------------------------------------------------------
_YEARS = {}                             # {(source, rounded box): (when asked, the answer)}
_YEARS_KEPT = 30 * 60.0
_YEARS_FAILED = {}                      # {(source, rounded box): (when asked, why it could not be answered)}
_FAILURE_KEPT = 60.0


def _years_key(box, source):
    return (source or SOURCE_PC, tuple(round(float(v), 4) for v in box))


def years_known(box, source=SOURCE_PC):
    """The answer ``years_at`` remembers for a rectangle, or None. Asks nothing of any service."""
    kept = _YEARS.get(_years_key(box, source))
    return kept[1] if kept and time.time() - kept[0] < _YEARS_KEPT else None


def years_at(box, source=SOURCE_PC, timeout=12):
    """What the dialog offers: {year: {"images", "gsd", "days", "share"}} for the imagery on ``box``
    (degrees). Asked of the catalog once for a rectangle and kept for half an hour. For a rectangle of
    more images than the dialog waits for a list of, the years are asked of the catalog one by one
    (``years_asked``): the years are then those of the whole rectangle still, but a year's images are not
    counted ("images" is 0) and how much it covers is not known ("share" is None)."""
    key = _years_key(box, source)
    kept = _YEARS.get(key)
    if kept and time.time() - kept[0] < _YEARS_KEPT:
        return kept[1]
    bad = _YEARS_FAILED.get(key)
    if bad and time.time() - bad[0] < _FAILURE_KEPT:
        raise NaipError(bad[1])                              # asked a moment ago: the dialog must not wait again
    try:
        out = _ask_years(box, source, timeout)
    except NaipError as e:
        if len(_YEARS_FAILED) > 40:
            _YEARS_FAILED.clear()
        _YEARS_FAILED[key] = (time.time(), str(e))
        raise
    _YEARS[key] = (time.time(), out)
    if len(_YEARS) > 40:
        for k in sorted(_YEARS, key=lambda k_: _YEARS[k_][0])[:20]:
            _YEARS.pop(k, None)
    return out


def _ask_years(box, source, timeout):
    if source == SOURCE_USGS:
        rows = NationalMap(pause=0.0).newest(box, timeout=timeout)
        out = {}
        for year, day, cell in (r[:3] for r in rows):
            y = out.setdefault(year, {"images": 0, "gsd": cell or 0.6, "days": [day, day], "share": None})
            y["images"] += 1
            if cell:
                y["gsd"] = min(y["gsd"], cell)
        if out:
            newest = max(out)
            out = {newest: out[newest]}                      # the one year a run keeps from this source
    else:
        pc = PlanetaryComputer()
        images, complete = pc.search(box, most_pages=DIALOG_PAGES, timeout=timeout)
        out = years_of(images)
        if complete:
            for y, share in shares(images, box).items():
                out[y]["share"] = share
        else:
            asked = years_asked(pc, box, timeout=timeout, known=set(out), until=time.time() + DIALOG_WAIT)
            for few in asked.values():
                out.update(years_of(few))
            for facts in out.values():
                facts["images"] = 0                          # the list was cut short: not counted
    return out


def rough_plan(box, cell):
    """A ``Plan`` of about the right size for a rectangle in degrees, for the dialog's estimate."""
    west, south, east, north = box
    lat = math.radians((south + north) / 2.0)
    width = (east - west) * 111320.0 * math.cos(lat)
    height = (north - south) * 110950.0
    return Plan(utm_epsg((west + east) / 2.0), cell, 0.0, 0.0, max(1, int(round(width / cell))),
                max(1, int(round(height / cell))))


def dialog_plan(geoms, margin, box, facts, cell=None):
    """The ``Plan`` a run would make of the study area's shapes, for the dialog's sentence. The zone, the
    corner the cells are counted from and the rectangle in the zone's meters are found as ``_run`` finds
    them, so the dialog's count of cells is the run's (a rectangle of degrees lies a little turned in its
    UTM zone, and the rough plan missed that: about 1% of the cells on a rectangle 29 km wide near Flagstaff).
    ``facts`` is one year of ``years_at``; ``box`` is the rectangle in degrees. Where the shapes cannot be
    projected, the rough plan."""
    own = facts["gsd"]
    cell = float(cell) if cell not in (None, "") and float(cell) > 0 else own
    try:
        epsg, snap = zone_and_snap(facts.get("grid") or [], (box[0] + box[2]) / 2.0, own)
        xmin, ymin, xmax, ymax = box_of(_projected(geoms, epsg, cell))
        m = max(0.0, float(margin or 0.0))
        plan = plan_for((xmin - m, ymin - m, xmax + m, ymax + m), epsg, cell,
                        snap if abs(cell - own) < 1e-9 else None)
        if plan.cols > 0 and plan.rows > 0:
            return plan
    except Exception:                                        # noqa: BLE001
        pass
    return rough_plan(box, cell)


_KINDS = {"FeatureClass": "a feature class", "FeatureDataset": "a feature dataset", "Table": "a table",
          "MosaicDataset": "a mosaic dataset", "RelationshipClass": "a relationship class"}


def output_key(path):
    """One spelling of a place on disk, to tell whether two outputs are the same file. Capitals and the
    direction of the separators were all that was levelled before, so folder\\.\\same.tif passed as another
    file than folder\\same.tif, and the NDVI took the image's place (the reader of 3 December 2026)."""
    p = str(path or "").strip().rstrip("\\/")
    try:
        p = os.path.abspath(p)
    except (OSError, ValueError):
        pass
    return os.path.normcase(os.path.normpath(p))


def check_output(path, what="output raster"):
    """Why ``path`` cannot be written as a raster, or None.

    The dialog asks this as well as the run, and it matters that it does. When existing datasets may be
    replaced, ArcGIS DELETES what an output parameter names before the tool's own code runs, and for an
    output raster given as a geodatabase itself that is the whole geodatabase (measured in Pro 3.8.1 on
    3 December 2026 with a toolbox that has no code of its own). Only an error set in the dialog stops it.
    Everything a file geodatabase would refuse at the very end, after all the reading, is refused here too."""
    import mahalanobis as _mh

    p = str(path or "").strip().rstrip("\\/")
    if not p:
        return "Give the {}.".format(what)
    if _mh.is_memory_workspace(p):
        return "A raster cannot be written to the memory workspace. Choose a folder or a file geodatabase."
    if _mh.in_gdb_container(p):
        end = _mh.container_end(p)
        gdb, inside = p[:end], [s for s in re.split(r"[\\/]+", p[end:]) if s]
        if not inside:
            return ("{} is a geodatabase, not a raster in one. Give the {} a name of its own inside the "
                    "geodatabase.".format(p, what))
        if gdb.lower().endswith(".gdb"):
            if len(inside) > 1:
                return ("A raster cannot be written inside a feature dataset ({}). Give the {} a name directly "
                        "inside the geodatabase.".format(inside[0], what))
            name = inside[0]
            if "." in name:
                return ("In a geodatabase a raster's name has no extension: {} cannot be written. Take the "
                        "extension off, or choose a folder.".format(name))
            try:
                import arcpy
                if os.path.isdir(gdb):
                    good = arcpy.ValidateTableName(name, gdb)
                    if good != name:
                        return ("{} is not a name a geodatabase allows for a raster. A name begins with a letter "
                                "and holds letters, digits and underscores, and is no word of SQL. ArcGIS "
                                "suggests {}.".format(name, good))
                    if arcpy.Exists(p):
                        kind = arcpy.Describe(p).dataType
                        if kind != "RasterDataset":
                            return ("{} exists already and is not a raster: it is {}. Give the {} another "
                                    "name.".format(p, _KINDS.get(kind, kind), what))
            except Exception:                                # noqa: BLE001
                pass
        return None
    folder = os.path.dirname(p)
    if folder and not os.path.isdir(folder):
        return "The folder {} does not exist.".format(folder)
    ext = os.path.splitext(p)[1].lower()
    if ext not in ("", ".tif", ".tiff"):
        return ("In a folder the {} is written as a GeoTIFF: give a name that ends in .tif, or a name with no "
                "extension, or choose a file geodatabase.".format(what))
    return None


# ---------------------------------------------------------------------------
#  a run
# ---------------------------------------------------------------------------
def run(out_raster, **kwargs):
    """See ``_run``. Returns its dict."""
    import arcpy

    try:
        auto = arcpy.env.autoCancelling
    except Exception:                                        # noqa: BLE001
        auto = None
    try:
        if auto is not None:
            arcpy.env.autoCancelling = False
        return _run(out_raster, **kwargs)
    finally:
        if auto is not None:
            try:
                arcpy.env.autoCancelling = auto
            except Exception:                                # noqa: BLE001
                pass


def _part(final):
    """Where an output is written while it is being made: beside its final place when that is a file in a
    folder, else beside the geodatabase."""
    import mahalanobis as _mh

    tag = uuid.uuid4().hex[:8]
    if _mh.in_gdb_container(final):
        end = _mh.container_end(final)                       # never a position from a lower-cased copy
        folder = os.path.dirname(final[:end]) if end > 0 else ""
        if not folder or not os.path.isdir(folder) or not os.access(folder, os.W_OK):
            import arcpy
            folder = arcpy.env.scratchFolder
        return os.path.join(folder, "naip_{}_{}.tif".format(os.path.basename(final), tag))
    return "{}.{}.part.tif".format(os.path.splitext(final)[0], tag)


def _deliver(part, final, messages):
    """Gives a finished GeoTIFF its place: its own name in a folder, or a copy in a geodatabase. Returns
    the seconds the copying took (0 in a folder) and the seconds the pyramids took."""
    import arcpy
    import mahalanobis as _mh

    copying = 0.0
    if arcpy.Exists(final):
        if not arcpy.env.overwriteOutput:
            raise NaipError("{} exists already, and the geoprocessing options do not allow existing datasets "
                            "to be replaced.".format(final))
        arcpy.management.Delete(final)                       # only now, when its replacement is complete
    if _mh.in_gdb_container(final):
        before = arcpy.env.pyramid
        squeeze = arcpy.env.compression
        arcpy.env.pyramid = "NONE"
        # LZ77 loses nothing. A Compression environment of JPEG or JPEG 2000 changed the cells' values in
        # the geodatabase's copy (the reader of 3 December 2026): the copy is not left to the environment.
        arcpy.env.compression = "LZ77"
        began = time.time()
        try:
            with _mh.neutral_grid_env():
                arcpy.management.CopyRaster(part, final)
        except BaseException:
            G.discard_output(final)
            raise
        finally:
            arcpy.env.pyramid = before
            try:
                arcpy.env.compression = squeeze
            except Exception:                                # noqa: BLE001
                pass
            remove_tiff(part)
        copying = time.time() - began
    else:
        os.replace(part, final)
        if os.path.isfile(part + ".aux.xml"):
            os.replace(part + ".aux.xml", final + ".aux.xml")
    began = time.time()
    try:
        arcpy.management.BuildPyramids(final, resample_technique="BILINEAR")
    except Exception as e:                                   # noqa: BLE001
        if messages is not None:
            messages.addWarningMessage("Could not build pyramids for {}: {}".format(final, e))
    return copying, time.time() - began


def _run(out_raster, study_area_layer=None, extent=None, year=None, source=None, cell_size=None, margin=None,
         clip_to_polygons=True, out_ndvi=None, out_ndwi=None, max_gb=None, messages=None, service=None,
         area_words=None):
    import arcpy
    import mahalanobis as _mh

    def say(text):
        if messages is not None:
            messages.addMessage(text)

    def warn(text):
        if messages is not None:
            messages.addWarningMessage(text)

    def cancelled():
        try:
            return bool(arcpy.env.isCancelled)
        except Exception:                                    # noqa: BLE001
            return False

    def step(done, total, label):
        _mh.phase_step(done, total)
        try:
            arcpy.SetProgressorLabel(label)
        except Exception:                                    # noqa: BLE001
            pass

    finals = {}
    for key, path, what in (("image", out_raster, "output raster"), ("ndvi", out_ndvi, "NDVI raster"),
                            ("ndwi", out_ndwi, "NDWI raster")):
        if key != "image" and not path:
            continue
        why = _mh.refused_output_place(path) or check_output(path, what)
        if why:
            raise NaipError(why)
        finals[key] = _mh.resolve_raster_output(str(path).strip(), messages)
    if len({output_key(p) for p in finals.values()}) != len(finals):
        raise NaipError("The output raster and the index rasters must have names of their own.")
    if not arcpy.env.overwriteOutput:                        # said now, not after all the reading
        for final in finals.values():
            if arcpy.Exists(final):
                raise NaipError("{} exists already, and the geoprocessing options do not allow existing "
                                "datasets to be replaced. Nothing was read.".format(final))
    margin = float(margin or 0.0)
    if margin < 0:
        raise NaipError("The distance to add around the study area cannot be negative.")
    limit = float(max_gb) if max_gb not in (None, "") and float(max_gb) > 0 else DEFAULT_MAX_GB
    if cell_size not in (None, "") and float(cell_size) <= 0:
        raise NaipError("The cell size must be greater than zero.")
    service = service or source_for(source)
    tiles = hasattr(service, "read_tile")
    if tiles and cell_size not in (None, ""):
        raise NaipError(own_cells_only(service.words))

    _mh.begin_phases([("Finding the imagery...", 2), ("Reading the imagery...", 88),
                      ("Writing the rasters...", 10)])
    try:
        geoms, polygons = study_area(study_area_layer, extent)
        box = lonlat_box(geoms, margin)
        if extent is not None and area_words == "a rectangle":
            # the rectangle's numbers go into the metadata, which said "a rectangle" and no more (tracker
            # entry 104). They are of the rectangle itself, before the margin, on NAD 83.
            rw, rs, re_, rn = lonlat_box(geoms)
            area_words = "a rectangle (within longitude {} to {}, latitude {} to {})".format(
                G._num(rw), G._num(re_), G._num(rs), G._num(rn))
        # what the catalog is asked about: the whole of the raster's rectangle, where the raster is not cut to
        # polygons (cut to them, no cell outside ``box`` is written)
        whole_rectangle = not tiles and not (polygons and clip_to_polygons is not False)
        if whole_rectangle:
            box = catalog_box(geoms, margin, box, cell_size)
        asked = str(year or YEAR_NEWEST).strip()
        newest = asked.lower() in ("", YEAR_NEWEST.lower())
        if not newest and not re.match(r"^\d{4}$", asked):
            raise NaipError("The year must be a year of four digits, or {}.".format(YEAR_NEWEST))

        # -- which imagery -------------------------------------------------
        images, days, notes, have = [], ("", ""), [], []
        if tiles:
            rows = service.newest(box, cancelled)
            if not rows:
                raise NaipError("{} has no NAIP imagery on the study area.{}".format(
                    service.words, getattr(service, "covers", "")))
            the_year = rows[0][0]
            if not newest and int(asked) != the_year:
                raise NaipError("{} holds one year of imagery for each place, which here is {}. For {}, choose "
                                "the other source.".format(service.words, the_year, asked))
            few = [r[4] for r in rows if r[0] == the_year and len(r) > 4 and r[4] is not None and r[4] < 4]
            if few:
                raise NaipError("The imagery of {} that {} holds on the study area has {} band{}, and so no near "
                                "infrared band. This tool reads NAIP's four-band imagery: choose the other "
                                "source.".format(the_year, service.words, min(few), "" if min(few) == 1 else "s"))
            keep = getattr(service, "keep_year", None)
            if keep is not None:
                keep(the_year)                               # that year alone: no other year shows under it
            got_days = sorted(r[1] for r in rows if r[0] == the_year and r[1])
            days = (got_days[0], got_days[-1]) if got_days else ("", "")
            own_cell = min([r[2] for r in rows if r[0] == the_year and r[2]] or [USGS_CELL_UNKNOWN])
            other = not_naip_words(rows, the_year, service.words)
            if other:
                warn(other)
            epsg = utm_epsg((box[0] + box[2]) / 2.0)
            snap = None
            n_images = len([r for r in rows if r[0] == the_year])
        else:
            if newest:
                found, complete = service.search(box, cancelled=cancelled, most_pages=DIALOG_PAGES)
                have = years_there(service, box, found, complete, cancelled)
                if not have:
                    raise NaipError("{} has no NAIP imagery on the study area.{}".format(
                        service.words, getattr(service, "covers", "")))
                the_year = have[0]                           # the newest on the whole study area
                images = [im for im in found if im.year == the_year] if complete else \
                    service.search(box, the_year, cancelled)[0]
            else:
                the_year = int(asked)
                images, _ = service.search(box, the_year, cancelled)
                if not images:
                    found, complete = service.search(box, cancelled=cancelled, most_pages=DIALOG_PAGES)
                    # (an image that the catalog lists whole but did not give for its year is not lost)
                    images = [im for im in found if im.year == the_year] if complete else []
                if not images:
                    have = years_there(service, box, found, complete, cancelled)
                    raise NaipError("There is no NAIP imagery of {} on the study area{}".format(
                        the_year, ". The years with imagery there: {}.".format(", ".join(str(y) for y in have))
                        if have else ": {} has none there of any year.".format(service.words)))
                have = []
            got_days = sorted(im.day for im in images if im.day)
            days = (got_days[0], got_days[-1]) if got_days else ("", "")
            own_cell = min(im.gsd for im in images)
            epsg, snap = zone_and_snap([(im.epsg, im.gsd, im.box[0], im.box[3]) for im in images],
                                       (box[0] + box[2]) / 2.0, own_cell)
            n_images = len(images)
            if len(have) > 1:
                notes.append("Other years with imagery here: {}.".format(
                    ", ".join(str(y) for y in have if y != the_year)))
        if cancelled():
            raise Cancelled()

        # -- on which cells ------------------------------------------------
        cell = float(cell_size) if cell_size not in (None, "") else own_cell
        shapes = _projected(geoms, epsg, cell)
        xmin, ymin, xmax, ymax = box_of(shapes)
        box_m = (xmin - margin, ymin - margin, xmax + margin, ymax + margin)
        if box_m[2] - box_m[0] < cell or box_m[3] - box_m[1] < cell:
            raise NaipError("The study area is smaller than one cell of the imagery ({:g} m). For points or "
                            "polylines, give a distance to add around the study area.".format(cell))
        plan = plan_for(box_m, epsg, cell, snap if abs(cell - own_cell) < 1e-9 else None)
        clip = polygons and clip_to_polygons is not False
        if whole_rectangle:
            # the raster as it is now planned (the images' own zone and cells) against what the catalog was
            # asked about: where it reaches beyond, the year's images are asked for again on all of it
            needed = lonlat_of_rectangle(plan.bounds, epsg)
            if not box_holds(box, needed):
                box = box_around(box, needed)
                images, _ = service.search(box, the_year, cancelled)
                got_days = sorted(im.day for im in images if im.day)
                days = (got_days[0], got_days[-1]) if got_days else days
                n_images = len(images)
        lacking = sorted(getattr(service, "passed_over", None) or ())
        if lacking:
            warn("{} in the catalog's answer lacked what the tool needs to read {} (a coordinate system, a "
                 "rectangle, a cell size, a year or the address of the file) and {} left out: {}{}. Cells that "
                 "only {} would have covered are NoData.".format(
                     "1 image" if len(lacking) == 1 else "{} images".format(n0(len(lacking))),
                     "it" if len(lacking) == 1 else "them", "was" if len(lacking) == 1 else "were",
                     "; ".join(lacking[:8]), " and {} more".format(n0(len(lacking) - 8)) if len(lacking) > 8 else "",
                     "it" if len(lacking) == 1 else "they"))
        size = raw_bytes(plan.cells, "ndvi" in finals, "ndwi" in finals)
        say(size_sentence(plan, n_images, service, "ndvi" in finals, "ndwi" in finals, the_year, own_cell))
        if size > limit * 1024 ** 3:
            raise NaipError(
                "That is more than the largest output allowed ({:g} GB), so nothing was read. Make the study "
                "area smaller, {}or raise the largest output allowed.".format(
                    limit, "" if tiles else
                    "give a larger cell size (the imagery's own is {:g} m), ".format(own_cell)))
        if cell < own_cell - 1e-9:
            warn("The cell size asked for ({:g} m) is finer than the imagery's own ({:g} m): the cells are "
                 "interpolated, and hold no more detail than the imagery has.".format(cell, own_cell))
        for line in notes:
            say(line)
        _mh.phase_advance()

        # -- read and write ---------------------------------------------------
        parts = {k: _part(p) for k, p in finals.items()}
        wkbs = [bytes(g.WKB) for g in shapes] if clip else None
        try:
            got = build(parts["image"], plan, service, images, wkbs, margin if clip else 0.0,
                        parts.get("ndvi"), parts.get("ndwi"), step, cancelled)
        except RuntimeError as e:
            raise NaipError("The imagery could not be read or written: {}".format(
                " ".join(service.scrub(e).split())[:500]))
        _mh.phase_advance()
        if got["with_imagery"] == 0:
            for p in parts.values():
                remove_tiff(p)
            if got["wanted"] == 0:
                # (said as "the images found are beside it" until 2026-12-25, of imagery that covered the place)
                raise NaipError(
                    "No cell center of the imagery (cells of {:g} m) lies inside the study area's polygons: they "
                    "are narrower than a cell. Nothing was written. Give a distance to add around the study "
                    "area, or do not set the cells outside the polygons to NoData.".format(cell))
            others = [y for y in have if y != the_year]
            raise NaipError("No imagery of {} lies on the study area itself: the images found are beside it. "
                            "Nothing was written.{}".format(
                                the_year, " Other years with imagery on the study area's rectangle: {}. Choose "
                                "one of them as the year.".format(", ".join(str(y) for y in others))
                                if others else ""))
        # the days, the names, the states and the zones: of the images that gave cells
        gave = [im for im in images if im.id in set(got.get("used") or ())] or list(images)
        if gave:
            got_days = sorted(im.day for im in gave if im.day)
            days = (got_days[0], got_days[-1]) if got_days else ("", "")
        done = []
        copying = pyramids = 0.0
        try:
            for i, key in enumerate(("image", "ndvi", "ndwi")):
                if key in finals:
                    c_s, p_s = _deliver(parts[key], finals[key], messages)
                    copying += c_s
                    pyramids += p_s
                    done.append(finals[key])
                    _mh.phase_step(len(done), len(finals))
        except BaseException:
            for p in parts.values():
                remove_tiff(p)
            for p in done:
                G.discard_output(p)
            raise

        got.update({"paths": finals, "year": the_year, "days": days, "images": n_images, "source": service.name,
                    "source_words": service.words, "clip": bool(clip), "margin": margin, "own_cell": own_cell,
                    "area_words": area_words, "ids": [im.id for im in gave][:400],
                    "images_used": len(gave) if gave else None,
                    "states": sorted({im.state.upper() for im in gave if im.state}),
                    "zones": sorted({im.epsg for im in gave}) or [epsg],
                    "bytes": sum(_size_on_disk(p) for p in finals.values())})
        say("Wrote {}: NAIP imagery of {}{}, four bands (red, green, blue, near infrared), {} by {} cells of "
            "{:g} m in {}, {}.".format(
                finals["image"], the_year, _days_words(days), n0(plan.cols), n0(plan.rows), plan.cell,
                zone_words(epsg), size_words(_size_on_disk(finals["image"]))))
        for key, name in (("ndvi", "NDVI"), ("ndwi", "NDWI")):
            if key in finals:
                say("Wrote {}: {}.".format(finals[key], name))
        missing = got["wanted"] - got["with_imagery"]
        if missing > 0:
            warn("No imagery of {} covers {:.1f}% of the study area ({} cells): those cells are NoData.{}".format(
                the_year, 100.0 * missing / max(got["wanted"], 1), n0(missing),
                " The service marks nothing as empty, so a cell of 0 in all four bands was taken to have no "
                "imagery." if tiles else ""))
        how = [m for m in got["methods"] if m in ("average", "bilinear")]
        if how:
            reasons = []
            if abs(cell - own_cell) > 1e-9:
                reasons.append("a cell size other than the imagery's own ({:g} m) was asked for".format(own_cell))
            if len(got["zones"]) > 1:
                reasons.append("the study area lies on images of two UTM zones, and those of the other zone "
                               "are brought to the cells of {}".format(zone_words(epsg)))
            if not reasons:
                reasons.append("the images of this year are not all of one cell size, and all are brought to "
                               "the finest ({:g} m)".format(own_cell))
            say("Some or all of the cells were resampled ({}): {}.".format(" and ".join(
                {"average": "each the mean of the imagery's own cells it covers, every one of them read",
                 "bilinear": "interpolated"}[m]
                for m in how), "; ".join(reasons)))
        elif "nearest" in got["methods"]:
            say(NEAREST_NOTE.format(own_cell, service.words))
        else:
            say("The cells are the imagery's own: nothing was resampled.")
        if "moved" in got["methods"]:
            say("The images of this year do not share one grid of cells. Each image's values were kept as they "
                "are and placed on the nearest cells of the output, which moves them by at most {:.2f} m.".format(
                    got["shift"]))
        if "ndvi" in finals or "ndwi" in finals:
            say(RELATIVE_NOTE)
        say("NAIP imagery is made by the USDA Farm Service Agency. These copies were read from {}.".format(
            service.words))
        stamp_metadata(got, messages)
        got["times"] = {"reading": got["seconds"], "pyramids": pyramids, "copying": copying}
        words = time_sentence(got["seconds"], pyramids, copying,
                              [name for key, name in (("ndvi", "NDVI"), ("ndwi", "NDWI")) if key in finals])
        if words:
            say(words)
        _mh.end_phases()
        return got
    except BaseException:
        _mh.end_phases()
        raise


def _size_on_disk(path):
    try:
        if os.path.isfile(path):
            return os.path.getsize(path)
        import arcpy
        r = arcpy.Raster(path)
        return int(getattr(r, "uncompressedSize", 0) or 0)
    except Exception:                                        # noqa: BLE001
        return 0


def _days_words(days):
    if not days or not days[0]:
        return ""
    if days[0] == days[1]:
        return " (flown {})".format(days[0])
    return " (flown {} to {})".format(days[0], days[1])


# ---------------------------------------------------------------------------
#  metadata
# ---------------------------------------------------------------------------
def metadata_parts(out, which="image"):
    """Title, tags, summary, description, credits and use limitations of one output of a run."""
    today = datetime.date.today().strftime("%d %B %Y").lstrip("0")
    para = lambda head, text: "<p><b>{}</b> {}</p>".format(G.html_text(head), G.html_text(text))    # noqa: E731
    made = ("NAIP imagery of {}{} for {}, read from {} on {}: {} by {} cells of {:g} m in {}. "
            "{}{}{}".format(
                out["year"], _days_words(out["days"]), out.get("area_words") or "the study area",
                out["source_words"], today, n0(out["cols"]), n0(out["rows"]), out["cell"], zone_words(out["epsg"]),
                "The cells are the imagery's own. " if abs(out["cell"] - out["own_cell"]) < 1e-9
                and set(out["methods"]) <= {"own", "moved"}
                else ("Each cell is the mean of the imagery's own cells of {:g} m that it covers. "
                      if is_mean(out["cell"], out["own_cell"]) and "average" in out["methods"]
                      else NEAREST_SUMMARY if "nearest" in out["methods"]
                      else "The cells were resampled from the imagery's own of {:g} m. ").format(out["own_cell"]),
                "Cells outside the study area's polygons are NoData. " if out["clip"] else "",
                "{} of the study area has no imagery of that year and is NoData. ".format(
                    "{:.1f}%".format(100.0 * (out["wanted"] - out["with_imagery"]) / max(out["wanted"], 1)))
                if out["wanted"] > out["with_imagery"] else ""))
    links = G.html_list([
        "The National Agriculture Imagery Program: " + G.html_link(NAIP_SITE),
        ("The Planetary Computer's NAIP dataset: " + G.html_link(PC_SITE)) if out["source"] == SOURCE_PC
        else ("USGS The National Map: " + G.html_link(USGS_SITE)),
    ] + (["The Planetary Computer's terms of use: " + G.html_link(PC_TERMS)] if out["source"] == SOURCE_PC else []))
    naip = ("The National Agriculture Imagery Program (NAIP) of the USDA Farm Service Agency photographs the "
            "United States from the air in four bands: red, green, blue and near infrared. Each cell holds a "
            "number from 0 to 255 in each band.")
    if which == "image":
        title = "NAIP imagery of {}".format(out["year"])
        description = (
            "<p>" + G.html_text(naip + " Band 1 is red, band 2 green, band 3 blue and band 4 near infrared. "
                                "NoData is held in the raster's mask: a cell of 0 is a dark cell, not an empty "
                                "one.") + "</p>"
            + para("How it was made.", made)
            + "<p>" + G.html_text(VALUES_NOTE + " See " + VALUES_CITE) + "</p>"
            + ("<p><b>The images:</b> " + G.html_text(", ".join(out["ids"][:60])
                                                      + (" and others" if len(out["ids"]) > 60 else "")) + "</p>"
               if out.get("ids") else "")
            + "<p><b>Links to the source:</b></p>" + links)
        tags = "NAIP, aerial imagery, near infrared, USDA, {}".format(out["year"])
    else:
        ndvi = which == "ndvi"
        name = "NDVI" if ndvi else "NDWI"
        long_name = "Normalized Difference Vegetation Index" if ndvi else "Normalized Difference Water Index"
        formula = "(NIR - Red) / (NIR + Red)" if ndvi else "(Green - NIR) / (Green + NIR)"
        meaning = ("High where green vegetation is dense and vigorous, near zero on bare ground, low on water."
                   if ndvi else
                   "High on open water, low on vegetation and on dry ground. This is the index of McFeeters "
                   "(1996), from the green and the near infrared bands; another index of the same name is made "
                   "from bands that NAIP does not have.")
        title = "{} from NAIP imagery of {}".format(name, out["year"])
        description = (
            "<p>" + G.html_text("The {} ({}), {}, from -1 to 1. {}".format(long_name, name, formula, meaning))
            + "</p>" + "<p>" + G.html_text(RELATIVE_NOTE) + "</p>"
            + para("How it was made.", made + "A cell where both bands are 0 is NoData.")
            + para("Citation of the index.", NDVI_CITE if ndvi else NDWI_CITE)
            + para("On NAIP's values.", VALUES_CITE)
            + "<p><b>Links to the source:</b></p>" + links)
        tags = "NAIP, {}, {}, aerial imagery, {}".format(name, long_name, out["year"])
    return {
        "title": title, "tags": tags, "summary": made.strip(), "description": description,
        "credits": "NAIP imagery: USDA Farm Service Agency. Read from {}. {}.".format(out["source_words"], MADE_WITH),
        "accessConstraints": "<p>" + G.html_text(
            "NAIP imagery is made by the USDA Farm Service Agency. "
            + ("These copies are held by Microsoft's Planetary Computer, whose terms of use are at "
               if out["source"] == SOURCE_PC else "These copies were served by USGS The National Map: ")) + G.html_link(
                   PC_TERMS if out["source"] == SOURCE_PC else USGS_SITE) + "</p>",
    }


def stamp_metadata(out, messages=None):
    """Writes the metadata of every output of a run. Never raises: metadata is a courtesy, not the result."""
    try:
        import arcpy

        for which, path in (out.get("paths") or {}).items():
            parts = metadata_parts(out, which)
            md = arcpy.metadata.Metadata(path)
            md.title = parts["title"]
            md.tags = parts["tags"]
            md.summary = parts["summary"]
            md.description = parts["description"]
            md.credits = parts["credits"]
            md.accessConstraints = parts["accessConstraints"]
            md.save()
    except Exception as e:                                   # noqa: BLE001
        if messages is not None:
            try:
                messages.addWarningMessage("Could not write the output's metadata: {}".format(e))
            except Exception:                                # noqa: BLE001
                pass
