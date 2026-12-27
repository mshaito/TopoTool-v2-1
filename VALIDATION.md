# TopoTool v2.1 validation
**Backend and integration test date:** December 26, 2026 · **Python:** 3.12.16 · **Streamlit:** 1.69.0

## Interface merge — December 27, 2026

The latest v2.0 attribution and expanded help guide were merged into v2.1.0. The scientific backend, provider logic, dependencies and original tests are unchanged. The existing public v2.0 app remains unchanged. Three dependency-free release UI tests passed, covering credits, placement, version, and v2.1 help text. Python compilation passed for all Python files. The full scientific and Streamlit suite below was run on December 26 before the interface-only merge; it could not be rerun in the December 27 workspace because the required Streamlit packages were unavailable from its package index. Rerun the full suite in a Python 3.12 environment with the pinned dependencies and smoke-test the deployed application.

## Automated verification (December 26 build)

`python -m unittest discover -s tests -v`: **16/16 passed.**

- Standard and legacy TWI equations, flat minimum-slope handling, NoData handling.
- Projected 30 m grid, grid size limits and source tile calculation.
- Uploaded DEM-to-ZIP workflow, raster metadata, masks, exact TWI from exported accumulation and slope, PDF and HTML.
- GeoJSON boundary validation and archive traversal protection.
- Mocked U.S. county/SVI and Google Open Buildings clipping/coverage.
- Offline city searches, country-only search, duplicate city disambiguation, accent-insensitive lookup, geodesic bounds and rejected edge cases.
- Streamlit AppTest initial render, Beirut city selection, independent map navigation (Run stays disabled until an AOI is drawn), coordinate persistence, automatic building source and terrain-only override controls, synthetic terrain with full valid coverage, 12 download controls, and stale-run warning.
- Five automatic-building tests: U.S. preference, non-U.S. direct Google selection, U.S.-to-Google fallback, total provider failure preserving terrain outputs, and skipped footprint retrieval with metadata.

Browser-location JavaScript was syntax-checked and tested with mocked browser geolocation success, denied permission, and insecure context; no request occurs until the button is clicked. Actual visitor browser permission and Streamlit Community Cloud embedding behavior still need to be verified after deployment. If location is denied or blocked, city search and coordinates remain available.

## Live terrain regression

Both previously deployed apps were tested using the same Arlington, Texas AOI on December 26, 2026. Their actual output archives were downloaded and inspected. The new v2.0 backend then ran against the live online Mapzen source for the same AOI. A repeated v2.1 backend run with Automatic selected and the terrain-only override enabled returned exactly the same summary statistics, 3,510 valid TWI cells, 100% valid TWI coverage and a valid ZIP. Metadata correctly identified the requested automatic mode, no provider attempts and "Skipped by user (terrain only)".

- Bounds (west, south, east, north): -97.132, 32.726, -97.113, 32.742.
- Approximate area: 3.16 km².
- Fixed 30 m UTM Zone 14N (EPSG:32614).
- v2.0 buffer: 300 m; minimum slope: 0.10°; standard TWI convention.

| Measure | Original v1.1.9 | Previous CT-TWI | New v2.1 backend |
|---|---:|---:|---:|
| Min elevation (m) | 179.424 | 179.427 | 179.427 |
| Max elevation (m) | 201.000 | 201.000 | 201.000 |
| Mean slope (degrees) | 1.160 | 1.154 | 1.154 |
| Max accumulation (cells) | 1,553 | 1,856 | 1,856 |
| Mean TWI | 8.915 | 9.279 | 8.921 |
| Maximum TWI | 15.331 | 15.941 | 15.941 |
| Valid TWI pixels | 3,336 | 3,510 | 3,510 |
| Valid TWI / valid AOI DEM pixels | 94.9% | 100.0% | 100.0% |

v2.0 successfully downloaded the terrain tile, calculated slope and D8 routing, and exported a valid ten-file ZIP. Every finite TWI pixel was verified against `ln(N × 30 / tan(max(slope, 0.1°)))` within floating-point tolerance. The standard mean is closer to v1.1.9's mean for this area. This does not establish per-cell equality or superior accuracy; raster grids, buffers, and derivative methods differ. The original v1.1.9 code is now verified directly from the user-provided archive, in addition to its exported rasters.

## Direct original-source review

Original source archive: TopoTool-main.zip (commit 7051e7c7589856e956715a72de37d159351cc3a9).

- `topography.py`: elevation 1.1.3, product SRTM1 (actually Mapzen/Skadi per the official elevation 2.x migration guide), UTM 30 m bilinear reprojection, NumPy gradient, PySheds D8, TWI = ln(max(N,1) × 30 / tan(max(slope,0.1°))). v2.1 retains the same data mosaic and normal positive-count TWI convention; zero/invalid counts are NoData with v2.1.
- `app.py`: original automatic building source, explicit terrain-only override, map navigation without AOI selection, mobile guidance and developer profile are restored. v2.1 waits until Run to access building providers; it defaults to None to avoid slow optional downloads. Offline GeoNames avoids external geocoding services.
- `us_counties.csv`: 3,108 records; the set of Figshare URLs exactly matches v2.1's catalog.
- `buildings.py`: original U.S. SVI and Google Open Buildings data adapters are retained by v2.1's bounded and polygon-aware pipeline.
- `visualization.py`: original four map layers and PDF are retained; v2.1 has separate correctly projected browser overlays and native UTM GIS exports.
- The v2.0 terrain methodology is unchanged; v2.1 live-terrain regression also passed. Automatic footprint selection was verified with mocked repositories/providers, not a fresh real-world automatic-footprint download.

## Remaining checks after deployment

- Deploy in a new Streamlit Cloud app with Python 3.12 and verify loading.
- Test real browser location on HTTPS (permission granted/denied); when appropriate also test embedded browsers.
- Test draw/edit polygon and boundary upload with a browser.
- Test footprint providers for the intended study area (these are optional external data-dependent functions; fixture tests passed in v2.1, including automatic fallback logic).
- Validate TWI for different catchments and known reference data before publication or engineering applications.

The original and previous CT-TWI live applications were **not modified**.
