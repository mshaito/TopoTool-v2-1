import os
os.environ.setdefault("NUMBA_NUM_THREADS","2")
import csv
import gzip
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
import geopandas as gpd
import numpy as np
import rasterio
from shapely.geometry import box
from topotool import (
    APP_VERSION, NODATA, RESOLUTION, acquire_dem, calculate_twi, county_catalog, make_grid,
    open_buildings, run_analysis, safe_unzip, save_raster, slope_degrees,
    tile_names, uploaded_boundary, us_buildings, us_counties_for_aoi,
)

AOI=box(-97.132,32.726,-97.113,32.742)

class TestTerrain(unittest.TestCase):
    def test_catalog_and_tiles(self):
        self.assertEqual(len(county_catalog()),3108)
        self.assertEqual(tile_names((-97.2,32.5,-97.1,32.6)),["N32W098"])
        self.assertEqual(tile_names((-.1,-.1,.1,.1)),["S01W001","S01E000","N00W001","N00E000"])

    def test_grid_limit(self):
        spec,mask,_=make_grid(AOI,300)
        self.assertEqual((spec.transform.a,spec.transform.e),(30,-30))
        self.assertEqual(spec.crs.to_epsg(),32614)
        self.assertGreater(mask.sum(),0)
        with self.assertRaises(ValueError):
            make_grid(box(-98,32,-97,33),0)

    def test_formula_and_slope(self):
        z=np.tile(np.arange(10,dtype=np.float32)*15,(10,1))
        slope=slope_degrees(z)
        self.assertAlmostEqual(float(slope[4,4]),float(np.degrees(np.arctan(.5))),places=5)
        z[5,5]=NODATA
        self.assertTrue(np.isnan(slope_degrees(z)[5,6]))
        out=calculate_twi(np.array([[5,0],[1,4.]]),np.array([[45,0],[0,np.nan]]))
        self.assertAlmostEqual(float(out[0,0]),np.log(150),places=5)
        self.assertAlmostEqual(float(out[1,0]),np.log(30/np.tan(np.deg2rad(.1))),places=5)
        # Preserve explicit legacy compatibility; never silently add a cell.
        legacy=calculate_twi(np.array([[5,0],[1,4.]]),np.array([[45,0],[0,np.nan]]),convention="legacy")
        self.assertAlmostEqual(float(legacy[0,0]),np.log(180),places=5)
        self.assertAlmostEqual(float(legacy[1,0]-out[1,0]),np.log(2),places=5)
        with self.assertRaises(ValueError):
            calculate_twi(np.array([1]),np.array([1]),convention="invalid")
        self.assertTrue(np.isnan(out[0,1]) and np.isnan(out[1,1]))

    def test_upload_and_outputs(self):
        spec,mask,_=make_grid(AOI,150)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"source.tif"
            dem=acquire_dem(spec,Path(d),"sample")
            save_raster(p,dem,spec)
            out=run_analysis(AOI,"upload",p.read_bytes(),150,.1)
        self.assertEqual(out["metadata"]["valid_twi_percent"],100.0)
        self.assertEqual(out["metadata"]["app_version"],APP_VERSION)
        self.assertEqual(out["metadata"]["twi_convention"],"standard")
        with zipfile.ZipFile(io.BytesIO(out["zip"])) as z:
            names=z.namelist()
            for name in ["DEM.tif","slope.tif","accum_d8.tif","TWI_results.tif","Figures.pdf","interactive_map.html","summary.csv","study_area.geojson","run_metadata.json"]:
                self.assertIn(name,names)
            for name in ["DEM.tif","slope.tif","accum_d8.tif","TWI_results.tif"]:
                with rasterio.MemoryFile(z.read(name)) as m:
                    with m.open() as src:
                        self.assertEqual(src.crs.to_epsg(),32614)
                        self.assertEqual(src.transform.a,RESOLUTION)
                        self.assertEqual(src.nodata,NODATA)
                        arr=src.read(1,masked=True)
                        self.assertEqual(int(arr.count()),int(mask.sum()))
                        self.assertTrue(np.isfinite(arr.compressed()).all())
            # Verify exported TWI against the actual exported D8 and slope.
            rasters={}
            for name in ["accum_d8.tif","slope.tif","TWI_results.tif"]:
                with rasterio.MemoryFile(z.read(name)) as m, m.open() as ds:
                    rasters[name]=ds.read(1,masked=True).filled(np.nan)
            predicted=calculate_twi(rasters["accum_d8.tif"],rasters["slope.tif"])
            np.testing.assert_allclose(predicted,rasters["TWI_results.tif"],equal_nan=True,atol=1e-5)
            self.assertTrue(z.read("Figures.pdf").startswith(b"%PDF"))
            self.assertIn(b"Topographic Wetness Index",z.read("interactive_map.html"))

    def test_boundary_upload_and_zip_security(self):
        content=json.dumps({"type":"FeatureCollection","features":[{"type":"Feature","properties":{},"geometry":AOI.__geo_interface__}]}).encode()
        geom=uploaded_boundary("area.geojson",content)
        self.assertTrue(geom.equals(AOI))
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"bad.zip"
            with zipfile.ZipFile(p,"w") as z:
                z.writestr("../escape.txt","bad")
            with self.assertRaises(ValueError):safe_unzip(p,Path(d)/"unzip")

