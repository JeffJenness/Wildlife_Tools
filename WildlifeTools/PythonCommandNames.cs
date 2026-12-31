// Wildlife and Forestry Tools for ArcGIS Pro
// Copyright (C) 2000-2026 Jeff Jenness, Jenness Enterprises, Flagstaff, Arizona
//
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License as published by
// the Free Software Foundation, either version 3 of the License, or
// (at your option) any later version, together with the additional terms
// in LICENSE-ADDITIONAL-TERMS.md (preservation of the Lois Engelman
// Memorial Award notice, marking of modified versions, use of names,
// and an additional permission to link with ArcGIS Pro).
//
// This program is distributed in the hope that it will be useful,
// but WITHOUT ANY WARRANTY; without even the implied warranty of
// MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
// GNU General Public License for more details.
//
// You should have received a copy of the GNU General Public License
// along with this program.  If not, see <https://www.gnu.org/licenses/>.

// WRITTEN BY DevScripts/python_command_names.py FROM THE TOOLBOX. Do not
// edit it by hand: change the tool, then run that script again.

using System;
using System.Collections.Generic;

namespace WildlifeTools
{
    internal static partial class PythonCommand
    {
        /// <summary>The parameters of the tools that the add-in's own windows
        /// run, in each tool's own order. A star marks a derived output,
        /// which a call from Python does not give.</summary>
        private static readonly Dictionary<string, string[]> ParameterNames =
            new Dictionary<string, string[]>(StringComparer.Ordinal)
        {
            ["BAERBurnSeverity"] = new[]
            {
                "fire_name", "year_from", "year_to", "study_area", "extent", "fire_ids", "out_perimeters",
                "products", "raster_workspace", "bundle_email", "bundle_images", "bundle_projection",
                "*fires_found", "*out_rasters",
            },
            ["BottleneckAnalysis"] = new[]
            {
                "corridor", "corridor_expression", "block_a", "block_a_expression", "block_b",
                "block_b_expression", "threshold", "out_route", "out_points", "out_segments", "n_stations",
                "boundary_step", "simplify_tolerance", "profile_json",
            },
            ["ConvertFieldUnits"] = new[]
            {
                "in_table", "in_field", "unit_class", "from_unit", "to_unit", "out_field", "*out_table",
            },
            ["CreateArrayAlongAxes"] = new[]
            {
                "in_features", "bearing1", "gap1", "units1", "n_forward", "n_back", "out_fc", "bearing2",
                "gap2", "n_right", "n_left", "clip_features", "to_graphics", "in_geometry",
            },
            ["ERA5ClimateData"] = new[]
            {
                "study_area", "extent", "dataset", "variables", "time_step", "date_from", "date_to",
                "day_utc_offset", "units", "out_netcdf", "max_output_gb", "max_wait_minutes", "plan_only",
                "*out_file", "*time_steps_written", "*run_summary", "*out_layers", "*out_waves_netcdf",
            },
            ["GBIFSpeciesOccurrences"] = new[]
            {
                "taxa", "study_area", "extent", "country", "state_province", "include_no_coordinates",
                "year_from", "year_to", "months", "record_kinds", "exclude_location_problems",
                "exclude_centroids", "present_only", "exclude_noncommercial", "images_only",
                "max_uncertainty", "excluded_sources", "method", "existing_download", "max_wait_minutes",
                "out_features", "*download_key", "*download_doi", "*download_file",
            },
            ["GriddedWindData"] = new[]
            {
                "study_area", "extent", "source", "time_step", "date_from", "date_to", "out_netcdf",
                "max_output_gb", "max_requests", "plan_only", "*out_file", "*time_steps_written",
                "*run_summary", "*out_layers",
            },
            ["INaturalistObservations"] = new[]
            {
                "taxa", "study_area", "extent", "place", "quality_grades", "exclude_captive", "date_from",
                "date_to", "months", "open_license_only", "exclude_noncommercial", "photos_only",
                "max_uncertainty", "exclude_obscured", "establishment", "observer", "project",
                "out_features", "*points_written",
            },
            ["MTBSBurnSeverity"] = new[]
            {
                "fire_name", "year_from", "year_to", "study_area", "extent", "fire_ids", "out_perimeters",
                "products", "raster_workspace", "bundle_email", "bundle_images", "bundle_projection",
                "*fires_found", "*out_rasters",
            },
            ["MovebankAnimalTracks"] = new[]
            {
                "dataset", "output", "out_points", "out_lines", "animals", "date_from", "date_to",
                "include_flagged", "accept_terms", "fetch_other", "*dataset_doi", "*download_folder",
            },
            ["PlotDesigner"] = new[]
            {
                "out_fc", "long_edge", "short_edge", "units", "bearing", "n_long", "n_short", "rates",
                "n_reps", "field_layer", "anchor_x", "anchor_y", "anchor_cs", "rep_layout", "rep_gap",
                "out_points", "out_lines", "seed",
            },
            ["RAVGBurnSeverity"] = new[]
            {
                "fire_name", "year_from", "year_to", "study_area", "extent", "fire_ids", "out_perimeters",
                "products", "raster_workspace", "bundle_email", "bundle_images", "bundle_projection",
                "*fires_found", "*out_rasters",
            },
            ["RepeatingShapes"] = new[]
            {
                "shape_type", "boundary", "extent", "area", "area_units", "linear_units", "edge", "width",
                "height", "diameter", "radius", "circumference", "spacing", "offset_pct", "orientation",
                "edge_policy", "out_fc",
            },
            ["WeatherStationData"] = new[]
            {
                "study_area", "distance", "extent", "station_ids", "time_step", "date_from", "date_to",
                "clock", "out_stations", "out_table", "download_folder", "keep_downloads", "keep_flagged",
                "max_download_gb", "list_file", "*rows_written",
            },
        };
    }
}
