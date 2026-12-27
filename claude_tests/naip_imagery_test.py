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

"""NAIP Imagery (naip_imagery.py). Nothing here touches the Planetary Computer or The National Map. The
images are made up: every cell's four values say which image it is from and where on the ground it lies, so
the right answer for any output cell is known beforehand. They are handed to the engine by a stand-in
source of files on this computer, and the engine's own web code (the catalog, the token, the image service)
is run against a web server on this computer (stand_in_service.py). The whole suite runs inside the guard
that notices any attempt to reach another computer.

Whether the real services still answer in the form written out here is asked by
DevScripts/check_online_sources.py, monthly and before each release.

Run with Pro's Python:
  "C:\\Program Files\\ArcGIS\\Pro\\bin\\Python\\envs\\arcgispro-py3\\python.exe" naip_imagery_test.py
"""
import datetime
import json
import math
import os
import shutil
import sys
import tempfile
import time

import numpy as np
from osgeo import gdal, ogr, osr

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "WildlifeTools", "Toolboxes"))
sys.path.insert(0, HERE)
from stand_in_service import StandIn, no_internet, pointed  # noqa: E402

guard = no_internet()
import naip_imagery as N  # noqa: E402

gdal.UseExceptions()
passed = failed = 0


def check(name, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
    else:
        failed += 1
        print("FAIL  %s  %s" % (name, detail))


def raises(name, kind, fn, has=None, lacks=None):
    try:
        fn()
        check(name, False, "nothing was raised")
        return ""
    except kind as e:
        text = str(e)
        check(name, (has is None or has in text) and (lacks is None or lacks not in text), text[:260])
        return text


class Msgs:
    def __init__(self):
        self.lines = []

    def addMessage(self, text):
        self.lines.append(("message", str(text)))

    def addWarningMessage(self, text):
        self.lines.append(("warning", str(text)))

    def addErrorMessage(self, text):
        self.lines.append(("error", str(text)))

    def all(self, kind=None):
        return " | ".join(t for k, t in self.lines if kind in (None, k))


work = tempfile.mkdtemp(prefix="naip_test_")


# ---- where the made-up images lie -------------------------------------------------------------------------
# On the line between UTM zones 14 and 15 (96 degrees west), at 38.5 north: A and B in zone 14 just west of
# it (B reaches 50 m past it, as real images do), C in zone 15 across it, D an older and coarser year.
def to(epsg_from, epsg_to, x, y):
    a, b = osr.SpatialReference(), osr.SpatialReference()
    a.ImportFromEPSG(epsg_from)
    b.ImportFromEPSG(epsg_to)
    a.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    b.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    return osr.CoordinateTransformation(a, b).TransformPoint(x, y)[:2]


PX, PY = (int(round(v)) for v in to(4269, 26914, -96.0, 38.5))
QX, QY = (int(round(v)) for v in to(4269, 26915, -96.0, 38.5))
XA, Y0 = PX - 1250, PY - 300


def cells(x0, y1, cols, rows, cell, const):
    """The four bands of a rectangle: band 1 from the cell's easting, band 2 from its northing, band 3 the
    image's own number, band 4 from both. Never 0 in all four, never 255."""
    ix = np.round(x0 + np.arange(cols) * cell).astype(np.int64)
    iy = np.round(y1 - (np.arange(rows) + 1) * cell).astype(np.int64)
    a = np.empty((4, rows, cols), np.uint8)
    a[0] = np.broadcast_to((ix % 251)[None, :], (rows, cols))
    a[1] = np.broadcast_to((iy % 241)[:, None], (rows, cols))
    a[2] = const
    a[3] = ((ix[None, :] + 2 * iy[:, None]) % 239) + 10
    return a


def wkt(epsg):
    sr = osr.SpatialReference()
    sr.ImportFromEPSG(epsg)
    return sr.ExportToWkt()


PLAIN = ["TILED=YES", "COMPRESS=DEFLATE", "PHOTOMETRIC=RGB", "ALPHA=NO"]   # as the real images: band 4 is a band


def make_image(name, epsg, x0, y1, cols, rows, cell, const, year, day, zero=None, options=PLAIN, bands=4, nodata=None,
               collar=0):
    a = cells(x0, y1, cols, rows, cell, const)[:bands]
    if zero:                                                   # dark cells: 0 in all four bands, and still imagery
        zx0, zy0, zx1, zy1 = zero
        a[:, int((y1 - zy1) / cell):int((y1 - zy0) / cell), int((zx0 - x0) / cell):int((zx1 - x0) / cell)] = 0
    path = os.path.join(work, "images", name + ".tif")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if collar:
        gdal.SetConfigOption("GDAL_TIFF_INTERNAL_MASK", "YES")
    ds = gdal.GetDriverByName("GTiff").Create(path, cols, rows, bands, gdal.GDT_Byte, options)
    ds.SetGeoTransform((x0, cell, 0, y1, 0, -cell))
    ds.SetProjection(wkt(epsg))
    if nodata is not None:
        for i in range(bands):
            ds.GetRasterBand(i + 1).SetNoDataValue(nodata)
    ds.WriteArray(a)
    if collar:                                                 # a mask of the file's own: its edge is not imagery
        ds.CreateMaskBand(gdal.GMF_PER_DATASET)
        m = np.zeros((rows, cols), np.uint8)
        m[collar:rows - collar, collar:cols - collar] = 255
        ds.GetRasterBand(1).GetMaskBand().WriteArray(m)
    ds = None
    gdal.SetConfigOption("GDAL_TIFF_INTERNAL_MASK", None)
    box = (x0, y1 - rows * cell, x0 + cols * cell, y1)
    corners = [to(epsg, 4269, x, y) for x in (box[0], box[2]) for y in (box[1], box[3])]
    lonlat = (min(c[0] for c in corners), min(c[1] for c in corners), max(c[0] for c in corners),
              max(c[1] for c in corners))
    return N.Image(name, year, day, "ks", cell, epsg, box, lonlat, path)


ZERO = (XA + 230, Y0 + 200, XA + 290, Y0 + 240)
A = make_image("m_a", 26914, XA, Y0 + 600, 700, 600, 1.0, 10, 2023, "2023-07-01", zero=ZERO)
B = make_image("m_b", 26914, XA + 600, Y0 + 650, 700, 600, 1.0, 20, 2023, "2023-07-20")
C = make_image("m_c", 26915, QX - 100, QY + 400, 700, 700, 1.0, 30, 2023, "2023-08-01")
D = make_image("m_d", 26914, XA, Y0 + 600, 350, 300, 2.0, 40, 2021, "2021-06-15")
SCRUB = N.PlanetaryComputer().scrub


class Local(object):
    """A source of the made-up images: what ``build`` and ``run`` ask of any source."""
    name = "the test's own files"
    words = "the test's own files"
    rate = 1.0e7

    def __init__(self, images, loose=False):
        self.images, self.loose = list(images), loose
        self.searches, self.paths, self.renew_at, self._asked = [], 0, None, 0

    def search(self, box, year=None, cancelled=None, most_pages=None, timeout=None):
        self.searches.append((tuple(box), year))
        w, s, e, n = box
        got = [im for im in self.images
               if (self.loose or (im.lonlat[0] <= e and im.lonlat[2] >= w and im.lonlat[1] <= n and im.lonlat[3] >= s))
               and (year is None or im.year == int(year))]
        return got, True

    def path(self, image):
        self.paths += 1
        return image.href

    def renewed(self):
        self._asked += 1
        return self.renew_at is not None and self._asked == self.renew_at

    def scrub(self, text):
        return SCRUB(text)


def truth(plan, images):
    """What the plan's cells must hold: the images pasted in the order of their days, the later on top."""
    vals = np.zeros((4, plan.rows, plan.cols), np.uint8)
    valid = np.zeros((plan.rows, plan.cols), bool)
    for im in sorted(images, key=lambda i: (i.day, i.id)):
        ds = gdal.Open(im.href)
        a = ds.ReadAsArray()
        ds = None
        c0 = int(round((im.box[0] - plan.x0) / plan.cell))
        r0 = int(round((plan.y1 - im.box[3]) / plan.cell))
        rows, cols = a.shape[1:]
        pc0, pr0, pc1, pr1 = max(c0, 0), max(r0, 0), min(c0 + cols, plan.cols), min(r0 + rows, plan.rows)
        if pc1 > pc0 and pr1 > pr0:
            vals[:, pr0:pr1, pc0:pc1] = a[:, pr0 - r0:pr1 - r0, pc0 - c0:pc1 - c0]
            valid[pr0:pr1, pc0:pc1] = True
    return vals, valid


def zone_of(ds):
    """The UTM zone a file is in, as "26914". (Pro's GDAL writes a GeoTIFF's coordinate system in Esri's own
    form, which reads back without its EPSG number: so the system is compared, not its number.)"""
    sr = ds.GetSpatialRef()
    for epsg in (26914, 26915):
        ref = osr.SpatialReference()
        ref.ImportFromEPSG(epsg)
        if sr is not None and sr.IsSame(ref):
            return str(epsg)
    return None


def read(path):
    ds = gdal.Open(path)
    a = ds.ReadAsArray()
    b = ds.GetRasterBand(1)
    info = {"mask": b.GetMaskBand().ReadAsArray() > 0, "flags": b.GetMaskFlags(), "nodata": b.GetNoDataValue(),
            "gt": ds.GetGeoTransform(), "epsg": zone_of(ds),
            "names": [ds.GetRasterBand(i + 1).GetDescription() for i in range(ds.RasterCount)],
            "stats": [ds.GetRasterBand(i + 1).GetStatistics(0, 0) for i in range(ds.RasterCount)],
            "hist": [ds.GetRasterBand(i + 1).GetDefaultHistogram(force=0) for i in range(ds.RasterCount)]}
    ds = None
    return a, info


def out_path(name):
    folder = os.path.join(work, "out")
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, name)


def polygon_wkb(points):
    ring = ogr.Geometry(ogr.wkbLinearRing)
    for x, y in points:
        ring.AddPoint_2D(x, y)
    ring.CloseRings()
    poly = ogr.Geometry(ogr.wkbPolygon)
    poly.AddGeometry(ring)
    return bytes(poly.ExportToWkb())


def inside_triangle(plan, tri):
    """The cells of a plan whose CENTERS lie in a triangle, by the sides' own arithmetic."""
    xc = (plan.x0 + (np.arange(plan.cols) + 0.5) * plan.cell)[None, :]
    yc = (plan.y1 - (np.arange(plan.rows) + 0.5) * plan.cell)[:, None]
    signs = []
    for i in range(3):
        (x1, y1), (x2, y2) = tri[i], tri[(i + 1) % 3]
        signs.append((x2 - x1) * (yc - y1) - (y2 - y1) * (xc - x1) > 0)
    return (signs[0] == signs[1]) & (signs[1] == signs[2])


TRI = [(XA + 100.3, Y0 + 100.2), (XA + 900.7, Y0 + 150.4), (XA + 400.1, Y0 + 520.6)]
TRI_AREA = abs(sum(TRI[i][0] * TRI[(i + 1) % 3][1] - TRI[(i + 1) % 3][0] * TRI[i][1] for i in range(3))) / 2.0
TRI_EDGE = sum(math.hypot(TRI[i][0] - TRI[(i + 1) % 3][0], TRI[i][1] - TRI[(i + 1) % 3][1]) for i in range(3))

# ---- small arithmetic ------------------------------------------------------------------------------------
check("the UTM zone of a longitude: Kansas, both sides of 96 west, Hawaii, Puerto Rico",
      [N.utm_epsg(v) for v in (-98.0, -96.0001, -95.9999, -155.5, -66.2, -65.9)] == [26914, 26914, 26915, 26905, 26919, 26920],
      [N.utm_epsg(v) for v in (-98.0, -96.0001, -95.9999, -155.5, -66.2, -65.9)])
p = N.plan_for((1000.4, 2000.4, 1010.2, 2005.7), 26914, 0.6, (1000.0, 2010.0))
check("a plan's cells are whole cells away from an image's corner, and hold the rectangle",
      (round(p.x0, 6), round(p.y1, 6), p.cols, p.rows) == (1000.0, 2005.8, 17, 9)
      and p.bounds[0] <= 1000.4 and p.bounds[1] <= 2000.4 and p.bounds[2] >= 1010.2 and p.bounds[3] >= 2005.7,
      (vars(p), p.bounds))
check("the size before compression: four bytes a cell, and four more for each index",
      (N.raw_bytes(1000), N.raw_bytes(1000, True), N.raw_bytes(1000, True, True)) == (4000, 8000, 12000))
words = N.size_sentence(N.Plan(26914, 0.6, 0, 0, 12000, 9000), 6, N.PlanetaryComputer(), True, False, 2023)
check("what a request asks for, in words: the images, the cells, the size and the time",
      "6 images of 2023" in words and "12,000 by 9,000 cells of 0.6 m" in words and "108,000,000 cells" in words
      and "824.0 MB" in words and "84 seconds" in words, words)
small = N.size_sentence(N.Plan(26914, 0.6, 0, 0, 300, 200), 4, N.PlanetaryComputer(), False, False, 2023)
check("... and a small request is given the time its images take to open, not 'about 1 seconds'",
      "about 5 seconds" in small and "1 seconds" not in small
      and abs(N.seconds_for(N.Plan(26914, 0.6, 0, 0, 12000, 9000), 6, N.PlanetaryComputer()) - (108e6 / N.RATE_PC + 2.0 + 0.8 * 6)) < 1e-6
      and abs(N.seconds_for(N.Plan(26914, 0.6, 0, 0, 1000, 1000), 0, N.NationalMap()) - (1e6 / N.RATE_USGS + 12.0)) < 1e-6, small)
box_ = (-98.02, 38.48, -97.96, 38.52)
check("what the dialog remembers of the catalog: nothing until it was asked, and nothing is asked to find that out",
      N.years_known(box_) is None and N.years_known(box_, N.SOURCE_USGS) is None)


def stac_item(id_, year, day, form="code", epsg=26914, href="https://example.blob/naip/x.tif", gsd=0.6, drop=()):
    props = {"datetime": day + "T16:00:00Z", "gsd": gsd, "naip:year": str(year), "naip:state": "ks",
             "proj:bbox": [584000.0, 4259000.0, 590000.0, 4266500.0],
             "proj:transform": [0.6, 0.0, 584000.0, 0.0, -0.6, 4266500.0]}
    if form == "code":
        props["proj:code"] = "EPSG:%d" % epsg
    elif form == "epsg":
        props["proj:epsg"] = epsg
    item = {"id": id_, "bbox": [-98.03, 38.47, -97.96, 38.54], "properties": props,
            "assets": {"image": {"href": href}}}
    for key in drop:
        if key in props:
            del props[key]
        elif key == "href":
            item["assets"] = {}
    return item


i1, i2 = N.image_from_item(stac_item("a", 2025, "2025-05-12")), N.image_from_item(stac_item("b", 2019, "2019-07-01", "epsg"))
check("an image of the catalog, with its zone written the new way (proj:code) and the old (proj:epsg)",
      (i1.epsg, i1.year, i1.day, i1.gsd, i1.box, i1.state) == (26914, 2025, "2025-05-12", 0.6,
                                                               (584000.0, 4259000.0, 590000.0, 4266500.0), "ks")
      and i2.epsg == 26914 and i2.year == 2019, (vars(i1) if hasattr(i1, "__dict__") else i1.epsg, i2.epsg))
check("an image with no cell size takes it from its transform; one with no zone, rectangle or file is left out",
      N.image_from_item(stac_item("c", 2021, "2021-06-01", gsd=None)).gsd == 0.6
      and N.image_from_item(stac_item("d", 2021, "2021-06-01", form="none")) is None
      and N.image_from_item(stac_item("e", 2021, "2021-06-01", drop=("proj:bbox",))) is None
      and N.image_from_item(stac_item("f", 2021, "2021-06-01", drop=("href",))) is None
      and N.image_from_item(stac_item("h", 2017, "2017-06-01", gsd=0.5999999999999955)).gsd == 0.6
      and N.image_from_item({"id": "g"}) is None)
ys = N.years_of([A, B, C, D])
check("the years of a list of images: how many, the finest cells, the days flown",
      sorted(ys) == [2021, 2023] and ys[2023]["images"] == 3 and ys[2023]["gsd"] == 1.0
      and ys[2023]["days"] == ["2023-07-01", "2023-08-01"] and ys[2021]["gsd"] == 2.0, ys)
sh = N.shares([A, D], (A.lonlat[0], A.lonlat[1], A.lonlat[0] + 2 * (A.lonlat[2] - A.lonlat[0]), A.lonlat[3]))
check("about how much of a rectangle each year's images lie on (half, here)",
      abs(sh[2023] - 0.5) < 0.03 and abs(sh[2021] - 0.5) < 0.03, sh)

# ---- build: the images' own cells ------------------------------------------------------------------------
src = Local([A, B])
plan1 = N.plan_for((XA + 50.3, Y0 + 20.2, XA + 1249.6, Y0 + 640.7), 26914, 1.0, (A.box[0], A.box[3]))
want, there = truth(plan1, [A, B])
steps = []
got = N.build(out_path("own.tif"), plan1, src, [A, B], step=lambda d, t, label: steps.append((d, t, label)))
a, info = read(out_path("own.tif"))
check("own cells: the plan is 1,200 by 621 cells on the images' grid, and nothing is resampled",
      (plan1.cols, plan1.rows, plan1.x0, plan1.y1) == (1200, 621, XA + 50, Y0 + 641)
      and got["methods"] == ["own"] and got["shift"] == 0.0, (vars(plan1), got["methods"]))
