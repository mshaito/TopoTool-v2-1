"""Streamlit integration test; deliberately uses synthetic data (no network)."""
import os
os.environ.setdefault("NUMBA_NUM_THREADS", "2")
import unittest
from pathlib import Path
from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parents[1] / "app.py"

class TestApp(unittest.TestCase):
    def test_search_analysis_downloads_and_stale_results(self):
        app = AppTest.from_file(str(APP), default_timeout=60).run()
        self.assertFalse(list(app.exception))
        self.assertEqual(next(s for s in app.selectbox if s.label == "TWI convention").value, "standard")
        self.assertEqual(next(r for r in app.radio if r.label == "Area selection").value, "Coordinates")

        # Pick a real place, but run only a synthetic DEM.
        next(t for t in app.text_input if t.label == "City or town").input("Beirut")
        next(s for s in app.selectbox if s.label == "Country or territory").select("LB")
        next(b for b in app.button if b.label == "Search places").click().run()
        self.assertIn("Beirut", next(s for s in app.selectbox if s.label == "Matching locations").value.label)
        next(b for b in app.button if b.label == "Center drawing map").click().run()
        self.assertFalse(list(app.exception))
        self.assertEqual(next(r for r in app.radio if r.label=="Area selection").value,"Draw on map")
        self.assertTrue(next(b for b in app.button if b.label=="Run topographic analysis").disabled)
        next(b for b in app.button if b.label == "Use selected place").click().run()
        self.assertFalse(list(app.exception))
        self.assertAlmostEqual(next(n for n in app.number_input if n.label == "West longitude").value, 35.496165, places=4)

        # Switch to upload and back to ensure previously selected bounds persist.
        next(r for r in app.radio if r.label == "Area selection").set_value("Upload boundary").run()
        next(r for r in app.radio if r.label == "Area selection").set_value("Coordinates").run()
        self.assertAlmostEqual(next(n for n in app.number_input if n.label == "West longitude").value, 35.496165, places=4)

        next(s for s in app.selectbox if s.label=="Source").select("Automatic (U.S. or Google)").run()
        self.assertFalse(list(app.exception))
        skip=next(c for c in app.checkbox if c.label=="Run terrain only (skip building downloads)")
        skip.check().run()
        self.assertFalse(list(app.exception))
        next(r for r in app.radio if r.label == "Elevation source").set_value("Synthetic demonstration").run()
        next(b for b in app.button if b.label == "Run topographic analysis").click().run(timeout=90)
        self.assertFalse(list(app.exception))
        self.assertFalse(list(app.error))
        metrics = {x.label:x.value for x in app.metric}
        self.assertEqual(metrics["Valid TWI coverage"], "100.0%")
        self.assertEqual(metrics["Study area"], "1.00 km²")
        self.assertEqual(app.session_state["results"]["metadata"]["twi_convention"], "standard")
        self.assertGreaterEqual(len(app.get("download_button")), 12)

        # Do not relabel old results when the TWI convention changes.
        next(s for s in app.selectbox if s.label == "TWI convention").select("legacy").run()
        self.assertTrue(any("Settings were changed" in w.value for w in app.warning))
        self.assertEqual(app.session_state["results"]["metadata"]["twi_convention"], "standard")

if __name__ == "__main__":
    unittest.main()
