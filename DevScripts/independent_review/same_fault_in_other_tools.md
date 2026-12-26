# Faults that may be repeated in other tools

Jeff asked for this list on 25 December 2026, when the fixes from the independent reviews of the ten online data tools began:  "When making fixes, keep track of faults where we might have made the same error in other tools."

Each entry is one KIND of fault.  It says where the fault was found and fixed, and where the same pattern is, or may be, in other tools.  "Not checked" means only that the pattern was seen by a search of the code; nobody has yet shown that it is a fault there.  Line numbers are those of commit 0b226e1 and will drift.

Status words:  FIXED (fixed and tested), BY DESIGN (looked at, and it is meant to be so), NOT CHECKED, OPEN (known fault, not fixed yet).


## 1. Copy Raster obeys the project's geoprocessing environments

A project's Extent, Cell Size, Snap Raster, Output Coordinate System or Mask clips, resamples or reprojects the copy, and a lossy Compression changes the values, while the attribute table, the statistics and the messages were made beforehand and describe the original cells.

- FIXED:  `burn_severity.copy_raster_in` (MTBS, RAVG, BAER and Load Burn Severity Bundle).  The call now runs inside `arcpy.EnvManager(extent=None, cellSize=None, snapRaster=None, outputCoordinateSystem=None, mask=None, compression="LZ77")`.
- BY DESIGN:  `hillshade.py` 273, 1284, 1736.  The Hillshade tools honor these environments through Copy Raster, and their help says so.
- NOT CHECKED:  `naip_imagery.py` 1749 (an online tool; look at it when NAIP is fixed).
- NOT CHECKED:  `aspect_tools.py` 1896; `kernel_density.py` 471, 1086; `lsri.py` 699; `mahalanobis.py` 503, 813, 3727, 4229; `topographic_tools.py` 194; `tpi_tools.py` 986.  For each one the questions are:  does the help name the environments the tool honors, and is anything that describes the cells (an attribute table, statistics, a summary table, a message) made BEFORE the copy?
- A gap in the suites:  none of them ran with an environment set, so none could see this.  The two burn severity suites now do.  A raster-writing tool's suite should have one run with an Extent, a Cell Size and an Output Coordinate System set.


## 2. A failed run destroys the output of an earlier run

Two forms.  (a) Our own code writes its working file at the final path and removes it when the run fails.  (b) ArcGIS deletes an existing output dataset before `execute` starts, whenever overwriting is allowed, so a run that then fails or is refused leaves nothing.

