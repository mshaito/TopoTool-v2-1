"""TopoTool v2.1: offline place lookup and permission-based browser location."""
# **Step 1**: Install modules
# Install requirements.txt with Python 3.12 (GeoNamesCache supplies local data).

# **Step 2**: Import modules
from __future__ import annotations

import math
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

from pyproj import Geod

# **Step 3**: Define functions
# GeoNamesCache embeds a GeoNames dataset; searches never call an external
# geocoding service. Load it lazily and share read-only data across sessions.
@lru_cache(maxsize=1)
def _gazetteer():
    import geonamescache
    gc = geonamescache.GeonamesCache(min_city_population=5000)
    return gc.get_cities(), gc.get_countries(), gc.get_us_states()


@dataclass(frozen=True)
class Place:
    """An identified city/town, with coordinates and a disambiguating label."""
    label: str
    latitude: float
    longitude: float


def _normalize(value):
    """Case- and accent-insensitive lookup; retain non-Latin characters."""
    return " ".join("".join(c for c in unicodedata.normalize("NFKD", value.casefold())
                            if not unicodedata.combining(c)).split())


def country_options():
    """Return ISO country codes mapped to their display names."""
    _, countries, _ = _gazetteer()
    return dict(sorted(((code, r["name"]) for code, r in countries.items()),
                       key=lambda item: item[1].casefold()))


def search_places(query, country="", limit=12):
    """Return ranked city matches or the selected country's capital/major cities.

    Exact names rank ahead of prefixes and substring matches; population
    disambiguates matches at equal rank. Search alternate names only when
    there are no direct matches, e.g. an alternative local-language spelling.
    The selected country is always respected.
    """
    cities, countries, us_states = _gazetteer()
    if country and country not in countries:
        raise ValueError("Unknown country.")
    if not 1 <= limit <= 50:
        raise ValueError("Search limit must be between 1 and 50.")
    text = _normalize(query.strip())
    if len(text) > 120:
        raise ValueError("Enter a shorter city name.")
    if not text and not country:
        return []
    candidates = [c for c in cities.values() if not country or c["countrycode"] == country]
    # Country-only search suggests its capital if it is in the local database;
    # if not, show major cities instead. Never imply the whole country is the AOI.
    capital_query = not text
    if capital_query:
        text = _normalize(countries[country].get("capital") or "")
    ranked = []
    for c in candidates:
        name = _normalize(c["name"])
        if text and name == text:
            rank = 0
        elif text and name.startswith(text):
            rank = 1
        elif text and text in name:
            rank = 2
        elif capital_query:
            rank = 3
        else:
            continue
        ranked.append((rank, -int(c.get("population") or 0), c["name"], c["geonameid"], c))
    if not ranked and text:
        for c in candidates:
            if any(_normalize(alt) == text for alt in c.get("alternatenames", [])):
                ranked.append((0, -int(c.get("population") or 0), c["name"], c["geonameid"], c))
    ranked.sort(key=lambda item: item[:4])
    places = []
    for _, _, name, _, c in ranked[:limit]:
        iso = c["countrycode"]
        region = us_states.get(c.get("admin1code"), {}).get("name") if iso == "US" else None
        country_name = countries.get(iso, {}).get("name", iso)
        latitude, longitude = float(c["latitude"]), float(c["longitude"])
        parts = [name] + ([region] if region else []) + [country_name]
        label = ", ".join(parts) + f" ({latitude:.3f}, {longitude:.3f})"
        places.append(Place(label, latitude, longitude))
    return places


# **Step 4**: Select your location of interest
# Convert a city point or user-authorized browser position to a small
# WGS84 bounding rectangle. Geodesic distances avoid degree/meter confusion.
_GEOD = Geod(ellps="WGS84")


def centered_bounds(latitude, longitude, side_km=1.0):
    """Return west, south, east, north of an approximately square study area."""
    lat, lon, side = float(latitude), float(longitude), float(side_km)
    if not all(math.isfinite(x) for x in (lat, lon, side)):
        raise ValueError("Location and study size must be finite.")
    if not -80 < lat < 84 or not -180 < lon < 180:
        raise ValueError("Location is outside the supported UTM domain.")
    if not 0.25 <= side <= 10:
        raise ValueError("Study-area side length must be 0.25–10 km.")
    half = side * 500
    west, _, _ = _GEOD.fwd(lon, lat, 270, half)
    east, _, _ = _GEOD.fwd(lon, lat, 90, half)
    _, south, _ = _GEOD.fwd(lon, lat, 180, half)
    _, north, _ = _GEOD.fwd(lon, lat, 0, half)
    if west >= east or south < -80 or north > 84:
        raise ValueError("This area crosses the date line or the UTM coverage limit. Use a smaller area.")
    return tuple(round(x, 6) for x in (west, south, east, north))


# **Step 4 (continued)**: Browser location component
# This Streamlit v2 component runs in the user's browser. It requests location
# only after the user presses the button; it never calls a reverse geocoder.
# A one-time trigger returns the position or a readable error to Python.
LOCATION_HTML = '<button type="button" id="locate">Use my current location</button><span id="location-status" role="status" aria-live="polite"></span>'
LOCATION_CSS = """
#locate {
  font-family: inherit; font-size: var(--st-base-font-size, 1rem);
  color: var(--st-text-color); background: var(--st-background-color);
  border: 1px solid var(--st-border-color, #a0a0a0); border-radius: .5rem;
  min-height: 38px; padding: .4rem .8rem; cursor: pointer;
}
#locate:hover, #locate:focus-visible {color: var(--st-primary-color); border-color: var(--st-primary-color);}
#locate:disabled {opacity: .6; cursor: wait;}
#location-status {display: block; margin-top: .4rem; font-size: .86rem; color: var(--st-text-color);}
"""
LOCATION_JS = """
export default function(component) {
  const button = component.parentElement.querySelector("#locate");
  const status = component.parentElement.querySelector("#location-status");
  let active = true;
  const report = (value) => {
    if (!active) return;
    button.disabled = false;
    status.textContent = value.status === "ok" ? "Location received." : value.message;
    component.setTriggerValue("position", value);
  };
  button.onclick = () => {
    if (!window.isSecureContext || !navigator.geolocation) {
      report({status: "error", message: "Location requires HTTPS or localhost and a supported browser."});
      return;
    }
    button.disabled = true;
    status.textContent = "Waiting for browser location permission…";
    navigator.geolocation.getCurrentPosition(
      position => report({
        status: "ok",
        latitude: Number(position.coords.latitude.toFixed(6)),
        longitude: Number(position.coords.longitude.toFixed(6)),
        accuracy_m: Math.round(position.coords.accuracy)
      }),
      error => {
        const messages = {
          1: "Location permission was denied or blocked by this browser.",
          2: "The browser could not determine your location.",
          3: "Location request timed out."
        };
        report({status: "error", message: messages[error.code] || "Location unavailable."});
      },
      {enableHighAccuracy: false, timeout: 15000, maximumAge: 120000}
    );
  };
  return () => { active = false; button.onclick = null; };
}
"""


def register_location_component():
    """Register the inline JavaScript component; no npm build/CDN is needed."""
    import streamlit as st
    return st.components.v2.component(
        "topotool_browser_location", html=LOCATION_HTML,
        css=LOCATION_CSS, js=LOCATION_JS,
    )
