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

"""Load Burn Severity Bundle: the data bundles of the Burn Severity
Portal (MTBS, RAVG and BAER), as they arrive by email.

A bundle is a zip file. Inside it each fire has a folder of files named

    <program>_<fire id>_<map id>_<pre-fire date>_<post-fire date>_<product>.<ext>

with the fire's perimeter as a shapefile and its rasters as GeoTIFFs in
the fire's own projection, with true 30-meter cells: the continuous
indices (dNBR, RdNBR and, for RAVG, the modelled losses) and the
classified maps. The classified rasters come with a color table and no
attribute table, so their values have no names.

This engine

  * unpacks a zip (or reads a folder already unpacked),
  * writes every fire's perimeter to one feature class,
  * copies every raster to the output workspace, and gives every
    classified raster an attribute table with the NAME of each class,
  * summarizes each fire in a table: the area in each class, measured
    from the true cells, and the mean, standard deviation and range of
    each continuous index inside the burned area.

Only the Python standard library, arcpy, numpy and GDAL are used.
"""

import datetime
import os
import re
import shutil
import tarfile
import zipfile
import zlib

import burn_severity as B
import gbif_occurrences as G

n0 = G.n0
Cancelled = G.Cancelled
BundleError = B.FireError

ACRE_M2 = 4046.8564224
FOLDER = "Burn_Severity_Bundles"

# RAVG's four classes of basal area loss, which only its earlier bundles hold. The classes and the colors
# are the bundle's own: the classes as its ..._ravg_metadata.txt lists them ("1 = 0% BA mortality, 2 = 0% <=
# BA mort < 25%, 3 = 25% <= BA mort < 75%, 4 = BA mort >= 75%"), the colors from the raster's color table
# (the Initial assessment of the Prisoner Lake fire of 2012, read 26 December 2026).
BA4_CLASSES = [
    B._c(1, "0% basal area loss", 0, 100, 0), B._c(2, ">0% to <25%", 0, 255, 0),
    B._c(3, "25% to <75%", 255, 255, 0), B._c(4, "75% to 100%", 255, 0, 0)]

# product token of a file name -> (what it is, kind, classes for a classified raster, long name)
PRODUCTS = {
    "dnbr": ("continuous", None, "dNBR: differenced Normalized Burn Ratio (pre-fire NBR minus post-fire NBR, times 1000)"),
    "rdnbr": ("continuous", None, "RdNBR: Relative differenced Normalized Burn Ratio (dNBR divided by the square root of the absolute pre-fire NBR)"),
    "dnbr6": ("classified", B.MTBS_CLASSES, "MTBS thematic burn severity, 6 classes"),
    "ba": ("continuous", None, "RAVG percent basal area loss, modelled (0 to 100)"),
    "cc": ("continuous", None, "RAVG percent canopy cover loss, modelled (0 to 100)"),
    "cbi": ("continuous", None, "RAVG composite burn index, modelled (0 to 3)"),
    "ba7": ("classified", B.BA7_CLASSES, "RAVG percent basal area loss, 7 classes"),
    "cc5": ("classified", B.CC5_CLASSES, "RAVG percent canopy cover loss, 5 classes"),
    "cbi4": ("classified", B.CBI4_CLASSES, "RAVG composite burn index, 4 classes"),
    "sbs": ("classified", B.SBS_CLASSES, "BAER soil burn severity"),
    "barc4": ("classified", B.SBS_CLASSES, "BAER Burned Area Reflectance Classification (BARC), 4 classes"),
    "barc": ("classified", B.SBS_CLASSES, "BAER Burned Area Reflectance Classification (BARC), 4 classes"),
    "barc256": ("continuous", None, "BAER Burned Area Reflectance Classification (BARC), 256 values"),
    # RAVG's earlier bundles (see find_dated). Their metadata file says that the NDVI takes the place of
    # the NBR "when using alternative imagery", that is, where the satellite images are not Landsat's.
    "dndvi": ("continuous", None, "dNDVI: differenced Normalized Difference Vegetation Index, which RAVG used in "
                                  "place of dNBR with satellite images other than Landsat's"),
    "rdndvi": ("continuous", None, "RdNDVI: Relative differenced Normalized Difference Vegetation Index, which "
                                   "RAVG used in place of RdNBR with satellite images other than Landsat's"),
    "ba4": ("classified", BA4_CLASSES, "RAVG percent basal area loss, 4 classes"),
    # ("Ba7class listed above with no data class (Class 9) burned into data layer": the metadata file's
    # words. No such file was in the bundle read; class 9 is the mask class of BA7_CLASSES.)
    "ba7_unmappable": ("classified", B.BA7_CLASSES, "RAVG percent basal area loss, 7 classes, with the cells that "
                                                    "could not be assessed as class 9"),
}
EVENT = re.compile(r"^[a-z]{2}\d{13,}$", re.I)
# <fire ID>_<date>_..., the names of the files of RAVG's earlier bundles (see find_dated)
DATED = re.compile(r"^(?P<event>[a-z]{2}\d{13,})_(?P<rest>\d{8}_.+)$", re.I)
PROGRAM_WORDS = ("MTBS", "RAVG", "BAER")
RAVG_TOKENS = ("ba", "cc", "cbi", "ba4", "ba7", "cc5", "cbi4")
OLD_SKIP = ("utm", "alb", "albers", "30m")             # words of an older file name that say nothing of the product
OLD_PRODUCTS = {"barc4": "barc4", "barc": "barc", "barc256": "barc256", "barca": "barca", "dnbr": "dnbr",
                "pre": "pre", "prefire": "pre", "post": "post"}
NAME = re.compile(r"^(?P<prog>[a-z]+)_(?P<event>[a-z]{2}\d{13,})_(?P<map>\d+)_(?P<rest>.+)$", re.I)

SUMMARY_FIELDS = [
    ("program", "Program", "TEXT", 20, "The mapping program: MTBS, RAVG or BAER."),
    ("fire_name", "Fire name", "TEXT", 120, "The name of the fire, from the bundle's perimeter."),
    ("fire_id", "Fire ID", "TEXT", 40, "The program's identifier of the fire."),
    ("fire_year", "Year", "LONG", None, "The year of the ignition date."),
    ("product", "Raster", "TEXT", 40, "The raster this row summarizes: the product token of its file name."),
    ("kind", "Kind", "TEXT", 12, "classified or continuous."),
    ("class_value", "Class value", "LONG", None, "For a classified raster, the cell value of the class of this row."),
    ("class_name", "Class name", "TEXT", 60, "For a classified raster, the name of the class of this row."),
    ("cells", "Cells", "LONG", None, "The number of cells: in the class, or with a value inside the burned area."),
    ("hectares", "Hectares", "DOUBLE", None, "The area of those cells in hectares, from the raster's true cell size."),
    ("acres", "Acres", "DOUBLE", None, "The area of those cells in acres."),
    ("percent", "Percent", "DOUBLE", None,
     "For a classified raster, the class's share of the cells the program assessed. Cells outside the fire, "
     "cells without data and the program's mask classes are not counted in the total; a mask class has no percent."),
    ("mean", "Mean", "DOUBLE", None, "For a continuous raster, the mean of its values."),
    ("std_dev", "Standard deviation", "DOUBLE", None, "For a continuous raster, the standard deviation of its values."),
    ("minimum", "Minimum", "DOUBLE", None, "For a continuous raster, its smallest value."),
    ("median", "Median", "DOUBLE", None, "For a continuous raster, its median value."),
    ("maximum", "Maximum", "DOUBLE", None, "For a continuous raster, its largest value."),
    ("raster", "Raster path", "TEXT", 255, "The copy of the raster this tool wrote."),
    # the LAST column (added 2026-12-29), so that nothing that reads the table by position changes
    ("map_id", "Map ID", "LONG", None,
     "The Burn Severity Portal's number for the assessment this row is of (its map ID), as in the map_id field "
     "of the perimeters. Two assessments of one fire have the same fire ID and different map IDs. Empty where "
     "the bundle's files give no map ID."),
]


def map_id_of(key, attrs):
    """The map ID of one fire of a bundle, for the summary table: the number the bundle's own perimeter gives
    (the one the perimeters' map_id field holds), or, where it gives none, the number in the names of the fire's
    files. None where neither gives one, as in a bundle whose files are named by their dates."""
    for v in ((attrs or {}).get("MAP_ID"), key[2] if len(key) > 2 else None):
        if v is None or isinstance(v, bool) or (isinstance(v, str) and not v.strip()):
            continue
        try:
            return int(float(v))
        except (TypeError, ValueError, OverflowError):
            continue
    return None
# where the summary table may be written: said by the dialog and by the running tool
SUMMARY_PLACE = ("Put the summary table in a file geodatabase, or give it a name that ends in .csv in a folder "
                 "(comma-separated text).")


def _damaged_words(src, member, error):
    return ("The zip file {} is damaged{} ({}). Nothing was loaded. Download the bundle again from the link in "
            "the Burn Severity Portal's email, and run the tool on the new file.".format(
                src, "" if not member else ": {} could not be unpacked from it".format(member),
                " ".join(str(error).split())[:200]))