check("own cells: every cell an image covers holds that image's own values",
      np.array_equal(a[:, there], want[:, there]), int((a != want)[:, there].sum()))
check("own cells: the cells no image covers are NoData by the file's own mask, and no value means NoData",
      np.array_equal(info["mask"], there) and info["flags"] == gdal.GMF_PER_DATASET and info["nodata"] is None
      and 0 < int((~there).sum()) < plan1.cells, (info["flags"], info["nodata"], int((info["mask"] != there).sum())))
check("own cells: where two images overlap the later one lies on top",
      set(np.unique(a[2][:, 560:640][there[:, 560:640]])) == {10, 20}
      and (a[2][100:500, 551:650] == 20).all() and (a[2][100:500, 450:550] == 10).all(),
      np.unique(a[2][100:500, 540:660]))
zr0, zc0 = int(plan1.y1 - ZERO[3]), int(ZERO[0] - plan1.x0)
check("own cells: dark cells (0 in all four bands) are values, not NoData",
      (a[:, zr0:zr0 + 40, zc0:zc0 + 60] == 0).all() and info["mask"][zr0:zr0 + 40, zc0:zc0 + 60].all())
check("own cells: the count of cells wanted and of cells with imagery",
      got["wanted"] == plan1.cells and got["with_imagery"] == int(there.sum()), (got["wanted"], got["with_imagery"]))
check("own cells: the georeference, the zone and the bands' names",
      info["gt"] == (XA + 50.0, 1.0, 0.0, Y0 + 641.0, 0.0, -1.0) and info["epsg"] == "26914"
      and info["names"] == ["Red", "Green", "Blue", "NearInfrared"], (info["gt"], info["epsg"], info["names"]))
ok = True
for i in range(4):
    v = want[i][there].astype(np.float64)
    mn, mx, mean, std = info["stats"][i]
    ok = ok and (mn, mx) == (v.min(), v.max()) and abs(mean - v.mean()) < 1e-9 and abs(std - v.std()) < 1e-9
    ok = ok and sum(info["hist"][i][3]) == v.size and info["hist"][i][3][int(v.max())] == int((v == v.max()).sum())
check("own cells: each band's statistics and histogram are those of the cells with imagery", ok, info["stats"])
check("own cells: one strip, and progress said so", steps and steps[-1][:2] == (1, 1), steps)

with pointed(N, STRIP_CELLS=1200 * 256):
    steps = []
    got3 = N.build(out_path("strips.tif"), plan1, src, [A, B], step=lambda d, t, label: steps.append((d, t, label)))
a3, info3 = read(out_path("strips.tif"))
check("read in three strips the result is the same, cell for cell, and so are the statistics",
      [s[:2] for s in steps] == [(1, 3), (2, 3), (3, 3)] and np.array_equal(a3, a) and np.array_equal(info3["mask"], there)
      and info3["stats"] == info["stats"] and "about" in steps[1][2], [s[:2] for s in steps])

# ---- build: cut to polygons, and the indices ----------------------------------------------------------------
tri_in = inside_triangle(plan1, TRI)
got = N.build(out_path("tri.tif"), plan1, src, [A, B], [polygon_wkb(TRI)], 0.0, out_path("tri_ndvi.tif"),
              out_path("tri_ndwi.tif"))
a, info = read(out_path("tri.tif"))
keep = tri_in & there
check("cut to a polygon: a cell is kept when its CENTER lies in the polygon",
      int((info["mask"] != keep).sum()) <= 3 and abs(got["wanted"] - int(tri_in.sum())) <= 3
      and abs(int(tri_in.sum()) - TRI_AREA) < 0.005 * TRI_AREA,
      (int((info["mask"] != keep).sum()), got["wanted"], int(tri_in.sum()), TRI_AREA))
both = info["mask"] & keep
check("cut to a polygon: the cells kept hold the images' values, dark cells among them; the rest hold 0 under the mask",
      np.array_equal(a[:, both], want[:, both]) and (a[:, ~info["mask"]] == 0).all()
      and info["mask"][zr0:zr0 + 40, zc0:zc0 + 60].all())


def index_truth(top, bottom_other, valid):
    fa, fb = top.astype(np.float32), bottom_other.astype(np.float32)
    okay = valid & ((fa + fb) > 0)
    out = np.full(top.shape, np.float32(-9999.0), np.float32)
    out[okay] = (fa[okay] - fb[okay]) / (fa[okay] + fb[okay])
    return out, okay


for name, top, other, key in (("NDVI", 3, 0, "ndvi"), ("NDWI", 1, 3, "ndwi")):
    ds = gdal.Open(out_path("tri_%s.tif" % key))
    b = ds.GetRasterBand(1)
    x = b.ReadAsArray()
    nd, st, kind = b.GetNoDataValue(), b.GetStatistics(0, 0), gdal.GetDataTypeName(b.DataType)
    ds = None
    t, okay = index_truth(a[top], a[other], info["mask"])
    check("%s: (%s) by the formula, as 32-bit numbers from -1 to 1" % (name, "NIR - Red) / (NIR + Red" if key == "ndvi"
                                                                         else "Green - NIR) / (Green + NIR"),
          kind == "Float32" and np.allclose(x, t, atol=1e-6) and x[okay].min() >= -1 and x[okay].max() <= 1,
          (kind, float(np.abs(x - t).max())))
    check("%s: NoData (-9999) outside the polygon and where both bands are 0; statistics of the rest" % name,
          nd == -9999.0 and (x[~info["mask"]] == -9999.0).all() and (x[zr0:zr0 + 40, zc0:zc0 + 60] == -9999.0).all()
          and abs(st[2] - float(t[okay].astype(np.float64).mean())) < 1e-6 and abs(st[0] - float(t[okay].min())) < 1e-6
          and got[key + "_stats"]["count"] == int(okay.sum()), (nd, st, got[key + "_stats"]))

got = N.build(out_path("tri25.tif"), plan1, src, [A, B], [polygon_wkb(TRI)], 25.0)
grown = TRI_AREA + TRI_EDGE * 25.0 + math.pi * 25.0 ** 2
check("cut to a polygon with a distance added around it: the cells within that distance are kept too",
      abs(got["with_imagery"] - grown) < 0.005 * grown and got["wanted"] == got["with_imagery"],
      (got["with_imagery"], grown))
raises("cut to polygons, and none of them has a shape: an error", N.NaipError,
       lambda: N.build(out_path("none.tif"), plan1, src, [A, B], [bytes(ogr.Geometry(ogr.wkbPolygon).ExportToWkb())]),
       "no polygons")
check("... and nothing was written", not os.path.exists(out_path("none.tif")))

# ---- build: other cell sizes --------------------------------------------------------------------------------
plan4 = N.plan_for((XA + 100, Y0 + 100, XA + 500, Y0 + 500), 26914, 4.0)
got = N.build(out_path("four.tif"), plan4, src, [A, B])
a4, info4 = read(out_path("four.tif"))
fine, _t = truth(N.Plan(26914, 1.0, plan4.x0, plan4.y1, plan4.cols * 4, plan4.rows * 4), [A, B])
mean4 = fine.reshape(4, plan4.rows, 4, plan4.cols, 4).astype(np.float64).mean(axis=(2, 4))
check("cells of 4 m from images of 1 m: each cell is the mean of the sixteen it covers",
      got["methods"] == ["average"] and info4["mask"].all() and float(np.abs(a4 - mean4).max()) <= 1.0,
      (got["methods"], float(np.abs(a4 - mean4).max())))
half = N.Plan(26914, 1.0, XA + 100.5, Y0 + 300.5, 50, 50)
got = N.build(out_path("half.tif"), half, src, [A, B])
ah, infoh = read(out_path("half.tif"))
wh, _th = truth(half, [A])
check("cells of the images' size that lie half a cell off the images': the values are kept, moved by half a cell",
      got["methods"] == ["moved"] and got["shift"] == 0.5 and np.array_equal(ah, wh) and infoh["mask"].all(),
      (got["methods"], got["shift"]))
fine_plan = N.Plan(26914, 0.5, XA + 100.0, Y0 + 300.0, 80, 60)
got = N.build(out_path("fine.tif"), fine_plan, src, [A, B])
af, infof = read(out_path("fine.tif"))
check("cells finer than the images' are interpolated, and said to be",
      got["methods"] == ["bilinear"] and (af[2] == 10).all() and infof["mask"].all()
      and float(np.abs(af[0].astype(float) - ((fine_plan.x0 + (np.arange(80) + 0.5) * 0.5 - 0.5) % 251)[None, :]).max()) <= 1.0,
      got["methods"])

# ---- build: a larger cell size is the true mean of the images' OWN cells (Jeff's decision B, 3 December 2026) ----
def noise_image(name, x0, y1, cols, rows, cell, day, seed):
    """An image of noise, the hardest thing to take a mean of, with reduced copies inside the file that are
    NOT means (each of their cells is one cell of the image, as "nearest" makes them): a read that goes
    through the reduced copies shows at once."""
    a = np.random.default_rng(seed).integers(1, 255, size=(4, rows, cols), dtype=np.uint8)
    path = os.path.join(work, "images", name + ".tif")
    ds = gdal.GetDriverByName("GTiff").Create(path, cols, rows, 4, gdal.GDT_Byte, PLAIN)
    ds.SetGeoTransform((x0, cell, 0, y1, 0, -cell))
    ds.SetProjection(wkt(26914))
    ds.WriteArray(a)
    ds.BuildOverviews("NEAREST", [2, 4, 8, 16])
    ds = None
    box = (x0, y1 - rows * cell, x0 + cols * cell, y1)
    corners = [to(26914, 4269, x, y) for x in (box[0], box[2]) for y in (box[1], box[3])]
    lonlat = (min(c[0] for c in corners), min(c[1] for c in corners), max(c[0] for c in corners),
              max(c[1] for c in corners))
    return N.Image(name, 2023, day, "ks", cell, 26914, box, lonlat, path), a


def shares(n_out, start, ratio, n_src):
    """(n_out, n_src): how much of each cell of an image lies under each cell of a plan, in cells of the
    image. ``start`` is the plan's first edge, counted in cells of the image."""
    w = np.zeros((n_out, n_src))
    for i in range(n_out):
        lo, hi = start + i * ratio, start + (i + 1) * ratio
        for j in range(max(0, int(math.floor(lo))), min(n_src, int(math.ceil(hi)))):
            w[i, j] = max(0.0, min(hi, j + 1) - max(lo, j))
    return w


def true_mean(plan, im, a):
    """The mean of the image's cells under each cell of the plan, each weighted by the share of it under the
    cell, worked out here and not by GDAL; and the share of each cell of the plan that lies on the image."""
    ratio = plan.cell / im.gsd
    wx = shares(plan.cols, (plan.x0 - im.box[0]) / im.gsd, ratio, a.shape[2])
    wy = shares(plan.rows, (im.box[3] - plan.y1) / im.gsd, ratio, a.shape[1])
    area = np.outer(wy.sum(axis=1), wx.sum(axis=1))
    with np.errstate(divide="ignore", invalid="ignore"):
        mean = np.stack([wy @ a[b].astype(np.float64) @ wx.T for b in range(4)]) / area
    return mean, area / ratio ** 2


NA, na = noise_image("n_a", XA + 2000.0, Y0 + 600.0, 1000, 800, 0.6, "2023-07-01", 11)
NB, nb = noise_image("n_b", NA.box[0] + 301.3, NA.box[3] + 6.0, 900, 820, 0.6, "2023-07-20", 12)
nsrc = Local([NA])
ds = gdal.Open(NA.href)
n_reduced = ds.GetRasterBand(1).GetOverviewCount()
ds = None
plan_al = N.Plan(26914, 2.4, NA.box[0] + 24.0, NA.box[3] - 12.0, 200, 150)      # on the image's grid: sixteen whole cells each
got = N.build(out_path("mean_al.tif"), plan_al, nsrc, [NA])
m_al, i_al = read(out_path("mean_al.tif"))
sixteen = na[:, 20:620, 40:840].reshape(4, 150, 4, 200, 4).astype(np.float64).mean(axis=(2, 4))
one_of_sixteen = na[:, 20:620:4, 40:840:4].astype(np.float64)
check("the image of noise holds four reduced copies that are no means: a cell of them is up to 60 and more from the mean",
      n_reduced == 4 and float(np.abs(one_of_sixteen - sixteen).max()) > 60, (n_reduced, float(np.abs(one_of_sixteen - sixteen).max())))
check("cells of 2.4 m from an image of 0.6 m: each is the mean of the sixteen cells of the image under it; the reduced copies are not what is read",
      got["methods"] == ["average"] and i_al["mask"].all() and float(np.abs(m_al - sixteen).max()) <= 0.5,
      (got["methods"], float(np.abs(m_al - sixteen).max())))
plan_5 = N.Plan(26914, 5.0, NA.box[0] + 37.3, NA.box[3] - 21.7, 100, 80)
got = N.build(out_path("mean_5.tif"), plan_5, nsrc, [NA])
m5, i5 = read(out_path("mean_5.tif"))
want5, share5 = true_mean(plan_5, NA, na)
check("cells of 5 m whose corners are not on the image's cells: each is the mean of the image's cells it covers, each weighted by the share of it under the cell",
      i5["mask"].all() and bool((share5 > 0.999999).all()) and float(np.abs(m5 - want5).max()) <= 0.5 + 1e-6,
      float(np.abs(m5 - want5).max()))
plan_s = N.Plan(26914, 5.0, NA.box[0] + 200.0, NA.box[3] - 20.0, 60, 80)
got = N.build(out_path("seam.tif"), plan_s, Local([NA, NB]), [NA, NB])
ms, i_s = read(out_path("seam.tif"))
wa, _sa = true_mean(plan_s, NA, na)
wb, sb_ = true_mean(plan_s, NB, nb)
on_b = sb_ > 0.999999
part_b = (sb_ > 0) & ~on_b
want_s = np.where(on_b[None], wb, wa)
check("where a later image ends inside a cell: the cells wholly on it hold its means, and a cell only partly on it keeps the mean of the WHOLE cell from the image beneath",
      i_s["mask"].all() and int(part_b.sum()) == 80 and float(np.abs(ms - want_s).max()) <= 0.5 + 1e-6
      and float(np.abs(ms[:, part_b] - wb[:, part_b]).max()) > 5,
      (int(part_b.sum()), float(np.abs(ms - want_s).max())))
plan_o = N.Plan(26914, 5.0, NA.box[0] - 12.5, NA.box[3] - 20.0, 20, 10)
got = N.build(out_path("outer.tif"), plan_o, nsrc, [NA])
mo, i_o = read(out_path("outer.tif"))
wo, _so = true_mean(plan_o, NA, na)
check("at the outer edge of the imagery: the cells off it are NoData, a cell half on it is imagery (the part on the image is all there is), and the cells beside that one are whole means",
      not i_o["mask"][:, :2].any() and i_o["mask"][:, 2:].all() and float(np.abs(mo[:, :, 3:] - wo[:, :, 3:]).max()) <= 0.5 + 1e-6,
      (i_o["mask"][0, :4].tolist(), float(np.abs(mo[:, :, 3:] - wo[:, :, 3:]).max())))
