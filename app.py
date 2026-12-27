"""TopoTool v2.1 — Global Topographic and Wetness Analysis."""
# **Step 1**: Install modules
# Install once in a Python 3.12 virtual environment:
#   python -m pip install -r requirements.txt
# Streamlit Community Cloud installs these dependencies automatically.
# Do not put notebook !pip commands in this Python script.

# **Step 2**: Import modules
from __future__ import annotations

# Standard-library tools for session settings, JSON metadata, and change detection.
import hashlib
import json
import os
import io
import zipfile
# Keep the first-run Numba compilation and subsequent concurrent sessions bounded.
os.environ.setdefault("NUMBA_NUM_THREADS","2")
# Mapping, geographic geometry, tabular outputs, and Streamlit web widgets.
import folium
from folium.plugins import Draw, Fullscreen, MousePosition
import pandas as pd
import streamlit as st
from streamlit_folium import st_folium
from shapely.geometry import box, shape, mapping
from shapely.ops import unary_union

# The scientific calculations and data-provider adapters live in topotool.py.
from topotool import (APP_VERSION, SOURCE_NOTEBOOK, FILENAMES, clean_aoi,
                      make_grid, uploaded_boundary, county_catalog, run_analysis)
from location_tools import (country_options, search_places, centered_bounds,
                            register_location_component)

# **Step 3**: Define functions and initialize the Streamlit application
# Configure the application before creating any Streamlit widgets.
st.set_page_config(page_title="TopoTool v2.1 | Global Topographic Analysis",page_icon="🏔️",layout="wide",
                   initial_sidebar_state="expanded")

# Apply the application's page styling and research-tool heading.
st.markdown("""
<style>
[data-testid="stAppViewContainer"] .main .block-container {padding-top:1.7rem;max-width:1400px}
[data-testid="stSidebar"] {border-right:1px solid rgba(128,128,128,.18)}
.hero {padding:1.25rem 1.45rem;background:linear-gradient(120deg,#132d44,#245a68);border-radius:13px;color:white;margin-bottom:1rem}
.hero h1 {font-size:2.1rem;line-height:1.15;color:white;margin:0 0 .35rem;padding:0}
.hero p {color:#dcf4f4;margin:0;font-size:1rem}
[data-testid="stMetric"] {border:1px solid rgba(128,128,128,.23);padding:12px;border-radius:8px}
.mobile-help {display:none}
@media(max-width:768px){.mobile-help{display:block;padding:.75rem 1rem;border:1px solid #b9cbd1;border-radius:.5rem;margin-bottom:.8rem}}
</style>
<div class="hero"><h1>TopoTool v2.1</h1><p>Global topographic and wetness analysis</p></div>
<div class="mobile-help" role="note">On a small screen, open the sidebar using the arrow at the top left for analysis settings.</div>
""",unsafe_allow_html=True)
# Display developer and research credits in the main area directly below
# the title. Keep the sidebar focused on analysis settings.
st.markdown(
    "**Streamlit application**  \n"
    f"Developed by [Mohammad Shaito, Ph.D.](https://sites.google.com/view/mohammad-shaito) · Version {APP_VERSION}\n\n"
    "**Original research tool**  \n"
    "Qianjin Zheng, Shihab Uddin & Adnan Rajib · Hydrology and Hydroinformatics Innovation (H2I) Lab · The University of Texas at Arlington  \n"
    f"[Original notebook]({SOURCE_NOTEBOOK}) · [H2I Lab](https://www.adnanrajib.com/)"
)

