"""Automatic source selection, provider failure fallback and export regression."""
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import geopandas as gpd
from shapely.geometry import box
from topotool import automatic_buildings, possibly_us_coverage, run_analysis

US=box(-97.132,32.726,-97.113,32.742)
LEBANON=box(35.496165,33.888812,35.506975,33.897828)

class TestAutomaticBuildings(unittest.TestCase):
    def test_geographic_filter_and_us_preference(self):
        self.assertTrue(possibly_us_coverage(US))
        self.assertFalse(possibly_us_coverage(LEBANON))
        frame=gpd.GeoDataFrame(geometry=[US],crs=4326)
        with tempfile.TemporaryDirectory() as d, \
             patch("topotool.us_counties_for_aoi",return_value=[{"state":"Texas","county":"Tarrant"}]), \
             patch("topotool.us_buildings",return_value=frame), \
             patch("topotool.open_buildings") as google:
            result,source,status,notes,attempts=automatic_buildings(US,Path(d))
            self.assertEqual(len(result),1)
            self.assertEqual((source,status,attempts),("us_auto","Completed",["us_auto"]))
            google.assert_not_called()

    def test_non_us_goes_directly_to_google(self):
        frame=gpd.GeoDataFrame(geometry=[LEBANON],crs=4326)
        with tempfile.TemporaryDirectory() as d, \
             patch("topotool.us_counties_for_aoi") as us, \
             patch("topotool.open_buildings",return_value=frame):
            result,source,status,notes,attempts=automatic_buildings(LEBANON,Path(d))
            self.assertEqual((source,attempts),("google",["google"]))
            us.assert_not_called()

    def test_fallback_and_total_unavailability(self):
        frame=gpd.GeoDataFrame(geometry=[US],crs=4326)
        with tempfile.TemporaryDirectory() as d, \
             patch("topotool.us_counties_for_aoi",side_effect=ValueError("Unavailable")), \
             patch("topotool.open_buildings",return_value=frame) as google:
            result,source,status,notes,attempts=automatic_buildings(US,Path(d))
            self.assertEqual((source,attempts),("google",["us_auto","google"]))
            self.assertIn("Trying Google",notes[0])
            google.side_effect=ValueError("No tile")
            result,source,status,notes,attempts=automatic_buildings(US,Path(d))
            self.assertTrue(result.empty)
            self.assertEqual((source,status),("none","Unavailable"))
            self.assertEqual(attempts,["us_auto","google"])

    def test_automatic_fallback_preserves_terrain_archive(self):
        with patch("topotool.us_counties_for_aoi",side_effect=ValueError("Unavailable")), \
             patch("topotool.open_buildings",side_effect=ValueError("Unavailable")):
            result=run_analysis(US,"sample",None,300,.1,building_mode="auto")
        md=result["metadata"]
        self.assertEqual(md["valid_twi_percent"],100.0)
        self.assertEqual(md["requested_building_source"],"auto")
        self.assertEqual(md["building_source"],"none")
        self.assertEqual(md["building_status"],"Unavailable")
        self.assertEqual(md["building_sources_attempted"],["us_auto","google"])
        with zipfile.ZipFile(io.BytesIO(result["zip"])) as archive:
            self.assertIsNone(archive.testzip())
            self.assertIn("TWI_results.tif",archive.namelist())

    def test_user_skip_does_not_contact_provider(self):
        with patch("topotool.automatic_buildings") as auto:
            result=run_analysis(US,"sample",None,300,.1,building_mode="none",requested_building_mode="auto")
        auto.assert_not_called()
        md=result["metadata"]
        self.assertEqual(md["requested_building_source"],"auto")
        self.assertEqual(md["building_source"],"none")
        self.assertEqual(md["building_sources_attempted"],[])
        self.assertIn("Skipped by user",md["building_status"])

if __name__=="__main__":
    unittest.main()