def unpack(source, home):
    """The folder that holds a bundle's files: the folder itself, or a
    zip unpacked beside the output (never above it: entries with .. or a
    drive are refused)."""
    src = str(source or "").strip().strip('"')
    if os.path.isdir(src):
        return src, False
    if not os.path.isfile(src):
        raise BundleError("There is no file or folder at {}.".format(src))
    if not zipfile.is_zipfile(src):
        raise BundleError("{} is not a zip file. Give the zip file that the Burn Severity Portal's email "
                          "links to, or the folder it was unzipped into.".format(src))
    base = os.path.join(home, FOLDER, os.path.splitext(os.path.basename(src))[0])
    try:
        opened = zipfile.ZipFile(src)
    except (zipfile.BadZipFile, EOFError) as e:
        raise BundleError(_damaged_words(src, None, e))
    with opened as z:
        # Two bundles saved under one file name must not share a folder: a folder that holds bundle files
        # this zip does not hold is another bundle's, and this one is unpacked beside it. (Before
        # 2026-12-25 the files of both were mixed, and a fire of the earlier bundle was loaded again.)
        names = set(os.path.basename(i.filename).lower() for i in z.infolist() if not i.is_dir())
        folder, n = base, 1
        while os.path.isdir(folder) and _holds_another_bundle(folder, names):
            n += 1
            folder = "{}_{}".format(base, n)
        os.makedirs(folder, exist_ok=True)
        root = os.path.abspath(folder)
        for info in z.infolist():
            if info.is_dir():
                continue
            target = os.path.abspath(os.path.join(root, info.filename))
            if not target.startswith(root + os.sep) or ".." in info.filename.replace("\\", "/").split("/"):
                raise BundleError("The zip file holds an entry outside its own folder ({}), so it was not "
                                  "unpacked.".format(info.filename))
            os.makedirs(os.path.dirname(target), exist_ok=True)
            # A file already there is kept only when it IS the zip's file: the same size and the same
            # checksum. Size alone kept the earlier bundle's perimeter beside the later one's projection
            # file, which put the fire thousands of kilometers away.
            if (os.path.isfile(target) and os.path.getsize(target) == info.file_size
                    and _crc_of(target) == info.CRC):
                continue
            # Python tests each file against the zip's own checksum as it is read to its end. A zip that is
            # damaged, or was cut short on its way from the portal, stopped the tool with a traceback and left
            # half a file under the file's name (the pass of 26 December 2026: tracker entry 55).
            try:
                with z.open(info) as srcf, open(target, "wb") as dst:
                    while True:
                        chunk = srcf.read(1 << 20)
                        if not chunk:
                            break
                        dst.write(chunk)
            except (zipfile.BadZipFile, zlib.error, EOFError) as e:
                try:
                    os.remove(target)
                except OSError:
                    pass
                raise BundleError(_damaged_words(src, info.filename, e))
    return folder, True


def _crc_of(path):
    """The CRC-32 of a file, as a zip file records it. None when the file cannot be read."""
    import zlib

    crc = 0
    try:
        with open(path, "rb") as f:
            while True:
                chunk = f.read(1 << 20)
                if not chunk:
                    break
                crc = zlib.crc32(chunk, crc)
    except OSError:
        return None
    return crc & 0xFFFFFFFF


def _holds_another_bundle(folder, names):
    """True when ``folder`` holds a bundle's own raster or perimeter (a .tif or .shp named in the
    portal's way) that is not among ``names``, the lower-case file names of the zip being unpacked."""
    for _base, _dirs, files in os.walk(folder):
        for f in files:
            stem, ext = os.path.splitext(f)
            if (ext.lower() in (".tif", ".shp") and (NAME.match(stem) or DATED.match(stem))
                    and f.lower() not in names):
                return True
    return False


def find_fires(folder):
    """{(program, fire id, map id): {"perimeter": path, "rasters":
    {product: path}, "pre": date, "post": date}} for the bundle files
    under a folder.

    A folder may hold the same assessment twice, in two folders with
    files of the same names (a bundle in the UTM projection and one in
    Albers, unzipped side by side). The two were read as one fire: each
    file of the second took the place of its namesake, half the rasters
    were loaded under names with a date in them, and the run said of the
    other folder that it held nothing this tool reads (independent review,
    2026-12-25). Such a fire is now read from ONE of its folders, the one
    with the most files this tool reads, or the first by name where they
    hold as many; the others are listed under "twice", for the run to
    name."""
    fires = {}
    places = {}                                # key -> {folder: [names of its files, in lower case]}
    for base, _dirs, files in os.walk(folder):
        for f in files:
            stem, ext = os.path.splitext(f)
            if ext.lower() in (".tif", ".shp"):
                m = NAME.match(stem)
                if m:
                    key = (m.group("prog").upper(), m.group("event").upper(), m.group("map"))
                    places.setdefault(key, {}).setdefault(base, []).append(f.lower())
    twice = {}                                 # key -> (the folder that is read, [the folders that are not])
    for key, dirs in places.items():
        names = sorted(dirs, key=lambda d_: (-len(dirs[d_]), d_.lower()))
        again = [d_ for d_ in names[1:] if set(dirs[d_]) & set(dirs[names[0]])]
        if again:
            twice[key] = (names[0], again)
    for base, _dirs, files in os.walk(folder):
        for f in files:
            stem, ext = os.path.splitext(f)
            ext = ext.lower()
            if ext not in (".tif", ".shp"):
                continue
            m = NAME.match(stem)
            if not m:
                continue
            tokens = m.group("rest").split("_")
            dates = [t for t in tokens if re.match(r"^\d{8}$", t)]
            product = "_".join(t for t in tokens if not re.match(r"^\d{8}$", t)).lower()
            key = (m.group("prog").upper(), m.group("event").upper(), m.group("map"))
            if key in twice and base in twice[key][1]:
                continue                                     # the fire's other copy: not read (see above)
            d = fires.setdefault(key, {"perimeter": None, "rasters": {}, "pre": None, "post": None})
            if key in twice:
                d["twice"] = twice[key]
            if dates:
                d["pre"] = dates[0] if len(dates) > 1 else d["pre"]
                d["post"] = dates[-1]
            if ext == ".shp":
                if "burn" in product or "bndy" in product or "perim" in product or d["perimeter"] is None:
                    d["perimeter"] = os.path.join(base, f)
            else:
                d.setdefault("found", []).append((product, dates[-1] if dates else "", os.path.join(base, f)))
    for d in fires.values():
        _label_found(d)
    return fires


def _label_found(d):
    """Names the rasters a fire's folder was found to hold (``found``:
    product, date, path) by their products, into ``rasters``."""
    found = d.pop("found", [])
    # The satellite images (..._<date>_<sensor>_refl) carry one date each, and it is all that tells
    # the image before the fire from the one after: their names keep it, and say which is which.
    images = sorted((i for i in found if i[0].split("_")[-1] == "refl"), key=lambda i: (i[1], i[0]))
    two = len(images) == 2 and images[0][1] and images[0][1] != images[1][1]
    for n, (product, date, path) in enumerate(images):
        label = "_".join(w for w in (("pre", "post")[n] if two else "", date, product) if w)
        k = 2
        while label in d["rasters"]:
            label = "{}_{}_{}".format(k, date, product)
            k += 1
        d["rasters"][label] = path
    rest = [i for i in found if i[0].split("_")[-1] != "refl"]
    for product in sorted(set(i[0] for i in rest)):
        same = sorted(i for i in rest if i[0] == product)
        if len(same) == 1:
            d["rasters"][product] = same[0][2]
        else:
            for n, (_p, date, path) in enumerate(same, 1):
                d["rasters"]["{}_{}".format(date or n, product)] = path


def find_dated(folder, fires):
    """Add to ``fires`` the fires of a bundle whose files are named
    <fire ID>_<date>_<date>_<product>: the way RAVG named the files of its
    earlier bundles, which the portal still sends for the assessments its
    catalog marks "nonstandard" (Jeff's run of 26 December 2026: the
    Initial assessment of the Prisoner Lake fire of 2012, as the portal
    sent it). Such a bundle holds GeoTIFFs, its perimeter as
    ..._burn_bndy.shp and a text file, ..._metadata.txt, that names each
    raster and its classes; a satellite image is <fire ID>_<date>_<sensor>
    _refl. The names give no program and no map ID. The bundle was taken
    for BAER's older form: the run said it held Imagine files and no
    perimeter, took the perimeter from the catalog, named the rasters by
    their files and gave the class rasters no class names.

    The program is read from the folders above the files (ravg/2012/<fire
    ID>), or from the name of a file beside them (..._ravg_metadata.txt),
    or, failing both, is RAVG where a raster is one of RAVG's products. A
    folder that tells no program is left to ``find_older``. A fire that is
    there twice is read from the folder with the most files, as in
    ``find_fires``. Returns the keys added."""
    taken = set()
    for d in fires.values():
        for p in [d.get("perimeter")] + list(d["rasters"].values()):
            if p:
                taken.add(os.path.normcase(os.path.dirname(p)))
    places = {}                                # key -> {folder: [(extension, product, dates, path)]}
    words = {}                                 # folder -> the assessment its metadata file names
    for base, _dirs, files in os.walk(folder):
        if os.path.normcase(base) in taken:
            continue
        hits = []
        for f in sorted(files):
            stem, ext = os.path.splitext(f)
            ext = ext.lower()
            m = DATED.match(stem) if ext in (".tif", ".img", ".shp") else None
            if not m:
                continue
            tokens = m.group("rest").split("_")
            dates = [t for t in tokens if re.match(r"^\d{8}$", t)]
            product = "_".join(t for t in tokens if not re.match(r"^\d{8}$", t)).lower()
            if product:
                hits.append((m.group("event").upper(), ext, product, dates, os.path.join(base, f)))
        # the mark of this way of naming is the PAIR of dates, of the images before and after the fire: a
        # folder without one file so named is not taken here (BAER's older files are named in their own ways)
        if not any(len(h[3]) > 1 for h in hits):
            continue
        parts = [p.upper() for p in os.path.relpath(base, folder).replace("/", "\\").split("\\")]
        named = [w.upper() for f in files for w in re.split(r"[_\-\s.]+", f)]
        program = ([p for p in parts if p in PROGRAM_WORDS] + [w for w in named if w in PROGRAM_WORDS] + [
            "RAVG" for h in hits if h[1] != ".shp" and h[2].split("_")[-1] in RAVG_TOKENS] + [None])[0]
        if not program:
            continue
        for event, ext, product, dates, path in hits:
            places.setdefault((program, event, ""), {}).setdefault(base, []).append((ext, product, dates, path))
        words[base] = _assessment_in(base, files)
    added = []
    for key in sorted(places):
        dirs = places[key]
        order = sorted(dirs, key=lambda b: (-len(dirs[b]), b.lower()))
        d = {"perimeter": None, "rasters": {}, "pre": None, "post": None, "dated": True, "dirs": [order[0]],
             "assessment": words.get(order[0])}
        if len(order) > 1:
            d["twice"] = (order[0], order[1:])
        for ext, product, dates, path in dirs[order[0]]:
            if len(dates) > 1:
                d["pre"], d["post"] = dates[0], dates[-1]
            if ext == ".shp":
                if "burn" in product or "bndy" in product or "perim" in product or d["perimeter"] is None:
                    d["perimeter"] = path
            else:
                d.setdefault("found", []).append((product, dates[-1], path))
        _label_found(d)
        fires[key] = d
        added.append(key)
    return added