# Collapsible quick-start guide: keep instructions available without
# crowding the initial display. No analysis runs when the section is opened.
with st.expander("ℹ️ About and how to use TopoTool", expanded=False):
    st.markdown("""
**About TopoTool**

TopoTool is a web-based GIS tool for global topographic and drainage analysis. It uses a 30 m projected grid to calculate elevation, slope, D8 flow accumulation and the Topographic Wetness Index (TWI), with optional building footprints.

**How to use**

1. Open **Analysis settings** in the sidebar. Choose online terrain, upload a single-band elevation GeoTIFF in meters, or select the synthetic demonstration to try the workflow.
2. Define your **study area**. Search for a city, use your current location (with browser permission), enter coordinates, draw a polygon on the map, or upload a GeoJSON / zipped shapefile boundary. Choose **Center drawing map** to navigate to a searched city without creating a study boundary.
3. Choose optional **building footprints**. Select **Automatic (U.S. or Google)** to let the app select a provider and try an available fallback, or choose a specific source. Select **Run terrain only (skip building downloads)** to omit footprint downloads without changing your source selection. Under Advanced terrain settings, adjust the routing buffer, minimum TWI slope, and TWI convention if needed.
4. Click **Run topographic analysis**. Allow time for terrain processing and optional building downloads.
5. Explore the **interactive map**, **terrain maps** and **summary & parameters**. Use **Download results** to save individual GIS layers or the complete results ZIP.

**Understanding the results**

- **Elevation (DEM):** terrain height in meters.
- **Slope:** terrain steepness in degrees.
- **Flow accumulation:** the number of contributing upstream cells.
- **TWI:** relative potential for wetness based on contributing area and slope.
- **Building footprints:** optional contextual overlays where data are available.

**Limitations:** TWI is a terrain-based screening index, not a flood-depth prediction. The processing buffer may not capture the full upstream catchment; DEM accuracy, site conditions and building-data coverage vary. Synthetic demonstration data are not real-world observations. The online Mapzen/Skadi terrain mosaic was formerly named SRTM1 in elevation 1.x. Actual source resolution and coverage vary. Google Open Buildings has regional, not worldwide, coverage.
    """)

# Cache the original U.S. county URL catalog to avoid rereading it on each rerun.
@st.cache_data(show_spinner=False)
def catalog():
    return county_catalog()

# Streamlit re-executes this file when users interact with widgets.
# Session state persists the map reset key and the most recent completed run.
if "map_epoch" not in st.session_state:
    st.session_state.map_epoch=0
if "results" not in st.session_state:
    st.session_state.results=None

# Maintain selection state before constructing coordinate widgets. This lets
# a city search or a permission-based location event update all four bounds.
st.session_state.setdefault("place_results", [])
st.session_state.setdefault("place_search_epoch", 0)
st.session_state.setdefault("map_center", [32.735, -97.123])
st.session_state.setdefault("map_zoom", 12)
st.session_state.setdefault("area_mode", "Coordinates")
COORDINATE_DEFAULTS = {"west": -97.132, "south": 32.726,
                       "east": -97.113, "north": 32.742}
st.session_state.setdefault("coordinate_values", COORDINATE_DEFAULTS.copy())
for key, value in st.session_state.coordinate_values.items():
    st.session_state.setdefault(key, value)

# Called from the search results or location component, before widgets render.
def apply_place(latitude, longitude, side_km, label):
    """Center a small AOI, update the map, and switch to editable coordinates."""
    bounds = centered_bounds(latitude, longitude, side_km)
    for key, value in zip(("west", "south", "east", "north"), bounds):
        st.session_state[key] = value
    st.session_state.coordinate_values = dict(zip(("west", "south", "east", "north"), bounds))
    st.session_state.area_mode = "Coordinates"
    st.session_state.map_center = [float(latitude), float(longitude)]
    st.session_state.map_zoom = 13
    st.session_state.map_epoch += 1
    st.session_state.location_message = ("success", label)

# Navigation is separate from selecting an analysis boundary. Clear the
# old drawing by remounting the component, then let the user draw a new AOI.
def center_drawing_map(latitude, longitude, label):
    centered_bounds(latitude,longitude,.25)  # Validate supported coordinates.
    st.session_state.area_mode = "Draw on map"
    st.session_state.map_center = [float(latitude),float(longitude)]
    st.session_state.map_zoom = 13
    st.session_state.map_epoch += 1
    st.session_state.location_message=("success",label)

# Geolocation is implemented in a local Streamlit component; no third-party
# JavaScript download or reverse-geocoding API is needed.
browser_location = register_location_component()

