"""CLIP Service — pretrained visual embeddings (no training required)."""

import logging

import numpy as np
import torch
from PIL import Image, ImageFile

# Tolerate slightly truncated/corrupt catalog images instead of raising —
# a single bad file shouldn't crash embedding for the whole catalog.
ImageFile.LOAD_TRUNCATED_IMAGES = True

logger = logging.getLogger(__name__)

_MODEL_NAME = "ViT-B-32"
_PRETRAINED = "laion2b_s34b_b79k"


class ClipService:
    """Lazy-loads the CLIP model once and reuses it for every embedding call."""

    def __init__(self) -> None:
        self._model = None
        self._preprocess = None
        self._device = "cpu"

    def _load(self) -> None:
        if self._model is not None:
            return
        import open_clip

        logger.info("Loading CLIP model '%s' (pretrained=%s)...", _MODEL_NAME, _PRETRAINED)
        model, _, preprocess = open_clip.create_model_and_transforms(
            _MODEL_NAME, pretrained=_PRETRAINED
        )
        model.eval()
        self._model = model
        self._preprocess = preprocess
        logger.info("CLIP model loaded.")

    def embed_image(self, image: Image.Image) -> np.ndarray:
        """Returns a unit-normalized embedding vector for a single PIL image."""
        self._load()
        tensor = self._preprocess(image.convert("RGB")).unsqueeze(0)
        with torch.no_grad():
            features = self._model.encode_image(tensor)
            features = features / features.norm(dim=-1, keepdim=True)
        return features.squeeze(0).cpu().numpy()

    def embed_images(self, images: list[Image.Image], batch_size: int = 32) -> np.ndarray:
        """Returns an (N, D) matrix of unit-normalized embeddings."""
        self._load()
        all_vecs: list[np.ndarray] = []
        for i in range(0, len(images), batch_size):
            batch = images[i : i + batch_size]
            tensors = torch.stack([self._preprocess(img.convert("RGB")) for img in batch])
            with torch.no_grad():
                features = self._model.encode_image(tensors)
                features = features / features.norm(dim=-1, keepdim=True)
            all_vecs.append(features.cpu().numpy())
        return np.concatenate(all_vecs, axis=0) if all_vecs else np.zeros((0, 512))

    @property
    def is_available(self) -> bool:
        try:
            import open_clip  # noqa: F401
            return True
        except ImportError:
            return False