def _assessment_in(base, files):
    """"Initial" or "Extended", as the metadata text file of a bundle of
    the dated form says ("Type of assessment: Initial"); None when the
    folder holds no such file or the file does not say."""
    for f in sorted(files):
        if not f.lower().endswith("_metadata.txt"):
            continue
        try:
            with open(os.path.join(base, f), encoding="utf-8", errors="replace") as fh:
                text = fh.read(200000)
        except OSError:
            continue
        m = re.search(r"Type of assessment:[ \t]*([A-Za-z]+)", text)
        if m:
            return m.group(1).capitalize()
    return None


def dated_attributes(attrs, program, event, d):
    """What the perimeter of a bundle of the dated form says of its fire,
    under the names the portal's usual perimeters use. Its shapefile has
    Fire_ID, Fire_Name, Year, StartMonth, StartDay, Acres and Comment; the
    kind of assessment is in the bundle's metadata text file; it gives no
    map ID, no fire type and no thresholds. The fire's name is written in
    capitals, as the portal's catalog and its usual bundles write it (this
    bundle says "Prisoner Lake", the catalog "PRISONER LAKE"), so that the
    rasters of one fire are named alike whichever tool made them."""
    out = dict(attrs)
    out["MAP_PROG"] = program
    out["EVENT_ID"] = str(attrs.get("FIRE_ID") or "").strip().upper() or event
    out["INCID_NAME"] = str(attrs.get("FIRE_NAME") or "").strip().upper() or None
    try:
        out["IG_DATE"] = "{:04d}-{:02d}-{:02d}".format(
            int(attrs.get("YEAR")), int(attrs.get("STARTMONTH")), int(attrs.get("STARTDAY")))
        if not (1 <= int(attrs.get("STARTMONTH")) <= 12 and 1 <= int(attrs.get("STARTDAY")) <= 31):
            out["IG_DATE"] = None
    except (TypeError, ValueError):
        out["IG_DATE"] = None
    out["BURNBNDAC"] = attrs.get("ACRES")
    out["ASMNT_TYPE"] = d.get("assessment")
    out["MAP_ID"] = None
    return out


def untar(path):
    """Unpack a tar archive of an older bundle into a folder beside it:
    plain files only, each by its own name (no folders, no links)."""
    out = os.path.splitext(path)[0] + "_unpacked"
    try:
        # a file unpacked BEFORE the archive was last written came from an earlier archive of that name
        # (two bundles saved under one file name): its size alone does not make it this archive's file
        written = os.path.getmtime(path)
        with tarfile.open(path) as t:
            for m in t.getmembers():
                name = os.path.basename(m.name.replace("\\", "/"))
                if not m.isfile() or not name or name.startswith("."):
                    continue
                os.makedirs(out, exist_ok=True)
                target = os.path.join(out, name)
                if (os.path.isfile(target) and os.path.getsize(target) == m.size
                        and os.path.getmtime(target) >= written):
                    continue
                src = t.extractfile(m)
                with open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst, 1 << 20)
    except (tarfile.TarError, OSError, EOFError):
        return None
    return out if os.path.isdir(out) else None


def find_older(folder, fires):
    """Add to ``fires`` the fires of a bundle that came in the portal's
    older form (BAER fires before 2017, in the bundles seen): a folder
    named for the fire's id, holding rasters in ERDAS Imagine format, or a
    tar archive of them, with names that differ from fire to fire, and no
    perimeter. Every raster in such a folder is taken. Returns the keys
    added."""
    from osgeo import gdal

    gdal.UseExceptions()

    def event_of(base):
        parts = os.path.relpath(base, folder).replace("/", "\\").split("\\")
        ev = [p for p in parts if EVENT.match(p)]
        if not ev:
            return None, None
        prog = [p.upper() for p in parts if p.upper() in ("MTBS", "RAVG", "BAER")]
        return (prog[0] if prog else "BAER"), ev[-1].upper()

    taken = set()
    for d in fires.values():
        for p in [d.get("perimeter")] + list(d["rasters"].values()):
            if p:
                taken.add(os.path.normcase(os.path.dirname(p)))
        # (the other copy of a fire that is in the bundle twice is not an older fire: the run names it itself)
        for p in (d.get("twice") or (None, ()))[1]:
            taken.add(os.path.normcase(p))
    for base, _dirs, files in list(os.walk(folder)):
        if os.path.normcase(base) not in taken and event_of(base)[1]:
            for f in files:
                if f.lower().endswith(".tar"):
                    untar(os.path.join(base, f))
    found = {}                                 # key -> [(name words, product, date, path)]
    dirs = {}
    for base, _dirs, files in os.walk(folder):
        program, event = event_of(base)
        if not event or os.path.normcase(base) in taken:
            continue
        key = (program, event, "")
        for f in sorted(files):
            stem, ext = os.path.splitext(f)
            ext = ext.lower()
            if ext == ".tar":
                dirs.setdefault(key, set()).add(base)
            if ext not in (".img", ".tif") or NAME.match(stem):
                continue
            path = os.path.join(base, f)
            try:
                ds = gdal.Open(path)
                bands = ds.RasterCount
                ds = None
            except Exception:                                    # noqa: BLE001
                continue
            words = [w for w in re.split(r"[_\-\s]+", stem.lower()) if w]
            dates = [w for w in words if re.match(r"^\d{8}$", w)]
            words = [w for w in words if w not in OLD_SKIP and not re.match(r"^\d{8}$", w)]
            known = [w for w in words if w in OLD_PRODUCTS]
            product = OLD_PRODUCTS[known[-1]] if known else ("image" if bands > 1 else "raster")
            found.setdefault(key, []).append((tuple(w for w in words if w not in OLD_PRODUCTS), product,
                                              dates[-1] if dates else "", path))
            dirs.setdefault(key, set()).add(base)
    added = []
    for key, items in found.items():
        several = len(set(i[0] for i in items)) > 1        # more than one fire name in the folder
        d = {"perimeter": None, "rasters": {}, "pre": None, "post": None, "older": True,
             "dirs": sorted(dirs.get(key, ()))}
        for words, product, date, path in sorted(items, key=lambda i: i[3].lower()):
            label = "_".join(list(words) + [product]) if several and words else product
            if date and (product in ("pre", "post", "image") or label in d["rasters"]):
                label = "{}_{}".format(label, date) if product in ("pre", "post", "image") else "{}_{}".format(
                    date, label)                                  # an image's name keeps the date it was taken
            k = 2
            base_label = label
            while label in d["rasters"]:
                label = "{}_{}".format(k, base_label)          # the product word stays last: it tells the kind
                k += 1
            d["rasters"][label] = path
        fires[key] = d
        added.append(key)
    return added


def empty_numbers(shapefile):
    """The names (in upper case) of the number fields that hold NO value in
    the last row of a bundle's perimeter shapefile.

    arcpy's cursor gives an empty dBASE number as 0, so a fire whose
    bundle gives no standard deviation or no threshold was written with 0
    there (independent review, 2026-12-25: six such numbers in the four
    bundles looked at). GDAL tells an empty number from 0. An empty set
    when the file cannot be read that way: the values are then as arcpy
    gives them."""
    try:
        from osgeo import ogr

        ds = ogr.Open(shapefile)
        layer = ds.GetLayer(0)
        defn = layer.GetLayerDefn()
        numbers = [i for i in range(defn.GetFieldCount())
                   if defn.GetFieldDefn(i).GetType() in (ogr.OFTInteger, ogr.OFTInteger64, ogr.OFTReal)]
        empty = set()
        for feature in layer:
            empty = set(defn.GetFieldDefn(i).GetName().upper() for i in numbers
                        if not feature.IsFieldSetAndNotNull(i))
        ds = None
        return empty
    except Exception:                                            # noqa: BLE001
        return set()