# **Step 4**: Select your location of interest and configure analysis inputs
# The sidebar records source selection and analytical parameters; it does not
# download or process terrain until the user explicitly starts an analysis.
with st.sidebar:
    st.header("Analysis settings")
    project=st.text_input("Study name",value="TopoTool study area",max_chars=80)
    # Select live terrain, a user-provided GeoTIFF, or a synthetic test DEM.
    source_label=st.radio("Elevation source",["Online 30 m terrain","Upload DEM GeoTIFF","Synthetic demonstration"],index=0,
                          help="The online source is the Mapzen terrain mosaic used by the original notebook's elevation package.")
    source={"Online 30 m terrain":"mapzen","Upload DEM GeoTIFF":"upload","Synthetic demonstration":"sample"}[source_label]
    dem_file=None
    if source=="upload":
        dem_file=st.file_uploader("Single-band elevation GeoTIFF (meters)",type=["tif","tiff"])
    elif source=="sample":
        st.info("Artificial data for testing the workflow only. Use an online or uploaded DEM for a real site.")
    else:
        st.caption("30 m output grid · no API key required")
    st.divider()
    # Configure the optional building sources used by Steps 9 and 10.
    # The demonstration mode deliberately does not mix artificial DEMs with
    # real-world building footprints.
    st.subheader("Building footprints")
    modes=["None","Automatic (U.S. or Google)","U.S. buildings — auto counties","U.S. buildings — select counties","Google Open Buildings v3"]
    building_label=st.selectbox("Source",modes,disabled=source=="sample",
        help="Footprint retrieval is optional and needs internet access. Select manual counties if the SVI boundary archive is unavailable.")
    building_mode=dict(zip(modes,["none","auto","us_auto","us_manual","google"]))[building_label] if source!="sample" else "none"
    counties=None
    # Manual county selection provides an alternative to automatic SVI lookup.
    if building_mode=="us_manual":
        rows=catalog(); states=sorted({r["state"] for r in rows})
        state_selection=st.multiselect("State(s)",states,default=["Texas"])
        available={r["state"]+" / "+r["county"]:r for r in rows if r["state"] in state_selection}
        default=["Texas / Tarrant"] if "Texas / Tarrant" in available else []
        choices=st.multiselect("Counties",list(available),default=default,max_selections=4)
        counties=[available[c] for c in choices]
        st.caption("Select every county intersecting the study area (up to four).")
    elif building_mode=="auto":
        st.caption("On Run, prefer indexed U.S. footprints for potentially covered areas; otherwise try Google Open Buildings. Coverage is confirmed during retrieval.")
    elif building_mode=="us_auto":
        st.caption("Uses the notebook's SVI boundary archive to identify intersecting counties; downloads can be large.")
    elif building_mode=="google":
        st.caption("Coverage: Africa, Latin America, Caribbean, South Asia and Southeast Asia; not worldwide.")
    st.divider()
    # Compute flow routing on a buffered rectangle, then mask results to the
    # exact AOI. The positive slope floor prevents division by zero in TWI.
    with st.expander("Advanced terrain settings"):
        buffer_m=st.select_slider("Routing buffer (meters)",options=[0,150,300,500,1000,2000,3000],value=300,
            help="Flow routing includes the surrounding buffer before outputs are masked to the AOI. Still not a full watershed.")
        min_slope=st.number_input("Minimum TWI slope (degrees)",min_value=.01,max_value=5.,value=.1,step=.05,format="%.2f",
            help="Regularizes TWI in flat areas. The default is 0.10 degrees.")
        twi_convention=st.selectbox("TWI convention",["standard","legacy"],
            format_func=lambda x: {"standard":"Standard — N (recommended)","legacy":"Legacy CT-TWI — N + 1"}[x],
            help="D8 already counts the target cell. Standard matches the original deployed v1.1.9 equation. Legacy reproduces the prior CT-TWI numerator.")
    st.caption("Fixed 30 m metric grid · D8 routing · 1,000,000-cell limit.")

# The study area (AOI) is a WGS84 polygon. It can be drawn, typed as bounds,
# or supplied as a georeferenced vector file.
st.header("1. Study area")
st.caption("Find a location, draw on the map, type coordinates, or upload a polygon boundary.")