check("the rows of means read at a time: about eight million cells of the imagery, one row at the least, and none where the cells are not means",
      N.mean_rows(plan_5, [NA]) == int(N.MEAN_CELLS // (100 * (5 / 0.6) ** 2)) and N.mean_rows(N.Plan(26914, 30.0, 0, 0, 5000, 100), [NA]) == 1
      and N.mean_rows(plan1, [A, B]) is None,
      (N.mean_rows(plan_5, [NA]), N.mean_rows(plan1, [A, B])))
steps = []
with pointed(N, MEAN_CELLS=70000):                             # ten rows of this plan at a time
    got = N.build(out_path("mean_parts.tif"), plan_5, nsrc, [NA], step=lambda d, t, label: steps.append((d, t, label)))
mp, _i = read(out_path("mean_parts.tif"))
check("means read ten rows at a time are the means read in one piece",
      float(np.abs(mp - want5).max()) <= 0.5 + 1e-6 and int(np.abs(mp.astype(int) - m5.astype(int)).max()) <= 1,
      float(np.abs(mp - want5).max()))
check("... and progress is counted in rows, to the last row",
      len(steps) == 8 and steps[0][:2] == (10, 80) and steps[-1][:2] == (80, 80) and "of 80 rows" in steps[0][2], steps[:2] + steps[-1:])
looks = []


def stop_at_fourth_look():
    looks.append(1)
    return len(looks) >= 4


with pointed(N, MEAN_CELLS=70000):
    raises("cancelled between two reads of one strip of means: the run stops there", N.Cancelled,
           lambda: N.build(out_path("mean_c.tif"), plan_5, nsrc, [NA], cancelled=stop_at_fourth_look))
check("... and nothing it had begun to write is left", not os.path.exists(out_path("mean_c.tif")) and len(looks) == 4, len(looks))
reads, real_layers = [], N._read_layers


def counting(layers, row0, nrows, service, cancelled):
    reads.append((row0, nrows))
    return real_layers(layers, row0, nrows, service, cancelled)


low = [(plan_5.x0 + 50, plan_5.y1 - 390), (plan_5.x0 + 450, plan_5.y1 - 390), (plan_5.x0 + 450, plan_5.y1 - 310),
       (plan_5.x0 + 50, plan_5.y1 - 310)]
with pointed(N, MEAN_CELLS=70000, _read_layers=counting):
    got = N.build(out_path("mean_poly.tif"), plan_5, nsrc, [NA], [polygon_wkb(low)])
check("means cut to a polygon: the rows that lie wholly outside the polygon are not read",
      reads == [(60, 10), (70, 10)] and got["with_imagery"] == got["wanted"] > 0, (reads, got["wanted"]))


class Slow(Local):
    rate = 1.0e4


big5 = N.Plan(26914, 5.0, 0, 0, 480, 480)
s_big = N.size_sentence(big5, 1, Slow([NA]), year=2023, own=0.6)
s_own = N.size_sentence(N.Plan(26914, 0.6, 0, 0, 4000, 4000), 1, Slow([NA]), year=2023, own=0.6)
check("the sentence on size and time at a larger cell size: the cells written, and that every one of the imagery's own cells is read",
      "480 by 480 cells of 5 m (230,400 cells)" in s_big and "the mean of the imagery's own cells of 0.6 m that it covers" in s_big
      and "reads every one of those (16,000,000 cells)" in s_big and "every one of those" not in s_own
      and ", and about" in s_own, (s_big, s_own))
check("... and the time is that of reading the imagery's own cells, not that of the cells written",
      abs(N.cells_read(big5, 0.6) - 16000000.0) < 1 and N.cells_read(big5) == 230400.0
      and abs(N.seconds_for(big5, 1, Slow([NA]), 0.6) - (1600.0 + 2.8)) < 1e-3
      and abs(N.seconds_for(N.Plan(26914, 0.6, 0, 0, 4000, 4000), 1, Slow([NA]), 0.6) - (1600.0 + 2.8)) < 1e-3,
      (N.cells_read(big5, 0.6), N.seconds_for(big5, 1, Slow([NA]), 0.6)))

# ---- build: files that are not as the sample was -----------------------------------------------------------------
# The images measured have four plain bands, no NoData value and no mask. A file may differ: GDAL itself calls
# the fourth band of a four-band 8-bit file "alpha" unless told otherwise, and a file may declare a NoData value.
# Neither may turn a dark cell or a cell of no near infrared into "no imagery". A mask of the file's own is the
# one thing that does.
OZ = (XA + 40, Y0 + 140, XA + 80, Y0 + 170)                    # dark cells in each of the odd files
E = make_image("m_e", 26914, XA, Y0 + 300, 300, 200, 1.0, 50, 2020, "2020-07-01", zero=OZ,
               options=["TILED=YES", "COMPRESS=DEFLATE"])
F = make_image("m_f", 26914, XA, Y0 + 300, 300, 200, 1.0, 60, 2019, "2019-07-01", zero=OZ, nodata=0)
G = make_image("m_g", 26914, XA, Y0 + 300, 300, 200, 1.0, 70, 2023, "2023-09-01", zero=OZ, collar=20)
H3 = make_image("m_h", 26914, XA, Y0 + 300, 300, 200, 1.0, 80, 2018, "2018-07-01", bands=3,
                options=["TILED=YES", "COMPRESS=DEFLATE"])
_e, _f, _g, _a = (gdal.Open(im.href) for im in (E, F, G, A))
check("(the test's own files: one calls its fourth band transparency, one declares 0 as NoData, one has a mask)",
      _e.GetRasterBand(4).GetColorInterpretation() == gdal.GCI_AlphaBand
      and _f.GetRasterBand(1).GetNoDataValue() == 0
      and _g.GetRasterBand(1).GetMaskFlags() == gdal.GMF_PER_DATASET
      and _a.GetRasterBand(1).GetMaskFlags() == gdal.GMF_ALL_VALID,
      (_e.GetRasterBand(4).GetColorInterpretation(), _f.GetRasterBand(1).GetNoDataValue(),
       _g.GetRasterBand(1).GetMaskFlags(), _a.GetRasterBand(1).GetMaskFlags()))
_e = _f = _g = _a = None
odd_plan = N.Plan(26914, 1.0, XA - 10, Y0 + 310, 320, 220)
odd4 = N.Plan(26914, 4.0, XA - 12, Y0 + 312, 81, 56)
for im, label in ((E, "a fourth band called transparency"), (F, "0 declared as NoData")):
    w_o, t_o = truth(odd_plan, [im])
    got = N.build(out_path("odd_%s.tif" % im.id), odd_plan, Local([im]), [im])
    ao, io = read(out_path("odd_%s.tif" % im.id))
    check("a file with %s: all four bands are values, the dark cells too, and every cell of it is imagery" % label,
          np.array_equal(ao, w_o) and np.array_equal(io["mask"], t_o) and got["methods"] == ["own"]
          and (ao[:, 140:170, 50:90] == 0).all() and io["mask"][140:170, 50:90].all(), int((ao != w_o).sum()))
    got = N.build(out_path("odd4_%s.tif" % im.id), odd4, Local([im]), [im])
    ao, io = read(out_path("odd4_%s.tif" % im.id))
    check("... and the same when its cells are averaged to larger ones",
          got["methods"] == ["average"] and (ao[:, 36:42, 14:22] == 0).all() and io["mask"][36:42, 14:22].all()
          and (ao[2][io["mask"]][ao[3][io["mask"]] > 0] == im.gsd * 0 + (50 if im is E else 60)).mean() > 0.9
          and int(io["mask"].sum()) in range(74 * 49, 77 * 52), (got["methods"], int(io["mask"].sum())))
w_g, t_g = truth(odd_plan, [G])
inner = np.zeros_like(t_g)
inner[30:190, 30:290] = True
got = N.build(out_path("odd_g.tif"), odd_plan, Local([G]), [G])
ag, ig = read(out_path("odd_g.tif"))
check("a file with a mask of its own: the cells its mask leaves out are not imagery, the others are, dark ones too",
      np.array_equal(ig["mask"], inner) and np.array_equal(ag[:, inner], w_g[:, inner]) and ig["mask"][140:170, 50:90].all(),
      int((ig["mask"] != inner).sum()))
got = N.build(out_path("odd_ga.tif"), odd_plan, Local([A, G]), [A, G])
aga, iga = read(out_path("odd_ga.tif"))
w_a, t_a = truth(odd_plan, [A])
check("... and an earlier image shows through where the later one's mask leaves cells out",
      np.array_equal(aga[:, inner], w_g[:, inner]) and (aga[2][inner] == 70).mean() > 0.95
      and np.array_equal(aga[:, t_a & ~inner], w_a[:, t_a & ~inner]) and (aga[2][t_a & ~inner] == 10).mean() > 0.95
      and np.array_equal(iga["mask"], t_a), (np.unique(aga[2][inner]), np.unique(aga[2][t_a & ~inner])))
got = N.build(out_path("odd4_g.tif"), odd4, Local([G]), [G])
ag4, ig4 = read(out_path("odd4_g.tif"))
check("... and the mask is kept when the cells are averaged to larger ones",
      not ig4["mask"][:7].any() and not ig4["mask"][:, :7].any() and ig4["mask"][12:44, 14:70].all()
      and (ag4[2][ig4["mask"]] >= 69).mean() > 0.95 and int(ig4["mask"].sum()) == 65 * 40, int(ig4["mask"].sum()))
raises("an image of three bands has no near infrared band: an error that says so", N.NaipError,
       lambda: N.build(out_path("three.tif"), odd_plan, Local([H3]), [H3]), "no near infrared band")
check("... and nothing was written", not os.path.exists(out_path("three.tif")))
M = make_image("m_m", 26914, XA + 250.4, Y0 + 300.3, 300, 200, 1.0, 90, 2023, "2023-09-02")
got = N.build(out_path("moved.tif"), odd_plan, Local([A, M]), [A, M])
am, imv = read(out_path("moved.tif"))
w_m, t_m = truth(odd_plan, [A, M])
check("images of one year on two grids of cells: each keeps its values, the one off the grid moved by under half a cell",
      got["methods"] == ["moved", "own"] and abs(got["shift"] - 0.4) < 1e-6 and np.array_equal(am, w_m)
      and np.array_equal(imv["mask"], t_m) and set(np.unique(am[2])) == {0, 10, 90}, (got["methods"], got["shift"]))

# ---- build: two UTM zones -------------------------------------------------------------------------------------
src3 = Local([A, B, C])
plan2 = N.plan_for((QX - 250, QY - 100, QX + 250, QY + 100), 26915, 1.0, (C.box[0], C.box[3]))
got = N.build(out_path("zones.tif"), plan2, src3, [A, B, C])
az, infoz = read(out_path("zones.tif"))
check("two zones: the images of the output's zone keep their cells, those of the other are reprojected",
      got["methods"] == ["bilinear", "own"] and got["with_imagery"] == got["wanted"] == plan2.cells
      and infoz["epsg"] == "26915", (got["methods"], got["with_imagery"], got["wanted"]))
wc, _wv = truth(plan2, [C])
c_there = truth(plan2, [C])[1]
check("two zones: the zone's own image lies on top and the other fills the rest",
      np.array_equal(az[:, c_there], wc[:, c_there]) and (az[2][~c_there] == 20).all() and 0 < int((~c_there).sum()),
      np.unique(az[2]))
cols_w = np.nonzero(~c_there.any(axis=0))[0]
xc, yc = plan2.x0 + cols_w + 0.5, plan2.y1 - 100.5
back = np.array([to(26915, 26914, float(x), yc)[0] for x in xc])
expect = (back - 0.5) % 251
usable = (expect > 5) & (expect < 245)
check("two zones: the reprojected image is in its place, to well within a cell",
      usable.sum() > 50 and float(np.abs(az[0][100, cols_w][usable] - expect[usable]).max()) < 0.75,
      float(np.abs(az[0][100, cols_w][usable] - expect[usable]).max()) if usable.any() else "no cells")


# ---- build: a source that sends tiles ---------------------------------------------------------------------------
class Tiles(object):
    name = N.SOURCE_USGS
    words = "the test's own tiles"
    rate = 1.0e6
    tile = 256

    def __init__(self, images, rows=None):
        self.images, self.asked, self.kept = images, [], []
        self.rows = rows if rows is not None else [(2023, "2023-07-20", 1.0, "KS"), (2023, "2023-07-01", 1.0, "KS"),
                                                   (2021, "2021-06-15", 2.0, "KS")]

    def newest(self, box, cancelled=None):
        return list(self.rows)

    def keep_year(self, year):
        self.kept.append(year)

    def read_tile(self, epsg, x0, y1, cols, rows, cell, cancelled=None):
        self.asked.append((cols, rows))
        return truth(N.Plan(epsg, cell, x0, y1, cols, rows), self.images)[0]

    def renewed(self):
        return False

    def scrub(self, text):
        return str(text)


tiles = Tiles([A, B])
got = N.build(out_path("tiles.tif"), plan1, tiles, None)
at, infot = read(out_path("tiles.tif"))
dark = np.zeros_like(there)
dark[zr0:zr0 + 40, zc0:zc0 + 60] = True
check("tiles: fifteen tiles of at most 256 cells make the same raster as the files do",
      len(tiles.asked) == 15 and max(max(t) for t in tiles.asked) <= 256 and np.array_equal(at[:, there], want[:, there]),
      (len(tiles.asked), tiles.asked[:4]))
check("tiles: the service marks nothing as empty, so a cell of 0 in all four bands is NoData (as the help says)",
      np.array_equal(infot["mask"], there & ~dark), int((infot["mask"] != (there & ~dark)).sum()))
tiles = Tiles([A, B])
got = N.build(out_path("tiles_tri.tif"), plan1, tiles, None, [polygon_wkb(TRI)])
check("tiles: the tiles that lie wholly outside the polygons are not asked for",
      0 < len(tiles.asked) < 15 and abs(got["wanted"] - int(tri_in.sum())) <= 3, len(tiles.asked))

# ---- build: stopping and failing ------------------------------------------------------------------------------
calls = []


def stop_at_third():
    calls.append(1)
    return len(calls) >= 4


three = [out_path("c.tif"), out_path("c_ndvi.tif"), out_path("c_ndwi.tif")]
with pointed(N, STRIP_CELLS=1200 * 256):
    raises("cancelled while reading: the run stops", N.Cancelled,
           lambda: N.build(three[0], plan1, src, [A, B], None, 0.0, three[1], three[2], cancelled=stop_at_third))
check("... and nothing it had begun to write is left", not any(os.path.exists(p) or os.path.exists(p + ".aux.xml")
                                                               for p in three), os.listdir(os.path.dirname(three[0])))
gone = N.Image("m_gone", 2023, "2023-07-02", "ks", 1.0, 26914, A.box, A.lonlat, os.path.join(work, "images", "gone.tif"))
with pointed(time, sleep=lambda s: None):
    raises("an image that cannot be opened: an error that says so", N.NaipError,
           lambda: N.build(out_path("gone.tif"), plan1, src, [A, gone]), "broke off three times")
check("... and nothing was written", not os.path.exists(out_path("gone.tif")))
raises("no images at all: an error", N.NaipError, lambda: N.build(out_path("no.tif"), plan1, src, []), "no images")
check("... and nothing was written", not os.path.exists(out_path("no.tif")))
raises("a plan of no cells: an error", N.NaipError,
       lambda: N.build(out_path("no.tif"), N.Plan(26914, 1.0, 0, 0, 0, 5), src, [A]), "no cells")

real_read = N.Mosaic.read
breaks = {"left": 0, "seen": 0}


def breaking(self, row0, nrows):
    if breaks["left"] > 0:
        breaks["left"] -= 1
        breaks["seen"] += 1
        raise RuntimeError("HTTP response code: 403 - https://x.blob/naip/m.tif?sv=2024&se=2026-12-04&sig=SECRETSECRET")
    return real_read(self, row0, nrows)


with pointed(N.Mosaic, read=breaking), pointed(time, sleep=lambda s: None):
    breaks.update(left=1, seen=0)
    got = N.build(out_path("once.tif"), plan1, src, [A, B])
    ao, infoo = read(out_path("once.tif"))
    check("a read that breaks off once is made again, and the result is whole",
          breaks["seen"] == 1 and np.array_equal(ao[:, there], want[:, there]) and np.array_equal(infoo["mask"], there))
    breaks.update(left=99, seen=0)
    text = raises("a read that breaks off three times: an error that says where from, with no signature in it",
                  N.NaipError, lambda: N.build(out_path("thrice.tif"), plan1, src, [A, B], None, 0.0,
                                               out_path("thrice_ndvi.tif")), "broke off three times", "SECRETSECRET")
    check("... three tries and no more; nothing left behind",
          breaks["seen"] == 3 and not os.path.exists(out_path("thrice.tif")) and not os.path.exists(out_path("thrice_ndvi.tif")),
          breaks["seen"])

renewing = Local([A, B])
renewing.renew_at = 2
with pointed(N, STRIP_CELLS=1200 * 256):
    got = N.build(out_path("renew.tif"), plan1, renewing, [A, B])
ar, infor = read(out_path("renew.tif"))
check("a token replaced part way: the images are opened again with the new one, and the result is whole",
      renewing.paths == 4 and np.array_equal(ar[:, there], want[:, there]) and np.array_equal(infor["mask"], there),
      renewing.paths)

# ---- the Planetary Computer's catalog and token, against the stand-in --------------------------------------------
BOX = (-98.02, 38.48, -97.96, 38.52)
SECRET = "sv=2024-05-04&se=2026-12-03T23%3A00%3A00Z&sr=c&sp=rl&sig=SECRETSECRET%2Babc"
with StandIn() as web:
    with pointed(N, STAC=web.url + "stac", TOKEN_URL=web.url + "token"):
        pc = N.PlanetaryComputer()
        five = [stac_item("p%d" % i, 2023 if i < 3 else 2021, "2023-07-0%d" % (i + 1) if i < 3 else "2021-06-11",
                          "code" if i % 2 else "epsg", href="https://example.blob/naip/p%d.tif" % i) for i in range(5)]

        def pages(req):
            body = req.json()
            if body.get("token") == "next:2":
                return {"features": five[3:], "links": [{"rel": "self", "href": web.url + "stac/search"}]}
            return {"features": five[:3], "links": [
                {"rel": "next", "href": web.url + "stac/search", "method": "POST", "body": dict(body, token="next:2")}]}

        web.answer("/stac/search", handler=pages)
        images, complete = pc.search(BOX)
        asked = web.asked("/stac/search")
        first = asked[0].json()
        check("the catalog is asked by POST for the NAIP images on the rectangle, 250 at a time, under the add-in's name",
              asked[0].method == "POST" and first["collections"] == ["naip"] and first["bbox"] == list(BOX)
              and first["limit"] == 250 and "datetime" not in first
              and asked[0].headers.get("user-agent") == N.USER_AGENT and "json" in asked[0].headers.get("content-type", ""),
              (first, asked[0].headers))
        check("two pages: both are read, the second asked for with the first's token and the same rectangle",
              complete and [im.id for im in images] == ["p0", "p1", "p2", "p3", "p4"] and len(asked) == 2
              and asked[1].json().get("token") == "next:2" and asked[1].json()["bbox"] == list(BOX),
              ([im.id for im in images], len(asked)))
        check("... each image with its year, zone and file", [(im.year, im.epsg) for im in images] ==
              [(2023, 26914)] * 3 + [(2021, 26914)] * 2 and images[4].href.endswith("p4.tif"))

        web.forget()
        web.answer("/stac/search", handler=pages)
        images, complete = pc.search(BOX, 2023)
        check("one year: the catalog is asked for that NAIP year (not for a span of dates), and an image of another year "
              "it sends is left out",
              web.asked("/stac/search")[0].json().get("query") == {"naip:year": {"eq": "2023"}}
              and "datetime" not in web.asked("/stac/search")[0].json()
              and [im.id for im in images] == ["p0", "p1", "p2"], web.asked("/stac/search")[0].json())

        # (independent review, 2026-12-25: a year was asked for by its dates, 1 January to 31 December, so an image of
        # NAIP year 2021 that was flown on 14 January 2022 was never listed. The real catalog holds such images.)
        flown_late = [stac_item("fl_m_20220114", 2021, "2022-01-14"), stac_item("fl_m_20230107", 2023, "2023-01-07")]

        def as_the_catalog(req):                               # answers by NAIP year, or by date, as it is asked
            body = req.json()
            feats = list(flown_late)
            want = ((body.get("query") or {}).get("naip:year") or {}).get("eq")
            if want is not None:
                feats = [f for f in feats if str(f["properties"]["naip:year"]) == str(want)]
            if body.get("datetime"):
                a_, b_ = body["datetime"].split("/")
                feats = [f for f in feats if a_ <= f["properties"]["datetime"] <= b_]
            return {"features": feats, "links": []}

        web.forget()
        web.answer("/stac/search", handler=as_the_catalog)
        images, complete = pc.search(BOX, 2021)
        check("an image of NAIP year 2021 that was flown in January 2022 is found when 2021 is asked for",
              [(im.id, im.year, im.day) for im in images] == [("fl_m_20220114", 2021, "2022-01-14")],
              [(im.id, im.year, im.day) for im in images])
        check("... and is no image of 2022", pc.search(BOX, 2022)[0] == [])
        web.forget()
        web.answer("/stac/search", handler=as_the_catalog)
        check("... and the years found by asking year by year hold 2021",
              sorted(N.years_asked(pc, BOX)) == [2021, 2023], sorted(N.years_asked(pc, BOX)))

        def token_only(req):                                   # the token alone, to be laid over the request
            if req.json().get("token") == "t2":
                return {"features": five[3:], "links": []}
            return {"features": five[:3], "links": [{"rel": "next", "href": web.url + "stac/search", "method": "POST",
                                                     "merge": True, "body": {"token": "t2"}}]}

        web.forget()
        web.answer("/stac/search", handler=token_only)
        images, complete = pc.search(BOX)
        second = web.asked("/stac/search")[1].json()
        check("a next page given as a token alone: the rectangle and the collection are sent with it",
              len(images) == 5 and complete and second["collections"] == ["naip"] and second["bbox"] == list(BOX)
              and second["token"] == "t2", second)

        def in_address(req):                                   # the token in the link's address, no body
            if req.json().get("token") == "t3":
                return {"features": five[3:], "links": []}
            return {"features": five[:3], "links": [{"rel": "next", "href": web.url + "stac/search?token=t3"}]}

        web.forget()
        web.answer("/stac/search", handler=in_address)
        images, complete = pc.search(BOX)
        check("a next page given as an address with a token: read too", len(images) == 5 and complete, len(images))

        web.forget()
        web.answer("/stac/search", handler=lambda req: {"features": five[:2], "links": [
            {"rel": "next", "href": web.url + "stac/search", "method": "POST", "body": dict(req.json(), token="again")}]})
        images, complete = pc.search(BOX, most_pages=3)
        # (the same two images three times are two images: an image listed twice is kept once, 26 December 2026)
        check("a catalog that always says there is more: reading stops at the limit, and says it is not complete",
              len(web.requests) == 3 and len(images) == 2 and complete is False,
              (len(web.requests), len(images), complete))
        web.forget()
        web.answer("/stac/search", json={"features": [], "links": [{"rel": "next", "href": web.url + "stac/search?token=x"}]})
        images, complete = pc.search(BOX)
        check("a catalog that sends only empty pages, each naming a next one: asked twice, no more, and the list "
              "is not called complete", images == [] and complete is False and len(web.requests) == N.EMPTY_PAGES == 2,
              (len(images), complete, len(web.requests)))

        def gap(req):                                          # an empty page in the middle of the list
            token = req.json().get("token")
            if token == "t2":
                return {"features": [], "links": [{"rel": "next", "href": web.url + "stac/search?token=t3"}]}
            if token == "t3":
                return {"features": five[2:], "links": []}
            return {"features": five[:2], "links": [{"rel": "next", "href": web.url + "stac/search?token=t2"}]}

        web.forget()
        web.answer("/stac/search", handler=gap)
        images, complete = pc.search(BOX)
        check("an empty page in the middle of the list does not end it: the next page is read too",
              len(images) == 5 and complete is True and len(web.requests) == 3, (len(images), complete, len(web.requests)))
        web.forget()
        web.answer("/stac/search", json={"features": [stac_item("ok", 2023, "2023-07-01"), {"id": "bare"},
                                                      stac_item("nohref", 2023, "2023-07-01", drop=("href",))], "links": []})
        check("images that lack what is needed are left out, the others kept", [im.id for im in pc.search(BOX)[0]] == ["ok"])
        web.forget()
        web.answer("/stac/search", json={"features": [], "links": []})
        raises("cancelled before the catalog is asked: the run stops", N.Cancelled, lambda: pc.search(BOX, cancelled=lambda: True))
        check("... and the catalog was not asked", web.requests == [])

        # the catalog fails
        for how, kw, has in (("refuse", {}, "could not be reached"), ("cut", {"body": json.dumps({"features": five}).encode()}, "broke off"),
                             ("cut stream", {"body": json.dumps({"features": five}).encode()}, None)):
            web.forget()
            web.fail("/stac/search", how, **kw)
            raises("the catalog fails (%s): an error a user can act on" % how, N.NaipError, lambda: pc.search(BOX), has)
        for status, has in ((500, "(500)"), (503, "(503)"), (404, "(404)"), (429, "limiting requests")):
            web.forget()
            web.answer("/stac/search", status=status, body='{"detail": "no"}')
            raises("the catalog answers %d: an error that says so" % status, N.NaipError, lambda: pc.search(BOX), has)
        web.forget()
        web.answer("/stac/search", body="<html><body>Service is being updated</body></html>", headers={"Content-Type": "text/html"})
        raises("the catalog sends a web page in place of its answer: an error", N.NaipError, lambda: pc.search(BOX),
               "could not be read")
        web.forget()
        web.fail("/stac/search", "silence", seconds=4.0)
        began = time.time()
        raises("the catalog says nothing: the wait ends at the time allowed", N.NaipError,
               lambda: pc.search(BOX, timeout=1), "could not be reached")
        check("... after about a second", time.time() - began < 3.5, time.time() - began)

        # the token
        web.forget()
        soon = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=58)).strftime("%Y-%m-%dT%H:%M:%SZ")
        web.answer("/token", json={"msft:expiry": soon, "token": SECRET})
        pc = N.PlanetaryComputer()
        path = pc.path(i1)
        check("a token is asked for when the first file's path is made, once, under the add-in's name",
              len(web.asked("/token")) == 1 and web.asked("/token")[0].method == "GET"
              and web.asked("/token")[0].headers.get("user-agent") == N.USER_AGENT, len(web.asked("/token")))
        check("the path GDAL opens: read in pieces, no folder listing, the file's address with the token after it",
              path.startswith("/vsicurl?empty_dir=yes&max_retry=3&retry_delay=2&url=")
              and N.urllib.parse.unquote(path.split("&url=", 1)[1]) == i1.href + "?" + SECRET, path[:70])
        check("the paths just made are current: nothing is to be opened again, and the token is not asked for again",
              pc.renewed() is False and pc.renewed() is False and len(web.asked("/token")) == 1)
        clean = pc.scrub("could not open %s and %s?%s" % (path, i1.href, SECRET))
        check("the token is taken out of any text before it is shown: neither whole nor its signature remains",
              "SECRETSECRET" not in clean and SECRET not in clean and "x.tif" in clean, clean)
        check("... nor a signature of another token in an error GDAL wrote",
              "abc123" not in N.PlanetaryComputer().scrub("HTTP 403 https://x.blob/a.tif?sv=1&sig=abc123%2Bdef&se=2026"))
        check("the token's own time of expiry is read (58 minutes from now)", 55 * 60 < pc._expires - time.time() < 59 * 60,
              pc._expires - time.time())
        # the service gives the same token to every request until it replaces it
        late = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
        web.forget()
        web.answer("/token", json={"msft:expiry": late, "token": SECRET})
        pc._expires, pc._asked = time.time() + 7 * 60, time.time() - 3600
        check("a token with seven minutes left is not asked for again", pc.renewed() is False and len(web.asked("/token")) == 0,
              len(web.asked("/token")))
        pc._expires = time.time() + 3 * 60
        check("a token with under five minutes left is asked for again; the SAME token come back is no replacement: "
              "nothing is opened again", pc.renewed() is False and len(web.asked("/token")) == 1, len(web.asked("/token")))
        check("... and it is not asked for again at every read: once a minute at most",
              [pc.renewed() for _ in range(5)] == [False] * 5 and len(web.asked("/token")) == 1, len(web.asked("/token")))
        pc._asked = time.time() - 61
        check("... a minute later it is asked for once more", pc.renewed() is False and len(web.asked("/token")) == 2,
              len(web.asked("/token")))
        web.forget()
        web.answer("/token", json={"msft:expiry": soon, "token": SECRET.replace("SECRETSECRET", "ANOTHERTOKEN")})
        pc._asked = time.time() - 61
        check("when the service gives ANOTHER token the engine is told to open the files again, once",
              pc.renewed() is True and pc.renewed() is False and len(web.asked("/token")) == 1
              and "ANOTHERTOKEN" in N.urllib.parse.unquote(pc.path(i1)), len(web.asked("/token")))
        check("... and with most of an hour left it is not asked for again", pc.renewed() is False and len(web.asked("/token")) == 1)
        web.forget()
        web.answer("/token", json={"msft:expiry": soon, "token": SECRET})
        pc._asked = time.time() - 6
        pc.refresh()
        check("after a read that failed the token is asked for again (it may have run out), and the new one is used",
              len(web.asked("/token")) == 1 and "SECRETSECRET" in N.urllib.parse.unquote(pc.path(i1)) and pc.renewed() is False,
              len(web.asked("/token")))
        pc.refresh()
        check("... but not twice within a few seconds", len(web.asked("/token")) == 1, len(web.asked("/token")))
        web.forget()
        web.answer("/token", status=503, body="busy")
        pc._asked = time.time() - 6
        held = pc._token
        pc.refresh()
        check("... and a token service that does not answer then is not an error of its own: the token held is kept",
              pc._token == held and len(web.asked("/token")) == 1)
        for label, rule in (("an error", lambda: web.answer("/token", status=500, body="no")),
                            ("an answer with no token", lambda: web.answer("/token", json={"msft:expiry": soon})),
                            ("a web page", lambda: web.answer("/token", body="<html>busy</html>")),
                            ("an answer cut short", lambda: web.fail("/token", "cut", body=json.dumps({"token": SECRET}).encode()))):
            web.forget()
            rule()
            raises("the token service gives %s: an error, with no token in it" % label, N.NaipError,
                   lambda: N.PlanetaryComputer().renewed(), None, "SECRETSECRET")

        # what the dialog asks
        web.forget()
        N._YEARS.clear()
        web.answer("/stac/search", json={"features": five, "links": []})
        y1 = N.years_at(BOX)
        y2 = N.years_at(BOX)
        check("the dialog's question: the years on the rectangle, how many images, the cells, how much is covered",
              sorted(y1) == [2021, 2023] and y1[2023]["images"] == 3 and y1[2023]["gsd"] == 0.6 and y1[2023]["share"] == 1.0, y1)
        check("... asked of the catalog once for a rectangle, and remembered", y2 == y1 and len(web.requests) == 1,
              len(web.requests))

        # a rectangle with more images than the catalog lists for the dialog: the list is cut short, and the
        # years are asked of the catalog one by one (they were taken from the rectangle's middle point)
        this_year = datetime.date.today().year
        on_edge = {2024: [stac_item("e24", 2024, "2024-07-04")], 2022: [stac_item("e22", 2022, "2022-06-30", gsd=0.3)]}

        def cut_short(req):
            body = req.json()
            # one year, by itself (by its NAIP year; an engine that asks by dates is answered too, and fails the check
            # of what was asked)
            when = ((body.get("query") or {}).get("naip:year") or {}).get("eq") or (body.get("datetime") or "")[:4]
            if when:
                return {"features": on_edge.get(int(when), []), "links": []}
            if max(body["bbox"][2] - body["bbox"][0], body["bbox"][3] - body["bbox"][1]) < 0.01:
                return {"features": five[3:], "links": []}      # the middle point: the older year only
            return {"features": five[:3], "links": [               # all years: 2023, and always more to come
                {"rel": "next", "href": web.url + "stac/search", "method": "POST", "body": dict(body, token="more")}]}

        web.forget()
        N._YEARS.clear()
        web.answer("/stac/search", handler=cut_short)
        big = N.years_at((-99.0, 38.0, -97.0, 40.0))
        sent = [r.json() for r in web.asked("/stac/search")]
        single = [b for b in sent if b.get("query")]
        check("the dialog's question on a rectangle of more images than the catalog lists at once: every year with "
              "imagery anywhere on it, the year the cut list held and the years found by asking",
              sorted(big) == [2022, 2023, 2024], sorted(big))
        check("... each year asked of the catalog by itself on the WHOLE rectangle, a few images at a time, from this "
              "year back to the catalog's first, and the year the list held not asked again; the middle point is "
              "not asked",
              [int(b["query"]["naip:year"]["eq"]) for b in single] == [y for y in range(this_year, 2009, -1) if y != 2023]
              and all(b["limit"] == N.FEW and b["bbox"] == [-99.0, 38.0, -97.0, 40.0] for b in single)
              and len(sent) == N.DIALOG_PAGES + len(single), ([b.get("query") for b in sent], len(sent)))
        check("... a year's images are not counted there (0) and its share is not known, its cells are those seen",
              all(f["images"] == 0 and f["share"] is None for f in big.values()) and big[2022]["gsd"] == 0.3
              and big[2023]["gsd"] == 0.6, big)
        web.forget()
        N._YEARS.clear()
        N._YEARS_FAILED.clear()
        web.answer("/stac/search", handler=cut_short)
        with pointed(N, DIALOG_WAIT=-1.0):
            raises("the dialog does not wait for those questions beyond its time: an error it takes as no answer",
                   N.NaipError, lambda: N.years_at((-99.0, 38.0, -97.0, 40.0)), "took too long")
        N._YEARS_FAILED.clear()
        raises("the questions about single years stop when the run is cancelled", N.Cancelled,
               lambda: N.years_asked(pc, BOX, cancelled=lambda: True))
        check("no request the stand-in could not answer", web.unanswered == [], web.unanswered)