def catalog_perimeter(feature, arcpy):
    """(attributes named as a bundle's perimeter shapefile names them,
    polygon in WGS 84) of a feature of the portal's fire catalog."""
    props = feature.get("properties") or {}
    attrs = dict((str(k).upper(), v) for k, v in props.items())
    attrs["ASMNT_TYPE"] = props.get("asmt_type")
    attrs["MOD_T"], attrs["HIGH_T"] = props.get("high_t"), props.get("mod_t")     # crosswise: see B.FIELDS
    shape = None
    try:
        g = arcpy.AsShape(feature.get("geometry"))
        shape = arcpy.FromWKB(bytes(g.WKB), arcpy.SpatialReference(4326))
    except Exception:                                            # noqa: BLE001
        shape = None
    return attrs, shape


def find_unread(folder, fires):
    """[(folder relative to the bundle, {extension: count})] for the folders
    of a bundle that hold files and none this tool reads. The portal sends
    some older assessments (BAER fires before 2017, in the bundles seen) in
    an older form: ERDAS Imagine rasters, tar archives, free file names and
    no perimeter. Those are reported, never guessed at."""
    read = set()
    for d in fires.values():
        for p in [d.get("perimeter")] + list(d["rasters"].values()):
            if p:
                read.add(os.path.normcase(os.path.dirname(p)))
        for p in d.get("dirs") or ():
            read.add(os.path.normcase(p))
        for p in (d.get("twice") or (None, ()))[1]:
            read.add(os.path.normcase(p))                # the fire's other copy: the run says so itself
    out = []
    for base, _dirs, files in os.walk(folder):
        files = [f for f in files if not f.startswith(".")]
        if not files or os.path.normcase(base) in read:
            continue
        exts = {}
        for f in files:
            e = (os.path.splitext(f)[1].lower() or "(no extension)")
            exts[e] = exts.get(e, 0) + 1
        out.append((os.path.relpath(base, folder), exts))
    return sorted(out)


def find_passed_over(folder, fires):
    """The rasters and shapefiles in the folders this tool READS that it did not take: a file whose name is in
    none of the bundle forms, or a second shapefile beside the perimeter. ``find_unread`` names only the
    folders with nothing the tool reads, so such a file was left out without a word (the pass of 26 December
    2026). A fire's second copy is not listed here: the run names it itself. Paths relative to the bundle."""
    def norm(p):
        return os.path.normcase(os.path.abspath(p))

    taken, read, other_copy = set(), set(), set()
    for d in fires.values():
        for p in [d.get("perimeter")] + list(d["rasters"].values()):
            if p:
                taken.add(norm(p))
                read.add(norm(os.path.dirname(p)))
        for p in d.get("dirs") or ():
            read.add(norm(p))
        for p in (d.get("twice") or (None, ()))[1]:
            other_copy.add(norm(p))
    out = []
    for base, _dirs, files in os.walk(folder):
        if norm(base) not in read or norm(base) in other_copy:
            continue
        for f in files:
            if (os.path.splitext(f)[1].lower() in (".tif", ".tiff", ".img", ".shp")
                    and norm(os.path.join(base, f)) not in taken):
                out.append(os.path.relpath(os.path.join(base, f), folder))
    return sorted(out)


MASK_FILE = "_mask_area.shp"


def mask_words(masks, folder):
    """What a run says of the mask_area shapefiles of a bundle, which it does not load. Until 27 December 2026
    they were named among the files the tool could not read, as "NOT LOADED" (Jeff: "Is this a bug?"). What
    is said of them here was measured on that day, on the bundles of his two runs: 4 of 18 RAVG fires and 2
    of 7 MTBS fires came with the file; every cell of the mask class of their classified rasters (class 9 of
    RAVG's, class 6 of MTBS's dnbr6) lay inside its polygons, the polygons held no other class of the fire,
    and no fire without the file had a cell of the mask class."""
    one = len(masks) == 1
    return ("{} of the bundle {} not loaded: {}{}. The portal sends a mask_area shapefile with some fires. In "
            "the two bundles this was checked on (27 December 2026: six fires of MTBS and RAVG that had one), "
            "its polygons outlined the cells that the fire's classified rasters hold as their mask class, and "
            "no fire without the file had such a cell. Those cells are in the rasters this tool loads, and the "
            "summary table gives their area. To see the polygons, add {} to a map yourself from {}.").format(
                "1 mask_area shapefile" if one else "{} mask_area shapefiles".format(n0(len(masks))),
                "was" if one else "were", "; ".join(masks[:12]),
                " and {} more".format(n0(len(masks) - 12)) if len(masks) > 12 else "",
                "it" if one else "them", folder)


def describe_raster(path):
    """(kind, classes or None, long name, cell area in square meters,
    values array, nodata) of a bundle raster."""
    import numpy as np
    from osgeo import gdal

    gdal.UseExceptions()
    ds = gdal.Open(path)
    band = ds.GetRasterBand(1)
    a = band.ReadAsArray()
    gt = ds.GetGeoTransform()
    sr = ds.GetSpatialRef()
    unit = sr.GetLinearUnits() if sr is not None and sr.IsProjected() else None
    cell_m2 = abs(gt[1] * gt[5]) * unit * unit if unit else None
    nodata = band.GetNoDataValue()
    is_byte = gdal.GetDataTypeName(band.DataType) == "Byte"
    bands = ds.RasterCount
    ds = None
    return a, nodata, cell_m2, is_byte, np, bands


def classify_product(product, a, nodata, is_byte, np):
    """(kind, classes, long name) of a raster, from its product token
    and, for a token this tool does not know, from its values."""
    tokens = product.split("_")
    for key in (product, "_".join(tokens[-2:]), tokens[-1]):
        if key in PRODUCTS:
            kind, classes, long_name = PRODUCTS[key]
            return kind, classes, long_name
    values = np.unique(a[a != nodata] if nodata is not None else a)
    if is_byte and values.size <= 16:
        return "classified", None, "Classified raster ({})".format(product)
    return "continuous", None, "Continuous raster ({})".format(product)


def fill_values(kind, classes, a, nodata, np):
    """The values of a bundle raster's cells that mean "nothing here", in
    the order they are to be treated: the FIRST is the one the loaded copy
    declares as its "no data" value, and cells of the others are rewritten
    as the first (a raster can declare only one). An empty list: the cells
    use no such value.

    A bundle's files do not always say what their cells do. Seen, or met by
    test: a class raster that declares nothing and has 0 outside the fire
    (MTBS); one that declares a value it does not use and is filled with
    255 (BAER's soil burn severity); one that declares nothing and is filled
    with 255; a continuous raster that declares one value and holds -32768;
    and one that holds BOTH the value it declares and -32768. So:

      * the value the file declares counts when the cells really hold it;
      * in a class raster of a kind this tool knows, 0 and 255 count as well
        wherever they are not classes;
      * in a class raster of a kind it does not know, only 0, and only when
        the file declares nothing (255 may be a class there);
      * in a continuous raster of whole numbers, -32768 counts as well.
    """
    def holds(v):
        return bool((a == v).any())

    fills = []
    if nodata is not None and holds(nodata):
        fills.append(nodata)
    whole = a.dtype.kind in "iu"
    if kind == "classified":
        known = set(int(c["value"]) for c in (classes or []))
        more = [v for v in (0, 255) if v not in known] if classes else ([0] if nodata is None else [])
    else:
        more = [-32768]
    for v in more:
        if whole and v not in fills and holds(v):
            fills.append(v)
    return fills


# A continuous raster -> the class raster of the same fire, made on the same cells (MTBS only: the pair that was
# measured, see measured_zeros).
ZERO_PARTNER = {"dnbr": "dnbr6"}
ZERO_FILL = -32768


def measured_zeros(rasters, product, src, a, np):
    """Which cells of 0 in a continuous raster are MEASUREMENTS and not cells without data, or None where that
    cannot be told. ``rasters`` are the fire's bundle rasters (product -> path).

    MTBS's dNBR files mostly declare 0 as their "no data" value, and 0 is the fill around the image. But a dNBR
    of exactly 0 is also a measurement: no change. MTBS's page of product descriptions says nothing of it (read
    27 December 2026), so the data were measured, on the 13 MTBS fires of one bundle: inside the perimeters 772
    cells held 0, about as many as held -1 or +1, in patches of 1 to 3 cells, none of them joined to the fill;
    and at those cells MTBS's own class raster (dnbr6) held "Unburned to Low" at 759, its mask class at 4 and 0
    at 9, and the RdNBR raster held values. So (Jeff, 27 December 2026) a cell of 0 is a value where the class
    raster of the same fire holds a class that is not its mask, and is without data everywhere else, as the
    file declares. Only where the two rasters are on the same cells."""
    partner = ZERO_PARTNER.get(str(product).lower())
    key = next((k for k in rasters if str(k).lower() == partner), None) if partner else None
    if key is None or PRODUCTS.get(partner, (None, None))[1] is None:
        return None
    try:
        from osgeo import gdal

        gdal.UseExceptions()
        own, other = gdal.Open(src), gdal.Open(rasters[key])
        if other.RasterCount != 1 or (other.RasterXSize, other.RasterYSize) != (own.RasterXSize, own.RasterYSize):
            return None
        g0, g1 = own.GetGeoTransform(), other.GetGeoTransform()
        if any(abs(p - q) > 1e-6 * max(1.0, abs(g0[1])) for p, q in zip(g0, g1)):
            return None
        c = other.GetRasterBand(1).ReadAsArray()
        own = other = None
    except Exception:                                            # noqa: BLE001
        return None
    if c.shape != a.shape:
        return None
    classes = [int(k["value"]) for k in PRODUCTS[partner][1] if not k.get("mask")]
    return (a == 0) & np.isin(c, classes)