- FIXED, form (a):  `burn_severity._run`, rasters into a folder.  A raster is now cut in a folder of the run's own inside the scratch folder and replaces the earlier file in one step, only when it is whole (`put_in_folder`).
- FIXED, form (a):  `burn_severity_bundle._run` deleted the earlier raster before it had read the bundle's file.  The earlier raster is now replaced only when the new copy is ready.
- FIXED, form (b), for an output FILE:  PRISM Climate Data and ERA5 Climate Data.  Jeff, 25 December 2026:  "I prefer that it writes beside the old filename and swaps only on success."  The file to write is now an INPUT parameter of the tool, so ArcGIS no longer removes it;  the tool writes the new file beside the old one and puts it in place only when it is whole (`prism_climate.put_in_place`), a failed, refused or cancelled run leaves the earlier file and its side files as they were, and a new derived output, first of the outputs, names the file written.  Because ArcGIS no longer applies its own "allow tools to overwrite" setting to an input, the tool applies it itself (`may_replace`).  A model built on the released PRISM tool must be wired again.
- OPEN, form (b), for an output FEATURE CLASS or TABLE:  judged in `gbif_occurrences`, `inaturalist_observations` and `era5_summary`.  Every online data window allows overwriting (`OnlineToolRunner.cs` 83), so the same holds for all of them, and for every other tool of the toolbox run with overwriting allowed.  Not yet put to Jeff as a question of its own.
- SAID IN THE HELP (25 December 2026), form (b):  GBIF Species Occurrences and iNaturalist Observations (the output parameter and the page's section on the geoprocessing tool), Summarize PRISM Data and Summarize ERA5 Data (the output table).  iNaturalist's page said it only of a cancelled run.  NOT CHECKED:  the help of the other tools that write a feature class or a table.
- SAID IN THE HELP (25 December 2026), form (b):  Movebank Animal Tracks (both output parameters, and the page's step on Cancel).  The reviewers' run:  after a run that was refused for an unknown animal, both outputs of an earlier run were gone.
- FIXED, form (a):  `prism_climate` and `era5_climate` (the working files are in a folder of the run's own, and the swap above).
- NOT CHECKED, form (a):  the other engines that write files of repeating names into a user's folder:  `naip_imagery`, `movebank_tracks`, `weather_stations`.
- A rule to keep straight:  "a cancelled or failed run removes its output" means what THIS run wrote.  It never means a dataset that was there before the run began.


## 3. A file that another program has open stops the run

A bare `os.remove`, `os.replace` or Delete on a file in the user's folder raises PermissionError when ArcGIS Pro has the file in a map, and the run ends with a bare Python error.

- FIXED:  `burn_severity._run`.  The run now goes on, leaves the earlier raster as it was, names it in a warning and still names it in the perimeters.
- NOT CHECKED:  Load Burn Severity Bundle into a folder when the earlier raster is open (the Delete inside `copy_raster_in`).
- FIXED:  PRISM Climate Data and ERA5 Climate Data (`prism_climate.in_use`, `layers_showing`, `remove_layers`, `put_in_place`, `next_free_name`).  The layers that the tool itself adds for its netCDF file keep the file open, so a second run under the same name could never replace it (ERROR 000601 before the fix).  A file that is in use with no layer of it found stops the run at the start, before anything is asked of the provider.  With layers found, the run goes on, removes them just before the swap and adds the new ones.  If the file still cannot be replaced, the finished file is kept beside it as `NAME_2.nc` and the run says so.  NOT SEEN IN PRO:  whether removing a layer from a map frees the file at once (Jeff's trial after the build;  the switch is `prism_climate.RELEASE_LAYERS`).
- NOT CHECKED:  `naip_imagery`, `movebank_tracks`, `weather_stations`;  and every tool that adds a layer of a FILE it wrote and may be run again under the same name.


## 4. Text cut to its field's length without a word

- FIXED:  the `comment` field of the burn severity perimeters, 255 characters, now 2,000, in both engines.  Measured on the whole catalog on 25 December 2026:  the longest comment is 1,899 characters (RAVG), and 1,006 of 1,789 RAVG comments were longer than 255.  Any text that is still longer than its field is cut as before, and the run now says so (`burn_severity.cut_note`).
- FIXED (entry 92):  `gbif_occurrences.py`, `inaturalist_observations.py` and `movebank_tracks.py`.  Each cuts by UTF-16 units and says how many values it cut.
- NOT CHECKED:  `locoh.py` 688.  The questions:  can a real value be longer than the field, and does the run say when it cuts?
- NOT CHECKED:  the `raster` path field of the bundle's summary table (255 characters).


## 5. A source lists one record more than once, and it is written more than once

- FIXED:  `burn_severity._run`.  The fire catalog lists some assessments two or three times, in rows that differ only in the comment (RAVG:  3 repeated rows in 2 assessments; BAER:  1; MTBS:  none, on 25 December 2026).  One row of each is kept, the catalog's first, as the window's list already did, and the run says how many were left out.
- OPEN:  `movebank_tracks.py` 801 to 807 (critical):  a data file listed twice is loaded twice.
- NOT CHECKED:  records that come in pages from a service whose results can shift between pages (`gbif_occurrences`, `inaturalist_observations`, `weather_stations`).  Is each record kept once, by its identifier?


## 6. A file taken as "already here" because its size is the same

- FIXED:  `burn_severity_bundle.unpack` (zip:  the size and the zip's checksum must both agree) and `untar` (a file unpacked before the archive was last written is unpacked again).  Two bundles saved under one file name are also kept apart now, each in a folder of its own.
- NOT CHECKED:  `movebank_tracks.py` 288 (`download_file`) keeps a file whose size equals the size the repository lists.
- Searched on 25 December 2026:  no other engine in `Toolboxes` compares sizes in this way.


## 7. A window's note about a limit, tested after a filter has shortened the list

- FIXED (waits for a build):  `BurnPanel.SearchNote`.  The catalog search stops at 2,000 fires, oldest first; the note was tested after a polygon study area had chosen among them, so with a polygon layer it was never shown.
- Searched on 25 December 2026:  no other window under `OnlineData` has a note of this kind.  NOT CHECKED:  the limits that the GBIF, iNaturalist and Movebank engines apply themselves.


## 8. Two outputs that are the same dataset

- FIXED:  Weather Station Data.  Given one name for the station feature class and the table, the table replaced the stations and the run still said it wrote both; in a folder, `Weather.dbf` beside `Weather.shp` left no shapefile.  The test is shared now:  `mahalanobis.same_dataset(a, b)` and `mahalanobis.same_dataset_words(a, what_a, b, what_b)` (one name in one geodatabase, also inside a feature dataset; in a folder the same name as `.shp`, as `.dbf` or with no extension).  It is asked in `updateMessages` and again at the start of the run.
- OPEN:  Summarize Weather Station Data compares the two paths letter for letter (`weather_station_summary._same_path`, line 3435), so `NAME` beside `NAME.dbf` in a folder passes.
- NOT CHECKED, every other tool with two or more output datasets (listed from the toolbox on 25 December 2026):  LoCoH Standard, Adaptive and Fixed Sphere (isopleths, hulls); Kernel Density Contours (polylines, polygons); Surface Area Ratio; Topographic Wetness Index; Simple TPI; LSRI on a DEM (raster, contours); Bottleneck Analysis; Adaptive Voronoi Polygons; Centerline and Width; Longest Line (Fetch); Radiating Lines; Classification Accuracy (three tables); Estimated Shortest Path; Plot Designer; Movebank Animal Tracks (points, polylines); Load Burn Severity Bundle (perimeters, summary); NAIP Imagery (raster, NDVI, NDWI).


## 9. A kept file used without a word when the provider cannot be asked whether it is current

- FIXED:  Weather Station Data (`ensure_file`).  When NOAA refused the question or could not be reached, the kept copy was used and the run said nothing, so the messages, the access date of the citation and the note on how current the data are all read as if the files were NOAA's of that day.  The run now warns, with the number of files, what the server said and the days of the kept copies (`unchecked_note`), in the messages and in the metadata.
- FIXED:  PRISM Climate Data (`Service.folder_dates`, `listing_dates`).  Annual and long-term grids were never fetched again, though the message said to run the tool again for a newer version.  A kept grid of those kinds is now compared with the day PRISM's own folder listing gives for it (one page for each variable and year in doubt), and the run warns when the listing could not be read.  In the same fix:  `release_dates` gave an empty answer for "PRISM did not answer" as well as for "nothing was released", and now tells the two apart.
- NOT CHECKED:  the other engines that keep downloads for later runs:  `era5_climate.py` 1688, `naip_imagery.py` 2011, `movebank_tracks.py` 288.  The question for each:  when the kept copy cannot be checked against the provider's, does the run say so?


## 10. Names that the user typed, compared letter for letter with a provider's list

- FIXED:  Weather Station Data.  Station IDs were put in capitals and then compared with NOAA's IDs as NOAA spells them; NOAA spells 1,679 daily IDs and 96 hourly ones with small letters, so those stations were used and still warned of as "in neither of NOAA's station lists".  `ids_in_catalog` compares without regard to case and names each ID in NOAA's spelling.
- FIXED:  Movebank Animal Tracks (`animals_asked`).  The animals asked for were split at every semicolon, trimmed, and then compared exactly with the file's identifiers, so an identifier that holds a semicolon, or has a space at an end, could not be asked for (the reviewers' made-up names:  "Wolf 7; F", "Bella ", " F12 " and a name in quotation marks);  a space at the end also parted the animal from its reference data.  Names are now compared trimmed on both sides, the longest run of pieces that is an identifier is taken first, and a name in quotation marks is tried without them.  How common such identifiers are is not known.
- Searched on 25 December 2026:  no other Online Data engine puts typed names in capitals before comparing them.  NOT CHECKED:  names compared in other ways (a GBIF dataset key, an iNaturalist place or project name, a Movebank study name).


## 11. A provider's inventory that is older than its files

- FIXED:  Weather Station Data (`Station.has_data`).  For dates after the end of NOAA's hourly inventory, only a record that reported in the inventory's LAST month was taken to go on, so a record whose reports reach the inventory late was dropped though NOAA's files held its data.  A record that reported in one of the inventory's last 12 months is now asked for, and the file says whether it goes on (`STILL_REPORTING_MONTHS`; THE NUMBER IS JEFF'S TO CHOOSE).
- NOT CHECKED:  how the other tools decide the newest date a provider has:  `prism_climate` (the newest month, and the provisional months), `era5_climate` (the newest day of ERA5 and of ERA5-Land), `naip_imagery` (the years of a state).  The question for each:  is the newest date read from a list that can be older than the data?


## 12. A choice fitted over days that lie outside the record

- FIXED:  Weather Station Data (`choose_end_hour`).  The hour at which built precipitation days end was chosen over every day asked for, also days past the end of the record, which have fewer hours; with dates that passed the record's end the choice moved by an hour and each day's rain was written a day late.  The choice is now made over the days the record covers whole.
- NOT CHECKED:  no other tool is known to fit a choice in this way.  To look at when each is fixed:  a mean, a threshold or a best fit taken over a span that reaches past the data.


## 13. An hour's precipitation taken from the last report of the clock hour

- FIXED:  Weather Station Data (`HourStore.add_file`, `routine_minute`).  NOAA's files hold airport reports filed a few minutes AFTER the routine report, in the same clock hour, which carry the running total of the NEXT hour (Sheridan, Wyoming, 8 July 2026:  23:53 UTC 4.6 mm, 23:55 UTC 0.3 mm).  The last report of the clock hour replaced the hour's total with the start of the next one.  An airport report after the station's usual routine minute is now counted in the next hour.  Measured on 7 airports against GHCN-Daily:  the summed differences fell by 25 to 48 percent, at every station.
- Searched on 25 December 2026:  no other engine reads NOAA's hourly reports (`era5_climate.HourStore` is a class of its own, for ERA5's hours).  Summarize Weather Station Data reads the tables this tool writes, so a table written BEFORE the fix keeps the earlier hourly values until the tool is run again.


## 14. Two columns planned under one name, and the wrong one renamed without a word

- FIXED:  Summarize ERA5 Data (`era5_summary.write_table`).  A file that holds `t2m` and also `t2m_max` and `t2m_min` plans two columns named `t2m_max` when the highest cell is asked for.  Named in the order planned, the statistic took the name and the variable became `t2m_max_1`, so the column `t2m_max` was not the day's highest temperature.  The table's own columns and the variables' own now take their names first, the statistic's column takes the other (`t2m_max_1`), and the run warns which column holds which.
- SETTLED (Jeff, 25 December 2026:  "Yes, for dBASE.  Otherwise you can make it long enough to be clear."):  a dBASE table keeps `t2m_max_1`;  in a geodatabase table the statistic's column, on a collision only, is named in the dialog's words (`t2m_highest_cell`, `t2m_lowest_cell`, `t2m_sd_of_cells`;  `LONG_KEYS`).  Names without a collision do not change.
- NOT CHECKED:  the same naming loop in `prism_summary.write_table` (from which this one was made), and the columns of Summarize Weather Station Data (an element beside a statistic of another element).  The question for each:  can a statistic's name equal a variable's name, and which of the two is renamed?


## 15. A feature that lies partly outside the data, summarized from the part inside without a word

- FIXED ALSO:  Summarize PRISM Data on 25 December 2026 (`prism_summary.reaches_beyond`, and `CatalogSource.covered` for grids cut to a smaller area; only a feature PARTLY outside is warned of).
- FIXED:  Summarize ERA5 Data (`reaches_beyond`, `beyond_words`).  A polygon or a polyline that reaches beyond the file's cells was summarized from the cells it has inside the file, and nothing said so.  The run now warns and names the features.
- NOT CHECKED:  Summarize PRISM Data (a polygon that reaches beyond the file's rectangle, or beyond the conterminous United States); the zonal tools that read a raster under polygons or polylines (Slope and Aspect Zonal Statistics, Topography along Lines, Extract Slope to Points, the Land Facet and Corridor tools that summarize under polygons).


## 16. A cell with a value in some time steps of a period and none in others

- FIXED (the silence):  Summarize ERA5 Data (`gap_words`).  Such a cell is left out of the whole period, so a month with one empty day was written as empty, or a polygon's mean was of fewer cells, while `N_Steps` counted every day and no message said anything.  The run now warns, with the variable and the periods, and says when no cell is left.  The numbers are unchanged.
- SETTLED (Jeff, 25 December 2026):  the tool goes by what ERA5 gives.  A time step in which no cell has a value is in the file and is counted in N_Steps;  it is not a time step that the period lacks, so "Keep periods that lack some of their time steps" does not reach it.  The field's definition, the warning and the help page say so.  No number changed.
- NOT CHECKED:  Summarize PRISM Data (the same accumulators); Summarize Weather Station Data counts days with a value for each station and is not of this kind.


## 17. A name that the provider treats as a synonym, searched for under its own key without a word

- FIXED:  GBIF Species Occurrences (`resolve_taxa`, `synonym_words`).  Felis concolor wrote 0 points where Puma concolor wrote 9.  SETTLED (Jeff, 25 December 2026:  "a search for a species with synonyms should get all instances of the species"):  a name or a key that GBIF treats as a synonym is searched under GBIF's ACCEPTED key, the run says so, and after the fetch it counts the records that are filed under older names (`filed_under_older_name`, `older_words`), in the messages and in the metadata.  This changes which records a released tool returns.
- NOT CHECKED:  `inaturalist_observations.resolve_taxa` (a taxon that iNaturalist has made inactive or merged into another).


## 18. Several names between commas, of which the provider reads the first

- FIXED:  GBIF Species Occurrences (`names_after_commas`).  Given "Puma concolor, Antilocapra americana", GBIF reads the first name and calls it an exact match; the second species was dropped.  SETTLED (Jeff, 25 December 2026):  the run STOPS and says to separate names with semicolons (`comma_words`);  a comma inside an authorship ("Linnaeus, 1771") does not stop it.
- NOT CHECKED:  `inaturalist_observations.resolve_taxa` (its help has the same sentence, "semicolons, not commas"); lists of IDs or names in the other tools (Movebank study and animal names, NAIP states and years, the sources to leave out in GBIF).


## 19. A kept file named after the output, replaced by the file of another run

- FIXED:  GBIF Species Occurrences (`kept_zip_path`).  GBIF's zip is kept as `Data_Downloads\<output name>.zip`; two outputs of one name in two geodatabases shared it, and the second download replaced the first one's file without a word.  A file there is now replaced only when it is the file of the same download; another file stays, and the new one is named `<name>_<key>.zip`.
- FIXED EARLIER (entry 6):  two burn severity bundles saved under one file name.
- FIXED:  Movebank Animal Tracks (`folder_ident`, `downloads_folder`).  The folder of a dataset's original files was named for the output alone, so a second dataset under the same output name shared the first one's folder and README, and loading from that folder read both as one dataset.  The folder is now named for the output AND the dataset (the last part of the DOI without its period, or the study ID).  Loading from a folder warns and names the studies when its files come from more than one.
- NOT CHECKED:  the other files a tool keeps under a name it derives:  `naip_imagery.py` (kept tiles), `movebank_tracks.py` (kept files of a study), the iNaturalist spool file, the layer files (`.lyrx`) written beside outputs of the same name in different geodatabases (`lyrx_dir_for`).


## 20. arcpy's `union` refuses two polygons that were densified and then projected

- FIXED:  `gbif_occurrences.study_area_polygons` (`_rebuilt`, and `_union` now tries again with polygons made anew from their vertices; a merge that still fails leaves the polygons unmerged and never stops the tool).  Two 500 m buffer circles in Web Mercator (true curves) raised `ValueError: <geoprocessing describe geometry object ...>` and the tool stopped with an "unexpected error".  The same function serves iNaturalist Observations and the three burn severity tools, so they are fixed with it.
- KNOWN:  `voronoi_tools._g_union` meets the same error for another cause (a coordinate system with no authority code) and goes around it through WKB.
- NOT CHECKED:  the other unions of polygons that were projected first:  `patch_analysis.py` 907, `crop_plots.py` 621, `land_facet_termini.py` 279, `locoh.py` 496 and 503, `burn_severity_bundle.py` 694, `bottleneck_analysis.py` 480; and how the Weather Station Data, Movebank, NAIP, PRISM and ERA5 tools merge the polygons of a study area.


## 21. A provider's list that names one file twice, taken as two files

- FIXED:  Movebank Animal Tracks (`list_files`).  The repository lists the data file of 10.5441/001/1.p1m75qn1 under two entries with one name, size and MD5; every fix was loaded twice (89,522 points of 44,761 events) without a word.  One entry is now kept for each name and size, and the run says which files were listed twice.
- NOT CHECKED:  every other list of files or tiles that a tool takes from a provider and loads or mosaics entry by entry:  NAIP's tiles (`naip_imagery.py`), the burn severity catalog's rows for one fire, PRISM's and ERA5's file lists, the station files of Weather Station Data, GBIF's download (one zip, so not likely).  A list read in pages can also repeat an entry when the provider's order changes between pages:  check the paged readers (GBIF search, iNaturalist, the Movebank study list).


## 22. An identifier compared as the provider writes it, when the provider writes it in more than one way

- FIXED:  Movebank Animal Tracks (`bare_doi`; C# `MovebankClient.BareDoi`, which waits for a build).  15 of 449 records (the newest) write the DOI as https://doi.org/10.5441/...; with only "doi:" removed it never equalled the DOI asked for, so those datasets could not be loaded by DOI or from the window, and their link was doubled.
- RELATED:  entry 10 (names typed by the user compared letter for letter).
- NOT CHECKED:  `gbif_occurrences.py` (a download's DOI and key as GBIF writes them), `inaturalist_observations.py`, the burn severity catalog's fire IDs and map IDs.
- FIXED in the minor pass:  `describe_readme` in `movebank_tracks.py`.  It read only https://doi.org/10.5441/... from a README's citation, and the repository's older READMEs write "doi:10.5441/...":  files loaded from disk were reported with no DOI though their README gives one.  Both forms are read now.  The related publications of a record come as "doi:...", as "url:https://..." and as a bare DOI (`publication_address`).


## 23. One file that does not fit refuses the whole dataset, after the files were fetched

- FIXED:  Movebank Animal Tracks.  A published dataset with one CSV file that is no tracking file was refused whole, while the same folder loaded from disk, where files are chosen by their columns.  The published path now chooses the same way, names the files passed over, and stops only when none is left.
- THE GENERAL FAULT:  two paths to one result (from the provider, from disk) that choose their files by different rules.
- NOT CHECKED:  Load Burn Severity Bundle against the fire tools' own downloads; NAIP and PRISM runs that reuse kept files against runs that fetch them; Weather Station Data's kept station files.


## 24. Files of a kind the tool does not read, left out without a word

- FIXED:  Movebank Animal Tracks.  A dataset's `.csv.zip` files were neither fetched nor named, and a dataset that keeps its fixes zipped ended "The dataset holds no location fixes".  SETTLED (Jeff, 25 December 2026):  the tool fetches them.  One small request for the head of each `.csv.zip` shows its columns;  a zipped file with location columns is fetched and read inside the zip;  the dataset's other files (zipped data without locations, documents, scripts) are named with their sizes and fetched only when the new box asks for them (`fetch_other`);  a fetch of more than 500 MB warns first.
- NOT CHECKED:  Load Burn Severity Bundle (files in a bundle that are not rasters or perimeters), NAIP (image formats other than the expected one), Weather Station Data (station files in a format it does not read), GBIF (a download in a format other than the one the tool asks for, loaded by key).


## 25. Only the first of several files of one kind is read

- FIXED:  Movebank Animal Tracks (`read_references`).  Only the first reference-data file was read, so animals described in the others had no sex and no life stage, without a word.  At least six published datasets have several.
- FIXED, the same with VALUES:  Movebank Animal Tracks (`describe_item`;  C# `MovebankClient.Read`, to be compiled).  Of the related publications of a record only the first was reported and recorded.  In a reviewer's saved catalogue 91 of 449 records name more than one.  All are now in the messages, the metadata and the window.
- NOT CHECKED:  every `[0]` taken from a list of files a provider or a folder gives:  the README of a dataset (`readme_path` takes the first), the burn severity bundle's metadata files, a PRISM zip's rasters, the `.prj` and auxiliary files beside rasters.


## 26. Records with an empty key, gathered into one group as if the empty key were a name

- FIXED:  Movebank Animal Tracks.  Fixes whose row names no animal were joined across all tags into one track line with an empty name (27,280 km in the reviewers' case) and counted as an animal.  They now stay among the points, make no line, are not counted, and are warned of.
- NOT CHECKED:  every tool that groups rows by a field's value:  LoCoH and Kernel Density by animal ID, Summarize Weather Station Data and Summarize PRISM/ERA5 Data by a feature's ID field, Attribute Summary, Crosstab, the track lines of iNaturalist (none), Minimum convex polygons by group.  A Null and an empty text may also be two groups where the user sees one.


## 27. A projected shape of many vertices taken to have short sides

- FIXED IN ALL FIVE:  `prism_climate.study_area_box`, `era5_climate.study_area_box`, `weather_stations.study_area_box`, `gbif_occurrences._to_wgs84` (which also serves iNaturalist and the burn severity tools), `naip_imagery._straightened`.  Each gave a projected shape more vertices along its sides only when it had fewer than 400; a polygon 400 km wide in UTM with 603 vertices and one straight north side lost a strip of cells along that side.  Every projected shape is now given vertices, whatever its count.  One check in each of the five suites, each seen to fail on the engine as committed.
- NOT CHECKED:  the tools that project a study area or zone and do NOT add vertices at all:  `movebank_tracks.py` (none: its data come in degrees), `clip_tools.project_geometry` itself (every caller that projects an extent rectangle or a polygon with long sides:  Clip Data, the summary tools' `read_features`, Slope and Aspect Zonal Stats, TPI's study areas).


## 28. A tidy-up that walks a folder the user gave, and removes what it did not make

- FIXED:  PRISM Climate Data (`_prune`).  With the downloads not kept, every empty folder anywhere under the folder given was removed, the user's own included, while the run said "This run deleted no files".  Only the folders the run itself made are removed now.
- THE RULE (Jeff's, for PRISM, and it holds for folders as for files):  a run never deletes what was in the folder before it began.
- NOT CHECKED:  `era5_climate.py` and `weather_stations.py` (the same keep-or-not choice; how they tidy up), `naip_imagery.py` (kept tiles), Load Burn Severity Bundle (unpacking folders), every `shutil.rmtree` and `os.rmdir` in the toolbox whose path comes from a parameter (a count of them is the first step).


## 29. A remembered setting replaced by a fallback, because the dialog offered the fallback as if the user had given it

- FIXED IN BOTH:  `prism_climate.folder_to_offer` and `weather_stations.folder_to_offer`.  With the remembered folder on a drive that is not connected and the default folder there, the dialog filled the box with the default folder, showed no warning, and the run then remembered the default in place of the lost folder, where the help says the tool goes on remembering it.  Nothing is offered now while the remembered folder cannot be found.
- NOT CHECKED:  `era5_climate.py` and `naip_imagery.py` (their remembered folders), the C# windows that remember a folder or a choice (the online data windows' downloads folder, Favorite Datasets).


## 30. A dBASE table named as a shapefile in the folder:  ArcGIS deletes the whole shapefile

- FIXED FOR THE THREE SUMMARY TOOLS (one shared check):  `mahalanobis.shapefile_beside_table`, asked by `prism_summary.output_problem`, which Summarize PRISM Data, Summarize ERA5 Data and Summarize Weather Station Data all use, in the dialog (where the error stops ArcGIS's deletion) and at the start of the run.  With overwriting allowed, the output `transects.dbf` beside `transects.shp` left only the new table; given as the tool's own input, the shapefile was destroyed at launch (ERROR 000732 on the input).
- FIXED FOR EVERY TOOL (Jeff, 25 December 2026:  "A, and give both cases the same check"):  the toolbox does it once for all its tools (`_output_name_clashes` and `_guard_output_names`, applied in `Toolbox.__init__` to every tool's `updateMessages` and `execute`), for every output parameter that is a table or a feature class.  The MIRROR case is refused too (`mahalanobis.table_beside_shapefile`):  an output shapefile `NAME.shp` where a table `NAME.dbf` stands alone.  Measured in Pro 3.8.1:  ArcGIS deletes that table and then fails, with overwriting on or off.  Names that a tool works out itself are asked before anything is written (`TableTarget`, Fill Corridor Holes, Clip Data).  The C# side (`GpTables.cs`) was already safe:  it numbers a name whose `.dbf` is there.  Suite:  `claude_tests/output_name_guard_test.py` walks the 79 outputs of 49 tools.
- NOT CHECKED:  a tool written after this one must be seen by that suite (it walks `Toolbox().tools`, so it will be);  an output whose path holds a model variable is left to the run.


## 31. A file that cannot be read, reported under another cause

- FIXED:  Summarize PRISM Data (`scan_folder`, `Catalog.unreadable`).  A zip file that could not be opened was counted among the files "whose names are not PRISM's" and passed over; the table held the other months and nothing named the damaged file.  SETTLED (Jeff, 25 December 2026):  the run STOPS when the damaged zip's grid (variable and date, read from its name) is one the run asks for and no readable copy of that grid is in the folder (`damaged_needed`, `damaged_stop_words`);  a damaged zip the run would not read anyway only warns.
- FIXED:  Movebank Animal Tracks.  A zipped data file that cannot be opened, or is damaged inside, stops the run;  it is not read as a file that holds no fixes.
- FIXED:  Movebank Animal Tracks (`not_utf8`, `scan`).  A file on disk in the Windows code page was refused as "no data file in Movebank's format" (the reviewers' run).  The error now names the file and its encoding.  With it:  a run that writes nothing because no time or coordinate could be read (a file that another program saved again) no longer says that no fixes matched the animals and dates asked for (entry 70).
- NOT CHECKED:  every `except Exception: continue` or `pass` around the opening of a file in a scan:  `prism_climate.py` (a kept zip that does not open), `weather_stations.py` (a kept station file), `burn_severity_bundle.py` (a raster in a bundle), `naip_imagery.py` (a kept tile), Favorite Datasets.


## 32. A study area on both sides of the 180th meridian, turned into a band round the globe

- FIXED (refused):  ERA5 Climate Data (`era5_climate.lies_across_180`, `_lon_spans`, in `study_area_box`).  Two points at 179.6 E and 178.8 W gave the rectangle 178.8 W to 179.6 E, 1,436 cells wide, and the tool asked Copernicus for it without a word.  The features' stretches of longitude are now gathered, and where the widest empty gap is not the one at 180 degrees and is 180 degrees or wider, the run stops with the message the tool already had for a rectangle across the meridian.
- FIXED (taken across the meridian, which replaces the refusal;  Jeff, 25 December 2026):  ERA5 Climate Data.  A rectangle's longitudes may run on past 180 (170 to 190, or -190 to -170), up to the whole circle;  a layer whose features fit in half the globe across the meridian is taken that way, and the run says so and gives the numbers for the other way round (`longitude_band`, `_placed`, `Window.area`).  Copernicus is asked with west greater than east (seen on 25 December 2026 for ERA5 single levels;  not seen for ERA5-Land or the monthly means), and the file's longitudes run on past 180.
- FIXED:  Summarize ERA5 Data for Features (`to_the_files_side`).  A feature at 178.8 W is matched to the file's cell at 181.2.  Measured:  projecting a shape to WGS 84 parts it at the meridian, so whole parts are moved, never single vertices.
- ALREADY RIGHT:  Weather Station Data (`lon_span` returns west greater than east and the tool asks both sides).
- FIXED on 25 December 2026 in the minor pass (entry 95):  GBIF Species Occurrences and iNaturalist Observations, which share `gbif_occurrences`' study-area code.  The reviewers' run of iNaturalist across the meridian counted 27,527,353 observations in "the rectangle around the study area".
- NOT CHECKED:  MTBS, RAVG and BAER Burn Severity (a study area in the Aleutians).  PRISM and NAIP hold no ground there.


## 33. A stored secret that cannot be a secret, put into a request header and quoted whole in the error

- FIXED:  ERA5 Climate Data (`could_be_key`, `stored_key`, `Service._call`).  A saved key with a line break in it made Python's own HTTP code refuse the header with an error that quoted the whole text, and the tool printed that error and put it in the report that asks to be e-mailed.  The key is now held to the window's rule (8 to 200 printable characters, no space) before anything is sent, and the message names where the key is kept and no part of it.
- NOT CHECKED:  every other place where stored text goes into a header as it stands:  `weather_stations.py` (the NCEI token, if one is kept), `movebank_tracks.py` and `gbif_occurrences.py` (user name and password;  these are sent encoded, which takes a line break without an error, but an error text may still quote them), the C# clients `MovebankClient.cs`, `GbifClient` and `CopernicusAccount.cs`.  The test for each:  save a secret with a line break in it and read every message and the error report.


## 34. A list made for the longest case, cut up without regard to the case in hand

- FIXED:  ERA5 Climate Data (`Ask.halves`, `plan_asks`, `Group.waits_for`).  A request too large for Copernicus is cut in two, and its list of days, 01 to 31, was halved as it stood:  a February on a large study area came down to a request for the days 30 and 31, and the run crashed after its first download ("day is out of range for month").  Only the days the month has are now shared out.
- NOT CHECKED:  no other tool is known to cut a list of days.  The pattern to look for is any fixed list (31 days, 12 months, 24 hours, 366 days of a year) that is sliced before it is fitted to the month or year in hand:  `era5_summary.py`, `prism_summary.py` and `weather_station_summary.py` (periods of days), `weather_stations.py` (the months of a station's record).


## 35. A fetch in pages that ends at the first short or empty answer, and is never compared with the count

- FIXED:  iNaturalist Observations (`Patience`, `_fetch`, `short_words`, `count`).  An empty answer, an error sent as a good answer, an empty list or a list of 199 in the middle of a fetch ended it, and 400 of 5,000 observations were written as a finished result.  An answer without its list of results is now a failed request (waited for and asked again);  a short answer short of the count is not the last;  an empty one short of the count is asked once more;  and the run warns when it fetched another number than iNaturalist counted.  An answer to the count with no count in it is an error, and no longer "nothing matches".
- NOT CHECKED:  every other fetch in pages:  `burn_severity.py` (ArcGIS REST queries with `resultOffset`, where `exceededTransferLimit` says there is more), `weather_stations.py` (station lists), `gbif_occurrences.py` (the species lookups, and the search service if it is used for small requests), `movebank_tracks.py` (the list of a dataset's files), `naip_imagery.py` (the catalog's pages:  a page with no features ends the list and is called complete).  The test for each:  a stand-in that sends one empty or short page in the middle.


## 36. A name that several of the provider's records bear, settled by a rule without a word

- FIXED:  iNaturalist Observations (`resolve_place`).  "Georgia" went to the country over the state and a town in Vermont, and the help said the tool stops and lists them.  SETTLED (Jeff, 25 December 2026:  "Stop and list the places instead, so user can choose which one they meant"):  the run STOPS and lists each place as it is to be typed, "Georgia (8857)", with its kind, its center and its rough width (`place_line`, `place_facts`).  A full name that only one place bears, and a bare id, still work.  "Arizona" stops too:  this changes a released tool's behavior for a script that gave a bare name.
- RELATED:  entry 17 (a synonym) and entry 18 (names between commas) in GBIF Species Occurrences.
- FIXED (the words):  iNaturalist Observations (`resolve_taxa`).  "Quercus" is a genus, a subgenus, a section and a subsection in iNaturalist (the reviewers' recorded run).  The tool stopped and listed them, which the help describes, with the advice "Give the scientific name, or the iNaturalist taxon id":  the scientific name was what had been given.  The advice is now the taxon id alone.  LEFT FOR JEFF:  to take the genus when the others are its own divisions would change what the tool does.
- NOT CHECKED:  `inaturalist_observations.resolve_taxa` (a common name that several taxa bear), `gbif_occurrences.resolve_taxa` (homonyms across kingdoms), Movebank (a study name or number), Weather Station Data (a station name that several stations bear), the burn severity tools (a fire name;  see the two fires of one name and year in the judging).


## 37. A field described by its name, where the provider's number means something narrower

- FIXED (the descriptions and the help):  iNaturalist Observations (`idCount`, `idAgree`, `idDisagree`).  The fields were described as counts of all identifications.  In 927 recorded observations iNaturalist's `identifications_count` is the sum of its agreements and disagreements in every one;  an observation with two current identifications, one the observer's own, has 1;  one whose only identification is another person's has 0.  The descriptions and the page now say what the numbers are.
- NOT CHECKED:  the other tables of fields that carry a provider's numbers under my own words:  `gbif_occurrences.py` (coordinate uncertainty, individual count, the issue flags), `movebank_tracks.py`, `weather_stations.py` (the elements and their flags), `burn_severity.py` (acres, the thresholds).  The test for each:  read the provider's own definition of the field, or compare the field with others in recorded answers.


## 38. A second, smaller request after the long one, whose failure throws the long one away

- FIXED:  iNaturalist Observations (`lineages`, `LineagesLost`).  One refusal (429) while the classification of the taxa was read, after 5,000 observations were fetched, failed the run and left no output.  The classification now has the fetch's waiting, and when it still cannot be read the points are written with what was read and a warning that says for how many taxa the ranks are lacking.
- ALREADY RIGHT:  the list of annotation values in the same tool (a warning and empty fields).
- NOT CHECKED:  what each other tool asks for AFTER its long fetch:  `gbif_occurrences.py` (the citation and the datasets of a download), `movebank_tracks.py` (the reference data and the study's terms), `weather_stations.py` (station details after hours of station files), `era5_climate.py` (anything after the last download), `burn_severity.py` (the perimeter or the metadata after a raster), `naip_imagery.py` (nothing known).  The rule:  a request that only adds to the output must not be able to lose it.


## 39. A limit labelled "no more than", sent to a service that takes "less than"

- FIXED:  iNaturalist Observations (`acc_below` in the engine, `INatClient.cs` in the window, which waits for a build).  The limit was sent as iNaturalist's `acc_below`, which takes accuracies less than the number, so observations stating exactly the limit were left out under the label "Stated accuracy no more than" and metadata that said "at most".  The next whole number above the limit is now sent (accuracies are whole meters:  all 674 in the recorded answers).  This CHANGES A RELEASED TOOL'S RESULTS:  a run now also returns the observations at exactly the limit.
- NOT CHECKED:  every limit passed on to a service or tested in the engine:  `gbif_occurrences.py` (coordinate uncertainty, sent as a range), `weather_stations.py` (distance from the study area, the least number of years), `movebank_tracks.py` (dates:  is the last day whole?), `inaturalist_observations.py` (the date to), `burn_severity.py` (the years from and to, the least size).  The test for each:  a record exactly at the limit.


## 40. A provider asked about the study area's rectangle in degrees, when the output covers a larger rectangle

- FIXED:  NAIP Imagery (`catalog_box`, `lonlat_of_rectangle`, and the check of the plan in `_run`).  The raster is a rectangle in the UTM zone, which leans against the lines of longitude and latitude, so its corners reach beyond the study area's rectangle in degrees.  An image that lay only on a corner was never listed, and its cells were NoData under the untrue warning "No imagery of the year covers ...".  For a raster that is not cut to polygons the catalog is now asked about the whole of the raster's rectangle.
- NOT FIXED:  the same tool's dialog (`years_at`), which lists the years on the rectangle in degrees:  a year that lies only on a corner is not offered, though a run that names it now reads it.
- NOT CHECKED:  `burn_severity.py` (the service is asked by an envelope, and the rasters are then cut or shown in another coordinate system), `weather_stations.py` (the rectangle of the study area plus a distance in kilometres, turned into degrees), `gbif_occurrences.py` and `inaturalist_observations.py` (a rectangle given in a projection is already asked for as the rectangle of longitude and latitude around it).  ERA5 and PRISM write in degrees and take a margin of one cell.


## 41. A provider's own year of a record, asked for by the dates of the calendar year

- FIXED:  NAIP Imagery (`PlanetaryComputer.search`).  A named year was asked of the catalog by the dates 1 January to 31 December and then matched on `naip:year`.  The catalog holds an image of NAIP year 2021 that was flown on 14 January 2022, so that year, which the dialog offered, was refused, or part of it came out NoData.  The catalog is now asked by `naip:year` itself (asked once on 25 December 2026:  it answers with that one image of the eight on its ground).
- NOT CHECKED:  every place where a provider's year is matched against dates:  `burn_severity.py` (the year of a fire against its ignition date and the dates of its imagery, for MTBS, RAVG and BAER), `weather_stations.py` (a station's first and last year against the days it holds), `prism_climate.py` (none known:  the files are named by their own dates), `movebank_tracks.py` (none known).


## 42. A parameter that holds private text, written to the metadata, the history, the messages and the error report

- FIXED:  MTBS, RAVG and BAER Burn Severity (the e-mail address for a bundle request).  Jeff, 25 December 2026:  "Remove it."  The address was in the output's metadata, in the Geoprocessing History, in the tool's messages and in the result's list of inputs, though the window's tooltip said it was not kept.  The parameter is now of the hidden-text kind (`GPStringHidden`), no message prints the address, and `error_report.py` writes "(hidden)" for the value of a hidden parameter of ANY tool.
- NOT CHECKED:  every other parameter that can hold an address, a user name, a key or a path inside a user's profile:  GBIF Species Occurrences (the download request), Movebank Animal Tracks, ERA5 Climate Data (the key is kept outside the parameters;  see entry 33), Weather Station Data.  The test for each:  run the tool with a made-up value and search the metadata, the history, the messages, the error report and the result's inputs for it.


## 43. Two things of one name, given one output name

- FIXED:  MTBS, RAVG and BAER Burn Severity and Load Burn Severity Bundle (`choose_raster_name`, `fire_id_in`).  Two fires of one name and year shared a raster name, so the second replaced the first.  Jeff, 25 December 2026:  "Fire ID."  The fire ID goes into the name only on a clash, and a second assessment of one fire is named with its map ID.
- FIXED (entry 19):  two Movebank datasets under one output name.
- NOT CHECKED:  NAIP Imagery (two years or two states in one run), Weather Station Data (stations are keyed by their ID, which is right;  the NAMES written into tables repeat), GBIF and iNaturalist (two species of one common name in the window's list), Movebank (two animals of one local name in two studies).


## 44. One source fetched once for each row that points to it

- FIXED:  MTBS, RAVG and BAER Burn Severity (`fire_groups`, `fetch_classes(..., box=)`).  The Initial and the Extended row of one fire each fetched the same cells and wrote them twice.  There is now one request for each fire, year and product, and rows whose cuts hold the same cells name ONE raster (`ONE_RASTER`).
- NOT CHECKED:  every loop that fetches by ROW and not by SOURCE:  NAIP Imagery (a tile that two parts of the study area touch), Weather Station Data (a station's yearly file wanted for several elements or by two layers' features), PRISM Climate Data (a grid wanted by two periods), Movebank Animal Tracks (a file listed under two names;  entry 21).


## 45. A cut from a provider's mosaic, labelled as one record's own data

- FIXED (a warning;  the cells stay):  MTBS, RAVG and BAER Burn Severity (`fires_holding`, `perimeter_cells`).  A raster fetched directly is cut from a mosaic of all the year's fires by one fire's perimeter, so cells where two perimeters overlap cannot be given to one fire;  the Haywire raster of 2022 held only cells that lie inside the Tunnel fire's perimeter.  Jeff, 25 December 2026:  "Leave cells in, but warn user."  When a raster covers a small part of its fire, the catalog is asked once, and the warning names the fire whose perimeter holds every cell.
- NOT CHECKED:  NAIP Imagery (a mosaic cut to the study area and labelled with one year, where the catalog's images of that ground are of more than one date).


## 46. A check box that stays set when the thing it belongs to changes

- FIXED:  Movebank Animal Tracks, in the geoprocessing dialog (`accept_terms`).  The box that accepts a dataset's license terms stayed checked when another dataset was chosen, so the run accepted terms the user had not seen.  It is now cleared when the dataset changes after the box was set (a script that sets both in one call keeps its value), and the run prints the terms it accepted.  The window already cleared its box.
- NOT CHECKED:  every confirmation that belongs to one choice:  the bundle request of the burn severity tools (the address and the fires it was given for), "Request a GBIF download", the ERA5 window's answer to "replace this file?" when the output name changes afterwards.


## 47. One passing failure ends a run whose request the provider is still working on

- FIXED:  ERA5 Climate Data (`_through_trouble`, `GIVE_UP_AFTER`).  A request can wait in Copernicus's queue for a long time;  one failed question about it (a 503, a dropped connection, a time-out) ended the run and threw the wait away.  Jeff, 25 December 2026:  go on asking, say so, say how long, and let the user cancel;  "Go with your proposed 10 minute limit."  The run now asks again for up to 10 minutes, with a warning, a progress line that counts down and a line when Copernicus answers again.  The request itself is NEVER sent twice, and a "too many requests" answer stops the run at once.  A download cut short is fetched again, three tries in all.
- NOT CHECKED:  GBIF Species Occurrences (a download that GBIF is preparing), Movebank Animal Tracks (one file of many that fails), NAIP Imagery (one tile of many), Weather Station Data (one station's file).  BY DESIGN:  PRISM Climate Data never asks twice for a grid in one day (PRISM's own rule).


## 48. A wait that cannot be cancelled

- FIXED:  ERA5 Climate Data (`_wait`, `_in_thread`).  The pauses between questions were plain sleeps, and a question could hang for 100 seconds, so Cancel was not seen until then.  Every wait now looks for a cancel twice a second, and each question is asked on a thread of its own, so a cancel is seen within about a second.
- FIXED:  Movebank Animal Tracks (`_wait`, `_RUN`).  The wait between two tries was a plain sleep of 2 and 5 seconds.  Since the tool keeps a busy server's Retry-After (entry 82) the wait can be five minutes, so during a run it is taken a second at a time and Cancel ends it, and a wait of more than 10 seconds is said in a warning.  The half second between the looks into zipped files is still a plain sleep.
- FIXED:  NAIP Imagery (`_pause`, `_read_layers`).  The waits between the three tries of a read were plain sleeps of 2, 4 and 6 seconds, the last of them after the last try, when nothing more is asked.  The wait now looks for a cancel four times a second, and there is none after the last try.
- FIXED:  the burn severity tools (`burn_severity._wait`, `_RUN`).  The waits between the tries of a request were plain sleeps of 2 and 5 seconds.  Since the tool keeps a busy server's Retry-After (entry 82) a wait can be five minutes, so during a run it is taken a second at a time and Cancel ends it, and a wait of more than 10 seconds is said in a warning.  STILL plain sleeps:  the half second between two requests (`_open`), and the wait of `copy_raster_in` before it tries a geodatabase again.
- NOT CHECKED:  the plain `time.sleep` calls of the other engines, each inside a retry loop:  `gbif_occurrences.py` 413, 417, 438;  `inaturalist_observations.py` 289, 317.  The longest of them and the request time-outs decide how long a Cancel can go unseen.


## 49. A message that says something was done, when the call that does it may have failed

- FIXED:  ERA5 Climate Data (`Service.dismiss`, `REMOVED`, `NOT_REMOVED`).  A cancelled run said the request "was taken out of Copernicus's queue" whether or not Copernicus could be told.  `dismiss` now reports whether it was, and when it was not the run says the request may still be in the queue and where to delete it.
- NOT CHECKED:  every message after a call whose failure is swallowed:  "removed", "deleted", "cancelled", "sent", "saved" in the online engines and their windows.


## 50. A failure on this computer, blamed on the provider

- FIXED:  ERA5 Climate Data (`Service.fetch`).  A download that could not be WRITTEN (a full disk, a folder that cannot be written to) was reported as Copernicus's failure and would have been tried again.  It is now told apart, and the message names the file and the cause.
- FIXED:  PRISM Climate Data (`Service.fetch`, `not_written_words`).  A grid that could not be written was asked of PRISM a second time, which counts against PRISM's limit of two downloads of a file in a day.  The message now names the folder and the cause, and nothing is asked again.
- NOT CHECKED:  the same `try` around a request and the writing of its answer in `weather_stations.py`, `naip_imagery.py`, `movebank_tracks.py`, `gbif_occurrences.py` and `burn_severity.py`.


## 51. A window's text that repeats what the engine does, and goes stale when the engine changes

- FIXED (waits for a build):  the ERA5 Climate Data window said "ArcGIS removes it when the run starts" of a file that exists;  the engine now replaces the file only when the new one is whole.  The burn severity window's tooltip said the address is not kept, which was not true until entry 42.
- NOT CHECKED:  every sentence in a window (`OnlineData\*\*.xaml` and `.xaml.cs`) that describes what the Python engine does.  When an engine's behavior changes, search the windows for the old behavior's words.


## 52. Where one source of a record ends and another begins, the same hours counted in both

- FIXED:  Weather Station Data (`seam_precip`, `daily_day_end`).  NOAA's daily precipitation runs to the station's observation time;  the first day built from hourly reports added up a whole day, so the rain of the shared hours stood under two days.  The first built day now holds only the hours after NOAA's day ended.  Where the hours cannot be added up, the 24-hour total stays and is marked in `Prcp_How`, and, by Jeff's rule of 25 December 2026, it counts in the month's total when 12 hours or fewer are shared and is left out when more are.
- OPEN, to put to Jeff:  Summarize Weather Station Data makes its months from the daily table and does not read `Prcp_How`, so a kept 24-hour total with more than 12 shared hours is counted there.
- NOT CHECKED:  the other elements at the same seam (the highest and lowest temperature of the first built day), and any other place where two sources meet:  ERA5's preliminary values beside its final ones.


## 53. A message whose opening contradicts the cause it goes on to give

- FIXED:  ERA5 Climate Data.  "Copernicus did not answer a question ...:  it answered with an error of its own" (written on 25 December 2026 and caught the same day).  The opening now says only that the question failed, and the cause follows.
- NOT CHECKED:  messages built from a fixed opening and a cause that varies, in every engine.  The test:  read the message once for each cause.


## 54. A pause between requests that is counted from the START of the last request

- FIXED:  PRISM Climate Data (`Service._answered`).  The 2 seconds between requests were counted from the moment a request was sent, so after a slow answer the next request followed at once.  They are now counted from the end of an answer.
- FIXED:  NAIP Imagery (`NationalMap._get`).  The second between two requests to The National Map was counted from the moment a request was sent.  A tile takes about 16 seconds (the engine's own measure of 3 December 2026), so every request followed the last answer at once.  The pause is now counted from the end of an answer, also of one that failed.
- KNOWN by reading:  Movebank Animal Tracks has one fixed pause, the half second between the looks into zipped files, and it is a sleep after a look has ended.  NAIP's questions to the Planetary Computer's catalog have no pause:  the pages of a search are asked one after another.
- FIXED:  the burn severity tools (`burn_severity._open`, `_read`).  The half second between two requests was counted from the moment a request was sent, so an answer that took longer than that was followed by the next request at once.  The pause is now counted from the end of an answer, also of one that failed.  The suite's stand-in takes three seconds to answer, and the next request waits its half second (before the fix it did not wait).
- NOT CHECKED:  the pauses of `weather_stations.py`, `gbif_occurrences.py` and `inaturalist_observations.py`, and the pause between the questions of `era5_climate.py` about a waiting request.  The test:  a stand-in that answers slowly, and the time between the end of its answer and the next request.


## 55. A download kept under its final name without a test that it is whole and undamaged

- FIXED:  PRISM Climate Data (`_zip_fault`).  A zip whose list of contents could be read was kept, whatever its contents.  Each zip is now tested against its own checksums before it is kept (0.4 seconds for a grid at 800 m), and a broken or damaged one is asked for once more, as any broken download is.
- MEASURED on 25 December 2026:  GDAL's `/vsizip` does not test a zip's checksums.  From an uncompressed TIFF in a damaged zip it returned other values and no error;  with LZW (PRISM's own grids) every damaged case that was tried raised an error.  So a reader is not a test.
- NOT CHECKED:  what `burn_severity.py` (zips), `movebank_tracks.py` (`.csv.zip`), `weather_stations.py` and `era5_climate.py` (a zip of netCDF files) do with a download whose length is right and whose bytes are not.


## 56. A run that is refused, but has already changed something that is remembered

- FIXED:  PRISM Climate Data (`build`).  A run that was stopped by the largest-download limit had already made the folder for downloads and remembered it as the folder of the next run.  Both now happen only after the check.
- NOT CHECKED:  every engine that remembers a folder or a setting (`weather_stations.py`, `burn_severity.py`, `naip_imagery.py`, `movebank_tracks.py`, `gbif_occurrences.py`):  does a run that is refused at its start leave a folder, or a remembered value, behind?


## 57. A date that is the run's, where the date of the data is meant

- FIXED:  PRISM Climate Data.  The metadata said of provisional grids only that some were provisional;  the day they were fetched is what tells a reader whether PRISM has replaced them since.  The metadata now gives the day, or the first and last day, on which the provisional grids were fetched.
- LEFT, documented as it is:  the citation line of PRISM Climate Data carries the day of the run.
- NOT CHECKED:  "as of" and "accessed" dates in the metadata and citation lines of the other Online Data tools, where files kept from an earlier run are used again.


## 58. A study area at the edge of a provider's grid, cut without a word

- FIXED:  PRISM Climate Data (`window.cut`, `cut_words`):  a window that stops at an edge of PRISM's grid now says at which edge.  ERA5 Climate Data (`window.cut_east`, `meridian_cut_words`):  a study area that reaches into the last half cell before the 180th meridian got a file without the cells that hold that strip, and nothing was said;  the run now says so and gives the rectangle that holds them.
- OPEN, to put to Jeff:  ERA5 Climate Data could take the cells centered on the meridian by itself.  That needs one small request to Copernicus, to see what it returns for a rectangle that ends at exactly 180.
- NOT CHECKED:  Summarize PRISM Data and Summarize ERA5 Data at the edges of a file (see the judged faults of each);  NAIP Imagery at the edge of a state's mosaic.


## 59. A coordinate that is a limit plus the noise of storage, read as beyond the limit

- FIXED:  ERA5 Climate Data (`_snapped`, `EDGE_SNAP`).  A polygon layer that ends exactly at 180 degrees has an extent of 180.0000000000001 in a geodatabase, and was taken to lie on both sides of the meridian.  A coordinate within a millionth of a degree of 180 or 90 is now the limit itself.
- NOT CHECKED:  the study-area code of `gbif_occurrences.py` (iNaturalist Observations, Movebank and the burn severity tools share it), `prism_climate.study_area_box`, `weather_stations.py` and `naip_imagery.py`, wherever a longitude is compared with 180 or a latitude with 90.


## 60. A key or a password that would be sent on to another computer after a redirect

- FIXED:  ERA5 Climate Data.  Python's `urllib` and .NET's `HttpClient` both carry a request's own headers on to the address a redirect names.  The engine (`_NoRedirect`, `_KEYED`) and the window (`CopernicusAccount`, waits for a build) now refuse a redirect on every request that carries the key, and say so.  Copernicus was never seen to answer so.
- FIXED (entry 91):  the GBIF download request, and the requests of `movebank_account.py`.
- NOT CHECKED:  the Movebank window's own client in C#.  The test:  two stand-ins, the first answering 302 to the second, and the second's record of what it was sent.


## 61. Words fixed in the code for something the provider's catalogue is read for at every run

- FIXED:  ERA5 Climate Data (`licence_of`).  The file, the citation line and the metadata said "CC-BY 4.0" whatever the catalogue named.  While the catalogue names `cc-by` the words are unchanged;  if it names another licence, they name the dataset's page and the run says so.
- NOT CHECKED:  the licence and terms sentences of the other Online Data tools (PRISM's terms, NOAA's, MTBS's, the Planetary Computer's for NAIP), which are fixed text with a date.  Each needs either a date in its sentence or a reading of the source.


## 62. Parts of one answer that do not cover the same times, refused as a whole

- FIXED:  ERA5 Climate Data (`HourStore.feed`, `gap_words`).  Copernicus sends each kind of variable in a file of its own.  When one file held fewer hours than another, the run stopped with "do not share one set of hours".  Each variable is now laid on all the hours of the answer, the time steps that draw on a missing hour hold no value for that variable, and the run names the variable and the hours.
- NOT SEEN LIVE:  the reviewers' case is a run that begins on 1 January 1940, where the amounts begin some hours after the temperatures.  It was reproduced with the stand-in only.
- NOT CHECKED:  `weather_stations.py`, where the elements of a station come from several files.


## 63. A variable of a file whose meaning depends on a setting, with nothing in the file that says which

- FIXED:  ERA5 Climate Data (`bounds_note`).  `time_bnds` is on the clock of the time steps:  in a daily file on a local clock its pairs are dates of that clock, and in an hourly file an amount belongs to the hour BEFORE its pair.  The variable now carries a comment that says which applies, and the help page's sentence, which said the opposite for a daily file, is corrected.
- NOT CHECKED:  `time_bnds` and the time axis of the netCDF file of PRISM Climate Data;  what Summarize ERA5 Data assumes of `time_bnds`.


## 64. A number written with a fixed count of decimals, so that a small value reads as zero

- FIXED:  ERA5 Climate Data (`range_number`).  The metadata's range of precipitation in meters read "0.00 to 0.00".  A value below 1 now keeps three digits that say something.
- NOT CHECKED:  the ranges and means in the metadata and messages of `prism_climate.py`, `prism_summary.py`, `era5_summary.py` and `weather_station_summary.py`, for variables in small units.


## 65. A dialog message about one output that hides the state of a second output

- FIXED:  ERA5 Climate Data's dialog.  When the main file existed, its warning was the only one, and nothing said that the second file (the ocean waves) existed too, or that a program had it open.  The second file is now looked at whatever was said of the first, and the two warnings are joined.
- NOT CHECKED:  every dialog that sets one message for a parameter that stands for two outputs, and every `if not has_message:` that skips a later check.


## 66. A window's kept answer that is no longer about the request the window describes

- FIXED (waits for a build):  the ERA5 Climate Data window kept the check of the request after an edge of the typed rectangle or a limit was changed, and after the map or a layer's selection changed.  The six boxes now forget the check, and the check is made again when tab 3 is opened on a study area that comes from the map (not within 15 seconds of the last one).
- NOT CHECKED:  the counts and previews the GBIF, iNaturalist, Movebank, NAIP and burn severity windows keep, against every control that changes the request.


## 67. Dates that a dialog fills in on one clock, and a run compares on another

- FIXED:  Summarize ERA5 Data (`Era5File.days_span`, the dialog).  For a file of hours the two date boxes were filled with days of UTC, and the run compared them on the days' clock:  a run with the dates as filled lost the file's first hours west of Greenwich or its last ones east of it, and the dialog refused a day that the file holds on the clock.  The boxes now hold the file's days on the clock in use, and follow the clock until the user gives dates.
- CHECKED on 25 December 2026:  Summarize PRISM Data has no clock;  its dialog fills in the first and the last day of the data, and the run compares days with days.
- NOT CHECKED:  the dates that the dialog of Summarize Weather Station Data fills in, against what its run compares them with.


## 68. A count column that is the most among the variables, with nothing that says so

- FIXED (words):  Summarize ERA5 Data.  `N_Steps` and `N_Expected` are the most among the variables of a row;  their definitions and the help now say so, and why the variables of a file of hours may differ by an hour.  For the whole span of dates, each variable's expected count is now taken between its own first and last time step, so an amount no longer "lacks 1 of its time steps" in a file without a gap, and `N_Steps` cannot pass `N_Expected`.
- OPEN, to put to Jeff:  a count for each variable would need more columns.
- FIXED (words):  Summarize PRISM Data.  The alias of `N_Steps`, the table's metadata and the help say that it is the most among the variables.  `N_Expected` is the same for every variable there.
- NOT CHECKED:  the count columns of Summarize Weather Station Data, where the elements of a row can differ.


## 69. A column whose alias and definition leave out a second step of the summary

- FIXED:  Summarize ERA5 Data.  With the average across the years, a gust's column read "highest (m/s)" for the mean of the years' highest gusts.  Each variable's alias and definition now say that the number is an average across the years.
- FIXED:  Summarize PRISM Data (`_alias(code, what, across)`):  "Precipitation, total (mm), averaged across the years", in both table formats.
- NOT CHECKED:  the aliases and definitions of Summarize Weather Station Data with its averages across the years.


## 70. One sentence for several causes of "nothing to summarize"

- FIXED:  Summarize ERA5 Data (`nothing_words`, used by the engine and the dialog).  A season whose months the file does not hold, and a steadiness alone with each hour as a row, both read "The file holds no time step in the span of dates asked for."  Each now gives its own cause.
- FIXED:  Summarize PRISM Data (`prism_summary.nothing_words`, engine and dialog):  a season of the user's own whose months the data do not hold read "The PRISM data hold no time step in the span of dates asked for."
- FIXED:  Movebank Animal Tracks (`_run`).  An output with no fix always read "No fixes matched the animals and dates asked for", also with no animal and no date asked for (the reviewers' run:  a file whose times were written as Excel writes them).  The warning now gives each cause with its count, in the words of the "Left out" line.
- NOT CHECKED:  the same sentence in `weather_station_summary.py`.  The test:  reach the sentence by each road that leads to it.
- FIXED:  NAIP Imagery (`_run`).  "No imagery of ... lies on the study area itself:  the images found are beside it" was said of two causes.  Polygons narrower than a cell, with no cell center inside them, got it over imagery that covered them;  the run now says that no cell center lies inside the polygons, and names the cure.  With Newest it was also said without the other years that have imagery on the rectangle, which the run knew;  they are now listed.


## 71. A box hidden because the tool cannot read its input yet

- FIXED:  Summarize ERA5 Data.  In a model whose ERA5 file is still to be written, the days' clock was not offered, because the dialog showed it only for a file it had read as one of hours.  It is now shown for a file that is not there yet, and the warning says that it counts only for a file of hours.
- CHECKED on 25 December 2026:  Summarize PRISM Data hides nothing that a netCDF file to come needs.  (The boxes of the time step and the resolution matter only for folders that hold grids of several kinds.)
- NOT CHECKED:  what the dialog of Summarize Weather Station Data hides while its input is still to be written by an earlier step of a model.


## 72. Features with no coordinate system, taken as degrees without a word

- FIXED:  Summarize ERA5 Data (`NO_CS_WORDS`, a warning);  PRISM Climate Data's study area (entry in its own pass:  it stops when the numbers cannot be degrees).
- FIXED:  Summarize PRISM Data (`prism_summary.NO_CS_WORDS`, `read_features(..., cautions)`):  a warning that the features were taken as degrees on NAD 83.
- FIXED:  Weather Station Data (`weather_stations.NO_CS_LAYER`, in `study_area_box` and in the dialog).  A study area layer with no coordinate system is refused, with the cure (Define Projection).  A warning would not do here:  ArcGIS's Near tool, which measures the distances, stops with ERROR 000523 for such a layer whatever its numbers are (measured on 25 December 2026), and numbers that were not degrees gave "No station ... has data".
- FIXED:  the shared `gbif_occurrences.study_area_polygons`, which serves GBIF Species Occurrences, iNaturalist Observations and the burn severity tools.  A UTM layer with no coordinate system was asked of iNaturalist as longitude 440000 to 180 and latitude 3890000 to 90 (the reviewers' recorded run), and the run reported that nothing matched.  A layer with no coordinate system is still read as degrees, as a rectangle with none is, and is refused when its coordinates cannot be degrees, with the cure (Define Projection).  The help of GBIF and of iNaturalist says so, and since 25 December 2026 the help of the three burn severity tools does too.
- NOT CHECKED:  `weather_station_summary.py`, `era5_climate.study_area_box`, `naip_imagery.py` and `movebank_tracks.py`, and the C# of the windows, which read a study area's polygons themselves (`GbifActions.AreaPolygonsAsync`).  The test:  give the tool a layer made with no coordinate system, once with degrees and once with meters, and read what it says.


## 73. A dialog whose own choices end in a warning

- FIXED:  Summarize ERA5 Data.  For a file of hours the dialog checked every variable and offered each hour as a row, and a run of those choices always warned that the steadiness was left out.  The tool no longer checks the steadiness by itself while each hour is a row.
- CHECKED on 25 December 2026:  Summarize PRISM Data.  A run of the dialog's own choices on data that lack nothing gives no warning (a check of the suite).
- NOT CHECKED:  every other tool:  run the dialog's own choices through the engine and read the warnings.


## 74. An estimate in the dialog that does heavy work again for every variable, at every change

- FIXED:  Summarize ERA5 Data (`estimate`, `summarize`).  The periods were planned once for each variable, though they differ only between the values of the moment and the hours that end at the stamp:  ten years of hours and 14 variables took 15 seconds at every change in the dialog.  They are planned once for each of the two.
- MEASURED on 25 December 2026:  Summarize PRISM Data plans 40 years of days in 0.1 second for each variable at the worst (each day a row), and in 0.03 second by year.  Left as it is.
- NOT CHECKED:  the estimate of Summarize Weather Station Data on a long record.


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
- NOT CHECKED:  Summarize ERA5 Data with each time step as a row, for a file whose time steps have a gap (a file of one request has none;  a file changed by other software could).  Summarize Weather Station Data counts a station's days, and was not looked at for this.


## 78. A feature with a value in some rows and none in others, unmentioned

- FIXED:  Summarize PRISM Data (`some_empty`, `empty_values`).  Only a feature with no value in ANY period was spoken of.  With grids cut to different areas, or a date with no data at a feature's cells, the empty values showed in the table alone.  A warning now counts such features and their empty values, and gives object IDs.
- NOT CHECKED:  Summarize ERA5 Data (it has `gaps` for cells that lack a value in part of a period, which is another matter) and Summarize Weather Station Data.


## 79. A hidden box's value handed to the engine, which then warns about a box the user cannot see

- FIXED:  Summarize PRISM Data and Summarize ERA5 Data (`_stats_wanted` in the toolbox).  A statistic of cells left checked before the box was hidden (points, or the table format with a row for each feature) ended the run with "They were left out".  The run now disregards the hidden box and says nothing, as it does for the hidden box of the charts (Jeff, 19 December 2026).  The engines still say it to a caller of their own.
- CHECKED in the two tools:  the hidden box of the value at a point is set aside by the engine without a word;  the months of a season are read only by the two ways to summarize that use them;  the average across the years is dropped for the whole span.
- NOT CHECKED:  a time step or a resolution given from a script for PRISM data that hold one kind of grid;  and every other tool with boxes that a mode hides:  give each hidden box a value from a script and read the messages.


## 80. A help sentence about what a file holds that is true only of files the add-in writes

- FIXED:  the page of Summarize PRISM Data.  It said that a date with no values of a variable is not one of the variable's time steps.  That is so at the end of a file, where PRISM Climate Data writes such dates;  a date with no values in the middle of a file is counted, and its period has no value.
- NOT DONE:  looking through the whole file for such dates (about a second for each variable on a file of the whole country).  The warning of entry 78 now speaks of the features such a date leaves without a value.
- NOT CHECKED:  the other pages' sentences about what a file "holds", against files that other software has changed.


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
- NOT CHECKED:  what each of those does after a refusal:  how many requests follow it in one run, and whether a run of many files or pages asks again for each.  The test:  a stand-in server that answers 429 with `Retry-After: 3600` to everything, a run with several kept files or several pages, and a count of the requests.
- FIXED:  the burn severity tools (`FireError.retry_after`, `limit_words`, `_read`, `_wait`, `_RUN`).  A request answered 429 was asked twice more, 2 and 5 seconds later, with no look at Retry-After, and a run of several rasters did so for each of them:  9 requests for 3 rasters in the suite before the fix.  Now a 429 is not asked again, and for the rest of the run no further request goes to that server.  The catalog stops the run in the words for a limit, with the time asked for.  A raster service that says so is passed over (MTBS has a second source of its rasters), and when every source of the rasters has said so the tool stops asking and says how many rasters it did not ask for:  1 request for 3 rasters in the suite.  A busy server (5xx, 408) is given the time it asks for, up to five minutes, and a longer one is not waited for.  The bundle request was always sent once.  Load Burn Severity Bundle asks the catalog through the same code, once for each program that has fires in the portal's older form:  after a 429 it asked again for the next program (2 requests for 2 programs in the suite before the fix), and it now stops at the first.  No real 429 of these servers was seen, and the judging found no stated rule of the provider that the old behavior broke.
- LEFT FOR JEFF:  the Referer that the bundle request sends (the address of the portal's viewer), which a reviewer asked about.  He has the portal team's letter.
- The burn severity tools were the last of the engines listed as open here after the pass of NAIP Imagery.


## 83. A fresh copy that cannot be fetched fails the run, though a whole kept copy is in the folder

- FIXED:  Weather Station Data (`ensure_file`, `Downloads.stale`, `stale_note`).  When NOAA had a newer copy of a kept file and the transfer broke off, the whole run failed.  The kept copy is whole:  it is now used, and a warning says that NOAA has a newer copy which could not be fetched, why, and when the kept copy was last fetched or checked.  The same words go into the metadata.
- NOT CHECKED:  PRISM Climate Data (a grid kept and asked for again), NAIP Imagery, the burn severity tools and Movebank Animal Tracks, wherever a kept file is refreshed.  The test:  a kept file, a server that says it has a newer one and then stops part way.


## 84. What a server sends is given the file's name before anyone has looked at it

- FIXED:  Weather Station Data (`Service.fetch(..., fault=)`, `daily_file_fault`, `hourly_file_fault`).  A web page sent with status 200 in place of a station's file was kept under the file's name, replaced a good kept copy, and was then read as a station with no days:  the station was dropped, or all its days were built from hourly reports, with nothing said.  What arrives is now tested before it is renamed (a daily file's first line must name STATION and DATE;  a parquet file must begin and end with PAR1);  a kept file that fails the same test stops the run and names the file.
- KNOWN:  PRISM Climate Data tests a download by its checksum since the pass of that tool.
- FIXED:  GBIF Species Occurrences (`fetch_download_file`).  A download's file that came with no stated length and ended early had no fault to show it:  it was given the zip file's name, in place of the good file an earlier run had kept.  What came is now tested as a zip file before it is renamed, and the kept file stays.
- FIXED, the same with a PAGE OF TEXT:  Movebank Animal Tracks (`license_terms`).  Any HTML answer to the request for a study's data was shown as the study's license terms to accept.  "No data available.", Movebank's answer to an account with no permission, was shown so (the reviewers' stand-in run).  HTML is taken for terms only with the accept-license mark in the answer's headers;  anything else is repeated as Movebank's answer.  In memory:  every study seen live answered its first data request with that mark.
- KNOWN by reading:  NAIP Imagery keeps no file that a server sent.  A catalog answer that is no JSON object stops the run with "sent an answer that could not be read";  a tile that does not begin as a TIFF is asked for again, three times in all, and the run then stops with the first 300 characters of what came.
- NOT CHECKED:  iNaturalist, Movebank and the burn severity tools:  what each does with a web page sent with status 200 where a file or JSON was asked for, and whether an empty kept file is read as "no records".  In GBIF, a web page where JSON was asked for.


## 85. A version named in a citation that is checked less often than the data it describes

- FIXED:  Weather Station Data (`ensure_catalog`).  GHCN-Daily's version file was asked about once a week, with the station lists, while the station files are fetched afresh every day:  the citation could name a version up to a week older than its data.  The version file (270 bytes) is now asked about as often as the station files.
- NOT CHECKED:  every citation that a tool writes with a version, a date of the data or a DOI:  where that comes from, and whether it can be older than the data of the run (GBIF's download DOI, ERA5's dataset version, PRISM's release date, MTBS's).


## 86. A search rectangle whose margin is reckoned at the middle latitude

- FIXED:  Weather Station Data (`LayerArea`).  The margin of longitude around a layer and a distance was the distance in degrees at the area's MIDDLE latitude, so stations within the distance of a feature near the poleward end of a tall study area were left out before the distances were measured.  It is now reckoned at the edge nearest a pole.
- NOT CHECKED:  every place where a distance on the ground is turned into degrees of longitude for a first selection (`gbif_occurrences.py`'s study-area code, `inaturalist_observations.py`, `naip_imagery.py`, `weather_station_summary.py`, `prism_summary.point_cells`).  The test:  an area 15 degrees of latitude tall and a point within the distance of its poleward end, to the east or west.


## 87. A provider's code tested by its single characters, and screened for one use only

- FIXED:  Weather Station Data (`prcp_not_a_total`).  GHCNh's measurement code of a precipitation value was screened only where a day is built, so a value gathered over several hours, or incomplete, stood unmarked in the hourly table;  and the code was tested character by character, so the number of hours that the hourly precipitation stations give ("02", "24") passed or failed by its digits.  The code is now read whole, by source, before the value goes anywhere, and the run counts what it left out.  No value changes in the 32 files that were looked at (106,547 values:  no code, or a trace).
- NOT CHECKED:  the other codes that a tool reads by `in` on a string or by the first character (GHCN-Daily's flags, iNaturalist's quality grade, Movebank's sensor types, MTBS's product codes).  The test:  the provider's table of codes, each code through the function.


## 88. A field definition that says more than the field holds, or less than the provider says

- FIXED (words):  Weather Station Data.  `First_Row` and `Last_Row` were defined as the first and last "day, month or hour", and hold a day in an hourly run.  The flag H of `M_Flags` was explained for precipitation as "a precipitation total from hourly reports", where GHCN-Daily's readme uses it for an amount reported as 0 or not calculable on a day when precipitation was noted.  `Network` was empty for the letters A, I, L and U of GHCNh's records, which GHCNh's documentation defines (16,577 of 38,870 records).
- FIXED (words):  iNaturalist Observations.  `species` is empty for a hybrid too, and its definition named only identifications to a higher rank.  `scientificName` holds the observer's own words for an observation with no taxon, and was defined as the community's taxon:  the definition now says so (to leave the field empty instead would change what a released tool writes, and is left for Jeff).  The warning for points that are not research grade said "nobody has confirmed their identification":  33 of 58 Needs ID observations in the reviewers' recordings have one or more agreeing identifications from other people.  It now says the community has not yet agreed (the run, the dialog and the page).
- FIXED (words):  Movebank Animal Tracks.  `length_km` was defined as the least distance the animal travelled, which holds only for exact fixes:  in the reviewers' run 720 fixes of an animal that did not move, with 10 m of error, gave 12.97 km.  The definition, the page (the callout and the paragraph on speed) and the built-in help now say that error in the fixes adds length.  `timestamp`, `first_fix` and `last_fix` are to the whole second (entry 110), and say so.
- NOT CHECKED:  the definitions of the other tools' fields against one row of real output each, and every definition that explains a provider's code against the provider's own table.


## 89. A provider stops filling in a code, and the value stands with no reason

- FIXED:  Weather Station Data (`_VRB`, the REM column).  In the five hourly files of 2026 that were looked at, a variable wind has the measurement code V through 26 March 2026 and no code from 27 March on, so an hourly table showed a speed with no direction and an empty `Wind_Code`.  The report's own text, which the file holds, says VRB:  it is read for those reports only (4,227 of 4,229 such reports in five files of 2026).  The definition says what an empty code means.
- NOT CHECKED:  the other columns that depend on a code which a provider may leave empty in newer files.  A suite cannot find this;  the check of the online sources (monthly, and before a release) could count empty codes in one fresh file.


## 90. Something asked for by name gives no rows, and nothing says so

- FIXED:  Weather Station Data (`_run_phases`).  A station ID that NOAA's lists have, and whose file holds no value between the dates, was in neither output with no word.  A warning now names such IDs.
- CHECKED:  Movebank Animal Tracks.  An animal that the dataset does not have stops the run with the names it has;  dates that hold no fix give the warning of entry 70, which says so.
- NOT CHECKED:  GBIF (it says "GBIF has no records that match" when the whole request gives none;  one name of several that gives none was not looked at), iNaturalist (a taxon or a place of several asked for that gives nothing), and NAIP (a year asked for that the area lacks).
- FIXED:  the burn severity tools (`split_fire_ids`, `_run`).  A fire ID that the catalog does not hold was passed over:  three IDs, one mistyped, gave "2 MTBS fires match" followed by all three IDs, and no warning (a reviewer's log).  A warning now names the fire IDs that brought no fire.  Fire IDs with a comma between them were read as ONE ID, which found nothing, and the advice that followed was about the size of fires;  commas and spaces now separate IDs as semicolons and line ends do.  STILL SO:  one fire NAME of several that finds nothing is not said.  A fire with no raster was reported before this pass.


## 91. A sign-in that follows a redirection to another server

- FIXED:  GBIF Species Occurrences (`_OwnServerOnly`, `_SIGNED`).  Python follows a redirection of a request by itself and sends the same Authorization header to the address the answer names.  Had GBIF's server ever answered the download request so, the user name and password would have gone to that address, and its answer would have been taken for the download's key.  A request that carries the sign-in now refuses a redirection to another server, or from https to anything else.  (Made with a stand-in server;  never seen at GBIF.)
- KNOWN:  ERA5 Climate Data refuses every redirection of a request that carries the key (`_NoRedirect`).
- CORRECTION:  until the pass of Movebank this entry said that no other Python engine sends a sign-in.  `movebank_account.py` does (the Authorization header of every request to Movebank's own service).
- FIXED:  Movebank Animal Tracks (`movebank_account._OwnServerOnly`).  After a 302 the second local server received the Authorization header (the reviewers' runs).  A redirection to another host, or from https to plain http, is now refused in words, and nothing is fetched.  No such redirection by Movebank is known.
- NOT CHECKED:  the windows' own clients in C# (`GbifClient`, the Movebank window's client, `CopernicusAccount`):  what .NET does with a sign-in on a redirection was not looked at.


## 92. Text cut to a field's length by characters, where a geodatabase counts UTF-16 units

- FIXED:  GBIF Species Occurrences (`_convert`, `cut_utf16`).  A value of 500 characters that holds one emoji is 501 units to a geodatabase:  "Field length exceeded" stopped the whole run, and the records already fetched were lost.  Text is now measured and cut by UTF-16 units, never through the middle of a character.
- FIXED:  iNaturalist Observations (`_write_rows`, through the shared `gbif_occurrences.fit_text`).  Notes of 999 characters and one emoji stopped the run with "Field length exceeded".
- FIXED:  Movebank Animal Tracks (`fit`, through the shared `gbif_occurrences.fit_text`).  A study name of 300 characters raised "Field length exceeded" and the tool ended in its unexpected-error report (the reviewers' run;  no real file with such a value is known).  Text of the standard fields and of the track lines is now cut by UTF-16 units, and a warning counts the values that were cut.
- FIXED:  the burn severity tools (the perimeters of `burn_severity.py` and of `burn_severity_bundle.py`, and the path column of the bundle's summary, through the shared `gbif_occurrences.fit_text`).  In the suite an IRWIN identifier of 40 emoji, which fits its field of 60 by characters, stopped the run with "Field length exceeded";  it is now cut to 30 and counted in the warning.  The loader's places use the same helper and have no check of their own.
- NOT CHECKED:  the other tools that write text they did not make themselves, and what a dBASE table or a shapefile counts (bytes, a third length).


## 93. The pages of a listing are added up with no look at repeats or at the count

- FIXED:  GBIF Species Occurrences (`fetch_search`, `pages_words`).  GBIF's holdings change while the pages of a direct fetch are read:  a record added shifts those after it, so one record comes twice and another is passed over, and pages that end early give fewer than were counted.  Both were written as a finished result.  A record is now kept once, and a warning gives the count, the number that came and the number sent twice, and names the method that gives a fixed set.  (Made with made-up answers;  neither was seen at GBIF.)
- KNOWN:  iNaturalist Observations asks each page for the IDs above the last one it has, so a record cannot come twice, and it warns when fewer came than were counted (entry 35).
- READ, not run:  NAIP Imagery (`PlanetaryComputer.search`).  The pages are followed by the catalog's "next" link until a page has no link or no images, and the catalog gives no count to compare with.  An image listed twice is not looked for:  it would be laid over itself, which changes no cell, and it would be counted twice in the messages.
- NOT CHECKED:  the burn severity catalog and Movebank's listings:  how each reads its pages, and whether a count that does not match what came is said.


## 94. A wait for a provider's job ends at the first question that fails

- FIXED:  GBIF Species Occurrences (`wait_for_download`, `fetch_download_file`).  One 502 or time-out while a download was waited for, perhaps an hour in, ended the run with an error that did not name the download, and trying again asked GBIF for a second download.  The question is now asked again at growing intervals (15, 30, 60 seconds, then every 2 minutes, one request each time) until the longest wait has passed;  the error then names the key and the method that loads it, and says not to request it again.  A file that GBIF cannot send just now is asked for again after a wait, up to five times.
- KNOWN:  ERA5 Climate Data rides out passing failures for up to 10 minutes (Jeff's decision of 25 December 2026).
- NOT CHECKED:  the burn severity bundle and Movebank, wherever a run waits on the provider.


## 95. A rectangle across 180 degrees of longitude

- MEASURED on 25 December 2026, with a rectangle parameter in ArcGIS Pro 3.7:  the parameter itself puts the lesser longitude first, in its value and in its text.  "170 50 -170 60" arrives as -170 to 170;  "170 50 190 60" and "-190 50 -170 60" are kept as typed.  A tool cannot recover what was typed.  It can take a rectangle counted past 180 in its two pieces, and warn of one that is more than 180 degrees wide.
- FIXED:  the shared `gbif_occurrences.study_area_polygons` (the pieces on either side of 180, in degrees and in Web Mercator;  numbers with no coordinate system up to 360) and `wide_rectangle_words`, with the warning in the GBIF run and in the GBIF, iNaturalist and burn severity dialogs.  Before, GBIF was sent a longitude past 180, or the rectangle was refused as "not degrees".  Weather Station Data and ERA5 Climate Data had their own handling already.
- FIXED:  iNaturalist Observations (`boxes_for`, `Query.boxes`, `count`, `fetch`).  A study area on both sides of 180 is asked for in TWO rectangles, one around the polygons on each side, one request after the other, and the run says so.  A single rectangle with its west side greater than its east was not used:  the reviewers' recordings show iNaturalist's COUNT service taking one, and no fetch.  The rectangle typed past 180 is asked for in its two parts and cited "longitude 170 across 180 degrees to -170".
- FIXED, to be compiled:  the iNaturalist window's own count (`INatActions.BoxesOf`, `INatClient.CountAsync`), so that the window does not grey out its button for a request the tool would run.  NOT DONE:  the window's species list and photographs still ask by the one rectangle, and their notes now say so.  NOT CHECKED (needs ArcGIS Pro):  what a window makes of a MAP EXTENT that lies across 180.
- FIXED:  the burn severity tools (`_run`, through `inaturalist_observations.boxes_for`).  A study area on both sides of 180 was asked for as one rectangle from -180 to 180, the whole band of latitude round the world (the suite's reading of the request before the fix).  The catalog is now asked once for each of the two rectangles, a fire that comes in both is kept once, and the run says so.  The run also gives the warning for a rectangle more than 180 degrees wide, which only the dialog gave.  NOT DONE:  the burn severity WINDOW's own list still asks by the one rectangle (`BurnActions.BoxOf`, which is `INatActions.BoxOf`), and a search of the window's stops at 2,000 fires (`BurnClient.Most`).
- NOT CHECKED:  NAIP Imagery and PRISM Climate Data, whose dialogs hold the same lines.


## 96. Advice in an error that fits another method

- FIXED:  GBIF Species Occurrences (`request_download`).  A refusal of the download request itself (429) was reported in the general words for that code, which end "or request a download instead".  The request now has its own words:  wait until a download on the account has finished.
- FIXED:  iNaturalist Observations (`resolve_taxa`):  "Give the scientific name" to someone who gave it (entry 36).
- FIXED:  Movebank Animal Tracks (`cancel_words`, used by the toolbox).  A cancelled run always said that files already fetched stay and are not fetched again.  A study's partly fetched file is removed, and a study is fetched anew at every run.  The words now follow the kind of dataset:  a study, a published dataset, files on disk.
- NOT CHECKED:  the general words each engine has for a status code, read against every place where they can be shown.


## 97. One of a provider's services says "not found", and the tool says the thing does not exist

- FIXED:  GBIF Species Occurrences (`_taxon_by_key`).  On 24 December 2026, from 22:08 to 22:10, GBIF's version 2 taxon service answered 404 for the three keys the reviewers asked it for;  the next morning it answered them.  The look-up only supplies a label and says whether a name is an older one, yet a key so answered, typed or sent by the window, was refused as "not a taxon key in the GBIF backbone taxonomy".  A key that service does not list is now looked up in GBIF's version 1 species service:  the run goes on with a key that service knows as a name of the backbone, with a warning, and only a key that neither knows is refused.  The version 1 answer is read by the field names of GBIF's documentation;  no such answer was seen, and no request was made for one.
- NOT CHECKED:  iNaturalist (a taxon, a place, a project or an observer looked up by ID), Movebank (a study by ID) and the burn severity tools (a fire by ID):  what a 404 from a look-up that only supplies a label does to the run.
- KNOWN by reading:  NAIP Imagery has no look-up that only supplies a label.  Its fault with a 404 was another one (entry 118).


## 98. One method warns of an empty output, and another writes it with no word

- FIXED:  GBIF Species Occurrences (`_load`).  A direct fetch and a requested download warn when nothing matches.  An existing download loaded with a study area that holds none of its records said only "Wrote 0 points".  It now warns, with the reason:  no records in the file, or how many lay outside the study area, had no usable coordinates, or were at latitude 0, longitude 0.
- KNOWN:  iNaturalist Observations has one method, and warns both when nothing matched and when nothing could be written as a point.
- NOT CHECKED:  Load Burn Severity Bundle and Movebank (a kept file loaded again).


## 99. A provider's other file format leaves fields empty, and the help names fewer than there are

- FIXED:  GBIF Species Occurrences (`fields_without_column`;  the help page and the tool's own help).  The help named six fields that GBIF's Simple format leaves empty.  There are nine, and a tenth (the source's name) when GBIF cannot be reached for its titles of the sources.  The run names them from the file's own columns, so the list cannot fall behind the format.
- NOT CHECKED:  Movebank (a plain CSV file) and the burn severity bundle (a product that lacks a layer).


## 100. A list cut at one request's size is shown as the whole

- FIXED, to be compiled:  the GBIF window's tab 5 (`OnRefreshDownloads`).  It asks GBIF for the newest 100 downloads and said "100 downloads on the account" of an account that may have more.  A full list is now called the newest 100.
- KNOWN:  the same window's lists of species and of sources already say "(there are more)".
- NOT CHECKED:  the other windows' lists (Movebank's studies, the burn severity fires, iNaturalist's places).


## 101. A reader left open when a run fails, so the run's temporary file cannot be removed

- FIXED:  iNaturalist Observations (`_run`).  When the writing of the points failed or was cancelled part-way, the reader of the spool file was still open, Windows refused to remove the file, and the refusal was passed over in silence:  the file stayed in the temporary folder (58 KB after a run of the review;  the size of the whole fetch for a long one).  The reader is now closed before the file is removed.  The check failed before the fix and passes after it.
- CHECKED by reading, with no test of its own:  Movebank Animal Tracks.  `download_file` (`movebank_tracks.py`) and `fetch_study` (`movebank_account.py`) write through a `with` block, which has closed the file before the `.part` file is removed.
- NOT CHECKED:  every other `os.remove` of a working file inside a `finally` or after an `except OSError: pass`, wherever a generator, a cursor or a dataset may still hold the file:  the downloads of GBIF, the bundles of the burn severity tools, the tiles of NAIP.  The test:  make the step that reads the file fail part-way, and look for the file afterwards.


## 102. A window's choice is dropped in silence when the map changes

- FIXED, to be compiled:  the iNaturalist window (`RefreshAreasAsync`, `ShowAreaNote`).  When another map became active, or the chosen layer was removed, the study area went back to "No study area" with no word but the small note under the box.  The note and the status line now name the study area that is no longer in the map, until one is chosen again.
- FIXED, to be compiled:  the GBIF window and the burn severity window (`RefreshAreasAsync`, `ShowAreaNote` of each).  When the chosen layer was no longer in the active map, the GBIF window went to the layer selected in the Contents pane, or to the map's extent, and the burn severity window to "No study area", with no word.  The note under the box now names the study area that is no longer in the active map, until the user chooses again.
- FIXED, to be compiled:  the Movebank window (`OnAreaDropDown`).  When the kept study area is no longer listed, the window says which study area is not in the active map, and searches the studies again without it.
- LEFT FOR JEFF:  whether a window should take the study area back when its map is active again.


## 103. A window's count is worded as exact when it is for a larger rectangle

- FIXED, to be compiled:  the iNaturalist window (`WhereWords`, three places).  The words "in the rectangle around the study area" were added only for a layer.  For the extent of a map in a projected coordinate system the count is for the longitude-latitude rectangle around the extent, and the tool then cuts (the reviewers' run:  70 matched, 69 written).  The count, the species list and the photographs now say so.
- NOT CHECKED:  the burn severity and Movebank windows, which take their rectangle from the same code (`INatActions.BoxOf`).


## 104. A citation or a summary names less than was asked for

- FIXED:  iNaturalist Observations (`citation`, `_run`).  With a place and a study area together the citation named the place alone;  a rectangle given as the study area was cited and recorded as "a rectangle", with its numbers only in a message of the run.  The citation now reads "from the polygons of X within Arizona, US", and a rectangle carries its longitudes and latitudes into the citation and the metadata.
- FIXED:  Movebank Animal Tracks.  The metadata's summary did not name the animals or the dates asked for (entry 107).  The engine takes no study area.
- NOT CHECKED:  what the metadata of GBIF, NAIP, the burn severity tools and Weather Station Data record of a rectangle given as the study area, and of two limits given together.


## 105. A look-up kept so as to ask once is never satisfied

- FIXED:  iNaturalist Observations (`lineages`).  A taxon was asked about unless every one of its ancestors was known, and an ancestor became known only when an answer named it.  The root of iNaturalist's taxonomy (id 48460 in the reviewers' recordings) is in every list of ancestors and in no answer, so every taxon was asked about:  4 requests for 92 taxa where 3 would do.  An ancestor that has been asked about is now known, named or not.
- NOT CHECKED:  the other look-ups that keep what they have learned so as not to ask twice (GBIF's names of the sources, Movebank's studies, the stations of Weather Station Data):  is there a case that is never marked as learned?


## 106. A built-in example whose title promises more than its code gives

- FIXED:  iNaturalist Observations (the sidecar's second example, "Every mammal observation in a study area, whatever its grade").  It does not pass `exclude_captive`, which is checked by default, so captive animals are left out.  The page's copy of the example said so;  the built-in help now does too.
- NOT CHECKED:  the examples of the other sidecars, each read against the tool's defaults.


## 107. A count or a date in a message or the metadata that is of the whole source, not of what was written

- FIXED:  Movebank Animal Tracks (`_run`).  The metadata's summary gave the counts and dates of the first pass over the files:  points of 2 animals over 10 days were summarized as "18 location fixes of 9 animals, 2008-03-17 to 2010-05-19" (the reviewers' run).  The warning about fixes flagged as outliers counted every flagged fix of the files:  with one animal asked for it said that 4 flagged fixes were included, and the output held none.  Both now count what was written:  the fixes, the animals they belong to, their first and last dates, and the flagged fixes among them.  The summary also names the animals and the dates asked for.
- FIXED:  NAIP Imagery (`Mosaic.settle`, `Mosaic.gave`, `build`, `_run`).  The days, the names, the states and the UTM zones in the messages and the metadata were those of every image the catalog listed for the rectangle around the study area, also of an image beside the polygons or wholly under a later image.  They are now of the images that gave cells to the raster.  The source that sends tiles cannot tell which image a cell came from:  its dates are still those of its catalog's rows for the rectangle, and the help says so.
- CHECKED by reading:  the burn severity tools.  The count of fires in the messages is of the fires left after the test against the study area's polygons and after the map IDs, and the acres are summed over the rows written.  The counts of rasters were not read.  The list of fire IDs that follows the count is the IDs asked for;  a warning now names those that brought no fire (entry 90).
- NOT CHECKED:  every count, span of dates or list of names in the other tools' messages and metadata that is gathered before a filter or a cut:  GBIF and iNaturalist (records fetched, against records written after the cut to the polygons) and Weather Station Data (stations found, against stations written).  The test:  a run whose filter leaves out most of the source, and every number of the report and the metadata compared with the output.


## 108. Records of different sources joined on an identifier alone

- FIXED:  Movebank Animal Tracks (`Scan.by_study`, `Scan.shared`).  An animal was known by its identifier alone, so two studies in one folder that each have an animal "1" gave one track line:  an owl and a stork became one line of 8 fixes and 56,632 km, labelled as the owl (the reviewers' run).  An identifier that occurs in more than one study now gives one line for each study, with no sex and no life stage (the reference data do not name the study of the animal they describe), and a warning names the identifiers.  This changes what a released tool writes for such files.
- LEFT FOR JEFF:  a README in a folder is credited to every file in the folder.  In the reviewers' run a made-up wolf file beside the owl dataset got the owls' citation and terms.  Using the README beside the files is the documented design;  what is missing is a look at whether the README names the file.
- NOT CHECKED:  every other join on a key that is unique only inside one source:  the ID field of the features in the three summary tools (two features with one ID), the burn severity catalog's fire names (entry 43).  Weather Station Data joins on NOAA's own station ID, by Jeff's rule.


## 109. A column of text typed as numbers, so that its values change

- FIXED:  Movebank Animal Tracks (`_whole`, `_decimal`, `extra_fields`).  A column became a number field when every value looked like a number.  In the reviewers' runs "00123" and "0045" were written as 123 and 45, "12E3" as 12000.0, "+5" as 5, and a number of 20 digits beside "1.5" as 1.2345678901234567e+19, while the help said "so nothing is lost".  A column is now a number field only when the field holds every value exactly as the file writes it:  no leading zeros, no plus sign, no exponent, whole numbers of 9 digits at most, decimal numbers of 15 significant digits at most.  Anything else is text.  This changes the field type of such columns in a released tool.
- NOT CHECKED:  every other place where text from a provider's file or a user's table is typed by a look at its values.  The test:  codes with leading zeros, a plus sign, an exponent, and a number of more than 15 digits.


## 110. A date field that rounds a fraction of a second up, into the next second or the next day

- FIXED:  Movebank Animal Tracks (`timestamp`, `first_fix`, `last_fix`).  A geodatabase rounds a time's fraction to the nearest second:  00:00:59.500 was written as 00:01:00 and 00:00:00.998 as 00:00:01 (the reviewers' run), and a fix at 23:59:59.600 goes to the next day (the suite's check).  The fraction is now dropped before the value is written, and `timestamp_text` keeps it.  The page said that the field holds the exact time.
- NOT CHECKED:  the other date fields that are written from times with a fraction:  the event and observation times of GBIF and iNaturalist, the hours of Weather Station Data, the time columns of the summary tables.  The test:  a time of 23:59:59.6, read back from the output.


## 111. A look-up table that could not be read, and its codes left out or written with no word

- FIXED:  Movebank Animal Tracks (`fetch_study`).  Movebank sends a fix with a number for its kind of sensor, and the names come from a second request.  When that request failed (503 in the reviewers' stand-in run) the study loaded with `sensor_type` empty on every point and line, with no warning, and the kept data file had the same gap.  The numbers are now written, a warning says that the table could not be read, and a 429 stops the run.
- RELATED:  entry 38 (a second, smaller request whose failure throws the long one away) is the opposite fault.
- NOT CHECKED:  the other helper look-ups whose failure is passed over:  GBIF's names of the sources, iNaturalist's lineages and places, the station details of Weather Station Data.  The test:  the look-up alone answers 503, and the output and the messages are read.


## 112. A statement of what is never written, which is untrue of a part

- FIXED (words):  Movebank Animal Tracks.  The page's paragraph on signing in, the sign-in window and the built-in help said that the sign-in is never written to a report, a file or the metadata.  The password is in none of them;  the user name is in the messages, in the README the tool writes for a study and in the metadata of both outputs (the reviewers' runs with made-up accounts), as the page's "What is kept, and what is recorded" says.  The three texts now speak of the password and of the user name apart.  The window's text waits for a build.
- LEFT FOR JEFF:  whether the user name should stay in metadata that travels with data that are shared.
- RELATED:  entry 42 (a parameter that holds private text).
- NOT CHECKED:  the same promise wherever a window or a page makes it:  the GBIF sign-in, the Copernicus key of ERA5 Climate Data, the burn severity bundle's e-mail address (removed from the metadata by Jeff's decision, entry 42).  The test:  a run with a made-up account, and a search of the messages, the metadata, the history and every file written for each part of the sign-in.


## 113. An answer cut off while it is read, which no handler catches

- FIXED:  Movebank Animal Tracks (`_json`, `Session.get`).  `IncompleteRead` and `ConnectionResetError`, raised while an answer is read and not when the request is opened, passed both handlers, were not tried again, and ended in the unexpected-error report (the reviewers' runs).  Nothing was lost;  the run ended with the wrong message.  They are now tried again, and said in words after the last try.
- KNOWN:  NAIP Imagery.  `PlanetaryComputer._open` and `NationalMap.newest` and `read_tile` catch `http.client.HTTPException` and `OSError` around the whole read, and the suite has "cut" checks for the catalog, the token, The National Map's catalog and a tile, and "cut stream" checks for all of them but the token.
- NOT CHECKED:  for each other engine, whether every reader of JSON or text catches `http.client.HTTPException` and `OSError` from `read()`, and whether its suite has the "cut" check that the standing rule asks for.


## 114. Text the user typed, sent to a search that reads some characters as commands

- FIXED (the words only):  Movebank Animal Tracks (`search`;  C# `MovebankClient.GetAsync`, to be compiled).  The typed text goes to the repository's search as its query, only URL-escaped.  A reviewer's captured answers:  an unpaired bracket or quotation mark gets HTTP 422, and a dataset title pasted whole ("Data from: Study ...") finds 0.  A 422 on a search is now said in words that can be acted on, and is not asked again.
- LEFT FOR JEFF:  to escape those characters before the text is sent.  It cannot be proven without a few small live searches, which need his word.
- CONFIRMED, help only:  the burn severity tools' search by fire name (`catalog_filter`;  C# `BurnClient.Filter`).  The typed name goes into the catalog's ILIKE pattern with only its quotation marks doubled, so `%` and `_` act as wildcards:  `%` found all 5 fires of an area, and `M_SEUM` found MUSEUM (a reviewer's log).  The help of the three tools now says so.  LEFT FOR JEFF:  to escape the two characters, which needs a small live search of the catalog to learn the escape it takes.
- NOT CHECKED:  the name searches of GBIF and iNaturalist, and NAIP.  The test:  a name with an apostrophe, a bracket, a quotation mark and a percent sign.


## 115. A line cut at the 180th meridian at a point on the straight line in degrees

- FIXED:  Movebank Animal Tracks (`_split_dateline`, `_meridian_latitude`).  The cut point was put where the straight line in degrees between the two fixes meets the meridian.  For a long step, from 170 E 70 N to 150 W 60 N, `length_km` was 2167.11 against 2134.26 km of geodesic between the fixes (the reviewers' run:  1.54 per cent more).  The cut is now where the great circle through the two fixes meets the meridian;  the suite's check has the length within 0.05 per cent of the geodesic.  With it:  two fixes in a row at exactly 180 and exactly -180 gave two parts that each span 360 degrees of longitude, and now give two short parts.
- RELATED:  entries 32 and 95 (rectangles across the meridian).
- NOT CHECKED:  whether any other tool cuts a polyline or a polygon at the meridian.  None was searched for.


## 116. A window's button left disabled after a request that failed

- FIXED, to be compiled:  the Movebank window (`SearchPageAsync`).  "Show more" raises the page number and is disabled while the request runs;  the branch for a failed request only wrote the error, so the button stayed disabled and the rest of the list needed a new search.  The page number is now put back and the button enabled again.  It was read, not run.
- NOT CHECKED:  every control of the other windows that is disabled before an `await` and enabled again only when the request succeeds (the lists and the "more" buttons of the GBIF, iNaturalist and burn severity windows).


## 117. A message that points to a file the dataset does not have

- FIXED:  Movebank Animal Tracks (`_run`).  For a published dataset of one data file and no README the report said that the original files are kept, "the data, the README, which describes the study and its terms of use", and told the user to read the README;  the folder held the data file only (the judging's offline run).  The README is now named only when there is one;  with none, the report says so and gives the address of the dataset's page.
- RELATED:  entry 49 (a message that says something was done, when the call that does it may have failed).
- NOT CHECKED:  the messages of the other tools that name a side file as kept or written (a layer file beside an output, a citation file, the metadata files of a burn severity bundle).  The test:  a run in which the side file is not made, read against the messages.


## 118. A failed open that a library remembers, so that the tool's next tries ask nobody

- FIXED:  NAIP Imagery (`_forget_failed_opens`, `_read_layers`).  GDAL's `/vsicurl` remembers an address that failed to open.  The tool's second and third tries of an image whose first request was answered 403 or 404 were answered from that memory:  the server was asked once, and the run failed as "broke off three times at the same place" after its own waits (the suite's count before the fix, and a reviewer's script on a local server).  After a 429 a second run in the same process failed with no request at all, until the token and with it the address changed (a reviewer's log).  What GDAL remembers of the web is now dropped after every read that failed (`gdal.VSICurlClearCache()`).  The suite reads an image through `/vsicurl` from the stand-in:  a first answer of 404 is followed by a real second request, and an address that failed is read by the next build.
- RELATED:  entry 105 (a look-up kept so as to ask once is never satisfied).
- KNOWN:  no other engine opens a web address through GDAL (the word `vsicurl` is in `naip_imagery.py` alone).
- NOT CHECKED:  the other things that a library or an engine keeps for a session after a failure:  a kept sign-in or token that was refused, a kept list that came back empty.  The test:  a first run against a server that fails, then a second run in the same process against one that answers.


## 119. A round corner made of a fixed number of straight pieces, which falls short of the distance

- FIXED:  NAIP Imagery (`buffer_pieces`, `_Clip`).  The distance around polygons was laid out with 12 straight pieces to a quarter circle whatever the distance, so at a corner the line lay inside the true one by 0.21 per cent of the distance at the middle of a piece.  With 300 m around a square of 100 m and cells of 0.6 m, 2,268 cells within the distance were set to NoData, the farthest 0.63 m inside it (the judging's count, and the suite's before the fix).  The pieces are now as many as keep the line within a quarter of a cell of the true one, 720 at the most.
- NOT CHECKED:  the other places where a distance around a shape decides which cells or points are kept:  the `buffer` of an `arcpy` geometry in `cartography_tools.py` 135, `bottleneck_analysis.py` 485, `patch_analysis.py` 997 and `random_points.py` 255.  None was read closely or measured.  The test:  the cells or points within the distance of a corner, counted against the true circle.


## 120. A bound in the code that neither the help nor the owner's decision has

- FIXED:  NAIP Imagery (`is_mean`;  `Mosaic._view`, `cells_read`, `mean_rows`, `metadata_parts`).  Jeff's decision of 3 December 2026 and the help say that a larger cell is the mean of the imagery's own cells it covers.  The code made means only from 1.5 times the imagery's cell size on, and interpolated below that:  at 0.75, 0.8 and 0.89 m from 0.6 m the cells lay 6 to 12 of 255 from the true mean on average (the judging's measure on an image of noise).  On the suite's own image of noise, at 0.75 m, the largest difference from the true mean was 60.8 before the fix and no more than 0.5 after it.  The mean is now made at every larger cell size.  This changes what a released tool writes at cell sizes between 1 and 1.5 times the imagery's own.
- CHECKED:  the burn severity tools.  Of the numbers at the top of `burn_severity.py`, the 500 fires of a bundle request and the 5 failures in a row were in the help.  The 60 characters of a raster's name and the five minutes of the longest wait were not, and are now.  NOT CHECKED:  the one page of 500 fires that `fires_holding` reads, and the 2,000 fires of the window's list.
- NOT CHECKED:  the other numbers in the engines that switch a method on or off and are in no help page.  None was searched for.  The test:  for each such number, a run just below it and a run just above it, read against the help.


## 121. A statement about the output that is written from a constant, with nothing checked

- FIXED:  NAIP Imagery (`build`, `NEAREST_NOTE`, `NEAREST_SUMMARY`).  For the source that sends tiles the list of methods was the constant "own", so every run said "The cells are the imagery's own:  nothing was resampled", in the messages and in the metadata.  The tool asks that service for the value of the imagery's nearest cell and cannot see where the service's own cells lie:  a reviewer's stand-in, which samples as the tool asks, gave a raster 0.333 of a cell off the image's rows under that sentence.  The run now says what is known:  cells of the imagery's own size, each with the value of the nearest cell, which can move values by up to half a cell.  The real service was not asked.
- RELATED:  entry 49 (a message that says something was done, when the call that does it may have failed) and entry 45 (a cut from a provider's mosaic, labelled as one record's own data).
- NOT CHECKED:  the sentences of the other tools that say something was NOT done ("nothing was resampled", "no value was changed", "no record was left out").  The test:  each such sentence traced to what sets it.


## 122. A secret taken out of a message by a pattern that misses one of its forms

- FIXED:  NAIP Imagery (`PlanetaryComputer.scrub`).  The token the tool holds is removed from a message by its own text, and any other signed address by a pattern.  The pattern wanted a plain character first, so a signature that begins with an encoded character ("%2B", "%2F") stayed in the text when its token was not the one held.  The pattern now takes an encoded character anywhere in the value.
- RELATED:  entry 33 (a stored secret quoted whole in an error) and entry 42 (private text written to the metadata, the history, the messages and the error report).
- CHECKED:  the burn severity tools take nothing out by a pattern:  the address is in no message that the tool words itself.  The gap was the portal's own words (entry 127).
- NOT CHECKED:  `era5_climate.py` `_scrub` (the Copernicus key), and whatever removes a sign-in from the messages of Movebank Animal Tracks:  each with the secret URL-encoded, at the start of a line, and in a second form that the tool does not hold.


## 123. A reader that gives "no value" as 0

- FIXED:  Load Burn Severity Bundle (`empty_numbers`, `facts_of`).  A bundle's perimeter is a shapefile, and arcpy's cursor gives an empty dBASE number as 0.  Six numbers that the bundles of the review leave empty were written as 0:  the dNBR standard deviation of the Schultz fire of 2010, four thresholds of RAVG's Museum fire and the greenness threshold of BAER's (the judging's count;  on 25 December 2026 the same six were empty when the 16 perimeters of the reviewers' kept bundles were read with GDAL).  GDAL tells an empty number from 0, so the tool now asks it which numbers are empty and writes them empty.  The suite empties three numbers of its own bundle and keeps one that is truly 0.
- NOT CHECKED:  every other place where a tool reads the numbers of a shapefile or of a dBASE table with an arcpy cursor and writes or summarizes them:  the features given to the three summary tools, and the tables given to the statistics tools and to Attribute Summary.  An empty number would arrive there as 0.  The test:  a shapefile with one number emptied by GDAL, run through each tool.


## 124. A provider's second mark for "no value", which the code does not know

- FIXED:  the burn severity tools (the perimeters of `burn_severity.py` and of `burn_severity_bundle.py`).  The code emptied a number of 9999 or more.  The catalog also has 999 in the thresholds:  BAER's Haywire fire of 2022 was written with a high threshold of 999 and a greenness threshold of 999, and the Tunnel and Pipeline fires with a greenness threshold of 999 (a reviewer's kept output).  A threshold of 999 or -999 is now left empty, in both tools.  In the 16 perimeters of the reviewers' kept bundles the thresholds hold 9999 and no 999;  the loader takes both.
- LEFT FOR JEFF:  three thresholds of 0 in hundreds of RAVG and BAER rows, and acres of 0, 9,999 and 999,999 (Clear Lake 2006 has 999,999 acres in the catalog, and its perimeter encloses about 553:  the judging's reading of a reviewer's captured output).  The field's definition says that the acres are as the program reports them, so whether they become empty is his choice.
- NOT CHECKED:  the marks of the other providers against the ones each engine knows:  the missing-value marks of NOAA's station files, the fill values of PRISM's grids and of ERA5's files, and an empty text against a word such as "NA" or "null" in the files of GBIF, iNaturalist and Movebank.  The test:  the distinct values of each number column of a kept file, read for values that repeat at the edge of the range.


## 125. A name cut at its end, which loses the part that tells the outputs apart

- FIXED:  the burn severity tools (`raster_name`).  A raster's name is the program, the fire's name, the year and the product, and a name of more than 60 characters was cut at its end.  For a fire with a long name the product went, or the year and the product, and the rasters of the fire were told apart only by `_2` to `_7` (a reviewer's run of a bundle of seven rasters).  The fire's name is now what is shortened.  This changes the names of the rasters of a fire whose plain name is longer than 60 characters, so a later run does not replace the rasters that an earlier version wrote for such a fire.
- NOT CHECKED:  the other names that are put together and then cut:  the field names cut to the 10 characters of a dBASE table in the summary tools, and the folder and file names of Movebank Animal Tracks and of NAIP Imagery.  The test:  two outputs whose names differ only after the cut.


## 126. The files of two folders read as one thing, because their names give the same key

- FIXED:  Load Burn Severity Bundle (`find_fires`, `find_unread`).  A folder that held a fire's bundle in the UTM projection and in Albers was read as ONE fire.  Each file of the second folder took the place of its namesake, 3 of the 6 rasters were loaded, under names with a date in them, and the warning said that the other folder held "no raster or perimeter it can read" while it listed three .tif files and a .shp there (a reviewer's run).  A fire that is in two folders with files of the same names is now read from one of them, the folder with the most files the tool reads or the first by name, and a warning names the folder that was not loaded.
- NOT CHECKED:  the other tools that walk a folder and key what they find by a name:  the kept grids of PRISM Climate Data and what Summarize PRISM Data reads of a folder with subfolders, the kept station files of Weather Station Data, and the kept files of Movebank Animal Tracks.  The test:  the same file in two subfolders, with different contents, and a look at which one is used and whether anything says so.


## 127. A provider's own words put into a message, with what the user typed in them

- FIXED:  the burn severity tools (`without_address`, `request_bundles`).  The e-mail address for the bundles is never printed (entry 42).  When the portal did not take the request, its own answer went into the warning as it came, so an answer that repeats the address would have printed it.  Found on 25 December 2026 while the tool was read for entry 122;  no such answer of the portal's was seen.  The address is now taken out of the portal's words as typed, in any case and URL-encoded, and when the place after the @ is still there the words are not shown at all.
- RELATED:  entries 33, 42 and 122.
- NOT CHECKED:  the other messages that quote a server's answer to a request that carried a secret or a private value:  the sign-ins of Movebank Animal Tracks and of GBIF, and the Copernicus key of ERA5 Climate Data.  The test:  a stand-in whose refusal repeats what it was sent, and a search of the run's messages.


## 128. A second layout of a provider's files, taken for the one the tool already knew

- FIXED, 26 December 2026 (Jeff's own run in Pro, after the reviews):  Load Burn Severity Bundle (`find_dated`, `dated_attributes`, `BA4_CLASSES`).  The bundle the portal sent for the Initial assessment of the Prisoner Lake fire of 2012 (RAVG;  the catalog marks the assessment "nonstandard") names its files by the fire's ID and the dates of the two satellite images (`mt4753011314920120730_20110813_20120916_rdndvi_ba7.tif`), with no program name and no map ID.  It holds GeoTIFFs with cells of 20 meters in Albers, its perimeter as `..._burn_bndy.shp`, and a text file, `..._ravg_metadata.txt`, that lists every raster and its classes.  The tool took it for BAER's older form.  It said the bundle held ERDAS Imagine files, the first classification (BARC) and no perimeter;  it took the perimeter from the catalog;  it named the rasters by their files (`RAVG_PRISONER_L_2012_mt4753011314920120730_rdndvi_ba4_raster`);  and it gave the four class rasters no class names.  Such a bundle is now read like any other:  its own perimeter, the rasters under their product names (`RAVG_PRISONER_LAKE_2012_rdndvi_ba7`), the classes named, and no request to the catalog.  New to the tool from the bundle's own metadata file:  basal area loss in four classes (`ba4`), dNDVI and RdNDVI, and the seven classes with class 9 for cells that could not be assessed (`ba7_unmappable`;  no such file was seen).  The perimeter's map ID is empty, and its assessment is read from the metadata file.
- FIXED with it:  the words about BARC and Imagine files are now said of BAER's older fires only, and a fire of another program whose files are not named as the portal names them gets words of its own.  "1 of the fire came in the portal's older form" is now "The fire came in the portal's older form".
- FIXED with it:  for a fire in the older form the catalog is asked for the perimeter, and a fire the catalog lists twice (Initial and Extended) got the first row's perimeter without a word.  A warning now names the assessments the catalog lists and says whose perimeter was taken.  The two assessments of the Prisoner Lake fire have perimeters of 5,526 and 3,641 acres.
- FIXED with it:  MTBS, RAVG and BAER Burn Severity.  A fire asked for by one of its assessments (a fire ID, a colon and a map ID) was told only in the raster's metadata that the image service does not say which assessment its cells show.  The message that the other assessment was left out now says it too, when rasters are fetched.
- SEEN, not changed:  the image service's three rasters for this fire against the bundle's Initial rasters, brought onto the same cells.  They agree in 87 to 89 percent of the cells, the class shares differ by less than 0.3 of a percentage point, and the service has cells over the whole Initial perimeter.  That fits the Initial assessment and does not prove it:  the Extended bundle was not looked at.
- NOT CHECKED:  whether the other 64 RAVG assessments that the catalog marks "nonstandard" come in this layout (65 of 1,789 rows in the reviewers' copy of the catalog, all of them Initial, all with thresholds of 0), and whether MTBS has such bundles.  No request was made to find out.
- THE SAME FAULT ELSEWHERE, NOT CHECKED:  a tool that falls back to "the other layout" for anything it does not know says the other layout's words of it.  The places to look:  what Summarize PRISM Data says of a folder whose files are not named as PRISM names them, and what Movebank Animal Tracks says of a file that is not the usual CSV.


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
| ERA5 Climate Data | Done on 25 December 2026 (entries 58 to 66).  The window's two parts wait for a build.  Left for Jeff:  the cells centered on the 180th meridian taken automatically (one request);  the reason of a failed request (not judged);  About Online Datasets (at the release) |
| Summarize ERA5 Data for Features | Done on 25 December 2026 (entries 67 to 75).  The file round the globe at the 180th meridian was already put right by entry 32.  Left for Jeff:  a month of a file of months counts by its first day (now said in the help);  bilinear interpolation gives a point up to half a cell beyond the file's edge the edge cells' values, in Summarize PRISM Data too;  a cell center exactly on a polygon's edge;  a count of time steps for each variable;  an output table given as the path of a geodatabase;  whether the steadiness has no standard deviation of the cells on purpose |
| Summarize PRISM Data for Features | Done on 25 December 2026 (entries 77 to 81, and the parts of 67 to 74 that are its own).  Help only:  a line break in a .csv cell is written as a space;  `N_Provis` is empty where a grid's name does not tell;  ArcGIS removes an existing table before a run that then fails.  Left for Jeff:  bilinear interpolation at the data's edge (with Summarize ERA5 Data);  grids of the All networks and the Long-term networks datasets mixed across variables, with nothing said;  an average across the years asked for with the whole span, from a script, dropped in silence |
| Weather Station Data | Done on 25 December 2026 (entries 82 to 90, and entry 72).  The dialog's refusal of a layer with no coordinate system is to be tried in Pro.  Left for Jeff:  a failed run after ArcGIS has removed outputs of the same names;  the window replaces outputs without asking;  an ID whose two lists place it on either side of the area's edge;  built days replace the lesser elements of a daily record;  the window has no box for the largest download;  a built day is named for the day its total ends (a design question);  monthly snowfall with totals of several days (not judged:  one small request to NOAA would settle it) |
| GBIF Species Occurrences | Done on 25 December 2026 (entries 91 to 100, and entries 82 and 84).  The window's two parts (the 400-vertex rule and the note of tab 5) wait for a build.  Left for Jeff:  the Media attached field holds GBIF's own list from a download and StillImage or nothing from a fetch (to make them the same changes what a released tool writes);  the species service's answer was coded from GBIF's documentation, with no answer seen;  a failed run after ArcGIS has removed the output of the same name (now said in the help;  to write under another name and swap is his choice);  one name of several that gives no records is still not said (entry 90) |
| iNaturalist Observations | Done on 25 December 2026 (entries 101 to 106, and entries 2, 36, 72, 82, 88, 92, 95 and 96).  The window's parts (the study area that is no longer in the map, the wording of the counts, the count by two rectangles) wait for a build.  Left for Jeff:  the limit of 2,000,000 lets a run at the very top make a little more than 10,000 requests;  closing the window cancels a run without asking;  with a polygon study area an obscured observation is kept or left out by its random public point (a message could count them);  `scientificName` holds the observer's own words where there is no taxon (now said in its definition;  to leave it empty changes what a released tool writes);  the help does not yet say that a search by place uses the hidden true coordinates and passes over private observations (the judging has it from a search extract;  iNaturalist's help article was not read);  the window's species list and photographs for a study area across 180 |
| Movebank Animal Tracks | Done on 25 December 2026 (entries 107 to 117, and entries 2, 4, 10, 22, 25, 31, 48, 60, 70, 82, 84, 88, 90, 91, 92, 96, 101, 102 and 104).  The window's parts (Show more after a failed request, every related publication, the study area that is no longer in the map, the sign-in window's words, the words for 429 and 422) wait for a build.  Left for Jeff:  a README in a folder is credited to every file in the folder;  files without locations (light levels, acceleration) are fetched whole before they are found to hold no fixes;  whether the account's user name should stay in the metadata;  escaping the search text (needs a few live searches);  changes to what a released tool writes:  columns of codes are now text, the date fields drop the fraction of a second, an identifier shared by studies gives a line for each study |
| NAIP Imagery | Done on 25 December 2026 (entries 118 to 122, and entries 48, 54, 70, 82, 84, 93, 97, 107 and 113).  Left for Jeff:  a cell of 0 in all four bands of a later image is laid over an earlier image's values (the help states it, with its reason);  whether Newest should prefer a year that covers the study area (his ruling of 3 December 2026 stands);  whether The National Map's catalog holds a four-band image that is not NAIP (one request, at his word);  GDAL's own three further requests after a 429 at the image store, and the seven requests for a tile that The National Map answers with a 5xx;  the dialog's `years_at` (older, waiting).  Changes to what a released tool writes:  cells between 1 and 1.5 times the imagery's cell size are now means (his decision B of 3 December 2026) |
| MTBS, RAVG and BAER Burn Severity; Load Burn Severity Bundle | Done on 25 December 2026 (entries 123 to 127, and entries 48, 54, 72, 82, 90, 92, 95, 102, 107, 114, 120 and 122).  The windows' parts (a map ID of 0 kept apart from no map ID;  the study area that is no longer in the map, in the burn severity and the GBIF windows) wait for a build.  Left for Jeff:  cells of dNBR 0 inside the perimeter are counted as no data in the bundle's summary (Schultz 2010:  140 such cells, and a mean of 299.218 without them against 298.550 with them);  the bundle's summary table has no map ID (to add one changes a released tool's table);  the Referer of the bundle request;  acres of 9,999 and 999,999 (thresholds of 0 and acres of 0 are ANSWERED, Jeff, 26 December 2026:  "Do not convert any values from 0 to empty";  they stay as the catalog gives them);  escaping `%` and `_` in a fire name (needs a small live search);  the window's list for a study area across 180.  Changes to what a released tool writes:  the names of the rasters of a fire whose plain name is longer than 60 characters;  a threshold of 999, and a number that a bundle leaves empty, are now empty;  perimeters of a bundle are refused inside a feature dataset;  a RAVG bundle with files named by the fire's ID and two dates is now read as a bundle, with its own perimeter and other raster names (entry 128, 26 December 2026) |