# ---- The National Map's image service, against the stand-in ----------------------------------------------------
def tiff_bytes(a):
    name = "/vsimem/naip_test_tile.tif"
    ds = gdal.GetDriverByName("GTiff").Create(name, a.shape[2], a.shape[1], a.shape[0], gdal.GDT_Byte)
    ds.WriteArray(a)
    ds = None
    f = gdal.VSIFOpenL(name, "rb")
    gdal.VSIFSeekL(f, 0, 2)
    size = gdal.VSIFTellL(f)
    gdal.VSIFSeekL(f, 0, 0)
    body = gdal.VSIFReadL(1, size, f)
    gdal.VSIFCloseL(f)
    gdal.Unlink(name)
    return bytes(body)


def tile_of(req):
    x0, y0, x1, y1 = (float(v) for v in req.one("bbox").split(","))
    cols, rows = (int(v) for v in req.one("size").split(","))
    return 200, {"Content-Type": "image/tiff"}, tiff_bytes(cells(x0, y1, cols, rows, (x1 - x0) / cols, 77))


ms = lambda y, m, d: int((datetime.datetime(y, m, d) - datetime.datetime(1970, 1, 1)).total_seconds() * 1000)  # noqa: E731
with StandIn() as web:
    with pointed(N, USGS=web.url + "usgs", USGS_TIMEOUT=2):
        nm = N.NationalMap(pause=0.0)
        web.answer("/usgs/query", json={"features": [
            {"attributes": {"Name": "m_1", "Year": 2021, "acquisition_date": ms(2021, 6, 11), "resolution_value": 0.6,
                            "resolution_units": "Meter", "State": "KS", "Category": 1}},
            {"attributes": {"Name": "m_2", "Year": 2023, "acquisition_date": ms(2023, 7, 23), "resolution_value": 0.3,
                            "resolution_units": "Meter", "State": "KS", "Category": 1, "band_count": 4}},
            {"attributes": {"Name": "m_3", "Year": 2023, "acquisition_date": None, "resolution_value": 1,
                            "resolution_units": "Foot", "State": "KS", "Category": 1}},
            {"attributes": {"Name": "odd", "Year": None, "Category": 1}}]})
        rows = nm.newest(BOX)
        q = web.asked("/usgs/query")[0]
        check("the image service's catalog is asked for the images (not the overviews) on the rectangle",
              q.one("where") == "Category = 1" and q.one("geometry") == "-98.02,38.48,-97.96,38.52" and q.one("inSR") == "4269"
              and q.one("f") == "json" and q.one("returnGeometry") == "false" and q.headers.get("user-agent") == N.USER_AGENT,
              q.query)
        check("... its answer: newest first, each with its day, its cell size in meters and its bands when the catalog "
              "gives them; a row with no year left out",
              rows == [(2023, "2023-07-23", 0.3, "KS", 4, "m_2"), (2023, "", 0.3048, "KS", None, "m_3"),
                       (2021, "2021-06-11", 0.6, "KS", None, "m_1")], rows)
        check("... and it is asked for the newest first (it answers with 50 rows at most) and for the band counts",
              q.one("orderByFields") == "Year DESC" and "band_count" in q.one("outFields"), q.query)
        web.forget()
        web.answer("/usgs/query", json={"error": {"code": 400, "message": "Invalid query parameters"}})
        raises("the catalog refuses the question: an error with its words", N.NaipError, lambda: nm.newest(BOX),
               "Invalid query parameters")
        for how, kw in (("refuse", {}), ("cut", {"body": b'{"features": [' + b" " * 3000 + b"]}"}),
                        ("cut stream", {"body": b'{"features": [' + b" " * 3000 + b"]}"})):
            web.forget()
            web.fail("/usgs/query", how, **kw)
            raises("the catalog fails (%s): an error" % how, N.NaipError, lambda: nm.newest(BOX), "could not be reached")
        web.forget()
        web.answer("/usgs/query", status=503, body="busy")
        raises("the catalog answers 503: an error that says so", N.NaipError, lambda: nm.newest(BOX), "(503)")
        web.forget()
        web.answer("/usgs/query", body="<html>Gateway</html>")
        raises("the catalog sends a web page: an error", N.NaipError, lambda: nm.newest(BOX), "could not be reached")

        web.forget()
        web.answer("/usgs/exportImage", handler=tile_of)
        t = nm.read_tile(26914, 584000.0, 4260000.0, 40, 30, 0.3)
        q = web.asked("/usgs/exportImage")[0]
        check("a tile: four 8-bit bands of the rectangle asked for, in its own zone, not resampled by the service",
              q.one("bbox") == "584000.0000,4259991.0000,584012.0000,4260000.0000" and q.one("size") == "40,30"
              and q.one("bboxSR") == q.one("imageSR") == "26914" and q.one("bandIds") == "0,1,2,3" and q.one("format") == "tiff"
              and q.one("pixelType") == "U8" and q.one("interpolation") == "RSP_NearestNeighbor" and q.one("f") == "image",
              q.query)
        check("... and its cells are the ones sent", t.shape == (4, 30, 40) and t.dtype == np.uint8
              and np.array_equal(t, cells(584000.0, 4260000.0, 40, 30, 0.3, 77)))
        check("... with no rule of its own until a run names its year", "mosaicRule" not in q.query, q.query)
        web.forget()
        web.answer("/usgs/exportImage", handler=tile_of)
        one = N.NationalMap(pause=0.0)
        one.keep_year(2023)
        one.read_tile(26914, 584000.0, 4260000.0, 40, 30, 0.3)
        rule = json.loads(web.asked("/usgs/exportImage")[0].one("mosaicRule") or "{}")
        check("a run's year is kept alone: every tile carries a rule that leaves the other years out, so no other "
              "year shows under it", rule.get("where") == "Year = 2023" and rule.get("mosaicMethod") == "esriMosaicAttribute"
              and rule.get("sortField") == "Year" and rule.get("mosaicOperator") == "MT_FIRST", rule)

        web.forget()
        web.answer("/usgs/exportImage", status=504, body="<html>Gateway Time-out</html>", times=2)
        web.answer("/usgs/exportImage", handler=tile_of)
        t = nm.read_tile(26914, 584000.0, 4260000.0, 600, 400, 1.0)
        sizes = [r.one("size") for r in web.requests]
        check("a tile the gateway gives up on twice is asked for again in four pieces, each put in its place",
              sizes == ["600,400", "600,400", "300,200", "300,200", "300,200", "300,200"]
              and np.array_equal(t, cells(584000.0, 4260000.0, 600, 400, 1.0, 77)), sizes)
        web.forget()
        web.answer("/usgs/exportImage", status=504, body="<html>Gateway Time-out</html>")
        raises("a service that gives up on every piece: an error, after a bounded number of requests", N.NaipError,
               lambda: nm.read_tile(26914, 584000.0, 4260000.0, 600, 400, 1.0), "did not send the imagery")
        check("... (two for the tile, two for its first quarter, three for that quarter's first quarter)",
              [r.one("size") for r in web.requests] == ["600,400"] * 2 + ["300,200"] * 2 + ["150,100"] * 3,
              [r.one("size") for r in web.requests])
        whole = tiff_bytes(cells(584000.0, 4260000.0, 200, 200, 1.0, 77))
        for how in ("cut", "cut stream"):
            web.forget()
            web.fail("/usgs/exportImage", how, body=whole)
            raises("a tile cut off on its way (%s) is not used: an error after three tries" % how, N.NaipError,
                   lambda: nm.read_tile(26914, 584000.0, 4260000.0, 200, 200, 1.0), "did not send the imagery")
            check("... three requests (%s)" % how, len(web.requests) == 3, len(web.requests))
        web.forget()
        web.fail("/usgs/exportImage", "cut", body=whole, times=1)
        web.answer("/usgs/exportImage", handler=tile_of)
        t = nm.read_tile(26914, 584000.0, 4260000.0, 200, 200, 1.0)
        check("cut off once and whole the second time: the whole tile is used",
              len(web.requests) == 2 and np.array_equal(t, cells(584000.0, 4260000.0, 200, 200, 1.0, 77)))
        web.forget()
        web.answer("/usgs/exportImage", body='{"error": {"code": 400, "message": "The requested image exceeds the size limit."}}')
        raises("the service answers with words in place of an image: an error that carries them", N.NaipError,
               lambda: nm.read_tile(26914, 584000.0, 4260000.0, 200, 200, 1.0), "exceeds the size limit")
        web.forget()
        web.answer("/usgs/exportImage", body=tiff_bytes(cells(0, 0, 100, 100, 1.0, 5)), headers={"Content-Type": "image/tiff"})
        raises("an image of another size than was asked for is not used", N.NaipError,
               lambda: nm.read_tile(26914, 584000.0, 4260000.0, 200, 200, 1.0), "another size")
        web.forget()
        web.fail("/usgs/exportImage", "silence", seconds=8.0)
        began = time.time()
        raises("the service says nothing: three waits of the time allowed, then an error", N.NaipError,
               lambda: nm.read_tile(26914, 584000.0, 4260000.0, 200, 200, 1.0), "did not send the imagery")
        check("... in about six seconds", time.time() - began < 9.0, time.time() - began)
        web.forget()
        web.answer("/usgs/exportImage", handler=tile_of)
        waiting = N.NationalMap(pause=30.0)
        waiting.read_tile(26914, 584000.0, 4260000.0, 20, 20, 1.0)                # the first goes at once
        began = time.time()
        raises("cancelled while a request waits its turn: the run stops", N.Cancelled,
               lambda: waiting.read_tile(26914, 584000.0, 4260000.0, 20, 20, 1.0, lambda: True))
        check("... at once, and the request is not sent", time.time() - began < 2.0 and len(web.requests) == 1,
              (time.time() - began, len(web.requests)))
        slow = N.NationalMap(pause=0.4)
        web.forget()
        web.answer("/usgs/exportImage", handler=tile_of)
        slow.read_tile(26914, 584000.0, 4260000.0, 20, 20, 1.0)
        slow.read_tile(26914, 584020.0, 4260000.0, 20, 20, 1.0)
        check("requests wait their turn: at least the pause between two",
              web.requests[1].time - web.requests[0].time >= 0.38, web.requests[1].time - web.requests[0].time)

        web.forget()
        N._YEARS.clear()
        web.answer("/usgs/query", json={"features": [
            {"attributes": {"Year": 2021, "resolution_value": 0.6, "resolution_units": "Meter", "Category": 1}},
            {"attributes": {"Year": 2023, "resolution_value": 0.3, "resolution_units": "Meter", "Category": 1}}]})
        y = N.years_at(BOX, N.SOURCE_USGS)
        check("the dialog's question of this source: one year only, the newest it holds",
              sorted(y) == [2023] and y[2023]["gsd"] == 0.3, y)
        check("no request the stand-in could not answer", web.unanswered == [], web.unanswered)

