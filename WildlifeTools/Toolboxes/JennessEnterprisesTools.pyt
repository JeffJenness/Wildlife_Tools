# -*- coding: utf-8 -*-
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

"""Jenness Enterprises Tools Python toolbox.

A single ArcGIS Pro toolbox that holds the Jenness Enterprises geoprocessing
tools (usable in ModelBuilder and the GP pane). Tools are grouped into
sub-toolboxes (toolsets) via each tool's ``category`` -- e.g. the
"Wildlife and Forestry Tools" sub-toolbox, which pairs with the WildlifeTools add-in. The
add-in's ribbon buttons invoke these tools so the analysis logic lives in one
place. Add further tools/categories here as more sub-toolboxes are needed.
"""

import itertools
import math
import os
import sys
import importlib

import arcpy

# Make the helper modules next to this .pyt importable.
_HERE = os.path.dirname(__file__)
_PYT_PATH = os.path.abspath(__file__)   # this .pyt's own path (for the scripting hint)

# Online help page of every tool (relative to _HELP_ROOT); printed in the
# run messages by _scripting_hint and kept in step with the sidecars.
_HELP_ROOT = "https://www.jennessent.com/"
_HELP_PAGES = {
    "AccuracySampleSize": "ecological-analysis/estimate-sample-size.html",
    "AdaptiveVoronoiPolygons": "geometric-tools/adaptive-voronoi-polygons.html",
    "ArcChordRatio": "topographic-analysis/arc-chord-ratio.html",
    "AspectFocalStatistics": "topographic-analysis/aspect-focal-statistics.html",
    "AspectTransformation": "topographic-analysis/aspect-transformation.html",
    "AspectZonalStatisticsAsTable": "topographic-analysis/aspect-zonal-statistics-as-table.html",
    "BlurredHillshade": "cartography/blurred-hillshade.html",
    "BottleneckAnalysis": "corridor-designer-tools/bottleneck-analysis.html",
    "CenterlineAndWidth": "geometric-tools/centerline-and-width.html",
    "ClassificationAccuracy": "ecological-analysis/classification-accuracy.html",
    "ClipDataToAnalysisArea": "corridor-designer-tools/clip-data-to-analysis-area.html",
    "CombineHabitatFactors": "corridor-designer-tools/combine-habitat-factors.html",
    "CompareAccuracyAnalyses": "ecological-analysis/compare-accuracy-analyses.html",
    "ConcaveHull": "geometric-tools/concave-hull.html",
    "ConvertFieldUnits": "data-tools/convert-field-units.html",
    "AddRandomNumbers": "data-tools/add-random-numbers.html",
    "CreateArrayAlongAxes": "geometric-tools/create-array-along-axes.html",
    "FusePlotsAndField": "geometric-tools/fuse-plots-and-field.html",
    "PlotDesigner": "geometric-tools/plot-designer.html",
    "CriticalHabitatFeature": "corridor-designer-tools/critical-habitat-feature.html",
    "CumulativeSurface": "corridor-designer-tools/cumulative-surface.html",
    "DiversityIndices": "corridor-designer-tools/diversity-indices.html",
    "EnhancedHillshade": "cartography/enhanced-hillshade.html",
    "EstimatedShortestPath": "geometric-tools/estimated-shortest-path.html",
    "ExtractAspectValuesToPoints": "topographic-analysis/extract-aspect-values-to-points.html",
    "ExtractSlopeValuesToPoints": "topographic-analysis/extract-slope-values-to-points.html",
    "FillCorridorHoles": "corridor-designer-tools/fill-corridor-holes.html",
    "FindRasterExtremeValues": "topographic-analysis/find-raster-extreme-values.html",
    "FractalDimension": "topographic-analysis/fractal-dimension.html",
    "GeneralRasterClassification": "topographic-analysis/general-raster-classification.html",
    "HabitatPatches": "corridor-designer-tools/create-habitat-patches.html",
    "HabitatSuitabilityModel": "corridor-designer-tools/create-habitat-suitability-model.html",
    "IdentifyTerminiPolygons": "corridor-designer-tools/identify-termini-polygons.html",
    "InvertRaster": "corridor-designer-tools/invert-raster.html",
    "KernelDensityContours": "home-range/kd-probability-contours.html",
    "KernelDensityGenerate": "home-range/kernel-density-enhanced.html",
    "KernelDensityProportion": "home-range/kd-to-proportion-surface.html",
    "LSRIOnContourPolylines": "topographic-analysis/lsri-on-contours.html",
    "LSRIOnDEM": "topographic-analysis/lsri-on-dem.html",
    "LandFacetDensity": "corridor-designer-tools/land-facet-density.html",
    "LandFacetMahalanobis": "corridor-designer-tools/land-facet-mahalanobis.html",
    "LandformClassification": "topographic-analysis/landform-classification.html",
    "LeastCostCorridor": "corridor-designer-tools/least-cost-corridor.html",
    "LoCoHAdaptive": "home-range/locoh-adaptive.html",
    "LoCoHFixedSphere": "home-range/locoh-fixed-sphere.html",
    "LoCoHStandard": "home-range/locoh-standard.html",
    "LongestLineFetch": "geometric-tools/longest-line-fetch.html",
    "MDOWHillshade": "cartography/mdow-hillshade.html",
    "MahalanobisChiSquare": "home-range/mahalanobis-chi-square-transform.html",
    "MahalanobisCovariance": "home-range/calculate-statistical-matrices.html",
    "MahalanobisPoints": "home-range/mahalanobis-distance-at-points.html",
    "MahalanobisRaster": "home-range/mahalanobis-distance-raster.html",
    "MaximumInscribedGeometry": "geometric-tools/maximum-inscribed-geometry.html",
    "MovebankAnimalTracks": "data-tools/movebank-animal-tracks.html",
    "INaturalistObservations": "data-tools/inaturalist-observations.html",
    "MTBSBurnSeverity": "data-tools/mtbs-burn-severity.html",
    "RAVGBurnSeverity": "data-tools/ravg-burn-severity.html",
    "BAERBurnSeverity": "data-tools/baer-burn-severity.html",
    "LoadBurnSeverityBundle": "data-tools/load-burn-severity-bundle.html",
    "PRISMClimateData": "data-tools/prism-climate-data.html",
    "MultiSunHillshade": "cartography/multi-sun-hillshade.html",
    "NormalizeExistingHSM": "corridor-designer-tools/normalize-existing-hsm.html",
    "PatchAnalysis": "corridor-designer-tools/patch-analysis.html",
    "RadiatingLines": "geometric-tools/radiating-lines-and-points.html",
    "RandomPointGenerator": "geometric-tools/random-point-generator.html",
    "RandomSampleArrayGenerator": "geometric-tools/random-sample-array-generator.html",
    "ReclassifyFeaturesInHSM": "corridor-designer-tools/reclassify-features-in-hsm.html",
    "RepeatingShapes": "geometric-tools/repeating-shapes.html",
    "SelectRandomRecords": "data-tools/select-random-records.html",
    "ShadowPolygons": "cartography/create-shadow-polygons.html",
    "SimpleHypsometricShading": "cartography/simple-hypsometric-shading.html",
    "SimpleTPI": "topographic-analysis/topographic-position-index.html",
    "SlopePositionClassification": "topographic-analysis/slope-position-classification.html",
    "SlopeZonalStatisticsAsTable": "topographic-analysis/slope-zonal-statistics-as-table.html",
    "GBIFSpeciesOccurrences": "data-tools/gbif-species-occurrences.html",
    "SpatiallyBalancedSample": "geometric-tools/spatially-balanced-sample.html",
    "SplitLinesIntoSegments": "topographic-analysis/split-lines-into-topography-segments.html",
    "SurfaceAreaRatio": "topographic-analysis/surface-area-and-ratio.html",
    "TRI": "topographic-analysis/terrain-ruggedness-index.html",
    "TopographicWetnessIndex": "topographic-analysis/topographic-wetness-index.html",
    "TopographyAlongLines": "topographic-analysis/topography-along-lines.html",
    "UnionCorridors": "corridor-designer-tools/union-corridors.html",
    "VRM": "topographic-analysis/vector-ruggedness-measure.html",
    "VoronoiPolygons": "geometric-tools/voronoi-polygons.html",
    "WeightedSummaryStatistics": "corridor-designer-tools/weighted-summary-statistics.html",
}
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)


def _extent_arg(param):
    """The extent argument to pass an engine: prefer the runtime value,
    but when it arrives without its spatial reference (the extent
    control's Current Display Extent button does this -- the WKT lives
    only in the parameter text; 2026-09-02) rebuild the extent, WKT and
    all, from the text via voronoi_tools.parse_extent."""
    v = param.value
    if isinstance(v, arcpy.Extent) and v.spatialReference is not None:
        return v
    return voronoi_tools.parse_extent(param.valueAsText) or v \
        or param.valueAsText


def _scripting_hint(messages, tool_name):
    """Print the exact lines needed to run this tool from a script or the Python
    window. An add-in Python toolbox is not on arcpy's path automatically, and
    Pro's 'Copy Python Command' may reference the active project toolbox rather
    than this add-in -- so the user needs this .pyt's real path (below)."""
    if messages is None:
        return
    try:
        page = _HELP_PAGES.get(tool_name)
        if page:
            messages.addMessage("View online help files: " + _HELP_ROOT + page)
        messages.addMessage(
            "To run this tool from a script or the Python window, import this "
            "toolbox first (if you used 'Copy Python Command', replace its "
            "first line with the ImportToolbox line below):\n"
            "    import arcpy\n"
            "    arcpy.ImportToolbox(r\"{}\")\n"
            "    arcpy.jenness.{}(...)".format(_PYT_PATH, tool_name))
    except Exception:
        pass

import locoh          # noqa: E402
import mahalanobis    # noqa: E402
import kernel_density # noqa: E402
import cartography_tools  # noqa: E402
import topographic_tools  # noqa: E402
import hillshade      # noqa: E402
import aspect_tools    # noqa: E402
import lsri           # noqa: E402
import tpi_tools      # noqa: E402
import classification_store  # noqa: E402
import line_surface_tools  # noqa: E402
import diversity_tools  # noqa: E402
import land_facet_density  # noqa: E402
import land_facet_linkage  # noqa: E402
import land_facet_mahalanobis  # noqa: E402
import invert_raster  # noqa: E402
import land_facet_termini  # noqa: E402
import least_cost_corridor  # noqa: E402
import fill_corridor_holes  # noqa: E402
import union_corridors  # noqa: E402
import hsm_tools       # noqa: E402
import clip_tools      # noqa: E402
import patch_analysis  # noqa: E402
import bottleneck_analysis  # noqa: E402
import cumulative_surface  # noqa: E402
import voronoi_tools  # noqa: E402
import adaptive_voronoi  # noqa: E402
import repeating_shapes  # noqa: E402
import random_points  # noqa: E402
import random_arrays  # noqa: E402
import grts_core  # noqa: E402
import grts_sampling  # noqa: E402
import route_core  # noqa: E402
import route_survey  # noqa: E402
import centerline_width  # noqa: E402
import longest_line  # noqa: E402
import radiating_lines  # noqa: E402
import inscribed_geometry  # noqa: E402
import concave_hull  # noqa: E402
import accuracy_assessment  # noqa: E402
import select_random  # noqa: E402
import unit_converter  # noqa: E402
import crop_plots  # noqa: E402
import weighted_stats  # noqa: E402
import raster_extremes  # noqa: E402
import gbif_occurrences  # noqa: E402
import movebank_tracks  # noqa: E402
import inaturalist_observations  # noqa: E402
import burn_severity  # noqa: E402
import burn_severity_bundle  # noqa: E402
import prism_climate  # noqa: E402
import tool_metadata  # noqa: E402
import error_report   # noqa: E402

import re


def _legalize(name):
    """Fallback name sanitizer if arcpy.ValidateTableName is unavailable."""
    legal = re.sub(r"\W", "_", name)
    if legal and legal[0].isdigit():
        legal = "_" + legal
    return legal or "LoCoH"


def _unique_name(base, ws):
    """First free dataset name in ``ws``: ``base``, then ``base_2``, ``base_3``, ...

    Matches the requested convention (no "_1"; the first duplicate becomes "_2"),
    unlike arcpy.CreateUniqueName which appends "0".
    """
    def taken(name):
        try:
            return bool(ws) and arcpy.Exists(os.path.join(ws, name))
        except Exception:
            return False
    name = base
    if taken(base):
        i = 2
        while taken("{}_{}".format(base, i)):
            i += 1
        name = "{}_{}".format(base, i)
    return os.path.join(ws, name) if ws else name


def _confirm(text, caption="Wildlife and Forestry Tools"):
    """Show a Yes/No confirmation dialog; return True if the user confirms.

    Uses the native Windows dialog. If no UI is available (e.g. a headless script),
    returns True so batch runs are not blocked.
    """
    try:
        import ctypes
        MB_YESNO = 0x4
        MB_ICONQUESTION = 0x20
        MB_SETFOREGROUND = 0x10000
        MB_TOPMOST = 0x40000
        IDYES = 6
        flags = MB_YESNO | MB_ICONQUESTION | MB_SETFOREGROUND | MB_TOPMOST
        return ctypes.windll.user32.MessageBoxW(0, text, caption, flags) == IDYES
    except Exception:
        return True


def _resolve_length(in_value, p_len, messages):
    """GPLinearUnit -> (meters, meters_per_unit, unit_name).

    If the unit is 'Unknown' (or unrecognized), fall back to the dataset coordinate
    system's linear unit and ask the user to confirm; if they decline, the run is
    cancelled (returns to the tool pane). Shared by the Adaptive and Fixed-Sphere tools.
    """
    parts = (p_len.valueAsText or "").strip().split()
    value = float(parts[0])
    unit = parts[1] if len(parts) > 1 else "Unknown"
    if unit and unit.lower() != "unknown":
        try:
            factor = arcpy.LinearUnitConversionFactor(unit, "Meters")   # meters per unit
            return value * factor, factor, unit
        except Exception:
            pass   # unrecognized -> resolve from the dataset below

    try:
        sr = arcpy.Describe(in_value).spatialReference
    except Exception:
        sr = None
    if sr is not None and sr.type == "Projected":
        resolved_unit = sr.linearUnitName or "Meters"
        factor = float(sr.metersPerUnit)
        prompt = ("The unit is 'Unknown'. It will be interpreted as the dataset's "
                  "linear unit: {}.\n\nContinue?".format(resolved_unit))
    else:
        resolved_unit, factor = "Meters", 1.0
        prompt = ("The unit is 'Unknown'. The dataset uses a geographic coordinate "
                  "system (no linear unit), so the value will be interpreted as "
                  "meters.\n\nContinue?")

    if not _confirm(prompt):
        raise arcpy.ExecuteError(
            "Run cancelled: please choose a unit and run the tool again.")
    if messages is not None:
        messages.addMessage("Unknown unit interpreted as {}.".format(resolved_unit))
    return value * factor, factor, resolved_unit


# ---------------------------------------------------------------------------
# Points at the same location (the three LoCoH tools)
# ---------------------------------------------------------------------------
DUP_LEAVE = "Leave them where they are"
DUP_OFFSET = "Offset each repeated point by a small random distance"


def _duplicates_params():
    """The two parameters on points at the same location, which every LoCoH
    tool has LAST (after the parameters it had before, so that a script which
    gives its arguments in order keeps working). The choice to offset is what
    the adehabitat package for R does with duplicated points (Calenge 2006);
    see locoh.offset_repeated_points. With that choice the points of any hull
    that still comes out as a line are offset too (locoh.offset_points_in_a_line),
    which adehabitat does not do but which serves the same purpose."""
    duplicates = arcpy.Parameter(
        displayName="Points at the same location (optional)",
        name="duplicates",
        datatype="GPString",
        parameterType="Optional",
        direction="Input")
    duplicates.filter.type = "ValueList"
    duplicates.filter.list = [DUP_LEAVE, DUP_OFFSET]
    duplicates.value = DUP_LEAVE

    offset_distance = arcpy.Parameter(
        displayName="Greatest offset distance (optional)",
        name="offset_distance",
        datatype="GPLinearUnit",
        parameterType="Optional",
        direction="Input")
    offset_distance.value = "1 Meters"
    offset_distance.enabled = False
    return duplicates, offset_distance


def _duplicates_update(p_dup, p_dist):
    """The distance box is only for the choice to offset."""
    p_dist.enabled = (p_dup.valueAsText == DUP_OFFSET)


def _duplicates_messages(p_dup, p_dist):
    if p_dup.valueAsText != DUP_OFFSET:
        return
    text = p_dist.valueAsText
    if not text:
        p_dist.setErrorMessage(
            "Enter the greatest distance (with units) that a repeated point may be moved.")
        return
    try:
        if float(str(text).split()[0]) <= 0:
            p_dist.setErrorMessage("The distance must be greater than zero.")
    except Exception:
        pass


def _duplicates_args(in_features, p_dup, p_dist, messages):
    """What the locoh run functions are told of the choice: the offset in
    meters and its words for the messages and the metadata, or neither."""
    if p_dup.valueAsText != DUP_OFFSET:
        return {"offset_m": None, "offset_text": None}
    if not p_dist.valueAsText:
        raise arcpy.ExecuteError(
            "Enter the greatest distance (with units) that a repeated point may be moved.")
    meters, factor, unit = _resolve_length(in_features, p_dist, messages)
    if not meters > 0:
        raise arcpy.ExecuteError("The greatest offset distance must be greater than zero.")
    return {"offset_m": meters, "offset_text": "{:g} {}".format(meters / factor, unit)}


def _tool_defaults_path():
    """The per-project JSON where Jenness tools remember last-used choices
    (stored beside the .aprx). None when no project is open (standalone runs)."""
    try:
        aprx = arcpy.mp.ArcGISProject("CURRENT")
        p = aprx.filePath
        if p:
            return os.path.splitext(p)[0] + ".jenness_tool_defaults.json"
    except Exception:
        pass
    return None


def _load_tool_defaults(tool_name):
    """Last-used parameter values saved for ``tool_name`` in this project."""
    path = _tool_defaults_path()
    if not path or not os.path.isfile(path):
        return {}
    try:
        import json
        with open(path) as f:
            return json.load(f).get(tool_name, {}) or {}
    except Exception:
        return {}


def _save_tool_defaults(tool_name, values):
    """Persist ``values`` (a plain dict) for ``tool_name`` with the project."""
    path = _tool_defaults_path()
    if not path:
        return
    try:
        import json
        data = {}
        if os.path.isfile(path):
            try:
                with open(path) as f:
                    data = json.load(f) or {}
            except Exception:
                data = {}
        data[tool_name] = values
        with open(path, "w") as f:
            json.dump(data, f, indent=2)
    except Exception:
        pass


_DETREND_CATEGORY = "Local detrending (Dilts et al. 2023)"


def _detrend_params():
    """The three shared 'local detrending' (Dilts et al. 2023) parameters used
    by the Surface Area, VRM, and ACR tools: an on/off toggle plus a smoothing
    radius and its units. Subtracting a circular neighborhood mean before the
    index is computed removes the smooth underlying topography so the metric
    measures fine-scale surface roughness (the '...L' local variants). A radius
    of 1.5 cells (the default) is exactly the 3x3 mean Dilts used."""
    detrend = arcpy.Parameter(
        displayName="Remove smooth topography first (local ruggedness)",
        name="detrend", datatype="GPBoolean", parameterType="Optional",
        direction="Input", category=_DETREND_CATEGORY)
    detrend.value = False
    detrend_radius = arcpy.Parameter(
        displayName="Smoothing (detrending) radius", name="detrend_radius",
        datatype="GPDouble", parameterType="Optional", direction="Input",
        category=_DETREND_CATEGORY)
    detrend_radius.value = 1.5
    detrend_units = arcpy.Parameter(
        displayName="Smoothing radius units", name="detrend_units",
        datatype="GPString", parameterType="Optional", direction="Input",
        category=_DETREND_CATEGORY)
    detrend_units.filter.type = "ValueList"
    detrend_units.filter.list = topographic_tools.RADIUS_UNITS
    detrend_units.value = "Cells"
    return detrend, detrend_radius, detrend_units


def _detrend_enable(P):
    """Enable the detrend radius/units only when detrending is on."""
    on = bool(P["detrend"].value)
    P["detrend_radius"].enabled = on
    P["detrend_units"].enabled = on


def _detrend_check(P):
    """Validate the detrend radius when detrending is on and applicable (the
    radius parameter is enabled only then)."""
    if P["detrend_radius"].enabled:
        r = P["detrend_radius"].value
        if r is None or r <= 0:
            P["detrend_radius"].setErrorMessage(
                "The smoothing (detrending) radius must be positive.")


def _writeback_dbf_tables(P, names):
    """A table output typed as a bare name in a FOLDER is created as a dBASE
    table with the .dbf extension: point the parameter at that real path, so
    Pro adds the table that exists rather than the extensionless name."""
    for n in names:
        p = P.get(n)
        if p is not None and p.valueAsText:
            try:
                p.value = mahalanobis.dbf_table_path(p.valueAsText)
            except Exception:
                pass


def _add_tables_to_map(P, names, messages=None):
    """Add secondary table outputs to the active map. Pro's GP pane adds only
    the FIRST output parameter of a tool to the map (Jeff's run, 2026-09-08:
    Calculate Statistical Matrices with four table outputs -> only the mean
    vector appeared), so any further output tables must be added explicitly
    via arcpy.mp -- execute-time only (CURRENT is reliable there), silently
    doing nothing headless. There is deliberately NO check of
    arcpy.env.addOutputsToMap: inside the geoprocessing pane it reads False
    even when Pro is adding outputs (verified 2026-09-28; see the note on
    AspectTransformation._add_symbolized), so a guard on it skipped every
    table."""
    paths = [P[n].valueAsText for n in names if n in P and P[n].valueAsText]
    if not paths:
        return
    try:
        m = arcpy.mp.ArcGISProject("CURRENT").activeMap
    except Exception:
        m = None
    if m is None:
        return
    for path in paths:
        try:
            m.addDataFromPath(path)
        except Exception as e:
            if messages is not None:
                messages.addWarningMessage("Could not add {} to the map: {}".format(
                    os.path.basename(path), e))


def _writeback_resolved_raster(P, name):
    """Point a raster output parameter at the dataset actually
    delivered: a folder output typed without an extension becomes a
    GeoTIFF (mahalanobis.resolve_raster_output), so Pro's add-to-map
    must target the .tif, not the extensionless name."""
    p = P.get(name)
    if p is None or not p.valueAsText:
        return
    actual = mahalanobis.resolve_raster_output(p.valueAsText, None)
    if actual != p.valueAsText:
        try:
            p.value = actual
        except Exception:
            pass


def _first_validation_cycle(parameters):
    """True on the first validation pass of a run -- a script, a model, or a
    dialog opened with its values already filled in -- when every parameter
    is still unvalidated. On any later pass in the dialog only the parameter
    the user just changed is unvalidated. A value met on the first pass was
    given deliberately and must be kept; one met on a later pass may be a
    stale suggestion for the previous raster and is refreshed. (Verified
    2026-10-14 with a probe toolbox: a script run validates twice, first with
    hasBeenValidated False on every parameter, then True on every one; the
    old unconditional suggestions were overwriting a unit or convention
    passed from a script whenever the raster carried no history.)"""
    return all(not p.hasBeenValidated for p in parameters)


def _given_on_first_pass(parameters, *params):
    """True on the first validation pass of a run (see
    _first_validation_cycle) when one of ``params`` already holds a value
    that was set deliberately -- its ``altered`` flag is on, as it is for
    every value a script passes (even the default), a model stores, or a
    dialog opened with values filled in carries. A detection-driven
    suggestion must not replace such a value. It may still fill a value
    nobody has touched, so a dialog whose very first act is picking the
    raster gets its suggestion either way."""
    return (_first_validation_cycle(parameters)
            and any(p.altered for p in params))


def _keep_suggested_output(parameters, p_in, p_out, workspace, proposed, ours, pros):
    """Keeps a suggested output name in step with the input WITHOUT moving
    the output out of the place the user put it.

    The LoCoH tools suggest an output named after the input (and, for the
    Standard tool, after k), in the input's own workspace, and keep the name
    in step for as long as it is still a suggested name. They used to put
    the WHOLE PATH back, workspace and all, on every pass through the dialog
    on which the name was still a suggested one. So a user who pressed
    Browse, went to another geodatabase and kept the suggested name was sent
    straight back to the input's geodatabase (Jeff, 30 November 2026: the
    Standard tool, with a warning that the dataset there already exists);
    and a script that gave an output in another geodatabase under such a
    name had it made beside the input instead.

    ``proposed`` is the name the tool would suggest now; ``ours`` are the
    patterns of the names it suggests, ``pros`` those of the names ArcGIS
    Pro makes up by itself for an output. The rules:

    - A value given on the first pass (a script, a model, a dialog opened
      with its values filled in) is kept as it is.
    - An empty box, a name with no folder, a name ArcGIS Pro made up, or a
      suggested name when the INPUT has just been chosen or changed: the
      whole suggestion, in the input's workspace.
    - Otherwise a suggested name that is no longer the right one (k was
      changed): the new name, in the folder the box already holds, with a
      shapefile's extension if it has one.
    - Anything else is the user's own and is left alone.
    """
    if _given_on_first_pass(parameters, p_out):
        return
    current = (p_out.valueAsText or "").strip()
    folder, name = os.path.split(current.rstrip("\\/"))
    extension = ""
    if name.lower().endswith(".shp"):
        name, extension = name[:-4], name[-4:]
    by_pro = any(re.search(rx, name, re.IGNORECASE) for rx in pros)
    by_us = any(re.search(rx, name, re.IGNORECASE) for rx in ours)
    full = os.path.join(workspace, proposed) if workspace else proposed
    if (name == "" or by_pro
            or (by_us and (not folder or not p_in.hasBeenValidated))):
        if current != full:
            p_out.value = full
    elif by_us and name != proposed:
        p_out.value = os.path.join(folder, proposed + extension)


def _resolve_raster_path(param):
    """A usable catalog path for a raster input parameter. A GPRasterLayer bound
    to a map layer can report its value as a 'CIMPATH=...' string (or a bare
    layer name) that arcpy.Describe/CopyRaster cannot open, so resolve through
    the value OBJECT first and fall back to the text. Returns None if empty."""
    if param is None or not param.valueAsText:
        return None
    try:
        cp = getattr(arcpy.Describe(param.value), "catalogPath", None)
        if cp:
            return cp
    except Exception:
        pass
    return param.valueAsText


def _writeback_saved_output(P, name):
    """After an optional intermediate save: point the output parameter at the
    delivered dataset ONLY if it actually exists on disk; otherwise clear it, so
    a failed save never hands Pro a broken layer to add to the map."""
    p = P.get(name)
    if p is None or not p.valueAsText:
        return
    resolved = mahalanobis.resolve_raster_output(p.valueAsText, None)
    try:
        p.value = resolved if arcpy.Exists(resolved) else None
    except Exception:
        pass


class Toolbox(object):
    def __init__(self):
        self.label = "Jenness Enterprises Tools"
        self.alias = "jenness"
        self.tools = [LoCoHStandard, LoCoHAdaptive, LoCoHFixedSphere,
                      MahalanobisRaster, MahalanobisPoints, MahalanobisCovariance,
                      MahalanobisChiSquare,
                      KernelDensityGenerate, KernelDensityProportion, KernelDensityContours,
                      ShadowPolygons, EnhancedHillshade, MDOWHillshade,
                      MultiSunHillshade, SimpleHypsometricShading,
                      BlurredHillshade, SurfaceAreaRatio, VRM,
                      ArcChordRatio, TRI, SlopeZonalStatisticsAsTable,
                      ExtractSlopeValuesToPoints,
                      TopographyAlongLines,
                      SplitLinesIntoSegments,
                      FractalDimension, TopographicWetnessIndex,
                      AspectFocalStatistics, ExtractAspectValuesToPoints,
                      AspectTransformation, AspectZonalStatisticsAsTable,
                      SimpleTPI,
                      SlopePositionClassification, LandformClassification,
                      GeneralRasterClassification,
                      LSRIOnDEM, LSRIOnContourPolylines,
                      DiversityIndices, LandFacetDensity, LandFacetMahalanobis,
                      InvertRaster, IdentifyTerminiPolygons,
                      LeastCostCorridor, FillCorridorHoles, UnionCorridors,
                      HabitatSuitabilityModel, CombineHabitatFactors,
                      NormalizeExistingHSM, ReclassifyFeaturesInHSM,
                      CriticalHabitatFeature, HabitatPatches,
                      ClipDataToAnalysisArea, PatchAnalysis,
                      BottleneckAnalysis, WeightedSummaryStatistics,
                      CumulativeSurface, FindRasterExtremeValues,
                      VoronoiPolygons, AdaptiveVoronoiPolygons,
                      RepeatingShapes, RandomPointGenerator,
                      RandomSampleArrayGenerator,
                      SpatiallyBalancedSample, EstimatedShortestPath,
                      CenterlineAndWidth,
                      LongestLineFetch, RadiatingLines,
                      MaximumInscribedGeometry, ConcaveHull,
                      ClassificationAccuracy,
                      CompareAccuracyAnalyses, AccuracySampleSize,
                      SelectRandomRecords, ConvertFieldUnits,
                      PlotDesigner, CreateArrayAlongAxes,
                      FusePlotsAndField, AddRandomNumbers,
                      GBIFSpeciesOccurrences, MovebankAnimalTracks,
                      INaturalistObservations, MTBSBurnSeverity,
                      RAVGBurnSeverity, BAERBurnSeverity,
                      LoadBurnSeverityBundle, PRISMClimateData]


class LoCoHStandard(object):
    # k from the number of points, for each set of points from its own number.
    # The square root is the starting value k1 of Getz et al. (2007); they
    # report that half the square root worked better with 1,000 points, and
    # name two thirds of it as a rule that would have come within 50% of the
    # best k (in their Table 2 the best k was 0.46 to 0.96 times k1).
    K_NUMBER = "Use the number entered for k"
    K_RULES = [("Half the square root of the number of points", 0.5, "half_sqrtN"),
               ("Two thirds of the square root of the number of points", 2.0 / 3.0,
                "twothirds_sqrtN"),
               ("Square root of the number of points", 1.0, "sqrtN")]

    @classmethod
    def _k_rule(cls, text):
        """(multiple, word for the output's name) of a rule, or (None, None)
        for the number in the k box."""
        for label, multiple, word in cls.K_RULES:
            if text == label:
                return multiple, word
        return None, None

    def __init__(self):
        self.label = "Local Convex Hull (LoCoH) - Standard"
        self.description = (
            "Standard (k-) Local Convex Hull home-range estimator (Getz & Wilmers "
            "2004). Builds the convex hull of each point's k nearest neighbours, "
            "sorts the hulls by area, and unions them cumulatively into "
            "utilization isopleths.")
        self.category = "Local Convex Hull Tools"
        self.canRunInBackground = False
        self._auto_name = None

    def getParameterInfo(self):
        in_features = arcpy.Parameter(
            displayName="Input point features",
            name="in_features",
            datatype="GPFeatureLayer",
            parameterType="Required",
            direction="Input")
        in_features.filter.list = ["Point", "Multipoint"]

        k = arcpy.Parameter(
            displayName="Number of nearest neighbors (k)",
            name="k",
            datatype="GPLong",
            parameterType="Required",
            direction="Input")
        k.value = 10
        k.filter.type = "Range"
        k.filter.list = [3, 1000000]

        out_isopleths = arcpy.Parameter(
            displayName="Cumulative LoCoH [Standard] Hulls",
            name="out_isopleths",
            datatype="DEFeatureClass",
            parameterType="Required",
            direction="Output")

        out_hulls = arcpy.Parameter(
            displayName="Output individual hulls (optional)",
            name="out_hulls",
            datatype="DEFeatureClass",
            parameterType="Optional",
            direction="Output")

        individual_field = arcpy.Parameter(
            displayName="Individual ID field (optional)",
            name="individual_field",
            datatype="Field",
            parameterType="Optional",
            direction="Input")
        individual_field.parameterDependencies = [in_features.name]
        individual_field.filter.list = ["Short", "Long", "BigInteger", "Float",
                                        "Double", "Text"]

        # The new parameter comes AFTER the outputs on purpose: a script or a
        # model that calls this tool with its arguments in order keeps working.
        k_method = arcpy.Parameter(
            displayName="Set k from the number of points (optional)",
            name="k_method",
            datatype="GPString",
            parameterType="Optional",
            direction="Input")
        k_method.filter.type = "ValueList"
        k_method.filter.list = [self.K_NUMBER] + [rule[0] for rule in self.K_RULES]
        k_method.value = self.K_NUMBER

        duplicates, offset_distance = _duplicates_params()

        return [in_features, k, out_isopleths, out_hulls,
                individual_field, k_method, duplicates, offset_distance]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        # Default the cumulative output name to
        #   <legal input name>_Cumulative_<k>k
        # in the input's workspace. This overrides ArcGIS Pro's auto-derived
        # "<input>_LoCoHStandard" name and tracks input/k changes, but leaves any
        # genuinely custom name the user has typed, and leaves the output in
        # the place the user chose for it (_keep_suggested_output).
        p_in, p_k, p_out = parameters[0], parameters[1], parameters[2]
        # With a rule for k the number in the k box is not used.
        rule_word = self._k_rule(parameters[5].valueAsText)[1]
        p_k.enabled = rule_word is None
        _duplicates_update(parameters[6], parameters[7])
        if p_in.value is None or (p_k.value is None and rule_word is None):
            return
        try:
            desc = arcpy.Describe(p_in.value)
            base = desc.baseName
            workspace = getattr(desc, "path", None)
        except Exception:
            return
        if not base:
            return
        try:
            legal = arcpy.ValidateTableName(base, workspace) if workspace \
                else arcpy.ValidateTableName(base)
        except Exception:
            legal = _legalize(base)
        if rule_word is None:
            proposed = "{}_Cumulative_{}k".format(legal, int(p_k.value))
        else:
            proposed = "{}_Cumulative_k_{}".format(legal, rule_word)
        # The name follows the input and k; the place the user chose stays.
        _keep_suggested_output(
            parameters, p_in, p_out, workspace, proposed,
            ours=(r"_Cumulative_\d+k$", r"_Cumulative_k_[a-z_]*sqrtN$"),
            pros=(r"_LoCoHStandard\d*$",))
        return

    def updateMessages(self, parameters):
        _duplicates_messages(parameters[6], parameters[7])
        k = parameters[1]
        if k.value is not None and k.value < 3:
            k.setErrorMessage("k must be at least 3 so each hull forms a polygon.")
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(locoh)   # pick up edits without restarting Pro
            iso_lyrx = locoh.run_locoh_standard(
                in_features=parameters[0].valueAsText,
                k=parameters[1].value,
                out_isopleths=parameters[2].valueAsText,
                out_hulls=parameters[3].valueAsText or None,
                messages=messages,
                individual_field=parameters[4].valueAsText or None,
                k_multiple=self._k_rule(parameters[5].valueAsText)[0],
                **_duplicates_args(parameters[0].valueAsText, parameters[6], parameters[7],
                                   messages))
            # Load the cumulative output into the map with the LoCoH symbology. The
            # individual-hulls output is left to ArcGIS's default single-symbol display.
            if iso_lyrx:
                try:
                    parameters[2].symbology = iso_lyrx
                except Exception as e:
                    messages.addWarningMessage("Could not set output symbology: {}".format(e))
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class LoCoHAdaptive(object):
    A_MAX = "Maximum distance between any pair of points"
    A_SPECIFY = "Specify a length"
    # Multiples of that maximum distance (a1, the starting value of Getz et al.
    # 2007), offered beside it. a1 is a place to begin, not the answer: in
    # their Table 2 the best a was 0.71 to 1.24 times a1 on three made-up data
    # sets, and in their Table 3 the value they settled on for four buffalo
    # was 1.0 to 2.0 times a1. The steps are wide (a factor of 2 or 2.5)
    # because the authors found the a- method the least sensitive of the
    # three to its parameter. The small multiples are there because a sweep
    # in the LoCoH Parameter Explorer often levels off far below a1 when the
    # points lie in clusters. With an Individual ID field a multiple is taken
    # of EACH individual's own distance, which no single length can do.
    A_TIMES = "{} x the maximum distance between any pair of points"
    A_MULTIPLES = [0.1, 0.25, 0.5, 2.0]

    @classmethod
    def _a_label(cls, multiple):
        return cls.A_TIMES.format("{:g}".format(multiple))

    @classmethod
    def _a_choices(cls):
        """The choices of the method box, smallest length first."""
        below = [cls._a_label(m) for m in cls.A_MULTIPLES if m < 1]
        above = [cls._a_label(m) for m in cls.A_MULTIPLES if m > 1]
        return below + [cls.A_MAX] + above + [cls.A_SPECIFY]

    @classmethod
    def _a_multiple(cls, text):
        """The multiple a choice stands for (1 for the maximum distance itself)."""
        for m in cls.A_MULTIPLES:
            if text == cls._a_label(m):
                return m
        return 1.0

    def __init__(self):
        self.label = "Local Convex Hull (LoCoH) - Adaptive"
        self.description = (
            "Adaptive (a-) Local Convex Hull home-range estimator (Getz et al. 2007). "
            "Each hull is built from a focal point and its nearest neighbours, added in "
            "order of increasing distance until their cumulative distance reaches the "
            "maximum cumulative length a; hulls are sorted by point count and unioned "
            "cumulatively into utilization isopleths.")
        self.category = "Local Convex Hull Tools"
        self.canRunInBackground = False
        self._auto_name = None

    def getParameterInfo(self):
        in_features = arcpy.Parameter(
            displayName="Input point features",
            name="in_features",
            datatype="GPFeatureLayer",
            parameterType="Required",
            direction="Input")
        in_features.filter.list = ["Point", "Multipoint"]

        a_method = arcpy.Parameter(
            displayName="Maximum cumulative length (a)",
            name="a_method",
            datatype="GPString",
            parameterType="Required",
            direction="Input")
        a_method.filter.type = "ValueList"
        a_method.filter.list = self._a_choices()
        a_method.value = self.A_MAX

        a_length = arcpy.Parameter(
            displayName="Length",
            name="a_length",
            datatype="GPLinearUnit",
            parameterType="Optional",
            direction="Input")
        a_length.enabled = False

        out_isopleths = arcpy.Parameter(
            displayName="Cumulative LoCoH [Adaptive] Hulls",
            name="out_isopleths",
            datatype="DEFeatureClass",
            parameterType="Required",
            direction="Output")

        out_hulls = arcpy.Parameter(
            displayName="Output individual hulls (optional)",
            name="out_hulls",
            datatype="DEFeatureClass",
            parameterType="Optional",
            direction="Output")

        individual_field = arcpy.Parameter(
            displayName="Individual ID field (optional)",
            name="individual_field",
            datatype="Field",
            parameterType="Optional",
            direction="Input")
        individual_field.parameterDependencies = [in_features.name]
        individual_field.filter.list = ["Short", "Long", "BigInteger", "Float",
                                        "Double", "Text"]

        # The new parameter comes AFTER the outputs on purpose: a script or a
        # model that calls this tool with its arguments in order keeps working.
        duplicates, offset_distance = _duplicates_params()

        return [in_features, a_method, a_length, out_isopleths, out_hulls,
                individual_field, duplicates, offset_distance]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        p_in, p_method, p_len, p_out = (parameters[0], parameters[1],
                                        parameters[2], parameters[3])
        # The length box is only relevant when the user chooses to specify a length.
        p_len.enabled = (p_method.valueAsText == self.A_SPECIFY)
        _duplicates_update(parameters[6], parameters[7])

        if p_in.value is None:
            return
        try:
            desc = arcpy.Describe(p_in.value)
            base = desc.baseName
            workspace = getattr(desc, "path", None)
        except Exception:
            return
        if not base:
            return
        try:
            legal = arcpy.ValidateTableName(base, workspace) if workspace \
                else arcpy.ValidateTableName(base)
        except Exception:
            legal = _legalize(base)
        proposed = "{}_Adaptive_Cumulative".format(legal)
        # The name follows the input; the place the user chose stays.
        _keep_suggested_output(
            parameters, p_in, p_out, workspace, proposed,
            ours=(r"_Adaptive_Cumulative$",), pros=(r"_LoCoHAdaptive\d*$",))
        return

    def updateMessages(self, parameters):
        _duplicates_messages(parameters[6], parameters[7])
        p_method, p_len = parameters[1], parameters[2]
        if p_method.valueAsText == self.A_SPECIFY:
            text = p_len.valueAsText
            if not text:
                p_len.setErrorMessage(
                    "Specify a length (with units) for the maximum cumulative length.")
            else:
                parts = str(text).split()
                try:
                    if float(parts[0]) <= 0:
                        p_len.setErrorMessage("Length must be greater than zero.")
                    elif len(parts) > 1 and parts[1].lower() == "unknown":
                        p_len.setWarningMessage(
                            "Unit is 'Unknown'. When you run, you will be asked to confirm "
                            "interpreting the length in the dataset's linear unit.")
                except Exception:
                    pass
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(locoh)
            if parameters[1].valueAsText == self.A_SPECIFY:
                a_meters, report_factor, report_unit = _resolve_length(
                    parameters[0].valueAsText, parameters[2], messages)
            else:
                a_meters, report_factor, report_unit = None, 1.0, "Meters"
            iso_lyrx = locoh.run_locoh_adaptive(
                in_features=parameters[0].valueAsText,
                a_meters=a_meters,
                report_factor=report_factor,
                report_unit=report_unit,
                out_isopleths=parameters[3].valueAsText,
                out_hulls=parameters[4].valueAsText or None,
                messages=messages,
                individual_field=parameters[5].valueAsText or None,
                a_multiple=self._a_multiple(parameters[1].valueAsText),
                **_duplicates_args(parameters[0].valueAsText, parameters[6], parameters[7],
                                   messages))
            if iso_lyrx:
                try:
                    parameters[3].symbology = iso_lyrx
                except Exception as e:
                    messages.addWarningMessage("Could not set output symbology: {}".format(e))
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class LoCoHFixedSphere(object):
    R_AUTO = "Automatic (half the maximum nearest-neighbor distance)"
    R_SPECIFY = "Specify a radius"
    # Multiples of that automatic radius (r1, the starting value of Getz et
    # al. 2007), offered beside it. In their Table 2 the best r was 1.4 to 3.1
    # times r1 on three made-up data sets, and they name the maximum
    # nearest-neighbor distance itself (2 x r1) as a rule that would have come
    # closer. The steps above r1 are close together because the authors found
    # the r- method the most sensitive of the three to its parameter. With an
    # Individual ID field a multiple is taken of EACH individual's own radius.
    R_TIMES = "{} x the automatic radius"
    R_TWICE = "2 x the automatic radius (the maximum nearest-neighbor distance)"
    R_MULTIPLES = [0.5, 1.5, 2.0, 3.0]

    @classmethod
    def _r_label(cls, multiple):
        return cls.R_TWICE if multiple == 2.0 else cls.R_TIMES.format("{:g}".format(multiple))

    @classmethod
    def _r_choices(cls):
        """The choices of the method box, smallest radius first."""
        below = [cls._r_label(m) for m in cls.R_MULTIPLES if m < 1]
        above = [cls._r_label(m) for m in cls.R_MULTIPLES if m > 1]
        return below + [cls.R_AUTO] + above + [cls.R_SPECIFY]

    @classmethod
    def _r_multiple(cls, text):
        """The multiple a choice stands for (1 for the automatic radius itself)."""
        for m in cls.R_MULTIPLES:
            if text == cls._r_label(m):
                return m
        return 1.0

    def __init__(self):
        self.label = "Local Convex Hull (LoCoH) - Fixed Sphere"
        self.description = (
            "Fixed-sphere-of-influence (r-) Local Convex Hull home-range estimator "
            "(Getz et al. 2007). Each hull is the convex hull of a focal point and all "
            "points within radius r (always including the focal point and its two nearest "
            "neighbours); hulls are sorted by point count and unioned cumulatively into "
            "utilization isopleths.")
        self.category = "Local Convex Hull Tools"
        self.canRunInBackground = False
        self._auto_name = None

    def getParameterInfo(self):
        in_features = arcpy.Parameter(
            displayName="Input point features",
            name="in_features",
            datatype="GPFeatureLayer",
            parameterType="Required",
            direction="Input")
        in_features.filter.list = ["Point", "Multipoint"]

        r_method = arcpy.Parameter(
            displayName="Sphere radius (r)",
            name="r_method",
            datatype="GPString",
            parameterType="Required",
            direction="Input")
        r_method.filter.type = "ValueList"
        r_method.filter.list = self._r_choices()
        r_method.value = self.R_AUTO

        r_radius = arcpy.Parameter(
            displayName="Radius",
            name="r_radius",
            datatype="GPLinearUnit",
            parameterType="Optional",
            direction="Input")
        r_radius.enabled = False

        out_isopleths = arcpy.Parameter(
            displayName="Cumulative LoCoH [Fixed Sphere] Hulls",
            name="out_isopleths",
            datatype="DEFeatureClass",
            parameterType="Required",
            direction="Output")

        out_hulls = arcpy.Parameter(
            displayName="Output individual hulls (optional)",
            name="out_hulls",
            datatype="DEFeatureClass",
            parameterType="Optional",
            direction="Output")

        individual_field = arcpy.Parameter(
            displayName="Individual ID field (optional)",
            name="individual_field",
            datatype="Field",
            parameterType="Optional",
            direction="Input")
        individual_field.parameterDependencies = [in_features.name]
        individual_field.filter.list = ["Short", "Long", "BigInteger", "Float",
                                        "Double", "Text"]

        # The new parameter comes AFTER the outputs on purpose: a script or a
        # model that calls this tool with its arguments in order keeps working.
        duplicates, offset_distance = _duplicates_params()

        return [in_features, r_method, r_radius, out_isopleths, out_hulls,
                individual_field, duplicates, offset_distance]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        p_in, p_method, p_r, p_out = (parameters[0], parameters[1],
                                      parameters[2], parameters[3])
        p_r.enabled = (p_method.valueAsText == self.R_SPECIFY)
        _duplicates_update(parameters[6], parameters[7])

        if p_in.value is None:
            return
        try:
            desc = arcpy.Describe(p_in.value)
            base = desc.baseName
            workspace = getattr(desc, "path", None)
        except Exception:
            return
        if not base:
            return
        try:
            legal = arcpy.ValidateTableName(base, workspace) if workspace \
                else arcpy.ValidateTableName(base)
        except Exception:
            legal = _legalize(base)
        proposed = "{}_FixedSphere_Cumulative".format(legal)
        # The name follows the input; the place the user chose stays.
        _keep_suggested_output(
            parameters, p_in, p_out, workspace, proposed,
            ours=(r"_FixedSphere_Cumulative$",), pros=(r"_LoCoHFixedSphere\d*$",))
        return

    def updateMessages(self, parameters):
        _duplicates_messages(parameters[6], parameters[7])
        p_method, p_r = parameters[1], parameters[2]
        if p_method.valueAsText == self.R_SPECIFY:
            text = p_r.valueAsText
            if not text:
                p_r.setErrorMessage("Specify a radius (with units) for the sphere of influence.")
            else:
                parts = str(text).split()
                try:
                    if float(parts[0]) <= 0:
                        p_r.setErrorMessage("Radius must be greater than zero.")
                    elif len(parts) > 1 and parts[1].lower() == "unknown":
                        p_r.setWarningMessage(
                            "Unit is 'Unknown'. When you run, you will be asked to confirm "
                            "interpreting the radius in the dataset's linear unit.")
                except Exception:
                    pass
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(locoh)
            if parameters[1].valueAsText == self.R_SPECIFY:
                r_meters, report_factor, report_unit = _resolve_length(
                    parameters[0].valueAsText, parameters[2], messages)
            else:
                r_meters, report_factor, report_unit = None, 1.0, "Meters"
            iso_lyrx = locoh.run_locoh_fixed_sphere(
                in_features=parameters[0].valueAsText,
                r_meters=r_meters,
                report_factor=report_factor,
                report_unit=report_unit,
                out_isopleths=parameters[3].valueAsText,
                out_hulls=parameters[4].valueAsText or None,
                messages=messages,
                individual_field=parameters[5].valueAsText or None,
                r_multiple=self._r_multiple(parameters[1].valueAsText),
                **_duplicates_args(parameters[0].valueAsText, parameters[6], parameters[7],
                                   messages))
            if iso_lyrx:
                try:
                    parameters[3].symbology = iso_lyrx
                except Exception as e:
                    messages.addWarningMessage("Could not set output symbology: {}".format(e))
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


# ---------------------------------------------------------------------------
# Shared helpers for the two Mahalanobis tools
# ---------------------------------------------------------------------------
# Multiband rasters are NOT expanded into per-band rows in the dialog: a value-table
# column that accepts both rasters and bands becomes a GPComposite, whose value cannot
# be reassigned in updateParameters (it clears to empty -- ERROR 000735). Instead the
# raster list holds whole rasters, multiband rasters are expanded to bands at run time,
# and an optional "Bands to exclude" control drops specific bands.
_RASTER_DT = ("RasterDataset", "RasterLayer", "RasterBand")

# (generate-checkbox name, output-table name, name suffix, engine save_opts key)
_MAHAL_TABLE_SPECS = [("gen_mean", "save_mean", "Means", "mean"),
                      ("gen_cov", "save_cov", "Covariance", "cov"),
                      ("gen_invcov", "save_invcov", "Inv_Covariance", "invcov"),
                      ("gen_corr", "save_corr", "Correlation", "corr")]


def _mahal_var_name(ds):
    """Resolved variable name; a band '<raster>\\Band_X' becomes '<raster>_Band_X'."""
    try:
        path = arcpy.Describe(ds).catalogPath
        d = arcpy.Describe(path)
        if d.dataType == "RasterBand":
            try:
                parent = arcpy.Describe(os.path.dirname(path)).baseName
            except Exception:
                parent = os.path.splitext(os.path.basename(os.path.dirname(path)))[0]
            return "{}_{}".format(parent, d.baseName)
        return d.baseName
    except Exception:
        return str(ds)


def _make_raster_vars_param():
    """Required multi-value raster list (whole rasters, including multiband)."""
    return arcpy.Parameter(displayName="Raster Landscape Variables", name="raster_vars",
                           datatype="GPRasterLayer", parameterType="Required",
                           direction="Input", multiValue=True)


def _make_poly_vars_param():
    """Optional polygon variable table with a real (validated) Field dropdown."""
    p = arcpy.Parameter(displayName="Polygon Landscape Variables (Optional)",
                        name="poly_vars", datatype="GPValueTable",
                        parameterType="Optional", direction="Input")
    p.columns = [["GPFeatureLayer", "Polygon feature class"], ["Field", "Numeric field"]]
    try:
        p.filters[0].list = ["Polygon"]
    except Exception:
        pass
    return p


def _make_exclude_bands_param():
    """Optional table of (multiband raster, band number) pairs to exclude."""
    p = arcpy.Parameter(displayName="Bands to exclude from multiband rasters (Optional)",
                        name="exclude_bands", datatype="GPValueTable",
                        parameterType="Optional", direction="Input")
    p.columns = [["GPRasterLayer", "Multiband raster"], ["GPLong", "Band number to exclude"]]
    return p


def _make_mahal_table_params(category):
    """The four generate-checkbox + output-table parameter pairs (in order)."""
    labels = {
        "gen_mean": "Generate mean vector table", "save_mean": "Mean vector table",
        "gen_cov": "Generate covariance matrix table", "save_cov": "Covariance matrix table",
        "gen_invcov": "Generate inverse covariance matrix table",
        "save_invcov": "Inverse covariance matrix table",
        "gen_corr": "Generate correlation matrix table", "save_corr": "Correlation matrix table"}
    out = []
    for gen, tbl, _suffix, _key in _MAHAL_TABLE_SPECS:
        pg = arcpy.Parameter(displayName=labels[gen], name=gen, datatype="GPBoolean",
                             parameterType="Optional", direction="Input", category=category)
        pg.value = False
        pt = arcpy.Parameter(displayName=labels[tbl], name=tbl, datatype="DETable",
                             parameterType="Optional", direction="Output", category=category)
        out += [pg, pt]
    return out


def _raster_list(p_raster):
    try:
        return list(p_raster.values) if p_raster.values else []
    except Exception:
        return []


def _combined_var_rows(p_raster, p_poly):
    """Engine var_rows: rasters first (each expands to its bands at run time), then polygons."""
    rows = [(r, None) for r in _raster_list(p_raster)]
    for r in (p_poly.value or []):
        fld = r[1] if len(r) > 1 else None
        rows.append((r[0], str(fld) if fld not in (None, "") else None))
    return rows


def _build_exclude(p_excl):
    """Set of (raster_catalogPath_lower, band_number) from the exclude-bands table."""
    excl = set()
    for r in (p_excl.value or []):
        try:
            excl.add((arcpy.Describe(r[0]).catalogPath.lower(), int(r[1])))
        except Exception:
            pass
    return excl


def _expanded_var_names(p_raster, p_poly, exclude):
    """Variable names exactly as the engine will build them (multiband expanded)."""
    names = []
    for r in _raster_list(p_raster):
        try:
            path = arcpy.Describe(r).catalogPath
            d = arcpy.Describe(path)
            if d.dataType in ("RasterDataset", "RasterLayer") and getattr(d, "bandCount", 1) > 1:
                for i, ch in enumerate(d.children, start=1):
                    if (path.lower(), i) in exclude:
                        continue
                    names.append("{}_{}".format(d.baseName, ch.name))
            else:
                names.append(d.baseName)
        except Exception:
            names.append(str(r))
    for r in (p_poly.value or []):
        names.append(_mahal_var_name(r[0]))
    return names


def _rat_flagged(p_raster):
    flagged = []
    for r in _raster_list(p_raster):
        try:
            d = arcpy.Describe(r)
            if d.dataType in _RASTER_DT and getattr(d, "hasRAT", False):
                flagged.append(d.baseName)
        except Exception:
            pass
    return flagged


def _any_multiband(p_raster):
    """True if any selected raster in the list has more than one band.

    Used to enable the Bands-to-exclude control only when there is actually a multiband
    raster to exclude bands from (a Python toolbox can grey a parameter out but cannot
    hide it outright).
    """
    for r in _raster_list(p_raster):
        try:
            d = arcpy.Describe(r)
            if d.dataType in _RASTER_DT and getattr(d, "bandCount", 1) > 1:
                return True
        except Exception:
            pass
    return False


def _mahal_cat_value_filter(P):
    """Drive the Category value dropdown from the chosen attribute field.

    With a field chosen, the dropdown lists that field's unique attribute-table
    values (e.g. every EVT_LF class of a Landfire raster); the engine then
    gathers all the matching cell values itself at run time. With no field (or
    an unreadable attribute table) the parameter stays free text and is
    interpreted as the literal numeric cell value. The attribute table is
    re-read only when the raster or field actually changed (hasBeenValidated),
    never on unrelated validation cycles.
    """
    p_cr, p_cf, p_cv = P["cat_raster"], P["cat_field"], P["cat_value"]
    if not (p_cr.value and p_cf.valueAsText):
        if p_cv.filter.list:
            p_cv.filter.list = []
        return
    if p_cr.hasBeenValidated and p_cf.hasBeenValidated:
        return
    try:
        path = arcpy.Describe(p_cr.value).catalogPath
    except Exception:
        path = p_cr.valueAsText
    vals = set()
    try:
        with arcpy.da.SearchCursor(path, [p_cf.valueAsText]) as cur:
            for (v,) in cur:
                if v is None:
                    continue
                if isinstance(v, float) and v == int(v):
                    vals.add(str(int(v)))
                else:
                    vals.add(str(v))
    except Exception:
        p_cv.filter.list = []
        return

    def _key(s):
        try:
            return (0, float(s), "")
        except ValueError:
            return (1, 0.0, s.lower())
    p_cv.filter.list = sorted(vals, key=_key)
    if p_cv.valueAsText and p_cv.valueAsText not in p_cv.filter.list:
        p_cv.value = None


def _mahal_update(tool, P, out_name, out_base, derived_re):
    """Shared updateParameters: sample always on; output + table autofill; enabling."""
    P["sample_method"].enabled = True
    # The Bands-to-exclude control is only meaningful when a multiband raster is present.
    P["exclude_bands"].enabled = _any_multiband(P["raster_vars"])

    source = P["stats_source"].valueAsText
    is_pts = (source == mahalanobis.SRC_POINTS)
    is_cat = (source == mahalanobis.SRC_CATEGORICAL)
    is_tab = (source == mahalanobis.SRC_TABLES)

    p_out = P[out_name]
    cur = p_out.valueAsText or ""
    cur_name = os.path.basename(cur)
    if cur_name.lower().endswith(".shp"):
        cur_name = cur_name[:-4]
    if (cur == "" or cur_name == tool._auto_out
            or re.search(derived_re, cur_name, re.IGNORECASE)):
        ws = arcpy.env.workspace or arcpy.env.scratchGDB
        unique = _unique_name(out_base, ws)
        p_out.value = unique
        tool._auto_out = os.path.basename(unique)

    obase = os.path.splitext(os.path.basename(p_out.valueAsText or out_base))[0]
    tbl_ws = os.path.dirname(p_out.valueAsText) if p_out.valueAsText else None
    tbl_ws = tbl_ws or arcpy.env.workspace or arcpy.env.scratchGDB
    # The output statistics tables are redundant when the stats come from existing
    # tables, so disable the whole section in that case.
    for gen, tbl, suffix, key in _MAHAL_TABLE_SPECS:
        p_chk, p_tbl = P[gen], P[tbl]
        p_chk.enabled = not is_tab
        p_tbl.enabled = (not is_tab) and bool(p_chk.value)
        cur_tbl = p_tbl.valueAsText or ""
        cur_tname = os.path.splitext(os.path.basename(cur_tbl))[0]
        if p_chk.value and not is_tab:
            if cur_tbl == "" or cur_tname == tool._auto_tables.get(key):
                full = _unique_name("{}_{}".format(obase, suffix), tbl_ws)
                p_tbl.value = full
                tool._auto_tables[key] = os.path.splitext(os.path.basename(full))[0]
        else:
            # a disabled OUTPUT param must be EMPTIED unconditionally (not only
            # when auto-named): any leftover value -- e.g. the stats tables a
            # previous run generated and this run now SUPPLIES as inputs --
            # would be pre-deleted by the GP framework on Run (overwrite).
            if cur_tbl:
                p_tbl.value = None
            tool._auto_tables.pop(key, None)

    if "points" in P:
        P["points"].enabled = is_pts
    if "stats_points" in P:
        P["stats_points"].enabled = is_pts
    P["use_selected"].enabled = is_pts
    if "cat_raster" in P:
        P["cat_raster"].enabled = is_cat
        P["cat_field"].enabled = is_cat
        P["cat_value"].enabled = is_cat
        # a DISABLED Field param is HIDDEN by Pro, yet a stale value
        # (a field the current cat_raster lacks) still fails Pro's
        # dependency validation -- an invisible "fix 1 parameter"
        if not is_cat and P["cat_field"].valueAsText:
            P["cat_field"].value = None
        if is_cat:
            _mahal_cat_value_filter(P)
    P["mean_table"].enabled = is_tab
    P["cov_table"].enabled = is_tab


def _mahal_messages(tool, P):
    """Shared updateMessages: RAT warning, polygon-field check, source + order checks."""
    p_raster, p_poly = P["raster_vars"], P["poly_vars"]
    if not p_raster.values:
        p_raster.setErrorMessage(
            "Add at least one raster. The landscape variables are always required -- they "
            "supply each location's value vector. The mean vector and covariance (whether "
            "computed here or read from existing tables) describe these same variables, in "
            "this order.")
    flagged = _rat_flagged(p_raster)
    if flagged:
        p_raster.setWarningMessage(
            "These rasters have attribute tables, which will be IGNORED -- the tool uses "
            "their cell values: {}.".format(", ".join(flagged)))
    if p_poly.value:
        bad = [str(r[0]) for r in p_poly.value if not (len(r) > 1 and r[1])]
        if bad:
            p_poly.setErrorMessage(
                "Each polygon variable needs a numeric field selected in the Numeric "
                "field column.")
    source = P["stats_source"].valueAsText
    if "points" in P and source == mahalanobis.SRC_POINTS and not P["points"].value:
        P["points"].setErrorMessage("Select the sample point features.")
    if source == mahalanobis.SRC_CATEGORICAL and "cat_raster" in P:
        if not P["cat_raster"].value:
            P["cat_raster"].setErrorMessage("Select the categorical raster.")
        if P["cat_value"].value in (None, ""):
            P["cat_value"].setErrorMessage(
                "Choose the category value (with an attribute field selected, pick "
                "from that field's values; otherwise enter the cell value).")
    if source == mahalanobis.SRC_TABLES:
        if not P["mean_table"].value:
            P["mean_table"].setErrorMessage("Select the mean vector table.")
        if not P["cov_table"].value:
            P["cov_table"].setErrorMessage("Select the covariance matrix table.")
        if (P["raster_vars"].values or p_poly.value) and (P["mean_table"].value or P["cov_table"].value):
            try:
                meta = mahalanobis.decode_variable_metadata(
                    P["mean_table"].valueAsText or P["cov_table"].valueAsText)
            except Exception:
                meta = None
            if meta and meta.get("variables"):
                want = [v["name"] for v in meta["variables"]]
                have = _expanded_var_names(p_raster, p_poly, _build_exclude(P["exclude_bands"]))
                if have and have != want:
                    p_raster.setWarningMessage(
                        "Variable order does not match the tables' stored order [{}]. A "
                        "wrong order produces incorrect distances.".format(", ".join(want)))


def _mahal_save_opts(P):
    opts = {}
    for gen, tbl, _suffix, key in _MAHAL_TABLE_SPECS:
        if P[gen].value and P[tbl].valueAsText:
            opts[key] = P[tbl].valueAsText
    return opts


def _mahal_core_params():
    """Parameters common (same name/definition) to both Mahalanobis tools, in order:
    sample_method, stats_source, cat_raster/field/value, mean/cov tables, inversion."""
    sample_method = arcpy.Parameter(
        displayName="Cell value sampling", name="sample_method", datatype="GPString",
        parameterType="Optional", direction="Input")
    sample_method.filter.type = "ValueList"
    sample_method.filter.list = [mahalanobis.SAMPLE_EXACT, mahalanobis.SAMPLE_INTERP]
    sample_method.value = mahalanobis.SAMPLE_EXACT

    stats_source = arcpy.Parameter(
        displayName="Source of mean vector and covariance matrix", name="stats_source",
        datatype="GPString", parameterType="Required", direction="Input")
    stats_source.filter.type = "ValueList"
    stats_source.filter.list = [mahalanobis.SRC_POINTS, mahalanobis.SRC_CATEGORICAL,
                                mahalanobis.SRC_TABLES]
    stats_source.value = mahalanobis.SRC_POINTS

    cat_raster = arcpy.Parameter(
        displayName="Categorical raster", name="cat_raster", datatype="GPRasterLayer",
        parameterType="Optional", direction="Input")
    cat_field = arcpy.Parameter(
        displayName="Category attribute field", name="cat_field",
        datatype="Field", parameterType="Optional", direction="Input")
    cat_field.parameterDependencies = [cat_raster.name]
    cat_field.filter.list = ["Short", "Long", "Float", "Double", "Text"]
    cat_value = arcpy.Parameter(
        displayName="Category value", name="cat_value", datatype="GPString",
        parameterType="Optional", direction="Input")

    mean_table = arcpy.Parameter(
        displayName="Mean vector table", name="mean_table", datatype="GPTableView",
        parameterType="Optional", direction="Input")
    cov_table = arcpy.Parameter(
        displayName="Covariance matrix table", name="cov_table", datatype="GPTableView",
        parameterType="Optional", direction="Input")

    inversion = arcpy.Parameter(
        displayName="Covariance inversion method", name="inversion", datatype="GPString",
        parameterType="Required", direction="Input")
    inversion.filter.type = "ValueList"
    inversion.filter.list = [mahalanobis.INV_STANDARD, mahalanobis.INV_PSEUDO]
    inversion.value = mahalanobis.INV_STANDARD
    return [sample_method, stats_source, cat_raster, cat_field, cat_value,
            mean_table, cov_table, inversion]


def _out_type_param():
    p = arcpy.Parameter(displayName="Output value", name="out_type", datatype="GPString",
                        parameterType="Required", direction="Input")
    p.filter.type = "ValueList"
    p.filter.list = [mahalanobis.OUT_D2, mahalanobis.OUT_D, mahalanobis.OUT_PVALUE]
    p.value = mahalanobis.OUT_D2
    return p


# Points tool: the three output values as independent checkboxes (any or all).
_OUT_TYPE_CHECKS = [
    ("out_d2", "Squared distance (D2) -- traditional for ecological modeling", True),
    ("out_d", "Distance (D)", False),
    ("out_pval", "Chi-square p-value", False),
]


def _out_type_checks():
    params = []
    for name, label, default in _OUT_TYPE_CHECKS:
        p = arcpy.Parameter(displayName=label, name=name, datatype="GPBoolean",
                            parameterType="Optional", direction="Input")
        p.value = default
        params.append(p)
    return params


def _out_types_selected(P):
    """The selected OUT_* constants, in canonical order, from the checkbox params."""
    mapping = [("out_d2", mahalanobis.OUT_D2), ("out_d", mahalanobis.OUT_D),
               ("out_pval", mahalanobis.OUT_PVALUE)]
    return [const for name, const in mapping if name in P and P[name].value]


class MahalanobisRaster(object):
    """Mahalanobis Distance Raster -- the primary tool of the Mahalanobis suite.

    Parameters are accessed by name (not index). A multiband raster in the Raster
    Landscape Variables list expands to one variable per band at run time; use the
    Bands to exclude table to drop specific bands.
    """

    CAT = "Optional output statistics tables"

    def __init__(self):
        self.label = "Mahalanobis Distance Raster"
        self.description = (
            "Creates a raster of Mahalanobis distances: for every cell, the squared "
            "distance (x - mu)' * Sigma^-1 * (x - mu) between the cell's vector of "
            "landscape-variable values and the multivariate mean of a reference sample, "
            "scaled by the inverse covariance matrix. The mean vector and covariance can "
            "be derived from sample points, from cells of a categorical raster, or read "
            "from existing tables. Output can be squared distance, distance, or a "
            "chi-square p-value. Computed cell-by-cell (block vectorized) for speed and "
            "safety on large, many-variable rasters.")
        self.category = "Mahalanobis Tools"
        self.canRunInBackground = False
        self._auto_out = None
        self._auto_tables = {}

    def getParameterInfo(self):
        points = arcpy.Parameter(
            displayName="Sample points", name="points", datatype="GPFeatureLayer",
            parameterType="Optional", direction="Input")
        points.filter.list = ["Point", "Multipoint"]
        use_selected = arcpy.Parameter(
            displayName="Use only the selected points", name="use_selected",
            datatype="GPBoolean", parameterType="Optional", direction="Input")
        use_selected.value = False
        out_raster = arcpy.Parameter(
            displayName="Output Mahalanobis raster", name="out_raster",
            datatype="DERasterDataset", parameterType="Required", direction="Output")

        sm, ss, cr, cf, cv, mt, ct, inv = _mahal_core_params()
        # The statistics source comes right after the landscape variables, so the
        # user picks the source FIRST and the relevant inputs appear below it
        # (Jeff, 2026-09-08); the source-neutral computation options follow.
        return [_make_raster_vars_param(), _make_poly_vars_param(), _make_exclude_bands_param(),
                ss, points, use_selected, cr, cf, cv, mt, ct, sm, inv,
                out_raster, _out_type_param()] + _make_mahal_table_params(self.CAT)

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        _mahal_update(self, {p.name: p for p in parameters}, "out_raster",
                      "Mahalanobis", r"_MahalanobisRaster\d*$")
        return

    def updateMessages(self, parameters):
        _mahal_messages(self, {p.name: p for p in parameters})
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(mahalanobis)
            P = {p.name: p for p in parameters}
            source = P["stats_source"].valueAsText
            points = P["points"].valueAsText if source == mahalanobis.SRC_POINTS else None
            use_selected = bool(P["use_selected"].value)
            # unchecked: read every point the LAYER shows -- step around
            # the selection, but keep the layer's definition query
            _pts_tmp = None
            if points and not use_selected:
                try:
                    points, _pts_tmp = mahalanobis.without_selection(
                        points, "jenness_mahal_all_points")
                except Exception:
                    pass

            out_lyrx = mahalanobis.run_mahalanobis_raster(
                var_rows=_combined_var_rows(P["raster_vars"], P["poly_vars"]),
                sample_method=(P["sample_method"].valueAsText or mahalanobis.SAMPLE_EXACT),
                stats_source=source,
                out_type=P["out_type"].valueAsText,
                out_raster=P["out_raster"].valueAsText,
                inversion=P["inversion"].valueAsText,
                points=points,
                use_selected=use_selected,
                cat_raster=P["cat_raster"].valueAsText,
                cat_field=P["cat_field"].valueAsText,
                cat_value=P["cat_value"].valueAsText,
                mean_table=P["mean_table"].valueAsText,
                cov_table=P["cov_table"].valueAsText,
                save_opts=(None if source == mahalanobis.SRC_TABLES
                           else (_mahal_save_opts(P) or None)),
                exclude_bands=_build_exclude(P["exclude_bands"]),
                messages=messages)
            _writeback_resolved_raster(P, "out_raster")
            # The GP pane adds only the first output (the raster) itself; add
            # any generated statistics tables explicitly.
            _tbls = [tbl for gen, tbl, _s, _k in _MAHAL_TABLE_SPECS
                     if P[gen].value and P[tbl].valueAsText]
            _writeback_dbf_tables(P, _tbls)
            _add_tables_to_map(P, _tbls, messages)
            if out_lyrx:
                try:
                    P["out_raster"].symbology = out_lyrx
                except Exception as e:
                    messages.addWarningMessage("Could not set output symbology: {}".format(e))
            if _pts_tmp:
                try:
                    arcpy.management.Delete(_pts_tmp)
                except Exception:
                    pass
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class MahalanobisPoints(object):
    """Mahalanobis Distance at Points -- a Mahalanobis value at each input point.

    Like the raster tool but with target_points first, a stats_points sample (defaults
    to the target points), and a point feature-class output.
    """

    CAT = "Optional output statistics tables"

    def __init__(self):
        self.label = "Mahalanobis Distance at Points"
        self.description = (
            "Calculates a Mahalanobis value at each input point: the squared distance "
            "(x - mu)' * Sigma^-1 * (x - mu) between the point's vector of landscape-variable "
            "values and the multivariate mean of a reference sample. The output is a copy of "
            "the input points with a Mahalanobis value field; points outside the landscape "
            "data are null. Mean and covariance can come from sample points, a categorical "
            "raster, or existing tables; output value can be squared distance, distance, or a "
            "chi-square p-value.")
        self.category = "Mahalanobis Tools"
        self.canRunInBackground = False
        self._auto_out = None
        self._auto_tables = {}

    def getParameterInfo(self):
        target_points = arcpy.Parameter(
            displayName="Input points to evaluate", name="target_points",
            datatype="GPFeatureLayer", parameterType="Required", direction="Input")
        # one value per feature: a multipoint target could only be scored
        # at its centroid, so targets are point features
        target_points.filter.list = ["Point"]
        stats_points = arcpy.Parameter(
            displayName="Sample points for statistics (defaults to the input points)",
            name="stats_points", datatype="GPFeatureLayer",
            parameterType="Optional", direction="Input")
        stats_points.filter.list = ["Point", "Multipoint"]
        use_selected = arcpy.Parameter(
            displayName="Use only the selected statistics points", name="use_selected",
            datatype="GPBoolean", parameterType="Optional", direction="Input")
        use_selected.value = False
        out_points = arcpy.Parameter(
            displayName="Output points", name="out_points", datatype="DEFeatureClass",
            parameterType="Required", direction="Output")

        sm, ss, cr, cf, cv, mt, ct, inv = _mahal_core_params()
        # Categorical-raster statistics are not offered at points; only on-the-fly
        # from the point sample or precomputed from existing tables. Source first,
        # then its inputs, then the source-neutral computation options.
        ss.filter.list = [mahalanobis.SRC_POINTS, mahalanobis.SRC_TABLES]
        return [target_points, _make_raster_vars_param(), _make_poly_vars_param(),
                _make_exclude_bands_param(), ss, stats_points, use_selected,
                mt, ct, sm, inv, out_points] + _out_type_checks() \
            + _make_mahal_table_params(self.CAT)

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        _mahal_update(self, {p.name: p for p in parameters}, "out_points",
                      "Mahalanobis_Points", r"_MahalanobisPoints\d*$")
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        _mahal_messages(self, P)
        if not _out_types_selected(P):
            P["out_d2"].setErrorMessage(
                "Select at least one output value (D2, D, or p-value).")
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(mahalanobis)
            P = {p.name: p for p in parameters}
            source = P["stats_source"].valueAsText
            stats_points = (P["stats_points"].valueAsText
                            if source == mahalanobis.SRC_POINTS else None)
            use_selected = bool(P["use_selected"].value)
            # unchecked: read every point the LAYER shows -- step around
            # the selection, but keep the layer's definition query
            _pts_tmp = None
            if stats_points and not use_selected:
                try:
                    stats_points, _pts_tmp = mahalanobis.without_selection(
                        stats_points, "jenness_mahal_all_points")
                except Exception:
                    pass

            mahalanobis.run_mahalanobis_points(
                target_points=P["target_points"].valueAsText,
                var_rows=_combined_var_rows(P["raster_vars"], P["poly_vars"]),
                sample_method=(P["sample_method"].valueAsText or mahalanobis.SAMPLE_EXACT),
                stats_source=source,
                out_types=_out_types_selected(P),
                out_points=P["out_points"].valueAsText,
                inversion=P["inversion"].valueAsText,
                stats_points=stats_points,
                use_selected=use_selected,
                cat_raster=None,
                cat_field=None,
                cat_value=None,
                mean_table=P["mean_table"].valueAsText,
                cov_table=P["cov_table"].valueAsText,
                save_opts=(None if source == mahalanobis.SRC_TABLES
                           else (_mahal_save_opts(P) or None)),
                exclude_bands=_build_exclude(P["exclude_bands"]),
                messages=messages)
            # The GP pane adds only the first output (the points) itself; add
            # any generated statistics tables explicitly.
            _tbls = [tbl for gen, tbl, _s, _k in _MAHAL_TABLE_SPECS
                     if P[gen].value and P[tbl].valueAsText]
            _writeback_dbf_tables(P, _tbls)
            _add_tables_to_map(P, _tbls, messages)
            if _pts_tmp:
                try:
                    arcpy.management.Delete(_pts_tmp)
                except Exception:
                    pass
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class MahalanobisCovariance(object):
    """Mahalanobis statistics tables from datasets -- the producer for the suite.

    Computes the mean vector, covariance matrix, inverse covariance, and/or correlation
    matrix for a set of landscape variables and writes them as tables (with embedded
    variable-order metadata) that the Raster / at Points tools consume via their
    "Existing tables" source. Statistics come from sample points or a categorical raster.
    """

    # The four output tables, in order: (engine key, parameter name, default base name).
    _OUT_SPECS = [("mean", "out_mean", "Mahalanobis_Means"),
                  ("cov", "out_cov", "Mahalanobis_Covariance"),
                  ("invcov", "out_invcov", "Mahalanobis_Inv_Covariance"),
                  ("corr", "out_corr", "Mahalanobis_Correlation")]
    # Tables defaulted on first open (the mean + covariance pair the other tools need).
    _DEFAULT_KEYS = ("mean", "cov")

    def __init__(self):
        self.label = "Calculate Statistical Matrices"
        self.description = (
            "Computes the mean vector, covariance matrix, inverse covariance matrix, "
            "and/or correlation matrix for a set of landscape variables, and writes them "
            "as tables. The mean and covariance tables can then be supplied to the "
            "Mahalanobis Raster or at Points tools through their 'Existing tables' source, "
            "so the statistics are computed once and reused. The statistics are derived "
            "from sample points or from cells of a categorical raster. Each table embeds "
            "the ordered variable list so the consuming tools can validate that the same "
            "variables are used, in the same order.")
        self.category = "Mahalanobis Tools"
        self.canRunInBackground = False
        self._auto_tables = {}

    def getParameterInfo(self):
        points = arcpy.Parameter(
            displayName="Sample points", name="points", datatype="GPFeatureLayer",
            parameterType="Optional", direction="Input")
        points.filter.list = ["Point", "Multipoint"]
        use_selected = arcpy.Parameter(
            displayName="Use only the selected points", name="use_selected",
            datatype="GPBoolean", parameterType="Optional", direction="Input")
        use_selected.value = False

        out_params = []
        for _key, name, _base in self._OUT_SPECS:
            label = {"out_mean": "Output mean vector table",
                     "out_cov": "Output covariance matrix table",
                     "out_invcov": "Output inverse covariance matrix table",
                     "out_corr": "Output correlation matrix table"}[name]
            out_params.append(arcpy.Parameter(
                displayName=label, name=name, datatype="DETable",
                parameterType="Optional", direction="Output"))

        sm, ss, cr, cf, cv, mt, ct, inv = _mahal_core_params()
        # Existing tables is not a valid source here -- this tool *produces* those
        # tables. Source first, then its inputs, then the computation options.
        ss.filter.list = [mahalanobis.SRC_POINTS, mahalanobis.SRC_CATEGORICAL]
        return [_make_raster_vars_param(), _make_poly_vars_param(),
                _make_exclude_bands_param(), ss, points, use_selected,
                cr, cf, cv, sm, inv] + out_params

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        P["sample_method"].enabled = True
        # The Bands-to-exclude control is only meaningful when a multiband raster is present.
        P["exclude_bands"].enabled = _any_multiband(P["raster_vars"])
        source = P["stats_source"].valueAsText
        is_pts = (source == mahalanobis.SRC_POINTS)
        is_cat = (source == mahalanobis.SRC_CATEGORICAL)
        P["points"].enabled = is_pts
        P["use_selected"].enabled = is_pts
        P["cat_raster"].enabled = is_cat
        P["cat_field"].enabled = is_cat
        P["cat_value"].enabled = is_cat
        # a DISABLED Field param is HIDDEN by Pro, yet a stale value
        # (a field the current cat_raster lacks) still fails Pro's
        # dependency validation -- an invisible "fix 1 parameter"
        if not is_cat and P["cat_field"].valueAsText:
            P["cat_field"].value = None
        if is_cat:
            _mahal_cat_value_filter(P)
        # The inversion method only governs the inverse-covariance table.
        P["inversion"].enabled = bool(P["out_invcov"].value)

        # Default the mean + covariance table names on first open, and keep re-defaulting
        # only while they still hold our auto value (so a name the user typed -- or cleared
        # to opt out -- is left alone).
        ws = arcpy.env.workspace or arcpy.env.scratchGDB
        for key, name, base in self._OUT_SPECS:
            if key not in self._DEFAULT_KEYS:
                continue
            p_tbl = P[name]
            cur = p_tbl.valueAsText or ""
            cur_name = os.path.splitext(os.path.basename(cur))[0]
            prev = self._auto_tables.get(key)
            if (cur == "" and prev is None) or (prev is not None and cur_name == prev):
                full = _unique_name(base, ws)
                p_tbl.value = full
                self._auto_tables[key] = os.path.splitext(os.path.basename(full))[0]
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        _mahal_messages(self, P)
        if not any(P[name].value for _key, name, _base in self._OUT_SPECS):
            P["out_mean"].setErrorMessage(
                "Specify at least one output table (mean vector, covariance matrix, "
                "inverse covariance matrix, or correlation matrix).")
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(mahalanobis)
            P = {p.name: p for p in parameters}
            source = P["stats_source"].valueAsText
            points = P["points"].valueAsText if source == mahalanobis.SRC_POINTS else None
            use_selected = bool(P["use_selected"].value)
            # unchecked: read every point the LAYER shows -- step around
            # the selection, but keep the layer's definition query
            _pts_tmp = None
            if points and not use_selected:
                try:
                    points, _pts_tmp = mahalanobis.without_selection(
                        points, "jenness_mahal_all_points")
                except Exception:
                    pass

            out_tables = {}
            for key, name, _base in self._OUT_SPECS:
                if P[name].valueAsText:
                    out_tables[key] = P[name].valueAsText

            mahalanobis.run_covariance_from_datasets(
                var_rows=_combined_var_rows(P["raster_vars"], P["poly_vars"]),
                sample_method=(P["sample_method"].valueAsText or mahalanobis.SAMPLE_EXACT),
                stats_source=source,
                out_tables=out_tables,
                inversion=P["inversion"].valueAsText,
                points=points,
                use_selected=use_selected,
                cat_raster=P["cat_raster"].valueAsText,
                cat_field=P["cat_field"].valueAsText,
                cat_value=P["cat_value"].valueAsText,
                exclude_bands=_build_exclude(P["exclude_bands"]),
                messages=messages)
            # The GP pane adds only the FIRST output table itself; add the rest.
            filled = [name for _key, name, _base in self._OUT_SPECS
                      if P[name].valueAsText]
            _writeback_dbf_tables(P, filled)
            _add_tables_to_map(P, filled[1:], messages)
            if _pts_tmp:
                try:
                    arcpy.management.Delete(_pts_tmp)
                except Exception:
                    pass
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class MahalanobisChiSquare(object):
    """Chi-square / p-value transform of a Mahalanobis squared-distance (D2) raster.

    Rescales a D2 raster to a 0-1 chi-square p-value (a similarity score). Degrees of freedom =
    number of variables; pre-filled from the input raster's metadata when our Mahalanobis
    Raster tool created it.
    """

    def __init__(self):
        self.label = "Mahalanobis Distance - Chi-Square Transform"
        self.description = (
            "Transforms a Mahalanobis squared-distance (D2) raster into a chi-square "
            "p-value raster (a 0 to 1 similarity score). For every cell, p = P(chi-square > D2) with degrees "
            "of freedom equal to the number of variables, producing a 0 to 1 surface where "
            "values near 1 indicate a close match to the reference conditions. When the "
            "input D2 raster was created by the Mahalanobis Raster tool, the degrees of "
            "freedom are read from its metadata and pre-filled.")
        self.category = "Mahalanobis Tools"
        self.canRunInBackground = False
        self._auto_out = None
        self._df_src = None

    def getParameterInfo(self):
        in_raster = arcpy.Parameter(
            displayName="Input squared-distance (D2) raster", name="in_raster",
            datatype="GPRasterLayer", parameterType="Required", direction="Input")
        df = arcpy.Parameter(
            displayName="Degrees of freedom (number of variables)", name="df",
            datatype="GPLong", parameterType="Required", direction="Input")
        out_raster = arcpy.Parameter(
            displayName="Output chi-square p-value raster", name="out_raster",
            datatype="DERasterDataset", parameterType="Required", direction="Output")
        return [in_raster, df, out_raster]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        p_in, p_df, p_out = P["in_raster"], P["df"], P["out_raster"]

        # Pre-fill df from the input raster's recorded variable count (our D2 rasters carry
        # it). Don't clobber a value the user typed -- only fill when empty or still equal
        # to the last value we auto-filled. Resolve the LAYER to its dataset path first:
        # a renamed map layer's valueAsText is the display name (or a CIMPATH), which
        # arcpy.metadata cannot open, and the pre-fill silently failed (Jeff, 2026-09-08).
        if p_in.value:
            try:
                n, _ot = mahalanobis.read_recorded_df(_resolve_raster_path(p_in))
            except Exception:
                n = None
            if n and (p_df.value in (None, "") or p_df.value == self._df_src):
                p_df.value = n
                self._df_src = n

        # Default output name "Mahalanobis_Pvalue", auto-incremented, re-defaulting while
        # the user has not renamed it.
        cur = p_out.valueAsText or ""
        cur_name = os.path.basename(cur)
        if cur_name.lower().endswith(".tif"):
            cur_name = cur_name[:-4]
        if cur == "" or cur_name == self._auto_out:
            ws = arcpy.env.workspace or arcpy.env.scratchGDB
            unique = _unique_name("Mahalanobis_Pvalue", ws)
            p_out.value = unique
            self._auto_out = os.path.basename(unique)
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        p_in, p_df = P["in_raster"], P["df"]
        if p_df.value is not None and p_df.value < 1:
            p_df.setErrorMessage(
                "Degrees of freedom must be a positive integer (the number of variables).")
        if p_in.value:
            try:
                _n, ot = mahalanobis.read_recorded_df(_resolve_raster_path(p_in))
            except Exception:
                ot = None
            if ot and ot != mahalanobis.OUT_D2:
                p_in.setWarningMessage(
                    "This raster's metadata indicates it holds '{}', not squared distance "
                    "(D2). The chi-square transform expects a D2 raster.".format(ot))
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(mahalanobis)
            P = {p.name: p for p in parameters}
            out_lyrx = mahalanobis.run_chi_square_transform(
                in_raster=(_resolve_raster_path(P["in_raster"])
                           or P["in_raster"].valueAsText),
                df=int(P["df"].value),
                out_raster=P["out_raster"].valueAsText,
                messages=messages)
            _writeback_resolved_raster(P, "out_raster")
            if out_lyrx:
                try:
                    P["out_raster"].symbology = out_lyrx
                except Exception as e:
                    messages.addWarningMessage("Could not set output symbology: {}".format(e))
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


# --------------------------------------------------------------------------- #
# Kernel Density Tools
# --------------------------------------------------------------------------- #
def _kd_default_ws(in_raster):
    """A writable geodatabase for suggested outputs: the input raster's geodatabase
    if it lives in one, otherwise the scratch geodatabase."""
    try:
        ws = os.path.dirname(arcpy.Describe(in_raster).catalogPath)
        d = arcpy.Describe(ws)
        if d.dataType in ("Workspace", "FeatureDataset") and \
                getattr(d, "workspaceType", "") in ("LocalDatabase", "RemoteDatabase"):
            return ws
    except Exception:
        pass
    return arcpy.env.scratchGDB


def _kd_basename(in_raster):
    try:
        return arcpy.Describe(in_raster).baseName
    except Exception:
        return "KernelDensity"


class KernelDensityGenerate(object):
    """Kernel Density -- a custom kernel-density surface from point features.

    Replicates Esri's Kernel Density for the quartic (default) planar case and adds
    other finite-support kernel shapes, an explicit planar/geodesic distance choice
    (forced geodesic for geographic data), and three output value types.
    """

    def __init__(self):
        self.label = "Kernel Density Enhanced"
        self.description = (
            "Creates a kernel-density surface from point features. The quartic kernel "
            "(default) reproduces the Esri Kernel Density tool; other finite-support "
            "kernel shapes (uniform, triangular, Epanechnikov, triweight, tricube, "
            "cosine -- all reaching zero at the search radius) are also offered. "
            "Distances may be planar or geodesic (geodesic is required, and forced, for "
            "geographic data). Output cell values can be densities (per a chosen area "
            "unit), expected counts, or a proportion-under-the-curve (volume) surface. "
            "If no search radius is given, a default is computed by Silverman's rule.")
        self.category = "Kernel Density Tools"
        self.canRunInBackground = False
        self._auto_out = None

    def getParameterInfo(self):
        in_features = arcpy.Parameter(
            displayName="Input point features", name="in_features",
            datatype="GPFeatureLayer", parameterType="Required", direction="Input")
        in_features.filter.list = ["Point", "Multipoint"]
        pop_field = arcpy.Parameter(
            displayName="Population field", name="population_field",
            datatype="Field", parameterType="Optional", direction="Input")
        pop_field.filter.list = ["Short", "Long", "Float", "Double"]
        pop_field.parameterDependencies = [in_features.name]
        out_raster = arcpy.Parameter(
            displayName="Output raster", name="out_raster",
            datatype="DERasterDataset", parameterType="Required", direction="Output")
        cell_size = arcpy.Parameter(
            displayName="Output cell size", name="cell_size",
            datatype="analysis_cell_size", parameterType="Optional", direction="Input")
        search_radius = arcpy.Parameter(
            displayName="Search radius (bandwidth)", name="search_radius",
            datatype="GPLinearUnit", parameterType="Optional", direction="Input")
        kernel = arcpy.Parameter(
            displayName="Kernel shape", name="kernel",
            datatype="GPString", parameterType="Required", direction="Input")
        kernel.filter.type = "ValueList"
        kernel.filter.list = [lab for lab, _ in kernel_density.KERNEL_CHOICES]
        kernel.value = kernel.filter.list[0]
        distance_method = arcpy.Parameter(
            displayName="Distance method", name="distance_method",
            datatype="GPString", parameterType="Required", direction="Input")
        distance_method.filter.type = "ValueList"
        distance_method.filter.list = [kernel_density.DIST_PLANAR, kernel_density.DIST_GEODESIC]
        distance_method.value = kernel_density.DIST_PLANAR
        out_value = arcpy.Parameter(
            displayName="Output cell values", name="out_value",
            datatype="GPString", parameterType="Required", direction="Input")
        out_value.filter.type = "ValueList"
        out_value.filter.list = list(kernel_density.OUTPUT_VALUES)
        out_value.value = kernel_density.OUTV_DENSITIES
        area_unit = arcpy.Parameter(
            displayName="Area units", name="area_unit",
            datatype="GPString", parameterType="Optional", direction="Input")
        area_unit.filter.type = "ValueList"
        area_unit.filter.list = [lab for lab, _ in kernel_density.AREA_UNITS]
        area_unit.value = "Square map units"
        return [in_features, pop_field, out_raster, cell_size, search_radius,
                kernel, distance_method, out_value, area_unit]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        inf, outr = P["in_features"], P["out_raster"]
        if inf.valueAsText and (not outr.altered or outr.valueAsText == self._auto_out):
            try:
                base = _legalize(_kd_basename(inf.valueAsText) + "_KDens")
                sug = _unique_name(base, _kd_default_ws(inf.valueAsText))
                outr.value = sug
                self._auto_out = sug
            except Exception:
                pass
        # Auto-fill Output cell size with the Esri default logic, until the user
        # types their own value (cell_size.altered).
        if inf.valueAsText and not P["cell_size"].altered:
            try:
                v = kernel_density.default_cell_size(inf.valueAsText)
                if v and v > 0:
                    P["cell_size"].value = v
            except Exception:
                pass
        # Geographic data must use geodesic distances; lock the control.
        is_geographic = False
        if inf.valueAsText:
            try:
                sr = arcpy.Describe(inf.valueAsText).spatialReference
                is_geographic = (sr is not None and sr.type == "Geographic")
            except Exception:
                is_geographic = False
        if is_geographic:
            P["distance_method"].value = kernel_density.DIST_GEODESIC
            P["distance_method"].enabled = False
        else:
            P["distance_method"].enabled = True
        # Area units apply only to the Densities output.
        P["area_unit"].enabled = (P["out_value"].value == kernel_density.OUTV_DENSITIES)
        return

    def updateMessages(self, parameters):
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(kernel_density)
            P = {p.name: p for p in parameters}
            kernel_density.run_kernel_density(
                points=P["in_features"].valueAsText,
                pop_field=P["population_field"].valueAsText,
                out_raster=P["out_raster"].valueAsText,
                cell_size=P["cell_size"].valueAsText,
                search_radius=P["search_radius"].valueAsText,
                kernel=P["kernel"].valueAsText,
                distance_method=P["distance_method"].valueAsText,
                out_value=P["out_value"].valueAsText,
                area_unit=P["area_unit"].valueAsText,
                messages=messages)
            _writeback_resolved_raster(P, "out_raster")
            lyrx = kernel_density.kd_density_lyrx(
                P["out_raster"].valueAsText, messages)
            if lyrx:
                P["out_raster"].symbology = lyrx
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


def _kd_value_kind_param():
    """'Raster cell values' for the two kernel-density post-processing tools:
    whether the input holds densities or expected counts. It matters only on
    a latitude/longitude raster (see kernel_density._volume_weights), so the
    row is shown only then."""
    p = arcpy.Parameter(
        displayName="Raster cell values (latitude/longitude rasters)",
        name="value_kind",
        datatype="GPString", parameterType="Optional", direction="Input")
    p.filter.type = "ValueList"
    p.filter.list = list(kernel_density.VALUE_KINDS)
    p.value = kernel_density.KIND_DENSITIES
    p.enabled = False
    return p


def _kd_sync_value_kind(inr, vk):
    """Show the row only for a latitude/longitude density raster, and, when
    the input raster has just changed, set it from the raster's metadata
    (Densities when the metadata does not say). Returns a note for
    updateMessages, or None."""
    if not inr.valueAsText:
        vk.enabled = False
        return None
    path = _resolve_raster_path(inr)
    try:
        geographic = arcpy.Describe(path).spatialReference.type == "Geographic"
    except Exception:
        geographic = False
    if not geographic:
        vk.enabled = False
        return None
    kind, source = kernel_density.detect_value_kind(path)
    if kind == kernel_density.KIND_PROPORTION:
        vk.enabled = False               # proportions are contoured directly
        return None
    vk.enabled = True
    # hasBeenValidated is False only on the pass where the raster itself
    # just changed: take the metadata's answer then, and leave the user's
    # later choice alone. When the metadata does not say, the value is left
    # as it stands (Densities by default) -- a scripted call that passes
    # "Expected counts" for such a raster must not be overridden.
    if not inr.hasBeenValidated and kind is not None:
        vk.value = kind
    if kind is None:
        return ("The raster's metadata does not say whether its values are "
                "densities or expected counts, so Densities is assumed. "
                "Change this if they are expected counts.")
    return None


class KernelDensityProportion(object):
    """Kernel Density to Proportion Surface -- the "volume" raster.

    Each output cell holds the share (0 to 1) of the total volume contributed
    by all cells whose density is less than or equal to its own: about 0 at the
    outer edge, 1 at the peak. Contour at 1 - X/100 for the X% isopleth.
    """

    def __init__(self):
        self.label = "Kernel Density to Proportion Surface"
        self.description = (
            "Converts a kernel-density raster into a proportion-under-the-surface "
            "(volume) raster: each cell holds the proportion (0 to 1) of the total "
            "volume contained in all cells whose density is less than or equal to "
            "that cell's density. The outer edge is near 0 and the peak is 1, so "
            "contouring the output at 0.05 or 0.50 yields the 95% or 50% home-range "
            "isopleth. On a latitude/longitude raster the cells are weighted by "
            "their true areas; zero and NoData cells are excluded.")
        self.category = "Kernel Density Tools"
        self.canRunInBackground = False
        self._auto_out = None

    def getParameterInfo(self):
        in_raster = arcpy.Parameter(
            displayName="Input kernel density raster", name="in_raster",
            datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Required", direction="Input")
        out_raster = arcpy.Parameter(
            displayName="Output proportion raster", name="out_raster",
            datatype="DERasterDataset", parameterType="Required", direction="Output")
        return [in_raster, out_raster, _kd_value_kind_param()]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        inr, outr = P["in_raster"], P["out_raster"]
        _kd_sync_value_kind(inr, P["value_kind"])
        if inr.valueAsText and (not outr.altered or outr.valueAsText == self._auto_out):
            try:
                base = _legalize(_kd_basename(inr.valueAsText) + "_Proportion")
                sug = _unique_name(base, _kd_default_ws(inr.valueAsText))
                outr.value = sug
                self._auto_out = sug
            except Exception:
                pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        vk = P["value_kind"]
        if vk.enabled and vk.valueAsText == kernel_density.KIND_DENSITIES:
            # instance state may not survive between validation passes, so
            # the note is worked out again here
            path = _resolve_raster_path(P["in_raster"])
            if path and kernel_density.detect_value_kind(path)[0] is None:
                vk.setWarningMessage(
                    "The raster's metadata does not say whether its values "
                    "are densities or expected counts, so Densities is "
                    "assumed. Change this if they are expected counts.")
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(kernel_density)
            P = {p.name: p for p in parameters}
            vk = P["value_kind"]
            kernel_density.run_proportion_surface(
                kd=_resolve_raster_path(P["in_raster"]),
                out_raster=P["out_raster"].valueAsText,
                messages=messages,
                value_kind=(vk.valueAsText if vk.enabled else None))
            _writeback_resolved_raster(P, "out_raster")
            lyrx = kernel_density.kd_density_lyrx(
                P["out_raster"].valueAsText, messages)
            if lyrx:
                P["out_raster"].symbology = lyrx
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class KernelDensityContours(object):
    """Kernel Density Probability Contours -- isopleth polylines and/or polygon areas
    at the standard home-range probabilities (5%..100% in 5% steps)."""

    def __init__(self):
        self.label = "Kernel Density Probability Contours"
        self.description = (
            "Generates probability isopleths from a kernel-density raster at the "
            "standard home-range levels (5% to 100% in 5% steps), as contour polylines "
            "and/or polygon areas. Each level's density is the threshold enclosing that "
            "percent of the total volume. Choose either or both outputs (at least one is "
            "required); polygon boundaries coincide with the polylines. Reproduces the "
            "legacy 'Probabilities' output.")
        self.category = "Kernel Density Tools"
        self.canRunInBackground = False
        self._auto = {}

    def getParameterInfo(self):
        in_raster = arcpy.Parameter(
            displayName="Input kernel density raster", name="in_raster",
            datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Required", direction="Input")
        make_lines = arcpy.Parameter(
            displayName="Create contour polylines", name="make_lines",
            datatype="GPBoolean", parameterType="Optional", direction="Input")
        make_lines.value = True
        out_lines = arcpy.Parameter(
            displayName="Output contour polylines", name="out_lines",
            datatype="DEFeatureClass", parameterType="Optional", direction="Output")
        make_polys = arcpy.Parameter(
            displayName="Create contour polygon areas", name="make_polys",
            datatype="GPBoolean", parameterType="Optional", direction="Input")
        make_polys.value = True
        out_polys = arcpy.Parameter(
            displayName="Output contour polygon areas", name="out_polys",
            datatype="DEFeatureClass", parameterType="Optional", direction="Output")
        return [in_raster, make_lines, out_lines, make_polys, out_polys,
                _kd_value_kind_param()]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        inr = P["in_raster"]
        _kd_sync_value_kind(inr, P["value_kind"])
        ws = _kd_default_ws(inr.valueAsText) if inr.valueAsText else None
        base = _kd_basename(inr.valueAsText) if inr.valueAsText else None
        for box, out, suffix in [("make_lines", "out_lines", "_Prob_Lines"),
                                 ("make_polys", "out_polys", "_Prob_Areas")]:
            on = bool(P[box].value)
            P[out].enabled = on
            if on and base and (not P[out].altered or P[out].valueAsText == self._auto.get(out)):
                try:
                    sug = _unique_name(_legalize(base + suffix), ws)
                    P[out].value = sug
                    self._auto[out] = sug
                except Exception:
                    pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        if not P["make_lines"].value and not P["make_polys"].value:
            P["make_lines"].setErrorMessage(
                "Choose at least one output: contour polylines and/or polygon areas.")
        if P["make_lines"].value and not P["out_lines"].valueAsText:
            P["out_lines"].setErrorMessage(
                "Specify an output polyline feature class (or uncheck this option).")
        if P["make_polys"].value and not P["out_polys"].valueAsText:
            P["out_polys"].setErrorMessage(
                "Specify an output polygon feature class (or uncheck this option).")
        vk = P["value_kind"]
        if vk.enabled and vk.valueAsText == kernel_density.KIND_DENSITIES:
            path = _resolve_raster_path(P["in_raster"])
            if path and kernel_density.detect_value_kind(path)[0] is None:
                vk.setWarningMessage(
                    "The raster's metadata does not say whether its values "
                    "are densities or expected counts, so Densities is "
                    "assumed. Change this if they are expected counts.")
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(kernel_density)
            P = {p.name: p for p in parameters}
            lines = P["out_lines"].valueAsText if P["make_lines"].value else None
            polys = P["out_polys"].valueAsText if P["make_polys"].value else None
            vk = P["value_kind"]
            kernel_density.run_probability_contours(
                kd=_resolve_raster_path(P["in_raster"]),
                out_lines=lines, out_polys=polys, messages=messages,
                value_kind=(vk.valueAsText if vk.enabled else None))
            for out_name, out_val in (("out_lines", lines),
                                      ("out_polys", polys)):
                if out_val:
                    lyrx = kernel_density.kd_contour_lyrx(
                        out_val, messages)
                    if lyrx:
                        P[out_name].symbology = lyrx
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class ShadowPolygons(object):
    """Create Shadow Polygons -- fading ring buffers for a cartographic shadow.

    Dissolves the input's polygons (the selected ones if the layer has a
    selection, else all of them) into one source polygon, then builds N ring
    buffers around it. Each ring carries a Transparency value that increases
    outward, so symbolizing the rings in black with per-feature transparency
    (the delivered .lyrx does this automatically) renders a soft shadow that
    makes the source features stand out.
    """

    def __init__(self):
        self.label = "Create Shadow Polygons"
        self.description = (
            "Creates concentric ring buffers around the (dissolved) polygons of a "
            "feature class, with a Transparency attribute that fades outward -- a "
            "soft black cartographic shadow behind the source features. If the "
            "input layer has selected polygons, only those are used; otherwise all "
            "polygons are dissolved into the source. The shadow has the controls "
            "of the Graphic Background tools' drop shadow: a size and spread for "
            "its soft edge, and a distance and light angle to shift it. "
            "Geographic inputs are buffered geodesically. The dissolved source "
            "polygon is included in the output with Transparency = 100 (fully "
            "transparent). The rings are approximate (the source is generalized "
            "before buffering) and intended for cartographic effect, not analysis.")
        self.category = "Cartography Tools"
        self.canRunInBackground = False
        self._auto_out = None

    def getParameterInfo(self):
        in_features = arcpy.Parameter(
            displayName="Input polygon features", name="in_features",
            datatype="GPFeatureLayer", parameterType="Required", direction="Input")
        in_features.filter.list = ["Polygon"]
        out_fc = arcpy.Parameter(
            displayName="Output shadow feature class", name="out_fc",
            datatype="DEFeatureClass", parameterType="Required", direction="Output")
        num_rings = arcpy.Parameter(
            displayName="Number of buffers", name="num_rings",
            datatype="GPLong", parameterType="Required", direction="Input")
        num_rings.value = 10
        size_value = arcpy.Parameter(
            displayName="Size of the soft edge (outermost buffer)", name="size_value",
            datatype="GPDouble", parameterType="Required", direction="Input")
        size_value.value = 0.25
        size_units = arcpy.Parameter(
            displayName="Units for the size and the distance", name="size_units",
            datatype="GPString", parameterType="Required", direction="Input")
        size_units.filter.type = "ValueList"
        size_units.filter.list = cartography_tools.SIZE_UNITS
        size_units.value = cartography_tools.SIZE_PROP_WIDTH
        min_transp = arcpy.Parameter(
            displayName="Minimum transparency (percent)", name="min_transparency",
            datatype="GPDouble", parameterType="Required", direction="Input")
        min_transp.value = 50.0
        # The drop-shadow controls of the Graphic Background tools. Their
        # defaults reproduce this tool's original behavior: no shift, and the
        # soft edge wholly outside the outline.
        distance = arcpy.Parameter(
            displayName="Shadow distance (shift away from the light)", name="distance_value",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        distance.value = 0.0
        angle = arcpy.Parameter(
            displayName="Illumination source (compass direction, 0 - 360°)", name="angle",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        angle.value = 315.0
        spread = arcpy.Parameter(
            displayName="Spread (percent of the soft edge made solid)", name="spread",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        spread.value = 50.0
        return [in_features, out_fc, num_rings, size_value, size_units, min_transp,
                distance, angle, spread]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        inf, outf = P["in_features"], P["out_fc"]
        if inf.valueAsText and (not outf.altered or outf.valueAsText == self._auto_out):
            try:
                base = _legalize(os.path.splitext(
                    os.path.basename(inf.valueAsText))[0] + "_Shadow")
                ws = arcpy.env.workspace or os.path.dirname(
                    arcpy.Describe(inf.valueAsText).catalogPath)
                sug = _unique_name(base, ws)
                outf.value = sug
                self._auto_out = sug
            except Exception:
                pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        if P["num_rings"].value is not None and P["num_rings"].value < 1:
            P["num_rings"].setErrorMessage("The number of buffers must be at least 1.")
        if P["size_value"].value is not None and P["size_value"].value <= 0:
            P["size_value"].setErrorMessage("The buffer size must be positive.")
        mt = P["min_transparency"].value
        if mt is not None and not (0 <= mt < 100):
            P["min_transparency"].setErrorMessage(
                "The minimum transparency must be at least 0 and less than 100.")
        dv = P["distance_value"].value
        if dv is not None and dv < 0:
            P["distance_value"].setErrorMessage("The shadow distance cannot be negative.")
        sp = P["spread"].value
        if sp is not None and not (0 <= sp <= 100):
            P["spread"].setErrorMessage("The spread must be between 0 and 100 percent.")
        ang = P["angle"].value
        if ang is not None and not (0 <= ang <= 360):
            P["angle"].setErrorMessage(
                "The illumination source must be a compass direction from 0 to 360.")
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(cartography_tools)
            P = {p.name: p for p in parameters}
            lyrx = cartography_tools.run_shadow_polygons(
                in_features=P["in_features"].valueAsText,
                out_fc=P["out_fc"].valueAsText,
                num_rings=P["num_rings"].value,
                size_value=P["size_value"].value,
                size_units=P["size_units"].valueAsText,
                min_transparency=P["min_transparency"].value,
                distance_value=P["distance_value"].value or 0.0,
                angle=P["angle"].value if P["angle"].value is not None else 315.0,
                spread=P["spread"].value if P["spread"].value is not None else 50.0,
                messages=messages)
            if lyrx:
                try:
                    P["out_fc"].symbology = lyrx
                except Exception:
                    pass
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class EnhancedHillshade(object):
    """Enhanced Hillshade -- geodesic-correct hillshade with optional
    hypsometric shading and cast shadows.

    Unlike the standard Esri hillshade, this tool computes gradients on
    geographic (lat/long) DEMs from true spheroidal cell dimensions at every
    row's latitude, so the shading is correct at any latitude without
    projecting the DEM first. Projected DEMs use the faster planar formulas.
    """

    def __init__(self):
        self.label = "Enhanced Hillshade"
        self.description = (
            "Computes a hillshade (shaded relief) raster from a single-band DEM. "
            "Geographic (lat/long) DEMs are handled correctly: cell dimensions are "
            "recomputed for every row from the spheroid, so the shading is accurate "
            "at any latitude without projecting first. Options include the number of "
            "gray levels (256 matches the Esri 0-255 range; fewer gives a posterized "
            "cartographic effect), hypsometric shading (darkens low elevations), "
            "vertical exaggeration, and modeled cast shadows (terrain hidden from "
            "the sun is dimmed to a chosen percentage of its unshadowed value).")
        self.category = "Cartography Tools"
        self.canRunInBackground = False
        self._auto_out = None
        self._auto_units = None

    def getParameterInfo(self):
        in_raster = arcpy.Parameter(
            displayName="Input elevation raster (single band)", name="in_raster",
            datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Required", direction="Input")
        out_raster = arcpy.Parameter(
            displayName="Output hillshade raster", name="out_raster",
            datatype="DERasterDataset", parameterType="Required", direction="Output")
        elev_units = arcpy.Parameter(
            displayName="Elevation units", name="elev_units",
            datatype="GPString", parameterType="Optional", direction="Input")
        elev_units.filter.type = "ValueList"
        elev_units.filter.list = hillshade.ELEV_UNITS
        azimuth = arcpy.Parameter(
            displayName="Azimuth to sun (0-360 degrees)", name="azimuth",
            datatype="GPDouble", parameterType="Required", direction="Input")
        azimuth.value = 315.0
        altitude = arcpy.Parameter(
            displayName="Inclination to sun (0-90 degrees)", name="altitude",
            datatype="GPDouble", parameterType="Required", direction="Input")
        altitude.value = 45.0
        levels = arcpy.Parameter(
            displayName="Hillshade gray levels (Esri hillshade = 256)", name="levels",
            datatype="GPLong", parameterType="Required", direction="Input")
        levels.value = 256
        use_hypso = arcpy.Parameter(
            displayName="Apply hypsometric shading", name="use_hypso",
            datatype="GPBoolean", parameterType="Optional", direction="Input")
        use_hypso.value = False
        hypso_strength = arcpy.Parameter(
            displayName="Hypsometric strength (0-100)", name="hypso_strength",
            datatype="GPLong", parameterType="Optional", direction="Input")
        hypso_strength.value = 50
        hypso_strength.enabled = False
        vert_exag = arcpy.Parameter(
            displayName="Vertical exaggeration factor", name="vert_exag",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        vert_exag.value = 1.0
        model_shadows = arcpy.Parameter(
            displayName="Model cast shadows", name="model_shadows",
            datatype="GPBoolean", parameterType="Optional", direction="Input")
        model_shadows.value = False
        shadow_dim = arcpy.Parameter(
            displayName="Shadow brightness (percent of unshadowed value)",
            name="shadow_dim",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        shadow_dim.value = 20.0
        shadow_dim.enabled = False
        params = [in_raster, out_raster, elev_units, azimuth, altitude, levels,
                  use_hypso, hypso_strength, vert_exag, model_shadows, shadow_dim]
        # Pre-select the choices from the last run saved with this project.
        saved = _load_tool_defaults("EnhancedHillshade")
        for p in params:
            if p.name in saved and p.name not in ("in_raster", "out_raster"):
                try:
                    p.value = saved[p.name]
                except Exception:
                    pass
        hypso_strength.enabled = bool(use_hypso.value)
        shadow_dim.enabled = bool(model_shadows.value)
        return params

    def isLicensed(self):
        return True

    def _detect_units(self, in_value):
        """(units, locked): elevation units read from the DEM, and whether the
        choice is settled automatically. Geographic DEMs are meters (legacy
        convention); otherwise a defined vertical coordinate system decides.
        Returns (None, False) when the user must choose."""
        try:
            sr = arcpy.Describe(in_value).spatialReference
        except Exception:
            return None, False
        if sr is None:
            return None, False
        if sr.type == "Geographic":
            return "Meters", True
        try:
            vcs = sr.VCS
            unit = (getattr(vcs, "linearUnitName", "") or "") if vcs else ""
            if "foot" in unit.lower():
                return "Feet", True
            if "met" in unit.lower():
                return "Meters", True
        except Exception:
            pass
        return None, False

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        inr, outr, units = P["in_raster"], P["out_raster"], P["elev_units"]
        if inr.valueAsText:
            detected, locked = self._detect_units(_resolve_raster_path(inr))
            if locked:
                if not units.altered or units.valueAsText == self._auto_units:
                    units.value = detected
                    self._auto_units = detected
                units.enabled = False
            else:
                units.enabled = True
            if not outr.altered or outr.valueAsText == self._auto_out:
                try:
                    base = _legalize(os.path.splitext(
                        os.path.basename(inr.valueAsText))[0] + "_Hillshade")
                    ws = arcpy.env.workspace or os.path.dirname(
                        arcpy.Describe(_resolve_raster_path(inr)).catalogPath)
                    sug = _unique_name(base, ws)
                    outr.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
        P["hypso_strength"].enabled = bool(P["use_hypso"].value)
        P["shadow_dim"].enabled = bool(P["model_shadows"].value)
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        inr, units = P["in_raster"], P["elev_units"]
        if inr.valueAsText:
            try:
                if arcpy.Describe(_resolve_raster_path(inr)).bandCount != 1:
                    inr.setErrorMessage(
                        "The elevation raster must be single band.")
            except Exception:
                pass
            if units.enabled and not units.valueAsText:
                units.setErrorMessage(
                    "The DEM does not specify its elevation units; choose "
                    "Meters or Feet.")
        az = P["azimuth"].value
        if az is not None and not (0 <= az <= 360):
            P["azimuth"].setErrorMessage("The azimuth must be 0 to 360 degrees.")
        alt = P["altitude"].value
        if alt is not None and not (0 <= alt <= 90):
            P["altitude"].setErrorMessage(
                "The inclination must be 0 to 90 degrees.")
        if P["levels"].value is not None and not 2 <= P["levels"].value <= 32768:
            P["levels"].setErrorMessage(
                "The number of gray levels must be between 2 and 32768.")
        st = P["hypso_strength"].value
        if P["use_hypso"].value and st is not None and not (0 <= st <= 100):
            P["hypso_strength"].setErrorMessage(
                "The hypsometric strength must be 0 to 100.")
        ex = P["vert_exag"].value
        if ex is not None and ex <= 0:
            P["vert_exag"].setErrorMessage(
                "The vertical exaggeration must be positive.")
        sd = P["shadow_dim"].value
        if P["model_shadows"].value and sd is not None and not (0 <= sd <= 100):
            P["shadow_dim"].setErrorMessage(
                "The shadow brightness must be 0 to 100 percent.")
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(hillshade)
            P = {p.name: p for p in parameters}
            out_lyrx = hillshade.run_enhanced_hillshade(
                in_raster=_resolve_raster_path(P["in_raster"]),
                out_raster=P["out_raster"].valueAsText,
                elev_units=P["elev_units"].valueAsText or "Meters",
                azimuth=P["azimuth"].value,
                altitude=P["altitude"].value,
                levels=P["levels"].value,
                use_hypso=bool(P["use_hypso"].value),
                hypso_strength=(P["hypso_strength"].value
                                if P["hypso_strength"].value is not None else 50),
                vert_exag=P["vert_exag"].value or 1.0,
                model_shadows=bool(P["model_shadows"].value),
                shadow_dim=(P["shadow_dim"].value
                            if P["shadow_dim"].value is not None else 20.0),
                messages=messages)
            _writeback_resolved_raster(P, "out_raster")
            if out_lyrx:
                try:
                    P["out_raster"].symbology = out_lyrx
                except Exception as e:
                    messages.addWarningMessage("Could not set output symbology: {}".format(e))
            # Remember the choices (not the datasets) with the project.
            _save_tool_defaults("EnhancedHillshade", {
                "elev_units": P["elev_units"].valueAsText or "Meters",
                "azimuth": P["azimuth"].value,
                "altitude": P["altitude"].value,
                "levels": P["levels"].value,
                "use_hypso": bool(P["use_hypso"].value),
                "hypso_strength": P["hypso_strength"].value,
                "vert_exag": P["vert_exag"].value,
                "model_shadows": bool(P["model_shadows"].value),
                "shadow_dim": P["shadow_dim"].value,
            })
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class MDOWHillshade(object):
    """Multi-Directional Oblique-Weighted (MDOW) hillshade -- four blended
    sun directions bring out terrain features that a single light source
    washes out (Mark 1992, USGS Open-File Report 92-422). Geodesic-correct
    in any coordinate system like Enhanced Hillshade.
    """

    def __init__(self):
        self.label = "MDOW Hillshade"
        self.description = (
            "Computes a Multi-Directional Oblique-Weighted (MDOW) hillshade from a "
            "single-band DEM (after Mark 1992, USGS Open-File Report 92-422). Four "
            "hillshades are computed with sun directions fanned -67.5, -22.5, +22.5 "
            "and +67.5 degrees around the primary illumination direction and blended "
            "per cell with sine-squared aspect weights, so every slope is lit most "
            "strongly from the directions oblique to it -- revealing terrain that a "
            "single-direction hillshade washes out. Geographic (lat/long) DEMs are "
            "handled correctly: cell dimensions are recomputed for every row from "
            "the spheroid, so the shading is accurate at any latitude without "
            "projecting first. Options include the number of gray levels, "
            "hypsometric shading (darkens low elevations), and vertical exaggeration.")
        self.category = "Cartography Tools"
        self.canRunInBackground = False
        self._auto_out = None
        self._auto_units = None

    def getParameterInfo(self):
        in_raster = arcpy.Parameter(
            displayName="Input elevation raster (single band)", name="in_raster",
            datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Required", direction="Input")
        out_raster = arcpy.Parameter(
            displayName="Output hillshade raster", name="out_raster",
            datatype="DERasterDataset", parameterType="Required", direction="Output")
        elev_units = arcpy.Parameter(
            displayName="Elevation units", name="elev_units",
            datatype="GPString", parameterType="Optional", direction="Input")
        elev_units.filter.type = "ValueList"
        elev_units.filter.list = hillshade.ELEV_UNITS
        azimuth = arcpy.Parameter(
            displayName="Primary illumination direction (0-360 degrees)",
            name="azimuth",
            datatype="GPDouble", parameterType="Required", direction="Input")
        azimuth.value = 270.0
        altitude = arcpy.Parameter(
            displayName="Inclination to sun, all directions (0-90 degrees)",
            name="altitude",
            datatype="GPDouble", parameterType="Required", direction="Input")
        altitude.value = 30.0
        levels = arcpy.Parameter(
            displayName="Hillshade gray levels (Esri hillshade = 256)", name="levels",
            datatype="GPLong", parameterType="Required", direction="Input")
        levels.value = 256
        use_hypso = arcpy.Parameter(
            displayName="Apply hypsometric shading", name="use_hypso",
            datatype="GPBoolean", parameterType="Optional", direction="Input")
        use_hypso.value = False
        hypso_strength = arcpy.Parameter(
            displayName="Hypsometric strength (0-100)", name="hypso_strength",
            datatype="GPLong", parameterType="Optional", direction="Input")
        hypso_strength.value = 50
        hypso_strength.enabled = False
        vert_exag = arcpy.Parameter(
            displayName="Vertical exaggeration factor", name="vert_exag",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        vert_exag.value = 1.0
        params = [in_raster, out_raster, elev_units, azimuth, altitude, levels,
                  use_hypso, hypso_strength, vert_exag]
        # Pre-select the choices from the last run saved with this project.
        saved = _load_tool_defaults("MDOWHillshade")
        for p in params:
            if p.name in saved and p.name not in ("in_raster", "out_raster"):
                try:
                    p.value = saved[p.name]
                except Exception:
                    pass
        hypso_strength.enabled = bool(use_hypso.value)
        return params

    def isLicensed(self):
        return True

    # Same auto-detection as Enhanced Hillshade (shared helper).
    _detect_units = EnhancedHillshade._detect_units

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        inr, outr, units = P["in_raster"], P["out_raster"], P["elev_units"]
        if inr.valueAsText:
            detected, locked = self._detect_units(_resolve_raster_path(inr))
            if locked:
                if not units.altered or units.valueAsText == self._auto_units:
                    units.value = detected
                    self._auto_units = detected
                units.enabled = False
            else:
                units.enabled = True
            if not outr.altered or outr.valueAsText == self._auto_out:
                try:
                    base = _legalize(os.path.splitext(
                        os.path.basename(inr.valueAsText))[0] + "_MDOW")
                    ws = arcpy.env.workspace or os.path.dirname(
                        arcpy.Describe(_resolve_raster_path(inr)).catalogPath)
                    sug = _unique_name(base, ws)
                    outr.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
        P["hypso_strength"].enabled = bool(P["use_hypso"].value)
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        inr, units = P["in_raster"], P["elev_units"]
        if inr.valueAsText:
            try:
                if arcpy.Describe(_resolve_raster_path(inr)).bandCount != 1:
                    inr.setErrorMessage(
                        "The elevation raster must be single band.")
            except Exception:
                pass
            if units.enabled and not units.valueAsText:
                units.setErrorMessage(
                    "The DEM does not specify its elevation units; choose "
                    "Meters or Feet.")
        az = P["azimuth"].value
        if az is not None and not (0 <= az <= 360):
            P["azimuth"].setErrorMessage(
                "The primary illumination direction must be 0 to 360 degrees.")
        alt = P["altitude"].value
        if alt is not None and not (0 <= alt <= 90):
            P["altitude"].setErrorMessage(
                "The inclination must be 0 to 90 degrees.")
        if P["levels"].value is not None and not 2 <= P["levels"].value <= 32768:
            P["levels"].setErrorMessage(
                "The number of gray levels must be between 2 and 32768.")
        st = P["hypso_strength"].value
        if P["use_hypso"].value and st is not None and not (0 <= st <= 100):
            P["hypso_strength"].setErrorMessage(
                "The hypsometric strength must be 0 to 100.")
        ex = P["vert_exag"].value
        if ex is not None and ex <= 0:
            P["vert_exag"].setErrorMessage(
                "The vertical exaggeration must be positive.")
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(hillshade)
            P = {p.name: p for p in parameters}
            out_lyrx = hillshade.run_mdow_hillshade(
                in_raster=_resolve_raster_path(P["in_raster"]),
                out_raster=P["out_raster"].valueAsText,
                elev_units=P["elev_units"].valueAsText or "Meters",
                azimuth=P["azimuth"].value,
                altitude=P["altitude"].value,
                levels=P["levels"].value,
                use_hypso=bool(P["use_hypso"].value),
                hypso_strength=(P["hypso_strength"].value
                                if P["hypso_strength"].value is not None else 50),
                vert_exag=P["vert_exag"].value or 1.0,
                messages=messages)
            _writeback_resolved_raster(P, "out_raster")
            if out_lyrx:
                try:
                    P["out_raster"].symbology = out_lyrx
                except Exception as e:
                    messages.addWarningMessage("Could not set output symbology: {}".format(e))
            # Remember the choices (not the datasets) with the project.
            _save_tool_defaults("MDOWHillshade", {
                "elev_units": P["elev_units"].valueAsText or "Meters",
                "azimuth": P["azimuth"].value,
                "altitude": P["altitude"].value,
                "levels": P["levels"].value,
                "use_hypso": bool(P["use_hypso"].value),
                "hypso_strength": P["hypso_strength"].value,
                "vert_exag": P["vert_exag"].value,
            })
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


# Static defaults for the eight Multi-Sun Hillshade sun positions: suns 1-2
# from Jeff's lab exercise (280/35 and 350/45); each later sun steps 45
# degrees clockwise from sun 2 at a 45-degree inclination.
_MULTISUN_MAX = 8
_MULTISUN_AZ_DEFAULTS = [280.0, 350.0] + [
    (350.0 + 45.0 * k) % 360.0 for k in range(1, _MULTISUN_MAX - 1)]
_MULTISUN_ALT_DEFAULTS = [35.0, 45.0] + [45.0] * (_MULTISUN_MAX - 2)


def _multisun_balanced_weights(n):
    """Balanced weights per Jeff's rule: the first n-1 weights are 100/n
    rounded to the nearest integer (half rounds up); the last is 100 minus
    the others (e.g. 3 -> [33, 33, 34]; 6 -> [17, 17, 17, 17, 17, 15])."""
    w = int(100.0 / n + 0.5)
    return [w] * (n - 1) + [100 - w * (n - 1)]


class MultiSunHillshade(object):
    """Weighted blend of standard hillshades from multiple sun positions --
    the classic Swiss multiple-light-source relief-shading strategy.
    Geodesic-correct in any coordinate system like the other hillshade tools.
    """

    def __init__(self):
        self.label = "Multi-Sun Hillshade"
        self.description = (
            "Computes a hillshade as the weighted average of standard hillshades "
            "from two to eight sun positions, each with its own azimuth, "
            "inclination, and weight. Blending several light sources brings out "
            "terrain features that a single sun washes out (the classic Swiss "
            "multiple-light-source strategy). Optional modeled cast shadows are "
            "computed separately for each sun and dimmed before the averaging; "
            "optional hypsometric shading is applied once to the averaged result. "
            "Geographic (lat/long) DEMs are handled correctly via per-row "
            "spheroidal cell dimensions.")
        self.category = "Cartography Tools"
        self.canRunInBackground = False
        self._auto_out = None
        self._auto_units = None
        self._last_n = None
        self._seen_update = False

    def getParameterInfo(self):
        in_raster = arcpy.Parameter(
            displayName="Input elevation raster (single band)", name="in_raster",
            datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Required", direction="Input")
        out_raster = arcpy.Parameter(
            displayName="Output hillshade raster", name="out_raster",
            datatype="DERasterDataset", parameterType="Required", direction="Output")
        elev_units = arcpy.Parameter(
            displayName="Elevation units", name="elev_units",
            datatype="GPString", parameterType="Optional", direction="Input")
        elev_units.filter.type = "ValueList"
        elev_units.filter.list = hillshade.ELEV_UNITS
        n_suns = arcpy.Parameter(
            displayName="Number of sun positions (2-8)", name="n_suns",
            datatype="GPLong", parameterType="Required", direction="Input")
        n_suns.filter.type = "Range"
        n_suns.filter.list = [2, _MULTISUN_MAX]
        n_suns.value = 2

        sun_params = []
        for i in range(1, _MULTISUN_MAX + 1):
            az = arcpy.Parameter(
                displayName="Sun {}: azimuth (0-360 degrees)".format(i),
                name="azimuth_{}".format(i),
                datatype="GPDouble", parameterType="Optional", direction="Input")
            az.value = _MULTISUN_AZ_DEFAULTS[i - 1]
            alt = arcpy.Parameter(
                displayName="Sun {}: inclination (0-90 degrees)".format(i),
                name="altitude_{}".format(i),
                datatype="GPDouble", parameterType="Optional", direction="Input")
            alt.value = _MULTISUN_ALT_DEFAULTS[i - 1]
            wt = arcpy.Parameter(
                displayName="Sun {}: weight (percent)".format(i),
                name="weight_{}".format(i),
                datatype="GPDouble", parameterType="Optional", direction="Input")
            sun_params.extend([az, alt, wt])

        # Pro hides disabled parameters, so the auto-calculated last weight
        # would be invisible; this always-visible text line shows it instead
        # (rewritten on every validation pass, so edits never stick).
        last_weight_info = arcpy.Parameter(
            displayName="Automatically calculated weight",
            name="last_weight_info",
            datatype="GPString", parameterType="Optional", direction="Input")

        levels = arcpy.Parameter(
            displayName="Hillshade gray levels (Esri hillshade = 256)", name="levels",
            datatype="GPLong", parameterType="Required", direction="Input")
        levels.value = 256
        use_hypso = arcpy.Parameter(
            displayName="Apply hypsometric shading", name="use_hypso",
            datatype="GPBoolean", parameterType="Optional", direction="Input")
        use_hypso.value = False
        hypso_strength = arcpy.Parameter(
            displayName="Hypsometric strength (0-100)", name="hypso_strength",
            datatype="GPLong", parameterType="Optional", direction="Input")
        hypso_strength.value = 50
        hypso_strength.enabled = False
        vert_exag = arcpy.Parameter(
            displayName="Vertical exaggeration factor", name="vert_exag",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        vert_exag.value = 1.0
        model_shadows = arcpy.Parameter(
            displayName="Model cast shadows (per sun, before averaging)",
            name="model_shadows",
            datatype="GPBoolean", parameterType="Optional", direction="Input")
        model_shadows.value = False
        shadow_dim = arcpy.Parameter(
            displayName="Shadow brightness (percent of unshadowed value)",
            name="shadow_dim",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        shadow_dim.value = 20.0
        shadow_dim.enabled = False

        params = ([in_raster, out_raster, elev_units, n_suns] + sun_params +
                  [last_weight_info, levels, use_hypso, hypso_strength,
                   vert_exag, model_shadows, shadow_dim])
        # Pre-select the choices from the last run saved with this project.
        saved = _load_tool_defaults("MultiSunHillshade")
        for p in params:
            if p.name in saved and p.name not in ("in_raster", "out_raster"):
                try:
                    p.value = saved[p.name]
                except Exception:
                    pass
        hypso_strength.enabled = bool(use_hypso.value)
        shadow_dim.enabled = bool(model_shadows.value)
        # Show the right sun rows for the (possibly restored) count, with
        # balanced weights where none were saved.
        n = self._sun_count(n_suns.value)
        self._last_n = n
        by_name = {p.name: p for p in params}
        weights = _multisun_balanced_weights(n)
        for i in range(1, _MULTISUN_MAX + 1):
            on = i <= n
            by_name["azimuth_{}".format(i)].enabled = on
            by_name["altitude_{}".format(i)].enabled = on
            wt = by_name["weight_{}".format(i)]
            wt.enabled = on and i < n
            if on and wt.value is None:
                wt.value = weights[i - 1]
        self._sync_last_weight(by_name, n)
        return params

    @staticmethod
    def _sun_count(value):
        try:
            return max(2, min(_MULTISUN_MAX, int(value)))
        except Exception:
            return 2

    @staticmethod
    def _sync_last_weight(P, n):
        """Last enabled weight = 100 - sum of the editable ones (never below
        0), mirrored into the always-visible info line (Pro hides the disabled
        weight parameter itself)."""
        others = 0.0
        for i in range(1, n):
            v = P["weight_{}".format(i)].value
            others += float(v) if v is not None else 0.0
        last = P["weight_{}".format(n)]
        last.value = max(0.0, round(100.0 - others, 6))
        last.enabled = False
        info = P.get("last_weight_info")
        if info is not None:
            info.value = ("Sun {}: weight (percent) automatically calculated "
                          "as {:g}".format(n, last.value))

    def isLicensed(self):
        return True

    # Same auto-detection as Enhanced Hillshade (shared helper).
    _detect_units = EnhancedHillshade._detect_units

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        inr, outr, units = P["in_raster"], P["out_raster"], P["elev_units"]
        if inr.valueAsText:
            detected, locked = self._detect_units(_resolve_raster_path(inr))
            if locked:
                if not units.altered or units.valueAsText == self._auto_units:
                    units.value = detected
                    self._auto_units = detected
                units.enabled = False
            else:
                units.enabled = True
            if not outr.altered or outr.valueAsText == self._auto_out:
                try:
                    base = _legalize(os.path.splitext(
                        os.path.basename(inr.valueAsText))[0] + "_MultiSun")
                    ws = arcpy.env.workspace or os.path.dirname(
                        arcpy.Describe(_resolve_raster_path(inr)).catalogPath)
                    sug = _unique_name(base, ws)
                    outr.value = sug
                    self._auto_out = sug
                except Exception:
                    pass

        n = self._sun_count(P["n_suns"].value)
        if n != self._last_n:
            # The count changed: show that many sun rows. Re-balance the
            # weights only on a live dialog interaction -- the FIRST
            # validation pass on a fresh instance is a scripted call (or
            # ModelBuilder) arriving with every value already set, and its
            # weights must be preserved.
            rebalance = self._seen_update
            self._last_n = n
            weights = _multisun_balanced_weights(n)
            for i in range(1, _MULTISUN_MAX + 1):
                on = i <= n
                P["azimuth_{}".format(i)].enabled = on
                P["altitude_{}".format(i)].enabled = on
                wt = P["weight_{}".format(i)]
                wt.enabled = on and i < n
                if on and (rebalance or wt.value is None):
                    wt.value = weights[i - 1]
        self._sync_last_weight(P, n)
        self._seen_update = True

        P["hypso_strength"].enabled = bool(P["use_hypso"].value)
        P["shadow_dim"].enabled = bool(P["model_shadows"].value)
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        inr, units = P["in_raster"], P["elev_units"]
        if inr.valueAsText:
            try:
                if arcpy.Describe(_resolve_raster_path(inr)).bandCount != 1:
                    inr.setErrorMessage(
                        "The elevation raster must be single band.")
            except Exception:
                pass
            if units.enabled and not units.valueAsText:
                units.setErrorMessage(
                    "The DEM does not specify its elevation units; choose "
                    "Meters or Feet.")
        n = self._sun_count(P["n_suns"].value)
        others = 0.0
        for i in range(1, n + 1):
            az = P["azimuth_{}".format(i)]
            if az.value is None:
                az.setErrorMessage("Enter an azimuth for sun {}.".format(i))
            elif not (0 <= az.value <= 360):
                az.setErrorMessage("The azimuth must be 0 to 360 degrees.")
            alt = P["altitude_{}".format(i)]
            if alt.value is None:
                alt.setErrorMessage("Enter an inclination for sun {}.".format(i))
            elif not (0 <= alt.value <= 90):
                alt.setErrorMessage("The inclination must be 0 to 90 degrees.")
            if i < n:
                wt = P["weight_{}".format(i)]
                if wt.value is None:
                    wt.setErrorMessage("Enter a weight for sun {}.".format(i))
                elif not (0 <= wt.value <= 100):
                    wt.setErrorMessage("Each weight must be 0 to 100 percent.")
                else:
                    others += float(wt.value)
        if others > 100.0 + 1e-9:
            P["weight_{}".format(n - 1)].setErrorMessage(
                "The weights of suns 1 to {} total {:g} percent, leaving "
                "nothing for sun {}. Weights must total 100.".format(
                    n - 1, others, n))
        if P["levels"].value is not None and not 2 <= P["levels"].value <= 32768:
            P["levels"].setErrorMessage(
                "The number of gray levels must be between 2 and 32768.")
        st = P["hypso_strength"].value
        if P["use_hypso"].value and st is not None and not (0 <= st <= 100):
            P["hypso_strength"].setErrorMessage(
                "The hypsometric strength must be 0 to 100.")
        ex = P["vert_exag"].value
        if ex is not None and ex <= 0:
            P["vert_exag"].setErrorMessage(
                "The vertical exaggeration must be positive.")
        sd = P["shadow_dim"].value
        if P["model_shadows"].value and sd is not None and not (0 <= sd <= 100):
            P["shadow_dim"].setErrorMessage(
                "The shadow brightness must be 0 to 100 percent.")
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(hillshade)
            P = {p.name: p for p in parameters}
            n = self._sun_count(P["n_suns"].value)
            suns = []
            for i in range(1, n + 1):
                suns.append((P["azimuth_{}".format(i)].value,
                             P["altitude_{}".format(i)].value,
                             P["weight_{}".format(i)].value or 0.0))
            out_lyrx = hillshade.run_multisun_hillshade(
                in_raster=_resolve_raster_path(P["in_raster"]),
                out_raster=P["out_raster"].valueAsText,
                elev_units=P["elev_units"].valueAsText or "Meters",
                suns=suns,
                levels=P["levels"].value,
                use_hypso=bool(P["use_hypso"].value),
                hypso_strength=(P["hypso_strength"].value
                                if P["hypso_strength"].value is not None else 50),
                vert_exag=P["vert_exag"].value or 1.0,
                model_shadows=bool(P["model_shadows"].value),
                shadow_dim=(P["shadow_dim"].value
                            if P["shadow_dim"].value is not None else 20.0),
                messages=messages)
            _writeback_resolved_raster(P, "out_raster")
            if out_lyrx:
                try:
                    P["out_raster"].symbology = out_lyrx
                except Exception as e:
                    messages.addWarningMessage("Could not set output symbology: {}".format(e))
            # Remember the choices (not the datasets) with the project.
            saved = {"elev_units": P["elev_units"].valueAsText or "Meters",
                     "n_suns": n,
                     "levels": P["levels"].value,
                     "use_hypso": bool(P["use_hypso"].value),
                     "hypso_strength": P["hypso_strength"].value,
                     "vert_exag": P["vert_exag"].value,
                     "model_shadows": bool(P["model_shadows"].value),
                     "shadow_dim": P["shadow_dim"].value}
            for i in range(1, _MULTISUN_MAX + 1):
                for stem in ("azimuth", "altitude", "weight"):
                    name = "{}_{}".format(stem, i)
                    saved[name] = P[name].value
            _save_tool_defaults("MultiSunHillshade", saved)
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class BlurredHillshade(object):
    """Blurred (smoothed) hillshade -- the softening component of the Swiss
    method: either the DEM is blurred before shading (default; generalizes
    the terrain) or the finished hillshade image is blurred after shading.
    Geodesic-correct in any coordinate system like the other hillshade tools.
    """

    def __init__(self):
        self.label = "Blurred Hillshade"
        self.description = (
            "Computes a deliberately softened (blurred) hillshade from a "
            "single-band DEM -- the blurring component of the classic Swiss "
            "method of relief presentation. A circular blur of a user-chosen "
            "radius (cells, meters, kilometers, feet, or miles; linear radii "
            "are sized per row on the spheroid for geographic DEMs) is applied "
            "either to the DEM before shading (default; de-emphasizes small "
            "terrain features) or to the finished hillshade image. All the "
            "Enhanced Hillshade options are available: gray levels, "
            "hypsometric shading, vertical exaggeration, and modeled cast "
            "shadows.")
        self.category = "Cartography Tools"
        self.canRunInBackground = False
        self._auto_out = None
        self._auto_units = None

    def getParameterInfo(self):
        in_raster = arcpy.Parameter(
            displayName="Input elevation raster (single band)", name="in_raster",
            datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Required", direction="Input")
        out_raster = arcpy.Parameter(
            displayName="Output hillshade raster", name="out_raster",
            datatype="DERasterDataset", parameterType="Required", direction="Output")
        elev_units = arcpy.Parameter(
            displayName="Elevation units", name="elev_units",
            datatype="GPString", parameterType="Optional", direction="Input")
        elev_units.filter.type = "ValueList"
        elev_units.filter.list = hillshade.ELEV_UNITS
        blur_radius = arcpy.Parameter(
            displayName="Blur radius", name="blur_radius",
            datatype="GPDouble", parameterType="Required", direction="Input")
        blur_radius.value = 10.0
        radius_units = arcpy.Parameter(
            displayName="Blur radius units", name="radius_units",
            datatype="GPString", parameterType="Required", direction="Input")
        radius_units.filter.type = "ValueList"
        radius_units.filter.list = hillshade.RADIUS_UNITS
        radius_units.value = "Cells"
        blur_target = arcpy.Parameter(
            displayName="What to blur", name="blur_target",
            datatype="GPString", parameterType="Required", direction="Input")
        blur_target.filter.type = "ValueList"
        blur_target.filter.list = hillshade.BLUR_TARGETS
        blur_target.value = hillshade.BLUR_TARGETS[0]
        kernel = arcpy.Parameter(
            displayName="Kernel weighting", name="kernel",
            datatype="GPString", parameterType="Required", direction="Input")
        kernel.filter.type = "ValueList"
        kernel.filter.list = hillshade.BLUR_KERNELS
        kernel.value = "Average"
        azimuth = arcpy.Parameter(
            displayName="Azimuth to sun (0-360 degrees)", name="azimuth",
            datatype="GPDouble", parameterType="Required", direction="Input")
        azimuth.value = 315.0
        altitude = arcpy.Parameter(
            displayName="Inclination to sun (0-90 degrees)", name="altitude",
            datatype="GPDouble", parameterType="Required", direction="Input")
        altitude.value = 45.0
        levels = arcpy.Parameter(
            displayName="Hillshade gray levels (Esri hillshade = 256)", name="levels",
            datatype="GPLong", parameterType="Required", direction="Input")
        levels.value = 256
        use_hypso = arcpy.Parameter(
            displayName="Apply hypsometric shading", name="use_hypso",
            datatype="GPBoolean", parameterType="Optional", direction="Input")
        use_hypso.value = False
        hypso_strength = arcpy.Parameter(
            displayName="Hypsometric strength (0-100)", name="hypso_strength",
            datatype="GPLong", parameterType="Optional", direction="Input")
        hypso_strength.value = 50
        hypso_strength.enabled = False
        vert_exag = arcpy.Parameter(
            displayName="Vertical exaggeration factor", name="vert_exag",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        vert_exag.value = 1.0
        model_shadows = arcpy.Parameter(
            displayName="Model cast shadows", name="model_shadows",
            datatype="GPBoolean", parameterType="Optional", direction="Input")
        model_shadows.value = False
        shadow_dim = arcpy.Parameter(
            displayName="Shadow brightness (percent of unshadowed value)",
            name="shadow_dim",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        shadow_dim.value = 20.0
        shadow_dim.enabled = False
        params = [in_raster, out_raster, elev_units, blur_radius, radius_units,
                  blur_target, kernel, azimuth, altitude, levels,
                  use_hypso, hypso_strength, vert_exag, model_shadows,
                  shadow_dim]
        # Pre-select the choices from the last run saved with this project.
        saved = _load_tool_defaults("BlurredHillshade")
        for p in params:
            if p.name in saved and p.name not in ("in_raster", "out_raster"):
                try:
                    p.value = saved[p.name]
                except Exception:
                    pass
        hypso_strength.enabled = bool(use_hypso.value)
        shadow_dim.enabled = bool(model_shadows.value)
        return params

    def isLicensed(self):
        return True

    # Same auto-detection as Enhanced Hillshade (shared helper).
    _detect_units = EnhancedHillshade._detect_units

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        inr, outr, units = P["in_raster"], P["out_raster"], P["elev_units"]
        if inr.valueAsText:
            detected, locked = self._detect_units(_resolve_raster_path(inr))
            if locked:
                if not units.altered or units.valueAsText == self._auto_units:
                    units.value = detected
                    self._auto_units = detected
                units.enabled = False
            else:
                units.enabled = True
            if not outr.altered or outr.valueAsText == self._auto_out:
                try:
                    base = _legalize(os.path.splitext(
                        os.path.basename(inr.valueAsText))[0] + "_Blurred")
                    ws = arcpy.env.workspace or os.path.dirname(
                        arcpy.Describe(_resolve_raster_path(inr)).catalogPath)
                    sug = _unique_name(base, ws)
                    outr.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
        P["hypso_strength"].enabled = bool(P["use_hypso"].value)
        P["shadow_dim"].enabled = bool(P["model_shadows"].value)
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        inr, units = P["in_raster"], P["elev_units"]
        if inr.valueAsText:
            try:
                if arcpy.Describe(_resolve_raster_path(inr)).bandCount != 1:
                    inr.setErrorMessage(
                        "The elevation raster must be single band.")
            except Exception:
                pass
            if units.enabled and not units.valueAsText:
                units.setErrorMessage(
                    "The DEM does not specify its elevation units; choose "
                    "Meters or Feet.")
        br = P["blur_radius"].value
        if br is not None and br <= 0:
            P["blur_radius"].setErrorMessage("The blur radius must be positive.")
        az = P["azimuth"].value
        if az is not None and not (0 <= az <= 360):
            P["azimuth"].setErrorMessage("The azimuth must be 0 to 360 degrees.")
        alt = P["altitude"].value
        if alt is not None and not (0 <= alt <= 90):
            P["altitude"].setErrorMessage(
                "The inclination must be 0 to 90 degrees.")
        if P["levels"].value is not None and not 2 <= P["levels"].value <= 32768:
            P["levels"].setErrorMessage(
                "The number of gray levels must be between 2 and 32768.")
        st = P["hypso_strength"].value
        if P["use_hypso"].value and st is not None and not (0 <= st <= 100):
            P["hypso_strength"].setErrorMessage(
                "The hypsometric strength must be 0 to 100.")
        ex = P["vert_exag"].value
        if ex is not None and ex <= 0:
            P["vert_exag"].setErrorMessage(
                "The vertical exaggeration must be positive.")
        sd = P["shadow_dim"].value
        if P["model_shadows"].value and sd is not None and not (0 <= sd <= 100):
            P["shadow_dim"].setErrorMessage(
                "The shadow brightness must be 0 to 100 percent.")
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(hillshade)
            P = {p.name: p for p in parameters}
            out_lyrx = hillshade.run_blurred_hillshade(
                in_raster=_resolve_raster_path(P["in_raster"]),
                out_raster=P["out_raster"].valueAsText,
                elev_units=P["elev_units"].valueAsText or "Meters",
                azimuth=P["azimuth"].value,
                altitude=P["altitude"].value,
                levels=P["levels"].value,
                use_hypso=bool(P["use_hypso"].value),
                hypso_strength=(P["hypso_strength"].value
                                if P["hypso_strength"].value is not None else 50),
                vert_exag=P["vert_exag"].value or 1.0,
                model_shadows=bool(P["model_shadows"].value),
                shadow_dim=(P["shadow_dim"].value
                            if P["shadow_dim"].value is not None else 20.0),
                blur_radius=P["blur_radius"].value,
                radius_units=P["radius_units"].valueAsText or "Cells",
                blur_target=P["blur_target"].valueAsText or None,
                kernel=P["kernel"].valueAsText or "Average",
                messages=messages)
            _writeback_resolved_raster(P, "out_raster")
            if out_lyrx:
                try:
                    P["out_raster"].symbology = out_lyrx
                except Exception as e:
                    messages.addWarningMessage("Could not set output symbology: {}".format(e))
            # Remember the choices (not the datasets) with the project.
            _save_tool_defaults("BlurredHillshade", {
                "elev_units": P["elev_units"].valueAsText or "Meters",
                "blur_radius": P["blur_radius"].value,
                "radius_units": P["radius_units"].valueAsText,
                "blur_target": P["blur_target"].valueAsText,
                "kernel": P["kernel"].valueAsText,
                "azimuth": P["azimuth"].value,
                "altitude": P["altitude"].value,
                "levels": P["levels"].value,
                "use_hypso": bool(P["use_hypso"].value),
                "hypso_strength": P["hypso_strength"].value,
                "vert_exag": P["vert_exag"].value,
                "model_shadows": bool(P["model_shadows"].value),
                "shadow_dim": P["shadow_dim"].value,
            })
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class SimpleHypsometricShading(object):
    """Composes a hypsometric-shading GROUP LAYER from a DEM and an existing
    hillshade -- no new dataset is created. The DEM sits on top, stretched
    black (lowest elevation) to white at a user-set transparency, over the
    hillshade. The group layer is plain layers the user can freely modify.
    """

    def __init__(self):
        self.label = "Simple Hypsometric Shading"
        self.description = (
            "Creates a group layer that drapes a DEM over an existing hillshade "
            "for a classic hypsometric-shading (elevation-tinted relief) effect: "
            "the DEM is symbolized with a black-to-white stretch (black at the "
            "lowest elevation) and set to a chosen transparency, on top of the "
            "hillshade. No new dataset is created -- the group layer simply "
            "references the two existing rasters, and every part of it (ramp, "
            "transparency, layer order) remains freely editable afterward.")
        self.category = "Cartography Tools"
        self.canRunInBackground = False
        self._auto_name = None

    def getParameterInfo(self):
        in_dem = arcpy.Parameter(
            displayName="Input elevation raster (single band)", name="in_dem",
            datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Required", direction="Input")
        in_hillshade = arcpy.Parameter(
            displayName="Input hillshade raster", name="in_hillshade",
            datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Required", direction="Input")
        transparency = arcpy.Parameter(
            displayName="DEM layer transparency (0-100 percent)",
            name="transparency",
            datatype="GPLong", parameterType="Required", direction="Input")
        transparency.value = 50
        blend_mode = arcpy.Parameter(
            displayName="Layer blend mode (DEM layer)", name="blend_mode",
            datatype="GPString", parameterType="Optional", direction="Input")
        blend_mode.filter.type = "ValueList"
        blend_mode.filter.list = cartography_tools.BLEND_MODE_NAMES
        blend_mode.value = "Normal"
        group_name = arcpy.Parameter(
            displayName="Group layer name", name="group_name",
            datatype="GPString", parameterType="Optional", direction="Input")
        out_group = arcpy.Parameter(
            displayName="Output group layer", name="out_group",
            datatype="GPGroupLayer", parameterType="Derived", direction="Output")
        params = [in_dem, in_hillshade, transparency, blend_mode, group_name,
                  out_group]
        # Pre-select the choices from the last run saved with this project.
        saved = _load_tool_defaults("SimpleHypsometricShading")
        for p, key in ((transparency, "transparency"), (blend_mode, "blend_mode")):
            if key in saved:
                try:
                    p.value = saved[key]
                except Exception:
                    pass
        return params

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        dem, name = P["in_dem"], P["group_name"]
        if dem.valueAsText and (not name.altered or
                                name.valueAsText == self._auto_name):
            try:
                base = os.path.splitext(
                    os.path.basename(arcpy.Describe(
                        _resolve_raster_path(dem)).catalogPath))[0]
                sug = "{} Hypsometric Shading".format(base)
                name.value = sug
                self._auto_name = sug
            except Exception:
                pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        dem = P["in_dem"]
        if dem.valueAsText:
            try:
                if arcpy.Describe(_resolve_raster_path(dem)).bandCount != 1:
                    dem.setErrorMessage(
                        "The elevation raster must be single band.")
            except Exception:
                pass
        tr = P["transparency"].value
        if tr is not None and not (0 <= tr <= 100):
            P["transparency"].setErrorMessage(
                "The transparency must be 0 to 100 percent.")
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(cartography_tools)
            P = {p.name: p for p in parameters}
            lyrx = cartography_tools.run_simple_hypso_shading(
                dem=_resolve_raster_path(P["in_dem"]),
                hillshade=_resolve_raster_path(P["in_hillshade"]),
                transparency=P["transparency"].value,
                blend_mode=P["blend_mode"].valueAsText or "Normal",
                group_name=P["group_name"].valueAsText or None,
                messages=messages)
            P["out_group"].value = lyrx
            # Remember the choices (not the datasets) with the project.
            _save_tool_defaults("SimpleHypsometricShading", {
                "transparency": P["transparency"].value,
                "blend_mode": P["blend_mode"].valueAsText or "Normal",
            })
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class SurfaceAreaRatio(object):
    """Surface Area and Ratio -- the 8-triangle surface-area method of
    Jenness (2004, Wildlife Society Bulletin 32:829-839), with three optional
    outputs (surface area, surface ratio, flat area; at least one required)
    and a choice of corner-interpolation method.
    """

    def __init__(self):
        self.label = "Surface Area and Ratio"
        self.description = (
            "Calculates the three-dimensional surface area of the terrain within "
            "each cell of a DEM using the 8-triangle method of Jenness (2004, "
            "Wildlife Society Bulletin 32:829-839), plus the surface ratio "
            "(surface area / flat area, a roughness index) and the planimetric "
            "(flat) cell area. Choose any combination of the three outputs. "
            "Geographic (lat/long) DEMs are handled correctly: all distances and "
            "cell areas are computed per row on the spheroid. Corner elevations "
            "may be interpolated with the original diagonal-midpoint method or "
            "with the more accurate 4-cell corner average.")
        self.category = "Topographic Analysis Tools"
        self.canRunInBackground = False
        self._auto_units = None

    def getParameterInfo(self):
        in_raster = arcpy.Parameter(
            displayName="Input elevation raster (single band)", name="in_raster",
            datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Required", direction="Input")
        out_area = arcpy.Parameter(
            displayName="Output surface area raster (optional)", name="out_area",
            datatype="DERasterDataset", parameterType="Optional",
            direction="Output")
        area_units = arcpy.Parameter(
            displayName="Surface area units", name="area_units",
            datatype="GPString", parameterType="Optional", direction="Input")
        area_units.filter.type = "ValueList"
        area_units.filter.list = topographic_tools.AREA_UNITS
        area_units.value = "Sq. Meters"
        out_ratio = arcpy.Parameter(
            displayName="Output surface ratio raster (optional)", name="out_ratio",
            datatype="DERasterDataset", parameterType="Optional",
            direction="Output")
        out_flat = arcpy.Parameter(
            displayName="Output flat area raster (optional)", name="out_flat",
            datatype="DERasterDataset", parameterType="Optional",
            direction="Output")
        flat_units = arcpy.Parameter(
            displayName="Flat area units", name="flat_units",
            datatype="GPString", parameterType="Optional", direction="Input")
        flat_units.filter.type = "ValueList"
        flat_units.filter.list = topographic_tools.AREA_UNITS
        flat_units.value = "Sq. Meters"
        elev_units = arcpy.Parameter(
            displayName="Elevation units", name="elev_units",
            datatype="GPString", parameterType="Optional", direction="Input")
        elev_units.filter.type = "ValueList"
        elev_units.filter.list = hillshade.ELEV_UNITS
        corner_method = arcpy.Parameter(
            displayName="Corner elevation interpolation", name="corner_method",
            datatype="GPString", parameterType="Required", direction="Input")
        corner_method.filter.type = "ValueList"
        corner_method.filter.list = topographic_tools.CORNER_METHODS
        corner_method.value = topographic_tools.CORNER_METHODS[0]
        detrend, detrend_radius, detrend_units = _detrend_params()
        params = [in_raster, out_area, area_units, out_ratio, out_flat,
                  flat_units, elev_units, corner_method,
                  detrend, detrend_radius, detrend_units]
        # Pre-select the choices from the last run saved with this project.
        saved = _load_tool_defaults("SurfaceAreaRatio")
        for p in (area_units, flat_units, elev_units, corner_method,
                  detrend, detrend_radius, detrend_units):
            if p.name in saved:
                try:
                    p.value = saved[p.name]
                except Exception:
                    pass
        return params

    def isLicensed(self):
        return True

    # Same auto-detection as Enhanced Hillshade (shared helper).
    _detect_units = EnhancedHillshade._detect_units

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        inr, units = P["in_raster"], P["elev_units"]
        if inr.valueAsText:
            detected, locked = self._detect_units(inr.valueAsText)
            if locked:
                if not units.altered or units.valueAsText == self._auto_units:
                    units.value = detected
                    self._auto_units = detected
                units.enabled = False
            else:
                units.enabled = True
        P["area_units"].enabled = bool(P["out_area"].valueAsText)
        P["flat_units"].enabled = bool(P["out_flat"].valueAsText)
        # Detrending changes the elevation surface, so it affects the surface
        # AREA and (the meaningful one) the surface RATIO = Dilts's SAPR-L, but
        # NOT the flat area (planimetric, elevation-independent). Offer it only
        # when a surface-area or surface-ratio output is requested.
        has_metric = bool(P["out_area"].valueAsText or P["out_ratio"].valueAsText)
        P["detrend"].enabled = has_metric
        on = has_metric and bool(P["detrend"].value)
        P["detrend_radius"].enabled = on
        P["detrend_units"].enabled = on
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        inr, units = P["in_raster"], P["elev_units"]
        if inr.valueAsText:
            try:
                if arcpy.Describe(inr.valueAsText).bandCount != 1:
                    inr.setErrorMessage(
                        "The elevation raster must be single band.")
            except Exception:
                pass
            if units.enabled and not units.valueAsText:
                units.setErrorMessage(
                    "The DEM does not specify its elevation units; choose "
                    "Meters or Feet.")
        if not (P["out_area"].valueAsText or P["out_ratio"].valueAsText or
                P["out_flat"].valueAsText):
            P["out_area"].setErrorMessage(
                "Specify at least one output raster (surface area, surface "
                "ratio, or flat area).")
        _detrend_check(P)
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(topographic_tools)
            P = {p.name: p for p in parameters}
            delivered, lyrx = topographic_tools.run_surface_area(
                in_raster=P["in_raster"].valueAsText,
                out_area=P["out_area"].valueAsText or None,
                out_ratio=P["out_ratio"].valueAsText or None,
                out_flat=P["out_flat"].valueAsText or None,
                elev_units=P["elev_units"].valueAsText or "Meters",
                area_units=P["area_units"].valueAsText or "Sq. Meters",
                flat_units=P["flat_units"].valueAsText or "Sq. Meters",
                corner_method=P["corner_method"].valueAsText or None,
                detrend=bool(P["detrend"].value),
                detrend_radius=P["detrend_radius"].value or 1.5,
                detrend_units=P["detrend_units"].valueAsText or "Cells",
                messages=messages)
            delivered = delivered or {}
            lyrx = lyrx or {}
            # A folder output without an extension is delivered as .tif; point
            # the output parameters at the real datasets so Pro adds those.
            for key, pname in (("area", "out_area"), ("ratio", "out_ratio"),
                               ("flat", "out_flat")):
                actual = delivered.get(key)
                if actual and P[pname].valueAsText and \
                        actual != P[pname].valueAsText:
                    try:
                        P[pname].value = actual
                    except Exception:
                        pass
                if lyrx.get(key):
                    try:
                        P[pname].symbology = lyrx[key]
                    except Exception as e:
                        messages.addWarningMessage(
                            "Could not set output symbology: {}".format(e))
            # Remember the choices (not the datasets) with the project.
            _save_tool_defaults("SurfaceAreaRatio", {
                "area_units": P["area_units"].valueAsText,
                "flat_units": P["flat_units"].valueAsText,
                "elev_units": P["elev_units"].valueAsText,
                "corner_method": P["corner_method"].valueAsText,
                "detrend": bool(P["detrend"].value),
                "detrend_radius": P["detrend_radius"].value,
                "detrend_units": P["detrend_units"].valueAsText,
            })
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class VRM(object):
    """Vector Ruggedness Measure -- terrain roughness from the 3-D dispersion
    of unit vectors orthogonal to the surface (Sappington et al. 2007),
    the spherical analog of Fisher's (1993) circular variance.
    """

    def __init__(self):
        self.label = "Vector Ruggedness Measure (VRM)"
        self.description = (
            "Computes the Vector Ruggedness Measure (VRM), a topographic "
            "roughness index (Sappington et al. 2007) that quantifies the "
            "three-dimensional dispersion of the vectors orthogonal to the "
            "terrain surface within a circular neighborhood of each cell -- "
            "the spherical analog of circular variance (Fisher 1993). Unlike "
            "slope alone, VRM distinguishes steep-but-even terrain from "
            "steep, broken terrain. Values range from 0 (flat and/or "
            "uniformly sloped) to 1 (maximally rugged).")
        self.category = "Topographic Analysis Tools"
        self.canRunInBackground = False
        self._auto_out = None
        self._auto_units = None

    def getParameterInfo(self):
        in_raster = arcpy.Parameter(
            displayName="Input elevation raster (single band)", name="in_raster",
            datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Required", direction="Input")
        out_raster = arcpy.Parameter(
            displayName="Output VRM raster", name="out_raster",
            datatype="DERasterDataset", parameterType="Required", direction="Output")
        elev_units = arcpy.Parameter(
            displayName="Elevation units", name="elev_units",
            datatype="GPString", parameterType="Optional", direction="Input")
        elev_units.filter.type = "ValueList"
        elev_units.filter.list = hillshade.ELEV_UNITS
        radius = arcpy.Parameter(
            displayName="Neighborhood radius", name="radius",
            datatype="GPDouble", parameterType="Required", direction="Input")
        radius.value = 1.5
        radius_units = arcpy.Parameter(
            displayName="Neighborhood radius units", name="radius_units",
            datatype="GPString", parameterType="Required", direction="Input")
        radius_units.filter.type = "ValueList"
        radius_units.filter.list = topographic_tools.RADIUS_UNITS
        radius_units.value = "Cells"
        detrend, detrend_radius, detrend_units = _detrend_params()
        params = [in_raster, out_raster, elev_units, radius, radius_units,
                  detrend, detrend_radius, detrend_units]
        # Pre-select the choices from the last run saved with this project.
        saved = _load_tool_defaults("VRM")
        for p in (radius, radius_units, elev_units,
                  detrend, detrend_radius, detrend_units):
            if p.name in saved:
                try:
                    p.value = saved[p.name]
                except Exception:
                    pass
        return params

    def isLicensed(self):
        return True

    # Same auto-detection as Enhanced Hillshade (shared helper).
    _detect_units = EnhancedHillshade._detect_units

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        inr, outr, units = P["in_raster"], P["out_raster"], P["elev_units"]
        if inr.valueAsText:
            detected, locked = self._detect_units(inr.valueAsText)
            if locked:
                if not units.altered or units.valueAsText == self._auto_units:
                    units.value = detected
                    self._auto_units = detected
                units.enabled = False
            else:
                units.enabled = True
            if not outr.altered or outr.valueAsText == self._auto_out:
                try:
                    base = _legalize(os.path.splitext(
                        os.path.basename(inr.valueAsText))[0] + "_VRM")
                    ws = arcpy.env.workspace or os.path.dirname(
                        arcpy.Describe(inr.valueAsText).catalogPath)
                    sug = _unique_name(base, ws)
                    outr.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
        _detrend_enable(P)
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        inr, units = P["in_raster"], P["elev_units"]
        if inr.valueAsText:
            try:
                if arcpy.Describe(inr.valueAsText).bandCount != 1:
                    inr.setErrorMessage(
                        "The elevation raster must be single band.")
            except Exception:
                pass
            if units.enabled and not units.valueAsText:
                units.setErrorMessage(
                    "The DEM does not specify its elevation units; choose "
                    "Meters or Feet.")
        r = P["radius"].value
        if r is not None and r <= 0:
            P["radius"].setErrorMessage("The radius must be positive.")
        _detrend_check(P)
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(topographic_tools)
            P = {p.name: p for p in parameters}
            out_lyrx = topographic_tools.run_vrm(
                in_raster=P["in_raster"].valueAsText,
                out_raster=P["out_raster"].valueAsText,
                elev_units=P["elev_units"].valueAsText or "Meters",
                radius=P["radius"].value,
                radius_units=P["radius_units"].valueAsText or "Cells",
                detrend=bool(P["detrend"].value),
                detrend_radius=P["detrend_radius"].value or 1.5,
                detrend_units=P["detrend_units"].valueAsText or "Cells",
                messages=messages)
            _writeback_resolved_raster(P, "out_raster")
            if out_lyrx:
                try:
                    P["out_raster"].symbology = out_lyrx
                except Exception as e:
                    messages.addWarningMessage("Could not set output symbology: {}".format(e))
            # Remember the choices (not the datasets) with the project.
            _save_tool_defaults("VRM", {
                "radius": P["radius"].value,
                "radius_units": P["radius_units"].valueAsText,
                "elev_units": P["elev_units"].valueAsText,
                "detrend": bool(P["detrend"].value),
                "detrend_radius": P["detrend_radius"].value,
                "detrend_units": P["detrend_units"].valueAsText,
            })
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class ArcChordRatio(object):
    """Arc-Chord Ratio (ACR) rugosity -- surface roughness decoupled from
    slope (Du Preez 2015): each cell's 3-D surface area divided by the area of
    its plane of best fit, equivalently the Jenness (2004) surface ratio times
    the cosine of the 3x3 best-fit-plane slope. A smooth tilted plane has
    ACR = 1; larger values indicate genuine surface roughness."""

    def __init__(self):
        self.label = "Arc-Chord Ratio (ACR)"
        self.description = (
            "Computes the Arc-Chord Ratio (ACR) rugosity index (Du Preez "
            "2015): each cell's three-dimensional surface area divided by the "
            "area of its plane of best fit. Unlike the plain surface ratio, "
            "ACR is decoupled from slope -- a smooth but steeply tilted "
            "surface has ACR = 1 (the minimum), so larger values reflect "
            "genuine surface roughness rather than steepness. Equivalently, "
            "ACR is the Jenness (2004) surface ratio times the cosine of the "
            "3x3 best-fit-plane slope. Optionally remove the smooth underlying "
            "topography first (Dilts et al. 2023) to map fine-scale roughness "
            "(ACR_L).")
        self.category = "Topographic Analysis Tools"
        self.canRunInBackground = False
        self._auto_out = None
        self._auto_units = None

    def getParameterInfo(self):
        in_raster = arcpy.Parameter(
            displayName="Input elevation raster (single band)", name="in_raster",
            datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Required", direction="Input")
        out_raster = arcpy.Parameter(
            displayName="Output ACR raster", name="out_raster",
            datatype="DERasterDataset", parameterType="Required", direction="Output")
        elev_units = arcpy.Parameter(
            displayName="Elevation units", name="elev_units",
            datatype="GPString", parameterType="Optional", direction="Input")
        elev_units.filter.type = "ValueList"
        elev_units.filter.list = hillshade.ELEV_UNITS
        corner_method = arcpy.Parameter(
            displayName="Corner elevation interpolation", name="corner_method",
            datatype="GPString", parameterType="Required", direction="Input")
        corner_method.filter.type = "ValueList"
        corner_method.filter.list = topographic_tools.CORNER_METHODS
        corner_method.value = topographic_tools.CORNER_METHODS[0]
        detrend, detrend_radius, detrend_units = _detrend_params()
        params = [in_raster, out_raster, elev_units, corner_method,
                  detrend, detrend_radius, detrend_units]
        saved = _load_tool_defaults("ArcChordRatio")
        for p in (elev_units, corner_method,
                  detrend, detrend_radius, detrend_units):
            if p.name in saved:
                try:
                    p.value = saved[p.name]
                except Exception:
                    pass
        return params

    def isLicensed(self):
        return True

    _detect_units = EnhancedHillshade._detect_units

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        inr, outr, units = P["in_raster"], P["out_raster"], P["elev_units"]
        if inr.valueAsText:
            detected, locked = self._detect_units(inr.valueAsText)
            if locked:
                if not units.altered or units.valueAsText == self._auto_units:
                    units.value = detected
                    self._auto_units = detected
                units.enabled = False
            else:
                units.enabled = True
            if not outr.altered or outr.valueAsText == self._auto_out:
                try:
                    base = _legalize(os.path.splitext(
                        os.path.basename(inr.valueAsText))[0] + "_ACR")
                    ws = arcpy.env.workspace or os.path.dirname(
                        arcpy.Describe(inr.valueAsText).catalogPath)
                    sug = _unique_name(base, ws)
                    outr.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
        _detrend_enable(P)
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        inr, units = P["in_raster"], P["elev_units"]
        if inr.valueAsText:
            try:
                if arcpy.Describe(inr.valueAsText).bandCount != 1:
                    inr.setErrorMessage(
                        "The elevation raster must be single band.")
            except Exception:
                pass
            if units.enabled and not units.valueAsText:
                units.setErrorMessage(
                    "The DEM does not specify its elevation units; choose "
                    "Meters or Feet.")
        _detrend_check(P)
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(topographic_tools)
            P = {p.name: p for p in parameters}
            out_lyrx = topographic_tools.run_acr(
                in_raster=P["in_raster"].valueAsText,
                out_raster=P["out_raster"].valueAsText,
                elev_units=P["elev_units"].valueAsText or "Meters",
                corner_method=P["corner_method"].valueAsText or None,
                detrend=bool(P["detrend"].value),
                detrend_radius=P["detrend_radius"].value or 1.5,
                detrend_units=P["detrend_units"].valueAsText or "Cells",
                messages=messages)
            _writeback_resolved_raster(P, "out_raster")
            if out_lyrx:
                try:
                    P["out_raster"].symbology = out_lyrx
                except Exception as e:
                    messages.addWarningMessage("Could not set output symbology: {}".format(e))
            _save_tool_defaults("ArcChordRatio", {
                "elev_units": P["elev_units"].valueAsText,
                "corner_method": P["corner_method"].valueAsText,
                "detrend": bool(P["detrend"].value),
                "detrend_radius": P["detrend_radius"].value,
                "detrend_units": P["detrend_units"].valueAsText,
            })
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class TRI(object):
    """Terrain Ruggedness Index -- one of four selectable neighborhood
    measures of how much a cell's surroundings depart from flat (Riley et al.
    1999; Wilson et al. 2007; a slope/distance-weighted variant; or the
    standard deviation of neighborhood elevations)."""

    def __init__(self):
        self.label = "Terrain Ruggedness Index (TRI)"
        self.description = (
            "Computes a Terrain Ruggedness Index (TRI): how much each cell's "
            "neighborhood departs from flat, by one of four methods -- Riley "
            "et al. (1999) root of summed squared differences, Wilson et al. "
            "(2007) mean absolute difference, a slope (distance-weighted) "
            "variant that corrects for diagonal neighbors being farther away, "
            "or the standard deviation of the neighborhood elevations. Higher "
            "values are more rugged. Different methods capture different "
            "notions of ruggedness; see the tool help.")
        self.category = "Topographic Analysis Tools"
        self.canRunInBackground = False
        self._auto_out = None
        self._auto_units = None

    def getParameterInfo(self):
        in_raster = arcpy.Parameter(
            displayName="Input elevation raster (single band)", name="in_raster",
            datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Required", direction="Input")
        out_raster = arcpy.Parameter(
            displayName="Output TRI raster", name="out_raster",
            datatype="DERasterDataset", parameterType="Required", direction="Output")
        method = arcpy.Parameter(
            displayName="Method", name="method",
            datatype="GPString", parameterType="Required", direction="Input")
        method.filter.type = "ValueList"
        method.filter.list = topographic_tools.TRI_METHODS
        method.value = topographic_tools.TRI_METHODS[0]
        radius = arcpy.Parameter(
            displayName="Neighborhood radius", name="radius",
            datatype="GPDouble", parameterType="Required", direction="Input")
        radius.value = 1.5
        radius_units = arcpy.Parameter(
            displayName="Neighborhood radius units", name="radius_units",
            datatype="GPString", parameterType="Required", direction="Input")
        radius_units.filter.type = "ValueList"
        radius_units.filter.list = topographic_tools.RADIUS_UNITS
        radius_units.value = "Cells"
        elev_units = arcpy.Parameter(
            displayName="Elevation units", name="elev_units",
            datatype="GPString", parameterType="Optional", direction="Input")
        elev_units.filter.type = "ValueList"
        elev_units.filter.list = hillshade.ELEV_UNITS
        params = [in_raster, out_raster, method, radius, radius_units, elev_units]
        saved = _load_tool_defaults("TRI")
        for p in (method, radius, radius_units, elev_units):
            if p.name in saved:
                try:
                    p.value = saved[p.name]
                except Exception:
                    pass
        return params

    def isLicensed(self):
        return True

    _detect_units = EnhancedHillshade._detect_units

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        inr, outr, units = P["in_raster"], P["out_raster"], P["elev_units"]
        if inr.valueAsText:
            detected, locked = self._detect_units(inr.valueAsText)
            if locked:
                if not units.altered or units.valueAsText == self._auto_units:
                    units.value = detected
                    self._auto_units = detected
                units.enabled = False
            else:
                units.enabled = True
            if not outr.altered or outr.valueAsText == self._auto_out:
                try:
                    base = _legalize(os.path.splitext(
                        os.path.basename(inr.valueAsText))[0] + "_TRI")
                    ws = arcpy.env.workspace or os.path.dirname(
                        arcpy.Describe(inr.valueAsText).catalogPath)
                    sug = _unique_name(base, ws)
                    outr.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
        # The Slope method's output is a dimensionless rise/run, so elevation
        # units don't affect it (they only rescale the elevation-unit methods).
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        inr, units = P["in_raster"], P["elev_units"]
        if inr.valueAsText:
            try:
                if arcpy.Describe(inr.valueAsText).bandCount != 1:
                    inr.setErrorMessage(
                        "The elevation raster must be single band.")
            except Exception:
                pass
            if units.enabled and not units.valueAsText:
                units.setErrorMessage(
                    "The DEM does not specify its elevation units; choose "
                    "Meters or Feet.")
        r = P["radius"].value
        if r is not None and r <= 0:
            P["radius"].setErrorMessage(
                "The neighborhood radius must be positive.")
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(topographic_tools)
            P = {p.name: p for p in parameters}
            out_lyrx = topographic_tools.run_tri(
                in_raster=P["in_raster"].valueAsText,
                out_raster=P["out_raster"].valueAsText,
                method=P["method"].valueAsText or topographic_tools.TRI_METHODS[0],
                radius=P["radius"].value,
                radius_units=P["radius_units"].valueAsText or "Cells",
                elev_units=P["elev_units"].valueAsText or "Meters",
                messages=messages)
            _writeback_resolved_raster(P, "out_raster")
            if out_lyrx:
                try:
                    P["out_raster"].symbology = out_lyrx
                except Exception as e:
                    messages.addWarningMessage("Could not set output symbology: {}".format(e))
            _save_tool_defaults("TRI", {
                "method": P["method"].valueAsText,
                "radius": P["radius"].value,
                "radius_units": P["radius_units"].valueAsText,
                "elev_units": P["elev_units"].valueAsText,
            })
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class TopographyAlongLines(object):
    """Topography along Lines -- adds topographic-roughness attribute fields to
    an existing polyline feature class, computed by sampling elevation along
    each line and reducing it to straight 3-D segments (see
    ``line_surface_tools``). Elevation comes from the polylines' own Z values or
    from a DEM sampled by bilinear interpolation."""

    _Z_SOURCE = "Z values from the polylines"
    _DEM_SOURCE = "DEM raster"
    _SLOPE_STATS = {"avg_slope", "min_slope", "max_slope"}

    def __init__(self):
        self.label = "Topography along Lines"
        self.description = (
            "Adds attribute fields describing the topography along each line of "
            "a polyline feature class -- length, surface ratio, uphill/downhill "
            "and slope statistics, direction statistics, sinuosity, fractal "
            "dimension, and more. Elevation is taken from the polylines' own Z "
            "values or sampled from a DEM by bilinear interpolation at a regular "
            "ground interval; each line is reduced to straight 3-D segments and "
            "every statistic is computed from those segments. Direction-"
            "dependent statistics describe the line travelling in the direction "
            "of its geometry, from the first vertex to the last. The fields are "
            "written into the input feature class.")
        self.category = "Topographic Analysis Tools"
        self.canRunInBackground = False
        self._auto_units = None

    def getParameterInfo(self):
        in_lines = arcpy.Parameter(
            displayName="Input polyline features", name="in_lines",
            datatype="GPFeatureLayer", parameterType="Required", direction="Input")
        in_lines.filter.list = ["Polyline"]

        elev_source = arcpy.Parameter(
            displayName="Elevation source", name="elev_source",
            datatype="GPString", parameterType="Required", direction="Input")
        elev_source.filter.type = "ValueList"
        elev_source.filter.list = [self._Z_SOURCE, self._DEM_SOURCE]
        elev_source.value = self._DEM_SOURCE

        in_dem = arcpy.Parameter(
            displayName="Input elevation raster (DEM)", name="in_dem",
            datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Optional", direction="Input")

        elev_units = arcpy.Parameter(
            displayName="Elevation units", name="elev_units",
            datatype="GPString", parameterType="Optional", direction="Input")
        elev_units.filter.type = "ValueList"
        elev_units.filter.list = ["Meters", "Feet"]

        attrs = arcpy.Parameter(
            displayName="Surface Attributes", name="surface_attributes",
            datatype="GPValueTable", parameterType="Required", direction="Input")
        # Property is the FIRST column so Pro's value-table "add multiple"
        # checklist (the down-arrow) attaches to it -- the user can check off
        # several properties at once and each new row's field name auto-fills.
        attrs.columns = [["GPString", "Property"],
                         ["GPString", "Field (Existing or New)"]]
        attrs.filters[0].type = "ValueList"
        attrs.filters[0].list = [label for _, label in line_surface_tools.STATS]
        attrs.filters[1].type = "ValueList"
        attrs.filters[1].list = []          # existing field names (populated live)

        use_aliases = arcpy.Parameter(
            displayName="List existing fields by alias (instead of name)",
            name="use_aliases", datatype="GPBoolean",
            parameterType="Optional", direction="Input")
        use_aliases.value = False

        length_unit = arcpy.Parameter(
            displayName="Length Unit", name="length_unit",
            datatype="GPString", parameterType="Required", direction="Input")
        length_unit.filter.type = "ValueList"
        length_unit.filter.list = line_surface_tools.LENGTH_UNITS
        length_unit.value = "Meters"

        slope_unit = arcpy.Parameter(
            displayName="Slope Unit", name="slope_unit",
            datatype="GPString", parameterType="Optional", direction="Input")
        slope_unit.filter.type = "ValueList"
        slope_unit.filter.list = line_surface_tools.SLOPE_UNITS
        slope_unit.value = "Degrees"

        out_lines = arcpy.Parameter(
            displayName="Updated input features (derived)",
            name="out_lines", datatype="GPFeatureLayer",
            parameterType="Derived", direction="Output")
        out_lines.parameterDependencies = [in_lines.name]
        out_lines.schema.clone = True
        params = [in_lines, elev_source, in_dem, elev_units, attrs,
                  use_aliases, length_unit, slope_unit, out_lines]
        saved = _load_tool_defaults("TopographyAlongLines")
        for p in (length_unit, slope_unit):
            if p.name in saved:
                try:
                    p.value = saved[p.name]
                except Exception:
                    pass
        return params

    def isLicensed(self):
        return True

    _detect_units = EnhancedHillshade._detect_units

    _NUMERIC_TYPES = ("SmallInteger", "Integer", "BigInteger", "Single", "Double")

    def _selected_keys(self, attrs_param):
        """The set of statistic keys currently chosen in the value table."""
        keys = set()
        rows = attrs_param.value
        if rows:
            for row in rows:
                try:
                    lbl = str(row[0]).strip()
                except Exception:
                    continue
                k = line_surface_tools.LABEL_STAT.get(lbl)
                if k:
                    keys.add(k)
        return keys

    def _numeric_fields(self, lines_value):
        """Editable numeric fields of the input (candidates for output)."""
        try:
            return [f for f in arcpy.ListFields(lines_value)
                    if f.editable and f.type in self._NUMERIC_TYPES]
        except Exception:
            return []

    @staticmethod
    def _resolve_field_cell(celltext, use_aliases, fields):
        """Map a value-table field cell to a real field. Returns (name, is_new,
        alias, warning). An exact field-NAME match always wins; in alias mode an
        alias match is tried next (first match if the alias is duplicated, with a
        warning); otherwise it is a new field (its typed text becomes the alias
        in alias mode)."""
        text = (celltext or "").strip()
        if not text:
            return None, False, None, None
        by_name = {f.name.lower(): f.name for f in fields}
        if text.lower() in by_name:
            return by_name[text.lower()], False, None, None
        if use_aliases:
            matches = [f for f in fields if (f.aliasName or f.name) == text]
            if matches:
                warn = None
                if len(matches) > 1:
                    warn = ("More than one field has the alias '{}'; the first "
                            "('{}') will be used.".format(text, matches[0].name))
                return matches[0].name, False, None, warn
        return None, True, (text if use_aliases else None), None

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        lines, src, dem, units = (P["in_lines"], P["elev_source"],
                                  P["in_dem"], P["elev_units"])

        # If the input is not Z-aware, elevation must come from a DEM.
        z_aware = False
        if lines.valueAsText:
            try:
                z_aware = bool(arcpy.Describe(lines.valueAsText).hasZ)
            except Exception:
                z_aware = False
        if not z_aware and lines.valueAsText:
            src.value = self._DEM_SOURCE
            src.enabled = False
        else:
            src.enabled = True

        use_dem = (src.valueAsText == self._DEM_SOURCE)
        dem.enabled = use_dem

        # Elevation units: detected from the DEM (DEM source) or from the
        # feature class's vertical coordinate system (Z source). Ask only when
        # undefined.
        detected, locked = None, False
        if use_dem and dem.valueAsText:
            detected, locked = self._detect_units(dem.valueAsText)
        elif not use_dem and lines.valueAsText:
            detected, locked = self._detect_units(lines.valueAsText)
        if locked:
            if not units.altered or units.valueAsText == self._auto_units:
                units.value = detected
                self._auto_units = detected
            units.enabled = False
        else:
            units.enabled = True

        # Offer the input's existing fields as a suggestion dropdown on the
        # field-name column, in the order they appear in the feature class. Only
        # EDITABLE NUMERIC fields are offered (system fields like OBJECTID /
        # Shape_Length are not editable and are excluded; text/date fields can't
        # hold numeric results). Names, or aliases when "List by alias" is on.
        # IMPORTANT: a non-empty ValueList on a GPString column is RESTRICTIVE
        # (rejects non-members with ERROR 000800), which would block typing a NEW
        # field name -- so we append whatever the user has already typed to the
        # list, making new names valid members while still showing existing
        # fields as suggestions.
        try:
            attrs = P["surface_attributes"]
            fields = self._numeric_fields(lines.valueAsText) if lines.valueAsText else []
            use_al = bool(P["use_aliases"].value)
            # Auto-fill a reasonable field name from the chosen property when the
            # field cell is left blank (e.g. Surface Length -> Surface_Length),
            # using 10-character names when the input is a shapefile. A name
            # the tool itself filled in earlier is swapped to the other set if
            # the input's format has changed since; names the user typed are
            # left alone.
            shp = False
            if lines.valueAsText:
                try:
                    shp = line_surface_tools.is_shapefile_target(
                        arcpy.Describe(lines.valueAsText).catalogPath)
                except Exception:
                    shp = line_surface_tools.is_shapefile_target(lines.valueAsText)
            rows = attrs.value or []
            new_rows, changed = [], False
            for row in rows:
                lbl = str(row[0]).strip() if row[0] is not None else ""
                fld = str(row[1]).strip() if row[1] is not None else ""
                key = line_surface_tools.LABEL_STAT.get(lbl)
                if key:
                    want = line_surface_tools.default_field_name(key, shp)
                    other = line_surface_tools.default_field_name(key, not shp)
                    if not fld or fld == other:
                        if fld != want:
                            fld = want
                            changed = True
                new_rows.append([lbl, fld])
            if changed:
                attrs.value = new_rows
                rows = new_rows
            # Suggestion dropdown (Field column): existing editable-numeric
            # fields (in dataset order) plus whatever now sits in the table, so
            # typed and auto-filled names validate against the otherwise-
            # restrictive ValueList.
            items = [(f.aliasName or f.name) if use_al else f.name for f in fields]
            seen = {v.lower() for v in items}
            for row in rows:
                v = str(row[1]).strip() if row[1] is not None else ""
                if v and v.lower() not in seen:
                    items.append(v)
                    seen.add(v.lower())
            attrs.filters[1].list = items
        except Exception:
            pass

        # The slope-unit choice matters only for the mean/min/max slope stats
        # (standard deviation and RMS are always reported in degrees).
        P["slope_unit"].enabled = bool(
            self._selected_keys(P["surface_attributes"]) & self._SLOPE_STATS)
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        lines, src, dem, units = (P["in_lines"], P["elev_source"],
                                  P["in_dem"], P["elev_units"])
        if lines.valueAsText:
            try:
                if arcpy.Describe(lines.valueAsText).shapeType != "Polyline":
                    lines.setErrorMessage("The input must be a polyline feature class.")
            except Exception:
                pass
        use_dem = (src.valueAsText == self._DEM_SOURCE)
        if use_dem and not dem.valueAsText:
            dem.setErrorMessage("Specify a DEM, or choose the polylines' own Z values.")
        if use_dem and dem.valueAsText:
            try:
                if arcpy.Describe(dem.valueAsText).bandCount != 1:
                    dem.setErrorMessage("The elevation raster must be single band.")
            except Exception:
                pass
        if (not use_dem) and lines.valueAsText:
            try:
                if not arcpy.Describe(lines.valueAsText).hasZ:
                    src.setErrorMessage(
                        "The polylines are not Z-enabled; choose a DEM instead.")
            except Exception:
                pass
        if units.enabled and not units.valueAsText:
            units.setErrorMessage(
                "The elevation units are not defined; choose Meters or Feet.")
        # Different datums between the polylines and the DEM: say what the
        # tool will do, and warn about the map's display transformation.
        if dem.enabled and dem.valueAsText and lines.valueAsText:
            try:
                lsr = arcpy.Describe(lines.valueAsText).spatialReference
                dsr = arcpy.Describe(_resolve_raster_path(dem)).spatialReference
                if lsr.GCS and dsr.GCS and lsr.GCS.name != dsr.GCS.name:
                    dem.setWarningMessage(
                        "The polylines ({}) and the DEM ({}) are on different "
                        "datums. The tool will place its sample points on the DEM "
                        "with the transformation set in the Geographic "
                        "Transformations environment, or Esri's recommended "
                        "transformation for this pair when none is set, and will "
                        "report the one it used. Be warned that a map does not "
                        "always have a vertical transformation in place: if the "
                        "output draws shifted from the input, look at the "
                        "transformations currently in place under Map Properties "
                        "> Transformation.".format(lsr.GCS.name, dsr.GCS.name))
            except Exception:
                pass
        attrs = P["surface_attributes"]
        if attrs.value:
            int_types = ("SmallInteger", "Integer", "BigInteger")
            use_aliases = bool(P["use_aliases"].value)
            all_fields, types_by_name = [], {}
            if lines.valueAsText:
                try:
                    all_fields = arcpy.ListFields(lines.valueAsText)
                    types_by_name = {f.name.lower(): f.type for f in all_fields}
                except Exception:
                    all_fields, types_by_name = [], {}
            numeric = [f for f in all_fields
                       if f.editable and f.type in self._NUMERIC_TYPES]
            # Workspace of the input, so new-field names can be validated the way
            # the dataset actually creates them (shapefiles truncate to 10 chars
            # and apply dBASE rules); the duplicate check must use those ACTUAL
            # names, or two long names that truncate alike would slip through.
            ws = None
            if lines.valueAsText:
                try:
                    ws = arcpy.Describe(lines.valueAsText).path
                except Exception:
                    ws = None
            targets = {}                 # actual field -> count (duplicate check)
            for row in attrs.value:
                lbl = str(row[0]).strip() if row[0] is not None else ""
                fld = str(row[1]).strip() if row[1] is not None else ""
                if lbl and not fld:
                    attrs.setErrorMessage("Every property needs an output field name.")
                    break
                key = line_surface_tools.LABEL_STAT.get(lbl)
                name, is_new, _alias, _w = self._resolve_field_cell(
                    fld, use_aliases, numeric)
                actual = name
                if is_new and fld:
                    try:
                        actual = arcpy.ValidateFieldName(fld, ws) if ws else fld
                    except Exception:
                        actual = fld
                    if actual and actual.lower() != fld.lower():
                        attrs.setWarningMessage(
                            "Field name '{}' will be created as '{}' to satisfy "
                            "the dataset's naming rules (for example, shapefiles "
                            "limit field names to 10 characters).".format(fld, actual))
                if key and fld:
                    tkey = (actual or fld).lower()
                    targets[tkey] = targets.get(tkey, 0) + 1
                ftype = types_by_name.get(name.lower()) if (name and not is_new) else None
                if (key and ftype in int_types
                        and key not in line_surface_tools.INTEGER_STATS):
                    attrs.setWarningMessage(
                        "Field '{}' is an integer field, but '{}' can have "
                        "fractional values that would be rounded; choose or "
                        "create a floating-point (Double) field instead.".format(
                            name, lbl))
            if any(c > 1 for c in targets.values()):
                attrs.setErrorMessage(
                    "The same output field is used for more than one property "
                    "(after the dataset's field-naming rules are applied). Give "
                    "each property its own field.")
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(clip_tools)          # datum-transformation helper (hot-patchable)
            importlib.reload(line_surface_tools)
            importlib.reload(tool_metadata)
            lst = line_surface_tools
            P = {p.name: p for p in parameters}

            in_lines = P["in_lines"].valueAsText
            use_dem = (P["elev_source"].valueAsText == self._DEM_SOURCE)
            source = "DEM" if use_dem else "Z"
            elev_units = P["elev_units"].valueAsText or "Meters"
            elev_mpu = lst.ELEV_METERS.get(elev_units, 1.0)
            length_unit = P["length_unit"].valueAsText or "Meters"
            slope_unit = P["slope_unit"].valueAsText or "Degrees"

            try:
                n_total = int(arcpy.management.GetCount(in_lines)[0])
            except Exception:
                n_total = 0
            phases = [("Preparing output fields...", 1)]
            if use_dem:
                phases.append(("Reading the DEM...", 2))
            phases.append(
                ("Computing attributes for {:,} line(s)...".format(n_total)
                 if n_total else "Computing line attributes...", 12))
            mahalanobis.begin_phases(phases)

            # Resolve each value-table row to a real output field (existing, or
            # a new one). In alias mode the cell may hold an alias.
            use_aliases = bool(P["use_aliases"].value)
            numeric = self._numeric_fields(in_lines)
            try:
                ws = arcpy.Describe(in_lines).path
            except Exception:
                ws = None
            existing = {f.name.lower() for f in arcpy.ListFields(in_lines)}
            pairs = []                       # (real field name, stat key)
            warned = set()
            for row in (P["surface_attributes"].value or []):
                lbl = str(row[0]).strip() if row[0] is not None else ""
                cell = str(row[1]).strip() if row[1] is not None else ""
                key = lst.LABEL_STAT.get(lbl)
                if not (cell and key):
                    continue
                name, is_new, alias, warn = self._resolve_field_cell(
                    cell, use_aliases, numeric)
                if warn and warn not in warned:
                    messages.addWarningMessage(warn)
                    warned.add(warn)
                if is_new:
                    valid = arcpy.ValidateFieldName(cell, ws) if ws else _legalize(cell)
                    n = 2
                    while valid.lower() in existing:
                        valid = "{}_{}".format(
                            arcpy.ValidateFieldName(cell, ws) if ws else _legalize(cell), n)
                        n += 1
                    ftype = "LONG" if key == "reversals" else "DOUBLE"
                    arcpy.management.AddField(in_lines, valid, ftype,
                                              field_alias=alias)
                    existing.add(valid.lower())
                    name = valid
                pairs.append((name, key))
            if not pairs:
                raise arcpy.ExecuteError(
                    "Choose at least one Surface Attribute with an output field.")
            wanted = set(k for _, k in pairs)

            dem = None
            if use_dem:
                mahalanobis.phase_advance()          # -> "Reading the DEM..."
                dem_path = _resolve_raster_path(P["in_dem"])
                dem_sr = arcpy.Describe(dem_path).spatialReference
                source_sr = arcpy.Describe(in_lines).spatialReference
                tx_note = lst.datum_transformation(
                    source_sr, dem_sr, arcpy.Describe(in_lines).extent)
                if not lst.same_datum(source_sr, dem_sr):
                    messages.addWarningMessage(
                        "The polylines ({}) and the DEM ({}) are on different "
                        "datums. Sample points were placed on the DEM with the "
                        "transformation {}. A map does not always have a vertical "
                        "transformation in place: if the output draws shifted "
                        "from the input, look at the transformations currently in "
                        "place under Map Properties > Transformation.".format(
                            source_sr.GCS.name, dem_sr.GCS.name,
                            tx_note or "(none available: coordinates were "
                                       "re-projected without a datum shift)"))
                window = lst.lines_window_in_dem_crs(in_lines, dem_sr)
                dem = lst.load_dem(dem_path, window=window)
                _gg = dem.get("ground")
                if _gg is not None:
                    # how the DEM's ground distances were measured
                    if _gg.info.get("note"):
                        messages.addMessage(_gg.info["note"])
                    if _gg.info.get("warning"):
                        messages.addWarningMessage(_gg.info["warning"])
                messages.addMessage(
                    "DEM read over the lines' extent ({:,} x {:,} cells); "
                    "sampling interval {:.3f} m (min cell size); sample points "
                    "are projected into the DEM's coordinate system.".format(
                        dem["arr"].shape[1], dem["arr"].shape[0], dem["interval_m"]))

            field_names = [fld for fld, _ in pairs]
            field_keys = [key for _, key in pairs]
            want_fractal = "fractal_d" in wanted

            mahalanobis.phase_advance()              # -> "Computing attributes..."
            label_every = max(1, (n_total // 200) or 1)
            n_feat = n_written = short_fractal = nodata_segs = empty = 0
            nodata_gaps = 0
            # A shapefile field cannot hold a null: write -999 there for every
            # undefined value (the convention Split Lines uses), never None.
            try:
                shp_in = lst.is_shapefile_target(
                    arcpy.Describe(in_lines).catalogPath)
            except Exception:
                shp_in = lst.is_shapefile_target(in_lines)
            null_val = -999 if shp_in else None
            with arcpy.da.UpdateCursor(in_lines, ["SHAPE@"] + field_names) as cur:
                for r in cur:
                    n_feat += 1
                    if n_total and (n_feat == 1 or n_feat == n_total
                                    or n_feat % label_every == 0):
                        arcpy.SetProgressorLabel(
                            "Computing line {:,} of {:,}...".format(
                                n_feat, n_total))
                    if n_total:
                        mahalanobis.phase_step(n_feat, n_total)
                    shp = r[0]
                    if shp is None:
                        continue
                    parts, diag = lst.build_parts(shp, source, dem, elev_mpu)
                    nodata_segs += diag.get("nodata_segments", 0)
                    nodata_gaps += diag.get("nodata_gaps", 0)
                    if not parts:
                        empty += 1
                        if null_val is not None:
                            out = list(r)
                            for i in range(len(field_keys)):
                                out[i + 1] = null_val
                            cur.updateRow(out)
                        continue
                    stats = lst.compute_line_statistics(
                        parts, length_unit, elev_units, slope_unit, wanted)
                    out = list(r)
                    for i, key in enumerate(field_keys):
                        v = stats.get(key)
                        if v is None or (isinstance(v, float) and math.isnan(v)):
                            out[i + 1] = null_val
                            if key == "fractal_d":
                                short_fractal += 1
                        else:
                            out[i + 1] = v
                    cur.updateRow(out)
                    n_written += 1

            messages.addMessage(
                "Computed {} attribute(s) for {} of {} line feature(s)."
                .format(len(pairs), n_written, n_feat))
            if want_fractal and short_fractal:
                messages.addWarningMessage(
                    "Fractal Dimension could not be computed for {} line(s) "
                    "because they were too short to span a range of scales (a "
                    "line must be longer than roughly six times the sampling "
                    "interval); those values were left {}.".format(
                        short_fractal, "-999 (shapefile)" if shp_in else "null"))
            if nodata_segs:
                messages.addWarningMessage(
                    "{} segment(s) fell on DEM NoData and were skipped, breaking "
                    "the chain at {} gap(s): the affected lines describe only "
                    "their valid portions, and no turn angle, reversal, "
                    "sinuosity chord or fractal path spans a gap."
                    .format(nodata_segs, nodata_gaps))
            if empty:
                messages.addWarningMessage(
                    "{} line(s) had no usable segments (too short, or entirely "
                    "on NoData) and were left {}.".format(
                        empty, "-999 (shapefile)" if shp_in else "null"))

            # Per-field metadata stating the units (and the direction convention
            # for direction-dependent statistics).
            try:
                target = arcpy.Describe(in_lines).catalogPath
            except Exception:
                target = in_lines
            fields_meta = [{"name": fld,
                            "description": lst.field_description(
                                key, length_unit, elev_units, slope_unit)}
                           for fld, key in pairs]
            tool_metadata.set_entity_and_fields(
                target, fields=fields_meta, messages=messages)

            mahalanobis.end_phases()
            _save_tool_defaults("TopographyAlongLines", {
                "length_unit": length_unit, "slope_unit": slope_unit})
            P["out_lines"].value = P["in_lines"].valueAsText
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class SplitLinesIntoSegments(object):
    """Split Lines into Topography Segments -- converts each polyline into a new
    PolylineZ feature class with one true 3-D feature per straight segment,
    carrying optional per-segment topography attributes and any chosen source
    fields. Shares the segment engine with Topography along Lines."""

    _Z_SOURCE = "Z values from the polylines"
    _DEM_SOURCE = "DEM raster"
    _SLOPE_STATS = {"rel_slope", "abs_slope", "land_slope"}
    _LANDSCAPE_STATS = {"land_slope", "land_aspect", "traverse"}   # read from a DEM
    _SEG_INTERVAL = "At the DEM sampling interval (keeping every vertex)"
    _SEG_VERTICES = "At the vertices only (one segment per vertex pair)"
    # Advanced: alternative (available) steps for a step-selection analysis
    _ALT_CATEGORY = "Advanced: alternative steps for step-selection analysis"
    _ALT_EVEN = "Evenly spaced around the compass"
    _ALT_RANDOM = "Random"
    _ALT_SAME = "Same as the real step"
    _ALT_DRAWN = "Drawn at random from the line's own step lengths"
    # (gdb name, shapefile name, type, description)
    _ALT_FIELDS = [
        ("Seg_Used", "SgUsed", "SHORT",
         "1 for a real step of the input line, 0 for an alternative step cast "
         "from the same start point for a step-selection analysis. A definition "
         "query Seg_Used = 1 shows the track alone."),
        ("Seg_Step_ID", "SgStepID", "LONG",
         "One number per real step, shared by that step and all of its "
         "alternative steps: the stratum of a step-selection (conditional "
         "logistic) model."),
        ("Seg_Alt_Number", "SgAltNum", "SHORT",
         "0 for the real step, 1 to K for its alternative steps in the order "
         "they were cast."),
    ]
    _SYM_PRIORITY = ["mean_elev", "begin_x", "end_x", "abs_slope", "rel_slope"]
    _RAMP = [(95, 135, 193), (249, 254, 204), (224, 70, 53)]
    _RESERVED = {"objectid", "fid", "shape", "shape_length", "shape_area",
                 "oid", "globalid", "shape_leng"}
    _FTYPE_MAP = {"String": "TEXT", "Integer": "LONG", "SmallInteger": "SHORT",
                  "Double": "DOUBLE", "Single": "FLOAT", "Date": "DATE",
                  "BigInteger": "BIGINTEGER", "Guid": "GUID"}

    def __init__(self):
        self.label = "Split Lines into Topography Segments"
        self.description = (
            "Converts each polyline into a new PolylineZ feature class with one "
            "true three-dimensional feature per straight segment (sampled along "
            "the line from the polylines' own Z values or from a DEM, keeping "
            "the original vertices). Each segment can carry optional attributes "
            "-- start/end coordinates, planimetric and surface length, slope, "
            "bearing, deflection/inclination/3D-deflection angles, and more -- "
            "and you may copy any fields from the source table. The output "
            "displays in 3-D in a Scene.")
        self.category = "Topographic Analysis Tools"
        self.canRunInBackground = False
        self._auto_units = None
        self._auto_out = None

    def getParameterInfo(self):
        in_lines = arcpy.Parameter(
            displayName="Input polyline features", name="in_lines",
            datatype="GPFeatureLayer", parameterType="Required", direction="Input")
        in_lines.filter.list = ["Polyline"]
        out_fc = arcpy.Parameter(
            displayName="Output segment features (PolylineZ)", name="out_fc",
            datatype="DEFeatureClass", parameterType="Required", direction="Output")
        elev_source = arcpy.Parameter(
            displayName="Elevation source", name="elev_source",
            datatype="GPString", parameterType="Required", direction="Input")
        elev_source.filter.type = "ValueList"
        elev_source.filter.list = [self._Z_SOURCE, self._DEM_SOURCE]
        elev_source.value = self._DEM_SOURCE
        in_dem = arcpy.Parameter(
            displayName="Input elevation raster (DEM)", name="in_dem",
            datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Optional", direction="Input")
        elev_units = arcpy.Parameter(
            displayName="Elevation units", name="elev_units",
            datatype="GPString", parameterType="Optional", direction="Input")
        elev_units.filter.type = "ValueList"
        elev_units.filter.list = ["Meters", "Feet"]
        segmentation = arcpy.Parameter(
            displayName="Segmentation", name="segmentation",
            datatype="GPString", parameterType="Optional", direction="Input")
        segmentation.filter.type = "ValueList"
        segmentation.filter.list = [self._SEG_INTERVAL, self._SEG_VERTICES]
        segmentation.value = self._SEG_INTERVAL

        attrs = arcpy.Parameter(
            displayName="Segment Attributes", name="surface_attributes",
            datatype="GPValueTable", parameterType="Optional", direction="Input")
        attrs.columns = [["GPString", "Property"],
                         ["GPString", "Field (New)"]]
        attrs.filters[0].type = "ValueList"
        attrs.filters[0].list = [lb for _, lb, _, _ in line_surface_tools.SEG_STATS]

        copy_fields = arcpy.Parameter(
            displayName="Source fields to copy", name="copy_fields",
            datatype="GPValueTable", parameterType="Optional", direction="Input")
        copy_fields.columns = [["GPString", "Source field to copy"]]
        copy_fields.filters[0].type = "ValueList"
        copy_fields.filters[0].list = []

        length_unit = arcpy.Parameter(
            displayName="Length Unit", name="length_unit",
            datatype="GPString", parameterType="Required", direction="Input")
        length_unit.filter.type = "ValueList"
        length_unit.filter.list = line_surface_tools.LENGTH_UNITS
        length_unit.value = "Meters"
        slope_unit = arcpy.Parameter(
            displayName="Slope Unit", name="slope_unit",
            datatype="GPString", parameterType="Optional", direction="Input")
        slope_unit.filter.type = "ValueList"
        slope_unit.filter.list = line_surface_tools.SLOPE_UNITS
        slope_unit.value = "Degrees"

        alt_count = arcpy.Parameter(
            displayName="Alternative steps per real step", name="alt_count",
            datatype="GPLong", parameterType="Optional", direction="Input",
            category=self._ALT_CATEGORY)
        alt_count.value = 0
        alt_headings = arcpy.Parameter(
            displayName="Headings of the alternative steps", name="alt_headings",
            datatype="GPString", parameterType="Optional", direction="Input",
            category=self._ALT_CATEGORY)
        alt_headings.filter.type = "ValueList"
        alt_headings.filter.list = [self._ALT_EVEN, self._ALT_RANDOM]
        alt_headings.value = self._ALT_EVEN
        alt_length = arcpy.Parameter(
            displayName="Length of the alternative steps", name="alt_length",
            datatype="GPString", parameterType="Optional", direction="Input",
            category=self._ALT_CATEGORY)
        alt_length.filter.type = "ValueList"
        alt_length.filter.list = [self._ALT_SAME, self._ALT_DRAWN]
        alt_length.value = self._ALT_SAME
        alt_seed = arcpy.Parameter(
            displayName="Random seed (optional, for a reproducible run)",
            name="alt_seed", datatype="GPLong", parameterType="Optional",
            direction="Input", category=self._ALT_CATEGORY)
        params = [in_lines, out_fc, elev_source, in_dem, elev_units,
                  segmentation, attrs, copy_fields, length_unit, slope_unit,
                  alt_count, alt_headings, alt_length, alt_seed]
        saved = _load_tool_defaults("SplitLinesIntoSegments")
        for p in (length_unit, slope_unit):
            if p.name in saved:
                try:
                    p.value = saved[p.name]
                except Exception:
                    pass
        return params

    def isLicensed(self):
        return True

    _detect_units = EnhancedHillshade._detect_units

    def _seg_pairs(self, attrs):
        """[(stat key, output field name)] from the Segment Attributes table."""
        pairs = []
        for row in (attrs.value or []):
            lbl = str(row[0]).strip() if row[0] is not None else ""
            fld = str(row[1]).strip() if row[1] is not None else ""
            key = line_surface_tools.SEG_LABEL_KEY.get(lbl)
            if key and fld:
                pairs.append((key, fld))
        return pairs

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        lines, src, dem, units = (P["in_lines"], P["elev_source"],
                                  P["in_dem"], P["elev_units"])
        z_aware = False
        if lines.valueAsText:
            try:
                z_aware = bool(arcpy.Describe(lines.valueAsText).hasZ)
            except Exception:
                z_aware = False
        if not z_aware and lines.valueAsText:
            src.value = self._DEM_SOURCE
            src.enabled = False
        else:
            src.enabled = True
        use_dem = (src.valueAsText == self._DEM_SOURCE)
        want_land = bool({k for k, _ in self._seg_pairs(P["surface_attributes"])}
                         & self._LANDSCAPE_STATS)
        dem.enabled = use_dem or want_land   # landscape slope/aspect need a DEM
        P["segmentation"].enabled = use_dem  # own-Z lines are vertex-to-vertex already
        alt_ok = use_dem and P["segmentation"].valueAsText == self._SEG_VERTICES
        for nm in ("alt_count", "alt_headings", "alt_length", "alt_seed"):
            P[nm].enabled = alt_ok

        detected, locked = None, False
        if use_dem and dem.valueAsText:
            detected, locked = self._detect_units(dem.valueAsText)
        elif not use_dem and lines.valueAsText:
            detected, locked = self._detect_units(lines.valueAsText)
        if locked:
            if not units.altered or units.valueAsText == self._auto_units:
                units.value = detected
                self._auto_units = detected
            units.enabled = False
        else:
            units.enabled = True

        # Auto-suggest an output name from the input.
        outp = P["out_fc"]
        if lines.valueAsText and (not outp.altered or outp.valueAsText == self._auto_out):
            try:
                base = _legalize(os.path.splitext(
                    os.path.basename(lines.valueAsText))[0] + "_Segments")
                ws = arcpy.env.workspace or os.path.dirname(
                    arcpy.Describe(lines.valueAsText).catalogPath)
                sug = _unique_name(base, ws)
                outp.value = sug
                self._auto_out = sug
            except Exception:
                pass

        # Auto-fill blank field names (Seg_ prefixed) from the chosen property,
        # using 10-character names when the OUTPUT will be a shapefile; a name
        # the tool filled in earlier is swapped if the output's format changes.
        attrs = P["surface_attributes"]
        shp = line_surface_tools.is_shapefile_target(outp.valueAsText)
        rows = attrs.value or []
        new_rows, changed = [], False
        for row in rows:
            lbl = str(row[0]).strip() if row[0] is not None else ""
            fld = str(row[1]).strip() if row[1] is not None else ""
            key = line_surface_tools.SEG_LABEL_KEY.get(lbl)
            if key:
                want = line_surface_tools.seg_default_field_name(key, shp)
                other = line_surface_tools.seg_default_field_name(key, not shp)
                if not fld or fld == other:
                    if fld != want:
                        fld = want
                        changed = True
            new_rows.append([lbl, fld])
        if changed:
            attrs.value = new_rows

        # Populate the copy-fields checklist with the input's copyable fields.
        try:
            if lines.valueAsText:
                names = [f.name for f in arcpy.ListFields(lines.valueAsText)
                         if f.type not in ("OID", "Geometry", "Blob", "Raster")
                         and f.name.lower() not in self._RESERVED]
                P["copy_fields"].filters[0].list = names
        except Exception:
            pass

        P["slope_unit"].enabled = bool(
            {k for k, _ in self._seg_pairs(attrs)} & self._SLOPE_STATS)
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        lines, src, dem, units = (P["in_lines"], P["elev_source"],
                                  P["in_dem"], P["elev_units"])
        if lines.valueAsText:
            try:
                if arcpy.Describe(lines.valueAsText).shapeType != "Polyline":
                    lines.setErrorMessage("The input must be a polyline feature class.")
            except Exception:
                pass
        use_dem = (src.valueAsText == self._DEM_SOURCE)
        try:
            want_land = bool({k for k, _ in self._seg_pairs(P["surface_attributes"])}
                             & self._LANDSCAPE_STATS)
        except Exception:
            want_land = False
        if use_dem and not dem.valueAsText:
            dem.setErrorMessage("Specify a DEM, or choose the polylines' own Z values.")
        elif want_land and not dem.valueAsText:
            dem.setErrorMessage(
                "Average Landscape Slope, Average Landscape Compass Direction "
                "and Traverse Angle are read from a DEM: specify one, or "
                "remove those attributes.")
        if dem.valueAsText and (use_dem or want_land):
            try:
                if arcpy.Describe(dem.valueAsText).bandCount != 1:
                    dem.setErrorMessage("The elevation raster must be single band.")
            except Exception:
                pass
        if (not use_dem) and lines.valueAsText:
            try:
                if not arcpy.Describe(lines.valueAsText).hasZ:
                    src.setErrorMessage(
                        "The polylines are not Z-enabled; choose a DEM instead.")
            except Exception:
                pass
        if units.enabled and not units.valueAsText:
            units.setErrorMessage(
                "The elevation units are not defined; choose Meters or Feet.")
        attrs = P["surface_attributes"]
        if ({k for k, _ in self._seg_pairs(attrs)} & self._LANDSCAPE_STATS
                and not P["in_dem"].valueAsText):
            P["in_dem"].setErrorMessage(
                "Average Landscape Slope and Average Landscape Compass Direction "
                "are read from a DEM; choose one.")
        # Different datums between the polylines and the DEM: say what the
        # tool will do, and warn about the map's display transformation.
        if dem.enabled and dem.valueAsText and lines.valueAsText:
            try:
                lsr = arcpy.Describe(lines.valueAsText).spatialReference
                dsr = arcpy.Describe(_resolve_raster_path(dem)).spatialReference
                if lsr.GCS and dsr.GCS and lsr.GCS.name != dsr.GCS.name:
                    dem.setWarningMessage(
                        "The polylines ({}) and the DEM ({}) are on different "
                        "datums. The tool will place its sample points on the DEM "
                        "with the transformation set in the Geographic "
                        "Transformations environment, or Esri's recommended "
                        "transformation for this pair when none is set, and will "
                        "report the one it used. Be warned that a map does not "
                        "always have a vertical transformation in place: if the "
                        "output draws shifted from the input, look at the "
                        "transformations currently in place under Map Properties "
                        "> Transformation.".format(lsr.GCS.name, dsr.GCS.name))
            except Exception:
                pass
        ac = P["alt_count"]
        if ac.valueAsText:
            try:
                k = int(ac.value)
            except Exception:
                k = -1
            if k < 0:
                ac.setErrorMessage("The number of alternative steps cannot be negative.")
            elif k > 0 and not ac.enabled:
                ac.setWarningMessage(
                    "Alternative steps are cast only when the elevation comes "
                    "from a DEM and Segmentation is 'At the vertices only'; "
                    "this value will be ignored.")
        # Duplicate output field names among the segment attributes (copied
        # source fields are auto-renamed at run time if they would collide).
        seen = set()
        for _, fld in self._seg_pairs(attrs):
            n = fld.lower()
            if n in seen:
                attrs.setErrorMessage(
                    "The same output field is used for more than one property.")
                break
            seen.add(n)
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(clip_tools)          # datum-transformation helper (hot-patchable)
            importlib.reload(line_surface_tools)
            importlib.reload(mahalanobis)
            lst = line_surface_tools
            P = {p.name: p for p in parameters}

            in_lines = P["in_lines"].valueAsText
            out_fc = P["out_fc"].valueAsText
            use_dem = (P["elev_source"].valueAsText == self._DEM_SOURCE)
            source = "DEM" if use_dem else "Z"
            elev_units = P["elev_units"].valueAsText or "Meters"
            elev_mpu = lst.ELEV_METERS.get(elev_units, 1.0)
            length_unit = P["length_unit"].valueAsText or "Meters"
            slope_unit = P["slope_unit"].valueAsText or "Degrees"
            source_sr = arcpy.Describe(in_lines).spatialReference

            pairs = self._seg_pairs(P["surface_attributes"])       # (key, field)
            want_land = bool({k for k, _ in pairs} & self._LANDSCAPE_STATS)
            need_dem = use_dem or want_land
            vertex_only = (use_dem and
                           P["segmentation"].valueAsText == self._SEG_VERTICES)
            # Alternative steps (Advanced): only for vertices-only DEM runs.
            alt_k = 0
            if vertex_only and P["alt_count"].valueAsText:
                try:
                    alt_k = max(0, int(P["alt_count"].value))
                except Exception:
                    alt_k = 0
            alt_even = (P["alt_headings"].valueAsText or self._ALT_EVEN) != self._ALT_RANDOM
            alt_same = (P["alt_length"].valueAsText or self._ALT_SAME) != self._ALT_DRAWN
            import random as _random
            alt_rng = _random.Random(
                int(P["alt_seed"].value) if P["alt_seed"].valueAsText else None)
            copy_names = [str(r[0]).strip() for r in (P["copy_fields"].value or [])
                          if r[0] is not None and str(r[0]).strip()]

            try:
                n_total = int(arcpy.management.GetCount(in_lines)[0])
            except Exception:
                n_total = 0
            phases = [("Preparing the output feature class...", 1)]
            if need_dem:
                phases.append(("Reading the DEM...", 2))
            phases.append(
                ("Splitting {:,} line(s) into 3-D segments...".format(n_total)
                 if n_total else "Splitting lines into 3-D segments...", 12))
            phases.append(("Applying symbology...", 1))
            mahalanobis.begin_phases(phases)

            # Resolve the DEM's coordinate system up front so the output can
            # inherit a real vertical CS (the Z comes from the DEM). Without a
            # vertical CS the PolylineZ warns and mis-draws in a 3-D Scene.
            dem_path = dem_sr = None
            if need_dem:
                dem_path = _resolve_raster_path(P["in_dem"])
                dem_sr = arcpy.Describe(dem_path).spatialReference
                tx_note = lst.datum_transformation(
                    source_sr, dem_sr, arcpy.Describe(in_lines).extent)
                if not lst.same_datum(source_sr, dem_sr):
                    messages.addWarningMessage(
                        "The polylines ({}) and the DEM ({}) are on different "
                        "datums. Sample points were placed on the DEM with the "
                        "transformation {}. A map does not always have a vertical "
                        "transformation in place: if the output draws shifted "
                        "from the input, look at the transformations currently in "
                        "place under Map Properties > Transformation.".format(
                            source_sr.GCS.name, dem_sr.GCS.name,
                            tx_note or "(none available: coordinates were "
                                       "re-projected without a datum shift)"))
            out_sr = lst.output_spatial_reference(
                source_sr, dem_sr if use_dem else source_sr, elev_units)
            if out_sr.VCS:
                messages.addMessage(
                    "Output vertical coordinate system: {} (from the {}). Note: in "
                    "a map whose datum differs from the polylines', a layer WITH a "
                    "vertical coordinate system needs a 3-D transformation under "
                    "Map Properties > Transformation; without one the map draws "
                    "it with no datum shift.".format(
                        out_sr.VCS.name, "DEM" if use_dem else "polylines"))
            else:
                messages.addMessage(
                    "No vertical coordinate system attached to the output: the {} "
                    "does not define a known one. (An unknown vertical CS is not "
                    "carried over, because a map cannot transform a layer that "
                    "has one.)".format("DEM" if use_dem else "polylines' Z"))

            # Create the output PolylineZ feature class (source horizontal CS +
            # an elevation vertical CS).
            out_ws, out_name = os.path.split(out_fc)
            arcpy.management.CreateFeatureclass(
                out_ws, out_name, "POLYLINE", spatial_reference=mahalanobis.clean_sr(out_sr),
                has_z="ENABLED")
            null_ok = mahalanobis.in_gdb_container(out_fc)

            taken = {f.name.lower() for f in arcpy.ListFields(out_fc)}

            def make_field(desired, ftype, length=None, alias=None):
                try:
                    nm = arcpy.ValidateFieldName(desired, out_ws)
                except Exception:
                    nm = desired
                base, n = nm, 2
                while nm.lower() in taken or nm.lower() in self._RESERVED:
                    nm = arcpy.ValidateFieldName("{}_{}".format(base, n), out_ws)
                    n += 1
                kw = {}
                if length:
                    kw["field_length"] = length
                if alias:
                    kw["field_alias"] = alias
                arcpy.management.AddField(out_fc, nm, ftype, **kw)
                taken.add(nm.lower())
                return nm

            # Segment-attribute fields.
            key_field = []                       # (key, actual field name)
            for key, fld in pairs:
                ftype = lst.SEG_FTYPE[key]
                length = 16 if ftype == "TEXT" else None
                key_field.append((key, make_field(fld, ftype, length)))

            # Step-selection bookkeeping fields (only when alternatives are cast).
            alt_field = []                       # (gdb name, actual field name)
            if alt_k > 0:
                shp_out = mahalanobis.is_shapefile_target(out_fc)
                for gname, sname, ftype, _d in self._ALT_FIELDS:
                    alt_field.append((gname, make_field(sname if shp_out else gname, ftype)))

            # Copied source fields (type from source; sanitized name).
            src_fields = {f.name: f for f in arcpy.ListFields(in_lines)}
            copy_map = []                        # (source name, target name)
            copy_types = []                      # field type per copied field
            for cn in copy_names:
                f = src_fields.get(cn)
                if f is None:
                    continue
                ftype = self._FTYPE_MAP.get(f.type)
                if ftype is None:
                    messages.addWarningMessage(
                        "Field '{}' has a type that cannot be copied; skipped.".format(cn))
                    continue
                length = f.length if ftype == "TEXT" else None
                tgt = make_field(cn, ftype, length, alias=f.aliasName)
                if tgt.lower() != cn.lower():
                    messages.addMessage(
                        "Source field '{}' copied as '{}' (the original name was "
                        "invalid, reserved or already in use).".format(cn, tgt))
                copy_map.append((cn, tgt))
                copy_types.append(ftype)

            dem = None
            if need_dem:
                mahalanobis.phase_advance()          # -> "Reading the DEM..."
                window = lst.lines_window_in_dem_crs(in_lines, dem_sr)
                if alt_k > 0 and window is not None:
                    # alternatives reach up to the longest step from any vertex,
                    # in every direction: widen the DEM window to cover them
                    reach_m = lst.longest_vertex_step_m(in_lines) * 1.02 + 2.0 * dem_sr.metersPerUnit                         if dem_sr.type == "Projected" else lst.longest_vertex_step_m(in_lines) * 1.02 + 60.0
                    window = lst.pad_window(window, reach_m, dem_sr)
                dem = lst.load_dem(dem_path, window=window)
                _gg = dem.get("ground")
                if _gg is not None:
                    # how the DEM's ground distances were measured
                    if _gg.info.get("note"):
                        messages.addMessage(_gg.info["note"])
                    if _gg.info.get("warning"):
                        messages.addWarningMessage(_gg.info["warning"])
                messages.addMessage(
                    "DEM read over the lines' extent ({:,} x {:,} cells); "
                    "sampling interval {:.3f} m.".format(
                        dem["arr"].shape[1], dem["arr"].shape[0], dem["interval_m"]))

            null_val = None if null_ok else -999
            out_flds = ["SHAPE@"] + [fn for _, fn in key_field] + \
                       [fn for _, fn in alt_field] + [tgt for _, tgt in copy_map]
            in_flds = ["SHAPE@", "OID@"] + [src for src, _ in copy_map]

            mahalanobis.phase_advance()              # -> "Splitting ... segments..."
            label_every = max(1, (n_total // 200) or 1)
            n_lines = n_segs = 0
            seg_diag = {"nodata_segs": 0, "nodata_gaps": 0}
            n_alt = n_alt_dropped = n_alt_zero = 0
            step_id = 0

            def write_rec(rec, copied_vals, used, sid, alt_no):
                pts = arcpy.Array([arcpy.Point(x, y, z)
                                   for (x, y, z) in rec["geom"]])
                geom = arcpy.Polyline(pts, source_sr, True)
                vals = [geom]
                for key, _ in key_field:
                    v = lst.seg_value(rec, key, length_unit,
                                      elev_units, slope_unit)
                    if v is None:
                        v = null_val
                    vals.append(v)
                if alt_field:
                    vals.extend([used, sid, alt_no])
                # A shapefile cannot hold NULL: null source attributes
                # become -999 (numeric) or "" (text) there.
                vals.extend(copied_vals if null_ok else
                            mahalanobis.shp_safe_attrs(copied_vals, copy_types))
                icur.insertRow(vals)

            icur = arcpy.da.InsertCursor(out_fc, out_flds)
            try:
                with arcpy.da.SearchCursor(in_lines, in_flds) as scur:
                    for i, row in enumerate(scur, 1):
                        if n_total and (i == 1 or i == n_total
                                        or i % label_every == 0):
                            arcpy.SetProgressorLabel(
                                "Splitting line {:,} of {:,} "
                                "({:,} segments so far)...".format(
                                    i, n_total, n_segs))
                        if n_total:
                            mahalanobis.phase_step(i, n_total)
                        shp, oid = row[0], row[1]
                        copied_vals = list(row[2:])
                        if shp is None:
                            continue
                        n_lines += 1
                        recs = lst.build_segments(
                            shp, source, dem, elev_mpu, source_sr, oid,
                            landscape=want_land, vertex_only=vertex_only,
                            diag=seg_diag)
                        step_lengths = [r["plan_m"] for r in recs if r["plan_m"] > 0]
                        for rec in recs:
                            step_id += 1
                            write_rec(rec, copied_vals, 1, step_id, 0)
                            n_segs += 1
                            if alt_k <= 0:
                                continue
                            # Alternative steps: cast from the real step's start
                            # point, geodesically, at K headings (evenly spaced
                            # from a random offset, or random) and at the real
                            # step's length or one drawn from this line's steps;
                            # each is run through the same engine, so its Z and
                            # every attribute come from the ground it crosses.
                            start = arcpy.Point(rec["begin_x"], rec["begin_y"])
                            offset = (alt_rng.uniform(0.0, 360.0 / alt_k) if alt_even
                                      else None)
                            for k in range(1, alt_k + 1):
                                heading = ((offset + (k - 1) * 360.0 / alt_k) % 360.0
                                           if alt_even else alt_rng.uniform(0.0, 360.0))
                                length_m = (rec["plan_m"] if alt_same or not step_lengths
                                            else alt_rng.choice(step_lengths))
                                if length_m <= 0:
                                    n_alt_zero += 1        # zero-length real step
                                    continue
                                end = arcpy.PointGeometry(start, source_sr) \
                                    .pointFromAngleAndDistance(heading, length_m, "GEODESIC") \
                                    .firstPoint
                                alt_line = arcpy.Polyline(arcpy.Array([start, end]), source_sr)
                                alt_recs = lst.build_segments(
                                    alt_line, "DEM", dem, elev_mpu, source_sr, oid,
                                    landscape=want_land, vertex_only=True)
                                if not alt_recs:
                                    n_alt_dropped += 1     # end on NoData / off the DEM
                                    continue
                                write_rec(alt_recs[0], copied_vals, 0, step_id, k)
                                n_alt += 1
            finally:
                del icur

            messages.addMessage(
                "Created {:,} segment feature(s) from {:,} line(s).".format(
                    n_segs, n_lines))
            if seg_diag["nodata_segs"]:
                messages.addWarningMessage(
                    "{:,} segment(s) touching NoData elevation were skipped; the "
                    "chain was broken at {:,} gap(s), and each run of valid "
                    "segments starts its own angle chain.".format(
                        seg_diag["nodata_segs"], seg_diag["nodata_gaps"]))
            if alt_k > 0:
                if n_alt_zero:
                    messages.addMessage(
                        "{:,} alternative step(s) not cast because their real "
                        "step has zero length.".format(n_alt_zero))
                messages.addMessage(
                    "Alternative steps: {} per real step, headings {}, lengths {}"
                    "{}; {:,} written, {:,} dropped (end on NoData or off the DEM). "
                    "Seg_Used = 1 marks the real steps and Seg_Step_ID ties each "
                    "alternative to its step; a definition query Seg_Used = 1 "
                    "shows the track alone.".format(
                        alt_k, "evenly spaced" if alt_even else "random",
                        "same as the real step" if alt_same
                        else "drawn from the line's own step lengths",
                        ", seed {}".format(int(P["alt_seed"].value))
                        if P["alt_seed"].valueAsText else "",
                        n_alt, n_alt_dropped))

            # Per-field metadata: what each attribute is, its units, and the
            # direction-of-travel convention where it matters.
            if key_field or alt_field:
                fmeta = [{"name": fn,
                          "description": lst.seg_field_description(
                              key, length_unit, elev_units, slope_unit)}
                         for key, fn in key_field]
                desc = {g: d for g, _s, _t, d in self._ALT_FIELDS}
                fmeta += [{"name": fn,
                           "description": "{}. {} Computed by the Split Lines into "
                                          "Topography Segments tool.".format(g, desc[g])}
                          for g, fn in alt_field]
                tool_metadata.set_entity_and_fields(out_fc, fields=fmeta,
                                                    messages=messages)

            # Output symbology: Unclassed Colors on the highest-priority field the
            # user calculated (else the first one), blue -> yellow -> red.
            mahalanobis.phase_advance()              # -> "Applying symbology..."
            sym_field = None
            by_key = {k: fn for k, fn in key_field}
            for pk in self._SYM_PRIORITY:
                if pk in by_key:
                    sym_field = by_key[pk]
                    break
            if sym_field is None and key_field:
                sym_field = key_field[0][1]
            if sym_field:
                try:
                    lyrx = mahalanobis.default_unclassed_lyrx(
                        out_fc, sym_field, self._RAMP, messages=messages)
                    if lyrx:
                        P["out_fc"].symbology = lyrx
                except Exception as e:
                    messages.addWarningMessage(
                        "Could not set output symbology: {}".format(e))

            mahalanobis.end_phases()
            _save_tool_defaults("SplitLinesIntoSegments", {
                "length_unit": length_unit, "slope_unit": slope_unit})
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class AspectFocalStatistics(object):
    """Aspect Focal Statistics -- neighborhood (focal) statistics for an aspect
    raster, computed with CIRCULAR statistics (aspect is a circular variable, so
    ordinary Focal Statistics is invalid). All neighborhood shapes; projected or
    geographic; no Spatial Analyst. See ``aspect_tools``."""

    # Short codes for auto-named outputs.
    _ABBR = {"MEAN": "MeanDir", "MEDIAN": "MedDir", "RESULTANT": "R",
             "CIRCVAR": "CVar", "ANGVAR": "AVar", "CIRCSD": "CSD",
             "ANGDEV": "ADev", "RANGE": "Range", "RAYLEIGH": "RayP",
             "KAPPA": "Kappa", "PROPDEF": "PropDef"}
    _RECT = {"width", "height"}
    _CIRC = {"radius"}
    _ANN = {"inner_radius", "outer_radius"}
    _WEDGE = {"radius", "start_angle", "end_angle"}
    _FILE = {"kernel_file"}

    def __init__(self):
        self.label = "Aspect Focal Statistics"
        self.description = (
            "Neighborhood (focal) statistics for an aspect raster, using "
            "circular statistics. Aspect is a circular variable (0 and 360 "
            "degrees are the same direction), so ordinary Focal Statistics -- "
            "which treats it as a linear number -- is wrong; this tool offers "
            "circular measures of central tendency and dispersion (mean "
            "direction, circular variance, and more) over any neighborhood "
            "shape, on projected or geographic aspect rasters, with no Spatial "
            "Analyst required. Flat cells (aspect -1) carry no direction and are "
            "ignored. D-infinity flow-direction rasters (which report aspect in "
            "the mathematical convention) are supported via a convention "
            "toggle.")
        self.category = "Aspect Tools"
        self.canRunInBackground = False
        self._auto_out = None
        self._auto_conv = None

    def getParameterInfo(self):
        in_raster = arcpy.Parameter(
            displayName="Input aspect raster (single band)", name="in_raster",
            datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Required", direction="Input")
        out_raster = arcpy.Parameter(
            displayName="Output raster", name="out_raster",
            datatype="DERasterDataset", parameterType="Required", direction="Output")
        statistic = arcpy.Parameter(
            displayName="Statistic", name="statistic",
            datatype="GPString", parameterType="Required", direction="Input")
        statistic.filter.type = "ValueList"
        statistic.filter.list = aspect_tools.STAT_LABELS
        statistic.value = aspect_tools.STAT_LABELS[0]
        neighborhood = arcpy.Parameter(
            displayName="Neighborhood", name="neighborhood",
            datatype="GPString", parameterType="Required", direction="Input")
        neighborhood.filter.type = "ValueList"
        neighborhood.filter.list = aspect_tools.NEIGHBORHOODS
        neighborhood.value = "Circle"
        nbr_units = arcpy.Parameter(
            displayName="Neighborhood units", name="nbr_units",
            datatype="GPString", parameterType="Optional", direction="Input")
        nbr_units.filter.type = "ValueList"
        nbr_units.filter.list = aspect_tools.NBR_UNITS
        nbr_units.value = "Cells"
        radius = arcpy.Parameter(
            displayName="Radius", name="radius",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        radius.value = 3
        width = arcpy.Parameter(
            displayName="Width", name="width",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        width.value = 3
        height = arcpy.Parameter(
            displayName="Height", name="height",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        height.value = 3
        inner_radius = arcpy.Parameter(
            displayName="Inner radius", name="inner_radius",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        inner_radius.value = 1
        outer_radius = arcpy.Parameter(
            displayName="Outer radius", name="outer_radius",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        outer_radius.value = 3
        start_angle = arcpy.Parameter(
            displayName="Start angle (deg, CCW from east)", name="start_angle",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        start_angle.value = 0
        end_angle = arcpy.Parameter(
            displayName="End angle (deg, CCW from east)", name="end_angle",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        end_angle.value = 90
        kernel_file = arcpy.Parameter(
            displayName="Kernel file", name="kernel_file",
            datatype="DEFile", parameterType="Optional", direction="Input")
        kernel_file.filter.list = ["txt"]
        input_convention = arcpy.Parameter(
            displayName="Input aspect convention", name="input_convention",
            datatype="GPString", parameterType="Required", direction="Input")
        input_convention.filter.type = "ValueList"
        input_convention.filter.list = aspect_tools.INPUT_CONVENTIONS
        input_convention.value = aspect_tools.INPUT_CONVENTIONS[0]
        flat_handling = arcpy.Parameter(
            displayName="All-flat neighborhoods", name="flat_handling",
            datatype="GPString", parameterType="Required", direction="Input")
        flat_handling.filter.type = "ValueList"
        flat_handling.filter.list = aspect_tools.FLAT_HANDLING
        flat_handling.value = aspect_tools.FLAT_HANDLING[0]
        # Esri's Ignore NoData in calculations. Last, so existing positional
        # script calls stay valid; checked = the behavior before it existed.
        ignore_nodata = arcpy.Parameter(
            displayName="Ignore NoData in calculations", name="ignore_nodata",
            datatype="GPBoolean", parameterType="Optional", direction="Input")
        ignore_nodata.value = True
        params = [in_raster, out_raster, statistic, neighborhood, nbr_units,
                  radius, width, height, inner_radius, outer_radius,
                  start_angle, end_angle, kernel_file, input_convention,
                  flat_handling, ignore_nodata]
        saved = _load_tool_defaults("AspectFocalStatistics")
        for p in (statistic, neighborhood, nbr_units, flat_handling,
                  ignore_nodata):
            if p.name in saved:
                try:
                    p.value = saved[p.name]
                except Exception:
                    pass
        return params

    def isLicensed(self):
        return True

    def _relevant(self, nbr):
        if nbr == "Rectangle":
            return self._RECT
        if nbr == "Circle":
            return self._CIRC
        if nbr == "Annulus":
            return self._ANN
        if nbr == "Wedge":
            return self._WEDGE
        if nbr in ("Irregular", "Weight"):
            return self._FILE
        return set()

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        # Legacy option name from earlier releases ("Sentinel (...)"): map it
        # to the current wording so older scripts and models still validate.
        fh = P["flat_handling"]
        if fh.valueAsText and fh.valueAsText.lower().startswith("sentinel"):
            fh.value = aspect_tools.FLAT_HANDLING[0]
        inr, outr = P["in_raster"], P["out_raster"]
        nbr = P["neighborhood"].valueAsText or "Circle"
        rel = self._relevant(nbr)
        for nm in ("radius", "width", "height", "inner_radius", "outer_radius",
                   "start_angle", "end_angle", "kernel_file"):
            P[nm].enabled = nm in rel
        # Units apply to every shape except the (cell-based) kernel files.
        P["nbr_units"].enabled = nbr not in ("Irregular", "Weight")

        if inr.valueAsText:
            # Auto-suggest the output name from the input + statistic.
            stat_key = aspect_tools.STAT_KEY.get(
                P["statistic"].valueAsText, "MEAN")
            if not outr.altered or outr.valueAsText == self._auto_out:
                try:
                    base = _legalize(os.path.splitext(os.path.basename(
                        inr.valueAsText))[0] + "_" + self._ABBR.get(stat_key, "Asp"))
                    ws = arcpy.env.workspace or os.path.dirname(
                        arcpy.Describe(inr.valueAsText).catalogPath)
                    sug = _unique_name(base, ws)
                    outr.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
            # Suggest the Mathematical convention once, only on the cycle where
            # the input just changed, if it looks like a D-infinity raster --
            # never on the first pass of a script, model or preset run, whose
            # convention was given deliberately.
            if (not inr.hasBeenValidated
                    and not _given_on_first_pass(parameters, P["input_convention"])):
                try:
                    kind, _why = aspect_tools._detect_source_kind(inr.valueAsText)
                except Exception:
                    kind = "unknown"
                # A new raster is a new situation: Mathematical for a
                # D-infinity raster, else back to Compass.
                P["input_convention"].value = (
                    aspect_tools.INPUT_CONVENTIONS[1] if kind == "dinf"
                    else aspect_tools.INPUT_CONVENTIONS[0])
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        inr = P["in_raster"]
        if inr.valueAsText:
            try:
                if arcpy.Describe(inr.valueAsText).bandCount != 1:
                    inr.setErrorMessage("The aspect raster must be single band.")
            except Exception:
                pass
        nbr = P["neighborhood"].valueAsText or "Circle"
        rel = self._relevant(nbr)
        for nm in ("radius", "width", "height", "inner_radius", "outer_radius"):
            if nm in rel:
                v = P[nm].value
                if v is not None and v <= 0:
                    P[nm].setErrorMessage("Must be a positive value.")
        if nbr == "Annulus":
            ri, ro = P["inner_radius"].value, P["outer_radius"].value
            if ri is not None and ro is not None and ri >= ro:
                P["outer_radius"].setErrorMessage(
                    "The outer radius must be greater than the inner radius.")
        if nbr == "Wedge":
            for nm in ("radius",):
                if P[nm].value is None:
                    P[nm].setErrorMessage("Required for a wedge neighborhood.")
        if nbr in ("Irregular", "Weight"):
            kf = P["kernel_file"].valueAsText
            if not kf:
                P["kernel_file"].setErrorMessage(
                    "The {} neighborhood needs a kernel file.".format(nbr))
            elif not os.path.exists(kf):
                P["kernel_file"].setErrorMessage("Kernel file not found.")
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(aspect_tools)
            P = {p.name: p for p in parameters}
            in_path = _resolve_raster_path(P["in_raster"]) or P["in_raster"].valueAsText
            stat_key = aspect_tools.STAT_KEY.get(
                P["statistic"].valueAsText, P["statistic"].valueAsText)
            out_lyrx = aspect_tools.run_aspect_focal(
                in_raster=in_path,
                out_raster=P["out_raster"].valueAsText,
                statistic=stat_key,
                neighborhood=P["neighborhood"].valueAsText or "Circle",
                radius=P["radius"].value if P["radius"].value is not None else 3.0,
                width=P["width"].value if P["width"].value is not None else 3.0,
                height=P["height"].value if P["height"].value is not None else 3.0,
                inner_radius=(P["inner_radius"].value
                              if P["inner_radius"].value is not None else 1.0),
                outer_radius=(P["outer_radius"].value
                              if P["outer_radius"].value is not None else 3.0),
                start_angle=(P["start_angle"].value
                             if P["start_angle"].value is not None else 0.0),
                end_angle=(P["end_angle"].value
                           if P["end_angle"].value is not None else 90.0),
                nbr_units=P["nbr_units"].valueAsText or "Cells",
                kernel_file=P["kernel_file"].valueAsText,
                input_convention=(P["input_convention"].valueAsText
                                  or aspect_tools.INPUT_CONVENTIONS[0]),
                flat_handling=(P["flat_handling"].valueAsText
                               or aspect_tools.FLAT_HANDLING[0]),
                messages=messages,
                ignore_nodata=(P["ignore_nodata"].value is not False))
            _writeback_resolved_raster(P, "out_raster")
            if out_lyrx:
                try:
                    P["out_raster"].symbology = out_lyrx
                except Exception as e:
                    messages.addWarningMessage(
                        "Could not set output symbology: {}".format(e))
            _save_tool_defaults("AspectFocalStatistics", {
                "statistic": P["statistic"].valueAsText,
                "neighborhood": P["neighborhood"].valueAsText,
                "nbr_units": P["nbr_units"].valueAsText,
                "flat_handling": P["flat_handling"].valueAsText,
                "ignore_nodata": P["ignore_nodata"].value is not False,
            })
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class AspectTransformation(object):
    """Aspect Transformation -- generate one or more transformations of an
    aspect raster at once: directional reclassifications (with a Class attribute
    table) and trigonometric transforms (northness, eastness, deviation from a
    bearing). No Spatial Analyst. See ``aspect_tools.run_aspect_transform``."""

    def __init__(self):
        self.label = "Aspect Transformation"
        self.description = (
            "Transforms an aspect raster in one or more ways at once. "
            "Reclassifications assign each cell a named direction class "
            "(North/South, East/West, the four or eight cardinal/intercardinal "
            "directions) written to a Class attribute table. Trigonometric "
            "transforms produce continuous rasters: northness (cosine), "
            "eastness (sine), a trigonometric deviation from a chosen bearing "
            "(1 toward, -1 away), or a numeric deviation in degrees (0-180). "
            "D-infinity flow-direction rasters are supported via a convention "
            "toggle. No Spatial Analyst required.")
        self.category = "Aspect Tools"
        self.canRunInBackground = False
        self._auto_conv = None

    def getParameterInfo(self):
        in_raster = arcpy.Parameter(
            displayName="Input aspect raster (single band)", name="in_raster",
            datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Required", direction="Input")
        transformations = arcpy.Parameter(
            displayName="Transformations", name="transformations",
            datatype="GPString", parameterType="Required", direction="Input",
            multiValue=True)
        transformations.filter.type = "ValueList"
        transformations.filter.list = aspect_tools.TRANSFORM_LABELS
        out_workspace = arcpy.Parameter(
            displayName="Output location (folder or geodatabase)",
            name="out_workspace", datatype="DEWorkspace",
            parameterType="Required", direction="Input")
        base_name = arcpy.Parameter(
            displayName="Output base name", name="base_name",
            datatype="GPString", parameterType="Optional", direction="Input")
        target_bearing = arcpy.Parameter(
            displayName="Target bearing (deg, for the deviation transforms)",
            name="target_bearing", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        target_bearing.value = 45
        input_convention = arcpy.Parameter(
            displayName="Input aspect convention", name="input_convention",
            datatype="GPString", parameterType="Required", direction="Input")
        input_convention.filter.type = "ValueList"
        input_convention.filter.list = aspect_tools.INPUT_CONVENTIONS
        input_convention.value = aspect_tools.INPUT_CONVENTIONS[0]
        flat_handling = arcpy.Parameter(
            displayName="Flat cells", name="flat_handling",
            datatype="GPString", parameterType="Required", direction="Input")
        flat_handling.filter.type = "ValueList"
        flat_handling.filter.list = aspect_tools.FLAT_TRANSFORM
        flat_handling.value = aspect_tools.FLAT_TRANSFORM[1]
        # All rasters written, as one list. It stays the FIRST output: the
        # geoprocessing pane adds only the first filled output parameter to
        # the map, so the list adds every raster once and the single
        # outputs below never duplicate them.
        out_rasters = arcpy.Parameter(
            displayName="Output rasters", name="out_rasters",
            datatype="DERasterDataset", parameterType="Derived",
            direction="Output", multiValue=True)
        # One derived output per transformation, filled only when that
        # transformation is run, so a model can wire, say, Northness
        # straight into the next tool.
        singles = [arcpy.Parameter(
            displayName=disp, name=pname, datatype="DERasterDataset",
            parameterType="Derived", direction="Output")
            for _k, pname, disp in aspect_tools.TRANSFORM_OUTPUT_PARAMS]
        # The geoprocessing pane adds only the FIRST filled output to the
        # map, and applies that output's .symbology. The single outputs
        # therefore come first: the pane adds the first chosen one already
        # symbolized, execute adds the rest from their layer files, and the
        # combined list (last) is never added plain on top.
        params = [in_raster, transformations, out_workspace, base_name,
                  target_bearing, input_convention, flat_handling] \
            + singles + [out_rasters]
        saved = _load_tool_defaults("AspectTransformation")
        for p in (transformations, target_bearing, flat_handling):
            if p.name in saved:
                try:
                    p.value = saved[p.name]
                except Exception:
                    pass
        return params

    def isLicensed(self):
        return True

    def _selected_keys(self, param):
        vals = param.values if param.values else []
        return [aspect_tools.TRANSFORM_KEY.get(str(v), str(v)) for v in vals]

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        inr, outws = P["in_raster"], P["out_workspace"]
        # Default the output location to the input's workspace.
        if inr.valueAsText and not outws.altered:
            try:
                d = arcpy.Describe(inr.valueAsText)
                cp = d.catalogPath
                ws = os.path.dirname(cp)
                # step up out of a .gdb raster's internal path if needed
                outws.value = ws
            except Exception:
                pass
        # Enable the target bearing only when a deviation transform is picked.
        keys = set(self._selected_keys(P["transformations"]))
        P["target_bearing"].enabled = bool(keys & aspect_tools._BEARING_KEYS)
        # Suggest the Mathematical convention once for a DINF raster.
        if (inr.valueAsText and not inr.hasBeenValidated
                and not _given_on_first_pass(parameters, P["input_convention"])):
            try:
                kind, _why = aspect_tools._detect_source_kind(inr.valueAsText)
            except Exception:
                kind = "unknown"
            # A new raster is a new situation: Mathematical for a D-infinity
            # raster, else back to Compass (the user can still change it).
            P["input_convention"].value = (
                aspect_tools.INPUT_CONVENTIONS[1] if kind == "dinf"
                else aspect_tools.INPUT_CONVENTIONS[0])
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        inr = P["in_raster"]
        if inr.valueAsText:
            try:
                if arcpy.Describe(inr.valueAsText).bandCount != 1:
                    inr.setErrorMessage("The aspect raster must be single band.")
            except Exception:
                pass
        tb = P["target_bearing"]
        if P["target_bearing"].enabled and tb.value is not None:
            if tb.value < 0 or tb.value > 360:
                tb.setErrorMessage("The target bearing must be 0 - 360 degrees.")
        return

    @staticmethod
    def _add_symbolized(keys, by_key, by_lyrx, messages):
        """Add the outputs to the active map through their .lyrx files
        (execute-time only; no-op headless). The pane itself adds only the
        FIRST filled output parameter -- the first chosen transformation's
        single output, symbolized by its .symbology -- so that one is
        skipped here; the others are added from their layer files. (Inside
        the pane arcpy.env.addOutputsToMap reads False even when Pro adds
        outputs, so that setting cannot be used as a guard.)"""
        try:
            m = arcpy.mp.ArcGISProject("CURRENT").activeMap
        except Exception:
            return                      # headless: nothing to add to
        if m is None:
            return
        first = next((k for k, _p, _d in aspect_tools.TRANSFORM_OUTPUT_PARAMS
                      if k in by_key), None)
        added = 0
        for key in reversed(keys):          # first chosen ends up on top
            if key == first:
                continue                    # the pane adds this one
            path = by_key.get(key)
            if not path:
                continue
            try:
                lyrx = by_lyrx.get(key)
                if lyrx and os.path.exists(lyrx):
                    m.addLayer(arcpy.mp.LayerFile(lyrx))
                else:
                    m.addDataFromPath(path)
                added += 1
            except Exception as e:
                messages.addWarningMessage("Could not add {} to the map: {}".format(
                    os.path.basename(path), e))
        if added:
            messages.addMessage("Added {} symbolized layer(s) to the map "
                                "(the first output is added by the "
                                "geoprocessing pane).".format(added))

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(aspect_tools)
            P = {p.name: p for p in parameters}
            in_raster = _resolve_raster_path(P["in_raster"]) or \
                P["in_raster"].valueAsText
            keys = self._selected_keys(P["transformations"])
            by_key, by_lyrx = {}, {}
            prev_add = arcpy.env.addOutputsToMap
            outputs = aspect_tools.run_aspect_transform(
                in_raster=in_raster,
                out_workspace=P["out_workspace"].valueAsText,
                transformations=keys,
                base_name=P["base_name"].valueAsText,
                target_bearing=(P["target_bearing"].value
                                if P["target_bearing"].value is not None else 45.0),
                input_convention=(P["input_convention"].valueAsText
                                  or aspect_tools.INPUT_CONVENTIONS[0]),
                flat_handling=(P["flat_handling"].valueAsText
                               or aspect_tools.FLAT_TRANSFORM[1]),
                messages=messages,
                out_map=by_key, lyrx_map=by_lyrx)
            if outputs:
                try:
                    P["out_rasters"].value = ";".join(outputs)
                except Exception:
                    pass
            for key, pname, _disp in aspect_tools.TRANSFORM_OUTPUT_PARAMS:
                if key in by_key and pname in P:
                    try:
                        P[pname].value = by_key[key]
                        if key in by_lyrx:
                            P[pname].symbology = by_lyrx[key]
                    except Exception:
                        pass
            # The pane adds only the FIRST output (the plain out_rasters
            # list), so add the symbolized layers here from their .lyrx
            # files, then turn the pane's add off so it does not stack
            # plain copies on top (restored in finally).
            self._add_symbolized(keys, by_key, by_lyrx, messages)
            _save_tool_defaults("AspectTransformation", {
                "transformations": P["transformations"].valueAsText,
                "target_bearing": P["target_bearing"].value,
                "flat_handling": P["flat_handling"].valueAsText,
            })
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.
        finally:
            try:
                arcpy.env.addOutputsToMap = prev_add
            except Exception:
                pass


def _extract_points_update(tool, P, suffix):
    """Dialog logic shared by Extract Aspect / Slope Values to Points: the
    write-to choice enables the output feature class (suggesting a name from
    the input) or disables and EMPTIES it. A disabled output parameter that
    still holds a value is pre-deleted by the geoprocessing framework when
    the tool runs, so it must never keep one."""
    inp, outp = P["in_points"], P["out_points"]
    new_fc = not aspect_tools.write_to_input(P["write_to"].valueAsText)
    outp.enabled = new_fc
    if not new_fc:
        if outp.valueAsText:
            outp.value = None
        return
    if inp.valueAsText and (not outp.valueAsText or not outp.altered
                            or outp.valueAsText == tool._auto_out):
        try:
            base = _legalize(os.path.splitext(os.path.basename(
                inp.valueAsText))[0] + suffix)
            ws = arcpy.env.workspace or os.path.dirname(
                arcpy.Describe(inp.valueAsText).catalogPath)
            sug = _unique_name(base, ws)
            outp.value = sug
            tool._auto_out = sug
        except Exception:
            pass


_SURFACE_DEM = "Elevation (DEM)"


def _surface_is_dem(P):
    """True when the point tool's 'What the raster holds' choice is a DEM."""
    return "elevation" in str(P["surface_type"].valueAsText or "").lower()


def _extract_points_dem_update(tool, P, raster_only=None):
    """Dialog logic shared by Extract Aspect / Slope Values to Points for the
    DEM option: the method, window size and elevation-unit rows apply only
    to a DEM (the window size only to the quadratic method); a raster-only
    row (the aspect convention) applies only to a finished raster; the
    elevation units default from the DEM's vertical coordinate system when
    it has one (and are then locked, as in the hillshade tools)."""
    dem = _surface_is_dem(P)
    P["slope_method"].enabled = dem
    P["window_size"].enabled = dem and aspect_tools.dem_method_key(
        P["slope_method"].valueAsText) == "quadratic"
    P["elev_units"].enabled = dem
    if raster_only:
        P[raster_only].enabled = not dem
    inr, units = P["in_raster"], P["elev_units"]
    if dem and inr.valueAsText:
        detected, locked = EnhancedHillshade._detect_units(tool, inr.valueAsText)
        if locked:
            if not units.altered or units.valueAsText == getattr(
                    tool, "_auto_units", None):
                units.value = detected
                tool._auto_units = detected
            units.enabled = False


def _extract_points_dem_params(category=None):
    """The three DEM-option parameters shared by the two point tools."""
    slope_method = arcpy.Parameter(
        displayName="Method (from a DEM)", name="slope_method",
        datatype="GPString", parameterType="Optional", direction="Input")
    slope_method.filter.type = "ValueList"
    slope_method.filter.list = aspect_tools.DEM_METHODS
    slope_method.value = aspect_tools.DEM_METHODS[0]
    window_size = arcpy.Parameter(
        displayName="Window size in cells (quadratic method)",
        name="window_size", datatype="GPLong", parameterType="Optional",
        direction="Input")
    window_size.filter.type = "ValueList"
    window_size.filter.list = aspect_tools.WINDOW_SIZES
    window_size.value = aspect_tools.WINDOW_SIZES[0]
    elev_units = arcpy.Parameter(
        displayName="Elevation units (from a DEM)", name="elev_units",
        datatype="GPString", parameterType="Optional", direction="Input")
    elev_units.filter.type = "ValueList"
    elev_units.filter.list = hillshade.ELEV_UNITS
    elev_units.value = hillshade.ELEV_UNITS[0]
    return slope_method, window_size, elev_units


def _extract_points_messages(P, default_field):
    """Dialog checks shared by the two tools: a point input; in place, an
    input without a join and a field name not already taken; otherwise an
    output name."""
    inp, outp, fn = P["in_points"], P["out_points"], P["field_name"]
    in_place = aspect_tools.write_to_input(P["write_to"].valueAsText)
    if inp.valueAsText:
        try:
            if arcpy.Describe(inp.valueAsText).shapeType != "Point":
                inp.setErrorMessage(
                    "The input must be a point feature class (multipoint "
                    "is not supported).")
        except Exception:
            pass
        if in_place:
            try:
                names = [f.name for f in arcpy.ListFields(inp.valueAsText)]
            except Exception:
                names = []
            if any("." in n for n in names):
                inp.setErrorMessage(
                    "The input layer has a join, so a field cannot be added "
                    "to it. Remove the join, or write the values to a new "
                    "feature class instead.")
            want = (fn.valueAsText or default_field).strip() or default_field
            if want.lower() in {n.lower() for n in names}:
                fn.setWarningMessage(
                    "The input already has a field named '{}'. The values "
                    "will go into a new field named '{}_2' (or the next "
                    "free number); choose another name to avoid "
                    "that.".format(want, want))
    if not in_place and not outp.valueAsText:
        outp.setErrorMessage(
            "Give the output feature class, or choose to add the field to "
            "the input feature class instead.")


class ExtractAspectValuesToPoints(object):
    """Extract Aspect Values to Points -- the circular analog of Esri's Extract
    Values to Points: adds a field holding the aspect at each point, either
    the containing cell's value or a bilinear WEIGHTED MEAN DIRECTION
    (circular interpolation), to a copy of the input points or to the input
    feature class itself. No Spatial Analyst. See
    ``aspect_tools.run_extract_aspect_points``."""

    def __init__(self):
        self.label = "Extract Aspect Values to Points"
        self.description = (
            "Adds a field holding the aspect value at each point, extracted "
            "from an aspect raster, to a copy of the input point features or "
            "to the input feature class itself -- like Esri's Extract Values "
            "to Points, but built for aspect: the optional interpolation is a "
            "bilinear weighted mean direction (circular), never a linear "
            "average (which would put ~180 between 359 and 1). Flat cells "
            "(aspect -1) carry no direction and are excluded from "
            "interpolation; an all-flat set of neighbors gives -1. "
            "D-infinity flow-direction rasters are supported via a "
            "convention toggle. The raster can also be a DEM: the aspect is "
            "then derived at each point by Horn's 3 x 3 method (the method "
            "of Esri's Aspect tool) or a least-squares quadratic over a "
            "chosen window, over true ground distances in any coordinate "
            "system. No Spatial Analyst required.")
        self.category = "Aspect Tools"
        self.canRunInBackground = False
        self._auto_out = None

    def getParameterInfo(self):
        in_points = arcpy.Parameter(
            displayName="Input point features", name="in_points",
            datatype="GPFeatureLayer", parameterType="Required", direction="Input")
        in_points.filter.list = ["Point"]
        in_raster = arcpy.Parameter(
            displayName="Input aspect raster or DEM (single band)",
            name="in_raster", datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Required", direction="Input")
        surface_type = arcpy.Parameter(
            displayName="What the raster holds", name="surface_type",
            datatype="GPString", parameterType="Required", direction="Input")
        surface_type.filter.type = "ValueList"
        surface_type.filter.list = ["Aspect values", _SURFACE_DEM]
        surface_type.value = "Aspect values"
        write_to = arcpy.Parameter(
            displayName="Where to write the values", name="write_to",
            datatype="GPString", parameterType="Required", direction="Input")
        write_to.filter.type = "ValueList"
        write_to.filter.list = aspect_tools.WRITE_TO_OPTIONS
        write_to.value = aspect_tools.WRITE_TO_OPTIONS[0]
        out_points = arcpy.Parameter(
            displayName="Output point features", name="out_points",
            datatype="DEFeatureClass", parameterType="Optional",
            direction="Output")
        interpolate = arcpy.Parameter(
            displayName="Interpolate values at the point locations "
                        "(weighted mean direction)", name="interpolate",
            datatype="GPBoolean", parameterType="Optional", direction="Input")
        interpolate.value = False
        field_name = arcpy.Parameter(
            displayName="Output field name", name="field_name",
            datatype="GPString", parameterType="Optional", direction="Input")
        field_name.value = "Aspect"
        input_convention = arcpy.Parameter(
            displayName="Input aspect convention", name="input_convention",
            datatype="GPString", parameterType="Required", direction="Input")
        input_convention.filter.type = "ValueList"
        input_convention.filter.list = aspect_tools.INPUT_CONVENTIONS
        input_convention.value = aspect_tools.INPUT_CONVENTIONS[0]
        # The input, with its new field, for ModelBuilder when the values
        # are written into the input feature class (empty otherwise).
        updated_points = arcpy.Parameter(
            displayName="Updated input point features", name="updated_points",
            datatype="GPFeatureLayer", parameterType="Derived",
            direction="Output")
        updated_points.parameterDependencies = [in_points.name]
        slope_method, window_size, elev_units = _extract_points_dem_params()
        params = [in_points, in_raster, surface_type, write_to, out_points,
                  interpolate, field_name, input_convention, slope_method,
                  window_size, elev_units, updated_points]
        saved = _load_tool_defaults("ExtractAspectValuesToPoints")
        for p in (interpolate, field_name, slope_method, window_size):
            if p.name in saved:
                try:
                    p.value = saved[p.name]
                except Exception:
                    pass
        return params

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        _extract_points_update(self, P, "_Aspect")
        _extract_points_dem_update(self, P, raster_only="input_convention")
        inr = P["in_raster"]
        if (inr.valueAsText and not inr.hasBeenValidated
                and not _surface_is_dem(P)
                and not _given_on_first_pass(parameters, P["input_convention"])):
            # Suggest the Mathematical convention when the raster looks like
            # a D-infinity flow-direction raster. Unconditional on each
            # raster change; module reloaded because validation runs Pro's
            # session-cached copy otherwise.
            try:
                importlib.reload(aspect_tools)
                kind, _why = aspect_tools._detect_source_kind(inr.valueAsText)
            except Exception:
                kind = "unknown"
            # A new raster is a new situation: Mathematical for a D-infinity
            # raster, else back to Compass (the user can still change it).
            P["input_convention"].value = (
                aspect_tools.INPUT_CONVENTIONS[1] if kind == "dinf"
                else aspect_tools.INPUT_CONVENTIONS[0])
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        _extract_points_messages(P, "Aspect")
        inr = P["in_raster"]
        if inr.valueAsText and _surface_is_dem(P):
            try:
                if arcpy.Describe(inr.valueAsText).bandCount != 1:
                    inr.setErrorMessage("The DEM must be single band.")
            except Exception:
                pass
        elif inr.valueAsText:
            # D8 flow-direction rasters (codes 1-128) are not aspect: warn on
            # every cycle (Pro clears messages each validation); the lineage
            # read is cached by path because it is not free.
            key = inr.valueAsText
            if getattr(self, "_d8_key", None) != key:
                try:
                    self._d8_kind = aspect_tools._detect_source_kind(key)[0]
                except Exception:
                    self._d8_kind = "unknown"
                self._d8_key = key
            if getattr(self, "_d8_kind", None) == "d8":
                inr.setWarningMessage(
                    "This looks like a D8 flow-direction raster (flow codes "
                    "1-128, not degrees); it is not valid aspect input.")
            try:
                if arcpy.Describe(inr.valueAsText).bandCount != 1:
                    inr.setErrorMessage("The aspect raster must be single band.")
            except Exception:
                pass
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(aspect_tools)
            P = {p.name: p for p in parameters}
            in_raster = _resolve_raster_path(P["in_raster"]) or \
                P["in_raster"].valueAsText
            in_place = aspect_tools.write_to_input(P["write_to"].valueAsText)
            aspect_tools.run_extract_aspect_points(
                in_points=P["in_points"].valueAsText,
                in_raster=in_raster,
                out_points=None if in_place else P["out_points"].valueAsText,
                interpolate=bool(P["interpolate"].value),
                field_name=P["field_name"].valueAsText or "Aspect",
                input_convention=(P["input_convention"].valueAsText
                                  or aspect_tools.INPUT_CONVENTIONS[0]),
                messages=messages,
                in_place=in_place,
                from_dem=_surface_is_dem(P),
                dem_method=(P["slope_method"].valueAsText
                            or aspect_tools.DEM_METHODS[0]),
                window_size=int(P["window_size"].value or 3),
                elev_units=P["elev_units"].valueAsText or "Meters")
            if in_place:
                P["updated_points"].value = P["in_points"].valueAsText
            _save_tool_defaults("ExtractAspectValuesToPoints", {
                "interpolate": bool(P["interpolate"].value),
                "field_name": P["field_name"].valueAsText,
                "slope_method": P["slope_method"].valueAsText,
                "window_size": int(P["window_size"].value or 3),
            })
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class AspectZonalStatisticsAsTable(object):
    """Aspect Zonal Statistics as Table -- the circular analog of Esri's
    Zonal Statistics as Table, built for aspect rasters: all statistics are
    CIRCULAR, flat cells are excluded (and counted), and no Spatial Analyst
    or Image Analyst extension is needed. See
    ``aspect_tools.run_aspect_zonal``."""

    def __init__(self):
        self.label = "Aspect Zonal Statistics as Table"
        self.description = (
            "Summarizes an aspect raster per zone into a table of circular "
            "statistics (mean direction, mean resultant length, circular "
            "variance/SD, median direction, circular range, von Mises "
            "concentration, Rayleigh test, and the 95% confidence interval "
            "of the mean direction). Very similar to Esri's Zonal Statistics "
            "as Table, but targeted at aspect: a circular variable where 0 "
            "and 360 degrees are the same direction, so the ordinary zonal "
            "MEAN/STD are wrong. Requires no Spatial Analyst or Image "
            "Analyst extension. Zones come from an integer raster or from "
            "point / polyline / polygon features; overlapping features in "
            "different zones are each analyzed in full (each zone is "
            "processed independently -- the historic rasterize-first overlap "
            "problem cannot occur). Point zones use a bilinear weighted mean "
            "direction interpolated at each point; polygons use every cell "
            "whose center falls inside; polylines use every cell the line "
            "passes through. Flat cells (aspect = -1) carry no direction and "
            "are excluded from the statistics but counted per zone "
            "(FLAT_COUNT, FLAT_PCT). D-infinity flow-direction rasters are "
            "supported via the input-convention setting, which defaults from "
            "the raster's geoprocessing history.")
        self.category = "Aspect Tools"
        self.canRunInBackground = False
        self._auto_out = None
        self._auto_conv = None

    def getParameterInfo(self):
        in_zone = arcpy.Parameter(
            displayName="Input raster or feature zone data", name="in_zone_data",
            datatype=["GPFeatureLayer", "DEFeatureClass", "GPRasterLayer",
                      "DERasterDataset"],
            parameterType="Required", direction="Input")
        # A GPString value-list rather than a Field parameter: Field-type
        # filters fail to offer ObjectID fields in .pyt tools (a known Pro
        # quirk), and ObjectID is a perfectly good zone field. The list is
        # filled from the zone dataset in updateParameters.
        zone_field = arcpy.Parameter(
            displayName="Zone field", name="zone_field",
            datatype="GPString", parameterType="Optional", direction="Input")
        zone_field.filter.type = "ValueList"
        zone_field.filter.list = []
        in_raster = arcpy.Parameter(
            displayName="Input aspect raster (single band)", name="in_raster",
            datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Required", direction="Input")
        out_table = arcpy.Parameter(
            displayName="Output table", name="out_table",
            datatype="DETable", parameterType="Required", direction="Output")
        ignore_nodata = arcpy.Parameter(
            displayName="Ignore NoData in calculations", name="ignore_nodata",
            datatype="GPBoolean", parameterType="Optional", direction="Input")
        ignore_nodata.value = True
        statistics_type = arcpy.Parameter(
            displayName="Statistics type", name="statistics_type",
            datatype="GPString", parameterType="Optional", direction="Input")
        statistics_type.filter.type = "ValueList"
        statistics_type.filter.list = aspect_tools.ZONAL_LABELS
        statistics_type.value = aspect_tools.ZONAL_LABELS[0]
        input_convention = arcpy.Parameter(
            displayName="Input aspect convention", name="input_convention",
            datatype="GPString", parameterType="Required", direction="Input")
        input_convention.filter.type = "ValueList"
        input_convention.filter.list = aspect_tools.INPUT_CONVENTIONS
        input_convention.value = aspect_tools.INPUT_CONVENTIONS[0]
        params = [in_zone, zone_field, in_raster, out_table, ignore_nodata,
                  statistics_type, input_convention]
        saved = _load_tool_defaults("AspectZonalStatisticsAsTable")
        for p in (ignore_nodata, statistics_type):
            if p.name in saved:
                try:
                    p.value = saved[p.name]
                except Exception:
                    pass
        return params

    def isLicensed(self):
        return True

    def _zone_is_raster(self, param):
        try:
            dt = arcpy.Describe(param.valueAsText).dataType
            return dt in ("RasterDataset", "RasterLayer", "MosaicDataset",
                          "MosaicLayer")
        except Exception:
            return False

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        inz, outt = P["in_zone_data"], P["out_table"]
        if inz.valueAsText:
            if not outt.altered or outt.valueAsText == self._auto_out:
                try:
                    base = _legalize(os.path.splitext(os.path.basename(
                        inz.valueAsText))[0] + "_AspectZonal")
                    ws = arcpy.env.workspace or os.path.dirname(
                        arcpy.Describe(inz.valueAsText).catalogPath)
                    sug = _unique_name(base, ws)
                    outt.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
            if not inz.hasBeenValidated:
                zf = P["zone_field"]
                if self._zone_is_raster(inz):
                    zf.filter.list = ["Value"]
                    if not zf.altered or zf.valueAsText not in ("Value",):
                        zf.value = "Value"
                else:
                    # Integer, text, GUID and ObjectID fields all make valid
                    # zones.
                    ok_types = ("OID", "SmallInteger", "Integer", "BigInteger",
                                "String", "GlobalID", "Guid")
                    try:
                        names = [fld.name for fld in
                                 arcpy.ListFields(inz.valueAsText)
                                 if fld.type in ok_types]
                    except Exception:
                        names = []
                    zf.filter.list = names
                    if names and (not zf.altered or
                                  zf.valueAsText not in names):
                        zf.value = names[0]
        inr = P["in_raster"]
        if (inr.valueAsText and not inr.hasBeenValidated
                and not _given_on_first_pass(parameters, P["input_convention"])):
            # Default the convention from the raster's geoprocessing history
            # (Compass unless the lineage says D-infinity Flow Direction).
            # Unconditional on each raster change; module reloaded because
            # validation runs Pro's session-cached copy otherwise.
            try:
                importlib.reload(aspect_tools)
                kind, _why = aspect_tools._detect_source_kind(inr.valueAsText)
            except Exception:
                kind = "unknown"
            # A new raster is a new situation: Mathematical for a D-infinity
            # raster, else back to Compass (the user can still change it).
            P["input_convention"].value = (
                aspect_tools.INPUT_CONVENTIONS[1] if kind == "dinf"
                else aspect_tools.INPUT_CONVENTIONS[0])
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        inz, zf, inr = P["in_zone_data"], P["zone_field"], P["in_raster"]
        if inz.valueAsText:
            if self._zone_is_raster(inz):
                try:
                    if not arcpy.Describe(inz.valueAsText).isInteger:
                        inz.setErrorMessage(
                            "The zone raster must be an INTEGER raster "
                            "(each distinct value is a zone).")
                except Exception:
                    pass
            else:
                try:
                    st = arcpy.Describe(inz.valueAsText).shapeType
                    if st == "Multipoint":
                        inz.setErrorMessage(
                            "Multipoint zone features are not supported -- "
                            "use single-part points.")
                except Exception:
                    pass
                if not zf.valueAsText:
                    zf.setErrorMessage(
                        "A zone field is required for feature zone data.")
        if inr.valueAsText:
            try:
                if arcpy.Describe(inr.valueAsText).bandCount != 1:
                    inr.setErrorMessage("The aspect raster must be single band.")
            except Exception:
                pass
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(aspect_tools)
            P = {p.name: p for p in parameters}
            in_raster = _resolve_raster_path(P["in_raster"]) or \
                P["in_raster"].valueAsText
            if self._zone_is_raster(P["in_zone_data"]):
                in_zone = _resolve_raster_path(P["in_zone_data"]) or \
                    P["in_zone_data"].valueAsText
            else:
                in_zone = P["in_zone_data"].valueAsText
            out_tbl = aspect_tools.run_aspect_zonal(
                in_zone_data=in_zone,
                zone_field=P["zone_field"].valueAsText or "Value",
                in_raster=in_raster,
                out_table=P["out_table"].valueAsText,
                ignore_nodata=(P["ignore_nodata"].value is not False),
                statistics_type=(P["statistics_type"].valueAsText
                                 or aspect_tools.ZONAL_LABELS[0]),
                input_convention=(P["input_convention"].valueAsText
                                  or aspect_tools.INPUT_CONVENTIONS[0]),
                messages=messages)
            if out_tbl:
                P["out_table"].value = out_tbl   # may have gained .dbf in a folder
            _save_tool_defaults("AspectZonalStatisticsAsTable", {
                "ignore_nodata": P["ignore_nodata"].value is not False,
                "statistics_type": P["statistics_type"].valueAsText,
            })
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class SlopeZonalStatisticsAsTable(object):
    """Slope Zonal Statistics as Table -- the slope-targeted sibling of
    Esri's Zonal Statistics as Table and of this toolbox's Aspect Zonal
    Statistics as Table: linear statistics computed in ANGLE space (percent
    slopes pass through the arctangent before averaging), reported in the
    source unit, with no Spatial Analyst or Image Analyst required. See
    ``topographic_tools.run_slope_zonal``."""

    def __init__(self):
        self.label = "Slope Zonal Statistics as Table"
        self.description = (
            "Summarizes a slope raster per zone into a table: count, mean, "
            "median, standard deviation, minimum, maximum, range, 5th/95th "
            "percentiles, and the 95% confidence interval of the mean. Very "
            "similar to Esri's Zonal Statistics as Table, but targeted at "
            "slope: the mean, SD and CI are computed on the slope angles "
            "(percent slope is the tangent of the angle -- a convex "
            "transform -- so averaging raw percent values biases steepness "
            "statistics high) and converted back to the raster's unit for "
            "display. Requires no Spatial Analyst or Image Analyst "
            "extension. Slope units (degrees, percent, rise:run ratio, or "
            "gradians) default automatically from the raster's "
            "geoprocessing history. Negative slopes can be treated as "
            "positive (absolute steepness, the default) or keep their sign "
            "so downhill balances uphill; the per-zone count of negative "
            "source values is always reported. Zones come from an integer "
            "raster or point / polyline / polygon features; overlapping "
            "features in different zones are each analyzed in full. Point "
            "zones use bilinear interpolation computed on the slope angles. "
            "Values outside the valid range for the chosen unit (beyond "
            "+/-90 degrees or +/-100 gon) are excluded, counted, and "
            "reported.")
        self.category = "Topographic Analysis Tools"
        self.canRunInBackground = False
        self._auto_out = None
        self._auto_unit = None

    def getParameterInfo(self):
        in_zone = arcpy.Parameter(
            displayName="Input raster or feature zone data", name="in_zone_data",
            datatype=["GPFeatureLayer", "DEFeatureClass", "GPRasterLayer",
                      "DERasterDataset"],
            parameterType="Required", direction="Input")
        # GPString value-list (not a Field parameter): Field-type filters
        # fail to offer ObjectID fields in .pyt tools; the list is filled
        # from the zone dataset in updateParameters.
        zone_field = arcpy.Parameter(
            displayName="Zone field", name="zone_field",
            datatype="GPString", parameterType="Optional", direction="Input")
        zone_field.filter.type = "ValueList"
        zone_field.filter.list = []
        in_raster = arcpy.Parameter(
            displayName="Input slope raster (single band)", name="in_raster",
            datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Required", direction="Input")
        out_table = arcpy.Parameter(
            displayName="Output table", name="out_table",
            datatype="DETable", parameterType="Required", direction="Output")
        ignore_nodata = arcpy.Parameter(
            displayName="Ignore NoData in calculations", name="ignore_nodata",
            datatype="GPBoolean", parameterType="Optional", direction="Input")
        ignore_nodata.value = True
        statistics_type = arcpy.Parameter(
            displayName="Statistics type", name="statistics_type",
            datatype="GPString", parameterType="Optional", direction="Input")
        statistics_type.filter.type = "ValueList"
        statistics_type.filter.list = topographic_tools.SLOPE_ZONAL_LABELS
        statistics_type.value = topographic_tools.SLOPE_ZONAL_LABELS[0]
        slope_units = arcpy.Parameter(
            displayName="Slope units of the input raster", name="slope_units",
            datatype="GPString", parameterType="Required", direction="Input")
        slope_units.filter.type = "ValueList"
        slope_units.filter.list = topographic_tools.SLOPE_UNITS_Z
        slope_units.value = topographic_tools.SLOPE_UNITS_Z[0]
        use_absolute = arcpy.Parameter(
            displayName="Treat negative slopes as positive (absolute "
                        "steepness)", name="use_absolute",
            datatype="GPBoolean", parameterType="Optional", direction="Input")
        use_absolute.value = True
        params = [in_zone, zone_field, in_raster, out_table, ignore_nodata,
                  statistics_type, slope_units, use_absolute]
        saved = _load_tool_defaults("SlopeZonalStatisticsAsTable")
        for p in (ignore_nodata, statistics_type, use_absolute):
            if p.name in saved:
                try:
                    p.value = saved[p.name]
                except Exception:
                    pass
        return params

    def isLicensed(self):
        return True

    def _zone_is_raster(self, param):
        try:
            dt = arcpy.Describe(param.valueAsText).dataType
            return dt in ("RasterDataset", "RasterLayer", "MosaicDataset",
                          "MosaicLayer")
        except Exception:
            return False

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        inz, outt = P["in_zone_data"], P["out_table"]
        if inz.valueAsText:
            if not outt.altered or outt.valueAsText == self._auto_out:
                try:
                    base = _legalize(os.path.splitext(os.path.basename(
                        inz.valueAsText))[0] + "_SlopeZonal")
                    ws = arcpy.env.workspace or os.path.dirname(
                        arcpy.Describe(inz.valueAsText).catalogPath)
                    sug = _unique_name(base, ws)
                    outt.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
            if not inz.hasBeenValidated:
                zf = P["zone_field"]
                if self._zone_is_raster(inz):
                    zf.filter.list = ["Value"]
                    if not zf.altered or zf.valueAsText not in ("Value",):
                        zf.value = "Value"
                else:
                    ok_types = ("OID", "SmallInteger", "Integer", "BigInteger",
                                "String", "GlobalID", "Guid")
                    try:
                        names = [fld.name for fld in
                                 arcpy.ListFields(inz.valueAsText)
                                 if fld.type in ok_types]
                    except Exception:
                        names = []
                    zf.filter.list = names
                    if names and (not zf.altered or
                                  zf.valueAsText not in names):
                        zf.value = names[0]
        inr = P["in_raster"]
        if (inr.valueAsText and not inr.hasBeenValidated
                and not _given_on_first_pass(parameters, P["slope_units"])):
            # Default the unit from the raster's geoprocessing history
            # (Esri's Slope / Surface Parameters record DEGREE or
            # PERCENT_RISE); Degrees when nothing can be determined -- a
            # new raster is a new situation. Set UNCONDITIONALLY on each
            # raster change:
            # instance state does not persist across validation cycles, so
            # an altered-guard can never work here. The module is reloaded
            # because VALIDATION (unlike execute) otherwise runs whatever
            # copy Pro cached when the session started.
            try:
                importlib.reload(topographic_tools)
                detected = topographic_tools._detect_slope_units(
                    inr.valueAsText)
            except Exception:
                detected = None
            P["slope_units"].value = (
                topographic_tools.SLOPE_UNITS_Z[1]
                if detected == "percent"
                else topographic_tools.SLOPE_UNITS_Z[0])
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        inz, zf, inr = P["in_zone_data"], P["zone_field"], P["in_raster"]
        if inz.valueAsText:
            if self._zone_is_raster(inz):
                try:
                    if not arcpy.Describe(inz.valueAsText).isInteger:
                        inz.setErrorMessage(
                            "The zone raster must be an INTEGER raster "
                            "(each distinct value is a zone).")
                except Exception:
                    pass
            else:
                try:
                    st = arcpy.Describe(inz.valueAsText).shapeType
                    if st == "Multipoint":
                        inz.setErrorMessage(
                            "Multipoint zone features are not supported -- "
                            "use single-part points.")
                except Exception:
                    pass
                if not zf.valueAsText:
                    zf.setErrorMessage(
                        "A zone field is required for feature zone data.")
        if inr.valueAsText:
            try:
                if arcpy.Describe(inr.valueAsText).bandCount != 1:
                    inr.setErrorMessage("The slope raster must be single band.")
            except Exception:
                pass
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(topographic_tools)
            importlib.reload(aspect_tools)
            P = {p.name: p for p in parameters}
            in_raster = _resolve_raster_path(P["in_raster"]) or \
                P["in_raster"].valueAsText
            if self._zone_is_raster(P["in_zone_data"]):
                in_zone = _resolve_raster_path(P["in_zone_data"]) or \
                    P["in_zone_data"].valueAsText
            else:
                in_zone = P["in_zone_data"].valueAsText
            out_tbl = topographic_tools.run_slope_zonal(
                in_zone_data=in_zone,
                zone_field=P["zone_field"].valueAsText or "Value",
                in_raster=in_raster,
                out_table=P["out_table"].valueAsText,
                ignore_nodata=(P["ignore_nodata"].value is not False),
                statistics_type=(P["statistics_type"].valueAsText
                                 or topographic_tools.SLOPE_ZONAL_LABELS[0]),
                slope_units=(P["slope_units"].valueAsText
                             or topographic_tools.SLOPE_UNITS_Z[0]),
                use_absolute=(P["use_absolute"].value is not False),
                messages=messages)
            if out_tbl:
                P["out_table"].value = out_tbl   # may have gained .dbf in a folder
            _save_tool_defaults("SlopeZonalStatisticsAsTable", {
                "ignore_nodata": P["ignore_nodata"].value is not False,
                "statistics_type": P["statistics_type"].valueAsText,
                "use_absolute": P["use_absolute"].value is not False,
            })
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class ExtractSlopeValuesToPoints(object):
    """Extract Slope Values to Points -- Esri's Extract Values to Points for
    slope rasters: adds a field holding the slope at each point, either the
    containing cell's value or a bilinear interpolation computed on the
    slope ANGLES (so percent slopes are never averaged raw), to a copy of
    the input points or to the input feature class itself. No Spatial
    Analyst. See ``topographic_tools.run_extract_slope_points``."""

    def __init__(self):
        self.label = "Extract Slope Values to Points"
        self.description = (
            "Adds a field holding the slope at each point, extracted from a "
            "slope raster, to a copy of the input point features or to the "
            "input feature class itself. Nearly identical to Esri's Extract "
            "Values to Points, except that the optional interpolation is "
            "computed on the slope angles -- percent slope is the tangent of "
            "the angle, so averaging raw percent values biases the result "
            "steep -- and converted back to the raster's unit, the field can "
            "be added to the existing point features under a name you "
            "choose, and no extension license is required. Slope units "
            "(degrees, percent, rise:run ratio, or gradians) default "
            "automatically from the raster's geoprocessing history; a unit "
            "chosen against that history draws a warning and is used as "
            "chosen. The raster can also be a DEM: the slope is then derived "
            "at each point by Horn's 3 x 3 method (the method of Esri's "
            "Slope tool) or a least-squares quadratic over a chosen window, "
            "over true ground distances in any coordinate system, in the "
            "unit chosen.")
        self.category = "Topographic Analysis Tools"
        self.canRunInBackground = False
        self._auto_out = None

    def getParameterInfo(self):
        in_points = arcpy.Parameter(
            displayName="Input point features", name="in_points",
            datatype="GPFeatureLayer", parameterType="Required", direction="Input")
        in_points.filter.list = ["Point"]
        in_raster = arcpy.Parameter(
            displayName="Input slope raster or DEM (single band)",
            name="in_raster", datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Required", direction="Input")
        surface_type = arcpy.Parameter(
            displayName="What the raster holds", name="surface_type",
            datatype="GPString", parameterType="Required", direction="Input")
        surface_type.filter.type = "ValueList"
        surface_type.filter.list = ["Slope values", _SURFACE_DEM]
        surface_type.value = "Slope values"
        write_to = arcpy.Parameter(
            displayName="Where to write the values", name="write_to",
            datatype="GPString", parameterType="Required", direction="Input")
        write_to.filter.type = "ValueList"
        write_to.filter.list = aspect_tools.WRITE_TO_OPTIONS
        write_to.value = aspect_tools.WRITE_TO_OPTIONS[0]
        out_points = arcpy.Parameter(
            displayName="Output point features", name="out_points",
            datatype="DEFeatureClass", parameterType="Optional",
            direction="Output")
        interpolate = arcpy.Parameter(
            displayName="Interpolate values at the point locations "
                        "(bilinear, on the slope angles)", name="interpolate",
            datatype="GPBoolean", parameterType="Optional", direction="Input")
        interpolate.value = False
        field_name = arcpy.Parameter(
            displayName="Output field name", name="field_name",
            datatype="GPString", parameterType="Optional", direction="Input")
        field_name.value = "Slope"
        slope_units = arcpy.Parameter(
            displayName="Slope units (of the raster, or of the values "
                        "computed from a DEM)", name="slope_units",
            datatype="GPString", parameterType="Required", direction="Input")
        slope_units.filter.type = "ValueList"
        slope_units.filter.list = topographic_tools.SLOPE_UNITS_Z
        slope_units.value = topographic_tools.SLOPE_UNITS_Z[0]
        # The input, with its new field, for ModelBuilder when the values
        # are written into the input feature class (empty otherwise).
        updated_points = arcpy.Parameter(
            displayName="Updated input point features", name="updated_points",
            datatype="GPFeatureLayer", parameterType="Derived",
            direction="Output")
        updated_points.parameterDependencies = [in_points.name]
        slope_method, window_size, elev_units = _extract_points_dem_params()
        params = [in_points, in_raster, surface_type, write_to, out_points,
                  interpolate, field_name, slope_units, slope_method,
                  window_size, elev_units, updated_points]
        saved = _load_tool_defaults("ExtractSlopeValuesToPoints")
        for p in (interpolate, field_name, slope_method, window_size):
            if p.name in saved:
                try:
                    p.value = saved[p.name]
                except Exception:
                    pass
        return params

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        _extract_points_update(self, P, "_Slope")
        _extract_points_dem_update(self, P)
        inr = P["in_raster"]
        if (inr.valueAsText and not inr.hasBeenValidated
                and not _surface_is_dem(P)
                and not _given_on_first_pass(parameters, P["slope_units"])):
            # Default the unit from the raster's geoprocessing history
            # (Esri's Slope / Surface Parameters record DEGREE or
            # PERCENT_RISE); Degrees when nothing can be determined -- a
            # new raster is a new situation. Set UNCONDITIONALLY on each
            # raster change: instance state does not persist across
            # validation cycles, so an altered-guard can never work here.
            # The module is reloaded because VALIDATION (unlike execute)
            # otherwise runs whatever copy Pro cached when the session
            # started.
            try:
                importlib.reload(topographic_tools)
                detected = topographic_tools._detect_slope_units(
                    inr.valueAsText)
            except Exception:
                detected = None
            P["slope_units"].value = (
                topographic_tools.SLOPE_UNITS_Z[1]
                if detected == "percent"
                else topographic_tools.SLOPE_UNITS_Z[0])
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        _extract_points_messages(P, "Slope")
        inr, su = P["in_raster"], P["slope_units"]
        if inr.valueAsText:
            try:
                if arcpy.Describe(inr.valueAsText).bandCount != 1:
                    inr.setErrorMessage("The raster must be single band.")
            except Exception:
                pass
        if inr.valueAsText and not _surface_is_dem(P):
            # A unit chosen against the raster's geoprocessing history
            # draws a warning on every cycle (Pro clears messages each
            # validation) and the tool still runs with the choice; the
            # history read is cached by path because it is not free.
            key = inr.valueAsText
            if getattr(self, "_unit_key", None) != key:
                try:
                    self._unit_found = topographic_tools._detect_slope_units(
                        key)
                except Exception:
                    self._unit_found = None
                self._unit_key = key
            found = getattr(self, "_unit_found", None)
            if (found and su.valueAsText
                    and topographic_tools._slope_unit_key(su.valueAsText)
                    != found):
                su.setWarningMessage(topographic_tools.unit_mismatch_text(
                    found, su.valueAsText))
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(topographic_tools)
            importlib.reload(aspect_tools)
            P = {p.name: p for p in parameters}
            in_raster = _resolve_raster_path(P["in_raster"]) or \
                P["in_raster"].valueAsText
            in_place = aspect_tools.write_to_input(P["write_to"].valueAsText)
            topographic_tools.run_extract_slope_points(
                in_points=P["in_points"].valueAsText,
                in_raster=in_raster,
                out_points=None if in_place else P["out_points"].valueAsText,
                interpolate=bool(P["interpolate"].value),
                field_name=P["field_name"].valueAsText or "Slope",
                slope_units=(P["slope_units"].valueAsText
                             or topographic_tools.SLOPE_UNITS_Z[0]),
                messages=messages,
                in_place=in_place,
                from_dem=_surface_is_dem(P),
                dem_method=(P["slope_method"].valueAsText
                            or aspect_tools.DEM_METHODS[0]),
                window_size=int(P["window_size"].value or 3),
                elev_units=P["elev_units"].valueAsText or "Meters")
            if in_place:
                P["updated_points"].value = P["in_points"].valueAsText
            _save_tool_defaults("ExtractSlopeValuesToPoints", {
                "interpolate": bool(P["interpolate"].value),
                "field_name": P["field_name"].valueAsText,
                "slope_method": P["slope_method"].valueAsText,
                "window_size": int(P["window_size"].value or 3),
            })
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class FractalDimension(object):
    """Local fractal dimension (surface roughness, D in [2, 3]) of the terrain
    over a moving window, by a selectable method: triangular prism (Clarke
    1986; Ju & Lam 2009), variogram or madogram (Gneiting, Sevcikova &
    Percival 2012 / fractaldim), or differential box counting (Sarkar &
    Chaudhuri 1994)."""

    def __init__(self):
        self.label = "Fractal Dimension"
        self.description = (
            "Computes the local fractal dimension (surface roughness) of a "
            "DEM: for each cell, the fractal dimension D of the terrain "
            "within a moving window, from 2 (smooth -- flat or a smoothly "
            "tilted plane) to 3 (space-filling, maximally rough). Like the "
            "Vector Ruggedness Measure, it is independent of overall slope; "
            "it measures how roughness varies across scales. Four methods are "
            "offered (triangular prism, variogram, madogram, differential box "
            "counting); all estimate the same D but can give somewhat "
            "different values on real terrain.")
        self.category = "Topographic Analysis Tools"
        self.canRunInBackground = False
        self._auto_out = None
        self._auto_units = None

    def getParameterInfo(self):
        in_raster = arcpy.Parameter(
            displayName="Input elevation raster (single band)", name="in_raster",
            datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Required", direction="Input")
        out_raster = arcpy.Parameter(
            displayName="Output fractal-dimension raster", name="out_raster",
            datatype="DERasterDataset", parameterType="Required", direction="Output")
        method = arcpy.Parameter(
            displayName="Method", name="method",
            datatype="GPString", parameterType="Required", direction="Input")
        method.filter.type = "ValueList"
        method.filter.list = topographic_tools.FD_METHODS
        method.value = topographic_tools.FD_METHODS[1]   # variogram (recommended default)
        window_size = arcpy.Parameter(
            displayName="Window size (cells, odd)", name="window_size",
            datatype="GPLong", parameterType="Required", direction="Input")
        window_size.value = 25
        elev_units = arcpy.Parameter(
            displayName="Elevation units", name="elev_units",
            datatype="GPString", parameterType="Optional", direction="Input")
        elev_units.filter.type = "ValueList"
        elev_units.filter.list = hillshade.ELEV_UNITS
        # Optional and LAST, so existing models and scripts are unaffected.
        # Blank = lags 1 through one third of the window. Deliberately not a
        # remembered default: a stale value would silently change results.
        max_lag = arcpy.Parameter(
            displayName="Maximum lag (cells; variogram and madogram only)",
            name="max_lag",
            datatype="GPLong", parameterType="Optional", direction="Input")
        params = [in_raster, out_raster, method, window_size, elev_units,
                  max_lag]
        saved = _load_tool_defaults("FractalDimension")
        for p in (method, window_size, elev_units):
            if p.name in saved:
                try:
                    p.value = saved[p.name]
                except Exception:
                    pass
        return params

    def isLicensed(self):
        return True

    _detect_units = EnhancedHillshade._detect_units

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        inr, outr, units = P["in_raster"], P["out_raster"], P["elev_units"]
        if inr.valueAsText:
            detected, locked = self._detect_units(inr.valueAsText)
            if locked:
                if not units.altered or units.valueAsText == self._auto_units:
                    units.value = detected
                    self._auto_units = detected
                units.enabled = False
            else:
                units.enabled = True
            if not outr.altered or outr.valueAsText == self._auto_out:
                try:
                    base = _legalize(os.path.splitext(
                        os.path.basename(inr.valueAsText))[0] + "_FD")
                    ws = arcpy.env.workspace or os.path.dirname(
                        arcpy.Describe(inr.valueAsText).catalogPath)
                    sug = _unique_name(base, ws)
                    outr.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
        # Elevation units don't affect the variogram/madogram (amplitude-
        # invariant); they only rescale the prism / box-counting methods.
        P["max_lag"].enabled = P["method"].valueAsText in (
            topographic_tools.FD_METHODS[1], topographic_tools.FD_METHODS[2])
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        inr, units = P["in_raster"], P["elev_units"]
        if inr.valueAsText:
            try:
                if arcpy.Describe(inr.valueAsText).bandCount != 1:
                    inr.setErrorMessage("The elevation raster must be single band.")
            except Exception:
                pass
            if units.enabled and not units.valueAsText:
                units.setErrorMessage(
                    "The DEM does not specify its elevation units; choose "
                    "Meters or Feet.")
        w = P["window_size"].value
        if w is not None:
            if w < 9 or w % 2 == 0:
                P["window_size"].setErrorMessage(
                    "The window size must be an odd number of cells, at least "
                    "9 (e.g. 13, 17, 25, 33, 37, 49, or 61).")
            elif P["method"].valueAsText == topographic_tools.FD_METHODS[0]:
                steps = topographic_tools._fd_divisor_steps(int(w))
                if len(steps) == 3:
                    P["window_size"].setWarningMessage(
                        "The triangular prism method will use step sizes of "
                        "{} cells, the only sizes that divide the window's {} "
                        "cell intervals evenly. Three steps is the fewest any "
                        "window size gives, so the result will be noisier. "
                        "Window sizes of 13, 17, 25, 33, 37, 49, or 61 give "
                        "four or more.".format(
                            ", ".join(str(s) for s in steps), int(w) - 1))
        ml = P["max_lag"]
        if ml.enabled and ml.value is not None and w is not None and w >= 9:
            if ml.value < 2 or ml.value > int(w) // 2:
                ml.setErrorMessage(
                    "The maximum lag must be between 2 and {} cells (half of "
                    "the {}-cell window). Leave it blank to use lags 1 "
                    "through {}, one third of the window.".format(
                        int(w) // 2, int(w),
                        topographic_tools._fd_default_max_lag(int(w))))
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(topographic_tools)
            P = {p.name: p for p in parameters}
            out_lyrx = topographic_tools.run_fractal_dimension(
                in_raster=P["in_raster"].valueAsText,
                out_raster=P["out_raster"].valueAsText,
                method=P["method"].valueAsText or topographic_tools.FD_METHODS[1],
                window_size=P["window_size"].value,
                elev_units=P["elev_units"].valueAsText or "Meters",
                messages=messages,
                max_lag=(P["max_lag"].value if "max_lag" in P else None))
            _writeback_resolved_raster(P, "out_raster")
            if out_lyrx:
                try:
                    P["out_raster"].symbology = out_lyrx
                except Exception as e:
                    messages.addWarningMessage("Could not set output symbology: {}".format(e))
            _save_tool_defaults("FractalDimension", {
                "method": P["method"].valueAsText,
                "window_size": P["window_size"].value,
                "elev_units": P["elev_units"].valueAsText,
            })
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class TopographicWetnessIndex(object):
    """Topographic Wetness Index (TWI / CTI): ln(SCA / (tan(beta) + eps)),
    with specific catchment area SCA = (flow accumulation + 1) x cell size and
    slope from the original DEM. Fill (priority-flood), D8 flow direction, and
    flow accumulation are computed internally (no Spatial Analyst); a user may
    supply their own filled DEM and/or flow-accumulation raster to skip those
    steps. Beven & Kirkby 1979."""

    def __init__(self):
        self.label = "Topographic Wetness Index"
        self.description = (
            "Computes the Topographic Wetness Index (TWI), also called the "
            "Compound Topographic Index (CTI): ln( specific catchment area / "
            "(tan(slope) + added constant) ). High values mark cells with large "
            "upslope area and/or gentle slope (valley bottoms, convergence "
            "zones -- prone to wetness); low values mark ridges and steep, "
            "diverging slopes. Sink filling (priority-flood), flow direction "
            "(D8, MFD or D-Infinity) and flow accumulation are computed "
            "internally -- no Spatial Analyst required -- or you can supply "
            "a pre-filled DEM and/or flow-accumulation raster. Beven & "
            "Kirkby 1979.")
        self.category = "Topographic Analysis Tools"
        self.canRunInBackground = False
        self._auto_out = None
        self._auto_units = None

    def getParameterInfo(self):
        in_raster = arcpy.Parameter(
            displayName="Input elevation raster (single band)", name="in_raster",
            datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Required", direction="Input")
        out_raster = arcpy.Parameter(
            displayName="Output TWI raster", name="out_raster",
            datatype="DERasterDataset", parameterType="Required", direction="Output")
        elev_units = arcpy.Parameter(
            displayName="Elevation units", name="elev_units",
            datatype="GPString", parameterType="Optional", direction="Input")
        elev_units.filter.type = "ValueList"
        elev_units.filter.list = hillshade.ELEV_UNITS
        slope_epsilon = arcpy.Parameter(
            displayName="Value added to slope (avoids divide-by-zero)",
            name="slope_epsilon", datatype="GPDouble",
            parameterType="Required", direction="Input")
        slope_epsilon.value = 0.001
        flow_method = arcpy.Parameter(
            displayName="Flow routing method (when the tool computes the "
                        "flow accumulation)",
            name="flow_method", datatype="GPString",
            parameterType="Optional", direction="Input")
        flow_method.filter.type = "ValueList"
        flow_method.filter.list = topographic_tools.FLOW_METHODS
        flow_method.value = topographic_tools.FLOW_METHODS[0]      # D8
        in_filled_dem = arcpy.Parameter(
            displayName="Existing filled DEM (optional)", name="in_filled_dem",
            datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Optional", direction="Input",
            category="Use existing intermediate rasters (optional)")
        in_flow_accumulation = arcpy.Parameter(
            displayName="Existing flow-accumulation raster (optional)",
            name="in_flow_accumulation",
            datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Optional", direction="Input",
            category="Use existing intermediate rasters (optional)")
        out_filled_dem = arcpy.Parameter(
            displayName="Output filled DEM", name="out_filled_dem",
            datatype="DERasterDataset", parameterType="Optional",
            direction="Output",
            category="Save computed intermediate rasters (optional)")
        out_flow_accumulation = arcpy.Parameter(
            displayName="Output flow-accumulation raster",
            name="out_flow_accumulation", datatype="DERasterDataset",
            parameterType="Optional", direction="Output",
            category="Save computed intermediate rasters (optional)")
        params = [in_raster, out_raster, elev_units,
                  slope_epsilon, flow_method, in_filled_dem,
                  in_flow_accumulation, out_filled_dem, out_flow_accumulation]
        saved = _load_tool_defaults("TopographicWetnessIndex")
        for p in (elev_units, slope_epsilon, flow_method):
            if p.name in saved:
                try:
                    p.value = saved[p.name]
                except Exception:
                    pass
        return params

    def isLicensed(self):
        return True

    _detect_units = EnhancedHillshade._detect_units

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        inr, outr, units = P["in_raster"], P["out_raster"], P["elev_units"]
        if inr.valueAsText:
            detected, locked = self._detect_units(inr.valueAsText)
            if locked:
                if not units.altered or units.valueAsText == self._auto_units:
                    units.value = detected
                    self._auto_units = detected
                units.enabled = False
            else:
                units.enabled = True
            if not outr.altered or outr.valueAsText == self._auto_out:
                try:
                    base = _legalize(os.path.splitext(
                        os.path.basename(inr.valueAsText))[0] + "_TWI")
                    ws = arcpy.env.workspace or os.path.dirname(
                        arcpy.Describe(inr.valueAsText).catalogPath)
                    sug = _unique_name(base, ws)
                    outr.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
        # Do not offer to save an intermediate the user is supplying: a filled
        # DEM is only computed when neither a filled DEM nor a flow-accumulation
        # raster is supplied; flow accumulation is computed unless supplied.
        have_fac = bool(P["in_flow_accumulation"].valueAsText)
        have_fill = bool(P["in_filled_dem"].valueAsText)
        P["in_filled_dem"].enabled = not have_fac
        P["flow_method"].enabled = not have_fac
        ofill, ofac = P["out_filled_dem"], P["out_flow_accumulation"]
        ofill.enabled = not (have_fill or have_fac)
        ofac.enabled = not have_fac
        # A disabled OUTPUT parameter must be EMPTIED, not just greyed out
        # (no .altered guard): any value it still holds makes Pro's GP
        # framework pre-delete that dataset on Run (overwrite-output), which
        # can destroy the very raster now being supplied as an input.
        if not ofill.enabled and ofill.valueAsText:
            ofill.value = None
        if not ofac.enabled and ofac.valueAsText:
            ofac.value = None
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        inr, units = P["in_raster"], P["elev_units"]
        w = h = None
        if inr.valueAsText:
            try:
                d = arcpy.Describe(inr.valueAsText)
                if d.bandCount != 1:
                    inr.setErrorMessage("The elevation raster must be single band.")
                w, h = d.width, d.height
            except Exception:
                pass
            if units.enabled and not units.valueAsText:
                units.setErrorMessage(
                    "The DEM does not specify its elevation units; choose "
                    "Meters or Feet.")
        eps = P["slope_epsilon"].value
        if eps is not None and eps <= 0:
            P["slope_epsilon"].setErrorMessage(
                "Enter a small positive number (the default 0.001 is the USGS HYDRO1k value).")
        for nm, lbl in (("in_filled_dem", "filled DEM"),
                        ("in_flow_accumulation", "flow-accumulation raster")):
            v = P[nm].valueAsText
            if v and w is not None:
                try:
                    d2 = arcpy.Describe(v)
                    if d2.width != w or d2.height != h:
                        P[nm].setErrorMessage(
                            "This {l} ({a} x {b}) must share the DEM's grid "
                            "({c} x {d}: same extent, cell size, and "
                            "alignment).".format(l=lbl, a=d2.width, b=d2.height,
                                                  c=w, d=h))
                except Exception:
                    pass
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(topographic_tools)
            P = {p.name: p for p in parameters}
            geo = False
            in_raster_path = (_resolve_raster_path(P["in_raster"])
                              or P["in_raster"].valueAsText)
            try:
                geo = arcpy.Describe(in_raster_path) \
                    .spatialReference.type == "Geographic"
            except Exception:
                pass
            out_lyrx = topographic_tools.run_twi(
                in_raster=in_raster_path,
                out_raster=P["out_raster"].valueAsText,
                elev_units=P["elev_units"].valueAsText or "Meters",
                slope_epsilon=P["slope_epsilon"].value,
                in_filled_dem=_resolve_raster_path(P["in_filled_dem"]),
                in_flow_accumulation=_resolve_raster_path(
                    P["in_flow_accumulation"]),
                out_filled_dem=(P["out_filled_dem"].valueAsText
                                if P["out_filled_dem"].enabled else None),
                out_flow_accumulation=(P["out_flow_accumulation"].valueAsText
                                       if P["out_flow_accumulation"].enabled
                                       else None),
                flow_method=(P["flow_method"].valueAsText
                             or topographic_tools.FLOW_METHODS[0]),
                messages=messages)
            _writeback_resolved_raster(P, "out_raster")
            _writeback_resolved_raster(P, "out_filled_dem")
            _writeback_resolved_raster(P, "out_flow_accumulation")
            if out_lyrx:
                try:
                    P["out_raster"].symbology = out_lyrx
                except Exception as e:
                    messages.addWarningMessage(
                        "Could not set output symbology: {}".format(e))
            _save_tool_defaults("TopographicWetnessIndex", {
                "elev_units": P["elev_units"].valueAsText,
                "slope_epsilon": P["slope_epsilon"].value,
                "flow_method": P["flow_method"].valueAsText,
            })
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class SimpleTPI(object):
    """Topographic Position Index (TPI): each cell's elevation minus the mean
    elevation of a neighborhood around it (Weiss 2001; Guisan et al. 1999).
    Writes up to three optional outputs: raw TPI (elevation units), and TPI
    standardized (in standard-deviation units) at DEM scale or at neighborhood
    scale. No Spatial Analyst."""

    def __init__(self):
        self.label = "Topographic Position Index (TPI)"
        self.description = (
            "Computes the Topographic Position Index (TPI) of a DEM over a "
            "neighborhood: each cell's elevation minus the mean elevation of "
            "the cells around it. Positive values sit above their surroundings "
            "(ridges, hills); negative values sit below (valleys, channels). "
            "Choose any of five outputs: raw TPI in elevation units, TPI "
            "standardized into standard-deviation units at neighborhood scale "
            "or at DEM scale, TPI in percentile units, or an experimental TPI "
            "standardized by the neighborhood standard deviation of TPI. "
            "Computed internally -- no Spatial Analyst.")
        self.category = "Topographic Analysis Tools"
        self.canRunInBackground = False
        self._auto_out = None
        self._auto_units = None

    _detect_units = EnhancedHillshade._detect_units

    def getParameterInfo(self):
        in_raster = arcpy.Parameter(
            displayName="Input elevation raster (single band)", name="in_raster",
            datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Required", direction="Input")
        out_tpi = arcpy.Parameter(
            displayName="Output TPI (elevation units)", name="out_tpi",
            datatype="DERasterDataset", parameterType="Optional", direction="Output")
        out_dev = arcpy.Parameter(
            displayName="Output TPI, standardized at neighborhood scale (std. deviations)",
            name="out_dev", datatype="DERasterDataset",
            parameterType="Optional", direction="Output")
        out_pctl = arcpy.Parameter(
            displayName="Output TPI (percentile units)", name="out_pctl",
            datatype="DERasterDataset", parameterType="Optional", direction="Output")
        out_demstd = arcpy.Parameter(
            displayName="Output TPI, standardized at DEM scale (std. deviations)",
            name="out_demstd", datatype="DERasterDataset",
            parameterType="Optional", direction="Output")
        out_devtpi = arcpy.Parameter(
            displayName=("Output TPI, standardized by neighborhood SD of TPI "
                         "(experimental)"),
            name="out_devtpi", datatype="DERasterDataset",
            parameterType="Optional", direction="Output")
        nb = _tpi_nbhd_params("nb_", "Neighborhood", 10, None)
        elev_units = arcpy.Parameter(
            displayName="Elevation units", name="elev_units", datatype="GPString",
            parameterType="Optional", direction="Input")
        elev_units.filter.type = "ValueList"
        elev_units.filter.list = hillshade.ELEV_UNITS
        return ([in_raster, out_tpi, out_dev, out_pctl, out_demstd, out_devtpi]
                + nb + [elev_units])

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        P["nb_inner"].enabled = (P["nb_shape"].valueAsText == "Annulus")
        inr, outr, units = P["in_raster"], P["out_tpi"], P["elev_units"]
        dem = inr.valueAsText
        if dem:
            detected, locked = self._detect_units(dem)
            if locked:
                if not units.altered or units.valueAsText == self._auto_units:
                    units.value = detected
                    self._auto_units = detected
                units.enabled = False
            else:
                units.enabled = True
            # Suggest an output name ONLY on the validation cycle where the DEM
            # itself just changed (in_raster.hasBeenValidated is False only for
            # the parameter the user just edited) -- never on cycles triggered by
            # editing other fields. This lets the user freely clear this optional
            # output; it will not be re-filled. (All five outputs are optional;
            # at least one is required.) hasBeenValidated is used instead of
            # instance state, which Pro does not guarantee across cycles.
            if not inr.hasBeenValidated:
                if not outr.valueAsText or outr.valueAsText == self._auto_out:
                    try:
                        base = _legalize(os.path.splitext(os.path.basename(
                            dem))[0] + "_TPI")
                        ws = arcpy.env.workspace or os.path.dirname(
                            arcpy.Describe(dem).catalogPath)
                        sug = _unique_name(base, ws)
                        outr.value = sug
                        self._auto_out = sug
                    except Exception:
                        pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        if not (P["out_tpi"].valueAsText or P["out_dev"].valueAsText
                or P["out_pctl"].valueAsText or P["out_demstd"].valueAsText
                or P["out_devtpi"].valueAsText):
            P["out_tpi"].setErrorMessage(
                "Choose at least one output raster (any of the five).")
        if P["nb_outer"].value is not None and P["nb_outer"].value <= 0:
            P["nb_outer"].setErrorMessage("The radius must be positive.")
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(tpi_tools)
            P = {p.name: p for p in parameters}
            lyrx = tpi_tools.run_tpi(
                in_raster=_resolve_raster_path(P["in_raster"]),
                out_raw=P["out_tpi"].valueAsText or None,
                out_dev=P["out_dev"].valueAsText or None,
                out_pctl=P["out_pctl"].valueAsText or None,
                out_demstd=P["out_demstd"].valueAsText or None,
                out_devtpi=P["out_devtpi"].valueAsText or None,
                shape=P["nb_shape"].valueAsText,
                outer=P["nb_outer"].value,
                inner=P["nb_inner"].value or 0.0,
                units=P["nb_units"].valueAsText,
                elev_units=P["elev_units"].valueAsText or "Meters",
                messages=messages)
            for pname, key in (("out_tpi", "raw"), ("out_dev", "dev"),
                               ("out_pctl", "pctl"), ("out_demstd", "demstd"),
                               ("out_devtpi", "dev_tpi")):
                _writeback_resolved_raster(P, pname)
                if lyrx and lyrx.get(key):
                    try:
                        P[pname].symbology = lyrx[key]
                    except Exception:
                        pass
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


# ----------------------------------------------------------------------------
#  TPI / Slope Position / Landform classification (shared helpers)
# ----------------------------------------------------------------------------
def _tpi_system_param(family, default_name):
    p = arcpy.Parameter(
        displayName="Classification system", name="system",
        datatype="GPString", parameterType="Required", direction="Input")
    p.filter.type = "ValueList"
    try:
        names = classification_store.system_names(family)
    except Exception:
        names = []
    p.filter.list = names
    if default_name in names:
        p.value = default_name
    elif names:
        p.value = names[0]
    return p


def _tpi_nbhd_params(prefix, disp, outer_default, category):
    shape = arcpy.Parameter(
        displayName=disp + " shape", name=prefix + "shape", datatype="GPString",
        parameterType="Required", direction="Input", category=category)
    shape.filter.type = "ValueList"
    shape.filter.list = tpi_tools.NBHD_SHAPES
    shape.value = "Circle"
    outer = arcpy.Parameter(
        displayName=disp + " radius", name=prefix + "outer", datatype="GPDouble",
        parameterType="Required", direction="Input", category=category)
    outer.value = outer_default
    inner = arcpy.Parameter(
        displayName=disp + " inner radius (annulus only)", name=prefix + "inner",
        datatype="GPDouble", parameterType="Optional", direction="Input",
        category=category)
    inner.value = 0
    units = arcpy.Parameter(
        displayName=disp + " radius units", name=prefix + "units",
        datatype="GPString", parameterType="Required", direction="Input",
        category=category)
    units.filter.type = "ValueList"
    units.filter.list = tpi_tools.RADIUS_UNITS
    units.value = "Cells"
    return [shape, outer, inner, units]


def _tpi_refresh_systems(P, family):
    try:
        P["system"].filter.list = classification_store.system_names(family)
    except Exception:
        pass


def _tpi_nbhd_spec(P, prefix, dem):
    return {"kind": "tpi", "dem": dem,
            "shape": P[prefix + "shape"].valueAsText,
            "outer": P[prefix + "outer"].value,
            "inner": P[prefix + "inner"].value or 0.0,
            "units": P[prefix + "units"].valueAsText}


# ---- source toggle + TPI-type / slope-units dropdown machinery --------------
_SRC_ONFLY = "Calculate TPI and Slope on-the-fly from DEM"
_SRC_EXISTING = "Use Existing TPI and Slope Rasters"
# (label shown in the dialog, code stored in the system/spec)
_TPI_TYPE_ONFLY = [("Raw (elevation units)", "raw"),
                   ("Neighborhood standard deviation", "dev"),
                   ("Percentile", "pctl")]
_TPI_TYPE_DECLARE = [("Raw (elevation units)", "raw"),
                     ("Neighborhood standard deviation", "dev"),
                     ("DEM-scale standard deviation", "demstd"),
                     ("Percentile", "pctl")]
_KIND_DEFAULT_LABEL = {"raw": "Raw (elevation units)",
                       "sd": "Neighborhood standard deviation",
                       "pctl": "Percentile"}


def _code_from_label(label, pairs):
    for lbl, code in pairs:
        if lbl == label:
            return code
    return None


def _label_from_code(code, pairs):
    for lbl, c in pairs:
        if c == code:
            return lbl
    return None


def _tpi_source_param():
    p = arcpy.Parameter(
        displayName="TPI and slope source", name="tpi_source",
        datatype="GPString", parameterType="Required", direction="Input")
    p.filter.type = "ValueList"
    p.filter.list = [_SRC_ONFLY, _SRC_EXISTING]
    p.value = _SRC_ONFLY
    return p


def _tpi_type_param(name, disp, pairs, category, optional=False):
    p = arcpy.Parameter(
        displayName=disp, name=name, datatype="GPString",
        parameterType=("Optional" if optional else "Required"),
        direction="Input", category=category)
    p.filter.type = "ValueList"
    p.filter.list = [lbl for (lbl, _c) in pairs]
    return p


def _slope_units_param(name, disp, category, optional=False):
    p = arcpy.Parameter(
        displayName=disp, name=name, datatype="GPString",
        parameterType=("Optional" if optional else "Required"),
        direction="Input", category=category)
    p.filter.type = "ValueList"
    p.filter.list = list(classification_store.SLOPE_UNITS)
    return p


def _save_output_param(name, disp, category):
    return arcpy.Parameter(
        displayName=disp, name=name, datatype="DERasterDataset",
        parameterType="Optional", direction="Output", category=category)


def _tpi_load_system_cached(tool, name, family):
    cache = getattr(tool, "_sys_cache", None)
    if cache is None:
        cache = tool._sys_cache = {}
    key = (family, name)
    if key not in cache:
        try:
            cache[key] = classification_store.load_system(name, family)
        except Exception:
            cache[key] = None
    return cache[key]


def _system_uses_role(system, role):
    """True if any class criterion in ``system`` references ``role``."""
    return any(cr.get("input") == role
               for c in system.get("classes", [])
               for cr in c.get("criteria", []))


def _system_tpi_kind(system, role):
    """The warning KIND (raw/sd/pctl) the system expects for a TPI role."""
    kinds = [tpi_tools._UNIT_KIND.get(cr.get("units", "raw"), "raw")
             for c in system.get("classes", [])
             for cr in c.get("criteria", []) if cr.get("input") == role]
    for want in ("sd", "pctl", "raw"):
        if want in kinds:
            return want
    return "raw"


def _tpi_apply_system_defaults(tool, P, family, tpi_type_roles, slope_units_name):
    """Default the on-the-fly TPI-type and slope-units dropdowns to what the
    selected system expects -- only while the user has not overridden them.
    ``tpi_type_roles`` is a list of (role, tpi_type_param_name)."""
    name = P["system"].valueAsText
    system = _tpi_load_system_cached(tool, name, family) if name else None
    if not system:
        return
    for role, pname in tpi_type_roles:
        par = P.get(pname)
        if par is None or par.altered:
            continue
        want = _KIND_DEFAULT_LABEL.get(_system_tpi_kind(system, role))
        if want:
            par.value = want
    if slope_units_name and P.get(slope_units_name) is not None:
        par = P[slope_units_name]
        su = system.get("slopeUnits")
        if su and not par.altered:
            par.value = su


def _tpi_toggle_enable(P, onfly_names, existing_names):
    onfly = P["tpi_source"].valueAsText != _SRC_EXISTING
    for n in onfly_names:
        if n in P:
            P[n].enabled = onfly
    for n in existing_names:
        if n in P:
            P[n].enabled = not onfly
    return onfly


def _tpi_clear_stale_saves(P, onfly, save_names):
    """In existing-rasters mode the optional save parameters MUST be EMPTIED,
    not merely disabled. They are OUTPUT parameters: any value left over from
    an earlier on-the-fly run makes Pro's geoprocessing framework PRE-DELETE
    that dataset (standard overwrite-output behavior, before execute() ever
    runs) the moment Run is clicked -- destroying the very raster the user is
    now supplying as an existing input. This was the vanishing-saved-raster
    bug: the raster saved fine, then the NEXT run silently deleted it."""
    if onfly:
        return
    for n in save_names:
        p = P.get(n)
        if p is not None and p.valueAsText:
            try:
                p.value = None
            except Exception:
                pass


def _cached_meta(tool, attr, path, reader):
    if not path:
        return None
    cache = getattr(tool, attr, None)
    if cache is None:
        cache = {}
        setattr(tool, attr, cache)
    if path not in cache:
        try:
            cache[path] = reader(path)
        except Exception:
            cache[path] = None
    return cache[path]


def _effective_tpi_type(tool, P, onfly, type_name, raster_name, declare_name):
    """Effective TPI-type code for one role given the current source mode."""
    if onfly:
        return _code_from_label(P[type_name].valueAsText, _TPI_TYPE_ONFLY)
    if P[declare_name].valueAsText:
        return _code_from_label(P[declare_name].valueAsText, _TPI_TYPE_DECLARE)
    return _cached_meta(tool, "_tpi_type_cache", _resolve_raster_path(P[raster_name]),
                        tpi_tools.read_tpi_type)


def _effective_slope_units(tool, P, onfly, units_name, raster_name, declare_name):
    if onfly:
        return P[units_name].valueAsText
    if P[declare_name].valueAsText:
        return P[declare_name].valueAsText
    return _cached_meta(tool, "_slope_units_cache",
                        _resolve_raster_path(P[raster_name]),
                        tpi_tools.read_slope_units)


def _tpi_autofill_declares(tool, P, onfly, tpi_pairs, slope_raster_name):
    """In existing-rasters mode, pre-select each 'Declare TPI type' / 'Declare
    slope units' dropdown from the stamped metadata of ITS OWN supplied raster --
    when our own tools generated it and recorded a type/units -- so the user
    sees the detected value. ``tpi_pairs`` is a list of (raster_param_name,
    declare_param_name), one pair per TPI raster (Landform declares its small-
    and large-neighborhood TPIs independently). Only while the user has not
    overridden the dropdown; a raster with no stamp leaves it blank."""
    if onfly:
        return
    for rn, dn in tpi_pairs:
        dt = P.get(dn)
        if dt is None or dt.altered:
            continue
        code = _cached_meta(tool, "_tpi_type_cache",
                            _resolve_raster_path(P[rn]), tpi_tools.read_tpi_type)
        dt.value = _label_from_code(code, _TPI_TYPE_DECLARE) if code else None
    ds = P.get("declare_slope_units")
    if ds is not None and not ds.altered:
        su = _cached_meta(tool, "_slope_units_cache",
                          _resolve_raster_path(P[slope_raster_name]),
                          tpi_tools.read_slope_units)
        ds.value = su.capitalize() if su else None


def _build_tpi_source(P, onfly, dem, prefix, raster_name, declare_name, save_name,
                      type_name="tpi_type"):
    """One TPI role's ``sources`` spec (on-the-fly from the DEM, or supplied).
    ``type_name`` is that role's own on-the-fly TPI-type dropdown (Landform has
    one per neighborhood scale; Slope Position the single default)."""
    if onfly:
        spec = _tpi_nbhd_spec(P, prefix, dem)
        spec["tpi_type"] = _code_from_label(
            P[type_name].valueAsText, _TPI_TYPE_ONFLY) or "dev"
        if save_name and P[save_name].valueAsText:
            spec["save"] = P[save_name].valueAsText
        return spec
    spec = {"kind": "tpi", "raster": _resolve_raster_path(P[raster_name])}
    dc = _code_from_label(P[declare_name].valueAsText, _TPI_TYPE_DECLARE)
    if dc:
        spec["declared_type"] = dc
    return spec


def _build_slope_source(P, onfly, dem, raster_name, declare_name, save_name):
    if onfly:
        spec = {"kind": "slope", "dem": dem,
                "elev_units": P["elev_units"].valueAsText or "Meters",
                "slope_units": P["slope_units"].valueAsText or "Degrees"}
        if save_name and P[save_name].valueAsText:
            spec["save"] = P[save_name].valueAsText
        return spec
    spec = {"kind": "slope", "raster": _resolve_raster_path(P[raster_name])}
    du = P[declare_name].valueAsText
    if du:
        spec["declared_units"] = du
    return spec


class SlopePositionClassification(object):
    """Slope Position classification: classify terrain into slope-position
    classes (valley, lower/middle/upper slope, flat, ridge) from a TPI (and
    slope), using a saved classification system. Weiss 2001; Jenness TPI."""

    _ONFLY_CAT = "Calculate on-the-fly (from DEM)"
    _EXIST_CAT = "Use existing rasters"
    _ONFLY = ("in_raster", "nb_shape", "nb_outer", "nb_inner", "nb_units",
              "tpi_type", "elev_units", "slope_units",
              "save_tpi", "save_slope")
    _EXIST = ("in_tpi", "in_slope", "declare_tpi_type", "declare_slope_units")

    def __init__(self):
        self.label = "Slope Position Classification"
        self.description = (
            "Classifies a DEM into slope-position classes using a saved "
            "classification system (e.g. Weiss 6-class or Dickson & Beier "
            "4-class). Choose whether the tool computes the TPI and slope "
            "on-the-fly from a DEM (no Spatial Analyst) or uses existing TPI "
            "and slope rasters you supply. Manage the class rules and colors "
            "with the Classification System Builder.")
        self.category = "Topographic Analysis Tools"
        self.canRunInBackground = False
        self._auto_out = None
        self._auto_units = None

    _detect_units = EnhancedHillshade._detect_units

    def getParameterInfo(self):
        source = _tpi_source_param()
        in_raster = arcpy.Parameter(
            displayName="Input elevation raster (DEM)",
            name="in_raster", datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Optional", direction="Input", category=self._ONFLY_CAT)
        system = _tpi_system_param("slope_position", "Weiss 6-Class Slope Position")
        system.category = "Classification"
        out_raster = arcpy.Parameter(
            displayName="Output slope-position raster", name="out_raster",
            datatype="DERasterDataset", parameterType="Required",
            direction="Output", category="Output")
        oc = self._ONFLY_CAT
        nb = _tpi_nbhd_params("nb_", "Neighborhood", 10, oc)
        tpi_type = _tpi_type_param("tpi_type", "TPI type (on-the-fly)",
                                   _TPI_TYPE_ONFLY, oc)
        tpi_type.value = _TPI_TYPE_ONFLY[1][0]                 # dev by default
        elev_units = arcpy.Parameter(
            displayName="Elevation units", name="elev_units", datatype="GPString",
            parameterType="Optional", direction="Input", category=oc)
        elev_units.filter.type = "ValueList"
        elev_units.filter.list = hillshade.ELEV_UNITS
        slope_units = _slope_units_param("slope_units", "Slope output units", oc)
        slope_units.value = classification_store.SLOPE_UNITS[0]
        save_tpi = _save_output_param(
            "save_tpi", "Save generated TPI raster (optional)", oc)
        save_slope = _save_output_param(
            "save_slope", "Save generated slope raster (optional)", oc)
        ec = self._EXIST_CAT
        in_tpi = arcpy.Parameter(
            displayName="Existing TPI raster", name="in_tpi",
            datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Optional", direction="Input", category=ec)
        in_slope = arcpy.Parameter(
            displayName="Existing slope raster", name="in_slope",
            datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Optional", direction="Input", category=ec)
        declare_tpi = _tpi_type_param(
            "declare_tpi_type", "Declare TPI type (optional, for warnings)",
            _TPI_TYPE_DECLARE, ec, optional=True)
        declare_slope = _slope_units_param(
            "declare_slope_units", "Declare slope units (optional, for warnings)",
            ec, optional=True)
        return ([source, in_raster] + nb +
                [tpi_type, elev_units, slope_units, save_tpi,
                 save_slope, in_tpi, in_slope, declare_tpi, declare_slope,
                 system, out_raster])

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        _tpi_refresh_systems(P, "slope_position")
        onfly = _tpi_toggle_enable(P, self._ONFLY, self._EXIST)
        _tpi_clear_stale_saves(P, onfly, ("save_tpi", "save_slope"))
        _tpi_apply_system_defaults(self, P, "slope_position",
                                   [("tpi", "tpi_type")], "slope_units")
        _tpi_autofill_declares(self, P, onfly,
                               [("in_tpi", "declare_tpi_type")], "in_slope")
        P["nb_inner"].enabled = (onfly and P["nb_shape"].valueAsText == "Annulus")
        units = P["elev_units"]
        primary = (P["in_raster"].valueAsText if onfly
                   else P["in_tpi"].valueAsText)
        if onfly and P["in_raster"].valueAsText:
            detected, locked = self._detect_units(P["in_raster"].valueAsText)
            if locked:
                if not units.altered or units.valueAsText == self._auto_units:
                    units.value = detected
                    self._auto_units = detected
                units.enabled = False
            else:
                units.enabled = True
        outr = P["out_raster"]
        if primary and (not outr.altered or outr.valueAsText == self._auto_out):
            try:
                base = _legalize(os.path.splitext(os.path.basename(
                    primary))[0] + "_SlopePos")
                ws = arcpy.env.workspace or os.path.dirname(
                    arcpy.Describe(primary).catalogPath)
                sug = _unique_name(base, ws)
                outr.value = sug
                self._auto_out = sug
            except Exception:
                pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        onfly = P["tpi_source"].valueAsText != _SRC_EXISTING
        if not P["system"].filter.list:
            P["system"].setWarningMessage(
                "No slope-position classification systems found. Create one "
                "with the Classification System Builder, or reinstall to "
                "restore the bundled defaults.")
        if onfly:
            if not P["in_raster"].valueAsText:
                P["in_raster"].setErrorMessage(
                    "Provide a DEM, or switch to 'Use Existing TPI and Slope "
                    "Rasters'.")
            if (P["nb_outer"].value is not None and P["nb_outer"].value <= 0):
                P["nb_outer"].setErrorMessage("The radius must be positive.")
        else:
            if not P["in_tpi"].valueAsText:
                P["in_tpi"].setErrorMessage(
                    "Provide an existing TPI raster, or switch to on-the-fly.")
        system = _tpi_load_system_cached(self, P["system"].valueAsText,
                                         "slope_position")
        if system:
            if (not onfly and _system_uses_role(system, "slope")
                    and not P["in_slope"].valueAsText):
                P["in_slope"].setErrorMessage(
                    "This system uses slope; provide an existing slope raster.")
            rtype = _effective_tpi_type(self, P, onfly, "tpi_type", "in_tpi",
                                        "declare_tpi_type")
            w = tpi_tools.tpi_type_warning(system, "tpi", rtype)
            if w:
                (P["tpi_type"] if onfly else P["in_tpi"]).setWarningMessage(w)
            su = _effective_slope_units(self, P, onfly, "slope_units",
                                        "in_slope", "declare_slope_units")
            w = tpi_tools.slope_units_warning(system, su)
            if w:
                (P["slope_units"] if onfly else P["in_slope"]).setWarningMessage(w)
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(classification_store)
            importlib.reload(tpi_tools)
            P = {p.name: p for p in parameters}
            onfly = P["tpi_source"].valueAsText != _SRC_EXISTING
            dem = _resolve_raster_path(P["in_raster"])
            system = classification_store.load_system(
                P["system"].valueAsText, "slope_position")
            ref = dem if onfly else (_resolve_raster_path(P["in_tpi"])
                                     or _resolve_raster_path(P["in_slope"]))
            sources = {}
            for inp in system["inputs"]:
                role, kind = inp["role"], inp.get("kind", "external")
                if kind == "tpi":
                    sources[role] = _build_tpi_source(
                        P, onfly, dem, "nb_", "in_tpi", "declare_tpi_type",
                        "save_tpi")
                elif kind == "slope":
                    sources[role] = _build_slope_source(
                        P, onfly, dem, "in_slope", "declare_slope_units",
                        "save_slope")
            lyrx = tpi_tools.run_classification(
                "slope_position", ref, P["out_raster"].valueAsText, system,
                sources, elev_units=P["elev_units"].valueAsText or "Meters",
                messages=messages)
            _writeback_resolved_raster(P, "out_raster")
            if lyrx:
                try:
                    P["out_raster"].symbology = lyrx
                except Exception:
                    pass
            for sp in ("save_tpi", "save_slope"):
                if onfly and P[sp].valueAsText:
                    _writeback_saved_output(P, sp)
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class LandformClassification(object):
    """Landform classification: classify terrain into landform categories
    (canyons, valleys, plains, open/upper slopes, ridges, peaks) from a small-
    and a large-neighborhood TPI plus slope, using a saved classification
    system (e.g. Weiss 10-class). Weiss 2001; Jenness TPI."""

    _ONFLY_CAT = "Calculate on-the-fly (from DEM)"
    _EXIST_CAT = "Use existing rasters"
    _ONFLY = ("in_raster", "sm_shape", "sm_outer", "sm_inner", "sm_units",
              "tpi_type_small", "lg_shape", "lg_outer", "lg_inner", "lg_units",
              "tpi_type_large", "elev_units", "slope_units",
              "save_tpi_small", "save_tpi_large", "save_slope")
    _EXIST = ("in_tpi_small", "in_tpi_large", "in_slope",
              "declare_tpi_type_small", "declare_tpi_type_large",
              "declare_slope_units")

    def __init__(self):
        self.label = "Landform Classification"
        self.description = (
            "Classifies a DEM into landform categories using a saved "
            "classification system (e.g. Weiss 10-class). Choose whether the "
            "tool computes two TPIs -- at a small and a large neighborhood -- "
            "and slope on-the-fly from a DEM (no Spatial Analyst), or uses "
            "existing TPI and slope rasters you supply. Manage the class rules "
            "and colors with the Classification System Builder.")
        self.category = "Topographic Analysis Tools"
        self.canRunInBackground = False
        self._auto_out = None
        self._auto_units = None

    _detect_units = EnhancedHillshade._detect_units

    def getParameterInfo(self):
        source = _tpi_source_param()
        in_raster = arcpy.Parameter(
            displayName="Input elevation raster (DEM)",
            name="in_raster", datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Optional", direction="Input", category=self._ONFLY_CAT)
        system = _tpi_system_param("landform", "Weiss 10-Class Landform")
        system.category = "Classification"
        out_raster = arcpy.Parameter(
            displayName="Output landform raster", name="out_raster",
            datatype="DERasterDataset", parameterType="Required",
            direction="Output", category="Output")
        oc = self._ONFLY_CAT
        sm = _tpi_nbhd_params("sm_", "Small neighborhood", 3, oc)
        lg = _tpi_nbhd_params("lg_", "Large neighborhood", 15, oc)
        tpi_type_s = _tpi_type_param(
            "tpi_type_small", "Small-neighborhood TPI type (on-the-fly)",
            _TPI_TYPE_ONFLY, oc)
        tpi_type_s.value = _TPI_TYPE_ONFLY[1][0]               # dev by default
        tpi_type_l = _tpi_type_param(
            "tpi_type_large", "Large-neighborhood TPI type (on-the-fly)",
            _TPI_TYPE_ONFLY, oc)
        tpi_type_l.value = _TPI_TYPE_ONFLY[1][0]
        elev_units = arcpy.Parameter(
            displayName="Elevation units", name="elev_units", datatype="GPString",
            parameterType="Optional", direction="Input", category=oc)
        elev_units.filter.type = "ValueList"
        elev_units.filter.list = hillshade.ELEV_UNITS
        slope_units = _slope_units_param("slope_units", "Slope output units", oc)
        slope_units.value = classification_store.SLOPE_UNITS[0]
        save_ts = _save_output_param(
            "save_tpi_small", "Save generated small-neighborhood TPI (optional)", oc)
        save_tl = _save_output_param(
            "save_tpi_large", "Save generated large-neighborhood TPI (optional)", oc)
        save_slope = _save_output_param(
            "save_slope", "Save generated slope raster (optional)", oc)
        ec = self._EXIST_CAT
        in_tpi_s = arcpy.Parameter(
            displayName="Existing small-neighborhood TPI", name="in_tpi_small",
            datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Optional", direction="Input", category=ec)
        in_tpi_l = arcpy.Parameter(
            displayName="Existing large-neighborhood TPI", name="in_tpi_large",
            datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Optional", direction="Input", category=ec)
        in_slope = arcpy.Parameter(
            displayName="Existing slope raster", name="in_slope",
            datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Optional", direction="Input", category=ec)
        declare_tpi_s = _tpi_type_param(
            "declare_tpi_type_small",
            "Declare small-neighborhood TPI type (optional, for warnings)",
            _TPI_TYPE_DECLARE, ec, optional=True)
        declare_tpi_l = _tpi_type_param(
            "declare_tpi_type_large",
            "Declare large-neighborhood TPI type (optional, for warnings)",
            _TPI_TYPE_DECLARE, ec, optional=True)
        declare_slope = _slope_units_param(
            "declare_slope_units", "Declare slope units (optional, for warnings)",
            ec, optional=True)
        # each neighborhood followed by its own TPI-type dropdown (on-the-fly),
        # and each raster followed by its own declare dropdown (existing)
        return ([source, in_raster] + sm + [tpi_type_s] + lg + [tpi_type_l] +
                [elev_units, slope_units, save_ts,
                 save_tl, save_slope, in_tpi_s, declare_tpi_s, in_tpi_l,
                 declare_tpi_l, in_slope, declare_slope, system, out_raster])

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        _tpi_refresh_systems(P, "landform")
        onfly = _tpi_toggle_enable(P, self._ONFLY, self._EXIST)
        _tpi_clear_stale_saves(P, onfly, ("save_tpi_small", "save_tpi_large",
                                          "save_slope"))
        _tpi_apply_system_defaults(self, P, "landform",
                                   [("tpi_small", "tpi_type_small"),
                                    ("tpi_large", "tpi_type_large")],
                                   "slope_units")
        _tpi_autofill_declares(self, P, onfly,
                               [("in_tpi_small", "declare_tpi_type_small"),
                                ("in_tpi_large", "declare_tpi_type_large")],
                               "in_slope")
        P["sm_inner"].enabled = (onfly and P["sm_shape"].valueAsText == "Annulus")
        P["lg_inner"].enabled = (onfly and P["lg_shape"].valueAsText == "Annulus")
        units = P["elev_units"]
        primary = (P["in_raster"].valueAsText if onfly
                   else (P["in_tpi_small"].valueAsText
                         or P["in_tpi_large"].valueAsText))
        if onfly and P["in_raster"].valueAsText:
            detected, locked = self._detect_units(P["in_raster"].valueAsText)
            if locked:
                if not units.altered or units.valueAsText == self._auto_units:
                    units.value = detected
                    self._auto_units = detected
                units.enabled = False
            else:
                units.enabled = True
        outr = P["out_raster"]
        if primary and (not outr.altered or outr.valueAsText == self._auto_out):
            try:
                base = _legalize(os.path.splitext(os.path.basename(
                    primary))[0] + "_Landform")
                ws = arcpy.env.workspace or os.path.dirname(
                    arcpy.Describe(primary).catalogPath)
                sug = _unique_name(base, ws)
                outr.value = sug
                self._auto_out = sug
            except Exception:
                pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        onfly = P["tpi_source"].valueAsText != _SRC_EXISTING
        if not P["system"].filter.list:
            P["system"].setWarningMessage(
                "No landform classification systems found. Create one with the "
                "Classification System Builder, or reinstall to restore the "
                "bundled defaults.")
        if onfly:
            if not P["in_raster"].valueAsText:
                P["in_raster"].setErrorMessage(
                    "Provide a DEM, or switch to 'Use Existing TPI and Slope "
                    "Rasters'.")
            for k in ("sm_outer", "lg_outer"):
                if P[k].value is not None and P[k].value <= 0:
                    P[k].setErrorMessage("The radius must be positive.")
        else:
            for pn, lbl in (("in_tpi_small", "small-neighborhood"),
                            ("in_tpi_large", "large-neighborhood")):
                if not P[pn].valueAsText:
                    P[pn].setErrorMessage(
                        "Provide the existing {} TPI raster, or switch to "
                        "on-the-fly.".format(lbl))
        system = _tpi_load_system_cached(self, P["system"].valueAsText, "landform")
        if system:
            if (not onfly and _system_uses_role(system, "slope")
                    and not P["in_slope"].valueAsText):
                P["in_slope"].setErrorMessage(
                    "This system uses slope; provide an existing slope raster.")
            for role, rp, dn, tn in (
                    ("tpi_small", "in_tpi_small", "declare_tpi_type_small",
                     "tpi_type_small"),
                    ("tpi_large", "in_tpi_large", "declare_tpi_type_large",
                     "tpi_type_large")):
                rtype = _effective_tpi_type(self, P, onfly, tn, rp, dn)
                w = tpi_tools.tpi_type_warning(system, role, rtype)
                if w:
                    (P[tn] if onfly else P[rp]).setWarningMessage(w)
            su = _effective_slope_units(self, P, onfly, "slope_units",
                                        "in_slope", "declare_slope_units")
            w = tpi_tools.slope_units_warning(system, su)
            if w:
                (P["slope_units"] if onfly else P["in_slope"]).setWarningMessage(w)
        # Scale sanity check: the small TPI's neighborhood should be SMALLER
        # than the large one's. On-the-fly compares the entered radii; existing
        # mode compares the radii stamped in the rasters' metadata by our TPI
        # tools (unstamped rasters -- e.g. made before v1.31.1, or by other
        # software -- cannot be checked).
        if onfly:
            w = tpi_tools.tpi_scale_warning(
                (P["sm_outer"].value, P["sm_units"].valueAsText or "Cells"),
                (P["lg_outer"].value, P["lg_units"].valueAsText or "Cells"))
            if w:
                P["sm_outer"].setWarningMessage(w)
                P["lg_outer"].setWarningMessage(w)
        else:
            nb_s = _cached_meta(self, "_tpi_nbhd_cache",
                                _resolve_raster_path(P["in_tpi_small"]),
                                tpi_tools.read_tpi_nbhd)
            nb_l = _cached_meta(self, "_tpi_nbhd_cache",
                                _resolve_raster_path(P["in_tpi_large"]),
                                tpi_tools.read_tpi_nbhd)
            w = tpi_tools.tpi_scale_warning(nb_s, nb_l)
            if w:
                P["in_tpi_small"].setWarningMessage(w)
                P["in_tpi_large"].setWarningMessage(w)
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(classification_store)
            importlib.reload(tpi_tools)
            P = {p.name: p for p in parameters}
            onfly = P["tpi_source"].valueAsText != _SRC_EXISTING
            dem = _resolve_raster_path(P["in_raster"])
            system = classification_store.load_system(
                P["system"].valueAsText, "landform")
            ref = dem if onfly else (_resolve_raster_path(P["in_tpi_small"])
                                     or _resolve_raster_path(P["in_tpi_large"])
                                     or _resolve_raster_path(P["in_slope"]))
            role_prefix = {
                "tpi_small": ("sm_", "in_tpi_small", "declare_tpi_type_small",
                              "save_tpi_small", "tpi_type_small"),
                "tpi_large": ("lg_", "in_tpi_large", "declare_tpi_type_large",
                              "save_tpi_large", "tpi_type_large")}
            sources = {}
            for inp in system["inputs"]:
                role, kind = inp["role"], inp.get("kind", "external")
                if kind == "tpi":
                    if role not in role_prefix:
                        raise arcpy.ExecuteError(
                            "Unsupported TPI input role '{}' in system '{}': "
                            "this tool binds only 'tpi_small' and 'tpi_large'. "
                            "Edit the system in the Classification System "
                            "Builder.".format(role, system["name"]))
                    pre, rp, dn, sv, tn = role_prefix[role]
                    sources[role] = _build_tpi_source(
                        P, onfly, dem, pre, rp, dn, sv, type_name=tn)
                elif kind == "slope":
                    sources[role] = _build_slope_source(
                        P, onfly, dem, "in_slope", "declare_slope_units",
                        "save_slope")
            lyrx = tpi_tools.run_classification(
                "landform", ref, P["out_raster"].valueAsText, system, sources,
                elev_units=P["elev_units"].valueAsText or "Meters",
                messages=messages)
            _writeback_resolved_raster(P, "out_raster")
            if lyrx:
                try:
                    P["out_raster"].symbology = lyrx
                except Exception:
                    pass
            for sp in ("save_tpi_small", "save_tpi_large", "save_slope"):
                if onfly and P[sp].valueAsText:
                    _writeback_saved_output(P, sp)
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class GeneralRasterClassification(object):
    """General single-raster classification: classify any raster into
    categories using a saved 'general' classification system (threshold rules
    on the raster's raw or standardized values). Jenness TPI extension."""

    def __init__(self):
        self.label = "General Raster Classification"
        self.description = (
            "Classifies any single raster into categories using a saved "
            "'general' classification system (threshold rules on the raster's "
            "raw or whole-raster standardized values). Similar in purpose to "
            "Esri's standard Reclassify tool, except that the classification "
            "scheme is authored once, as a reusable named system, in the "
            "Classification System Builder; that each output class stores a "
            "name (and color) with the raster; and that no Spatial Analyst or "
            "3D Analyst extension is required.")
        self.category = "Topographic Analysis Tools"
        self.canRunInBackground = False
        self._auto_out = None

    def getParameterInfo(self):
        in_raster = arcpy.Parameter(
            displayName="Input raster (single band)", name="in_raster",
            datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Required", direction="Input")
        out_raster = arcpy.Parameter(
            displayName="Output classified raster", name="out_raster",
            datatype="DERasterDataset", parameterType="Required", direction="Output")
        system = _tpi_system_param("general", "Basic 4-Class (Standardized Bands)")
        return [in_raster, out_raster, system]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        _tpi_refresh_systems(P, "general")
        inr, outr = P["in_raster"], P["out_raster"]
        if inr.valueAsText and (not outr.altered or outr.valueAsText == self._auto_out):
            try:
                base = _legalize(os.path.splitext(os.path.basename(
                    inr.valueAsText))[0] + "_Classified")
                ws = arcpy.env.workspace or os.path.dirname(
                    arcpy.Describe(inr.valueAsText).catalogPath)
                sug = _unique_name(base, ws)
                outr.value = sug
                self._auto_out = sug
            except Exception:
                pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        if not P["system"].filter.list:
            P["system"].setWarningMessage(
                "No general classification systems found. Create one with the "
                "Classification System Builder, or reinstall to restore the "
                "bundled defaults.")
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(classification_store)
            importlib.reload(tpi_tools)
            P = {p.name: p for p in parameters}
            grid = _resolve_raster_path(P["in_raster"])
            system = classification_store.load_system(
                P["system"].valueAsText, "general")
            externals = [inp for inp in system["inputs"]
                         if inp.get("kind", "external") == "external"]
            if len(externals) != 1:
                raise arcpy.ExecuteError(
                    "This tool supports general systems with exactly one input "
                    "raster; '{}' declares {}.".format(system["name"],
                                                       len(externals)))
            role = externals[0]["role"]
            # whole-raster standardize the grid iff the system thresholds its
            # standardized (z-score) values; raw-unit systems classify as-is
            standardize = any(
                cr.get("units") == "standardized"
                for c in system["classes"] for cr in c["criteria"]
                if cr.get("input") == role)
            sources = {role: {"kind": "external", "raster": grid,
                              "standardize": standardize}}
            lyrx = tpi_tools.run_classification(
                "general", grid, P["out_raster"].valueAsText, system, sources,
                messages=messages)
            _writeback_resolved_raster(P, "out_raster")
            if lyrx:
                try:
                    P["out_raster"].symbology = lyrx
                except Exception:
                    pass
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class LSRIOnDEM(object):
    """Land Surface Ruggedness Index (LSRI), computed on the fly from a DEM:
    generates contours (matching Esri's own Contour tool's interval / base /
    z-factor logic, unsmoothed), then reports total contour length within a
    circular neighborhood of each cell (Beasom et al. 1983)."""

    def __init__(self):
        self.label = "LSRI on DEM"
        self.description = (
            "Computes the Land Surface Ruggedness Index (LSRI) directly from "
            "a DEM: generates contours on the fly (the same Contour interval "
            "/ Base contour / Z factor logic as Esri's own Contour tool, "
            "unsmoothed), then reports the total length of contour line "
            "within a circular neighborhood of each cell (Beasom, Wiggers, "
            "and Giardino 1983) -- higher values mean more, or more "
            "convoluted, contour line nearby, i.e. more rugged terrain. The "
            "derived contours may optionally be saved.")
        self.category = "Topographic Analysis Tools"
        self.canRunInBackground = False
        self._auto_out = None
        self._auto_contours = None

    def getParameterInfo(self):
        in_raster = arcpy.Parameter(
            displayName="Input elevation raster (single band)", name="in_raster",
            datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Required", direction="Input")
        out_raster = arcpy.Parameter(
            displayName="Output LSRI raster", name="out_raster",
            datatype="DERasterDataset", parameterType="Required", direction="Output")
        contour_interval = arcpy.Parameter(
            displayName="Contour interval", name="contour_interval",
            datatype="GPDouble", parameterType="Required", direction="Input")
        base_contour = arcpy.Parameter(
            displayName="Base contour", name="base_contour",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        base_contour.value = 0.0
        z_factor = arcpy.Parameter(
            displayName="Z factor", name="z_factor",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        z_factor.value = 1.0
        radius = arcpy.Parameter(
            displayName="Neighborhood radius", name="radius",
            datatype="GPDouble", parameterType="Required", direction="Input")
        radius_units = arcpy.Parameter(
            displayName="Neighborhood radius units", name="radius_units",
            datatype="GPString", parameterType="Required", direction="Input")
        radius_units.filter.type = "ValueList"
        radius_units.filter.list = lsri.RADIUS_UNITS
        radius_units.value = "Meters"
        length_units = arcpy.Parameter(
            displayName="Length units", name="length_units",
            datatype="GPString", parameterType="Optional", direction="Input")
        length_units.filter.type = "ValueList"
        length_units.filter.list = lsri.LENGTH_UNITS
        length_units.value = "Meters"
        out_cell_size = arcpy.Parameter(
            displayName="Output cell size (default: same as input DEM)",
            name="out_cell_size", datatype="GPDouble", parameterType="Optional",
            direction="Input", category="Output options")
        save_contours = arcpy.Parameter(
            displayName="Save the contour feature class", name="save_contours",
            datatype="GPBoolean", parameterType="Optional", direction="Input")
        save_contours.value = False
        out_contours = arcpy.Parameter(
            displayName="Output contour feature class", name="out_contours",
            datatype="DEFeatureClass", parameterType="Optional", direction="Output")
        out_contours.enabled = False
        params = [in_raster, out_raster, contour_interval, base_contour,
                  z_factor, radius, radius_units, length_units, out_cell_size,
                  save_contours, out_contours]
        saved = _load_tool_defaults("LSRIOnDEM")
        for p in (contour_interval, base_contour, z_factor, radius,
                  radius_units, length_units):
            if p.name in saved:
                try:
                    p.value = saved[p.name]
                except Exception:
                    pass
        return params

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        inr, outr = P["in_raster"], P["out_raster"]
        if inr.valueAsText and (not outr.altered or outr.valueAsText == self._auto_out):
            try:
                base = _legalize(os.path.splitext(
                    os.path.basename(inr.valueAsText))[0] + "_LSRI")
                ws = arcpy.env.workspace or os.path.dirname(
                    arcpy.Describe(inr.valueAsText).catalogPath)
                sug = _unique_name(base, ws)
                outr.value = sug
                self._auto_out = sug
            except Exception:
                pass
        on = bool(P["save_contours"].value)
        P["out_contours"].enabled = on
        # disabled OUTPUT params must be emptied -- a leftover value would be
        # pre-deleted by the GP framework on the next Run (overwrite-output)
        if not on and P["out_contours"].valueAsText:
            P["out_contours"].value = None
        if on and inr.valueAsText and (not P["out_contours"].altered or
                                       P["out_contours"].valueAsText == self._auto_contours):
            try:
                base = _legalize(os.path.splitext(
                    os.path.basename(inr.valueAsText))[0] + "_Contours")
                ws = arcpy.env.workspace or os.path.dirname(
                    arcpy.Describe(inr.valueAsText).catalogPath)
                sug = _unique_name(base, ws)
                P["out_contours"].value = sug
                self._auto_contours = sug
            except Exception:
                pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        if P["in_raster"].valueAsText:
            try:
                if arcpy.Describe(P["in_raster"].valueAsText).bandCount != 1:
                    P["in_raster"].setErrorMessage(
                        "The elevation raster must be single band.")
            except Exception:
                pass
        ci = P["contour_interval"].value
        if ci is not None and ci <= 0:
            P["contour_interval"].setErrorMessage("The contour interval must be positive.")
        r = P["radius"].value
        if r is not None and r <= 0:
            P["radius"].setErrorMessage("The neighborhood radius must be positive.")
        ocs = P["out_cell_size"].value
        if ocs is not None and ocs <= 0:
            P["out_cell_size"].setErrorMessage("The output cell size must be positive.")
        if P["save_contours"].value and not P["out_contours"].valueAsText:
            P["out_contours"].setErrorMessage(
                "Specify an output contour feature class (or uncheck "
                "'Save the contour feature class').")
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(lsri)
            P = {p.name: p for p in parameters}
            out_lyrx = lsri.run_lsri_on_dem(
                in_raster=P["in_raster"].valueAsText,
                out_raster=P["out_raster"].valueAsText,
                contour_interval=P["contour_interval"].value,
                base_contour=P["base_contour"].value,
                z_factor=P["z_factor"].value,
                radius=P["radius"].value,
                radius_units=P["radius_units"].valueAsText or "Meters",
                length_units=P["length_units"].valueAsText or "Meters",
                out_contours=(P["out_contours"].valueAsText
                             if P["save_contours"].value else None),
                out_cell_size=P["out_cell_size"].value,
                messages=messages)
            _writeback_resolved_raster(P, "out_raster")
            if out_lyrx:
                try:
                    P["out_raster"].symbology = out_lyrx
                except Exception as e:
                    messages.addWarningMessage("Could not set output symbology: {}".format(e))
            _save_tool_defaults("LSRIOnDEM", {
                "contour_interval": P["contour_interval"].value,
                "base_contour": P["base_contour"].value,
                "z_factor": P["z_factor"].value,
                "radius": P["radius"].value,
                "radius_units": P["radius_units"].valueAsText,
                "length_units": P["length_units"].valueAsText,
            })
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class LSRIOnContourPolylines(object):
    """Land Surface Ruggedness Index (LSRI), computed directly from an
    existing contour (or any polyline) feature class: total polyline length
    within a circular neighborhood of each cell (Beasom et al. 1983)."""

    def __init__(self):
        self.label = "LSRI on Contours"
        self.description = (
            "Computes the Land Surface Ruggedness Index (LSRI) directly from "
            "an existing contour (or any polyline) feature class: the total "
            "length of polyline within a circular neighborhood of each cell "
            "(Beasom, Wiggers, and Giardino 1983) -- higher values mean "
            "more, or more convoluted, line nearby. If the input has a "
            "selection, only the selected features are used.")
        self.category = "Topographic Analysis Tools"
        self.canRunInBackground = False
        self._auto_out = None
        self._auto_cell_size = None

    def getParameterInfo(self):
        in_polylines = arcpy.Parameter(
            displayName="Input polyline features", name="in_polylines",
            datatype="GPFeatureLayer", parameterType="Required", direction="Input")
        in_polylines.filter.list = ["Polyline"]
        out_raster = arcpy.Parameter(
            displayName="Output LSRI raster", name="out_raster",
            datatype="DERasterDataset", parameterType="Required", direction="Output")
        cell_size = arcpy.Parameter(
            displayName="Cell size", name="cell_size",
            datatype="GPDouble", parameterType="Required", direction="Input")
        radius = arcpy.Parameter(
            displayName="Neighborhood radius", name="radius",
            datatype="GPDouble", parameterType="Required", direction="Input")
        radius_units = arcpy.Parameter(
            displayName="Neighborhood radius units", name="radius_units",
            datatype="GPString", parameterType="Required", direction="Input")
        radius_units.filter.type = "ValueList"
        radius_units.filter.list = lsri.RADIUS_UNITS
        radius_units.value = "Meters"
        length_units = arcpy.Parameter(
            displayName="Length units", name="length_units",
            datatype="GPString", parameterType="Optional", direction="Input")
        length_units.filter.type = "ValueList"
        length_units.filter.list = lsri.LENGTH_UNITS
        length_units.value = "Meters"
        params = [in_polylines, out_raster, cell_size, radius, radius_units,
                  length_units]
        saved = _load_tool_defaults("LSRIOnContourPolylines")
        for p in (radius, radius_units, length_units):
            if p.name in saved:
                try:
                    p.value = saved[p.name]
                except Exception:
                    pass
        return params

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        inl, outr, cs = P["in_polylines"], P["out_raster"], P["cell_size"]
        if inl.valueAsText:
            if not outr.altered or outr.valueAsText == self._auto_out:
                try:
                    base = _legalize(os.path.splitext(
                        os.path.basename(inl.valueAsText))[0] + "_LSRI")
                    ws = arcpy.env.workspace or os.path.dirname(
                        arcpy.Describe(inl.valueAsText).catalogPath)
                    sug = _unique_name(base, ws)
                    outr.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
            if not cs.altered or cs.value == self._auto_cell_size:
                try:
                    importlib.reload(lsri)
                    sug = lsri.default_cell_size_from_extent(inl.valueAsText)
                    if sug:
                        cs.value = sug
                        self._auto_cell_size = sug
                except Exception:
                    pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        cs = P["cell_size"].value
        if cs is not None and cs <= 0:
            P["cell_size"].setErrorMessage("The cell size must be positive.")
        r = P["radius"].value
        if r is not None and r <= 0:
            P["radius"].setErrorMessage("The neighborhood radius must be positive.")
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(lsri)
            P = {p.name: p for p in parameters}
            out_lyrx = lsri.run_lsri_on_contours(
                in_polylines=P["in_polylines"].valueAsText,
                out_raster=P["out_raster"].valueAsText,
                cell_size=P["cell_size"].value,
                radius=P["radius"].value,
                radius_units=P["radius_units"].valueAsText or "Meters",
                length_units=P["length_units"].valueAsText or "Meters",
                messages=messages)
            _writeback_resolved_raster(P, "out_raster")
            if out_lyrx:
                try:
                    P["out_raster"].symbology = out_lyrx
                except Exception as e:
                    messages.addWarningMessage("Could not set output symbology: {}".format(e))
            _save_tool_defaults("LSRIOnContourPolylines", {
                "radius": P["radius"].value,
                "radius_units": P["radius_units"].valueAsText,
                "length_units": P["length_units"].valueAsText,
            })
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.



class DiversityIndices(object):
    """Diversity Indices -- neighborhood diversity of a CATEGORICAL raster
    (each cell a class, typically a species or community). Effective number of
    species (Hill numbers), Shannon, and Simpson measures over any neighborhood
    shape/size, projected or geographic, with no Spatial Analyst. Part of the
    Land Facet Corridor Designer tool family. See ``diversity_tools``."""

    _RECT = {"width", "height"}
    _CIRC = {"radius"}
    _ANN = {"inner_radius", "outer_radius"}
    _WEDGE = {"radius", "start_angle", "end_angle"}
    _FILE = {"kernel_file"}

    def __init__(self):
        self.label = "Diversity Indices"
        self.description = (
            "Neighborhood (focal) diversity of a categorical raster -- each "
            "cell is a class, typically a species or vegetation/community type. "
            "Over a moving neighborhood of any shape and size it reports the "
            "effective number of species (Hill numbers of order q -- the "
            "default and most defensible modern measure), Shannon's index, the "
            "Gini-Simpson index, or Simpson's concentration. Works on projected "
            "or geographic rasters, with the same geodesic per-row adjustment "
            "the other neighborhood tools use, and needs no Spatial Analyst. A "
            "modernized port of the Land Facet Corridor Designer's ArcMap "
            "Shannon's Index tool.")
        self.category = "Corridor Designer Tools\\Land Facet Corridor Designer"
        self.canRunInBackground = False
        self._auto_out = None

    def getParameterInfo(self):
        in_raster = arcpy.Parameter(
            displayName="Input categorical raster (single band)",
            name="in_raster",
            datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Required", direction="Input")
        # 2026-09-16 (Jeff): classify by a column of the raster's attribute
        # table, the same regrouping the Cross-Tab window offers. A string
        # list rather than a Field parameter so that "Value" (= each cell
        # value is its own class, the original behavior) can be the
        # default and the only entry when the raster has no VAT.
        class_field = arcpy.Parameter(
            displayName="Classify by attribute field (Value = each cell "
                        "value is its own class)",
            name="class_field", datatype="GPString",
            parameterType="Optional", direction="Input")
        class_field.filter.type = "ValueList"
        class_field.filter.list = ["Value"]
        class_field.value = "Value"
        out_raster = arcpy.Parameter(
            displayName="Output diversity raster", name="out_raster",
            datatype="DERasterDataset", parameterType="Required",
            direction="Output")
        index = arcpy.Parameter(
            displayName="Diversity measure", name="index",
            datatype="GPString", parameterType="Required", direction="Input")
        index.filter.type = "ValueList"
        index.filter.list = diversity_tools.INDEX_LABELS
        index.value = diversity_tools.INDEX_LABELS[0]
        q = arcpy.Parameter(
            displayName="Order (q) for the effective number", name="q",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        q.value = 1
        neighborhood = arcpy.Parameter(
            displayName="Neighborhood", name="neighborhood",
            datatype="GPString", parameterType="Required", direction="Input")
        neighborhood.filter.type = "ValueList"
        neighborhood.filter.list = diversity_tools.NEIGHBORHOODS
        neighborhood.value = "Circle"
        nbr_units = arcpy.Parameter(
            displayName="Neighborhood units", name="nbr_units",
            datatype="GPString", parameterType="Optional", direction="Input")
        nbr_units.filter.type = "ValueList"
        nbr_units.filter.list = diversity_tools.NBR_UNITS
        nbr_units.value = "Cells"
        radius = arcpy.Parameter(
            displayName="Radius", name="radius",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        radius.value = 3
        width = arcpy.Parameter(
            displayName="Width", name="width",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        width.value = 3
        height = arcpy.Parameter(
            displayName="Height", name="height",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        height.value = 3
        inner_radius = arcpy.Parameter(
            displayName="Inner radius", name="inner_radius",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        inner_radius.value = 1
        outer_radius = arcpy.Parameter(
            displayName="Outer radius", name="outer_radius",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        outer_radius.value = 3
        start_angle = arcpy.Parameter(
            displayName="Start angle (deg, CCW from east)", name="start_angle",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        start_angle.value = 0
        end_angle = arcpy.Parameter(
            displayName="End angle (deg, CCW from east)", name="end_angle",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        end_angle.value = 90
        kernel_file = arcpy.Parameter(
            displayName="Kernel file", name="kernel_file",
            datatype="DEFile", parameterType="Optional", direction="Input")
        kernel_file.filter.list = ["txt"]
        exclude_null = arcpy.Parameter(
            displayName="Return NoData if the neighborhood includes any NoData "
                        "cell", name="exclude_null",
            datatype="GPBoolean", parameterType="Optional", direction="Input")
        exclude_null.value = False
        params = [in_raster, class_field, out_raster, index, q, neighborhood,
                  nbr_units, radius, width, height, inner_radius, outer_radius,
                  start_angle, end_angle, kernel_file, exclude_null]
        saved = _load_tool_defaults("DiversityIndices")
        for p in (index, neighborhood, nbr_units):
            if p.name in saved:
                try:
                    p.value = saved[p.name]
                except Exception:
                    pass
        return params

    def isLicensed(self):
        return True

    def _relevant(self, nbr):
        if nbr == "Rectangle":
            return self._RECT
        if nbr == "Circle":
            return self._CIRC
        if nbr == "Annulus":
            return self._ANN
        if nbr == "Wedge":
            return self._WEDGE
        if nbr in ("Irregular", "Weight"):
            return self._FILE
        return set()

    def _abbr(self, index_key, q):
        base = diversity_tools._ABBR.get(index_key, "Div")
        if index_key == "EFFECTIVE" and q is not None:
            try:
                base += "_q{:g}".format(float(q))
            except Exception:
                pass
        return base

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        inr, outr = P["in_raster"], P["out_raster"]
        index_key = diversity_tools.INDEX_KEY.get(
            P["index"].valueAsText, "EFFECTIVE")
        # the attribute-field list follows the raster: "Value" plus the
        # VAT's text/integer columns; "Value" alone (disabled) without a VAT
        cf = P["class_field"]
        if inr.valueAsText:
            if not inr.hasBeenValidated:
                try:
                    path = _resolve_raster_path(inr) or inr.valueAsText
                    choices = ["Value"] + diversity_tools.vat_class_fields(path)
                except Exception:
                    choices = ["Value"]
                cf.filter.list = choices
                if cf.valueAsText not in choices:
                    cf.value = "Value"
                cf.enabled = len(choices) > 1
        else:
            cf.filter.list = ["Value"]
            cf.value = "Value"
            cf.enabled = False
        # q applies only to the effective number.
        P["q"].enabled = (index_key == "EFFECTIVE")
        nbr = P["neighborhood"].valueAsText or "Circle"
        rel = self._relevant(nbr)
        for nm in ("radius", "width", "height", "inner_radius", "outer_radius",
                   "start_angle", "end_angle", "kernel_file"):
            P[nm].enabled = nm in rel
        P["nbr_units"].enabled = nbr not in ("Irregular", "Weight")

        if inr.valueAsText:
            if not outr.altered or outr.valueAsText == self._auto_out:
                try:
                    base = _legalize(os.path.splitext(os.path.basename(
                        inr.valueAsText))[0] + "_"
                        + self._abbr(index_key, P["q"].value))
                    ws = arcpy.env.workspace or os.path.dirname(
                        arcpy.Describe(inr.valueAsText).catalogPath)
                    sug = _unique_name(base, ws)
                    outr.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        inr = P["in_raster"]
        if inr.valueAsText:
            try:
                if arcpy.Describe(inr.valueAsText).bandCount != 1:
                    inr.setErrorMessage(
                        "The categorical raster must be single band.")
            except Exception:
                pass
        index_key = diversity_tools.INDEX_KEY.get(
            P["index"].valueAsText, "EFFECTIVE")
        if index_key == "EFFECTIVE":
            qv = P["q"].value
            if qv is not None and qv < 0:
                P["q"].setErrorMessage(
                    "The order q must be zero or positive.")
        nbr = P["neighborhood"].valueAsText or "Circle"
        rel = self._relevant(nbr)
        for nm in ("radius", "width", "height", "inner_radius", "outer_radius"):
            if nm in rel:
                v = P[nm].value
                if v is not None and v <= 0:
                    P[nm].setErrorMessage("Must be a positive value.")
        if nbr == "Annulus":
            ri, ro = P["inner_radius"].value, P["outer_radius"].value
            if ri is not None and ro is not None and ri >= ro:
                P["outer_radius"].setErrorMessage(
                    "The outer radius must be greater than the inner radius.")
        if nbr in ("Irregular", "Weight"):
            kf = P["kernel_file"].valueAsText
            if not kf:
                P["kernel_file"].setErrorMessage(
                    "The {} neighborhood needs a kernel file.".format(nbr))
            elif not os.path.exists(kf):
                P["kernel_file"].setErrorMessage("Kernel file not found.")
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(diversity_tools)
            P = {p.name: p for p in parameters}
            in_path = (_resolve_raster_path(P["in_raster"])
                       or P["in_raster"].valueAsText)
            index_key = diversity_tools.INDEX_KEY.get(
                P["index"].valueAsText, "EFFECTIVE")
            out_lyrx = diversity_tools.run_diversity(
                in_raster=in_path,
                out_raster=P["out_raster"].valueAsText,
                index=index_key,
                q=P["q"].value if P["q"].value is not None else 1.0,
                neighborhood=P["neighborhood"].valueAsText or "Circle",
                radius=P["radius"].value if P["radius"].value is not None else 3.0,
                width=P["width"].value if P["width"].value is not None else 3.0,
                height=P["height"].value if P["height"].value is not None else 3.0,
                inner_radius=(P["inner_radius"].value
                              if P["inner_radius"].value is not None else 1.0),
                outer_radius=(P["outer_radius"].value
                              if P["outer_radius"].value is not None else 3.0),
                start_angle=(P["start_angle"].value
                             if P["start_angle"].value is not None else 0.0),
                end_angle=(P["end_angle"].value
                           if P["end_angle"].value is not None else 90.0),
                nbr_units=P["nbr_units"].valueAsText or "Cells",
                kernel_file=P["kernel_file"].valueAsText,
                exclude_if_any_null=bool(P["exclude_null"].value),
                messages=messages,
                class_field=(P["class_field"].valueAsText
                             if P["class_field"].valueAsText
                             and P["class_field"].valueAsText.lower() != "value"
                             else None))
            _writeback_resolved_raster(P, "out_raster")
            if out_lyrx:
                try:
                    P["out_raster"].symbology = out_lyrx
                except Exception as e:
                    messages.addWarningMessage(
                        "Could not set output symbology: {}".format(e))
            _save_tool_defaults("DiversityIndices", {
                "index": P["index"].valueAsText,
                "neighborhood": P["neighborhood"].valueAsText,
                "nbr_units": P["nbr_units"].valueAsText,
            })
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


# Dialog wording for the two denominator rules. The first reproduces the
# original ArcMap tool exactly; see land_facet_density's module docstring for
# why it is the default and why the second is not comparable across analyses.
_DENOM_FAITHFUL = "Every neighborhood cell inside the raster (original rule)"
_DENOM_NONNULL = "Only neighborhood cells that hold data (ignore NoData)"


class LandFacetDensity(object):
    """Land Facet Density -- the proportion of a neighborhood holding each land
    facet, as ONE multi-band raster (a band per facet) rather than the original
    ArcMap tool's one-raster-per-facet. See ``land_facet_density``."""

    _RECT = {"width", "height"}
    _CIRC = {"radius"}
    _ANN = {"inner_radius", "outer_radius"}
    _WEDGE = {"radius", "start_angle", "end_angle"}
    _FILE = {"kernel_file"}

    def __init__(self):
        self.label = "Land Facet Density"
        self.description = (
            "For every land facet in a land facet raster, the proportion of the "
            "surrounding neighborhood composed of that facet (0 to 1) -- "
            "written as one multi-band raster with a band per facet, computed "
            "in a single pass. The original ArcMap Calculate Density Surface "
            "tool produced one single-band raster per facet, one run at a time. "
            "The density surface places corridor termini inside the Wildland "
            "Blocks and supplies one of the variables for the Mahalanobis cost "
            "surface, where its ideal value is 100% rather than its mean. A "
            "linkage record naming which band holds which facet is written into "
            "the output's metadata, because raster band names do not survive "
            "being copied into a geodatabase. Needs no Spatial Analyst.")
        self.category = "Corridor Designer Tools\\Land Facet Corridor Designer"
        self.canRunInBackground = False
        self._auto_out = None

    def getParameterInfo(self):
        in_raster = arcpy.Parameter(
            displayName="Input land facet raster (single band)",
            name="in_raster",
            datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Required", direction="Input")
        out_raster = arcpy.Parameter(
            displayName="Output multi-band density raster", name="out_raster",
            datatype="DERasterDataset", parameterType="Required",
            direction="Output")
        facets = arcpy.Parameter(
            displayName="Land facets to include (default: all)", name="facets",
            datatype="GPString", parameterType="Optional", direction="Input",
            multiValue=True)
        neighborhood = arcpy.Parameter(
            displayName="Neighborhood", name="neighborhood",
            datatype="GPString", parameterType="Required", direction="Input")
        neighborhood.filter.type = "ValueList"
        neighborhood.filter.list = land_facet_density.NEIGHBORHOODS
        neighborhood.value = "Circle"
        nbr_units = arcpy.Parameter(
            displayName="Neighborhood units", name="nbr_units",
            datatype="GPString", parameterType="Optional", direction="Input")
        nbr_units.filter.type = "ValueList"
        nbr_units.filter.list = land_facet_density.NBR_UNITS
        nbr_units.value = "Cells"
        radius = arcpy.Parameter(
            displayName="Radius", name="radius",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        radius.value = 3
        width = arcpy.Parameter(
            displayName="Width", name="width",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        width.value = 3
        height = arcpy.Parameter(
            displayName="Height", name="height",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        height.value = 3
        inner_radius = arcpy.Parameter(
            displayName="Inner radius", name="inner_radius",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        inner_radius.value = 1
        outer_radius = arcpy.Parameter(
            displayName="Outer radius", name="outer_radius",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        outer_radius.value = 3
        start_angle = arcpy.Parameter(
            displayName="Start angle (deg, CCW from east)", name="start_angle",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        start_angle.value = 0
        end_angle = arcpy.Parameter(
            displayName="End angle (deg, CCW from east)", name="end_angle",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        end_angle.value = 90
        kernel_file = arcpy.Parameter(
            displayName="Kernel file", name="kernel_file",
            datatype="DEFile", parameterType="Optional", direction="Input")
        kernel_file.filter.list = ["txt"]
        denominator = arcpy.Parameter(
            displayName="Denominator", name="denominator",
            datatype="GPString", parameterType="Optional", direction="Input",
            category="Advanced")
        denominator.filter.type = "ValueList"
        denominator.filter.list = [_DENOM_FAITHFUL, _DENOM_NONNULL]
        denominator.value = _DENOM_FAITHFUL
        params = [in_raster, out_raster, facets, neighborhood, nbr_units,
                  radius, width, height, inner_radius, outer_radius,
                  start_angle, end_angle, kernel_file, denominator]
        saved = _load_tool_defaults("LandFacetDensity")
        for p in (neighborhood, nbr_units):
            if p.name in saved:
                try:
                    p.value = saved[p.name]
                except Exception:
                    pass
        return params

    def isLicensed(self):
        return True

    def _relevant(self, nbr):
        if nbr == "Rectangle":
            return self._RECT
        if nbr == "Circle":
            return self._CIRC
        if nbr == "Annulus":
            return self._ANN
        if nbr == "Wedge":
            return self._WEDGE
        if nbr in ("Irregular", "Weight"):
            return self._FILE
        return set()

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        inr, outr = P["in_raster"], P["out_raster"]
        nbr = P["neighborhood"].valueAsText or "Circle"
        rel = self._relevant(nbr)
        for nm in ("radius", "width", "height", "inner_radius", "outer_radius",
                   "start_angle", "end_angle", "kernel_file"):
            P[nm].enabled = nm in rel
        P["nbr_units"].enabled = nbr not in ("Irregular", "Weight")

        # Offer the facet values as a pick list, labelled from the linkage
        # record when the input carries one. Gated on hasBeenValidated so it
        # refreshes when the raster changes but does not fight the user.
        if inr.valueAsText and not inr.hasBeenValidated:
            try:
                path = _resolve_raster_path(inr) or inr.valueAsText
                rec = land_facet_linkage.read(path, land_facet_linkage.FACETS)
                choices = []
                if rec:
                    for f in rec.get("facets") or []:
                        choices.append("{} ({})".format(
                            f.get("facet_id"), land_facet_linkage.facet_label(f)))
                if choices:
                    P["facets"].filter.list = choices
                else:
                    # New input carries no record: CLEAR the previous
                    # raster's facet list (and any stale picks), else a
                    # pick from the old raster silently narrows the run.
                    P["facets"].filter.list = []
                    P["facets"].value = None
            except Exception:
                pass

        if inr.valueAsText:
            if not outr.altered or outr.valueAsText == self._auto_out:
                try:
                    base = _legalize(os.path.splitext(os.path.basename(
                        inr.valueAsText))[0] + "_Density")
                    ws = arcpy.env.workspace or os.path.dirname(
                        arcpy.Describe(inr.valueAsText).catalogPath)
                    sug = _unique_name(base, ws)
                    outr.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        inr = P["in_raster"]
        if inr.valueAsText:
            try:
                if arcpy.Describe(inr.valueAsText).bandCount != 1:
                    inr.setErrorMessage(
                        "The land facet raster must be single band.")
            except Exception:
                pass
        nbr = P["neighborhood"].valueAsText or "Circle"
        rel = self._relevant(nbr)
        for nm in ("radius", "width", "height", "inner_radius", "outer_radius"):
            if nm in rel:
                v = P[nm].value
                if v is not None and v <= 0:
                    P[nm].setErrorMessage("Must be a positive value.")
        if nbr == "Annulus":
            ri, ro = P["inner_radius"].value, P["outer_radius"].value
            if ri is not None and ro is not None and ri >= ro:
                P["outer_radius"].setErrorMessage(
                    "The outer radius must be greater than the inner radius.")
        if nbr in ("Irregular", "Weight"):
            kf = P["kernel_file"].valueAsText
            if not kf:
                P["kernel_file"].setErrorMessage(
                    "The {} neighborhood needs a kernel file.".format(nbr))
            elif not os.path.exists(kf):
                P["kernel_file"].setErrorMessage("Kernel file not found.")
        if P["denominator"].valueAsText == _DENOM_NONNULL:
            P["denominator"].setWarningMessage(
                "This is NOT the original tool's rule, and its values are not "
                "comparable across analyses. Ignoring NoData makes the "
                "proportion depend on how much of the raster is populated, so "
                "the same landscape gives different values on a single-facet "
                "raster than on a combined one. Use it only for a deliberate, "
                "documented reason.")
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(land_facet_linkage)
            importlib.reload(land_facet_density)
            P = {p.name: p for p in parameters}
            in_path = (_resolve_raster_path(P["in_raster"])
                       or P["in_raster"].valueAsText)
            picked = P["facets"].valueAsText
            facet_values = None
            if picked:
                facet_values = []
                for tok in picked.split(";"):
                    tok = tok.strip().strip("'").strip()
                    if tok:
                        # Entries look like "7 (Valley, Cluster 2)".
                        facet_values.append(tok.split("(", 1)[0].strip())
            denom = (land_facet_linkage.DENOM_NON_NODATA
                     if P["denominator"].valueAsText == _DENOM_NONNULL
                     else land_facet_linkage.DENOM_IN_RASTER)
            land_facet_density.run_density(
                in_raster=in_path,
                out_raster=P["out_raster"].valueAsText,
                facet_values=facet_values,
                neighborhood=P["neighborhood"].valueAsText or "Circle",
                radius=P["radius"].value if P["radius"].value is not None else 3.0,
                width=P["width"].value if P["width"].value is not None else 3.0,
                height=P["height"].value if P["height"].value is not None else 3.0,
                inner_radius=(P["inner_radius"].value
                              if P["inner_radius"].value is not None else 1.0),
                outer_radius=(P["outer_radius"].value
                              if P["outer_radius"].value is not None else 3.0),
                start_angle=(P["start_angle"].value
                             if P["start_angle"].value is not None else 0.0),
                end_angle=(P["end_angle"].value
                           if P["end_angle"].value is not None else 90.0),
                nbr_units=P["nbr_units"].valueAsText or "Cells",
                kernel_file=P["kernel_file"].valueAsText,
                denominator=denom,
                messages=messages)
            _writeback_resolved_raster(P, "out_raster")
            _save_tool_defaults("LandFacetDensity", {
                "neighborhood": P["neighborhood"].valueAsText,
                "nbr_units": P["nbr_units"].valueAsText,
            })
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class LandFacetMahalanobis(object):
    """Land Facet Mahalanobis -- one Mahalanobis distance cost surface per land
    facet, sampled inside the Wildland Blocks. See ``land_facet_mahalanobis``."""

    def __init__(self):
        self.label = "Land Facet Mahalanobis"
        self.description = (
            "One Mahalanobis distance cost (resistance) surface per land facet: "
            "how far every cell on the landscape departs, in multivariate "
            "standard deviations, from the conditions typical of that facet. "
            "The mean vector and covariance matrix are built only from the "
            "facet's cells inside the Wildland Blocks -- the training data -- "
            "while the surface itself covers the whole analysis area. Each "
            "facet gets its own single-band raster, ready to use directly as "
            "the resistance surface in least-cost corridor modelling. If a Land "
            "Facet Density raster is supplied, density joins the analysis with a "
            "characteristic value of 100 percent rather than its mean, as the "
            "Land Facet method requires. Needs no Spatial Analyst.")
        self.category = "Corridor Designer Tools\\Land Facet Corridor Designer"
        self.canRunInBackground = False

    def getParameterInfo(self):
        in_raster = arcpy.Parameter(
            displayName="Input land facet raster (single band)",
            name="in_raster",
            datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Required", direction="Input")
        # Single datatype, not a list: a geometry-type filter cannot be set on a
        # parameter whose datatype is a list (the Filter has no 'list' attribute).
        blocks = arcpy.Parameter(
            displayName="Wildland Blocks (training polygons)", name="blocks",
            datatype="GPFeatureLayer",
            parameterType="Required", direction="Input")
        blocks.filter.list = ["Polygon"]
        variables = arcpy.Parameter(
            displayName="Variable rasters (same order used for clustering)",
            name="variables", datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Required", direction="Input", multiValue=True)
        density = arcpy.Parameter(
            displayName="Land facet density raster (optional)",
            name="density_raster",
            datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Optional", direction="Input")
        facets = arcpy.Parameter(
            displayName="Land facets to process (default: all)", name="facets",
            datatype="GPString", parameterType="Optional", direction="Input",
            multiValue=True)
        out_ws = arcpy.Parameter(
            displayName="Output workspace (folder or geodatabase)",
            name="out_workspace", datatype="DEWorkspace",
            parameterType="Required", direction="Input")
        out_prefix = arcpy.Parameter(
            displayName="Output name prefix", name="out_prefix",
            datatype="GPString", parameterType="Optional", direction="Input")
        # A trailing underscore reads naturally in the dialog; safe_name() strips
        # it before the facet label is appended, so the result is Mahal_<facet>
        # rather than Mahal__<facet>.
        out_prefix.value = "Mahal_"
        out_type = arcpy.Parameter(
            displayName="Output values", name="out_type",
            datatype="GPString", parameterType="Required", direction="Input")
        out_type.filter.type = "ValueList"
        out_type.filter.list = land_facet_mahalanobis.OUT_TYPES
        out_type.value = mahalanobis.OUT_D2
        inversion = arcpy.Parameter(
            displayName="Covariance inversion", name="inversion",
            datatype="GPString", parameterType="Optional", direction="Input",
            category="Advanced")
        inversion.filter.type = "ValueList"
        inversion.filter.list = land_facet_mahalanobis.INVERSIONS
        inversion.value = mahalanobis.INV_STANDARD
        save_tables = arcpy.Parameter(
            displayName="Also save each facet's mean vector and covariance table",
            name="save_tables", datatype="GPBoolean",
            parameterType="Optional", direction="Input", category="Advanced")
        save_tables.value = False
        d_ws = arcpy.Parameter(
            displayName="Output workspace (derived)",
            name="derived_workspace", datatype="DEWorkspace",
            parameterType="Derived", direction="Output")
        d_rasters = arcpy.Parameter(
            displayName="Cost-surface rasters created (derived)",
            name="out_rasters", datatype="DERasterDataset",
            parameterType="Derived", direction="Output",
            multiValue=True)
        params = [in_raster, blocks, variables, density, facets, out_ws,
                  out_prefix, out_type, inversion, save_tables,
                  d_ws, d_rasters]
        saved = _load_tool_defaults("LandFacetMahalanobis")
        for p in (out_type, inversion):
            if p.name in saved:
                try:
                    p.value = saved[p.name]
                except Exception:
                    pass
        return params

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        inr = P["in_raster"]
        # When the facet raster changes, pull the clustering's own variable list
        # and facet list out of its linkage record. Matching on the recorded
        # catalog path first means a renamed layer still resolves.
        if inr.valueAsText and not inr.hasBeenValidated:
            try:
                path = _resolve_raster_path(inr) or inr.valueAsText
                rec = land_facet_linkage.read(path, land_facet_linkage.FACETS)
                if rec:
                    srcs = []
                    for v in rec.get("variables") or []:
                        s = (v.get("source") or "").strip()
                        if s and arcpy.Exists(s):
                            srcs.append(s)
                        elif v.get("name"):
                            srcs.append(v["name"])
                    if srcs and not P["variables"].valueAsText:
                        P["variables"].values = srcs
                    choices = ["{} ({})".format(
                        f.get("facet_id"), land_facet_linkage.facet_label(f))
                        for f in (rec.get("facets") or [])]
                    if choices:
                        P["facets"].filter.list = choices
                    else:
                        # New input carries no record: CLEAR the previous
                        # raster's facet list (and any stale picks), else a
                        # pick from the old raster silently narrows the run.
                        P["facets"].filter.list = []
                        P["facets"].value = None
            except Exception:
                pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        inr = P["in_raster"]
        if inr.valueAsText:
            try:
                if arcpy.Describe(inr.valueAsText).bandCount != 1:
                    inr.setErrorMessage(
                        "The land facet raster must be single band.")
            except Exception:
                pass
        dens = P["density_raster"]
        if dens.valueAsText and inr.valueAsText:
            try:
                dpath = _resolve_raster_path(dens) or dens.valueAsText
                fpath = _resolve_raster_path(inr) or inr.valueAsText
                drec = land_facet_linkage.read(dpath, land_facet_linkage.DENSITY)
                frec = land_facet_linkage.read(fpath, land_facet_linkage.FACETS)
                if drec is None:
                    dens.setErrorMessage(
                        "This raster carries no land facet density record, so "
                        "there is no way to tell which band holds which facet. "
                        "Use a raster made by the Land Facet Density tool, or "
                        "leave this empty to run without density.")
                elif frec and drec.get("source_analysis_id") != frec.get("analysis_id"):
                    have = {b.get("facet_id") for b in (drec.get("bands") or [])}
                    want = {f.get("facet_id") for f in (frec.get("facets") or [])}
                    if want - have:
                        dens.setErrorMessage(
                            "This density raster has no band for land facet(s) "
                            + ", ".join(str(x) for x in sorted(want - have))
                            + ". It was built from a different set of facets, so "
                              "its bands cannot be matched to this land facet "
                              "raster. Rebuild it from this raster.")
                    else:
                        dens.setWarningMessage(
                            "This density raster does not record the same "
                            "analysis as the land facet raster, though it does "
                            "cover every facet. Check it was built from THIS "
                            "raster and not an earlier version.")
            except Exception:
                pass
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(land_facet_linkage)
            importlib.reload(land_facet_mahalanobis)
            P = {p.name: p for p in parameters}
            in_path = (_resolve_raster_path(P["in_raster"])
                       or P["in_raster"].valueAsText)
            var_txt = P["variables"].valueAsText or ""
            variables = [t.strip().strip("'") for t in var_txt.split(";")
                         if t.strip()]
            picked = P["facets"].valueAsText
            facet_values = None
            if picked:
                facet_values = [t.strip().strip("'").split("(", 1)[0].strip()
                                for t in picked.split(";") if t.strip()]
            dens = (_resolve_raster_path(P["density_raster"])
                    or P["density_raster"].valueAsText) or None
            written = land_facet_mahalanobis.run_facet_mahalanobis(
                in_raster=in_path,
                blocks=P["blocks"].valueAsText,
                variables=variables,
                out_workspace=P["out_workspace"].valueAsText,
                out_prefix=P["out_prefix"].valueAsText,
                density_raster=dens,
                facet_values=facet_values,
                out_type=P["out_type"].valueAsText,
                inversion=P["inversion"].valueAsText,
                save_tables=bool(P["save_tables"].value),
                messages=messages)
            P["derived_workspace"].value = \
                P["out_workspace"].valueAsText
            if written:
                P["out_rasters"].value = [str(w) for w in written]
            _save_tool_defaults("LandFacetMahalanobis", {
                "out_type": P["out_type"].valueAsText,
                "inversion": P["inversion"].valueAsText,
            })
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class IdentifyTerminiPolygons(object):
    """Identify Termini Polygons -- the concentrations of a land facet (or of
    facet diversity) inside each Wildland Block, as the polygons the
    least-cost corridors will run between. See ``land_facet_termini``."""

    _MODE_FIXED_UI = "Fixed value (density surfaces: 0)"
    _MODE_MEDIAN_UI = ("Median within each Wildland Block (diversity and "
                       "habitat suitability surfaces)")
    _MODE_WHOLE_UI = "Treat entire block polygons as Termini polygons"

    def __init__(self):
        self.label = "Identify Termini Polygons"
        self.description = (
            "Finds the corridor termini polygons within each Wildland Block: "
            "the regions of an analysis surface (typically a Land Facet "
            "Density raster or a Diversity surface) whose cells exceed a "
            "threshold, aggregated so that cells touching along an edge or "
            "at a corner form one region, keeping regions at least a given "
            "percentage (default 50%) of the size of the largest region in "
            "their block. Fed this suite's multi-band Land Facet Density "
            "raster it processes every category in one run and writes one "
            "polygon feature class with a Category field; any number of "
            "Wildland Block features is allowed (each feature is one "
            "block). The threshold is a fixed value (use 0 for density: any "
            "density at all) or, for diversity surfaces, the median of each "
            "block's own cells -- the manual's 'top half of H-prime' rule "
            "computed exactly -- or, with no thresholding at all, the "
            "whole Wildland Block polygon used directly as its own "
            "terminus (a baseline corridor endpoint, or a way to use "
            "Least-Cost Corridor with no quality surface at all). Areas "
            "are geodesic. Every output records its "
            "place in the Land Facet analysis chain. A modernized port of "
            "the Land Facet Corridor Designer's Identify Termini Polygons "
            "tool. Needs no Spatial Analyst.")
        self.category = "Corridor Designer Tools\\Land Facet Corridor Designer"
        self.canRunInBackground = False
        self._auto_out = None

    def getParameterInfo(self):
        in_raster = arcpy.Parameter(
            displayName="Analysis surface (density, diversity or HSI raster)",
            name="in_raster",
            datatype=["GPRasterLayer", "DERasterDataset", "DERasterBand"],
            parameterType="Required", direction="Input")
        blocks = arcpy.Parameter(
            displayName="Wildland Block polygons (each feature = one block)",
            name="blocks",
            datatype="GPFeatureLayer",
            parameterType="Required", direction="Input")
        # NOTE: filter.list with a LIST of datatypes silently breaks
        # getParameterInfo (the zero-params trap) -- single datatype only.
        blocks.filter.list = ["Polygon"]
        out_fc = arcpy.Parameter(
            displayName="Output termini polygon feature class", name="out_fc",
            datatype="DEFeatureClass", parameterType="Required",
            direction="Output")
        thr_mode = arcpy.Parameter(
            displayName="Threshold rule", name="threshold_mode",
            datatype="GPString", parameterType="Required", direction="Input")
        thr_mode.filter.type = "ValueList"
        thr_mode.filter.list = [self._MODE_FIXED_UI, self._MODE_MEDIAN_UI,
                                self._MODE_WHOLE_UI]
        thr_mode.value = self._MODE_FIXED_UI
        thr_value = arcpy.Parameter(
            displayName="Threshold value (keep cells above this)",
            name="threshold_value",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        thr_value.value = 0.0
        pct = arcpy.Parameter(
            displayName="Relative size threshold (% of the largest polygon "
                        "in each block)",
            name="relative_size_pct",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        pct.value = land_facet_termini.DEFAULT_PCT
        facets = arcpy.Parameter(
            displayName="Categories / bands to analyze (default: all)",
            name="facets", datatype="GPString", parameterType="Optional",
            direction="Input", multiValue=True)
        return [in_raster, blocks, out_fc, thr_mode, thr_value, pct, facets]

    def isLicensed(self):
        return True

    def _band_count(self, inr):
        # Resolve through the value OBJECT first: a map layer can report
        # .valueAsText as a CIMPATH=... string Describe rejects, which
        # silently returned 1 and disabled the multi-band UI for exactly
        # the multi-band Density input it exists for.
        try:
            return getattr(
                arcpy.Describe(_resolve_raster_path(inr)
                               or inr.valueAsText), "bandCount", 1)
        except Exception:
            return 1

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        inr, outr = P["in_raster"], P["out_fc"]
        multi = bool(inr.valueAsText) and self._band_count(inr) > 1
        P["facets"].enabled = multi

        # Not on the first pass of a script, model or preset run: its
        # facets and threshold rule were given deliberately.
        if (inr.valueAsText and not inr.hasBeenValidated
                and not _given_on_first_pass(parameters, P["threshold_mode"], P["threshold_value"], P["facets"])):
            try:
                path = _resolve_raster_path(inr) or inr.valueAsText
                rec, _bn = invert_raster.source_density_record(path)
                choices = []
                if rec:
                    for b in rec.get("bands") or []:
                        choices.append("{} ({})".format(
                            b.get("facet_id"),
                            land_facet_linkage.facet_label(b)))
                if choices:
                    P["facets"].filter.list = choices
                else:
                    # New input carries no record: CLEAR the previous
                    # raster's facet list (and any stale picks), else a
                    # pick from the old raster silently narrows the run.
                    P["facets"].filter.list = []
                    P["facets"].value = None
                # The manual's rules, applied automatically when the input's
                # own records identify it: a Land Facet Density raster ->
                # fixed threshold 0 (any density at all); a Diversity
                # Indices surface -> each block's own median. Suggested only
                # on the cycle where the INPUT changed, so a later manual
                # choice of rule is left alone.
                if rec:
                    P["threshold_mode"].value = self._MODE_FIXED_UI
                    P["threshold_value"].value = 0.0
                elif land_facet_linkage.read(
                        path, land_facet_linkage.DIVERSITY) is not None:
                    P["threshold_mode"].value = self._MODE_MEDIAN_UI
            except Exception:
                pass

        # After the auto-select, so the value field greys out on the same
        # validation cycle that switches the rule. Neither the threshold
        # value nor the relative-size filter mean anything once whole
        # blocks are used directly; only the threshold value is irrelevant
        # in median mode (the block computes its own).
        mode_now = P["threshold_mode"].valueAsText
        P["threshold_value"].enabled = mode_now not in (
            self._MODE_MEDIAN_UI, self._MODE_WHOLE_UI)
        P["relative_size_pct"].enabled = mode_now != self._MODE_WHOLE_UI

        if inr.valueAsText:
            if not outr.altered or outr.valueAsText == self._auto_out:
                try:
                    src = _resolve_raster_path(inr) or inr.valueAsText
                    base = _legalize(os.path.splitext(os.path.basename(
                        src))[0] + "_Termini")
                    ws = arcpy.env.workspace or os.path.dirname(
                        arcpy.Describe(src).catalogPath)
                    sug = _unique_name(base, ws)
                    outr.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        pct = P["relative_size_pct"].value
        if pct is not None and not (0 <= pct <= 100):
            P["relative_size_pct"].setErrorMessage(
                "The relative size threshold must be between 0 and 100 "
                "percent.")
        blocks = P["blocks"]
        if blocks.valueAsText:
            try:
                if arcpy.Describe(blocks.value or
                                  blocks.valueAsText).shapeType != "Polygon":
                    blocks.setErrorMessage(
                        "The Wildland Blocks must be a polygon layer.")
            except Exception:
                pass
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(land_facet_linkage)
            importlib.reload(land_facet_mahalanobis)
            importlib.reload(invert_raster)
            importlib.reload(land_facet_termini)
            P = {p.name: p for p in parameters}
            in_path = (_resolve_raster_path(P["in_raster"])
                       or P["in_raster"].valueAsText)
            picked = P["facets"].valueAsText
            facet_values = None
            if picked:
                facet_values = [t.strip().strip("'").split("(", 1)[0].strip()
                                for t in picked.split(";") if t.strip()]
            mode_ui = P["threshold_mode"].valueAsText
            if mode_ui == self._MODE_MEDIAN_UI:
                mode = land_facet_termini.MODE_MEDIAN
            elif mode_ui == self._MODE_WHOLE_UI:
                mode = land_facet_termini.MODE_WHOLE_BLOCK
            else:
                mode = land_facet_termini.MODE_FIXED
            out_lyrx = land_facet_termini.run_termini(
                in_raster=in_path,
                blocks=(P["blocks"].value or P["blocks"].valueAsText),
                out_fc=P["out_fc"].valueAsText,
                threshold_mode=mode,
                threshold_value=P["threshold_value"].value or 0.0,
                pct=(P["relative_size_pct"].value
                     if P["relative_size_pct"].value is not None
                     else land_facet_termini.DEFAULT_PCT),
                facet_values=facet_values,
                messages=messages)
            if out_lyrx:
                try:
                    P["out_fc"].symbology = out_lyrx
                except Exception as e:
                    messages.addWarningMessage(
                        "Could not set output symbology: {}".format(e))
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class LeastCostCorridor(object):
    """Least-Cost Corridor -- combine cost-distance surfaces (from Invert
    Raster) and start/end points (from Identify Termini Polygons) into
    corridor polygons between every pair of Wildland Blocks. A modernized,
    generalized port of the CorridorDesigner CorridorModel tool -- its
    traditional and still most common use is a species habitat-suitability
    surface; a Land Facet surface is one specific kind of input. See
    ``least_cost_corridor``."""

    def __init__(self):
        self.label = "Least-Cost Corridor"
        self.description = (
            "Builds least-cost corridor polygons between every pair of "
            "Wildland Blocks represented in an Identify Termini Polygons "
            "output, for every category (facet) present. Combines the "
            "accumulated cost distance from each block -- computed "
            "internally with no Spatial Analyst -- into a corridor surface "
            "that is zero along the literal least-cost path and rises away "
            "from it, then extracts that surface at a series of "
            "percentile-width thresholds (default 0.1%, 1%, 2%, ..., 10%, "
            "matching the original CorridorDesigner CorridorModel tool) as "
            "polygons. Its traditional and still most common use is a "
            "species habitat-suitability surface inverted to a cost "
            "surface (Invert Raster); a Land Facet Mahalanobis distance "
            "raster is used directly with no inversion (low distance is "
            "already cheap), and a Land Facet Density or Diversity "
            "surface is one specific kind of input needing inversion "
            "first, used for corridors that do not depend on any "
            "particular future vegetation type. "
            "Geodesic distances are used automatically on a geographic "
            "coordinate system.")
        self.category = "Corridor Designer Tools\\Corridor Designer"
        self.canRunInBackground = False
        self._auto_out = None

    def getParameterInfo(self):
        in_termini = arcpy.Parameter(
            displayName="Termini feature class (Identify Termini Polygons "
                        "output)",
            name="in_termini", datatype=["GPFeatureLayer", "DEFeatureClass"],
            parameterType="Required", direction="Input")
        cost_raster = arcpy.Parameter(
            displayName="Cost raster (single category)", name="cost_raster",
            datatype=["GPRasterLayer", "DERasterDataset", "DERasterBand"],
            parameterType="Optional", direction="Input")
        cost_ws = arcpy.Parameter(
            displayName="Cost raster workspace (multiple categories, e.g. "
                        "Land Facet Mahalanobis's or Invert Raster's "
                        "output workspace)",
            name="cost_workspace", datatype="DEWorkspace",
            parameterType="Optional", direction="Input")
        out_ws = arcpy.Parameter(
            displayName="Output workspace (corridor cost rasters)",
            name="out_workspace", datatype="DEWorkspace",
            parameterType="Required", direction="Input")
        out_prefix = arcpy.Parameter(
            displayName="Output raster name prefix", name="out_prefix",
            datatype="GPString", parameterType="Optional", direction="Input")
        out_prefix.value = "Cor"
        out_fc = arcpy.Parameter(
            displayName="Output corridor polygon feature class",
            name="out_fc", datatype="DEFeatureClass",
            parameterType="Required", direction="Output")
        percentiles = arcpy.Parameter(
            displayName="Percentile-width thresholds (% of the analysis "
                        "area)",
            name="percentiles", datatype="GPDouble", parameterType="Optional",
            direction="Input", multiValue=True)
        percentiles.value = ";".join(
            "{:g}".format(p) for p in least_cost_corridor.DEFAULT_PERCENTILES)
        block_pairs = arcpy.Parameter(
            displayName="Wildland Block pairs to connect (default: all "
                        "pairs)",
            name="block_pairs", datatype="GPString", parameterType="Optional",
            direction="Input", multiValue=True)
        facets = arcpy.Parameter(
            displayName="Categories to process (default: all)",
            name="facets", datatype="GPString", parameterType="Optional",
            direction="Input", multiValue=True)
        return [in_termini, cost_raster, cost_ws, out_ws, out_prefix, out_fc,
                percentiles, block_pairs, facets]

    def isLicensed(self):
        return True

    def _termini_field_names(self, in_termini):
        try:
            path = in_termini.value or in_termini.valueAsText
            return {f.name for f in arcpy.ListFields(path)}
        except Exception:
            return set()

    def _distinct_facets_and_blocks(self, in_termini):
        facets, blocks = {}, set()
        try:
            with arcpy.da.SearchCursor(
                    in_termini.value or in_termini.valueAsText,
                    ["Category", "CategoryID", "Block"]) as cur:
                for category, cid, block in cur:
                    facets.setdefault(cid, category)
                    if block is not None:
                        blocks.add(block)
        except Exception:
            pass
        return facets, blocks

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        term, outr = P["in_termini"], P["out_fc"]

        # One cost source or the other, never both: picking a single cost
        # raster grays out the workspace box (and empties it, so a stale
        # value can't linger in a control the user can no longer reach).
        cw = P["cost_workspace"]
        cw.enabled = not P["cost_raster"].valueAsText
        if not cw.enabled and cw.valueAsText:
            cw.value = None

        if term.valueAsText and not term.hasBeenValidated:
            have = self._termini_field_names(term)
            if {"Category", "CategoryID", "Block"} <= have:
                facet_map, blocks = self._distinct_facets_and_blocks(term)
                multi = len(facet_map) > 1
                P["cost_raster"].enabled = not multi
                if multi and P["cost_raster"].valueAsText:
                    P["cost_raster"].value = None
                if facet_map:
                    P["facets"].filter.list = [
                        "{} ({})".format(fid, lab) for fid, lab in
                        sorted(facet_map.items(),
                              key=lambda kv: (kv[0] is None, kv[0]))]
                # The dropdown is built from the pairs that actually occur in
                # THIS termini feature class, so a user never has to know
                # what the Block field's numbers mean -- just pick a pair.
                pairs = list(itertools.combinations(sorted(blocks), 2))
                P["block_pairs"].filter.list = [
                    "{}-{}".format(a, b) for a, b in pairs]

        if term.valueAsText:
            if not outr.altered or outr.valueAsText == self._auto_out:
                try:
                    base = _legalize(os.path.splitext(os.path.basename(
                        term.valueAsText))[0] + "_Corridors")
                    ws = arcpy.env.workspace or os.path.dirname(
                        arcpy.Describe(term.valueAsText).catalogPath)
                    sug = _unique_name(base, ws)
                    outr.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        term = P["in_termini"]
        if term.valueAsText:
            have = self._termini_field_names(term)
            missing = [f for f in ("Category", "CategoryID", "Block")
                      if f not in have]
            if missing:
                term.setErrorMessage(
                    "This does not look like an Identify Termini Polygons "
                    "output -- missing field{} {}. Run Identify Termini "
                    "Polygons first (on your cost surface and Wildland "
                    "Blocks) and use ITS output here, not the Wildland "
                    "Blocks layer itself.".format(
                        "" if len(missing) == 1 else "s",
                        ", ".join(missing)))
        cr, cw = P["cost_raster"], P["cost_workspace"]
        if cr.valueAsText and cw.valueAsText:
            cw.setErrorMessage(
                "Supply either a single cost raster or a cost-raster "
                "workspace, not both.")
        elif not cr.valueAsText and not cw.valueAsText:
            cw.setErrorMessage(
                "Supply either a single cost raster or a cost-raster "
                "workspace.")
        pct = P["percentiles"]
        if pct.valueAsText:
            for tok in pct.valueAsText.split(";"):
                try:
                    v = float(tok.strip().strip("'"))
                except ValueError:
                    pct.setErrorMessage(
                        "Percentile thresholds must be numbers.")
                    break
                if not (0 < v <= 100):
                    pct.setErrorMessage(
                        "Percentile thresholds must be greater than 0 and "
                        "at most 100.")
                    break
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(land_facet_linkage)
            importlib.reload(land_facet_mahalanobis)
            importlib.reload(land_facet_termini)
            importlib.reload(least_cost_corridor)
            P = {p.name: p for p in parameters}

            def _split(p):
                text = p.valueAsText
                if not text:
                    return None
                return [t.strip().strip("'") for t in text.split(";")
                        if t.strip()]

            picked = _split(P["facets"])
            facet_values = ([t.split("(", 1)[0].strip() for t in picked]
                            if picked else None)

            least_cost_corridor.run_least_cost_corridor(
                in_termini=(P["in_termini"].value
                           or P["in_termini"].valueAsText),
                cost_raster=(_resolve_raster_path(P["cost_raster"])
                            if P["cost_raster"].valueAsText else None),
                cost_workspace=P["cost_workspace"].valueAsText or None,
                out_workspace=P["out_workspace"].valueAsText,
                out_prefix=P["out_prefix"].valueAsText or "Cor",
                out_fc=P["out_fc"].valueAsText,
                percentiles=[float(t) for t in _split(P["percentiles"]) or []]
                           or None,
                block_pairs=_split(P["block_pairs"]),
                facet_values=facet_values,
                messages=messages)
            lyrx = least_cost_corridor.write_layer_file(
                P["out_fc"].valueAsText, messages)
            if lyrx:
                P["out_fc"].symbology = lyrx
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class FillCorridorHoles(object):
    """Fill Corridor Holes -- close small interior holes in polygon outputs
    (a corridor, a dissolved species HSM polygon, or any other polygon
    feature class), leaving genuinely large holes alone. Accepts multiple
    input feature classes in one run. See ``fill_corridor_holes``."""

    def __init__(self):
        self.label = "Fill Corridor Holes"
        self.description = (
            "Closes small interior holes in one or more polygon feature "
            "classes -- typically a Least-Cost Corridor output, but works "
            "on any polygon dataset. Every hole (interior ring) smaller "
            "than the given size threshold is filled; holes at or above "
            "the threshold are left as real, meaningful gaps (a lake, a "
            "genuinely excluded area). Hole size is measured as true "
            "geodesic area, correct on any coordinate system including a "
            "geographic one -- Esri's own Eliminate Polygon Part tool was "
            "tested and rejected for this because its area threshold is "
            "planar only and silently misbehaves on unprojected data. "
            "Every attribute field is preserved unchanged; only the "
            "geometry is edited. Each output is named "
            "<input><name suffix> in the output workspace. When an input "
            "already carries a Land Facet linkage record (most commonly a "
            "Least-Cost Corridor output), the same record is kept on the "
            "output with this step noted, so the Corridor Analysis Data Report "
            "keeps describing it as the same analysis product.")
        self.category = "Corridor Designer Tools\\Corridor Designer"
        self.canRunInBackground = False

    def getParameterInfo(self):
        in_features = arcpy.Parameter(
            displayName="Input polygon feature classes",
            name="in_features", datatype=["GPFeatureLayer", "DEFeatureClass"],
            parameterType="Required", direction="Input", multiValue=True)
        threshold_value = arcpy.Parameter(
            displayName="Hole size threshold (holes smaller than this are "
                        "filled)",
            name="threshold_value", datatype="GPDouble",
            parameterType="Required", direction="Input")
        threshold_units = arcpy.Parameter(
            displayName="Threshold units", name="threshold_units",
            datatype="GPString", parameterType="Required", direction="Input")
        threshold_units.filter.type = "ValueList"
        threshold_units.filter.list = fill_corridor_holes.UNIT_CHOICES
        threshold_units.value = fill_corridor_holes.DEFAULT_UNITS
        out_workspace = arcpy.Parameter(
            displayName="Output workspace", name="out_workspace",
            datatype="DEWorkspace", parameterType="Required", direction="Input")
        name_suffix = arcpy.Parameter(
            displayName="Output name suffix", name="name_suffix",
            datatype="GPString", parameterType="Optional", direction="Input")
        name_suffix.value = fill_corridor_holes.DEFAULT_SUFFIX
        out_features = arcpy.Parameter(
            displayName="Output feature classes", name="out_features",
            datatype="DEFeatureClass", parameterType="Derived",
            direction="Output", multiValue=True)
        return [in_features, threshold_value, threshold_units, out_workspace,
                name_suffix, out_features]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        inf, outws = P["in_features"], P["out_workspace"]
        if inf.values and not outws.altered:
            try:
                first = str(inf.values[0])
                ws = os.path.dirname(arcpy.Describe(first).catalogPath)
                outws.value = ws
            except Exception:
                pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        tv = P["threshold_value"]
        if tv.value is not None and tv.value <= 0:
            tv.setErrorMessage("The hole-size threshold must be greater "
                               "than zero.")
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(land_facet_linkage)
            importlib.reload(land_facet_termini)
            importlib.reload(fill_corridor_holes)
            P = {p.name: p for p in parameters}
            outputs = fill_corridor_holes.run_fill_corridor_holes(
                in_features_list=list(P["in_features"].values or []),
                threshold_value=P["threshold_value"].value,
                threshold_units=(P["threshold_units"].valueAsText
                                or fill_corridor_holes.DEFAULT_UNITS),
                out_workspace=P["out_workspace"].valueAsText,
                name_suffix=(P["name_suffix"].valueAsText
                            or fill_corridor_holes.DEFAULT_SUFFIX),
                messages=messages)
            if outputs:
                try:
                    P["out_features"].value = ";".join(outputs)
                except Exception:
                    pass
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class UnionCorridors(object):
    """Union Corridors -- combine every input polygon feature class into
    ONE seamless dissolved shape, matching the original CorridorDesigner
    "Create union of all corridors" tool. See ``union_corridors``."""

    def __init__(self):
        self.label = "Union Corridors"
        self.description = (
            "Combines every input polygon feature class into one seamless "
            "combined shape: unions them together (arcpy Union, keeping "
            "every overlap distinct) then dissolves the result into a "
            "single multipart polygon with no dissolve field -- per-input "
            "attributes are deliberately not preserved, matching the "
            "original tool and its purpose: a single combined shape "
            "answering \"is this ground part of any corridor\", not which "
            "one. A modernized port of the CorridorDesigner \"Create union "
            "of all corridors\" tool. "
            "Make any selection before you run. A corridor feature class "
            "typically holds many percentile-width bands as separate "
            "features (the "
            "Percentile field) -- to union just the 5% bands across "
            "several species, select Percentile = 5 on each input's layer "
            "in the map before running this tool; an input with no active "
            "selection contributes all of its features, same as always. "
            "Honoring a selection only works for inputs already in the "
            "map -- the tool itself happily accepts datasets added via "
            "the Browse button (all of their features are used), but a "
            "browsed dataset is a bare path with no concept of a "
            "selection at all; to use a subset of a feature class, load "
            "it into the map and select there first, then pick that "
            "layer here instead of browsing to the dataset. "
            "Warns when the inputs carry different Land Facet analysis "
            "ids -- combining genuinely unrelated analyses, not just "
            "different categories within one. Needs no Spatial Analyst.")
        self.category = "Corridor Designer Tools\\Corridor Designer"
        self.canRunInBackground = False
        self._auto_out = None

    def getParameterInfo(self):
        in_features = arcpy.Parameter(
            displayName="Input polygon feature classes",
            name="in_features", datatype=["GPFeatureLayer", "DEFeatureClass"],
            parameterType="Required", direction="Input", multiValue=True)
        out_features = arcpy.Parameter(
            displayName="Output feature class", name="out_features",
            datatype="DEFeatureClass", parameterType="Required",
            direction="Output")
        return [in_features, out_features]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        inf, outr = P["in_features"], P["out_features"]
        if inf.valueAsText and not inf.hasBeenValidated:
            if not outr.altered or outr.valueAsText == self._auto_out:
                try:
                    first = str(inf.values[0])
                    ws = arcpy.env.workspace or os.path.dirname(
                        arcpy.Describe(first).catalogPath)
                    sug = _unique_name("Corridor_Union", ws)
                    outr.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(land_facet_linkage)
            importlib.reload(union_corridors)
            P = {p.name: p for p in parameters}
            union_corridors.run_union_corridors(
                in_features_list=list(P["in_features"].values or []),
                out_features=P["out_features"].valueAsText,
                messages=messages)
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class PatchAnalysis(object):
    """Patch Analysis -- the minimax stepping-stone route through a
    corridor: the path between every pair of termini that minimizes the
    LONGEST single gap of unsuitable habitat the species must cross,
    using patches of good habitat as stepping stones. A modernized port of
    the CorridorDesigner Evaluation Tools' Patch Analysis. See
    ``patch_analysis``."""

    def __init__(self):
        self.label = "Patch Analysis"
        self.description = (
            "Finds the route through a corridor polygon that minimizes "
            "the patch-to-patch gaps an animal must cross moving between "
            "termini, and reports the critical (longest) gap for every "
            "pair of termini -- the largest expanse of unsuitable habitat "
            "the species must cross in one push. Patches of good habitat "
            "(optional) serve as stepping stones. Distances are exact "
            "shortest paths inside the corridor polygon, computed with a "
            "visibility graph -- no Spatial Analyst, no raster "
            "approximation, no 45-degree bias -- and reported as geodesic "
            "meters. The route is the minimax path through a minimum "
            "spanning tree (a variation on Kruskal's algorithm, as in the "
            "original tool), which holds for every termini pair "
            "simultaneously: any number of termini are analyzed in one "
            "run. Outputs a polyline feature class of the gap crossings "
            "(named endpoints, lengths, ranks) stamped with the full "
            "analysis record for the Corridor Analysis Data Report.")
        self.category = "Corridor Designer Tools\\Corridor Designer"
        self.canRunInBackground = False
        self._auto_out = None

    def getParameterInfo(self):
        corridor = arcpy.Parameter(
            displayName="Corridor polygon",
            name="corridor", datatype=["GPFeatureLayer", "DEFeatureClass"],
            parameterType="Required", direction="Input")
        termini = arcpy.Parameter(
            displayName="Termini polygons (wildland blocks / corridor "
                        "endpoints)",
            name="termini", datatype=["GPFeatureLayer", "DEFeatureClass"],
            parameterType="Required", direction="Input")
        name_field = arcpy.Parameter(
            displayName="Terminus name field (features sharing a value "
                        "are ONE terminus)",
            name="name_field", datatype="Field",
            parameterType="Optional", direction="Input")
        name_field.parameterDependencies = ["termini"]
        name_field.filter.list = ["Text", "Short", "Long"]
        patches = arcpy.Parameter(
            displayName="Habitat patch polygons (stepping stones)",
            name="patches", datatype=["GPFeatureLayer", "DEFeatureClass"],
            parameterType="Optional", direction="Input")
        patch_where = arcpy.Parameter(
            displayName="Patch selection expression (e.g. only "
                        "population-sized patches)",
            name="patch_where", datatype="GPSQLExpression",
            parameterType="Optional", direction="Input")
        patch_where.parameterDependencies = ["patches"]
        out_fc = arcpy.Parameter(
            displayName="Output connector feature class",
            name="out_fc", datatype="DEFeatureClass",
            parameterType="Required", direction="Output")
        simplify = arcpy.Parameter(
            displayName="Corridor boundary simplification tolerance, "
                        "meters (blank = automatic; 0 = none)",
            name="simplify_tolerance", datatype="GPDouble",
            parameterType="Optional", direction="Input",
            category="Advanced")
        return [corridor, termini, name_field, patches, patch_where,
                out_fc, simplify]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        term, cor, outr = P["termini"], P["corridor"], P["out_fc"]
        # Suggest the grouping field once per termini pick (hasBeenValidated
        # gating -- a cleared field stays cleared). For an Identify Termini
        # output the right field is Block (each Wildland Block is one
        # terminus); Category there names the ANALYSIS SURFACE and is the
        # same value on every row (found from Jeff's real run, 2026-08-15).
        if term.valueAsText and not term.hasBeenValidated:
            if not P["name_field"].altered:
                try:
                    have = {f.name for f in arcpy.ListFields(
                        term.value or term.valueAsText)}
                    if {"Category", "CategoryID", "Block"} <= have:
                        P["name_field"].value = "Block"
                except Exception:
                    pass
        if cor.valueAsText and not cor.hasBeenValidated:
            if not outr.altered or outr.valueAsText == self._auto_out:
                try:
                    base = os.path.splitext(os.path.basename(
                        str(cor.valueAsText)))[0]
                    ws = arcpy.env.workspace or os.path.dirname(
                        arcpy.Describe(cor.value or cor.valueAsText)
                        .catalogPath)
                    sug = _unique_name(
                        _legalize("PatchRoutes_" + base), ws)
                    outr.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}

        for name in ("corridor", "termini", "patches"):
            p = P[name]
            if not p.valueAsText:
                continue
            try:
                shp = arcpy.Describe(p.value or p.valueAsText).shapeType
            except Exception:
                continue
            if shp and shp.lower() != "polygon":
                p.setErrorMessage(
                    "A polygon feature class or layer is required "
                    "(this is a {} dataset).".format(shp))

        def _gcs_name(param):
            try:
                sr = arcpy.Describe(param.value or param.valueAsText) \
                    .spatialReference
                return sr.GCS.name if sr and sr.name else None
            except Exception:
                return None

        cor_gcs = _gcs_name(P["corridor"]) if P["corridor"].valueAsText \
            else None
        if cor_gcs:
            for name in ("termini", "patches"):
                if not P[name].valueAsText:
                    continue
                other = _gcs_name(P[name])
                if other and other != cor_gcs:
                    P[name].setWarningMessage(
                        "This layer's geographic coordinate system ({}) "
                        "differs from the corridor's ({}). It will be "
                        "projected WITHOUT a datum transformation, which "
                        "can shift features by tens of meters. For full "
                        "control, project it to the corridor's coordinate "
                        "system first (e.g. with the Project tool or Clip "
                        "Data to Analysis Area).".format(other, cor_gcs))
        tol = P["simplify_tolerance"]
        if tol.value is not None and tol.value < 0:
            tol.setErrorMessage("The simplification tolerance cannot be "
                                "negative.")
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(land_facet_linkage)
            importlib.reload(patch_analysis)
            P = {p.name: p for p in parameters}
            tol = P["simplify_tolerance"].value
            patch_analysis.run_patch_analysis(
                corridor=P["corridor"].value or P["corridor"].valueAsText,
                termini=P["termini"].value or P["termini"].valueAsText,
                out_fc=P["out_fc"].valueAsText,
                name_field=P["name_field"].valueAsText or None,
                patches=(P["patches"].value or P["patches"].valueAsText
                         or None),
                patch_where=P["patch_where"].valueAsText or None,
                simplify_tolerance=(None if tol is None else float(tol)),
                messages=messages)
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class BottleneckAnalysis(object):
    """Bottleneck Analysis -- the widest route through a corridor between
    two wildland blocks (maximin on the corridor's medial axis) and the
    width profile along it. The scripting/batch surface of the
    interactive Bottleneck Analysis window. See ``bottleneck_analysis``."""

    def __init__(self):
        self.label = "Bottleneck Analysis"
        self.description = (
            "Finds the route through a corridor polygon between two "
            "wildland blocks that maximizes the minimum corridor width "
            "encountered -- the route with the widest bottleneck, chosen "
            "over every strand and branch of the corridor at once -- and "
            "measures the corridor width at ~1000 stations along it. "
            "Computed exactly in vector on the corridor's medial axis "
            "(a Voronoi construction), with no Spatial Analyst and no "
            "raster approximation; widths and lengths are meters. "
            "An optional width threshold classifies the route into "
            "above/below stretches, reported with lengths sorted "
            "decreasing. Outputs: the route polyline, optional station "
            "points (with widths), and optional above/below-threshold "
            "segments, each stamped with the analysis record. The "
            "interactive Bottleneck Analysis window (Evaluate Corridors "
            "menu) offers the same analysis with a live width graph and "
            "adjustable threshold; this tool is the scripting and batch "
            "surface -- iterate it in ModelBuilder to reproduce the "
            "original's Batch Bottleneck runs. A modernized port of the "
            "CorridorDesigner Evaluation Tools' Bottleneck Analysis.")
        self.category = "Corridor Designer Tools\\Corridor Designer"
        self.canRunInBackground = False
        self._auto_out = None

    def getParameterInfo(self):
        corridor = arcpy.Parameter(
            displayName="Corridor polygon",
            name="corridor", datatype=["GPFeatureLayer", "DEFeatureClass"],
            parameterType="Required", direction="Input")
        corridor_exp = arcpy.Parameter(
            displayName="Corridor selection expression (when the layer "
                        "holds several corridors)",
            name="corridor_expression", datatype="GPSQLExpression",
            parameterType="Optional", direction="Input")
        corridor_exp.parameterDependencies = ["corridor"]
        block_a = arcpy.Parameter(
            displayName="Wildland Block A",
            name="block_a", datatype=["GPFeatureLayer", "DEFeatureClass"],
            parameterType="Required", direction="Input")
        block_a_exp = arcpy.Parameter(
            displayName="Block A selection expression (when the layer "
                        "holds several blocks)",
            name="block_a_expression", datatype="GPSQLExpression",
            parameterType="Optional", direction="Input")
        block_a_exp.parameterDependencies = ["block_a"]
        block_b = arcpy.Parameter(
            displayName="Wildland Block B",
            name="block_b", datatype=["GPFeatureLayer", "DEFeatureClass"],
            parameterType="Required", direction="Input")
        block_b_exp = arcpy.Parameter(
            displayName="Block B selection expression (when the layer "
                        "holds several blocks)",
            name="block_b_expression", datatype="GPSQLExpression",
            parameterType="Optional", direction="Input")
        block_b_exp.parameterDependencies = ["block_b"]
        threshold = arcpy.Parameter(
            displayName="Width threshold, meters (optional; classifies "
                        "the route into above/below stretches)",
            name="threshold", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        out_route = arcpy.Parameter(
            displayName="Output route feature class",
            name="out_route", datatype="DEFeatureClass",
            parameterType="Required", direction="Output")
        out_points = arcpy.Parameter(
            displayName="Output station points (with widths)",
            name="out_points", datatype="DEFeatureClass",
            parameterType="Optional", direction="Output")
        out_segments = arcpy.Parameter(
            displayName="Output above/below-threshold segments",
            name="out_segments", datatype="DEFeatureClass",
            parameterType="Optional", direction="Output")
        n_stations = arcpy.Parameter(
            displayName="Number of width stations along the route",
            name="n_stations", datatype="GPLong",
            parameterType="Optional", direction="Input",
            category="Advanced")
        n_stations.value = bottleneck_analysis.DEFAULT_STATIONS
        boundary_step = arcpy.Parameter(
            displayName="Boundary sampling spacing, meters (blank = "
                        "automatic)",
            name="boundary_step", datatype="GPDouble",
            parameterType="Optional", direction="Input",
            category="Advanced")
        simplify = arcpy.Parameter(
            displayName="Boundary simplification tolerance, meters "
                        "(blank = automatic; 0 = none)",
            name="simplify_tolerance", datatype="GPDouble",
            parameterType="Optional", direction="Input",
            category="Advanced")
        profile_json = arcpy.Parameter(
            displayName="Profile JSON path (used by the Bottleneck "
                        "Analysis window; leave blank)",
            name="profile_json", datatype="GPString",
            parameterType="Optional", direction="Input",
            category="Advanced")
        return [corridor, corridor_exp, block_a, block_a_exp, block_b,
                block_b_exp, threshold, out_route, out_points, out_segments,
                n_stations, boundary_step, simplify, profile_json]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        cor, outr = P["corridor"], P["out_route"]
        # Same-layer convenience: picking one blocks layer for BOTH slots
        # with a recognizable 2-value Block field fills the expressions.
        ba, bb = P["block_a"], P["block_b"]
        if (ba.valueAsText and bb.valueAsText
                and ba.valueAsText == bb.valueAsText
                and not ba.hasBeenValidated
                and not P["block_a_expression"].altered
                and not P["block_b_expression"].altered):
            try:
                src = ba.value or ba.valueAsText
                have = {f.name for f in arcpy.ListFields(src)}
                field = next((f for f in ("Block", "Category")
                              if f in have), None)
                if field:
                    vals = sorted({r[0] for r in
                                   arcpy.da.SearchCursor(src, [field])
                                   if r[0] is not None})
                    if len(vals) == 2:
                        def _lit(v):
                            return ("'{}'".format(v)
                                    if isinstance(v, str) else str(v))
                        P["block_a_expression"].value = "{} = {}".format(
                            field, _lit(vals[0]))
                        P["block_b_expression"].value = "{} = {}".format(
                            field, _lit(vals[1]))
            except Exception:
                pass
        if cor.valueAsText and not cor.hasBeenValidated:
            if not outr.altered or outr.valueAsText == self._auto_out:
                try:
                    base = os.path.splitext(os.path.basename(
                        str(cor.valueAsText)))[0]
                    ws = arcpy.env.workspace or os.path.dirname(
                        arcpy.Describe(cor.value or cor.valueAsText)
                        .catalogPath)
                    sug = _unique_name(
                        _legalize("Bottleneck_" + base), ws)
                    outr.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        for name in ("corridor", "block_a", "block_b"):
            p = P[name]
            if not p.valueAsText:
                continue
            try:
                shp = arcpy.Describe(p.value or p.valueAsText).shapeType
            except Exception:
                continue
            if shp and shp.lower() != "polygon":
                p.setErrorMessage(
                    "A polygon feature class or layer is required "
                    "(this is a {} dataset).".format(shp))
        t = P["threshold"]
        if t.value is not None and t.value <= 0:
            t.setErrorMessage("The width threshold must be greater than "
                              "zero (meters).")
        if (P["out_segments"].valueAsText and t.value is None):
            P["out_segments"].setWarningMessage(
                "Segments are the above/below-threshold stretches -- "
                "without a threshold this output is skipped.")
        return

    @staticmethod
    def _label_for(layer_text, expression):
        base = os.path.splitext(os.path.basename(str(layer_text)))[0]
        if expression:
            text = str(expression).replace("=", " ").replace("'", "")
            text = " ".join(text.split())
            return text if len(text) <= 40 else base
        return base

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(land_facet_linkage)
            importlib.reload(patch_analysis)
            importlib.reload(bottleneck_analysis)
            P = {p.name: p for p in parameters}
            thr = P["threshold"].value
            bottleneck_analysis.run_bottleneck(
                corridor=P["corridor"].value or P["corridor"].valueAsText,
                block_a=P["block_a"].value or P["block_a"].valueAsText,
                block_b=P["block_b"].value or P["block_b"].valueAsText,
                corridor_where=P["corridor_expression"].valueAsText or None,
                block_a_where=P["block_a_expression"].valueAsText or None,
                block_b_where=P["block_b_expression"].valueAsText or None,
                block_a_label=self._label_for(
                    P["block_a"].valueAsText,
                    P["block_a_expression"].valueAsText),
                block_b_label=self._label_for(
                    P["block_b"].valueAsText,
                    P["block_b_expression"].valueAsText),
                out_route=P["out_route"].valueAsText,
                out_points=P["out_points"].valueAsText or None,
                out_segments=P["out_segments"].valueAsText or None,
                threshold=(float(thr) if thr is not None else None),
                n_stations=int(P["n_stations"].value or
                               bottleneck_analysis.DEFAULT_STATIONS),
                boundary_step=(float(P["boundary_step"].value)
                               if P["boundary_step"].value is not None
                               else None),
                simplify_tolerance=(float(P["simplify_tolerance"].value)
                                    if P["simplify_tolerance"].value
                                    is not None else None),
                profile_json=P["profile_json"].valueAsText or None,
                messages=messages)
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class WeightedSummaryStatistics(object):
    """Weighted Summary Statistics -- record statistics AND
    length-/area-weighted statistics of numeric fields on polyline or
    polygon features, the per-unit-landscape description of an attribute.
    Port of the CorridorDesigner Evaluation Tools' Summary Statistics
    weighted family (Mean_WBL / Mean_WBA). See ``weighted_stats``."""

    def __init__(self):
        self.label = "Weighted Summary Statistics"
        self.description = (
            "Summarizes numeric attribute fields of a polyline or polygon "
            "feature class two ways, side by side: ordinary record "
            "statistics (each record one equal vote: count, min, max, "
            "range, sum, mean, standard deviation, variance, median) and "
            "geometry-weighted statistics, where each record is weighted "
            "by its geodesic length (polylines) or area (polygons): "
            "weighted mean, standard deviation, variance and median. For "
            "attributes that describe a per-unit-landscape property -- "
            "habitat suitability, canopy cover, resistance, road effects "
            "-- the weighted statistics are the ecologically correct "
            "description: they report the value of an average unit of "
            "land (or kilometer of line), not an average mapping unit, "
            "and they do not change when the same landscape is subdivided "
            "into different polygons. An optional case field groups the "
            "rows (one set of statistics per class). A map layer's "
            "selection is honored. A port of the CorridorDesigner "
            "Evaluation Tools' Summary Statistics weighted-statistics "
            "family (Mean_WBL / Mean_WBA). No Spatial Analyst needed.")
        self.category = "Corridor Designer Tools\\Corridor Designer"
        self.canRunInBackground = False
        self._auto_out = None

    def getParameterInfo(self):
        in_features = arcpy.Parameter(
            displayName="Input polyline or polygon features",
            name="in_features",
            datatype=["GPFeatureLayer", "DEFeatureClass"],
            parameterType="Required", direction="Input")
        fields = arcpy.Parameter(
            displayName="Numeric field(s) to summarize", name="fields",
            datatype="Field", parameterType="Required", direction="Input",
            multiValue=True)
        fields.parameterDependencies = [in_features.name]
        fields.filter.list = ["Short", "Long", "BigInteger", "Float",
                              "Double"]
        case_field = arcpy.Parameter(
            displayName="Case field (optional -- one row of statistics "
                        "per class)", name="case_field",
            datatype="Field", parameterType="Optional", direction="Input")
        case_field.parameterDependencies = [in_features.name]
        case_field.filter.list = ["Short", "Long", "BigInteger", "Text",
                                  "Date"]
        out_table = arcpy.Parameter(
            displayName="Output table", name="out_table",
            datatype="DETable", parameterType="Required",
            direction="Output")
        return [in_features, fields, case_field, out_table]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        inf, outt = P["in_features"], P["out_table"]
        if inf.valueAsText:
            if not outt.altered or outt.valueAsText == self._auto_out:
                try:
                    base = _legalize(os.path.splitext(os.path.basename(
                        inf.valueAsText))[0] + "_WeightedStats")
                    ws = arcpy.env.workspace or os.path.dirname(
                        arcpy.Describe(inf.valueAsText).catalogPath)
                    sug = _unique_name(base, ws)
                    outt.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        inf = P["in_features"]
        if inf.valueAsText:
            try:
                shp = str(getattr(arcpy.Describe(inf.value
                                                 or inf.valueAsText),
                                  "shapeType", ""))
            except Exception:
                shp = ""
            if shp and shp not in ("Polyline", "Polygon"):
                inf.setErrorMessage(
                    "A POLYLINE or POLYGON feature class is required -- "
                    "the weighted statistics weight each record by its "
                    "length or area, which a {} feature does not have. "
                    "For plain record statistics on any table, use "
                    "Esri's Summary Statistics tool.".format(shp))
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(mahalanobis)
            importlib.reload(weighted_stats)
            P = {p.name: p for p in parameters}
            raw = P["fields"].valueAsText or ""
            field_list = [f.strip("' ") for f in raw.split(";")
                          if f.strip("' ")]
            weighted_stats.run_weighted_stats(
                in_features=P["in_features"].value
                or P["in_features"].valueAsText,
                fields=field_list,
                out_table=P["out_table"].valueAsText,
                case_field=P["case_field"].valueAsText or None,
                messages=messages)
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class FindRasterExtremeValues(object):
    """Find Raster Extreme Values -- peaks and low points of a DEM as a point
    feature class, with topographic prominence / depression depth and an
    edge-of-data flag. See ``raster_extremes``."""

    def __init__(self):
        self.label = "Find Raster Extreme Values"
        self.description = (
            "Finds the regional extremes of any raster surface and writes one "
            "point per extreme. On a DEM those are summits and sinks -- a low "
            "point is a cell (or connected flat) with no lower neighbor, a "
            "peak the same on the inverted surface -- but the tool works "
            "identically on any continuous raster: a slope raster gives the "
            "steepest and flattest points on the landscape, a habitat-"
            "suitability surface gives the locations of best and worst "
            "habitat, and the same goes for temperature, wetness, or any "
            "other modeled value. Flat tops and flat-bottomed basins yield "
            "one point each; flats that drain (benches) are excluded. Each "
            "point carries the source raster name and workspace, its value, "
            "X and Y (in the output's coordinate system -- the raster's, "
            "unless the Output Coordinates environment overrides it, which "
            "this tool honors), its prominence (for a DEM: topographic "
            "prominence or depression depth; for other surfaces: how far the "
            "value stands above or below its surroundings), and a flag "
            "marking extremes on the edge of the data whose neighbors are "
            "unknown. Optional filters: minimum prominence/depth, and a "
            "dominance radius keeping only the most extreme point within a "
            "circle of that many cells. Needs no Spatial Analyst.")
        self.category = "Topographic Analysis Tools"
        self.canRunInBackground = False
        self._auto_out = None

    def getParameterInfo(self):
        in_raster = arcpy.Parameter(
            displayName="Input raster surface (DEM)", name="in_raster",
            datatype=["GPRasterLayer", "DERasterDataset"],
            parameterType="Required", direction="Input")
        extreme_type = arcpy.Parameter(
            displayName="Extremes to find", name="extreme_type",
            datatype="GPString", parameterType="Required", direction="Input")
        extreme_type.filter.type = "ValueList"
        extreme_type.filter.list = raster_extremes.EXTREME_TYPES
        extreme_type.value = raster_extremes.EXTREME_TYPES[0]
        out_fc = arcpy.Parameter(
            displayName="Output point feature class", name="out_fc",
            datatype="DEFeatureClass", parameterType="Required",
            direction="Output")
        min_prom = arcpy.Parameter(
            displayName="Minimum prominence / depth (raster units)",
            name="min_prominence",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        min_prom.value = 0.0
        window = arcpy.Parameter(
            displayName="Dominance radius (cells; 1.5 = every extreme)",
            name="window",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        window.value = 1.5
        return [in_raster, extreme_type, out_fc, min_prom, window]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        inr, outr = P["in_raster"], P["out_fc"]
        if inr.valueAsText:
            if not outr.altered or outr.valueAsText == self._auto_out:
                try:
                    base = _legalize(os.path.splitext(os.path.basename(
                        inr.valueAsText))[0] + "_Extremes")
                    ws = arcpy.env.workspace or os.path.dirname(
                        arcpy.Describe(inr.valueAsText).catalogPath)
                    sug = _unique_name(base, ws)
                    outr.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        inr = P["in_raster"]
        if inr.valueAsText:
            try:
                if arcpy.Describe(inr.valueAsText).bandCount != 1:
                    inr.setErrorMessage("The raster must be single band.")
            except Exception:
                pass
        mp = P["min_prominence"].value
        if mp is not None and mp < 0:
            P["min_prominence"].setErrorMessage(
                "The minimum prominence must be zero or positive.")
        w = P["window"].value
        if w is not None and w < 1:
            P["window"].setErrorMessage(
                "The dominance radius must be at least 1 cell (1.5 = the "
                "eight neighbors, which reports every extreme).")
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(raster_extremes)
            P = {p.name: p for p in parameters}
            in_path = (_resolve_raster_path(P["in_raster"])
                       or P["in_raster"].valueAsText)
            out_lyrx = raster_extremes.run_find_extremes(
                in_raster=in_path,
                out_fc=P["out_fc"].valueAsText,
                extreme_type=P["extreme_type"].valueAsText,
                min_prominence=P["min_prominence"].value or 0.0,
                window=P["window"].value or 1.5,
                messages=messages)
            if out_lyrx:
                try:
                    P["out_fc"].symbology = out_lyrx
                except Exception as e:
                    messages.addWarningMessage(
                        "Could not set output symbology: {}".format(e))
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class InvertRaster(object):
    """Invert Raster -- 1/(x + c), turning a high-is-good surface into a
    least-cost surface. The dialog follows the input's shape: a single-band
    input asks for one output raster; a multi-band input (a Land Facet Density
    raster) asks for a workspace + prefix and fans out one single-band cost
    raster per band. See ``invert_raster``."""

    def __init__(self):
        self.label = "Invert Raster"
        self.description = (
            "Numerically inverts a raster -- each output cell is 1/(x + c) -- "
            "so a surface in which high values mean good habitat (a diversity "
            "index, a Land Facet Density raster) becomes a least-cost surface "
            "in which that good ground is cheap to cross. A single-band input "
            "produces one output raster; a multi-band Land Facet Density "
            "raster produces one single-band cost raster per facet, named from "
            "its own records, with the stored integer scaling converted back "
            "to 0-1 proportions first so the constant keeps its intended "
            "meaning. The small constant c (default 0.1, strongly recommended "
            "by the Land Facet manual) prevents zero cells from dividing to "
            "NoData. An alternative linear method (100 - x) reproduces the "
            "ArcMap CorridorDesigner CorridorModel tool's internal "
            "suitability-to-cost conversion for 0-100 habitat suitability "
            "models, with a cost of exactly 0 bumped to 1 as that tool did. "
            "Every output carries a record of its place in the Land "
            "Facet chain. A modernized port of the Land Facet Corridor "
            "Designer's Invert Raster tool.")
        self.category = "Corridor Designer Tools\\Land Facet Corridor Designer"
        self.canRunInBackground = False
        self._auto_out = None

    def getParameterInfo(self):
        in_raster = arcpy.Parameter(
            displayName="Input raster (high values = good)", name="in_raster",
            datatype=["GPRasterLayer", "DERasterDataset", "DERasterBand"],
            parameterType="Required", direction="Input")
        out_raster = arcpy.Parameter(
            displayName="Output inverted raster (single-band input)",
            name="out_raster",
            datatype="DERasterDataset", parameterType="Optional",
            direction="Output")
        out_ws = arcpy.Parameter(
            displayName="Output workspace (multi-band input)",
            name="out_workspace", datatype="DEWorkspace",
            parameterType="Optional", direction="Input")
        out_prefix = arcpy.Parameter(
            displayName="Output name prefix (multi-band input)",
            name="out_prefix",
            datatype="GPString", parameterType="Optional", direction="Input")
        out_prefix.value = "Inv"
        method = arcpy.Parameter(
            displayName="Inversion method", name="method",
            datatype="GPString", parameterType="Required", direction="Input")
        method.filter.type = "ValueList"
        method.filter.list = [self._RECIP_LABEL, self._LINEAR_LABEL]
        method.value = self._RECIP_LABEL
        add_constant = arcpy.Parameter(
            displayName="Constant added before inverting (blank = none)",
            name="add_constant",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        add_constant.value = invert_raster.DEFAULT_CONSTANT
        facets = arcpy.Parameter(
            displayName="Facets / bands to invert (default: all)",
            name="facets", datatype="GPString", parameterType="Optional",
            direction="Input", multiValue=True)
        return [in_raster, out_raster, out_ws, out_prefix, method,
                add_constant, facets]

    _RECIP_LABEL = "Reciprocal: 1 / (x + c)"
    _LINEAR_LABEL = "Linear: 100 - x (ArcMap CorridorModel, for 0-100 HSMs)"

    def _is_linear(self, P):
        return str(P["method"].valueAsText or "").startswith("Linear")

    def isLicensed(self):
        return True

    def _band_count(self, inr):
        # Resolve through the value OBJECT first: a map layer can report
        # .valueAsText as a CIMPATH=... string Describe rejects, which
        # silently returned 1 and disabled the multi-band UI for exactly
        # the multi-band Density input it exists for.
        try:
            return getattr(
                arcpy.Describe(_resolve_raster_path(inr)
                               or inr.valueAsText), "bandCount", 1)
        except Exception:
            return 1

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        inr, outr = P["in_raster"], P["out_raster"]
        multi = bool(inr.valueAsText) and self._band_count(inr) > 1

        # The dialog follows the input's shape: single-band -> one output
        # raster; multi-band -> workspace + prefix (+ facet picker).
        outr.enabled = not multi
        P["out_workspace"].enabled = multi
        P["out_prefix"].enabled = multi
        P["facets"].enabled = multi
        # The constant belongs to the reciprocal only; the linear method
        # (100 - x) ignores it. Input param, so disabling without emptying
        # is safe -- the value comes back if the user switches back.
        P["add_constant"].enabled = not self._is_linear(P)
        # A DISABLED output parameter still holding a value gets its dataset
        # PRE-DELETED by the GP framework on Run -- empty it unconditionally
        # (see pyt-dialog gotcha: the vanishing-raster bug).
        if not outr.enabled and outr.valueAsText:
            outr.value = None
            self._auto_out = None

        if inr.valueAsText and not inr.hasBeenValidated:
            try:
                path = _resolve_raster_path(inr) or inr.valueAsText
                rec, _bn = invert_raster.source_density_record(path)
                choices = []
                if rec:
                    for b in rec.get("bands") or []:
                        choices.append("{} ({})".format(
                            b.get("facet_id"),
                            land_facet_linkage.facet_label(b)))
                if choices:
                    P["facets"].filter.list = choices
                else:
                    # New input carries no record: CLEAR the previous
                    # raster's facet list (and any stale picks), else a
                    # pick from the old raster silently narrows the run.
                    P["facets"].filter.list = []
                    P["facets"].value = None
            except Exception:
                pass

        if inr.valueAsText and not multi:
            if not outr.altered or outr.valueAsText == self._auto_out:
                try:
                    base = _legalize("Inv_" + os.path.splitext(
                        os.path.basename(inr.valueAsText))[0])
                    ws = arcpy.env.workspace or os.path.dirname(
                        arcpy.Describe(inr.valueAsText).catalogPath)
                    sug = _unique_name(base, ws)
                    outr.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        inr = P["in_raster"]
        if inr.valueAsText:
            multi = self._band_count(inr) > 1
            if multi and not P["out_workspace"].valueAsText:
                P["out_workspace"].setErrorMessage(
                    "The input is multi-band, so an output workspace is "
                    "required; each band is written as its own single-band "
                    "cost raster.")
            if not multi and not P["out_raster"].valueAsText:
                P["out_raster"].setErrorMessage(
                    "The input is single band, so the output raster name is "
                    "required.")
        if not self._is_linear(P):
            c = P["add_constant"].value
            if c is not None and c < 0:
                P["add_constant"].setErrorMessage(
                    "The constant must be zero or positive.")
            if c is None or c == 0:
                P["add_constant"].setWarningMessage(
                    "Without a constant, any cell whose value is exactly "
                    "zero becomes NoData in the output (division by zero). "
                    "The Land Facet manual strongly recommends 0.1.")
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(land_facet_linkage)
            importlib.reload(land_facet_mahalanobis)
            importlib.reload(invert_raster)
            P = {p.name: p for p in parameters}
            in_path = (_resolve_raster_path(P["in_raster"])
                       or P["in_raster"].valueAsText)
            picked = P["facets"].valueAsText
            facet_values = None
            if picked:
                facet_values = [t.strip().strip("'").split("(", 1)[0].strip()
                                for t in picked.split(";") if t.strip()]
            invert_raster.run_invert(
                in_raster=in_path,
                out_raster=P["out_raster"].valueAsText,
                out_workspace=P["out_workspace"].valueAsText,
                out_prefix=P["out_prefix"].valueAsText or "Inv",
                add_constant=P["add_constant"].value,
                facet_values=facet_values,
                method=(invert_raster.METHOD_LINEAR if self._is_linear(P)
                        else invert_raster.METHOD_RECIPROCAL),
                messages=messages)
            if P["out_raster"].valueAsText:
                _writeback_resolved_raster(P, "out_raster")
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


# ---------------------------------------------------------------------------
# CorridorDesigner HSM-building chain (hsm_tools) -- original tools by Dan
# Majka (primary author); ArcGIS Pro versions by Jeff Jenness and Dan Majka.
# ---------------------------------------------------------------------------
def _vt_cell_text(v):
    """Human-readable text for a value-table cell.

    A cell picked from the dialog's DROPDOWN arrives as an arcpy wrapper
    object (MappingLayerObject / MappingTableObject) whose str() is a
    bare repr like '<MappingTableObject object at 0x...>' -- useless for
    name matching and ugly in messages (Jeff's Run-blocking error,
    2026-08-14). Prefer the object's own name-ish attributes, then
    Describe, then str()."""
    if v is None:
        return ""
    s = str(v)
    if not (s.startswith("<") and "object at 0x" in s):
        return s
    for attr in ("name", "longName", "dataSource", "value"):
        try:
            n = getattr(v, attr, None)
        except Exception:
            n = None
        if n:
            return str(n)
    try:
        d = arcpy.Describe(v)
        n = getattr(d, "catalogPath", None) or getattr(d, "name", None)
        if n:
            return str(n)
    except Exception:
        pass
    return s


def _vt_raster_path(v):
    """A usable catalog path for one raster/table cell of a value table
    (may be a Layer/Table object, a CIMPATH string, or a plain path).
    Describe first, then the object's own path-ish attributes, then the
    display text as a last resort."""
    try:
        cp = getattr(arcpy.Describe(v), "catalogPath", None)
        if cp:
            return cp
    except Exception:
        pass
    for attr in ("dataSource", "catalogPath"):
        try:
            p = getattr(v, attr, None)
            if p:
                return str(p)
        except Exception:
            pass
    return _vt_cell_text(v) or str(v)


def _hsm_lyrx():
    """The bundled default HSM symbology (Jeff's Black Bear HSI classified
    ramp, generalized to every 0-100 suitability surface), or None if the
    file is missing."""
    p = os.path.join(os.path.dirname(_PYT_PATH), "hsm_symbology.lyrx")
    return p if os.path.isfile(p) else None


def _apply_hsm_symbology(P, messages, name="out_raster"):
    """Set the bundled HSM lyrx on an output parameter (run-end pattern)."""
    lyrx = _hsm_lyrx()
    if not lyrx:
        return
    try:
        P[name].symbology = lyrx
    except Exception as e:
        messages.addWarningMessage(
            "Could not set output symbology: {}".format(e))


def _clear_factor_named_output(factors_param, out_param):
    """Undo Pro's auto-generated output name on the HSM build tools.

    When the first input of a GP tool changes, Pro's dialog fills an empty
    required output with ``<first input name>_<tool name>`` in the current
    workspace. For Create HSM / Combine Habitat Factors the first input is
    a habitat FACTOR (elevation, land cover...), never the species being
    modeled, so that guess is always wrong -- the user should name the
    model deliberately (Jeff, 2026-08-14). On the validation cycle where
    the factors just changed, an output whose base name starts with the
    first factor's base name is treated as that auto-guess and cleared.
    A user-typed name survives: it persists across factor changes, and
    matches only if deliberately named after the first factor."""
    if factors_param.hasBeenValidated or not out_param.valueAsText:
        return
    rows = factors_param.values or []
    if not rows or rows[0][0] in (None, ""):
        return
    base = os.path.splitext(
        os.path.basename(_vt_cell_text(rows[0][0])))[0].lower()
    out_base = os.path.splitext(
        os.path.basename(out_param.valueAsText))[0].lower()
    if base and out_base.startswith(base):
        out_param.value = None


def _hsm_weights_message(factors_param, weight_col):
    """Set an error on ``factors_param`` when complete rows' weights do not
    sum to 100 (the original tools' hard rule)."""
    rows = factors_param.values or []
    if not rows:
        return
    weights = []
    for row in rows:
        wt = row[weight_col]
        if wt in (None, ""):
            return                       # row still being edited; stay quiet
        try:
            weights.append(float(wt))
        except (TypeError, ValueError):
            return
        if weights[-1] <= 0:
            factors_param.setErrorMessage(
                "Every factor weight must be a positive number.")
            return
    total = sum(weights)
    if abs(total - 100) > 1e-9:
        factors_param.setErrorMessage(
            "The factor weights must sum to exactly 100 (they sum to "
            "{:g}). The weights are relative importances, normalized to "
            "w/100 when combined.".format(total))


class HabitatSuitabilityModel(object):
    """HSM 1 -- reclassify factor rasters via ASCII remap files and combine
    by weighted geometric or additive mean. See ``hsm_tools.run_hsm``."""

    def __init__(self):
        self.label = "Create Habitat Suitability Model"
        self.description = (
            "Builds a habitat suitability model (HSM) on the 0-100 scale "
            "(100 = best habitat) from any number of habitat factor rasters "
            "(land cover, elevation, distance to roads...). Each factor is "
            "first reclassified onto 0-100 with a remap source of either "
            "kind: a tab-delimited ASCII remap file (the original "
            "CorridorDesigner format: 'value : score' or 'from to : "
            "score', ascending) or a geodatabase remap table (FromValue/"
            "ToValue/NewValue fields, or OriginalValue/NewValue) -- build "
            "either with the Create HSM Remap Table button on the ribbon, "
            "which writes the kind matching where your raster lives. The "
            "factors are then combined "
            "by weighted geometric mean (recommended: a 0 score in any "
            "factor zeroes the cell -- Liebig's Law of the Minimum) or "
            "weighted additive mean (equivalent to Weighted Overlay). "
            "Weights are numbers summing to 100. The first factor defines "
            "the output grid; others are resampled onto it if needed. "
            "Optionally saves each reclassified factor (as <name>_r) for "
            "reuse in Combine Habitat Factors when experimenting with "
            "weights. A modernized port of the CorridorDesigner Habitat "
            "Suitability Model tool by Dan Majka; this ArcGIS Pro version "
            "by Jeff Jenness and Dan Majka. Needs no Spatial Analyst.")
        self.category = "Corridor Designer Tools\\Corridor Designer"
        self.canRunInBackground = False

    def getParameterInfo(self):
        factors = arcpy.Parameter(
            displayName="Habitat factors (raster, remap file, weight; "
                        "weights must sum to 100)",
            name="factors", datatype="GPValueTable",
            parameterType="Required", direction="Input")
        factors.columns = [["GPRasterLayer", "Habitat factor raster"],
                           ["GPTableView", "Remap file or table"],
                           ["GPDouble", "Weight (sum to 100)"]]
        method = arcpy.Parameter(
            displayName="Method of combining factors", name="method",
            datatype="GPString", parameterType="Required",
            direction="Input")
        method.filter.list = [hsm_tools.GEOMETRIC, hsm_tools.ADDITIVE]
        method.value = hsm_tools.GEOMETRIC
        out_raster = arcpy.Parameter(
            displayName="Output habitat suitability model",
            name="out_raster", datatype="DERasterDataset",
            parameterType="Required", direction="Output")
        save_reclass = arcpy.Parameter(
            displayName="Save reclassified habitat factors (for Combine "
                        "Habitat Factors)",
            name="save_reclassified", datatype="GPBoolean",
            parameterType="Optional", direction="Input")
        save_reclass.value = False
        # Derived (never shown in the dialog): the <base>_r rasters written
        # when the save option is on. Handing them to a derived output is
        # what makes Pro add each one to the map, the same way the model
        # itself is added (Jeff, 2026-08-14); scripts get them on the
        # Result object.
        saved_out = arcpy.Parameter(
            displayName="Saved reclassified factors", name="saved_factors",
            datatype="DERasterDataset", parameterType="Derived",
            direction="Output", multiValue=True)
        return [factors, method, out_raster, save_reclass, saved_out]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        # NO remap auto-suggestion, by design (Jeff, 2026-08-14): one
        # habitat raster legitimately spawns several species-specific
        # remap tables (bear_elev, cougar_elev...), so exact-name matching
        # guesses wrong in the very workflows the tool exists for.
        _clear_factor_named_output(P["factors"], P["out_raster"])
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        _hsm_weights_message(P["factors"], weight_col=2)
        for row in (P["factors"].values or []):
            rf = row[1]
            if rf in (None, ""):
                continue
            # A dropdown-picked cell is a wrapper OBJECT: test it as-is
            # first (str() would be a repr and always "not exist" --
            # Jeff's Run-blocking false error, 2026-08-14).
            try:
                if arcpy.Exists(rf):
                    continue
            except Exception:
                pass
            rfs = _vt_raster_path(rf)
            if not os.path.isfile(rfs) and not arcpy.Exists(rfs):
                P["factors"].setErrorMessage(
                    "The remap file/table {} does not exist.".format(
                        _vt_cell_text(rf)))
                break
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(land_facet_linkage)
            importlib.reload(hsm_tools)
            P = {p.name: p for p in parameters}
            # both the raster and the remap cells may hold map layer/table
            # references -- resolve each to a catalog path
            facs = [(_vt_raster_path(row[0]), _vt_raster_path(row[1]),
                     float(row[2]))
                    for row in (P["factors"].values or [])]
            saved = []
            hsm_tools.run_hsm(
                factors=facs,
                method=P["method"].valueAsText,
                out_raster=P["out_raster"].valueAsText,
                save_reclassified=bool(P["save_reclassified"].value),
                messages=messages, saved_paths=saved)
            _writeback_resolved_raster(P, "out_raster")
            _apply_hsm_symbology(P, messages)
            if saved:
                # Derived multivalue output -> Pro adds each saved factor
                # to the map; they are 0-100 scores, so the HSM symbology
                # fits them too (best-effort: silently skipped if Pro
                # declines it on a multivalue parameter).
                P["saved_factors"].value = saved
                lyrx = _hsm_lyrx()
                if lyrx:
                    try:
                        P["saved_factors"].symbology = lyrx
                    except Exception:
                        pass
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class CombineHabitatFactors(object):
    """HSM 2 -- weighted combine of ALREADY-reclassified (0-100) factors.
    See ``hsm_tools.run_combine``."""

    def __init__(self):
        self.label = "Combine Habitat Factors"
        self.description = (
            "Combines habitat factor rasters that are already scored on the "
            "0-100 suitability scale into one habitat suitability model, by "
            "weighted geometric mean (recommended) or weighted additive "
            "mean, with weights summing to 100. Use this to "
            "experiment with different weights or combination methods "
            "without re-running the reclassification step -- the Create "
            "Habitat Suitability Model tool can save its reclassified "
            "factors (<name>_r) exactly for this. The first factor defines "
            "the output grid. A modernized port of the CorridorDesigner "
            "Combine Habitat Factors tool by Dan Majka; this ArcGIS Pro "
            "version by Jeff Jenness and Dan Majka. Needs no Spatial "
            "Analyst.")
        self.category = "Corridor Designer Tools\\Corridor Designer"
        self.canRunInBackground = False

    def getParameterInfo(self):
        factors = arcpy.Parameter(
            displayName="Reclassified habitat factors (raster, weight; "
                        "weights must sum to 100)",
            name="factors", datatype="GPValueTable",
            parameterType="Required", direction="Input")
        factors.columns = [["GPRasterLayer",
                            "Reclassified factor raster (0-100)"],
                           ["GPDouble", "Weight (sum to 100)"]]
        method = arcpy.Parameter(
            displayName="Method of combining factors", name="method",
            datatype="GPString", parameterType="Required",
            direction="Input")
        method.filter.list = [hsm_tools.GEOMETRIC, hsm_tools.ADDITIVE]
        method.value = hsm_tools.GEOMETRIC
        out_raster = arcpy.Parameter(
            displayName="Output habitat suitability model",
            name="out_raster", datatype="DERasterDataset",
            parameterType="Required", direction="Output")
        return [factors, method, out_raster]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        _clear_factor_named_output(P["factors"], P["out_raster"])
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        _hsm_weights_message(P["factors"], weight_col=1)
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(land_facet_linkage)
            importlib.reload(hsm_tools)
            P = {p.name: p for p in parameters}
            facs = [(_vt_raster_path(row[0]), float(row[1]))
                    for row in (P["factors"].values or [])]
            hsm_tools.run_combine(
                factors=facs,
                method=P["method"].valueAsText,
                out_raster=P["out_raster"].valueAsText,
                messages=messages)
            _writeback_resolved_raster(P, "out_raster")
            _apply_hsm_symbology(P, messages)
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class NormalizeExistingHSM(object):
    """HSM 3 -- linear stretch of an externally built HSM onto 0-100.
    See ``hsm_tools.run_normalize``."""

    def __init__(self):
        self.label = "Normalize Existing HSM"
        self.description = (
            "Linearly stretches a habitat suitability model built outside "
            "CorridorDesigner (a logistic-regression surface, an expert "
            "model on some other scale...) onto the 0-100 suitability scale "
            "the HSM chain expects: you name the value meaning worst "
            "habitat (becomes 0) and best habitat (becomes 100), and the "
            "stretch is ((x - worst) / (best - worst)) * 100. A model where "
            "low values mean good habitat inverts naturally (give worst > "
            "best). Values beyond the anchors are clamped to 0-100 by "
            "default (uncheck to write them as-is, as the original did). A "
            "modernized port of the CorridorDesigner Normalize Existing "
            "HSM tool by Dan Majka; this ArcGIS Pro version by Jeff "
            "Jenness and Dan Majka. Needs no Spatial Analyst.")
        self.category = "Corridor Designer Tools\\Corridor Designer"
        self.canRunInBackground = False
        self._auto_out = None

    def getParameterInfo(self):
        in_raster = arcpy.Parameter(
            displayName="Input existing habitat suitability model",
            name="in_raster",
            datatype=["GPRasterLayer", "DERasterDataset", "DERasterBand"],
            parameterType="Required", direction="Input")
        worst = arcpy.Parameter(
            displayName="Value for WORST habitat in your model",
            name="worst", datatype="GPDouble", parameterType="Required",
            direction="Input")
        best = arcpy.Parameter(
            displayName="Value for BEST habitat in your model",
            name="best", datatype="GPDouble", parameterType="Required",
            direction="Input")
        clamp = arcpy.Parameter(
            displayName="Clamp results to 0-100", name="clamp",
            datatype="GPBoolean", parameterType="Optional",
            direction="Input")
        clamp.value = True
        out_raster = arcpy.Parameter(
            displayName="Output normalized habitat suitability model",
            name="out_raster", datatype="DERasterDataset",
            parameterType="Required", direction="Output")
        return [in_raster, worst, best, clamp, out_raster]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        inr, outr = P["in_raster"], P["out_raster"]
        if inr.valueAsText and not inr.hasBeenValidated:
            if not outr.altered or outr.valueAsText == self._auto_out:
                try:
                    base = _legalize("HSM_Norm_" + os.path.splitext(
                        os.path.basename(inr.valueAsText))[0])
                    ws = arcpy.env.workspace or os.path.dirname(
                        arcpy.Describe(inr.valueAsText).catalogPath)
                    sug = _unique_name(base, ws)
                    outr.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        if (P["worst"].value is not None and P["best"].value is not None
                and float(P["worst"].value) == float(P["best"].value)):
            P["best"].setErrorMessage(
                "The worst and best habitat values are equal; the stretch "
                "would divide by zero.")
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(land_facet_linkage)
            importlib.reload(hsm_tools)
            P = {p.name: p for p in parameters}
            in_path = (_resolve_raster_path(P["in_raster"])
                       or P["in_raster"].valueAsText)
            hsm_tools.run_normalize(
                in_raster=in_path,
                worst=float(P["worst"].value),
                best=float(P["best"].value),
                out_raster=P["out_raster"].valueAsText,
                clamp=bool(P["clamp"].value),
                messages=messages)
            _writeback_resolved_raster(P, "out_raster")
            _apply_hsm_symbology(P, messages)
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class ReclassifyFeaturesInHSM(object):
    """Modify HSM 1 -- burn polygon features into an HSM at a fixed score.
    See ``hsm_tools.run_reclassify_features``."""

    def __init__(self):
        self.label = "Reclassify Features in HSM"
        self.description = (
            "Assigns a fixed suitability score (0-100) to every cell of a "
            "habitat suitability model that falls inside your polygon "
            "features -- for influences the base habitat factors could not "
            "capture: a fenced right-of-way scored 0, a wildlife-friendly "
            "easement scored higher, a mapped disturbance footprint... "
            "Cells outside the polygons keep their original scores; NoData "
            "stays NoData. If the polygon layer has an active selection in "
            "the map, only the selected features are used (a dataset "
            "picked via Browse has no selection and uses all features). A "
            "modernized port of the CorridorDesigner Reclassify Features "
            "tool by Dan Majka; this ArcGIS Pro version by Jeff Jenness "
            "and Dan Majka. Needs no Spatial Analyst.")
        self.category = "Corridor Designer Tools\\Corridor Designer"
        self.canRunInBackground = False
        self._auto_out = None

    def getParameterInfo(self):
        in_hsm = arcpy.Parameter(
            displayName="Input habitat suitability model",
            name="in_hsm",
            datatype=["GPRasterLayer", "DERasterDataset", "DERasterBand"],
            parameterType="Required", direction="Input")
        in_features = arcpy.Parameter(
            displayName="Polygon features to reclassify in the HSM",
            name="in_features",
            datatype=["GPFeatureLayer", "DEFeatureClass"],
            parameterType="Required", direction="Input")
        try:
            in_features.filter.list = ["Polygon"]
        except Exception:
            pass
        new_score = arcpy.Parameter(
            displayName="New habitat suitability score for those cells "
                        "(0-100)",
            name="new_score", datatype="GPDouble",
            parameterType="Required", direction="Input")
        out_raster = arcpy.Parameter(
            displayName="Output modified habitat suitability model",
            name="out_raster", datatype="DERasterDataset",
            parameterType="Required", direction="Output")
        return [in_hsm, in_features, new_score, out_raster]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        inr, outr = P["in_hsm"], P["out_raster"]
        if inr.valueAsText and not inr.hasBeenValidated:
            if not outr.altered or outr.valueAsText == self._auto_out:
                try:
                    base = _legalize("HSM_Reclass_" + os.path.splitext(
                        os.path.basename(inr.valueAsText))[0])
                    ws = arcpy.env.workspace or os.path.dirname(
                        arcpy.Describe(inr.valueAsText).catalogPath)
                    sug = _unique_name(base, ws)
                    outr.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        sc = P["new_score"].value
        if sc is not None and not (0 <= float(sc) <= 100):
            P["new_score"].setErrorMessage(
                "The suitability score must be between 0 and 100.")
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(land_facet_linkage)
            importlib.reload(hsm_tools)
            P = {p.name: p for p in parameters}
            in_path = (_resolve_raster_path(P["in_hsm"])
                       or P["in_hsm"].valueAsText)
            hsm_tools.run_reclassify_features(
                in_hsm=in_path,
                in_features=P["in_features"].value
                or P["in_features"].valueAsText,
                new_score=float(P["new_score"].value),
                out_raster=P["out_raster"].valueAsText,
                messages=messages)
            _writeback_resolved_raster(P, "out_raster")
            _apply_hsm_symbology(P, messages)
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class CriticalHabitatFeature(object):
    """Modify HSM 2 -- scale an HSM by distance-band percentages from a
    critical feature. See ``hsm_tools.run_critical_feature``."""

    def __init__(self):
        self.label = "Critical Habitat Feature"
        self.description = (
            "Rescales a habitat suitability model by distance from a "
            "critical habitat feature -- a resource the species must stay "
            "near (or a hazard it must stay away from). You provide "
            "distance bands in meters (converted to the raster's "
            "coordinate system automatically, including true spheroidal "
            "cell sizes for geographic rasters) with a percentage "
            "for each; every cell's suitability is multiplied by the "
            "percentage of the band its distance to the nearest "
            "critical-feature cell falls in. The workshop book's example: "
            "a riparian species keeps 100% of its score within 30 m of "
            "water, 80% from 30-60 m, 60% from 60-100 m, and 0% beyond "
            "100 m. The critical feature can be a feature layer (an active "
            "map selection is honored) or a raster (every data cell is the "
            "feature). Cells beyond your last band are left unchanged, "
            "with a warning -- end with a band out to a very large "
            "distance (e.g. '100 999999 : 0') to control that explicitly. "
            "A modernized port of the CorridorDesigner Critical Feature "
            "tool by Dan Majka; this ArcGIS Pro version by Jeff Jenness "
            "and Dan Majka. Needs no Spatial Analyst.")
        self.category = "Corridor Designer Tools\\Corridor Designer"
        self.canRunInBackground = False
        self._auto_out = None

    def getParameterInfo(self):
        in_hsm = arcpy.Parameter(
            displayName="Input habitat suitability model",
            name="in_hsm",
            datatype=["GPRasterLayer", "DERasterDataset", "DERasterBand"],
            parameterType="Required", direction="Input")
        in_critical = arcpy.Parameter(
            displayName="Critical habitat feature (features or raster)",
            name="in_critical",
            datatype=["GPFeatureLayer", "DEFeatureClass", "GPRasterLayer",
                      "DERasterDataset"],
            parameterType="Required", direction="Input")
        bands = arcpy.Parameter(
            displayName="Distance bands (from, to, percent of score kept)",
            name="bands", datatype="GPValueTable",
            parameterType="Required", direction="Input")
        bands.columns = [["GPDouble", "From distance (meters)"],
                         ["GPDouble", "To distance (meters)"],
                         ["GPDouble", "Percent of score kept (0-100)"]]
        out_raster = arcpy.Parameter(
            displayName="Output modified habitat suitability model",
            name="out_raster", datatype="DERasterDataset",
            parameterType="Required", direction="Output")
        return [in_hsm, in_critical, bands, out_raster]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        inr, outr = P["in_hsm"], P["out_raster"]
        if inr.valueAsText and not inr.hasBeenValidated:
            if not outr.altered or outr.valueAsText == self._auto_out:
                try:
                    base = _legalize("HSM_Critical_" + os.path.splitext(
                        os.path.basename(inr.valueAsText))[0])
                    ws = arcpy.env.workspace or os.path.dirname(
                        arcpy.Describe(inr.valueAsText).catalogPath)
                    sug = _unique_name(base, ws)
                    outr.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        rows = P["bands"].values or []
        prev = None
        overlaps = []
        for row in rows:
            lo, hi, pc = row[0], row[1], row[2]
            if lo is None or hi is None or pc is None:
                continue
            lo, hi, pc = float(lo), float(hi), float(pc)
            if hi < lo:
                P["bands"].setErrorMessage(
                    "The band {:g} to {:g} runs backwards.".format(lo, hi))
                return
            if not (0 <= pc <= 100):
                P["bands"].setErrorMessage(
                    "The percentage for band {:g}-{:g} must be between 0 "
                    "and 100.".format(lo, hi))
                return
            if prev is not None and (lo < prev[0] or hi < prev[1]):
                P["bands"].setErrorMessage(
                    "The distance bands must be in ascending order.")
                return
            # A genuine range overlap (a shared endpoint is the normal
            # touching-bands case, not an overlap): allowed, first band
            # wins -- but say so, or the trimming is invisible.
            if prev is not None and lo < prev[1]:
                overlaps.append((prev, (lo, hi, pc)))
            prev = (lo, hi, pc)
        if overlaps:
            P["bands"].setWarningMessage(
                "Overlapping distance bands -- cells in a shared range "
                "take the EARLIER band's percentage: " + " ".join(
                    "{:g}-{:g} m overlaps {:g}-{:g} m, so {:g}-{:g} m "
                    "keeps {:g}% and the later band effectively starts "
                    "at {:g} m.".format(
                        b[0], b[1], a[0], a[1], b[0], a[1], a[2], a[1])
                    for a, b in overlaps))
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(land_facet_linkage)
            importlib.reload(hsm_tools)
            P = {p.name: p for p in parameters}
            in_path = (_resolve_raster_path(P["in_hsm"])
                       or P["in_hsm"].valueAsText)
            crit = P["in_critical"].value or P["in_critical"].valueAsText
            try:
                if arcpy.Describe(crit).dataType in (
                        "RasterDataset", "RasterLayer", "RasterBand"):
                    crit = (_resolve_raster_path(P["in_critical"])
                            or P["in_critical"].valueAsText)
            except Exception:
                pass
            bands = [(float(r[0]), float(r[1]), float(r[2]))
                     for r in (P["bands"].values or [])]
            hsm_tools.run_critical_feature(
                in_hsm=in_path,
                in_critical=crit,
                bands=bands,
                out_raster=P["out_raster"].valueAsText,
                messages=messages)
            _writeback_resolved_raster(P, "out_raster")
            _apply_hsm_symbology(P, messages)
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class HabitatPatches(object):
    """Patch configuration dataset from an HSM. See
    ``hsm_tools.run_patch_map``."""

    def __init__(self):
        self.label = "Create Habitat Patches"
        self.description = (
            "Turns a habitat suitability model into habitat patch polygons "
            "classified by whether each is large enough to matter. "
            "The HSM is averaged over a circular moving window (so small "
            "inclusions and gaps do not fragment the patches), cells whose "
            "average meets your quality threshold become suitable habitat, "
            "touching suitable cells (edges or corners) are grouped into "
            "patches, and each patch is classified by its geodesic area in "
            "hectares: below the minimum breeding size = 'Too small', at "
            "least breeding size = 'Breeding patch' (supports at least one "
            "breeding event), at least population size = 'Population "
            "patch'. Output is one polygon per patch with the class, name "
            "and area, symbolized by class. A modernized port of the "
            "CorridorDesigner Patch Configuration tool by Dan Majka; this "
            "ArcGIS Pro version by Jeff Jenness and Dan Majka. Needs no "
            "Spatial Analyst.")
        self.category = "Corridor Designer Tools\\Corridor Designer"
        self.canRunInBackground = False
        self._auto_out = None

    def getParameterInfo(self):
        in_hsm = arcpy.Parameter(
            displayName="Input habitat suitability model",
            name="in_hsm",
            datatype=["GPRasterLayer", "DERasterDataset", "DERasterBand"],
            parameterType="Required", direction="Input")
        radius = arcpy.Parameter(
            displayName="Moving-window radius (for averaging the HSM)",
            name="radius", datatype="GPDouble",
            parameterType="Required", direction="Input")
        radius_units = arcpy.Parameter(
            displayName="Radius units", name="radius_units",
            datatype="GPString", parameterType="Required",
            direction="Input")
        radius_units.filter.type = "ValueList"
        radius_units.filter.list = hillshade.RADIUS_UNITS
        radius_units.value = "Meters"
        threshold = arcpy.Parameter(
            displayName="Habitat quality threshold (0-100)",
            name="threshold", datatype="GPDouble",
            parameterType="Required", direction="Input")
        breeding = arcpy.Parameter(
            displayName="Minimum breeding patch size (hectares)",
            name="breeding_ha", datatype="GPDouble",
            parameterType="Required", direction="Input")
        population = arcpy.Parameter(
            displayName="Minimum population patch size (hectares)",
            name="population_ha", datatype="GPDouble",
            parameterType="Required", direction="Input")
        out_fc = arcpy.Parameter(
            displayName="Output habitat patches",
            name="out_fc", datatype="DEFeatureClass",
            parameterType="Required", direction="Output")
        return [in_hsm, radius, radius_units, threshold, breeding,
                population, out_fc]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        inr, outf = P["in_hsm"], P["out_fc"]
        if inr.valueAsText and not inr.hasBeenValidated:
            if not outf.altered or outf.valueAsText == self._auto_out:
                try:
                    base = _legalize("Patches_" + os.path.splitext(
                        os.path.basename(inr.valueAsText))[0])
                    ws = arcpy.env.workspace or os.path.dirname(
                        arcpy.Describe(inr.valueAsText).catalogPath)
                    sug = _unique_name(base, ws)
                    outf.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        if P["radius"].value is not None and P["radius"].value <= 0:
            P["radius"].setErrorMessage(
                "The moving-window radius must be positive.")
        t = P["threshold"].value
        if t is not None and not (0 <= t <= 100):
            P["threshold"].setErrorMessage(
                "The threshold must be between 0 and 100 (the HSM "
                "suitability scale).")
        b = P["breeding_ha"].value
        p = P["population_ha"].value
        if b is not None and b <= 0:
            P["breeding_ha"].setErrorMessage(
                "The minimum breeding patch size must be positive.")
        if b is not None and p is not None and p < b:
            P["population_ha"].setErrorMessage(
                "The minimum population patch size cannot be smaller than "
                "the minimum breeding patch size ({:g} ha).".format(b))
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(land_facet_linkage)
            importlib.reload(hsm_tools)
            P = {p.name: p for p in parameters}
            in_path = (_resolve_raster_path(P["in_hsm"])
                       or P["in_hsm"].valueAsText)
            lyrx = hsm_tools.run_patch_map(
                in_hsm=in_path,
                out_fc=P["out_fc"].valueAsText,
                radius=P["radius"].value,
                radius_units=P["radius_units"].valueAsText,
                threshold=P["threshold"].value,
                breeding_ha=P["breeding_ha"].value,
                population_ha=P["population_ha"].value,
                messages=messages)
            if lyrx:
                try:
                    P["out_fc"].symbology = lyrx
                except Exception:
                    pass
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class ClipDataToAnalysisArea(object):
    """Batch-clip rasters and feature classes to the analysis area. See
    ``clip_tools.run_clip_data``."""

    def __init__(self):
        self.label = "Clip Data to Analysis Area"
        self.description = (
            "Clips any mix of rasters and feature classes to an analysis "
            "area polygon in one run -- drag layers in from the map, or "
            "browse and multi-select datasets from disk. The output format "
            "follows the workspace you pick: a folder gets shapefiles and "
            "GeoTIFFs, a geodatabase gets native feature classes and "
            "rasters. Optionally projects every output to a chosen "
            "coordinate system; when datums differ, the dialog suggests "
            "geographic transformations the same way the Project tool "
            "does, and accepts several at once because different inputs "
            "may need different datum paths (WGS 1984 sources and NAD "
            "1927 sources both headed to NAD 1983, say) -- each dataset "
            "uses the chosen transformation that fits its own datum. Map "
            "layer selections are honored: only the selected features are "
            "clipped, and a selection on the analysis area layer limits "
            "the clip boundary. Optionally adds the clipped layers to the "
            "map, each symbolized like its source layer when the input "
            "came from the map. Each dataset is clipped independently -- "
            "one failure warns and the batch continues. A modernized port "
            "of the CorridorDesigner Clip Analysis Layers tool by Dan "
            "Majka; this ArcGIS Pro version by Jeff Jenness and Dan "
            "Majka. Needs no Spatial Analyst.")
        self.category = "Corridor Designer Tools\\Corridor Designer"
        self.canRunInBackground = False

    def getParameterInfo(self):
        datasets = arcpy.Parameter(
            displayName="Datasets to clip (rasters and feature classes)",
            name="datasets",
            datatype=["GPRasterLayer", "GPFeatureLayer", "DERasterDataset",
                      "DEFeatureClass"],
            parameterType="Required", direction="Input", multiValue=True)
        area = arcpy.Parameter(
            displayName="Analysis area (polygon features)",
            name="area",
            datatype=["GPFeatureLayer", "DEFeatureClass"],
            parameterType="Required", direction="Input")
        try:
            area.filter.list = ["Polygon"]
        except Exception:
            pass
        workspace = arcpy.Parameter(
            displayName="Output workspace (folder = shapefiles + "
                        "GeoTIFFs; geodatabase = native datasets)",
            name="workspace", datatype="DEWorkspace",
            parameterType="Required", direction="Input")
        try:
            # Suggest the project's default geodatabase; freely editable.
            if arcpy.env.workspace:
                workspace.value = arcpy.env.workspace
        except Exception:
            pass
        prefix = arcpy.Parameter(
            displayName="Output name prefix (optional)",
            name="prefix", datatype="GPString",
            parameterType="Optional", direction="Input")
        suffix = arcpy.Parameter(
            displayName="Output name suffix (optional)",
            name="suffix", datatype="GPString",
            parameterType="Optional", direction="Input")
        # Default to _clip so outputs never shadow same-named originals in
        # the destination workspace (clearable if unwanted).
        suffix.value = "_clip"
        out_cs = arcpy.Parameter(
            displayName="Output coordinate system (optional)",
            name="out_cs", datatype="GPCoordinateSystem",
            parameterType="Optional", direction="Input")
        transformations = arcpy.Parameter(
            displayName="Geographic transformations (one per source "
                        "datum; suggested automatically)",
            name="transformations", datatype="GPString",
            parameterType="Optional", direction="Input", multiValue=True)
        transformations.filter.type = "ValueList"
        transformations.filter.list = []
        add_to_map = arcpy.Parameter(
            displayName="Add clipped layer(s) to map",
            name="add_to_map", datatype="GPBoolean",
            parameterType="Optional", direction="Input")
        add_to_map.value = True
        d_ws = arcpy.Parameter(
            displayName="Output workspace (derived)",
            name="derived_workspace", datatype="DEWorkspace",
            parameterType="Derived", direction="Output")
        d_out = arcpy.Parameter(
            displayName="Clipped datasets created (derived)",
            name="out_datasets", datatype="DEType",
            parameterType="Derived", direction="Output",
            multiValue=True)
        return [datasets, area, workspace, prefix, suffix, out_cs,
                transformations, add_to_map, d_ws, d_out]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        ds_p, cs_p, tr_p = (P["datasets"], P["out_cs"],
                            P["transformations"])
        if not cs_p.valueAsText or not ds_p.valueAsText:
            return
        # Recompute candidates only when the coordinate system or the
        # dataset list just changed (hasBeenValidated is False exactly on
        # that cycle); ListTransformations per datum is not free.
        if cs_p.hasBeenValidated and ds_p.hasBeenValidated:
            return
        try:
            target = arcpy.SpatialReference()
            target.loadFromString(cs_p.valueAsText)
        except Exception:
            return
        suggestions, options, seen = [], [], set()
        for v in (ds_p.values or []):
            try:
                # MultiValue values are GP wrappers Describe sometimes
                # rejects; their text (layer name / path) usually resolves
                # -- without this, that dataset's datum silently got no
                # suggestion (Jeff's first Pro run).
                try:
                    d = arcpy.Describe(v)
                except Exception:
                    d = arcpy.Describe(str(v))
                sr = d.spatialReference
                if sr is None or getattr(sr, "name", "Unknown") == "Unknown":
                    continue
                datum = sr.GCS.datumName
                if datum == target.GCS.datumName or datum in seen:
                    continue
                seen.add(datum)
                cands = arcpy.ListTransformations(
                    sr, target, getattr(d, "extent", None)) or []
                if cands:
                    # Esri returns them best-first for this extent: the
                    # first is the auto-suggestion for this datum pair.
                    suggestions.append(cands[0])
                for c in cands:
                    if c not in options:
                        options.append(c)
            except Exception:
                pass
        try:
            tr_p.filter.type = "ValueList"
            tr_p.filter.list = options
        except Exception:
            pass
        # Fill (or refresh) the suggestions when the target CS just
        # changed, or when the parameter is still empty -- a hand-edited
        # list survives dataset additions.
        # (not on the first pass of a script, model or preset run, whose
        # list was given deliberately; an empty list is still filled)
        if suggestions and ((not cs_p.hasBeenValidated
                             and not _given_on_first_pass(parameters, tr_p))
                            or not tr_p.valueAsText):
            try:
                tr_p.values = suggestions
            except Exception:
                pass
        return

    def updateMessages(self, parameters):
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(clip_tools)
            P = {p.name: p for p in parameters}
            out_cs = None
            if P["out_cs"].valueAsText:
                out_cs = arcpy.SpatialReference()
                out_cs.loadFromString(P["out_cs"].valueAsText)
            trans = [str(t) for t in (P["transformations"].values or [])
                     if t not in (None, "")]
            fcs, ras, details = clip_tools.run_clip_data(
                datasets=list(P["datasets"].values or []),
                area=P["area"].value or P["area"].valueAsText,
                workspace=P["workspace"].valueAsText,
                out_cs=out_cs,
                transformations=trans,
                prefix=(P["prefix"].valueAsText or ""),
                suffix=(P["suffix"].valueAsText or ""),
                messages=messages)
            # Map-adding is explicit (not derived-output auto-add) so the
            # checkbox genuinely controls it AND each output whose input
            # was a MAP LAYER can inherit that layer's symbology.
            if bool(P["add_to_map"].value):
                clip_tools.add_outputs_to_map(details, messages)
            P["derived_workspace"].value = P["workspace"].valueAsText
            created = [str(p) for p in list(fcs) + list(ras)]
            if created:
                P["out_datasets"].value = created
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class CumulativeSurface(object):
    """Cumulative Surface -- an integer raster counting how many input
    polygon layers or rasters occur on each cell. Port of the
    CorridorDesigner Evaluation Tools' Cumulative Surface Tool. See
    ``cumulative_surface.run_cumulative_surface``."""

    def __init__(self):
        self.label = "Cumulative Surface"
        self.description = (
            "Combines any mix of polygon layers and rasters into one "
            "integer raster whose cell value counts how many of those "
            "layers occur on that cell -- a way of estimating the relative "
            "importance (or the number of species served) of preserving "
            "that ground. Drag several layers in from the map at once, or "
            "browse and multi-select datasets from disk. Each layer counts "
            "at most once per cell no matter how many of its polygons "
            "overlap there; a raster counts where its value is neither "
            "NoData nor 0 (a corridor raster's background never counts). "
            "All raster inputs must share one coordinate system; polygon "
            "layers may be in any known coordinate system and are "
            "projected on the fly. The output uses the smallest input "
            "raster's cell size (or 1/1000 of the extent when all inputs "
            "are polygons), the union of every input's extent, and comes "
            "symbolized with the color-blind-friendly viridis ramp -- "
            "dark violet (fewest layers) through teal to bright yellow "
            "(most), 0 in white -- optionally 0 becomes NoData. A "
            "modernized port of the CorridorDesigner Evaluation Tools' "
            "Cumulative Surface Tool. Needs no Spatial Analyst.")
        self.category = "Corridor Designer Tools\\Corridor Designer"
        self.canRunInBackground = False
        self._ds_check = None

    def getParameterInfo(self):
        datasets = arcpy.Parameter(
            displayName="Layers to combine (polygon layers and rasters)",
            name="datasets",
            datatype=["GPFeatureLayer", "GPRasterLayer", "DEFeatureClass",
                      "DERasterDataset"],
            parameterType="Required", direction="Input", multiValue=True)
        # No geometry filter is POSSIBLE here: a composite datatype rejects
        # filter.list outright (pyt gotcha, confirmed on this 4-type combo
        # 2026-08-20), so a polyline cannot be stopped at drag-in time.
        # updateMessages posts the blocking red-X error instead.
        out_raster = arcpy.Parameter(
            displayName="Output cumulative surface raster",
            name="out_raster", datatype="DERasterDataset",
            parameterType="Required", direction="Output")
        # Replaced the old "Use only selected polygons" switch (Jeff,
        # 2026-09-14): Pro's own per-layer "Use the selected records"
        # toggles made it redundant, and selections are now always honored.
        per_feature = arcpy.Parameter(
            displayName="Treat each polygon as a separate layer (a cell "
                        "counts the polygons covering it)",
            name="per_feature", datatype="GPBoolean",
            parameterType="Optional", direction="Input")
        per_feature.value = False
        legend_label = arcpy.Parameter(
            displayName="Legend label (optional -- e.g. Species, for a "
                        "legend reading \"3 Species\")",
            name="legend_label", datatype="GPString",
            parameterType="Optional", direction="Input")
        zero_to_nodata = arcpy.Parameter(
            displayName="Exclude areas where no layers occur (0 becomes "
                        "NoData)",
            name="zero_to_nodata", datatype="GPBoolean",
            parameterType="Optional", direction="Input")
        zero_to_nodata.value = False
        cell_size = arcpy.Parameter(
            displayName="Cell size (optional -- default: the smallest "
                        "input raster's, or 1/1000 of the extent)",
            name="cell_size", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        return [datasets, out_raster, per_feature, legend_label,
                zero_to_nodata, cell_size]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        # Flag non-polygon feature inputs so Run stays blocked. This must
        # run EVERY cycle: messages are cleared each validation pass, so an
        # error posted only on the cycle where the list changed (an earlier
        # hasBeenValidated gate) silently vanished as soon as any OTHER
        # parameter changed -- and the tool ran with a polyline aboard
        # (Jeff's Roads layer, 2026-08-20). The Describe sweep is cached by
        # the parameter's text; instance state is not guaranteed to
        # persist, but a lost cache only means one recomputation.
        ds_p = P["datasets"]
        if ds_p.valueAsText:
            txt = ds_p.valueAsText
            cache = getattr(self, "_ds_check", None)
            if not cache or cache[0] != txt:
                bad = []
                for v in (ds_p.values or []):
                    try:
                        try:
                            d = arcpy.Describe(v)
                        except Exception:
                            d = arcpy.Describe(str(v))
                        shp = getattr(d, "shapeType", None)
                        if shp is not None and shp != "Polygon":
                            bad.append("{} ({})".format(
                                getattr(d, "name", str(v)), shp))
                    except Exception:
                        pass
                cache = (txt, bad)
                self._ds_check = cache
            if cache[1]:
                ds_p.setErrorMessage(
                    "Only POLYGON feature classes and rasters can be "
                    "combined; remove: {}.".format("; ".join(cache[1])))
        cs = P["cell_size"].value
        if cs is not None and cs <= 0:
            P["cell_size"].setErrorMessage(
                "The cell size must be positive (or left blank for the "
                "automatic rule).")
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(cumulative_surface)
            P = {p.name: p for p in parameters}
            out_path, lyrx = cumulative_surface.run_cumulative_surface(
                datasets=list(P["datasets"].values or []),
                out_raster=P["out_raster"].valueAsText,
                per_feature=bool(P["per_feature"].value),
                legend_label=P["legend_label"].valueAsText or "",
                zero_to_nodata=bool(P["zero_to_nodata"].value),
                cell_size=P["cell_size"].value,
                messages=messages)
            if lyrx:
                try:
                    P["out_raster"].symbology = lyrx
                except Exception as e:
                    messages.addWarningMessage(
                        "Could not set output symbology: {}".format(e))
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class VoronoiPolygons(object):
    """Voronoi (Thiessen) Polygons within Boundary. See
    ``voronoi_tools.run_voronoi``."""

    def __init__(self):
        self.label = "Voronoi (Thiessen) Polygons within Boundary"
        self.description = (
            "Builds Voronoi (Thiessen) polygons around a point feature "
            "class -- each cell is the region closer to its generating "
            "point than to any other -- optionally clipped to a boundary "
            "polygon such as a management or analysis area. Without a "
            "boundary, cells fill a rectangle covering the points' extent "
            "expanded 10% per axis (the Extent geoprocessing environment "
            "replaces that frame when set). Geographic inputs are "
            "tessellated exactly on the sphere (great-circle bisectors), "
            "with optional refinement to true ellipsoidal geodesics; "
            "projected inputs are tessellated planar in the output "
            "coordinate system. Chosen point attributes transfer to the "
            "cells, every cell carries a Point_FID link to its generating "
            "point, and a geodesic-hectares area field is optional. "
            "Selections are honored; multipoints are exploded; coincident "
            "points are dropped with a warning (first-in wins). Works at "
            "every license level.")
        self.category = "Geometric Tools"
        self.canRunInBackground = False
        self._auto_out = None

    def getParameterInfo(self):
        in_points = arcpy.Parameter(
            displayName="Input point features", name="in_points",
            datatype=["GPFeatureLayer", "DEFeatureClass"],
            parameterType="Required", direction="Input")
        try:
            in_points.filter.list = ["Point", "Multipoint"]
        except Exception:
            pass
        boundary = arcpy.Parameter(
            displayName="Boundary polygon (optional -- cells are clipped "
                        "to it)",
            name="boundary",
            datatype=["GPFeatureLayer", "DEFeatureClass"],
            parameterType="Optional", direction="Input")
        try:
            boundary.filter.list = ["Polygon"]
        except Exception:
            pass
        fields = arcpy.Parameter(
            displayName="Point attribute field(s) to transfer to the "
                        "polygons",
            name="fields", datatype="Field",
            parameterType="Optional", direction="Input", multiValue=True)
        fields.parameterDependencies = ["in_points"]
        try:
            fields.filter.list = ["Short", "Long", "Float", "Double",
                                  "Text", "Date", "GUID"]
        except Exception:
            pass
        out_fc = arcpy.Parameter(
            displayName="Output Voronoi polygon feature class",
            name="out_fc", datatype="DEFeatureClass",
            parameterType="Required", direction="Output")
        only_inside = arcpy.Parameter(
            displayName="Use only points inside the boundary",
            name="only_inside", datatype="GPBoolean",
            parameterType="Optional", direction="Input")
        only_inside.value = False
        refine = arcpy.Parameter(
            displayName="Ellipsoidal (geodesic) refinement of cell edges "
                        "(geographic coordinate systems only)",
            name="refine", datatype="GPBoolean",
            parameterType="Optional", direction="Input")
        refine.value = False
        add_area = arcpy.Parameter(
            displayName="Add a cell area field (Area_Ha, geodesic "
                        "hectares)",
            name="add_area", datatype="GPBoolean",
            parameterType="Optional", direction="Input")
        add_area.value = False
        return [in_points, boundary, fields, out_fc, only_inside, refine,
                add_area]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        inp, outp = P["in_points"], P["out_fc"]
        # suggest-once output name <points>_Voronoi (hasBeenValidated
        # pattern; a user-cleared or hand-edited name is left alone)
        if inp.valueAsText and not inp.hasBeenValidated:
            if not outp.altered or outp.valueAsText == self._auto_out:
                try:
                    src = arcpy.Describe(inp.value or
                                         inp.valueAsText).catalogPath
                    base = _legalize(os.path.splitext(
                        os.path.basename(src))[0] + "_Voronoi")
                    ws = arcpy.env.workspace or os.path.dirname(src)
                    sug = _unique_name(base, ws)
                    outp.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
        # the boundary-dependent and geographic-only options
        P["only_inside"].enabled = bool(P["boundary"].valueAsText)
        try:
            d = arcpy.Describe(P["in_points"].value
                               or P["in_points"].valueAsText)
            sr = arcpy.env.outputCoordinateSystem or d.spatialReference
            P["refine"].enabled = (sr is not None
                                   and sr.type == "Geographic")
        except Exception:
            pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        b = P["boundary"]
        if b.valueAsText:
            try:
                if arcpy.Describe(b.value
                                  or b.valueAsText).shapeType != "Polygon":
                    b.setErrorMessage(
                        "The boundary must be a POLYGON feature class.")
            except Exception:
                pass
        p = P["in_points"]
        if p.valueAsText:
            try:
                st = arcpy.Describe(p.value or p.valueAsText).shapeType
                if st not in ("Point", "Multipoint"):
                    p.setErrorMessage(
                        "The input must be a POINT (or multipoint) "
                        "feature class (this input is {}).".format(st))
            except Exception:
                pass
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(voronoi_tools)
            P = {p.name: p for p in parameters}
            fields = [str(f) for f in (P["fields"].values or [])
                      if f not in (None, "")]
            voronoi_tools.run_voronoi(
                in_points=P["in_points"].value
                    or P["in_points"].valueAsText,
                out_fc=P["out_fc"].valueAsText,
                boundary=P["boundary"].value or P["boundary"].valueAsText,
                fields=fields,
                only_inside=bool(P["only_inside"].value)
                    and bool(P["only_inside"].enabled),
                refine_ellipsoid=bool(P["refine"].value),
                add_area=bool(P["add_area"].value),
                messages=messages)
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class AdaptiveVoronoiPolygons(object):
    """Adaptive Voronoi Polygons -- Lloyd's algorithm / centroidal
    Voronoi tessellation inside a boundary. See
    ``adaptive_voronoi.run_adaptive_voronoi``."""

    def __init__(self):
        self.label = "Adaptive Voronoi Polygons"
        self.description = (
            "Subdivides a boundary polygon into compact, nearly "
            "equal-area Voronoi cells arranged in a honeycomb-like "
            "pattern (a centroidal Voronoi tessellation, built with "
            "Lloyd's algorithm): Voronoi polygons are generated around "
            "seed points, clipped to the boundary, each point moves to "
            "its clipped cell's centroid, and the process repeats until "
            "the cells settle, the iteration limit is reached, or the "
            "time limit expires. Seeds are the features of a point "
            "feature class or a chosen number of random points placed "
            "inside the boundary (with an optional random seed for "
            "reproducible runs). All points always participate; a point "
            "is lost only when its cell falls entirely outside the "
            "boundary. Geographic data is tessellated exactly on the "
            "sphere. Equal-area, compact partitions make ecological "
            "analysis and management units more defensible than narrow "
            "slices. Works at every license level.")
        self.category = "Geometric Tools"
        self.canRunInBackground = False
        self._auto_out = None

    def getParameterInfo(self):
        boundary = arcpy.Parameter(
            displayName="Boundary polygon (the area to subdivide)",
            name="boundary",
            datatype=["GPFeatureLayer", "DEFeatureClass"],
            parameterType="Required", direction="Input")
        try:
            boundary.filter.list = ["Polygon"]
        except Exception:
            pass
        in_points = arcpy.Parameter(
            displayName="Seed points (optional -- else random points "
                        "below)",
            name="in_points",
            datatype=["GPFeatureLayer", "DEFeatureClass"],
            parameterType="Optional", direction="Input")
        try:
            in_points.filter.list = ["Point", "Multipoint"]
        except Exception:
            pass
        n_random = arcpy.Parameter(
            displayName="Number of random seed points (used when no "
                        "seed feature class is given)",
            name="n_random", datatype="GPLong",
            parameterType="Optional", direction="Input")
        out_fc = arcpy.Parameter(
            displayName="Output adaptive Voronoi polygon feature class",
            name="out_fc", datatype="DEFeatureClass",
            parameterType="Required", direction="Output")
        iterations = arcpy.Parameter(
            displayName="Maximum iterations",
            name="iterations", datatype="GPLong",
            parameterType="Optional", direction="Input")
        iterations.value = 100
        time_limit = arcpy.Parameter(
            displayName="Time limit (minutes, optional)",
            name="time_limit_min", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        tolerance = arcpy.Parameter(
            displayName="Convergence tolerance (output CS linear units; "
                        "blank = automatic)",
            name="tolerance", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        out_points = arcpy.Parameter(
            displayName="Output final center points (optional)",
            name="out_points", datatype="DEFeatureClass",
            parameterType="Optional", direction="Output")
        random_seed = arcpy.Parameter(
            displayName="Random seed (optional -- reproducible random "
                        "points)",
            name="random_seed", datatype="GPLong",
            parameterType="Optional", direction="Input")
        return [boundary, in_points, n_random, out_fc, iterations,
                time_limit, tolerance, out_points, random_seed]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        b, outp = P["boundary"], P["out_fc"]
        if b.valueAsText and not b.hasBeenValidated:
            if not outp.altered or outp.valueAsText == self._auto_out:
                try:
                    src = arcpy.Describe(b.value or
                                         b.valueAsText).catalogPath
                    base = _legalize(os.path.splitext(
                        os.path.basename(src))[0] + "_AdaptiveVoronoi")
                    ws = arcpy.env.workspace or os.path.dirname(src)
                    sug = _unique_name(base, ws)
                    outp.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
        # random-count and random-seed only matter without seed points
        no_seeds = not P["in_points"].valueAsText
        P["n_random"].enabled = no_seeds
        P["random_seed"].enabled = no_seeds
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        if not P["in_points"].valueAsText and not P["n_random"].value:
            P["n_random"].setErrorMessage(
                "Give either a seed point feature class or a number of "
                "random seed points.")
        n = P["n_random"].value
        if n is not None and n < 2 and not P["in_points"].valueAsText:
            P["n_random"].setErrorMessage(
                "At least 2 random seed points are needed.")
        it = P["iterations"].value
        if it is not None and it < 1:
            P["iterations"].setErrorMessage(
                "At least 1 iteration is needed.")
        t = P["time_limit_min"].value
        if t is not None and t <= 0:
            P["time_limit_min"].setErrorMessage(
                "The time limit must be positive (or blank for none).")
        tol = P["tolerance"].value
        if tol is not None and tol <= 0:
            P["tolerance"].setErrorMessage(
                "The tolerance must be positive (or blank for the "
                "automatic value).")
        p = P["in_points"]
        if p.valueAsText:
            try:
                st = arcpy.Describe(p.value or p.valueAsText).shapeType
                if st not in ("Point", "Multipoint"):
                    p.setErrorMessage(
                        "The seeds must be a POINT feature class (this "
                        "input is {}).".format(st))
            except Exception:
                pass
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(voronoi_tools)
            importlib.reload(adaptive_voronoi)
            P = {p.name: p for p in parameters}
            adaptive_voronoi.run_adaptive_voronoi(
                boundary=P["boundary"].value or P["boundary"].valueAsText,
                out_fc=P["out_fc"].valueAsText,
                in_points=(P["in_points"].value
                           or P["in_points"].valueAsText),
                n_random=P["n_random"].value
                    if P["n_random"].enabled else None,
                iterations=P["iterations"].value or 100,
                time_limit_min=P["time_limit_min"].value,
                tolerance=P["tolerance"].value,
                out_points=P["out_points"].valueAsText,
                random_seed=(P["random_seed"].value
                             if P["random_seed"].enabled else None),
                messages=messages)
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class RepeatingShapes(object):
    """Repeating Shapes -- tessellations and sampling lattices. See
    ``repeating_shapes.run_repeating_shapes``."""

    # measure-name -> dialog parameter name (interlocked boxes)
    _MEASURE_PARAMS = ["area", "edge", "width", "height", "diameter",
                       "radius", "circumference", "spacing"]

    def __init__(self):
        self.label = "Repeating Shapes"
        self.description = (
            "Tessellates an area of interest with hexagons, squares, "
            "triangles or rectangles (brick courses with an adjustable "
            "offset), or lays out sampling points or circles in a square "
            "or triangular arrangement -- with a free orientation angle. "
            "Sizes are given in real units (hectares, feet, miles, ...) "
            "and converted to the output coordinate system "
            "automatically; typing any one measure fills the others "
            "(enter a square area of 4 square miles and the edge length "
            "becomes 2 miles). The area of interest is a polygon layer "
            "(selection honored, holes respected) or a plain extent. "
            "Shapes on the edge are kept whole when they intersect the "
            "area (the classic behavior), kept only when their center is "
            "inside, or clipped to the area. A modernized port of Jeff "
            "Jenness's classic Repeating Shapes extension, rebuilt on "
            "vectorized generation for speed. Works at every license "
            "level.")
        self.category = "Geometric Tools"
        self.canRunInBackground = False
        self._auto_out = None
        self._last = {}

    def getParameterInfo(self):
        shape_type = arcpy.Parameter(
            displayName="Shape and pattern", name="shape_type",
            datatype="GPString", parameterType="Required",
            direction="Input")
        shape_type.filter.type = "ValueList"
        shape_type.filter.list = repeating_shapes.SHAPE_TYPES
        shape_type.value = repeating_shapes.SHAPE_TYPES[0]
        boundary = arcpy.Parameter(
            displayName="Area of interest (optional -- polygons enclose "
                        "the area; lines or points keep the shapes that "
                        "touch them; else the extent below)",
            name="boundary",
            datatype=["GPFeatureLayer", "DEFeatureClass"],
            parameterType="Optional", direction="Input")
        try:
            boundary.filter.list = ["Polygon", "Polyline", "Point",
                                    "Multipoint"]
        except Exception:
            pass
        extent = arcpy.Parameter(
            displayName="Extent (used when no polygon is given; the "
                        "Extent environment overrides both)",
            name="extent", datatype="GPExtent",
            parameterType="Optional", direction="Input")
        area = arcpy.Parameter(
            displayName="Shape area (hexagon / square / triangle / "
                        "circle)",
            name="area", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        area_units = arcpy.Parameter(
            displayName="Area units",
            name="area_units", datatype="GPString",
            parameterType="Optional", direction="Input")
        area_units.filter.type = "ValueList"
        area_units.filter.list = repeating_shapes.AREA_UNITS
        area_units.value = "Hectares"
        linear_units = arcpy.Parameter(
            displayName="Units for all lengths, spacings and radii",
            name="linear_units", datatype="GPString",
            parameterType="Optional", direction="Input")
        linear_units.filter.type = "ValueList"
        linear_units.filter.list = repeating_shapes.LINEAR_UNITS
        linear_units.value = "Meters"
        edge = arcpy.Parameter(
            displayName="Edge length (hexagon / triangle / square edge)",
            name="edge", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        width = arcpy.Parameter(
            displayName="Width (hexagon width across flats, or "
                        "rectangle Edge 1)",
            name="width", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        height = arcpy.Parameter(
            displayName="Height (triangle height, or rectangle Edge 2)",
            name="height", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        diameter = arcpy.Parameter(
            displayName="Diameter (hexagon corner-to-corner, or circle "
                        "diameter)",
            name="diameter", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        radius = arcpy.Parameter(
            displayName="Circle radius",
            name="radius", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        circumference = arcpy.Parameter(
            displayName="Circle circumference",
            name="circumference", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        spacing = arcpy.Parameter(
            displayName="Spacing between point or circle centers",
            name="spacing", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        offset_pct = arcpy.Parameter(
            displayName="Brick offset, percent of Edge 1 (rectangles; "
                        "50 = running bond)",
            name="offset_pct", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        offset_pct.value = 50.0
        orientation = arcpy.Parameter(
            displayName="Orientation (degrees, counterclockwise)",
            name="orientation", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        orientation.value = 0.0
        edge_policy = arcpy.Parameter(
            displayName="Shapes at the area's edge",
            name="edge_policy", datatype="GPString",
            parameterType="Optional", direction="Input")
        edge_policy.filter.type = "ValueList"
        edge_policy.filter.list = repeating_shapes.EDGE_POLICIES
        edge_policy.value = repeating_shapes.EDGE_POLICIES[0]
        out_fc = arcpy.Parameter(
            displayName="Output feature class",
            name="out_fc", datatype="DEFeatureClass",
            parameterType="Required", direction="Output")
        return [shape_type, boundary, extent, area, area_units,
                linear_units, edge, width, height, diameter, radius,
                circumference, spacing, offset_pct, orientation,
                edge_policy, out_fc]

    def isLicensed(self):
        return True

    def _fill(self, P, name, value):
        """Write a derived value into a box and remember it, so the next
        cycle does not mistake our own write for a user edit."""
        txt = "{:g}".format(value)
        P[name].value = float(txt)
        self._last[name] = P[name].valueAsText

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        RS = repeating_shapes
        st = P["shape_type"].valueAsText or ""
        measures = RS.MEASURES_FOR.get(st, [])

        # enable exactly the measures this shape accepts
        for m in self._MEASURE_PARAMS:
            P[m].enabled = m in measures
        P["offset_pct"].enabled = st == RS.RECTANGLES
        P["area_units"].enabled = P["area"].enabled
        P["edge_policy"].enabled = st not in (RS.POINTS_SQ, RS.POINTS_TRI)

        au = P["area_units"].valueAsText or "Hectares"
        lu = P["linear_units"].valueAsText or "Meters"
        lin_m = RS._LIN_M.get(lu, 1.0)
        area_m2 = RS._AREA_M2.get(au, 1.0)
        a2l = area_m2 / (lin_m * lin_m)     # area units -> linear^2

        def changed(name):
            t = P[name].valueAsText
            return t not in (None, "") and t != self._last.get(name)

        # units coupling: picking an area unit snaps the linear unit
        driver = None
        if changed("area_units"):
            new_lu = RS.AREA_TO_LINEAR.get(P["area_units"].valueAsText)
            if new_lu:
                P["linear_units"].value = new_lu
                self._last["linear_units"] = new_lu
                lu = new_lu
                lin_m = RS._LIN_M[lu]
                a2l = RS._AREA_M2[P["area_units"].valueAsText] \
                    / (lin_m * lin_m)
            self._last["area_units"] = P["area_units"].valueAsText
            if P["area"].enabled and P["area"].value:
                driver = "area"
        elif changed("linear_units"):
            self._last["linear_units"] = P["linear_units"].valueAsText
            for m in measures:
                if m != "area" and P[m].value:
                    driver = m
                    break
            if driver is None and P["area"].enabled and P["area"].value:
                driver = "area"
        else:
            for m in measures:
                if P[m].enabled and changed(m):
                    driver = m
                    break

        # the original dialogs' fill-the-rest interlock
        if driver is not None and st != RS.RECTANGLES:
            try:
                v = float(P[driver].value)
                if v > 0:
                    v_lin = v * a2l if driver == "area" else v
                    derived = RS.derive_measures(st, driver, v_lin)
                    for m, dv in derived.items():
                        if m == driver or m not in measures \
                                or not P[m].enabled:
                            continue
                        if m == "area":
                            self._fill(P, m, dv / a2l)
                        else:
                            self._fill(P, m, dv)
                    self._last[driver] = P[driver].valueAsText
            except Exception:
                pass
        elif driver is not None:
            self._last[driver] = P[driver].valueAsText

        b, outp = P["boundary"], P["out_fc"]
        drv2 = b if b.valueAsText else P["shape_type"]
        if not drv2.hasBeenValidated:
            if not outp.altered or outp.valueAsText == self._auto_out:
                try:
                    stem = "RepeatingShapes"
                    ws = arcpy.env.workspace
                    if b.valueAsText:
                        src = arcpy.Describe(b.value
                                             or b.valueAsText).catalogPath
                        stem = os.path.splitext(
                            os.path.basename(src))[0] + "_Shapes"
                        ws = ws or os.path.dirname(src)
                    if ws:
                        sug = _unique_name(_legalize(stem), ws)
                        outp.value = sug
                        self._auto_out = sug
                except Exception:
                    pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        RS = repeating_shapes
        st = P["shape_type"].valueAsText or ""
        try:
            RS.resolve_size(
                st,
                area=P["area"].value if P["area"].enabled else None,
                edge=P["edge"].value if P["edge"].enabled else None,
                height=P["height"].value if P["height"].enabled else None,
                width=P["width"].value if P["width"].enabled else None,
                diameter=P["diameter"].value
                    if P["diameter"].enabled else None,
                radius=P["radius"].value if P["radius"].enabled else None,
                circumference=P["circumference"].value
                    if P["circumference"].enabled else None,
                spacing=P["spacing"].value
                    if P["spacing"].enabled else None,
                offset_pct=P["offset_pct"].value
                    if P["offset_pct"].enabled else 50.0)
        except ValueError as e:
            for m in RS.MEASURES_FOR.get(st, []) or ["edge"]:
                if P[m].enabled and not P[m].value:
                    P[m].setErrorMessage(str(e))
                    break
        except Exception:
            pass
        for m in self._MEASURE_PARAMS:
            v = P[m].value
            if v is not None and v <= 0:
                P[m].setErrorMessage("Must be positive.")
        off = P["offset_pct"].value
        if off is not None and not (0 <= off <= 100):
            P["offset_pct"].setErrorMessage(
                "The brick offset must be between 0 and 100 percent.")
        b = P["boundary"]
        if b.valueAsText:
            try:
                if arcpy.Describe(b.value
                                  or b.valueAsText).shapeType != "Polygon":
                    b.setErrorMessage(
                        "The area of interest must be a POLYGON feature "
                        "class.")
            except Exception:
                pass
        elif not P["extent"].valueAsText:
            P["extent"].setErrorMessage(
                "Give an area-of-interest polygon or an extent (or set "
                "the Extent environment).")
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(voronoi_tools)
            importlib.reload(repeating_shapes)
            P = {p.name: p for p in parameters}

            def val(name):
                return P[name].value if P[name].enabled else None

            repeating_shapes.run_repeating_shapes(
                shape_type=P["shape_type"].valueAsText,
                out_fc=P["out_fc"].valueAsText,
                boundary=P["boundary"].value or P["boundary"].valueAsText,
                extent=_extent_arg(P["extent"]),
                area=val("area"), edge=val("edge"), height=val("height"),
                width=val("width"), diameter=val("diameter"),
                radius=val("radius"),
                circumference=val("circumference"),
                spacing=val("spacing"),
                offset_pct=(P["offset_pct"].value
                            if P["offset_pct"].enabled else 50.0),
                area_units=P["area_units"].valueAsText or "Square Meters",
                linear_units=P["linear_units"].valueAsText or "Meters",
                orientation=P["orientation"].value or 0.0,
                edge_policy=(P["edge_policy"].valueAsText
                             or repeating_shapes.EDGE_POLICIES[0]),
                messages=messages)
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.

class RandomPointGenerator(object):
    """Random Point Generator -- uniform random points within polygons,
    along polylines, or within an integer raster's categories, with a
    stratified sampling design. See
    ``random_points.run_random_points``."""

    def __init__(self):
        self.label = "Random Point Generator"
        self.description = (
            "Generates uniform random points inside polygon features "
            "(selection honored, holes respected), along polyline "
            "features, within the data cells of an integer raster with "
            "an attribute table (NoData excluded), or in a plain "
            "extent -- a modernized port of Jeff Jenness's classic "
            "Random Point Generator extension. Stratified sampling "
            "replicates Esri's Create Spatial Sampling Locations "
            "model: strata are individual polygons/polylines, raster "
            "categories, contiguous raster regions, or groups sharing "
            "a strata ID value; counts are allocated equally, "
            "proportionally to stratum area or length, from a "
            "population field (equal or proportional), or by density "
            "(per acre/square mile/hectare/square kilometer, or per "
            "foot/mile/meter/kilometer of line). Optional hard "
            "constraints: a minimum separation between points, and a "
            "minimum separation from the area boundary (which Esri's "
            "Create Random Points does not offer). An optional seed "
            "makes runs reproducible; geographic data is handled with "
            "equal-area honesty. Works at every license level.")
        self.category = "Geometric Tools"
        self.canRunInBackground = False
        self._auto_out = None

    def getParameterInfo(self):
        RP = random_points
        boundary = arcpy.Parameter(
            displayName="Area of interest (polygons, polylines, or an "
                        "integer raster with an attribute table; "
                        "optional -- else the extent below)",
            name="boundary",
            datatype=["GPFeatureLayer", "DEFeatureClass",
                      "GPRasterLayer", "DERasterDataset"],
            parameterType="Optional", direction="Input")
        try:
            boundary.filter.list = ["Polygon", "Polyline"]
        except Exception:
            pass
        extent = arcpy.Parameter(
            displayName="Extent (used when no area of interest is "
                        "given; the Extent environment clips polygon "
                        "areas)",
            name="extent", datatype="GPExtent",
            parameterType="Optional", direction="Input")
        strata_method = arcpy.Parameter(
            displayName="Sampling method (how the strata are defined)",
            name="strata_method", datatype="GPString",
            parameterType="Required", direction="Input")
        strata_method.filter.type = "ValueList"
        strata_method.filter.list = RP.STRATA_POLYGON
        strata_method.value = RP.STRATA_POLYGON[0]
        strata_field = arcpy.Parameter(
            displayName="Strata ID field (integer or text; polygons, "
                        "polylines, or a raster attribute-table field)",
            name="strata_field", datatype="Field",
            parameterType="Optional", direction="Input")
        strata_field.parameterDependencies = ["boundary"]
        try:
            # OID included deliberately: a feature class whose only
            # integer field is the ObjectID would otherwise offer an
            # EMPTY list (equivalent to stratifying by individual
            # feature, but the choice should exist)
            strata_field.filter.list = ["Short", "Long", "BigInteger",
                                        "OID", "Text"]
        except Exception:
            pass
        alloc_method = arcpy.Parameter(
            displayName="Sample count allocation method",
            name="alloc_method", datatype="GPString",
            parameterType="Required", direction="Input")
        alloc_method.filter.type = "ValueList"
        alloc_method.filter.list = RP.ALLOC_UNSTRAT
        alloc_method.value = RP.ALLOC_UNSTRAT[0]
        n_points = arcpy.Parameter(
            displayName="Number of samples (the total, spread across "
                        "the strata)",
            name="n_points", datatype="GPLong",
            parameterType="Optional", direction="Input")
        n_per_stratum = arcpy.Parameter(
            displayName="Number of samples per stratum",
            name="n_per_stratum", datatype="GPLong",
            parameterType="Optional", direction="Input")
        population_field = arcpy.Parameter(
            displayName="Population field (non-negative; per feature, "
                        "or a raster attribute-table field)",
            name="population_field", datatype="Field",
            parameterType="Optional", direction="Input")
        population_field.parameterDependencies = ["boundary"]
        try:
            population_field.filter.list = ["Short", "Long", "Float",
                                            "Double"]
        except Exception:
            pass
        density = arcpy.Parameter(
            displayName="Density: points per unit (area unit; length "
                        "unit for polylines)",
            name="density", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        density_units = arcpy.Parameter(
            displayName="Density unit",
            name="density_units", datatype="GPString",
            parameterType="Optional", direction="Input")
        density_units.filter.type = "ValueList"
        density_units.filter.list = RP.DENSITY_UNITS
        density_units.value = "Hectare"
        min_spacing = arcpy.Parameter(
            displayName="Minimum distance between points (optional)",
            name="min_spacing", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        spacing_type = arcpy.Parameter(
            displayName="How the minimum distance is measured "
                        "(polylines only)",
            name="spacing_type", datatype="GPString",
            parameterType="Optional", direction="Input")
        spacing_type.filter.type = "ValueList"
        spacing_type.filter.list = RP.SPACING_TYPES
        spacing_type.value = RP.SPACING_TYPES[0]
        boundary_gap = arcpy.Parameter(
            displayName="Minimum distance from the area boundary "
                        "(optional; polylines: from each end along "
                        "the line; rasters: from NoData/edge cells)",
            name="boundary_gap", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        linear_units = arcpy.Parameter(
            displayName="Units for the two distances above",
            name="linear_units", datatype="GPString",
            parameterType="Optional", direction="Input")
        linear_units.filter.type = "ValueList"
        linear_units.filter.list = RP.LINEAR_UNITS
        linear_units.value = "Meters"
        random_seed = arcpy.Parameter(
            displayName="Random seed (optional -- same seed, same "
                        "points)",
            name="random_seed", datatype="GPLong",
            parameterType="Optional", direction="Input")
        max_attempts = arcpy.Parameter(
            displayName="Placement attempts per point before giving up "
                        "(used when a minimum spacing is set)",
            name="max_attempts", datatype="GPLong",
            parameterType="Optional", direction="Input",
            category="Advanced")
        max_attempts.value = 1000
        out_fc = arcpy.Parameter(
            displayName="Output point feature class",
            name="out_fc", datatype="DEFeatureClass",
            parameterType="Required", direction="Output")
        return [boundary, extent, strata_method, strata_field,
                alloc_method, n_points, n_per_stratum,
                population_field, density, density_units, min_spacing,
                spacing_type, boundary_gap, linear_units, random_seed,
                max_attempts, out_fc]

    def isLicensed(self):
        return True

    @staticmethod
    def _aoi_kind(b):
        """polygon / polyline / raster / None for the boundary param."""
        if not b.valueAsText:
            return None
        try:
            d = arcpy.Describe(b.value or b.valueAsText)
            dt = getattr(d, "dataType", "")
            if dt in ("RasterLayer", "RasterDataset", "RasterBand",
                      "MosaicLayer", "MosaicDataset"):
                return "raster"
            return {"Polygon": "polygon",
                    "Polyline": "polyline"}.get(
                        getattr(d, "shapeType", ""), None)
        except Exception:
            return None

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        RP = random_points
        kind = self._aoi_kind(P["boundary"])
        # strata choices are phrased per input kind; the current choice
        # carries across by canonical meaning
        slists = {"polygon": RP.STRATA_POLYGON,
                  "polyline": RP.STRATA_POLYLINE,
                  "raster": RP.STRATA_RASTER,
                  None: RP.STRATA_EXTENT}
        slist = slists.get(kind, RP.STRATA_POLYGON)
        sm = P["strata_method"]
        s_canon = RP.canon_strata(sm.valueAsText)
        try:
            if sm.filter.list != slist:
                sm.filter.list = slist
        except Exception:
            pass
        if sm.valueAsText not in slist:
            match = [x for x in slist
                     if RP.canon_strata(x) == s_canon]
            sm.value = match[0] if match else slist[0]
        strata = RP.canon_strata(sm.valueAsText) or RP.STRATA_NONE
        # allocation choices depend on stratified-or-not and kind
        if strata == RP.STRATA_NONE:
            alist = RP.ALLOC_UNSTRAT_LINE if kind == "polyline"                 else RP.ALLOC_UNSTRAT
        else:
            alist = RP.ALLOC_STRAT_LINE if kind == "polyline"                 else RP.ALLOC_STRAT
        am = P["alloc_method"]
        a_canon = RP.canon_alloc(am.valueAsText)
        try:
            if am.filter.list != alist:
                am.filter.list = alist
        except Exception:
            pass
        if am.valueAsText not in alist:
            match = [x for x in alist if RP.canon_alloc(x) == a_canon]
            if not match and a_canon in (RP.ALLOC_TOTAL,
                                         RP.ALLOC_PROP_AREA):
                # total <-> proportional-to-area are the same design
                match = [x for x in alist if RP.canon_alloc(x) in
                         (RP.ALLOC_TOTAL, RP.ALLOC_PROP_AREA)]
            am.value = match[0] if match else alist[0]
        alloc = RP.canon_alloc(am.valueAsText) or RP.ALLOC_TOTAL
        # density units: length units for polylines, area otherwise
        du = P["density_units"]
        ulist = RP.DENSITY_UNITS_LINE if kind == "polyline"             else RP.DENSITY_UNITS
        try:
            if du.filter.list != ulist:
                du.filter.list = ulist
        except Exception:
            pass
        if du.valueAsText not in ulist:
            du.value = "Meter" if kind == "polyline" else "Hectare"
        P["strata_field"].enabled = strata == RP.STRATA_IDFIELD
        P["n_points"].enabled = alloc in (RP.ALLOC_TOTAL,
                                          RP.ALLOC_PROP_AREA,
                                          RP.ALLOC_PROP_FIELD)
        P["n_per_stratum"].enabled = alloc == RP.ALLOC_EQUAL
        P["population_field"].enabled = alloc in (RP.ALLOC_EQUAL_FIELD,
                                                  RP.ALLOC_PROP_FIELD)
        P["density"].enabled = alloc == RP.ALLOC_DENSITY
        P["density_units"].enabled = alloc == RP.ALLOC_DENSITY
        P["max_attempts"].enabled = P["min_spacing"].value is not None
        P["spacing_type"].enabled = kind == "polyline" \
            and P["min_spacing"].value is not None
        # a DISABLED Field parameter is HIDDEN by Pro, yet its stale
        # value (a field from a previous input) still fails Pro's
        # built-in dependency validation -- "Fix the missing or
        # invalid parameters" with no visible culprit. Empty every
        # disabled field parameter unconditionally.
        for nm in ("strata_field", "population_field"):
            if not P[nm].enabled and P[nm].valueAsText:
                P[nm].value = None

        b, outp = P["boundary"], P["out_fc"]
        if b.valueAsText and not b.hasBeenValidated:
            if not outp.altered or outp.valueAsText == self._auto_out:
                try:
                    src = arcpy.Describe(b.value
                                         or b.valueAsText).catalogPath
                    base = _legalize(os.path.splitext(
                        os.path.basename(src))[0] + "_RandPts")
                    ws = arcpy.env.workspace or os.path.dirname(src)
                    sug = _unique_name(base, ws)
                    outp.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        RP = random_points
        strata = RP.canon_strata(P["strata_method"].valueAsText) \
            or RP.STRATA_NONE
        alloc = RP.canon_alloc(P["alloc_method"].valueAsText) \
            or RP.ALLOC_TOTAL
        kind = self._aoi_kind(P["boundary"])
        if strata != RP.STRATA_NONE and not P["boundary"].valueAsText:
            P["strata_method"].setErrorMessage(
                "Stratified sampling needs an area-of-interest input "
                "(an extent has no strata).")
        if strata == RP.STRATA_IDFIELD and P["strata_field"].enabled \
                and not P["strata_field"].valueAsText:
            P["strata_field"].setErrorMessage(
                "Give the strata ID field.")
        for nm, msg in (("n_points", "Give a number of samples "
                         "greater than zero."),
                        ("n_per_stratum", "Give a number of samples "
                         "per stratum greater than zero.")):
            if P[nm].enabled and P[nm].value is not None \
                    and int(P[nm].value) <= 0:
                P[nm].setErrorMessage(msg)
        if P["population_field"].enabled \
                and not P["population_field"].valueAsText:
            P["population_field"].setErrorMessage(
                "Give the population field.")
        if alloc == RP.ALLOC_DENSITY and P["density"].enabled \
                and P["density"].value is not None \
                and float(P["density"].value) <= 0:
            P["density"].setErrorMessage(
                "Give a density greater than zero.")
        for nm in ("min_spacing", "boundary_gap"):
            if P[nm].value is not None and float(P[nm].value) < 0:
                P[nm].setErrorMessage("Distances cannot be negative.")
        if P["max_attempts"].value is not None \
                and int(P["max_attempts"].value) < 1:
            P["max_attempts"].setErrorMessage(
                "Give at least 1 placement attempt per point.")
        b = P["boundary"]
        if b.valueAsText:
            if kind is None:
                b.setErrorMessage(
                    "The area of interest must be polygons, "
                    "polylines, or an integer raster with an "
                    "attribute table.")
            elif kind == "raster":
                try:
                    rp = arcpy.Describe(b.value
                                        or b.valueAsText).catalogPath
                    rr = arcpy.Raster(rp)
                    if not rr.isInteger:
                        b.setErrorMessage(
                            "The raster must be an INTEGER raster "
                            "(this one is floating-point).")
                    elif not rr.hasRAT:
                        b.setErrorMessage(
                            "The raster has no attribute table -- "
                            "run Build Raster Attribute Table on it "
                            "first.")
                except Exception:
                    pass
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(random_points)
            P = {p.name: p for p in parameters}
            random_points.run_random_points(
                out_fc=P["out_fc"].valueAsText,
                boundary=P["boundary"].value
                    or P["boundary"].valueAsText,
                extent=_extent_arg(P["extent"]),
                strata_method=P["strata_method"].valueAsText,
                strata_field=P["strata_field"].valueAsText,
                alloc_method=P["alloc_method"].valueAsText,
                n_points=P["n_points"].value,
                n_per_stratum=P["n_per_stratum"].value,
                population_field=P["population_field"].valueAsText,
                density=P["density"].value,
                density_units=P["density_units"].valueAsText
                    or "Hectare",
                min_spacing=P["min_spacing"].value,
                spacing_type=P["spacing_type"].valueAsText,
                boundary_gap=P["boundary_gap"].value,
                linear_units=P["linear_units"].valueAsText or "Meters",
                random_seed=P["random_seed"].value,
                max_attempts=P["max_attempts"].value or 1000,
                messages=messages)
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class RandomSampleArrayGenerator(object):
    """Random Sample Array Generator -- randomly placed ARRAYS of
    sampling points (grid / triangular / circular / along-the-line),
    following the Random Point Generator's sampling design. See
    ``random_arrays.run_random_arrays``."""

    def __init__(self):
        self.label = "Random Sample Array Generator"
        self.description = (
            "Generates randomly placed arrays of sampling points -- "
            "the standard field design of multiple sampling stations "
            "per plot -- inside polygon features, along polyline "
            "features, or within the data cells of an integer raster "
            "with an attribute table. Each array is built around a "
            "randomly placed focal location using the Random Point "
            "Generator's stratified sampling design; counts, the "
            "minimum distance between arrays, and the minimum "
            "distance from the boundary all refer to the arrays "
            "(their footprints -- nearest points, not centers). Array "
            "shapes: a grid of rows and columns, a triangular "
            "lattice filling a circle, a circle of evenly spaced "
            "points (optionally including the center), or a "
            "one-dimensional array along a polyline. Arrays can be "
            "required to fit entirely inside the area (rejected "
            "placements are redrawn) or allowed to extend beyond it "
            "-- the full array is generated either way. An optional "
            "seed makes runs reproducible. Works at every license "
            "level.")
        self.category = "Geometric Tools"
        self.canRunInBackground = False
        self._auto_out = None

    def getParameterInfo(self):
        RA = random_arrays
        boundary = arcpy.Parameter(
            displayName="Area of interest (polygons, polylines, or an "
                        "integer raster with an attribute table; "
                        "optional -- else the extent below)",
            name="boundary",
            datatype=["GPFeatureLayer", "DEFeatureClass",
                      "GPRasterLayer", "DERasterDataset"],
            parameterType="Optional", direction="Input")
        try:
            boundary.filter.list = ["Polygon", "Polyline"]
        except Exception:
            pass
        extent = arcpy.Parameter(
            displayName="Extent (used when no area of interest is "
                        "given; the Extent environment clips polygon "
                        "areas)",
            name="extent", datatype="GPExtent",
            parameterType="Optional", direction="Input")
        strata_method = arcpy.Parameter(
            displayName="Sampling method (how the strata are defined)",
            name="strata_method", datatype="GPString",
            parameterType="Required", direction="Input")
        strata_method.filter.type = "ValueList"
        strata_method.filter.list = RA.STRATA_POLYGON
        strata_method.value = RA.STRATA_POLYGON[0]
        strata_field = arcpy.Parameter(
            displayName="Strata ID field (integer or text; polygons, "
                        "polylines, or a raster attribute-table field)",
            name="strata_field", datatype="Field",
            parameterType="Optional", direction="Input")
        strata_field.parameterDependencies = ["boundary"]
        try:
            strata_field.filter.list = ["Short", "Long", "BigInteger",
                                        "OID", "Text"]
        except Exception:
            pass
        alloc_method = arcpy.Parameter(
            displayName="Sample count allocation method (counts are "
                        "ARRAYS, not points)",
            name="alloc_method", datatype="GPString",
            parameterType="Required", direction="Input")
        alloc_method.filter.type = "ValueList"
        alloc_method.filter.list = RA.ALLOC_UNSTRAT
        alloc_method.value = RA.ALLOC_UNSTRAT[0]
        n_arrays = arcpy.Parameter(
            displayName="Number of sample arrays (the total, spread "
                        "across the strata)",
            name="n_arrays", datatype="GPLong",
            parameterType="Optional", direction="Input")
        n_per_stratum = arcpy.Parameter(
            displayName="Number of sample arrays per stratum",
            name="n_per_stratum", datatype="GPLong",
            parameterType="Optional", direction="Input")
        population_field = arcpy.Parameter(
            displayName="Population field (non-negative; per feature, "
                        "or a raster attribute-table field)",
            name="population_field", datatype="Field",
            parameterType="Optional", direction="Input")
        population_field.parameterDependencies = ["boundary"]
        try:
            population_field.filter.list = ["Short", "Long", "Float",
                                            "Double"]
        except Exception:
            pass
        density = arcpy.Parameter(
            displayName="Density: arrays per unit (area unit; length "
                        "unit for polylines)",
            name="density", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        density_units = arcpy.Parameter(
            displayName="Density unit",
            name="density_units", datatype="GPString",
            parameterType="Optional", direction="Input")
        density_units.filter.type = "ValueList"
        density_units.filter.list = RA.DENSITY_UNITS
        density_units.value = "Hectare"
        array_shape = arcpy.Parameter(
            displayName="Array shape",
            name="array_shape", datatype="GPString",
            parameterType="Required", direction="Input")
        array_shape.filter.type = "ValueList"
        array_shape.filter.list = RA.SHAPES_AREA
        array_shape.value = RA.SHAPES_AREA[0]
        n_rows = arcpy.Parameter(
            displayName="Number of rows (grid)",
            name="n_rows", datatype="GPLong",
            parameterType="Optional", direction="Input")
        n_cols = arcpy.Parameter(
            displayName="Number of columns (grid)",
            name="n_cols", datatype="GPLong",
            parameterType="Optional", direction="Input")
        array_points = arcpy.Parameter(
            displayName="Number of points in each array",
            name="array_points", datatype="GPLong",
            parameterType="Optional", direction="Input")
        point_spacing = arcpy.Parameter(
            displayName="Spacing between points in the array",
            name="point_spacing", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        radius = arcpy.Parameter(
            displayName="Circle radius (points sit on this circle "
                        "around the focal point)",
            name="radius", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        orientation_mode = arcpy.Parameter(
            displayName="Array orientation (grid and triangular)",
            name="orientation_mode", datatype="GPString",
            parameterType="Optional", direction="Input")
        orientation_mode.filter.type = "ValueList"
        orientation_mode.filter.list = RA.ORIENT_MODES_AREA
        orientation_mode.value = RA.ORIENT_MODES_AREA[0]
        orientation_angle = arcpy.Parameter(
            displayName="Orientation angle (degrees clockwise from "
                        "north; at 0 a grid's columns run "
                        "north-south)",
            name="orientation_angle", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        orientation_angle.value = 0.0
        randomize_start = arcpy.Parameter(
            displayName="Random starting angle for the first point on "
                        "the circle (otherwise it lies due north of "
                        "the center)",
            name="randomize_start", datatype="GPBoolean",
            parameterType="Optional", direction="Input")
        randomize_start.value = True
        include_center = arcpy.Parameter(
            displayName="Include the center point as a sample point "
                        "(it counts toward the number of points)",
            name="include_center", datatype="GPBoolean",
            parameterType="Optional", direction="Input")
        include_center.value = False
        randomize_ids = arcpy.Parameter(
            displayName="Randomize the point numbering within each "
                        "array (each array's Point_ID values become "
                        "a random permutation of 1..n, e.g. for use "
                        "as a randomized treatment ID)",
            name="randomize_ids", datatype="GPBoolean",
            parameterType="Optional", direction="Input")
        randomize_ids.value = False
        must_fit = arcpy.Parameter(
            displayName="Entire array must fit inside the area of "
                        "interest (uncheck to let arrays extend "
                        "beyond it; the full array is generated "
                        "either way)",
            name="must_fit", datatype="GPBoolean",
            parameterType="Optional", direction="Input")
        must_fit.value = True
        min_spacing = arcpy.Parameter(
            displayName="Minimum distance between arrays (between "
                        "their nearest points, not centers; optional)",
            name="min_spacing", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        spacing_type = arcpy.Parameter(
            displayName="How the minimum distance is measured "
                        "(polylines only)",
            name="spacing_type", datatype="GPString",
            parameterType="Optional", direction="Input")
        spacing_type.filter.type = "ValueList"
        spacing_type.filter.list = RA.SPACING_TYPES
        spacing_type.value = RA.SPACING_TYPES[0]
        boundary_gap = arcpy.Parameter(
            displayName="Minimum distance between the arrays and the "
                        "area boundary (applies to every array point; "
                        "optional, and only when the array must fit)",
            name="boundary_gap", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        linear_units = arcpy.Parameter(
            displayName="Units for the distances above (point "
                        "spacing, radius, and the two minimum "
                        "distances)",
            name="linear_units", datatype="GPString",
            parameterType="Optional", direction="Input")
        linear_units.filter.type = "ValueList"
        linear_units.filter.list = RA.LINEAR_UNITS
        linear_units.value = "Meters"
        random_seed = arcpy.Parameter(
            displayName="Random seed (optional -- same seed, same "
                        "arrays)",
            name="random_seed", datatype="GPLong",
            parameterType="Optional", direction="Input")
        max_attempts = arcpy.Parameter(
            displayName="Placement attempts per array before giving "
                        "up (containment rejections and spacing "
                        "conflicts both consume attempts)",
            name="max_attempts", datatype="GPLong",
            parameterType="Optional", direction="Input",
            category="Advanced")
        max_attempts.value = 1000
        out_fc = arcpy.Parameter(
            displayName="Output point feature class",
            name="out_fc", datatype="DEFeatureClass",
            parameterType="Required", direction="Output")
        return [boundary, extent, strata_method, strata_field,
                alloc_method, n_arrays, n_per_stratum,
                population_field, density, density_units, array_shape,
                n_rows, n_cols, array_points, point_spacing, radius,
                orientation_mode, orientation_angle, randomize_start,
                include_center, randomize_ids, must_fit, min_spacing,
                spacing_type, boundary_gap, linear_units, random_seed,
                max_attempts, out_fc]

    def isLicensed(self):
        return True

    @staticmethod
    def _aoi_kind(b):
        """polygon / polyline / raster / None for the boundary param."""
        if not b.valueAsText:
            return None
        try:
            d = arcpy.Describe(b.value or b.valueAsText)
            dt = getattr(d, "dataType", "")
            if dt in ("RasterLayer", "RasterDataset", "RasterBand",
                      "MosaicLayer", "MosaicDataset"):
                return "raster"
            return {"Polygon": "polygon",
                    "Polyline": "polyline"}.get(
                        getattr(d, "shapeType", ""), None)
        except Exception:
            return None

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        RA = random_arrays
        kind = self._aoi_kind(P["boundary"])
        slists = {"polygon": RA.STRATA_POLYGON,
                  "polyline": RA.STRATA_POLYLINE,
                  "raster": RA.STRATA_RASTER,
                  None: RA.STRATA_EXTENT}
        slist = slists.get(kind, RA.STRATA_POLYGON)
        sm = P["strata_method"]
        s_canon = RA.canon_strata(sm.valueAsText)
        try:
            if sm.filter.list != slist:
                sm.filter.list = slist
        except Exception:
            pass
        if sm.valueAsText not in slist:
            match = [x for x in slist
                     if RA.canon_strata(x) == s_canon]
            sm.value = match[0] if match else slist[0]
        strata = RA.canon_strata(sm.valueAsText) \
            or random_points.STRATA_NONE
        RP = random_points
        if strata == RP.STRATA_NONE:
            alist = RA.ALLOC_UNSTRAT_LINE if kind == "polyline" \
                else RA.ALLOC_UNSTRAT
        else:
            alist = RA.ALLOC_STRAT_LINE if kind == "polyline" \
                else RA.ALLOC_STRAT
        am = P["alloc_method"]
        a_canon = RA.canon_alloc(am.valueAsText)
        try:
            if am.filter.list != alist:
                am.filter.list = alist
        except Exception:
            pass
        if am.valueAsText not in alist:
            match = [x for x in alist if RA.canon_alloc(x) == a_canon]
            if not match and a_canon in (RP.ALLOC_TOTAL,
                                         RP.ALLOC_PROP_AREA):
                match = [x for x in alist if RA.canon_alloc(x) in
                         (RP.ALLOC_TOTAL, RP.ALLOC_PROP_AREA)]
            am.value = match[0] if match else alist[0]
        alloc = RA.canon_alloc(am.valueAsText) or RP.ALLOC_TOTAL
        du = P["density_units"]
        ulist = RA.DENSITY_UNITS_LINE if kind == "polyline" \
            else RA.DENSITY_UNITS
        try:
            if du.filter.list != ulist:
                du.filter.list = ulist
        except Exception:
            pass
        if du.valueAsText not in ulist:
            du.value = "Meter" if kind == "polyline" else "Hectare"
        # array shape: polylines add the one-dimensional array
        shlist = RA.SHAPES_LINE if kind == "polyline" \
            else RA.SHAPES_AREA
        shp_p = P["array_shape"]
        sh_canon = RA.canon_shape(shp_p.valueAsText)
        try:
            if shp_p.filter.list != shlist:
                shp_p.filter.list = shlist
        except Exception:
            pass
        if shp_p.valueAsText not in shlist:
            match = [x for x in shlist
                     if RA.canon_shape(x) == sh_canon]
            shp_p.value = match[0] if match else shlist[0]
        shape = RA.canon_shape(shp_p.valueAsText) or RA.SHAPE_GRID
        # orientation: polylines add align-to-line
        olist = RA.ORIENT_MODES if kind == "polyline" \
            else RA.ORIENT_MODES_AREA
        om = P["orientation_mode"]
        o_canon = RA.canon_orient(om.valueAsText)
        try:
            if om.filter.list != olist:
                om.filter.list = olist
        except Exception:
            pass
        if om.valueAsText not in olist:
            match = [x for x in olist
                     if RA.canon_orient(x) == o_canon]
            om.value = match[0] if match else olist[0]
        orient = RA.canon_orient(om.valueAsText) or RA.ORIENT_FIXED

        P["strata_field"].enabled = strata == RP.STRATA_IDFIELD
        P["n_arrays"].enabled = alloc in (RP.ALLOC_TOTAL,
                                          RP.ALLOC_PROP_AREA,
                                          RP.ALLOC_PROP_FIELD)
        P["n_per_stratum"].enabled = alloc == RP.ALLOC_EQUAL
        P["population_field"].enabled = alloc in (
            RP.ALLOC_EQUAL_FIELD, RP.ALLOC_PROP_FIELD)
        P["density"].enabled = alloc == RP.ALLOC_DENSITY
        P["density_units"].enabled = alloc == RP.ALLOC_DENSITY
        P["n_rows"].enabled = shape == RA.SHAPE_GRID
        P["n_cols"].enabled = shape == RA.SHAPE_GRID
        P["array_points"].enabled = shape != RA.SHAPE_GRID
        P["point_spacing"].enabled = shape != RA.SHAPE_CIRCLE
        P["radius"].enabled = shape == RA.SHAPE_CIRCLE
        P["orientation_mode"].enabled = shape in (RA.SHAPE_GRID,
                                                  RA.SHAPE_TRI)
        P["orientation_angle"].enabled = \
            P["orientation_mode"].enabled and orient == RA.ORIENT_FIXED
        P["randomize_start"].enabled = shape == RA.SHAPE_CIRCLE
        P["include_center"].enabled = shape == RA.SHAPE_CIRCLE
        must_fit = P["must_fit"].value
        must_fit = True if must_fit is None else bool(must_fit)
        P["boundary_gap"].enabled = must_fit
        P["spacing_type"].enabled = kind == "polyline" \
            and P["min_spacing"].value is not None
        # always offered: containment rejections (must fit) and
        # spacing conflicts both consume attempts, and hiding the
        # budget helps no one
        P["max_attempts"].enabled = True
        # disabled Field params are hidden yet stale values still fail
        # dependency validation -- empty them unconditionally
        for nm in ("strata_field", "population_field"):
            if not P[nm].enabled and P[nm].valueAsText:
                P[nm].value = None

        b, outp = P["boundary"], P["out_fc"]
        if b.valueAsText and not b.hasBeenValidated:
            if not outp.altered or outp.valueAsText == self._auto_out:
                try:
                    src = arcpy.Describe(b.value
                                         or b.valueAsText).catalogPath
                    base = _legalize(os.path.splitext(
                        os.path.basename(src))[0] + "_Arrays")
                    ws = arcpy.env.workspace or os.path.dirname(src)
                    sug = _unique_name(base, ws)
                    outp.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        RA = random_arrays
        RP = random_points
        strata = RA.canon_strata(P["strata_method"].valueAsText) \
            or RP.STRATA_NONE
        alloc = RA.canon_alloc(P["alloc_method"].valueAsText) \
            or RP.ALLOC_TOTAL
        shape = RA.canon_shape(P["array_shape"].valueAsText) \
            or RA.SHAPE_GRID
        kind = self._aoi_kind(P["boundary"])
        if strata != RP.STRATA_NONE and not P["boundary"].valueAsText:
            P["strata_method"].setErrorMessage(
                "Stratified sampling needs an area-of-interest input "
                "(an extent has no strata).")
        if strata == RP.STRATA_IDFIELD and P["strata_field"].enabled \
                and not P["strata_field"].valueAsText:
            P["strata_field"].setErrorMessage(
                "Give the strata ID field.")
        for nm, msg in (("n_arrays", "Give a number of arrays "
                         "greater than zero."),
                        ("n_per_stratum", "Give a number of arrays "
                         "per stratum greater than zero.")):
            if P[nm].enabled and P[nm].value is not None \
                    and int(P[nm].value) <= 0:
                P[nm].setErrorMessage(msg)
        if P["population_field"].enabled \
                and not P["population_field"].valueAsText:
            P["population_field"].setErrorMessage(
                "Give the population field.")
        if alloc == RP.ALLOC_DENSITY and P["density"].enabled \
                and P["density"].value is not None \
                and float(P["density"].value) <= 0:
            P["density"].setErrorMessage(
                "Give a density greater than zero.")
        if shape == RA.SHAPE_GRID:
            for nm in ("n_rows", "n_cols"):
                if P[nm].value is not None and int(P[nm].value) < 1:
                    P[nm].setErrorMessage("Give at least 1.")
        else:
            n = P["array_points"].value
            if n is not None and int(n) < 1:
                P["array_points"].setErrorMessage(
                    "Give at least one point per array.")
            if shape == RA.SHAPE_CIRCLE and n is not None \
                    and P["include_center"].value \
                    and int(n) < 2:
                P["array_points"].setErrorMessage(
                    "With the center point included, a circular "
                    "array needs at least 2 points (the center plus "
                    "one on the circle).")
        if P["point_spacing"].enabled \
                and P["point_spacing"].value is not None \
                and float(P["point_spacing"].value) <= 0:
            P["point_spacing"].setErrorMessage(
                "Give a point spacing greater than zero.")
        if P["radius"].enabled and P["radius"].value is not None \
                and float(P["radius"].value) <= 0:
            P["radius"].setErrorMessage(
                "Give a radius greater than zero.")
        for nm in ("min_spacing", "boundary_gap"):
            if P[nm].value is not None and float(P[nm].value) < 0:
                P[nm].setErrorMessage("Distances cannot be negative.")
        if P["max_attempts"].value is not None \
                and int(P["max_attempts"].value) < 1:
            P["max_attempts"].setErrorMessage(
                "Give at least 1 placement attempt per array.")
        if shape == RA.SHAPE_LINE and kind not in (None, "polyline"):
            P["array_shape"].setErrorMessage(
                "The along-the-polyline array needs a polyline area "
                "of interest.")
        b = P["boundary"]
        if b.valueAsText:
            if kind is None:
                b.setErrorMessage(
                    "The area of interest must be polygons, "
                    "polylines, or an integer raster with an "
                    "attribute table.")
            elif kind == "raster":
                try:
                    rp = arcpy.Describe(b.value
                                        or b.valueAsText).catalogPath
                    rr = arcpy.Raster(rp)
                    if not rr.isInteger:
                        b.setErrorMessage(
                            "The raster must be an INTEGER raster "
                            "(this one is floating-point).")
                    elif not rr.hasRAT:
                        b.setErrorMessage(
                            "The raster has no attribute table -- "
                            "run Build Raster Attribute Table on it "
                            "first.")
                except Exception:
                    pass
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(random_points)
            importlib.reload(random_arrays)
            P = {p.name: p for p in parameters}
            random_arrays.run_random_arrays(
                out_fc=P["out_fc"].valueAsText,
                boundary=P["boundary"].value
                    or P["boundary"].valueAsText,
                extent=_extent_arg(P["extent"]),
                strata_method=P["strata_method"].valueAsText,
                strata_field=P["strata_field"].valueAsText,
                alloc_method=P["alloc_method"].valueAsText,
                n_arrays=P["n_arrays"].value,
                n_per_stratum=P["n_per_stratum"].value,
                population_field=P["population_field"].valueAsText,
                density=P["density"].value,
                density_units=P["density_units"].valueAsText
                    or "Hectare",
                array_shape=P["array_shape"].valueAsText,
                n_rows=P["n_rows"].value,
                n_cols=P["n_cols"].value,
                array_points=P["array_points"].value,
                point_spacing=P["point_spacing"].value,
                radius=P["radius"].value,
                orientation_mode=P["orientation_mode"].valueAsText,
                orientation_angle=P["orientation_angle"].value,
                randomize_start=P["randomize_start"].value,
                include_center=P["include_center"].value,
                randomize_ids=P["randomize_ids"].value,
                must_fit=P["must_fit"].value,
                min_spacing=P["min_spacing"].value,
                spacing_type=P["spacing_type"].valueAsText,
                boundary_gap=P["boundary_gap"].value,
                linear_units=P["linear_units"].valueAsText or "Meters",
                random_seed=P["random_seed"].value,
                max_attempts=P["max_attempts"].value or 1000,
                messages=messages)
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class CenterlineAndWidth(object):
    """Centerline and Width -- polygon medial-axis centerlines with
    width attributes. See ``centerline_width.run_centerline``."""

    def __init__(self):
        self.label = "Centerline and Width"
        self.description = (
            "Collapses polygons -- rivers, canals, corridors, valley "
            "bottoms -- to their centerlines, carrying the local "
            "polygon width along every result. The centerline is the "
            "polygon's medial axis (the same construction as the "
            "Bottleneck Analysis tool): output either the main "
            "centerline (the skeleton's longest path) or the full "
            "branched skeleton with tributary branches, short "
            "boundary-noise spurs pruned by a minimum branch length. "
            "Every line carries minimum, mean and maximum width in "
            "meters; optional station points carry the exact width at "
            "evenly spaced stations (the width profile), and optional "
            "segments carry width statistics per piece for "
            "graduated-color width mapping. Holes are handled "
            "natively (the skeleton routes around islands), any "
            "attribute fields transfer from the source polygons, and "
            "line ends can extend to the polygon boundary. A "
            "license-free replacement for Esri's Polygon To "
            "Centerline, which requires the Production Mapping "
            "extension. Works at every license level.")
        self.category = "Geometric Tools"
        self.canRunInBackground = False
        self._auto_out = None

    def getParameterInfo(self):
        CW = centerline_width
        in_features = arcpy.Parameter(
            displayName="Input polygons (selection honored)",
            name="in_features",
            datatype=["GPFeatureLayer", "DEFeatureClass"],
            parameterType="Required", direction="Input")
        try:
            in_features.filter.list = ["Polygon"]
        except Exception:
            pass
        mode = arcpy.Parameter(
            displayName="Centerline to build",
            name="mode", datatype="GPString",
            parameterType="Required", direction="Input")
        mode.filter.type = "ValueList"
        mode.filter.list = CW.MODES
        mode.value = CW.MODES[0]
        transfer_fields = arcpy.Parameter(
            displayName="Attribute fields to transfer to every output",
            name="transfer_fields", datatype="Field",
            parameterType="Optional", direction="Input",
            multiValue=True)
        transfer_fields.parameterDependencies = ["in_features"]
        try:
            # no OID (Src_FID already carries the Object ID) and no
            # geometry; Shape_Length/Shape_Area are Doubles and stay
            # offered (they transfer as Src_* with source values)
            transfer_fields.filter.list = [
                "Short", "Long", "BigInteger", "Float", "Double",
                "Text", "Date", "GUID"]
        except Exception:
            pass
        min_branch = arcpy.Parameter(
            displayName="Minimum branch length (skeleton mode: "
                        "shorter side spurs are pruned; blank = "
                        "automatic)",
            name="min_branch", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        extend_ends = arcpy.Parameter(
            displayName="Extend the line ends to the polygon boundary",
            name="extend_ends", datatype="GPBoolean",
            parameterType="Optional", direction="Input")
        extend_ends.value = True
        smoothing = arcpy.Parameter(
            displayName="Smoothing distance (blank = automatic light "
                        "smoothing; 0 = none)",
            name="smoothing", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        station_spacing = arcpy.Parameter(
            displayName="Station spacing for the point and segment "
                        "outputs (blank = 100 stations along the "
                        "main centerline; branches share that "
                        "spacing)",
            name="station_spacing", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        linear_units = arcpy.Parameter(
            displayName="Units for the distances above",
            name="linear_units", datatype="GPString",
            parameterType="Optional", direction="Input")
        linear_units.filter.type = "ValueList"
        linear_units.filter.list = CW.LINEAR_UNITS
        linear_units.value = "Meters"
        out_lines = arcpy.Parameter(
            displayName="Output centerline feature class",
            name="out_lines", datatype="DEFeatureClass",
            parameterType="Required", direction="Output")
        out_points = arcpy.Parameter(
            displayName="Output width station points (optional)",
            name="out_points", datatype="DEFeatureClass",
            parameterType="Optional", direction="Output")
        out_segments = arcpy.Parameter(
            displayName="Output width segments (optional)",
            name="out_segments", datatype="DEFeatureClass",
            parameterType="Optional", direction="Output")
        boundary_step = arcpy.Parameter(
            displayName="Detail: boundary sampling distance (blank = "
                        "automatic; smaller = finer centerline, "
                        "slower)",
            name="boundary_step", datatype="GPDouble",
            parameterType="Optional", direction="Input",
            category="Advanced")
        return [in_features, mode, transfer_fields, min_branch,
                extend_ends, smoothing, station_spacing, linear_units,
                out_lines, out_points, out_segments, boundary_step]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        CW = centerline_width
        mode = CW.canon_mode(P["mode"].valueAsText) or CW.MODE_TRUNK
        P["min_branch"].enabled = mode == CW.MODE_SKELETON
        P["station_spacing"].enabled = \
            bool(P["out_points"].valueAsText) \
            or bool(P["out_segments"].valueAsText)

        b, outp = P["in_features"], P["out_lines"]
        if b.valueAsText and not b.hasBeenValidated:
            if not outp.altered or outp.valueAsText == self._auto_out:
                try:
                    src = arcpy.Describe(b.value
                                         or b.valueAsText).catalogPath
                    base = _legalize(os.path.splitext(
                        os.path.basename(src))[0] + "_Centerline")
                    ws = arcpy.env.workspace or os.path.dirname(src)
                    sug = _unique_name(base, ws)
                    outp.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        for nm in ("min_branch", "smoothing", "station_spacing",
                   "boundary_step"):
            if P[nm].value is not None and float(P[nm].value) < 0:
                P[nm].setErrorMessage("Distances cannot be negative.")
        if P["station_spacing"].value is not None \
                and float(P["station_spacing"].value) == 0:
            P["station_spacing"].setErrorMessage(
                "Give a spacing greater than zero, or leave blank "
                "for 100 stations per line.")
        b = P["in_features"]
        if b.valueAsText:
            try:
                d = arcpy.Describe(b.value or b.valueAsText)
                if getattr(d, "shapeType", "") != "Polygon":
                    b.setErrorMessage(
                        "The input must be polygon features.")
            except Exception:
                pass
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(patch_analysis)
            importlib.reload(bottleneck_analysis)
            importlib.reload(centerline_width)
            P = {p.name: p for p in parameters}
            fields = None
            if P["transfer_fields"].valueAsText:
                fields = [str(v) for v in
                          (P["transfer_fields"].values or [])]
            centerline_width.run_centerline(
                in_features=P["in_features"].value
                    or P["in_features"].valueAsText,
                out_lines=P["out_lines"].valueAsText,
                mode=P["mode"].valueAsText,
                transfer_fields=fields,
                min_branch=P["min_branch"].value,
                boundary_step=P["boundary_step"].value,
                smoothing=P["smoothing"].value,
                extend_ends=P["extend_ends"].value,
                out_points=P["out_points"].valueAsText,
                station_spacing=P["station_spacing"].value,
                out_segments=P["out_segments"].valueAsText,
                linear_units=P["linear_units"].valueAsText or "Meters",
                messages=messages)
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class LongestLineFetch(object):
    """Longest Line in Polygon (Fetch) -- longest interior straight
    line per polygon, or directional fetch rays from station points.
    See ``longest_line.run_longest_line`` /
    ``longest_line.run_station_fetch``."""

    def __init__(self):
        self.label = "Longest Line in Polygon (Fetch)"
        self.description = (
            "Finds the longest straight line that fits entirely "
            "inside each polygon -- the FETCH when the polygon is a "
            "body of water: the longest straight path over which "
            "wind can raise waves. Holes block the line, the line "
            "passes through two polygon vertices (and may extend "
            "past them to the boundary), and each feature reports "
            "its line with endpoints, geodesic length and azimuth. "
            "A second mode casts directional fetch rays from "
            "station points at a fixed bearing increment, each "
            "ending at the first shoreline or an optional maximum "
            "fetch distance, with a per-station summary -- the "
            "geometric core of the author's 2014 Wave Energy "
            "extension. A modernized, vectorized port of Jeff "
            "Jenness's classic ArcView Longest Straight Line "
            "extension: what once ran overnight now runs in "
            "seconds. Geographic data is handled in "
            "azimuthal-equidistant working projections (radial "
            "distances from each station are true geodesics). "
            "Works at every license level.")
        self.category = "Geometric Tools"
        self.canRunInBackground = False
        self._auto_out = None

    def getParameterInfo(self):
        LL = longest_line
        mode = arcpy.Parameter(
            displayName="What to compute",
            name="mode", datatype="GPString",
            parameterType="Required", direction="Input")
        mode.filter.type = "ValueList"
        mode.filter.list = [
            "Longest line in each polygon (the fetch)",
            "Directional fetch rays from station points"]
        mode.value = mode.filter.list[0]
        in_features = arcpy.Parameter(
            displayName="Polygons (the water bodies or similar "
                        "analysis boundaries)",
            name="in_features",
            datatype=["GPFeatureLayer", "DEFeatureClass"],
            parameterType="Required", direction="Input")
        try:
            in_features.filter.list = ["Polygon"]
        except Exception:
            pass
        stations = arcpy.Parameter(
            displayName="Station points (directional mode)",
            name="stations",
            datatype=["GPFeatureLayer", "DEFeatureClass"],
            parameterType="Optional", direction="Input")
        try:
            stations.filter.list = ["Point"]
        except Exception:
            pass
        transfer_fields = arcpy.Parameter(
            displayName="Attribute fields to transfer (from the "
                        "polygons, or from the stations in "
                        "directional mode)",
            name="transfer_fields", datatype="Field",
            parameterType="Optional", direction="Input",
            multiValue=True)
        transfer_fields.parameterDependencies = ["in_features"]
        try:
            transfer_fields.filter.list = [
                "Short", "Long", "BigInteger", "Float", "Double",
                "Text", "Date", "GUID"]
        except Exception:
            pass
        bearing_increment = arcpy.Parameter(
            displayName="Bearing increment between rays (degrees; "
                        "directional mode)",
            name="bearing_increment", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        bearing_increment.value = 10.0
        max_fetch = arcpy.Parameter(
            displayName="Maximum fetch distance (optional; rays "
                        "stop here even over open water)",
            name="max_fetch", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        linear_units = arcpy.Parameter(
            displayName="Units for the distances (maximum fetch, "
                        "simplify tolerance)",
            name="linear_units", datatype="GPString",
            parameterType="Optional", direction="Input")
        linear_units.filter.type = "ValueList"
        linear_units.filter.list = LL.LINEAR_UNITS
        linear_units.value = "Meters"
        out_lines = arcpy.Parameter(
            displayName="Output longest-line feature class "
                        "(longest-line mode)",
            name="out_lines", datatype="DEFeatureClass",
            parameterType="Optional", direction="Output")
        out_radials = arcpy.Parameter(
            displayName="Output fetch-ray feature class "
                        "(directional mode)",
            name="out_radials", datatype="DEFeatureClass",
            parameterType="Optional", direction="Output")
        out_stations = arcpy.Parameter(
            displayName="Output station summary points (optional; "
                        "directional mode)",
            name="out_stations", datatype="DEFeatureClass",
            parameterType="Optional", direction="Output")
        simplify_tolerance = arcpy.Parameter(
            displayName="Simplify tolerance (boundaries simplified "
                        "before the analysis; blank = use the exact "
                        "boundary)",
            name="simplify_tolerance", datatype="GPDouble",
            parameterType="Optional", direction="Input",
            category="Advanced")
        return [mode, in_features, stations, transfer_fields,
                bearing_increment, max_fetch, linear_units,
                out_lines, out_radials, out_stations,
                simplify_tolerance]

    def isLicensed(self):
        return True

    @staticmethod
    def _mode(parameters):
        t = str(parameters[0].valueAsText or "").lower()
        return "stations" if t.startswith("directional") \
            else "longest"

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        mode = self._mode(parameters)
        is_st = mode == "stations"
        P["stations"].enabled = is_st
        P["bearing_increment"].enabled = is_st
        P["max_fetch"].enabled = is_st
        P["linear_units"].enabled = True   # also the simplify units
        P["out_lines"].enabled = not is_st
        P["out_radials"].enabled = is_st
        P["out_stations"].enabled = is_st
        try:
            P["transfer_fields"].parameterDependencies = \
                ["stations"] if is_st else ["in_features"]
        except Exception:
            pass
        # an output that is disabled but still holds a value gets its
        # dataset PRE-DELETED by the GP framework on Run -- empty it
        for nm in ("out_lines", "out_radials", "out_stations"):
            if not P[nm].enabled and P[nm].valueAsText:
                P[nm].value = None

        src = P["stations"] if is_st else P["in_features"]
        outp = P["out_radials"] if is_st else P["out_lines"]
        if src.valueAsText and not src.hasBeenValidated:
            if not outp.altered or outp.valueAsText == self._auto_out:
                try:
                    cat = arcpy.Describe(src.value
                                         or src.valueAsText).catalogPath
                    base = _legalize(os.path.splitext(
                        os.path.basename(cat))[0]
                        + ("_FetchRays" if is_st else "_Fetch"))
                    ws = arcpy.env.workspace or os.path.dirname(cat)
                    sug = _unique_name(base, ws)
                    outp.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        mode = self._mode(parameters)
        if mode == "longest":
            if not P["out_lines"].valueAsText:
                P["out_lines"].setErrorMessage(
                    "Give the output feature class for the longest "
                    "lines.")
        else:
            if not P["stations"].valueAsText:
                P["stations"].setErrorMessage(
                    "Directional mode needs the station points.")
            if not P["out_radials"].valueAsText:
                P["out_radials"].setErrorMessage(
                    "Give the output feature class for the fetch "
                    "rays.")
            b = P["bearing_increment"].value
            if b is not None and (float(b) <= 0 or float(b) > 120):
                P["bearing_increment"].setErrorMessage(
                    "Give a bearing increment between 0 and 120 "
                    "degrees.")
            mf = P["max_fetch"].value
            if mf is not None and float(mf) <= 0:
                P["max_fetch"].setErrorMessage(
                    "The maximum fetch must be greater than zero.")
        st_ = P["simplify_tolerance"].value
        if st_ is not None and float(st_) < 0:
            P["simplify_tolerance"].setErrorMessage(
                "The simplify tolerance cannot be negative.")
        b = P["in_features"]
        if b.valueAsText:
            try:
                d = arcpy.Describe(b.value or b.valueAsText)
                if getattr(d, "shapeType", "") != "Polygon":
                    b.setErrorMessage(
                        "The input must be polygon features.")
            except Exception:
                pass
        s = P["stations"]
        if s.enabled and s.valueAsText:
            try:
                d = arcpy.Describe(s.value or s.valueAsText)
                if getattr(d, "shapeType", "") != "Point":
                    s.setErrorMessage(
                        "The stations must be point features.")
            except Exception:
                pass
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(patch_analysis)
            importlib.reload(random_points)
            importlib.reload(centerline_width)
            importlib.reload(longest_line)
            P = {p.name: p for p in parameters}
            fields = None
            if P["transfer_fields"].valueAsText:
                fields = [str(v) for v in
                          (P["transfer_fields"].values or [])]
            if self._mode(parameters) == "longest":
                longest_line.run_longest_line(
                    in_features=P["in_features"].value
                        or P["in_features"].valueAsText,
                    out_lines=P["out_lines"].valueAsText,
                    transfer_fields=fields,
                    simplify_tolerance=P["simplify_tolerance"].value,
                    linear_units=P["linear_units"].valueAsText
                        or "Meters",
                    messages=messages)
            else:
                longest_line.run_station_fetch(
                    stations=P["stations"].value
                        or P["stations"].valueAsText,
                    in_features=P["in_features"].value
                        or P["in_features"].valueAsText,
                    out_radials=P["out_radials"].valueAsText,
                    out_stations=P["out_stations"].valueAsText,
                    bearing_increment=P["bearing_increment"].value
                        or 10.0,
                    max_fetch=P["max_fetch"].value,
                    transfer_fields=fields,
                    simplify_tolerance=P["simplify_tolerance"].value,
                    linear_units=P["linear_units"].valueAsText
                        or "Meters",
                    messages=messages)
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class RadiatingLines(object):
    """Radiating Lines and Points -- evenly spaced lines from every
    input point, optionally blocked by barrier features. See
    ``radiating_lines.run_radiating_lines``."""

    def __init__(self):
        self.label = "Radiating Lines and Points"
        self.description = (
            "Generates evenly spaced lines radiating outward from "
            "every input point (layer selections honored), and/or a "
            "point feature class of the origins and line endpoints "
            "-- regularly spaced sampling locations around points of "
            "interest. Give the number of lines or the bearing "
            "interval, and a line length in real units (meters, "
            "kilometers, feet or miles; geographic points each use "
            "their own equidistant projection, so distances are true "
            "geodesics). The first bearing points north or is "
            "randomized (reproducible with a seed), with the rest "
            "following clockwise. Lines can be blocked by any number "
            "of barrier polyline and polygon feature classes "
            "(selections honored): a line stops at its first "
            "crossing of a barrier line or polygon boundary, with a "
            "Blocked flag -- an origin inside a barrier polygon "
            "still radiates, its lines stopping at the boundary "
            "from the inside. A modernized port of Jeff Jenness's "
            "classic ArcView Radiating Lines and Points extension, "
            "originally written for the study published as Ekebom "
            "et al. (2003). Works at every license level.")
        self.category = "Geometric Tools"
        self.canRunInBackground = False
        self._auto_out = None

    def getParameterInfo(self):
        RL = radiating_lines
        points = arcpy.Parameter(
            displayName="Input points (selection honored)",
            name="points",
            datatype=["GPFeatureLayer", "DEFeatureClass"],
            parameterType="Required", direction="Input")
        try:
            points.filter.list = ["Point"]
        except Exception:
            pass
        transfer_fields = arcpy.Parameter(
            displayName="Attribute fields to transfer to every "
                        "output",
            name="transfer_fields", datatype="Field",
            parameterType="Optional", direction="Input",
            multiValue=True)
        transfer_fields.parameterDependencies = ["points"]
        try:
            transfer_fields.filter.list = [
                "Short", "Long", "BigInteger", "Float", "Double",
                "Text", "Date", "GUID"]
        except Exception:
            pass
        n_lines = arcpy.Parameter(
            displayName="Number of radiating lines (or give the "
                        "bearing interval below)",
            name="n_lines", datatype="GPLong",
            parameterType="Optional", direction="Input")
        bearing_interval = arcpy.Parameter(
            displayName="Bearing interval between lines (degrees)",
            name="bearing_interval", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        line_length = arcpy.Parameter(
            displayName="Line length",
            name="line_length", datatype="GPDouble",
            parameterType="Required", direction="Input")
        linear_units = arcpy.Parameter(
            displayName="Units for the line length",
            name="linear_units", datatype="GPString",
            parameterType="Optional", direction="Input")
        linear_units.filter.type = "ValueList"
        linear_units.filter.list = RL.LINEAR_UNITS
        linear_units.value = "Meters"
        randomize_first = arcpy.Parameter(
            displayName="Randomize the first bearing (otherwise the "
                        "first line points north)",
            name="randomize_first", datatype="GPBoolean",
            parameterType="Optional", direction="Input")
        randomize_first.value = False
        random_seed = arcpy.Parameter(
            displayName="Random seed (optional -- same seed, same "
                        "bearings)",
            name="random_seed", datatype="GPLong",
            parameterType="Optional", direction="Input")
        block_lines = arcpy.Parameter(
            displayName="Barrier polylines (optional -- lines stop "
                        "at the first crossing; selections honored)",
            name="block_lines",
            datatype=["GPFeatureLayer", "DEFeatureClass"],
            parameterType="Optional", direction="Input",
            multiValue=True)
        try:
            block_lines.filter.list = ["Polyline"]
        except Exception:
            pass
        block_polygons = arcpy.Parameter(
            displayName="Barrier polygons (optional -- lines stop "
                        "at the polygon boundaries; selections "
                        "honored)",
            name="block_polygons",
            datatype=["GPFeatureLayer", "DEFeatureClass"],
            parameterType="Optional", direction="Input",
            multiValue=True)
        try:
            block_polygons.filter.list = ["Polygon"]
        except Exception:
            pass
        out_lines = arcpy.Parameter(
            displayName="Output radiating lines (optional -- give "
                        "this, the points, or both)",
            name="out_lines", datatype="DEFeatureClass",
            parameterType="Optional", direction="Output")
        out_points = arcpy.Parameter(
            displayName="Output origin and end points (optional)",
            name="out_points", datatype="DEFeatureClass",
            parameterType="Optional", direction="Output")
        return [points, transfer_fields, n_lines, bearing_interval,
                line_length, linear_units, randomize_first,
                random_seed, block_lines, block_polygons, out_lines,
                out_points]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        # the classic two-way sync: typing either the count or the
        # interval fills the other (hasBeenValidated is False only on
        # the cycle where that parameter itself just changed)
        n, itv = P["n_lines"], P["bearing_interval"]
        try:
            if n.value and not n.hasBeenValidated:
                itv.value = round(360.0 / int(n.value), 4)
            elif itv.value and not itv.hasBeenValidated:
                k = max(1, int(round(360.0 / float(itv.value))))
                n.value = k
        except Exception:
            pass
        P["random_seed"].enabled = bool(P["randomize_first"].value)

        src, outp = P["points"], P["out_lines"]
        if src.valueAsText and not src.hasBeenValidated:
            if not outp.altered or outp.valueAsText == self._auto_out:
                try:
                    cat = arcpy.Describe(src.value
                                         or src.valueAsText).catalogPath
                    base = _legalize(os.path.splitext(
                        os.path.basename(cat))[0] + "_RadLines")
                    ws = arcpy.env.workspace or os.path.dirname(cat)
                    sug = _unique_name(base, ws)
                    outp.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        if not P["n_lines"].value and not P["bearing_interval"].value:
            P["n_lines"].setErrorMessage(
                "Give the number of lines or the bearing interval.")
        if P["n_lines"].value is not None \
                and int(P["n_lines"].value) < 1:
            P["n_lines"].setErrorMessage("Give at least one line.")
        itv = P["bearing_interval"].value
        if itv is not None and (float(itv) <= 0 or float(itv) > 360):
            P["bearing_interval"].setErrorMessage(
                "Give an interval between 0 and 360 degrees.")
        ln = P["line_length"].value
        if ln is not None and float(ln) <= 0:
            P["line_length"].setErrorMessage(
                "Give a line length greater than zero.")
        if not P["out_lines"].valueAsText \
                and not P["out_points"].valueAsText:
            P["out_lines"].setErrorMessage(
                "Choose at least one output (lines and/or points).")
        p = P["points"]
        if p.valueAsText:
            try:
                d = arcpy.Describe(p.value or p.valueAsText)
                if getattr(d, "shapeType", "") != "Point":
                    p.setErrorMessage(
                        "The input must be point features.")
            except Exception:
                pass
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(patch_analysis)
            importlib.reload(random_points)
            importlib.reload(centerline_width)
            importlib.reload(longest_line)
            importlib.reload(radiating_lines)
            P = {p.name: p for p in parameters}
            fields = None
            if P["transfer_fields"].valueAsText:
                fields = [str(v) for v in
                          (P["transfer_fields"].values or [])]
            radiating_lines.run_radiating_lines(
                points=P["points"].value or P["points"].valueAsText,
                n_lines=P["n_lines"].value,
                bearing_interval=P["bearing_interval"].value,
                line_length=P["line_length"].value,
                linear_units=P["linear_units"].valueAsText
                    or "Meters",
                randomize_first=P["randomize_first"].value,
                random_seed=P["random_seed"].value,
                block_lines=(P["block_lines"].values
                             if P["block_lines"].valueAsText
                             else None),
                block_polygons=(P["block_polygons"].values
                                if P["block_polygons"].valueAsText
                                else None),
                transfer_fields=fields,
                out_lines=P["out_lines"].valueAsText,
                out_points=P["out_points"].valueAsText,
                messages=messages)
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class MaximumInscribedGeometry(object):
    """Maximum Inscribed Geometry -- the largest circle, rectangle,
    convex polygon (MCP) or ellipse inside each polygon. See
    ``inscribed_geometry.run_inscribed_geometry``."""

    def __init__(self):
        self.label = "Maximum Inscribed Geometry"
        self.description = (
            "Finds the largest circle, rectangle, convex polygon "
            "(MCP), ellipse -- or all four -- that fits ENTIRELY "
            "INSIDE each input polygon, with interior holes acting "
            "as barriers: the deliberate dual of Esri's Minimum "
            "Bounding Geometry, which fits shapes around features "
            "instead. The circle is exact (medial axis); the "
            "rectangle searches all orientations (or one you fix); "
            "the convex polygon is the classic potato-peeling "
            "problem solved on a controllable discretization; the "
            "ellipse uses conic linearization with warm starts and "
            "is always genuinely inside. Outputs carry geodesic "
            "area, center, radius / length / width / axes / azimuth "
            "and any transferred attribute fields. Geographic "
            "inputs use per-feature equidistant projections, so all "
            "measures are true geodesic meters. Layer selections "
            "are honored; multipart features report the best shape "
            "over their parts. Works at every license level.")
        self.category = "Geometric Tools"
        self.canRunInBackground = False
        self._auto_out = None

    def getParameterInfo(self):
        IG = inscribed_geometry
        in_features = arcpy.Parameter(
            displayName="Input polygons (selection honored)",
            name="in_features",
            datatype=["GPFeatureLayer", "DEFeatureClass"],
            parameterType="Required", direction="Input")
        try:
            in_features.filter.list = ["Polygon"]
        except Exception:
            pass
        geometry_type = arcpy.Parameter(
            displayName="Inscribed geometry to find",
            name="geometry_type", datatype="GPString",
            parameterType="Required", direction="Input")
        geometry_type.filter.type = "ValueList"
        geometry_type.filter.list = IG.GEOM_CHOICES
        geometry_type.value = IG.GEOM_ALL
        transfer_fields = arcpy.Parameter(
            displayName="Attribute fields to transfer to the "
                        "output",
            name="transfer_fields", datatype="Field",
            parameterType="Optional", direction="Input",
            multiValue=True)
        transfer_fields.parameterDependencies = ["in_features"]
        try:
            transfer_fields.filter.list = [
                "Short", "Long", "BigInteger", "Float", "Double",
                "Text", "Date", "GUID"]
        except Exception:
            pass
        out_features = arcpy.Parameter(
            displayName="Output inscribed shapes",
            name="out_features", datatype="DEFeatureClass",
            parameterType="Required", direction="Output")
        adv = "Advanced (resolution and speed)"
        detail = arcpy.Parameter(
            displayName="Detail (approximation resolution; blank = "
                        "automatic)",
            name="detail", datatype="GPDouble",
            parameterType="Optional", direction="Input",
            category=adv)
        simplify_tolerance = arcpy.Parameter(
            displayName="Simplify tolerance (pre-simplify the "
                        "boundaries before fitting)",
            name="simplify_tolerance", datatype="GPDouble",
            parameterType="Optional", direction="Input",
            category=adv)
        linear_units = arcpy.Parameter(
            displayName="Units for Detail and the simplify "
                        "tolerance",
            name="linear_units", datatype="GPString",
            parameterType="Optional", direction="Input",
            category=adv)
        linear_units.filter.type = "ValueList"
        linear_units.filter.list = IG.LINEAR_UNITS
        linear_units.value = "Meters"
        fixed_azimuth = arcpy.Parameter(
            displayName="Fixed rectangle azimuth (optional -- "
                        "blank searches all orientations)",
            name="fixed_azimuth", datatype="GPDouble",
            parameterType="Optional", direction="Input",
            category=adv)
        return [in_features, geometry_type, transfer_fields,
                out_features, detail, simplify_tolerance,
                linear_units, fixed_azimuth]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        gt = P["geometry_type"].valueAsText
        P["fixed_azimuth"].enabled = gt in (
            None, inscribed_geometry.GEOM_RECT,
            inscribed_geometry.GEOM_ALL)
        src, outp = P["in_features"], P["out_features"]
        if src.valueAsText and not src.hasBeenValidated:
            if not outp.altered or outp.valueAsText == self._auto_out:
                try:
                    cat = arcpy.Describe(
                        src.value or src.valueAsText).catalogPath
                    base = _legalize(os.path.splitext(
                        os.path.basename(cat))[0] + "_Inscribed")
                    ws = arcpy.env.workspace or os.path.dirname(cat)
                    sug = _unique_name(base, ws)
                    outp.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        p = P["in_features"]
        if p.valueAsText:
            try:
                d = arcpy.Describe(p.value or p.valueAsText)
                if getattr(d, "shapeType", "") != "Polygon":
                    p.setErrorMessage(
                        "The input must be polygon features.")
            except Exception:
                pass
        for name in ("detail", "simplify_tolerance"):
            v = P[name].value
            if v is not None and float(v) <= 0:
                P[name].setErrorMessage(
                    "Give a value greater than zero, or leave it "
                    "blank.")
        az = P["fixed_azimuth"].value
        if az is not None and not (0.0 <= float(az) < 360.0):
            P["fixed_azimuth"].setErrorMessage(
                "Give an azimuth from 0 up to (but not including) "
                "360 degrees.")
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(patch_analysis)
            importlib.reload(centerline_width)
            importlib.reload(longest_line)
            importlib.reload(inscribed_geometry)
            P = {p.name: p for p in parameters}
            fields = None
            if P["transfer_fields"].valueAsText:
                fields = [str(v) for v in
                          (P["transfer_fields"].values or [])]
            inscribed_geometry.run_inscribed_geometry(
                in_features=P["in_features"].value
                    or P["in_features"].valueAsText,
                geometry_type=P["geometry_type"].valueAsText,
                out_features=P["out_features"].valueAsText,
                transfer_fields=fields,
                detail=P["detail"].value,
                simplify_tolerance=P["simplify_tolerance"].value,
                linear_units=P["linear_units"].valueAsText
                    or "Meters",
                fixed_azimuth=(P["fixed_azimuth"].value
                               if P["fixed_azimuth"].enabled
                               else None),
                messages=messages)
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class ConcaveHull(object):
    """Concave Hull -- the shape of a cloud of points by chi shapes,
    alpha shapes or k-nearest-neighbours hulls. See
    ``concave_hull.run_concave_hull``."""

    def __init__(self):
        self.label = "Concave Hull"
        self.description = (
            "Builds a concave hull -- the shape of a cloud of "
            "points -- by one of the three classic methods: chi "
            "(characteristic) shapes, which always return one "
            "simple polygon containing every point; alpha shapes, "
            "the only method that can return multiple disjoint "
            "parts and interior holes; or the k-nearest-neighbours "
            "hull. A single Concavity setting (0 = the convex "
            "hull, 100 = maximum detail; blank = automatic) "
            "controls how tightly the hull follows the points, "
            "with exact per-method parameters available under "
            "Advanced. An optional case field builds one hull per "
            "group (per animal, per survey, per cluster). "
            "Geographic inputs use per-group equidistant "
            "projections; areas and perimeters are geodesic. Layer "
            "selections are honored. Works at every license level.")
        self.category = "Geometric Tools"
        self.canRunInBackground = False
        self._auto_out = None

    def getParameterInfo(self):
        CH = concave_hull
        in_features = arcpy.Parameter(
            displayName="Input points (selection honored)",
            name="in_features",
            datatype=["GPFeatureLayer", "DEFeatureClass"],
            parameterType="Required", direction="Input")
        try:
            in_features.filter.list = ["Point"]
        except Exception:
            pass
        method = arcpy.Parameter(
            displayName="Method",
            name="method", datatype="GPString",
            parameterType="Required", direction="Input")
        method.filter.type = "ValueList"
        method.filter.list = CH.METHODS
        method.value = CH.METHOD_CHI
        case_field = arcpy.Parameter(
            displayName="Case field (optional -- one hull per "
                        "value)",
            name="case_field", datatype="Field",
            parameterType="Optional", direction="Input")
        case_field.parameterDependencies = ["in_features"]
        try:
            case_field.filter.list = [
                "Short", "Long", "BigInteger", "Text", "GUID",
                "Date"]
        except Exception:
            pass
        concavity = arcpy.Parameter(
            displayName="Concavity (0 = convex hull, 100 = maximum "
                        "detail; blank = automatic)",
            name="concavity", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        allow_parts = arcpy.Parameter(
            displayName="Allow multiple parts and interior holes "
                        "(Alpha shape only)",
            name="allow_parts", datatype="GPBoolean",
            parameterType="Optional", direction="Input")
        allow_parts.value = False
        out_features = arcpy.Parameter(
            displayName="Output concave hulls",
            name="out_features", datatype="DEFeatureClass",
            parameterType="Required", direction="Output")
        adv = "Advanced (exact method parameters)"
        alpha_radius = arcpy.Parameter(
            displayName="Alpha radius (Alpha shape -- overrides "
                        "Concavity)",
            name="alpha_radius", datatype="GPDouble",
            parameterType="Optional", direction="Input",
            category=adv)
        chi_length = arcpy.Parameter(
            displayName="Edge length threshold (Chi shape -- "
                        "overrides Concavity)",
            name="chi_length", datatype="GPDouble",
            parameterType="Optional", direction="Input",
            category=adv)
        k_neighbors = arcpy.Parameter(
            displayName="Number of neighbours k (k-NN hull -- "
                        "overrides Concavity)",
            name="k_neighbors", datatype="GPLong",
            parameterType="Optional", direction="Input",
            category=adv)
        linear_units = arcpy.Parameter(
            displayName="Units for the alpha radius and edge "
                        "length",
            name="linear_units", datatype="GPString",
            parameterType="Optional", direction="Input",
            category=adv)
        linear_units.filter.type = "ValueList"
        linear_units.filter.list = CH.LINEAR_UNITS
        linear_units.value = "Meters"
        return [in_features, method, case_field, concavity,
                allow_parts, out_features, alpha_radius, chi_length,
                k_neighbors, linear_units]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        m = P["method"].valueAsText
        P["allow_parts"].enabled = m in (
            None, concave_hull.METHOD_ALPHA)
        P["alpha_radius"].enabled = m in (
            None, concave_hull.METHOD_ALPHA)
        P["chi_length"].enabled = m in (
            None, concave_hull.METHOD_CHI)
        P["k_neighbors"].enabled = m in (
            None, concave_hull.METHOD_KNN)
        src, outp = P["in_features"], P["out_features"]
        if src.valueAsText and not src.hasBeenValidated:
            if not outp.altered or outp.valueAsText == self._auto_out:
                try:
                    cat = arcpy.Describe(
                        src.value or src.valueAsText).catalogPath
                    base = _legalize(os.path.splitext(
                        os.path.basename(cat))[0] + "_ConcaveHull")
                    ws = arcpy.env.workspace or os.path.dirname(cat)
                    sug = _unique_name(base, ws)
                    outp.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        p = P["in_features"]
        if p.valueAsText:
            try:
                d = arcpy.Describe(p.value or p.valueAsText)
                if getattr(d, "shapeType", "") != "Point":
                    p.setErrorMessage(
                        "The input must be point features.")
            except Exception:
                pass
        c = P["concavity"].value
        if c is not None and not (0.0 <= float(c) <= 100.0):
            P["concavity"].setErrorMessage(
                "Give a concavity from 0 (the convex hull) to 100 "
                "(maximum detail), or leave it blank for "
                "automatic.")
        for name in ("alpha_radius", "chi_length"):
            v = P[name].value
            if v is not None and float(v) <= 0:
                P[name].setErrorMessage(
                    "Give a value greater than zero, or leave it "
                    "blank.")
        k = P["k_neighbors"].value
        if k is not None and int(k) < 3:
            P["k_neighbors"].setErrorMessage(
                "k must be at least 3.")
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(patch_analysis)
            importlib.reload(random_points)
            importlib.reload(centerline_width)
            importlib.reload(longest_line)
            importlib.reload(inscribed_geometry)
            importlib.reload(concave_hull)
            P = {p.name: p for p in parameters}
            m = P["method"].valueAsText
            concave_hull.run_concave_hull(
                in_features=P["in_features"].value
                    or P["in_features"].valueAsText,
                method=m,
                out_features=P["out_features"].valueAsText,
                case_field=P["case_field"].valueAsText,
                concavity=P["concavity"].value,
                alpha_radius=(P["alpha_radius"].value
                              if P["alpha_radius"].enabled
                              else None),
                chi_length=(P["chi_length"].value
                            if P["chi_length"].enabled else None),
                k_neighbors=(P["k_neighbors"].value
                             if P["k_neighbors"].enabled
                             else None),
                linear_units=P["linear_units"].valueAsText
                    or "Meters",
                allow_parts=bool(P["allow_parts"].value)
                    if P["allow_parts"].enabled else False,
                messages=messages)
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class ClassificationAccuracy(object):
    """Classification Accuracy (Kappa) -- accuracy assessment of
    categorical maps and models. See
    ``accuracy_assessment.run_classification_accuracy``."""

    def __init__(self):
        self.label = "Classification Accuracy (Kappa)"
        self.description = (
            "Assesses the accuracy of a categorical map or model "
            "against reference (field-verified) classes: the error "
            "matrix, Cohen's Kappa with variance, Z test and "
            "confidence interval, weighted kappa for ordinal "
            "classes, per-class conditional kappa, user's and "
            "producer's accuracies, sensitivity / specificity / "
            "omission / commission / predictive power, F1, Gwet's "
            "AC1, Pontius-Millones quantity and allocation "
            "disagreement, and -- with map proportions -- the "
            "Olofsson et al. (2014) area-weighted accuracies and "
            "error-adjusted area estimates with confidence "
            "intervals. Predicted and observed values each come "
            "from an attribute field of the sample points or are "
            "extracted from a classified raster or polygon "
            "feature class, optionally "
            "as the majority value in a circle around each sample "
            "(locational uncertainty). An analysis field splits "
            "the samples into several analyses (per observer, per "
            "model) that are compared automatically. The report "
            "ends with a ready-to-run R snippet reproducing the "
            "analysis. A modernized port of Jenness and Wynne's "
            "classic Kappa analysis extension. Works at every "
            "license level.")
        self.category = "Ecological Analysis Tools"
        self.canRunInBackground = False

    def getParameterInfo(self):
        AA = accuracy_assessment
        in_features = arcpy.Parameter(
            displayName="Sample points or table (selection "
                        "honored)",
            name="in_features",
            datatype=["GPFeatureLayer", "GPTableView",
                      "DEFeatureClass", "DETable"],
            parameterType="Required", direction="Input")
        predicted_field = arcpy.Parameter(
            displayName="Classification (predicted) data source "
                        "attribute field",
            name="predicted_field", datatype="Field",
            parameterType="Optional", direction="Input")
        predicted_field.parameterDependencies = ["in_features"]
        predicted_layer = arcpy.Parameter(
            displayName="Classification (predicted) raster or "
                        "polygon feature class",
            name="predicted_layer",
            datatype=["GPRasterLayer", "DERasterDataset",
                      "GPFeatureLayer", "DEFeatureClass"],
            parameterType="Optional", direction="Input")
        predicted_class_field = arcpy.Parameter(
            displayName="Class field of the classification "
                        "(predicted) dataset (polygon field, or "
                        "raster attribute-table field; blank = "
                        "cell values)",
            name="predicted_class_field", datatype="Field",
            parameterType="Optional", direction="Input")
        predicted_class_field.parameterDependencies = [
            "predicted_layer"]
        observed_field = arcpy.Parameter(
            displayName="Observed (reference) data source "
                        "attribute field",
            name="observed_field", datatype="Field",
            parameterType="Optional", direction="Input")
        observed_field.parameterDependencies = ["in_features"]
        observed_layer = arcpy.Parameter(
            displayName="Observed (reference) classified raster "
                        "or polygon feature class",
            name="observed_layer",
            datatype=["GPRasterLayer", "DERasterDataset",
                      "GPFeatureLayer", "DEFeatureClass"],
            parameterType="Optional", direction="Input")
        observed_class_field = arcpy.Parameter(
            displayName="Class field of the observed (reference) "
                        "dataset (polygon field, or raster "
                        "attribute-table field; blank = cell "
                        "values)",
            name="observed_class_field", datatype="Field",
            parameterType="Optional", direction="Input")
        observed_class_field.parameterDependencies = [
            "observed_layer"]
        out_report = arcpy.Parameter(
            displayName="Output report file (optional -- the full "
                        "report also prints in the messages)",
            name="out_report", datatype="DEFile",
            parameterType="Optional", direction="Output")
        out_report.filter.list = ["txt"]
        out_class_table = arcpy.Parameter(
            displayName="Output per-class statistics table "
                        "(optional)",
            name="out_class_table", datatype="DETable",
            parameterType="Optional", direction="Output")
        out_matrix_table = arcpy.Parameter(
            displayName="Output error-matrix table (optional)",
            name="out_matrix_table", datatype="DETable",
            parameterType="Optional", direction="Output")
        opt = "Options"
        analysis_field = arcpy.Parameter(
            displayName="Analysis field (optional -- one analysis "
                        "per value, compared automatically)",
            name="analysis_field", datatype="Field",
            parameterType="Optional", direction="Input",
            category=opt)
        analysis_field.parameterDependencies = ["in_features"]
        circle_radius = arcpy.Parameter(
            displayName="Circle radius for locational uncertainty "
                        "(optional -- majority value near each "
                        "sample)",
            name="circle_radius", datatype="GPDouble",
            parameterType="Optional", direction="Input",
            category=opt)
        linear_units = arcpy.Parameter(
            displayName="Units for the circle radius",
            name="linear_units", datatype="GPString",
            parameterType="Optional", direction="Input",
            category=opt)
        linear_units.filter.type = "ValueList"
        linear_units.filter.list = AA.LINEAR_UNITS
        linear_units.value = "Meters"
        weighting = arcpy.Parameter(
            displayName="Ordinal weighting for weighted kappa",
            name="weighting", datatype="GPString",
            parameterType="Optional", direction="Input",
            category=opt)
        weighting.filter.type = "ValueList"
        weighting.filter.list = AA.WEIGHTINGS
        weighting.value = AA.WEIGHTING_NONE
        confidence = arcpy.Parameter(
            displayName="Confidence level (percent, 0 - 100)",
            name="confidence", datatype="GPDouble",
            parameterType="Optional", direction="Input",
            category=opt)
        confidence.value = 95.0
        aw = "Area weighting (Card 1982 / Olofsson et al. 2014)"
        weight_by_map = arcpy.Parameter(
            displayName="Weight the analysis by map class "
                        "proportions",
            name="weight_by_map", datatype="GPBoolean",
            parameterType="Optional", direction="Input",
            category=aw)
        weight_by_map.value = False
        design = arcpy.Parameter(
            displayName="Sampling design of the reference samples",
            name="design", datatype="GPString",
            parameterType="Optional", direction="Input",
            category=aw)
        design.filter.type = "ValueList"
        design.filter.list = AA.DESIGNS
        design.value = AA.DESIGN_STRAT
        map_props = arcpy.Parameter(
            displayName="Map class proportions (optional override "
                        "-- else computed from the classification "
                        "dataset)",
            name="map_props", datatype="GPValueTable",
            parameterType="Optional", direction="Input",
            category=aw)
        map_props.columns = [["GPString", "Class"],
                             ["GPDouble", "Proportion or area"]]
        map_area_ha = arcpy.Parameter(
            displayName="Total map area in hectares (optional "
                        "override -- else measured from the "
                        "classification dataset)",
            name="map_area_ha", datatype="GPDouble",
            parameterType="Optional", direction="Input",
            category=aw)
        adv = "Advanced"
        boot_reps = arcpy.Parameter(
            displayName="Bootstrap replicates (optional -- adds "
                        "percentile CIs for kappa and overall "
                        "accuracy)",
            name="boot_reps", datatype="GPLong",
            parameterType="Optional", direction="Input",
            category=adv)
        random_seed = arcpy.Parameter(
            displayName="Random seed (bootstrap)",
            name="random_seed", datatype="GPLong",
            parameterType="Optional", direction="Input",
            category=adv)
        # derived scalar outputs for ModelBuilder chains (invisible
        # in the dialog): branch on kappa or accuracy, feed Compare
        # Accuracy Analyses, collect across model runs
        out_kappa = arcpy.Parameter(
            displayName="Kappa (derived)", name="out_kappa",
            datatype="GPDouble", parameterType="Derived",
            direction="Output")
        out_kappa_var = arcpy.Parameter(
            displayName="Kappa variance (derived)",
            name="out_kappa_var", datatype="GPDouble",
            parameterType="Derived", direction="Output")
        out_overall = arcpy.Parameter(
            displayName="Overall accuracy (derived)",
            name="out_overall", datatype="GPDouble",
            parameterType="Derived", direction="Output")
        return [in_features, predicted_field, predicted_layer,
                predicted_class_field, observed_field,
                observed_layer, observed_class_field, out_report,
                out_class_table, out_matrix_table, analysis_field,
                circle_radius, linear_units, weighting,
                confidence, weight_by_map, design, map_props,
                map_area_ha, boot_reps, random_seed, out_kappa,
                out_kappa_var, out_overall]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        # Assign .enabled ONLY on a real change -- re-assigning it
        # every validation cycle makes Pro refresh the control and
        # a value-table row being typed loses its uncommitted
        # cells (the Estimate Sample Size tables hit this).
        for side in ("predicted", "observed"):
            lyr = P[side + "_layer"]
            cf = P[side + "_class_field"]
            # enabled for ANY layer: required class field for
            # polygons, optional attribute-table field for rasters
            want = bool(lyr.valueAsText)
            if bool(cf.enabled) != want:
                cf.enabled = want
        on = bool(P["weight_by_map"].value)
        for name in ("design", "map_props", "map_area_ha"):
            if bool(P[name].enabled) != on:
                P[name].enabled = on
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        for side in ("predicted", "observed"):
            f = P[side + "_field"].valueAsText
            ly = P[side + "_layer"].valueAsText
            if bool(f) == bool(ly):
                P[side + "_field"].setErrorMessage(
                    "Give the {} classes as EITHER a field or a "
                    "layer (exactly one).".format(side))
            if ly:
                # a raster input must hold CLASSES: integer cell
                # values (the kind that can carry an attribute
                # table), not continuous floating-point values
                try:
                    p = P[side + "_layer"]
                    d = arcpy.Describe(p.value)
                    if "raster" in str(getattr(
                            d, "dataType", "")).lower():
                        pt = getattr(d, "pixelType", None)
                        if pt is None:
                            pt = getattr(
                                arcpy.Describe(d.catalogPath),
                                "pixelType", None)
                        if pt and str(pt).upper().startswith("F"):
                            p.setErrorMessage(
                                "This raster stores floating-point "
                                "cell values -- continuous "
                                "measurements, not classes. Give "
                                "an integer (classified) raster; "
                                "to classify a continuous raster "
                                "first, see Reclassify or the "
                                "General Raster Classification "
                                "tool.")
                except Exception:                                # noqa: BLE001
                    pass
        c = P["confidence"].value
        if c is not None and not (50.0 < float(c) < 100.0):
            P["confidence"].setErrorMessage(
                "Give a confidence level between 50 and 100 "
                "percent (exclusive).")
        r = P["circle_radius"].value
        if r is not None and float(r) <= 0:
            P["circle_radius"].setErrorMessage(
                "Give a radius greater than zero, or leave it "
                "blank.")
        b = P["boot_reps"].value
        if b is not None and int(b) < 2:
            P["boot_reps"].setErrorMessage(
                "Give at least 2 bootstrap replicates, or leave "
                "it blank.")
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(patch_analysis)
            importlib.reload(random_points)
            importlib.reload(accuracy_assessment)
            P = {p.name: p for p in parameters}
            props = None
            if P["map_props"].values:
                props = [(str(r[0]), float(r[1]))
                         for r in P["map_props"].values]
            _lines, results = \
                accuracy_assessment.run_classification_accuracy(
                in_features=P["in_features"].value
                    or P["in_features"].valueAsText,
                predicted_field=P["predicted_field"].valueAsText,
                predicted_layer=P["predicted_layer"].value
                    or P["predicted_layer"].valueAsText,
                predicted_class_field=P[
                    "predicted_class_field"].valueAsText
                    if P["predicted_class_field"].enabled
                    else None,
                observed_field=P["observed_field"].valueAsText,
                observed_layer=P["observed_layer"].value
                    or P["observed_layer"].valueAsText,
                observed_class_field=P[
                    "observed_class_field"].valueAsText
                    if P["observed_class_field"].enabled
                    else None,
                analysis_field=P["analysis_field"].valueAsText,
                circle_radius=P["circle_radius"].value,
                linear_units=P["linear_units"].valueAsText
                    or "Meters",
                weight_by_map=bool(P["weight_by_map"].value),
                design=P["design"].valueAsText
                    or accuracy_assessment.DESIGN_STRAT,
                map_area_ha=P["map_area_ha"].value,
                map_props_override=props,
                weighting=P["weighting"].valueAsText
                    or accuracy_assessment.WEIGHTING_NONE,
                conf=float(P["confidence"].value or 95.0) / 100.0,
                boot_reps=P["boot_reps"].value or 0,
                random_seed=P["random_seed"].value,
                out_report=P["out_report"].valueAsText,
                out_matrix_table=P["out_matrix_table"].valueAsText,
                out_class_table=P["out_class_table"].valueAsText,
                messages=messages)
            # derived scalars (first analysis when several)
            k0, v0, _z0, _p0 = results[0]["kappa"]
            P["out_kappa"].value = float(k0)
            P["out_kappa_var"].value = float(v0)
            P["out_overall"].value = float(
                results[0]["basics"]["overall"])
            if len(results) > 1:
                accuracy_assessment._say(
                    messages,
                    "Derived kappa/accuracy outputs carry the "
                    "FIRST analysis ({}).".format(
                        results[0]["key"]))
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class CompareAccuracyAnalyses(object):
    """Compare Accuracy Analyses -- pairwise Z tests and the Fleiss
    common-kappa test. See
    ``accuracy_assessment.run_compare_analyses``."""

    def __init__(self):
        self.label = "Compare Accuracy Analyses"
        self.description = (
            "Compares the Kappa statistics of two or more "
            "accuracy analyses -- different models, observers, "
            "algorithms or imagery dates: a Z test of each kappa "
            "against chance, pairwise Z tests between analyses, "
            "and the Fleiss (1981) common-kappa chi-square test "
            "of overall equality. Enter each analysis's kappa and "
            "variance (both are printed by the Classification "
            "Accuracy tool, which also runs these comparisons "
            "automatically when an analysis field is used). A "
            "port of the classic extension's Compare Kappa "
            "Analyses tool. Works at every license level.")
        self.category = "Ecological Analysis Tools"
        self.canRunInBackground = False

    def getParameterInfo(self):
        analyses = arcpy.Parameter(
            displayName="Analyses (label, kappa, variance)",
            name="analyses", datatype="GPValueTable",
            parameterType="Required", direction="Input")
        analyses.columns = [["GPString", "Label"],
                            ["GPDouble", "Kappa"],
                            ["GPDouble", "Variance"]]
        confidence = arcpy.Parameter(
            displayName="Confidence level (percent, 0 - 100)",
            name="confidence", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        confidence.value = 95.0
        out_report = arcpy.Parameter(
            displayName="Output report file (optional)",
            name="out_report", datatype="DEFile",
            parameterType="Optional", direction="Output")
        out_report.filter.list = ["txt"]
        out_kappa = arcpy.Parameter(
            displayName="Common kappa, Fleiss (derived)",
            name="out_kappa", datatype="GPDouble",
            parameterType="Derived", direction="Output")
        out_p = arcpy.Parameter(
            displayName="P-value that all kappas are equal "
                        "(derived)",
            name="out_p", datatype="GPDouble",
            parameterType="Derived", direction="Output")
        return [analyses, confidence, out_report, out_kappa,
                out_p]

    def isLicensed(self):
        return True

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        vals = P["analyses"].values or []
        if vals and len(vals) < 2:
            P["analyses"].setErrorMessage(
                "Give at least two analyses to compare.")
        for r in vals:
            if r[1] in (None, "") or r[2] in (None, ""):
                P["analyses"].setErrorMessage(
                    "Every analysis row needs both a kappa and a "
                    "variance.")
                break
            if float(r[2]) <= 0:
                P["analyses"].setErrorMessage(
                    "Every variance must be greater than zero.")
                break
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(accuracy_assessment)
            P = {p.name: p for p in parameters}
            for r in (P["analyses"].values or []):
                if r[1] in (None, "") or r[2] in (None, ""):
                    raise arcpy.ExecuteError(
                        "Analysis '{}' is missing its kappa or "
                        "variance value.".format(r[0]))
            entries = [(str(r[0]), float(r[1]), float(r[2]))
                       for r in (P["analyses"].values or [])]
            _lines, ck, pe = \
                accuracy_assessment.run_compare_analyses(
                    entries,
                    out_report=P["out_report"].valueAsText,
                    conf=float(P["confidence"].value or 95.0)
                        / 100.0,
                    messages=messages)
            P["out_kappa"].value = float(ck)
            P["out_p"].value = float(pe)
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class AccuracySampleSize(object):
    """Estimate Sample Size -- Congalton-Green / Tortora and
    Olofsson sample-size estimation. See
    ``accuracy_assessment.run_sample_size``."""

    _M_WORST = ("Worst case (no class proportions known)")
    _M_MAXPROP = ("Largest class proportion known")
    _M_PERCLASS = ("Per-class proportions and precisions")
    _M_TARGETSE = ("Target standard error of overall accuracy "
                   "(Olofsson et al. 2014)")

    def __init__(self):
        self.label = "Estimate Sample Size"
        self.description = (
            "Estimates the reference sample size needed for a "
            "statistically defensible accuracy assessment. Pick "
            "one of four methods: Congalton and Green's "
            "multinomial approach (Tortora 1978) as the worst "
            "case with no map proportions known, refined by the "
            "largest class proportion, or from per-class "
            "proportions with individual precision requirements "
            "-- each with the optional finite population "
            "correction -- or the Olofsson et al. (2014) sample "
            "size for a target standard error of overall "
            "accuracy from conjectured user's accuracies. "
            "Returns the recommended sample size as a derived "
            "output for ModelBuilder. A port of the classic "
            "extension's Sample Size tool; pair it with the "
            "Random Point Generator and Select Random Records "
            "tools to draw the design. Works at every license "
            "level.")
        self.category = "Ecological Analysis Tools"
        self.canRunInBackground = False

    def getParameterInfo(self):
        method = arcpy.Parameter(
            displayName="Estimation method",
            name="method", datatype="GPString",
            parameterType="Required", direction="Input")
        method.filter.type = "ValueList"
        method.filter.list = [
            self._M_WORST, self._M_MAXPROP, self._M_PERCLASS,
            self._M_TARGETSE]
        method.value = self._M_WORST
        n_classes = arcpy.Parameter(
            displayName="Number of map classes",
            name="n_classes", datatype="GPLong",
            parameterType="Optional", direction="Input")
        confidence = arcpy.Parameter(
            displayName="Confidence level (percent, 0 - 100)",
            name="confidence", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        confidence.value = 95.0
        precision = arcpy.Parameter(
            displayName="Desired precision (percent, 0 - 100)",
            name="precision", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        precision.value = 10.0
        max_prop = arcpy.Parameter(
            displayName="Largest class proportion (percent, "
                        "0 - 100)",
            name="max_prop", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        class_table = arcpy.Parameter(
            displayName="Per-class proportions and required "
                        "precisions (one row per class)",
            name="class_table", datatype="GPValueTable",
            parameterType="Optional", direction="Input")
        class_table.columns = [
            ["GPString", "Class"],
            ["GPDouble", "Proportion (percent, 0 - 100)"],
            ["GPDouble", "Required precision (percent, "
                         "0 - 100)"]]
        ua_table = arcpy.Parameter(
            displayName="Per-class proportions and conjectured "
                        "user's accuracies (one row per class)",
            name="ua_table", datatype="GPValueTable",
            parameterType="Optional", direction="Input")
        ua_table.columns = [
            ["GPString", "Class"],
            ["GPDouble", "Proportion (percent, 0 - 100)"],
            ["GPDouble", "Conjectured user's accuracy "
                         "(percent, 0 - 100)"]]
        population = arcpy.Parameter(
            displayName="Finite population size (optional)",
            name="population", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        target_se = arcpy.Parameter(
            displayName="Target standard error of overall "
                        "accuracy (percent, 0 - 100; e.g. 1)",
            name="target_se", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        out_report = arcpy.Parameter(
            displayName="Output report file (optional)",
            name="out_report", datatype="DEFile",
            parameterType="Optional", direction="Output")
        out_report.filter.list = ["txt"]
        out_n = arcpy.Parameter(
            displayName="Recommended sample size (derived)",
            name="out_n", datatype="GPLong",
            parameterType="Derived", direction="Output")
        return [method, n_classes, confidence, precision,
                max_prop, class_table, ua_table, population,
                target_se, out_report, out_n]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        m = P["method"].valueAsText or self._M_WORST
        per_class = m in (self._M_PERCLASS, self._M_TARGETSE)
        # Assign .enabled ONLY on a real change: re-assigning it on
        # every validation cycle makes Pro refresh the control, and
        # a value-table row being typed loses its uncommitted cells
        # (Jeff hit this tabbing through Options 3/4 rows).
        want = {"n_classes": not per_class,
                "confidence": m != self._M_TARGETSE,
                "precision": m in (self._M_WORST,
                                   self._M_MAXPROP),
                "max_prop": m == self._M_MAXPROP,
                "class_table": m == self._M_PERCLASS,
                "ua_table": m == self._M_TARGETSE,
                "population": m != self._M_TARGETSE,
                "target_se": m == self._M_TARGETSE}
        for name, w in want.items():
            if bool(P[name].enabled) != w:
                P[name].enabled = w
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        m = P["method"].valueAsText or self._M_WORST
        per_class = m in (self._M_PERCLASS, self._M_TARGETSE)
        n = P["n_classes"].value
        if not per_class and n is None:
            P["n_classes"].setErrorMessage(
                "This method needs the number of classes.")
        if P["n_classes"].enabled and n is not None and int(n) < 2:
            P["n_classes"].setErrorMessage(
                "Give at least two classes.")
        for tbl in ("class_table", "ua_table"):
            if not P[tbl].enabled:
                continue
            for r in (P[tbl].values or []):
                bad = None
                if r[1] in (None, "") or r[2] in (None, ""):
                    bad = ("Every row needs a class, a percentage, "
                           "and a second percentage.")
                elif not (0.0 < float(r[1]) < 100.0):
                    bad = ("Class percentages must lie between 0 "
                           "and 100 (exclusive).")
                elif not (0.0 < float(r[2]) < 100.0):
                    bad = ("The per-class precision / accuracy "
                           "must lie between 0 and 100 "
                           "(exclusive) -- a precision of 0 would "
                           "need an infinite sample.")
                if bad:
                    P[tbl].setErrorMessage(bad)
                    break
        if m == self._M_MAXPROP and P["max_prop"].value is None:
            P["max_prop"].setErrorMessage(
                "This method needs the largest class proportion.")
        if m == self._M_PERCLASS and not P["class_table"].values:
            P["class_table"].setErrorMessage(
                "This method needs one row per class.")
        if m == self._M_TARGETSE and not P["ua_table"].values:
            P["ua_table"].setErrorMessage(
                "This method needs one row per class.")
        if m == self._M_TARGETSE and P["target_se"].value is None:
            P["target_se"].setErrorMessage(
                "This method needs the target standard error.")
        for name in ("confidence", "precision", "max_prop",
                     "target_se"):
            v = P[name].value
            if (P[name].enabled and v is not None
                    and not (0.0 < float(v) < 100.0)):
                P[name].setErrorMessage(
                    "Give a percentage between 0 and 100 "
                    "(exclusive).")
        return

    def execute(self, parameters, messages):
        AA = accuracy_assessment
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(accuracy_assessment)
            P = {p.name: p for p in parameters}
            m = P["method"].valueAsText or self._M_WORST
            method = {
                self._M_WORST: AA.SIZE_WORST,
                self._M_MAXPROP: AA.SIZE_MAXPROP,
                self._M_PERCLASS: AA.SIZE_PERCLASS,
                self._M_TARGETSE: AA.SIZE_TARGETSE,
            }.get(m, AA.SIZE_WORST)
            src = ("ua_table" if method == AA.SIZE_TARGETSE
                   else "class_table")
            ct = None
            if P[src].values:
                ct = [(str(r[0]), float(r[1]) / 100.0,
                       float(r[2]) / 100.0)
                      for r in P[src].values]
            _lines, n_rec = accuracy_assessment.run_sample_size(
                (int(P["n_classes"].value)
                 if P["n_classes"].value is not None else None),
                conf=float(P["confidence"].value or 95.0) / 100.0,
                precision=float(P["precision"].value or 10.0)
                    / 100.0,
                method=method,
                max_prop=(float(P["max_prop"].value) / 100.0
                          if P["max_prop"].value is not None
                          else None),
                class_table=ct,
                population=P["population"].value,
                target_se=(float(P["target_se"].value) / 100.0
                           if P["target_se"].value is not None
                           else None),
                out_report=P["out_report"].valueAsText,
                messages=messages)
            P["out_n"].value = int(n_rec)
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class SpatiallyBalancedSample(object):
    """Spatially Balanced Sample (GRTS) -- Stevens & Olsen (2004)
    generalized random-tessellation stratified design. See
    ``grts_sampling.run_grts_sample``."""

    def __init__(self):
        self.label = "Spatially Balanced Sample (GRTS)"
        self.description = (
            "Selects a spatially balanced probability sample from a "
            "point, polyline, or polygon frame using the generalized "
            "random-tessellation stratified (GRTS) design of Stevens "
            "and Olsen (2004), as in the spsurvey R package: every "
            "location keeps its full, known inclusion probability "
            "(design-based inference intact), while each realized "
            "draw spreads over the frame the way pure randomness "
            "only promises on average. Supports stratification, "
            "unequal (PPS) probability from a weight field, legacy "
            "sites, a minimum distance between sites, and ordered "
            "replacement sites: output sites are written in reverse "
            "hierarchical order, so any leading run of SiteIDs is "
            "itself spatially balanced. Design weights ride along "
            "for Horvitz-Thompson estimation. Works at every "
            "license level.")
        self.category = "Geometric Tools"
        self.canRunInBackground = False

    def getParameterInfo(self):
        in_frame = arcpy.Parameter(
            displayName="Sampling frame (points, polylines, or "
                        "polygons; a layer's selection is honored)",
            name="in_frame", datatype="GPFeatureLayer",
            parameterType="Required", direction="Input")
        n_base = arcpy.Parameter(
            displayName="Number of base sites (the sample size)",
            name="n_base", datatype="GPLong",
            parameterType="Required", direction="Input")
        n_over = arcpy.Parameter(
            displayName="Number of replacement sites (optional; "
                        "drawn in the same design and used in "
                        "SiteID order)",
            name="n_over", datatype="GPLong",
            parameterType="Optional", direction="Input")
        stratum_field = arcpy.Parameter(
            displayName="Stratum field (optional; each stratum is "
                        "sampled independently)",
            name="stratum_field", datatype="Field",
            parameterType="Optional", direction="Input")
        stratum_field.parameterDependencies = ["in_frame"]
        stratum_field.filter.list = ["Short", "Long", "Text", "OID",
                                     "BigInteger"]
        alloc_method = arcpy.Parameter(
            displayName="Allocation of sites across the strata",
            name="alloc_method", datatype="GPString",
            parameterType="Optional", direction="Input")
        alloc_method.filter.type = "ValueList"
        alloc_method.filter.list = grts_sampling.ALLOC_METHODS
        alloc_method.value = grts_sampling.ALLOC_PROP
        aux_field = arcpy.Parameter(
            displayName="Unequal probability (PPS) weight field "
                        "(point frames only; optional)",
            name="aux_field", datatype="Field",
            parameterType="Optional", direction="Input")
        aux_field.parameterDependencies = ["in_frame"]
        aux_field.filter.list = ["Short", "Long", "Float", "Double",
                                 "BigInteger"]
        legacy_sites = arcpy.Parameter(
            displayName="Legacy sites (point frames only; existing "
                        "sites guaranteed into the sample; "
                        "optional)",
            name="legacy_sites", datatype="GPFeatureLayer",
            parameterType="Optional", direction="Input")
        min_spacing = arcpy.Parameter(
            displayName="Minimum distance between base sites "
                        "(optional)",
            name="min_spacing", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        linear_units = arcpy.Parameter(
            displayName="Units for the minimum distance",
            name="linear_units", datatype="GPString",
            parameterType="Optional", direction="Input")
        linear_units.filter.type = "ValueList"
        linear_units.filter.list = ["Meters", "Kilometers", "Feet",
                                    "Miles"]
        linear_units.value = "Meters"
        max_tries = arcpy.Parameter(
            displayName="Selection retries to satisfy the minimum "
                        "distance",
            name="max_tries", datatype="GPLong",
            parameterType="Optional", direction="Input",
            category="Advanced")
        max_tries.value = 10
        random_seed = arcpy.Parameter(
            displayName="Random seed (optional -- same seed, same "
                        "sites)",
            name="random_seed", datatype="GPLong",
            parameterType="Optional", direction="Input")
        out_fc = arcpy.Parameter(
            displayName="Output design sites",
            name="out_fc", datatype="DEFeatureClass",
            parameterType="Required", direction="Output")
        out_n = arcpy.Parameter(
            displayName="Total sites written (derived)",
            name="out_n", datatype="GPLong",
            parameterType="Derived", direction="Output")
        out_var_v = arcpy.Parameter(
            displayName="Spatial balance Var(v) of the base sites "
                        "(derived; 0 = perfectly balanced)",
            name="out_var_v", datatype="GPDouble",
            parameterType="Derived", direction="Output")
        out_pielou = arcpy.Parameter(
            displayName="Pielou evenness loss of the base sites "
                        "(derived; 0 = perfectly balanced)",
            name="out_pielou", datatype="GPDouble",
            parameterType="Derived", direction="Output")
        return [in_frame, n_base, n_over, stratum_field,
                alloc_method, aux_field, legacy_sites, min_spacing,
                linear_units, max_tries, random_seed, out_fc, out_n,
                out_var_v, out_pielou]

    def isLicensed(self):
        return True

    def _frame_kind(self, param):
        try:
            shp = str(arcpy.Describe(param.value
                                     or param.valueAsText).shapeType)
        except Exception:                                # noqa: BLE001
            return None
        return shp

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        shp = self._frame_kind(P["in_frame"]) \
            if P["in_frame"].valueAsText else None
        is_pt = shp in ("Point", "Multipoint")
        want = {"aux_field": bool(is_pt),
                "legacy_sites": bool(is_pt),
                "alloc_method": P["stratum_field"].valueAsText
                not in (None, ""),
                "linear_units": P["min_spacing"].value is not None,
                "max_tries": P["min_spacing"].value is not None}
        for name, w in want.items():
            if bool(P[name].enabled) != w:
                P[name].enabled = w
        # suggest-once output name (gated on hasBeenValidated per
        # the standing dialog rule; a cleared box stays cleared)
        if P["in_frame"].valueAsText \
                and not P["in_frame"].hasBeenValidated \
                and not P["out_fc"].valueAsText:
            try:
                base = os.path.splitext(os.path.basename(
                    arcpy.Describe(P["in_frame"].value
                                   or P["in_frame"].valueAsText)
                    .catalogPath))[0]
                ws = arcpy.env.workspace or arcpy.env.scratchGDB
                P["out_fc"].value = os.path.join(
                    ws, arcpy.ValidateTableName(base + "_GRTS", ws))
            except Exception:                            # noqa: BLE001
                pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        n = P["n_base"].value
        if n is not None and int(n) < 1:
            P["n_base"].setErrorMessage(
                "Give a base sample size of at least 1.")
        if P["n_over"].value is not None and int(P["n_over"].value) < 0:
            P["n_over"].setErrorMessage(
                "Replacement sites cannot be negative.")
        shp = self._frame_kind(P["in_frame"]) \
            if P["in_frame"].valueAsText else None
        if shp is not None and shp not in ("Point", "Multipoint",
                                           "Polyline", "Polygon"):
            P["in_frame"].setErrorMessage(
                "The sampling frame must be a point, polyline, or "
                "polygon feature class or layer.")
        if P["legacy_sites"].valueAsText:
            try:
                lshp = str(arcpy.Describe(
                    P["legacy_sites"].value
                    or P["legacy_sites"].valueAsText).shapeType)
                if lshp not in ("Point", "Multipoint"):
                    P["legacy_sites"].setErrorMessage(
                        "Legacy sites must be POINTS.")
            except Exception:                            # noqa: BLE001
                pass
        if P["min_spacing"].value is not None \
                and float(P["min_spacing"].value) <= 0:
            P["min_spacing"].setErrorMessage(
                "The minimum distance must be positive.")
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(grts_core)
            importlib.reload(grts_sampling)
            P = {p.name: p for p in parameters}
            out_path, total, var_v, pielou = \
                grts_sampling.run_grts_sample(
                in_frame=P["in_frame"].value
                or P["in_frame"].valueAsText,
                out_fc=P["out_fc"].valueAsText,
                n_base=P["n_base"].value,
                n_over=P["n_over"].value or 0,
                stratum_field=P["stratum_field"].valueAsText,
                alloc_method=P["alloc_method"].valueAsText,
                aux_field=(P["aux_field"].valueAsText
                           if P["aux_field"].enabled else None),
                legacy_sites=(P["legacy_sites"].value
                              or P["legacy_sites"].valueAsText
                              if P["legacy_sites"].enabled else None),
                min_spacing=P["min_spacing"].value,
                linear_units=P["linear_units"].valueAsText
                or "Meters",
                max_tries=P["max_tries"].value or 10,
                random_seed=P["random_seed"].value,
                messages=messages)
            P["out_n"].value = int(total)
            if var_v is not None:
                P["out_var_v"].value = float(var_v)
                P["out_pielou"].value = float(pielou)
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class EstimatedShortestPath(object):
    """Estimated Shortest Path through Points -- a short
    straight-line route through every input point. See
    ``route_survey.run_estimated_route``."""

    def __init__(self):
        self.label = "Estimated Shortest Path through Points"
        self.description = (
            "Orders a set of points into a short travel route -- a "
            "survey route you can load into a GPS. Three route "
            "types: a simple shortest path (the route starts and "
            "ends at whichever two input points give the shortest "
            "total), a round trip from a single start/end point "
            "(back to the truck), or a fixed start to a fixed end. "
            "Legs are straight lines between locations, NOT "
            "road-network routes. The solver is a polished "
            "traveling-salesperson heuristic (nearest-neighbor and "
            "cheapest-insertion constructions, 2-opt and Or-opt "
            "refinement), typically within a few percent of the "
            "true optimum, and deterministic. Outputs the route "
            "polyline and an optional copy of the points numbered "
            "in visit order. Works at every license level.")
        self.category = "Geometric Tools"
        self.canRunInBackground = False

    def getParameterInfo(self):
        in_points = arcpy.Parameter(
            displayName="Points to visit (a layer's selection is "
                        "honored)",
            name="in_points", datatype="GPFeatureLayer",
            parameterType="Required", direction="Input")
        mode = arcpy.Parameter(
            displayName="Route type",
            name="mode", datatype="GPString",
            parameterType="Required", direction="Input")
        mode.filter.type = "ValueList"
        mode.filter.list = route_survey.MODES
        mode.value = route_survey.MODE_SIMPLE
        loop_point = arcpy.Parameter(
            displayName="Start/end point (a single point, or a "
                        "single selected point)",
            name="loop_point", datatype="GPFeatureLayer",
            parameterType="Optional", direction="Input")
        start_point = arcpy.Parameter(
            displayName="Start point (a single point, or a single "
                        "selected point)",
            name="start_point", datatype="GPFeatureLayer",
            parameterType="Optional", direction="Input")
        end_point = arcpy.Parameter(
            displayName="End point (a single point, or a single "
                        "selected point)",
            name="end_point", datatype="GPFeatureLayer",
            parameterType="Optional", direction="Input")
        out_route = arcpy.Parameter(
            displayName="Output route polyline",
            name="out_route", datatype="DEFeatureClass",
            parameterType="Required", direction="Output")
        out_points = arcpy.Parameter(
            displayName="Output points numbered in visit order "
                        "(optional)",
            name="out_points", datatype="DEFeatureClass",
            parameterType="Optional", direction="Output")
        attempts = arcpy.Parameter(
            displayName="Extra randomized solver attempts (more = "
                        "sometimes slightly shorter routes, slower)",
            name="attempts", datatype="GPLong",
            parameterType="Optional", direction="Input",
            category="Advanced")
        attempts.value = 3
        out_n = arcpy.Parameter(
            displayName="Stops visited (derived)",
            name="out_n", datatype="GPLong",
            parameterType="Derived", direction="Output")
        out_length_km = arcpy.Parameter(
            displayName="Route length in kilometers (derived)",
            name="out_length_km", datatype="GPDouble",
            parameterType="Derived", direction="Output")
        return [in_points, mode, loop_point, start_point, end_point,
                out_route, out_points, attempts, out_n,
                out_length_km]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        m = route_survey.canon_mode(P["mode"].valueAsText)
        want = {"loop_point": m == route_survey.MODE_LOOP,
                "start_point": m == route_survey.MODE_TWO,
                "end_point": m == route_survey.MODE_TWO}
        for name, w in want.items():
            if bool(P[name].enabled) != w:
                P[name].enabled = w
        # suggest-once output name (hasBeenValidated per the
        # standing dialog rule; a cleared box stays cleared)
        if P["in_points"].valueAsText \
                and not P["in_points"].hasBeenValidated \
                and not P["out_route"].valueAsText:
            try:
                base = os.path.splitext(os.path.basename(
                    arcpy.Describe(P["in_points"].value
                                   or P["in_points"].valueAsText)
                    .catalogPath))[0]
                ws = arcpy.env.workspace or arcpy.env.scratchGDB
                P["out_route"].value = os.path.join(
                    ws, arcpy.ValidateTableName(base + "_Route", ws))
            except Exception:                            # noqa: BLE001
                pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        for name, label in (("in_points", "points to visit"),
                            ("loop_point", "start/end point"),
                            ("start_point", "start point"),
                            ("end_point", "end point")):
            if P[name].valueAsText and P[name].enabled:
                try:
                    shp = str(arcpy.Describe(
                        P[name].value
                        or P[name].valueAsText).shapeType)
                    if shp not in ("Point", "Multipoint"):
                        P[name].setErrorMessage(
                            "The {} must be POINTS.".format(label))
                except Exception:                        # noqa: BLE001
                    pass
        if P["attempts"].value is not None \
                and int(P["attempts"].value) < 0:
            P["attempts"].setErrorMessage(
                "Extra attempts cannot be negative.")
        if P["attempts"].value is not None \
                and int(P["attempts"].value) > 100:
            P["attempts"].setErrorMessage(
                "More than 100 extra attempts buys essentially "
                "nothing and can run for hours -- use 100 or "
                "fewer.")
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(route_core)
            importlib.reload(route_survey)
            P = {p.name: p for p in parameters}
            route_path, n_stops, length_km, _pts = \
                route_survey.run_estimated_route(
                    in_points=P["in_points"].value
                    or P["in_points"].valueAsText,
                    out_route=P["out_route"].valueAsText,
                    mode=P["mode"].valueAsText,
                    loop_point=(P["loop_point"].value
                                or P["loop_point"].valueAsText
                                if P["loop_point"].enabled else None),
                    start_point=(P["start_point"].value
                                 or P["start_point"].valueAsText
                                 if P["start_point"].enabled
                                 else None),
                    end_point=(P["end_point"].value
                               or P["end_point"].valueAsText
                               if P["end_point"].enabled else None),
                    out_points=P["out_points"].valueAsText,
                    attempts=P["attempts"].value
                    if P["attempts"].value is not None else 3,
                    messages=messages)
            P["out_n"].value = int(n_stops)
            P["out_length_km"].value = float(length_km)
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class SelectRandomRecords(object):
    """Select Random Records -- random / systematic selection of
    features or table rows. See
    ``select_random.run_select_random``."""

    def __init__(self):
        self.label = "Select Random Records"
        self.description = (
            "Randomly or systematically selects features or table "
            "rows, with ways to select that ArcGIS Pro's own random "
            "selection tools do not offer, and with no extension "
            "needed. Sample sizes: a fixed number, a "
            "percentage, a sample size calculated from a chosen "
            "confidence level and margin of error (finite-population "
            "corrected), a fixed number with "
            "selection probability proportional to geodesic area or "
            "length, or systematic selection (every Xth record with "
            "an optional random start, or all odd- or even-numbered "
            "records, walked in a sort-field order defaulting to the "
            "ObjectID). The four standard selection methods are "
            "offered; 'Add to the current selection' selects only from "
            "the currently unselected records, while 'Remove from' "
            "and 'Select subset from the current selection' treat "
            "the current selection as the population -- in every "
            "case before any calculation. An optional analysis "
            "extent restricts feature populations to features "
            "intersecting or entirely within it; an optional seed "
            "makes selections exactly reproducible. Works on feature "
            "layers and standalone tables at every license level.")
        self.category = "Data Tools"
        self.canRunInBackground = False

    def getParameterInfo(self):
        SR = select_random
        in_layer = arcpy.Parameter(
            displayName="Input layer or table view (a selection is "
                        "applied to it)",
            name="in_layer",
            datatype=["GPFeatureLayer", "GPTableView"],
            parameterType="Required", direction="Input")
        sample_method = arcpy.Parameter(
            displayName="Sampling method",
            name="sample_method", datatype="GPString",
            parameterType="Required", direction="Input")
        sample_method.filter.type = "ValueList"
        sample_method.filter.list = SR.SAMPLE_METHODS
        sample_method.value = SR.SAMPLE_METHODS[0]
        n_records = arcpy.Parameter(
            displayName="Number of records",
            name="n_records", datatype="GPLong",
            parameterType="Optional", direction="Input")
        percent = arcpy.Parameter(
            displayName="Percentage of records (0-100)",
            name="percent", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        confidence = arcpy.Parameter(
            displayName="Confidence level, percent",
            name="confidence", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        confidence.value = 95.0
        margin = arcpy.Parameter(
            displayName="Margin of error, percent",
            name="margin", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        margin.value = 5.0
        interval = arcpy.Parameter(
            displayName="Interval X (every Xth record)",
            name="interval", datatype="GPLong",
            parameterType="Optional", direction="Input")
        sort_field = arcpy.Parameter(
            displayName="Sort field (systematic methods walk this "
                        "order; defaults to the ObjectID field)",
            name="sort_field", datatype="Field",
            parameterType="Optional", direction="Input")
        sort_field.parameterDependencies = ["in_layer"]
        try:
            sort_field.filter.list = ["Short", "Long", "BigInteger",
                                      "OID", "Float", "Double",
                                      "Text", "Date"]
        except Exception:
            pass
        random_start = arcpy.Parameter(
            displayName="Random starting record (the first sample "
                        "falls within the first X records)",
            name="random_start", datatype="GPBoolean",
            parameterType="Optional", direction="Input")
        random_start.value = True
        selection_method = arcpy.Parameter(
            displayName="Selection method",
            name="selection_method", datatype="GPString",
            parameterType="Required", direction="Input")
        selection_method.filter.type = "ValueList"
        selection_method.filter.list = SR.SELECTION_METHODS
        selection_method.value = SR.SELECTION_METHODS[0]
        extent = arcpy.Parameter(
            displayName="Analysis extent (optional -- only features "
                        "in this area are considered)",
            name="extent", datatype="GPExtent",
            parameterType="Optional", direction="Input")
        boundary = arcpy.Parameter(
            displayName="Polygon analysis boundary (optional -- only "
                        "features in these polygons are considered; "
                        "a selection on the layer is honored)",
            name="boundary",
            datatype=["GPFeatureLayer", "DEFeatureClass"],
            parameterType="Optional", direction="Input")
        try:
            boundary.filter.list = ["Polygon"]
        except Exception:
            pass
        extent_relation = arcpy.Parameter(
            displayName="Features qualify when",
            name="extent_relation", datatype="GPString",
            parameterType="Optional", direction="Input")
        extent_relation.filter.type = "ValueList"
        extent_relation.filter.list = SR.EXTENT_RELATIONS
        extent_relation.value = SR.EXTENT_RELATIONS[0]
        random_seed = arcpy.Parameter(
            displayName="Random seed (optional -- same seed, same "
                        "selection)",
            name="random_seed", datatype="GPLong",
            parameterType="Optional", direction="Input")
        out_layer = arcpy.Parameter(
            displayName="Updated input (with the selection applied)",
            name="out_layer",
            datatype=["GPFeatureLayer", "GPTableView"],
            parameterType="Derived", direction="Output")
        return [in_layer, sample_method, n_records, percent,
                confidence, margin, interval, sort_field,
                random_start, selection_method, extent, boundary,
                extent_relation, random_seed, out_layer]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        SR = select_random
        method = SR.canon_sample(P["sample_method"].valueAsText) \
            or SR.METHOD_FIXED
        systematic = method in (SR.METHOD_EVERY_X, SR.METHOD_ODD,
                                SR.METHOD_EVEN)
        P["n_records"].enabled = method in (SR.METHOD_FIXED,
                                            SR.METHOD_PPS)
        P["percent"].enabled = method == SR.METHOD_PERCENT
        P["confidence"].enabled = method == SR.METHOD_AUTO
        P["margin"].enabled = method == SR.METHOD_AUTO
        P["interval"].enabled = method == SR.METHOD_EVERY_X
        P["random_start"].enabled = method == SR.METHOD_EVERY_X
        P["sort_field"].enabled = systematic
        is_features = True
        if P["in_layer"].valueAsText:
            try:
                is_features = bool(getattr(
                    arcpy.Describe(P["in_layer"].value
                                   or P["in_layer"].valueAsText),
                    "shapeType", ""))
            except Exception:
                pass
        # tables have no geography: the whole spatial-restriction
        # section disappears rather than warning it will be ignored
        P["extent"].enabled = is_features
        P["boundary"].enabled = is_features
        P["extent_relation"].enabled = is_features \
            and (P["extent"].valueAsText not in (None, "")
                 or P["boundary"].valueAsText not in (None, ""))
        # default the sort field to the input's ObjectID field the
        # moment the systematic methods can use it
        if systematic and not P["sort_field"].valueAsText \
                and P["in_layer"].valueAsText:
            try:
                P["sort_field"].value = arcpy.Describe(
                    P["in_layer"].value
                    or P["in_layer"].valueAsText).oidFieldName
            except Exception:
                pass
        # a DISABLED Field param is HIDDEN by Pro yet its stale value
        # still fails dependency validation -- empty it (standing rule)
        if not P["sort_field"].enabled and P["sort_field"].valueAsText:
            P["sort_field"].value = None
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        SR = select_random
        method = SR.canon_sample(P["sample_method"].valueAsText) \
            or SR.METHOD_FIXED
        if P["n_records"].enabled and P["n_records"].value is not None \
                and int(P["n_records"].value) <= 0:
            P["n_records"].setErrorMessage(
                "Give a number of records greater than zero.")
        if P["percent"].enabled and P["percent"].value is not None \
                and not 0 < float(P["percent"].value) <= 100:
            P["percent"].setErrorMessage(
                "Give a percentage between 0 and 100.")
        for nm in ("confidence", "margin"):
            if P[nm].enabled and P[nm].value is not None \
                    and not 0 < float(P[nm].value) < 100:
                P[nm].setErrorMessage(
                    "Give a percentage between 0 and 100 "
                    "(exclusive).")
        if P["interval"].enabled and P["interval"].value is not None \
                and int(P["interval"].value) <= 0:
            P["interval"].setErrorMessage(
                "Give an interval greater than zero.")
        v = P["in_layer"]
        if v.valueAsText:
            try:
                d = arcpy.Describe(v.value or v.valueAsText)
                dt = getattr(d, "dataType", "")
                if dt not in ("FeatureLayer", "TableView", "Layer"):
                    v.setWarningMessage(
                        "This input is a dataset path, not a layer -- "
                        "the selection would not be visible anywhere. "
                        "Add it to the map and pick the layer.")
                if method == SR.METHOD_PPS and getattr(
                        d, "shapeType", "") not in ("Polygon",
                                                    "Polyline"):
                    P["sample_method"].setErrorMessage(
                        "Probability proportional to area / length "
                        "needs a polygon or polyline layer.")
            except Exception:
                pass
        b = P["boundary"]
        if b.enabled and b.valueAsText:
            try:
                st = arcpy.Describe(b.value or b.valueAsText).shapeType
                if st != "Polygon":
                    b.setErrorMessage(
                        "The analysis boundary must be a POLYGON "
                        "feature class (this input is {}).".format(st))
            except Exception:
                pass
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(select_random)
            P = {p.name: p for p in parameters}
            select_random.run_select_random(
                in_layer=P["in_layer"].value
                    or P["in_layer"].valueAsText,
                sample_method=P["sample_method"].valueAsText,
                n_records=P["n_records"].value,
                percent=P["percent"].value,
                confidence=P["confidence"].value
                    if P["confidence"].value is not None else 95.0,
                margin=P["margin"].value
                    if P["margin"].value is not None else 5.0,
                interval=P["interval"].value,
                sort_field=P["sort_field"].valueAsText,
                random_start=bool(P["random_start"].value),
                selection_method=P["selection_method"].valueAsText,
                extent=_extent_arg(P["extent"]),
                boundary=P["boundary"].value
                    or P["boundary"].valueAsText,
                extent_relation=P["extent_relation"].valueAsText,
                random_seed=P["random_seed"].value,
                messages=messages)
            P["out_layer"].value = P["in_layer"].valueAsText
        except arcpy.ExecuteError as e:
            # Clean, expected failure (bad input, a validation check that
            # correctly caught something -- not a code bug). e's message
            # is exactly the text the raising code wrote. Re-post it and
            # return, rather than re-raise: letting the exception escape
            # execute() is what makes arcgisscripting wrap it in a raw
            # Python "Traceback (most recent call last):" dump, which
            # alarms the user and implies a bug that isn't there (Jeff,
            # 2026-09-10). Posting an ERROR-severity message and
            # returning cleanly still fails the tool correctly.
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
            # error_report.report already posted a full, readable
            # traceback (traceback.format_exc()). Don't also raise here
            # -- that would escape execute() and get a SECOND, raw
            # traceback appended by arcgisscripting, redundant with the
            # one above and pointing at this line instead of the real
            # failure.


class ConvertFieldUnits(object):
    """Convert Field Units -- converts every value of a numeric field from
    one measurement unit to another, with the Unit Converter's catalog. See
    ``unit_converter.run_convert_field``."""

    def __init__(self):
        self.label = "Convert Field Units"
        self.description = (
            "Converts every value of a numeric field from one measurement "
            "unit to another, into a new field or in place, with the Unit "
            "Converter's catalog of more than 1,200 units in 23 measurement "
            "classes (length, area, volume, flow, weight and mass, force, "
            "speed, time, energy, pressure, power, temperature, angles and "
            "slope, circles, tree diameters and basal area, counts, volumes "
            "and masses per area, density, fire intensity and heat, and "
            "animal unit months) plus any units of your own added in the Unit Converter "
            "window. A layer or table view converts only the records it "
            "shows: its selection and definition query are honored. Works "
            "at every license level.")
        self.category = "Data Tools"
        self.canRunInBackground = False

    def getParameterInfo(self):
        in_table = arcpy.Parameter(
            displayName="Input table or layer", name="in_table",
            datatype=["GPTableView", "GPFeatureLayer", "DETable", "DEFeatureClass"],
            parameterType="Required", direction="Input")
        in_field = arcpy.Parameter(
            displayName="Field to convert", name="in_field", datatype="Field",
            parameterType="Required", direction="Input")
        in_field.parameterDependencies = [in_table.name]
        in_field.filter.list = ["Short", "Long", "BigInteger", "Float", "Double"]
        unit_class = arcpy.Parameter(
            displayName="Measurement class", name="unit_class", datatype="GPString",
            parameterType="Optional", direction="Input")
        unit_class.filter.type = "ValueList"
        from_unit = arcpy.Parameter(
            displayName="From unit (the units the field holds now)", name="from_unit",
            datatype="GPString", parameterType="Required", direction="Input")
        from_unit.filter.type = "ValueList"
        to_unit = arcpy.Parameter(
            displayName="To unit", name="to_unit", datatype="GPString",
            parameterType="Required", direction="Input")
        to_unit.filter.type = "ValueList"
        out_field = arcpy.Parameter(
            displayName="Output field name (a new field, or the input field to convert in place)",
            name="out_field", datatype="GPString", parameterType="Optional", direction="Input")
        out_table = arcpy.Parameter(
            displayName="Updated table", name="out_table", datatype="GPTableView",
            parameterType="Derived", direction="Output")
        out_table.parameterDependencies = [in_table.name]
        try:
            cat = unit_converter.load_catalog()
            unit_class.filter.list = cat.class_names()
            names = [u.name for u in cat.units_in()]
            from_unit.filter.list = names
            to_unit.filter.list = names
        except Exception:
            pass
        return [in_table, in_field, unit_class, from_unit, to_unit, out_field, out_table]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        try:
            cat = unit_converter.load_catalog()
        except Exception:
            return
        P["unit_class"].filter.list = cat.class_names()
        cls = P["unit_class"].valueAsText
        # choosing a unit with no class chosen sets the class
        if not cls:
            for nm in ("from_unit", "to_unit"):
                u = cat.find(P[nm].valueAsText)
                if u is not None:
                    P["unit_class"].value = u.cls
                    cls = u.cls
                    break
        names = [u.name for u in cat.units_in(cls)]
        P["from_unit"].filter.list = names
        P["to_unit"].filter.list = names
        # suggest an output field name once, when the field or the TO unit changes
        if (P["in_field"].valueAsText and P["to_unit"].valueAsText
                and (not P["in_field"].hasBeenValidated or not P["to_unit"].hasBeenValidated)
                and not P["out_field"].altered):
            dbf = False
            try:
                dbf = unit_converter._is_dbf_target(P["in_table"].value or P["in_table"].valueAsText)
            except Exception:
                pass
            P["out_field"].value = unit_converter.suggest_field_name(
                P["in_field"].valueAsText, P["to_unit"].valueAsText, dbf)
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        try:
            cat = unit_converter.load_catalog()
        except Exception:
            return
        ua, ub = cat.find(P["from_unit"].valueAsText), cat.find(P["to_unit"].valueAsText)
        if ua is not None and ub is not None and ua.cls.lower() != ub.cls.lower():
            P["to_unit"].setErrorMessage(
                "'%s' is a unit of %s, but '%s' is a unit of %s. Choose two units of the same "
                "measurement class." % (ua.name, ua.cls, ub.name, ub.cls))
        if (P["out_field"].valueAsText and P["in_field"].valueAsText
                and P["out_field"].valueAsText.lower() == P["in_field"].valueAsText.lower()):
            P["out_field"].setWarningMessage(
                "The values of the input field will be replaced by the converted values.")
        return

    def execute(self, parameters, messages):
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(unit_converter)
            P = {p.name: p for p in parameters}
            table = P["in_table"].value or P["in_table"].valueAsText
            unit_converter.run_convert_field(
                table, P["in_field"].valueAsText, P["from_unit"].valueAsText,
                P["to_unit"].valueAsText, P["out_field"].valueAsText, messages=messages)
            P["out_table"].value = P["in_table"].valueAsText
        except arcpy.ExecuteError as e:
            # a clean, expected failure: post it without a traceback (see
            # SelectRandomRecords.execute)
            messages.addErrorMessage(str(e))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)


# ===========================================================================
#  Crop plot design tools (CropCentric port) -- see crop_plots.py
# ===========================================================================
_CROP_UNITS = ["Meters", "Feet", "US survey feet", "Yards", "Kilometers",
               "Miles"]


def _crop_units_param(name, label, default="Meters"):
    p = arcpy.Parameter(displayName=label, name=name, datatype="GPString",
                        parameterType="Optional", direction="Input")
    p.filter.type = "ValueList"
    p.filter.list = list(_CROP_UNITS)
    p.value = default
    return p


def _crop_error_boundary(tool, parameters, messages, body):
    """Shared execute wrapper: clean failures without tracebacks, bugs
    with the full report (see VoronoiPolygons.execute)."""
    try:
        _scripting_hint(messages, type(tool).__name__)
        importlib.reload(crop_plots)
        body()
    except arcpy.ExecuteError as e:
        messages.addErrorMessage(str(e))
    except Exception:
        importlib.reload(error_report)
        error_report.report(messages, tool.label, parameters)


class PlotDesigner(object):
    """Plot Designer -- a replicated block of rectangular research plots
    with randomized rates. See ``crop_plots.run_plot_designer``."""

    def __init__(self):
        self.label = "Plot Designer"
        self.description = (
            "Lays out a block of rectangular research plots -- so many plots "
            "end to end along a plot direction and so many side by side "
            "across it, each of a given length and width -- and repeats the "
            "block for every replication, assigning the rate values to the "
            "plots in a fresh random order each time. The block starts at an "
            "anchor point (the back-left corner of the first plot, facing "
            "along the direction) that you type or, in the Plot Designer "
            "window, click on the map; the direction can be drawn on the map "
            "to match a fenceline. Distances are geodesic-true. Writes the "
            "plot polygons and, optionally, their center points and long-axis "
            "centerlines, each carrying Rep, Plot, Plot_ID and Rate. A port "
            "of the CropCentric Plot Designer (Jenness and Wiebers 2018). "
            "Works at every license level.")
        self.category = "Geometric Tools\\Crop Plot Design Tools"
        self.canRunInBackground = False
        self._auto_out = None

    def getParameterInfo(self):
        out_fc = arcpy.Parameter(
            displayName="Output plot polygons", name="out_fc",
            datatype="DEFeatureClass", parameterType="Required",
            direction="Output")
        long_edge = arcpy.Parameter(
            displayName="Plot length (along the plot direction)",
            name="long_edge", datatype="GPDouble", parameterType="Required",
            direction="Input")
        long_edge.value = 40.0
        short_edge = arcpy.Parameter(
            displayName="Plot width (across the plot direction)",
            name="short_edge", datatype="GPDouble", parameterType="Required",
            direction="Input")
        short_edge.value = 20.0
        units = _crop_units_param("units", "Units of the plot length, width "
                                           "and gap")
        bearing = arcpy.Parameter(
            displayName="Plot direction (bearing in degrees clockwise from "
                        "north)",
            name="bearing", datatype="GPDouble", parameterType="Required",
            direction="Input")
        bearing.value = 0.0
        n_long = arcpy.Parameter(
            displayName="Plots along the direction (end to end)",
            name="n_long", datatype="GPLong", parameterType="Required",
            direction="Input")
        n_long.value = 2
        n_short = arcpy.Parameter(
            displayName="Plots across the direction (side by side)",
            name="n_short", datatype="GPLong", parameterType="Required",
            direction="Input")
        n_short.value = 2
        rates = arcpy.Parameter(
            displayName="Rate values, one per plot, separated by commas",
            name="rates", datatype="GPString", parameterType="Required",
            direction="Input")
        rates.value = "0, 50, 100, 150"
        n_reps = arcpy.Parameter(
            displayName="Replications", name="n_reps", datatype="GPLong",
            parameterType="Required", direction="Input")
        n_reps.value = 4
        field_layer = arcpy.Parameter(
            displayName="Field polygon layer (optional; supplies the "
                        "coordinate system and a default anchor)",
            name="field_layer", datatype=["GPFeatureLayer", "DEFeatureClass"],
            parameterType="Optional", direction="Input")
        try:
            field_layer.filter.list = ["Polygon"]
        except Exception:
            pass
        cat = "Anchor point (the back-left corner of the first plot)"
        anchor_x = arcpy.Parameter(
            displayName="Anchor X", name="anchor_x", datatype="GPDouble",
            parameterType="Optional", direction="Input", category=cat)
        anchor_y = arcpy.Parameter(
            displayName="Anchor Y", name="anchor_y", datatype="GPDouble",
            parameterType="Optional", direction="Input", category=cat)
        anchor_cs = arcpy.Parameter(
            displayName="Coordinate system of the anchor (default: the "
                        "field layer's, else the output's)",
            name="anchor_cs", datatype="GPCoordinateSystem",
            parameterType="Optional", direction="Input", category=cat)
        cat2 = "Replication layout"
        rep_layout = arcpy.Parameter(
            displayName="Arrange the replications", name="rep_layout",
            datatype="GPString", parameterType="Optional", direction="Input",
            category=cat2)
        rep_layout.filter.type = "ValueList"
        rep_layout.filter.list = list(crop_plots.REP_LAYOUTS)
        rep_layout.value = crop_plots.REP_LAYOUTS[0]
        rep_gap = arcpy.Parameter(
            displayName="Gap between replications (in the units above)",
            name="rep_gap", datatype="GPDouble", parameterType="Optional",
            direction="Input", category=cat2)
        rep_gap.value = 0.0
        cat3 = "Optional outputs"
        out_points = arcpy.Parameter(
            displayName="Output plot center points", name="out_points",
            datatype="DEFeatureClass", parameterType="Optional",
            direction="Output", category=cat3)
        out_lines = arcpy.Parameter(
            displayName="Output plot centerlines (along the long edge)",
            name="out_lines", datatype="DEFeatureClass",
            parameterType="Optional", direction="Output", category=cat3)
        seed = arcpy.Parameter(
            displayName="Random seed (optional; repeats the same rate order)",
            name="seed", datatype="GPLong", parameterType="Optional",
            direction="Input", category=cat3)
        return [out_fc, long_edge, short_edge, units, bearing, n_long,
                n_short, rates, n_reps, field_layer, anchor_x, anchor_y,
                anchor_cs, rep_layout, rep_gap, out_points, out_lines, seed]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        fl, outp = P["field_layer"], P["out_fc"]
        if fl.valueAsText and not fl.hasBeenValidated:
            if not outp.altered or outp.valueAsText == self._auto_out:
                try:
                    src = arcpy.Describe(fl.value or fl.valueAsText).catalogPath
                    base = _legalize(os.path.splitext(
                        os.path.basename(src))[0] + "_Plots")
                    ws = arcpy.env.workspace or os.path.dirname(src)
                    sug = _unique_name(base, ws)
                    outp.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        try:
            n = int(P["n_long"].value or 0) * int(P["n_short"].value or 0)
            vals = crop_plots.parse_rates(P["rates"].valueAsText)
            if n > 0 and vals and len(vals) != n:
                P["rates"].setErrorMessage(
                    "{} rate value(s) given, but each replication has {} "
                    "plots ({} along x {} across): give exactly one rate per "
                    "plot.".format(len(vals), n, P["n_long"].value,
                                   P["n_short"].value))
        except arcpy.ExecuteError as e:
            P["rates"].setErrorMessage(str(e))
        except Exception:
            pass
        for nm in ("long_edge", "short_edge"):
            if P[nm].value is not None and float(P[nm].value) <= 0:
                P[nm].setErrorMessage("Must be a positive distance.")
        for nm in ("n_long", "n_short", "n_reps"):
            if P[nm].value is not None and int(P[nm].value) < 1:
                P[nm].setErrorMessage("Must be at least 1.")
        ax, ay = P["anchor_x"], P["anchor_y"]
        if (ax.valueAsText or ay.valueAsText) and not (ax.valueAsText and ay.valueAsText):
            (ay if ax.valueAsText else ax).setErrorMessage(
                "Give both the anchor X and the anchor Y.")
        if not (ax.valueAsText or ay.valueAsText) and not P["field_layer"].valueAsText:
            P["field_layer"].setErrorMessage(
                "Give a field layer, or an anchor point under 'Anchor point'.")
        return

    def execute(self, parameters, messages):
        P = {p.name: p for p in parameters}

        def body():
            cs = P["anchor_cs"].valueAsText
            crop_plots.run_plot_designer(
                P["out_fc"].valueAsText, P["long_edge"].value,
                P["short_edge"].value, P["units"].valueAsText,
                P["bearing"].value, P["n_long"].value, P["n_short"].value,
                P["rates"].valueAsText, P["n_reps"].value,
                field_layer=P["field_layer"].value or P["field_layer"].valueAsText,
                anchor_x=P["anchor_x"].value, anchor_y=P["anchor_y"].value,
                anchor_sr=cs or None,
                rep_layout=P["rep_layout"].valueAsText,
                rep_gap=P["rep_gap"].value or 0.0,
                out_points=P["out_points"].valueAsText or None,
                out_lines=P["out_lines"].valueAsText or None,
                seed=P["seed"].value, messages=messages)
        _crop_error_boundary(self, parameters, messages, body)


class CreateArrayAlongAxes(object):
    """Create Array along Axes -- copies of the input features stepped along
    one or two axes. See ``crop_plots.run_create_array``."""

    def __init__(self):
        self.label = "Create Array along Axes"
        self.description = (
            "Copies the input features (a layer's selection is honored) along "
            "an axis -- so many copies forward and so many backward -- and "
            "optionally along a second axis to the right and left, each step "
            "being the features' own extent along that axis plus a separation "
            "distance, so the copies in a row never overlap (rows along a second "
            "axis can, when the angle between the axes is narrow). The copies can be "
            "clipped to selected polygons, and written as a feature class "
            "and/or added to the map as graphics. In the Create Array along "
            "Axes window the source is a selected graphic and the axes are "
            "drawn on the map with a live preview. A port of the CropCentric "
            "Create Graphic Array tool (Jenness and Wiebers 2018). Works at "
            "every license level.")
        self.category = "Geometric Tools\\Crop Plot Design Tools"
        self.canRunInBackground = False
        self._auto_out = None

    def getParameterInfo(self):
        in_features = arcpy.Parameter(
            displayName="Input features (selection honored) or graphics layer",
            name="in_features",
            datatype=["GPFeatureLayer", "DEFeatureClass", "GPGraphicsLayer"],
            parameterType="Optional", direction="Input")
        bearing1 = arcpy.Parameter(
            displayName="Axis 1 bearing (degrees clockwise from north)",
            name="bearing1", datatype="GPDouble", parameterType="Required",
            direction="Input")
        bearing1.value = 90.0
        gap1 = arcpy.Parameter(
            displayName="Separation between copies along axis 1",
            name="gap1", datatype="GPDouble", parameterType="Required",
            direction="Input")
        gap1.value = 0.0
        units1 = _crop_units_param("units1", "Units of the separations")
        n_forward = arcpy.Parameter(
            displayName="Copies forward along axis 1 (not counting the "
                        "original)",
            name="n_forward", datatype="GPLong", parameterType="Required",
            direction="Input")
        n_forward.value = 3
        n_back = arcpy.Parameter(
            displayName="Copies backward along axis 1",
            name="n_back", datatype="GPLong", parameterType="Required",
            direction="Input")
        n_back.value = 0
        out_fc = arcpy.Parameter(
            displayName="Output feature class (optional when adding graphics)",
            name="out_fc", datatype="DEFeatureClass",
            parameterType="Optional", direction="Output")
        cat = "Axis 2 (optional)"
        bearing2 = arcpy.Parameter(
            displayName="Axis 2 bearing (default: axis 1 + 90 degrees)",
            name="bearing2", datatype="GPDouble", parameterType="Optional",
            direction="Input", category=cat)
        gap2 = arcpy.Parameter(
            displayName="Separation between copies along axis 2",
            name="gap2", datatype="GPDouble", parameterType="Optional",
            direction="Input", category=cat)
        gap2.value = 0.0
        n_right = arcpy.Parameter(
            displayName="Copies to the right along axis 2",
            name="n_right", datatype="GPLong", parameterType="Optional",
            direction="Input", category=cat)
        n_right.value = 0
        n_left = arcpy.Parameter(
            displayName="Copies to the left along axis 2",
            name="n_left", datatype="GPLong", parameterType="Optional",
            direction="Input", category=cat)
        n_left.value = 0
        cat2 = "Clip and graphics"
        clip_features = arcpy.Parameter(
            displayName="Clip the copies to these polygons (selection "
                        "honored)",
            name="clip_features", datatype=["GPFeatureLayer", "DEFeatureClass"],
            parameterType="Optional", direction="Input", category=cat2)
        try:
            clip_features.filter.list = ["Polygon"]
        except Exception:
            pass
        to_graphics = arcpy.Parameter(
            displayName="Also add the copies to the map as graphics",
            name="to_graphics", datatype="GPBoolean",
            parameterType="Optional", direction="Input", category=cat2)
        to_graphics.value = False
        in_geometry = arcpy.Parameter(
            displayName="Source geometry as Esri JSON (used by the window "
                        "instead of input features)",
            name="in_geometry", datatype="GPString",
            parameterType="Optional", direction="Input", category=cat2)
        return [in_features, bearing1, gap1, units1, n_forward, n_back,
                out_fc, bearing2, gap2, n_right, n_left, clip_features,
                to_graphics, in_geometry]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        inp, outp = P["in_features"], P["out_fc"]
        if inp.valueAsText and not inp.hasBeenValidated:
            if not outp.altered or outp.valueAsText == self._auto_out:
                try:
                    src = arcpy.Describe(inp.value or inp.valueAsText).catalogPath
                    base = _legalize(os.path.splitext(
                        os.path.basename(src))[0] + "_Array")
                    ws = arcpy.env.workspace or os.path.dirname(src)
                    sug = _unique_name(base, ws)
                    outp.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        if not P["in_features"].valueAsText and not P["in_geometry"].valueAsText:
            P["in_features"].setErrorMessage(
                "Choose the features to copy (or run from the Create Array "
                "along Axes window with a selected graphic).")
        if not P["out_fc"].valueAsText and not P["to_graphics"].value:
            P["out_fc"].setErrorMessage(
                "Give an output feature class, or check 'add the copies to "
                "the map as graphics' (or both).")
        for nm in ("n_forward", "n_back", "n_right", "n_left"):
            if P[nm].value is not None and int(P[nm].value) < 0:
                P[nm].setErrorMessage("Cannot be negative.")
        if (P["n_forward"].value or 0) + (P["n_back"].value or 0) + \
                (P["n_right"].value or 0) + (P["n_left"].value or 0) == 0:
            P["n_forward"].setWarningMessage(
                "No copies requested: the output will hold only the "
                "original(s).")
        return

    def execute(self, parameters, messages):
        P = {p.name: p for p in parameters}

        def body():
            crop_plots.run_create_array(
                P["bearing1"].value, P["gap1"].value or 0.0,
                P["units1"].valueAsText, P["n_forward"].value or 0,
                P["n_back"].value or 0,
                in_features=P["in_features"].value or P["in_features"].valueAsText,
                in_geometry_json=P["in_geometry"].valueAsText or None,
                bearing2=P["bearing2"].value, gap2=P["gap2"].value or 0.0,
                units2=P["units1"].valueAsText,
                n_right=P["n_right"].value or 0, n_left=P["n_left"].value or 0,
                clip_features=P["clip_features"].value or P["clip_features"].valueAsText,
                out_fc=P["out_fc"].valueAsText or None,
                to_graphics=bool(P["to_graphics"].value), messages=messages)
        _crop_error_boundary(self, parameters, messages, body)


class FusePlotsAndField(object):
    """Fuse Plots and Field -- one prescription map from a field layer and a
    research-plot layer. See ``crop_plots.run_fuse``."""

    def __init__(self):
        self.label = "Fuse Plots and Field"
        self.description = (
            "Combines a field (boundary) polygon layer and a research-plot "
            "polygon layer into one feature class in which every piece of "
            "ground carries exactly one treatment rate. The research plot "
            "polygons themselves are cut out of the original field polygon, "
            "so there are no overlapping features. The plots carry their own "
            "treatment rate from their feature class, and the surrounding "
            "field either has a standard treatment rate applied or takes it "
            "from an existing field of the field feature class; plots made "
            "with the Plot Designer tool have their rates ready in its Rate "
            "field. Selections are honored on both layers. The output "
            "carries Rate, Source (Field or Plot), Plot_FID and Field_FID plus "
            "the plot layer's attributes. A port of the CropCentric Fuse Plot and "
            "Boundary Feature Class tool (Jenness and Wiebers 2018). Works at "
            "every license level.")
        self.category = "Geometric Tools\\Crop Plot Design Tools"
        self.canRunInBackground = False
        self._auto_out = None

    def getParameterInfo(self):
        field_layer = arcpy.Parameter(
            displayName="Field polygon layer", name="field_layer",
            datatype=["GPFeatureLayer", "DEFeatureClass"],
            parameterType="Required", direction="Input")
        plot_layer = arcpy.Parameter(
            displayName="Research plot polygon layer", name="plot_layer",
            datatype=["GPFeatureLayer", "DEFeatureClass"],
            parameterType="Required", direction="Input")
        for p in (field_layer, plot_layer):
            try:
                p.filter.list = ["Polygon"]
            except Exception:
                pass
        plot_rate_field = arcpy.Parameter(
            displayName="Plot rate field", name="plot_rate_field",
            datatype="Field", parameterType="Required", direction="Input")
        plot_rate_field.parameterDependencies = ["plot_layer"]
        plot_rate_field.filter.list = ["Short", "Long", "BigInteger", "Float",
                                       "Double"]
        out_fc = arcpy.Parameter(
            displayName="Output fused feature class", name="out_fc",
            datatype="DEFeatureClass", parameterType="Required",
            direction="Output")
        field_rate_field = arcpy.Parameter(
            displayName="Field rate field (optional)", name="field_rate_field",
            datatype="Field", parameterType="Optional", direction="Input")
        field_rate_field.parameterDependencies = ["field_layer"]
        field_rate_field.filter.list = ["Short", "Long", "BigInteger", "Float",
                                        "Double"]
        standard_rate = arcpy.Parameter(
            displayName="Standard rate for field ground (used where no field "
                        "rate field is given, or the field's rate is empty)",
            name="standard_rate", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        transfer = arcpy.Parameter(
            displayName="Copy the plot layer's attribute fields to the output",
            name="transfer_plot_fields", datatype="GPBoolean",
            parameterType="Optional", direction="Input")
        transfer.value = True
        return [field_layer, plot_layer, plot_rate_field, out_fc,
                field_rate_field, standard_rate, transfer]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        fl, outp = P["field_layer"], P["out_fc"]
        if fl.valueAsText and not fl.hasBeenValidated:
            if not outp.altered or outp.valueAsText == self._auto_out:
                try:
                    src = arcpy.Describe(fl.value or fl.valueAsText).catalogPath
                    base = _legalize(os.path.splitext(
                        os.path.basename(src))[0] + "_Fused")
                    ws = arcpy.env.workspace or os.path.dirname(src)
                    sug = _unique_name(base, ws)
                    outp.value = sug
                    self._auto_out = sug
                except Exception:
                    pass
        # a plot layer whose rate field is called Rate: pick it once
        pl, prf = P["plot_layer"], P["plot_rate_field"]
        if pl.valueAsText and not pl.hasBeenValidated and not prf.altered:
            try:
                for f in arcpy.ListFields(pl.value or pl.valueAsText):
                    if f.name.lower() == "rate" and f.type in (
                            "SmallInteger", "Integer", "BigInteger",
                            "Single", "Double"):
                        prf.value = f.name
                        break
            except Exception:
                pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        if not P["field_rate_field"].valueAsText and \
                P["standard_rate"].value is None:
            P["standard_rate"].setErrorMessage(
                "Give a standard rate for the field ground, or a field rate "
                "field (or both: the standard rate fills empty values).")
        fl, pl = P["field_layer"], P["plot_layer"]
        if fl.valueAsText and pl.valueAsText:
            try:
                a = arcpy.Describe(fl.value or fl.valueAsText).catalogPath
                b = arcpy.Describe(pl.value or pl.valueAsText).catalogPath
                if a.lower() == b.lower():
                    pl.setErrorMessage("The field layer and the plot layer "
                                       "are the same dataset.")
            except Exception:
                pass
        return

    def execute(self, parameters, messages):
        P = {p.name: p for p in parameters}

        def body():
            crop_plots.run_fuse(
                P["field_layer"].value or P["field_layer"].valueAsText,
                P["plot_layer"].value or P["plot_layer"].valueAsText,
                P["plot_rate_field"].valueAsText, P["out_fc"].valueAsText,
                field_rate_field=P["field_rate_field"].valueAsText or None,
                standard_rate=P["standard_rate"].value,
                transfer_plot_fields=bool(P["transfer_plot_fields"].value),
                messages=messages)
        _crop_error_boundary(self, parameters, messages, body)


class AddRandomNumbers(object):
    """Add Random Numbers -- fills a numeric field of the selected records.
    See ``crop_plots.run_add_random_numbers``."""

    def __init__(self):
        self.label = "Add Random Numbers"
        self.description = (
            "Fills a numeric field of a layer's or table's records -- only "
            "the selected records when there is a selection, and only the "
            "records a definition query shows -- with a constant, a random "
            "permutation of 1 to N (every record a different number: the "
            "classic way to assign treatments to plots at random), the same "
            "permutation repeated for each replicate (a case field groups "
            "the records and every group gets its own 1 to n -- made for a "
            "Plot Designer output), random "
            "integers within a range, random decimals between 0 and 1 or "
            "within a range, or draws from a normal distribution with a "
            "given mean and standard deviation. A missing field is created "
            "(integer or double precision as the values need). A seed makes "
            "the result repeatable. A port of the CropCentric Add Random "
            "Numbers tool (Jenness and Wiebers 2018). Works at every license "
            "level.")
        self.category = "Data Tools"
        self.canRunInBackground = False

    def getParameterInfo(self):
        in_table = arcpy.Parameter(
            displayName="Input table or layer (selection honored)",
            name="in_table",
            datatype=["GPTableView", "GPFeatureLayer", "DETable",
                      "DEFeatureClass"],
            parameterType="Required", direction="Input")
        field = arcpy.Parameter(
            displayName="Field to fill (pick a numeric field, or type a new "
                        "field name)",
            name="field", datatype="GPString", parameterType="Required",
            direction="Input")
        field.filter.type = "ValueList"
        field.filter.list = ["Treatment"]
        field.value = "Treatment"
        mode = arcpy.Parameter(
            displayName="Values to write", name="mode", datatype="GPString",
            parameterType="Required", direction="Input")
        mode.filter.type = "ValueList"
        mode.filter.list = list(crop_plots.MODES)
        mode.value = crop_plots.MODES[1]
        case_field = arcpy.Parameter(
            displayName="Case field (replicate; each group gets its own "
                        "permutation)",
            name="case_field", datatype="Field", parameterType="Optional",
            direction="Input")
        case_field.parameterDependencies = [in_table.name]
        constant = arcpy.Parameter(
            displayName="Constant value", name="constant", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        low = arcpy.Parameter(
            displayName="Lowest value of the range", name="low",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        high = arcpy.Parameter(
            displayName="Highest value of the range", name="high",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        mean = arcpy.Parameter(
            displayName="Mean of the normal distribution", name="mean",
            datatype="GPDouble", parameterType="Optional", direction="Input")
        sd = arcpy.Parameter(
            displayName="Standard deviation of the normal distribution",
            name="sd", datatype="GPDouble", parameterType="Optional",
            direction="Input")
        seed = arcpy.Parameter(
            displayName="Random seed (optional; repeats the same numbers)",
            name="seed", datatype="GPLong", parameterType="Optional",
            direction="Input")
        out_table = arcpy.Parameter(
            displayName="Updated table", name="out_table",
            datatype="GPTableView", parameterType="Derived",
            direction="Output")
        out_table.parameterDependencies = [in_table.name]
        return [in_table, field, mode, case_field, constant, low, high, mean,
                sd, seed, out_table]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        m = crop_plots.canon_mode(P["mode"].valueAsText)
        reps = m == crop_plots.MODE_PERMUTATION_REPS
        cf, t = P["case_field"], P["in_table"]
        # the field list: the input's writable numeric fields, plus whatever
        # the user typed (a new field name), so the value-list check passes
        f = P["field"]
        names = []
        if t.valueAsText:
            try:
                names = crop_plots.numeric_field_names(t.value or t.valueAsText)
            except Exception:
                names = []
        typed = (f.valueAsText or "").strip()
        if typed and typed not in names:
            names.append(typed)
        if not typed and "Treatment" not in names:
            names.append("Treatment")
        if list(f.filter.list) != names:
            f.filter.list = names
        cf.enabled = reps
        # suggest the Rep field of a Plot Designer output when the mode or
        # the input just changed (hasBeenValidated: suggest-once pattern)
        if reps and not cf.valueAsText and t.valueAsText and (
                not P["mode"].hasBeenValidated or not t.hasBeenValidated):
            try:
                names = {f.name.lower(): f.name
                         for f in arcpy.ListFields(t.value or t.valueAsText)}
                if "rep" in names:
                    cf.value = names["rep"]
            except Exception:
                pass
        P["constant"].enabled = m == crop_plots.MODE_CONSTANT
        rng = m in (crop_plots.MODE_INT_RANGE, crop_plots.MODE_DEC_RANGE)
        P["low"].enabled = rng
        P["high"].enabled = rng
        P["mean"].enabled = m == crop_plots.MODE_NORMAL
        P["sd"].enabled = m == crop_plots.MODE_NORMAL
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        m = crop_plots.canon_mode(P["mode"].valueAsText)
        if m == crop_plots.MODE_CONSTANT and P["constant"].value is None:
            P["constant"].setErrorMessage("Give the constant value.")
        if (m == crop_plots.MODE_PERMUTATION_REPS
                and not P["case_field"].valueAsText):
            P["case_field"].setErrorMessage(
                "Choose the case field that identifies the replicates (for "
                "example the Rep field of a Plot Designer output).")
        if m in (crop_plots.MODE_INT_RANGE, crop_plots.MODE_DEC_RANGE):
            for nm in ("low", "high"):
                if P[nm].value is None:
                    P[nm].setErrorMessage("Give the range.")
        if m == crop_plots.MODE_NORMAL:
            if P["mean"].value is None:
                P["mean"].setErrorMessage("Give the mean.")
            if P["sd"].value is None:
                P["sd"].setErrorMessage("Give the standard deviation.")
            elif float(P["sd"].value) < 0:
                P["sd"].setErrorMessage("Cannot be negative.")
        t, f = P["in_table"], P["field"]
        if t.valueAsText and f.valueAsText:
            try:
                kind, _n = crop_plots._field_kind(t.value or t.valueAsText,
                                                  f.valueAsText)
                if kind == "other":
                    f.setErrorMessage("'{}' is not a numeric field.".format(
                        f.valueAsText))
                elif kind == "int" and m in crop_plots.DECIMAL_MODES:
                    f.setErrorMessage(
                        "'{}' is an integer field; this mode writes decimals. "
                        "Choose a double-precision field or a new name."
                        .format(f.valueAsText))
                elif (kind == "int" and m == crop_plots.MODE_CONSTANT
                      and P["constant"].value is not None
                      and float(P["constant"].value)
                      != int(float(P["constant"].value))):
                    f.setErrorMessage(
                        "'{}' is an integer field; the constant {} has a "
                        "decimal part. Use a whole number, a double-precision "
                        "field or a new name.".format(
                            f.valueAsText, P["constant"].valueAsText))
                elif kind is None:
                    f.setWarningMessage(
                        "'{}' does not exist and will be created.".format(
                            f.valueAsText))
            except Exception:
                pass
        return

    def execute(self, parameters, messages):
        P = {p.name: p for p in parameters}

        def body():
            table = P["in_table"].value or P["in_table"].valueAsText
            crop_plots.run_add_random_numbers(
                table, P["field"].valueAsText, P["mode"].valueAsText,
                constant=P["constant"].value, low=P["low"].value,
                high=P["high"].value, mean=P["mean"].value, sd=P["sd"].value,
                seed=P["seed"].value, case_field=P["case_field"].valueAsText,
                messages=messages)
            P["out_table"].value = P["in_table"].valueAsText
        _crop_error_boundary(self, parameters, messages, body)


class GBIFSpeciesOccurrences(object):
    """GBIF Species Occurrences -- occurrence records from GBIF.org as
    points. See ``gbif_occurrences.run``. The GBIF Species Occurrences
    window runs this tool for its last step, so every run of the window
    leaves a Geoprocessing History entry."""

    def __init__(self):
        self.label = "GBIF Species Occurrences"
        self.description = (
            "Gets species occurrence records from the Global Biodiversity "
            "Information Facility (GBIF.org) and writes them as a point "
            "feature class, for the species or groups, study area, dates "
            "and kinds of record you choose. The records are fetched "
            "directly (up to 100,000), or through a GBIF download that "
            "GBIF prepares under your free account and that carries a DOI "
            "to cite, or from a download that already exists. This is the "
            "scripting form of the GBIF Species Occurrences window, "
            "which finds species by common name, lists the species and "
            "sources of an area, shows photographs, and then runs this "
            "tool. Works at every license level.")
        self.category = "Data Tools"
        self.canRunInBackground = False

    def getParameterInfo(self):
        G = gbif_occurrences
        taxa = arcpy.Parameter(
            displayName="Species or groups (scientific names or GBIF taxon "
                        "keys, separated by semicolons)",
            name="taxa", datatype="GPString", parameterType="Optional",
            direction="Input")
        study_area = arcpy.Parameter(
            displayName="Study area polygons (selection honored)",
            name="study_area", datatype=["GPFeatureLayer", "DEFeatureClass"],
            parameterType="Optional", direction="Input")
        try:
            study_area.filter.list = ["Polygon"]
        except Exception:
            pass
        extent = arcpy.Parameter(
            displayName="Or a rectangle as the study area",
            name="extent", datatype="GPExtent", parameterType="Optional",
            direction="Input")
        country = arcpy.Parameter(
            displayName="Country (two-letter code, such as US)",
            name="country", datatype="GPString", parameterType="Optional",
            direction="Input")
        state = arcpy.Parameter(
            displayName="State or province (exactly as the records spell "
                        "it, such as Arizona)",
            name="state_province", datatype="GPString",
            parameterType="Optional", direction="Input")
        no_coords = arcpy.Parameter(
            displayName="Also get records that have no coordinates",
            name="include_no_coordinates", datatype="GPBoolean",
            parameterType="Optional", direction="Input")
        no_coords.value = False
        year_from = arcpy.Parameter(
            displayName="First year", name="year_from", datatype="GPLong",
            parameterType="Optional", direction="Input")
        year_to = arcpy.Parameter(
            displayName="Last year", name="year_to", datatype="GPLong",
            parameterType="Optional", direction="Input")
        months = arcpy.Parameter(
            displayName="Months (empty for all)", name="months",
            datatype="GPLong", parameterType="Optional", direction="Input",
            multiValue=True)
        months.filter.type = "ValueList"
        months.filter.list = list(range(1, 13))
        kinds = arcpy.Parameter(
            displayName="Kinds of record", name="record_kinds",
            datatype="GPString", parameterType="Optional", direction="Input",
            multiValue=True)
        kinds.filter.type = "ValueList"
        kinds.filter.list = list(G.RECORD_KIND_NAMES)
        kinds.values = list(G.RECORD_KIND_DEFAULT)
        no_issues = arcpy.Parameter(
            displayName="Leave out records whose location GBIF flags as a "
                        "problem",
            name="exclude_location_problems", datatype="GPBoolean",
            parameterType="Optional", direction="Input")
        no_issues.value = True
        no_centroids = arcpy.Parameter(
            displayName="Leave out records placed at the center of a "
                        "country or region",
            name="exclude_centroids", datatype="GPBoolean",
            parameterType="Optional", direction="Input")
        no_centroids.value = True
        present = arcpy.Parameter(
            displayName="Presence records only", name="present_only",
            datatype="GPBoolean", parameterType="Optional",
            direction="Input")
        present.value = True
        no_nc = arcpy.Parameter(
            displayName="Leave out records licensed for non-commercial use "
                        "only (CC BY-NC)",
            name="exclude_noncommercial", datatype="GPBoolean",
            parameterType="Optional", direction="Input")
        no_nc.value = False
        images = arcpy.Parameter(
            displayName="Only records with a photograph",
            name="images_only", datatype="GPBoolean",
            parameterType="Optional", direction="Input")
        images.value = False
        uncert = arcpy.Parameter(
            displayName="Coordinate uncertainty no more than (meters)",
            name="max_uncertainty", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        excluded = arcpy.Parameter(
            displayName="Sources to leave out (GBIF dataset keys, "
                        "separated by semicolons)",
            name="excluded_sources", datatype="GPString",
            parameterType="Optional", direction="Input")
        method = arcpy.Parameter(
            displayName="How to get the records", name="method",
            datatype="GPString", parameterType="Required", direction="Input")
        method.filter.type = "ValueList"
        method.filter.list = list(G.METHODS)
        method.value = G.METHOD_FETCH
        existing = arcpy.Parameter(
            displayName="Existing download (its GBIF key, or the path of "
                        "its zip file)",
            name="existing_download", datatype="GPString",
            parameterType="Optional", direction="Input")
        max_wait = arcpy.Parameter(
            displayName="Longest wait for GBIF to prepare a download "
                        "(minutes)",
            name="max_wait_minutes", datatype="GPLong",
            parameterType="Optional", direction="Input")
        max_wait.value = 60
        out_fc = arcpy.Parameter(
            displayName="Output point feature class (in a file "
                        "geodatabase)",
            name="out_features", datatype="DEFeatureClass",
            parameterType="Required", direction="Output")
        out_key = arcpy.Parameter(
            displayName="GBIF download key", name="download_key",
            datatype="GPString", parameterType="Derived", direction="Output")
        out_doi = arcpy.Parameter(
            displayName="DOI of the download", name="download_doi",
            datatype="GPString", parameterType="Derived", direction="Output")
        out_zip = arcpy.Parameter(
            displayName="GBIF's original zip file", name="download_file",
            datatype="GPString", parameterType="Derived", direction="Output")
        for p in (country, state, no_coords):
            p.category = "Region and records without coordinates"
        for p in (year_from, year_to, months):
            p.category = "Dates"
        for p in (kinds, no_issues, no_centroids, present, no_nc, images,
                  uncert, excluded):
            p.category = "Which records"
        return [taxa, study_area, extent, country, state, no_coords,
                year_from, year_to, months, kinds, no_issues, no_centroids,
                present, no_nc, images, uncert, excluded, method, existing,
                max_wait, out_fc, out_key, out_doi, out_zip]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        G = gbif_occurrences
        m = P["method"].valueAsText or G.METHOD_FETCH
        P["max_wait_minutes"].enabled = m != G.METHOD_FETCH
        outp = P["out_features"]
        if not outp.altered and not outp.valueAsText:
            try:
                ws = arcpy.env.workspace
                if ws and mahalanobis.is_gdb_workspace(ws) \
                        and not mahalanobis.is_memory_workspace(ws):
                    outp.value = _unique_name("GBIF_occurrences", ws)
            except Exception:
                pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        G = gbif_occurrences
        m = P["method"].valueAsText or G.METHOD_FETCH
        ex = (P["existing_download"].valueAsText or "").strip()
        if m == G.METHOD_LOAD:
            if not ex:
                P["existing_download"].setErrorMessage(
                    "Give the download's GBIF key (such as "
                    "0012345-260101123456789) or the path of its zip file.")
            elif not G.KEY_RE.match(ex.strip('"')) \
                    and not os.path.isfile(ex.strip('"')):
                P["existing_download"].setErrorMessage(
                    "This is neither a GBIF download key (such as "
                    "0012345-260101123456789) nor the path of an existing "
                    "zip file.")
        elif ex:
            P["existing_download"].setErrorMessage(
                "An existing download is named, so choose the method \"{}\", "
                "or clear this box to ask GBIF for the records afresh."
                .format(G.METHOD_LOAD))
        if m == G.METHOD_DOWNLOAD and not G.stored_user_name():
            P["method"].setErrorMessage(
                "A GBIF download needs your GBIF account, and no sign-in is "
                "stored on this computer. Open the GBIF Species Occurrences "
                "window (Data Tools, Online Data), click Sign in on "
                "tab 4 and leave Remember checked. The tool reads the "
                "sign-in from Windows Credential Manager; it is never a "
                "parameter.")
        if P["study_area"].valueAsText and P["extent"].valueAsText:
            P["extent"].setErrorMessage(
                "Give a study area layer or a rectangle, not both.")
        if m != G.METHOD_LOAD and not (
                (P["taxa"].valueAsText or "").strip()
                or P["study_area"].valueAsText or P["extent"].valueAsText
                or (P["country"].valueAsText or "").strip()):
            P["taxa"].setErrorMessage(
                "Choose at least one species or group, a study area, or a "
                "country. With none of them, the request is every record "
                "GBIF holds.")
        c = (P["country"].valueAsText or "").strip()
        if c and not (len(c) == 2 and c.isalpha()):
            P["country"].setErrorMessage(
                "Give the two-letter country code, such as US, CA or MX.")
        y0, y1 = P["year_from"].value, P["year_to"].value
        for nm, y in (("year_from", y0), ("year_to", y1)):
            if y is not None and not (1500 <= int(y) <= 2200):
                P[nm].setErrorMessage("Give a year such as 1990.")
        if y0 is not None and y1 is not None and int(y0) > int(y1):
            P["year_to"].setErrorMessage(
                "The first year is later than the last year.")
        u = P["max_uncertainty"].value
        if u is not None and float(u) <= 0:
            P["max_uncertainty"].setErrorMessage(
                "Give a number of meters greater than zero, or leave empty.")
        w = P["max_wait_minutes"].value
        if w is not None and int(w) < 1:
            P["max_wait_minutes"].setErrorMessage("Give at least 1 minute.")
        if P["out_features"].valueAsText:
            why = G.check_output(P["out_features"].valueAsText)
            if why:
                P["out_features"].setErrorMessage(why)
        return

    def execute(self, parameters, messages):
        P = {p.name: p for p in parameters}
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(gbif_occurrences)
            G = gbif_occurrences
            layer = None
            area_words = None
            sa = P["study_area"]
            if sa.valueAsText:
                layer = sa.value or sa.valueAsText
                area_words = "the polygons of " + os.path.basename(
                    str(sa.valueAsText))
            ext = None
            if P["extent"].valueAsText:
                ext = _extent_arg(P["extent"])
                if not isinstance(ext, arcpy.Extent):
                    raise G.GbifError("The rectangle could not be read.")
                area_words = "a rectangle"
            mv = P["months"].values
            kv = P["record_kinds"].values
            out = G.run(
                P["out_features"].valueAsText,
                method=P["method"].valueAsText,
                taxa=P["taxa"].valueAsText,
                study_area=layer, extent=ext,
                country=P["country"].valueAsText,
                state_province=P["state_province"].valueAsText,
                include_no_coordinates=bool(
                    P["include_no_coordinates"].value),
                year_from=P["year_from"].value, year_to=P["year_to"].value,
                months=[int(v) for v in mv] if mv else [],
                record_kinds=[str(v) for v in kv] if kv else [],
                exclude_location_problems=bool(
                    P["exclude_location_problems"].value),
                exclude_centroids=bool(P["exclude_centroids"].value),
                present_only=bool(P["present_only"].value),
                exclude_noncommercial=bool(
                    P["exclude_noncommercial"].value),
                images_only=bool(P["images_only"].value),
                max_uncertainty_m=P["max_uncertainty"].value,
                excluded_sources=P["excluded_sources"].valueAsText,
                existing_download=P["existing_download"].valueAsText,
                max_wait_minutes=P["max_wait_minutes"].value or 60,
                messages=messages, area_words=area_words)
            P["download_key"].value = out.get("download_key") or ""
            P["download_doi"].value = out.get("doi") or ""
            P["download_file"].value = out.get("download_file") or ""
        except gbif_occurrences.Cancelled as e:
            messages.addWarningMessage(str(e) or "Cancelled.")
            try:
                if arcpy.Exists(P["out_features"].valueAsText):
                    arcpy.management.Delete(P["out_features"].valueAsText)
            except Exception:
                pass
        except gbif_occurrences.GbifError as e:
            # a failure the user can act on: an error message and a clean
            # return fail the tool without a traceback
            messages.addErrorMessage(str(e))
        except arcpy.ExecuteError as e:
            messages.addErrorMessage(str(e) or arcpy.GetMessages(2))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)

class MovebankAnimalTracks(object):
    """Movebank Animal Tracks -- a published Movebank dataset, or a
    Movebank study read with the user's Movebank account, as points and
    track lines. See ``movebank_tracks.run``. The Movebank Animal
    Tracks window runs this tool for its last step, so every run of the
    window leaves a Geoprocessing History entry."""

    def __init__(self):
        self.label = "Movebank Animal Tracks"
        self.description = (
            "Loads an animal tracking dataset published in the Movebank "
            "Data Repository as points (one for every location fix), as "
            "track lines (one for every animal, through its fixes in "
            "order of time), or both. The dataset is named by its DOI. "
            "Its files are fetched without an account and kept on disk, "
            "and its license and citation are recorded with the output. "
            "A study in Movebank itself can be loaded as well, named by "
            "its study ID: that needs a Movebank sign-in, the owner's "
            "permission to download, and your acceptance of the study's "
            "license terms. A dataset already on disk can be loaded "
            "again from its folder. This is the scripting form of the "
            "Movebank Animal Tracks window, which searches the repository "
            "and Movebank and then runs this tool. Works at every "
            "license level.")
        self.category = "Data Tools"
        self.canRunInBackground = False

    def getParameterInfo(self):
        M = movebank_tracks
        dataset = arcpy.Parameter(
            displayName="Dataset (the DOI of a dataset in the Movebank "
                        "Data Repository, a Movebank study such as "
                        "study 433126, or a folder or data file already "
                        "on disk)",
            name="dataset", datatype="GPString", parameterType="Required",
            direction="Input")
        output = arcpy.Parameter(
            displayName="What to create", name="output",
            datatype="GPString", parameterType="Required", direction="Input")
        output.filter.type = "ValueList"
        output.filter.list = list(M.OUTPUTS)
        output.value = M.OUT_BOTH
        out_points = arcpy.Parameter(
            displayName="Output points (in a file geodatabase)",
            name="out_points", datatype="DEFeatureClass",
            parameterType="Optional", direction="Output")
        out_lines = arcpy.Parameter(
            displayName="Output track lines (in a file geodatabase)",
            name="out_lines", datatype="DEFeatureClass",
            parameterType="Optional", direction="Output")
        animals = arcpy.Parameter(
            displayName="Only these animals (their identifiers, separated "
                        "by semicolons; empty for all)",
            name="animals", datatype="GPString", parameterType="Optional",
            direction="Input")
        date_from = arcpy.Parameter(
            displayName="First date (UTC)", name="date_from",
            datatype="GPDate", parameterType="Optional", direction="Input")
        date_to = arcpy.Parameter(
            displayName="Last date (UTC)", name="date_to",
            datatype="GPDate", parameterType="Optional", direction="Input")
        flagged = arcpy.Parameter(
            displayName="Include fixes the data owner flagged as outliers",
            name="include_flagged", datatype="GPBoolean",
            parameterType="Optional", direction="Input")
        flagged.value = False
        out_doi = arcpy.Parameter(
            displayName="DOI of the dataset", name="dataset_doi",
            datatype="GPString", parameterType="Derived", direction="Output")
        out_folder = arcpy.Parameter(
            displayName="Folder of the dataset's original files",
            name="download_folder", datatype="GPString",
            parameterType="Derived", direction="Output")
        # after every other INPUT and before the derived outputs: ArcGIS Pro
        # restores a dialog's remembered values by position, so a parameter
        # put among the inputs would shift them; the derived outputs hold
        # no remembered value
        accept = arcpy.Parameter(
            displayName="I have read and accept the study's license terms "
                        "(a Movebank study only)",
            name="accept_terms", datatype="GPBoolean",
            parameterType="Optional", direction="Input")
        accept.value = False
        accept.category = "A study read with a Movebank account"
        for p in (animals, date_from, date_to, flagged):
            p.category = "Which fixes"
        return [dataset, output, out_points, out_lines, animals, date_from,
                date_to, flagged, accept, out_doi, out_folder]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        M = movebank_tracks
        o = P["output"].valueAsText or M.OUT_BOTH
        P["out_points"].enabled = o in (M.OUT_BOTH, M.OUT_POINTS)
        P["out_lines"].enabled = o in (M.OUT_BOTH, M.OUT_LINES)
        # a disabled OUTPUT that still holds a path would have its dataset
        # deleted by the geoprocessing framework on Run: always empty it
        for nm in ("out_points", "out_lines"):
            if not P[nm].enabled and P[nm].valueAsText:
                P[nm].value = None
        try:
            ws = arcpy.env.workspace
            if ws and mahalanobis.is_gdb_workspace(ws) \
                    and not mahalanobis.is_memory_workspace(ws):
                for nm, stem in (("out_points", "Movebank_points"),
                                 ("out_lines", "Movebank_tracks")):
                    p = P[nm]
                    if p.enabled and not p.altered and not p.valueAsText:
                        p.value = _unique_name(stem, ws)
        except Exception:
            pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        M = movebank_tracks
        for nm, what in (("out_points", "points"),
                         ("out_lines", "track lines")):
            p = P[nm]
            if not p.enabled:
                continue
            if not p.valueAsText:
                p.setErrorMessage(
                    "Give the output feature class for the {}.".format(what))
            else:
                why = M.check_output(p.valueAsText)
                if why:
                    p.setErrorMessage(why)
        a, b = P["out_points"], P["out_lines"]
        if a.enabled and b.enabled and a.valueAsText and b.valueAsText \
                and a.valueAsText.lower() == b.valueAsText.lower():
            b.setErrorMessage(
                "The points and the track lines need different names.")
        d0, d1 = P["date_from"].value, P["date_to"].value
        if d0 and d1 and d0 > d1:
            P["date_to"].setErrorMessage(
                "The first date is later than the last date.")
        return

    def execute(self, parameters, messages):
        P = {p.name: p for p in parameters}
        outs = [P["out_points"].valueAsText, P["out_lines"].valueAsText]
        try:
            _scripting_hint(messages, type(self).__name__)
            import movebank_account
            importlib.reload(movebank_account)
            importlib.reload(movebank_tracks)
            M = movebank_tracks
            r = M.run(
                P["dataset"].valueAsText,
                output=P["output"].valueAsText,
                out_points=P["out_points"].valueAsText,
                out_lines=P["out_lines"].valueAsText,
                animals=P["animals"].valueAsText,
                date_from=P["date_from"].value,
                date_to=P["date_to"].value,
                include_flagged=bool(P["include_flagged"].value),
                accept_terms=bool(P["accept_terms"].value),
                messages=messages)
            P["dataset_doi"].value = r.get("doi") or ""
            P["download_folder"].value = r.get("folder") or ""
        except movebank_tracks.Cancelled:
            messages.addWarningMessage(
                "Cancelled. Files already fetched stay in the download "
                "folder and are not fetched again next time.")
            for o in outs:
                try:
                    if o and arcpy.Exists(o):
                        arcpy.management.Delete(o)
                except Exception:
                    pass
        except movebank_tracks.MovebankError as e:
            # a failure the user can act on: an error message and a clean
            # return fail the tool without a traceback
            messages.addErrorMessage(str(e))
        except arcpy.ExecuteError as e:
            messages.addErrorMessage(str(e) or arcpy.GetMessages(2))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)

class INaturalistObservations(object):
    """iNaturalist Observations -- observations from iNaturalist.org as
    points. See ``inaturalist_observations.run``. The iNaturalist
    Observations window runs this tool for its last step, so every run
    of the window leaves a Geoprocessing History entry."""

    def __init__(self):
        self.label = "iNaturalist Observations"
        self.description = (
            "Gets observations straight from iNaturalist.org and writes "
            "them as a point feature class, for the species or groups, "
            "study area or named place, dates and quality grades you "
            "choose. GBIF holds only the research-grade iNaturalist "
            "observations under three licenses; this tool also reaches "
            "the observations that still need an identification, the "
            "casual ones and the ones under other terms, and it carries "
            "fields GBIF does not: how many identifiers agreed, the "
            "annotations, and whether the location was obscured. No "
            "account is needed. Works at every license level.")
        self.category = "Data Tools"
        self.canRunInBackground = False

    def getParameterInfo(self):
        N = inaturalist_observations
        taxa = arcpy.Parameter(
            displayName="Species or groups (scientific or common names, or "
                        "iNaturalist taxon ids, separated by semicolons)",
            name="taxa", datatype="GPString", parameterType="Optional",
            direction="Input")
        study_area = arcpy.Parameter(
            displayName="Study area polygons (selection honored)",
            name="study_area", datatype=["GPFeatureLayer", "DEFeatureClass"],
            parameterType="Optional", direction="Input")
        try:
            study_area.filter.list = ["Polygon"]
        except Exception:
            pass
        extent = arcpy.Parameter(
            displayName="Or a rectangle as the study area",
            name="extent", datatype="GPExtent", parameterType="Optional",
            direction="Input")
        place = arcpy.Parameter(
            displayName="Or an iNaturalist place (its name, such as "
                        "Arizona, US, or its place id)",
            name="place", datatype="GPString", parameterType="Optional",
            direction="Input")
        grades = arcpy.Parameter(
            displayName="Quality grades", name="quality_grades",
            datatype="GPString", parameterType="Optional", direction="Input",
            multiValue=True)
        grades.filter.type = "ValueList"
        grades.filter.list = list(N.GRADES)
        grades.values = list(N.GRADE_DEFAULT)
        no_captive = arcpy.Parameter(
            displayName="Leave out captive or cultivated organisms",
            name="exclude_captive", datatype="GPBoolean",
            parameterType="Optional", direction="Input")
        no_captive.value = True
        date_from = arcpy.Parameter(
            displayName="Observed on or after", name="date_from",
            datatype="GPDate", parameterType="Optional", direction="Input")
        date_to = arcpy.Parameter(
            displayName="Observed on or before", name="date_to",
            datatype="GPDate", parameterType="Optional", direction="Input")
        months = arcpy.Parameter(
            displayName="Months (empty for all)", name="months",
            datatype="GPLong", parameterType="Optional", direction="Input",
            multiValue=True)
        months.filter.type = "ValueList"
        months.filter.list = list(range(1, 13))
        open_lic = arcpy.Parameter(
            displayName="Only observations under CC0 or a Creative Commons "
                        "license",
            name="open_license_only", datatype="GPBoolean",
            parameterType="Optional", direction="Input")
        open_lic.value = False
        no_nc = arcpy.Parameter(
            displayName="Only observations whose license allows commercial "
                        "use",
            name="exclude_noncommercial", datatype="GPBoolean",
            parameterType="Optional", direction="Input")
        no_nc.value = False
        photos = arcpy.Parameter(
            displayName="Only observations with a photograph",
            name="photos_only", datatype="GPBoolean",
            parameterType="Optional", direction="Input")
        photos.value = False
        uncert = arcpy.Parameter(
            displayName="Stated accuracy no more than (meters)",
            name="max_uncertainty", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        no_obscured = arcpy.Parameter(
            displayName="Leave out observations whose location is obscured",
            name="exclude_obscured", datatype="GPBoolean",
            parameterType="Optional", direction="Input")
        no_obscured.value = False
        estab = arcpy.Parameter(
            displayName="Native or introduced (as iNaturalist lists the "
                        "taxon for the place of the observation)",
            name="establishment", datatype="GPString",
            parameterType="Optional", direction="Input")
        estab.filter.type = "ValueList"
        estab.filter.list = list(N.ESTABLISHMENTS)
        estab.value = N.ESTABLISHMENT_ANY
        observer = arcpy.Parameter(
            displayName="Only this observer (iNaturalist login name)",
            name="observer", datatype="GPString", parameterType="Optional",
            direction="Input")
        project = arcpy.Parameter(
            displayName="Only this iNaturalist project (the last part of "
                        "its web address, or its id)",
            name="project", datatype="GPString", parameterType="Optional",
            direction="Input")
        out_fc = arcpy.Parameter(
            displayName="Output point feature class (in a file "
                        "geodatabase)",
            name="out_features", datatype="DEFeatureClass",
            parameterType="Required", direction="Output")
        out_n = arcpy.Parameter(
            displayName="Points written", name="points_written",
            datatype="GPLong", parameterType="Derived", direction="Output")
        for p in (date_from, date_to, months):
            p.category = "Dates"
        for p in (grades, no_captive, open_lic, no_nc, photos, uncert,
                  no_obscured, estab, observer, project):
            p.category = "Which observations"
        return [taxa, study_area, extent, place, grades, no_captive,
                date_from, date_to, months, open_lic, no_nc, photos, uncert,
                no_obscured, estab, observer, project, out_fc, out_n]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        outp = P["out_features"]
        if not outp.altered and not outp.valueAsText:
            try:
                ws = arcpy.env.workspace
                if ws and mahalanobis.is_gdb_workspace(ws) \
                        and not mahalanobis.is_memory_workspace(ws):
                    outp.value = _unique_name("iNaturalist_observations", ws)
            except Exception:
                pass
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        N = inaturalist_observations
        if P["study_area"].valueAsText and P["extent"].valueAsText:
            P["extent"].setErrorMessage(
                "Give a study area layer or a rectangle, not both.")
        if not ((P["taxa"].valueAsText or "").strip()
                or P["study_area"].valueAsText or P["extent"].valueAsText
                or (P["place"].valueAsText or "").strip()
                or (P["observer"].valueAsText or "").strip()
                or (P["project"].valueAsText or "").strip()):
            P["taxa"].setErrorMessage(
                "Choose at least one species or group, a study area, an "
                "iNaturalist place, an observer or a project. With none of "
                "them, the request is every observation iNaturalist holds.")
        gv = [str(v) for v in (P["quality_grades"].values or [])]
        if gv and N.GRADE_RESEARCH not in gv or len(gv) > 1:
            P["quality_grades"].setWarningMessage(
                "Observations that are not research grade have an "
                "identification nobody has confirmed, or lack what is "
                "needed to check it. The output's qualityGrade field "
                "tells them apart.")
        d0, d1 = P["date_from"].value, P["date_to"].value
        if d0 and d1 and d0 > d1:
            P["date_to"].setErrorMessage(
                "The first date is later than the last date.")
        u = P["max_uncertainty"].value
        if u is not None and float(u) <= 0:
            P["max_uncertainty"].setErrorMessage(
                "Give a number of meters greater than zero, or leave empty.")
        if P["out_features"].valueAsText:
            why = N.check_output(P["out_features"].valueAsText)
            if why:
                P["out_features"].setErrorMessage(why)
        return

    def execute(self, parameters, messages):
        P = {p.name: p for p in parameters}
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(gbif_occurrences)
            importlib.reload(inaturalist_observations)
            N = inaturalist_observations
            layer = None
            area_words = None
            sa = P["study_area"]
            if sa.valueAsText:
                layer = sa.value or sa.valueAsText
                area_words = "the polygons of " + os.path.basename(
                    str(sa.valueAsText))
            ext = None
            if P["extent"].valueAsText:
                ext = _extent_arg(P["extent"])
                if not isinstance(ext, arcpy.Extent):
                    raise N.INatError("The rectangle could not be read.")
                area_words = "a rectangle"
            mv = P["months"].values
            gv = P["quality_grades"].values
            out = N.run(
                P["out_features"].valueAsText,
                taxa=P["taxa"].valueAsText,
                study_area=layer, extent=ext,
                place=P["place"].valueAsText,
                quality_grades=[str(v) for v in gv] if gv else None,
                exclude_captive=P["exclude_captive"].value is not False,
                date_from=P["date_from"].value, date_to=P["date_to"].value,
                months=[int(v) for v in mv] if mv else [],
                open_license_only=bool(P["open_license_only"].value),
                exclude_noncommercial=bool(
                    P["exclude_noncommercial"].value),
                photos_only=bool(P["photos_only"].value),
                max_uncertainty_m=P["max_uncertainty"].value,
                exclude_obscured=bool(P["exclude_obscured"].value),
                establishment=P["establishment"].valueAsText,
                observer=P["observer"].valueAsText,
                project=P["project"].valueAsText,
                messages=messages, area_words=area_words)
            P["points_written"].value = int(out.get("written") or 0)
        except inaturalist_observations.Cancelled:
            messages.addWarningMessage("Cancelled.")
            try:
                if arcpy.Exists(P["out_features"].valueAsText):
                    arcpy.management.Delete(P["out_features"].valueAsText)
            except Exception:
                pass
        except inaturalist_observations.INatError as e:
            # a failure the user can act on: an error message and a clean
            # return fail the tool without a traceback
            messages.addErrorMessage(str(e))
        except arcpy.ExecuteError as e:
            messages.addErrorMessage(str(e) or arcpy.GetMessages(2))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)


class _BurnSeverityTool(object):
    """The shared body of the three Burn Severity tools (MTBS, RAVG and
    BAER). See ``burn_severity.run``. Each program's window runs its
    tool for the last step, so every run of a window leaves a
    Geoprocessing History entry."""

    PROGRAM = "MTBS"
    LABEL = "MTBS Burn Severity"
    WHAT = ""

    def __init__(self):
        self.label = self.LABEL
        self.description = self.WHAT
        self.category = "Data Tools"
        self.canRunInBackground = False

    def getParameterInfo(self):
        F = burn_severity
        info = F.PROGRAMS[self.PROGRAM]
        fire_name = arcpy.Parameter(
            displayName="Fire name (all or part of it; several separated "
                        "by semicolons)",
            name="fire_name", datatype="GPString", parameterType="Optional",
            direction="Input")
        year_from = arcpy.Parameter(
            displayName="First year", name="year_from", datatype="GPLong",
            parameterType="Optional", direction="Input")
        year_to = arcpy.Parameter(
            displayName="Last year", name="year_to", datatype="GPLong",
            parameterType="Optional", direction="Input")
        study_area = arcpy.Parameter(
            displayName="Study area polygons (selection honored)",
            name="study_area", datatype=["GPFeatureLayer", "DEFeatureClass"],
            parameterType="Optional", direction="Input")
        try:
            study_area.filter.list = ["Polygon"]
        except Exception:
            pass
        extent = arcpy.Parameter(
            displayName="Or a rectangle as the study area",
            name="extent", datatype="GPExtent", parameterType="Optional",
            direction="Input")
        fire_ids = arcpy.Parameter(
            displayName="Fire IDs (the programs' event identifiers, "
                        "separated by semicolons)",
            name="fire_ids", datatype="GPString", parameterType="Optional",
            direction="Input")
        out_fc = arcpy.Parameter(
            displayName="Output fire perimeters (in a file geodatabase)",
            name="out_perimeters", datatype="DEFeatureClass",
            parameterType="Required", direction="Output")
        products = arcpy.Parameter(
            displayName="Classified rasters to fetch for each fire",
            name="products", datatype="GPString", parameterType="Optional",
            direction="Input", multiValue=True)
        products.filter.type = "ValueList"
        products.filter.list = list(info["products"])
        products.values = list(info["products"])
        products.category = "Classified rasters"
        raster_ws = arcpy.Parameter(
            displayName="Folder or file geodatabase for the rasters "
                        "(empty: the geodatabase of the perimeters)",
            name="raster_workspace", datatype="DEWorkspace",
            parameterType="Optional", direction="Input")
        raster_ws.category = "Classified rasters"
        email = arcpy.Parameter(
            displayName="Email address for a request of the fires' data "
                        "bundles (empty: no request)",
            name="bundle_email", datatype="GPString",
            parameterType="Optional", direction="Input")
        email.category = "Data bundles, by email"
        images = arcpy.Parameter(
            displayName="Include the pre-fire and post-fire images in "
                        "the bundles",
            name="bundle_images", datatype="GPBoolean",
            parameterType="Optional", direction="Input")
        images.value = False
        images.category = "Data bundles, by email"
        projection = arcpy.Parameter(
            displayName="Projection of the bundles",
            name="bundle_projection", datatype="GPString",
            parameterType="Optional", direction="Input")
        projection.filter.type = "ValueList"
        projection.filter.list = list(F.PROJECTIONS)
        projection.value = F.PROJECTIONS[0]
        projection.category = "Data bundles, by email"
        found = arcpy.Parameter(
            displayName="Fires found", name="fires_found", datatype="GPLong",
            parameterType="Derived", direction="Output")
        rasters = arcpy.Parameter(
            displayName="Classified rasters", name="out_rasters",
            datatype="DERasterDataset", parameterType="Derived",
            direction="Output", multiValue=True)
        return [fire_name, year_from, year_to, study_area, extent, fire_ids,
                out_fc, products, raster_ws, email, images, projection,
                found, rasters]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        if not P["out_perimeters"].altered and not P["out_perimeters"].valueAsText:
            try:
                ws = arcpy.env.workspace
                if ws and mahalanobis.is_gdb_workspace(ws) \
                        and not mahalanobis.is_memory_workspace(ws):
                    P["out_perimeters"].value = _unique_name(
                        self.PROGRAM + "_fires", ws)
            except Exception:
                pass
        has_email = bool((P["bundle_email"].valueAsText or "").strip())
        P["bundle_images"].enabled = has_email
        P["bundle_projection"].enabled = has_email
        P["raster_workspace"].enabled = bool(P["products"].values)
        return

    def updateMessages(self, parameters):
        F = burn_severity
        P = {p.name: p for p in parameters}
        if P["study_area"].valueAsText and P["extent"].valueAsText:
            P["extent"].setErrorMessage(
                "Give a study area layer or a rectangle, not both.")
        if not ((P["fire_name"].valueAsText or "").strip()
                or (P["fire_ids"].valueAsText or "").strip()
                or P["study_area"].valueAsText or P["extent"].valueAsText
                or P["year_from"].value or P["year_to"].value):
            P["fire_name"].setErrorMessage(
                "Give at least a fire name, a year, a study area or a fire "
                "ID. With none of them, the request is every fire the "
                "program has mapped.")
        import datetime as _dt
        this_year = _dt.date.today().year
        v = P["year_from"].value
        if v is not None and not (1984 <= int(v) <= this_year + 1):
            P["year_from"].setErrorMessage(
                "Give a year from 1984 to {}.".format(this_year))
        # a LAST year later than this one is accepted: the tool clamps it
        # and names the years that were not available
        v = P["year_to"].value
        if v is not None and int(v) < 1984:
            P["year_to"].setErrorMessage("Give 1984 or a later year.")
        elif v is not None and int(v) > this_year:
            P["year_to"].setWarningMessage(
                "{} not in the catalog yet. The tool will ask for fires "
                "through {} and say so in its messages.".format(
                    "The year {} is".format(this_year + 1)
                    if int(v) == this_year + 1
                    else "The years {} to {} are".format(this_year + 1, int(v)),
                    this_year))
        y0, y1 = P["year_from"].value, P["year_to"].value
        if y0 and y1 and int(y0) > int(y1):
            P["year_to"].setErrorMessage(
                "The first year is later than the last year.")
        if P["out_perimeters"].valueAsText:
            why = gbif_occurrences.check_output(
                P["out_perimeters"].valueAsText)
            if why:
                P["out_perimeters"].setErrorMessage(why.replace(
                    "GBIF_occurrences", self.PROGRAM + "_fires"))
        ws = P["raster_workspace"].valueAsText
        if ws and P["products"].values:
            why = F.check_workspace(ws)
            if why:
                P["raster_workspace"].setErrorMessage(why)
        email = (P["bundle_email"].valueAsText or "").strip()
        if email:
            if not F.valid_email(email):
                P["bundle_email"].setErrorMessage(
                    "That does not look like an email address.")
            else:
                P["bundle_email"].setWarningMessage(
                    "The Burn Severity Portal will be asked to prepare the "
                    "data bundles of the fires found and to send a download "
                    "link to this address. Nothing is downloaded by this "
                    "tool: you open the email and download the zip file "
                    "yourself. The portal takes at most {} fires in one "
                    "request.".format(F.MAX_BUNDLE_FIRES))
        return

    def execute(self, parameters, messages):
        P = {p.name: p for p in parameters}
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(gbif_occurrences)
            importlib.reload(burn_severity)
            F = burn_severity
            layer = None
            area_words = None
            sa = P["study_area"]
            if sa.valueAsText:
                layer = sa.value or sa.valueAsText
                area_words = "the polygons of " + os.path.basename(
                    str(sa.valueAsText))
            ext = None
            if P["extent"].valueAsText:
                ext = _extent_arg(P["extent"])
                if not isinstance(ext, arcpy.Extent):
                    raise F.FireError("The rectangle could not be read.")
                area_words = "a rectangle"
            pv = P["products"].values
            ws = P["raster_workspace"].valueAsText
            if pv and not ws:
                ws = os.path.dirname(P["out_perimeters"].valueAsText)
            out = F.run(
                P["out_perimeters"].valueAsText, program=self.PROGRAM,
                fire_name=P["fire_name"].valueAsText,
                year_from=P["year_from"].value, year_to=P["year_to"].value,
                study_area=layer, extent=ext,
                fire_ids=P["fire_ids"].valueAsText,
                products=[str(v) for v in pv] if pv else [],
                raster_workspace=ws,
                bundle_email=(P["bundle_email"].valueAsText or "").strip()
                or None,
                bundle_images=bool(P["bundle_images"].value),
                bundle_projection=P["bundle_projection"].valueAsText,
                messages=messages, area_words=area_words)
            P["fires_found"].value = int(out.get("found") or 0)
            if out.get("rasters"):
                P["out_rasters"].values = list(out["rasters"])
        except burn_severity.Cancelled:
            messages.addWarningMessage("Cancelled.")
        except burn_severity.FireError as e:
            # a failure the user can act on: an error message and a clean
            # return fail the tool without a traceback
            messages.addErrorMessage(str(e))
        except arcpy.ExecuteError as e:
            messages.addErrorMessage(str(e) or arcpy.GetMessages(2))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)


class MTBSBurnSeverity(_BurnSeverityTool):
    """MTBS Burn Severity -- fire perimeters and classified burn severity
    from Monitoring Trends in Burn Severity."""

    PROGRAM = "MTBS"
    LABEL = "MTBS Burn Severity"
    WHAT = (
        "Finds fires mapped by Monitoring Trends in Burn Severity (MTBS), a "
        "program of the U.S. Geological Survey and the USDA Forest Service, "
        "by name, year and place, and writes their perimeters. For each "
        "fire it can fetch the six-class burn severity raster, and it can "
        "ask the Burn Severity Portal to email a link to the fire's data "
        "bundle, which holds the continuous dNBR and RdNBR. MTBS maps "
        "fires of at least 1,000 acres in the western United States and "
        "500 acres in the east, since 1984. United States and its "
        "territories only. Works at every license level.")


class RAVGBurnSeverity(_BurnSeverityTool):
    """RAVG Burn Severity -- fire perimeters and classified vegetation
    loss from Rapid Assessment of Vegetation Condition after Wildfire."""

    PROGRAM = "RAVG"
    LABEL = "RAVG Burn Severity"
    WHAT = (
        "Finds fires mapped by Rapid Assessment of Vegetation Condition "
        "after Wildfire (RAVG), a program of the USDA Forest Service, by "
        "name, year and place, and writes their perimeters. For each fire "
        "it can fetch the classified rasters of percent basal area loss, "
        "percent canopy cover loss and the composite burn index, and it "
        "can ask the Burn Severity Portal to email a link to the fire's "
        "data bundle, which holds the continuous values. RAVG maps fires "
        "that burn at least 1,000 acres of forested National Forest System "
        "land. United States only. Works at every license level.")


class BAERBurnSeverity(_BurnSeverityTool):
    """BAER Burn Severity -- fire perimeters and soil burn severity from
    Burned Area Emergency Response imagery support."""

    PROGRAM = "BAER"
    LABEL = "BAER Burn Severity"
    WHAT = (
        "Finds fires assessed for Burned Area Emergency Response (BAER) "
        "teams by the BAER imagery support program of the USDA Forest "
        "Service and the U.S. Geological Survey, by name, year and place, "
        "and writes their perimeters. For each fire it can fetch the soil "
        "burn severity raster where the Forest Service has published one, "
        "and it can ask the Burn Severity Portal to email a link to the "
        "fire's data bundle. Soil burn severity describes the fire's "
        "effect on the soil and ground cover, checked in the field by the "
        "BAER team. United States only. Works at every license level.")


class LoadBurnSeverityBundle(object):
    """Load Burn Severity Bundle -- the data bundles of the Burn Severity
    Portal (MTBS, RAVG, BAER) as they arrive by email. See
    ``burn_severity_bundle.run``."""

    def __init__(self):
        self.label = "Load Burn Severity Bundle"
        self.description = (
            "Loads a data bundle from the Burn Severity Portal: the zip "
            "file that the portal's email links to after a bundle request "
            "made by the MTBS, RAVG or BAER Burn Severity tool, or on the "
            "portal itself. It writes the fires' perimeters, copies every "
            "raster in its own projection with its true cells, gives every "
            "classified raster an attribute table with the name of each "
            "class, and summarizes each fire in a table: the area in each "
            "class, and the mean, standard deviation and range of the "
            "continuous dNBR, RdNBR and modelled losses inside the burned "
            "area. Works at every license level.")
        self.category = "Data Tools"
        self.canRunInBackground = False

    def getParameterInfo(self):
        bundle = arcpy.Parameter(
            displayName="Bundle (the zip file from the portal's email, or "
                        "the folder it was unzipped into)",
            name="in_bundle", datatype=["DEFile", "DEFolder"],
            parameterType="Required", direction="Input")
        ws = arcpy.Parameter(
            displayName="Folder or file geodatabase for the rasters",
            name="out_workspace", datatype="DEWorkspace",
            parameterType="Required", direction="Input")
        perims = arcpy.Parameter(
            displayName="Output fire perimeters (in a file geodatabase)",
            name="out_perimeters", datatype="DEFeatureClass",
            parameterType="Optional", direction="Output")
        summary = arcpy.Parameter(
            displayName="Output summary table (in a file geodatabase)",
            name="out_summary", datatype="DETable",
            parameterType="Optional", direction="Output")
        found = arcpy.Parameter(
            displayName="Fires loaded", name="fires_loaded",
            datatype="GPLong", parameterType="Derived", direction="Output")
        rasters = arcpy.Parameter(
            displayName="Rasters", name="out_rasters",
            datatype="DERasterDataset", parameterType="Derived",
            direction="Output", multiValue=True)
        return [bundle, ws, perims, summary, found, rasters]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        P = {p.name: p for p in parameters}
        # suggest the two outputs once, when the bundle is first chosen:
        # an output the user clears stays cleared
        if P["in_bundle"].valueAsText and not P["in_bundle"].hasBeenValidated:
            gdb = arcpy.env.workspace or ""
            wsv = P["out_workspace"].valueAsText or ""

            def is_gdb(path):
                return bool(path) and mahalanobis.is_gdb_workspace(path) \
                    and not mahalanobis.is_memory_workspace(path)

            if is_gdb(wsv):
                gdb = wsv
            if is_gdb(gdb):
                if not P["out_workspace"].valueAsText:
                    P["out_workspace"].value = gdb
                if not P["out_perimeters"].valueAsText:
                    P["out_perimeters"].value = _unique_name(
                        "Burn_bundle_perimeters", gdb)
                if not P["out_summary"].valueAsText:
                    P["out_summary"].value = _unique_name(
                        "Burn_bundle_summary", gdb)
        return

    def updateMessages(self, parameters):
        P = {p.name: p for p in parameters}
        src = P["in_bundle"].valueAsText
        if src and os.path.isfile(src) and not src.lower().endswith(".zip"):
            P["in_bundle"].setErrorMessage(
                "Give the zip file from the Burn Severity Portal, or the "
                "folder it was unzipped into.")
        ws = P["out_workspace"].valueAsText
        if ws:
            why = burn_severity.check_workspace(ws)
            if why:
                P["out_workspace"].setErrorMessage(why)
        for nm, what in (("out_perimeters", "perimeters"),
                         ("out_summary", "summary table")):
            v = P[nm].valueAsText
            if v and not mahalanobis.in_gdb_container(v):
                P[nm].setErrorMessage(
                    "Put the {} in a file geodatabase.".format(what))
        return

    def execute(self, parameters, messages):
        P = {p.name: p for p in parameters}
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(gbif_occurrences)
            importlib.reload(burn_severity)
            importlib.reload(burn_severity_bundle)
            out = burn_severity_bundle.run(
                P["in_bundle"].valueAsText, P["out_workspace"].valueAsText,
                out_perimeters=P["out_perimeters"].valueAsText or None,
                out_summary=P["out_summary"].valueAsText or None,
                messages=messages)
            P["fires_loaded"].value = int(out.get("fires") or 0)
            if out.get("rasters"):
                P["out_rasters"].values = list(out["rasters"])
        except burn_severity_bundle.Cancelled:
            messages.addWarningMessage("Cancelled.")
        except burn_severity_bundle.BundleError as e:
            messages.addErrorMessage(str(e))
        except arcpy.ExecuteError as e:
            messages.addErrorMessage(str(e) or arcpy.GetMessages(2))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)


def _file_output_folder():
    """A folder for a tool's file output: the folder that holds the
    current workspace's geodatabase, or the workspace itself when it is a
    folder. None when there is no such folder."""
    try:
        ws = str(arcpy.env.workspace or "").rstrip("\\/")
        if not ws or mahalanobis.is_memory_workspace(ws):
            return None
        while ws and mahalanobis.in_gdb_container(ws):
            ws = os.path.dirname(ws)
        return ws if ws and os.path.isdir(ws) else None
    except Exception:
        return None


class PRISMClimateData(object):
    """PRISM Climate Data -- PRISM's climate grids for a study area, as one
    netCDF file with a time dimension. See ``prism_climate.run``."""

    def __init__(self):
        self.label = "PRISM Climate Data"
        self.description = (
            "Gets PRISM climate grids for a study area and writes them to "
            "one netCDF file with a time dimension: precipitation, "
            "temperature, dew point, vapor pressure deficit and solar "
            "radiation, by day, month or year, for any span of dates. PRISM, "
            "of the PRISM Group at Oregon State University, maps the climate "
            "of the conterminous United States on grids of about 4 km and "
            "about 800 m, by month and year since 1895 and by day since "
            "1981. PRISM's web service sends one whole-country grid for each "
            "variable and date; this tool fetches each grid once, keeps it, "
            "and cuts it to the study area. The tool is meant to download "
            "PRISM data and to assemble it into one file that is ready for "
            "analysis. A second tool, still in the planning stages, will "
            "calculate PRISM statistics for the points, lines and polygons "
            "that intersect that file. No account is needed. "
            "Conterminous United States only. Works at every license level.")
        self.category = "Data Tools"
        self.canRunInBackground = False

    def getParameterInfo(self):
        C = prism_climate
        study_area = arcpy.Parameter(
            displayName="Study area features (points, lines or polygons; "
                        "selection honored)",
            name="study_area", datatype=["GPFeatureLayer", "DEFeatureClass"],
            parameterType="Optional", direction="Input")
        extent = arcpy.Parameter(
            displayName="Or a rectangle as the study area",
            name="extent", datatype="GPExtent", parameterType="Optional",
            direction="Input")
        variables = arcpy.Parameter(
            displayName="Climate variables", name="variables",
            datatype="GPString", parameterType="Required", direction="Input",
            multiValue=True)
        variables.filter.type = "ValueList"
        variables.filter.list = list(C.LABELS)
        variables.values = list(C.DEFAULT_LABELS)
        time_step = arcpy.Parameter(
            displayName="Time step", name="time_step", datatype="GPString",
            parameterType="Required", direction="Input")
        time_step.filter.type = "ValueList"
        time_step.filter.list = list(C.TIME_STEPS)
        time_step.value = C.STEP_MONTHLY
        year_from = arcpy.Parameter(
            displayName="First year", name="year_from", datatype="GPLong",
            parameterType="Optional", direction="Input")
        year_to = arcpy.Parameter(
            displayName="Last year", name="year_to", datatype="GPLong",
            parameterType="Optional", direction="Input")
        date_from = arcpy.Parameter(
            displayName="First day", name="date_from", datatype="GPDate",
            parameterType="Optional", direction="Input")
        date_to = arcpy.Parameter(
            displayName="Last day", name="date_to", datatype="GPDate",
            parameterType="Optional", direction="Input")
        months = arcpy.Parameter(
            displayName="Months (empty for all)", name="months",
            datatype="GPLong", parameterType="Optional", direction="Input",
            multiValue=True)
        months.filter.type = "ValueList"
        months.filter.list = list(range(1, 13))
        resolution = arcpy.Parameter(
            displayName="Resolution", name="resolution", datatype="GPString",
            parameterType="Required", direction="Input")
        resolution.filter.type = "ValueList"
        resolution.filter.list = list(C.RESOLUTIONS)
        resolution.value = C.RES_4KM
        dataset = arcpy.Parameter(
            displayName="Dataset", name="dataset", datatype="GPString",
            parameterType="Required", direction="Input")
        dataset.filter.type = "ValueList"
        dataset.filter.list = list(C.DATASETS)
        dataset.value = C.SET_AN
        out_nc = arcpy.Parameter(
            displayName="Output netCDF file", name="out_netcdf",
            datatype="DEFile", parameterType="Required", direction="Output")
        try:
            out_nc.filter.list = ["nc"]
        except Exception:
            pass
        margin = arcpy.Parameter(
            displayName="Cells to add around the study area",
            name="margin_cells", datatype="GPLong", parameterType="Optional",
            direction="Input")
        margin.value = 1
        folder = arcpy.Parameter(
            displayName="Folder for the downloaded PRISM files (remembered "
                        "for every project)",
            name="download_folder", datatype="DEFolder",
            parameterType="Optional", direction="Input")
        keep = arcpy.Parameter(
            displayName="Keep the downloaded files for later runs",
            name="keep_downloads", datatype="GPBoolean",
            parameterType="Optional", direction="Input")
        keep.value = True
        max_gb = arcpy.Parameter(
            displayName="Largest download allowed (GB)",
            name="max_download_gb", datatype="GPDouble",
            parameterType="Optional", direction="Input")
        max_gb.value = C.DEFAULT_MAX_GB
        for p in (margin, keep, max_gb):
            p.category = "Downloading and the study area's cells"
        written = arcpy.Parameter(
            displayName="Time steps written", name="time_steps_written",
            datatype="GPLong", parameterType="Derived", direction="Output")
        layers = arcpy.Parameter(
            displayName="Layers", name="out_layers", datatype="GPRasterLayer",
            parameterType="Derived", direction="Output", multiValue=True)
        return [study_area, extent, variables, time_step, year_from, year_to,
                date_from, date_to, months, resolution, dataset, out_nc,
                folder, margin, keep, max_gb, written, layers]

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        C = prism_climate
        P = {p.name: p for p in parameters}
        step = P["time_step"].valueAsText or C.STEP_MONTHLY
        daily = step == C.STEP_DAILY
        P["year_from"].enabled = not daily
        P["year_to"].enabled = not daily
        P["date_from"].enabled = daily
        P["date_to"].enabled = daily
        P["months"].enabled = step != C.STEP_ANNUAL
        outp = P["out_netcdf"]
        if not outp.altered and not outp.valueAsText:
            try:
                where = _file_output_folder()
                if where:
                    name, i = "PRISM_climate.nc", 2
                    while os.path.exists(os.path.join(where, name)):
                        name = "PRISM_climate_{}.nc".format(i)
                        i += 1
                    outp.value = os.path.join(where, name)
            except Exception:
                pass
        # the folder of downloaded files belongs to the Windows user, not
        # to the project: offer the one remembered from an earlier run (or
        # the default one), when it is there. An emptied box fills again,
        # so the box always shows where the files will go.
        fold = P["download_folder"]
        if not fold.altered and not fold.valueAsText:
            try:
                offer = C.folder_to_offer()
                if offer:
                    fold.value = offer
            except Exception:
                pass
        return

    def updateMessages(self, parameters):
        C = prism_climate
        P = {p.name: p for p in parameters}
        import datetime as _dt
        today = _dt.date.today()
        if P["study_area"].valueAsText and P["extent"].valueAsText:
            P["extent"].setErrorMessage(
                "Give a study area layer or a rectangle, not both.")
        elif not P["study_area"].valueAsText and not P["extent"].valueAsText:
            P["study_area"].setErrorMessage(
                "Give a study area: a layer of points, lines or polygons, or "
                "a rectangle. PRISM's grids cover the whole conterminous "
                "United States, and the tool cuts them to the study area.")
        step = P["time_step"].valueAsText or C.STEP_MONTHLY
        res = P["resolution"].valueAsText or C.RES_4KM
        labels = [str(v) for v in (P["variables"].values or [])]
        y0 = y1 = d0 = d1 = None
        dates_ok = True
        if step == C.STEP_DAILY:
            try:
                d0 = C._as_date(P["date_from"].value)
                d1 = C._as_date(P["date_to"].value)
            except C.PrismError:
                d0 = d1 = None
            if d0 is None:
                P["date_from"].setErrorMessage(
                    "Give the first day. PRISM's daily data begin on "
                    "1 January 1981.")
                dates_ok = False
            if d1 is None:
                P["date_to"].setErrorMessage("Give the last day.")
                dates_ok = False
            if d0 is not None and d1 is not None:
                if d0 > d1:
                    P["date_to"].setErrorMessage(
                        "The first day is later than the last day.")
                    dates_ok = False
                elif d1 < C.FIRST_DAY:
                    P["date_to"].setErrorMessage(
                        "PRISM's daily data begin on 1 January 1981. For "
                        "earlier years choose Monthly or Annual, which begin "
                        "in 1895.")
                    dates_ok = False
                else:
                    if d0 < C.FIRST_DAY:
                        P["date_from"].setWarningMessage(
                            "PRISM's daily data begin on 1 January 1981: the "
                            "days before it will be left out.")
                    if d1 >= today:
                        P["date_to"].setWarningMessage(
                            "PRISM's daily data end yesterday: the days from "
                            "today on will be left out.")
        else:
            y0, y1 = P["year_from"].value, P["year_to"].value
            if y0 is None:
                P["year_from"].setErrorMessage(
                    "Give the first year. PRISM's monthly and annual data "
                    "begin in 1895.")
                dates_ok = False
            if y1 is None:
                P["year_to"].setErrorMessage("Give the last year.")
                dates_ok = False
            if y0 is not None and y1 is not None:
                if int(y0) > int(y1):
                    P["year_to"].setErrorMessage(
                        "The first year is later than the last year.")
                    dates_ok = False
                elif int(y1) < C.FIRST_YEAR:
                    P["year_to"].setErrorMessage("PRISM's data begin in 1895.")
                    dates_ok = False
                else:
                    if int(y0) < C.FIRST_YEAR:
                        P["year_from"].setWarningMessage(
                            "PRISM's data begin in 1895: the years before it "
                            "will be left out.")
                    if int(y1) > today.year or (
                            step == C.STEP_ANNUAL and int(y1) == today.year):
                        P["year_to"].setWarningMessage(
                            "PRISM makes a grid when its month or year is "
                            "over: the ones that are not over yet will be "
                            "left out.")
        if (P["dataset"].valueAsText or C.SET_AN) == C.SET_LT:
            if step != C.STEP_MONTHLY or res != C.RES_800M:
                P["dataset"].setErrorMessage(
                    "PRISM offers its Long-term networks (LT) dataset as "
                    "monthly grids at 800 m only. Choose Monthly and 800 m, "
                    "or the All networks (AN) dataset.")
            solar = [v.label for v in C.VARIABLES
                     if v.solar and v.label in labels]
            if solar:
                P["variables"].setErrorMessage(
                    "The Long-term networks (LT) dataset has no solar "
                    "radiation. Leave out: {}.".format("; ".join(solar)))
        if P["out_netcdf"].valueAsText:
            why = C.check_output(P["out_netcdf"].valueAsText)
            if why:
                P["out_netcdf"].setErrorMessage(why)
        fold = P["download_folder"]
        try:
            if fold.valueAsText:
                why = C.check_folder(fold.valueAsText)
                kept = C.remembered_folder()
                if why:
                    fold.setErrorMessage(why)
                elif (P["keep_downloads"].value is not False and kept
                        and os.path.isdir(kept)
                        and not C.same_folder(kept, fold.valueAsText)):
                    fold.setWarningMessage(
                        "The tool remembers another folder from an earlier "
                        "run: {}. Running with this folder makes it the one "
                        "remembered. A grid that is in the other folder and "
                        "not in this one will be downloaded again; to avoid "
                        "that, move the contents of that folder into this "
                        "one first.".format(kept))
            else:
                where, how, lost = C.choose_folder(None)
                if how == C.HOW_DEFAULT:
                    fold.setWarningMessage(
                        "No folder has been chosen yet, so the files will go "
                        "to {}. They are whole-country grids and can take "
                        "many gigabytes: to keep them somewhere else, choose "
                        "a folder here. The tool remembers the folder for "
                        "every project.".format(where))
                elif how == C.HOW_REMADE:
                    fold.setWarningMessage(
                        "The folder remembered from an earlier run, {}, is "
                        "no longer there. It will be made again in the same "
                        "place and the grids will be downloaded afresh. To "
                        "keep them somewhere else, choose a folder "
                        "here.".format(where))
                elif how == C.HOW_LOST:
                    fold.setWarningMessage(
                        "The folder remembered from an earlier run, {}, "
                        "cannot be found. If it is on a drive that is not "
                        "connected, connect the drive and open this tool "
                        "again. Otherwise the files will go to {}, and a "
                        "grid that is in the other folder will be downloaded "
                        "again.".format(lost, where))
        except Exception:
            pass
        v = P["margin_cells"].value
        if v is not None and not 0 <= int(v) <= 1000:
            P["margin_cells"].setErrorMessage("Give a number from 0 to 1,000.")
        g = P["max_download_gb"].value
        if g is not None and float(g) <= 0:
            P["max_download_gb"].setErrorMessage(
                "Give a number of gigabytes greater than zero.")
        # how much this asks of PRISM, before anything is fetched
        try:
            if dates_ok and labels:
                mv = P["months"].values
                periods, _notes = C.plan_periods(
                    step, y0, y1, [int(m) for m in mv] if mv else None,
                    d0, d1, today)
                wanted = C.variables_from(labels)
                n = len(periods) * len(wanted)
                mb = len(periods) * sum(
                    C.expected_mb(res, w.code, step) for w in wanted)
                limit = float(g) if g is not None and float(g) > 0 \
                    else C.DEFAULT_MAX_GB
                text = (
                    "This request is {} grids: about {} to download and at "
                    "least {}, unless they are already in the folder of "
                    "downloaded files. Every grid PRISM sends is the whole "
                    "conterminous United States, whatever the study "
                    "area.".format(C.n0(n), C.size_words(mb * 1024 * 1024),
                                   C.span(n * C.PAUSE)))
                if mb / 1024.0 > limit:
                    P["max_download_gb"].setWarningMessage(
                        text + " That is more than the largest download "
                        "allowed, so the tool will stop before downloading "
                        "unless enough of the grids are already there.")
                elif mb >= 1024 or n >= 500:
                    P["resolution"].setWarningMessage(text)
        except Exception:
            pass
        return

    def execute(self, parameters, messages):
        P = {p.name: p for p in parameters}
        try:
            _scripting_hint(messages, type(self).__name__)
            importlib.reload(gbif_occurrences)
            importlib.reload(prism_climate)
            C = prism_climate
            layer = None
            area_words = None
            sa = P["study_area"]
            if sa.valueAsText:
                layer = sa.value or sa.valueAsText
                area_words = "the features of " + os.path.basename(
                    str(sa.valueAsText))
            ext = None
            if P["extent"].valueAsText:
                ext = _extent_arg(P["extent"])
                if not isinstance(ext, arcpy.Extent):
                    raise C.PrismError("The rectangle could not be read.")
                area_words = "a rectangle"
            if layer is not None and ext is not None:
                raise C.PrismError(
                    "Give a study area layer or a rectangle, not both.")
            mv = P["months"].values
            out = C.run(
                P["out_netcdf"].valueAsText, study_area=layer, extent=ext,
                variables=[str(v) for v in (P["variables"].values or [])],
                time_step=P["time_step"].valueAsText or C.STEP_MONTHLY,
                year_from=P["year_from"].value, year_to=P["year_to"].value,
                date_from=P["date_from"].value, date_to=P["date_to"].value,
                months=[int(v) for v in mv] if mv else [],
                resolution=P["resolution"].valueAsText or C.RES_4KM,
                dataset=P["dataset"].valueAsText or C.SET_AN,
                download_folder=P["download_folder"].valueAsText or None,
                keep_downloads=P["keep_downloads"].value is not False,
                margin_cells=P["margin_cells"].value,
                max_download_gb=P["max_download_gb"].value,
                messages=messages, area_words=area_words)
            P["time_steps_written"].value = int(out.get("periods") or 0)
            # one layer for each variable, for the map (a courtesy: the
            # file is the result). Pro takes each layer's stretch from
            # the statistics file the engine wrote beside the netCDF
            # file, which holds every time step, not only the first.
            names = []
            stem = os.path.splitext(os.path.basename(out["path"]))[0]
            for code in out.get("variables") or []:
                try:
                    name = "{}_{}".format(stem, code)
                    arcpy.md.MakeMultidimensionalRasterLayer(
                        out["path"], name, [code])
                    names.append(name)
                except Exception:
                    pass
            if names:
                try:
                    P["out_layers"].values = names
                except Exception:
                    pass
        except prism_climate.Cancelled:
            messages.addWarningMessage(
                "Cancelled. No netCDF file was written."
                + (" The grids already downloaded are kept, so the next run "
                   "will not fetch them again."
                   if P["keep_downloads"].value is not False else ""))
        except prism_climate.PrismError as e:
            # a failure the user can act on: an error message and a clean
            # return fail the tool without a traceback
            messages.addErrorMessage(str(e))
        except arcpy.ExecuteError as e:
            messages.addErrorMessage(str(e) or arcpy.GetMessages(2))
        except Exception:
            importlib.reload(error_report)
            error_report.report(messages, self.label, parameters)
