"""Tests for city/country search, geodesic bounds, and validation."""
import unittest

from pyproj import Geod
from location_tools import centered_bounds, country_options, search_places

class TestLocationTools(unittest.TestCase):
    def test_country_and_duplicate_city_lookup(self):
        countries = country_options()
        self.assertEqual(countries["US"], "United States")
        self.assertGreater(len(countries), 200)
        places = search_places("Arlington", "US")
        self.assertGreater(len(places), 1)
        self.assertIn("Texas", places[0].label)
        self.assertAlmostEqual(places[0].latitude, 32.73569, places=3)
        self.assertTrue(all("United States" in p.label for p in places))

    def test_country_only_and_global_city(self):
        places = search_places("", "FR")
        self.assertIn("Paris", places[0].label)
        beirut = search_places("Beirut", "LB")
        self.assertIn("Lebanon", beirut[0].label)
        self.assertTrue(any("São Paulo" in p.label for p in search_places("sao paulo", "BR")))
        self.assertEqual(search_places("", ""), [])
        self.assertEqual(search_places("nonexistentzzzzplace", "LB"), [])

    def test_center_bounds_and_invalid_location(self):
        w, s, e, n = centered_bounds(32.73569, -97.10807, 1)
        g = Geod(ellps="WGS84")
        _, _, width = g.inv(w, 32.73569, e, 32.73569)
        _, _, height = g.inv(-97.10807, s, -97.10807, n)
        self.assertAlmostEqual(width, 1000, delta=.2)
        self.assertAlmostEqual(height, 1000, delta=.2)
        for args in [(90,0,1),(0,179.999,10),(0,0,0),(float("nan"),0,1)]:
            with self.assertRaises(ValueError):
                centered_bounds(*args)

if __name__ == "__main__":
    unittest.main()