check("the source of a label: the Planetary Computer unless The National Map is named",
      isinstance(N.source_for(None), N.PlanetaryComputer) and isinstance(N.source_for(N.SOURCE_PC), N.PlanetaryComputer)
      and isinstance(N.source_for(N.SOURCE_USGS), N.NationalMap))

# ---- whole runs (arcpy) ---------------------------------------------------------------------------------------
import arcpy  # noqa: E402

arcpy.env.overwriteOutput = True
gdb = arcpy.management.CreateFileGDB(work, "areas.gdb")[0]
sr14 = arcpy.SpatialReference(26914)


def poly(points, sr=sr14):
    return arcpy.Polygon(arcpy.Array([arcpy.Point(x, y) for x, y in points]), sr)


def fc(name, kind, shapes, sr=sr14):
    path = arcpy.management.CreateFeatureclass(gdb, name, kind, spatial_reference=sr)[0]
    with arcpy.da.InsertCursor(path, ["SHAPE@"]) as cur:
        for s in shapes:
            cur.insertRow([s])
    return path


def seen(path):
    """What ArcGIS reads: the four bands with NoData shown as 255 (a value no made-up cell holds)."""
    return arcpy.RasterToNumPyArray(path, nodata_to_value=255)


def run_dir(name):
    folder = os.path.join(work, name)
    os.makedirs(folder, exist_ok=True)
    return folder


tri_fc = fc("tri", "POLYGON", [poly(TRI)])
every = Local([A, B, C, D])
folder = run_dir("run1")
with open(os.path.join(folder, "was_here.txt"), "w") as f:
    f.write("a file that was in the folder before the tool ran")
msgs = Msgs()
out = os.path.join(folder, "naip_tri.tif")
got = N.run(out, study_area_layer=tri_fc, year="2023", service=every, out_ndvi=os.path.join(folder, "naip_tri_ndvi.tif"),
            out_ndwi=os.path.join(folder, "naip_tri_ndwi"), messages=msgs, area_words="the features of tri")
plan_t = N.Plan(26914, 1.0, XA + 100, Y0 + 521, 801, 421)
want_t, there_t = truth(plan_t, [A, B])
keep_t = inside_triangle(plan_t, TRI) & there_t
arr = seen(out)
check("a run on a polygon: the raster holds the polygon's rectangle on the images' cells, in NAD 83 UTM 14",
      (got["cols"], got["rows"], got["cell"], got["epsg"], got["year"], got["images"]) == (801, 421, 1.0, 26914, 2023, 2)
      and arcpy.Describe(out).spatialReference.factoryCode == 26914 and arr.shape == (4, 421, 801),
      (got["cols"], got["rows"], got["epsg"], got["images"], arr.shape))
nodata = (arr == 255).all(axis=0)
check("a run on a polygon: ArcGIS reads the cells outside the polygon as NoData and the others as the images' values",
      int((nodata == keep_t).sum()) <= 3 and np.array_equal(arr[:, keep_t & ~nodata], want_t[:, keep_t & ~nodata]),
      int((nodata == keep_t).sum()))
zr, zc = int(plan_t.y1 - ZERO[3]), int(ZERO[0] - plan_t.x0)
check("... and the dark cells as 0, not as NoData", (arr[:, zr:zr + 40, zc:zc + 60] == 0).all())
texts = [t for _k, t in msgs.lines]
size_at = next((i for i, t in enumerate(texts) if t.startswith("This request reads")), -1)
wrote_at = next((i for i, t in enumerate(texts) if t.startswith("Wrote")), -1)
check("the messages say BEFORE the reading how many images, how many cells, how large and about how long",
      0 <= size_at < wrote_at and "2 images of 2023" in texts[size_at] and "801 by 421 cells of 1 m" in texts[size_at]
      and "MB" in texts[size_at] or "KB" in texts[size_at], texts[:3])
check("the messages name the raster, the year and the days flown, the indices and what an index from NAIP is worth",
      "flown 2023-07-01 to 2023-07-20" in msgs.all() and "NDVI" in msgs.all() and "not surface reflectance" in msgs.all()
      and "nothing was resampled" in msgs.all() and "USDA Farm Service Agency" in msgs.all(), msgs.all()[:400])
check("an index given no extension in a folder is a GeoTIFF", got["paths"]["ndwi"].endswith("naip_tri_ndwi.tif")
      and os.path.isfile(got["paths"]["ndwi"]), got["paths"])
ndvi = arcpy.RasterToNumPyArray(got["paths"]["ndvi"], nodata_to_value=-5)
t_ndvi, ok_ndvi = index_truth(want_t[3], want_t[0], keep_t & ~nodata)
check("the NDVI raster as ArcGIS reads it: the formula's values, NoData elsewhere",
      np.allclose(ndvi[ok_ndvi], t_ndvi[ok_ndvi], atol=1e-6) and int((ndvi[~ok_ndvi] != -5).sum()) <= 3,
      int((ndvi[~ok_ndvi] != -5).sum()))
md, md2 = arcpy.metadata.Metadata(out), arcpy.metadata.Metadata(got["paths"]["ndvi"])
check("metadata: what it is, how this run made it, who made the imagery and where it was read from",
      md.title == "NAIP imagery of 2023" and "the features of tri" in (md.summary or "") and "801 by 421" in (md.summary or "")
      and "USDA Farm Service Agency" in (md.credits or "") and "near infrared" in (md.description or "")
      and "m_a" in (md.description or ""), (md.title, md.summary, md.credits))
check("metadata of an index: its formula, its source's citation, and that it is relative",
      md2.title == "NDVI from NAIP imagery of 2023" and "(NIR - Red) / (NIR + Red)" in (md2.description or "")
      and "Rouse" in (md2.description or "") and "10.1016/0034-4257(79)90013-0" in (md2.description or "")
      and "not surface reflectance" in (md2.description or "") and "10.3390/rs11161931" in (md2.description or ""), md2.title)
left = sorted(os.listdir(folder))
check("the folder afterward: the three rasters and their side files, the file that was there, and no working file",
      "was_here.txt" in left and not any(".part." in n for n in left)
      and {"naip_tri.tif", "naip_tri_ndvi.tif", "naip_tri_ndwi.tif"} <= set(left), left)
try:
    stats = arcpy.Raster(out).getStatistics()
    v = want_t[0][keep_t & ~nodata].astype(np.float64)
    check("statistics are with the raster, so ArcGIS need not scan it",
          len(stats) == 4 and abs(stats[0]["mean"] - v.mean()) < 0.05 and stats[0]["max"] == v.max(), stats[0])
except Exception as e:                                         # noqa: BLE001
    check("statistics are with the raster, so ArcGIS need not scan it", False, repr(e))

# into a geodatabase
gdb2 = arcpy.management.CreateFileGDB(work, "results.gdb")[0]
before = sorted(os.listdir(work))
got = N.run(os.path.join(gdb2, "naip_tri"), study_area_layer=tri_fc, service=every, out_ndvi=os.path.join(gdb2, "naip_ndvi"),
            messages=Msgs())
arr2 = seen(os.path.join(gdb2, "naip_tri"))
check("into a file geodatabase: the same cells and the same NoData; the newest year when none is named",
      got["year"] == 2023 and np.array_equal(arr2, arr) and arcpy.Exists(os.path.join(gdb2, "naip_ndvi")),
      (got["year"], int((arr2 != arr).sum())))
check("... and the working files beside the geodatabase are gone", sorted(os.listdir(work)) == before,
      sorted(set(os.listdir(work)) ^ set(before)))
try:
    stats = arcpy.Raster(os.path.join(gdb2, "naip_tri")).getStatistics()
    check("... and the statistics went with it", len(stats) == 4 and abs(stats[2]["mean"] - want_t[2][keep_t & ~nodata].mean()) < 0.05,
          stats[2])
except Exception as e:                                         # noqa: BLE001
    check("... and the statistics went with it", False, repr(e))

# years
msgs = Msgs()
got = N.run(os.path.join(run_dir("run2"), "newest.tif"), study_area_layer=tri_fc, year="Newest", service=every, messages=msgs)
check("the newest year: 2023, and the other years with imagery there are named",
      got["year"] == 2023 and "Other years with imagery here: 2021." in msgs.all(), msgs.all()[:300])
msgs = Msgs()
got = N.run(os.path.join(run_dir("run2"), "older.tif"), study_area_layer=tri_fc, year="2021", service=every, messages=msgs)
arr21 = seen(os.path.join(run_dir("run2"), "older.tif"))
check("an older year of coarser cells: its own cells (2 m), its own values",
      got["cell"] == 2.0 and got["year"] == 2021 and set(np.unique(arr21[2])) == {40, 255}, np.unique(arr21[2]))
check("... and a warning of how much of the study area that year does not cover",
      "No imagery of 2021 covers" in msgs.all("warning") and 0 < got["with_imagery"] < got["wanted"], msgs.all("warning"))


# a study area with more images than the catalog lists at once (Jeff's yes of 3 December 2026): "Newest" is the
# newest year on the WHOLE study area. E is an image of 2024 on the study area's east side only; A (2023) and
# D (2021) lie on its middle, where the year was taken from before.
class CutShort(Local):
    """A catalog whose list of the images of all years on the study area is cut short: it holds the OLDEST
    year only (nothing is concluded from the order a catalog sends its images in) and says there is more."""

    def search(self, box, year=None, cancelled=None, most_pages=None, timeout=None, limit=None):
        got, _ = Local.search(self, box, year, cancelled)
        if year is None and most_pages == N.DIALOG_PAGES:
            return [im for im in got if im.year == 2021], False
        return (got[:limit] if limit else got), True