# Search is entirely local using GeoNamesCache; no keystrokes or searches
# leave the app for a geocoding API. A form prevents keystroke-triggered reruns.
with st.expander("Find a city or use your current location", expanded=True):
    side_km=st.number_input("Initial study area side length (km)",min_value=.25,max_value=10.,
                            value=1.,step=.25,key="location_side",
                            help="Creates an approximately square area around the selected point; edit its bounds below.")
    search_col, location_col = st.columns([2,1],gap="large")
    with search_col:
        try:
            countries = country_options()
            with st.form("place_search_form"):
                city=st.text_input("City or town",placeholder="e.g. Arlington or Beirut",max_chars=120)
                country=st.selectbox("Country or territory",[""]+list(countries),
                                     format_func=lambda code: countries.get(code,"All countries"))
                submitted=st.form_submit_button("Search places",width="stretch")
            if submitted:
                st.session_state.place_results=search_places(city,country)
                st.session_state.place_search_epoch+=1
                st.session_state.pop("location_message",None)
                if not city.strip() and not country:
                    st.info("Enter a city name or select a country.")
                elif not st.session_state.place_results:
                    st.warning("No matching place in the offline database. Try a larger nearby city or enter coordinates.")
                elif not city.strip():
                    st.info("Showing the selected country's capital or major cities. Choose a point to center your study area.")
            matches=st.session_state.place_results
            if matches:
                match=st.selectbox("Matching locations",matches,format_func=lambda p:p.label,
                                   key=f"place_match_{st.session_state.place_search_epoch}")
                place_buttons=st.columns(2)
                if place_buttons[0].button("Use selected place",width="stretch",
                        help="Create an editable square study area around the selected place."):
                    try:
                        apply_place(match.latitude,match.longitude,side_km,
                                    f"Initialized coordinates near {match.label}.")
                    except (ValueError,TypeError) as exc:
                        st.session_state.location_message=("error",str(exc))
                if place_buttons[1].button("Center drawing map",width="stretch",
                        help="Navigate without selecting an area. Draw the boundary yourself."):
                    try:
                        center_drawing_map(match.latitude,match.longitude,
                                          f"Map centered near {match.label}. Draw your study boundary.")
                    except (ValueError,TypeError) as exc:
                        st.session_state.location_message=("error",str(exc))
            st.caption("Place data: [GeoNames](https://www.geonames.org/) (CC BY 4.0) · offline cities, typically population 5,000+.")
        except ImportError:
            st.warning("The local place database is unavailable. Install requirements.txt, or use coordinates.")
    with location_col:
        st.markdown("**Current location**")
        st.caption("Optional. Your browser asks for permission. If allowed, the position is sent to this app session to set the study area.")
        try:
            position = browser_location(key="browser_geolocation",on_position_change=lambda: None)
            event = getattr(position,"position",None)
            if isinstance(event,dict):
                if event.get("status")=="ok":
                    try:
                        if st.session_state.area_mode=="Draw on map":
                            center_drawing_map(event["latitude"],event["longitude"],
                                               "Map centered on your browser location. Draw your study boundary.")
                        else:
                            apply_place(event["latitude"],event["longitude"],side_km,
                                        "Initialized coordinates from your browser location.")
                    except (ValueError,TypeError,KeyError) as exc:
                        st.session_state.location_message=("error",str(exc))
                elif event.get("status")=="error":
                    st.session_state.location_message=("error",event.get("message","Location unavailable."))
        except (RuntimeError,AttributeError) as exc:
            st.info("Browser location is unavailable in this environment. Enter coordinates instead.")
        st.caption("If your browser or an embedded app blocks location, use city search or coordinates.")
    if "location_message" in st.session_state:
        level, message=st.session_state.location_message
        if level=="success":
            st.success(message)
        else:
            st.warning(message)

# Location search uses this same editable coordinate workflow; polygons and
# boundary uploads remain available as independent selection methods.
mode=st.radio("Area selection",["Coordinates","Draw on map","Upload boundary"],
              horizontal=True,key="area_mode")
