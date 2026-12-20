"""Geolocation helpers: Haversine distance and privacy-preserving coordinate fuzzing."""

from __future__ import annotations

import math

EARTH_RADIUS_KM = 6371.0088


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in kilometers between two WGS84 points."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2.0) ** 2
    return 2.0 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def fuzz_coordinates(
    lat: float,
    lon: float,
    *,
    is_verified_venue: bool = False,
    precision: int = 2,
) -> tuple[float, float]:
    """Round private report coordinates (~1.1 km at precision=2) to protect exact locations.

    Verified venue drop-off counters may expose exact public coordinates.
    """
    if is_verified_venue:
        return round(lat, 6), round(lon, 6)
    return round(lat, precision), round(lon, precision)
