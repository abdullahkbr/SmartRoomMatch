"""Names the colour of a product from its rendered thumbnail."""

from __future__ import annotations

import colorsys
import logging
from pathlib import Path
from typing import Final, NamedTuple

import numpy as np
from PIL import Image

logger = logging.getLogger(__name__)

#: Thumbnails are rendered at 512px; this is plenty to find a dominant colour
#: and keeps a 61-product pass under a second.
_SAMPLE_PX: Final[int] = 96
#: Thumbnails have transparent backgrounds. Anything below this is background
#: or an antialiased edge, and edge pixels are blends that belong to neither.
_MIN_ALPHA: Final[int] = 200
#: Below this many opaque pixels the render is too small to judge.
_MIN_PIXELS: Final[int] = 200
#: Cast shadows and blown specular highlights are lighting, not colour.
_MIN_VALUE: Final[float] = 0.10
_MAX_VALUE: Final[float] = 0.97
_CLUSTERS: Final[int] = 4
_KMEANS_ITERS: Final[int] = 12


class ProductColour(NamedTuple):
    """A colour bucket plus the actual swatch it was derived from."""

    name: str
    hex: str


#: Bucket order matters only for display; counts decide what is offered.
BUCKETS: Final[tuple[str, ...]] = (
    "White", "Cream", "Beige", "Tan", "Brown", "Grey", "Black",
    "Red", "Orange", "Yellow", "Green", "Blue", "Purple", "Pink",
)


def _largest_cluster(pixels: np.ndarray) -> np.ndarray:
    """Centre of the biggest k-means cluster, seeded deterministically."""
    luma = pixels @ np.array([0.2126, 0.7152, 0.0722])
    quantiles = np.linspace(0.1, 0.9, _CLUSTERS)
    centres = np.array([pixels[np.argmin(np.abs(luma - np.quantile(luma, q)))]
                        for q in quantiles])

    labels = np.zeros(len(pixels), dtype=int)
    for _ in range(_KMEANS_ITERS):
        distances = ((pixels[:, None, :] - centres[None, :, :]) ** 2).sum(axis=2)
        new_labels = distances.argmin(axis=1)
        if np.array_equal(new_labels, labels):
            break
        labels = new_labels
        for k in range(_CLUSTERS):
            member = pixels[labels == k]
            if len(member):
                centres[k] = member.mean(axis=0)

    counts = np.bincount(labels, minlength=_CLUSTERS)
    return centres[int(counts.argmax())]


def classify(rgb: tuple[float, float, float] | np.ndarray) -> str:
    """Name a 0-1 RGB colour."""
    r, g, b = (float(c) for c in rgb)
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    degrees = h * 360.0
    warm = degrees < 60 or degrees >= 345

    if s < 0.09:
        if v > 0.74:
            return "White"
        if v > 0.28:
            return "Grey"
        return "Black"

    if warm and v < 0.34:
        return "Brown"

    # The warm-neutral ramp, which is most of any furniture catalogue.
    if 18 <= degrees < 60 and s < 0.35:
        if v > 0.80:
            return "Cream"
        if v > 0.58:
            return "Beige"
        if v > 0.36:
            return "Tan"
        return "Brown"

    if s < 0.15:
        if v > 0.74:
            return "Cream" if warm else "White"
        return "Grey" if v > 0.28 else "Black"

    if degrees < 15 or degrees >= 345:
        return "Red"
    if degrees < 40:
        return "Brown" if v < 0.55 else "Orange"
    if degrees < 68:
        return "Yellow"
    if degrees < 168:
        return "Green"
    if degrees < 258:
        return "Blue"
    if degrees < 292:
        return "Purple"
    return "Pink"


def from_thumbnail(path: str | Path) -> ProductColour | None:
    """Dominant colour of a rendered product thumbnail, or None if unreadable."""
    path = Path(path)
    if not path.exists():
        return None
    try:
        image = Image.open(path).convert("RGBA").resize((_SAMPLE_PX, _SAMPLE_PX))
    except Exception as exc:                      # unreadable / truncated PNG
        logger.warning("Colour: could not read %s: %s", path.name, exc)
        return None

    data = np.asarray(image).astype(float)
    rgb, alpha = data[..., :3] / 255.0, data[..., 3]
    opaque = rgb[alpha > _MIN_ALPHA]
    if len(opaque) < _MIN_PIXELS:
        return None

    value = opaque.max(axis=1)
    lit = opaque[(value > _MIN_VALUE) & (value < _MAX_VALUE)]
    if len(lit) < _MIN_PIXELS:
        lit = opaque

    centre = _largest_cluster(lit)
    centre = np.clip(centre, 0.0, 1.0)
    return ProductColour(
        name=classify(centre),
        hex="#%02X%02X%02X" % tuple(int(round(c * 255)) for c in centre),
    )