aoi=None
error=None
# Coordinate input: values use longitude/latitude in decimal degrees.
if mode=="Coordinates":
    cols=st.columns(4)
    west=cols[0].number_input("West longitude",min_value=-180.,max_value=180.,format="%.6f",key="west")
    south=cols[1].number_input("South latitude",min_value=-80.,max_value=84.,format="%.6f",key="south")
    east=cols[2].number_input("East longitude",min_value=-180.,max_value=180.,format="%.6f",key="east")
    north=cols[3].number_input("North latitude",min_value=-80.,max_value=84.,format="%.6f",key="north")
    # Keep the most recent coordinate selection even when drawing or uploading.
    st.session_state.coordinate_values=dict(west=west,south=south,east=east,north=north)
    if west>=east or south>=north:
        error="West must be less than east; south must be less than north."
    else:
        try:
            aoi=clean_aoi(box(west,south,east,north))
            st.session_state.map_center=[(south+north)/2,(west+east)/2]
        except ValueError as e:error=str(e)
# Upload input: the backend checks the shapefile/GeoJSON and converts its CRS.
elif mode=="Upload boundary":
    boundary=st.file_uploader("GeoJSON or ZIP containing a complete polygon shapefile",type=["geojson","json","zip"])
    if boundary:
        try:aoi=uploaded_boundary(boundary.name,boundary.getvalue())
        except Exception as e:error=f"Could not read boundary: {e}"
else:
    # Changing the map key resets the component and clears old drawings.
    if st.button("Clear drawn area"):
        st.session_state.map_epoch+=1
        st.rerun()

# Create the study-area map: street, light, and satellite basemaps.
m=folium.Map(location=st.session_state.map_center,zoom_start=st.session_state.map_zoom,tiles="OpenStreetMap",control_scale=True)
folium.TileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}",attr="Tiles © Esri",name="Light basemap").add_to(m)
folium.TileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
                 attr="Tiles © Esri",name="Satellite").add_to(m)
Fullscreen().add_to(m); MousePosition(position="bottomright").add_to(m)
# Display a coordinate- or upload-selected AOI and zoom to its bounds.
if aoi:
    w,s,e,n=aoi.bounds
    folium.GeoJson(mapping(aoi),style_function=lambda _:{"color":"#087d88","weight":3,"fillOpacity":.15}).add_to(m)
    m.fit_bounds([[s,w],[n,e]])
# Enable only polygon/rectangle drawing and editing—not point/line tools.
if mode=="Draw on map":
    Draw(export=False,position="topleft",draw_options={"polygon":{"allowIntersection":False,"shapeOptions":{"color":"#087d88"}},
        "rectangle":{"shapeOptions":{"color":"#087d88"}},"polyline":False,"circle":False,"circlemarker":False,"marker":False},
        edit_options={"edit":True,"remove":True}).add_to(m)
folium.LayerControl().add_to(m)
# Retrieve edited drawings from the interactive map. Merge all polygons
# into one AOI and validate that it is suitable for terrain analysis.
if mode=="Draw on map":
    data=st_folium(m,height=500,use_container_width=True,key=f"aoi_{st.session_state.map_epoch}",
                   returned_objects=["all_drawings"])
    shapes=data.get("all_drawings") or []
    if shapes:
        try:
            aoi=clean_aoi(unary_union([shape(f["geometry"]) for f in shapes if f.get("geometry")]))
        except Exception as e:error=f"Invalid drawn area: {e}"
else:
    st.iframe(m.get_root().render(),height=370)

# Preview the projected 30 m grid and reject out-of-range or oversized
# selections before downloading large external datasets.
spec=None
if aoi is not None:
    try:
        spec,mask,projected=make_grid(aoi,buffer_m)
        met=st.columns(3)
        met[0].metric("Study area",f"{projected.area/1e6:,.2f} km²")
        met[1].metric("Processing cells",f"{spec.pixels:,}")
        met[2].metric("Output grid",f"30 m · {spec.crs.to_string()}")
    except Exception as e:
        error=str(e)
if error:st.error(error)
elif aoi is None:st.info("Draw a rectangle or polygon, or switch to coordinates or a boundary file.")

# Steps 5–10: Run the scientific workflow from one Streamlit button
# The actual numbered processing steps are implemented in topotool.py:
# **Step 5**: Download 30-m DEM (SRTM-based terrain mosaic), or load an uploaded DEM
# **Step 6**: Calculate slope from DEM
# **Step 7**: Generate flow accumulation
# **Step 8**: Calculate topographic wetness index (TWI)
# **Step 9**: Download building footprint data for your location of interest
# **Step 10**: Identify the building footprints in your location of interest
st.header("2. Run terrain analysis")
st.caption("Elevation → slope → depression filling & D8 routing → flow accumulation → topographic wetness index")
st.caption("The first run may take a few minutes to compile the flow-routing library. Building downloads may take longer.")
requested_building_mode=building_mode
skip_buildings=False
if building_mode!="none":
    skip_buildings=st.checkbox("Run terrain only (skip building downloads)",key="skip_buildings",
        help="Keep the selected provider for later runs, but omit optional footprints for this analysis.")
    if skip_buildings:
        building_mode="none"