def keep_measured_zeros(tif, measured, into=ZERO_FILL):
    """In a one-band GeoTIFF whose "no data" value is 0: rewrites every cell of 0 that is not in ``measured`` as
    ``into`` and declares ``into`` as the "no data" value, so that the measured cells of 0 are values. Only
    ever used on this tool's scratch copy of a bundle raster."""
    from osgeo import gdal

    gdal.UseExceptions()
    ds = gdal.Open(tif, gdal.GA_Update)
    band = ds.GetRasterBand(1)
    a = band.ReadAsArray()
    a[(a == 0) & ~measured] = into
    band.WriteArray(a)
    band.SetNoDataValue(float(into))
    band.FlushCache()
    ds = None


def zeros_kept_words(kept):
    """What a run says of the cells of 0 it kept as values: ``kept`` is [(raster name, cells), ...]."""
    if not kept:
        return None
    one = len(kept) == 1
    cells = sum(n for _name, n in kept)
    return ("In {} ({}), {} of 0 {} kept as {}. The bundle's file declares 0 as its \"no data\" value, which it is "
            "around the image; but at {} the class raster of the same fire holds a severity class, so {} "
            "that did not change between the two images and not {} without data. The {} -32768 as "
            "{} \"no data\" value in place of 0, and {} other cells of 0 are NoData as before.".format(
                "1 dNBR raster" if one else "{} dNBR rasters".format(n0(len(kept))),
                "; ".join(name for name, _n in kept[:6]) + (" ..." if len(kept) > 6 else ""),
                "1 cell" if cells == 1 else "{} cells".format(n0(cells)), "is" if cells == 1 else "are",
                "a value" if cells == 1 else "values",
                "that cell" if cells == 1 else "those cells",
                "it is a cell" if cells == 1 else "they are cells", "a cell" if cells == 1 else "cells",
                "copy declares" if one else "copies declare", "its" if one else "their",
                "its" if one else "their"))


def merge_fill(tif, values, into):
    """Rewrites the cells of a one-band GeoTIFF that hold any of ``values``
    as ``into``. Only ever used on this tool's scratch copy of a bundle
    raster: the bundle's own file is not touched."""
    import numpy as np
    from osgeo import gdal

    gdal.UseExceptions()
    ds = gdal.Open(tif, gdal.GA_Update)
    band = ds.GetRasterBand(1)
    a = band.ReadAsArray()
    hit = np.isin(a, list(values))
    if bool(hit.any()):
        a[hit] = into
        band.WriteArray(a)
        band.FlushCache()
    band = None
    ds = None


def stamp_raster(raster, program, fire_words, event, what, named_classes, older, source, today):
    """Title, summary, description and credits for one loaded raster, so
    that the raster says where it came from when it is found on its own.
    Never raises: metadata is a courtesy, not the result."""
    try:
        import arcpy

        info = B.PROGRAMS.get(program) or {}
        md = arcpy.metadata.Metadata(raster)
        md.title = os.path.basename(raster)
        md.tags = "{}, burn severity, fire severity, wildfire, data bundle, Wildlife and Forestry Tools".format(program)
        md.summary = ("{} of the {} (fire ID {}), loaded on {} by the Load Burn Severity Bundle tool from a data "
                      "bundle of the Burn Severity Portal.".format(what, fire_words, event, today))
        md.description = (
            "<p>" + G.html_text(
                "{}, for the {}. It is one of the rasters of the fire's data bundle{}, as {} made it: in the "
                "bundle's own projection, with the original cells. The bundle's file was {}.".format(
                    what, fire_words, ", which came in the portal's older form" if older else "",
                    info.get("name") or program, os.path.basename(source))) + "</p>"
            + ("<p>" + G.html_text(
                "The values are classes: the raster's attribute table names each class and gives its area in the "
                "Hectares and Acres fields and its share of the raster's assessed cells in Percent.") + "</p>"
               if named_classes else "")
            + "<p>These data are produced by the United States Government and cover the United States and its "
              "territories only.</p>"
            + "<p><b>Links to the sources:</b></p>" + G.html_list(
                (["The program: " + G.html_link(info["home"], "{} ({})".format(info["name"], program))]
                 if info else []) + ["The Burn Severity Portal: " + G.html_link(B.PORTAL)]))
        md.credits = ("{}Burn Severity Portal, U.S. Geological Survey and USDA Forest Service, {}. Loaded on "
                      "{}.".format("{} ({}), {}. ".format(info["name"], program, info["agency"]) if info else "",
                                   B.PORTAL, today))
        md.accessConstraints = "<p>Produced by agencies of the United States Government.</p>"
        md.save()
    except Exception:                                            # noqa: BLE001
        pass


def stamp_perimeters(fc, source, count, from_catalog, field_names, today, messages=None):
    """The same for the perimeters, with a description of every field.
    Never raises."""
    try:
        import arcpy
        import tool_metadata

        words = dict((f[0], f[5]) for f in B.FIELDS)
        words.update({
            "ignition_date": "The date the fire started, as the program records it (YYYY-MM-DD).",
            "pre_scene": "The identifier of the satellite image taken before the fire.",
            "post_scene": "The identifier of the satellite image taken after the fire.",
        })
        md = arcpy.metadata.Metadata(fc)
        md.title = os.path.basename(fc)
        md.tags = "burn severity, fire severity, wildfire, fire perimeter, data bundle, Wildlife and Forestry Tools"
        md.summary = "Created {} by the Load Burn Severity Bundle tool from {}: the {} of {}.".format(
            datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), source,
            "perimeter" if count == 1 else "perimeters", "1 fire" if count == 1 else "{} fires".format(n0(count)))
        md.description = (
            "<p>The perimeters of the fires of a Burn Severity Portal data bundle, one row for each fire, with "
            "what the bundle says of the fire: its name, dates and area, and for MTBS the dNBR thresholds the "
            "analyst chose. A number that the bundle's perimeter leaves empty is empty here, and so is a "
            "threshold of 9999 or 999, the programs' marks for no value.</p>"
            + ("<p>" + G.html_text(
                "{} of fires whose bundle came in the portal's older form, which holds no perimeter. {} taken "
                "from the fire catalog of the Burn Severity Portal on {}.".format(
                    "1 of the perimeters is" if from_catalog == 1
                    else "{} of the perimeters are".format(n0(from_catalog)),
                    "It was" if from_catalog == 1 else "They were", today)) + "</p>" if from_catalog else "")
            + "<p>These data are produced by the United States Government and cover the United States and its "
              "territories only.</p>"
            + "<p><b>Links to the sources:</b></p>" + G.html_list(
                ["The Burn Severity Portal: " + G.html_link(B.PORTAL)]))
        md.credits = "Burn Severity Portal, U.S. Geological Survey and USDA Forest Service, {}. Loaded on {}.".format(
            B.PORTAL, today)
        md.accessConstraints = "<p>Produced by agencies of the United States Government.</p>"
        md.save()
        tool_metadata.set_entity_and_fields(
            fc, entity="Fire perimeters of a Burn Severity Portal data bundle, one row per fire.",
            fields=[{"name": nm, "description": words[nm]} for nm in field_names if words.get(nm)],
            messages=messages)
    except Exception as e:                                       # noqa: BLE001
        if messages is not None:
            try:
                messages.addWarningMessage("Could not write the perimeters' metadata: {}".format(e))
            except Exception:                                    # noqa: BLE001
                pass


def run(source, out_workspace, **kwargs):
    """See ``_run``. Returns a dict: fires, perimeters, summary, rasters."""
    import arcpy

    try:
        auto = arcpy.env.autoCancelling
    except Exception:                                            # noqa: BLE001
        auto = None
    try:
        if auto is not None:
            arcpy.env.autoCancelling = False
        return _run(source, out_workspace, **kwargs)
    finally:
        if auto is not None:
            try:
                arcpy.env.autoCancelling = auto
            except Exception:                                    # noqa: BLE001
                pass