class TestBuildingSources(unittest.TestCase):
    def test_us_archive_and_auto_county(self):
        inside=box(-97.13,32.73,-97.129,32.731)
        outside=box(-96,32,-95.99,32.01)
        rec=next(r for r in county_catalog() if r["state"]=="Texas" and r["county"]=="Tarrant")
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); fixture=root/"fixture"; fixture.mkdir()
            bf=gpd.GeoDataFrame({"id":[1,2]},geometry=[inside,outside],crs=4326)
            bf.to_file(fixture/"Texas_Tarrant_building.shp")
            archive=root/"county.zip"
            with zipfile.ZipFile(archive,"w") as z:
                for p in fixture.iterdir():z.write(p,p.name)
            def mock_download(url,dest,**kwargs):
                Path(dest).write_bytes(archive.read_bytes()); return True
            with patch("topotool.download",mock_download):
                result=us_buildings(AOI,root,[rec],lambda _: None)
            self.assertEqual(len(result),1)
            self.assertEqual(result.crs.to_epsg(),4326)
            svi=root/"svi_fixture"; svi.mkdir()
            gpd.GeoDataFrame({"STATE":["Texas"],"COUNTY":["Tarrant"]},geometry=[AOI.buffer(.01)],crs=4326).to_file(svi/"SVI_2020.shp")
            svi_archive=root/"svi_fixture.zip"
            with zipfile.ZipFile(svi_archive,"w") as z:
                for p in svi.iterdir():z.write(p,p.name)
            def mock_gdown(id,output,quiet):
                Path(output).write_bytes(svi_archive.read_bytes()); return output
            with patch("gdown.download",mock_gdown):
                self.assertEqual(us_counties_for_aoi(AOI,root,lambda _:None),[rec])

    def test_open_buildings_v3(self):
        inside=box(-97.13,32.73,-97.129,32.731)
        outside=box(-96,32,-95.99,32.01)
        def mock_download(url,dest,**kwargs):
            with gzip.open(dest,"wt",newline="") as f:
                w=csv.writer(f)
                for a in (inside,outside):
                    w.writerow([a.centroid.y,a.centroid.x,12.5,.9,a.wkt,"ABC"])
            return True
        with tempfile.TemporaryDirectory() as d, patch("topotool.download",mock_download):
            g=open_buildings(AOI,Path(d),lambda _:None)
        self.assertEqual(len(g),1)
        self.assertAlmostEqual(g.iloc[0]["confidence"],.9)

if __name__=="__main__":unittest.main()