# Hash all parameters and the uploaded DEM bytes to identify a completed
# result. If inputs change, the old results remain visibly marked as stale.
upload_bytes=dem_file.getvalue() if dem_file else None
signature=hashlib.sha256((json.dumps({"aoi":mapping(aoi) if aoi else None,"source":source,"buffer":buffer_m,
    "min_slope":min_slope,"twi_convention":twi_convention,"buildings":building_mode,"requested_building_mode":requested_building_mode,"counties":counties,"study":project},sort_keys=True)+
    (hashlib.sha256(upload_bytes).hexdigest() if upload_bytes else "")).encode()).hexdigest()
# Prevent analysis until the area and all required input selections are valid.
disabled=spec is None or bool(error) or (source=="upload" and not upload_bytes) or (building_mode=="us_manual" and not counties)
# The backend executes the terrain steps, optional footprint retrieval,
# figures, map creation and ZIP packaging. Progress is shown during the run.
if st.button("Run topographic analysis",type="primary",disabled=disabled,width="stretch"):
    st.session_state.results=None
    with st.status("Running topographic analysis…",expanded=True) as status:
        try:
            # Execute the backend pipeline; it uses isolated temporary files.
            result=run_analysis(aoi,source,upload_bytes,buffer_m,min_slope,building_mode,counties,progress=st.write,study_name=project,twi_convention=twi_convention,requested_building_mode=requested_building_mode)
            result["signature"]=signature
            result["study"]=project
            # Store finished outputs only; preserve them across widget reruns.
            st.session_state.results=result
            status.update(label="Terrain analysis completed",state="complete",expanded=False)
        # Render a useful message if any required terrain operation fails.
        except Exception as e:
            status.update(label="Analysis failed",state="error",expanded=True)
            st.error(f"{type(e).__name__}: {str(e)[:400]}")
            st.caption("Try a smaller area or an uploaded DEM. For network errors, check the data provider and try again later.")

