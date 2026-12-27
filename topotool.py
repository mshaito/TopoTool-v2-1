"""TopoTool v2.1: terrain analysis and data adapters for the H2I Lab notebook."""
# **Step 1**: Install modules
# Install the pinned requirements once, from the repository root:
#   python -m pip install -r requirements.txt
# Dependencies are installed by Streamlit Cloud at deployment, not at runtime.

# **Step 2**: Import modules
from __future__ import annotations

# Standard-library modules: byte streams, temporary files, archives and metadata.
import io
import json
import math
import re
import gzip
import csv
import zipfile
import shutil
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Callable

# Mapping, vector and raster processing, numerical analysis, and HTTP.
import folium
import geopandas as gpd
import matplotlib
# Use a non-interactive plotting backend suitable for a headless web server.
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import colors
import numpy as np
import pandas as pd
import rasterio
from rasterio.features import geometry_mask
from rasterio.transform import from_origin, array_bounds
from rasterio.warp import reproject, transform_bounds, Resampling
from pyproj import CRS, Transformer
from scipy.ndimage import correlate, minimum_filter
import shapely
from shapely.geometry import box, shape, mapping
from shapely.ops import transform, unary_union
import requests

# **Step 3**: Define functions, constants and data-source configuration
# Original notebook and external DEM/building data endpoints. These are fixed
# provider locations rather than arbitrary visitor-supplied download URLs.
SOURCE_NOTEBOOK = "https://tinyurl.com/CT-TWITool"
APP_VERSION = "2.1.0"
# Default matches the original Streamlit v1.1.9 exported raster equation;
# an explicit compatibility option preserves the prior notebook convention.
TWI_FORMULAS = {
    "standard": "ln(N * 30 m / tan(max(slope_deg, min_slope_deg)))",
    "legacy": "ln((N + 1) * 30 m / tan(max(slope_deg, min_slope_deg)))",
}
DEM_URL = "https://s3.amazonaws.com/elevation-tiles-prod/skadi"
SVI_ID = "1fyp6k1kER9lnPvZuvNNGY-lCPle2noGt"
OPEN_BUILDINGS_URL = "https://storage.googleapis.com/open-buildings-data/v3/polygons_s2_level_6_gzip_no_header"
# Spatial resolution and bounded resource limits for a shared web application.
# NODATA is the explicit on-disk raster sentinel, not a valid elevation value.
RESOLUTION = 30
MAX_PIXELS = 1_000_000
MAX_TILES = 8
MAX_BUILDINGS = 50_000
MAX_MAP_BUILDINGS = 8_000
NODATA = -9999.0
# D8 direction codes: north, northeast, east, southeast, south, southwest,
# west, northwest. They match the direction mapping in the original notebook.
D8 = (64, 128, 1, 2, 4, 8, 16, 32)
# Complete original 3,108-row county catalog; layer labels, units and colors.
CATALOG_PATH = Path(__file__).with_name("county_catalog.csv")
LAYERS = {
    "dem": ("Elevation", "Elevation (m)", colors.LinearSegmentedColormap.from_list("elevation", ["#3333ff","#009900","#66cc66","#cc9966","#ffffff"])),
    "slope": ("Slope", "Slope (degrees)", colors.LinearSegmentedColormap.from_list("slope", ["green","yellow","red"])),
    "accum": ("Flow accumulation", "Contributing cells (log scale)", plt.cm.cubehelix),
    "twi": ("Topographic Wetness Index", "TWI (dimensionless)", colors.LinearSegmentedColormap.from_list("twi", ["white","lightblue","blue"])),
}
FILENAMES = {"dem":"DEM.tif", "slope":"slope.tif", "accum":"accum_d8.tif", "twi":"TWI_results.tif"}


# All terrain outputs share an immutable projected grid.
@dataclass(frozen=True)
class GridSpec:
    crs: CRS
    transform: rasterio.Affine
    width: int
    height: int

    @property
    def bounds(self):
        return array_bounds(self.height, self.width, self.transform)

    @property
    def pixels(self):
        return self.width * self.height

    # A compressed GeoTIFF profile with a single 32-bit floating-point band.
    @property
    def profile(self):
        return dict(driver="GTiff", crs=self.crs, transform=self.transform,
                    width=self.width, height=self.height, count=1,
                    dtype="float32", nodata=NODATA, compress="deflate")


# **Step 4**: Select your location of interest
# Validate geographic input and construct a common metric analysis grid.
def clean_aoi(geom):
    """Validate and repair polygon input; reject ambiguous dateline/polar AOIs."""
    if geom is None or geom.is_empty:
        raise ValueError("Select a nonempty polygon or rectangle.")
    # Repair invalid rings; preserve only polygonal components.
    geom = shapely.make_valid(geom)
    if geom.geom_type == "GeometryCollection":
        geom = unary_union([x for x in geom.geoms if x.geom_type in ("Polygon", "MultiPolygon")])
    if geom.geom_type not in ("Polygon", "MultiPolygon") or geom.is_empty or geom.area <= 0:
        raise ValueError("The area of interest must contain a valid polygon.")
    # Restrict the geographic extent to the supported UTM domain and
    # exclude very large or dateline-crossing areas.
    w, s, e, n = geom.bounds
    if not all(math.isfinite(x) for x in (w,s,e,n)) or w < -180 or e > 180 or s < -80 or n > 84:
        raise ValueError("Use longitude -180 to 180 and latitude -80 to 84 (UTM coverage).")
    if e-w > 4 or n-s > 4:
        raise ValueError("Select a smaller region; dateline-crossing regions are not supported.")
    return geom