def _run(source, out_workspace, out_perimeters=None, out_summary=None, messages=None):
    import arcpy
    import clip_tools
    import mahalanobis as _mh
    import tool_metadata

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

    why = B.check_workspace(out_workspace)
    if why:
        raise BundleError(why.replace("for the classified rasters", "for the output"))
    ws = str(out_workspace).strip().replace("/", "\\").rstrip("\\")
    in_gdb = _mh.is_gdb_workspace(ws)
    home = os.path.dirname(ws) if in_gdb else ws
    if out_perimeters and not _mh.in_gdb_container(out_perimeters):
        raise BundleError("Put the output perimeters in a file geodatabase.")
    # A feature class inside a feature dataset takes the dataset's coordinate system, so the perimeters were
    # not in WGS 84 as the help says (independent review, 2026-12-25). The three tools that fetch refuse it
    # too, in these words.
    if out_perimeters and not _mh.is_gdb_workspace(os.path.dirname(
            str(out_perimeters).strip().replace("/", "\\").rstrip("\\"))):
        raise BundleError("Put the output perimeters directly in the geodatabase, not inside a feature dataset.")
    # (the summary's column names and its empty values do not fit a dBASE table; comma-separated text holds
    # them as a geodatabase table does: Jeff, 2 December 2026)
    if out_summary and not (_mh.in_gdb_container(out_summary) or _mh.is_csv_table(out_summary)):
        raise BundleError(SUMMARY_PLACE)

    step(1, "Reading the bundle...")
    folder, unpacked = unpack(source, home)
    if unpacked:
        say("Unpacked the zip file into {}.".format(folder))
    fires = find_fires(folder)
    dated = find_dated(folder, fires)
    older = find_older(folder, fires)
    unread = find_unread(folder, fires)

    def some_of(keys):
        """'The fire', 'All 3 fires' or '2 of the 5 fires'."""
        if len(keys) == len(fires):
            return "The fire" if len(fires) == 1 else "All {} fires".format(n0(len(fires)))
        return "{} of the {} fires".format(n0(len(keys)), n0(len(fires)))

    def unread_words():
        return "; ".join("{} ({})".format(rel, ", ".join("{} {}".format(n, e) for e, n in sorted(exts.items())))
                         for rel, exts in unread[:20]) + (
                             " and {} more".format(n0(len(unread) - 20)) if len(unread) > 20 else "")

    if not fires:
        raise BundleError("No burn severity bundle files that this tool reads were found in {}. A bundle's files "
                          "are named like mtbs_az3525811164320190721_10016328_20190705_20200707_dnbr.tif.{}".format(
                              folder, " The folder does hold files in another form: {}. The portal sends some "
                              "older assessments that way; add those files to a map yourself.".format(unread_words())
                              if unread else ""))
    say("The bundle holds {} {} that this tool reads.".format(
        n0(len(fires)), "fire" if len(fires) == 1 else "fires") if unread
        else "The bundle holds {} {}.".format(n0(len(fires)), "fire" if len(fires) == 1 else "fires"))
    if unread:
        warn("{} of the bundle {} NOT LOADED, because this tool found no raster or perimeter it can read there: "
             "{}. The files are in {}.".format(
                 "1 folder" if len(unread) == 1 else "{} folders".format(n0(len(unread))),
                 "was" if len(unread) == 1 else "were", unread_words(), folder))
    for key in sorted(k for k in fires if fires[k].get("twice")):
        kept, others = fires[key]["twice"]
        warn("{} fire {}{} is in this bundle {}, in folders that hold files of the same names. It was "
             "loaded from {}. The files in {} were NOT LOADED. To load that copy, run the tool on that folder "
             "alone, with another output place: in the same place its rasters would replace these.".format(
                 key[0], key[1], " (map ID {})".format(key[2]) if key[2] else "",
                 "twice" if len(others) == 1 else "{} times".format(len(others) + 1),
                 os.path.relpath(kept, folder), "; ".join(os.path.relpath(o, folder) for o in others)))
    passed = find_passed_over(folder, fires)
    masks = [p for p in passed if p.lower().endswith(MASK_FILE)]
    if masks:
        passed = [p for p in passed if p not in masks]
        say(mask_words(masks, folder))
    if passed:
        # (two causes, and the warning names both: a file of BAER's older form that cannot be opened is passed
        # over in find_older without a word of its own)
        warn("{} beside the files that were read {} NOT LOADED: {}{}. A file is passed over when its name is in "
             "none of the forms this tool knows, or when it cannot be opened. Add {} to a map yourself from "
             "{}.".format(
                 "1 raster or shapefile" if len(passed) == 1 else "{} rasters or shapefiles".format(n0(len(passed))),
                 "was" if len(passed) == 1 else "were",
                 "; ".join(passed[:12]), " and {} more".format(n0(len(passed) - 12)) if len(passed) > 12 else "",
                 "it" if len(passed) == 1 else "them", folder))
    if dated:
        # (Jeff's run of 26 December 2026: a RAVG bundle of this kind was taken for BAER's older form)
        say("{} came with files named in an earlier way, by the fire's ID and the dates of its two satellite "
            "images, as RAVG named the files of its earlier assessments. Such a bundle is read like any other: "
            "its own perimeter, its rasters under the names of their products, and its classes as the bundle's "
            "metadata text file lists them. Its files give no map ID, so that field of the perimeters is "
            "empty.".format(some_of(dated)))
    catalog = {}
    if older:
        # The words about BARC are true of BAER's older bundles only, and were said of any fire that came
        # here (a RAVG bundle, 26 December 2026): a fire of another program gets words of its own.
        baer = [k for k in older if k[0] == "BAER"]
        rest = [k for k in older if k[0] != "BAER"]
        if baer:
            say("{} came in the portal's older form: rasters in ERDAS Imagine (.img) format, some inside a "
                "tar archive, named differently for each fire. Such a bundle holds the first classification of "
                "the fire (BARC), its dNBR and the satellite images, and no soil burn severity raster and no "
                "perimeter. All of its rasters are loaded, under the names their files have, and the perimeter "
                "is taken from the fire catalog of the Burn Severity Portal.".format(some_of(baer)))
        if rest:
            say("{} ({}) came with files that are not named as the portal names a bundle's files. All of the "
                "rasters there are loaded, under the names their files have and without names for their "
                "classes, and the perimeter is taken from the fire catalog of the Burn Severity Portal.".format(
                    some_of(rest), ", ".join(sorted(set(k[0] for k in rest)))))
        step(3, "Asking the fire catalog for the perimeters of the older fires...")
        listed = {}                            # (program, fire ID) -> the assessments the catalog lists
        for program in sorted(set(k[0] for k in older)):
            try:
                for f in B.search(program, fire_ids=sorted(k[1] for k in older if k[0] == program)):
                    props = f.get("properties") or {}
                    ev = str(props.get("event_id") or "").upper()
                    catalog.setdefault((program, ev), f)
                    one = "{}, map ID {}".format(props.get("asmt_type") or "assessment not named", props.get("map_id"))
                    if one not in listed.setdefault((program, ev), []):
                        listed[(program, ev)].append(one)
            except BundleError as e:
                warn("The fire catalog could not be read ({}), so the fires in the older form have no perimeter "
                     "and no name here, and their continuous rasters are summarized over their whole rectangle "
                     "and not the burned area alone.".format(str(e).rstrip(".")))
                if getattr(e, "status", None) == 429:
                    # A catalog that says requests are limited is not asked for the next program's fires
                    # (the rule of the independent review, 2026-12-25: a server that has said no is not
                    # asked again in the run).
                    break
        lost = [k[1] for k in older if (k[0], k[1]) not in catalog]
        if lost and catalog:
            warn("The fire catalog has no {} fire with the ID {}, so {} no perimeter and no name here.".format(
                older[0][0], ", ".join(lost), "it has" if len(lost) == 1 else "they have"))
        # A fire the catalog lists more than once (Initial and Extended) got the perimeter of the first row
        # the catalog gave, and nothing said so (26 December 2026: the Prisoner Lake fire of 2012, whose two
        # assessments have perimeters of 5,526 and 3,641 acres).
        for (program, ev), rows_ in sorted(listed.items()):
            if len(rows_) > 1 and (program, ev, "") in older:
                warn("The fire catalog lists {} assessments of {} fire {} ({}), and the files of this bundle do "
                     "not say which of them they are. The perimeter and what is said of the fire here are those "
                     "of the first ({}).".format(n0(len(rows_)), program, ev, "; ".join(rows_), rows_[0]))

    scratch = arcpy.env.scratchFolder
    today = datetime.date.today().strftime("%Y-%m-%d")
    perims = []                       # (key, attributes dict, geometry)
    rows = []                         # the summary
    all_rasters = []
    by_fire = []                      # (fire ID, fire name, year, raster), for the map (B.rasters_by_fire)
    used = set()
    unnamed = []
    todo = sum(len(d["rasters"]) for d in fires.values()) or 1
    done = 0

    def facts_of(key):
        """(attributes, shape, name, year) of one fire of the bundle."""
        program, event, _map_id = key
        import wildlife_geom as _wg
        d = fires[key]
        attrs = {}
        shape = None
        if d["perimeter"]:
            names = [f.name for f in arcpy.ListFields(d["perimeter"])]
            with arcpy.da.SearchCursor(d["perimeter"], ["SHAPE@"] + [n for n in names if n.upper() not in ("FID", "SHAPE")]) as cur:
                for row in cur:
                    part = row[0]
                    shape = part if shape is None else _wg.union(shape, part)
                    attrs = dict(zip([n.upper() for n in names if n.upper() not in ("FID", "SHAPE")], row[1:]))
            for n in empty_numbers(d["perimeter"]):
                if n in attrs:
                    attrs[n] = None                        # empty in the bundle, not 0 (see empty_numbers)
        if d.get("dated"):
            attrs = dated_attributes(attrs, program, event, d)
        if d.get("older") and (program, event) in catalog:
            attrs, shape = catalog_perimeter(catalog[(program, event)], arcpy)
        fire_name = str(attrs.get("INCID_NAME") or event)
        ig = str(attrs.get("IG_DATE") or "")
        m = re.match(r"(\d{4})", ig) or re.search(r"(\d{4})\d{4}$", event)
        return attrs, shape, fire_name, int(m.group(1)) if m else None

    # What a raster is named (see burn_severity.choose_raster_name): program_name_year_product in the ordinary
    # case, and with the fire ID where that name could be taken for another fire's. Two FIRES of one name and
    # year both get their ID (before 2026-12-25 the second was numbered ..._2); two assessments of ONE fire
    # share its ID, and the later one's rasters carry its map ID.
    facts = dict((key, facts_of(key)) for key in sorted(fires))
    by_name = {}
    for key in sorted(fires):
        by_name.setdefault(B.raster_name(key[0], facts[key][2], facts[key][3], "x").lower(), set()).add(
            (key[0], str(key[1]).upper()))
    shared = set(k for ks in by_name.values() if len(ks) > 1 for k in ks)
    named_with_id = []
    still_open = []              # rasters of an earlier run, in a folder, that a program holds open
    zeros_kept = []              # (raster, cells) of the cells of 0 kept as values (measured_zeros)
    had = set()                       # (program, fire ID, product) already written in this run
    for key in sorted(fires):
        program, event, map_id = key
        d = fires[key]
        attrs, shape, fire_name, year = facts[key]
        row_map_id = map_id_of(key, attrs)                # the summary's map_id of every row of this fire
        say("{} {} {} ({}{}): {}.".format(
            program, fire_name, year or "", event,
            ", older form" if d.get("older")
            else ", {} assessment".format(d["assessment"]) if d.get("dated") and d.get("assessment") else "",
            ", ".join(sorted(d["rasters"])) or "no rasters"))
        if shape is not None:
            perims.append((key, attrs, shape, fire_name, year))
        for product in sorted(d["rasters"]):
            if cancelled():
                raise Cancelled()
            done += 1
            step(5 + 85.0 * done / todo, "Loading {} of {}: {} {}".format(n0(done), n0(todo), fire_name, product))
            src = d["rasters"][product]
            a, nodata, cell_m2, is_byte, np, bands = describe_raster(src)
            kind, classes, long_name = classify_product(product, a, nodata, is_byte, np)
            fire = (program, str(event).upper(), str(product).lower())
            name, why = B.choose_raster_name(ws, in_gdb, program, fire_name, year, product, event,
                                             (program, str(event).upper()) in shared, used,
                                             extra=map_id if fire in had else None)
            had.add(fire)
            final = os.path.join(ws, name if in_gdb else name + ".tif")
            if why:
                named_with_id.append((os.path.basename(final), why))
            if not in_gdb and os.path.isfile(final) and B.held_open(final):
                # The earlier run's raster stays exactly as it was, and the run goes on with the others,
                # as the fire tools do. Until 2026-12-26 the run stopped here, after three tries.
                still_open.append(os.path.basename(final))
                continue
            # (a raster of that name from an earlier run OF THE SAME FIRE is replaced by copy_raster_in, once the
            # scratch copy is whole, and not before: a bundle file that cannot be read then leaves the earlier
            # one alone. A raster of that name that is another fire's is never replaced: see above.)
            # A scratch copy gets its statistics and histogram here, and Copy Raster carries them into
            # the output: ArcGIS Pro never has to calculate them. The copy also declares the "no data"
            # value the cells really use, where the bundle's file does not.
            tmp = os.path.join(scratch, "bundle_{}_{}.tif".format(os.getpid(), done))
            for old in (tmp, tmp + ".aux.xml"):
                if os.path.exists(old):
                    os.remove(old)
            from osgeo import gdal
            gdal.Translate(tmp, src, creationOptions=["COMPRESS=LZW", "BIGTIFF=IF_SAFER"])
            if kind == "classified":
                # drop the bundle's color table: with it ArcGIS Pro draws Colormap symbology and lists
                # some 250 black boxes without names; the colors go into the attribute table instead
                B.drop_color_table(tmp)
            # what the cells really use for "nothing here" (see fill_values): the copy declares the first
            # of those values, and where the cells use more than one the others are rewritten as the first
            fix = None
            fills = fill_values(kind, classes, a, nodata, np)
            # a dNBR of 0 that MTBS's own class raster shows to be a measurement stays a value (measured_zeros):
            # told from the bundle's own cells, before any other fill value is rewritten as 0
            measured = None
            if (bands == 1 and kind == "continuous" and fills and fills[0] == 0 and a.dtype.kind == "i"
                    and a.dtype.itemsize >= 2):
                measured = measured_zeros(d["rasters"], product, src, a, np)
                if measured is not None and not bool(measured.any()):
                    measured = None
            if len(fills) > 1 and bands == 1:          # (an image of several bands is copied as it is)
                merge_fill(tmp, fills[1:], fills[0])
                a = a.copy()
                a[np.isin(a, fills[1:])] = fills[0]
            if measured is not None:
                keep_measured_zeros(tmp, measured)
                a = a.copy()
                a[(a == 0) & ~measured] = ZERO_FILL
                fills = [ZERO_FILL]
                zeros_kept.append((os.path.basename(final), int(measured.sum())))
            if fills and fills[0] != nodata:
                fix = fills[0]
            write_stats = B.write_statistics(tmp, also_nodata=fix)
            if fix is not None:
                nodata = fix
            if kind == "classified" and classes:
                B.write_class_table(tmp, classes, cell_m2=cell_m2)   # Copy Raster carries the table along
            try:
                B.copy_raster_in(tmp, final)
            finally:
                for old in (tmp, tmp + ".aux.xml"):
                    try:
                        os.remove(old)
                    except OSError:
                        pass
            all_rasters.append(final)
            by_fire.append((event, fire_name, year, final))
            stamp_raster(final, program,
                         "{} fire{}".format(fire_name, " of {}".format(year) if year else ""), event,
                         "Satellite image of {} bands ({})".format(bands, product) if bands > 1 else long_name,
                         kind == "classified" and bool(classes), bool(d.get("older")), src, today)
            if bands > 1:
                continue                   # a satellite image of several bands: copied, and not summarized
            valid = a != nodata if nodata is not None else np.ones(a.shape, bool)
            if kind == "continuous":
                # some bundles declare one "no data" value and hold another
                valid &= (a > -32768) if a.dtype.kind in "iu" else (a > -1e30)
            if kind == "classified":
                valid &= a > 0
                if d.get("older") and shape is not None:
                    # an older classified raster (BARC) covers the rectangle around the fire, with the land
                    # outside in its lowest class: count the cells inside the perimeter only
                    inside = _inside(src, shape, np)
                    if inside is not None and bool((valid & inside).any()):
                        valid &= inside
                values, counts = np.unique(a[valid], return_counts=True)
                names_of = dict((int(c["value"]), c["name"]) for c in (classes or []))
                masks = set(int(c["value"]) for c in (classes or []) if c.get("mask"))
                # the percentages are of the cells the program assessed: cells outside the fire, cells
                # without data and the program's mask classes are not in the total
                total = float(sum(n for v, n in zip(values.tolist(), counts.tolist()) if int(v) not in masks)) or 1.0
                for v, n in zip(values.tolist(), counts.tolist()):
                    area = n * cell_m2 if cell_m2 else None
                    rows.append([program, fire_name, event, year, product, kind, int(v),
                                 names_of.get(int(v), "(no name known for value {})".format(int(v))), int(n),
                                 area / 10000.0 if area else None, area / ACRE_M2 if area else None,
                                 None if int(v) in masks else 100.0 * n / total,
                                 None, None, None, None, None, final, row_map_id])
                if classes:
                    B.name_classes(final, classes, messages, cell_m2=cell_m2)
                else:
                    unnamed.append(os.path.basename(final))
            else:
                vals = a[valid].astype("float64")
                # the continuous rasters cover the rectangle around the fire: summarize the burned area only
                if shape is not None and vals.size:
                    inside = _inside(src, shape, np)
                    if inside is not None:
                        vals = a[valid & inside].astype("float64")
                if vals.size:
                    area = vals.size * cell_m2 if cell_m2 else None
                    rows.append([program, fire_name, event, year, product, kind, None, None, int(vals.size),
                                 area / 10000.0 if area else None, area / ACRE_M2 if area else None, None,
                                 float(vals.mean()), float(vals.std()), float(vals.min()),
                                 float(np.median(vals)), float(vals.max()), final, row_map_id])
    say("Copied {} {} into {}, each in its fire's own projection with its true cells.".format(
        n0(len(all_rasters)), "raster" if len(all_rasters) == 1 else "rasters", ws))
    programs = sorted(set(k[0] for k in fires))
    id_words = B.named_with_id_words(named_with_id, programs[0] if len(programs) == 1 else "program")
    if id_words:
        say(id_words)
    if zeros_kept_words(zeros_kept):
        say(zeros_kept_words(zeros_kept))
    if still_open:
        warn("{} of an earlier run could not be replaced, most likely because {} open in ArcGIS Pro or in "
             "another program: {}{}. {} left exactly as {}, and {} not in this run's summary. To replace {}, "
             "remove {} from the map (or close the other program) and run the tool again.".format(
                 "1 raster" if len(still_open) == 1 else "{} rasters".format(n0(len(still_open))),
                 "it is" if len(still_open) == 1 else "they are",
                 "; ".join(still_open[:12]),
                 " and {} more".format(n0(len(still_open) - 12)) if len(still_open) > 12 else "",
                 "It was" if len(still_open) == 1 else "They were",
                 "it was" if len(still_open) == 1 else "they were",
                 "is" if len(still_open) == 1 else "are",
                 "it" if len(still_open) == 1 else "them",
                 "it" if len(still_open) == 1 else "them"))
    if unnamed:
        warn("{} classified {} of a kind this tool does not know, so {} attribute table has values without "
             "names: {}.".format(n0(len(unnamed)), "raster is" if len(unnamed) == 1 else "rasters are",
                                 "its" if len(unnamed) == 1 else "their", "; ".join(unnamed)))

    # ---- perimeters -------------------------------------------------------
    step(92, "Writing the perimeters...")
    if out_perimeters and perims:
        gdb, fc_name = os.path.split(out_perimeters)
        if arcpy.Exists(out_perimeters):
            arcpy.management.Delete(out_perimeters)
        wgs = arcpy.SpatialReference(4326)
        arcpy.management.CreateFeatureclass(gdb, fc_name, "POLYGON", spatial_reference=_mh.clean_sr(wgs))
        spec = [("program", "TEXT", 20, "MAP_PROG"), ("fire_name", "TEXT", 120, "INCID_NAME"),
                ("fire_id", "TEXT", 40, "EVENT_ID"), ("fire_year", "LONG", None, None),
                ("ignition_date", "TEXT", 20, "IG_DATE"), ("fire_type", "TEXT", 40, "INCID_TYPE"),
                ("assessment", "TEXT", 40, "ASMNT_TYPE"), ("acres", "DOUBLE", None, "BURNBNDAC"),
                ("dnbr_offset", "LONG", None, "DNBR_OFFST"), ("dnbr_stddev", "LONG", None, "DNBR_STDDV"),
                ("greenness_t", "LONG", None, "INCGREEN_T"), ("low_t", "LONG", None, "LOW_T"),
                ("moderate_t", "LONG", None, "MOD_T"), ("high_t", "LONG", None, "HIGH_T"),
                ("pre_scene", "TEXT", 40, "PRE_ID"), ("post_scene", "TEXT", 40, "POST_ID"),
                ("comment", "TEXT", 2000, "COMMENT"), ("map_id", "LONG", None, "MAP_ID")]
        # all the fields in ONE call: Add Field once for each of them is slow inside ArcGIS Pro
        arcpy.management.AddFields(out_perimeters, [[nm, kind, None, length if kind == "TEXT" else None]
                                                    for nm, kind, length, _src in spec])
        was_cut = {}
        with arcpy.da.InsertCursor(out_perimeters, ["SHAPE@"] + [s[0] for s in spec]) as cur:
            for key, attrs, shape, fire_name, year in perims:
                # across datums only through the suite's helper: a bare projectAs applies no datum
                # transformation, which puts a NAD 27 perimeter 100 to 200 meters off
                row = [clip_tools.project_geometry(shape, wgs)]
                for nm, kind, length, srcf in spec:
                    v = year if nm == "fire_year" else attrs.get(srcf)
                    if nm == "program" and not v:
                        v = key[0]
                    # (a shapefile gives an empty text field back as one space)
                    if v is None or (isinstance(v, str) and v.strip() in ("", "None", "NULL")):
                        v = None
                    elif kind == "TEXT":
                        # (by the UTF-16 units a geodatabase counts, not by characters)
                        v, cut_ = G.fit_text(str(v), length)
                        if cut_:
                            was_cut.setdefault(nm, [0, length])[0] += 1
                        day = re.match(r"\d{4}-\d{2}-\d{2}", v) if nm == "ignition_date" else None
                        if day:
                            v = day.group(0)       # a shapefile gives the date with a time, the catalog with a Z
                    else:
                        try:
                            v = float(v) if kind == "DOUBLE" else int(float(v))
                        except (TypeError, ValueError):
                            v = None
                        # the programs' marks for "no value" in a threshold: 9999 and, in some, 999
                        if v is not None and kind == "LONG" and nm.endswith("_t") and (abs(v) >= 9999 or abs(v) == 999):
                            v = None
                    row.append(v)
                cur.insertRow(row)
        say("Wrote {} {} to {}.".format(n0(len(perims)), "perimeter" if len(perims) == 1 else "perimeters",
                                        out_perimeters))
        if B.cut_note(was_cut):
            warn(B.cut_note(was_cut))
        stamp_perimeters(out_perimeters, source, len(perims),
                         sum(1 for k, _a, _s, _n, _y in perims if fires[k].get("older")),
                         [s[0] for s in spec], today, messages)
    elif out_perimeters:
        warn("The bundle holds no perimeter shapefile, so no perimeters were written.")

    # ---- the summary ------------------------------------------------------
    if out_summary:
        # a .csv in a folder is built in memory and written when its rows are in
        target = _mh.TableTarget(out_summary)
        build = target.build
        gdb, t_name = os.path.split(build)
        if arcpy.Exists(build):
            arcpy.management.Delete(build)
        arcpy.management.CreateTable(gdb, t_name)
        try:
            arcpy.management.AddFields(build, [[nm, kind, alias, length if kind == "TEXT" else None]
                                               for nm, alias, kind, length, _d in SUMMARY_FIELDS])
            cut_paths = 0
            names_ = [f[0] for f in SUMMARY_FIELDS]
            at_path = names_.index("raster")
            with arcpy.da.InsertCursor(build, names_) as cur:
                for row in rows:
                    row = list(row)
                    row[at_path], was_cut = G.fit_text(str(row[at_path]), 255)
                    cut_paths += 1 if was_cut else 0
                    cur.insertRow(row)
        except Exception:
            target.discard()
            raise
        # The fire's identifier, and with it the map ID of the assessment, is what a join or a relate to the
        # perimeters goes by, so those columns get attribute indexes (none in a .csv or in the memory workspace).
        indexed = _mh.index_columns(build, ["fire_id", "map_id"])
        out_summary = target.finish(messages)
        t_name = os.path.basename(out_summary)
        say("Wrote the summary of {} to {}: the area in each class of each classified raster, and the mean, "
            "standard deviation and range of each continuous raster inside the burned area. Areas are from "
            "the rasters' true cells.".format("the fire" if len(fires) == 1 else "the {} fires".format(n0(len(fires))),
                                              out_summary))
        if _mh.index_sentence(indexed):
            say(_mh.index_sentence(indexed))
        if cut_paths:
            # (cut without a word until 2026-12-26)
            warn("{} of the summary {} a raster path longer than the 255 characters its \"raster\" column holds, "
                 "and the path was cut there. The rasters themselves are whole.".format(
                     "1 row" if cut_paths == 1 else "{} rows".format(n0(cut_paths)),
                     "has" if cut_paths == 1 else "have"))
        try:
            md = arcpy.metadata.Metadata(out_summary)
            md.title = t_name
            md.summary = "Created {} by the Load Burn Severity Bundle tool from {}.".format(
                datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), source)
            md.description = ("<p>A summary of the rasters of a Burn Severity Portal data bundle, one row for "
                              "each class of each classified raster and one row for each continuous raster. "
                              "The programs are of the United States Government and map the United States and "
                              "its territories only.</p>")
            md.credits = "Burn Severity Portal, U.S. Geological Survey and USDA Forest Service, " + B.PORTAL
            md.save()
            tool_metadata.set_entity_and_fields(
                out_summary, entity="Burn severity summary.",
                fields=[{"name": f[0], "description": f[4]} for f in SUMMARY_FIELDS], messages=messages)
        except Exception:                                        # noqa: BLE001
            pass
    step(100, "Done: {} fires, {} rasters.".format(n0(len(fires)), n0(len(all_rasters))))
    return {"fires": len(fires), "perimeters": out_perimeters if perims else "", "summary": out_summary or "",
            "rasters": all_rasters, "rows": rows, "groups": B.rasters_by_fire(by_fire)}