# **Step 11**: Map building footprints and topographic wetness index
# Display the completed metrics and the four terrain layers. The backend's
# map renderer supplies geographically aligned overlays and layer controls.
res=st.session_state.results
if res:
    md=res["metadata"]; rows=res["summary"]
    st.divider()
    st.header("3. Results")
    st.markdown(f"**Study:** {res['study'] or 'Unnamed study'}")
    # Warn if settings differ from the ones used for the stored run.
    if res["signature"]!=signature:
        st.warning("Settings were changed after this run. These results are from the previous analysis. Run again to update.")
    if md["source"]=="sample":
        st.warning("SYNTHETIC DEM — illustrative values, not real-world terrain.")
    cols=st.columns(4)
    cols[0].metric("Elevation range",f"{rows[0]['minimum']:.1f}–{rows[0]['maximum']:.1f} m")
    cols[1].metric("Mean slope",f"{rows[1]['mean']:.2f}°" if rows[1]["mean"] is not None else "N/A")
    cols[2].metric("Mean TWI",f"{rows[3]['mean']:.2f}")
    cols[3].metric("Valid TWI coverage",f"{md['valid_twi_percent']:.1f}%")
    # A building-provider failure is optional; original terrain results
    # remain downloadable, and any coverage warnings are shown here.
    if md["building_count"] is not None:
        st.caption(f"Building footprints: {md['building_count']:,}")
    elif md["building_status"]!="Not requested":
        st.caption(f"Building footprints: {md['building_status']}")
    if md["requested_building_source"]!="none":
        building_names={"auto":"Automatic", "us_auto":"U.S. county", "us_manual":"Manual U.S. county", "google":"Google Open Buildings", "none":"None"}
        st.caption(f"Requested building source: {building_names.get(md['requested_building_source'],md['requested_building_source'])} · Used: {building_names.get(md['building_source'],md['building_source'])}")
    for note in md["notes"]:
        st.warning(note)
    # Organize visualizations, scientific metadata and exports separately.
    tabs=st.tabs(["Interactive map","Terrain maps","Summary & parameters","Download results"])
    with tabs[0]:
        st.caption("Use the layer control to switch between elevation, slope, accumulation, TWI, and available buildings.")
        st.iframe(res["map_html"],height=670)
    # Static figures complement the interactive map and can be downloaded.
    with tabs[1]:
        st.image(res["png"],width="stretch")
        st.download_button("Download map figures (PDF)",res["pdf"],"Figures.pdf","application/pdf",on_click="ignore")
    # Report valid-cell statistics and all inputs needed to reproduce a run.
    with tabs[2]:
        st.dataframe(pd.DataFrame(rows),hide_index=True,width="stretch")
        # Use the stored result's convention, not the current settings.
        if md["twi_convention"]=="standard":
            st.latex(r"TWI=\ln\left(\frac{N\times 30}{\tan(\max(\beta,\beta_{min}))}\right)")
            st.caption("N is the D8 contributing-cell count including the target cell. This convention matches the original Streamlit v1.1.9 equation.")
        else:
            st.latex(r"TWI=\ln\left(\frac{(N+1)\times 30}{\tan(\max(\beta,\beta_{min}))}\right)")
            st.warning("Legacy CT-TWI convention adds one cell to reproduce prior notebook-derived runs; this is not the v2.0 default.")
        st.caption("30 m cell width; slope and its minimum are measured in degrees and converted to radians for the tangent.")
        st.json(md,expanded=False)
        st.warning("TWI is a terrain-based screening index, not a flood-depth or stormwater engineering model. Verify site conditions and upstream drainage before decisions.")
    # **Step 12**: Save your results and download to your computer
    # The in-memory archive includes native GIS rasters and vectors, figures,
    # the HTML map, summary statistics and processing metadata.
    with tabs[3]:
        st.write("Four GIS-ready GeoTIFFs, the area boundary, summary CSV, PDF/PNG maps, interactive HTML map, run metadata, and building GIS files if available.")
        st.download_button("Download all results (ZIP)",res["zip"],"TopoTool_v2_1_results.zip","application/zip",
                           type="primary",width="stretch",on_click="ignore")
        # Expose individual files from the very same verified ZIP so the
        # individual downloads cannot disagree with the archived results.
        st.subheader("Individual terrain layers")
        files = [("DEM (GeoTIFF)",FILENAMES["dem"]),("Slope (GeoTIFF)",FILENAMES["slope"]),
                 ("Flow accumulation (GeoTIFF)",FILENAMES["accum"]),("TWI (GeoTIFF)",FILENAMES["twi"])]
        with zipfile.ZipFile(io.BytesIO(res["zip"])) as archive:
            cols=st.columns(2)
            for i,(label,name) in enumerate(files):
                cols[i%2].download_button(label,archive.read(name),name,"image/tiff",
                                           key=f"download_{name}",width="stretch",on_click="ignore")
            with st.expander("Figures, map, boundaries and metadata"):
                extras=[("Four-panel figure (PDF)","Figures.pdf","application/pdf"),
                        ("Terrain maps (PNG)","terrain_maps.png","image/png"),
                        ("Interactive map (HTML)","interactive_map.html","text/html"),
                        ("Study boundary (GeoJSON)","study_area.geojson","application/geo+json"),
                        ("Summary (CSV)","summary.csv","text/csv"),
                        ("Run metadata (JSON)","run_metadata.json","application/json"),
                        ("Buildings (GeoPackage)","buildings.gpkg","application/geopackage+sqlite3"),
                        ("Buildings (GeoJSON)","buildings.geojson","application/geo+json")]
                available=set(archive.namelist())
                columns=st.columns(2)
                for i,(label,name,mime) in enumerate(extras):
                    if name in available:
                        columns[i%2].download_button(label,archive.read(name),name,mime,
                                                     key=f"download_{name}",width="stretch",on_click="ignore")
else:
    st.info("Run an analysis to generate terrain maps, statistics and downloadable GIS files.")
