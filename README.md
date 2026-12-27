# TopoTool v2.1 — Global Topographic and Wetness Analysis

**Streamlit application developer:** [Mohammad Shaito, Ph.D.](https://sites.google.com/view/mohammad-shaito) · Version 2.1.0

A browser-based GIS screening application that combines the convenience of [TopoTool v1.1.9](https://topotool.streamlit.app/) with the configurable terrain workflow of [CT-TWI TopoTool](https://ct-twi-topotool.streamlit.app/).

The research workflow is adapted from the [H2I Lab TopoTool notebook](https://tinyurl.com/CT-TWITool), **Topography_v2_Global_updated11.17.2026.ipynb**. Original notebook developers: Qianjin Zheng, Shihab Uddin and Adnan Rajib, Hydrology and Hydroinformatics Innovation (H2I) Lab, The University of Texas at Arlington. [H2I Lab](https://www.adnanrajib.com).

The shared FPLUC-style academic header uses the developer-supplied, linked CSE@UTA logo for the developer’s PhD background and the linked UTA Civil Engineering signature for the original H2I Lab research affiliation. Both preserve their full original artwork and adapt to available column width; each opens its official department website in a new tab. See [branding assets and provenance](assets/branding/README.md). This update is display-only. When updating an existing repository, copy app.py, academic_branding.py, and the complete assets/branding directory together (and the updated tests/documentation if desired). Do not overwrite local credentials.

## What's new in v2.1

After inspecting the original v1.1.9 project archive, this release restores automatic building-provider selection, the explicit terrain-only override, map navigation independent of AOI selection, and the developer profile / mobile guidance. It retains the v2.0 scientific improvements and incorporates the latest v2.0 layout changes: linked developer and research credits directly below the title, and a collapsed **About and how to use TopoTool** guide.

- Offline, worldwide city/town search with country/territory filters and disambiguation; no geocoding API key or live geocoding service.
- Browser-based current location, **only after the user clicks the button and grants permission**.
- Editable 1 km × 1 km initial study area (adjustable from 0.25 to 10 km per side), map drawing, custom coordinates, and polygon shapefile/GeoJSON upload.
- Fixed 30 m UTM grid, online terrain mosaic, uploaded elevation GeoTIFF, and synthetic demonstration.
- Configurable routing buffer and minimum TWI slope; standard TWI convention matches v1.1.9's exported formula.
- Optional, explicitly labeled legacy CT-TWI equation for continuity with older notebook-derived studies.
- Automatic U.S./Google footprint selection, explicit source options, and a terrain-only override. The initial selection is None to avoid unsolicited large data downloads.
- Interactive maps, PDF/PNG figures, summary CSV, run metadata, complete GIS ZIP, and individual file downloads.
- Numbered notebook-style steps and comments throughout the Python code.

## 1. Project files

| File | Purpose |
|---|---|
| `app.py` | Streamlit entry point and interactive interface |
| `topotool.py` | Scientific calculations, data-source adapters, map generation and exports |
| `location_tools.py` | Offline GeoNames lookup, geodesic bounds and local browser-location component |
| `county_catalog.csv` | 3,108 U.S. state/county archive records; all URLs match the supplied original project |
| `requirements.txt` | Pinned Python dependencies, including GeoNamesCache 3.0.2 |
| `.streamlit/config.toml` | Theme and 100 MB individual upload limit |
| `.python-version` | Python 3.12 for compatible local environment managers (select Python 3.12 explicitly on Cloud) |
| `tests/` | Scientific, location, export and Streamlit integration tests |
| `VALIDATION.md` | Actual v2.1 test results and remaining limitations |

## 2. Run locally

Use **Python 3.12** (tested on Python 3.12.16). From the extracted project folder:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

On Windows PowerShell, activate with `.venv\Scripts\Activate.ps1`. Open the URL reported by Streamlit (usually http://localhost:8501). Do not insert notebook `!pip` commands into the Python scripts. No extra GDAL CLI, TensorFlow, Colab, Earth Engine project or API key is needed.

## 3. GitHub Desktop and Streamlit Cloud deployment

**Recommended: deploy v2.1 in a separate GitHub repository first.** This preserves all existing public applications, including [TopoTool v2.0](https://topotool-v2.streamlit.app/), until the new version has been tested on Streamlit Cloud.

1. Download and extract the project ZIP.
2. Open **GitHub Desktop → File → New Repository**. Name it `TopoTool-v2-1` and choose a local folder. Create it.
3. Copy all extracted project files into the repository root. On macOS, press **Command + Shift + .** in Finder to show hidden items, including `.streamlit`, `.gitignore` and `.python-version`. The root must contain `app.py`, `topotool.py`, `location_tools.py`, `requirements.txt`, the catalog, and the hidden settings folder. Do not copy the ZIP or create an extra nested project directory.
4. In GitHub Desktop, check the changed files. Add:
   - **Summary:** `Release TopoTool v2.1.0 with automatic building selection and updated help`
   - **Description:** `Combine the original TopoTool interface with buffered D8 routing, offline city/country lookup, permission-based browser location, automatic building-source selection, custom DEM and AOI uploads, standard/legacy TWI conventions, individual GIS downloads, and reproducible run metadata. Add linked developer/research attribution and a collapsible quick-start guide beneath the title. Use Python 3.12.`
5. **Commit to main**, then **Publish repository**. Choose public/private visibility according to your publication rights and organization requirements.
6. Open [Streamlit Community Cloud](https://share.streamlit.io/) and create a new app from the new repository (e.g., `mshaito/TopoTool-v2-1` if that name is available). Branch: `main`; main file path: `app.py`; request `topotool-v2-1` as the app subdomain if available.
7. In **Advanced settings** or the app's **Settings → General**, select **Python 3.12**. This is the version that resolved the earlier CT-TWI build failure. Deploy (or save/reboot after changing it).
8. First test **Synthetic demonstration** with the default coordinates, then online terrain, city search, browser location with permission, and optional footprints. Keep the existing public apps unchanged until the new deployment has been reviewed.

Python packages are installed automatically from requirements.txt. The additional GeoNamesCache dependency is approximately 35 MB compressed. It makes place search independent of a network geocoding provider.

## 4. How to use

1. Choose the elevation source: online terrain, single-band georeferenced elevation GeoTIFF (meters), or synthetic demonstration (not real-world data).
2. Select a study area:
   - **City or town:** optionally select a country/territory and press Search places. Choose a matching city and Use selected place for editable coordinates, or Center drawing map to navigate without selecting an AOI. If you select only a country, its capital or major cities are suggested; the app does **not** analyze the entire country.
   - **Current location:** click Use my current location and allow browser location permission if desired. The position initializes a small AOI in the current app session, or centers the map without selecting a boundary in drawing mode. No reverse-geocoding request is made. If unavailable or blocked, use city search or coordinates.
   - **Coordinates:** editable decimal-degree bounds in west, south, east, north order.
   - **Draw on map:** rectangle or polygon; edit/delete shapes. Multiple polygons are combined.
   - **Upload boundary:** WGS84 GeoJSON or ZIP with one complete polygon shapefile (.shp, .shx, .dbf, .prj and optional supporting files). Its CRS is converted to WGS84.
3. Choose building footprints (optional). Terrain-only (None) is the safe default.
   - **Automatic (U.S. or Google):** at Run time, prefer indexed U.S. county footprints if the AOI is potentially in U.S. coverage; otherwise try Google Open Buildings. If U.S. retrieval fails, Google is tried; when both fail, terrain-only outputs remain downloadable. The broad U.S. screening boxes are not proof of coverage. The requested source, attempted providers, resolved source, and status are saved.
   - **U.S. auto counties:** uses the original SVI boundary archive and Figshare county catalog.
   - **U.S. select counties:** choose all intersecting counties, up to four.
   - **Google Open Buildings v3:** coverage is regional (Africa, Latin America, Caribbean, South Asia and Southeast Asia), not worldwide.
4. In Advanced terrain settings, configure buffer (default 300 m), minimum slope (default 0.10°) and TWI convention (**Standard** by default).
5. Optionally check **Run terrain only (skip building downloads)** to retain your source choice without retrieving footprints. Click Run topographic analysis. First-use PySheds/Numba compilation can take longer; external building downloads may also be slow.
6. Review interactive map layers, the four-panel figure, summary and parameters, and the download tab. Download the entire ZIP or individual terrain files/extras.
7. If you change settings, results are marked stale until rerun. If a footprint provider fails, completed terrain results remain available.

## 5. Scientific methods and numbered workflow

The scripts retain the numbered steps from the requested notebook structure:

1. Install modules
2. Import modules
3. Define functions
4. Select location and analysis grid
5. Obtain DEM
6. Calculate slope
7. Generate flow accumulation
8. Calculate TWI
9. Download building footprint data (optional)
10. Identify/clip building footprints
11. Map building footprints and terrain
12. Save and download outputs

The Mapzen/Skadi 1-degree terrain mosaic corresponds to the source notebook's default elevation 2.x dataset and the original Streamlit app's elevation 1.1.3 `SRTM1` product. Despite its old product name, the underlying data are a multi-source mosaic (see [elevation migration guide](https://elevation.bopen.eu/en/stable/migration.html)), not a pure NASA SRTM-only raster. The direct tile adapter avoids the old command-line GDAL/Make installation. Actual native elevation resolution and coverage vary. Source elevation is bilinearly reprojected to a north-up **30 m metric UTM grid**; uploaded DEMs use the same processing grid.

Slope uses a Horn-style 3 × 3 weighted gradient on the unconditioned DEM in meters. The supplied original v1.1.9 `topography.py` uses `numpy.gradient` at 30 m. Consequently these two slope calculations are not numerically identical. PySheds conditions the DEM (pit fill, depression fill, flat resolution), calculates D8 direction and accumulation, then the workflow masks final rasters to the selected polygon. Calculations extend into the configurable buffer before masking. NoData neighbors invalidate slope; incomplete DEM coverage is reported and runs with less than 90% valid AOI elevation are rejected.

**Standard v2.1 TWI:**

```text
TWI = ln[(N × 30 m) / tan(max(β, β_min))]
```

N is the D8 contributing-cell count, including the cell itself. The tangent uses radians internally. The default minimum slope is 0.10 degrees (configurable 0.01–5 degrees). This equation matches the original Streamlit v1.1.9 TWI equation verified directly in the supplied `topography.py` and against its exported GeoTIFFs; it avoids adding the target cell twice. The D8 count multiplied by 30 m is the specific contributing-area approximation for a square cell.

The **Legacy CT-TWI** selection uses `(N + 1) × 30 m`, matching the prior CT-TWI notebook adaptation's convention. This choice is always recorded in run metadata and changing it marks existing results stale. Valid negative TWI values are not clamped, and invalid cells are NoData.

**Interpretation:** This is a terrain-based screening index, not a flood-depth prediction, flood hazard map, hydraulic model, or determination of stormwater retention suitability. The finite buffer does not necessarily include the entire upstream catchment. Soil, land cover, rainfall, infrastructure, drainage boundaries, and DEM quality may affect interpretation. v2.1 is not numerically identical to v1.1.9 or the original notebook because raster alignment, buffering, slope computation, and source data may differ. Validate with watershed benchmarks before publication or engineering decisions.

## 6. Downloaded outputs

| File | Content |
|---|---|
| `DEM.tif` | Elevation (m) |
| `slope.tif` | Slope (degrees) |
| `accum_d8.tif` | D8 contributing-cell count, not area in square meters |
| `TWI_results.tif` | Topographic Wetness Index |
| `study_area.geojson` | Selected WGS84 polygon |
| `summary.csv` | Valid-cell counts and raster minimum, mean, maximum |
| `Figures.pdf` | Four-panel comparison |
| `terrain_maps.png` | Four-panel image |
| `interactive_map.html` | Interactive Folium map; basemaps and scripts require internet |
| `run_metadata.json` | Version, source, formula, buffer, CRS, grid transform, AOI bounds, coverage, settings, building status and warnings |
| `buildings.gpkg`, `buildings.geojson` | Clipped footprint vectors when matching data are retrieved |

All four GIS rasters share the 30 m UTM grid and NoData value -9999; buffer cells outside the true polygon are NoData. The interactive map uses a separate Web Mercator visualization, without altering the native GIS layers. Individual downloads are read directly from the same GIS ZIP, so their bytes match the archive.

## 7. Coverage, privacy and troubleshooting

| Symptom | Suggested action |
|---|---|
| Deployment/pip error | Confirm Python 3.12 and all root files; inspect Streamlit logs. |
| City not found | The local GeoNames dataset primarily includes cities/towns of population 5,000+; choose a larger nearby city or coordinates. |
| Location not detected | HTTPS or localhost and browser permission are required. Some embedded browsers block the capability; use city search or coordinates. |
| Grid too large | Reduce AOI or buffer. The app enforces 1,000,000 processing cells (roughly 900 km² of 30 m grid before masking). |
| Invalid boundary | Check coordinate order, CRS, and required shapefile files. UTM domain is -80° to 84° latitude; date-line-crossing regions are not supported. |
| Missing terrain | Use upload DEM or a different area. Actual online data availability varies. |
| U.S. auto counties fail | Select counties manually; SVI archive availability, permissions and names can change. |
| Footprints missing/sluggish | Check provider coverage and availability; use terrain-only for faster results. |
| Buildings not drawn | Toggle layer; over 8,000 geometries, map display omits that overlay, but accepted GIS footprints (up to 50,000) are exported. |
| Blank basemap | Browser needs access to basemaps and Folium JavaScript resources; use exported GIS rasters and figures offline. |

Site-specific data may be processed by the app. Browser location is requested only after clicking the location button; only the authorized position is returned to the application session. City lookup uses locally installed GeoNames data, not a remote geocoder. Selecting and analyzing an AOI may request corresponding public terrain/building tiles and web map tiles; providers can observe requests. Avoid using confidential coordinates on publicly hosted apps.

Public hosting resource limits, external archive sizes, concurrency and provider terms still apply. Building retrieval is bounded to four county archives (200 MB compressed per county; 1 GB extraction limit), and up to four Open Buildings tiles (350 MB compressed per tile). It can be slow or fail even for a small AOI. Larger workflows should run on an appropriately provisioned private server or workstation.

## 8. Testing

```bash
python -m unittest discover -s tests -v
```

All 16 automated tests passed in Python 3.12.16, including the integrated Streamlit search-to-results workflow. See [VALIDATION.md](VALIDATION.md) for the live Arlington regression, exact numerical formula check, and browser-location verification limits.

## 9. References, attribution and data sources

- Original research notebook: https://tinyurl.com/CT-TWITool
- Previous Streamlit releases: https://topotool.streamlit.app/ and https://ct-twi-topotool.streamlit.app/
- Mapzen Terrain Tiles: https://registry.opendata.aws/terrain-tiles/
- elevation 2.x default dataset: https://elevation.bopen.eu/en/stable/migration.html
- NASA SRTM Global: https://doi.org/10.5066/F7PR7TFT
- PySheds: https://github.com/pysheds/pysheds
- GeoNames place data: https://www.geonames.org/ (Creative Commons Attribution 4.0; see https://www.geonames.org/export/). Offline dataset packaged by GeoNamesCache: https://github.com/yaph/geonamescache (MIT library).
- U.S. building reference: Heris et al. (2020), *A rasterized building footprint dataset for the United States*. https://doi.org/10.1038/s41597-020-0542-3
- County catalog: Figshare URLs extracted from the source notebook.
- Google Open Buildings v3: https://sites.research.google/open-buildings/
- Sirko et al. (2021), *Continental-scale building detection from high resolution satellite imagery*. https://arxiv.org/abs/2107.12283

Confirm the rights to publish the adapted notebook and catalog and follow the applicable source-data licenses and basemap terms.
