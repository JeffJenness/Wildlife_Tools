# Faults that may be repeated in other tools

Jeff asked for this list on 25 December 2026, when the fixes from the independent reviews of the ten online data tools began:  "When making fixes, keep track of faults where we might have made the same error in other tools."

Each entry is one KIND of fault.  It says where the fault was found and fixed, and where the same pattern is, or may be, in other tools.  "Not checked" means only that the pattern was seen by a search of the code; nobody has yet shown that it is a fault there.  Line numbers are those of commit 0b226e1 and will drift.

Status words:  FIXED (fixed and tested), BY DESIGN (looked at, and it is meant to be so), NOT CHECKED, OPEN (known fault, not fixed yet).


## 1. Copy Raster obeys the project's geoprocessing environments

A project's Extent, Cell Size, Snap Raster, Output Coordinate System or Mask clips, resamples or reprojects the copy, and a lossy Compression changes the values, while the attribute table, the statistics and the messages were made beforehand and describe the original cells.

- FIXED:  `burn_severity.copy_raster_in` (MTBS, RAVG, BAER and Load Burn Severity Bundle).  The call now runs inside `arcpy.EnvManager(extent=None, cellSize=None, snapRaster=None, outputCoordinateSystem=None, mask=None, compression="LZ77")`.
- BY DESIGN:  `hillshade.py` 273, 1284, 1736.  The Hillshade tools honor these environments through Copy Raster, and their help says so.
- The five grid environments (Output Coordinate System, Extent, Snap Raster, Cell Size, Mask) and the Compression environment are two separate matters.  Every Copy Raster call of the toolbox was read on 26 December 2026.
- FIXED (26 December 2026), the grid environments:  Kernel Density Proportion Surface (`kernel_density.run_proportion_surface`), Chi-Square Transform (`mahalanobis.run_chi_square_transform`), LSRI on DEM and LSRI on Contour Polylines (`lsri._deliver_lsri`).  The copy that delivers the raster now runs inside `mahalanobis.raster_copy_env`.  Seen before the fix:  with an Extent, a Cell Size of 45 and an Output Coordinate System set, a raster of 100 by 120 cells of 30 m came out as 57 by 66 cells of 45 m in the other coordinate system, in each of the three tools tried.  LSRI on Contour Polylines still takes the Extent environment, which its own code reads.  Each tool's built-in help and web page now has a paragraph on environments (the Proportion Surface help already said it honors none).
- ALREADY SHIELDED from the grid environments, by `mahalanobis.neutral_grid_env` (Jeff's decision of 15 August 2026:  neutralize them around every copy, and say so in the help):  `aspect_tools._finish_reclass`;  `topographic_tools._deliver_output` (through which `aspect_tools`, `diversity_tools`, `hsm_tools`, `invert_raster`, `land_facet_density`, `land_facet_mahalanobis` and `least_cost_corridor` also deliver);  `tpi_tools._deliver_class_output`;  `naip_imagery._deliver`;  and the scratch copies of an INPUT in `mahalanobis` and `hillshade`.
- BY DESIGN:  the Hillshade tools honor the grid environments through Copy Raster, and their help says so.
- SETTLED (Jeff, 26 December 2026:  "Leave Kernel Density Enhanced and Mahalonobis alone."), the grid environments in two tools that build their own grid from them and say so in their help:  Kernel Density Enhanced (`kernel_density`, the copy after `kd_gen.tif`) and Mahalanobis Distance Raster (`run_mahalanobis_raster`).  Their last copy applies the same environments a second time.  MEASURED on 26 December 2026 (each tool run as the code is, and with that copy shielded, under six sets of environments):  the same output with nothing set, with a Cell Size alone, and with an Output Coordinate System with or without a Cell Size.  DIFFERENT with an Extent, a Cell Size of 45 and a Snap Raster together:  Kernel Density Enhanced delivers a raster that lies 30 m from the one it computed, its values resampled;  Mahalanobis Distance Raster delivers the same values 15 m from where they were computed.  DIFFERENT for Mahalanobis with an Extent alone:  one row more.  So the second pass is not harmless, and shielding it would change what these two tools deliver in those cases.  Not shielded, and not to be shielded;  the two call sites say so.
- FIXED (26 December 2026), THE COMPRESSION ENVIRONMENT.  Jeff:  "I would prefer to not allow lossy compressions within our raster-generating tools."  MEASURED first (four small rasters, copied into a file geodatabase and to GeoTIFF under each setting, read back cell by cell):  LZ77, LZW, PackBits, RLE, NONE and LERC 0 keep every value;  JPEG changes 8-bit values (and moves NoData cells) and FAILS on every other kind of cell;  JPEG 2000 at 75 changes 8- and 16-bit values in a geodatabase and fails on 32-bit cells;  LERC with an error changes decimal values in TIFF;  JPEG_YCbCr and CCITT_1D fail to TIFF.  So before the fix a project with Compression set to JPEG stopped nine of the ten tools tried with "Failed to execute (CopyRaster)".  THE RULE (`mahalanobis.lossless_compression`, and `raster_copy_env`, which is that and `neutral_grid_env` together):  a setting known to keep every value is used as the user set it;  any other gives way to LZ77 for the tool's own copy and is put back afterwards;  the run says so once (the toolbox empties the mark at the start of each run, in `_scripting_hint`).  WHERE:  every Copy Raster named above;  the Hillshade tools' copies;  Kernel Density Enhanced;  Mahalanobis Distance Raster, and the copies, the Project Raster and the Polygon to Raster that bring its inputs onto its grid.  `burn_severity.copy_raster_in` and `naip_imagery._deliver` keep their own, older rule (always LZ77, and nothing said).
- COMPILED (build 1.127.121.10, 26 December 2026):  `LandFacetWindow.CopyIntoGeodatabase` (C#) passes `compression: "LZ77"`.  The parameter is in Esri's reference for `MakeEnvironmentArray` (Pro 3.8).
- SETTLED (Jeff, 26 December 2026:  "Leave Clip Data as it is."):  Clip Data (`clip_tools`, Clip and Project Raster) copies the user's OWN rasters and obeys the Compression environment.  A user may want JPEG for clipped imagery.
- READ, NOT RUN (26 December 2026):  the Land Facet window's copy (C#, `CopyIntoGeodatabase`) names only two environments, Overwrite and Compression.  Esri's reference for `MakeEnvironmentArray` does not say what the environments left out are set to.  EXPECTED, not proven:  the project's own Extent, Cell Size, Snap Raster and Output Coordinate System apply to that copy, as they did to the Python tools before their fix.  Only a facet raster saved into a geodatabase goes through it;  one saved as a GeoTIFF is written directly.  To prove it and to fix it takes one run of the window in ArcGIS Pro with an Extent set, so it WAITS FOR JEFF.
- MEASURED with arcpy (26 December 2026), on scratch data:  Copy Raster into a geodatabase obeys the Extent, Cell Size, Snap Raster and Output Coordinate System environments.  A raster of 200 by 150 cells of 30 m came out as 75 by 66 cells of 45 m in another coordinate system.  With the four environments named from the raster itself (its path for the first three, its coordinate system as text for the fourth) the copy has the raster's own grid and values, also for cells that are not square.
- FIXED (build 1.127.123.12, 26 December 2026;  tried by Jeff in ArcGIS Pro on 27 December 2026):  the Land Facet window's copy names those four environments from its temporary GeoTIFF.  His test:  with the project's Cell Size environment set to 90, a facet raster saved into a geodatabase came out with cells of 30 m.  Read afterwards:  2,845 columns by 2,261 rows, LZ77, and the cell count of each of the 14 facets is the one the run reported (5,281,284 cells in all).  The temporary GeoTIFF was removed.  Only the Cell Size environment was tried in the window;  the Extent, Snap Raster and Output Coordinate System environments were measured with arcpy alone.
- DONE (26 December 2026, at Jeff's word):  the built-in help and the web page of every tool that writes a raster now say which Compression settings are used:  32 more built-in help files (28 tools that deliver through the shared copies, and the four burn severity tools, whose rasters are always LZ77) and their 32 pages.  PRISM Climate Data and ERA5 Climate Data write their files without Copy Raster, so the environment has no part in them and their help says nothing of it.
- The suite:  `claude_tests/raster_env_test.py`, 94 checks.  Each tool is run with nothing set and with environments set (an Extent off the cells, a Cell Size of 45, another Output Coordinate System, Compression JPEG 75, and once LERC 0.5 to a GeoTIFF), and the two outputs are compared cell by cell.  Against the engines of commit e545175 the same tool checks failed 12 times with JPEG set and 12 times with only the grid environments set.  STILL OWED before the release, by the agreed way for code that every raster output runs through:  one independent read, and the suite chain once.


## 2. A failed run destroys the output of an earlier run

Two forms.  (a) Our own code writes its working file at the final path and removes it when the run fails.  (b) ArcGIS deletes an existing output dataset before `execute` starts, whenever overwriting is allowed, so a run that then fails or is refused leaves nothing.

- FIXED, form (a):  `burn_severity._run`, rasters into a folder.  A raster is now cut in a folder of the run's own inside the scratch folder and replaces the earlier file in one step, only when it is whole (`put_in_folder`).
- FIXED, form (a):  `burn_severity_bundle._run` deleted the earlier raster before it had read the bundle's file.  The earlier raster is now replaced only when the new copy is ready.
- FIXED, form (b), for an output FILE:  PRISM Climate Data and ERA5 Climate Data.  Jeff, 25 December 2026:  "I prefer that it writes beside the old filename and swaps only on success."  The file to write is now an INPUT parameter of the tool, so ArcGIS no longer removes it;  the tool writes the new file beside the old one and puts it in place only when it is whole (`prism_climate.put_in_place`), a failed, refused or cancelled run leaves the earlier file and its side files as they were, and a new derived output, first of the outputs, names the file written.  Because ArcGIS no longer applies its own "allow tools to overwrite" setting to an input, the tool applies it itself (`may_replace`).  A model built on the released PRISM tool must be wired again.
- OPEN, form (b), for an output FEATURE CLASS or TABLE:  judged in `gbif_occurrences`, `inaturalist_observations` and `era5_summary`.  Every online data window allows overwriting (`OnlineToolRunner.cs` 83), so the same holds for all of them, and for every other tool of the toolbox run with overwriting allowed.  Not yet put to Jeff as a question of its own.
- SAID IN THE HELP (25 December 2026), form (b):  GBIF Species Occurrences and iNaturalist Observations (the output parameter and the page's section on the geoprocessing tool), Summarize PRISM Data and Summarize ERA5 Data (the output table).  iNaturalist's page said it only of a cancelled run.
- SAID IN THE HELP (26 December 2026), form (b):  the other Online Data and summary tools that write a feature class or a table.  MTBS, RAVG and BAER Burn Severity (the perimeters, which said only "is replaced"), Load Burn Severity Bundle (the perimeters and the summary table), Weather Station Data (the stations and the table of values) and Summarize Weather Station Data (the table and the table of the accuracy test):  the hover help of each output and its row on the page.
- NOT DONE, a question for Jeff with the OPEN line above:  the help of the toolbox's other tools says nothing of it.  ArcGIS does the same to every tool's outputs, its own included.
- SAID IN THE HELP (25 December 2026), form (b):  Movebank Animal Tracks (both output parameters, and the page's step on Cancel).  The reviewers' run:  after a run that was refused for an unknown animal, both outputs of an earlier run were gone.
- FIXED, form (a):  `prism_climate` and `era5_climate` (the working files are in a folder of the run's own, and the swap above).
- CHECKED (26 December 2026), no fault, form (a):  NAIP Imagery writes each raster under a working name of its own, beside the output or in the scratch folder, and removes the earlier raster only when its replacement is whole (`_part`, `_deliver`).  Movebank Animal Tracks and Weather Station Data write each downloaded file through a `.part` file and give it its name when it is whole.
- A rule to keep straight:  "a cancelled or failed run removes its output" means what THIS run wrote.  It never means a dataset that was there before the run began.


## 3. A file that another program has open stops the run

A bare `os.remove`, `os.replace` or Delete on a file in the user's folder raises PermissionError when ArcGIS Pro has the file in a map, and the run ends with a bare Python error.

- FIXED:  `burn_severity._run`.  The run now goes on, leaves the earlier raster as it was, names it in a warning and still names it in the perimeters.
- FIXED (26 December 2026):  Load Burn Severity Bundle into a folder.  When a program held an earlier run's raster open, the run stopped after three tries.  It now leaves that raster as it was, goes on with the others, and names it in a warning (`burn_severity.held_open`), as the fire tools do.
- FIXED:  PRISM Climate Data and ERA5 Climate Data (`prism_climate.in_use`, `layers_showing`, `remove_layers`, `put_in_place`, `next_free_name`).  The layers that the tool itself adds for its netCDF file keep the file open, so a second run under the same name could never replace it (ERROR 000601 before the fix).  A file that is in use with no layer of it found stops the run at the start, before anything is asked of the provider.  With layers found, the run goes on, removes them just before the swap and adds the new ones.  If the file still cannot be replaced, the finished file is kept beside it as `NAME_2.nc` and the run says so.  NOT SEEN IN PRO:  whether removing a layer from a map frees the file at once (Jeff's trial after the build;  the switch is `prism_climate.RELEASE_LAYERS`).
- FIXED (26 December 2026):  Movebank Animal Tracks (`download_file`).  A kept file of a dataset that a program holds open could not be replaced, and the run ended in the unexpected-error report.  It now ends in words that name the file and say to close it.
- CHECKED (26 December 2026), nothing to fix:  Weather Station Data tries a kept file again and goes on with the kept copy.  NAIP Imagery writes no file but its output rasters, and ArcGIS Pro itself refuses to start a run whose earlier output it cannot remove.  The only tools that add a layer of a file they wrote are PRISM Climate Data and ERA5 Climate Data (fixed above), the three summary tools (the table is an output parameter, so ArcGIS handles it) and Clip Data (which swaps its outputs in only when they are whole).


## 4. Text cut to its field's length without a word

- FIXED:  the `comment` field of the burn severity perimeters, 255 characters, now 2,000, in both engines.  Measured on the whole catalog on 25 December 2026:  the longest comment is 1,899 characters (RAVG), and 1,006 of 1,789 RAVG comments were longer than 255.  Any text that is still longer than its field is cut as before, and the run now says so (`burn_severity.cut_note`).
- FIXED (entry 92):  `gbif_occurrences.py`, `inaturalist_observations.py` and `movebank_tracks.py`.  Each cuts by UTF-16 units and says how many values it cut.
- CHECKED (26 December 2026), no fault:  `locoh.py` (`_write_rows`).  The only text it writes is the Individual ID, and the field is made as long as the longest ID of the run (`_id_field_def`), so nothing is cut in a geodatabase.  In a shapefile the field stops at 254 characters, which is dBASE's own limit.
- FIXED (26 December 2026):  Load Burn Severity Bundle.  A raster path longer than the 255 characters of the summary's `raster` column was cut without a word.  The run now warns and says how many rows.


## 5. A source lists one record more than once, and it is written more than once

- FIXED:  `burn_severity._run`.  The fire catalog lists some assessments two or three times, in rows that differ only in the comment (RAVG:  3 repeated rows in 2 assessments; BAER:  1; MTBS:  none, on 25 December 2026).  One row of each is kept, the catalog's first, as the window's list already did, and the run says how many were left out.
- FIXED (25 December 2026;  this line still said OPEN until 26 December):  Movebank Animal Tracks.  The repository lists some files twice (one data file under two entries, the same name, size and MD5), and every fix was loaded twice.  Each such file is now loaded once, and the run says so (`movebank_tracks.py`, about lines 384 and 1308).
- CHECKED (26 December 2026):  GBIF's search keeps each record once by its key and says how many came again (`seen`, `pages_words`).  iNaturalist asks for each page as "the observations above the last ID", in the order of the IDs, so no observation can come twice.  Weather Station Data reads NOAA's lists as whole files, not in pages.
- FIXED (26 December 2026):  the burn severity catalog (`_search`) kept a fire that came on two pages twice.  Each fire is now kept once, by the catalog's own ID.


## 6. A file taken as "already here" because its size is the same

- FIXED:  `burn_severity_bundle.unpack` (zip:  the size and the zip's checksum must both agree) and `untar` (a file unpacked before the archive was last written is unpacked again).  Two bundles saved under one file name are also kept apart now, each in a folder of its own.
- FIXED (26 December 2026):  Movebank Animal Tracks (`download_file`, `md5_of`).  A kept file was taken for the repository's file when its size was the same.  Where the repository lists the file's MD5 checksum, the kept file must now have it too, or it is fetched again;  and a file just fetched whose bytes do not have that checksum is asked for once more and never kept (entry 55).
- Searched on 25 December 2026:  no other engine in `Toolboxes` compares sizes in this way.


## 7. A window's note about a limit, tested after a filter has shortened the list

- FIXED (waits for a build):  `BurnPanel.SearchNote`.  The catalog search stops at 2,000 fires, oldest first; the note was tested after a polygon study area had chosen among them, so with a polygon layer it was never shown.
- CHECKED (26 December 2026), no fault:  each engine tests its limit against the provider's own count, before any filter of its own:  GBIF's 100,000 records of a search (`total > MAX_SEARCH`), iNaturalist's 2,000,000 observations (`total > MAX_OBSERVATIONS`), and Movebank's warning for a large fetch (the bytes still to fetch).


## 8. Two outputs that are the same dataset

- FIXED:  Weather Station Data.  Given one name for the station feature class and the table, the table replaced the stations and the run still said it wrote both; in a folder, `Weather.dbf` beside `Weather.shp` left no shapefile.  The test is shared now:  `mahalanobis.same_dataset(a, b)` and `mahalanobis.same_dataset_words(a, what_a, b, what_b)` (one name in one geodatabase, also inside a feature dataset; in a folder the same name as `.shp`, as `.dbf` or with no extension).  It is asked in `updateMessages` and again at the start of the run.
- FIXED (26 December 2026;  this line said OPEN until then):  Summarize Weather Station Data compared the two paths letter for letter (`weather_station_summary._same_path`), so `NAME` beside `NAME.dbf` in a folder passed.  See the two lines below.
- FIXED FOR EVERY TOOL (26 December 2026):  the toolbox now asks it once for all its tools (`mahalanobis.outputs_clash`, in `_output_name_clashes`, which already guards every tool's dialog and the start of every run).  Every pair of outputs that a user fills in is compared, and a pair that is one dataset is refused in the dialog and again at the start of the run:  the same name in one geodatabase, NAME beside NAME.shp or NAME.dbf in a folder, and NAME beside NAME.tif for rasters.  So the tools listed here on 25 December need no check of their own.
- FIXED (26 December 2026):  Summarize Weather Station Data.  Its own comparison of the two tables (`_same_path`) now also asks `same_dataset`, so `NAME` beside `NAME.dbf` in a folder is refused when the tool is called as a function too.


## 9. A kept file used without a word when the provider cannot be asked whether it is current

- FIXED:  Weather Station Data (`ensure_file`).  When NOAA refused the question or could not be reached, the kept copy was used and the run said nothing, so the messages, the access date of the citation and the note on how current the data are all read as if the files were NOAA's of that day.  The run now warns, with the number of files, what the server said and the days of the kept copies (`unchecked_note`), in the messages and in the metadata.
- FIXED:  PRISM Climate Data (`Service.folder_dates`, `listing_dates`).  Annual and long-term grids were never fetched again, though the message said to run the tool again for a newer version.  A kept grid of those kinds is now compared with the day PRISM's own folder listing gives for it (one page for each variable and year in doubt), and the run warns when the listing could not be read.  In the same fix:  `release_dates` gave an empty answer for "PRISM did not answer" as well as for "nothing was released", and now tells the two apart.
- CHECKED (26 December 2026), nothing to fix:  ERA5 Climate Data and NAIP Imagery keep no download from one run to the next (ERA5 works in a temporary folder of the run;  NAIP reads the images where they are).  Movebank Animal Tracks asks the repository for the list of a dataset's files in every run, stops when it cannot, and uses a kept file only when it has the size and the checksum the list gives (entry 6).


## 10. Names that the user typed, compared letter for letter with a provider's list

- FIXED:  Weather Station Data.  Station IDs were put in capitals and then compared with NOAA's IDs as NOAA spells them; NOAA spells 1,679 daily IDs and 96 hourly ones with small letters, so those stations were used and still warned of as "in neither of NOAA's station lists".  `ids_in_catalog` compares without regard to case and names each ID in NOAA's spelling.
- FIXED:  Movebank Animal Tracks (`animals_asked`).  The animals asked for were split at every semicolon, trimmed, and then compared exactly with the file's identifiers, so an identifier that holds a semicolon, or has a space at an end, could not be asked for (the reviewers' made-up names:  "Wolf 7; F", "Bella ", " F12 " and a name in quotation marks);  a space at the end also parted the animal from its reference data.  Names are now compared trimmed on both sides, the longest run of pieces that is an identifier is taken first, and a name in quotation marks is tried without them.  How common such identifiers are is not known.
- FIXED (26 December 2026):  GBIF Species Occurrences (`source_keys`).  The sources to leave out are given by their GBIF dataset keys, and they were sent as typed.  GBIF compares a key letter for letter, so a key typed in capitals, or a title given in place of a key, left nothing out while the run said the source was left out.  The keys are now put in small letters, and text that is no dataset key stops the tool.
- CHECKED (26 December 2026), no fault:  an iNaturalist place name is compared without regard to case, with the place's name and with its full name (`resolve_place`).  A Movebank dataset is found by its DOI without regard to case (`find_package`), and a study by its number.
- NOT PROVEN LIVE:  an iNaturalist observer and project are passed to iNaturalist as typed, and iNaturalist finds them itself.  What it answers to a name it does not know was not asked;  see entry 90.


## 11. A provider's inventory that is older than its files

- FIXED:  Weather Station Data (`Station.has_data`).  For dates after the end of NOAA's hourly inventory, only a record that reported in the inventory's LAST month was taken to go on, so a record whose reports reach the inventory late was dropped though NOAA's files held its data.  A record that reported in one of the inventory's last 12 months is now asked for, and the file says whether it goes on (`STILL_REPORTING_MONTHS`; THE NUMBER IS JEFF'S TO CHOOSE).
- CHECKED (26 December 2026), no fault of this kind:  none of the three reads the newest date from a list.  PRISM Climate Data takes it from the calendar (daily data end yesterday, a month is asked for when it is over), and a grid PRISM does not have yet is reported as missing.  ERA5 Climate Data asks for the dates given and reports the time steps Copernicus did not send.  NAIP Imagery reads the years of an area from the catalog itself, at every run.


## 12. A choice fitted over days that lie outside the record

- FIXED:  Weather Station Data (`choose_end_hour`).  The hour at which built precipitation days end was chosen over every day asked for, also days past the end of the record, which have fewer hours; with dates that passed the record's end the choice moved by an hour and each day's rain was written a day late.  The choice is now made over the days the record covers whole.
- CHECKED (26 December 2026), none found:  the engines of the online tools and of the three summary tools were searched for functions that choose or fit over a span of days.  `choose_end_hour` is the only one.


## 13. An hour's precipitation taken from the last report of the clock hour

- FIXED:  Weather Station Data (`HourStore.add_file`, `routine_minute`).  NOAA's files hold airport reports filed a few minutes AFTER the routine report, in the same clock hour, which carry the running total of the NEXT hour (Sheridan, Wyoming, 8 July 2026:  23:53 UTC 4.6 mm, 23:55 UTC 0.3 mm).  The last report of the clock hour replaced the hour's total with the start of the next one.  An airport report after the station's usual routine minute is now counted in the next hour.  Measured on 7 airports against GHCN-Daily:  the summed differences fell by 25 to 48 percent, at every station.
- Searched on 25 December 2026:  no other engine reads NOAA's hourly reports (`era5_climate.HourStore` is a class of its own, for ERA5's hours).  Summarize Weather Station Data reads the tables this tool writes, so a table written BEFORE the fix keeps the earlier hourly values until the tool is run again.


## 14. Two columns planned under one name, and the wrong one renamed without a word

- FIXED:  Summarize ERA5 Data (`era5_summary.write_table`).  A file that holds `t2m` and also `t2m_max` and `t2m_min` plans two columns named `t2m_max` when the highest cell is asked for.  Named in the order planned, the statistic took the name and the variable became `t2m_max_1`, so the column `t2m_max` was not the day's highest temperature.  The table's own columns and the variables' own now take their names first, the statistic's column takes the other (`t2m_max_1`), and the run warns which column holds which.
- SETTLED (Jeff, 25 December 2026:  "Yes, for dBASE.  Otherwise you can make it long enough to be clear."):  a dBASE table keeps `t2m_max_1`;  in a geodatabase table the statistic's column, on a collision only, is named in the dialog's words (`t2m_highest_cell`, `t2m_lowest_cell`, `t2m_sd_of_cells`;  `LONG_KEYS`).  Names without a collision do not change.
- CHECKED (26 December 2026), no fault:  Summarize PRISM Data.  Its variables are PRISM's nine codes, none of which holds an underscore, and a statistic's column is the code, an underscore and a key (`stat_field`), so the two cannot have one name.  Only the copy of the user's own ID field can collide, and it gives way and the run says so (Jeff, 1 December 2026).
- FIXED (26 December 2026):  Summarize Weather Station Data.  NOAA's 61 element codes hold no underscore either, but the user names the columns of the counts of days, and a count named as one of the tool's other columns (`TMAX_N`, say) took that name or lost it by the order of the columns, without a word.  The run now warns and names both columns (`own_renamed`).


## 15. A feature that lies partly outside the data, summarized from the part inside without a word

- FIXED ALSO:  Summarize PRISM Data on 25 December 2026 (`prism_summary.reaches_beyond`, and `CatalogSource.covered` for grids cut to a smaller area; only a feature PARTLY outside is warned of).
- FIXED:  Summarize ERA5 Data (`reaches_beyond`, `beyond_words`).  A polygon or a polyline that reaches beyond the file's cells was summarized from the cells it has inside the file, and nothing said so.  The run now warns and names the features.
- CHECKED (26 December 2026):  Summarize PRISM Data warns of a feature that reaches beyond the file's rectangle (fixed 25 December).  Cells that hold no value inside the rectangle (the sea, the ground outside the conterminous United States) are left out, the column `N_Cells` says how many cells stand for the feature, and a feature with no value at all is warned of.  A feature with SOME such cells brings no warning.
- CHECKED (26 December 2026):  Slope Zonal Statistics and Aspect Zonal Statistics warn of a zone that does not overlap the raster;  a zone that is partly beyond it is summarized from the cells inside, and the column `COUNT` says how many.  Topography along Lines and Extract Slope to Points say how many features and points lie on NoData or outside the raster.  The Land Facet and Corridor tools were not read for this.
- LEFT FOR JEFF:  whether a zone that is PARTLY beyond the raster should bring a warning in the zonal tools, as it now does in the summary tools.  It would be a new warning in several released tools.


## 16. A cell with a value in some time steps of a period and none in others

- FIXED (the silence):  Summarize ERA5 Data (`gap_words`).  Such a cell is left out of the whole period, so a month with one empty day was written as empty, or a polygon's mean was of fewer cells, while `N_Steps` counted every day and no message said anything.  The run now warns, with the variable and the periods, and says when no cell is left.  The numbers are unchanged.
- SETTLED (Jeff, 25 December 2026):  the tool goes by what ERA5 gives.  A time step in which no cell has a value is in the file and is counted in N_Steps;  it is not a time step that the period lacks, so "Keep periods that lack some of their time steps" does not reach it.  The field's definition, the warning and the help page say so.  No number changed.
- CHECKED (26 December 2026):  Summarize PRISM Data.  The grids of one PRISM file share their cells, and a cell either has a value at every date or at none, with two exceptions that the run reports:  the file's last dates when PRISM had not yet issued them ("hold no values"), and grids of different extents in one folder ("a value in some periods and none in others").  No silent case was found by reading;  no file with a hole in the middle of its dates was made to try it.


## 17. A name that the provider treats as a synonym, searched for under its own key without a word

- FIXED:  GBIF Species Occurrences (`resolve_taxa`, `synonym_words`).  Felis concolor wrote 0 points where Puma concolor wrote 9.  SETTLED (Jeff, 25 December 2026:  "a search for a species with synonyms should get all instances of the species"):  a name or a key that GBIF treats as a synonym is searched under GBIF's ACCEPTED key, the run says so, and after the fetch it counts the records that are filed under older names (`filed_under_older_name`, `older_words`), in the messages and in the metadata.  This changes which records a released tool returns.
- FIXED (26 December 2026):  iNaturalist Observations (`_taxon_in_use`, `resolve_taxa`).  A NAME is looked up among iNaturalist's active taxa only, and an older name that iNaturalist keeps for a taxon finds that taxon;  the run now says which taxon iNaturalist files the typed name under.  An ID of a taxon that iNaturalist marks inactive was searched as given.  Where iNaturalist's answer names the one taxon that took its place, that one is now searched and the run says so (Jeff's rule for GBIF's synonyms);  otherwise the run notes that the taxon is inactive.  NOT PROVEN LIVE:  iNaturalist's answer for an inactive taxon was not asked for.


## 18. Several names between commas, of which the provider reads the first

- FIXED:  GBIF Species Occurrences (`names_after_commas`).  Given "Puma concolor, Antilocapra americana", GBIF reads the first name and calls it an exact match; the second species was dropped.  SETTLED (Jeff, 25 December 2026):  the run STOPS and says to separate names with semicolons (`comma_words`);  a comma inside an authorship ("Linnaeus, 1771") does not stop it.
- CHECKED (26 December 2026), no fault:  iNaturalist Observations compares a name with iNaturalist's exactly, so two names between a comma match no taxon and the tool stops;  the error now adds "Separate several names with semicolons, not commas."  GBIF's sources to leave out are tested as keys (entry 10), so a list between commas is refused there too.  Movebank's animals were fixed under entry 10.  NAIP Imagery takes one year and no list.


## 19. A kept file named after the output, replaced by the file of another run

- FIXED:  GBIF Species Occurrences (`kept_zip_path`).  GBIF's zip is kept as `Data_Downloads\<output name>.zip`; two outputs of one name in two geodatabases shared it, and the second download replaced the first one's file without a word.  A file there is now replaced only when it is the file of the same download; another file stays, and the new one is named `<name>_<key>.zip`.
- FIXED EARLIER (entry 6):  two burn severity bundles saved under one file name.
- FIXED:  Movebank Animal Tracks (`folder_ident`, `downloads_folder`).  The folder of a dataset's original files was named for the output alone, so a second dataset under the same output name shared the first one's folder and README, and loading from that folder read both as one dataset.  The folder is now named for the output AND the dataset (the last part of the DOI without its period, or the study ID).  Loading from a folder warns and names the studies when its files come from more than one.
- CHECKED (26 December 2026), nothing to fix:  NAIP Imagery keeps no tiles.  Movebank's folder is named for the output and the dataset (fixed above).  The iNaturalist spool file is a temporary file of a name of its own for each run.
- LEFT FOR JEFF (small):  the layer file of default symbology is written beside the geodatabase as `<output name>_symbology.lyrx`, so two geodatabases in one folder with an output of the same name share that file, and the second run replaces the first one's.  The data are not touched.  Naming the file for the geodatabase too would change a file name that users have seen.


## 20. arcpy's `union` refuses two polygons that were densified and then projected

- FIXED:  `gbif_occurrences.study_area_polygons` (`_rebuilt`, and `_union` now tries again with polygons made anew from their vertices; a merge that still fails leaves the polygons unmerged and never stops the tool).  Two 500 m buffer circles in Web Mercator (true curves) raised `ValueError: <geoprocessing describe geometry object ...>` and the tool stopped with an "unexpected error".  The same function serves iNaturalist Observations and the three burn severity tools, so they are fixed with it.
- KNOWN:  `voronoi_tools._g_union` meets the same error for another cause (a coordinate system with no authority code) and goes around it through WKB.
- FIXED (26 December 2026):  one shared function now does it (`wildlife_geom.union`:  the shapes as they are, then made anew from their vertices, then merged with no coordinate system and given it back).  The five unguarded unions go through it:  `bottleneck_analysis.py` (the corridor and the two blocks), `burn_severity_bundle.py` (the parts of a perimeter), `crop_plots.py` (the clip polygons), `land_facet_termini.py` (the parts of a terminus) and `patch_analysis.py` (`_union_all`).  Each would have ended in the unexpected-error report on shapes in a home-made coordinate system, or on buffers that were densified and projected.  `locoh.py` already had its own guard.
- CHECKED (26 December 2026), nothing to fix:  Weather Station Data, Movebank Animal Tracks, NAIP Imagery, PRISM Climate Data and ERA5 Climate Data do not merge the polygons of a study area.  iNaturalist Observations and the burn severity tools use GBIF's guarded one (`study_area_polygons`).


## 21. A provider's list that names one file twice, taken as two files

- FIXED:  Movebank Animal Tracks (`list_files`).  The repository lists the data file of 10.5441/001/1.p1m75qn1 under two entries with one name, size and MD5; every fix was loaded twice (89,522 points of 44,761 events) without a word.  One entry is now kept for each name and size, and the run says which files were listed twice.
- FIXED (26 December 2026):  NAIP Imagery (`PlanetaryComputer.search`) keeps an image the catalog lists twice once, by its ID.  The burn severity catalog:  see entry 5.  The Movebank window's list of a dataset's files (`MovebankClient`, to be compiled) showed a file listed twice as two files;  it now shows it once, as the engine counts it.
- CHECKED (26 December 2026), nothing to fix:  PRISM Climate Data and Weather Station Data build the names of the files they fetch themselves (from dates and from station IDs), GBIF's download and ERA5's answer are one file each, and the paged readers of GBIF and iNaturalist cannot keep a record twice (entry 5).


## 22. An identifier compared as the provider writes it, when the provider writes it in more than one way

- FIXED:  Movebank Animal Tracks (`bare_doi`; C# `MovebankClient.BareDoi`, which waits for a build).  15 of 449 records (the newest) write the DOI as https://doi.org/10.5441/...; with only "doi:" removed it never equalled the DOI asked for, so those datasets could not be loaded by DOI or from the window, and their link was doubled.
- RELATED:  entry 10 (names typed by the user compared letter for letter).
- CHECKED (26 December 2026), no fault:  GBIF's taxon keys and dataset keys are compared as text on both sides, and the sources to leave out are put in GBIF's lower case (entry 10);  a download is taken by its key in one form only, and anything else is refused with the form shown.  iNaturalist's ids are compared as text on both sides.  The burn severity tools put fire IDs in capitals on both sides and compare map IDs as whole numbers.
- FIXED in the minor pass:  `describe_readme` in `movebank_tracks.py`.  It read only https://doi.org/10.5441/... from a README's citation, and the repository's older READMEs write "doi:10.5441/...":  files loaded from disk were reported with no DOI though their README gives one.  Both forms are read now.  The related publications of a record come as "doi:...", as "url:https://..." and as a bare DOI (`publication_address`).


## 23. One file that does not fit refuses the whole dataset, after the files were fetched

- FIXED:  Movebank Animal Tracks.  A published dataset with one CSV file that is no tracking file was refused whole, while the same folder loaded from disk, where files are chosen by their columns.  The published path now chooses the same way, names the files passed over, and stops only when none is left.
- THE GENERAL FAULT:  two paths to one result (from the provider, from disk) that choose their files by different rules.
- CHECKED (26 December 2026), no fault:  no other tool has two paths to one result.  The fire tools read their classes from the image service and send a request for bundles;  only Load Burn Severity Bundle reads a bundle.  NAIP Imagery keeps no files.  PRISM Climate Data and Weather Station Data put a fetched file on disk first and read kept and fetched files with the same function.


## 24. Files of a kind the tool does not read, left out without a word

- FIXED:  Movebank Animal Tracks.  A dataset's `.csv.zip` files were neither fetched nor named, and a dataset that keeps its fixes zipped ended "The dataset holds no location fixes".  SETTLED (Jeff, 25 December 2026):  the tool fetches them.  One small request for the head of each `.csv.zip` shows its columns;  a zipped file with location columns is fetched and read inside the zip;  the dataset's other files (zipped data without locations, documents, scripts) are named with their sizes and fetched only when the new box asks for them (`fetch_other`);  a fetch of more than 500 MB warns first.
- FIXED (26 December 2026):  Load Burn Severity Bundle (`find_passed_over`).  A folder with nothing the tool reads was named, but a raster or shapefile BESIDE the files that were read (a name in none of the bundle forms, a second shapefile) was left out without a word.  The run now warns and names them.
- FIXED (26 December 2026):  NAIP Imagery.  An image of the catalog's answer that lacks what the tool needs (a coordinate system, a rectangle, a cell size, a year, the file's address) was left out without a word, though the code's own note said it was counted.  It is now counted, and the run warns and names it.
- CHECKED (26 December 2026), no fault:  Weather Station Data stops with the file's name when a station file cannot be read.  GBIF Occurrences reads GBIF's Simple format with a note of the fields it lacks, refuses a species list, and refuses any other format ("does not contain a table this tool can read").


## 25. Only the first of several files of one kind is read

- FIXED:  Movebank Animal Tracks (`read_references`).  Only the first reference-data file was read, so animals described in the others had no sex and no life stage, without a word.  At least six published datasets have several.
- FIXED, the same with VALUES:  Movebank Animal Tracks (`describe_item`;  C# `MovebankClient.Read`, to be compiled).  Of the related publications of a record only the first was reported and recorded.  In a reviewer's saved catalogue 91 of 449 records name more than one.  All are now in the messages, the metadata and the window.
- FIXED (26 December 2026):  Movebank Animal Tracks, files already on disk (`readme_files`).  Of several README files in the folder the first by name was read, so a folder with two datasets could give the output another dataset's description, citation and terms of use.  The run now warns, names them all and says which one it read.
- CHECKED (26 December 2026), no fault:  Load Burn Severity Bundle reads every metadata file of a folder until one names the assessment.  A PRISM zip holds one grid and one `.info.txt` (PRISM Climate Data fetches one zip for each date), and Summarize PRISM Data reads every grid in a zip.  No `.prj` or auxiliary file is chosen by position.


## 26. Records with an empty key, gathered into one group as if the empty key were a name

- FIXED:  Movebank Animal Tracks.  Fixes whose row names no animal were joined across all tags into one track line with an empty name (27,280 km in the reviewers' case) and counted as an animal.  They now stay among the points, make no line, are not counted, and are warned of.
- FIXED (26 December 2026), the message only:  Concave Hull.  Points with no value in the group field were one group, with a hull of its own and an empty group value, and nothing was said.  The run now warns and says how many.
- CHECKED (26 December 2026), no fault:  the LoCoH tools leave out the points whose ID is Null or blank and say how many.  Kernel Density has no grouping field.  The three summary tools write one row for each feature and group nothing;  their charts say "mean of the features of each ..." when features share an ID value.  Attribute Summary and Weighted Statistics show Null as a case named `<Null>`.  Crosstab leaves out a record with Null in either field.
- LEFT FOR JEFF:  should Concave Hull leave out the points with no group value, as the LoCoH tools do, in place of building a hull around them?


## 27. A projected shape of many vertices taken to have short sides

- FIXED IN ALL FIVE:  `prism_climate.study_area_box`, `era5_climate.study_area_box`, `weather_stations.study_area_box`, `gbif_occurrences._to_wgs84` (which also serves iNaturalist and the burn severity tools), `naip_imagery._straightened`.  Each gave a projected shape more vertices along its sides only when it had fewer than 400; a polygon 400 km wide in UTM with 603 vertices and one straight north side lost a strip of cells along that side.  Every projected shape is now given vertices, whatever its count.  One check in each of the five suites, each seen to fail on the engine as committed.
- FIXED (26 December 2026):  the tools that lay zones or masks over a raster in another coordinate system (`clip_tools.with_side_vertices`, `project_shape`).  They projected a polygon by its vertices alone, so a long straight side lay off in the middle.  Vertices are now added along sides longer than 2 km before the shape is projected, in Slope Zonal Statistics and Aspect Zonal Statistics (`aspect_tools._zone_cursor`), the Habitat Suitability tools' masks (`hsm_tools.py`), Cumulative Surface, Least-Cost Corridor and Kernel Density's mask.  A shape no wider than 2 km is left as it is, so many small zones cost nothing.
- CHECKED (26 December 2026), nothing to fix:  Movebank's data come in degrees.  Clip Data does not project shapes itself (ArcGIS's own tools do the clipping).  The summary tools' `read_features` already add vertices.  The TPI tools project no study area.
- NOT FIXED, a shape with true curves AND long straight sides (a buffered rectangle):  it is left to the tool's own curve step, as before.
- LEFT FOR JEFF:  the line tools (Topography along Lines, Split Lines) project a polyline by its vertices too, so a line of two vertices 100 km apart is sampled along a slightly different path than the one drawn.  Adding vertices there would show in the output polylines.


## 28. A tidy-up that walks a folder the user gave, and removes what it did not make

- FIXED:  PRISM Climate Data (`_prune`).  With the downloads not kept, every empty folder anywhere under the folder given was removed, the user's own included, while the run said "This run deleted no files".  Only the folders the run itself made are removed now.
- THE RULE (Jeff's, for PRISM, and it holds for folders as for files):  a run never deletes what was in the folder before it began.
- CHECKED (26 December 2026), no fault:  the toolbox removes a folder in four places, and none is a folder the user gave.  `burn_severity.py` and `era5_climate.py` remove the temporary folder the run made for itself;  `prism_climate._prune` removes only the folders the run made (fixed above);  `mahalanobis.py` removes an `info` folder only when ArcGIS made it during the run and it holds nothing else.  Weather Station Data deletes only the files this run added and never NOAA's station lists;  ERA5 Climate Data deletes only its own temporary downloads;  NAIP Imagery keeps no tiles and removes only a GeoTIFF this run wrote;  Load Burn Severity Bundle unpacks beside the output and removes nothing.


## 29. A remembered setting replaced by a fallback, because the dialog offered the fallback as if the user had given it

- FIXED IN BOTH:  `prism_climate.folder_to_offer` and `weather_stations.folder_to_offer`.  With the remembered folder on a drive that is not connected and the default folder there, the dialog filled the box with the default folder, showed no warning, and the run then remembered the default in place of the lost folder, where the help says the tool goes on remembering it.  Nothing is offered now while the remembered folder cannot be found.
- CHECKED (26 December 2026), no fault:  ERA5 Climate Data and NAIP Imagery remember no folder.  The Weather Station Data window offers the default folder when the remembered one cannot be found, says so, and sends the tool an empty box in that case, so the default is not remembered in its place (`StationsPanel`, `FolderInUse`).  The GBIF window remembers choices and no folder.  Favorite Datasets shows a dataset that cannot be found as missing and replaces nothing.


## 30. A dBASE table named as a shapefile in the folder:  ArcGIS deletes the whole shapefile

- FIXED FOR THE THREE SUMMARY TOOLS (one shared check):  `mahalanobis.shapefile_beside_table`, asked by `prism_summary.output_problem`, which Summarize PRISM Data, Summarize ERA5 Data and Summarize Weather Station Data all use, in the dialog (where the error stops ArcGIS's deletion) and at the start of the run.  With overwriting allowed, the output `transects.dbf` beside `transects.shp` left only the new table; given as the tool's own input, the shapefile was destroyed at launch (ERROR 000732 on the input).
- FIXED FOR EVERY TOOL (Jeff, 25 December 2026:  "A, and give both cases the same check"):  the toolbox does it once for all its tools (`_output_name_clashes` and `_guard_output_names`, applied in `Toolbox.__init__` to every tool's `updateMessages` and `execute`), for every output parameter that is a table or a feature class.  The MIRROR case is refused too (`mahalanobis.table_beside_shapefile`):  an output shapefile `NAME.shp` where a table `NAME.dbf` stands alone.  Measured in Pro 3.8.1:  ArcGIS deletes that table and then fails, with overwriting on or off.  Names that a tool works out itself are asked before anything is written (`TableTarget`, Fill Corridor Holes, Clip Data).  The C# side (`GpTables.cs`) was already safe:  it numbers a name whose `.dbf` is there.  Suite:  `claude_tests/output_name_guard_test.py` walks the 79 outputs of 49 tools.
- CHECKED (26 December 2026):  `output_name_guard_test.py` walks `Toolbox().tools`, so a new tool is tested without being listed.  An output whose path holds a model variable cannot be tested in the dialog;  the same check runs again at the start of `execute`, when the path is whole.  That is the design, and nothing is open.


## 31. A file that cannot be read, reported under another cause

- FIXED:  Summarize PRISM Data (`scan_folder`, `Catalog.unreadable`).  A zip file that could not be opened was counted among the files "whose names are not PRISM's" and passed over; the table held the other months and nothing named the damaged file.  SETTLED (Jeff, 25 December 2026):  the run STOPS when the damaged zip's grid (variable and date, read from its name) is one the run asks for and no readable copy of that grid is in the folder (`damaged_needed`, `damaged_stop_words`);  a damaged zip the run would not read anyway only warns.
- FIXED:  Movebank Animal Tracks.  A zipped data file that cannot be opened, or is damaged inside, stops the run;  it is not read as a file that holds no fixes.
- FIXED:  Movebank Animal Tracks (`not_utf8`, `scan`).  A file on disk in the Windows code page was refused as "no data file in Movebank's format" (the reviewers' run).  The error now names the file and its encoding.  With it:  a run that writes nothing because no time or coordinate could be read (a file that another program saved again) no longer says that no fixes matched the animals and dates asked for (entry 70).
- FIXED (26 December 2026), with entry 24:  Load Burn Severity Bundle.  A raster of BAER's older form that cannot be opened is passed over in `find_older`.  It was left out without a word;  the new warning for files beside the ones that were read names it and gives both causes (a name the tool does not know, or a file that cannot be opened).
- CHECKED (26 December 2026), no fault:  PRISM Climate Data stops and names a kept zip that cannot be opened and says to delete it and run the tool again.  Weather Station Data stops and names a station file that cannot be read.  NAIP Imagery keeps no tiles.  Favorite Datasets marks a dataset it cannot find as missing.


## 32. A study area on both sides of the 180th meridian, turned into a band round the globe

- FIXED (refused):  ERA5 Climate Data (`era5_climate.lies_across_180`, `_lon_spans`, in `study_area_box`).  Two points at 179.6 E and 178.8 W gave the rectangle 178.8 W to 179.6 E, 1,436 cells wide, and the tool asked Copernicus for it without a word.  The features' stretches of longitude are now gathered, and where the widest empty gap is not the one at 180 degrees and is 180 degrees or wider, the run stops with the message the tool already had for a rectangle across the meridian.
- FIXED (taken across the meridian, which replaces the refusal;  Jeff, 25 December 2026):  ERA5 Climate Data.  A rectangle's longitudes may run on past 180 (170 to 190, or -190 to -170), up to the whole circle;  a layer whose features fit in half the globe across the meridian is taken that way, and the run says so and gives the numbers for the other way round (`longitude_band`, `_placed`, `Window.area`).  Copernicus is asked with west greater than east (seen on 25 December 2026 for ERA5 single levels;  not seen for ERA5-Land or the monthly means), and the file's longitudes run on past 180.
- FIXED:  Summarize ERA5 Data for Features (`to_the_files_side`).  A feature at 178.8 W is matched to the file's cell at 181.2.  Measured:  projecting a shape to WGS 84 parts it at the meridian, so whole parts are moved, never single vertices.
- ALREADY RIGHT:  Weather Station Data (`lon_span` returns west greater than east and the tool asks both sides).
- FIXED on 25 December 2026 in the minor pass (entry 95):  GBIF Species Occurrences and iNaturalist Observations, which share `gbif_occurrences`' study-area code.  The reviewers' run of iNaturalist across the meridian counted 27,527,353 observations in "the rectangle around the study area".
- ALREADY RIGHT (checked 26 December 2026):  the burn severity tools.  A study area across 180 degrees of longitude is asked for on each side of the meridian, a fire on both sides is kept once, and the run says so (`burn_severity._run`, fixed 25 December with entry 95).


## 33. A stored secret that cannot be a secret, put into a request header and quoted whole in the error

- FIXED:  ERA5 Climate Data (`could_be_key`, `stored_key`, `Service._call`).  A saved key with a line break in it made Python's own HTTP code refuse the header with an error that quoted the whole text, and the tool printed that error and put it in the report that asks to be e-mailed.  The key is now held to the window's rule (8 to 200 printable characters, no space) before anything is sent, and the message names where the key is kept and no part of it.
- CHECKED (26 December 2026):  Weather Station Data keeps no token and sends no sign-in at all.  GBIF and Movebank send the user name and password encoded (`base64`), in the engines and in the windows, so a line break in either cannot make an error that quotes it.  The Copernicus window tests a typed key by `CouldBeKey` before it is sent.
- FIXED (26 December 2026, to be compiled):  the Copernicus window's list of accepted licences (`AcceptedLicencesAsync`) sent the SAVED key with no such test.  It is now tested first, and a saved text that cannot be a key is not sent.
- FIXED (26 December 2026):  what a server says back (entry 127).


## 34. A list made for the longest case, cut up without regard to the case in hand

- FIXED:  ERA5 Climate Data (`Ask.halves`, `plan_asks`, `Group.waits_for`).  A request too large for Copernicus is cut in two, and its list of days, 01 to 31, was halved as it stood:  a February on a large study area came down to a request for the days 30 and 31, and the run crashed after its first download ("day is out of range for month").  Only the days the month has are now shared out.
- CHECKED (26 December 2026), no fault:  ERA5's list of the days 01 to 31 is the only fixed list in the six engines, and it is fixed.  The three summary tools and Weather Station Data make their periods from dates and from the calendar's own length of each month;  none slices a list of 31 days, 12 months, 24 hours or 366 days.


## 35. A fetch in pages that ends at the first short or empty answer, and is never compared with the count

- FIXED:  iNaturalist Observations (`Patience`, `_fetch`, `short_words`, `count`).  An empty answer, an error sent as a good answer, an empty list or a list of 199 in the middle of a fetch ended it, and 400 of 5,000 observations were written as a finished result.  An answer without its list of results is now a failed request (waited for and asked again);  a short answer short of the count is not the last;  an empty one short of the count is asked once more;  and the run warns when it fetched another number than iNaturalist counted.  An answer to the count with no count in it is an error, and no longer "nothing matches".
- FIXED (26 December 2026):  the burn severity catalog (`_search`).  A short page was always taken for the last, and the catalog's count was never looked at.  Where the catalog's answer carries its count (`numberMatched` or `totalFeatures`), a short page short of the count is no longer the last, an empty one is asked for once more, and a list that still stops short ends the run in words.  NOT PROVEN LIVE:  whether the real catalog's answer carries that count was not asked;  where it does not, the reader works as before.
- FIXED (26 December 2026):  Movebank Animal Tracks (`list_files`) compares the files listed with the repository's own count (`totalElements`) and stops in words when fewer were listed.  NAIP Imagery (`search`):  a page with no images that still names a next page ended the list, which was then called complete;  the next page is now asked for.  After two such pages in a row the catalog is asked no more and the list is not called complete (`EMPTY_PAGES`):  without that, a catalog that went on sending empty pages would have been asked up to 400 times in one run.
- CHECKED (26 December 2026), nothing to fix:  Weather Station Data reads no list in pages.  GBIF's search and iNaturalist compare what came with the count and say so.  GBIF's list of the sources of a download (`download_datasets`) is not compared with a count;  it supplies titles only, and a source without a title keeps its key.


## 36. A name that several of the provider's records bear, settled by a rule without a word

- FIXED:  iNaturalist Observations (`resolve_place`).  "Georgia" went to the country over the state and a town in Vermont, and the help said the tool stops and lists them.  SETTLED (Jeff, 25 December 2026:  "Stop and list the places instead, so user can choose which one they meant"):  the run STOPS and lists each place as it is to be typed, "Georgia (8857)", with its kind, its center and its rough width (`place_line`, `place_facts`).  A full name that only one place bears, and a bare id, still work.  "Arizona" stops too:  this changes a released tool's behavior for a script that gave a bare name.
- RELATED:  entry 17 (a synonym) and entry 18 (names between commas) in GBIF Species Occurrences.
- FIXED (the words):  iNaturalist Observations (`resolve_taxa`).  "Quercus" is a genus, a subgenus, a section and a subsection in iNaturalist (the reviewers' recorded run).  The tool stopped and listed them, which the help describes, with the advice "Give the scientific name, or the iNaturalist taxon id":  the scientific name was what had been given.  The advice is now the taxon id alone.  LEFT FOR JEFF:  to take the genus when the others are its own divisions would change what the tool does.
- CHECKED (26 December 2026), no fault:  iNaturalist Observations stops and lists the taxa when a common name fits more than one.  GBIF Species Occurrences stops when GBIF answers that a name has several equal matches ("Morus"), and otherwise names the taxon it took with its rank and key.  Movebank takes a dataset by its DOI, address or identifier and a study by its number, never by name.  Weather Station Data takes stations by ID only.  In the burn severity tools a fire name is a search text:  every fire whose name holds it is returned, and two fires of one name and year are told apart by the fire ID (Jeff's decision).


## 37. A field described by its name, where the provider's number means something narrower

- FIXED (the descriptions and the help):  iNaturalist Observations (`idCount`, `idAgree`, `idDisagree`).  The fields were described as counts of all identifications.  In 927 recorded observations iNaturalist's `identifications_count` is the sum of its agreements and disagreements in every one;  an observation with two current identifications, one the observer's own, has 1;  one whose only identification is another person's has 0.  The descriptions and the page now say what the numbers are.
- CHECKED BY READING THE TOOLS' OWN DESCRIPTIONS (26 December 2026):  Weather Station Data's elements and flags are written from NOAA's documentation, which the code cites by section.  The burn severity thresholds were compared with MTBS's own layer for six fires on 15 November, and the acres are described "as the program reports it" (the values 9,999 and 999,999 are an open question with Jeff).  Movebank's fields are Movebank's own columns, and the metadata send the reader to the Movebank Attribute Dictionary.  GBIF's coordinate uncertainty, individual count and issue flags are described in words that say no more than the Darwin Core terms do, as I know them.
- NOT DONE:  the GBIF and Movebank descriptions were not laid beside the providers' pages in this pass.  It is a reading of two documentation pages, and I can do it at Jeff's word.


## 38. A second, smaller request after the long one, whose failure throws the long one away

- FIXED:  iNaturalist Observations (`lineages`, `LineagesLost`).  One refusal (429) while the classification of the taxa was read, after 5,000 observations were fetched, failed the run and left no output.  The classification now has the fetch's waiting, and when it still cannot be read the points are written with what was read and a warning that says for how many taxa the ranks are lacking.
- ALREADY RIGHT:  the list of annotation values in the same tool (a warning and empty fields).
- CHECKED (26 December 2026), no fault:  GBIF Occurrences asks for the datasets of a download and for their titles after the fetch, and a failure of either only leaves each row with the source name its record carries.  Movebank asks for a study's terms BEFORE the fetch and for nothing after it.  Weather Station Data reads NOAA's station lists first.  ERA5 Climate Data only tells Copernicus to drop a request, and says so when it cannot.  The burn severity tools read the catalog first;  a raster that cannot be fetched is warned of and the perimeters are still written, and the later question about neighbouring fires never raises.  NAIP Imagery asks for nothing after its images.


## 39. A limit labelled "no more than", sent to a service that takes "less than"

- FIXED:  iNaturalist Observations (`acc_below` in the engine, `INatClient.cs` in the window, which waits for a build).  The limit was sent as iNaturalist's `acc_below`, which takes accuracies less than the number, so observations stating exactly the limit were left out under the label "Stated accuracy no more than" and metadata that said "at most".  The next whole number above the limit is now sent (accuracies are whole meters:  all 674 in the recorded answers).  This CHANGES A RELEASED TOOL'S RESULTS:  a run now also returns the observations at exactly the limit.
- CHECKED (26 December 2026), no fault:  GBIF sends its coordinate uncertainty and its years as "less than or equal" and "greater than or equal".  Weather Station Data keeps a station at exactly the distance.  Movebank's last day runs to its last millisecond.  iNaturalist's last date takes the whole day.  The burn severity tools have no size limit, and ask for the years from 1 January through 31 December.
- NOT PROVEN FOR EVERY RECORD:  the fire catalog's ignition dates.  The one recorded answer writes a date at midnight (`T00:00:00Z`), so "through 31 December" takes in the whole last day;  a record with a time of day on 31 December would be left out.  The filter is the one that has run against the catalog since the tools were released, and it was left as it is.


## 40. A provider asked about the study area's rectangle in degrees, when the output covers a larger rectangle

- FIXED:  NAIP Imagery (`catalog_box`, `lonlat_of_rectangle`, and the check of the plan in `_run`).  The raster is a rectangle in the UTM zone, which leans against the lines of longitude and latitude, so its corners reach beyond the study area's rectangle in degrees.  An image that lay only on a corner was never listed, and its cells were NoData under the untrue warning "No imagery of the year covers ...".  For a raster that is not cut to polygons the catalog is now asked about the whole of the raster's rectangle.
- NOT FIXED:  the same tool's dialog (`years_at`), which lists the years on the rectangle in degrees:  a year that lies only on a corner is not offered, though a run that names it now reads it.
- FIXED (26 December 2026):  Weather Station Data (`KM_PER_DEGREE_LAT`).  The first rectangle around the study area turned the distance into degrees of latitude at 111.32 km to the degree, which is too long below 60 degrees of latitude, so with a large distance the rectangle ended a little short to the north and south (about 0.6 km short for 300 km at 20 degrees) and a station in that strip was left out before its true distance was measured.  The shortest degree of latitude, 110.57 km, is used now.
- CHECKED (26 December 2026), no fault:  the burn severity tools ask the catalog by the rectangle in degrees around the study area's own shape in degrees, and each raster is the fire's own, not the study area's.  GBIF and iNaturalist were already right.


## 41. A provider's own year of a record, asked for by the dates of the calendar year

- FIXED:  NAIP Imagery (`PlanetaryComputer.search`).  A named year was asked of the catalog by the dates 1 January to 31 December and then matched on `naip:year`.  The catalog holds an image of NAIP year 2021 that was flown on 14 January 2022, so that year, which the dialog offered, was refused, or part of it came out NoData.  The catalog is now asked by `naip:year` itself (asked once on 25 December 2026:  it answers with that one image of the eight on its ground).
- CHECKED (26 December 2026), no fault:  in the burn severity tools the year IS the year of the ignition date, for all three programs:  the field is described so, and the catalog is asked by ignition dates.  Weather Station Data chooses stations by the years NOAA's lists give and then reads the days;  a station that holds no value between the dates is named in the messages.  PRISM and Movebank have no such year.


## 42. A parameter that holds private text, written to the metadata, the history, the messages and the error report

- FIXED:  MTBS, RAVG and BAER Burn Severity (the e-mail address for a bundle request).  Jeff, 25 December 2026:  "Remove it."  The address was in the output's metadata, in the Geoprocessing History, in the tool's messages and in the result's list of inputs, though the window's tooltip said it was not kept.  The parameter is now of the hidden-text kind (`GPStringHidden`), no message prints the address, and `error_report.py` writes "(hidden)" for the value of a hidden parameter of ANY tool.
- CHECKED (26 December 2026):  the parameters of GBIF Species Occurrences, iNaturalist Observations, Movebank Animal Tracks, ERA5 Climate Data, PRISM Climate Data, NAIP Imagery and Weather Station Data were listed from the toolbox.  None holds an address, a password or a key:  the sign-ins and the key are kept in Windows Credential Manager and are never a parameter.  The e-mail address of the burn severity tools is the only parameter of the hidden-text kind, and the burn severity window saves it nowhere.  A GBIF download key and an iNaturalist observer's name are public identifiers.  A folder or an output path inside a user's profile is recorded by ArcGIS Pro itself in the history of any tool.


## 43. Two things of one name, given one output name

- FIXED:  MTBS, RAVG and BAER Burn Severity and Load Burn Severity Bundle (`choose_raster_name`, `fire_id_in`).  Two fires of one name and year shared a raster name, so the second replaced the first.  Jeff, 25 December 2026:  "Fire ID."  The fire ID goes into the name only on a clash, and a second assessment of one fire is named with its map ID.
- FIXED (entry 19):  two Movebank datasets under one output name.
- CHECKED (26 December 2026), no fault:  NAIP Imagery takes one year, and its outputs bear the names the user gives.  Weather Station Data keys everything by station ID.  The GBIF and iNaturalist windows list each name with its key or id.  Movebank keeps animals of one identifier in two studies apart by study and warns of them.


## 44. One source fetched once for each row that points to it

- FIXED:  MTBS, RAVG and BAER Burn Severity (`fire_groups`, `fetch_classes(..., box=)`).  The Initial and the Extended row of one fire each fetched the same cells and wrote them twice.  There is now one request for each fire, year and product, and rows whose cuts hold the same cells name ONE raster (`ONE_RASTER`).
- CHECKED (26 December 2026), no fault:  Weather Station Data fetches by station and year, reads every element from the one file, and uses a file that is already there.  PRISM Climate Data fetches by variable and date.  NAIP Imagery reads only the cells it needs from each image, and keeps no file.  Movebank's file list is kept once by name and size (entry 21).


## 45. A cut from a provider's mosaic, labelled as one record's own data

- FIXED (a warning;  the cells stay):  MTBS, RAVG and BAER Burn Severity (`fires_holding`, `perimeter_cells`).  A raster fetched directly is cut from a mosaic of all the year's fires by one fire's perimeter, so cells where two perimeters overlap cannot be given to one fire;  the Haywire raster of 2022 held only cells that lie inside the Tunnel fire's perimeter.  Jeff, 25 December 2026:  "Leave cells in, but warn user."  When a raster covers a small part of its fire, the catalog is asked once, and the warning names the fire whose perimeter holds every cell.
- CHECKED (26 December 2026), no fault:  NAIP Imagery reads the images of one NAIP year and gives the first and last flight dates of the images it read in the messages and the metadata.


## 46. A check box that stays set when the thing it belongs to changes

- FIXED:  Movebank Animal Tracks, in the geoprocessing dialog (`accept_terms`).  The box that accepts a dataset's license terms stayed checked when another dataset was chosen, so the run accepted terms the user had not seen.  It is now cleared when the dataset changes after the box was set (a script that sets both in one call keeps its value), and the run prints the terms it accepted.  The window already cleared its box.
- CHECKED (26 December 2026), no fault:  the toolbox has one confirmation box, Movebank's acceptance of the terms (fixed above).  The ERA5 window asks "Replace it?" at each run, from the output name as it then is, and keeps no answer.  A bundle request in the burn severity tools is made by giving an address in the dialog, or by a button in the window that acts on the fires then listed.  "Request a GBIF download" is a choice of method, not a confirmation.
- NOTED:  Movebank's box "fetch the dataset's other files" also stays set when the dataset changes.  It is a choice and not a consent, and a fetch of more than 500 MB warns first, so it was left as it is.


## 47. One passing failure ends a run whose request the provider is still working on

- FIXED:  ERA5 Climate Data (`_through_trouble`, `GIVE_UP_AFTER`).  A request can wait in Copernicus's queue for a long time;  one failed question about it (a 503, a dropped connection, a time-out) ended the run and threw the wait away.  Jeff, 25 December 2026:  go on asking, say so, say how long, and let the user cancel;  "Go with your proposed 10 minute limit."  The run now asks again for up to 10 minutes, with a warning, a progress line that counts down and a line when Copernicus answers again.  The request itself is NEVER sent twice, and a "too many requests" answer stops the run at once.  A download cut short is fetched again, three tries in all.
- CHECKED (26 December 2026), no fault:  GBIF Occurrences goes on asking about a download through passing trouble at GBIF, with growing pauses, and names the download when it gives up (`wait_for_download`).  The other tools leave no request waiting at the provider.  A Movebank or Weather Station Data run that ends on one failed file keeps the files it has fetched, so the next run fetches only the rest.


## 48. A wait that cannot be cancelled

- FIXED:  ERA5 Climate Data (`_wait`, `_in_thread`).  The pauses between questions were plain sleeps, and a question could hang for 100 seconds, so Cancel was not seen until then.  Every wait now looks for a cancel twice a second, and each question is asked on a thread of its own, so a cancel is seen within about a second.
- FIXED:  Movebank Animal Tracks (`_wait`, `_RUN`).  The wait between two tries was a plain sleep of 2 and 5 seconds.  Since the tool keeps a busy server's Retry-After (entry 82) the wait can be five minutes, so during a run it is taken a second at a time and Cancel ends it, and a wait of more than 10 seconds is said in a warning.  The half second between the looks into zipped files is still a plain sleep.
- FIXED:  NAIP Imagery (`_pause`, `_read_layers`).  The waits between the three tries of a read were plain sleeps of 2, 4 and 6 seconds, the last of them after the last try, when nothing more is asked.  The wait now looks for a cancel four times a second, and there is none after the last try.
- FIXED:  the burn severity tools (`burn_severity._wait`, `_RUN`).  The waits between the tries of a request were plain sleeps of 2 and 5 seconds.  Since the tool keeps a busy server's Retry-After (entry 82) a wait can be five minutes, so during a run it is taken a second at a time and Cancel ends it, and a wait of more than 10 seconds is said in a warning.  STILL plain sleeps:  the half second between two requests (`_open`), and the wait of `copy_raster_in` before it tries a geodatabase again.
- CHECKED (26 December 2026):  the plain sleeps left in `gbif_occurrences.py` are 2 and 5 seconds between the tries of one request, and in `inaturalist_observations.py` 3 and 7 seconds;  every longer wait in both (for a download, for a server that asks for a pause) looks for a cancel each second.  A request that hangs can still hold a Cancel for its time-out, 100 seconds in GBIF and 120 in iNaturalist;  only ERA5 asks on a thread of its own.  Left as it is.


## 49. A message that says something was done, when the call that does it may have failed

- FIXED:  ERA5 Climate Data (`Service.dismiss`, `REMOVED`, `NOT_REMOVED`).  A cancelled run said the request "was taken out of Copernicus's queue" whether or not Copernicus could be told.  `dismiss` now reports whether it was, and when it was not the run says the request may still be in the queue and where to delete it.
- FIXED (26 December 2026):  PRISM Climate Data and Weather Station Data (`_remove`, `not_deleted`).  With the downloads not kept, each file the run had fetched was counted as deleted whether or not it could be deleted, so the run could say "deleted the 12 station files" of files that another program held open and that were still there.  Only a file that is gone is counted now, and the run names the ones that stay.
- CHECKED (26 December 2026), no fault:  the burn severity tools say a bundle request was sent only when the portal accepted it.  The ERA5 window says a key is saved or removed only after Windows did it, and says so when it could not.


## 50. A failure on this computer, blamed on the provider

- FIXED:  ERA5 Climate Data (`Service.fetch`).  A download that could not be WRITTEN (a full disk, a folder that cannot be written to) was reported as Copernicus's failure and would have been tried again.  It is now told apart, and the message names the file and the cause.
- FIXED:  PRISM Climate Data (`Service.fetch`, `not_written_words`).  A grid that could not be written was asked of PRISM a second time, which counts against PRISM's limit of two downloads of a file in a day.  The message now names the folder and the cause, and nothing is asked again.
- FIXED (26 December 2026):  Weather Station Data (`Service.fetch`, `not_written_words`).  A file that could not be written (a full drive, a folder that may not be written to) was reported as "NOAA's server stopped sending" and asked of NOAA a second time.  It is told apart now, the message names the folder and the cause, and NOAA is not asked again.
- CHECKED (26 December 2026):  Movebank, GBIF and the burn severity tools catch only the errors of the connection around a download, so a write that fails is not blamed on the provider and is not tried again;  it ends the run as an unexpected error that names the cause.  NAIP Imagery writes its own rasters and fetches no file.


## 51. A window's text that repeats what the engine does, and goes stale when the engine changes

- FIXED (waits for a build):  the ERA5 Climate Data window said "ArcGIS removes it when the run starts" of a file that exists;  the engine now replaces the file only when the new one is whole.  The burn severity window's tooltip said the address is not kept, which was not true until entry 42.
- CHECKED FOR THIS PASS (26 December 2026):  the windows were searched for the words of each behavior the engines changed on 25 and 26 December (what replaces a file and when, what is deleted, how a name is searched, the limits).  No sentence was found that the changes made untrue.  The rule stands for every later change:  when an engine's behavior changes, search the windows for the old behavior's words.


## 52. Where one source of a record ends and another begins, the same hours counted in both

- FIXED:  Weather Station Data (`seam_precip`, `daily_day_end`).  NOAA's daily precipitation runs to the station's observation time;  the first day built from hourly reports added up a whole day, so the rain of the shared hours stood under two days.  The first built day now holds only the hours after NOAA's day ended.  Where the hours cannot be added up, the 24-hour total stays and is marked in `Prcp_How`, and, by Jeff's rule of 25 December 2026, it counts in the month's total when 12 hours or fewer are shared and is left out when more are.
- OPEN, to put to Jeff:  Summarize Weather Station Data makes its months from the daily table and does not read `Prcp_How`, so a kept 24-hour total with more than 12 shared hours is counted there.
- CHECKED (26 December 2026), no fault:  at the seam only precipitation is a sum, and it is the only element the code settles there (`seam_precip`).  The highest and lowest temperature of the first built day are those of its own hours, and nothing is added twice.  In ERA5 each time step holds one value, final or preliminary, and the file says which.


## 53. A message whose opening contradicts the cause it goes on to give

- FIXED:  ERA5 Climate Data.  "Copernicus did not answer a question ...:  it answered with an error of its own" (written on 25 December 2026 and caught the same day).  The opening now says only that the question failed, and the cause follows.
- FIXED (26 December 2026):  GBIF, iNaturalist, Movebank (both engines) and ERA5 (`gbif_occurrences.silence_words`).  Every request that got no whole answer was reported as "did not answer in time", with the cause in brackets, and for a connection that was reset or an answer that broke off the cause contradicted the opening.  Only a time-out is now called one;  the others are said as a connection or an answer that broke off.
- CHECKED (26 December 2026):  the other fixed openings found by a search ("could not be reached", "stopped sending ... part way") fit every cause they are raised for.  Not every message of every engine was read for this.


## 54. A pause between requests that is counted from the START of the last request

- FIXED:  PRISM Climate Data (`Service._answered`).  The 2 seconds between requests were counted from the moment a request was sent, so after a slow answer the next request followed at once.  They are now counted from the end of an answer.
- FIXED:  NAIP Imagery (`NationalMap._get`).  The second between two requests to The National Map was counted from the moment a request was sent.  A tile takes about 16 seconds (the engine's own measure of 3 December 2026), so every request followed the last answer at once.  The pause is now counted from the end of an answer, also of one that failed.
- KNOWN by reading:  Movebank Animal Tracks has one fixed pause, the half second between the looks into zipped files, and it is a sleep after a look has ended.  NAIP's questions to the Planetary Computer's catalog have no pause:  the pages of a search are asked one after another.
- FIXED:  the burn severity tools (`burn_severity._open`, `_read`).  The half second between two requests was counted from the moment a request was sent, so an answer that took longer than that was followed by the next request at once.  The pause is now counted from the end of an answer, also of one that failed.  The suite's stand-in takes three seconds to answer, and the next request waits its half second (before the fix it did not wait).
- FIXED (26 December 2026):  Weather Station Data (`Service._answered`) and iNaturalist Observations (`_json`).  The pause between two requests ran from the moment a request was sent, so an answer that took longer than the pause (half a second for NOAA, one second for iNaturalist) was followed by the next request at once, and in Weather Station Data a request that had hung until its time-out was tried again at once.  The pause now runs from the end of an answer, also of one that failed.
- CHECKED (26 December 2026), no fault:  GBIF's short pause between pages and ERA5's pause between its questions about a waiting request are both sleeps after an answer.


## 55. A download kept under its final name without a test that it is whole and undamaged

- FIXED:  PRISM Climate Data (`_zip_fault`).  A zip whose list of contents could be read was kept, whatever its contents.  Each zip is now tested against its own checksums before it is kept (0.4 seconds for a grid at 800 m), and a broken or damaged one is asked for once more, as any broken download is.
- MEASURED on 25 December 2026:  GDAL's `/vsizip` does not test a zip's checksums.  From an uncompressed TIFF in a damaged zip it returned other values and no error;  with LZW (PRISM's own grids) every damaged case that was tried raised an error.  So a reader is not a test.
- FIXED (26 December 2026):  Load Burn Severity Bundle (`unpack`, `_damaged_words`).  A bundle zip that was damaged or cut short stopped the tool with a traceback and left half a file under the file's own name.  The run now says the zip is damaged, names the file, removes the half file and says to download the bundle again.
- CHECKED (26 December 2026):  Movebank tests a file against the checksum the repository lists (entry 4), and a zipped file is tested against the zip's checksum as it is read.  ERA5 reads a zip of netCDF files whole, which tests each against the zip's checksum, and keeps no download.  The fire tools download no zip.
- NOT POSSIBLE without a checksum from the provider:  Weather Station Data (NOAA's station files) and a plain netCDF file from Copernicus.  Their length is tested and their form is tested;  bytes that are wrong inside a file of the right length and form would not be seen.


## 56. A run that is refused, but has already changed something that is remembered

- FIXED:  PRISM Climate Data (`build`).  A run that was stopped by the largest-download limit had already made the folder for downloads and remembered it as the folder of the next run.  Both now happen only after the check.
- FIXED (26 December 2026):  Weather Station Data (`check_dates`).  A run with dates that cannot be used (none given, the last before the first, the first after today) was refused only after it had remembered the folder it was given, made it and fetched NOAA's station lists into it.  The dates are now judged first.
- LEFT AS IT IS:  a run of the same tool that is refused for its study area (a layer with no features) has also made and remembered the folder by then.  The folder is the one the user gave, so nothing wrong is remembered.
- CHECKED (26 December 2026), no fault:  GBIF and Movebank make their folder only when a download begins and remember nothing;  the burn severity tools use a temporary folder;  NAIP Imagery has no folder.


## 57. A date that is the run's, where the date of the data is meant

- FIXED:  PRISM Climate Data.  The metadata said of provisional grids only that some were provisional;  the day they were fetched is what tells a reader whether PRISM has replaced them since.  The metadata now gives the day, or the first and last day, on which the provisional grids were fetched.
- LEFT, documented as it is:  the citation line of PRISM Climate Data carries the day of the run.
- CHECKED (26 December 2026), no fault:  GBIF, Movebank and Load Burn Severity Bundle write "Created" with the day of the run, which is what that day is.  Weather Station Data's citation carries the day NOAA was asked, and says so when a kept copy could not be checked (fixed 25 December).  None gives the run's day as the date of the data.


## 58. A study area at the edge of a provider's grid, cut without a word

- FIXED:  PRISM Climate Data (`window.cut`, `cut_words`):  a window that stops at an edge of PRISM's grid now says at which edge.  ERA5 Climate Data (`window.cut_east`, `meridian_cut_words`):  a study area that reaches into the last half cell before the 180th meridian got a file without the cells that hold that strip, and nothing was said;  the run now says so and gives the rectangle that holds them.
- OPEN, to put to Jeff:  ERA5 Climate Data could take the cells centered on the meridian by itself.  That needs one small request to Copernicus, to see what it returns for a rectangle that ends at exactly 180.
- ALREADY RIGHT (checked 26 December 2026):  Summarize PRISM Data and Summarize ERA5 Data warn of a feature that reaches beyond the file's cells (`reaches_beyond`, fixed 25 December).  NAIP Imagery warns of the share of the study area that no image covers.


## 59. A coordinate that is a limit plus the noise of storage, read as beyond the limit

- FIXED:  ERA5 Climate Data (`_snapped`, `EDGE_SNAP`).  A polygon layer that ends exactly at 180 degrees has an extent of 180.0000000000001 in a geodatabase, and was taken to lie on both sides of the meridian.  A coordinate within a millionth of a degree of 180 or 90 is now the limit itself.
- FIXED (26 December 2026):  the shared study-area code (`gbif_occurrences.study_area_polygons`), which GBIF, iNaturalist and the burn severity tools use.  A layer with NO coordinate system is taken to hold degrees when its extent lies within 180 and 90;  the test was exact, so a layer that ends exactly at 180 or 90 and is stored as 180.0000000000001 was refused.  It now has a millionth of a degree to spare.
- CHECKED (26 December 2026), left as they are:  the same exact test in PRISM Climate Data and NAIP Imagery (their data hold no ground near 180 or 90 degrees), and the test of a rectangle with no coordinate system, whose numbers are typed.


## 60. A key or a password that would be sent on to another computer after a redirect

- FIXED:  ERA5 Climate Data.  Python's `urllib` and .NET's `HttpClient` both carry a request's own headers on to the address a redirect names.  The engine (`_NoRedirect`, `_KEYED`) and the window (`CopernicusAccount`, waits for a build) now refuse a redirect on every request that carries the key, and say so.  Copernicus was never seen to answer so.
- FIXED (entry 91):  the GBIF download request, and the requests of `movebank_account.py`.
- CHECKED BY MEASUREMENT (26 December 2026, .NET 10.0.13, two stand-in servers on this computer):  after a 302, .NET's `HttpClient` did NOT send the `Authorization` header to the second server, for a GET and for a POST.  It DID send a header of another name (`PRIVATE-TOKEN`).  Microsoft's reference says the same (HttpClientHandler.AllowAutoRedirect:  "The Authorization header is cleared on auto-redirects", "No other headers are cleared").  So the windows of GBIF and Movebank, which sign in by `Authorization`, do not pass the sign-in on, and the Copernicus window, whose key is in a header of its own name, needed the fix it has (no redirect is followed).


## 61. Words fixed in the code for something the provider's catalogue is read for at every run

- FIXED:  ERA5 Climate Data (`licence_of`).  The file, the citation line and the metadata said "CC-BY 4.0" whatever the catalogue named.  While the catalogue names `cc-by` the words are unchanged;  if it names another licence, they name the dataset's page and the run says so.
- FIXED (26 December 2026):  PRISM Climate Data and Summarize PRISM Data (`prism_climate.TERMS_WORDS`).  The metadata's sentence on what PRISM's terms of use say now carries the day they were read, 19 November 2026, beside the link to the terms.
- CHECKED (26 December 2026), left as they are:  Weather Station Data's two sentences are quotations that name NOAA's own documents;  NAIP Imagery gives the link to the Planetary Computer's terms and says nothing of what they hold;  the burn severity tools say only that the data were produced by agencies of the United States Government.


## 62. Parts of one answer that do not cover the same times, refused as a whole

- FIXED:  ERA5 Climate Data (`HourStore.feed`, `gap_words`).  Copernicus sends each kind of variable in a file of its own.  When one file held fewer hours than another, the run stopped with "do not share one set of hours".  Each variable is now laid on all the hours of the answer, the time steps that draw on a missing hour hold no value for that variable, and the run names the variable and the hours.
- NOT SEEN LIVE:  the reviewers' case is a run that begins on 1 January 1940, where the amounts begin some hours after the temperatures.  It was reproduced with the stand-in only.
- CHECKED (26 December 2026), no fault:  Weather Station Data takes each day's elements from the files that have them, and no run is refused because one file of a station covers other dates than another.  Every refusal of the engine was read for this.


## 63. A variable of a file whose meaning depends on a setting, with nothing in the file that says which

- FIXED:  ERA5 Climate Data (`bounds_note`).  `time_bnds` is on the clock of the time steps:  in a daily file on a local clock its pairs are dates of that clock, and in an hourly file an amount belongs to the hour BEFORE its pair.  The variable now carries a comment that says which applies, and the help page's sentence, which said the opposite for a daily file, is corrected.
- CHECKED (26 December 2026), no fault:  PRISM Climate Data's file says in a note of its own what `time_bnds` holds (each time step is named by its first day, and `time_bnds` holds its span).  Summarize ERA5 Data does not read `time_bnds`.


## 64. A number written with a fixed count of decimals, so that a small value reads as zero

- FIXED:  ERA5 Climate Data (`range_number`).  The metadata's range of precipitation in meters read "0.00 to 0.00".  A value below 1 now keeps three digits that say something.
- FIXED (26 December 2026):  PRISM Climate Data (`range_number`).  The two sentences on the range of a variable's values had one decimal, so a lowest vapor pressure deficit of 0.04 hPa read "0.0".  A value below 1 now keeps two digits that say something.
- CHECKED (26 December 2026), no fault:  Summarize PRISM Data, Summarize ERA5 Data and Summarize Weather Station Data write no value of a variable with a fixed count of decimals in their messages or metadata.


## 65. A dialog message about one output that hides the state of a second output

- FIXED:  ERA5 Climate Data's dialog.  When the main file existed, its warning was the only one, and nothing said that the second file (the ocean waves) existed too, or that a program had it open.  The second file is now looked at whatever was said of the first, and the two warnings are joined.
- CHECKED (26 December 2026), no fault found:  ERA5 Climate Data is the only tool found whose one output parameter stands for two files.  In the other Online Data tools each output is a parameter of its own with its own message, and the toolbox compares every pair of a tool's outputs for a shared name (entries 8 and 30).  The toolbox has five places where a note is not set because the parameter already carries a warning;  each holds back a second note (a join, a folder still to be made), never an error.  The dialogs of the other tools were searched for the pattern, not read line by line.


## 66. A window's kept answer that is no longer about the request the window describes

- FIXED (waits for a build):  the ERA5 Climate Data window kept the check of the request after an edge of the typed rectangle or a limit was changed, and after the map or a layer's selection changed.  The six boxes now forget the check, and the check is made again when tab 3 is opened on a study area that comes from the map (not within 15 seconds of the last one).
- CHECKED (26 December 2026), no fault:  the GBIF and iNaturalist windows keep a count together with the whole request it was made for, and count again when the request differs in anything.  The Movebank window keeps its list for the search text and its files for the dataset chosen.  The burn severity windows keep a list of fires that the user builds, with no count of a request.  NAIP Imagery has no window.


## 67. Dates that a dialog fills in on one clock, and a run compares on another

- FIXED:  Summarize ERA5 Data (`Era5File.days_span`, the dialog).  For a file of hours the two date boxes were filled with days of UTC, and the run compared them on the days' clock:  a run with the dates as filled lost the file's first hours west of Greenwich or its last ones east of it, and the dialog refused a day that the file holds on the clock.  The boxes now hold the file's days on the clock in use, and follow the clock until the user gives dates.
- CHECKED on 25 December 2026:  Summarize PRISM Data has no clock;  its dialog fills in the first and the last day of the data, and the run compares days with days.
- CHECKED (26 December 2026), no fault:  the dialog of Summarize Weather Station Data fills in no dates.


## 68. A count column that is the most among the variables, with nothing that says so

- FIXED (words):  Summarize ERA5 Data.  `N_Steps` and `N_Expected` are the most among the variables of a row;  their definitions and the help now say so, and why the variables of a file of hours may differ by an hour.  For the whole span of dates, each variable's expected count is now taken between its own first and last time step, so an amount no longer "lacks 1 of its time steps" in a file without a gap, and `N_Steps` cannot pass `N_Expected`.
- OPEN, to put to Jeff:  a count for each variable would need more columns.
- FIXED (words):  Summarize PRISM Data.  The alias of `N_Steps`, the table's metadata and the help say that it is the most among the variables.  `N_Expected` is the same for every variable there.
- CHECKED (26 December 2026), no fault:  in Summarize Weather Station Data every count is a column of its own element (days missing, months missing, years averaged, stations used), and the two counts that belong to the row say what they are (months in the period when none is missing;  years in the span).


## 69. A column whose alias and definition leave out a second step of the summary

- FIXED:  Summarize ERA5 Data.  With the average across the years, a gust's column read "highest (m/s)" for the mean of the years' highest gusts.  Each variable's alias and definition now say that the number is an average across the years.
- FIXED:  Summarize PRISM Data (`_alias(code, what, across)`):  "Precipitation, total (mm), averaged across the years", in both table formats.
- FIXED (26 December 2026):  Summarize Weather Station Data (`ACROSS_WORDS`).  With the average across the years the definition said so and the alias did not.  The alias now ends ", averaged across the years" in both table formats, and the definition of a column of the table with a row for each feature says it too.


## 70. One sentence for several causes of "nothing to summarize"

- FIXED:  Summarize ERA5 Data (`nothing_words`, used by the engine and the dialog).  A season whose months the file does not hold, and a steadiness alone with each hour as a row, both read "The file holds no time step in the span of dates asked for."  Each now gives its own cause.
- FIXED:  Summarize PRISM Data (`prism_summary.nothing_words`, engine and dialog):  a season of the user's own whose months the data do not hold read "The PRISM data hold no time step in the span of dates asked for."
- FIXED:  Movebank Animal Tracks (`_run`).  An output with no fix always read "No fixes matched the animals and dates asked for", also with no animal and no date asked for (the reviewers' run:  a file whose times were written as Excel writes them).  The warning now gives each cause with its count, in the words of the "Left out" line.
- FIXED (26 December 2026):  Summarize Weather Station Data (`summarize`).  A season of the user's own whose months the table of values does not hold read "The table of values holds nothing in the span of dates asked for."  It now says that the table holds days or months in the dates, and that none lies in the months of the season.
- FIXED:  NAIP Imagery (`_run`).  "No imagery of ... lies on the study area itself:  the images found are beside it" was said of two causes.  Polygons narrower than a cell, with no cell center inside them, got it over imagery that covered them;  the run now says that no cell center lies inside the polygons, and names the cure.  With Newest it was also said without the other years that have imagery on the rectangle, which the run knew;  they are now listed.


## 71. A box hidden because the tool cannot read its input yet

- FIXED:  Summarize ERA5 Data.  In a model whose ERA5 file is still to be written, the days' clock was not offered, because the dialog showed it only for a file it had read as one of hours.  It is now shown for a file that is not there yet, and the warning says that it counts only for a file of hours.
- CHECKED on 25 December 2026:  Summarize PRISM Data hides nothing that a netCDF file to come needs.  (The boxes of the time step and the resolution matter only for folders that hold grids of several kinds.)
- CHECKED (26 December 2026), no fault:  with a table of values that is still to be written, the dialog of Summarize Weather Station Data hides nothing that depends on the table.  Its list of elements is empty then, and a run uses every element the table holds.


## 72. Features with no coordinate system, taken as degrees without a word

- FIXED:  Summarize ERA5 Data (`NO_CS_WORDS`, a warning);  PRISM Climate Data's study area (entry in its own pass:  it stops when the numbers cannot be degrees).
- FIXED:  Summarize PRISM Data (`prism_summary.NO_CS_WORDS`, `read_features(..., cautions)`):  a warning that the features were taken as degrees on NAD 83.
- FIXED:  Weather Station Data (`weather_stations.NO_CS_LAYER`, in `study_area_box` and in the dialog).  A study area layer with no coordinate system is refused, with the cure (Define Projection).  A warning would not do here:  ArcGIS's Near tool, which measures the distances, stops with ERROR 000523 for such a layer whatever its numbers are (measured on 25 December 2026), and numbers that were not degrees gave "No station ... has data".
- FIXED:  the shared `gbif_occurrences.study_area_polygons`, which serves GBIF Species Occurrences, iNaturalist Observations and the burn severity tools.  A UTM layer with no coordinate system was asked of iNaturalist as longitude 440000 to 180 and latitude 3890000 to 90 (the reviewers' recorded run), and the run reported that nothing matched.  A layer with no coordinate system is still read as degrees, as a rectangle with none is, and is refused when its coordinates cannot be degrees, with the cure (Define Projection).  The help of GBIF and of iNaturalist says so, and since 25 December 2026 the help of the three burn severity tools does too.
- FIXED (26 December 2026):  ERA5 Climate Data (`study_area_box`, `NO_CS_LAYER_NOTE`, `NO_CS_LAYER_NOT_DEGREES`).  A study area layer with no coordinate system was read as degrees without a word, and numbers that were not degrees ended with a message about the rectangle's west and east edges.  The run now says that the coordinates were taken as degrees, and stops with the cure (Define Projection) when they cannot be degrees.
- FIXED (words, 26 December 2026):  NAIP Imagery refused such a layer already;  its message now gives the cure.
- CHECKED (26 December 2026), no fault:  Summarize Weather Station Data refuses station points or points with no coordinate system, with the cure.  Movebank Animal Tracks has no study area.
- LEFT AS IT IS:  the windows' own reader of a study area's polygons (`GbifActions.AreaPolygonsAsync`) takes a layer with no coordinate system as degrees for the counts it shows.  The run that follows reads the layer itself and refuses numbers that cannot be degrees.


## 73. A dialog whose own choices end in a warning

- FIXED:  Summarize ERA5 Data.  For a file of hours the dialog checked every variable and offered each hour as a row, and a run of those choices always warned that the steadiness was left out.  The tool no longer checks the steadiness by itself while each hour is a row.
- CHECKED on 25 December 2026:  Summarize PRISM Data.  A run of the dialog's own choices on data that lack nothing gives no warning (a check of the suite).
- CHECKED by reading (26 December 2026):  Summarize Weather Station Data.  A run of the dialog's own choices warns only of what the data lack (an element with no value, a period cut short).
- NOT DONE:  the other tools.  This needs a run of each tool in Pro on data, which reading the code cannot stand in for.


## 74. An estimate in the dialog that does heavy work again for every variable, at every change

- FIXED:  Summarize ERA5 Data (`estimate`, `summarize`).  The periods were planned once for each variable, though they differ only between the values of the moment and the hours that end at the stamp:  ten years of hours and 14 variables took 15 seconds at every change in the dialog.  They are planned once for each of the two.
- MEASURED on 25 December 2026:  Summarize PRISM Data plans 40 years of days in 0.1 second for each variable at the worst (each day a row), and in 0.03 second by year.  Left as it is.
- CHECKED (26 December 2026), no fault:  the dialog of Summarize Weather Station Data makes no estimate.  It reads the names of the table's fields and nothing of its rows.


## 75. A page that gives "Multiple Value" for a box that takes one value of two kinds

- FIXED:  the page of Summarize ERA5 Data (`DATA_TYPES` in `dev/era5_summary_page_draft.py`).
- CHECKED on 25 December 2026:  every tool's help file against the tool's own parameters (scratch `multivalue_audit.py`).  This was the only one.


## 76. A suite that imports the REAL toolbox, and so rewrites the help files beside it

- SEEN on 25 December 2026:  `weighted_stats_test.py` imports `WildlifeTools\Toolboxes\JennessEnterprisesTools.pyt` itself.  ArcGIS then rewrites the help files in that folder:  six got a line break and tabs, one got other line endings, and the toolbox's own got a new date.  The eight were put back as HEAD has them (scratch `sidecar_churn.py --revert`, which puts back only files that differ from HEAD by white space, line endings and the date).
- The other suites that import the real toolbox:  `acc_pyt_smoke.py`, `chull_pyt_smoke.py`, `crop_plots_toolbox_test.py`, `cw_pyt_smoke.py`, `extract_slope_points_test.py`, `grts_pyt_smoke.py`, `ig_pyt_smoke.py`, `ll_pyt_smoke.py`, `ra_pyt_smoke.py`, `rl_pyt_smoke.py`, `route_pyt_smoke.py`, `split_landscape_test.py`.  The newer suites work on a copy of the folder.
- TO TELL JEFF:  HEAD holds `JennessEnterprisesTools.SummarizeWeatherStationData.pyt.xml` with LF line endings, where every other help file has CRLF.


## 77. Time steps or periods that the data lack in the middle, with nothing said

- FIXED:  Summarize PRISM Data (`absent_periods`, and `lacking` in the result of `summarize`).  A month that the data lack between the first and the last one gave a table without its row, and a variable that lacks a month which another variable has gave an empty value;  neither was told of.  A warning now names the periods the data lack for every variable, and another names a variable with the periods it lacks.
- The limit, said in the help:  PRISM Climate Data can fetch chosen months of every year, so a month is looked for only where the data hold that month in some year.  In data of one year a missing month cannot be told from one never asked for.
- FIXED (26 December 2026):  Summarize ERA5 Data (`steps_absent`).  With each time step as a row, a file that lacks time steps between its first and its last one gave a table without their rows and said nothing.  A warning now counts them.
- CHECKED (26 December 2026), no fault:  Summarize Weather Station Data lays the table of values on every day or month from its first to its last, so a month that no station has is a period with no value, and the run names the periods that have none.


## 78. A feature with a value in some rows and none in others, unmentioned

- FIXED:  Summarize PRISM Data (`some_empty`, `empty_values`).  Only a feature with no value in ANY period was spoken of.  With grids cut to different areas, or a date with no data at a feature's cells, the empty values showed in the table alone.  A warning now counts such features and their empty values, and gives object IDs.
- FIXED (26 December 2026):  Summarize ERA5 Data (`partly_empty_words`).  A feature with a value in some periods and none in others was spoken of only where a cell lacked a value in part of a period.  A warning now counts such features and their empty values for each variable, and gives object IDs.
- LEFT AS IT IS:  Summarize Weather Station Data.  Stations begin, end and lack months as a matter of course, so the warning would come at nearly every run.  The run says how many of the stations or points have rows, and each element has its columns of days and months missing.


## 79. A hidden box's value handed to the engine, which then warns about a box the user cannot see

- FIXED:  Summarize PRISM Data and Summarize ERA5 Data (`_stats_wanted` in the toolbox).  A statistic of cells left checked before the box was hidden (points, or the table format with a row for each feature) ended the run with "They were left out".  The run now disregards the hidden box and says nothing, as it does for the hidden box of the charts (Jeff, 19 December 2026).  The engines still say it to a caller of their own.
- CHECKED in the two tools:  the hidden box of the value at a point is set aside by the engine without a word;  the months of a season are read only by the two ways to summarize that use them;  the average across the years is dropped for the whole span.
- FIXED (26 December 2026):  Random Arrays.  The box of the distance from the boundary is hidden when arrays may reach beyond the area of interest, and keeps its number;  the run then warned that the distance "has no meaning and is ignored".  The run now disregards the hidden box and says nothing.  The engine still says it to a caller of its own.
- CHECKED (26 December 2026), no fault:  Summarize PRISM Data.  The lists of its time step and resolution hold only what the data hold, so another value from a script is refused by ArcGIS under the parameter's own name.
- SEARCHED (26 December 2026):  every engine, for a message that a setting is ignored, not used, disregarded or does not apply.  Random Arrays was the only one about a box that a mode hides.  A message in other words would not have been found.


## 80. A help sentence about what a file holds that is true only of files the add-in writes

- FIXED:  the page of Summarize PRISM Data.  It said that a date with no values of a variable is not one of the variable's time steps.  That is so at the end of a file, where PRISM Climate Data writes such dates;  a date with no values in the middle of a file is counted, and its period has no value.
- NOT DONE:  looking through the whole file for such dates (about a second for each variable on a file of the whole country).  The warning of entry 78 now speaks of the features such a date leaves without a value.
- CHECKED (26 December 2026), no fault found:  the sentences of the pages of Summarize ERA5 Data and Summarize Weather Station Data that say what a file or a table holds were listed and read (about 50).  Those about the ERA5 file say that it is the file of one run of the ERA5 Climate Data tool.  None states of every file what is true only of the add-in's own.


## 81. An output path that ArcGIS changes before the tool is given it

- SEEN by both reviewers, from a script:  a geodatabase itself given as an output table (`X.gdb`, no table's name) reaches the tool as `X.dbf`, so the tool's refusal cannot be met and a dBASE table is written beside the geodatabase.  This is ArcGIS's doing, for every tool with an output table.
- FIXED (words):  the pages of Summarize PRISM Data and Summarize ERA5 Data say so in the row of that message.
- OPEN, to put to Jeff:  a refusal guessed from `X.gdb` standing beside the `X.dbf` asked for.  What the Geoprocessing pane does was not seen.
- NOT DONE:  the pages of the other tools that document the same refusal.


## 82. A server that refuses is asked again for every file of the run

- FIXED:  Weather Station Data (`Service.down`, `ServerDown`, `retry_after`, `LONGEST_WAIT`).  After NOAA's server answered 429 at all three tries of one request, the run asked three more times for EVERY kept file, 10 and 30 seconds apart, and never read the server's Retry-After.  Now a request that is refused (429, 503) or unreachable at every try ends the asking for the run:  kept copies are used and the run says so, and a file with no kept copy stops the run with what the server said.  A Retry-After of a minute or less is waited for;  a longer one ends the asking at once.  500, 502 and 504 stay a matter of the one file.
- FIXED:  GBIF Species Occurrences (`retry_after`, `GbifError.retry_after`, `LONGEST_PAUSE`).  A direct fetch waited 30 seconds whatever GBIF asked for, five times in a row.  It now waits what GBIF asks when that is longer, and when GBIF asks for more than five minutes the run stops at once and asks nothing more.  The wait for a download and the fetch of its file honor the same header.  The look-up of the sources' names (up to 2,000 small requests) stops at the first refusal:  before, every one of them was still asked.
- FIXED:  iNaturalist Observations (`INatError.retry_after`, `_json`, `Patience`).  A fetch waited 60 seconds whatever iNaturalist asked for, up to five times, and a busy server (503) that asked for an hour was asked twice more.  The wait is now what iNaturalist asks when that is longer than a minute, and when it asks for more than five minutes the run stops at once and asks nothing more.  (Made with a stand-in;  no such answer of iNaturalist's was seen.)
- FIXED:  Movebank Animal Tracks (`MovebankError.status` and `.retry_after`, `_json`, `pause_words`, `Session.open`).  A 429 with Retry-After 120 was asked again 2 and 7 seconds later (the reviewers' run on a local server).  Now no 4xx is asked again;  a 429 from the repository or from Movebank stops the run with the time it asks for;  a busy server's wait is kept up to five minutes, and a longer one stops the run.  The look into a zipped file and the fetch of a file stop in the same way.  No stated limit of the repository is known, and no real 429 was seen.
- FIXED:  NAIP Imagery (`limit_words`, `PlanetaryComputer._open`, `NationalMap.read_tile` and `newest`, `_read_layers`).  The catalog and the token service were asked once and then stopped the run, with no look at Retry-After;  the message now gives the time asked for.  A tile of The National Map answered 429 was asked three times, and so was any other 4xx;  both are now asked once.  A 429 at the image store was said as "broke off three times at the same place ... Check the internet connection";  it now stops the run in the words for a limit, and the tool does not ask again.  STILL SO:  GDAL itself asks the image store up to three more times before the tool hears of a 429 (`max_retry=3` in the path;  a reviewer's log counted 4 requests), and a 5xx from The National Map is asked again, a second apart, up to seven times in all for one tile (twice whole, twice for a quarter of it, three times for a sixteenth), with no look at Retry-After.
- This is Jeff's rule of 25 December 2026 about providers, in the tools themselves:  a tool must not go on asking a server that has said no.
- MEASURED on 25 December 2026, before the fix of GBIF:  no other engine reads Retry-After (`gbif_occurrences.py`, `inaturalist_observations.py`, `movebank_tracks.py`, `naip_imagery.py`, `burn_severity.py`, `burn_severity_bundle.py`, `prism_climate.py`, `era5_climate.py`:  the header's name is in none of them).
- FIXED (26 December 2026):  PRISM Climate Data (`Service.down`).  A run that looks up the dates of kept grids asks one page for every variable and year, and after a refusal (429, 503) or a server that could not be reached it went on asking for every one of them.  Now nothing more is asked in that run:  the kept grids are used with the warning the run already had, and a grid that is not in the folder stops the run with what the server said.
- CHECKED (26 December 2026), no fault:  ERA5 Climate Data asks nothing more after a 429.  Every other engine of the list was fixed on 25 December.
- FIXED:  the burn severity tools (`FireError.retry_after`, `limit_words`, `_read`, `_wait`, `_RUN`).  A request answered 429 was asked twice more, 2 and 5 seconds later, with no look at Retry-After, and a run of several rasters did so for each of them:  9 requests for 3 rasters in the suite before the fix.  Now a 429 is not asked again, and for the rest of the run no further request goes to that server.  The catalog stops the run in the words for a limit, with the time asked for.  A raster service that says so is passed over (MTBS has a second source of its rasters), and when every source of the rasters has said so the tool stops asking and says how many rasters it did not ask for:  1 request for 3 rasters in the suite.  A busy server (5xx, 408) is given the time it asks for, up to five minutes, and a longer one is not waited for.  The bundle request was always sent once.  Load Burn Severity Bundle asks the catalog through the same code, once for each program that has fires in the portal's older form:  after a 429 it asked again for the next program (2 requests for 2 programs in the suite before the fix), and it now stops at the first.  No real 429 of these servers was seen, and the judging found no stated rule of the provider that the old behavior broke.
- LEFT FOR JEFF:  the Referer that the bundle request sends (the address of the portal's viewer), which a reviewer asked about.  He has the portal team's letter.
- The burn severity tools were the last of the engines listed as open here after the pass of NAIP Imagery.


## 83. A fresh copy that cannot be fetched fails the run, though a whole kept copy is in the folder

- FIXED:  Weather Station Data (`ensure_file`, `Downloads.stale`, `stale_note`).  When NOAA had a newer copy of a kept file and the transfer broke off, the whole run failed.  The kept copy is whole:  it is now used, and a warning says that NOAA has a newer copy which could not be fetched, why, and when the kept copy was last fetched or checked.  The same words go into the metadata.
- FIXED (26 December 2026):  PRISM Climate Data (`build`, `kept_old`).  When a kept grid was to be fetched again, because PRISM had reissued it or may have, and the new copy could not be fetched, the whole run failed.  The kept grid is whole:  it is now used, and one warning names the grids, gives the reason and says to run the tool again later.
- CHECKED (26 December 2026), nothing to fix:  NAIP Imagery and the burn severity tools keep no file between runs.  Movebank Animal Tracks fetches a kept file again only when its size or checksum differs from the repository's list, and such a file cannot be known to be whole.


## 84. What a server sends is given the file's name before anyone has looked at it

- FIXED:  Weather Station Data (`Service.fetch(..., fault=)`, `daily_file_fault`, `hourly_file_fault`).  A web page sent with status 200 in place of a station's file was kept under the file's name, replaced a good kept copy, and was then read as a station with no days:  the station was dropped, or all its days were built from hourly reports, with nothing said.  What arrives is now tested before it is renamed (a daily file's first line must name STATION and DATE;  a parquet file must begin and end with PAR1);  a kept file that fails the same test stops the run and names the file.
- KNOWN:  PRISM Climate Data tests a download by its checksum since the pass of that tool.
- FIXED:  GBIF Species Occurrences (`fetch_download_file`).  A download's file that came with no stated length and ended early had no fault to show it:  it was given the zip file's name, in place of the good file an earlier run had kept.  What came is now tested as a zip file before it is renamed, and the kept file stays.
- FIXED, the same with a PAGE OF TEXT:  Movebank Animal Tracks (`license_terms`).  Any HTML answer to the request for a study's data was shown as the study's license terms to accept.  "No data available.", Movebank's answer to an account with no permission, was shown so (the reviewers' stand-in run).  HTML is taken for terms only with the accept-license mark in the answer's headers;  anything else is repeated as Movebank's answer.  In memory:  every study seen live answered its first data request with that mark.
- KNOWN by reading:  NAIP Imagery keeps no file that a server sent.  A catalog answer that is no JSON object stops the run with "sent an answer that could not be read";  a tile that does not begin as a TIFF is asked for again, three times in all, and the run then stops with the first 300 characters of what came.
- CHECKED (26 December 2026), no fault:  a web page sent with status 200 where JSON was asked for is asked for again and then stops the run with "returned something that is not the expected data" in GBIF, iNaturalist and Movebank, and with "did not answer as expected" at the fire catalog.  A raster of the burn severity tools must begin as a TIFF.  Movebank keeps a file only when its size matches the repository's list (and its checksum, since entry 4), so an empty kept file is fetched again.


## 85. A version named in a citation that is checked less often than the data it describes

- FIXED:  Weather Station Data (`ensure_catalog`).  GHCN-Daily's version file was asked about once a week, with the station lists, while the station files are fetched afresh every day:  the citation could name a version up to a week older than its data.  The version file (270 bytes) is now asked about as often as the station files.
- CHECKED (26 December 2026), no fault:  GBIF's citation is asked of GBIF for the very download that was loaded;  ERA5's wording is used only while the catalogue's DOI is the DOI of the wording, which is read at every run;  the burn severity tools fetch at every run and say "Accessed on" that day, and the bundle loader says "Loaded on";  Movebank's citation and DOI are the dataset's own;  NAIP Imagery names no version or date.
- LEFT FOR JEFF:  PRISM Climate Data writes "accessed" with the day of the run, also when every grid of the run is a kept one that was fetched weeks before.  The run asks PRISM that day whether kept grids have been reissued, except for grids older than six months.  I would write the span ("accessed 19 Nov 2026 to 26 Dec 2026") when kept grids are used.  It changes the citation line, so it is his to decide.


## 86. A search rectangle whose margin is reckoned at the middle latitude

- FIXED:  Weather Station Data (`LayerArea`).  The margin of longitude around a layer and a distance was the distance in degrees at the area's MIDDLE latitude, so stations within the distance of a feature near the poleward end of a tall study area were left out before the distances were measured.  It is now reckoned at the edge nearest a pole.
- FIXED (26 December 2026):  NAIP Imagery (`lonlat_box`).  The margin around the study area was turned into degrees of longitude at the middle latitude, so it fell short along the edge nearest a pole.  It is now reckoned at that edge.
- CHECKED (26 December 2026), no fault:  Summarize Weather Station Data measures the distance of every point to every station, with no rectangle first;  `prism_summary.point_cells` and Summarize ERA5 Data measure at each point's own latitude;  the study-area code of GBIF and iNaturalist adds no margin.


## 87. A provider's code tested by its single characters, and screened for one use only

- FIXED:  Weather Station Data (`prcp_not_a_total`).  GHCNh's measurement code of a precipitation value was screened only where a day is built, so a value gathered over several hours, or incomplete, stood unmarked in the hourly table;  and the code was tested character by character, so the number of hours that the hourly precipitation stations give ("02", "24") passed or failed by its digits.  The code is now read whole, by source, before the value goes anywhere, and the run counts what it left out.  No value changes in the 32 files that were looked at (106,547 values:  no code, or a trace).
- CHECKED (26 December 2026), no fault:  iNaturalist's quality grades and the products of a burn severity bundle are looked up as whole words in a table;  no engine reads a provider's code by its first character.
- NOT LAID BESIDE NOAA'S TABLE AGAIN:  `weather_stations.qc_failed` tests GHCNh's quality code character by character, by design, for codes of one letter or one digit.  Its docstring cites Table 3 of the GHCNh documentation, which was not opened again in this pass.


## 88. A field definition that says more than the field holds, or less than the provider says

- FIXED (words):  Weather Station Data.  `First_Row` and `Last_Row` were defined as the first and last "day, month or hour", and hold a day in an hourly run.  The flag H of `M_Flags` was explained for precipitation as "a precipitation total from hourly reports", where GHCN-Daily's readme uses it for an amount reported as 0 or not calculable on a day when precipitation was noted.  `Network` was empty for the letters A, I, L and U of GHCNh's records, which GHCNh's documentation defines (16,577 of 38,870 records).
- FIXED (words):  iNaturalist Observations.  `species` is empty for a hybrid too, and its definition named only identifications to a higher rank.  `scientificName` holds the observer's own words for an observation with no taxon, and was defined as the community's taxon:  the definition now says so (to leave the field empty instead would change what a released tool writes, and is left for Jeff).  The warning for points that are not research grade said "nobody has confirmed their identification":  33 of 58 Needs ID observations in the reviewers' recordings have one or more agreeing identifications from other people.  It now says the community has not yet agreed (the run, the dialog and the page).
- FIXED (words):  Movebank Animal Tracks.  `length_km` was defined as the least distance the animal travelled, which holds only for exact fixes:  in the reviewers' run 720 fixes of an animal that did not move, with 10 m of error, gave 12.97 km.  The definition, the page (the callout and the paragraph on speed) and the built-in help now say that error in the fixes adds length.  `timestamp`, `first_fix` and `last_fix` are to the whole second (entry 110), and say so.
- NOT DONE:  this needs one row of real output of each tool and the providers' own tables of codes, which means live requests.  It can be done at Jeff's word, with entry 37 (GBIF's and Movebank's field descriptions beside the providers' pages).


## 89. A provider stops filling in a code, and the value stands with no reason

- FIXED:  Weather Station Data (`_VRB`, the REM column).  In the five hourly files of 2026 that were looked at, a variable wind has the measurement code V through 26 March 2026 and no code from 27 March on, so an hourly table showed a speed with no direction and an empty `Wind_Code`.  The report's own text, which the file holds, says VRB:  it is read for those reports only (4,227 of 4,229 such reports in five files of 2026).  The definition says what an empty code means.
- LEFT FOR JEFF:  the monthly check of the online sources could fetch one fresh station file from NOAA and count its empty codes.  That is one more request to NOAA at each check, so it is his to decide.  Nothing was changed.
- DONE at his word (27 December 2026, second round;  see the last section):  `station_requests` in `DevScripts/check_online_sources.py`.


## 90. Something asked for by name gives no rows, and nothing says so

- FIXED:  Weather Station Data (`_run_phases`).  A station ID that NOAA's lists have, and whose file holds no value between the dates, was in neither output with no word.  A warning now names such IDs.
- CHECKED:  Movebank Animal Tracks.  An animal that the dataset does not have stops the run with the names it has;  dates that hold no fix give the warning of entry 70, which says so.
- CHECKED (26 December 2026):  NAIP Imagery says when the study area has no imagery of the year asked for, and lists the years that have some.
- LEFT FOR JEFF:  GBIF and iNaturalist say nothing when one of several names gives no record while the others give some.  To say it, a run would ask the provider one small count for each name (GBIF's records do not carry the keys of every rank in both of its file formats).  That is more requests in every run of several names, so it is his to decide.
- FIXED at his word (27 December 2026, second round;  see the last section):  `gbif_occurrences.names_without`, used by both engines.
- FIXED:  the burn severity tools (`split_fire_ids`, `_run`).  A fire ID that the catalog does not hold was passed over:  three IDs, one mistyped, gave "2 MTBS fires match" followed by all three IDs, and no warning (a reviewer's log).  A warning now names the fire IDs that brought no fire.  Fire IDs with a comma between them were read as ONE ID, which found nothing, and the advice that followed was about the size of fires;  commas and spaces now separate IDs as semicolons and line ends do.  STILL SO:  one fire NAME of several that finds nothing is not said.  A fire with no raster was reported before this pass.


## 91. A sign-in that follows a redirection to another server

- FIXED:  GBIF Species Occurrences (`_OwnServerOnly`, `_SIGNED`).  Python follows a redirection of a request by itself and sends the same Authorization header to the address the answer names.  Had GBIF's server ever answered the download request so, the user name and password would have gone to that address, and its answer would have been taken for the download's key.  A request that carries the sign-in now refuses a redirection to another server, or from https to anything else.  (Made with a stand-in server;  never seen at GBIF.)
- KNOWN:  ERA5 Climate Data refuses every redirection of a request that carries the key (`_NoRedirect`).
- CORRECTION:  until the pass of Movebank this entry said that no other Python engine sends a sign-in.  `movebank_account.py` does (the Authorization header of every request to Movebank's own service).
- FIXED:  Movebank Animal Tracks (`movebank_account._OwnServerOnly`).  After a 302 the second local server received the Authorization header (the reviewers' runs).  A redirection to another host, or from https to plain http, is now refused in words, and nothing is fetched.  No such redirection by Movebank is known.
- CHECKED BY MEASUREMENT (26 December 2026):  see entry 60.  .NET does not send the `Authorization` header on to the address a redirection names, so the GBIF and Movebank windows do not pass a sign-in on.  The Copernicus window follows no redirection.  NOT A LEAK, LEFT AS IT IS:  after such a redirection the GBIF window would take the other server's answer for GBIF's.  GBIF's own file server is reached by a redirection, so the window cannot refuse them all.


## 92. Text cut to a field's length by characters, where a geodatabase counts UTF-16 units

- FIXED:  GBIF Species Occurrences (`_convert`, `cut_utf16`).  A value of 500 characters that holds one emoji is 501 units to a geodatabase:  "Field length exceeded" stopped the whole run, and the records already fetched were lost.  Text is now measured and cut by UTF-16 units, never through the middle of a character.
- FIXED:  iNaturalist Observations (`_write_rows`, through the shared `gbif_occurrences.fit_text`).  Notes of 999 characters and one emoji stopped the run with "Field length exceeded".
- FIXED:  Movebank Animal Tracks (`fit`, through the shared `gbif_occurrences.fit_text`).  A study name of 300 characters raised "Field length exceeded" and the tool ended in its unexpected-error report (the reviewers' run;  no real file with such a value is known).  Text of the standard fields and of the track lines is now cut by UTF-16 units, and a warning counts the values that were cut.
- FIXED:  the burn severity tools (the perimeters of `burn_severity.py` and of `burn_severity_bundle.py`, and the path column of the bundle's summary, through the shared `gbif_occurrences.fit_text`).  In the suite an IRWIN identifier of 40 emoji, which fits its field of 60 by characters, stopped the run with "Field length exceeded";  it is now cut to 30 and counted in the warning.  The loader's places use the same helper and have no check of their own.
- MEASURED (26 December 2026, ArcGIS Pro 3.7):  a dBASE table and a shapefile hold text as UTF-8 and count a column's length in BYTES.  ArcGIS tests a value by its characters and then cuts it to the bytes without a word, also through the middle of a character.  A column of length 10 refused eleven plain letters, took six letters e-acute (12 bytes) and gave back five, and took five emoji and gave back one and a broken half.
- FIXED (26 December 2026):  Summarize PRISM Data, Summarize ERA5 Data and Summarize Weather Station Data (`prism_summary.dbf_text_length`, `dbf_text`).  In a dBASE table the copy of the user's naming field was as long as the field is in characters, so an ID with accented letters that fills its field lost its end, and nothing said so.  The column is now as wide as the bytes of the longest value (254 at most), and a longer value is cut between characters.
- NOTHING TO FIX:  GBIF, iNaturalist, Movebank and the burn severity tools write their feature classes to a file geodatabase only.
- LEFT FOR JEFF:  every other tool that copies a user's text into a shapefile or a dBASE table (zone and class names, labels, IDs) was not looked at.  ArcGIS's own tools cut such text in the same way.  A sweep of those tools is a job of its own.


## 93. The pages of a listing are added up with no look at repeats or at the count

- FIXED:  GBIF Species Occurrences (`fetch_search`, `pages_words`).  GBIF's holdings change while the pages of a direct fetch are read:  a record added shifts those after it, so one record comes twice and another is passed over, and pages that end early give fewer than were counted.  Both were written as a finished result.  A record is now kept once, and a warning gives the count, the number that came and the number sent twice, and names the method that gives a fixed set.  (Made with made-up answers;  neither was seen at GBIF.)
- KNOWN:  iNaturalist Observations asks each page for the IDs above the last one it has, so a record cannot come twice, and it warns when fewer came than were counted (entry 35).
- READ, not run:  NAIP Imagery (`PlanetaryComputer.search`).  The pages are followed by the catalog's "next" link until a page has no link or no images, and the catalog gives no count to compare with.  An image listed twice is not looked for:  it would be laid over itself, which changes no cell, and it would be counted twice in the messages.
- FIXED (26 December 2026):  see entries 5 and 35 (the burn severity catalog:  repeats left out, the count compared where it is given;  Movebank's list of files:  repeats left out since 25 December, the count compared now).


## 94. A wait for a provider's job ends at the first question that fails

- FIXED:  GBIF Species Occurrences (`wait_for_download`, `fetch_download_file`).  One 502 or time-out while a download was waited for, perhaps an hour in, ended the run with an error that did not name the download, and trying again asked GBIF for a second download.  The question is now asked again at growing intervals (15, 30, 60 seconds, then every 2 minutes, one request each time) until the longest wait has passed;  the error then names the key and the method that loads it, and says not to request it again.  A file that GBIF cannot send just now is asked for again after a wait, up to five times.
- KNOWN:  ERA5 Climate Data rides out passing failures for up to 10 minutes (Jeff's decision of 25 December 2026).
- CHECKED (26 December 2026), nothing to fix:  no run of the burn severity tools or of Movebank Animal Tracks waits on a job of the provider's.  The bundle request ends when the portal has confirmed it, and the portal sends its link by email.


## 95. A rectangle across 180 degrees of longitude

- MEASURED on 25 December 2026, with a rectangle parameter in ArcGIS Pro 3.7:  the parameter itself puts the lesser longitude first, in its value and in its text.  "170 50 -170 60" arrives as -170 to 170;  "170 50 190 60" and "-190 50 -170 60" are kept as typed.  A tool cannot recover what was typed.  It can take a rectangle counted past 180 in its two pieces, and warn of one that is more than 180 degrees wide.
- FIXED:  the shared `gbif_occurrences.study_area_polygons` (the pieces on either side of 180, in degrees and in Web Mercator;  numbers with no coordinate system up to 360) and `wide_rectangle_words`, with the warning in the GBIF run and in the GBIF, iNaturalist and burn severity dialogs.  Before, GBIF was sent a longitude past 180, or the rectangle was refused as "not degrees".  Weather Station Data and ERA5 Climate Data had their own handling already.
- FIXED:  iNaturalist Observations (`boxes_for`, `Query.boxes`, `count`, `fetch`).  A study area on both sides of 180 is asked for in TWO rectangles, one around the polygons on each side, one request after the other, and the run says so.  A single rectangle with its west side greater than its east was not used:  the reviewers' recordings show iNaturalist's COUNT service taking one, and no fetch.  The rectangle typed past 180 is asked for in its two parts and cited "longitude 170 across 180 degrees to -170".
- FIXED, to be compiled:  the iNaturalist window's own count (`INatActions.BoxesOf`, `INatClient.CountAsync`), so that the window does not grey out its button for a request the tool would run.  NOT DONE:  the window's species list and photographs still ask by the one rectangle, and their notes now say so.  NOT CHECKED (needs ArcGIS Pro):  what a window makes of a MAP EXTENT that lies across 180.
- FIXED:  the burn severity tools (`_run`, through `inaturalist_observations.boxes_for`).  A study area on both sides of 180 was asked for as one rectangle from -180 to 180, the whole band of latitude round the world (the suite's reading of the request before the fix).  The catalog is now asked once for each of the two rectangles, a fire that comes in both is kept once, and the run says so.  The run also gives the warning for a rectangle more than 180 degrees wide, which only the dialog gave.  NOT DONE:  the burn severity WINDOW's own list still asks by the one rectangle (`BurnActions.BoxOf`, which is `INatActions.BoxOf`), and a search of the window's stops at 2,000 fires (`BurnClient.Most`).
- CHECKED (26 December 2026), left as they are:  NAIP Imagery and PRISM Climate Data take a rectangle with no coordinate system as degrees only when its longitudes lie within 180, and refuse any other as numbers that are not degrees.  A rectangle counted past 180 (170 to 190) is therefore refused there.  PRISM's data are of the conterminous United States, far from 180 degrees.  Whether any NAIP image lies near 180 degrees was not looked up.


## 96. Advice in an error that fits another method

- FIXED:  GBIF Species Occurrences (`request_download`).  A refusal of the download request itself (429) was reported in the general words for that code, which end "or request a download instead".  The request now has its own words:  wait until a download on the account has finished.
- FIXED:  iNaturalist Observations (`resolve_taxa`):  "Give the scientific name" to someone who gave it (entry 36).
- FIXED:  Movebank Animal Tracks (`cancel_words`, used by the toolbox).  A cancelled run always said that files already fetched stay and are not fetched again.  A study's partly fetched file is removed, and a study is fetched anew at every run.  The words now follow the kind of dataset:  a study, a published dataset, files on disk.
- FIXED (words, 26 December 2026):  Movebank Animal Tracks.  A refusal (401, 403) of any request read "The file may be under embargo", also for a search or a list of files.  It now says "What was asked for may be under embargo or restricted by its owner."
- CHECKED (26 December 2026), no fault:  the general words of iNaturalist, ERA5 Climate Data, NAIP Imagery and the burn severity tools give no advice that belongs to one method.


## 97. One of a provider's services says "not found", and the tool says the thing does not exist

- FIXED:  GBIF Species Occurrences (`_taxon_by_key`).  On 24 December 2026, from 22:08 to 22:10, GBIF's version 2 taxon service answered 404 for the three keys the reviewers asked it for;  the next morning it answered them.  The look-up only supplies a label and says whether a name is an older one, yet a key so answered, typed or sent by the window, was refused as "not a taxon key in the GBIF backbone taxonomy".  A key that service does not list is now looked up in GBIF's version 1 species service:  the run goes on with a key that service knows as a name of the backbone, with a warning, and only a key that neither knows is refused.  The version 1 answer is read by the field names of GBIF's documentation;  no such answer was seen, and no request was made for one.
- FIXED (words, 26 December 2026):  iNaturalist Observations.  A taxon or a place given by ID that iNaturalist answers "not found" for was refused as "is not an iNaturalist taxon id".  iNaturalist has one service, so there is no second one to ask;  the refusal now says what iNaturalist answered, and to try again later if the number is right.  An observer and a project are not looked up.
- CHECKED (26 December 2026), no fault:  Movebank says "has nothing at" the address, and that no study with the ID is one the account can see;  a fire by ID is looked for in the catalog, which is the only source.
- KNOWN by reading:  NAIP Imagery has no look-up that only supplies a label.  Its fault with a 404 was another one (entry 118).


## 98. One method warns of an empty output, and another writes it with no word

- FIXED:  GBIF Species Occurrences (`_load`).  A direct fetch and a requested download warn when nothing matches.  An existing download loaded with a study area that holds none of its records said only "Wrote 0 points".  It now warns, with the reason:  no records in the file, or how many lay outside the study area, had no usable coordinates, or were at latitude 0, longitude 0.
- KNOWN:  iNaturalist Observations has one method, and warns both when nothing matched and when nothing could be written as a point.
- CHECKED (26 December 2026), no fault:  Movebank's warning for an output with no fix is said by the one run that serves a published dataset, a study and files on disk.  Load Burn Severity Bundle warns when it writes no perimeters and names every part of a bundle it did not load.


## 99. A provider's other file format leaves fields empty, and the help names fewer than there are

- FIXED:  GBIF Species Occurrences (`fields_without_column`;  the help page and the tool's own help).  The help named six fields that GBIF's Simple format leaves empty.  There are nine, and a tenth (the source's name) when GBIF cannot be reached for its titles of the sources.  The run names them from the file's own columns, so the list cannot fall behind the format.
- FIXED (26 December 2026):  Movebank Animal Tracks.  A data file that lacks columns of Movebank's standard set (a study's plain CSV file can) left their fields empty with nothing said.  The run now names the standard fields that the file has no column for.
- CHECKED (26 December 2026), no fault:  Load Burn Severity Bundle says which rasters and perimeters it found for each fire, and that fires of the portal's older form have no perimeter in the bundle.


## 100. A list cut at one request's size is shown as the whole

- FIXED, to be compiled:  the GBIF window's tab 5 (`OnRefreshDownloads`).  It asks GBIF for the newest 100 downloads and said "100 downloads on the account" of an account that may have more.  A full list is now called the newest 100.
- KNOWN:  the same window's lists of species and of sources already say "(there are more)".
- FIXED (26 December 2026, to be compiled):  the iNaturalist window's list of places.  iNaturalist is asked for 20 places, and the note said "20 places match" of any number above 19.  A full list now says that the first 20 are listed and that there may be more.  The Movebank window's list of a dataset's files read the first 100 files and no more;  it now reads every page.
- CHECKED (26 December 2026), nothing to fix:  the Movebank window's list of datasets is shown in pages of 25 with the repository's total, and its list of studies is one whole answer.  The burn severity window says when its list stopped at 2,000 fires (entry 7).


## 101. A reader left open when a run fails, so the run's temporary file cannot be removed

- FIXED:  iNaturalist Observations (`_run`).  When the writing of the points failed or was cancelled part-way, the reader of the spool file was still open, Windows refused to remove the file, and the refusal was passed over in silence:  the file stayed in the temporary folder (58 KB after a run of the review;  the size of the whole fetch for a long one).  The reader is now closed before the file is removed.  The check failed before the fix and passes after it.
- CHECKED by reading, with no test of its own:  Movebank Animal Tracks.  `download_file` (`movebank_tracks.py`) and `fetch_study` (`movebank_account.py`) write through a `with` block, which has closed the file before the `.part` file is removed.
- FIXED (26 December 2026):  the three burn severity tools (`burn_severity.run`).  A failure inside GDAL leaves the rasters it had open in the frames of the error, Windows removes no file that is open, and the working folder, which is named for the process, would then stay in the scratch folder for good.  The frames are now emptied before the folder is removed, as NAIP Imagery already did.  Read in the code;  no run was made to fail that way.
- FIXED (26 December 2026):  GBIF Species Occurrences (`fetch_download_file`).  The kept zip file was removed and the new one then renamed to its place.  When a program had the kept file open, the run ended in the unexpected-error report with the new file still under its `.part` name.  It is now one step, and a refusal is said in words.
- CHECKED (26 December 2026), no fault:  NAIP Imagery empties the frames before it removes a raster it was writing;  Load Burn Severity Bundle and the GBIF download write through `with` blocks, which have closed the file before it is removed.


## 102. A window's choice is dropped in silence when the map changes

- FIXED, to be compiled:  the iNaturalist window (`RefreshAreasAsync`, `ShowAreaNote`).  When another map became active, or the chosen layer was removed, the study area went back to "No study area" with no word but the small note under the box.  The note and the status line now name the study area that is no longer in the map, until one is chosen again.
- FIXED, to be compiled:  the GBIF window and the burn severity window (`RefreshAreasAsync`, `ShowAreaNote` of each).  When the chosen layer was no longer in the active map, the GBIF window went to the layer selected in the Contents pane, or to the map's extent, and the burn severity window to "No study area", with no word.  The note under the box now names the study area that is no longer in the active map, until the user chooses again.
- FIXED, to be compiled:  the Movebank window (`OnAreaDropDown`).  When the kept study area is no longer listed, the window says which study area is not in the active map, and searches the studies again without it.
- LEFT FOR JEFF:  whether a window should take the study area back when its map is active again.


## 103. A window's count is worded as exact when it is for a larger rectangle

- FIXED, to be compiled:  the iNaturalist window (`WhereWords`, three places).  The words "in the rectangle around the study area" were added only for a layer.  For the extent of a map in a projected coordinate system the count is for the longitude-latitude rectangle around the extent, and the tool then cuts (the reviewers' run:  70 matched, 69 written).  The count, the species list and the photographs now say so.
- FIXED, to be compiled (26 December 2026):  the Movebank window (`MovebankPanel`, the note under the list of studies).  A study is listed when its main location lies in the longitude-latitude rectangle around the study area, and the note said "with a main location in" the layer or the map extent.  It now says "in the longitude-latitude rectangle around" it.
- CHECKED (26 December 2026), no fault:  the burn severity windows test each fire against the study area's own polygons, and their note counts the fires "in the rectangle around the study area" that do not touch it.


## 104. A citation or a summary names less than was asked for

- FIXED:  iNaturalist Observations (`citation`, `_run`).  With a place and a study area together the citation named the place alone;  a rectangle given as the study area was cited and recorded as "a rectangle", with its numbers only in a message of the run.  The citation now reads "from the polygons of X within Arizona, US", and a rectangle carries its longitudes and latitudes into the citation and the metadata.
- FIXED:  Movebank Animal Tracks.  The metadata's summary did not name the animals or the dates asked for (entry 107).  The engine takes no study area.
- FIXED (26 December 2026):  GBIF Species Occurrences, the three burn severity tools, NAIP Imagery and Weather Station Data.  A rectangle given as the study area was recorded in the metadata as "a rectangle", with its numbers only in a message of the run or nowhere.  The metadata (and the fire tools' messages) now give its longitudes and latitudes (`gbif_occurrences.rectangle_words`, used by GBIF and the fire tools;  NAIP's are of the rectangle before the margin, on NAD 83).
- CHECKED (26 December 2026), no fault:  two limits given together.  GBIF's and the fire tools' summaries list every choice of the run (`describe_filter`;  the name, the years and the study area).  NAIP Imagery and Weather Station Data take one study area and no second limit of place.


## 105. A look-up kept so as to ask once is never satisfied

- FIXED:  iNaturalist Observations (`lineages`).  A taxon was asked about unless every one of its ancestors was known, and an ancestor became known only when an answer named it.  The root of iNaturalist's taxonomy (id 48460 in the reviewers' recordings) is in every list of ancestors and in no answer, so every taxon was asked about:  4 requests for 92 taxa where 3 would do.  An ancestor that has been asked about is now known, named or not.
- CHECKED (26 December 2026), no fault:  GBIF asks for each source's name once in a run and keeps nothing between runs;  the Movebank window keeps its list of studies for the account signed in, an empty list included, and drops it at sign-out;  NAIP's dialog keeps the years of a rectangle for half an hour, and a failure for a shorter time;  Weather Station Data keeps NOAA's station lists and checks them against NOAA's dates after seven days.  None has a case that is asked for again and again.


## 106. A built-in example whose title promises more than its code gives

- FIXED:  iNaturalist Observations (the sidecar's second example, "Every mammal observation in a study area, whatever its grade").  It does not pass `exclude_captive`, which is checked by default, so captive animals are left out.  The page's copy of the example said so;  the built-in help now does too.
- FIXED (26 December 2026):  MTBS Burn Severity (the sidecar's second example).  Its title read "Every fire that touched a study area" and its code gives `year_from=2000`.  The title now says "Every fire since 2000", as the web page already did.
- FIXED (26 December 2026):  iNaturalist Observations, the title of the same second example.  It still read "Every mammal observation in a study area" over code for one year, without obscured locations and without captive animals.  It now reads "The mammal observations of one year in a study area, whatever their grade", as the web page does.
- CHECKED (26 December 2026), no fault:  the 33 other examples of the 14 Online Data and summary tools, each read against the tool's defaults.  Of the other tools, only the titles were read (all 116 titles of the 92 sidecars that have an example, for a word that promises a whole:  every, all, whatever, only, each);  their code was not laid beside the defaults.


## 107. A count or a date in a message or the metadata that is of the whole source, not of what was written

- FIXED:  Movebank Animal Tracks (`_run`).  The metadata's summary gave the counts and dates of the first pass over the files:  points of 2 animals over 10 days were summarized as "18 location fixes of 9 animals, 2008-03-17 to 2010-05-19" (the reviewers' run).  The warning about fixes flagged as outliers counted every flagged fix of the files:  with one animal asked for it said that 4 flagged fixes were included, and the output held none.  Both now count what was written:  the fixes, the animals they belong to, their first and last dates, and the flagged fixes among them.  The summary also names the animals and the dates asked for.
- FIXED:  NAIP Imagery (`Mosaic.settle`, `Mosaic.gave`, `build`, `_run`).  The days, the names, the states and the UTM zones in the messages and the metadata were those of every image the catalog listed for the rectangle around the study area, also of an image beside the polygons or wholly under a later image.  They are now of the images that gave cells to the raster.  The source that sends tiles cannot tell which image a cell came from:  its dates are still those of its catalog's rows for the rectangle, and the help says so.
- CHECKED by reading:  the burn severity tools.  The count of fires in the messages is of the fires left after the test against the study area's polygons and after the map IDs, and the acres are summed over the rows written.  The counts of rasters were not read.  The list of fire IDs that follows the count is the IDs asked for;  a warning now names those that brought no fire (entry 90).
- CHECKED (26 December 2026), no fault:  GBIF counts its sources and licenses as each record is written, after the records outside the study area are left out, and says how many were left out.  iNaturalist's metadata gives both numbers ("observations matched" and "points written"), and its taxa, grades and licenses are counted from the written points.  Weather Station Data's count is of the stations that have rows, which is what both outputs hold;  the dates in its summary are the dates asked for, and each station's first and last time step are fields of the station points.


## 108. Records of different sources joined on an identifier alone

- FIXED:  Movebank Animal Tracks (`Scan.by_study`, `Scan.shared`).  An animal was known by its identifier alone, so two studies in one folder that each have an animal "1" gave one track line:  an owl and a stork became one line of 8 fixes and 56,632 km, labelled as the owl (the reviewers' run).  An identifier that occurs in more than one study now gives one line for each study, with no sex and no life stage (the reference data do not name the study of the animal they describe), and a warning names the identifiers.  This changes what a released tool writes for such files.
- LEFT FOR JEFF:  a README in a folder is credited to every file in the folder.  In the reviewers' run a made-up wolf file beside the owl dataset got the owls' citation and terms.  Using the README beside the files is the documented design;  what is missing is a look at whether the README names the file.
- CHECKED (26 December 2026), no fault:  the three summary tools key every row on the feature's object ID.  The naming field is a second column, a label only, and a chart of features that share an ID says "mean of the features of each" ID.  The fire catalog's names:  entry 43.


## 109. A column of text typed as numbers, so that its values change

- FIXED:  Movebank Animal Tracks (`_whole`, `_decimal`, `extra_fields`).  A column became a number field when every value looked like a number.  In the reviewers' runs "00123" and "0045" were written as 123 and 45, "12E3" as 12000.0, "+5" as 5, and a number of 20 digits beside "1.5" as 1.2345678901234567e+19, while the help said "so nothing is lost".  A column is now a number field only when the field holds every value exactly as the file writes it:  no leading zeros, no plus sign, no exponent, whole numbers of 9 digits at most, decimal numbers of 15 significant digits at most.  Anything else is text.  This changes the field type of such columns in a released tool.
- FIXED (26 December 2026):  Classification Accuracy (`accuracy_assessment._is_number`, `_canon_label`).  A class label is taken as a number when it reads as one, so that a raster's 1 and a text field's "1" are one class.  The test was Python's `float()`, which also takes "inf", "infinity", "nan" and "1_000":  a class labelled INF stopped the tool (`OverflowError`), and one labelled NaN was dropped with the empty values, with nothing said.  A text label is now a number only when it is written as one.  Tried on those labels after the fix.
- LEFT AS IT IS:  the same tool reads the text labels "007" and "7" as one class.  That is its design (numerically equal codes are one class), set after an earlier review.
- CHECKED (26 December 2026), no fault:  the engines were searched for a type chosen by a look at values.  GBIF, iNaturalist, the fire tools and Weather Station Data write every field by a fixed list;  the summary tools copy the naming field by its own type.


## 110. A date field that rounds a fraction of a second up, into the next second or the next day

- FIXED:  Movebank Animal Tracks (`timestamp`, `first_fix`, `last_fix`).  A geodatabase rounds a time's fraction to the nearest second:  00:00:59.500 was written as 00:01:00 and 00:00:00.998 as 00:00:01 (the reviewers' run), and a fix at 23:59:59.600 goes to the next day (the suite's check).  The fraction is now dropped before the value is written, and `timestamp_text` keeps it.  The page said that the field holds the exact time.
- FIXED (26 December 2026):  the three summary tools (`prism_summary.id_value`).  A naming field of the features that is a date with a fraction of a second was copied into a date field, which rounds to the nearest second.  The fraction is now dropped first.
- CHECKED (26 December 2026), no fault:  GBIF and iNaturalist write their dates and times as text;  the fire tools write whole days;  Weather Station Data's hours are whole minutes;  the summary tables' period dates are made by the tools, as whole days or hours.


## 111. A look-up table that could not be read, and its codes left out or written with no word

- FIXED:  Movebank Animal Tracks (`fetch_study`).  Movebank sends a fix with a number for its kind of sensor, and the names come from a second request.  When that request failed (503 in the reviewers' stand-in run) the study loaded with `sensor_type` empty on every point and line, with no warning, and the kept data file had the same gap.  The numbers are now written, a warning says that the table could not be read, and a 429 stops the run.
- RELATED:  entry 38 (a second, smaller request whose failure throws the long one away) is the opposite fault.
- FIXED (26 December 2026):  GBIF Species Occurrences, a direct fetch.  The names of the sources come from a second request for each source.  One that failed left `datasetName` empty in that source's records, and the list in the messages said "(name not given)", with no word of why.  A warning now counts those sources and their records and says to run the tool again later.
- CHECKED (26 December 2026), no fault:  iNaturalist warns when the classification could not be read to its end;  a loaded GBIF download says which fields have no column;  Weather Station Data says when NOAA's station lists could not be checked and the kept ones were used.


## 112. A statement of what is never written, which is untrue of a part

- FIXED (words):  Movebank Animal Tracks.  The page's paragraph on signing in, the sign-in window and the built-in help said that the sign-in is never written to a report, a file or the metadata.  The password is in none of them;  the user name is in the messages, in the README the tool writes for a study and in the metadata of both outputs (the reviewers' runs with made-up accounts), as the page's "What is kept, and what is recorded" says.  The three texts now speak of the password and of the user name apart.  The window's text waits for a build.
- LEFT FOR JEFF:  whether the user name should stay in metadata that travels with data that are shared.
- RELATED:  entry 42 (a parameter that holds private text).
- CHECKED (26 December 2026):  the GBIF sign-in window promises of the PASSWORD that it is sent nowhere else and is never written to a settings file, a log or the geoprocessing history.  True:  the password goes only into the request's header.  The user name is printed in the messages on purpose ("Requesting the download on the GBIF account ..."), and the window does not say otherwise.  The ERA5 window promises of the key that it is never written to a settings file, a log, a message or the history.  True:  every error of the engine passes through `_scrub`, and the window words its own errors without Copernicus's text.  The burn severity window says the address "is not kept by this tool".  True:  the window saves it nowhere, and entry 42 took it out of the metadata, the history and the messages.  Read in the code;  no run with a made-up account was made.


## 113. An answer cut off while it is read, which no handler catches

- FIXED:  Movebank Animal Tracks (`_json`, `Session.get`).  `IncompleteRead` and `ConnectionResetError`, raised while an answer is read and not when the request is opened, passed both handlers, were not tried again, and ended in the unexpected-error report (the reviewers' runs).  Nothing was lost;  the run ended with the wrong message.  They are now tried again, and said in words after the last try.
- KNOWN:  NAIP Imagery.  `PlanetaryComputer._open` and `NationalMap.newest` and `read_tile` catch `http.client.HTTPException` and `OSError` around the whole read, and the suite has "cut" checks for the catalog, the token, The National Map's catalog and a tile, and "cut stream" checks for all of them but the token.
- CHECKED (26 December 2026), no fault in the engines:  every read of a server's answer in GBIF, iNaturalist, the fire tools, ERA5 Climate Data, PRISM Climate Data, Weather Station Data and the Movebank account lies inside a handler of `http.client.HTTPException` and `OSError`.
- TO ADD when the suites are next edited:  the iNaturalist and burn severity suites have a "cut" check and no "cut stream" check.  The other online suites have both.


## 114. Text the user typed, sent to a search that reads some characters as commands

- THE RULE (Jeff, 26 December 2026):  "I can see no circumstance where search text from our tools should be used as commands.  Please make sure our tools do not allow this, nor any data download tools in the future."  Text a user typed is only ever text.
- CHECKED, 26 December 2026 (the code of the nine engines and the six C# files that reach the network;  nothing was asked of a provider):  nothing a user types, and nothing a provider sends, is run as a command on the user's computer.  The toolbox has no shell and runs no text as code.  It unpacks an archive under the names it holds in one place only, Load Burn Severity Bundle, which tests every name against its own folder.  The add-in starts a program in three places only:  ArcGIS Pro's Python on two scripts of its own, with the arguments as a list and no shell, and a web address, tested first to be http or https.  `claude_tests/no_commands_test.py` (38 checks) reads the source and fails when any of that changes.
- CHECKED, the same day:  how typed text reaches a provider.  (a) As the value of a parameter that takes plain text, URL-escaped:  GBIF's names and keys, iNaturalist's taxon and place names.  (b) As a value inside JSON that `json.dumps` writes:  GBIF's predicates, the ERA5 request, the NAIP search.  (c) As a number the tool has tested:  years, a Movebank study number, map IDs.  (d) Weather station IDs are only compared with NOAA's lists;  the IDs in addresses and file names are NOAA's own.  (e) The two searches below, which are the only places where the provider reads the text in a language of its own.
- FIXED:  the search of the Movebank Data Repository (`movebank_tracks.search_words`;  C# `MovebankClient.SearchWords`, to be compiled).  The characters that are commands in the repository's search go as spaces, a word loses the + or - it starts with, and AND, OR and NOT in capitals go in small letters.  Before, a bracket or a quotation mark without its partner stopped the search (422), and a dataset title pasted whole ("Data from: Study ...") found 0.  A DOI is cut at a quotation mark or a backslash before the lookup puts it between quotation marks.
- FIXED:  the burn severity tools' search by fire name (`burn_severity.catalog_filter` and `name_matches`;  C# `BurnClient.Filter` and `NameMatches`, to be compiled).  The typed name always stood between quotation marks with its own doubled, which is the whole rule of the catalog's filter language for a text value (GeoServer's ECQL reference, read that day), so it could not add words to the filter.  But `%` and `_` in it were wildcards, and the reference names no way to write them as themselves.  Neither is sent as typed now, nor is a backslash:  each goes as "any one character" by the tool's choice, and the fires that come back are checked against the typed text.  A name of such characters with fewer than two others is refused, since it would ask the catalog for every fire.  The help of the three tools and their pages no longer speak of wildcards.
- NOT PROVEN LIVE:  no search was sent to the repository or to the catalog.  Plain words are sent exactly as before, and the two suites prove what is sent (`burn_severity_test.py`, 167;  `movebank_tracks_test.py`, 194).
- FOR EVERY NEW DATA DOWNLOAD TOOL:  the rule and its reasons are written above `catalog_filter` in `burn_severity.py` and above `search_words` in `movebank_tracks.py`.  Its suite must show, against the stand-in server, that what is sent holds none of the provider's own signs.

## 115. A line cut at the 180th meridian at a point on the straight line in degrees

- FIXED:  Movebank Animal Tracks (`_split_dateline`, `_meridian_latitude`).  The cut point was put where the straight line in degrees between the two fixes meets the meridian.  For a long step, from 170 E 70 N to 150 W 60 N, `length_km` was 2167.11 against 2134.26 km of geodesic between the fixes (the reviewers' run:  1.54 per cent more).  The cut is now where the great circle through the two fixes meets the meridian;  the suite's check has the length within 0.05 per cent of the geodesic.  With it:  two fixes in a row at exactly 180 and exactly -180 gave two parts that each span 360 degrees of longitude, and now give two short parts.
- RELATED:  entries 32 and 95 (rectangles across the meridian).
- CHECKED (26 December 2026), no fault:  every engine and window was searched for code that cuts a shape at 180 degrees.  Movebank Animal Tracks alone cuts a polyline there.  The tools that name the meridian (Voronoi, Concave Hull, GRTS, Fetch, Radiating Lines, Kernel Density) move the longitudes to one side of it or work in a projected coordinate system, and cut nothing.


## 116. A window's button left disabled after a request that failed

- FIXED, to be compiled:  the Movebank window (`SearchPageAsync`).  "Show more" raises the page number and is disabled while the request runs;  the branch for a failed request only wrote the error, so the button stayed disabled and the rest of the list needed a new search.  The page number is now put back and the button enabled again.  It was read, not run.
- FIXED, to be compiled (26 December 2026):  the iNaturalist window (`SpeciesPageAsync`, `LoadPhotosAsync`).  "Show more" of the species list and "More photographs" were disabled for the request and enabled again only when it succeeded.  After a failure the species list also kept its raised page number, so the next click would have skipped a page.  Both buttons are now enabled again after a failure, and the page number is put back.  Read, not run.
- CHECKED (26 December 2026), no fault:  the burn severity windows enable their buttons in a `finally`;  the GBIF window does not disable its "more" button for a request.


## 117. A message that points to a file the dataset does not have

- FIXED:  Movebank Animal Tracks (`_run`).  For a published dataset of one data file and no README the report said that the original files are kept, "the data, the README, which describes the study and its terms of use", and told the user to read the README;  the folder held the data file only (the judging's offline run).  The README is now named only when there is one;  with none, the report says so and gives the address of the dataset's page.
- RELATED:  entry 49 (a message that says something was done, when the call that does it may have failed).
- FIXED (26 December 2026):  Movebank Animal Tracks, a study fetched with an account.  The reference data about the animals are a second request, and the run goes on when it fails.  The report still said that the data are kept "with the reference data about the animals", and nothing said why sex and life stage were empty (also entry 111).  The reference data are now named only when they were written, a warning says when they were not, and a reference file that was half written is removed.
- CHECKED (26 December 2026), no fault:  the other messages of the Online Data engines that say a file is kept (GBIF's zip file, PRISM's grids, NOAA's station lists, Movebank's data files) are said of files the run has just written or measured.  No engine's message names a layer file or a citation file.


## 118. A failed open that a library remembers, so that the tool's next tries ask nobody

- FIXED:  NAIP Imagery (`_forget_failed_opens`, `_read_layers`).  GDAL's `/vsicurl` remembers an address that failed to open.  The tool's second and third tries of an image whose first request was answered 403 or 404 were answered from that memory:  the server was asked once, and the run failed as "broke off three times at the same place" after its own waits (the suite's count before the fix, and a reviewer's script on a local server).  After a 429 a second run in the same process failed with no request at all, until the token and with it the address changed (a reviewer's log).  What GDAL remembers of the web is now dropped after every read that failed (`gdal.VSICurlClearCache()`).  The suite reads an image through `/vsicurl` from the stand-in:  a first answer of 404 is followed by a real second request, and an address that failed is read by the next build.
- RELATED:  entry 105 (a look-up kept so as to ask once is never satisfied).
- KNOWN:  no other engine opens a web address through GDAL (the word `vsicurl` is in `naip_imagery.py` alone).
- CHECKED (26 December 2026), no fault in the engines:  each run makes its own service object, and what it learns of a server in trouble (PRISM's and NOAA's "asked nothing more" flags, NAIP's token) is kept on that object and ends with the run.  NAIP's dialog keeps a failure for 60 seconds, by design, so that the dialog does not wait twice.
- LEFT AS IT IS:  the Movebank window keeps its list of studies until the sign-in changes, also a list that came back empty, so a study the account gains access to while the window is open is not listed until the window is opened again.  Asking Movebank again at each search is what the rule about providers avoids.


## 119. A round corner made of a fixed number of straight pieces, which falls short of the distance

- FIXED:  NAIP Imagery (`buffer_pieces`, `_Clip`).  The distance around polygons was laid out with 12 straight pieces to a quarter circle whatever the distance, so at a corner the line lay inside the true one by 0.21 per cent of the distance at the middle of a piece.  With 300 m around a square of 100 m and cells of 0.6 m, 2,268 cells within the distance were set to NoData, the farthest 0.63 m inside it (the judging's count, and the suite's before the fix).  The pieces are now as many as keep the line within a quarter of a cell of the true one, 720 at the most.
- MEASURED (26 December 2026, ArcGIS Pro 3.7):  the `buffer` of an arcpy geometry gives true curves, not straight pieces.  A point's buffer has the area of the circle to nine decimals, and a polygon inset by 30 comes within 0.001 of 30 of its reflex corner.  The shortfall comes afterwards, where a tool straightens the curves:  across an arc, straight pieces lie nearer to the corner than the arc does.
- FIXED (26 December 2026):  Random Points and Random Arrays (`random_points._prep_rings`, `wildlife_geom.densify_curves`).  The polygon inset by the minimum distance from the boundary was straightened with pieces that came up to 0.37 per cent of the distance nearer to a reflex corner of the boundary (99.63 where 100 was asked:  measured).  The pieces now stay within 0.02 per cent of it (99.98:  measured).
- CHECKED (26 December 2026), nothing to fix:  Bottleneck Analysis and Patch Analysis buffer by at most one unit, to repair a shape;  the buffer in `cartography_tools.py` draws a graphic.  No distance of theirs decides which cells or points are kept.


## 120. A bound in the code that neither the help nor the owner's decision has

- FIXED:  NAIP Imagery (`is_mean`;  `Mosaic._view`, `cells_read`, `mean_rows`, `metadata_parts`).  Jeff's decision of 3 December 2026 and the help say that a larger cell is the mean of the imagery's own cells it covers.  The code made means only from 1.5 times the imagery's cell size on, and interpolated below that:  at 0.75, 0.8 and 0.89 m from 0.6 m the cells lay 6 to 12 of 255 from the true mean on average (the judging's measure on an image of noise).  On the suite's own image of noise, at 0.75 m, the largest difference from the true mean was 60.8 before the fix and no more than 0.5 after it.  The mean is now made at every larger cell size.  This changes what a released tool writes at cell sizes between 1 and 1.5 times the imagery's own.
- CHECKED:  the burn severity tools.  Of the numbers at the top of `burn_severity.py`, the 500 fires of a bundle request and the 5 failures in a row were in the help.  The 60 characters of a raster's name and the five minutes of the longest wait were not, and are now.
- CHECKED (26 December 2026):  `fires_holding` asks for the fires of one year whose rectangles meet one fire's rectangle, and reads one page of 500.  Were the page full, a neighbouring fire could go unnamed in the warning;  no cell is changed either way.  Left as it is.  The 2,000 fires of the window's list:  the window says so in the line under its list when a search reaches them;  the three pages now say it too (the pages' draft;  they are made again at the end of this pass).
- SEARCHED (26 December 2026):  36 numbers at the top of the Online Data and summary engines, each looked for in the tool's built-in help and on its page.  31 are in one or both.  FIXED:  GBIF's 200 MB, above which a download's table of photographs is not read (the photoURL field's description, in the metadata and on the page).  TO ADD at the end of this pass:  the 1.5 GB of results that Summarize PRISM Data and Summarize ERA5 Data hold at once (a row in each page's table of messages).  LEFT:  NAIP's 100,000 images of one search and the 400 years that Summarize Weather Station Data takes as the most a table can span, which are tests of a request or a table that is not sensible.
- NOT SEARCHED:  the engines of the tools that are not Online Data or summary tools.


## 121. A statement about the output that is written from a constant, with nothing checked

- FIXED:  NAIP Imagery (`build`, `NEAREST_NOTE`, `NEAREST_SUMMARY`).  For the source that sends tiles the list of methods was the constant "own", so every run said "The cells are the imagery's own:  nothing was resampled", in the messages and in the metadata.  The tool asks that service for the value of the imagery's nearest cell and cannot see where the service's own cells lie:  a reviewer's stand-in, which samples as the tool asks, gave a raster 0.333 of a cell off the image's rows under that sentence.  The run now says what is known:  cells of the imagery's own size, each with the value of the nearest cell, which can move values by up to half a cell.  The real service was not asked.
- RELATED:  entry 49 (a message that says something was done, when the call that does it may have failed) and entry 45 (a cut from a provider's mosaic, labelled as one record's own data).
- CHECKED (26 December 2026), no fault:  the Online Data and summary engines were searched for such sentences ("nothing was", "no cell was", "deleted no", "not resampled", "no other file"), and each was traced.  The "Nothing was fetched / written / sent" sentences belong to refusals that are raised before the step they name.  "This run deleted no files" and "deleted the N station files it downloaded and no other file" are counted (entry 48).  "No cell was changed or left out" (the fire tools) and "Nothing was left out for being near" (Weather Station Data) are said of steps the code does not have.  PRISM's "The cells are PRISM's own, not resampled" holds because the tool reads PRISM's cells by row and column and has no resampling step.  The engines of the other tools were not searched.


## 122. A secret taken out of a message by a pattern that misses one of its forms

- FIXED:  NAIP Imagery (`PlanetaryComputer.scrub`).  The token the tool holds is removed from a message by its own text, and any other signed address by a pattern.  The pattern wanted a plain character first, so a signature that begins with an encoded character ("%2B", "%2F") stayed in the text when its token was not the one held.  The pattern now takes an encoded character anywhere in the value.
- RELATED:  entry 33 (a stored secret quoted whole in an error) and entry 42 (private text written to the metadata, the history, the messages and the error report).
- CHECKED:  the burn severity tools take nothing out by a pattern:  the address is in no message that the tool words itself.  The gap was the portal's own words (entry 127).
- FIXED (26 December 2026):  ERA5 Climate Data (`_scrub`) took the key out only as it is written.  It now takes out the URL-encoded forms too.  Movebank Animal Tracks took nothing out:  see entry 127.  A form of a secret that the tool does not hold cannot be searched for.


## 123. A reader that gives "no value" as 0

- FIXED:  Load Burn Severity Bundle (`empty_numbers`, `facts_of`).  A bundle's perimeter is a shapefile, and arcpy's cursor gives an empty dBASE number as 0.  Six numbers that the bundles of the review leave empty were written as 0:  the dNBR standard deviation of the Schultz fire of 2010, four thresholds of RAVG's Museum fire and the greenness threshold of BAER's (the judging's count;  on 25 December 2026 the same six were empty when the 16 perimeters of the reviewers' kept bundles were read with GDAL).  GDAL tells an empty number from 0, so the tool now asks it which numbers are empty and writes them empty.  The suite empties three numbers of its own bundle and keeps one that is truly 0.
- CHECKED (26 December 2026):  no other tool opens a provider's shapefile or dBASE table.  The bundle loader was the one place where a tool read a file that the user had never seen in ArcGIS.
- LEFT AS IT IS:  a user's own shapefile or dBASE table whose empty numbers were written by other software.  ArcGIS shows such a number as 0 in the layer's own table, and the tools summarize what the layer shows.  The entry's test (a shapefile with a number emptied by GDAL, run through each tool) was not run.


## 124. A provider's second mark for "no value", which the code does not know

- FIXED:  the burn severity tools (the perimeters of `burn_severity.py` and of `burn_severity_bundle.py`).  The code emptied a number of 9999 or more.  The catalog also has 999 in the thresholds:  BAER's Haywire fire of 2022 was written with a high threshold of 999 and a greenness threshold of 999, and the Tunnel and Pipeline fires with a greenness threshold of 999 (a reviewer's kept output).  A threshold of 999 or -999 is now left empty, in both tools.  In the 16 perimeters of the reviewers' kept bundles the thresholds hold 9999 and no 999;  the loader takes both.
- LEFT FOR JEFF:  three thresholds of 0 in hundreds of RAVG and BAER rows, and acres of 0, 9,999 and 999,999 (Clear Lake 2006 has 999,999 acres in the catalog, and its perimeter encloses about 553:  the judging's reading of a reviewer's captured output).  The field's definition says that the acres are as the program reports them, so whether they become empty is his choice.
- MEASURED (26 December 2026), no fault:  NOAA's station files.  The reviewers' kept downloads were read (104 distinct GHCN-Daily files and 69 GHCNh files;  nothing was asked of NOAA).  The values that look like a mark, or lie far outside what an element can be, were:  9999 as the time of the fastest wind (FMTM, 395 values), 32767 there (5), a peak gust at 33:06 (1), temperatures past 70 degrees C (49), winds past 150 m/s (51) and a mean wind past 100 m/s (1).  Every one carries NOAA's quality flag X, so the tool leaves it out unless the user keeps flagged values.  None was without a flag.  The hourly files' own elevation column holds -999.9;  the tool takes elevations from NOAA's station lists, where it empties a value of -999 or less.
- CHECKED (26 December 2026), no fault:  PRISM's grids are read with the no-data value each grid itself declares, and a value that is not finite is taken as no data;  ERA5's files are read through the netCDF library's own masks (`_FillValue`, `missing_value`).  In GBIF's files a text that is not a finite number in a number column is left empty (`_to_float`);  iNaturalist sends JSON, where no value is `null`;  Movebank's extra columns are numbers only when every value is written as one (entry 109).


## 125. A name cut at its end, which loses the part that tells the outputs apart

- FIXED:  the burn severity tools (`raster_name`).  A raster's name is the program, the fire's name, the year and the product, and a name of more than 60 characters was cut at its end.  For a fire with a long name the product went, or the year and the product, and the rasters of the fire were told apart only by `_2` to `_7` (a reviewer's run of a bundle of seven rasters).  The fire's name is now what is shortened.  This changes the names of the rasters of a fire whose plain name is longer than 60 characters, so a later run does not replace the rasters that an earlier version wrote for such a fire.
- CHECKED (26 December 2026), no fault:  a column name of the summary tools that is cut to a dBASE table's 10 characters and then matches another gets a number at its end (`write_table`;  Jeff's decision of 25 December 2026).  Movebank Animal Tracks cuts no folder or file name:  the folder is named for the output and the dataset's DOI or study ID, whole, and only a dataset with no DOI is known by the first 8 characters of its identifier.  NAIP Imagery writes to the names the user gives and cuts none.


## 126. The files of two folders read as one thing, because their names give the same key

- FIXED:  Load Burn Severity Bundle (`find_fires`, `find_unread`).  A folder that held a fire's bundle in the UTM projection and in Albers was read as ONE fire.  Each file of the second folder took the place of its namesake, 3 of the 6 rasters were loaded, under names with a date in them, and the warning said that the other folder held "no raster or perimeter it can read" while it listed three .tif files and a .shp there (a reviewer's run).  A fire that is in two folders with files of the same names is now read from one of them, the folder with the most files the tool reads or the first by name, and a warning names the folder that was not loaded.
- CHECKED (26 December 2026):  PRISM Climate Data, Weather Station Data and Movebank Animal Tracks do not walk subfolders for their kept files:  each kept file is looked for at one path made from its name, and Movebank lists one folder.  Summarize PRISM Data does walk subfolders.  It keeps the two datasets apart by their folders, and says how many grids were found more than once and which kind is preferred.
- FIXED (words, 26 December 2026):  Summarize PRISM Data.  Of two copies of a grid that are alike in name form, stability and zip, in two subfolders, the first found is used, and the message did not say so.  It now does, and that the tool does not compare what they hold.


## 127. A provider's own words put into a message, with what the user typed in them

- FIXED:  the burn severity tools (`without_address`, `request_bundles`).  The e-mail address for the bundles is never printed (entry 42).  When the portal did not take the request, its own answer went into the warning as it came, so an answer that repeats the address would have printed it.  Found on 25 December 2026 while the tool was read for entry 122;  no such answer of the portal's was seen.  The address is now taken out of the portal's words as typed, in any case and URL-encoded, and when the place after the @ is still there the words are not shown at all.
- RELATED:  entries 33, 42 and 122.
- FIXED (26 December 2026):  GBIF Species Occurrences (`holds_sign_in`, `_open`;  the window's `HoldsSignIn`, to be compiled) and Movebank Animal Tracks (`Session.words`).  Both put the provider's own words into a message.  When those words repeat the password (as typed or URL-encoded) or the header that carries the sign-in, they are now left out.  No answer of GBIF's or of Movebank's was seen to do so.  ERA5 Climate Data already passed Copernicus's words through `_scrub` (entry 122).


## 128. A second layout of a provider's files, taken for the one the tool already knew

- FIXED, 26 December 2026 (Jeff's own run in Pro, after the reviews):  Load Burn Severity Bundle (`find_dated`, `dated_attributes`, `BA4_CLASSES`).  The bundle the portal sent for the Initial assessment of the Prisoner Lake fire of 2012 (RAVG;  the catalog marks the assessment "nonstandard") names its files by the fire's ID and the dates of the two satellite images (`mt4753011314920120730_20110813_20120916_rdndvi_ba7.tif`), with no program name and no map ID.  It holds GeoTIFFs with cells of 20 meters in Albers, its perimeter as `..._burn_bndy.shp`, and a text file, `..._ravg_metadata.txt`, that lists every raster and its classes.  The tool took it for BAER's older form.  It said the bundle held ERDAS Imagine files, the first classification (BARC) and no perimeter;  it took the perimeter from the catalog;  it named the rasters by their files (`RAVG_PRISONER_L_2012_mt4753011314920120730_rdndvi_ba4_raster`);  and it gave the four class rasters no class names.  Such a bundle is now read like any other:  its own perimeter, the rasters under their product names (`RAVG_PRISONER_LAKE_2012_rdndvi_ba7`), the classes named, and no request to the catalog.  New to the tool from the bundle's own metadata file:  basal area loss in four classes (`ba4`), dNDVI and RdNDVI, and the seven classes with class 9 for cells that could not be assessed (`ba7_unmappable`;  no such file was seen).  The perimeter's map ID is empty, and its assessment is read from the metadata file.
- FIXED with it:  the words about BARC and Imagine files are now said of BAER's older fires only, and a fire of another program whose files are not named as the portal names them gets words of its own.  "1 of the fire came in the portal's older form" is now "The fire came in the portal's older form".
- FIXED with it:  for a fire in the older form the catalog is asked for the perimeter, and a fire the catalog lists twice (Initial and Extended) got the first row's perimeter without a word.  A warning now names the assessments the catalog lists and says whose perimeter was taken.  The two assessments of the Prisoner Lake fire have perimeters of 5,526 and 3,641 acres.
- FIXED with it:  MTBS, RAVG and BAER Burn Severity.  A fire asked for by one of its assessments (a fire ID, a colon and a map ID) was told only in the raster's metadata that the image service does not say which assessment its cells show.  The message that the other assessment was left out now says it too, when rasters are fetched.
- SEEN, not changed:  the image service's three rasters for this fire against the bundle's Initial rasters, brought onto the same cells.  They agree in 87 to 89 percent of the cells, the class shares differ by less than 0.3 of a percentage point, and the service has cells over the whole Initial perimeter.  That fits the Initial assessment and does not prove it:  the Extended bundle was not looked at.
- NOT DONE:  whether the other 64 RAVG assessments that the catalog marks "nonstandard" come in this layout, and whether MTBS has such bundles.  It can only be seen in bundles, and a bundle comes by a request by email, which I do not make.  The loader reads this layout wherever it meets it, and a fire whose files it does not know gets words of its own.
- CHECKED (26 December 2026), no fault:  Summarize PRISM Data says of files that are not named as PRISM names them that they "do not carry a name PRISM gives the grids this tool reads, and were left alone";  Movebank Animal Tracks says of a CSV file that is not its usual data file that it "is not a Movebank data file", with the column it lacks.  Neither puts another layout's words on what it does not know.


## Known from the judging, to confirm when each tool is fixed

- The 400-vertex densify rule:  found in `prism_climate`; the same code is at `era5_climate.py` 2931, `gbif_occurrences.py` 835, `naip_imagery.py` 1449 and `weather_stations.py` 3329.  The GBIF window has its own copy of the rule in C# (`GbifActions.cs`), taken out on 25 December 2026 and not yet compiled;  the other windows' C# was not searched for it.
- Two outputs given as the same dataset:  now entry 8.
- An output table `NAME.dbf` beside `NAME.shp` destroys the shapefile:  found in `prism_summary`; the check of a table in a folder is shared.
- Four faults of iNaturalist Observations lie in code that the other Online Data tools share.  They are listed in `D:\Tool_Reviews\_launcher\judging\inaturalist\notes.md`.  Now entries 72 (a layer with no coordinate system), 2 (a failed run after ArcGIS has removed the output), 102 (a window's study area dropped when the map changes) and, left for Jeff, a window closed during a run (it cancels the run).
- A spool file is left in Temp when a run fails while it writes points:  seen in iNaturalist Observations.  FIXED on 25 December 2026 (entry 101):  the cause was as the judging read it.  The file the reviewers' run left on 24 December 2026 (`inaturalist_f1rfc2hl.jsonl.gz` in Temp) made two checks of `inaturalist_observations_test.py` fail, because they looked at the whole of Temp;  since 25 December 2026 the checks compare before and after (`spools_left`), and the suite passes with that file there.
- Load Burn Severity Bundle inserts WGS 84 shapes into a feature dataset of another coordinate system without `clip_tools.project_geometry`.  FIXED on 25 December 2026:  the perimeters are refused inside a feature dataset, in the engine and in the dialog, as the three tools that fetch refuse them.


## Tools fixed so far

| Tool | Critical and major faults | State |
|---|---|---|
| MTBS, RAVG and BAER Burn Severity; Load Burn Severity Bundle | 11 | 11 fixed and tested on 25 December 2026, the last 4 by Jeff's decisions of that day (entries 42 to 45);  the window's fixes wait for a build |
| Weather Station Data | 7 | 7 fixed and tested on 25 December 2026, the last by Jeff's decision (entry 52);  "still reporting" stays at 12 months, his decision |
| Summarize ERA5 Data for Features | 3 | 3 fixed and tested on 25 December 2026;  entries 14 and 16 settled by Jeff that day |
| GBIF Species Occurrences | 4 | 4 fixed and tested on 25 December 2026;  entries 17 and 18 settled by Jeff that day (the window's part waits for a build) |
| Movebank Animal Tracks | 8 | 8 fixed and tested on 25 December 2026, the last 2 by Jeff's decisions (entries 19 and 46;  entry 24 settled too);  the window's parts wait for a build |
| PRISM Climate Data | 5 | 5 fixed and tested on 25 December 2026, the last 2 by Jeff's decisions (entries 2, 3 and 9);  to be tried in Pro after the build |
| Summarize PRISM Data for Features | 3 | 3 fixed and tested on 25 December 2026;  entries 30 and 31 settled by Jeff that day |
| ERA5 Climate Data | 4 | 4 fixed and tested on 25 December 2026, the last by Jeff's decision (entries 47 to 50);  with it the study area across the 180th meridian (entry 32) and the output file (entries 2 and 3);  the window's parts wait for a build |
| iNaturalist Observations | 5 | 5 fixed and tested on 25 December 2026 (entries 35 to 39;  the window's parts wait for a build);  entry 36 settled by Jeff that day, and entries 36 and 39 change a released tool's behavior |
| NAIP Imagery | 2 | 2 fixed and tested on 25 December 2026 (entries 40 and 41) |


## The minor faults and notes (the second pass, begun on 25 December 2026)

| Tool | State |
|---|---|
| PRISM Climate Data | Done on 25 December 2026 (entries 50 and 54 to 58).  Left for Jeff:  a grid reissued on the day it was fetched;  the citation's date;  annual solar grids;  a checksum pass on every read of a kept grid |
| ERA5 Climate Data | Done on 25 December 2026 (entries 58 to 66).  The window's two parts are compiled (build 1.127.122.11, 26 December 2026) and are to be tried in ArcGIS Pro.  Left for Jeff:  the cells centered on the 180th meridian taken automatically (one request);  the reason of a failed request (not judged);  About Online Datasets (at the release) |
| Summarize ERA5 Data for Features | Done on 25 December 2026 (entries 67 to 75).  The file round the globe at the 180th meridian was already put right by entry 32.  Left for Jeff:  a month of a file of months counts by its first day (now said in the help);  bilinear interpolation gives a point up to half a cell beyond the file's edge the edge cells' values, in Summarize PRISM Data too;  a cell center exactly on a polygon's edge;  a count of time steps for each variable;  an output table given as the path of a geodatabase;  whether the steadiness has no standard deviation of the cells on purpose |
| Summarize PRISM Data for Features | Done on 25 December 2026 (entries 77 to 81, and the parts of 67 to 74 that are its own).  Help only:  a line break in a .csv cell is written as a space;  `N_Provis` is empty where a grid's name does not tell;  ArcGIS removes an existing table before a run that then fails.  Left for Jeff:  bilinear interpolation at the data's edge (with Summarize ERA5 Data);  grids of the All networks and the Long-term networks datasets mixed across variables, with nothing said;  an average across the years asked for with the whole span, from a script, dropped in silence |
| Weather Station Data | Done on 25 December 2026 (entries 82 to 90, and entry 72).  The dialog's refusal of a layer with no coordinate system is to be tried in Pro.  Left for Jeff:  a failed run after ArcGIS has removed outputs of the same names;  the window replaces outputs without asking;  an ID whose two lists place it on either side of the area's edge;  built days replace the lesser elements of a daily record;  the window has no box for the largest download;  a built day is named for the day its total ends (a design question);  monthly snowfall with totals of several days (not judged:  one small request to NOAA would settle it) |
| GBIF Species Occurrences | Done on 25 December 2026 (entries 91 to 100, and entries 82 and 84).  The window's two parts (the 400-vertex rule and the note of tab 5) are compiled (build 1.127.122.11, 26 December 2026) and are to be tried in ArcGIS Pro.  Left for Jeff:  the Media attached field holds GBIF's own list from a download and StillImage or nothing from a fetch (to make them the same changes what a released tool writes);  the species service's answer was coded from GBIF's documentation, with no answer seen;  a failed run after ArcGIS has removed the output of the same name (now said in the help;  to write under another name and swap is his choice);  one name of several that gives no records is still not said (entry 90) |
| iNaturalist Observations | Done on 25 December 2026 (entries 101 to 106, and entries 2, 36, 72, 82, 88, 92, 95 and 96).  The window's parts (the study area that is no longer in the map, the wording of the counts, the count by two rectangles) are compiled (build 1.127.122.11, 26 December 2026) and are to be tried in ArcGIS Pro.  Left for Jeff:  the limit of 2,000,000 lets a run at the very top make a little more than 10,000 requests;  closing the window cancels a run without asking;  with a polygon study area an obscured observation is kept or left out by its random public point (a message could count them);  `scientificName` holds the observer's own words where there is no taxon (now said in its definition;  to leave it empty changes what a released tool writes);  the help does not yet say that a search by place uses the hidden true coordinates and passes over private observations (the judging has it from a search extract;  iNaturalist's help article was not read);  the window's species list and photographs for a study area across 180 |
| Movebank Animal Tracks | Done on 25 December 2026 (entries 107 to 117, and entries 2, 4, 10, 22, 25, 31, 48, 60, 70, 82, 84, 88, 90, 91, 92, 96, 101, 102 and 104).  The window's parts (Show more after a failed request, every related publication, the study area that is no longer in the map, the sign-in window's words, the words for 429 and 422) are compiled (build 1.127.122.11, 26 December 2026) and are to be tried in ArcGIS Pro.  Left for Jeff:  a README in a folder is credited to every file in the folder;  files without locations (light levels, acceleration) are fetched whole before they are found to hold no fixes;  whether the account's user name should stay in the metadata;  the search text is now sent as plain words (entry 114, 26 December 2026;  not tried against the live service);  changes to what a released tool writes:  columns of codes are now text, the date fields drop the fraction of a second, an identifier shared by studies gives a line for each study |
| NAIP Imagery | Done on 25 December 2026 (entries 118 to 122, and entries 48, 54, 70, 82, 84, 93, 97, 107 and 113).  Left for Jeff:  a cell of 0 in all four bands of a later image is laid over an earlier image's values (the help states it, with its reason);  whether Newest should prefer a year that covers the study area (his ruling of 3 December 2026 stands);  whether The National Map's catalog holds a four-band image that is not NAIP (one request, at his word);  GDAL's own three further requests after a 429 at the image store, and the seven requests for a tile that The National Map answers with a 5xx;  the dialog's `years_at` (older, waiting).  Changes to what a released tool writes:  cells between 1 and 1.5 times the imagery's cell size are now means (his decision B of 3 December 2026) |
| MTBS, RAVG and BAER Burn Severity; Load Burn Severity Bundle | Done on 25 December 2026 (entries 123 to 127, and entries 48, 54, 72, 82, 90, 92, 95, 102, 107, 114, 120 and 122).  The windows' parts (a map ID of 0 kept apart from no map ID;  the study area that is no longer in the map, in the burn severity and the GBIF windows) are compiled (build 1.127.122.11, 26 December 2026) and are to be tried in ArcGIS Pro.  ANSWERED and FIXED (Jeff, 27 December 2026;  see the last section):  cells of dNBR 0 inside the perimeter are counted as no data in the bundle's summary (Schultz 2010:  140 such cells, and a mean of 299.218 without them against 298.550 with them).  Left for Jeff:  the bundle's summary table has no map ID (to add one changes a released tool's table);  the Referer of the bundle request;  acres of 9,999 and 999,999 (thresholds of 0 and acres of 0 are ANSWERED, Jeff, 26 December 2026:  "Do not convert any values from 0 to empty";  they stay as the catalog gives them);  `%` and `_` in a fire name are now plain characters (entry 114, 26 December 2026;  not tried against the live service);  the window's list for a study area across 180.  Changes to what a released tool writes:  the names of the rasters of a fire whose plain name is longer than 60 characters;  a threshold of 999, and a number that a bundle leaves empty, are now empty;  perimeters of a bundle are refused inside a feature dataset;  a RAVG bundle with files named by the fire's ID and two dates is now read as a bundle, with its own perimeter and other raster names (entry 128, 26 December 2026) |

## The pass over the unchecked lines (26 December 2026)

Jeff, 26 December 2026:  "There are numerous cases in the list where a potential problem is listed and then declared as "Not Checked".  Please check these and repair them automatically unless you need a specific direction from me on what to do."

At the start 127 lines said NOT CHECKED.  Each now says what was found:  CHECKED (read, and no fault), MEASURED (run or counted), FIXED, LEFT AS IT IS (with the reason), LEFT FOR JEFF (a choice that is his), or NOT DONE (it needs a request to a provider, or ArcGIS Pro's window, neither of which I use without his word).  No provider was asked anything in this pass.  One line still says NOT CHECKED:  the iNaturalist window's count for a map extent across the 180th meridian (entry 95), which can only be seen in ArcGIS Pro.

Built:  every change to a window that an entry above calls "to be compiled", "not compiled" or waiting for a build is compiled since build 1.127.122.11 (26 December 2026).  What is left of those is the look at them in ArcGIS Pro.

Left for Jeff or open, by entry (each entry has the whole of it):

| Entry | The question |
|---|---|
| 2 | A run that fails after ArcGIS has removed an existing output of the same name leaves nothing.  The help of the Online Data and summary tools now says so.  Should the help of the other tools say it too? |
| 15 | ANSWERED and FIXED (Jeff, 27 December 2026;  see the last section).  Should the zonal tools warn when a zone lies partly beyond the raster, as the summary tools now do?  It would be a new warning in several released tools. |
| 19 | The layer file of default symbology is named for the output alone, so two geodatabases in one folder with an output of the same name share it.  The data are not touched. |
| 26 | ANSWERED (Jeff, 27 December 2026):  no, the hull of the points with no group value is still built, and the warning stays.  No change to the code.  Should Concave Hull leave out the points with no group value, as the LoCoH tools do? |
| 27 | Topography along Lines and Split Lines project a polyline by its vertices, so a long straight piece is sampled along a slightly different path than the one drawn.  Added vertices would show in the output polylines. |
| 52 | FIXED (Jeff, 27 December 2026;  see the last section).  Summarize Weather Station Data does not read `Prcp_How`, so a kept 24-hour total with more than 12 shared hours is counted in its months. |
| 58 | FIXED (27 December 2026;  see the last section).  ERA5 Climate Data could take the cells centered on the 180th meridian by itself.  One small request to Copernicus would show what it returns for a rectangle that ends at exactly 180. |
| 68 | A count for each variable in the summary tables would need more columns. |
| 81 | A refusal guessed from `X.gdb` standing beside the `X.dbf` asked for.  What the Geoprocessing pane does was not seen. |
| 82 | ANSWERED, CHANGED and TRIED BY JEFF:  the portal took the request (27 December 2026, second round;  see the last section).  The Referer that the bundle request sends, which a reviewer asked about. |
| 85 | ANSWERED and FIXED (Jeff, 27 December 2026;  see the last section).  PRISM's citation gives the date of access as the day of the run, also when kept grids of an earlier day were used.  I would write the span of days. |
| 89 | ANSWERED and DONE (Jeff, 27 December 2026, second round):  yes.  Should the monthly check of the sources fetch one fresh station file from NOAA? |
| 90 | ANSWERED and FIXED (Jeff, 27 December 2026, second round):  a warning.  GBIF and iNaturalist say nothing when one of several names gives no record.  To say it costs one small count for each name. |
| 92 | The three summary tools now size a dBASE text column by its bytes.  Should the other tools that copy a user's text into a shapefile or a dBASE table be swept for the same? |
| 102 | Should a window take its study area back when its map is active again? |
| 108 | A README in a folder is credited to every Movebank file in that folder. |
| 112 | ANSWERED and FIXED (Jeff, 27 December 2026, second round):  it is taken out.  Should the Movebank user name stay in the metadata of data that are shared? |
| 124 | ANSWERED (Jeff, 27 December 2026, second round):  left as the catalogs give them.  No change.  Acres of 0, 9,999 and 999,999 and thresholds of 0 in the fire catalogs:  marks for no value, or values? |

Left as it is, with the reason in the entry, for him to overrule:  109 (a class named "007" is the class 7), 118 (the Movebank window keeps its list of studies until the sign-in changes), 120 (NAIP's 100,000 images and the 400 years of Summarize Weather Station Data are not in the help;  the limits in the engines that are not Online Data or summary tools were not searched) and 123 (a number that other software left empty in a user's own shapefile is read as 0, as ArcGIS shows it).

Not done, for his word or for ArcGIS Pro:  37 and 88 (GBIF's and Movebank's field descriptions beside the providers' pages, and a row of live output of each tool), 73 (a run of each of the other tools in Pro), 80, 95 (above) and 128 (the other RAVG bundles that the catalog marks nonstandard).

## Jeff's answers of 27 December 2026, and three questions put to providers

Jeff, 27 December 2026:  "#52: Fix as you recommend  #26: I am good with treating null or empty values as their own group, so let's continue to build that hull.  Keep the warning, though.  #15: Yes, add a warning, with an area percentage saying how much of each zone was out of the raster extent.  Bundle Summary:  Check with MTBS; a 0 might have a legitimate meaning, like no change or mask.  #85: Good catch.  I like writing the span of days."  And:  "If they are truly small, then please make your provider requests to Copernicus, NOAA and The National Map."  One request was made to each, each written down before it was sent, and each was answered at the first try.  That permission is used up:  any further request to a provider is put to him first.

| Entry | What was done |
|---|---|
| 15 | FIXED.  Slope Zonal Statistics as Table and Aspect Zonal Statistics as Table warn when a zone lies partly or wholly beyond the raster's extent, and give the share of each such zone that is beyond it, in percent:  of its area (polygons), length (polylines), points or cells (a zone raster).  Up to 8 zones are named, those with the largest shares;  a share under 0.05 percent is not said;  the zones wholly beyond the raster are counted.  In a geographic layer a polygon's area is weighted by the cosine of its latitude.  The output tables are as they were, and nothing in the new code can stop a run.  `aspect_tools.py` (`outside_shares`, `outside_words`, `_zone_measures`, `_inside_fraction`, `_points_outside`, `_zone_raster_outside`), `topographic_tools.py`;  new suite `claude_tests/zonal_outside_test.py` (21 checks).  These two are the add-in's zonal statistics tools and share the code.  NOT DONE:  the Land Facet and Corridor tools were not read for this, as entry 15 says.  FOUND on the way:  `claude_tests/csv_tables_test.py` had one stale check since commit 7109929 (it looked only at the outermost wrapper of each table tool's `execute`, and the toolbox now wraps every tool once more);  nothing in the tools was wrong, and the check now looks through the wrappers (102 pass). |
| 26 | ANSWERED:  Concave Hull keeps building the hull of the points whose group value is null or empty, as a group of their own, and keeps its warning.  No change. |
| 52 | FIXED.  Summarize Weather Station Data reads the `Prcp_How` column of a table of days.  A day whose 24-hour total has more than 12 hours in the day before is left out of the month's total and out of the counts of days (it counts as 0.0, not as missing), as in the months of Weather Station Data, and the run says once how many such days at how many stations.  A summary of single days gives the day as the table holds it;  a table without the column is summed as it stands.  The limit is one constant, `weather_stations.SEAM_MOST_SHARED`, read by both tools.  My own choice, for him to overrule:  the day is left out of the counts of days too. |
| 58 | FIXED.  The one request to Copernicus (27 December 2026) was for ERA5-Land, not for ERA5 as the question above says:  with the tool's one added cell, a rectangle of ERA5 that ends at 180 has the form already seen on 25 December, and ERA5-Land across the meridian had not been seen.  One hour of 2 m temperature, area north -16.5, west 179.5, south -17.0, east -179.8:  accepted with west greater than east, and answered with ONE file of 8 longitudes that run on past 180 (179.5 to 180.2) and 6 latitudes.  So a study area that reaches into the last half cell before the meridian from the west now gets the cells centered on the meridian by itself, and the run says so in a message (no longer a warning with a rectangle to type).  The monthly means were not tried. |
| 85 | FIXED.  The date of access in PRISM's citation is the day each grid of the file was downloaded:  the day of the run for a grid fetched in it, and the date of the kept file for a grid an earlier run fetched (the tool already reads that date as the day the grid was fetched, for its checks of reissued grids).  One day when all are of one day, otherwise the first and the last ("accessed 3 Dec 2026 to 27 Dec 2026"), in the messages, the file's `citation` attribute and the metadata, with a sentence that says why.  A kept grid holds no other record of its download day, so a program that copies or restores the folder and changes the files' dates changes what the citation says.  CHECKED, no change:  Weather Station Data also keeps files between runs, and asks NOAA whether each kept file is still its current copy, so its "accessed" day is the day of that check;  ERA5, NAIP and the burn severity tools keep nothing between runs. |

**The reviewers' findings that the other two requests settled.**

- Weather Station Data, B-F12 (the snowfall of December 2010 at Walnut Canyon, USC00029156):  NO FAULT.  NOAA's own Global Summary of the Month file for the station (one request, 27 December 2026) gives SNOW = 246 mm for 2010-12, the value the tool gives.  The daily values alone add to 132 mm, and NOAA's month includes the multiday total of 114 mm.  Not compared:  NOAA's count of missing days for the month.
- NAIP Imagery, B-F07 (the second source may hold imagery that is not NAIP):  CONFIRMED and FIXED.  The National Map's catalog (one request, 27 December 2026) was asked for the four-band images whose names do not begin with m.  It sent 50, its limit for one answer, and said there were more:  all of Alaska, 2020, named `Alaska_state_...`, with no cell size.  The list was ordered from the newest year down, so there was none newer than 2020;  what lies beyond the 50 was not seen.  The tool now reads the names of the images of the year it takes and warns, naming them, where one is not a NAIP image by its name;  where the catalog gives no cell size for that year it asks for cells of 0.6 m and says so.  The raster is still written (my choice, for him to overrule:  a warning, not a refusal).

**The bundle's summary and cells of dNBR 0 (FIXED at Jeff's word, below;  first what was found).**  MTBS's page of product descriptions (read 27 December 2026) does not say what a 0 means in the dNBR raster, and gives no "no data" value for it.  Measured, read only, on the 13 MTBS fires of the bundle in `Pro_Test_Project`:  10 of the 13 dNBR files declare 0 as "no data" and 3 declare -32768.  Inside the 13 perimeters 772 cells hold 0.  They are about as many as the cells of -1 or of +1 in each fire, they lie in patches of 1 to 3 cells, none of them joins the fill of 0 around the image, and at those cells MTBS's own class raster (dnbr6) holds class 1 (unburned to low) at 759, class 6 (the mask) at 4 and 0 at 9, and the RdNBR raster holds values.  So inside a perimeter a 0 is a measured value (no change), and the file's declaration is true only of the fill around the image.  The loader goes by the declaration, so the loaded raster shows those cells as NoData and the summary leaves them out (Schultz 2010:  140 of 62,727 cells, mean 299.218 against 298.550).  MTBS was not written to:  a question to MTBS is Jeff's to send.

Jeff, 27 December 2026, to the question whether the tool should count a dNBR of 0 as a value where MTBS's class raster holds a burn class:  "Yes".  FIXED:  Load Burn Severity Bundle keeps a cell of 0 of an MTBS dNBR raster as a value where the class raster of the same fire (dnbr6), on the same cells, holds a class that is not its mask (classes 1 to 5).  Every other cell of 0 is NoData as before.  The copy declares -32768 as its "no data" value in place of 0, the summary counts the kept cells, and the run says how many cells in which rasters.  The cells are told from the bundle's own values, before any other fill value is rewritten.  `burn_severity_bundle.py` (`measured_zeros`, `keep_measured_zeros`, `zeros_kept_words`, `ZERO_PARTNER`);  suite 164 pass.  Run on the real bundle, read only, into a scratch folder:  743 cells kept in 10 rasters;  Schultz 2010 now 62,725 cells with a mean of 298.559;  the bundle folder was as before.  NOT DONE, and said in the help:  a 0 outside the fire cannot be told from the fill and stays NoData;  the dNBR rasters of RAVG and BAER are left as their files declare.  MEASURED for BAER (8 fires on disk, read only):  the same pattern (inside the perimeter 0 is as common as -1 or +1, in patches of 1 to 3 cells, and the file declares 0), but BAER's class raster (sbs) is on another grid in the 5 fires that have one, so this rule cannot be used there as it is.  No RAVG dNBR was found by the search of his folders.  A choice for Jeff:  whether BAER's and RAVG's dNBR should get a rule of their own.

The zonal warning's words (Jeff, 27 December 2026:  "if there are more than 8 then the report should state that and clarify that these are only the 8 largest"):  FIXED.  With more than 8 zones the warning now says, before the list:  "Only the 8 zones with the largest shares are listed here, of the N:  the other M have smaller shares."  `aspect_tools.outside_words`;  suite 22 pass;  both help pages.

**What Jeff looked at in ArcGIS Pro (27 December 2026, "I have checked all of these"):**  PRISM and ERA5 Climate Data rerun under the same output name with the earlier layers still in the map;  the ERA5 window's retry messages and Cancel during a wait, and a rectangle typed past 180;  the fire windows' address in the Geoprocessing History and the note when a study area is no longer in the map.  Still for his look:  the GBIF window, the iNaturalist window (with its "more" buttons, entry 95), the Movebank window (with its words for the area), and in the dialogs the warning of a wide rectangle, Weather Station Data refusing a layer with no coordinate system, the NAIP dialog's years, the dates, defaults and clock box of Summarize ERA5 Data, and a statistics box left checked and then hidden.

## Jeff's answers of 27 December 2026, the second round

I put eight decisions to him.  Jeff, 27 December 2026:  "Regarding #3, would telling the portal it came from this ArcGIS Add-in change how it works?  If not, then we should follow the spirit of the provider's request by making that change.  If telling it that would make the request fail, then we should keep the tool the way it is.  Othewise, yes to all the other decisions."  He also wrote what he had seen in ArcGIS Pro that day, with pictures.  Build 1.127.126.15 (installed, not committed when this was written).

| Decision | What was done |
|---|---|
| 1.  The Online Data windows replace existing outputs without asking | FIXED.  `OnlineData/OnlineReplace.cs` (new):  before its run a window asks ArcGIS which of the run's outputs exist, names them, says that ArcGIS removes them when the run starts and that a run which fails or is cancelled leaves nothing in their place, and asks "Replace it?" (No is the default;  No starts nothing).  Called by Weather Station Data (both outputs), GBIF Species Occurrences (after the count, and before a download is loaded), iNaturalist Observations, Movebank Animal Tracks (both outputs) and the three fire windows (the perimeters).  The windows' Browse dialogs no longer ask a second time (`OnlineBrowse`, `ask`);  the Remap Table window's Browse asks as before.  NOT covered:  the rasters of a fire, which the tool names itself (fire name, year and fire ID), are replaced by a later run for the same fire without a question, as the page says.  The ERA5 window had its own question already.  Harness `Era5WindowTest` 185 pass (the outputs that exist, by name in a geodatabase and by file in a folder;  the words;  a folder table typed without its extension).  The question itself, in Pro, is for Jeff's look. |
| 2.  The Movebank user name in the metadata | FIXED.  The summary says "read with a Movebank account".  The README that the tool writes for a study goes whole into the metadata's Description, so the README no longer names the account either ("with the Movebank account of the person who ran the tool";  "The account that fetched the study accepted ...").  A README of a study written before this day can still be in a download folder:  its two sentences are read without the name when it goes into metadata (`movebank_account.without_account`);  the file itself is not changed.  The run's messages still name the account (they are the user's own).  Suite 197 pass (the name in no file and no metadata of a study;  an older README beside files on disk);  sidecar and page. |
| 3.  The bundle request's Referer | CHANGED, and TRIED BY JEFF the same day (see below the table):  the portal took it.  What follows was written before he tried it.  `burn_severity.request_bundles` sends no Referer.  The request already says what it is:  its User-Agent names the add-in, and its origin is 'External' as the team asked on 2 December.  Whether the portal takes a request without the Referer can be learned only from one real request, which sends an e-mail and is Jeff's to make (one fire, from a fire window, with his address).  IF THE PORTAL REFUSES IT, the header goes back (`"Referer": PORTAL + "viewer/"`), by his word.  THIS IS TO BE TRIED BEFORE THE RELEASE.  Suite 168 pass (the stand-in sees no Referer and the tool's own User-Agent). |
| 4.  iNaturalist's limit | FIXED.  1,900,000 observations (9,500 requests of 200), which leaves the rest of a day's 10,000 for the counts and lists.  Engine `MAX_OBSERVATIONS`, window `MaxObservations` (the harness holds them to one number), the refusal's words, sidecar, page.  Entry 7's line of 26 December, which says 2,000,000, tells of that day.  Suite 183 pass. |
| 5a.  Summarize PRISM Data:  variables from the two of PRISM's datasets | FIXED.  `_Catalog.mixed_across`:  each variable whole, but some from the All networks grids and others from the Long-term networks grids, gives a warning that says which variable is from which.  Only what the folders say is known;  a run that asks for the variables of one dataset gets no warning.  Suite 440 pass;  sidecar and page. |
| 5b.  Summarize PRISM Data:  from a script, the average across the years is dropped with the whole span | HELD, and said to Jeff.  The dialog hides that box when the summary is the whole span, and his decision of 19 December is that a run says nothing of a hidden box.  A run cannot tell a script that asked for both from a dialog whose box was left checked and then hidden, so a warning would speak in the dialog's case too.  Nothing was changed.  His to say if he wants the warning all the same. |
| 5c.  GBIF and iNaturalist:  one of several names with nothing | FIXED (entry 90).  After the run's count, a run of 2 to 50 names that found something asks one count for each name alone, every other choice as it is, and warns of the names that have none.  One name, or a run that found nothing, asks nothing more.  With more than 50 names the check is not made, and the run says so.  A count that fails ends the check with a message, not the run.  `gbif_occurrences.names_without`, `none_of_words`;  suites 226 and 183 pass (the stand-ins only;  nothing was asked of GBIF or iNaturalist);  sidecars and pages. |
| 6.  Acres of 9,999 and 999,999 | ANSWERED:  left as the catalogs give them.  No change. |
| 7.  dNBR of 0 in BAER and RAVG bundles | ANSWERED:  left as the files declare.  No change. |
| 8.  The monthly check fetches one station file | DONE (entry 89).  `station_requests` in `DevScripts/check_online_sources.py`:  ONE request, the hourly file of this year of USW00003103;  it must come whole, hold the columns the tool reads, and the reports with a speed, no direction and no code must still say VRB in their text (95 in 100 or more).  Tried against the kept file of 2026 with nothing asked of NOAA:  422 of 423 such reports say VRB, the code V is on 152 reports, the last of 2026-03-26;  a file cut short by 100 bytes fails the first check.  NOT RUN against NOAA. |

**A fault found from what Jeff saw:  the ERA5 window's typed rectangle.**  He typed longitude -100 to 100, latitude 10 to 60, and tab 3 said "3 by 3 cells ... 2 KB".  The window passed the four numbers alone (`Era5Actions.RunToolAsync`, since the window was made).  3 by 3 cells is what the tool gives for a rectangle 200 units wide at 0, 0:  the numbers were, by that reading, taken in the units of his map's projected coordinate system.  NOT SEEN DIRECTLY, and not reproduced outside Pro:  there bare numbers are read as degrees, also with the session's output coordinate system set to Web Mercator (803 by 203 cells), which is why no suite saw it.  FIXED:  the window sends the numbers and then WGS 84 (`Era5Actions.BoxArgument`).  Through ArcGIS itself that text gives 803 by 203 cells, and 83 by 43 for 170 to 190 (dialog suite 108 pass;  harness 185).  So his check of the same day, "a rectangle typed past 180", could not have shown the right cells in a projected map.  For his look in Pro:  -100 to 100 by 10 to 60 (expect 803 by 203 cells), and 170 to 190 by 50 to 60 (expect 83 by 43 and the note on the 180th meridian).  Only the ERA5 window has a typed rectangle.  The lesson for every window:  a rectangle goes to a tool WITH its coordinate system.

**From his pictures, the smaller things.**  GBIF:  a search for an older name lists the older names, and only the Rank column, cut short by its width, said what they were.  The note under the list now says it as soon as they are listed (`GbifPanel.OlderNamesNote`).  iNaturalist:  the heading "Or a place on iNaturalist" read as either-or, and the two are used together:  it is now "Place on iNaturalist (with or without a study area)".  Two figures of the page show the old heading.  His run report of 4,567 observations was read and is right.  "Zoom To Layer" greyed out after that run:  every command of that menu is greyed out in his picture;  nothing in the Online Data windows sets a state of Pro;  the cause is not known.

**What Jeff then saw in ArcGIS Pro (27 December 2026, build 1.127.126.15).**  The bundle request without a Referer:  he asked from the MTBS window for the bundles of seven fires;  the report says the request "was sent to the Burn Severity Portal at 12:30:39, and the portal accepted it", and the portal's e-mail brought one zip file, which holds a folder for each of the seven fires (86 entries;  read by name only).  So the header stays out, and decision 3 is closed.  The ERA5 window's typed rectangle:  -100 to 100 by 10 to 60 gave "803 by 203 cells (-100.375 to 100.375 degrees of longitude, 9.625 to 60.375 of latitude)" and a file of 19.9 MB;  170 to 190 by 10 to 60 gave the note on the 180th meridian and "83 by 203 cells (169.625 to 190.375 degrees of longitude ...)".  Both are right.

**The fire windows keep the address of the last request (Jeff, 27 December 2026:  "For the tools that ask for an email address, like the Fire Severity ones, let's save the last used email address and auto-load it into the tool.").**  Build 1.127.128.17.  This changes his decision of 25 December only in part:  the address is still never printed and never in an output, its metadata or the history;  it is now kept for the user on the computer.  `BurnSeverity/BurnSettings.cs` (new):  `%LOCALAPPDATA%\JennessEnterprises\WildlifeTools\burn_window.json`, one file for the three windows, written when a run that asks for bundles starts, removed when the user empties the box.  What the file holds is taken only if it could have been typed as an address.  Until now an address in the box WAS the request, so a filled-in address alone would have asked the portal for bundles at every run.  The window therefore has a box, "Ask the portal for the data bundles of the checked fires", unchecked each time the window opens;  typing an address checks it (the old way of working is unchanged), an emptied box unchecks it.  The geoprocessing dialog is unchanged and remembers nothing:  there the address is the request, and ArcGIS shows it as dots.  Only the fire tools ask for an address (the other windows sign in to an account).  A panel built alone reads and writes no settings (`UseKeptAddress` is called by the window), and the harness works in a settings folder of its own (`BurnSettings.FolderOverride`), so that no test reads or shows a real address.  Harness `BurnPanelRender --offline`:  22 new checks pass.  Sidecars of the three tools and the three pages say it.  NOT yet seen in Pro.

**Still open with him (he had not answered when this was written):**  the list "everything else:  I recommend closing" (entries 2, 19, 27, 68, 81, 102;  left as it is 109, 118, 120, 123;  not done 37, 88, 73, 80, 128), and my two release-time items (the sweep of entry 92;  release notes of every change to what a released tool writes).  None of these is marked closed here.  The one independent read waits a few days, at his word, for the release of early January.
