import math
import os
from dataclasses import dataclass

import httpx


@dataclass
class GeocodeResult:
    latitude: float
    longitude: float
    place_id: str | None = None
    address: str | None = None  # Google's formatted address


def geocode_address(address: str) -> GeocodeResult | None:
    api_key = os.getenv("GOOGLE_MAPS_API_KEY", "")
    if not api_key or not address.strip():
        return None

    return geocode_result_from_payload(request_geocode_payload(address, api_key))


def request_geocode_payload(address: str, api_key: str) -> dict:
    """Call the Google Geocoding API and return its raw JSON payload (the network boundary)."""
    response = httpx.get(
        "https://maps.googleapis.com/maps/api/geocode/json",
        params={"address": address, "key": api_key},
        timeout=10,
    )
    response.raise_for_status()
    return response.json()


def geocode_result_from_payload(payload: dict) -> GeocodeResult | None:
    if payload.get("status") != "OK" or not payload.get("results"):
        return None

    first_result = payload["results"][0]
    location = first_result["geometry"]["location"]
    return GeocodeResult(
        latitude=float(location["lat"]),
        longitude=float(location["lng"]),
        place_id=first_result.get("place_id"),
        address=first_result.get("formatted_address"),
    )


def store_geocode_query(store_name: str, location_text: str | None) -> str | None:
    """The geocoding query the app sends for a store; None when it can't be looked up.
    See `app.services.stores.lookup_query`."""
    from .stores import lookup_query

    return lookup_query(store_name, location_text)


def distance_km(
    origin_latitude: float,
    origin_longitude: float,
    destination_latitude: float,
    destination_longitude: float,
) -> float:
    earth_radius_km = 6371.0
    origin_latitude_rad = math.radians(origin_latitude)
    destination_latitude_rad = math.radians(destination_latitude)
    delta_latitude = math.radians(destination_latitude - origin_latitude)
    delta_longitude = math.radians(destination_longitude - origin_longitude)

    a = (
        math.sin(delta_latitude / 2) ** 2
        + math.cos(origin_latitude_rad)
        * math.cos(destination_latitude_rad)
        * math.sin(delta_longitude / 2) ** 2
    )
    return earth_radius_km * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def maps_url(latitude: float, longitude: float) -> str:
    return f"https://www.google.com/maps/search/?api=1&query={latitude:.6f},{longitude:.6f}"
