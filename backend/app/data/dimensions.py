"""Where a product's width/depth/height came from, and how far to trust it."""

from __future__ import annotations

from typing import Final

DIMS_VERIFIED: Final[str] = "verified"
DIMS_MODEL_MEASURED: Final[str] = "model_measured"
DIMS_ESTIMATED: Final[str] = "estimated"
DIMS_MANUAL: Final[str] = "manual"
DIMS_SOURCES: Final[frozenset[str]] = frozenset({
    DIMS_VERIFIED, DIMS_MODEL_MEASURED, DIMS_ESTIMATED, DIMS_MANUAL,
})

#: Sizes a shopper can rely on for "this fits". An estimated size is still
#: shown and ranked, but labelled, and fit checks add ESTIMATED_SIZE_MARGIN.
TRUSTED_SOURCES: Final[frozenset[str]] = frozenset({
    DIMS_VERIFIED, DIMS_MODEL_MEASURED, DIMS_MANUAL,
})

ESTIMATED_SIZE_MARGIN: Final[float] = 0.05

#: Plausible furniture sizes in cm. Smaller than a stool or larger than a
#: corner sectional is a typo (mm or m entered as cm), not furniture.
MIN_DIMENSION_CM: Final[float] = 5.0
MAX_DIMENSION_CM: Final[float] = 600.0

#: The ABO manifest names its source; anything else in a manifest came from
#: the rescaled original catalogue.
_MEASURED_MODEL_SOURCES: Final[frozenset[str]] = frozenset({"Amazon Berkeley Objects"})


def source_for_manifest_entry(entry: dict) -> str:
    """Provenance of a catalogue manifest entry's dimensions."""
    if entry.get("dims_source") in DIMS_SOURCES:
        return entry["dims_source"]
    if entry.get("source") in _MEASURED_MODEL_SOURCES:
        return DIMS_MODEL_MEASURED
    return DIMS_ESTIMATED


def is_plausible_cm(value: float | None) -> bool:
    return value is not None and MIN_DIMENSION_CM <= float(value) <= MAX_DIMENSION_CM


def is_trusted(dims_source: str | None) -> bool:
    return dims_source in TRUSTED_SOURCES