def _inside(raster, shape, np):
    """Which cells of a raster have their center inside a polygon
    (an arcpy geometry in any coordinate system), or None."""
    try:
        from osgeo import gdal, ogr, osr

        ds = gdal.Open(raster)
        sr = ds.GetSpatialRef()
        import arcpy
        import clip_tools

        try:
            # with the datum transformation: some older rasters are in NAD 27, and their perimeters,
            # from the fire catalog, are in WGS 84
            g = clip_tools.project_geometry(shape, arcpy.SpatialReference(text=sr.ExportToWkt()))
            geom = ogr.CreateGeometryFromWkb(bytes(g.WKB))
            if geom is None or geom.IsEmpty():
                raise ValueError("empty")
        except Exception:                                        # noqa: BLE001
            # ArcGIS does not take the coordinate system of some older rasters (ERDAS Imagine files
            # in Albers) as text: let GDAL project the perimeter, which is only a mask here
            wgs = osr.SpatialReference()
            wgs.ImportFromEPSG(4326)
            wgs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
            to = osr.SpatialReference(sr.ExportToWkt())
            to.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
            geom = ogr.CreateGeometryFromWkb(bytes(
                clip_tools.project_geometry(shape, arcpy.SpatialReference(4326)).WKB))
            geom.Transform(osr.CoordinateTransformation(wgs, to))
        mem = ogr.GetDriverByName("MEM").CreateDataSource("m")
        lyr = mem.CreateLayer("p", sr, geom.GetGeometryType())
        feat = ogr.Feature(lyr.GetLayerDefn())
        feat.SetGeometry(geom)
        lyr.CreateFeature(feat)
        mask = gdal.GetDriverByName("MEM").Create("", ds.RasterXSize, ds.RasterYSize, 1, gdal.GDT_Byte)
        mask.SetGeoTransform(ds.GetGeoTransform())
        mask.SetProjection(sr.ExportToWkt())
        gdal.RasterizeLayer(mask, [1], lyr, burn_values=[1])
        return mask.GetRasterBand(1).ReadAsArray() == 1
    except Exception:                                            # noqa: BLE001
        return None
