"""Province-scoped naming for the TTH scale-up.

Chefchaouen keeps the original pilot filenames. Every other province gets a
``_<slug>`` suffix so the pilot artifacts are never overwritten.
"""

from __future__ import annotations

PILOT_SLUG = "chefchaouen"

TTH_PROVINCES = [
    "Chefchaouen",
    "Tanger-Assilah",
    "M'diq-Fnideq",
    "Fahs-Anjra",
    "Al Hoceima",
    "Larache",
    "Tétouan",
    "Ouezzane",
]


def province_slug(province: str) -> str:
    """Canonical slug used by the Geo pipelines (matches ``04``/``05``/``05b``)."""
    return province.lower().replace(" ", "_").replace("'", "")


def scoped_name(stem: str, slug: str) -> str:
    """Return the pilot name for Chefchaouen, otherwise ``stem_<slug>``."""
    return stem if slug == PILOT_SLUG else f"{stem}_{slug}"