E = make_image("m_e", 26914, XA + 600, Y0 + 650, 700, 600, 1.0, 50, 2024, "2024-07-04")
many = CutShort([A, D, E])
msgs = Msgs()
got = N.run(os.path.join(run_dir("run_many"), "newest_many.tif"), study_area_layer=tri_fc, year="Newest", service=many,
            messages=msgs)
single = [y for b, y in many.searches if y is not None]
check("a study area with more images than the catalog lists at once: the newest year is the newest on the WHOLE "
      "study area (2024, on its east side only), not the year at its middle (2023), and the other years are named",
      got["year"] == 2024 and got["images"] == 1 and "Other years with imagery here: 2023, 2021." in msgs.all(),
      (got["year"], msgs.all()[:400]))
check("... found by asking the catalog about each year by itself, from this year back to 2010, the year its cut "
      "list held (2021) not asked again; then the newest year's images are asked for",
      single[:-1] == [y for y in range(datetime.date.today().year, 2009, -1) if y != 2021] and single[-1] == 2024,
      single)
raises("... and there a year with no imagery is an error that names every year the study area has", N.NaipError,
       lambda: N.run(os.path.join(run_dir("run2"), "none.tif"), study_area_layer=tri_fc, year="2019", service=many),
       "The years with imagery there: 2024, 2023, 2021.")
check("the sentence about a request whose images were not counted names the year without a count",
      "reads the imagery of 2024 from" in N.size_sentence(N.Plan(26914, 1.0, 0, 0, 100, 100), 0, many, year=2024)
      and "reads one image of 2024 from" in N.size_sentence(N.Plan(26914, 1.0, 0, 0, 100, 100), 1, many, year=2024))

text = raises("a year with no imagery there: an error that names the years there are", N.NaipError,
              lambda: N.run(os.path.join(run_dir("run2"), "none.tif"), study_area_layer=tri_fc, year="2019", service=every),
              "The years with imagery there: 2023, 2021.")
raises("a year that is not a year: an error", N.NaipError,
       lambda: N.run(os.path.join(run_dir("run2"), "none.tif"), study_area_layer=tri_fc, year="20x3", service=every),
       "four digits")
far = fc("far", "POLYGON", [poly([(XA - 90000, Y0), (XA - 89000, Y0), (XA - 89000, Y0 + 900)])])
raises("a study area with no imagery of any year: an error that says where NAIP is", N.NaipError,
       lambda: N.run(os.path.join(run_dir("run2"), "none.tif"), study_area_layer=far, service=every), "no NAIP imagery on the study area")
gap = fc("gap", "POLYGON", [poly([(XA + 100, Y0 + 605), (XA + 200, Y0 + 605), (XA + 200, Y0 + 640), (XA + 100, Y0 + 640)])])
raises("images beside the study area and none on it: an error, not an empty raster", N.NaipError,
       lambda: N.run(os.path.join(run_dir("run2"), "none.tif"), study_area_layer=gap, year="2023", service=Local([A, B], loose=True)),
       "Nothing was written")
check("... and none of those runs left a file", sorted(os.listdir(run_dir("run2"))) ==
      sorted(n for n in os.listdir(run_dir("run2")) if n.startswith(("newest.", "older."))), os.listdir(run_dir("run2")))

# the size limit, and what was there before
folder = run_dir("run3")
with open(os.path.join(folder, "big.tif"), "w") as f:
    f.write("not a raster: a file of that name that was there before")
before = {n: os.path.getsize(os.path.join(folder, n)) for n in os.listdir(folder)}
msgs = Msgs()
raises("more than the largest output allowed: nothing is read, and the error says what to change", N.NaipError,
       lambda: N.run(os.path.join(folder, "big2.tif"), study_area_layer=tri_fc, service=every, max_gb=0.001, messages=msgs),
       "largest output allowed (0.001 GB)")
check("... the size was said first, and the folder is as it was", "This request reads" in msgs.all()
      and {n: os.path.getsize(os.path.join(folder, n)) for n in os.listdir(folder)} == before, os.listdir(folder))
arcpy.env.overwriteOutput = False
existing = os.path.join(folder, "there.tif")
N.run(existing, extent=arcpy.Extent(XA + 100, Y0 + 100, XA + 160, Y0 + 150, spatial_reference=sr14), service=every)
stamp = (os.path.getsize(existing), os.path.getmtime(existing))
raises("the output exists and may not be replaced: an error", N.NaipError,
       lambda: N.run(existing, extent=arcpy.Extent(XA + 100, Y0 + 100, XA + 300, Y0 + 250, spatial_reference=sr14),
                     service=every), "exists already")
check("... and it is as it was, with no working file beside it",
      (os.path.getsize(existing), os.path.getmtime(existing)) == stamp and not any(".part." in n for n in os.listdir(folder)),
      os.listdir(folder))
arcpy.env.overwriteOutput = True
got = N.run(existing, extent=arcpy.Extent(XA + 100, Y0 + 100, XA + 300, Y0 + 250, spatial_reference=sr14), service=every)
arr = seen(existing)
check("with replacing allowed it is replaced; a rectangle is filled to its corners",
      arr.shape == (4, 150, 200) and not (arr == 255).all(axis=0).any() and got["clip"] is False
      and np.array_equal(arr, truth(N.Plan(26914, 1.0, XA + 100, Y0 + 250, 200, 150), [A])[0]), arr.shape)
w, s = to(26914, 4269, XA + 100, Y0 + 100)
e, n = to(26914, 4269, XA + 300, Y0 + 250)
got = N.run(os.path.join(folder, "degrees.tif"), extent=arcpy.Extent(w, s, e, n), service=every)
check("a rectangle of plain degrees is taken as longitude and latitude",
      abs(got["cols"] - 200) <= 12 and abs(got["rows"] - 150) <= 12 and got["with_imagery"] == got["wanted"],
      (got["cols"], got["rows"]))

# the study area's kinds
folder = run_dir("run4")
two = fc("two", "POLYGON", [poly([(XA + 100, Y0 + 100), (XA + 180, Y0 + 100), (XA + 180, Y0 + 160), (XA + 100, Y0 + 160)]),
                            poly([(XA + 400, Y0 + 300), (XA + 450, Y0 + 300), (XA + 450, Y0 + 420), (XA + 400, Y0 + 420)])])
arcpy.management.MakeFeatureLayer(two, "naip_two_selected")
arcpy.management.SelectLayerByAttribute("naip_two_selected", "NEW_SELECTION", "OBJECTID = 2")
got = N.run(os.path.join(folder, "selected.tif"), study_area_layer="naip_two_selected", service=every)
check("a layer with a selection: the selected feature alone", (got["cols"], got["rows"]) == (50, 120), (got["cols"], got["rows"]))
arcpy.management.MakeFeatureLayer(two, "naip_two_query", "OBJECTID = 1")
got = N.run(os.path.join(folder, "queried.tif"), study_area_layer="naip_two_query", service=every)
check("a layer with a definition query: the features it shows", (got["cols"], got["rows"]) == (80, 60), (got["cols"], got["rows"]))
got = N.run(os.path.join(folder, "both.tif"), study_area_layer=two, service=every)
arr = seen(os.path.join(folder, "both.tif"))
check("two polygons apart: one raster of their common rectangle, NoData between them",
      (got["cols"], got["rows"]) == (350, 320) and int((arr[2] != 255).sum()) == 80 * 60 + 50 * 120, int((arr[2] != 255).sum()))
got = N.run(os.path.join(folder, "both_whole.tif"), study_area_layer=two, service=every, clip_to_polygons=False)
check("... or, when asked, the whole rectangle", got["with_imagery"] == 350 * 320 and got["clip"] is False)
pts = fc("pts", "POINT", [arcpy.PointGeometry(arcpy.Point(XA + 300.5, Y0 + 300.5), sr14),
                          arcpy.PointGeometry(arcpy.Point(XA + 420.5, Y0 + 380.5), sr14)])
got = N.run(os.path.join(folder, "points.tif"), study_area_layer=pts, service=every, margin=50)
check("points with a distance added around them: the rectangle that far beyond them, all of it",
      (got["cols"], got["rows"]) == (221, 181) and got["with_imagery"] == 221 * 181 and got["clip"] is False,
      (got["cols"], got["rows"]))
one = fc("one", "POINT", [arcpy.PointGeometry(arcpy.Point(XA + 300.5, Y0 + 300.5), sr14)])
raises("one point and no distance: an error that says what to give", N.NaipError,
       lambda: N.run(os.path.join(folder, "one.tif"), study_area_layer=one, service=every), "distance to add")
got = N.run(os.path.join(folder, "tri25.tif"), study_area_layer=tri_fc, service=every, margin=25)
check("a polygon with a distance added: cut to the polygon grown by that distance",
      abs(got["with_imagery"] - grown) < 0.005 * grown, (got["with_imagery"], grown))
center = fc("center", "POINT", [arcpy.PointGeometry(arcpy.Point(XA + 350.0, Y0 + 300.0), sr14)])
circle = arcpy.analysis.Buffer(center, os.path.join(gdb, "circle"), "150 Meters")[0]
with arcpy.da.SearchCursor(circle, ["SHAPE@"]) as cur:
    curved = [g.hasCurves for (g,) in cur]
got = N.run(os.path.join(folder, "circle.tif"), study_area_layer=circle, service=every)
check("a circle stored as a true curve: cut to the circle, not to its few stored points",
      curved == [True] and abs(got["with_imagery"] - math.pi * 150 ** 2) < 0.005 * math.pi * 150 ** 2,
      (curved, got["with_imagery"], math.pi * 150 ** 2))
geo = fc("tri_degrees", "POLYGON", [poly([to(26914, 4269, x, y) for x, y in TRI], arcpy.SpatialReference(4269))],
         arcpy.SpatialReference(4269))
got = N.run(os.path.join(folder, "tri_degrees.tif"), study_area_layer=geo, year="2023", service=every)
check("the same polygon in degrees: the same raster, to a cell",
      abs(got["cols"] - 801) <= 1 and abs(got["rows"] - 421) <= 1 and abs(got["with_imagery"] - int(keep_t.sum())) < 0.004 * keep_t.sum(),
      (got["cols"], got["rows"], got["with_imagery"], int(keep_t.sum())))
empty = fc("empty", "POLYGON", [])
raises("a study area with no features: an error", N.NaipError,
       lambda: N.run(os.path.join(folder, "empty.tif"), study_area_layer=empty, service=every), "no features")
raises("no study area at all: an error", N.NaipError, lambda: N.run(os.path.join(folder, "empty.tif"), service=every),
       "Give a study area")

# two zones, other cell sizes and the tile source, through a whole run
zone_box = arcpy.Extent(PX - 250, PY - 100, PX + 250, PY + 100, spatial_reference=sr14)
msgs = Msgs()
got = N.run(os.path.join(folder, "zones.tif"), extent=zone_box, year="2023", service=every, messages=msgs)
check("a study area on two UTM zones: written in the zone of its middle, with the reason the cells were resampled",
      got["epsg"] == 26915 and got["zones"] == [26914, 26915] and got["with_imagery"] == got["wanted"]
      and "two UTM zones" in msgs.all(), (got["epsg"], got["zones"], msgs.all()[-300:]))
msgs = Msgs()
got = N.run(os.path.join(folder, "coarse.tif"), study_area_layer=tri_fc, year="2023", service=every, cell_size=5, messages=msgs)
check("a larger cell size: that size, and the messages say the cells were resampled and why",
      got["cell"] == 5.0 and got["cols"] in (161, 162) and "a cell size other than the imagery's own" in msgs.all(),
      (got["cell"], got["cols"]))
check("... each the mean of the imagery's own cells, every one of them read; the request's sentence says how many, and the metadata says what a cell is",
      "each the mean of the imagery's own cells it covers, every one of them read" in msgs.all()
      and "the tool reads every one of those" in msgs.all()
      and "Each cell is the mean of the imagery's own cells of 1 m that it covers." in json.dumps(N.metadata_parts(got), default=str),
      msgs.all()[-900:])
msgs = Msgs()
got = N.run(os.path.join(folder, "fine.tif"), extent=arcpy.Extent(XA + 100, Y0 + 100, XA + 160, Y0 + 150, spatial_reference=sr14),
            year="2023", service=every, cell_size=0.5, messages=msgs)
check("a cell size finer than the imagery's: done, with a warning that it adds no detail",
      got["cols"] == 120 and "finer than the imagery's own" in msgs.all("warning"), msgs.all("warning"))

# the dialog's count of cells is the run's, and a run says where its time went
folder5 = run_dir("same_cells")


def same_cells(label, name, year=2023, cell=None, margin=0.0, layer=None, extent=None):
    got_ = N.run(os.path.join(folder5, name), study_area_layer=layer, extent=extent, year=str(year), service=every,
                 cell_size=cell, margin=margin)
    geoms_, _all = N.study_area(layer, extent)
    box_ = N.lonlat_box(geoms_, margin)
    facts_ = N.years_of(every.search(box_)[0])[year]
    p_ = N.dialog_plan(geoms_, margin, box_, facts_, cell)
    r_ = N.rough_plan(box_, cell or facts_["gsd"])
    gt_ = gdal.Open(os.path.join(folder5, name)).GetGeoTransform()
    check("the dialog's count of cells is the run's: " + label,
          (p_.epsg, p_.cols, p_.rows) == (got_["epsg"], got_["cols"], got_["rows"])
          and abs(p_.x0 - gt_[0]) < 1e-6 and abs(p_.y1 - gt_[3]) < 1e-6,
          ((p_.epsg, p_.cols, p_.rows, p_.x0, p_.y1), (got_["epsg"], got_["cols"], got_["rows"], gt_[0], gt_[3])))
    return got_, (r_.cols, r_.rows) != (got_["cols"], got_["rows"])


got, rough_off = same_cells("a rectangle in degrees", "degrees.tif", extent=arcpy.Extent(w, s, e, n))
check("... where the rough count from degrees was not the run's (what the dialog showed before)", rough_off)
check("a run gives the time of its parts", sorted(got["times"]) == ["copying", "pyramids", "reading"]
      and got["times"]["copying"] == 0.0 and got["times"]["pyramids"] >= 0.0 and got["times"]["reading"] > 0.0, got["times"])
same_cells("a rectangle on two UTM zones", "zones.tif", extent=zone_box)
same_cells("a polygon with a distance added around it", "tri25.tif", layer=tri_fc, margin=25)
same_cells("another cell size", "coarse.tif", layer=tri_fc, cell=5)
check("the dialog's count with nothing known of the images' grid: still a plan, in the zone of the middle",
      N.dialog_plan(N.study_area(tri_fc)[0], 0.0, N.lonlat_box(N.study_area(tri_fc)[0]), {"gsd": 1.0}).epsg == 26914)
check("where a run's time went: nothing for a run of under a minute, the parts for a longer one",
      N.time_sentence(30, 5, 0) == ""
      and N.time_sentence(1531, 520, 552, ["NDVI", "NDWI"]) == "Of this run's time, the reading took 26 minutes (NDVI and "
      "NDWI are calculated as the imagery is read), the pyramids 9 minutes and the copying into the geodatabase 9 minutes."
      and N.time_sentence(200, 0.2, 0, ["NDVI"]) == "Of this run's time, the reading took 3 minutes (NDVI is calculated as "
      "the imagery is read)."
      and N.time_sentence(100, 30, 0) == "Of this run's time, the reading took 2 minutes and the pyramids 30 seconds.",
      N.time_sentence(1531, 520, 552, ["NDVI", "NDWI"]))

# ---- the faults the independent read of 3 December 2026 found ----------------------------------------------
fix = run_dir("review_fixes")
fgdb = arcpy.management.CreateFileGDB(fix, "safe.gdb")[0]
kept_fc = arcpy.management.CreateFeatureclass(fgdb, "parcels", "POINT", spatial_reference=sr14)[0]
fds = arcpy.management.CreateFeatureDataset(fgdb, "surveys", sr14)[0]
plots = arcpy.management.CreateFeatureclass(fds, "plots", "POINT", spatial_reference=sr14)[0]
small = arcpy.Extent(XA + 100, Y0 + 100, XA + 160, Y0 + 150, spatial_reference=sr14)
for label, place, has in (("the geodatabase itself", fgdb, "is a geodatabase"),
                          ("the geodatabase itself, a separator after it", fgdb + "\\", "is a geodatabase"),
                          ("an existing feature dataset", fds, "not a raster"),
                          ("an existing feature class", kept_fc, "not a raster"),
                          ("a name inside a feature dataset", os.path.join(fds, "naip"), "feature dataset"),
                          ("a name with an extension in a geodatabase", os.path.join(fgdb, "naip.tif"), "no extension"),
                          ("a name a geodatabase does not allow", os.path.join(fgdb, "2025 naip"), "not a name")):
    spy = Local([A, B, C, D])
    raises("an output that is %s: refused" % label, Exception, lambda: N.run(place, extent=small, service=spy), has)
    check("... before anything is asked of the source, and all that was there is there still",
          spy.searches == [] and arcpy.Exists(kept_fc) and arcpy.Exists(plots) and os.path.isdir(fgdb), spy.searches)