# Create a north-up UTM grid with 30 m square cells and the exact AOI mask.
def make_grid(aoi, buffer_m=0, max_pixels=MAX_PIXELS):
    aoi = clean_aoi(aoi)
    if not math.isfinite(buffer_m) or not 0 <= buffer_m <= 3000:
        raise ValueError("Buffer must be between 0 and 3,000 m.")
    # Select the UTM zone and hemisphere from the centroid. Metric units
    # ensure slopes and specific contributing area use consistent lengths.
    lon, lat = aoi.centroid.x, aoi.centroid.y
    zone = max(1, min(60, int((lon+180)//6)+1))
    crs = CRS.from_epsg((32600 if lat >= 0 else 32700)+zone)
    geom_m = transform(Transformer.from_crs(4326, crs, always_xy=True).transform, aoi)
    # Expand the processing rectangle by the requested routing buffer,
    # then snap all edges outward to whole 30 m grid boundaries.
    w,s,e,n = geom_m.bounds
    w = math.floor((w-buffer_m)/RESOLUTION)*RESOLUTION
    s = math.floor((s-buffer_m)/RESOLUTION)*RESOLUTION
    e = math.ceil((e+buffer_m)/RESOLUTION)*RESOLUTION
    n = math.ceil((n+buffer_m)/RESOLUTION)*RESOLUTION
    spec = GridSpec(crs, from_origin(w,n,RESOLUTION,RESOLUTION),
                    int(round((e-w)/RESOLUTION)), int(round((n-s)/RESOLUTION)))
    if min(spec.width,spec.height) < 3:
        raise ValueError("Choose a slightly larger area (at least 3 × 3 analysis cells).")
    if spec.pixels > max_pixels:
        raise ValueError(f"Analysis grid contains {spec.pixels:,} cells; limit is {max_pixels:,}. Reduce the region or buffer.")
    # Rasterize the true polygon by cell center; later mask out buffer cells.
    aoi_mask = geometry_mask([mapping(geom_m)],out_shape=(spec.height,spec.width),
                             transform=spec.transform,invert=True)
    if not aoi_mask.any():
        raise ValueError("The area is too small to contain a 30 m cell center.")
    return spec,aoi_mask,geom_m


# **Step 5**: Download 30-m DEM (SRTM-based terrain mosaic)
# The notebook used elevation.clip() with its default Mapzen mosaic, which
# includes SRTM and other elevation products depending on location.
# Fetch the same Skadi tiles directly, avoiding notebook-only GDAL commands.
def tile_names(bounds):
    w,s,e,n=bounds
    if w < -180 or e > 180 or s < -90 or n > 90 or e-w > 10:
        raise ValueError("DEM tile request is outside supported bounds.")
    # Determine every integer-degree tile that intersects the bounding box.
    names=[]
    for lat in range(math.floor(s),math.ceil(n)):
        for lon in range(math.floor(w),math.ceil(e)):
            name=f"{'N' if lat>=0 else 'S'}{abs(lat):02d}{'E' if lon>=0 else 'W'}{abs(lon):03d}"
            names.append(name)
    if not names or len(names)>MAX_TILES:
        raise ValueError(f"Select a smaller region (maximum {MAX_TILES} one-degree DEM tiles).")
    return names


# Shared bounded downloader for DEM and building-provider archives.
def download(url, dest, max_bytes=150*1024**2, allow_missing=False):
    """Bound memory/disk; never accept arbitrary URLs supplied by visitors."""
    dest=Path(dest)
    try:
        with requests.get(url, stream=True, timeout=(15,90)) as r:
            if r.status_code==404 and allow_missing:
                return False
            r.raise_for_status()
            # Check the advertised size and enforce the limit on actual chunks.
            size=int(r.headers.get("Content-Length") or 0)
            if size>max_bytes:
                raise ValueError("A source download exceeds the size limit; choose a smaller region or use a local workstation.")
            total=0
            with dest.open("wb") as f:
                for chunk in r.iter_content(chunk_size=1024*1024):
                    total+=len(chunk)
                    if total>max_bytes:
                        raise ValueError("A source download exceeds the size limit.")
                    f.write(chunk)
            if not total:
                raise ValueError("The source returned an empty file.")
        return True
    # Remove partial files on network, size-limit or other download failure.
    except Exception:
        dest.unlink(missing_ok=True)
        raise


# Safely decompress one SRTM-style HGT tile; validate its binary sample count.
def bounded_gunzip(src, dst, limit=28*1024**2):
    total=0
    with gzip.open(src,"rb") as f, Path(dst).open("wb") as out:
        while chunk:=f.read(1024*1024):
            total+=len(chunk)
            if total>limit:
                raise ValueError("Unexpected DEM tile size.")
            out.write(chunk)
    if total!=3601*3601*2:
        raise ValueError("A DEM tile did not contain the expected 3601 × 3601 SRTM-style samples.")


# Project each source DEM onto the common metric grid with bilinear resampling.
def warp_dem(src, spec, output):
    if not src.crs:
        raise ValueError("DEM must have a valid coordinate reference system.")
    temp=np.full(output.shape,NODATA,dtype=np.float32)
    # Use the GDAL band and source nodata metadata; avoid reading a giant source in memory.
    reproject(source=rasterio.band(src,1),destination=temp,
              src_transform=src.transform,src_crs=src.crs,
              src_nodata=src.nodata,dst_transform=spec.transform,dst_crs=spec.crs,
              dst_nodata=NODATA,resampling=Resampling.bilinear,num_threads=1)
    # Merge valid elevations only, so NoData in one tile cannot erase others.
    valid=np.isfinite(temp) & (temp!=NODATA)
    output[valid]=temp[valid]


# Select one of three DEM paths: artificial demo, uploaded GeoTIFF, live tiles.
def acquire_dem(spec, work, source, upload=None, progress=lambda _:None):
    out=np.full((spec.height,spec.width),NODATA,np.float32)
    if source=="sample":
        # Deterministic artificial terrain: descending valley, hills and a depression.
        r,c=np.indices(out.shape,dtype=np.float32)
        x=(c-(spec.width-1)/2)/max(spec.width-1,1)
        y=r/max(spec.height-1,1)
        return (185-55*y+75*x*x+6*np.sin(x*14+y*7)
                -9*np.exp(-((x-.18)**2+(y-.45)**2)/.007)).astype(np.float32)
    # Uploaded elevation must be a georeferenced single-band raster in meters.
    if source=="upload":
        if not upload:
            raise ValueError("Upload an elevation GeoTIFF first.")
        p=work/"uploaded_dem.tif"
        p.write_bytes(upload)
        with rasterio.open(p) as src:
            if src.count != 1:
                raise ValueError("Upload a single-band elevation GeoTIFF, with elevations in meters.")
            warp_dem(src,spec,out)
        return out
    if source!="mapzen":
        raise ValueError("Unknown DEM source.")
    # Convert the buffered UTM grid back to geographic coordinates to
    # discover tiles, then warp each tile into the destination array.
    bounds=transform_bounds(spec.crs,4326,*spec.bounds,densify_pts=21)
    names=tile_names(bounds)
    for idx,name in enumerate(names,1):
        progress(f"Downloading terrain tile {idx}/{len(names)}: {name}")
        p=work/(name+".hgt.gz"); hgt=work/(name+".hgt")
        if not download(f"{DEM_URL}/{name[:3]}/{name}.hgt.gz",p,max_bytes=28*1024**2,allow_missing=True):
            continue
        try:
            bounded_gunzip(p,hgt)
            with rasterio.open(hgt) as src:
                warp_dem(src,spec,out)
        # Dispose of each downloaded source immediately after its contribution.
        finally:
            p.unlink(missing_ok=True); hgt.unlink(missing_ok=True)
    return out


# Raster export helper, also used to stage the DEM for PySheds routing.
# The array and validity mask agree with the declared NoData sentinel.
def save_raster(path,data,spec):
    data=np.asarray(data,dtype=np.float32)
    valid=np.isfinite(data)&(data!=NODATA)
    with rasterio.open(path,"w",**spec.profile) as dst:
        dst.write(np.where(valid,data,NODATA).astype(np.float32),1)
        dst.write_mask(valid.astype(np.uint8)*255)


# **Step 6**: Calculate slope from DEM
def slope_degrees(dem):
    """Horn-style 3 × 3 slope on a 30 m metric grid; void neighbors are excluded."""
    valid=np.isfinite(dem)&(dem!=NODATA)
    clean=np.where(valid,dem,0.0).astype(np.float64)
    # Horn's weighted 3 x 3 finite-difference kernels estimate elevation
    # gradients along the two grid axes. Divide by the metric cell width.
    kx=np.array([[-1,0,1],[-2,0,2],[-1,0,1]],dtype=float)/(8*RESOLUTION)
    ky=kx.T
    dx=correlate(clean,kx,mode="nearest")
    dy=correlate(clean,ky,mode="nearest")
    # Gradient magnitude gives rise/run; arctangent converts it to slope angle.
    slope=np.degrees(np.arctan(np.hypot(dx,dy))).astype(np.float32)
    # A missing elevation in the local 3 x 3 kernel invalidates the slope.
    slope[~minimum_filter(valid,size=3,mode="nearest")]=np.nan
    return slope


# Helper for Step 8: reusable topographic wetness index (TWI) formula.
# Declared here so Step 7 can call it after generating flow accumulation.
def calculate_twi(acc,slope,min_slope=0.1,convention="standard"):
    """Calculate TWI using total D8 contributing cells including the target cell."""
    if convention not in TWI_FORMULAS:
        raise ValueError("Unknown TWI convention.")
    if not 0.01 <= min_slope <= 5:
        raise ValueError("Minimum slope must be between 0.01 and 5 degrees.")
    # Missing or invalid accumulation/slope inputs stay NoData.
    result=np.full(acc.shape,np.nan,np.float32)
    good=np.isfinite(acc)&(acc>0)&np.isfinite(slope)&(slope>=0)
    # Floor slope angles to prevent undefined TWI on perfectly flat cells;
    # NumPy trigonometric functions require radians.
    angle=np.deg2rad(np.maximum(slope[good],min_slope))
    # PySheds D8 accumulation already includes the current cell. N × cell
    # width gives specific contributing area (m² per m of contour width).
    # Standard v2.0 is consistent with v1.1.9; legacy adds one extra cell
    # solely to reproduce the preceding CT-TWI notebook-derived convention.
    contributing = acc[good] + (1 if convention == "legacy" else 0)
    result[good]=np.log(contributing*RESOLUTION/np.tan(angle))
    return result


# **Step 7**: Generate flow accumulation
# Orchestrate slope calculation (Step 6), hydrologic conditioning and D8
# flow accumulation (Step 7), and the wetness index (Step 8).
def terrain_analysis(dem,spec,mask,work,min_slope,progress=lambda _:None,twi_convention="standard"):
    valid=np.isfinite(dem)&(dem!=NODATA)
    # Require at least 90% DEM coverage in the actual AOI. Report gaps
    # elsewhere because missing cells may interrupt upstream drainage paths.
    if (valid&mask).sum()/mask.sum()<0.90:
        raise ValueError("Less than 90% of the selected area has valid DEM coverage. Use a different location or upload a DEM that covers the study area.")
    if not valid.all():
        progress("DEM contains gaps or incomplete buffer coverage; flow routing may be truncated at missing cells.")
    progress("Calculating slope and conditioning DEM for D8 flow routing")
    # Step 6: Calculate slope using the original, unconditioned DEM.
    slope=slope_degrees(dem)
    p=work/"routing_dem.tif"; save_raster(p,dem,spec)
    if not hasattr(np,"in1d"):
        # pysheds 0.5 still references NumPy's removed in1d.
        np.in1d=np.isin
    from pysheds.grid import Grid
    # Step 7: Condition the DEM for hydrologic routing using PySheds.
    grid=Grid.from_raster(str(p))
    z=grid.read_raster(str(p))
    # Remove local pits, fill closed depressions, and resolve flat areas
    # to support downstream routing through depressions and flats.
    filled=grid.fill_pits(z)
    flooded=grid.fill_depressions(filled)
    inflated=grid.resolve_flats(flooded)
    progress("Calculating D8 flow accumulation and topographic wetness")
    # Direct each cell to a downslope neighbor; count contributing cells.
    # Values are cell counts, not watershed area in square meters.
    direction=grid.flowdir(inflated,dirmap=D8,nodata_out=np.int64(0))
    acc=np.asarray(grid.accumulation(direction,dirmap=D8,nodata_out=0),dtype=np.float32)
    acc[~valid]=np.nan
    # **Step 8**: Calculate and map topographic wetness index (TWI)
    # Compute the wetness raster here; its map is rendered in Step 11.
    twi=calculate_twi(acc,slope,min_slope,twi_convention)
    layers={"dem":np.where(valid,dem,np.nan),"slope":slope,"accum":acc,"twi":twi}
    # Buffer cells influence routing but are not part of the user AOI.
    # Apply the exact polygon mask after all derivatives are computed.
    for k,a in layers.items():
        layers[k]=np.where(mask & np.isfinite(a),a,np.nan).astype(np.float32)
    if not np.isfinite(layers["twi"]).any():
        raise ValueError("No valid TWI cells were produced; check DEM coverage and study area.")
    return layers


# Shared archive helper for Steps 4 and 9: bound extraction size and reject
# paths that escape the working directory or create a symbolic link.
def safe_unzip(path,dest,max_bytes=1024**3):
    dest=Path(dest).resolve(); dest.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(path) as z:
        infos=z.infolist()
        if len(infos)>1000 or sum(i.file_size for i in infos)>max_bytes:
            raise ValueError("ZIP contents exceed the extraction limit.")
        for i in infos:
            target=(dest/i.filename).resolve()
            if not target.is_relative_to(dest) or (i.external_attr>>16)&0o170000==0o120000:
                raise ValueError("ZIP contains an unsafe path or symlink.")
            if i.is_dir():
                target.mkdir(parents=True,exist_ok=True)
            else:
                target.parent.mkdir(parents=True,exist_ok=True)
                with z.open(i) as s, target.open("wb") as d:
                    shutil.copyfileobj(s,d)
    return dest


# Step 4 helper: read an uploaded GeoJSON or shapefile ZIP. Keep its geometry,
# reproject it to WGS84, and dissolve all features into one valid AOI.
def uploaded_boundary(filename,content):
    with TemporaryDirectory(prefix="topotool_aoi_") as tmp:
        work=Path(tmp)
        path=work/("boundary.zip" if filename.lower().endswith(".zip") else "boundary.geojson")
        path.write_bytes(content)
        if path.suffix==".zip":
            d=safe_unzip(path,work/"shp",max_bytes=100*1024**2)
            shapes=list(d.rglob("*.shp"))
            if len(shapes)!=1:
                raise ValueError("ZIP must contain one complete polygon shapefile.")
            path=shapes[0]
        gdf=gpd.read_file(path)
        if gdf.crs is None:
            raise ValueError("Boundary has no CRS. Include a .prj file or use WGS84 GeoJSON.")
        if gdf.empty:
            raise ValueError("Boundary file has no features.")
        return clean_aoi(gdf.to_crs(4326).geometry.union_all())


# **Step 9**: Download building footprint data for your location of interest
# Read the state, county and Figshare URL table from the original notebook.
def county_catalog():
    with CATALOG_PATH.open(newline="") as f:
        return list(csv.DictReader(f))


# Normalize state/county labels from separate data sources before matching.
def canon(value):
    return re.sub("[^a-z0-9]","",str(value).lower())


# Automatically identify which U.S. county archives cover the study area.
def us_counties_for_aoi(aoi,work,progress):
    import gdown
    progress("Downloading the source notebook’s SVI county boundaries")
    p=work/"SVI_2020.zip"
    result=gdown.download(id=SVI_ID,output=str(p),quiet=True)
    if not result or not p.exists() or not zipfile.is_zipfile(p):
        raise ValueError("The SVI county archive is unavailable. Select county archives manually instead.")
    if p.stat().st_size > 350*1024**2:
        raise ValueError("SVI archive exceeds the cloud size limit; select counties manually.")
    d=safe_unzip(p,work/"svi")
    shp=list(d.rglob("SVI_2020.shp"))
    if len(shp)!=1:
        raise ValueError("The source SVI archive does not contain the expected shapefile.")
    # SVI is tract-level in some distributions; only unique intersecting counties are required.
    import pyogrio
    info=pyogrio.read_info(shp[0]); crs=info.get("crs")
    if not crs:
        raise ValueError("SVI boundary CRS is missing.")
    # Read only features near the AOI in the source CRS, then use the actual
    # polygon intersection to identify unique county names.
    local=transform(Transformer.from_crs(4326,crs,always_xy=True).transform,aoi)
    us=gpd.read_file(shp[0],bbox=local.bounds,columns=["STATE","COUNTY"])
    if us.empty:
        raise ValueError("No US SVI boundary intersects this area; try manual selection.")
    names=us.loc[us.intersects(local),["STATE","COUNTY"]].drop_duplicates()
    # Match identified county labels to downloadable archive URLs.
    lookup={(canon(r["state"]),canon(r["county"])):r for r in county_catalog()}
    records=[]; misses=[]
    for state,county in names.itertuples(index=False,name=None):
        key=(canon(state),canon(county))
        match=lookup.get(key)
        # County suffix may be present in one dataset but not the other.
        if not match and key[1].endswith("county"):
            match=lookup.get((key[0],key[1][:-6]))
        if not match:
            match=lookup.get((key[0],key[1]+"county"))
        if match:
            records.append(match)
        else:
            misses.append(f"{state} / {county}")
    if misses:
        raise ValueError("County catalog matching failed for "+", ".join(misses[:5])+". Use manual selection of every intersecting county.")
    return records


# **Step 10**: Identify building footprints in your location of interest
# Shared vector helpers maintain a consistent WGS84 polygon schema.
def empty_buildings():
    return gpd.GeoDataFrame({"geometry":[]},geometry="geometry",crs="EPSG:4326")


# Clip a U.S. county footprint shapefile to the exact AOI.
def clip_building_file(path,aoi):
    import pyogrio
    info=pyogrio.read_info(path)
    crs=info.get("crs")
    if not crs:
        raise ValueError("Building dataset lacks CRS.")
    local=transform(Transformer.from_crs(4326,crs,always_xy=True).transform,aoi)
    # Spatially prefilter at the source to avoid loading a complete county.
    gdf=gpd.read_file(path,bbox=local.bounds)
    if gdf.empty:
        return empty_buildings()
    gdf.geometry=gdf.geometry.make_valid()
    return gpd.clip(gdf,local,keep_geom_type=True).to_crs(4326)


# Merge the clipped polygon pieces and enforce the total feature limit.
def combine_buildings(frames):
    frames=[x for x in frames if not x.empty]
    if not frames:
        return empty_buildings()
    out=gpd.GeoDataFrame(pd.concat(frames,ignore_index=True),geometry="geometry",crs=4326)
    out=out[out.geometry.geom_type.isin(["Polygon","MultiPolygon"]) & ~out.geometry.is_empty].copy()
    if len(out)>MAX_BUILDINGS:
        raise ValueError(f"More than {MAX_BUILDINGS:,} building footprints intersect the AOI; select a smaller area.")
    return out


# Steps 9–10 (U.S. source): download the original county ZIPs, find the
# expected building shapefile, clip it, preserve attributes, and merge results.
def us_buildings(aoi,work,records,progress):
    if not records:
        raise ValueError("Select at least one county covering the AOI.")
    if len(records)>4:
        raise ValueError("Select a smaller area intersecting at most four county archives.")
    frames=[]
    for i,r in enumerate(records,1):
        progress(f"Downloading US building data {i}/{len(records)}: {r['state']} / {r['county']}")
        # Records are drawn only from the bundled, original notebook catalog.
        if not re.fullmatch(r"https://ndownloader\.figshare\.com/files/\d+",r["url"]):
            raise ValueError("Invalid county catalog URL.")
        p=work/f"county_{i}.zip"
        download(r["url"],p,max_bytes=200*1024**2)
        d=safe_unzip(p,work/f"county_{i}")
        # Locate the provider's building shapefile inside the extracted archive.
        expected=f"{r['state']}_{r['county']}_building.shp".lower()
        choices=[x for x in d.rglob("*.shp") if x.name.lower()==expected]
        if not choices:
            choices=[x for x in d.rglob("*.shp") if x.stem.lower().endswith("_building")]
        if len(choices)!=1:
            raise ValueError("Building archive does not contain the expected county shapefile.")
        # Apply the Step 10 polygon clip while retaining county provenance.
        frame=clip_building_file(choices[0],aoi)
        frame["source_county"]=r["state"]+" / "+r["county"]
        frames.append(frame)
        shutil.rmtree(d); p.unlink(missing_ok=True)
        if sum(len(g) for g in frames)>MAX_BUILDINGS:
            raise ValueError("Building footprint count exceeds the processing limit.")
    return combine_buildings(frames)


# Steps 9–10 (Google source): retrieve only the relevant public level-6 S2
# tiles, select candidates by centroid, and clip their polygon geometries.
def open_buildings(aoi,work,progress):
    from s2sphere import RegionCoverer,LatLng,LatLngRect
    w,s,e,n=aoi.bounds
    rect=LatLngRect.from_point_pair(LatLng.from_degrees(s,w),LatLng.from_degrees(n,e))
    # S2 geographic cells determine which compressed v3 tile files are needed.
    coverer=RegionCoverer(); coverer.min_level=6; coverer.max_level=6; coverer.max_cells=64
    tokens=[c.to_token() for c in coverer.get_covering(rect)]
    if len(tokens)>4:
        raise ValueError("The selected area intersects too many Open Buildings tiles.")
    frames=[]; count=0; found=0
    for i,token in enumerate(tokens,1):
        progress(f"Reading Open Buildings v3 tile {i}/{len(tokens)}")
        p=work/f"{token}.csv.gz"
        if not download(f"{OPEN_BUILDINGS_URL}/{token}_buildings.csv.gz",p,max_bytes=350*1024**2,allow_missing=True):
            continue
        found+=1
        # The v3 polygons file is a headerless CSV.GZ. Process in bounded
        # chunks because tiles may contain millions of building records.
        names=["latitude","longitude","area_in_meters","confidence","geometry","full_plus_code"]
        for chunk in pd.read_csv(p,compression="gzip",header=None,names=names,chunksize=50_000):
            # Cheap bounding-box screening precedes exact geometric tests.
            candidates=chunk[(chunk.longitude.between(w,e))&(chunk.latitude.between(s,n))].copy()
            if candidates.empty:
                continue
            # Original Open Buildings workflow selects footprints by centroid within AOI.
            pts=shapely.points(candidates.longitude.to_numpy(),candidates.latitude.to_numpy())
            candidates=candidates.loc[shapely.intersects(aoi,pts)].copy()
            if candidates.empty:
                continue
            # Parse the kept WKT polygons, repair invalid polygons and clip.
            # Preserve attributes such as footprint area and confidence.
            candidates["geometry"]=shapely.from_wkt(candidates.geometry.to_numpy(),on_invalid="ignore")
            frame=gpd.GeoDataFrame(candidates,geometry="geometry",crs=4326)
            frame=frame[frame.geometry.notna()].copy()
            frame.geometry=frame.geometry.make_valid()
            frame=gpd.clip(frame,aoi,keep_geom_type=True)
            frames.append(frame)
            count+=len(frame)
            if count>MAX_BUILDINGS:
                raise ValueError("Building footprint count exceeds the processing limit.")
        p.unlink(missing_ok=True)
    if not found:
        raise ValueError("No Open Buildings v3 tile is available here; check dataset coverage.")
    out=combine_buildings(frames)
    # A successful run can be partial when a provider tile is unavailable;
    # carry this coverage warning into the result metadata.
    if found<len(tokens):
        out.attrs["missing_tiles"]=len(tokens)-found
    return out


# **Steps 9–10 (automatic)**: Select the appropriate building source.
# Restore the original v1.1.9 automatic option, but defer all network
# operations until the visitor actually clicks Run. The geographic filter
# only avoids needless national SVI downloads; it does NOT prove coverage.
US_SEARCH_REGIONS = (
    (-125, 24, -66, 50), (-180, 51, -129, 72), (172, 51, 180, 72),
    (-161, 18, -154, 23), (-68, 17, -64, 19), (144, 13, 146, 21),
    (-171, -15, -168, -10),
)


def possibly_us_coverage(aoi):
    """True when the AOI intersects a broad U.S./territory screening box."""
    w,s,e,n = aoi.bounds
    return any(w<x2 and e>x1 and s<y2 and n>y1 for x1,y1,x2,y2 in US_SEARCH_REGIONS)


def automatic_buildings(aoi, work, progress=lambda _:None):
    """Prefer confirmed U.S. county data; otherwise try Google Open Buildings.

    Return footprints, resolved source, status, warnings and attempted sources.
    No provider failure prevents completed terrain results from being delivered.
    A successful empty U.S. result remains a valid empty result, not an error.
    """
    notes=[]; attempted=[]
    if possibly_us_coverage(aoi):
        attempted.append("us_auto")
        progress("Automatic buildings: checking the U.S. county index")
        try:
            records=us_counties_for_aoi(aoi,work,progress)
            frame=us_buildings(aoi,work,records,progress)
            return frame,"us_auto",("Completed" if len(frame) else "Completed — no intersecting footprints"),notes,attempted
        except Exception as e:
            notes.append(f"Automatic U.S. building retrieval was unavailable: {type(e).__name__}: {str(e)[:160]}. Trying Google Open Buildings.")
    attempted.append("google")
    progress("Automatic buildings: checking Google Open Buildings coverage")
    try:
        frame=open_buildings(aoi,work,progress)
        return frame,"google",("Completed" if len(frame) else "Completed — no intersecting footprints"),notes,attempted
    except Exception as e:
        notes.append(f"Automatic Google Open Buildings retrieval was unavailable: {type(e).__name__}: {str(e)[:160]}. Terrain results remain available.")
        return empty_buildings(),"none","Unavailable",notes,attempted


# **Step 11**: Map building footprints and topographic wetness index
# Derive the display scales from valid cells only. Accumulation is displayed
# logarithmically without changing the underlying GIS raster values.
def layer_norm(key,arr):
    vals=arr[np.isfinite(arr)]
    if not vals.size:
        return colors.Normalize(0,1)
    if key=="accum":
        positive=vals[vals>0]
        maxval=max(1.00001,float(positive.max())) if positive.size else 1.00001
        return colors.LogNorm(1,maxval,clip=True)
    lo=float(vals.min()); hi=float(vals.max())
    if hi<=lo:
        hi=lo+max(0.001,abs(lo)*0.00001)
    return colors.Normalize(lo,hi,clip=True)


# Summarize the scientific output, excluding masked or non-finite values.
def stats_for(layers):
    rows=[]
    for k,data in layers.items():
        a=data[np.isfinite(data)]
        rows.append(dict(layer=LAYERS[k][0],valid_cells=int(a.size),
                         minimum=float(a.min()) if a.size else None,
                         mean=float(a.mean()) if a.size else None,
                         maximum=float(a.max()) if a.size else None))
    return rows


# Build the notebook-style 2 x 2 comparison of DEM, accumulation, slope and TWI.
# Save both PNG (web preview) and PDF (download), with metric coordinate labels.
def figures(layers,spec):
    fig,axes=plt.subplots(2,2,figsize=(12,9),layout="constrained")
    for ax,k in zip(axes.flat,("dem","accum","slope","twi")):
        data=layers[k]
        label,unit,cmap=LAYERS[k]; norm=layer_norm(k,data)
        im=ax.imshow(data,cmap=cmap,norm=norm,extent=(spec.bounds[0],spec.bounds[2],spec.bounds[1],spec.bounds[3]))
        ax.set_title(label); ax.set_xlabel("Easting (m)"); ax.set_ylabel("Northing (m)")
        ax.ticklabel_format(style="plain",useOffset=False)
        fig.colorbar(im,ax=ax,shrink=.8,label=unit)
    png=io.BytesIO(); pdf=io.BytesIO()
    fig.savefig(png,format="png",dpi=140); fig.savefig(pdf,format="pdf")
    plt.close(fig)
    return png.getvalue(),pdf.getvalue()


# Interactive map: overlay the four rasters on a geographic basemap,
# optionally add building polygons, and display a legend for each layer.
def result_map(aoi,layers,spec,buildings):
    w,s,e,n=aoi.bounds; m=folium.Map(location=[(s+n)/2,(w+e)/2],zoom_start=12,tiles=None)
    folium.TileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}",attr="Tiles © Esri",name="Light basemap").add_to(m)
    folium.TileLayer("OpenStreetMap",name="Street map").add_to(m)
    # ImageOverlay requires georeferencing in Web Mercator for accurate Leaflet placement.
    from rasterio.warp import calculate_default_transform
    t,wd,ht=calculate_default_transform(spec.crs,3857,spec.width,spec.height,*spec.bounds)
    # Keep browser-sized visual rasters while preserving native GIS exports.
    scale=max(1,wd/1000,ht/1000)
    if scale>1:
        t=t*rasterio.Affine.scale(scale,scale); wd=math.ceil(wd/scale); ht=math.ceil(ht/scale)
    bounds_merc=array_bounds(ht,wd,t)
    ww,ss,ee,nn=transform_bounds(3857,4326,*bounds_merc,densify_pts=21)
    legends=[]
    # Reproject visualization copies into Web Mercator and convert valid
    # values to RGBA colors; transparent NoData cells reveal the basemap.
    for k in ("dem","slope","accum","twi"):
        a=layers[k]; arr=np.full((ht,wd),np.nan,np.float32)
        reproject(a,arr,src_transform=spec.transform,src_crs=spec.crs,src_nodata=np.nan,
                  dst_transform=t,dst_crs=3857,dst_nodata=np.nan,resampling=Resampling.nearest)
        label,unit,cmap=LAYERS[k]; norm=layer_norm(k,a)
        rgba=(cmap(norm(np.ma.masked_invalid(arr)))*255).astype(np.uint8)
        rgba[~np.isfinite(arr),3]=0
        folium.raster_layers.ImageOverlay(image=rgba,bounds=[[ss,ww],[nn,ee]],name=label,opacity=.82,
                                         show=k=="twi",interactive=True,mercator_project=False).add_to(m)
        lo,hi=norm.vmin,norm.vmax
        # Legend uses colors and numeric labels from the same normalization as the overlay.
        stops=np.geomspace(lo,hi,6) if k=="accum" else np.linspace(lo,hi,6)
        gradient=", ".join(colors.to_hex(cmap(norm(v))) for v in stops)
        legends.append(f"<div style='margin:6px 0'><b>{unit}</b><div style='height:7px;background:linear-gradient(90deg,{gradient})'></div><div style='display:flex;justify-content:space-between'><span>{lo:.2g}</span><span>{hi:.2g}</span></div></div>")
    # Limit browser rendering only; GIS exports retain the full accepted
    # footprint collection even if the interactive overlay is omitted.
    if not buildings.empty and len(buildings)<=MAX_MAP_BUILDINGS:
        folium.GeoJson(buildings[["geometry"]].to_json(),name="Building footprints",show=False,
                       style_function=lambda _:{"color":"#c92531","weight":1,"fillColor":"#e23545","fillOpacity":.45}).add_to(m)
    folium.GeoJson(mapping(aoi),name="Study area",style_function=lambda _:{"color":"#172d46","weight":2,"fillOpacity":0}).add_to(m)
    folium.LayerControl(collapsed=False).add_to(m)
    m.fit_bounds([[s,w],[n,e]])
    legend_body="".join(legends)
    m.get_root().html.add_child(folium.Element(f"<div style='position:fixed;bottom:25px;left:12px;z-index:9999;background:white;border:1px solid #aaa;border-radius:6px;padding:9px;width:225px;font:11px Arial;color:#111;box-shadow:0 2px 7px #7775'>{legend_body}</div>"))
    return m.get_root().render()


# **Step 12**: Save your results and download to your computer
# End-to-end workflow called by the Streamlit button. The numbered comments
# below show the execution order corresponding to the twelve notebook steps.
def run_analysis(aoi,source,upload,buffer_m,min_slope,building_mode="none",counties=None,progress:Callable[[str],None]=lambda _:None,study_name="",twi_convention="standard",requested_building_mode=None):
    # Step 4: Prepare the selected AOI, 30 m metric grid and polygon mask.
    spec,mask,geom_m=make_grid(aoi,buffer_m)
    notes=[]
    # Each run has its own temporary working directory, automatically cleaned
    # up when the run finishes or raises an exception.
    with TemporaryDirectory(prefix="ct_twi_") as temp:
        work=Path(temp); output=work/"results"; output.mkdir()
        progress("Preparing the 30 m metric analysis grid")
        # Step 5: Acquire the DEM from the selected elevation source.
        dem=acquire_dem(spec,work,source,upload,progress)
        def report(msg):
            if msg.startswith("DEM contains gaps"):
                notes.append(msg)
            progress(msg)
        # Step 6: Calculate slope from DEM.
        # Step 7: Generate D8 flow direction and accumulation.
        # Step 8: Calculate the topographic wetness index and mask to AOI.
        layers=terrain_analysis(dem,spec,mask,work,min_slope,report,twi_convention)
        # Step 9: Download optional U.S. or Google building data.
        # Step 10: Identify and clip building polygons in the actual AOI.
        buildings=empty_buildings(); building_status="Not requested"
        requested_building_mode=requested_building_mode or building_mode
        resolved_building_source="none"; attempted_building_sources=[]
        if building_mode=="auto":
            (buildings,resolved_building_source,building_status,
             auto_notes,attempted_building_sources)=automatic_buildings(aoi,work,progress)
            notes.extend(auto_notes)
        elif building_mode!="none":
            attempted_building_sources.append(building_mode)
            try:
                if building_mode in ("us_auto","us_manual"):
                    records=us_counties_for_aoi(aoi,work,progress) if building_mode=="us_auto" else counties
                    buildings=us_buildings(aoi,work,records,progress)
                elif building_mode=="google":
                    buildings=open_buildings(aoi,work,progress)
                else:
                    raise ValueError("Unknown building source.")
                resolved_building_source=building_mode
                building_status="Completed" if len(buildings) else "Completed — no intersecting footprints"
            # Footprint retrieval is optional: keep terrain and report failure.
            except Exception as e:
                building_status="Unavailable"
                notes.append(f"Building footprints could not be retrieved: {type(e).__name__}: {str(e)[:200]}. Terrain results remain available.")
        elif requested_building_mode!="none":
            building_status="Skipped by user (terrain only)"
        # Shared warnings for automatic and explicitly chosen data sources.
        if buildings.attrs.get("missing_tiles"):
            notes.append(f"{buildings.attrs['missing_tiles']} Open Buildings tile(s) were unavailable; building coverage may be incomplete.")
        if resolved_building_source=="us_manual":
            notes.append("U.S. building coverage is restricted to your manually selected county archives.")
        if len(buildings)>MAX_MAP_BUILDINGS:
            notes.append(f"All {len(buildings):,} footprints are exported; the interactive map omits the building overlay above {MAX_MAP_BUILDINGS:,} features.")
        # Prepare native-grid georeferenced rasters and vectors for the final export.
        progress("Creating georeferenced files, figures, and interactive map")
        for k,a in layers.items():
            save_raster(output/FILENAMES[k],a,spec)
        gpd.GeoDataFrame({"geometry":[aoi]},geometry="geometry",crs=4326).to_file(output/"study_area.geojson",driver="GeoJSON")
        # Preserve available attributes in GPKG; also export GeoJSON for easy GIS use.
        if not buildings.empty:
            # GeoPackage reserves its FID column. Preserve source IDs separately,
            # including duplicated IDs from different county archives.
            exports=buildings.copy()
            for col in exports.columns:
                if col.lower()=="fid":
                    new="source_fid"
                    while new in exports.columns: new="_"+new
                    exports=exports.rename(columns={col:new})
            exports.to_file(output/"buildings.gpkg",driver="GPKG")
            exports.to_file(output/"buildings.geojson",driver="GeoJSON")
        # Step 11: Create statistics, the comparative maps, and overlays.
        rows=stats_for(layers)
        pd.DataFrame(rows).to_csv(output/"summary.csv",index=False)
        preview,pdf=figures(layers,spec)
        (output/"Figures.pdf").write_bytes(pdf); (output/"terrain_maps.png").write_bytes(preview)
        map_html=result_map(aoi,layers,spec,buildings)
        (output/"interactive_map.html").write_text(map_html,encoding="utf8")
        # Step 12: Record source, projection, grid dimensions, coverage,
        # formula, processing options and optional building retrieval status.
        valid_twi=int(np.isfinite(layers["twi"]).sum())
        metadata=dict(app_version=APP_VERSION,study_name=study_name,source=source,source_description={"mapzen":"Mapzen/Skadi terrain tiles: same mosaic formerly named SRTM1 in elevation 1.x and MAPZEN in 2.x", "upload":"Uploaded elevation GeoTIFF", "sample":"Synthetic demonstration terrain; NOT observed data"}[source],
                      pixel_size_m=RESOLUTION,crs=spec.crs.to_string(),buffer_m=buffer_m,
                      min_slope_degrees=min_slope,grid_width=spec.width,grid_height=spec.height,
                      aoi_area_km2=abs(float(geom_m.area))/1e6,aoi_cells=int(mask.sum()),
                      valid_twi_cells=valid_twi,valid_twi_percent=100*valid_twi/int(mask.sum()),
                      twi_convention=twi_convention,formula=TWI_FORMULAS[twi_convention],
                      accumulation_units="contributing cells (including the target cell)",
                      slope_method="Horn weighted 3x3 on original DEM",
                      flow_routing="D8 after pit fill, depression fill and flat resolution",
                      grid_transform=list(spec.transform)[:6],aoi_bounds=list(aoi.bounds),
                      requested_building_source=requested_building_mode,building_source=resolved_building_source,building_sources_attempted=attempted_building_sources,building_count=int(len(buildings)) if building_status.startswith("Completed") else None,
                      building_status=building_status,notes=notes,source_notebook=SOURCE_NOTEBOOK)
        (output/"run_metadata.json").write_text(json.dumps(metadata,indent=2),encoding="utf8")
        # ZIP the result files into an in-memory object for Streamlit's
        # download button. Temporary source data are not included.
        archive=io.BytesIO()
        with zipfile.ZipFile(archive,"w",zipfile.ZIP_DEFLATED) as z:
            for p in sorted(output.iterdir()):
                if p.is_file():
                    z.write(p,p.name)
        return dict(metadata=metadata,summary=rows,png=preview,pdf=pdf,map_html=map_html,zip=archive.getvalue())
