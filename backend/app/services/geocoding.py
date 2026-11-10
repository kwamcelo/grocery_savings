import math
import os
from dataclasses import dataclass
from datetime import datetime

import httpx

from ..db import SessionLocal
from ..models import Store


@dataclass
class GeocodeResult:
    latitude: float
    longitude: float
    place_id: str | None = None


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
    )


def geocode_store_by_id(store_id: int) -> None:
    db = SessionLocal()
    try:
        store = db.get(Store, store_id)
        if (
            not store
            or (store.latitude is not None and store.longitude is not None)
            or not store.location_text
        ):
            return

        query = store_geocode_query(store.name, store.location_text)
        if not query:
            return
        result = geocode_address(query)
        if not result:
            return

        store.latitude = result.latitude
        store.longitude = result.longitude
        store.maps_place_id = result.place_id
        store.geocoded_at = datetime.utcnow()
        db.commit()
    finally:
        db.close()


def store_geocode_query(store_name: str, location_text: str | None) -> str | None:
    """The geocoding query used for a store; None when the store can't be geocoded yet."""
    if not location_text:
        return None
    return f"{store_name}, {location_text}"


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