check("the same places, asked as the dialog asks: an error for the geodatabase itself, none for a raster's name in it",
      "is a geodatabase" in (N.check_output(fgdb) or "") and N.check_output(os.path.join(fgdb, "naip")) is None
      and N.check_output(os.path.join(fix, "naip.tif")) is None and N.check_output(os.path.join(fix, "naip")) is None,
      (N.check_output(fgdb), N.check_output(os.path.join(fgdb, "naip"))))
raises("the image and an index given as one file spelled two ways: an error", Exception,
       lambda: N.run(os.path.join(fix, "same.tif"), extent=small, service=every, out_ndvi=fix + "\\.\\same.tif"),
       "names of their own")
N.run(os.path.join(fix, "there.tif"), extent=small, service=every)
spy = Local([A, B, C, D])
arcpy.env.overwriteOutput = False
try:
    raises("a bare name whose .tif is there, and existing datasets may not be replaced: refused", Exception,
           lambda: N.run(os.path.join(fix, "there"), extent=small, service=spy), "exists already")
finally:
    arcpy.env.overwriteOutput = True
check("... before anything is asked of the source", spy.searches == [], spy.searches)
kept_env = arcpy.env.compression
arcpy.env.compression = "JPEG 30"
try:
    N.run(os.path.join(fgdb, "lossy_env"), extent=arcpy.Extent(XA + 100, Y0 + 100, XA + 356, Y0 + 356, spatial_reference=sr14),
          service=every)
finally:
    arcpy.env.compression = kept_env
arr = arcpy.RasterToNumPyArray(os.path.join(fgdb, "lossy_env"))
check("a lossy Compression environment does not reach the copy into a geodatabase: the cells are the imagery's own",
      arr.shape == (4, 256, 256) and np.array_equal(arr, truth(N.Plan(26914, 1.0, XA + 100, Y0 + 356, 256, 256), [A])[0]),
      (arr.shape, int(np.abs(arr.astype(int) - truth(N.Plan(26914, 1.0, XA + 100, Y0 + 356, 256, 256), [A])[0]).max())
       if arr.shape == (4, 256, 256) else None))

wf = run_dir("write_fails")
real_read, real_strip, strips = N._read_layers, N.STRIP_CELLS, [0]


def too_wide(layers, row0, nrows, service, cancelled):
    strips[0] += 1
    v_, ok_ = real_read(layers, row0, nrows, service, cancelled)
    if strips[0] == 2:                                         # GDAL's own WriteArray raises, from inside GDAL's code
        v_ = np.concatenate([v_, v_[:, :, :5]], axis=2)
        ok_ = np.concatenate([ok_, ok_[:, :5]], axis=1)
    return v_, ok_


N._read_layers, N.STRIP_CELLS = too_wide, 700 * 256
try:
    raises("a strip that GDAL refuses to write: the run ends in an error", Exception,
           lambda: N.run(os.path.join(wf, "naip.tif"), extent=arcpy.Extent(XA, Y0, XA + 700, Y0 + 600, spatial_reference=sr14),
                         service=Local([A]), out_ndvi=os.path.join(wf, "ndvi.tif")))
finally:
    N._read_layers, N.STRIP_CELLS = real_read, real_strip
check("... and nothing the run wrote is left in the folder", os.listdir(wf) == [], os.listdir(wf))

held = N.PlanetaryComputer()
held._token, held._expires, held._asked = "held-token", time.time() + 240, time.time() - 120


def busy():
    raise N.NaipError("The token service is busy (the test says so).")


held._fresh_token = busy
try:
    went_on = held.renewed() is False and held._token == "held-token"
except N.NaipError:
    went_on = False
check("a token service that fails once while the token held has minutes left: the run goes on with the token held",
      went_on)
held._expires, held._asked = time.time() + 5, time.time() - 120
raises("... and when the token held has run out as well: the error", N.NaipError, held.renewed, "busy")
null = N.PlanetaryComputer()
null._open = lambda url, data=None, timeout=None: b"null"
raises("the catalog answers with JSON that is no catalog answer: an error in the tool's own words", Exception,
       lambda: null.search((-98.0, 38.0, -97.9, 38.1)), "could not be read")
nm = N.NationalMap(pause=0.0)
nm._get = lambda url, timeout=None, cancelled=None: (b"[1, 2]", {})
raises("the second source answers with JSON that is no catalog answer: an error in the tool's own words", Exception,
       lambda: nm.newest((-98.0, 38.0, -97.9, 38.1)), "could not be read")
raises("the second source looks at Cancel before each request, not only while it waits its turn", N.Cancelled,
       lambda: N.NationalMap(pause=0.0)._get("http://127.0.0.1:9/nothing", timeout=2, cancelled=lambda: True))
check("the words for a zone: NAD 83, WGS 84, and a code for anything else",
      getattr(N, "zone_words", lambda e: "")(26912) == "NAD 83 UTM zone 12"
      and getattr(N, "zone_words", lambda e: "")(32614) == "WGS 84 UTM zone 14"
      and "EPSG:5070" in getattr(N, "zone_words", lambda e: "")(5070))
tiles5 = Tiles([A, B])
raises("the second source takes no cell size (what it sent at another size was a sample of the imagery, no mean): refused",
       N.NaipError, lambda: N.run(os.path.join(fix, "tiles5.tif"), study_area_layer=tri_fc, service=tiles5, cell_size=5),
       "own cells only")
check("... before anything is asked of it, and nothing is written",
      tiles5.asked == [] and tiles5.kept == [] and not os.path.exists(os.path.join(fix, "tiles5.tif")),
      (tiles5.asked, tiles5.kept))

center5 = fc("center5", "POINT", [arcpy.PointGeometry(arcpy.Point(XA + 350.0, Y0 + 300.0), sr14)])
circle5 = arcpy.analysis.Buffer(center5, os.path.join(gdb, "circle5k"), "5000 Meters")[0]
with arcpy.da.SearchCursor(circle5, ["SHAPE@"]) as cur:
    ring = [g for (g,) in cur][0]


def worst_inside(shape, cx, cy, r):
    """How far inside the true circle the straightened ring's edges go, at most."""
    pts = np.array([(p_.X, p_.Y) for part in shape for p_ in part if p_ is not None])
    mid = (pts[:-1] + pts[1:]) / 2.0
    return float(r - np.hypot(mid[:, 0] - cx, mid[:, 1] - cy).min())


try:
    fine = worst_inside(N._projected([ring], 26914, 0.3)[0], XA + 350.0, Y0 + 300.0, 5000.0)
except TypeError:
    fine = None
coarse = worst_inside(N._projected([ring], 26914)[0], XA + 350.0, Y0 + 300.0, 5000.0)
check("a curved study area (a buffer circle of 5 km) is followed to within one cell where the imagery is cut to it",
      ring.hasCurves and fine is not None and fine <= 0.3 < coarse, (fine, coarse))
for bad, has in ((0, "greater than zero"), (-2, "greater than zero")):
    raises("a cell size of %s: an error" % bad, N.NaipError,
           lambda: N.run(os.path.join(folder, "bad.tif"), study_area_layer=tri_fc, service=every, cell_size=bad), has)
raises("a negative distance to add: an error", N.NaipError,
       lambda: N.run(os.path.join(folder, "bad.tif"), study_area_layer=tri_fc, service=every, margin=-5), "cannot be negative")
msgs = Msgs()
got = N.run(os.path.join(folder, "tiles.tif"), study_area_layer=tri_fc, service=Tiles([A, B]), messages=msgs)
arr = seen(os.path.join(folder, "tiles.tif"))
nd_t = (arr == 255).all(axis=0)
dark_t = np.zeros_like(keep_t)
dark_t[zr:zr + 40, zc:zc + 60] = True
check("the tile source through a whole run: the newest year it holds, the same cells as the files give",
      got["year"] == 2023 and got["cell"] == 1.0 and np.array_equal(arr[:, keep_t & ~nd_t], want_t[:, keep_t & ~nd_t])
      and int((nd_t == (keep_t & ~dark_t)).sum()) <= 3 and "2 images of 2023" in msgs.all(),
      (int((nd_t == (keep_t & ~dark_t)).sum()), msgs.all()[:200]))
check("... with the warning that cells of 0 in all bands were taken to have no imagery",
      "taken to have no imagery" in msgs.all("warning"), msgs.all("warning"))
raises("the tile source asked for an older year: an error that names the other source's use", N.NaipError,
       lambda: N.run(os.path.join(folder, "tiles21.tif"), study_area_layer=tri_fc, year="2021", service=Tiles([A, B])),
       "one year of imagery for each place, which here is 2023")
kept = Tiles([A, B])
N.run(os.path.join(folder, "tiles_kept.tif"), study_area_layer=tri_fc, service=kept)
check("the tile source is told the one year the run keeps, before any tile is asked for",
      kept.kept == [2023] and len(kept.asked) > 0, (kept.kept, len(kept.asked)))
raises("the tile source whose newest year has three bands: an error, since there is no near infrared band", N.NaipError,
       lambda: N.run(os.path.join(folder, "tiles3.tif"), study_area_layer=tri_fc,
                     service=Tiles([A, B], rows=[(2024, "2024-05-01", 0.3, "KS", 3), (2023, "2023-07-20", 1.0, "KS", 4)])),
       "has 3 bands")
check("... and nothing was written", not os.path.exists(os.path.join(folder, "tiles3.tif")))
# imagery that is not NAIP by its names (27 December 2026: The National Map's catalog holds four-band imagery of
# Alaska of 2020 named Alaska_state_20Q3_..., with no cell size; one request, at Jeff's word)
check("a NAIP image's name begins with m; an empty name tells nothing; another name is not a NAIP image's",
      N.naip_name("m_3511101_ne_12_060_20210619") and N.naip_name("M_3511101_ne_12_060_20210619") and N.naip_name("")
      and N.naip_name(None) and not N.naip_name("Alaska_state_20Q3_022002001221") and not N.naip_name("ortho_1"))
_ak = [(2020, "", None, "AK", 4, "Alaska_state_20Q3_02200200122%d" % i_) for i_ in range(5)]
_w = N.not_naip_words(_ak, 2020, "USGS The National Map")
check("the words for a year whose images are all of another kind: the names, what the raster is, and that the "
      "catalog gives no cell size", _w is not None
      and _w.startswith("The imagery of 2020 that USGS The National Map holds on the study area is not NAIP imagery, "
                        "by the names of its images (Alaska_state_20Q3_022002001220; Alaska_state_20Q3_022002001221; "
                        "Alaska_state_20Q3_022002001222 and 2 more).")
      and "the raster is written, and it is not NAIP imagery." in _w
      and "gives no cell size for the imagery of 2020 here, so the tool asks for cells of 0.6 m" in _w, _w)
_mixed = [(2023, "2023-07-20", 1.0, "KS", 4, "m_1"), (2023, "2023-07-01", 1.0, "KS", 4, "city_ortho_7"),
          (2021, "2021-06-15", 2.0, "KS", 4, "old_ortho")]
_w = N.not_naip_words(_mixed, 2023, "USGS The National Map")
check("... for a year with one such image among NAIP images: that image only, no word on the cell size, and "
      "nothing of another year's images", _w is not None
      and _w.startswith("1 of the 2 images of 2023 that USGS The National Map holds on the study area is not NAIP "
                        "imagery, by its name (city_ortho_7).")
      and "it is not NAIP imagery where that image lies." in _w and "cell size" not in _w and "old_ortho" not in _w, _w)
check("... none for NAIP images, for rows that carry no name (an older stand-in), or for another year",
      N.not_naip_words([(2023, "2023-07-20", 1.0, "KS", 4, "m_1"), (2023, "", 1.0, "KS", 4, "")], 2023, "x") is None
      and N.not_naip_words([(2023, "2023-07-20", 1.0, "KS", 4)], 2023, "x") is None
      and N.not_naip_words(_mixed, 2022, "x") is None)
msgs = Msgs()
got = N.run(os.path.join(folder, "tiles_other.tif"), study_area_layer=tri_fc, messages=msgs,
            service=Tiles([A, B], rows=[(2023, "", None, "KS", 4, "Other_state_23Q3_1"),
                                        (2023, "", None, "KS", 4, "Other_state_23Q3_2")]))
check("a run on such imagery writes the raster and warns that it is not NAIP imagery, with the cell size it asked for",
      os.path.exists(os.path.join(folder, "tiles_other.tif")) and got["year"] == 2023 and got["cell"] == 0.6
      and "is not NAIP imagery, by the names of its images (Other_state_23Q3_1; Other_state_23Q3_2)" in msgs.all("warning")
      and "asks for cells of 0.6 m" in msgs.all("warning"), (got.get("cell"), msgs.all("warning")[:400]))
msgs = Msgs()
N.run(os.path.join(folder, "tiles_named.tif"), study_area_layer=tri_fc, messages=msgs,
      service=Tiles([A, B], rows=[(2023, "2023-07-20", 1.0, "KS", 4, "m_1"), (2023, "2023-07-01", 1.0, "KS", 4, "m_2")]))
check("... and a run on NAIP images says no such thing", "not NAIP imagery" not in msgs.all(), msgs.all("warning")[:300])
raises("the tile source with no imagery there: an error", N.NaipError,
       lambda: N.run(os.path.join(folder, "tiles0.tif"), study_area_layer=tri_fc, service=Tiles([A, B], rows=[])),
       "no NAIP imagery")

# where an output may go
check("an output's place: a GeoTIFF in a folder, any name in a file geodatabase",
      N.check_output(os.path.join(folder, "x.tif")) is None and N.check_output(os.path.join(folder, "x")) is None
      and N.check_output(os.path.join(gdb2, "x")) is None)
check("... not the memory workspace, not another format, not a folder that is not there, not nothing",
      "memory workspace" in N.check_output("memory\\x") and "GeoTIFF" in N.check_output(os.path.join(folder, "x.img"))
      and "does not exist" in N.check_output(os.path.join(folder, "nowhere", "x.tif")) and "Give the" in N.check_output(""))
raises("the image and an index under one name: an error", N.NaipError,
       lambda: N.run(os.path.join(folder, "same.tif"), study_area_layer=tri_fc, service=every,
                     out_ndvi=os.path.join(folder, "same")), "names of their own")
raises("an output in a GeoPackage: refused, as by every tool", N.NaipError,
       lambda: N.run(os.path.join(work, "data.gpkg", "naip"), study_area_layer=tri_fc, service=every), "GeoPackage")
check("none of the refused runs left a file", not any(n.startswith(("bad", "same", "empty", "one.", "tiles0", "tiles21"))
                                                    for n in os.listdir(folder)), os.listdir(folder))

# ---- a projected study area of many vertices with one long straight side (independent review, 2026-12-25) ----------
# 400 km wide in UTM zone 12, 604 vertices, 600 of them along the south side: the straight north side bows north
# when it is unprojected. Shapes of 400 vertices or more were not given vertices along their sides before.
utm12_ = arcpy.SpatialReference(26912)
many_ = arcpy.Polygon(arcpy.Array([arcpy.Point(300000, 4000000), arcpy.Point(700000, 4000000)]
                                  + [arcpy.Point(700000 - 400000.0 * i_ / 600, 3960000) for i_ in range(601)]), utm12_)
mid_ = arcpy.PointGeometry(arcpy.Point(500000, 4000000), utm12_).projectAs(arcpy.SpatialReference(4326)).firstPoint
end_ = arcpy.PointGeometry(arcpy.Point(300000, 4000000), utm12_).projectAs(arcpy.SpatialReference(4326)).firstPoint
made_ = N._straightened(many_)
far_ = max(math.hypot(a_.X - b_.X, a_.Y - b_.Y) for part_ in made_ for a_, b_ in zip(list(part_)[:-1], list(part_)[1:]))
check("study area: a projected polygon of 604 vertices with a straight side 400 km long is given vertices along that "
      "side (no piece longer than 1/500 of its width, 800 m)", far_ <= 800.0 + 1e-6, (made_.pointCount, far_))

# ---- an image that lies only on a corner of the raster's rectangle (independent review, 2026-12-25) -----------------
# Two points at ONE latitude, 3 km apart near the east edge of UTM zone 14: there the zone's grid leans against the
# lines of longitude and latitude, so the east point lies some 85 m farther north on the grid, and the raster (a
# rectangle on the grid) has a north-west corner that lies north of the study area's rectangle in degrees. The
# catalog was asked about the rectangle in degrees alone, so an image on that corner was never listed.
sr83_ = arcpy.SpatialReference(4269)
lat0_, lon1_, lon2_ = 38.80, -96.40, -96.36542
e1_, n1_ = (int(round(v_)) for v_ in to(4269, 26914, lon1_, lat0_))
e2_, n2_ = (int(round(v_)) for v_ in to(4269, 26914, lon2_, lat0_))
rise_ = n2_ - n1_
strip_ = make_image("m_strip", 26914, e1_ - 40, n1_ + 30, (e2_ - e1_) + 80, 60, 1.0, 50, 2023, "2023-07-02")
corner_ = make_image("m_corner", 26914, e1_ - 40, n2_ + 20, 150, rise_ - 25, 1.0, 60, 2023, "2023-07-03")
two_ = fc("two_at_one_latitude", "POINT", [arcpy.PointGeometry(arcpy.Point(lon1_, lat0_), sr83_),
                                           arcpy.PointGeometry(arcpy.Point(lon2_, lat0_), sr83_)], sr83_)
plain_ = N.lonlat_box(N.study_area(two_, None)[0], 10.0)
check("the made-up case is the reviewers' case: the east point lies more than 70 m farther north on the grid, and the "
      "corner image lies wholly north of the study area's rectangle in degrees",
      rise_ > 70 and corner_.lonlat[1] > plain_[3] and strip_.lonlat[1] < plain_[3], (rise_, corner_.lonlat, plain_))
src_ = Local([strip_, corner_])
msgs = Msgs()
out_ = os.path.join(run_dir("run_corner"), "corner.tif")
got = N.run(out_, study_area_layer=two_, margin=10.0, year="2023", service=src_, messages=msgs)
ds_ = gdal.Open(out_)
gt_ = ds_.GetGeoTransform()
west_, north_ = gt_[0], gt_[3]
east_, south_ = west_ + ds_.RasterXSize * gt_[1], north_ + ds_.RasterYSize * gt_[5]
ds_ = None
arr_ = seen(out_)
asked_ = src_.searches[-1][0]
at_ = [to(26914, 4269, x_, y_) for x_ in (west_, east_) for y_ in (south_, north_)]
check("the catalog is asked about ALL of the raster's rectangle: each of its four corners lies inside the rectangle asked",
      all(asked_[0] <= lon_ <= asked_[2] and asked_[1] <= lat_ <= asked_[3] for lon_, lat_ in at_), (asked_, at_))
check("an image that lies only on a corner of the raster's rectangle is read: its cells hold its values, not NoData",
      got["images"] == 2 and int(arr_[2, int(north_ - (n2_ - 5)), int((e1_ + 35) - west_)]) == 60
      and int(arr_[2, int(north_ - n1_), int((e1_ + 35) - west_)]) == 50,
      (got["images"], arr_[:, int(north_ - (n2_ - 5)), int((e1_ + 35) - west_)].tolist()))
tri_before_ = len(every.searches)
N.run(os.path.join(run_dir("run_corner"), "tri_again.tif"), study_area_layer=tri_fc, year="2023", service=every)
check("a raster cut to polygons asks about the study area's own rectangle in degrees, as before: no cell outside it is "
      "written", every.searches[tri_before_][0] == tuple(N.lonlat_box(N.study_area(tri_fc, None)[0], 0.0)),
      (every.searches[tri_before_][0], N.lonlat_box(N.study_area(tri_fc, None)[0], 0.0)))

# ---- the minor faults of the independent review (25 December 2026) ------------------------------------------------
# (1) a larger cell is the mean of the imagery's own cells at ANY larger size (Jeff's decision B of 3 December 2026).
# Between 1 and 1.5 times the imagery's cell size the cells were interpolated: at 0.75, 0.8 and 0.89 m from 0.6 m
# they were 6 to 12 of 255 from the true mean on average (the judging's measure on an image of noise).
plan_075 = N.Plan(26914, 0.75, NA.box[0] + 30.1, NA.box[3] - 20.3, 200, 160)
got = N.build(out_path("mean_075.tif"), plan_075, nsrc, [NA])
m075, i075 = read(out_path("mean_075.tif"))
want075, share075 = true_mean(plan_075, NA, na)
check("cells of 0.75 m from an image of 0.6 m (1.25 times its cells): each is the mean of the image's cells it covers, as at "
      "any larger cell size",
      got["methods"] == ["average"] and i075["mask"].all() and bool((share075 > 0.999999).all())
      and float(np.abs(m075 - want075).max()) <= 0.5 + 1e-6, (got["methods"], float(np.abs(m075 - want075).max())))
ten_own = N.Plan(26914, 0.6, 0, 0, 10, 10)
check("... and the reading is counted and said as that of means; at the imagery's own cell size nothing is a mean",
      abs(N.cells_read(plan_075, 0.6) - plan_075.cells * 1.5625) < 1e-6 and N.mean_rows(plan_075, [NA]) is not None
      and "Each cell is the mean" in N.size_sentence(plan_075, 1, nsrc, False, False, 2023, 0.6)
      and N.cells_read(ten_own, 0.6) == 100.0 and N.mean_rows(ten_own, [NA]) is None,
      (N.cells_read(plan_075, 0.6), N.mean_rows(plan_075, [NA]), N.size_sentence(plan_075, 1, nsrc, False, False, 2023, 0.6)))
minor_dir = run_dir("run_minor")
box_a = arcpy.Extent(XA + 100, Y0 + 100, XA + 300, Y0 + 250, spatial_reference=sr14)
msgs = Msgs()
out_m = os.path.join(minor_dir, "mean_125.tif")
got = N.run(out_m, extent=box_a, year="2023", cell_size=1.25, service=every, messages=msgs)
md = arcpy.metadata.Metadata(out_m)
check("a run at 1.25 times the imagery's cell size says that each cell is a mean, in the messages and in the metadata",
      "each the mean of the imagery's own cells it covers" in msgs.all() and "interpolated" not in msgs.all()
      and "Each cell is the mean of the imagery's own cells of 1 m that it covers" in (md.summary or ""),
      (msgs.all()[-500:], md.summary))

# (2) the days and the names are those of the images that gave cells
plan_ov = N.Plan(26914, 1.0, XA + 610.0, Y0 + 500.0, 80, 300)          # on A and on B; B is the later, and lies on top
got = N.build(out_path("used.tif"), plan_ov, src, [A, B])
check("build tells which images gave cells: under a later image that covers the plan, the earlier gave none",
      got.get("used") == ["m_b"], got.get("used"))
loose = Local([A, B], loose=True)                                      # a catalog that lists B too, which lies beside
msgs = Msgs()
out_u = os.path.join(minor_dir, "used_a.tif")
got = N.run(out_u, extent=box_a, year="2023", service=loose, messages=msgs)
md = arcpy.metadata.Metadata(out_u)
check("the days and the names in the messages and the metadata are those of the images that gave cells, not of every "
      "image the catalog listed",
      "(flown 2023-07-01)" in msgs.all() and "2023-07-20" not in msgs.all() and got.get("ids") == ["m_a"]
      and tuple(got.get("days")) == ("2023-07-01", "2023-07-01") and got.get("images_used") == 1
      and "m_a" in (md.description or "") and "m_b" not in (md.description or "") and "2023-07-20" not in (md.summary or ""),
      (msgs.all()[:400], got.get("ids"), got.get("days"), got.get("images_used")))

# (3) the source that sends tiles: nothing is known of its cells but their size
msgs = Msgs()
out_t = os.path.join(minor_dir, "tiles_words.tif")
got = N.run(out_t, study_area_layer=tri_fc, service=Tiles([A, B]), messages=msgs)
md = arcpy.metadata.Metadata(out_t)
check("a run from the source that sends tiles does not say that nothing was resampled: the cells are of the imagery's "
      "size, each with the value of the nearest cell, which can move values by up to half a cell",
      "nothing was resampled" not in msgs.all() and "nearest" in msgs.all() and "half a cell" in msgs.all()
      and "The cells are the imagery's own." not in (md.summary or "") and "nearest" in (md.summary or ""),
      (msgs.all()[-500:], md.summary))

# (4) a signature that begins with an encoded character
other_ = "https://x.blob/naip/m.tif?sv=2024-05-04&se=2026-12-25T10%3A00%3A00Z&sig=%2BOTHEROTHER%2Fabc%3D&sp=rl"
clean = N.PlanetaryComputer().scrub("could not open " + other_ + " or " + N.urllib.parse.quote(other_, safe=""))
check("a signature that begins with an encoded character, in a token the tool does not hold, is taken out as well",
      "OTHEROTHER" not in clean and "m.tif" in clean, clean)

# (5) a distance around polygons: the round corners
sq_ = [(XA + 400.0, Y0 + 400.0), (XA + 500.0, Y0 + 400.0), (XA + 500.0, Y0 + 500.0), (XA + 400.0, Y0 + 500.0)]
plan_b = N.Plan(26914, 0.6, XA + 97.0, Y0 + 803.0, 1177, 1177)
inside_b = N._Clip([polygon_wkb(sq_)], plan_b, 300.0).inside(0, plan_b.rows)
xs_ = plan_b.x0 + (np.arange(plan_b.cols) + 0.5) * 0.6
ys_ = plan_b.y1 - (np.arange(plan_b.rows) + 0.5) * 0.6
dist_ = np.hypot(np.maximum(np.abs(xs_ - (XA + 450.0)) - 50.0, 0.0)[None, :],
                 np.maximum(np.abs(ys_ - (Y0 + 450.0)) - 50.0, 0.0)[:, None])
left_out = (dist_ <= 300.0) & ~inside_b
beyond_ = (dist_ > 300.0) & inside_b
deepest = float((300.0 - dist_[left_out]).max()) if left_out.any() else 0.0
check("a distance of 300 m around a polygon, cells of 0.6 m: the round corners are followed to within a quarter of a "
      "cell, and no cell beyond the distance is kept",
      deepest <= 0.15 + 1e-9 and not beyond_.any(), (int(left_out.sum()), deepest, int(beyond_.sum())))


# (6) the image store, read as the real one is: through GDAL's /vsicurl, from the stand-in on this computer
def ranged(data):
    """An answer that sends a file whole or in the pieces asked for, as a file store does."""
    def answer(req):
        rng = req.headers.get("range") or ""
        if rng.startswith("bytes="):
            a, b = rng[6:].split("-")
            a = int(a)
            b = min(int(b) if b else len(data) - 1, len(data) - 1)
            return 206, {"Content-Range": "bytes {}-{}/{}".format(a, b, len(data)), "Accept-Ranges": "bytes",
                         "Content-Type": "image/tiff"}, data[a:b + 1]
        return 200, {"Accept-Ranges": "bytes", "Content-Type": "image/tiff"}, data
    return answer


class Curl(Local):
    """The made-up images behind an address. (GDAL's own tries are turned off: they wait seconds.)"""
    words = "the stand-in's file store"

    def __init__(self, images, base):
        Local.__init__(self, images)
        self.base = base

    def path(self, image):
        self.paths += 1
        return "/vsicurl?empty_dir=yes&max_retry=0&url=" + N.urllib.parse.quote(
            self.base + os.path.basename(image.href), safe="")


def built(name, plan, service, images):
    try:
        return N.build(out_path(name), plan, service, images), None
    except N.NaipError as err:
        return None, err


with StandIn() as web:
    store = web.url + "store/"
    data_a = open(A.href, "rb").read()
    plan_c = N.Plan(26914, 1.0, XA + 100.0, Y0 + 300.0, 120, 100)
    want_c, _tc = truth(plan_c, [A])
    # (GDAL keeps what it has read of an address, so each case has an address of its own)
    web.answer("/store/one/m_a.tif", status=404, body=b"", times=1)
    web.answer("/store/one/m_a.tif", handler=ranged(data_a))
    with pointed(time, sleep=lambda s: None):
        got, e = built("curl_404.tif", plan_c, Curl([A], store + "one/"), [A])
    asked_c = len(web.asked("/store/one/m_a.tif"))
    check("an image whose first request fails (404) is really asked for again: the tool's next try is not answered from "
          "GDAL's memory of the failure, and the run succeeds",
          e is None and got is not None and asked_c >= 2 and np.array_equal(read(out_path("curl_404.tif"))[0], want_c),
          (repr(e)[:260], asked_c))
    web.forget()
    web.answer("/store/two/m_a.tif", status=429, body=b"slow down", headers={"Retry-After": "120"})
    with pointed(time, sleep=lambda s: None):
        got, e = built("curl_429.tif", plan_c, Curl([A], store + "two/"), [A])
    asked_c = len(web.asked("/store/two/m_a.tif"))
    check("the image store says that requests are limited (429): the run stops with the words for a limit, not with "
          "advice to check the internet connection",
          isinstance(e, N.NaipError) and "limiting requests" in str(e) and "Check the internet connection" not in str(e),
          repr(e)[:300])
    check("... and the tool does not ask the store again", asked_c == 1, asked_c)
    web.forget()
    web.answer("/store/two/m_a.tif", handler=ranged(data_a))
    got, e = built("curl_after.tif", plan_c, Curl([A], store + "two/"), [A])
    check("a failed open is not remembered into the next run: the same address, answered properly, is read",
          e is None and got is not None and len(web.asked("/store/two/m_a.tif")) >= 1
          and np.array_equal(read(out_path("curl_after.tif"))[0], want_c),
          (repr(e)[:260], len(web.asked("/store/two/m_a.tif"))))

    # (7) a limit said by the catalog and by The National Map
    with pointed(N, STAC=web.url + "stac", TOKEN_URL=web.url + "token"):
        web.forget()
        web.answer("/stac/search", status=429, body="slow down", headers={"Retry-After": "120"})
        text = raises("the catalog says that requests are limited, and for how long: the message gives the time",
                      N.NaipError, lambda: N.PlanetaryComputer().search(BOX), "2 minutes")
        check("... in the words for a limit, after one request", "limiting requests" in text and len(web.requests) == 1,
              (text, len(web.requests)))
    with pointed(N, USGS=web.url + "usgs", USGS_TIMEOUT=2):
        nm = N.NationalMap(pause=0.0)
        web.forget()
        web.answer("/usgs/exportImage", status=429, body="slow down", headers={"Retry-After": "120"})
        text = raises("The National Map says that requests are limited (429): the run stops there, in the words for a limit",
                      N.NaipError, lambda: nm.read_tile(26914, 584000.0, 4260000.0, 200, 200, 1.0), "limiting requests")
        check("... after one request and not three, with the time it asks for",
              len(web.requests) == 1 and "2 minutes" in text, (len(web.requests), text))
        web.forget()
        web.answer("/usgs/exportImage", status=403, body="no")
        raises("The National Map refuses a tile (403): an error that carries the code", N.NaipError,
               lambda: nm.read_tile(26914, 584000.0, 4260000.0, 200, 200, 1.0), "error 403")
        check("... and a refusal is not asked again", len(web.requests) == 1, len(web.requests))
        web.forget()
        web.answer("/usgs/query", status=429, body="slow down")
        raises("The National Map's catalog says that requests are limited: the words for a limit", N.NaipError,
               lambda: nm.newest(BOX), "limiting requests")
        slow = N.NationalMap(pause=0.4)
        web.forget()
        web.answer("/usgs/exportImage", handler=tile_of, delay=0.5)
        slow.read_tile(26914, 584000.0, 4260000.0, 20, 20, 1.0)
        slow.read_tile(26914, 584020.0, 4260000.0, 20, 20, 1.0)
        gap_ = web.requests[1].time - web.requests[0].time
        check("the pause between two requests is counted from the END of the first answer: a tile that takes half a "
              "second is followed by the whole pause", gap_ >= 0.5 + 0.38, gap_)
    check("no request the stand-in could not answer (the minor faults)", web.unanswered == [], web.unanswered)

# (8) a wait between two tries that Cancel can end
stops = []


def cancel_in_the_wait():
    stops.append(1)
    return len(stops) >= 3                                             # asked before the try, and then during the wait


with pointed(N.Mosaic, read=breaking):
    breaks.update(left=99, seen=0)
    began = time.time()
    raises("Cancel during the wait between two tries of a read ends the run", N.Cancelled,
           lambda: N.build(out_path("wait_cancel.tif"), plan1, src, [A, B], cancelled=cancel_in_the_wait))
    check("... at once, after the one try", breaks["seen"] == 1 and time.time() - began < 1.5,
          (breaks["seen"], time.time() - began))

# (9) Newest takes a year whose images lie beside the polygons
K = make_image("m_k", 26914, XA + 500, Y0 + 600, 200, 200, 1.0, 70, 2024, "2024-08-01")
ell = fc("ell", "POLYGON", [poly([(XA + 100, Y0 + 100), (XA + 650, Y0 + 100), (XA + 650, Y0 + 300), (XA + 300, Y0 + 300),
                                  (XA + 300, Y0 + 550), (XA + 100, Y0 + 550)])])
text = raises("Newest takes a year whose images lie beside the polygons: the error names the other years there",
              N.NaipError, lambda: N.run(os.path.join(minor_dir, "ell.tif"), study_area_layer=ell, year="Newest",
                                         service=Local([A, K])), "2023")
check("... after saying what happened, and with what to do", "No imagery of 2024 lies on the study area itself" in text
      and "choose" in text.lower() and not os.path.exists(os.path.join(minor_dir, "ell.tif")), text)

# (10) polygons so narrow that no cell center lies inside them
# (a strip 0.2 m wide that runs on the diagonal BETWEEN the cell centers: a center on its edge would count as inside)
thin = fc("thin", "POLYGON", [poly([(XA + 200.3, Y0 + 100.0), (XA + 200.5, Y0 + 100.0), (XA + 300.5, Y0 + 200.0),
                                    (XA + 300.3, Y0 + 200.0)])])
text = raises("polygons narrower than a cell, with no cell center inside: the error says so, and does not say that the "
              "images lie beside the study area", N.NaipError,
              lambda: N.run(os.path.join(minor_dir, "thin.tif"), study_area_layer=thin, year="2023", service=every),
              "No cell center", "beside it")
check("... and it names the cure, a distance around the study area", "distance to add around" in text.lower(), text)

# ---- the end --------------------------------------------------------------------------------------------------
check("nothing in this suite reached, or tried to reach, another computer", guard.attempts == [], guard.attempts)
guard.stop()
try:
    arcpy.management.ClearWorkspaceCache()
except Exception:                                              # noqa: BLE001
    pass
if os.environ.get("KEEP_TEST_DATA") == "1":
    print("test data kept in", work)
else:
    shutil.rmtree(work, ignore_errors=True)
print("%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
